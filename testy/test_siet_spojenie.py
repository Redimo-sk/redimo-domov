"""Testy pre jadro/siet/spojenie.py: zoznam relé, výber cesty, HTTPS centrály a oddelený rozhovor domácej skupiny.

Knižnicu iroh nahrádza falošná v pamäti, preto tieto skúšky nehovoria nič o jej skutočnom rozhraní. Overujú, čo jej
uzol dáva: len naše relé, slučku a žiadnu priamu adresu.
"""

import asyncio
import base64
from datetime import timedelta
from types import SimpleNamespace

import pytest

from test_siet_sklad import HLAVNY, POVERENIE, tabulky
from test_siet_vymena import ZACIATOK, Podpisany, Siet, kluc, ziadost
from test_siet_zapis import par

from siet import spojenie as sp
from siet import vymena as vy
from siet.zapis import ChybaSiete, proto

R1, R2, R3 = (f"https://rele{i}.redimo.sk" for i in (1, 2, 3))
RELE = [{"adresa": R1, "prevadzkuje": "redimo"}, {"adresa": R2, "prevadzkuje": "zmluva"},
        {"adresa": R3, "prevadzkuje": "dobrovolnik"}]


# --- zoznam relé -----------------------------------------------------------------------------------------------


def zoznam(podpisal="pracovny", **zmeny):
    return {**sp.zoznam_rele(par(podpisal), seria=1, centrala="https://siet.redimo.sk", rele=RELE), **zmeny}


def test_rele_len_z_podpisaneho_zoznamu_a_dobrovolnicke_len_so_suhlasom():
    z = sp.over_zoznam(zoznam(), [POVERENIE], HLAVNY)
    assert sp.vyber_rele(z) == [R1, R2]
    assert len(sp.vyber_rele(z, dobrovolnicke=True)) == 3 and len(sp.vyber_rele(z, dobrovolnicke="nie")) == 2


@pytest.mark.parametrize("zly, poverenia", (
    (zoznam("cudzi"), [POVERENIE]), (zoznam(), []), (zoznam(rele=RELE[:1]), [POVERENIE]),
    (zoznam(centrala="http://siet.redimo.sk"), [POVERENIE]),
    (zoznam(), [{**POVERENIE, "sig": "A" * 86 + "=="}])))
def test_nepodpisany_alebo_zmeneny_zoznam_sa_nepouzije(zly, poverenia):
    with pytest.raises(ChybaSiete):
        sp.over_zoznam(zly, poverenia, HLAVNY)


# --- falošná knižnica v pamäti ------------------------------------------------------------------------------------


class Prud:
    def __init__(self, dnu, von, pokazi=lambda bajty: False):
        self.dnu, self.von, self.pokazi = dnu, von, pokazi

    async def zapis(self, bajty):
        if not self.pokazi(bajty):
            self.von.feed_data(bajty)

    async def citaj(self, n):
        return await self.dnu.readexactly(n)

    async def zavri(self):
        self.von.feed_eof()


class Internet:
    """`nejde` sú relé, ktoré neodpovedajú, `pokazi` povie, či relé správu zahodí."""

    def __init__(self, nejde=(), pokazi=lambda rele, bajty: False):
        self.uzly, self.nejde, self.pokazi, self.volania, self.odmietnute = {}, set(nejde), pokazi, [], 0


class Kniznica:
    def __init__(self, internet, moj):
        self.internet, self.moj = internet, moj

    async def spusti(self, semienko, rele, oznacenia, priame):
        self.prislo = asyncio.Queue()
        self.internet.uzly[self.moj] = self

    async def spoj(self, kto, rele, oznacenie):
        i = self.internet
        i.volania.append(rele)
        if rele in i.nejde:
            await asyncio.sleep(60)
        ciel = i.uzly.get(proto.b64url(kto))
        if ciel is None:
            raise ConnectionError
        a, b = asyncio.StreamReader(), asyncio.StreamReader()
        await ciel.prislo.put((self.moj, oznacenie, Prud(b, a)))
        return Prud(a, b, lambda bajty: i.pokazi(rele, bajty))

    async def prijmi(self):
        return await self.prislo.get()

    async def otvor(self, prislo):
        if prislo[2] is None:               # pripojil sa a mlčí
            await asyncio.sleep(60)
        return prislo

    async def odmietni(self, prislo):
        self.internet.odmietnute += 1

    async def zavri(self):
        self.internet.uzly.pop(self.moj, None)


