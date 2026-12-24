"""Programy pre aktualizáciu na stroji mozog: pokoj v dome a trvalé upozornenie, proti falošnému Home Assistantu."""
import asyncio
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jadro" / "kardea" / "bin"))
import kardea_ha_pokoj as pokoj  # noqa: E402
import kardea_ha_upozornenie as upozornenie  # noqa: E402
from kardea_ha_priprava import ChybaHa  # noqa: E402

TOKEN = "vzor-token-abc"


class FalosnyHa:
    def __init__(self, stavy=(), stav="RUNNING", chyba=None):
        self.stavy, self.stav, self.chyba, self.volania = stavy, stav, chyba, []

    def __call__(self, adresa, tajomstva):
        assert (adresa, tajomstva) == ("192.0.2.10", {"token": TOKEN})
        return self

    async def __aenter__(self):
        if self.chyba:
            raise self.chyba
        return self

    async def __aexit__(self, *chyba):
        return False

    async def zavolaj(self, typ, cas=30, **polia):
        self.volania.append((typ, polia))
        return {"get_config": {"state": self.stav},
                "get_states": [{"entity_id": e, "state": s} for e, s in self.stavy]}.get(typ)


def zisti(**ha):
    return asyncio.run(pokoj.pokoj("192.0.2.10", TOKEN, spojenie=FalosnyHa(**ha)))


@pytest.mark.parametrize("entita,stav,dovod", [
    ("alarm_control_panel.dom", "triggered", "alarm"), ("alarm_control_panel.dom", "arming", "alarm"),
    ("alarm_control_panel.dom", "pending", "alarm"), ("assist_satellite.kuchyna", "listening", "rozhovor"),
    ("assist_satellite.kuchyna", "processing", "rozhovor"), ("assist_satellite.kuchyna", "responding", "rozhovor"),
    ("timer.vajicka", "active", "casovac"),
])
def test_dom_nie_je_v_pokoji(entita, stav, dovod):
    assert zisti(stavy=[("light.obyvacka", "on"), (entita, stav)]) == (1, {"pokoj": False, "dovody": [dovod]})


def test_zapnuty_alarm_a_ticho_su_pokoj():
    assert zisti(stavy=[("alarm_control_panel.dom", "armed_away"), ("assist_satellite.kuchyna", "idle"),
                        ("timer.vajicka", "paused"), ("switch.active", "active")]) == (0, {"pokoj": True, "dovody": []})


@pytest.mark.parametrize("ha", [{"stav": "STARTING"}, {"chyba": OSError("x")}, {"chyba": ChybaHa("x")}])
def test_neznamy_stav_nie_je_pokoj(ha):
    assert zisti(**ha) == (3, {"pokoj": None, "dovody": []})


def test_upozornenie_ma_stale_oznacenie_a_text_zo_vstupu(tmp_path, monkeypatch):
    ha = FalosnyHa()
    (tmp_path / "ha_token").write_text(TOKEN + "\n", encoding="utf-8")
    monkeypatch.setattr(upozornenie, "ETC", tmp_path)
    monkeypatch.setattr(upozornenie.upozorni, "__defaults__", (upozornenie.PREDVOLENE_ID, ha))

    def spusti(text):
        monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(text.encode("utf-8"))))
        return upozornenie.main(["--ha", "192.0.2.10", "--nadpis", "Nadpis", "--id", "moje"])
    assert spusti("Žltý kôň.\n") == 0
    assert ha.volania == [("call_service", {"domain": "persistent_notification", "service": "create", "service_data": {
        "notification_id": "moje", "title": "Nadpis", "message": "Žltý kôň."}})]
    assert spusti(" \n") == 2
    ha.chyba = OSError("nedostupný")
    assert spusti("Text.") == 3
    (tmp_path / "ha_token").unlink()
    assert spusti("Text.") == 3 and len(ha.volania) == 1


def test_bez_tokenu_sa_pokoj_neda_zistit(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pokoj, "ETC", tmp_path)
    assert pokoj.main(["--ha", "192.0.2.10"]) == 3
    assert json.loads(capsys.readouterr().out) == {"pokoj": None, "dovody": []}
