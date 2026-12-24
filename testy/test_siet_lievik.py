"""Testy pre jadro/siet/lievik.py: overenie u iných, spojenie rovnakých, prax, oblasti a postupné vydanie."""

import json
import random
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from test_siet_useky import uzly
from test_siet_zapis import hexa, kod

from siet import lievik as li
from siet.zapis import ChybaSiete

M = hexa("maják")
STROM = Path(__file__).resolve().parents[1]
OBLASTI = json.loads((STROM / "jadro/siet/oblasti.json").read_text(encoding="utf-8"))["oblasti"]


def ponuka(id, autor="a", zmena="z", porucha=None, uzavierka=1):
    return li.Ponuka(hexa(id), kod(autor), hexa(zmena), porucha and hexa(porucha), uzavierka)


# --- overenie --------------------------------------------------------------------------------------------------


def test_overovatelov_neurcuje_autor():
    c = list(uzly(200))
    v = li.overovatelia(hexa("balík"), M, c, vynechaj=c[:2])
    assert len(set(v)) == 3 and not set(v) & set(c[:2]) and v == li.overovatelia(hexa("balík"), M, c[::-1], vynechaj=c[:2])
    assert v != li.overovatelia(hexa("balík"), hexa("iný deň"), c)
    spor = li.overovatelia(hexa("balík"), M, c, vynechaj=c[:2], spor=True)
    assert spor[:3] == v and len(set(spor)) == 7
    assert li.overovatelia(hexa("balík"), M, c, vynechaj=c[:2], mlcia=[v[1]])[:2] == [v[0], v[2]]


@pytest.mark.parametrize("vysledky, vyjde", (
    ("", "caka"), ("aa", "caka"), ("aaa", "presla"), ("nnn", "nepresla"), ("an", "spor"), ("ana", "spor"),
    ("aanaaa ", "presla"), ("aannn  ", "nepresla"), ("aannaa ", "caka"), ("aannaaa", "presla")))
def test_vysledok_overenia(vysledky, vyjde):
    kto = uzly(7 if len(vysledky) > 3 else 3)
    v = {u: x == "a" for u, x in zip(kto, vysledky) if x != " "}
    assert li.overenie(list(kto), v) == vyjde


def test_dvaja_z_troch_klamu():
    kto = list(uzly(7))
    klamu = {kto[0]: True, kto[2]: True, kto[1]: False}
    assert li.overenie(kto[:3], klamu) == "spor"
    vsetci = {**klamu, **{u: False for u in kto[3:]}}
    assert li.overenie(kto, vsetci) == "nepresla" and li.mylili_sa(kto, vsetci) == [kto[0], kto[2]]
    assert li.overenie(kto[:2], {u: True for u in kto[:2]}) == "caka"            # v malej sieti neprejde nič samo


# --- skupiny a prax ------------------------------------------------------------------------------------------------


def test_tisic_rovnakych_ponuk_je_jedna():
    p = [ponuka(f"p{i}", f"dom {i}", uzavierka=5 + i % 3) for i in range(1000)] + [ponuka("prvá", "prvy", uzavierka=4)]
    random.Random(3).shuffle(p)
    (r,), = li.skupiny(p).values()
    assert r.ponuka.id == hexa("prvá") and r.autori == (kod("prvy"),) and len(r.tiez) == 1000


def test_o_uznanie_v_ten_isty_den_sa_delia_a_cudzia_porucha_skupiny_nespoji():
    p = [ponuka("1", "a", "x", "porucha 1"), ponuka("2", "b", "x", "porucha 2"), ponuka("3", "c", "y", "porucha 2"),
         ponuka("4", "d", "x", "porucha 2", 2), ponuka("5", "a", "v")]
    s = li.skupiny(p)
    prva = min(p[:2], key=lambda x: x.id)
    assert set(s[prva.porucha][0].autori) == {kod("a"), kod("b")} and s[prva.porucha][0].tiez == (kod("d"),)
    assert sum(len(r) for r in s.values()) == 3 and s[hexa("v")][0].ponuka.porucha is None


