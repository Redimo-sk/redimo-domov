"""Testy pre jadro/siet/vetva.py: založenie so súhlasom, vydanie s dosť podpismi, doklad pre domácnosť a stiahnutá vetva.

Domácnosti, kľúče aj texty sú vymyslené. `Skupina` nižšie používa aj test_vydanie.py a test_aktualizacia.py.
"""

import copy
import json
import subprocess
from datetime import datetime, timezone

import pytest

from test_siet_sklad import HLAVNY, Svet
from test_siet_zapis import RA, hexa, kod, par, sol, telo, vydany

from siet import lievik as li
from siet import vetva as ve
from siet import zapis
from siet.zapis import ChybaSiete

TERAZ = datetime(2027, 1, 12, 10, tzinfo=timezone.utc)
ROZDIEL = "Vychádza z Redimo Domov, večer hovorí tichšie."


class Skupina:
    """Tri domácnosti (a, b, c) z piatich založili vetvu, na vydanie treba dva podpisy a podpis kľúčom vetvy."""

    def __init__(self, zakladatelia="abc", suhlasia="abc", podpisov=2, nazov="Tichý dom", dni=10):
        self.svet = Svet("abcde", dni=dni)
        self.telo = {"nazov": nazov, "zakladatelia": [kod(m) for m in zakladatelia], "podpisov": podpisov,
                     "kluc": par("vetva").jwk["x"], "rozdiel": ROZDIEL}
        self.id = zapis.id_zapisu([self.zaloz(m) for m in suhlasia][0][0])

    def zaloz(self, m, **zmeny):
        """Zakladajúci zápis alebo súhlas s ním: rovnaký obsah, iná soľ."""
        return self.svet.zapis(m, "vetva", telo("vetva", sol=sol(f"vetva {m} {self.svet.napisanych}"), **{**self.telo, **zmeny}))

    def zmena(self, zakladatelia, **zmeny):
        """(vetva, zápisy) po založení s inými zakladateľmi, s ktorým všetci súhlasia."""
        zapisy = [self.zaloz(m, zakladatelia=[kod(x) for x in zakladatelia], **zmeny) for m in zakladatelia]
        return ve.zalozenie(zapis.id_zapisu(zapisy[0][0]), zapisy, lambda h: True), zapisy

    def vydaj(self, podpisali="ab", verzia="2027.1.1", odtlacok=hexa("supis"), kluc="vetva", kluce=None, **zmeny):
        """Každý, kto vydanie podpisuje, ho zapíše do vlastného denníka. Kľúčom vetvy ho podpíše prvý."""
        for i, m in enumerate(podpisali):
            podpis = [ve.podpis_vydania(par(kluc), self.id, verzia, odtlacok)] if kluc and i == 0 else []
            self.svet.zapis(m, "vydanie", kluc=(kluce or {}).get(m), **{
                "vetva": self.id, "verzia": verzia, "odtlacok": odtlacok, "podpisy": podpis, **zmeny})
        return self

    def centrala(self, vysledok="zrusene", vec=None, dovod="skodlivy_kod", kto="centrala"):
        self.svet.zapis(kto, "rozhodnutie", vec=vec or self.id, vysledok=vysledok, dovod=dovod)
        return self

    def doklad(self):
        return json.loads(json.dumps(ve.doklad(self.svet.s, self.id)))

    def over(self, d=None, teraz=TERAZ, **stav):
        d = d or self.doklad()
        return ve.over_doklad(d["doklad"], HLAVNY, {**d["stav"], **stav}, teraz)


def dovod(volanie, *args, **kw):
    """Dôvod odmietnutia alebo None."""
    try:
        volanie(*args, **kw)
    except ChybaSiete as e:
        return e.dovod
    return None


# --- založenie ---------------------------------------------------------------------------------------------


def test_tri_domacnosti_zalozia_vetvu_vydaju_a_iny_dom_si_vydanie_overi():
    s = Skupina().vydaj("ab", "2027.1.1").vydaj("bc", "2027.1.2", hexa("druhé"), zmeny=["Budík je tichší."])
    p = ve.prehlad(s.svet.s)
    (x,) = p["vetvy"]
    assert (x["id"], x["nazov"], x["podpisov"], x["rozdiel"], p["stiahnute"]) == (s.id, "Tichý dom", 2, ROZDIEL, {})
    assert x["vydavaju"] == [kod(m) for m in "abc"] and [v["verzia"] for v in x["vydania"]] == ["2027.1.2", "2027.1.1"]
    v, vydanie = s.over()
    assert (v.druh, v.id, vydanie.verzia, vydanie.odtlacok, vydanie.podpisali, vydanie.zmeny) == (
        "skupiny", s.id, "2027.1.2", hexa("druhé"), (kod("b"), kod("c")), ("Budík je tichší.",))


