"""Jedno trvalé spojenie servera aplikácie s Home Assistantom: stavy v pamäti, zmeny hneď, povely cez integráciu redimo_domov.

Beží vo vlastnom vlákne a po výpadku sa pripája samo. Kým spojenie nie je, `spojene` je False a o zariadeniach sa nič netvrdí.
"""
from __future__ import annotations

import itertools
import json
import sys
import threading
import time
from concurrent.futures import Future, TimeoutError as Cakanie
from datetime import datetime

NAKUP = "todo.redimo_domov_nakup_zoznam"              # tu, lebo spojenie používajú aj pripojené služby bez aplikácie

TIK = 20                                        # po toľkých sekundách ticha sa opýta, či Home Assistant ešte žije
PAUZA = 5                                       # medzi pokusmi o spojenie
STAVY_ZNOVA, ZOZNAM_ZNOVA = 300, 600            # čas merania sa mení aj bez zmeny hodnoty, udalosť o tom nechodí
PLAN_ZNOVA = 900                                # predpoveď a kalendár; o novej udalosti Home Assistant nepovie
ODSTUP = 2                                      # po zmene zariadení sa zoznam načíta raz, nie pri každej zvlášť
REGISTRE = ("entity_registry_updated", "device_registry_updated", "area_registry_updated")
SLEDOVANE = ("binary_sensor.", "input_", "sensor.redimo_domov_")            # poplachy, budík a režimy; iné podľa zoznamu
NEZNAME = ("unavailable", "unknown", None)
OTVORENE, ZATVORENE = ("on", "open", "opening"), ("off", "closed")
MLCI = "Dom sa práve neozýva, nič som neurobila. Skúste to, prosím, o chvíľu."
NESTIHOL = "Dom dlho neodpovedal, neviem, ako to dopadlo. Pozrite sa, prosím, na stav na obrazovke."
ODMIETOL = "Home Assistant to odmietol. Povedzte to, prosím, správcovi domácnosti."
STARA = "Integrácia Redimo Domov v Home Assistante aplikáciu nepozná."


class BezSpojenia(Exception):
    """Home Assistant sa neozýva alebo príkaz neprijal; text je pre človeka."""


def ms(cas) -> int:
    try:
        return int(datetime.fromisoformat(cas).timestamp() * 1000)
    except (TypeError, ValueError):
        return 0


class Merania:
    """Kedy sa snímač naposledy naozaj ozval.

    Po reštarte Home Assistant vráti starú hodnotu s dnešným časom. Rovnaká hodnota po výpadku preto nie je nové meranie, kým
    sa snímač neozve znova; mŕtvy snímač si tak nechá starý čas."""

    def __init__(self):
        self._ma: dict = {}                             # entita → (hodnota, čas merania, od kedy sa čas zase berie vážne)

    def kedy(self, eid: str) -> int | None:
        return self._ma.get(eid, (None, None))[1]

    def zapis(self, eid: str, stav: dict, po_vypadku: bool) -> None:
        hodnota = stav.get("state")
        if eid.startswith("climate.") and hodnota not in NEZNAME:
            hodnota = (stav.get("attributes") or {}).get("current_temperature")
        if hodnota in NEZNAME:
            return
        cas = ms(stav.get("last_reported") or stav.get("last_updated"))
        mala, kedy, od = self._ma.get(eid, (None, 0, 0))
        if po_vypadku and hodnota == mala:
            self._ma[eid] = mala, kedy, max(od, cas)
        elif cas > od:
            self._ma[eid] = hodnota, max(kedy, cas), od


