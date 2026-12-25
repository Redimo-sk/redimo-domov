"""Testy pre jadro/siet/vymena.py. Spojenie pod ňou skúša test_siet_spojenie.py.

Falošná sieť v pamäti: správy sa strácajú, opakujú, rozhovory sa striedajú v náhodnom poradí a prerušia sa kdekoľvek.
Náhoda má pevné semienko, čas je vymyslený. Sklady sú skutočné, len nad SQLite. Kľúče slúžia len na skúšku.
"""

import base64
import hashlib
import json
import random
from datetime import datetime, timedelta, timezone

import pytest

from test_siet_sklad import Svet, id, novy_sklad, odchod, stav_tela, tabulky
from test_siet_zapis import CAS, hexa, kod, par, sol, telo, vydany

from siet import uzavierka as uz
from siet import vymena as vy
from siet import zapis
from siet.zapis import proto

ZACIATOK = datetime(2027, 1, 12, 12, tzinfo=timezone.utc)
SPOLOCNE = ("siet_uzavierky", "siet_poverenia", "siet_preukazy", "siet_zapisy", "siet_tela", "siet_odkazy",
            "siet_baliky", "siet_znacky", "siet_tepy")


class Podpisany(Svet):
    """Svet, v ktorom uzávierky naozaj podpísala centrála."""

    def uzavierka(self, den, kluc="pracovny", **zmeny):
        u = self.s.posledna()
        t = telo("uzavierka", cislo=u["cislo"] + 1, predosla=u["id"], den=den, podpisy=[], **zmeny)
        return super().uzavierka(den, podpisy=[uz.podpis(t, par(kluc))], **zmeny)


def kluc(meno):
    return par(f"{meno}-sietovy").jwk["x"]


class Siet:
    """`uzly` sú výmeny podľa mena; `plny` je ten, kto má všetko, čo svet napísal."""

    def __init__(self, svet, mena, semienko=0, plny=None):
        self.cas, self.nahoda, self.uzly, self.opakuje = ZACIATOK, random.Random(semienko), {}, 0
        for m in mena:
            self.pridaj(m, svet.s if m == plny else svet.sklad())

    def pridaj(self, m, sklad, **kw):
        self.uzly[m] = vy.Vymena(sklad, kod(m), par(f"{m}-sietovy"), teraz=lambda: self.cas, **kw)
        return self.uzly[m]

    def kroky(self, a, b, cesta=lambda b: b):
        """Rozhovor po jednej správe. `cesta` môže správu zmeniť alebo zahodiť (None)."""
        g = self.uzly[a].rozhovor(kluc(b))
        try:
            von = next(g)
            while True:
                dnu = cesta(von)
                if dnu and self.nahoda.random() < self.opakuje:     # tá istá žiadosť príde dvakrát
                    self.uzly[b].odpovedz(kluc(a), dnu)
                dnu = dnu and self.uzly[b].odpovedz(kluc(a), dnu)
                dnu = dnu and cesta(dnu)
                if dnu is None:
                    g.close()
                    return None
                yield
                von = g.send(dnu)
        except StopIteration as e:
            return e.value

    def hovor(self, a, b, cesta=lambda b: b):
        g = self.kroky(a, b, cesta)
        try:
            while True:
                next(g)
        except StopIteration as e:
            return e.value

    def kolo(self, susedov=2, cesta=lambda b: b, bez=()):
        """Každý zavolá náhodným susedom, všetky rozhovory sa naraz striedajú."""
        mena = [m for m in self.uzly if m not in bez]
        for u in self.uzly.values():
            u.zmena()
        bezi = [self.kroky(m, s, cesta) for m in mena
                for s in self.nahoda.sample([x for x in mena if x != m], min(susedov, len(mena) - 1))]
        while bezi:
            g = self.nahoda.choice(bezi)
            if next(g, "koniec") == "koniec":
                bezi.remove(g)
        self.cas += timedelta(minutes=10)

    def stavy(self, bez=()):
        """Spoločné tabuľky. Miesto zmazanej správy v téme pozná len ten, kto jej text kedysi mal."""
        stavy = []
        for m, u in self.uzly.items():
            if m not in bez:
                zmazane = [r["id"] for r in u.sklad.db.riadky("SELECT id FROM siet_zapisy WHERE telo_stav='zmazane'")]
                stavy.append({t: [r for r in riadky if t != "siet_odkazy" or not any(i in r for i in zmazane)]
                              for t, riadky in tabulky(u.sklad).items() if t in SPOLOCNE})
        return stavy

    def rovnake(self, bez=()):
        stavy = self.stavy(bez)
        return all(s == stavy[0] for s in stavy)