def na_sieti(internet, obsluhy, praca):
    """Pustí uzly podľa mena s ich obsluhami a potom `praca(cesty)`."""
    async def beh():
        cesty, ulohy = {}, []
        for m, o in obsluhy.items():
            cesty[m] = sp.CestaIroh(b"s" * 32, [R1, R2], kniznica=Kniznica(internet, kluc(m)))
            await cesty[m].spusti(o)
            ulohy.append(asyncio.create_task(cesty[m].prijimaj(o)))
        try:
            return await praca(cesty)
        finally:
            for u in ulohy:
                u.cancel()
            for c in cesty.values():
                await c.zavri()
    return asyncio.run(beh())


def dvaja():
    svet = Podpisany("ab")
    s = Siet(svet, "ab")
    s.uzly["b"].sklad.vloz(*svet.zapis("b"))
    return s, {m: {sp.OZNACENIE_SIETE: u.odpovedz} for m, u in s.uzly.items()}


def rozhovor(spojenia, s, a, b):
    return spojenia.rozhovor(kluc(b), sp.OZNACENIE_SIETE, lambda: s.uzly[a].rozhovor(kluc(b)))


@pytest.mark.parametrize("nejde", ((), (R1,), (R2,)))
def test_vymena_cez_rele_aj_ked_jedno_nejde(nejde):
    s, obsluhy = dvaja()
    internet = Internet(nejde)

    async def praca(cesty):
        spojenia = sp.Spojenia([cesty["a"]], teraz=lambda: s.cas, cas_spojenia=1)
        return await rozhovor(spojenia, s, "a", "b")
    p = na_sieti(internet, obsluhy, praca)
    assert p.zhoda and p.prijate == 1 and set(internet.volania) == {R1, R2}


def test_nedostupny_uzol_nikoho_nezdrzi():
    s, obsluhy = dvaja()

    async def praca(cesty):
        spojenia = sp.Spojenia([cesty["a"]], teraz=lambda: s.cas, cas_spojenia=0.05)
        return [await spojenia.rozhovor(kluc(kto), sp.OZNACENIE_SIETE, lambda: None) for kto in ("nikto", "b")]
    for internet in (Internet(), Internet((R1, R2))):
        obsluhy.pop("b", None)
        assert [p.dovod for p in na_sieti(internet, obsluhy, praca)] == ["nedostupny"] * 2


def test_po_pretrhnuti_ide_rozhovor_inym_rele():
    """Relé, ktoré uprostred niečo zahodí, sa ďalšiu hodinu skúsi len vtedy, keď iné nie je."""
    s, obsluhy = dvaja()

    async def praca(cesty):
        spojenia = sp.Spojenia([cesty["a"]], teraz=lambda: s.cas, cas_odpovede=0.2)
        p = await rozhovor(spojenia, s, "a", "b")
        hned = [m for m, _ in spojenia._moznosti(kluc("b"), sp.OZNACENIE_SIETE)]
        s.cas += timedelta(minutes=61)
        return p, hned, len(spojenia._moznosti(kluc("b"), sp.OZNACENIE_SIETE))
    internet = Internet(pokazi=lambda rele, bajty: rele == R1 and b'"zapisy"' in bajty)
    p, hned, potom = na_sieti(internet, obsluhy, praca)
    assert p.zhoda and potom == 2 and hned in ([R2], [R1, R2])
    assert len(s.uzly["a"].sklad.dennik(s.uzly["b"].uzol)) == 1


def test_mlciaci_uzol_nezdrzi_ostatnych_a_nadbytok_sa_odmietne(monkeypatch):
    s, obsluhy = dvaja()
    monkeypatch.setattr(sp, "CAS_PRVEJ", 0.3)
    monkeypatch.setattr(sp, "MAX_SPOJENI", 5)

    async def praca(cesty):
        spojenia = sp.Spojenia([cesty["a"]], teraz=lambda: s.cas, cas_spojenia=1)
        fronta = internet.uzly[kluc("b")].prislo
        for _ in range(3):
            await fronta.put(("x", sp.OZNACENIE_SIETE, None))
        prvy = await rozhovor(spojenia, s, "a", "b")            # traja mlčia, miesto ostalo
        for _ in range(9):
            await fronta.put(("x", sp.OZNACENIE_SIETE, None))
        await asyncio.sleep(0.05)
        odmietnute = internet.odmietnute
        await asyncio.sleep(0.4)                                # mlčiacich po čase pustí
        return prvy, odmietnute, len(cesty["b"]._bezia), await rozhovor(spojenia, s, "a", "b")
    internet = Internet()
    prvy, odmietnute, ostalo, druhy = na_sieti(internet, obsluhy, praca)
    assert prvy.zhoda and odmietnute >= 4 and ostalo == 0 and druhy.zhoda


