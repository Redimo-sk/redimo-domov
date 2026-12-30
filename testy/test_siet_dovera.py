"""Vlastné hodnotenie iných domov (jadro/siet/dovera.py): výpočet, čo rozhoduje a čo sa zverejní.

Domácnosti, kľúče aj texty sú vymyslené a deň je pevný. Hodnotí vždy dom „a“.
"""
import json
import random
import sqlite3

import pytest

from test_krok14 import sluzba
from test_siet_pero import podpisovac, s_perom
from test_siet_sklad import Svet, id, odchod, vymen
from test_siet_vetva import Skupina
from test_siet_vymena import ZACIATOK, Podpisany, Siet, kluc
from test_siet_zapis import hexa, kod

from rd import vetva as rv
from rd import zaloha
from rd.kroky import k14_siet as k14

from siet import dovera as do
from siet import pero as pe
from siet import schranka as sch
from siet import vetva as ve
from siet import zapis
from siet.zapis import ChybaSiete

DNES, DAVNO = "2027-01-12", "2026-12-01"           # deň z hlavičiek vymyslených zápisov a nasadenie, ktoré sa už osvedčilo


class Dom:
    """Sieť `uzly` očami domu „a“."""

    def __init__(self, uzly="abcdef", svet=None):
        self.svet, self.balikov = svet or Svet(uzly), 0
        self.s = self.svet.s
        sch.Schranka(self.s).uloz("ja", "", kod("a"))

    def riesenie(self, m, **zmeny):
        self.balikov += 1
        return id(self.svet.zapis(m, "riesenie", **{"odtlacok": hexa(f"balik {m} {self.balikov}"), **zmeny}))

    def skus(self, m, stav="nasadene", den=DAVNO, druh="riesenie"):
        """Dom „a“ skúsil vec od domu `m`."""
        i = self.riesenie(m) if druh == "riesenie" else id(self.svet.zapis(m, druh))
        do.zapis_skusenost(self.s, kod("a"), i, stav, den)
        return i

    def povedal(self, kto, koho, uroven="osvedceny"):
        return self.svet.zapis(kto, "dovera", uzol=kod(koho), uroven=uroven)

    def d(self, den=DNES):
        return do.Dovera(self.s, kod("a"), den)

    def h(self, m, den=DNES):
        return self.d(den).daj(kod(m))

    def cisla(self, sklad=None):
        return {u: (h.cislo, h.hlasy) for u, h in do.Dovera(sklad or self.s, kod("a"), DNES).uzly.items()}


# --- vlastná skúsenosť ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("pocty, vyjde, uroven", [
    ({}, 0, "novy"), ({"skusa": 3}, 0, "novy"),
    ({"ponechane": 1}, 428, "pomohol"), ({"ponechane": 2}, 600, "osvedceny"), ({"pomohlo": 1}, 200, "pomohol"),
    ({"vratene": 1}, -428, "sklamal"), ({"ponechane": 1, "vratene": 1}, 0, "zmiesany"),
    ({"potvrdeny": 1}, 200, "novy"), ({"potvrdeny": 50}, 333, "novy"), ({"vyvrateny": 1}, -200, "sklamal"),
    ({"ponechane": 40, "pomohlo": 9, "skodlive": 1}, -1000, "skodi"),
])
def test_vlastna_skusenost_ma_presne_cislo_a_uroven(pocty, vyjde, uroven):
    h = do.Hodnotenie("x", pocty)
    assert (h.vlastne, h.cislo, h.uroven) == (vyjde, vyjde, uroven)


def test_riesenie_sa_osvedci_az_po_strnastich_dnoch():
    dom = Dom()
    i = dom.skus("b", den="2027-01-01")
    assert (dom.h("b", "2027-01-14").uroven, dom.h("b", "2027-01-15").uroven) == ("novy", "pomohol")
    do.zapis_skusenost(dom.s, kod("a"), i, "nasadene", "2027-01-10")            # opakované hlásenie dni nezačne rátať znova
    assert dom.h("b", "2027-01-15").uroven == "pomohol"
    do.zapis_skusenost(dom.s, kod("a"), i, "vratene", "2027-01-16")
    assert dom.h("b", "2027-01-16").uroven == "sklamal"
    do.zapis_skusenost(dom.s, kod("a"), i, "zabudni", "2027-01-17")
    assert dom.h("b", "2027-01-17") == do.Hodnotenie(kod("b"))


