"""Falošný Home Assistant pre integráciu redimo_domov: len to, čo z neho naozaj používa, v tvaroch podľa zdroja 2026.12.

  ha = Hass(); domov = asyncio.run(...)      pozri test_ha_straz.py

Čas je virtuálny: hass.cas sa posúva cez `await hass.posun(sekundy)`, nič sa nečaká.
"""
from __future__ import annotations

import asyncio
import colorsys
import importlib.util
import itertools
import sys
import types
from pathlib import Path
from types import SimpleNamespace

KOREN = Path(__file__).resolve().parents[1]
ZDROJ = KOREN / "jadro" / "homeassistant" / "custom_components" / "redimo_domov"
ASISTENTI = ("conversation", "cloud.alexa", "cloud.google_assistant")


class HomeAssistantError(Exception):
    pass


class Kontext:
    def __init__(self, user_id=None, parent_id=None):
        self.user_id, self.parent_id = user_id, parent_id


class Stav:
    def __init__(self, entity_id, state, attributes, context=None):
        self.entity_id, self.state, self.attributes, self.context = entity_id, state, attributes, context or Kontext()
        self.name = attributes.get("friendly_name") or entity_id

    @property
    def domain(self):
        return self.entity_id.partition(".")[0]


class Entita:
    """Záznam v registri; extended_dict je to isté, čo posiela WebSocket get_entries."""

    def __init__(self, entity_id, **polia):
        self.polia = {"entity_id": entity_id, "id": "cislo-" + entity_id.replace(".", "-"), "name": None, "original_name": None,
                      "aliases": [None], "device_class": None, "original_device_class": None, "device_id": None, "area_id": None,
                      "labels": [], "hidden_by": None, "disabled_by": None, "entity_category": None,
                      "platform": entity_id.partition(".")[0], "unique_id": entity_id.partition(".")[2], **polia}

    platform = property(lambda self: self.polia["platform"])
    device_id = property(lambda self: self.polia["device_id"])
    entity_category = property(lambda self: self.polia["entity_category"])
    entity_id = property(lambda self: self.polia["entity_id"])
    id = property(lambda self: self.polia["id"])

    @property
    def extended_dict(self):
        return dict(self.polia)


class Zariadenie(SimpleNamespace):
    @property
    def dict_repr(self):
        return {"id": self.id, "name": self.name, "name_by_user": self.name_by_user, "area_id": self.area_id,
                "parent_device_id": None, "labels": []}


class Ponuka:
    """ExposedEntities: rozhoduje uložená voľba. Na neznámu entitu si uloží predvolenú."""

    def __init__(self):
        self.ulozene, self.nove, self.otazky = {}, dict.fromkeys(ASISTENTI, True), 0

    def async_should_expose(self, assistant, entity_id):
        self.otazky += 1
        return self.ulozene.setdefault((assistant, entity_id), False)

    def async_get_should_expose(self, assistant, entity_id):
        return self.async_should_expose(assistant, entity_id)

    def async_set_expose_new_entities(self, assistant, expose_new):
        self.nove[assistant] = expose_new


