#!/usr/bin/env python3
"""Server aplikácie Redimo Domov: telefón a tablet s domom hovoria len cezeň a len v domácej sieti (docs/ROZHRANIE-APP.yaml).

  kardea_app.py sluzba           spúšťa ju redimo-domov-aplikacia.service
  kardea_app.py pozvi            QR pre nový telefón alebo spoločný tablet, platí raz a 15 minút; len v termináli človeka
  kardea_app.py zariadenia       ktoré telefóny a tablety sú pridané
  kardea_app.py odhlas <číslo>   stratené zariadenie hneď skončí a s tým istým kľúčom sa už nevráti

Prihlasuje sa bez hesla: zariadenie má vlastný kľúč P-256, server pozná len jeho verejnú časť a pri každom prihlásení si dá
podpísať novú výzvu. Kto čo vidí a smie, hovoria podpísané listiny domácnosti (`clenstvo.py`). Povel ide do integrácie
redimo_domov, kde ho znova posúdi strážca. Kód 0 = v poriadku, 1 = nedá sa to, 2 = chybné použitie, 3 = treba človeka.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import html
import ipaddress
import json
import os
import re
import secrets
import socketserver
import ssl
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlencode
from zoneinfo import ZoneInfo

STROM = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(STROM / "jadro" / "kardea" / "bin"), str(STROM / "jadro")]
import kardea_app_cert as cert
import kardea_app_dom as kd
import kardea_merace as mer
from kardea_app_ha import MLCI, BezSpojenia, Spojenie, webova_zasuvka
from siet import clenstvo as cl

SOKET, STAV = "/run/mysqld/mysqld.sock", Path("/var/lib/redimo-app")
APLIKACIA = STROM / "jadro" / "aplikacia"
MENINY = STROM / "jadro" / "moduly" / "rano_vecer" / "meniny.tpl"
KLUC_V_PAMATI = Path("/run/redimo-app/kluc.pem")        # ssl vie kľúč čítať len zo súboru, /run je v pamäti stroja
PORT, NAJVIAC_TELO, NAJVIAC_SPOJENI = 443, 16384, 300
PRUDOV, PRUDOV_ZARIADENIA, RELACII_ZARIADENIA, VYZIEV_ZARIADENIA = 200, 8, 10, 5
POZVANKA, VYZVA = timedelta(minutes=15), 60
NECINNE = 12 * 3600                                     # po tomto čase bez otvorenej obrazovky sa zariadenie prihlási znova
OZVENA, DAVKA = 15, 0.15                                # sekúnd; zmeny, ktoré prídu naraz, idú v jednej správe
ZAPIS_NAPOSLEDY, ZAPIS_STAVU = 600, 30
NAJVIAC_ROZHOVORU, NAJVIAC_OTAZKA = 50, 1000
SUSIENKA = "__Host-redimo"
NARAZ = 8                                               # koľko svetiel sa zhasína súbežne
SKUSOBNA = re.compile(r"\bsk\.redimo\.domov\.skuska/")  # skúšobná zostava v User-Agent, ostrá má sk.redimo.domov/<číslo>
IDENT, ANDROID = re.compile(r"[0-9a-f]{32}"), re.compile(r"[0-9]{1,2}(?:\.[0-9]{1,2}){0,2}")
TYPY = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".json": "application/json", ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml", ".png": "image/png",
        ".webp": "image/webp", ".ico": "image/x-icon", ".woff2": "font/woff2", ".wasm": "application/wasm"}

ODHLASENE = "Toto zariadenie už nie je pridané. Požiadajte správcu domácnosti o novú pozvánku."
STARA_POZVANKA = "Pozvánka už neplatí, platí raz a 15 minút. Požiadajte správcu o novú."
ZMENENY_BUDIK = "Budík medzitým zmenil niekto iný. Pozrite sa, prosím, ako je nastavený teraz."
BEZ_ROZHOVORU = "Rozhovor v aplikácii má len ten, kto smie ovládať celý dom. Doma sa môžete opýtať nahlas."
BEZ_SUBOROV = "Súbory aplikácie prídu s ďalším vydaním Redimo Domov."


class Odmietnute(Exception):
    """Zariadenie sa nepridá alebo neprihlási; text je pre človeka."""


def teraz() -> datetime:
    return datetime.now(timezone.utc)


def cas(kedy: datetime) -> str:
    return kedy.strftime("%Y-%m-%dT%H:%M:%SZ")


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def na_podpis(ucel: str, domacnost: str, odtlacok: str, vyzva: str) -> bytes:
    """Čo zariadenie podpisuje. Číslo domu a odtlačok kľúča servera bránia tomu, aby podpis vylákal a použil iný server."""
    return "\n".join(("redimo-domov-aplikacia/v1", ucel, domacnost, odtlacok, vyzva)).encode()


def over_podpis(kluc: str, podpis: str, text: bytes) -> bool:
    """ECDSA P-256 so SHA-256, podpis v tvare DER ako z Android Keystore alebo r||s (64 bajtov) ako z WebCrypto."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    verejny = cl._verejny(kluc)
    if not isinstance(verejny, ec.EllipticCurvePublicKey):
        return False
    try:
        tvary = [base64.urlsafe_b64decode(podpis + "=" * (-len(podpis) % 4))]
    except ValueError:
        return False
    if len(tvary[0]) == 64:                             # aj DER môže mať výnimočne 64 bajtov, preto sa skúsia oba tvary
        tvary.append(encode_dss_signature(*(int.from_bytes(x, "big") for x in (tvary[0][:32], tvary[0][32:]))))
    for tvar in tvary:
        with contextlib.suppress(InvalidSignature, ValueError):
            verejny.verify(tvar, text, ec.ECDSA(hashes.SHA256()))
            return True
    return False


# --- databáza -------------------------------------------------------------------------------------------------------


def databaza():
    """Prihlási sa ako ten istý používateľ stroja: služba vidí len svoje tabuľky, správca v konzole všetko."""
    import pwd

    import kardea_kanal as kanal
    import pymysql
    return kanal.Ulozisko(pymysql.connect(
        unix_socket=SOKET, user=pwd.getpwuid(os.geteuid()).pw_name, database="kardea", autocommit=True, connect_timeout=4,
        read_timeout=8, write_timeout=8, charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor))


def cislo_domu(db) -> str | None:
    """Číslo domácnosti z jej podpísaných listín, None, kým založená nie je."""
    listiny = db.riadky("SELECT listina FROM aplikacia_listiny ORDER BY poradie")
    return cl.Domacnost(json.loads(r["listina"]) for r in listiny).cislo if listiny else None


class Sklad:
    """Jedno spojenie pre všetky vlákna. Po reštarte databázy sa otvorí znova."""

    def __init__(self, otvor=databaza):
        self._otvor, self._db, self._zamok = otvor, None, threading.RLock()

    def __call__(self, praca):
        with self._zamok:
            for posledny in (False, True):
                try:
                    self._db = self._db or self._otvor()
                    return praca(self._db)
                except Exception:
                    db, self._db = self._db, None
                    with contextlib.suppress(Exception):
                        db.conn.close()
                    if posledny:
                        raise


# --- súbory aplikácie a obal pre Android ---------------------------------------------------------------------------------


class Subory:
    """Čo priniesli vydania produktu do jadro/aplikacia. Iné cesty na disku sa podať nedajú."""

    def __init__(self, priecinok: Path):
        self.cesty = {p.relative_to(priecinok).as_posix(): p for p in sorted(priecinok.rglob("*"))
                      if p.is_file() and p.suffix in TYPY} if priecinok.is_dir() else {}
        # Vydanie je meno jediného priečinka v s/, rovnaké má v sebe stránka. Prázdne znamená, že ho niet s čím porovnať.
        vydania = {meno.split("/")[1] for meno in self.cesty if re.match(r"s/[^/]+/", meno)}
        self.verzia = vydania.pop() if len(vydania) == 1 else ""