def test_jeden_uzol_neobsadi_vsetky_miesta():
    s, obsluhy = dvaja()

    async def praca(cesty):
        prudy = []
        for _ in range(sp.MAX_OD_UZLA + 3):
            r1, r2 = asyncio.StreamReader(), asyncio.StreamReader()
            prudy.append(r2)
            await internet.uzly[kluc("b")].prislo.put(("x", sp.OZNACENIE_SIETE, Prud(r1, r2)))
        await asyncio.sleep(0.05)
        return sum(r.at_eof() for r in prudy), dict(cesty["b"]._od_uzla)
    internet = Internet()
    assert na_sieti(internet, obsluhy, praca) == (3, {"x": sp.MAX_OD_UZLA})


def test_pretrhnuta_cesta_je_az_posledna_moznost():
    s, _ = dvaja()
    c = sp.CestaIroh(b"s" * 32, [R1, R2], kniznica=object())
    spojenia = sp.Spojenia([c], teraz=lambda: s.cas)

    def mena():
        return [m for m, _ in spojenia._moznosti(kluc("b"), sp.OZNACENIE_SIETE)]
    spojenia.pretrhla_sa(kluc("b"), R1)
    assert mena() == [R2]
    spojenia.pretrhla_sa(kluc("b"), R2)
    assert mena() == [R1, R2]


def test_privelky_ramec_spojenie_skonci():
    async def beh():
        r = asyncio.StreamReader()
        r.feed_data((vy.MAX_SPRAVA + 1).to_bytes(4, "big") + b"x")
        with pytest.raises(sp.ChybaSpojenia):
            await sp.citaj_ramec(Prud(r, r))
    asyncio.run(beh())


# --- čo dostane knižnica iroh ----------------------------------------------------------------------------------------


def falosny_iroh(volania, chyba=None, pocuva=("127.0.0.1:4242", "[::1]:4243")):
    async def connect(adresa, alpn):
        volania.append(("connect", adresa, alpn))
        raise ConnectionError

    async def bind():
        volania.append(("bind",))
        return SimpleNamespace(connect=connect, bound_sockets=lambda: list(pocuva), close=close, accept_next=accept_next)

    async def accept_next():
        return None

    async def close():
        volania.append(("close",))

    class Builder:
        def __getattr__(self, meno):
            if meno == chyba:
                raise AttributeError(meno)
            return bind if meno == "bind" else lambda *a: volania.append((meno, *a))
    return SimpleNamespace(EndpointBuilder=Builder,
                           RelayMode=SimpleNamespace(custom_from_urls=lambda u: ("len tieto", tuple(u))),
                           RelayProtocolVersion=SimpleNamespace(V3="V3"),
                           EndpointId=SimpleNamespace(from_bytes=bytes), EndpointAddr=lambda *a: a)


@pytest.mark.parametrize("ipv6", (True, False))
def test_kniznica_ma_len_nase_rele_slucku_a_ziadnu_priamu_adresu(monkeypatch, ipv6):
    volania = []
    if not ipv6:
        monkeypatch.setattr(sp, "socket", SimpleNamespace(AF_INET6=0, SOCK_DGRAM=0, socket=lambda *a: open("/nie/je")))
    k = sp.KniznicaIroh(falosny_iroh(volania))

    async def beh():
        await k.spusti(b"s" * 32, [R1, R2], [sp.OZNACENIE_SIETE], False)
        with pytest.raises(ConnectionError):
            await k.spoj(b"k" * 32, R1, sp.OZNACENIE_SIETE)
        await k.zavri()
    asyncio.run(beh())
    assert volania[0] == ("apply_minimal",)
    assert [v[1] for v in volania if v[0] == "bind_addr"] == ["127.0.0.1:0", "[::1]:0"][:1 + ipv6] * 2
    assert [v[1] for v in volania if v[0] == "relay_mode"] == [("len tieto", (R1,)), ("len tieto", (R2,))]   # každé relé má bod
    assert [v[1] for v in volania if v[0] == "connect"] == [(b"k" * 32, R1, [])] and volania.count(("close",)) == 2
    # Podpis pri prihlásení na relé platí len preň, na staršie sa dom neprihlási.
    assert volania.count(("min_relay_protocol_version", "V3")) == 2