class Hass:
    def __init__(self):
        self.cas, self.casovace, self.ulohy, self.pocuvaju = 1000.0, [], [], {}
        self.loop = SimpleNamespace(time=lambda: self.cas)
        self.ponuka = Ponuka()
        self.data = {"exposed_entities": self.ponuka, "script": SimpleNamespace(entities=[]),
                     "automation": SimpleNamespace(entities=[])}
        self.bus = SimpleNamespace(async_listen=lambda typ, f: self.pocuvaju.setdefault(typ, []).append(f))
        self.stavy, self.register, self.zariadenia, self.oblasti = {}, {}, {}, {}
        self.states = SimpleNamespace(get=self.stavy.get, async_all=self._vsetky)
        self.volania, self.povedane, self.oznamy, self.dennik, self.opravy, self.sklad = [], [], [], [], {}, {}
        self.nahlas, self.pokazene, self.push_caka = True, set(), None          # push_caka: Event, na ktorý čaká odoslanie
        self.services = SimpleNamespace(async_call=self._sluzba, has_service=lambda d, s: (d, s) not in self.pokazene)
        self.pouzivatelia = {}
        self.auth = SimpleNamespace(async_get_user=self._pouzivatel)
        self.yaml, self.zamery, self.po_starte, self.prikazy = {}, {}, [], []

    # --- domácnosť ---

    def _vsetky(self, domena=None):
        return [s for s in self.stavy.values() if domena in (None, s.domain)]

    async def _pouzivatel(self, user_id):
        return self.pouzivatelia.get(user_id)

    def udalost(self, typ, data, kontext=None):
        for f in list(self.pocuvaju.get(typ, ())):
            v = f(SimpleNamespace(data=data, context=kontext or Kontext()))
            if asyncio.iscoroutine(v):
                self.async_create_task(v)

    def stav(self, eid, state, kontext=None, **atributy):
        """Nový stav; bez atribútov ostanú doterajšie."""
        stary = self.stavy.get(eid)
        if stary and not atributy:
            atributy = stary.attributes
        self.stavy[eid] = Stav(eid, state, atributy)
        self.udalost("state_changed", {"entity_id": eid, "old_state": stary, "new_state": self.stavy[eid]}, kontext)

    def pridaj(self, eid, meno, state="off", ponuka=True, zariadenie=None, oblast=None, aliasy=(), trieda=None, **atributy):
        self.register[eid] = Entita(eid, original_name=meno, device_id=zariadenie, area_id=oblast, aliases=[None, *aliasy],
                                    original_device_class=trieda)
        self.udalost("entity_registry_updated", {"action": "create", "entity_id": eid})
        self.stav(eid, state, friendly_name=meno, **({"device_class": trieda} if trieda else {}), **atributy)
        for asistent in ASISTENTI if ponuka else ():
            self.ponuka.ulozene[asistent, eid] = True

    def _komponent(self, cast, eid, meno, config):
        self.pridaj(eid, meno)
        ostatne = [e for e in self.data[cast].entities if e.entity_id != eid]
        self.data[cast].entities = [*ostatne, SimpleNamespace(entity_id=eid, raw_config=config)]

    def skript(self, eid, meno, *kroky):
        self._komponent("script", eid, meno, {"alias": meno, "sequence": list(kroky)})

    def automatizacia(self, eid, meno, config):
        self._komponent("automation", eid, meno, config)

    def izba(self, area_id, meno):
        self.oblasti[area_id] = SimpleNamespace(id=area_id, name=meno, floor_id=None, labels=set())
        self.zariadenia["satelit-" + area_id] = Zariadenie(id="satelit-" + area_id, name="Jednotka", name_by_user=None,
                                                          area_id=area_id)
        return "satelit-" + area_id

    def telefon(self, osoba, user_id, stopa, push=True):
        """Osoba s účtom a telefónom, na ktorom je prihlásená."""
        self.pouzivatelia[user_id] = SimpleNamespace(is_active=True)
        self.stav(f"person.{osoba}", "home", user_id=user_id, device_trackers=[stopa])
        ma = self.data.setdefault("mobile_app", {"config_entries": {}, "notify": SimpleNamespace(async_send_message=self._push)})
        ma["config_entries"]["telefon-" + osoba] = SimpleNamespace(data={"user_id": user_id, "push": push})

    async def _push(self, message, **k):
        if self.push_caka:
            await self.push_caka.wait()
        if "push" in self.pokazene:
            raise HomeAssistantError("webhook " + k["target"][0])
        self.oznamy.append({"komu": k["target"][0], "text": message, "titul": k.get("title"), **(k.get("data") or {})})

    async def _sluzba(self, domena, sluzba, data, blocking=False, context=None, return_response=False):
        if (domena, sluzba) == ("script", "redimo_domov_povedz"):
            assert blocking and return_response and set(data) == {"text", "miestnost", "naliehave"}
            self.povedane.append((data["miestnost"], data["text"]))
            return {"povedane": self.nahlas, "napisane": not self.nahlas}
        self.volania.append((f"{domena}.{sluzba}", data["entity_id"], context and context.user_id))
        if (domena, sluzba) in self.pokazene:
            raise HomeAssistantError("neposlúcha")
        novy = {"unlock": "unlocked", "lock": "locked", "open": "open", "open_cover": "open", "close_cover": "closed",
                "open_valve": "open", "close_valve": "closed", "alarm_disarm": "disarmed", "alarm_arm_away": "armed_away",
                "turn_on": "on", "turn_off": "off"}[sluzba]
        self.stav(data["entity_id"], novy)
        return None

    # --- čas ---

    def async_create_task(self, praca):
        uloha = asyncio.ensure_future(praca)
        self.ulohy.append(uloha)
        return uloha

    async def dokonci(self):
        while self.ulohy:
            await self.ulohy.pop(0)

    async def posun(self, sekundy):
        await self.dokonci()
        self.casuj(sekundy)
        await self.dokonci()

    def casuj(self, sekundy):
        """Posunie čas a spustí časovače, aj keď iná práca ešte beží."""
        self.cas += sekundy
        for kedy, f in [c for c in self.casovace if c[0] <= self.cas]:
            self.casovace.remove((kedy, f))
            f(None)

    def pytaj(self, eid, asistent="conversation"):
        """Otázka, ktorú Home Assistant kladie pred každým povelom."""
        return self.data["exposed_entities"].async_should_expose(asistent, eid)