def test_vetva_dvoch_domacnosti_neplati_ani_ked_si_tretiu_vymyslia():
    with pytest.raises(ChybaSiete, match="troch zakladateľov"):
        ve.zaloz("Tichý dom", [kod("a"), kod("b")], 2, par("vetva").jwk["x"], ROZDIEL)
    s = Skupina(suhlasia="ab").vydaj("ab")                       # c je uvedená, ale o ničom nevie
    assert ve.prehlad(s.svet.s)["vetvy"] == [] and dovod(s.doklad) == "suhlas"
    s.zaloz("c", podpisov=3)                                      # súhlasila s niečím iným
    assert dovod(s.doklad) == "suhlas"
    s.zaloz("c")
    assert s.over()[0].spravcovia == tuple(kod(m) for m in "abc")


def test_zakladatel_musi_mat_hlas_a_vetvu_zverejni_prvy():
    s = Skupina()
    s.svet.preukaz(vydany("x", od=1, do="2031-01-01", hlas=False))
    idcka = [zapis.id_zapisu(s.zaloz(m, zakladatelia=[kod(x) for x in "abx"])[0]) for m in "abx"]
    assert dovod(ve.doklad, s.svet.s, idcka[0]) == "suhlas"
    assert dovod(ve.doklad, s.svet.s, zapis.id_zapisu(s.svet.konce["b"][0])) == "zakladatel"
    assert dovod(ve.doklad, s.svet.s, hexa("nič")) == "nenajdena"


@pytest.mark.parametrize("nazov", ["Redimo", "REDIMO-DOMOV", "Rédimo Dómov", "Red1mo domov", "Redlmo", "R e d i m o", "Тихий дом",
                                   "Dom\u200b"])
def test_nazov_sa_nesmie_podobat_na_hlavnu_verziu(nazov):
    assert dovod(ve.zaloz, nazov, [kod(m) for m in "abc"], 2, par("vetva").jwk["x"], ROZDIEL) == "nazov"
    assert ve.zaloz("Tichý dom č. 2", [kod(m) for m in "abc"], 2, par("vetva").jwk["x"], ROZDIEL)["podpisov"] == 2


# --- vydanie -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("vydaj, kto", [
    ({"podpisali": "a"}, "málo podpisov"), ({"podpisali": "aa"}, "jeden dvakrát"), ({"podpisali": "ade"}, "cudzie uzly"),
    ({"kluc": None}, "chýba kľúč vetvy"), ({"kluc": "pracovny"}, "kľúč centrály namiesto kľúča vetvy"),
    ({"vetva": hexa("iná")}, "iná vetva"), ({"vetva": None}, "hlavná vetva")])
def test_vydanie_bez_dohodnutych_podpisov_neplati(vydaj, kto):
    s = Skupina().vydaj(**vydaj)
    assert dovod(s.doklad) == "vydanie", kto
    s.vydaj("bc", odtlacok=hexa("dobré"), verzia="2027.1.5")
    assert s.over()[1].odtlacok == hexa("dobré")


def test_kto_podpise_dve_vydania_s_jednym_cislom_nepodpisal_ziadne():
    s = Skupina().vydaj("ab").vydaj("b", odtlacok=hexa("podvrh"))
    assert dovod(s.doklad) == "vydanie"
    s.vydaj("c", kluc=None)                                      # a a c podpísali to isté, b sa neráta
    assert s.over()[1].podpisali == (kod("a"), kod("c"))


def test_podpis_starym_klucom_sa_nerata():
    """Kto ukradol starý kľúč zakladateľa, nesmie ním vydať ďalšiu verziu ani po výmene kľúča."""
    s = Skupina().vydaj("ab")
    assert dovod(s.over) is None
    d = s.doklad()
    s.svet.preukaz(vydany("b", 2, od=11, do="2031-01-01", podpisy=("pracovny", "b-obnovovaci")))
    s.svet.uzavierka("2027-01-11")
    assert dovod(s.doklad) == "vydanie"
    assert dovod(s.over, d, kluce={**d["stav"]["kluce"], kod("b"): zapis.kid(par("b-podpisovy-2").jwk["x"])}) == "podpisy"
    s.vydaj("c", kluc=None)                                      # založenie potvrdil starým kľúčom, to platí ďalej
    assert s.over()[1].podpisali == (kod("a"), kod("c"))


# --- doklad u domácnosti ----------------------------------------------------------------------------------------


