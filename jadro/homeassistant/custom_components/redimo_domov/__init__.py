"""Redimo Domov v Home Assistante: strážca citlivých zariadení a žiadosti, ktoré potvrdzuje človek.

Strážca sa nasadí prvý a nič, čo sa pokazí po ňom, ho nezastaví. Keď sa nedá nasadiť, integrácia stiahne citlivé
zariadenia z ponuky cez verejné volania a povie to v Opravách. Nastavenie vzniká z profilu domácnosti v balíku
packages/redimo_domov_straz.yaml, na obrazovke sa nemení. Zoznam skriptov, ktoré smie spúšťať AI, je v balíku
packages/redimo_domov_straz_skripty.yaml a po zmene modulov sa načíta bez reštartu.
"""
from __future__ import annotations

import logging

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.helpers.issue_registry import IssueSeverity, async_create_issue, async_delete_issue
from homeassistant.helpers.reload import async_integration_yaml_config
from homeassistant.helpers.start import async_at_started

from .triedenie import ASISTENTI, BEZNE, DOMENY, PODLA_NAZVU, povolene_skripty
from .ziadosti import Nastavenie, nacitaj_nastavenie, urcene_zariadenia

_LOGGER = logging.getLogger(__name__)
DOMAIN = "redimo_domov"

# Každá časť sa načíta zvlášť: zmena v Home Assistante smie vyradiť jednu, nie všetky.
try:
    from . import straz
except Exception:
    _LOGGER.exception("Strážcu sa nepodarilo načítať")
    straz = None
try:
    from . import vybavenie
except Exception:
    _LOGGER.exception("Žiadosti sa nepodarilo načítať")
    vybavenie = None
try:
    from . import pravda
except Exception:
    _LOGGER.exception("Overovanie výsledku povelov sa nepodarilo načítať")
    pravda = None


