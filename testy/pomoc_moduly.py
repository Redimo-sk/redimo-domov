"""Skúšanie modulov bez Home Assistanta: šablóny, vety a dej vo virtuálnom čase.

    vyhodnot("{{ is_state('light.a', 'on') }}", {"light.a": "on"}, TERAZ)      # True, druh hodnoty ako v HA
    dom = Dom(bohata(), {"light.a": "off"}, moduly=("hlas", "svetla"))
    dom.zmen("binary_sensor.pohyb", "on"); dom.cakaj(180)                      # automatizácie bežia samy
    dom.spusti("redimo_domov_povedz", text="Ahoj.")                            # odpoveď skriptu
    dom.volania                                                                # [(sekunda, služba, údaje)]

Stav je text alebo slovník {"stav", "atributy", "zmenene", "oblast", "zariadenie", "skryte"}. Dom pozná len to, čo
moduly smú používať. Neznáma časť automatizácie alebo neznáme meno v šablóne je chyba testu.
"""
from __future__ import annotations

import ast
import contextlib
import copy
import functools
import json
import math
import re
import sys
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import unquote

import jinja2
from jinja2.sandbox import ImmutableSandboxedEnvironment

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_domacnost  # noqa: E402
import kardea_moduly as km  # noqa: E402

TERAZ = datetime(2026, 1, 14, 18, 0, tzinfo=timezone.utc)
HLAS = km.Hlas("tts.vzor_hlas", "sk-SK", {"voice": "vzor"})
CHYBA = object()
nacitane = functools.lru_cache(maxsize=None)(km.nacitaj_moduly)       # moduly sa počas testov nemenia
_yaml = functools.lru_cache(maxsize=None)(km.nacitaj_yaml)


# --- domácnosti --------------------------------------------------------------------------------

def uprav(profil, **polia):
    """Kópia profilu alebo jeho časti s inými hodnotami."""
    return profil.__class__(**{**profil.__dict__, **polia})


def vzor():
    return kardea_domacnost.nacitaj(KOREN / "domacnost-vzor")


def _zapnute():
    return {m: True for m in kardea_domacnost.ZNAME_MODULY}


def bohata(moduly=None):
    """Vzorová domácnosť, ktorá má všetko: každú rolu každého modulu a prítomnosť každého člena."""
    p = vzor()
    moduly = nacitane() if moduly is None else moduly
    roly = dict(p.roly)
    for m in moduly.values():
        for r, meno in km.roly_modulu(m, p):
            entity = tuple(f"{r.domena[0]}.vzor_{meno.replace('.', '_')}{i}" for i in ("", "_2")[:1 + r.viac])
            roly[meno] = entity if r.viac else entity[0]
    osoby = tuple(uprav(o, pritomnost=o.pritomnost or f"person.vzor_{o.id}") for o in p.osoby)
    return uprav(p, roly=roly, osoby=osoby, moduly=_zapnute())


def chudobna(moduly=None):
    """Bez reproduktorov, satelitov a prítomnosti; z rolí má len povinné, inak by sa modul nenasadil."""
    p = vzor()
    moduly = nacitane() if moduly is None else moduly
    roly = {meno: f"{r.domena[0]}.vzor_{meno.replace('.', '_')}"
            for m in moduly.values() for r, meno in km.roly_modulu(m, p) if r.povinna}
    miestnosti = tuple(uprav(m, satelit=None, reproduktor=None, hlasenia=False) for m in p.miestnosti)
    return uprav(p, roly=roly, miestnosti=miestnosti, osoby=(uprav(p.osoby[0], pritomnost=None),), moduly=_zapnute())


def doplnok(priecinok) -> str:
    """Pridá medzi moduly rozrobený doplnok domácnosti z jeho priečinka a vráti jeho id."""
    id_ = km.DOPLNOK + Path(priecinok).name
    nacitane()[id_] = km.nacitaj_modul(Path(priecinok), id_=id_)
    return id_


def ako_ha(balik: dict) -> dict:
    """Balík po zlúčení v Home Assistante (config.py, _recursive_merge): prázdny slovník zmizne, zo zoznamu vypadnú prázdne položky."""
    def zluc(x):
        if isinstance(x, dict):
            return {k: zluc(v) for k, v in x.items() if v != {}}
        return [v for v in x if v] if isinstance(x, list) else x
    return {k: zluc(v) for k, v in balik.items()}


def vypln(profil, id_, nasadene=None, hlas=HLAS):
    """Balík a vety modulu tak, ako prídu do Home Assistanta."""
    moduly = nacitane()
    # Doplnok od agenta vypĺňa v dome oddelený proces. V skúške nie je systemd a profil je len v pamäti.
    with mock.patch.object(km.kardea_doplnok, "je_od_agenta", return_value=False):
        subory, _ = km.vypln_modul(moduly[id_], profil, tuple(moduly) if nasadene is None else nasadene, hlas)
    balik, vety = (subory[km.cesty(id_)[k]] for k in ("balik", "vety"))
    return ako_ha(copy.deepcopy(_yaml(balik, id_))), copy.deepcopy(_yaml(vety, id_)) if vety else None


# --- šablóny -----------------------------------------------------------------------------------

class Nezname(jinja2.Undefined):
    """Neznáme meno je chyba testu. Vetva if bez else je prázdny text, tak ako v Home Assistante."""

    def _pouzite(self, *a, **k):
        if self._undefined_hint is None:
            self._fail_with_undefined_error()
        return ""

    __str__ = _pouzite

    def __iter__(self):
        self._pouzite()
        return iter(())

    def __bool__(self):
        self._pouzite()
        return False


def slugify(text, oddelovac="_"):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", oddelovac, text).strip(oddelovac)


