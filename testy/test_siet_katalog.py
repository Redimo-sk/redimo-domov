"""Testy pre jadro/siet/katalog.py a katalóg v sklade a vo výmene. Domy, riešenia aj texty sú vymyslené."""

import hashlib
import json

import pytest

import test_siet_useky as tu
import test_siet_vymena as tv
from test_siet_sklad import id, odchod, tabulky
from test_siet_suhrny import Pravda, riesenie
from test_siet_useky import po_useky, vyvazene
from test_siet_useky_vymena import SietUsekov, zazil_delenie
from test_siet_zapis import hexa, kod, telo

from siet import katalog as ka
from siet import sklad as sk
from siet import suhrny as su
from siet import useky as us

male = tu.male


# --- výber a hľadanie -----------------------------------------------------------------------------------------------


def test_strop_ma_kazdy_usek_rovnaky_a_prve_ide_prec_najdlhsie_nepouzite(monkeypatch):
    k = [(hexa(f"p{i}"), i, "prijate", hexa("z"), 100 + i, 1000) for i in range(40)]
    assert len(ka.vyber(k, 0, 0)) == 40 and len(ka.vyber(k, 119, 0)) == 20       # hranica je pred rokom
    monkeypatch.setattr(ka, "MAX_POLOZIEK", 40)
    assert {x[1] for x in ka.vyber(k, 0, 2)} == set(range(30, 40))
    monkeypatch.setattr(ka, "MAX_BAJTOV", 20_000)
    assert {x[1] for x in ka.vyber(k[::-1], 0, 2)} == set(range(35, 40)) and ka.vyber([], 0, 0) == []
    assert (ka.MAX_BAJTOV, us.ZOZNAMY["katalog"](ka.vyber(k, 0, 0)[0])) == (20_000, True)


def polozka(nazov, text="", modul="kurenie", i="x"):
    return {"id": hexa(i), "nazov": nazov, "text": text, "modul": modul, "komu_pomoze": "domom s podlahovým kúrením"}


def test_hlada_sa_bez_diakritiky_a_zhoda_v_nazve_je_viac():
    p = [polozka("Tichšie kúrenie", "Čerpadlo v noci spomalí.", i="a"), polozka("Svitanie", "Kúrenie sa stíši.", "svetla", "b"),
         polozka("Čerpadlo", "Bez hluku.", i="c")]
    assert [x["nazov"] for x in ka.hladaj(p, "KURENIE tich")] == ["Tichšie kúrenie"]
    assert [x["nazov"] for x in ka.hladaj(p, "cerpad")] == ["Čerpadlo", "Tichšie kúrenie"]
    assert [x["nazov"] for x in ka.hladaj(p, "kur", modul="svetla")] == ["Svitanie"]
    assert ka.hladaj(p, "") == [] == ka.hladaj(p, "bazén") and len(ka.hladaj(p, "kur", najviac=2)) == 2


# --- katalóg v sklade -------------------------------------------------------------------------------------------------


@pytest.fixture
def svet(male):
    """Dva úseky. Prvý dom má prijaté riešenie v dvoch verziách, druhý (z druhého úseku) prijatý poznatok, tretí neprijaté."""
    svet = Pravda(vyvazene("p", 14, 1))
    a, b, c = svet.mena[:3]
    for m in svet.mena:
        svet.zapis(m)
    svet.stara = riesenie(svet, a, "Tichý vetrák", hexa("v1"))
    svet.nova = riesenie(svet, a, "Tichý  VETRÁK", hashlib.sha256(b"balik vetraka").hexdigest())
    svet.poznatok = svet.zapis(b, "poznatok", nadpis="Odvzdušnenie radiátorov")
    svet.zapis("centrala", "rozhodnutie", vec=id(svet.poznatok))
    svet.vratene = svet.zapis(c, "poznatok", nadpis="Zlý nápad")
    svet.zapis("centrala", "rozhodnutie", vec=id(svet.vratene), vysledok="vratene", dovod="chyba")
    svet.doma, svet.inde, svet.pred = svet.mena[::2], svet.mena[1::2], len(svet.uzavierky)
    return svet


def nazvy(s):
    return sorted(x["nazov"] for x in s.katalog())