class Domov:
    def __init__(self, hass, zamery: dict, urcene: dict, povolene: dict):
        self.hass, self._zamery = hass, zamery              # intent_script tak, ako platil pri štarte
        self._urcene = urcene                               # čo o zariadeniach povedal vlastník v profile
        self._povolene = povolene                           # skripty zapnutých modulov pre AI s odtlačkom obsahu
        self.strazca = self.vybavenie = self.pravda = None
        self.nastavenie_plati = True

    # --- výsledok povelu ----------------------------------------------------------------------------------

    def nasad_pravdu(self) -> None:
        """Pri štarte a znova po ňom, keď už svoje zámery zapísali aj svetlá a kúrenie."""
        try:
            if self.pravda is None:
                self.pravda = pravda.Pravda(self.hass)
                self.pravda.spusti()
            else:
                self.pravda.nasad()
        except Exception:
            _LOGGER.exception("Overovanie výsledku povelov sa nepodarilo nasadiť")

    # --- strážca ----------------------------------------------------------------------------------------

    def nasad_strazcu(self) -> None:
        try:
            self.strazca = straz.Strazca(self.hass, self._urcene, self._povolene)
            self.strazca.nasad()
        except Exception:
            _LOGGER.exception("Strážcu sa nepodarilo nasadiť")

    async def nacitaj_skripty(self) -> None:
        """Moduly sa zmenili. Keď sa zoznam nedá prečítať, AI nedostane žiadny skript, ktorý sa nedá posúdiť."""
        self._povolene = povolene_skripty((await async_integration_yaml_config(self.hass, DOMAIN) or {}).get(DOMAIN))
        self.strazca.povol(self._povolene)

    def _straz_plati(self) -> bool:
        try:
            return self.strazca.plati()
        except Exception:
            return False

    def skontroluj_straz(self) -> bool:
        """Platí obal? Keď nie, druhá cesta stiahne citlivé zariadenia z ponuky a človek sa to dozvie."""
        plati = self._straz_plati()
        self._oprava("straz", not plati)
        if not plati:
            self._stiahni_citlive()
        return plati

    def _stiahni_citlive(self) -> None:
        try:
            from homeassistant.components.homeassistant.const import DATA_EXPOSED_ENTITIES
            from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
        except ImportError:
            _LOGGER.error("Ponuku pre hlas sa nedá zmeniť, citlivé zariadenia stiahne stroj mozog")
            return
        for asistent in ASISTENTI:
            self._skus(self.hass.data[DATA_EXPOSED_ENTITIES].async_set_expose_new_entities, asistent, False)
            for eid in self._citlive():
                self._skus(async_expose_entity, self.hass, asistent, eid, False)

    def _citlive(self) -> list:
        try:
            return [eid for eid, druhy in straz.zostav_dom(self.hass, None, self._urcene, self._povolene).druhy.items() if druhy]
        except Exception:                                   # bez triedenia radšej všetko, čo citlivé byť môže
            domeny = {*DOMENY, *PODLA_NAZVU, "climate"}
            return [s.entity_id for s in self.hass.states.async_all()
                    if s.entity_id.partition(".")[0] in domeny or self._urcene.get(s.entity_id, BEZNE) != BEZNE]

    def _skus(self, volanie, *argumenty) -> None:
        try:
            volanie(*argumenty)
        except Exception as e:
            _LOGGER.error("Zariadenie sa nepodarilo stiahnuť z ponuky pre hlas (%s)", type(e).__name__)

    # --- čo si domácnosť napísala sama ---------------------------------------------------------------------

    async def obchadzky(self) -> list | None:
        """Mená vlastných viet, ktoré obchádzajú potvrdenie. None, keď sa to nedá zistiť."""
        try:
            zamery = (await async_integration_yaml_config(self.hass, "intent_script") or {}).get("intent_script")
        except Exception:
            zamery = None
        try:
            najdene = straz.najdi_obchadzky(self.hass, self.strazca.dom(), self._zamery if zamery is None else zamery)
        except Exception:
            _LOGGER.exception("Vlastné automatizácie sa nepodarilo skontrolovať")
            return None
        mena = sorted(set(najdene.values()))
        self._oprava("obchadzka", bool(mena), mena=", ".join(mena))
        return mena

    async def skontroluj(self, *_) -> None:
        self.skontroluj_straz()
        self.nasad_pravdu()
        self.zle_tlacidla()
        await self.obchadzky()

    def zle_tlacidla(self) -> list:
        """Mená tlačidiel na potvrdenie, ktoré nie sú fyzické. Rodina by sa na ne márne spoliehala."""
        try:
            mena = self.vybavenie.zle_tlacidla() if self.vybavenie else []
        except Exception:
            _LOGGER.exception("Tlačidlá na potvrdenie sa nepodarilo skontrolovať")
            return []
        self._oprava("tlacidlo", bool(mena), mena=", ".join(mena))
        return mena

    def _spustace(self, iste: bool) -> list:
        """Mená zariadení, ktoré hlas nedostane, lebo spúšťajú (alebo možno spúšťajú) otváranie."""
        try:
            dom = self.strazca.dom()
        except Exception:                                   # že strážca dom nepozná, hovorí už „straz“
            return []
        return sorted({dom.meno(eid) for eid, otvara in dom.spustace.items() if otvara is iste})

    def _oprava(self, co: str, treba: bool, **udaje) -> None:
        if treba:
            async_create_issue(self.hass, DOMAIN, co, is_fixable=False, severity=IssueSeverity.ERROR, translation_key=co,
                               translation_placeholders=udaje or None)
        else:
            async_delete_issue(self.hass, DOMAIN, co)

    # --- žiadosti -------------------------------------------------------------------------------------------

    async def spusti_ziadosti(self, dane) -> None:
        """Zlé nastavenie nič nepovolí: vety ostanú, odpoveďou je, že to vlastník nepovolil."""
        try:
            nastavenie = nacitaj_nastavenie(dane)
        except Exception:
            _LOGGER.exception("Nastavenie strážcu sa nedá použiť")
            nastavenie, self.nastavenie_plati = Nastavenie(), False
        try:
            self.vybavenie = vybavenie.Vybavenie(self.hass, lambda: self.strazca.dom(), nastavenie)
            await self.vybavenie.spusti()
        except Exception:
            _LOGGER.exception("Žiadosti sa nepodarilo spustiť")
            self.vybavenie = None
        self._oprava("ziadosti", self.vybavenie is None or not self.nastavenie_plati)

    async def stav(self) -> dict:
        """Odpoveď pre kontrolu na stroji mozog."""
        plati = self.skontroluj_straz()
        v = self.vybavenie
        telefony = v.telefony() if v else {}
        osoby = v.nastavenie.osoby if v else ()
        return {"straz": plati, "ziadosti": v is not None and self.nastavenie_plati, "obchadzky": await self.obchadzky(),
                "potvrdia": [o.meno for o in osoby if o.id in telefony],
                "nepotvrdia": [o.meno for o in osoby if o.id not in telefony],
                "tlacidlo": bool(v and v.tlacidla()), "zle_tlacidla": self.zle_tlacidla(),
                "spustace": self._spustace(True), "spustace_neiste": self._spustace(False)}


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "redimo_domov/stav"})
@websocket_api.async_response
async def _ws_stav(hass, connection, msg) -> None:
    connection.send_result(msg["id"], await hass.data[DOMAIN].stav())


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "redimo_domov/skripty"})
@websocket_api.async_response
async def _ws_skripty(hass, connection, msg) -> None:
    await hass.data[DOMAIN].nacitaj_skripty()
    connection.send_result(msg["id"])


async def async_setup(hass, config) -> bool:
    domov = hass.data[DOMAIN] = Domov(hass, dict(config.get("intent_script") or {}), urcene_zariadenia(config.get(DOMAIN)),
                                      povolene_skripty(config.get(DOMAIN)))
    domov.nasad_strazcu()
    domov.skontroluj_straz()
    domov.nasad_pravdu()
    websocket_api.async_register_command(hass, _ws_stav)
    websocket_api.async_register_command(hass, _ws_skripty)
    await domov.spusti_ziadosti(config.get(DOMAIN) or {})
    async_at_started(hass, domov.skontroluj)                # až po štarte sú známe všetky zariadenia a automatizácie
    hass.bus.async_listen("automation_reloaded", domov.skontroluj)
    return True
