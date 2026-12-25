"""Testy pre jadro/siet/useky.py a jeho napojenie na uzávierku a sklad: delenie siete, výbery, súhrny, námietky, dôkazy.

Kľúče sú len na skúšku. Náhoda má pevné semienko. `Delena` nižšie používajú aj ostatné testy siete s viacerými úsekmi;
hranice počtu domov si zmenšia, aby stačilo pár desiatok uzlov.
"""

import hashlib
import json
import random
from collections import Counter
from datetime import date, timedelta

import pytest

import test_siet_vymena as tv
from test_siet_sklad import id, novy_sklad, odchod, tabulky
from test_siet_zapis import CAS, RA, hexa, kod, par, sol, telo, vydany

from siet import sklad as sk
from siet import useky as us
from siet import uzavierka as uz
from siet import zapis
from siet.zapis import ChybaSiete

M = hexa("maják")


def uzly(n, predpona="d"):
    """{uzol: hodnotenie} s rôznymi hodnoteniami; mená sú vymyslené, ale majú tvar kódu."""
    zn = "bcdfghjkmnpqrstvwxz"
    return {"uzol-" + "".join(zn[(i // 19 ** j) % 19] for j in range(9)) + predpona: i % 1000 for i in range(n)}


def odmietne(dovod, f, *a, **kw):
    with pytest.raises(ChybaSiete) as e:
        f(*a, **kw)
    assert e.value.dovod == dovod


# --- jediný úsek --------------------------------------------------------------------------------------------------


def jeden_usek(stlpce):
    """Čo dá sieť s jediným úsekom: každý bajt výmeny, sklady, uzávierky, strom a držitelia balíkov."""
    svet = tv.Podpisany("abcde", dni=3)
    s, bajty, sprav = tv.Siet(svet, "abcde", semienko=11), hashlib.sha256(), [0]
    zapisy = []
    for i in range(16):
        m = s.nahoda.choice("abcde")
        zapisy.append((m, svet.zapis(m, s.nahoda.choice(("sprava", "poznatok", "hlas", "posudok")), n=1 + i // 6)))
    prvy = zapisy[0]
    zapisy += [(prvy[0], svet.zapis(prvy[0], "vymaz", zapis=id(prvy[1]))), ("b", tv.balik(svet, "b", b"balik " * 9000)),
               ("centrala", svet.zapis("centrala", "rozhodnutie", vec=id(prvy[1])))]
    for m, z in zapisy:
        s.uzly.get(m, s.uzly["a"]).sklad.vloz(*z)
    s.uzly["b"].sklad.vloz_balik(b"balik " * 9000)
    s.uzly["c"].sklad.vloz_tep(tv.tep("c", 3, svet.uzavierky[2]), s.cas)

    def cesta(b):
        bajty.update(len(b).to_bytes(4, "big") + b)
        sprav[0] += 1
        return b
    for i in range(5):
        s.kolo(cesta=cesta)
    stvorice = s.uzly["a"].sklad.stvorice()
    listy = [zapis.list_stromu(*x) for x in stvorice]
    u = svet.uzavierka("2027-01-04", koren=zapis.koren(listy), listov=len(listy), odchody=[odchod("e")["znacka"]])
    s.uzly["d"].sklad.pridaj_uzavierku(u, u["den"])
    s.uzly["a"].sklad.prijmi_odchod(odchod("e"))
    for i in range(3):
        s.kolo(cesta=cesta, bez="e")
    retaz = uz.over_retaz(svet.uzavierky, svet.s._poverenia())
    dalsia = uz.vytvor(retaz[-1], den="2027-01-05", vydal="centrala", seria=1, stvorice=stvorice, hodnotenie="0" * 64,
                       verzia_hodnotenia=1, rada=[], sol="A" * 22)

    def odtlacok(x):
        return hashlib.sha256(repr(x).encode("utf-8")).hexdigest()[:32]
    return {
        "sprav": sprav[0], "bajty": bajty.hexdigest()[:32],
        "suhrny": {m: x.sklad.suhrn()["odtlacok"][:32] for m, x in s.uzly.items()},
        "tabulky": {m: odtlacok([(t, sorted(repr([r[c] for c in stlpce[t]]) for r in x.sklad.db.riadky(f"SELECT * FROM {t}")))
                                 for t in sorted(stlpce)]) for m, x in s.uzly.items()},
        "uzavierky": [zapis.id_uzavierky(t)[:32] for t in (*svet.uzavierky, dalsia)],
        "drzitelia": odtlacok([s.uzly["a"].sklad.drzitelia(hashlib.sha256(bytes([i])).hexdigest()) for i in range(9)]),
        "caka": {m: x.caka() for m, x in s.uzly.items()}}


def test_jediny_usek_da_na_bajt_to_iste_ako_pred_delenim_siete():
    """Vzorka je z kódu, ktorý úseky ešte nepoznal: 696 správ výmeny, všetky tabuľky, uzávierky aj držitelia balíkov."""
    vzorka = json.loads((RA / "testy" / "data" / "siet_jeden_usek.json").read_text(encoding="utf-8"))
    vysledok = jeden_usek(vzorka["stlpce"])
    assert vysledok == {k: vzorka[k] for k in vysledok}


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
    assert all(us.usek(m, 4) in us.nastupcovia(us.usek(m, 2), 2, 4) for m in miesta)
    assert list(us.nastupcovia(5, 3, 2)) == [2] and list(us.nastupcovia(2, 2, 3)) == [4, 5]
    assert us.prienik((5, 3), (2, 2)) == us.prienik((2, 2), (5, 3)) == (5, 3) and us.prienik((5, 3), (1, 2)) is None
    assert us.pokryva([(4, 3), (5, 3)], (2, 2)) and us.pokryva([(1, 1)], (2, 2)) and not us.pokryva([(4, 3)], (2, 2))
    assert not us.pokryva([(0, 2), (0, 1), (2, 2)], (0, 0)) and us.pokryva([(0, 2), (1, 2), (1, 1)], (0, 0))
    pocty = Counter(us.usek(m, 3) for m in miesta)
    assert len(pocty) == 8 and max(pocty.values()) < 2 * min(pocty.values())
    assert us.miesto(kod("a"), M) != us.miesto(kod("a"), hexa("iný maják"))      # vopred ho nepozná nikto


def deli(bity, dalsie, vynechali=(), zrusene=()):
    return {"useky": {"bity": bity, "dalsie": dalsie, "vynechali": list(vynechali), "zrusene": list(zrusene)}}


def test_pri_deleni_drzi_uzol_obe_polovice_kym_nove_useky_nedobehnu():
    m = us.miesto(kod("a"), M)
    moj, brat = us.usek(m, 4), us.usek(m, 4) ^ 1
    pred, ohlasena, po = [deli(3, 3)] * 9, deli(3, 4), deli(4, 4)

    def drzi(*tela):                                            # tela od najstaršej
        return us.drzi(m, [*pred, *tela][::-1])
    stary, novy = (us.usek(m, 3), 3), (moj, 4)
    assert drzi() == drzi(ohlasena) == drzi(ohlasena, *[po] * us.DOBEH) == stary
    assert drzi(ohlasena, *[po] * (us.DOBEH + 1)) == novy       # siedmy súhrn je konečný až ôsmou uzávierkou
    for chyba in (deli(4, 4, vynechali=[brat]), deli(4, 4, vynechali=[moj])):
        assert drzi(ohlasena, chyba, *[po] * us.DOBEH) == stary and drzi(ohlasena, chyba, *[po] * 8) == novy
    zrusil = deli(4, 4, vynechali=[moj], zrusene=[moj])         # námietka včera uspela, preto dnes súhrn nie je
    assert drzi(ohlasena, po, zrusil, *[po] * 7) == stary and drzi(ohlasena, po, zrusil, *[po] * 8) == novy
    assert drzi(ohlasena, *[po] * 60, *[deli(4, 4, vynechali=[brat])] * 60) == novy     # dlhý výpadok brata nič nevráti
    assert drzi(deli(3, 2)) == (us.usek(m, 2), 2)               # po spojení hneď väčší
    assert us.drzi(m, [{}, {}]) == (0, 0)


# --- výbery ----------------------------------------------------------------------------------------------------------


def test_vybor_je_nahodny_z_lepsej_polovice_a_vyjde_kazdemu_rovnako():
    h = uzly(400)
    miesta = {u: us.miesto(u, M) for u in h}
    k = us.kandidati(h, miesta)
    v = us.vybor(k, M, 0, 0)
    zamiesane = dict(random.Random(1).sample(sorted(h.items()), len(h)))
    assert len(set(v)) == us.VYBOR and v == us.vybor(us.kandidati(zamiesane, miesta), M, 0, 0)
    assert v != us.vybor(k, hexa("ďalší deň"), 0, 0)
    hranica = sorted(h.values(), reverse=True)[len(h) // 2 - 1]
    assert all(h[u] >= hranica for u in v)
    najlepsi = set(sorted(h, key=lambda u: -h[u])[:7])
    assert sum(len(najlepsi & set(us.vybor(k, hexa(str(i)), 0, 0))) for i in range(50)) < 50      # nie stále tí istí
    # Po delení stačia kandidáti starého úseku, po spojení oboch; výbor je vždy len z uzlov toho úseku.
    for u in range(4):
        assert all(us.usek(miesta[x], 2) == u for x in us.vybor(k, M, u, 2))
    polovice = [[x for x in k if us.usek(x[1], 1) == u] for u in (0, 1)]
    assert us.vybor(polovice[1] + polovice[0], M, 0, 0) == v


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
UDAJE = [[sol(m), kod(m), 100 * i, "novy", 1000, 2, "2027-01-01"] for i, m in enumerate("abcdefg", 1)]
STVORICE = [[sol(m), kod(m), i, hexa("koniec " + m)] for i, m in enumerate("abcdefg", 1)]


def suhrn(usek=2, b=3, udaje=UDAJE, stvorice=STVORICE, uzavierka=40, predosla=M, **zmeny):
    s = us.suhrn(usek, b, uzavierka=uzavierka, predosla=predosla, zapisy=stvorice, hodnotenia=udaje, tabulka={"v": 1})
    return {**s, **zmeny}


def podpisy(s, *kto):
    return [us.podpis_suhrnu(s, KLUCE[i]) for i in kto]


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


FALOSNE = [u if u[1] != kod("c") else [*u[:2], 900, *u[3:]] for u in UDAJE]      # uzol `c` má v skutočnosti 300 bodov


def spravne(strom, udaj):
    if udaj is None:
        return us.odtlacok_zoznamu([]) if strom in ("bez_textu", "cudzie", "vybor", "katalog", "trapenia") else zapis.koren(
            us.listy(strom, {"hodnotenia": UDAJE, "zapisy": STVORICE, "hlasy": []}[strom]))
    return next((us.list_hodnotenia(*u) for u in UDAJE if u[1] == udaj[1]), None)


def test_jeden_poctivy_clen_zvrati_dohodu_styroch():
    s = suhrn(udaje=FALOSNE)
    p = podpisy(s, 1, 2, 3, 4)
    us.over_suhrn(s, p, VEREJNE)
    listy = us.listy("hodnotenia", FALOSNE)
    n = {"strom": "hodnotenia", "list": listy[2], "dokaz": zapis.dokaz(listy, listy[2]), "udaj": FALOSNE[2]}
    assert us.posud_namietku(n, s, p, VEREJNE, spravne) == {VEREJNE[i] for i in (1, 2, 3, 4)}

    pravda = {**n, "list": listy[0], "dokaz": zapis.dokaz(listy, listy[0]), "udaj": FALOSNE[0]}
    odmietne("neopravnena", us.posud_namietku, pravda, s, p, VEREJNE, spravne)
    for zly in (FALOSNE[1], 7, "text", [1.5] * 7, FALOSNE[2][:3], {"a": 1}):
        odmietne("udaj", us.posud_namietku, {**n, "udaj": zly}, s, p, VEREJNE, spravne)
    odmietne("strom", us.posud_namietku, {**n, "list": hexa("iný")}, s, p, VEREJNE, spravne)
    for zla in ({"strom": "nic"}, {**n, "strom": ["hodnotenia"]}, {**n, "navyse": 1}, 7):
        odmietne("tvar", us.posud_namietku, zla, s, p, VEREJNE, spravne)


def test_zatajeny_falosny_udaj_sa_da_namietat_celym_stromom():
    """Vinníci vydajú zoznamy s nečitateľným listom a falošných 900 bodov chcú ukázať, až keď bude súhrn konečný."""
    s = suhrn(udaje=FALOSNE)
    p = podpisy(s, 1, 2, 3, 4)
    zatajene = [us.list_hodnotenia(*u) if u[1] == kod("c") else u for u in FALOSNE]
    assert us.sedi_zoznam(s, "hodnotenia", zatajene)            # strom sedí, čo je v liste, z neho nikto nevie
    cely = {"strom": "hodnotenia", "list": None, "dokaz": None, "udaj": None}
    assert len(us.posud_namietku(cely, s, p, VEREJNE, spravne)) == 4
    odmietne("neopravnena", us.posud_namietku, {**cely, "strom": "zapisy"}, s, p, VEREJNE, spravne)
    odmietne("neopravnena", us.posud_namietku, {**cely, "strom": "vybor"}, s, p, VEREJNE, spravne)
    assert len(us.posud_namietku(cely, s, p, VEREJNE, lambda strom, udaj: None)) == 4       # zoznam nevydali vôbec


def test_stav_suhrnu_urci_az_dalsia_uzavierka():
    t = deli(3, 3, vynechali=[5])
    assert [us.stav_suhrnu(t, d, 2) for d in (None, deli(3, 3), deli(3, 3, zrusene=[2]))] == ["predbezny", "konecny", "zruseny"]
    assert us.stav_suhrnu(t, deli(3, 3), 5) == "vynechal"


# --- dôkaz až po uzávierku siete ----------------------------------------------------------------------------------------------


def uzavierka_zo(suhrny, b, cislo=40, predosla=M):
    chybaju = [u for u in range(1 << b) if u not in suhrny]
    return {"cislo": cislo, "predosla": predosla, "koren": us.koren_siete(suhrny, b), **deli(b, b, vynechali=chybaju)}


def test_dokaz_od_zapisu_po_uzavierku_siete():
    b = 3
    suhrny = {u: suhrn(usek=u) for u in range(8) if u != 5}    # úsek 5 deň vynechal
    t, dalsia, x = uzavierka_zo(suhrny, b), deli(b, b), us.list_hodnotenia(*UDAJE[4])
    d = us.dokaz(suhrny[2], us.cesta_useku(suhrny, b, 2), "hodnotenia", UDAJE, UDAJE[4])
    assert us.over_dokaz(t, dalsia, "hodnotenia", x, d)
    assert not us.over_dokaz(t, None, "hodnotenia", x, d)                       # predbežný súhrn ešte nič nedokáže
    assert not us.over_dokaz(t, deli(b, b, zrusene=[2]), "hodnotenia", x, d)     # zrušený nikdy
    assert not us.over_dokaz(t, dalsia, "zapisy", x, d) and not us.over_dokaz(t, dalsia, "hodnotenia", hexa("iný"), d)
    for zle in ({**t, "koren": hexa("iný")}, {**t, "cislo": 41}, {**t, "predosla": hexa("iná")}, {**t, **deli(2, 2)},
                {**t, "useky": None}):
        assert not us.over_dokaz(zle, dalsia, "hodnotenia", x, d)
    vedla = {**d, "v_sieti": {**d["v_sieti"], "poradie": 3}}
    zmeneny = {**d, "suhrn": {**d["suhrn"], "uzlov": 99}}
    assert not any(us.over_dokaz(t, dalsia, "hodnotenia", x, z) for z in (vedla, zmeneny, {}, None))
    assert t["koren"] != us.koren_siete({**suhrny, 5: suhrn(usek=5)}, b)
    odmietne("usek", us.koren_siete, {0: suhrn(usek=1)}, b)


def test_dokaz_v_milionovej_sieti_ma_najviac_styridsat_odtlackov():
    udaje = [[sol(u), u, h, "novy", 1000, 2, None] for u, h in uzly(2000).items()]
    s = suhrn(usek=300, b=9, udaje=udaje)
    t = uzavierka_zo({300: s}, 9)
    d = us.dokaz(s, us.cesta_useku({300: s}, 9, 300), "hodnotenia", udaje, udaje[77])
    assert us.over_dokaz(t, deli(9, 9), "hodnotenia", us.list_hodnotenia(*udaje[77]), d)
    assert len(d["v_useku"]["cesta"]) + len(d["v_sieti"]["cesta"]) <= 40


def test_zoznam_sedi_len_cely_a_v_spravnom_tvare():
    s = suhrn()
    assert us.sedi_zoznam(s, "hodnotenia", UDAJE) and us.sedi_zoznam(s, "zapisy", STVORICE[::-1])
    assert us.sedi_zoznam(s, "tabulka", {"v": 1}) and us.sedi_zoznam(s, "katalog", [])
    bez = [us.list_hodnotenia(*x) if x[1] == kod("b") else x for x in UDAJE]        # uzol `b` medzitým odišiel
    assert us.sedi_zoznam(s, "hodnotenia", bez)
    for strom, zly in (("hodnotenia", UDAJE[1:]), ("hodnotenia", STVORICE), ("hodnotenia", None), ("katalog", [[1]]),
                       ("vybor", [kod("a")]), ("tabulka", {"v": 2}), ("tabulka", [])):
        assert not us.sedi_zoznam(s, strom, zly), strom


# --- uzávierka siete s úsekmi ---------------------------------------------------------------------------------------------------


class Retaz:
    """Reťaz uzávierok, v ktorej test hovorí, ktoré úseky súhrn dodali. Súhrny sú vymyslené, pravidlá skutočné."""

    def __init__(self):
        from test_siet_uzavierka import Siet, poverenie
        self.s, self.n = Siet(5, [poverenie()]), 0

    def vytvor(self, vydal="centrala", vynechali=(), domov=None, **zmeny):
        """`domov` je počet denníkov v celej sieti."""
        self.n += 1
        p = self.s.retaz[-1]
        b = us.delenie(p.telo)["dalsie"]
        podiel = max(1, (domov or 1000) >> b)
        suhrny = {u: {**suhrn(u, b, uzavierka=p.cislo + 1, predosla=p.id), "zapisov": podiel}
                  for u in range(1 << b) if u not in vynechali} if b else None
        stvorice = [[sol(str(i)), kod(str(i)), 1, hexa(str(i))] for i in range(0 if b else domov or 3)]
        t = uz.vytvor(p, den=self.den(), vydal=vydal, seria=vydal == "centrala" and 1, stvorice=stvorice,
                      hodnotenie=hexa("h"), verzia_hodnotenia=1, rada=self.s.kluce(0), suhrny=suhrny, **zmeny)
        return t

    def den(self):
        return (date(2028, 1, 1) + timedelta(days=self.n)).isoformat()

    def pridaj(self, t):
        t = self.s.podpisana({**t, "podpisy": []}, ["pracovny"] if t["vydal"] == "centrala" else self.s.mena(0))
        return us.delenie(self.s.pridaj(t).telo)


def test_retaz_ohlasi_delenie_vopred_a_v_tichu_alebo_pri_hlasovani_sa_nemeni(monkeypatch):
    monkeypatch.setattr(us, "NAJVIAC", 20)
    monkeypatch.setattr(us, "NAJMENEJ", 4)
    r = Retaz()
    assert "useky" not in r.vytvor(domov=20)
    ohlasena = r.vytvor(domov=21)
    assert ohlasena["useky"] == {**us.JEDEN, "dalsie": 1} and ohlasena["listov"] == 21
    assert "useky" not in r.vytvor(domov=21, hlasuje_sa=True)                   # kým sa hlasuje, delenie počká
    r.pridaj(ohlasena)
    stavy = [r.pridaj(r.vytvor(domov=n, **kw)) for n, kw in (
        (100, {}), (100, {"vynechali": [3]}), (100, {"vydal": "rada"}), (100, {"vydal": "rada", "vynechali": [0, 1, 2]}),
        (100, {"hlasuje_sa": True}), (3, {}), (3, {}), (3, {}), (3, {}))]
    assert [(x["bity"], x["dalsie"]) for x in stavy] == [
        (1, 2), (2, 3), (3, 3), (3, 3), (3, 3), (3, 2), (2, 1), (1, 0), (0, 0)]
    assert "useky" not in r.s.retaz[-1].telo                                    # jediný úsek je zas na bajt ako predtým
    assert uz.over_retaz(r.s.tela(), r.s.poverenia)[-1].id == r.s.retaz[-1].id


def test_uzavierka_nesmie_delit_siet_mimo_pravidiel(monkeypatch):
    monkeypatch.setattr(us, "NAJVIAC", 20)
    monkeypatch.setattr(us, "NAJMENEJ", 4)
    r = Retaz()
    r.pridaj(r.vytvor(domov=21))
    r.pridaj(r.vytvor(domov=30))
    dobra = r.vytvor(domov=30, zrusene=[1], vynechali=[1])
    zle = {"dalsie bez dôvodu": {"dalsie": 2}, "iné bity": {"bity": 2, "dalsie": 2, "vynechali": [1, 3]},
           "nový súhrn hneď po zrušení": {"vynechali": []}, "zrušený úsek, ktorý nie je": {"zrusene": [7]}}
    for preco, zmena in zle.items():
        with pytest.raises(ChybaSiete) as e:
            r.pridaj({**dobra, "useky": {**dobra["useky"], **zmena}})
        assert e.value.dovod == "useky", preco
    odmietne("useky", r.pridaj, {**dobra, "sol": sol("vybraná")})               # soľ si nikto nevolí, určila by výbory
    odmietne("useky", r.pridaj, {k: h for k, h in dobra.items() if k != "useky"})
    odmietne("tvar", r.pridaj, {**dobra, "hodnotenie": hexa("iné")})
    rada = r.vytvor("rada", domov=100)
    odmietne("useky", r.pridaj, {**rada, "useky": {**rada["useky"], "dalsie": 2}})      # v tichu centrály sa nedelí
    assert r.pridaj(dobra)["zrusene"] == [1]
    odmietne("useky", r.pridaj, r.vytvor(domov=30, zrusene=[1], vynechali=[1]))  # ten úsek včera súhrn nemal
    assert us.odhad_domov({0: {"zapisov": 30}}, 2) == 120 and us.odhad_domov({}, 2) == 0


def test_suhrn_do_uzavierky_len_od_spravneho_vyboru():
    """Výbor si overí aj centrála, ktorá úsek nedrží: kandidátov má podpísaných v poslednom konečnom súhrne."""
    p = {"cislo": 40, "sol": sol("p"), **deli(1, 1)}
    majak, h = zapis.id_uzavierky(p), {kod(f"u{i}"): i for i in range(40)}
    miesta = {u: us.miesto(u, M) for u in h}
    polovica = {x: {u: h[u] for u in h if us.usek(miesta[u], 1) == x} for x in (0, 1)}
    k = {x: us.kandidati(polovica[x], miesta) for x in (0, 1)}
    predosly = {x: suhrn(x, 1, uzavierka=39, vybor=us.odtlacok_zoznamu(k[x])) for x in (0, 1)}
    kluce = {u: par(u).jwk["x"] for u in h}
    s = suhrn(1, 1, uzavierka=41, predosla=majak)
    vybor = us.vybor(k[1], majak, 1, 1)

    def over(s=s, kto=vybor[:4], predosle=((predosly[1], k[1]),), p=p, **kw):
        return uz.over_kandidata(p, s, [us.podpis_suhrnu(s, par(u)) for u in kto], predosle, kluce, **kw)
    assert len(over()) == 4
    cudzi = [u for u in polovica[1] if u not in vybor]
    odmietne("podpisy", over, kto=cudzi)                                        # členovia úseku, ale nie výbor
    odmietne("podpisy", over, zrusene=frozenset(kluce[u] for u in vybor[:1]))
    odmietne("vybor", over, predosle=((predosly[1], us.kandidati({u: 1 for u in cudzi}, miesta)),))
    odmietne("vybor", over, predosle=((predosly[0], k[0]),))
    odmietne("vybor", over, predosle=())
    odmietne("useky", over, s=suhrn(1, 1, uzavierka=42, predosla=majak))
    odmietne("useky", over, s=suhrn(1, 1, uzavierka=41, predosla=hexa("iná")))
    # Po spojení dvoch úsekov sú kandidáti z oboch, po delení zo spoločného starého.
    spojena, delena = {"cislo": 40, **deli(1, 0)}, {"cislo": 40, **deli(1, 2)}
    m = zapis.id_uzavierky(spojena)
    oba = us.vybor(k[0] + k[1], m, 0, 0)
    assert over(suhrn(0, 0, uzavierka=41, predosla=m), oba[:4], ((predosly[0], k[0]), (predosly[1], k[1])), spojena)
    m = zapis.id_uzavierky(delena)
    assert over(suhrn(3, 2, uzavierka=41, predosla=m), us.vybor(k[1], m, 3, 2)[:4], p=delena)


# --- sklad, ktorý drží len svoj úsek --------------------------------------------------------------------------------


class Delena(tv.Podpisany):
    """Svet, ktorého sieť sa delí. `s` drží všetko a slúži ako pravda; súhrny sú z neho, hodnotenie je vymyslené."""

    def __init__(self, uzly, dni=2, **kw):
        super().__init__(uzly, dni=0, **kw)
        self.s.navyse = sk.VSETKO
        self.mena, self.den, self.retaz, self.suhrny = list(uzly), date(2027, 1, 1), [None], {}
        for _ in range(dni):
            self.dalsia()

    def udaje(self, kde):
        return [[json.loads(self.s._preukazy(u)[0]["preukaz"])["sol"], u, int(hashlib.sha256(u.encode()).hexdigest()[:2], 16),
                 "novy", 1000, 2, "2027-01-01"] for u in self.s.uzly_useku(kde) if u != kod("centrala")]

    def zoznamy(self, kde):
        """Zoznamy súhrnu úseku zo skladu, ktorý má všetko."""
        udaje = self.udaje(kde)
        miesta = {u: self.s.miesto(u) for u in self.s.uzly_useku(kde)}
        return {"zapisy": self.s.stvorice(kde), "bez_textu": [], "hodnotenia": udaje, "hlasy": [], "cudzie": [], "katalog": [],
                "vybor": us.kandidati({x[1]: x[2] for x in udaje}, miesta), "tabulka": {"v": 1, "uzly": {}}}

    def dalsia(self, den=None, vynechali=(), zrusene=(), **zmeny):
        """Uzávierka centrály zo súhrnov úsekov, ktoré súhlasia s `delenie` poslednej. Vráti jej telo."""
        den = den or self.den.isoformat()
        self.den = date.fromisoformat(den) + timedelta(days=1)
        p, b = self.retaz[-1], self.s.delenie()["dalsie"]
        self.suhrny = {}
        for u in range(1 << b) if b else ():
            if u not in vynechali:
                z = self.zoznamy((u, b))
                self.suhrny[u] = (us.suhrn(u, b, uzavierka=len(self.uzavierky) + 1, predosla=p.id, **z), z)
        t = uz.vytvor(p, vydal="centrala", seria=1, stvorice=() if b else self.s.stvorice(), verzia_hodnotenia=1, rada=[],
                      zrusene=zrusene, sol=None if b else sol(den), suhrny={u: s for u, (s, _) in self.suhrny.items()},
                      **{"den": den, "hodnotenie": hexa("h"), **zmeny})
        t = uz.pridaj_podpisy(t, [uz.podpis(t, par("pracovny"))])
        self.retaz.append(uz.over_dalsiu(p, t, self.s._poverenia()) if p else uz.over_prvu(t, self.s._poverenia()))
        self.uzavierky.append(t)
        assert self.s.pridaj_uzavierku(t, den).stav == "prijaty"
        self.zaznamenaj(self.s)
        return t

    def zaznamenaj(self, s):
        """Súhrny poslednej uzávierky aj so zoznamami do skladu, ak ich úseky drží. Tak to robí výmena."""
        n, b = len(self.uzavierky), us.delenie(self.uzavierky[-1])["bity"]
        if not b:
            for strom in ("vybor", "hodnotenia"):
                s.pridaj_zoznam(zapis.id_uzavierky(self.uzavierky[-1]), strom, self.zoznamy((0, 0))[strom], vlastny=True)
        for u, (x, zoznamy) in self.suhrny.items():
            if any(u in us.nastupcovia(*kde, b) for kde in s.drzane()):
                assert s.pridaj_suhrn(x, [], us.cesta_useku({k: v for k, (v, _) in self.suhrny.items()}, b, u)).stav == "prijaty"
                assert all(s.pridaj_zoznam(us.id_suhrnu(x), strom, z).stav == "prijaty" for strom, z in zoznamy.items())
        assert s.posledna()["cislo"] == n

    def dom(self, meno, uzavierok=None):
        """Sklad jedného domu: preukazy a uzávierky všetky, zápisy zatiaľ žiadne."""
        s = novy_sklad(uzol=kod(meno))
        for p in self.preukazy:
            s.pridaj_preukaz(p)
        for t in self.uzavierky[:uzavierok]:
            assert s.pridaj_uzavierku(t, t["den"]).stav == "prijaty"
        return s


@pytest.fixture
def male(monkeypatch):
    """Úsek má v skúške najviac osem domov, spojí sa pod dvoma."""
    monkeypatch.setattr(us, "NAJVIAC", 8)
    monkeypatch.setattr(us, "NAJMENEJ", 2)


def vyvazene(predpona, pocet, b):
    """Mená domov, ktoré sa medzi 2**b úsekov rozdelia rovnomerne. Miesto určí druhá uzávierka a tá je v každej skúške rovnaká."""
    majak, von = zapis.id_uzavierky(Delena([]).uzavierky[1]), {u: [] for u in range(1 << b)}
    i = 0
    while min(map(len, von.values())) < pocet >> b:
        von[us.usek(us.miesto(kod(f"{predpona}{i}"), majak), b)].append(f"{predpona}{i}")
        i += 1
    return [m for skupina in zip(*(x[:pocet >> b] for x in von.values())) for m in skupina]


def po_useky(svet, b, najviac=40):
    """Uzávierky, kým má sieť 2**b úsekov a každý drží len svoj."""
    for _ in range(najviac):
        svet.dalsia()
        if us.delenie(svet.uzavierky[-1])["bity"] == b == us.drzi(0, svet.s._tela_dozadu())[1]:
            return
    raise AssertionError("sieť sa nerozdelila")


MENA = vyvazene("d", 28, 2)


@pytest.fixture(scope="module")
def styri():
    """28 domov v štyroch úsekoch. Každý má dva zápisy, prvý z nich riešenie, ktoré hodnotili všetci ostatní."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(us, "NAJVIAC", 8)
        mp.setattr(us, "NAJMENEJ", 2)
        svet = Delena(MENA)
        for m in MENA:
            svet.zapis(m)
        svet.riesenie = svet.zapis(MENA[0], "riesenie", odtlacok=hexa("balik"))
        for m in MENA[1:]:
            svet.zapis(m, "hodnotenie", odtlacok=hexa("balik"))
        svet.rozhodnutie = svet.zapis("centrala", "rozhodnutie", vec=id(svet.riesenie))
        svet.pred = len(svet.uzavierky)
        po_useky(svet, 2)
        yield svet


def test_v_styroch_usekoch_drzi_kazdy_len_svoj_a_spolu_maju_vsetko(styri):
    svet, vsetko = styri, {i for ids in styri.s._ids().values() for _, i in ids}
    spolu, velkosti = set(), []
    for m in MENA:
        s = svet.dom(m)
        (u, b), = s.drzane()
        assert b == 2 and u == us.usek(s.miesto(kod(m)), 2)
        prijate = [z for x in ("centrala", *MENA) for z in svet.s.dennik(kod(x)) if s.vloz(*z).stav == "prijaty"]
        assert {h["uzol"] for h, _ in prijate} == set(svet.s.uzly_useku((u, 2)))
        assert s.stvorice((u, 2)) == svet.s.stvorice((u, 2)) and s.vloz(*svet.konce[m]).stav == "znamy"
        spolu |= {id(z) for z in prijate}
        velkosti.append(len(prijate))
    cudzi = next(x for x in MENA if not s.drzim(kod(x)))
    assert s.vloz(*svet.konce[cudzi]) == sk.Vysledok("odlozeny", "usek")
    assert spolu == vsetko and max(velkosti) < len(vsetko) / 2


def test_sestnast_usekov_sa_zlozi_do_jednej_uzavierky(monkeypatch):
    """Domov je v skúške málo, preto sú niektoré úseky prázdne; dôkaz musí vyjsť aj tak pre každý dom."""
    monkeypatch.setattr(us, "NAJVIAC", 1)
    monkeypatch.setattr(us, "NAJMENEJ", 0)
    svet = Delena([f"e{i}" for i in range(24)])
    for m in svet.mena:
        svet.zapis(m)
    for _ in range(6):
        svet.dalsia(hlasuje_sa=us.delenie(svet.uzavierky[-1])["dalsie"] == 4)
    t, posledna = svet.uzavierky[-2:]
    assert us.delenie(t)["bity"] == 4 and len(svet.suhrny) == 16 and posledna["listov"] == 24
    for m in svet.mena:
        d = svet.s.dokaz_konca(t["cislo"], kod(m))
        assert d["list"][1:3] == [kod(m), 1] and sk.TVAR_DOKAZU_KONCA(d)
        assert us.over_dokaz(t, posledna, "zapisy", zapis.list_stromu(*d["list"]), d["dokaz"])
        assert len(d["dokaz"]["v_sieti"]["cesta"]) == 4


def test_novy_uzol_nema_usek_kym_nevyjde_uzavierka_po_jeho_preukaze(styri):
    svet = styri
    novy = vydany("novy", od=len(svet.uzavierky), do="2031-01-01")
    s = svet.dom("novy")
    s.pridaj_preukaz(novy)
    assert s.miesto(kod("novy")) is None and s.drzane() == () and s.drzim(kod("novy")) and not s.drzim(kod(MENA[1]))
    s = svet.dom(MENA[1])
    s.pridaj_preukaz(novy)
    assert not s.drzim(kod("novy"))


def test_pri_deleni_sa_nic_nestrati_a_cudzie_hodnotenie_ostane(styri):
    """Dom, ktorý bol v sieti celý čas, po dobehu pustí cudzie denníky. Čo sa týka jeho uzlov, si nechá."""
    svet = styri
    inde = next(x for x in MENA if us.usek(svet.s.miesto(kod(x)) ^ svet.s.miesto(kod(MENA[0])), 2))
    for meno in (MENA[0], inde):
        s = svet.dom(meno, svet.pred)
        for x in ("centrala", *MENA):
            for z in svet.s.dennik(kod(x)):
                s.vloz(*z)
        assert s.drzane() == sk.VSETKO and len(s._ids()) == 29
        velkosti = []
        for t in svet.uzavierky[svet.pred:]:
            assert s.pridaj_uzavierku(t, t["den"]).stav == "prijaty"
            velkosti.append(len(s._ids()))
        (u, b), = s.drzane()
        moji, vsetci = set(svet.s.uzly_useku((u, b))), {kod(x) for x in MENA[1:]}
        assert velkosti[0] == 29 and sorted(velkosti, reverse=True) == velkosti
        assert velkosti[-1] == len(moji) == len(s._ids())
        cudzie = s.db.riadky("SELECT uzol, druh FROM siet_zapisy WHERE stav='cudzi'")
        if meno == MENA[0]:        # úsek autora: hodnotenia všetkých a rozhodnutie centrály
            assert {r["uzol"] for r in cudzie if r["druh"] == "hodnotenie"} == vsetci - moji
            assert (kod("centrala") in moji) != any(r["druh"] == "rozhodnutie" for r in cudzie)
            assert len(s.cudzie((u, b))) == len(cudzie) and {r["ciel"] for r in s.cudzie((u, b))} == {kod(MENA[0])}
        else:
            assert not cudzie
        kontakty = Counter(us.usek(s.miesto(x), b) for x in s.uzly_useku((0, 0)) if not s.drzim(x)
                           and x not in {r["uzol"] for r in cudzie} | {kod("centrala")})
        assert max(kontakty.values(), default=0) <= us.KONTAKTOV


def test_po_spojeni_si_uzol_druhu_polovicu_doplni_a_sklady_su_zas_rovnake(male, monkeypatch):
    svet = Delena(vyvazene("s", 12, 1))
    for m in svet.mena:
        svet.zapis(m)
    riesenie = svet.zapis(svet.mena[0], "riesenie", odtlacok=hexa("balik s"))
    for m in svet.mena[1:]:
        svet.zapis(m, "hodnotenie", odtlacok=hexa("balik s"))
    po_useky(svet, 1)
    inde = next(m for m in svet.mena if us.usek(svet.s.miesto(kod(m)) ^ svet.s.miesto(kod(svet.mena[0])), 1))
    domy = [svet.dom(m) for m in (svet.mena[0], inde)]
    zapisy = [z for m in ("centrala", *svet.mena) for z in svet.s.dennik(kod(m))]
    for s in domy:
        for z in zapisy:
            s.vloz(*z)
            s.vloz_cudzi(*z)
    assert domy[0].db.jeden("SELECT COUNT(*) AS n FROM siet_zapisy WHERE stav='cudzi'")["n"] > 0
    monkeypatch.setattr(us, "NAJMENEJ", 100)        # odteraz je na dva úseky domov málo
    monkeypatch.setattr(us, "NAJVIAC", 500)
    while svet.s.deleny():
        svet.dalsia()
        for s in domy:
            assert s.pridaj_uzavierku(svet.uzavierky[-1], svet.uzavierky[-1]["den"]).stav == "prijaty"
    for s in domy:
        for p in svet.preukazy:             # preukazy a denníky druhej polovice dajú susedia
            s.pridaj_preukaz(p)
        for z in zapisy:
            s.vloz(*z)
        assert s.suhrn() == svet.s.suhrn() and s.stvorice() == svet.s.stvorice()
        assert {r["stav"] for r in s.db.riadky("SELECT stav FROM siet_zapisy")} == {"platny"}
        assert not s.db.jeden("SELECT id FROM siet_odkazy WHERE druh='ciel'")
    assert riesenie[0]["uzol"] == kod(svet.mena[0])


def test_uzol_ktory_bol_pri_deleni_vypnuty_sa_zaradi_do_svojho_useku(styri):
    svet = styri
    s = svet.dom(MENA[3], svet.pred)
    for x in ("centrala", *MENA):
        for z in svet.s.dennik(kod(x)):
            s.vloz(*z)
    for t in svet.uzavierky[svet.pred:]:            # po návrate dobehne uzávierky naraz, súhrny úsekov nemá
        s.pridaj_uzavierku(t, svet.uzavierky[-1]["den"])
    assert s.drzane() == svet.dom(MENA[3]).drzane() == ((us.usek(s.miesto(kod(MENA[3])), 2), 2),)
    assert s.stvorice(s.drzane()[0]) == svet.s.stvorice(s.drzane()[0])
    assert not s.db.jeden("SELECT id FROM siet_suhrny")


def test_koniec_dennika_sa_overi_cez_suhrn_useku(styri):
    svet, ja = styri, MENA[5]
    t = svet.uzavierky[-2]                          # posledný súhrn je ešte predbežný
    s, vyzva = svet.dom(ja), sol("vyzva po obnove")
    d = svet.s.dokaz_konca(t["cislo"], kod(ja))

    def odpovede(kto):
        koniec = json.loads(svet.s._koniec(kod(ja))["hlavicka"])
        u = svet.s.posledna()
        return [(zapis.potvrdenka(par(f"{k}-sietovy"), uzol=kod(k), predmet=kod(ja), vyzva=vyzva, cislo=koniec["cislo"],
                                  id=zapis.id_zapisu(koniec), uzavierka=(u["cislo"], u["id"])), koniec) for k in kto]
    kto = [m for m in MENA if m != ja and s.drzim(kod(m))][:3]
    for zly, veta in ((None, "Chýba dôkaz"), (svet.s.dokaz_konca(svet.uzavierky[-1]["cislo"], kod(ja)), "nepatrí"),
                      ({**d, "list": [*d["list"][:2], 1, d["list"][3]]}, "nepatrí"), (d, "po číslo 2, tu chýba")):
        with pytest.raises(ChybaSiete, match=veta):
            s.obnov_koniec(kod(ja), vyzva, odpovede(kto), zly)
    for z in svet.s.dennik(kod(ja)):
        s.vloz(*z)
    assert s.obnov_koniec(kod(ja), vyzva, odpovede(kto), d) == 2
    assert s.priprav(kod(ja), "sprava", telo("sprava"), CAS)["cislo"] == 3


def test_navrh_suhrnu_prijme_len_podpis_vyboru_a_dvojity_nezaplni_miesto(styri):
    """Návrhy idú ďalej susedom, preto ich smie dať len výbor a jeden zlý člen ich nesmie narobiť celú kopu."""
    svet = styri
    s = svet.dom(MENA[1])
    svet.zaznamenaj(s)
    (u, b), = s.drzane()
    for t in svet.uzavierky[-3:]:
        n = t["cislo"]
        r = svet.s.zaradeny_suhrn(n, u)
        s.pridaj_suhrn(json.loads(r["suhrn"]), [], json.loads(r["cesta"]))
        s.pridaj_zoznam(r["id"], "vybor", svet.s.zoznam(r["id"], "vybor"))
    vybor, z = s.vybor(u), svet.zoznamy((u, b))
    assert vybor == svet.s.vybor(u) and 4 <= len(vybor) <= 7 and {kod("centrala")}.isdisjoint(vybor)
    podla_kodu = {kod(m): m for m in MENA}
    kluce = [par(f"{podla_kodu[x]}-podpisovy") for x in vybor]
    dobry = us.suhrn(u, b, uzavierka=len(svet.uzavierky) + 1, predosla=s.posledna()["id"], **z)

    def daj(x, *kto):
        return s.pridaj_suhrn(x, [us.podpis_suhrnu(x, k) for k in kto])
    assert daj(dobry, par("cudzi-podpisovy")).dovod == daj({**dobry, "uzavierka": 3}, kluce[0]).dovod == "suhrn"
    assert daj(dobry, kluce[0]).stav == daj(dobry, kluce[1]).stav == "prijaty" and daj(dobry, kluce[1]).stav == "znamy"
    assert daj(dobry, kluce[2]).stav == "prijaty"
    assert [len(json.loads(r["podpisy"])) for r in s.navrhy(dobry["uzavierka"], u)] == [3]
    ine = [us.suhrn(u, b, uzavierka=dobry["uzavierka"], predosla=dobry["predosla"], **{**z, "tabulka": {"v": i}})
           for i in range(5)]
    assert [daj(x, kluce[3]).stav for x in ine] == ["prijaty", "prijaty", "odmietnuty", "odmietnuty", "odmietnuty"]
    dvojity = us.dvojite(*[(x, [us.podpis_suhrnu(x, kluce[3])]) for x in ine[:2]], s.kluce_vyboru(u))
    assert dvojity == {kluce[3].jwk["x"]}
    # Zoznam sa prijme, len keď z neho súhrn naozaj vyšiel.
    i = us.id_suhrnu(dobry)
    assert s.pridaj_zoznam(i, "zapisy", z["zapisy"]).stav == "prijaty"
    assert s.pridaj_zoznam(i, "zapisy", z["zapisy"][1:]).dovod == "zoznam" and s.zoznam(i, "zapisy") == z["zapisy"]
    assert s.pridaj_zoznam(hexa("neznámy"), "zapisy", []).stav == "odlozeny"


def test_po_odchode_uzla_v_delenej_sieti_ostane_len_odtlacok_listu(male):
    svet = Delena(vyvazene("o", 12, 1))
    for m in svet.mena:
        svet.zapis(m)
    svet.zapis(svet.mena[0], "riesenie", odtlacok=hexa("balik o"))
    for m in svet.mena[1:]:
        svet.zapis(m, "hodnotenie", odtlacok=hexa("balik o"))
    po_useky(svet, 1)
    kde = us.usek(svet.s.miesto(kod(svet.mena[0])), 1), 1
    cudzi = next(m for m in svet.mena if not svet.s.v_useku(kod(m), (kde,)))
    s = svet.dom(svet.mena[0])
    for z in (z for m in ("centrala", *svet.mena) for z in svet.s.dennik(kod(m))):
        s.vloz_cudzi(*z)
    svet.zaznamenaj(s)
    n = len(svet.uzavierky) - 1
    udaj, dokaz = svet.s._dokaz_uzla(n, kod(cudzi), "hodnotenia")
    assert s.pridaj_vahu(udaj, dokaz).stav == "prijaty" and s.pridaj_vahu(udaj, dokaz).stav == "znamy"
    assert s.vaha(kod(cudzi)) == (udaj, dokaz) and s.pridaj_vahu([*udaj[:2], 999, *udaj[3:]], dokaz).dovod == "dokaz"
    preukazy = {m: json.loads(svet.s._preukazy(kod(m))[0]["preukaz"]) for m in svet.mena}
    assert {kod(cudzi), kod(svet.mena[0])} <= {u for u in map(kod, svet.mena) if u in str(tabulky(s))}
    moj = next(m for m in svet.mena[1:] if svet.s.v_useku(kod(m), (kde,)))
    for m in (cudzi, moj):
        assert s.prijmi_odchod(odchod(m)).stav == "prijaty"
        bez_kandidatov = [r for riadky in tabulky(s).values() for r in riadky if "'strom': 'vybor'" not in r]
        assert kod(m) not in str(bez_kandidatov) and preukazy[m]["sol"] not in str(tabulky(s))
    r = s.zaradeny_suhrn(len(svet.uzavierky), kde[0])
    for strom in ("zapisy", "hodnotenia"):
        assert us.sedi_zoznam(json.loads(r["suhrn"]), strom, s.zoznam(r["id"], strom))      # koreň sa dá spočítať ďalej
    svet.s.prijmi_odchod(odchod(moj))
    for i in range(sk.DRZI_SUHRNY + 1):
        assert i < 4 or kod(moj) not in str(tabulky(s))                         # po štyroch dňoch ani medzi kandidátmi
        svet.dalsia()
        s.pridaj_uzavierku(svet.uzavierky[-1], svet.uzavierky[-1]["den"])
        svet.zaznamenaj(s)
    assert len(s.db.riadky("SELECT id FROM siet_suhrny")) == sk.DRZI_SUHRNY
