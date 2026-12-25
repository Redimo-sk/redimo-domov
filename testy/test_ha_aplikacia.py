"""Povely z aplikácie v Home Assistante: tá istá cesta, tie isté práva a ten istý strážca ako pri hlase.

Skutočná je integrácia aj podpísané listiny členov, falošný je Home Assistant z pomoc_ha.py. Čas je virtuálny.
"""
import asyncio
import sys
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

import test_ha_clenovia as tc
from testy import pomoc_ha as ph
from testy.test_ha_clenovia import BUDIK_EMY, LAMPA_EMY, schema  # noqa: F401 - schema je pre všetky skúšky
from testy.test_ha_straz import JANA, PETER, VCHOD, tukni, znacka, ziadosti_v_telefone

EMA, OBYVACKA = tc.EMA, "vzor_obyvacka"
POSLANA = "Posielam žiadosť do telefónu, potvrďte ju do minúty."


def prikazy(domov):
    """Príkazy aplikácie bez ohľadu na to, v akom poradí ich integrácia zaregistrovala medzi ostatnými."""
    return sys.modules[type(domov.aplikacia).__module__].PRIKAZY


class Povely:
    """Spojenie stroja mozog a jeho otázky, tak ako prídu cez WebSocket."""

    def __init__(self, ha, domov, mozog, ucet=JANA):
        self.ha, self.domov, self.mozog, self.user, self.von, self.chyby = ha, domov, mozog, SimpleNamespace(id=ucet), [], []
        self.zoznam, self._povel, self._rozhovor = prikazy(domov)

        async def spi(sekundy):
            await asyncio.sleep(0)                      # nech sa dostane na rad aj povel, na ktorý sa čaká
            ha.casuj(sekundy)
        domov.aplikacia._spi = spi

    def send_result(self, _id, vysledok):
        self.von.append(vysledok)

    def send_error(self, _id, kod, _text):
        self.chyby.append(kod)

    async def zariadenia(self):
        await self.zoznam(self.ha, self, {"id": 1})
        return self.von.pop()["zariadenia"]

    async def povel(self, kto, eid, akcia, hodnota=None):
        """(podarilo sa, veta)"""
        m = {"id": 2, "osoba": kto and self.mozog.clen(kto), "entita": eid, "akcia": akcia}
        await self._povel(self.ha, self, m if hodnota is None else {**m, "hodnota": hodnota})
        v = self.von.pop()
        return v["ok"], v["veta"]

    async def rozhovor(self, kto, text, konverzacia=None):
        await self._rozhovor(self.ha, self, {"id": 3, "osoba": self.mozog.clen(kto), "text": text, "konverzacia": konverzacia})
        return self.von.pop()


def beh(monkeypatch, praca, skripty=None, zmeny=None):
    """praca(ha, povely). `skripty` {meno: funkcia(údaje)} sú skripty modulov, ktoré v dome sú."""
    ha, skripty = tc.dom(), skripty or {}
    ha.register[VCHOD].polia["area_id"] = OBYVACKA
    ha.pridaj("climate.vzor_a", "Kúrenie obývačka", "heat", oblast=OBYVACKA, max_temp=30, temperature_unit="°C", temperature=20)
    povodne = ha.services.async_call

    async def volaj(domena, sluzba, data, blocking=False, context=None, return_response=False):
        if domena == "script" and sluzba in skripty:
            ha.volania.append(("script." + sluzba, data, context.user_id))
            return skripty[sluzba](data)
        return await povodne(domena, sluzba, data, blocking=blocking, context=context, return_response=return_response)
    ha.services.async_call = volaj
    ha.services.has_service = lambda d, s: d != "script" or s in skripty or s == "redimo_domov_povedz"

    async def cele(h, domov, mozog):
        await praca(h, Povely(h, domov, mozog))
    tc.beh(monkeypatch, cele, ha=ha, zmeny=zmeny)


