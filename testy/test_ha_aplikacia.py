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

sys.path.append(str(ph.ZDROJ))
from triedenie import NAJVIAC_MENA, ocisti_meno, vseobecne_meno, zobrazene_mena  # noqa: E402

EMA, OBYVACKA = tc.EMA, "vzor_obyvacka"
POSLANA = "Posielam žiadosť do telefónu, potvrďte ju do minúty."
VYROBCA, MODEL = "Zor" + "vex", "ZX" + "-4CH"                # vymyslený výrobok


TICHO = {"bez_hlasenia": True}
ZISTUJEM = "Zisťujem, ako to dopadlo. Výsledok uvidíte na obrazovke."


def modul(domov):
    return sys.modules[type(domov.aplikacia).__module__]


def prikazy(domov):
    """Príkazy aplikácie bez ohľadu na to, v akom poradí ich integrácia zaregistrovala medzi ostatnými."""
    return modul(domov).PRIKAZY


class Povely:
    """Spojenie stroja mozog a jeho otázky, tak ako prídu cez WebSocket."""

    def __init__(self, ha, domov, mozog, ucet=JANA):
        self.ha, self.domov, self.mozog, self.user, self.von, self.chyby = ha, domov, mozog, SimpleNamespace(id=ucet), [], []
        self.posledny = None                            # celá odpoveď na posledný povel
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
        v = self.posledny = self.von.pop()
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
        assert ha.volania[-1] == ("script.redimo_domov_kurenie_nastav", {"kde": OBYVACKA, "teplota": 21.5, **TICHO}, JANA)
        assert await p.povel("jana", "media_player.vzor_tv", "zapni") == (False, "Televízor nereaguje.")
        assert ha.volania[-1][1] == {"povel": "zapni", "miestnost": OBYVACKA, **TICHO}
        assert await p.povel("jana", "media_player.vzor_radio", "hudba_zapni") == (True, "Púšťam Rádio Vzor v obývačke.")
        assert ha.volania[-1][1] == {"miestnost": "obyvacka", **TICHO}
        strop = (False, "Teraz hrám najviac na dvadsaťpäť.")            # nočný strop drží modul aj pri povele z aplikácie
        assert await p.povel("jana", "media_player.vzor_radio", "hudba_hlasitost", 60) == strop
        assert ha.volania[-1][1] == {"miestnost": "obyvacka", "smer": "presne", "uroven": 60, **TICHO}
        assert p.posledny["vysledok"] == "nevykonane"
        cas = {"cas": "06:30", "opakovanie": "raz"}
        assert await p.povel("jana", "obyvacka", "budik_nastav", cas) == (True, "Budík zazvoní zajtra.")
        assert ha.volania[-1][1] == {**cas, "miestnost": "obyvacka", **TICHO}
        assert (await p.povel("jana", "obyvacka", "budik_zrus", {"budik": "obyvacka_druhy"}))[0]
        assert ha.volania[-1][1] == {"miestnost": "obyvacka", "budik": "obyvacka_druhy", **TICHO}
        await zmen(p, "uprav", "ema", uloha="dieta", miestnosti=["detska"])
        assert (await p.povel("ema", "detska", "budik_zrus"))[0] and not (await p.povel("ema", "obyvacka", "budik_zrus"))[0]
        assert not (await p.povel("ema", "", "budik_hlasitost", 90))[0]
    beh(monkeypatch, skuska, skripty)
    assert BUDIK_EMY.startswith("input_datetime.")


