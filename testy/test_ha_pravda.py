"""Skutočný výsledok povelu (pravda.py) nad falošným Home Assistantom z pomoc_ha.py. Čas je virtuálny, nič sa nečaká."""
import asyncio
from types import SimpleNamespace

import pytest

from testy import pomoc_ha as ph
from testy.pomoc_ha import Hass, integracia

NEREAGUJE = "Svetlo v kuchyni nereaguje."


class ChybaZameru(ph.HomeAssistantError):
    pass


class Ciel:
    def __init__(self, name, type, id=None):
        self.name, self.type, self.id = name, type, id


class Odpoved(ph.Odpoved):
    """IntentResponse: len to, čo sa z nej používa."""
    success_results, failed_results, matched_states = (), (), None

    def async_set_results(self, success_results, failed_results=None):
        self.success_results, self.failed_results = success_results, failed_results or []

    def async_set_states(self, matched_states, unmatched_states=None):
        self.matched_states = matched_states


ZAMER_HA = {**ph._moduly()["homeassistant.helpers.intent"], "DATA_KEY": "intent", "IntentHandleError": ChybaZameru,
            "IntentResponseTarget": Ciel, "IntentResponseTargetType": SimpleNamespace(ENTITY="entity", AREA="area"),
            "IntentResponseErrorCode": SimpleNamespace(FAILED_TO_HANDLE="failed_to_handle", NO_VALID_TARGETS="no_valid_targets")}


class Zamer:
    """DynamicServiceIntentHandler: vyberie ciele, odošle povel a čo neskončí chybou, ohlási ako úspech."""
    description, slot_schema = "Pôvodný popis", {"name": str}

    def __init__(self, ha, typ, urob=None, chybne=()):
        self.ha, self.intent_type, self.urob, self.chybne = ha, typ, urob or (lambda eid: None), chybne

    async def async_handle(self, ziadost):
        return await self.async_handle_states(ziadost, SimpleNamespace(states=self.ha.states.async_all()), None, None)

    async def async_handle_states(self, ziadost, zhoda, obmedzenia, prednosti=None):
        dobre, zle = [Ciel("Kuchyňa", "area", "vzor_kuchyna")], []
        for s in zhoda.states:
            self.urob(s.entity_id)
            (zle if s.entity_id in self.chybne else dobre).append(Ciel(s.name, "entity", s.entity_id))
        if len(dobre) == 1:
            raise ChybaZameru("Failed to call")
        odpoved = ziadost.create_response()
        odpoved.async_set_results(dobre, zle)
        odpoved.async_set_states(zhoda.states)
        return odpoved


class Teplota:
    """SetTemperatureIntent nemá async_handle_states."""

    def __init__(self, ha, urob):
        self.ha, self.urob = ha, urob

    async def async_handle(self, ziadost):
        s = self.ha.states.async_all("climate")[0]
        self.urob(s.entity_id)
        odpoved = ziadost.create_response()
        odpoved.async_set_results([Ciel(s.name, "entity", s.entity_id)])
        return odpoved


def neskor(ha, sekundy, eid, stav, **atributy):
    ha.casovace.append((ha.cas + sekundy, lambda _: ha.stav(eid, stav, **atributy)))


def povel(monkeypatch, ha, typ="HassTurnOn", urob=None, chybne=(), zamer=None, **hodnoty):
    """Vráti (odpoveď, koľko sekúnd povel trval). Integrácia sa načíta celá, tak ako v Home Assistante."""
    async def cele():
        async def spi(sekundy):
            ha.casuj(sekundy)
        ha.data["intent"] = {typ: zamer or Zamer(ha, typ, urob, chybne)}
        modul = integracia(monkeypatch, helpers__intent=ZAMER_HA)
        assert await modul.async_setup(ha, {"redimo_domov": {}}) is True
        ha.data["redimo_domov"].pravda._spi = spi
        zaciatok = ha.cas
        odpoved = await ha.data["intent"][typ].async_handle(SimpleNamespace(
            slots={k: {"value": v} for k, v in hodnoty.items()}, create_response=Odpoved))
        await ha.dokonci()
        return odpoved, ha.cas - zaciatok
    return asyncio.run(cele())


