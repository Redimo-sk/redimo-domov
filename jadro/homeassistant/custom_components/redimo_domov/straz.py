"""Strážca: citlivé a neisté zariadenie hlas ani AI nedostanú, nech je v ponuke čokoľvek.

Home Assistant sa pred každým povelom pýta ExposedEntities.async_should_expose. Strážca túto otázku obalí a odpovie „nie“
podľa toho, čo je v registroch, stavoch a skriptoch práve teraz. Keď nevie odpovedať, odpoveď je tiež „nie“.

Kým sa písaná veta len plánuje (PLAN), strážca pustí k AI len čítanie a zápis do plánu. Každý iný nástroj, zámer či skript
zastaví skôr, než by čokoľvek zapol alebo povedal. O pláne potom rozhodne aplikacia.py podľa práv človeka.
"""
from __future__ import annotations

import logging
import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from itertools import chain

from homeassistant.components import homeassistant as ponuka_ha
from homeassistant.components.homeassistant.const import DATA_EXPOSED_ENTITIES
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, intent

from .triedenie import ASISTENTI, BEZNE, DOMENY, NEISTE, OVLADA_HLAS, PODLA_NAZVU, ZAPINANIE, Dom, _akcie, _hodnoty, _sablona, _texty
from .ziadosti import druhy_zariadenia

try:                                            # keď ich nový Home Assistant presunie, obal ponuky musí platiť ďalej
    from homeassistant.components.homeassistant.llm import CallActionTool
    from homeassistant.components.script.llm import ScriptTool
except ImportError:
    CallActionTool = ScriptTool = None
try:
    from homeassistant.helpers import llm
except ImportError:
    llm = None

_LOGGER = logging.getLogger(__name__)
SKUSKA = "lock.redimo_domov_samokontrola"        # nikdy neexistuje, pýta sa na ňu len samokontrola
POSUDZOVANE = PODLA_NAZVU | {"climate"}
# Z atribútov rozhodujú o zaradení len tieto. „restored“ sa mení, keď sa entita načíta nanovo, napríklad skript.
SLEDOVANE = ("friendly_name", "device_class", "entity_id", "max_temp", "temperature_unit", "restored")
# Pri úniku plynu dostane hlas aj AI len to, čo nič nespína: stavy, polohu, počasie, kalendár a zoznamy.
LEN_CITA = frozenset({"sensor", "binary_sensor", "weather", "person", "device_tracker", "sun", "zone", "calendar", "todo",
                      "event"})

# --- len naplánuj ---------------------------------------------------------------------------------
NAJVIAC_KROKOV = 8
ZAMER_DOM, ZAMER_POVEL = "RedimoDomovPlanDom", "RedimoDomovPlanPovel"        # zámery aplikacia.py: čítanie a zápis do plánu
NASTROJE = "redimo_domov__"
NASTROJE_PLANU = (NASTROJE + "plan_dom", NASTROJE + "naplanuj")
# Nástroje a zámery Home Assistanta, ktoré len čítajú. Pri plánovaní prejdú len tie, nové meno ostane zastavené.
CITANIE = frozenset({"GetLiveContext", "GetDateTime", "HassGetState", "HassGetWeather", "HassGetCurrentDate",
                     "HassGetCurrentTime", "todo_get_items", "calendar_get_events"})
LEN_PLAN = ("Teraz sa povely len plánujú a nič sa nevykoná. Povel zapíš nástrojom redimo_domov__naplanuj, o ostatnom "
            "rozhodne dom.")


@dataclass
class Plan:
    """Povely, ktoré AI navrhla. Nič z toho sa nevykonalo; o každom rozhodne aplikacia.py podľa práv človeka `osoba`."""
    osoba: str
    kroky: list = field(default_factory=list)       # (entita, akcia, hodnota)
    zastavene: int = 0                              # iné povely, ktoré strážca nepustil

    def pridaj(self, krok: tuple) -> bool:
        if len(self.kroky) >= NAJVIAC_KROKOV:
            return False
        self.kroky.append(krok)
        return True


PLAN: ContextVar = ContextVar("redimo_domov_plan", default=None)