def test_dom_bez_skusenosti_ma_najnizsiu_uroven_a_nikoho_nevymysli():
    dom = Dom()
    dom.riesenie("b")
    assert dom.h("b").uroven == "novy" and dom.d().najviac() == [] and do.Dovera(dom.s, None, DNES).uzly == {}


def test_skusenost_sa_viaze_na_presny_zapis_a_chyba_povie_co_robit():
    dom = Dom()
    riesenie, sprava = dom.riesenie("b"), id(dom.svet.zapis("c", "sprava"))
    moje, hlas = dom.riesenie("a"), id(dom.svet.zapis("b", "hlas"))
    for vec, stav, dovod in ((riesenie, "pomohlo", "stav"), (sprava, "nasadene", "stav"), (hlas, "pomohlo", "stav"),
                             (moje, "nasadene", "vlastny"), (hexa("nic"), "nasadene", "nenajdene"), ("kratke", "nasadene", "tvar")):
        with pytest.raises(ChybaSiete) as e:
            do.zapis_skusenost(dom.s, kod("a"), vec, stav, DNES)
        assert e.value.dovod == dovod
    assert dom.s.db.riadky("SELECT * FROM siet_skusenosti") == []
    assert do.zapis_skusenost(dom.s, kod("a"), sprava, "pomohlo", DNES) == kod("c") and dom.h("c").cislo == 200


def test_skusenost_sa_odvodi_aj_z_vlastneho_dennika():
    dom = Dom()
    for m in "bcde":
        dom.riesenie(m, odtlacok=hexa(m))
    dom.svet.zapis("a", "nasadenie", odtlacok=hexa("b"), podarilo=False, kod="krok.04-ha")
    dom.svet.zapis("a", "hodnotenie", odtlacok=hexa("c"), dni=30, znamka=4)
    dom.svet.zapis("a", "hodnotenie", odtlacok=hexa("d"), dni=30, znamka=2)
    dom.svet.zapis("a", "nasadenie", odtlacok=hexa("e"), podarilo=True, kod=None)
    dom.svet.zapis("f", "nasadenie", odtlacok=hexa("e"), podarilo=False, kod=None)       # cudzia skúsenosť nie je naša
    assert [dom.h(m).uroven for m in "bcde"] == ["sklamal", "pomohol", "novy", "novy"]
    assert dom.h("e", "2027-01-26").uroven == "pomohol"
    dom.riesenie("f", odtlacok=hexa("c"))               # ten istý balík ponúka aj niekto iný
    assert [dom.h(m).uroven for m in "cf"] == ["novy", "novy"]


def test_vratene_riesenie_sa_neponukne_ani_od_druheho_autora():
    dom, balik = Dom(), hexa("spolocny balik")
    dom.riesenie("b", odtlacok=balik)
    dom.svet.zapis("a", "nasadenie", odtlacok=balik, podarilo=False, kod=None)
    assert balik in dom.d().zle
    kopia = dom.riesenie("c", odtlacok=balik)           # body sa nepripíšu nikomu, zákaz ponuky ostane
    d = dom.d()
    assert balik in d.zle and d.ponuky([{"id": kopia, "uzol": kod("c"), "odtlacok": balik}]) == []
    assert [dom.h(m).uroven for m in "bc"] == ["novy", "novy"]


def test_povodny_den_sa_cita_v_tej_istej_transakcii_ako_zapis(monkeypatch):
    dom, citania = Dom(), []
    i, povodny = dom.skus("b"), dom.s.db.jeden

    def jeden(sql, *args):
        if "siet_skusenosti" in sql:                    # súbežný príkaz by inak medzi čítaním a zápisom zmenil výsledok
            citania.append(dom.s.db._v_transakcii)
        return povodny(sql, *args)
    monkeypatch.setattr(dom.s.db, "jeden", jeden)
    for stav in ("nasadene", "vratene", "zabudni"):
        do.zapis_skusenost(dom.s, kod("a"), i, stav, DNES)
    assert citania == [True] * 3