def test_odtien_svetla_ovladac_televizora_a_vyber_hudby(monkeypatch):
    lampa, tv, radio, poslane, dom = "light.vzor_farebna", "media_player.vzor_tv", "media_player.vzor_radio", [], SimpleNamespace()

    def pusti(udaje):
        dom.ha.stav(radio, "playing")
        return {"odpoved": "Púšťam Rádio Vzor v obývačke."}

    async def skuska(ha, p):
        dom.ha = ha
        ha.pridaj(lampa, "Farebná", "on", oblast=OBYVACKA, supported_color_modes=["color_temp", "hs"])
        ha.pridaj(tv, "Televízor", "on", oblast=OBYVACKA, trieda="tv", supported_features=4 | 8 | 2048, source_list=["HDMI 1", "Kino"])
        ha.pridaj(radio, "Rádio", "paused", oblast=OBYVACKA, supported_features=0x7FFFF)
        povodne = ha.services.async_call

        async def volaj(domena, sluzba, data, blocking=False, context=None, return_response=False):
            if domena not in ("light", "media_player"):
                return await povodne(domena, sluzba, data, blocking=blocking, context=context, return_response=return_response)
            poslane.append((f"{domena}.{sluzba}", {k: v for k, v in data.items() if k != "entity_id"}, context.user_id))
            if "color_temp_kelvin" in data:
                ha.stav(lampa, "on", color_mode="color_temp", color_temp_kelvin=data["color_temp_kelvin"])
            if "hs_color" in data:
                ha.stav(lampa, "on", color_mode="hs", hs_color=data["hs_color"])
        ha.services.async_call = volaj
        assert await p.povel("jana", lampa, "biela", 2700) == (True, "Hotovo.")
        assert await p.povel("jana", lampa, "farba", 235) == (True, "Hotovo.")
        assert await p.povel("jana", tv, "tv_stlmit") == (True, "Hotovo.")
        assert await p.povel(None, tv, "tv_zdroj", "Kino") == (True, "Hotovo.")
        assert poslane == [("light.turn_on", {"color_temp_kelvin": 2700}, JANA), ("light.turn_on", {"hs_color": [235, 100]}, JANA),
                           ("media_player.volume_mute", {"is_volume_muted": True}, JANA),
                           ("media_player.select_source", {"source": "Kino"}, None)]
        for eid, akcia, hodnota in ((tv, "tv_program_dalej", None), (tv, "tv_zdroj", "Netflix"), (lampa, "farba", 400),
                                    (lampa, "biela", "2700"), (radio, "hudba_pust", {"co": "video"})):
            assert not (await p.povel("jana", eid, akcia, hodnota))[0], akcia      # televízor to nevie alebo hodnota nedáva zmysel
        assert len(poslane) == 4
        vyber = {"co": "radio", "stanica": "Rádio Vzor"}
        assert await p.povel("jana", radio, "hudba_pust", vyber) == (True, "Púšťam Rádio Vzor v obývačke.")
        assert ha.volania[-1] == ("script.redimo_domov_hudba_pusti", {"miestnost": "obyvacka", **vyber, **TICHO}, JANA)
    beh(monkeypatch, skuska, {"redimo_domov_hudba_pusti": pusti})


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
        assert ha.volania[-1] == ("script.redimo_domov_nakup_pridaj", {"veci": "mlieko", **TICHO}, JANA)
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


def linka(odpoved, videne, kontexty=None, **navyse):
    """assist_pipeline: len to, čo integrácia používa. Vetu dostane s účtom toho, kto ju napísal. `navyse` sú ďalšie polia
    odpovede zámeru, napríklad response_type a data so zariadeniami, ktoré overila pravda.py."""
    class Beh:
        def __init__(self, session, intent_input, run):
            self.run, self.vstup = run, intent_input

        async def validate(self):
            videne.append((self.vstup, self.run["context"].user_id))
            if kontexty is not None:
                kontexty.append(self.run["context"])

        async def execute(self):
            if odpoved is None:
                raise ph.HomeAssistantError("linka stojí")
            self.run["event_callback"](SimpleNamespace(type="intent-end", data={"intent_output": {"response": {
                "speech": {"plain": {"speech": odpoved}}, **navyse}}}))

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
    ("Je osem.", {"ok": True, "veta": "Je osem.", "konverzacia": "nova", "vysledok": "odpoved"}),
    (None, {"ok": False, "veta": "Nepodarilo sa mi to urobiť. Skúste to, prosím, o chvíľu znova.", "vysledok": "nevykonane"})])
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