def dom(*svetla, stav="off"):
    ha = Hass()
    for i, meno in enumerate(svetla):
        ha.pridaj(f"light.vzor_{i}", meno, stav)
    return ha


def mena(ciele):
    return [c.name for c in ciele]


@pytest.mark.parametrize("stav", ["unavailable", "unknown"])
def test_nedostupne_svetlo_je_neuspech_hned(monkeypatch, stav):
    odpoved, trvalo = povel(monkeypatch, dom("Svetlo v kuchyni", stav=stav))
    assert (odpoved.text, odpoved.chyba, trvalo) == (NEREAGUJE, "failed_to_handle", 0)
    assert odpoved.success_results == [] and mena(odpoved.failed_results) == ["Svetlo v kuchyni"]


def test_svetlo_ktore_sa_rozsvieti_po_sekunde_je_uspech(monkeypatch):
    ha = dom("Svetlo v kuchyni")
    odpoved, trvalo = povel(monkeypatch, ha, urob=lambda eid: neskor(ha, 1, eid, "on"))
    assert odpoved.text is None and odpoved.chyba is None                   # vetu povie Home Assistant ako doteraz
    assert 1 <= trvalo < 1.1


def test_mlciace_svetlo_caka_najviac_poldruha_sekundy(monkeypatch):
    odpoved, trvalo = povel(monkeypatch, dom("Svetlo v kuchyni"))
    assert odpoved.text == NEREAGUJE and trvalo == pytest.approx(1.5, abs=0.01)


def test_pat_svetiel_a_jedno_mlci(monkeypatch):
    ha = dom("A", "B", "C", "D", "Lampa v spálni")
    odpoved, trvalo = povel(monkeypatch, ha, urob=lambda eid: eid != "light.vzor_4" and ha.stav(eid, "on"))
    assert odpoved.text == "Zapla som štyri svetlá, Lampa v spálni nereaguje." and odpoved.chyba is None
    assert mena(odpoved.success_results) == ["Kuchyňa", "A", "B", "C", "D"] and mena(odpoved.failed_results) == ["Lampa v spálni"]
    assert odpoved.matched_states == [] and trvalo == pytest.approx(1.5, abs=0.01)      # inak by jednotka len pípla


def test_uz_v_ziadanom_stave_bez_cakania(monkeypatch):
    odpoved, trvalo = povel(monkeypatch, dom("Svetlo v kuchyni", stav="on"))
    assert odpoved.text is None and trvalo == 0
    odpoved, trvalo = povel(monkeypatch, dom("Svetlo v kuchyni", stav="off"), "HassTurnOff")
    assert odpoved.text is None and trvalo == 0


def test_odmietnuty_povel_ma_meno(monkeypatch):
    odpoved, _ = povel(monkeypatch, dom("Lampa", "Luster"), chybne=("light.vzor_0", "light.vzor_1"))
    assert odpoved.text == "Lampa a Luster povel neprijímajú." and odpoved.chyba == "failed_to_handle"


@pytest.mark.parametrize("stav, po, atributy, text", [
    ("closed", "opening", {}, None),
    ("open", "open", {"current_position": 45}, None),                       # hýbe sa, hoci to nehlási stavom
    ("closed", "closed", {}, "Roleta zatiaľ nehlási pohyb."),
    ("open", "open", {"current_position": 40}, "Roleta zatiaľ nehlási pohyb."),
    ("unknown", "unknown", {"assumed_state": True}, None)])                  # stav nikdy nehlási, netvrdíme neúspech
def test_roleta_staci_ze_sa_pohla(monkeypatch, stav, po, atributy, text):
    ha = Hass()
    ha.pridaj("cover.vzor_a", "Roleta", stav, **{k: 40 if k == "current_position" else v for k, v in atributy.items()})
    odpoved, _ = povel(monkeypatch, ha, urob=lambda eid: ha.stav(eid, po, friendly_name="Roleta", **atributy))
    assert odpoved.text == text


@pytest.mark.parametrize("po, text", [(22, None), (19, "Termostat má nastavenú teplotu 19 °C, nie 22 °C."),
                                      (None, "Termostat novú teplotu zatiaľ nehlási.")])