class Obal:
    """Vydanie aplikácie pre Android z priečinka obal/. Zariadenie sa predstaví vlastným náhodným `ident` a pozná sa len to,
    ktoré ho poslalo prihlásené. Nové vydanie dostane najprv jedno zariadenie, a až keď sa ním desať minút ozýva, aj ostatné:
    vydanie, ktoré by nešlo, tak neodstaví všetky telefóny naraz. Prvá inštalácia sa neodkladá."""
    ZDRAVE, MLCI, NESTIAHLO = 600, 3600, 12 * 3600      # kto si vydanie dovtedy nestiahne, prenechá poradie inému
    PRED_BUDIKOM, PO_BUDIKU = 15 * 60, 45 * 60          # okolo zvonenia sa nič neinštaluje
    ZAPIS, ZABUDNI, NAJVIAC = 15 * 60, 90 * 86400, 60
    POLIA = {"zariadenie", "cislo", "samy", "skuska", "android", "vysledok", "bateria", "nabija", "teplota", "od", "videne"}

    def __init__(self, priecinok: Path, stav: Path, cas=time.time):
        self._stav, self._znacka = stav / "obal.json", stav / "aktualizacie-stoja.json"
        self._cas, self._zamok, self._zapisane, self.zvonenia = cas, threading.Lock(), 0.0, lambda: []
        self.balik, self.riadok, self.cislo = priecinok / "redimo-domov.apk", "", 0
        with contextlib.suppress(OSError, ValueError):
            riadok = (priecinok / "vydanie.txt").read_text(encoding="ascii").strip()
            cislo, velkost, sucet, _ = riadok.split(" ")
            with self.balik.open("rb") as f:
                if self.balik.stat().st_size == int(velkost) and hashlib.file_digest(f, "sha256").hexdigest() == sucet:
                    self.cislo, self.riadok = int(cislo), riadok
        # prve dostalo vydanie ako prvé, od je odkedy, stiahlo kedy si vzalo balík, budik posledný známy čas zvonenia
        self._s = {"vydanie": 0, "overene": 0, "prve": None, "od": None, "stiahlo": None, "budik": None, "povedane": 0,
                   "zariadenia": {}}
        with contextlib.suppress(OSError, ValueError, TypeError, AttributeError):   # poškodený súbor: zariadenia sa ozvú znova
            ulozene = json.loads(self._stav.read_text(encoding="utf-8"))
            if set(ulozene) == set(self._s) and all(set(x) == self.POLIA for x in ulozene["zariadenia"].values()):
                self._s = ulozene

    def stoja(self) -> bool:
        """Domácnosť toto vydanie odložila alebo má aktualizácie vypnuté; značku zapisuje bin/domov aktualizacie. Novšie vydanie
        než to, ktoré odložila, prišlo s bezpečnostnou opravou, preto nečaká."""
        try:
            z, dnes = json.loads(self._znacka.read_text(encoding="utf-8")), datetime.fromtimestamp(self._cas(), timezone.utc)
            return self.cislo <= z["cislo"] and (z["do"] is None or cas(dnes) < z["do"])
        except FileNotFoundError:
            return False
        except (OSError, ValueError, KeyError, TypeError):
            return True

    # --- poradie; metódy s podčiarkovníkom sa volajú pod zámkom ---

    def _smie(self, ident: str) -> bool:
        """Je toto zariadenie na rade? Skúšobná zostava nikdy, ostré vydanie jej nepatrí."""
        s, z = self._s, self._s["zariadenia"].get(ident)
        if s["vydanie"] != self.cislo:
            s.update(vydanie=self.cislo, prve=None, od=None, stiahlo=None)
        if s["prve"] is not None and s["prve"] not in s["zariadenia"]:
            s.update(prve=None, od=None, stiahlo=None)
        if z is None or z["skuska"] or z["cislo"] >= self.cislo or self.stoja():
            return False
        if s["overene"] == self.cislo:
            return True
        if not z["samy"]:                               # na človeka, ktorý vydanie potvrdí, by čakali všetky ostatné
            return False
        if s["prve"] is None:
            s.update(prve=ident, od=self._cas(), stiahlo=None)
            self._uloz()
        return s["prve"] == ident

    def _okolo_budika(self) -> bool:
        budik, t = self._s["budik"], self._cas()
        return budik is not None and budik - self.PRED_BUDIKOM <= t <= budik + self.PO_BUDIKU

    def _zapamataj_budik(self) -> None:
        """Čas zvonenia platí ešte chvíľu po ňom: budík sám už vtedy ukazuje ďalší termín."""
        t, budik = self._cas(), self._s["budik"]
        najblizsi = min((b for b in (*self.zvonenia(), budik) if b is not None and b + self.PO_BUDIKU >= t), default=None)
        if najblizsi != budik:
            self._s["budik"] = najblizsi
            self._uloz()

    def patri(self, ident: str) -> str | None:
        """Číslo pridaného zariadenia, ktoré sa takto predstavuje."""
        with self._zamok:
            return (self._s["zariadenia"].get(ident) or {}).get("zariadenie")

    def ponuka(self, ident: str) -> bool:
        with self._zamok:
            return not self._okolo_budika() and self._smie(ident)

    def vydaj(self, ident: str) -> bool:
        """Smie si zariadenie balík stiahnuť? Od prvého sa odteraz čaká, že sa novým vydaním ozve."""
        with self._zamok:
            smie = not self._okolo_budika() and self._smie(ident)
            if smie and ident == self._s["prve"] and self._s["stiahlo"] is None:
                self._s["stiahlo"] = self._cas()
                self._uloz()
            return smie

    def hlasenie(self, zariadenie: str, udaje: dict, skuska: bool) -> int | None:
        """Prihlásené zariadenie hovorí, čo na ňom beží. Vráti číslo vydania, ktoré si práve teraz smie nainštalovať, 0 žiadne
        a None, keď sa nepredstavilo."""
        ident, cislo = udaje.get("id", ""), _cele(udaje.get("cislo"), 1, 10 ** 9)
        if not IDENT.fullmatch(ident) or cislo is None:
            return None
        android, vysledok = udaje.get("android", ""), " ".join(udaje.get("vysledok", "").split())[:80]
        with self._zamok:
            s, stare = self._s, self._s["zariadenia"].get(ident)
            if stare and stare["zariadenie"] != zariadenie:
                return None
            self._zapamataj_budik()
            t = self._cas()
            suvisle = (stare is not None and (stare["cislo"], stare["skuska"]) == (cislo, skuska)
                       and type(stare["od"]) in (int, float) and type(stare["videne"]) in (int, float)
                       and 0 <= stare["od"] <= stare["videne"] <= t and t - stare["videne"] <= self.ZDRAVE)
            nove = {"zariadenie": zariadenie, "cislo": cislo, "samy": udaje.get("samy") == "1", "skuska": skuska,
                    "android": android if ANDROID.fullmatch(android) else "", "vysledok": vysledok,
                    "bateria": _cele(udaje.get("percent"), 0, 100), "nabija": udaje.get("nabija") == "1",
                    "teplota": _cele(udaje.get("teplota"), -40, 120), "videne": t,
                    "od": stare["od"] if suvisle else t}
            ma = {k: x for k, x in s["zariadenia"].items() if x["zariadenie"] != zariadenie
                  and type(x["videne"]) in (int, float) and t - x["videne"] <= self.ZABUDNI}
            najnovsie = sorted(ma, key=lambda k: ma[k]["videne"])[1 - self.NAJVIAC:]
            s["zariadenia"] = {**{k: ma[k] for k in najnovsie}, ident: nove}
            osvedcene = (cislo == self.cislo == s["vydanie"] and not skuska and s["overene"] != cislo
                         and (s["stiahlo"] is None or s["prve"] == ident) and suvisle and t - nove["od"] >= self.ZDRAVE)
            if osvedcene:
                s["overene"] = cislo
            smie = self._smie(ident) and not self._okolo_budika()
            zmena = stare is None or any(stare[k] != nove[k] for k in ("zariadenie", "cislo", "vysledok", "skuska"))
            if osvedcene or zmena or not suvisle or t - self._zapisane >= self.ZAPIS:
                self._uloz()
            return self.cislo if smie else 0

    def odober(self, zariadenie: str) -> None:
        with self._zamok:
            self._nechaj(lambda x: x["zariadenie"] != zariadenie)

    def odhlasene(self, zostali) -> None:
        """Odhlásené zariadenie nové vydanie nedostane. Keď ho malo mať ako prvé, dostane ho iné."""
        with self._zamok:
            self._nechaj(lambda x: x["zariadenie"] in zostali)

    def _nechaj(self, ktore) -> None:
        ma = {k: x for k, x in self._s["zariadenia"].items() if ktore(x)}
        if len(ma) != len(self._s["zariadenia"]):
            self._s["zariadenia"] = ma
            self._uloz()

    def kontrola(self, povedz: bool) -> tuple | None:
        """(číslo zariadenia, čo sa stalo) raz, keď sa prvé zariadenie ani hodinu po stiahnutí neozvalo novým vydaním. Ostatné
        ho potom nedostanú. `povedz` je False, kým sa to správcovi povedať nedá."""
        with self._zamok:
            s, t = self._s, self._cas()
            z = s["zariadenia"].get(s["prve"])
            if not self.cislo or z is None or s["vydanie"] != self.cislo or s["overene"] == self.cislo:
                return None
            if s["stiahlo"] is None:
                if t - s["od"] >= self.NESTIAHLO:
                    s.update(prve=None, od=None)
                    self._uloz()
                return None
            if t - s["stiahlo"] < self.MLCI or z["cislo"] >= self.cislo or s["povedane"] == self.cislo or not povedz:
                return None
            s["povedane"] = self.cislo
            self._uloz()
            if z["videne"] < t - self.MLCI / 2:
                return z["zariadenie"], "sa po nej neozvalo"
            return z["zariadenie"], "ju neprijalo" + (f" ({z['vysledok']})" if z["vysledok"] else "")

    def nepovedane(self) -> None:
        with self._zamok:
            self._s["povedane"] = 0

    def stav_vydania(self) -> dict:
        """Iba súčty ostrých hlásení. Výdaj súboru ešte nepotvrdzuje jeho nainštalovanie."""
        with self._zamok:
            s, t = self._s, self._cas()
            prve = s["vydanie"] == self.cislo and s["prve"] in s["zariadenia"]
            vsetky = [x for x in s["zariadenia"].values() if not x["skuska"]]
            cerstve = [x for x in vsetky if type(x["videne"]) in (int, float) and 0 <= t - x["videne"] <= self.ZDRAVE]
            zhoda = sum(x["cislo"] == self.cislo for x in cerstve)
            return {"balik": self.cislo, "overene": self.cislo > 0 and s["overene"] == self.cislo,
                    "vybrane": prve, "vydane": prve and s["stiahlo"] is not None,
                    "zhoda": zhoda, "ine": len(cerstve) - zhoda, "necerstve": len(vsetky) - len(cerstve)}

    def prehlad(self) -> list:
        """[(číslo zariadenia, čo hlásilo, veta o novom vydaní)] pre stránku správcu."""
        with self._zamok:
            s, stoja, von = self._s, self.stoja(), []
            for ident, x in s["zariadenia"].items():
                na_rade = s["overene"] == self.cislo or s["vydanie"] == self.cislo and s["prve"] == ident
                veta = ("Skúšobná zostava, ostré vydania nedostáva." if x["skuska"] else
                        "Chýba čerstvé hlásenie aplikácie." if not 0 <= self._cas() - x["videne"] <= self.ZDRAVE else
                        "Čaká sa na súvislé hlásenia." if x["cislo"] == self.cislo and s["overene"] != self.cislo else
                        "" if x["cislo"] >= self.cislo else
                        "Aktualizácie treba raz povoliť priamo v zariadení." if not x["samy"] else
                        "Aktualizácie sú pozastavené." if stoja else
                        f"Nové vydanie {self.cislo} si stiahne, keď ho nikto nepoužíva." if na_rade else
                        f"Nové vydanie {self.cislo} dostane, keď sa osvedčí na inom zariadení.")
                von.append((x["zariadenie"], x, veta))
            return von

    def _uloz(self) -> None:
        self._zapisane = self._cas()
        zapis(self._stav, self._s)


