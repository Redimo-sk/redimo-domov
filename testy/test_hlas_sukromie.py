"""Núdzové vety, súkromie a odklady s dvoma jednotkami a virtuálnymi hodinami."""
import asyncio
from datetime import timedelta
from types import SimpleNamespace as Udaje

import pytest

from rd import suhlasy
from testy import pomoc_ha as ph
from testy.pomoc_moduly import TERAZ, uprav, vzor
from testy.test_ha_pocuvanie import Izba, JEDNOTKA, Odpoved, skus, zamery
from testy.test_ha_pravda import ZAMER_HA, Zamer, Odpoved as Vysledok
from testy.test_ha_straz import beh, nastavenie
from testy.test_moduly_hlas_svetla import hlasny, napisane, zaznelo

DRUHA = "assist_satellite.vzor_kuchyna"
HOSTIA = "input_boolean.redimo_domov_hostia"
POVEDZ = "redimo_domov_povedz"
FILM = "media_player.vzor_film"
HOVOR = "sensor.vzor_hovor"
PRACA = "input_boolean.redimo_domov_praca"
PRACKA = "Práčka je hotová."


def test_nudza_ma_prednost_bez_oslovenia_aj_bez_modulu(monkeypatch):
    async def praca(ha, izba):
        for e in (HOSTIA, PRACA, "input_boolean.redimo_domov_ticho"):
            ha.stav(e, "on")
        for text in ("pomoc", "pomôžte mi", "potrebujem pomoc", "horí!", "Spadla som, zapni svetlo", "dedko nedýcha",
                     "babke je zle", "odpadol mi syn", "Zavolajte hasičov", "dusím sa", "cítim plyn, zapni ventilátor"):
            for po_ai in (True, False):
                rec = await izba.veta(text, po_ai)
                assert "stodvanásť" in rec and "nikomu nevolám" in rec and "oslovte" in rec
        assert ha.k_zamerom == ha.k_ai == []
        assert [d for e, d in ha.vyslane if e == "redimo_domov_nudza"] == [{}]
        for text in ("pomôž mi zapnúť svetlo", "v správach hovorili o polícii", "horí svetlo v kuchyni",
                     "stále to nesvieti, zapni aj lampu", "ticho a zapni svetlo", "zapni lampu a zhasni v kuchyni"):
            await izba.veta(text)
            assert ha.k_ai[-1][0] == text
    skus(monkeypatch, praca, volba=None, zmeny=zamery([]))


def test_dve_jednotky_a_vycitka_iba_v_povodnej_izbe(monkeypatch):
    dane = nastavenie()
    for m, jednotka in zip(dane["miestnosti"].values(), (JEDNOTKA, DRUHA)):
        m["satelit"] = jednotka
    volania = []

    async def rozhovor(hass, text, conversation_id, context, language=None, agent_id=None, device_id=None, satellite_id=None,
                       extra_system_prompt=None):
        volania.append((satellite_id, text))
        if text == "zapni lampu":
            await hass.data["intent"]["HassTurnOn"].async_handle_states(
                Udaje(slots={}, create_response=Vysledok), Udaje(states=[hass.states.get("light.vzor_a")]), None)
        odpoved = Odpoved()
        odpoved.async_set_speech("Hotovo." if text == "zapni lampu" else "Kontrola u lekára.")
        return ph.Vysledok(odpoved)

    async def praca(ha, domov, modul):
        for oblast, m in dane["miestnosti"].items():
            ha.pridaj(m["satelit"], "Jednotka", "idle", oblast=oblast)
        ha.data["intent"] = {"HassTurnOn": Zamer(ha, "HassTurnOn", lambda e: ha.stav(e, "on"))}
        domov.pravda.nasad()
        izba = Izba(ha)
        assert await izba.veta("zapni lampu") == "Hotovo."
        assert await izba.veta("Zapni lampu!", satelit=DRUHA) == ""
        assert await izba.veta("horí", satelit=DRUHA) and len(volania) == 1
        ha.stav("light.vzor_a", "off")
        assert "nereaguje" in await izba.veta("stále to nesvieti")
        assert "Neviem" in await izba.veta("nefunguje to", satelit=DRUHA)
        ha.stav("light.vzor_a", "on")
        assert "hlási" in await izba.veta("stále nesvieti")
        ha.cas += 601
        assert "Neviem" in await izba.veta("nefunguje to")
        assert len(volania) == 1
        assert await izba.veta("zapni lampu", satelit=DRUHA) == "Hotovo."
        ha.stav(HOSTIA, "on")
        assert "telefónu" in await izba.veta("čo ma čaká")
        ha.stav(HOSTIA, "off")
        assert "telefónu" in await izba.veta("aký darček")
        assert "telefónu" in await izba.veta("moje úlohy")
        assert "lekára" in await izba.veta("čo ma čaká", satelit=None)

    beh(monkeypatch, praca, dane=dane, zmeny={
        "helpers__intent": {**ZAMER_HA, "IntentResponse": Odpoved},
        "components__conversation": {**ph._moduly()["homeassistant.components.conversation"], "async_converse": rozhovor}})


