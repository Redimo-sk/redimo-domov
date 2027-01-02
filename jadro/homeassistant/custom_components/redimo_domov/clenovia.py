"""Členovia domácnosti v Home Assistante: spojenie so strojom mozog, potvrdenie zmeny v telefóne a vynútenie práv.

Práva sú v podpísaných listinách na stroji mozog (docs/CLENOVIA.md). Tu je ich posledná snímka, ktorá platí, aj keď mozog
nebeží. Zmenu podpíše mozog, až keď ju človek potvrdí v upozornení, ktoré prišlo len na jeho telefón. Účet člena potom
v Home Assistante dostane presne to, čo mu dovoľuje členstvo: robia to vlastné oprávnenia Home Assistanta, platia preto aj
pre priame ťuknutie v aplikácii.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import re
import secrets
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from functools import partial

import probatio
from homeassistant.components import websocket_api
from homeassistant.components.logbook import async_log_entry
from homeassistant.components.mobile_app.util import supports_push
from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.issue_registry import IssueSeverity, async_create_issue, async_delete_issue
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import ziadosti as zi
from .vybavenie import MENO, tlacidla_oznamu

_LOGGER = logging.getLogger(__name__)
DOMENA = "redimo_domov"
PLATNOST = 300                                  # sekúnd na potvrdenie zmeny
PLATNOST_POVELU = 120                           # a povelu do iného domu
NAJVIAC = 30                                    # zmien za desať minút, prvé nastavenie rodiny ich má viac
CAKAJ = 30                                      # sekúnd na odpoveď stroja mozog
ODSTUP = 10                                     # po zmene zariadení sa oprávnenia prepočítajú naraz
BEZ_MOZGU = "Stroj mozog neodpovedá, členov teraz zmeniť nejde. Doterajšie práva platia ďalej. Skúste to o chvíľu."
BEZ_TELEFONU = ("Tento človek nemá v aplikácii Home Assistant telefón, na ktorý by žiadosť prišla. Nech sa na ňom prihlási "
                "svojím účtom a povolí upozornenia.")
NEPOTVRDENA = "Nikto to do piatich minút nepotvrdil, nič sa nezmenilo."
ZAMIETNUTA = "Zmena je zamietnutá, nič sa nezmenilo."
VYMENTE_KOD = ("Obnovovací kód domácnosti mohol poznať aj ten, kto už správcom nie je. Vymeňte ho v Home Assistante: Nastavenia, "
               "Zariadenia a služby, Redimo Domov, Nastaviť, Nový obnovovací kód domácnosti.")
CELY, CITAT = "system-users", "system-read-only"        # skupiny, ktoré má Home Assistant sám
VZDY_VIDNO = {"sun", "weather"}
PRIPOMIENKY = "todo.redimo_domov_pamat_pripomienky"     # spoločné pre domácnosť, sú v nich však aj lekári a narodeniny
# Kde ľudia sú a čo robia: aj zóna vymenúva, kto v nej práve je, a telefón hlási adresu, Wi-Fi či spánok.
O_LUDOCH = {"person", "device_tracker", "zone"}
DENNIK = "sensor.redimo_domov_samokontrola"             # čo dom sám urobil a prečo, teda aj kedy boli ľudia preč
OSOBNE_PLATFORMY = {"mobile_app", "person", "device_tracker", "google_travel_time", "waze_travel_time"}
BUDIK = re.compile(r"redimo_domov_budik_[a-z_]+?_([a-z0-9_]+?)(?:_druhy|_treti)?")      # v jednej izbe môžu byť až tri
PLNE = ("ovladat", "vidiet", "kurenie", "kamery", "budik", "citlive")
PRAZDNA = {"dom": None, "clenovia": []}
# Kto práve hovorí alebo píše asistentovi. Strážca podľa toho neukáže zariadenie, ktoré ten človek vidieť nesmie.
ZIADATEL: ContextVar = ContextVar("redimo_domov_ziadatel", default=None)


@dataclass(eq=False)
class Zmena:
    """Čo človek potvrdzuje. `entita` je číslo žiadosti na stroji mozog, `hotovo` dostane (podarilo sa, veta)."""
    entita: str
    text: str
    hotovo: asyncio.Future
    miestna: bool = False                       # listiny sa netýka, stroj mozog ju medzi svojimi žiadosťami nemá


def _teraz() -> str:
    return dt_util.utcnow().isoformat()[:19] + "Z"


def _sekund(cas: str) -> float:
    return (datetime.fromisoformat(cas[:-1]) - datetime.fromisoformat(_teraz()[:-1])).total_seconds()


class Clenovia:
    def __init__(self, hass, vybavenie, dom, nastavenie: zi.Nastavenie):
        self.hass, self._vybavenie, self._dom, self.nastavenie = hass, vybavenie, dom, nastavenie
        self._sklad = Store(hass, 1, DOMENA + "_clenovia")
        self.snimka, self._uplatnene, self._politiky = PRAZDNA, {}, {}
        self._spojenie, self._mozog, self._odpovede, self._cisla = None, (None, None), {}, itertools.count(1)
        self.ziadosti = zi.Ziadosti(hass.loop.time, secrets.token_hex, PLATNOST, NAJVIAC)
        self._zamok, self._natvrdo, self._spajane, self._prepocet = asyncio.Lock(), set(), set(), 0
        self._neposlane: dict = {}                      # žiadosti skupiny, ktoré ešte nemal kto dostať

    async def spusti(self) -> None:
        ulozene = await self._sklad.async_load() or {}
        self.snimka, self._uplatnene = ulozene.get("snimka") or PRAZDNA, ulozene.get("uplatnene") or {}
        self._mozog = tuple(ulozene.get("mozog") or self._mozog)        # po reštarte sa práva uplatnia skôr, než sa ozve
        for udalost in ("entity_registry_updated", "device_registry_updated", "area_registry_updated", "user_added",
                        "user_updated"):
            self.hass.bus.async_listen(udalost, self._zmena_domu)

    # --- práva -------------------------------------------------------------------------------------------

    def plati(self) -> bool:
        """Má domácnosť podpísané členstvo?"""
        return bool(self.snimka["dom"])

    def clenovia(self) -> list:
        return [c for c in self.snimka["clenovia"] if c["stav"] != "zrusene"]

    def podla_cisla(self, osoba: str) -> dict | None:
        return next((c for c in self.snimka["clenovia"] if c["osoba"] == osoba), None)

    def podla_uctu(self, ucet: str | None) -> dict | None:
        """Člen, ktorému účet patrí, aj zrušený. None je neznámy účet, napríklad hlasovej jednotky."""
        jeho = [c for c in self.snimka["clenovia"] if ucet and c["ucet"] == ucet]
        return min(jeho, key=lambda c: c["stav"] == "zrusene", default=None)

    @staticmethod
    def je_platny(c: dict) -> bool:
        return c["stav"] == "plati" and (c["od"] or "") <= _teraz() < (c["do"] or "9")

    def spravcovia(self) -> list:
        return [c for c in self.clenovia() if c["spravca"] and self.je_platny(c)]

    def smie(self, c: dict, co: str, kde: str | None = None) -> bool:
        """Právo vyrátal `clenstvo.smie()` na stroji mozog; tu sa pozrie len miestnosť a či členstvo práve platí."""
        pravo = c["smie"].get(co) if self.je_platny(c) else False
        return pravo is True or isinstance(pravo, list) and kde in pravo

    def smie_ucet(self, ucet: str | None, co: str, kde: str | None = None) -> bool:
        """Neznámy účet tu neobmedzuje nič: rozhoduje o ňom Home Assistant a pri citlivých veciach potvrdenie človekom."""
        c = self.podla_uctu(ucet)
        return c is None or self.smie(c, co, kde)

    def smie_ziadatel(self, eid: str) -> bool:
        """Smie o zariadení vedieť ten, kto práve hovorí s asistentom? Povel naň potom ešte posúdi Home Assistant."""
        if any(o.kalendar == eid for o in self.nastavenie.ludia):
            return False
        c = self.podla_uctu(ZIADATEL.get())
        if c is None or (pristup := self._pristup(c)) in ("spravca", "cely"):
            return True
        return pristup == "cast" and eid in self._politiky.get(c["osoba"], {})

    def potvrdia_citlive(self, z_profilu: set, kde: str | None) -> dict:
        """Kto smie potvrdiť zámok či bránu: správcovia a ľudia určení v profile, ktorým to dovoľuje aj členstvo."""
        von = {}
        for c in self.clenovia():
            if self.smie(c, "citlive", kde) and (c["spravca"] or c["profil"] in z_profilu) and (telefony := self.telefony(c)):
                von[c["osoba"]] = c["ucet"], list(telefony)
        return von

    def telefony(self, c: dict) -> dict:
        """{registrácia: číslo zariadenia} telefónov, na ktorých človek smie potvrdzovať. Kým si dom žiadny nezapamätal,
        všetky, kde je prihlásený svojím účtom."""
        aplikacia = self.hass.data.get("mobile_app") or {}
        if "notify" not in aplikacia or not c["ucet"]:
            return {}
        return {w: cislo for w, cislo in self._zariadenia(c["ucet"]).items()
                if supports_push(self.hass, w) and (not c["telefony"] or cislo in c["telefony"])}

    def _zariadenia(self, ucet: str) -> dict:
        zaznamy = (self.hass.data.get("mobile_app") or {}).get("config_entries") or {}
        return {w: z.data["device_id"] for w, z in zaznamy.items() if z.data.get("user_id") == ucet and z.data.get("device_id")}

    # --- spojenie so strojom mozog ---------------------------------------------------------------------------

    def spojeny(self) -> bool:
        return self._spojenie is not None

    @callback
    def pripoj(self, spojenie, cislo: int, snimka: dict) -> None:
        """Mozog sa pripája sám. Nové spojenie nahradí staré, napríklad po reštarte mozgu."""
        self._spojenie, self._spajane = (spojenie, cislo), set()
        self._mozog = spojenie.user.id, spojenie.refresh_token_id
        spojenie.subscriptions[cislo] = partial(self._odpoj, spojenie)
        self.prijmi_snimku(snimka)

    @callback
    def _odpoj(self, spojenie) -> None:
        if self._spojenie and self._spojenie[0] is spojenie:
            self._spojenie = None
            for _, cakajuca in self._odpovede.values():
                cakajuca.done() or cakajuca.set_result({"ok": False, "text": BEZ_MOZGU})

    def je_mozog(self, spojenie) -> bool:
        return self._spojenie is not None and self._spojenie[0] is spojenie

    async def zavolaj(self, co: str, **polia) -> dict:
        """Otázka stroju mozog. Odmietnutie je veta pre človeka."""
        if self._spojenie is None:
            raise zi.Odmietnutie(BEZ_MOZGU)
        cislo, odpoved = next(self._cisla), asyncio.get_running_loop().create_future()
        self._odpovede[cislo] = co, odpoved
        try:
            self._spojenie[0].send_message(websocket_api.event_message(self._spojenie[1], {"cislo": cislo, "co": co, **polia}))
            m = await asyncio.wait_for(odpoved, CAKAJ)
        except TimeoutError:
            raise zi.Odmietnutie(BEZ_MOZGU) from None
        finally:
            self._odpovede.pop(cislo, None)
        if not m["ok"]:
            raise zi.Odmietnutie(m["text"])
        return m["udaje"]

    @callback
    def odpovedal(self, m: dict) -> None:
        co, cakajuca = self._odpovede.get(m["cislo"], (None, None))
        if m.get("snimka"):
            self.prijmi_snimku(m["snimka"], potvrdena=co == "potvrd")
        if cakajuca is not None and not cakajuca.done():
            cakajuca.set_result(m)

    @callback
    def prijmi_snimku(self, snimka: dict, potvrdena: bool = False) -> None:
        """`potvrdena` je zmena, ktorú práve potvrdil človek. Len tá smie účtu vziať správcu Home Assistanta."""
        if potvrdena:
            pred = {c["osoba"]: c for c in self.snimka["clenovia"]}
            self._natvrdo |= {c["osoba"] for c in snimka["clenovia"] if pred.get(c["osoba"]) != c}
        self.snimka = snimka
        self._uloz()
        self.hass.async_create_task(self.uplatni())

    def _uloz(self) -> None:
        self._sklad.async_delay_save(
            lambda: {"snimka": self.snimka, "uplatnene": self._uplatnene, "mozog": list(self._mozog)}, 1)

    async def _spoj_ucty(self) -> None:
        """Prvé prepojenie podľa profilu a znova, len keď účet v Home Assistante zanikol, napríklad po výmene počítača."""
        for c in self.clenovia():
            zanikol = bool(c["ucet"]) and await self.hass.auth.async_get_user(c["ucet"]) is None
            if c["ucet"] and not zanikol or self._spojenie is None:
                continue
            ucet = self._ucet_z_profilu(c)
            if ucet and (c["osoba"], ucet) not in self._spajane:        # odmietnuté sa neopakuje dokola
                self._spajane.add((c["osoba"], ucet))
                try:
                    await self.zavolaj("spoj", osoba=c["osoba"], ucet=ucet, zanikol=zanikol)
                except zi.Odmietnutie as e:
                    _LOGGER.warning("Účet sa nepodarilo priradiť členovi: %s", e)

    def _ucet_z_profilu(self, c: dict) -> str | None:
        """Osoba z Home Assistanta podľa entity z profilu, inak podľa mena. Účet je ten, ktorý k nej priradil človek."""
        osoby = self.hass.states.async_all("person")
        entita = next((o.entita for o in self.nastavenie.ludia if c["profil"] and o.id == c["profil"]), "")
        jeho = ([s for s in osoby if entita and entita in (s.entity_id, *(s.attributes.get("device_trackers") or ()))]
                or [s for s in osoby if s.name.strip().lower() == c["meno"].strip().lower()])
        ucty = {s.attributes.get("user_id") for s in jeho} - {None}
        return ucty.pop() if len(ucty) == 1 else None

    # --- žiadosť o potvrdenie ------------------------------------------------------------------------------------

    async def ziadaj(self, id: str, veta: str, osoby: list, miestna: bool = False, sekund: int | None = None) -> Zmena:
        """Pošle žiadosť na telefóny práve týchto ľudí. Každý telefón má vlastné tajné tlačidlá, iný ich nepozná. `sekund` má
        povel do iného domu, ktorý čaká kratšie než zmena v domácnosti."""
        komu = {c["osoba"]: (c, t) for o in osoby if (c := self.podla_cisla(o)) and self.je_platny(c) and (t := self.telefony(c))}
        if not komu or self._vybavenie() is None:
            raise zi.Odmietnutie(BEZ_TELEFONU)
        zmena = Zmena(id, veta, asyncio.get_running_loop().create_future(), miestna)
        z = self.ziadosti.prijmi(zmena, "Home Assistant", None)
        plati = PLATNOST if sekund is None else max(1, min(sekund, PLATNOST_POVELU))
        z.do -= PLATNOST - plati
        dokedy, nadpis = (("5 minút", "Potvrďte zmenu v domácnosti") if sekund is None else
                          ("najviac 2 minúty", "Potvrďte povel do iného domu"))
        ulohy = []
        for osoba, (c, telefony) in komu.items():
            text = f"{veta} Platí {dokedy}. Ak ste o to nežiadali, zamietnite to."
            if not c["telefony"]:
                text += " Toto zariadenie si dom zapamätá ako váš telefón na potvrdzovanie, nepotvrdzujte na spoločnom tablete."
            for telefon, cislo in telefony.items():
                znacky = self.ziadosti.pridaj_osobu(z, (osoba, cislo), c["ucet"])
                z.telefony.append(telefon)
                ulohy.append(self._vybavenie()._posli(telefon, text, nadpis, tlacidla_oznamu(z, znacky, plati)))
        async_call_later(self.hass, plati, partial(self._vyprsala, z))
        if not any(await asyncio.gather(*ulohy)) and self.ziadosti.ukonci(z):
            await self._zrus(zmena)
            raise zi.Odmietnutie("Žiadosť sa do telefónu nepodarilo poslať. Skontrolujte jeho internet a upozornenia a skúste to "
                                 "znova.")
        return zmena

    @callback
    def _vyprsala(self, z: zi.Ziadost, _cas=None) -> None:
        if self.ziadosti.odober(z):
            self._vybavenie()._zmaz_oznamy(z)
            self._uzavri(z.ciel, False, NEPOTVRDENA)
            self.hass.async_create_task(self._zrus(z.ciel))

    async def _zrus(self, zmena: Zmena, zamietnuta: bool = False) -> None:
        if zmena.miestna:
            return
        try:
            await self.zavolaj("zrus", id=zmena.entita, zamietnuta=zamietnuta)
        except zi.Odmietnutie:
            pass                                        # návrh na stroji mozog vyprší aj sám

    @staticmethod
    def _uzavri(zmena: Zmena, ano: bool, veta: str) -> None:
        if not zmena.hotovo.done():
            zmena.hotovo.set_result((ano, veta))

    async def odpoved_z_telefonu(self, znacka: str, ucet: str | None) -> bool:
        """Tlačidlo z upozornenia. False, keď značka nepatrí žiadnej čakajúcej zmene."""
        najdene = self.ziadosti.podla_znacky(znacka, ucet)
        if najdene is None:
            return False
        z, (osoba, telefon), ano = najdene
        c, pouzivatel = self.podla_cisla(osoba), await self.hass.auth.async_get_user(ucet)
        if (pouzivatel is None or not pouzivatel.is_active or c is None or c["ucet"] != ucet or not self.je_platny(c)
                or telefon not in self.telefony(c).values()):
            _LOGGER.warning("Potvrdenie prišlo z účtu alebo telefónu, ktorý už potvrdzovať nesmie")
            return True
        if not self.ziadosti.ukonci(z):
            return True
        self._vybavenie()._zmaz_oznamy(z)
        if not ano:
            await self._zrus(z.ciel, True)
            self._uzavri(z.ciel, False, ZAMIETNUTA)
            return True
        try:
            udaje = {} if z.ciel.miestna else await self.zavolaj("potvrd", id=z.ciel.entita, osoba=osoba, telefon=telefon)
        except zi.Odmietnutie as e:
            await self._napis([c], f"Nič sa nezmenilo. {e}")
            self._uzavri(z.ciel, False, str(e))
            return True
        self._uzavri(z.ciel, True, z.ciel.text)
        async_log_entry(self.hass, MENO, f"{z.ciel.text} Potvrdenie: {c['meno']}.", DOMENA)
        await self._napis([c], udaje.get("veta") or f"Hotovo. {z.ciel.text}")
        if udaje.get("veta"):                           # povel do iného domu: rozhodne on a jeho správcom to povie sám
            return True
        # O každej zmene vedia všetci správcovia, aby zneužitý telefón jedného z nich neostal bez povšimnutia.
        await self._napis([s for s in self.spravcovia() if s["osoba"] != osoba], f"{z.ciel.text} Potvrdenie: {c['meno']}.")
        if self.snimka["treba_novy_kod"]:
            await self._napis([s for s in self.spravcovia() if s["zakladatel"]], VYMENTE_KOD)
        for dalsia in udaje.get("dalsie") or ():
            await self.skus_ziadat(**dalsia)
        return True

    async def skus_ziadat(self, id: str, veta: str, osoby: list, sekund: int | None = None) -> None:
        """Žiadosť, ktorú nezačal formulár: nový správca má prijať správu, do skupiny sa hlási dom, dom má nový počítač."""
        try:
            await self.ziadaj(id, veta, osoby, sekund=sekund)
        except zi.Odmietnutie as e:
            self._neposlane[id] = veta, osoby
            _LOGGER.warning("Žiadosť o potvrdenie sa zatiaľ neposlala: %s", e)

    async def _posli_neposlane(self) -> None:
        """Na novom počítači sa správca prihlási v aplikácii až potom, keď naňho žiadosť čaká."""
        neposlane, self._neposlane = self._neposlane, {}
        cakaju = {z["id"] for z in self.snimka.get("cakaju") or ()}
        for id, (veta, osoby) in neposlane.items():
            if id in cakaju:
                await self.skus_ziadat(id, veta, osoby)

    async def _napis(self, komu: list, text: str) -> None:
        for c in komu:
            for telefon in self.telefony(c):
                await self._vybavenie()._posli(telefon, text, MENO)

    # --- vynútenie v Home Assistante --------------------------------------------------------------------------------

    @callback
    def _zmena_domu(self, udalost) -> None:
        if self.plati():
            self._prepocet += 1
            async_call_later(self.hass, ODSTUP, partial(self._prepocitaj, self._prepocet))

    @callback
    def _prepocitaj(self, cislo: int, _cas=None) -> None:
        if cislo == self._prepocet:                     # ozvala sa posledná zmena, staršie už netreba
            self.hass.async_create_task(self.uplatni())

    def _pristup(self, c: dict) -> str:
        if c["stav"] == "plati" and (c["od"] or "") > _teraz():
            return "caka"
        if not self.je_platny(c):
            return "ziadny"
        if c["spravca"]:
            return "spravca"
        if any(o.kalendar for o in self.nastavenie.ludia):
            return "cast"       # osobný kalendár dostane iba potvrdený telefón
        # Skupina s celým prístupom vidí aj ľudí, preto do nej nepatrí hosť, ani keď má jednotlivo pridané všetky práva.
        return "cely" if all(c["smie"].get(p) is True for p in (*PLNE, "ludia")) else "cast"

    async def uplatni(self) -> None:
        """Každý účet člena dostane len to, čo mu dovoľuje členstvo. Volá sa po zmene, po štarte a na konci platnosti."""
        if not self.plati():
            return
        async with self._zamok:
            ostali = []
            for c in list(self.snimka["clenovia"]):
                ucet = await self.hass.auth.async_get_user(c["ucet"]) if c["ucet"] else None
                if ucet is not None:
                    try:
                        await self._uplatni_clena(c, ucet, ostali)
                    except Exception:                   # chyba pri jednom účte nenechá ostatných s právami, ktoré už nemajú
                        _LOGGER.exception("Oprávnenia účtu sa nepodarilo nastaviť")
                        ostali.append(c["meno"])
            self._uloz()
            self._oprava("ucet_ostal", ostali)
            self._oprava("spravca_navyse", await self.spravcovia_navyse())
            self._oprava("novy_kod", [c["meno"] for c in self.clenovia() if c["zakladatel"] and self.snimka["treba_novy_kod"]])
            self._naplanuj()
        await self._spoj_ucty()
        await self._posli_neposlane()

    async def _uplatni_clena(self, c: dict, ucet, ostali: list) -> None:
        osoba, pristup = c["osoba"], self._pristup(c)
        politika = self._politika(c) if pristup in ("cast", "caka") else {}
        nova, self._politiky[osoba] = self._politiky.get(osoba) != politika, politika
        odtlacok = [pristup, c["ucet"], c.get("smie") if pristup == "cast" else None]
        pred = self._uplatnene.get(osoba) or {}
        ine_prava = bool(pred) and pred["prava"] != odtlacok
        # Komu správca správu práve ponúkol, tomu sa v Home Assistante nevezme, kým ju neprijme.
        znizit = (ine_prava or osoba in self._natvrdo) and c.get("uloha") != "vlastnik"
        if pred.get("telefony") and not c.get("telefony") or pred and pred["prava"][1] != c["ucet"]:
            await self._zabudni(pred["prava"][1], c, ucet)
        if pristup == "ziadny":
            await self._zatvor(c, ucet, ostali)
        elif pristup == "spravca":
            if not ucet.is_active:
                await self.hass.auth.async_update_user(ucet, is_active=True)
        elif not ucet.is_admin or znizit:               # inak ostane správcom navyše a povie to upozornenie
            # Nový člen sa znova prihlasovať nemusí, oprávnenia platia hneď aj v otvorenej aplikácii. Správcovi HA by v nej ostalo
            # sledovanie všetkého, čo si otvoril skôr.
            odhlasit = ine_prava or ucet.is_admin
            skupina = CELY if pristup == "cely" else self._vlastna_skupina(c, politika)
            if nova or not ucet.is_active or [g.id for g in ucet.groups] != [skupina]:
                await self.hass.auth.async_update_user(ucet, group_ids=[skupina], is_active=None if ucet.is_active else True)
            if odhlasit:
                self._odhlas(ucet)
            if ucet.is_owner:
                ostali.append(c["meno"])
        self._natvrdo.discard(osoba)
        self._uplatnene[osoba] = {"prava": odtlacok, "telefony": c.get("telefony") or []}

    async def _zabudni(self, stary: str, c: dict, ucet) -> None:
        """Telefón je stratený alebo má človek iný účet: staré prihlásenia aj registrácie telefónov hneď skončia."""
        self._odhlas(ucet)
        await self._zahod_telefony(ucet.id)
        if stary != ucet.id and self.podla_uctu(stary) is None and (byvaly := await self.hass.auth.async_get_user(stary)):
            await self._zatvor({**c, "stav": "zrusene"}, byvaly, [])

    def _vlastna_skupina(self, c: dict, zariadenia: dict) -> str:
        """Home Assistant vlastné skupiny s oprávneniami uloží aj vynucuje, len ich nemá kde založiť. Keby sa to v novej
        verzii zmenilo, člen dostane skupinu len na čítanie."""
        try:
            from homeassistant.auth.models import Group
            cislo = f"{DOMENA}_{c['osoba']}"
            politika = {"entities": {"entity_ids": zariadenia}}
            self.hass.auth._store._groups[cislo] = Group(name=f"{MENO}: {c['meno']}", policy=politika, id=cislo)
            self._oprava("ciastocne", [])
            return cislo
        except Exception:
            _LOGGER.exception("Vlastné oprávnenia sa nedajú založiť, člen dostane len čítanie")
            self._oprava("ciastocne", [c["meno"]])
            return CITAT

    def _politika(self, c: dict) -> dict:
        """Zariadenia, ktoré člen smie vidieť, a z nich tie, ktoré smie ovládať. Nové neuvidí, kým sa zoznam neprepočíta."""
        dom, von = self._dom(), {}
        osobne = {e.get("device_id") for e in dom.entity.values() if e.get("platform") in OSOBNE_PLATFORMY} - {None}
        for eid in {*dom.entity, *dom.atributy}:
            if any(o.kalendar == eid for o in self.nastavenie.ludia):
                continue
            domena, _, nazov = eid.partition(".")
            oblast = next(iter(dom._miesta(eid)["area_id"]), None) if eid in dom.entity else None
            kde, druhy = (self.nastavenie.miestnosti.get(oblast) or {}).get("id"), dom.druhy.get(eid) or {}
            e = dom.entity.get(eid, {})
            if domena in O_LUDOCH or eid == DENNIK or e.get("platform") in OSOBNE_PLATFORMY or e.get("device_id") in osobne:
                cita, ovlada = self.smie(c, "vidiet") and c["smie"]["ludia"], False
            elif budik := BUDIK.fullmatch(nazov):       # budík patrí k miestnosti, v ktorej zvoní
                cita = ovlada = self.smie(c, "budik") and (self.smie(c, "ovladat") or budik[1] in (c["miestnosti"] or ()))
            elif "kamery" in druhy or domena == "image":            # posledná snímka kamery alebo kód QR k Wi-Fi
                cita = ovlada = self.smie(c, "kamery", kde)
            elif eid == PRIPOMIENKY:                    # ako zapamätané vety: len pre toho, kto smie ovládať celý dom
                cita = ovlada = self.smie(c, "ovladat")
            else:
                cita = self.smie(c, "vidiet", kde) or domena in VZDY_VIDNO
                # V izbe je kalendár pre toho, kto v nej býva. Hosť v nej je len na návšteve.
                if domena == "calendar" and (not c["miestnosti"] or c["uloha"] == "host"):
                    cita = cita and c["smie"]["ludia"]
                ovlada = self.smie(c, "citlive" if druhy else "kurenie" if domena == "climate" else "ovladat", kde)
            if cita:
                von[eid] = {"read": True, **({"control": True} if ovlada else {})}
        return von

    def _odhlas(self, ucet) -> None:
        """Skončí všetky prihlásenia účtu aj s otvorenými obrazovkami. Prihlásenie stroja mozog ostane, inak by dom stíchol."""
        for token in list(ucet.refresh_tokens.values()):
            if token.id != self._mozog[1]:
                self.hass.auth.async_remove_refresh_token(token)

    async def _zahod_telefony(self, ucet: str) -> None:
        """Registrácia telefónu prijíma povely aj bez prihlásenia, preto musí skončiť tiež."""
        for zaznam in list(self.hass.config_entries.async_entries("mobile_app")):
            if zaznam.data.get("user_id") == ucet:
                await self.hass.config_entries.async_remove(zaznam.entry_id)

    async def _zatvor(self, c: dict, ucet, ostali: list) -> None:
        self._odhlas(ucet)
        await self._zahod_telefony(ucet.id)
        if ucet.is_owner or ucet.id == self._mozog[0]:
            ostali.append(c["meno"])                    # účet vlastníka Home Assistanta ani stroja mozog sa vypnúť nedá
        elif ucet.is_active or c["stav"] != "pozastavene" and ucet.groups:
            skupiny = None if c["stav"] == "pozastavene" else []        # pozastavenému ostanú, keď sa vráti
            await self.hass.auth.async_update_user(ucet, is_active=False if ucet.is_active else None, group_ids=skupiny)

    def _naplanuj(self) -> None:
        """Najbližší začiatok alebo koniec členstva. Právo sa vtedy zmení samo, účet treba zatvoriť."""
        hranice = [s for c in self.clenovia() if c["stav"] == "plati" for kedy in (c["od"], c["do"]) if kedy
                   and (s := _sekund(kedy)) > 0]
        if hranice:
            self._prepocet += 1
            async_call_later(self.hass, min(hranice) + 1, partial(self._prepocitaj, self._prepocet))

    async def spravcovia_navyse(self) -> list:
        """Mená účtov, ktoré sú v Home Assistante správcom, hoci v domácnosti správcami nie sú."""
        if not self.plati():
            return []
        dobre = {c["ucet"] for c in self.spravcovia()} | {self._mozog[0]}
        return sorted({u.name or "účet bez mena" for u in await self.hass.auth.async_get_users()
                       if u.is_admin and u.is_active and not u.system_generated and u.id not in dobre})

    def _oprava(self, co: str, mena: list) -> None:
        if mena:
            async_create_issue(self.hass, DOMENA, co, is_fixable=False, severity=IssueSeverity.WARNING, translation_key=co,
                               translation_placeholders={"mena": ", ".join(sorted(set(mena)))})
        else:
            async_delete_issue(self.hass, DOMENA, co)

    async def stav(self) -> dict:
        """Pre kontrolu na stroji mozog a pre skúšku."""
        zakladatel = next((c for c in self.clenovia() if c["zakladatel"]), None)
        return {"zalozena": self.plati(), "spojeny": self.spojeny(), "clenov": len(self.clenovia()),
                "ucet": bool(zakladatel and zakladatel["ucet"]),
                "potvrdi": bool(zakladatel and self.telefony(zakladatel)), "spravcovia_navyse": await self.spravcovia_navyse()}


# --- príkazy stroja mozog -----------------------------------------------------------------------------------------------


def _clenovia(hass) -> Clenovia | None:
    return getattr(hass.data.get(DOMENA), "clenovia", None)


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): f"{DOMENA}/clenovia", probatio.Required("snimka"): dict})
@callback
def _ws_pripoj(hass, connection, msg) -> None:
    connection.send_result(msg["id"])
    _clenovia(hass).pripoj(connection, msg["id"], msg["snimka"])


def _len_mozog(praca):
    """Ostatné príkazy prijíma len to spojenie, ktoré sa ohlásilo ako mozog."""
    @callback
    def prikaz(hass, connection, msg) -> None:
        if not _clenovia(hass).je_mozog(connection):
            connection.send_error(msg["id"], "not_allowed", "Tento príkaz smie poslať len stroj mozog.")
            return
        connection.send_result(msg["id"])
        praca(_clenovia(hass), msg)
    return prikaz


_ws_odpoved = websocket_api.require_admin(websocket_api.websocket_command({
    probatio.Required("type"): f"{DOMENA}/clenovia_odpoved", probatio.Required("cislo"): int, probatio.Required("ok"): bool,
    probatio.Optional("udaje"): dict, probatio.Optional("text"): str,
    probatio.Optional("snimka"): probatio.Any(dict, None)})(_len_mozog(lambda c, m: c.odpovedal(m))))
_ws_zmena = websocket_api.require_admin(websocket_api.websocket_command({
    probatio.Required("type"): f"{DOMENA}/clenovia_zmena", probatio.Required("snimka"): dict})(
    _len_mozog(lambda c, m: c.prijmi_snimku(m["snimka"]))))
_ws_ziadost = websocket_api.require_admin(websocket_api.websocket_command({
    probatio.Required("type"): f"{DOMENA}/clenovia_ziadost", probatio.Required("ziadost"): str, probatio.Required("veta"): str,
    probatio.Required("osoby"): [str], probatio.Optional("sekund"): int})(
    _len_mozog(lambda c, m: c.hass.async_create_task(c.skus_ziadat(m["ziadost"], m["veta"], m["osoby"], m.get("sekund"))))))
PRIKAZY = (_ws_pripoj, _ws_odpoved, _ws_zmena, _ws_ziadost)