def balik(svet, meno, obsah):
    """Zápis riešenia s balíkom, ktorý autor má."""
    z = svet.zapis(meno, "riesenie", odtlacok=hashlib.sha256(obsah).hexdigest(), velkost=len(obsah))
    assert svet.s.vloz_balik(obsah).stav == "prijaty"
    return z


def tep(meno, n, uzavierka, hodina=10):
    return zapis.tep(par(f"{meno}-sietovy"), uzol=kod(meno), verzia="2027.1.3",
                     uzavierka=(n, zapis.id_uzavierky(uzavierka)), cas=f"2027-01-12T{hodina:02}:00:00Z")


def ziadost(typ, **polia):
    return proto.canonical(vy.sprava(typ, **polia))


# --- všetci majú po čase to isté -------------------------------------------------------------------------------


def test_ked_maju_to_iste_staci_jedna_otazka():
    svet = Podpisany()
    svet.zapis("a")
    s = Siet(svet, "ab")
    for m in "ab":
        for z in svet.s.dennik(kod("a")):
            s.uzly[m].sklad.vloz(*z)
    s.uzly["a"].sklad.vloz_potvrdenku(s.uzly["b"]._potvrdenka(kod("a"), *svet.s.mam_po(kod("a"))))
    otazky = []
    assert s.hovor("b", "a", lambda b: otazky.append(b) or b).zhoda
    assert len(otazky) == 2 and sum(map(len, otazky)) < 400