def test_posudok_sa_potvrdi_alebo_vyvrati_podla_toho_ako_riesenie_dopadlo_tu():
    dom = Dom()
    dobre, zle, nevieme = dom.skus("b"), dom.skus("b", "vratene"), dom.skus("b", den=DNES)
    balik = {i: t["odtlacok"] for i, _, t in do._zapisy(dom.s, "riesenie")}
    for m, i, vysledok in (("c", dobre, "vratit"), ("c", dobre, "prijat"), ("c", zle, "vratit"), ("d", dobre, "vratit"),
                           ("e", nevieme, "vratit"), ("b", dobre, "prijat")):
        dom.svet.zapis(m, "posudok", odtlacok=balik[i], vysledok=vysledok, nalezy=[])
    assert [dom.h(m).pocty for m in "cde"] == [{"potvrdeny": 2}, {"vyvrateny": 1}, {}]
    assert "potvrdeny" not in dom.h("b").pocty                                  # vlastné riešenie si nikto nepotvrdí
    assert dom.h("c").uroven == "novy" and dom.h("c").poradie > dom.h("e").poradie > dom.h("d").poradie


# --- povesť -----------------------------------------------------------------------------------------------------------


def test_povest_vazi_vlastna_skusenost_s_hodnotitelom_a_ide_len_o_krok():
    dom = Dom()
    dom.skus("b")
    dom.povedal("b", "c")
    dom.povedal("c", "d")
    assert dom.h("c").cislo == 29 == 100 * 1000 * 428 // (1000 * 1428)
    assert dom.h("d").hlasy == (("osvedceny", 0),) and dom.h("d").poradie == (0, 0)      # c má len povesť, jeho slovo nič neváži
    dom.skus("b", "skodlive")
    assert dom.h("c") == do.Hodnotenie(kod("c"))                                # komu dom neverí, toho slovo sa neráta


@pytest.mark.parametrize("uroven", ["osvedceny", "skodi"])
def test_falosne_uzly_nezmenia_poradie_ponuku_ani_suseda(uroven):
    falosne = [f"f{i}" for i in range(40)]
    dom = Dom(["a", "b", "c", *falosne])
    ponuka = [{"id": dom.riesenie(m), "uzol": kod(m)} for m in "bc"]
    pred = dom.d().susedia([kod(m) for m in "bc"])
    for m in falosne:
        dom.povedal(m, "c", uroven)
        dom.povedal(m, falosne[0])                      # chvália aj seba navzájom
    h = dom.h("c")
    assert abs(h.cislo) == 9 and h.poradie == (0, 0) and h.ponuknut and dom.h("f0").poradie == (0, 0)
    assert [x["id"] for x in dom.d().ponuky(ponuka)] == [x["id"] for x in ponuka] and dom.d().najviac() == []
    assert dom.d().susedia([kod(m) for m in "bc"]) == pred


def test_falosne_hlasy_nepredbehnu_dom_s_rovnakou_vlastnou_skusenostou():
    falosne = [f"f{i}" for i in range(10)]
    dom = Dom(["a", "b", "c", *falosne])
    ponuka = [{"id": dom.skus(m, "pomohlo", druh="poznatok"), "uzol": kod(m)} for m in "bc"]
    for m in falosne:
        dom.povedal(m, "c")
    b, c = dom.h("b"), dom.h("c")
    assert (b.cislo, c.cislo) == (200, 209)             # na zobrazenie ostane číslo zo všetkých hlasov
    assert c.poradie == b.poradie == (1, 200) and [x["id"] for x in dom.d().ponuky(ponuka)] == [x["id"] for x in ponuka]


def test_falosne_hlasy_neprekrocia_hranicu_ani_s_pravym_hlasom():
    dom = Dom(["a", "b", "d", "f0", "f1", "f2"])
    dom.skus("b", "pomohlo", druh="poznatok")
    dom.povedal("b", "d", "sklamal")
    assert dom.h("d").cislo == -8 and dom.h("d").ponuknut
    for m in ("f0", "f1", "f2"):
        dom.povedal(m, "d", "skodi")
    d = dom.h("d")
    assert d.cislo == -10 and d.ponuknut and d.poradie == (0, 0)


def test_strop_plati_pre_kazdy_pocet():
    for n in (1, 7, 10, 11, 1000, 100_000):
        assert abs(do.povest([("osvedceny", 0)] * n)) < do.ROZHODUJE and do.povest([("skodi", 0)] * n) > -do.ROZHODUJE
    assert do.povest([("osvedceny", 999)] * 1000) < 100
    assert do.povest([("osvedceny", 428), *[("skodi", 0)] * 9]) == -do.povest([("skodi", 428), *[("osvedceny", 0)] * 9])