def unik_plynu(hass) -> bool:
    """Aj priamy povel hlasu alebo aplikácie musí počkať na koniec úniku. Platí snímač aj zápis dohľadu, ktorý preklenie
    výpadok snímača počas poplachu."""
    dohlad = hass.states.get("sensor.redimo_domov_dohlad")
    poplachy = (dohlad.attributes.get("poplachy") or {}) if dohlad else {}
    return (any(p.get("druh") == "plyn" for p in poplachy.values())
            or any(s.state == "on" and s.attributes.get("device_class") == "gas" for s in hass.states.async_all("binary_sensor")))


def zastav_pri_plane() -> bool:
    """Plánuje sa práve? Potom sa povel nevykoná, len sa zaráta medzi zastavené."""
    plan = PLAN.get()
    if plan is not None:
        plan.zastavene += 1
    return plan is not None


def _nastavenia(hass, cast: str) -> list:
    """Skripty alebo automatizácie s nastavením, ktoré práve platí; predlohy sú už doplnené."""
    komponent = hass.data.get(cast)
    return [(e.entity_id, e.raw_config) for e in komponent.entities] if komponent else []


def zostav_dom(hass, skripty: list | None = None, urcene: dict | None = None, povolene: dict | None = None) -> Dom:
    """Tie isté údaje, aké číta poistka na mozgu cez WebSocket, len priamo z pamäti.

    Chýbajúce pole je zámerne chyba: tichá medzera by z tlačidla brány urobila obyčajné tlačidlo.
    """
    register, zariadenia = er.async_get(hass), dr.async_get(hass)
    entity = [e.extended_dict for e in register.entities.values()]
    stavy = [{"entity_id": s.entity_id, "attributes": s.attributes} for s in hass.states.async_all()]
    nacitane = dict(_nastavenia(hass, "script") if skripty is None else skripty)
    vsetky = {x["entity_id"] for x in chain(entity, stavy) if x["entity_id"].startswith("script.")}
    dom = Dom(
        entity, {e["entity_id"]: e for e in entity},
        [z.dict_repr for z in chain(zariadenia.devices, zariadenia.child_devices)], stavy, {},
        {eid: nacitane.get(eid) for eid in vsetky},
        [{"area_id": o.id, "name": o.name, "floor_id": o.floor_id, "labels": o.labels}
         for o in ar.async_get(hass).async_list_areas()],
        {stare: {"split_ids": [z.id for z in casti]}
         for stare, casti in zariadenia._devices.get_composite_splits().items()}, urcene, povolene)
    dom.spustace = oznac_spustace(dom, _nastavenia(hass, "automation"), nacitane)
    return dom


