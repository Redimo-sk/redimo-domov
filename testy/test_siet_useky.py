"""Testy pre jadro/siet/useky.py: delenie siete, výbery podľa majáka, súhrny, námietky a dôkazy.

Kľúče sú len na skúšku. Náhoda má pevné semienko.
"""

import random
from collections import Counter

import pytest

from test_siet_zapis import hexa, kod, par, sol

from siet import useky as us
from siet import zapis
from siet.zapis import ChybaSiete

M = hexa("maják")


def uzly(n, predpona="d"):
    """{uzol: hodnotenie} s rôznymi hodnoteniami; mená sú vymyslené, ale majú tvar kódu."""
    zn = "bcdfghjkmnpqrstvwxz"
    return {"uzol-" + "".join(zn[(i // 19 ** j) % 19] for j in range(9)) + predpona: i % 1000 for i in range(n)}


# --- delenie -----------------------------------------------------------------------------------------------------


def test_mala_siet_je_jeden_usek_a_pocet_sa_nekyva():
    assert [us.bity(n) for n in (1, 400, 2000)] == [0, 0, 0] and us.bity(2001) == 1
    b = 0
    for n in (1500, 2500, 1900, 900, 2100):                    # medzi 800 a 4 000 domami ostanú dva úseky
        b = us.bity(n, b)
    assert b == 1 and us.bity(799, 1) == 0 and us.bity(4001, 1) == 2
    b = 0
    for _ in range(20):
        b = us.bity(1_000_000, b)
    assert b == 9 and all(us.usek(us.miesto(u, M), 0) == 0 for u in uzly(5))


def test_po_deleni_ma_kazdy_usek_dvoch_nastupcov_a_nikto_nepreskoci():
    miesta = [us.miesto(u, M) for u in uzly(3000)]
    assert all(us.usek(m, 4) >> 1 == us.usek(m, 3) for m in miesta)
    pocty = Counter(us.usek(m, 3) for m in miesta)
    assert len(pocty) == 8 and max(pocty.values()) < 2 * min(pocty.values())
    assert us.miesto(kod("a"), M) != us.miesto(kod("a"), hexa("iný maják"))      # vopred ho nepozná nikto


def test_pri_deleni_drzi_uzol_obe_polovice_kym_nove_useky_nedobehnu():
    m = us.miesto(kod("a"), M)
    assert us.drzi(m, 3, 4, 0) == us.drzi(m, 3, 4, us.DOBEH - 1) == (us.usek(m, 3), 3)
    assert us.drzi(m, 3, 4, us.DOBEH) == (us.usek(m, 4), 4)
    assert us.drzi(m, 4, 3, 0) == (us.usek(m, 3), 3)           # po spojení hneď väčší


# --- výbery ----------------------------------------------------------------------------------------------------------


def test_vybor_je_nahodny_z_lepsej_polovice_a_vyjde_kazdemu_rovnako():
    h = uzly(400)
    v = us.vybor(h, M, 3)
    zamiesane = dict(random.Random(1).sample(sorted(h.items()), len(h)))
    assert len(set(v)) == us.VYBOR and v == us.vybor(zamiesane, M, 3)
    assert v != us.vybor(h, hexa("ďalší deň"), 3) and v != us.vybor(h, M, 4)
    hranica = sorted(h.values(), reverse=True)[len(h) // 2 - 1]
    assert all(h[u] >= hranica for u in v)
    najlepsi = set(sorted(h, key=lambda u: -h[u])[:7])
    assert sum(len(najlepsi & set(us.vybor(h, hexa(str(i)), 0))) for i in range(50)) < 50      # nie stále tí istí


def test_kontakty_balik_a_denna_kontrola():
    assert len(set(us.kontakty(uzly(300), M, 1))) == us.KONTAKTOV
    assert us.usek_balika("ff" + "0" * 62, 9) == 510 and us.usek_balika("ff" * 32, 0) == 0
    assert len(us.na_kontrolu(9, M)) == 5 and us.na_kontrolu(1, M) == [0, 1]


def test_susedia_nepretazia_najlepsich():
    h, nahoda, prichadza = uzly(1500), random.Random(7), Counter()
    ine = list(uzly(50, "x"))
    for u in h:
        s = us.susedia(u, h, ine, nahoda)
        assert len(set(s)) == 11 and u not in s and sum(x in h for x in s) == 8
        prichadza.update(x for x in s if x in h)
    assert max(prichadza.values()) < 45                        # so štyrmi najlepšími by to bolo 1 499
    assert us.susedia(kod("a"), {kod("a"): 1}, [], nahoda) == []
    assert set(us.susedia(kod("a"), {kod(m): 1 for m in "abc"}, [], nahoda)) == {kod("b"), kod("c")}


def test_denny_strop_nezahlti_jeden_autor_ani_vela_novych():
    cakaju = [(hexa(f"velky {i}"), "zahlcovac", 1000, 900) for i in range(20)]
    cakaju += [(hexa(f"maly {i}"), f"autor {i}", 100, i) for i in range(5)]
    dnes, zajtra = us.zarad_tela(cakaju, M, strop=3000)
    assert all(z[0] in dnes for z in cakaju[20:]) and sum(z[0] in dnes for z in cakaju[:20]) == 2
    assert sorted(dnes + zajtra) == sorted(z[0] for z in cakaju) and us.zarad_tela([], M) == ([], [])
    assert us.zarad_tela(cakaju[::-1], M, strop=3000) == (dnes, zajtra)


# --- súhrn a podpisy -----------------------------------------------------------------------------------------------------


KLUCE = [par(f"výbor {i}") for i in range(us.VYBOR)]
VEREJNE = [k.jwk["x"] for k in KLUCE]
UDAJE = [(kod(m), 100 * i, "clen") for i, m in enumerate("abcdefg", 1)]
STVORICE = [(sol(m), kod(m), i, hexa("koniec " + m)) for i, m in enumerate("abcdefg", 1)]


def suhrn(usek=2, b=3, udaje=UDAJE, stvorice=STVORICE, **zmeny):
    s = us.suhrn(usek, b, uzavierka=40, predosla=M, zapisy=[zapis.list_stromu(*q) for q in stvorice],
                 hodnotenia=[us.list_hodnotenia(*u) for u in udaje])
    return {**s, **zmeny}


def podpisy(s, *kto):
    return [us.podpis_suhrnu(s, KLUCE[i]) for i in kto]


def odmietne(dovod, f, *a, **kw):
    with pytest.raises(ChybaSiete) as e:
        f(*a, **kw)
    assert e.value.dovod == dovod


def test_suhrn_plati_so_styrmi_podpismi_vlastneho_vyboru():
    s = suhrn()
    assert len(us.over_suhrn(s, podpisy(s, 0, 2, 4, 6), VEREJNE)) == 4
    odmietne("podpisy", us.over_suhrn, s, podpisy(s, 0, 1, 2, 2), VEREJNE)      # jeden dvakrát
    cudzie = [us.podpis_suhrnu(s, par(f"cudzí {i}")) for i in range(5)]
    odmietne("podpisy", us.over_suhrn, s, podpisy(s, 0, 1, 2) + cudzie, VEREJNE)
    odmietne("podpisy", us.over_suhrn, suhrn(uzlov=8), podpisy(s, 0, 1, 2, 3), VEREJNE)
    odmietne("tvar", us.over_suhrn, {**s, "usek": 8}, [], VEREJNE)               # úsek 8 pri troch bitoch nie je


def test_rozdelena_siet_nevyda_dva_platne_suhrny():
    a, b = suhrn(), suhrn(udaje=UDAJE[:3])
    pa, pb = podpisy(a, 0, 1, 2, 3), podpisy(b, 3, 4, 5, 6)
    vinni = us.dvojite((a, pa), (b, pb), VEREJNE)
    assert vinni == {VEREJNE[3]}
    for s, p in ((a, pa), (b, pb)):
        odmietne("podpisy", us.over_suhrn, s, p, VEREJNE, zrusene=vinni)
    assert us.dvojite((a, pa), (a, pa), VEREJNE) == us.dvojite((a, pa), (suhrn(usek=3), pb), VEREJNE) == frozenset()


def test_jeden_poctivy_clen_zvrati_dohodu_styroch():
    """Štyria podpíšu, že uzol `c` má 900 bodov, hoci má 300."""
    falosne = [u if u[0] != kod("c") else (kod("c"), 900, "clen") for u in UDAJE]
    s = suhrn(udaje=falosne)
    p = podpisy(s, 1, 2, 3, 4)
    us.over_suhrn(s, p, VEREJNE)

    def spravne(strom, udaj):
        skutocne = {us.list_hodnotenia(*u) for u in UDAJE}
        ma = next((us.list_hodnotenia(*u) for u in UDAJE if u[0] == udaj[0]), None)
        return ma if ma in skutocne else None
    listy = [us.list_hodnotenia(*u) for u in falosne]
    n = {"strom": "hodnotenia", "list": listy[2], "dokaz": zapis.dokaz(listy, listy[2]), "udaj": list(falosne[2])}
    assert us.posud_namietku(n, s, p, VEREJNE, spravne) == {VEREJNE[i] for i in (1, 2, 3, 4)}
    assert us.stav_suhrnu(40, 40, False) == "predbezny" and us.stav_suhrnu(40, 41, False) == "konecny"
    assert us.stav_suhrnu(40, 41, True) == "zruseny"

    pravda = {**n, "list": listy[0], "dokaz": zapis.dokaz(listy, listy[0]), "udaj": list(falosne[0])}
    odmietne("neopravnena", us.posud_namietku, pravda, s, p, VEREJNE, spravne)
    odmietne("udaj", us.posud_namietku, {**n, "udaj": list(falosne[1])}, s, p, VEREJNE, spravne)
    odmietne("udaj", us.posud_namietku, {**n, "udaj": 7}, s, p, VEREJNE, spravne)
    odmietne("strom", us.posud_namietku, {**n, "list": hexa("iný")}, s, p, VEREJNE, spravne)
    odmietne("tvar", us.posud_namietku, {"strom": "hlasy"}, s, p, VEREJNE, spravne)


# --- dôkaz až po uzávierku siete ----------------------------------------------------------------------------------------------


def test_dokaz_od_zapisu_po_uzavierku_siete():
    b = 3
    suhrny = {u: suhrn(usek=u) for u in range(8) if u != 5}    # úsek 5 deň vynechal
    k = us.koren_siete(suhrny, b)
    listy = [us.list_hodnotenia(*u) for u in UDAJE]
    d = us.dokaz_siete(suhrny, b, 2, listy, listy[4])
    assert us.over_dokaz_siete(k, b, "hodnotenia", listy[4], d)
    assert not us.over_dokaz_siete(k, b, "zapisy", listy[4], d) and not us.over_dokaz_siete(k, 2, "hodnotenia", listy[4], d)
    assert not us.over_dokaz_siete(k, b, "hodnotenia", hexa("iný"), d)
    assert not us.over_dokaz_siete(hexa("iný koreň"), b, "hodnotenia", listy[4], d)
    vedla = {**d, "v_sieti": {**d["v_sieti"], "poradie": 3}}
    assert not us.over_dokaz_siete(k, b, "hodnotenia", listy[4], vedla)          # súhrn stojí na inom mieste
    zmeneny = {**d, "suhrn": {**d["suhrn"], "uzlov": 99}}
    assert not us.over_dokaz_siete(k, b, "hodnotenia", listy[4], zmeneny) and not us.over_dokaz_siete(k, b, "hodnotenia", listy[4], {})
    assert k != us.koren_siete({**suhrny, 5: suhrn(usek=5)}, b)
    odmietne("usek", us.koren_siete, {0: suhrn(usek=1)}, b)


def test_dokaz_v_milionovej_sieti_ma_najviac_styridsat_odtlackov():
    listy = [us.list_hodnotenia(u, h, "clen") for u, h in uzly(2000).items()]
    s = us.suhrn(300, 9, uzavierka=1, predosla=M, zapisy=[], hodnotenia=listy)
    d = us.dokaz_siete({300: s}, 9, 300, listy, listy[77])
    assert us.over_dokaz_siete(us.koren_siete({300: s}, 9), 9, "hodnotenia", listy[77], d)
    assert len(d["v_useku"]["cesta"]) + len(d["v_sieti"]["cesta"]) <= 40


def test_jediny_usek_ma_rovnake_stromy_ako_doterajsia_uzavierka():
    s = suhrn(usek=0, b=0)
    assert s["zapisy"] == zapis.koren([zapis.list_stromu(*q) for q in STVORICE])
