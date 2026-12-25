"""Povely automatizácií z vetvy: idú len cez túto službu a smú len na to, čo smie ovládať aj hlas (docs/SIET.md, Vetvy).

Vetva je vydanie cudzej skupiny domácností. Stroj mozog pri jej nasadení každý povel v automatizáciách nahradí volaním
`redimo_domov.vetva`, inú cestu k zariadeniu v nich nenechá. Tu sa rozhoduje pri každom povele znova, už so skutočnými
hodnotami: zámok, brána, alarm, ohrev, kamera a čokoľvek, čo strážca nevie zaradiť, sa neovládne nikdy. Kým znie poplach,
vetva neovláda nič, inak by vedela stíšiť reproduktory alebo zhasnúť na únikovej ceste.

Rovnako sem idú povely doplnku, ktorý navrhol agent domácnosti (kardea_doplnok.py). Smie o niekoľko služieb viac.
"""
from __future__ import annotations

import logging
import time

from homeassistant.components import homeassistant as ponuka_ha
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError

from .triedenie import BEZ_PONUKY, DOPLNOK, REC_VETVY, neutiseny_poplach, povel_vetvy

_LOGGER = logging.getLogger(__name__)
SLUZBA = "vetva"
DOHLAD = "sensor.redimo_domov_dohlad"
V_RADE = 2                                  # hlásení naraz; plný rad by zdržal poplach


def _zaneprazdnene(hass, skript: str) -> bool:
    stav = hass.states.get(skript)
    return stav is not None and (stav.attributes.get("current") or 0) >= V_RADE


def zaregistruj(hass, domena: str, straz_plati) -> None:
    async def vybav(call):
        modul = str(call.data.get("modul"))
        kto = f"doplnku {modul[len(DOPLNOK):]}" if modul.startswith(DOPLNOK) else "z vetvy"
        try:
            povel = povel_vetvy(*(call.data.get(k) for k in ("modul", "sluzba", "ciel", "udaje")))
        except ValueError as e:
            raise HomeAssistantError(f"Povel {kto} sa nevykonal: {e}.") from None
        if not straz_plati():
            raise HomeAssistantError(f"Povel {kto} sa nevykonal, strážca citlivých zariadení neplatí.")
        dohlad = hass.states.get(DOHLAD)
        if neutiseny_poplach(dohlad and dohlad.attributes, time.time()):
            raise HomeAssistantError(f"Povel {kto} sa nevykonal, práve znie poplach.")
        druh, sluzba, entity = povel
        if any(_zaneprazdnene(hass, s) for s in REC_VETVY if druh == "script" and s in (entity or [f"script.{sluzba}"])):
            raise HomeAssistantError(f"Hlásenie {kto} sa nevykonalo, predošlé ešte čakajú.")
        smie = [e for e in entity or () if e.partition(".")[0] in BEZ_PONUKY
                or ponuka_ha.async_should_expose(hass, "conversation", e)]
        if vynechane := [e for e in entity or () if e not in smie]:
            _LOGGER.warning("Povel %s vynechal %s, hlas ich nemá v ponuke alebo sú citlivé", kto, ", ".join(vynechane))
            if not smie:
                raise HomeAssistantError(f"Povel {kto} nesmie ovládať {', '.join(vynechane)}.")
        if entity == []:                        # šablóna nenašla nič, čo treba zapnúť
            return {} if call.return_response else None
        udaje = {**call.data["udaje"], **({"entity_id": smie} if entity else {})}
        return await hass.services.async_call(druh, sluzba, udaje, blocking=True, context=call.context,
                                              return_response=call.return_response)
    hass.services.async_register(domena, SLUZBA, vybav, supports_response=SupportsResponse.OPTIONAL)
