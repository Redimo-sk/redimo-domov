"""Príprava Home Assistanta proti falošnému Supervisoru s tvarom odpovedí ako skutočný."""
import asyncio
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jadro" / "kardea" / "bin"))
import kardea_ha_priprava as p  # noqa: E402

CHCEM = {"language": "sk", "country": "SK", "currency": "EUR", "unit_system": "metric", "time_zone": "Europe/Bratislava"}
TOKEN, HESLO, KLUC = "vzor-token-abc", "vzor-mqtt-xyz", "ssh-ed25519 VZOR kardea-mozog"
PONUKA = {
    "core_mosquitto": {"domena": "mqtt", "options": {"logins": [], "require_certificate": False}, "network": {"1883/tcp": 1883}},
    "core_ssh": {"domena": None, "options": {"authorized_keys": [], "password": ""}, "network": {"22/tcp": None}},
    "core_whisper": {"domena": "wyoming", "options": {"language": "en", "model": "auto", "beam_size": 0}, "network": None},
    "core_piper": {"domena": "wyoming", "options": {"voice": "en_US-lessac-medium", "speaker": 0}, "network": None},
}


class FalosnyHa:
    """Stav prežije spojenie; mení sa len tým, čím by ho zmenil skutočný Home Assistant."""

    def __init__(self):
        self.nastavenie = {"language": "en", "country": None, "currency": "USD", "time_zone": "UTC",
                           "unit_system": {"temperature": "°F"}}
        self.spravca, self.doplnky, self.potvrdene, self.zmeny = True, {}, set(), []
        self.vlastne = []                    # integrácie, ktoré si domácnosť pridala sama
        self.prechodne = {}                  # príkaz → koľkokrát ešte skončí chybou
        self.chyba = "An unknown error occurred"

    def __call__(self, adresa, tajomstva):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *chyba):
        return False

    async def zavolaj(self, typ, cas=30, **polia):
        if typ == "auth/current_user":
            return {"is_admin": self.spravca}
        if typ == "get_config":
            return copy.deepcopy(self.nastavenie)
        if typ == "config/core/update":
            self.zmeny.append(typ)
            if "unit_system" in polia:
                polia["unit_system"] = {"temperature": "°C" if polia["unit_system"] == "metric" else "°F"}
            self.nastavenie.update(polia)
            return None
        if typ == "config_entries/get":
            return [{"state": "loaded", "source": "hassio"} for s in self.potvrdene if PONUKA[s]["domena"] == polia["domain"]] + [
                {"state": stav, "source": "user"} for domena, stav in self.vlastne if domena == polia["domain"]]
        if typ == "config_entries/flow/progress":
            return [{"flow_id": s, "handler": PONUKA[s]["domena"], "context": {"source": "hassio"}}
                    for s in self.doplnky if s not in self.potvrdene and PONUKA[s]["domena"]]
        raise AssertionError(typ)

    async def supervisor(self, cesta, metoda="get", data=None, cas=60):
        casti = cesta.strip("/").split("/")
        slug, co = casti[-2], casti[-1]
        if metoda == "post":
            self.zmeny.append(f"{slug} {co}")
            if self.prechodne.get(f"{slug} {co}", 0):
                self.prechodne[f"{slug} {co}"] -= 1
                raise p.ChybaHa(f"{self.chyba} with app {slug}")
        if casti[0] == "store":
            self.doplnky[slug] = {"version": "1.0", "state": "stopped", "boot": "manual", **copy.deepcopy(PONUKA[slug])}
            return {}
        if slug not in self.doplnky:
            raise p.ChybaHa(f"Addon {slug} does not exist")
        d = self.doplnky[slug]
        if co == "info":
            return copy.deepcopy(d)
        if co == "options":
            assert set(data) <= {"options", "network", "boot"}
            d.update(copy.deepcopy(data))
        elif co in ("start", "restart"):
            d["state"] = "started"
        return {}

    async def potvrd_integraciu(self, tok):
        self.zmeny.append("integrácia " + tok)
        self.potvrdene.add(tok)
        return True