# --- mená vypínačov --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("meno, vyrobca", [
    ("Switch 1", ()), ("Socket 2", ()), ("Kanál 1", ()), ("Zásuvka 3", ()), ("Relé 2", ()), ("Spínač 4", ()), ("CH1", ()),
    ("Channel 2", ()), ("Výstup č. 3", ()), (f"{VYROBCA} {MODEL}", (VYROBCA, MODEL)), (f"{VYROBCA} 2", (VYROBCA, MODEL)),
    (f"{VYROBCA} {MODEL} Switch 1", (VYROBCA, MODEL)), (f"{MODEL.lower()}", (None, MODEL))])
def test_vseobecne_meno(meno, vyrobca):
    assert vseobecne_meno(meno, vyrobca)


@pytest.mark.parametrize("meno, vyrobca", [
    ("Lampa 1", ()), ("Kávovar", ()), ("Switch", ()), ("Kanál pre kávovar", ()), ("Brána 1", ()), ("Kotol 2", ()),
    ("Plyn 1", ()), (f"{VYROBCA} 1", ()), ("4", ()), ("", ()), (f"{VYROBCA} lampa 1", (VYROBCA, MODEL)),
    ("Garage Door Works 1", ("Garage Door Works",))])        # citlivé slovo v názve výrobku človek uvidí
def test_nevseobecne_meno(meno, vyrobca):
    assert not vseobecne_meno(meno, vyrobca)


def test_meno_od_cloveka_nie_je_nikdy_vseobecne():
    assert not vseobecne_meno("Switch 1", od_cloveka="Switch 1")
    kus = {"eid": "switch.a", "meno": "Switch 1", "od_cloveka": "Switch 1", "izba": "Kuchyňa"}
    assert zobrazene_mena([kus]) == {"switch.a": "Switch 1"}


def test_viac_kanalov_a_chybajuca_miestnost():
    kusy = [{"eid": f"switch.k{i}", "meno": f"Switch {i}", "izba": "Kuchyňa", "zariadenie": "z1"} for i in (1, 2)]
    kusy += [{"eid": "switch.m", "meno": VYROBCA, "vyrobca": (VYROBCA,), "izba": "Pracovňa", "zariadenie": "z2", "poradie": 3},
             {"eid": "switch.v", "meno": "Kanál 4", "izba": None}, {"eid": "switch.l", "meno": "Lampa 1", "izba": "Kuchyňa"}]
    assert zobrazene_mena(kusy) == {"switch.k1": "Kanál 1 – Kuchyňa", "switch.k2": "Kanál 2 – Kuchyňa",
                                    "switch.m": "Kanál 3 – Pracovňa", "switch.v": "Kanál 4", "switch.l": "Lampa 1"}


def test_kanal_nula_z_mena_nenahradi_poradie():
    kusy = [{"eid": f"switch.k{i}", "meno": f"Switch {i}", "izba": "Kuchyňa", "zariadenie": "z1", "poradie": i + 1}
            for i in (0, 1)]
    assert zobrazene_mena(kusy) == {"switch.k0": "Kanál 0 – Kuchyňa", "switch.k1": "Kanál 1 – Kuchyňa"}


def test_meno_od_domu_sa_na_dlazdici_nezhoduje_s_menom_od_cloveka():
    """Dlaždica vynechá názov miestnosti len na začiatku mena. Meno od domu ho má na konci, preto ostane celé a iné."""
    kusy = [{"eid": "switch.a", "meno": "Kanál 1", "od_cloveka": "Kanál 1", "izba": "Kuchyňa", "zariadenie": "z1"},
            {"eid": "switch.b", "meno": "Kuchyňa: kanál 1", "od_cloveka": "Kuchyňa: kanál 1", "izba": "Kuchyňa", "zariadenie": "z2"},
            {"eid": "switch.c", "meno": "Switch 1", "izba": "Kuchyňa", "zariadenie": "z3"}]
    assert zobrazene_mena(kusy) == {"switch.a": "Kanál 1", "switch.b": "Kuchyňa: kanál 1", "switch.c": "Kanál 1 – Kuchyňa"}


