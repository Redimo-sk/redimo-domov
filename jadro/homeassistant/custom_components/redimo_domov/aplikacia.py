"""Aplikácia Redimo Domov v telefóne a na tablete: zoznam zariadení a povely (docs/ROZHRANIE-APP.yaml).

Server aplikácie na stroji mozog o právach rozhodol podľa podpísaných listín. Tu sa pri každom povele rozhodne znova a
nezávisle: podľa snímky členov, strážcu a ponuky pre hlas. Povel z aplikácie preto nikdy neurobí viac než ten istý povel hlasom
a citlivé zariadenie ide tou istou žiadosťou do telefónu. Odpoveď hovorí, čo sa so zariadením naozaj stalo.
"""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

import probatio
from homeassistant.components import homeassistant as ponuka_ha, websocket_api
from homeassistant.core import Context
from homeassistant.helpers import entity_registry as er

from . import pravda as pr
from . import ziadosti as zi

_LOGGER = logging.getLogger(__name__)
DOMENA = "redimo_domov"
# Sekúnd na skutočný stav: bežné zariadenie, pomalé (zámok, rádio) a skript modulu, ktorý na výsledok čaká sám.
CAKAJ, CAKAJ_POMALE, CAKAJ_SKRIPT = 4, 8, 20
CAKAJ_ROZHOVOR = 60

SPINAC = {"zapni": (pr.ZAPNI, "turn_on"), "vypni": (pr.VYPNI, "turn_off")}
# Druh zariadenia → povel → zámer, podľa ktorého sa overí výsledok, a služba. Nič iné sa odtiaľto zavolať nedá.
POVELY = {**dict.fromkeys(("switch", "input_boolean", "fan", "humidifier"), SPINAC),
          "light": {**SPINAC, "jas": (pr.SVETLO, "turn_on")},
          "cover": {"otvor": (pr.ZAPNI, "open_cover"), "zatvor": (pr.VYPNI, "close_cover"), "zastav": (None, "stop_cover"),
                    "poloha": (pr.POLOHA, "set_cover_position")},
          "climate": {"teplota": (pr.TEPLOTA, "set_temperature")},
          "scene": {"spusti": (pr.ZAPNI, "turn_on")},
          **dict.fromkeys(("button", "input_button"), {"spusti": (pr.ZAPNI, "press")})}
# Prehrávač nemusí vedieť všetko: kto sa nedá vypnúť, ten sa aspoň pozastaví. Čísla sú bity MediaPlayerEntityFeature.
ZVUK = {"zapni": ((128, "turn_on"), (16384, "media_play")),
        "vypni": ((256, "turn_off"), (1, "media_pause"), (4096, "media_stop")),
        "pust": ((16384, "media_play"),), "dalsia": ((32, "media_next_track"),), "hlasitost": ((4, "volume_set"),)}
# Povel s hodnotou: jej meno v službe a meno, pod ktorým ju overuje pravda.py.
S_HODNOTOU = {"jas": ("brightness_pct", "brightness"), "teplota": ("temperature", "temperature"),
              "hlasitost": ("volume_level", ""), "poloha": ("position", "position")}
# Režimy domu prepína hlas vlastnou vetou, preto medzi zariadeniami v ponuke nie sú.
REZIMY = ("input_boolean.redimo_domov_ticho", "input_boolean.redimo_domov_dovolenka")
TV, KURENIE, HUDBA = "redimo_domov_tv_povel", "redimo_domov_kurenie_nastav", "redimo_domov_hudba_"
# Reproduktor miestnosti ovláda modul hudba: vie, čo pustiť, a v noci drží najvyššiu hlasitosť, rovnako ako pri povele hlasom.
SKRIPT_HUDBY = {"zapni": "pusti", "pust": "pusti", "vypni": "zastav", "dalsia": "dalsia", "hlasitost": "hlasitost"}
BUDIK, HLASITOST_BUDIKA = "redimo_domov_budik_", "input_number.redimo_domov_budik_hlasitost"
NAKUP, NAKUP_PRIDAJ = "todo.redimo_domov_nakup_zoznam", "redimo_domov_nakup_pridaj"
NAKUP_STAV = {"nakup_kupene": "completed", "nakup_spat": "needs_action"}
# Čo sa dá s citlivým zariadením žiadať a stav, v ktorom má žiadosť zmysel.
ZIADOSTI = {"lock": {"odomkni": "locked", "zamkni": "unlocked"},
            "alarm_control_panel": {"vypni_alarm": "armed_away", "zapni_alarm": "disarmed"},
            **dict.fromkeys(("cover", "valve"), {"otvor": "closed", "zatvor": "open"}),
            **dict.fromkeys(("climate", "water_heater", "switch"), {"zapni_ohrev": "off", "vypni_ohrev": "heat"})}