def test_ked_kniznica_pocuva_aj_mimo_slucky_uzol_sa_odpoji():
    volania = []
    k = sp.KniznicaIroh(falosny_iroh(volania, pocuva=("127.0.0.1:4242", "[::]:4243")))
    with pytest.raises(ChybaSiete) as e:
        asyncio.run(k.spusti(b"s" * 32, [R1], [], False))
    assert e.value.dovod == "adresa" and not k.body and volania[-1] == ("close",)

    async def priame():                                         # priame spojenie si majiteľ zapol sám
        await k.spusti(b"s" * 32, [R1], [], True)
        await k.zavri()
    asyncio.run(priame())


@pytest.mark.parametrize("chyba", ("apply_minimal", "relay_mode", "min_relay_protocol_version", "bind_addr"))
def test_pri_inom_rozhrani_kniznice_sa_uzol_radsej_nespoji(chyba):
    volania = []
    with pytest.raises(ChybaSiete) as e:
        asyncio.run(sp.KniznicaIroh(falosny_iroh(volania, chyba)).spusti(b"s" * 32, [R1], [], False))
    assert e.value.dovod == "kniznica" and ("bind",) not in volania


def test_bez_rele_sa_iroh_nespusti():
    for rele in ([], ["https://rele2.invalid"]):
        with pytest.raises(ChybaSiete, match="centrálou"):
            sp.CestaIroh(b"s" * 32, rele, kniznica=object())


def test_zastupne_meno_rele_sa_nikdy_nehlada():
    """Miesto relé, ktoré nikto neprevádzkuje, drží meno, ktoré neexistuje. Dom sa naň pýtal DNS dva razy za sekundu."""
    c = sp.CestaIroh(b"s" * 32, [R1, "https://rele2.invalid"], kniznica=object())
    assert c.rele == [R1] and [m for m, _ in c.moznosti(kluc("b"), sp.OZNACENIE_SIETE)] == [R1]


# --- HTTPS centrály ------------------------------------------------------------------------------------------------------


def test_centrala_cez_https_overi_kto_vola(monkeypatch):
    async def hned(f, *a):          # SQLite v pamäti patrí jednému vláknu
        return f(*a)
    monkeypatch.setattr(asyncio, "to_thread", hned)
    svet = Podpisany("ab")
    s = Siet(svet, ("a", "centrala"))
    s.uzly["a"].sklad.vloz(*svet.zapis("a"))
    s.uzly["centrala"].sklad.vloz(*svet.zapis("b"))
    moj, poslane = kluc("centrala"), []

    def posli(adresa, hlavicky, bajty):         # strana centrály, ako ju spraví jej webová služba
        poslane.append((hlavicky, bajty))
        kto = sp.https_over(hlavicky, bajty, moj, s.cas)
        return kto and s.uzly["centrala"].odpovedz(kto, bajty)
    c = sp.CestaHttps("https://siet.redimo.sk", par("a-sietovy"), moj, teraz=lambda: s.cas, posli=posli)
    spojenia = sp.Spojenia([c], teraz=lambda: s.cas)
    asyncio.run(rozhovor(spojenia, s, "a", "centrala"))
    s.cas += timedelta(minutes=10)
    assert asyncio.run(rozhovor(spojenia, s, "a", "centrala")).zhoda and s.rovnake()
    # Iný uzol ani skupina touto cestou nejdú.
    assert c.moznosti(kluc("b"), sp.OZNACENIE_SIETE) == [] == c.moznosti(moj, sp.OZNACENIE_SKUPINY)
    h, b = poslane[-1]
    assert sp.https_over(h, b, moj, s.cas) == kluc("a")
    for hlavicky, telo, pre, posun in ((h, b + b" ", moj, 0), (h, b, kluc("b"), 0), (h, b, moj, 6), ({}, b, moj, 0),
                                       ({**h, "Redimo-Kluc": kluc("b")}, b, moj, 0)):
        assert sp.https_over(hlavicky, telo, pre, s.cas + timedelta(minutes=posun)) is None


# --- domáca skupina ---------------------------------------------------------------------------------------------------------


