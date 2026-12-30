"""Povel na neskôr: „o dvadsať minút zhasni v kuchyni“. Keď sa v čase nepodarí, dom to povie tam, kde ho človek zadal.

Časovač Home Assistanta povel spustí v novom rozhovore a jeho odpoveď zahodí, o neúspechu by sa nikto nedozvedel. Tento nástroj
povel uloží, v čase ho pošle tomu istému agentovi z toho istého zariadenia, prečíta odpoveď a pri neúspechu to povie jednou vetou:
nahlas v izbe, inak, aj v nočnom tichu, správou do telefónu toho, kto ho zadal. Hosť dostane odpoveď len v izbe. Úspech sa nehlási.

Citlivé veci (zámok, brána, alarm, ventil, ohrev) sa neodkladajú, človek ich má urobiť sám a hneď. Po reštarte sa nič nevykoná
dodatočne: dom len prizná, čo zabudol.
"""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
from contextvars import ContextVar
from datetime import datetime, timedelta
from functools import partial

import probatio
from homeassistant.components import conversation
from homeassistant.components.assist_pipeline import async_get_pipeline
from homeassistant.core import Context, callback
from homeassistant.helpers import intent
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import ziadosti as zi
from .pravda import OVERENIA
from .straz import OTVARANIE
from .triedenie import _norm, podla_nazvu
from .vybavenie import MENO, Zamer, je_ticho

_LOGGER = logging.getLogger(__name__)
DOMENA = "redimo_domov"
ZNACKA = DOMENA + "_neskor"
NAJVIAC = 10                                    # odložených povelov naraz
NAJDLHSIE = 24 * 60                             # minút dopredu
CAKAJ = 60                                      # sekúnd na odpoveď agenta
PO_STARTE = 60                                  # hlasové jednotky sa po štarte ešte len pripájajú
ZNOVA = 600                                     # ako často skúsi povedať vetu, ktorú v nočnom tichu nebolo komu napísať
LEHOTA_OZNAMU = timedelta(hours=24)              # miesto sa uvoľní aj po odinštalovaní aplikácie
NEULOZENE = "Zmenu povelov sa mi nepodarilo bezpečne uložiť. Skontrolujte úložisko domu."
NEOVERENE = "dom nepotvrdil výsledok, skontrolujte stav zariadenia"
VYKONAVA = ContextVar("redimo_domov_neskor_vykonava", default=False)

# Doplnok spoločného triediča pre pomenovania povelov bez zariadenia.
VODA_A_OHREV = re.compile(r"\b(vod[aeuy]\b|vodou|ohrev|ohriev|zavlah|polej|poliat|zalej)")
# Odpoveď, ktorá priznáva neúspech, aj keď ju agent poslal ako bežnú vetu.
NEUSPECH = re.compile(r"\bne(podari|da sa|dalo|viem|mozem|smiem|nasl|poznam|reaguj|urobil|prijim|odpoved|ovladam|mam pristup)|"
                      r"\bchyb|\bnedostupn|\bnenaslo")

AKO = "Čo mám urobiť a o koľko minút? Povedzte napríklad: o dvadsať minút zhasni v kuchyni."
PRIDLHO = ("Povel viem odložiť najviac o 24 hodín. Na neskorší čas vám môžem nastaviť pripomienku, povedzte napríklad: pripomeň mi "
           "zajtra o ôsmej zapnúť práčku.")
CITLIVE = ("Zámky, brány, alarm, vodu ani ohrev na neskôr neodkladám, tie sa ovládajú len hneď a s vaším vedomím. Povedzte mi to, keď "
           "to bude treba.")
VELA = f"Odložených povelov mám už {NAJVIAC}, viac naraz nezvládnem. Niektorý najprv zrušte alebo počkajte, kým sa vykoná."
UZ_ODLOZENY = "Povel, ktorý som mala urobiť neskôr, znova neodkladám."
NEODPOVEDAL = "dom naň do minúty neodpovedal"
NESPRACOVAL = "dom ho nevedel spracovať"
NEVIEM = "neviem prečo"