async def zmen(p, druh, profil, **polia):
    """Zmena člena potvrdená Janou, ktorú Home Assistant už pozná."""
    jana = p.mozog.clen("jana")
    clen = {"od": None, "do": None, "prava": {}, **polia} if polia else {}
    p.mozog.k.potvrd(p.mozog.k.navrhni(jana, druh, {"osoba": p.mozog.clen(profil), **clen})["id"], jana, "cislo-telefon-jana")
    await p.mozog.tik()


def test_prikazy_su_len_pre_stroj_mozog(monkeypatch):
    async def skuska(ha, p):
        cudzi = Povely(ha, p.domov, p.mozog, ucet=PETER)
        for prikaz in prikazy(p.domov):
            await prikaz(ha, cudzi, {"id": 9, "osoba": p.mozog.clen("jana"), "entita": VCHOD, "akcia": "zamkni", "text": "Ahoj"})
        assert cudzi.chyby == ["not_allowed"] * 3 and cudzi.von == [] and ha.volania == []
    beh(monkeypatch, skuska)


def test_zoznam_hovori_co_smie_hlas_a_o_co_sa_da_poziadat(monkeypatch):
    async def skuska(ha, p):
        ha.pridaj("light.vzor_skryta", "Skrytá", oblast=OBYVACKA)
        ha.register["light.vzor_skryta"].polia["hidden_by"] = "user"
        ha.pridaj("switch.vzor_neponuknuta", "Čerpadlo", ponuka=False)
        ha.pridaj("sensor.vzor_teplota", "Teplomer", "21", oblast=OBYVACKA, trieda="temperature")
        ha.pridaj("sensor.vzor_vykon", "Výkon", "5", trieda="power")
        ha.pridaj("binary_sensor.vzor_dym", "Dym", oblast="vzor_detska", trieda="smoke")
        ha.pridaj("binary_sensor.vzor_pohyb", "Pohyb", trieda="motion")
        for meno, trieda in (("okno", "window"), ("dvere", "door"), ("vrata", "garage_door"), ("otvor", "opening")):
            ha.pridaj(f"binary_sensor.vzor_{meno}", meno, oblast="vzor_detska", trieda=trieda)
        z = await p.zariadenia()
        assert z[LAMPA_EMY] == {"nazov": "Lampa Ema", "izba": "detska", "citlive": False, "hlas": True, "ziadosti": []}
        assert z[VCHOD] == {"nazov": "Predné dvere", "izba": "obyvacka", "citlive": True, "hlas": False,
                            "ziadosti": ["odomkni", "zamkni"]}
        assert z["cover.vzor_garaz"]["ziadosti"] == []                          # vlastník povolil len zámky
        assert z["camera.vzor_ema"]["citlive"] and not z["switch.vzor_neponuknuta"]["hlas"] and "sensor.vzor_teplota" in z
        assert z["binary_sensor.vzor_dym"]["izba"] == "detska"
        assert {f"binary_sensor.vzor_{m}" for m in ("okno", "dvere", "vrata", "otvor")} <= set(z)      # na stene je, čo je otvorené
        assert not {"light.vzor_skryta", "sensor.vzor_vykon", "binary_sensor.vzor_pohyb"} & set(z)
        ha.stav(VCHOD, "unlocked")
        assert (await p.zariadenia())[VCHOD]["ziadosti"] == ["odomkni", "zamkni"]       # ponuka nezávisí od dnešného stavu
    beh(monkeypatch, skuska)


