"""Vybavenie žiadostí v Home Assistante: upozornenie do telefónu, tlačidlo, vykonanie, hlásenie a záznam.

O tom, čo sa smie, rozhoduje ziadosti.py. Tento súbor je samostatne, aby jeho chyba nikdy nezastavila strážcu.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
from functools import partial

import probatio
from homeassistant.components import persistent_notification
from homeassistant.components.logbook import async_log_entry
from homeassistant.components.mobile_app.util import supports_push
from homeassistant.core import callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, intent
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import ziadosti as zi
from .triedenie import OVLADA_HLAS

_LOGGER = logging.getLogger(__name__)
DOMENA = "redimo_domov"
MENO = "Redimo Domov"
UDALOST = "mobile_app_notification_action"
POVEDZ = "redimo_domov_povedz"
PAUZA = 10                                      # po koľkých sekundách sa číta skutočný stav
DORUCENIE = 3                                   # dlhšie odpoveď na vetu na telefóny nečaká
ODSKOK = 3                                      # jedno stlačenie môže poslať viac udalostí
NAJVIAC_ZAZNAMOV = 200
# Tieto platformy si stav vypočítajú alebo ho dostanú z programu. Pomocníci Home Assistanta a zdroje bez prístroja.
VYPOCITANE = {"bayesian", "command_line", "counter", "demo", "derivative", "filter", "generic_hygrostat", "generic_thermostat",
              "group", "history_stats", "input_boolean", "input_button", "integration", "kitchen_sink", "min_max",
              "mold_indicator", "nodered", "ping", "pyscript", "random", "rest", "schedule", "scrape", "sql", "statistics",
              "switch_as_x", "template", "threshold", "timer", "tod", "trend", "utility_meter", "workday"}
ROBIM = {"zamkni": "Zamykám", "zapni_alarm": "Zapínam alarm", "zatvor": "Zatváram", "vypni_ohrev": "Vypínam"}

POPIS_POZIADAJ = (
    "Požiada človeka o potvrdenie, keď niekto chce odomknúť zámok, otvoriť bránu, garáž či vodu, vypnúť alarm alebo zapnúť "
    "bojler, kotol či saunu. Tento nástroj sám nič neotvorí, neodomkne ani nezapne: urobí sa to, až keď to oprávnený "
    "človek do minúty potvrdí v telefóne alebo tlačidlom. Nikdy netvrď, že je otvorené alebo odomknuté. Zopakuj odpoveď "
    "nástroja. Potvrdiť to hlasom, heslom ani iným nástrojom sa nedá, neskúšaj to obísť.")
POPIS_ZABEZPEC = (
    "Zamkne zámok, zapne alarm, zatvorí vodu, plyn alebo bránu s vlastnou ochranou, vypne bojler, kotol či saunu. "
    "Potvrdenie netreba. Povel sa odošle hneď; či sa podaril, povie dom podľa skutočného stavu. Zopakuj odpoveď nástroja.")
POPIS_ZARIADENIA = "Meno zariadenia tak, ako ho povedal človek, napríklad predné dvere. Bez mena, ak ho nepovedal."


class Vybavenie:
    def __init__(self, hass, dom, nastavenie: zi.Nastavenie):
        self.hass, self._dom, self.nastavenie = hass, dom, nastavenie      # dom() vráti platné zaradenie alebo zlyhá
        self.ziadosti = zi.Ziadosti(hass.loop.time, secrets.token_hex)
        self.zaznamy: list = []
        self._sklad = Store(hass, 1, DOMENA)
        self._stlacene: dict = {}
        self.zamery = [Zamer(self, "RedimoDomovPoziadaj", POPIS_POZIADAJ, zi.S_POTVRDENIM),
                       Zamer(self, "RedimoDomovZabezpec", POPIS_ZABEZPEC, zi.BEZ_POTVRDENIA)]

    async def spusti(self) -> None:
        for zamer in self.zamery:
            intent.async_register(self.hass, zamer)
        self.hass.bus.async_listen(UDALOST, self.odpoved_z_telefonu)
        if self.nastavenie.tlacidla:
            async_track_state_change_event(self.hass, list(self.nastavenie.tlacidla), self.stlacene)
        self.zaznamy = zi.nacitaj_zaznamy(await self._sklad.async_load())

    # --- kto a kde ------------------------------------------------------------------------------------

    def telefony(self) -> dict:
        """Kto môže potvrdiť: {id osoby: (user_id, telefóny)}. Bez účtu v Home Assistante a bez telefónu nikto."""
        aplikacia = self.hass.data.get("mobile_app") or {}
        if "notify" not in aplikacia:
            return {}
        najdene = {}
        for osoba in self.nastavenie.osoby:
            ucty = [s.attributes.get("user_id") for s in self.hass.states.async_all("person")
                    if s.entity_id == osoba.entita or osoba.entita in (s.attributes.get("device_trackers") or ())]
            if len(ucty) != 1 or not ucty[0]:
                continue
            telefony = [w for w, zaznam in aplikacia["config_entries"].items()
                        if zaznam.data.get("user_id") == ucty[0] and supports_push(self.hass, w)]
            if telefony:
                najdene[osoba.id] = ucty[0], telefony
        return najdene

    def _fyzicke(self, zaznam) -> bool:
        """Patrí entita skutočnému prístroju? Vypočítané tlačidlo by vedel stlačiť aj hlas cez iné zariadenie."""
        if zaznam is None or zaznam.platform in VYPOCITANE or not zaznam.device_id:
            return False
        zariadenie = dr.async_get(self.hass).async_get(zaznam.device_id)
        if zariadenie is None or getattr(zariadenie, "entry_type", None) == "service":
            return False
        # Dvojstavový snímač na prístroji s vypínačom môže hlásiť, čo prístroj sám urobil na povel, nie stlačenie prstom.
        return not zaznam.entity_id.startswith("binary_sensor.") or not any(
            e.device_id == zaznam.device_id and not e.entity_category and e.entity_id.partition(".")[0] in OVLADA_HLAS
            for e in er.async_get(self.hass).entities.values())

    def zle_tlacidla(self) -> list:
        """Mená tlačidiel z profilu, ktoré nie sú fyzické, preto sa nepoužijú."""
        register = er.async_get(self.hass)
        zle = [*self.nastavenie.zle_tlacidla,
               *(eid for eid in self.nastavenie.tlacidla if not self._fyzicke(register.async_get(eid)))]
        stavy = [self.hass.states.get(eid) for eid in zle]
        return sorted({s.name if s else "tlačidlo, ktoré Home Assistant nepozná" for s in stavy})

    def tlacidla(self) -> dict:
        """Tlačidlá, pri ktorých dom vie povedať, čo sa ide stať: {entita: miestnosť}. Iné by potvrdzovali naslepo."""
        if not self.hass.services.has_service("script", POVEDZ):
            return {}
        najdene = {}
        for eid in self.nastavenie.tlacidla:
            stav, zaznam = self.hass.states.get(eid), er.async_get(self.hass).async_get(eid)
            if stav is None or stav.state == "unavailable" or not self._fyzicke(zaznam):
                continue
            miestnost = self.nastavenie.miestnosti.get(er.async_get_effective_area_id(self.hass, zaznam))
            if miestnost and miestnost["hovori"]:
                najdene[eid] = miestnost["id"]
        return najdene

    def _povod(self, device_id: str | None) -> tuple[str, str | None]:
        """Odkiaľ žiadosť prišla a miestnosť, v ktorej sa dá povedať výsledok."""
        zariadenie = dr.async_get(self.hass).async_get(device_id) if device_id else None
        if zariadenie is None:
            return "aplikácia", None
        oblast = dr.async_get_effective_area_id(self.hass, zariadenie)
        if miestnost := self.nastavenie.miestnosti.get(oblast):
            return miestnost["nazov"], miestnost["id"] if miestnost["hovori"] else None
        zaznam = ar.async_get(self.hass).async_get_area(oblast) if oblast else None
        return (zaznam.name if zaznam else zariadenie.name_by_user or zariadenie.name or "neznáme miesto"), None

    def _meno(self, osoba_id: str) -> str:
        return next(o.meno for o in self.nastavenie.osoby if o.id == osoba_id)

    # --- správy ---------------------------------------------------------------------------------------

    async def _posli(self, telefon: str, sprava: str, nadpis: str | None = None, data: dict | None = None) -> bool:
        """Priamo do aplikácie, nie službou notify: tú vidia automatizácie aj denník a s ňou aj tajné značky."""
        try:
            await self.hass.data["mobile_app"]["notify"].async_send_message(
                sprava, target=[telefon], data=data or {}, **({"title": nadpis} if nadpis else {}))
        except Exception as e:                              # text chyby obsahuje označenie telefónu, preto len druh
            _LOGGER.warning("Telefón správu neprijal (%s)", type(e).__name__)
            return False
        return True

    async def povedz(self, miestnost: str | None, text: str, naliehave: bool = False) -> bool:
        """Povie vetu v miestnosti. True, len keď naozaj zaznela."""
        if not miestnost:
            return False
        try:
            odpoved = await self.hass.services.async_call(
                "script", POVEDZ, {"text": text, "miestnost": miestnost, "naliehave": naliehave},
                blocking=True, return_response=True)
        except Exception as e:
            _LOGGER.warning("Hlásenie v miestnosti sa nepodarilo (%s)", type(e).__name__)
            return False
        return bool((odpoved or {}).get("povedane"))

    async def _oznam(self, text: str, potvrdil: str | None) -> None:
        """Vlastník sa o každom vykonaní dozvie vždy, bez telefónu upozornením v Home Assistante."""
        vlastnici, telefony = {o.id for o in self.nastavenie.osoby if o.vlastnik}, self.telefony()
        poslane = {osoba: any([await self._posli(t, text, MENO) for t in telefony[osoba][1]])
                   for osoba in telefony if osoba in vlastnici or osoba == potvrdil}
        if not any(poslane.get(osoba) for osoba in vlastnici):
            persistent_notification.async_create(self.hass, text, title=MENO)

    # --- záznam ---------------------------------------------------------------------------------------

    def _zapis(self, ciel: zi.Ciel, odkial: str) -> dict:
        zaznam = {"kedy": dt_util.utcnow().isoformat(), "co": ciel.text, "entita": ciel.entita, "odkial": odkial,
                  "potvrdil": None, "vysledok": zi.CAKA}
        self.zaznamy = [*self.zaznamy, zaznam][-NAJVIAC_ZAZNAMOV:]
        self._uloz()
        return zaznam

    def _uloz(self) -> None:
        self._sklad.async_delay_save(lambda: {"ziadosti": [dict(z) for z in self.zaznamy]}, 1)

    def _uzavri(self, zaznam: dict, vysledok: str, potvrdil: str | None = None, kontext=None) -> None:
        zaznam.update(vysledok=vysledok, potvrdil=potvrdil)
        self._uloz()
        async_log_entry(self.hass, MENO, f"{zaznam['co']}. Odkiaľ: {zaznam['odkial']}. Potvrdenie: {potvrdil or 'žiadne'}. "
                        f"Výsledok: {vysledok}", DOMENA, zaznam["entita"], kontext)

    # --- žiadosť --------------------------------------------------------------------------------------

    async def prijmi(self, akcia: str, slovo: str, device_id: str | None, kontext) -> str:
        """Odpoveď pre človeka. Odmietnutie je výnimka zi.Odmietnutie s vetou."""
        odkial, miestnost = self._povod(device_id)
        ciel = zi.najdi(akcia, slovo, self._zaradenie(), self.hass.states.get, self.nastavenie)
        if akcia in zi.BEZ_POTVRDENIA:
            self.hass.async_create_task(self.vykonaj(ciel, self._zapis(ciel, odkial), miestnost, None, "netreba", kontext))
            rezim = zi.STAVY.get(ciel.sluzba.replace("alarm_control_panel.alarm_arm", "armed"))
            return f"{ROBIM[akcia]}: {ciel.meno}." + (f" Potom {rezim}." if rezim else "")
        telefony, tlacidla = self.telefony(), self.tlacidla()
        if not telefony and not tlacidla:
            raise zi.Odmietnutie(zi.NIKTO)
        z = self.ziadosti.prijmi(ciel, odkial, miestnost)
        z.zaznam = self._zapis(ciel, odkial)
        async_call_later(self.hass, zi.PLATNOST, partial(self._vyprsala, z))
        poslane, caka = await self._posli_ziadost(z, telefony)
        if not poslane and not caka and not tlacidla:
            self._nedorucena(z)
            raise zi.Odmietnutie(zi.NEDORUCENA)
        if caka and not poslane:
            self.hass.async_create_task(self._dorucenie(z, caka, bool(tlacidla)))
        for eid, kde in tlacidla.items():
            self.hass.async_create_task(self._ohlas(z, eid, kde))
        return zi.POSLANA if poslane or caka else zi.POSLANA_TLACIDLO

    def _zaradenie(self):
        try:
            return self._dom()
        except Exception:
            raise zi.Odmietnutie(zi.NEPOSUDENE) from None

    async def _posli_ziadost(self, z: zi.Ziadost, telefony: dict) -> tuple[bool, set]:
        """(niektorý telefón správu prijal, odoslania, ktoré ešte bežia)"""
        ulohy = []
        for osoba, (pouzivatel, jej) in telefony.items():
            znacky = self.ziadosti.pridaj_osobu(z, osoba, pouzivatel)
            data = {"tag": z.znacka_oznamu, "ttl": 0, "priority": "high", "timeout": zi.PLATNOST, "visibility": "secret",
                    "push": {"interruption-level": "time-sensitive"},
                    "actions": [{"action": znacky[True], "title": "Potvrdiť", "authenticationRequired": True},
                                {"action": znacky[False], "title": "Zamietnuť", "destructive": True}]}
            z.telefony += jej
            ulohy += [self.hass.async_create_task(
                self._posli(t, f"Odkiaľ prišla žiadosť: {z.odkial}. Platí minútu.", f"{z.ciel.text}?", data)) for t in jej]
        if not ulohy:
            return False, set()
        hotove, caka = await asyncio.wait(ulohy, timeout=DORUCENIE)
        return any(u.result() for u in hotove), caka

    async def _dorucenie(self, z: zi.Ziadost, caka: set, tlacidlo: bool) -> None:
        """Dom už povedal, že žiadosť posiela. Keď sa to napokon nepodarí, človek pri dverách to musí počuť."""
        if any(await asyncio.gather(*caka)):
            return
        if tlacidlo and self.ziadosti.caka(z):              # žiadosť platí ďalej, potvrdí sa tlačidlom
            await self.povedz(z.miestnost, zi.NEDORUCENA_TLACIDLO)
        elif not tlacidlo and self._nedorucena(z):
            await self.povedz(z.miestnost, zi.NEDORUCENA)

    def _nedorucena(self, z: zi.Ziadost) -> bool:
        zanikla = self.ziadosti.ukonci(z)
        if zanikla:
            self._uzavri(z.zaznam, "do telefónu sa ju nepodarilo poslať")
        return zanikla

    async def _ohlas(self, z: zi.Ziadost, tlacidlo: str, miestnost: str) -> None:
        """Tlačidlo platí, až keď pri ňom zaznelo, čo sa má stať a odkiaľ žiadosť prišla."""
        if await self.povedz(miestnost, f"Čaká žiadosť. {z.ciel.text}. Odkiaľ prišla: {z.odkial}. Ak súhlasíte, stlačte "
                             "tlačidlo.", naliehave=True):
            z.ohlasene.add(tlacidlo)

    @callback
    def _vyprsala(self, z: zi.Ziadost, _cas=None) -> None:
        if self.ziadosti.odober(z):                         # o potvrdenej už rozhodol človek, hoci sa ešte vykonáva
            self._uzavri(z.zaznam, "nikto nepotvrdil")
            self._zmaz_oznamy(z)
            self.hass.async_create_task(self.povedz(z.miestnost, zi.NEPOTVRDENA))

    def _zmaz_oznamy(self, z: zi.Ziadost) -> None:
        for telefon in z.telefony:
            self.hass.async_create_task(self._posli(telefon, "clear_notification", data={"tag": z.znacka_oznamu}))

    # --- potvrdenie -----------------------------------------------------------------------------------

    async def odpoved_z_telefonu(self, udalost) -> None:
        znacka, pouzivatel = udalost.data.get("action"), udalost.context.user_id
        if not isinstance(znacka, str) or not znacka.startswith(zi.PREDPONA):
            return
        telefony = self.telefony()
        najdene = self.ziadosti.podla_znacky(znacka, pouzivatel)
        if najdene is None:
            for telefon in {t for ucet, jej in telefony.values() if ucet == pouzivatel for t in jej}:
                await self._posli(telefon, "Táto žiadosť už neplatí. Ak to ešte treba, povedzte to znova.", MENO)
            return
        z, osoba, ano = najdene
        ucet = await self.hass.auth.async_get_user(pouzivatel)
        if telefony.get(osoba, (None,))[0] != pouzivatel or ucet is None or not ucet.is_active:
            _LOGGER.warning("Potvrdenie prišlo z účtu, ktorý už potvrdzovať nesmie")
            return
        await self._rozhodni(z, ano, osoba, self._meno(osoba), udalost.context)

    @callback
    def stlacene(self, udalost) -> None:
        """Fyzické tlačidlo vnútri. Potvrdí len jedinú čakajúcu žiadosť, o ktorej pri ňom dom už povedal."""
        eid, stary, novy = (udalost.data[k] for k in ("entity_id", "old_state", "new_state"))
        if udalost.context.user_id or udalost.context.parent_id:
            return                                          # zmenil to používateľ, automatizácia alebo skript, nie prst
        if stary is None or novy is None or "unavailable" in (stary.state, novy.state):
            return
        if novy.state in ("unknown", stary.state):
            return
        if eid.startswith("binary_sensor.") and (stary.state, novy.state) != ("off", "on"):
            return
        teraz = self.hass.loop.time()
        if teraz - self._stlacene.get(eid, -ODSKOK) < ODSKOK:
            return
        self._stlacene[eid] = teraz
        cakaju, miestnost = self.ziadosti.cakajuce(), self.tlacidla().get(eid)
        if not cakaju or miestnost is None:
            return
        if len(cakaju) > 1:
            praca = self.povedz(miestnost, "Čaká viac žiadostí a tlačidlom neviem, ktorú myslíte. Nič som nepotvrdila. "
                                "Potvrďte ich v telefóne alebo minútu počkajte.", naliehave=True)
        elif eid not in cakaju[0].ohlasene:
            praca = self.povedz(miestnost, "Najprv poviem, čo sa má stať, potom stlačte tlačidlo znova.", naliehave=True)
        else:
            praca = self._rozhodni(cakaju[0], True, None, f"tlačidlo {novy.name}", udalost.context)
        self.hass.async_create_task(praca)

    async def _rozhodni(self, z: zi.Ziadost, ano: bool, osoba: str | None, kto: str, kontext) -> None:
        if not self.ziadosti.ukonci(z):
            return
        self._zmaz_oznamy(z)
        if ano:
            await self.vykonaj(z.ciel, z.zaznam, z.miestnost, osoba, kto, kontext)
            return
        self._uzavri(z.zaznam, "zamietnutá", kto, kontext)
        await self.povedz(z.miestnost, "Žiadosť je zamietnutá, nič som neurobila.")

    # --- vykonanie ------------------------------------------------------------------------------------

    def _znova(self, ciel: zi.Ciel) -> str | None:
        """Tesne pred povelom ešte raz všetko overí. Vráti dôvod, prečo sa to neurobí."""
        stav = self.hass.states.get(ciel.entita)
        try:
            platny = stav is not None and ciel == zi.posud(ciel.akcia, ciel.entita, self._zaradenie(), stav, self.nastavenie)
        except zi.Odmietnutie as e:
            return str(e)
        return None if platny else zi.ZMENA

    async def vykonaj(self, ciel: zi.Ciel, zaznam: dict, miestnost: str | None, osoba: str | None, kto: str,
                      kontext) -> None:
        zaznam.update(vysledok=zi.VYKONAVA, potvrdil=kto)
        self._uloz()
        if dovod := self._znova(ciel):
            self._uzavri(zaznam, f"nevykonané: {dovod}", kto, kontext)
            if not await self.povedz(miestnost, dovod):
                await self._oznam(f"{ciel.text}: {dovod}", osoba)
            return
        self.hass.async_create_task(self._povel(ciel, kontext))
        await asyncio.sleep(PAUZA)
        stav = self.hass.states.get(ciel.entita)
        podarilo = stav is not None and zi.podari_sa(ciel.sluzba, stav.state)
        vysledok = zi.veta_o_stave(ciel.meno, stav.state if stav else "unavailable")
        if not podarilo:
            vysledok += " Skontrolujte to, prosím."
        self._uzavri(zaznam, vysledok, kto, kontext)
        # Kto čaká pri dverách, počuje výsledok hneď, aj keď upozornenie do telefónu mešká.
        nahlas = miestnost if not podarilo or ciel.akcia in zi.S_POTVRDENIM else None
        await asyncio.gather(self.povedz(nahlas, vysledok), self._oznam(
            f"{vysledok} Odkiaľ prišla žiadosť: {zaznam['odkial']}. Potvrdenie: {kto}.", osoba))

    async def _povel(self, ciel: zi.Ciel, kontext) -> None:
        domena, _, sluzba = ciel.sluzba.partition(".")
        try:
            await self.hass.services.async_call(domena, sluzba, {"entity_id": ciel.entita}, blocking=True, context=kontext)
        except Exception as e:                              # výsledok sa povie podľa stavu zariadenia
            _LOGGER.warning("Zariadenie povel neprijalo (%s)", type(e).__name__)


class Zamer(intent.IntentHandler):
    """Zámer pre slovenské vety aj nástroj pre AI."""

    def __init__(self, vybavenie: Vybavenie, typ: str, popis: str, akcie: dict):
        self.intent_type, self.description = typ, popis
        self._vybavenie, self._akcie = vybavenie, akcie

    @property
    def slot_schema(self) -> dict:
        return {probatio.Required("co", description="Čo treba urobiť."): probatio.In(list(self._akcie)),
                probatio.Optional("zariadenie", description=POPIS_ZARIADENIA): str}

    async def async_handle(self, intent_obj):
        # „ktore“ je len z viet: „otvor zadnú bránu“ má prívlastok a druh zariadenia zvlášť.
        sloty = {k: str(v["value"]) for k, v in self.async_validate_slots(intent_obj.slots).items() if v.get("value")}
        odpoved = intent_obj.create_response()
        try:
            odpoved.async_set_speech(await self._vybavenie.prijmi(
                sloty["co"], f"{sloty.get('ktore', '')} {sloty.get('zariadenie', '')}", intent_obj.device_id,
                intent_obj.context))
        except zi.Nenajdene as e:
            odpoved.async_set_error(intent.IntentResponseErrorCode.NO_VALID_TARGETS, str(e))
        except zi.Odmietnutie as e:
            odpoved.async_set_speech(str(e))
        return odpoved
