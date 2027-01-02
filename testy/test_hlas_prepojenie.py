"""Ako chránia súkromie a termíny spolupracujúce časti domu."""
import asyncio
from unittest.mock import patch

import pytest

from testy import pomoc_moduly as p
from testy import test_modul_dohlad as dohlad
from testy import test_modul_kurenie as kurenie
from testy import test_modul_vzduch as vzduch
from testy import test_modul_zavlaha as zavlaha
from testy import test_ha_dnes as dnes
from testy import test_modul_casovac as casovac
from testy import test_modul_pamat as pamat
from testy import test_modul_rano_vecer as rano
from testy.test_ha_pocuvanie import skus, zamery
from testy.test_ha_straz import beh

HOSTIA = "input_boolean.redimo_domov_hostia"
PRACA = "input_boolean.redimo_domov_praca"


def test_kalendar_pred_hostami_a_darcek_v_spolocnom_kalendari(monkeypatch):
    async def praca(ha, zdroje, domov, modul):
        zdroje.udalosti[dnes.RODINA][0]["summary"] = "Darček je bicykel"
        ha.stav(HOSTIA, "on")
        text, _ = await dnes.opytaj(ha, ucet=None)
        assert "Výlet" not in text and "bicykel" not in text and "oblačno" in text
        ha.stav(HOSTIA, "off")
        text, _ = await dnes.opytaj(ha, ucet=None)
        assert "Výlet" in text and "bicykel" not in text and "súkromná udalosť" in text
    dnes.skus(monkeypatch, praca)


def test_pripomienka_sa_pred_hostami_napise_raz_a_pri_praci_zaznie():
    for hostia in ("on", "off"):
        h = pamat.Dom(stavy={HOSTIA: hostia, PRACA: "on", "assist_satellite.vzor_kuchyna": "idle"}, pocut=None)
        h.odpovede["redimo_domov.odloz_hlasenie"] = lambda *_: {"ok": True}
        h.pripomen("vypnúť rúru", minuty=1)
        h.cakaj(180)
        assert h.napisal == ["Pripomínam: vypnúť rúru."] and not h.otvorene()
        assert bool(h.sluzby_volane("assist_satellite.announce")) == (hostia == "off")


def test_minutka_pri_praci_necaka_ani_ked_telefon_neodpoveda():
    h = casovac.Dom(stavy={PRACA: "on"}).kto("ucet-jana")
    h.odpovede["redimo_domov.odloz_hlasenie"] = lambda *_: {"ok": True}
    h.nastav("koláč", minuty=60)
    h.zmen("notify.vzor_jana", "unavailable")
    h.cakaj(180)
    assert h.povedane and all(veta == "Minútka skončila." for _, veta in h.povedane)


def test_rano_posiela_oznaceny_suhrn():
    h = rano.plny_den()
    with patch.object(h, "_skript", wraps=h._skript) as skripty:
        h.budik_zastaveny()
    spravy = [v.args[1] for v in skripty.call_args_list if v.args[0] == "script.redimo_domov_povedz"]
    assert len(spravy) == 1 and spravy[0]["sukromne"] and spravy[0]["suhrn"]


def test_vypadok_upozornenia_nesmie_zastavit_nudzovu_odpoved(monkeypatch):
    async def praca(ha, izba):
        def porucha(*_):
            raise RuntimeError
        ha.bus.async_fire = porucha
        assert "stodvanásť" in await izba.veta("horí")
    skus(monkeypatch, praca, zmeny=zamery([]))


def test_vnoreny_spustac_rovnakej_vety_necaka_sam_na_seba(monkeypatch):
    async def praca(ha, domov, modul):
        r = modul.pocuvanie.Rozhodca(ha.loop.time)

        async def vnutri():
            return "Hotovo"

        async def vonku():
            return await r.odovzdaj("a", "povel", vnutri)

        assert await asyncio.wait_for(r.odovzdaj("a", "povel", vonku), 1) == "Hotovo"
        assert await r.odovzdaj("b", "povel", vnutri) == ""
    beh(monkeypatch, praca)


@pytest.mark.parametrize("stav", [
    {"binary_sensor.vzor_dym": {"stav": "on", "atributy": {"device_class": "smoke"}}},
    {"script.redimo_domov_povedz_poplach": "on"},
    {"script.redimo_domov_povedz_neskor": "on"},
], ids=["dym", "hlasenie", "opakovanie"])
def test_poplach_ma_prednost_pred_povelmi_pre_ten_isty_prehravac(stav):
    rep = "media_player.vzor_tv"
    profil = p.bohata()
    profil = p.uprav(profil, roly={**profil.roly, "tv.televizory": (rep,), "budik.reproduktor": (rep,)})
    h = p.Dom(profil, {rep: "playing", "input_boolean.redimo_domov_budik_zvoni_obyvacka": "on", **stav},
              moduly=("hlas", "tv", "budik", "hudba", "odchod"))
    h.spusti("redimo_domov_tv_posli_vzor_tv", sposob="vypni")
    h.spusti("redimo_domov_hudba_povel", rep=rep, sluzba="media_player.volume_set", udaje={"volume_level": 0.1})
    h.spusti("redimo_domov_odchod_povel", komu=rep, sluzba="media_player.media_pause", odchod=0)
    h.spusti("redimo_domov_budik_povel", prehravac=rep, sluzba="media_player.media_stop")
    h.spusti("redimo_domov_budik_zahraj", prehravac=rep, izba="obyvacka", zaciatok=h.teraz.timestamp(),
             hlasitost=0.4, url="vzor")
    assert not [s for _, s, data in h.volania if s.startswith("media_player.") and rep in data["entity_id"]]


def test_plyn_zadrzi_aj_rozbehnute_povely_po_vypadku_snimaca():
    stavy = {dohlad.PLYN: dohlad.vec("unavailable", "gas"),
             "sensor.redimo_domov_dohlad": {"stav": "1", "atributy": {"poplachy": {dohlad.PLYN: {"druh": "plyn"}}}}}
    h = dohlad.dom_s_uzaverom(stavy=stavy)
    h.spusti("redimo_domov_dohlad_zatvor_vodu")
    assert not dohlad.zatvorenia(h)
    h = kurenie.dom_s_kurenim(stavy, zaciatok=False)
    h.spusti("redimo_domov_kurenie_povel", termostat=kurenie.SPALNA, stupne=21)
    assert not kurenie.povely(h)
    h = vzduch.Dom(stavy=stavy)
    for povel in ("odsavanie", "cistenie"):
        odpoved = h.spusti("redimo_domov_vzduch_" + povel)
        assert not odpoved["ok"] and "plynu" in odpoved["veta"]
    assert not h.povely() and not h.sluzby_volane("fan.turn_on")


def test_plyn_zadrzi_ventily_aj_spinac_zavlahy():
    h = zavlaha.Zahrada({dohlad.PLYN: dohlad.vec("on", "gas")})
    assert "plynu" in zavlaha.polej(h)
    for ciel in ("okruh_1", "okruh_2", "hlavny"):
        h.spusti(zavlaha.M + "_povel_" + ciel)
    assert not h.sluzby_volane("valve.open_valve", "valve.close_valve", "switch.turn_off", "switch.turn_on")