class Strazca:
    # Kto s asistentom hovorí a či o zariadení smie vedieť; doplnia ich členovia domácnosti (clenovia.py).
    ziadatel, smie_ziadatel = None, staticmethod(lambda eid: True)

    def __init__(self, hass, urcene: dict | None = None, povolene: dict | None = None):
        self.hass, self._dom, self._skripty, self._urcene = hass, None, [], urcene or {}
        self._povolene = povolene or {}                     # skripty modulov pre AI s odtlačkom obsahu
        # Svetlá a iné inak bežné zariadenia, ktoré vlastník označil alebo spúšťajú otváranie.
        self._navyse = {eid for eid, druh in self._urcene.items() if druh != BEZNE}
        self._zlyhal, self._ohlasene, self._skusky = False, False, 0
        self._nic = False                                   # nedá sa zistiť ani to, čo spúšťa automatizácie
        self._kamery = None                                 # prístroje, na ktorých je kamera

    def nasad(self) -> None:
        """Najprv sledovanie zmien, až potom obal: strážca so starým obrazom domu by klamal."""
        self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._zmena_stavu)
        for udalost in (er.EVENT_ENTITY_REGISTRY_UPDATED, dr.EVENT_DEVICE_REGISTRY_UPDATED, ar.EVENT_AREA_REGISTRY_UPDATED):
            self.hass.bus.async_listen(udalost, self._zmena_registra)
        self.hass.bus.async_listen("automation_reloaded", self._zmena_automatizacii)
        ponuka = self.hass.data[DATA_EXPOSED_ENTITIES]
        for meno in ("async_should_expose", "async_get_should_expose"):
            setattr(ponuka, meno, self._obal(getattr(ponuka, meno)))
        if ScriptTool is not None:
            ScriptTool.async_call = self._obal_nastroja(ScriptTool.async_call, self._smie_skript)
            CallActionTool.async_call = self._obal_nastroja(CallActionTool.async_call, self._smie_akciu)
        # Nie skôr: zoznam mien, podľa ktorého Home Assistant rozumie vetám, je spoločný pre všetkých a pamätá si ho.
        for kde, meno, kontext in ((intent, "async_handle", lambda a, k: k.get("context") or a[5]),
                                   (llm, "async_get_api", lambda a, k: (k.get("llm_context") or a[2]).context),
                                   (getattr(llm, "APIInstance", None), "async_call_tool", lambda a, k: a[0].llm_context.context)):
            if hasattr(kde, meno):
                setattr(kde, meno, self._obal_ziadatela(getattr(kde, meno), kontext))
        planu = (ZAMER_DOM, ZAMER_POVEL)
        for kde, meno, nazov, nase in (
                (intent, "async_handle", lambda a, k: k.get("intent_type") or a[2], lambda m: m in planu),
                (getattr(llm, "APIInstance", None), "async_call_tool", lambda a, k: (k.get("tool_input") or a[1]).tool_name,
                 lambda m: m in planu or m in NASTROJE_PLANU)):
            if hasattr(kde, meno):
                setattr(kde, meno, self._obal_planu(getattr(kde, meno), nazov, nase))

    # --- čo je teraz citlivé ---------------------------------------------------------------------

    @callback
    def _zmena_stavu(self, udalost) -> None:
        stary, novy = udalost.data["old_state"], udalost.data["new_state"]
        if stary is None or novy is None or any(stary.attributes.get(k) != novy.attributes.get(k) for k in SLEDOVANE):
            self._zabudni()

    @callback
    def _zmena_registra(self, udalost) -> None:
        if set(udalost.data.get("changes") or ("neviem",)) != {"options"}:        # voľby ponuky zaradenie nemenia
            self._zabudni()

    @callback
    def _zmena_automatizacii(self, _udalost) -> None:
        self._zabudni()

    def _zabudni(self) -> None:
        self._dom, self._zlyhal, self._kamery = None, False, None

    def povol(self, povolene: dict) -> None:
        """Nový zoznam skriptov po zmene modulov, bez reštartu."""
        self._povolene = povolene
        self._zabudni()

    def dom(self) -> Dom:
        """Zaradenie platné v tejto chvíli. Neúspech sa do najbližšej zmeny neopakuje, aby stovka otázok nezdržala povel."""
        skripty = _nastavenia(self.hass, "script")
        if skripty != self._skripty:
            self._zabudni()
        if self._zlyhal:
            raise HomeAssistantError("Zariadenia sa nepodarilo zaradiť.")
        if self._dom is None:
            self._zlyhal, self._skripty = True, skripty
            spustace = v_spustacoch(self.hass)              # platí, len keby zaradenie zlyhalo
            self._nic, self._navyse = self._nic or spustace is None, self._navyse | (spustace or set())
            self._dom = zostav_dom(self.hass, skripty, self._urcene, self._povolene)
            self._navyse = {eid for eid in (*self._dom.spustace, *self._urcene) if self._dom.druhy.get(eid)}
            self._zlyhal = self._ohlasene = self._nic = False
        return self._dom

    def _unik_plynu(self) -> bool:
        return unik_plynu(self.hass)

    def citliva(self, eid: str) -> bool:
        domena = eid.partition(".")[0]
        if domena not in LEN_CITA and self._unik_plynu():
            return True
        if domena in DOMENY or domena not in ("light", "switch") and self._na_kamere(eid):
            return True
        stav = self.hass.states.get(eid)
        if domena not in POSUDZOVANE and (stav is None or "entity_id" not in stav.attributes):
            return self._je_navyse(eid)                     # svetlo či snímač, ktoré nie je skupinou
        dom = self.dom()
        return eid not in dom.druhy or bool(druhy_zariadenia(dom, eid))

    def _na_kamere(self, eid: str) -> bool:
        """Snímač osoby či pohybu, počet osôb aj snímka z prístroja kamery prezradia, kto je vonku. Snímače z rolí kamier
        dostane strážca od vlastníka ako kamery (urcene_zariadenia v profile)."""
        register = er.async_get(self.hass)
        if self._kamery is None:
            self._kamery = {e.device_id for e in register.entities.values() if e.entity_id.startswith("camera.")} - {None}
        zaznam = register.async_get(eid)
        return zaznam is not None and zaznam.device_id in self._kamery

    def _je_navyse(self, eid: str) -> bool:
        """Lacná odpoveď pre svetlá. Keď sa dom nedá zaradiť, platí posledné známe a hlas nedostane ani svetlá zo spúšťačov
        automatizácií; o ostatné rodina nepríde."""
        if self._dom is None and not self._zlyhal:
            try:
                self.dom()
            except Exception:
                _LOGGER.exception("Zariadenia sa nepodarilo zaradiť, pri svetlách platí posledné známe zaradenie")
        return self._nic or eid in self._navyse

    # --- obaly -----------------------------------------------------------------------------------

    def _obal(self, povodna):
        @callback
        def strazena(assistant: str, entity_id: str) -> bool:
            if entity_id == SKUSKA:
                self._skusky += 1
                return False
            try:
                return bool(povodna(assistant, entity_id)) and not self.citliva(entity_id) and self.smie_ziadatel(entity_id)
            except Exception:
                if not self._ohlasene:
                    _LOGGER.exception("Strážca nevedel posúdiť zariadenie, hlas ho nedostane")
                self._ohlasene = True
                return False
        return strazena

    def _obal_nastroja(self, povodny, smie):
        """Dva nástroje AI sa na ponuku v okamihu povelu nepýtajú: skript a ľubovoľná akcia správcovskej AI."""
        async def strazeny(nastroj, hass, tool_input, llm_context):
            if zastav_pri_plane():
                raise HomeAssistantError(LEN_PLAN)
            if not smie(nastroj, tool_input, llm_context):
                raise HomeAssistantError("Toto hlas ani AI spustiť nesmú. Citlivé zariadenie potvrdí vždy človek.")
            return await povodny(nastroj, hass, tool_input, llm_context)
        strazeny.strazca = self
        return strazeny

    def _obal_planu(self, povodna, nazov, nase):
        """Kým sa plánuje, prejde len čítanie a nástroje plánu. `nazov(a, k)` je meno nástroja či zámeru, `nase(meno)` povie,
        či je to nástroj plánu. Meno, ktoré sa nedá zistiť, sa nepustí."""
        async def len_citanie(*a, **k):
            if PLAN.get() is not None:
                try:
                    meno = nazov(a, k)
                except (AttributeError, IndexError):
                    meno = None
                if meno not in CITANIE and not (meno and nase(meno)) and zastav_pri_plane():
                    raise HomeAssistantError(LEN_PLAN)
            return await povodna(*a, **k)
        len_citanie.plan = self
        return len_citanie

    def plan_plati(self) -> bool:
        """Zastaví strážca pri plánovaní všetko okrem čítania? Bez oboch obalov sa plán odmietne."""
        return all(getattr(getattr(kde, meno, None), "plan", None) is self
                   for kde, meno in ((intent, "async_handle"), (getattr(llm, "APIInstance", None), "async_call_tool")))

    def _obal_ziadatela(self, povodna, kontext):
        """Povel z telefónu nesie účet človeka. Kým sa vybavuje, ponuka zariadení sa zúži na to, čo smie vidieť on."""
        async def so_ziadatelom(*a, **k):
            if self.ziadatel is None:
                return await povodna(*a, **k)
            try:
                ucet = getattr(kontext(a, k), "user_id", None)
            except (AttributeError, IndexError):
                ucet = None
            znak = self.ziadatel.set(ucet)
            try:
                return await povodna(*a, **k)
            finally:
                self.ziadatel.reset(znak)
        return so_ziadatelom

    def _smie_skript(self, nastroj, _vstup, llm_context) -> bool:
        kluc = nastroj._action
        eid = er.async_get(self.hass).async_get_entity_id("script", "script", kluc) or f"script.{kluc}"
        return ponuka_ha.async_should_expose(self.hass, llm_context.assistant, eid)

    def _smie_akciu(self, _nastroj, vstup, _llm_context) -> bool:
        krok = {k: vstup.tool_args.get(k) for k in ("action", "target", "data")}
        dom = self.dom()
        if self._unik_plynu():                                  # pri plyne AI nespustí žiadnu akciu
            return False
        return not dom.co_ovladaju([krok]) and not self._podsuva(dom, krok)

    def _podsuva(self, dom: Dom, krok: dict) -> bool:
        """Overený skript berie od AI len svoje polia. Inou premennou by sa mu dalo vnútiť, čo má zapnúť."""
        domena, _, nazov = str(krok["action"]).strip().lower().partition(".")
        if domena not in ("script", "homeassistant"):
            return False
        premenne = krok["data"] or {}
        if domena == "homeassistant" or nazov in ZAPINANIE:
            ciele = dom._ciele("script", krok)[0]
            premenne = premenne.get("variables") or {} if isinstance(premenne, dict) else premenne
        else:
            ciele = dom._iny_skript(nazov)[1]
        polia = [set(config.get("fields") or {}) for eid, config in self._skripty if eid in ciele & set(dom.overene)]
        return bool(polia) and (not isinstance(premenne, dict) or any(set(premenne) - p for p in polia))

    def plati(self) -> bool:
        """Samokontrola: pýta sa tými istými cestami ako Home Assistant a overí, že otázka prišla až sem."""
        pred, odpovede = self._skusky, []
        try:
            for otazka in (ponuka_ha.async_should_expose, intent.async_should_expose):
                odpovede += [otazka(self.hass, asistent, SKUSKA) for asistent in ASISTENTI]
            self.dom()
            return (not any(odpovede) and self._skusky - pred == len(odpovede)
                    and all(getattr(getattr(nastroj, "async_call", None), "strazca", None) is self
                            for nastroj in (ScriptTool, CallActionTool)))
        except Exception:
            _LOGGER.exception("Samokontrola strážcu zlyhala")
            return False