@pytest.fixture
def prostredie(tmp_path, monkeypatch):
    (tmp_path / "ha_token").write_text(TOKEN + "\n", encoding="utf-8")
    (tmp_path / "mqtt_pass").write_text(HESLO + "\n", encoding="utf-8")
    prikazy = []

    def spusti(*prikaz, cas=60):
        prikazy.append(prikaz)
        if prikaz[0] == "ssh-keygen":
            return 0, KLUC + "\n"
        if prikaz[0] == "ssh-keyscan":
            return 0, "192.0.2.10 ssh-ed25519 VZOR\n"
        return 0, ""
    monkeypatch.setattr(p, "ETC", tmp_path)
    monkeypatch.setattr(p, "spusti", spusti)
    return FalosnyHa(), tmp_path, prikazy


def beh(ha, menit):
    kod, z = asyncio.run(p.priprava("192.0.2.10", menit, CHCEM, spojenie=ha))
    text = json.dumps(z, ensure_ascii=False)
    assert TOKEN not in text and HESLO not in text
    return kod, {x["id"]: x for x in z}


def test_priprava_od_nuly_a_druhy_beh_bez_zmeny(prostredie):
    ha, etc, _ = prostredie
    kod, z = beh(ha, False)
    assert kod == 1 and ha.zmeny == [] and not (etc / "ha_known_hosts").exists()      # kontrola nič nemení
    assert not z["core_ssh"]["ok"] and not z["mqtt"]["ok"] and not z["nastavenie"]["ok"]
    kod, z = beh(ha, True)
    assert kod == 0, z
    assert ha.doplnky["core_mosquitto"]["options"] == {
        "logins": [{"username": "kardea", "password": HESLO}], "require_certificate": False}
    assert ha.doplnky["core_ssh"]["options"]["authorized_keys"] == [KLUC]
    assert ha.doplnky["core_ssh"]["network"] == {"22/tcp": 22}
    assert all(d["boot"] == "auto" and d["state"] == "started" for d in ha.doplnky.values())
    ha.zmeny.clear()
    assert beh(ha, True)[0] == 0 and beh(ha, False)[0] == 0
    assert ha.zmeny == []


def test_prechodna_chyba_doplnku_sa_zopakuje_a_trvala_sa_prizna(prostredie, monkeypatch):
    monkeypatch.setattr(p, "PAUZY", (0, 0))
    ha, _, _ = prostredie
    ha.prechodne = {"core_mosquitto install": 2, "core_mosquitto start": 1, "core_ssh start": 2}
    kod, z = beh(ha, True)
    assert kod == 0, z
    ha = FalosnyHa()
    ha.prechodne = {"core_mosquitto start": 9}
    kod, z = beh(ha, True)
    assert kod == 3 and "unknown error" in z["spojenie"]["co"] and ha.zmeny.count("core_mosquitto start") == 3


def test_supervisor_po_zapnuti_pocitaca_dostane_viac_casu(prostredie, monkeypatch):
    monkeypatch.setattr(p, "PAUZY", (0, 0))
    ha, _, _ = prostredie
    ha.chyba = "Supervisor is not ready to perform this operation, please try again later"
    ha.prechodne = {"core_mosquitto install": 7, "core_ssh options": 7}
    kod, z = beh(ha, True)
    assert kod == 0, z
    ha = FalosnyHa()
    ha.chyba, ha.prechodne = "Another job is running for job group app_core_ssh", {"core_ssh start": 7}
    assert beh(ha, True)[0] == 0
    ha = FalosnyHa()
    ha.chyba, ha.prechodne = "Supervisor is not ready", {"core_mosquitto install": 99}
    monkeypatch.setattr(p, "STARTUJE", 0)
    assert beh(ha, True)[0] == 3 and ha.zmeny.count("core_mosquitto install") == 3       # nečaká donekonečna


def test_cudzie_ucty_kluce_a_volby_ostanu(prostredie):
    ha, _, _ = prostredie
    cudzie_heslo, rucne_heslo = "vzor-" + "iny", "vzor-" + "rucne"
    cudzi = {"username": "zigbee", "password": cudzie_heslo}
    ha.doplnky["core_mosquitto"] = {"version": "1", "state": "started", "boot": "auto", "network": {"1883/tcp": 1884},
                                    "options": {"logins": [cudzi, {"username": "kardea", "password": "x"}], "debug": True}}
    ha.doplnky["core_ssh"] = {"version": "1", "state": "started", "boot": "auto", "network": {"22/tcp": 22},
                              "options": {"authorized_keys": ["ssh-ed25519 CUDZI"], "password": rucne_heslo}}
    assert beh(ha, True)[0] == 0
    m, s = ha.doplnky["core_mosquitto"], ha.doplnky["core_ssh"]
    assert m["options"]["logins"] == [cudzi, {"username": "kardea", "password": HESLO}]
    assert m["options"]["debug"] is True and m["network"] == {"1883/tcp": 1884}
    assert s["options"] == {"authorized_keys": ["ssh-ed25519 CUDZI", KLUC], "password": rucne_heslo}
    assert "core_ssh install" not in ha.zmeny


