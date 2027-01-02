#!/usr/bin/env python3
"""Server aplikácie Redimo Domov: telefón a tablet s domom hovoria len cezeň a len v domácej sieti (docs/ROZHRANIE-APP.yaml).

  kardea_app.py sluzba           spúšťa ju redimo-domov-aplikacia.service
  kardea_app.py pozvi            QR pre nový telefón alebo spoločný tablet, platí raz a 15 minút; len v termináli človeka
  kardea_app.py priprav-tablet   QR pre sprievodcu Androidu na tablete v továrenskom stave, platí raz a 2 hodiny; len tam
  kardea_app.py zariadenia       ktoré telefóny a tablety sú pridané
  kardea_app.py odhlas <číslo>   stratené zariadenie hneď skončí a s tým istým kľúčom sa už nevráti

Pozvánku na 10 minút vydá aj prihlásený člen v aplikácii, pre seba alebo ako správca pre iného člena, až po čerstvom potvrdení
kľúčom zariadenia. Tam vidí aj zoznam zariadení a odhlási ich.

Prihlasuje sa bez hesla: zariadenie má vlastný kľúč P-256, server pozná len jeho verejnú časť a pri každom prihlásení si dá
podpísať novú výzvu. Kto si v telefóne zapne zámok aplikácie, tomu server pustí ďalej len krátky zoznam ZAMKNUTE_SMIE, kým
výzvu nepodpíše druhý kľúč, ktorý telefón použije až po overení človeka. Kto čo vidí a smie, hovoria podpísané listiny
domácnosti (`clenstvo.py`). Povel ide do integrácie redimo_domov, kde ho znova posúdi strážca. Kód 0 = v poriadku, 1 = nedá sa
to, 2 = chybné použitie, 3 = treba človeka.

Keď to domácnosť dovolí, spoločný tablet sa PIN-om dospelého na dve minúty prepne na jeho práva. PIN si človek nastaví vo vlastnom
telefóne, server pozná len jeho odtlačok. Čo patrí do telefónu (BEZ_POVYSENIA, zamknutie bez potvrdenia), ani potom nejde.
"""
from __future__ import annotations

from collections import deque
import base64
import contextlib
import hashlib
import hmac
import html
import ipaddress
import json
import struct
import os
import re
import secrets
import socket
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
from kardea_app_pozadie import DAVKA as DAVKA_SPRAV, KLUC as KLUC_POZADIA, VYPNUTA as POLOHA_VYPNUTA, ZAKAZ, Nedovolene, Pozadie
from kardea_app_pozadie import odtlacok as odtlacok_kluca
from kardea_app_pozadie import udalosti as udalosti_sprav, z_hlavicky
import kardea_limity
import kardea_merace as mer
import kardea_povod
from kardea_pritomnost import k_osobam
from kardea_app_ha import MLCI, BezSpojenia, Spojenie, webova_zasuvka
from siet import clenstvo as cl

SOKET, STAV = "/run/mysqld/mysqld.sock", Path("/var/lib/redimo-app")
APLIKACIA = STROM / "jadro" / "aplikacia"
MENINY = STROM / "jadro" / "moduly" / "rano_vecer" / "meniny.tpl"
KLUC_V_PAMATI = Path("/run/redimo-app/kluc.pem")        # ssl vie kľúč čítať len zo súboru, /run je v pamäti stroja
PORT, NAJVIAC_TELO, NAJVIAC_SPOJENI = 443, 16384, 300
PRUDOV, PRUDOV_ZARIADENIA, RELACII_ZARIADENIA, VYZIEV_ZARIADENIA = 200, 8, 10, 5
POZVANKA, VYZVA = timedelta(minutes=15), 60
POZVANKA_APP, OVERENIE = timedelta(minutes=10), timedelta(minutes=2)    # kód z aplikácie; ako dlho platí potvrdenie človeka
PRIPRAVA, KOD_PRIPRAVY = timedelta(hours=2), re.compile(r"[A-Za-z0-9_-]{32}")   # kód z QR na prípravu nového tabletu
PODPIS_OBALU = STROM / "jadro" / "android" / "podpis.sha256"                   # odtlačok certifikátu, ktorým je vydanie podpísané
SPRAVCA_TABLETU = "sk.redimo.domov/.Spravca"            # AndroidManifest.xml, prijímač Spravca
ADRESA_DOMU = "adresa"                                   # Obrazovka.ADRESA, číta ju Spravca.prevezmi
VYDANYCH, ZA = 6, timedelta(hours=1)                    # koľko pozvánok vydá jeden človek za ten čas
POKUSOV_KODU, OKNO_POKUSOV, NAJVIAC_ADRIES = 10, 600, 256    # nepodarené pridania z jednej adresy za desať minút
BEZ_POZVANOK = ("dieta", "host")
NECINNE = 12 * 3600                                     # po tomto čase bez otvorenej obrazovky sa zariadenie prihlási znova
OZVENA, DAVKA = 15, 0.15                                # sekúnd; zmeny, ktoré prídu naraz, idú v jednej správe
ZAPIS_NAPOSLEDY, ZAPIS_STAVU = 600, 30
NAJVIAC_ROZHOVORU, NAJVIAC_OTAZKA = 50, 1000
ODOMKNUTE, PO_ODCHODE = timedelta(minutes=5), timedelta(minutes=1)     # zámok: od posledného dotyku človeka a po odchode
POVYSENIE = timedelta(seconds=120)                        # PIN na tablete: od PIN-u alebo posledného dotyku človeka
PIN_POKUSOV, PIN_ZAMKNUTE = 5, timedelta(minutes=15)    # nesprávne pokusy na jednom tablete, potom sa zadávanie zamkne
PIN = re.compile(r"[0-9]{6,8}")                         # dlhší PIN číselník tabletu neprijme
PIN_SOL, PIN_NARAZ = 16, threading.BoundedSemaphore(2)  # scrypt berie 16 MB, viac naraz by služba so stropom 200 MB neuniesla
DOSPELI = ("vlastnik", "dospely")
SUSIENKA = "__Host-kardea_portal"
VYSLEDKY = ("vykonane", "nevykonane", "ciastocne", "caka", "neodpoveda", "zistujem", "odpoved")
NARAZ = 8                                               # koľko svetiel sa zhasína súbežne
SKUSOBNA = re.compile(r"\bsk\.redimo\.domov\.skuska/")  # skúšobná zostava v User-Agent, ostrá má sk.redimo.domov/<číslo>
IDENT, ANDROID = re.compile(r"[0-9a-f]{32}"), re.compile(r"[0-9]{1,2}(?:\.[0-9]{1,2}){0,2}")
TYPY = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".json": "application/json", ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml", ".png": "image/png",
        ".webp": "image/webp", ".ico": "image/x-icon", ".woff2": "font/woff2", ".wasm": "application/wasm"}

ODHLASENE = "Toto zariadenie už nie je pridané. Požiadajte správcu domácnosti o novú pozvánku."
STARA_POZVANKA = "Tento kód neplatí. Požiadajte toho, kto vám ho dal, o nový."      # vypršaný, zrušený aj vymyslený
POUZITA = "Tento kód už niekto použil. Povedzte to, prosím, tomu, kto vám ho dal."
POTVRDTE = "Pozvánku treba najprv potvrdiť odtlačkom prsta, tvárou alebo heslom telefónu."
NEPOZVE = "Pozvánku do aplikácie vydá dospelý člen domácnosti. Požiadajte, prosím, správcu."
PRIVELA_POKUSOV = "Priveľa nepodarených pokusov. Skúste to, prosím, o desať minút."
PRIVELA_POZVANOK = "Za poslednú hodinu ste vydali priveľa pozvánok. Skúste to, prosím, neskôr."
NIE_JE_ZARIADENIE = "Také zariadenie pridané nie je. Obnovte, prosím, zoznam."
ZMENENY_BUDIK = "Budík medzitým zmenil niekto iný. Pozrite sa, prosím, ako je nastavený teraz."
BEZ_ROZHOVORU = "Rozhovor v aplikácii má len ten, kto smie ovládať celý dom. Doma sa môžete opýtať nahlas."
BEZ_SUBOROV = "Súbory aplikácie prídu s ďalším vydaním Redimo Domov."
ZAMKNUTA = "Aplikácia je zamknutá. Odomknite ju odtlačkom prsta, tvárou alebo zámkom obrazovky telefónu."
NEPOTVRDENE = "Potvrdenie sa nepodarilo. Skúste to, prosím, znova."
BEZ_ZAMKU = "Zámok aplikácie v tomto zariadení zapnutý nie je."
ZAMOK_JE = "Zámok aplikácie je už zapnutý. Nový kľúč sa dá nastaviť až po jeho vypnutí."
ZAMOK_ZMENENY = "Zámok aplikácie medzitým zmenilo iné prihlásenie tohto zariadenia. Pozrite sa, prosím, ako je nastavený teraz."
ZAMOK_TABLET = "Spoločný tablet zámok aplikácie nemá, používa ho celá domácnosť."
PIN_VYPNUTY = "PIN táto domácnosť nepoužíva. Urobte to, prosím, vo svojom telefóne."
PIN_ZLY = "PIN nesedí. Skúste to, prosím, znova."
PIN_PRIVELA = "Priveľa nesprávnych pokusov. PIN sa na tomto tablete dá znova zadať o 15 minút."
PIN_LEN_TABLET = "PIN sa zadáva na spoločnom tablete. V telefóne ste prihlásený sám za seba."
PIN_TELEFON = "PIN si nastavíte vo svojom telefóne, nie na spoločnom tablete."
PIN_DOSPELY = "PIN na tablete si nastavuje len dospelý člen domácnosti, každý sám za seba."
PIN_TVAR = ("PIN má mať 6 až 8 číslic a nesmie sa dať ľahko uhádnuť: nie rovnaké číslice za sebou ani rad ako 123456 "
            "alebo 654321.")
Z_TELEFONU = "Toto z tabletu nejde ani po PIN-e. Urobte to, prosím, vo svojom telefóne."
ZOBUDENIE_NIE = ("Zobudenie tabletu pohybom domácnosť nepovolila. Správca ho povolí príkazom "
                 "bin/domov suhlas tablet_zobudenie ano.")


class Odmietnute(Exception):
    """Zariadenie sa nepridá alebo neprihlási; text je pre človeka."""

# Príchod a odchod podľa telefónu (/app/pozadie/stav, /app/pozadie). Stavy sú tie, ktoré pozná device_tracker.
POKUSOV = 20
DOMA, PREC, NEVIE = "home", "not_home", "unavailable"
UDALOSTI = ("wifi", "bezwifi", "tep")                   # pripojil sa k Wi-Fi, je bez nej dlhšie ako 90 s, stále žije (Pritomnost.java)
ODCHOD_S = 90                                           # bez Wi-Fi kratšie je len výpadok, nie odchod
NAJSTARSIE = timedelta(days=2)                          # starší čas udalosti sa nezapíše, o udalosti sa len vie, že bola aspoň vtedy
# Otvorené spojenie so správami: ozvena skôr, ako ho telefón po šiestich minútach ticha zavrie (Udalosti.TICHO_MS), na vzdialenom
# vstupe skôr, ako ho po minúte zavrie verejná brána. Spojenie sa obnoví aj bez správ, databáza sa pozrie aspoň každú minútu.
OZVENA_POZADIA, OZVENA_VONKU, PRUD_POZADIA, POZRI_SPRAVY = 4 * 60, 50, 30 * 60, 60
VZDIALENE = frozenset({("POST", "/app/pozadie/stav"), ("GET", "/app/pozadie/prud"), ("POST", "/app/pozadie/poloha")})
TICHO_TELEFONU = timedelta(minutes=90)                  # telefón, ktorý sa toľko neozval, neznamená doma ani preč
PRITOMNOST_OBNOV = 60                                   # sekúnd; Home Assistant dostane stav aj bez zmeny
TELEFON = "device_tracker.redimo_domov_telefon_"        # rovnakú má integrácia (aplikacia.py)
PRITOMNOST_VERZIA = "1"                                 # znenie súhlasu; po jeho zmene ho človek musí vidieť znova
PRITOMNOST_SUHLAS = (
    "Keď to zapnete, tento telefón bude domu hlásiť, kedy sa pripojil k Wi-Fi a kedy bol bez nej dlhšie ako minútu a pol, so "
    "skutočným časom. Dom podľa toho vie, kedy ste prišli a odišli, a moduly ako odchod a svetlá to použijú rovnako ako ostatné "
    "zdroje toho, kto je doma. Polohu telefón nezisťuje ani neposiela, či je sieť domáca, rozhodne dom. Hlási len jeden váš "
    "telefón, ten, v ktorom to zapnete naposledy. Telefón, ktorý sa 90 minút neozve, neznamená doma ani preč. "
    "Dom si pamätá len posledný príchod a odchod. Bez prístupu zvonka odchod nezistí. Vypnúť to môžete "
    "kedykoľvek, dom potom zabudne, kedy ste prišli a odišli.")
PRITOMNOST_NIE = "Domácnosť príchody a odchody z telefónu nezapla. Požiadajte, prosím, správcu."
PRITOMNOST_TABLET = "Príchody a odchody môže hlásiť iba overený telefón."
PRITOMNOST_DOSPELY = "Príchody a odchody z telefónu si zapína len dospelý člen domácnosti, každý sám za seba."
NEHLASI = "Tento telefón príchody a odchody nehlási."


def teraz() -> datetime:
    return datetime.now(timezone.utc)


def cas(kedy: datetime) -> str:
    return kedy.strftime("%Y-%m-%dT%H:%M:%SZ")


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def na_podpis(ucel: str, domacnost: str, odtlacok: str, vyzva: str, ciel: str = "") -> bytes:
    """Čo zariadenie podpisuje. Číslo domu a odtlačok kľúča servera bránia tomu, aby podpis vylákal a použil iný server.
    `ciel` je pri potvrdení pozvánky pre iného člena jeho číslo, ide ako šiesty riadok; pozvánka pre seba ho nemá."""
    return "\n".join(("redimo-domov-aplikacia/v1", ucel, domacnost, odtlacok, vyzva, *([ciel] if ciel else []))).encode()


def spki(kluc: str, presne: bool = True) -> bytes | None:
    """Verejný kľúč P-256 v tvare DER, podľa neho sa dva kľúče porovnajú. None pre iný kľúč a s `presne` aj pre zápis, ktorý nie
    je jediný možný (base64url bez výplne): dva rôzne reťazce s tým istým kľúčom by inak prešli ako dva kľúče."""
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric import ec
    k = cl._verejny(kluc) if isinstance(kluc, str) else None
    if not isinstance(k, ec.EllipticCurvePublicKey):
        return None
    der = k.public_bytes(s.Encoding.DER, s.PublicFormat.SubjectPublicKeyInfo)
    return der if not presne or b64url(der) == kluc else None


def odtlacok_pinu(pin: str, sol: bytes | None = None) -> str:
    """„sol$odtlačok“ v šestnástkovej sústave. Pomalá funkcia s rovnakými voľbami, aké má trezor domu, PIN sa tak nedá
    vyskúšať naslepo ani z ukradnutej zálohy. Naraz ju počítajú najviac dve požiadavky."""
    sol = sol or secrets.token_bytes(PIN_SOL)
    with PIN_NARAZ:
        return f"{sol.hex()}${hashlib.scrypt(pin.encode(), salt=sol, n=2 ** 14, r=8, p=1, dklen=32).hex()}"


def over_pin(pin: str, ulozeny: str | None) -> bool:
    """Bez uloženého PIN-u sa počíta rovnako dlho, odpoveď tak nepovie ani časom, či ho človek má."""
    sol, _, _ = (ulozeny or "").partition("$")
    try:
        sol_b = bytes.fromhex(sol) if ulozeny else None
    except ValueError:
        sol_b = None
    skusany = odtlacok_pinu(pin, sol_b or bytes(PIN_SOL))
    return sol_b is not None and PIN.fullmatch(pin) is not None and hmac.compare_digest(skusany.encode(), ulozeny.encode())


def slaby_pin(pin: str) -> bool:
    return not PIN.fullmatch(pin) or len(set(pin)) == 1 or pin in "01234567890123456789" or pin in "98765432109876543210"


def _zoznam(text: str | None) -> list:
    """Hodnoty uložené v jednom stĺpci, oddelené čiarkou."""
    return [o for o in (text or "").split(",") if o]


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
        read_timeout=8, write_timeout=8, charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor), zamok="redimo-kanal")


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
                except (Odmietnute, Nedovolene):
                    raise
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
    DOPLNKY = {"pokusy": 0, "posledny": None, "balik": None, "vybity": False, "mlci": False}
    POLIA = {"zariadenie", "cislo", "samy", "skuska", "android", "vysledok", "bateria", "nabija", "teplota", "od", "videne"}

    def __init__(self, priecinok: Path, stav: Path, cas=time.time):
        self._start = cas()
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
            if set(ulozene) == set(self._s) and all(set(x) - self.DOPLNKY.keys() == self.POLIA
                                                     for x in ulozene["zariadenia"].values()):
                for x in ulozene["zariadenia"].values():
                    for k, v in self.DOPLNKY.items():
                        x.setdefault(k, v)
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
        if z["balik"] == self.cislo and (z["pokusy"] >= 5 or self._cas() - z["posledny"] < 3600):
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
            if smie:
                z = self._s["zariadenia"][ident]
                pocet = z["pokusy"] if z["balik"] == self.cislo else 0
                z.update(balik=self.cislo, posledny=self._cas(), pokusy=pocet + 1)
                if ident == self._s["prve"] and self._s["stiahlo"] is None:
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
            predosle = stare or next((x for x in s["zariadenia"].values() if x["zariadenie"] == zariadenie), None)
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
            nove.update({k: (predosle or {}).get(k, v) for k, v in self.DOPLNKY.items()})
            nove["mlci"] = False
            if nove["bateria"] is not None and nove["bateria"] >= 20:
                nove["vybity"] = False
            ma = {k: x for k, x in s["zariadenia"].items() if x["zariadenie"] != zariadenie
                  and type(x["videne"]) in (int, float) and t - x["videne"] <= self.ZABUDNI}
            najnovsie = sorted(ma, key=lambda k: ma[k]["videne"])[1 - self.NAJVIAC:]
            s["zariadenia"] = {**{k: ma[k] for k in najnovsie}, ident: nove}
            osvedcene = (cislo == self.cislo == s["vydanie"] and not skuska and s["overene"] != cislo
                         and (s["stiahlo"] is None or s["prve"] == ident) and suvisle and t - nove["od"] >= self.ZDRAVE)
            if osvedcene:
                s["overene"] = cislo
            smie = self._smie(ident) and not self._okolo_budika()
            zmena = stare is None or any(stare[k] != nove[k] for k in ("zariadenie", "cislo", "vysledok", "skuska", "mlci", "vybity", "bateria"))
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

    def tablety(self, mena, den, hlasit=False):
        prehlad, spravy = [], []
        with self._zamok:
            t = self._cas()
            for z in self._s["zariadenia"].values():
                id, bateria = z["zariadenie"], z["bateria"]
                if id not in mena or z["skuska"]:
                    continue
                mlci = t - z["videne"] >= 3600
                slaba = bateria is not None and bateria < 20 and not z["nabija"]
                stav = ("Hodinu sa neozval." if mlci else "Stav batérie nepoznám." if bateria is None else
                        f"Batéria {bateria} %" + (", nabíja sa." if z["nabija"] else "."))
                prehlad.append({"id": id, "nazov": mena[id], "stav": stav})
                druh = "mlci" if mlci else "vybity"
                treba = den and t - self._start >= 3600 if mlci else slaba
                if hlasit and treba and not z[druh]:
                    z[druh] = True
                    spravy.append((z, druh, f"Tablet {mena[id]} – {stav} Skontrolujte, prosím, napájanie."))
            if spravy:
                self._uloz()
        return prehlad, spravy

    def zopakuj(self, z, druh):
        with self._zamok:
            for x in self._s["zariadenia"].values():
                if x["zariadenie"] == z["zariadenie"]:
                    x[druh] = False
                    self._uloz()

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


