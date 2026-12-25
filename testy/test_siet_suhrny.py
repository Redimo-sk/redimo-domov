"""Testy pre jadro/siet/suhrny.py: výpočet úseku zo skladu, výbor, námietka, váha hodnotiteľa z iného úseku a hlasy.

Hodnotenie je skutočné, na rozdiel od `Delena`, kde je vymyslené. Hranice počtu domov sú zmenšené.
"""

import json
from datetime import timedelta

import pytest

import test_siet_useky as tu
import test_siet_vymena as tv
from test_siet_sklad import id, odchod
from test_siet_useky import Delena, odmietne, po_useky, vyvazene
from test_siet_zapis import hexa, kod, par, telo

from siet import hodnotenie as ho
from siet import rada as ra
from siet import sklad as sk
from siet import suhrny as su
from siet import useky as us
from siet import uzavierka as uz
from siet import zapis
from siet.zapis import ChybaSiete, proto

male = tu.male


class Pravda(Delena):
    """Sieť, v ktorej sa hodnotenie naozaj počíta: najprv celé, po delení po úsekoch."""

    def __init__(self, uzly, **kw):
        self.tabulka, self.podvrh = None, {}        # {úsek: funkcia, ktorou výbor súhrn zmení}
        super().__init__(uzly, **kw)

    def cela(self, den, predosla):
        """Dnešný výpočet jediného úseku, s ktorým sa porovnáva."""
        s, n = self.s, self.s.posledna()["cislo"]
        return ho.vypocitaj(
            [z for u in s._ids() for z in s.dennik(u)], den=den, centrala=s.centrala, predosla=predosla,
            uzavierky={t["cislo"]: t for t in self.uzavierky[:n]},
            preukazy={u: [json.loads(r["preukaz"]) for r in s._preukazy(u)] for u in s.uzly() if u != kod("centrala")})

    def zoznamy(self, kde):
        if kde != (0, 0):
            z = su.spocitaj(self.s, kde).zoznamy
            return self.podvrh[kde[0]](z) if kde[0] in self.podvrh else z
        return self.jediny

    def dalsia(self, den=None, **kw):
        if not self.s.delenie()["dalsie"]:
            v = self.cela(den or self.den.isoformat(), self.tabulka)
            self.tabulka = v.tabulka
            miesta = {u: self.s.miesto(u) or 0 for u in v.uzly}
            self.jediny = {"tabulka": v.tabulka, "vybor": us.kandidati({u: x.hodnotenie for u, x in v.uzly.items()}, miesta),
                           "hodnotenia": [ho.udaj(x, "A" * 22) for x in v.uzly.values()]}
            if len(self.uzavierky) > 1:             # druhá uzávierka určuje miesta domov, má byť všade rovnaká
                kw["hodnotenie"] = proto.odtlacok(v.tabulka)
            t = super().dalsia(den, **kw)
            self.s.vlastny_katalog(su.polozky_katalogu(self.s, v, t["den"]))
            return t
        return super().dalsia(den, **kw)

    def zaznamenaj(self, s):
        if not us.delenie(self.uzavierky[-1])["bity"]:
            s.pridaj_zoznam(zapis.id_uzavierky(self.uzavierky[-1]), "tabulka", self.tabulka, vlastny=True)
        super().zaznamenaj(s)

    def udaje_uzla(self, m, n=None):
        """Údaj uzla zo súhrnu uzávierky `n`, predvolene poslednej."""
        return self.s._dokaz_uzla(n or len(self.uzavierky), kod(m), "hodnotenia")[0]


def riesenie(svet, meno, nazov="Svitanie", balik=None):
    """Riešenie a rozhodnutie centrály, ktorá ho prijala."""
    z = svet.zapis(meno, "riesenie", nazov=nazov, odtlacok=balik or hexa(f"{meno} {nazov}"))
    svet.zapis("centrala", "rozhodnutie", vec=id(z))
    return z


def dva_useky(predpona, pocet=14, **kw):
    """Svet s dvoma úsekmi; `doma` je úsek prvého domu. Prvý a posledný dom majú prijaté riešenie, ktoré ostatní hodnotili.
    Jediný `tichy` z druhého úseku ešte nehodnotil nič."""
    svet = Pravda(vyvazene(predpona, pocet, 1), **kw)
    prve = [riesenie(svet, m) for m in (svet.mena[0], svet.mena[-1])]
    svet.balik, svet.doma, svet.inde, svet.tichy = prve[0][1]["odtlacok"], svet.mena[::2], svet.mena[1::2], svet.mena[5]
    for m in svet.mena:
        for z in prve if m != svet.tichy else ():
            if z[0]["uzol"] != kod(m):
                svet.zapis(m, "hodnotenie", odtlacok=z[1]["odtlacok"], znamka=5, dovod="pomaha")
    svet.zapis(svet.tichy)
    return svet


# --- výpočet ------------------------------------------------------------------------------------------------------


def test_v_den_delenia_ma_kazdy_uzol_to_iste_hodnotenie_ako_v_jedinom_useku(male):
    svet = dva_useky("p")
    svet.dalsia("2027-02-05")
    while us.delenie(svet.uzavierky[-1])["dalsie"] == 0:
        svet.dalsia()
    cela = svet.cela(svet.uzavierky[-1]["den"], svet.tabulka)       # akoby sa sieť nerozdelila
    svet.dalsia()
    assert us.delenie(svet.uzavierky[-1])["bity"] == 1 and len(svet.suhrny) == 2
    for m in svet.mena:
        _, _, hodnotenie, uroven, vaha, cinnych, od = svet.udaje_uzla(m)
        u = cela.uzly[kod(m)]
        assert (hodnotenie, uroven, vaha, cinnych, od) == (u.hodnotenie, u.uroven, u.vaha, u.cinnych, u.od), m
    assert svet.udaje_uzla(svet.mena[0])[2] > svet.udaje_uzla(svet.mena[1])[2] > 0
    tabulky = [x["tabulka"] for _, x in svet.suhrny.values()]       # známky zvonka majú váhu v tabuľke úseku
    znamky = {b: x for t in tabulky for b, x in t["hodnotenia"].items()}        # aj dvojica, ktorá sa hodnotí navzájom
    assert znamky == cela.tabulka["hodnotenia"] and len({x[0] for b in znamky.values() for x in b.values()}) == 2
    assert {u for t in tabulky for u in t["cudzi"]} == {kod(m) for m in svet.mena if m != svet.tichy} and not {
        u for t in tabulky for u in t["cudzi"] if u in t["uzly"]}


