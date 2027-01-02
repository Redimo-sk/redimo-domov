"""Aplikácia Redimo Domov v telefóne a na tablete: zoznam zariadení a povely (docs/ROZHRANIE-APP.yaml).

Server aplikácie na stroji mozog o právach rozhodol podľa podpísaných listín. Tu sa pri každom povele rozhodne znova a
nezávisle: podľa snímky členov, strážcu a ponuky pre hlas. Povel z aplikácie preto nikdy neurobí viac než ten istý povel hlasom
a citlivé zariadenie ide tou istou žiadosťou do telefónu. Odpoveď hovorí, čo sa so zariadením naozaj stalo.

Povel z aplikácie nič nepovie nahlas: jeho kontext nesie pôvod POVOD a skripty modulov dostanú voľbu bez_hlasenia. Odpoveď
príde len do aplikácie. Poplach tým nestíchne, naliehavé hlásenie modul hlas povie vždy.
"""
from __future__ import annotations

import asyncio
import colorsys
import json
import logging
import math
import secrets
from dataclasses import dataclass
import re
import time
from types import SimpleNamespace

import probatio
from homeassistant.components import homeassistant as ponuka_ha, websocket_api
from homeassistant.core import Context, SupportsResponse
from homeassistant.helpers import entity_registry as er, intent

from . import app_volby
from . import pravda as pr
from . import straz as st
from . import ziadosti as zi
from .triedenie import BEZ_MENA, _norm, ocisti_meno, zobrazene_mena

_LOGGER = logging.getLogger(__name__)
DOMENA = "redimo_domov"
# Sekúnd na skutočný stav: bežné zariadenie a najviac čokoľvek, aj zámok, rádio či skript modulu. Čo sa dovtedy neukáže, na to
# odpoveď povie „zisťujem“ a výsledok ukáže obrazovka, len čo sa zariadenie ozve.
CAKAJ, NAJVIAC = 4, 5
CAKAJ_ROZHOVOR = 60
# Pôvod povelu v kontexte Home Assistanta (parent_id, tvar ULID). Podľa neho hlásenie modulu hlas nič nepovie nahlas.
POVOD = "0000000000000000000000APP0"
TICHO = {"bez_hlasenia": True}                  # voľba pre skript modulu, ktorý ju odovzdá ďalej
# Čo sa s povelom stalo. Server aplikácie posiela tento výsledok v poli stav_povelu.
VYKONANE, NEVYKONANE, CAKA, NEODPOVEDA, ZISTUJEM = "vykonane", "nevykonane", "caka", "neodpoveda", "zistujem"
CIASTOCNE, ODPOVED = "ciastocne", "odpoved"

SPINAC = {"zapni": (pr.ZAPNI, "turn_on"), "vypni": (pr.VYPNI, "turn_off")}
# Druh zariadenia → povel → zámer, podľa ktorého sa overí výsledok, a služba. Nič iné sa odtiaľto zavolať nedá.
POVELY = {**dict.fromkeys(("switch", "input_boolean", "fan", "humidifier"), SPINAC),
          "light": {**SPINAC, **dict.fromkeys(("jas", "biela", "farba"), (pr.SVETLO, "turn_on"))},
          "cover": {"otvor": (pr.ZAPNI, "open_cover"), "zatvor": (pr.VYPNI, "close_cover"), "zastav": (None, "stop_cover"),
                    "poloha": (pr.POLOHA, "set_cover_position")},
          "climate": {"teplota": (pr.TEPLOTA, "set_temperature")},
          "scene": {"spusti": (pr.ZAPNI, "turn_on")},
          **dict.fromkeys(("button", "input_button"), {"spusti": (pr.ZAPNI, "press")})}
# Prehrávač nemusí vedieť všetko: kto sa nedá vypnúť, ten sa aspoň pozastaví. Čísla sú bity MediaPlayerEntityFeature.
ZVUK = {"zapni": ((128, "turn_on"), (16384, "media_play")),
        "vypni": ((256, "turn_off"), (1, "media_pause"), (4096, "media_stop")),
        "pust": ((16384, "media_play"),), "dalsia": ((32, "media_next_track"),), "hlasitost": ((4, "volume_set"),)}
# Tlačidlo ovládača televízora → (bity, ktoré musí prehrávač mať všetky, služba). Ktoré má, ukáže aplikácia podľa toho istého.
TV_KLAVESY = {"tv_hlasnejsie": ((4, "volume_up"), (1024, "volume_up")), "tv_tichsie": ((4, "volume_down"), (1024, "volume_down")),
              "tv_stlmit": ((8, "volume_mute"),), "tv_program_dalej": ((32, "media_next_track"),),
              "tv_program_spat": ((16, "media_previous_track"),), "tv_prehrat": ((16385, "media_play_pause"),),
              "tv_zdroj": ((2048, "select_source"),)}
# Povel s hodnotou: jej meno v službe a meno, pod ktorým ju overuje pravda.py. Biela je v kelvinoch, farba uhol odtieňa.
S_HODNOTOU = {"jas": ("brightness_pct", "brightness"), "teplota": ("temperature", "temperature"),
              "hlasitost": ("volume_level", ""), "poloha": ("position", "position"),
              "biela": ("color_temp_kelvin", "temperature"), "farba": ("hs_color", "color")}
ROZSAH = {"biela": (1000, 20000), "farba": (0, 360)}    # presný rozsah žiarovky stráži server aplikácie, tu len zmysel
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
TELEFON = "device_tracker.redimo_domov_telefon_"        # rovnakú má kardea_app.py
STAVY_TELEFONU = ("home", "not_home", "unavailable")

HOTOVO = "Hotovo."
TABLET = "Toto zo spoločného tabletu nejde. Urobte to, prosím, vo svojom telefóne."
NEZNAM = "Tento povel zariadenie nepozná."
ZLYHALO = "Nepodarilo sa mi to urobiť. Skúste to, prosím, o chvíľu znova."
ESTE = "Zisťujem, ako to dopadlo. Výsledok uvidíte na obrazovke."
BEZ_ROZHOVORU = "Rozhovor v aplikácii má len ten, kto smie ovládať celý dom. Doma sa môžete opýtať nahlas."
BEZ_ODPOVEDE = "Teraz neviem odpovedať. Skúste to, prosím, o chvíľu znova."

# --- písaná veta s plánom ---------------------------------------------------------------------------
CAKAJ_PLAN = 20                                 # sekúnd na plán; s povelmi sa odpoveď zmestí do čakania servera aplikácie
# Povely, ktoré smie AI naplánovať, a ako ich povie človeku. Budík, nákup, polievanie, alarm a ohrev sa odtiaľto nedajú.
SLOVOM = {"zapni": "zapnúť", "vypni": "vypnúť", "jas": "nastaviť jas", "otvor": "otvoriť", "zatvor": "zatvoriť",
          "zastav": "zastaviť", "poloha": "nastaviť polohu", "teplota": "nastaviť teplotu", "spusti": "spustiť", "pust": "pustiť",
          "dalsia": "ďalšia skladba na", "hlasitost": "nastaviť hlasitosť", "odomkni": "odomknúť", "zamkni": "zamknúť"}