POPIS_NESKOR = (
    "Urobí povel v dome neskôr, o určený počet minút, najviac o 24 hodín. Použi ho na každý povel, ktorý má dom urobiť neskôr, "
    "napríklad o dvadsať minút zhasni v kuchyni. Keď sa povel v tom čase nepodarí, dom to človeku povie sám. Zámky, brány, alarm, "
    "vodu ani ohrev neodloží. Teraz sa nič nezmení, netvrď, že je hotovo. Zopakuj odpoveď nástroja.")
POPIS_POVELU = "Povel tak, ako ho má dom urobiť, bez času, napríklad: zhasni svetlo v kuchyni."
POPIS_MINUT = "O koľko minút, napríklad 90 na hodinu a pol."
POPIS_CO = "Povie, aké povely má dom odložené na neskôr. Zopakuj odpoveď nástroja."
POPIS_ZRUS = "Zruší povely, ktoré mal dom urobiť neskôr a zadal ich ten istý človek. Zopakuj odpoveď nástroja."


def _cas(kedy: str) -> str:
    """„o 21:30“, na druhý deň „zajtra o 7:05“."""
    zona = dt_util.get_default_time_zone()
    cas, teraz = datetime.fromisoformat(kedy).astimezone(zona), dt_util.utcnow().astimezone(zona)
    return ("zajtra o " if cas.date() > teraz.date() else "o ") + f"{cas.hour}:{cas.minute:02d}"


def _kmene(text: str) -> set:
    return {slovo[:4] for slovo in re.findall(r"\w{3,}", _norm(text))}


def _prva_veta(text: str) -> str:
    veta = re.split(r"(?<=[.!?…])\s+", text.strip())[0].strip().rstrip(".!?…")
    return veta[:1].lower() + veta[1:]


def neuspech(odpoved, overenia=()) -> str | None:
    """Prečo sa povel nepodaril, podľa odpovede Home Assistanta alebo AI. None = podaril sa."""
    if odpoved is None:
        return NEODPOVEDAL
    druh = getattr(odpoved, "response_type", None)
    rec = str(((getattr(odpoved, "speech", None) or {}).get("plain") or {}).get("speech") or "")
    if getattr(druh, "value", druh) == "error" or getattr(odpoved, "failed_results", None) or NEUSPECH.search(_norm(rec)):
        return _prva_veta(rec) or NEVIEM
    # AI vracia len vetu. Ak prebehol obalený zámer, rozhoduje každé overenie, aj neúspešné.
    if overenia:
        return None if getattr(druh, "value", druh) == "action_done" and all(overenia) else NEOVERENE
    uspechy = getattr(odpoved, "success_results", None)
    if getattr(druh, "value", druh) == "action_done" and uspechy and all(getattr(c, "id", None) for c in uspechy):
        return None
    return NEOVERENE


