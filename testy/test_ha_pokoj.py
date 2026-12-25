"""Programy pre aktualizáciu na stroji mozog: pokoj v dome a trvalé upozornenie, proti falošnému Home Assistantu."""
import asyncio
import io
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jadro" / "kardea" / "bin"))
import kardea_ha_pokoj as pokoj  # noqa: E402
import kardea_ha_upozornenie as upozornenie  # noqa: E402
from kardea_ha_priprava import ChybaHa  # noqa: E402

TOKEN = "vzor-token-abc"


NOC = {"input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00"}


class FalosnyHa:
    def __init__(self, stavy=(), stav="RUNNING", chyba=None, udalosti=()):
        self.stavy, self.stav, self.chyba, self.volania, self.udalosti = stavy, stav, chyba, [], list(udalosti)

    def __call__(self, adresa, tajomstva):
        assert (adresa, tajomstva) == ("192.0.2.10", {"token": TOKEN})
        return self

    async def __aenter__(self):
        if self.chyba:
            raise self.chyba
        return self

    async def __aexit__(self, *chyba):
        return False

    async def _prijmi(self, cas):
        """Udalosti v poradí, potom už len ticho do konca čakania. Výnimka je prerušené spojenie."""
        if not self.udalosti:
            raise asyncio.TimeoutError
        if isinstance(u := self.udalosti.pop(0), Exception):
            raise u
        return {"type": "event", "event": {"data": {"entity_id": u[0], "new_state": u[1] and {"entity_id": u[0], "state": u[1]}}}}

    async def zavolaj(self, typ, cas=30, **polia):
        self.volania.append((typ, polia))
        return {"get_config": {"state": self.stav},
                "get_states": [{"entity_id": e, "state": s} for e, s in self.stavy]}.get(typ)


def zisti(prisne=False, kym=0, **ha):
    return asyncio.run(pokoj.pokoj("192.0.2.10", TOKEN, spojenie=FalosnyHa(**ha), prisne=prisne, kym=kym))


@pytest.mark.parametrize("entita,stav,dovod", [
    ("alarm_control_panel.dom", "triggered", "alarm"), ("alarm_control_panel.dom", "arming", "alarm"),
    ("alarm_control_panel.dom", "pending", "alarm"), ("assist_satellite.kuchyna", "listening", "rozhovor"),
    ("assist_satellite.kuchyna", "processing", "rozhovor"), ("assist_satellite.kuchyna", "responding", "rozhovor"),
    ("timer.vajicka", "active", "casovac"),
])
def test_dom_nie_je_v_pokoji(entita, stav, dovod):
    assert zisti(stavy=[("light.obyvacka", "on"), (entita, stav)]) == (1, {"pokoj": False, "dovody": [dovod]})


@pytest.mark.parametrize("sekund, dovody", [(5, ["casovac"]), (800, ["casovac"]), (3600, []), (None, [])])
def test_minutka_rusi_pokoj_len_ked_ma_cochvila_zazvonit(sekund, dovody):
    stav = "unknown" if sekund is None else (datetime.now(timezone.utc) + timedelta(seconds=sekund)).isoformat(timespec="seconds")
    assert zisti(stavy=[(pokoj.MINUTKY, stav)])[1] == {"pokoj": not dovody, "dovody": dovody}


def test_zapnuty_alarm_a_ticho_su_pokoj():
    assert zisti(stavy=[("alarm_control_panel.dom", "armed_away"), ("assist_satellite.kuchyna", "idle"),
                        ("timer.vajicka", "paused"), ("switch.active", "active")]) == (0, {"pokoj": True, "dovody": []})


@pytest.mark.parametrize("ha", [{"stav": "STARTING"}, {"chyba": OSError("x")}, {"chyba": ChybaHa("x")}])
def test_neznamy_stav_nie_je_pokoj(ha):
    assert zisti(**ha) == (3, {"pokoj": None, "dovody": []})