def test_doklad_sa_overi_len_z_hlavneho_kluca_a_bez_knihovne():
    s = Skupina().vydaj()
    d = s.doklad()
    assert dovod(ve.over_doklad, d["doklad"], par("cudzi").jwk["x"], d["stav"], TERAZ) == "podpis"
    volane = []

    def sedi(kluc, sig, bajty):
        volane.append(kluc)
        return zapis.podpis_sedi(kluc, sig, bajty)
    ve.over_doklad(d["doklad"], HLAVNY, d["stav"], TERAZ, sedi)
    # Hlavný kľúč, tri preukazy, tri založenia, dve vydania a kľúč vetvy. Všetko cez podanú funkciu.
    assert len(volane) == 10 and set(volane) == {HLAVNY, *(par(k).jwk["x"] for k in (
        "pracovny", "a-podpisovy", "b-podpisovy", "c-podpisovy", "vetva"))}


@pytest.mark.parametrize("ocakavany, stav", [
    ("skodliva", {"stiahnute": {hexa("supis"): "skodlivy_kod"}}), ("podpisy", {"kluce": {}}), ("stav", {"den": None}),
    ("stav", {"den": "2027-01-04"}), ("stav", {"den": "2027-01-14"}), ("stav", {"uzavierka": [0, None]}),
    ("stav", {"uzavierka": [3, hexa("u")]})])
def test_stav_z_vlastneho_uzla_moze_len_sprisnit(ocakavany, stav):
    s = Skupina().vydaj()
    assert dovod(s.over, **stav) == ocakavany


def _pokaz_hlavicku(d):
    d["zapisy"][-1]["telo"]["odtlacok"] = d["odtlacok"] = hexa("podvrh")


def _podvrhni_preukaz(d):
    """Útočník pridá do dokladu vlastný preukaz pod kódom zakladateľa, podpísaný kľúčom, ktorý centrála nemá."""
    d["preukazy"] = [vydany(m, do="2031-01-01", podpisy=("cudzi",)) for m in "abc"]


def _vymen_zakladatela(d):
    d["preukazy"][0] = vydany("e", do="2031-01-01")


@pytest.mark.parametrize("ocakavany, uprav", [
    ("podpis", _pokaz_hlavicku), ("preukaz", _podvrhni_preukaz), ("podpis", _vymen_zakladatela),
    ("podpisy", lambda d: d.update(odtlacok=hexa("iný súpis"))), ("tvar", lambda d: d.update(navyse=1)),
    ("podpis", lambda d: d["poverenia"][0].update(seria=2)), ("suhlas", lambda d: d["zapisy"].pop(0)),
    ("nenajdena", lambda d: d.update(vetva=hexa("iná"))), ("tvar", lambda d: d["zapisy"][0]["telo"].update(podpisov=1))])
def test_pozmeneny_doklad_neprejde(ocakavany, uprav):
    s = Skupina().vydaj()
    d = copy.deepcopy(s.doklad())
    uprav(d["doklad"])
    assert dovod(s.over, d) == ocakavany or (ocakavany, dovod(s.over, d)) == ("suhlas", "nenajdena")


# --- stiahnutá vetva a zmena zakladateľov --------------------------------------------------------------------------


def test_skodlivu_vetvu_stiahne_len_centrala_a_vie_ju_aj_vratit():
    s = Skupina().vydaj()
    s.centrala(kto="d")                                          # cudzí uzol nesmie nič
    assert ve.prehlad(s.svet.s)["stiahnute"] == {}
    s.centrala()
    assert ve.prehlad(s.svet.s)["stiahnute"] == {s.id: "skodlivy_kod"} and dovod(s.over) == "skodliva"
    s.centrala("obnovene", dovod=None)
    assert dovod(s.over) is None
    s.centrala(vec=hexa("supis"))                                # len jedno vydanie, vetva môže vydať opravené
    assert dovod(s.doklad) == "vydanie"
    s.vydaj("ac", "2027.1.2", hexa("opravené"))
    assert s.over()[1].verzia == "2027.1.2"


def test_zmenu_zakladatelov_potvrdia_doterajsi_aj_novi():
    s = Skupina().vydaj()
    stara = s.over()[0]
    sucasne, zapisy = s.zmena("abd")
    assert not ve.nastupca(stara, sucasne, zapisy, lambda h: True)      # pokračovanie je vždy neskôr
    s.svet.uzavierka("2027-01-11")
    nova, zapisy = s.zmena("abd")                                # c odišla, prišla d, súhlasia aj dvaja doterajší
    assert ve.nastupca(stara, nova, zapisy, lambda h: True)
    podvrh, zapisy = s.zmena("dea")                              # z doterajších len a, treba dvoch
    assert not ve.nastupca(stara, podvrh, zapisy, lambda h: True)
    cudzia, zapisy = s.zmena("abe", kluc=par("iná vetva").jwk["x"])
    assert not ve.nastupca(stara, cudzia, zapisy, lambda h: True)