class Neskor:
    def __init__(self, hass, domov):
        self.hass, self._domov = hass, domov
        self._sklad = Store(hass, 1, ZNACKA)
        self._planovane: dict = {}                      # id -> povel, ktorý čaká na svoj čas
        self._zamok = asyncio.Lock()
        self.zamery = [ZamerNeskor(self), ZamerNeskorCo(self), ZamerNeskorZrus(self)]

    async def spusti(self) -> None:
        ulozene = (await self._sklad.async_load() or {}).get("povely") or []
        for p in ulozene:
            # Aj starý záznam bez stavu stratil časovač. Po štarte už nikdy nespúšťame povel.
            if p.get("stav") != "oznam":
                if p.get("stav") == "vykonava":
                    veta = f"Po reštarte nepoznám výsledok odloženého povelu „{p['povel']}“. Skontrolujte zariadenie."
                else:
                    veta = (f"Po reštarte domu som odložený povel „{p['povel']}“ "
                            f"{_cas(p['kedy'])} neurobila, ak ho ešte treba, povedzte ho znova.")
                p = dict(p, stav="oznam", veta=veta)
            # Staršie oznámenia dostanú lehotu len raz. Reštart ju už neposunie.
            if "oznam_do" not in p:
                p = dict(p, oznam_do=(dt_util.utcnow() + LEHOTA_OZNAMU).isoformat())
            self._planovane[p["id"]] = p
        if ulozene:
            await self._uloz(self._planovane)
        for zamer in self.zamery:
            intent.async_register(self.hass, zamer)
        async_at_started(self.hass, self._po_starte)

    async def _uloz(self, nove: dict) -> None:
        """Zapíš celú novú snímku pod zámkom. Potvrdenie až po spätnom čítaní."""
        data = {"povely": list(nove.values())}
        try:
            await self._sklad.async_save(data)
            if await self._sklad.async_load() != data:
                raise OSError
        except Exception as e:
            _LOGGER.error("Zápis povelov na neskôr zlyhal (%s)", type(e).__name__)
            raise zi.Odmietnutie(NEULOZENE) from None
        self._planovane = nove

    # --- zadanie --------------------------------------------------------------------------------------------

    def _citlivy(self, povel: str) -> bool:
        """Kľúčové slovo alebo meno zariadenia, ktoré strážca zaradil medzi citlivé. Keď to nevie posúdiť, neodloží nič."""
        if OTVARANIE & podla_nazvu("script", povel) or VODA_A_OHREV.search(_norm(povel)):
            return True
        try:
            dom = self._domov.strazca.dom()
            slova = _kmene(povel)
            return any(k <= slova for eid in dom.druhy if OTVARANIE & zi.druhy_zariadenia(dom, eid)
                       for meno in [*zi._mena(dom, eid), eid.partition(".")[2]] if (k := _kmene(meno)))
        except Exception:
            raise zi.Odmietnutie(zi.NEPOSUDENE) from None

    def _agent(self, intent_obj) -> str | None:
        """Ten istý agent, ktorý povel prijal. Keď to Home Assistant nepovie, agent asistentky."""
        if agent := getattr(intent_obj, "conversation_agent_id", None):
            return agent
        try:
            return async_get_pipeline(self.hass, None).conversation_engine
        except Exception:
            return None

    async def odloz(self, povel: str, minuty: int, intent_obj) -> str:
        if VYKONAVA.get():
            raise zi.Odmietnutie(UZ_ODLOZENY)
        povel = " ".join(str(povel).split())
        if not povel or len(povel) > 200 or minuty < 1:
            raise zi.Odmietnutie(AKO)
        if self._citlivy(povel):
            raise zi.Odmietnutie(CITLIVE)
        if minuty > NAJDLHSIE:
            raise zi.Odmietnutie(PRIDLHO)
        satelit = getattr(intent_obj, "satellite_id", None)
        ucet = intent_obj.context.user_id
        v = self._domov.vybavenie
        odkial, izba, telefon = v.povod_neskor(intent_obj.device_id, satelit, ucet)
        if not izba and (telefon == "" or not ucet or not v.telefony_uctu(ucet)):
            raise zi.Odmietnutie("Neviem, kam vám oznámiť neúspech. Použite svoj telefón alebo hlasovú jednotku.")
        p = {"id": secrets.token_hex(6), "povel": povel, "kedy": (dt_util.utcnow() + timedelta(minutes=minuty)).isoformat(),
             "ucet": intent_obj.context.user_id, "izba": izba, "odkial": odkial, "zariadenie": intent_obj.device_id,
             "satelit": satelit, "agent": self._agent(intent_obj), "telefon": telefon,
             "povod": "hlas" if izba else "mobil", "stav": "caka"}
        async with self._zamok:
            if len(self._planovane) >= NAJVIAC:
                raise zi.Odmietnutie(VELA)
            await self._uloz({**self._planovane, p["id"]: p})
        async_call_later(self.hass, minuty * 60, partial(self._nadisiel, p["id"]))
        return f"Dobre, {_cas(p['kedy'])} urobím: {povel}. Keď sa to nepodarí, poviem to."

    # --- čo je naplánované -------------------------------------------------------------------------------------

    def _od_neho(self, p: dict, intent_obj) -> bool:
        """Zadal to ten istý človek? Bez účtu rozhoduje zariadenie alebo izba, z ktorej sa hovorí."""
        ucet = intent_obj.context.user_id
        if p["ucet"] or ucet:
            return p["ucet"] == ucet
        return bool(p["zariadenie"] and p["zariadenie"] == intent_obj.device_id)

    def _rozdel(self, intent_obj) -> tuple[list, list]:
        povely = sorted((p for p in self._planovane.values() if p["stav"] == "caka"), key=lambda p: p["kedy"])
        return [p for p in povely if self._od_neho(p, intent_obj)], [p for p in povely if not self._od_neho(p, intent_obj)]

    @staticmethod
    def _ini(ini: list) -> str:
        return f" Ďalšie odložené povely ({len(ini)}) zadal niekto iný." if ini else ""

    @staticmethod
    def _nic(ini: list) -> str:
        return ("Od vás na neskôr nemám nič." if ini else "Na neskôr nemám naplánované nič.") + Neskor._ini(ini)

    def co(self, intent_obj) -> str:
        jeho, ini = self._rozdel(intent_obj)
        if not jeho:
            return self._nic(ini)
        return "Na neskôr mám: " + "; ".join(f"{_cas(p['kedy'])} {p['povel']}" for p in jeho) + "." + self._ini(ini)

    async def zrus(self, intent_obj) -> str:
        async with self._zamok:
            jeho, ini = self._rozdel(intent_obj)
            if not jeho:
                return self._nic(ini)
            zrusene = {p["id"] for p in jeho}
            await self._uloz({k: p for k, p in self._planovane.items() if k not in zrusene})
        return (f"Zrušené, neurobím: {jeho[0]['povel']}." if len(jeho) == 1 else f"Zrušené, neurobím ani jeden z {len(jeho)} povelov."
                ) + self._ini(ini)

    # --- v čase ----------------------------------------------------------------------------------------------

    @callback
    def _nadisiel(self, id_: str, *_) -> None:
        self.hass.async_create_task(self._vykonaj(id_))

    async def _vykonaj(self, id_: str) -> None:
        async with self._zamok:
            p = self._planovane.get(id_)
            if not p or p["stav"] != "caka":
                return
            try:
                p = dict(p, stav="vykonava")
                await self._uloz({**self._planovane, id_: p})
            except zi.Odmietnutie:
                dovod = "dom nemohol uložiť začiatok vykonania"
            else:
                dovod = None
        if dovod is None:
            znak = VYKONAVA.set(True)
            zber = OVERENIA.set([])
            try:
                dovod = await self._skus(p)
            finally:
                OVERENIA.reset(zber)
                VYKONAVA.reset(znak)
        if dovod:
            veta = f"Odložený povel „{p['povel']}“ sa nepodaril: {dovod}."
            if dovod in (NEOVERENE, NEODPOVEDAL, NESPRACOVAL):
                veta = f"Odložený povel „{p['povel']}“ nemá potvrdený výsledok: {dovod}."
            await self._dokoncit(id_, veta)
        else:
            await self._dokoncit(id_, None)

    async def _dokoncit(self, id_: str, veta: str | None) -> None:
        """Pri chybe zopakuj len zápis stavu. Nikdy nezopakuj vykonaný povel."""
        async with self._zamok:
            nove = self._planovane.copy()
            if id_ not in nove:
                return
            if veta is None:
                del nove[id_]
            else:
                nove[id_] = dict(nove[id_], stav="oznam", veta=veta)
                nove[id_].setdefault("oznam_do", (dt_util.utcnow() + LEHOTA_OZNAMU).isoformat())
            try:
                await self._uloz(nove)
            except zi.Odmietnutie:
                if veta:
                    self._planovane = nove
                async_call_later(self.hass, ZNOVA, partial(self._zapis_znova, id_, veta))
                return
        if veta:
            await self._dorucit(id_)

    @callback
    def _zapis_znova(self, id_, veta, *_) -> None:
        self.hass.async_create_task(self._dokoncit(id_, veta))

    async def _skus(self, p: dict) -> str | None:
        try:
            if self._citlivy(p["povel"]):
                return "cieľ patrí medzi citlivé zariadenia"
            async with asyncio.timeout(CAKAJ):
                vysledok = await conversation.async_converse(
                    hass=self.hass, text=p["povel"], conversation_id=None, context=Context(user_id=p["ucet"]), language="sk",
                    agent_id=p["agent"], device_id=p["zariadenie"], satellite_id=p["satelit"])
                return neuspech(vysledok.response, OVERENIA.get())
        except TimeoutError:
            return NEODPOVEDAL
        except Exception as e:
            _LOGGER.warning("Odložený povel sa nepodarilo spustiť (%s)", type(e).__name__)
            return NESPRACOVAL

    # --- komu to povedať --------------------------------------------------------------------------------------

    async def _ohlas(self, p: dict) -> bool:
        """Over znova pôvod aj súčasné členstvo. Mobilné hlásenie nesmie zaznieť v izbe."""
        v = self._domov.vybavenie
        if v is None:
            return False
        ucet, veta = p["ucet"], p["veta"]
        _, izba, telefon = v.povod_neskor(p["zariadenie"], p.get("satelit"), ucet)
        if p.get("povod", "hlas") == "hlas" and izba and izba != "dom" and izba == p["izba"] and not je_ticho(self.hass):
            if await v.povedz(izba, veta, len_nahlas=True):
                return True
        if p.get("telefon") is not None:
            ciel = v.telefon_uctu(ucet, telefon) if telefon and telefon == p["telefon"] else None
            return bool(ciel and await v._posli(ciel, veta, MENO))
        if p.get("zariadenie") and not p.get("povod") and not izba:
            ciel = v.telefon_uctu(ucet, telefon) if telefon else None
            return bool(ciel and await v._posli(ciel, veta, MENO))
        for ciel in v.telefony_uctu(ucet):
            if await v._posli(ciel, veta, MENO):
                return True
        return False

    async def _dorucit(self, id_: str) -> None:
        p = self._planovane.get(id_)
        if not p or p["stav"] != "oznam":
            return
        if dt_util.utcnow() >= datetime.fromisoformat(p["oznam_do"]):
            _LOGGER.warning("Oznámenie o odloženom povele sa do 24 hodín nepodarilo doručiť. Povel sa nezopakuje.")
            await self._dokoncit(id_, None)
            return
        try:
            async with asyncio.timeout(CAKAJ):
                dorucene = await self._ohlas(p)
        except Exception as e:
            _LOGGER.warning("Oznámenie o povele počká (%s)", type(e).__name__)
            dorucene = False
        if dorucene:
            await self._dokoncit(id_, None)
        else:
            async_call_later(self.hass, ZNOVA, partial(self._znova, id_))

    @callback
    def _znova(self, id_: str, *_) -> None:
        self.hass.async_create_task(self._dorucit(id_))

    async def _po_starte(self, *_) -> None:
        for id_, p in self._planovane.items():
            if p["stav"] == "oznam":
                async_call_later(self.hass, PO_STARTE, partial(self._znova, id_))