def test_tabulka_sa_da_poslat_po_riadkoch(male):
    svet = dva_useky("p")
    po_useky(svet, 1)
    for _, x in svet.suhrny.values():
        assert ho.zloz(ho.rozloz(x["tabulka"])[::-1]) == x["tabulka"]
    a, b = [x["tabulka"] for _, x in svet.suhrny.values()]
    uzol, bez = kod(svet.mena[0]), us.tabulka_bez(a if kod(svet.mena[0]) in a["uzly"] else b, kod(svet.mena[0]))
    cela = a if uzol in a["uzly"] else b
    assert uzol not in json.dumps(bez) and us.odtlacok_tabulky(ho.zloz(ho.rozloz(bez))) == us.odtlacok_tabulky(cela)
    assert us.odtlacok_tabulky({**bez, "zmazane": {}}) != us.odtlacok_tabulky(cela) == us.odtlacok_tabulky(dict(cela))
    spolu = ho.spoj_tabulky([a, b])
    assert set(spolu["uzly"]) == {kod(m) for m in svet.mena} and ho.spoj_tabulky([b, a]) == spolu
    assert ho.zloz([["neznama", "x", 1]]) is None and ho.zloz([1]) is None and ho.spoj_tabulky([]) is None
    assert ho.zloz([["", "uzly", 1]]) is None and ho.zloz([["", "v", {}]]) is None


def zivy_dom(svet, meno):
    """Sklad domu so všetkým, čo mu jeho úsek dá: denníky, cudzie zápisy aj súhrny posledných dní so zoznamami."""
    s = svet.dom(meno)
    zapisy = [z for m in ("centrala", *svet.mena) for z in svet.s.dennik(kod(m))]
    for z in sorted(zapisy, key=lambda z: z[0]["druh"] != "riesenie"):
        s.vloz(*z)
    for _ in range(2):
        for z in zapisy:
            s.vloz_cudzi(*z)
    s.dopln_cudzie([(r["id"], r["zaradeny"], r["ciel"]) for r in svet.s.cudzie(s.drzane()[0])])      # to povie sused
    dorovnaj(svet, s)
    return s


def dorovnaj(svet, s):
    kde, = s.drzane()
    for u, b in svet.s.katalogy():                      # katalóg má každý celý
        s.pridaj_katalog(*svet.s.katalog_useku(u, b))
    for i in s.chybaju_polozky():
        s.pridaj_polozku(*svet.s.polozka(i))
    for t in svet.uzavierky:
        if s.posledna()["cislo"] < t["cislo"]:
            assert s.pridaj_uzavierku(t, t["den"]).stav == "prijaty"
        b = us.delenie(t)["bity"]
        r = b and svet.s.zaradeny_suhrn(t["cislo"], us.usek(s.miesto(s.uzol), b))
        if r:
            s.pridaj_suhrn(json.loads(r["suhrn"]), json.loads(r["podpisy"]), json.loads(r["cesta"]))
            for strom in (*us.ZOZNAMY, "tabulka"):
                s.pridaj_zoznam(r["id"], strom, svet.s.zoznam(r["id"], strom))
    return s


def test_znamka_z_ineho_useku_sa_rata_len_s_dokazom_vahy(male):
    svet = dva_useky("p")
    po_useky(svet, 1)
    autor, hodnoti = svet.doma[1], svet.tichy
    nove = riesenie(svet, autor, "Súmrak")
    svet.dalsia()
    znamka = svet.zapis(hodnoti, "hodnotenie", odtlacok=nove[1]["odtlacok"], znamka=5, dovod="pomaha")
    s = zivy_dom(svet, svet.doma[0])
    kde, = s.drzane()
    assert s._zapis(id(znamka))["stav"] == "cudzi" and s.uzavierka_vahy(kod(hodnoti)) == 0
    bez = su.spocitaj(s, kde)
    assert id(znamka) not in {i for i, _ in bez.zoznamy["cudzie"]}
    assert not bez.zoznamy["tabulka"]["hodnotenia"].get(nove[1]["odtlacok"])
    n = len(svet.uzavierky) - 1
    udaj, dokaz = svet.s._dokaz_uzla(n, kod(hodnoti), "hodnotenia")
    assert s.pridaj_vahu(udaj, dokaz).stav == "prijaty"
    s_dokazom = su.spocitaj(s, kde)
    assert [id(znamka), n] in s_dokazom.zoznamy["cudzie"] and s_dokazom.zoznamy["tabulka"]["cudzi"][kod(hodnoti)] == [
        n, udaj[4], udaj[3]]
    assert s_dokazom.zoznamy["tabulka"]["hodnotenia"][nove[1]["odtlacok"]] == {id(znamka): [udaj[4], 5, 1]}
    assert s_dokazom.suhrn["tabulka"] != bez.suhrn["tabulka"]
    # Kto má navyše neskorší dôkaz alebo zápis, z tých istých zoznamov zopakuje presne to isté.
    s.pridaj_suhrn(s_dokazom.suhrn, [us.podpis_suhrnu(s_dokazom.suhrn, par(f"{m}-podpisovy")) for m in svet.doma])
    for strom, zoznam in s_dokazom.zoznamy.items():
        assert s.pridaj_zoznam(us.id_suhrnu(s_dokazom.suhrn), strom, zoznam).stav == "prijaty"
    s.vloz(*svet.zapis(autor, "poznatok"))
    s.vloz_cudzi(*svet.zapis(svet.inde[3], "hodnotenie", odtlacok=nove[1]["odtlacok"], znamka=1, dovod="ine"))
    assert su.zopakuj(s, s_dokazom.suhrn).suhrn == s_dokazom.suhrn != su.spocitaj(s, kde).suhrn


