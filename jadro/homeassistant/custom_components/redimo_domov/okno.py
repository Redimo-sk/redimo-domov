"""Krátke pokračovanie na overenej jednotke. Vlastný prepis má iba odpoveď bez nástrojov."""
from __future__ import annotations

import asyncio
import inspect
import json
import re
from collections import Counter
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone

from homeassistant.helpers import device_registry as dr, entity_registry as er, intent

from . import svet
from .rozhovor import NASTAVENIE, slova, vybavi_doma
from .triedenie import NUDZA, vola_o_pomoc

BEH = ContextVar("redimo_domov_okno", default=None)
OSLOV = "Pri povele ma, prosím, najprv oslovte a zopakujte ho."
OTAZKA = "Na koľkú? Pred odpoveďou ma, prosím, znova oslovte."
CAS = re.compile(r"(?:(?:na|o) )?([01]?\d|2[0-3])(?:[:.]([0-5]\d))?")
HODINY = "nultú jednu druhú tretiu štvrtú piatu šiestu siedmu ôsmu deviatu desiatu jedenástu dvanástu".split()
POVEL = re.compile(r"\b(?:prosim|potrebujem|chcem|zelam|nech|nesmies|zakazujem|prestan|pomoc|pomoz|"
                   r"(?:ne)?(?:zapn|vypn|zasviet|zhas|rozsviet|otvor|otvar|zatvor|zavri|odomk|zamk|nastav|zmen|"
                   r"zrus|spust|zastav|pust|pridaj|uber|stis|zapis|povedz|pripomen|zabudni|zapamataj|zobud|"
                   r"ohrej|zakur|vypis|posli|daj|urob|sprav|vytvor|vymaz|prehr|zopakuj|zisti))")
ZADANIE = ("Posúď slovenskú vetu pre hlasovú asistentku. Pri cudzej reči medzi ľuďmi alebo z televízora vráť len "
           "[TICHO]. Pri povele, žiadosti, zákaze alebo želaní len [POVEL]. Pri pochybnosti nemlč. "
           "Na otázku odpovedz krátko po slovensky. Nemáš nástroje ani údaje o dome, nič nevykonávaj ani nesľubuj. "
           "Značky nikdy nevysvetľuj.")


def hodina(text):
    veta = text.lower().strip(" .!?")
    if m := CAS.fullmatch(veta):
        return f"{int(m[1]):02}:{m[2] or '00'}"
    for i, tvar in enumerate(HODINY):
        if veta in (tvar, "na " + tvar):
            return f"{i:02}:00"
    return None


def ozvena(text, odpoved):
    sl = Counter(slova(text).split())
    return bool(sl) and (sl & Counter(slova(odpoved).split())).total() * 5 >= sl.total() * 3


@dataclass
class Okno:
    satelit: str
    izba: str
    rozhovor: str
    zaciatok: float
    pocet: int = 0
    do: float = 0
    odpoved: str = ""
    koniec: bool = False
    prud: bool = False
    rec: bool = False
    kontext: object = None