def test_hlasnejsia_jednotka_a_zaloha_pri_chybe(monkeypatch):
    async def praca(ha, domov, modul):
        r = modul.pocuvanie.Rozhodca(ha.loop.time)
        poradie = []

        async def skuska(meno, chyba=False):
            poradie.append(meno)
            if chyba:
                raise ValueError
            return "Hotovo"

        r.zobudena("a", 1)
        ha.cas += 0.5
        r.zobudena("b", 2)
        assert await asyncio.gather(r.odovzdaj("a", "zapni", lambda: skuska("a")),
                                    r.odovzdaj("b", "zapni svetlo", lambda: skuska("b"))) == ["", "Hotovo"]
        assert poradie == ["b"]
        ha.cas += 3
        with pytest.raises(ValueError):
            await r.odovzdaj("a", "vypni", lambda: skuska("a", True))
        assert await r.odovzdaj("b", "vypni", lambda: skuska("b")) == "Hotovo"
        assert poradie == ["b", "a", "b"]
    beh(monkeypatch, praca)


def test_hostia_a_sukromne_hlasenia():
    h = hlasny(teraz=TERAZ.replace(hour=3, minute=59, second=55))
    h.povedz("RedimoDomovHlasHostiaZapni")
    assert h.states(HOSTIA) == "on"
    h.cakaj(6)
    assert h.states(HOSTIA) == "off"
    h = hlasny()
    h.povedz("RedimoDomovHlasHostiaZapni")
    for veta in ("Úloha na dnes.", "Plány na víkend.", "Vyšetrenie u lekára."):
        assert h.spusti(POVEDZ, text=veta)["napisane"] and napisane(h)[-1] == veta
    assert h.spusti(POVEDZ, text="Zajtra o desiatej.", sukromne=True)["napisane"]
    assert not zaznelo(h)
    assert h.spusti(POVEDZ, text="Pozor, uniká plyn.", sukromne=True, naliehave=True)["povedane"]
    h.povedz("RedimoDomovHlasHostiaVypni")
    assert h.spusti(POVEDZ, text="Darček je bicykel.")["napisane"] and "bicykel" not in napisane(h)[-1]
    assert h.spusti(POVEDZ, text="Plány na víkend.")["povedane"]


def test_upozornenie_iba_po_suhlase():
    tel = "notify.vzor_blizky"
    for ano in (False, True):
        profil = uprav(vzor(), roly={"nudza.upozornit": tel}, suhlasy={"nudza_blizki": ano})
        h = hlasny(profil)
        h._udalost("redimo_domov_nudza", {})
        h.cakaj(1)
        assert bool(h.sluzby_volane(tel)) == ano
    assert {"nudza_blizki", "odklad_hovor"} <= suhlasy.otazky().keys()


@pytest.mark.parametrize("stav,vek,caka", [("playing", 0, True), ("on", 0, True), ("paused", 901, True),
                                           ("paused", 900, False), ("off", 901, False)])
def test_film_a_stary_stav(stav, vek, caka):
    h = hlasny(uprav(vzor(), roly={"media.film": FILM}))
    h.zmen(FILM, stav)
    h.teraz += timedelta(seconds=vek)
    h.odpovede["redimo_domov.odloz_hlasenie"] = lambda *_: {"ok": True}
    assert h.spusti(POVEDZ, text=PRACKA).get("odlozene", False) == caka
    assert bool(zaznelo(h)) != caka