@pytest.mark.parametrize("kruh", ["bc", "bdc"])
def test_domy_ktore_sa_chvalia_navzajom_su_pod_stropom(kruh):
    dom = Dom()
    for m in kruh:
        dom.skus(m)
    for kto, koho in zip(kruh[:-1], kruh[1:]):
        dom.povedal(kto, koho)
    assert dom.h("c").hlasy == (("osvedceny", 428),)
    dom.povedal(kruh[-1], kruh[0])                      # kruh sa zavrel
    assert dom.h("c").hlasy == (("osvedceny", 0),) and dom.h("c").cislo == 428 + do.povest([("osvedceny", 0)])
    dom.povedal(kruh[-1], kruh[0], "sklamal")           # výčitka nie je vzájomná chvála
    assert dom.h("c").hlasy == (("osvedceny", 428),)


def test_vo_velkom_kruhu_bezneho_zivota_je_vzajomna_len_dvojica():
    mena = [f"m{i}" for i in range(12)]
    chvaly = {(kto, mena[(i + 1) % 12]): "pomohol" for i, kto in enumerate(mena)}
    n = do._Navzajom({**chvaly, ("m1", "m0"): "pomohol"}, "a")
    assert n("m0", "m1") and n("m1", "m0") and not n("m5", "m6")


def test_vlastna_skusenost_ma_vzdy_prevahu():
    dom = Dom()
    for m in "bcdbcd":
        dom.skus(m)
    dom.skus("e", "vratene")
    dom.skus("f", "pomohlo", druh="poznatok")
    for m in "bcd":
        dom.povedal(m, "e")
        dom.povedal(m, "f", "skodi")
    e, f = dom.h("e"), dom.h("f")
    assert e.vlastne < e.cislo < 0 and e.uroven == "sklamal" and 0 < f.cislo < f.vlastne and f.uroven == "pomohol"
    for v in ({"ponechane": 1}, {"vratene": 1}, {"pomohlo": 1}):                # nijaká povesť neotočí znamienko
        for co in ("skodi", "osvedceny"):
            h = do.Hodnotenie("x", v, ((co, 999),) * 50)
            assert h.cislo * h.vlastne > 0 and h.poradie[0] == (1 if h.vlastne > 0 else -1)
    chvaleny = do.Hodnotenie("y", {}, (("osvedceny", 999),) * 50)
    assert do.Hodnotenie("x", {"pomohlo": 1}, (("skodi", 999),) * 50).poradie > chvaleny.poradie > (0, 0)


def test_vypocet_nezavisi_od_poradia_a_ide_bez_centraly_aj_uzavierky():
    dom = Dom()
    for m in "bcd":
        dom.skus(m)
    dom.povedal("b", "e")
    dom.povedal("c", "e", "sklamal")
    dom.povedal("e", "f")
    dom.povedal("b", "e", "pomohol")
    dom.povedal("f", "b", None)
    ako, zapisy = dom.cisla(), [z for m in "bcdef" for z in dom.s.dennik(kod(m))]
    assert ako[kod("e")][1] == (("pomohol", 428), ("sklamal", 428))
    riadky = dom.s.db.riadky("SELECT vec, uzol, stav, den FROM siet_skusenosti")
    for semienko in range(4):
        inak, nahoda = dom.svet.sklad(), random.Random(semienko)
        for z in nahoda.sample(zapisy, len(zapisy)):
            inak.vloz(*z)
        for r in nahoda.sample(riadky, len(riadky)):
            inak.db.zmen("INSERT INTO siet_skusenosti (vec, uzol, stav, den) VALUES (%s,%s,%s,%s)", *r.values())
        assert dom.cisla(inak) == ako
    for t in ("siet_uzavierky", "siet_poverenia", "siet_zoznamy"):
        dom.s.db.zmen(f"DELETE FROM {t}")
    assert dom.cisla() == ako


# --- o čom rozhoduje --------------------------------------------------------------------------------------------------


@pytest.fixture
def pero(tmp_path):
    dom = Dom(svet=Podpisany("abcdefghijkl"))
    s_perom(dom.s)
    dom.s.uzol = dom.s._pise = kod("a")
    dom.pero, dom.pop = pe.Pero(dom.s, teraz=lambda: ZACIATOK), podpisovac(tmp_path / "p")
    return dom


