#!/usr/bin/env python3
"""Domáca skupina: domy jedného používateľa vedia o sebe všetko a zastúpia sa (docs/SIET.md, Domáca skupina).

Dve polovice nad spoločnou databázou, obe v službe skupiny (`sluzba_skupiny.py`). Výmena (`Jadro`, `Rozhovor`) hovorí
s inými domami cez službu siete, tá vidí len zašifrované správy (`most.py`). Domáca (`Domaca`) zbiera údaje, hovorí s ľuďmi
a vykonáva povely. Keď jedna stojí, druhá len čaká. Príkazy správcu bežia ako samostatný program.

  POLOZKY                             tvar, zdroj, ako často, strop a ako dlho sa drží každá položka
  j.uloz_vlastne(polozka, zaznamy)    údaje tohto domu; odošlú sa samy, raz a s pôvodným časom
  j.kopie(dom, polozka, pre=osoba)    kópie z iných domov, len na čítanie a s vekom
  j.navrhni(druh, …), j.potvrd(…)     listina na potvrdenie správcu v telefóne
  j.vytvor_kod(), j.zadaj_kod(kod)    pozvánka ďalšieho domu, 10 minút a na jeden raz
  j.posli_povel(…)                    žiadosť do iného domu, rozhodne on
  Rozhovor(j)                         rozhovor s iným domom, objekt pre most.pocuvaj
  Domaca(j, …).tik()                  raz za minútu: zber, poplachy, stráž, oznamy, povely

Práva drží `clenstvo.py`: každý záznam prejde cez `smie_vymenit()` pred odoslaním aj pri prijatí. Čo príde z iného
domu, je údaj, nikdy príkaz. Povel vykoná len cieľový dom a len podľa svojich práv.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import secrets
import sys
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import MappingProxyType

if __package__ in (None, ""):               # spustené ako súbor, balík je o priečinok vyššie
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from siet import clenstvo as cl
from siet import preukaz as pr
from siet import spojenie as sp
from siet import spolupraca as spol
from siet import vymena as vy
from siet import zapis
from siet.zapis import ChybaSiete, proto

MINUTA = timedelta(minutes=1)
TICHO = 5 * MINUTA                  # po tomto čase ostatné domy ohlásia, že dom mlčí
CERSTVE = 2 * MINUTA                # iný dom sa ozval teraz, moja vlastná sieť teda ide
PAUZA = 3 * MINUTA                  # medzera v mojom behu; ticho sa potom ráta odznova
MAX_UDRZBA = 120                    # minút
KOD_PLATI = 10 * MINUTA
KOD_POKUSOV = 5
PAROVANIE = timedelta(days=1)       # dokedy po zadaní kódu stihnú potvrdiť obaja správcovia
OZNAM_PLATI = timedelta(days=1)
POVEL_PLATI = 2 * MINUTA            # povel, ktorý prišiel neskoro, by človeka prekvapil
POTVRDENIE_PLATI = 2 * MINUTA        # toľko má človek na potvrdenie citlivého povelu v telefóne
VYKONANIE = 10 * MINUTA             # po tomto čase sa prerušené vykonanie prizná ako neisté
MAX_LISTIN, MAX_RETAZI = 2000, 64
MAX_ZLADENIE = 160 * 1024           # bajtov listín v jednej správe
KUSOK = 28 * 1024
MAX_KUSKOV = 2400                   # asi 64 MB
DRZITELOV = 2
VYZVA_ZALOHY = timedelta(days=7)
ZABUDNI = cl.VYMAZ_PO_ODCHODE - timedelta(days=1)       # deň rezervy pred koncom lehoty
MESIAC_TICHA = ZABUDNI - timedelta(days=1)              # o deň skôr, než by druhý dom mohol začať mazať
MRAZ = 50                           # desatiny stupňa Celzia
SLABA_BATERIA = 20                  # percent
TREBA_CLOVEKA = 3
PAMAT = ("pamat", "o_cloveku", "poucenia")              # čo človek vie v dome zmazať a iný dom o tom vie
ODOBRATY = ("Dom {} je odobratý zo skupiny a jeho počítač sa už k ostatným domom nedostane; ak ho ukradli, vymeňte heslá, "
            "ktoré boli len v tom dome.")
NIE_JE_DNU = "Dom, z ktorého povel prišiel, už v skupine nie je. Nič sa nestalo."


# --- položky ---------------------------------------------------------------------------------------------------

_r, _t, _null, _log = zapis._riadok, zapis._text, proto._null, proto._logicke
_CAS, _cele = proto._cas, proto._cislo
_CLOVEK = _null(cl.OSOBA)


def _json_text(najviac):
    """Voľné údaje modulu ako text JSON: desatinné čísla pevný tvar správy nepozná."""
    def tvar(x):
        try:
            return isinstance(x, str) and len(x) <= najviac and isinstance(json.loads(x), (dict, list))
        except ValueError:
            return False
    return tvar


@dataclass(frozen=True)
class Polozka:
    tvar: dict              # presné polia jedného záznamu
    zdroj: str              # odkiaľ ju dom berie
    minut: int              # ako často sa číta zdroj; neodíde nič, čo sa nezmenilo
    velkost: int            # najviac bajtov jedného záznamu
    pocet: int              # najviac záznamov jedného domu
    dni: int | None = None  # ako dlho sa drží; None = kým platí


POLOZKY = {
    "stav": Polozka({
        "teploty": proto._zoznam(0, 60, proto._objekt(kde=_r(80), desatin=_cele(-1000, 2000))),
        "otvorene": proto._zoznam(0, 100, _r(80)), "nedostupnych": _cele(0, 100000),
        "baterie": proto._zoznam(0, 200, proto._objekt(co=_r(80), percent=_cele(0, 100)))},
        "Home Assistant", 1, 32768, 1),
    "poplachy": Polozka({"druh": _r(40), "kde": _r(80), "od": _CAS, "do": _null(_CAS)},
                        "modul dohlad", 1, 1024, 2000, 90),
    "pritomnost": Polozka({"doma": _log, "miesto": _null(_r(80)), "od": _null(_CAS)}, "Home Assistant", 1, 1024, 50),
    "kamery_udalosti": Polozka({"kamera": _r(80), "co": _r(200), "kedy": _CAS}, "databáza", 1, 1024, 5000, 30),
    "merania": Polozka({"nazov": _r(120), "hodnota": _r(40), "jednotka": _null(_r(16))},
                       "Home Assistant", 15, 1024, 2000),
    "spotreba": Polozka({"nazov": _r(120), "hodnota": _r(40), "jednotka": _null(_r(16))},
                        "Home Assistant", 60, 1024, 500),
    "zariadenia": Polozka({"nazov": _r(120), "druh": _r(40), "rola": _null(_r(80)), "dostupne": _null(_log)},
                          "profil a Home Assistant", 15, 1024, 5000),
    "poruchy": Polozka({"popis": _t(2000), "stav": _r(40), "od": _CAS, "riesenie": _null(_t(4000))},
                       "databáza", 5, 16384, 2000, 400),
    "verzie": Polozka({"verzia": _r(80)}, "vydanie a Home Assistant", 60, 512, 200),
    "stav_zaloh": Polozka({"kedy": _null(_CAS), "ok": _log, "popis": _r(300)}, "skupina", 60, 1024, 10),
    "rutiny": Polozka({"nazov": _r(160), "popis": _null(_t(12000)), "aktivna": _log},
                      "profil", 15, 32768, 500),
    "automatizacie": Polozka({"nazov": _r(160), "aktivna": _log}, "Home Assistant", 15, 1024, 2000),
    "nastavenia": Polozka({"zapnute": _log, "udaje": _json_text(24000)}, "profil", 15, 40000, 100),
    "vety": Polozka({"veta": _r(300), "znamena": _t(1000)}, "zatiaľ žiadny", 60, 8192, 2000),
    "pamat": Polozka({"text": _t(8000), "kategoria": _null(_r(60))}, "databáza", 15, 40000, 5000),
    "poucenia": Polozka({"potreba": _null(_t(1000)), "sprav": _t(2000), "nerob": _null(_t(1000))},
                        "databáza", 15, 20000, 2000),
    "riesenia": Polozka({"nazov": _r(160), "modul": _null(proto.MODUL), "text": _t(8000)},
                        "doplnky domácnosti", 60, 40000, 2000),
    "o_cloveku": Polozka({"text": _t(8000)}, "databáza", 15, 40000, 5000),
    "oslovenie": Polozka({"oslovenie": _r(80)}, "profil", 60, 512, 50),
    "kalendar": Polozka({"nazov": _r(300), "od": _CAS, "do": _null(_CAS)}, "potvrdený osobný kalendár", 15, 2048, 2000),
    "budiky": Polozka({"cas": _r(40), "popis": _null(_r(200)), "aktivny": _log}, "modul budik", 5, 1024, 200),
    "spolupraca": Polozka({"vec": spol.je_vec}, "agenti domov", 1, 36000, 5000, 400),
}
# Služobný záznam domu ide aj pri vypnutých položkách: bez mena a údržby by stráž hlásila plané poplachy.
SLUZOBNA = "dom"
_SLUZOBNA = Polozka({"nazov": _r(80), "udrzba_do": _null(_CAS), "obsluzi": _log}, "skupina", 1, 1024, 1)
UDALOSTI = ("poplachy", "kamery_udalosti", "poruchy", "kalendar")
PREDNOST = (SLUZOBNA, "stav", "pritomnost", "kamery_udalosti")


def _polozka(meno: str) -> Polozka | None:
    return _SLUZOBNA if meno == SLUZOBNA else POLOZKY.get(meno)


# --- heslá a kľúče neodídu nikdy ----------------------------------------------------------------------------------

_TAJNE_POLE = re.compile(r"(?i)hesl|passw|passphrase|psk|token|secret|tajomstv|api_?key|private_?key|credential"
                         r"|(?:^|_)(?:pin|puk|kluc|key|kod|code)(?:$|_)")
# Veta z pamäte domu, v ktorej je pri slove heslo aj niečo s číslicou. Radšej ostane doma jedna veta navyše.
_TAJNA_VETA = re.compile(r"(?i)\b(?:hesl\w*|pin|passw\w*)\b.{0,40}?\b(?=\w*\d)\w{4,}")
_kontrola = None


def _tajny_riadok(riadok: str) -> bool:
    global _kontrola
    if _kontrola is None:
        _kontrola = zapis._kontrola_kanala()[0]
    return bool(_TAJNA_VETA.search(riadok)) or any(druh == "tajomstvo" for druh, _ in _kontrola._detektory(riadok))


def tajne_pole(x, pole: str = "záznam"):
    """Meno prvého poľa, v ktorom je heslo alebo kľúč, inak None. Hodnotu nevráti ani nezapíše."""
    if isinstance(x, dict):
        return next((n for k, v in x.items() if (n := tajne_pole(v, str(k)))), None)
    if isinstance(x, list):
        return next((n for v in x if (n := tajne_pole(v, pole))), None)
    if x is None or isinstance(x, bool) or x == "":
        return None
    if _TAJNE_POLE.search(pole):
        return pole
    if not isinstance(x, str):
        return None
    if x.lstrip()[:1] in ("{", "["):
        try:
            if n := tajne_pole(json.loads(x), pole):
                return n
        except ValueError:
            pass
    text = unicodedata.normalize("NFC", x)
    riadky = [r for t in text.splitlines() for r in (t, f'{pole}: "{t}"')]
    return pole if any(map(_tajny_riadok, riadky)) else None


# --- pomôcky ---------------------------------------------------------------------------------------------------------


def _cas(kedy: datetime) -> str:
    return kedy.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _datum(cas: str) -> datetime:
    return datetime.fromisoformat(cas[:-1] + "+00:00")


def _json(x) -> str:
    return proto.canonical(x).decode("utf-8")


def _hkdf(tajne: bytes, na_co: str) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(hashes.SHA256(), 32, None, na_co.encode("utf-8")).derive(tajne)


def _zamok_ulozenia(ulozenie: bytes) -> bytes:
    return _hkdf(ulozenie, "redimo-domov-skupina-ulozenie/v1")


def zasifruj(kluc: bytes, obsah: bytes, vazba) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    nonce = secrets.token_bytes(12)
    return nonce + ChaCha20Poly1305(kluc).encrypt(nonce, obsah, proto.canonical(vazba))


def desifruj(kluc: bytes, obsah: bytes, vazba):
    """Obsah, alebo None, keď kľúč alebo väzba nesedí."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    try:
        return ChaCha20Poly1305(kluc).decrypt(obsah[:12], obsah[12:], proto.canonical(vazba))
    except (InvalidTag, ValueError):
        return None


def parovy_kluc(semienko: bytes, moj: str, druhy: str) -> bytes:
    """Spoločný kľúč dvoch uzlov z ich sieťových kľúčov (X25519 z Ed25519). Vypočítajú ho len oni dvaja."""
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    p = 2 ** 255 - 19
    y = int.from_bytes(zapis.z_b64url(druhy), "little") & (2 ** 255 - 1)
    u = (1 + y) * pow(1 - y, p - 2, p) % p
    tajne = X25519PrivateKey.from_private_bytes(hashlib.sha512(semienko).digest()[:32]).exchange(
        X25519PublicKey.from_public_bytes(u.to_bytes(32, "little")))
    return _hkdf(tajne, "redimo-domov-skupina-par/v1\n" + "\n".join(sorted((moj, druhy))))


