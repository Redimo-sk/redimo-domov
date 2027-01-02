"""Miestne pozastavenie rozsvecovania a dohľad nad spojením zariadení."""
from __future__ import annotations

import asyncio
from datetime import timedelta
from itertools import islice

from homeassistant.core import SupportsResponse
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

POHYB = "input_boolean.redimo_domov_svetla_pohyb"
PAUZA = "sensor.redimo_domov_svetla_pauza"


def koniec(volba, teraz):
    if type(volba) is int:
        volba = str(volba)
    if not isinstance(volba, str):
        return None
    if volba == "zajtra":
        return int((teraz + timedelta(days=1)).replace(hour=6, minute=0, second=0, microsecond=0).timestamp())
    if volba in ("1", "4", "24"):
        return int(teraz.timestamp()) + 3600 * int(volba)
    return {"obnov": 0, "trvalo": -1}.get(volba)


def vypadky(register, stavy, teraz):
    pocty = {}
    for e in islice(register, 20000):
        if e.disabled_by or e.hidden_by or not e.platform or not (s := stavy.get(e.entity_id)):
            continue
        n, mimo = pocty.get(e.platform, (0, 0))
        mlci = s.state == "unavailable" and teraz - s.last_changed.timestamp() >= 180
        pocty[e.platform] = n + 1, mimo + int(mlci)
    return {k: m for k, (n, m) in pocty.items() if m >= 5 and 2 * m >= n}


class Prehlady:
    def __init__(self, hass, domov):
        self.hass, self.domov = hass, domov
        self.sklad = Store(hass, 1, "redimo_domov.prehlady")
        self.zamok = asyncio.Lock()

    async def spusti(self):
        self.stav = await self.sklad.async_load() or {}
        self.hass.states.async_set(PAUZA, str(self.stav.get("do", 0)))
        self.hass.services.async_register("redimo_domov", "pozastav", self.pozastav,
                                          supports_response=SupportsResponse.OPTIONAL)
        async_call_later(self.hass, 180, self.skontroluj)

    async def zapis(self, **zmeny):
        async with self.zamok:
            nove = {**self.stav, **zmeny}
            await self.sklad.async_save(nove)
            self.stav = nove

    async def pozastav(self, volanie):
        clenovia = self.domov.clenovia
        c = clenovia and clenovia.podla_uctu(volanie.context.user_id)
        if not c or c.get("uloha") not in ("vlastnik", "dospely") or not clenovia.smie(c, "ovladat"):
            return {"veta": "Rozsvecovanie môže pozastaviť dospelý člen zo svojho účtu.", "ok": False}
        teraz = dt_util.utcnow().astimezone(dt_util.get_default_time_zone())
        do = koniec(volanie.data.get("dokedy"), teraz)
        if do is None or volanie.data.get("co") != "svetla_pohyb" or not self.hass.states.get(POHYB):
            return {"veta": "Túto automatizáciu neviem pozastaviť.", "ok": False}
        await self.zapis(do=do)
        self.hass.states.async_set(PAUZA, str(do))
        return {"ok": True, "veta": "Rozsvecovanie pri pohybe som pozastavila." if do else "Pozastavenie som zrušila."}

    async def skontroluj(self, _cas):
        try:
            teraz = dt_util.utcnow().timestamp()
            if not self.hass.states.get("sensor.redimo_domov_dohlad"):
                return
            register = er.async_get(self.hass).entities
            if len(register) > 20000:
                return
            zle = vypadky(register.values(), self.hass.states, teraz)
            stare = set(self.stav.get("skupiny", []))
            for meno in sorted(stare ^ zle.keys())[:20]:
                text = (f"V integrácii {meno} sa neozýva {zle[meno]} zariadení alebo snímačov. "
                        "Skontrolujte spojenie a pevnú adresu brány v smerovači." if meno in zle else "clear_notification")
                await self.hass.services.async_call("script", "redimo_domov_napis",
                                                    {"text": text, "stitok": "skupina_" + meno}, blocking=True)
                stare.symmetric_difference_update([meno])
                await self.zapis(skupiny=sorted(stare))
        finally:
            async_call_later(self.hass, 60, self.skontroluj)