def test_pat_ohlasov_nepredbehne_patsto():
    assert li._podiel([(1000, True)] * 5) < li._podiel([(1000, True)] * 450 + [(1000, False)] * 50)
    assert li._podiel([]) == 0 and 9000 < li._podiel([(1000, True)] * 100) < 10000
    assert li._podiel([(5000, True)] + [(100, True)] * 20) < li._podiel([(1000, True)] * 21)      # jeden silný nestačí
    assert abs(li.dolna_hranica(80, 100, 100) - 7112) <= 2                                          # tabuľková hodnota


def test_dohodnuti_hodnotitelia_si_kamarata_nevyberu():
    domy, r = list(uzly(3000)), {hexa(x): hexa("m" + x) for x in ("dobré", "kamarátske", "tretie")}
    pocty = Counter(li.pridel(u, r) for u in domy)
    assert max(pocty.values()) < 1.15 * min(pocty.values())
    stvrte = {**r, hexa("štvrté"): hexa("m4")}
    presli = [u for u in domy if li.pridel(u, stvrte) != li.pridel(u, r)]
    assert all(li.pridel(u, stvrte) == hexa("štvrté") for u in presli) and 600 < len(presli) < 900

    def riesenie(x):
        return li.Riesenie(li.Ponuka(hexa(x), kod(x), hexa(x), None, 1), (kod(x),), ())
    kamarati = [li.Ohlas(u, 100, True, 30) for u in domy[:60]]             # nové uzly s malou váhou hlásia len jedno
    poctivi = [li.Ohlas(u, 2000, i % 10 != 0, 30) for i, u in enumerate(domy[60:660])]
    zle = [li.Ohlas(u, 2000, i % 3 == 0, 30) for i, u in enumerate(domy[660:1260])]
    assert li.skore(riesenie("kamarátske"), kamarati + zle, r) < 4500 < 8000 < li.skore(riesenie("dobré"), poctivi, r)
    skoro = [li.Ohlas(o.uzol, o.vaha, True, 13) for o in poctivi]
    assert li.skore(riesenie("dobré"), skoro, r) == 0 and li.pridel(kod("a"), {}) is None


def test_autor_sam_seba_nehodnoti_a_plati_posledny_ohlas():
    r = li.Riesenie(ponuka("1", "a"), (kod("a"),), ())
    jedine = {hexa("1"): M}
    assert li.skore(r, [li.Ohlas(kod("a"), 5000, True, 30)], jedine) == 0
    assert li.skore(r, [li.Ohlas(kod("b"), 1000, True, 14), li.Ohlas(kod("b"), 1000, False, 90)], jedine) == 0


def test_rebricek_zacne_tym_co_pomoze_najviac_domom():
    s = li.skupiny([ponuka("1", "a", "x", "častá"), ponuka("2", "b", "y", "častá"), ponuka("3", "c", "z", "vzácna"), ponuka("4", "d", "v")])
    poradie = li.rebricek(s, {hexa("1"): 7000, hexa("2"): 9000, hexa("3"): 9500}, {hexa("častá"): 500, hexa("vzácna"): 3})
    assert [(v, r.ponuka.id) for v, r in poradie] == [(hexa("častá"), hexa("2")), (hexa("vzácna"), hexa("3"))]     # štvrté je bez praxe


# --- oblasti --------------------------------------------------------------------------------------------------------------


