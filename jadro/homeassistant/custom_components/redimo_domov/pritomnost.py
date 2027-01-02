"""Kto je doma podľa domácej siete: výber telefónu člena a posledný stav, ktorý zistil stroj mozog (docs/MODULY.md).

Člen si telefón vyberie sám v nastaveniach integrácie (config_flow.py) a sám to zruší, za iného to neurobí nikto, ani správca. Dom
si zapamätá len adresu, z ktorej člen formulár otvoril. Program kardea_pritomnost.py na stroji mozog si výbery berie príkazom
redimo_domov/pritomnost, telefón overí v sieti a vráti stav. Tu z neho je device_tracker s druhom router, ktorý mozog pridá k
osobe člena, takže ho moduly vidia bez zmeny. Uloží sa len posledný stav, aby ho osoba mala hneď po reštarte Home Assistanta a
medzitým neodišla z domu. História sa nevedie.
"""
from __future__ import annotations

import re
from datetime import datetime

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

DOMENA = "redimo_domov"
PREDPONA = "device_tracker.redimo_domov_pritomnost_"      # rovnakú má kardea_pritomnost.py
STAVY = ("home", "not_home", "unavailable")
ZIVY = 300                       # sekúnd po poslednom behu programu na stroji mozog platí, že modul je zapnutý
VETY = {
    "home": "Dom vidí vaše zariadenie v domácej sieti.",
    "not_home": "Vaše zariadenie je v domácej sieti dlhšie než 15 minút ticho. Či ste doma, rozhoduje poloha z telefónu.",
    "nevidel": "Zariadenie sa v domácej sieti zatiaľ neozvalo. Keď to trvá dlhšie než pár minút, pripojte ho na domácu Wi-Fi a "
               "vyberte ho tu znova.",
    "router": "Router teraz neodpovedá. Dom sieti neverí a riadi sa polohou z telefónu.",
    "naraz": "Všetky sledované telefóny zmizli zo siete naraz, napríklad pri reštarte routera. Dom sieti neverí, kým sa niektorý "
             "neozve, a riadi sa polohou z telefónu.",
    "ina": "Na adrese vášho zariadenia je teraz iné. Ak telefón mení súkromnú adresu Wi-Fi, nastavte mu pre domácu sieť pevnú a "
           "vyberte ho tu znova.",
}