def test_vzajomne_hodnotenie_dvojice_z_dvoch_usekov_ma_polovicu(male):
    svet = dva_useky("p")
    a, b = svet.mena[0], svet.mena[-1]              # hodnotili sa navzájom, každý je v inom úseku
    po_useky(svet, 1)
    p = {"den": svet.uzavierky[-1]["den"], "uzavierky": {t["cislo"]: t for t in svet.uzavierky}, "centrala": svet.s.centrala}
    kde = us.usek(svet.s.miesto(kod(a)), 1), 1
    zapisy = [z for m in ("centrala", *svet.doma) for z in svet.s.dennik(kod(m))] + [
        z for z in svet.s.dennik(kod(b)) if id(z) in {r["id"] for r in svet.s.cudzie(kde)}]
    p["preukazy"] = {kod(m): [json.loads(svet.s._preukazy(kod(m))[0]["preukaz"])] for m in svet.doma}
    cudzi, b_balik = {kod(b): [5, 1000, "novy"]}, hexa(f"{b} Svitanie")

    def vaha(**kw):
        t = ho.vypocitaj(zapisy, cudzi=cudzi, **p, **kw).tabulka
        i = next(i for i, x in svet.s._ids().items() if i == kod(b))
        znamka = next(id(z) for z in svet.s.dennik(i) if z[0]["druh"] == "hodnotenie" and z[1]["odtlacok"] == svet.balik)
        return t["hodnotenia"][svet.balik][znamka][0]
    assert (vaha(), vaha(cudzie_baliky={b_balik: kod(b)}), vaha(cudzie_baliky={b_balik: kod(svet.inde[2])})) == (1000, 500, 1000)


def test_v_useku_musi_rozhodnutie_uviest_zapis_alebo_uzol(male):
    """V úseku nevidno, že to isté riešenie ponúka aj niekto odinakiaľ. Body by inak dostali obaja."""
    svet = Pravda(vyvazene("p", 14, 1))
    a, zlodej = svet.mena[0], svet.mena[1]
    for m in svet.mena:
        svet.zapis(m)
    for m in (a, zlodej):
        svet.zapis(m, "riesenie", odtlacok=hexa("ten istý"))
    svet.zapis("centrala", "rozhodnutie", vec=hexa("ten istý"))
    po_useky(svet, 1)
    assert svet.udaje_uzla(a)[2:4] == svet.udaje_uzla(zlodej)[2:4]
    svet.zapis("centrala", "rozhodnutie", vec=hexa("ten istý"), uzol=kod(a))
    svet.dalsia()
    assert svet.udaje_uzla(a)[2] > svet.udaje_uzla(zlodej)[2]


# --- výbor a námietka --------------------------------------------------------------------------------------------------


@pytest.fixture
def usek(male):
    """(svet, sklady výboru domáceho úseku podľa kódu, číslo úseku)."""
    svet = dva_useky("p")
    po_useky(svet, 1)
    u = us.usek(svet.s.miesto(kod(svet.doma[0])), 1)
    vybor = svet.s.vybor(u)
    return svet, {x: zivy_dom(svet, m) for m in svet.doma for x in [kod(m)] if x in vybor}, u


def podpisuj(svet, kto):
    """Podpisovač člena: na jedno číslo uzávierky podpíše jediný súhrn."""
    meno, dal = next(m for m in svet.mena if kod(m) == kto), {}

    def f(s):
        return us.podpis_suhrnu(s, par(f"{meno}-podpisovy")) if dal.setdefault(s["uzavierka"], s) == s else None
    return f


def test_vybor_sa_zhodne_na_suhrne_aj_ked_nema_kazdy_rovnake_zapisy(usek):
    svet, sklady, u = usek
    assert len(sklady) == us.VYBOR
    mena, n = list(sklady), len(svet.uzavierky) + 1
    neskory = svet.zapis(svet.doma[2], "poznatok")          # dostal ho len jeden, a ten nenavrhuje
    sklady[mena[3]].vloz(*neskory)
    prvy = su.clen(sklady[mena[0]], u, podpisuj(svet, mena[0]))
    assert prvy and su.clen(sklady[mena[1]], u, podpisuj(svet, mena[1]), navrhuje=False) is None     # návrh ešte nemá
    podpisy = {}
    for k in mena[1:]:
        s = sklady[k]
        r = sklady[mena[0]].navrhy(n, u)[0]
        s.pridaj_suhrn(json.loads(r["suhrn"]), json.loads(r["podpisy"]))
        for strom in (*us.ZOZNAMY, "tabulka"):
            s.pridaj_zoznam(r["id"], strom, sklady[mena[0]].zoznam(r["id"], strom))
        assert su.clen(s, u, podpisuj(svet, k)) == prvy, k
        podpisy[k] = json.loads(s.navrhy(n, u)[0]["podpisy"])
    vsetky = [p for x in podpisy.values() for p in x]
    p = svet.uzavierky[-1]
    predosle = [(json.loads(svet.s.zaradeny_suhrn(c, x)["suhrn"]), svet.s.zoznam(svet.s._id_zoznamov(c, x), "vybor"))
                for c, x in svet.s.predosle((u, 1))]
    kluce = {kod(m): par(f"{m}-podpisovy").jwk["x"] for m in svet.mena}
    assert len(uz.over_kandidata(p, prvy, vsetky, predosle, kluce)) == us.VYBOR
    odmietne("podpisy", uz.over_kandidata, p, prvy, vsetky[:3], predosle, kluce)
    assert neskory[0]["uzol"] in {x[1] for x in sklady[mena[3]].stvorice((u, 1))}
    assert su.clen(zivy_dom(svet, svet.inde[0]), u, podpisuj(svet, kod(svet.inde[0]))) is None       # nie je vo výbore


def odovzdaj(zdroj, ciel, u, n):
    """Návrhy súhrnu aj so zoznamami, ako ich roznesie výmena."""
    for r in zdroj.navrhy(n, u):
        ciel.pridaj_suhrn(json.loads(r["suhrn"]), json.loads(r["podpisy"]))
        for strom in (*us.ZOZNAMY, "tabulka"):
            if (zoznam := zdroj.zoznam(r["id"], strom)) is not None:
                ciel.pridaj_zoznam(r["id"], strom, zoznam)


