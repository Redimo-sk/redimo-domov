#!/usr/bin/env python3
"""Čo vám dom robí zle: dom si sám počíta, čím ľudí trápi (docs/SIET.md, Čo zlepšiť ako prvé).

Meria sa dom, nie ľudia. V súbore ostáva len deň, druh trápenia, modul a počet, najviac tridsať dní. Kto, kde, kedy cez deň
a čo povedal, sa neukladá: to, čo na rozpoznanie treba, je pár minút v pamäti a potom zmizne.

  Meranie                 z udalostí spozná osem druhov trápenia
  Ulozisko                počty, značky človeka a vypínač v jedinom súbore
  zoznam, sprava          krátky zoznam pre človeka a hlásenie do siete
  Prekladac               z udalostí Home Assistanta urobí udalosti pre Meranie

  kardea_pohodlie.py zoznam | hneva <číslo> | nevadi <číslo> | vypni | zapni | sprava | sluzba

Do siete sám nič neposiela. `sprava` len ukáže, čo by odišlo, a bez súhlasu, ktorý o tomto hovorí, neukáže nič.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import sys
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

ETC = Path("/etc/kardea")
SUBOR = Path("/var/lib/kardea/pohodlie.json")
SUHLAS = Path("/etc/redimo-domov/siet/suhlas.json")
SUHLAS_VERZIA = 3           # od tejto obrazovky súhlasu sa hovorí aj o trápeniach; starší súhlas ich nepokrýva

OPAKOVANIE = 60             # sekúnd, v ktorých je rovnaký povel opakovaním
VRATENIE = (3, 600)         # skorší návrat je ozvena zariadenia, neskorší už iné rozhodnutie
DLHO = 8                    # sekúnd čakania na odpoveď
HNED = 10                   # sekúnd od upozornenia po jeho zavretie
UPOZORNENI_DENNE = 10
VYPADKOV_DENNE = 3
ZELANIE_DNI = 3
DRZI_DNI = 30
MAX_POCET = 999             # pokazené zariadenie nesmie nafúknuť súbor ani číslo
MAX_PAMAT = 500             # rozrobených vecí v pamäti
DNI_NAJMENEJ, DNI_NAJVIAC = 3, 7
POSIELA_SA_PO = 7           # uzávierok
MAX_POLOZIEK = 8
PASMA = ((2, "raz či dva razy za deň"), (5, "niekoľkokrát za deň"), (10, "často, aj desaťkrát za deň"),
         (MAX_POCET, "veľmi často, viac než desaťkrát za deň"))
VERZIA_RE = re.compile(r"20[0-9]{2}\.[0-9]{1,2}\.[0-9]{1,3}")

DRUHY = {
    "opakovany_povel": "povel bolo treba do minúty zopakovať",
    "vratene_clovekom": "dom niečo sám urobil a niekto to musel hneď vrátiť",
    "nerozumie": "dom nerozumel, čo sa mu hovorí",
    "nesplnene_zelanie": "želanie čaká na splnenie viac ako tri dni",
    "dlha_odpoved": "na odpoveď sa dlho čakalo",
    "otravne_upozornenie": "upozornení je priveľa alebo prichádzajú zbytočne",
    "priznany_neuspech": "dom priznal, že sa mu niečo nepodarilo",
    "neozyva_sa": "zariadenie sa opakovane neozýva",
}
# Len moduly, ktoré má každý dom rovnaké. Meno vlastného doplnku by mohlo dom prezradiť, preto sa ráta pod „dom“.
MODULY = {
    "hlas": "Hlas", "svetla": "Svetlá", "hudba": "Hudba", "budik": "Budík", "rano-vecer": "Ráno a večer", "kurenie": "Kúrenie",
    "portal": "Portál", "pamat": "Pamäť", "kamery": "Kamery", "tv": "Televízor", "zavlaha": "Závlaha", "agenti": "Agenti",
    "kanal": "Podpora", "odchod": "Odchod z domu", "dohlad": "Dohľad", "siet": "Sieť domácností",
    "samokontrola": "Samokontrola", "dom": "Dom",
    "nakup": "Nákupný zoznam", "casovac": "Minútky", "spotrebice": "Spotrebiče", "vzduch": "Vzduch",
    "otazky": "Otázky", "pritomnost": "Kto je doma podľa siete", "ucenie": "Učenie z viet",
    "prosba": "Prosba o pomoc", "pocasie": "Počasie",
    "odkazy": "Odkazy", "filmy": "Filmy",
}


class ChybaPohodlia(Exception):
    """Veta pre človeka: čo sa stalo a čo má urobiť."""


def modul(meno: str) -> str:
    meno = meno.replace("_", "-")
    return meno if meno in MODULY else "dom"


# --- meranie -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Udalost:
    """co: povel, zmena, nerozumie, odpoved, upozornenie, zavrete, neuspech, neozyva, pouzitie. `vec` a `hodnota` ostanú len v
    pamäti."""
    cas: float                  # sekundy
    co: str
    modul: str = "dom"
    vec: str = ""
    hodnota: object = None      # povel, nový stav, sekundy čakania
    bolo: object = None         # pri zmene predošlý stav
    clovek: bool = False


class Meranie:
    """`hlas(druh, modul, cas)` sa zavolá pri každom trápení, `pouzil(cas)` pri každom použití domu človekom."""

    def __init__(self, hlas, pouzil=lambda cas: None):
        self._hlas, self._pouzil = hlas, pouzil
        self._povely: dict = {}         # (vec, povel) → (čas, či je táto séria už zarátaná)
        self._dom: dict = {}            # vec → (čas, čo bolo pred zásahom domu, čo dom nastavil)
        self._upozornenia: dict = {}    # id → čas
        self._denne = defaultdict(int)  # (deň, co, vec) → počet

    def prijmi(self, u: Udalost) -> None:
        if u.clovek and u.co != "zmena":        # stav sa zmení aj sám, dovolenka by potom vyzerala ako bežný deň
            self._pouzil(u.cas)
        spracuj = getattr(self, f"_{u.co}", None)
        if spracuj is None:
            raise ValueError(f"neznáma udalosť {u.co}")
        spracuj(u)
        for pamat in (self._povely, self._dom, self._upozornenia, self._denne):
            while len(pamat) > MAX_PAMAT:
                del pamat[next(iter(pamat))]

    def _zarataj(self, u: Udalost, druh: str) -> None:
        self._hlas(druh, u.modul, u.cas)

    def _kolkykrat(self, u: Udalost) -> int:
        kluc = (date.fromtimestamp(u.cas), u.co, u.vec if u.co == "neozyva" else "")
        self._denne[kluc] += 1
        return self._denne[kluc]

    def _povel(self, u: Udalost) -> None:
        kluc = (u.vec, repr(u.hodnota))
        cas, zaratane = self._povely.pop(kluc, (None, False))
        znova = cas is not None and 0 <= u.cas - cas <= OPAKOVANIE
        self._povely[kluc] = u.cas, znova       # päť rovnakých povelov za sebou je jedno trápenie
        if znova and not zaratane:
            self._zarataj(u, "opakovany_povel")

    def _zmena(self, u: Udalost) -> None:
        dom = self._dom.pop(u.vec, None)
        if not u.clovek:
            if u.hodnota != u.bolo:
                self._dom[u.vec] = u.cas, u.bolo, u.hodnota
        elif dom is not None:
            cas, bolo, nastavil = dom
            if u.hodnota == nastavil:           # potvrdenie toho istého stavu, zásah domu platí ďalej
                self._dom[u.vec] = dom
            elif u.hodnota == bolo and VRATENIE[0] <= u.cas - cas <= VRATENIE[1]:
                self._zarataj(u, "vratene_clovekom")

    def _nerozumie(self, u: Udalost) -> None:
        self._zarataj(u, "nerozumie")

    def _neuspech(self, u: Udalost) -> None:
        self._zarataj(u, "priznany_neuspech")

    def _odpoved(self, u: Udalost) -> None:
        if u.hodnota > DLHO:
            self._zarataj(u, "dlha_odpoved")

    def _upozornenie(self, u: Udalost) -> None:
        self._upozornenia[u.vec] = u.cas
        if self._kolkykrat(u) > UPOZORNENI_DENNE:
            self._zarataj(u, "otravne_upozornenie")

    def _zavrete(self, u: Udalost) -> None:
        cas = self._upozornenia.pop(u.vec, None)
        if cas is not None and u.clovek and 0 <= u.cas - cas <= HNED:
            self._zarataj(u, "otravne_upozornenie")

    def _neozyva(self, u: Udalost) -> None:
        if self._kolkykrat(u) >= VYPADKOV_DENNE:
            self._zarataj(u, "neozyva_sa")

    def _pouzitie(self, u: Udalost) -> None:
        """Človek dom použil a nič sa nestalo zle. Bez toho by sa nevedelo, že deň sa ráta."""


# --- súbor ----------------------------------------------------------------------------------------------------------


def prazdny() -> dict:
    return {"v": 1, "zapnute": True, "dni": {}, "znacky": {}, "zelania": {}}


class Ulozisko:
    """Jediný súbor. Píše doň služba aj príkaz človeka, preto sa každá zmena robí pod zámkom nad čerstvým obsahom."""

    def __init__(self, cesta: Path = SUBOR):
        self.cesta = Path(cesta)

    def citaj(self) -> dict:
        try:
            s = json.loads(self.cesta.read_text(encoding="utf-8"))
            if set(s) == set(prazdny()) and s["v"] == 1:
                return s
        except FileNotFoundError:
            return prazdny()
        except (ValueError, TypeError):
            pass
        raise ChybaPohodlia(f"Súbor {self.cesta} je poškodený, nič som v ňom nezmenila. Premenujte ho a meranie začne odznova.")

    @contextlib.contextmanager
    def uprav(self):
        self.cesta.parent.mkdir(parents=True, exist_ok=True)
        with open(self.cesta.with_suffix(".zamok"), "a", encoding="utf-8") as zamok:
            fcntl.flock(zamok, fcntl.LOCK_EX)
            s = self.citaj()
            yield s
            novy = self.cesta.with_suffix(".novy")
            with open(os.open(novy, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump(s, f, ensure_ascii=False, sort_keys=True)
            os.replace(novy, self.cesta)

    def pripocitaj(self, pocty: dict, pouzite, verzia: str) -> None:
        """`pocty` sú {(deň, druh, modul): počet}, `pouzite` dni, v ktorých niekto dom použil."""
        with self.uprav() as s:
            if not s["zapnute"]:
                return
            for den in {str(d) for d in pouzite} | {str(d) for d, _, _ in pocty}:
                s["dni"].setdefault(den, {"pouzite": False, "verzia": verzia, "pocty": {}})
            for den in pouzite:
                s["dni"][str(den)]["pouzite"] = True
            for (den, druh, m), kolko in pocty.items():
                x, kluc = s["dni"][str(den)], f"{druh}|{m}"
                x["verzia"] = verzia            # deň aktualizácie sa ráta k novej
                x["pocty"][kluc] = min(MAX_POCET, x["pocty"].get(kluc, 0) + kolko)
            for den in sorted(s["dni"])[:-DRZI_DNI]:
                del s["dni"][den]

    def zelania(self, otvorene, dnes: date) -> int:
        """Koľko želaní čaká dlhšie, než je únosné. Text želania sa neukladá, len odtlačok jeho čísla a prvý deň."""
        with self.uprav() as s:
            nove = {hashlib.sha256(str(i).encode()).hexdigest()[:16] for i in list(otvorene)[:50]}
            s["zelania"] = {i: s["zelania"].get(i, str(dnes)) for i in sorted(nove)} if s["zapnute"] else {}
            return sum((dnes - date.fromisoformat(d)).days > ZELANIE_DNI for d in s["zelania"].values())

    def oznac(self, kluc: str, znacka: str) -> None:
        with self.uprav() as s:
            s["znacky"][kluc] = znacka

    def prepni(self, zapnute: bool) -> None:
        """Vypnutím sa zmažú aj doterajšie počty. Značky ostanú, aby po zapnutí neprišlo to, čo človeku nevadí."""
        with self.uprav() as s:
            s["zapnute"] = zapnute
            if not zapnute:
                s["dni"], s["zelania"] = {}, {}


# --- pre človeka a pre sieť ---------------------------------------------------------------------------------------------


def pasmo(pocet: float) -> int:
    return next(i for i, (do, _) in enumerate(PASMA, start=1) if pocet <= do)


def _priemery(s: dict, dni: list) -> dict:
    """{druh|modul: priemerný počet za deň} toho, čo sa stalo aspoň v troch rôznych dňoch."""
    spolu, kolko = defaultdict(int), defaultdict(int)
    for den in dni:
        for kluc, pocet in s["dni"][den]["pocty"].items():
            spolu[kluc] += pocet
            kolko[kluc] += 1
    return {k: max(1, round(spolu[k] / len(dni))) for k in spolu if kolko[k] >= DNI_NAJMENEJ}


def _pouzite(s: dict, dnes: date, verzia=None) -> list:
    """Posledné celé dni, v ktorých niekto dom použil. Dovolenka medzi ne nepatrí a v hlásení ju nevidno."""
    return [d for d in sorted(s["dni"]) if d < str(dnes) and s["dni"][d]["pouzite"]
            and verzia in (None, s["dni"][d]["verzia"])][-DNI_NAJVIAC:]


def zoznam(s: dict, dnes: date) -> list:
    """[(druh|modul, veta, značka)] od toho, čo človek označil, že ho hnevá. Čo nevadí, je na konci."""
    dni = _pouzite(s, dnes)
    priemery = _priemery(s, dni) if len(dni) >= DNI_NAJMENEJ else {}
    poradie = {"hneva": 0, None: 1, "nevadi": 2}
    von = []
    for kluc in sorted(priemery, key=lambda k: (poradie[s["znacky"].get(k)], -priemery[k], k)):
        druh, m = kluc.split("|")
        von.append((kluc, f"{MODULY[m]}: {DRUHY[druh]}, {PASMA[pasmo(priemery[kluc]) - 1][1]}.", s["znacky"].get(kluc)))
    return von


def suhlasi(cesta: Path = SUHLAS) -> bool:
    """Súhlas so sieťou, ktorý už hovorí aj o trápeniach. Starší na to nestačí."""
    try:
        verzia = json.loads(Path(cesta).read_text(encoding="utf-8")).get("verzia")
    except (OSError, ValueError, AttributeError):
        return False
    return type(verzia) is int and verzia >= SUHLAS_VERZIA


def sprava(s: dict, dnes: date, suhlas: bool, ciele=()):
    """Polia zápisu `trapenie`, alebo None, keď nemá čo odísť: niet súhlasu, meranie je vypnuté alebo s touto verziou ešte
    neprešli tri použité dni. Prázdny zoznam odíde tiež, inak by sieť nevedela, koľkým domom nič nevadí.

    `ciele` sú (druh, modul), na ktorých sieť pracuje; idú prvé, aby sa dalo zmerať, či sa zlepšili."""
    if not suhlas or not s["zapnute"] or not s["dni"]:
        return None
    verzia = s["dni"][max(s["dni"])]["verzia"]
    dni = _pouzite(s, dnes, verzia)
    if not VERZIA_RE.fullmatch(verzia) or len(dni) < DNI_NAJMENEJ:
        return None
    ciele, priemery = {"|".join(c) for c in ciele}, _priemery(s, dni)
    kluce = sorted((k for k in priemery if s["znacky"].get(k) != "nevadi"),
                   key=lambda k: (k not in ciele, s["znacky"].get(k) != "hneva", -priemery[k], k))[:MAX_POLOZIEK]
    return {"verzia": verzia, "polozky": [{"druh": k.split("|")[0], "modul": k.split("|")[1], "pasmo": pasmo(priemery[k])}
                                          for k in sorted(kluce, key=lambda k: k.split("|"))]}


def na_rade(uzol: str, cislo: int, naposledy: int | None) -> bool:
    """Posiela sa raz za sedem uzávierok, každý dom v iný deň. Zmeškaný deň sa doženie, dva zápisy v jeden deň nevzniknú."""
    if naposledy is not None:
        return cislo - naposledy >= POSIELA_SA_PO
    return cislo % POSIELA_SA_PO == int(hashlib.sha256(uzol.encode()).hexdigest(), 16) % POSIELA_SA_PO


# --- Home Assistant --------------------------------------------------------------------------------------------------------

DOMENY = {"light": "svetla", "media_player": "hudba", "climate": "kurenie", "camera": "kamery", "cover": "dom", "fan": "dom",
          "switch": "dom", "lock": "dom", "valve": "zavlaha"}
OVLADANE = frozenset(DOMENY) - {"camera"}
# Kto trikrát stlačí hlasnejšie, chce hlasnejšie. Nie je to povel, ktorý dom nepočul.
KROKOVE = re.compile(r"toggle|.*_(up|down|step|track|seek|preset|tilt)|increase_.*|decrease_.*")
NEZNAME = ("unavailable", "unknown", None)
PO_STARTE = 300             # sekúnd po spustení Home Assistanta sa zariadenia len ohlasujú


class Prekladac:
    """Udalosti Home Assistanta → Udalost. Stav sám nedrží, len krátky zoznam zásahov automatizácií."""

    def __init__(self, od: float = 0.0):
        self._automatizacie: deque = deque(maxlen=200)
        self._od = od                           # skôr sa výpadky nerátajú

    def udalost(self, x: dict, cas: float) -> list:
        druh, d = x.get("event_type"), x.get("data") or {}
        kontext = x.get("context") or {}
        if druh in ("homeassistant_start", "homeassistant_started", "homeassistant_stop"):
            self._od = cas + PO_STARTE
        elif druh == "automation_triggered":
            self._automatizacie.append(kontext.get("id"))
        elif druh == "call_service":
            return self._sluzba(d, kontext, cas)
        elif druh == "state_changed":
            return self._stav(d, cas)
        return []

    def _sluzba(self, d: dict, kontext: dict, cas: float) -> list:
        domena, sluzba, udaje = d.get("domain"), str(d.get("service")), d.get("service_data") or {}
        if not kontext.get("user_id") or kontext.get("parent_id"):
            return []
        if (domena, sluzba) == ("persistent_notification", "dismiss"):
            return [Udalost(cas, "zavrete", vec=str(udaje.get("notification_id")), clovek=True)]
        if domena not in DOMENY or sluzba.startswith("get_"):       # predpoveď či obsah si pýtajú aj programy
            return []
        if KROKOVE.fullmatch(sluzba) or any("step" in k for k in udaje):
            return [Udalost(cas, "pouzitie", DOMENY[domena], clovek=True)]
        ciel = json.dumps(udaje.get("entity_id"), sort_keys=True)
        zvysok = json.dumps({k: h for k, h in udaje.items() if k != "entity_id"}, sort_keys=True, default=str)
        return [Udalost(cas, "povel", DOMENY[domena], ciel, (sluzba, zvysok), clovek=True)]

    def _stav(self, d: dict, cas: float) -> list:
        eid, stary, novy = str(d.get("entity_id")), d.get("old_state") or {}, d.get("new_state") or {}
        domena = eid.partition(".")[0]
        if domena not in DOMENY or not stary or not novy:
            return []
        a, b, m = self._hodnota(domena, stary), self._hodnota(domena, novy), DOMENY[domena]
        if (novy.get("attributes") or {}).get("device_class") == "tv":
            m = "tv"
        if novy.get("state") == "unavailable" and stary.get("state") not in NEZNAME:
            return [Udalost(cas, "neozyva", m, eid)] if cas >= self._od else []
        if a == b or domena not in OVLADANE or {a, b, stary.get("state"), novy.get("state")} & set(NEZNAME):
            return []
        kontext = novy.get("context") or {}
        dom = any(k and k in self._automatizacie for k in (kontext.get("id"), kontext.get("parent_id")))
        return [Udalost(cas, "zmena", m, eid, b, a, clovek=not dom)]

    @staticmethod
    def _hodnota(domena: str, stav: dict):
        """Pri kúrení je človekom nastavená teplota, inde stav. Jas ani hlasitosť sa neráta, tie sa ladia bežne."""
        return (stav.get("attributes") or {}).get("temperature") if domena == "climate" else stav.get("state")

    @staticmethod
    def upozornenia(x: dict, cas: float) -> list:
        """Správa z `persistent_notification/subscribe`."""
        return [Udalost(cas, "upozornenie", vec=str(i)) for i in x.get("notifications") or {}] if x.get("type") == "added" else []

    @staticmethod
    def beh(udalosti: list) -> list:
        """Jeden rozhovor s hlasovou asistentkou, zoznam udalostí jeho behu. Vetu použije len na porovnanie s ďalšou."""
        casy, von, text = {}, [], None
        for x in udalosti:
            typ, d = x.get("type"), x.get("data") or {}
            casy.setdefault(typ, datetime.fromisoformat(x["timestamp"]).timestamp())
            if typ == "intent-start":
                text = " ".join(str(d.get("intent_input")).casefold().split())
                von.append(Udalost(casy[typ], "povel", "hlas", "rozhovor", text, clovek=True))
            elif typ == "intent-end":
                odpoved = ((d.get("intent_output") or {}).get("response") or {})
                if odpoved.get("response_type") == "error":
                    nerozumie = (odpoved.get("data") or {}).get("code") in ("no_intent_match", "no_valid_targets")
                    von.append(Udalost(casy[typ], "nerozumie" if nerozumie else "neuspech", "hlas"))
            elif typ == "error":
                nepocul = d.get("code") in ("stt-no-text-recognized", "no_intent_match")
                von.append(Udalost(casy[typ], "nerozumie" if nepocul else "neuspech", "hlas", clovek=nepocul))
        dopovedal = casy.get("stt-end", casy.get("intent-start"))
        odpovedal = casy.get("tts-end", casy.get("intent-end"))
        if dopovedal and odpovedal:
            von.append(Udalost(odpovedal, "odpoved", "hlas", hodnota=odpovedal - dopovedal))
        return von


class Zberac:
    """Drží počty minútu v pamäti, aby sa na disk nepísalo pri každej udalosti."""

    def __init__(self, ulozisko: Ulozisko, verzia: str):
        self._u, self._verzia, self._pocty, self._dni = ulozisko, verzia, defaultdict(int), set()
        self.meranie = Meranie(self._hlas, lambda cas: self._dni.add(date.fromtimestamp(cas)))

    def _hlas(self, druh: str, m: str, cas: float) -> None:
        self._pocty[date.fromtimestamp(cas), druh, modul(m)] += 1

    def prijmi(self, udalosti) -> None:
        for u in udalosti:
            self.meranie.prijmi(u)

    def uloz(self) -> None:
        if self._pocty or self._dni:
            self._u.pripocitaj(self._pocty, self._dni, self._verzia)
            self._pocty, self._dni = defaultdict(int), set()


SLEDUJE = ("state_changed", "call_service", "automation_triggered", "homeassistant_start", "homeassistant_started",
           "homeassistant_stop")


class Sluzba:
    """Jedno spojenie s Home Assistantom. Po chybe skončí a systemd ju spustí znova."""

    def __init__(self, ws, zberac: Zberac, ulozisko: Ulozisko, token: str):
        self._ws, self._z, self._u, self._token, self._cislo = ws, zberac, ulozisko, token, 0
        self._prekladac, self._cakaju, self._behy = Prekladac(time.time() + 60), {}, deque(maxlen=500)
        self._zelania_dna = None

    def _posli(self, hotovo, typ: str, **polia) -> None:
        self._cislo += 1
        self._cakaju[self._cislo] = hotovo
        self._ws.send(json.dumps({"id": self._cislo, "type": typ, **polia}))

    def prihlas(self) -> None:
        json.loads(self._ws.recv(timeout=20))
        self._ws.send(json.dumps({"type": "auth", "access_token": self._token}))
        if json.loads(self._ws.recv(timeout=20)).get("type") != "auth_ok":
            raise ChybaPohodlia("Home Assistant token neprijal. Spustite znova krok 04-ha.")
        for udalost in SLEDUJE:
            self._posli(None, "subscribe_events", event_type=udalost)
        self._posli(None, "persistent_notification/subscribe")

    def minuta(self) -> None:
        """Raz za minútu: uloží počty a opýta sa na rozhovory a želania, o ktorých udalosť nechodí."""
        self._z.uloz()
        self._posli(self._asistentky, "assist_pipeline/pipeline/list")
        if self._zelania_dna != date.today():
            self._posli(self._zelania, "todo/item/list", entity_id="todo.redimo_domov_agenti_zelania")

    def _asistentky(self, v) -> None:
        for p in v.get("pipelines") or ():
            self._posli(lambda x, id=p["id"]: self._rozhovory(id, x), "assist_pipeline/pipeline_debug/list", pipeline_id=p["id"])

    def _rozhovory(self, id: str, v) -> None:
        for beh in v.get("pipeline_runs") or ():
            kluc = beh["pipeline_run_id"]
            # Beh sa číta raz, minútu po začiatku, keď je už celý.
            if kluc not in self._behy and time.time() - datetime.fromisoformat(beh["timestamp"]).timestamp() > 60:
                self._behy.append(kluc)
                self._posli(lambda x: self._z.prijmi(self._prekladac.beh(x.get("events") or [])),
                            "assist_pipeline/pipeline_debug/get", pipeline_id=id, pipeline_run_id=kluc)

    def _zelania(self, v) -> None:
        self._zelania_dna = date.today()
        dlho = self._u.zelania([x["uid"] for x in v.get("items") or () if x.get("status") == "needs_action"], date.today())
        for _ in range(dlho):
            self._z._hlas("nesplnene_zelanie", "agenti", time.time())

    def sprava(self, m: dict) -> None:
        if m.get("type") == "event":
            x, cas = m.get("event") or {}, time.time()
            self._z.prijmi(self._prekladac.udalost(x, cas) if "event_type" in x else self._prekladac.upozornenia(x, cas))
        elif (hotovo := self._cakaju.pop(m.get("id"), None)) and m.get("success"):
            hotovo(m.get("result") or {})

    def bez(self) -> None:
        self.prihlas()
        dalsia = time.monotonic()
        while True:
            if time.monotonic() >= dalsia:
                dalsia = time.monotonic() + 60
                self.minuta()
            with contextlib.suppress(TimeoutError):
                self.sprava(json.loads(self._ws.recv(timeout=20)))


def sluzba() -> None:
    from kardea_app_ha import webova_zasuvka
    from kardea_domacnost import nacitaj
    from kardea_ha_stranka import verzia
    ulozisko = Ulozisko()
    if not ulozisko.citaj()["zapnute"]:
        print("Meranie je vypnuté, nič sa nesleduje.")
        return
    token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    ws = webova_zasuvka(nacitaj().adresa("ha"))
    zberac = Zberac(ulozisko, verzia())
    try:
        Sluzba(ws, zberac, ulozisko, token).bez()
    finally:
        zberac.uloz()
        ws.close()


# --- príkazy -----------------------------------------------------------------------------------------------------------------


def _ukaz(s: dict, dnes: date) -> str:
    if not s["zapnute"]:
        return "Meranie je vypnuté a nič sa neukladá. Zapnete ho príkazom zapni."
    veci = zoznam(s, dnes)
    if not veci:
        dni = len(_pouzite(s, dnes))
        return ("Za posledné dni som nenašla nič, čo by vás trápilo opakovane." if dni >= DNI_NAJMENEJ else
                f"Zoznam bude, keď dom použijete aspoň {DNI_NAJMENEJ} dni. Zatiaľ mám {dni}.")
    znacky = {"hneva": " Označené: hnevá vás to.", "nevadi": " Označené: nevadí."}
    return "\n".join(["Čo vám dom robí zle", *(f"{i}. {veta}{znacky.get(z, '')}" for i, (_, veta, z) in enumerate(veci, start=1)),
                      "Čo vás naozaj hnevá, označte príkazom hneva a číslom. Čo nie, príkazom nevadi a číslom."])


def main(argv: list, ulozisko: Ulozisko | None = None, dnes: date | None = None) -> int:
    u, dnes, prikaz = ulozisko or Ulozisko(), dnes or date.today(), argv[0] if argv else "zoznam"
    if prikaz not in ("zoznam", "hneva", "nevadi", "vypni", "zapni", "sprava", "sluzba") or \
            len(argv) != 1 + (prikaz in ("hneva", "nevadi")) and argv:
        print("Použitie: kardea_pohodlie.py zoznam | hneva <číslo> | nevadi <číslo> | vypni | zapni | sprava | sluzba",
              file=sys.stderr)
        return 2
    try:
        if prikaz == "sluzba":
            sluzba()
        elif prikaz == "sprava":
            von = sprava(u.citaj(), dnes, suhlasi())
            print(json.dumps(von, ensure_ascii=False, indent=2) if von else "Do siete by teraz neodišlo nič.")
        elif prikaz in ("vypni", "zapni"):
            u.prepni(prikaz == "zapni")
            print("Meranie je zapnuté." if prikaz == "zapni" else "Meranie je vypnuté a doterajšie počty sú zmazané.")
        elif prikaz in ("hneva", "nevadi"):
            veci = zoznam(u.citaj(), dnes)
            if not argv[1].isdecimal() or not 1 <= int(argv[1]) <= len(veci):
                raise ChybaPohodlia("Také číslo v zozname nie je. Pozrite si ho príkazom zoznam.")
            kluc, veta, _ = veci[int(argv[1]) - 1]
            u.oznac(kluc, prikaz)
            print(f"Označené, že {'vás to hnevá' if prikaz == 'hneva' else 'to nevadí'}. {veta}")
        else:
            print(_ukaz(u.citaj(), dnes))
    except ChybaPohodlia as e:
        print(str(e), file=sys.stderr)
        return 1
    except Exception as e:              # obsah chyby do výpisu nepatrí, mohol by niesť názov zariadenia
        print(f"Nepodarilo sa to ({type(e).__name__}). Skúste to znova; keď to nepomôže, povedzte to správcovi domácnosti.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