# Zo snímačov len tie, ktoré aplikácia ukazuje: teplotu izby, nebezpečenstvo a otvorené dvere a okná.
SNIMACE = {"sensor": ("temperature",), "binary_sensor": ("moisture", "smoke", "gas", "carbon_monoxide",
                                                         "door", "garage_door", "window", "opening")}
UKAZAT = {*POVELY, *ZIADOSTI, *SNIMACE, "media_player", "script", "camera"}

HOTOVO = "Hotovo."
TABLET = "Toto zo spoločného tabletu nejde. Urobte to, prosím, vo svojom telefóne."
NEZNAM = "Tento povel zariadenie nepozná."
ZLYHALO = "Nepodarilo sa mi to urobiť. Skúste to, prosím, o chvíľu znova."
ESTE = "Ešte na tom pracujem, výsledok uvidíte na obrazovke."
BEZ_ROZHOVORU = "Rozhovor v aplikácii má len ten, kto smie ovládať celý dom. Doma sa môžete opýtať nahlas."
BEZ_ODPOVEDE = "Teraz neviem odpovedať. Skúste to, prosím, o chvíľu znova."


def zvuk_sedi(akcia: str, hodnota, teraz) -> bool:
    """Urobil prehrávač, čo mal? Či naozaj hrá ďalšia skladba, hovoriť nemusí, preto sa to netvrdí ani nevyvracia."""
    if akcia == "hlasitost":
        return abs((pr._cislo(teraz.attributes.get("volume_level")) or 0) - hodnota / 100) <= 0.03      # stupne reproduktora
    hra = teraz.state in ("playing", "buffering")
    return {"pust": hra, "vypni": not hra and (teraz.state != "on"), "zapni": hra or teraz.state in ("on", "idle", "paused")
            }.get(akcia, True)


