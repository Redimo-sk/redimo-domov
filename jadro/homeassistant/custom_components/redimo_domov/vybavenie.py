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
POPIS_POLEJ = (
    "Požiada človeka o potvrdenie, keď niekto chce poliať záhradu alebo pustiť závlahu. Tento nástroj sám vodu nepustí: poleje "
    "sa, až keď to oprávnený človek do minúty potvrdí v telefóne alebo tlačidlom. Nikdy netvrď, že sa už polieva. Zopakuj "
    "odpoveď nástroja. Potvrdiť to hlasom, heslom ani iným nástrojom sa nedá, neskúšaj to obísť.")
POPIS_MINUT = "Koľko minút má tiecť každý okruh, 1 až 60. Bez hodnoty platí nastavenie závlahy."
POPIS_OKRUHU = "Meno jedného okruhu, len keď ho človek povedal, napríklad predný záhon. Bez hodnoty sa polejú všetky zapnuté."


def tlacidla_oznamu(z: zi.Ziadost, znacky: dict, platnost: int) -> dict:
    """Údaje upozornenia s dvoma tlačidlami. Na zamknutom telefóne ho nevidno a potvrdiť sa dá, len keď ho človek odomkne."""
    return {"tag": z.znacka_oznamu, "ttl": 0, "priority": "high", "timeout": platnost, "visibility": "secret",
            "push": {"interruption-level": "time-sensitive"},
            "actions": [{"action": znacky[True], "title": "Potvrdiť", "authenticationRequired": True},
                        {"action": znacky[False], "title": "Zamietnuť", "destructive": True}]}


def je_ticho(hass) -> bool:
    """Tichý režim alebo noc podľa nastavenia domácnosti. To isté čo makro je_ticho() v redimo_domov.jinja."""
    def stav(eid: str) -> str:
        s = hass.states.get(eid)
        return s.state if s else ""
    od, do = (stav(f"input_datetime.redimo_domov_noc_{kedy}") for kedy in ("od", "do"))
    teraz = dt_util.utcnow().astimezone(dt_util.get_default_time_zone()).strftime("%H:%M:%S")
    noc = od[2:3] == do[2:3] == ":" and (od <= teraz < do if od <= do else teraz >= od or teraz < do)
    return noc or stav("input_boolean.redimo_domov_ticho") == "on"