def _cele(text, od: int, do: int) -> int | None:
    """Celé číslo z formulára v povolenom rozsahu."""
    return int(text) if re.fullmatch(r"-?[0-9]{1,9}", text or "") and od <= int(text) <= do else None


def zapis(cesta: Path, obsah: dict) -> None:
    """Zapíše naraz. Plný disk aplikáciu nezastaví."""
    novy = cesta.with_name(cesta.name + ".novy")
    try:
        novy.write_text(json.dumps(obsah, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(novy, cesta)
    except OSError as e:
        print(f"Aplikácia: stav sa nedá zapísať ({type(e).__name__}).", file=sys.stderr, flush=True)


# --- jadro: kto je prihlásený, čo vidí a čo smie ----------------------------------------------------------------------------


@dataclass(eq=False)
class Relacia:
    token: str
    zariadenie: str
    osoba: str | None                                   # None je spoločný tablet
    csrf: str
    verzia: int | None = None                           # číslo obalu pre Android, keď ho v tomto prihlásení ohlásil
    naposledy: float = field(default_factory=time.monotonic)
    zapisane: float = 0.0                               # kedy sa posledné ozvanie zapísalo do databázy
    popis: str = ""                                     # odtlačok popisu, ktorý má obrazovka pred sebou
    prudy: int = 0
    rozhovor: list = field(default_factory=list)
    konverzacia: str | None = None
    odpoveda: threading.Lock = field(default_factory=threading.Lock)


class Jadro:
    """`dom` je kardea_app_dom.Dom, `ha` spojenie s Home Assistantom, `sklad` databáza, `odtlacok` patrí kľúču servera."""

    def __init__(self, dom: kd.Dom, sklad, odtlacok: str, subory: Subory, obal: Obal, hodiny=teraz):
        self.dom, self.sklad, self.odtlacok, self.subory, self.obal, self._hodiny = dom, sklad, odtlacok, subory, obal, hodiny
        self.ha, self.relacie, self.vyzvy = None, {}, {}
        self._domacnost, self._listiny, self._ludia, self._zariadenia = None, None, {}, {}
        self._zamok, self._vypocet, self._pohlady = threading.RLock(), threading.Lock(), {}
        self._zmena, self.verzia, self.prudov = threading.Condition(), 0, 0
        self._vysledky = {}
        if dom is not None:
            obal.zvonenia = dom.zvonenia

    # --- zmeny v dome a medzi ľuďmi ---

    def oznam_zmenu(self) -> None:
        with self._zmena:
            self.verzia += 1
            self._zmena.notify_all()

    def obnov(self) -> None:
        """Členovia a pridané zariadenia. Číta sa pri každej požiadavke a každú sekundu, preto odhlásenie platí hneď."""
        with self._zamok:
            idy = self.sklad(lambda db: [r["id"] for r in db.riadky("SELECT id FROM aplikacia_listiny ORDER BY poradie")])
            zmena = idy != self._listiny
            if zmena:                                   # podpisy sa overujú, len keď pribudla listina
                listiny = self.sklad(lambda db: db.riadky("SELECT id, listina FROM aplikacia_listiny ORDER BY poradie"))
                d = cl.Domacnost(json.loads(r["listina"]) for r in listiny) if listiny else None
                if d:
                    d.uzol = d.stav.uzol                # práva platia aj kým správca nepotvrdí nový počítač
                self._domacnost, self._listiny = d, [r["id"] for r in listiny]
            ludia = self.sklad(lambda db: db.riadky("SELECT osoba, profil, meno FROM aplikacia_ludia"))
            zariadenia = self.sklad(lambda db: db.riadky(
                "SELECT id, osoba, nazov, kluc, verzia FROM aplikacia_zariadenia WHERE odhlasene IS NULL"))
            pred = self._ludia, self._zariadenia
            self._ludia, self._zariadenia = {r["osoba"]: r for r in ludia}, {r["id"]: r for r in zariadenia}
            zmena = zmena or pred != (self._ludia, self._zariadenia)
        if zmena:
            self.obal.odhlasene(self._zariadenia)
            self.oznam_zmenu()

    def kto(self, osoba: str | None) -> kd.Kto | None:
        """Človek s právami, ktoré má v tejto chvíli. None, keď do domácnosti nepatrí."""
        d, kedy = self._domacnost, cas(self._hodiny())
        if d is None or osoba is not None and d.stav.uloha(osoba, kedy) is None:
            return None
        if osoba is None:
            return kd.TABLET
        izby = d.stav.clenovia[osoba].zaznam["miestnosti"] or ()
        prava = {co: d.smie(osoba, co, None, kedy) or [m for m in izby if d.smie(osoba, co, m, kedy)] or False
                 for co in cl.PRAVA}
        return kd.Kto(osoba, (self._ludia.get(osoba) or {}).get("meno") or "Bez mena", prava, d.stav.uloha(osoba, kedy),
                      osoba in d.stav.spravcovia(), d.smie(osoba, "vidiet", cl.LUDIA, kedy))

    @property
    def zalozena(self) -> bool:
        return self._domacnost is not None

    @property
    def meno(self) -> str | None:
        """Vlastné meno domu v sieti, None, kým sa číslo domácnosti nevie."""
        d = self._domacnost
        return cert.vlastne_meno(d.cislo) if d else None

    # --- pridanie, prihlásenie a odhlásenie zariadenia ---

    def _over(self, kluc: str, podpis: str, ucel: str, vyzva: str) -> None:
        if not self.zalozena or not over_podpis(kluc, podpis, na_podpis(ucel, self._domacnost.cislo, self.odtlacok, vyzva)):
            raise Odmietnute("Zariadenie sa nepodarilo overiť. Skúste to, prosím, znova.")

    def pridaj(self, kod: str, kluc: str, podpis: str, nazov: str) -> dict:
        """Pozvánka sa použije, až keď zariadenie dokáže, že má k verejnému kľúču aj súkromný."""
        self.obnov()
        self._over(kluc, podpis, "nove", kod)
        kedy, znak = cas(self._hodiny()), hashlib.sha256(kod.encode()).hexdigest()
        nazov = " ".join(nazov.split())[:60] or "Zariadenie bez mena"
        if self.sklad(lambda db: db.jeden("SELECT id FROM aplikacia_zariadenia WHERE kluc=%s", kluc)):
            raise Odmietnute("Tento kľúč tu už bol. Vytvorte v aplikácii nový a požiadajte o novú pozvánku.")
        pouzita = "UPDATE aplikacia_pozvanky SET pouzita=%s WHERE odtlacok=%s AND pouzita IS NULL AND do>%s"
        if self.sklad(lambda db: db.zmen(pouzita, kedy, znak, kedy)) != 1:
            raise Odmietnute(STARA_POZVANKA)
        osoba = self.sklad(lambda db: db.jeden("SELECT osoba FROM aplikacia_pozvanky WHERE odtlacok=%s", znak))["osoba"]
        kto = self.kto(osoba)
        if kto is None:
            raise Odmietnute("Tento človek už členom domácnosti nie je.")
        id = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(6))
        self.sklad(lambda db: db.zmen("INSERT INTO aplikacia_zariadenia (id, osoba, nazov, kluc, pridane, naposledy) "
                                      "VALUES (%s,%s,%s,%s,%s,%s)", id, osoba, nazov, kluc, kedy, kedy))
        self.obnov()
        threading.Thread(target=self._oznam_pridanie, args=(kto, nazov), daemon=True).start()
        return {"ok": True, "id": id, "meno": kto.meno}

    def _oznam_pridanie(self, kto: kd.Kto, nazov: str) -> None:
        """O novom zariadení sa dozvedia správcovia aj ten, komu patrí. Nepozvaný telefón tak neostane bez povšimnutia."""
        self._napis({*self._domacnost.stav.spravcovia(), kto.osoba},
                    f"Do aplikácie Redimo Domov pribudlo zariadenie: {nazov}. Patrí: {kto.meno}. Ak ste ho nepridali vy, "
                    f"povedzte to správcovi, odhlási ho.")

    def _napis(self, osoby: set, text: str) -> bool:
        komu = {self._ludia[o]["profil"] for o in osoby if o in self._ludia} - {None}
        try:
            self.ha.zavolaj("call_service", domain="script", service="redimo_domov_napis",
                            service_data={"text": text, "osoby": sorted(komu), "sukromne": True})
            return True
        except BezSpojenia:
            return False

    def _pridane(self, id: str) -> dict:
        self.obnov()
        z = self._zariadenia.get(id)
        if z is None or self.kto(z["osoba"]) is None:
            raise Odmietnute(ODHLASENE)
        return z

    def nova_vyzva(self, id: str) -> str:
        """Len pre pridané zariadenie: cudzie by inak vedelo zaplniť pamäť a ostatných nepustiť."""
        self._pridane(id)
        vyzva = secrets.token_urlsafe(32)
        with self._zamok:
            jeho = list(self.vyzvy.get(id, {}).items())[1 - VYZIEV_ZARIADENIA:]
            self.vyzvy[id] = {**dict(jeho), vyzva: time.monotonic() + VYZVA}
        return vyzva

    def prihlas(self, id: str, vyzva: str, podpis: str) -> Relacia:
        z = self._pridane(id)
        with self._zamok:                               # výzva platí raz, aj keď sa overenie nepodarí
            do = self.vyzvy.get(id, {}).pop(vyzva, 0)
        if do <= time.monotonic():
            raise Odmietnute("Prihlásenie trvalo pridlho. Skúste to, prosím, znova.")
        self._over(z["kluc"], podpis, "prihlasenie", vyzva)
        r = Relacia(secrets.token_urlsafe(32), id, z["osoba"], secrets.token_urlsafe(24))
        with self._zamok:
            ostatne = [x for x in self.relacie.values() if self._zije(x)]
            jeho = sorted((x for x in ostatne if x.zariadenie == id), key=lambda x: x.naposledy)
            stare = jeho[:len(jeho) - RELACII_ZARIADENIA + 1] if len(jeho) >= RELACII_ZARIADENIA else []
            self.relacie = {x.token: x for x in (*ostatne, r) if x not in stare}
        self._ozvalo_sa(r)
        return r

    def odhlas(self, id: str) -> bool:
        """Koniec zariadenia, či o ňom rozhodol správca alebo ono samo. S tým istým kľúčom sa už nevráti."""
        return self.sklad(lambda db: db.zmen("UPDATE aplikacia_zariadenia SET odhlasene=%s WHERE id=%s AND odhlasene IS NULL",
                                             cas(self._hodiny()), id)) == 1

    def odhlas_sa(self, r: Relacia) -> None:
        """Zariadenie sa odhlásilo samo: skončia všetky jeho prihlásenia aj otvorené obrazovky a nedostane ani nové vydanie."""
        self.odhlas(r.zariadenie)
        with self._zamok:
            self.vyzvy.pop(r.zariadenie, None)
            self.relacie = {k: x for k, x in self.relacie.items() if x.zariadenie != r.zariadenie}
        self.obnov()

    def _zije(self, r: Relacia) -> bool:
        return r.zariadenie in self._zariadenia and (r.prudy > 0 or time.monotonic() - r.naposledy < NECINNE)

    def _ozvalo_sa(self, r: Relacia) -> None:
        r.naposledy = time.monotonic()
        if not r.zapisane or r.naposledy - r.zapisane > ZAPIS_NAPOSLEDY:
            r.zapisane = r.naposledy
            with contextlib.suppress(Exception):        # údaj pre zoznam zariadení, otvorenú obrazovku nesmie zhodiť
                self.sklad(lambda db: db.zmen("UPDATE aplikacia_zariadenia SET naposledy=%s, verzia=COALESCE(%s, verzia) "
                                              "WHERE id=%s", cas(self._hodiny()), r.verzia, r.zariadenie))

    def prihlaseny(self, token: str) -> tuple | None:
        """(prihlásenie, človek), alebo None. Koniec členstva aj odhlásenie zariadenia platia od tejto chvíle."""
        r = self.relacie.get(token)
        if r is None:
            return None
        self.obnov()
        kto = self.kto(r.osoba) if self._zije(r) else None
        if kto is None:
            self.relacie.pop(token, None)
            return None
        self._ozvalo_sa(r)
        return r, kto

    # --- obal pre Android ---

    def hlasenie(self, r: Relacia, udaje: dict, skuska: bool) -> tuple:
        obal = self.obal.hlasenie(r.zariadenie, udaje, skuska)
        if obal is None:
            return 400, {"ok": False, "obal": 0, "sprava": "Tomuto zariadeniu nerozumiem. Aktualizujte, prosím, aplikáciu."}
        if not skuska and r.verzia != int(udaje["cislo"]):
            r.verzia, r.zapisane = int(udaje["cislo"]), 0.0
            self._ozvalo_sa(r)
        return 200, {"ok": True, "obal": obal}

    def pozna_obal(self, ident: str) -> bool:
        """Je zariadenie pridané a jeho človek stále členom? Odhlásené nedostane ani nové vydanie."""
        id = self.obal.patri(ident)
        with contextlib.suppress(Odmietnute):
            return id is not None and bool(self._pridane(id))
        return False

    def kontrola_obalu(self) -> None:
        zlyhalo = self.obal.kontrola(self.dom.spojene)
        if zlyhalo:
            nazov = (self._zariadenia.get(zlyhalo[0]) or {}).get("nazov") or "bez mena"
            text = f"Nová verzia aplikácie: zariadenie {nazov} {zlyhalo[1]}. Ostatné preto ostávajú na predošlej."
            threading.Thread(target=self._oznam_obal, args=(text,), daemon=True).start()

    def _oznam_obal(self, text: str) -> None:
        if not self._napis(set(self._domacnost.stav.spravcovia()), text):
            self.obal.nepovedane()

    def prehlad(self) -> list:
        """[(číslo, názov a komu patrí, čo hlásilo, veta)] zariadení s obalom pre Android."""
        von = []
        for id, hlasilo, veta in self.obal.prehlad():
            if ma := self._zariadenia.get(id):
                kto = "spoločný tablet" if ma["osoba"] is None else (self._ludia.get(ma["osoba"]) or {}).get("meno") or "bez mena"
                von.append((id, f"{ma['nazov']} ({kto})", hlasilo, veta))
        return sorted(von, key=lambda x: (x[1].lower(), x[0]))

    # --- čo človek vidí ---

    def pohlad(self, kto: kd.Kto) -> kd.Pohlad:
        """Rovnaký človek na viacerých obrazovkách a stovka otvorených spojení dom neskladajú znova, kým sa nič nezmenilo."""
        miestny = self._hodiny().astimezone(ZoneInfo(self.dom.profil.casove_pasmo))
        with self._vypocet:
            znak = self.verzia, miestny.replace(second=0, microsecond=0)
            ma = self._pohlady.get(kto.osoba)
            if ma is None or ma[0] != znak or ma[1] != kto:
                self._pohlady[kto.osoba] = ma = znak, kto, self.dom.pohlad(kto, miestny)
            return ma[2]

    def relacia(self, r: Relacia, kto: kd.Kto) -> dict:
        return {"csrf": r.csrf, "meno": kto.meno, "uloha": kto.uloha, "spravca": kto.spravca,
                "prava": [p for p in cl.PRAVA if kto.prava.get(p)]}

    def _popis(self, r: Relacia, kto: kd.Kto) -> dict:
        spolocny = {"tablet": r.osoba is None}
        if r.osoba is None:
            spolocny |= {"povysenie": None, "s_pin": [], "ludia_skryti": not self.dom.tablet_vidi_ludi}
        popis = self.pohlad(kto).popis
        return {**popis, "v": 1, "verzia": self.subory.verzia,
                "domacnost": {"id": self._domacnost.cislo, **popis["domacnost"]}, "relacia": self.relacia(r, kto),
                "spolocny": spolocny}

    def dom_json(self, r: Relacia, kto: kd.Kto) -> dict:
        p, popis = self.pohlad(kto), self._popis(r, kto)
        r.popis = _odtlacok(popis)
        return {**popis, "cas": self._ms(), "stavy": p.stavy, "stena": p.stena}

    def _ms(self) -> int:
        return int(self._hodiny().timestamp() * 1000)

    @contextlib.contextmanager
    def otvor_prud(self, r: Relacia):
        """False, keď je spojení priveľa."""
        with self._zamok:
            smie = self.prudov < PRUDOV and r.prudy < PRUDOV_ZARIADENIA
            self.prudov, r.prudy = self.prudov + smie, r.prudy + smie
        try:
            yield smie
        finally:
            with self._zamok:
                self.prudov, r.prudy = self.prudov - smie, r.prudy - smie
                r.naposledy = time.monotonic()

    def prud(self, r: Relacia):
        """Dvojice (udalosť, údaje) pre jednu otvorenú obrazovku. Prvá zmena nesie všetko, aby nič nechýbalo medzi popisom
        a otvorením prúdu."""
        stavy, stena, poslane = {}, {}, 0.0
        while True:
            kto = self.kto(r.osoba) if r.token in self.relacie and self._zije(r) else None
            if kto is None:
                self.relacie.pop(r.token, None)
                yield "koniec", {}
                return
            self._ozvalo_sa(r)
            videne, p = self.verzia, self.pohlad(kto)
            popis = _odtlacok(self._popis(r, kto))
            if popis != r.popis:
                r.popis = popis
                yield "popis", {}
            zmenene = {k: v for k, v in p.stavy.items() if stavy.get(k) != v}
            na_stene = {k: v for k, v in p.stena.items() if k not in stena or stena[k] != v}
            prec = sorted({*stavy, *stena} - {*p.stavy, *p.stena})
            stavy, stena = p.stavy, p.stena
            if zmenene or na_stene or prec:
                poslane = time.monotonic()
                yield "zmena", {"stavy": zmenene, "stena": na_stene, "prec": prec, "cas": self._ms()}
            elif time.monotonic() - poslane >= OZVENA:      # v dome sa mení aj to, čo táto obrazovka neukazuje
                poslane = time.monotonic()
                yield "ozvena", {"cas": self._ms()}
            with self._zmena:
                zmena = self._zmena.wait_for(lambda: self.verzia != videne, max(0, poslane + OZVENA - time.monotonic()))
            if zmena:
                time.sleep(DAVKA)

    # --- čo človek robí ---

    def _oznac(self, druh: str, stav: str) -> None:
        with self._zamok:
            self._vysledky[druh] = (stav, time.monotonic())

    def _vybav(self, druh: str | None, *args, **kwargs) -> dict:
        """Posledná dokončená požiadavka každého druhu. Pri strate odpovede povel neopakujeme."""
        stav = "nezname"
        try:
            v = self.ha.zavolaj(*args, **kwargs)
            if not isinstance(v, dict):
                raise BezSpojenia("Chýba odpoveď domu.")
            if druh == "rozhovor" and not (isinstance(v.get("veta"), str) and v["veta"].strip()):
                v = {**v, "ok": False, "veta": "Nepodarilo sa získať odpoveď."}
            if type(v.get("ok")) is bool:
                stav = "potvrdene" if v["ok"] else "neuspesne"
            return v
        finally:
            if druh:
                self._oznac(druh, stav)

    def _doklad(self) -> dict:
        with self._zamok:
            t = time.monotonic()
            return {k: v for k, (v, kedy) in self._vysledky.items() if 0 <= t - kedy <= 600}

    def _do_domu(self, kto: kd.Kto, entita: str, akcia: str, hodnota, *, spolu=False) -> tuple:
        von = self._vybav(None if spolu else "povel", "redimo_domov/aplikacia_povel", osoba=kto.osoba, entita=entita,
                          akcia=akcia, **({} if hodnota is None else {"hodnota": hodnota}))
        return von.get("ok") is True, str(von.get("veta") or "")

    def povel(self, kto: kd.Kto, udaje: dict) -> dict:
        id, akcia = udaje.get("prvok", ""), udaje.get("akcia", "")
        p = self.pohlad(kto)
        svetla = p.zhasni.get(id, ())
        try:
            if svetla:
                ok, sprava = self._zhasni(kto, svetla, akcia)
            else:
                ok, sprava = self._do_domu(kto, *kd.povel(p, id, akcia, udaje.get("hodnota", ""), self.dom.hudba))
        except (kd.ZlyPovel, BezSpojenia) as e:
            ok, sprava = False, str(e)
        p = self.pohlad(kto)                            # skutočný stav po povele, aj keď sa nepodaril
        prvky = {i: x["izba"] for i, (e, _, x) in p.ciele.items() if i == id or e in svetla and x["druh"] == "svetlo"}
        dotknute = {*prvky, *prvky.values()}
        return {"ok": ok, "sprava": sprava, "stavy": {k: v for k, v in p.stavy.items() if k in dotknute}, "potvrdenie": None}

    def _zhasni(self, kto: kd.Kto, svetla: tuple, akcia: str) -> tuple:
        """Zhasne, čo svieti, každé svetlo zvlášť s právami človeka. O svetle, ktoré neodpovedá, sa netvrdí, že zhaslo."""
        if akcia != "vypni":
            raise kd.ZlyPovel(kd.NEVIEM)
        if not self.dom.spojene:
            self._oznac("povel", "nezname")
            raise BezSpojenia(MLCI)

        def jedno(eid: str) -> bool | None:
            try:
                return self._do_domu(kto, eid, "vypni", None, spolu=True)[0]
            except BezSpojenia:
                return None
        stav = {e: self.dom.svieti(e) for e in svetla}
        svietia, ticho = [e for e in svetla if stav[e]], [e for e in svetla if stav[e] is None]
        with ThreadPoolExecutor(NARAZ) as naraz:
            vysledky = list(naraz.map(jedno, svietia))
        zle = [e for e, ok in zip(svietia, vysledky) if not ok]
        if svietia or ticho:
            self._oznac("povel", "neuspesne" if False in vysledky else
                        "nezname" if ticho or None in vysledky else "potvrdene")
        vety = ["Nezhaslo: " + self._mena(zle)] if zle else ["Hotovo."] if svietia else []
        vety += ["Neodpovedá: " + self._mena(ticho)] if ticho else []
        return not (zle or ticho), " ".join(vety) or "Nič nesvieti."

    def _mena(self, entity: list) -> str:
        return ", ".join((self.dom.zariadenia.get(e) or {}).get("nazov") or "svetlo" for e in entity) + "."

    def budik(self, kto: kd.Kto, udaje: dict | None = None) -> tuple:
        ok, vety = True, []
        if udaje is not None:
            if udaje.get("budik_stav") != self.dom.budik(kto)["budik_stav"]:
                return 409, {"ok": False, "sprava": ZMENENY_BUDIK, **self.dom.budik(kto)}
            try:
                for povel in self.dom.povely_budika(kto, udaje):
                    podarilo, veta = self._do_domu(kto, *povel, spolu=True)
                    ok, vety = ok and podarilo, [*vety, veta]
                if vety:
                    self._oznac("povel", "potvrdene" if ok else "neuspesne")
                vety = vety or ["Nič sa nezmenilo."]
            except (kd.ZlyPovel, BezSpojenia) as e:
                self._oznac("povel", "nezname" if isinstance(e, BezSpojenia) else "neuspesne")
                ok, vety = False, [*vety, str(e)]       # čo sa stihlo zmeniť, o tom človek vie tiež
        return 200, {"ok": ok, "sprava": " ".join(dict.fromkeys(filter(None, vety))), **self.dom.budik(kto)}

    def merace(self, r: Relacia, zapis: dict | None) -> dict:
        """Neopakovať zápis po neistej odpovedi. Spojenie patrí iba tejto požiadavke."""
        if not r.osoba:
            raise mer.Zakazane("Použite prihlásený osobný telefón.")
        db = databaza()
        db.zamok = "kardea-merace"
        try:
            with self._zamok, db.transakcia():
                def over():
                    if self.relacie.get(r.token) is not r or not self._zije(r):
                        raise Odmietnute("Prihláste sa znova.")
                    ma = db.riadky("SELECT osoba FROM aplikacia_zariadenia WHERE id=%s "
                                   "AND odhlasene IS NULL LOCK IN SHARE MODE", r.zariadenie)
                    listiny = db.riadky("SELECT id FROM aplikacia_listiny ORDER BY poradie LOCK IN SHARE MODE")
                    if (not ma or ma[0]["osoba"] != r.osoba or not self._domacnost
                            or [x["id"] for x in listiny] != self._listiny):
                        raise mer.Zakazane("Členstvo sa zmenilo. Obnovte prehľad.")
                    kto = self.kto(r.osoba)
                    if kto is None or kto.uloha not in ("vlastnik", "dospely"):
                        raise mer.Zakazane("K meračom nemáte prístup.")
                    return kto.uloha

                uloha = over()
                dom = self._domacnost.cislo
                sklad = mer.Evidencia(db, dom, r.osoba, uloha, self.dom.profil.casove_pasmo, self._hodiny())
                # Nikdy nepreberať potvrdenie z formulára po zmene relácie, osoby, domu alebo práv.
                verzia = sklad.verzia()
                kontext = json.dumps([dom, r.osoba, uloha, sklad.pasmo.key, verzia]).encode()
                znacka = hmac.new(r.csrf.encode(), kontext, hashlib.sha256).hexdigest()
                if zapis is None:
                    odpoved = {**sklad.prehlad(), "verzia": znacka}
                else:
                    if not isinstance(zapis, dict) or zapis.get("verzia") != znacka:
                        raise mer.Zastarana("Medzitým sa zmenil prehľad. Skontrolujte hodnoty znova.")
                    try:
                        zmena = sklad.zapis({**zapis, "verzia": verzia})
                    except Exception as chyba:
                        if chyba.args[:1] != (1062,):
                            raise
                        from pymysql.err import IntegrityError
                        if not isinstance(chyba, IntegrityError):
                            raise
                        raise mer.Zastarana("Taký záznam už existuje. Obnovte prehľad meračov.") from None
                    odpoved = {"ok": True, "zmena": zmena}
                if over() != uloha:
                    raise mer.Zakazane("Oprávnenie sa zmenilo.")
                return odpoved
        finally:
            db.conn.close()

    def nakup(self, kto: kd.Kto, udaje: dict) -> dict:
        try:
            ok, sprava = self._do_domu(kto, *self.dom.povel_nakupu(kto, udaje))
        except (kd.ZlyPovel, BezSpojenia) as e:
            ok, sprava = False, str(e)
        return {"ok": ok, "sprava": sprava}

    def opytaj_sa(self, r: Relacia, kto: kd.Kto, udaje: dict) -> tuple:
        otazka = " ".join(udaje.get("otazka", "").split())[:NAJVIAC_OTAZKA]
        if not kto.plny or not otazka:
            return 200, {"ok": False, "odpoved": BEZ_ROZHOVORU if not kto.plny else "Napíšte, prosím, čo potrebujete."}
        if not r.odpoveda.acquire(blocking=False):
            return 429, {"ok": False, "sprava": "Ešte odpovedám na predošlú otázku."}
        try:
            if udaje.get("nove") == "1":
                r.rozhovor, r.konverzacia = [], None
            v = self._vybav("rozhovor", "redimo_domov/aplikacia_rozhovor", 70, osoba=kto.osoba, text=otazka,
                            konverzacia=r.konverzacia)
            r.konverzacia, odpoved = v.get("konverzacia"), str(v.get("veta") or "")
            r.rozhovor = [*r.rozhovor, [otazka, odpoved]][-NAJVIAC_ROZHOVORU:]
            return 200, {"ok": v.get("ok") is True, "odpoved": odpoved}
        except BezSpojenia as e:
            return 200, {"ok": False, "odpoved": str(e)}
        finally:
            r.odpoveda.release()

    # --- dohľad ---

    def strazca(self, meno_obsadene=lambda: False, profil_zmeneny=lambda: False) -> None:
        """Vlákno: odhlásenie a koniec členstva do sekundy, raz za čas stav pre kontrolu kroku. V stave nie sú žiadne mená."""
        zapisany, kedy, porucha = None, 0.0, None
        while True:
            pred, porucha = porucha, None
            try:
                self.obnov()
                self.kontrola_obalu()
            except Exception as e:                      # databáza sa práve reštartuje; nové prihlásenie zatiaľ neprejde
                porucha = type(e).__name__
                if porucha != pred:
                    print(f"Aplikácia: databáza neodpovedá ({porucha}).", file=sys.stderr, flush=True)
            stav = {"ha": self.dom.spojene, "dovod": self.ha.dovod, "zalozena": self.zalozena, "meno": self.meno,
                    "meno_obsadene": meno_obsadene(), "zariadeni": len(self._zariadenia), "subory": bool(self.subory.cesty),
                    "databaza": porucha is None}
            if self.obal.cislo:
                stav["vydanie_aplikacie"] = self.obal.stav_vydania()
            if doklad := self._doklad():
                stav["posledne"] = doklad
            if stav != zapisany or time.monotonic() - kedy > ZAPIS_STAVU:
                zapisany, kedy = stav, time.monotonic()
                zapis(STAV / "stav.json", {"tep": cas(teraz()), **stav})
                if profil_zmeneny():
                    print("Aplikácia: profil domácnosti sa zmenil, spúšťam sa znova.", file=sys.stderr, flush=True)
                    os._exit(0)
            time.sleep(1)


def _odtlacok(x) -> str:
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


# --- HTTP ---------------------------------------------------------------------------------------------------------------


STRANKA = """<!doctype html>
<html lang="sk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Redimo Domov</title><style>
body {{ font: 18px/1.5 system-ui, sans-serif; color: #1b2a33; background: #f4f6f8; margin: 0; padding: 24px }}
main {{ max-width: 40rem; margin: 0 auto }} h1 {{ color: #0d6ba0; font-size: 1.6rem }} li {{ margin: 0 0 .6rem }}
</style></head><body><main><h1>{nadpis}</h1>{obsah}</main></body></html>
"""
INSTALACIA = """<ol>
<li>Pripojte telefón k domácej Wi-Fi.</li>
<li>Otvorte na ňom <strong>https://domov.local/app/redimo-domov.apk</strong> a aplikáciu nainštalujte. Keď vydanie ešte nie je
k dispozícii, stránka sa nenájde.</li>
<li>Správca domácnosti zadá na domácom počítači <strong>bin/domov aplikacia pozvi</strong> a vyberie, komu telefón patrí.</li>
<li>V aplikácii ťuknite na Pridať domácnosť a odfoťte QR kód z obrazovky. Platí raz a 15 minút.</li></ol>
<p>Tablet na stenu sa pridáva rovnako, správca len vyberie Spoločný tablet. Vidí a ovláda bežné zariadenia. Členov, nastavenia
ani zámky zmeniť nevie. Nové verzie aplikácie sa potom nainštalujú samy.</p>"""
PREHLAD = """<h2>Zariadenia s aplikáciou pre Android</h2><ul>{riadky}</ul>
<p>Odobraté zariadenie zmizne len z tohto zoznamu a vráti sa doň, keď sa znova ozve. Stratené odhláste na domácom počítači príkazom
<strong>bin/domov aplikacia odhlas</strong>.</p>"""
TABLET_HTML = STRANKA.format(nadpis="Spoločný tablet", obsah="""<p>Túto adresu otvorte v aplikácii Redimo Domov na tablete, ktorý
chcete dať na stenu: ťuknite na Pridať domácnosť a odfoťte QR kód od správcu. Prehliadač sám tablet pridať nevie.</p>""")
BEZ_APLIKACIE = STRANKA.format(nadpis="Redimo Domov", obsah=f"<p>{BEZ_SUBOROV}</p>")


class Rozhranie(BaseHTTPRequestHandler):
    """Jedna požiadavka. Metódy s menom z TRASY dostanú (prihlásenie, človek, polia formulára) a sami odpovedia."""
    server_version, sys_version, protocol_version, timeout = "RedimoDomov", "", "HTTP/1.1", 15

    def log_message(self, *_):
        """Nič: v ceste ani v poliach by do denníka nemali prísť údaje domácnosti."""

    # --- odpovede ---

    def _posli(self, kod: int, typ: str, telo: bytes, **hlavicky) -> None:
        self.send_response(kod)
        for meno, hodnota in {"Content-Type": typ, "Content-Length": str(len(telo)), "Cache-Control": "no-store",
                              "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                              "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' "
                              "'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                              **{k.replace("_", "-"): v for k, v in hlavicky.items()}}.items():
            self.send_header(meno, hodnota)
        self.end_headers()
        self.wfile.write(telo)

    def _json(self, kod: int, data: dict, **hlavicky) -> None:
        self._posli(kod, "application/json", json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), **hlavicky)

    def _html(self, text: str) -> None:
        self._posli(200, TYPY[".html"], text.encode())

    # --- požiadavka ---

    def do_GET(self):
        self._vybav()

    def do_POST(self):
        self._vybav()

    def _vybav(self) -> None:
        cesta, _, _ = self.path.partition("?")
        try:
            udaje = self._telo() if self.command == "POST" else {}
        except mer.Chyba as e:
            return self._json(400, {"ok": False, "sprava": str(e)})
        if udaje is None:
            self.close_connection = True                # telo ostalo neprečítané, spojenie sa ďalej použiť nedá
            return self._json(413, {"ok": False, "sprava": "Požiadavka je príliš dlhá."})
        try:
            if not self._nasa_adresa():                 # cudzia stránka si meno domu presmerovala na jeho adresu
                return self._json(421, {"ok": False, "sprava": "Táto adresa domácnosti nepatrí."})
            self._trasa(cesta, udaje)
        except Odmietnute as e:
            self._json(401, {"ok": False, "sprava": str(e)})
        except (ConnectionError, TimeoutError, ssl.SSLError):
            self.close_connection = True                # telefón odišiel uprostred odpovede
        except (KeyError, TypeError, ValueError) as e:
            print(f"Aplikácia: požiadavka zlyhala ({type(e).__name__}).", file=sys.stderr, flush=True)
            self._json(400, {"ok": False, "sprava": "Tejto požiadavke nerozumiem. Aktualizujte, prosím, aplikáciu."})
        except Exception as e:                          # databáza, disk alebo listiny, ktoré sa nedajú overiť
            print(f"Aplikácia: požiadavka zlyhala ({type(e).__name__}).", file=sys.stderr, flush=True)
            self._json(503, {"ok": False, "sprava": "Dom sa práve reštartuje. Skúste to, prosím, o chvíľu."})

    def _trasa(self, cesta: str, udaje: dict) -> None:
        j, trasa = self.server.jadro, TRASY.get((self.command, cesta))
        if trasa is None:
            return self._subor(cesta)
        meno, verejna = trasa
        if verejna:
            return getattr(self, meno)(udaje)
        if not j.zalozena:
            j.obnov()
        if not j.zalozena:
            return self._json(503, {"vypnuta": True})
        prihlaseny = j.prihlaseny(self._susienka())
        if prihlaseny is None:
            return self._json(401, {"ok": False, "sprava": "Prihláste sa, prosím, znova."})
        r, kto = prihlaseny
        if self.command == "POST" and not hmac.compare_digest(udaje.get("csrf", "").encode(), r.csrf.encode()):
            return self._json(403, {"ok": False, "sprava": "Obnovte, prosím, obrazovku."}, X_Portal_Chyba="csrf")
        getattr(self, meno)(r, kto, udaje)

    def _telo(self) -> dict | None:
        if not self.headers.get("Content-Length", "").isdigit():
            return None
        dlzka = int(self.headers["Content-Length"])
        if dlzka > NAJVIAC_TELO:                        # nedočítané telo by spojenie prerušilo skôr, než príde odpoveď
            zvysok = min(dlzka, 64 * NAJVIAC_TELO)
            while zvysok > 0 and (kus := self.rfile.read1(min(zvysok, NAJVIAC_TELO))):
                zvysok -= len(kus)
            return None
        text = self.rfile.read(dlzka).decode("utf-8", "replace")
        try:
            polia = parse_qsl(text, keep_blank_values=True, max_num_fields=40)
            if self.path.partition("?")[0] == "/app/merace" and len(polia) != len(dict(polia)):
                raise mer.Chyba("Vo formulári merača sa opakuje pole. Obnovte prehľad.")
            return dict(polia)
        except ValueError:
            return None

    def _nasa_adresa(self) -> bool:
        meno, j = (self.headers.get("Host", "").rpartition(":")[0] or self.headers.get("Host", "")).lower(), self.server.jadro
        if meno in (cert.MENO, self.connection.getsockname()[0]):
            return True
        if not j.zalozena:                              # po štarte sa vlastné meno ešte nevie, bez databázy odpovie 503
            j.obnov()
        return meno == j.meno

    def _susienka(self) -> str:
        for cast in self.headers.get("Cookie", "").split(";"):
            meno, _, hodnota = cast.strip().partition("=")
            if meno == SUSIENKA:
                return hodnota
        return ""

    def _skusobna(self) -> bool:
        return SKUSOBNA.search(self.headers.get("User-Agent", "")) is not None

    # --- bez prihlásenia ---

    def _subor(self, cesta: str) -> None:
        """Skripty, štýly a obrázky aplikácie. Údaj domácnosti v nich nie je, preto sú prístupné bez prihlásenia."""
        p = self.server.jadro.subory.cesty.get(cesta.removeprefix("/app/")) if cesta.startswith("/app/") else None
        if p is None or self.command != "GET":
            return self._json(404, {"ok": False, "sprava": "Toto tu nie je."})
        self._posli(200, TYPY[p.suffix], p.read_bytes())

    def stranka(self, _udaje) -> None:
        """Obal ide von presne tak, ako prišiel s vydaním, aj so značkou data-prihlasenie, podľa ktorej obrazovky spoznajú, že sa
        tento server prihlasuje kľúčom zariadenia."""
        p = self.server.jadro.subory.cesty.get("index.html")
        self._posli(200, TYPY[".html"], p.read_bytes() if p else BEZ_APLIKACIE.encode())

    def instalacia(self, _udaje) -> None:
        """Návod je pre každého, prehľad zariadení len pre prihláseného správcu."""
        prihlaseny = None
        if token := self._susienka():
            with contextlib.suppress(Exception):        # návod sa má otvoriť, aj keď databáza práve nejde
                prihlaseny = self.server.jadro.prihlaseny(token)
        prehlad = self._prehlad(prihlaseny[0]) if prihlaseny and prihlaseny[1].spravca else ""
        self._html(STRANKA.format(nadpis="Aplikácia do telefónu", obsah=INSTALACIA + prehlad))

    def _prehlad(self, r: Relacia) -> str:
        j, riadky = self.server.jadro, []
        for id, nazov, ma, veta in j.prehlad():
            t = datetime.fromtimestamp(ma["videne"], ZoneInfo(j.dom.profil.casove_pasmo))
            bateria = "" if ma["bateria"] is None else f", batéria {ma['bateria']} %" + ", nabíja sa" * ma["nabija"]
            udaje = f"Vydanie {ma['cislo']}, ozvalo sa {t.day}. {t.month}. o {t.hour}:{t.minute:02}{bateria}. {veta}".strip()
            riadky.append(f'<li><strong>{html.escape(nazov)}</strong><br>{html.escape(udaje)}'
                          f'<form method="post" action="/app/instalacia"><input type="hidden" name="csrf" value="{r.csrf}">'
                          f'<input type="hidden" name="id" value="{html.escape(id)}"><button>Odobrať zo zoznamu</button></form></li>')
        return PREHLAD.format(riadky="".join(riadky)) if riadky else ""

    def odober(self, _r, kto, udaje) -> None:
        if not kto.spravca:
            return self._json(403, {"ok": False, "sprava": kd.NESMIE})
        self.server.jadro.obal.odober(udaje.get("id", ""))
        self._posli(303, TYPY[".html"], b"", Location="/app/instalacia")

    def tablet(self, _udaje) -> None:
        self._html(TABLET_HTML)

    def _bez_vydania(self) -> None:
        self._json(404, {"ok": False, "sprava": "Vydanie aplikácie teraz nie je k dispozícii."})

    def obal(self, _udaje) -> None:
        """Zariadenie sa predstaví len hlavičkou X-Obal. Číslo vydania, ktoré na ňom beží, povedalo prihlásené."""
        j, ident = self.server.jadro, self.headers.get("X-Obal", "")
        if self._skusobna() or not j.pozna_obal(ident) or not j.obal.ponuka(ident):
            return self._bez_vydania()
        self._posli(200, "text/plain; charset=utf-8", (j.obal.riadok + "\n").encode())

    def balik(self, _udaje) -> None:
        """Bez X-Obal je to prvá inštalácia z prehliadača, tá na poradie nečaká."""
        j, ident = self.server.jadro, self.headers.get("X-Obal")
        if not j.obal.cislo or self._skusobna() or ident is not None and not (j.pozna_obal(ident) and j.obal.vydaj(ident)):
            return self._bez_vydania()
        with self.server.jadro.obal.balik.open("rb") as f:                      # má desiatky MB, do pamäte naraz nepatrí
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
            self.end_headers()
            while kus := f.read(256 * 1024):
                self.wfile.write(kus)

    def autorita(self, _udaje) -> None:
        self._posli(200, "application/x-x509-ca-cert", self.server.autorita.read_bytes())

    def nove(self, udaje) -> None:
        j = self.server.jadro
        self._json(200, j.pridaj(*(udaje[k] for k in ("kod", "kluc", "podpis")), udaje.get("nazov", "")))

    def vyzva(self, udaje) -> None:
        self._json(200, {"ok": True, "vyzva": self.server.jadro.nova_vyzva(udaje["id"])})

    def prihlas(self, udaje) -> None:
        r = self.server.jadro.prihlas(*(udaje[k] for k in ("id", "vyzva", "podpis")))
        self._json(200, {"ok": True}, Set_Cookie=f"{SUSIENKA}={r.token}; Path=/; Secure; HttpOnly; SameSite=Strict")

    # --- po prihlásení ---

    def relacia(self, r, kto, _udaje) -> None:
        self._json(200, self.server.jadro.relacia(r, kto))

    def odhlas(self, r, _kto, _udaje) -> None:
        self.server.jadro.odhlas_sa(r)
        self._json(200, {"ok": True}, Set_Cookie=f"{SUSIENKA}=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict")

    def merace(self, r, kto, udaje) -> None:
        try:
            if not r.osoba or kto.uloha not in ("vlastnik", "dospely"):
                raise mer.Zakazane("K meračom nemáte prístup.")
            zapis = None
            if self.command == "POST":
                if set(udaje) != {"csrf", "zapis"}:
                    raise mer.Chyba("Skontrolujte polia formulára.")
                zapis = mer.nacitaj(udaje["zapis"])
                if not isinstance(zapis, dict):
                    raise mer.Chyba("Neplatný zápis.")
            vysledok = self.server.jadro.merace(r, zapis)
        except mer.Zakazane as e:
            return self._json(403, {"ok": False, "sprava": str(e)})
        except mer.Chyba as e:
            return self._json(409, {"ok": False, "sprava": str(e), "opravitelne": not isinstance(e, mer.Zastarana)})
        self._json(200, vysledok)

    def dom(self, r, kto, _udaje) -> None:
        self._json(200, self.server.jadro.dom_json(r, kto))

    def prud(self, r, _kto, _udaje) -> None:
        j = self.server.jadro
        with j.otvor_prud(r) as smie:
            if not smie:
                return self._json(503, {"ok": False, "sprava": "Je otvorených priveľa obrazoviek. Niektorú, prosím, zatvorte."})
            self.close_connection = True
            self.send_response(200)
            for meno, hodnota in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-store"), ("Connection", "close")):
                self.send_header(meno, hodnota)
            self.end_headers()
            for udalost, data in j.prud(r):
                self.wfile.write(f"event: {udalost}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())

    def zariadenie(self, r, _kto, udaje) -> None:
        self._json(*self.server.jadro.hlasenie(r, udaje, self._skusobna()))

    def povel(self, _r, kto, udaje) -> None:
        self._json(200, self.server.jadro.povel(kto, udaje))

    def nakup(self, _r, kto, udaje) -> None:
        self._json(200, self.server.jadro.nakup(kto, udaje))

    def rozhovor(self, r, _kto, _udaje) -> None:
        self._json(200, {"ok": True, "rozhovor": r.rozhovor})

    def otazka(self, r, kto, udaje) -> None:
        self._json(*self.server.jadro.opytaj_sa(r, kto, udaje))

    def budik(self, _r, kto, udaje) -> None:
        self._json(*self.server.jadro.budik(kto, udaje if self.command == "POST" else None))

    def kamery(self, _r, kto, _udaje) -> None:
        d = self.server.jadro.dom
        if not d.spojene:
            return self._json(503, {"ok": False, "sprava": "Dom sa práve neozýva, o kamerách teraz neviem."})
        self._json(200, {"ok": True, "kamery": d.kamery(kto)})

    def upozornenia(self, _r, _kto, _udaje) -> None:
        self._json(200, {"ok": False, "zapnute": False, "sprava": "Správy z domu chodia do aplikácie Home Assistant."})

    def pin(self, _r, _kto, _udaje) -> None:
        self._json(401, {"chyba": "PIN táto domácnosť nepoužíva. Urobte to, prosím, vo svojom telefóne."})

    def zamknute(self, _r, _kto, _udaje) -> None:
        self._json(200, {"ok": True, "povysenie": None})


# (metóda, cesta) → (metóda triedy Rozhranie, prístupné bez prihlásenia). Cesty zo zmluvy stráži skúška.
TRASY = {("GET", "/app/"): ("stranka", True), ("GET", "/app/instalacia"): ("instalacia", True),
         ("POST", "/app/instalacia"): ("odober", False), ("POST", "/app/zariadenie"): ("zariadenie", False),
         ("GET", "/tablet"): ("tablet", True), ("GET", "/app/obal"): ("obal", True),
         ("GET", "/app/redimo-domov.apk"): ("balik", True), ("GET", "/app/dom.json"): ("dom", False),
         ("GET", "/app/prud"): ("prud", False), ("POST", "/dom/povel"): ("povel", False),
         ("GET", "/app/merace"): ("merace", False), ("POST", "/app/merace"): ("merace", False),
         ("POST", "/app/nakup"): ("nakup", False), ("GET", "/app/rozhovor"): ("rozhovor", False),
         ("POST", "/app/rozhovor"): ("otazka", False), ("GET", "/app/budik"): ("budik", False),
         ("POST", "/app/budik"): ("budik", False), ("GET", "/app/kamery"): ("kamery", False),
         ("POST", "/app/upozornenia"): ("upozornenia", False), ("POST", "/app/pin"): ("pin", False),
         ("POST", "/app/dotyk"): ("zamknute", False), ("POST", "/app/zamkni"): ("zamknute", False),
         # Pridanie a prihlásenie zariadenia, celý postup je v jadro/aplikacia/README.md. Autorita je mimo zmluvy.
         ("GET", "/relacia.json"): ("relacia", False), ("GET", "/autorita.crt"): ("autorita", True),
         ("POST", "/zariadenie/nove"): ("nove", True), ("POST", "/zariadenie/vyzva"): ("vyzva", True),
         ("POST", "/zariadenie/prihlas"): ("prihlas", True), ("POST", "/zariadenie/odhlas"): ("odhlas", False)}


class Tls:
    """Certifikát obnovuje iný program. Nový sa použije od ďalšieho spojenia, bez reštartu a s tým istým kľúčom."""

    def __init__(self, retaz: Path, kluc: Path):
        self._retaz, self._kluc, self._od, self._ctx, self._zamok = retaz, kluc, None, None, threading.Lock()

    def __call__(self) -> ssl.SSLContext:
        with self._zamok:
            od = self._retaz.stat().st_mtime_ns
            if od != self._od:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
                ctx.load_cert_chain(self._retaz, self._kluc)
                self._ctx, self._od = ctx, od
            return self._ctx


class Server(ThreadingHTTPServer):
    daemon_threads, request_queue_size = True, 128

    def __init__(self, adresa: tuple, jadro: Jadro, tls, autorita: Path):
        self.jadro, self.tls, self.autorita = jadro, tls, autorita
        self._volne = threading.BoundedSemaphore(NAJVIAC_SPOJENI)
        super().__init__(adresa, Rozhranie)

    def server_bind(self):
        """HTTPServer tu hľadá meno stroja v DNS a bez internetu by tým zdržal štart služby."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def verify_request(self, request, client_address):
        """Mimo domácej siete sa neodpovedá, ani keby niekto otvoril port na smerovači."""
        return ipaddress.ip_address(client_address[0]).is_private

    def process_request(self, request, client_address):
        if not self._volne.acquire(blocking=False):
            return self.shutdown_request(request)
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._volne.release()

    def finish_request(self, request, client_address):
        """Šifrovanie sa dohodne až vo vlákne spojenia, pomalý telefón tak nezdrží ostatných."""
        request.settimeout(Rozhranie.timeout)
        with self.tls().wrap_socket(request, server_side=True) as spojenie:
            self.RequestHandlerClass(spojenie, client_address, self)

    def handle_error(self, request, client_address):
        """Prehliadač, ktorý certifikátu neverí, alebo telefón, ktorý odišiel. Do denníka nepatria."""


# --- služba ------------------------------------------------------------------------------------------------------------------


def sluzba() -> int:
    import kardea_domacnost
    from cryptography.hazmat.primitives import serialization as s
    from kardea_app_mdns import Ohlasovac
    try:
        threading.stack_size(512 * 1024)                # stovka spojení sa má zmestiť do 200 MB
        profil, tajne = kardea_domacnost.nacitaj(), cert.poverenie("kluc")
        kluc = cert.kluc(tajne, "server")
        with open(KLUC_V_PAMATI, "wb", opener=lambda c, f: os.open(c, f, 0o600)) as f:
            f.write(kluc.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
        dom = kd.Dom(profil, hmac.digest(tajne, b"redimo-domov-aplikacia/id/v1", "sha256"),
                     kd.nacitaj_meniny(MENINY.read_text(encoding="utf-8")))
        jadro = Jadro(dom, Sklad(), cert.odtlacok(kluc.public_key()), Subory(APLIKACIA), Obal(APLIKACIA / "obal", STAV))
        jadro.ha = Spojenie(dom, lambda: webova_zasuvka(profil.adresa("ha")), cert.poverenie("ha_token").decode("ascii"),
                            jadro.oznam_zmenu)
        server = Server(("0.0.0.0", PORT), jadro, Tls(cert.PRIECINOK / cert.RETAZ, KLUC_V_PAMATI), cert.PRIECINOK / cert.AUTORITA)
        server.tls()                                    # bez certifikátu služba nemá čo podať, systemd ju o chvíľu skúsi znova
    except Exception as e:                              # text chyby by mohol obsahovať cestu k tajomstvu
        print(f"Server aplikácie sa nespustil ({type(e).__name__}). Spustite krok 15-aplikacia.", file=sys.stderr)
        return 1
    odtlacky = _profil_na_disku(profil.cesta)
    ohlasovac = Ohlasovac(lambda: cert.moja_adresa(profil.adresa("ha")), lambda: tuple(filter(None, (cert.MENO, jadro.meno))))
    ohlasovac.start()
    jadro.ha.start()
    threading.Thread(target=jadro.strazca, args=(lambda: ohlasovac.obsadene, lambda: _profil_na_disku(profil.cesta) != odtlacky),
                     daemon=True).start()
    # /app/dom.json smie čítať len prihlásený telefón. Potvrdenie pre miestny proces ostáva v súkromnom /run.
    if beh := os.environ.get("INVOCATION_ID"):
        try:
            znacka = kardea_domacnost.doklad_mena(beh, jadro.dom.profil.asistentka.meno)
            KLUC_V_PAMATI.with_name(znacka).touch(mode=0o600, exist_ok=False)
        except OSError:
            print("Aplikácia nepotvrdila načítanie mena. Skontrolujte krok 15-aplikacia.", file=sys.stderr, flush=True)
    server.serve_forever()
    return 0


def _profil_na_disku(cesta: str) -> list:
    return [(p.name, p.stat().st_mtime_ns) for p in sorted(Path(cesta).glob("*.json"))]


# --- príkazy pre správcu na domácom počítači ------------------------------------------------------------------------------------


def _qr(text: str) -> str:
    try:
        import io

        import qrcode
    except ImportError:
        return "QR kód sa nedá ukázať, chýba balík python3-qrcode. Doplní ho krok 15-aplikacia.\n"
    q, von = qrcode.QRCode(border=1), io.StringIO()
    q.add_data(text)
    q.print_ascii(out=von)
    return von.getvalue()


def pozvi(jadro: Jadro, adresa: str, vypis=print, citaj=input) -> int:
    """QR, ktorým sa telefón alebo tablet pridá. Kód je len v ňom, v databáze ostane jeho odtlačok."""
    jadro.obnov()
    if not jadro.zalozena:
        vypis("Domácnosť ešte nemá členov. Otvorte v Proxmoxe stroj redimo-domov-mozog, záložku Console, a zadajte: "
              "domov-clenovia zaloz.")
        return 1
    ludia = sorted((k.meno, o) for o in jadro._domacnost.stav.clenovia if (k := jadro.kto(o)))
    volby = [*ludia, ("Spoločný tablet na stenu", None)]
    for i, (meno, _) in enumerate(volby, 1):
        vypis(f"{i}. {meno}")
    volba = citaj("Komu zariadenie patrí? Zadajte číslo: ").strip()
    if not volba.isdigit() or not 1 <= int(volba) <= len(volby):
        vypis("Také číslo v zozname nie je. Zadajte príkaz znova.")
        return 1
    meno, osoba = volby[int(volba) - 1]
    kod, kedy = secrets.token_urlsafe(24), jadro._hodiny()
    jadro.sklad(lambda db: db.zmen("DELETE FROM aplikacia_pozvanky WHERE do<%s", cas(kedy - timedelta(days=1))))
    jadro.sklad(lambda db: db.zmen("INSERT INTO aplikacia_pozvanky (odtlacok, osoba, do) VALUES (%s,%s,%s)",
                                   hashlib.sha256(kod.encode()).hexdigest(), osoba, cas(kedy + POZVANKA)))
    udaje = {"v": 1, "dom": jadro._domacnost.cislo, "meno": jadro.meno, "ip": adresa, "odtlacok": jadro.odtlacok, "kod": kod}
    vypis(f"\n{_qr('redimo-domov://pozvanka?' + urlencode(udaje))}\n{meno}: odfoťte kód v aplikácii Redimo Domov. Platí raz a "
          f"15 minút. Nikomu ho neposielajte, kto ho odfotí, bude v aplikácii vystupovať ako {meno}.")
    return 0


def zariadenia(jadro: Jadro, vypis=print) -> int:
    jadro.obnov()
    riadky = jadro.sklad(lambda db: db.riadky("SELECT id, osoba, nazov, pridane, naposledy, verzia FROM aplikacia_zariadenia "
                                              "WHERE odhlasene IS NULL ORDER BY pridane"))
    for r in riadky:
        kto = "spoločný tablet" if r["osoba"] is None else (jadro._ludia.get(r["osoba"]) or {}).get("meno") or "bez mena"
        naposledy = r["naposledy"][:16].replace("T", " ")
        vypis(f"{r['id']}  {kto}: {r['nazov']}, pridané {r['pridane'][:10]}, naposledy {naposledy} UTC"
              + (f", vydanie {r['verzia']}" if r["verzia"] else "") + ("" if jadro.kto(r["osoba"]) else ", už nie je členom"))
    vypis("Odhlásiť sa dá príkazom bin/domov aplikacia odhlas <číslo>." if riadky else
          "Aplikácia ešte nie je v žiadnom zariadení.")
    return 0


def odhlas(jadro: Jadro, id: str, vypis=print) -> int:
    """Služba si to prečíta do sekundy: otvorené obrazovky skončia a ďalšia požiadavka sa odmietne."""
    podarilo = jadro.odhlas(id)
    vypis("Zariadenie je odhlásené. Vrátiť sa môže len s novou pozvánkou." if podarilo else
          "Také zariadenie pridané nie je. Zoznam vypíše bin/domov aplikacia zariadenia.")
    return 0 if podarilo else 1


def main(argv: list) -> int:
    if argv == ["sluzba"]:
        return sluzba()
    if argv not in (["pozvi"], ["zariadenia"]) and not (len(argv) == 2 and argv[0] == "odhlas"):
        print("Použitie: kardea_app.py sluzba | pozvi | zariadenia | odhlas <číslo>", file=sys.stderr)
        return 2
    if argv == ["pozvi"] and not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("Pozvánku smie vidieť len človek. Nech vo svojom termináli spustí: bin/domov aplikacia pozvi", file=sys.stderr)
        return 3
    try:
        import kardea_domacnost
        from cryptography import x509
        verejny = x509.load_pem_x509_certificate((cert.PRIECINOK / cert.RETAZ).read_bytes()).public_key()
        profil = kardea_domacnost.nacitaj()
        jadro = Jadro(None, Sklad(), cert.odtlacok(verejny), Subory(Path("/nikde")), Obal(Path("/nikde"), Path("/nikde")))
        if argv == ["pozvi"]:
            return pozvi(jadro, cert.moja_adresa(profil.adresa("ha")))
        return zariadenia(jadro) if argv == ["zariadenia"] else odhlas(jadro, argv[1])
    except Exception as e:                              # databáza alebo súbor; obsah do výpisu nepatrí
        print(f"Server aplikácie nie je pripravený ({type(e).__name__}). Spustite krok 15-aplikacia.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