def _cislo(druh):
    def filter_(x, default=CHYBA):
        try:
            return int(float(x)) if druh is int else float(x)
        except (TypeError, ValueError):
            if default is CHYBA:
                raise ValueError(f"{x!r} nie je číslo a chýba náhrada") from None
            return default
    return filter_


def _bool(x, default=CHYBA):
    if isinstance(x, bool):
        return x
    if str(x).lower() in ("true", "yes", "on", "1", "enable"):
        return True
    if str(x).lower() in ("false", "no", "off", "0", "disable"):
        return False
    if default is CHYBA:
        raise ValueError(f"{x!r} nie je áno ani nie a chýba náhrada")
    return default


def _round(x, precision=0, method="common", default=CHYBA):
    x = _cislo(float)(x, default)
    if method in ("ceil", "floor"):
        x = getattr(math, method)(x * 10 ** precision) / 10 ** precision
    x = round(x, precision)
    return int(x) if precision == 0 else x


def hodnota(text: str):
    """Druh výsledku ako v Home Assistante: číslo, zoznam a slovník sa prečítajú, ostatné je text."""
    text = text.strip()
    try:
        x = ast.literal_eval(text)
    except (ValueError, TypeError, SyntaxError, MemoryError):
        return text
    if isinstance(x, (int, float)) and not isinstance(x, bool) and not re.fullmatch(r"-?(0|[1-9]\d*)(\.\d+)?", text):
        return text
    return text if isinstance(x, str) or x is None else x


class Stavy:
    """Objekt states: volanie, states['a.b'], states.light aj prechádzanie všetkých."""

    def __init__(self, dom, domena=None):
        self._dom, self._domena = dom, domena

    def _stav(self, entity_id):
        s = self._dom.stavy.get(entity_id)
        return s and SimpleNamespace(
            entity_id=entity_id, domain=entity_id.split(".")[0], object_id=entity_id.split(".")[1], state=s["stav"],
            attributes=s["atributy"], last_changed=s["zmenene"],
            # Kto sám od seba posiela tú istú hodnotu, má novší čas ohlásenia než zmeny.
            last_updated=s["zmenene"], last_reported=max(s["zmenene"], s.get("ohlasene", s["zmenene"])),
            context=SimpleNamespace(id="c." + entity_id, user_id=s.get("ucet"), parent_id=None),
            name=s["atributy"].get("friendly_name") or entity_id.split(".")[1].replace("_", " "))

    def __call__(self, entity_id):
        s = self._dom.stavy.get(str(entity_id))
        return s["stav"] if s else "unknown"

    def __getitem__(self, entity_id):
        return self._stav(entity_id)

    def __getattr__(self, meno):
        if meno.startswith("_") or meno in ("unsafe_callable", "alters_data", "jinja_pass_arg"):      # pýta sa Jinja
            raise AttributeError(meno)
        return self._stav(f"{self._domena}.{meno}") if self._domena else Stavy(self._dom, meno)

    def __iter__(self):
        return iter([self._stav(e) for e in sorted(self._dom.stavy) if self._domena in (None, e.split(".")[0])])


def _funkcie(dom) -> dict:
    """Funkcie Home Assistanta. Väčšina funguje aj ako filter a test."""
    def oblast(x):
        if x in dom.oblasti:
            return x
        return (dom.stavy.get(x) or {}).get("oblast") or next((i for i, n in dom.oblasti.items() if n == x), None)

    def poschodie(x):
        return next((i for i, (n, o) in dom.poschodia.items() if x in (i, n) or oblast(x) in o and x), None)

    def stav_je(e, chcem):
        return dom.states(e) in (chcem if isinstance(chcem, (list, tuple)) else [chcem]) and e in dom.stavy

    def atribut(e, meno):
        return (dom.stavy.get(e) or {"atributy": {}})["atributy"].get(meno)

    def datum(x, default=CHYBA):
        try:
            x = x if isinstance(x, datetime) else (
                datetime.fromtimestamp(x, timezone.utc) if isinstance(x, (int, float)) else datetime.fromisoformat(x))
            return x if x.tzinfo else x.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            if default is CHYBA:
                raise
            return default

    def z_textu(text, tvar, default=CHYBA):
        try:
            return datetime.strptime(text, tvar)
        except (TypeError, ValueError):
            if default is CHYBA:
                raise
            return default

    def sekundy(x, default=CHYBA):
        x = datum(x, None if default is not CHYBA else CHYBA)
        return default if x is None else x.timestamp()

    def dnes_o(cas="00:00"):
        return datetime.combine(dom.teraz.date(), time.fromisoformat(str(cas)), dom.teraz.tzinfo)

    def rozbal(*x):
        von = []
        for e in x:
            if isinstance(e, (list, tuple)):
                von += rozbal(*e)
            else:
                e = getattr(e, "entity_id", e)
                clenovia = atribut(e, "entity_id")
                von += rozbal(*clenovia) if clenovia else [s for s in [dom.states[e]] if s]
        return von

    return {
        "is_state": stav_je, "state_attr": atribut, "is_state_attr": lambda e, m, h: atribut(e, m) == h,
        "has_value": lambda e: dom.states(e) not in ("unknown", "unavailable"), "expand": rozbal,
        "now": lambda: dom.teraz, "utcnow": lambda: dom.teraz.astimezone(timezone.utc), "today_at": dnes_o,
        "timedelta": timedelta, "as_datetime": datum, "as_timestamp": sekundy, "as_local": lambda x: x,
        "as_timedelta": lambda x: timedelta(seconds=float(x)),
        "strptime": z_textu,
        "timestamp_custom": lambda t, f="%Y-%m-%d %H:%M:%S", local=True, default=None: datetime.fromtimestamp(
            t, dom.teraz.tzinfo).strftime(f),
        "floors": lambda: list(dom.poschodia), "floor_id": poschodie,
        "floor_name": lambda x: dom.poschodia[poschodie(x)][0] if poschodie(x) else None,
        "floor_areas": lambda x: list(dom.poschodia[poschodie(x)][1]) if poschodie(x) else [],
        "areas": lambda: list(dom.oblasti), "area_id": oblast, "area_name": lambda x: dom.oblasti.get(oblast(x)),
        "area_entities": lambda x: [e for e, s in dom.stavy.items() if s.get("oblast") and s["oblast"] == oblast(x)],
        "device_id": lambda e: (dom.stavy.get(e) or {}).get("zariadenie"),
        "device_attr": lambda e, co: {"name": (dom.stavy.get(e) or {}).get("zariadenie")}[co],     # názov prístroja je tu jeho id
        "device_entities": lambda z: [e for e, s in dom.stavy.items() if z and s.get("zariadenie") == z],
        "is_hidden_entity": lambda e: bool((dom.stavy.get(e) or {}).get("skryte")),
        "float": _cislo(float), "int": _cislo(int), "bool": _bool, "iif": lambda x, ano=True, nie=False, nic=CHYBA: (
            ano if x else nie), "is_number": lambda x: _cislo(float)(x, None) is not None,
        "slugify": slugify, "set": set, "zip": zip, "min": min, "max": max,
        "regex_match": lambda x, v, ignorecase=False: bool(re.match(v, str(x), re.I if ignorecase else 0)),
        "regex_search": lambda x, v, ignorecase=False: bool(re.search(v, str(x), re.I if ignorecase else 0)),
        "regex_replace": lambda x, v="", nove="", ignorecase=False: re.sub(v, nove, str(x), flags=re.I if ignorecase else 0),
        "regex_findall": lambda x, v="", ignorecase=False: re.findall(v, str(x), re.I if ignorecase else 0),
        "bitwise_and": lambda a, b: a & b, "bitwise_or": lambda a, b: a | b, "from_json": json.loads,
        "to_json": lambda x, **k: json.dumps(x, ensure_ascii=False),
        "contains": lambda x, y: y in x, "match": lambda x, v: bool(re.match(v, str(x))),
        "search": lambda x, v: bool(re.search(v, str(x))),
    }


