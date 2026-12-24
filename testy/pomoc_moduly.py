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


def vypln(profil, id_, nasadene=None, hlas=HLAS):
    """Balík a vety modulu tak, ako prídu do Home Assistanta."""
    moduly = nacitane()
    subory, _ = km.vypln_modul(moduly[id_], profil, tuple(moduly) if nasadene is None else nasadene, hlas)
    balik, vety = (subory[km.cesty(id_)[k]] for k in ("balik", "vety"))
    return tuple(copy.deepcopy(_yaml(text, id_)) if text else None for text in (balik, vety))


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
        "strptime": lambda t, f, default=CHYBA: datetime.strptime(t, f),
        "timestamp_custom": lambda t, f="%Y-%m-%d %H:%M:%S", local=True, default=None: datetime.fromtimestamp(
            t, dom.teraz.tzinfo).strftime(f),
        "floors": lambda: list(dom.poschodia), "floor_id": poschodie,
        "floor_name": lambda x: dom.poschodia[poschodie(x)][0] if poschodie(x) else None,
        "floor_areas": lambda x: list(dom.poschodia[poschodie(x)][1]) if poschodie(x) else [],
        "areas": lambda: list(dom.oblasti), "area_id": oblast, "area_name": lambda x: dom.oblasti.get(oblast(x)),
        "area_entities": lambda x: [e for e, s in dom.stavy.items() if s.get("oblast") and s["oblast"] == oblast(x)],
        "device_id": lambda e: (dom.stavy.get(e) or {}).get("zariadenie"),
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


class ChybaSluzby(Exception):
    """Zariadenie alebo služba zlyhala (HomeAssistantError)."""


def sekundy(x) -> float:
    if isinstance(x, dict):
        return timedelta(**{k: float(v) for k, v in x.items()}).total_seconds()
    if isinstance(x, str) and ":" in x:
        h, m, s = ([*x.split(":"), "0"])[:3]
        return int(h) * 3600 + int(m) * 60 + float(s)
    return float(x)


