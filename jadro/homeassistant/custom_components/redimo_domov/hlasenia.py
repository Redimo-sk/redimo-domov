"""Odložené oznamy. Text ostáva v súkromnom úložisku, na zbernici nie je snímač so zoznamom."""
import asyncio
import logging
import time
from uuid import uuid4

from homeassistant.core import SupportsResponse
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store

_LOGGER = logging.getLogger(__name__)
NAJVIAC = 20


async def spusti(hass):
    sklad = Store(hass, 1, "redimo_domov_hlasenia", private=True)
    zamok = asyncio.Lock()
    rad = await sklad.async_load() or {}
    naplanovane = False

    def naplanuj():
        nonlocal naplanovane
        if rad and not naplanovane:
            async_call_later(hass, 60, doruc)
            naplanovane = True

    async def odloz(volanie):
        d = volanie.data
        text, miesto, do = d.get("text"), d.get("miestnost"), d.get("do")
        if (volanie.context.user_id or not isinstance(text, str) or not 0 < len(text) <= 4000
                or not isinstance(miesto, str) or len(miesto) > 100 or type(do) not in (int, float)
                or not time.time() < do <= time.time() + 90000):
            return {"ok": False}
        async with zamok:
            if len(rad) >= NAJVIAC:
                return {"ok": False}
            kluc = uuid4().hex
            polozka = {"text": text, "miestnost": miesto, "sukromne": d.get("sukromne") is True, "lehota": do}
            await sklad.async_save({**rad, kluc: polozka})
            rad[kluc] = polozka
            naplanuj()
            return {"ok": True}

    async def doruc(_):
        nonlocal naplanovane
        try:
            for kluc, data in list(rad.items())[:NAJVIAC]:
                try:
                    vysledok = await hass.services.async_call("script", "redimo_domov_povedz", data,
                                                              blocking=True, return_response=True)
                    if vysledok and (vysledok.get("povedane") or vysledok.get("napisane")):
                        async with zamok:
                            await sklad.async_save({k: v for k, v in rad.items() if k != kluc})
                            del rad[kluc]
                except Exception as e:
                    _LOGGER.warning("Odloženú správu sa nepodarilo vybaviť (%s)", type(e).__name__)
        finally:
            naplanovane = False
            naplanuj()

    hass.services.async_register("redimo_domov", "odloz_hlasenie", odloz, supports_response=SupportsResponse.ONLY)
    naplanuj()
