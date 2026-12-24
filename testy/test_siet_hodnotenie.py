"""Testy pre jadro/siet/hodnotenie.py a pevné vzorky testy/data/siet_hodnotenie.json.

Sieť je vymyslená a čas určujú uzávierky. Podpisy tu nehrajú rolu, overuje ich sklad pri prijatí zápisu.
Vzorky po zámernej zmene výpočtu znova zapíše `python3 testy/test_siet_hodnotenie.py`.
"""

import functools
import hashlib
import json
import random

import pytest

from test_siet_zapis import CAS, RA, hexa, kod, sol, telo

from siet import hodnotenie as ho
from siet import preukaz as pr
from siet import zapis

CESTA_VZORIEK = RA / "testy" / "data" / "siet_hodnotenie.json"
CENTRALA = kod("centrala")
BEZ_PODPISU = "A" * 86 + "=="
zaklad = functools.lru_cache(telo)        # telo zo spoločného pomocníka vyrába a podpisuje kľúče, stačí raz


class Siet:
    """Mesiac má jednu uzávierku, vždy prvého. `mesiac()` ju pridá a prepočíta hodnotenie z tabuľky predošlej."""

    def __init__(self):
        self.zapisy, self.uzavierky, self.preukazy, self.cisla = [], {}, {}, {}
        self.v = self.predosla = None
        self.mesiac()

    def pridaj(self, *mena, hlas=True):
        for m in mena:
            self.preukazy[kod(m)] = [{"hlas": hlas, "seria": 1, "od_uzavierky": max(self.uzavierky)}]

    def zapis(self, meno, druh, n=None, cislo=None, **zmeny):
        """Vráti id zápisu. `n` je uzávierka, ktorú si uzol do zápisu napísal, `cislo` vynúti rozdvojenie."""
        n = max(self.uzavierky) if n is None else n
        c = cislo or self.cisla.get(meno, 0) + 1
        self.cisla[meno] = max(c, self.cisla.get(meno, 0))
        t = {**zaklad(druh), "sol": sol(f"{meno} {c} {len(self.zapisy)}"), **zmeny}
        h = zapis.hlavicka(druh, t, uzol=kod(meno), kid=hexa(meno)[:43], cislo=c,
                           predosly=None if c == 1 else hexa("predosly"),
                           uzavierka=(n, hexa(f"u{n}")), cas=CAS)
        self.zapisy.append(({**h, "sig": BEZ_PODPISU}, t))
        return zapis.id_zapisu(self.zapisy[-1][0])

    def riesenie(self, meno, nazov, vysledok="prijate", dovod=None, verzia="1.0.0"):
        """Riešenie a hneď aj rozhodnutie centrály; vráti (id, odtlačok, id rozhodnutia)."""
        b = hexa(f"{meno} {nazov} {verzia}")
        i = self.zapis(meno, "riesenie", nazov=nazov, odtlacok=b, verzia=verzia)
        return i, b, vysledok and self.rozhodni(i, vysledok, dovod)

    def rozhodni(self, vec, vysledok="prijate", dovod=None, uzol=None, kto="centrala"):
        return self.zapis(kto, "rozhodnutie", vec=vec, uzol=uzol, vysledok=vysledok, dovod=dovod)

    def ohodnot(self, meno, odtlacok, znamka=5, **kw):
        return self.zapis(meno, "hodnotenie", odtlacok=odtlacok, znamka=znamka, dovod="ine", **kw)

    def odisiel(self, meno):
        del self.preukazy[kod(meno)]
        self.zapisy = [(h, t) for h, t in self.zapisy if h["uzol"] != kod(meno)]

    def spocitaj(self, zapisy=None):
        """Výpočet k poslednej uzávierke, bez posunu času."""
        return ho.vypocitaj(self.zapisy if zapisy is None else zapisy, den=self.den, uzavierky=self.doterajsie,
                            preukazy=self.preukazy, centrala=lambda n: CENTRALA, predosla=self.predosla)

    def mesiac(self, kolko=1, hlasovania=()):
        for _ in range(kolko):
            if self.v:
                self.predosla = self.v.tabulka
            n = max(self.uzavierky, default=0) + 1
            self.den, self.doterajsie = pr.posun_mesiace("2027-01-01", n - 1), dict(self.uzavierky)
            self.v = self.spocitaj()
            self.uzavierky[n] = {
                **zaklad("uzavierka"), "cislo": n, "den": self.den, "hodnotenie": ho.odtlacok(self.v.tabulka),
                "predosla": zapis.id_uzavierky(self.uzavierky[n - 1]) if n > 1 else None,
                "hlasovania": list(hlasovania)}
        return self.v

    def u(self, meno):
        return self.v.uzly[kod(meno)]


