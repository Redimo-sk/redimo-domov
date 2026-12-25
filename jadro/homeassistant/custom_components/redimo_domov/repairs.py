"""Opravy v Home Assistante: miestnosť pre každé nové zariadenie. Home Assistant si tento súbor nájde sám podľa mena.

Tá istá otázka ide aj do telefónu, tam sa však na jeden raz zmestí len niekoľko miestností.
"""
from __future__ import annotations

import probatio
from homeassistant.components.repairs import RepairsFlow
from homeassistant.helpers import selector
from homeassistant.helpers.event import async_call_later

from . import nove as nv

PO_JEDNOM, NEPOUZIVAT = "po_jednom", "nepouzivat"


def _vyber(moznosti: dict):
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=[selector.SelectOptionDict(value=h, label=m) for h, m in moznosti.items()],
        mode=selector.SelectSelectorMode.DROPDOWN))


class ZaradNove(RepairsFlow):
    """Všetky zariadenia naraz do jednej miestnosti, alebo po jednom. Pýta sa len na to, čo pri zariadení ešte chýba."""

    def __init__(self, nove: nv.Nove):
        self._nove, self._preskocene, self._teraz = nove, set(), None

    def _caka(self) -> list:
        return [k for k in self._nove.caka.values() if k["id"] not in self._preskocene]

    async def async_step_init(self, _udaje=None):
        return await self.async_step_vsetky()               # prvý krok dostane číslo opravy, nie odpoveď človeka

    async def async_step_vsetky(self, udaje=None):
        izby = [k for k in self._caka() if self._nove._chyba(k) == "izba"]
        if len(izby) < 2 or udaje is not None and udaje["izba"] == PO_JEDNOM:
            return await self.async_step_jedno()
        if udaje is None:
            volby = {PO_JEDNOM: "Každé je inde, zaradím ich po jednom", **dict(self._nove.izby()),
                     NEPOUZIVAT: "Žiadne z nich nepoužívať"}
            return self.async_show_form(step_id="vsetky", description_placeholders={"co": nv.predstav(izby)},
                                        data_schema=probatio.Schema({probatio.Required("izba"): _vyber(volby)}))
        await self._zapis([k["id"] for k in izby], udaje)
        return await self.async_step_jedno()                # pri niektorom ešte môže chýbať, čo ovláda

    async def async_step_jedno(self, udaje=None):
        if udaje is not None and self._teraz:
            await self._zapis([self._teraz], udaje)
            self._preskocene.add(self._teraz)
        kus = next((k for k in self._caka() if self._nove._chyba(k)), None)
        if kus is None:                                     # Home Assistant opravu zmaže, aj keby medzitým niečo pribudlo
            async_call_later(self.hass, 2, lambda _: self._nove._oprava())
            return self.async_create_entry(data={})
        self._teraz, polia, chyba = kus["id"], {}, self._nove._chyba(kus)
        if chyba == "izba":
            polia[probatio.Required("izba")] = _vyber({**dict(self._nove.izby([kus])), NEPOUZIVAT: "Nepoužívať ho"})
        if kus["neznamy"] and not kus["ucel"]:
            polia[probatio.Required("ucel")] = _vyber(nv.UCELY)
        if self._nove.moze_svietit(kus) and kus["svieti"] is None:
            polia[probatio.Required("svieti", default=False)] = selector.BooleanSelector()
        return self.async_show_form(step_id="jedno", data_schema=probatio.Schema(polia),
                                    description_placeholders={"co": nv.predstav([kus])})

    async def _zapis(self, cisla: list, udaje: dict) -> None:
        if udaje.get("izba") == NEPOUZIVAT:
            await self._nove.odmietni(cisla)
        else:
            await self._nove.odpovedz(cisla, udaje.get("izba"), udaje.get("ucel"), udaje.get("svieti"))


async def async_create_fix_flow(hass, issue_id: str, data) -> RepairsFlow:
    return ZaradNove(hass.data[nv.DOMENA].nove)