@pytest.mark.parametrize("cas, navyse, dovody", [
    ("12:00:00", {}, []), ("22:00:00", {}, ["noc"]), ("05:59:59", {}, ["noc"]), ("06:00:00", {}, []),
    ("12:00:00", {"input_boolean.redimo_domov_ticho": "on"}, ["noc"]),
    ("06:30:00", {"input_boolean.redimo_domov_budik_zvoni_spalna": "on"}, ["budik"]),
    ("23:00:00", {"assist_satellite.kuchyna": "listening"}, ["noc", "rozhovor"]),
])
def test_noc_ticho_a_budik_rusia_len_prisny_pokoj(cas, navyse, dovody, monkeypatch):
    """Aktualizácia má na noc vlastné okno, preto sa jej odpoveď nemení."""
    monkeypatch.setattr(pokoj, "time", SimpleNamespace(strftime=lambda tvar: cas, monotonic=time.monotonic))
    stavy = {**NOC, **navyse}.items()
    assert zisti(prisne=True, stavy=stavy) == (1 if dovody else 0, {"pokoj": not dovody, "dovody": dovody})
    assert zisti(stavy=stavy)[1]["dovody"] == [d for d in dovody if d == "rozhovor"]


def test_bez_nastavenej_noci_sa_prisny_pokoj_nedomysla():
    neznama = {**NOC, "input_datetime.redimo_domov_noc_do": "unknown"}
    assert zisti(prisne=True, stavy=neznama.items())[0] == 3 == zisti(prisne=True)[0]


def test_strazenie_sa_ozve_hned_ako_sa_pokoj_narusi(monkeypatch):
    monkeypatch.setattr(pokoj, "time", SimpleNamespace(strftime=lambda tvar: "12:00:00", monotonic=time.monotonic))
    nic = [("light.chodba", "on"), ("assist_satellite.kuchyna", "idle"), ("switch.zmazany", None)]
    budik = ("input_boolean.redimo_domov_budik_zvoni_spalna", "on")
    ha = FalosnyHa(NOC.items(), udalosti=[*nic, budik, ("light.chodba", "off")])
    assert asyncio.run(pokoj.pokoj("192.0.2.10", TOKEN, ha, True, 20)) == (1, {"pokoj": False, "dovody": ["budik"]})
    assert ha.udalosti == [("light.chodba", "off")]
    assert [typ for typ, _ in ha.volania] == ["get_config", "subscribe_events", "get_states"]    # inak by zmena medzi nimi ušla
    assert zisti(True, 20, stavy=NOC.items(), udalosti=nic) == (0, {"pokoj": True, "dovody": []})
    assert zisti(True, 20, stavy=NOC.items(), udalosti=[OSError("výpadok")])[0] == 3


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


@pytest.mark.parametrize("skript, do_telefonu", [("ide", True), ("nezačne sa", False), ("chýba", False)])
def test_sprava_do_telefonu_sa_nestrati_ani_ked_skript_hlaseni_nejde(skript, do_telefonu):
    class Ha(FalosnyHa):
        beh = "2026-01-14T10:00:00"

        async def zavolaj(self, typ, cas=30, **polia):
            if typ == "get_states":
                return [{"entity_id": upozornenie.NAPIS, "state": "off", "attributes": {"last_triggered": self.beh}}]
            if polia["domain"] == "script":
                if skript == "chýba":
                    raise ChybaHa("Service script.redimo_domov_napis not found")
                assert (polia["service"], polia["service_data"]) == ("redimo_domov_napis", {"text": "Hlas nejde."})
                self.beh = "2026-01-14T12:00:00" if skript == "ide" else self.beh
                return None
            return await super().zavolaj(typ, cas, **polia)
    ha = Ha()
    asyncio.run(upozornenie.do_telefonu(ha, "Hlas", "Hlas nejde.", "moje"))
    assert [p["service_data"] for _, p in ha.volania] == ([] if do_telefonu else [
        {"notification_id": "moje", "title": "Hlas", "message": "Hlas nejde."}])


def test_bez_tokenu_sa_pokoj_neda_zistit(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pokoj, "ETC", tmp_path)
    assert pokoj.main(["--ha", "192.0.2.10"]) == 3
    assert json.loads(capsys.readouterr().out) == {"pokoj": None, "dovody": []}