def test_vlastny_mqtt_broker_domacnosti_ostane_a_druhy_nepribudne(prostredie):
    ha, _, _ = prostredie
    ha.vlastne = [("mqtt", "loaded")]
    kod, z = beh(ha, True)
    assert kod == 0 and "vlastným brokerom" in z["mqtt"]["co"] and "core_mosquitto" not in ha.doplnky
    assert beh(ha, False)[0] == 0
    ha.vlastne = [("mqtt", "setup_retry")]                       # jeho broker nejde: povie to, svoj nepridá
    kod, z = beh(ha, True)
    assert kod == 1 and "nie je pripojený" in z["mqtt"]["co"] and "core_mosquitto" not in ha.doplnky


def test_nie_spravca_a_chybajuci_token(prostredie):
    ha, etc, _ = prostredie
    ha.spravca = False
    kod, z = beh(ha, True)
    assert kod == 3 and "správcovi" in z["ucet"]["co"] and ha.zmeny == []
    (etc / "ha_token").unlink()
    kod, z = beh(ha, True)
    assert kod == 3 and "domov-trezor vloz HA_TOKEN" in z["token"]["rada"]


def test_chyba_doplnku_neprezradi_heslo(prostredie):
    _, etc, _ = prostredie
    skutocny = p.Ha("192.0.2.10", {"token": TOKEN, "mqtt": HESLO})
    assert HESLO not in skutocny.bez_tajomstiev(f"Invalid option password: {HESLO}")

    class Zly(FalosnyHa):
        async def supervisor(self, cesta, metoda="get", data=None, cas=60):
            if cesta.endswith("/install"):
                raise p.ChybaHa(skutocny.bez_tajomstiev(f"no space {TOKEN}"))
            return await super().supervisor(cesta, metoda, data, cas)
    kod, z = beh(Zly(), True)
    assert kod == 3 and "no space" in z["spojenie"]["co"]


def test_ssh_pocka_kym_server_v_doplnku_nastartuje(prostredie, monkeypatch):
    ha, etc, _ = prostredie
    povodne, pokusy = p.spusti, []

    def spusti(*prikaz, cas=60):
        if prikaz[0] == "ssh-keyscan":
            pokusy.append(1)
            if len(pokusy) < 3:
                return 1, ""
        if prikaz[0] == "ssh" and not (etc / "ha_known_hosts").exists():
            return 255, ""
        return povodne(*prikaz, cas=cas)
    monkeypatch.setattr(p, "spusti", spusti)
    monkeypatch.setattr(p.time, "sleep", lambda s: None)
    assert beh(ha, True)[0] == 0 and len(pokusy) == 3


def test_nedostupny_home_assistant(prostredie):
    class Mrtvy(FalosnyHa):
        async def __aenter__(self):
            raise ConnectionRefusedError
    kod, z = beh(Mrtvy(), False)
    assert kod == 3 and "neodpovedá" in z["spojenie"]["co"] and "caka" not in z["spojenie"]


def test_na_cloveka_caka_len_token(prostredie):
    class Odmietol(FalosnyHa):
        async def __aenter__(self):
            raise p.ChybaTokenu("Home Assistant odmietol prihlásenie, token neplatí")
    ha, etc, _ = prostredie
    assert beh(Odmietol(), False)[1]["spojenie"]["caka"] == "clovek"
    ha.spravca = False
    assert beh(ha, False)[1]["ucet"]["caka"] == "clovek"
    (etc / "mqtt_pass").unlink()
    assert "caka" not in beh(ha, False)[1]["mqtt"]
    (etc / "ha_token").unlink()
    assert beh(ha, False)[1]["token"]["caka"] == "clovek"