# Voda, závlaha, zdroj tepla, súkromie, nahrávanie, siréna, alarm, kamery a mikrofóny sa z rozhovoru neovládajú nikdy.
NEOVLADA_DOMENY = {"script", "scene", "button", "input_button", "valve", "water_heater", "siren", "alarm_control_panel", "camera", "assist_satellite"}
NEOVLADA_DRUHY = {"ventily", "ohrev", "alarm", "kamery"}
VOLBY = {"button": r"identify|identifik|blik|locate", "text": r"label|stitok|popis|displej|display",
         "switch": r"led|indikator|indicator|podsviet|backlight|casovac|timer",
         "number": r"casovac|timer|trvanie|duration|jas|brightness|stupen|level|delay|oneskoren",
         "select": r"stupen|level|rychlost|speed|rezim|mode|efekt|effect|farba|color|casovac|timer"}
SUKROMIE = re.compile(r"\b(?:mikrof|microphone|mic\b|sukrom|privacy|nahrav|record|siren)")
VODA = re.compile(r"zavlah|zavlaz|poliev|zalieva|irrigat|sprinkl|water|vod[aynuoe]|cerpad|pump|ventil|valve")

NIC = "Z tejto vety som neurobila nič."
Z_ROZHOVORU = "Toto sa z rozhovoru neovláda. Urobte to tlačidlom v aplikácii alebo priamo na zariadení."
POTVRD = "Pred vykonaním potvrďte, prosím: {co}. Bez potvrdenia do minúty neurobím nič."
NEPLATI = "Potvrdenie platí len minútu a už neplatí. Nič som neurobila, napíšte to, prosím, znova."
BEZ_PLANU = "Vetu sa nepodarilo bezpečne naplánovať, preto som nič neurobila. Skúste to o chvíľu alebo použite tlačidlá v aplikácii."
NEPOZNAM = "Také zariadenie tento človek nevidí. Nehádaj, opýtaj sa ho, ktoré myslí."
PRIVELA = f"V jednej vete je najviac {st.NAJVIAC_KROKOV} povelov. Ďalšie nezapisuj a povedz to človeku."
ZAPISANE = "Zapísané do plánu. Zatiaľ sa nič nestalo, o pláne rozhodne dom."
MIMO_PLANU = "Tento nástroj platí len pri plánovaní písanej vety."
# Čo si AI v rozhovore zapamätá namiesto svojho plánu.
PAMAT_VYSLEDOK, PAMAT_NIC, PAMAT_CAKA = ("Skutočný výsledok plánu:", "Z plánu sa nevykonalo nič:",
                                         "Plán čaká na potvrdenie človeka, zatiaľ sa nič nestalo.")


class VypadokAI(Exception):
    """Účet AI odpovedal chybou."""


@dataclass(frozen=True)
class Cakajuce:
    """Plán, ktorý človek ešte potvrdí v tom istom rozhovore do času `do`."""
    potvrdenie: str
    kroky: tuple
    konverzacia: str | None
    agent: str
    do: float


def _rgb(uhol: float, sytost=100) -> tuple:
    """Farba s týmto odtieňom a sýtosťou, podľa nej pravda.py overí, či ju svetlo naozaj má."""
    return tuple(round(x * 255) for x in colorsys.hsv_to_rgb(uhol % 360 / 360, sytost / 100, 1))


def zvuk_sedi(akcia: str, hodnota, teraz) -> bool:
    """Urobil prehrávač, čo mal? Či naozaj hrá ďalšia skladba, hovoriť nemusí, preto sa to netvrdí ani nevyvracia."""
    if akcia == "hlasitost":
        return abs((pr._cislo(teraz.attributes.get("volume_level")) or 0) - hodnota / 100) <= 0.03      # stupne reproduktora
    hra = teraz.state in ("playing", "buffering")
    return {"pust": hra, "vypni": not hra and (teraz.state != "on"), "zapni": hra or teraz.state in ("on", "idle", "paused")
            }.get(akcia, True)


def vysledok_vety(odpoved: dict) -> str:
    """Výsledok písanej vety podľa zariadení, ktoré overila pravda.py. Odpoveď bez zariadení netvrdí, že sa niečo vykonalo."""
    if odpoved.get("response_type") == "error":
        return NEVYKONANE
    data = odpoved.get("data") if isinstance(odpoved.get("data"), dict) else {}
    dobre, zle = (bool(data.get(k)) for k in ("success", "failed"))
    return CIASTOCNE if dobre and zle else NEVYKONANE if zle else VYKONANE if dobre else ODPOVED


