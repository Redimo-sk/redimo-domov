"""Pripojené služby v Home Assistante (docs/SLUZBY.md): entity, skripty, vety a povely služby z domácej siete.

So službou hovorí stroj mozog, on má aj jej kľúč. Sem príde popis, ktorý schválil správca, a stav. Povel posúdi najprv dom:
strážca, práva člena a pri citlivom povele človek v telefóne. O dome sa služba dozvie len signály, ktoré jej správca dovolil.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import time
from functools import partial

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import Context, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er

from . import sluzba_popis as sp
from . import ziadosti as zi
from .clenovia import ZIADATEL
from .straz import LEN_PLAN, zastav_pri_plane
from .triedenie import neutiseny_poplach
from .vetva import DOHLAD

_LOGGER = logging.getLogger(__name__)
DOMENA = "redimo_domov"
PLATFORMY = ("sensor", "binary_sensor")
CAKAJ = 25                                      # sekúnd; stroj mozog starší povel zahodí skôr
ZVONI, TICHO = "input_boolean.redimo_domov_budik_zvoni_", "input_boolean.redimo_domov_ticho"
SLEDOVANE = (ZVONI, TICHO, DOHLAD, "assist_satellite.")
SPOJENIE, ZDRAVIE = "spojenie", "zdravie"       # tieto dva stavy má každá služba

HOTOVO = "Hotovo."
NEPOZNAM = "Taký povel žiadna pripojená služba nemá."
BEZ_MOZGU = "Stroj mozog sa neozýva, službe som nič neposlala. Skúste to, prosím, o chvíľu znova."
BEZ_CLENOV = "Službu potvrdzuje správca domácnosti vo svojom telefóne. Najprv domácnosť založte v kroku 06-domacnost."
DOVODY = {"neozyva_sa": "Služba sa teraz neozýva, nič som jej neposlala.",
          "nestihla": "Služba dlho neodpovedala, neviem, ako to dopadlo. Pozrite sa, prosím.",
          "povel": "Služba sa zmenila a tento povel už tak, ako ho správca schválil, nemá.",
          "neskoro": "Služba bola zaneprázdnená, povel som nevykonala. Skúste to, prosím, znova.",
          "odpoved": "Služba odpovedala nezrozumiteľne, neviem, ako to dopadlo. Pozrite sa, prosím.",
          "nepozna_dom": "Služba tento dom už nepozná, nič nespravila. Správca ju musí pripojiť znova.",
          "odmietla": "Služba to nespravila."}
OZNAMY = {"vypadok": "Služba {nazov} sa neozýva. Dom funguje ďalej a hľadá ju sám, kým sa nevráti, už o tom nenapíšem.",
          "kluc": "Na adrese služby {nazov} sa hlási zariadenie s iným kľúčom. Nič mu neposielam. Ak ste službu vymenili alebo "
                  "preinštalovali, pripojte ju znova: bin/domov sluzba pridaj <adresa>.",
          "zmena": "Služba {nazov} sa zmenila. Čo ste jej povolili a ostalo rovnaké, funguje ďalej. Nové povely jej povolíte, keď ju "
                   "pripojíte znova: bin/domov sluzba pridaj <adresa>."}


def skript(meno: str, povel: str) -> str:
    return f"{DOMENA}_sluzba_{meno}_{povel}"


class EntitaSluzby:
    """Spoločná časť entít. Kým sa služba neozýva, jej hodnoty sú nedostupné, nie staré."""
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, sluzby: Sluzby, meno: str, stav: dict):
        popis = sluzby.zoznam[meno]["popis"]
        self._sluzby, self._meno, self._stav = sluzby, meno, stav
        self._attr_name, self._attr_unique_id = stav["nazov"], f"sluzba_{meno}_{stav['meno']}"
        self.entity_id = f"{stav['platforma']}.{DOMENA}_sluzba_{meno}_{stav['meno']}"
        self._attr_device_info = {"identifiers": {(DOMENA, f"sluzba_{meno}")}, "name": popis["nazov"], "sw_version": popis["verzia"]}

    @property
    def available(self) -> bool:
        s = self._sluzby.stav(self._meno)
        return s is not None and (self._stav["meno"] == SPOJENIE or bool(s["spojena"]))

    @property
    def hodnota(self):
        s = self._sluzby.stav(self._meno) or {}
        if self._stav["meno"] == SPOJENIE:
            return bool(s.get("spojena"))
        if self._stav["meno"] == ZDRAVIE:
            return s.get("zdravie") in ("pozor", "chyba")
        return (s.get("stavy") or {}).get(self._stav["meno"])


class Sluzby:
    def __init__(self, hass, domov):
        self.hass, self._domov = hass, domov
        self.zoznam: dict = {}                          # meno → {"popis", "signaly"}, tak ako ich schválil správca
        self._stavy: dict = {}
        self._platformy: dict = {}                      # platforma → (trieda entity, funkcia na pridanie)
        self._entity: dict = {}                         # meno → entity
        self._vety: dict = {}                           # meno → funkcie, ktoré vety zabudnú
        self._spojenie, self._odpovede, self._cisla = None, {}, itertools.count(1)
        self._zamok, self._poslane = asyncio.Lock(), None

    def spusti(self) -> None:
        if self._domov.vybavenie is not None:
            self._domov.vybavenie.vykonaj_sluzbu = self.vykonaj
        self.hass.bus.async_listen("state_changed", self._zmena_stavu)

    def stav(self, meno: str) -> dict | None:
        return self._stavy.get(meno) if self._spojenie else None

    # --- entity ----------------------------------------------------------------------------------------------

    async def zaloz_platformy(self, zaznam) -> None:
        try:
            await self.hass.config_entries.async_forward_entry_setups(zaznam, PLATFORMY)
        except Exception:                               # povely, vety a upozornenia idú aj bez entít
            _LOGGER.exception("Entity pripojených služieb sa nepodarilo založiť")

    async def zrus_platformy(self, zaznam) -> bool:
        self._platformy, self._entity = {}, {}
        return await self.hass.config_entries.async_unload_platforms(zaznam, PLATFORMY)

    @callback
    def platforma(self, platforma: str, trieda, pridaj) -> None:
        self._platformy[platforma] = trieda, pridaj
        for meno in self.zoznam:
            self._zaloz_entity(meno, platforma)

    @callback
    def _zaloz_entity(self, meno: str, len_pre: str | None = None) -> None:
        zaklad = [{"meno": SPOJENIE, "nazov": "Spojenie", "druh": "ano_nie"}, {"meno": ZDRAVIE, "nazov": "Porucha", "druh": "ano_nie"}]
        for platforma, (trieda, pridaj) in self._platformy.items():
            if len_pre in (None, platforma):
                nove = [trieda(self, meno, {**s, "platforma": platforma}) for s in [*zaklad, *self.zoznam[meno]["popis"]["stavy"]]
                        if (s["druh"] == "ano_nie") == (platforma == "binary_sensor")]
                self._entity.setdefault(meno, []).extend(nove)
                pridaj(nove)

    @callback
    def _prekresli(self, meno: str | None = None) -> None:
        for m, entity in self._entity.items():
            for e in entity if meno in (None, m) else ():
                if e.hass is not None:                  # Home Assistant ju ešte len pridáva
                    e.async_write_ha_state()

    # --- spojenie so strojom mozog ---------------------------------------------------------------------------------

    async def pripoj(self, spojenie, cislo: int, sluzby: list) -> None:
        """Mozog sa pripája sám a zakaždým pošle všetky schválené služby. Nové spojenie nahradí staré."""
        nove = {}
        for z in sluzby:
            popis = sp.over_popis(z["popis"])
            nove[popis["meno"]] = {"popis": popis, "signaly": [s for s in z["signaly"] if s in popis["chce"]]}
        self._spojenie, self._stavy, self._poslane = (spojenie, cislo), {}, None
        spojenie.subscriptions[cislo] = partial(self._odpoj, spojenie)
        async with self._zamok:
            for meno in [m for m in self.zoznam if self.zoznam[m] != nove.get(m)]:
                await self._odober(meno)
            for meno in [m for m in nove if m not in self.zoznam]:
                self.zoznam[meno] = nove[meno]
                self._zaloz_entity(meno)
                self._zaloz_skripty(meno)
                await self._nauc_vety(meno)
            self._uprac_zariadenia()
        self._prekresli()
        self._posli_signaly()

    @callback
    def _odpoj(self, spojenie) -> None:
        if self._spojenie and self._spojenie[0] is spojenie:
            self._spojenie = None
            for cakajuca in self._odpovede.values():
                cakajuca.done() or cakajuca.set_result({"ok": False, "dovod": "nestihla"})
            self._prekresli()

    async def _odober(self, meno: str) -> None:
        z = self.zoznam.pop(meno)
        for p in z["popis"]["povely"]:
            self.hass.services.async_remove("script", skript(meno, p["meno"]))
        for zabudni in self._vety.pop(meno, ()):
            zabudni()
        for e in self._entity.pop(meno, ()):
            if e.hass is not None:
                await e.async_remove()

    @callback
    def _uprac_zariadenia(self) -> None:
        """Čo služba už nemá, a zariadenie služby, ktorú správca odobral, zmizne. Iné entity a zariadenia sa nedotknú."""
        platne = {f"sluzba_{m}_{s}" for m, z in self.zoznam.items()
                  for s in (SPOJENIE, ZDRAVIE, *(x["meno"] for x in z["popis"]["stavy"]))}
        entity = er.async_get(self.hass)
        for e in list(entity.entities.values()):
            if e.platform == DOMENA and str(e.unique_id).startswith("sluzba_") and e.unique_id not in platne:
                entity.async_remove(e.entity_id)
        register, nase = dr.async_get(self.hass), {(DOMENA, f"sluzba_{m}") for m in self.zoznam}
        for z in list(register.devices):
            jeho = {i for i in getattr(z, "identifiers", ()) if i[0] == DOMENA and str(i[1]).startswith("sluzba_")}
            if jeho and not jeho & nase:
                register.async_remove_device(z.id)

    @callback
    def prijmi_stav(self, meno: str, stav: dict) -> None:
        if meno in self.zoznam:
            self._stavy[meno] = stav
            self._prekresli(meno)
        self._posli_signaly()                           # poplach po hodine prestáva platiť aj bez udalosti

    async def oznam(self, meno: str, co: str, veta: str | None) -> None:
        """Upozornenie služby alebo jej výpadok. Vždy je jasné, že to hovorí služba, a znie len to, čo správca schválil."""
        popis = (self.zoznam.get(meno) or {}).get("popis")
        if popis is None or co != "upozornenie" and co not in OZNAMY or co == "upozornenie" and veta not in popis["upozornenia"]:
            return
        text = f"{popis['nazov']}: {popis['vety'][veta]}" if co == "upozornenie" else OZNAMY[co].format(nazov=popis["nazov"])
        await self._domov.vybavenie._oznam(text, None)

    # --- čo sa služba smie dozvedieť ------------------------------------------------------------------------------------

    def _signaly(self) -> dict:
        stavy, zapnute = self.hass.states, lambda eid: (s := self.hass.states.get(eid)) is not None and s.state == "on"
        dohlad = stavy.get(DOHLAD)
        return {"budik": any(s.state == "on" and s.entity_id.startswith(ZVONI) for s in stavy.async_all("input_boolean")),
                "ticho": zapnute(TICHO), "poplach": neutiseny_poplach(dohlad and dohlad.attributes, time.time()),
                "rozhovor": any(s.state in ("listening", "processing", "responding") for s in stavy.async_all("assist_satellite"))}

    @callback
    def _zmena_stavu(self, udalost) -> None:
        if self._spojenie and udalost.data["entity_id"].startswith(SLEDOVANE):
            self._posli_signaly()

    @callback
    def _posli_signaly(self) -> None:
        """Len áno a nie, len to, čo si aspoň jedna služba smie pýtať, a len keď sa to zmenilo."""
        dovolene = {s for z in self.zoznam.values() for s in z["signaly"]}
        signaly = {s: ano for s, ano in self._signaly().items() if s in dovolene} if dovolene else {}
        if self._spojenie and signaly != self._poslane:
            self._poslane = signaly
            self._posli({"co": "signaly", "signaly": signaly})

    @callback
    def _posli(self, sprava: dict) -> None:
        self._spojenie[0].send_message(websocket_api.event_message(self._spojenie[1], sprava))

    # --- povel ------------------------------------------------------------------------------------------------------------

    def _smie(self, kontext, co: str, kde: str | None, hlas: bool) -> None:
        """Skript služby nie je entita, Home Assistant sa pri ňom na práva účtu nepýta. Účet, ktorý nie je členom, ho preto
        nespustí. Pri hlase je to inak, hlasová jednotka môže mať vlastný účet. Bez účtu ide automatizácia, ktorú nastavil správca."""
        clenovia, ucet = self._domov.clenovia, kontext.user_id
        cudzi = ucet and not hlas and clenovia.plati() and clenovia.podla_uctu(ucet) is None
        if cudzi or not clenovia.smie_ucet(ucet, co, kde):
            raise zi.Odmietnutie(zi.NESMIE)

    async def povel(self, meno: str, povel: str, polia: dict, kontext, povod: tuple | None = None) -> tuple:
        """(podarilo sa, veta pre človeka). `povod` má povel vetou: odkiaľ prišiel a miestnosť, v ktorej povedať výsledok."""
        d = self._domov
        if d.vybavenie is None or d.clenovia is None or not d._straz_plati():
            raise zi.Odmietnutie(zi.NEPOSUDENE)
        p = self._najdi(meno, povel)
        citlivy = sp.citlivy(p)
        kde = d.vybavenie._kde(f"binary_sensor.{DOMENA}_sluzba_{meno}_{SPOJENIE}")          # izba, do ktorej správca službu zaradil
        self._smie(kontext, "citlive" if citlivy else "ovladat", kde, povod is not None)
        try:
            hodnoty = sp.over_hodnoty(p, polia)
        except sp.ZlaHodnota as e:
            raise zi.Odmietnutie(str(e)) from None
        self._over_dostupnost(meno, povel)
        if citlivy:
            return True, await d.vybavenie._poziadaj(self._ciel(meno, p, hodnoty), *(povod or ("aplikácia", None)))
        return await self._do_sluzby(meno, p, hodnoty)

    def _najdi(self, meno: str, povel: str) -> dict:
        z = self.zoznam.get(meno)
        if z is None or (p := sp.povel(z["popis"], povel)) is None:
            raise zi.Odmietnutie(NEPOZNAM)
        return p

    def _over_dostupnost(self, meno: str, povel: str) -> None:
        stav = self.stav(meno)
        if self._spojenie is None:
            raise zi.Odmietnutie(BEZ_MOZGU)
        if stav is None or not stav["spojena"]:
            raise zi.Odmietnutie(DOVODY["neozyva_sa"])
        if povel not in stav["povely"]:
            raise zi.Odmietnutie(DOVODY["povel"])

    def _ciel(self, meno: str, p: dict, hodnoty: dict) -> zi.Ciel:
        """Človek v telefóne vidí službu, povel aj všetky hodnoty, s ktorými odíde."""
        text = f"{self.zoznam[meno]['popis']['nazov']}, {p['nazov']}" + (f" ({h})" if (h := sp.popis_hodnot(p, hodnoty)) else "")
        eid = "script." + skript(meno, p["meno"])
        return zi.Ciel(zi.SLUZBA, eid, f"{meno}/{p['meno']}", text, "", eid, frozenset(), tuple(hodnoty.items()))

    async def vykonaj(self, ciel: zi.Ciel) -> str:
        """Po potvrdení. Služba sa medzitým mohla zmeniť, preto sa cieľ zostaví znova a musí byť rovnaký."""
        meno, _, povel = ciel.register.partition("/")
        try:
            p, hodnoty = self._najdi(meno, povel), dict(ciel.udaje)
            if ciel != self._ciel(meno, p, sp.over_hodnoty(p, hodnoty)):
                return zi.ZMENA
            self._over_dostupnost(meno, povel)
        except (zi.Odmietnutie, sp.ZlaHodnota) as e:
            return str(e)
        return (await self._do_sluzby(meno, p, hodnoty))[1]

    async def _do_sluzby(self, meno: str, p: dict, hodnoty: dict) -> tuple:
        cislo, odpoved = next(self._cisla), asyncio.get_running_loop().create_future()
        self._odpovede[cislo] = odpoved
        try:
            self._posli({"co": "povel", "cislo": cislo, "sluzba": meno, "povel": p["meno"], "polia": hodnoty})
            m = await asyncio.wait_for(odpoved, CAKAJ)
        except TimeoutError:
            m = {"ok": False, "dovod": "nestihla"}
        finally:
            self._odpovede.pop(cislo, None)
        popis = (self.zoznam.get(meno) or {}).get("popis") or {"nazov": "Služba", "vety": {}}
        veta = popis["vety"].get(m.get("veta") or (p["hotovo"] if m["ok"] else None))
        return m["ok"], f"{popis['nazov']}: {veta}" if veta else HOTOVO if m["ok"] else DOVODY.get(m.get("dovod"), DOVODY["odmietla"])

    @callback
    def odpovedal(self, m: dict) -> None:
        cakajuca = self._odpovede.get(m["cislo"])
        if cakajuca is not None and not cakajuca.done():
            cakajuca.set_result(m)

    # --- skripty a vety -------------------------------------------------------------------------------------------------------

    @callback
    def _zaloz_skripty(self, meno: str) -> None:
        for p in self.zoznam[meno]["popis"]["povely"]:
            nazov = skript(meno, p["meno"])
            self.hass.services.async_register("script", nazov, partial(self._zo_skriptu, meno, p["meno"]),
                                              supports_response=SupportsResponse.OPTIONAL)
            try:                                        # popis polí je len pre obrazovku, hodnoty overuje dom sám
                from homeassistant.helpers.service import async_set_service_schema
                async_set_service_schema(self.hass, "script", nazov, self._popis_skriptu(meno, p))
            except Exception:
                _LOGGER.exception("Popis skriptu služby sa nepodarilo zapísať")

    def _popis_skriptu(self, meno: str, p: dict) -> dict:
        def vyber(f: dict) -> dict:
            return {"cislo": lambda: {"number": {"min": f["od"], "max": f["do"], "mode": "box"}}, "text": lambda: {"text": None},
                    "vyber": lambda: {"select": {"options": f["moznosti"]}}, "ano_nie": lambda: {"boolean": None}}[f["druh"]]()
        return {"name": f"{self.zoznam[meno]['popis']['nazov']}: {p['nazov']}", "description": "Povel pripojenej služby.",
                "fields": {f["meno"]: {"name": f["nazov"], "required": f["povinne"], "selector": vyber(f)} for f in p["polia"]}}

    async def _zo_skriptu(self, meno: str, povel: str, call) -> dict | None:
        try:
            if zastav_pri_plane():                      # písaná veta sa ešte len plánuje, služba nedostane nič
                raise zi.Odmietnutie(LEN_PLAN)
            ok, veta = await self.povel(meno, povel, dict(call.data), call.context)
        except zi.Odmietnutie as e:
            ok, veta = False, str(e)
        if call.return_response:
            return {"ok": ok, "veta": veta}
        if not ok:
            # Človek pri obrazovke chybu uvidí. Automatizácia pokračuje, výpadok služby jej zvyšok nezastaví.
            if call.context.user_id and not call.context.parent_id:
                raise HomeAssistantError(veta)
            _LOGGER.warning("Povel služby %s sa nevykonal: %s", meno, veta)
        return None

    async def _nauc_vety(self, meno: str) -> None:
        """Vety služby pozná hlas aj písaný rozhovor. Každá je presne tá, ktorú správca videl, premenné v nej nie sú."""
        self._vety[meno] = []
        try:
            from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
            for p in self.zoznam[meno]["popis"]["povely"]:
                for v in p["povie"]:
                    nastavenie = await async_validate_trigger_config(self.hass, [{"platform": "conversation", "command": [v["veta"]]}])
                    zabudni = await async_initialize_triggers(self.hass, nastavenie, partial(self._z_vety, meno, p["meno"], v["polia"]),
                                                              DOMENA, "pripojená služba", _LOGGER.log)
                    if zabudni:
                        self._vety[meno].append(zabudni)
        except Exception:
            _LOGGER.exception("Vety pripojenej služby sa nepodarilo naučiť, jej skripty fungujú ďalej")

    async def _z_vety(self, meno: str, povel: str, polia: dict, premenne: dict, _kontext=None):
        from homeassistant.helpers.script import ScriptRunResult
        t = premenne.get("trigger") or {}
        ucet = ZIADATEL.get() or ((t.get("user_input") or {}).get("context") or {}).get("user_id")
        try:
            if zastav_pri_plane():
                raise zi.Odmietnutie(LEN_PLAN)
            povod = self._domov.vybavenie._povod(t.get("device_id"))
            _, veta = await self.povel(meno, povel, polia, Context(user_id=ucet), povod)
        except zi.Odmietnutie as e:
            veta = str(e)
        return ScriptRunResult(conversation_response=veta, service_response=None, variables={})

    # --- pripojenie potvrdí správca ----------------------------------------------------------------------------------------------

    async def ziadost(self, meno: str, veta: str) -> dict:
        clenovia = self._domov.clenovia
        if clenovia is None or not clenovia.plati():
            return {"ok": False, "veta": BEZ_CLENOV}
        try:
            zmena = await clenovia.ziadaj(f"sluzba_{meno}", veta, [c["osoba"] for c in clenovia.spravcovia()], miestna=True)
        except zi.Odmietnutie as e:
            return {"ok": False, "veta": str(e)}
        ok, veta = await zmena.hotovo
        return {"ok": ok, "veta": veta}


# --- príkazy stroja mozog ----------------------------------------------------------------------------------------------------------


def _len_mozog(praca):
    """Služby smie ohlásiť len účet, ktorým je prihlásený stroj mozog."""
    async def prikaz(hass, connection, msg) -> None:
        domov = hass.data[DOMENA]
        if domov.sluzby is None or domov.clenovia is None or connection.user.id != domov.clenovia._mozog[0]:
            connection.send_error(msg["id"], "not_allowed", "Tento príkaz smie poslať len stroj mozog.")
            return
        try:
            von = await praca(domov.sluzby, connection, msg)
        except Exception as e:
            _LOGGER.warning("Požiadavka pripojených služieb sa nepodarila (%s)", type(e).__name__)
            connection.send_error(msg["id"], "unknown_error", "Požiadavka sa nepodarila.")
            return
        connection.send_result(msg["id"], von)
    return prikaz


async def _pripoj(s: Sluzby, connection, msg: dict) -> None:
    await s.pripoj(connection, msg["id"], msg["sluzby"])


async def _stav(s: Sluzby, _connection, msg: dict) -> None:
    s.prijmi_stav(msg["sluzba"], msg["stav"])


async def _odpoved(s: Sluzby, _connection, msg: dict) -> None:
    s.odpovedal(msg)


async def _oznam(s: Sluzby, _connection, msg: dict) -> None:
    await s.oznam(msg["sluzba"], msg["co"], msg.get("veta"))


async def _ziadost(s: Sluzby, _connection, msg: dict) -> dict:
    return await s.ziadost(msg["meno"], msg["veta"])


PRIKAZY = tuple(websocket_api.require_admin(websocket_api.websocket_command(
    {probatio.Required("type"): f"{DOMENA}/{meno}", **polia})(websocket_api.async_response(_len_mozog(praca))))
    for meno, praca, polia in (
        ("sluzby", _pripoj, {probatio.Required("sluzby"): [dict]}),
        ("sluzby_stav", _stav, {probatio.Required("sluzba"): str, probatio.Required("stav"): dict}),
        ("sluzby_odpoved", _odpoved, {
            probatio.Required("cislo"): int, probatio.Required("ok"): bool, probatio.Optional("veta"): str,
            probatio.Optional("dovod"): probatio.Any(str, None)}),
        ("sluzby_oznam", _oznam, {
            probatio.Required("sluzba"): str, probatio.Required("co"): str, probatio.Optional("veta"): str}),
        ("sluzby_ziadost", _ziadost, {probatio.Required("meno"): str, probatio.Required("veta"): str})))
