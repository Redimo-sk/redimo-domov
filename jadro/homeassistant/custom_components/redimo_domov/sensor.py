"""Hodnoty pripojených služieb: texty a čísla (docs/SLUZBY.md). Čo v nich je, určuje sluzby.py."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity

from .sluzby import DOMENA, EntitaSluzby


class HodnotaSluzby(EntitaSluzby, SensorEntity):
    def __init__(self, sluzby, meno: str, stav: dict):
        super().__init__(sluzby, meno, stav)
        self._attr_native_unit_of_measurement = stav["jednotka"]

    @property
    def native_value(self):
        return self.hodnota


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    hass.data[DOMENA].sluzby.platforma("sensor", HodnotaSluzby, async_add_entities)