def test_neviditelne_meno_nahradi_dom():
    kus = {"eid": "light.a", "meno": "\u200d", "od_cloveka": "\u200d", "izba": None, "zariadenie": "z"}
    assert zobrazene_mena([kus]) == {"light.a": "zariadenie bez mena"}


def test_emoji_v_mene_od_cloveka_ostane_cele():
    rodina = "Svetlo \U0001F468\u200d\U0001F469\u200d\U0001F467"
    kus = {"eid": "light.a", "meno": rodina, "od_cloveka": rodina, "izba": None, "zariadenie": "z"}
    assert zobrazene_mena([kus]) == {"light.a": rodina}


def test_rovnake_mena_v_jednej_miestnosti_ostanu_rozlisitelne():
    dva = [{"eid": f"switch.{z}{i}", "meno": f"Switch {i}", "izba": izba, "zariadenie": z}
           for z, izba in (("a", "Kuchyňa"), ("b", "Kuchyňa"), ("c", None), ("d", None)) for i in (1, 2)]
    assert zobrazene_mena(dva) == {
        "switch.a1": "Vypínač 1, kanál 1 – Kuchyňa", "switch.a2": "Vypínač 1, kanál 2 – Kuchyňa",
        "switch.b1": "Vypínač 2, kanál 1 – Kuchyňa", "switch.b2": "Vypínač 2, kanál 2 – Kuchyňa",
        "switch.c1": "Vypínač 1, kanál 1", "switch.c2": "Vypínač 1, kanál 2", "switch.d1": "Vypínač 2, kanál 1",
        "switch.d2": "Vypínač 2, kanál 2"}
    jedno = [{"eid": "switch.x", "meno": "Switch 1", "zariadenie": "z"}, {"eid": "switch.y", "meno": "Relay 1", "zariadenie": "z"},
             {"eid": "switch.h", "meno": "Kanál 1 – Kuchyňa", "od_cloveka": "Kanál 1 – Kuchyňa", "izba": "Kuchyňa"},
             {"eid": "switch.k", "meno": "Socket 1", "izba": "Kuchyňa", "zariadenie": "z3"}]
    mena = zobrazene_mena(jedno)
    assert mena == {"switch.x": "Kanál 1", "switch.y": "Kanál 1 (2)", "switch.h": "Kanál 1 – Kuchyňa",
                    "switch.k": "Kanál 1 – Kuchyňa (2)"}


def test_meno_z_cudzieho_zariadenia_je_len_udaj_a_skracuje_sa_len_meno_od_domu():
    dlhe = "Lampa  pri okne " + "x" * 100
    assert ocisti_meno("Lampa‮\x07  pri​ okne\n" + "x" * 100) == dlhe and dlhe.isprintable()
    od_cloveka = {"eid": "switch.b", "meno": "Switch  1", "od_cloveka": "Switch  1"}
    assert zobrazene_mena([{"eid": "switch.a", "meno": dlhe}, od_cloveka]) == {
        "switch.a": dlhe, "switch.b": "Switch  1"}               # bežné meno ani meno od človeka sa nemení
    dlha = zobrazene_mena([{"eid": "switch.a", "meno": "Switch 1", "izba": "Izba " + "y" * 80}])["switch.a"]
    assert dlha.startswith("Kanál 1 – Izba yyy") and len(dlha) == NAJVIAC_MENA


class Vyrobok(ph.Zariadenie):
    """Zariadenie s výrobcom a modelom, ako ich pozná register Home Assistanta."""

    @property
    def dict_repr(self):
        return {**super().dict_repr, "manufacturer": self.manufacturer, "model": self.model}


def vyrobok(ha, cislo, oblast):
    ha.zariadenia[cislo] = Vyrobok(id=cislo, name=f"{VYROBCA} {MODEL}", name_by_user=None, area_id=oblast,
                                   manufacturer=VYROBCA, model=MODEL)