def test_telefonat_potrebuje_oba_suhlasy_a_ma_koniec():
    profil = vzor()
    osoba = profil.osoby[0].id
    for ano, zapnuty, vek, caka in ((False, True, 0, False), (True, False, 0, False), (True, True, 0, True),
                                    (True, True, 7200, False)):
        h = hlasny(uprav(profil, roly={"hovor." + osoba: HOVOR}, suhlasy={"odklad_hovor": ano}))
        h.zmen(HOVOR, "offhook")
        if zapnuty:
            h.zmen("input_boolean.redimo_domov_hovor_" + osoba, "on")
        h.teraz += timedelta(seconds=vek)
        assert (h.sablona("{% from 'redimo_domov.jinja' import nerusit %}{{ nerusit() == 'true' }}", {})) == caka


def test_praca_neodlozi_surne_a_po_lehote_len_pise():
    h = hlasny(teraz=TERAZ.replace(hour=21, minute=55))
    h.zmen(PRACA, "on")
    rad = []
    h.odpovede["redimo_domov.odloz_hlasenie"] = lambda d, e, data: rad.append(data) or {"ok": True}
    assert h.spusti(POVEDZ, text=PRACKA)["napisane"]
    assert h.spusti(POVEDZ, text="Prehľad", suhrn=True)["odlozene"]
    assert rad[0]["do"] == TERAZ.replace(hour=22, minute=45, second=0, microsecond=0).timestamp()
    assert h.spusti(POVEDZ, text="Prehľad", lehota=rad[0]["do"])["odlozene"] and len(rad) == 1
    assert h.spusti(POVEDZ, text="Minútka.", bez_odkladu=True)["povedane"]
    assert h.spusti(POVEDZ, text="Dym.", naliehave=True)["povedane"]
    h.zmen(PRACA, "off")
    assert h.spusti(POVEDZ, text="Prehľad", lehota=rad[0]["do"])["povedane"]
    assert h.spusti(POVEDZ, text=PRACKA, lehota=TERAZ.timestamp())["napisane"]
    h = hlasny()
    h.zmen(PRACA, "on")
    h.odpovede["redimo_domov.odloz_hlasenie"] = lambda *_: {"ok": False}
    assert h.spusti(POVEDZ, text=PRACKA)["napisane"]
    h.teraz = TERAZ + timedelta(hours=8)
    h.zmen("input_datetime.redimo_domov_noc_do", "00:00:00")
    assert h.spusti(POVEDZ, text=PRACKA)["povedane"]


def test_sukromny_rad_prezije_restart_a_odoberie_len_dorucenu_spravu(monkeypatch):
    from importlib import import_module

    sklad = {}
    class Sklad:
        def __init__(self, hass, verzia, kluc, private):
            assert private

        async def async_load(self):
            return dict(sklad)

        async def async_save(self, data):
            sklad.clear()
            sklad.update(data)

    async def praca():
        jadro = ph._moduly()["homeassistant.core"]
        m = ph.integracia(monkeypatch, helpers__storage={"Store": Sklad},
                          core={**jadro, "SupportsResponse": Udaje(ONLY="only", OPTIONAL="optional")})
        hlasenia = import_module(m.__name__ + ".hlasenia")
        monkeypatch.setattr(hlasenia, "time", Udaje(time=lambda: 100))
        ha = ph.Hass()
        await hlasenia.spusti(ha)
        uloz = ha.sluzby["redimo_domov.odloz_hlasenie"]
        for veta, do, ucet, ok in (("x", 90, None, False), ("x", 120, "cudzi", False), ("x" * 4001, 200, None, False),
                                   ("prvá", 300, None, True), ("druhá", 400, None, True)):
            assert await uloz(Udaje(context=Udaje(user_id=ucet), data={"text": veta, "do": do, "miestnost": "dom"})) == {"ok": ok}
        assert len(sklad) == 2

        async def posli(domena, meno, data, **kw):
            assert (domena, meno) == ("script", POVEDZ)
            return {"povedane": data["text"] == "druhá"}

        po = ph.Hass()
        po.services.async_call = posli
        await hlasenia.spusti(po)
        await po.casovace.pop()[1](None)
        assert [x["text"] for x in sklad.values()] == ["prvá"]
    asyncio.run(praca())