class Dom:
    """Domácnosť s nasadenými modulmi a s virtuálnym časom.

    sluzby: vlastné správanie služieb, {"tts.speak": lambda dom, entita, data: ...}; výnimka ChybaSluzby je porucha.
    Svetlo, vypínač a pomocníci menia stav samy, okrem entít v množine pokazene.
    """

    def __init__(self, profil=None, stavy=None, teraz=TERAZ, *, moduly=(), oblasti=None, poschodia=None, sluzby=None,
                 hlas=HLAS):
        self.profil = profil or vzor()
        self.teraz = self.zaciatok = teraz
        self.oblasti = oblasti or {m.oblast_ha: m.nazov for m in self.profil.miestnosti}
        self.poschodia = poschodia or {}
        self.sluzby, self.pokazene, self.volania, self.chyby = dict(sluzby or {}), set(), [], []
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
            for a in self.automatizacie:
                for t in a["triggers"]:
                    self._stav_spustac(a, t, entita, stary["stav"], str(stav))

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
            casy = [koniec, minuta, *(k for k, _ in self._planovane), *(b["do"] for b in self._behy if b["do"]),
                    *(d[0] for d in self._drzi.values())]
            self.teraz = max(self.teraz, min(casy))
            for p in [p for p in self._planovane if p[0] <= self.teraz]:
                self._planovane.remove(p)
                p[1]()
            for kluc in [k for k, d in self._drzi.items() if d[0] <= self.teraz]:
                _, a, t, polia = self._drzi.pop(kluc)
                self._spust_automatizaciu(a, t, polia)
            if self.teraz == minuta:
                self._casove()
            self._bez()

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
            self._pridaj(a["id"], a["actions"], premenne, a.get("mode", "single"))

    # --- skripty: každý beh je generátor, ktorý vracia (podmienka, najneskôr)
    def _pridaj(self, meno, kroky, premenne, rezim="single") -> dict:
        beh = {"meno": meno, "do": None, "treba": None, "odpoved": None, "hotovy": False}
        if rezim == "restart":
            self._behy = [b for b in self._behy if b["meno"] != meno]
        predosle = [b for b in self._behy if b["meno"] == meno]

        def telo():
            if rezim == "queued" and predosle:
                yield (lambda: all(b["hotovy"] for b in predosle)), None
            try:
                yield from self._sekvencia(kroky, premenne)
            except Zastav as z:
                beh["odpoved"] = z.odpoved
            except ChybaSluzby as e:
                self.chyby.append(f"{meno}: {e}")
        beh["gen"] = telo()
        self._behy.append(beh)
        self._oznac(meno)
        return beh

    def _oznac(self, skript) -> None:
        if f"script.{skript}" in self.stavy:
            self._zmen(f"script.{skript}", "on" if any(b["meno"] == skript for b in self._behy) else "off")

    def _bez(self) -> None:
        for _ in range(500):
            pohlo = self._sleduj()
            for b in list(self._behy):
                if b["treba"] and not b["treba"]() and not (b["do"] and self.teraz >= b["do"]):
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
            yield from self._krok({"condition": "template", "value_template": krok} if isinstance(krok, str) else krok, p)

    def _krok(self, k, p):
        if "action" in k:
            yield from self._akcia(k, p)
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
                raise Zastav
        elif "parallel" in k:
            behy = [self._pridaj("vetva", v.get("sequence", v) if isinstance(v, dict) else v, p, "parallel") for v in k["parallel"]]
            yield (lambda: all(b["hotovy"] for b in behy)), None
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

    def _akcia(self, k, p):
        sluzba = self.sablona(k["action"], p)
        data, ciel = self.sablona(k.get("data", {}), p), self.sablona(k.get("target", {}), p).get("entity_id")
        entity = ciel if isinstance(ciel, list) else [ciel] if ciel else []
        try:
            if sluzba.startswith("script.") and sluzba != "script.turn_on" and sluzba != "script.turn_off":
                beh = self._skript(sluzba, data)
                if not beh["hotovy"]:
                    yield (lambda: beh["hotovy"]), None
                if "response_variable" in k:
                    p[k["response_variable"]] = beh["odpoved"]
            elif sluzba == "script.turn_on":
                for e in entity:
                    self._skript(e, data.get("variables", {}))
            else:
                self._sluzba(sluzba, entity, data)
        except ChybaSluzby as e:
            if not k.get("continue_on_error"):
                raise
            self.chyby.append(str(e))

    def _skript(self, entita, data) -> dict:
        meno = entita.partition(".")[2]
        assert meno in self.skripty, f"skript {meno} nie je v nasadených moduloch"
        s = self.skripty[meno]
        rezim = s.get("mode", "single")
        if rezim == "single" and any(b["meno"] == meno for b in self._behy):
            return {"hotovy": True, "odpoved": None}
        return self._pridaj(meno, s["sequence"], self.premenne(s.get("variables"), data), rezim)

    def _udalost(self, meno, data) -> None:
        self.volania.append(((self.teraz - self.zaciatok).total_seconds(), "event." + meno, data))
        trigger = SimpleNamespace(event=SimpleNamespace(event_type=meno, data=data), id="0", platform="event")
        for blok in (t for b in self.baliky for t in b.get("template", [])):
            if any(t["trigger"] == "event" and t["event_type"] == meno for t in blok.get("triggers", [])):
                for druh in set(blok) & {"sensor", "binary_sensor"}:
                    for s in blok[druh]:
                        e = f"{druh}.{slugify(s['name'])}"
                        this = SimpleNamespace(state=self.states(e), attributes=self.stavy.get(e, {"atributy": {}})["atributy"])
                        p = {"trigger": trigger, "this": this}
                        self._zmen(e, self.sablona(s["state"], p), self.sablona(s.get("attributes", {}), p))
        self._udalost_spustaca("event", lambda t: t["event_type"] == meno, {"event": trigger.event})

    def _sluzba(self, sluzba, entity, data) -> None:
        """Nedostupnú entitu Home Assistant potichu preskočí, preto sa služba ani nezavolá."""
        zive = [e for e in entity if self.states(e) != "unavailable"]
        if entity and not zive:
            return
        self.volania.append(((self.teraz - self.zaciatok).total_seconds(), sluzba, {**data, **({"entity_id": zive} if entity else {})}))
        if sluzba in self.sluzby:
            for e in zive or [None]:
                self.sluzby[sluzba](self, e, data)
            return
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


def vyhodnot(text, stavy=None, teraz=TERAZ, *, profil=None, oblasti=None, poschodia=None, **premenne):
    """Výsledok šablóny Home Assistanta nad danými stavmi. Makrá redimo_domov.jinja má k dispozícii."""
    if isinstance(teraz, (date, datetime)) and getattr(teraz, "tzinfo", 1) is None:
        teraz = teraz.replace(tzinfo=timezone.utc)
    return Dom(profil, stavy, teraz, oblasti=oblasti, poschodia=poschodia).sablona(text, premenne)