def test_aplikacia_ukaze_vypinac_podla_miestnosti_a_kanala(monkeypatch):
    async def skuska(ha, p):
        for cislo in ("rele_a", "rele_b"):
            vyrobok(ha, cislo, OBYVACKA)
        for eid, meno, cislo in (("a1", "Switch 1", "rele_a"), ("a2", "Switch 2", "rele_a"), ("a3", "Switch 3", "rele_a"),
                                 ("b1", f"{VYROBCA} {MODEL} Switch 1", "rele_b"), ("b2", f"{VYROBCA} {MODEL}", "rele_b")):
            ha.pridaj(f"switch.vzor_{eid}", meno, zariadenie=cislo)
        ha.pridaj("switch.vzor_volny", "Kanál 1")
        ha.pridaj("switch.vzor_detska", "Socket 2", oblast="vzor_detska")
        ha.pridaj("switch.vzor_lampa", "Lampa 1", oblast="vzor_detska")
        ha.register["switch.vzor_a3"].polia["name"] = "Switch 3"                # tak ho v Home Assistante nazval človek
        ha.udalost("entity_registry_updated", {"action": "update", "entity_id": "switch.vzor_a3", "changes": {"name": None}})
        z = await p.zariadenia()
        assert {e.removeprefix("switch.vzor_"): x["nazov"] for e, x in z.items() if e.startswith("switch.")} == {
            "a1": "Vypínač 1, kanál 1 – Obývačka", "a2": "Vypínač 1, kanál 2 – Obývačka", "a3": "Switch 3",
            "b1": "Vypínač 2, kanál 1 – Obývačka", "b2": "Vypínač 2, kanál 2 – Obývačka", "volny": "Kanál 1",
            "detska": "Kanál 2 – Detská izba", "lampa": "Lampa 1"}
        assert z["switch.vzor_a1"]["izba"] == "obyvacka"
        assert ha.register["switch.vzor_a1"].polia["name"] is None and ha.zariadenia["rele_a"].name_by_user is None
        assert ha.stavy["switch.vzor_a1"].attributes["friendly_name"] == "Switch 1"     # hlas pozná meno z Home Assistanta
    beh(monkeypatch, skuska)


def test_citlivy_vypinac_ostane_citlivy_aj_so_zobrazenym_menom(monkeypatch):
    """Zaradenie počíta z pôvodného mena a druhu, nie z toho, čo ukáže aplikácia."""
    async def skuska(ha, p):
        vyrobok(ha, "pohon", "vzor_detska")
        ha.pridaj("cover.vzor_pohon", "Pohon", "closed", zariadenie="pohon", trieda="gate", supported_features=3)
        ha.pridaj("switch.vzor_pohon", "Switch 1", zariadenie="pohon")
        ha.pridaj("switch.vzor_plyn", "Plyn 1")
        z = await p.zariadenia()
        assert z["switch.vzor_pohon"]["nazov"] == "Kanál 1 – Detská izba"
        assert z["switch.vzor_pohon"]["citlive"] and not z["switch.vzor_pohon"]["hlas"]
        assert z["switch.vzor_plyn"] == {**z["switch.vzor_plyn"], "nazov": "Plyn 1", "citlive": True, "hlas": False}
        dom = p.domov.vybavenie._zaradenie()
        assert dom.meno("switch.vzor_pohon") == "Switch 1" and "brany" in dom.druhy["switch.vzor_pohon"]
    beh(monkeypatch, skuska)


def test_tichy_povel_nesie_povod_aplikacie_a_skript_modulu_dostane_bez_hlasenia(monkeypatch):
    """Hlásenie modulu hlas podľa pôvodu nič nepovie nahlas (test_tichy_povel.py). Platí pre telefón, tablet aj skript modulu."""
    skripty = {"redimo_domov_kurenie_nastav": lambda u: {"ok": True, "veta": "V obývačke bude 21."}}

    async def skuska(ha, p):
        kontexty, povodne = [], ha.services.async_call

        async def volaj(domena, sluzba, data, context=None, **ine):
            if domena in ("light", "script"):
                kontexty.append(context)
            return await povodne(domena, sluzba, data, context=context, **ine)
        ha.services.async_call = volaj
        assert (await p.povel("jana", "light.vzor_a", "zapni"))[0] and p.posledny["vysledok"] == "vykonane"
        assert (await p.povel(None, "light.vzor_a", "vypni"))[0]
        assert await p.povel("jana", "climate.vzor_a", "teplota", 21) == (True, "V obývačke bude 21.")
        assert ha.volania[-1][1] == {"kde": OBYVACKA, "teplota": 21, **TICHO} and p.posledny["vysledok"] == "vykonane"
        povod = modul(p.domov).POVOD
        assert len(kontexty) == 3 and all(k.parent_id == povod for k in kontexty)
        assert [k.user_id for k in kontexty] == [JANA, None, JANA]
        assert len(povod) == 26 and set(povod) <= set("0123456789ABCDEFGHJKMNPQRSTVWXYZ")    # tvar ULID, záznam ho uloží
    beh(monkeypatch, skuska, skripty)