def test_teplota_je_cielova_hodnota(monkeypatch, po, text):
    ha = Hass()
    ha.pridaj("climate.vzor_a", "Termostat", "heat", temperature=19)
    odpoved, _ = povel(monkeypatch, ha, "HassClimateSetTemperature", temperature="22", zamer=Teplota(
        ha, lambda eid: ha.stav(eid, "heat", friendly_name="Termostat", temperature=po)))
    assert odpoved.text == text


def test_jas_a_poloha_sa_overia_aj_na_zapnutom(monkeypatch):
    ha = Hass()
    ha.pridaj("light.vzor_a", "Lampa", "on", brightness=255)
    assert povel(monkeypatch, ha, "HassLightSet", brightness=30)[0].text == "Lampa nový jas zatiaľ nehlási."
    stlm = lambda eid: ha.stav(eid, "on", friendly_name="Lampa", brightness=77)         # noqa: E731
    assert povel(monkeypatch, ha, "HassLightSet", stlm, brightness=30)[0].text is None
    ha = Hass()
    ha.pridaj("cover.vzor_a", "Roleta", "open", current_position=50)
    assert povel(monkeypatch, ha, "HassSetPosition", position=50)[0].text is None
    assert povel(monkeypatch, ha, "HassSetPosition", position=80)[0].text == "Roleta zatiaľ nehlási pohyb."


@pytest.mark.parametrize("hodnoty, pred, po, text", [
    ({"brightness": 30}, {"brightness": 255}, {"brightness": 150}, None),                      # stmieva sa postupne
    ({"brightness": 30}, {"brightness": 50}, {"brightness": 255}, "nový jas zatiaľ nehlási"),    # zmenilo sa opačne
    ({"brightness": 30}, {}, {}, "nový jas zatiaľ nehlási"),                                    # stmievať nevie
    ({"brightness": 30}, {}, {"assumed_state": True}, None),
    ({"color": "red"}, {"hs_color": (240, 100)}, {"hs_color": (355, 90)}, None),
    ({"color": "red"}, {"hs_color": (240, 100)}, {"hs_color": (240, 100)}, "novú farbu zatiaľ nehlási"),
    ({"color": "red"}, {}, {}, "novú farbu zatiaľ nehlási"),                                    # farby nevie
    ({"color": "white"}, {"hs_color": (0, 100)}, {"hs_color": (30, 40), "color_mode": "color_temp"}, None),
    ({"color": (0, 0, 255)}, {}, {"hs_color": (238, 99)}, None),
    ({"temperature": 3000}, {"color_temp_kelvin": 6500}, {"color_temp_kelvin": 3100}, None),
    ({"temperature": 2000}, {"color_temp_kelvin": 6500}, {"color_temp_kelvin": 2700, "min_color_temp_kelvin": 2700}, None),
    ({"temperature": 3000}, {"color_temp_kelvin": 6500}, {"color_temp_kelvin": 6500, "min_color_temp_kelvin": 2200,
                                                          "max_color_temp_kelvin": 6500}, "novú farbu zatiaľ nehlási")])
def test_svetlo_dostane_presne_to_co_sa_ziadalo(monkeypatch, hodnoty, pred, po, text):
    ha = Hass()
    ha.pridaj("light.vzor_a", "Lampa", "on", **pred)
    odpoved, _ = povel(monkeypatch, ha, "HassLightSet", lambda eid: ha.stav(eid, "on", friendly_name="Lampa", **po), **hodnoty)
    assert odpoved.text == (text and f"Lampa {text}.")


@pytest.mark.parametrize("entita, typ, pred, po, text", [
    ("input_button.vzor_a", "HassTurnOn", ("unknown", {}), ("2026-01-02T03:04:05+00:00", {}), None),
    ("scene.vzor_a", "HassTurnOn", ("unknown", {}), ("unknown", {}), "spustenie zatiaľ nehlási"),
    ("script.vzor_a", "HassTurnOn", ("off", {"last_triggered": 1}), ("off", {"last_triggered": 2}), None),
    ("script.vzor_a", "HassTurnOn", ("off", {"last_triggered": 1}), ("off", {"last_triggered": 1}), "spustenie zatiaľ nehlási"),
    ("lock.vzor_a", "HassTurnOn", ("unlocked", {}), ("locking", {}), None),
    ("lock.vzor_a", "HassTurnOn", ("unlocked", {}), ("jammed", {}), "zmenu zámku zatiaľ nehlási"),
    ("lock.vzor_a", "HassTurnOff", ("locked", {}), ("unlocked", {}), None),
    ("input_boolean.vzor_a", "HassTurnOn", ("off", {}), ("off", {}), "nereaguje")])