def test_text_ktory_este_nedorazil_suhrn_vymenuje_a_dalsi_ho_dorata(usek):
    svet, sklady, u = usek
    (a, bez), (b, s), (c, chybny), *_ = sklady.items()
    n, znamka = len(svet.uzavierky) + 1, svet.zapis(svet.doma[3], "hodnotenie", odtlacok=svet.balik, znamka=1, dovod="ine")
    assert bez.vloz(znamka[0]).telo == "chyba" and s.vloz(*znamka).telo == "mam"
    # Chybný návrh iného člena nikomu nebráni: kto je na rade, navrhne svoj.
    zly = {**su.spocitaj(chybny, (u, 1)).suhrn, "uzlov": 99}
    chybny.pridaj_suhrn(zly, [podpisuj(svet, c)(zly)])
    odovzdaj(chybny, bez, u, n)
    assert len(bez.navrhy(n, u)) == 1 and su.clen(bez, u, podpisuj(svet, a), navrhuje=False) is None
    prvy = su.clen(bez, u, podpisuj(svet, a))
    assert prvy and bez.zoznam(us.id_suhrnu(prvy), "bez_textu") == [[id(znamka)]]
    odovzdaj(bez, s, u, n)                                          # kto text má, vie to spočítať aj bez neho
    assert su.clen(s, u, podpisuj(svet, b), navrhuje=False) == prvy
    s_textom = su.spocitaj(s, (u, 1))
    assert s_textom.zoznamy["bez_textu"] == [] and s_textom.suhrn["tabulka"] != prvy["tabulka"]
    s.pridaj_suhrn(s_textom.suhrn, [podpisuj(svet, b)(s_textom.suhrn)])
    for strom, zoznam in s_textom.zoznamy.items():
        s.pridaj_zoznam(us.id_suhrnu(s_textom.suhrn), strom, zoznam)
    odovzdaj(s, bez, u, n)
    odmietne("chyba", su.zopakuj, bez, s_textom.suhrn)              # kto ho nemá, najprv počká na text
    bez.vloz(*znamka)
    assert su.zopakuj(bez, s_textom.suhrn).suhrn == s_textom.suhrn
    vymaz = svet.zapis(svet.doma[3], "vymaz", zapis=id(znamka))     # kto už zmazal, nevie, čo výbor s textom spočítal
    chybny.vloz(*znamka)
    chybny.vloz(vymaz[0])
    s.vloz(*vymaz)
    x = su.spocitaj(chybny, (u, 1))
    chybny.pridaj_suhrn(x.suhrn, [us.podpis_suhrnu(x.suhrn, par(f"{m}-podpisovy")) for m in svet.doma])
    for strom, zoznam in x.zoznamy.items():
        chybny.pridaj_zoznam(us.id_suhrnu(x.suhrn), strom, zoznam)
    odovzdaj(chybny, s, u, n)
    assert x.zoznamy["bez_textu"] == [[id(vymaz)]] and s.zoznam(us.id_suhrnu(x.suhrn), "zapisy")
    odmietne("neiste", su.zopakuj, s, x.suhrn)


@pytest.mark.parametrize("schovaj", ("koniec", "text"))
def test_co_uz_suhrn_ratal_dalsi_schovat_nesmie(usek, schovaj):
    """Zlá známka by sa inak dala na deň vynechať, a keď sa vráti, rátala by sa dvakrát."""
    svet, sklady, u = usek
    m = svet.doma[3]
    zla = svet.zapis(m, "hodnotenie", odtlacok=svet.balik, znamka=1, dovod="ine")
    svet.dalsia()
    assert next(x for x in svet.suhrny[u][1]["zapisy"] if x[1] == kod(m))[3] == id(zla)

    def bez_zlej(z):
        konce = [x if x[1] != kod(m) or schovaj == "text" else [*x[:2], x[2] - 1, zla[0]["predosly"]] for x in z["zapisy"]]
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(su, "_aspon_predosle", lambda sklad, kde, n, konce, bez, necinne: (konce, bez))
            bez = [[id(zla)]] if schovaj == "text" else []
            return su.spocitaj(svet.s, (u, 1), konce=konce, bez=bez, cudzie=z["cudzie"]).zoznamy
    svet.podvrh[u] = bez_zlej
    svet.dalsia()
    s = next(iter(sklady.values()))
    s.vloz(*zla)
    x = zaradeny(svet, s, u)
    podpisy = [us.podpis_suhrnu(x, par(f"{y}-podpisovy")) for y in svet.doma]
    n = su.namietka(s, x)
    assert n["strom"] == ("zapisy" if schovaj == "koniec" else "hodnotenia") and len(su.posud(s, x, podpisy, n)) == us.VYBOR


def test_suhrn_vyjde_aj_v_den_ked_uplynu_zapisy_alebo_uzol(male, monkeypatch):
    """Čo uzávierka po súhrne zmaže, súhrn už nerátal. Inak by v ten deň nevyšiel nikomu a body by stratil poctivý výbor."""
    lehoty = sk.nacitaj_lehoty()
    lehoty = {**lehoty, "necinnost_mesiacov": 1, "necinnost_dni_po_upozorneni": 5, "druhy": {**lehoty["druhy"], "hodnotenie": 1}}
    monkeypatch.setattr(sk, "nacitaj_lehoty", lambda: lehoty)
    svet = dva_useky("p")
    po_useky(svet, 1)
    s, spiaci = zivy_dom(svet, svet.doma[0]), svet.doma[5]
    (u, _), = s.drzane()
    pred, uplynulo = s._ids(), set()
    for i in range(42):
        for m in svet.mena if i % 8 == 0 else ():
            if m in svet.doma[1:5]:
                assert s.vloz(*svet.zapis(m, "hodnotenie", odtlacok=svet.balik, znamka=1 + i % 5, dovod="ine")).stav == "prijaty"
            elif m != spiaci:
                s.vloz(*svet.zapis(m))
        svet.dalsia()
        x = zaradeny(svet, s, u)
        assert su.zopakuj(s, x).suhrn == x and su.namietka(s, x) is None, i
        uplynulo |= {id for ids in pred.values() for _, id in ids if s._zapis(id) is None}
    assert len(uplynulo) > 8 and kod(spiaci) not in s.uzly_useku((u, 1)) == svet.s.uzly_useku((u, 1))


def falosny(co):
    """Výbor pridá prvému uzlu úseku body a prepočíta z toho všetko ostatné, aby si zoznamy sedeli."""
    def zmen(z):
        z = {**z, "hodnotenia": [list(x) for x in z["hodnotenia"]]}
        next(x for x in z["hodnotenia"] if x[1] == co)[2] = 999
        return z
    return zmen


