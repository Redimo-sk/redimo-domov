"""Pravda o povele: Home Assistant hlási úspech, len čo povel odošle. Tu sa overí, či sa naozaj stal.

Obalí sa len spracovanie zámeru, jeho popis a polia ostávajú. Miestna veta aj AI tak dostanú ten istý výsledok.
Prvá časť súboru je čistá, pracuje len so stavmi pred povelom a po ňom.
"""
from __future__ import annotations

import asyncio
import logging
from contextvars import ContextVar

from homeassistant.core import callback
from homeassistant.helpers import intent
from homeassistant.helpers.event import async_call_later
from homeassistant.util import color as farby

_LOGGER = logging.getLogger(__name__)

# Len počas jedného odloženého povelu. Aj súbežné nástroje AI dedia ten istý zoznam,
# iný rozhovor má vlastný. Kým sa cieľ neoverí, pokus zostáva nepotvrdený.
OVERENIA = ContextVar("redimo_domov_overenia", default=None)

IZBA = ContextVar("redimo_domov_izba", default=None)

ZAPNI, VYPNI, SVETLO, TEPLOTA, POLOHA = (
    "HassTurnOn", "HassTurnOff", "HassLightSet", "HassClimateSetTemperature", "HassSetPosition")
ZAMERY = (ZAPNI, VYPNI, SVETLO, TEPLOTA, POLOHA)
STROP = 1.5                                     # sekúnd na celý povel aj s jeho odoslaním
KROK = 0.05                                     # ako často sa pozrie na stav
NESKOR = 10                                     # zámery novej súčasti sa zapíšu až chvíľu po jej načítaní
NAJVIAC_MIEN = 3

SPINANE = {"light", "switch", "fan", "input_boolean", "humidifier", "siren", "group"}
POHYBLIVE = {"cover", "valve"}
SPUSTANE = {"button", "input_button", "scene"}                  # ich stav je čas posledného použitia
BEZ_STAVU = SPUSTANE | {"event"}                                # „unknown“ tu znamená, že sa ešte nepoužili

# Dôvod a jeho tvar pre jedno a pre viac zariadení.
NEREAGUJE, NEPRIJIMA, BEZ_POHYBU, INA_TEPLOTA = "nereaguje", "neprijima", "bez_pohybu", "ina_teplota"
INY_JAS, INA_FARBA, NESPUSTENE, INY_ZAMOK = "iny_jas", "ina_farba", "nespustene", "iny_zamok"
DOVODY = {NEREAGUJE: ("nereaguje", "nereagujú"), NEPRIJIMA: ("povel neprijíma", "povel neprijímajú"),
          BEZ_POHYBU: ("zatiaľ nehlási pohyb", "zatiaľ nehlásia pohyb"),
          INA_TEPLOTA: ("novú teplotu zatiaľ nehlási", "novú teplotu zatiaľ nehlásia"),
          INY_JAS: ("nový jas zatiaľ nehlási", "nový jas zatiaľ nehlásia"),
          INA_FARBA: ("novú farbu zatiaľ nehlási", "novú farbu zatiaľ nehlásia"),
          NESPUSTENE: ("spustenie zatiaľ nehlási", "spustenie zatiaľ nehlásia"),
          INY_ZAMOK: ("zmenu zámku zatiaľ nehlási", "zmenu zámku zatiaľ nehlásia")}
SLOVESA = {ZAPNI: ("Zapla som", {"cover": "Otváram", "valve": "Otváram", "button": "Stlačila som",
                                 "input_button": "Stlačila som", "scene": "Spustila som", "script": "Spustila som",
                                 "lock": "Zamykám"}),
           VYPNI: ("Vypla som", {"cover": "Zatváram", "valve": "Zatváram", "light": "Zhasla som", "lock": "Odomykám"}),
           SVETLO: ("Nastavila som", {}), TEPLOTA: ("Nastavila som", {}), POLOHA: ("Nastavujem", {})}
MNOZNE = {"light": ("svetlá", "svetiel"), "fan": ("ventilátory", "ventilátorov"), "cover": ("rolety", "roliet")}
ZARIADENIA = ("zariadenia", "zariadení")
CISLA = {4: "štyri", 5: "päť", 6: "šesť", 7: "sedem", 8: "osem", 9: "deväť", 10: "desať", 11: "jedenásť", 12: "dvanásť"}


# --- podarilo sa to? ------------------------------------------------------------------------------------

def _domena(stav) -> str:
    return stav.entity_id.partition(".")[0]


def _cislo(hodnota) -> float | None:
    try:
        return float(hodnota)
    except (TypeError, ValueError):
        return None