# --- čo spúšťa otváranie ---------------------------------------------------------------------------

POMOCNICI = {"input_button", "input_boolean", "button"}
OTVARANIE = {"zamky", "brany", "alarm", "ventily", "ohrev", NEISTE}
# Bezpečný smer, služba aj krok z editora zariadení: zamknúť, zavrieť, zastaviť, strážiť, vypnúť ohrev.
BEZPECNE = {"lock.lock", "cover.close_cover", "cover.close_cover_tilt", "cover.stop_cover", "cover.stop_cover_tilt",
            "cover.close", "cover.close_tilt", "cover.stop", "valve.close_valve", "valve.stop_valve", "water_heater.turn_off",
            "climate.turn_off", "siren.turn_on", "alarm_control_panel.alarm_trigger", "alarm_control_panel.trigger",
            "script.turn_off"}
BEZPECNE_ZACIATKY = ("alarm_control_panel.alarm_arm_", "alarm_control_panel.arm_", "camera.")
REZIM = {"climate.set_hvac_mode": "hvac_mode", "water_heater.set_operation_mode": "operation_mode"}
MENO_ENTITY = re.compile(r"(?=\b([a-z_]+\.[a-z0-9_]+))")       # nájde aj light.x v zápise states.light.x.state


def v_spustacoch(hass) -> set | None:
    """Všetko, čo sa spomína v spúšťačoch automatizácií. Hrubé, zato to ide aj vtedy, keď sa dom zaradiť nedá.

    None znamená, že sa nedá prečítať ani to; hlas vtedy nedostane nič, kým sa dom znova nezaradí.
    """
    try:
        texty = {text for _, config in _nastavenia(hass, "automation") if isinstance(config, dict)
                 for text in _texty(config.get("triggers", config.get("trigger")))}
        z_registra = {e.entity_id for e in er.async_get(hass).entities.values() if e.device_id in texty or e.id in texty}
        return {eid for text in texty for eid in MENO_ENTITY.findall(text)} | z_registra
    except Exception:
        _LOGGER.exception("Spúšťače automatizácií sa nedajú prečítať")
        return None