# Tieto mená majú v Jinje vlastný filter, ktorý nemá funkcia Home Assistanta prekryť.
VLASTNE = {"min", "max", "float", "int"}


class Prostredie(ImmutableSandboxedEnvironment):
    def is_safe_attribute(self, obj, attr, value):
        return isinstance(obj, (SimpleNamespace, Stavy)) and not attr.startswith("_") or super().is_safe_attribute(obj, attr, value)


def prostredie(dom) -> jinja2.Environment:
    env = Prostredie(undefined=Nezname, extensions=["jinja2.ext.do", "jinja2.ext.loopcontrols"],
                     loader=jinja2.DictLoader({km.MAKRA_SUBOR: dom.makra}))
    f = _funkcie(dom)
    env.globals.update(f, states=dom.states, pi=math.pi)
    env.filters.update({k: v for k, v in f.items() if k not in ("min", "max")}, states=dom.states, round=_round)
    env.tests.update({k: v for k, v in f.items() if k not in VLASTNE})
    return env


# --- dej ---------------------------------------------------------------------------------------

class Zastav(Exception):
    def __init__(self, odpoved=None):
        self.odpoved = odpoved


class NesplnenaPodmienka(Exception):
    """Podmienka medzi krokmi ukončí len blok, v ktorom je, a pokračuje sa za ním. Celý skript ukončí až stop."""


class ChybaSluzby(Exception):
    """Zariadenie alebo služba zlyhala (HomeAssistantError)."""


class ChybaSkriptu(ChybaSluzby):
    """Skript sa ňou skončí aj s continue_on_error: zlá šablóna, chýbajúca služba, nečakaná chyba vnútri integrácie."""


class Trva(float):
    """Vráti ju služba, ktorá pracuje toľko sekúnd. Skript na ňu čaká, svet okolo ide ďalej."""


def sekundy(x) -> float:
    if isinstance(x, dict):
        return timedelta(**{k: float(v) for k, v in x.items()}).total_seconds()
    if isinstance(x, str) and ":" in x:
        h, m, s = ([*x.split(":"), "0"])[:3]
        return int(h) * 3600 + int(m) * 60 + float(s)
    return float(x)