def neodpoveda(stav) -> bool:
    """Nedostupné alebo neznáme už pred povelom, netreba na nič čakať."""
    if stav.state == "unknown":
        # Zariadenie, ktoré svoj stav nikdy nehlási, má „unknown“ aj vtedy, keď poslúcha.
        return _domena(stav) not in BEZ_STAVU and not stav.attributes.get("assumed_state")
    return stav.state == "unavailable"


def _pohlo_sa(zamer: str, ciel: float | None, pred, teraz) -> bool:
    """Pri pohybe stačí, že sa začal, alebo že už je tam, kde má byť."""
    if teraz.state in ("opening", "closing"):
        return zamer == POLOHA or teraz.state == ("opening" if zamer == ZAPNI else "closing")
    bola, je = (_cislo(s.attributes.get("current_position")) for s in (pred, teraz))
    if None not in (bola, je) and bola != je:
        return True
    if zamer == POLOHA:
        return teraz.state != pred.state if None in (je, ciel) else abs(je - ciel) <= 2
    if zamer == VYPNI:
        return teraz.state == "closed"
    return teraz.state == "open" and (pred.state != "open" or je is None or je >= 95)


def _teplota_sedi(ciel: float | None, pred, teraz) -> bool:
    bola, je = (_cislo(s.attributes.get("temperature")) for s in (pred, teraz))
    if ciel is None or je is None:
        return ciel is None
    krok = _cislo(teraz.attributes.get("target_temp_step")) or 0
    return abs(je - ciel) <= max(0.05, krok / 2) or (je != bola and abs(je - ciel) <= 0.5)       # termostat zaokrúhľuje


def _jas_sedi(ciel: float | None, pred, teraz) -> bool:
    """Svetlo, ktoré jas mení postupne, sa aspoň blíži. Svetlo, ktoré jas vôbec nehlási, ho asi ani nezmenilo."""
    bol, je = (_cislo(s.attributes.get("brightness")) for s in (pred, teraz))
    if ciel is None or je is None:
        return ciel is None or bool(teraz.attributes.get("assumed_state"))
    este = abs(je / 2.55 - ciel)
    return este <= 3 or bol is not None and este < abs(bol / 2.55 - ciel)


def _farba_sedi(farba, teplota: float | None, teraz) -> bool:
    """Farba podľa odtieňa a biela podľa teploty svetla v kelvinoch; na malom rozdiele nezáleží."""
    a = teraz.attributes
    if a.get("assumed_state"):
        return True
    if teplota is not None:
        je, najmenej, najviac = (_cislo(a.get(k)) for k in ("color_temp_kelvin", "min_color_temp_kelvin", "max_color_temp_kelvin"))
        teplota = max(teplota, najmenej) if najmenej else teplota                  # viac, než vie, svetlo neurobí
        teplota = min(teplota, najviac) if najviac else teplota
        return je is not None and abs(je - teplota) <= 0.15 * teplota
    if farba is None:
        return True
    try:
        odtien, sytost = farby.color_RGB_to_hs(*(farby.color_name_to_rgb(farba) if isinstance(farba, str) else farba))
    except (TypeError, ValueError):             # farbu, ktorú Home Assistant nepozná, odmietne sám
        return True
    je = a.get("hs_color")
    if sytost < 10:
        return a.get("color_mode") in ("color_temp", "white") or bool(je) and je[1] <= 35
    return bool(je) and je[1] >= 20 and abs((je[0] - odtien + 180) % 360 - 180) <= 30


def dovod(zamer: str, hodnoty: dict, pred, teraz) -> str | None:
    """Prečo sa povel ešte neprejavil. None znamená, že sa podaril alebo sa jeho výsledok nedá zistiť."""
    domena = _domena(pred)
    if zamer == TEPLOTA:
        return None if _teplota_sedi(_cislo(hodnoty.get("temperature")), pred, teraz) else INA_TEPLOTA
    if domena in POHYBLIVE:
        ok = teraz.attributes.get("assumed_state") or _pohlo_sa(zamer, _cislo(hodnoty.get("position")), pred, teraz)
        return None if ok else BEZ_POHYBU
    if domena == "lock" and not teraz.attributes.get("assumed_state"):
        return None if teraz.state in (("locked", "locking") if zamer == ZAPNI else ("unlocked", "unlocking", "open", "opening")) else INY_ZAMOK
    if domena in SPUSTANE and zamer == ZAPNI:
        return None if teraz.state != pred.state else NESPUSTENE
    if domena == "script" and zamer == ZAPNI:
        ok = teraz.state == "on" or teraz.attributes.get("last_triggered") != pred.attributes.get("last_triggered")
        return None if ok else NESPUSTENE
    if domena not in SPINANE:
        return None
    jas = _cislo(hodnoty.get("brightness")) if zamer == SVETLO else None
    if zamer == VYPNI or jas == 0:
        return None if teraz.state == "off" else NEREAGUJE
    if teraz.state != "on":
        return NEREAGUJE
    if zamer == SVETLO and not _jas_sedi(jas, pred, teraz):
        return INY_JAS
    return INA_FARBA if zamer == SVETLO and not _farba_sedi(hodnoty.get("color"), _cislo(hodnoty.get("temperature")), teraz) else None