class Aplikacia:
    def __init__(self, hass, domov, spi=asyncio.sleep):
        self.hass, self._domov, self._spi = hass, domov, spi

    # --- čo dom má ------------------------------------------------------------------------------------

    def _smie_hlas(self, eid: str) -> bool:
        return ponuka_ha.async_should_expose(self.hass, "conversation", eid)

    def _oblast(self, eid: str) -> str | None:
        zaznam = er.async_get(self.hass).async_get(eid)
        return er.async_get_effective_area_id(self.hass, zaznam) if zaznam else None

    def zariadenia(self) -> dict:
        """{entita: popis} toho, čo človek v dome vidí. Komu to ukázať, rozhodne server aplikácie podľa práv."""
        v = self._domov.vybavenie
        dom, von = v._zaradenie(), {}
        for eid in dom.atributy:
            domena = eid.partition(".")[0]
            if domena not in UKAZAT or not dom.bezna(eid) or domena in SNIMACE and dom._trieda(eid) not in SNIMACE[domena]:
                continue
            citlive = bool(zi.druhy_zariadenia(dom, eid))
            von[eid] = {"nazov": dom.meno(eid), "izba": v._kde(eid), "citlive": citlive,
                        "hlas": not citlive and self._smie_hlas(eid),
                        "ziadosti": [a for a in ZIADOSTI.get(domena, ()) if citlive and self._da_sa(a, eid, dom)]}
        return von

    def _da_sa(self, akcia: str, eid: str, dom) -> bool:
        """Dovoľuje žiadosť profil a zariadenie? Dnešný stav sa nerieši, zmení sa skôr než zoznam."""
        stav = SimpleNamespace(state=ZIADOSTI[eid.partition(".")[0]][akcia], attributes=self.hass.states.get(eid).attributes)
        try:
            zi.posud(akcia, eid, dom, stav, self._domov.vybavenie.nastavenie)
            return True
        except zi.Odmietnutie:
            return False

    # --- kto smie --------------------------------------------------------------------------------------

    def _pravo(self, osoba: str | None, co: str, kde: str | None) -> Context:
        """Kontext povelu s účtom človeka. Spoločný tablet nie je človek: ovláda bežné zariadenia a nič iné."""
        if osoba is None:
            if co != "ovladat":
                raise zi.Odmietnutie(TABLET)
            return Context()
        clenovia = self._domov.clenovia
        c = clenovia.podla_cisla(osoba)
        if c is None or not clenovia.smie(c, co, kde):
            raise zi.Odmietnutie(zi.NESMIE)
        return Context(user_id=c["ucet"])

    # --- povel -----------------------------------------------------------------------------------------

    async def povel(self, osoba: str | None, eid: str, akcia: str, hodnota=None) -> tuple:
        """(podarilo sa, veta pre človeka)"""
        d = self._domov
        if d.vybavenie is None or d.clenovia is None or not d._straz_plati():
            raise zi.Odmietnutie(zi.NEPOSUDENE)
        if akcia.startswith("budik_"):
            return await self._budik(osoba, eid, akcia, hodnota)
        if akcia.startswith("nakup_"):
            return await self._nakup(osoba, akcia, hodnota)
        if akcia == zi.POLEJ:
            return True, await d.vybavenie.prijmi_polievanie(None, None, self._pravo(osoba, "citlive", None))
        dom, stav = d.vybavenie._zaradenie(), self.hass.states.get(eid)
        if stav is None or not dom.bezna(eid):
            raise zi.Odmietnutie(zi.ZMENA)
        kde = d.vybavenie._kde(eid)
        if akcia in zi.AKCIE and zi.druhy_zariadenia(dom, eid):
            return await self._citlivy(eid, akcia, stav, dom, self._pravo(osoba, "citlive", kde), osoba)
        if eid in REZIMY:
            if osoba is None:
                raise zi.Odmietnutie(TABLET)
        elif not self._smie_hlas(eid):                      # strážca tu odmietne aj všetko citlivé a neisté
            raise zi.Odmietnutie(zi.NEPOVOLENE)
        kontext = self._pravo(osoba, "kurenie" if eid.startswith("climate.") else "ovladat", kde)
        if akcia in S_HODNOTOU and type(hodnota) not in (int, float):
            raise zi.Odmietnutie(NEZNAM)
        return (await self._modul(eid, akcia, hodnota, stav, kde, kontext)
                or await self._bezny(eid, akcia.removeprefix("hudba_"), hodnota, stav, dom.meno(eid), kontext))

    async def _citlivy(self, eid: str, akcia: str, stav, dom, kontext: Context, osoba: str) -> tuple:
        """Tá istá cesta ako od hlasu: čo otvára, potvrdí človek v telefóne, čo zatvára, ide hneď a zapíše sa to."""
        v = self._domov.vybavenie
        ciel = zi.posud(akcia, eid, dom, stav, v.nastavenie)
        odkial = f"aplikácia, {self._domov.clenovia.podla_cisla(osoba)['meno']}"
        if akcia in zi.S_POTVRDENIM:
            return True, await v._poziadaj(ciel, odkial, None)
        self.hass.async_create_task(v.vykonaj(ciel, v._zapis(ciel, odkial), None, None, "netreba", kontext))
        ok = await self._pockaj(eid, lambda s: zi.podari_sa(ciel.sluzba, s.state), CAKAJ_POMALE)
        teraz = self.hass.states.get(eid)
        return ok, zi.veta_o_stave(ciel.meno, teraz.state if teraz else "unavailable")

    async def _modul(self, eid: str, akcia: str, hodnota, stav, kde: str | None, kontext: Context) -> tuple | None:
        """Skript modulu, ktorý na ten istý povel spúšťa hlas: pozná plán kúrenia, vrtochy televízora aj to, čo má hrať.
        None, keď také zariadenie žiadny modul neobsluhuje."""
        domena, _, meno = eid.partition(".")
        ma, oblast = self.hass.services.has_service, self._oblast(eid)
        if domena == "script" and akcia == "spusti":
            return await self._skript(meno, {}, kontext)
        if akcia == "teplota" and oblast and ma("script", KURENIE):
            return await self._skript(KURENIE, {"kde": oblast, "teplota": hodnota}, kontext)
        if (akcia in ("zapni", "vypni", "hlasitost") and oblast and stav.attributes.get("device_class") == "tv"
                and ma("script", TV)):
            cislo = {"cislo": round(hodnota)} if akcia == "hlasitost" else {}
            return await self._skript(TV, {"povel": akcia, "miestnost": oblast, **cislo}, kontext)
        co = akcia.removeprefix("hudba_")
        pokracuj = co in ("zapni", "pust") and stav.state == "paused"       # pozastavené pokračuje, nepúšťa sa nanovo
        if akcia == co or co not in SKRIPT_HUDBY or pokracuj or not kde or not ma("script", HUDBA + SKRIPT_HUDBY[co]):
            return None
        presne = {"smer": "presne", "uroven": round(hodnota)} if co == "hlasitost" else {}
        _, veta = await self._skript(HUDBA + SKRIPT_HUDBY[co], {"miestnost": kde, **presne}, kontext)
        ciel = "pust" if co == "zapni" else co              # zapnutý reproduktor, ktorý mlčí, človek nechcel
        return await self._pockaj(eid, lambda s: zvuk_sedi(ciel, hodnota, s), CAKAJ_POMALE), veta

    async def _bezny(self, eid: str, akcia: str, hodnota, stav, meno: str, kontext: Context) -> tuple:
        domena, vie = eid.partition(".")[0], int(stav.attributes.get("supported_features") or 0)
        zamer, sluzba = POVELY.get(domena, {}).get(akcia, (None, None))
        if domena == "media_player":
            sluzba = next((s for bit, s in ZVUK.get(akcia, ()) if vie & bit), None)
            akcia = "pust" if sluzba == "media_play" else akcia
        if sluzba is None:
            raise zi.Odmietnutie(NEZNAM)
        udaje, hodnoty = {}, {}
        if akcia in S_HODNOTOU:
            udaje = {S_HODNOTOU[akcia][0]: hodnota / 100 if akcia == "hlasitost" else hodnota}
            hodnoty = {S_HODNOTOU[akcia][1]: hodnota}
        if pr.neodpoveda(stav):
            return False, self._zlyhalo(meno, domena, pr.NEREAGUJE)

        def dovod(teraz) -> str | None:
            if domena == "media_player":
                return None if zvuk_sedi(akcia, hodnota, teraz) else pr.NEREAGUJE
            if akcia == "zastav":                           # kto sa už nehýbe, ten stojí
                return pr.NEREAGUJE if teraz.state in ("opening", "closing") else None
            return pr.dovod(zamer, hodnoty, stav, teraz)
        povel = self._posli(domena, sluzba, {"entity_id": eid, **udaje}, kontext)
        if await self._pockaj(eid, lambda s: dovod(s) is None, CAKAJ, povel):
            return True, HOTOVO
        if povel.done() and povel.result()[1]:
            return False, self._zlyhalo(meno, domena, pr.NEPRIJIMA)
        teraz = self.hass.states.get(eid) or stav
        ma = pr._cislo(teraz.attributes.get("temperature"))
        if zamer == pr.TEPLOTA and ma is not None:
            return False, pr.veta_o_teplote(meno, ma, hodnota)
        return False, self._zlyhalo(meno, domena, dovod(teraz) or pr.NEREAGUJE)

    @staticmethod
    def _zlyhalo(meno: str, domena: str, dovod: str) -> str:
        return pr.veta(pr.ZAPNI, [], [(meno, domena, dovod)])

    def _posli(self, domena: str, sluzba: str, udaje: dict, kontext: Context, **dalsie) -> asyncio.Task:
        """Úloha s výsledkom (odpoveď, chyba). Dobehne, aj keď sa na ňu už nečaká."""
        async def praca() -> tuple:
            try:
                return await self.hass.services.async_call(domena, sluzba, udaje, blocking=True, context=kontext, **dalsie), None
            except Exception as e:                          # text chyby je po anglicky a môže v ňom byť meno zariadenia
                _LOGGER.warning("Povel z aplikácie sa nevykonal (%s)", type(e).__name__)
                return None, e
        return self.hass.async_create_task(praca())

    async def _pockaj(self, eid: str, sedi, cas: float, povel=None) -> bool:
        """Je zariadenie v žiadanom stave? Čaká naňho, kým sa neminie čas alebo povel neskončí chybou."""
        do = self.hass.loop.time() + cas
        while (stav := self.hass.states.get(eid)) is None or not sedi(stav):
            if self.hass.loop.time() >= do or povel is not None and povel.done() and povel.result()[1]:
                return False
            await self._spi(pr.KROK)
        return True

    async def _skript(self, meno: str, udaje: dict, kontext: Context) -> tuple:
        """Skript modulu, ktorý spúšťa aj hlas. Výsledok si overí sám. Dlhý beží ďalej, len sa naňho už nečaká."""
        uloha = self._posli("script", meno, udaje, kontext, return_response=True)
        hotove, _ = await asyncio.wait({uloha}, timeout=CAKAJ_SKRIPT)
        if not hotove:
            return False, ESTE
        odpoved, chyba = uloha.result()
        if chyba:
            return False, ZLYHALO
        odpoved = odpoved or {}
        return odpoved.get("ok") is not False, str(odpoved.get("veta") or odpoved.get("odpoved") or HOTOVO)

    # --- budík -----------------------------------------------------------------------------------------

    async def _budik(self, osoba: str | None, miestnost: str, akcia: str, hodnota) -> tuple:
        """Budík patrí k miestnosti, v ktorej zvoní. Rovnaké právo má k nemu účet člena v Home Assistante. Ktorý z budíkov
        miestnosti to je, povie pole budik; skript iný než z tejto miestnosti neprijme."""
        clenovia, kontext = self._domov.clenovia, self._pravo(osoba, "budik", None)
        c = clenovia.podla_cisla(osoba)
        if not clenovia.smie(c, "ovladat") and (akcia == "budik_hlasitost" or miestnost not in (c["miestnosti"] or ())):
            raise zi.Odmietnutie(zi.NESMIE)
        if akcia == "budik_hlasitost":
            await self.hass.services.async_call("input_number", "set_value", {"entity_id": HLASITOST_BUDIKA, "value": hodnota},
                                                blocking=True, context=kontext)
            return True, HOTOVO
        ktory = {"miestnost": miestnost, **({"budik": hodnota["budik"]} if hodnota and "budik" in hodnota else {})}
        if akcia == "budik_nastav":
            udaje = {"cas": hodnota["cas"], "opakovanie": hodnota["opakovanie"], **ktory}
            return await self._skript(BUDIK + "nastav", udaje, kontext)
        if akcia == "budik_zrus":
            return await self._skript(BUDIK + "zrus", ktory, kontext)
        raise zi.Odmietnutie(NEZNAM)

    # --- nákup -----------------------------------------------------------------------------------------

    async def _nakup(self, osoba: str | None, akcia: str, hodnota) -> tuple:
        """Zoznam je spoločný, preto ho mení, kto ovláda celý dom, a aj spoločný tablet. Čo na ňom už je, stráži skript modulu."""
        kontext = self._pravo(osoba, "ovladat", None)
        if akcia not in (*NAKUP_STAV, "nakup_pridaj") or not isinstance(hodnota, str) or not hodnota:
            raise zi.Odmietnutie(NEZNAM)
        if akcia == "nakup_pridaj":
            return await self._skript(NAKUP_PRIDAJ, {"veci": hodnota[:500]}, kontext)
        udaje = {"entity_id": NAKUP, "item": hodnota, "status": NAKUP_STAV[akcia]}
        _, chyba = await self._posli("todo", "update_item", udaje, kontext)
        return (False, ZLYHALO) if chyba else (True, HOTOVO)

    # --- rozhovor --------------------------------------------------------------------------------------

    async def rozhovor(self, osoba: str, text: str, konverzacia: str | None) -> tuple:
        """Písaná veta ide tou istou linkou ako vyslovená. AI spúšťa skripty celého domu a pri nich sa Home Assistant na práva
        účtu nepýta, preto rozhovor nemá ten, komu niektoré právo chýba."""
        from homeassistant.components.assist_pipeline.models import PipelineEventType, PipelineStage
        from homeassistant.components.assist_pipeline.pipeline import PipelineInput, PipelineRun, async_get_pipeline
        from homeassistant.helpers import chat_session
        kontext, clenovia, odpoved = self._pravo(osoba, "ovladat", None), self._domov.clenovia, {}
        if clenovia._pristup(clenovia.podla_cisla(osoba)) not in ("spravca", "cely"):
            raise zi.Odmietnutie(BEZ_ROZHOVORU)

        def udalost(u) -> None:
            if u.type == PipelineEventType.INTENT_END:
                odpoved.update(u.data["intent_output"]["response"])
        with chat_session.async_get_chat_session(self.hass, konverzacia, context=None) as sedenie:
            vstup = PipelineInput(session=sedenie, intent_input=text, run=PipelineRun(
                self.hass, context=kontext, pipeline=async_get_pipeline(self.hass), start_stage=PipelineStage.INTENT,
                end_stage=PipelineStage.INTENT, event_callback=udalost))
            await vstup.validate()
            async with asyncio.timeout(CAKAJ_ROZHOVOR):
                await vstup.execute()
            veta = ((odpoved.get("speech") or {}).get("plain") or {}).get("speech")
            return bool(veta), veta or BEZ_ODPOVEDE, sedenie.conversation_id


