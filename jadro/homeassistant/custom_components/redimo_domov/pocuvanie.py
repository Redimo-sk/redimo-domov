"""Hlasová jednotka po odpovedi vždy skončí; prázdny prepis dom prizná.

Home Assistant môže po otázke od AI nastaviť pokračovanie rozhovoru. Integrácia príznak zruší skôr, než s odpoveďou urobí čokoľvek
ďalšie, aby jednotka nikdy nepočúvala bez nového oslovenia.

„Ticho“, „nič“ alebo „to je všetko“ sa ďalej nedostane: ani k zámerom, ani k AI. Smie len vypnúť budík, ktorý práve zvoní, a
skončiť rozhovor.

Zvuk ani slová človeka sa tu neukladajú. Posledná odpoveď domu ostane len v pamäti, aby AI po zlom prepise vedela, na čo sa
pýtala. Na zbernicu udalostí nejde, tú vidí každá integrácia.

„Zopakuj to“ povie ešte raz, čo v tej istej miestnosti naposledy zaznelo: odpoveď jednotky alebo hlásenie domu, najviac desať
minút staré. Čo dom napísal do telefónu alebo čo sa niekto pýtal v aplikácii, sa sem vôbec nedostane, preto to nemôže prezradiť.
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
from homeassistant.helpers import device_registry as dr, entity_registry as er, intent

from .triedenie import _norm
_LOGGER = logging.getLogger(__name__)
VOLBA = "input_select.redimo_domov_pocuva_dalej"            # prítomnosť znamená, že je zapnutý modul hlas
UDALOST = "redimo_domov_nerozumela"                         # čo na ňu dom povie, je v balíku modulu hlas
ZNOVA = 60                                                  # sekúnd, kým sa smie „nerozumela som“ zopakovať
ZAMER_KONIEC = "RedimoDomovHlasKoniec"                      # modul hlas: vypne zvoniaci budík, inak nič
ZAMER_ZNOVA = "RedimoDomovHlasZnova"                        # vety má modul hlas
PAMATA_SI = 600                                             # sekúnd, kým sa posledná odpoveď smie zopakovať
CAKA_NAJVIAC = 20                                           # hlásení, o ktorých ešte nevieme, či zazneli
HLASENIE, ZAZNELO = "redimo_domov_povedz_izba", "redimo_domov_povedane"
NIC_NEZAZNELO = "Za posledných desať minút som tu nič nepovedala."
LEN_V_IZBE = "Zopakovať viem len to, čo zaznelo v miestnosti s hlasovou jednotkou."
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
    zacula: bool = False                # v tomto počúvaní niekto hovoril
    bez_textu: bool = False
    priznala: float = float("-inf")     # kedy naposledy povedala, že nerozumela


class Pocuvanie:
    def __init__(self, hass, miestnosti=dict):
        self.hass, self._rozhovory, self._miestnosti = hass, {}, miestnosti        # miestnosti() je oblasť → miestnosť z profilu
        self._zaznelo: dict = {}                    # miesto → (kedy, čo tam naposledy zaznelo)
        self._znova: dict = {}                      # miesto → čo sa tam práve opakuje, aby sa to nezapísalo ako nové
        self._hlasenia: dict = {}                   # (hlásenie, id miestnosti) → text, kým sa nevie, či zaznel

    def nasad(self) -> bool:
        """Obalí tri funkcie Home Assistanta; nezhoda jednej nesmie zastaviť ostatné."""
        vysledky = []
        for kde, meno, polia, obal in (
                (AssistSatelliteEntity, "_internal_on_pipeline_event", "self event", self._obal_udalosti),
                (conversation, "async_handle_sentence_triggers", "hass user_input chat_log", self._obal_viet),
                (conversation, "async_converse", "hass text conversation_id context language agent_id device_id satellite_id "
                                                 "extra_system_prompt", self._obal_rozhovoru)):
            vysledky.append(self._nasad(kde, meno, polia, obal))

        intent.async_register(self.hass, ZamerZnova(self))
        self.hass.bus.async_listen("call_service", self._hlasi)
        self.hass.bus.async_listen(ZAZNELO, self._ohlasene)
        return all(vysledky)

    @staticmethod
    def _nasad(kde, meno: str, polia: str, obal) -> bool:
        """Jednu vrstvu nasadí samostatne a prizná aj výnimku pri kontrole alebo zápise."""
        try:
            povodna = getattr(kde, meno, None)
            if callable(povodna) and list(inspect.signature(povodna).parameters) == polia.split():
                setattr(kde, meno, obal(povodna))
                return True
        except Exception:
            _LOGGER.exception("Ochranný obal %s sa nepodarilo nasadiť", meno)
            return False
        _LOGGER.warning("Tento Home Assistant má %s inak, než poznám. Ochranný obal sa nenasadil", meno)
        return False

    # --- zopakuj to ------------------------------------------------------------------------------------------------------

    def _miesto(self, eid: str | None = None, zariadenie: str | None = None) -> str | None:
        """Oblasť jednotky. Jednotka, ktorú nikto do oblasti nezaradil, je miestom sama pre seba."""
        if eid:
            zaznam = er.async_get(self.hass).async_get(eid)
            return (er.async_get_effective_area_id(self.hass, zaznam) or zaznam.device_id) if zaznam else None
        zaznam = dr.async_get(self.hass).async_get(zariadenie) if zariadenie else None
        return (dr.async_get_effective_area_id(self.hass, zaznam) or zariadenie) if zaznam else None

    def _zapamataj(self, miesto: str | None, text: str) -> None:
        if miesto and text and text not in (NIC_NEZAZNELO, self._znova.pop(miesto, None)):
            self._zaznelo[miesto] = self.hass.loop.time(), text

    @callback
    def _hlasi(self, udalost) -> None:
        """Text hlásenia pre jednu miestnosť. Či naozaj zaznel, povie až modul hlas."""
        d = udalost.data
        udaje = d.get("service_data") or {}
        ciele = udaje.get("entity_id") or []
        ciele = [ciele] if isinstance(ciele, str) else ciele
        if d.get("domain") != "script" or d.get("service") != HLASENIE and "script." + HLASENIE not in ciele:
            return
        udaje = udaje.get("variables") or udaje
        if udaje.get("hovor") and udaje.get("izba") and udaje.get("sprava"):
            self._hlasenia[str(udaje["hovor"]), udaje["izba"]] = str(udaje["sprava"])
            while len(self._hlasenia) > CAKA_NAJVIAC:
                self._hlasenia.pop(next(iter(self._hlasenia)))

    @callback
    def _ohlasene(self, udalost) -> None:
        d = udalost.data
        text = self._hlasenia.pop((str(d.get("hovor")), d.get("izba")), None)
        if text and d.get("ok") is True:
            self._zapamataj(next((o for o, m in self._miestnosti().items() if m["id"] == d["izba"]), None), text)

    def zopakuj(self, zariadenie: str | None) -> str:
        miesto = self._miesto(zariadenie=zariadenie)
        if miesto is None:
            return LEN_V_IZBE
        kedy, text = self._zaznelo.get(miesto, (float("-inf"), ""))
        if self.hass.loop.time() - kedy > PAMATA_SI:
            self._zaznelo.pop(miesto, None)
            return NIC_NEZAZNELO
        self._znova[miesto] = text
        return text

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
                vysledok = await self._skonci(user_input.satellite_id, user_input.text, user_input.context)
            else:
                vysledok = await povodna(hass, user_input, chat_log)
            if user_input.satellite_id and hasattr(vysledok, "continue_conversation"):
                vysledok.continue_conversation = False
            return vysledok
        return s_koncom

    def _obal_rozhovoru(self, povodna):
        async def s_koncom(hass, text, conversation_id, context, language=None, agent_id=None, device_id=None, satellite_id=None,
                           extra_system_prompt=None):
            if self._je_koniec(satellite_id, language, text):
                odpoved = intent.IntentResponse(language=language)
                odpoved.async_set_speech(await self._skonci(satellite_id, text, context))
                vysledok = conversation.ConversationResult(response=odpoved, conversation_id=conversation_id)
            else:
                vysledok = await povodna(hass, text, conversation_id, context, language, agent_id, device_id, satellite_id,
                                         extra_system_prompt)
                vysledok = _zrozumitelne(vysledok, language)
            if satellite_id:
                vysledok.continue_conversation = False
            return vysledok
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

    @callback
    def _posud(self, jednotka, druh: str, data: dict) -> None:
        # Home Assistant môže pokračovanie nastaviť po otázke AI. Zakážeme ho ešte pred každou ďalšou operáciou, aby ho
        # nevrátila ani chyba pri spracovaní odpovede.
        if druh == "intent-end":
            data["intent_output"]["continue_conversation"] = False
        r = self._rozhovory.setdefault(jednotka.entity_id, Rozhovor())
        if druh == "stt-start":
            r.zacula = r.bez_textu = False
        elif druh == "stt-vad-start":
            r.zacula = True
        elif druh == "stt-end":
            r.priznala = float("-inf")
        elif druh == "intent-end":
            vystup = data["intent_output"]
            odpoved = str(((vystup["response"].get("speech") or {}).get("plain") or {}).get("speech") or "").strip()
            self._zapamataj(self._miesto(jednotka.entity_id), odpoved)
        elif druh == "error":
            r.bez_textu = data.get("code") == "stt-no-text-recognized" and r.zacula
        elif druh == "run-end" and r.bez_textu:
            r.bez_textu = False
            self._nerozumela(jednotka, r)

    def _po_slovensky(self, jednotka) -> bool:
        return self._pipeline(jednotka).language.startswith("sk")

    def _pipeline(self, jednotka):
        return async_get_pipeline(self.hass, jednotka._resolve_pipeline())

    def _nerozumela(self, jednotka, r: Rozhovor) -> None:
        """Niekto hovoril a prepis je prázdny. Povie sa to raz, po druhom raze za sebou je ticho."""
        teraz = self.hass.loop.time()
        if (self.hass.states.get(VOLBA) is None or not self._po_slovensky(jednotka) or teraz - r.priznala < ZNOVA
                or getattr(jednotka, "_ask_question_future", None) is not None):
            return
        r.priznala = teraz
        self.hass.bus.async_fire(UDALOST, {"jednotka": jednotka.entity_id})


class ZamerZnova(intent.IntentHandler):
    """„Zopakuj to.“ AI ho ako nástroj nedostane, svoje odpovede pozná sama."""
    intent_type, description, slot_schema = ZAMER_ZNOVA, "Zopakuje, čo v miestnosti naposledy zaznelo.", {}
    platforms = {"redimo_domov"}

    def __init__(self, pocuvanie: Pocuvanie):
        self._pocuvanie = pocuvanie

    async def async_handle(self, intent_obj):
        odpoved = intent_obj.create_response()
        odpoved.async_set_speech(self._pocuvanie.zopakuj(intent_obj.device_id))
        return odpoved