class Aplikacia:
    def __init__(self, hass, domov, spi=asyncio.sleep):
        self.hass, self._domov, self._spi, self._telefony = hass, domov, spi, set()

        self._caka_sprava = {}
        hass.services.async_register(DOMENA, "spravy", self._spravy, supports_response=SupportsResponse.OPTIONAL)
        self._potvrdenia: dict = {}                     # osoba → Cakajuce, najviac jeden plán na človeka
        self.zamery = [ZamerDom(self), ZamerPovel(self)]
        for z in self.zamery:
            intent.async_register(hass, z)

    async def _spravy(self, volanie):
        """Súkromný odber. Po uplynutí lehoty už oneskorená odpoveď nesmie správu doručiť druhý raz."""
        posli = self.hass.data.get("redimo_domov_spravy")
        if not posli or len(self._caka_sprava) >= 20:
            return {"prijali": []}
        id = secrets.token_hex(16)
        vysledok = asyncio.get_running_loop().create_future()
        self._caka_sprava[id] = (posli, vysledok)
        try:
            data = {k: volanie.data[k] for k in ("text", "znacka", "osoby", "sukromne", "potichu", "tlacidla")}
            posli({**data, "poziadavka": id})
            return {"prijali": await asyncio.wait_for(vysledok, 5)}
        except TimeoutError:
            return {"prijali": []}
        finally:
            self._caka_sprava.pop(id, None)

    # --- čo dom má ------------------------------------------------------------------------------------

    def _smie_hlas(self, eid: str) -> bool:
        return ponuka_ha.async_should_expose(self.hass, "conversation", eid)

    def _oblast(self, eid: str) -> str | None:
        zaznam = er.async_get(self.hass).async_get(eid)
        return er.async_get_effective_area_id(self.hass, zaznam) if zaznam else None

    def _skupiny(self, dom):
        skupiny = {}
        for eid, e in dom.entity.items():
            if e.get("device_id"):
                skupiny.setdefault(e["device_id"], []).append(eid)
        return skupiny

    def _volby(self, dom, skupina, izba):
        """Len miestne nastavenia toho istého prístroja. Citlivý súrodenec vyradí celý prístroj."""
        if len(skupina) > 128:
            return {}
        for eid in skupina:
            z = dom.zariadenia.get(dom.entity[eid].get("device_id"), {})
            meno = _norm(f"{dom.meno(eid)} {eid} {z.get('name')} {z.get('model')}")
            if (zi.druhy_zariadenia(dom, eid) or eid.startswith(("camera.", "assist_satellite.", "microphone."))
                    or SUKROMIE.search(meno) or app_volby.NEBEZPECNE.search(meno) or VODA.search(meno)):
                return {}
        von = {}
        for eid in skupina:
            e = dom.entity[eid]
            if (e.get("hidden_by") or e.get("disabled_by") or e.get("entity_category") not in (None, "config")
                    or self._domov.vybavenie._kde(eid) != izba or eid not in dom.atributy):
                continue
            domena = eid.partition(".")[0]
            if domena not in VOLBY:
                continue
            # Neznáme tlačidlo môže obnoviť výrobné nastavenia, text môže obsahovať heslo.
            nazov = ocisti_meno(dom.meno(eid))
            if nazov and re.search(r"\b(?:" + VOLBY[domena] + ")", _norm(nazov)):
                von[eid] = nazov
        return von

    def zariadenia(self, inventar=None) -> dict:
        """{entita: popis} toho, čo človek v dome vidí. Komu to ukázať, rozhodne server aplikácie podľa práv.

        Vypínač so všeobecným menom (Switch 1) sa volá podľa miestnosti a kanála. Je to len názov v zozname: citlivosť a ponuka pre
        hlas sa počítajú z pôvodného mena a do registra Home Assistanta sa nič nezapisuje."""
        v = self._domov.vybavenie
        dom, von = v._zaradenie(), {}
        for eid in dom.atributy:
            domena = eid.partition(".")[0]
            if domena not in UKAZAT or not dom.bezna(eid) or domena in SNIMACE and dom._trieda(eid) not in SNIMACE[domena]:
                continue
            citlive = bool(zi.druhy_zariadenia(dom, eid))
            von[eid] = {"nazov": ocisti_meno(dom.meno(eid)) or BEZ_MENA, "izba": v._kde(eid), "citlive": citlive,
                        "hlas": not citlive and self._smie_hlas(eid),
                        "ziadosti": [a for a in ZIADOSTI.get(domena, ()) if citlive and self._da_sa(a, eid, dom)]}
        vypinace = [eid for eid in von if eid.startswith("switch.")]
        for eid, nazov in zobrazene_mena([self._vypinac(dom, eid, vypinace) for eid in vypinace]).items():
            von[eid]["nazov"] = nazov
        for cislo, skupina in self._skupiny(dom).items():
            prvky = [e for e in skupina if e in von and von[e]["hlas"] and e.partition(".")[0] in POVELY.keys() | {"media_player"}]
            if prvky and len({von[e]["izba"] for e in prvky}) == 1:
                izba = von[prvky[0]]["izba"]
                volby = self._volby(dom, skupina, izba)
                for eid in prvky:
                    if volby and eid not in volby and von[eid]["izba"] == izba:
                        von[eid]["volby"] = volby
            if inventar is not None:
                entity = [e for e in skupina if not any(dom.entity[e].get(k) for k in ("hidden_by", "disabled_by", "entity_category"))]
                if entity:
                    z = dom.zariadenia.get(cislo, {})
                    hlavna = next((e for e in entity if e in von), entity[0])
                    meno = z.get("name_by_user") or z.get("name") or dom.meno(hlavna)
                    inventar[cislo] = {"nazov": ocisti_meno(meno) or BEZ_MENA, "izba": v._kde(hlavna), "entity": entity}
        return von

    def _vypinac(self, dom, eid: str, vypinace: list) -> dict:
        """Čo o vypínači treba na jeho meno pre človeka (triedenie.zobrazene_mena). Meno od človeka je meno entity alebo jej
        zariadenia, to je aj v mene, ktoré ukazuje Home Assistant. Meno celého prístroja, ktorého je kanál časťou, nie."""
        e = dom.entity.get(eid, {})
        z = dom.zariadenia.get(e.get("device_id")) or {}
        rodic = dom.zariadenia.get(z.get("parent_device_id")) or {}
        oblast = next(iter(dom._miesta(eid)["area_id"])) if eid in dom.entity else None
        izba = (self._domov.vybavenie.nastavenie.miestnosti.get(oblast) or {}).get("nazov") or (
            dom.oblasti.get(oblast) or {}).get("name")
        susedia = [x for x in vypinace if e.get("device_id") and (dom.entity.get(x) or {}).get("device_id") == e["device_id"]]
        return {"eid": eid, "meno": dom.meno(eid), "od_cloveka": e.get("name") or z.get("name_by_user"),
                "vyrobca": [x.get(k) for x in (z, rodic) for k in ("manufacturer", "model", "model_id")], "izba": izba,
                "zariadenie": e.get("device_id"), "poradie": sorted(susedia).index(eid) + 1 if eid in susedia else 1}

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
        """Kontext povelu s účtom človeka a pôvodom aplikácia. Spoločný tablet nie je človek: ovláda bežné zariadenia a nič iné."""
        if osoba is None:
            if co != "ovladat":
                raise zi.Odmietnutie(TABLET)
            return Context(parent_id=POVOD)
        clenovia = self._domov.clenovia
        c = clenovia.podla_cisla(osoba)
        if c is None or not clenovia.smie(c, co, kde):
            raise zi.Odmietnutie(zi.NESMIE)
        return Context(user_id=c["ucet"], parent_id=POVOD)

    # --- povel -----------------------------------------------------------------------------------------

    async def povel(self, osoba: str | None, eid: str, akcia: str, hodnota=None, *, potvrdene=False) -> tuple:
        """(podarilo sa, veta pre človeka, výsledok: VYKONANE, NEVYKONANE, CAKA, NEODPOVEDA alebo ZISTUJEM)"""
        d = self._domov
        if d.vybavenie is None or d.clenovia is None or not d._straz_plati():
            raise zi.Odmietnutie(zi.NEPOSUDENE)
        if akcia == "zrus_casovac":
            return await self._zrus_casovac(osoba, hodnota)
        if akcia.startswith("budik_"):
            return await self._budik(osoba, eid, akcia, hodnota)
        if akcia.startswith("nakup_"):
            return await self._nakup(osoba, akcia, hodnota)
        if akcia == zi.POLEJ:
            return True, await d.vybavenie.prijmi_polievanie(None, None, self._pravo(osoba, "citlive", None)), CAKA
        dom, stav, kde, kontext, citlivy = self._posud(osoba, eid, akcia, hodnota)
        if citlivy:
            return await self._citlivy(eid, akcia, stav, dom, kontext, osoba, potvrdene)
        if akcia == "nastav":
            if zi.druhy_zariadenia(dom, eid) or pr.neodpoveda(stav):
                raise zi.Odmietnutie(zi.ZMENA)
            self._pravo(osoba, "ovladat", kde)
            return await self._nastav(dom, eid, kde, hodnota, kontext)
        if akcia == "rezim":
            if not eid.startswith("light.") or hodnota not in app_volby.sceny(stav.attributes) or pr.neodpoveda(stav):
                raise zi.Odmietnutie(NEZNAM)
            return await self._odosli("light", "turn_on", {"entity_id": eid, "effect": hodnota}, kontext)
        return (await self._modul(eid, akcia, hodnota, stav, kde, kontext)
                or await self._bezny(eid, akcia.removeprefix("hudba_"), hodnota, stav, dom.meno(eid), kontext))

    async def _odosli(self, domena, sluzba, data, kontext):
        _, chyba = await self._posli(domena, sluzba, data, kontext)
        return (False, ZLYHALO, NEVYKONANE) if chyba else (True, "Povel som odoslala.", VYKONANE)

    async def _nastav(self, dom, eid, kde, hodnota, kontext):
        cislo = dom.entity.get(eid, {}).get("device_id")
        volby = self._volby(dom, self._skupiny(dom).get(cislo, []), kde)
        ciel = hodnota.get("entita") if isinstance(hodnota, dict) else None
        if not isinstance(ciel, str) or ciel == eid or ciel not in volby or eid in volby:
            raise zi.Odmietnutie(NEZNAM)
        stav = self.hass.states.get(ciel)
        if not stav or stav.state == "unavailable":
            raise zi.Odmietnutie(zi.ZMENA)
        pole = app_volby.moznost(ciel, volby[ciel], stav.state, stav.attributes)
        prikaz = app_volby.sluzba(pole, hodnota.get("hodnota"))
        if not prikaz:
            raise zi.Odmietnutie(NEZNAM)
        sluzba, data = prikaz
        return await self._odosli(ciel.partition(".")[0], sluzba, {"entity_id": ciel, **data}, kontext)

    def _posud(self, osoba: str | None, eid: str, akcia: str, hodnota) -> tuple:
        """Smie človek tento povel? (zaradenie, stav, izba, kontext povelu, citlivý). Nič nevykoná."""
        d = self._domov
        dom, stav = d.vybavenie._zaradenie(), self.hass.states.get(eid)
        if stav is None or not dom.bezna(eid):
            raise zi.Odmietnutie(zi.ZMENA)
        kde = d.vybavenie._kde(eid)
        if akcia in zi.AKCIE and zi.druhy_zariadenia(dom, eid):
            return dom, stav, kde, self._pravo(osoba, "citlive", kde), True
        if eid in REZIMY:
            if osoba is None:
                raise zi.Odmietnutie(TABLET)
        elif not self._smie_hlas(eid):                      # strážca tu odmietne aj všetko citlivé a neisté
            raise zi.Odmietnutie(zi.NEPOVOLENE)
        kontext = self._pravo(osoba, "kurenie" if eid.startswith("climate.") else "ovladat", kde)
        od, do = ROZSAH.get(akcia, (-float("inf"), float("inf")))
        if akcia == "farba" and isinstance(hodnota, list):
            if len(hodnota) != 2 or any(type(x) not in (int, float) or not 0 <= x <= limit for x, limit in zip(hodnota, (359, 100))):
                raise zi.Odmietnutie(NEZNAM)
        elif akcia in S_HODNOTOU and (type(hodnota) not in (int, float) or not od <= hodnota <= do):
            raise zi.Odmietnutie(NEZNAM)
        return dom, stav, kde, kontext, False

    async def _zrus_casovac(self, osoba, hodnota):
        """Aj tesne pred udalosťou musí sedieť vlastník, číslo a presný koniec minútky."""
        eid = "sensor.redimo_domov_casovac"
        stav = self.hass.states.get(eid)
        if not osoba or not stav or not isinstance(hodnota, dict):
            raise zi.Odmietnutie(zi.NESMIE)
        kontext = self._pravo(osoba, "ovladat", None)
        clen = self._domov.clenovia.podla_cisla(osoba)
        cislo, koniec = hodnota.get("id"), hodnota.get("koniec")
        if type(cislo) is not int or type(koniec) is not int or koniec <= time.time() * 1000:
            raise zi.Odmietnutie(zi.ZMENA)
        zhoda = [c for c in (stav.attributes.get("bezia") or [])[:12] if c.get("id") == cislo]
        if (len(zhoda) != 1 or zhoda[0].get("osoba") not in ("", clen["profil"])
                or zhoda[0]["kedy"] * 1000 != koniec):
            raise zi.Odmietnutie(zi.ZMENA)
        self.hass.bus.async_fire("redimo_domov_casovac", {"zrus": zhoda[0]}, context=kontext)
        if await self._pockaj(eid, lambda s: all(c["id"] != cislo for c in s.attributes["bezia"]), CAKAJ):
            return True, "Časovač je zrušený.", VYKONANE
        return False, "Zrušenie sa nepotvrdilo. Skontrolujte časovač.", NEVYKONANE

    async def _citlivy(self, eid: str, akcia: str, stav, dom, kontext: Context, osoba: str, potvrdene=False) -> tuple:
        """Tá istá cesta ako od hlasu: čo otvára, potvrdí človek v telefóne, čo zatvára, ide hneď a zapíše sa to."""
        v = self._domov.vybavenie
        ciel = zi.posud(akcia, eid, dom, stav, v.nastavenie)
        odkial = f"aplikácia, {self._domov.clenovia.podla_cisla(osoba)['meno']}"
        if akcia in zi.S_POTVRDENIM and not potvrdene:
            return True, await v._poziadaj(ciel, odkial, None), CAKA
        if potvrdene:
            await v.vykonaj(ciel, v._zapis(ciel, odkial), None, osoba, odkial, kontext)
        else:
            self.hass.async_create_task(v.vykonaj(ciel, v._zapis(ciel, odkial), None, None, "netreba", kontext))
        if await self._pockaj(eid, lambda s: zi.podari_sa(ciel.sluzba, s.state), NAJVIAC):
            return True, zi.veta_o_stave(ciel.meno, self.hass.states.get(eid).state), VYKONANE
        teraz = self.hass.states.get(eid)
        if teraz is None or pr.neodpoveda(teraz):
            return False, self._zlyhalo(ciel.meno, eid.partition(".")[0], pr.NEREAGUJE), NEODPOVEDA
        return False, ESTE, ZISTUJEM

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
        # Čo pustiť, vybral človek v ponuke hudby: rádio alebo vlastnú hudbu a prípadne stanicu. Bez výberu pozastavené pokračuje.
        vyber = {k: str(hodnota[k])[:80] for k in ("co", "stanica") if hodnota.get(k)} if isinstance(hodnota, dict) else {}
        if vyber.get("co", "radio") not in ("radio", "hudba"):
            raise zi.Odmietnutie(NEZNAM)
        pokracuj = co in ("zapni", "pust") and stav.state == "paused" and not isinstance(hodnota, dict)
        if akcia == co or co not in SKRIPT_HUDBY or pokracuj or not kde or not ma("script", HUDBA + SKRIPT_HUDBY[co]):
            return None
        presne = {"smer": "presne", "uroven": round(hodnota)} if co == "hlasitost" else vyber if co == "pust" else {}
        do = self.hass.loop.time() + NAJVIAC
        ok, veta, vysledok = await self._skript(HUDBA + SKRIPT_HUDBY[co], {"miestnost": kde, **presne}, kontext)
        if not ok:
            return ok, veta, vysledok
        ciel = "pust" if co == "zapni" else co              # zapnutý reproduktor, ktorý mlčí, človek nechcel
        if await self._pockaj(eid, lambda s: zvuk_sedi(ciel, hodnota, s), max(0.0, do - self.hass.loop.time())):
            return True, veta, VYKONANE
        return (False, veta, NEVYKONANE) if co == "hlasitost" else (False, ESTE, ZISTUJEM)

    async def _bezny(self, eid: str, akcia: str, hodnota, stav, meno: str, kontext: Context) -> tuple:
        domena, vie = eid.partition(".")[0], int(stav.attributes.get("supported_features") or 0)
        zamer, sluzba = POVELY.get(domena, {}).get(akcia, (None, None))
        if domena == "media_player" and akcia in TV_KLAVESY:
            return await self._klaves(eid, akcia, hodnota, stav, vie, meno, kontext)
        if domena == "media_player":
            sluzba = next((s for bit, s in ZVUK.get(akcia, ()) if vie & bit), None)
            akcia = "pust" if sluzba == "media_play" else akcia
        if sluzba is None:
            raise zi.Odmietnutie(NEZNAM)
        udaje, hodnoty = {}, {}
        if akcia == "farba":
            hs = hodnota if isinstance(hodnota, list) else [hodnota, 100]
            udaje, hodnoty = {"hs_color": hs}, {"color": _rgb(*hs)}
        elif akcia in S_HODNOTOU:
            udaje = {S_HODNOTOU[akcia][0]: hodnota / 100 if akcia == "hlasitost" else hodnota}
            hodnoty = {S_HODNOTOU[akcia][1]: hodnota}
        if pr.neodpoveda(stav):
            return False, self._zlyhalo(meno, domena, pr.NEREAGUJE), NEODPOVEDA

        def dovod(teraz) -> str | None:
            if domena == "media_player":
                return None if zvuk_sedi(akcia, hodnota, teraz) else pr.NEREAGUJE
            if akcia == "zastav":                           # kto sa už nehýbe, ten stojí
                return pr.NEREAGUJE if teraz.state in ("opening", "closing") else None
            if akcia == "farba" and isinstance(hodnota, list):
                je = teraz.attributes.get("hs_color")
                sedi = (teraz.state == "on" and je and abs(je[1] - hs[1]) <= 5
                        and (hs[1] == 0 or abs((je[0] - hs[0] + 180) % 360 - 180) <= 5))
                return None if sedi else pr.INA_FARBA
            return pr.dovod(zamer, hodnoty, stav, teraz)
        povel = self._posli(domena, sluzba, {"entity_id": eid, **udaje}, kontext)
        if await self._pockaj(eid, lambda s: dovod(s) is None, CAKAJ, povel):
            return True, HOTOVO, VYKONANE
        if povel.done() and povel.result()[1]:
            return False, self._zlyhalo(meno, domena, pr.NEPRIJIMA), NEVYKONANE
        teraz = self.hass.states.get(eid) or stav
        ma = pr._cislo(teraz.attributes.get("temperature"))
        if zamer == pr.TEPLOTA and ma is not None:
            return False, pr.veta_o_teplote(meno, ma, hodnota), NEVYKONANE
        return False, self._zlyhalo(meno, domena, dovod(teraz) or pr.NEREAGUJE), NEODPOVEDA

    async def _klaves(self, eid: str, akcia: str, hodnota, stav, vie: int, meno: str, kontext: Context) -> tuple:
        """Tlačidlo ovládača alebo zdroj televízora. Či televízor naozaj prepol, nehlási, preto sa tvrdí len to, že povel prijal."""
        sluzba = next((s for bity, s in TV_KLAVESY[akcia] if vie & bity == bity), None)
        udaje = {"entity_id": eid}
        if akcia == "tv_stlmit":
            udaje["is_volume_muted"] = not stav.attributes.get("is_volume_muted")
        if akcia == "tv_zdroj":
            sluzba = sluzba if isinstance(hodnota, str) and hodnota in (stav.attributes.get("source_list") or ()) else None
            udaje["source"] = hodnota
        if sluzba is None:
            raise zi.Odmietnutie(NEZNAM)
        if pr.neodpoveda(stav):
            return False, self._zlyhalo(meno, "media_player", pr.NEREAGUJE), NEODPOVEDA
        _, chyba = await self._posli("media_player", sluzba, udaje, kontext)
        return (False, self._zlyhalo(meno, "media_player", pr.NEPRIJIMA), NEVYKONANE) if chyba else (True, HOTOVO, VYKONANE)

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
        """Skript modulu, ktorý spúšťa aj hlas, tu bez hlásenia. Výsledok si overí sám. Dlhý beží ďalej, len sa naňho už nečaká."""
        uloha = self._posli("script", meno, {**udaje, **TICHO}, kontext, return_response=True)
        hotove, _ = await asyncio.wait({uloha}, timeout=NAJVIAC)
        if not hotove:
            return False, ESTE, ZISTUJEM
        odpoved, chyba = uloha.result()
        if chyba:
            return False, ZLYHALO, NEVYKONANE
        odpoved = odpoved or {}
        ok = odpoved.get("ok") is not False
        return ok, str(odpoved.get("veta") or odpoved.get("odpoved") or HOTOVO), VYKONANE if ok else NEVYKONANE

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
            return True, HOTOVO, VYKONANE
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
        return (False, ZLYHALO, NEVYKONANE) if chyba else (True, HOTOVO, VYKONANE)

    # --- rozhovor --------------------------------------------------------------------------------------

    async def rozhovor(self, osoba: str, text: str, konverzacia: str | None, plan: bool = False,
                       potvrdenie: str = "", volba: str = "") -> tuple:
        """Písaná veta. S plánom ju smie písať každý člen: AI ju len naplánuje a o povele rozhodne dom podľa práv človeka.
        Bez plánu alebo bez účtu AI ide po starom linkou hlasu. Tam AI spúšťa skripty celého domu a Home
        Assistant sa pri nich na práva účtu nepýta, preto ju má len ten, kto smie všetko."""
        if plan:
            von = await self._planovany(osoba, text, konverzacia, potvrdenie, volba)
            if von is not None:
                return von
        return await self._linkou(osoba, text, konverzacia, CAKAJ_ROZHOVOR - CAKAJ_PLAN if plan else CAKAJ_ROZHOVOR)

    async def _planovany(self, osoba, text, konverzacia, potvrdenie, volba) -> tuple | None:
        """(ok, veta, konverzácia, výsledok). None, keď sa veta naplánovať nedá a ide po starom."""
        d, clenovia = self._domov, self._domov.clenovia
        c = clenovia.podla_cisla(osoba) if clenovia else None
        if c is None or clenovia._pristup(c) not in ("spravca", "cely", "cast"):
            raise zi.Odmietnutie(zi.NESMIE)
        caka = self._potvrdenia.get(osoba)
        if potvrdenie or volba:
            if not caka or caka.konverzacia != konverzacia or caka.potvrdenie != potvrdenie:
                return False, NEPLATI, konverzacia, NEVYKONANE
            del self._potvrdenia[osoba]
            if self.hass.loop.time() >= caka.do or not d._straz_plati() or not d.strazca.plan_plati():
                return self._nevykonane(konverzacia, caka.agent, NEPLATI)
            if volba != "ano":
                return self._nevykonane(konverzacia, caka.agent, NIC)
            return await self._vykonaj(osoba, caka.kroky, konverzacia, caka.agent)
        self._potvrdenia.pop(osoba, None)
        agent = self._agent()
        if agent is None:
            return None
        if d.vybavenie is None or d.strazca is None or not d.strazca.plan_plati() or not d._straz_plati():
            return self._nevykonane(konverzacia, agent, BEZ_PLANU)
        plan = st.Plan(osoba)
        try:
            veta, konverzacia = await self._naplanuj(plan, text, konverzacia, Context(user_id=c["ucet"], parent_id=POVOD), agent)
        except Exception as e:                          # text chyby môže niesť vetu človeka, do záznamu ide len jej druh
            _LOGGER.warning("Vetu sa nepodarilo naplánovať (%s)", type(e).__name__)
            return self._nevykonane(konverzacia, agent, BEZ_PLANU)
        if plan.zastavene:
            return self._nevykonane(konverzacia, agent, NIC)
        if not plan.kroky:                              # otázka, odpoveď alebo AI sa pýta, čo človek myslel
            return bool(veta), veta or BEZ_ODPOVEDE, konverzacia, ODPOVED if veta else NEVYKONANE
        try:
            for krok in plan.kroky:
                self._posud_krok(osoba, *krok)
        except zi.Odmietnutie as e:
            return self._nevykonane(konverzacia, agent, f"{NIC} {e}")
        # Aj názov zariadenia môže obsahovať pokyn pre model. O každom pláne rozhodne človek.
        self._potvrdenia[osoba] = Cakajuce(secrets.token_urlsafe(24), tuple(plan.kroky), konverzacia, agent,
                                           self.hass.loop.time() + zi.PLATNOST)
        self._zapamataj(konverzacia, agent, PAMAT_CAKA)
        return True, POTVRD.format(co=", ".join(self._popis(*k) for k in plan.kroky)), konverzacia, CAKA

    def _agent(self) -> str | None:
        """Rozhovor účtu AI, ktorý má asistentka. None, keď ho domácnosť nemá."""
        try:
            from homeassistant.components.assist_pipeline import async_get_pipeline

            from .meno import MIESTNA
            agent = async_get_pipeline(self.hass, None).conversation_engine
        except Exception:
            return None
        return None if agent in (None, MIESTNA) else agent

    async def _naplanuj(self, plan: st.Plan, text: str, konverzacia: str | None, kontext: Context, agent: str) -> tuple:
        """(veta AI, konverzácia). Kým AI plánuje, strážca pustí len čítanie a zápis do plánu. Plán, ktorý nedobehol, neplatí."""
        from homeassistant.components import conversation
        znak = st.PLAN.set(plan)
        try:
            async with asyncio.timeout(CAKAJ_PLAN):
                vysledok = await conversation.async_converse(
                    hass=self.hass, text=text, conversation_id=konverzacia, context=kontext, language="sk", agent_id=agent)
        finally:
            st.PLAN.reset(znak)
        odpoved = vysledok.response
        if getattr(odpoved, "error_code", None) is not None:
            raise VypadokAI
        veta = ((getattr(odpoved, "speech", None) or {}).get("plain") or {}).get("speech")
        return veta, vysledok.conversation_id or konverzacia

    def _posud_krok(self, osoba: str, eid: str, akcia: str, hodnota) -> None:
        """Pri návrhu aj pred vykonaním overí bezpečnosť, právo človeka a možnosti zariadenia."""
        if st.unik_plynu(self.hass):                        # to isté pravidlo ako v strážcovi hlasu
            raise zi.Odmietnutie("Pri úniku plynu nič neprepínam.")
        d = self._domov
        dom = d.vybavenie._zaradenie()
        meno = dom.meno(eid) if dom.bezna(eid) else "Zariadenie"
        try:
            if akcia not in SLOVOM or self._neovlada(dom, eid):
                raise zi.Odmietnutie(Z_ROZHOVORU)
            dom, stav, _, _, citlivy = self._posud(osoba, eid, akcia, hodnota)
            if citlivy:
                zi.posud(akcia, eid, dom, stav, d.vybavenie.nastavenie)
            elif not self._vie(eid, akcia, stav, hodnota):
                raise zi.Odmietnutie(NEZNAM)
        except zi.Odmietnutie as e:
            dovod = str(e)
            raise zi.Odmietnutie(dovod if dovod.startswith(meno) else f"{meno}: {dovod}") from None

    def _neovlada(self, dom, eid: str) -> bool:
        return (eid.partition(".")[0] in NEOVLADA_DOMENY or bool(zi.druhy_zariadenia(dom, eid) & NEOVLADA_DRUHY)
                or VODA.search(_norm(f"{dom.meno(eid)} {eid}")) is not None
                or eid in self._domov.vybavenie.nastavenie.zavlaha or bool(SUKROMIE.search(_norm(f"{dom.meno(eid)} {eid}"))))

    @staticmethod
    def _vie(eid, akcia, stav, hodnota) -> bool:
        domena, a = eid.partition(".")[0], stav.attributes
        if pr.neodpoveda(stav) or (akcia in S_HODNOTOU) != (hodnota is not None):
            return False
        if akcia in ("jas", "hlasitost", "poloha") and not 0 <= hodnota <= 100:
            return False
        try:
            vie = int(a.get("supported_features") or 0)
            if domena == "media_player":
                return any(vie & bit for bit, _ in ZVUK.get(akcia, ()))
            if akcia not in POVELY.get(domena, {}):
                return False
            if domena == "cover":
                return bool(vie & {"otvor": 1, "zatvor": 2, "poloha": 4, "zastav": 8}[akcia])
            if akcia == "teplota":
                return float(a.get("min_temp", 5)) <= hodnota <= float(a.get("max_temp", 35))
            if akcia == "jas":
                return bool(set(a.get("supported_color_modes") or ()) - {"onoff", "unknown"})
            return True
        except (ValueError, TypeError, OverflowError):
            return False

    def _popis(self, eid: str, akcia: str, hodnota) -> str:
        meno = self._domov.vybavenie._zaradenie().meno(eid)
        return f"{SLOVOM[akcia]} {meno}" + ("" if hodnota is None else f" na {hodnota:g}")

    async def _vykonaj(self, osoba: str, kroky, konverzacia: str | None, agent: str) -> tuple:
        """Povely jeden po druhom tou istou cestou ako tlačidlá. Pred každým sa posúdia znova: čo medzitým neprejde, zastaví
        zvyšok. Do rozhovoru sa zapíše, čo sa naozaj stalo."""
        try:
            for krok in kroky:
                self._posud_krok(osoba, *krok)
        except zi.Odmietnutie as e:
            return self._nevykonane(konverzacia, agent, f"{NIC} {e}")
        vety, vysledky = [], []
        for eid, akcia, hodnota in kroky:
            try:
                self._posud_krok(osoba, eid, akcia, hodnota)
                _, veta, vysledok = await self.povel(osoba, eid, akcia, hodnota, potvrdene=True)
            except zi.Odmietnutie as e:
                veta, vysledok = str(e), NEVYKONANE
            except Exception as e:
                _LOGGER.warning("Povel z plánu sa nevykonal (%s)", type(e).__name__)
                veta, vysledok = ZLYHALO, NEVYKONANE
            vety.append(veta)
            vysledky.append(vysledok)
            if vysledok != VYKONANE:
                break
        spolu = (vysledky[0] if len(set(vysledky)) == 1 and len(vysledky) == len(kroky)
                 else CIASTOCNE if {VYKONANE, CAKA} & set(vysledky) else NEVYKONANE)
        veta = " ".join(dict.fromkeys(vety))
        if not {CAKA, ZISTUJEM} & set(vysledky):
            self._zapamataj(konverzacia, agent, f"{PAMAT_VYSLEDOK} {veta}")
        return spolu in (VYKONANE, CAKA), veta, konverzacia, spolu

    def _nevykonane(self, konverzacia: str | None, agent: str, veta: str) -> tuple:
        self._zapamataj(konverzacia, agent, f"{PAMAT_NIC} {veta}")
        return False, veta, konverzacia, NEVYKONANE

    def _zapamataj(self, konverzacia: str | None, agent: str, veta: str) -> None:
        """AI si v rozhovore pamätá skutočný výsledok, nie svoj plán. Keď sa to nedá, ďalšia veta začne bez neho."""
        try:
            from homeassistant.components.conversation import AssistantContent, async_get_chat_log
            from homeassistant.helpers import chat_session
            with (chat_session.async_get_chat_session(self.hass, konverzacia) as sedenie,
                  async_get_chat_log(self.hass, sedenie) as zaznam):
                zaznam.async_add_assistant_content_without_tools(AssistantContent(agent_id=agent, content=veta))
        except Exception as e:
            _LOGGER.warning("Výsledok vety sa do rozhovoru nezapísal (%s)", type(e).__name__)

    def dom_pre_plan(self, osoba: str) -> str:
        """Zariadenia, ktoré človek v aplikácii vidí, so stavom. Názvy píšu ľudia, AI ich dostane len ako údaje."""
        return json.dumps([{"entita": eid, "nazov": z["nazov"], "izba": z["izba"], "stav": self.hass.states.get(eid).state}
                           for eid, z in self._vidi(osoba).items()], ensure_ascii=False)

    def do_planu(self, plan: st.Plan, sloty: dict) -> str:
        """Zápis povelu do plánu. Zariadenie, ktoré človek nevidí, AI nepozná a nemá hádať."""
        eid, hodnota = str(sloty.get("entita") or ""), pr._cislo(sloty.get("hodnota"))
        if eid not in self._vidi(plan.osoba):
            raise zi.Nenajdene(NEPOZNAM)
        if hodnota is not None and not math.isfinite(hodnota):
            raise zi.Odmietnutie(NEZNAM)
        if not plan.pridaj((eid, sloty["akcia"], int(hodnota) if hodnota is not None and hodnota.is_integer() else hodnota)):
            raise zi.Odmietnutie(PRIVELA)
        return ZAPISANE

    def _vidi(self, osoba: str) -> dict:
        clenovia = self._domov.clenovia
        c = clenovia.podla_cisla(osoba)
        return {eid: z for eid, z in self.zariadenia().items() if c is not None and clenovia.smie(c, "vidiet", z["izba"])}

    async def _linkou(self, osoba: str, text: str, konverzacia: str | None, cas: float) -> tuple:
        """Po starom: veta ide tou istou linkou ako vyslovená, len pre toho, kto smie všetko."""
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
            async with asyncio.timeout(cas):
                await vstup.execute()
            veta = ((odpoved.get("speech") or {}).get("plain") or {}).get("speech")
            return bool(veta), veta or BEZ_ODPOVEDE, sedenie.conversation_id, vysledok_vety(odpoved) if veta else NEVYKONANE

    # --- príchod a odchod podľa telefónu --------------------------------------------------------------

    @staticmethod
    def entita_telefonu(osoba: str) -> str:
        return TELEFON + re.sub(r"[^a-z0-9_]", "_", osoba.lower())[:40]

    async def pritomnost(self, stavy: dict, zmazat: list) -> dict:
        """Celý stav od servera aplikácie, osoba → {stav}. Len platní členovia dostanú device_tracker s druhom router; koho v
        stave niet, tomu zmizne. Vráti osoba → {ucet, entita}, aby ho server pridal k osobe s tým účtom. Stav sa neukladá, po
        reštarte Home Assistanta ho server pošle znova."""
        clenovia, von = self._domov.clenovia, {}
        for osoba, s in stavy.items():
            c = clenovia.podla_cisla(osoba) if clenovia is not None else None
            if c is None or not clenovia.je_platny(c) or not isinstance(s, dict) or s.get("stav") not in STAVY_TELEFONU:
                continue
            eid = self.entita_telefonu(osoba)
            self.hass.states.async_set(eid, s["stav"], {"source_type": "router", "icon": "mdi:cellphone-wireless",
                                                        "friendly_name": f"{c['meno']}: telefón z aplikácie"})
            von[osoba] = {"ucet": c["ucet"], "entita": eid}
        for eid in self._telefony - {v["entita"] for v in von.values()}:
            self.hass.states.async_remove(eid)
        self._telefony = {v["entita"] for v in von.values()}
        if zmazat:
            entity = [self.entita_telefonu(o) for o in zmazat]
            await self.hass.services.async_call("recorder", "purge_entities",
                                                {"entity_id": entity, "keep_days": 0}, blocking=True)
        return von