def zaradeny(svet, s, u):
    """Súhrn úseku z poslednej uzávierky v sklade `s`, aj so zoznamami, ako ich dodal výbor."""
    dorovnaj(svet, s)
    r = s.zaradeny_suhrn(len(svet.uzavierky), u)
    return json.loads(r["suhrn"])


def test_styria_podpisu_falosny_suhrn_a_jeden_poctivy_clen_ho_zvrati(usek):
    svet, sklady, u = usek
    ziskal = kod(svet.doma[1])
    svet.podvrh[u] = falosny(ziskal)
    svet.dalsia()
    vybor = svet.s.vybor(u, len(svet.uzavierky) - 1)
    vinni, poctivy = vybor[:4], vybor[4]
    mena = {kod(m): m for m in svet.mena}
    s = sklady.get(poctivy) or zivy_dom(svet, mena[poctivy])
    x = zaradeny(svet, s, u)
    podpisy = [us.podpis_suhrnu(x, par(f"{mena[k]}-podpisovy")) for k in vinni]
    us.over_suhrn(x, podpisy, svet.s.kluce_vyboru(u, len(svet.uzavierky) - 1))       # podpisov má dosť
    n = su.namietka(s, x)
    assert n["strom"] == "hodnotenia" and n["udaj"][1] == ziskal and n["udaj"][2] == 999
    assert su.posud(s, x, podpisy, n) == {par(f"{mena[k]}-podpisovy").jwk["x"] for k in vinni}
    svet.podvrh.clear()
    assert su.posud(svet.s, x, podpisy, n) == su.posud(s, x, podpisy, n)            # centrála prepočíta to isté
    # Zatajený údaj a falošná námietka.
    r = s.zaradeny_suhrn(x["uzavierka"], u)
    skryte = [us.list_hodnotenia(*y) if y[1] == ziskal else y for y in s.zoznam(r["id"], "hodnotenia")]
    assert s.pridaj_zoznam(r["id"], "hodnotenia", skryte).stav == "prijaty"
    cele = su.namietka(s, x)
    assert cele == {"strom": "hodnotenia", "list": None, "dokaz": None, "udaj": None} and len(su.posud(s, x, podpisy, cele)) == 4
    dobry = next(y for y in skryte if isinstance(y, list))
    listy = us.listy("hodnotenia", skryte)
    krivda = {"strom": "hodnotenia", "list": us.list_hodnotenia(*dobry), "udaj": dobry,
              "dokaz": zapis.dokaz(listy, us.list_hodnotenia(*dobry))}
    odmietne("neopravnena", su.posud, s, x, podpisy, krivda)
    # Ďalšia uzávierka súhrn zruší, úsek deň vynechá a vinníci prídu o hodnotenie aj o miesto medzi kandidátmi.
    kluce = su.posud(svet.s, x, podpisy, n)
    svet.dalsia(zrusene=[u], vynechali=[u], vinnici=kluce)
    svet.dalsia()
    assert us.delenie(svet.uzavierky[-1])["vynechali"] == []
    for k in vinni:
        assert svet.udaje_uzla(mena[k])[2] == 0 and k not in {y for y, _ in svet.suhrny[u][1]["vybor"]}
    assert 0 < svet.udaje_uzla(mena[ziskal])[2] < 999 or ziskal in vinni
    assert svet.udaje_uzla(mena[poctivy])[2] > 0 and not any(k in json.dumps(svet.uzavierky[-2]) for k in vinni)
    assert "falosny_suhrn" in ho.VETY


def test_vynechany_zapis_nie_je_namietka_a_doplni_ho_dalsi_suhrn(usek):
    svet, sklady, u = usek
    m = svet.doma[3]
    novy = svet.zapis(m, "poznatok")

    def bez_noveho(z):              # výbor ho ešte nemal: koniec denníka je o jeden skôr
        konce = [x if x[1] != kod(m) else [*x[:2], x[2] - 1, novy[0]["predosly"]] for x in z["zapisy"]]
        return su.spocitaj(svet.s, (u, 1), konce=konce, cudzie=z["cudzie"]).zoznamy
    svet.podvrh[u] = bez_noveho
    svet.dalsia()
    s = next(iter(sklady.values()))
    s.vloz(*novy)
    x = zaradeny(svet, s, u)
    assert su.namietka(s, x) is None and su.zopakuj(s, x).suhrn == x
    odmietne("neopravnena", su.posud, s, x, [], {"strom": "zapisy", "list": None, "dokaz": None, "udaj": None})
    svet.podvrh.clear()
    svet.dalsia()
    assert next(y for y in svet.suhrny[u][1]["zapisy"] if y[1] == kod(m))[3] == id(novy)


def test_ked_sa_medzitym_mazalo_suhrn_sa_zrusi_bez_viny(usek):
    svet, sklady, u = usek
    m = svet.doma[2]
    svet.podvrh[u] = falosny(kod(m))
    svet.dalsia()
    s = next(iter(sklady.values()))
    x = zaradeny(svet, s, u)
    n = su.namietka(s, x)
    podpisy = [us.podpis_suhrnu(x, par(f"{y}-podpisovy")) for y in svet.doma]
    assert su.posud(s, x, podpisy, n)
    znamka = next(z for z in svet.s.dennik(kod(m)) if z[0]["druh"] == "hodnotenie")
    s.vloz(*svet.zapis(m, "vymaz", zapis=id(znamka)))
    assert su.posud(s, x, podpisy, n) == frozenset() and su.namietka(s, x) is None
    s.prijmi_odchod(odchod(svet.doma[4]))
    assert su.posud(s, x, podpisy, n) == frozenset()
    odmietne("tvar", su.posud, s, x, podpisy, {"strom": "nic"})