# --- čo o tom povedať -----------------------------------------------------------------------------------

def _mena(mena: list) -> str:
    return " a ".join(filter(None, (", ".join(mena[:-1]), mena[-1])))


def _pocet(domeny: list) -> str:
    """Len pre štyri a viac, menej zariadení sa vymenuje."""
    styri, viac = MNOZNE.get(domeny[0], ZARIADENIA) if len(set(domeny)) == 1 else ZARIADENIA
    return f"{CISLA.get(len(domeny), len(domeny))} {styri if len(domeny) == 4 else viac}"


def _co_zlyhalo(zle: list) -> str:
    dovody = list(dict.fromkeys(d for _, _, d in zle))
    if len(zle) > NAJVIAC_MIEN:
        tvary = DOVODY[dovody[0] if len(dovody) == 1 else NEREAGUJE]
        return f"{_pocet([d for _, d, _ in zle])} {tvary[len(zle) == 4]}"      # štyri nereagujú, päť nereaguje
    skupiny = [(d, [meno for meno, _, x in zle if x == d]) for d in dovody]
    return ", ".join(f"{_mena(mena)} {DOVODY[d][len(mena) > 1]}" for d, mena in skupiny)


def veta(zamer: str, dobre: list, zle: list) -> str:
    """Jedna odpoveď pre človeka. `dobre` sú (meno, doména), `zle` (meno, doména, dôvod)."""
    zlyhalo = _co_zlyhalo(zle)
    velke = zlyhalo[:1].upper() + zlyhalo[1:]
    if not dobre:
        return f"{velke}."
    domeny = [d for _, d in dobre]
    bezne, podla_domeny = SLOVESA[zamer]
    sloveso = podla_domeny.get(domeny[0], bezne) if len(set(domeny)) == 1 else bezne
    if len(dobre) > NAJVIAC_MIEN:
        return f"{sloveso} {_pocet(domeny)}, {zlyhalo}."
    return f"{sloveso}: {_mena([meno for meno, _ in dobre])}. {velke}."


def veta_o_teplote(meno: str, ma: float, mala: float) -> str:
    ma, mala = (f"{t:g}".replace(".", ",") for t in (ma, mala))
    return f"{meno} má nastavenú teplotu {ma} °C, nie {mala} °C."


# --- Home Assistant ---------------------------------------------------------------------------------------