class ZamerNeskor(Zamer):
    """Nástroj AI. Odmietnutie je chyba, aby AI ani brána modelov netvrdili, že sa povel stane."""
    odmietnutie_chybou = True

    def __init__(self, neskor: Neskor):
        super().__init__(None, "RedimoDomovNeskor", POPIS_NESKOR, {})
        self._neskor = neskor

    @property
    def slot_schema(self) -> dict:
        return {probatio.Required("povel", description=POPIS_POVELU): str,
                probatio.Required("minuty", description=POPIS_MINUT): probatio.Coerce(int)}

    async def _vybav(self, sloty: dict, intent_obj) -> str:
        try:
            minuty = int(float(sloty.get("minuty") or 0))
        except (ValueError, OverflowError):
            minuty = 0
        return await self._neskor.odloz(sloty.get("povel", ""), minuty, intent_obj)


class ZamerNeskorCo(Zamer):
    """„Čo máš naplánované?“ Vety má modul hlas, odpovedá aj bez účtu AI. Rovnaký nástroj má AI."""

    def __init__(self, neskor: Neskor, typ: str = "RedimoDomovHlasNeskorCo", popis: str = POPIS_CO):
        super().__init__(None, typ, popis, {})
        self._neskor = neskor

    @property
    def slot_schema(self) -> dict:
        return {}

    async def _vybav(self, sloty: dict, intent_obj) -> str:
        return self._neskor.co(intent_obj)


class ZamerNeskorZrus(ZamerNeskorCo):
    """„Zruš, čo si mala spraviť neskôr.“"""

    def __init__(self, neskor: Neskor):
        super().__init__(neskor, "RedimoDomovHlasNeskorZrus", POPIS_ZRUS)

    async def _vybav(self, sloty: dict, intent_obj) -> str:
        return await self._neskor.zrus(intent_obj)