def test_jediny_uzol_mazanim_a_namietkami_usek_nezastavi(usek):
    svet, sklady, u = usek
    zlomyselny, iny = svet.doma[2], svet.doma[3]
    s, cele = next(iter(sklady.values())), {"strom": "tabulka", "list": None, "dokaz": None, "udaj": None}

    def zmaz_a_namietaj():
        svet.dalsia()
        x = zaradeny(svet, s, u)
        for z in (svet.zapis(zlomyselny), svet.zapis(zlomyselny, "vymaz", zapis=id(svet.s.dennik(kod(zlomyselny))[-1]))):
            s.vloz(*z)
        assert s.pridaj_namietku(zapis.namietka(par(f"{zlomyselny}-sietovy"), uzol=kod(zlomyselny), suhrn=us.id_suhrnu(x),
                                                namietka=cele)).stav == "prijaty"
        return x
    x = zmaz_a_namietaj()
    assert su.posud(s, x, [], cele, kto=kod(zlomyselny)) == frozenset()
    svet.dalsia(zrusene=[u], vynechali=[u])
    x = zmaz_a_namietaj()
    odmietne("opakovana", su.posud, s, x, [], cele, kto=kod(zlomyselny))
    assert su.posud(s, x, [], cele, kto=kod(iny)) == frozenset()


def test_zapis_ktory_vybor_zatajil_sa_namieta_az_pred_uzavierkou(usek):
    svet, sklady, u = usek
    svet.zapis(svet.doma[3], "hodnotenie", odtlacok=svet.balik, znamka=5, dovod="pomaha")        # má ho len výbor
    svet.dalsia()
    s = next(iter(sklady.values()))
    x = zaradeny(svet, s, u)
    n = su.namietka(s, x, naposledy=True)
    assert su.namietka(s, x) is None and n == {"strom": "zapisy", "list": None, "dokaz": None, "udaj": None}
    odmietne("chyba", su.posud, s, x, [], n)
    assert su.posud(s, x, [], n, naposledy=True) == frozenset()
    odmietne("neopravnena", su.posud, svet.s, x, [], n, naposledy=True)         # kto zápis má, vie, že súhrn sedí


def test_namietka_ide_od_clena_k_centrale_a_jeden_ma_len_jednu(usek):
    svet, sklady, u = usek
    svet.podvrh[u] = falosny(kod(svet.doma[1]))
    svet.dalsia()
    s = next(iter(sklady.values()))
    x = zaradeny(svet, s, u)
    n, i = su.namietka(s, x), us.id_suhrnu(x)

    def balik(m, **zmeny):
        return zapis.namietka(par(f"{m}-sietovy"), **{"uzol": kod(m), "suhrn": i, "namietka": n, **zmeny})
    assert svet.s.pridaj_namietku(balik(svet.inde[1])).dovod == "podpis"            # nie je z toho úseku
    assert svet.s.pridaj_namietku({**balik(svet.doma[1]), "kid": par("x").kid}).dovod == "podpis"
    assert svet.s.pridaj_namietku(balik(svet.doma[1], namietka={**n, "udaj": [1]})).dovod == "tvar"
    assert svet.s.pridaj_namietku(balik(svet.doma[1], suhrn=hexa("iný"))).stav == "odlozeny"
    assert [svet.s.pridaj_namietku(balik(m)).stav for m in (svet.doma[1], svet.doma[1], svet.doma[2])] == [
        "prijaty", "znamy", "prijaty"]
    assert [y["namietka"] for y in svet.s.zoznam(i, "namietky")] == [n, n]


def test_namietka_aj_tabulka_prejdu_vymenou(usek):
    """Poctivý člen namietku odovzdá susedovi, ten centrále. Kto úsek počíta nanovo, stiahne si aj tabuľku hodnotenia."""
    from test_siet_useky_vymena import SietUsekov
    svet, sklady, u = usek
    svet.podvrh[u] = falosny(kod(svet.doma[1]))
    svet.dalsia()
    k, s = next(iter(sklady.items()))
    m = next(x for x in svet.doma if kod(x) == k)
    x = zaradeny(svet, s, u)
    i = us.id_suhrnu(x)
    sused = next(y for y in svet.doma if y != m)
    siet = SietUsekov(svet, (m, sused), **{m: s})
    siet.uzly[sused].tabulky = True
    assert s.pridaj_namietku(zapis.namietka(par(f"{m}-sietovy"), uzol=k, suhrn=i, namietka=su.namietka(s, x))).stav == "prijaty"
    siet.hovor(sused, m)
    assert siet.uzly[sused].sklad.zoznam(i, "namietky") == s.zoznam(i, "namietky")
    assert siet.uzly[sused].sklad.zoznam(i, "tabulka") == s.zoznam(i, "tabulka") is not None
    siet.cas += timedelta(minutes=10)
    siet.hovor(sused, "centrala")
    dosla, = svet.s.zoznam(i, "namietky")
    podpisy = [us.podpis_suhrnu(x, par(f"{y}-podpisovy")) for y in svet.doma]
    svet.podvrh.clear()
    assert len(su.posud(svet.s, x, podpisy, dosla["namietka"])) == us.VYBOR


def test_siet_sa_prvy_raz_rozdeli_len_tym_co_si_uzly_vymenia(male, monkeypatch):
    """Od poslednej spoločnej uzávierky po prvú zo súhrnov. Centrála má navyše len tabuľku hodnotenia, ktorú sama spočítala."""
    from test_siet_useky_vymena import SietUsekov
    monkeypatch.setattr(us, "kandidati", lambda h, miesta: sorted([u, miesta[u]] for u in h))      # polovica zo 14 je málo
    svet = dva_useky("p")
    while us.delenie(svet.uzavierky[-1])["dalsie"] == 0:
        svet.dalsia()
    domy = {m: svet.dom(m) for m in svet.mena}
    katalog, = svet.s.db.riadky("SELECT zoznam FROM siet_katalogy")     # v malej sieti si ho každý spočíta sám
    for s in domy.values():
        for m in ("centrala", *svet.mena):
            for z in svet.s.dennik(kod(m)):
                s.vloz(*z)
        s.vlastny_katalog(json.loads(katalog["zoznam"]))
    siet, n = SietUsekov(svet, svet.mena, semienko=6, **domy), len(svet.uzavierky)

    def kola(hotovo):
        for _ in range(6):
            siet.kolo()
            if hotovo():
                return
        raise AssertionError("neprišlo to všetkým")
    kola(lambda: all(s.vybor(u) == svet.s.vybor(u) for s in domy.values() for u in (0, 1)))
    assert all(len(svet.s.vybor(u)) == us.VYBOR for u in (0, 1))
    podpisovace = {m: podpisuj(svet, kod(m)) for m in svet.mena}

    def podpisov(s):
        return [len(json.loads(r["podpisy"])) for u in (0, 1) for r in s.navrhy(n + 1, u)]
    for navrhuje, kolko in ((True, 1), (False, us.VYBOR)):
        for u in (0, 1):
            for i, k in enumerate(svet.s.vybor(u)):
                m = next(x for x in svet.mena if kod(x) == k)
                su.clen(domy[m], u, podpisovace[m], navrhuje=navrhuje and i == 0)
        kola(lambda: all(podpisov(s) == [kolko] * 2 for s in (svet.s, *domy.values())))
    suhrny = su.na_uzavierku(svet.s)
    svet.dalsia()                                       # centrála spočíta zo svojho skladu to isté
    assert {u: s for u, (s, _) in svet.suhrny.items()} == suhrny

    def ma(s):
        r = s.zaradeny_suhrn(n + 1, us.usek(s.miesto(s.uzol), 1))
        return r and s.zoznam(r["id"], "vybor") is not None
    kola(lambda: all(ma(s) for s in domy.values()))
    # Podpisy ostanú pri súhrne aj po uzávierke, inak by sa po námietke nedalo zistiť, kto klamal.
    for s in domy.values():
        assert len(json.loads(s.zaradeny_suhrn(n + 1, us.usek(s.miesto(s.uzol), 1))["podpisy"])) == us.VYBOR