def zapis(cesta: Path, obsah: dict, *, povinny=False) -> None:
    """Zapíše naraz. Plný disk aplikáciu nezastaví."""
    novy = cesta.with_name(cesta.name + ".novy")
    try:
        novy.write_text(json.dumps(obsah, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(novy, cesta)
    except OSError as e:
        if povinny:
            with contextlib.suppress(OSError):
                novy.unlink()
            raise
        print(f"Aplikácia: stav sa nedá zapísať ({type(e).__name__}).", file=sys.stderr, flush=True)


class ZmenyBudikov:
    """Kto budík naposledy nastavil v aplikácii: označenie budíka → osoba, čas, opakovanie, kedy a či ho už dom tak ukázal.
    Keď ho potom dom ukáže inak, zmenil ho niekto mimo aplikácie (hlas, Home Assistant) a záznam sa zabudne natrvalo, aj keby sa
    budík neskôr vrátil na ten istý čas. So `stav` je záznam v súbore služby a prežije reštart, bez neho je len v pamäti."""
    POLIA = {"osoba", "cas", "opakovanie", "kedy", "videne"}

    def __init__(self, stav: Path | None = None):
        self._subor, self._zamok, self.budiky = stav / "budiky.json" if stav else None, threading.Lock(), {}
        with contextlib.suppress(OSError, ValueError, TypeError, AttributeError):  # poškodený súbor: mená sa ukážu po zmene
            ulozene = json.loads(self._subor.read_text(encoding="utf-8"))
            if all(isinstance(z, dict) and set(z) == self.POLIA for z in ulozene.values()):
                self.budiky = ulozene

    def nastavil(self, oznacenie: str, osoba: str, cas_: str, opakovanie: str, kedy: str) -> None:
        with self._zamok:
            self.budiky[oznacenie] = {"osoba": osoba, "cas": cas_, "opakovanie": opakovanie, "kedy": kedy, "videne": False}
            self._uloz()

    def zmazal(self, oznacenie: str) -> None:
        with self._zamok:
            if self.budiky.pop(oznacenie, None) is not None:
                self._uloz()

    def over(self, nastavene: dict) -> None:
        """`nastavene` je {označenie: (čas, opakovanie)} budíkov, ktoré práve odpovedajú."""
        with self._zamok:
            zmena = False
            for oznacenie, z in list(self.budiky.items()):
                if oznacenie not in nastavene:
                    continue
                if nastavene[oznacenie] == (z["cas"], z["opakovanie"]):
                    zmena |= not z["videne"]
                    z["videne"] = True
                elif z["videne"]:
                    del self.budiky[oznacenie]
                    zmena = True
            if zmena:
                self._uloz()

    def vsetky(self) -> dict:
        with self._zamok:
            return {k: dict(z) for k, z in self.budiky.items()}

    def _uloz(self) -> None:
        if self._subor is not None:
            zapis(self._subor, self.budiky)


# --- príchod a odchod podľa telefónu ---------------------------------------------------------------------------------------


def cas_z(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def domaca_adresa(adresa: str, trasy: str) -> bool | None:
    """Je adresa v domácej sieti? Áno, keď do jej siete má tento stroj priamu cestu (bez brány) a je v nej aj smerovač
    z predvolenej cesty. VPN, sieť za iným smerovačom ani internet ňou nie sú. `trasy` je obsah /proc/net/route."""
    try:
        ip = ipaddress.IPv4Address(adresa)
        cesty = [c for c in (cert._cesta(r.split()) for r in trasy.splitlines()[1:] if len(r.split()) >= 8) if c]
    except ValueError:
        return None
    brany = [c[2] for c in cesty if c[2] is not None and c[1].prefixlen == 0]
    siete = [c[1] for c in cesty if c[2] is None and c[1].prefixlen and any(b in c[1] for b in brany)]
    return any(ip in siet for siet in siete) if siete else None


def po_hlaseni(z: dict, udalost: str, od: str, doma_siet: bool, teraz: str) -> dict:
    """Záznam človeka po platnom hlásení, ktoré je novšie ako všetky doterajšie. `od` je skutočný čas pripojenia alebo
    odpojenia, `doma_siet` hovorí, že hlásenie prišlo priamo z domácej siete. Telefón hlási vždy to, čo platí teraz (Pritomnost.java).

    Doma je len telefón, ktorého hlásenie o Wi-Fi práve prišlo z domácej siete; odinakiaľ sa nevie. Preč je hlásenie bez Wi-Fi,
    ktoré prišlo odinakiaľ. Hlásenie bez Wi-Fi, ktoré prišlo z domácej siete, zapíše, kedy človek odišiel, no z domu ho nepošle.
    Pravidelné `tep` nesie súčasný čas: z domácej siete je to Wi-Fi domu, odinakiaľ ostane preč len to, čo už preč bolo."""
    z = {**z, "ozvalo": teraz}
    if udalost == "tep":
        if not doma_siet:
            return {**z, "stav": PREC if z["stav"] == PREC else NEVIE}
        udalost = "wifi"
    if udalost == "wifi":
        if not doma_siet:
            return {**z, "stav": NEVIE}
        if z["stav"] != DOMA or (z["odisiel"] or "") > (z["prisiel"] or ""):
            z["prisiel"] = od
        return {**z, "stav": DOMA}
    novy = od > (z["prisiel"] or "")
    if novy:
        z["odisiel"] = od
    if doma_siet:
        return z
    return {**z, "stav": PREC if novy else NEVIE}


def stav_teraz(z: dict, teraz: datetime) -> str:
    """Telefón, ktorý sa dlho neozval, neznamená doma ani preč."""
    return NEVIE if z["ozvalo"] is None or teraz - cas_z(z["ozvalo"]) >= TICHO_TELEFONU else z["stav"]


class Pritomnost:
    """Telefóny, ktoré hlásia príchod a odchod svojho človeka. Každý dospelý má najviac jeden, ten, v ktorom to zapol naposledy.
    Pri ňom je verejná časť hlásiaceho kľúča, posledné poradie, stav a posledný príchod a odchod. História sa nevedie, vypnutím
    sa záznam človeka zmaže. Súbor je v stave služby, prečíta ho len ona a správca stroja. `zmena` povie strážcovi, že stav
    treba poslať do Home Assistanta."""
    POLIA = {"zariadenie", "kluc", "zapnute", "poradie", "stav", "ozvalo", "prisiel", "odisiel"}

    def __init__(self, stav: Path):
        self._subor, self._zamok, self.ludia, self.zmena = stav / "pritomnost.json", threading.Lock(), {}, True
        self.zmazat, self._prijate = set(), {}
        with contextlib.suppress(OSError, ValueError, TypeError, AttributeError):  # poškodený súbor: zapnú si to znova
            ulozene = json.loads(self._subor.read_text(encoding="utf-8"))
            self.zmazat = set(ulozene.pop("_zmazat", []))
            if all(isinstance(z, dict) and set(z) == self.POLIA for z in ulozene.values()):
                self.ludia = ulozene

    def zapni(self, osoba: str, zariadenie: str, kluc: str, kedy: str) -> None:
        """Nový telefón nahradí predošlý, ten sa už neohlási. Kým sa neozve, nevie sa."""
        with self._zamok:
            if osoba in self.zmazat:
                raise Nedovolene(503, "Ešte čakám na vymazanie histórie. Skúste to o chvíľu.")
            novy = {"zariadenie": zariadenie, "kluc": kluc, "zapnute": kedy, "poradie": 0, "stav": NEVIE,
                                 "ozvalo": None, "prisiel": None, "odisiel": None}
            self._uloz({**self.ludia, osoba: novy})
            self._prijate.pop(osoba, None)

    def vrat(self, osoba: str, zaznam: dict | None) -> None:
        """Záznam človeka, aký bol pred prepnutím telefónu, ktoré sa nedokončilo. Bez záznamu nebolo čo mazať ani v Home Assistante."""
        with self._zamok:
            ludia = {o: z for o, z in self.ludia.items() if o != osoba}
            self._uloz({**ludia, osoba: zaznam} if zaznam else ludia, () if zaznam else (osoba,))

    def vypni(self, osoba: str) -> bool:
        with self._zamok:
            if osoba not in self.ludia:
                return False
            self._uloz({o: z for o, z in self.ludia.items() if o != osoba})
            return True

    def nechaj(self, plati) -> None:
        """Zabudne každého, pre koho `plati(osoba, zariadenie)` už neplatí: odhlásený telefón, koniec členstva alebo dospelosti
        v dome, súhlas domácnosti vypnutý."""
        with self._zamok:
            ma = {o: z for o, z in self.ludia.items() if plati(o, z["zariadenie"])}
            if len(ma) != len(self.ludia):
                self._uloz(ma)

    def hlasiaci(self, zariadenie: str) -> tuple | None:
        """(osoba, hlásiaci kľúč) telefónu, ktorý teraz hlási; None pre každý iný."""
        with self._zamok:
            return next(((o, z["kluc"]) for o, z in self.ludia.items() if z["zariadenie"] == zariadenie), None)

    def prijmi(self, osoba: str, kluc: str, poradie: int, zmen) -> bool:
        """Zapíše `zmen(záznam)`, len keď je hlásenie novšie ako každé doterajšie; staré, prehodené a zopakované sa zahodia.
        False, keď medzitým človek prestal hlásiť alebo zapol iný telefón."""
        with self._zamok:
            z = self.ludia.get(osoba)
            if z is None or z["kluc"] != kluc:
                return False
            if poradie > z["poradie"]:
                nove = {**zmen(z), "poradie": poradie}
                t = cas_z(nove["ozvalo"])
                posledne = [v for v in self._prijate.get(osoba, ()) if t - v < timedelta(minutes=15)]
                # Dve rýchle obnovy po výpadku, ešte dve miesta pre skutočný odchod a návrat.
                if len(posledne) >= (2 if z["stav"] == nove["stav"] and z["odisiel"] == nove["odisiel"]
                                     and z["prisiel"] == nove["prisiel"] else 4):
                    raise Nedovolene(429, "Telefón sa hlási príliš často. Skúste to neskôr.")
                self._uloz({**self.ludia, osoba: nove})
                self._prijate[osoba] = [*posledne, t]
            return True

    def jeho(self, osoba: str) -> dict | None:
        with self._zamok:
            z = self.ludia.get(osoba)
            return dict(z) if z else None

    def stavy(self, teraz: datetime) -> dict:
        with self._zamok:
            return {o: stav_teraz(z, teraz) for o, z in self.ludia.items()}

    def _uloz(self, ludia: dict, hotove=()) -> None:
        zmazat = (self.zmazat | (self.ludia.keys() - ludia.keys())) - set(hotove)
        zapis(self._subor, {**ludia, **({"_zmazat": sorted(zmazat)} if zmazat else {})}, povinny=True)
        for o in self.ludia.keys() - ludia.keys():
            self._prijate.pop(o, None)
        self.ludia, self.zmazat, self.zmena = ludia, zmazat, True

    def vymazane(self, osoby) -> None:
        with self._zamok:
            if osoby:
                self._uloz(self.ludia, osoby)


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
    odomknute: tuple | None = None                      # (od, do, kľúč zámku) podľa hodín servera; inak je zámok zamknutý
    povysenie: tuple | None = None                      # (osoba, od, do, id): tablet koná za človeka, ktorý zadal PIN; len v pamäti
    vyzva_obalu: tuple[str, float, str | None] | None = None  # výzva, dokedy, kľúč na odomknutie alebo None na pridanie
    obal_zamok: bool = False
    plan: tuple | None = None
    overene: tuple | None = None
    prudy: int = 0
    rozhovor: list = field(default_factory=list)
    konverzacia: str | None = None
    kanal: str = field(default_factory=lambda: secrets.token_hex(12))
    odpoveda: threading.Lock = field(default_factory=threading.Lock)


class Jadro:
    """`dom` je kardea_app_dom.Dom, `ha` spojenie s Home Assistantom, `sklad` databáza, `odtlacok` patrí kľúču servera,
    `budiky` kto budíky naposledy nastavil."""

    def __init__(self, dom: kd.Dom, sklad, odtlacok: str, subory: Subory, obal: Obal, hodiny=teraz,
                 budiky: ZmenyBudikov | None = None, pritomnost: Pritomnost | None = None):
        self.dom, self.sklad, self.odtlacok, self.subory, self.obal, self._hodiny = dom, sklad, odtlacok, subory, obal, hodiny
        self.pritomnost, self._posiela, self._poslane = pritomnost, threading.Lock(), (None, 0.0)
        self._prepisy, self._snimky = [], {}
        self.pozadie = Pozadie(self)
        self._upratane = None
        self._pokusy = {}
        self._pokusy_kodov = {}
        self._tiche_od, self._tiche_zamok = None, threading.Lock()
        self.budiky = budiky or ZmenyBudikov()
        self.ha, self.relacie, self.vyzvy = None, {}, {}
        self._domacnost, self._listiny, self._ludia, self._zariadenia = None, None, {}, {}
        self._zamok, self._vypocet, self._pohlady, self._oznamuje = threading.RLock(), threading.Lock(), {}, threading.Lock()
        self._pin_ide = threading.Lock()
        self._zmena, self.verzia, self.prudov = threading.Condition(), 0, 0
        self._vysledky = {}
        if dom is not None:
            self._zmeny = deque(maxlen=2000)
            dom.zapis_zmenu = self._zmeny.append
            obal.zvonenia = dom.zvonenia

    # --- zmeny v dome a medzi ľuďmi ---

    def _meranie(self, p, prvky) -> int:
        if not self.dom.spojene:
            return 0
        return max((p.merania.get(i, 0) for i in prvky), default=0)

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
            zariadenia = self.sklad(lambda db: db.riadky(      # z PIN-u len to, či je; odtlačok číta až jeho overenie
                "SELECT id, osoba, nazov, kluc, verzia, zamok, telefon, pozadie, pin IS NOT NULL AS s_pinom, zobudenie, zobudenie_zmena "
                "FROM aplikacia_zariadenia WHERE odhlasene IS NULL"))
            pred = self._ludia, self._zariadenia
            self._ludia, self._zariadenia = {r["osoba"]: r for r in ludia}, {r["id"]: r for r in zariadenia}
            zmena = zmena or pred != (self._ludia, self._zariadenia)
        if zmena:
            if self.dom and self.dom.osobne:
                self.dom.osobne = {k: e for k, e in self.dom.osobne.items()
                                   if (par := self.kalendar(k)) and par[1] == e and self.kto(k)}
            self.obal.odhlasene(self._zariadenia)
            self.oznam_zmenu()

    def kalendar(self, osoba):
        if not osoba or not self.dom or not self.dom.profil.suhlas("osobny_kalendar"):
            return None
        profil = self._ludia.get(osoba, {}).get("profil")
        if not profil or sum(u["profil"] == profil for u in self._ludia.values()) != 1:
            return None
        o = self.dom.profil.osoba(profil)
        if o and o.kalendar and sum(x.kalendar == o.kalendar for x in self.dom.profil.osoby) == 1:
            return profil, o.kalendar
        return None

    def vazba(self, osoba):
        if par := self.kalendar(osoba):
            return self.dom.id("#".join((osoba, *par)))
        return None

    def obnov_kalendare(self):
        povolene = {}
        if self.dom.profil.suhlas("osobny_kalendar"):
            for r in self.sklad(lambda db: db.riadky("SELECT osoba, profil, entita FROM aplikacia_kalendar")):
                if self.kto(r["osoba"]) and self.kalendar(r["osoba"]) == (r["profil"], r["entita"]):
                    povolene[r["osoba"]] = r["entita"]
        if povolene != self.dom.osobne:
            self.dom.osobne = povolene
            self.dom.udalosti = {e: u for e, u in self.dom.udalosti.items() if e in self.dom.kalendare}
            if self.ha:
                self.ha._plan_o = 0
            self.oznam_zmenu()

    def uloz_dennik(self, uprac):
        teraz = int(self._hodiny().timestamp())
        davka = list(self._zmeny)[:500]

        def zapis(db):
            with db.transakcia():
                if uprac:
                    if self.dom.archiv:
                        db.zmen("DELETE FROM dom_dennik WHERE cas < %s", teraz - 30 * 86400)
                    else:
                        db.zmen("DELETE FROM dom_dennik")
                    if not self.dom.profil.suhlas("osobny_kalendar"):
                        db.zmen("DELETE FROM aplikacia_kalendar")
                for z in davka:
                    if not self.dom.archiv or not isinstance(z, dict) or type(z.get("cas")) is not int or not teraz - 300 <= z["cas"] <= teraz + 30:
                        continue
                    e = z.get("entita")
                    if not isinstance(e, str) or not all(isinstance(z.get(k), str) for k in ("beh", "druh", "automatizacia")):
                        continue
                    izba = self.dom._rolou.get(e) or self.dom.zariadenia.get(e, {}).get("izba") or ""
                    db.zmen("INSERT INTO dom_dennik (beh,cas,druh,izba,pocet,automatizacia,preco) VALUES (%s,%s,%s,%s,1,%s,%s) "
                            "ON DUPLICATE KEY UPDATE pocet=pocet+1", z["beh"][:64], z["cas"], z["druh"][:32], izba[:64],
                            z["automatizacia"][:100], str(z.get("preco") or "")[:120])
        if davka or uprac:
            self.sklad(zapis)
            for z in davka:
                if self._zmeny and self._zmeny[0] is z:
                    self._zmeny.popleft()

    def dennik(self, kto, udaje):
        if not kto.osoba or not kto.ludia or not self.dom.archiv:
            raise Odmietnute("Denník nie je zapnutý alebo ho nemôžete čítať.")
        pasmo = ZoneInfo(self.dom.profil.casove_pasmo)
        teraz = self._hodiny().astimezone(pasmo)
        izba = udaje.get("izba", "")
        try:
            od = datetime.strptime(udaje.get("den") or teraz.date().isoformat(), "%Y-%m-%d").replace(tzinfo=pasmo)
            if not isinstance(izba, str) or len(izba) > 64 or abs((od.date() - teraz.date()).days) > 30:
                raise ValueError
        except (ValueError, TypeError):
            raise Odmietnute("Vyberte miestnosť a deň z posledných 30 dní.") from None
        zaciatok = max(int(od.timestamp()), int(teraz.timestamp()) - 30 * 86400)
        riadky = self.sklad(lambda db: db.riadky(
            "SELECT cas,druh,izba,pocet,automatizacia,preco FROM dom_dennik WHERE cas >= %s AND cas < %s "
            "AND (%s='' OR izba=%s) ORDER BY cas DESC LIMIT 500", zaciatok, int((od + timedelta(days=1)).timestamp()), izba, izba))

        izby = {m.id: m.nazov for m in self.dom.profil.miestnosti}
        return [dict(r, miestnost=izby.get(r["izba"], "")) for r in riadky]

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
        clovek = self._ludia.get(osoba) or {}
        return kd.Kto(osoba, clovek.get("meno") or "Bez mena", prava, d.stav.uloha(osoba, kedy),
                      osoba in d.stav.spravcovia(), d.smie(osoba, "vidiet", cl.LUDIA, kedy), clovek.get("profil"))

    @property
    def zalozena(self) -> bool:
        return self._domacnost is not None

    @property
    def meno(self) -> str | None:
        """Vlastné meno domu v sieti, None, kým sa číslo domácnosti nevie."""
        d = self._domacnost
        return cert.vlastne_meno(d.cislo) if d else None

    # --- pridanie, prihlásenie a odhlásenie zariadenia ---

    def _over(self, kluc: str, podpis: str, ucel: str, vyzva: str, ciel: str = "") -> None:
        if not self.zalozena or not over_podpis(kluc, podpis, na_podpis(ucel, self._domacnost.cislo, self.odtlacok, vyzva, ciel)):
            raise Odmietnute("Zariadenie sa nepodarilo overiť. Skúste to, prosím, znova.")

    def pridaj(self, kod: str, kluc: str, podpis: str, nazov: str, adresa: str = "") -> dict:
        """Pozvánka sa použije, až keď zariadenie dokáže, že má k verejnému kľúču aj súkromný. Z dvoch súbežných ju dostane
        práve jedno, druhé sa dozvie, že ju už niekto použil."""
        pokus = self._pokus(adresa)
        if pokus is None:
            raise Nedovolene(429, PRIVELA_POKUSOV)
        odmietnute = False
        try:
            return self._pridaj(kod, kluc, podpis, nazov)
        except Odmietnute:
            odmietnute = True                           # nepodarený pokus ostane započítaný
            raise
        finally:
            if not odmietnute:
                self._vrat_pokus(adresa, pokus)

    def _pridaj(self, kod: str, kluc: str, podpis: str, nazov: str) -> dict:
        self.obnov()
        self._over(kluc, podpis, "nove", kod)
        znak = hashlib.sha256(kod.encode()).hexdigest()
        nazov = " ".join(nazov.split())[:60] or "Zariadenie bez mena"
        id = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(6))
        pouzita = ("UPDATE aplikacia_pozvanky SET pouzita=%s WHERE odtlacok=%s AND pouzita IS NULL AND zrusena IS NULL "
                   "AND do>%s")

        def pridaj(db):
            """Pozvánka sa použije v tej istej transakcii, v ktorej pribudne zariadenie, a len keď platí aj jej tvorca."""
            with db.transakcia():
                kedy = cas(self._hodiny())
                if [r["id"] for r in db.riadky("SELECT id FROM aplikacia_listiny ORDER BY poradie")] != self._listiny:
                    return None
                if db.jeden("SELECT id FROM aplikacia_zariadenia WHERE id=%s AND kluc=%s", id, kluc):
                    return self.kto(db.jeden("SELECT osoba FROM aplikacia_zariadenia WHERE id=%s", id)["osoba"])
                if db.jeden("SELECT id FROM aplikacia_zariadenia WHERE kluc=%s", kluc):
                    return "Tento kľúč tu už bol. Vytvorte v aplikácii nový a požiadajte o novú pozvánku."
                p = db.jeden("SELECT osoba, telefon, tvorca, pouzita, zrusena, do FROM aplikacia_pozvanky WHERE odtlacok=%s", znak)
                if p is None or p["pouzita"] is None and (p["zrusena"] or p["do"] <= kedy):
                    return STARA_POZVANKA
                if p["pouzita"]:
                    return POUZITA
                kto = self.kto(p["osoba"])
                if kto is None:
                    return "Tento človek už členom domácnosti nie je."
                if p["tvorca"] is not None and not self._smie_pozvat(p["tvorca"], p["osoba"]):
                    return STARA_POZVANKA
                if db.zmen(pouzita, kedy, znak, kedy) != 1:
                    return POUZITA
                db.zmen("INSERT INTO aplikacia_zariadenia (id, osoba, nazov, kluc, pridane, naposledy, oznamit, pozval, telefon) "
                        "VALUES (%s,%s,%s,%s,%s,%s,1,%s,%s)", id, kto.osoba, nazov, kluc, kedy, kedy, p["tvorca"], p["telefon"])
                return kto
        kto = self.sklad(pridaj)
        if kto is None:
            self.obnov()
            kto = self.sklad(pridaj)
            if kto is None:
                raise Nedovolene(503, "Členstvo sa práve mení. Skúste to o chvíľu.")
        if isinstance(kto, str):
            raise Odmietnute(kto)
        self.obnov()
        threading.Thread(target=self.oznam_pridane, daemon=True).start()
        return {"ok": True, "id": id, "meno": kto.meno}

    def _smie_pozvat(self, tvorca: str, osoba: str) -> bool:
        """Smie ten, kto pozvánku v aplikácii vydal, ju vydať aj teraz? Kto medzičasom prišiel o členstvo alebo právo, tomu
        prestanú platiť aj kódy, ktoré si stihol pripraviť."""
        kto = self.kto(tvorca)
        if kto is None:
            return False
        try:
            self._pozvany(kto, osoba)
        except Nedovolene:
            return False
        return True

    def _pokus(self, adresa: str) -> float | None:
        """Pokus o pridanie z tejto adresy sa započíta už pri prijatí, aby ani súbežné požiadavky neprekročili desať nepodarených
        za desať minút. Kód sa tak nedá hádať ani pomaly. None, keď je ich už priveľa."""
        t = time.monotonic()
        with self._zamok:
            jeho = [x for x in self._pokusy_kodov.pop(adresa, ()) if t - x < OKNO_POKUSOV]
            smie = len(jeho) < POKUSOV_KODU
            jeho += [t] * smie
            if jeho:
                self._pokusy_kodov[adresa] = jeho
            for stara in list(self._pokusy_kodov)[:-NAJVIAC_ADRIES]:
                del self._pokusy_kodov[stara]
            return t if smie else None

    def _vrat_pokus(self, adresa: str, pokus: float) -> None:
        """Podarený pokus, alebo taký, ktorý nezastavil kód, ale porucha, sa do nepodarených nepočíta."""
        with self._zamok:
            jeho = self._pokusy_kodov.get(adresa, [])
            if pokus in jeho:
                jeho.remove(pokus)
            if not jeho:
                self._pokusy_kodov.pop(adresa, None)

    def oznam_pridane(self) -> None:
        """Správy o nových zariadeniach, ktoré ešte neodišli. Čakajú v databáze, kým ich Home Assistant neprijme, aj cez reštart
        služby. Volá sa po pridaní a každú sekundu zo strážcu."""
        if self.ha is None or not self._oznamuje.acquire(blocking=False):
            return
        try:
            cakaju = self.sklad(lambda db: db.riadky("SELECT id, osoba, nazov, pridane, pozval, prijali FROM aplikacia_zariadenia "
                                                     "WHERE oznamit=1 ORDER BY pridane, id"))
            for z in cakaju:
                kto = self.kto(z["osoba"]) or kd.Kto(z["osoba"], (self._ludia.get(z["osoba"]) or {}).get("meno") or "Bez mena")
                pridane = datetime.strptime(z["pridane"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                prijali = set(_zoznam(z["prijali"]))
                if not self._oznam_pridanie(kto, z["nazov"], z["id"], z["pozval"], pridane, prijali):
                    if prijali:
                        self.sklad(lambda db: db.zmen("UPDATE aplikacia_zariadenia SET prijali=%s WHERE id=%s",
                                                      ",".join(sorted(prijali)), z["id"]))
                    continue
                hotovo = "UPDATE aplikacia_zariadenia SET oznamit=0, pozval=NULL, prijali=NULL WHERE id=%s"
                self.sklad(lambda db, id=z["id"]: db.zmen(hotovo, id))
        finally:
            self._oznamuje.release()

    def _oznam_pridanie(self, kto: kd.Kto, nazov: str, id: str, tvorca: str | None, pridane=None, prijali=None) -> bool:
        """O novom zariadení sa dozvedia správcovia, ten, komu patrí, aj ten, kto pozvánku vydal. Nepozvaný telefón tak
        neostane bez povšimnutia. `pridane` je skutočný čas pridania, aj keď správa odchádza neskôr."""
        t = (pridane or self._hodiny()).astimezone(ZoneInfo(self.dom.profil.casove_pasmo))
        return self._napis({*self._domacnost.stav.spravcovia(), kto.osoba, tvorca},
                           f"Do aplikácie Redimo Domov pribudlo zariadenie: {nazov}. Patrí: {kto.meno}. Pridané {t.day}. "
                           f"{t.month}. o {t.hour}:{t.minute:02}. Ak ste ho nepridali vy, odhláste ho v aplikácii v časti "
                           f"Zariadenia alebo na domácom počítači príkazom bin/domov aplikacia odhlas {id}.", dorucit=True, prijali=prijali)

    def _napis(self, osoby: set, text: str, dorucit: bool = False, prijali=None, *, oznam=False, telefonom=True) -> bool:
        """Potvrdenia o odoslaní sa musia vzťahovať na každého adresáta. Bez `telefonom` ide správa len bežnou cestou, aj keď má
        človek zapnuté správy z domu v telefóne."""
        komu = {self._ludia[o]["profil"] for o in osoby if o in self._ludia and self.kto(o)} - {None}
        if prijali is None:
            prijali = set()
        komu -= prijali
        if not komu:
            return bool(prijali)
        if telefonom and self.dom and self.dom.profil.suhlas("pozadie_spravy"):
            prijali.update(self.pozadie.zarad({"text": text, "osoby": komu, "sukromne": True,
                                              "znacka": secrets.token_hex(16), "oznam": oznam}))
            komu -= prijali
            if not komu:
                return True
        data = {"text": text, "osoby": sorted(komu), "sukromne": True}
        if dorucit:
            data["potvrdit"] = True
        try:
            von = self.ha.zavolaj("call_service", domain="script", service="redimo_domov_napis",
                                  service_data=data,
                                  **({"return_response": True} if dorucit else {}))
        except BezSpojenia:
            return False
        if not dorucit:
            return True
        vysledok = ((von or {}).get("response") or {}).get("prijali")
        if isinstance(vysledok, list):
            prijali.update(o for o in komu if o in vysledok)
        return komu <= prijali

    def _pridane(self, id: str) -> dict:
        self.obnov()
        z = self._zariadenia.get(id)
        if z is None or self.kto(z["osoba"]) is None:
            raise Odmietnute(ODHLASENE)
        return z

    def nova_vyzva(self, id: str, token: str = "") -> str:
        """Len pre pridané zariadenie: cudzie by inak vedelo zaplniť pamäť a ostatných nepustiť. Výzvu vypýtanú s cookie
        prihlásenia toho istého zariadenia smie na potvrdenie človeka použiť len to prihlásenie."""
        self._pridane(id)
        vyzva, r = secrets.token_urlsafe(32), self.relacie.get(token)
        relacia = r.token if r is not None and r.zariadenie == id else None
        with self._zamok:
            jeho = list(self.vyzvy.get(id, {}).items())[1 - VYZIEV_ZARIADENIA:]
            self.vyzvy[id] = {**dict(jeho), vyzva: (time.monotonic() + VYZVA, self._hodiny(), relacia)}
        return vyzva

    def prihlas(self, id: str, vyzva: str, podpis: str) -> Relacia:
        z = self._pridane(id)
        with self._zamok:                               # výzva platí raz, aj keď sa overenie nepodarí
            do = self.vyzvy.get(id, {}).pop(vyzva, (0,))[0]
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

    def odhlas(self, id: str, vlastne=False) -> bool:
        """Koniec zariadenia, či o ňom rozhodol správca alebo ono samo. S tým istým kľúčom sa už nevráti."""
        def zapis(db):
            # Odhlásenie musí fungovať aj počas prechodu zo staršej schémy.
            riadok = db.jeden("SELECT * FROM aplikacia_zariadenia WHERE id=%s", id) if vlastne else None
            pole = ", odhlasil=id" if riadok and "odhlasil" in riadok else ""
            return db.zmen(f"UPDATE aplikacia_zariadenia SET odhlasene=%s, pin=NULL{pole} WHERE id=%s AND odhlasene IS NULL",
                           cas(self._hodiny()), id) == 1
        return self.sklad(zapis)

    def odhlas_sa(self, r: Relacia) -> None:
        """Zariadenie sa odhlásilo samo."""
        self._skonci(r.zariadenie, vlastne=True)

    def _skonci(self, id: str, vlastne=False) -> None:
        """Skončia všetky prihlásenia zariadenia aj jeho otvorené obrazovky a nedostane ani nové vydanie."""
        self.odhlas(id, vlastne=vlastne)
        with self._zamok:
            self.vyzvy.pop(id, None)
            self.relacie = {k: x for k, x in self.relacie.items() if x.zariadenie != id}
        self.obnov()

    # --- pozvánka a zariadenia z aplikácie ---

    def potvrd(self, r: Relacia, vyzva: str, podpis: str, osoba: str = "") -> dict:
        """Čerstvý podpis kľúčom zariadenia, ktorý telefón odomkne len odtlačkom, tvárou alebo heslom. Platí v tejto relácii na
        jednu pozvánku pre člena `osoba` (prázdne je pre seba), ktorý je v podpise, a dve minúty od vzniku výzvy. Výzva musí
        patriť tejto relácii, nie inému prihláseniu toho istého zariadenia. Podpis na prihlásenie tu neplatí, má iný účel."""
        with self._zamok:                               # výzva platí raz, aj keď sa overenie nepodarí
            r.overene = None
            do, vznikla, relacia = self.vyzvy.get(r.zariadenie, {}).pop(vyzva, (0, None, None))
        try:
            if do <= time.monotonic():
                raise Odmietnute("Potvrdenie trvalo pridlho.")
            if relacia != r.token:
                raise Odmietnute("Výzva patrí inému prihláseniu.")
            self._over(self._pridane(r.zariadenie)["kluc"], podpis, "potvrdenie", vyzva, osoba)
        except Odmietnute:
            raise Nedovolene(403, "Potvrdenie sa nepodarilo. Skúste to, prosím, znova.") from None
        r.overene = vznikla, osoba
        return {"ok": True, "do": int((vznikla + OVERENIE).timestamp() * 1000)}

    def _pozvany(self, kto: kd.Kto, osoba: str) -> kd.Kto:
        """Pre koho smie človek pozvánku vydať alebo zrušiť: pre seba, správca aj pre iného člena. Dieťa, hosť ani tablet nie."""
        if kto.osoba is None or kto.uloha in BEZ_POZVANOK:
            raise Nedovolene(403, NEPOZVE)
        osoba = osoba or kto.osoba
        if osoba != kto.osoba and not kto.spravca:
            raise Nedovolene(403, kd.NESMIE)
        ciel = self.kto(osoba)
        if ciel is None:
            raise Nedovolene(403, "Tento človek už členom domácnosti nie je.")
        return ciel

    def vydaj_pozvanku(self, osoba: str | None, tvorca: str | None, adresa: str, platnost: timedelta,
                       pred=None, *, telefon=False) -> tuple | None:
        """(obsah QR, koniec platnosti). Kód je len v QR, v databáze ostane jeho odtlačok a kto pozvánku vydal. Staré pozvánky
        maže krok 15-aplikacia, služba mazať nesmie. `pred(db, kedy)` beží v tej istej transakcii pred vložením; keď vráti
        False, pozvánka nevznikne a výsledok je None. Keď sa stratí odpoveď na potvrdenie transakcie, opakovanie vráti ten istý
        kód a strop ani `pred` znova nepočíta."""
        kod, kedy = secrets.token_urlsafe(24), self._hodiny()
        znak = hashlib.sha256(kod.encode()).hexdigest()

        def vydaj(db) -> bool:
            with db.transakcia():
                if db.jeden("SELECT odtlacok FROM aplikacia_pozvanky WHERE odtlacok=%s", znak):
                    return True                         # predošlý pokus prešiel, len sa jeho výsledok nedoručil
                if pred and not pred(db, kedy):
                    return False
                db.zmen("INSERT INTO aplikacia_pozvanky (odtlacok, osoba, do, tvorca, vydana, telefon) "
                        "VALUES (%s,%s,%s,%s,%s,%s)", znak, osoba, cas(kedy + platnost), tvorca, cas(kedy), int(telefon))
                return True
        if not self.sklad(vydaj):
            return None
        udaje = {"v": 1, "dom": self._domacnost.cislo, "meno": self.meno, "ip": adresa, "odtlacok": self.odtlacok, "kod": kod}
        return "redimo-domov://pozvanka?" + urlencode(udaje), kedy + platnost

    def vydaj_pripravu(self) -> tuple:
        """(kód, koniec platnosti) do QR na prípravu nového tabletu. V databáze ostane len jeho odtlačok. Kód dovolí jediné
        stiahnutie balíka, pridať zariadenie ním nejde, to robí až pozvánka. Vypršané kódy sa pri tom zmažú."""
        kod, kedy = secrets.token_urlsafe(24), self._hodiny()

        def vydaj(db) -> None:
            with db.transakcia():
                db.zmen("DELETE FROM aplikacia_priprava WHERE do<%s", cas(kedy))
                db.zmen("INSERT INTO aplikacia_priprava (odtlacok, do) VALUES (%s,%s)",
                        hashlib.sha256(kod.encode()).hexdigest(), cas(kedy + PRIPRAVA))
        self.sklad(vydaj)
        return kod, kedy + PRIPRAVA

    def pouzi_pripravu(self, kod: str) -> bool:
        """Platí kód z QR na prípravu tabletu? Platí raz: kto sa pýta, ten ho aj minie."""
        if not KOD_PRIPRAVY.fullmatch(kod):
            return False
        znak, kedy = hashlib.sha256(kod.encode()).hexdigest(), cas(self._hodiny())
        sql = "UPDATE aplikacia_priprava SET pouzita=%s WHERE odtlacok=%s AND pouzita IS NULL AND do>%s"
        return self.sklad(lambda db: db.zmen(sql, kedy, znak, kedy)) == 1

    def nova_pozvanka(self, r: Relacia, kto: kd.Kto, osoba: str, adresa: str) -> dict:
        """Kód na obrazovku telefónu. Vymeniť ho znamená vydať nový: predošlý nepoužitý od toho istého človeka pre toho istého
        člena tým prestane platiť. Strop, zrušenie predošlého a nový kód idú naraz, ani súbežné požiadavky ho neobídu."""
        ciel, kedy = self._pozvany(kto, osoba), self._hodiny()
        with self._zamok:                               # jedno potvrdenie, jedna pozvánka
            overene, r.overene = r.overene, None
        if overene is None or (overene[1] or kto.osoba) != ciel.osoba or not kedy - OVERENIE <= overene[0] <= kedy:
            raise Nedovolene(403, POTVRDTE, potvrdit=True)

        def pred(db, kedy: datetime) -> bool:
            vydane = db.jeden("SELECT COUNT(*) AS n FROM aplikacia_pozvanky WHERE tvorca=%s AND vydana>%s",
                              kto.osoba, cas(kedy - ZA))["n"]
            if vydane >= VYDANYCH:
                return False
            self._zrus(db, ciel.osoba, kto.osoba, cas(kedy))
            return True
        vydana = self.vydaj_pozvanku(ciel.osoba, kto.osoba, adresa, POZVANKA_APP, pred)
        if vydana is None:
            raise Nedovolene(429, PRIVELA_POZVANOK)
        odkaz, do = vydana
        minut = int(POZVANKA_APP.total_seconds()) // 60
        return {"ok": True, "odkaz": odkaz, "meno": ciel.meno, "do": int(do.timestamp() * 1000),
                "sekund": int(POZVANKA_APP.total_seconds()),
                "sprava": f"Kód platí raz a {minut} minút. Kto ho odfotí, bude v aplikácii vystupovať ako {ciel.meno}."}

    @staticmethod
    def _zrus(db, osoba: str, tvorca: str | None, kedy: str) -> int:
        """Nepoužité pozvánky pre tohto člena. S `tvorca` len tie, ktoré vydal on. Koniec platnosti sa skráti na čas zrušenia:
        predošlá verzia servera po návrate `zrusena` nepozná, platnosť áno."""
        sql = ("UPDATE aplikacia_pozvanky SET zrusena=%s, do=%s WHERE osoba=%s AND pouzita IS NULL AND zrusena IS NULL "
               "AND do>%s")
        if tvorca:
            return db.zmen(sql + " AND tvorca=%s", kedy, kedy, osoba, kedy, tvorca)
        return db.zmen(sql, kedy, kedy, osoba, kedy)

    def zrus_pozvanku(self, kto: kd.Kto, osoba: str) -> dict:
        """Správca zruší každú nepoužitú pozvánku pre toho člena, ostatní len tie, ktoré vydali sami."""
        ciel, kedy = self._pozvany(kto, osoba), cas(self._hodiny())
        zrusene = self.sklad(lambda db: self._zrus(db, ciel.osoba, None if kto.spravca else kto.osoba, kedy))
        return {"ok": True, "sprava": "Pozvánka je zrušená, kód už neplatí." if zrusene else "Platná pozvánka tu nebola."}

    def zariadenia(self, r: Relacia, kto: kd.Kto) -> dict:
        """Vlastné zariadenia, na tablete len on sám. Správca vidí aj ostatných členov a tablety, zo zariadení len názov a časy."""
        self.obnov()
        riadky = self.sklad(lambda db: db.riadky("SELECT id, osoba, nazov, pridane, naposledy FROM aplikacia_zariadenia "
                                                 "WHERE odhlasene IS NULL ORDER BY pridane, id"))

        def tvar(z: dict) -> dict:
            return {"id": z["id"], "nazov": z["nazov"], "pridane": z["pridane"], "naposledy": z["naposledy"],
                    "toto": z["id"] == r.zariadenie}
        vlastne = [tvar(z) for z in riadky if (z["osoba"] == kto.osoba if kto.osoba else z["id"] == r.zariadenie)]
        von = {"ok": True, "zariadenia": vlastne}
        if kto.spravca:                                 # člen bez zariadenia je tu tiež, aby mu správca mohol vydať pozvánku
            ostatni = {o: k for o in self._domacnost.stav.clenovia if o != kto.osoba and (k := self.kto(o))}
            if any(z["osoba"] is None for z in riadky):
                ostatni[None] = kd.TABLET
            von["clenovia"] = [{"osoba": o, "meno": k.meno, "zariadenia": [tvar(z) for z in riadky if z["osoba"] == o]}
                               for o, k in sorted(ostatni.items(), key=lambda x: (x[0] is None, x[1].meno.lower()))]
        return von

    def odhlas_zariadenie(self, r: Relacia, kto: kd.Kto, id: str) -> dict:
        """Vlastné zariadenie odhlási každý, správca aj zariadenie iného člena alebo tablet. Cudzie sa ostatným javí ako
        neexistujúce."""
        self.obnov()
        z = self._zariadenia.get(id)
        vlastne = z is not None and (z["osoba"] == kto.osoba if kto.osoba else id == r.zariadenie)
        if z is None or not (vlastne or kto.spravca):
            raise Nedovolene(404, NIE_JE_ZARIADENIE)
        self._skonci(id)
        return {"ok": True, "sprava": "Zariadenie je odhlásené. Vrátiť sa môže len s novou pozvánkou."}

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
        kto = self.kto(self._osoba(r)) if self._zije(r) else None
        if kto is None:
            self.relacie.pop(token, None)
            return None
        self._ozvalo_sa(r)
        return r, kto

    # --- čerstvé potvrdenie človeka ---

    def _cerstve(self, r: Relacia, vyzva: str, podpis: str, ucel: str, kluc: str) -> None:
        """Čerstvý podpis s daným účelom. Výzva platí raz, aj keď sa overenie nepodarí, minútu a len v prihlásení, ktoré si ju
        vypýtalo. Podpis s iným účelom tu neplatí. Nepodarené overenie (403) prihlásenie nekončí."""
        with self._zamok:
            do, _, relacia = self.vyzvy.get(r.zariadenie, {}).pop(vyzva, (0, None, None))
        try:
            if do <= time.monotonic() or relacia != r.token:
                raise Odmietnute(NEPOTVRDENE)
            self._over(kluc, podpis, ucel, vyzva)
        except Odmietnute:
            raise Nedovolene(403, NEPOTVRDENE) from None

    # --- zámok aplikácie: zariadenie človeka sa otvorí až po jeho overení ---

    def _kluc_zamku(self, r: Relacia) -> str | None:
        """Druhý kľúč zariadenia, ktorý telefón použije len po overení tváre, odtlačku alebo zámku obrazovky. None je bez zámku,
        spoločný tablet ho nemá nikdy."""
        return (self._zariadenia.get(r.zariadenie) or {}).get("zamok") if r.osoba is not None else None

    def zamknute(self, r: Relacia) -> bool:
        """Jediné miesto, kde sa rozhoduje o zámku. Odomknutie je len v pamäti tohto prihlásenia a patrí jednému kľúču zámku: po
        reštarte aj po výmene kľúča je zamknuté. Keď sa hodiny vrátia pred čas odomknutia, je tiež zamknuté."""
        kluc = self._kluc_zamku(r)
        if kluc is None:
            return False
        o = r.odomknute
        return o is None or o[2] != kluc or not o[0] <= self._hodiny() < o[1]

    def stav_zamku(self, r: Relacia) -> dict:
        """`zapnuty`, `mozno` (zámok sa tu dá zapnúť) a `do`, koniec odomknutia v ms, null keď je zamknuté alebo bez zámku."""
        zapnuty, o = self._kluc_zamku(r) is not None, r.odomknute
        do = int(o[1].timestamp() * 1000) if zapnuty and o and not self.zamknute(r) else None
        return {"zapnuty": zapnuty, "mozno": r.osoba is not None, "do": do}

    def stav_obalu(self, r: Relacia) -> dict:
        stav = self.stav_zamku(r)
        ma = stav["zapnuty"]
        pridat = stav["mozno"] and not ma
        von = {"ok": True, "csrf": r.csrf, "zamyka": ma, "zamknute": ma and stav["do"] is None,
               "kluc": False, "pridat": pridat, "daSaPridat": pridat}
        if stav["do"] is not None:
            von["ostava"] = max(1, (stav["do"] - self._ms() + 999) // 1000)
        return von

    def vyzvi_obal(self, r: Relacia) -> str:
        """Obal podpisuje pre oba účely rovnaký text. Účel určí stav zámku pri vydaní výzvy v tejto relácii."""
        with self._zamok:
            v = secrets.token_urlsafe(32)
            r.vyzva_obalu = v, time.monotonic() + VYZVA, self._kluc_zamku(r)
            r.obal_zamok = True
            return v

    def podpis_obalu(self, r: Relacia, udaje: dict, adresa: str) -> None:
        """Obrazovka posiela len podpis poslednej výzvy. Spotrebuje ju aj neúspešný pokus."""
        with self._zamok:
            vyzva, r.vyzva_obalu = r.vyzva_obalu, None
        pridat = udaje["akcia"] == "obal_pridaj"
        if vyzva is None:
            raise Nedovolene(403, NEPOTVRDENE)
        v, do, povodny = vyzva
        if do <= time.monotonic() or udaje.get("vyzva", v) != v:
            raise Nedovolene(403, NEPOTVRDENE)
        if not pridat and self._kluc_zamku(r) is None:
            raise Nedovolene(401, BEZ_ZAMKU, zrusene=True, chyba=BEZ_ZAMKU)
        if pridat != (povodny is None):
            raise Nedovolene(403, NEPOTVRDENE)
        ident, podpis = udaje.get("id", ""), udaje.get("podpis", "")
        starsi = "verejny" not in udaje and (ident == r.zariadenie or self.obal.patri(ident) == r.zariadenie)
        if pridat:
            kluc = udaje.get("kluc" if starsi else "verejny", "")
            der = self._novy_kluc_zamku(r, kluc)
        else:
            kluc = self._kluc_zamku(r)
            if kluc != povodny:
                raise Nedovolene(401, ZAMOK_ZMENENY, zrusene=True, chyba=ZAMOK_ZMENENY)
            der = spki(kluc)
        if starsi:
            try:
                self._over(kluc, podpis, "zamok-zapni" if pridat else "odomknutie", v)
            except Odmietnute:
                raise Nedovolene(403, NEPOTVRDENE) from None
        else:
            if der is None or ident != "o." + b64url(hashlib.sha256(der).digest()):
                raise Nedovolene(401, ODHLASENE, zrusene=True, chyba=ODHLASENE)
            adresy = (cert.MENO, self.meno, adresa)
            if not any(over_podpis(kluc, podpis, f"redimo-domov/odomknutie/v1\nhttps://{a}\n{v}".encode())
                       for a in adresy if a):
                raise Nedovolene(403, NEPOTVRDENE)
        if pridat:
            self._uloz_zamok(r, kluc)
        else:
            self._odomkni_na(r, kluc)

    def _odomkni_na(self, r: Relacia, kluc: str) -> None:
        t = self._hodiny()
        with self._zamok:
            r.odomknute = t, t + ODOMKNUTE, kluc
        self.oznam_zmenu()                              # otvorené obrazovky sa hneď dozvedia, čo smú ukázať

    def odomkni(self, r: Relacia, vyzva: str, podpis: str) -> dict:
        """Podpis výzvy kľúčom zámku s vlastným účelom. Podpis na prihlásenie ani kľúčom zariadenia tu neplatí."""
        kluc = self._kluc_zamku(r)
        if kluc is None:
            raise Nedovolene(409, BEZ_ZAMKU)
        self._cerstve(r, vyzva, podpis, "odomknutie", kluc)
        self._odomkni_na(r, kluc)
        return {"ok": True, "zamok": self.stav_zamku(r)}

    def dotyk(self, r: Relacia) -> None:
        """Dotyk človeka predĺži bežiace odomknutie aj PIN tabletu od posledného dotyku. Zamknuté neodomkne, skončený PIN
        nevráti. Iné požiadavky ich nepredlžujú."""
        t, p = self._hodiny(), self._povysenie(r)
        with self._zamok:
            if (o := r.odomknute) is not None and not self.zamknute(r):
                r.odomknute = o[0], min(o[0] + timedelta(hours=1), t + ODOMKNUTE), o[2]
            if p is not None and r.povysenie is p:
                r.povysenie = p[0], p[1], min(p[1] + timedelta(minutes=30), t + POVYSENIE), p[3]

    def zamkni(self, r: Relacia, odchod: bool) -> None:
        """Hneď, alebo s `odchod` minútu po tom, čo človek z aplikácie odišiel. PIN tabletu skončí vždy hneď."""
        t = self._hodiny()
        with self._zamok:
            r.povysenie = None
            if not odchod:
                r.odomknute = None
            elif (o := r.odomknute) is not None:
                r.odomknute = o[0], min(o[1], t + PO_ODCHODE), o[2]
        self.oznam_zmenu()

    def zapni_zamok(self, r: Relacia, kluc: str, vyzva: str, podpis: str) -> dict:
        """Človek si zámok zapne sám. Nový kľúč musí byť iný ako kľúč zariadenia, aj keď je inak zapísaný, a výzvu podpíše hneď
        po overení človeka. Kľúč zapnutého zámku sa vymeniť nedá, najprv ho treba vypnúť: inak by stačilo chvíľu odomknuté
        zariadenie na kľúč bez overenia."""
        self._novy_kluc_zamku(r, kluc)
        self._cerstve(r, vyzva, podpis, "zamok-zapni", kluc)
        return self._uloz_zamok(r, kluc)

    def _novy_kluc_zamku(self, r: Relacia, kluc: str) -> bytes:
        if r.osoba is None:
            raise Nedovolene(403, ZAMOK_TABLET)
        z = self._pridane(r.zariadenie)
        if z["zamok"] is not None:
            raise Nedovolene(409, ZAMOK_JE)
        der = spki(kluc)
        hlasi = self.pritomnost.hlasiaci(r.zariadenie) if self.pritomnost else None
        if der is None or der == spki(z["kluc"], presne=False) or hlasi and kluc == hlasi[1]:
            raise Nedovolene(403, NEPOTVRDENE)
        return der

    def _uloz_zamok(self, r: Relacia, kluc: str) -> dict:
        sql = "UPDATE aplikacia_zariadenia SET zamok=%s WHERE id=%s AND zamok IS NULL AND odhlasene IS NULL"
        if self.sklad(lambda db: db.zmen(sql, kluc, r.zariadenie)) != 1:
            raise Nedovolene(409, ZAMOK_JE)            # súbežné zapnutie s iným kľúčom bolo rýchlejšie
        self.obnov()
        self._odomkni_na(r, kluc)
        return {"ok": True, "sprava": "Zámok je zapnutý. Aplikácia sa otvorí až po overení odtlačkom, tvárou alebo zámkom "
                                      "obrazovky.", "zamok": self.stav_zamku(r)}

    def vypni_zamok(self, r: Relacia, vyzva: str, podpis: str) -> dict:
        """Ochranu oslabí len čerstvý podpis kľúčom zámku s vlastným účelom, nestačí, že je aplikácia práve odomknutá. Keď kľúč
        medzitým zmenilo iné prihlásenie, nič sa nevypne a povie sa to."""
        kluc = self._kluc_zamku(r)
        if kluc is None:
            raise Nedovolene(409, BEZ_ZAMKU)
        self._cerstve(r, vyzva, podpis, "zamok-vypni", kluc)
        sql = "UPDATE aplikacia_zariadenia SET zamok=NULL WHERE id=%s AND zamok=%s"
        vypnute = self.sklad(lambda db: db.zmen(sql, r.zariadenie, kluc))
        self.obnov()
        if vypnute != 1:
            raise Nedovolene(409, ZAMOK_ZMENENY)
        return {"ok": True, "sprava": "Zámok je vypnutý.", "zamok": self.stav_zamku(r)}

    # --- PIN na spoločnom tablete ---

    def _pin_zapnuty(self) -> bool:
        """Dovolila to domácnosť? Bez odpovede nie. Otázka je v ZMENY.md."""
        return self.dom is not None and self.dom.profil.suhlas("tablet_pin")

    def _s_pinom(self) -> set:
        """Ľudia, ktorí majú PIN pri pridanom telefóne."""
        return {z["osoba"] for z in self._zariadenia.values() if z.get("s_pinom") and z["osoba"]}

    def _dospely(self, osoba: str | None) -> kd.Kto | None:
        kto = self.kto(osoba) if osoba else None
        return kto if kto is not None and kto.uloha in DOSPELI else None

    def _povysenie(self, r: Relacia) -> tuple | None:
        """(osoba, od, do), kým tablet koná za človeka, ktorý zadal PIN. Skončí, keď uplynie, keď sa hodiny vrátia pred jeho
        začiatok, keď domácnosť PIN vypne a keď človek prestane byť dospelým členom, PIN zruší alebo odhlási telefón s ním."""
        p = r.povysenie
        if p is None:
            return None
        if p[1] <= self._hodiny() < p[2] and self._pin_zapnuty() and p[0] in self._s_pinom() and self._dospely(p[0]):
            return p
        with self._zamok:
            if r.povysenie is p:
                r.povysenie = None
        return None

    def _osoba(self, r: Relacia) -> str | None:
        """Za koho relácia práve koná: človek zariadenia, na tablete po PIN-e ten, kto ho zadal, inak None."""
        p = self._povysenie(r) if r.osoba is None else None
        return p[0] if p else r.osoba

    def stav_povysenia(self, r: Relacia) -> dict | None:
        """Kto tablet odomkol PIN-om a o koľko sekúnd sa zamkne; None bez povýšenia."""
        p = self._povysenie(r) if r.osoba is None else None
        kto = p and self.kto(p[0])
        return {"id": p[3], "osoba": p[0], "meno": kto.meno,
                "sekund": max(0, int((p[2] - self._hodiny()).total_seconds()))} if kto else None

    def _ponuka_pin(self) -> list:
        """Komu tablet ponúkne PIN: každému dospelému členovi, či PIN má alebo nie, aby zoznam neprezradil, kto ho má."""
        if not self._pin_zapnuty() or not self.zalozena:
            return []
        ludia = [(k.meno, o) for o in self._domacnost.stav.clenovia if (k := self._dospely(o))]
        return [{"osoba": o, "meno": m} for m, o in sorted(ludia, key=lambda x: (x[0].lower(), x[1]))]

    def zadaj_pin(self, r: Relacia, osoba: str, pin: str) -> tuple:
        """(kód, telo). Správny PIN povýši toto prihlásenie tabletu na práva človeka na dve minúty. Nesprávny PIN, neznámy človek
        aj človek bez PIN-u dostanú tú istú odpoveď, počítajú sa rovnako dlho a rátajú sa medzi pokusy. Pokus sa započíta už
        pri prijatí, piaty rovno aj so zámkom zadávania, aby ho nepreskočili ani súbežné požiadavky, ani pád služby."""
        if r.osoba is not None:
            return 401, {"chyba": PIN_LEN_TABLET}
        if not self._pin_zapnuty():
            return 401, {"chyba": PIN_VYPNUTY}
        self.obnov()
        with self._pin_ide:                             # celý pokus naraz: správny PIN nesmie zrušiť pokusy, ktoré ešte bežia
            kedy = self._hodiny()
            zamyka = self.sklad(lambda db: self._pokus_pin(db, r.zariadenie, kedy))
            if zamyka == "den":
                return 423, {"chyba": "Denný limit pokusov je vyčerpaný. Skúste to neskôr."}
            if zamyka is None:
                return 423, {"chyba": PIN_PRIVELA}
            kto = self._dospely(osoba) if osoba in self._s_pinom() else None
            sql = "SELECT pin FROM aplikacia_zariadenia WHERE osoba=%s AND pin IS NOT NULL AND odhlasene IS NULL"
            ulozeny = (self.sklad(lambda db: db.jeden(sql, osoba)) or {}).get("pin") if kto else None
            spravny = over_pin(pin, ulozeny)
            zamknute, oznam = self.sklad(lambda db: self._vysledok_pin(
                db, r.zariadenie, kto.osoba if ulozeny else None, spravny, zamyka, kedy))
        if oznam:
            threading.Thread(target=self.oznam_pin, daemon=True).start()
        if not spravny:
            return (423, {"chyba": PIN_PRIVELA}) if zamknute else (401, {"chyba": PIN_ZLY})
        with self._zamok:
            r.povysenie = kto.osoba, kedy, kedy + POVYSENIE, secrets.token_urlsafe(16)
        self.oznam_zmenu()                              # otvorené obrazovky tabletu dostanú nový popis
        return 200, {"ok": True, "povysenie": self.stav_povysenia(r)}

    @staticmethod
    def _pokus_pin(db, id: str, kedy: datetime) -> bool | str | None:
        """Započíta pokus na tablete `id`. None, keď je zadávanie zamknuté, True, keď ho tento pokus zamkol."""
        with db.transakcia():
            z = db.jeden("SELECT pin_chyby, pin_zamknute, pin_pokusy FROM aplikacia_zariadenia WHERE id=%s", id)
            if z["pin_zamknute"] is not None and z["pin_zamknute"] > cas(kedy):
                return None
            pokusy = [v for v in _zoznam(z["pin_pokusy"]) if v > cas(kedy - timedelta(days=1))]
            if len(pokusy) >= 20:
                return "den"
            db.zmen("UPDATE aplikacia_zariadenia SET pin_pokusy=%s WHERE id=%s", ",".join([*pokusy, cas(kedy)]), id)
            if z["pin_zamknute"] is not None:           # zámok uplynul, ráta sa odznova
                db.zmen("UPDATE aplikacia_zariadenia SET pin_komu=NULL WHERE id=%s", id)
            chyby = 1 + (0 if z["pin_zamknute"] is not None else z["pin_chyby"])
            zamkne = chyby >= PIN_POKUSOV
            db.zmen("UPDATE aplikacia_zariadenia SET pin_chyby=%s, pin_zamknute=%s WHERE id=%s",
                    chyby, cas(kedy + PIN_ZAMKNUTE) if zamkne else None, id)
            return zamkne

    @staticmethod
    def _vysledok_pin(db, id: str, osoba: str | None, spravny: bool, zamyka: bool, kedy: datetime) -> tuple:
        """(zadávanie je zamknuté, čaká správa). `osoba` má PIN a pokus bol za ňu. Správny PIN vynuluje pokusy, len keď sa
        medzitým neskúšalo za nikoho iného: inak by sa dalo hádať cudzí PIN donekonečna, stačilo by občas zadať vlastný.
        Komu povedať, že niekto za neho skúšal, odloží do `pin_oznam` ten pokus, ktorý zadávanie zamkol. Správny PIN sa do
        denného limitu nepočíta, inak by bežné zadávanie počas dňa zamklo tablet aj tomu, kto PIN pozná."""
        with db.transakcia():
            z = db.jeden("SELECT pin_zamknute, pin_komu, pin_oznam, pin_pokusy FROM aplikacia_zariadenia WHERE id=%s", id)
            komu = _zoznam(z["pin_komu"])
            if spravny and cas(kedy) in (pokusy := _zoznam(z["pin_pokusy"])):
                pokusy.remove(cas(kedy))
                db.zmen("UPDATE aplikacia_zariadenia SET pin_pokusy=%s WHERE id=%s", ",".join(pokusy) or None, id)
            if spravny and set(komu) <= {osoba}:
                db.zmen("UPDATE aplikacia_zariadenia SET pin_chyby=0, pin_zamknute=NULL, pin_komu=NULL WHERE id=%s", id)
                return False, False
            if osoba and not spravny and osoba not in komu:
                komu.append(osoba)
            if not zamyka:
                db.zmen("UPDATE aplikacia_zariadenia SET pin_komu=%s WHERE id=%s", ",".join(komu) or None, id)
                return z["pin_zamknute"] is not None and z["pin_zamknute"] > cas(kedy), False
            oznam = list(dict.fromkeys([*_zoznam(z["pin_oznam"]), *komu]))
            db.zmen("UPDATE aplikacia_zariadenia SET pin_komu=NULL, pin_oznam=%s WHERE id=%s", ",".join(oznam) or None, id)
            return True, bool(komu)

    def oznam_pin(self) -> None:
        """Správy ľuďom, za ktorých niekto na tablete skúšal PIN, kým sa zadávanie nezamklo. Čakajú v databáze, kým ich Home
        Assistant neprijme, aj cez reštart služby; strážca ich skúša znova. Posiela vždy len jedno vlákno."""
        if self.ha is None or not self._oznamuje.acquire(blocking=False):
            return
        try:
            for z in self.sklad(lambda db: db.riadky(
                    "SELECT id, nazov, pin_oznam FROM aplikacia_zariadenia WHERE pin_oznam IS NOT NULL")):
                text = (f"Na tablete {z['nazov']} niekto päťkrát za sebou skúšal PIN a aspoň raz zadal s vaším menom nesprávny PIN. "
                        "Zadávanie PIN-u je tam teraz na 15 minút zamknuté. Ak ste to neboli vy, zmeňte si PIN vo svojom "
                        "telefóne v aplikácii Redimo Domov.")
                if self._napis(set(_zoznam(z["pin_oznam"])), text):
                    self.sklad(lambda db: db.zmen("UPDATE aplikacia_zariadenia SET pin_oznam=NULL WHERE id=%s AND pin_oznam=%s",
                                                  z["id"], z["pin_oznam"]))
        finally:
            self._oznamuje.release()

    def _prekazka_pin(self, r: Relacia, kto: kd.Kto) -> str:
        """Prečo si človek PIN v tomto zariadení nastaviť nemôže, prázdne, keď môže."""
        return (PIN_VYPNUTY if not self._pin_zapnuty() else PIN_TELEFON if not self._telefon(r) else
                PIN_DOSPELY if kto.uloha not in DOSPELI else "")

    def pin_stav(self, r: Relacia, kto: kd.Kto) -> dict:
        """Čo o svojom PIN-e vidí človek v telefóne: či sa dá nastaviť, a nezávisle od toho, či ho má, aby ho vedel zrušiť, aj keď
        domácnosť PIN medzitým vypla. Samotný PIN ani jeho odtlačok nikdy."""
        prekazka = self._prekazka_pin(r, kto)
        toto = r.osoba is not None and bool((self._zariadenia.get(r.zariadenie) or {}).get("s_pinom"))
        return {"ok": True, "mozno": not prekazka, "nastaveny": r.osoba is not None and r.osoba in self._s_pinom(),
                "toto": toto, "sprava": prekazka}

    def nastav_pin(self, r: Relacia, kto: kd.Kto, pin: str, vyzva: str, podpis: str) -> dict:
        """Len vo vlastnom telefóne dospelého, po čerstvom overení človeka podpisom kľúčom zariadenia s účelom pin. PIN patrí
        k tomuto telefónu: nastavenie v inom telefóne predošlý zruší a odhlásením telefónu PIN zanikne."""
        if prekazka := self._prekazka_pin(r, kto):
            raise Nedovolene(403, prekazka)
        if slaby_pin(pin):
            raise Nedovolene(400, PIN_TVAR)
        self._cerstve(r, vyzva, podpis, "pin", self._pridane(r.zariadenie)["kluc"])
        ulozeny = odtlacok_pinu(pin)

        def zapis_pin(db) -> int:
            """Najprv tento telefón, a len keď je stále pridaný, zruší PIN v ostatných."""
            with db.transakcia():
                zapisane = db.zmen("UPDATE aplikacia_zariadenia SET pin=%s WHERE id=%s AND odhlasene IS NULL",
                                   ulozeny, r.zariadenie)
                if zapisane == 1:
                    db.zmen("UPDATE aplikacia_zariadenia SET pin=NULL WHERE osoba=%s AND id<>%s", kto.osoba, r.zariadenie)
                return zapisane
        zapisane = self.sklad(zapis_pin)
        self.obnov()
        if zapisane != 1:                               # zariadenie medzitým odhlásili, PIN v inom telefóne ostal
            raise Odmietnute(ODHLASENE)
        return {"ok": True, "sprava": "PIN je nastavený. Na tablete na stene ním na dve minúty otvoríte, čo smiete vy."}

    def zrus_pin(self, r: Relacia) -> dict:
        """Každý len svoj, kedykoľvek, aj keď to domácnosť medzitým vypla. Tablet, ktorý ním je práve odomknutý, sa hneď vráti."""
        if r.osoba is None:
            raise Nedovolene(403, PIN_TELEFON)
        sql = "UPDATE aplikacia_zariadenia SET pin=NULL WHERE osoba=%s AND pin IS NOT NULL"
        zrusene = self.sklad(lambda db: db.zmen(sql, r.osoba))
        self.obnov()
        return {"ok": True, "sprava": "PIN je zrušený, na tablete už neplatí." if zrusene else "PIN nastavený nebol."}

    # --- obal pre Android ---

    def hlasenie(self, r: Relacia, udaje: dict, skuska: bool) -> tuple:
        obal = self.obal.hlasenie(r.zariadenie, udaje, skuska)
        if obal is None:
            return 400, {"ok": False, "obal": 0, "sprava": "Tomuto zariadeniu nerozumiem. Aktualizujte, prosím, aplikáciu."}
        if not skuska and r.verzia != int(udaje["cislo"]):
            r.verzia, r.zapisane = int(udaje["cislo"]), 0.0
            self._ozvalo_sa(r)
        volba = self._volba_zobudenia(r) if r.osoba is None else None
        return 200, {"ok": True, "obal": obal, **({"zobudenie": volba[0], "zmena": volba[1]} if volba else {})}

    # --- zobudenie spoločného tabletu pohybom ---

    def _zobudenie_dovolene(self) -> bool:
        """Dovolila to domácnosť? Bez odpovede nie."""
        return self.dom is not None and self.dom.profil.suhlas("tablet_zobudenie")

    def zrus_zobudenie_bez_suhlasu(self) -> None:
        """Po odvolaní súhlasu sa voľby správcu zrušia: tablety kameru pri najbližšom hlásení vypnú a po novom súhlase ostane
        vypnutá, kým ju správca znova nezapne. Databáza sa pýta, len keď niektorá voľba zapnutá je."""
        if self._zobudenie_dovolene() or not any(z["zobudenie"] for z in self._zariadenia.values()):
            return
        self.sklad(lambda db: db.zmen("UPDATE aplikacia_zariadenia SET zobudenie=0, zobudenie_zmena=zobudenie_zmena+1 "
                                      "WHERE zobudenie=1"))
        self.obnov()

    def _volba_zobudenia(self, r: Relacia) -> tuple | None:
        """(zapnúť, poradie voľby) pre tablet, None, kým správca nevolil. Kamera v tablete beží, len kým to domácnosť dovoľuje."""
        self.zrus_zobudenie_bez_suhlasu()
        z = self._zariadenia.get(r.zariadenie)
        if not z or z["osoba"] is not None or not z["zobudenie_zmena"]:
            return None
        return bool(z["zobudenie"]) and self._zobudenie_dovolene(), int(z["zobudenie_zmena"])

    def zobudenie_tabletu(self, r: Relacia, kto: kd.Kto, udaje: dict) -> dict:
        """Správca z vlastného telefónu zapne alebo vypne zobudenie tabletu pohybom. Obraz ani zvuk tablet nikam neposiela,
        do stránky príde len správa, že pri ňom niekto je. Voľbu si tablet vezme pri najbližšom hlásení obalu."""
        volba = udaje.get("zobudenie")
        if volba not in ("0", "1"):
            raise ValueError(volba)
        if r.osoba is None or not kto.spravca or not self._telefon(r):     # osobný tablet správcu nestačí
            raise Nedovolene(403, kd.NESMIE)
        if not self._zobudenie_dovolene():
            raise Nedovolene(403, ZOBUDENIE_NIE)
        id = udaje.get("id", "")
        z = self._zariadenia.get(id)
        sql = ("UPDATE aplikacia_zariadenia SET zobudenie=%s, zobudenie_zmena=zobudenie_zmena+1 "
               "WHERE id=%s AND osoba IS NULL AND odhlasene IS NULL")
        if not z or z["osoba"] is not None or not self.sklad(lambda db: db.zmen(sql, int(volba), id)):
            raise Nedovolene(404, NIE_JE_ZARIADENIE)
        self.obnov()
        return {"ok": True, "id": id, "zobudenie": volba == "1"}

    def pozna_obal(self, ident: str) -> bool:
        """Je zariadenie pridané a jeho človek stále členom? Odhlásené nedostane ani nové vydanie."""
        id = self.obal.patri(ident)
        with contextlib.suppress(Odmietnute):
            return id is not None and bool(self._pridane(id))
        return False

    def _tablety(self, hlasit=False):
        mena = {id: z["nazov"] for id, z in self._zariadenia.items() if z["osoba"] is None}
        hodina = self._hodiny().astimezone(ZoneInfo(self.dom.profil.casove_pasmo)).hour
        prehlad, spravy = self.obal.tablety(mena, 8 <= hodina < 20, hlasit)
        if spravy:
            threading.Thread(target=self._oznam_tablety, args=(spravy,), daemon=True).start()
        return prehlad

    def _oznam_tablety(self, spravy):
        for z, druh, text in spravy:
            if not self._napis(set(self._domacnost.stav.spravcovia()), text, dorucit=True):
                self.obal.zopakuj(z, druh)

    def kontrola_obalu(self) -> None:
        if self.dom.spojene and self.zalozena and self.dom.profil.modul("dohlad"):
            self._tablety(True)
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

    # --- príchod a odchod podľa telefónu ---

    def _pritomnost_zapnuta(self) -> bool:
        """Dovolila to domácnosť? Bez odpovede nie. Otázka je v ZMENY.md."""
        return self.pritomnost is not None and self.dom is not None and self.dom.profil.suhlas("pritomnost_aplikacia")

    def _pozadie_zapnute(self) -> bool:
        """Dovolila domácnosť aspoň jednu vec, pre ktorú telefón beží na pozadí? Bez toho vzdialený vstup nič neprijme."""
        p = self.dom.profil if self.dom is not None else None
        return self._pritomnost_zapnuta() or bool(p and (p.suhlas("poloha") or p.suhlas("pozadie_spravy")))

    def _smie_bezat(self, osoba: str | None, zariadenie: str) -> bool:
        """Beh na pozadí: pridaný telefón toho istého človeka, ktorému ho dovoľuje aspoň jeden súhlas domácnosti (príchod a odchod
        dospelým, správy z domu alebo zdieľanie polohy)."""
        z, kto = self._zariadenia.get(zariadenie), self.kto(osoba) if osoba else None
        if not (z and z["telefon"] and z["osoba"] == osoba and kto):
            return False
        p = self.pozadie
        return (self._pritomnost_zapnuta() and kto.uloha in DOSPELI or p.smie(kto, "poloha")
                or p.smie(kto, "pozadie_spravy") and bool(kto.profil))

    def _telefon(self, r: Relacia) -> bool:
        return r.osoba is not None and bool(self._zariadenia.get(r.zariadenie, {}).get("telefon"))

    def _smie_hlasit(self, osoba: str, zariadenie: str) -> bool:
        """Telefón je pridaný, patrí tomu istému človeku a ten je dospelým členom domu."""
        z, kto = self._zariadenia.get(zariadenie), self.kto(osoba)
        return bool(z and z["telefon"] and z["osoba"] == osoba and kto and kto.uloha in DOSPELI)

    def _prekazka(self, r: Relacia, kto: kd.Kto) -> str:
        """Prečo si človek príchody a odchody v tomto zariadení zapnúť nemôže, prázdne, keď môže."""
        return (PRITOMNOST_NIE if not self._pritomnost_zapnuta() else PRITOMNOST_TABLET if not self._telefon(r) else
                PRITOMNOST_DOSPELY if kto.uloha not in DOSPELI else "")

    def pritomnost_stav(self, r: Relacia, kto: kd.Kto) -> dict:
        """Čo o svojich príchodoch a odchodoch vidí človek: či si to tu môže zapnúť, či to hlási niektorý jeho telefón a či
        tento, a kedy naposledy prišiel a odišiel. O iných nič."""
        p = self.pritomnost.jeho(kto.osoba) if kto.osoba and self._pritomnost_zapnuta() else None
        prekazka = self._prekazka(r, kto)
        return {"ok": True, "mozno": not prekazka, "zapnute": p is not None, "toto": bool(p) and p["zariadenie"] == r.zariadenie,
                "verzia": PRITOMNOST_VERZIA, "suhlas": PRITOMNOST_SUHLAS, "sprava": prekazka,
                "prisiel": p and p["prisiel"], "odisiel": p and p["odisiel"]}

    def zapni_pozadie(self, r: Relacia, kto: kd.Kto, ucel: str = "") -> dict:
        """Človek zapne beh na pozadí vo svojom telefóne. Dostane nový kľúč v tvare, ktorý prijme obal, a dom si nechá len jeho
        odtlačok. Kľúčom sa telefón len ohlási a prevezme správy pre toho istého človeka, nič neovládne. Príchod a odchod hlási,
        len keď to domácnosť dovolila a človek je dospelý. Predošlý telefón toho istého človeka sa tým odmlčí.

        `ucel` poloha: beh len pre zdieľanie polohy, príchod a odchod sa tým nezapne, má vlastný súhlas. Kto ich už hlási, tomu
        ostanú s novým kľúčom. Prepnutie telefónu sa zapíše celé alebo vôbec."""
        if ucel not in ("", "poloha"):
            raise ValueError(ucel)
        if r.osoba is None or not self._smie_bezat(r.osoba, r.zariadenie):
            raise Nedovolene(403, self._prekazka(r, kto) or PRITOMNOST_TABLET)
        kluc = secrets.token_urlsafe(32)
        h = odtlacok_kluca(kluc)
        hlasi = not self._prekazka(r, kto) and (ucel != "poloha" or self.pritomnost.jeho(r.osoba) is not None)
        pred = self.pritomnost.jeho(r.osoba) if hlasi else None

        def prepni(db):
            self.pozadie.novy_kluc(db, r, h)
            if hlasi:                                   # posledné, databáza sa pri jeho chybe vráti sama
                try:
                    self.pritomnost.zapni(r.osoba, r.zariadenie, "sha256:" + h, cas(self._hodiny()))
                except OSError:                         # plný disk nie je chyba spojenia s databázou
                    raise Nedovolene(503, "Zapnutie sa nepodarilo uložiť. Skúste to, prosím, o chvíľu.") from None
        try:
            self.pozadie.zapis(prepni)
        except Exception:
            if hlasi and (self.pritomnost.jeho(r.osoba) or {}).get("kluc") == "sha256:" + h:
                with contextlib.suppress(OSError):     # databáza zápis nepotvrdila, telefón hlási ďalej ako doteraz
                    self.pritomnost.vrat(r.osoba, pred)
            raise
        self.obnov()
        self.pozadie.zobud()
        return {"ok": True, "kluc": kluc, "spravy": self.pozadie.spravy_idu(r.osoba, r.zariadenie)}

    def vypni_pritomnost(self, kto: kd.Kto) -> dict:
        """Každý len za seba, kedykoľvek, aj keď to domácnosť medzitým vypla. Kľúč behu na pozadí prestane platiť, správy do telefónu
        prestanú chodiť a hlásenia sa zmažú hneď."""
        if kto.osoba is None:
            raise Nedovolene(403, PRITOMNOST_TABLET)
        self.pozadie.zapis(self.pozadie.vypni, kto.osoba)
        self.obnov()
        self.pozadie.zobud()
        zmazane = self.pritomnost is not None and self.pritomnost.vypni(kto.osoba)
        if self.pritomnost and kto.osoba in self.pritomnost.zmazat:
            self.pritomnost_do_domu(nutne=True)
            if kto.osoba in self.pritomnost.zmazat:
                raise Nedovolene(503, "Hlásenie je vypnuté. Na vymazanie histórie ešte čakám.")
        return {"ok": True, "spravy": False, "sprava": "Vypnuté. Dom zabudol, kedy ste prišli a odišli." if zmazane else
                "Príchody a odchody z telefónu zapnuté neboli."}

    def hlasenie_pritomnosti(self, udaje: dict, adresa: str) -> dict:
        """Hlásenie telefónu na pozadí bez prihlásenia (Sluzba.posli): kluc, co, pred, voliteľne percent a nabija. Kto hlási, určí
        len kľúč, dom má jeho odtlačok. Iné polia sa ticho preskočia a nič z nich sa neverí. Odpoveď nepovie nič z domu, ani či
        hlásenie niečo zmenilo. 401 dostane len kľúč, ktorý už neplatí, telefón ho potom zahodí. Či hlásenie prišlo z domácej
        siete, rozhoduje dom podľa adresy, z ktorej prišlo."""
        kluc = udaje.get("kluc", "")
        with self._zamok:
            teraz = time.monotonic()
            self._pokusy = {a: v for a, v in self._pokusy.items() if v and teraz - v[-1] < 900}
            if len(self._pokusy) >= 512 and adresa not in self._pokusy:
                raise Nedovolene(429, "Priveľa pokusov. Skúste to neskôr.")
            pokusy = [v for v in self._pokusy.get(adresa, ()) if teraz - v < 900]
            if len(pokusy) >= POKUSOV:
                raise Nedovolene(429, "Priveľa pokusov. Skúste to neskôr.")
            self._pokusy[adresa] = [*pokusy, teraz]
        self.obnov()
        h = odtlacok_kluca(kluc) if KLUC_POZADIA.fullmatch(kluc) else None
        telefon = self.pozadie.telefon(h)
        if telefon is None:
            raise Odmietnute(NEHLASI)
        with self._zamok:
            with contextlib.suppress(ValueError):
                self._pokusy.get(adresa, []).remove(teraz)
        udalost, pred = udaje.get("co"), _cele(udaje.get("pred"), 0, 10 ** 9 - 1)
        if udalost not in UDALOSTI or pred is None:
            raise ValueError(udalost)
        if udalost == "bezwifi" and pred < ODCHOD_S:
            return {"ok": True}                         # krátky výpadok Wi-Fi odchod nie je (Pritomnost.ODCHOD_MS)
        osoba, zariadenie = telefon
        jeho = self.pritomnost.hlasiaci(zariadenie) if self._pritomnost_zapnuta() and self._smie_hlasit(osoba, zariadenie) else None
        if jeho != (osoba, "sha256:" + h):
            return {"ok": True}                         # telefón beží pre správy alebo polohu, príchod a odchod nehlási
        t = self._hodiny()
        doma_siet = self.v_domacej_sieti(adresa)
        if doma_siet is None:
            raise Nedovolene(503, "Domácu sieť teraz neviem overiť.")
        od = t if udalost == "tep" else t - min(timedelta(seconds=pred), NAJSTARSIE)
        # Poradie udalostí je ich skutočný čas: zopakované a staršie hlásenie už nič nezmení.
        self.pritomnost.prijmi(osoba, jeho[1], int(od.timestamp()), lambda z: po_hlaseni(z, udalost, cas(od), doma_siet, cas(t)))
        return {"ok": True}

    @staticmethod
    def v_domacej_sieti(adresa: str) -> bool | None:
        try:
            return domaca_adresa(adresa, (cert.PROC_NET / "route").read_text(encoding="ascii"))
        except OSError:
            return None

    def treba_poslat_pritomnost(self) -> bool:
        return self.pritomnost is not None and (self.pritomnost.zmena or time.monotonic() - self._poslane[1] >= PRITOMNOST_OBNOV)

    def pritomnost_do_domu(self, nutne: bool = False) -> None:
        """Stav telefónov do Home Assistanta, vo vlastnom vlákne strážcu: po každej zmene a raz za minútu, aby ho mal hneď aj po
        svojom reštarte. Mlčiaci telefón tu prejde na „nevie sa“ aj bez hlásenia. Kto už hlásiť nesmie, toho dom zabudne.
        Záznam pri osobe sa mení, len keď treba. Volá sa až po obnove členov a zariadení, inak by zabudol všetkých."""
        if self.pritomnost is None or not self._posiela.acquire(blocking=nutne):
            return
        try:
            p, t = self.pritomnost, time.monotonic()
            if not (nutne or self.treba_poslat_pritomnost()):
                return
            p.zmena, zapnuta = False, self._pritomnost_zapnuta()
            p.nechaj(lambda osoba, zariadenie: zapnuta and self._smie_hlasit(osoba, zariadenie))
            stavy = p.stavy(self._hodiny())
            zmazat = sorted(p.zmazat)
            if not stavy and not zmazat and not self._poslane[0]:
                self._poslane = {}, t
                return
            if not nutne and not zmazat and stavy == self._poslane[0] and t - self._poslane[1] < PRITOMNOST_OBNOV:
                return
            try:
                von = self.ha.zavolaj("redimo_domov/aplikacia_pritomnost", stavy={o: {"stav": s} for o, s in stavy.items()},
                                      zmazat=zmazat)
                if not isinstance(von, dict) or von.get("ok") is not True:
                    raise BezSpojenia(MLCI)
                chcem = {v["ucet"]: v["entita"] for v in (von.get("osoby") or {}).values() if v.get("ucet")}
                # Súbežný zápis domácej siete mohol prepojenie prepísať. Pri obnove ho znova over.
                k_osobam(self.ha, chcem, TELEFON)
                if zmazat and von.get("zmazane") != zmazat:
                    raise BezSpojenia(MLCI)
                p.vymazane(zmazat)
            except BezSpojenia:
                p.zmena = True                          # skúsi sa znova o sekundu
                return
            self._poslane = stavy, t
        finally:
            self._posiela.release()

    # --- čo človek vidí ---

    def _tiche(self, akcia="", id="", osoba=None):
        """Stíšenia celého domu. Hodina opravy sa ráta len pri známom stave dohľadu."""
        dom, teraz = self.dom, self._hodiny()
        nalezy, stav = dom.udrzba(), dom._stav(kd.DOHLAD)
        vie = dom.spojene and stav[0] not in ("unknown", "unavailable") and isinstance(stav[1].get("udrzba"), list)

        def zmen(db):
            with db.transakcia():
                riadky = {r["id"]: r for r in db.riadky("SELECT * FROM aplikacia_tiche LIMIT 200")}
                for znak, r in list(riadky.items()):
                    od = r["opravene"]
                    if znak == id and akcia == "hlas" or vie and od and od <= cas(teraz - timedelta(hours=1)):
                        db.zmen("DELETE FROM aplikacia_tiche WHERE id=%s", znak)
                        del riadky[znak]
                    elif vie and (znak in nalezy) == bool(od):
                        db.zmen("UPDATE aplikacia_tiche SET opravene=%s WHERE id=%s", None if od else cas(teraz), znak)
                if akcia == "stis" and id not in riadky:
                    if not vie or id not in nalezy or len(riadky) >= 200:
                        raise Nedovolene(400, "Toto hlásenie sa nedá stíšiť. Skontrolujte zoznam hlásení.")
                    kluc, text = nalezy[id]
                    db.zmen("INSERT INTO aplikacia_tiche (id, kluc, sprava, osoba, kedy) VALUES (%s,%s,%s,%s,%s)",
                            id, kluc, text, osoba, cas(teraz))
                    riadky[id] = dict(id=id, kluc=kluc, sprava=text, osoba=osoba, kedy=cas(teraz))
                return riadky
        return self.sklad(zmen)

    def obnov_tiche(self):
        if not self._tiche_zamok.acquire(blocking=False):
            return
        try:
            tiche = sorted(r["kluc"] for r in self._tiche().values())
            if tiche != (self.dom._stav(kd.DOHLAD)[1].get("tiche") or []):
                self.ha.zavolaj("fire_event", 5, event_type="redimo_domov_dohlad_zapis", event_data={"tiche": tiche})
        except BezSpojenia:
            pass                                        # pri ďalšej kontrole znova
        finally:
            self._tiche_zamok.release()

    def _hlasenia(self, kto, stena):
        if not (kto.plny or kto.osoba is None) or "udrzba" not in self.dom._stav(kd.DOHLAD)[1]:
            return
        tiche = self._tiche()
        stena["pozor"].extend({"id": id, "text": text, "pocka": True, **({"ticho": id} if kto.plny else {})}
                              for id, (_, text) in self.dom.udrzba().items() if id not in tiche)
        stena["tiche"] = [{"id": id, "text": r["sprava"], "kedy": r["kedy"],
                           "kto": (self._ludia.get(r["osoba"]) or {}).get("meno", "")} for id, r in tiche.items()]

    def pohlad(self, kto: kd.Kto) -> kd.Pohlad:
        """Rovnaký človek na viacerých obrazovkách a stovka otvorených spojení dom neskladajú znova, kým sa nič nezmenilo."""
        miestny = self._hodiny().astimezone(ZoneInfo(self.dom.profil.casove_pasmo))
        with self._vypocet:
            znak = self.verzia, miestny.replace(second=0, microsecond=0)
            ma = self._pohlady.get(kto.osoba)
            if ma is None or ma[0] != znak or ma[1] != kto:
                self._pohlady[kto.osoba] = ma = znak, kto, self.dom.pohlad(kto, miestny)
                self._hlasenia(kto, ma[2].stena)
            return ma[2]

    def relacia(self, r: Relacia, kto: kd.Kto) -> dict:
        return {**({"kalendar": kto.osoba in self.dom.osobne, "vazba_kalendara": self.vazba(kto.osoba)} if self.kalendar(kto.osoba) else {}),
                **({"dennik": True} if self.dom and kto.osoba and kto.ludia and self.dom.archiv else {}), "csrf": r.csrf, "meno": kto.meno, "uloha": kto.uloha, "spravca": kto.spravca,
                "prava": [p for p in cl.PRAVA if kto.prava.get(p)]}

    def _popis(self, r: Relacia, kto: kd.Kto) -> dict:
        spolocny, popis = {"tablet": r.osoba is None}, self.pohlad(kto).popis
        if r.osoba is None:                             # rozhovor tablet nemá ani po PIN-e, AI by z neho zamkla bez telefónu
            spolocny |= {"povysenie": self.stav_povysenia(r), "s_pin": self._ponuka_pin(),
                         "ludia_skryti": not (kto.ludia if kto.osoba is not None else self.dom.tablet_vidi_ludi)}
            popis = {**popis, "rozhovor": False}
            # Voľbu správcu tablet prijme aj po odvolaní súhlasu: vtedy je vždy vypnutá, kamera sa tak nezapne, len vypne.
            if self._zobudenie_dovolene() or (self._zariadenia.get(r.zariadenie) or {}).get("zobudenie_zmena"):
                spolocny["zobudenie"] = True
        if self._kluc_zamku(r):
            popis = {**popis, "zamok": True}
        if not self._prekazka(r, kto):
            popis = {**popis, "pozadie": True}
        if r.osoba and self.pozadie.smie(kto, "poloha"):
            popis = {**popis, "poloha": True}
            if self._telefon(r):
                popis["pozadie"] = True
        if self._telefon(r) and kto.profil and self.pozadie.smie(kto, "pozadie_spravy"):
            odber = self.sklad(lambda db: db.jeden("SELECT telefon FROM aplikacia_odbery WHERE osoba=%s", r.osoba))
            popis = {**popis, "pozadie": True, "pozadie_spravy": bool(odber and odber["telefon"] == r.zariadenie)}
        if r.osoba and kto.spravca:
            tablety = self._tablety()
            if self._zobudenie_dovolene() and self._telefon(r):     # bez súhlasu a mimo telefónu prepínač kamery správca nedostane
                tablety = [{**t, "zobudenie": bool((self._zariadenia.get(t["id"]) or {}).get("zobudenie"))} for t in tablety]
            popis = {**popis, "tablety": tablety, "zariadenia": True}
        # Správca vidí celý prehľad limitov, dospelý len vetu, čo nejde a čo to nahrádza, dieťa a tablet nič.
        if r.osoba and (limity := kardea_limity.pre_cloveka(kto.spravca, kto.uloha)):
            popis = {**popis, "limity": limity}
        if self._smie_priebeh(r, kto):
            popis = {**popis, "priebeh": True}
        if o_programe := povod():                       # vidí každý člen aj spoločný tablet, len na čítanie
            popis = {**popis, "povod": o_programe}
        if self._smie_hlas(r, kto):
            popis = {**popis, "rozhovor_hlas": True}
        if r.osoba and self.dom.planuje and self.dom.rozhovor(kto):
            popis = {**popis, "rozhovor_povely": True}
        return {**popis, "v": 1, "verzia": self.subory.verzia, "pasmo": self.dom.profil.casove_pasmo,
                "domacnost": {"id": self._domacnost.cislo, **popis["domacnost"]}, "relacia": self.relacia(r, kto),
                "spolocny": spolocny}

    def _stena(self, r, kto, p):
        # Pohľad dospelého je v pamäti spoločný pre jeho telefón aj tablet po PIN-e.
        h = p.stena.get("hodiny")
        stena = p.stena
        if osoba := self.dom.pri_dverach(kto, self._ms()):
            stena = {**stena, "osoba": osoba}
        if r.osoba is None and "tiche" in stena:
            stena = {**stena, "tiche": [{k: v for k, v in x.items() if k != "kto"} for x in stena["tiche"]]}
        if r.osoba is not None or not h:
            return stena
        skryte = [{**u, "text": ""} for u in h["pripomienky"]]
        return {**stena, "hodiny": {**h, "pripomienky": skryte, "zrusit": False}}

    def dom_json(self, r: Relacia, kto: kd.Kto) -> dict:
        p, popis = self.pohlad(kto), self._popis(r, kto)
        r.popis = _znak_popisu(popis)
        return {**popis, "cas": self._ms(), "udaje": self._meranie(p, p.stavy),
                "stavy": p.stavy, "stena": self._stena(r, kto, p)}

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
        a otvorením prúdu. Zamknuté zariadenie dostane len `zamknute` s druhmi poplachov, po odomknutí znova celý popis. Zámok sa
        overí aj tesne pred každou udalosťou s údajmi domu: mohol sa zamknúť, kým sa skladala."""
        stavy, stena, merania, poslane, druhy = {}, {}, {}, 0.0, None
        while True:
            kto = self.kto(self._osoba(r)) if r.token in self.relacie and self._zije(r) else None
            if kto is None:
                self.relacie.pop(r.token, None)
                yield "koniec", {}
                return
            self._ozvalo_sa(r)
            videne, p = self.verzia, self.pohlad(kto)

            def uz_neplati(clovek=kto.osoba) -> bool:   # zamklo sa, alebo na tablete medzitým skončil PIN toho človeka
                return self.zamknute(r) or self._osoba(r) != clovek

            if self.zamknute(r):                        # len druh udalosti, bez miesta a bez stavu domu
                teraz_druhy = [x.get("kratko") or "Pozor" for x in p.stena.get("pozor", ()) if x.get("kriticke")]
                stavy, stena, r.popis = {}, {}, ""
                if teraz_druhy != druhy:
                    druhy, poslane = teraz_druhy, time.monotonic()
                    yield "zamknute", {"druhy": druhy}
            else:
                druhy, popis = None, _znak_popisu(self._popis(r, kto))
                if popis != r.popis:
                    if uz_neplati():
                        continue
                    r.popis = popis
                    yield "popis", {}
                zmenene = {k: v for k, v in p.stavy.items()
                           if stavy.get(k) != v or p.merania.get(k, 0) > merania.get(k, 0)}
                nova_stena = self._stena(r, kto, p)
                na_stene = {k: v for k, v in nova_stena.items() if k not in stena or stena[k] != v}
                prec = {"stavy": sorted(set(stavy) - set(p.stavy)), "stena": sorted(set(stena) - set(nova_stena))}
                if zmenene or na_stene or prec["stavy"] or prec["stena"]:
                    zmena = {"stavy": zmenene, "stena": na_stene, "prec": prec, "cas": self._ms(),
                             "udaje": self._meranie(p, zmenene or p.stavy)}
                    if uz_neplati():
                        continue
                    stavy, stena, merania, poslane = p.stavy, nova_stena, p.merania, time.monotonic()
                    yield "zmena", zmena
            if time.monotonic() - poslane >= OZVENA:    # v dome sa mení aj to, čo táto obrazovka neukazuje
                poslane = time.monotonic()
                yield "ozvena", self._ms()                  # samotné číslo, obrazovka ho číta ako čas servera
            cakaj, o, pin = poslane + OZVENA - time.monotonic(), r.odomknute, r.povysenie
            if o is not None and not self.zamknute(r):
                cakaj = min(cakaj, (o[1] - self._hodiny()).total_seconds())     # zámok platí aj bez zmeny v dome
            if "osoba" in stena:
                cakaj = min(cakaj, (kd.ms(stena["osoba"]["kedy"]) + 90000 - self._ms()) / 1000)
            if pin is not None:                         # aj koniec PIN-u, obrazovka tabletu sa vráti bez dotyku
                cakaj = min(cakaj, (pin[2] - self._hodiny()).total_seconds())
            with self._zmena:
                zmena = self._zmena.wait_for(lambda: self.verzia != videne, max(0, cakaj))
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
        vysledok = von.get("vysledok")
        return von.get("ok") is True, str(von.get("veta") or ""), vysledok if vysledok in VYSLEDKY else None

    @staticmethod
    def _ciel(druh, akcia, hodnota):
        if druh in ("zamok", "akcia"):
            return {}, 0
        akcia = akcia.removeprefix("hudba_")
        if akcia in ("zapni", "vypni", "otvor", "zatvor", "pust"):
            return {"zapnuty": akcia in ("zapni", "otvor", "pust")}, 0
        if akcia in ("farba", "biela", "jas"):
            pole = "hodnota" if akcia == "jas" else akcia
            return {"zapnuty": True, pole: [hodnota, 100] if akcia == "farba" and not isinstance(hodnota, list) else hodnota}, {
                "biela": 100, "farba": 5, "jas": 2}[akcia]
        if akcia in ("teplota", "hlasitost", "poloha"):
            return {"hodnota": hodnota}, {"teplota": 0.5, "hlasitost": 3, "poloha": 1}[akcia]
        return {}, 0

    def povel(self, kto: kd.Kto, udaje: dict, povyseny: bool = False) -> dict:
        """`povyseny` je tablet po PIN-e. Z neho ide citlivý povel, len keď ho dom aj tak potvrdzuje v telefóne (odomknúť,
        otvoriť, vypnúť alarm, zapnúť ohrev, poliať). Čo dom robí bez potvrdenia (zamknúť, zatvoriť bránu, zapnúť alarm), z neho
        nejde."""
        id, akcia = udaje.get("prvok", ""), udaje.get("akcia", "")
        if id == "hlasenie" and akcia in ("stis", "hlas"):
            if not kto.plny:
                raise Nedovolene(403, kd.NESMIE)
            self._tiche(akcia, udaje.get("hodnota", ""), kto.osoba)
            self.oznam_zmenu()
            self.obnov_tiche()
            return {"ok": True, "sprava": "Hlásenie je stíšené." if akcia == "stis" else "Znova budem hlásiť."}
        p = self.pohlad(kto)
        povodne, chcem, presnost, vysledok, odoslane = p.stavy, {}, 0, None, self._ms()
        svetla, zasiahnute = p.zhasni.get(id, ()), set()
        try:
            if akcia == "nastav":
                ok, sprava, vysledok = self._do_domu(kto, *self.dom.nastav(p, id, udaje))
            elif svetla:
                ok, sprava, vysledok = self._zhasni(kto, svetla, akcia)
            elif p.ponuky.get(id, ("",))[0] in kd.SPOLOCNE:
                povely = self.dom.povely_ponuky(p, id, akcia, udaje)
                zasiahnute = {eid for eid, *_ in povely}
                ok, vety = self._postupne(kto, povely, az_do_chyby=id == kd.HUDBA)  # bez hudby nemá zmysel ani hlasitosť
                sprava = " ".join(dict.fromkeys(filter(None, vety)))
            else:
                ciel = kd.povel(p, id, akcia, udaje.get("hodnota", ""), self.dom.hudba)
                citlivy = p.ciele[id][2]["druh"] in ("zamok", "akcia") and ciel[1] in kd.ZIADOSTI     # roleta má otvor tiež
                if povyseny and citlivy and ciel[1] not in kd.S_POTVRDENIM and ciel[1] != kd.POLEJ:
                    raise kd.ZlyPovel(Z_TELEFONU)
                chcem, presnost = self._ciel(p.ciele[id][2]["druh"], *ciel[1:])
                if akcia == "rezim":
                    chcem = {"zapnuty": True, "rezim": udaje["hodnota"]}
                odoslane = self._ms()
                ok, sprava, vysledok = self._do_domu(kto, *ciel)
        except (kd.ZlyPovel, BezSpojenia) as e:
            vysledok = "nevykonane" if isinstance(e, kd.ZlyPovel) else "neodpoveda"
            chcem = {}
            ok, sprava = False, str(e)
        p = self.pohlad(kto)                            # skutočný stav po povele, aj keď sa nepodaril
        prvky = {i: x["izba"] for i, (e, _, x) in p.ciele.items()
                 if i == id or e in svetla and x["druh"] == "svetlo" or e in zasiahnute}
        dotknute = {*prvky, *prvky.values()}
        stavy = {k: v for k, v in p.stavy.items() if k in dotknute}
        meranie = self._meranie(p, prvky)
        # Obrazovka používa vysledok pre vlastné čakanie. Slovný výsledok má osobitné pole.
        von = {"ok": ok, "sprava": sprava, "stav_povelu": vysledok, "stavy": stavy, "potvrdenie": None,
               "udaje": meranie, "prvky": sorted(prvky)}
        if not self.dom.spojene:
            von["vypadok"] = True
        elif (chcem and stavy.get(id, {}).get("dostupny") and (ok or vysledok in ("zistujem", "neodpoveda"))
              and (meranie <= odoslane or any(stavy[id].get(k) != v for k, v in chcem.items()))):
            von.update(caka=True, ciel={id: chcem}, presnost=presnost, povodne={id: povodne[id]}, odoslane=odoslane)
            if ok:
                von.update(hotovo=sprava, sprava="Čakám na potvrdenie zariadenia.")
        if ok and not von.get("caka") and vysledok in (None, "vykonane") and self.dom.profil.suhlas("priebeh"):
            prvok = p.ciele.get(id)
            if prvok:
                popis = prvok[2]
                miesto = self.dom.profil.miestnost(popis.get("izba"))
                self.zaznamenaj("povel", "", "", [f"{popis['nazov']} – {akcia}. {sprava}"],
                                kto=kto.meno, miesto=miesto)
        return von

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
        vysledok = ("vykonane" if not zle and not ticho else "ciastocne" if len(svietia) > len(zle)
                    else "nevykonane" if False in vysledky else "neodpoveda")
        return not (zle or ticho), " ".join(vety) or "Nič nesvieti.", vysledok

    def _mena(self, entity: list) -> str:
        return ", ".join((self.dom.zariadenia.get(e) or {}).get("nazov") or "svetlo" for e in entity) + "."

    def _postupne(self, kto: kd.Kto, povely: list, az_do_chyby: bool = False) -> tuple:
        """(podarilo sa všetko, vety) povelov jedného úkonu, jeden po druhom. Čo sa stihlo zmeniť, o tom človek vie, aj keď
        ďalší povel neprešiel."""
        ok, vety = True, []
        for povel in povely:
            try:
                podarilo, veta, _ = self._do_domu(kto, *povel, spolu=True)
            except BezSpojenia as e:
                self._oznac("povel", "nezname")
                return False, [*vety, str(e)]
            ok, vety = ok and podarilo, [*vety, veta]
            if az_do_chyby and not podarilo:
                break
        if vety:
            self._oznac("povel", "potvrdene" if ok else "neuspesne")
        return ok, vety or ["Nič sa nezmenilo."]

    def budik(self, kto: kd.Kto, udaje: dict | None = None) -> tuple:
        ok, vety = True, []
        if udaje is not None:
            if udaje.get("budik_stav") != self._budik(kto)["budik_stav"]:
                return 409, {"ok": False, "sprava": ZMENENY_BUDIK, **self._budik(kto)}
            try:
                povely = self.dom.povely_budika(kto, udaje)
                ok, vety = self._postupne(kto, povely)
                for _, povel, hodnota in povely if ok else ():
                    if povel == "budik_nastav":
                        self.budiky.nastavil(hodnota["budik"], kto.osoba, hodnota["cas"], hodnota["opakovanie"],
                                             cas(self._hodiny()))
                    elif povel == "budik_zrus":
                        self.budiky.zmazal(hodnota["budik"])
            except kd.ZlyPovel as e:
                self._oznac("povel", "neuspesne")
                ok, vety = False, [str(e)]
        return 200, {"ok": ok, "sprava": " ".join(dict.fromkeys(filter(None, vety))), **self._budik(kto)}

    def _budik(self, kto: kd.Kto) -> dict:
        """Budíky s menom toho, kto ich naposledy nastavil v aplikácii. Čo dom medzitým ukázal inak, to sa nepripíše nikomu."""
        self.budiky.over(self.dom.nastavene_budiky())
        zmeny = {b: ((self._ludia.get(z["osoba"]) or {}).get("meno") or "Bez mena", z["cas"], z["opakovanie"])
                 for b, z in self.budiky.vsetky().items()}
        return self.dom.budik(kto, zmeny)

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
            ok, sprava, _ = self._do_domu(kto, *self.dom.povel_nakupu(kto, udaje))
        except (kd.ZlyPovel, BezSpojenia) as e:
            ok, sprava = False, str(e)
        return {"ok": ok, "sprava": sprava}

    def _smie_priebeh(self, r, kto):
        return r.osoba and r.osoba == kto.osoba and kto.uloha in DOSPELI and self.dom.profil.suhlas("priebeh")

    def uprac_priebeh(self):
        teraz = self._ms()
        if self.dom.profil.suhlas("priebeh"):
            self.sklad(lambda db: db.zmen("DELETE FROM aplikacia_priebeh WHERE kedy<=%s", teraz - 30 * 86400000))
        else:
            self.sklad(lambda db: db.zmen("DELETE FROM aplikacia_priebeh"))
        self._upratane = teraz

    def z_jednotky(self, udalost):
        if not self.zalozena or not self.dom.profil.suhlas("priebeh") or not isinstance(udalost, dict):
            return
        miesto = self.dom.profil.miestnost_podla_oblasti(udalost.get("oblast"))
        self.zaznamenaj("hlas", udalost.get("pocula"), udalost.get("povedala"), [], miesto=miesto)

    def zaznamenaj(self, druh, pocula, povedala, urobila, *, kto="", miesto=None):
        """Texty zostanú v dome. Pri poruche zápisu sa hotový povel nesmie zopakovať."""
        if not self.dom.profil.suhlas("priebeh") or not isinstance(pocula, str) or not isinstance(povedala, str):
            return
        if (not (pocula or povedala or urobila) or len(pocula) > 2000 or len(povedala) > 4000
                or any(len(text) > 4000 for text in urobila)):
            return
        if re.search(r"dar[čc]|darov|prekvapen|\bdar(?:y|u|om|mi|e|och)?\b", " ".join([pocula, povedala, *urobila]), re.I):
            return
        izba = miesto.id if miesto else ""
        sukromne = druh == "hlas" and (not miesto or any(
            host and host.uloha == "host" and host.smie("vidiet", izba)
            for host in (self.kto(o) for o in self._domacnost.stav.clenovia)))
        obsah = json.dumps({"druh": druh, "pocula": pocula, "povedala": povedala, "urobila": urobila,
                            "miesto": miesto.nazov if miesto else "", "kto": kto}, ensure_ascii=False)
        id, kedy = secrets.token_hex(16), self._ms()
        try:
            self.sklad(lambda db: db.zmen("INSERT INTO aplikacia_priebeh (id, kedy, izba, sukromne, obsah) "
                                          "VALUES (%s,%s,%s,%s,%s)", id, kedy, izba, int(sukromne), obsah))
            return id
        except Exception:
            print("Priebeh domu sa nepodarilo zapísať. Skontrolujte databázu.", file=sys.stderr, flush=True)

    def priebeh(self, r, kto, udaje):
        if not self._smie_priebeh(r, kto):
            raise Nedovolene(403, "Priebeh domu nie je dostupný.")
        teraz = self._hodiny()
        pasmo = ZoneInfo(self.dom.profil.casove_pasmo)
        dnes = teraz.astimezone(pasmo).date()
        od = teraz - timedelta(days=30)
        dni = [d for i in range(31) if (d := dnes - timedelta(days=i)) >= od.astimezone(pasmo).date()]
        izby = [[m.id, m.nazov] for m in self.dom.profil.miestnosti]
        den, izba = udaje.get("den") or dnes.isoformat(), udaje.get("izba", "")
        if den not in {d.isoformat() for d in dni} or izba and not self.dom.profil.miestnost(izba):
            raise Nedovolene(400, "Vyberte deň a miestnosť zo zoznamu.")
        zaciatok = datetime.fromisoformat(den).replace(tzinfo=pasmo)
        tabulka = "aplikacia_priebeh" if kto.spravca else "aplikacia_priebeh_dospeli"
        sql = f"SELECT id, kedy, obsah FROM {tabulka} WHERE kedy>%s AND kedy>=%s AND kedy<%s"
        medze = [int(x.timestamp() * 1000) for x in (od, zaciatok, zaciatok + timedelta(days=1))]
        if izba:
            sql += " AND izba=%s"
            medze.append(izba)
        riadky = self.sklad(lambda db: db.riadky(sql + " ORDER BY kedy DESC, id DESC LIMIT 201", *medze))
        data = {"dni": [[d.isoformat(), "Dnes" if d == dnes else d.strftime("%d. %m. %Y")] for d in dni],
                "izby": izby, "skratene": len(riadky) > 200,
                "zaznamy": [{"id": z["id"], "kedy": z["kedy"], **json.loads(z["obsah"])} for z in reversed(riadky[:200])]}
        podpis = _odtlacok([den, izba, data])
        von = {"ok": True, "cas": self._ms()}
        if udaje.get("podpis") == podpis:
            return {**von, "rovnake": True}
        return {**von, **data, "podpis": podpis}

    def _smie_hlas(self, r, kto):
        return (r.osoba and r.osoba == kto.osoba and self.dom.rozhovor(kto)
                and self.dom.profil.modul("hlas") and self.dom.profil.suhlas("rozhovor_hlas"))

    def opytaj_sa(self, r: Relacia, kto: kd.Kto, udaje: dict) -> tuple:
        if "zrus_casovac" in udaje:
            if not r.osoba or not kto.smie("ovladat") or not kto.smie("vidiet") or udaje.get("vazba"):
                return 403, {"ok": False, "sprava": "Tento časovač nemôžete zrušiť."}
            zhoda = [c for c in self.dom.casovace(kto, self._hodiny()) if c["id"] == udaje["zrus_casovac"]]
            if len(zhoda) != 1 or str(zhoda[0]["koniec"]) != udaje.get("koniec"):
                return 200, {"ok": False, "sprava": "Časovač sa zmenil alebo už skončil. Skontrolujte ho znova."}
            try:
                ok, veta, _ = self._do_domu(kto, "sensor.redimo_domov_casovac", "zrus_casovac",
                                            {"id": int(zhoda[0]["id"]), "koniec": zhoda[0]["koniec"]})
            except BezSpojenia as e:
                ok, veta = False, str(e)
            return 200, {"ok": ok, "sprava": veta}
        otazka = " ".join(udaje.get("otazka", "").split())[:NAJVIAC_OTAZKA]
        if r.osoba is None and kto.osoba is not None:   # tablet po PIN-e: AI by z neho zamkla či zapla alarm bez telefónu
            return 200, _odpoved(False, Z_TELEFONU)
        hlas = udaje.get("hlas") == "1"
        if hlas and not self._smie_hlas(r, kto):
            raise Nedovolene(403, "Hlas v aplikácii nie je povolený. Vetu môžete napísať.")
        vola = "potvrdenie" in udaje or "volba" in udaje
        if r.osoba and kto.spravca and otazka and not vola and kardea_limity.je_otazka(otazka):
            return 200, _odpoved(True, kardea_limity.odpoved())      # pevná odpoveď bez modelu, aj keď limit došiel
        if not self.dom.rozhovor(kto) or not (otazka or vola):
            return 200, _odpoved(False, BEZ_ROZHOVORU if not self.dom.rozhovor(kto) else "Napíšte, prosím, čo potrebujete.")
        if not r.odpoveda.acquire(blocking=False):
            return 429, {"ok": False, "sprava": "Ešte odpovedám na predošlú otázku."}
        try:
            plan, r.plan = r.plan, None
            navyse = {"plan": True} if self.dom.planuje else {}
            if vola:
                if (not navyse or not plan or self._hodiny() >= plan[1] or udaje.get("potvrdenie") != plan[0]
                        or udaje.get("volba") not in ("ano", "nie") or otazka or udaje.get("nove")):
                    return 200, _odpoved(False, "Potvrdenie už neplatí. Napíšte vetu znova.")
                navyse.update(potvrdenie=plan[0], volba=udaje["volba"])
            if vola and plan[2] and not self._smie_hlas(r, kto):
                raise Nedovolene(403, "Hlas v aplikácii už nie je povolený.")
            if udaje.get("nove") == "1":
                r.rozhovor, r.konverzacia, r.kanal = [], None, secrets.token_hex(12)
            if self.dom.profil.modul("filmy"):
                navyse["kanal"] = r.kanal
            v = self._vybav("rozhovor", "redimo_domov/aplikacia_rozhovor", 70, osoba=kto.osoba, text=otazka,
                            konverzacia=r.konverzacia, **navyse)
            r.konverzacia, odpoved = v.get("konverzacia"), str(v.get("veta") or "")
            hlas = plan[2] if vola else hlas
            if vola and not hlas:
                r.rozhovor[-1][1] = odpoved
            elif v.get("sukromne"):
                if not hlas:
                    r.rozhovor = [*r.rozhovor, ["Súkromná požiadavka", "Vybavená miestne."]][-NAJVIAC_ROZHOVORU:]
                return 200, _odpoved(v.get("ok") is True, odpoved)
            elif not hlas:
                r.rozhovor = [*r.rozhovor, [otazka, odpoved]][-NAJVIAC_ROZHOVORU:]
            von = _odpoved(v.get("ok") is True, odpoved)
            if navyse.get("plan") and not vola and v.get("potvrdenie") and v.get("otazka"):
                r.plan = v["potvrdenie"], self._hodiny() + timedelta(minutes=1), hlas
                von.update(potvrdenie=v["potvrdenie"], otazka=v["otazka"])
            if v.get("vysledok") in VYSLEDKY:
                von["vysledok"] = v["vysledok"]
            if not hlas and self._smie_priebeh(r, kto) and not von.get("potvrdenie"):
                if vola:
                    otazka = r.rozhovor[-1][0]
                co = [odpoved] if von.get("vysledok") in ("vykonane", "ciastocne") else []
                zaznam = self.zaznamenaj("aplikacia", otazka, odpoved, co, kto=kto.meno)
                if zaznam:
                    von["zaznam"] = zaznam
            return 200, von
        except BezSpojenia as e:
            return 200, _odpoved(False, str(e))
        finally:
            r.odpoveda.release()

    # --- dohľad ---

    def uprac_pozadie(self):
        p = self.pozadie
        caka = p.zapis(p.uprac)
        for osoba, riadky in p.zapis(p.na_nahradu).items():    # bežná cesta, ktorá sa nepodarila, skúsi sa znova
            threading.Thread(target=p.nahrad, args=(osoba, riadky), daemon=True).start()
        if caka and self._napis(set(self._domacnost.stav.spravcovia()),
                                "Telefón nepotvrdil zobrazenie správy. Skontrolujte spojenie a povolenia upozornení.",
                                dorucit=True, oznam=True):
            def oznac(db):
                for r in caka:
                    db.zmen("UPDATE aplikacia_spravy SET oznamena=1 WHERE osoba=%s AND cislo=%s", r["osoba"], r["cislo"])
            p.zapis(oznac)

    def strazca(self, meno_obsadene=lambda: False, profil_zmeneny=lambda: False) -> None:
        """Vlákno: odhlásenie a koniec členstva do sekundy, raz za čas stav pre kontrolu kroku. V stave nie sú žiadne mená."""
        zapisany, kedy, porucha, upratane = None, 0.0, None, None
        while True:
            pred, porucha = porucha, None
            try:
                self.obnov()
                self.zrus_zobudenie_bez_suhlasu()
                if self._upratane is None or self._ms() - self._upratane >= 60000:
                    self.uprac_priebeh()
                    self.uprac_pozadie()
                if self.pritomnost and self.zalozena:
                    self.pritomnost.nechaj(lambda o, z: self._pritomnost_zapnuta() and self._smie_hlasit(o, z))
                    if self.dom.spojene and not self._posiela.locked() and self.treba_poslat_pritomnost():
                        threading.Thread(target=self.pritomnost_do_domu, daemon=True).start()
                if (self.dom.spojene and "udrzba" in self.dom._stav(kd.DOHLAD)[1]
                        and (self._tiche_od is None or time.monotonic() - self._tiche_od >= 30)):
                    self._tiche_od = time.monotonic()
                    threading.Thread(target=self.obnov_tiche, daemon=True).start()
                self.obnov_kalendare()
                hodina = int(self._hodiny().timestamp()) // 3600
                self.uloz_dennik(hodina != upratane)
                upratane = hodina
                self.kontrola_obalu()
                self.oznam_pin()
                if self.dom.spojene and self.zalozena and not self._oznamuje.locked():
                    threading.Thread(target=self.oznam_pridane, daemon=True).start()
                if self.dom.spojene:                    # budík zmenený hlasom sa nepripíše tomu, kto ho nastavil v aplikácii
                    self.budiky.over(self.dom.nastavene_budiky())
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


def _odpoved(ok: bool, veta: str) -> dict:
    """Odpoveď rozhovoru. Dôvod odmietnutia obrazovka číta v `sprava`, `odpoved` ostáva pre staršie obrazovky."""
    return {"ok": ok, "odpoved": veta} if ok else {"ok": False, "odpoved": veta, "sprava": veta}


def _odtlacok(x) -> str:
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def povod() -> dict:
    """Pôvod programu z jadro/povod.json: rovnaký pre každého, bez údaja domácnosti. Bez súboru prázdny, obrazovka ho vynechá."""
    try:
        return kardea_povod.pre_aplikaciu()
    except kardea_povod.ChybaPovodu:
        return {}


def _znak_popisu(popis: dict) -> str:
    """Odtlačok popisu bez zostávajúcich sekúnd PIN-u: menia sa stále a obrazovka ich odpočítava sama."""
    p = popis.get("spolocny", {}).get("povysenie")
    if p:
        popis = {**popis, "spolocny": {**popis["spolocny"], "povysenie": {**p, "sekund": None}}}
    return _odtlacok(popis)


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
        self._zvysok = 0
        self._vybav()
        if self._zvysok:
            # Po odmietnutí zahodíme zvyšok tela. Zavretie s neprečítanými dátami môže zrušiť aj odoslanú odpoveď.
            with contextlib.suppress(OSError):
                koniec = time.monotonic() + 0.2
                while self._zvysok and (zostava := koniec - time.monotonic()) > 0:
                    self.connection.settimeout(zostava)
                    if not (kus := self.rfile.read1(min(self._zvysok, 16384))):
                        break
                    self._zvysok -= len(kus)

    def _vybav(self) -> None:
        cesta, _, otazka = self.path.partition("?")
        try:
            udaje = self._telo() if self.command == "POST" else {}
        except mer.Chyba as e:
            return self._json(400, {"ok": False, "sprava": str(e)})
        if udaje is None:
            self.close_connection = True                # telo ostalo neprečítané, spojenie sa ďalej použiť nedá
            return self._json(413, {"ok": False, "sprava": "Požiadavka je príliš dlhá."})
        try:
            if otazka and cesta in ("/app/pozadie/prud", "/app/pozadie/poloha", "/app/poloha"):
                raise ValueError()
            if self.server.len_pozadie:
                if (self.command, cesta) not in VZDIALENE:
                    return self._json(404, {"ok": False})
                return self._trasa(cesta, udaje)
            if not self._nasa_adresa():                 # cudzia stránka si meno domu presmerovala na jeho adresu
                return self._json(421, {"ok": False, "sprava": "Táto adresa domácnosti nepatrí."})
            if self.command == "GET" and cesta == "/app/poloha/trasa":
                udaje = dict(parse_qsl(otazka, keep_blank_values=True, max_num_fields=2))
                if set(udaje) - {"den", "osoba"}:
                    raise ValueError()
            if self.command == "GET" and cesta in ("/app/zariadenia", "/app/moznosti", "/app/redimo-domov.apk"):
                udaje = dict(parse_qsl(otazka, keep_blank_values=True, max_num_fields=1))
            if self.command == "GET" and (cesta == "/app/dom.json" or cesta.startswith("/app/snimka/")):
                udaje = dict(parse_qsl(otazka, keep_blank_values=True, max_num_fields=8))
                if cesta.startswith("/app/snimka/"):
                    udaje["cesta"], cesta = cesta, "/app/snimka/{id}"
            self._trasa(cesta, udaje)
        except Nedovolene as e:
            self._json(e.kod, {"ok": False, "sprava": str(e), **e.ine})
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
        meno, verejna, smie = *trasa, (self.command, cesta) in ZAMKNUTE_SMIE
        if verejna:
            if not smie and self._zamknuta():           # stránka bez prihlásenia, ktorá prihlásenému ukáže viac
                return self._json(423, {"ok": False, "sprava": ZAMKNUTA, "zamknute": True})
            return getattr(self, meno)(udaje)
        if not j.zalozena:
            j.obnov()
        if not j.zalozena:
            return self._json(503, {"vypnuta": True})
        prihlaseny = j.prihlaseny(self._susienka())
        if prihlaseny is None:
            return self._json(401, {"ok": False, "sprava": "Prihláste sa, prosím, znova."})
        r, kto = prihlaseny
        if (self.command == "POST" and not (meno == "odomkni" and udaje.get("akcia") == "stav")
                and not hmac.compare_digest(udaje.get("csrf", "").encode(), r.csrf.encode())):
            return self._json(403, {"ok": False, "sprava": "Obnovte, prosím, obrazovku."}, X_Portal_Chyba="csrf")
        if not smie and j.zamknute(r):
            return self._json(423, {"ok": False, "sprava": ZAMKNUTA, "zamknute": True})
        if r.osoba is None and kto.osoba is not None and (self.command, cesta) in BEZ_POVYSENIA:
            return self._json(403, {"ok": False, "sprava": Z_TELEFONU})
        getattr(self, meno)(r, kto, udaje)

    def _zamknuta(self) -> bool:
        """Je cookie z prihlásenia so zamknutým zámkom aplikácie? Keď databáza nejde, nie: stránka sa má otvoriť, len bez toho,
        čo patrí prihlásenému."""
        j, token = self.server.jadro, self._susienka()
        with contextlib.suppress(Exception):
            prihlaseny = j.prihlaseny(token) if token else None
            return prihlaseny is not None and j.zamknute(prihlaseny[0])
        return False

    def _telo(self) -> dict | None:
        if not re.fullmatch("[0-9]{1,10}", self.headers.get("Content-Length", "")):
            return None
        dlzka = int(self.headers["Content-Length"])
        if self.path.partition("?")[0] == "/app/hlas":
            self.close_connection = True
            if dlzka > 44 + 20 * 32000:
                self._zvysok = min(dlzka, 1024 * 1024)
                return None
            self._zvysok = dlzka
            return {"csrf": self.headers.get("X-Portal-CSRF", ""), "dlzka": dlzka}
        if dlzka > NAJVIAC_TELO:                        # nedočítané telo by spojenie prerušilo skôr, než príde odpoveď
            zvysok = min(dlzka, 64 * NAJVIAC_TELO)
            while zvysok > 0 and (kus := self.rfile.read1(min(zvysok, NAJVIAC_TELO))):
                zvysok -= len(kus)
            return None
        text = self.rfile.read(dlzka).decode("utf-8", "replace")
        try:
            polia = parse_qsl(text, keep_blank_values=True, max_num_fields=40)
            cesta = self.path.partition("?")[0]
            if cesta == "/app/merace" and len(polia) != len(dict(polia)):
                raise mer.Chyba("Vo formulári merača sa opakuje pole. Obnovte prehľad.")
        except ValueError:
            return None
        formular = dict(polia)
        if cesta in ("/app/pozadie", "/app/pozadie/poloha", "/app/pozadie/prud", "/app/poloha") and len(polia) != len(formular):
            raise mer.Chyba("Vo formulári sa opakuje pole. Obnovte obrazovku.")
        return formular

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
        if p.name == "index.html":
            return self.stranka({})
        self._posli(200, TYPY[p.suffix], p.read_bytes())

    def stranka(self, _udaje) -> None:
        """Obal ide von presne tak, ako prišiel s vydaním, aj so značkou data-prihlasenie, podľa ktorej obrazovky spoznajú, že sa
        tento server prihlasuje kľúčom zariadenia."""
        p = self.server.jadro.subory.cesty.get("index.html")
        j, mikrofon = self.server.jadro, "()"
        with contextlib.suppress(Exception):
            if (prihlaseny := j.prihlaseny(self._susienka())) and not j.zamknute(prihlaseny[0]) and j._smie_hlas(*prihlaseny):
                mikrofon = "(self)"
        self._posli(200, TYPY[".html"], p.read_bytes() if p else BEZ_APLIKACIE.encode(),
                    Permissions_Policy="microphone=" + mikrofon)

    def instalacia(self, _udaje) -> None:
        """Návod je pre každého, prehľad zariadení len pre správcu prihláseného vlastným zariadením, nie tabletom po PIN-e.
        Zamknuté zariadenie sem nepustí už _trasa."""
        prihlaseny = None
        if token := self._susienka():
            with contextlib.suppress(Exception):        # návod sa má otvoriť, aj keď databáza práve nejde
                prihlaseny = self.server.jadro.prihlaseny(token)
        spravca = prihlaseny and prihlaseny[0].osoba is not None and prihlaseny[1].spravca
        # Zámok sa overí aj tu: pri chvíľkovom výpadku databázy ho _trasa overiť nemusela.
        prehlad = self._prehlad(prihlaseny[0]) if spravca and not self.server.jadro.zamknute(prihlaseny[0]) else ""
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

    def balik(self, udaje) -> None:
        """Bez X-Obal je to prvá inštalácia z prehliadača, tá na poradie nečaká. S `priprava` si balík berie sprievodca Androidu
        na novom tablete podľa QR z bin/domov aplikacia priprav-tablet; kód platí raz a 2 hodiny."""
        j, ident = self.server.jadro, self.headers.get("X-Obal")
        if set(udaje) - {"priprava"} or "priprava" in udaje and ident is not None:
            raise ValueError("pole")
        if not j.obal.cislo or self._skusobna() or ident is not None and not (j.pozna_obal(ident) and j.obal.vydaj(ident)):
            return self._bez_vydania()
        if "priprava" in udaje and not j.pouzi_pripravu(udaje["priprava"]):
            return self._json(404, {"ok": False, "sprava": "Kód na prípravu tabletu už neplatí. Správca vytvorí nový príkazom "
                                                           "bin/domov aplikacia priprav-tablet."})
        with self.server.jadro.obal.balik.open("rb") as f:                      # má desiatky MB, do pamäte naraz nepatrí
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
            self.end_headers()
            while kus := f.read(256 * 1024):
                if ident is not None and j.obal.stoja():
                    self.close_connection = True
                    return
                self.wfile.write(kus)

    def autorita(self, _udaje) -> None:
        self._posli(200, "application/x-x509-ca-cert", self.server.autorita.read_bytes())

    def povod(self, _udaje) -> None:
        """Riadok pôvodu na prihlasovacej obrazovke. Ten istý pre každého, nič o domácnosti."""
        self._json(200, povod())

    def nove(self, udaje) -> None:
        j = self.server.jadro
        self._json(200, j.pridaj(*(udaje[k] for k in ("kod", "kluc", "podpis")), udaje.get("nazov", ""), self.client_address[0]))

    def vyzva(self, udaje) -> None:
        self._json(200, {"ok": True, "vyzva": self.server.jadro.nova_vyzva(udaje["id"], self._susienka())})

    def prihlas(self, udaje) -> None:
        r = self.server.jadro.prihlas(*(udaje[k] for k in ("id", "vyzva", "podpis")))
        self._json(200, {"ok": True}, Set_Cookie=f"{SUSIENKA}={r.token}; Path=/; Secure; HttpOnly; SameSite=Strict")

    def pritomnost(self, udaje) -> None:
        """Telefón na pozadí hlási príchod alebo odchod. Odpoveď nič z domu nevráti."""
        self._json(200, self.server.jadro.hlasenie_pritomnosti(udaje, self.client_address[0]))

    # --- po prihlásení ---

    def relacia(self, r, kto, _udaje) -> None:
        """Zamknuté zariadenie dostane len token pre zmeny a stav zámku, nie meno ani práva."""
        j = self.server.jadro
        self._json(200, {**({"csrf": r.csrf} if j.zamknute(r) else j.relacia(r, kto)), "zamok": j.stav_zamku(r)})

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

    def potvrd(self, r, _kto, udaje) -> None:
        self._json(200, self.server.jadro.potvrd(r, udaje["vyzva"], udaje["podpis"], udaje.get("osoba", "")))

    def pozvanka(self, r, kto, udaje) -> None:
        """V QR je adresa, na ktorej sa sem pripojil tento telefón; druhý je v tej istej domácej sieti."""
        self._json(200, self.server.jadro.nova_pozvanka(r, kto, udaje.get("osoba", ""), self.connection.getsockname()[0]))

    def zrus_pozvanku(self, _r, kto, udaje) -> None:
        self._json(200, self.server.jadro.zrus_pozvanku(kto, udaje.get("osoba", "")))

    def zariadenia(self, r, kto, udaje) -> None:
        j = self.server.jadro
        smie = r.osoba is not None and kto.spravca
        if "id" in udaje:
            if not smie:
                raise Nedovolene(403, kd.NESMIE)
            try:
                return self._json(200, j.dom.veci(j._hodiny(), udaje["id"]))
            except kd.ZlyPovel as e:
                raise Nedovolene(404, str(e)) from None
        von = j.zariadenia(r, kto)
        if smie:
            von.update(j.dom.veci(j._hodiny()))
        self._json(200, von)

    def moznosti(self, _r, kto, udaje) -> None:
        j = self.server.jadro
        try:
            volby = j.dom.moznosti(j.pohlad(kto), udaje.get("prvok"))
        except kd.ZlyPovel as e:
            raise Nedovolene(403, str(e)) from None
        self._json(200, {"ok": True, "moznosti": [dict(pole, id=i) for i, (_, pole) in volby.items()]})

    def odhlas_zariadenie(self, r, kto, udaje) -> None:
        self._json(200, self.server.jadro.odhlas_zariadenie(r, kto, udaje.get("id", "")))

    def dom(self, r, kto, udaje) -> None:
        j = self.server.jadro
        self._json(200, j.priebeh(r, kto, udaje) if udaje.get("priebeh") == "1" else j.dom_json(r, kto))

    def dennik(self, _r, kto, udaje):
        try:
            self._json(200, {"ok": True, "riadky": self.server.jadro.dennik(kto, udaje)})
        except Odmietnute as e:
            self._json(403, {"ok": False, "sprava": str(e)})

    def kalendar(self, _r, kto, udaje):
        j = self.server.jadro
        vazba = j.kalendar(kto.osoba)
        if _r.osoba != kto.osoba or not vazba or udaje.get("vazba") != j.vazba(kto.osoba) or udaje.get("volba") not in ("ano", "nie"):
            return self._json(403, {"ok": False, "sprava": "Osobný kalendár sa nedá overiť."})
        if udaje["volba"] == "ano":
            j.sklad(lambda db: db.zmen("REPLACE INTO aplikacia_kalendar (osoba,profil,entita) VALUES (%s,%s,%s)",
                                       kto.osoba, *vazba))
        else:
            j.sklad(lambda db: db.zmen("DELETE FROM aplikacia_kalendar WHERE osoba=%s", kto.osoba))
        j.obnov_kalendare()
        self._json(200, {"ok": True})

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

    def zobudenie(self, r, kto, udaje) -> None:
        self._json(200, self.server.jadro.zobudenie_tabletu(r, kto, udaje))

    def povel(self, r, kto, udaje) -> None:
        self._json(200, self.server.jadro.povel(kto, udaje, povyseny=r.osoba is None and kto.osoba is not None))

    def nakup(self, _r, kto, udaje) -> None:
        self._json(200, self.server.jadro.nakup(kto, udaje))

    def hlas(self, r, kto, udaje):
        j = self.server.jadro
        if not j._smie_hlas(r, kto):
            raise Nedovolene(403, "Hlas v aplikácii nie je povolený. Vetu môžete napísať.")
        n = udaje["dlzka"] - 44
        if (self.headers.get_content_type() != "audio/wav" or n <= 0 or n % 2
                or len(self.headers.get_all("Content-Length")) != 1 or "Transfer-Encoding" in self.headers):
            raise Nedovolene(400, "Zvuk nie je platný. Nahrajte vetu znova.")
        if not PREPISY.acquire(blocking=False):
            raise Nedovolene(429, "Prepis práve pracuje. Skúste to o chvíľu.")
        try:
            hlavicka = struct.pack("<4sI8sIHHIIHH4sI", b"RIFF", n + 36, b"WAVEfmt ", 16, 1, 1, 16000, 32000, 2, 16, b"data", n)
            self._zvysok = n
            if self.rfile.read(44) != hlavicka:
                raise Nedovolene(400, "Zvuk je neúplný. Nahrajte vetu znova.")
            self._zvysok = 0
            if len(zvuk := self.rfile.read(n)) != n:
                raise Nedovolene(400, "Zvuk je neúplný. Nahrajte vetu znova.")
            teraz = j._hodiny()
            j._prepisy = [t for t in j._prepisy if teraz - t < timedelta(minutes=1)]
            if len(j._prepisy) >= 10:
                raise Nedovolene(429, "Za minútu viem prepísať desať viet. Skúste to o chvíľu.")
            j._prepisy.append(teraz)
            text = j.ha.prepis(zvuk)
        except BezSpojenia:
            raise Nedovolene(503, "Miestny prepis neodpovedá. Vetu môžete napísať.") from None
        finally:
            PREPISY.release()
        if not text:
            raise Nedovolene(422, "Nič som nezachytila. Skúste vetu znova alebo ju napíšte.")
        self._json(200, {"ok": True, "text": text[:NAJVIAC_OTAZKA]})

    def rozhovor(self, r, kto, _udaje) -> None:
        j = self.server.jadro
        von = {"ok": True, "rozhovor": r.rozhovor}
        if kto.plny and kto.osoba and j.dom and j.dom.profil.modul("filmy") and j.dom.profil.rola("filmy.kniznica"):
            try:
                v = j._vybav(None, "redimo_domov/aplikacia_rozhovor", 3, osoba=kto.osoba, text="", filmy=True)
                if v.get("ok") and v.get("filmy"):
                    von["filmy"] = v["filmy"]
            except BezSpojenia:
                pass
        self._json(200, von)

    def otazka(self, r, kto, udaje) -> None:
        self._json(*self.server.jadro.opytaj_sa(r, kto, udaje))

    def budik(self, _r, kto, udaje) -> None:
        self._json(*self.server.jadro.budik(kto, udaje if self.command == "POST" else None))

    def snimka(self, r, kto, udaje):
        j, cesta = self.server.jadro, udaje["cesta"]
        eid = j.dom.kamera(kto, cesta)
        if self.headers.get("Sec-Fetch-Site", "same-origin") == "cross-site":
            raise Nedovolene(403, "Kameru otvorte priamo v aplikácii.")
        if not eid or (j.dom._bateriova(eid) and ("X-Dlazdica" in self.headers
                       or not re.fullmatch("[0-9]{1,16}", udaje.get("t", "")))):
            raise Nedovolene(403, "Tento obraz nie je dostupný. Otvorte kameru zo zoznamu.")
        with j._zamok:
            teraz = time.monotonic()
            casy = [t for t in j._snimky.get(eid, ()) if teraz - t < 60]
            if len(casy) >= 60:
                raise Nedovolene(429, "Kamera je obsadená. Skúste to o chvíľu.")
            j._snimky[eid] = [*casy, teraz]
        if not SNIMKY.acquire(blocking=False):
            raise Nedovolene(429, "Kamery sú obsadené. Skúste to o chvíľu.")
        try:
            self._posli_snimku(j, r, cesta, eid)
        finally:
            SNIMKY.release()

    def _posli_snimku(self, j, r, cesta, eid):
        try:
            obraz = j.ha.snimka(eid)
        except BezSpojenia:
            raise Nedovolene(503, "Kamera teraz neposiela obraz. Skúste to o chvíľu.") from None
        platne = j.prihlaseny(r.token)
        if not platne or j.zamknute(r) or j.dom.kamera(platne[1], cesta) != eid:
            raise Nedovolene(403, "Obraz už nie je dostupný.")
        self._posli(200, "image/jpeg", obraz, Cross_Origin_Resource_Policy="same-origin")

    def kamery(self, _r, kto, _udaje) -> None:
        d = self.server.jadro.dom
        if not d.spojene:
            return self._json(503, {"ok": False, "sprava": "Dom sa práve neozýva, o kamerách teraz neviem."})
        self._json(200, {"ok": True, "kamery": d.kamery(kto)})

    def upozornenia(self, _r, _kto, _udaje) -> None:
        self._json(200, {"ok": False, "zapnute": False, "sprava": "Správy z domu chodia do aplikácie Home Assistant."})

    def pin(self, r, _kto, udaje) -> None:
        self._json(*self.server.jadro.zadaj_pin(r, udaje.get("osoba", ""), udaje.get("pin", "")))

    def moj_pin(self, r, kto, udaje) -> None:
        j, akcia = self.server.jadro, udaje.get("akcia")
        if self.command == "GET":
            return self._json(200, j.pin_stav(r, kto))
        if akcia == "nastav":
            return self._json(200, j.nastav_pin(r, kto, udaje["pin"], udaje["vyzva"], udaje["podpis"]))
        if akcia == "zrus":
            return self._json(200, j.zrus_pin(r))
        raise ValueError(akcia)

    def dotyk(self, r, _kto, _udaje) -> None:
        j = self.server.jadro
        j.dotyk(r)
        self._json(200, {"ok": True, "povysenie": j.stav_povysenia(r), "zamok": j.stav_zamku(r)})

    def zamkni(self, r, _kto, udaje) -> None:
        j = self.server.jadro
        j.zamkni(r, udaje.get("hned") != "1" and udaje.get("odchod", "1") == "1" and (r.obal_zamok or udaje.get("odchod") == "1"))
        self._json(200, {**j.stav_obalu(r), "povysenie": None, "zamok": j.stav_zamku(r)})

    def odomkni(self, r, _kto, udaje) -> None:
        j, akcia = self.server.jadro, udaje.get("akcia")
        if akcia is None:
            stav = j.odomkni(r, udaje["vyzva"], udaje["podpis"])
            r.obal_zamok = False
            return self._json(200, stav)
        if akcia == "vyzva":
            return self._json(200, {"ok": True, "volby": {"challenge": j.vyzvi_obal(r)}})
        if akcia == "dotyk":
            j.dotyk(r)
        elif akcia in ("obal_pridaj", "obal_podpis"):
            j.podpis_obalu(r, udaje, self.connection.getsockname()[0])
        elif akcia != "stav":
            raise ValueError(akcia)
        self._json(200, j.stav_obalu(r))

    def zamok(self, r, _kto, udaje) -> None:
        j, akcia = self.server.jadro, udaje.get("akcia")
        if akcia == "zapni":
            return self._json(200, j.zapni_zamok(r, udaje["kluc"], udaje["vyzva"], udaje["podpis"]))
        if akcia == "vypni":
            return self._json(200, j.vypni_zamok(r, udaje["vyzva"], udaje["podpis"]))
        raise ValueError(akcia)

    def poloha(self, r, kto, udaje):
        p = self.server.jadro.pozadie
        self._json(200, p.zapis(p.prehlad, r, kto, udaje if self.command == "POST" else None))

    def trasa(self, r, kto, udaje):
        p = self.server.jadro.pozadie
        self._json(200, p.zapis(p.trasa, r, kto, udaje))

    def bod(self, udaje):
        """Poloha z telefónu na pozadí (Meranie.posli). Vypnuté zdieľanie má hlavičku, inak by telefón 403 bral ako chybu cestou."""
        j = self.server.jadro
        j.obnov()
        kod, telo = j.pozadie.poloha_z_telefonu(udaje)
        self._json(kod, telo, **({"X_Portal_Chyba": POLOHA_VYPNUTA} if kod == 403 else {}))

    def spravy(self, _udaje):
        """Telefón na pozadí drží otvorené spojenie a správy z domu prevezme hneď (Spravy.spoj). Kľúč ide v hlavičke X-Pozadie, adresa
        sa totiž zapisuje. Last-Event-ID potvrdí poslednú prevzatú dávku, X-Vypnute a X-Nezobrazene povedia, čo telefón neukáže
        a čo neukázal; to ide bežnou cestou. Iné hlavičky sa ticho preskočia. 401 = kľúč neplatí a telefón ho zahodí, 403 = správy
        sú vypnuté, 429 = spojení je priveľa, telefón to skúsi neskôr."""
        j = self.server.jadro
        j.obnov()
        p, kluc = j.pozadie, self.headers.get("X-Pozadie", "")
        h = odtlacok_kluca(kluc) if KLUC_POZADIA.fullmatch(kluc) else None
        telefon = p.telefon(h)
        if telefon is None:
            raise Nedovolene(401, ZAKAZ)
        if not p.spravy_idu(*telefon):
            raise Nedovolene(403, ZAKAZ)
        nahrada = p.zapis(p.prevezmi, *telefon, z_hlavicky(self.headers.get("Last-Event-ID"), 10 ** 15),
                          z_hlavicky(self.headers.get("X-Vypnute"), 3),
                          z_hlavicky(self.headers.get("X-Nezobrazene"), (4 << DAVKA_SPRAV) - 1))
        if nahrada:
            threading.Thread(target=p.nahrad, args=(telefon[0], nahrada), daemon=True).start()
        with p.spojenie(telefon[0], 8 if self.server.len_pozadie else PRUDOV) as koniec:
            if koniec is None:
                raise Nedovolene(429, "Telefón už prijíma správy. Skúste to o chvíľu.")
            self._prud_sprav(h, telefon, koniec)

    def _prud_sprav(self, h: str, telefon: tuple, koniec: threading.Event) -> None:
        """Spojenie skončí hneď, keď kľúč alebo súhlas prestane platiť, odber sa zruší alebo to isté robí nové spojenie. Po dávke sa
        zavrie, telefón sa o chvíľu spojí znova a jej číslom ju potvrdí."""
        p = self.server.jadro.pozadie
        ticho = OZVENA_VONKU if self.server.len_pozadie else OZVENA_POZADIA
        self.close_connection = True
        try:
            self.send_response(200)
            for meno, hodnota in (("Content-Type", "text/event-stream; charset=utf-8"), ("Cache-Control", "no-store"),
                                  ("Connection", "close"), ("X-Accel-Buffering", "no")):
                self.send_header(meno, hodnota)
            self.end_headers()
            zaciatok = ozvena = time.monotonic()
            videne, pozri = None, 0.0
            while (not koniec.is_set() and time.monotonic() - zaciatok < PRUD_POZADIA and p.telefon(h) == telefon
                   and p.smie_spravy(telefon[0])):
                if videne != p.zmien or time.monotonic() >= pozri:
                    videne, pozri = p.zmien, time.monotonic() + POZRI_SPRAVY
                    davka = p.zapis(p.davka, *telefon)
                    if davka is None:
                        return
                    if davka:
                        self.wfile.write(udalosti_sprav(davka).encode())
                        p.odoslane(telefon[0], davka)
                        return
                if time.monotonic() - ozvena >= ticho:
                    ozvena = time.monotonic()
                    self.wfile.write(b": ozvena\n\n")
                with p.zmena:
                    p.zmena.wait_for(lambda: p.zmien != videne or koniec.is_set(), 1.0)
        except Exception:
            # Po hlavičke prúdu už nemožno poslať druhú odpoveď. Telefón sa pripojí znova.
            return

    def moja_pritomnost(self, r, kto, udaje) -> None:
        j, akcia = self.server.jadro, udaje.get("akcia")
        if self.command == "GET":
            return self._json(200, j.pritomnost_stav(r, kd.TABLET if r.osoba is None else kto))
        ident = udaje.get("id")
        if r.osoba is None or ident != r.zariadenie and j.obal.patri(ident) != r.zariadenie:
            raise Nedovolene(403, PRITOMNOST_TABLET)
        if akcia == "spravy":
            stav = j.pozadie.zapis(j.pozadie.odber, r, kto, udaje.get("hodnota"))
            j.pozadie.zobud()                           # otvorené spojenie sa hneď dozvie, že správy skončili
            j.oznam_zmenu()
            return self._json(200, stav)
        if akcia == "zapni":
            return self._json(200, j.zapni_pozadie(r, kto, udaje.get("ucel", "")))
        if akcia == "vypni":
            return self._json(200, j.vypni_pritomnost(kto))
        raise ValueError(akcia)


# (metóda, cesta) → (metóda triedy Rozhranie, prístupné bez prihlásenia). Cesty zo zmluvy stráži skúška.
PREPISY = threading.Lock()
SNIMKY = threading.BoundedSemaphore(4)
TRASY = {("GET", "/app/snimka/{id}"): ("snimka", False),
         ("POST", "/app/hlas"): ("hlas", False), ("GET", "/app/"): ("stranka", True), ("GET", "/app/instalacia"): ("instalacia", True),
         ("POST", "/app/dennik"): ("dennik", False), ("POST", "/app/kalendar"): ("kalendar", False),
         ("POST", "/app/instalacia"): ("odober", False), ("POST", "/app/zariadenie"): ("zariadenie", False),
         ("POST", "/app/tablet/zobudenie"): ("zobudenie", False),
         ("GET", "/tablet"): ("tablet", True), ("GET", "/app/obal"): ("obal", True),
         ("GET", "/app/redimo-domov.apk"): ("balik", True), ("GET", "/app/dom.json"): ("dom", False),
         ("GET", "/app/prud"): ("prud", False), ("POST", "/dom/povel"): ("povel", False),
         ("GET", "/app/merace"): ("merace", False), ("POST", "/app/merace"): ("merace", False),
         ("POST", "/app/nakup"): ("nakup", False), ("GET", "/app/rozhovor"): ("rozhovor", False),
         ("POST", "/app/rozhovor"): ("otazka", False), ("GET", "/app/budik"): ("budik", False),
         ("GET", "/app/moznosti"): ("moznosti", False),
         ("POST", "/app/budik"): ("budik", False), ("GET", "/app/kamery"): ("kamery", False),
         ("POST", "/app/upozornenia"): ("upozornenia", False), ("POST", "/app/pin"): ("pin", False),
         ("POST", "/app/dotyk"): ("dotyk", False), ("POST", "/app/zamkni"): ("zamkni", False),
         ("POST", "/app/pozadie"): ("moja_pritomnost", False), ("GET", "/app/pozadie/stav"): ("moja_pritomnost", False),
         ("GET", "/app/poloha"): ("poloha", False), ("POST", "/app/poloha"): ("poloha", False),
         ("GET", "/app/poloha/trasa"): ("trasa", False),
         ("GET", "/app/pozadie/prud"): ("spravy", True), ("POST", "/app/pozadie/poloha"): ("bod", True),
         ("POST", "/app/pozadie/stav"): ("pritomnost", True),
         ("POST", "/app/odomkni"): ("odomkni", False), ("POST", "/app/zamok"): ("zamok", False),
         ("POST", "/zariadenie/potvrd"): ("potvrd", False), ("POST", "/app/pozvanka"): ("pozvanka", False),
         ("POST", "/app/pozvanka/zrus"): ("zrus_pozvanku", False), ("GET", "/app/zariadenia"): ("zariadenia", False),
         ("POST", "/app/zariadenia/odhlas"): ("odhlas_zariadenie", False),
         # PIN na spoločnom tablete si dospelý nastaví vo vlastnom telefóne
         ("GET", "/app/pin/moj"): ("moj_pin", False), ("POST", "/app/pin/moj"): ("moj_pin", False),
         # Pridanie a prihlásenie zariadenia, celý postup je v jadro/aplikacia/README.md. Autorita je mimo zmluvy.
         ("GET", "/relacia.json"): ("relacia", False), ("GET", "/autorita.crt"): ("autorita", True),
         ("GET", "/app/povod.json"): ("povod", True),
         ("POST", "/zariadenie/nove"): ("nove", True), ("POST", "/zariadenie/vyzva"): ("vyzva", True),
         ("POST", "/zariadenie/prihlas"): ("prihlas", True), ("POST", "/zariadenie/odhlas"): ("odhlas", False)}
# Čo smie zariadenie so zamknutým zámkom aplikácie, aj trasy bez prihlásenia. Všetko ostatné, aj trasa pridaná neskôr, dostane
# 423. Prúd posiela len druh poplachu, relácia len token a stav zámku, hlásenie obalu nič o domácnosti nevracia. Trasy bez
# prihlásenia v zozname cookie nečítajú: obal aplikácie, jej vydanie, autorita, pôvod programu a pridanie, výzva a prihlásenie
# zariadenia.
ZAMKNUTE_SMIE = frozenset({("GET", "/relacia.json"), ("POST", "/app/odomkni"), ("POST", "/app/zamkni"), ("GET", "/app/prud"),
                           ("POST", "/app/zariadenie"), ("GET", "/app/"), ("GET", "/tablet"), ("GET", "/app/obal"),
                           ("GET", "/app/redimo-domov.apk"), ("GET", "/autorita.crt"), ("GET", "/app/povod.json"),
                           ("POST", "/zariadenie/nove"),
                           ("POST", "/zariadenie/vyzva"), ("POST", "/zariadenie/prihlas"), ("POST", "/app/pozadie/stav"),
                           ("GET", "/app/pozadie/prud"), ("POST", "/app/pozadie/poloha")})
# Čo tablet nespraví ani po PIN-e: prehľad zariadení správcu a PIN patria do telefónu toho človeka.
BEZ_POVYSENIA = frozenset({k for k, (m, _) in TRASY.items() if m in {
    "potvrd", "pozvanka", "zrus_pozvanku", "zariadenia", "odhlas_zariadenie", "zobudenie"}} | {("POST", "/app/instalacia"),
                                                                                             ("POST", "/app/pin/moj")})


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

    def __init__(self, adresa: tuple, jadro: Jadro, tls, autorita: Path, vstup=None):
        self.len_pozadie = vstup is not None
        self.jadro, self.tls, self.autorita = jadro, tls, autorita
        self._volne = threading.BoundedSemaphore(12 if self.len_pozadie else NAJVIAC_SPOJENI)
        super().__init__(adresa, Rozhranie, bind_and_activate=not self.len_pozadie)
        if self.len_pozadie:
            self.socket.close()
            self.socket = vstup

    def server_bind(self):
        """HTTPServer tu hľadá meno stroja v DNS a bez internetu by tým zdržal štart služby."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def verify_request(self, request, client_address):
        """Mimo domácej siete sa neodpovedá, ani keby niekto otvoril port na smerovači."""
        if self.len_pozadie:
            return self.jadro._pozadie_zapnute()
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
        jadro = Jadro(dom, Sklad(), cert.odtlacok(kluc.public_key()), Subory(APLIKACIA), Obal(APLIKACIA / "obal", STAV),
                      budiky=ZmenyBudikov(STAV), pritomnost=Pritomnost(STAV))
        jadro.ha = Spojenie(dom, lambda: webova_zasuvka(profil.adresa("ha")), cert.poverenie("ha_token").decode("ascii"),
                            jadro.oznam_zmenu, priebeh=jadro.z_jednotky, spravy=jadro.pozadie.zarad)
        server = Server(("0.0.0.0", PORT), jadro, Tls(cert.PRIECINOK / cert.RETAZ, KLUC_V_PAMATI), cert.PRIECINOK / cert.AUTORITA)
        server.tls()                                    # bez certifikátu služba nemá čo podať, systemd ju o chvíľu skúsi znova
    except Exception as e:                              # text chyby by mohol obsahovať cestu k tajomstvu
        print(f"Server aplikácie sa nespustil ({type(e).__name__}). Spustite krok 15-aplikacia.", file=sys.stderr)
        return 1
    odtlacky = _profil_na_disku(profil.cesta)
    ohlasovac = Ohlasovac(lambda: cert.moja_adresa(profil.adresa("ha")), lambda: tuple(filter(None, (cert.MENO, jadro.meno))))
    ohlasovac.start()
    jadro.ha.start()
    if (os.getenv("LISTEN_PID") == str(os.getpid()) and os.getenv("LISTEN_FDS") == "1"
            and os.getenv("LISTEN_FDNAMES") == "pozadie"):
        vstup = socket.socket(fileno=3)
        if jadro._pozadie_zapnute():
            pozadie = Server(vstup.getsockname(), jadro, server.tls, server.autorita, vstup)
            threading.Thread(target=pozadie.serve_forever, daemon=True).start()
        else:
            vstup.close()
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


BEZ_CLENOV = ("Domácnosť ešte nemá členov. Otvorte v Proxmoxe stroj redimo-domov-mozog, záložku Console, a zadajte: "
              "domov-clenovia zaloz.")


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
        vypis(BEZ_CLENOV)
        return 1
    ludia = sorted((k.meno, o) for o in jadro._domacnost.stav.clenovia if (k := jadro.kto(o)))
    volby = [(f"{m} – telefón", o) for m, o in ludia] + [("Spoločný tablet na stenu", None)]
    volby.extend((f"{m} – tablet alebo iné zariadenie", o) for m, o in ludia)
    for i, (meno, _) in enumerate(volby, 1):
        vypis(f"{i}. {meno}")
    volba = citaj("Komu zariadenie patrí? Zadajte číslo: ").strip()
    if not volba.isdigit() or not 1 <= int(volba) <= len(volby):
        vypis("Také číslo v zozname nie je. Zadajte príkaz znova.")
        return 1
    meno, osoba = volby[int(volba) - 1]
    qr, _ = jadro.vydaj_pozvanku(osoba, None, adresa, POZVANKA, telefon=int(volba) <= len(ludia))
    vypis(f"\n{_qr(qr)}\n{meno}: odfoťte kód v aplikácii Redimo Domov. Platí raz a "
          f"15 minút. Nikomu ho neposielajte, kto ho odfotí, bude v aplikácii vystupovať ako {meno}.")
    return 0


BEZ_VYDANIA_OBALU = ("Podpísané vydanie aplikácie pre Android v dome ešte nie je, tablet by si ju nemal odkiaľ stiahnuť. Kód na "
                     "prípravu vytvoríte, keď ho prinesie aktualizácia Redimo Domov.")


def podpis_obalu() -> str | None:
    """Odtlačok certifikátu vydavateľa v base64url bez výplne, ako ho chce sprievodca Androidu. None, keď ho vydanie nemá."""
    with contextlib.suppress(OSError, ValueError):
        sucet = bytes.fromhex(PODPIS_OBALU.read_text(encoding="ascii").strip())
        if len(sucet) == 32:
            return b64url(sucet)
    return None


def kod_pripravy(adresa: str, meno: str, podpis: str, kod: str) -> str:
    """Obsah QR pre sprievodcu prvým zapnutím Androidu: tablet si stiahne podpísaný balík z domu, overí jeho podpis a aplikáciu
    urobí správcom zariadenia. Adresu domu si prevezme Spravca.prevezmi. Sieť ani jej heslo v kóde nie sú, Wi-Fi vyberie človek."""
    return json.dumps({
        "android.app.extra.PROVISIONING_DEVICE_ADMIN_COMPONENT_NAME": SPRAVCA_TABLETU,
        "android.app.extra.PROVISIONING_DEVICE_ADMIN_PACKAGE_DOWNLOAD_LOCATION":
            f"https://{adresa}/app/redimo-domov.apk?" + urlencode({"priprava": kod}),
        "android.app.extra.PROVISIONING_DEVICE_ADMIN_SIGNATURE_CHECKSUM": podpis,
        "android.app.extra.PROVISIONING_ADMIN_EXTRAS_BUNDLE": {ADRESA_DOMU: meno}}, separators=(",", ":"))


def priprav_tablet(jadro: Jadro, adresa: str, vypis=print) -> int:
    """QR na prípravu nového tabletu v továrenskom stave. Prístup k domu z neho nevznikne, tablet sa potom pridá pozvánkou."""
    jadro.obnov()
    if not jadro.zalozena:
        vypis(BEZ_CLENOV)
        return 1
    podpis = podpis_obalu()
    if not jadro.obal.cislo or podpis is None:
        vypis(BEZ_VYDANIA_OBALU)
        return 1
    kod, _ = jadro.vydaj_pripravu()
    hodin = int(PRIPRAVA.total_seconds()) // 3600
    vypis(f"\n{_qr(kod_pripravy(adresa, jadro.meno, podpis, kod))}\n"
          f"Kód na prípravu nového tabletu s Androidom 9 alebo novším. Platí raz a {hodin} hodiny.\n"
          "Tablet musí byť v továrenskom stave. Ak ho už niekto používal, najprv v ňom obnovte výrobné nastavenia, vymažú sa tým "
          "všetky jeho údaje.\n"
          "Na uvítacej obrazovke ťuknite šesťkrát na to isté miesto a odfoťte kód. Domácu Wi-Fi vyberiete v sprievodcovi, jej "
          "heslo do kódu nepatrí.\n"
          "Keď sa aplikácia otvorí, pridajte tablet pozvánkou: bin/domov aplikacia pozvi, voľba Spoločný tablet na stenu.")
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
    if argv not in (["pozvi"], ["priprav-tablet"], ["zariadenia"]) and not (len(argv) == 2 and argv[0] == "odhlas"):
        print("Použitie: kardea_app.py sluzba | pozvi | priprav-tablet | zariadenia | odhlas <číslo>", file=sys.stderr)
        return 2
    if argv in (["pozvi"], ["priprav-tablet"]) and not (sys.stdin.isatty() and sys.stdout.isatty()):
        co = "Pozvánku" if argv == ["pozvi"] else "Kód na prípravu tabletu"
        print(f"{co} smie vidieť len človek. Nech vo svojom termináli spustí: bin/domov aplikacia {argv[0]}", file=sys.stderr)
        return 3
    try:
        import kardea_domacnost
        from cryptography import x509
        verejny = x509.load_pem_x509_certificate((cert.PRIECINOK / cert.RETAZ).read_bytes()).public_key()
        profil = kardea_domacnost.nacitaj()
        obal = Obal(APLIKACIA / "obal" if argv == ["priprav-tablet"] else Path("/nikde"), Path("/nikde"))
        jadro = Jadro(None, Sklad(), cert.odtlacok(verejny), Subory(Path("/nikde")), obal)
        if argv == ["pozvi"]:
            return pozvi(jadro, cert.moja_adresa(profil.adresa("ha")))
        if argv == ["priprav-tablet"]:
            return priprav_tablet(jadro, cert.moja_adresa(profil.adresa("ha")))
        return zariadenia(jadro) if argv == ["zariadenia"] else odhlas(jadro, argv[1])
    except Exception as e:                              # databáza alebo súbor; obsah do výpisu nepatrí
        print(f"Server aplikácie nie je pripravený ({type(e).__name__}). Spustite krok 15-aplikacia.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
