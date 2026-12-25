"""Testy pre jadro/siet/ciele.py: čo domy trápi, ciele, rozdelenie práce a dôkaz, že riešenie pomohlo.

Domy sú vymyslené a sú len v pamäti. Čas určujú čísla uzávierok, dnešný dátum na nič nemá vplyv.
"""

import random
from datetime import datetime, timedelta, timezone

import pytest

import test_siet_useky as tu
from test_siet_hodnotenie import Siet
from test_siet_sklad import Svet, id
from test_siet_suhrny import Pravda
from test_siet_useky import po_useky, vyvazene
from test_siet_zapis import CAS, hexa, kod, sol, telo

from siet import centrala as ce
from siet import ciele as ci
from siet import hodnotenie as ho
from siet import lievik as li
from siet import rada as ra
from siet import useky as us
from siet import vydanie as vy
from siet import zapis
from siet.zapis import ChybaSiete, proto

male = tu.male
DEN, N, VEK = "2030-01-01", 1000, 60
PO_MESIACI = ho.BODY_UCINKU * ho.STARNUTIE[1] // 1000
SVETLA, HLAS, TV = ("opakovany_povel", "svetla"), ("nerozumie", "hlas"), ("neozyva_sa", "tv")


def polozky(**veci):
    """`svetla=2` je opakovaný povel pri svetlách v pásme 2."""
    podla = {"svetla": SVETLA, "hlas": HLAS, "tv": TV}
    return [{"druh": d, "modul": m, "pasmo": p} for (d, m), p in sorted((podla[k], p) for k, p in veci.items())]


def dom(mesiacov=24, d=500, hlas=True, bez=False):
    """Riadok tabuľky hodnotenia domu, ktorý je v sieti `mesiacov`."""
    return {"vaha": 100 if hlas else 0, "od": ho.pr.posun_mesiace(DEN, -mesiacov), "zlozky": [0] * 4 if bez else [d, 500, 0, 0]}


def hlasenie(uzol, veci, n=N, cislo=1, verzia="2027.1.3"):
    return {"uzol": uzol, "cislo": cislo, "druh": "trapenie", "uzavierka": [n, hexa("u")]}, {"verzia": verzia, "polozky": veci}


def tisic(podiel=3, veci=None):
    """Tisíc bežných domov, každý tretí trpí rovnakou chybou. K tomu šum, ktorý má každý desiaty."""
    uzly, zapisy = {}, []
    for i, u in enumerate(tu.uzly(1000)):
        uzly[u] = dom(3 + i % 40)
        zapisy.append(hlasenie(u, polozky(**({"svetla": 2} if i % podiel == 0 else {}), **({"hlas": 1} if i % 10 == 1 else {}))
                               if veci is None else veci))
    return uzly, zapisy


def stav(uzly, zapisy, n=N):
    return ci.zloz([ci.riadky(zapisy, uzly, DEN, n, VEK)])


def najdi(s, vec):
    return next((v for v in s.veci if (v.druh, v.modul) == vec), None)


# --- poradie --------------------------------------------------------------------------------------------------------


def test_tretina_z_tisica_domov_urci_prvy_ciel():
    uzly, zapisy = tisic()
    s = stav(uzly, zapisy)
    assert s.domov == 1000 and najdi(s, SVETLA).domov == 334 and 3200 < najdi(s, SVETLA).podiel < 3450
    c = ci.navrh(s)
    zapis.skontroluj_telo("ciele", zapis.nove_telo(c))
    prvy, druhy = c["ciele"]
    assert (prvy["druh"], prvy["modul"], prvy["pasmo"], prvy["dolezity"]) == (*SVETLA, 2, True)
    assert prvy["splnene"] == prvy["podiel"] // 2 and (druhy["druh"], druhy["modul"]) == HLAS and c["meralo"] == 1000


def test_useky_spolu_daju_to_iste_co_jeden_a_na_poradi_nezalezi():
    uzly, zapisy = tisic()
    cely = stav(uzly, zapisy)
    podla = [[z for z in zapisy if us.usek(us.miesto(z[0]["uzol"], hexa("maják")), 2) == x] for x in range(4)]
    random.Random(4).shuffle(zapisy)
    assert ci.riadky(zapisy, uzly, DEN, N, VEK) == ci.riadky(zapisy[::-1], uzly, DEN, N, VEK)
    assert ci.zloz(ci.riadky(z, uzly, DEN, N, VEK) for z in podla) == cely
    jeden = ci.zloz([ci.riadky(podla[0], uzly, DEN, N, VEK)])           # sám úsek je vzorka, člen rady ňou návrh overí
    assert ci.sedi(ci.navrh(cely), jeden)


def test_polovica_domov_zhasne_a_podiely_ostanu():
    uzly, zapisy = tisic()
    n = N + ci.PLATI                        # hlásenia vypnutých už uplynuli
    polovica = [hlasenie(h["uzol"], t["polozky"], n, 2) for h, t in random.Random(1).sample(zapisy, 500)]
    s = stav(uzly, zapisy + polovica, n)
    assert s.domov == 500 and abs(najdi(s, SVETLA).podiel - 3340) < 500
    assert ci.navrh(s)["ciele"][0]["modul"] == "svetla" and not ci.splnene(ci.navrh(stav(uzly, zapisy)), s)