class Pravda:
    def __init__(self, hass, spi=asyncio.sleep):
        self.hass, self._spi = hass, spi
        self.posledne = {}

    def skontroluj(self, izba):
        zaznam = self.posledne.get(izba)
        if not zaznam or self.hass.loop.time() - zaznam[0] > 600:
            return "Neviem, ktorý povel máte na mysli. Čo mám skontrolovať?"
        _, zamer, hodnoty, ciele = zaznam
        zle = []
        for eid, pred in ciele.items():
            stav = self.hass.states.get(eid)
            chyba = (NEREAGUJE if not stav or neodpoveda(stav) or stav.attributes.get("assumed_state")
                     else dovod(zamer, hodnoty, pred, stav))
            if chyba:
                zle.append((pred.name, _domena(pred), chyba))
        if zle:
            return veta(zamer, [], zle)
        return "Zariadenie teraz hlási požadovaný stav. Či naozaj funguje, neviem overiť."

    def spusti(self) -> None:
        self.nasad()
        self.hass.bus.async_listen("component_loaded", self._nova_sucast)

    @callback
    def _nova_sucast(self, udalost) -> None:
        """Prvé svetlo či termostat pridané za behu prinesie svoj zámer až teraz."""
        if udalost.data.get("component") in ("intent", "light", "climate"):
            async_call_later(self.hass, NESKOR, self.nasad)

    @callback
    def nasad(self, *_) -> None:
        """Dá sa opakovať: obalí len to, čo ešte obalené nie je."""
        zapisane = self.hass.data.get(intent.DATA_KEY) or {}
        for zamer in ZAMERY:
            spracovanie = zapisane.get(zamer)
            # Zámer, ktorý si zariadenia najprv vyberie, ich sem odovzdá, preto poznáme mená, aj keď zlyhá všetko.
            miesto = "async_handle_states" if hasattr(spracovanie, "async_handle_states") else "async_handle"
            povodne = getattr(spracovanie, miesto, None)
            if povodne is not None and not getattr(povodne, "pravda", False):
                setattr(spracovanie, miesto, self._obal(zamer, povodne))

    def _obal(self, zamer: str, povodne):
        async def overene(ziadost, *zhoda):
            vysledky = OVERENIA.get()
            if vysledky is not None:
                miesto = len(vysledky)
                vysledky.append(False)
            do = self.hass.loop.time() + STROP
            pred = {s.entity_id: s for s in self.hass.states.async_all()}
            try:
                odpoved = await povodne(ziadost, *zhoda)
            except intent.IntentHandleError:
                stavy = zhoda[0].states if zhoda else []
                if not stavy:
                    raise
                odpoved = ziadost.create_response()
                odpoved.async_set_results([], [intent.IntentResponseTarget(
                    name=s.name, type=intent.IntentResponseTargetType.ENTITY, id=s.entity_id) for s in stavy])
                self._chyba(odpoved, "Nepodarilo sa mi to urobiť.")
            try:
                overene_ciele = await self._over(zamer, ziadost, odpoved, pred, do)
                if vysledky is not None and overene_ciele:
                    druh = odpoved.response_type
                    vysledky[miesto] = getattr(druh, "value", druh) == "action_done"
            except Exception as e:                          # kontrola nesmie pokaziť povel, ktorý sa už vykonal
                _LOGGER.error("Výsledok povelu sa nepodarilo overiť (%s)", type(e).__name__)
            return odpoved
        overene.pravda = True
        return overene

    @staticmethod
    def _chyba(odpoved, text: str) -> None:
        odpoved.async_set_error(intent.IntentResponseErrorCode.FAILED_TO_HANDLE, text)

    async def _over(self, zamer: str, ziadost, odpoved, pred: dict, do: float) -> bool:
        hodnoty = {k: v.get("value") for k, v in ziadost.slots.items()}
        entity = [c for c in odpoved.success_results if c.type == intent.IntentResponseTargetType.ENTITY and c.id in pred]
        zlyhane = {c.id: NEREAGUJE if c.id in pred and neodpoveda(pred[c.id]) else NEPRIJIMA for c in odpoved.failed_results}
        if izba := IZBA.get():
            ciele = {c.id: pred[c.id] for c in (*entity, *odpoved.failed_results) if c.id in pred}
            self.posledne.pop(izba, None)
            if ciele and len(ciele) <= 100:
                self.posledne[izba] = self.hass.loop.time(), zamer, hodnoty, ciele
        zlyhane.update({c.id: NEREAGUJE for c in entity if neodpoveda(pred[c.id])})
        zlyhane.update(await self._pockaj(zamer, hodnoty, {c.id: pred[c.id] for c in entity if c.id not in zlyhane}, do))
        if not zlyhane:
            return bool(entity) and all(c.type != intent.IntentResponseTargetType.ENTITY or
                                        (c.id in pred and self.hass.states.get(c.id) is not None)
                                        for c in odpoved.success_results)
        zle = [c for c in (*entity, *odpoved.failed_results) if c.id in zlyhane]
        dobre = [c for c in odpoved.success_results if c.id not in zlyhane]
        dobre_entity = [c for c in entity if c.id not in zlyhane]
        text = veta(zamer, [(c.name, c.id.partition(".")[0]) for c in dobre_entity],
                    [(c.name, c.id.partition(".")[0], zlyhane[c.id]) for c in zle])
        if not dobre_entity:
            odpoved.async_set_results([], zle)
            self._chyba(odpoved, self._o_teplote(zle[0], hodnoty) if zlyhane[zle[0].id] == INA_TEPLOTA else text)
            return False
        odpoved.async_set_results(dobre, zle)
        # Keď sú všetky ciele v izbe s hlasovou jednotkou, Home Assistant namiesto vety len pípne. Toto treba povedať.
        odpoved.async_set_states([])
        odpoved.async_set_speech(text)
        return False

    async def _pockaj(self, zamer: str, hodnoty: dict, pred: dict, do: float) -> dict:
        """Čaká, len kým niečo mlčí. Vráti tých, čo sa nezmenili, aj s dôvodom."""
        caka = pred
        while True:
            dovody = {eid: d for eid in caka if (d := dovod(zamer, hodnoty, pred[eid], self.hass.states.get(eid) or pred[eid]))}
            zvysok = do - self.hass.loop.time()
            if not dovody or zvysok < 0.001:
                return dovody
            caka = dovody
            await self._spi(min(KROK, zvysok))

    def _o_teplote(self, ciel, hodnoty: dict) -> str:
        stav = self.hass.states.get(ciel.id)
        ma, mala = _cislo(stav.attributes.get("temperature") if stav else None), _cislo(hodnoty.get("temperature"))
        return veta(TEPLOTA, [], [(ciel.name, "climate", INA_TEPLOTA)]) if ma is None else veta_o_teplote(ciel.name, ma, mala)