# --- príkazy stroja mozog -------------------------------------------------------------------------------------


def _len_mozog(praca):
    """Povely za členov smie posielať len účet, ktorým je prihlásený stroj mozog."""
    async def prikaz(hass, connection, msg) -> None:
        a = hass.data[DOMENA].aplikacia
        if connection.user.id != a._domov.clenovia._mozog[0]:
            connection.send_error(msg["id"], "not_allowed", "Tento príkaz smie poslať len stroj mozog.")
            return
        try:
            von = await praca(a, msg)
        except zi.Odmietnutie as e:
            von = {"ok": False, "veta": str(e)}
        except Exception as e:
            _LOGGER.warning("Požiadavka z aplikácie sa nepodarila (%s)", type(e).__name__)
            von = {"ok": False, "veta": ZLYHALO}
        connection.send_result(msg["id"], von)
    return prikaz


async def _zoznam(a: Aplikacia, msg: dict) -> dict:
    return {"ok": True, "zariadenia": a.zariadenia()}


async def _povel(a: Aplikacia, msg: dict) -> dict:
    ok, veta = await a.povel(msg["osoba"], msg["entita"], msg["akcia"], msg.get("hodnota"))
    return {"ok": ok, "veta": veta}


async def _rozhovor(a: Aplikacia, msg: dict) -> dict:
    ok, veta, konverzacia = await a.rozhovor(msg["osoba"], msg["text"], msg.get("konverzacia"))
    return {"ok": ok, "veta": veta, "konverzacia": konverzacia}


_OSOBA = probatio.Any(str, None)
PRIKAZY = tuple(websocket_api.require_admin(websocket_api.websocket_command(
    {probatio.Required("type"): f"{DOMENA}/{meno}", **polia})(websocket_api.async_response(_len_mozog(praca))))
    for meno, praca, polia in (
        ("aplikacia", _zoznam, {}),
        ("aplikacia_povel", _povel, {
            probatio.Required("osoba"): _OSOBA, probatio.Required("entita"): str, probatio.Required("akcia"): str,
            probatio.Optional("hodnota"): probatio.Any(float, int, str, dict, None)}),
        ("aplikacia_rozhovor", _rozhovor, {
            probatio.Required("osoba"): str, probatio.Required("text"): str, probatio.Optional("konverzacia"): _OSOBA})))