def test_zariadenie_bez_odpovede_a_zistujem_najneskor_do_piatich_sekund(monkeypatch):
    async def skuska(ha, p):
        ha.stav("light.vzor_a", "unavailable")
        assert await p.povel("jana", "light.vzor_a", "zapni") == (False, "Lampa nereaguje.")
        assert p.posledny["vysledok"] == "neodpoveda"
        ha.stav("light.vzor_a", "off")

        async def nic(*a, **k):
            return None
        poslusne, ha.services.async_call = ha.services.async_call, nic
        pred = ha.cas
        assert await p.povel("jana", "light.vzor_a", "zapni") == (False, "Lampa nereaguje.")
        assert p.posledny["vysledok"] == "neodpoveda" and ha.cas - pred < 5
        ha.stav(VCHOD, "unlocked")
        pred = ha.cas
        assert await p.povel("jana", VCHOD, "zamkni") == (False, ZISTUJEM)              # zámok sa ešte môže zamykať
        assert p.posledny["vysledok"] == "zistujem" and 4.5 < ha.cas - pred < 5.5
        ha.services.async_call = poslusne
        await ha.dokonci()
        ha.stav(VCHOD, "locked")
        assert await p.povel("peter", VCHOD, "odomkni") == (True, POSLANA) and p.posledny["vysledok"] == "caka"
    beh(monkeypatch, skuska)


VETA_CAST = "Zapla som: Lampa. Lampa Ema nereaguje."
DOBRE = [{"name": "Lampa", "type": "entity", "id": "light.vzor_a"}]
ZLE = [{"name": "Lampa Ema", "type": "entity", "id": LAMPA_EMY}]


@pytest.mark.parametrize("navyse, vysledok", [
    ({"response_type": "action_done", "data": {"targets": [], "success": DOBRE, "failed": ZLE}}, "ciastocne"),
    ({"response_type": "action_done", "data": {"targets": [], "success": DOBRE, "failed": []}}, "vykonane"),
    ({"response_type": "error", "data": {"code": "failed_to_handle"}}, "nevykonane"),
    ({"response_type": "action_done", "data": {"targets": [], "success": [], "failed": []}}, "odpoved")],
    ids=["ciastocne", "vykonane", "nevykonane", "bez_zariadeni"])
def test_ciastocne_splnena_veta_vymenuje_co_spravila_a_co_nie(monkeypatch, navyse, vysledok):
    """Písaná veta ide linkou domu aj bez účtu AI. Čo spravila a čo nie, overí a povie pravda.py; aplikácia dostane aj výsledok."""
    videne, kontexty = [], []

    async def skuska(ha, p):
        pr = sys.modules[type(p.domov.aplikacia).__module__.rpartition(".")[0] + ".pravda"]
        assert VETA_CAST == pr.veta(pr.ZAPNI, [("Lampa", "light")], [("Lampa Ema", "light", pr.NEREAGUJE)])
        assert await p.rozhovor("jana", "Zapni lampy.") == {"ok": True, "veta": VETA_CAST, "konverzacia": "nova",
                                                              "vysledok": vysledok}
        assert kontexty[0].parent_id == modul(p.domov).POVOD and kontexty[0].user_id == JANA      # nič nepovie nahlas
    beh(monkeypatch, skuska, zmeny=linka(VETA_CAST, videne, kontexty, **navyse))