def _entity_udalosti(cast) -> list:
    """Entity, na ktoré sa pýta spúšťač typu udalosť; bývajú aj vo vnorených údajoch, napríklad volanie služby."""
    if not isinstance(cast, dict):
        return []
    return [cast.get("entity_id"), *(x for hodnota in cast.values() for x in _entity_udalosti(hodnota))]


def _spustace(dom: Dom, spustac) -> set:
    """Entity, ktorých zmena automatizáciu spustí."""
    if isinstance(spustac, (list, tuple)):
        return {eid for s in spustac for eid in _spustace(dom, s)}
    if not isinstance(spustac, dict) or spustac.get("enabled") is False:
        return set()
    druh = str(spustac.get("trigger") or spustac.get("platform") or "")
    if druh == "event":                                     # v iných udalostiach je entita len údaj, nie príčina
        typy = _hodnoty(spustac.get("event_type"))
        pricina = any(_sablona(typ) or typ in ("state_changed", "call_service") for typ in typy)
        domena, kde = "", {"entity_id": _entity_udalosti(spustac.get("event_data"))} if pricina else {}
    elif druh == "device":                                  # bez entity je to udalosť prístroja, napríklad ovládača
        domena = str(spustac.get("domain"))
        kluc = "entity_id" if spustac.get("entity_id") else "device_id"
        kde = {kluc: spustac.get(kluc)} if kluc == "entity_id" or domena in OVLADA_HLAS else {}
    else:                                                   # state, numeric_state aj light.turned_on s cieľom
        domena, kde = druh.partition(".")[0], spustac
    najdene = dom._ciele(domena, kde)[0] | _spustace(dom, spustac.get("triggers"))
    return najdene | {eid for text in _texty(spustac) if _sablona(text) for eid in MENO_ENTITY.findall(text)}