def test_spustenie_a_zamok_sa_overia(monkeypatch, entita, typ, pred, po, text):
    ha = Hass()
    ha.pridaj(entita, "Vec", pred[0], **pred[1])
    odpoved, _ = povel(monkeypatch, ha, typ, lambda eid: ha.stav(eid, po[0], friendly_name="Vec", **po[1]))
    assert odpoved.text == (text and f"Vec {text}.")


def test_chyba_v_kontrole_povel_nepokazi(monkeypatch):
    ha = dom("Lampa")

    def pokaz(eid):
        ha.states.get = None                                                # kontrola po povele spadne
    odpoved, _ = povel(monkeypatch, ha, urob=pokaz)
    assert odpoved.chyba is None and mena(odpoved.success_results) == ["Kuchyňa", "Lampa"]
    ha = dom("Lampa")
    odpoved, _ = povel(monkeypatch, ha, chybne=("light.vzor_0",), urob=lambda eid: ha.stavy.clear())
    assert odpoved.chyba == "failed_to_handle"


def test_obali_sa_raz_aj_neskor_pridany_zamer_a_popis_ostane(monkeypatch):
    async def skuska():
        ha = dom("Lampa")
        zapni, svetlo = Zamer(ha, "HassTurnOn"), Zamer(ha, "HassLightSet")
        ha.data["intent"] = {"HassTurnOn": zapni, "HassToggle": Zamer(ha, "HassToggle")}
        modul = integracia(monkeypatch, helpers__intent=ZAMER_HA)
        await modul.async_setup(ha, {"redimo_domov": {}})
        obal = zapni.async_handle_states
        assert obal.pravda and zapni.description == "Pôvodný popis" and zapni.slot_schema == {"name": str}
        assert ha.data["intent"]["HassTurnOn"] is zapni
        assert not hasattr(ha.data["intent"]["HassToggle"].async_handle_states, "pravda")
        ha.udalost("component_loaded", {"component": "light"})
        ha.data["intent"]["HassLightSet"] = svetlo                          # zámer sa zapíše až po ohlásení súčasti
        await ha.posun(modul.pravda.NESKOR)
        assert svetlo.async_handle_states.pravda and zapni.async_handle_states is obal
    asyncio.run(skuska())


@pytest.mark.parametrize("zamer, dobre, zle, text", [
    ("HassTurnOff", 2, 1, "Zhasla som: D0 a D1. Z0 nereaguje."),
    ("HassTurnOn", 5, 2, "Zapla som päť svetiel, Z0 a Z1 nereagujú."),
    ("HassTurnOn", 0, 4, "Štyri svetlá nereagujú."),
    ("HassTurnOn", 1, 13, "Zapla som: D0. 13 svetiel nereaguje.")])
def test_vety(monkeypatch, zamer, dobre, zle, text):
    p = integracia(monkeypatch, helpers__intent=ZAMER_HA).pravda
    assert p.veta(zamer, [(f"D{i}", "light") for i in range(dobre)], [(f"Z{i}", "light", p.NEREAGUJE) for i in range(zle)]) == text


def test_rozne_dovody_a_druhy(monkeypatch):
    p = integracia(monkeypatch, helpers__intent=ZAMER_HA).pravda
    zle = [("Lampa", "light", p.NEREAGUJE), ("Roleta", "cover", p.BEZ_POHYBU)]
    assert p.veta("HassTurnOff", [], zle) == "Lampa nereaguje, Roleta zatiaľ nehlási pohyb."
    assert p.veta("HassTurnOff", [("Záves", "cover")], zle[:1]) == "Zatváram: Záves. Lampa nereaguje."
    assert p.veta("HassTurnOff", [], zle * 3) == "Šesť zariadení nereaguje."