class Okna:
    def __init__(self, hass, miestnosti, chran, konce, pomoc):
        self.hass, self.miestnosti, self.chran, self.konce, self.pomoc = hass, miestnosti, chran, konce, pomoc
        self.caka, self.budik = {}, {}
        self.strazene = set()
        self.tema = None

    def volba(self, meno):
        stav = self.hass.states.get("input_boolean.redimo_domov_" + meno)
        return stav.state if stav else None

    def nastavenie(self, meno):
        s = self.hass.states.get(NASTAVENIE)
        return s.attributes.get(meno) if s and s.state == "miestny" else None

    def ticho(self):
        # Nezaradený prehrávač môže byť práve tu. Pri neúplnom zozname radšej počkáme na oslovenie.
        ocakavane = self.nastavenie("prehravace")
        if not isinstance(ocakavane, list) or not ocakavane:
            return False
        prehravace = self.hass.states.async_all("media_player")
        if len(prehravace) > 256 or not set(ocakavane).issubset(s.entity_id for s in prehravace):
            return False
        teraz = datetime.now(timezone.utc)
        return all(s.state in ("off", "idle", "paused", "standby")
                   and (cas := getattr(s, "last_reported", None)) and 0 <= (teraz - cas).total_seconds() <= 900
                   for s in prehravace)

    def povolene(self, o):
        if (self.nastavenie("pocuvanie_po_odpovedi") is not True or self.volba("mlcat") != "on"
                or self.volba("okno_" + o.izba) != "on" or self.volba("praca") != "off"
                or self.volba("hostia") not in ("on", "off") or self.volba("prisne") not in ("on", "off")
                or self.hass.loop.time() - o.zaciatok >= 600):
            return False
        verzia = self.hass.states.get("input_text.redimo_domov_overena_" + o.izba)
        zaznam = er.async_get(self.hass).async_get(o.satelit)
        pristroj = dr.async_get(self.hass).async_get(zaznam.device_id) if zaznam and zaznam.device_id else None
        budiky = [s for s in self.hass.states.async_all("input_boolean")
                  if s.entity_id.startswith("input_boolean.redimo_domov_budik_zvoni_")]
        if self.nastavenie("budik") is not False and not budiky:
            return False
        return bool(verzia and verzia.state not in ("", "unknown", "unavailable")
                    and getattr(pristroj, "sw_version", None) == verzia.state and self.ticho()
                    and all(s.state == "off" for s in budiky))

    def po_odpovedi(self, jednotka, vystup, veta):
        o = BEH.get()
        if (not o or o.satelit != jednotka.entity_id or not veta or o.koniec or o.prud or not o.rec
                or vystup.get("conversation_id") != o.rozhovor or vystup["response"].get("response_type") == "error"
                or jednotka._ask_question_future is not None or not jednotka.supported_features & 2
                or not self.povolene(o)):
            return
        if o.pocet >= (3 if self.volba("prisne") == "on" or self.volba("hostia") == "on" else 12):
            return
        o.pocet += 1
        o.odpoved, o.do = veta[:1024], self.hass.loop.time() + 8
        self.strazene.add(o.satelit)
        self.caka[o.satelit] = o
        vystup["continue_conversation"] = True

    async def model(self, text, posledna=""):
        from homeassistant.helpers.aiohttp_client import async_get_clientsession

        brana = self.hass.data["redimo_domov"].hlas._brana()
        pokyn = ZADANIE
        if self.volba("hostia") != "off" or not self.ticho():
            pokyn += " Sú tu hostia alebo môže hrať televízor. Zvlášť pozorne odlíš cudziu reč."
        spravy = [{"role": "system", "content": pokyn}]
        if posledna:
            spravy.append({"role": "assistant", "content": posledna})
        spravy.append({"role": "user", "content": text})
        async with asyncio.timeout(6), async_get_clientsession(self.hass).post(
                brana["url"].rstrip("/").removesuffix("/v1") + "/v1/chat/completions",
                headers={"Authorization": "Bearer " + brana["api_key"]}, allow_redirects=False,
                json={"model": "kardea-auto", "messages": spravy, "max_tokens": 160, "stream": False}) as odpoved:
            if odpoved.status != 200:
                raise ValueError
            telo = bytearray()
            async for kus in odpoved.content.iter_chunked(4096):
                telo.extend(kus)
                if len(telo) > 32768:
                    raise ValueError
            return json.loads(telo)["choices"][0]["message"]["content"]

    def musi_odpovedat(self, text):
        meno = slova(self.nastavenie("meno") or "")
        return bool(POVEL.search(slova(text)) or (meno and f" {meno} " in f" {slova(text)} "))

    async def bez_mena(self, o, text):
        if not text.strip() or len(text) > 1024 or slova(text) in self.konce or ozvena(text, o.odpoved):
            return ""
        if self.musi_odpovedat(text) or (o.izba in self.budik and self.hass.loop.time() < self.budik[o.izba][1]):
            return OSLOV
        veta = await self.model(text, o.odpoved)
        if not self.povolene(o) or not veta.strip() or "[TICHO]" in veta.upper():
            return ""
        if "[POVEL]" in veta.upper():
            return OSLOV
        return self.chran(text, veta.strip())

    def nadviaz(self, o, text):
        if self.nastavenie("ina_izba") is not True or self.volba("ina_izba") != "on" or self.volba("hostia") != "off":
            self.tema = None
            return text
        teraz = self.hass.loop.time()
        # Medzi izbami prechádza len druh verejnej otázky. Novú krajinu alebo menu musí povedať človek.
        if self.tema:
            kedy, izba, druh = self.tema
            if izba != o.izba and teraz - kedy < 30 and slova(text).startswith("a "):
                prefix = {"ludia": "Koľko obyvateľov má ", "kurz": "Aký je kurz "}.get(druh)
                if prefix and svet.tema(prefix + slova(text)[2:]):
                    text = prefix + slova(text)[2:]
        tema = svet.tema(text)
        self.tema = (teraz, o.izba, tema[0]) if tema else None
        return text

    async def oslovena(self, o, text, povodna, rozhovor, pokyn):
        teraz = self.hass.loop.time()
        caka = self.budik.pop(o.izba, None)
        if vola_o_pomoc(text) or slova(text) in self.konce:
            o.koniec = True
        elif caka and caka[0] == o.rozhovor and teraz < caka[1]:
            if cas := hodina(text):
                oblast = next(k for k, m in self.miestnosti().items() if m.get("satelit") == o.satelit)
                try:
                    odpoved = await intent.async_handle(self.hass, "conversation", "RedimoDomovBudikNastav",
                                                        {"cas": {"value": cas}, "preferred_area_id": {"value": oblast}},
                                                        text, o.kontext, "sk")
                    return odpoved.speech["plain"]["speech"]
                except Exception:
                    return "Nastavenie budíka sa mi nepodarilo overiť."
            return None
        elif self.nastavenie("budik") is True and re.fullmatch(r"(?:nastav(?:te)?|daj) (?:mi )?budik", slova(text)):
            self.budik[o.izba] = o.rozhovor, teraz + 30
            return OTAZKA
        elif (self.nastavenie("mlcanie") is True and self.volba("mlcat") == "on"
              and len(text) <= 1024 and not self.musi_odpovedat(text) and not svet.tema(text) and not vybavi_doma(text)):
            try:
                if await self.model(text) == " ":
                    return ""
            except Exception:
                pass  # Pri neistote ostáva pôvodná cesta.
        return await povodna(self.nadviaz(o, text), rozhovor, pokyn)

    def obal(self, povodna):
        async def vykonaj(vstup, validate=False):
            satelit = vstup.satellite_id
            izba = next((m["id"] for m in self.miestnosti().values() if satelit and m.get("satelit") == satelit), None)
            if satelit in self.strazene and not izba and not vstup.wake_word_phrase:
                return
            if not izba or vstup.run.start_stage != "stt":
                return await povodna(vstup, validate=validate)
            predosle = self.caka.pop(satelit, None)
            bez = not vstup.wake_word_phrase
            if bez and not predosle:
                if satelit in self.strazene:
                    return
                return await povodna(vstup, validate=validate)
            rozhovor = vstup.session.conversation_id
            o = predosle if bez else Okno(satelit, izba, rozhovor, self.hass.loop.time())
            proces = getattr(vstup.run, "_processor", None)
            rozpoznaj = getattr(proces, "recognize_intent", None)
            if (not callable(rozpoznaj) or list(inspect.signature(rozpoznaj).parameters) !=
                    ["intent_input", "conversation_id", "conversation_extra_system_prompt"]):
                if not bez:
                    return await povodna(vstup, validate=validate)
                return
            miestny = vstup.run.pipeline.stt_engine == "stt.faster_whisper"
            if bez and (not miestny or o.rozhovor != rozhovor or o.izba != izba or self.hass.loop.time() >= o.do
                        or not self.povolene(o)):
                return
            o.koniec = not miestny
            o.kontext = vstup.run.context
            o.rec = False
            if bez:
                zvuk = vstup.stt_stream

                async def strazeny_zvuk():
                    async for kus in zvuk:
                        if self.hass.loop.time() >= o.do or not self.povolene(o):
                            o.koniec = True
                            return
                        yield kus

                vstup.stt_stream = strazeny_zvuk()

            async def otazka(conversation_id):
                return None

            async def veta(intent_input, conversation_id, conversation_extra_system_prompt):
                if bez and vola_o_pomoc(intent_input):
                    # Volanie o pomoc platí vždy, aj keď sa okno počas vety zavrelo, a blízki sa ho dozvedia ako po oslovení.
                    o.koniec = True
                    self.pomoc()
                    odpoved = NUDZA
                elif bez:
                    try:
                        odpoved = await self.bez_mena(o, intent_input) if o.rec and not o.koniec and self.povolene(o) else ""
                    except Exception:
                        odpoved = ""
                else:
                    odpoved = await self.oslovena(o, intent_input, rozpoznaj, conversation_id, conversation_extra_system_prompt)
                    if isinstance(odpoved, tuple):
                        return odpoved
                    if odpoved is None:
                        odpoved = "Budík som nenastavila. Skúste, prosím, celý povel znova."
                from homeassistant.components.assist_pipeline.default_pipeline import PipelineEvent, PipelineEventType
                vystup = {"conversation_id": rozhovor, "response": {"speech": {"plain": {"speech": odpoved}}},
                          "continue_conversation": False}
                vstup.run.process_event(PipelineEvent(PipelineEventType.INTENT_END, {"intent_output": vystup,
                                                                                   "processed_locally": True}))
                return odpoved, False

            if not str(vstup.run.pipeline.language).startswith("sk"):
                if not bez:
                    return await povodna(vstup, validate=validate)
                return
            proces.recognize_intent = veta
            if bez:
                proces._async_ask_for_command = otazka
            token = BEH.set(o)
            try:
                return await povodna(vstup, validate=validate)
            finally:
                BEH.reset(token)
        return vykonaj