def test_povel_ide_s_pravami_a_uctom_cloveka(monkeypatch):
    async def skuska(ha, p):
        await zmen(p, "uprav", "ema", uloha="dieta", miestnosti=["detska"])
        ha.volania.clear()
        assert await p.povel("ema", LAMPA_EMY, "zapni") == (True, "Hotovo.")
        assert ha.volania == [("light.turn_on", LAMPA_EMY, EMA)] and ha.stavy[LAMPA_EMY].state == "on"
        nesmie = "Na toto v tejto domácnosti nemáte právo. Požiadajte jej správcu."
        for eid, akcia, hodnota in (("light.vzor_a", "zapni", None), (VCHOD, "zamkni", None), ("lock.vzor_ema", "zamkni", None),
                                    ("climate.vzor_ema", "teplota", 21)):
            assert await p.povel("ema", eid, akcia, hodnota) == (False, nesmie)
        await zmen(p, "pozastav", "peter")
        assert await p.povel("peter", "light.vzor_a", "zapni") == (False, nesmie)
        assert len(ha.volania) == 1
        assert (await p.povel("jana", "light.vzor_a", "zapni"))[0] and ha.volania[-1][2] == JANA
    beh(monkeypatch, skuska)


def test_spolocny_tablet_ovlada_len_bezne(monkeypatch):
    async def skuska(ha, p):
        ha.pridaj("input_boolean.redimo_domov_ticho", "Tichý režim", ponuka=False)
        assert await p.povel(None, "light.vzor_a", "zapni") == (True, "Hotovo.")
        assert ha.volania == [("light.turn_on", "light.vzor_a", None)]
        for eid, akcia, hodnota in ((VCHOD, "zamkni", None), (VCHOD, "odomkni", None), ("climate.vzor_a", "teplota", 21),
                                    ("input_boolean.redimo_domov_ticho", "zapni", None), ("detska", "budik_zrus", None),
                                    ("", "polej", None)):
            ok, veta = await p.povel(None, eid, akcia, hodnota)
            assert not ok and "zo spoločného tabletu nejde" in veta
        assert len(ha.volania) == 1 and ziadosti_v_telefone(ha) == []
        assert (await p.povel("jana", "input_boolean.redimo_domov_ticho", "zapni"))[0]
    beh(monkeypatch, skuska)


def test_povel_ktory_zariadenie_nesplnilo(monkeypatch):
    async def skuska(ha, p):
        async def nic(*a, **k):
            return None
        poslusne, ha.services.async_call = ha.services.async_call, nic
        pred = ha.cas
        assert await p.povel("jana", "light.vzor_a", "zapni") == (False, "Lampa nereaguje.")
        assert 3 < ha.cas - pred < 6                                            # chvíľu počká, ale nie donekonečna
        teplota = (False, "Kúrenie obývačka má nastavenú teplotu 20 °C, nie 22 °C.")
        assert await p.povel("jana", "climate.vzor_a", "teplota", 22) == teplota
        ha.services.async_call = poslusne
        ha.pokazene.add(("light", "turn_on"))
        pred = ha.cas
        assert await p.povel("jana", "light.vzor_a", "zapni") == (False, "Lampa povel neprijíma.") and ha.cas - pred < 1
        ha.stav("light.vzor_a", "unavailable")
        n = len(ha.volania)
        assert await p.povel("jana", "light.vzor_a", "vypni") == (False, "Lampa nereaguje.") and len(ha.volania) == n
    beh(monkeypatch, skuska)


def test_roleta_sa_zastavi_a_nastavi_na_polohu(monkeypatch):
    async def skuska(ha, p):
        roleta, poslane, stoji = "cover.vzor_roleta", [], []
        ha.pridaj(roleta, "Roleta", "closing", oblast=OBYVACKA, trieda="shutter", current_position=80, supported_features=15)

        async def volaj(domena, sluzba, data, blocking=False, context=None, return_response=False):
            poslane.append((f"{domena}.{sluzba}", {k: v for k, v in data.items() if k != "entity_id"}, context.user_id))
            if not stoji:
                ha.stav(roleta, "open", current_position=data.get("position", 60))
        ha.services.async_call = volaj
        assert await p.povel("jana", roleta, "zastav") == (True, "Hotovo.")
        assert await p.povel(None, roleta, "poloha", 40) == (True, "Hotovo.")
        assert poslane == [("cover.stop_cover", {}, JANA), ("cover.set_cover_position", {"position": 40}, None)]
        stoji.append(True)                                                      # motor sa pokazil
        assert await p.povel("jana", roleta, "poloha", 90) == (False, "Roleta zatiaľ nehlási pohyb.")
        ha.stav(roleta, "closing", current_position=30)
        ok, veta = await p.povel("jana", roleta, "zastav")
        assert not ok and veta.startswith("Roleta") and len(poslane) == 4
        assert not (await p.povel("jana", roleta, "poloha"))[0] and not (await p.povel("jana", VCHOD, "zastav"))[0]
        assert len(poslane) == 4
    beh(monkeypatch, skuska)


