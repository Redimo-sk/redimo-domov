"""Pripojené služby: spojenie, porucha a hodnoty áno/nie (docs/SLUZBY.md). Čo v nich je, určuje sluzby.py."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .sluzby import DOMENA, SPOJENIE, ZDRAVIE, EntitaSluzby

DRUH = {SPOJENIE: BinarySensorDeviceClass.CONNECTIVITY, ZDRAVIE: BinarySensorDeviceClass.PROBLEM}


class AnoNieSluzby(EntitaSluzby, BinarySensorEntity):
    def __init__(self, sluzby, meno: str, stav: dict):
        super().__init__(sluzby, meno, stav)
        self._attr_device_class = DRUH.get(stav["meno"])

    @property
    def is_on(self):
        return self.hodnota


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    hass.data[DOMENA].sluzby.platforma("binary_sensor", AnoNieSluzby, async_add_entities)
