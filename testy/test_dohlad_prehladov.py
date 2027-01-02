"""Odvolanie súhlasu, súkromné zdroje a obnova spojenia."""
import asyncio
import importlib
from datetime import timedelta
from types import SimpleNamespace as Vec

from testy import pomoc_ha as ph, pomoc_moduly as p
from testy.test_prehlady import aplikacia
from siet.skupina import z_ha, z_profilu


def test_pripomienka_telefonu_nezdiela_bateriu_s_inym_domom():
    e = "sensor.vzor_mobil"
    profil = p.uprav(p.vzor(), roly={"telefon.bateria": (e,)}, suhlasy={"bateria_telefonu": True})
    z = z_ha([{"entity_id": e, "attributes": {"device_class": "battery"}, "state": "8"}], profil, {})
    assert not z["stav"]["dom"]["baterie"] and e not in z["merania"]
    assert e not in z_profilu(profil, {})["zariadenia"]


def test_po_odvolani_neostanu_ani_zaznamy_s_posunutymi_hodinami():
    j, sql = aplikacia()
    j.uloz_dennik(True)
    assert sql == [("DELETE FROM dom_dennik",), ("DELETE FROM aplikacia_kalendar",)]


def test_po_obnove_zmizne_jedina_sprava_aj_po_restarte(monkeypatch):
    m = importlib.import_module(ph.integracia(monkeypatch).__name__ + ".prehlady")
    ha = ph.Hass()
    ha.states.async_set = ha.stav
    ha.stav("sensor.redimo_domov_dohlad", "ok")
    for i in range(5):
        e = f"switch.vzor_{i}"
        ha.register[e] = Vec(entity_id=e, platform="vzor", disabled_by=None, hidden_by=None)
        ha.stav(e, "unavailable")
        ha.stavy[e].last_changed = m.dt_util.utcnow() - timedelta(minutes=4)
    spravy = []
    async def odosli(domena, nazov, data, blocking):
        assert (domena, nazov, blocking) == ("script", "redimo_domov_napis", True)
        spravy.append(data)
    ha.services.async_call = odosli
    async def skus():
        for _ in range(2):
            sluzba = m.Prehlady(ha, None)
            await sluzba.spusti()
            await sluzba.skontroluj(None)
        ha.stav("switch.vzor_0", "on")
        await sluzba.skontroluj(None)
    asyncio.run(skus())
    varovanie, zrusenie = spravy
    assert "pevnú adresu" in varovanie["text"]
    assert zrusenie == {"stitok": varovanie["stitok"], "text": "clear_notification"}