def test_citlivy_povel_caka_na_potvrdenie_v_telefone(monkeypatch):
    async def skuska(ha, p):
        assert await p.povel("peter", VCHOD, "odomkni") == (True, POSLANA)
        assert ha.volania == [] and ha.stavy[VCHOD].state == "locked"
        assert ziadosti_v_telefone(ha)[-1]["text"].startswith("Odkiaľ prišla žiadosť: aplikácia, Peter")
        await tukni(ha, znacka(ha))                                             # Jana potvrdí v telefóne
        assert ha.volania == [("lock.unlock", VCHOD, JANA)] and ha.stavy[VCHOD].state == "unlocked"
        ok, veta = await p.povel("peter", VCHOD, "zamkni")                      # zamknúť smie hneď, tak ako hlasom
        assert (ok, veta) == (True, "Predné dvere: zamknuté.") and ha.stavy[VCHOD].state == "locked"
        await ha.dokonci()
        zaznam = p.domov.vybavenie.zaznamy[-1]
        assert (zaznam["odkial"], zaznam["vysledok"]) == ("aplikácia, Peter", "Predné dvere: zamknuté.")
        for eid, akcia in (("cover.vzor_garaz", "otvor"), (VCHOD, "zapni")):
            assert await p.povel("jana", eid, akcia) == (
                False, "Toto hlasom neovládam. Povoliť to môže správca v nastavení domácnosti.")
    beh(monkeypatch, skuska)


def test_co_nesmie_hlas_to_nesmie_ani_aplikacia(monkeypatch):
    async def skuska(ha, p):
        ha.pridaj("switch.vzor_neponuknuta", "Čerpadlo", ponuka=False)
        ha.pridaj("switch.vzor_kotol", "Bojler")
        ha.skript("script.vzor_vlastny", "Otvor dom", {"action": "lock.unlock", "target": {"entity_id": VCHOD}})
        for eid, akcia in (("switch.vzor_neponuknuta", "zapni"), ("switch.vzor_kotol", "zapni"),
                           ("script.vzor_vlastny", "spusti")):
            ok, veta = await p.povel("jana", eid, akcia)
            assert not ok and "neovládam" in veta, eid
        for eid, akcia in (("light.vzor_a", "odomkni"), ("light.vzor_a", "zmaz"), ("light.vzor_a", "jas"),
                           ("light.neexistuje", "zapni")):
            assert not (await p.povel("jana", eid, akcia))[0]
        assert ha.volania == []
        p.domov._straz_plati = lambda: False                                    # bez strážcu sa nerobí nič
        assert not (await p.povel("jana", "light.vzor_a", "zapni"))[0] and ha.volania == []
    beh(monkeypatch, skuska)