def test_po_odchode_uzla_dostane_tabulku_aj_ten_kto_ju_pyta_az_potom(usek):
    from test_siet_useky_vymena import SietUsekov
    svet, sklady, u = usek
    (k, s), = list(sklady.items())[:1]
    m = next(x for x in svet.doma if kod(x) == k)
    zaradeny(svet, s, u)
    odide, sused = [x for x in svet.doma if x != m][:2]
    siet = SietUsekov(svet, (m, sused), **{m: s, sused: zivy_dom(svet, sused)})
    x = siet.uzly[sused]
    x.sklad.db.zmen("DELETE FROM siet_zoznamy WHERE strom='tabulka'")
    svet.s.db.zmen("DELETE FROM siet_zoznamy WHERE strom='tabulka'")            # ani centrála ju nemá, len ten, kto počítal
    for y in (s, x.sklad):
        assert y.prijmi_odchod(odchod(odide)).stav == "prijaty"
    x.tabulky = True
    assert x.koho_volat(siet.nahoda) and x._bez_tabulky()
    for y in siet.uzly.values():
        y.zmena()
    siet.hovor(sused, m)
    assert not x._bez_tabulky() and su.spocitaj(x.sklad, (u, 1)).suhrn == su.spocitaj(s, (u, 1)).suhrn
    assert kod(odide) not in json.dumps(x.sklad.zoznam(us.id_suhrnu(svet.suhrny[u][0]), "tabulka"))


def test_kto_chybal_dostane_zoznamy_aj_ked_usek_odvtedy_par_dni_vynechal(usek):
    """Bez zoznamov posledného súhrnu sa ďalší spočítať nedá a úsek by sa už nerozbehol."""
    from test_siet_useky_vymena import SietUsekov
    svet, sklady, u = usek
    n = len(svet.uzavierky)
    for _ in range(3):
        svet.dalsia(vynechali=[u])
    m, sused = svet.doma[:2]
    siet = SietUsekov(svet, (m, sused), **{x: zivy_dom(svet, x) for x in (m, sused)})
    a, b = (siet.uzly[x] for x in (m, sused))
    a.tabulky = True
    r = svet.s.zaradeny_suhrn(n, u)
    b.sklad.pridaj_suhrn(json.loads(r["suhrn"]), json.loads(r["podpisy"]), json.loads(r["cesta"]))
    for strom in us.OBSAH:
        b.sklad.pridaj_zoznam(r["id"], strom, svet.s.zoznam(r["id"], strom))
    a.sklad.db.zmen("DELETE FROM siet_suhrny")
    a.sklad.db.zmen("DELETE FROM siet_zoznamy")
    odmietne("chyba", su.spocitaj, a.sklad, (u, 1))
    a.zmena()
    b.zmena()
    siet.hovor(m, sused)
    assert su.spocitaj(a.sklad, (u, 1)).suhrn == su.spocitaj(b.sklad, (u, 1)).suhrn


def test_centrala_zlozi_uzavierku_zo_suhrnov_aj_ked_useky_nedrzi(usek):
    """Pozbiera návrhy od jedného člena z každého úseku, výbor si overí z kandidátov a dvojitý podpis nezaráta."""
    from test_siet_useky_vymena import SietUsekov
    svet, sklady, u = usek
    n, spocitane, mena = len(svet.uzavierky) + 1, {}, {kod(m): m for m in svet.mena}
    zdroj = {x: (svet.doma if x == u else svet.inde)[0] for x in (0, 1)}
    siet = SietUsekov(svet, zdroj.values(), **{m: zivy_dom(svet, m) for m in zdroj.values()})
    for x, m in zdroj.items():
        s = siet.uzly[m].sklad
        spocitane[x] = su.spocitaj(s, (x, 1)).suhrn
        for k in s.vybor(x)[:5]:
            assert s.pridaj_suhrn(spocitane[x], [us.podpis_suhrnu(spocitane[x], par(f"{mena[k]}-podpisovy"))]).stav == "prijaty"
    iny = {**spocitane[1 - u], "uzlov": 99}
    s = siet.uzly[zdroj[1 - u]].sklad
    dvaja = s.vybor(1 - u)[:2]
    s.pridaj_suhrn(iny, [us.podpis_suhrnu(iny, par(f"{mena[k]}-podpisovy")) for k in dvaja])
    c = siet.pridaj("centrala", svet.dom("centrala"))
    c.sklad.db.zmen("DELETE FROM siet_preukazy WHERE uzol NOT IN (%s,%s,%s)", kod("centrala"), *map(kod, zdroj.values()))
    c.zmena()

    def zober(x):
        g = c.zober_suhrny(tv.kluc(zdroj[x]), [(x, 1)])
        try:
            von = next(g)
            while True:
                von = g.send(siet.uzly[zdroj[x]].odpovedz(tv.kluc("centrala"), von))
        except StopIteration as e:
            return e.value
    assert [zober(x) for x in (0, 1)] == [True, True]
    assert su.na_uzavierku(c.sklad) == {u: spocitane[u]}            # druhému ostali po dvojitom podpise len tri
    for k in s.vybor(1 - u)[5:]:
        s.pridaj_suhrn(spocitane[1 - u], [us.podpis_suhrnu(spocitane[1 - u], par(f"{mena[k]}-podpisovy"))])
    assert zober(1 - u) and su.na_uzavierku(c.sklad) == spocitane
    t = uz.vytvor(svet.retaz[-1], den=svet.den.isoformat(), vydal="centrala", seria=1, verzia_hodnotenia=1, rada=[],
                  suhrny=su.na_uzavierku(c.sklad))
    t = uz.pridaj_podpisy(t, [uz.podpis(t, par("pracovny"))])
    assert uz.over_dalsiu(svet.retaz[-1], t, svet.s._poverenia()).cislo == n and us.delenie(t)["vynechali"] == []