def test_chyba_v_casti_pre_aplikaciu_nezastavi_strazcu(monkeypatch):
    """Nový Home Assistant, v ktorom chýba Context: aplikácia nejde, zámky ostávajú strážené."""
    async def skuska(ha, domov, mozog):
        assert domov.aplikacia is None and domov._straz_plati() and domov.vybavenie is not None
    core = {k: v for k, v in ph._moduly()["homeassistant.core"].items() if k != "Context"}
    tc.beh(monkeypatch, skuska, zmeny={"core": core})

def test_casovac_overi_aj_dom(monkeypatch):
    async def skuska(ha, p):
        eid = "sensor.redimo_domov_casovac"
        c = {"id": 1, "kedy": 150, "osoba": "jana"}
        ha.stav(eid, "beží", bezia=[c])
        monkeypatch.setattr(modul(p.domov), "time", SimpleNamespace(time=lambda: 120))
        udalosti = []

        def zrus(meno, data, context):
            udalosti.append((meno, data, context.user_id))
            ha.stav(eid, "unknown", bezia=[])

        ha.bus = SimpleNamespace(async_fire=zrus)
        for kto, i, t in (("peter", 1, 150000), ("jana", 1, 150001), ("jana", 2, 150000), (None, 1, 150000)):
            assert not (await p.povel(kto, eid, "zrus_casovac", {"id": i, "koniec": t}))[0]
        assert not udalosti
        assert (await p.povel("jana", eid, "zrus_casovac", {"id": 1, "koniec": 150000}))[0]
        assert udalosti == [("redimo_domov_casovac", {"zrus": c}, JANA)]
    beh(monkeypatch, skuska)


def test_sytost_a_scena_len_z_ponuky_svetla(monkeypatch):
    async def skuska(ha, p):
        eid, poslane = "light.vzor_farebna", []
        a = dict(supported_color_modes=["hs"], effect_list=["Rainbow", "Music"])
        ha.pridaj(eid, "Farebná", "on", oblast=OBYVACKA, **a)

        async def volaj(domena, sluzba, data, context=None, **ine):
            poslane.append((domena, sluzba, data, context.user_id))
            ha.stav(eid, "on", **a, hs_color=data.get("hs_color"), effect=data.get("effect"))
        ha.services.async_call = volaj
        assert (await p.povel("jana", eid, "farba", [359, 12]))[0]
        assert (await p.povel("jana", eid, "rezim", "Rainbow"))[0]
        for akcia, x in (("farba", [1]), ("farba", [1, 101]), ("farba", [True, 1]), ("rezim", "Music"), ("rezim", "Fire")):
            assert not (await p.povel("jana", eid, akcia, x))[0]
        assert poslane == [("light", "turn_on", {"entity_id": eid, "hs_color": [359, 12]}, JANA),
                           ("light", "turn_on", {"entity_id": eid, "effect": "Rainbow"}, JANA)]
    beh(monkeypatch, skuska)


def test_nastavenie_patri_len_svojmu_pristroju_a_izbe(monkeypatch):
    async def skuska(ha, p):
        eid, ciel, poslane = "light.vzor_stol", "number.vzor_casovac", []
        vyrobok(ha, "stol", OBYVACKA)
        ha.pridaj(eid, "Lampa", "on", zariadenie="stol")
        ha.pridaj(ciel, "Časovač", "2", zariadenie="stol", min=0, max=8, step=2, ponuka=False)
        ha.pridaj("sensor.vzor_vykon", "Výkon", "5", zariadenie="stol", trieda="power")
        await p.zoznam(ha, p, {"id": 7})
        zoznam = p.von.pop()
        assert zoznam["zariadenia"][eid]["volby"] == {ciel: "Časovač"}
        assert set(zoznam["inventar"]["stol"]["entity"]) == {eid, ciel, "sensor.vzor_vykon"}

        async def volaj(domena, sluzba, data, context=None, **ine):
            poslane.append((domena, sluzba, data, context.user_id))
        ha.services.async_call = volaj
        volba = {"entita": ciel, "hodnota": "4"}
        assert (await p.povel("jana", eid, "nastav", volba))[0]
        for kto, x in (("ema", volba), ("jana", dict(volba, hodnota="3")), ("jana", dict(volba, entita=VCHOD))):
            assert not (await p.povel(kto, eid, "nastav", x))[0]
        ha.pridaj("switch.vzor_mic", "Mikrofón", zariadenie="stol")
        assert "volby" not in (await p.zariadenia())[eid]
        assert not (await p.povel("jana", eid, "nastav", volba))[0]
        assert poslane == [("number", "set_value", {"entity_id": ciel, "value": 4}, JANA)]
    beh(monkeypatch, skuska)


