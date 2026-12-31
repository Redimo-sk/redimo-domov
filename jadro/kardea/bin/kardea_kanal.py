#!/usr/bin/env python3
"""Klient kanála medzi domácnosťou a Redimo ID podľa docs/KANAL-PROTOKOL.md 1.4.

Domácnosť sama otvára spojenie len na id.redimo.sk. Každú správu človek schváli presne
v znení, v akom odíde. Prijatá správa je údaj: uloží sa a nič nespustí, jediná samočinná
odpoveď je na ping. Vypínač /etc/kardea/kanal_STOP zastaví odosielanie aj sťahovanie.

Použitie:
  kardea_kanal.py kluce         verejné časti kľúčov domácnosti (chýbajúce vytvorí v trezore)
  kardea_kanal.py stav          prehľad radu
  kardea_kanal.py navrhy        návrhy a odmietnuté správy
  kardea_kanal.py otazka       návrh otázky zo vstupu (JSON), aj pred pripojením
  kardea_kanal.py podpora      rozhovory s podporou (JSON)
  kardea_kanal.py ukaz <id>     presné telo, ktoré odíde, pri doplnku aj obsah balíka a podmienky
  kardea_kanal.py schval <id>   schválenie presného znenia (len z terminálu)
  kardea_kanal.py vysledok      výsledok aktualizácie zo vstupu (JSON) ako návrh správy
  kardea_kanal.py pokracuj      znova spustí zastavený rad
  kardea_kanal.py preskoc       preskočí chýbajúce prijaté správy (len z terminálu)
  kardea_kanal.py raz           jeden cyklus (prijať + odoslať)
  kardea_kanal.py sluzba        cyklus každých 30 s

Návratové kódy: 0 = v poriadku, 1 = operácia zlyhala, 2 = chybné použitie.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import gzip
import hashlib
import http.client
import importlib.util
import io
import json
import os
import random
import re
import ssl
import subprocess
import sys
import tarfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_kanal_protokol as proto

ADRESA_API = "https://id.redimo.sk/zona/api/agent/v1"
ADRESA_PRIHLASENIA = ("https://id.redimo.sk/auth/realms/redimo-agents"
                      "/protocol/openid-connect/token")
CAS_SPOJENIA = 15
MAX_ODPOVED_BAJTOV = 16 * 1024 * 1024  # 50 správ po 32 kB textu, aj keď je každý znak \uXXXX
CESTA_STOP = Path("/etc/kardea/kanal_STOP")
CESTA_NASTAVENIE = os.environ.get("KARDEA_KANAL_NASTAVENIE", "/etc/kardea/kanal.json")
CESTA_KLUCOV_REDIMA = "/etc/kardea/kanal_kluce_redima.json"
TREZOR_PODPIS = "KARDEA_KANAL_PODPIS"            # Ed25519, PEM PKCS8
TREZOR_PRIHLASENIE = "KARDEA_KANAL_PRIHLASENIE"  # P-256, PEM PKCS8
NEPRIPOJENY_TEXT = "Kanál nie je pripojený. Pripojíte ho príkazom bin/domov sprav 11-kanal."
POVOLENE_AUTO = ("stav.technicky", "vydanie.vysledok")

MINUTA, HODINA, DEN = 60, 3600, 86400
MAX_ODSTUP_S = 15 * MINUTA
MAX_POKUSOV_ZA_HODINU = 240
MAX_ODOSLANYCH_ZA_HODINU = 30
MAX_SPRAV_ZA_DEN = 200
MAX_VLAKIEN_ZA_DEN = 20
MAX_ROZSAH_MEDZERY = 10000
MAX_NECITATELNYCH = 10  # za sebou, asi päť minút; jedna môže byť náhoda
VEK_KLUCOV_S = 12 * HODINA  # /peers treba čítať aspoň raz denne, rezerva je na výpadok
DOVODY_MEDZERY = ("expired", "erased", "quarantined", "delivered", "rejected", "skipped")
LIMITY_AKCII = {"stav.technicky": (1, HODINA), "balik.ponuka": (3, DEN)}
PONUKY = Path("/var/lib/kardea/baliky/ponuky")  # <odtlačok>.tar.gz a podmienky-<odtlačok>.md
# Známe id Redimo spozná skôr než čas, číslo a vlákno. Tieto odpovede preto znamenajú, že správu nemá.
NEMA_JU = ("ts_out_of_window", "seq_conflict", "thread_unknown", "thread_closed", "reply_invalid")
CAS_NA_NAHRATIE = DEN  # od prijatia ponuky, podľa protokolu
TELO_PINGU = proto.canonical({"subject": "Ping", "action": "ping", "params": {}, "needs_approval": False, "text": None}).decode("utf-8")

# Čo sa povie človeku: krátka veta bez kódov, čo sa stalo a či má niečo urobiť.
T_OBNOVA = ("Domácnosť bola obnovená zo zálohy, preto sa kanál s Redimom zosúladil. "
            "Nemusíte robiť nič.")
T_ZASTAVENE = ("Odosielanie správ do Redima sa zastavilo, domácnosť funguje ďalej. "
               "Požiadajte svojho agenta, aby zistil príčinu.")
T_STARSIE_REDIMO = ("Odosielanie do Redima sa zastavilo, lebo jeho záznamy sú staršie než naše; "
                    "domácnosť funguje ďalej, požiadajte svojho agenta, aby to preveril.")
T_ZOSULADENE = "Redimo obnovilo svoje záznamy zo zálohy a kanál sa s ním zosúladil, nemusíte robiť nič."
T_CAKA_ODPOVED = ("Správy do Redima čakajú, lebo Redimo ešte nemá tú, na ktorú odpovedáme. "
                  "Požiadajte svojho agenta, aby to preveril.")
T_KLUCE = ("Kanál s Redimom sa zastavil, lebo jeho kľúče už neplatia; "
           "aktualizujte domácnosť na najnovšie vydanie.")
T_HODINY = ("Správy do Redima čakajú, lebo hodiny počítača nejdú presne. "
            "Skontrolujte na ňom dátum a čas.")
T_PRISTUP = ("Redimo teraz domácnosť do kanála nepúšťa, správy počkajú. "
             "Pozrite v portáli Redimo, či je kanál zapnutý.")
T_PRIHLASENIE = ("Domácnosť sa nevie prihlásiť do Redima, správy počkajú. "
                 "Pozrite v portáli Redimo, či je kanál zapnutý.")
T_OSOBNY_UDAJ = ("Redimo vašu správu neprijalo, lebo v nej našlo osobný údaj alebo tajomstvo. "
                 "Ak ju chcete poslať, požiadajte agenta o nový návrh bez neho.")
T_NEPRIJATA = ("Redimo vašu správu neprijalo, lebo nemá správny tvar. "
               "Ak ju chcete poslať, požiadajte agenta o nový návrh.")
T_NEZNAMY_KLUC = ("Prišla správa, pri ktorej sa nedá overiť, že je od Redima, a nič sa s ňou nestalo. "
                  "Skontrolujte, či máte najnovšie vydanie.")
T_NEZROZUMITELNE = ("Domácnosť nerozumie odpovediam Redima, preto správy od neho nechodia. "
                    "Aktualizujte domácnosť na najnovšie vydanie.")
T_MEDZERA = ("Niektoré správy od Redima neprišli a novšie na ne čakajú. "
             "Požiadajte svojho agenta, aby vám ukázal, ako ich preskočiť.")
T_ODPOVED = "Podpora Redimo odpovedala. Odpoveď si prečítate príkazom bin/domov podpora."
T_BALIK_ODMIETNUTY = ("Redimo váš doplnok neprijalo. Požiadajte svojho agenta, aby zistil príčinu "
                      "a pripravil opravený balík.")
T_BALIK_ZMESKANY = ("Váš doplnok sa do Redima nepodarilo nahrať včas. "
                    "Ak ho chcete poslať, požiadajte agenta, aby ho ponúkol znova.")
T_BALIK_ARCHIV = ("Váš doplnok sa do Redima nedá nahrať, lebo jeho archív chýba alebo sa zmenil. "
                  "Požiadajte agenta, aby ho ponúkol znova.")
T_VYDANIE = "Je dostupná nová verzia {}. Teraz nemusíte robiť nič."


class ChybaKanala(Exception):
    """Chyba kanála pre človeka: druh a miesto, nikdy hodnota údaja."""

    def __init__(self, druh: str, miesto: str, rada: str = ""):
        self.druh, self.miesto, self.rada = druh, miesto, rada
        super().__init__(f"{druh} ({miesto})" + (f": {rada}" if rada else ""))


class _Pockaj(Exception):
    """Vnútorné: v tomto smere sa teraz nedá pokračovať, dôvod je v args[0]."""


@dataclass(frozen=True)
class Nastavenie:
    """Z kódu domácnosti sa odvodia všetky mená: projekt, client_id aj agent."""
    domacnost: str
    auto_schvalenie: tuple = ()
    cesta_kontroly: str = str(Path(__file__).resolve().parents[3] / "nastroje" / "kontrola_udajov.py")

    def __post_init__(self):
        if not isinstance(self.domacnost, str) or not proto.DOMACNOST_RE.fullmatch(self.domacnost):
            raise ChybaKanala("nastavenie", "domacnost",
                              "V kanal.json má byť kód domácnosti tak, ako ho pridelilo Redimo ID.")
        if not set(self.auto_schvalenie) <= set(POVOLENE_AUTO):
            raise ChybaKanala("nastavenie", "auto_schvalenie",
                              f"Povolené je len: {', '.join(POVOLENE_AUTO)}.")

    @property
    def agent(self) -> str:
        return self.domacnost + "-agent"


# --- sieť ----------------------------------------------------------------------------------


class Prihlasenie:
    """Token drží len v pamäti a obnoví ho 30 s pred koncom. Token ani tvrdenie sa nikdy
    nedostane do výnimky, výpisu ani databázy."""

    def __init__(self, client_id, kluc, posli, teraz, upozorni=lambda: None):
        self.client_id, self.kluc, self.posli = client_id, kluc, posli
        self._teraz, self.upozorni = teraz, upozorni
        self._token, self._koniec, self._najskor, self._odmietnute = None, 0, 0, 0

    def zahod(self):
        self._token = None

    def token(self) -> str:
        teraz = self._teraz().timestamp()
        if self._token and teraz < self._koniec - 30:
            return self._token
        if self._najskor - MINUTA <= teraz < self._najskor:
            raise ChybaKanala("prihlasenie", "ďalší pokus bude najskôr o minútu")
        data = urllib.parse.urlencode({
            "grant_type": "client_credentials", "client_id": self.client_id,
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": proto.tvrdenie(self.client_id, self.kluc, self._teraz()),
        }).encode("ascii")
        kod, telo = self.posli("POST", ADRESA_PRIHLASENIA, data,
                               {"Content-Type": "application/x-www-form-urlencoded"})
        if 400 <= kod < 500:
            self._najskor = teraz + MINUTA
            self._odmietnute += 1
            if self._odmietnute == 3:
                self.upozorni()
        odp = _odpoved(telo)
        token, platnost = odp.get("access_token"), odp.get("expires_in", 300)
        if kod != 200 or not isinstance(token, str) or not token or type(platnost) is not int:
            raise ChybaKanala("prihlasenie", f"prihlasovacia služba odpovedala {kod}")
        self._token, self._koniec, self._odmietnute = token, teraz + platnost, 0
        return token


def _odpoved(data: bytes) -> dict:
    """JSON objekt z odpovede; čokoľvek iné je prázdny objekt."""
    try:
        odp = proto.nacitaj_volne(data.decode("utf-8"))
    except (UnicodeDecodeError, proto.ChybaProtokolu):
        return {}
    return odp if isinstance(odp, dict) else {}


class _BezPresmerovania(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Spojenie:
    """Jediné miesto, kde ide sieť: HTTPS s overeným certifikátom, len dve adresy
    z protokolu, bez presmerovania."""

    def __init__(self, prihlasenie=None):
        self.prihlasenie = prihlasenie
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl.create_default_context()), _BezPresmerovania())

    def posli(self, metoda, url, data, hlavicky):
        if url != ADRESA_PRIHLASENIA and not url.startswith(ADRESA_API + "/"):
            raise ChybaKanala("spojenie", "povolené sú len dve adresy z protokolu")
        poziadavka = urllib.request.Request(url, data=data, method=metoda, headers=hlavicky)
        try:
            try:
                odp = self._opener.open(poziadavka, timeout=CAS_SPOJENIA)
            except urllib.error.HTTPError as e:
                odp = e
            with odp:
                telo = odp.read(MAX_ODPOVED_BAJTOV + 1)
        except (OSError, http.client.HTTPException) as e:
            raise ChybaKanala("nedostupne", type(e).__name__) from None
        if len(telo) > MAX_ODPOVED_BAJTOV:
            raise ChybaKanala("nedostupne", "priveľká odpoveď")
        return odp.status, telo

    def volaj(self, metoda, cesta, data=None):
        typ = "application/gzip" if cesta.startswith("/packages/") else "application/json"
        for pokus in (1, 2):
            kod, telo = self.posli(metoda, ADRESA_API + cesta, data, {
                "Authorization": "Bearer " + self.prihlasenie.token(),
                "Content-Type": typ})
            if kod != 401 or pokus == 2:
                return kod, telo
            self.prihlasenie.zahod()  # raz si vyžiada nový token


class SpojenieDomacnosti(Spojenie):
    """Platnosť skontroluj aj pri prihlásení a pri opakovaní po 401."""

    def __init__(self, nacitaj):
        super().__init__()
        self.nacitaj = nacitaj

    def over_profil(self):
        try:
            profil = self.nacitaj()
            if profil.modul("kanal") is True and profil.suhlas("kanal") is True:
                return profil
        except Exception:
            pass  # bez platného profilu sa nič neprenesie ani nezverejní príčina
        raise ChybaKanala("suhlas", "kanal", "Kanál nemá platný súhlas alebo chýba overený profil.")

    def posli(self, metoda, url, data, hlavicky):
        self.over_profil()
        return super().posli(metoda, url, data, hlavicky)


# --- databáza ------------------------------------------------------------------------------


class Obsadene(Exception):
    """Iný proces príliš dlho zapisuje alebo odosiela. Nič sa nezmenilo, stačí to skúsiť neskôr."""


# Kto drží zámok a uviazne, toho databáza po tomto čase odpojí a zámok tým pustí ostatným. Najdlhšie oprávnené ticho je
# nahrávanie balíka na pomalej linke.
STROP_TICHA_S = 600
STROP_SPOJENIA = f"SET SESSION wait_timeout={STROP_TICHA_S}"


class Ulozisko:
    """Tenká vrstva nad spojením v režime autocommit. Vnorená transakcia sa pridá
    k vonkajšej.

    Do tých istých tabuliek píše viac služieb. MariaDB od verzie 11.6 transakciu, ktorej iný proces medzitým zmenil riadok,
    ukončí chybou 1020, a služba by pre bežný súbeh spadla. Procesy s rovnakým `zamok` preto píšu po jednom, čítanie nečaká
    nikdy. Zámok drží spojenie: keď proces skončí, uvoľní sa sám."""

    CAKA_S = 10

    def __init__(self, conn, zamok: str | None = None):
        self.conn, self.zamok, self._v_transakcii, self._vyhradene = conn, zamok, False, set()

    def ozij(self):
        """Po čakaní na človeka: databáza dlho tiché spojenie medzitým ukončila."""
        self.conn.ping(reconnect=True)

    @contextlib.contextmanager
    def vyhradne(self, co: str):
        """Práca, ktorú smie naraz robiť jediný proces, aj keď pri nej čaká na sieť. Zápisy ostatných pritom nezdrží. Vnorená sa
        pridá k vonkajšej. Kto sa zámku nedočká, dostane Obsadene skôr, než čokoľvek začal."""
        if self.zamok is None or co in self._vyhradene:
            yield
            return
        with self._zamkni(f"{self.zamok}-{co}"):
            self._vyhradene.add(co)
            try:
                yield
            finally:
                self._vyhradene.discard(co)

    @contextlib.contextmanager
    def _zamkni(self, meno: str | None):
        if meno and self.jeden("SELECT GET_LOCK(%s, %s) AS mam", meno, self.CAKA_S)["mam"] != 1:
            raise Obsadene()
        try:
            yield
        finally:
            if meno:
                self.jeden("SELECT RELEASE_LOCK(%s) AS pustil", meno)

    @contextlib.contextmanager
    def transakcia(self, zamkni: bool = True):
        """`zamkni` je False pri dlhom výpočte, ktorý spoločné tabuľky len číta."""
        if self._v_transakcii:
            yield
            return
        with self._zamkni(self.zamok if zamkni else None):
            self.conn.begin()
            self._v_transakcii = True
            try:
                yield
                self.conn.commit()
            except BaseException:
                self.conn.rollback()
                raise
            finally:
                self._v_transakcii = False

    def riadky(self, sql, *args):
        with self.conn.cursor() as c:
            c.execute(sql, args)
            return c.fetchall()

    def jeden(self, sql, *args):
        r = self.riadky(sql + " LIMIT 1", *args)
        return r[0] if r else None

    def zmen(self, sql, *args) -> int:
        if self.zamok and not self._v_transakcii:
            with self.transakcia():
                return self.zmen(sql, *args)
        with self.conn.cursor() as c:
            c.execute(sql, args)
            return c.rowcount


def _mariadb() -> Ulozisko:
    import pymysql
    return Ulozisko(pymysql.connect(
        unix_socket="/run/mysqld/mysqld.sock", user="root", database="kardea", autocommit=True,
        connect_timeout=4, read_timeout=20, write_timeout=8, charset="utf8mb4", init_command=STROP_SPOJENIA,
        cursorclass=pymysql.cursors.DictCursor), zamok="redimo-kanal")


# --- kontrola údajov pred odoslaním -----------------------------------------------------------

STANDARDNE_STROJE = ("ha", "mozog", "agenti")  # roly z architektúry, nie mená domácnosti
SIETOVE_MENO_RE = re.compile(r"(?i)[\w-]\.(?:local|lan|home)(?![\w-])")
ODTLACOK_V_TEXTE_RE = re.compile(r"(?i)[0-9a-f]{64}")
ENTITA_RE = re.compile(
    r"(?i)(?<![a-z0-9_])(?:ai_task|air_quality|alarm_control_panel|assist_satellite|automation|"
    r"binary_sensor|button|calendar|camera|climate|conversation|counter|cover|date|datetime|"
    r"device_tracker|event|fan|geo_location|group|humidifier|image|input_(?:boolean|button|datetime|"
    r"number|select|text)|lawn_mower|light|lock|media_player|notify|number|person|plant|proximity|"
    r"remote|scene|schedule|script|select|sensor|siren|stt|sun|switch|tag|text|time|timer|todo|tts|"
    r"update|vacuum|valve|wake_word|water_heater|weather|zone)\.[a-z0-9_]+")


def _bez_diakritiky(text):
    return "".join(z for z in unicodedata.normalize("NFD", text) if not unicodedata.combining(z)).lower()


def _tvary(meno):
    """Vzor pre meno bez diakritiky, aj skloňované (Jana, Janu, Petra)."""
    meno = _bez_diakritiky(meno)
    kmen = re.sub(r"[aeiouy]$", "", meno)
    if len(kmen) < 2 or not kmen.isalpha():
        return re.escape(meno)
    bez_e = re.sub(r"e([rlkc])$", r"\1", kmen)
    return (f"(?:{meno}|(?:{kmen}|{bez_e})"
            "(?:[aeiouy]|a[mc]h?|om|ou|och|mi|eho|emu|ej|ym|ymi|in[a-z]{0,3}|ov[a-z]{0,3})?)")


def _mena_z_profilu(p):
    """Vzor pre mená ľudí, miestností, strojov a entít z profilu domácnosti."""
    if p is None:
        return None
    import kardea_domacnost                   # služba siete ho pri sebe nemá a profil sem neposiela
    mena = {o.pritomnost for o in p.osoby}
    mena |= {m for i in p.miestnosti
             for m in (i.id, i.nazov, i.kde, i.kam, i.oblast_ha, i.satelit, i.reproduktor)}
    mena |= {m for x in p.miesta for m in (x.nazov, x.kde) if m.lower() not in ("domov", "doma")}
    mena |= {s.adresa for s in p.stroje.values()} | {m for m in p.stroje if m not in STANDARDNE_STROJE}
    mena |= {e for kluc in p.roly for e in p.roly_zoznam(kluc)}
    vzory = "|".join(sorted({*(_tvary(m) for m in mena if m), *map(kardea_domacnost.tvary_mena, kardea_domacnost.slova_mien(p))}))
    return re.compile(rf"(?<!\w)(?:{vzory})(?!\w)")


def _texty(x, miesto=""):
    """(pole, text) pre každý reťazec v tele okrem mena akcie a odtlačkov s presným tvarom."""
    if isinstance(x, str):
        yield miesto, x
    elif isinstance(x, list):
        for h in x:
            yield from _texty(h, miesto)
    elif isinstance(x, dict):
        for k, h in x.items():
            if k != "action" and (k not in ("odtlacok", "odtlacok_supisu") or not proto.ODTLACOK(h)):
                yield from _texty(h, k)


# --- klient --------------------------------------------------------------------------------


def _cas(kedy: datetime) -> str:
    return kedy.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _overeny_subor(cesta: Path, sha256: str) -> bytes | None:
    """Uložený archív alebo podmienky; None, keď chýbajú alebo to už nie sú tie isté bajty."""
    try:
        data = cesta.read_bytes()
    except OSError:
        return None
    return data if hashlib.sha256(data).hexdigest() == sha256 else None


def _kid(obalka):
    """Kľúč, ku ktorému sa obálka hlási; podpis tým ešte overený nie je."""
    k = obalka.get("kid") if isinstance(obalka, dict) else None
    return k if isinstance(k, str) else None


class Kanal:
    """Návrh → schválenie človekom → odoslanie; prijatie → uloženie → potvrdenie.

    Rovnaké pravidlá má aj strana Redima, program podpora/podpora.py z nich vychádza. Čo sa medzi stranami líši,
    je len v týchto dvoch hodnotách a v metódach _adresa a _zapis_stratene."""

    druha_strana = proto.DRUHA_STRANA  # brána, od ktorej prijímame
    agent_podpory = None               # vyplnené len na strane Redima

    def __init__(self, db, spojenie, podpisovy, kluce_redima, nastavenie, profil=None,
                 cesta_stop=CESTA_STOP, teraz=lambda: datetime.now(timezone.utc),
                 nove_id=lambda: str(uuid.uuid4()), zaloz_prud=True, ponuky=PONUKY, ohlas=None):
        self.db, self.spoj = db, spojenie
        self.podpisovy, self.kluce_redima = podpisovy, kluce_redima
        self.nastavenie, self.projekt = nastavenie, nastavenie.domacnost
        self._mena = _mena_z_profilu(profil)
        self.ohlas = ohlas
        self.cesta_stop, self._teraz, self._nove_id = Path(cesta_stop), teraz, nove_id
        self.ponuky = Path(ponuky)
        self._cakanie = {}  # smer: (nevolať pred časom, odstup v sekundách)
        self._necitatelne = {}  # smer: koľko odpovedí za sebou sa nedalo prečítať
        self._modul_kontroly = None
        self._kluce_overene = None  # po každom spustení znova: databáza môže byť zo zálohy
        self._cislo_overene = None  # číslo ďalšej správy, na ktorom sme sa s Redimom zhodli; tiež len v pamäti
        if zaloz_prud and db.jeden("SELECT projekt FROM kanal_prud WHERE projekt=%s", self.projekt) is None:
            db.zmen("INSERT INTO kanal_prud (projekt) VALUES (%s)", self.projekt)

    def _prud(self):
        """Stav číslovania. Kým ho nikto nezaložil (čítacie príkazy nezapisujú), platí nový."""
        return (self.db.jeden("SELECT * FROM kanal_prud WHERE projekt=%s", self.projekt)
                or {"dalsie_seq": 1, "posledne_prijate": 0, "zastavene": None, "medzera_od": None,
                    "zosuladit_do": None, "kluc_redima": None})

    def _stoji(self):
        """Dôvod, prečo kanál nesmie robiť vôbec nič, alebo None."""
        if isinstance(self.spoj, SpojenieDomacnosti):
            try:
                self.spoj.over_profil()
            except ChybaKanala:
                return {"chyba": "suhlas"}
        if self.cesta_stop.exists():
            return {"stop": True}
        return {"chyba": "zneplatnene_kluce"} if self._bez_platneho_kluca() else None

    # --- upozornenia človeku ---

    def _povedz(self, text):
        self.db.zmen("INSERT INTO hlasenia (text, kde, hlas) VALUES (%s,'kanal','kanal')", text)

    def upozorni(self, kluc, text):
        """Povie to raz, kým príčina nepominie (`_vyriesene`)."""
        with self.db.transakcia():
            if self.db.jeden("SELECT kluc FROM kanal_upozornenia WHERE kluc=%s", kluc):
                return
            if not self.db.jeden("SELECT kluc FROM kanal_upozornenia WHERE text=%s", text):
                self._povedz(text)
            self.db.zmen("INSERT INTO kanal_upozornenia (kluc, text) VALUES (%s,%s)", kluc, text)

    def _vyriesene(self, *kluce):
        for kluc in kluce:
            self.db.zmen("DELETE FROM kanal_upozornenia WHERE kluc=%s", kluc)

    # --- prečo kanál stojí ---
    # Zapísané v kanal_upozornenia ako "<kód dôvodu> <príznak>", prežije reštart. Príznak je to,
    # čo zisťovanie vyvolalo (peers alebo chyba 403 z CHYBY_DOVODU), a určuje, čím sa dôvod zruší.
    # Pri pozastavenom súhlase vráti odosielanie role_forbidden, pri pozastavenom agentovi agent_inactive.

    CHYBY_DOVODU = ("channel_paused", "role_forbidden", "gateway_inactive", "agent_inactive")

    def dovod(self):
        """(kód z proto.DOVODY, príznak), alebo (None, None)."""
        r = self.db.jeden("SELECT text FROM kanal_upozornenia WHERE kluc='dovod'")
        return tuple(r["text"].split()) if r else (None, None)

    def _zisti_dovod(self, priznak):
        """Prečíta GET /me, pre ten istý príznak najviac raz za hodinu. Vráti kód dôvodu,
        alebo None, keď ho nepoznáme."""
        if self._pokusy(f"me-{priznak}", HODINA):
            return self.dovod()[0]
        self._zapis_pokus(f"me-{priznak}")
        try:
            kod, telo = self.spoj.volaj("GET", "/me")
        except ChybaKanala:
            return self.dovod()[0]
        odp = _odpoved(telo)
        if kod == 403 and odp.get("error") == "gateway_inactive":
            dovod = "brana_pozastavena"
        elif kod == 200:
            dovod = proto.dovod_z_me(odp, self.projekt, priznak == "peers")
        else:
            return self.dovod()[0]
        if dovod:
            self._uloz_dovod(dovod, priznak)
        elif dovod == "":
            if self.dovod()[1] == "peers":  # či prázdne zoznamy pominuli, ukáže len /peers
                return self.dovod()[0]
            self._obnovene()
        else:  # nerozumieme, preto starý dôvod už netvrdíme
            self._vyriesene("dovod")
        return dovod or None

    def _uloz_dovod(self, dovod, priznak):
        """Človeku povie dôvod raz, znova až keď sa zmení."""
        with self.db.transakcia():
            if self.dovod()[0] == dovod:
                return
            self._vyriesene("dovod")
            self.db.zmen("INSERT INTO kanal_upozornenia (kluc, text) VALUES ('dovod',%s)",
                         f"{dovod} {priznak}")
            self._povedz(proto.veta_dovodu(dovod))

    def _obnovene(self):
        """Prekážka pominula: zabudne dôvod a ďalšiu zisťuje hneď, nie až o hodinu."""
        if self.dovod()[0] is None:
            return
        with self.db.transakcia():
            self._vyriesene("dovod")
            for priznak in ("peers", *self.CHYBY_DOVODU):
                self.db.zmen("DELETE FROM kanal_pokusy WHERE druh=%s", f"me-{priznak}")

    def _over_dovod(self):
        """Po odmietnutí nemusí byť čo posielať, preto sa na koniec prekážky pýta aj sám.
        Pri prázdnom /peers to robí opakované čítanie kľúčov."""
        priznak = self.dovod()[1]
        if priznak not in (None, "peers") and not self._stoji():
            self._zisti_dovod(priznak)

    # --- limity a odstupy ---

    def _za(self, sekundy, sql, *args) -> int:
        """Počet riadkov s časom v poslednom okne; `sql` končí menom stĺpca s časom."""
        t = self._teraz()
        return self.db.jeden(f"SELECT COUNT(*) AS pocet FROM {sql} BETWEEN %s AND %s", *args,
                             _cas(t - timedelta(seconds=sekundy)), _cas(t))["pocet"]

    def _pokusy(self, druh, sekundy) -> int:
        return self._za(sekundy, "kanal_pokusy WHERE druh=%s AND cas", druh)

    def _zapis_pokus(self, druh):
        self.db.zmen("DELETE FROM kanal_pokusy WHERE cas<%s",
                     _cas(self._teraz() - timedelta(seconds=DEN)))
        self.db.zmen("INSERT INTO kanal_pokusy (druh, cas) VALUES (%s,%s)", druh, _cas(self._teraz()))

    def _odloz(self, smer, sekundy=None):
        odstup = min(max(30, 2 * self._cakanie.get(smer, (None, 0))[1]), MAX_ODSTUP_S)
        if type(sekundy) is int and sekundy >= 0:
            odstup = min(sekundy, DEN)
        self._cakanie[smer] = (self._teraz() + timedelta(seconds=odstup), odstup)

    def _odlozene(self, smer) -> bool:
        koniec, odstup = self._cakanie.get(smer, (None, 0))
        return bool(odstup) and koniec - timedelta(seconds=odstup) <= self._teraz() < koniec

    def _necitatelna(self, smer) -> str:
        """Spojenie funguje, ale obsahu nerozumieme. Samo sa to nenapraví, preto to človek musí vedieť."""
        self._odloz(smer)
        self._necitatelne[smer] = self._necitatelne.get(smer, 0) + 1
        if self._necitatelne[smer] >= MAX_NECITATELNYCH:
            self.upozorni(f"necitatelne-{smer}", T_NEZROZUMITELNE)
        return "necitatelna_odpoved"

    def _citatelna(self, smer):
        self._necitatelne.pop(smer, None)
        self._vyriesene(f"necitatelne-{smer}")

    def _volaj(self, smer, metoda, cesta, data=None, vrat=(507,)):
        """Jedno volanie. Dočasnú chybu podľa tabuľky vybaví odstupom a skončí cez _Pockaj,
        chybu samotnej správy a kódy `vrat` vráti volajúcemu ako (kód, odpoveď)."""
        try:
            kod, telo = self.spoj.volaj(metoda, cesta, data)
        except ChybaKanala as e:
            self._odloz(smer)
            raise _Pockaj(e.druh) from None
        odp = _odpoved(telo)
        if kod in (200, 201):
            self._cakanie.pop(smer, None)
            self._spojene()
            self._vyriesene(f"pristup-{smer}", "prihlasenie")
            priznak = self.dovod()[1]
            if priznak in ("gateway_inactive", "agent_inactive") or (
                    priznak in ("channel_paused", "role_forbidden") and cesta == "/messages"):
                self._obnovene()
        elif kod not in vrat and (kod >= 500 or kod < 400 or kod in (401, 403, 404, 429)):
            self._odloz(smer, odp.get("retry_after") if kod == 429 else None)
            chyba = odp.get("error")
            znamy = kod == 403 and chyba in self.CHYBY_DOVODU and self._zisti_dovod(chyba)
            if kod in (401, 403, 404) and not znamy:
                self.upozorni(f"pristup-{smer}", T_PRISTUP)
            raise _Pockaj(f"http_{kod}")
        return kod, odp

    def _spojene(self):
        """Čas posledného úspešného spojenia, číta ho kontrola kroku 11-kanal."""
        teraz = _cas(self._teraz())
        # Najprv nový, potom staré preč: kontrola tak vždy nájde aspoň jeden a netreba transakciu.
        self.db.zmen("INSERT INTO kanal_pokusy (druh, cas) VALUES ('spojenie',%s)", teraz)
        self.db.zmen("DELETE FROM kanal_pokusy WHERE druh='spojenie' AND cas<%s", teraz)

    def _over_limit_pokusov(self):
        if self._pokusy("odoslanie", HODINA) >= MAX_POKUSOV_ZA_HODINU:
            raise _Pockaj("limit")

    def _post(self, cesta, data: bytes):
        self._over_limit_pokusov()
        self._zapis_pokus("odoslanie")
        return self._volaj("von", "POST", cesta, data)

    # --- kľúče Redima ---

    def _zneplatnene(self) -> set:
        return {r["kid"] for r in self.db.riadky("SELECT kid FROM kanal_zneplatnene_kluce")}

    def _bez_platneho_kluca(self) -> bool:
        return bool(self.kluce_redima) and set(self.kluce_redima) <= self._zneplatnene()

    def _precitaj_kluce(self):
        """GET /peers kľúč iba uberie, natrvalo. Vráti None, alebo dôvod, prečo odpoveď chýba."""
        if self._odlozene("kluce"):
            return "caka"
        try:
            _, odp = self._volaj("kluce", "GET", "/peers")
        except _Pockaj as e:
            return e.args[0]
        stavy = proto.stavy_klucov(odp, self.kluce_redima)
        if not stavy:  # bez jediného nášho kľúča sa nedá povedať, že sme odpovedi rozumeli
            if odp.get("peers") == [] and odp.get("revoked") == []:  # dôvod povie GET /me
                dovod = self._zisti_dovod("peers")
                if dovod:
                    self._citatelna("kluce")
                    self._odloz("kluce")
                    return dovod
            elif self.dovod()[1] == "peers":  # zoznamy už prázdne nie sú, starý dôvod neplatí
                self._obnovene()
            return self._necitatelna("kluce")
        self._citatelna("kluce")
        if self.dovod()[1] == "peers":
            self._obnovene()
        with self.db.transakcia():
            for kid in {k for k, zneplatneny in stavy.items() if zneplatneny} - self._zneplatnene():
                self.db.zmen("INSERT INTO kanal_zneplatnene_kluce (kid, zistene) VALUES (%s,%s)",
                             kid, _cas(self._teraz()))
            if self._bez_platneho_kluca():
                self.upozorni("zneplatnene_kluce", T_KLUCE)
            else:
                self._vyriesene("zneplatnene_kluce")
        self._kluce_overene = self._teraz()
        return None

    def _over_kluce(self):
        """Po spustení a potom dvakrát denne, pri prázdnej odpovedi aj častejšie. Vráti dôvod,
        prečo sa ešte nesmie prijímať: po spustení treba vedieť, či záloha nevrátila kľúč, ktorý
        už neplatí."""
        if self._kluce_overene is not None and timedelta(0) <= self._teraz() - self._kluce_overene \
                < timedelta(seconds=VEK_KLUCOV_S) and self.dovod()[1] != "peers":
            return None
        dovod = self._precitaj_kluce()
        return dovod if self._kluce_overene is None else None

    def _neoverene_kluce(self, dodavky) -> set:
        """Platné kid, ktorými Redimo podpisuje inak než doteraz a /peers ich teraz nepotvrdilo.
        Prvý kľúč vydania je hlavný, preto sa pred prvou správou čaká on."""
        podpisane = {_kid(d.get("envelope")) for d in dodavky if isinstance(d, dict)}
        doteraz = self._prud()["kluc_redima"] or next(iter(self.kluce_redima), None)
        ine = (podpisane & set(self.kluce_redima)) - self._zneplatnene() - {doteraz}
        return ine if ine and self._precitaj_kluce() else set()

    # --- návrh a schválenie ---

    def _detektory(self, riadok):
        if self._modul_kontroly is None:
            spec = importlib.util.spec_from_file_location("kardea_kontrola_udajov",
                                                          self.nastavenie.cesta_kontroly)
            modul = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(modul)
            except OSError:
                raise ChybaKanala("nastavenie", "kontrola údajov",
                                  "Kontrola údajov sa nenašla, bez nej nič neodíde.") from None
            self._modul_kontroly = modul
        return self._modul_kontroly.detektory_na_riadok(riadok, [])

    def skontroluj_udaje(self, telo):
        """Osobné údaje, tajomstvá a názvy domácnosti; nález pomenuje pole, nie hodnotu."""
        for pole, text in _texty(telo):
            for riadok in text.splitlines():
                nalezy = self._detektory(riadok)
                druh = nalezy[0][0] if nalezy else None
                if ENTITA_RE.search(riadok):
                    druh = "entita"
                elif SIETOVE_MENO_RE.search(riadok):
                    druh = "sietove_meno"
                elif self._mena and self._mena.search(_bez_diakritiky(riadok)):
                    druh = "meno_z_profilu"
                elif pole in ("subject", "text") and ODTLACOK_V_TEXTE_RE.search(riadok):
                    druh = "odtlacok"
                if druh:
                    raise ChybaKanala(druh, f"pole {pole}",
                                      "Odstráňte tento údaj z návrhu, inak neodíde.")

    def navrhni(self, akcia, telo, vlakno=None):
        """Skontroluje a uloží návrh, vráti jeho id. `vlakno` je slug alebo uuid existujúceho
        vlákna, napríklad pri doplnení otázky; inak vznikne nové."""
        if akcia not in proto.OD_DOMACNOSTI:
            raise ChybaKanala("neznama_akcia", "navrh",
                              f"Domácnosť posiela: {', '.join(sorted(proto.OD_DOMACNOSTI))}.")
        telo = {"text": None, **telo, "action": akcia, "needs_approval": False}
        try:
            proto.skontroluj_telo("request", telo)
            kanonicke = proto.canonical(telo).decode("utf-8")
        except proto.ChybaProtokolu as e:
            raise ChybaKanala("tvar", getattr(e, "pole", "telo"), str(e)) from None
        self.skontroluj_udaje(telo)
        slug, predmet, druh = proto.vlakno(akcia, self._nove_id())
        if vlakno is not None:
            r = self.db.jeden("SELECT slug FROM kanal_vlakna WHERE slug=%s OR id=%s", vlakno, vlakno)
            if r is None or r["slug"].split("-")[0] != slug.split("-")[0]:
                raise ChybaKanala("vlakno", "navrh", "Také vlákno pre túto akciu neexistuje.")
            slug = r["slug"]
        id = self._nove_id()
        with self.db.transakcia():
            self._zapis_vlakno(slug, predmet, druh)
            self._zapis_spravu(id, akcia, kanonicke, slug, None,
                               self.agent_podpory is not None and akcia in self.nastavenie.auto_schvalenie)
        return id

    def _zapis_vlakno(self, slug, predmet, druh):
        if not self.db.jeden("SELECT slug FROM kanal_vlakna WHERE slug=%s", slug):
            self.db.zmen("INSERT INTO kanal_vlakna (slug, predmet, druh) VALUES (%s,%s,%s)",
                         slug, predmet, druh)

    def _zapis_spravu(self, id, akcia, telo, vlakno, odpoved_na, schvalena):
        self.db.zmen(
            "INSERT INTO kanal_odchadzajuce (id, akcia, telo, telo_sha256, vlakno, odpoved_na,"
            " vytvorene) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            id, akcia, telo, _sha(telo), vlakno, odpoved_na, _cas(self._teraz()))
        if schvalena:
            self.schval(id, _sha(telo), "automat")

    def schval(self, id, telo_sha256, kto):
        """Schváli presné znenie. Platí pre odtlačok tela, nie pre obálku, preto sa správa
        smie podpísať nanovo bez nového schválenia. Druhé schválenie toho istého nič nemení."""
        neda_sa = ChybaKanala("stav", "schval", "Schváliť sa dá len existujúci neodoslaný návrh.")
        with self.db.transakcia():                          # služba ju medzitým nesmie odoslať, šla by druhýkrát
            r = self.db.jeden("SELECT * FROM kanal_odchadzajuce WHERE id=%s", id)
            if r is None or r["stav"] not in ("navrh", "schvalena"):
                raise neda_sa
            if not telo_sha256 == r["telo_sha256"] == _sha(r["telo"]):
                raise ChybaKanala("odtlacok", "schval", "Schvaľované znenie sa líši od uloženého návrhu.")
            if r["stav"] == "schvalena" and self._bez_schvalenia(r) and kto and kto != "automat":
                if r["seq"] is not None or self.db.zmen(
                        "UPDATE kanal_odchadzajuce SET schvalil=%s, schvalene=%s, schvalene_sha256=%s"
                        " WHERE id=%s AND stav='schvalena' AND seq IS NULL AND telo_sha256=%s"
                        " AND (schvalil='automat' OR schvalil IS NULL OR schvalil='')",
                        kto, _cas(self._teraz()), telo_sha256, id, telo_sha256) != 1:
                    raise neda_sa
                return
            if r["stav"] == "navrh" and self.db.zmen(
                    "UPDATE kanal_odchadzajuce SET stav='schvalena', schvalene_sha256=%s, schvalil=%s, schvalene=%s,"
                    " chyba=NULL WHERE id=%s AND stav='navrh'", telo_sha256, kto, _cas(self._teraz()), id) != 1:
                raise neda_sa

    # --- odosielanie ---

    def _odosielanie(self):
        """Od výberu správy po spracovanie odpovede. Dva procesy by tú istú správu poslali a pri zrážke čísel ju obaja
        prečíslovali, čísla by potom nesedeli."""
        return self.db.vyhradne(f"odosielanie-{self.projekt}")

    def odosli_dalsiu(self):
        """Pošle najviac jednu správu. Rozoslaná má prednosť a ide v tej istej obálke; po obnove
        Redima je ich viac a idú od najnižšieho čísla."""
        with self._odosielanie():
            return self._odosli_dalsiu()

    def _bez_schvalenia(self, r):
        # Staršie automatické výsledky neobnovuj ani pri opakovaní po návrate k zálohe.
        # Ping je potvrdenie protokolu, nevytvára ho používateľ.
        return (self.agent_podpory is None and r["akcia"] != "ping"
                and (not r["schvalil"] or r["schvalil"] == "automat"))

    def _odosli_dalsiu(self):
        stoji = self._stoji()
        if stoji:
            return stoji
        if self._prud()["zastavene"]:
            return {"chyba": "zastavene"}
        if self._odlozene("von"):
            return {"chyba": "caka"}
        r = (self.db.jeden("SELECT * FROM kanal_odchadzajuce WHERE stav='odosiela' ORDER BY seq")
             or self._vyber_schvalenu())
        if r is None:
            return None
        if self._bez_schvalenia(r):
            # Pri zosúladení sa aj stará automatická správa vráti do radu s číslom.
            # Nevracaj počítadlo. Odmietnutie a obsadenie medzery patria do jedného zápisu.
            if r["stav"] == "odosiela" and r["seq"] is not None:
                with self.db.transakcia():
                    if self.db.zmen(
                            "UPDATE kanal_odchadzajuce SET stav='odmietnuta', seq=NULL, obalka=NULL,"
                            " chyba='chyba_schvalenie' WHERE id=%s AND stav='odosiela' AND seq=%s"
                            " AND (schvalil IS NULL OR schvalil='' OR schvalil='automat')",
                            r["id"], r["seq"]) == 1:
                        self._obsad(r["seq"])
                        return {"id": r["id"], "stav": "odmietnuta", "chyba": "chyba_schvalenie"}
            return {"id": r["id"], "chyba": "chyba_schvalenie"}
        if _sha(r["telo"]) != r["schvalene_sha256"]:
            self._uvolni(r, "odoslana" if self._uz_raz_odisla(r) else "navrh", "zmenene_po_schvaleni")
            return {"id": r["id"], "chyba": "zmenene_po_schvaleni"}
        if self._pri_zosuladeni(r) and not self._pusti_limit_znova(r["akcia"]):
            return {"id": r["id"], "chyba": "limit"}
        try:
            if r["stav"] == "schvalena" or r["obalka"] is None:
                vlakno = self._id_vlakna(r["vlakno"]) or self._zaloz_vlakno(r["vlakno"])
                self._over_limit_pokusov()  # obálka nesmie čakať s už doplneným časom
                if r["seq"] is None:
                    self._over_cislo(vlakno)
                r = self._podpis(r, vlakno, r["seq"] or self._prud()["dalsie_seq"], r["chyba"])
            kod, odp = self._post("/messages", r["obalka"].encode("utf-8"))
            if kod in (200, 201):
                self._odoslana(r)
            else:
                self._chyba_spravy(r, kod, odp)
        except _Pockaj as e:
            return {"id": r["id"], "chyba": e.args[0]}
        r = self.db.jeden("SELECT * FROM kanal_odchadzajuce WHERE id=%s", r["id"])
        return {k: r[k] for k in ("id", "stav", "seq", "chyba") if r[k] is not None}

    def _pusti_limit_sprav(self) -> bool:
        za_den = (self._za(DEN, "kanal_odchadzajuce WHERE odoslane")
                  + self._za(DEN, "kanal_prijate WHERE prijate"))
        za_hodinu = self._za(HODINA, "kanal_odchadzajuce WHERE odoslane")
        return za_den < MAX_SPRAV_ZA_DEN and za_hodinu < MAX_ODOSLANYCH_ZA_HODINU

    def _pusti_limit_akcie(self, akcia) -> bool:
        pocet, okno = LIMITY_AKCII.get(akcia, (MAX_SPRAV_ZA_DEN, DEN))
        return self._za(okno, "kanal_odchadzajuce WHERE akcia=%s AND odoslane", akcia) < pocet

    def _pusti_limit_znova(self, akcia) -> bool:
        """Limity platia aj po obnove Redima, okrem hodinového pre technický stav."""
        return self._pusti_limit_sprav() and (akcia == "stav.technicky" or self._pusti_limit_akcie(akcia))

    def _vyber_schvalenu(self):
        """Najstaršia schválená, ktorú teraz pustia limity; ostatné nezdrží."""
        if not self._pusti_limit_sprav():
            return None
        nove_vlakna = self._za(DEN, "kanal_vlakna WHERE zalozene") < MAX_VLAKIEN_ZA_DEN
        for r in self.db.riadky("SELECT * FROM kanal_odchadzajuce WHERE stav='schvalena'"
                                " ORDER BY vytvorene, id"):
            if self._bez_schvalenia(r):
                continue
            if (self._pusti_limit_akcie(r["akcia"])
                    and (nove_vlakna or self._id_vlakna(r["vlakno"]))):
                return r
        return None

    def _id_vlakna(self, vlakno):
        if proto.UUID_RE.fullmatch(vlakno):
            return vlakno
        return self.db.jeden("SELECT id FROM kanal_vlakna WHERE slug=%s", vlakno)["id"]

    def _zaloz_vlakno(self, slug):
        if self._za(DEN, "kanal_vlakna WHERE zalozene") >= MAX_VLAKIEN_ZA_DEN:
            raise _Pockaj("limit")
        v = self.db.jeden("SELECT * FROM kanal_vlakna WHERE slug=%s", slug)
        kod, odp = self._post(f"/projects/{self.projekt}/threads", proto.canonical({
            "slug": slug, "subject": v["predmet"], "kind": v["druh"],
            "agent": self.nastavenie.agent, "task_id": None, "milestone_id": None}))
        if kod not in (200, 201):
            self._zastav(odp.get("error"))
            raise _Pockaj("zastavene")
        vlakno = odp.get("thread")
        id = vlakno.get("id") if isinstance(vlakno, dict) else None
        if not isinstance(id, str) or not proto.UUID_RE.fullmatch(id):
            self._odloz("von")
            raise _Pockaj("necitatelna_odpoved")
        self.db.zmen("UPDATE kanal_vlakna SET id=%s, zalozene=%s WHERE slug=%s",
                     id, _cas(self._teraz()), slug)
        return id

    def _adresa(self, r) -> dict:
        """Kto posiela a komu. Na ping odpovedá program, nie agent."""
        return {"from": self.projekt, "to": "side:redimo",
                "agent": None if r["odpoved_na"] else self.nastavenie.agent}

    def _obalka(self, r, vlakno, seq) -> dict:
        odpoved_na = r["odpoved_na"]
        return proto.zabal({
            "id": r["id"], "ts": self._teraz().astimezone(timezone.utc).isoformat(timespec="seconds"),
            **self._adresa(r), "project": self.projekt, "thread": vlakno,
            "type": "response" if odpoved_na else "request", "priority": "info",
            "reply_to": odpoved_na, "seq": seq, "body": proto.nacitaj_prisne(r["telo"]),
        }, self.podpisovy)

    def _over_cislo(self, vlakno):
        """Po spustení a vždy, keď číslo v databáze nie je to, na ktorom sme skončili: databáza zo zálohy by novej správe dala
        číslo, ktoré už raz patrilo inej. Aké číslo Redimo čaká, povie len pri odmietnutí, preto dostane skúšku spojenia
        s číslom, ktoré prijať nemôže. Nižšie číslo znamená obnovu Redima a vybaví sa pri správe samej. Podpora má na obnovu
        vlastný postup."""
        dalsie = self._prud()["dalsie_seq"]
        if self._cislo_overene == dalsie or self.agent_podpory is not None:
            return
        _, odp = self._post("/messages", proto.canonical(self._obalka(
            {"id": self._nove_id(), "odpoved_na": None, "telo": TELO_PINGU}, vlakno, proto.MAX_CISLO)))
        ocakavane = odp.get("expected_seq")
        if odp.get("error") != "seq_conflict" or type(ocakavane) is not int or not 0 < ocakavane < proto.MAX_CISLO:
            return                          # číslo nepovedalo; ak nesedí, ukáže sa to pri správe
        if ocakavane > dalsie:
            with self.db.transakcia():
                self._precisluj(ocakavane - dalsie)
                self.upozorni("obnova", T_OBNOVA)
        self._cislo_overene = max(ocakavane, dalsie)

    def _podpis(self, r, vlakno, seq, chyba):
        """Prevzatie čísla, podpis a zmena stavu v jednej transakcii."""
        obalka = self._obalka(r, vlakno, seq)
        with self.db.transakcia():
            self.db.zmen("UPDATE kanal_prud SET dalsie_seq=%s WHERE projekt=%s AND dalsie_seq<=%s",
                         seq + 1, self.projekt, seq)
            if self.db.zmen("UPDATE kanal_odchadzajuce SET stav='odosiela', seq=%s, obalka=%s,"
                            " chyba=%s WHERE id=%s AND stav=%s", seq,
                            proto.canonical(obalka).decode("utf-8"), chyba, r["id"], r["stav"]) != 1:
                raise _Pockaj("spracuva_iny_program")
        if self._cislo_overene == seq:
            self._cislo_overene = seq + 1
        return self.db.jeden("SELECT * FROM kanal_odchadzajuce WHERE id=%s", r["id"])

    def _odoslana(self, r):
        with self.db.transakcia():
            self.db.zmen("UPDATE kanal_odchadzajuce SET stav='odoslana', odoslane=%s, chyba=NULL"
                         " WHERE id=%s", _cas(self._teraz()), r["id"])
            self._vyriesene("obnova", "hodiny", "caka_odpoved")
            self._dokonci_zosuladenie()

    def _uvolni(self, r, stav, chyba=None):
        """Zmení stav správy a jej číslo prenechá ďalšej. Číslo, ktoré už raz odišlo, má za
        sebou ďalšie, preto ho hneď obsadí ping."""
        uz_odisla = self._uz_raz_odisla(r)
        with self.db.transakcia():
            if r["seq"] is not None:
                self.db.zmen("UPDATE kanal_prud SET dalsie_seq=%s WHERE projekt=%s AND dalsie_seq=%s",
                             r["seq"], self.projekt, r["seq"] + 1)
            self.db.zmen("UPDATE kanal_odchadzajuce SET stav=%s, seq=NULL, chyba=%s WHERE id=%s",
                         stav, chyba, r["id"])
            if uz_odisla:
                self._obsad(r["seq"])
            self._dokonci_zosuladenie()

    # --- balík s doplnkom ---

    def ponukni_balik(self, doplnok, params, podmienky_sha256):
        """Návrh ponuky archívu, ktorý už leží v `ponuky`. Vráti (id správy, stav): opakovanie toho
        istého nič nezdvojí a starší neschválený návrh toho doplnku nahradí."""
        odtlacok = params["odtlacok"]
        r = self.db.jeden("SELECT b.stav AS balik, b.podmienky_sha256, o.id, o.stav, o.telo FROM kanal_baliky b"
                          " LEFT JOIN kanal_odchadzajuce o ON o.id=b.sprava WHERE b.odtlacok=%s", odtlacok)
        if r and r["balik"] == "nahrany":
            return r["id"], "nahrany"
        if r and r["balik"] == "odmietnuty":
            raise ChybaKanala("odmietnuty", "ponuka", "Tento balík už Redimo neprijalo. Opravte doplnok, zvýšte jeho "
                              "verziu a ponúknite ho znova.")
        if r and r["balik"] == "caka" and r["stav"] in ("navrh", "schvalena", "odosiela", "odoslana"):
            rovnaky = (r["podmienky_sha256"] == podmienky_sha256
                       and proto.nacitaj_prisne(r["telo"])["params"] == params)
            if r["stav"] != "navrh" or rovnaky:
                return r["id"], r["stav"]
        with self.db.transakcia():
            self.db.zmen("UPDATE kanal_odchadzajuce SET stav='odmietnuta', chyba='nahradena' WHERE stav='navrh'"
                         " AND id IN (SELECT sprava FROM kanal_baliky WHERE doplnok=%s)", doplnok)
            id = self.navrhni("balik.ponuka", {"subject": "Doplnok", "params": params})
            self.db.zmen("DELETE FROM kanal_baliky WHERE odtlacok=%s", odtlacok)
            self.db.zmen("INSERT INTO kanal_baliky (odtlacok, doplnok, sprava, podmienky_sha256, zmenene)"
                         " VALUES (%s,%s,%s,%s,%s)", odtlacok, doplnok, id, podmienky_sha256, _cas(self._teraz()))
        return id, "navrh"

    def prehlad_balika(self, sprava):
        """Čo človek pred schválením ponuky uvidí: súbory, veľkosť, odtlačok, licenciu, podmienky
        a poďakovanie. Číta sa z archívu, ktorý naozaj odíde."""
        params = proto.nacitaj_prisne(sprava["telo"])["params"]
        r = self.db.jeden("SELECT * FROM kanal_baliky WHERE sprava=%s", sprava["id"])
        odtlacok = params["odtlacok"]
        archiv = r and _overeny_subor(self.ponuky / f"{odtlacok}.tar.gz", odtlacok)
        podmienky = r and _overeny_subor(self.ponuky / f"podmienky-{r['podmienky_sha256']}.md", r["podmienky_sha256"])
        if not archiv or not podmienky or len(archiv) != params["velkost"] or r["odtlacok"] != odtlacok:
            raise ChybaKanala("balik", "ponuka", "Archív alebo podmienky k tejto ponuke chýbajú, prípadne sa zmenili. "
                              "Ponúknite doplnok znova: bin/domov balik <meno> --ponuknut.")
        subory, popis = _obsah_archivu(archiv)
        return "\n".join([
            f"Doplnok {params['nazov']} {params['verzia']}, {len(archiv)} bajtov, {len(subory)} súborov",
            *(f"  {velkost:>8}  {meno}" for meno, velkost in subory),
            f"Odtlačok archívu: {odtlacok}", f"Licencia: {popis['licencia']}",
            f"Uviesť domácnosť pri poďakovaní: {'áno' if params['uviest_meno'] else 'nie'}",
            f"Podmienky pre prispievateľov, verzia {params['suhlas']}:", "",
            podmienky.decode("utf-8").rstrip(), ""])

    def nahraj_balik(self):
        """Po odoslanej ponuke nahrá jej archív, najviac jeden za cyklus. Hotový stav platí pre to
        prijatie ponuky, po ktorom vznikol, preto sa nič nenahráva dvakrát."""
        if self._stoji():
            return None
        for r in self.db.riadky(
                "SELECT b.*, o.odoslane FROM kanal_baliky b JOIN kanal_odchadzajuce o ON o.id=b.sprava"
                " WHERE o.stav='odoslana' AND (b.prijatie IS NULL OR b.prijatie<>o.odoslane)"
                " ORDER BY o.odoslane, b.odtlacok"):
            if not self._odlozene(f"balik-{r['odtlacok']}"[:40]):
                return self._nahraj(r)
        return None

    def _nahraj(self, r):
        odtlacok, smer = r["odtlacok"], f"balik-{r['odtlacok']}"[:40]
        if str(r["odoslane"]) <= _cas(self._teraz() - timedelta(seconds=CAS_NA_NAHRATIE)):
            return self._stav_balika(r, "zmeskany", r["kod"], T_BALIK_ZMESKANY)
        archiv = _overeny_subor(self.ponuky / f"{odtlacok}.tar.gz", odtlacok)
        if archiv is None:
            self._odloz(smer)
            self.upozorni(f"archiv-{odtlacok[:40]}", T_BALIK_ARCHIV)
            return {"balik": r["doplnok"], "chyba": "archiv"}
        try:
            kod, odp = self._volaj(smer, "PUT", f"/packages/{odtlacok}", archiv, vrat=(404,))
        except _Pockaj as e:
            self._kod_balika(r, e.args[0])
            return {"balik": r["doplnok"], "chyba": e.args[0]}
        if kod == 404:  # Redimo ponuku u seba ešte nemá
            self._odloz(smer)
            self._kod_balika(r, "http_404")
            return {"balik": r["doplnok"], "chyba": "http_404"}
        if kod in (200, 201):
            return self._stav_balika(r, "nahrany", None)
        druh = odp.get("error")
        return self._stav_balika(r, "odmietnuty", druh if proto.KOD(druh) else f"http_{kod}", T_BALIK_ODMIETNUTY)

    def _kod_balika(self, r, kod):
        self.db.zmen("UPDATE kanal_baliky SET kod=%s, zmenene=%s WHERE odtlacok=%s",
                     kod, _cas(self._teraz()), r["odtlacok"])

    def _stav_balika(self, r, stav, kod, text=None):
        """Konečný stav pre toto prijatie ponuky; človeku sa v tej istej transakcii povie, čo má urobiť."""
        with self.db.transakcia():
            self.db.zmen("UPDATE kanal_baliky SET stav=%s, prijatie=%s, kod=%s, zmenene=%s WHERE odtlacok=%s",
                         stav, r["odoslane"], kod, _cas(self._teraz()), r["odtlacok"])
            self._vyriesene(f"archiv-{r['odtlacok'][:40]}", "pristup-" + f"balik-{r['odtlacok']}"[:40])
            if text:
                self._povedz(text)
        return {"balik": r["doplnok"], "stav": stav}

    # --- obnova Redima zo zálohy ---
    # Správy, ktoré Redimo stratilo, dostanú znova stav odosiela a prázdny čas odoslania, takže
    # sa nerátajú do limitov. Ďalej idú bežnou cestou po jednej a postup prežije reštart.

    def _pri_zosuladeni(self, r) -> bool:
        do = self._prud()["zosuladit_do"]
        return do is not None and r["seq"] is not None and r["seq"] <= do

    def _uz_raz_odisla(self, r) -> bool:
        """Správa s číslom zosuladit_do je tá, pri ktorej sa na obnovu prišlo; ešte neodišla."""
        return self._pri_zosuladeni(r) and r["seq"] < self._prud()["zosuladit_do"]

    odoslane_overene = None

    def _zistena_obnova(self):
        """Redimo sa vrátilo k staršej zálohe. Strana podpory to povie aj ostatným domácnostiam."""

    def over_odoslane(self) -> bool:
        """Pošle poslednú odoslanú správu ešte raz v tej istej obálke. Redimo, ktoré ju má, to len potvrdí. Ktoré ju nemá,
        sa vrátilo k zálohe a správa ide znova bežnou cestou, inak by sa jej strata ukázala, až keď niečo pošleme.
        Vráti, či sa niečo posielalo."""
        with self._odosielanie():
            return self._over_odoslane()

    def _over_odoslane(self) -> bool:
        r = self.db.jeden("SELECT * FROM kanal_odchadzajuce WHERE stav='odoslana' AND obalka IS NOT NULL"
                          " AND seq IS NOT NULL ORDER BY seq DESC")
        caka = self.db.jeden("SELECT id FROM kanal_odchadzajuce WHERE stav IN ('schvalena','odosiela')")
        if self._stoji() or self._prud()["zastavene"] or self._odlozene("von") or caka:  # čo čaká, to ukáže samo
            return False
        self.odoslane_overene = self._teraz()
        if r is None:
            return False
        if self._bez_schvalenia(r) or _sha(r["telo"]) != r["schvalene_sha256"]:
            return False
        self._zapis_pokus("overenie")
        with contextlib.suppress(_Pockaj):
            _, odp = self._post("/messages", r["obalka"].encode("utf-8"))
            if odp.get("error") in NEMA_JU:
                with self.db.transakcia():
                    self.db.zmen("UPDATE kanal_prud SET zosuladit_do=%s WHERE projekt=%s", r["seq"], self.projekt)
                    self.db.zmen("UPDATE kanal_odchadzajuce SET stav='odosiela', obalka=NULL, odoslane=NULL WHERE id=%s",
                                 r["id"])
                self._zistena_obnova()
        return True

    def _over_po_tichu(self):
        """Raz za deň, v ktorom sme nič neposlali. Bez toho by otázka, ktorú Redimo stratilo, čakala na odpoveď navždy."""
        if not self._za(DEN, "kanal_odchadzajuce WHERE odoslane") and not self._pokusy("overenie", DEN):
            self.over_odoslane()

    def _posli_znova(self, r, od):
        """Vráti do radu všetky odoslané správy od čísla, ktoré Redimo čaká."""
        self._zistena_obnova()
        if od < self.db.jeden("SELECT MIN(seq) AS seq FROM kanal_odchadzajuce")["seq"]:
            self._zastav("seq_conflict", T_STARSIE_REDIMO)
            return
        if not self._pri_zosuladeni(r):
            self.db.zmen("UPDATE kanal_prud SET zosuladit_do=%s WHERE projekt=%s", r["seq"], self.projekt)
        self.db.zmen("UPDATE kanal_odchadzajuce SET stav='odosiela', obalka=NULL, odoslane=NULL,"
                     " caka_od=NULL, vlakno_vymenene=0, chyba=NULL WHERE seq>=%s", od)
        self._podpis_nanovo(r, "seq_conflict")
        if not self.db.jeden("SELECT id FROM kanal_odchadzajuce WHERE seq=%s", od):
            self._obsad(od)

    def _obsad(self, seq):
        """Číslo, ku ktorému už nemáme text, obsadí ping s novým id. Ak druhá strana pôvodnú
        správu pozná, odmietne ho ako replay a je to v poriadku."""
        slug, predmet, druh = proto.vlakno("ping", "")
        self._zapis_vlakno(slug, predmet, druh)
        id = self._nove_id()
        self._zapis_spravu(id, "ping", TELO_PINGU, slug, None, True)
        if self.db.zmen("UPDATE kanal_odchadzajuce SET stav='odosiela', seq=%s WHERE id=%s", seq, id) != 1:
            raise _Pockaj("spracuva_iny_program")

    def _precisluj(self, o_kolko):
        """Redimo je ďalej než my: rozoslané správy dostanú vyššie čísla, id sa nemení."""
        for r in self.db.riadky("SELECT id, seq FROM kanal_odchadzajuce WHERE stav='odosiela'"
                                " ORDER BY seq DESC"):  # od konca, číslo je v tabuľke len raz
            self.db.zmen("UPDATE kanal_odchadzajuce SET seq=%s, obalka=NULL, chyba='seq_conflict'"
                         " WHERE id=%s", r["seq"] + o_kolko, r["id"])
        self.db.zmen("UPDATE kanal_prud SET dalsie_seq=dalsie_seq+%s, zosuladit_do=zosuladit_do+%s"
                     " WHERE projekt=%s", o_kolko, o_kolko, self.projekt)

    def _dokonci_zosuladenie(self):
        do = self._prud()["zosuladit_do"]
        if do is not None and not self.db.jeden(
                "SELECT id FROM kanal_odchadzajuce WHERE stav='odosiela' AND seq<=%s", do):
            self.db.zmen("UPDATE kanal_prud SET zosuladit_do=NULL WHERE projekt=%s", self.projekt)
            self._povedz(T_ZOSULADENE)

    def _zastav(self, dovod, text=T_ZASTAVENE):
        with self.db.transakcia():
            self.db.zmen("UPDATE kanal_prud SET zastavene=%s WHERE projekt=%s",
                         dovod if proto.KOD(dovod) else "neznama_chyba", self.projekt)
            self.upozorni("zastavene", text)

    def _chyba_spravy(self, r, kod, odp):
        """Riadky tabuľky „Čo robiť pri chybe“, ktoré sa týkajú jednej správy."""
        druh, ocakavane, pole = odp.get("error"), odp.get("expected_seq"), odp.get("field")
        zosuladenie = self._pri_zosuladeni(r)
        vypln = zosuladenie and r["akcia"] == "ping" and r["odpoved_na"] is None
        with self.db.transakcia():
            if druh == "seq_conflict" and type(ocakavane) is int \
                    and r["seq"] < ocakavane <= proto.MAX_CISLO:
                self._precisluj(ocakavane - r["seq"])
                if not zosuladenie:
                    self.upozorni("obnova", T_OBNOVA)
            elif druh == "seq_conflict" and type(ocakavane) is int and 0 < ocakavane < r["seq"]:
                self._posli_znova(r, ocakavane)
            elif druh == "duplicate_conflict":
                if not zosuladenie:  # inak vieme, že ju Redimo má práve pod týmto číslom
                    self._uvolni(r, "odoslana")
                self._odoslana(r)
            elif druh == "reply_invalid":
                self._podpis_nanovo(r, druh)
                self._cakaj_na_povodnu(r)
            elif druh in ("thread_closed", "thread_unknown"):
                if r["vlakno_vymenene"] or not self._vymen_vlakno(r, druh):
                    self._zastav(druh)
            elif druh == "ts_out_of_window":
                self._podpis_nanovo(r, druh)
                if r["chyba"] == druh:
                    self._odloz("von")
                    self.upozorni("hodiny", T_HODINY)
            elif not vypln and (  # odmietnutý ping by nahradil zasa len ping, preto rad zastaví
                    kod == 413 or druh in ("params_invalid", "dlp_rejected", "action_unknown")):
                dovod = druh if proto.KOD(druh) else "privelka"
                if isinstance(pole, str) and re.fullmatch(r"[a-z0-9_.\[\]]{1,40}", pole):
                    dovod += f": {pole}"
                self._uvolni(r, "odmietnuta", dovod)
                self._povedz(T_OSOBNY_UDAJ if druh == "dlp_rejected" else T_NEPRIJATA)
            else:
                self._zastav(druh)

    def _podpis_nanovo(self, r, chyba):
        """Zahodí odmietnutú obálku. Nová s tým istým id a číslom sa podpíše až tesne pred
        odoslaním, aby po odstupe nemala starý čas."""
        self.db.zmen("UPDATE kanal_odchadzajuce SET obalka=NULL, chyba=%s WHERE id=%s",
                     chyba, r["id"])

    def _cakaj_na_povodnu(self, r):
        """Redimo ešte nemá správu, na ktorú odpovedáme. Číslo aj poradie ostávajú."""
        self._odloz("von")
        teraz = self._teraz()
        self.db.zmen("UPDATE kanal_odchadzajuce SET caka_od=%s WHERE id=%s AND caka_od IS NULL",
                     _cas(teraz), r["id"])
        if self.db.jeden("SELECT id FROM kanal_odchadzajuce WHERE id=%s AND caka_od<=%s",
                         r["id"], _cas(teraz - timedelta(seconds=HODINA))):
            self.upozorni("caka_odpoved", T_CAKA_ODPOVED)

    def _vymen_vlakno(self, r, chyba) -> bool:
        """Po thread_closed pripraví nové vlákno, po thread_unknown to isté; založí sa pri
        ďalšom odosielaní. False = za uzavreté sa hlási stále vlákno, chyba je u Redima."""
        stare = self.db.jeden("SELECT slug FROM kanal_vlakna WHERE slug=%s OR id=%s",
                              r["vlakno"], r["vlakno"])
        if chyba == "thread_closed" and stare and stare["slug"] in proto.STALE_SLUGY.values():
            return False
        slug, predmet, druh = proto.vlakno(r["akcia"], self._nove_id())
        if chyba == "thread_unknown" and stare:
            slug = stare["slug"]
            self.db.zmen("UPDATE kanal_vlakna SET id=NULL, zalozene=NULL WHERE slug=%s", slug)
        else:  # nový slug; odpoveď na ping z cudzieho vlákna ide do stáleho vlákna stav
            self._zapis_vlakno(slug, predmet, druh)
        # Pri otázkach patrí do toho istého miestneho rozhovoru aj história.
        # Skutočné vlákno odoslanej správy ostáva v jej podpísanej obálke.
        if slug != r["vlakno"]:
            self.db.zmen("UPDATE kanal_odchadzajuce SET vlakno=%s WHERE vlakno=%s"
                         " AND (stav IN ('navrh','schvalena','odosiela') OR akcia='podpora.otazka')", slug, r["vlakno"])
        self.db.zmen("UPDATE kanal_odchadzajuce SET vlakno_vymenene=1 WHERE id=%s", r["id"])
        self._podpis_nanovo(r, chyba)
        return True

    def pokracuj(self):
        """Človek spustí zastavený rad. Čakajúca správa sa podpíše nanovo s tým istým id
        a číslom; ak predsa už odišla, Redimo ID ju spozná."""
        with self._odosielanie():
            if not self._prud()["zastavene"]:
                return None
            with self.db.transakcia():
                self.db.zmen("UPDATE kanal_prud SET zastavene=NULL WHERE projekt=%s", self.projekt)
                self.db.zmen("UPDATE kanal_odchadzajuce SET obalka=NULL, chyba=NULL,"
                             " vlakno_vymenene=0 WHERE stav='odosiela'")
                self._vyriesene("zastavene")
            return self.odosli_dalsiu()

    # --- prijatie ---

    def prijmi(self):
        """Stiahne čakajúce správy, každú overí a uloží, až potom ich potvrdí."""
        stoji = self._stoji()
        if stoji:
            return stoji
        if self._odlozene("dnu") or self._pokusy("inbox", 10):
            return {"chyba": "caka"}
        dovod = self._over_kluce()
        if dovod or self._bez_platneho_kluca():
            return {"chyba": dovod or "zneplatnene_kluce"}
        self._zapis_pokus("inbox")
        try:
            _, odp = self._volaj("dnu", "GET", "/inbox?limit=50")
        except _Pockaj as e:
            return {"chyba": e.args[0]}
        dodavky = odp.get("deliveries")
        if not isinstance(dodavky, list):
            return {"chyba": self._necitatelna("dnu")}
        self._citatelna("dnu")
        neoverene = self._neoverene_kluce(dodavky)
        if self._bez_platneho_kluca():
            return {"chyba": "zneplatnene_kluce"}
        spravy, potvrdenia = [], []
        for d in dodavky:
            try:
                vysledok, potvrdenie = self._uloz_dodavku(d["envelope"], neoverene)
                if potvrdenie:
                    potvrdenia.append((str(d["delivery_id"]), potvrdenie))
            except Exception as e:  # chyba jednej správy nezastaví ostatné; nepotvrdená príde znova
                vysledok = {"vysledok": "chyba", "dovod": type(e).__name__}
            spravy.append(vysledok)
        for delivery_id, potvrdenie in potvrdenia:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", delivery_id):
                continue
            try:
                self.spoj.volaj("POST", f"/inbox/{delivery_id}/receipts", proto.canonical(potvrdenie))
            except ChybaKanala:
                break  # sieť vypadla; nepotvrdené prídu znova a potvrdia sa vtedy
        return {"spravy": spravy, "viac": odp.get("more") is True}

    def _uloz_dodavku(self, obalka, neoverene=frozenset()):
        """Overí a uloží jednu obálku; vráti (výsledok, telo potvrdenia alebo None)."""
        def ulozene(stlpec, id):
            r = self.db.jeden("SELECT * FROM kanal_prijate WHERE id=%s", id)
            return r and r[stlpec]

        v = proto.over(
            obalka, self.kluce_redima, self._teraz(), self.projekt,
            ocakavane_seq=self._prud()["posledne_prijate"] + 1,
            videne=lambda id: ulozene("obsah_sha256", id), prijate_seq=self._cislo_prislo,
            zneplatnene=self._zneplatnene(), agent_podpory=self.agent_podpory)
        if _kid(obalka) in neoverene:
            return {"vysledok": "nepotvrdena", "dovod": "kluc_sa_overuje"}, None
        if v.stav == "nepotvrdena":
            self.upozorni("neznamy_kluc", T_NEZNAMY_KLUC)
            return {"vysledok": "nepotvrdena", "dovod": v.dovod}, None
        dovod = ulozene("dovod", obalka["id"]) if v.stav == "zname" else v.dovod
        if v.stav in ("nova", "medzera") or v.spotrebuje:
            self._uloz_prijatu(obalka, dovod)
        elif v.stav == "zname":
            self._zapis_znamu(obalka)
        if dovod:
            return ({"vysledok": "odmietnuta", "dovod": dovod},
                    {"state": "rejected", "reason_code": dovod})
        return {"id": obalka["id"], "vysledok": v.stav, "seq": obalka["seq"]}, {"state": "delivered"}

    def _cislo_prislo(self, seq):
        return self.db.jeden("SELECT id FROM kanal_prijate WHERE seq=%s", seq)

    def _zapis_prijatu(self, obalka, id, akcia, telo, stav, dovod=None):
        self.db.zmen(
            "INSERT INTO kanal_prijate (id, seq, akcia, telo, vlakno, odpoved_na, stav, dovod,"
            " obsah_sha256, prijate) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            id, obalka["seq"], akcia, telo, obalka["thread"], obalka["reply_to"], stav, dovod,
            proto.odtlacok_obsahu(obalka), _cas(self._teraz()))
        self._posun()

    def _uloz_prijatu(self, obalka, dovod):
        telo = obalka["body"]
        with self.db.transakcia():
            self._zapis_prijatu(obalka, obalka["id"], "" if dovod else proto.akcia_tela(telo),
                                proto.canonical(telo).decode("utf-8"),
                                "odmietnuta" if dovod else "ulozena", dovod)
            self._zapis_kluc(obalka["kid"])
            self._vyriesene("neznamy_kluc")

    def _zapis_znamu(self, obalka):
        """Obsah už máme. Ak prišiel pod novým číslom, aj to číslo sa ráta za prijaté."""
        with self.db.transakcia():
            self._zapis_kluc(obalka["kid"])
            if obalka["seq"] > self._prud()["posledne_prijate"] and not self._cislo_prislo(obalka["seq"]):
                self._zapis_prijatu(obalka, f"cislo-{obalka['seq']}", "", "{}", "spracovana")

    def _zapis_kluc(self, kid):
        """Ktorým kľúčom Redimo podpisuje; zmenu vždy najprv potvrdí /peers."""
        if self._prud()["kluc_redima"] != kid:
            self.db.zmen("UPDATE kanal_prud SET kluc_redima=%s WHERE projekt=%s", kid, self.projekt)

    def _posun(self, preskocit=()):
        """Spracuje uložené správy v poradí, kým čísla nadväzujú alebo sa smú preskočiť."""
        povodne = posledne = self._prud()["posledne_prijate"]
        with self.db.transakcia():
            while True:
                r = self.db.jeden("SELECT * FROM kanal_prijate WHERE seq=%s", posledne + 1)
                if r is None and posledne + 1 not in preskocit:
                    break
                posledne += 1
                if r is not None and r["stav"] == "ulozena":
                    self._spracuj(r)
            if posledne != povodne:
                self.db.zmen("UPDATE kanal_prud SET posledne_prijate=%s, medzera_od=NULL"
                             " WHERE projekt=%s", posledne, self.projekt)
                self._vyriesene("medzera")

    def _spracuj(self, r):
        """Prijatá správa je údaj. Človeku sa povie, že prišla; odpovedá sa len na ping."""
        self.db.zmen("UPDATE kanal_prijate SET stav='spracovana' WHERE id=%s", r["id"])
        telo = proto.nacitaj_prisne(r["telo"])
        if r["akcia"] == "podpora.odpoved":
            self._povedz(T_ODPOVED)
            # V tej istej transakcii. Home Assistant môže byť pri prijatí nedostupný.
            self.db.zmen("INSERT INTO kanal_upozornenia (kluc, text) VALUES (%s,%s)", f"odpoved-{r['seq']}", T_ODPOVED)
        elif r["akcia"] == "vydanie.oznam":
            verzia = telo["params"]["verzia"]
            self.upozorni(f"vydanie-{verzia}", T_VYDANIE.format(verzia))
        elif r["akcia"] == "ping" and "action" in telo and not self._za(
                10 * MINUTA, "kanal_odchadzajuce WHERE akcia='ping' AND odpoved_na IS NOT NULL"
                " AND vytvorene"):
            odpoved = {"subject": "Ping", "status": "ok", "text": None,
                       "result": {"pong": True, "last_seq": r["seq"]}}
            self._zapis_spravu(self._nove_id(), "ping", proto.canonical(odpoved).decode("utf-8"),
                               r["vlakno"], r["id"], True)

    # --- medzery v číslovaní ---

    def medzera(self):
        """(prvé, posledné) chýbajúce číslo pred najbližšou uloženou správou, alebo None."""
        posledne = self._prud()["posledne_prijate"]
        dalsie = self.db.jeden("SELECT MIN(seq) AS seq FROM kanal_prijate WHERE seq>%s", posledne)["seq"]
        return None if dalsie is None else (posledne + 1, dalsie - 1)

    def vyries_medzeru(self):
        """Spýta sa na chýbajúce čísla, veľký rozsah po častiach. Vysvetlené preskočí,
        nevysvetlené drží a po hodine to raz povie človeku."""
        medzera = self.medzera()
        if self._stoji() or medzera is None:
            return None
        self.db.zmen("UPDATE kanal_prud SET medzera_od=%s WHERE projekt=%s AND medzera_od IS NULL",
                     _cas(self._teraz()), self.projekt)
        if not self._odlozene("medzery") and not self._pokusy("medzery", MINUTA):
            self._zapis_pokus("medzery")
            po = medzera[0] - 1
            pred = min(medzera[1] + 1, po + MAX_ROZSAH_MEDZERY)
            with contextlib.suppress(_Pockaj):
                _, odp = self._volaj("medzery", "GET", f"/gaps?project={self.projekt}"
                                     f"&from={self.druha_strana}&after={po}&before={pred}")
                self._preskoc_vysvetlene(_vysvetlene(odp, po, pred, self.druha_strana))
        if self.medzera() == medzera and self.db.jeden(
                "SELECT projekt FROM kanal_prud WHERE projekt=%s AND medzera_od<=%s", self.projekt,
                _cas(self._teraz() - timedelta(seconds=HODINA))):
            self.upozorni("medzera", T_MEDZERA)
        return self.medzera()

    def _preskoc_vysvetlene(self, rozsahy):
        """Posunie sa cez vysvetlené čísla; čo domácnosť potvrdila už skôr, zapíše do denníka."""
        with self.db.transakcia():
            self._posun({s for prve, posledne, _ in rozsahy for s in range(prve, posledne + 1)})
            spracovane = self._prud()["posledne_prijate"]
            for prve, posledne, dovod in rozsahy:
                if dovod == "delivered" and posledne <= spracovane:
                    self._zapis_stratene(prve, posledne)

    def _zapis_stratene(self, prve, posledne):
        self.db.zmen("INSERT INTO udalosti (typ, popis, zavaznost, zdroj) VALUES ('kanal',%s,'info','kanal')",
                     f"Správy od Redima s poradím {prve} – {posledne} domácnosť potvrdila už skôr;"
                     " po obnove zo zálohy ich obsah nemá.")

    def preskoc(self, medzera):
        """Rozhodnutie človeka: preskočí práve tú medzeru, ktorú videl."""
        if medzera is None or medzera != self.medzera():
            raise ChybaKanala("medzera", "preskoc", "Medzera sa medzitým zmenila, pozrite ju znova.")
        self._posun(range(medzera[0], medzera[1] + 1))

    def cyklus(self):
        """Najprv prijať, aby odpoveď na ping odišla hneď."""
        self._over_dovod()
        self._over_po_tichu()
        vysledok = {"prijatie": self.prijmi(), "medzera": self.vyries_medzeru(),
                    "odoslanie": self.odosli_dalsiu(), "balik": self.nahraj_balik()}
        if self.ohlas:
            r = self.db.jeden("SELECT kluc FROM kanal_upozornenia WHERE kluc LIKE %s ORDER BY kluc", "odpoved-%")
            if r and self.ohlas(r["kluc"]):
                self._vyriesene(r["kluc"])
        return {k: v for k, v in vysledok.items() if v is not None}


def _obsah_archivu(archiv: bytes) -> tuple:
    """Zoznam (meno, veľkosť) a doplnok.json z archívu. Nič sa nerozbaľuje na disk ani nespúšťa."""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(archiv)) as gz, tarfile.open(fileobj=gz, mode="r|") as tar:
            subory, popis = [], None
            for polozka in tar:
                subory.append((polozka.name, polozka.size))
                if polozka.name.count("/") == 1 and polozka.name.endswith("/doplnok.json"):
                    popis = json.loads(tar.extractfile(polozka).read())
        return subory, {"licencia": popis["licencia"]}
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError, tarfile.TarError):
        raise ChybaKanala("balik", "archív", "Archív sa nedá prečítať, ponúknite doplnok znova.") from None


def _vysvetlene(odp, po, pred, od=proto.DRUHA_STRANA) -> list:
    """Rozsahy (prvé, posledné, dôvod) z odpovede na /gaps s otázkou po < číslo < pred.
    Pri jedinej chybe sa neberie nič."""
    medzery = odp.get("gaps")
    if (odp.get("from") != od or not isinstance(medzery, list)
            or any(type(odp.get(k)) is not int for k in ("after", "before"))
            or (odp["after"], odp["before"]) != (po, pred)):
        return []
    rozsahy, koniec = [], po
    for m in medzery:
        prve, posledne, dovod = ((m.get(k) for k in ("first", "last", "reason"))
                                 if isinstance(m, dict) else (None, None, None))
        if not (type(prve) is int and type(posledne) is int and koniec < prve <= posledne < pred
                and dovod in DOVODY_MEDZERY):
            return []
        rozsahy.append((prve, posledne, dovod))
        koniec = posledne
    return rozsahy


# --- kľúče a zostavenie ------------------------------------------------------------------------


def _hodnoty_trezora():
    import kardea_trezor_domov as trezor
    try:
        with trezor.db() as c:
            return trezor.nacitaj_aktivne(c, trezor.sifra(trezor.nacitaj_kluc()))
    except (trezor.ChybaTrezora, OSError):
        raise ChybaKanala("trezor", "čítanie", "Trezor domácnosti sa nedá otvoriť. Spustite príkaz "
                          "ako root a skontrolujte, či je trezor založený.") from None


def _vloz_do_trezora(meno, hodnota: bytes):
    """Program trezora dostane hodnotu cez štandardný vstup, nikdy nie v argumente."""
    program = Path(__file__).resolve().with_name("kardea_trezor_domov.py")
    beh = subprocess.run([sys.executable, "-I", str(program), "vloz", meno], input=hodnota,
                         capture_output=True, timeout=60)
    if beh.returncode != 0:
        raise ChybaKanala("trezor", meno, "Kľúč sa nepodarilo uložiť, skontrolujte trezor domácnosti.")


def _par_z_pem(pem: str) -> proto.ParKlucov:
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    return proto.par(load_pem_private_key(pem.encode("ascii"), password=None))


def kluce() -> dict:
    """Verejné časti oboch kľúčov ako sada JWK. Chýbajúci kľúč vytvorí, existujúci nemení."""
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
    druhy = ((TREZOR_PRIHLASENIE, proto.novy_par_prihlasovaci, "ES256"),
             (TREZOR_PODPIS, proto.novy_par_podpisovy, "EdDSA"))
    hodnoty = _hodnoty_trezora()
    for meno, novy_par, _ in druhy:
        if meno not in hodnoty:
            _vloz_do_trezora(meno, novy_par().privatny.private_bytes(
                Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    hodnoty = _hodnoty_trezora()  # vypíše sa to, čo je naozaj uložené
    pary = [(_par_z_pem(hodnoty[meno]), alg) for meno, _, alg in druhy]
    return {"keys": [{**p.jwk, "kid": p.kid, "use": "sig", "alg": alg} for p, alg in pary]}


def _nacitaj_nastavenie(cesta):
    """(Nastavenie, celý kanal.json); chýbajúci súbor = kanál nie je pripojený."""
    try:
        data = json.loads(Path(cesta).read_text(encoding="utf-8"))
        volby = {k: data[k] for k in ("cesta_kontroly",) if k in data}
        return Nastavenie(data["domacnost"], tuple(data.get("auto_schvalenie", ())), **volby), data
    except FileNotFoundError:
        raise ChybaKanala("nie_pripojeny", "kanal.json", NEPRIPOJENY_TEXT) from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ChybaKanala("nastavenie", "kanal.json", "Súbor nemá správny tvar.") from None


def _ohlas_odpoved(adresa, kluc):
    """Do Home Assistanta ide iba pevná veta. Opakovanie nahradí to isté upozornenie."""
    async def posli():
        from kardea_ha_upozornenie import ETC, Ha, trvale
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
        async with asyncio.timeout(10):
            async with Ha(adresa, {"token": token}) as ha:
                await trvale(ha, "Podpora Redimo", T_ODPOVED, "redimo_domov_" + kluc)
    try:
        asyncio.run(posli())
        return True
    except Exception:  # výpadok ani chyba prihlásenia nesmú zastaviť kanál
        return False


def _zostav_kanal(zaloz_prud=True) -> Kanal:
    """Poskladá klienta z trezora, profilu domácnosti a nastavenia; len root."""
    import kardea_domacnost
    nastavenie, data = _nacitaj_nastavenie(CESTA_NASTAVENIE)
    spoj = SpojenieDomacnosti(lambda: kardea_domacnost.nacitaj(data.get("profil_cesta")))
    profil = spoj.over_profil()
    hodnoty = _hodnoty_trezora()
    if TREZOR_PODPIS not in hodnoty or TREZOR_PRIHLASENIE not in hodnoty:
        raise ChybaKanala("nie_pripojeny", "trezor", NEPRIPOJENY_TEXT)
    kluce_redima = json.loads(Path(data.get("cesta_kluce_redima", CESTA_KLUCOV_REDIMA))
                              .read_text(encoding="utf-8"))
    kanal = Kanal(_mariadb(), spoj, _par_z_pem(hodnoty[TREZOR_PODPIS]), kluce_redima, nastavenie,
                  profil=profil, zaloz_prud=zaloz_prud, ohlas=lambda kluc: _ohlas_odpoved(profil.adresa("ha"), kluc))
    spoj.prihlasenie = Prihlasenie(
        nastavenie.domacnost, _par_z_pem(hodnoty[TREZOR_PRIHLASENIE]), spoj.posli,
        lambda: datetime.now(timezone.utc), lambda: kanal.upozorni("prihlasenie", T_PRIHLASENIE))
    return kanal


# --- podpora domácnosti -------------------------------------------------------------------------


class _Miestne:
    """Návrh môže vzniknúť aj bez registrácie. Nemá prúd, kľúče ani spojenie."""
    domacnost = None
    auto_schvalenie = ()
    cesta_kontroly = Path(__file__).resolve().parents[1] / "nastroje" / "kontrola_udajov.py"


# Pri rovnakom čase rozhodne stále id prvej otázky. Slug sa po uzavretí vlákna mení.
ROZHOVORY = """WITH otazky AS (
    SELECT vlakno, vytvorene, id, ROW_NUMBER() OVER (PARTITION BY vlakno ORDER BY vytvorene, id) AS poradie
    FROM kanal_odchadzajuce WHERE akcia='podpora.otazka'
), rozhovory AS (
    SELECT vlakno, ROW_NUMBER() OVER (ORDER BY vytvorene, id) AS cislo FROM otazky WHERE poradie=1
) """
ODPOVEDE = """LEFT JOIN kanal_prijate p ON p.odpoved_na=o.id
    AND p.akcia='podpora.odpoved' AND p.stav='spracovana'"""
NA_STRANU = 50
MAX_OTAZKA_BAJTOV = 128 * 1024


def _upozornenie_podpory(db, vlakno):
    """Čas ticha počítame od poslednej odoslanej otázky alebo prijatej odpovede. Návrh ho nepreruší."""
    r = db.jeden(f"""SELECT MAX(o.odoslane) AS otazka, MAX(p.prijate) AS odpoved
        FROM kanal_odchadzajuce o {ODPOVEDE}
        WHERE o.vlakno=%s AND o.akcia='podpora.otazka'""", vlakno)
    posledne = max(str(r["otazka"] or ""), str(r["odpoved"] or ""))
    if posledne and posledne <= _cas(datetime.now(timezone.utc) - timedelta(days=30)):
        return ("Po 30 dňoch bez správy dostane podpora doplnenie ako novú otázku bez predošlých správ. "
                "Uveďte v ňom aj to podstatné z pôvodnej otázky.")
    return ""


def _otazka(db):
    import kardea_domacnost
    try:
        obsah = sys.stdin.buffer.read(MAX_OTAZKA_BAJTOV + 1)
        if len(obsah) > MAX_OTAZKA_BAJTOV:
            raise ValueError
        data = proto.nacitaj_prisne(obsah.decode("utf-8"))
        cislo, telo = data["cislo"], data["telo"]
        if cislo is not None and (type(cislo) is not int or cislo < 1):
            raise ValueError
        if not isinstance(telo, dict) or not isinstance(telo.get("text"), str) or not telo["text"].strip():
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ChybaKanala("otazka", "vstup", "Skontrolujte číslo rozhovoru a text otázky.") from None
    for pole, text in _texty(telo):
        if any(z != "\n" and not _viditelny(z) for z in unicodedata.normalize("NFC", text)):
            miesto = f"pole {pole}" if pole in ("text", "skusane") else "otázka"
            raise ChybaKanala("skrytý znak", miesto, "Prepíšte text bez riadiacich a skrytých znakov.")
    profil = kardea_domacnost.nacitaj()
    kanal = Kanal(db, None, None, {}, _Miestne(), profil=profil, zaloz_prud=False)
    vlakno = None
    try:
        with db.transakcia():  # počas výberu a zápisu nesmie odosielanie vymeniť vlákno
            if cislo is not None:
                r = db.jeden(ROZHOVORY + "SELECT vlakno FROM rozhovory WHERE cislo=%s", cislo)
                if not r:
                    raise ChybaKanala("rozhovor", "číslo", "Číslo rozhovoru si pozrite cez bin/domov podpora.")
                vlakno = r["vlakno"]
            id = kanal.navrhni("podpora.otazka", telo, vlakno)
            navrh = db.jeden("SELECT id, telo FROM kanal_odchadzajuce WHERE id=%s", id)
            if vlakno:
                navrh["upozornenie"] = _upozornenie_podpory(db, vlakno)
    except ChybaKanala as e:
        if e.druh == "meno_z_profilu":
            raise ChybaKanala("meno z profilu domácnosti", e.miesto, "Prepíšte túto časť bez mien a názvov.") from None
        raise
    return navrh


def _viditelny(z):
    return z.isprintable() and unicodedata.category(z)[0] != "M" and z not in "\u115f\u1160\u3164\uffa0\u2800"


def _viditelne(text):
    """Jeden riadok obyčajného textu aj pri pokuse podvrhnúť výzvu terminálu."""
    return "".join(z if _viditelny(z) else " " for z in unicodedata.normalize("NFC", text or ""))


def _rozhovory(db, strana):
    # Odpoveď patrí jednej otázke, aj keď je vo vlákne otázok alebo odpovedí viac.
    riadky = db.riadky(ROZHOVORY + f"""
        SELECT r.cislo, o.id, o.telo, o.stav, p.telo AS odpoved,
               MAX(COALESCE(p.prijate, o.vytvorene)) OVER (PARTITION BY r.cislo) AS posledne
        FROM rozhovory r JOIN kanal_odchadzajuce o ON o.vlakno=r.vlakno
        {ODPOVEDE}
        WHERE o.akcia='podpora.otazka'
        ORDER BY posledne DESC, r.cislo DESC, o.vytvorene DESC, o.id DESC, p.seq DESC
        LIMIT %s OFFSET %s""", NA_STRANU + 1, (strana - 1) * NA_STRANU)
    rozhovory = {}
    for r in riadky[:NA_STRANU]:
        otazky = rozhovory.setdefault(r["cislo"], {})
        if r["id"] not in otazky:
            telo = json.loads(r["telo"])
            otazky[r["id"]] = {"id": r["id"], "modul": telo["params"]["modul"], "stav": r["stav"],
                               "otazka": _viditelne(telo["text"] or telo["subject"]), "odpovede": []}
        if r["odpoved"]:
            telo = json.loads(r["odpoved"])
            odpoved = {**telo["result"], "cudzi_text": _viditelne(telo["text"])}
            otazky[r["id"]]["odpovede"].insert(0, odpoved)
    return {"rozhovory": [{"cislo": c, "otazky": list(reversed(otazky.values()))} for c, otazky in rozhovory.items()],
            "dalsia_strana": strana + 1 if len(riadky) > NA_STRANU else None}


# --- príkazový riadok ---------------------------------------------------------------------------


def _pauza(vysledok, nahoda: float) -> float:
    """Sekundy do ďalšieho cyklu: 30 s s posunom do 5 s, pri plnej schránke čo najskôr."""
    return 11 if vysledok.get("prijatie", {}).get("viac") else 30 + 5 * nahoda


def _potvrdi_clovek(otazka) -> bool:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ChybaKanala("terminal", "potvrdenie", "Toto smie potvrdiť len človek v termináli.")
    if input(otazka + " Napíšte áno: ").strip() == "áno":
        return True
    print("Nič sa nezmenilo.")
    return False


def _prikaz(args) -> int:
    if args.prikaz in ("otazka", "podpora"):
        db = _mariadb()
        print(json.dumps(_otazka(db) if args.prikaz == "otazka" else _rozhovory(db, args.strana), ensure_ascii=False))
        return 0
    if args.prikaz == "kluce":
        print(json.dumps(kluce(), ensure_ascii=False, indent=2))
        return 0
    kanal = _zostav_kanal(zaloz_prud=args.prikaz not in ("stav", "navrhy", "ukaz"))
    db = kanal.db
    if args.prikaz == "stav":
        for smer in ("odchadzajuce", "prijate"):
            for r in db.riadky(f"SELECT stav, COUNT(*) AS pocet FROM kanal_{smer} GROUP BY stav"):
                print(f"{smer} {r['stav']}: {r['pocet']}")
        for r in db.riadky("SELECT doplnok, stav, kod FROM kanal_baliky ORDER BY zmenene, odtlacok"):
            print(f"balik {r['doplnok']}: {r['stav']}" + (f" ({r['kod']})" if r["kod"] else ""))
        prud = kanal._prud()
        print(f"dalsie_seq: {prud['dalsie_seq']}, posledne_prijate: {prud['posledne_prijate']}, "
              f"zastavene: {prud['zastavene'] or 'nie'}, medzera: {kanal.medzera() or 'nie'}, "
              f"zosuladit_do: {prud['zosuladit_do'] or 'nie'}, "
              f"zneplatnene_kluce: {len(kanal._zneplatnene())}")
        if kanal.dovod()[0]:
            print(f"kanál stojí: {proto.veta_dovodu(kanal.dovod()[0])}")
    elif args.prikaz == "navrhy":
        for r in db.riadky("SELECT * FROM kanal_odchadzajuce WHERE stav<>'odoslana'"
                           " ORDER BY vytvorene, id"):
            stav = r["stav"]
            if stav in ("schvalena", "odosiela") and kanal._bez_schvalenia(r):
                stav = "čaká na schválenie človekom" if r["seq"] is None else "zadržané po odosielaní"
            print(f"{r['id']}  {r['akcia']}  {stav}  {r['vlakno']}  {r['chyba'] or ''}".rstrip())
    elif args.prikaz in ("ukaz", "schval"):
        r = db.jeden("SELECT * FROM kanal_odchadzajuce WHERE id=%s", args.id)
        if r is None:
            raise ChybaKanala("navrh", args.prikaz, "Návrh s týmto id neexistuje.")
        if r["akcia"] == "balik.ponuka" and r["stav"] in ("navrh", "schvalena"):
            print(kanal.prehlad_balika(r))
        if r["akcia"] == "podpora.otazka" and r["stav"] == "navrh":
            upozornenie = _upozornenie_podpory(db, r["vlakno"])
            if upozornenie:
                print(upozornenie)
        print(f"{r['telo']}\ntelo_sha256={r['telo_sha256']}")
        if args.prikaz == "schval":
            if not _potvrdi_clovek("Odoslať presne toto znenie?"):
                return 1
            db.ozij()
            kanal.schval(args.id, r["telo_sha256"], os.environ.get("USER") or "clovek")
            print("Schválené presne v tomto znení.")
    elif args.prikaz == "preskoc":
        medzera = kanal.medzera()
        if medzera is None:
            print("Žiadna prijatá správa nechýba.")
            return 0
        if not _potvrdi_clovek("Neprišli správy s číslami %d až %d. Preskočiť ich natrvalo?" % medzera):
            return 1
        db.ozij()
        kanal.preskoc(medzera)
        print("Preskočené, novšie správy sú spracované.")
    elif args.prikaz == "vysledok":
        print(kanal.navrhni("vydanie.vysledok", {"subject": "Výsledok aktualizácie", "params": json.load(sys.stdin)}))
    elif args.prikaz == "pokracuj":
        print(json.dumps(kanal.pokracuj(), ensure_ascii=False))
    elif args.prikaz == "raz":
        print(json.dumps(kanal.cyklus(), ensure_ascii=False))
    else:
        while True:
            try:
                vysledok = kanal.cyklus()
            except Obsadene:            # iný program práve píše alebo odosiela; ďalší cyklus si stav prečíta nanovo
                vysledok = {}
            time.sleep(_pauza(vysledok, random.uniform(-1, 1)))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="kardea_kanal.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    pod = parser.add_subparsers(dest="prikaz", required=True, metavar="prikaz")
    pod.add_parser("podpora").add_argument("strana", type=int, nargs="?", default=1)
    for meno in ("kluce", "stav", "navrhy", "otazka", "vysledok", "pokracuj", "preskoc", "raz", "sluzba"):
        pod.add_parser(meno)
    for meno in ("ukaz", "schval"):
        pod.add_parser(meno).add_argument("id")
    args = parser.parse_args(argv)
    try:
        return _prikaz(args)
    except ChybaKanala as e:
        print(e.rada if e.druh == "nie_pripojeny" else f"chyba: {e}", file=sys.stderr)
        return 2 if e.druh == "terminal" else 1
    except Obsadene:
        print("chyba: S kanálom práve pracuje iný program, nič sa nezmenilo. Skúste to o chvíľu.", file=sys.stderr)
        return 1
    except Exception as e:  # hlásenie knižnice môže niesť obsah správy, preto len jej druh
        print(f"chyba: {args.prikaz} sa nepodarilo ({type(e).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