# --- príkazy stroja mozog -------------------------------------------------------------------------------------


# --- nástroje AI pri plánovaní (llm.py) ------------------------------------------------------------------------

class ZamerPlanu(intent.IntentHandler):
    """Nástroj AI pri plánovaní písanej vety. Nič nevykoná a mimo plánu neurobí nič."""

    def __init__(self, aplikacia: Aplikacia, typ: str, popis: str):
        self.intent_type, self.description, self._aplikacia = typ, popis, aplikacia

    def da_sa(self) -> bool:
        return True

    @property
    def slot_schema(self) -> dict:
        return {}

    def _vybav(self, plan: st.Plan, sloty: dict) -> str:
        raise NotImplementedError

    async def async_handle(self, intent_obj):
        odpoved, plan = intent_obj.create_response(), st.PLAN.get()
        try:
            if plan is None:
                raise zi.Odmietnutie(MIMO_PLANU)
            try:
                sloty = {k: v["value"] for k, v in self.async_validate_slots(intent_obj.slots).items()
                         if v.get("value") not in (None, "")}
            except Exception:
                plan.zastavene += 1
                raise
            odpoved.async_set_speech(self._vybav(plan, sloty))
        except zi.Nenajdene as e:
            plan.zastavene += 1
            odpoved.async_set_error(intent.IntentResponseErrorCode.NO_VALID_TARGETS, str(e))
        except zi.Odmietnutie as e:
            if plan is not None:
                plan.zastavene += 1
            odpoved.async_set_speech(str(e))
        return odpoved


