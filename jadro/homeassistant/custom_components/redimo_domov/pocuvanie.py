"""Rozhovor bez opakovania oslovenia: po otázke hlasová jednotka počúva ďalej a prázdny prepis dom prizná.

Home Assistant nechá jednotku počúvať ďalej len po otázke, ktorú položila AI. Tu sa jej to isté povie aj po otázke od domu, a keď
si to človek vybral, po každej odpovedi. Každé počúvanie sa skončí samo najneskôr po 15 sekundách a bez oslovenia ich po sebe ide
len niekoľko, inak by sa televízor rozprával s AI dokola. Jednotka, ktorá pokračovať nevie, si príznak nevšíma a funguje ako
doteraz.

„Ticho“, „nič“ alebo „to je všetko“ sa ďalej nedostane: ani k zámerom, ani k AI. Smie len vypnúť budík, ktorý práve zvoní, a
skončiť rozhovor.

Zvuk ani slová človeka sa tu neukladajú. Posledná odpoveď domu ostane len v pamäti, aby AI po zlom prepise vedela, na čo sa
pýtala. Na zbernicu udalostí nejde, tú vidí každá integrácia.
"""
from __future__ import annotations

import inspect
import logging
import re
from dataclasses import dataclass

from homeassistant.components import conversation
from homeassistant.components.assist_pipeline import async_get_pipeline
from homeassistant.components.assist_satellite.entity import AssistSatelliteEntity
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er, intent

from .triedenie import _norm
from .vybavenie import je_ticho

_LOGGER = logging.getLogger(__name__)
VOLBA = "input_select.redimo_domov_pocuva_dalej"            # modul hlas; bez neho sa Home Assistantu do rozhovoru nič nemení
NIKDY, VZDY = "nikdy", "vždy"                               # tretia možnosť je „po otázke“
UDALOST = "redimo_domov_nerozumela"                         # čo na ňu dom povie, je v balíku modulu hlas
PO_OTAZKE_NAJVIAC, PO_ODPOVEDI_NAJVIAC = 8, 3               # koľko ráz po sebe sa smie počúvať bez oslovenia
ZNOVA = 60                                                  # sekúnd, kým sa smie „nerozumela som“ zopakovať
VIE_ZACAT = 2                                               # AssistSatelliteEntityFeature.START_CONVERSATION
MIESTNA = "conversation.home_assistant"                     # s ňou Home Assistant začať počúvať sám nedovolí
ZAMER_KONIEC = "RedimoDomovHlasKoniec"                      # modul hlas: vypne zvoniaci budík, inak nič
# Celá veta z týchto slov rozhovor skončí. „Ticho v obývačke“ ani „nič nesvieti“ medzi ne nepatria.
KONIEC = {"ticho", "nic", "uz nic", "nic viac", "uz nic viac", "to je vsetko", "to je uz vsetko", "staci", "uz staci", "dost",
          "koniec", "nechaj to", "nechaj to tak", "dakujem", "vdaka", "dakujem to je vsetko", "dakujem uz nic", "dakujem nic",
          "dakujem staci", "nie dakujem"}

# Čo povie integrácia rozhovoru, keď sa nedovolá na bránu modelov. Keď neodpovie len účet AI, vetu povie brána sama.
CHYBA_AI = "Error talking to API"
NEODPOVEDA = "Umelá inteligencia práve neodpovedá. Povely v dome fungujú ďalej."


def _slova(veta: str) -> str:
    return " ".join(re.findall(r"\w+", _norm(veta)))


def _zrozumitelne(vysledok, jazyk: str | None):
    """Anglickú chybu integrácie nahradí vetou. Každú inú odpoveď aj iný jazyk nechá tak."""
    odpoved = getattr(vysledok, "response", None)
    povie = (getattr(odpoved, "speech", None) or {}).get("plain") or {}
    if str(jazyk).startswith("sk") and povie.get("speech") == CHYBA_AI:
        odpoved.async_set_speech(NEODPOVEDA)
    return vysledok


@dataclass
class Rozhovor:
    kolo: int = 0                       # koľko ráz po sebe jednotka počúvala bez oslovenia
    pokracuje: bool = False             # najbližšie počúvanie patrí k tomuto rozhovoru
    zacula: bool = False                # v tomto počúvaní niekto hovoril
    koniec: bool = False                # človek povedal, že stačí
    bez_textu: bool = False
    odpoved: str = ""
    predtym: str = ""                   # na čo človek odpovedal, keď mu dom nerozumel; raz to dostane AI
    priznala: float = float("-inf")     # kedy naposledy povedala, že nerozumela


