"""Čo dom urobil sám a prečo. Modul samokontrola z toho odpovie na „čo si dnes robila?“ aj „prečo si zhasla?“.

Home Assistant pri každej zmene vie, ktorý beh automatizácie ju spôsobil. Tu sa to len spočíta: čo sa naozaj zmenilo, kde a ktorá
automatizácia to urobila. Čo prepol človek, hlas alebo tlačidlo, sem nepatrí, a zariadenie, ktoré povel nevykonalo, tiež nie.
Drží sa len dnešok, do štvrtej ráno aj včerajšok, a reštart prežije v senzore modulu. Bez modulu sa nič nikam neposiela.
Z denníka sa dá vyčítať, kto kedy prišiel a kde bol. Modul sa preto pred odpoveďou opýta, či to smie vedieť ten, kto sa pýta.
"""
from __future__ import annotations

import re
from collections import OrderedDict
from datetime import timedelta

from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import SupportsResponse, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .triedenie import DOPLNOK, JADRO

DOMENA, SMIE = "redimo_domov", "dennik_smie"
SENZOR, ZAPIS = "sensor.redimo_domov_samokontrola", "redimo_domov_samokontrola_zapis"
HOVORI = "script.redimo_domov_povedz"
POCKAJ = 3                                      # sekundy, jeden beh zhasína viac svetiel po sebe
RIADKOV, ZARIADENI = 24, 6                      # väčší zápis by sa do histórie Home Assistanta nezmestil
BEHOV = 5000                                    # svetlo po pohybe zhasne aj hodinu po začiatku behu, záhrada dotečie po dvoch
NEVEDNO = {"unavailable", "unknown"}
ZAP = {"on": "on", "off": "off"}
OTV = {"open": "on", "closed": "off"}
# Doména a nový stav: čo sa stalo. Ostatné stavy, napríklad roleta na ceste, nič neznamenajú.
STAVY = {**dict.fromkeys(("light", "switch", "fan", "humidifier"), ZAP), "cover": OTV, "valve": OTV,
         "lock": {"locked": "on", "unlocked": "off"}, "vacuum": {"cleaning": "on", "returning": "off"},
         "media_player": {"playing": "on", **dict.fromkeys(("off", "standby", "idle", "paused"), "off")}}

# Čo prepína človek. Snímač bez triedy alebo s triedou „power“ býva tlačidlo na stene pripojené k relé.
RUCNE = {"button", "input_button", "input_boolean", "input_select", "input_number", "input_text", "input_datetime", "select",
         "number", "switch"}
TRIEDY_TLACIDLA = {None, "", "power"}
RE_SPUSTAC = re.compile(r"(?:^|\bstate of )(([a-z_]+)\.[a-z0-9_]+)")       # „state of switch.a“ aj „switch.a via template“
RE_OVLADAC = re.compile(r"mqtt topic .*/(?:action|click)")              # ovládač, ktorý posiela len správy


def co_sa_stalo(eid: str, stary, novy) -> str:
    """„light off“ a podobne. Prázdne, keď zmena nič neznamená, napríklad návrat zariadenia do siete."""
    domena = eid.partition(".")[0]
    if NEVEDNO & {stary.state, novy.state}:
        return ""
    if domena == "climate":
        if (stary.state == "off") != (novy.state == "off"):
            return "climate off" if novy.state == "off" else "climate on"
        bola, je = (s.attributes.get("temperature") for s in (stary, novy))
        if bola == je or not all(isinstance(t, (int, float)) for t in (bola, je)):
            return ""
        return "climate up" if je > bola else "climate down"
    predtym, teraz = (STAVY.get(domena, {}).get(s.state) for s in (stary, novy))
    return f"{domena} {teraz}" if teraz and teraz != predtym else ""