# --- moduly homeassistant.* a probatio ----------------------------------------------------------------------

class Kluc(str):
    def __new__(cls, meno, description=None, default=None):
        k = str.__new__(cls, meno)
        k.description, k.povinny = description, False
        return k


class Povinny(Kluc):
    def __new__(cls, *a, **k):
        kluc = Kluc.__new__(cls, *a, **k)
        kluc.povinny = True
        return kluc


class ZamerHa:
    """IntentHandler: overí hodnoty a navyše pošle ďalej aj neznáme (ALLOW_EXTRA)."""
    intent_type = description = platforms = None

    def async_validate_slots(self, slots):
        for kluc, over in self.slot_schema.items():
            if kluc in slots and callable(over) and over is not str:
                over(slots[kluc]["value"])
            elif kluc.povinny and kluc not in slots:
                raise ValueError(f"chýba {kluc}")
        return slots


def _z_vyberu(hodnoty):
    def over(x):
        if x not in hodnoty:
            raise ValueError(f"{x} nie je na výber")
        return x
    return over


class Odpoved:
    def __init__(self):
        self.text = self.chyba = None

    def async_set_speech(self, text):
        self.text = text

    def async_set_error(self, kod, text):
        self.chyba, self.text = kod, text


class SkriptNastroj:
    def __init__(self, akcia):
        self._action = akcia

    async def async_call(self, hass, tool_input, llm_context):
        hass.volania.append(("script." + self._action, None, None))
        return "spustené"


class AkciaNastroj:
    async def async_call(self, hass, tool_input, llm_context):
        hass.volania.append((tool_input.tool_args["action"], None, None))
        return "spustené"