class Pritomnost:
    def __init__(self, hass, clenovia):
        self.hass, self._clenovia = hass, clenovia            # clenovia: funkcia, ktorá vráti Clenovia alebo None
        self._sklad = Store(hass, 1, DOMENA + "_pritomnost")
        self.vyber, self.stavy, self._videny, self._beh = {}, {}, {}, None

    async def spusti(self) -> None:
        """Posledný stav platí hneď po štarte. Koho už nemá, toho device_tracker zmizne pri najbližšom behu stroja mozog."""
        ulozene = await self._sklad.async_load() or {}
        self.vyber = dict(ulozene.get("vyber") or {})
        self.stavy = {o: s for o, s in (ulozene.get("stavy") or {}).items() if o in self.vyber and s.get("stav") in STAVY}
        for osoba, s in self.stavy.items():
            self._ukaz(osoba, s["stav"])

    @staticmethod
    def entita(osoba: str) -> str:
        return PREDPONA + re.sub(r"[^a-z0-9_]", "_", osoba.lower())[:40]

    def _clen(self, osoba: str) -> dict | None:
        c = self._clenovia()
        return c.podla_cisla(osoba) if c is not None else None

    def _ukaz(self, osoba: str, stav: str) -> None:
        c = self._clen(osoba)
        self.hass.states.async_set(self.entita(osoba), stav, {
            "source_type": "router", "friendly_name": f"{c['meno'] if c else 'Člen domácnosti'}: domáca sieť", "icon": "mdi:wifi"})

    def _uloz(self) -> None:
        self._sklad.async_delay_save(lambda: {"vyber": self.vyber, "stavy": self.stavy}, 1)

    def _zabudni_stav(self, osoba: str) -> None:
        self._videny.pop(osoba, None)
        if self.stavy.pop(osoba, None) is not None:
            self.hass.states.async_remove(self.entita(osoba))

    # --- formulár člena -------------------------------------------------------------------------------------------------

    def bezi(self) -> bool:
        """Je modul zapnutý a program na stroji mozog sa nedávno ozval?"""
        return self._beh is not None and self.hass.loop.time() - self._beh < ZIVY

    def vyber_telefon(self, osoba: str, ucet: str, adresa: str) -> None:
        """Nový výber je nové zariadenie: stav predošlého zmizne a program sa jeho MAC naučí znova."""
        self.vyber[osoba] = {"ucet": ucet, "adresa": adresa, "od": dt_util.utcnow().isoformat()}
        self._zabudni_stav(osoba)
        self._uloz()

    def zrus(self, osoba: str) -> None:
        """Adresa sa zabudne hneď. Záznam pri osobe odstráni najbližší beh stroja mozog."""
        self.vyber.pop(osoba, None)
        self._zabudni_stav(osoba)
        self._uloz()

    def veta(self, osoba: str) -> str:
        """Čo naozaj platí pre člena, vetou pre formulár."""
        if osoba not in self.vyber:
            return "Dom vás v domácej sieti nesleduje."
        s = self.stavy.get(osoba)
        if s is None:
            return "Dom sa na vaše zariadenie ešte nepozrel. Skúste to o minútu."
        veta = VETY.get(s.get("dovod") or s["stav"], VETY["nevidel"])
        if kedy := self._videny.get(osoba):
            cas = datetime.fromisoformat(kedy).astimezone(dt_util.get_default_time_zone())
            veta += f" Naposledy sa ozvalo {cas.strftime('%d. %m. o %H:%M')}."
        return veta

    # --- stroj mozog ----------------------------------------------------------------------------------------------------

    def platny_vyber(self) -> list:
        """Výbery členov, ktorí členmi naozaj sú, s tým istým účtom, s akým telefón vybrali."""
        c = self._clenovia()
        if c is None:
            return []
        return [{"osoba": osoba, "entita": self.entita(osoba), **v} for osoba, v in self.vyber.items()
                if (clen := c.podla_cisla(osoba)) is not None and clen["ucet"] == v["ucet"] and c.je_platny(clen)]

    def prijmi(self, stavy: dict, zapnute: bool = True) -> None:
        """Celý stav od stroja mozog. Koho v ňom niet, toho device_tracker zmizne: zrušil výber, už nie je členom, alebo je
        modul vypnutý. Na disk ide len zmena stavu, nie každá minúta."""
        self._beh = self.hass.loop.time() if zapnute else None
        platni = {v["osoba"] for v in self.platny_vyber()} if zapnute else set()
        nove = {osoba: {"stav": s["stav"], "dovod": str(s.get("dovod") or "")[:20]} for osoba, s in stavy.items()
                if osoba in platni and isinstance(s, dict) and s.get("stav") in STAVY}
        for osoba in set(self.stavy) - set(nove):
            self._zabudni_stav(osoba)
        for osoba, s in nove.items():
            if (self.stavy.get(osoba) or {}).get("stav") != s["stav"]:
                self._ukaz(osoba, s["stav"])
            kedy = stavy[osoba].get("videny")
            self._videny[osoba] = kedy if isinstance(kedy, str) else None
        if nove != self.stavy:
            self.stavy = nove
            self._uloz()


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): f"{DOMENA}/pritomnost", probatio.Optional("stavy"): dict,
                                  probatio.Optional("zapnute"): bool})
@callback
def _ws_pritomnost(hass, connection, msg) -> None:
    """Stroj mozog: bez poľa stavy dostane výbery členov, s ním zapíše posledný stav."""
    p = getattr(hass.data.get(DOMENA), "pritomnost", None)
    if p is None:
        connection.send_error(msg["id"], "not_ready", "Prítomnosť podľa domácej siete sa v Home Assistante nespustila.")
        return
    try:
        if "stavy" in msg:
            p.prijmi(msg["stavy"], msg.get("zapnute", True))
        connection.send_result(msg["id"], {"vyber": p.platny_vyber()})
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        connection.send_error(msg["id"], "invalid_format", f"Stav sa nedá použiť ({type(e).__name__}).")


PRIKAZY = (_ws_pritomnost,)