class Dom:
    """Domácnosť s nasadenými modulmi a s virtuálnym časom.

    sluzby: vlastné správanie služieb, {"tts.speak": lambda dom, entita, data: ...}; ChybaSluzby je porucha, Trva(3) čakanie.
    Svetlo, vypínač a pomocníci menia stav samy, okrem entít v množine pokazene. Povely zo spadne skončia nečakanou chybou.
    odpovede: čo vráti služba pre jednu entitu, {"calendar.get_events": lambda dom, entita, data: {"events": []}}. Služba bez
    entity vráti rovno svoju odpoveď.
    ucet: číslo účtu človeka, ktorý poslal povel (context.user_id). Bez neho je to hlasová jednotka.
    """
    spadne = frozenset()                                    # dvojice (služba, entita alebo None), pozri kazdy_povel
    ucet = None

    def __init__(self, profil=None, stavy=None, teraz=TERAZ, *, moduly=(), oblasti=None, poschodia=None, sluzby=None,
                 hlas=HLAS):
        self.profil = profil or vzor()
        self.teraz = self.zaciatok = teraz
        self.oblasti = oblasti or {m.oblast_ha: m.nazov for m in self.profil.miestnosti}
        self.poschodia = poschodia or {}
        self.sluzby, self.pokazene, self.volania, self.chyby = dict(sluzby or {}), set(), [], []
        self.odpovede: dict = {}
        self.poslane = []                                   # každý povel zo skriptov, aj ten, na ktorý odpovedá test
        self.stavy: dict = {}
        self._behy, self._planovane, self._sablony, self._drzi = [], [], {}, {}
        self.makra = km.vypln_text(km.MAKRA_SUBOR, km.hodnoty(self.profil, nacitane()["hlas"], tuple(moduly), hlas), km.MAKRA)
        self.states = Stavy(self)
        self.env = prostredie(self)
        self.baliky = [vypln(self.profil, m, tuple(moduly), hlas)[0] for m in moduly]
        self.skripty = {k: v for b in self.baliky for k, v in b.get("script", {}).items()}
        self.zamery = {k: v for b in self.baliky for k, v in b.get("intent_script", {}).items()}
        self.automatizacie = [a for b in self.baliky for a in b.get("automation", [])]
        self._pomocnici(moduly)
        for e, s in (stavy or {}).items():
            self.stavy[e] = self._stav(s)
        self._sleduj()

    def _stav(self, s) -> dict:
        s = {"stav": s} if isinstance(s, str) else s
        return {"atributy": {}, "zmenene": self.teraz - timedelta(hours=5), **s}

    def _pomocnici(self, moduly) -> None:
        """Pomocníci začínajú s predvolenou hodnotou z modul.json."""
        predvolene = {e: h for m in moduly for e, h in nacitane()[m].nastavenia}
        for b in self.baliky:
            for domena in km.PREDVOLBY:
                for meno, popis in b.get(domena, {}).items():
                    e = f"{domena}.{meno}"
                    h = predvolene.get(e)
                    prva = {"input_boolean": "off", "input_select": (popis.get("options") or [""])[0]}.get(domena, "unknown")
                    self.stavy[e] = self._stav(prva if h is None else {True: "on", False: "off"}[h] if isinstance(h, bool) else str(h))
            for skript in b.get("script", {}):
                self.stavy[f"script.{skript}"] = self._stav("off")

    # --- šablóny
    def sablona(self, x, premenne):
        """Vyhodnotí text so šablónou aj zoznam a slovník, v ktorých sú."""
        if isinstance(x, dict):
            return {k: self.sablona(v, premenne) for k, v in x.items()}
        if isinstance(x, list):
            return [self.sablona(v, premenne) for v in x]
        if not isinstance(x, str) or "{" not in x:
            return x
        if x not in self._sablony:
            self._sablony[x] = self.env.from_string(x)
        return hodnota(self._sablony[x].render(**premenne))

    def premenne(self, bloky, premenne) -> dict:
        premenne = dict(premenne)
        for k, v in (bloky or {}).items():
            premenne[k] = self.sablona(v, premenne)
        return premenne

    def plati(self, podmienka, premenne) -> bool:
        if isinstance(podmienka, list):
            return all(self.plati(p, premenne) for p in podmienka)
        if isinstance(podmienka, str):
            return _bool(self.sablona(podmienka, premenne), False)
        druh = podmienka["condition"]
        if druh in ("and", "or", "not"):
            z = [self.plati(p, premenne) for p in podmienka["conditions"]]
            return {"and": all(z), "or": any(z), "not": not any(z)}[druh]
        if druh == "state":
            stavy = podmienka["state"] if isinstance(podmienka["state"], list) else [podmienka["state"]]
            entity = podmienka["entity_id"] if isinstance(podmienka["entity_id"], list) else [podmienka["entity_id"]]
            return all(self.states(e) in stavy and self._drzane(e) >= sekundy(podmienka.get("for", 0)) for e in entity)
        if druh == "numeric_state":
            x = _cislo(float)(self.states(podmienka["entity_id"]), None)
            return x is not None and podmienka.get("above", -math.inf) < x < podmienka.get("below", math.inf)
        if druh == "trigger":
            return premenne["trigger"].id in (podmienka["id"] if isinstance(podmienka["id"], list) else [podmienka["id"]])
        if druh == "template":
            return _bool(self.sablona(podmienka["value_template"], premenne), False)
        raise AssertionError(f"podmienku {druh} pomocník nepozná")

    def _drzane(self, entita) -> float:
        return (self.teraz - self.stavy[entita]["zmenene"]).total_seconds() if entita in self.stavy else 0

    # --- zmeny a čas
    def zmen(self, entita, stav, **atributy):
        """Zmena stavu; spustí automatizácie a dobehne všetko, čo na nič nečaká."""
        self._zmen(entita, stav, atributy)
        self._bez()

    def _zmen(self, entita, stav, atributy=None):
        stary = self.stavy.get(entita)
        nove = {**(stary or {"zmenene": self.teraz}), "stav": str(stav), "atributy": {**(stary or {}).get("atributy", {}), **(atributy or {})}}
        if not stary or stary["stav"] != str(stav):
            nove["zmenene"] = self.teraz
        self.stavy[entita] = nove
        if stary and stary["stav"] != str(stav):
            zo, na = stary["stav"], str(stav)
            self._pamate(lambda t: t["trigger"] == "state" and t["entity_id"] == entita and t.get("from", zo) == zo
                         and t.get("to", na) == na, SimpleNamespace(id="0", platform="state", entity_id=entita,
                         from_state=SimpleNamespace(state=zo), to_state=self.states[entita]))
            for a in self.automatizacie:
                for t in a["triggers"]:
                    self._stav_spustac(a, t, entita, stary["stav"], str(stav))
            udalost = SimpleNamespace(event_type="state_changed", data={
                "entity_id": entita, "old_state": SimpleNamespace(state=zo), "new_state": self.states[entita]})
            self._udalost_spustaca("event", lambda t: t["event_type"] == "state_changed", {"event": udalost})

    def _stav_spustac(self, a, t, entita, zo, na):
        if t["trigger"] != "state" or entita not in (t["entity_id"] if isinstance(t["entity_id"], list) else [t["entity_id"]]):
            return
        def sedi(pole, x):
            return pole not in t or x in (t[pole] if isinstance(t[pole], list) else [t[pole]])
        self._drzi.pop((id(t), entita), None)
        if sedi("to", na) and sedi("from", zo):
            polia = {"entity_id": entita, "from_state": SimpleNamespace(state=zo), "to_state": self.states[entita]}
            if "for" in t:
                self._drzi[id(t), entita] = (self.teraz + timedelta(seconds=sekundy(t["for"])), a, t, polia)
            else:
                self._spust_automatizaciu(a, t, polia)

    def naplanuj(self, za, co) -> None:
        """Zavolá funkciu o toľko sekúnd, napríklad koniec hlásenia na satelite."""
        self._planovane.append((self.teraz + timedelta(seconds=za), co))

    def cakaj(self, s=0) -> None:
        """Posunie čas; po minútach, polohe udalostí a čakaní skriptov."""
        koniec = self.teraz + timedelta(seconds=s)
        self._bez()
        while self.teraz < koniec:
            minuta = self.teraz.replace(second=0, microsecond=0) + timedelta(minutes=1)
            na_cas = [x for x in self._na_cas() if x[0] > self.teraz]
            casy = [koniec, minuta, *(k for k, _ in self._planovane), *(b["do"] for b in self._behy if b["do"]),
                    *(d[0] for d in self._drzi.values()), *(k for k, _, _ in na_cas)]
            self.teraz = max(self.teraz, min(casy))
            for _, a, t in [x for x in na_cas if x[0] <= self.teraz]:
                self._spust_automatizaciu(a, t, {})
            for p in [p for p in self._planovane if p[0] <= self.teraz]:
                self._planovane.remove(p)
                p[1]()
            for kluc in [k for k, d in self._drzi.items() if d[0] <= self.teraz]:
                _, a, t, polia = self._drzi.pop(kluc)
                self._spust_automatizaciu(a, t, polia)
            if self.teraz == minuta:
                self._casove()
            self._bez()

    def _na_cas(self):
        """Spúšťač time, ktorému čas určuje snímač. Čas, ktorý už prešiel, ho nespustí, tak ako v Home Assistante."""
        for a in self.automatizacie:
            for t in a["triggers"]:
                if t["trigger"] == "time" and str(t["at"]).startswith("sensor."):
                    with contextlib.suppress(ValueError):
                        yield datetime.fromisoformat(self.states(t["at"])), a, t

    def start(self) -> None:
        """Home Assistant práve naštartoval."""
        self._udalost_spustaca("homeassistant", lambda t: t["event"] == "start")
        self._bez()

    def _casove(self) -> None:
        def cas(t):
            at = str(t["at"])
            at = self.states(at) if "." in at else at
            return at[:5] == self.teraz.strftime("%H:%M")

        def vzor_casu(t):
            minuty, hodiny = str(t.get("minutes", "*" if "hours" not in t else "0")), str(t.get("hours", "*"))
            return all(x == "*" or (h % int(x[1:]) == 0 if x[0] == "/" else h == int(x))
                       for x, h in ((minuty, self.teraz.minute), (hodiny, self.teraz.hour)))
        self._udalost_spustaca("time", cas)
        self._udalost_spustaca("time_pattern", vzor_casu)

    def _udalost_spustaca(self, druh, sedi, polia=None) -> None:
        for a in self.automatizacie:
            for t in a["triggers"]:
                if t["trigger"] == druh and sedi(t):
                    self._spust_automatizaciu(a, t, polia or {})

    def _sleduj(self) -> bool:
        """Šablónové spúšťače: hrana z nie na áno. Vráti, či sa niečo spustilo."""
        spustene = False
        for a in self.automatizacie:
            for t in a["triggers"]:
                if t["trigger"] != "template":
                    continue
                teraz, kluc = _bool(self.sablona(t["value_template"], {}), False), ("s", id(t))
                predtym = self._sablony.get(kluc)
                self._sablony[kluc] = teraz
                if not teraz:
                    self._drzi.pop(kluc, None)
                elif predtym is False:
                    spustene = True
                    if "for" in t:
                        self._drzi[kluc] = (self.teraz + timedelta(seconds=sekundy(t["for"])), a, t, {})
                    else:
                        self._spust_automatizaciu(a, t, {})
        return spustene

    def _spust_automatizaciu(self, a, t, polia) -> None:
        this = SimpleNamespace(state="on", attributes={"last_triggered": a.get("_naposledy")}, entity_id="automation." + a["id"])
        trigger = SimpleNamespace(id=t.get("id", "0"), platform=t["trigger"], **polia)
        premenne = self.premenne(a.get("variables"), {"trigger": trigger, "this": this})
        if a.get("mode", "single") == "single" and any(b["meno"] == a["id"] for b in self._behy):
            return
        if self.plati(a.get("conditions", []), premenne):
            a["_naposledy"] = self.teraz
            self._pridaj(a["id"], a["actions"], premenne, a.get("mode", "single"), a.get("max", 10))

    # --- skripty: každý beh je generátor, ktorý vracia (podmienka, najneskôr)
    def _pridaj(self, meno, kroky, premenne, rezim="single", strop=10) -> dict:
        beh = {"meno": meno, "do": None, "treba": None, "odpoved": None, "hotovy": False}
        if self.ucet:                                       # v bloku variables skriptu context ešte nie je
            premenne = {"context": SimpleNamespace(user_id=self.ucet), **premenne}
        if rezim == "restart":
            self._ukonci(meno)
        predosle = [b for b in self._behy if b["meno"] == meno]
        if rezim in ("parallel", "queued") and len(predosle) >= strop:
            return {**beh, "hotovy": True}                  # nad max sa beh ani nezačne a nikto sa to nedozvie

        def telo():
            if rezim == "queued" and predosle:
                yield (lambda: all(b["hotovy"] for b in predosle)), None
            try:
                yield from self._sekvencia(kroky, premenne)
            except Zastav as z:
                beh["odpoved"] = z.odpoved
            except ChybaSluzby as e:
                self.chyby.append(f"{meno}: {e}")
                beh["chyba"] = e
        beh["gen"] = telo()
        self._behy.append(beh)
        self._zacal(meno)
        self._oznac(meno)
        return beh

    def _zacal(self, meno) -> None:
        """Čas posledného štartu skriptu. Mení sa, aj keď beh ešte len čaká v rade."""
        if f"script.{meno}" in self.stavy:
            self.stavy[f"script.{meno}"]["atributy"] = {"last_triggered": self.teraz}

    def _ukonci(self, meno) -> None:
        """Zruší všetky behy skriptu aj s povelom, na ktorý práve čakajú."""
        for b in [b for b in self._behy if b["meno"] == meno]:
            b["hotovy"] = True
            self._behy.remove(b)
        self._oznac(meno)

    def _oznac(self, skript) -> None:
        if f"script.{skript}" in self.stavy:
            self._zmen(f"script.{skript}", "on" if any(b["meno"] == skript for b in self._behy) else "off")

    def _bez(self) -> None:
        for _ in range(500):
            pohlo = self._sleduj()
            for b in list(self._behy):
                if b["hotovy"] or b["treba"] and not b["treba"]() and not (b["do"] and self.teraz >= b["do"]):
                    continue
                try:
                    b["treba"], b["do"] = next(b["gen"])
                except StopIteration:
                    b["hotovy"] = True
                    self._behy = [x for x in self._behy if x is not b]
                    self._oznac(b["meno"])
                pohlo = True
            if not pohlo:
                return
        raise AssertionError("dej sa zacyklil: " + ", ".join(b["meno"] for b in self._behy))

    def _sekvencia(self, kroky, p):
        """Premenná z vnorenej časti sa von nedostane, ani keď by to novší Home Assistant dovolil."""
        p = dict(p)
        for krok in kroky if isinstance(kroky, list) else [kroky]:
            try:
                yield from self._krok({"condition": "template", "value_template": krok} if isinstance(krok, str) else krok, p)
            except NesplnenaPodmienka:
                return

    def _krok(self, k, p):
        if "action" in k:
            yield from self._povel(k, p)
        elif "variables" in k:
            p.update(self.premenne(k["variables"], p))
        elif "if" in k:
            yield from self._sekvencia(k["then"] if self.plati(k["if"], p) else k.get("else", []), p)
        elif "choose" in k:
            vetva = next((c["sequence"] for c in k["choose"] if self.plati(c["conditions"], p)), k.get("default", []))
            yield from self._sekvencia(vetva, p)
        elif "repeat" in k:
            yield from self._opakuj(k["repeat"], p)
        elif "wait_template" in k:
            hotovo = lambda: _bool(self.sablona(k["wait_template"], p), False)  # noqa: E731
            assert "timeout" in k, "čakanie bez stropu"
            if not hotovo():
                yield hotovo, self.teraz + timedelta(seconds=sekundy(self.sablona(k["timeout"], p)))
            p["wait"] = SimpleNamespace(completed=hotovo())
            if not p["wait"].completed and not k.get("continue_on_timeout", True):
                raise Zastav
        elif "delay" in k:
            yield (lambda: False), self.teraz + timedelta(seconds=sekundy(self.sablona(k["delay"], p)))
        elif "stop" in k:
            raise Zastav(p[k["response_variable"]] if "response_variable" in k else None)
        elif "event" in k:
            self._udalost(k["event"], self.sablona(k.get("event_data", {}), p))
        elif "condition" in k:
            if not self.plati(k, p):
                raise NesplnenaPodmienka
        elif "parallel" in k:
            behy = [self._pridaj("vetva", v.get("sequence", v) if isinstance(v, dict) else v, p, "parallel", math.inf)
                    for v in k["parallel"]]
            yield (lambda: all(b["hotovy"] for b in behy)), None
            chyba = next((b["chyba"] for b in behy if "chyba" in b), None)         # vetvy dobehnú všetky, až potom chyba
            if chyba and (isinstance(chyba, ChybaSkriptu) or not k.get("continue_on_error")):
                raise chyba
        else:
            raise AssertionError(f"krok {sorted(k)} pomocník nepozná")

    def _opakuj(self, r, p):
        if "for_each" in r:
            polozky = self.sablona(r["for_each"], p)
            assert isinstance(polozky, list), f"for_each nie je zoznam: {polozky!r}"
        else:
            polozky = range(int(self.sablona(r["count"], p))) if "count" in r else range(1000)
        for i, polozka in enumerate(polozky, 1):
            q = {**p, "repeat": SimpleNamespace(item=polozka, index=i, first=i == 1, last=i == len(polozky))}
            if "while" in r and not self.plati(r["while"], q):
                return
            yield from self._sekvencia(r["sequence"], q)
            if "until" in r and self.plati(r["until"], q):
                return

    def _povel(self, k, p):
        """Povel zo spadne skončí chybou ako v Home Assistante: ostatné zariadenia z toho istého povelu ho ešte vykonajú,
        nedostupné ho nedostane a skript spustený cez script.turn_on skončí sám, volajúci o tom nevie."""
        sluzba, ciel = self.sablona(k["action"], p), self.sablona(k.get("target", {}), p).get("entity_id")
        ciele = ciel if isinstance(ciel, list) else [ciel]
        povely = {e: (e, None) if sluzba == "script.turn_on" else (sluzba, e) for e in ciele if self.states(e) != "unavailable"}
        self.poslane += povely.values()
        zle = [e for e, povel in povely.items() if povel in self.spadne]
        if not zle:
            yield from self._akcia(k, p)
            return
        if len(zle) < len(ciele):
            yield from self._akcia({**k, "target": {"entity_id": [e for e in ciele if e not in zle]}}, p)
        if sluzba != "script.turn_on":
            raise ChybaSkriptu(f"{sluzba} {zle[0] or ''}: nečakaná chyba")
        self.chyby.append(f"{zle[0]}: nečakaná chyba")

    def _akcia(self, k, p):
        sluzba = self.sablona(k["action"], p)
        data, ciel = self.sablona(k.get("data", {}), p), self.sablona(k.get("target", {}), p).get("entity_id")
        entity = ciel if isinstance(ciel, list) else [ciel] if ciel else []
        try:
            if sluzba.startswith("script.") and sluzba != "script.turn_on" and sluzba != "script.turn_off":
                beh = self._skript(sluzba, data)
                if not beh["hotovy"]:
                    yield (lambda: beh["hotovy"]), None
                if "chyba" in beh:                          # script.turn_on nečaká, preto sa ho chyba netýka
                    raise beh["chyba"]
                if "response_variable" in k:
                    p[k["response_variable"]] = beh["odpoved"]
            elif sluzba == "script.turn_on":
                for e in entity:
                    self._skript(e, data.get("variables", {}))
            elif sluzba == "script.turn_off":
                for e in entity:
                    self._ukonci(e.partition(".")[2])
            elif sluzba in self.odpovede:
                f = self.odpovede[sluzba]
                p[k["response_variable"]] = {e: f(self, e, data) for e in entity} if entity else f(self, None, data)
            elif trva := self._sluzba(sluzba, entity, data):
                yield (lambda: False), self.teraz + timedelta(seconds=trva)
        except ChybaSluzby as e:
            if isinstance(e, ChybaSkriptu) or not k.get("continue_on_error"):
                raise
            self.chyby.append(str(e))

    def _skript(self, entita, data) -> dict:
        meno = entita.partition(".")[2]
        assert meno in self.skripty, f"skript {meno} nie je v nasadených moduloch"
        s = self.skripty[meno]
        rezim = s.get("mode", "single")
        if rezim == "single" and any(b["meno"] == meno for b in self._behy):
            return {"hotovy": True, "odpoved": None}
        return self._pridaj(meno, s["sequence"], self.premenne(s.get("variables"), data), rezim, s.get("max", 10))

    def _udalost(self, meno, data) -> None:
        self.volania.append(((self.teraz - self.zaciatok).total_seconds(), "event." + meno, data))
        trigger = SimpleNamespace(event=SimpleNamespace(event_type=meno, data=data), id="0", platform="event")
        self._pamate(lambda t: t["trigger"] == "event" and t["event_type"] == meno, trigger)
        self._udalost_spustaca("event", lambda t: t["event_type"] == meno, {"event": trigger.event})

    def _pamate(self, sedi, trigger) -> None:
        """Šablónové snímače, na ktorých spúšťač táto udalosť alebo zmena stavu sedí."""
        for blok in (t for b in self.baliky for t in b.get("template", [])):
            if any(sedi(t) for t in blok.get("triggers", [])):
                for druh in set(blok) & {"sensor", "binary_sensor"}:
                    for s in blok[druh]:
                        e = f"{druh}.{slugify(s['name'])}"
                        this = SimpleNamespace(state=self.states(e), attributes=self.stavy.get(e, {"atributy": {}})["atributy"])
                        p = {"trigger": trigger, "this": this}
                        self._zmen(e, self.sablona(s["state"], p), self.sablona(s.get("attributes", {}), p))

    def _sluzba(self, sluzba, entity, data) -> float | None:
        """Vráti, koľko služba trvala. Nedostupnú entitu Home Assistant potichu preskočí, preto sa služba ani nezavolá."""
        zive = [e for e in entity if self.states(e) != "unavailable"]
        if entity and not zive:
            return
        self.volania.append(((self.teraz - self.zaciatok).total_seconds(), sluzba, {**data, **({"entity_id": zive} if entity else {})}))
        if sluzba in self.sluzby:
            vysledky = [self.sluzby[sluzba](self, e, data) for e in zive or [None]]
            return max((x for x in vysledky if isinstance(x, Trva)), default=None)
        povel = sluzba.partition(".")[2]
        for e in [e for e in zive if e not in self.pokazene]:
            if povel in ("turn_on", "turn_off"):
                self._zmen(e, povel[5:])
            elif povel == "toggle":
                self._zmen(e, "off" if self.states(e) == "on" else "on")
            elif sluzba == "input_select.select_option":
                self._zmen(e, data["option"])
            elif sluzba in ("input_number.set_value", "input_text.set_value"):
                self._zmen(e, data["value"])
            elif sluzba == "input_datetime.set_datetime":
                self._zmen(e, data.get("time") or data.get("datetime") or data.get("date"))

    # --- čo robí test
    def spusti(self, skript, cas=300, **data):
        """Spustí skript modulu a vráti jeho odpoveď; na dlhší nečaká."""
        beh = self._skript("script." + skript, data)
        self._bez()
        while not beh["hotovy"] and cas > 0:
            self.cakaj(1)
            cas -= 1
        assert beh["hotovy"], f"skript {skript} neskončil"
        return beh["odpoved"]

    def povedz(self, zamer, **sloty) -> str:
        """Odpoveď na vetu: vykoná akciu zámeru a vráti, čo sa povie."""
        z = self.zamery[zamer]
        beh = self._pridaj("zamer", z.get("action", []), dict(sloty))
        self._bez()
        for _ in range(60):
            if beh["hotovy"]:
                break
            self.cakaj(1)
        assert beh["hotovy"], f"zámer {zamer} neodpovedal do minúty"
        return str(self.sablona(z["speech"]["text"], {**sloty, "action_response": beh["odpoved"]}))

    def sluzby_volane(self, *mena) -> list:
        """Len vybrané služby v poradí: [(služba, údaje)]."""
        return [(s, d) for _, s, d in self.volania if s in mena]