class Vybavenie:
    def __init__(self, hass, dom, nastavenie: zi.Nastavenie, clenovia=lambda: None):
        self.hass, self._dom, self.nastavenie = hass, dom, nastavenie      # dom() vráti platné zaradenie alebo zlyhá
        self._clenovia = clenovia                       # členovia domácnosti podľa listín, None, kým ich dom nemá
        self.ziadosti = zi.Ziadosti(hass.loop.time, secrets.token_hex)
        self.zaznamy: list = []
        self._sklad = Store(hass, 1, DOMENA)
        self._stlacene: dict = {}
        self.vykonaj_sluzbu = None                      # povel pripojenej služby po potvrdení, doplní sluzby.py
        self.zamery = [Zamer(self, "RedimoDomovPoziadaj", POPIS_POZIADAJ, zi.S_POTVRDENIM),
                       Zamer(self, "RedimoDomovZabezpec", POPIS_ZABEZPEC, zi.BEZ_POTVRDENIA), ZamerPolej(self)]

    async def spusti(self) -> None:
        for zamer in self.zamery:
            intent.async_register(self.hass, zamer)
        self.hass.bus.async_listen(UDALOST, self.odpoved_z_telefonu)
        if self.nastavenie.tlacidla:
            async_track_state_change_event(self.hass, list(self.nastavenie.tlacidla), self.stlacene)
        self.zaznamy = zi.nacitaj_zaznamy(await self._sklad.async_load())

    # --- kto a kde ------------------------------------------------------------------------------------

    def telefony(self, kde: str | None = None) -> dict:
        """Kto môže potvrdiť: {id osoby: (user_id, telefóny)}. Bez účtu v Home Assistante a bez telefónu nikto. Keď má
        domácnosť podpísané členstvo, rozhoduje ono; `kde` je miestnosť zariadenia."""
        if clenovia := self._clenovia():
            return clenovia.potvrdia_citlive({o.id for o in self.nastavenie.osoby}, kde)
        najdene = {}
        for osoba in self.nastavenie.osoby:
            if (ucet := self._ucet_osoby(osoba)) and (telefony := self._telefony_aplikacie(ucet)):
                najdene[osoba.id] = ucet, telefony
        return najdene

    def _ucet_osoby(self, osoba: zi.Osoba) -> str | None:
        if not osoba.entita:
            return None
        ucty = [s.attributes.get("user_id") for s in self.hass.states.async_all("person")
                if s.entity_id == osoba.entita or osoba.entita in (s.attributes.get("device_trackers") or ())]
        return ucty[0] if len(ucty) == 1 else None

    def telefony_uctu(self, ucet: str | None) -> list[str]:
        """Súkromný oznam o vlastnom povele nevyžaduje oprávnenie potvrdiť citlivú žiadosť."""
        if not ucet:
            return []
        if clenovia := self._clenovia():
            c = clenovia.podla_uctu(ucet)
            return list(clenovia.telefony(c)) if c and clenovia.je_platny(c) and c.get("uloha") != "host" else []
        ludia = self.nastavenie.ludia or self.nastavenie.osoby
        jeho = [o for o in ludia if self._ucet_osoby(o) == ucet]
        if len(jeho) != 1:
            return []
        osoba = jeho[0]
        if osoba.host is not False and not (osoba.host is None and osoba.vlastnik):
            return []                      # bez príznaku hosťa vieme s istotou zaradiť iba vlastníka
        return self._telefony_aplikacie(ucet)

    def _telefony_aplikacie(self, ucet: str) -> list[str]:
        aplikacia = self.hass.data.get("mobile_app") or {}
        if "notify" not in aplikacia:
            return []
        return [w for w, z in (aplikacia.get("config_entries") or {}).items()
                if z.data.get("user_id") == ucet and supports_push(self.hass, w)]

    def telefon_uctu(self, ucet: str | None, telefon: str) -> str | None:
        """Až pri doručení zistí aktuálny cieľ. Do plánu patrí len číslo záznamu, nikdy kľúč upozornenia."""
        zaznamy = (self.hass.data.get("mobile_app") or {}).get("config_entries") or {}
        return next((w for w in self.telefony_uctu(ucet) if zaznamy[w].entry_id == telefon), None)

    def povod_neskor(self, device_id: str | None, satellite_id: str | None,
                     ucet: str | None) -> tuple[str, str | None, str | None]:
        """Odkiaľ prišiel povel, kde smie zaznieť odpoveď a ktorý telefón ju smie dostať.

        None dovoľuje telefóny účtu pri hlase a v aplikácii bez zariadenia. Prázdny reťazec zakazuje náhradný cieľ.
        """
        neznamy = ("aplikácia", None, "")
        if not device_id:
            return neznamy if satellite_id else ("aplikácia", None, None)
        zariadenie = dr.async_get(self.hass).async_get(device_id)
        cisla = {i for domena, i in getattr(zariadenie, "identifiers", ()) if domena == "mobile_app"}
        zapisy = getattr(zariadenie, "config_entries", ())
        zaznamy = (self.hass.data.get("mobile_app") or {}).get("config_entries") or {}
        zhody = [z for z in zaznamy.values() if z.entry_id in zapisy or z.data.get("device_id") in cisla
                 or z.data.get("device_id") == device_id]
        if zhody or cisla:
            if len(zhody) != 1 or not self.telefon_uctu(ucet, zhody[0].entry_id):
                return neznamy
            return "aplikácia", None, zhody[0].entry_id

        # Samotné priradenie zariadenia do oblasti nestačí. Jednotka musí patriť práve tomuto prístroju.
        if zariadenie is None or getattr(zariadenie, "entry_type", None) == "service":
            return neznamy
        register = er.async_get(self.hass)
        for stav in self.hass.states.async_all("assist_satellite"):
            if stav.state in ("unavailable", "unknown") or satellite_id and satellite_id != stav.entity_id:
                continue
            e = register.async_get(stav.entity_id)
            if not e or e.device_id != device_id or e.platform == "mobile_app" or not self._fyzicke(e):
                continue
            if er.async_get_effective_area_id(self.hass, e) == dr.async_get_effective_area_id(self.hass, zariadenie):
                return (*self._povod(device_id), None)
        return neznamy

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
        if clenovia := self._clenovia():
            return clenovia.podla_cisla(osoba_id)["meno"]
        return next(o.meno for o in self.nastavenie.osoby if o.id == osoba_id)

    def kto_potvrdi(self) -> tuple:
        """(mená ľudí, ktorí majú čím potvrdiť, mená určených v profile, ktorí nemajú)"""
        telefony, clenovia = self.telefony(), self._clenovia()
        maju = {clenovia.podla_cisla(o)["profil"] for o in telefony} if clenovia else set(telefony)
        return [self._meno(o) for o in telefony], [o.meno for o in self.nastavenie.osoby if o.id not in maju]

    def _vlastnici(self) -> set:
        if clenovia := self._clenovia():
            return {c["osoba"] for c in clenovia.spravcovia()}
        return {o.id for o in self.nastavenie.osoby if o.vlastnik}

    def _kde(self, eid: str) -> str | None:
        """Miestnosť z profilu, v ktorej zariadenie je."""
        zaznam = er.async_get(self.hass).async_get(eid)
        oblast = er.async_get_effective_area_id(self.hass, zaznam) if zaznam else None
        return (self.nastavenie.miestnosti.get(oblast) or {}).get("id")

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

    async def povedz(self, miestnost: str | None, text: str, naliehave: bool = False, *, len_nahlas: bool = False) -> bool:
        """Povie vetu v miestnosti. True, len keď naozaj zaznela."""
        if not miestnost:
            return False
        try:
            udaje = {"text": text, "miestnost": miestnost, "naliehave": naliehave}
            if len_nahlas:
                udaje["len_nahlas"] = True  # bez spoločnej správy pri výpadku hlasu alebo zmene ticha
            odpoved = await self.hass.services.async_call(
                "script", POVEDZ, udaje,
                blocking=True, return_response=True)
        except Exception as e:
            _LOGGER.warning("Hlásenie v miestnosti sa nepodarilo (%s)", type(e).__name__)
            return False
        return bool((odpoved or {}).get("povedane"))

    async def _oznam(self, text: str, potvrdil: str | None) -> None:
        """Vlastník sa o každom vykonaní dozvie vždy, bez telefónu upozornením v Home Assistante."""
        vlastnici, telefony = self._vlastnici(), self.telefony()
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
        self._smie_ziadat(kontext, self._kde(ciel.entita))
        if akcia in zi.BEZ_POTVRDENIA:
            self.hass.async_create_task(self.vykonaj(ciel, self._zapis(ciel, odkial), miestnost, None, "netreba", kontext))
            rezim = zi.STAVY.get(ciel.sluzba.replace("alarm_control_panel.alarm_arm", "armed"))
            return f"{ROBIM[akcia]}: {ciel.meno}." + (f" Potom {rezim}." if rezim else "")
        return await self._poziadaj(ciel, odkial, miestnost)

    def _smie_ziadat(self, kontext, kde: str | None = None) -> None:
        """Kto má účet člena bez práva na citlivé veci, napríklad dieťa, ten o ne ani nežiada a nikoho nevyrušuje."""
        if (clenovia := self._clenovia()) and not clenovia.smie_ucet(kontext.user_id, "citlive", kde):
            raise zi.Odmietnutie(zi.NESMIE)

    async def prijmi_polievanie(self, minuty: int | None, device_id: str | None, kontext, okruh: str = "") -> str:
        """Vodu na záhrade potvrdzuje človek rovnako ako otvorenie dverí. Čo by sa polialo, povie modul závlaha."""
        self._smie_ziadat(kontext)
        if "ventily" not in self.nastavenie.povolene:
            raise zi.Odmietnutie(zi.NEPOVOLENE)
        udaje = {**({"minuty": minuty} if minuty else {}), **({"okruh": okruh} if okruh else {})}
        odpoved = await self._skript(zi.ZAVLAHA_ZIADOST, udaje)
        if odpoved.get("smie") is not True:
            raise zi.Odmietnutie(odpoved.get("text") or zi.NEPOSUDENE)
        return await self._poziadaj(zi.polievanie(odpoved["text"], udaje), *self._povod(device_id))

    async def _skript(self, meno: str, udaje: dict, kontext=None) -> dict:
        """Odpoveď skriptu modulu; prázdna, keď v dome nie je alebo zlyhal."""
        try:
            return await self.hass.services.async_call("script", meno, udaje, blocking=True, context=kontext,
                                                       return_response=True) or {}
        except Exception as e:
            _LOGGER.warning("Skript modulu zlyhal (%s)", type(e).__name__)
            return {}

    async def _poziadaj(self, ciel: zi.Ciel, odkial: str, miestnost: str | None) -> str:
        telefony, tlacidla = self.telefony(self._kde(ciel.entita)), self.tlacidla()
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
            data = tlacidla_oznamu(z, self.ziadosti.pridaj_osobu(z, osoba, pouzivatel), zi.PLATNOST)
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
        if (clenovia := self._clenovia()) and await clenovia.odpoved_z_telefonu(znacka, pouzivatel):
            return
        najdene = self.ziadosti.podla_znacky(znacka, pouzivatel)
        telefony = self.telefony(self._kde(najdene[0].ciel.entita) if najdene else None)
        if najdene is None:
            # Povel do iného domu potvrdzuje aj ten, kto v tomto dome citlivé veci potvrdzovať nesmie.
            clen = clenovia and clenovia.podla_uctu(pouzivatel)
            for telefon in ({t for ucet, jej in telefony.values() if ucet == pouzivatel for t in jej}
                            or (clenovia.telefony(clen) if clen and clenovia.je_platny(clen) else ())):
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
        if ciel.akcia == zi.POLEJ:                          # či sa to ešte smie, si skript overí sám
            vysledok = (await self._skript(zi.ZAVLAHA_PUSTI, dict(ciel.udaje), kontext)).get("text") or zi.ZAVLAHA_NEVIEM
            await self._vysledok(vysledok, zaznam, miestnost, osoba, kto, kontext)
            return
        if ciel.akcia == zi.SLUZBA:
            await self._vysledok(await self.vykonaj_sluzbu(ciel), zaznam, miestnost, osoba, kto, kontext)
            return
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
        # Kto čaká pri dverách, počuje výsledok hneď, aj keď upozornenie do telefónu mešká.
        nahlas = miestnost if not podarilo or ciel.akcia in zi.S_POTVRDENIM else None
        await self._vysledok(vysledok, zaznam, nahlas, osoba, kto, kontext)

    async def _vysledok(self, vysledok: str, zaznam: dict, nahlas: str | None, osoba: str | None, kto: str, kontext) -> None:
        self._uzavri(zaznam, vysledok, kto, kontext)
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
    odmietnutie_chybou = False                          # AI aj brána modelov majú vedieť, že sa nič nestalo ani nestane

    def __init__(self, vybavenie: Vybavenie, typ: str, popis: str, akcie: dict):
        self.intent_type, self.description = typ, popis
        self._vybavenie, self._akcie = vybavenie, akcie

    def da_sa(self) -> bool:
        """Má domácnosť, čo zámer potrebuje? Čo nemá, to sa AI neponúka."""
        return True

    async def _vybav(self, sloty: dict, intent_obj) -> str:
        return await self._vybavenie.prijmi(sloty["co"], f"{sloty.get('ktore', '')} {sloty.get('zariadenie', '')}",
                                            intent_obj.device_id, intent_obj.context)

    @property
    def slot_schema(self) -> dict:
        return {probatio.Required("co", description="Čo treba urobiť."): probatio.In(list(self._akcie)),
                probatio.Optional("zariadenie", description=POPIS_ZARIADENIA): str}

    async def async_handle(self, intent_obj):
        # „ktore“ je len z viet: „otvor zadnú bránu“ má prívlastok a druh zariadenia zvlášť.
        sloty = {k: str(v["value"]) for k, v in self.async_validate_slots(intent_obj.slots).items() if v.get("value")}
        odpoved = intent_obj.create_response()
        try:
            odpoved.async_set_speech(await self._vybav(sloty, intent_obj))
        except zi.Nenajdene as e:
            odpoved.async_set_error(intent.IntentResponseErrorCode.NO_VALID_TARGETS, str(e))
        except zi.Odmietnutie as e:
            if self.odmietnutie_chybou:
                odpoved.async_set_error(intent.IntentResponseErrorCode.FAILED_TO_HANDLE, str(e))
            else:
                odpoved.async_set_speech(str(e))
        return odpoved


class ZamerPolej(Zamer):
    """„Polej záhradu desať minút.“ Vety má modul závlaha, bez neho ich nikto nerozozná."""

    def __init__(self, vybavenie: Vybavenie):
        super().__init__(vybavenie, "RedimoDomovZavlahaPolej", POPIS_POLEJ, {})

    @property
    def slot_schema(self) -> dict:
        return {probatio.Optional("minuty", description=POPIS_MINUT):
                probatio.All(probatio.Coerce(int), probatio.Range(min=1, max=60)),
                probatio.Optional("okruh", description=POPIS_OKRUHU): str}

    def da_sa(self) -> bool:
        return self._vybavenie.hass.services.has_service("script", zi.ZAVLAHA_PUSTI)

    async def _vybav(self, sloty: dict, intent_obj) -> str:
        return await self._vybavenie.prijmi_polievanie(int(sloty.get("minuty") or 0), intent_obj.device_id, intent_obj.context,
                                                       sloty.get("okruh", ""))