def test_ponuky_zoradi_vlastne_hodnotenie_a_skodlive_neponukne(pero):
    ine = {m: pero.riesenie(m) for m in "bcdef"}
    pero.skus("e")
    vratene = pero.skus("d", "vratene")
    pero.skus("c", "skodlive")
    pero.povedal("e", "f")
    x = pero.pero.precitaj("riesenie")
    assert [r["uzol"] for r in x] == [kod(m) for m in "eefbd"]
    ids = {r["id"] for r in x}
    assert ine["c"] not in ids and vratene not in ids and ine["d"] in ids        # iné riešenie toho istého domu ešte skúsiť smie
    assert "osvedčilo" in x[0]["dovera"] and "nemáte" in x[3]["dovera"]
    assert kod("c") in {r["uzol"] for r in pero.pero.precitaj()}                # čo je v sieti celkovo, sa neskrýva
    moje = pero.riesenie("a")
    assert next(r for r in pero.pero.precitaj("riesenie") if r["id"] == moje)["dovera"] == ""


def test_od_domu_ktory_sklamal_viac_raz_sa_neponuka_nic():
    dom = Dom()
    dom.skus("b", "vratene")
    assert dom.h("b").ponuknut
    dom.skus("b", "vratene")
    assert not dom.h("b").ponuknut
    dom.skus("c")
    dom.povedal("c", "d", "skodi")                      # varovanie od domu, ktorému tento verí
    assert dom.h("d").cislo == -29 and not dom.h("d").ponuknut


def test_medzi_najlepsich_susedov_ide_komu_dom_veri(tmp_path):
    svet = Podpisany("abcdefghijkl")
    a, dom = sluzba(tmp_path, Siet(svet, "a", plny="a")), Dom(svet=svet)
    a.zaklad()
    meno = {kluc(m): m for m in "bcdefghijkl"}
    najlepsi = [meno[k] for k in a.susedia()[1:5]]
    dalsi = next(m for m in "bcdefghijkl" if m not in najlepsi)
    dom.skus(najlepsi[0], "skodlive")
    dom.skus(dalsi)
    assert a.susedia()[1:5] == [kluc(m) for m in (dalsi, *najlepsi[1:])]
    s = a.stav()
    assert [x["uzol"] for x in s["dovera"]] == [kod(dalsi)] and "osvedčilo" in s["dovera"][0]["veta"]
    assert any(v.startswith(f"Komu váš dom verí najviac: {kod(dalsi)}.") for v in s["vety"])


def test_vo_velkej_sieti_vybera_susedov_v_useku_vlastne_hodnotenie(monkeypatch):
    svet = Podpisany("abcdefghijkl")
    u, dom, videl = Siet(svet, "a", plny="a").uzly["a"], Dom(svet=svet), []
    dom.skus("k")
    dom.skus("g", "skodlive")
    monkeypatch.setattr(dom.s, "hodnotenia", lambda: {kod("g"): 900, kod("k"): 1})       # spoločné číslo hovorí opak
    monkeypatch.setattr("siet.useky.susedia", lambda moj, moji, ine, nahoda: videl.append(moji) or [])
    u.koho_volat(random.Random(1))
    poradie = sorted(videl[0], key=videl[0].get, reverse=True)
    assert poradie[0] == kod("k") and poradie[-1] == kod("g") and len(poradie) == 12


def test_vetvu_odporuci_podla_zakladatelov():
    s = Skupina().vydaj("ab")
    dom = Dom(svet=s.svet)
    assert "odporuca" not in ve.prehlad(dom.s)["vetvy"][0]                      # centrála neodporúča nič
    v, = ve.prehlad(dom.s, dom.d())["vetvy"]
    assert (v["odporuca"], v["neverim"]) == (False, False)
    dom.skus("b")
    v, = ve.prehlad(dom.s, dom.d())["vetvy"]
    assert v["odporuca"] and v["dovera"] == 428 // 3 and "zakladatelia" not in v
    assert ve._dovera(dom.s).daj(kod("b")).uroven in ("pomohol", "novy")
    dom.skus("c", "skodlive")
    v, = ve.prehlad(dom.s, dom.d())["vetvy"]
    assert (v["odporuca"], v["neverim"]) == (False, True)
    dom.s.db.zmen("DROP TABLE siet_skusenosti")
    assert ve._dovera(dom.s) is None and ve.prehlad(dom.s, None)["vetvy"][0]["id"] == s.id