class ZamerDom(ZamerPlanu):
    def __init__(self, aplikacia: Aplikacia):
        super().__init__(aplikacia, st.ZAMER_DOM, "Zoznam zariadení, ktoré človek vidí: entita, názov, izba a stav. Len číta.")

    def _vybav(self, plan: st.Plan, sloty: dict) -> str:
        return self._aplikacia.dom_pre_plan(plan.osoba)


class ZamerPovel(ZamerPlanu):
    def __init__(self, aplikacia: Aplikacia):
        super().__init__(aplikacia, st.ZAMER_POVEL, (
            "Zapíše jeden povel do plánu. Nič sa nevykoná: o celom pláne rozhodne dom podľa práv človeka. Entitu ber len zo "
            "zoznamu zariadení."))

    @property
    def slot_schema(self) -> dict:
        return {probatio.Required("entita", description="Entita zo zoznamu zariadení."): str,
                probatio.Required("akcia", description="Čo so zariadením urobiť."): probatio.In(list(SLOVOM)),
                probatio.Optional("hodnota", description="Číslo pri jase, polohe a hlasitosti v percentách, pri teplote v °C."):
                probatio.Coerce(float)}

    def _vybav(self, plan: st.Plan, sloty: dict) -> str:
        return self._aplikacia.do_planu(plan, sloty)