class Dennik:
    def __init__(self, hass):
        self.hass = hass
        self._behy = OrderedDict()              # číslo behu -> id a meno automatizácie
        self._posledny: dict = {}               # riadok -> číslo behu, ktorý ho naposledy menil
        self._riadky: list = []
        self._od, self._caka, self._ohlasil = 0, False, False

    def spusti(self) -> None:
        self.hass.bus.async_listen("automation_triggered", self._beh)
        self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._zmena)
        self.hass.services.async_register(DOMENA, SMIE, self._smie, supports_response=SupportsResponse.OPTIONAL)
        async_at_started(self.hass, self._zacni)

    async def _smie(self, _volanie) -> dict:
        """Smie ten, kto sa práve pýta, vedieť o ľuďoch? Rozhoduje to isté pravidlo ako pri súhrne dňa, bez neho nikto."""
        dnes = getattr(self.hass.data.get(DOMENA), "dnes", None)
        return {"ludia": dnes is not None and dnes._smie("ludia")}

    async def _zacni(self, _hass) -> None:
        """Po reštarte pokračuje, kde skončil. Čo sa zmenilo ešte počas štartu, ostane."""
        senzor = self.hass.states.get(SENZOR)
        try:
            dom = senzor.attributes["dom"]
            stare = [{**{p: str(r[p]) for p in ("den", "kluc", "meno", "co")}, **{p: int(r[p]) for p in ("cas", "behov", "n")},
                      "kde": [str(e) for e in r["kde"]]} for r in dom["riadky"]]
            self._od, self._riadky = int(dom["od"]), stare + self._riadky
        except (AttributeError, KeyError, TypeError, ValueError):
            self._od = int(self._teraz().timestamp())
        self._naplanuj()

    def _teraz(self):
        return dt_util.utcnow().astimezone(dt_util.get_default_time_zone())

    @callback
    def _beh(self, udalost) -> None:
        d = udalost.data
        zdroj, kluc = str(d.get("source") or ""), str(d.get("item_id") or d["entity_id"])
        if ("state of event." in zdroj or zdroj.startswith("event")) and "redimo_domov" not in zdroj:
            return                              # tlačidlo na stene: automatizácia len vykonala, čo chcel človek
        if self._rucne(zdroj, kluc) and udalost.context.parent_id not in self._behy:
            return                              # to isté, len tlačidlo má stav; keď ho prepol dom, urobil to dom
        self._behy[udalost.context.id] = kluc, str(d["name"])[:80]
        if len(self._behy) > BEHOV:
            self._behy.popitem(last=False)

    def _rucne(self, zdroj: str, kluc: str) -> bool:
        """Spustila automatizáciu vec, ktorú prepína človek? Moduly tlačidlá nepoužívajú, ich snímač je vždy snímač."""
        if kluc.startswith(JADRO) and not kluc.startswith(JADRO + DOPLNOK):
            return False
        if RE_OVLADAC.fullmatch(zdroj):
            return True
        if (najdene := RE_SPUSTAC.search(zdroj)) is None or JADRO in zdroj:
            return False
        eid, domena = najdene.groups()
        if domena != "binary_sensor":
            return domena in RUCNE
        stav = self.hass.states.get(eid)
        return stav is None or stav.attributes.get("device_class") in TRIEDY_TLACIDLA

    @callback
    def _zmena(self, udalost) -> None:
        eid, stary, novy = (udalost.data[k] for k in ("entity_id", "old_state", "new_state"))
        if eid == SENZOR and novy is not None and not novy.attributes.get("dom") and not self._ohlasil:
            self._ohlasil = True                # modul zapli až teraz, nech vie, že sa zapisuje
            self._naplanuj()
        cislo = next((c for c in (udalost.context.id, udalost.context.parent_id) if c in self._behy), None)
        if cislo is None or stary is None or novy is None or not (co := co_sa_stalo(eid, stary, novy)):
            return
        zaznam = er.async_get(self.hass).async_get(eid)
        if zaznam is not None and (zaznam.hidden_by or zaznam.entity_category):
            return
        if isinstance(novy.attributes.get("entity_id"), (list, tuple)):
            return                              # skupina, jej zariadenia sa hlásia samy
        hovori = self.hass.states.get(HOVORI)
        if co.startswith("media_player") and hovori is not None and hovori.state == "on":
            return                              # reproduktor len povedal správu
        senzor = self.hass.states.get(SENZOR)
        if senzor and senzor.attributes.get("archiv") is True:
            kluc, meno = self._behy[cislo]
            k = kluc.removeprefix(JADRO)
            dovody = senzor.attributes.get("dovody") or {}
            prefix = max((p for p in dovody if k == p or k.startswith(p + "_")), key=len, default="")
            dovod = dovody.get(prefix, "")
            if isinstance(dovod, list):
                dovod = dovod[0 if co.endswith("on") else 1]
            slova = (senzor.attributes.get("slova") or {}).get(co)
            self.hass.bus.async_fire("redimo_domov_dennik_zmena", {
                "beh": cislo, "cas": int(self._teraz().timestamp()), "druh": " ".join(slova[:2]) if slova else co,
                "entita": eid, "automatizacia": meno, "preco": dovod})
        self._zapis(co, eid, cislo)

    def _zapis(self, co: str, eid: str, cislo: str) -> None:
        (kluc, meno), teraz = self._behy[cislo], self._teraz()
        den = teraz.date().isoformat()
        r = next((r for r in self._riadky if (r["den"], r["kluc"], r["co"]) == (den, kluc, co)), None)
        if r is None:
            r = {"den": den, "kluc": kluc, "meno": meno, "co": co, "cas": 0, "behov": 0, "n": 0, "kde": []}
            self._riadky.append(r)
        if self._posledny.get((den, kluc, co)) != cislo:
            self._posledny[den, kluc, co] = cislo
            r.update(meno=meno, behov=r["behov"] + 1, n=0, kde=[])
        if eid not in r["kde"]:
            r["n"] += 1
            r["kde"] = [*r["kde"], eid][:ZARIADENI]
        r["cas"] = int(teraz.timestamp())
        self._naplanuj()

    def _naplanuj(self) -> None:
        if not self._caka:
            self._caka = True
            async_call_later(self.hass, POCKAJ, self._posli)

    @callback
    def _posli(self, _cas=None) -> None:
        self._caka = False
        od = (self._teraz() - timedelta(hours=4)).date().isoformat()        # po polnoci je „dnes“ ešte aj deň, ktorý sa skončil
        self._riadky = sorted((r for r in self._riadky if r["den"] >= od), key=lambda r: r["cas"])[-RIADKOV:]
        self._posledny = {k: c for k, c in self._posledny.items() if k[0] >= od}
        if self.hass.states.get(SENZOR) is not None:
            self.hass.bus.async_fire(ZAPIS, {"dom": {"od": self._od, "riadky": [dict(r) for r in self._riadky]}})