# --- simulácia: sto uzlov, tri roky, dvesto falošných -------------------------------------------------------

SKUPINY = {"poctivy": 59, "lenivy": 25, "nepoctivy": 11, "stary": 4, "sikovny": 1, "zasoba": 100, "novy": 100}


def mena(skupina):
    return [f"{skupina}{i}" for i in range(SKUPINY[skupina])]


def simulacia(semienko=1, mesiacov=36, zasoba_od=24):
    """Zásoba sú falošné uzly založené rok vopred, ktoré každý mesiac niečo napíšu, aby vyzerali činné."""
    n, s, baliky = random.Random(semienko), Siet(), []

    def ohodnot(kto, znamky):
        autor, b = n.choice(baliky[-60:])
        if autor != kto:
            s.ohodnot(kto, b, n.choice(znamky))
    tvorcovia, zli = mena("poctivy") + mena("stary") + mena("sikovny"), mena("nepoctivy")
    s.pridaj(*tvorcovia, *mena("lenivy"), *zli)
    for m in range(mesiacov):
        for kto in tvorcovia:
            if kto == "sikovny0" or n.random() < .1:
                ok = n.random() < .85
                b = s.riesenie(kto, f"R{m}", *(("prijate",) if ok else ("vratene", "chyba")))[1]
                baliky += [(kto, b)] * ok
            if baliky and n.random() < .6:
                ohodnot(kto, (3, 4, 4, 5, 5))
        for kto in mena("lenivy"):
            if baliky and n.random() < .2:
                ohodnot(kto, (3, 4, 5))
        for kto in zli:
            if n.random() < .1:
                s.riesenie(kto, f"Z{m}", "vratene", n.choice(("tajomstvo", "nepravdivy_popis", "chyba")))
            if n.random() < .04:
                b = s.riesenie(kto, f"D{m}")[1]
                baliky.append((kto, b))
                for iny in zli:
                    if iny != kto:
                        s.ohodnot(iny, b, 5)
        if m == zasoba_od:
            s.pridaj(*mena("zasoba"))
        if m > zasoba_od:
            for kto in mena("zasoba"):
                s.zapis(kto, "sprava", tema=hexa("tema"))
        if m == mesiacov - 1:
            s.pridaj(*mena("novy"))
        s.mesiac()
    return s, baliky


@pytest.fixture(scope="module")
def tri_roky():
    return simulacia()