def _len_mozog(praca):
    """Povely za členov smie posielať len účet, ktorým je prihlásený stroj mozog."""
    async def prikaz(hass, connection, msg) -> None:
        a = hass.data[DOMENA].aplikacia
        if connection.user.id != a._domov.clenovia._mozog[0]:
            connection.send_error(msg["id"], "not_allowed", "Tento príkaz smie poslať len stroj mozog.")
            return
        try:
            if praca is _zoznam and "poziadavka" in msg:
                caka = a._caka_sprava.get(msg["poziadavka"])
                ok = bool(caka and caka[0] is hass.data.get("redimo_domov_spravy") and not caka[1].done()
                          and caka[0].spojenie is connection)
                if ok:
                    caka[1].set_result(msg["prijali"])
                von = {"ok": ok}
            elif praca is _zoznam and (msg.get("priebeh") is True or msg.get("spravy") is True):
                nazov = "redimo_domov_spravy" if msg.get("spravy") else "redimo_domov_priebeh"
                # Súkromný odber na tomto spojení. Na spoločnú zbernicu reč nikdy neposielame.
                id = msg["id"]

                def posli(data):
                    connection.send_message({"id": id, "type": "event", "event": data})

                def koniec():
                    if hass.data.get(nazov) is posli:
                        hass.data.pop(nazov)

                connection.subscriptions[id] = koniec
                posli.spojenie = connection
                hass.data[nazov] = posli
                von = {"ok": True}
            else:
                von = await praca(a, msg)
        except zi.Odmietnutie as e:
            von = {"ok": False, "veta": str(e), "vysledok": NEVYKONANE}
        except Exception as e:
            _LOGGER.warning("Požiadavka z aplikácie sa nepodarila (%s)", type(e).__name__)
            von = {"ok": False, "veta": ZLYHALO, "vysledok": NEVYKONANE}
        connection.send_result(msg["id"], von)
    return prikaz