def _s_clenmi(dom: Dom, entity: set) -> set:
    """Skupina sa zmení, aj keď hlas zapne len jedného jej člena."""
    vsetky, nove = set(entity), set(entity)
    while nove:
        nove = {clen for eid in nove for clen in dom._obsah(eid)} - vsetky
        vsetky |= nove
    return vsetky


def _bezpecny_smer(nazov: str, akcia: dict) -> bool:
    if nazov in REZIM:
        return any(isinstance(cast, dict) and cast.get(REZIM[nazov]) in ("off", False) for cast in (akcia, akcia.get("data")))
    return nazov in BEZPECNE or nazov.startswith(BEZPECNE_ZACIATKY)


def _otvaracie_kroky(dom: Dom, kroky) -> list:
    """Kroky, ktoré nejdú bezpečným smerom: (druhy priamo zo služby, ciele, či krok len vypína)."""
    najdene = []
    for akcia in _akcie(kroky):
        nazov = akcia.get("action") or akcia.get("service") or f"{akcia.get('domain')}.{akcia.get('type')}"
        nazov = str(nazov).strip().lower()
        if nazov == "automation.trigger":                   # do spustenej automatizácie vidno rovnako ako do skriptu
            ciele, nejasne = dom._ciele("automation", akcia)
            najdene.append(({NEISTE: False} if nejasne or not ciele else {}, ciele, False))
        elif not _bezpecny_smer(nazov, akcia) and (krok := dom._krok(akcia)):
            najdene.append((krok[0], krok[1], nazov.endswith(".turn_off")))
    return najdene


def _co_otvori(dom: Dom, kroky: list, skripty: dict, oznacene: set) -> set:
    """Druhy, ktoré kroky odomknú, otvoria či zapnú. NEISTE = do niektorého kroku program nevidí."""
    druhy = set()
    for priamo, ciele, vypina in kroky:
        druhy.update(druh if iste else NEISTE for druh, iste in priamo.items())
        for ciel in ciele:
            if ciel in skripty:
                druhy |= skripty[ciel]
                if NEISTE in skripty[ciel] or ciel in oznacene:
                    druhy.update(dom._druhy(ciel))          # do skriptu nevidno, tak aspoň podľa mena
            else:
                druhy.update(d for d in dom._druhy(ciel) if not (d == "ohrev" and vypina and ciel not in oznacene))
    return druhy & OTVARANIE