def stred(s, skupina, pole):
    return sorted(getattr(s.u(m), pole) for m in mena(skupina))[SKUPINY[skupina] // 2]


def test_kto_prispieva_ma_viac_a_kto_klame_nic(tri_roky):
    s, _ = tri_roky
    hodnotenie = {k: stred(s, k, "hodnotenie") for k in SKUPINY}
    assert hodnotenie["sikovny"] > 900 > 2 * hodnotenie["poctivy"] > 4 * hodnotenie["lenivy"]
    assert hodnotenie["nepoctivy"] == 0 and stred(s, "nepoctivy", "uroven") == "novy"
    # Ani ten najlepší nemá viac než päť hlasov, hranicu rady preto sám neposunie.
    assert 4 * ho.JEDNOTKA < s.u("sikovny0").vaha <= 5 * ho.JEDNOTKA
    assert {s.u(m).uroven for m in mena("stary")} == {"overeny"}


def test_dvesto_falosnych_uzlov_nema_miesto_v_rade_ani_citelnu_vahu(tri_roky):
    s, baliky = tri_roky
    falosne = mena("zasoba") + mena("novy")
    assert {s.u(m).uroven for m in falosne} == {"novy"} and s.u("zasoba0").cinnych == 11
    ciele = sorted(mena("poctivy"), key=lambda m: -s.u(m).hodnotenie)[::10]
    pomahac = max(mena("nepoctivy"), key=lambda m: s.u(m).prinos)
    pred = len(s.zapisy)
    for m in falosne:
        for autor, b in baliky:
            if autor in ciele or autor == pomahac:
                s.ohodnot(m, b, 1 if autor in ciele else 5)
    v = s.spocitaj()
    del s.zapisy[pred:]
    for m in ciele:
        assert v.uzly[kod(m)].prinos >= s.u(m).prinos * 78 // 100, m
        assert v.uzly[kod(m)].vaha >= s.u(m).vaha * 94 // 100, m
    assert v.uzly[kod(pomahac)].vaha <= s.u(pomahac).vaha * 102 // 100
    prvych = [u.kod for u in ho.poradie(v.uzly.values())[:33]]
    assert not set(prvych) & {kod(m) for m in falosne}


def test_mlcat_sa_autorovi_neoplati(tri_roky):
    """Keby sa celá živá sieť rátala ako jeden kruh, získal by najviac ten, kto nikoho nehodnotí."""
    s, _ = tri_roky
    for m in sorted(mena("poctivy"), key=lambda m: -s.u(m).prinos)[5:20:5]:
        bez = [(h, t) for h, t in s.zapisy if (h["uzol"], h["druh"]) != (kod(m), "hodnotenie")]
        assert s.spocitaj(bez).uzly[kod(m)].prinos <= s.u(m).prinos * 110 // 100, m


@pytest.mark.parametrize("semienko", range(3))
def test_poradie_ani_opakovanie_zapisov_nerozhoduje(semienko):
    s, _ = simulacia(semienko, mesiacov=6, zasoba_od=3)
    zapisy = s.zapisy + s.zapisy[::7]
    random.Random(semienko).shuffle(zapisy)
    v = s.spocitaj(zapisy)
    assert v == s.spocitaj() and ho.odtlacok(v.tabulka) == ho.odtlacok(s.spocitaj().tabulka)


# --- vzorce --------------------------------------------------------------------------------------------------


def test_vzorce_su_presne():
    assert [ho.log100(v) for v in (0, 1000, 3000, 7000, 1)] == [0, 100, 200, 300, 0]
    for v in (6, 7, 999, 1001, 2718, 165000):       # najväčšie k, pre ktoré 2^(k/100) neprekročí 1 + v
        k = ho.log100(v)
        assert 2 ** k * 1000 ** 100 <= (1000 + v) ** 100 < 2 ** (k + 1) * 1000 ** 100
    for k, x in enumerate(ho.STARNUTIE):
        assert x ** 18 * 2 ** k <= 1000 ** 18 < (x + 1) ** 18 * 2 ** k
    assert ho.body_riesenia(3000, 3000 * 4, 0) == 200 and ho.body_riesenia(3000, 3000 * 4, 18) == 100
    assert ho.body_riesenia(3000, 0, 0) == 0        # samé jednotky nepomôžu
    assert [ho.vaha_uzla(1000, m) for m in (0, 2, 6, 12, 24, 60)] == [500, 500, 1250, 2500, 5000, 5000]
    assert (ho.vaha_uzla(0, 0), ho.vaha_uzla(0, 24)) == (100, 1000)
    assert [ho.mesiacov("2027-01-31", d) for d in ("2027-02-27", "2027-02-28", "2028-01-31")] == [0, 1, 12]


def test_sucet_bodov_da_zlozku_a_kazdy_ma_dovod(tri_roky):
    s, _ = tri_roky
    zname = {zapis.id_zapisu(h) for h, _ in s.zapisy} | {zapis.id_uzavierky(u) for u in s.uzavierky.values()}
    for u in s.v.uzly.values():
        for zlozka, zaciatok, hodnota in (("D", 500, u.doveryhodnost), ("S", 500, u.spolahlivost),
                                          ("P", 0, u.prinos), ("V", 0, u.vek)):
            assert zaciatok + sum(b.hodnota for b in u.body if b.zlozka == zlozka) == hodnota
        assert all(b.zapis in zname for b in u.body)
    assert ho.veta(ho.Bod("D", -150, hexa("x"), "tajomstvo")) == (
        "V príspevku bolo heslo alebo iné tajomstvo. (-150)")
    assert {b.dovod for u in s.v.uzly.values() for b in u.body} <= set(ho.VETY)


# --- dôveryhodnosť a spoľahlivosť ----------------------------------------------------------------------------


@pytest.mark.parametrize("vysledok, dovod, d, spol", [
    ("prijate", None, 525, 600), ("prijate", "bezpecnost", 500, 600), ("vratene", "chyba", 500, 400),
    ("vratene", "osobny_udaj", 350, 400), ("vratene", "tajomstvo", 350, 400), ("vratene", "nepravdivy_popis", 100, 400),
    ("vratene", "skodlivy_kod", 0, 400), ("vratene", "omyl", 500, 500), ("skryte", "osobny_udaj", 350, 500),
    ("vylucene", "zneuzitie", 500, 500), ("obnovene", None, 500, 500)])
def test_rozhodnutie_centraly_meni_body(vysledok, dovod, d, spol):
    s = Siet()
    s.pridaj("a")
    _, _, r = s.riesenie("a", "Svitanie", vysledok, dovod)
    s.mesiac()
    assert (s.u("a").doveryhodnost, s.u("a").spolahlivost) == (d, spol)
    assert {b.zapis for b in s.u("a").body if b.zlozka in "DS"} <= {r}
    assert d or s.u("a").hodnotenie == 0


def test_plati_posledne_rozhodnutie_a_len_od_centraly():
    s = Siet()
    s.pridaj("a", "b")
    i, b, _ = s.riesenie("a", "Svitanie")
    s.rozhodni(i, "vratene", "nepravdivy_popis", kto="b")                       # cudzí uzol body nevezme
    s.zapis("b", "posudok", odtlacok=b)                                         # ani posudkom
    s.mesiac()
    assert s.u("a").doveryhodnost == 525
    s.rozhodni(b, "zrusene", "chyba")
    s.mesiac()
    assert (s.u("a").doveryhodnost, s.u("a").spolahlivost) == (500, 400)


def test_rozdvojeny_dennik_je_jedna_prihoda():
    s = Siet()
    s.pridaj("a")
    for c in (1, 2, 2, 3, 3, 4):
        s.zapis("a", "poznatok", cislo=c)
    s.mesiac(2)
    assert (s.u("a").doveryhodnost, s.u("a").cinnych) == (300, 0)      # mesiac s porušením sa do veku neráta
    for c in (5, 6, 6):
        s.zapis("a", "poznatok", cislo=c)
    s.mesiac()
    assert s.u("a").doveryhodnost == 100


def test_cudzie_riesenie_si_nikto_neprivlastni():
    s = Siet()
    s.pridaj("a", "zlodej")
    s.mesiac(3)
    i, b, _ = s.riesenie("a", "Svitanie", vysledok=None)
    s.zapis("zlodej", "riesenie", n=1, odtlacok=b, nazov="Svitanie")           # tvrdí staršiu uzávierku
    s.rozhodni(b)
    s.mesiac()
    assert (s.u("a").doveryhodnost, s.u("zlodej").doveryhodnost) == (500, 500)
    s.rozhodni(i)
    s.mesiac()
    assert (s.u("a").doveryhodnost, s.u("zlodej").doveryhodnost) == (525, 500)


def test_prijatie_radou_plati_a_centrala_ho_vie_zrusit():
    s = Siet()
    s.pridaj("a", "b")
    _, b, _ = s.riesenie("a", "Svitanie", vysledok=None)
    navrh = s.zapis("b", "navrh", odtlacok=b)
    bod = {"hlasovanie": navrh, "navrh": navrh, "vysledok": "prijate", "za": 3, "proti": 0,
           "vaha_za": 3, "vaha_proti": 0}
    s.mesiac(hlasovania=[{**bod, "vysledok": "odporucane"}])
    s.mesiac(hlasovania=[bod])
    assert s.u("a").doveryhodnost == 500        # odporúčanie prijatie nie je
    s.mesiac(hlasovania=[{**bod, "vysledok": "zrusene"}])
    assert s.u("a").doveryhodnost == 525
    s.mesiac()
    assert (s.u("a").doveryhodnost, s.u("a").spolahlivost) == (500, 400)


# --- prínos a nezávislosť -------------------------------------------------------------------------------------


def s_vahou(s, *hodnotitelia, vaha=2000, uroven="overeny"):
    """Hodnotitelia dostanú váhu z predošlej uzávierky."""
    for m in hodnotitelia:
        s.v.tabulka["uzly"][kod(m)].update(vaha=vaha, uroven=uroven)


def prinosy(kto_koho):
    """({autor: prínos}, kruhy), keď hodnotitelia s váhou 2 dajú päťku podľa dvojíc (kto, koho)."""
    s = Siet()
    vsetci = sorted({m for dvojica in kto_koho for m in dvojica})
    s.pridaj(*vsetci)
    baliky = {m: s.riesenie(m, "Svitanie")[1] for m in sorted({koho for _, koho in kto_koho})}
    for kto, koho in kto_koho:
        s.ohodnot(kto, baliky[koho])
    s.mesiac()
    s_vahou(s, *vsetci)
    s.mesiac()
    return {m: s.u(m).prinos for m in vsetci}, s.v.kruhy


@pytest.mark.parametrize("kruh", [2, 3, 7])
def test_dvojica_a_kruh_sa_rataju_polovicou(kruh):
    m = [f"k{i}" for i in range(kruh)]
    v_kruhu, kruhy = prinosy([(m[i], m[(i + 1) % kruh]) for i in range(kruh)])
    retaz, ziadne = prinosy([(m[i], m[i + 1]) for i in range(kruh - 1)])
    assert set(v_kruhu.values()) == {ho.log100(1000) * ho.STARNUTIE[2] // 1000}
    assert retaz[m[1]] == ho.log100(2000) * ho.STARNUTIE[2] // 1000
    assert kruhy == (tuple(sorted(map(kod, m))),) and ziadne == ()


def test_vo_velkej_zivej_sieti_je_navzajom_len_priama_dvojica():
    m = [f"k{i:02}" for i in range(11)]
    p, kruhy = prinosy([(m[i], m[(i + 1) % 11]) for i in range(11)] + [(m[1], m[0])])
    assert p[m[5]] > p[m[1]] and kruhy == ()


def test_priklad_z_dokumentu():
    """Domácnosť Breza z kapitoly Príklad výpočtu v docs/SIET.md: rok a pol v sieti, z toho rok činný."""
    s = Siet()
    susedia = [f"s{i}" for i in range(10)]
    s.pridaj("breza", *susedia)
    for m in range(18):
        if m in (2, 5):
            s.rozhodni(s.zapis("breza", "poznatok"))
        elif m == 8:
            s.riesenie("breza", "Žalúzie", "vratene", "chyba")
        if m < 11 and m != 8 or m > 15:
            s.zapis("breza", "sprava", tema=hexa("tema"))
        if m == 17:
            kurenie, svetlo = (s.riesenie("breza", nazov)[1] for nazov in ("Kúrenie", "Svetlo"))
            s_vahou(s, *susedia, vaha=1000)
            for i, sused in enumerate(susedia):
                s.ohodnot(sused, kurenie if i < 7 else svetlo, 4)
        s.mesiac()
    u = s.u("breza")
    assert (u.doveryhodnost, u.spolahlivost, u.prinos, u.vek) == (600, 571, 360, 416)
    assert sorted(b.hodnota for b in u.body if b.zlozka == "P") == [144, 216]
    assert (u.hodnotenie, u.uroven, u.cinnych, u.vaha) == (260, "overeny", 12, 1020)

    falosne, pred = [f"f{i}" for i in range(100)], len(s.zapisy)
    s.pridaj(*falosne)
    vysledky = []
    for znamka in (5, 1):
        for f in falosne:
            s.ohodnot(f, kurenie, znamka)
        breza = s.spocitaj().uzly[kod("breza")]
        vysledky.append((breza.prinos, breza.hodnotenie, breza.vaha))
        del s.zapisy[pred:]
    assert vysledky == [(396, 271, 1042), (333, 252, 1004)]


def test_novi_spolu_neprevazia_ani_po_rokoch():
    s = Siet()
    novi = [f"n{i}" for i in range(50)]
    s.pridaj("a", "x", "y", *novi)
    _, b, _ = s.riesenie("a", "Svitanie")
    s.mesiac()
    for n in novi:
        s.ohodnot(n, b)
    s_vahou(s, *novi, vaha=1500, uroven="novy")
    s.mesiac()
    assert s.u("a").prinos == ho.log100(1000) * ho.STARNUTIE[2] // 1000         # bez vyšších úrovní spolu váha 1
    s.ohodnot("x", b)
    s.ohodnot("y", b)
    s_vahou(s, *novi, vaha=1500, uroven="novy")
    s_vahou(s, "x", "y", vaha=4000)
    s.mesiac()
    assert s.u("a").prinos == ho.log100(8000 + 2000) * ho.STARNUTIE[3] // 1000   # potom štvrtina ich váhy


def test_kto_nema_hlas_alebo_hodnoti_seba_nepomoze():
    s = Siet()
    s.pridaj("a", "x")
    s.pridaj("bezhlasu", hlas=False)
    _, b, _ = s.riesenie("a", "Svitanie")
    for m in ("a", "bezhlasu"):
        s.ohodnot(m, b)
    s.mesiac()
    assert (s.u("a").prinos, s.u("bezhlasu").vaha) == (0, 0)


def test_viac_verzii_je_jedno_riesenie_a_plati_posledna_znamka():
    s = Siet()
    s.pridaj("a", "x")
    baliky = [s.riesenie("a", nazov, verzia=v)[1] for nazov, v in (("Svitanie", "1.0.0"), ("SVITANIE ", "1.0.1"))]
    for b in baliky:
        s.ohodnot("x", b)
    s.mesiac()
    s_vahou(s, "x")
    s.mesiac()
    assert s.u("a").prinos == ho.log100(2000) * ho.STARNUTIE[2] // 1000
    s.ohodnot("x", baliky[0], 1)
    assert s.spocitaj().uzly[kod("a")].prinos == 0


def test_neprijate_riesenie_prinos_nema():
    s = Siet()
    s.pridaj("a", "x")
    _, b, _ = s.riesenie("a", "Svitanie", vysledok=None)
    s.ohodnot("x", b)
    s.mesiac()
    s_vahou(s, "x")
    s.mesiac()
    assert s.u("a").prinos == 0


def test_znamka_uzla_ktory_odisiel_ostane_bez_kodu_a_zmazana_nie():
    s = Siet()
    s.pridaj("a", "x", "y")
    _, b, _ = s.riesenie("a", "Svitanie")
    s.ohodnot("x", b)
    s.ohodnot("y", b)
    s.mesiac()
    s_vahou(s, "x", "y")
    s.mesiac()
    s_vahou(s, "y")
    s.odisiel("x")
    s.mesiac()
    assert s.u("a").prinos == ho.log100(4000) * ho.STARNUTIE[3] // 1000
    assert kod("x") not in json.dumps(s.v.tabulka) and s.v.tabulka["sucty"] == {b: [2000, 8000, 0, 0]}
    s_vahou(s, "y")
    s.zapisy = [(h, None if (h["uzol"], h["druh"]) == (kod("y"), "hodnotenie") else t) for h, t in s.zapisy]
    s.mesiac()
    assert s.u("a").prinos == ho.log100(2000) * ho.STARNUTIE[4] // 1000


# --- vek, váha a úroveň -------------------------------------------------------------------------------------------


def test_tichy_mesiac_je_polovica_a_do_vahy_sa_nerata():
    s = Siet()
    s.pridaj("cinny", "tichy", "len_pyta")
    for _ in range(12):
        s.zapis("cinny", "poznatok")
        s.zapis("len_pyta", "sprava")               # otázka nie je príspevok, odpoveď áno
        s.mesiac()
    assert [(s.u(m).vek, s.u(m).cinnych) for m in ("cinny", "tichy", "len_pyta")] == [(333, 12), (166, 0), (166, 0)]
    assert s.u("cinny").vaha == (1000 + 4 * s.u("cinny").hodnotenie) // 2
    assert s.u("tichy").vaha == (1000 + 4 * s.u("tichy").hodnotenie) // 10


def test_cinnost_sa_neda_dopisat_spatne():
    """Uzol založený do zásoby po roku napíše zápisy, ktoré uvádzajú staré uzávierky."""
    s = Siet()
    s.pridaj("zasoba")
    s.mesiac(12)
    for n in range(1, 13):
        s.zapis("zasoba", "poznatok", n=n)
    s.mesiac()
    assert s.u("zasoba").cinnych == 1


def test_mesiac_s_porusenim_sa_nerata():
    s = Siet()
    s.pridaj("a")
    for _ in range(4):
        i = s.zapis("a", "poznatok")
        s.mesiac()
    assert s.u("a").cinnych == 4
    s.rozhodni(i, "vratene", "tajomstvo")
    s.zapis("a", "poznatok")
    s.mesiac()
    assert (s.u("a").cinnych, s.u("a").vek) == (4, 1000 * 8 // 72)


def test_urovne():
    s, x = Siet(), [f"x{i}" for i in range(20)]
    s.pridaj("a", *x)

    def dalsi():
        s_vahou(s, *x)
        s.mesiac()
    s.mesiac()
    assert s.u("a").uroven == "novy"
    for k in range(5):
        b = s.riesenie("a", f"R{k}")[1]
        for m in x:
            s.ohodnot(m, b)
        dalsi()
        dalsi()
        assert s.u("a").uroven == ("spolahlivy" if k == 4 else "overeny")
    for k in range(5, 25):
        s.riesenie("a", f"R{k}")
    for _ in range(20):
        s.zapis("a", "poznatok")
        dalsi()
    assert s.u("a").hodnotenie >= 650 and s.u("a").uroven == "spolahlivy"
    s.rozhodni(ho.VEC_OPORNY, uzol=kod("a"))                # dostupnosť a balíky potvrdzuje centrála
    dalsi()
    assert s.u("a").uroven == "oporny"


def test_pri_zhode_je_vyssie_starsi_potom_mensi_odtlacok():
    v = [ho.Uzol(kod(m), 0, 0, 0, 0, b, "novy", 0, 0, od, False, (), ())
         for m, b, od in (("a", 5, "2027-02-01"), ("b", 5, "2027-01-01"), ("c", 6, "2027-03-01"), ("d", 5, "2027-01-01"))]
    dve = sorted((kod("b"), kod("d")), key=lambda k: hashlib.sha256(k.encode()).hexdigest())
    assert [u.kod for u in ho.poradie(v)] == [kod("c"), *dve, kod("a")]


# --- námietka a „Bez hodnotenia“ ---------------------------------------------------------------------------------------


def test_namietka_bod_odlozi_kym_nerozhodne_clovek():
    s = Siet()
    s.pridaj("a", "b")
    rozhodnutia = [s.riesenie("a", f"R{k}", "vratene", "osobny_udaj")[2] for k in range(4)]
    s.mesiac()
    assert s.u("a").doveryhodnost == 0
    for r in rozhodnutia:
        s.zapis("b", "preveruje", zapis=r)          # cudzí uzol nič neodloží
    s.mesiac()
    assert s.u("a").doveryhodnost == 0
    for r in rozhodnutia:
        s.zapis("a", "preveruje", zapis=r)
    s.mesiac()
    assert s.u("a").doveryhodnost == 350 and s.u("a").preveruje_sa == tuple(rozhodnutia[:3])
    s.rozhodni(rozhodnutia[0], "uznane")
    s.rozhodni(rozhodnutia[1], "zamietnute")
    s.zapis("a", "preveruje", zapis=rozhodnutia[1])         # o zamietnutej sa znova nerozhoduje
    s.mesiac()
    assert s.u("a").preveruje_sa == tuple(rozhodnutia[2:]) and s.u("a").doveryhodnost == 350


def test_namietat_sa_da_aj_znamka_vlastneho_riesenia():
    s = Siet()
    s.pridaj("a", "b", "x", "y")
    (_, b, _), (_, cudzi, _) = s.riesenie("a", "Svitanie"), s.riesenie("b", "Súmrak")
    s.ohodnot("x", b, 5)
    zla, cudzia = s.ohodnot("y", b, 1), s.ohodnot("y", cudzi, 5)
    s.mesiac()
    s_vahou(s, "x", "y")
    s.mesiac()
    cela = ho.log100(2000)
    assert s.u("a").prinos < cela * ho.STARNUTIE[2] // 1000 == s.u("b").prinos
    s.zapis("a", "preveruje", zapis=zla)
    s.zapis("a", "preveruje", zapis=cudzia)
    s_vahou(s, "x", "y")
    s.mesiac()
    assert s.u("a").prinos == s.u("b").prinos == cela * ho.STARNUTIE[3] // 1000


def test_bez_hodnotenia():
    s = Siet()
    s.pridaj("a")
    s.riesenie("a", "Svitanie")
    s.zapis("a", "preveruje", zapis=ho.VEC_BEZ_HODNOTENIA)
    s.mesiac()
    u = s.u("a")
    assert u.bez_hodnotenia and (u.hodnotenie, u.uroven, u.body, u.vaha) == (0, "novy", (), 100)
    s.zapisy[-1] = (s.zapisy[-1][0], None)                  # výmaz voľbu zruší
    s.mesiac()
    assert s.u("a").doveryhodnost == 525


# --- pevné vzorky ----------------------------------------------------------------------------------------------------


def vzorky():
    """Malá sieť, na ktorej si výpočet overí aj program v inom jazyku."""
    s = Siet()
    s.pridaj(*"abcd")
    _, b1, _ = s.riesenie("a", "Svitanie")
    s.riesenie("b", "Súmrak", "vratene", "nepravdivy_popis")
    for m, znamka in (("b", 5), ("c", 4), ("d", 1)):
        s.ohodnot(m, b1, znamka)
    s.mesiac()
    _, b2, _ = s.riesenie("c", "Tichý vetrák")
    s.ohodnot("a", b2)
    s.ohodnot("c", b1, 5)
    s.zapis("d", "sprava", tema=hexa("tema"))
    s.zapis("d", "poznatok", cislo=2)
    s.mesiac(2)
    s.odisiel("d")
    s.mesiac()
    return {
        "popis": "Pevné vzorky výpočtu hodnotenia. Podpisy v zápisoch nie sú platné, výpočet ich neoveruje.",
        "verzia": ho.VERZIA, "centrala": CENTRALA, "den": s.den, "zapisy": s.zapisy,
        "uzavierky": {str(n): u for n, u in s.doterajsie.items()}, "preukazy": s.preukazy, "predosla": s.predosla,
        "tabulka": s.v.tabulka, "odtlacok": ho.odtlacok(s.v.tabulka),
        "body": {u.kod: [[b.zlozka, b.hodnota, b.zapis, b.dovod] for b in u.body] for u in s.v.uzly.values()},
        "log100": {str(v): ho.log100(v) for v in (0, 100, 500, 1000, 2718, 10000, 165000)},
        "body_riesenia": [[*x, ho.body_riesenia(*x)] for x in ((2000, 8000, 0), (2500, 7000, 7), (90000, 300000, 41))]}


def test_vzorky_sa_nezmenili():
    ulozene = json.loads(CESTA_VZORIEK.read_text(encoding="utf-8"))
    assert ulozene == json.loads(json.dumps(vzorky()))
    v = ho.vypocitaj(ulozene["zapisy"], den=ulozene["den"], uzavierky={int(n): u for n, u in ulozene["uzavierky"].items()},
                     preukazy=ulozene["preukazy"], centrala=lambda n: ulozene["centrala"], predosla=ulozene["predosla"])
    assert ho.odtlacok(v.tabulka) == ulozene["odtlacok"]


if __name__ == "__main__":
    CESTA_VZORIEK.write_text(json.dumps(vzorky(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