class Reci:
    """Jednotky a reproduktory izieb hovoria tak dlho, ako trvá text, desať znakov za sekundu. Povedané je vo vety.

    Jednotka, ktorá práve hlási, iné hlásenie odmietne a preruší ju len tón na jej prehrávači. Izba v nevie má jednotku bez
    prehrávača, tú neprerušia nijako. Bez jednotiek hovoria reproduktory, ktoré zastaví povel stop."""

    def __init__(self, jednotky=True, nevie=""):
        izby = {m.id: m for m in vzor().miestnosti if m.satelit}
        self.nevie, self.vety, self.teraz = nevie, [], {}
        self.stavy = {m.satelit: {"stav": "idle" if jednotky else "unavailable", "zariadenie": "z_" + i} for i, m in izby.items()}
        self.stavy |= {m.reproduktor: "unavailable" if jednotky else "idle" for m in izby.values()}
        self.stavy |= {f"media_player.vzor_j_{i}": {"stav": "idle", "zariadenie": "z_" + i,
                                                    "atributy": {"supported_features": 1048576}} for i in izby if i != nevie}

    def sluzby(self) -> dict:
        return {"assist_satellite.announce": self._jednotka, "media_player.play_media": self._ton,
                "tts.speak": lambda dom, e, u: self._hovor(dom, u["media_player_entity_id"], "playing", u["message"]),
                "media_player.media_stop": lambda dom, e, u: self._ticho(dom, e)}

    def _hovor(self, dom, kde, stav, text, trva=None):
        self.teraz[kde] = veta = {"izba": kde.rsplit("_", 1)[1], "text": text, "cela": False,
                                  "od": (dom.teraz - dom.zaciatok).total_seconds()}
        self.vety.append(veta)
        dom._zmen(kde, stav)
        dom.stavy[kde]["ohlasene"] = dom.teraz

        def koniec():
            if self.teraz.get(kde) is veta:
                veta["cela"] = True
                self._ticho(dom, kde)
        dom.naplanuj(trva or len(text) / 10, koniec)

    def _ticho(self, dom, kde):
        self.teraz.pop(kde, None)
        dom._zmen(kde, "idle")

    def _jednotka(self, dom, e, data):
        if e in self.teraz:
            raise ChybaSluzby("jednotka ešte hovorí")
        text = data.get("message") or re.search("message=([^&]*)", data["media_id"])[1]
        self._hovor(dom, e, "responding", unquote(text))

    def _ton(self, dom, e, data):
        self._hovor(dom, "assist_satellite.vzor_" + e.rsplit("_", 1)[1], "responding", "tón", 2)