def test_podpisovac_podpise_do_jednej_uzavierky_jediny_suhrn(tmp_path):
    from siet.podpisovac import Odmietnute, Podpisovac
    p, s = Podpisovac(par("a-podpisovy"), tmp_path / "stav"), tu.suhrn()
    with pytest.raises(Odmietnute, match="nedovolil"):
        p.podpis_suhrnu(s)
    p.dovol_uzavierky(40)
    assert us.podpisali(s, [p.podpis_suhrnu(s)], [p.verejny]) == {p.verejny}
    p = Podpisovac(par("a-podpisovy"), tmp_path / "stav")           # aj po reštarte
    assert p.podpis_suhrnu(s) == us.podpis_suhrnu(s, par("a-podpisovy"))
    for zly, dovod in ((tu.suhrn(udaje=tu.UDAJE[1:]), "cislo"), (tu.suhrn(uzavierka=41), "schvalenie"),
                       ({**s, "uzlov": 1.5}, "tvar"), (None, "tvar")):
        with pytest.raises(Odmietnute) as e:
            p.podpis_suhrnu(zly)
        assert e.value.dovod == dovod


# --- hlasy rady cez úseky -------------------------------------------------------------------------------------------------


def hlasuj(svet, m, navrh, hlas="ano", **kw):
    return svet.zapis(m, "hlas", hlasovanie=id(navrh), navrh=id(navrh), uzavierka=navrh[0]["uzavierka"][1], hlas=hlas,
                      dovod=None if hlas == "ano" else "chyba", **kw)


def test_rozdelenie_a_spojenie_pocas_hlasovania_hlasy_nestrati(monkeypatch):
    """Rada je z oboch úsekov. Hlasovanie prežije delenie, hlas dokáže posledný súhrn a kto hlasoval dvakrát, nemá žiadny."""
    monkeypatch.setattr(us, "NAJVIAC", 8)
    monkeypatch.setattr(us, "NAJMENEJ", 2)
    svet = Pravda(vyvazene("p", 14, 1))
    for m in svet.mena:
        svet.zapis(m)
    rada = svet.mena[:7]
    navrh = svet.zapis(rada[0], "navrh")
    for m in rada[:3]:
        hlasuj(svet, m, navrh)
    svet.dalsia()                                   # ohlási delenie: hlasovanie už beží a jeho lehota sa nemení
    assert us.delenie(svet.uzavierky[-1])["dalsie"] == 1
    for m in rada[3:6]:
        hlasuj(svet, m, navrh)
    hlasuj(svet, rada[1], navrh, "nie")             # druhý, iný hlas: prichádza o oba
    svet.dalsia()
    svet.dalsia(hlasuje_sa=True)
    koniec, dalsia = svet.dalsia(hlasuje_sa=True), svet.dalsia()
    assert ra.skoncilo(svet.uzavierky[navrh[0]["uzavierka"][0] - 1]["den"], koniec["den"], False)
    dokazy = [x for m in rada if (x := svet.s._dokaz_uzla(koniec["cislo"], kod(m), "hlasy"))]
    assert {x[1] for x, _ in dokazy} == {kod(m) for m in rada[:6] if m != rada[1]}
    assert len({us.usek(svet.s.miesto(x[1]), 1) for x, _ in dokazy}) == 2
    hlasy = ra.hlasy_z_dokazov(koniec, dalsia, dokazy)
    clenovia = {kod(m): 1000 for m in rada}

    def vysledok(hlasy):
        return ra.vyhodnot(id(navrh), {id(navrh): (kod(rada[0]), navrh[1])}, hlasy, clenovia=clenovia,
                           uzavierka=navrh[0]["uzavierka"][1], ticho_dni=40)[0]
    v = vysledok(hlasy)
    assert (len(v.za), len(v.proti), v.vysledok) == (5, 0, "prijate") and set(v.za) <= {x[0] for x, _ in dokazy}
    udaj, dokaz = dokazy[0]
    for zly in ((udaj, dokazy[1][1]), ([*udaj[:5], "nie"], dokaz), (udaj, {}), (None, dokaz)):
        assert ra.hlasy_z_dokazov(koniec, dalsia, [zly]) == []
    assert ra.hlasy_z_dokazov(koniec, None, dokazy) == [] == ra.hlasy_z_dokazov(svet.uzavierky[-3], koniec, dokazy)
    monkeypatch.setattr(us, "NAJMENEJ", 100)
    monkeypatch.setattr(us, "NAJVIAC", 500)
    svet.dalsia(hlasuje_sa=True)
    assert us.delenie(svet.uzavierky[-1])["dalsie"] == 1        # kým sa hlasuje, nespoja sa
    svet.dalsia()
    assert us.delenie(svet.uzavierky[-1])["dalsie"] == 0


def test_uzol_dokaze_hodnotenie_do_rady_aj_z_ineho_useku(usek):
    svet, _, u = usek
    udaj, dokaz = svet.s.vaha(kod(svet.inde[-1]))
    n = dokaz["suhrn"]["uzavierka"]
    assert us.over_dokaz(svet.uzavierky[n - 1], svet.uzavierky[n], "hodnotenia", us.list_hodnotenia(*udaj), dokaz)
    x = ho.uzol_z_udaja(udaj)
    assert (x.kod, x.hodnotenie, x.vaha, x.uroven) == (kod(svet.inde[-1]), udaj[2], udaj[4], udaj[3])
    assert ho.udaj(x, udaj[0]) == udaj and ho.poradie([x]) == [x] and telo("hlas") and ChybaSiete