def test_v_malej_sieti_si_katalog_spocita_kazdy_sam(svet):
    v = svet.cela(svet.den.isoformat(), svet.tabulka)
    assert {i for i, _, _ in v.katalog} == {id(svet.nova), id(svet.poznatok)}           # len posledná prijatá verzia
    s = svet.dom(svet.mena[3])
    for m in ("centrala", *svet.mena):
        for z in svet.s.dennik(kod(m)):
            s.vloz(*z)
    s.vlastny_katalog(su.polozky_katalogu(s, v, svet.uzavierky[-1]["den"]))
    assert nazvy(s) == ["Odvzdušnenie radiátorov", "Tichý  VETRÁK"] and s.katalogy() == {}
    x, = s.hladaj("vetrak")
    assert (x["stav"], x["uzol"], x["odtlacok"]) == ("prijate", kod(svet.mena[0]), svet.nova[1]["odtlacok"])
    s.vlastny_katalog([])
    assert s.katalog() == []


def test_polozka_bez_pouzitia_po_roku_z_katalogu_vypadne(svet):
    svet.dalsia("2027-12-30")
    svet.zapis(svet.mena[4], "hodnotenie", odtlacok=svet.nova[1]["odtlacok"], znamka=4, dovod="pomaha")
    zoznam = []
    for den in ("2027-12-31", "2028-01-15"):
        svet.dalsia(den)
        zoznam.append({x[0] for x in su.polozky_katalogu(svet.s, svet.cela(den, svet.tabulka), den)})
    assert zoznam == [{id(svet.nova), id(svet.poznatok)}, {id(svet.nova)}]


def test_po_deleni_plati_stary_zoznam_kym_nepridu_obe_polovice(svet, monkeypatch):
    po_useky(svet, 1)
    s = svet.dom(svet.doma[1])
    n = len(svet.uzavierky) - 1

    def daj(n, u):
        r = svet.s.zaradeny_suhrn(n, u)
        return s.pridaj_katalog(json.loads(r["suhrn"]), json.loads(r["cesta"]), svet.s.zoznam(r["id"], "katalog"))
    assert [daj(n, u).stav for u in (0, 1)] == ["prijaty"] * 2 == [daj(n, u).stav.replace("znamy", "prijaty") for u in (0, 1)]
    vsetko = set(s._platny_katalog()[0])
    assert vsetko == {id(svet.nova), id(svet.poznatok)} and set(s.chybaju_polozky()) == vsetko
    monkeypatch.setattr(us, "NAJVIAC", 4)
    while us.delenie(svet.uzavierky[-2])["bity"] < 2:
        svet.dalsia()
        s.pridaj_uzavierku(svet.uzavierky[-1], svet.uzavierky[-1]["den"])
    n = len(svet.uzavierky) - 1
    u = us.usek(svet.s.miesto(kod(svet.mena[0])), 2)
    assert daj(n, u).stav == "prijaty" and set(s._platny_katalog()[0]) == vsetko       # druhá polovica ešte platí zo starého
    assert daj(n, u ^ 1).stav == "prijaty" and set(s.katalogy()) == {(u, 2), (u ^ 1, 2), ((u >> 1) ^ 1, 1)}
    assert set(s._platny_katalog()[0]) == vsetko
    # Predbežný súhrn, cudzí zoznam ani cudzia položka neprejdú.
    r = svet.s.zaradeny_suhrn(n + 1, u)
    assert s.pridaj_katalog(json.loads(r["suhrn"]), json.loads(r["cesta"]), svet.s.zoznam(r["id"], "katalog")).stav == "odlozeny"
    r, cudzi = svet.s.zaradeny_suhrn(n, u), [[hexa("x"), 0, "prijate", hexa("y")]]
    assert s.pridaj_katalog(json.loads(r["suhrn"]), json.loads(r["cesta"]), cudzi).dovod == "tvar"
    assert s.pridaj_polozku(*svet.vratene).stav == "odlozeny" and s.pridaj_polozku(svet.nova[0], svet.stara[1]).dovod == "tvar"
    assert s.pridaj_polozku(*svet.nova).stav == "prijaty" and nazvy(s) == ["Tichý  VETRÁK"]


# --- katalóg vo výmene a čo stojí na ňom ---------------------------------------------------------------------------------


