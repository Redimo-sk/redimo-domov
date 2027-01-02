"""Pokračovanie od AI sa vždy zruší. Samostatné okno smie povoliť len overený beh jednotky.

„Ticho“, „nič“ alebo „to je všetko“ sa ďalej nedostane: ani k zámerom, ani k AI. Smie len vypnúť budík, ktorý práve zvoní, a
skončiť rozhovor.

Pri povolenom priebehu sa prepis drží len do odpovede jednotky. Posledná odpoveď domu ostane len v pamäti, aby AI po zlom prepise vedela, na čo sa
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

from .okno import BEH, Okna
from .pravda import IZBA
from .rozhodca import Rozhodca
from .rozhovor import miestne
from .triedenie import DAR, NUDZA, OSOBNE, _norm, vola_o_pomoc

SUKROMNE = "To je súkromné. Pozrite sa, prosím, do telefónu."
VYCITKA = {"stale nesvieti", "stale to nesvieti", "stale nefunguje", "nefunguje to", "stale to nefunguje", "nesvieti to"}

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
    prepis: tuple | None = None
    priklad: str = ""
    zacula: bool = False                # v tomto počúvaní niekto hovoril
    bez_textu: bool = False
    priznala: float = float("-inf")     # kedy naposledy povedala, že nerozumela


class Pocuvanie:
    def __init__(self, hass, miestnosti=dict):
        self.hass, self._rozhovory, self._miestnosti = hass, {}, miestnosti        # miestnosti() je oblasť → miestnosť z profilu
        self._okna = Okna(hass, miestnosti, self._chran, KONIEC, self._nudza)
        self._pomoc = float("-inf")
        self._rozhodca = Rozhodca(hass.loop.time)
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

        if all(vysledky):
            try:
                from homeassistant.components.assist_pipeline import PipelineInput
            except ImportError:
                pass  # Bez samostatnej cesty pre prepis ostáva zákaz.
            else:
                self._nasad(PipelineInput, "execute", "self validate", self._okna.obal)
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
        return self._chran("", text)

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

    def _chran(self, otazka, odpoved):
        text = _norm(otazka + " " + odpoved)
        hostia = self.hass.states.get("input_boolean.redimo_domov_hostia")
        if (re.search(DAR, text) or hostia and hostia.state == "on" and (
                re.search(OSOBNE, text) or re.fullmatch(r"(?:dobre rano|zopakuj rano|co (?:ma|nas) (?:dnes|zajtra) caka)", _slova(otazka)))
                or re.search(r"\b(?:moje ulohy|moje plany|moje zdravie|moja diagnoza|moje lieky)\b", text)):
            return SUKROMNE
        return odpoved

    def _nudza(self) -> None:
        """Volanie o pomoc odovzdá blízkym najviac raz za dve sekundy, či prišlo po oslovení alebo v okne po odpovedi."""
        teraz = self.hass.loop.time()
        if teraz - self._pomoc > 2:
            self._pomoc = teraz
            try:
                self.hass.bus.async_fire("redimo_domov_nudza", {})
            except Exception:
                _LOGGER.warning("Upozornenie blízkym sa nepodarilo odovzdať")

    async def _vybav(self, satelit, jazyk, text, kontext, povodna):
        if (not jazyk or str(jazyk).startswith("sk")) and vola_o_pomoc(text):
            self._nudza()
            return NUDZA
        async def lokalne():
            if not jazyk or str(jazyk).startswith("sk"):
                dom = self.hass.data.get("redimo_domov")
                clenovia = getattr(dom, "clenovia", None)
                autor = divak = None
                filmy = getattr(dom, "filmy", None)
                zelanie = re.search(r"\bagent(?:ovi|a)\b", _norm(text))
                if not satelit and clenovia and (zelanie or filmy and filmy.nastavenie()):
                    c = clenovia.podla_uctu(getattr(kontext, "user_id", None))
                    divak = c["osoba"] if c else None
                    if zelanie:
                        autor = divak
                izba = next((m["id"] for m in self._miestnosti().values() if satelit and m.get("satelit") == satelit), None)
                return await miestne(dom, text, autor, kanal=satelit or "hlas", divak=divak, izba=izba)
            return None

        if not satelit:
            veta = await lokalne()
            return veta if veta is not None else await povodna()
        slova = _slova(text)

        async def vybav():
            if (veta := await lokalne()) is not None:
                return veta
            miesto = self._miesto(satelit)
            if self._je_koniec(satelit, jazyk, text):
                return await self._skonci(satelit, text, kontext)
            pravda = getattr(self.hass.data.get("redimo_domov"), "pravda", None)
            if pravda and str(jazyk).startswith("sk") and slova in VYCITKA:
                return pravda.skontroluj(miesto)
            token = IZBA.set(miesto)
            try:
                vysledok = await povodna()
            finally:
                IZBA.reset(token)
            if isinstance(vysledok, str):
                return self._chran(text, vysledok)
            odpoved = getattr(vysledok, "response", None)
            veta = ((getattr(odpoved, "speech", None) or {}).get("plain") or {}).get("speech")
            if veta and self._chran(text, veta) != veta:
                odpoved.async_set_speech(SUKROMNE)
            if hasattr(vysledok, "continue_conversation"):
                vysledok.continue_conversation = False
            return vysledok

        jednotky = {m.get("satelit") for m in self._miestnosti().values()} - {None, ""}
        if len(jednotky) > 1 and satelit in jednotky and slova and len(slova) <= 1024:
            return await self._rozhodca.odovzdaj(satelit, slova, vybav, kontext)
        return await vybav()

    def _obal_viet(self, povodna):
        async def s_koncom(hass, user_input, chat_log):
            return await self._vybav(user_input.satellite_id, user_input.language, user_input.text, user_input.context,
                                     lambda: povodna(hass, user_input, chat_log))
        return s_koncom

    def _obal_rozhovoru(self, povodna):
        async def s_koncom(hass, text, conversation_id, context, language=None, agent_id=None, device_id=None, satellite_id=None,
                           extra_system_prompt=None):
            vysledok = await self._vybav(satellite_id, language, text, context, lambda: povodna(
                hass, text, conversation_id, context, language, agent_id, device_id, satellite_id, extra_system_prompt))
            if isinstance(vysledok, str):
                odpoved = intent.IntentResponse(language=language)
                odpoved.async_set_speech(vysledok)
                return conversation.ConversationResult(response=odpoved, conversation_id=conversation_id)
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

    @callback
    def _posud(self, jednotka, druh: str, data: dict) -> None:
        # Home Assistant môže pokračovanie nastaviť po otázke AI. Zakážeme ho ešte pred každou ďalšou operáciou, aby ho
        # nevrátila ani chyba pri spracovaní odpovede.
        if druh == "intent-end":
            data["intent_output"]["continue_conversation"] = False
        r = self._rozhovory.setdefault(jednotka.entity_id, Rozhovor())
        odber = self.hass.data.get("redimo_domov_priebeh")
        if druh in ("stt-start", "error", "run-end"):
            r.prepis = None
        hodnotenie = getattr(self.hass.data.get("redimo_domov"), "rozhovor", None)
        okno = BEH.get()
        if okno and okno.satelit == jednotka.entity_id:
            if druh == "stt-vad-start":
                okno.rec = True
            if druh == "intent-progress" and data.get("tts_start_streaming"):
                okno.prud = True
            if druh == "error":
                okno.koniec = True
                self._okna.caka.pop(jednotka.entity_id, None)
            if okno.pocet and druh != "intent-end":
                r.bez_textu = False
                return
        if druh == "wake_word-end":
            vystup = data.get("wake_word_output") or {}
            self._rozhodca.zobudena(jednotka.entity_id, vystup.get("volume", vystup.get("rms")))
        elif druh == "run-end":
            self._rozhodca.budenia.pop(jednotka.entity_id, None)
        if druh == "stt-start":
            r.zacula = r.bez_textu = False
        elif druh == "stt-vad-start":
            r.zacula = True
        elif druh == "stt-end":
            r.priznala = float("-inf")
            veta = (data.get("stt_output") or {}).get("text")
            if odber and isinstance(veta, str) and 0 < len(veta) <= 2000:
                r.prepis = odber, veta
            if hodnotenie and hodnotenie.nastavenie("vyhodnotenie_hlasu") is True:
                from .rozhovor import SLOVA
                r.priklad = " ".join(s for s in _slova((data.get("stt_output") or {}).get("text", "")[:1024]).split()
                                     if s in SLOVA)
        elif druh == "intent-end":
            vystup = data["intent_output"]
            odpoved = str(((vystup["response"].get("speech") or {}).get("plain") or {}).get("speech") or "").strip()
            miesto = self._miesto(jednotka.entity_id)
            self._zapamataj(miesto, odpoved)
            prepis, r.prepis = r.prepis, None
            if odber and prepis and prepis[0] is odber and len(odpoved) <= 4000:
                try:
                    odber({"oblast": miesto, "pocula": prepis[1], "povedala": odpoved})
                except Exception:
                    _LOGGER.warning("Priebeh domu sa nepodarilo odoslať.")
            if hodnotenie:
                vysledok = vystup["response"]
                uspech = (vysledok.get("data") or {}).get("success") or []
                ciele = []
                for ciel in uspech[:64]:
                    eid = ciel.get("id")
                    stav = self.hass.states.get(eid) if eid and ciel.get("type") == "entity" else None
                    if stav and stav.state in ("on", "off", "closed", "open"):
                        ciele.append((eid, stav.state))
                chyba = vysledok.get("response_type") == "error" or _slova(odpoved).startswith(("nerozumela", "nerozumiem"))
                hodnotenie.statistika(r.priklad, chyba and not uspech, ciele)
                r.priklad = ""
            self._okna.po_odpovedi(jednotka, vystup, odpoved)
        elif druh == "error":
            r.bez_textu = data.get("code") == "stt-no-text-recognized" and r.zacula
        elif druh == "run-end" and r.bez_textu:
            r.bez_textu = False
            if hodnotenie:
                hodnotenie.statistika("", True, [])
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