def oznac_spustace(dom: Dom, automatizacie: list, skripty: dict) -> dict:
    """Zariadenia, ktorých zmena odomyká, otvára, vypína alarm alebo zapína ohrev, zaradí medzi citlivé.

    Vráti {entita: naozaj otvára}; False znamená, že program do automatizácie nevidí. Opakuje sa, kým pribúda, lebo jedna
    automatizácia môže stlačiť spúšťač druhej.
    """
    dvojice, oznacene, zmena, spustene = [], set(), True, {}
    for automatizacia, config in automatizacie:
        if not isinstance(config, dict):
            continue
        akcie = config.get("actions", config.get("action")) or []
        spustene[automatizacia] = _otvaracie_kroky(dom, akcie)
        spustace = _spustace(dom, [config.get("triggers", config.get("trigger")),
                                   *(akcia.get("wait_for_trigger") for akcia in _akcie(akcie))])
        spustace = {eid for eid in _s_clenmi(dom, spustace) if eid.partition(".")[0] in OVLADA_HLAS and dom.druhy.get(eid) == {}}
        if spustace:
            dvojice.append((spustace, spustene[automatizacia]))
    if not dvojice:
        return {}
    obsah = {**spustene, **{eid: _otvaracie_kroky(dom, c["sequence"]) for eid, c in skripty.items()
                            if isinstance(c, dict) and "sequence" in c}}
    otvara: dict = {eid: set() for eid in obsah}
    while zmena:
        zmena = False
        for eid, kroky in obsah.items():
            druhy = _co_otvori(dom, kroky, otvara, oznacene)
            zmena = zmena or not druhy <= otvara[eid]
            otvara[eid] |= druhy
        if zmena:                                           # najprv sa ustáli, čo skripty a automatizácie robia
            continue
        for spustace, kroky in dvojice:
            druhy = _co_otvori(dom, kroky, otvara, oznacene)
            for eid in spustace:
                nove = druhy if eid.partition(".")[0] in POMOCNICI else druhy - {NEISTE}
                if nove and dom._pridaj(eid, dict.fromkeys(nove, False)):
                    oznacene.add(eid)
                    zmena = True
        if zmena:
            dom._podla_obsahu()                             # scény a skupiny, v ktorých spúšťač je
    return {eid: set(dom.druhy[eid]) != {NEISTE} for eid in oznacene}


# --- čo si domácnosť napísala sama -----------------------------------------------------------------

def _pocuva_vety(spustace) -> bool:
    if isinstance(spustace, (list, tuple)):
        return any(_pocuva_vety(s) for s in spustace)
    return isinstance(spustace, dict) and (
        "conversation" in (spustace.get("trigger"), spustace.get("platform")) or _pocuva_vety(spustace.get("triggers")))


def obchadzky(dom: Dom, automatizacie: list, zamery: dict) -> dict:
    """Vlastné vety, ktoré citlivé zariadenie ovládajú alebo môžu ovládať bez potvrdenia: {označenie: meno pre človeka}."""
    najdene = {}
    for eid, config in automatizacie:
        if isinstance(config, dict) and _pocuva_vety(config.get("triggers", config.get("trigger"))):
            if dom.co_ovladaju(config.get("actions", config.get("action")) or []):
                najdene[eid] = dom.meno(eid)
    for zamer, config in zamery.items():
        druhy = set(dom.co_ovladaju((config or {}).get("action") or []))
        # Zámery modulov skúša vydanie, preto sa pri nich hlási len to, čo je isto citlivé.
        if druhy - ({NEISTE} if zamer.startswith("RedimoDomov") else set()):
            najdene[f"intent_script.{zamer}"] = f"vlastná veta {zamer}"
    return najdene


def najdi_obchadzky(hass, dom: Dom, zamery: dict) -> dict:
    return obchadzky(dom, _nastavenia(hass, "automation"), zamery)