@pytest.mark.parametrize("co, cast", [({"odporuca": True, "neverim": False}, "Váš dom ju odporúča"),
                                      ({"neverim": True}, "neodporúča"), ({}, None)])
def test_zoznam_vetiev_povie_odporucanie(monkeypatch, co, cast):
    vetva = {"id": hexa("v"), "nazov": "Tichý dom", "rozdiel": "Tichšie.", "pokracuje": None, "vydania": [], **co}
    v = object.__new__(rv.Vetvy)
    monkeypatch.setattr(rv.A, "nacitaj_stav", dict)
    monkeypatch.setattr(rv.Vetvy, "stav_vetou", lambda self: "Beží hlavná verzia.")
    monkeypatch.setattr(rv.Vetvy, "_siet", lambda self, *a: {"vetvy": [vetva], "stiahnute": {}})
    text = v.zoznam().text
    assert cast in text if cast else "Váš dom" not in text


def test_pri_rozdiele_plati_vlastne_cislo_a_spolocne_je_len_vedla():
    dom = Dom()
    dom.skus("b")
    dom.skus("c", "skodlive")
    tabulka = {"uzly": {kod("b"): {"hodnotenie": 12}, kod("c"): {"hodnotenie": 990}}}
    dom.s.db.zmen("INSERT INTO siet_zoznamy (id, strom, zoznam) VALUES (%s,'tabulka',%s)", dom.s.posledna()["id"], json.dumps(tabulka))
    x, = do.prehlad(dom.d())
    assert (x["uzol"], x["hodnotenie"], x["spolocne"]) == (kod("b"), 428, 12)
    assert x["veta"] == ("Vaše hodnotenie 428 z 1000: 1 riešenie sa u vás osvedčilo. Spoločné číslo siete je 12 z 1000, u vás však "
                         "platí vaše.")


def test_veta_povie_cisla_aj_povest():
    h = do.Hodnotenie("x", {"ponechane": 2, "pomohlo": 5, "vratene": 1}, (("skodi", 428),))
    assert do.veta(h) == (f"Vaše hodnotenie {h.cislo} z 1000: 2 riešenia sa u vás osvedčili, 5 rád pomohlo, 1 riešenie sa vrátilo, "
                          "domy, ktorým veríte, ho nechvália.")
    assert "−1000 z 1000: 1 vec uškodila" in do.veta(do.Hodnotenie("x", {"skodlive": 1}))
    assert "ešte nepoznáte, a to nič nerozhodne" in do.veta(do.Hodnotenie("x", {}, (("skodi", 0),)))


# --- čo sa zverejní ---------------------------------------------------------------------------------------------------


def test_zverejni_len_zmeny_bez_textu_a_druhi_vidia_aj_odvolanie(pero):
    i = pero.skus("b")
    pero.povedal("b", "c")                              # povesť sa ďalej nešíri
    sused = pero.svet.sklad()
    assert pero.pero.zverejni(pero.pop) == 1 and pero.pero.zverejni(pero.pop) == 0       # čo je na ceste, sa neopakuje
    assert pero.pero.odosli(kod("a"), pero.pop) == 1 and pero.pero.zverejni(pero.pop) == 0
    (h, t), = [z for z in pero.s.dennik(kod("a")) if z[0]["druh"] == "dovera"]
    assert h["v"] == 2 and zapis.znama(h)
    assert set(t) == {"sol", "uzol", "uroven"} and (t["uzol"], t["uroven"]) == (kod("b"), "pomohol")
    vymen(pero.s, sused)
    assert do._zverejnene(sused)[kod("a"), kod("b")] == "pomohol"
    for stav, uroven in (("skodlive", "skodi"), ("zabudni", None)):
        pero.pero.skusenost(i, stav)
        assert pero.pero.zverejni(pero.pop) == 1 and pero.pero.odosli(kod("a"), pero.pop) == 1
        vymen(pero.s, sused)
        assert do._zverejnene(sused)[kod("a"), kod("b")] == uroven
    assert pero.pero.odide()[0].startswith("3. dovera: podpísaný")