async def _zoznam(a: Aplikacia, msg: dict) -> dict:
    inventar = {}
    return {"ok": True, "zariadenia": a.zariadenia(inventar), "inventar": inventar, "rozhovor_povely": True,
            "priebeh": True, "spravy": True}


async def _povel(a: Aplikacia, msg: dict) -> dict:
    ok, veta, vysledok = await a.povel(msg["osoba"], msg["entita"], msg["akcia"], msg.get("hodnota"))
    return {"ok": ok, "veta": veta, "vysledok": vysledok}


async def _rozhovor(a: Aplikacia, msg: dict) -> dict:
    from .rozhovor import miestne
    clenovia = a._domov.clenovia
    clen = clenovia.podla_cisla(msg["osoba"]) if clenovia else None
    plny = clen and clenovia._pristup(clen) in ("spravca", "cely")
    if msg.get("filmy") and not plny:
        raise zi.Odmietnutie(BEZ_ROZHOVORU)
    if plny and not (msg.get("potvrdenie") or msg.get("volba")):
        a._pravo(msg["osoba"], "ovladat", None)
        if msg.get("filmy"):
            f = getattr(a._domov, "filmy", None)
            return {"ok": True, "filmy": f.panel(msg["osoba"]) if f else []}
        if (veta := await miestne(a._domov, msg["text"], msg["osoba"], kanal=msg.get("kanal", ""))) is not None:
            return {"ok": True, "veta": veta, "konverzacia": msg.get("konverzacia"), "sukromne": True}
    if msg["text"].lower().startswith("pusti výber "):
        return {"ok": False, "veta": "Výber už nie je dostupný.", "sukromne": True}
    ok, veta, konverzacia, vysledok = await a.rozhovor(msg["osoba"], msg["text"], msg.get("konverzacia"), msg.get("plan") is True,
                                                         msg.get("potvrdenie", ""), msg.get("volba", ""))
    von = {"ok": ok, "veta": veta, "konverzacia": konverzacia, "vysledok": vysledok}
    if vysledok == CAKA and msg.get("plan") and (caka := a._potvrdenia.get(msg["osoba"])):
        von.update(otazka=veta, potvrdenie=caka.potvrdenie)
    return von