@pytest.mark.parametrize("sused", ["camera.vzor_obraz", "lock.vzor_zamok", "assist_satellite.vzor_hlas"])
def test_citlivy_pristroj_nema_ani_zdanlivo_bezne_volby(monkeypatch, sused):
    async def skuska(ha, p):
        vyrobok(ha, "pristroj", OBYVACKA)
        eid = "light.vzor_indikator"
        ha.pridaj(eid, "Svetlo", "on", zariadenie="pristroj")
        ha.pridaj("number.vzor_jas", "Jas", "2", zariadenie="pristroj", min=0, max=10)
        ha.pridaj(sused, "Prístroj", zariadenie="pristroj")
        assert "volby" not in (await p.zariadenia())[eid]
        assert not (await p.povel("jana", eid, "nastav", {"entita": "number.vzor_jas", "hodnota": "3"}))[0]
    beh(monkeypatch, skuska)


def test_sukromny_odber_priebehu_patri_spojeniu(monkeypatch):
    async def skuska(ha, p):
        cudzi = Povely(ha, p.domov, p.mozog, ucet=PETER)
        data = {"id": 8, "priebeh": True}
        await p.zoznam(ha, cudzi, data)
        assert cudzi.chyby == ["not_allowed"] and "redimo_domov_priebeh" not in ha.data
        spravy = []
        p.subscriptions, p.send_message = {}, spravy.append
        await p.zoznam(ha, p, data)
        assert p.von.pop() == {"ok": True}
        ha.data["redimo_domov_priebeh"]({"pocula": "Otázka"})
        assert spravy == [{"id": 8, "type": "event", "event": {"pocula": "Otázka"}}]
        await p.zoznam(ha, p, {**data, "id": 9})
        p.subscriptions[8]()
        assert "redimo_domov_priebeh" in ha.data
        p.subscriptions[9]()
        assert "redimo_domov_priebeh" not in ha.data
    beh(monkeypatch, skuska)


def test_spravu_prevezme_len_spravne_spojenie_a_len_raz(monkeypatch):
    async def skuska(ha, p):
        posli = ha.sluzby["redimo_domov.spravy"]
        volanie = SimpleNamespace(data=dict(text="Hotovo.", znacka=1, osoby=["jana"], sukromne=True, potichu=True,
                                            tlacidla=[]))
        assert await posli(volanie) == {"prijali": []}
        von = []
        p.subscriptions, p.send_message = {}, von.append
        await p.zoznam(ha, p, {"id": 9, "spravy": True})
        uloha = asyncio.create_task(posli(volanie))
        await asyncio.sleep(0)
        sprava, = von
        assert sprava["id"] == 9 and sprava["event"]["text"] == "Hotovo."
        data = {"id": 10, "poziadavka": sprava["event"]["poziadavka"], "prijali": ["jana"]}
        await p.zoznam(ha, p, {**data, "poziadavka": "ina"})
        assert not p.von.pop()["ok"] and not uloha.done()
        await p.zoznam(ha, p, data)
        assert p.von.pop()["ok"] and await uloha == {"prijali": ["jana"]}
        await p.zoznam(ha, p, data)
        assert not p.von.pop()["ok"]
        p.subscriptions[9]()
        assert await posli(volanie) == {"prijali": []}
    beh(monkeypatch, skuska)