def test_naraz_odidu_najviac_tri_a_varovanie_prve(pero):
    for m in "bcdef":
        pero.skus(m, "skodlive" if m == "f" else "nasadene")
    assert pero.pero.zverejni(pero.pop) == 3 and pero.pero.telo(1)[1]["uzol"] == kod("f")
    # Presný výber Pero.odosli z .8 aj .9. Ani jedna z troch nesmie byť preň schválenou položkou.
    assert not pero.s.db.riadky("SELECT cislo, druh FROM siet_navrhy WHERE stav='schvaleny' ORDER BY cislo")
    assert pero.pero.ma_co_poslat() and pero.pero.cakaju()["pocet"] == 3
    assert pero.pero.odosli(kod("a"), pero.pop) == 3 and pero.pero.zverejni(pero.pop) == 0
    pero.svet.uzavierka("2027-01-13")
    assert pero.pero.zverejni(pero.pop) == 2


def test_zastarane_hodnotenie_v_rade_sa_nahradi_aj_ked_je_den_plny(pero):
    for m in "cd":
        pero.skus(m)
    assert pero.pero.zverejni(pero.pop) == 2
    i = pero.skus("b")
    assert pero.pero.zverejni(pero.pop) == 1            # tri čakajú na spojenie, na dnes už miesto nie je
    pero.pero.skusenost(i, "skodlive")
    assert pero.pero.zverejni(pero.pop) == 1 and pero.pero.odosli(kod("a"), pero.pop) == 3
    odislo = {t["uzol"]: t["uroven"] for h, t in pero.s.dennik(kod("a")) if h["druh"] == "dovera"}
    assert odislo == {kod("b"): "skodi", kod("c"): "pomohol", kod("d"): "pomohol"}


def test_prve_hodnotenie_v_rade_mohlo_byt_podpisane_a_ostane(pero):
    i = pero.skus("b")
    assert pero.pero.zverejni(pero.pop) == 1
    pero.pero.skusenost(i, "zabudni")
    assert pero.pero.zverejni(pero.pop) == 1 and pero.pero.odosli(kod("a"), pero.pop) == 2
    assert [t["uroven"] for h, t in pero.s.dennik(kod("a")) if h["druh"] == "dovera"] == ["pomohol", None]


def test_ked_podpisovac_odmietne_v_rade_neostane_nic(pero):
    pero.skus("b")
    pero.skus("c")
    volani = []

    def pop(*a, **kw):
        volani.append(a)
        if len(volani) == 2:
            raise ChybaSiete("podpisovac", "Podpisovač neodpovedá.")
    with pytest.raises(ChybaSiete):
        pero.pero.zverejni(pop)
    assert pero.s.db.riadky("SELECT * FROM siet_navrhy") == [] == pero.s.db.riadky("SELECT * FROM siet_navrhy_obsah")


def test_bez_suhlasu_neodide_nic_a_skusenost_ostane_doma(pero, tmp_path, monkeypatch, capsys):
    i, subor = pero.riesenie("b"), tmp_path / "suhlas.json"
    monkeypatch.setattr(pe, "SUHLAS", subor)
    monkeypatch.setattr(pe, "_otvor", lambda mena=None: pero.pero)
    monkeypatch.setattr(pe.po, "popros", lambda soket, co, **polia: pero.pop(co, **polia))
    for obsah in (None, {"verzia": 2}, {"verzia": 2, "hodnotenia": "ano"}):
        if obsah:
            subor.write_text(json.dumps(obsah), encoding="utf-8")
        assert pe.main(["skusenost", i, "skodlive"]) == 0
        von = capsys.readouterr().out
        assert "ostáva to u vás" in von and "siet suhlasim" in von and pero.s.db.riadky("SELECT * FROM siet_navrhy") == []
    subor.write_text(json.dumps({"verzia": 2, "hodnotenia": True}), encoding="utf-8")
    assert pe.main(["zverejni"]) == 0 and "hodnotení: 1" in capsys.readouterr().out
    assert pe.main(["zverejni"]) == 0 and "nič nezmenilo" in capsys.readouterr().out
    assert pe.main(["skusenost", i]) == 2 and pe.main(["skusenost", i, "neviem"]) == 1


def test_dom_bez_preukazu_nic_nezverejni(pero):
    pero.skus("b")
    sch.Schranka(pero.s).zmaz("ja")
    assert pero.pero.zverejni(pero.pop) == 0