@pytest.mark.parametrize("mesiacov, d, volby, vyjde", (
    (0, 500, {}, (50, True)), (2, 500, {}, (83, True)), (3, 500, {}, (125, False)), (12, 500, {}, (500, False)),
    (60, 1000, {}, (1000, False)), (60, 0, {}, (0, False)), (60, 500, {"hlas": False}, (0, False)),
    (60, 500, {"bez": True}, (50, True))))
def test_vaha_je_doveryhodnost_krat_cas(mesiacov, d, volby, vyjde):
    assert ci.vaha(dom(mesiacov, d, **volby), DEN, VEK) == vyjde


def test_v_novej_sieti_nie_je_mlady_nikto():
    assert ci.vaha(dom(1), DEN, 1) == (50, False)


# --- falošné uzly ---------------------------------------------------------------------------------------------------


def test_tristo_falosnych_uzlov_ciel_nepodstrci():
    uzly, zapisy = tisic()
    falosne = [hlasenie(u, polozky(tv=4)) for u in tu.uzly(1300) if u not in uzly][:300]
    uzly |= {h["uzol"]: dom(0) for h, _ in falosne}
    s = stav(uzly, zapisy + falosne)
    assert najdi(s, TV).podiel < 700 and ci.navrh(s)["ciele"][0]["modul"] == "svetla"
    assert najdi(s, SVETLA).podiel > 3000           # a pravdivé trápenie nezriedia


def test_sto_novych_domov_neprevazi_styridsat_rocnych():
    """Bez spoločného stropu mladých by sto domov po desatine prevážilo, čo trápi pätinu starých."""
    stare = {u: dom(12) for u in tu.uzly(40)}
    nove = {u: dom(1) for u in tu.uzly(140) if u not in stare}
    zapisy = [hlasenie(u, polozky(hlas=2) if i < 8 else []) for i, u in enumerate(stare)]
    s = stav({**stare, **nove}, zapisy + [hlasenie(u, polozky(tv=4)) for u in nove])
    assert najdi(s, TV).podiel == 200 == li.CELOK * 500 // 25000 and s.domov == 140
    assert s.veci[0].modul == "hlas"        # čo nehlási nikto starší, váži spolu ako jeden dom
    assert ci._s_mladymi([0, 8000, 0, 0], [6000, 0, 0, 2000]) == [1500, 8000, 0, 500]


def test_nafuknuty_pocet_neposunie_ako_casto():
    uzly, zapisy = tisic()
    klamari = set(list(uzly)[:300:3])               # sto z tých, čo naozaj trpia, hlási najvyššie pásmo
    nafuknute = [hlasenie(h["uzol"], polozky(svetla=4)) if h["uzol"] in klamari else (h, t) for h, t in zapisy]
    assert najdi(stav(uzly, nafuknute), SVETLA) == najdi(stav(uzly, zapisy), SVETLA)


def test_rata_sa_len_posledne_platne_hlasenie():
    u = list(tu.uzly(4))
    z = [hlasenie(u[0], polozky(svetla=1), N - 5, 1), hlasenie(u[0], [], N - 2, 2),                 # platí novšie, aj prázdne
         hlasenie(u[1], polozky(svetla=1), N - ci.PLATI),                                           # uplynulo
         hlasenie(u[2], polozky(svetla=1), cislo=3), hlasenie(u[2], polozky(tv=1), cislo=3),        # rozdvojený denník
         hlasenie(u[3], polozky(tv=1), N + 1)]                                                      # z budúcnosti
    assert ci.posledne(z, N) == ci.posledne(z[::-1], N) == {u[0]: {"verzia": "2027.1.3", "polozky": []}}


def test_co_hlasi_malo_domov_sa_nezverejni():
    uzly = {u: dom() for u in tu.uzly(100)}
    z = [hlasenie(u, polozky(tv=4) if i < 4 else polozky(hlas=1) if i < 9 else []) for i, u in enumerate(uzly)]
    r = ci.riadky(z, uzly, DEN, N, VEK)
    assert [x[:3] for x in r] == [[*HLAS, 5], ["spolu", "dom", 100]] and all(us.ZOZNAMY["trapenia"](x) for x in r)
    assert ci.riadky(z[:4], uzly, DEN, N, VEK) == [] and ci.navrh(ci.zloz([])) is None
    assert ci.navrh(stav(*tisic(veci=[]))) is None                          # nikoho nič netrápi, cieľ nie je


# --- splnenie a návrh -------------------------------------------------------------------------------------------------


def test_ticho_nie_je_splneny_ciel():
    c = ci.navrh(stav(*tisic()))
    lepsie = stav(*tisic(podiel=8))
    assert ci.splnene(c, lepsie) == {SVETLA} and ci.splnene(c, stav(*tisic())) == set()
    uzly, zapisy = tisic(podiel=8)
    assert ci.splnene(c, stav(uzly, zapisy[:499])) == set()                 # väčšina stíchla, nevie sa