def _moduly() -> dict:
    def should_expose(hass, assistant, entity_id):
        return hass.data["exposed_entities"].async_should_expose(assistant, entity_id)

    def expose(hass, assistant, entity_id, ma):
        hass.ponuka.ulozene[assistant, entity_id] = ma

    def entity(hass):
        return SimpleNamespace(
            entities=hass.register, async_get=hass.register.get,
            async_get_entity_id=lambda domena, platforma, uid: next(
                (e for e, z in hass.register.items() if (z.polia["platform"], z.polia["unique_id"]) == (platforma, uid)), None))

    def zariadenia(hass):
        return SimpleNamespace(devices=list(hass.zariadenia.values()), child_devices=[], async_get=hass.zariadenia.get,
                               _devices=SimpleNamespace(get_composite_splits=dict))

    def oblast_entity(hass, zaznam):
        z = hass.zariadenia.get(zaznam.polia["device_id"])
        return zaznam.polia["area_id"] or (z.area_id if z else None)

    class Sklad:
        def __init__(self, hass, verzia, kluc):
            self.hass, self.kluc = hass, kluc

        async def async_load(self):
            return self.hass.sklad.get(self.kluc)

        def async_delay_save(self, udaje, cas):
            self.hass.sklad[self.kluc] = udaje()

    async def yaml_config(hass, domena):
        return {domena: hass.yaml[domena]} if domena in hass.yaml else None

    def sleduj(hass, entity_ids, f):
        hass.bus.async_listen("state_changed", lambda u: f(u) if u.data["entity_id"] in entity_ids else None)

    def rovnako(*_a, **_k):
        return lambda f: f
    ha = "homeassistant."
    registre = {"entity_registry": {"async_get": entity, "async_get_effective_area_id": oblast_entity,
                                    "EVENT_ENTITY_REGISTRY_UPDATED": "entity_registry_updated"},
                "device_registry": {"async_get": zariadenia, "async_get_effective_area_id": lambda hass, z: z.area_id,
                                    "EVENT_DEVICE_REGISTRY_UPDATED": "device_registry_updated"},
                "area_registry": {"async_get": lambda hass: SimpleNamespace(
                    async_list_areas=hass.oblasti.values, async_get_area=hass.oblasti.get),
                    "EVENT_AREA_REGISTRY_UPDATED": "area_registry_updated"}}
    return {
        "probatio": {"Required": Povinny, "Optional": Kluc, "In": _z_vyberu, "Schema": lambda x: SimpleNamespace(schema=x)},
        ha + "const": {"EVENT_STATE_CHANGED": "state_changed"},
        ha + "core": {"callback": lambda f: f},
        ha + "exceptions": {"HomeAssistantError": HomeAssistantError},
        ha + "util.color": {"color_name_to_rgb": lambda meno: {"red": (255, 0, 0), "blue": (0, 0, 255), "white": (255, 255, 255)}[meno],
                            "color_RGB_to_hs": lambda r, g, b: (lambda h, s, _: (h * 360, s * 100))(
                                *colorsys.rgb_to_hsv(r / 255, g / 255, b / 255))},
        ha + "util.dt": {"utcnow": lambda: SimpleNamespace(isoformat=lambda: "2026-01-02T03:04:05+00:00")},
        ha + "components.homeassistant": {"async_should_expose": should_expose},
        ha + "components.homeassistant.const": {"DATA_EXPOSED_ENTITIES": "exposed_entities"},
        ha + "components.homeassistant.exposed_entities": {"async_expose_entity": expose},
        ha + "components.homeassistant.llm": {"CallActionTool": type("CallActionTool", (AkciaNastroj,), {})},
        ha + "components.script.llm": {"ScriptTool": type("ScriptTool", (SkriptNastroj,), {})},
        ha + "components.persistent_notification": {"async_create": lambda hass, text, title=None: hass.oznamy.append(
            {"komu": "obrazovka", "text": text, "titul": title})},
        ha + "components.logbook": {"async_log_entry": lambda hass, *a: hass.dennik.append(a)},
        ha + "components.mobile_app.util": {"supports_push": lambda hass, w: hass.data["mobile_app"]["config_entries"][w].data["push"]},
        ha + "components.websocket_api": {"require_admin": lambda f: f, "websocket_command": rovnako, "async_response": lambda f: f,
                                          "async_register_command": lambda hass, f: hass.prikazy.append(f)},
        ha + "components.llm": {"LLMTools": lambda tools: SimpleNamespace(tools=tools)},
        ha + "helpers.llm": {"LLM_API_ASSIST": "assist", "ToolAnnotations": lambda **k: SimpleNamespace(**k),
                             "IntentTool": lambda meno, zamer, **k: SimpleNamespace(name=meno, description=zamer.description,
                                                                                   parameters=zamer.slot_schema)},
        **{ha + "helpers." + meno: hodnoty for meno, hodnoty in registre.items()},
        ha + "helpers.intent": {"async_should_expose": should_expose, "IntentHandler": ZamerHa,
                                "async_register": lambda hass, z: hass.zamery.update({z.intent_type: z}),
                                "IntentResponseErrorCode": SimpleNamespace(NO_VALID_TARGETS="no_valid_targets")},
        ha + "helpers.event": {"async_call_later": lambda hass, cas, f: hass.casovace.append((hass.cas + cas, f)),
                               "async_track_state_change_event": sleduj},
        ha + "helpers.storage": {"Store": Sklad},
        ha + "helpers.reload": {"async_integration_yaml_config": yaml_config},
        ha + "helpers.start": {"async_at_started": lambda hass, f: hass.po_starte.append(f)},
        ha + "helpers.issue_registry": {
            "IssueSeverity": SimpleNamespace(ERROR="error"),
            "async_create_issue": lambda hass, domena, id_, **k: hass.opravy.update({id_: k}),
            "async_delete_issue": lambda hass, domena, id_: hass.opravy.pop(id_, None)}}


_poradie = itertools.count()


def integracia(monkeypatch, **zmeny):
    """Čerstvo načítaná integrácia. `zmeny` {modul: {meno: hodnota}} predstavujú iný Home Assistant, None modul odstráni."""
    moduly = _moduly()
    for meno, hodnoty in zmeny.items():
        moduly["homeassistant." + meno.replace("__", ".")] = hodnoty
    for meno in list(sys.modules):
        if meno.partition(".")[0] in ("homeassistant", "probatio"):
            monkeypatch.delitem(sys.modules, meno)
    for meno in {rodic for m in moduly for rodic in itertools.accumulate(m.split("."), "{}.{}".format)}:
        if moduly.get(meno, {}) is None:
            monkeypatch.setitem(sys.modules, meno, None)
            continue
        modul = types.ModuleType(meno)
        modul.__path__ = []
        modul.__dict__.update(moduly.get(meno, {}))
        monkeypatch.setitem(sys.modules, meno, modul)
    for meno, modul in list(sys.modules.items()):
        rodic, _, dieta = meno.rpartition(".")
        if meno.startswith("homeassistant.") and modul is not None:
            setattr(sys.modules[rodic], dieta, modul)
    balik = f"redimo_domov_{next(_poradie)}"
    popis = importlib.util.spec_from_file_location(balik, ZDROJ / "__init__.py", submodule_search_locations=[str(ZDROJ)])
    modul = importlib.util.module_from_spec(popis)
    monkeypatch.setitem(sys.modules, balik, modul)
    popis.loader.exec_module(modul)
    if modul.vybavenie:
        monkeypatch.setattr(modul.vybavenie, "PAUZA", 0)
    return modul