async def _pritomnost(a: Aplikacia, msg: dict) -> dict:
    zmazat = msg.get("zmazat", [])
    osoby = await a.pritomnost(msg["stavy"], zmazat)
    return {"ok": True, "osoby": osoby, **({"zmazane": zmazat} if zmazat else {})}


def _prikazy(*zoznam) -> tuple:
    return tuple(websocket_api.require_admin(websocket_api.websocket_command(
        {probatio.Required("type"): f"{DOMENA}/{meno}", **polia})(websocket_api.async_response(_len_mozog(praca))))
        for meno, praca, polia in zoznam)


_OSOBA = probatio.Any(str, None)
PRIKAZY = _prikazy(
    ("aplikacia", _zoznam, {probatio.Optional("priebeh"): bool, probatio.Optional("spravy"): bool,
                           probatio.Optional("poziadavka"): str, probatio.Optional("prijali"): list}),
    ("aplikacia_povel", _povel, {
        probatio.Required("osoba"): _OSOBA, probatio.Required("entita"): str, probatio.Required("akcia"): str,
        probatio.Optional("hodnota"): probatio.Any(float, int, str, dict, list, None)}),
    ("aplikacia_rozhovor", _rozhovor, {
        probatio.Required("osoba"): str, probatio.Required("text"): str, probatio.Optional("konverzacia"): _OSOBA,
        probatio.Optional("filmy"): bool, probatio.Optional("kanal"): str,
        probatio.Optional("plan"): bool, probatio.Optional("potvrdenie"): str, probatio.Optional("volba"): str}))
PRIKAZY_PRITOMNOSTI = _prikazy(("aplikacia_pritomnost", _pritomnost, {
    probatio.Required("stavy"): dict, probatio.Optional("zmazat"): list}))