def _vek(teraz: datetime, cas: str) -> str:
    minut = max(0, int((teraz - _datum(cas)).total_seconds() // 60))
    for hranica, delitel, jednotka in ((60, 1, "min"), (2880, 60, "h")):
        if minut < hranica:
            return f"pred {minut // delitel} {jednotka}"
    return f"pred {minut // 1440} dňami"


@dataclass(frozen=True)
class Kopia:
    """Údaj iného domu. Je len na čítanie a vždy nesie dom a čas, aby ho nikto nepokladal za vlastný."""
    dom: str
    nazov: str
    polozka: str
    kluc: str
    osoba: str | None
    kedy: str               # keď sa to stalo
    vek: str                # ako dávno to platilo: udalosť od svojho času, stav od posledného ozvania domu
    telo: MappingProxyType


# --- kód na pripojenie -------------------------------------------------------------------------------------------------

_ZNAKY = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"     # bez I, L, O a U, aby sa kód dal prečítať nahlas
_QR = re.compile(r"REDIMO:([A-Za-z0-9_-]{43}):([0-9A-HJKMNP-TV-Z]{8})")


def _znaky(bajty: bytes, n: int) -> str:
    x = int.from_bytes(bajty, "big")
    return "".join(_ZNAKY[(x >> 5 * i) & 31] for i in range(n))


def zaciatok_kluca(kluc: str) -> str:
    """Štyri znaky, podľa ktorých druhý dom nájde uzol, ktorý kód vydal."""
    return _znaky(hashlib.sha256(b"redimo-domov-kod/v1\n" + kluc.encode("ascii")).digest(), 4)


def rozober_kod(text: str) -> tuple:
    """(sieťový kľúč alebo None, začiatok kľúča, tajná časť) z krátkeho kódu alebo z QR."""
    text = (text or "").strip()
    if (m := _QR.fullmatch(text)) and zapis.KLUC(m[1]):
        return m[1], zaciatok_kluca(m[1]), m[2]
    k = re.sub(r"[\s-]", "", text).upper().translate(str.maketrans("OIL", "011"))
    if len(k) != 12 or set(k) - set(_ZNAKY):
        raise ChybaSiete("kod", "Kód má 12 znakov v troch skupinách. Prepíšte ho znova.")
    return None, k[:4], k[4:]


def _kluc_kodu(tajna: str, hostitel: str) -> bytes:
    return hashlib.scrypt(tajna.encode("ascii"), salt=b"redimo-domov-parovanie/v1\n" + hostitel.encode("ascii"),
                          n=2 ** 14, r=8, p=1, dklen=32)


# --- povely --------------------------------------------------------------------------------------------------------------

# Aké právo treba na ktorú oblasť zariadení. Čo tu nie je, z iného domu ovládať nejde.
PRAVO_OBLASTI = {
    "light": "ovladat", "switch": "ovladat", "fan": "ovladat", "media_player": "ovladat", "cover": "ovladat",
    "vacuum": "ovladat", "humidifier": "ovladat", "climate": "kurenie", "water_heater": "kurenie",
    "lock": "citlive", "alarm_control_panel": "citlive", "valve": "citlive", "siren": "citlive"}
AGENT_SMIE = frozenset(("modul.oprav", "modul.aktualizuj"))
_POVEL = {
    "id": proto._vzor(r"[0-9a-f]{32}"), "osoba": _CLOVEK, "odkial": proto._jedno("telefon", "hlas", "agent"),
    "sluzba": proto._vzor(r"[a-z_]{2,40}\.[a-z0-9_]{2,60}"),
    "ciel": _null(proto._vzor(r"[a-z_]{2,40}\.[a-z0-9_]{1,120}")),
    "udaje": lambda x: isinstance(x, dict) and len(x) <= 10 and all(
        re.fullmatch(r"[a-z_]{1,40}", str(k)) and k not in ("entity_id", "device_id", "area_id", "label_id", "floor_id")
        and (isinstance(h, bool) or _cele(-proto.MAX_CISLO, proto.MAX_CISLO)(h) or _r(200)(h)) for k, h in x.items()),
    "kedy": _CAS}
HOTOVE = ("vykonany", "odmietnuty", "neuspel", "vyprsal")
_POTVRDENIE = {k: cl._TVAR_PODPISU[k] for k in ("kluc", "klient", "overovac", "sig")}
CITLIVE_VYPNUTE = ("Citlivé zariadenia tohto domu sa z iného domu neovládajú. Jeho správca to vie povoliť príkazom "
                   "bin/domov suhlas citlive_z_domu ano.")
BEZ_MOJ_DOM = "Potvrďte vo svojom telefóne, že aj druhý dom je váš."
SLOVAMI = {"unlock": "odomknúť", "lock": "zamknúť", "open": "otvoriť", "open_cover": "otvoriť", "close_cover": "zatvoriť",
           "open_valve": "otvoriť", "close_valve": "zatvoriť", "turn_on": "zapnúť", "turn_off": "vypnúť",
           "alarm_disarm": "vypnúť alarm"}


def vyzva_na_povel(ciel: str, zdroj: str, povel: dict) -> str:
    """Výzva, ktorú podpíše telefón. Patrí presne k tomuto povelu, k domu, ktorý ho vykoná, aj k domu, z ktorého prišiel."""
    return proto.b64url(hashlib.sha256(b"redimo-domov-povel/v1\n" + proto.canonical([ciel, zdroj, povel])).digest())

# --- správy medzi domami ----------------------------------------------------------------------------------------------------

_HEX32 = proto._vzor(r"[0-9a-f]{32}")


def _bajty(x) -> bool:
    try:
        return isinstance(x, str) and 0 < len(base64.b64decode(x, validate=True)) <= KUSOK
    except ValueError:
        return False


TVARY_SPRAV = {
    "zaznam": {"polozka": _r(20), "kluc": _r(190), "osoba": _CLOVEK, "cislo": zapis.CISLO, "kedy": _CAS,
               "telo": lambda x: x is None or isinstance(x, dict)},
    "oznam": {"id": _HEX32, "osoby": proto._zoznam(1, 50, cl.OSOBA), "text": _t(4000), "naliehave": _log,
              "kedy": _CAS, "plati_do": _CAS},
    "oznam_vysledok": {"id": _HEX32, "stav": proto._jedno("doruceny", "nejde")},
    "povel": {"povel": proto._objekt(**_POVEL)},
    "povel_potvrdenie": {"id": _HEX32, "odpoved": proto._objekt(**_POTVRDENIE)},
    "povel_vysledok": {"id": _HEX32, "stav": proto._jedno("telefon", *HOTOVE), "odpoved": proto._retazec},
    "kusok": {"zaloha": zapis.ID, "kedy": _CAS, "kuskov": _cele(1, MAX_KUSKOV), "poradie": _cele(0, MAX_KUSKOV - 1),
              "obsah": _bajty},
    "drzim": {"zaloha": zapis.ID},
    "vyzva": {"zaloha": zapis.ID, "poradie": _cele(0, MAX_KUSKOV - 1), "sol": zapis.SOL},
    "dokaz": {"zaloha": zapis.ID, "sol": zapis.SOL, "odtlacok": _null(zapis.ID)},
}
_LISTINY = proto._zoznam(0, MAX_LISTIN, lambda x: isinstance(x, dict))
_TVAR_ZLADENIA = {
    "v": _cele(1, 1), "hlavy": lambda x: isinstance(x, dict) and len(x) <= MAX_RETAZI + 1 and all(
        isinstance(h, list) and len(h) == 2 and _cele(1, MAX_LISTIN)(h[0]) and zapis.ID(h[1]) for h in x.values()),
    "retaze": proto._zoznam(0, MAX_RETAZI + 1, proto._objekt(retaz=_r(22), od=_cele(0, MAX_LISTIN), listiny=_LISTINY)),
    "suhlasy": _LISTINY, "mam_suhlasy": proto._zoznam(0, MAX_LISTIN, zapis.ID),
    "znacka": _null(zapis.ID), "odtlacok": _null(zapis.ID), "kluc": _null(zapis.KLUC),
    "uzly": lambda x: isinstance(x, dict) and len(x) <= MAX_RETAZI and all(
        cl.DOMACNOST(d) and isinstance(u, list) and len(u) == 2 and zapis.UZOL(u[0]) and zapis.KLUC(u[1])
        for d, u in x.items())}
_TVAR_KODU = {"v": _cele(1, 1), "druh": proto._jedno("dom", "obnova"), "dom": cl.DOMACNOST, "uzol": zapis.UZOL,
              "nazov": _r(80), "skupina": _null(cl.SKUPINA), "zaloha": _null(zapis.ID), "kuskov": _cele(0, MAX_KUSKOV),
              "kedy": _null(_CAS), "kusok": _null(_cele(0, 2 * MAX_KUSKOV)), "obsah": _null(_bajty)}


# --- jadro: listiny, položky, oznamy, povely a zálohy v databáze -----------------------------------------------------------------


class Jadro:
    """`semienko` je stály kľúč spojenia skupiny (32 bajtov), `uzol` jeho kód. `kluc_uzla(uzol)` je sieťový kľúč podľa preukazu,
    ak ho poznáme. `najdi_uzly(začiatok)` nájde sieťové kľúče podľa štyroch znakov kódu. `ulozenie` je tajomstvo z trezora,
    ktorým sú v databáze zamknuté kľúče skupiny. Bez `semienko` je jadro len kniha listín: dom sieť ešte nemá, alebo
    kľúče skupiny drží iný program."""

    def __init__(self, db, semienko, uzol, *, teraz, kluc_uzla=lambda u: None, najdi_uzly=lambda z: [], ulozenie=None):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        self.db, self.semienko, self.uzol, self.teraz = db, semienko, uzol, teraz
        self.kluc_uzla, self.najdi_uzly = kluc_uzla, najdi_uzly
        self.kluc = semienko and proto.par(Ed25519PrivateKey.from_private_bytes(semienko)).jwk["x"]
        self._zamok = semienko and _zamok_ulozenia(ulozenie or semienko)
        self._retaze, self._podpis_listin, self._sk = {}, None, None
        self._vyzvy, self._dokazy, self._oznamene = {}, {}, set()

    @property
    def cas(self) -> str:
        return _cas(self.teraz())

    # --- nastavenie ---

    def nastav(self, meno: str, hodnota) -> None:
        if hodnota is None:
            self.db.zmen("DELETE FROM skupina_nastavenie WHERE meno=%s", meno)
        else:
            self.db.zmen("REPLACE INTO skupina_nastavenie (meno, hodnota) VALUES (%s,%s)", meno, _json(hodnota))

    def nastavenie(self, meno: str, predvolene=None):
        r = self.db.jeden("SELECT hodnota FROM skupina_nastavenie WHERE meno=%s", meno)
        return json.loads(r["hodnota"]) if r else predvolene

    def _zamkni(self, tajne: bytes) -> str:
        return proto.b64url(zasifruj(self._zamok, tajne, ["ulozenie"]))

    def _odomkni(self, text: str, ulozenie: bytes | None = None):
        zamok = self._zamok if ulozenie is None else _zamok_ulozenia(ulozenie)
        return desifruj(zamok, zapis.z_b64url(text), ["ulozenie"])

    def _dalsie_cislo(self) -> int:
        """Rastie aj po obnove zo zálohy, lebo nikdy nie je menšie než čas. Volá sa v transakcii."""
        zaklad = int(self.teraz().timestamp())
        if not self.db.zmen("UPDATE skupina_nastavenie SET hodnota=CASE WHEN hodnota+1>%s THEN hodnota+1 ELSE %s END "
                            "WHERE meno='cislo'", zaklad, zaklad):
            self.nastav("cislo", zaklad)
        r = self.db.jeden("SELECT hodnota FROM skupina_nastavenie WHERE meno='cislo'")
        return int(float(r["hodnota"]))

    # --- listiny ---

    @property
    def ja(self):
        """Číslo tejto domácnosti, None, kým nemá zakladaciu listinu."""
        return self.nastavenie("dom")

    def _nacitaj(self) -> None:
        """Reťaze sa overujú len vtedy, keď sa v databáze zmenili."""
        podpis = tuple((r["retaz"], r["poradie"], r["id"]) for r in self.db.riadky(
            "SELECT retaz, poradie, id FROM skupina_listiny ORDER BY retaz, poradie"))
        suhlasy = tuple(r["id"] for r in self.db.riadky("SELECT id FROM skupina_suhlasy ORDER BY id"))
        if (podpis, suhlasy, self.ja) == self._podpis_listin:
            return
        surove = {}
        for r in self.db.riadky("SELECT retaz, listina FROM skupina_listiny ORDER BY retaz, poradie"):
            surove.setdefault(r["retaz"], []).append(json.loads(r["listina"]))
        skupina = {k: v for k, v in surove.items() if k.startswith("s_")}
        self._retaze = {}
        for k, l in surove.items():
            if k.startswith("d_"):
                self._retaze[k] = cl.Domacnost(l, self.uzol if k == self.ja else None)
        ja = self._retaze.get(self.ja)
        self._sk = None
        if ja is not None and ja.stav.skupina:
            cislo = ja.stav.skupina[0]
            listiny = [json.loads(r["listina"]) for r in self.db.riadky("SELECT listina FROM skupina_suhlasy ORDER BY id")]
            self._sk = self._zlozena(cislo, self._retaze, skupina.get(cislo, []), listiny)
        self._podpis_listin = (podpis, suhlasy, self.ja)

    @staticmethod
    def _zlozena(cislo, retaze, listiny, suhlasy):
        """Skupina, alebo None, kým nemáme všetko, čím sa overí. Neplatný súhlas ostatné nezhodí."""
        try:
            s = cl.Skupina(cislo, retaze.values(), listiny)
        except ChybaSiete:
            return None
        for l in suhlasy:
            try:
                s = s.s_suhlasom(l)
            except ChybaSiete:
                pass
        return s

    def domacnost(self) -> cl.Domacnost:
        self._nacitaj()
        if self.ja not in self._retaze:
            raise ChybaSiete("domacnost", "Domácnosť ešte nie je založená. V konzole stroja mozog zadajte domov-clenovia zaloz.")
        return self._retaze[self.ja]

    def skupina(self):
        """Overená skupina, ak v nej tento dom naozaj je, inak None."""
        self._nacitaj()
        return self._sk if self._sk is not None and self.ja in self._sk.zlozenie() else None

    def ostatne(self) -> list:
        s = self.skupina()
        return [d for d in s.zlozenie() if d != self.ja] if s else []

    def prijmi_domacnost(self, listiny) -> None:
        """Prvé uloženie vlastnej reťaze. Inú domácnosť nikdy neprepíše."""
        d = cl.Domacnost(listiny, self.uzol)
        if self.ja not in (None, d.cislo):
            raise ChybaSiete("domacnost", "Na tomto počítači už je iná domácnosť. Nič sa nezmenilo.")
        with self.db.transakcia():
            self._uloz_retaz(d.cislo, d.listiny)
            self.nastav("dom", d.cislo)
            self._uloz_uzol(d.cislo, self.uzol, self.kluc)

    def _uloz_retaz(self, retaz: str, listiny: list) -> None:
        """Doplní nové listiny. Od miesta, kde sa reťaz rozišla, nahradí staré novými."""
        idcka = [cl.id_listiny(l) for l in listiny]
        mam = [r["id"] for r in self.db.riadky("SELECT id FROM skupina_listiny WHERE retaz=%s ORDER BY poradie", retaz)]
        od = next((i for i, (a, b) in enumerate(zip(mam, idcka)) if a != b), min(len(mam), len(idcka)))
        with self.db.transakcia():
            self.db.zmen("DELETE FROM skupina_listiny WHERE retaz=%s AND poradie>=%s", retaz, od)
            for i in range(od, len(listiny)):
                self.db.zmen("INSERT INTO skupina_listiny (retaz, poradie, id, listina) VALUES (%s,%s,%s,%s)",
                             retaz, i, idcka[i], _json(listiny[i]))
            if any(l.get("druh") in ("polozka", "skupina", "umiestnenie") for l in listiny[od:]):
                # Čo druhý dom medzitým zahodil, treba mu poslať znova; duplicitu spozná podľa čísla.
                self.db.zmen("DELETE FROM skupina_dorucene WHERE dom=%s", retaz)

    # --- potvrdenie správcu v telefóne ---

    POPISY = {"skupina": "vstup alebo odchod zo skupiny", "dom_skupiny": "pridanie alebo odobratie domu",
              "polozka": "zapnutie alebo vypnutie položky", "moj_dom": "aj druhý dom je môj",
              "umiestnenie": "domácnosť beží na novom počítači"}

    def navrhni(self, druh: str, polia: dict, popis: str, hodin: int = 24) -> str:
        """Pripraví listinu na potvrdenie, vráti číslo žiadosti. Rovnaká žiadosť nahradí staršiu."""
        self._zaznam(druh, polia, self.cas)
        text, id = _json(polia), secrets.token_hex(16)
        with self.db.transakcia():
            self.db.zmen("DELETE FROM skupina_ziadosti WHERE druh=%s AND polia=%s", druh, text)
            self.db.zmen("INSERT INTO skupina_ziadosti (id, druh, polia, popis, plati_do) VALUES (%s,%s,%s,%s,%s)",
                         id, druh, text, popis, _cas(self.teraz() + timedelta(hours=hodin)))
        return id

    def _zaznam(self, druh, polia, kedy) -> tuple:
        """(záznam, predošlá listina) presne tak, ako ho človek podpíše."""
        if druh == "dom_skupiny":
            s = self._potrebujem_skupinu()
            return s.novy(polia["domacnost"], kedy, polia.get("stav", "plati")), s.hlava
        if druh == "moj_dom":
            z = {"druh": "moj_dom", **polia, "z": self.ja, "cislo": 1 + max(
                (l["cislo"] for l in self._suhlasy() if (l["osoba"], l["z"], l["do"])
                 == (polia["osoba"], self.ja, polia["do"])), default=0), "kedy": kedy}
            cl._over_zaznam(z)
            return z, None
        if druh not in self.POPISY:
            raise ChybaSiete("druh", "Takúto zmenu skupina nepozná.")
        d = self.domacnost()
        return d.novy(druh, kedy, **polia), d.hlava

    def _potrebujem_skupinu(self) -> cl.Skupina:
        if (s := self.skupina()) is None:
            raise ChybaSiete("skupina", "Tento dom ešte nie je v skupine. Založte ju, alebo ho pridajte do existujúcej.")
        return s

    def potrebujem_vstup(self) -> None:
        """Odísť musí aj dom, ktorý zo skupiny odobrali alebo ho ešte neprijali. Inak by sa nemal ako pridať znova."""
        if self.ja is None or not self.domacnost().stav.skupina:
            self._potrebujem_skupinu()

    def odobraty(self) -> bool:
        """Odobrali tento dom zo skupiny, hoci z nej sám neodišiel?"""
        self._nacitaj()
        l = next((l for l in reversed(self._sk.listiny) if l["domacnost"] == self.ja), None) if self._sk else None
        return bool(l) and (l["stav"], l["suhlas"]) == ("zrusene", self._retaze[self.ja].stav.skupina[1])

    def ziadosti(self) -> list:
        return self.db.riadky("SELECT id, druh, polia, popis, plati_do FROM skupina_ziadosti WHERE plati_do>%s ORDER BY plati_do",
                              self.cas)

    def na_potvrdenie(self, id: str) -> dict:
        """Čo má podpísať telefón. Pri každom otvorení dostane listina čerstvý čas."""
        r = self.db.jeden("SELECT * FROM skupina_ziadosti WHERE id=%s AND plati_do>%s", id, self.cas)
        if r is None:
            raise ChybaSiete("ziadost", "Táto žiadosť už neplatí. Spustite príkaz znova.")
        zaznam, predosla = self._zaznam(r["druh"], json.loads(r["polia"]), self.cas)
        self.db.zmen("UPDATE skupina_ziadosti SET zaznam=%s, predosla=%s WHERE id=%s", _json(zaznam), predosla, id)
        return {"id": id, "popis": r["popis"], "zaznam": zaznam, "predosla": predosla,
                "vyzva": proto.b64url(cl.vyzva(zaznam, predosla)), "adresa": self.domacnost().stav.adresa}

    def potvrd(self, id: str, odpoved: dict) -> None:
        """Odpoveď telefónu zmení reťaz. Kto to smie, rozhodne `clenstvo.py`, tu sa nič neobchádza."""
        r = self.db.jeden("SELECT * FROM skupina_ziadosti WHERE id=%s AND plati_do>%s", id, self.cas)
        if r is None or r["zaznam"] is None:
            raise ChybaSiete("ziadost", "Táto žiadosť už neplatí. Spustite príkaz znova.")
        zaznam = json.loads(r["zaznam"])
        listina, ostatne = cl.zloz(zaznam, r["predosla"], odpoved), self.ostatne()
        with self.db.transakcia():
            if r["druh"] == "dom_skupiny":
                s = self._potrebujem_skupinu().prijmi(listina, self.cas)
                self._uloz_retaz(s.cislo, s.listiny)
                if zaznam["stav"] == "zrusene":
                    self.nastav("povedz_zmenu", [d for d in ostatne if d != zaznam["domacnost"]])
            elif r["druh"] == "moj_dom":
                self._potrebujem_skupinu().s_suhlasom(listina, self.cas)
                self._uloz_suhlas(listina)
            else:
                self.prijmi_listiny([listina])
                if r["druh"] == "skupina" and zaznam["skupina"] is None:
                    do = _cas(self.teraz() + cl.VYMAZ_PO_ODCHODE)
                    self.nastav("rozlucka", {d: do for d in ostatne})
            self.db.zmen("DELETE FROM skupina_ziadosti WHERE id=%s", id)
        self.uprac()
        self.obnov_kluc()

    def prijmi_listiny(self, listiny: list) -> cl.Domacnost:
        """Listiny vlastnej domácnosti, ktoré človek práve potvrdil. Platia všetky, alebo žiadna. Uzol, z ktorého sa
        domácnosť odsťahovala, nové neprijíma; obnova kódom smie byť prvý krok na novom počítači."""
        d = self.domacnost()
        if self.nezladeny():
            raise ChybaSiete("zladenie", "Tento počítač ešte od domu, ktorý zálohu vydal, nevie, čo sa v domácnosti zmenilo po "
                             "zálohe. Nechajte ho zapnutý a pripojený a o minútu to skúste znova.")
        for l in listiny:
            novy = d.prijmi(l, self.cas)
            if not (d.bezi_tu() or novy.bezi_tu() or l.get("druh") == "obnova"):
                raise ChybaSiete("uzol", "Správca ešte nepotvrdil, že domácnosť beží na tomto počítači. Najprv potvrďte to.")
            d = novy
        self._uloz_retaz(d.cislo, d.listiny)
        return d

    def nezladeny(self) -> bool:
        """Obnovený počítač, ktorému ešte iný dom nedoplnil listiny novšie než záloha. Keby teraz niečo podpísal, vznikli by dve
        verzie domácnosti, ostatné domy by ho neuznali a vrátil by sa aj človek, ktorého medzitým niekto odobral."""
        return (self.nastavenie("obnovena") or {}).get("zladena") is False

    def _over_zladenie(self, hlavy: dict) -> None:
        """`hlavy` prišli od domu, ktorý vydal kód. Keď jeho posledná listina tejto domácnosti je aj tu, nič nechýba."""
        o, moje, (n, id) = self.nastavenie("obnovena"), self.domacnost().listiny, hlavy.get(self.ja, (0, None))
        if 0 < n <= len(moje) and cl.id_listiny(moje[n - 1]) == id:
            self.nastav("obnovena", {**o, "zladena": True})

    def _suhlasy(self) -> list:
        return [json.loads(r["listina"]) for r in self.db.riadky("SELECT listina FROM skupina_suhlasy ORDER BY id")]

    def _uloz_suhlas(self, l: dict) -> None:
        self.db.zmen("REPLACE INTO skupina_suhlasy (id, listina) VALUES (%s,%s)", cl.id_listiny(l), _json(l))
        for d in (l["z"], l["do"]):
            self.db.zmen("DELETE FROM skupina_dorucene WHERE dom=%s AND osoba=%s", d, l["osoba"])

    # --- domy a uzly ---

    def _uloz_uzol(self, dom, uzol, kluc) -> None:
        if not self.db.zmen("UPDATE skupina_domy SET uzol=%s, kluc=%s WHERE dom=%s", uzol, kluc, dom) \
                and self.db.jeden("SELECT dom FROM skupina_domy WHERE dom=%s", dom) is None:
            self.db.zmen("INSERT INTO skupina_domy (dom, uzol, kluc) VALUES (%s,%s,%s)", dom, uzol, kluc)

    def domy(self) -> dict:
        return {r["dom"]: r for r in self.db.riadky("SELECT * FROM skupina_domy")}

    def pocuty(self, dom: str) -> None:
        """Kto mesiac mlčal, mohol naše údaje medzitým zmazať (`_po_vypnuti`), preto ich dostane celé znova."""
        r = self.db.jeden("SELECT naposledy FROM skupina_domy WHERE dom=%s", dom)
        if r and r["naposledy"] and _datum(r["naposledy"]) < self.teraz() - MESIAC_TICHA:
            self.db.zmen("UPDATE skupina_dorucene SET cislo=0 WHERE dom=%s", dom)
        self.db.zmen("UPDATE skupina_domy SET naposledy=%s WHERE dom=%s", self.cas, dom)

    def zije(self, dom: str, za: timedelta = TICHO) -> bool:
        r = self.db.jeden("SELECT naposledy FROM skupina_domy WHERE dom=%s", dom)
        return bool(r and r["naposledy"]) and self.teraz() - _datum(r["naposledy"]) <= za

    def nazov(self, dom: str) -> str:
        if dom == self.ja:
            return self.nastavenie("nazov") or dom
        r = self.db.jeden("SELECT telo FROM skupina_cudzie WHERE dom=%s AND polozka=%s", dom, SLUZOBNA)
        if r and r["telo"]:
            return json.loads(r["telo"])["nazov"]
        par = self.parovanie()
        return par["nazov"] if par and par["dom"] == dom else self.nastavenie("byvale", {}).get(dom, dom)

    def najdi_dom(self, text, medzi) -> str:
        """Číslo domu podľa čísla alebo názvu. Dva domy s rovnakým názvom rozlíši len číslo."""
        zhoda = [d for d in medzi if text == d] or [d for d in medzi if text == self.nazov(d)]
        if len(zhoda) > 1:
            raise ChybaSiete("dom", f"Tak sa volajú viaceré domy. Zadajte číslo domu: {', '.join(zhoda)}.")
        if not zhoda:
            raise ChybaSiete("dom", "Taký dom v skupine nie je. Mená domov ukáže bin/domov skupina stav.")
        return zhoda[0]

    # --- odobratie iného domu ---

    def na_odobratie(self, text) -> str:
        """Číslo domu, o ktorom rozhoduje správca tohto domu, alebo veta, kde a ako to urobiť."""
        s = self._potrebujem_skupinu()
        d = self.najdi_dom(text, s.zlozenie())
        if d == self.ja:
            raise ChybaSiete("dom", "Toto je dom, v ktorom príkaz zadávate. Zo skupiny odíde príkazom bin/domov skupina odid. "
                             "Keď jeho počítač ukradli, odoberte ho z iného domu.")
        rozhoduje = next(x for x in s.zlozenie() if x != d)
        if rozhoduje != self.ja:
            raise ChybaSiete("dom", f"O odobratí domu {self.nazov(d)} rozhoduje správca domu {self.nazov(rozhoduje)}. "
                             f"Spustite tam bin/domov skupina odober {d}.")
        return d

    def _byvale(self) -> None:
        """Názvy domov, ktoré v skupine už nie sú, si pamätá do konca lehoty na výmaz. O odobratom dome raz napíše."""
        zname, lehoty = self.nastavenie("byvale", {}), self._sk.zmazat_do() if self._sk else {}
        nove = {d: zname.get(d) or self.nazov(d)[:80] for d, do in lehoty.items() if do > self.cas and d != self.ja}
        for d in sorted(set(nove) - set(zname)) if self.skupina() else ():
            self._napis_o_odobrati(d, nove[d])
        if nove != zname:
            self.nastav("byvale", nove or None)

    def _novina_od(self) -> str:
        """Čo sa skončilo pred vstupom alebo obnovou tohto domu, už ľudia vedia alebo sa ich netýka. Nepíše sa to znova."""
        return max(self.domacnost().stav.skupina_kedy or "", (self.nastavenie("obnovena") or {}).get("od", ""))

    def _napis_o_odobrati(self, dom, nazov) -> None:
        """Dom, ktorý rozhodol, napíše svojim správcom, ostatné len tým, ktorých on nepozná."""
        l = next((l for l in reversed(self._sk.listiny) if l["domacnost"] == dom), None)
        prvy, osoby = self.skupina().zlozenie()[0], self.domacnost().stav.spravcovia()
        if prvy != self.ja:
            osoby = osoby - self._retaze[prvy].stav.spravcovia()
        if l and l["stav"] == "zrusene" and l["kedy"] >= self._novina_od() and osoby:
            self._vloz_oznam("", secrets.token_hex(16), sorted(osoby), ODOBRATY.format(nazov), True, self.cas,
                             _cas(self.teraz() + OZNAM_PLATI))

    def _po_odchode(self) -> None:
        """Čo dom poslal pred odchodom, sa už nevykoná ani nedoručí. Povel, ktorý mal ísť jemu, na neho nečaká."""
        dnu = set(self.ostatne())
        for r in self.db.riadky("SELECT DISTINCT dom FROM skupina_povely WHERE stav IN ('caka','odoslany','telefon')"):
            if r["dom"] not in dnu:
                self.db.zmen("UPDATE skupina_povely SET stav='odmietnuty', odpoved=%s WHERE smer='dnu' AND dom=%s "
                             "AND stav IN ('caka','telefon')", NIE_JE_DNU, r["dom"])
                self.db.zmen("UPDATE skupina_povely SET stav='vyprsal', odpoved=%s WHERE smer='von' AND dom=%s "
                             "AND stav IN ('caka','odoslany','telefon')",
                             "Ten dom už v skupine nie je, neviem, či povel vykonal.", r["dom"])
        for r in self.db.riadky("SELECT DISTINCT zdroj FROM skupina_oznamy WHERE stav='novy' AND zdroj<>''"):
            if r["zdroj"] not in dnu:
                self.db.zmen("UPDATE skupina_oznamy SET stav='nejde' WHERE stav='novy' AND zdroj=%s", r["zdroj"])

    # --- kľúč skupiny ---

    def kluc_skupiny(self):
        """(značka, kľúč) pre dnešné zloženie skupiny. Kľúč s inou značkou sa už nikdy nepoužije."""
        try:
            ulozeny = self.nastavenie("kluc")
        except Exception as e:
            # Pred prvým nasadením skupiny ešte niet ani tabuľky. Iné chyby databázy musia ostať viditeľné.
            if e.args[:1] == (1146,) or str(e) == "no such table: skupina_nastavenie":
                return None
            raise
        if not ulozeny:
            return None
        s = self.skupina()
        if s is None or ulozeny["znacka"] != s.znacka_kluca():
            return None
        kluc = self._odomkni(ulozeny["kluc"])
        return (ulozeny["znacka"], kluc) if kluc else None

    def obnov_kluc(self) -> None:
        """Po vstupe aj odchode domu vyrobí nový kľúč prvý žijúci dom. Dom, ktorý odišiel, ho nedostane."""
        s = self.skupina()
        if s is None:
            self.nastav("kluc", None)
        elif self._zamok is None:                       # kľúč vyrobí služba skupiny, ktorá naň má tajomstvo
            return
        elif self.kluc_skupiny() is None and s.vyraba_kluc(
                {self.ja, *(d for d in self.ostatne() if self.zije(d))}) == self.ja:
            self._uloz_kluc(s.znacka_kluca(), secrets.token_bytes(32))

    def _uloz_kluc(self, znacka: str, kluc: bytes) -> None:
        self.nastav("kluc", {"znacka": znacka, "kluc": self._zamkni(kluc)})

    @staticmethod
    def odtlacok_kluca(kluc: bytes) -> str:
        return hashlib.sha256(b"redimo-domov-odtlacok-kluca/v1\n" + kluc).hexdigest()

    # --- vlastné údaje ---

    def uloz_vlastne(self, polozka: str, zaznamy: dict, uplne: bool = True) -> int:
        """`zaznamy` sú {kľúč alebo (kľúč, osoba): telo}. Zapíše len zmeny a pri `uplne` aj to, čo zmizlo. Záznam
        s heslom alebo kľúčom neuloží celý, takže nemá čo odísť."""
        p, teraz, zmien = _polozka(polozka), self.cas, 0
        zaznamy = {(k if isinstance(k, tuple) else (k, None)): t for k, t in zaznamy.items()}
        nove = {}
        for (kluc, osoba), telo in list(zaznamy.items())[:p.pocet]:
            dovod = self._prekazka(polozka, p, kluc, telo)
            self._zastavene(f"{polozka}/{kluc}", dovod)
            if dovod is None:
                nove[kluc, osoba or ""] = _json(telo)
        with self.db.transakcia():
            stare = {(r["kluc"], r["osoba"]): r["telo"] for r in self.db.riadky(
                "SELECT kluc, osoba, telo FROM skupina_vlastne WHERE polozka=%s", polozka)}
            if uplne:
                nove.update({k: self._skoncilo(polozka, t) for k, t in stare.items() if t is not None and k not in nove})
            for (kluc, osoba), telo in nove.items():
                if (kluc, osoba) in stare and stare[kluc, osoba] == telo:
                    continue
                self.db.zmen("REPLACE INTO skupina_vlastne (polozka, kluc, osoba, cislo, kedy, zmenene, telo) "
                             "VALUES (%s,%s,%s,%s,%s,%s,%s)", polozka, kluc, osoba, self._dalsie_cislo(),
                             self._povodny_cas(telo, teraz), teraz, telo)
                zmien += 1
        return zmien

    def _skoncilo(self, polozka: str, telo: str):
        """Poplach, ktorý už netrvá, ostáva v zázname s koncom. Iný údaj, ktorý zmizol, sa zmaže všade."""
        if polozka != "poplachy":
            return None
        t = json.loads(telo)
        return telo if t["do"] else _json({**t, "do": self.cas})

    @staticmethod
    def _povodny_cas(telo, teraz: str) -> str:
        t = json.loads(telo) if telo else {}
        return next((t[k] for k in ("od", "kedy") if _CAS(t.get(k))), teraz)

    @staticmethod
    def _prekazka(polozka, p, kluc, telo):
        try:
            if not _r(190)(kluc):
                raise ValueError
            pr._over_tvar(p.tvar, telo, polozka)
            if len(proto.canonical(telo)) > p.velkost:
                return "záznam je priveľký"
        except (ChybaSiete, ValueError):
            return "záznam nemá správny tvar"
        pole = tajne_pole({**telo, "názov záznamu": kluc})
        return f"v poli {pole} je heslo alebo kľúč" if pole else None

    def _zastavene(self, co: str, dovod) -> None:
        stare = self.nastavenie("zastavene", {})
        nove = {k: v for k, v in stare.items() if k != co}
        if dovod and len(nove) < 200:
            nove[co] = dovod
        if nove != stare:
            self.nastav("zastavene", nove)

    # --- kópie z iných domov ---

    def kopie(self, dom: str | None = None, polozka: str | None = None, pre: str | None = None) -> list:
        """Osobné veci vráti len človeku `pre`, ktorému patria."""
        von, domy = [], self.domy()
        for r in self.db.riadky("SELECT * FROM skupina_cudzie WHERE telo IS NOT NULL ORDER BY dom, polozka, kluc"):
            if (dom not in (None, r["dom"]) or polozka not in (None, r["polozka"])
                    or (r["polozka"] in cl.OSOBNE and r["osoba"] != pre)):
                continue
            von.append(Kopia(r["dom"], self.nazov(r["dom"]), r["polozka"], r["kluc"], r["osoba"] or None, r["kedy"],
                             _vek(self.teraz(), r["kedy"] if r["polozka"] in UDALOSTI else
                                  (domy.get(r["dom"]) or {}).get("naposledy") or r["kedy"]), MappingProxyType(json.loads(r["telo"]))))
        return von

    def _smie(self, z: str, do: str, polozka: str, osoba) -> bool:
        s = self.skupina()
        if s is None:
            return False
        if polozka == SLUZOBNA:
            return z != do and {z, do} <= set(s.zlozenie())     # aj starý uzol sa musí dozvedieť, že dom sa odsťahoval
        return s.domy[self.ja].bezi_tu() and s.smie_vymenit(z, do, polozka, osoba or None, self.cas)

    def _prijmi_zaznam(self, dom: str, m: dict) -> None:
        p, osoba = _polozka(m["polozka"]), m["osoba"] or ""
        if p is None or not self._smie(dom, self.ja, m["polozka"], osoba):
            return
        if m["telo"] is not None and self._prekazka(m["polozka"], p, m["kluc"], m["telo"]):
            return
        if p.dni and m["kedy"] < _cas(self.teraz() - timedelta(days=p.dni)):
            return
        kde = (dom, m["polozka"], m["kluc"], osoba)
        stary = self.db.jeden("SELECT cislo, nove FROM skupina_cudzie WHERE dom=%s AND polozka=%s AND kluc=%s "
                              "AND osoba=%s", *kde)
        if stary is None:
            n = self.db.jeden("SELECT COUNT(*) AS n FROM skupina_cudzie WHERE dom=%s AND polozka=%s", *kde[:2])["n"]
            if n >= p.pocet:
                return
        elif stary["cislo"] >= m["cislo"]:
            return
        nove = stary["nove"] if stary else int(m["polozka"] == "poplachy" and m["telo"] is not None and
                                               (m["telo"]["do"] is None or m["telo"]["do"] >= self._novina_od()))
        self.db.zmen("REPLACE INTO skupina_cudzie (dom, polozka, kluc, osoba, cislo, kedy, prijate, nove, telo) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", *kde, m["cislo"], m["kedy"], self.cas, nove,
                     None if m["telo"] is None else _json(m["telo"]))

    def uprac(self) -> None:
        """Zmaže kópie, na ktoré už nie je právo (odchod, vypnutá položka, zrušený súhlas), a staré záznamy. Spoločné
        riešenia ostávajú. Kým sa skupina nedá overiť, nemaže nič."""
        self._nacitaj()
        d = self._retaze.get(self.ja)
        if d is None or (d.stav.skupina and self._sk is None):
            return
        with self.db.transakcia():
            self._byvale()                              # názov je v kópii, ktorú zvyšok zmaže
            self._po_odchode()
            self._po_vypnuti()
            for r in self.db.riadky("SELECT DISTINCT dom, polozka, osoba FROM skupina_cudzie"):
                if r["polozka"] != "riesenia" and not self._smie(r["dom"], self.ja, r["polozka"], r["osoba"]):
                    # Z pamäte bývalého domu ostanú do konca lehoty čísla zmazaných viet, aby ich jeho záloha nevrátila.
                    znacky = r["polozka"] in PAMAT and r["dom"] in self.nastavenie("byvale", {})
                    self.db.zmen("DELETE FROM skupina_cudzie WHERE dom=%s AND polozka=%s AND osoba=%s"
                                 + (" AND telo IS NOT NULL" if znacky else ""), r["dom"], r["polozka"], r["osoba"])
            for r in self.db.riadky("SELECT DISTINCT dom, polozka, osoba FROM skupina_dorucene"):
                if not self._smie(self.ja, r["dom"], r["polozka"], r["osoba"]):
                    self.db.zmen("DELETE FROM skupina_dorucene WHERE dom=%s AND polozka=%s AND osoba=%s",
                                 r["dom"], r["polozka"], r["osoba"])
            for meno, p in POLOZKY.items():
                if p.dni:
                    hranica = _cas(self.teraz() - timedelta(days=p.dni))
                    for t in ("skupina_cudzie", "skupina_vlastne"):
                        self.db.zmen(f"DELETE FROM {t} WHERE polozka=%s AND kedy<%s", meno, hranica)
            self._uprac_zmazane()
            self._uprac_zalohy()
            for t in ("skupina_oznamy", "skupina_povely", "skupina_ziadosti"):
                self.db.zmen(f"DELETE FROM {t} WHERE plati_do<%s", _cas(self.teraz() - timedelta(days=30)))
            self.db.zmen("DELETE FROM skupina_podpisy WHERE id NOT IN (SELECT id FROM skupina_povely WHERE smer='von' "
                         "AND stav='telefon')")

    def _po_vypnuti(self) -> None:
        """Dom s vypnutou sieťou sa nedozvie, kto zo skupiny odišiel. Údaje ostatných preto zmaže v tej istej lehote."""
        od = self.nastavenie("vypnuta_od")
        if od and self.cas >= cl.posun(od, ZABUDNI):
            self.db.zmen("DELETE FROM skupina_cudzie WHERE polozka<>'riesenia'")
            self.db.zmen("DELETE FROM skupina_zalohy WHERE dom<>%s", self.ja or "")

    def _uprac_zmazane(self) -> None:
        """Zmazaný záznam sa zabudne, až keď o ňom vedia všetky domy, ktoré ho mali."""
        for r in self.db.riadky("SELECT polozka, kluc, osoba, cislo FROM skupina_vlastne WHERE telo IS NULL"):
            if not self.db.jeden("SELECT dom FROM skupina_dorucene WHERE polozka=%s AND kluc=%s AND osoba=%s AND cislo<%s",
                                 r["polozka"], r["kluc"], r["osoba"], r["cislo"]):
                self.db.zmen("DELETE FROM skupina_vlastne WHERE polozka=%s AND kluc=%s AND osoba=%s",
                             r["polozka"], r["kluc"], r["osoba"])

    # --- čo treba poslať ---

    def na_odoslanie(self, dom: str):
        """(prednosť, správa, čo zapísať po potvrdení). Všetko sa berie z databázy, reštart preto nič nestratí."""
        yield from self._zaznamy(dom, (SLUZOBNA, "poplachy"), True)
        yield from self._oznamy_von(dom)
        yield from self._povely_von(dom)
        ostatne = [r["polozka"] for r in self.db.riadky("SELECT DISTINCT polozka FROM skupina_vlastne")]
        poradie = sorted(set(ostatne) - {SLUZOBNA, "poplachy"}, key=lambda p: (p not in PREDNOST, p))
        yield from self._zaznamy(dom, poradie, False)
        yield from self._zalohy_von(dom)

    def _zaznamy(self, dom, polozky, prednost):
        for polozka in polozky:
            for r in self.db.riadky("SELECT DISTINCT osoba FROM skupina_vlastne WHERE polozka=%s", polozka):
                if not self._smie(self.ja, dom, polozka, r["osoba"]):
                    continue
                for z in self.db.riadky(
                        "SELECT v.kluc, v.osoba, v.cislo, v.kedy, v.telo FROM skupina_vlastne v LEFT JOIN skupina_dorucene d "
                        "ON d.dom=%s AND d.polozka=v.polozka AND d.kluc=v.kluc AND d.osoba=v.osoba "
                        "WHERE v.polozka=%s AND v.osoba=%s AND ((d.cislo IS NULL AND v.telo IS NOT NULL) OR d.cislo<v.cislo) "
                        "ORDER BY v.cislo LIMIT 500", dom, polozka, r["osoba"]):
                    m = {"t": "zaznam", "polozka": polozka, "kluc": z["kluc"], "osoba": z["osoba"] or None,
                         "cislo": z["cislo"], "kedy": z["kedy"], "telo": json.loads(z["telo"]) if z["telo"] else None}
                    yield prednost, m, lambda z=z, polozka=polozka: self.db.zmen(
                        "REPLACE INTO skupina_dorucene (dom, polozka, kluc, osoba, cislo) VALUES (%s,%s,%s,%s,%s)",
                        dom, polozka, z["kluc"], z["osoba"], z["cislo"])

    def _oznamy_von(self, dom):
        for r in self.db.riadky("SELECT * FROM skupina_oznamy WHERE zdroj='' AND stav='novy' AND u=%s", dom):
            znak = (r["id"], dom, r["u_od"])
            if znak not in self._oznamene:
                yield True, {"t": "oznam", "id": r["id"], "osoby": json.loads(r["osoby"]), "text": r["text"],
                             "naliehave": bool(r["naliehave"]), "kedy": r["kedy"], "plati_do": r["plati_do"]
                             }, lambda znak=znak: self._oznamene.add(znak)
        for r in self.db.riadky("SELECT id, stav FROM skupina_oznamy WHERE zdroj=%s AND stav<>'novy' AND oznamene=0", dom):
            yield True, {"t": "oznam_vysledok", "id": r["id"], "stav": r["stav"]}, lambda r=r: self.db.zmen(
                "UPDATE skupina_oznamy SET oznamene=1 WHERE zdroj=%s AND id=%s", dom, r["id"])

    def _povely_von(self, dom):
        for r in self.db.riadky("SELECT id, povel FROM skupina_povely WHERE smer='von' AND dom=%s AND stav='caka' "
                                "AND plati_do>%s", dom, self.cas):
            yield True, {"t": "povel", "povel": json.loads(r["povel"])}, lambda r=r: self.db.zmen(
                "UPDATE skupina_povely SET stav='odoslany' WHERE smer='von' AND id=%s AND stav='caka'", r["id"])
        for r in self.db.riadky("SELECT p.id, x.podpis FROM skupina_povely p JOIN skupina_podpisy x ON x.id=p.id WHERE p.smer='von' "
                                "AND p.dom=%s AND p.stav='telefon' AND p.oznamene=0 AND p.plati_do>%s", dom, self.cas):
            yield True, {"t": "povel_potvrdenie", "id": r["id"], "odpoved": json.loads(r["podpis"])
                         }, lambda r=r: self.db.zmen("UPDATE skupina_povely SET oznamene=1 WHERE smer='von' AND id=%s "
                                                     "AND stav='telefon'", r["id"])
        for r in self.db.riadky("SELECT id, stav, odpoved FROM skupina_povely WHERE smer='dnu' AND dom=%s AND oznamene=0 "
                                "AND stav IN ('telefon','vykonany','odmietnuty','neuspel','vyprsal')", dom):
            yield True, {"t": "povel_vysledok", "id": r["id"], "stav": r["stav"], "odpoved": r["odpoved"]
                         }, lambda r=r: self.db.zmen("UPDATE skupina_povely SET oznamene=1 WHERE smer='dnu' AND id=%s "
                                                     "AND stav=%s", r["id"], r["stav"])

    def prednost_caka(self) -> bool:
        """Je poplach, oznam, povel alebo odobratie domu, s ktorým sa nemá čakať na pravidelnú výmenu?"""
        if any(self.zije(d) for d in set(self.nastavenie("povedz_zmenu", [])) & set(self.ostatne())):
            return True                                 # kým to dom nevie, berie odobratý počítač ako svoj
        return any(p for d in self.ostatne() for p, _, _ in (next(self.na_odoslanie(d), (False, 0, 0)),))

    # --- prijatie správy ---

    def prijmi_spravu(self, dom: str, obsah: bytes) -> None:
        """Neplatná správa sa zahodí. Chyba databázy nie, správa sa potom pošle znova."""
        try:
            m = proto.nacitaj_prisne(obsah.decode("utf-8"))
            t = m.pop("t")
            pr._over_tvar(TVARY_SPRAV[t], m, "správa skupiny")
        except (ChybaSiete, ValueError, KeyError, TypeError, AttributeError):
            return
        if dom in self.ostatne():
            with self.db.transakcia():
                getattr(self, f"_prijmi_{t}")(dom, m)

    def _prijmi_oznam(self, dom, m) -> None:
        if tajne_pole(m["text"], "text"):
            return
        if self.db.jeden("SELECT id FROM skupina_oznamy WHERE zdroj=%s AND id=%s", dom, m["id"]):
            # Odpoveď sa stratila, alebo to dom skúša znova: doručené sa len pripomenie, nedoručené sa skúsi ešte raz.
            self.db.zmen("UPDATE skupina_oznamy SET oznamene=0, stav=CASE WHEN stav='nejde' THEN 'novy' ELSE stav END "
                         "WHERE zdroj=%s AND id=%s", dom, m["id"])
            return
        self._vloz_oznam(dom, m["id"], m["osoby"], m["text"], m["naliehave"], m["kedy"], m["plati_do"])

    def _vloz_oznam(self, zdroj, id, osoby, text, naliehave, kedy, plati_do) -> None:
        self.db.zmen("INSERT INTO skupina_oznamy (zdroj, id, osoby, text, naliehave, kedy, plati_do, skusene) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s,'[]')", zdroj, id, _json(osoby), text, int(naliehave), kedy, plati_do)

    def _prijmi_oznam_vysledok(self, dom, m) -> None:
        if m["stav"] == "doruceny":
            self.db.zmen("UPDATE skupina_oznamy SET stav='doruceny' WHERE zdroj='' AND id=%s AND stav='novy' AND u=%s",
                         m["id"], dom)
        else:
            self.db.zmen("UPDATE skupina_oznamy SET u=NULL WHERE zdroj='' AND id=%s AND stav='novy' AND u=%s", m["id"], dom)

    def oznam(self, text: str, osoby=None, naliehave: bool = False) -> str:
        """Oznam pre ľudí, predvolene pre správcov tohto domu. Keď sa nedostane von odtiaľto, doručí ho iný dom."""
        if tajne_pole(text, "text"):
            raise ChybaSiete("tajomstvo", "V ozname je heslo alebo kľúč. Odstráňte ho.")
        id = secrets.token_hex(16)
        osoby = sorted(osoby or self.domacnost().stav.spravcovia())
        self._vloz_oznam("", id, osoby, text[:4000], naliehave, self.cas, _cas(self.teraz() + OZNAM_PLATI))
        return id

    # --- povely ---

    def posli_povel(self, dom: str, osoba, odkial: str, sluzba: str, ciel=None, udaje=None) -> str:
        """Žiadosť do iného domu, vráti jej číslo. Stav a odpoveď sú v `povel(id)`."""
        povel = {"id": secrets.token_hex(16), "osoba": osoba, "odkial": odkial, "sluzba": sluzba, "ciel": ciel,
                 "udaje": udaje or {}, "kedy": self.cas}
        pr._over_tvar(_POVEL, povel, "povel")
        if dom not in self.ostatne():
            raise ChybaSiete("dom", "Tento dom v skupine nie je. Pozrite bin/domov skupina stav.")
        if tajne_pole(povel["udaje"]):
            raise ChybaSiete("tajomstvo", "Heslo ani kód sa do iného domu neposiela. Zadajte ho priamo v tom dome.")
        self._vloz_povel("von", dom, povel)
        return povel["id"]

    def _vloz_povel(self, smer, dom, povel) -> None:
        self.db.zmen("INSERT INTO skupina_povely (smer, id, dom, povel, kedy, plati_do) VALUES (%s,%s,%s,%s,%s,%s)",
                     smer, povel["id"], dom, _json(povel), self.cas,
                     _cas(min(_datum(povel["kedy"]), self.teraz()) + POVEL_PLATI))

    def povel(self, id: str, smer: str = "von"):
        return self.db.jeden("SELECT * FROM skupina_povely WHERE smer=%s AND id=%s", smer, id)

    def _prijmi_povel(self, dom, m) -> None:
        if self.povel(m["povel"]["id"], "dnu"):
            self.db.zmen("UPDATE skupina_povely SET oznamene=0 WHERE smer='dnu' AND id=%s AND dom=%s", m["povel"]["id"], dom)
        else:
            self._vloz_povel("dnu", dom, m["povel"])

    def _prijmi_povel_vysledok(self, dom, m) -> None:
        if m["stav"] == "telefon":                      # opakovaná správa nesmie prepísať potvrdenie, ktoré čaká na odoslanie
            self.db.zmen("UPDATE skupina_povely SET stav='telefon', odpoved=%s, plati_do=%s WHERE smer='von' AND id=%s AND dom=%s "
                         "AND stav IN ('caka','odoslany') AND plati_do>%s",                    # neskorá správa povel neoživí
                         m["odpoved"][:400], _cas(self.teraz() + POTVRDENIE_PLATI), m["id"], dom, self.cas)
            return
        self.db.zmen("UPDATE skupina_povely SET stav=%s, odpoved=%s, oznamene=CASE WHEN potvrdil IS NULL THEN oznamene ELSE 1 END "
                     "WHERE smer='von' AND id=%s AND dom=%s AND stav IN ('caka','odoslany','telefon','vyprsal')",
                     m["stav"], m["odpoved"][:400], m["id"], dom)

    def _prijmi_povel_potvrdenie(self, dom, m) -> None:
        """Podpis z telefónu človeka, ktorý povel dal, cez dom, kde je prihlásený. Či sa povel naozaj vykoná, rozhodne `povely()`.
        Podpis, ktorý nesedí, povel nezruší."""
        r = self.povel(m["id"], "dnu")
        if r is None or r["dom"] != dom or r["stav"] != "telefon" or r["plati_do"] <= self.cas:
            return
        povel, s = json.loads(r["povel"]), self.skupina().domy[dom].stav
        k = s.kluce.get(m["odpoved"]["kluc"])
        if (k is None or k.osoba != povel["osoba"] or k.adresa not in (None, s.adresa) or not cl.over_potvrdenie(
                k.verejny, k.adresa, zapis.z_b64url(vyzva_na_povel(self.ja, dom, povel)), m["odpoved"])):
            return
        self.db.zmen("UPDATE skupina_povely SET potvrdil=%s WHERE smer='dnu' AND id=%s AND stav='telefon' AND potvrdil IS NULL",
                     k.osoba, m["id"])

    def stav_povelu(self, id: str, z: str, na: str, odpoved: str = "") -> bool:
        """Prechod len z očakávaného stavu, aby sa povel nevykonal dvakrát."""
        return self.db.zmen("UPDATE skupina_povely SET stav=%s, odpoved=%s, oznamene=0 WHERE smer='dnu' AND id=%s "
                            "AND stav=%s", na, odpoved[:400], id, z) == 1

    def vyzva_povelu(self, id: str, smer: str = "dnu") -> dict:
        """Čo má človek potvrdiť v telefóne pri citlivom poveli. `von` je povel, ktorý odišiel z tohto domu."""
        r = self.povel(id, smer)
        if r is None or r["stav"] != "telefon" or r["plati_do"] <= self.cas:
            raise ChybaSiete("povel", "Tento povel už na potvrdenie nečaká. Zadajte ho znova.")
        povel = json.loads(r["povel"])
        domy = (self.ja, r["dom"]) if smer == "dnu" else (r["dom"], self.ja)
        return {"id": id, "povel": povel, "dom": r["dom"], "vyzva": vyzva_na_povel(*domy, povel),
                "adresa": self.domacnost().stav.adresa}

    def veta_povelu(self, dom: str, p: dict) -> str:
        """Čo sa má stať, presne podľa povelu. Číslo zariadenia je pri mene preto, že dve sa môžu volať rovnako."""
        tabulka, kde = ("skupina_vlastne", ()) if dom == self.ja else ("skupina_cudzie", (dom,))
        r = self.db.jeden(f"SELECT telo FROM {tabulka} WHERE polozka='zariadenia' AND kluc=%s" + (" AND dom=%s" if kde else ""),
                          p["ciel"] or "", *kde)
        co = SLOVAMI.get(p["sluzba"].partition(".")[2], p["sluzba"])
        kto = f"{json.loads(r['telo'])['nazov']} ({p['ciel']})" if r and r["telo"] else p["ciel"] or ""
        udaje = "".join(f", {k} {h}" for k, h in sorted(p["udaje"].items()))
        return f"{self.nazov(dom)}: {co} {kto}{udaje}."

    def povely_na_potvrdenie(self) -> list:
        """Citlivé povely z tohto domu, ktoré iný dom prijal a čaká na telefón človeka, ktorý ich dal."""
        return [{"id": r["id"], "osoba": p["osoba"], "veta": self.veta_povelu(r["dom"], p),
                 "sekund": int((_datum(r["plati_do"]) - self.teraz()).total_seconds())}
                for r in self.db.riadky("SELECT * FROM skupina_povely WHERE smer='von' AND stav='telefon' AND potvrdil IS NULL "
                                        "AND plati_do>%s ORDER BY kedy", self.cas) for p in (json.loads(r["povel"]),)]

    def odosli_potvrdenie(self, id: str, osoba: str, odpoved: dict) -> None:
        """Podpis človeka čaká, kým ho cieľový dom nedostane. Platí na jeden raz."""
        pr._over_tvar(_POTVRDENIE, odpoved, "potvrdenie")
        with self.db.transakcia():
            if self.db.zmen("UPDATE skupina_povely SET potvrdil=%s, oznamene=0 WHERE smer='von' AND id=%s "
                            "AND stav='telefon' AND potvrdil IS NULL AND plati_do>%s", osoba, id, self.cas) != 1:
                raise ChybaSiete("povel", "Tento povel už na potvrdenie nečaká. Zadajte ho znova.")
            self.db.zmen("INSERT INTO skupina_podpisy (id, podpis) VALUES (%s,%s)", id, _json(odpoved))

    def zamietni_povel(self, id: str) -> None:
        self.db.zmen("UPDATE skupina_povely SET stav='odmietnuty', odpoved='V telefóne ste to zamietli. Nič sa nestalo.' "
                     "WHERE smer='von' AND id=%s AND stav='telefon' AND potvrdil IS NULL", id)

    # --- záloha u iných domov ---

    def drzitelia(self) -> list:
        """Dva domy, ktoré nasledujú v kruhu, takže každý drží zálohu dvoch iných. Dlho tichého nahradí ďalší."""
        s = self.skupina()
        if s is None:
            return []
        kruh = sorted(s.zlozenie())
        i = kruh.index(self.ja)
        smu = [d for d in kruh[i + 1:] + kruh[:i] if self._smie(self.ja, d, "zaloha", None)]
        ziju = [d for d in smu if self.zije(d, timedelta(days=1))]
        return list(dict.fromkeys(smu[:DRZITELOV] + ziju[:DRZITELOV]))

    def vloz_zalohu(self, sifra: bytes) -> str:
        """Zašifrovaná záloha tohto domu. Staršia ostane, kým novú nemajú obaja držitelia."""
        id, kedy = hashlib.sha256(sifra).hexdigest(), self.cas
        kuskov = -(-len(sifra) // KUSOK)
        if not 1 <= kuskov <= MAX_KUSKOV:
            raise ChybaSiete("velkost", f"Záloha má {len(sifra) // 2**20} MB, najviac môže mať "
                             f"{MAX_KUSKOV * KUSOK // 2**20} MB. Zmenšite históriu v databáze domácnosti.")
        with self.db.transakcia():
            cele = {r["zaloha"] for r in self.db.riadky(
                "SELECT zaloha FROM skupina_zalohy WHERE dom=%s AND u<>%s AND stav='cela'", self.ja, self.ja)}
            for r in self.db.riadky("SELECT DISTINCT zaloha FROM skupina_zalohy WHERE dom=%s", self.ja):
                if r["zaloha"] not in cele:             # nikto ju ešte nemá celú, nová ju nahradí
                    self.db.zmen("DELETE FROM skupina_zalohy WHERE dom=%s AND zaloha=%s", self.ja, r["zaloha"])
            self._uprac_kusky()
            for i in range(kuskov):
                self._vloz_kusok(id, i, sifra[i * KUSOK:(i + 1) * KUSOK])
            self.db.zmen("REPLACE INTO skupina_zalohy (dom, u, zaloha, kedy, kuskov, hotovo, stav) "
                         "VALUES (%s,%s,%s,%s,%s,%s,'cela')", self.ja, self.ja, id, kedy, kuskov, kuskov)
        self.rozdel_zalohu()
        return id

    def _vloz_kusok(self, id, i, obsah: bytes) -> None:
        self.db.zmen("REPLACE INTO skupina_kusky (zaloha, poradie, odtlacok, obsah) VALUES (%s,%s,%s,%s)",
                     id, i, hashlib.sha256(obsah).hexdigest(), obsah)

    def rozdel_zalohu(self) -> None:
        r = self.db.jeden("SELECT * FROM skupina_zalohy WHERE dom=%s AND u=%s ORDER BY kedy DESC", self.ja, self.ja)
        for d in self.drzitelia() if r else ():
            if not self.db.jeden("SELECT u FROM skupina_zalohy WHERE dom=%s AND u=%s AND zaloha=%s", self.ja, d, r["zaloha"]):
                self.db.zmen("INSERT INTO skupina_zalohy (dom, u, zaloha, kedy, kuskov) VALUES (%s,%s,%s,%s,%s)",
                             self.ja, d, r["zaloha"], r["kedy"], r["kuskov"])

    def _zalohy_von(self, dom):
        for r in self.db.riadky("SELECT zaloha FROM skupina_zalohy WHERE dom=%s AND u=%s AND stav='cela' "
                                "AND overena IS NULL", dom, self.ja):
            yield False, {"t": "drzim", "zaloha": r["zaloha"]}, lambda r=r: self.db.zmen(
                "UPDATE skupina_zalohy SET overena=%s WHERE dom=%s AND u=%s AND zaloha=%s", self.cas, dom, self.ja, r["zaloha"])
        for m in list(self._dokazy.get(dom, ())):
            yield False, {"t": "dokaz", **m}, lambda m=m: self._dokazy[dom].remove(m)
        if not self._smie(self.ja, dom, "zaloha", None):
            return
        for r in self.db.riadky("SELECT * FROM skupina_zalohy WHERE dom=%s AND u=%s ORDER BY kedy DESC LIMIT 1", self.ja, dom):
            yield from self._kusky_von(dom, r)

    def _kusky_von(self, dom, r):
        if r["stav"] == "cela":
            v = self._vyzvy.get(dom)
            if v is None and (r["overena"] or "") < _cas(self.teraz() - VYZVA_ZALOHY):
                v = self._vyzvy[dom] = {"zaloha": r["zaloha"], "poradie": secrets.randbelow(r["kuskov"]),
                                        "sol": proto.b64url(secrets.token_bytes(16)), "poslana": False}
            if v and not v["poslana"]:
                yield False, {"t": "vyzva", **{k: v[k] for k in ("zaloha", "poradie", "sol")}}, lambda: v.update(poslana=True)
            return
        for i in range(r["hotovo"], r["kuskov"]):
            k = self.db.jeden("SELECT obsah FROM skupina_kusky WHERE zaloha=%s AND poradie=%s", r["zaloha"], i)
            if k is None:
                return
            yield False, {"t": "kusok", "zaloha": r["zaloha"], "kedy": r["kedy"], "kuskov": r["kuskov"], "poradie": i,
                          "obsah": base64.b64encode(k["obsah"]).decode("ascii")}, lambda i=i: self.db.zmen(
                "UPDATE skupina_zalohy SET hotovo=%s WHERE dom=%s AND u=%s AND zaloha=%s AND hotovo<%s",
                i + 1, self.ja, dom, r["zaloha"], i + 1)

    def _prijmi_kusok(self, dom, m) -> None:
        if not self._smie(dom, self.ja, "zaloha", None):
            return
        self.prijmi_kusok(dom, self.ja, m["zaloha"], m["kedy"], m["kuskov"], m["poradie"], m["obsah"])

    def prijmi_kusok(self, dom, u, zaloha, kedy, kuskov, poradie, obsah) -> None:
        """Kúsky idú po poradí. Celá záloha sa overí odtlačkom, až potom sa zahodí staršia."""
        kde = (dom, u, zaloha)
        r = self.db.jeden("SELECT * FROM skupina_zalohy WHERE dom=%s AND u=%s AND zaloha=%s", *kde)
        if r is None:
            self.db.zmen("DELETE FROM skupina_zalohy WHERE dom=%s AND u=%s AND stav='prichadza'", dom, u)
            self.db.zmen("INSERT INTO skupina_zalohy (dom, u, zaloha, kedy, kuskov) VALUES (%s,%s,%s,%s,%s)", *kde, kedy, kuskov)
            r = {"stav": "prichadza", "hotovo": 0, "kuskov": kuskov}
        if r["stav"] == "cela":
            if hashlib.sha256(self.sifra_zalohy(zaloha)).hexdigest() == zaloha:     # len potvrdenie sa stratilo
                self.db.zmen("UPDATE skupina_zalohy SET overena=NULL WHERE dom=%s AND u=%s AND zaloha=%s", *kde)
                return
            self.db.zmen("UPDATE skupina_zalohy SET stav='prichadza', hotovo=0 WHERE dom=%s AND u=%s AND zaloha=%s", *kde)
            r = {**r, "hotovo": 0}
        bajty = base64.b64decode(obsah)
        if poradie != r["hotovo"] or kuskov != r["kuskov"]:
            return
        self._vloz_kusok(zaloha, poradie, bajty)
        self.db.zmen("UPDATE skupina_zalohy SET hotovo=%s WHERE dom=%s AND u=%s AND zaloha=%s", poradie + 1, *kde)
        if poradie + 1 == kuskov:
            if hashlib.sha256(self.sifra_zalohy(zaloha)).hexdigest() == zaloha:
                self.db.zmen("UPDATE skupina_zalohy SET stav='cela' WHERE dom=%s AND u=%s AND zaloha=%s", *kde)
                self.db.zmen("DELETE FROM skupina_zalohy WHERE dom=%s AND u=%s AND zaloha<>%s", *kde)
            else:
                self.db.zmen("DELETE FROM skupina_zalohy WHERE dom=%s AND u=%s AND zaloha=%s", *kde)
            self._uprac_kusky()

    def sifra_zalohy(self, zaloha: str) -> bytes:
        return b"".join(bytes(r["obsah"]) for r in self.db.riadky(
            "SELECT obsah FROM skupina_kusky WHERE zaloha=%s ORDER BY poradie", zaloha))

    def _prijmi_drzim(self, dom, m) -> None:
        self.db.zmen("UPDATE skupina_zalohy SET stav='cela', overena=%s WHERE dom=%s AND u=%s AND zaloha=%s",
                     self.cas, self.ja, dom, m["zaloha"])
        cele = self.db.riadky("SELECT kedy FROM skupina_zalohy WHERE dom=%s AND u<>%s AND zaloha=%s AND stav='cela'",
                              self.ja, self.ja, m["zaloha"])
        if cele and len(cele) >= min(DRZITELOV, len(self.drzitelia())):
            nova = cele[0]
            self.db.zmen("DELETE FROM skupina_zalohy WHERE dom=%s AND kedy<%s", self.ja, nova["kedy"])
            self._uprac_kusky()

    def _prijmi_vyzva(self, dom, m) -> None:
        k = self.db.jeden("SELECT k.obsah FROM skupina_kusky k JOIN skupina_zalohy z ON z.zaloha=k.zaloha "
                          "WHERE z.dom=%s AND z.u=%s AND k.zaloha=%s AND k.poradie=%s", dom, self.ja, m["zaloha"], m["poradie"])
        odtlacok = hashlib.sha256(m["sol"].encode("ascii") + bytes(k["obsah"])).hexdigest() if k else None
        self._dokazy.setdefault(dom, []).append({"zaloha": m["zaloha"], "sol": m["sol"], "odtlacok": odtlacok})

    def _prijmi_dokaz(self, dom, m) -> None:
        v = self._vyzvy.get(dom)
        if v is None or (v["zaloha"], v["sol"]) != (m["zaloha"], m["sol"]):
            return
        del self._vyzvy[dom]
        k = self.db.jeden("SELECT obsah FROM skupina_kusky WHERE zaloha=%s AND poradie=%s", v["zaloha"], v["poradie"])
        if k and hashlib.sha256(v["sol"].encode("ascii") + bytes(k["obsah"])).hexdigest() == m["odtlacok"]:
            self.db.zmen("UPDATE skupina_zalohy SET overena=%s WHERE dom=%s AND u=%s AND zaloha=%s",
                         self.cas, self.ja, dom, v["zaloha"])
        else:                           # držiteľ ju stratil alebo poškodil, dostane ju celú znova
            self.db.zmen("UPDATE skupina_zalohy SET stav='prichadza', hotovo=0, overena=NULL WHERE dom=%s AND u=%s "
                         "AND zaloha=%s", self.ja, dom, v["zaloha"])

    def _uprac_kusky(self) -> None:
        self.db.zmen("DELETE FROM skupina_kusky WHERE zaloha NOT IN (SELECT zaloha FROM skupina_zalohy)")

    def _uprac_zalohy(self) -> None:
        """Záloha domu, ktorý odišiel, sa zmaže deň pred koncom lehoty: dovtedy sa ešte môže hodiť jemu."""
        dnu = {self.ja, *self.ostatne()}
        lehoty = self._sk.zmazat_do() if self._sk else {}
        moj_odchod = cl.posun(self.domacnost().stav.skupina_kedy or self.cas, cl.VYMAZ_PO_ODCHODE)
        for r in self.db.riadky("SELECT DISTINCT dom, u FROM skupina_zalohy"):
            cudzia = r["dom"] not in dnu
            do = lehoty.get(r["dom"], moj_odchod if self.skupina() is None else self.cas)
            vypnuta = not cudzia and r["dom"] != self.ja and not self._smie(r["dom"], self.ja, "zaloha", None)
            if (cudzia and self.cas >= cl.posun(do, timedelta(days=-1))) or vypnuta or (r["dom"] == self.ja and r["u"] not in dnu):
                self.db.zmen("DELETE FROM skupina_zalohy WHERE dom=%s AND u=%s", r["dom"], r["u"])
        self._uprac_kusky()

    # --- pozvánka ďalšieho domu a obnova ---

    def vytvor_kod(self, druh: str = "dom", dom: str | None = None) -> dict:
        """Kód je pozvánka, nie kľúč skupiny. Sám nič neotvorí: vstup potvrdí správca na oboch stranách."""
        s = self._potrebujem_skupinu()
        if druh == "dom" and s.zlozenie()[0] != self.ja:
            raise ChybaSiete("dom", f"Ďalší dom pridáva správca domu, ktorý je v skupine najdlhšie: {self.nazov(s.zlozenie()[0])}.")
        if druh == "obnova" and not self.db.jeden("SELECT zaloha FROM skupina_zalohy WHERE dom=%s AND u=%s AND stav='cela'",
                                                  dom, self.ja):
            raise ChybaSiete("zaloha", "Zálohu tohto domu tu nemáme celú. Skúste iný dom skupiny.")
        tajna = _znaky(secrets.token_bytes(8), 8)
        z = zaciatok_kluca(self.kluc)
        self.nastav("pozvanka", {"kluc": self._zamkni(_kluc_kodu(tajna, self.kluc)), "druh": druh, "dom": dom, "pokusov": 0,
                                 "do": _cas(self.teraz() + KOD_PLATI)})
        return {"kod": f"{z}-{tajna[:4]}-{tajna[4:]}", "qr": f"REDIMO:{self.kluc}:{tajna}"}

    def zadaj_kod(self, text: str, druh: str = "dom") -> None:
        """Druhá strana: nájde uzol, ktorý kód vydal, a ozve sa mu pri najbližšej výmene."""
        if druh == "obnova" and self.ja and not self.nastavenie("obnovena"):
            raise ChybaSiete("domacnost", "Na tomto počítači už domácnosť je. Obnova je len pre nový počítač.")
        kluc, zaciatok, tajna = rozober_kod(text)
        kandidati = [kluc] if kluc else [k for k in self.najdi_uzly(zaciatok) if zaciatok_kluca(k) == zaciatok][:8]
        if not kandidati or self.kluc in kandidati:
            raise ChybaSiete("kod", "Dom, ktorý kód vydal, sa v sieti nenašiel. Skontrolujte kód, alebo použite QR.")
        if druh == "dom" and self.domacnost().stav.skupina:
            raise ChybaSiete("skupina", "Tento dom zo skupiny odobrali. Najprv zadajte bin/domov skupina odid, po potvrdení "
                             "si vypýtajte nový kód." if self.odobraty() else "Tento dom už v skupine je. Najprv z nej odíďte.")
        self.nastav("parovanie", {"smer": "zadal", "druh": druh, "do": _cas(self.teraz() + KOD_PLATI), "kto": None, "dom": None,
                                  "nazov": "", "kontrolne": "", "zaloha": None, "uzol": None, "kedy": None, "skupina": None,
                                  "kandidati": {k: self._zamkni(_kluc_kodu(tajna, k)) for k in kandidati}})

    def parovanie(self):
        """Rozrobené spojenie s jedným uzlom. `smer` hovorí, či sme kód zadali, alebo vydali."""
        p = self.nastavenie("parovanie")
        return p if p and p["do"] > self.cas else None

    def _kluc_parovania(self, kto):
        p = self.parovanie()
        return self._odomkni(p["kandidati"][kto]) if p and kto in p["kandidati"] and p["kto"] in (None, kto) else None

    def _moja_vizitka(self, druh, **ine) -> dict:
        s = self.skupina()
        return {"v": 1, "druh": druh, "dom": self.ja or "d_" + "a" * 20, "uzol": self.uzol, "nazov": self.nazov(self.ja)[:80]
                if self.ja else "Nový počítač", "skupina": s.cislo if s else None, "zaloha": None, "kuskov": 0, "kedy": None,
                "kusok": None, "obsah": None, **ine}

    def _spojeny(self, smer, kto, m, kluc: bytes, druh, dom, **ine) -> dict:
        vazba = proto.canonical(sorted((self.kluc, kto)))       # iné číslo, keby sa medzi domy vložil cudzí uzol
        kontrolne = int.from_bytes(hashlib.sha256(b"redimo-domov-kontrola/v1\n" + vazba + kluc).digest()[:4], "big") % 10 ** 6
        p = {"smer": smer, "druh": druh, "do": _cas(self.teraz() + PAROVANIE), "kto": kto, "dom": dom, "uzol": m["uzol"],
             "nazov": m["nazov"], "kontrolne": f"{kontrolne:06d}", "kedy": self.cas, "skupina": m["skupina"],
             "zaloha": m["zaloha"], "kandidati": {kto: self._zamkni(kluc)}, **ine}
        self.nastav("parovanie", p)
        if druh == "dom":
            self._uloz_uzol(dom, m["uzol"], kto)
        elif smer == "zadal" and self.nastavenie("obnovena"):       # obnovený dom zadal nový kód, správca ho potvrdí znova
            self.nastav("obnovena", {"od": p["kedy"], "do": p["do"], "zladena": False})
        return p

    def odpovedz_na_kod(self, kto: str, bajty: bytes):
        """Strana, ktorá kód vydala. Zlý kód aj uzol bez kódu dostanú rovnaké mlčanie."""
        kluc, poz = self._kluc_parovania(kto), None
        if kluc is None:
            poz = self.nastavenie("pozvanka")
            if not poz or poz["do"] <= self.cas:
                return None
            kluc = self._odomkni(poz["kluc"])
        m = self._rozbal_kod(kluc, kto, self.kluc, bajty)
        if m is None:
            if poz:
                poz["pokusov"] += 1
                self.nastav("pozvanka", poz if poz["pokusov"] < KOD_POKUSOV else None)
            return None
        if poz and not self._prijmi_kod(kto, m, kluc, poz):
            return None
        return self._zabal_kod(kluc, self.kluc, kto, self._odpoved_na_kod(m))

    def _prijmi_kod(self, kto, m, kluc, poz) -> bool:
        """Prvý správny pokus kód spotrebuje a spojenie patrí už len tomuto uzlu."""
        if m["druh"] != poz["druh"] or (m["druh"] == "dom" and m["dom"] in (self.ja, *self.ostatne())):
            return False
        with self.db.transakcia():
            self.nastav("pozvanka", None)
            self._spojeny("vydal", kto, m, kluc, poz["druh"], poz["dom"] or m["dom"])
        return True

    def _odpoved_na_kod(self, m) -> dict:
        p = self.parovanie()
        if p["druh"] != "obnova":
            return self._moja_vizitka("dom")
        z = self.db.jeden("SELECT * FROM skupina_zalohy WHERE dom=%s AND u=%s AND stav='cela' ORDER BY kedy DESC", p["dom"], self.ja)
        if z is None:
            return self._moja_vizitka("obnova")
        kusok = m["kusok"]
        k = None if kusok is None else {"obsah": self._zmazane_domu(p["dom"], kusok - z["kuskov"])} if kusok >= z["kuskov"] else \
            self.db.jeden("SELECT obsah FROM skupina_kusky WHERE zaloha=%s AND poradie=%s", z["zaloha"], kusok)
        return self._moja_vizitka("obnova", dom=p["dom"], zaloha=z["zaloha"], kuskov=z["kuskov"], kedy=z["kedy"], kusok=kusok,
                                  obsah=base64.b64encode(k["obsah"]).decode("ascii") if k else None)

    def _zmazane_domu(self, dom, cast: int) -> bytes:
        """Kúsky za koncom zálohy: ktoré vety pamäte ten dom zmazal, len čísla bez textu, od najnovšej. Za posledným je prázdny."""
        casti, velkost = [[]], 2
        for r in self.db.riadky("SELECT polozka, kluc, cislo FROM skupina_cudzie WHERE dom=%s AND telo IS NULL "
                                "AND polozka IN (%s,%s,%s) ORDER BY cislo DESC", dom, *PAMAT):
            x = [r["polozka"], r["kluc"], r["cislo"]]
            n = len(proto.canonical(x)) + 1
            if velkost + n > KUSOK:
                casti.append([])
                velkost = 2
            casti[-1].append(x)
            velkost += n
        return proto.canonical(casti[cast] if cast < len(casti) else [])

    def prijmi_zmazane(self, obsah: str | None, cast: int) -> bool:
        """Uloží sa pred obnovou, použije ho `po_obnove`. Vráti, či treba pýtať ďalší kúsok. Nečitateľný zoznam zálohu nepokazí,
        človek sa však dozvie, že chýba."""
        try:
            x = proto.nacitaj_prisne(base64.b64decode(obsah or "").decode("utf-8"))
        except (ChybaSiete, ValueError):
            return False
        if not proto._zoznam(0, KUSOK, lambda z: isinstance(z, list) and len(z) == 3 and z[0] in PAMAT and _r(190)(z[1])
                             and zapis.CISLO(z[2]))(x):
            return False
        with self.db.transakcia():
            self.nastav("zmazane", (self.nastavenie("zmazane", []) if cast else []) + x)
            self.nastav("zmazane_cele", not x)
        return bool(x) and cast < MAX_KUSKOV

    def vynechaj_zmazane(self) -> int:
        """Čo človek zmazal po zálohe, sa s ňou nevráti. Maže len vetu, ktorú dom v čase zálohy zdieľal a potom prestal."""
        n = 0
        for polozka, kluc, cislo in self.nastavenie("zmazane", []):
            if self.db.jeden("SELECT kluc FROM skupina_vlastne WHERE polozka=%s AND kluc=%s AND telo IS NOT NULL AND cislo<%s",
                             polozka, kluc, cislo):
                druh, _, id = kluc.rpartition("/")
                n += self.db.zmen(f"DELETE FROM {'znalosti' if druh == 'znalost' else 'poznatky'} WHERE id=%s", id)
        return n

    @staticmethod
    def _zabal_kod(kluc, od, komu, m) -> bytes:
        return zasifruj(kluc, proto.canonical(m), ["kod", od, komu])

    @staticmethod
    def _rozbal_kod(kluc, od, komu, bajty):
        jasne = desifruj(kluc, bajty, ["kod", od, komu])
        try:
            m = proto.nacitaj_prisne(jasne.decode("utf-8"))
            pr._over_tvar(_TVAR_KODU, m, "kód")
            return m
        except (ChybaSiete, ValueError, AttributeError):
            return None

    # --- zladenie listín a kľúča skupiny ---

    def dom_uzla(self, kto: str) -> tuple:
        """(dom, či je plným členom) pre sieťový kľúč, (None, False) pre cudzieho."""
        p = self.parovanie()
        r = self.db.jeden("SELECT dom FROM skupina_domy WHERE kluc=%s", kto)
        dom = r["dom"] if r else None
        if dom in self.ostatne():
            return dom, True
        if p and p["kto"] == kto:
            return p["dom"], False
        byvali = {*self.nastavenie("rozlucka", {}), *(self._sk.zmazat_do() if self._sk else ())}
        return (dom, False) if dom in byvali else (None, False)

    def _retaze_pre(self, dom: str, clen: bool, hlavy=None) -> dict:
        """Čo tento dom smie dostať: člen všetko, bývalý len listinu, ktorou skončil, pozývajúci moju reťaz. Počítač, ktorý sa
        obnovuje, len pokračovanie reťazí, ktorých začiatok ukázal, teda zálohu už otvoril."""
        self._nacitaj()
        p, von = self.parovanie(), {}
        if not clen and p and p["dom"] == dom and (p["smer"], p["druh"]) == ("vydal", "obnova"):
            jeho = {dom: self._retaze[dom].listiny} if dom in self._retaze else {}
            jeho |= self._retaze_pre(dom, True) if dom in self.ostatne() else self._koniec_v_skupine(dom)
            return {k: l for k, l in jeho.items() if (h := (hlavy or {}).get(k)) and h[0] <= len(l)
                    and cl.id_listiny(l[h[0] - 1]) == h[1]}
        if clen:
            von = {d: r.listiny for d, r in self._retaze.items()}
            von[self._sk.cislo] = self._sk.listiny
        elif dom in self.nastavenie("rozlucka", {}) or (p and p["dom"] == dom and p["smer"] == "zadal"):
            von = {self.ja: self._retaze[self.ja].listiny} if self.ja in self._retaze else {}
        else:
            von = self._koniec_v_skupine(dom)
        return {k: l for k, l in von.items() if l}

    def _koniec_v_skupine(self, dom: str) -> dict:
        konce = [i for i, l in enumerate(self._sk.listiny) if l["domacnost"] == dom and l["stav"] == "zrusene"] \
            if self._sk and dom in self._sk.zmazat_do() else ()
        return {self._sk.cislo: self._sk.listiny[:konce[-1] + 1]} if konce else {}

    def zladenie(self, dom: str, clen: bool, od_neho=None) -> dict:
        """Správa so stavom reťazí a s tým, čo druhému podľa jeho poslednej správy chýba."""
        moje, retaze, zostava = self._retaze_pre(dom, clen, od_neho and od_neho["hlavy"]), [], MAX_ZLADENIE
        hlavy = {k: [len(l), cl.id_listiny(l[-1])] for k, l in moje.items()}
        if dom in self._retaze:
            hlavy[dom] = [len(self._retaze[dom].listiny), self._retaze[dom].hlava]
        for k, l in moje.items() if od_neho else ():
            n, id = od_neho["hlavy"].get(k, (0, None))
            if (n, id) == tuple(hlavy[k]) or n > len(l):
                continue
            od = n if 0 < n <= len(l) and cl.id_listiny(l[n - 1]) == id else max(0, n - 1)
            davka = []
            for x in l[od:]:
                zostava -= len(proto.canonical(x)) + 10
                if zostava < 0 and (davka or retaze):
                    break
                davka.append(x)
            if davka:
                retaze.append({"retaz": k, "od": od, "listiny": davka})
        suhlasy = [l for l in self._suhlasy() if clen and dom in (l["z"], l["do"])]
        m = {"v": 1, "hlavy": hlavy, "retaze": retaze, "mam_suhlasy": [cl.id_listiny(l) for l in suhlasy],
             "suhlasy": [l for l in suhlasy if od_neho and cl.id_listiny(l) not in od_neho["mam_suhlasy"]][:100],
             "znacka": None, "odtlacok": None, "kluc": None, "uzly": {}}
        return {**m, **self._o_kluci(od_neho)} if clen else m

    def _o_kluci(self, od_neho) -> dict:
        moj, znacka = self.kluc_skupiny(), self._sk.znacka_kluca()
        uzly = {d: [r["uzol"], r["kluc"]] for d, r in self.domy().items() if d in self._sk.zlozenie() and r["kluc"]}
        uzly[self.ja] = [self.uzol, self.kluc]
        von = {"znacka": znacka, "odtlacok": self.odtlacok_kluca(moj[1]) if moj else None, "uzly": uzly}
        if moj and od_neho and od_neho["znacka"] == znacka and (od_neho["odtlacok"] is None
                                                                or von["odtlacok"] < od_neho["odtlacok"]):
            von["kluc"] = proto.b64url(moj[1])
        return von

    def spracuj_zladenie(self, dom: str, clen: bool, kto: str, m: dict) -> None:
        p = self.parovanie()
        spojeny = bool(p and p["kto"] == kto)
        pozvany = spojeny and p["smer"] == "zadal"
        nove = {x["retaz"]: x for x in m["retaze"]}
        for retaz, x in nove.items():
            # Počítač odobratého domu môže mať niekto iný. Jeho listiny by neskôr zavreli cestu novému počítaču.
            if cl.DOMACNOST(retaz) and (clen or pozvany or (spojeny and retaz == dom)):
                self._dopln_retaz(retaz, x)
        for retaz, x in nove.items():
            if cl.SKUPINA(retaz) and (clen or pozvany):
                self._dopln_skupinu(retaz, x)
        for l in m["suhlasy"] if clen else ():
            self._skus_suhlas(dom, l)
        if pozvany and self.ja and self.nezladeny():
            self._over_zladenie(m["hlavy"])
        self._uzavri_parovanie(dom, kto)
        rozlucka = self.nastavenie("rozlucka", {})
        if dom in rozlucka and m["hlavy"].get(self.ja) == [len(self.domacnost().listiny), self.domacnost().hlava]:
            self.nastav("rozlucka", {d: do for d, do in rozlucka.items() if d != dom} or None)
        if nove or m["suhlasy"]:
            self.uprac()
        self.obnov_kluc()
        if clen and dom in self.ostatne():
            nevie = self.nastavenie("povedz_zmenu", [])
            if dom in nevie and m["hlavy"].get(self._sk.cislo) == [len(self._sk.listiny), self._sk.hlava]:
                self.nastav("povedz_zmenu", [d for d in nevie if d != dom] or None)
            self._prijmi_kluc(m)
            self._prijmi_uzly(m["uzly"])

    def _dopln_retaz(self, retaz: str, x: dict) -> None:
        """Každú reťaz si dom overí sám. Vlastnú smie iný dom len predĺžiť, napríklad po obnove zo staršej zálohy."""
        self._nacitaj()
        d = self._retaze.get(retaz)
        try:
            if d is None:
                if x["od"] or len(self._retaze) >= MAX_RETAZI:
                    return
                novy = cl.Domacnost(x["listiny"])
                if novy.cislo != retaz:
                    return
            else:
                novy = d.dobehni(x["listiny"])
        except ChybaSiete:
            return
        if len(novy.listiny) > MAX_LISTIN or (retaz == self.ja and novy.listiny[:len(d.listiny)] != d.listiny):
            return
        self._uloz_retaz(retaz, novy.listiny)

    def _dopln_skupinu(self, cislo: str, x: dict) -> None:
        self._nacitaj()
        ja = self._retaze.get(self.ja)
        if ja is None or not ja.stav.skupina or ja.stav.skupina[0] != cislo:
            return
        listiny = (self._sk.listiny[:x["od"]] if self._sk else []) + x["listiny"]
        nova = self._zlozena(cislo, self._retaze, listiny, [])
        if nova is not None and len(nova.listiny) > len(self._sk.listiny if self._sk else ()):
            self._uloz_retaz(cislo, nova.listiny)

    def _skus_suhlas(self, dom, l) -> None:
        try:
            if dom in (l.get("z"), l.get("do")) and self.ja in (l["z"], l["do"]) and self._sk:
                self._sk.s_suhlasom(l)
                self._uloz_suhlas(l)
        except (ChybaSiete, KeyError):
            pass

    def _prijmi_kluc(self, m) -> None:
        moj, znacka = self.kluc_skupiny(), self.skupina().znacka_kluca()
        if m["kluc"] is None or m["znacka"] != znacka:
            return
        kluc = zapis.z_b64url(m["kluc"])
        if moj is None or self.odtlacok_kluca(kluc) < self.odtlacok_kluca(moj[1]):
            self._uloz_kluc(znacka, kluc)

    def _prijmi_uzly(self, uzly: dict) -> None:
        """Kde beží iný dom skupiny. Rozhoduje jeho podpísaná reťaz a preukaz uzla, ak ho poznáme."""
        domy = self.domy()
        for dom, (uzol, kluc) in uzly.items():
            if dom not in self.ostatne() or uzol != self._retaze[dom].stav.uzol or self.kluc_uzla(uzol) not in (None, kluc):
                continue
            r = domy.get(dom)
            if r is None or not r["kluc"] or r["uzol"] != uzol or (r["kluc"] != kluc and not self.zije(dom)):
                self._uloz_uzol(dom, uzol, kluc)

    def _uzavri_parovanie(self, dom, kto) -> None:
        """Nový dom súhlasil: pripraví potvrdenie pre správcu tu. Pri obnove rozhodne listina o novom počítači."""
        p = self.parovanie()
        if not p or p["kto"] != kto:
            return
        self._nacitaj()
        d = self._retaze.get(dom)
        if p["smer"] == "zadal":
            if self.skupina():
                self.nastav("parovanie", None)
        elif d is None:
            return
        elif p["druh"] == "obnova":
            posledna = next((l for l in reversed(d.listiny) if l.get("druh") == "umiestnenie"), None)
            if posledna and posledna["uzol"] == p["uzol"] and posledna["kedy"] >= p["kedy"]:
                self._uloz_uzol(dom, p["uzol"], kto)
                self.nastav("parovanie", None)
        elif dom in self.ostatne():
            self.nastav("parovanie", None)
        elif self._sk and d.stav.skupina and d.stav.skupina[0] == self._sk.cislo and not any(
                json.loads(r["polia"])["domacnost"] == dom for r in self.db.riadky(
                    "SELECT polia FROM skupina_ziadosti WHERE druh='dom_skupiny' AND plati_do>%s", self.cas)):
            self.navrhni("dom_skupiny", {"domacnost": dom},
                         f"Pridať do skupiny dom {p['nazov']}. Kontrolné číslo musí byť na oboch stranách {p['kontrolne']}.")

    def dokonci_zadanie(self, kto, m, kluc) -> None:
        """Strana, ktorá kód zadala, dostala správnu odpoveď."""
        with self.db.transakcia():
            p = self._spojeny("zadal", kto, m, kluc, m["druh"], m["dom"])
            if m["druh"] == "dom" and m["skupina"]:
                self.navrhni("skupina", {"skupina": m["skupina"]}, f"Vstúpiť do skupiny domu {m['nazov']}. Kontrolné číslo "
                             f"musí byť na oboch stranách {p['kontrolne']}.")


# --- rozhovor pre službu siete ----------------------------------------------------------------------------------------------------

_KLUCOM, _PAROM, _KODOM = b"\x01", b"\x02", b"\x03"


class Spojka(sp.Skupina):
    """Šifrovaný rozhovor kľúčom skupiny. Front je v databáze, preto prežije reštart aj dlhý výpadok."""

    def __init__(self, jadro: Jadro, kluc: bytes, strop):
        self.jadro, self.domy = jadro, {}
        super().__init__(kluc, jadro.kluc, clenovia=lambda: set(self.domy), prijmi=self._prijmi, teraz=jadro.teraz, strop=strop)
        self._idcka, self._po = {}, OrderedDict()

    def _prijmi(self, kto, obsah, poplach):
        self.jadro.prijmi_spravu(self.domy[kto], obsah)

    def _davka(self, komu) -> list:
        davka, spolu, bezne = [], 0, self.strop.smie_bezne(komu)
        for prednost, m, po in self.jadro.na_odoslanie(self.domy[komu]):
            if not prednost and not bezne:
                break
            bajty = proto.canonical(m)
            spolu += len(bajty) * 4 // 3 + 104
            if davka and (spolu > sp.SKUPINA_DAVKA or len(davka) == 1000):
                break
            # Kým sa správa nepotvrdí, má to isté číslo, potom už nové.
            odtlacok = (komu, hashlib.sha256(bajty).digest())
            id = self._idcka.setdefault(odtlacok, secrets.token_hex(16))
            self._po[komu, id] = (odtlacok, po)
            davka.append({"id": id, "poplach": prednost, "obsah": base64.b64encode(bajty).decode("ascii")})
        while len(self._po) > 10000:
            self._idcka.pop(self._po.popitem(last=False)[1][0], None)
        return davka

    def _potvrdene(self, komu, ids):
        with self.jadro.db.transakcia():
            for id in ids:
                odtlacok, po = self._po.pop((komu, id), (None, None))
                if po:
                    self._idcka.pop(odtlacok, None)
                    po()

    def _rozbal(self, od, bajty):
        m = super()._rozbal(od, bajty)
        if m is not None:
            self.jadro.pocuty(self.domy[od])
        return m


class Rozhovor:
    """Objekt pre `Sluzba.pripoj_skupinu`. Prvý bajt hovorí, akým kľúčom je správa: skupiny, dvojice uzlov, alebo kódu."""

    def __init__(self, jadro: Jadro):
        self.jadro, self._spojka, self._odtlacok = jadro, None, None
        self.strop = vy.Strop(jadro.teraz, na_den=sp.SKUPINA_PRENOS)
        self._parove = {}

    def clenovia(self) -> set:
        """Komu volať: domy skupiny, dom, ktorému patrí kód, a domy, ktorým ešte treba oznámiť odchod."""
        j = self.jadro
        domy = j.domy()
        s = {domy[d]["kluc"] for d in (*j.ostatne(), *j.nastavenie("rozlucka", {})) if d in domy and domy[d]["kluc"]}
        if (p := j.parovanie()) and (p["smer"] == "zadal" or p["druh"] == "dom"):
            s |= {p["kto"]} if p["kto"] else set(p["kandidati"])
        return s - {j.kluc}

    def spojka(self):
        """Rozhovor kľúčom, ktorý platí pre dnešné zloženie skupiny; bez neho None."""
        k = self.jadro.kluc_skupiny()
        if k is None:
            self._spojka = self._odtlacok = None
            return None
        if self._odtlacok != k:
            self._spojka, self._odtlacok = Spojka(self.jadro, k[1], self.strop), k
        domy = self.jadro.domy()
        self._spojka.domy = {domy[d]["kluc"]: d for d in self.jadro.ostatne() if d in domy and domy[d]["kluc"]}
        return self._spojka

    # --- zladenie párovým kľúčom ---

    def _parovy(self, kto) -> bytes:
        if kto not in self._parove:
            self._parove[kto] = parovy_kluc(self.jadro.semienko, self.jadro.kluc, kto)
        return self._parove[kto]

    def _zabal(self, kto, m) -> bytes:
        von = _PAROM + zasifruj(self._parovy(kto), proto.canonical(m), ["zladenie", self.jadro.kluc, kto])
        self.strop.zapocitaj(kto, len(von))
        return von

    def _rozbal(self, kto, bajty):
        jasne = desifruj(self._parovy(kto), bajty[1:], ["zladenie", kto, self.jadro.kluc]) if bajty[:1] == _PAROM else None
        try:
            m = proto.nacitaj_prisne(jasne.decode("utf-8"))
            pr._over_tvar(_TVAR_ZLADENIA, m, "zladenie")
            return m
        except (ChybaSiete, ValueError, AttributeError):
            return None

    def _zlad(self, kto):
        """Kým druhej strane alebo mne niečo chýba. Vráti, či sa druhá strana ozvala."""
        j, od_neho, predtym = self.jadro, None, None
        while True:
            dom, clen = j.dom_uzla(kto)
            if dom is None:
                return od_neho is not None
            m = j.zladenie(dom, clen, od_neho)
            stav = [{k: x[k] for k in ("hlavy", "mam_suhlasy", "odtlacok")} for x in (m, od_neho or m)]
            if od_neho is not None and stav == predtym:     # rozišli sme sa a jeden druhého nepresvedčíme
                return True
            predtym = stav
            if od_neho is not None and not (m["retaze"] or m["suhlasy"] or m["kluc"] or od_neho["retaze"]
                                            or od_neho["suhlasy"] or od_neho["kluc"]):
                return True
            od_neho = self._rozbal(kto, (yield self._zabal(kto, m)))
            if od_neho is None:
                return False
            j.pocuty(dom)
            j.spracuj_zladenie(dom, clen, kto, od_neho)

    # --- rozhranie pre službu ---

    def odpovedz(self, kto: str, bajty: bytes):
        j, znak = self.jadro, bytes(bajty[:1])
        if znak == _KODOM:
            von = j.odpovedz_na_kod(kto, bajty[1:])
            return von and _KODOM + von
        dom, clen = j.dom_uzla(kto)
        if dom is None or not self.strop.smie(kto):
            return None
        if znak == _PAROM:
            m = self._rozbal(kto, bajty)
            if m is None:
                return None
            j.pocuty(dom)
            j.spracuj_zladenie(dom, clen, kto, m)
            dom2, clen2 = j.dom_uzla(kto)
            return self._zabal(kto, j.zladenie(dom2 or dom, clen2, m))
        s = self.spojka() if clen and znak == _KLUCOM else None
        von = s and s.odpovedz(kto, bajty[1:])
        return von and _KLUCOM + von

    def rozhovor(self, kto: str):
        """Generátor ako pri výmene siete: kód, potom listiny a kľúč, potom údaje."""
        p = self.jadro.parovanie()
        if p and p["smer"] == "zadal" and kto in p["kandidati"] and (p["kto"] is None or p["druh"] == "obnova"):
            if not (yield from self._zadaj_kod(kto)):
                return vy.Priebeh(dovod="nezmysel")
        if self.jadro.dom_uzla(kto)[0] is not None and not (yield from self._zlad(kto)):
            return vy.Priebeh(dovod="nezmysel")
        s = self.spojka()
        if s is None or kto not in s.domy:
            return vy.Priebeh(zhoda=True)
        kroky, dnu = s.rozhovor(kto), None
        while True:
            try:
                von = kroky.send(dnu)
            except StopIteration as e:
                return e.value
            dnu = yield _KLUCOM + von
            dnu = dnu[1:] if dnu[:1] == _KLUCOM else b""

    def _zadaj_kod(self, kto):
        """Predstaví sa kódom; pri obnove potom sťahuje zálohu od kúska, na ktorom sa minule skončilo."""
        j = self.jadro
        kluc, p = j._kluc_parovania(kto), j.parovanie()
        kusok = self._chyba(p)
        while True:
            posledny = kusok
            m = j._moja_vizitka(p["druh"], kusok=kusok)
            dnu = yield _KODOM + j._zabal_kod(kluc, j.kluc, kto, m)
            o = j._rozbal_kod(kluc, kto, j.kluc, dnu[1:]) if dnu[:1] == _KODOM else None
            if o is None or o["druh"] != p["druh"]:
                return False
            if j.parovanie()["kto"] is None:
                j.dokonci_zadanie(kto, o, kluc)
            if p["druh"] != "obnova" or not o["zaloha"]:
                return True
            if posledny is not None and posledny >= o["kuskov"]:      # záloha je tu celá, toto je zoznam zmazaných viet
                if not j.prijmi_zmazane(o["obsah"], posledny - o["kuskov"]):
                    return True
                kusok = posledny + 1
                continue
            if o["obsah"] is not None:
                with j.db.transakcia():
                    j.prijmi_kusok(o["dom"], o["dom"], o["zaloha"], o["kedy"], o["kuskov"], o["kusok"], o["obsah"])
            kusok = self._chyba(j.parovanie(), o)
            if kusok is None or kusok > o["kuskov"]:
                return True

    def _chyba(self, p, o=None):
        zaloha = o["zaloha"] if o else p["zaloha"]
        if p["druh"] != "obnova" or not zaloha:
            return None
        r = self.jadro.db.jeden("SELECT hotovo, stav, kuskov FROM skupina_zalohy WHERE zaloha=%s", zaloha)
        return 0 if r is None else r["kuskov"] if r["stav"] == "cela" else r["hotovo"]


# --- domáca polovica ------------------------------------------------------------------------------------------------------------------


class Domaca:
    """`zdroje` sú {položka: funkcia bez argumentov}: None = zdroj teraz nevie, {} = nič nie je. `napis(osoby, text)`
    a `povedz(text)` vrátia, či sa správa dostala k ľuďom. `vykonaj(povel)` vráti (ok, veta). `citliva(povel)`
    a `miestnost(entita)` povedia, čo o zariadení vie tento dom. `citlive_z_domu` je súhlas domácnosti s tým, že citlivé
    zariadenie smie ovládať aj človek z iného domu skupiny, keď to potvrdí v telefóne."""

    def __init__(self, jadro: Jadro, *, zdroje, napis, povedz, vykonaj, citliva=lambda p: True, miestnost=lambda e: None,
                 obsluzi=lambda: True, citlive_z_domu=False):
        self.j, self.zdroje, self.napis, self.povedz, self.vykonaj = jadro, zdroje, napis, povedz, vykonaj
        self.citliva, self.miestnost, self.obsluzi, self.citlive_z_domu = citliva, miestnost, obsluzi, citlive_z_domu
        self._zbierane, self._tik, self._od, self._bez, self.chyby = {}, None, None, None, {}

    def tik(self) -> None:
        """Raz za minútu. Chyba jednej časti nezastaví ostatné."""
        self.chyby = {}
        for cast in (self.zber, self.straz, self.poplachy, self.suhrn, self.oznamy, self.povely, self.j.obnov_kluc,
                     self.j.uprac, self.j.rozdel_zalohu):
            try:
                cast()
            except Exception as e:
                self.chyby[cast.__name__] = str(e) if isinstance(e, ChybaSiete) else type(e).__name__

    # --- zber ---

    def zber(self) -> None:
        """Modul, ktorý v dome nie je, nevráti nič a ostatným neprekáža."""
        j, teraz = self.j, self.j.teraz()
        j.uloz_vlastne(SLUZOBNA, {"dom": {"nazov": j.nazov(j.ja)[:80], "udrzba_do": self._udrzba(), "obsluzi": self.obsluzi()}})
        for polozka, zdroj in self.zdroje.items():
            if polozka in self._zbierane and teraz - self._zbierane[polozka] < POLOZKY[polozka].minut * MINUTA:
                continue
            try:
                zaznamy = zdroj()
            except Exception as e:
                self.chyby[polozka] = type(e).__name__
                continue
            if zaznamy is not None:
                j.uloz_vlastne(polozka, zaznamy)
                self._zbierane[polozka] = teraz

    def _udrzba(self):
        do = self.j.nastavenie("udrzba_do")
        return do if do and do > self.j.cas else None

    # --- vzájomná stráž ---

    def straz(self) -> None:
        """Kto dlho mlčí. Keď mlčia všetci naraz, neozval som sa ja, a hlásim len to."""
        j, teraz = self.j, self.j.teraz()
        if self._tik is None or teraz - self._tik > PAUZA:
            self._od = teraz                # po reštarte ani spánku neviem, kto medzitým volal
        self._tik = teraz
        domy, v_udrzbe = j.domy(), self._domy_v_udrzbe()
        ticho = {d: teraz - max(self._od, _datum(domy[d]["naposledy"]) if d in domy and domy[d]["naposledy"] else self._od)
                 for d in j.ostatne()}
        for d in ticho:
            if ticho[d] <= TICHO and j.zije(d) and d in domy and domy[d]["ohlasene"]:
                j.db.zmen("UPDATE skupina_domy SET ohlasene=NULL WHERE dom=%s", d)
                j.oznam(f"Dom {j.nazov(d)} sa znova ozval.", self._spravcovia(d))
        ziju = [d for d in ticho if j.zije(d, CERSTVE)]
        if ticho and not ziju:
            self._bez = teraz
        sledovane = [d for d in ticho if d not in v_udrzbe]
        mlcia = [d for d in sledovane if ticho[d] > TICHO]
        if mlcia and len(mlcia) == len(ticho):
            self._som_sam(mlcia)
            return
        if ziju and j.nastavenie("sam_od"):
            j.nastav("sam_od", None)
        if self._bez and teraz - self._bez <= TICHO:
            return                          # moja sieť sa len teraz vrátila, ostatným treba čas
        for d in mlcia if ziju and self._hlasim_ja(ticho) else ():
            if not (d in domy and domy[d]["ohlasene"]):
                with j.db.transakcia():
                    j.oznam(self._o_tichom(d, domy.get(d)), self._spravcovia(d), naliehave=True)
                    j.db.zmen("UPDATE skupina_domy SET ohlasene=%s WHERE dom=%s", j.cas, d)

    def _som_sam(self, mlcia) -> None:
        j = self.j
        if j.nastavenie("sam_od"):
            return
        if len(mlcia) == 1:
            text = (f"Dom {j.nazov(mlcia[0])} sa neozýva. Skupina má len dva domy, preto neviem, či je chyba tam, alebo "
                    f"v tunajšom internete. Skontrolujte najprv internet tu. {self._posledne(mlcia[0])}")
        else:
            text = ("Neozýva sa mi žiadny iný dom, chyba je preto najskôr u mňa. Skontrolujte internet v tomto dome. "
                    "O ostatných domoch teraz nič neviem.")
        with j.db.transakcia():
            j.nastav("sam_od", j.cas)
            j.oznam(text)

    def _hlasim_ja(self, ticho) -> bool:
        """Jedna správa stačí: hlási prvý žijúci dom v poradí, ktoré poznajú všetky rovnako."""
        return next(d for d in self.j.skupina().zlozenie() if d == self.j.ja or ticho[d] <= TICHO) == self.j.ja

    def _domy_v_udrzbe(self) -> set:
        von = set()
        for k in self.j.kopie(polozka=SLUZOBNA):
            do = k.telo["udrzba_do"]
            if do and min(_datum(do), _datum(k.kedy) + MAX_UDRZBA * MINUTA) + TICHO > self.j.teraz():
                von.add(k.dom)
        return von

    def _spravcovia(self, dom: str) -> list:
        """Správcovia tichého domu, ktorých pozná aspoň jeden žijúci dom. Keď nikto, dozvedia sa to naši."""
        s = self.j.skupina()
        jeho = s.domy[dom].stav.spravcovia()
        dosah = {o for d in s.zlozenie() if d == self.j.ja or self.j.zije(d) for o in s.domy[d].stav.clenovia}
        return sorted(jeho & dosah) or sorted(self.j.domacnost().stav.spravcovia())

    def _o_tichom(self, d: str, r) -> str:
        kedy = f"od {_ukaz_cas(r['naposledy'])}" if r and r["naposledy"] else "a ešte som ho nepočul"
        return f"Dom {self.j.nazov(d)} sa neozýva {kedy}. {self._posledne(d)}"

    def _posledne(self, d: str) -> str:
        """Čo bolo naposledy: poplach, mráz, batérie. Keď to neviem, poviem aj to."""
        poplachy = [k.telo for k in self.j.kopie(d, "poplachy") if not k.telo["do"]]
        stav = next(iter(self.j.kopie(d, "stav")), None)
        trva = ", ".join(f"{t['druh']} ({t['kde']})" for t in poplachy)
        vety = [f"Trval tam poplach: {trva}."] if poplachy else []
        if stav is None:
            return " ".join(vety + ["Jeho posledný stav nepoznám."])
        zima = [f"{t['kde']} {_stupne(t['desatin'])}" for t in stav.telo["teploty"] if t["desatin"] < MRAZ]
        slabe = [f"{b['co']} {b['percent']} %" for b in stav.telo["baterie"] if b["percent"] <= SLABA_BATERIA]
        if not poplachy:
            vety.append("Poplach tam nebol.")
        vety.append(f"Hrozil mráz: {', '.join(zima)}." if zima else "Teploty boli v poriadku." if stav.telo["teploty"]
                    else "Teploty nepoznám.")
        if slabe:
            vety.append(f"Slabé batérie: {', '.join(slabe[:5])}.")
        return " ".join(vety)

    def kto_zastupi(self, dom: str):
        """Ktorý dom má dočasne obslúžiť hlas a rozhovor domu, ktorému nejde `mozog`. None = netreba alebo niet komu."""
        j = self.j
        vie = {k.dom: k.telo["obsluzi"] for k in j.kopie(polozka=SLUZOBNA)}
        vie[j.ja] = self.obsluzi()
        if (dom == j.ja or j.zije(dom)) and vie.get(dom):
            return None
        s = j.skupina()
        return next((d for d in (s.zlozenie() if s else ()) if d != dom and vie.get(d) and (d == j.ja or j.zije(d))), None)

    # --- poplachy z iných domov a oznamy ---

    def poplachy(self) -> None:
        """Poplach z iného domu povie raz. Čerstvý nahlas, starší len napíše, vždy s pôvodným časom."""
        j = self.j
        for r in j.db.riadky("SELECT * FROM skupina_cudzie WHERE nove=1 AND telo IS NOT NULL ORDER BY kedy"):
            t = json.loads(r["telo"])
            text = f"Dom {j.nazov(r['dom'])}: poplach {t['druh']}, {t['kde']}, od {_ukaz_cas(t['od'])}"
            text += f", skončil {_ukaz_cas(t['do'])}." if t["do"] else "."
            cerstvy = not t["do"] and j.teraz() - _datum(t["od"]) < 10 * MINUTA
            napisane = self.napis(sorted(j.domacnost().stav.spravcovia()), text)
            if (cerstvy and self.povedz(text)) or napisane:
                j.db.zmen("UPDATE skupina_cudzie SET nove=0 WHERE dom=%s AND polozka=%s AND kluc=%s AND osoba=%s",
                          r["dom"], r["polozka"], r["kluc"], r["osoba"])

    def oznamy(self) -> None:
        """Najprv doma, potom postupne cez domy, ktoré žijú a človeka poznajú. Kto do dvoch minút nepotvrdí, toho strieda
        ďalší: radšej dvakrát ako vôbec."""
        j, clenovia = self.j, self.j.domacnost().stav.clenovia
        for r in j.db.riadky("SELECT * FROM skupina_oznamy WHERE stav='novy' ORDER BY naliehave DESC, kedy"):
            kde = (r["zdroj"], r["id"])
            if r["plati_do"] <= j.cas:
                self._stav_oznamu("nejde", *kde)
                continue
            osoby = [o for o in json.loads(r["osoby"]) if o in clenovia]
            text = r["text"] if not r["zdroj"] else f"{r['text']} ({j.nazov(r['zdroj'])}, {_ukaz_cas(r['kedy'])})"
            if osoby and self.napis(osoby, text):
                self._stav_oznamu("doruceny", *kde)
            elif r["zdroj"]:
                self._stav_oznamu("nejde", *kde)
            elif not r["u"] or _datum(r["u_od"]) + 2 * MINUTA <= j.teraz():
                self._cez_iny_dom(r)

    def suhrn(self) -> None:
        """Po reštarte ani spánku ešte neviem, kto žije, a súhrn by poslal každý dom."""
        if self._od and self.j.teraz() - self._od > TICHO:
            spol.denny_suhrn(self.j)

    def _stav_oznamu(self, stav, zdroj, id) -> None:
        self.j.db.zmen("UPDATE skupina_oznamy SET stav=%s, oznamene=0 WHERE zdroj=%s AND id=%s AND stav='novy'", stav, zdroj, id)

    def _cez_iny_dom(self, r) -> None:
        j, s, skusene = self.j, self.j.skupina(), json.loads(r["skusene"])
        osoby = set(json.loads(r["osoby"]))
        mozne = [d for d in j.ostatne() if j.zije(d) and osoby & set(s.domy[d].stav.clenovia)]
        zvysok = [d for d in mozne if d not in skusene]
        d = next(iter(zvysok or mozne), None)
        j.db.zmen("UPDATE skupina_oznamy SET u=%s, u_od=%s, skusene=%s WHERE zdroj='' AND id=%s AND stav='novy'", d, j.cas,
                  _json([*(skusene if zvysok else []), *([d] if d else [])]), r["id"])

    # --- povely z iných domov ---

    def povely(self) -> None:
        j = self.j
        for r in j.db.riadky("SELECT * FROM skupina_povely WHERE smer='dnu' AND stav IN ('caka','telefon') ORDER BY kedy"):
            if r["plati_do"] <= j.cas:
                j.stav_povelu(r["id"], r["stav"], "vyprsal", "Povel prišiel neskoro alebo ho nikto nepotvrdil. Nič sa nestalo.")
            elif r["stav"] == "caka":
                self._rozhodni(r["id"], r["dom"], json.loads(r["povel"]))
            elif r["potvrdil"]:
                self._po_potvrdeni(r["id"], r["dom"], json.loads(r["povel"]))
        j.db.zmen("UPDATE skupina_povely SET stav='vyprsal', odpoved='Druhý dom sa neozval, neviem, či povel vykonal.' "
                  "WHERE smer='von' AND stav IN ('caka','odoslany','telefon') AND plati_do<=%s", _cas(j.teraz() - MINUTA))
        j.db.zmen("UPDATE skupina_povely SET stav='neuspel', oznamene=0, odpoved='Vykonanie sa prerušilo, stav nepoznám.' "
                  "WHERE smer='dnu' AND stav='vykonava' AND plati_do<=%s", _cas(j.teraz() - VYKONANIE))
        self._povedz_vysledok()

    def _povedz_vysledok(self) -> None:
        """Kto povel potvrdil v telefóne, dozvie sa, ako dopadol. V `oznamene` je 1 odoslané potvrdenie a 2 povedaný výsledok."""
        j = self.j
        for r in j.db.riadky("SELECT * FROM skupina_povely WHERE smer='von' AND potvrdil IS NOT NULL AND oznamene<2 "
                             "AND stav IN ('vykonany','odmietnuty','neuspel','vyprsal')"):
            veta = f"{j.veta_povelu(r['dom'], json.loads(r['povel']))} {r['odpoved']}"
            if self.napis([r["potvrdil"]], veta) or r["plati_do"] <= _cas(j.teraz() - VYKONANIE):
                j.db.zmen("UPDATE skupina_povely SET oznamene=2 WHERE smer='von' AND id=%s AND stav=%s", r["id"], r["stav"])

    def _rozhodni(self, id, dom, p) -> None:
        j, dovod, citlivy = self.j, self._nesmie(dom, p), False
        if dovod is None and p["odkial"] != "agent":
            citlivy = p["ciel"] is None or PRAVO_OBLASTI[p["ciel"].partition(".")[0]] == "citlive" or self.citliva(p) is not False
            dovod = self._nesmie_citlive(p) if citlivy else None
        if dovod:
            j.stav_povelu(id, "caka", "odmietnuty", dovod)
        elif citlivy:
            with j.db.transakcia():
                if j.stav_povelu(id, "caka", "telefon", "Čaká na potvrdenie v telefóne."):
                    j.db.zmen("UPDATE skupina_povely SET plati_do=%s WHERE smer='dnu' AND id=%s", _cas(j.teraz() + POTVRDENIE_PLATI), id)
        elif j.stav_povelu(id, "caka", "vykonava"):
            self._sprav(id, p)

    def _nesmie_citlive(self, p):
        if not self.citlive_z_domu:
            return CITLIVE_VYPNUTE
        return None if self._smie_potvrdit(p["osoba"], p) else "Na citlivé zariadenie v tomto dome nemáte právo."

    def _po_potvrdeni(self, id, dom, p) -> None:
        """Potvrdenie prišlo cez dom, v ktorom je človek prihlásený. Práva sa posúdia znova, medzitým sa mohli zmeniť."""
        j = self.j
        if dovod := self._nesmie(dom, p) or self._nesmie_citlive(p):
            j.stav_povelu(id, "telefon", "odmietnuty", dovod)
        elif j.stav_povelu(id, "telefon", "vykonava"):
            self._sprav(id, p)
            j.oznam(f"{j.veta_povelu(j.ja, p)} Povel prišiel z domu {j.nazov(dom)} a človek ho potvrdil v telefóne. "
                    f"{j.povel(id, 'dnu')['odpoved']}")

    def _sprav(self, id, p) -> None:
        try:
            ok, veta = self.vykonaj(p)
        except Exception as e:
            ok, veta = False, f"Zariadenie povel neprijalo ({type(e).__name__})."
        self.j.stav_povelu(id, "vykonava", "vykonany" if ok else "neuspel", veta)

    def _nesmie(self, dom, p):
        """Dôvod odmietnutia, alebo None. Rozhodujú práva tohto domu, nie to, čo o človeku tvrdí odosielateľ."""
        if dom not in self.j.ostatne():
            return NIE_JE_DNU
        if p["odkial"] == "agent":
            return None if p["sluzba"] in AGENT_SMIE else "Agent iného domu smie len opravy a aktualizácie modulov."
        if p["osoba"] is None:
            return "Neviem, kto o to žiada. Potvrďte to v telefóne toho, kto v dome býva."
        if self.j.skupina().domy[dom].stav.uloha(p["osoba"], self.j.cas) is None:
            return "Tento človek nie je členom domu, z ktorého povel prišiel."
        oblast = p["sluzba"].partition(".")[0]
        if p["ciel"] is None or p["ciel"].partition(".")[0] != oblast or oblast not in PRAVO_OBLASTI:
            return "Toto sa z iného domu ovládať nedá."
        pravo = PRAVO_OBLASTI[oblast]
        if not self.j.domacnost().smie(p["osoba"], pravo, self.miestnost(p["ciel"]), self.j.cas):
            return "Na toto v tomto dome nemáte právo."
        return None if self._jeho_dom(dom, p["osoba"]) else BEZ_MOJ_DOM

    def _jeho_dom(self, dom, osoba) -> bool:
        """Človek v oboch domoch vlastným kľúčom potvrdil, že aj druhý je jeho (`moj_dom`). Súhlas z domu odosielateľa by vedel
        podpísať aj jeho správca kľúčom, ktorý človeku sám vydal. Súhlas z tohto domu nie."""
        s, ja = self.j.skupina(), self.j.ja
        return (all(osoba in s.domy[d].stav.clenovia for d in (dom, ja))
                and s._suhlasi(osoba, dom, ja) and s._suhlasi(osoba, ja, dom))

    def _smie_potvrdit(self, osoba, p) -> bool:
        return self.j.domacnost().smie(osoba, "citlive", self.miestnost(p["ciel"]), self.j.cas)

    def potvrd_povel(self, id: str, odpoved: dict) -> bool:
        """Potvrdenie z telefónu člena tohto domu, ktorý má na citlivé veci právo. Platí na jeden raz."""
        j = self.j
        v, d = j.vyzva_povelu(id), j.domacnost()
        pr._over_tvar(_POTVRDENIE, odpoved, "potvrdenie")
        osoba, kluc = d.kto_je(odpoved["kluc"], j.cas), d.stav.kluce.get(odpoved["kluc"])
        if osoba is None or not cl.over_potvrdenie(kluc.verejny, kluc.adresa, zapis.z_b64url(v["vyzva"]), odpoved):
            raise ChybaSiete("podpis", "Potvrdenie k tomuto povelu nepatrí. Otvorte ho v telefóne znova.")
        if not self._smie_potvrdit(osoba, v["povel"]) or self._nesmie(v["dom"], v["povel"]) or not self.citlive_z_domu:
            raise ChybaSiete("pravo", "Na toto zariadenie nemáte právo. Požiadajte správcu domu.")
        if not j.stav_povelu(id, "telefon", "vykonava"):
            raise ChybaSiete("povel", "Tento povel už na potvrdenie nečaká. Zadajte ho znova.")
        j.db.zmen("UPDATE skupina_povely SET potvrdil=%s WHERE smer='dnu' AND id=%s", osoba, id)
        self._sprav(id, v["povel"])
        return True


def _ukaz_cas(cas: str) -> str:
    """Miestny čas pre človeka."""
    return _datum(cas).astimezone().strftime("%d. %m. %H:%M")


def _stupne(desatin: int) -> str:
    return f"{desatin / 10:.1f} °C".replace(".", ",")


# --- zdroje údajov -----------------------------------------------------------------------------------------------------------------------

_DRUHY_POPLACHU = {"voda": "voda", "dym": "dym", "plyn": "plyn", "co": "oxid uhoľnatý"}
_NEVIEM = ("unavailable", "unknown", None, "")
BUDIK = "input_select.redimo_domov_budik_opakovanie_"
DOPLNKY = "/opt/kardea/doplnky"


def _cislo_alebo_nic(x, najviac=1e6):
    try:
        x = float(x)
        return x if abs(x) < najviac else None
    except (TypeError, ValueError):
        return None


def _riadok(x, najviac: int, inak: str = "bez názvu") -> str:
    """Text cudzej strany na jeden riadok bez riadiacich znakov."""
    x = " ".join(zapis._ZAKAZANE_ZNAKY.sub(" ", str(x if x is not None else "")).split())
    return x[:najviac].strip() or inak


def z_ha(stavy: list, profil, osoby: dict) -> dict:
    """Položky zo stavov Home Assistanta (odpoveď `get_states`). Chýbajúci snímač alebo modul nič nepridá."""
    st = {s["entity_id"]: s for s in stavy}
    von = {"merania": {}, "spotreba": {}, "automatizacie": {}, "zariadenia": {}, "pritomnost": {}, "verzie": {}}
    stav = {"teploty": [], "otvorene": [], "baterie": [], "nedostupnych": 0}
    roly = {e: r for r in profil.roly for e in profil.roly_zoznam(r)}
    telefony = set(profil.roly_zoznam("telefon.bateria"))
    for eid, s in sorted(st.items()):
        if eid in telefony:
            continue
        a, h, oblast = s.get("attributes") or {}, s.get("state"), eid.partition(".")[0]
        nazov, trieda, jednotka = _riadok(a.get("friendly_name"), 80, eid[:80]), a.get("device_class"), a.get("unit_of_measurement")
        stav["nedostupnych"] += h == "unavailable"
        if oblast in ("light", "switch", "cover", "climate", "lock", "media_player", "binary_sensor", "camera", "valve"):
            von["zariadenia"][eid] = {"nazov": nazov, "druh": oblast, "rola": roly.get(eid), "dostupne": h != "unavailable"}
        if oblast == "automation":
            von["automatizacie"][eid] = {"nazov": nazov, "aktivna": h == "on"}
        cislo = _cislo_alebo_nic(h) if oblast == "sensor" else None
        if cislo is not None:
            if trieda == "battery" and 0 <= cislo <= 100:
                stav["baterie"].append({"co": nazov, "percent": int(cislo)})
            elif trieda == "temperature" and jednotka == "°C" and -100 <= cislo <= 200:
                stav["teploty"].append({"kde": nazov, "desatin": round(cislo * 10)})
            kam = "spotreba" if trieda in ("energy", "gas", "water") else "merania" if trieda else None
            if kam:
                von[kam][eid] = {"nazov": nazov, "hodnota": _riadok(h, 40), "jednotka": jednotka and _riadok(jednotka, 16)}
        elif oblast == "binary_sensor" and trieda in ("door", "window", "garage_door", "opening") and h == "on":
            stav["otvorene"].append(nazov)
        elif oblast == "update" and a.get("installed_version"):
            von["verzie"][eid] = {"verzia": _riadok(a["installed_version"], 80)}
    stav["baterie"] = sorted(stav["baterie"], key=lambda b: b["percent"])[:200]
    stav["teploty"] = sorted(stav["teploty"], key=lambda t: t["desatin"])[:60]
    von["stav"] = {"dom": {**stav, "otvorene": stav["otvorene"][:100]}}
    von["poplachy"] = _poplachy_z_ha(st.get("sensor.redimo_domov_dohlad")) if profil.modul("dohlad") else None
    von["budiky"] = _budiky_z_ha(st, profil, osoby) if profil.modul("budik") else {}
    for o in profil.osoby:
        s = st.get(o.pritomnost) if o.pritomnost else None
        if s and osoby.get(o.id) and s.get("state") not in _NEVIEM:
            von["pritomnost"][osoby[o.id], osoby[o.id]] = {
                "doma": s["state"] == "home", "od": None,
                "miesto": None if s["state"] in ("home", "not_home") else _riadok(s["state"], 80)}
    return von


def _poplachy_z_ha(dohlad):
    if not dohlad or not isinstance((dohlad.get("attributes") or {}).get("poplachy"), dict):
        return None                     # dohľad ešte nebeží: neviem nie je to isté ako pokoj
    von = {}
    for snimac, p in dohlad["attributes"]["poplachy"].items():
        od = _cislo_alebo_nic(p.get("od"), 1e11) if isinstance(p, dict) else None
        if od is None:
            continue
        cas = _cas(datetime.fromtimestamp(int(od), timezone.utc))
        von[f"{snimac[:150]}/{int(od)}"] = {"druh": _DRUHY_POPLACHU.get(p.get("druh"), _riadok(p.get("druh"), 40, "neznámy")),
                                            "kde": _riadok(p.get("kde"), 80, "neznáme miesto"), "od": cas, "do": None}
    return von


def _budiky_z_ha(st: dict, profil, osoby: dict):
    """Budík patrí izbe, ale do iného domu ide ako osobná vec. Preto len vtedy, keď je jasné, čí je: má pri sebe meno, izba
    nesie meno jedného človeka, alebo v dome býva jediný. Ostatné ostanú doma."""
    von, izby = {}, [e.removeprefix(BUDIK) for e in st if e.startswith(BUDIK)]
    for izba in izby:
        opakovanie = st[BUDIK + izba].get("state")
        cas = (st.get(f"input_datetime.redimo_domov_budik_cas_{izba}") or {}).get("state")
        m = profil.miestnost(re.sub(r"_(druhy|treti)$", "", izba))
        pre = (st.get(f"input_text.redimo_domov_budik_pre_{izba}") or {}).get("state") or ""
        kto = {o.id for o in profil.osoby if o.oslovenie == pre} if pre not in ("", *_NEVIEM) else (
            (_o_kom(m.nazov, profil) if m else None) or {o.id for o in profil.osoby})
        if len(kto) == 1 and osoby.get(*kto) and not {cas, opakovanie} & set(_NEVIEM):
            von[izba, osoby[next(iter(kto))]] = {"cas": _riadok(cas, 5), "aktivny": opakovanie != "vypnutý",
                                                 "popis": _riadok(f"{m.kde if m else izba}, {opakovanie}", 200)}
    return von if izby else None        # modul sa v Home Assistante ešte len načítava


def _o_kom(text: str, profil) -> set:
    """O ktorých členoch domácnosti text hovorí. Radšej o jedného viac: taký údaj ostane doma."""
    slova = {unicodedata.normalize("NFC", s).lower() for s in re.findall(r"\w+", text)}
    von = set()
    for o in profil.osoby:
        for meno in {o.meno, o.oslovenie, o.id} - {None, ""}:
            koren = unicodedata.normalize("NFC", meno).lower().split()[0]
            koren = koren[:-1] if len(koren) > 3 and koren[-1] in "aáeiouy" else koren
            if any(s.startswith(koren) and len(s) <= len(koren) + 3 for s in slova):
                von.add(o.id)
    return von


def z_databazy(db, profil, osoby: dict) -> dict:
    """Pamäť domu a poučenia. O jednom človeku ide ako osobná vec, o viacerých alebo bez čísla človeka ostáva doma."""
    pamat, o_cloveku, poucenia = {}, {}, {}
    if profil.modul("pamat"):
        for r in db.riadky("SELECT id, kluc, hodnota, kategoria FROM znalosti ORDER BY id"):
            text = f"{r['kluc']}: {r['hodnota']}"[:8000]
            kto = _o_kom(text, profil)
            if not kto:
                pamat[f"znalost/{r['id']}"] = {"text": text, "kategoria": r["kategoria"] and _riadok(r["kategoria"], 60)}
            elif len(kto) == 1 and osoby.get(*kto):
                o_cloveku[f"znalost/{r['id']}", osoby[next(iter(kto))]] = {"text": text}
        for r in db.riadky("SELECT id, osoba, potreba, sprav, nerob FROM poznatky WHERE stav='plati' ORDER BY id"):
            telo = {"potreba": r["potreba"] or None, "sprav": r["sprav"], "nerob": r["nerob"] or None}
            kto = _o_kom(" ".join(filter(None, telo.values())), profil) | {o.id for o in profil.osoby if o.id == r["osoba"]}
            if not kto:
                poucenia[r["id"]] = telo
            elif len(kto) == 1 and osoby.get(*kto):
                o_cloveku[f"poznatok/{r['id']}", osoby[next(iter(kto))]] = {"text": "\n".join(filter(None, telo.values()))}
    poruchy = {}
    for r in db.riadky("SELECT id, human_summary, status, l1_notes, created_at FROM incidents ORDER BY id DESC LIMIT 500"):
        poruchy[str(r["id"])] = {"popis": r["human_summary"][:2000] or "bez popisu", "stav": r["status"],
                                 "od": _cas_databazy(r["created_at"]), "riesenie": (r["l1_notes"] or "")[:4000] or None}
    kamery = {str(r["id"]): {"kamera": _riadok(r["entity_id"], 80, "kamera"), "co": _riadok(r["popis"], 200, "pohyb"),
                             "kedy": _cas_databazy(r["cas"])} for r in db.riadky(
        "SELECT id, cas, entity_id, popis FROM udalosti WHERE typ LIKE 'kamera%%' ORDER BY id DESC LIMIT 500")
    } if profil.modul("kamery") else None
    return {"pamat": pamat if profil.modul("pamat") else None, "poucenia": poucenia if profil.modul("pamat") else None,
            "o_cloveku": o_cloveku if profil.modul("pamat") else None, "poruchy": poruchy, "kamery_udalosti": kamery}


def _cas_databazy(x) -> str:
    """Databáza má miestny čas stroja."""
    return _cas(x if isinstance(x, datetime) else datetime.fromisoformat(str(x)))


RUTINNE = ("budik", "rano_vecer", "odchod", "kurenie", "zavlaha")


def z_profilu(profil, osoby: dict) -> dict:
    """Nastavenia modulov, rutiny a oslovenie. Položka s heslom sa zastaví celá až pri uložení."""
    udaje = {m: json.dumps(dict(profil.udaje(m)), ensure_ascii=False, sort_keys=True, default=_obycajne) for m in profil.moduly}
    return {"zariadenia": {e: {"nazov": e, "druh": e.partition(".")[0], "rola": r, "dostupne": None}
                           for r in profil.roly if r not in ("telefon.bateria", "kalendar.osobne")
                           for e in profil.roly_zoznam(r)},
            "nastavenia": {m: {"zapnute": profil.modul(m), "udaje": udaje[m]} for m in profil.moduly},
            "rutiny": {m: {"nazov": m, "popis": None if udaje[m] == "{}" else udaje[m][:12000], "aktivna": profil.modul(m)}
                       for m in RUTINNE if m in profil.moduly},
            "oslovenie": {(osoby[o.id], osoby[o.id]): {"oslovenie": _riadok(o.oslovenie or o.meno, 80)}
                          for o in profil.osoby if osoby.get(o.id)}}


def z_doplnkov(priecinok=DOPLNKY) -> dict:
    """Vlastné riešenia domu. Doplnok má rovnaký tvar ako modul: priečinok s modul.json a návodom (docs/MODULY.md). Úprava
    modulu vydania vlastné riešenie nie je, ostatným domom ju ponúka spolupraca.py."""
    from kardea_domacnost import zaklad_upravy
    von = {}
    for cesta in sorted(Path(priecinok).glob("*/modul.json")):
        if zaklad_upravy(cesta.parent):
            continue
        try:
            m = json.loads(cesta.read_text(encoding="utf-8"))
            navod = (cesta.parent / "NAVOD.md").read_text(encoding="utf-8")
            von[_riadok(cesta.parent.name, 190)] = {
                "nazov": _riadok(m["nazov"], 160), "modul": m["id"] if proto.MODUL(m["id"]) else None,
                "text": f"{m['popis']}\n\n{navod}"[:8000]}
        except (OSError, ValueError, KeyError, TypeError):
            continue                    # rozrobený doplnok sa ponúkne, až keď je celý
    return von


def _obycajne(x):
    return dict(x) if isinstance(x, MappingProxyType) else list(x)


def stav_zaloh(j: Jadro) -> dict:
    r = j.db.riadky("SELECT u, kedy, stav FROM skupina_zalohy WHERE dom=%s AND u<>%s", j.ja, j.ja)
    cele = [x for x in r if x["stav"] == "cela"]
    potreba = min(DRZITELOV, len(j.ostatne()))
    popis = f"Celú zálohu drží {len(cele)} z {DRZITELOV} potrebných domov."
    if len(j.ostatne()) < DRZITELOV:
        popis += " Skupina má na dve kópie primálo domov."
    return {"skupina": {"kedy": max((x["kedy"] for x in cele), default=None), "ok": len(cele) >= max(1, potreba), "popis": popis}}


def osobny_program(j, profil, osoby, nacitaj):
    """Do skupiny sa číta len kalendár vlastníka s oboma potvrdeniami."""
    if not profil.suhlas("osobny_kalendar") or not nacitaj:
        return {}
    from zoneinfo import ZoneInfo
    pasmo = ZoneInfo(profil.casove_pasmo)
    von = {}
    for r in j.db.riadky("SELECT osoba,profil,entita FROM skupina_kalendar LIMIT 100"):
        kto, e = r["osoba"], r["entita"]
        o = profil.osoba(r["profil"])
        if not o or o.kalendar != e or osoby.get(o.id) != kto or not any(
                j._smie(j.ja, dom, "kalendar", kto) for dom in j.ostatne()):
            continue
        for u in nacitaj(e)[:100]:
            try:
                od, do = (datetime.fromisoformat(u[k]) for k in ("start", "end"))
                od, do = (_cas(t if t.tzinfo else t.replace(tzinfo=pasmo)) for t in (od, do))
            except (TypeError, KeyError, ValueError):
                continue
            nazov = _riadok(u.get("summary"), 300)
            kluc = hashlib.sha256(_json([od, do, nazov]).encode()).hexdigest()
            von[kluc, kto] = {"od": od, "do": do, "nazov": nazov}
    return von


def zdroje_domu(j: Jadro, profil, stavy, verzia: str, kalendar=None) -> dict:
    """`stavy()` prečíta Home Assistant, pri výpadku vyhodí výnimku a posledné údaje ostanú. Za tik sa číta raz."""
    pamatane = {}

    def raz(meno, funkcia):
        def citaj():
            if pamatane.get(meno, (None,))[0] != j.cas[:16]:
                try:
                    pamatane[meno] = (j.cas[:16], funkcia(), None)
                except Exception as e:      # ostatné položky na ten istý výpadok už nečakajú
                    pamatane[meno] = (j.cas[:16], None, e)
            if pamatane[meno][2]:
                raise pamatane[meno][2]
            return pamatane[meno][1]
        return citaj

    def osoby():
        return j.nastavenie("osoby", {})
    ha, db, pf = (raz("ha", lambda: z_ha(stavy(), profil, osoby())), raz("db", lambda: z_databazy(j.db, profil, osoby())),
                  raz("profil", lambda: z_profilu(profil, osoby())))
    z = {p: lambda p=p: ha()[p] for p in ("stav", "poplachy", "pritomnost", "merania", "spotreba", "automatizacie", "budiky")}
    z.update({p: lambda p=p: db()[p] for p in ("pamat", "poucenia", "o_cloveku", "poruchy", "kamery_udalosti")})
    z.update({p: lambda p=p: pf()[p] for p in ("nastavenia", "rutiny", "oslovenie")})
    z["zariadenia"] = lambda: {**pf()["zariadenia"], **ha()["zariadenia"]}
    z["verzie"] = lambda: {**ha()["verzie"], "redimo_domov": {"verzia": verzia}}
    z["stav_zaloh"] = lambda: stav_zaloh(j)
    z["kalendar"] = lambda: osobny_program(j, profil, osoby(), kalendar)
    z["riesenia"] = z_doplnkov
    return z


def citliva_podla_profilu(profil):
    """Čo nepoznáme, berieme ako citlivé."""
    def citliva(p) -> bool:
        druh = profil.urcene_zariadenia().get(p["ciel"])
        return druh != "bezne" if druh else p["ciel"].partition(".")[0] not in ("light", "media_player", "fan", "vacuum")
    return citliva


# --- záloha ------------------------------------------------------------------------------------------------------------------------------------


STARY_KOD = "KARDEA_STARY_OBNOVOVACI_KOD"       # do trezora nového počítača ho vloží človek, po obnove sa odoberie


def _kluc_zalohy(kluc_trezora: bytes) -> bytes:
    return _hkdf(kluc_trezora, "redimo-domov-zaloha-skupiny/v1")


def zamkni_zalohu(kluc_trezora: bytes, dom: str, archiv: bytes) -> bytes:
    """Zašifruje a hneď skúsi prečítať. Záloha, ktorá sa nedá otvoriť, nesmie nahradiť staršiu dobrú."""
    sifra = zasifruj(_kluc_zalohy(kluc_trezora), archiv, ["zaloha", dom])
    if desifruj(_kluc_zalohy(kluc_trezora), sifra, ["zaloha", dom]) != archiv:
        raise ChybaSiete("zaloha", "Záloha sa po zašifrovaní nedá prečítať. Neodišla, stará ostáva.")
    return sifra


def odomkni_zalohu(kluc_trezora: bytes, dom: str, sifra: bytes) -> bytes:
    archiv = desifruj(_kluc_zalohy(kluc_trezora), sifra, ["zaloha", dom])
    if archiv is None:
        raise ChybaSiete("zaloha", "Zálohu sa týmto kľúčom nepodarilo otvoriť. Otvorí ju len papierový obnovovací kód "
                         f"trezora starého počítača. V konzole stroja mozog zadajte domov-trezor vloz {STARY_KOD} a prepíšte ho.")
    return archiv


def over_archiv(archiv: bytes) -> list:
    """Mená súborov v zálohe. Prečíta ju celú a odmietne cestu, ktorá by zapisovala mimo cieľa."""
    import io
    import tarfile
    try:
        with tarfile.open(fileobj=io.BytesIO(archiv), mode="r:gz") as t:
            mena = []
            for c in t:
                casti = c.name.split("/")
                if c.name.startswith("/") or ".." in casti or not (c.isfile() or c.isdir()):
                    raise ChybaSiete("zaloha", "Záloha obsahuje nedovolenú cestu, nič sa neobnovilo.")
                if c.isfile():
                    f = t.extractfile(c)
                    while f.read(1 << 20):
                        pass
                    mena.append(c.name.removeprefix("./"))
    except (tarfile.TarError, OSError, EOFError):
        raise ChybaSiete("zaloha", "Záloha sa nedá prečítať, nič sa neobnovilo.") from None
    if "databaza.sql" not in mena:
        raise ChybaSiete("zaloha", "V zálohe chýba databáza domácnosti.")
    return mena


# --- stav pre človeka -----------------------------------------------------------------------------------------------------------------------------


def vety_stavu(j: Jadro, dom: str | None = None) -> list:
    """Bez domu prehľad skupiny, s domom jeho posledný známy stav a vek každého údaja."""
    s = j.skupina()
    if j.odobraty():
        return ["Tento dom správca zo skupiny odobral. Keď ho chcete vrátiť, zadajte tu bin/domov skupina odid a potom ho pridajte "
                "ako nový dom.", *_cakajuce(j)]
    if s is None:
        return _cakajuce(j) or [
            "Tento dom nie je v domácej skupine a jej služba je vypnutá; skupinu založí bin/domov skupina zaloz, do existujúcej "
            "ho pridá bin/domov skupina pridaj --kod."]
    if dom is None:
        od = j.nastavenie("vypnuta_od")
        v = [f"Sieť domácností je vypnutá od {_ukaz_cas(od)}, s ostatnými domami sa nič nevymieňa. Ich údaje sa tu "
             f"{_ukaz_cas(cl.posun(od, ZABUDNI))} zmažú."] if od else []
        n = len(s.zlozenie())
        v += [f"Skupina má {n} {'dom' if n == 1 else 'domy' if n < 5 else 'domov'}."]
        domy = j.domy()
        for d in j.ostatne():
            r = domy.get(d)
            v.append(f"{j.nazov(d)} ({d}): " + ("ešte sa neozval." if not r or not r["naposledy"] else
                     f"{'žije' if j.zije(d) else 'neozýva sa'}, naposledy {_vek(j.teraz(), r['naposledy'])}."))
        lehoty = s.zmazat_do()
        v += [f"{j.nazov(d)} ({d}) už v skupine nie je a nič od neho neprijímam. Jeho zálohu tu držím najviac do "
              f"{_ukaz_cas(cl.posun(lehoty[d], timedelta(days=-1)))}." for d in j.nastavenie("byvale", {}) if d in lehoty]
        if j.domacnost().stav.vypnute:
            v.append(f"Vypnuté položky: {', '.join(sorted(j.domacnost().stav.vypnute))}.")
        v.append(stav_zaloh(j)["skupina"]["popis"])
        v += [f"Neodišlo {co}: {dovod}. Heslá patria do trezora." if "heslo" in dovod else f"Neodišlo {co}: {dovod}."
              for co, dovod in sorted(j.nastavenie("zastavene", {}).items())]
        return v + _cakajuce(j)
    d = j.najdi_dom(dom, j.ostatne())
    r = j.domy().get(d)
    v = [f"Kópia údajov domu {j.nazov(d)}, nie tohto domu. Naposledy sa ozval "
         f"{_vek(j.teraz(), r['naposledy']) if r and r['naposledy'] else 'nikdy'}."]
    for k in j.kopie(d, "poplachy"):
        if not k.telo["do"]:
            v.append(f"Poplach: {k.telo['druh']}, {k.telo['kde']}, od {_ukaz_cas(k.telo['od'])}.")
    for k in j.kopie(d, "stav"):
        t = k.telo
        v.append(f"Stav {k.vek}: " + "; ".join([
            "teploty " + (", ".join(f"{x['kde']} {_stupne(x['desatin'])}" for x in t["teploty"]) or "neznáme"),
            "otvorené " + (", ".join(t["otvorene"]) or "nič"),
            "slabé batérie " + (", ".join(f"{b['co']} {b['percent']} %" for b in t["baterie"] if b["percent"] <= SLABA_BATERIA) or "žiadne"),
            f"nedostupných zariadení {t['nedostupnych']}"]) + ".")
    if len(v) == 1:
        v.append("Jeho stav nepoznám.")
    pocty = {}
    for k in j.kopie(d):
        pocty[k.polozka] = pocty.get(k.polozka, 0) + 1
    v.append("Ďalšie údaje: " + (", ".join(f"{p} {n}" for p, n in sorted(pocty.items()) if p not in (SLUZOBNA, "stav")) or "žiadne") + ".")
    return v


def _cakajuce(j: Jadro) -> list:
    v = [f"Čaká na potvrdenie správcu v telefóne: {z['popis']} (žiadosť {z['id']})" for z in j.ziadosti()]
    v += [f"Čaká na potvrdenie správcu v telefóne: {spol.veta_potvrdenia(j, dom, d)} (žiadosť {d['odtlacok']})"
          for dom, d in spol.cakaju(j)]
    p = j.parovanie()
    if p and p["kto"] is None:
        v.append("Kód je zadaný, druhý dom sa ešte neozval.")
    elif p:
        v.append(f"Prebieha spojenie: {p['nazov']}, kontrolné číslo {p['kontrolne']}.")
    if p and p["smer"] == "zadal" and p["druh"] == "obnova" and (r := _stiahnuta(j)):
        v.append("Záloha je stiahnutá celá. Dokončí to bin/domov skupina obnov dokonci." if r["stav"] == "cela" else
                 f"Sťahuje sa záloha, hotových {r['hotovo'] * 100 // r['kuskov']} %.")
    o = j.nastavenie("obnovena")
    return v + ([NEPOZNAJU] if o and o["do"] <= j.cas and not _potvrdeny_pocitac(j, o["od"]) else [])


def _stiahnuta(j: Jadro):
    """Záloha tohto domu stiahnutá z iného domu na nový počítač."""
    return j.db.jeden("SELECT dom, zaloha, kedy, stav, hotovo, kuskov FROM skupina_zalohy WHERE dom=u ORDER BY kedy DESC")


def treba_sluzbu(j: Jadro) -> bool:
    """Má služba skupiny čo robiť? Dom bez skupiny ju potrebuje, len kým sa spája, obnovuje alebo sa s ňou lúči."""
    if j.nastavenie("vypnuta_od"):
        return False
    j._nacitaj()
    d = j._retaze.get(j.ja)
    neoverena = d is not None and d.stav.skupina is not None and j._sk is None
    lucenie = any(do > j.cas for do in j.nastavenie("rozlucka", {}).values())
    return bool(j.skupina() or neoverena or lucenie or j.parovanie() or j.ziadosti())


# --- spojenie s Home Assistantom a príkazový riadok ---------------------------------------------------------------------------------------------------


class HaDoma:
    """Home Assistant tohto domu. Do výpisu ide len druh chyby, nikdy token."""

    def __init__(self, adresa: str, token: str, spojenie=None):
        import kardea_ha_priprava as hp
        self.adresa, self._token, self.spojenie = adresa, token, spojenie or hp.Ha

    def _zavolaj(self, typ, **polia):
        async def raz():
            async with self.spojenie(self.adresa, {"token": self._token}) as ha:
                return await ha.zavolaj(typ, **polia)
        return asyncio.run(raz())

    def stavy(self) -> list:
        return self._zavolaj("get_states")

    def kalendar(self, eid):
        vysledok = self._zavolaj("call_service", domain="calendar", service="get_events", target={"entity_id": eid},
                                 service_data={"duration": {"days": 3}}, return_response=True)
        return vysledok["response"][eid]["events"]

    def _skript(self, meno, **udaje) -> bool:
        try:
            self._zavolaj("call_service", domain="script", service=meno, service_data=udaje)
            return True
        except Exception as e:
            print(f"Home Assistant správu neprijal ({type(e).__name__}).", file=sys.stderr)
            return False

    def napis(self, osoby, text) -> bool:
        return self._skript("redimo_domov_napis", text=text)

    def povedz(self, text) -> bool:
        return self._skript("redimo_domov_povedz", text=text, naliehave=True)

    def vykonaj(self, p) -> tuple:
        if p["odkial"] == "agent":
            return False, "Opravy modulov z iného domu tento dom zatiaľ nevykonáva."
        oblast, sluzba = p["sluzba"].split(".")
        self._zavolaj("call_service", domain=oblast, service=sluzba, service_data=p["udaje"], target={"entity_id": p["ciel"]})
        return True, "Hotovo."


TREZOR = Path("/run/kardea/trezor")
PROGRAMY_DOMU = "/opt/kardea/bin"
VERZIA = "/opt/kardea/VERZIA"
PRIKAZY = ("stav", "zaloz", "pridaj", "zadaj-kod", "odid", "odober", "vypni", "zapni", "potvrdenie", "potvrd", "udrzba", "zosulad",
           "zaloha-uloz", "zaloha-treba", "zaloha-stav", "zaloha-rozbal", "vydaj-zalohu", "obnov", "po-obnove", *spol.PRIKAZY)


def _teraz() -> datetime:
    return datetime.now(timezone.utc)


def _z_trezora(meno: str) -> str:
    """Tajomstvo, ktoré trezor pripravil v pamäti stroja, alebo prázdny text."""
    try:
        return (TREZOR / meno).read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def otvor(db=None, semienko: str = "", ulozenie: str = "", len_kniha: bool = False) -> Jadro:
    """Jadro na stroji mozog. Príkaz správcu si databázu a kľúče otvorí sám, službe ich podá jej program. `len_kniha` otvorí
    listiny aj bez siete domácností a bez jej kľúčov."""
    if len_kniha:
        j = Jadro(db, zapis.z_b64url(semienko) if semienko else None, None, teraz=_teraz)
        j._zamok = None                     # bez tajomstva uloženia by kľúč skupiny zamkla niečím, čo služba skupiny neotvorí
        urci_uzol(j)
        return j
    if db is None:
        import kardea_kanal as kanal
        db, semienko, ulozenie = kanal._mariadb(), _z_trezora("skupina_spojenie"), _z_trezora("skupina_ulozenie")
    if not zapis.KLUC(semienko):
        raise ChybaSiete("kluc", "Sieťový kľúč chýba. Najprv dokončite krok 14-siet.")

    def kluc_uzla(uzol):
        r = db.jeden("SELECT preukaz FROM siet_preukazy WHERE uzol=%s ORDER BY seria DESC", uzol)
        return json.loads(r["preukaz"])["sietovy"] if r else None

    def najdi_uzly(zaciatok):
        kluce = {json.loads(r["preukaz"])["sietovy"] for r in db.riadky("SELECT preukaz FROM siet_preukazy")}
        return [k for k in sorted(kluce) if zaciatok_kluca(k) == zaciatok]
    j = Jadro(db, zapis.z_b64url(semienko), None, teraz=_teraz, kluc_uzla=kluc_uzla, najdi_uzly=najdi_uzly,
              ulozenie=ulozenie.encode("ascii"))
    urci_uzol(j)
    return j


def urci_uzol(j: Jadro) -> None:
    """Preukaz môže prísť, až keď služba beží, preto si ho pozrie každú minútu. Bez sieťového kľúča preukaz nemá."""
    moje = iter(()) if not j.kluc else (
        r["uzol"] for r in j.db.riadky("SELECT uzol, preukaz FROM siet_preukazy WHERE preukaz LIKE %s ORDER BY seria DESC",
                                       f"%{j.kluc}%") if json.loads(r["preukaz"])["sietovy"] == j.kluc)
    uzol = _moj_uzol(j, next(moje, None))
    if j.uzol != uzol:
        j.uzol = uzol
        j._podpis_listin = None     # aj uzol, na ktorom sa práva vyhodnocujú, patrí do obrazu listín


def _moj_uzol(j: Jadro, z_preukazu) -> str:
    """Kód uzla z preukazu. Nový počítač, ktorý ho ešte nemá a centrála mlčí, si vytvorí vlastný. Kým podľa neho
    domácnosť beží, platí ďalej: hovorí to posledná listina s uzlom, zakladacia alebo o novom umiestnení."""
    r = j.db.jeden("SELECT listina FROM skupina_listiny WHERE retaz=%s AND listina LIKE '%%\"uzol\":%%' "
                   "ORDER BY poradie DESC", j.ja or "")
    vlastny = j.nastavenie("uzol")
    posledny = json.loads(r["listina"]).get("uzol") if r else None
    if vlastny and vlastny == posledny:
        return vlastny
    if z_preukazu:
        if z_preukazu == posledny:
            j.nastav("uzol", z_preukazu)   # aj po potvrdení nového počítača, kým ešte má preukaz
        return z_preukazu
    if posledny and j.kluc and not j.nastavenie("obnovena"):
        # Pri prechode z .5 nemusel byť miestny kód uložený. Zakladacia listina patrí tomuto uzlu, len keď sedí aj jeho kľúč:
        # nový počítač s kópiou databázy ho nemá a práva mu vráti až obnovovací kód.
        miestny = j.db.jeden("SELECT uzol, kluc FROM skupina_domy WHERE dom=%s", j.ja)
        if miestny and miestny["uzol"] == posledny and miestny["kluc"] == j.kluc:
            return posledny
    if not vlastny:
        vlastny = "uzol-" + "".join(secrets.choice("bcdfghjkmnpqrstvwxz") for _ in range(10))
        j.nastav("uzol", vlastny)
    return vlastny


def _zmena(j, druh, polia, popis) -> tuple:
    id = j.navrhni(druh, polia, popis)
    return TREBA_CLOVEKA, [f"{popis} Potvrdí to správca v telefóne, žiadosť {id} platí deň. Zatiaľ sa nič nezmenilo."]


def _qr(text: str) -> list:
    try:
        import io

        import qrcode
    except ImportError:
        return []
    q, von = qrcode.QRCode(border=1), io.StringIO()
    q.add_data(text)
    q.print_ascii(out=von)
    return von.getvalue().splitlines()


def _polozka_z(arg) -> str:
    if arg not in cl.SPOLOCNE | cl.OSOBNE:
        raise ChybaSiete("polozka", f"Takú položku skupina nemá. Môžete použiť: {', '.join(sorted(cl.SPOLOCNE | cl.OSOBNE))}.")
    return arg


def prikaz(j: Jadro, co: str, arg: str | None = None, vstup: str = "", *, kluc_trezora=None, spanok=None) -> tuple:
    """(návratový kód, riadky pre človeka). Kód ani odpoveď telefónu nejdú v argumente, ale na štandardnom vstupe."""
    if co == "stav":
        return 0, vety_stavu(j, arg)
    if co == "zaloz":
        return _zmena(j, "skupina", {"skupina": "nova"}, "Založiť domácu skupinu.")
    if co == "odober":
        d = j.na_odobratie(arg)
        return _zmena(j, "dom_skupiny", {"domacnost": d, "stav": "zrusene"}, f"Odobrať zo skupiny dom {j.nazov(d)}. Nový kľúč "
                      "skupiny nedostane a nič od neho sa už neprijme.")
    if co == "odid":
        j.potrebujem_vstup()
        return _zmena(j, "skupina", {"skupina": None}, "Odísť zo skupiny. Ostatné domy zmažú údaje tohto domu a dostanú nový kľúč.")
    if co in ("vypni", "zapni"):
        return _zmena(j, "polozka", {"polozka": _polozka_z(arg), "zapnute": co == "zapni", "osoba": None},
                      f"{'Zapnúť' if co == 'zapni' else 'Vypnúť'} zdieľanie položky {arg}.")
    if co == "pridaj":
        k = j.vytvor_kod()
        return 0, [f"Kód pre ďalší dom: {k['kod']}", "V druhom dome spustite bin/domov skupina pridaj --kod "
                   "a vložte celý text QR. Krátky kód stačí pri pôvodnej adrese v sieti.",
                   "Platí 10 minút a na jeden raz. Sám nič neotvorí, vstup potom potvrdí správca oboch domov.",
                   *_qr(k["qr"]), f"Text QR kódu: {k['qr']}"]
    if co == "vydaj-zalohu":
        d = j.najdi_dom(arg, [*j.ostatne(), *j.nastavenie("byvale", {})])
        k = j.vytvor_kod("obnova", d)
        return 0, [f"Kód na obnovu domu {j.nazov(d)}: {k['kod']}", "Na novom počítači spustite bin/domov skupina obnov a vložte "
                   "celý text QR kódu. Krátky kód funguje len pri pôvodnej adrese známej zo siete.",
                   "Platí 10 minút a na jeden raz. Zálohu otvorí len papierový obnovovací kód trezora toho domu.",
                   f"Text QR kódu: {k['qr']}"]
    if co in ("zadaj-kod", "obnov"):
        j.zadaj_kod(vstup, "dom" if co == "zadaj-kod" else "obnova")
        return 0, ["Kód je zadaný. Druhý dom sa ozve do minúty, priebeh ukáže bin/domov skupina stav."]
    if co in ("potvrdenie", "potvrd") and zapis.ID(arg):       # oprava z iného domu, jej číslo je odtlačok verzie
        if co == "potvrdenie":
            return 0, [json.dumps(spol.na_potvrdenie(j, arg), ensure_ascii=False)]
        spol.potvrd(j, arg, _odpoved_telefonu(vstup))
        return 0, ["Potvrdené pre túto verziu opravy a všetky domy skupiny, ktoré spravujete."]
    if co in spol.PRIKAZY:
        return spol.prikaz(j, co, arg, vstup, profil=_profil, ha=_ha_doma)
    if co == "potvrdenie":
        return 0, [json.dumps(j.na_potvrdenie(arg or ""), ensure_ascii=False)]
    if co == "potvrd":
        j.potvrd(arg or "", _odpoved_telefonu(vstup))
        return 0, ["Potvrdené."]
    if co == "po-obnove":
        id, vety = po_obnove(j, arg)
        return TREBA_CLOVEKA, ["Domácnosť je obnovená. " + (
            f"Žiadosť {id} čaká na potvrdenie správcu v telefóne." if id else NEPOZNAJU), *vety]
    if co == "udrzba":
        return _ohlas_udrzbu(j, arg, spanok)
    if co == "zosulad":
        return _zosulad(j, arg)
    return _prikaz_zalohy(j, co, arg, kluc_trezora)


def _profil():
    import kardea_domacnost
    return kardea_domacnost.nacitaj()


def _ha_doma():
    return HaDoma(_profil().adresa("ha"), _z_trezora("ha_token"))


def _zosulad(j, siet) -> tuple:
    """Pýta sa krok 14-siet: má služba bežať? `siet` povie, že sieť domu je odteraz zapnutá alebo vypnutá."""
    if siet == "zapnuta":
        j.nastav("vypnuta_od", None)
    elif siet == "vypnuta" and not j.nastavenie("vypnuta_od") and treba_sluzbu(j):
        j.nastav("vypnuta_od", j.cas)
    j.uprac()
    if not treba_sluzbu(j):
        return 0, ["netreba"]
    ulozeny = j.nastavenie("kluc")
    if ulozeny and j._odomkni(ulozeny["kluc"]) is None:
        import kardea_trezor_domov as trezor
        try:
            trezor.obnov_ulozenie_skupiny(lambda data: j._odomkni(ulozeny["kluc"], data) is not None)
        except trezor.ChybaTrezora as e:
            raise ChybaSiete("kluc", str(e)) from None
        return 0, ["obnovene"]
    return 0, ["treba"]


def _odpoved_telefonu(vstup) -> dict:
    try:
        x = json.loads(vstup)
        if isinstance(x, dict) and set(x) == {"kluc", "klient", "overovac", "sig"}:
            return x
    except ValueError:
        pass
    raise ChybaSiete("tvar", "Odpoveď telefónu nemá správny tvar. Potvrďte to znova.")


def _ohlas_udrzbu(j, arg, spanok) -> tuple:
    """Pred reštartom a aktualizáciou. Počká najviac 75 sekúnd, kým to žijúce domy naozaj dostanú."""
    if not (arg or "").isdigit() or int(arg) > MAX_UDRZBA:
        raise ChybaSiete("udrzba", f"Údržba sa hlási v minútach, 0 až {MAX_UDRZBA}.")
    if j.skupina() is None:
        return 0, []
    do = _cas(j.teraz() + int(arg) * MINUTA) if int(arg) else None
    j.nastav("udrzba_do", do)
    j.uloz_vlastne(SLUZOBNA, {"dom": {"nazov": j.nazov(j.ja)[:80], "udrzba_do": do, "obsluzi": True}})
    for _ in range(15 if do else 0):
        if not any(True for d in j.ostatne() if j.zije(d) for _ in j._zaznamy(d, (SLUZOBNA,), True)):
            break
        (spanok or time.sleep)(5)
    return 0, [f"Ostatným domom som ohlásil údržbu na {arg} minút." if do else "Ostatným domom som ohlásil koniec údržby."]


def _prikaz_zalohy(j, co, arg, kluc_trezora) -> tuple:
    if co == "zaloha-uloz":
        j._potrebujem_skupinu()
        if not j.drzitelia():
            return 1, ["Zálohu nemá kto držať: v skupine nie je iný dom alebo je položka zaloha vypnutá."]
        archiv = Path(arg).read_bytes()
        over_archiv(archiv)
        id = j.vloz_zalohu(zamkni_zalohu(kluc_trezora(), j.ja, archiv))
        if odomkni_zalohu(kluc_trezora(), j.ja, j.sifra_zalohy(id)) != archiv:
            return 1, ["Uložená záloha sa nezhoduje s pôvodnou. Zopakujte to."]
        return 0, ["Záloha je zašifrovaná, skúšobne prečítaná a čaká na odoslanie iným domom.", stav_zaloh(j)["skupina"]["popis"]]
    if co == "zaloha-treba":                # pýta sa nočný beh: kód 0, keď má kto držať a dnešná ešte nie je
        j.uprac()                           # služba po odchode ani s vypnutou sieťou nebeží, lehoty na výmaz stráži noc
        if j.nastavenie("vypnuta_od"):
            return 1, ["Sieť domácností je vypnutá, zálohu niet komu poslať."]
        r = j.db.jeden("SELECT kedy FROM skupina_zalohy WHERE dom=%s AND u=%s ORDER BY kedy DESC", j.ja, j.ja)
        # Na pomalej linke by každá nová zahodila rozrobenú a celú by nemal nikto. Žijúcemu domu preto nechá tri dni.
        ide = any(j.zije(x["u"]) for x in j.db.riadky(
            "SELECT u FROM skupina_zalohy WHERE dom=%s AND u<>%s AND stav='prichadza'", j.ja, j.ja))
        vek = timedelta(days=3) if ide else timedelta(hours=20)
        treba = bool(j.drzitelia()) and (r is None or _datum(r["kedy"]) + vek <= j.teraz())
        return 0 if treba else 1, ["Je čas na novú zálohu." if treba else "Novú zálohu teraz netreba."]
    if co == "zaloha-stav":
        z = stav_zaloh(j)["skupina"]
        return 0 if z["ok"] else 1, [z["popis"]]
    r = _stiahnuta(j)
    if r is None or r["stav"] != "cela":
        return 1, ["Záloha ešte nie je stiahnutá" + (f", hotových {r['hotovo'] * 100 // r['kuskov']} %." if r else ".")]
    archiv = odomkni_zalohu(kluc_trezora(), r["dom"], j.sifra_zalohy(r["zaloha"]))
    over_archiv(archiv)
    fd = os.open(arg, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(archiv)
    return 0, [f"dom {r['dom']}", f"kedy {r['kedy']}"]


NEPOZNAJU = ("Ostatné domy tento počítač nepoznajú. V inom dome spustite bin/domov skupina vydaj-zalohu a kód zadajte tu: "
             "bin/domov skupina obnov.")


def po_obnove(j: Jadro, dom: str):
    """Databáza je späť. Domácnosť na novom počítači platí, až keď to správca potvrdí v telefóne. Vráti číslo žiadosti a vety
    o tom, čo sa zo zálohy zámerne nevrátilo alebo nepokračuje."""
    if j.ja not in (None, dom):
        raise ChybaSiete("domacnost", "Na tomto počítači už je iná domácnosť. Nič sa nezmenilo.")
    p, vety = j.parovanie() or {"kedy": j.cas, "do": j.cas}, []
    with j.db.transakcia():                 # služba skupiny už beží, preto dom dostane číslo až spolu s ostatným
        if n := j.vynechaj_zmazane():
            vety.append(f"Z pamäte domu som vynechal, čo ste po tejto zálohe zmazali. Počet viet: {n}.")
        if not j.nastavenie("zmazane_cele"):
            vety.append("Od druhého domu nemám celý zoznam toho, čo ste po tejto zálohe zmazali, niektoré vety sa preto mohli vrátiť. "
                        "Pozrite si pamäť domu: bin/domov pamat.")
        vety += _zastav_rozbehnute(j)
        j.nastav("dom", dom)
        j.nastav("obnovena", {"od": p["kedy"], "do": p["do"], "zladena": False})
    j._podpis_listin = None
    return pripomen_umiestnenie(j), vety


def _zastav_rozbehnute(j: Jadro) -> list:
    """Čo v čase zálohy čakalo na odoslanie, mohlo medzitým odísť zo starého počítača. Preto to znova neodíde samo. Správy pre
    podporu tu nie sú: majú stále číslo, podľa ktorého ich Redimo spozná."""
    j.db.zmen("UPDATE skupina_oznamy SET stav='nejde', oznamene=1 WHERE stav='novy'")
    j.db.zmen("UPDATE skupina_povely SET stav='vyprsal', oznamene=1, odpoved='Dom sa medzitým obnovil zo zálohy, neviem, či sa "
              "povel vykonal.' WHERE stav IN ('caka','odoslany','telefon','vykonava')")
    n = j.db.zmen("UPDATE siet_navrhy SET stav='caka', prekazka='' WHERE stav='schvaleny'")
    return [f"Na vaše rozhodnutie znova čakajú zápisy do siete domácností, ktoré starý počítač už mohol odoslať. Počet: {n}. Ukáže "
            "ich bin/domov siet odide."] if n else []


def _potvrdeny_pocitac(j: Jadro, od: str) -> bool:
    """Staršej listine, než je zadaný kód, druhý dom neverí."""
    posledna = next((l for l in reversed(j.domacnost().listiny) if l.get("druh") == "umiestnenie"), None)
    return bool(posledna) and posledna["uzol"] == j.uzol and posledna["kedy"] >= od


def pripomen_umiestnenie(j: Jadro):
    """Druhý dom pozná obnovený počítač len deň od zadania kódu. Dlhšie neplatí ani žiadosť pre správcu: neskoré potvrdenie
    by sa k ostatným domom nedostalo. Vráti jej číslo, None, keď potvrdzovať netreba alebo treba nový kód."""
    o = j.nastavenie("obnovena")
    if not o or o["do"] <= j.cas or _potvrdeny_pocitac(j, o["od"]):
        return None
    caka = next((z["id"] for z in j.ziadosti() if z["druh"] == "umiestnenie"), None)
    return caka or j.navrhni("umiestnenie", {"uzol": j.uzol, "adresa": j.domacnost().stav.adresa},
                             "Domácnosť beží na novom počítači.", (_datum(o["do"]) - j.teraz()) / timedelta(hours=1))


def domaca(j: Jadro, token: str) -> Domaca:
    """Domáca polovica podľa dnešného profilu domácnosti."""
    import kardea_domacnost
    profil = kardea_domacnost.nacitaj()
    ha = HaDoma(profil.adresa("ha"), token)
    try:
        verzia = Path(VERZIA).read_text(encoding="utf-8").strip() or "neznáma"
    except OSError:
        verzia = "neznáma"
    if not j.nastavenie("nazov"):
        j.nastav("nazov", _riadok(profil.nazov, 80))
    return Domaca(j, zdroje=zdroje_domu(j, profil, ha.stavy, verzia, ha.kalendar), napis=ha.napis, povedz=ha.povedz, vykonaj=ha.vykonaj,
                  citliva=citliva_podla_profilu(profil), citlive_z_domu=profil.suhlas("citlive_z_domu"))


def kluc_na_zalohu(obnova: bool) -> bytes:
    """Svoju zálohu dom zamkne kľúčom trezora. Pri obnove ju otvorí papierový kód starého počítača, ak ho človek vložil do
    trezora nového, inak kľúč trezora: ten sa mohol z kódu obnoviť už pri inštalácii."""
    import kardea_trezor_domov as trezor
    kod = _z_trezora("skupina_stary_kod") if obnova else ""
    try:
        return trezor.dekoduj_obnovovaci_kod(kod) if kod else trezor.nacitaj_kluc()
    except ValueError:
        raise ChybaSiete("kod", "Obnovovací kód v trezore je prepísaný s chybou. V konzole stroja mozog ho vložte znova: "
                         f"domov-trezor vloz {STARY_KOD}.") from None


def main(argv: list) -> int:
    if not argv or argv[0] not in PRIKAZY or len(argv) > 2:
        print(f"Použitie: skupina.py {'|'.join(PRIKAZY)} [hodnota]", file=sys.stderr)
        return 2
    sys.path.append(PROGRAMY_DOMU)          # trezor, profil a Home Assistant sú medzi programami domácnosti
    try:
        j = otvor()
        vstup = sys.stdin.read(65536) if argv[0] in ("zadaj-kod", "obnov", "potvrd", "napis", "hotovo", "opravy") else ""
        kod, riadky = prikaz(j, *argv, vstup=vstup, kluc_trezora=lambda: kluc_na_zalohu(argv[0] == "zaloha-rozbal"))
    except ChybaSiete as e:
        print(str(e), file=sys.stderr)
        return 1
    except Exception as e:                  # databáza alebo súbor; obsah do výpisu nepatrí
        print(f"Skupina sa nedá použiť ({type(e).__name__}). Skontrolujte databázu a krok 14-siet.", file=sys.stderr)
        return 1
    print("\n".join(riadky))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