def test_tvar_zapisu_nema_miesto_na_text():
    telo = zapis.nove_telo({"uzol": kod("b"), "uroven": None})
    zapis.skontroluj_telo("dovera", telo)
    for zle in ({"uroven": "novy"}, {"uroven": "Hrozný dom"}, {"uzol": "Petrovci"}, {"text": "x"}):
        with pytest.raises(zapis.proto.ChybaProtokolu):
            zapis.skontroluj_telo("dovera", {**telo, **zle})


# --- odchod a záloha --------------------------------------------------------------------------------------------------


def test_po_odchode_domu_zmizne_aj_skusenost_s_nim():
    dom = Dom("abx")
    dom.skus("x")
    dom.skus("b")
    dom.povedal("b", "x")
    assert dom.s.prijmi_odchod(odchod("x")).stav == "prijaty"
    assert [r["uzol"] for r in dom.s.db.riadky("SELECT uzol FROM siet_skusenosti")] == [kod("b")]
    assert kod("x") not in dom.d().uzly


def test_skusenost_s_autorom_z_katalogu_zmizne_s_jeho_znackou():
    dom, znacka = Dom(), hexa("znacka")
    hlavicka = json.dumps({"uzol": kod("z"), "druh": "riesenie"})
    dom.s.db.zmen("INSERT INTO siet_katalog (id, uzol, znacka, miesto, stav, balik, hlavicka, telo) VALUES "
                  "(%s,%s,%s,1,'prijate',%s,%s,'{}')", hexa("vec"), kod("z"), znacka, hexa("jeho balik"), hlavicka)
    do.zapis_skusenost(dom.s, kod("a"), hexa("vec"), "nasadene", DAVNO)
    assert dom.h("z").uroven == "pomohol"
    dom.svet.uzavierka("2027-01-02", odchody=[znacka])
    assert dom.h("z").uroven == "novy" and dom.s.db.riadky("SELECT * FROM siet_skusenosti") == []


def test_uzavierka_rady_skusenost_s_autorom_z_katalogu_nezmaze():
    dom, znacka = Dom(), hexa("znacka")
    dom.s.db.zmen("INSERT INTO siet_katalog (id, uzol, znacka, miesto, stav, balik, hlavicka, telo) VALUES "
                  "(%s,%s,%s,1,'prijate',%s,%s,'{}')", hexa("vec"), kod("z"), znacka, hexa("jeho balik"),
                  json.dumps({"uzol": kod("z"), "druh": "riesenie"}))
    do.zapis_skusenost(dom.s, kod("a"), hexa("vec"), "nasadene", DAVNO)
    dom.svet.uzavierka("2027-01-02", vydal="rada", odchody=[znacka])        # rada nemá právo mazať údaje domácnosti
    assert [r["uzol"] for r in dom.s.db.riadky("SELECT uzol FROM siet_skusenosti")] == [kod("z")]
    assert dom.h("z").uroven == "pomohol"


def test_zabudnut_sa_da_aj_skusenost_bez_povodneho_zapisu():
    dom, vec = Dom(), hexa("obnovene zo zalohy")
    dom.s.db.zmen("INSERT INTO siet_skusenosti (vec, uzol, stav, den) VALUES (%s,%s,'pomohlo',%s)", vec, kod("b"), DAVNO)
    assert dom.h("b").uroven == "pomohol"
    assert do.zapis_skusenost(dom.s, kod("a"), vec, "zabudni", DNES) == kod("b")
    assert dom.s.db.riadky("SELECT * FROM siet_skusenosti") == [] and dom.h("b") == do.Hodnotenie(kod("b"))


def test_skusenost_je_v_zalohe_a_sluzba_ju_neprepise():
    assert "siet_skusenosti" not in zaloha._tabulky_siete() and "siet_zapisy" in zaloha._tabulky_siete()
    for kto in (k14.POUZIVATEL, k14.POUZIVATEL_RADY):
        prava, = [p for p in k14.prikazy_databazy(kto) if "siet_skusenosti" in p]
        assert prava.startswith("GRANT SELECT, DELETE ON")
    with pytest.raises(sqlite3.IntegrityError):         # iný stav databáza neprijme
        Dom().s.db.zmen("INSERT INTO siet_skusenosti (vec, uzol, stav, den) VALUES ('x','y','super','z')")