def test_kazdy_subor_patri_do_jednej_oblasti_a_bezpecnost_je_zaklad():
    o = li.Oblasti(OBLASTI)
    assert o.zmeny(["jadro/moduly/kurenie/modul.json", "testy/test_modul_kurenie.py"]) == ("kurenie",)
    assert o.zmeny(["jadro/moduly/kurenie/x", "jadro/moduly/budik/y"]) == ("budik", "kurenie")
    assert not o.zaklad(["jadro/moduly/kurenie/modul.json", "docs/MODULY.md"])
    for cesta in ("jadro/siet/oblasti.json", "PROMPT.md", "AGENTS.md", "rd/aktualizacia.py", "bin/domov", "nastroje/kontrola_udajov.py",
                  "docs/NAVOD-AGENT.md", "jadro/kardea/bin/kardea_brana_siet.py", "uplne/novy.py", "testy/conftest.py", "testy/test_kanal.py"):
        assert o.zaklad([cesta]), cesta
    subory = subprocess.run(["git", "-C", str(STROM), "ls-files"], capture_output=True, text=True, encoding="utf-8").stdout.split("\n")[:-1]
    pouzite = {m for s in subory for m in o.zmeny([s])}
    assert {"siet", "brany", "kurenie", "navody", "zaklad"} <= pouzite
    for zly in ([], OBLASTI[:-1], OBLASTI + [OBLASTI[-1]], [{"meno": "x", "zaklad": False, "subory": ["*"]}]):
        with pytest.raises(ChybaSiete):
            li.Oblasti(zly)


def test_spravcovia_prispievaju_striedaju_sa_a_vlastnu_zmenu_neschvalia():
    h = uzly(40)
    u = sorted(h, key=lambda x: -h[x])
    prinosy = {x: 1 for x in u[3:20]} | {u[0]: 0}
    s = li.spravcovia("kurenie", prinosy, h, majak=M)
    assert s == u[3:8]                                                  # najlepší bez prínosu nie sú
    assert li.spravcovia("kurenie", prinosy, h, predosli=s, majak=M) == u[8:13]
    assert li.spravcovia("kurenie", {x: 1 for x in u[3:10]}, h, predosli=s, majak=M) == u[3:8]       # iných je málo
    assert li.spravcovia("kurenie", {x: 1 for x in u[:4]}, h, majak=M) == []
    sp = {"kurenie": s, "budik": u[8:13]}
    assert li.schvalena(["kurenie"], {"kurenie": s[:3]}, sp)
    assert not li.schvalena(["kurenie"], {"kurenie": s[:2] + u[20:25]}, sp) and not li.schvalena(["kurenie"], {"kurenie": s[:3]}, sp, autori=s[:1])
    assert not li.schvalena(["budik", "kurenie"], {"kurenie": s}, sp) and not li.schvalena([], {}, sp)


# --- vydanie -----------------------------------------------------------------------------------------------------------------


def vysledky(domov, zlych):
    return [(1000, i >= zlych) for i in range(domov)]


def test_vydanie_ide_po_stupnoch_a_potrebuje_vysledky():
    assert [li.otvorene(10_000, h, vysledky(n, 0)) for h, n in ((0, 0), (23, 100), (24, 20), (24, 30), (72, 199), (72, 200), (200, 900))] == [
        100, 100, 100, 1000, 1000, 5000, 10_000]
    assert li.otvorene(10_000, 24, vysledky(200, 0), bezpecnostna=True) == 10_000
    assert li.otvorene(8, 0, []) == 6250 and li.otvorene(3, 0, []) == 10_000
    miesta = [li.miesto(u, "1.4.0") for u in uzly(5000)]
    assert 30 < sum(m < 100 for m in miesta) < 75 and miesta != [li.miesto(u, "1.4.1") for u in uzly(5000)]


def test_vydanie_s_tromi_percentami_chyb_zastavi_druhy_stupen():
    assert li.otvorene(10_000, 24, vysledky(100, 3)) == 1000               # tri zo sto môžu byť náhoda
    assert li.otvorene(10_000, 72, vysledky(1000, 30)) == 0
    assert li.otvorene(10_000, 72, vysledky(1000, 30), povolene=True) == 5000     # centrála alebo rada rozhodla inak
    assert li.otvorene(8, 24, vysledky(5, 1)) == 0                          # v malej sieti stačí jeden z piatich
    assert li.otvorene(10_000, 200, vysledky(2000, 10)) == 10_000
    zlomyselni = [(100, False)] * 40 + [(3000, True)] * 400
    assert li.otvorene(10_000, 200, zlomyselni) == 10_000                    # nové uzly vydanie nezastavia