def test_moduly_dostanu_ten_isty_povel_ako_od_hlasu(monkeypatch):
    def pusti(udaje):
        povely.ha.stav("media_player.vzor_radio", "playing")
        return {"odpoved": "Púšťam Rádio Vzor v obývačke."}
    povely = SimpleNamespace(ha=None)
    skripty = {"redimo_domov_kurenie_nastav": lambda u: {"ok": True, "veta": f"V obývačke bude {u['teplota']}."},
               "redimo_domov_tv_povel": lambda u: {"ok": False, "veta": "Televízor nereaguje."},
               "redimo_domov_hudba_pusti": pusti,
               "redimo_domov_hudba_hlasitost": lambda u: {"odpoved": "Teraz hrám najviac na dvadsaťpäť."},
               "redimo_domov_budik_nastav": lambda u: {"ok": True, "veta": "Budík zazvoní zajtra."},
               "redimo_domov_budik_zrus": lambda u: None}

    async def skuska(ha, p):
        povely.ha = ha
        ha.pridaj("media_player.vzor_radio", "Rádio", "idle", oblast=OBYVACKA, supported_features=0x7FFFF, volume_level=0.2)
        ha.pridaj("media_player.vzor_tv", "Televízor", "off", oblast=OBYVACKA, trieda="tv", supported_features=0x7FFFF)
        assert await p.povel("jana", "climate.vzor_a", "teplota", 21.5) == (True, "V obývačke bude 21.5.")
        assert ha.volania[-1] == ("script.redimo_domov_kurenie_nastav", {"kde": OBYVACKA, "teplota": 21.5}, JANA)
        assert await p.povel("jana", "media_player.vzor_tv", "zapni") == (False, "Televízor nereaguje.")
        assert ha.volania[-1][1] == {"povel": "zapni", "miestnost": OBYVACKA}
        assert await p.povel("jana", "media_player.vzor_radio", "hudba_zapni") == (True, "Púšťam Rádio Vzor v obývačke.")
        assert ha.volania[-1][1] == {"miestnost": "obyvacka"}
        strop = (False, "Teraz hrám najviac na dvadsaťpäť.")            # nočný strop drží modul aj pri povele z aplikácie
        assert await p.povel("jana", "media_player.vzor_radio", "hudba_hlasitost", 60) == strop
        assert ha.volania[-1][1] == {"miestnost": "obyvacka", "smer": "presne", "uroven": 60}
        cas = {"cas": "06:30", "opakovanie": "raz"}
        assert await p.povel("jana", "obyvacka", "budik_nastav", cas) == (True, "Budík zazvoní zajtra.")
        assert ha.volania[-1][1] == {**cas, "miestnost": "obyvacka"}
        assert (await p.povel("jana", "obyvacka", "budik_zrus", {"budik": "obyvacka_druhy"}))[0]
        assert ha.volania[-1][1] == {"miestnost": "obyvacka", "budik": "obyvacka_druhy"}
        await zmen(p, "uprav", "ema", uloha="dieta", miestnosti=["detska"])
        assert (await p.povel("ema", "detska", "budik_zrus"))[0] and not (await p.povel("ema", "obyvacka", "budik_zrus"))[0]
        assert not (await p.povel("ema", "", "budik_hlasitost", 90))[0]
    beh(monkeypatch, skuska, skripty)
    assert BUDIK_EMY.startswith("input_datetime.")