# Vlastní pomocníci a skripty modulu sami od seba nezlyhajú, hlásenie áno: chyba v ňom už raz zastavila zatváranie vody.
CUDZI_POVEL = re.compile(r"(?!(?:input_\w+|timer|counter)\.|script\.redimo_domov_(?!(?:povedz|napis)$))")


def kazdy_povel(dej, slub, okrem=()):
    """Overí sľub, aj keď jeden z povelov skončí chybou, ktorú continue_on_error nezachytí. Skúsi po jednom každý, čo dej poslal.

    dej() postaví dom, prežije ho a vráti. slub(dom, povel) overí, čo musí platiť; povel je (služba, entita), bez chyby None.
    """
    dom = dej()
    slub(dom, None)
    povely = [q for q in dict.fromkeys(dom.poslane) if CUDZI_POVEL.match(q[0]) and q not in okrem]
    assert povely, "dej neposlal žiadny povel"
    zle = []
    for povel in povely:
        with mock.patch.object(Dom, "spadne", frozenset({povel})):
            dom = dej()
            try:
                slub(dom, povel)
            except AssertionError as e:
                zle.append(f"{povel[0]} {povel[1] or ''}: {str(e).splitlines()[0]}")
    assert not zle, "sľub neplatí, keď skončí chybou:\n" + "\n".join(zle)


def vyhodnot(text, stavy=None, teraz=TERAZ, *, profil=None, oblasti=None, poschodia=None, **premenne):
    """Výsledok šablóny Home Assistanta nad danými stavmi. Makrá redimo_domov.jinja má k dispozícii."""
    if isinstance(teraz, (date, datetime)) and getattr(teraz, "tzinfo", 1) is None:
        teraz = teraz.replace(tzinfo=timezone.utc)
    return Dom(profil, stavy, teraz, oblasti=oblasti, poschodia=poschodia).sablona(text, premenne)