def test_katalog_ma_kazdy_dom_a_znamka_najde_autora_aj_v_inom_useku(svet):
    po_useky(svet, 1)
    s = SietUsekov(svet, svet.mena, semienko=2, **{m: zazil_delenie(svet, m) for m in svet.mena})
    s.uzly[svet.mena[0]].sklad.vloz_balik(b"balik vetraka")
    for _ in range(3):
        s.kolo()
    for m in svet.mena:
        assert nazvy(s.uzly[m].sklad) == ["Odvzdušnenie radiátorov", "Tichý  VETRÁK"], m
    # Dom z druhého úseku ohodnotí riešenie, ktorého autora pozná len z katalógu.
    m = svet.inde[2]
    x = s.uzly[m].sklad
    znamka = svet.zapis(m, "hodnotenie", odtlacok=svet.nova[1]["odtlacok"], znamka=5, dovod="pomaha")
    assert x.vloz(*znamka).stav == "prijaty" and x.kam_dorucit() == [s.usek(svet.mena[0])]
    for _ in range(4):
        s.kolo(bez=["centrala"])
    assert all(s.uzly[y].sklad.mam_cudzi(id(znamka)) for y in svet.doma) and x.kam_dorucit() == []
    # Balík z katalógu majú aj uzly úseku, ktorý určí jeho odtlačok, nielen úsek autora.
    b = svet.nova[1]["odtlacok"]
    drzia = [y for y in svet.mena if s.uzly[y].sklad.balik(b)]
    assert [y for y in svet.mena if us.usek_balika(b, 1) == s.usek(y)[0]] == [
        y for y in drzia if us.usek_balika(b, 1) == s.usek(y)[0]] != []


def test_odchod_autora_a_vymaz_centraly_zmazu_polozku_vsade_hned(svet):
    po_useky(svet, 1)
    m = svet.inde[1]
    s = SietUsekov(svet, (m,))
    s.uzly["centrala"]._dobehnute = s.cas
    s.hovor(m, "centrala")
    x, autor = s.uzly[m].sklad, svet.mena[0]
    assert len(x.katalog()) == 2 and x._preukazy(kod(autor)) is not None
    x.db.zmen("DELETE FROM siet_preukazy WHERE uzol=%s", kod(autor))             # preukaz autora z iného úseku mať nemusí
    svet.s.prijmi_odchod(odchod(autor))
    t = svet.dalsia(odchody=[odchod(autor)["znacka"], id(svet.poznatok)])
    x.pridaj_uzavierku(t, t["den"])
    assert x.katalog() == [] == x.chybaju_polozky() and kod(autor) not in str(tabulky(x))
    assert x.pridaj_polozku(*svet.nova).stav == x.pridaj_polozku(*svet.poznatok).stav == "odlozeny"
    # Staré zápisy si ho nevynútia ani cez suseda, ktorý ho ešte má.
    s.cas += tv.timedelta(hours=2)
    s.uzly["centrala"]._dobehnute = s.cas
    s.hovor(m, "centrala")
    assert x.katalog() == []


def test_nevyziadana_a_podvrhnuta_polozka_sa_neulozi(svet):
    po_useky(svet, 1)
    m = svet.inde[1]
    s = SietUsekov(svet, (m,))
    s.uzly["centrala"]._dobehnute = s.cas
    pravda = s.uzly["centrala"].odpovedz

    def podvrh(kto, bajty):
        von = pravda(kto, bajty)
        o = json.loads(von) if von else {}
        if o.get("t") == "polozky":
            o["zapisy"] = [[h, {**t, "sol": telo("poznatok")["sol"]}] for h, t in o["zapisy"]]
        return sk.proto.canonical(o) if o else von
    s.uzly["centrala"].odpovedz = podvrh
    s.hovor(m, "centrala")
    assert s.uzly[m].sklad.katalog() == [] and s.uzly[m].susedia.mlci(tv.kluc("centrala"))
    s.uzly["centrala"].odpovedz, s.cas = pravda, s.cas + tv.timedelta(hours=2)
    s.uzly["centrala"]._dobehnute = s.cas
    s.hovor(m, "centrala")
    assert len(s.uzly[m].sklad.katalog()) == 2


def test_radou_odporucane_je_v_katalogu_oznacene_a_vratene_v_nom_nie_je(svet):
    m = svet.mena[2]
    z = svet.zapis(m, "poznatok", nadpis="Nočné vetranie")
    navrh = svet.zapis(svet.mena[1], "navrh", vec="poznatok", odtlacok=id(z))
    bod = {"hlasovanie": id(navrh), "navrh": id(navrh), "vysledok": "odporucane", "za": 3, "proti": 0, "vaha_za": 3,
           "vaha_proti": 0}
    svet.dalsia(hlasovania=[bod])
    assert (id(z), "odporucane") in {x[:2] for x in svet.cela(svet.den.isoformat(), svet.tabulka).katalog}
    svet.zapis("centrala", "rozhodnutie", vec=id(z), vysledok="vratene", dovod="chyba")
    svet.dalsia()
    assert id(z) not in {x[0] for x in svet.cela(svet.den.isoformat(), svet.tabulka).katalog}
