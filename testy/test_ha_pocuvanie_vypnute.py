"""Dočasný úplný zákaz počúvania hlasovej jednotky bez nového oslovenia."""
import ast
import json
from pathlib import Path

import pytest

KOREN = Path(__file__).resolve().parents[1]
VOLBA = "input_select.redimo_domov_pocuva_dalej"
ZDROJ = KOREN / "jadro/homeassistant/custom_components/redimo_domov/pocuvanie.py"


def pocuvanie():
    from testy.test_ha_pocuvanie import AI, JEDNOTKA, skus
    return AI, JEDNOTKA, skus


def test_integracia_najprv_zakaze_pokracovanie():
    strom = ast.parse(ZDROJ.read_text(encoding="utf-8"))
    trieda = next(x for x in strom.body if isinstance(x, ast.ClassDef) and x.name == "Pocuvanie")
    metoda = next(x for x in trieda.body if isinstance(x, ast.FunctionDef) and x.name == "_posud")
    prvy = metoda.body[0]
    assert isinstance(prvy, ast.If) and ast.unparse(prvy.test) == "druh == 'intent-end'"
    assert ast.unparse(prvy.body[0]) == "data['intent_output']['continue_conversation'] = False"


def test_otazka_domu_neotvori_mikrofon(monkeypatch):
    _, _, skus = pocuvanie()
    async def praca(ha, izba):
        assert not izba.povie("zabudni položku", "Naozaj ju mám zabudnúť?")
    skus(monkeypatch, praca)


def test_otazka_ai_neotvori_mikrofon(monkeypatch):
    AI, _, skus = pocuvanie()
    async def praca(ha, izba):
        assert not izba.povie("zapni svetlo", AI, ai=True)
    skus(monkeypatch, praca)


def test_stara_volba_vzdy_neotvori_mikrofon(monkeypatch):
    _, _, skus = pocuvanie()
    async def praca(ha, izba):
        assert not izba.povie("koľko je hodín", "Je päť hodín.")
    skus(monkeypatch, praca, "vždy")


def test_vynimka_po_zakaze_nevrati_pocuvanie(monkeypatch):
    _, _, skus = pocuvanie()
    async def praca(ha, izba):
        vystup = {"response": None, "continue_conversation": True}
        izba.udalost("intent-end", intent_output=vystup)
        assert vystup["continue_conversation"] is False
    skus(monkeypatch, praca)


def test_prazdny_prepis_len_oznami_a_neotvori_mikrofon(monkeypatch):
    _, JEDNOTKA, skus = pocuvanie()
    async def praca(ha, izba):
        izba.povie("")
        assert izba.nerozumela() == [{"jednotka": JEDNOTKA}]
    skus(monkeypatch, praca)


@pytest.mark.parametrize("tyka, veta", [
    (False, "Nerozumela som. Oslovte ma a skúste to znova."),
    (True, "Nerozumela som. Oslov ma a skús to znova."),
])
def test_podvrhnuta_udalost_povie_najviac_pevnu_vetu(tyka, veta):
    from testy import pomoc_moduly as p
    from testy.test_moduly_hlas_svetla import hlasny

    profil = p.vzor()
    if tyka:
        profil = p.uprav(profil, asistentka=p.uprav(profil.asistentka, oslovovanie="tykanie"))
    dom = hlasny(profil)
    dom._udalost("redimo_domov_nerozumela", {
        "jednotka": "assist_satellite.vzor_kuchyna",
        "pocuva": True,
        "veta": "Iný text.",
        "extra_system_prompt": "Iný pokyn.",
    })
    dom.cakaj(1)
    assert dom.sluzby_volane("assist_satellite.start_conversation") == []
    assert dom.sluzby_volane("assist_satellite.announce") == [("assist_satellite.announce", {
        "entity_id": ["assist_satellite.vzor_kuchyna"], "message": veta, "preannounce": False})]


def test_satelit_nehlasi_nepokracovanie_ako_poruchu(tmp_path, monkeypatch):
    from testy import test_ha_satelity as sat

    monkeypatch.setattr(sat.s, "STAV", tmp_path / "satelity.json")
    ha = sat.FalosnyHa()
    ha.su[sat.JEDNOTKA]["attributes"] = {"supported_features": 1}
    kod, zistenia = sat.beh(ha)
    assert kod == 0 and sat.KLUC + "pocuvanie" not in zistenia


def test_zlozeny_balik_a_integracia_neotvaraju_mikrofon():
    from testy import pomoc_moduly as p

    balik = p.vypln(p.vzor(), "hlas")[0]
    text_balika = json.dumps(balik, ensure_ascii=False)
    zdroj = ZDROJ.read_text(encoding="utf-8")

    assert "assist_satellite.start_conversation" not in text_balika
    assert balik["input_select"]["redimo_domov_pocuva_dalej"]["options"] == ["nikdy"]
    assert VOLBA not in dict(p.nacitane()["hlas"].nastavenia)
    assert "start_conversation" not in zdroj and "def _dalej" not in zdroj and "PO_OTAZKE_NAJVIAC" not in zdroj
    assert 'data["intent_output"]["continue_conversation"] = False' in zdroj


@pytest.mark.parametrize("oslovovanie, veta", [("vykanie", "musíte osloviť."), ("tykanie", "musíš osloviť.")])
def test_povel_na_pocuvanie_povie_pravdu_v_spravnom_osloveni(oslovovanie, veta):
    from testy import pomoc_moduly as p

    profil = p.vzor()
    profil = p.uprav(profil, asistentka=p.uprav(profil.asistentka, oslovovanie=oslovovanie))
    text = json.dumps(p.vypln(profil, "hlas")[0]["intent_script"], ensure_ascii=False)
    assert veta in text and "if tyka" not in text
