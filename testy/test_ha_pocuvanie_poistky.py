"""Nezávislé poistky proti pokračovaniu hlasovej jednotky bez nového oslovenia."""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from testy import pomoc_ha as ph

JEDNOTKA = "assist_satellite.vzor_obyvacka"


def nastavenie():
    return {"povolene": [], "osoby": [], "tlacidla": [], "brany_s_ochranou": [],
            "miestnosti": {"vzor_obyvacka": {"id": "obyvacka", "nazov": "Obývačka", "hovori": True}}}


def domacnost():
    ha = ph.Hass()
    ha.obyvacka = ha.izba("vzor_obyvacka", "Obývačka HA")
    ha.pridaj(JEDNOTKA, "Hlasová jednotka", "idle", oblast="vzor_obyvacka")
    return ha


def beh(monkeypatch, praca, *, ha=None, zmeny=None):
    async def cele():
        hass = ha or domacnost()
        modul = ph.integracia(monkeypatch, **(zmeny or {}))
        assert await modul.async_setup(hass, {"redimo_domov": nastavenie()}) is True
        for po_starte in hass.po_starte:
            await po_starte(hass)
        await praca(hass, hass.data["redimo_domov"], modul)
        await hass.dokonci()

    asyncio.run(cele())


class Izba:
    def __init__(self, ha):
        trieda = sys.modules["homeassistant.components.assist_satellite.entity"].AssistSatelliteEntity
        self.jednotka = trieda(JEDNOTKA)

    def udalost(self, druh, **data):
        self.jednotka._internal_on_pipeline_event(SimpleNamespace(type=druh, data=data or None))


class Odpoved:
    def __init__(self, language=None):
        self.speech = {}

    def async_set_speech(self, text):
        self.speech = {"plain": {"speech": text}}


async def otazka(ha, satelit=JEDNOTKA, text="zapni svetlo"):
    rozhovor = sys.modules["homeassistant.components.conversation"]
    return await rozhovor.async_converse(ha, text, "vzor", None, "sk-SK", "ai", None, satelit, None)


def test_bez_obalu_udalosti_otazka_ai_mikrofon_neotvori(monkeypatch):
    class InaJednotka:
        def _internal_on_pipeline_event(self, event, navyse):
            pass

    async def skuska(ha, domov, _modul):
        hlasom = await otazka(ha)
        pisomne = await otazka(ha, satelit=None)
        monkeypatch.setattr(sys.modules["homeassistant.helpers.intent"], "IntentResponse", Odpoved, raising=False)
        ha.stav("input_select.redimo_domov_pocuva_dalej", "po otázke")
        ticho = await otazka(ha, text="ticho")
        assert hlasom.continue_conversation is False
        assert pisomne.continue_conversation is True
        assert ticho.continue_conversation is False
        assert domov.pocuvanie_plati is False and "pocuvanie" in ha.opravy

    beh(monkeypatch, skuska, zmeny={
        "components__assist_satellite__entity": {"AssistSatelliteEntity": InaJednotka}})


def test_bez_obalu_rozhovoru_obal_udalosti_mikrofon_zatvori(monkeypatch):
    async def iny_rozhovor(hass, text):
        return ph.Vysledok(None, continue_conversation=True)

    async def skuska(ha, domov, _modul):
        vystup = {"response": None, "continue_conversation": True}
        Izba(ha).udalost("intent-end", intent_output=vystup)
        assert vystup["continue_conversation"] is False
        assert domov.pocuvanie_plati is False and "pocuvanie" in ha.opravy

    beh(monkeypatch, skuska, zmeny={"components__conversation": {
        "ConversationResult": ph.Vysledok,
        "async_handle_sentence_triggers": ph.spustace_viet,
        "async_converse": iny_rozhovor,
    }})


def test_zlyhany_import_zalozi_opravu_a_stav_poruchy(monkeypatch, caplog):
    async def skuska(ha, domov, modul):
        assert modul.pocuvanie is None
        assert domov.pocuvanie_plati is False
        assert "pocuvanie" in ha.opravy
        assert (await domov.stav())["pocuvanie"] is False

    beh(monkeypatch, skuska, zmeny={"components__assist_satellite__entity": None})
    assert "môže počúvať bez oslovenia" in caplog.text


def test_vynimka_v_dalsom_kroku_startu_nepredbehne_zakaz(monkeypatch):
    async def skuska():
        ha = domacnost()
        modul = ph.integracia(monkeypatch)

        def zly_krok(_self):
            raise RuntimeError("skúšobná chyba")

        monkeypatch.setattr(modul.Domov, "nasad_strazcu", zly_krok)
        with pytest.raises(RuntimeError, match="skúšobná chyba"):
            await modul.async_setup(ha, {"redimo_domov": nastavenie()})
        assert (await otazka(ha)).continue_conversation is False
        assert "pocuvanie" not in ha.opravy
        await ha.dokonci()

    asyncio.run(skuska())


def test_uspesny_start_odstrani_stare_upozornenie(monkeypatch):
    ha = domacnost()
    ha.opravy["pocuvanie"] = {"stare": True}

    async def skuska(ha, domov, _modul):
        assert domov.pocuvanie_plati is True
        assert "pocuvanie" not in ha.opravy

    beh(monkeypatch, skuska, ha=ha)


def test_kontrola_domu_ukaze_neplatny_zakaz_ako_poruchu():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jadro/kardea/bin"))
    import kardea_ha_poistky as poistky

    class Ha:
        async def zavolaj(self, typ):
            assert typ == "redimo_domov/stav"
            return {"straz": True, "pocuvanie": False, "ziadosti": True, "obchadzky": [],
                    "potvrdia": [], "nepotvrdia": [], "tlacidlo": False,
                    "zle_tlacidla": [], "spustace": [], "spustace_neiste": []}

    zistenia = asyncio.run(poistky.stav_strazcu(Ha(), set()))
    porucha = next(z for z in zistenia if z["id"] == "pocuvanie")
    assert porucha["ok"] is False
    assert "zapnutom televízore" in porucha["rada"] and "mikrofón" in porucha["rada"]


def test_oprava_povie_co_robit():
    text = json.loads((ph.ZDROJ / "translations/sk.json").read_text(encoding="utf-8"))["issues"]["pocuvanie"]["description"]
    assert "zapnutom televízore" in text and "vypnite jej mikrofón" in text