class Pocuvanie:
    def __init__(self, hass):
        self.hass, self._rozhovory = hass, {}

    def nasad(self) -> None:
        """Obalí tri funkcie Home Assistanta. Ktorá v ňom chýba alebo berie niečo iné, než poznáme, tá ostane, aká je."""
        for kde, meno, polia, obal in (
                (AssistSatelliteEntity, "_internal_on_pipeline_event", "self event", self._obal_udalosti),
                (conversation, "async_handle_sentence_triggers", "hass user_input chat_log", self._obal_viet),
                (conversation, "async_converse", "hass text conversation_id context language agent_id device_id satellite_id "
                                                 "extra_system_prompt", self._obal_rozhovoru)):
            povodna = getattr(kde, meno, None)
            if callable(povodna) and list(inspect.signature(povodna).parameters) == polia.split():
                setattr(kde, meno, obal(povodna))
            else:
                _LOGGER.warning("Tento Home Assistant má %s inak, než poznám. Rozhovor ostáva, aký v ňom je", meno)

    def _obal_udalosti(self, povodna):
        @callback
        def s_pokracovanim(jednotka, event):
            try:
                self._posud(jednotka, str(event.type), event.data or {})
            except Exception:
                _LOGGER.exception("Pokračovanie rozhovoru sa nedalo posúdiť, jednotka pokračuje bez neho")
            return povodna(jednotka, event)
        return s_pokracovanim

    # --- koniec rozhovoru, skôr než sa veta dostane k zámerom alebo k AI ---------------------------------------------

    def _obal_viet(self, povodna):
        """Prvé, kam ide veta z jednotky. Po otázke od AI ju Home Assistant pošle rovno do rozhovoru, preto treba aj ten."""
        async def s_koncom(hass, user_input, chat_log):
            if self._je_koniec(user_input.satellite_id, user_input.language, user_input.text):
                return await self._skonci(user_input.satellite_id, user_input.text, user_input.context)
            return await povodna(hass, user_input, chat_log)
        return s_koncom

    def _obal_rozhovoru(self, povodna):
        async def s_koncom(hass, text, conversation_id, context, language=None, agent_id=None, device_id=None, satellite_id=None,
                           extra_system_prompt=None):
            if self._je_koniec(satellite_id, language, text):
                odpoved = intent.IntentResponse(language=language)
                odpoved.async_set_speech(await self._skonci(satellite_id, text, context))
                return conversation.ConversationResult(response=odpoved, conversation_id=conversation_id)
            vysledok = await povodna(hass, text, conversation_id, context, language, agent_id, device_id, satellite_id,
                                     self._s_otazkou(satellite_id, extra_system_prompt))
            return _zrozumitelne(vysledok, language)
        return s_koncom

    def _je_koniec(self, satelit: str | None, jazyk: str | None, veta: str) -> bool:
        """Povedal človek hlasovej jednotke, že stačí? Písaných viet a iných jazykov sa to netýka."""
        return (bool(satelit) and str(jazyk).startswith("sk") and self.hass.states.get(VOLBA) is not None
                and _slova(veta) in KONIEC)

    async def _skonci(self, satelit: str, veta: str, kontext) -> str:
        """Čo sa na koniec povie: nič, alebo že budík je vypnutý. Bez modulu hlas sa len stíchne."""
        try:
            zaznam = er.async_get(self.hass).async_get(satelit)
            izba = er.async_get_effective_area_id(self.hass, zaznam) if zaznam else None
            odpoved = await intent.async_handle(self.hass, "conversation", ZAMER_KONIEC,
                                                {"preferred_area_id": {"value": izba}} if izba else {}, veta, kontext, "sk")
            return (odpoved.speech.get("plain") or {}).get("speech") or ""
        except Exception as e:
            _LOGGER.warning("Koniec rozhovoru sa vybavil bez modulu hlas (%s)", type(e).__name__)
            return ""

    def _s_otazkou(self, satelit: str | None, zadanie: str | None) -> str | None:
        """Po „nerozumela som“ sa začne nový rozhovor. AI sa priamo, a len raz, dozvie, na čo človek odpovedal."""
        r = self._rozhovory.get(satelit)
        if not zadanie or r is None or not r.predtym:
            return zadanie
        predtym, r.predtym = r.predtym[:300], ""
        return f"{zadanie} Človek pritom odpovedal na toto: {predtym}"

    # --- počúvať ďalej? ---------------------------------------------------------------------------------------------

    @callback
    def _posud(self, jednotka, druh: str, data: dict) -> None:
        r = self._rozhovory.setdefault(jednotka.entity_id, Rozhovor())
        if druh == "wake_word-end":
            r.pokracuje = False
        elif druh == "stt-start":
            r.kolo = r.kolo + 1 if r.pokracuje else 0
            r.pokracuje = r.zacula = r.koniec = r.bez_textu = False
        elif druh == "stt-vad-start":
            r.zacula = True
        elif druh == "stt-end":
            r.koniec = _slova(data["stt_output"]["text"]) in KONIEC
            r.priznala = float("-inf")
        elif druh == "intent-end":
            vystup = data["intent_output"]
            r.odpoved = str(((vystup["response"].get("speech") or {}).get("plain") or {}).get("speech") or "").strip()
            r.pokracuje = vystup["continue_conversation"] = self._dalej(jednotka, r, bool(vystup["continue_conversation"]))
        elif druh == "error":
            r.bez_textu = data.get("code") == "stt-no-text-recognized" and r.zacula
        elif druh == "run-end" and r.bez_textu:
            r.bez_textu = False
            self._nerozumela(jednotka, r)

    def _volba(self, jednotka) -> str | None:
        """„Nikdy“ platí pre každú jednotku. None: domácnosť voľbu nemá alebo jednotka nehovorí po slovensky a platí, čo robí
        Home Assistant sám."""
        volba = self.hass.states.get(VOLBA)
        if volba is None or volba.state != NIKDY and not self._po_slovensky(jednotka):
            return None
        return volba.state

    def _po_slovensky(self, jednotka) -> bool:
        return self._pipeline(jednotka).language.startswith("sk")

    def _pipeline(self, jednotka):
        return async_get_pipeline(self.hass, jednotka._resolve_pipeline())

    def _dalej(self, jednotka, r: Rozhovor, pyta_sa_ai: bool) -> bool:
        """Má jednotka po tejto odpovedi počúvať ďalej bez oslovenia?"""
        volba = self._volba(jednotka)
        if volba is None:
            return pyta_sa_ai
        if volba == NIKDY or r.koniec or not r.odpoved:
            return False
        if pyta_sa_ai or r.odpoved.endswith("?"):
            return r.kolo < PO_OTAZKE_NAJVIAC
        return volba == VZDY and r.kolo < PO_ODPOVEDI_NAJVIAC and not je_ticho(self.hass) and not self._hraje(jednotka)

    def _hraje(self, jednotka) -> bool:
        """Hrá v tej istej izbe televízor alebo hudba? Ich slová by jednotka brala ako reč človeka."""
        register = er.async_get(self.hass)

        def izba(eid: str) -> str | None:
            zaznam = register.async_get(eid)
            return er.async_get_effective_area_id(self.hass, zaznam) if zaznam else None
        tu = izba(jednotka.entity_id)
        return any(s.state in ("playing", "buffering") or s.state == "on" and s.attributes.get("device_class") == "tv"
                   for s in self.hass.states.async_all("media_player") if tu and izba(s.entity_id) == tu)

    def _nerozumela(self, jednotka, r: Rozhovor) -> None:
        """Niekto hovoril a prepis je prázdny. Povie sa to raz, po druhom raze za sebou je ticho. Otázku, ktorú položil iný
        modul, si vybaví on."""
        volba, teraz = self._volba(jednotka), self.hass.loop.time()
        if (volba is None or not self._po_slovensky(jednotka) or teraz - r.priznala < ZNOVA
                or getattr(jednotka, "_ask_question_future", None) is not None):
            return
        r.priznala = teraz
        r.pokracuje = (volba != NIKDY and r.kolo < PO_OTAZKE_NAJVIAC and bool(jednotka.supported_features & VIE_ZACAT)
                       and self._pipeline(jednotka).conversation_engine not in (None, MIESTNA))
        r.predtym = r.odpoved if r.pokracuje and r.kolo else ""
        self.hass.bus.async_fire(UDALOST, {"jednotka": jednotka.entity_id, "pocuva": r.pokracuje})