def test_clen_rady_odmietne_vymysleny_navrh():
    s = stav(*tisic())
    c = ci.navrh(s)
    prvy, druhy = c["ciele"]
    assert ci.sedi(c, s) and not ci.sedi(c, ci.zloz([]))
    for zle in ([druhy], [{**prvy, "podiel": 9000}], [{**prvy, "modul": "tv"}, prvy], [{**prvy, "splnene": prvy["podiel"] - 1}]):
        assert not ci.sedi({**c, "ciele": zle}, s)


def test_nafuknuty_navrh_neodsunie_skutocne_trapenie():
    s = stav(*tisic())
    c = ci.navrh(s)
    prvy, druhy = c["ciele"]
    m = prvy["podiel"]

    def sedi(*ciele):
        return ci.sedi({**c, "ciele": list(ciele)}, s)
    falosny = {**prvy, "podiel": 2 * m, "splnene": m}                       # hotové už v deň, keď vznikol
    assert ci.splnene({**c, "ciele": [falosny]}, s) == {SVETLA} and not sedi(falosny)
    assert sedi({**falosny, "splnene": m // 2}) and not sedi({**falosny, "splnene": m // 2 + 1})
    # Dôležitosť ide podľa podielu v návrhu, oboma smermi.
    assert not sedi({**prvy, "dolezity": False}, druhy) and not sedi(prvy, {**druhy, "dolezity": True})
    assert druhy["podiel"] < ci.DOLEZITY_OD and sedi(prvy, {**druhy, "podiel": ci.DOLEZITY_OD, "dolezity": True})


# --- rozdelenie práce --------------------------------------------------------------------------------------------------


CIELE = [{"druh": d, "modul": m, "dolezity": x} for (d, m), x in ((SVETLA, True), (HLAS, False))]


def praca(meno, vec, u, stav_="beriem", cislo=None):
    return {"uzol": kod(meno), "cislo": cislo or u, "uzavierka": [u, hexa("u")]}, {
        "druh": vec[0], "modul": vec[1], "stav": stav_, "odtlacok": None}


def test_na_dolezitom_traja_inak_jeden_a_kto_neskor_ide_inam():
    z = [praca(m, SVETLA, u) for m, u in (("a", 1), ("b", 2), ("c", 3), ("d", 4))] + [praca("e", HLAS, 2), praca("f", HLAS, 1)]
    d = ci.drzia(CIELE, z, 5, hexa("m"))
    assert d == {SVETLA: (kod("a"), kod("b"), kod("c")), HLAS: (kod("f"),)}
    assert ci.vyber(kod("x"), CIELE, d) is None and ci.vyber(kod("a"), CIELE, {**d, HLAS: ()}) is None
    assert ci.vyber(kod("x"), CIELE, {**d, HLAS: ()}) is CIELE[1]
    volne = {SVETLA: (kod("a"),), HLAS: ()}
    assert ci.vyber(kod("x"), CIELE, volne) is CIELE[0] and ci.vyber(kod("x"), CIELE, volne, {SVETLA}) is CIELE[1]
    naraz = [praca(m, HLAS, 4) for m in "abc"]
    (vitaz,) = ci.drzia(CIELE, naraz, 5, hexa("m"))[HLAS]
    assert ci.drzia(CIELE, naraz[::-1], 5, hexa("m"))[HLAS] == (vitaz,)


@pytest.mark.parametrize("zapisy, n, drzi", (
    ([(1, "beriem")], 14, True), ([(1, "beriem")], 15, False),              # uvoľní sa samo
    ([(1, "beriem"), (10, "beriem")], 20, False),                           # predĺžiť sa nedá
    ([(1, "beriem"), (28, "beriem")], 28, False), ([(1, "beriem"), (29, "beriem")], 29, True),      # znova až po prestávke
    ([(1, "beriem"), (5, "pustam")], 6, False), ([(1, "beriem"), (5, "hotovo")], 6, False)))
def test_ciel_sa_uvolni_sam(zapisy, n, drzi):
    z = [praca("a", HLAS, u, s, i) for i, (u, s) in enumerate(zapisy, start=1)]
    assert ci.drzia(CIELE, z, n, hexa("m"))[HLAS] == ((kod("a"),) if drzi else ())


def test_uzol_pracuje_len_na_jednom_a_mlady_nikoho_nevytlaci():
    z = [praca("a", HLAS, 1, cislo=1), praca("a", SVETLA, 2, cislo=2)]
    assert ci.drzia(CIELE, z, 3, hexa("m")) == {SVETLA: (kod("a"),), HLAS: ()}
    z = [praca("mlady", HLAS, 1), praca("stary", HLAS, 5)]
    assert ci.drzia(CIELE, z, 6, hexa("m"), mladi={kod("mlady")})[HLAS] == (kod("stary"),)
    assert ci.drzia(CIELE, z[:1], 6, hexa("m"), mladi={kod("mlady")})[HLAS] == (kod("mlady"),)


# --- pomohlo, alebo uškodilo ----------------------------------------------------------------------------------------------


def skuska(kleslo=0.8, samo=0.2, stuplo=0.02, bezne=0.02, skusalo=200, ostatni=800, vaha=500, semienko=7):
    """Tisíc domov, všetky trpia pri svetlách. `kleslo` a `stuplo` je podiel u skúšajúcich, `samo` a `bezne` u ostatných."""
    n, domy = random.Random(semienko), list(tu.uzly(skusalo + ostatni))
    skusali, pred, po = set(domy[:skusalo]), {}, {}
    for u in domy:
        lepsie, horsie = (kleslo, stuplo) if u in skusali else (samo, bezne)
        pred[u] = {SVETLA: 3}
        po[u] = {SVETLA: 1 if n.random() < lepsie else 3, **({TV: 1} if n.random() < horsie else {})}
    return ci.porovnaj(pred, po, skusali, dict.fromkeys(domy, (vaha, False)), SVETLA)


@pytest.mark.parametrize("volby, vyjde", (
    ({}, "pomohlo"),
    ({"kleslo": 0.2}, "nepomohlo"),                                 # kleslo, ale rovnako aj tým, čo nič neskúšali
    ({"stuplo": 0.4}, "uskodilo"),                                  # pomohlo a zároveň uškodilo: má prednosť škoda
    ({"stuplo": 0.4, "bezne": 0.4}, "pomohlo"),                     # to isté sa zhoršilo všade, riešenie za to nemôže
    ({"kleslo": 1.0, "skusalo": 19}, "caka"), ({"kleslo": 1.0, "ostatni": 19}, "caka"), ({"vaha": 0}, "caka")))
def test_ucinok_sa_porovnava_s_domami_ktore_neskusali(volby, vyjde):
    assert skuska(**volby).vysledok == vyjde


def test_ohlasy_pre_rebricek_a_ciel_ktory_malokto_ma():
    u = skuska()
    r = li.Riesenie(li.Ponuka(hexa("r"), kod("autor"), hexa("z"), None, 1), (kod("autor"),), ())
    assert u.skusalo == 200 and 6500 < li.skore(r, u.ohlasy, {hexa("r"): hexa("m")}) < 8500
    domy = list(tu.uzly(100))
    pred = {x: {SVETLA: 2} if i % 5 == 0 else {} for i, x in enumerate(domy)}
    assert ci.porovnaj(pred, dict.fromkeys(domy, {}), set(domy[:50]), dict.fromkeys(domy, (500, False)), SVETLA).vysledok == "caka"


NOVY, BEZNY = (50, True), (500, False)


@pytest.mark.parametrize("novych, novi_skusali", ((20, True), (250, True), (20, False), (250, False)))
@pytest.mark.parametrize("po_novych, po_starych", (({}, {SVETLA: 3}), ({SVETLA: 3, TV: 1}, {SVETLA: 3}), ({SVETLA: 3}, {})))
def test_nove_domy_samy_nic_nedokazu(novych, novi_skusali, po_novych, po_starych):
    """Ani 250 nových, ktoré by bez spoločného stropu vážili ako 25 bežných."""
    domy = list(tu.uzly(novych + 400))
    novi = set(domy[:novych])
    u = ci.porovnaj(dict.fromkeys(domy, {SVETLA: 3}), {x: po_novych if x in novi else po_starych for x in domy},
                    novi if novi_skusali else set(domy) - novi, {x: NOVY if x in novi else BEZNY for x in domy}, SVETLA)
    assert u.vysledok == "caka"


def test_vaha_sa_rata_aj_medzi_tymi_ktore_vec_trapila():
    """Bežné domy riešenie skúšali tiež, ale vec ich netrápila. O tom, či pomohlo, by rozhodli len nové."""
    domy = list(tu.uzly(800))
    novi, bezni = set(domy[:250]), set(domy[250:400])
    pred = {x: {} if x in bezni else {SVETLA: 3} for x in domy}
    po = {x: {} if x in novi | bezni else {SVETLA: 3} for x in domy}
    vahy = {x: NOVY if x in novi else (200, False) if x in bezni else BEZNY for x in domy}
    assert ci.porovnaj(pred, po, novi | bezni, vahy, SVETLA) == ci.Ucinok("caka", 250)
    # Keď trápila aj bežné, rozhodne sa. Nové majú spolu najviac štvrtinu váhy bežných: 7 500 z pôvodných 12 500.
    u = ci.porovnaj(dict.fromkeys(domy, {SVETLA: 3}), po, novi | bezni, vahy, SVETLA)
    assert u.vysledok == "pomohlo" and sum(o.vaha for o in u.ohlasy if o.uzol in novi) == 7500


@pytest.mark.parametrize("vaha, vyjde", ((500, "pomohlo"), (499, "caka")))
def test_dvadsat_beznych_domov_staci(vaha, vyjde):
    assert skuska(kleslo=1.0, samo=0.0, stuplo=0, bezne=0, skusalo=20, ostatni=20, vaha=vaha).vysledok == vyjde


# --- zo skladu -----------------------------------------------------------------------------------------------------------


def trapi(svet, meno, n=None, verzia="2027.1.3", **veci):
    return svet.zapis(meno, "trapenie", n=n, verzia=verzia, polozky=polozky(**veci))


def pracuje(svet, meno, vec, stav_="beriem", odtlacok=None):
    svet.napisanych += 1
    return svet.zapis(meno, "praca", {"sol": sol(f"praca {svet.napisanych}"), "druh": vec[0], "modul": vec[1], "stav": stav_,
                                      "odtlacok": odtlacok})


def dni(svet, do, **zmeny):
    """Uzávierky až po číslo `do`."""
    while (n := len(svet.uzavierky)) < do:
        svet.uzavierka((datetime(2027, 1, 1) + timedelta(days=n)).date().isoformat(), **(zmeny if n + 1 == do else {}))


def jeden_ciel(vec=SVETLA):
    return {"meralo": 8, "ciele": [{"druh": vec[0], "modul": vec[1], "podiel": 5000, "pasmo": 1, "splnene": 2500, "dolezity": True}]}


def test_ciele_urci_centrala_v_tichu_rada_a_nikto_iny():
    svet = Svet("abcdefgh", dni=1)
    svet.zapis("a", "ciele", **jeden_ciel(TV))
    assert ci.platne(svet.s) is None and ci.praca(svet.s) == {} and ci.moj_ciel(svet.s, kod("b")) is None      # len návrh
    svet.zapis("centrala", "ciele", **jeden_ciel())
    assert ci.platne(svet.s)[0] == 1 and ci.platne(svet.s)[1]["ciele"][0]["modul"] == "svetla"
    # Centrála stíchne, uzol navrhne nové a rada ich prijme.
    dni(svet, 3)
    navrh = svet.zapis("a", "ciele", **jeden_ciel(HLAS))
    hlasuje = svet.zapis("b", "navrh", vec="ciele", odtlacok=id(navrh))
    vysledok = {"hlasovanie": id(hlasuje), "navrh": id(hlasuje), "za": 5, "proti": 0, "vaha_za": 9, "vaha_proti": 0}
    dni(svet, 4, vydal="rada", epocha=1, hlasovania=[{**vysledok, "vysledok": "odporucane"}])
    assert ci.platne(svet.s)[0] == 1
    dni(svet, 5, vydal="rada", epocha=1, hlasovania=[{**vysledok, "vysledok": "prijate"}])
    assert ci.platne(svet.s)[0] == 5 and ci.platne(svet.s)[1]["ciele"][0]["modul"] == "hlas"
    pracuje(svet, "c", HLAS)
    assert ci.praca(svet.s) == {HLAS: (kod("c"),)} and ci.moj_ciel(svet.s, kod("c")) is None
    assert ci.moj_ciel(svet.s, kod("d"))["modul"] == "hlas"
    dni(svet, 6, hlasovania=[{**vysledok, "vysledok": "zrusene"}])           # centrála sa vrátila a rozhodla inak
    assert ci.platne(svet.s)[0] == 1
    dni(svet, 1 + 2 * ci.OBDOBIE + 1)
    assert ci.platne(svet.s) is None


def test_rada_smie_ciele_hned_a_ucinok_po_mesiaci():
    assert [ra.smie("ciele", d) for d in (0, 1)] == [ra.smie("ucinok", d) for d in (29, 30)] == [False, True]


def test_stav_zo_skladu_aj_bez_tabulky_hodnotenia():
    svet = Svet("abcdefgh", dni=1)
    assert ci.stav(novy := svet.sklad(uzavierok=0)) == ci.Stav(0, ()) and novy
    for m in "abcdef":
        trapi(svet, m, svetla=2)
    trapi(svet, "g")
    s = ci.stav(svet.s)
    assert s.domov == 7 and najdi(s, SVETLA) == ci.Vec(*SVETLA, 6, li.CELOK * 300 // 350, 2)


def test_velka_siet_scita_podpisane_zoznamy_usekov(male, monkeypatch):
    monkeypatch.setattr(ci, "DOMOV_NAJMENEJ", 2)
    svet = Pravda(vyvazene("c", 12, 1))
    for m in svet.mena:
        trapi(svet, m, **({"svetla": 3} if m in svet.mena[:8] else {}))
    po_useky(svet, 1)
    for m in svet.mena:                     # medzitým prešli dni, domy hlásia znova
        trapi(svet, m, **({"svetla": 3} if m in svet.mena[:8] else {}))
    svet.dalsia()
    svet.dalsia()
    zoznamy = [x["trapenia"] for _, x in svet.suhrny.values()]
    assert [sum(r[2] for z in zoznamy for r in z if r[0] == d) for d in ("spolu", SVETLA[0])] == [12, 8]
    s = ci.stav(svet.s)
    assert s.domov == 12 and najdi(s, SVETLA).domov == 8 and najdi(s, SVETLA).pasmo == 3
    # Každé miesto na cieli patrí práve jednému úseku, takže spolu ich nie je viac než pri jedinom.
    od, ciel = len(svet.uzavierky), {"druh": SVETLA[0], "modul": SVETLA[1], "dolezity": True}
    miest = []
    for m in (svet.mena[0], next(x for x in svet.mena if not svet.dom(svet.mena[0]).drzim(kod(x)))):
        f, koniec = ci._miesta(svet.dom(m), od)
        miest.append(f(ciel))
        assert koniec(od + 3) == od + ci.PRACA_TRVA
    assert sum(miest) == ci.MIEST_DOLEZITY and ci._miesta(svet.s, od)[0](ciel) == ci.MIEST_DOLEZITY


DOMY = [f"d{i}" for i in range(20)]
SKUSALI = DOMY[:10]


@pytest.fixture
def maly_dokaz(monkeypatch):
    """Stačí osem domov a každý váži ako po roku, hoci skúšobná sieť má len pár dní."""
    monkeypatch.setattr(ci, "SKUSALO_NAJMENEJ", 8)
    monkeypatch.setattr(ho, "NAJMENEJ_PROMILE", 1000)


OBE = {"svetla": 3, "tv": 3}


def skusobna_siet(po_skuske, ostatni, stichli=(), pred=None):
    """Riešenie autora `x` na opakované povely nasadilo desať domov z dvadsiatich."""
    svet = Svet([*DOMY, "x", "y"], dni=1)
    z = svet.zapis("x", "riesenie", odtlacok=hexa("oprava"))
    pracuje(svet, "x", SVETLA, "hotovo", hexa("oprava"))
    for m in DOMY:
        trapi(svet, m, **(pred or {"svetla": 3}))
    for m in SKUSALI:
        svet.zapis(m, "nasadenie", odtlacok=hexa("oprava"), podarilo=True, kod=None)
    dni(svet, 1 + li.PRAX_DNI)
    for m in DOMY:
        if m not in stichli:
            trapi(svet, m, **(po_skuske if m in SKUSALI else ostatni))
    return svet, id(z)


@pytest.mark.parametrize("po_skuske, ostatni, vyjde", (
    ({}, {"svetla": 3}, "pomohlo"), ({"tv": 1}, {"svetla": 3}, "uskodilo"), ({}, {}, "nepomohlo"),
    ({"svetla": 3}, {"svetla": 3}, "nepomohlo")))
def test_uznanie_len_ked_to_potvrdi_meranie(maly_dokaz, po_skuske, ostatni, vyjde):
    svet, riesenie = skusobna_siet(po_skuske, ostatni)
    u = ci.ucinok(svet.s, riesenie)
    assert (u.vysledok, len(u.ohlasy)) == (vyjde, 0 if vyjde == "uskodilo" else 10)
    c, pisal = object.__new__(ce.Centrala), []
    c.sklad, c._napis = svet.s, lambda druh, polia: pisal.append((druh, polia["vysledok"], polia["dovod"]))

    def prijme(dovod):
        pisal.clear()
        try:
            c.rozhodni(riesenie, "prijat", dovod)
        except ChybaSiete as e:
            return e.dovod
        return pisal == [("rozhodnutie", "prijate", dovod)]
    assert [prijme(d) for d in (None, "pomohlo", "bezpecnost")] == {
        "pomohlo": [True, True, True], "uskodilo": ["ucinok", "ucinok", True], "nepomohlo": [True, "ucinok", True]}[vyjde]


def test_kto_po_skuske_stichol_neplati_ako_uspech(maly_dokaz):
    svet, riesenie = skusobna_siet({}, {"svetla": 3}, stichli=SKUSALI[:5])
    assert ci.ucinok(svet.s, riesenie).vysledok == "caka"                    # ešte môžu odpovedať
    dni(svet, 1 + li.PRAX_DNI + ci.PLATI)
    u = ci.ucinok(svet.s, riesenie)
    assert (u.vysledok, sum(o.pomohlo for o in u.ohlasy), len(u.ohlasy)) == ("nepomohlo", 5, 10)


@pytest.mark.parametrize("zmaze", (False, True))
def test_autor_po_skuske_ciel_nevymeni(maly_dokaz, zmaze):
    """Riešenie svetlám nepomohlo, no v skúšajúcich domoch medzitým sama prestala hnevať televízia."""
    svet, riesenie = skusobna_siet({"svetla": 3}, OBE, pred=OBE)
    (prve, _), = ci._zapisy(svet.s, 0, "praca")
    if zmaze:
        svet.zapis("x", "vymaz", zapis=zapis.id_zapisu(prve))
    pracuje(svet, "x", TV, "hotovo", hexa("oprava"))
    if zmaze:                               # čo v zmazanom bolo, sa nevie, preto sa nemeria nič
        with pytest.raises(ChybaSiete) as e:
            ci.ucinok(svet.s, riesenie)
        assert e.value.dovod == "ciel"
    else:
        assert ci.ucinok(svet.s, riesenie).vysledok == "nepomohlo" and ci.rieseny_ciel(svet.s, riesenie)[2] == SVETLA


def test_odmietnuty_ciel_neoberie_ine_riesenie_o_domy(maly_dokaz):
    svet, _ = skusobna_siet(OBE, OBE, pred=OBE)
    ine = svet.zapis("y", "riesenie", odtlacok=hexa("ine"))
    pracuje(svet, "y", TV, "hotovo", hexa("ine"))
    for m in SKUSALI:
        svet.zapis(m, "nasadenie", odtlacok=hexa("ine"), podarilo=True, kod=None)
    dni(svet, 1 + 2 * li.PRAX_DNI)
    for m in DOMY:
        trapi(svet, m, **({"svetla": 3} if m in SKUSALI else OBE))
    u = ci.ucinok(svet.s, id(ine))
    assert (u.vysledok, u.skusalo) == ("pomohlo", 10)
    pracuje(svet, "x", TV, "hotovo", hexa("oprava"))
    assert ci.ucinok(svet.s, id(ine)) == u


def test_riesenie_bez_ciela_sa_nemeria(maly_dokaz):
    svet = Svet("ab", dni=1)
    r, p = svet.zapis("a", "riesenie"), svet.zapis("a", "poznatok")
    c, pisal = object.__new__(ce.Centrala), []
    c.sklad, c._napis = svet.s, lambda *x: pisal.append(x)
    c.rozhodni(id(r), "prijat", None)
    assert len(pisal) == 1
    for vec, dovod in ((r, "ciel"), (p, "dovod")):
        with pytest.raises(ChybaSiete) as e:
            c.rozhodni(id(vec), "prijat", "pomohlo")
        assert e.value.dovod == dovod
    with pytest.raises(ChybaSiete) as e:
        ci.ucinok(svet.s, id(p))
    assert e.value.dovod == "nenajdene"
    pracuje(svet, "a", TV, "hotovo", r[1]["odtlacok"])
    assert ci.ucinok(svet.s, id(r)) == ci.Ucinok("caka", 0)                  # nikto ho ešte neskúšal


def test_centrala_urci_ciele_raz_za_obdobie():
    svet = Svet("abcdef", dni=1)
    c, pisal = object.__new__(ce.Centrala), []
    c.sklad, c._napis = svet.s, lambda druh, polia: pisal.append((druh, svet.zapis("centrala", druh, **polia)))
    c.urci_ciele()
    assert not pisal                        # bez hlásení mlčí
    for m in "abcdef":
        trapi(svet, m, svetla=1)
    c.urci_ciele()
    c.urci_ciele()
    assert [d for d, _ in pisal] == ["ciele"] and "ciele" in ce.DRUHY and ci.platne(svet.s)[0] == 1
    dni(svet, 1 + ci.OBDOBIE)
    c.urci_ciele()
    assert len(pisal) == 1                  # hlásenia uplynuli, ostávajú staré ciele
    trapi(svet, "a", svetla=1)
    for m in "bcdef":
        trapi(svet, m, hlas=4)
    c.urci_ciele()
    assert len(pisal) == 2 and ci.platne(svet.s)[1]["ciele"][0]["modul"] == "hlas"


# --- postupné vydanie a prínos ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("nove, stare, ide", (({"tv": 2}, {}, False), ({}, {}, True), ({"tv": 2}, {"tv": 2}, True)))
def test_vydanie_ktore_domom_uskodilo_sa_zastavi(maly_dokaz, nove, stare, ide):
    svet, supis = Svet(DOMY, dni=1), hexa("vydanie")
    for m in DOMY:
        trapi(svet, m, svetla=1)
    svet.zapis("centrala", "vydanie", odtlacok=supis, verzia="2027.2.0")
    for m in SKUSALI:
        svet.zapis(m, "nasadenie", odtlacok=supis, podarilo=True, kod=None)

    def smie():
        return vy.smie(svet.s, kod("d0"), supis, False, datetime.fromisoformat(CAS).astimezone(timezone.utc) + timedelta(hours=200))
    assert smie()["otvorene"] == li.CELOK
    dni(svet, 5)
    for m in DOMY:
        trapi(svet, m, verzia="2027.2.0" if m in SKUSALI else "2027.1.3", svetla=1, **(nove if m in SKUSALI else stare))
    assert smie() == ({"smie": True, "otvorene": li.CELOK} if ide else {"smie": False, "otvorene": 0})
    svet.zapis("centrala", "rozhodnutie", vec=supis, uzol=None, vysledok="obnovene", dovod=None)
    assert smie()["otvorene"] == li.CELOK                                    # človek rozhodol, že sa pokračuje


def vydana_siet(pred):
    """Vydanie, ktoré má desať domov z dvadsiatich, a otázka, akému podielu domov je otvorené."""
    svet, supis = Svet(DOMY, dni=1), hexa("vydanie")
    for m in DOMY:
        trapi(svet, m, **pred)
    svet.zapis("centrala", "vydanie", odtlacok=supis, verzia="2027.2.0")
    for m in SKUSALI:
        svet.zapis(m, "nasadenie", odtlacok=supis, podarilo=True, kod=None)
    teraz = datetime.fromisoformat(CAS).astimezone(timezone.utc) + timedelta(hours=200)
    return svet, lambda: vy.smie(svet.s, kod("d0"), supis, False, teraz)["otvorene"]


def test_nove_domy_dobre_vydanie_nezastavia(monkeypatch):
    monkeypatch.setattr(ci, "SKUSALO_NAJMENEJ", 8)                          # počet stačí, váha nových domov nie
    svet, otvorene = vydana_siet({"svetla": 1})
    dni(svet, 5)
    for m in DOMY:
        trapi(svet, m, verzia="2027.2.0" if m in SKUSALI else "2027.1.3", svetla=1, **({"tv": 2} if m in SKUSALI else {}))
    assert otvorene() == li.CELOK


@pytest.mark.parametrize("pred, ide", (({"svetla": 1, "tv": 2}, True), ({"svetla": 1}, False)))
def test_hlasenie_po_dalsej_verzii_nie_je_stav_pred(maly_dokaz, pred, ide):
    """Prvý raz televízia hnevala už pred vydaním a prestala až po ďalšej verzii, vydanie ju nezhoršilo. Druhý raz áno."""
    svet, otvorene = vydana_siet(pred)
    dni(svet, 5)
    for m in DOMY:
        trapi(svet, m, verzia="2027.2.0" if m in SKUSALI else "2027.1.3", **({"svetla": 1, "tv": 2} if m in SKUSALI else pred))
    dni(svet, 12)
    for m in SKUSALI:
        trapi(svet, m, verzia="2027.2.1", svetla=1)
    assert otvorene() == (li.CELOK if ide else 0)


def test_uznanie_dostane_kto_trapenie_znizil():
    s = Siet()
    s.pridaj("a", "b")
    s.mesiac()
    prve, _, rozhodnute = s.riesenie("a", "Tiché svetlá")
    s.riesenie("b", "Iné svetlá")
    s.mesiac()
    assert s.u("a").hodnotenie == s.u("b").hodnotenie and s.u("a").prinos == 0
    uznane = s.rozhodni(prve, "prijate", "pomohlo")
    s.mesiac()
    a = s.u("a")
    bod = next(x for x in a.body if x.zlozka == "P" and x.hodnota)
    assert (a.prinos, bod.dovod, bod.zapis) == (PO_MESIACI, "znizilo", uznane) and "prestalo trápiť" in ho.veta(bod)
    assert a.hodnotenie > s.u("b").hodnotenie and s.u("b").prinos == 0
    assert sum(x.dovod == "prijaty" for x in a.body) == 1 and rozhodnute in {x.zapis for x in a.body}    # prijaté je raz
    druha, *_ = s.riesenie("a", "Tiché svetlá", verzia="1.1.0")
    s.rozhodni(druha, "prijate", "pomohlo")
    s.mesiac()
    assert s.u("a").prinos == PO_MESIACI                                 # ďalšia verzia uznanie nezdvojí
    s.mesiac(18)
    assert s.u("a").prinos == PO_MESIACI // 2
    s.rozhodni(prve, "zrusene", "chyba")
    s.rozhodni(druha, "zrusene", "chyba")
    s.mesiac()
    assert s.u("a").prinos == 0


def test_v_tichu_uzna_ucinok_rada():
    s = Siet()
    s.pridaj("a", "b")
    s.mesiac()
    prve, *_ = s.riesenie("a", "Tiché svetlá")
    n = s.zapis("b", "navrh", vec="ucinok", odtlacok=prve)
    polozka = {"hlasovanie": n, "navrh": n, "za": 5, "proti": 0, "vaha_za": 9, "vaha_proti": 0}
    s.mesiac(hlasovania=[{**polozka, "vysledok": "prijate"}])
    s.mesiac(hlasovania=[{**polozka, "vysledok": "zrusene"}])
    assert s.u("a").prinos == PO_MESIACI
    s.mesiac()
    assert s.u("a").prinos == 0 and s.u("a").spolahlivost == 600             # riešenie samo ostáva prijaté


# --- tvary ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("druh, zmeny, pole", (
    ("trapenie", {"polozky": polozky(svetla=1)[::-1] + polozky(hlas=1)}, "polozky"),         # iné poradie
    ("trapenie", {"polozky": polozky(tv=1) * 2}, "polozky"),
    ("trapenie", {"polozky": [{**polozky(tv=1)[0], "pasmo": 5}]}, "polozky"),
    ("trapenie", {"polozky": [{**polozky(tv=1)[0], "miestnost": "x"}]}, "polozky"),
    ("trapenie", {"polozky": [{**polozky(tv=1)[0], "druh": "vlastne slová"}]}, "polozky"),
    ("trapenie", {"polozky": [{"druh": "nerozumie", "modul": f"m{i}", "pasmo": 1} for i in range(9)]}, "polozky"),
    ("ciele", {"ciele": jeden_ciel()["ciele"] * 2}, "ciele"),
    ("ciele", {"ciele": [{**jeden_ciel()["ciele"][0], "splnene": 5000}]}, "ciele"),
    ("ciele", {"ciele": []}, "ciele"),
    ("praca", {"stav": "hotovo"}, "odtlacok"), ("praca", {"odtlacok": hexa("b")}, "odtlacok"),
    ("rozhodnutie", {"dovod": "pomohlo", "vysledok": "vratene"}, "dovod")))
def test_nespravny_tvar_sa_neprijme(druh, zmeny, pole):
    zapis.skontroluj_telo(druh, telo(druh))
    with pytest.raises(proto.ChybaPola) as e:
        zapis.skontroluj_telo(druh, telo(druh, **zmeny))
    assert pole in e.value.pole


def test_najvacsie_hlasenie_sa_zmesti_do_stropu():
    t = telo("trapenie", verzia="2099.12.9999", polozky=sorted((
        {"druh": max(zapis.TRAPENIA, key=len), "modul": f"{i}" * 40, "pasmo": 4} for i in range(8)), key=lambda x: x["modul"]))
    zapis.skontroluj_telo("trapenie", t)
    assert len(proto.canonical(t)) <= 1024 and zapis.MAX_HLAVICKA == 1024     # spolu 2 KiB na dom a deň