def test_zoznam_povie_kde_vetva_pokracuje():
    s = Skupina().vydaj()
    s.svet.uzavierka("2027-01-11")
    podvrh = s.zmena("dea")[0].id                                # kľúč vetvy odpísala, z doterajších súhlasí jediná
    assert {v["id"]: v["pokracuje"] for v in ve.prehlad(s.svet.s)["vetvy"]} == {s.id: None, podvrh: None}
    nova = s.zmena("abd")[0].id
    vetvy = {v["id"]: v["pokracuje"] for v in ve.prehlad(s.svet.s)["vetvy"]}
    assert vetvy[nova] is None and vetvy[s.id] == nova


# --- rozhranie pre dom a oblasť, čo smie vetva zmeniť ------------------------------------------------------------------


def test_vetva_oblasti_plati_s_tromi_podpismi_z_piatich():
    svet, spravcovia = Svet("abcdef"), [kod(m) for m in "abcde"]
    v = ve.vetva_oblasti("svetla", spravcovia)
    for m in "abf":
        svet.zapis(m, "vydanie", vetva=hexa("oblasť"), odtlacok=hexa("celok"), podpisy=[])
    v = ve.Vetva(**{**v.__dict__, "id": hexa("oblasť")})
    zapisy = ve._zapisy(svet.s, "vydanie")
    assert ve.vydania(v, zapisy, lambda h: True) == []
    svet.zapis("e", "vydanie", vetva=hexa("oblasť"), odtlacok=hexa("celok"), podpisy=[])
    (x,) = ve.vydania(v, ve._zapisy(svet.s, "vydanie"), lambda h: True)
    assert x.podpisali == (kod("a"), kod("b"), kod("e"))
    assert dovod(ve.vetva_oblasti, "svetla", spravcovia[:4]) == "spravcovia"
    assert ve.vetva_domu().podpisov == 1


def test_vetva_nesmie_zmenit_nic_co_strazi_dom_ani_program():
    o = li.Oblasti.zo_stromu()
    for cesta in ("jadro/moduly/svetla/balicek.yaml.tpl", "jadro/moduly/budik/vety.yaml.tpl", "jadro/moduly/tv/modul.json",
                  "jadro/moduly/rano_vecer/meniny.tpl", "jadro/kardea/data/zadanie_rozhovor.txt.tpl"):
        assert o.smie_vetva(cesta), cesta
    for cesta in (
            "jadro/moduly/budik/vytvor_melodiu.py", "jadro/moduly/svetla/novy.py", "jadro/moduly/svetla/skript.sh",
            "jadro/moduly/svetla/__pycache__/x.tpl", "jadro/moduly/svetla/../dohlad/x.tpl", "jadro/moduly/svetla/modul.json\n",
            "jadro/moduly/SVETLA/modul.json", "jadro/moduly/novy/modul.json", "jadro/moduly/kurenie/balicek.yaml.tpl",
            "jadro/moduly/dohlad/balicek.yaml.tpl", "jadro/moduly/hlas/balicek.yaml.tpl", "jadro/moduly/hlas/vety.yaml.tpl",
            "jadro/kardea/data/trezor/sablony/litellm.env.tpl", "jadro/homeassistant/sablony/redimo_domov.jinja",
            "docs/ZALOHY.md", "rd/kroky/k99_novy.py", "VERZIA", "jadro/siet/vetva_smie.json", "testy/test_modul_svetla.py"):
        assert not o.smie_vetva(cesta), cesta
    git = subprocess.run(["git", "-C", str(RA), "ls-files"], capture_output=True, text=True, encoding="utf-8")
    smie = [s for s in git.stdout.splitlines() if o.smie_vetva(s)]
    # Program, nastavenie služby, knižnica ani nič, čo číta správca, medzi nimi nie je: len predpisy, vety a texty modulov.
    assert smie and all(s.endswith((".tpl", ".json", ".md")) and not o.zaklad([s]) for s in smie)
    assert not li.Oblasti(json.loads((RA / "jadro/siet/oblasti.json").read_text(encoding="utf-8"))["oblasti"]).smie_vetva(smie[0])


def test_telo_vetvy_zo_vzoriek_ma_platne_meno():
    ve.over_nazov(telo("vetva")["nazov"])