class Spojenie(threading.Thread):
    """`pripoj()` vráti otvorený WebSocket so `send`, `recv(timeout)` a `close`. `zmena()` sa volá po každej zmene v dome."""

    def __init__(self, dom, pripoj, token: str, zmena, pauza: float = PAUZA):
        super().__init__(name="home-assistant", daemon=True)
        self.dom, self._pripoj, self._token, self._zmena, self._pauza = dom, pripoj, token, zmena, pauza
        self.merania, self.dovod = Merania(), "ešte nie som spojený"
        self._otvorene: dict = {}                       # entita, ktorej otvorenie sme videli → (odkedy, posledná zmena stavu)
        dom.kedy, dom.od = self.merania.kedy, lambda eid: self._otvorene.get(eid, (None,))[0]
        self._ws, self._cakaju, self._cisla, self._zamok = None, {}, itertools.count(1), threading.Lock()
        self._skonci = threading.Event()

    # --- volania z iných vlákien ------------------------------------------------------------------------

    def zavolaj(self, typ: str, cas: float = 30, **polia):
        """Výsledok príkazu. Čo sa nestihne, o tom sa povie pravda: nevie sa."""
        if not self.dom.spojene:
            raise BezSpojenia(MLCI)
        odpoved = Future()
        self._posli(odpoved.set_result, typ, **polia)
        try:
            m = odpoved.result(cas)
        except Cakanie:
            raise BezSpojenia(NESTIHOL) from None
        if not m.get("success"):
            raise BezSpojenia(m.get("veta") or ODMIETOL)
        return m.get("result")

    def skonci(self) -> None:
        self._skonci.set()
        ws = self._ws
        if ws is not None:
            ws.close()

    def _posli(self, hotovo, typ: str, **polia) -> None:
        with self._zamok:                               # čísla príkazov musia na spojení rásť
            if self._ws is None:
                raise BezSpojenia(MLCI)
            id = next(self._cisla)
            self._cakaju[id] = hotovo
            self._ws.send(json.dumps({"id": id, "type": typ, **polia}))

    # --- čítacie vlákno -----------------------------------------------------------------------------------

    def run(self) -> None:
        povedane = None
        while not self._skonci.is_set():
            try:
                self._cele_spojenie()
            except Exception as e:                      # Home Assistant sa reštartuje, aktualizuje alebo odmietol token
                self.dovod = str(e) if isinstance(e, BezSpojenia) else type(e).__name__
            self._odpoj()
            if self.dovod != povedane and not self._skonci.is_set():
                povedane = self.dovod
                print(f"Aplikácia: nie som spojený s Home Assistantom ({povedane}), skúšam to ďalej.", file=sys.stderr,
                      flush=True)
            self._skonci.wait(self._pauza)

    def _odpoj(self) -> None:
        with self._zamok:
            ws, self._ws = self._ws, None
            cakaju, self._cakaju = self._cakaju, {}
        if ws is not None:
            try:
                ws.close()
            except Exception:                           # zavretie už mŕtveho spojenia
                pass
        self.dom.spojene = False
        for hotovo in cakaju.values():
            try:
                hotovo({"success": False, "veta": NESTIHOL})
            except Exception:                           # odmietnutá odpoveď spojenie končí, a to už skončilo
                pass
        self._zmena()

    def _cele_spojenie(self) -> None:
        ws = self._pripoj()
        self._ws, self._cisla = ws, itertools.count(1)
        json.loads(ws.recv(timeout=TIK))                # auth_required
        ws.send(json.dumps({"type": "auth", "access_token": self._token}))
        if json.loads(ws.recv(timeout=TIK)).get("type") != "auth_ok":
            raise BezSpojenia("token neplatí")
        # Najprv sledovanie zmien, až potom stavy: zmena medzi nimi by sa inak stratila.
        for udalost in ("state_changed", *REGISTRE):
            self._posli(self._musi, "subscribe_events", event_type=udalost)
        self._nove, self._stavy_o, self._zoznam_o, self._plan_o, ticho = True, 0.0, 0.0, None, False
        while not self._skonci.is_set():
            self._naplanovane()
            try:
                m = json.loads(ws.recv(timeout=TIK))
                ticho = False
            except TimeoutError:
                if ticho:
                    raise BezSpojenia("mlčí") from None
                ticho = True
                self._posli(lambda m: None, "ping")
                continue
            if m.get("type") == "event":
                self._udalost(m["event"])
            elif hotovo := self._cakaju.pop(m.get("id"), None):
                hotovo(m)

    def _naplanovane(self) -> None:
        teraz = time.monotonic()
        if teraz >= self._zoznam_o:                     # zoznam je prvý, bez neho sa stavy nemajú ku komu priradiť
            self._zoznam_o = teraz + ZOZNAM_ZNOVA
            self._posli(self._prijmi_zoznam, "redimo_domov/aplikacia")
        if teraz >= self._stavy_o:
            self._stavy_o = teraz + STAVY_ZNOVA
            self._posli(self._prijmi_stavy, "get_states")
        if self._plan_o is not None and teraz >= self._plan_o:
            self._plan_o = teraz + PLAN_ZNOVA
            self._vypytaj_plan()

    def _vypytaj_plan(self) -> None:
        """Predpoveď a rodinné kalendáre, každý zvlášť: ten, ktorý sa nedá prečítať, nevezme so sebou ostatné."""
        for eid in filter(self.dom.stavy.__contains__, {self.dom.pocasie}):
            self._opytaj_sa(self._prijmi_predpoved, eid, "get_forecasts", {"type": "daily"})
        for eid in filter(self.dom.stavy.__contains__, self.dom.kalendare):
            self._opytaj_sa(self._prijmi_udalosti, eid, "get_events", {"duration": {"days": 3}})
        self._vypytaj_nakup()

    def _vypytaj_nakup(self) -> None:
        """Čo na zozname je, Home Assistant medzi stavmi neukazuje, len koľko toho je. Pri každej zmene sa preto opýta."""
        if NAKUP in self.dom.stavy:
            self._opytaj_sa(self._prijmi_nakup, NAKUP, "get_items", {"status": ["needs_action", "completed"]})
        else:
            self.dom.nakup = None

    def _opytaj_sa(self, prijmi, eid: str, sluzba: str, udaje: dict) -> None:
        def hotovo(m: dict) -> None:
            odpoved = ((m.get("result") or {}).get("response") or {}).get(eid) if m.get("success") else None
            prijmi(eid, odpoved)
            self._zmena()
        self._posli(hotovo, "call_service", domain=eid.partition(".")[0], service=sluzba, service_data=udaje,
                    target={"entity_id": eid}, return_response=True)

    def _prijmi_predpoved(self, _eid: str, odpoved: dict | None) -> None:
        self.dom.predpoved = (odpoved or {}).get("forecast") or []

    def _prijmi_udalosti(self, eid: str, odpoved: dict | None) -> None:
        """Kalendár, ktorý sa nepodarilo prečítať, sa neukáže. Starý by tvrdil, že sa odvtedy nič nezmenilo."""
        ostatne = {k: v for k, v in self.dom.udalosti.items() if k != eid}
        self.dom.udalosti = ostatne if odpoved is None else {**ostatne, eid: odpoved.get("events") or []}

    def _prijmi_nakup(self, _eid: str, odpoved: dict | None) -> None:
        self.dom.nakup = None if odpoved is None else [v for v in odpoved.get("items") or [] if v.get("uid")]

    @staticmethod
    def _musi(m: dict) -> None:
        if not m.get("success"):
            raise BezSpojenia("príkaz odmietnutý")

    def _prijmi_zoznam(self, m: dict) -> None:
        if not m.get("success"):
            raise BezSpojenia(STARA)
        if m["result"].get("ok"):                       # strážca práve nevie dom zaradiť, platí doterajší zoznam
            self.dom.zariadenia = m["result"]["zariadenia"]
            self._zmena()
        else:
            self._zoznam_o = time.monotonic() + TIK

    def _prijmi_stavy(self, m: dict) -> None:
        self._musi(m)
        stavy = {s["entity_id"]: s for s in m["result"]}
        for eid, s in stavy.items():
            if eid.startswith(("climate.", "sensor.")):
                self.merania.zapis(eid, s, self._nove)
        for eid, (_, zmena) in list(self._otvorene.items()):    # medzitým sa mohla zavrieť a znova otvoriť
            if (stavy.get(eid) or {}).get("last_changed") != zmena:
                del self._otvorene[eid]
        self.dom.stavy, self._nove = stavy, False
        if self._plan_o is None:                        # až teraz sa vie, ktoré kalendáre dom má
            self._plan_o = 0.0
        if not self.dom.spojene:
            self.dom.spojene, self.dovod = True, None
        self._zmena()

    def _udalost(self, udalost: dict) -> None:
        if udalost.get("event_type") in REGISTRE:
            self._zoznam_o = min(self._zoznam_o, time.monotonic() + ODSTUP)
            return
        eid, novy, stary = (udalost["data"].get(k) for k in ("entity_id", "new_state", "old_state"))
        if novy is None:
            self.dom.stavy.pop(eid, None)
        else:
            self.dom.stavy[eid] = novy
            if eid.startswith(("climate.", "sensor.")):
                self.merania.zapis(eid, novy, stary is None or stary.get("state") in NEZNAME)
        self._zapis_otvorenie(eid, novy, stary)
        if eid == NAKUP:
            self._vypytaj_nakup()
        if eid in self.dom.zariadenia or eid in self.dom.sledovane or eid.startswith(SLEDOVANE):
            self._zmena()

    def _zapis_otvorenie(self, eid: str, novy: dict | None, stary: dict | None) -> None:
        """Čas otvorenia platí, len keď sme videli, ako sa otvorilo. Po výpadku má otvorené okno dnešný čas, hoci je od rána."""
        if not eid.startswith(("binary_sensor.", "cover.")):
            return
        teraz, predtym = ((s or {}).get("state") for s in (novy, stary))
        if teraz not in OTVORENE:
            self._otvorene.pop(eid, None)
        elif predtym in ZATVORENE or eid in self._otvorene:
            zmena = novy.get("last_changed")
            self._otvorene[eid] = zmena if predtym in ZATVORENE else self._otvorene[eid][0], zmena


def webova_zasuvka(adresa: str):
    """Skutočné spojenie z balíka python3-websockets."""
    from websockets.sync.client import connect
    return connect(f"ws://{adresa}/api/websocket", max_size=64 * 1024 * 1024, open_timeout=10, close_timeout=2)