@pytest.mark.parametrize("pocet", (3, 6, 10))
def test_po_stratach_a_opakovani_maju_vsetci_to_iste(pocet):
    mena = "abcdefghij"[:pocet]
    svet = Podpisany(mena, dni=4)
    s = Siet(svet, mena, semienko=pocet)
    nahoda, zapisy = s.nahoda, []
    for i in range(4 * pocet):
        m = nahoda.choice(mena)
        zapisy.append((m, svet.zapis(m, nahoda.choice(("sprava", "poznatok", "hlas")), n=1 + i // pocet)))
    zapisy.append(("a", svet.zapis("a", "vymaz", zapis=id(next(z for m, z in zapisy if m == "a")))
                   if any(m == "a" for m, _ in zapisy) else svet.zapis("a")))
    obsah = nahoda.randbytes(150_000)
    zapisy.append(("b", balik(svet, "b", obsah)))
    nahoda.shuffle(zapisy)
    for m, z in zapisy:         # na začiatku má každý len svoje, aj to v náhodnom poradí
        s.uzly[m].sklad.vloz(*z)
    s.uzly["b"].sklad.vloz_balik(obsah)
    s.uzly["c"].sklad.vloz_tep(tep("c", 4, svet.uzavierky[3]), s.cas)

    s.opakuje = 0.1
    for _ in range(12):         # každá dvadsiata správa sa stratí a spojenie sa zavrie
        s.kolo(cesta=lambda b: None if nahoda.random() < 0.05 else b)
    for _ in range(3):
        s.kolo()
    assert s.rovnake()
    assert len(s.stavy()[0]["siet_zapisy"]) == len(zapisy)
    assert s.uzly["c"].sklad.balik(hashlib.sha256(obsah).hexdigest()) == obsah
    assert all(not u.susedia.umlcanych() for u in s.uzly.values())  # strata ani opakovanie nie je vina


def test_staci_ze_vola_len_jeden():
    """Domácnosť za routerom volá centrálu, tá sa jej dovolať nevie. Vymenia si aj tak oboje."""
    svet = Podpisany("ab")
    s = Siet(svet, ("a", "centrala"))
    s.uzly["a"].sklad.vloz(*svet.zapis("a"))
    s.uzly["centrala"].sklad.vloz(*svet.zapis("b"))
    s.hovor("a", "centrala")
    s.cas += timedelta(minutes=10)
    assert s.hovor("a", "centrala").zhoda and s.rovnake()


def test_novy_uzol_sa_predstavi_preukazom_a_dostane_vsetko():
    svet = Podpisany("ab", dni=5)
    zapisy = [svet.zapis("a", n=1 + i) for i in range(5)]
    s = Siet(svet, "a", plny="a")
    novy = vydany("n", do="2031-01-01")
    sklad = novy_sklad()
    sklad.pridaj_preukaz(novy)
    s.pridaj("n", sklad)
    assert s.hovor("n", "a").prijate == 5
    s.cas += timedelta(minutes=10)
    s.hovor("n", "a")
    assert s.uzly["a"].sklad.preukaz(kod("n")) == novy
    assert s.rovnake() and stav_tela(sklad, zapisy[4]) == "mam"


def test_cudzi_uzol_nedostane_nic():
    s = Siet(Podpisany(), "ab")
    cudzi = par("cudzi").jwk["x"]
    b = s.uzly["b"]
    assert json.loads(b.odpovedz(cudzi, ziadost("prehlad")))["dovod"] == "neznamy"
    # Cudzí preukaz predstavený iným kľúčom nepomôže, ani ten bez podpisu centrály.
    for p in (vydany("a"), {**vydany("x", podpisy=("cudzi",)), "sietovy": cudzi}):
        assert json.loads(b.odpovedz(cudzi, ziadost("ahoj", preukaz=p)))["dovod"] == "neznamy"
    for i in range(vy.MAX_NEZNAMYCH):
        b.odpovedz(par(f"cudzi {i}").jwk["x"], ziadost("ahoj", preukaz=None))
    # Ani záplava neznámych neodstaví známeho suseda.
    assert json.loads(b.odpovedz(kluc("a"), ziadost("ahoj", preukaz=None)))["t"] == "ahoj"


# --- prerušenie ------------------------------------------------------------------------------------------------------


def test_balik_pokracuje_kde_sa_prerusil_aj_od_ineho_suseda():
    svet = Podpisany("abc")
    obsah = random.Random(1).randbytes(700_000)
    odtlacok = id_balika = hashlib.sha256(obsah).hexdigest()
    balik(svet, "a", obsah)
    s = Siet(svet, "abc", plny="a")
    s.hovor("b", "a")
    s.hovor("a", "b")
    kuskov = []

    def pretrhne(b):
        if b'"t":"balik"' in b and b'"kusok"' in b:
            kuskov.append(len(b))
            return None if len(kuskov) == 5 else b
        return b
    s.hovor("c", "a", pretrhne)
    assert s.uzly["c"].sklad.balik(odtlacok) is None
    s.cas += timedelta(minutes=10)
    s.uzly["b"]._dobehnute = s.cas
    s.hovor("c", "b", pretrhne)
    assert s.uzly["c"].sklad.balik(id_balika) == obsah
    assert len(kuskov) == -(-len(obsah) // vy.KUSOK) + 1        # znova išiel len stratený kúsok


def test_balik_ktory_kazi_jeden_z_dvoch_susedov_nakoniec_pride():
    svet = Podpisany("abc")
    obsah = random.Random(2).randbytes(150_000)
    balik(svet, "a", obsah)
    s = Siet(svet, "abc", plny="a")
    for m in "bc":
        s.uzly[m].sklad.vloz(*svet.s.dennik(kod("a"))[0])
    s.uzly["b"].sklad.vloz_balik(obsah)
    s.uzly["a"]._dobehnute = s.uzly["b"]._dobehnute = s.cas
    klamar(s, "balik", lambda m: {**m, "kusok": base64.b64encode(b"x" * len(base64.b64decode(m["kusok"]))).decode()})
    kuskov = []
    s.hovor("c", "b", lambda b: kuskov.append(1) or b if b'"kusok"' in b and not kuskov else None if kuskov else b)
    c = s.uzly["c"]
    assert [bytes(r.obsah[:3]) for r in c._rozrobene.values()] == [b"xxx"]
    s.hovor("c", "a")           # doplní zvyšok, spolu to nesedí; vinník sa ešte nepozná, preto od začiatku
    assert c.sklad.balik(hashlib.sha256(obsah).hexdigest()) == obsah and not c.susedia.umlcanych()


def test_dlhy_dennik_po_preruseni_nezacina_odznova():
    svet = Podpisany("ab", dni=6)
    for i in range(60):
        svet.zapis("a", n=1 + i // 10, text="Dlhý text. " * 1000)
    s = Siet(svet, "ab", plny="a")
    poradie = []

    def pretrhne(b):
        poradie.append(len(b))
        return None if len(poradie) % 14 == 0 else b
    kol = 0
    while stav_tela(svet.s, (json.loads(svet.s._koniec(kod("a"))["hlavicka"]), None)) and not s.rovnake():
        s.hovor("b", "a", pretrhne)
        s.cas += timedelta(minutes=10)
        kol += 1
        assert kol < 12
    assert kol > 1
    # Prenieslo sa najviac o jednu dávku na každé prerušenie viac než samotný obsah.
    assert sum(poradie) < 60 * 11_000 * 1.2 + kol * 2 * vy.DAVKA


# --- uzol, ktorý bol mesiac vypnutý --------------------------------------------------------------------------------------


def test_uzol_po_mesiaci_najprv_spracuje_vymazy_a_zmazane_nevrati():
    svet = Podpisany("abcd")
    tajne, bezne, odide = svet.zapis("a"), svet.zapis("a"), svet.zapis("d")
    s = Siet(svet, "abc")
    for _ in range(4):
        s.kolo()
    for m in "abc":
        for z in (tajne, bezne, odide):
            s.uzly[m].sklad.vloz(*z)
    # c je mesiac vypnutý, ostatní zatiaľ jeden text zmažú a uzol d odíde.
    for i in range(30):
        u = svet.uzavierka(f"2027-01-{i + 2:02}")
        for m in "ab":
            s.uzly[m].sklad.pridaj_uzavierku(u, u["den"])
    s.uzly["a"].sklad.vloz(*svet.zapis("a", "vymaz", zapis=id(tajne)))
    s.uzly["a"].sklad.prijmi_odchod(odchod("d"))
    s.cas += timedelta(days=30)
    s.kolo(bez="c")
    s.kolo(bez="c")
    # Kým nedobehol, svoj starý text nevydá, len povie, že sa má prísť neskôr.
    c = s.uzly["c"]
    assert json.loads(c.odpovedz(kluc("b"), ziadost("tela", ids=[id(tajne)], dolezite=False)))["dovod"] == "neskor"
    typy = []
    s.hovor("c", "b", lambda b: typy.append(json.loads(b)["t"]) or b)
    assert typy.index("odchody") < typy.index("uzavierky") < typy.index("idcka") < typy.index("zapisy")
    assert c.dobehol
    for _ in range(3):
        s.kolo()
    assert s.rovnake()
    for u in s.uzly.values():
        assert stav_tela(u.sklad, tajne) == "zmazane" and stav_tela(u.sklad, bezne) == "mam"
        assert kod("d") not in str({t: r for t, r in tabulky(u.sklad).items() if t != "siet_znacky"})


# --- sused, ktorý klame -------------------------------------------------------------------------------------------------


def klamar(s, typ, uprav):
    """Odpovede uzla b na `typ` sú podvrhnuté."""
    pravda = s.uzly["b"].odpovedz

    def odpovedz(kto, bajty):
        von = pravda(kto, bajty)
        m = von and json.loads(von)
        return proto.canonical(uprav(m)) if m and m["t"] == typ else von
    s.uzly["b"].odpovedz = odpovedz


def _podvrh_podpis(m):
    m["zapisy"][0][0]["cas"] = "2027-01-12T11:00:00Z"
    return m


def _podvrh_text(m):
    for t in m["tela"].values():
        t["text"] = "Podvrhnutý text."
    return m


def _podvrh_uzavierka(m):
    """Uzávierka, ktorá by zmazala domácnosť a, podpísaná cudzím kľúčom."""
    from siet import preukaz as pr
    t = {**m["veci"][0], "odchody": [pr.znacka(kod("a"), par("a-obnovovaci").jwk["x"])], "podpisy": []}
    return {**m, "veci": [{**t, "podpisy": [uz.podpis(t, par("cudzi"))]}]}


@pytest.mark.parametrize("typ, uprav", [
    ("zapisy", _podvrh_podpis),
    ("tela", _podvrh_text),
    ("uzavierky", _podvrh_uzavierka),
    ("zapisy", lambda m: {**m, "zapisy": m["zapisy"] * 2, "nemam": [hexa("nikto nechcel")]}),
    ("idcka", lambda m: {**m, "navyse": 1}),
    ("ahoj", lambda m: {**m, "odtlacok": "nie"}),
    ("prehlad", lambda m: vy.sprava("poverenia", veci=[])),
    ("odchody", lambda m: {**m, "dalej": "0" * 64}),
    ("tepy", lambda m: {**m, "veci": [{"cokolvek": 1}]}),
    ("balik", lambda m: {**m, "kusok": base64.b64encode(b"x" * (vy.KUSOK + 1)).decode()}),
    ("balik", lambda m: {**m, "kusok": base64.b64encode(b"x" * m["velkost"]).decode()}),
    ("balik", lambda m: {**m, "kusok": "nie je to base64"}),
])
def test_klamarovi_sa_nic_neuveri_a_na_cas_sa_mu_neodpoveda(typ, uprav):
    svet = Podpisany("abcd")
    svet.zapis("d")
    balik(svet, "d", b"poctivy balik " * 40)
    s = Siet(svet, "abc", plny="b")
    s.uzly["b"].sklad.vloz_tep(tep("d", 1, svet.uzavierky[0]), s.cas)
    s.uzly["b"].sklad.prijmi_odchod(odchod("c"))
    svet.uzavierka("2027-01-02")
    s.uzly["b"]._dobehnute = s.cas
    pravda = s.uzly["b"].odpovedz
    klamar(s, typ, uprav)
    a = s.uzly["a"]
    assert s.hovor("a", "b").dovod == "nezmysel"
    assert a.sklad.preukaz(kod("a")) and all(t["text"] != "Podvrhnutý text." for h, t in a.sklad.dennik(kod("d"))
                                             if t and h["druh"] == "sprava")
    assert a.susedia.mlci(kluc("b")) and a.odpovedz(kluc("b"), ziadost("ahoj", preukaz=None)) is None
    assert s.hovor("a", "b").dovod == "mlci"
    # Trest skončí a opravený sused dá všetko.
    s.uzly["b"].odpovedz, s.cas = pravda, s.cas + timedelta(minutes=11)
    s.uzly["b"]._dobehnute = s.cas
    s.hovor("a", "b")
    s.cas += timedelta(hours=2)
    s.hovor("a", "b")
    assert s.rovnake(bez="c")


def test_opakovany_nezmysel_umlci_na_dlhsie():
    s = Siet(Podpisany(), "ab")
    a = s.uzly["a"]
    for cakanie in (timedelta(minutes=10), timedelta(hours=1), timedelta(hours=24), timedelta(hours=24)):
        assert a.odpovedz(kluc("b"), b"\xff nezmysel") is None
        s.cas += cakanie - timedelta(seconds=1)
        assert a.odpovedz(kluc("b"), ziadost("ahoj", preukaz=None)) is None
        s.cas += timedelta(seconds=1)
        assert a.odpovedz(kluc("b"), ziadost("ahoj", preukaz=None))


@pytest.mark.parametrize("bajty", (
    b"", b"[]", b"{}", b"1" * 10, b'{"v":1,"t":"ahoj"}', b'{"v":1,"t":"neznamy"}', b'{"v":1,"t":["ahoj"]}',
    b'{"v":1,"t":"tela","ids":[],"dolezite":true}', b"[" * 100_000, b" " * (vy.MAX_SPRAVA + 1),
    b'{"v":1,"t":"obrat","cislo":0,"odpoved":null,"navyse":0}'))
def test_nespravna_ziadost_ostane_bez_odpovede(bajty):
    s = Siet(Podpisany(), "ab")
    assert s.uzly["a"].odpovedz(kluc("b"), bajty) is None and s.uzly["a"].susedia.mlci(kluc("b"))


def test_novsia_verzia_nie_je_nezmysel():
    s = Siet(Podpisany(), "ab")
    von = s.uzly["a"].odpovedz(kluc("b"), b'{"v":2,"t":"nieco","ine":1}')
    assert json.loads(von) == {"v": 1, "t": "nie", "dovod": "verzia"} and not s.uzly["a"].susedia.mlci(kluc("b"))


def test_kto_posiela_privela_sprav_stichne():
    s = Siet(Podpisany(), "abc")
    a, otazka = s.uzly["a"], ziadost("ahoj", preukaz=None)
    assert all(a.odpovedz(kluc("b"), otazka) for _ in range(vy.MAX_SPRAV))
    assert a.odpovedz(kluc("b"), otazka) is None and a.susedia.mlci(kluc("b"))
    assert a.odpovedz(kluc("c"), otazka)


def test_ina_retaz_uzavierok_sa_nahlasi_a_nic_nezmaze():
    svet = Podpisany("ab")
    svet.zapis("a")
    s = Siet(svet, "ab")
    s.uzly["b"].sklad.vloz(*svet.zapis("b"))
    svet.uzavierka("2027-01-02")
    for m, den in (("a", "2027-01-02"), ("b", "2027-01-03")):
        t = telo("uzavierka", cislo=2, predosla=zapis.id_uzavierky(svet.uzavierky[0]), den=den, podpisy=[])
        s.uzly[m].sklad.pridaj_uzavierku({**t, "podpisy": [uz.podpis(t, par("pracovny"))]}, den)
    predtym = s.uzly["a"].sklad.posledna()["id"]
    s.hovor("a", "b")
    assert s.uzly["a"].ina_uzavierka == 2 and s.uzly["a"].sklad.posledna()["id"] == predtym
    assert not s.uzly["a"].susedia.umlcanych()
    assert len(s.uzly["a"].sklad.dennik(kod("b"))) == 1         # zápisy si vymieňajú ďalej


# --- relé, ktoré zahadzuje len tep centrály ----------------------------------------------------------------------------------


def test_tep_centraly_dojde_aj_ked_ho_jedno_rele_zahadzuje():
    svet = Podpisany("abc")
    s = Siet(svet, ("centrala", *"abc"))
    t = tep("centrala", 1, svet.uzavierky[0])
    s.uzly["centrala"].sklad.vloz_tep(t, s.cas)
    s.uzly["b"].sklad.vloz(*svet.zapis("b"))

    def zahadzuje(b):
        return None if t["sig"].encode() in b else b
    for _ in range(3):
        s.hovor("a", "centrala", zahadzuje)
        s.cas += timedelta(minutes=10)
    assert s.uzly["a"].sklad.tep(kod("centrala")) is None
    s.hovor("c", "centrala")                # iný uzol ide iným relé
    s.hovor("a", "c")
    assert s.uzly["a"].sklad.tep(kod("centrala")) == t
    for _ in range(4):
        s.kolo(susedov=3)
    assert s.rovnake()


# --- strop prenosu a miesta -------------------------------------------------------------------------------------------------------


def test_po_vycerpani_prenosu_idu_uz_len_dolezite_veci():
    svet = Podpisany("ab")
    text, hlas = svet.zapis("a"), svet.zapis("a", "hlas")
    s = Siet(svet, "a", plny="a")
    s.uzly["a"]._dobehnute = s.cas
    b = s.pridaj("b", svet.sklad())
    b.strop.zapocitaj("iny sused", vy.PRENOS_DENNE * 7 // 10, bezne=True)
    s.hovor("b", "a")
    assert stav_tela(b.sklad, hlas) == "mam" and stav_tela(b.sklad, text) == "chyba"
    # Reštart služby strop nevynuluje, nový deň áno.
    b = s.pridaj("b", b.sklad, strop=vy.Strop(lambda: s.cas, stav=b.strop.stav()))
    s.hovor("b", "a")
    assert stav_tela(b.sklad, text) == "chyba"
    s.cas += timedelta(days=1)
    s.uzly["a"]._dobehnute = s.cas
    s.hovor("b", "a")
    assert stav_tela(b.sklad, text) == "mam"


def test_cudzie_ziadosti_neminu_cely_prenos():
    strop = vy.Strop(lambda: ZACIATOK, na_den=100_000_000)
    for i in range(10):
        if strop.smie_bezne(i, cudzim=True):
            strop.zapocitaj(i, 8_000_000, bezne=True, cudzim=True)
    assert not strop.smie_bezne("dalsi", cudzim=True) and strop.smie_bezne("dalsi")
    strop.zapocitaj("sam", 25_000_000)
    assert not strop.smie("sam") and strop.smie("dalsi")        # jeden sused najviac štvrtinu
    assert vy.Strop(lambda: ZACIATOK, na_den=None).smie("ktokolvek")


@pytest.mark.parametrize("podiel, ma_hlas", ((0.85, True), (1.0, False)))
def test_plny_disk(podiel, ma_hlas):
    svet = Podpisany("ab", dni=2)
    text, hlas = svet.zapis("a"), svet.zapis("a", "hlas")
    s = Siet(svet, "a", plny="a")
    s.uzly["a"]._dobehnute = s.cas
    miesto = [podiel * vy.MIESTO]
    b = s.pridaj("b", svet.sklad(uzavierok=1), strop=vy.Strop(lambda: s.cas, miesto=lambda: miesto[0]))
    s.hovor("b", "a")
    assert b.sklad.posledna()["cislo"] == 2                      # čas siete beží ďalej, len tak sa miesto uvoľní
    assert (b.sklad._zapis(id(hlas)) is not None) == ma_hlas
    assert not ma_hlas or stav_tela(b.sklad, text) == "chyba"


# --- potvrdenky a koniec denníka ---------------------------------------------------------------------------------------------------------


def test_ulozene_v_sieti_az_po_troch_potvrdeniach():
    svet = Podpisany("abcd", dni=2)
    s = Siet(svet, "abcd")
    a = s.uzly["a"]
    zapisy = [svet.zapis("a", n=1), balik(svet, "a", b"obsah balika")]
    for z in zapisy:
        a.sklad.vloz(*z)
    a.sklad.vloz_balik(b"obsah balika")
    assert a.caka() == {"pocet": 2, "od": "2027-01-01"}
    for i, m in enumerate("bcd"):
        for _ in range(2):
            s.hovor(m, "a")
            s.hovor("a", m)
            s.cas += timedelta(minutes=10)
        assert a.sklad.ulozene_v_sieti(kod("a"), kod("a"), 2) == (i == 2)
        assert a.caka()["pocet"] == (0 if i == 2 else 2)
    assert len(a.sklad.potvrdili(hashlib.sha256(b"obsah balika").hexdigest(), kod("a"))) == 3
    assert a.caka() == {"pocet": 0, "od": None}


def test_v_malej_sieti_staci_potvrdenie_vsetkych_ostatnych():
    """Prvé dva domy by inak po týždni hlásili, že ich zápis nikto neuložil, a nemali by ako pomôcť."""
    svet = Podpisany("ab")
    s = Siet(svet, "ab")
    a = s.uzly["a"]
    a.sklad.vloz(*svet.zapis("a"))
    assert a.caka()["pocet"] == 1
    for _ in range(2):
        s.hovor("b", "a")
        s.hovor("a", "b")
        s.cas += timedelta(minutes=10)
    assert a.caka() == {"pocet": 0, "od": None} and not a.sklad.ulozene_v_sieti(kod("a"), kod("a"), 1)
    sam = Siet(Podpisany("a"), "a").uzly["a"]
    sam.sklad.vloz(*svet.zapis("a"))
    assert sam.caka() == {"pocet": 0, "od": None}                       # potvrdiť to nemá kto


def test_cudzia_potvrdenka_sa_neprijme():
    svet = Podpisany("abc")
    s = Siet(svet, "abc")
    s.uzly["a"].sklad.vloz(*svet.zapis("a"))
    s.hovor("b", "a")
    falosna = s.uzly["c"]._potvrdenka(kod("a"), *s.uzly["a"].sklad.mam_po(kod("a")))
    klamar(s, "potvrdenky", lambda m: {**m, "veci": [falosna]})
    s.hovor("a", "b")
    assert s.uzly["a"].susedia.mlci(kluc("b")) and s.uzly["a"].caka()["pocet"] == 1


def test_uzol_po_strate_disku_dostane_svoj_dennik_a_vie_kde_pokracovat():
    svet = Podpisany("abcd")
    zapisy = [svet.zapis("a") for _ in range(3)]
    stvorice = svet.s.stvorice()
    listy = [zapis.list_stromu(*x) for x in stvorice]
    u = svet.uzavierka("2027-01-02", koren=zapis.koren(listy), listov=len(listy))
    s = Siet(svet, "bcd")
    for m in "bcd":
        for z in zapisy:
            s.uzly[m].sklad.vloz(*z)
        assert s.uzly[m].sklad.pridaj_listy(2, stvorice).stav == "prijaty"
        s.uzly[m]._dobehnute = s.cas
    a = s.pridaj("a", svet.sklad(uzavierok=0))
    s.hovor("a", "b")
    assert [t for _, t in a.sklad.dennik(kod("a"))] == [t for _, t in zapisy]
    assert a._mam_listy() == 2 and a.sklad.posledna()["id"] == zapis.id_uzavierky(u)
    vyzva, odpovede, dokaz = sol("vyzva po obnove"), [], None
    for m in "bcd":
        g = a.zisti_koniec(kluc(m), vyzva)
        with pytest.raises(StopIteration) as koniec:
            g.send(s.uzly[m].odpovedz(kluc("a"), next(g)))
        p, h, dokaz = koniec.value.value
        odpovede.append((p, h))
    assert a.sklad.obnov_koniec(kod("a"), vyzva, odpovede, dokaz) == 3
    assert a.sklad.priprav(kod("a"), "sprava", telo("sprava"), CAS)["cislo"] == 4


# --- otočenie úloh ---------------------------------------------------------------------------------------------------------------------------


def test_zopakovana_sprava_pri_otoceni_nic_nepokazi():
    s = Siet(Podpisany(), "ab")
    b = s.uzly["b"]
    prva = b.odpovedz(kluc("a"), ziadost("obrat", cislo=0, odpoved=None))
    assert json.loads(prva)["ziadost"]["t"] == "ahoj"
    odpoved = json.loads(s.uzly["a"].odpovedz(kluc("b"), proto.canonical(json.loads(prva)["ziadost"])))
    druha = ziadost("obrat", cislo=1, odpoved=odpoved)
    assert b.odpovedz(kluc("a"), druha) == b.odpovedz(kluc("a"), druha)
    # Správa mimo poradia otáčanie len skončí, odpoveď na nič je nezmysel.
    assert json.loads(b.odpovedz(kluc("a"), ziadost("obrat", cislo=7, odpoved=None)))["ziadost"] is None
    b.odpovedz(kluc("a"), ziadost("obrat", cislo=0, odpoved=None))
    assert b.odpovedz(kluc("a"), ziadost("obrat", cislo=1, odpoved=None)) is None
