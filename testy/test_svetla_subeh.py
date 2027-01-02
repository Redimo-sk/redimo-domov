"""Keď medzi dvoma povelmi príde nové želanie, ručný zásah alebo poplach."""
from types import SimpleNamespace

import pytest

from testy import pomoc_moduly as p, test_ha_straz as hlas, test_modul_svetla_povely as sp


def test_priamy_povel_ani_ponuka_neobidu_plyn(monkeypatch):
    async def skuska(ha, domov, modul):
        lampa, plyn = "light.vzor_a", "binary_sensor.vzor_plyn"
        ha.pridaj(plyn, "Plyn", trieda="gas")
        assert ha.pytaj(lampa)
        ha.stav(plyn, "on")
        assert not ha.pytaj(lampa)
        vstup = SimpleNamespace(tool_args={"action": "light.turn_on", "target": {"entity_id": lampa}})
        with pytest.raises(hlas.HomeAssistantError):
            await modul.straz.CallActionTool().async_call(ha, vstup, SimpleNamespace(assistant="conversation"))
        ha.stav("sensor.redimo_domov_dohlad", "1", poplachy={plyn: {"druh": "plyn"}})
        ha.stav(plyn, "unavailable")
        assert not ha.pytaj(lampa)
        ha.stav(plyn, "off")
        ha.stav("sensor.redimo_domov_dohlad", "2", poplachy={})
        assert ha.pytaj(lampa)

    hlas.beh(monkeypatch, skuska)


def test_pri_plyne_hlas_ani_ai_nespinaju_nic_okrem_citania(monkeypatch):
    """Výhrada: pri plyne ostal hlasu a AI ventilátor, klimatizácia, prehrávač, pomocník či tlačidlo relé."""
    async def skuska(ha, domov, modul):
        plyn = "binary_sensor.vzor_plyn"
        spinace = ("fan.vzor_kuchyna", "climate.vzor_klima", "media_player.vzor_radio", "input_boolean.vzor_rezim",
                   "button.vzor_rele", "humidifier.vzor_zvlhcovac", "vacuum.vzor_vysavac")
        citanie = ("sensor.vzor_teplota", "weather.vzor_domov")
        ha.pridaj(plyn, "Plyn", trieda="gas")
        for eid in spinace + citanie:
            ha.pridaj(eid, eid.partition(".")[2], "off")
        pred = {eid: ha.pytaj(eid) for eid in spinace + citanie}
        ha.stav(plyn, "on")
        assert not any(ha.pytaj(eid) for eid in spinace)
        assert {eid: ha.pytaj(eid) for eid in citanie} == {eid: pred[eid] for eid in citanie}
        for akcia, ciel in (("fan.turn_on", "fan.vzor_kuchyna"), ("button.press", "button.vzor_rele"),
                            ("input_boolean.turn_on", "input_boolean.vzor_rezim")):
            vstup = SimpleNamespace(tool_args={"action": akcia, "target": {"entity_id": ciel}})
            with pytest.raises(hlas.HomeAssistantError):
                await modul.straz.CallActionTool().async_call(ha, vstup, SimpleNamespace(assistant="conversation"))
        ha.stav(plyn, "off")
        assert {eid: ha.pytaj(eid) for eid in spinace + citanie} == pred

    hlas.beh(monkeypatch, skuska)


def test_zastarane_dorucenie_neprepise_novsi_povel():
    d = sp.dom({sp.STROP: sp.svetlo("unavailable")})
    d.povedz(sp.FARBA, izba="spalna", farba="modra")
    stare = d.states["sensor.redimo_domov_svetla_zelania"].attributes["zelania"][sp.STROP]
    d.povedz(sp.FARBA, izba="spalna", farba="zelena", hodnota=55)
    d.zmen(sp.STROP, "on", brightness=3)
    d.spusti("redimo_domov_svetla_nastav", svetlo=sp.STROP, povel="farba", hodnota="modra", doruc=stare)
    assert d.states[sp.STROP].attributes["hs_color"] == [120, 100] and sp.jas(d) == 55
    assert len(d.sluzby_volane("light.turn_on")) == 1


def test_stmievanie_rusi_cakanie_na_odtien():
    d = sp.dom({sp.STROP: sp.svetlo("on", brightness=255, color_mode="color_temp", color_temp_kelvin=4000),
                sp.LAMPA: sp.svetlo("unavailable")})
    d.povedz(sp.FARBA, izba="spalna", farba="teplejsie")
    assert sp.LAMPA in d.states["sensor.redimo_domov_svetla_zelania"].attributes["zelania"]
    d.povedz(sp.POMALY, izba="spalna", minuty=1)
    d.zmen(sp.LAMPA, "on", color_temp_kelvin=4000)
    d.cakaj(60)
    assert d.states(sp.STROP) == "off" and d.states[sp.LAMPA].attributes["color_temp_kelvin"] == 4000


def test_rucna_farba_plati_aj_po_dalsej_zmene_jasu():
    d = sp.dom({sp.STROP: sp.svetlo("on", brightness=60, color_temp_kelvin=3100), "sun.sun": "above_horizon"},
               {"svetla.podla_dna": (sp.STROP,)})
    d.zmen("input_boolean.redimo_domov_svetla_podla_dna", "on")
    pred = d.states[sp.STROP]
    d.stavy[sp.STROP]["ucet"] = "vzor"
    d.zmen(sp.STROP, "on", color_temp_kelvin=3500)
    # Virtuálny dom nespúšťa stavový spúšťač pri samotnej zmene atribútu.
    a = next(a for a in d.automatizacie if a["id"] == "redimo_domov_svetla_rucna_farba")
    d._spust_automatizaciu(a, a["triggers"][0], {"entity_id": sp.STROP, "from_state": pred, "to_state": d.states[sp.STROP]})
    d.cakaj()
    d.stavy[sp.STROP]["ucet"] = None
    d.zmen(sp.STROP, "on", brightness=90)
    d.cakaj(300)
    assert d.states[sp.STROP].attributes["color_temp_kelvin"] == 3500
    d.zmen(sp.STROP, "off")
    d.zmen(sp.STROP, "on")
    d.cakaj(300)
    assert d.states[sp.STROP].attributes["color_temp_kelvin"] == 4000


def test_kratky_povel_z_inej_izby_patri_kureniu_a_navrat_nic_nezmeni():
    d = sp.dom(moduly=("hlas", "svetla", "kurenie"))
    d.povedz(sp.FARBA, farba="tepla", izba="spalna", preferred_area_id="vzor_spalna")
    veta = d.povedz(sp.FARBA, farba="teplejsie", kratko="ano", preferred_area_id="vzor_kuchyna")
    assert "termostat" in veta
    assert "Neviem" in d.povedz(sp.FARBA, povel="spat", preferred_area_id="vzor_kuchyna")
    assert d.states(sp.STROP) == "on"


def test_vety_pre_jas_farbu_a_minuty_maju_povodne_aj_nove_tvary():
    vety = p.vypln(p.vzor(), "svetla")[1]
    farby = vety["lists"]["redimo_domov_svetla_farba"]["values"]
    assert {"in": "modr(ú|é|á|o)", "out": "modra"} in farby
    minuty = vety["lists"]["redimo_domov_svetla_minuty"]["values"]
    assert {"in": "dvadsať", "out": 20} in minuty and {"in": "stodvadsať", "out": 120} in minuty
    assert vety["lists"]["redimo_domov_svetla_dlzka"]["wildcard"]
    assert "rozsvieťte" in vety["expansion_rules"]["redimo_domov_svetla_rozsviet"]