def test_nakup_meni_kto_ovlada_cely_dom_a_ide_cez_skript_modulu(monkeypatch):
    skripty = {"redimo_domov_nakup_pridaj": lambda u: {"ok": True, "veta": f"Zapísala som {u['veci']}."}}
    zoznam = "todo.redimo_domov_nakup_zoznam"

    async def skuska(ha, p):
        ha.pridaj(zoznam, "Nákup domácnosti", "1", ponuka=False)
        povodne = ha.services.async_call

        async def volaj(domena, sluzba, data, context=None, **ine):
            if domena != "todo":
                return await povodne(domena, sluzba, data, context=context, **ine)
            ha.volania.append((f"todo.{sluzba}", data, context.user_id))
        ha.services.async_call = volaj
        assert await p.povel("jana", zoznam, "nakup_pridaj", "mlieko") == (True, "Zapísala som mlieko.")
        assert ha.volania[-1] == ("script.redimo_domov_nakup_pridaj", {"veci": "mlieko"}, JANA)
        for kto, akcia, stav, ucet in ((None, "nakup_kupene", "completed", None), ("jana", "nakup_spat", "needs_action", JANA)):
            assert await p.povel(kto, zoznam, akcia, "u1") == (True, "Hotovo.")
            assert ha.volania[-1] == ("todo.update_item", {"entity_id": zoznam, "item": "u1", "status": stav}, ucet)
        await zmen(p, "uprav", "ema", uloha="dieta", miestnosti=["detska"])
        ha.volania.clear()
        for kto, akcia, hodnota in (("ema", "nakup_pridaj", "sladkosti"), ("jana", "nakup_zmaz", "u1"), ("jana", "turn_on", "x"),
                                    ("jana", "nakup_kupene", None), ("jana", "nakup_pridaj", {"veci": "x"})):
            assert not (await p.povel(kto, zoznam, akcia, hodnota))[0]
        assert ha.volania == []
    beh(monkeypatch, skuska, skripty)


def linka(odpoved, videne):
    """assist_pipeline: len to, čo integrácia používa. Vetu dostane s účtom toho, kto ju napísal."""
    class Beh:
        def __init__(self, session, intent_input, run):
            self.run, self.vstup = run, intent_input

        async def validate(self):
            videne.append((self.vstup, self.run["context"].user_id))

        async def execute(self):
            if odpoved is None:
                raise ph.HomeAssistantError("linka stojí")
            self.run["event_callback"](SimpleNamespace(type="intent-end", data={"intent_output": {"response": {
                "speech": {"plain": {"speech": odpoved}}}}}))

    @contextmanager
    def sedenie(hass, konverzacia, context=None):
        yield SimpleNamespace(conversation_id=konverzacia or "nova")
    return {"components__assist_pipeline": {},
            "components__assist_pipeline__models": {"PipelineEventType": SimpleNamespace(INTENT_END="intent-end"),
                                                    "PipelineStage": SimpleNamespace(INTENT="intent")},
            "components__assist_pipeline__pipeline": {
                "PipelineInput": Beh, "async_get_pipeline": lambda hass: "hlavna", "PipelineRun": lambda hass, **k: k},
            "helpers__chat_session": {"async_get_chat_session": sedenie}}


@pytest.mark.parametrize("odpoved, cakam", [
    ("Je osem.", {"ok": True, "veta": "Je osem.", "konverzacia": "nova"}),
    (None, {"ok": False, "veta": "Nepodarilo sa mi to urobiť. Skúste to, prosím, o chvíľu znova."})])
def test_rozhovor_ide_linkou_hlasu_a_len_pre_plny_pristup(monkeypatch, odpoved, cakam):
    videne = []

    async def skuska(ha, p):
        assert await p.rozhovor("jana", "Koľko je hodín?") == cakam and videne == [("Koľko je hodín?", JANA)]
        await zmen(p, "uprav", "ema", uloha="dieta", miestnosti=["detska"])
        await zmen(p, "uprav", "peter", uloha="dospely", miestnosti=None, prava={"kurenie": False})
        for kto in ("ema", "peter"):                                            # AI by urobila aj to, na čo právo nemajú
            assert not (await p.rozhovor(kto, "Zvýš teplotu."))["ok"]
        assert len(videne) == 1
    beh(monkeypatch, skuska, zmeny=linka(odpoved, videne))


def test_chyba_v_casti_pre_aplikaciu_nezastavi_strazcu(monkeypatch):
    """Nový Home Assistant, v ktorom chýba Context: aplikácia nejde, zámky ostávajú strážené."""
    async def skuska(ha, domov, mozog):
        assert domov.aplikacia is None and domov._straz_plati() and domov.vybavenie is not None
    core = {k: v for k, v in ph._moduly()["homeassistant.core"].items() if k != "Context"}
    tc.beh(monkeypatch, skuska, zmeny={"core": core})