class Domy:
    def __init__(self, mena="ab", kluce=None, **kw):
        self.prislo = {m: [] for m in mena}
        self.domy = {m: sp.Skupina((kluce or {}).get(m, b"k" * 32), kluc(m), clenovia=lambda: {kluc(x) for x in mena},
                                   prijmi=lambda *x, m=m: self.prislo[m].append(x), teraz=lambda: ZACIATOK, **kw)
                     for m in mena}

    def hovor(self, a, b, strata=None):
        g, i = self.domy[a].rozhovor(kluc(b)), 0
        try:
            von = next(g)
            while True:
                dnu, i = self.domy[b].odpovedz(kluc(a), von), i + 1
                if dnu is None or i == strata:
                    return None
                von = g.send(dnu)
        except StopIteration as e:
            return e.value


def test_skupina_doruci_kazdu_spravu_raz_a_poplach_prvy():
    d = Domy()
    for i in range(3):
        d.domy["a"].posli(kluc("b"), b"teplota %d" % i)
    d.domy["a"].posli(kluc("b"), b"voda v pivnici", poplach=True)
    d.domy["b"].posli(kluc("a"), b"som tu")
    assert d.domy["a"].poplach_caka() == [kluc("b")]
    d.hovor("a", "b", strata=1)             # odpoveď aj s potvrdením sa stratila
    assert d.domy["a"].caka(kluc("b")) == 4
    assert d.hovor("a", "b").zhoda and d.domy["a"].caka(kluc("b")) == 0 == d.domy["b"].caka(kluc("a"))
    assert [o for _, o, _ in d.prislo["b"]] == [b"voda v pivnici", b"teplota 0", b"teplota 1", b"teplota 2"]
    assert d.prislo["a"] == [(kluc("b"), b"som tu", False)] and d.domy["a"].poplach_caka() == []


def test_poplach_prejde_aj_po_vycerpani_vlastneho_stropu():
    strop = vy.Strop(lambda: ZACIATOK, na_den=1_000_000)
    d = Domy(strop=strop)
    strop.zapocitaj("iny dom", 700_000, bezne=True)
    d.domy["a"].posli(kluc("b"), b"teplota")
    d.domy["a"].posli(kluc("b"), b"dym", poplach=True)
    d.hovor("a", "b")
    assert [o for _, o, _ in d.prislo["b"]] == [b"dym"] and d.domy["a"].caka(kluc("b")) == 1


def test_cudzi_uzol_nezisti_ze_je_tu_skupina():
    d = Domy(kluce={"b": b"i" * 32})
    d.domy["a"].posli(kluc("b"), b"tajne")
    assert d.hovor("a", "b") is None and d.prislo["b"] == []        # iný kľúč skupiny
    otazka = next(Domy("ac").domy["c"].rozhovor(kluc("a")))
    assert d.domy["a"].odpovedz(kluc("c"), otazka) is None          # správny kľúč, ale nie je člen
    otazka = next(d.domy["a"].rozhovor(kluc("b")))
    assert b"tajne" not in otazka and base64.b64encode(b"tajne") not in otazka
    assert d.domy["a"].odpovedz(kluc("b"), otazka) is None          # odrazená vlastná správa


def test_tok_skupiny_nie_je_v_denniku_ani_v_sieti():
    """Jedným spojením idú dva rozhovory. Skupina nezanechá v sklade siete ani v odpovediach sieti nič."""
    s, _ = dvaja()
    d = Domy()
    obsluhy = {m: {sp.OZNACENIE_SIETE: s.uzly[m].odpovedz, sp.OZNACENIE_SKUPINY: d.domy[m].odpovedz} for m in "ab"}
    d.domy["a"].posli(kluc("b"), b"sprava domov")

    def videne():
        return [tabulky(u.sklad) for u in s.uzly.values()], s.uzly["b"].odpovedz(kluc("a"), ziadost("prehlad"))

    async def praca(cesty):
        spojenia = sp.Spojenia([cesty["a"]], teraz=lambda: s.cas)
        predtym = videne()
        p = await spojenia.rozhovor(kluc("b"), sp.OZNACENIE_SKUPINY, lambda: d.domy["a"].rozhovor(kluc("b")))
        return p, predtym == videne()
    p, rovnake = na_sieti(Internet(), obsluhy, praca)
    assert p.zhoda and rovnake and d.prislo["b"] == [(kluc("a"), b"sprava domov", False)]
