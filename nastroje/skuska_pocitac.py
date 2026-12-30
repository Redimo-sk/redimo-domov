#!/usr/bin/env python3
"""Skúška celej inštalácie Redima Domov na čistom počítači. Do vydania produktu nepatrí.

Program odohrá agenta aj človeka presne podľa návodu, nič si neuľahčí a zapíše všetko, na čom by sa zasekli. Zariadenia domu sú
vymyslené (skuska_pocitac_dom.yaml), v závere na nich zazvoní budík, zahrá rádio a dom požiada o potvrdenie pri zámku.
Spúšťa ho správca počítača (root) v /opt/redimo-domov, najlepšie v tmux, aby ho nezastavilo odpojenie SSH:

  nastroje/skuska_pocitac.py izolacia --zakazane SUBOR     internet ide a cudzie adresy neodpovedajú
  nastroje/skuska_pocitac.py instaluj --odpovede SUBOR     celá inštalácia (vzor: skuska_pocitac_odpovede.json)
  nastroje/skuska_pocitac.py zaver                         kontrola, obnova, vety, reštart počítača

Beží len na počítači, ktorý má v /etc/redimo-domov/skusobny text „ano“. Výsledky sú v /var/tmp/rd-pocitac/. Prerušený
beh pokračuje tým istým príkazom. `zaver` počítač reštartuje a po nábehu sa sám dokončí.

Návratové kódy: 0 v poriadku, 1 niečo neprešlo, 2 chybné použitie alebo počítač, na ktorom sa skúšať nesmie.
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import contextlib
import fcntl
import hashlib
import ipaddress
import json
import os
import pty
import re
import secrets
import select
import signal
import socket
import statistics
import struct
import subprocess
import sys
import termios
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

STROM = Path(__file__).resolve().parents[1]
DOMOV = STROM / "bin" / "domov"
VYMYSLENY_DOM = STROM / "nastroje" / "skuska_pocitac_dom.yaml"
VYSTUP = Path("/var/tmp/rd-pocitac")
ZNACKA = Path("/etc/redimo-domov/skusobny")
STROJE = Path("/var/lib/redimo-domov/stroje.json")
NASTAVENIE = Path("/etc/redimo-domov/instalacia.json")
MEMINFO = Path("/proc/meminfo")
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
JEDNOTKA = Path("/etc/systemd/system/rd-skuska-pocitac.service")
SUBORY_POCITACA = ("/etc/redimo-domov/*", "/etc/systemd/system/redimo-domov*", "/etc/pve/jobs.cfg", "/etc/pve/storage.cfg",
                   "/etc/pve/lxc/*.conf", "/etc/pve/qemu-server/*.conf", "/var/lib/redimo-domov/stroje.json")
CESTA_PROGRAMOV = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
INTERNET = ("https://www.home-assistant.io", "https://deb.debian.org")
NAVRH = "/etc/kardea/domacnost-navrh"

MERAJ_S = 15
PAUZA_S = 10                     # medzi otázkami, či sa krok už dokončil
CAKANIE_S = 45 * 60              # hlásenie kroku 01 hovorí o 20 minútach
NABEH_HA_S = 15 * 60
NABEH_POCITACA_S = 60 * 60
PAUZA_NABEHU_S = 5
TICHO_S = 3 * 60                 # dvanásť meraní, na spotrebu v pokoji to stačí
ODPOJENIE_S = 180
ZMENA_STAVU_S = 10
ZARIADENIA_S = 60                # MQTT a kamera sa po štarte objavia o chvíľu
KONTROLA_S = 120                 # najviac na jednu kontrolu, či sa dom ozve
OZVE_SA_S = 280                  # na všetky spolu; aj so stíchnutím po poslednej záver predĺžia najviac o päť minút
BUDIK_NAJSKOR_S = 150            # budík „o tri minúty“ zvoní na celú minútu, teda po dvoch a pol až tri a pol minúte
STICHNUTIE_S, PRESTAVKA_S = 15, 4        # do kedy má byť ticho; prestávka je dlhšia než medzera medzi prehratiami melódie
PAUZA_STAVU_S = 1

POCKAJ = re.compile(r"počkajte|prvý štart môže trvať", re.I)
CAKA_NA_CLOVEKA = 3              # návratový kód bin/domov
# Na čo skúška čakať nevie: krok -> (ako to povie jeho kontrola, čo chýba).
CAKA_NA = {
    "05-ucty": (r"API_KEY", "účet AI"),
    "11-kanal": (r"kľúč Redima|registráciu domácnosti|zapnutie v portáli", "kľúč Redima"),
    "13-odovzdanie": (r"Skúška s človekom nie je hotová", "veci, ktoré môže vyskúšať len človek"),
}
NEDOKONCENY = "Krok sa nedal dokončiť, skúška nemá:"
# Ukážková siréna po každom štarte húka. Počas alarmu sa Home Assistant právom nereštartuje, preto ju človek utíši. Ukážkový
# televízor zase po štarte hrá a dom by si myslel, že ho niekto pozerá.
TICHA_SIRENA = {"alias": "Ukážková siréna po štarte stíchne", "triggers": [{"trigger": "homeassistant", "event": "start"}],
                "actions": [{"action": f"{co}.turn_off", "target": {"entity_id": "all"}} for co in ("siren", "media_player")]}
KAMERA, OBRAZ_KAMERY = "camera.skuska_kamera", "/config/skuska_kamera.png"         # meno kamery je z mena súboru
OBRAZ = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
HLAS_DOMU, MELODIA, RADIO = "media-source://tts/", "/redimo_domov/budik.wav", "http"       # čo reproduktor dostane prehrať
STAV_HUDBY = "sensor.redimo_domov_hudba_stav"
# Kontroly v závere a čo o nich musí povedať súbor s odpoveďami.
KONTROLY = {"budik": ("text", "zariadenie", "potom"), "hudba": ("text", "zariadenie", "potom"),
            "zamok": ("text", "zariadenie", "reproduktor")}
JWT = re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]+")
OBNOVOVACI_KOD = re.compile(r"\b[0-9A-Z]{4}(?: [0-9A-Z]{4}){7,}\b")
ZARGON = re.compile(r"\b(?:journalctl|systemctl|timedatectl|pvesm|pvesh|NTP|DHCP|MAC|HTTP|WebSocket|Traceback"
                    r"|[A-Z]\w*(?:Error|Exception))\b|skončil kódom|\bkód \d+")
V_KONZOLE = "/usr/local/sbin"          # človeku v konzole Proxmoxu stačí meno programu, `pct exec` v tomto priečinku nehľadá
PRIKAZ_V_TEXTE = re.compile(r"(?:bin/domov|domov-trezor|domov-clenovia) [a-z][a-z-]+|journalctl")


class ChybaSkusky(Exception):
    """Skúška nemôže pokračovať; text je pre človeka."""


class ChybaCloveka(ChybaSkusky):
    """Človeku sa jeho časť kroku nepodarila."""


class ChybaHa(ChybaSkusky):
    """Home Assistant neodpovedal alebo odmietol; text neobsahuje tajomstvo."""

    kod = 0                      # kód HTTP, ak nejaký prišiel


def cas_text(cas: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if cas is None else cas).astimezone().isoformat(timespec="seconds")


def prostredie() -> dict:
    return {"LANG": "C.UTF-8", "PATH": CESTA_PROGRAMOV, "HOME": os.environ.get("HOME", "/root"), "TERM": "xterm"}


def spusti(prikaz, *, vstup: str | None = None, cas: float = 120) -> tuple[int, str, str]:
    """Kód, výstup a chyba príkazu. Tajomstvo sem nikdy nepatrí, argumenty vidí každý program na počítači."""
    try:
        v = subprocess.run([str(c) for c in prikaz], capture_output=True, timeout=cas, env=prostredie(), cwd=STROM,
                           **({"stdin": subprocess.DEVNULL} if vstup is None else {"input": vstup.encode()}))
    except subprocess.TimeoutExpired:
        return 124, "", f"{Path(str(prikaz[0])).name}: nedokončil sa do {cas:.0f} s"
    except OSError as e:
        return 127, "", f"{prikaz[0]}: {e.strerror}"
    return v.returncode, v.stdout.decode("utf-8", "replace"), v.stderr.decode("utf-8", "replace")


def zapis_subor(cesta: Path, text: str, prava: int = 0o600) -> None:
    docasny = cesta.with_name(f".{cesta.name}.{secrets.token_hex(4)}")
    fd = os.open(docasny, os.O_WRONLY | os.O_CREAT | os.O_EXCL, prava)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())                     # po reštarte počítača sa z neho pokračuje
    os.replace(docasny, cesta)


def rozbor_json(text: str) -> tuple[dict | None, list]:
    """Posledný riadok, ktorý je JSON objekt, a ostatné riadky ako hlásenia."""
    riadky = [r for r in text.splitlines() if r.strip()]
    for i in range(len(riadky) - 1, -1, -1):
        with contextlib.suppress(ValueError):
            data = json.loads(riadky[i])
            if isinstance(data, dict):
                return data, riadky[:i] + riadky[i + 1:]
    return None, riadky


# --- stav, záznam a tajomstvá --------------------------------------------------

class Vysledky:
    """Všetko, čo si skúška pamätá. Na disk ani na obrazovku nepustí tajomstvo, ktoré pozná."""

    def __init__(self, priecinok: Path):
        self.priecinok, self._tajne = priecinok, set()
        self.subor_hesla = priecinok / "heslo_ha"
        if self.subor_hesla.is_file():
            self.utaj(self.subor_hesla.read_text(encoding="utf-8").strip())
        try:
            self.stav = json.loads((priecinok / "stav.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.stav = {}
        except ValueError:
            raise ChybaSkusky(f"Súbor {priecinok / 'stav.json'} je poškodený. Pozrite ho a premenujte, potom skúška začne "
                              f"odznova.") from None
        for pole, prazdne in (("kroky", {}), ("cakaju", {}), ("nalezy", []), ("hlasenia", []), ("neskusane", []),
                              ("vety", []), ("zaver", {})):
            self.stav.setdefault(pole, prazdne)

    def utaj(self, *tajne: str) -> None:
        self._tajne |= {t for t in tajne if t}

    def cisti(self, text) -> str:
        text = str(text)
        for t in self._tajne:
            text = text.replace(t, "…")
        return OBNOVOVACI_KOD.sub("…", JWT.sub("…", text))

    def uloz(self) -> None:
        zapis_subor(self.priecinok / "stav.json", self.cisti(json.dumps(self.stav, ensure_ascii=False, indent=1)) + "\n")

    def zapis(self, druh: str, ukaz: str = "", **polia) -> None:
        riadok = self.cisti(json.dumps({"cas": cas_text(), "druh": druh, **polia}, ensure_ascii=False))
        with open(self.priecinok / "zaznam.jsonl", "a", encoding="utf-8") as f:
            f.write(riadok + "\n")
        if ukaz:
            print(f"{datetime.now():%H:%M:%S} {self.cisti(ukaz)}", flush=True)

    def _pridaj(self, pole: str, polozka: dict) -> None:
        if polozka not in self.stav[pole]:
            self.stav[pole].append(polozka)
            self.uloz()

    def nalez(self, krok: str, co: str) -> None:
        self._pridaj("nalezy", {"krok": krok, "co": self.cisti(co)})
        self.zapis("nalez", f"! {krok}: {co}", krok=krok, co=co)

    def neskusane(self, krok: str, co: str) -> None:
        self._pridaj("neskusane", {"krok": krok, "co": co})


# --- meranie -------------------------------------------------------------------

def rozbor_zdrojov(text: str) -> dict:
    """Pamäť, vyťaženie a disk strojov, počítača a úložísk z `pvesh get /cluster/resources`."""
    try:
        polozky = [z for z in json.loads(text) if isinstance(z, dict)]
    except (ValueError, TypeError):
        return {}
    vysledok = {}
    for z in polozky:
        if z.get("type") == "storage":
            if z.get("disk"):
                vysledok[f"úložisko {z.get('storage')}"] = {"disk": z["disk"]}
        elif z.get("status") in ("running", "online"):
            vysledok["počítač" if z["type"] == "node" else z.get("name") or str(z.get("vmid"))] = {
                "pamat": z.get("mem", 0), "jadra": (z.get("cpu") or 0) * (z.get("maxcpu") or 0),
                # Pri virtuálnom stroji Proxmox obsadené miesto nepozná a vráti nulu.
                **({"disk": z["disk"]} if z.get("disk") else {})}
    return vysledok


def pamat_pocitaca(text: str) -> int | None:
    m = {k: int(h) for k, h in re.findall(r"^(MemTotal|MemAvailable):\s+(\d+) kB", text, re.M)}
    return (m["MemTotal"] - m["MemAvailable"]) * 1024 if len(m) == 2 else None


class Meranie(threading.Thread):
    def __init__(self, subor: Path):
        super().__init__(daemon=True)
        self.subor, self.faza, self._koniec = subor, "začiatok", threading.Event()

    def vzorka(self) -> None:
        zdroje = rozbor_zdrojov(spusti(["pvesh", "get", "/cluster/resources", "--output-format", "json"], cas=60)[1])
        with contextlib.suppress(OSError):
            pamat = pamat_pocitaca(MEMINFO.read_text(encoding="utf-8"))
            if pamat is not None:
                zdroje.setdefault("počítač", {})["pamat"] = pamat
        with open(self.subor, "a", encoding="utf-8") as f:
            f.write(json.dumps({"cas": cas_text(), "faza": self.faza, "zdroje": zdroje}, ensure_ascii=False) + "\n")

    def run(self) -> None:
        cakaj = 0.0
        while not self._koniec.wait(cakaj):
            zaciatok = time.monotonic()
            with contextlib.suppress(OSError):   # plný disk nesmie zastaviť skúšku
                self.vzorka()
            cakaj = max(0.0, MERAJ_S - (time.monotonic() - zaciatok))

    def zastav(self) -> None:
        self._koniec.set()
        self.join(timeout=70)


def prehlad_merani(subor: Path) -> dict:
    """Pre každý stroj a veličinu: najviac, bežne (priemer) a v pokoji (priemer z tichej časti záveru)."""
    hodnoty: dict = {}
    try:
        riadky = subor.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    for riadok in riadky:
        try:
            v = json.loads(riadok)
        except ValueError:                       # posledný riadok pred výpadkom môže byť polovičný
            continue
        for meno, polia in v["zdroje"].items():
            for pole, h in polia.items():
                vsetky, pokoj = hodnoty.setdefault(meno, {}).setdefault(pole, ([], []))
                vsetky.append(h)
                if v["faza"] == "pokoj":
                    pokoj.append(h)
    return {meno: {pole: {"najviac": max(a), "bezne": statistics.fmean(a), "v_pokoji": statistics.fmean(p) if p else None,
                          "vzoriek": len(a)} for pole, (a, p) in polia.items()} for meno, polia in hodnoty.items()}


# --- konzola stroja mozog -------------------------------------------------------

def v_terminali(prikaz, odpovede, cas: float = 180) -> tuple[int, str]:
    """Spustí príkaz v skutočnom termináli a na výzvy odpovie. `odpovede` sú dvojice (výzva, funkcia(výpis) -> odpoveď).

    Výpis môže obsahovať tajomstvo. Volajúci ho nesmie zapísať.
    """
    hlavny, vedlajsi = pty.openpty()
    volby = termios.tcgetattr(vedlajsi)
    volby[3] &= ~termios.ECHO
    termios.tcsetattr(vedlajsi, termios.TCSANOW, volby)
    try:
        p = subprocess.Popen(["setsid", "--ctty", "--wait", *map(str, prikaz)], stdin=vedlajsi, stdout=vedlajsi,
                             stderr=vedlajsi, env=prostredie())
    finally:
        os.close(vedlajsi)
    surove, text, od, cakaju, koniec = b"", "", 0, list(odpovede), time.monotonic() + cas
    try:
        while True:
            if not select.select([hlavny], [], [], max(0.0, koniec - time.monotonic()))[0]:
                raise ChybaCloveka(f"Konzola stroja mozog neodpovedala do {cas:.0f} s.")
            try:
                kus = os.read(hlavny, 65536)
            except OSError:                      # druhá strana terminál zavrela
                kus = b""
            if not kus:
                return p.wait(timeout=30), text
            surove += kus
            text = surove.decode("utf-8", "replace")
            if cakaju and (m := cakaju[0][0].search(text, od)):
                od = m.end()
                os.write(hlavny, (cakaju.pop(0)[1](text) + "\n").encode())
    finally:
        os.close(hlavny)
        if p.poll() is None:
            p.kill()
            p.wait()


# --- Home Assistant -------------------------------------------------------------

class WebSocket:
    """Najmenší klient WebSocketu (RFC 6455) zo štandardnej knižnice."""

    def __init__(self, host: str, port: int, cesta: str, cas: float):
        self.sok = socket.create_connection((host, port), timeout=cas)
        self.citac = self.sok.makefile("rb")
        kluc = base64.b64encode(secrets.token_bytes(16)).decode()
        self.sok.sendall(f"GET {cesta} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                         f"Sec-WebSocket-Key: {kluc}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        prvy = self.citac.readline()
        while self.citac.readline().strip():
            pass
        if b" 101 " not in prvy:
            self.zavri()
            raise ChybaHa("Home Assistant neprijal spojenie WebSocket.")

    def _ram(self, druh: int, obsah: bytes) -> None:
        n, maska = len(obsah), secrets.token_bytes(4)
        dlzka = bytes([0x80 | n]) if n < 126 else (b"\xfe" + struct.pack(">H", n) if n < 65536 else b"\xff" + struct.pack(">Q", n))
        self.sok.sendall(bytes([0x80 | druh]) + dlzka + maska + bytes(b ^ maska[i % 4] for i, b in enumerate(obsah)))

    def _presne(self, n: int) -> bytes:
        data = self.citac.read(n)
        if data is None or len(data) != n:
            raise ChybaHa("Home Assistant prerušil spojenie.")
        return data

    def posli(self, data: dict) -> None:
        self._ram(1, json.dumps(data).encode())

    def prijmi(self) -> dict:
        sprava = b""
        while True:
            a, b = self._presne(2)
            n = b & 0x7F
            if n > 125:
                n = struct.unpack(">H", self._presne(2))[0] if n == 126 else struct.unpack(">Q", self._presne(8))[0]
            obsah, druh = self._presne(n), a & 0x0F
            if druh == 8:
                raise ChybaHa("Home Assistant ukončil spojenie.")
            if druh == 9:
                self._ram(10, obsah)
            elif druh in (0, 1, 2):
                sprava += obsah
                if a & 0x80:
                    return json.loads(sprava)

    def zavri(self) -> None:
        self.citac.close()
        self.sok.close()


class Ha:
    """Home Assistant tak, ako ho používa prehliadač človeka. Prihlási sa menom a heslom, prístup drží len v pamäti."""

    def __init__(self, adresa: str, vysledky: Vysledky, prihlasenie: str):
        self.zaklad, self.v, self.prihlasenie = f"http://{adresa}", vysledky, prihlasenie
        casti = urllib.parse.urlsplit(self.zaklad)
        self.host, self.port = casti.hostname, casti.port or 80
        self.klient = self.zaklad + "/"
        self._pristup, self._plati_do = "", 0.0

    def http(self, metoda: str, cesta: str, data=None, *, formular=False, prihlaseny=False, cas: float = 60):
        hlavicky = {"Authorization": "Bearer " + self.pristup()} if prihlaseny else {}
        telo = None
        if data is not None:
            telo = urllib.parse.urlencode(data).encode() if formular else json.dumps(data).encode()
            hlavicky["Content-Type"] = "application/x-www-form-urlencoded" if formular else "application/json"
        try:
            with urllib.request.urlopen(urllib.request.Request(self.zaklad + cesta, telo, hlavicky, method=metoda),
                                        timeout=cas) as o:
                return json.loads(o.read() or b"null")
        except urllib.error.HTTPError as e:
            chyba = ChybaHa(f"Home Assistant na {cesta.split('?')[0]} odpovedal kódom {e.code}.")
            chyba.kod = e.code
            raise chyba from None
        except (OSError, ValueError) as e:
            raise ChybaHa(f"Home Assistant neodpovedá ({type(e).__name__}).") from None

    def _vymen(self, kod: str) -> None:
        o = self.http("POST", "/auth/token", {"grant_type": "authorization_code", "code": kod, "client_id": self.klient},
                      formular=True)
        self._pristup, self._plati_do = o["access_token"], time.time() + min(int(o.get("expires_in", 1800)), 1800) - 120
        self.v.utaj(self._pristup, o.get("refresh_token", ""))

    def pristup(self) -> str:
        if time.time() >= self._plati_do:
            tok = self.http("POST", "/auth/login_flow", {"client_id": self.klient, "handler": ["homeassistant", None],
                                                         "redirect_uri": self.klient})
            o = self.http("POST", f"/auth/login_flow/{tok['flow_id']}", {
                "client_id": self.klient, "username": self.prihlasenie,
                "password": self.v.subor_hesla.read_text(encoding="utf-8").strip()})
            if o.get("type") != "create_entry":
                raise ChybaHa("Home Assistant odmietol meno alebo heslo skúšobného účtu.")
            self._vymen(o["result"])
        return self._pristup

    @contextlib.contextmanager
    def spojenie(self, cas: float = 60):
        """Dá funkciu zavolaj(typ, **polia) v prihlásenom spojení WebSocket."""
        pristup = self.pristup()
        try:
            ws = WebSocket(self.host, self.port, "/api/websocket", cas)
        except OSError as e:
            raise ChybaHa(f"Home Assistant neodpovedá ({type(e).__name__}).") from None
        cislo = 0

        def zavolaj(typ: str, **polia):
            nonlocal cislo
            cislo += 1
            ws.posli({"id": cislo, "type": typ, **polia})
            while (o := ws.prijmi()).get("id") != cislo or o.get("type") == "event":
                pass
            if not o.get("success"):
                raise ChybaHa(f"Home Assistant odmietol {typ}: "
                              + self.v.cisti((o.get("error") or {}).get("message") or "bez dôvodu"))
            return o.get("result")
        try:
            ws.prijmi()
            ws.posli({"type": "auth", "access_token": pristup})
            if ws.prijmi().get("type") != "auth_ok":
                self._plati_do = 0.0
                raise ChybaHa("Home Assistant odmietol prihlásenie.")
            yield zavolaj
        except (OSError, ValueError) as e:
            raise ChybaHa(f"Spojenie s Home Assistantom sa prerušilo ({type(e).__name__}).") from None
        finally:
            ws.zavri()

    def zavolaj(self, typ: str, cas: float = 60, **polia):
        with self.spojenie(cas) as z:
            return z(typ, **polia)

    def stav(self, eid: str) -> dict:
        try:
            return self.http("GET", f"/api/states/{eid}", prihlaseny=True, cas=20)
        except ChybaHa as e:
            if e.kod != 404:
                raise
            return {"state": "nie je", "attributes": {}}

    # --- úvodné nastavenie ---

    def zaloz_ucet(self, meno: str) -> list:
        """Prejde úvodné nastavenie. Už hotové časti vynechá. Vráti, čo urobilo."""
        try:
            hotove = {k["step"]: k["done"] for k in self.http("GET", "/api/onboarding")}
        except ChybaHa as e:
            if e.kod != 404:
                raise
            hotove = dict.fromkeys(("user", "core_config", "analytics", "integration"), True)    # dokončené už neponúka
        urobene = []
        if not hotove.get("user"):
            if not self.v.subor_hesla.is_file():
                heslo = secrets.token_urlsafe(18)
                self.v.utaj(heslo)
                zapis_subor(self.v.subor_hesla, heslo + "\n")
            o = self.http("POST", "/api/onboarding/users", {
                "client_id": self.klient, "name": meno, "username": self.prihlasenie, "language": "sk",
                "password": self.v.subor_hesla.read_text(encoding="utf-8").strip()})
            self._vymen(o["auth_code"])
            urobene.append("user")
        elif not self.v.subor_hesla.is_file():
            raise ChybaCloveka("Home Assistant už má účet, ktorý nezaložila táto skúška. Počítač nie je čistý.")
        for krok, data in (("core_config", {}), ("analytics", {}),
                           ("integration", {"client_id": self.klient, "redirect_uri": self.klient})):
            if not hotove.get(krok):
                self.http("POST", f"/api/onboarding/{krok}", data, prihlaseny=True)
                urobene.append(krok)
        return urobene

    def dlhodoby_token(self) -> str:
        """Meno tokenu musí byť v účte jediné, aj keď sa prerušená skúška vráti."""
        token = self.zavolaj("auth/long_lived_access_token", client_name=f"Redimo Domov {secrets.token_hex(3)}",
                             lifespan=3650)
        self.v.utaj(token)
        return token

    def nabehol(self, od: float) -> bool:
        """Beží naplno a všetko v ňom vzniklo až po čase `od`, čiže naozaj prešiel reštartom."""
        try:
            with self.spojenie(20) as z:
                return z("get_config").get("state") == "RUNNING" and najstarsi_stav(z("get_states")) > od
        except ChybaHa:
            return False


def rec(odpoved: dict) -> str:
    return ((odpoved.get("speech") or {}).get("plain") or {}).get("speech", "")


def hra(co: str):
    """Hrá reproduktor práve toto? Vymyslený si v poli source pamätá, čo dostal."""
    return lambda s: s["state"] == "playing" and co in str((s.get("attributes") or {}).get("source") or "")


def najstarsi_stav(stavy: list) -> float:
    casy = [datetime.fromisoformat(s["last_updated"]).timestamp() for s in stavy or [] if s.get("last_updated")]
    return min(casy, default=0.0)


# --- čo sa zmenilo druhým behom ---------------------------------------------------

SLUZBY = ("mariadb.service", "qdrant.service", "trezor-kardea.service", "kardea-litellm.service", "kardea-kanal.service",
          "kardea-pamat.service", "redimo-domov-brana.service", "redimo-domov-ponuka.timer", "redimo-domov-zariadenia.path",
          "redimo-domov-podpisovac.service", "redimo-domov-clenovia.service", "redimo-domov-navrhy.socket")
# Kľúč trezora sa nečíta ani na odtlačok.
ODTLACOK_MOZGU = (
    "p='/etc /opt/kardea /usr/local'; "
    "find $p -xdev -type f ! -path '/etc/kardea-trezor/*' ! -name '*.pyc' -exec sha256sum {} +; "
    "find $p -xdev ! -name '*.pyc' ! -name __pycache__ -printf 'prava\\t%p\\t%m %u:%g %l\\n'; "
    "systemctl show -p Id -p ActiveEnterTimestampMonotonic " + " ".join(SLUZBY))


def rozbor_odtlacku(text: str) -> dict:
    vysledok, sluzba = {}, {}
    for riadok in text.splitlines():
        if m := re.fullmatch(r"\\?([0-9a-f]{64})  (/.*)", riadok):
            vysledok[f"súbor {m[2]}"] = m[1]
        elif m := re.fullmatch(r"prava\t(.*)\t(.*)", riadok):        # pri odkaze je za právami aj jeho cieľ
            vysledok[f"práva {m[1]}"] = m[2]
        elif m := re.fullmatch(r"(Id|ActiveEnterTimestampMonotonic)=(.*)", riadok):
            sluzba[m[1]] = m[2]
            if len(sluzba) == 2:
                vysledok[f"štart služby {sluzba['Id']}"] = sluzba["ActiveEnterTimestampMonotonic"]
                sluzba = {}
    return vysledok


def rozdiely(pred: dict, po: dict) -> tuple[list, list]:
    """Čo je iné a ktoré časti sa nedali porovnať."""
    zmeny, nezname = [], []
    for cast in pred:
        if pred[cast] is None or po.get(cast) is None:
            nezname.append(cast)
            continue
        for k in sorted(pred[cast].keys() | po[cast].keys()):
            if pred[cast].get(k) != po[cast].get(k):
                zmeny.append(f"{cast}: {k}")
    return zmeny, nezname


# --- odpojenie internetu ------------------------------------------------------------

def pravidla_odpojenia(mac: list, siet: str, sekund: int = ODPOJENIE_S) -> str:
    """Pravidlá platia len pre vymenované sieťové karty. Karty zo zoznamu po čase vyradí samo jadro systému."""
    prvky = ", ".join(f"{m} timeout {sekund}s" for m in mac)
    return f"""table bridge rd_skuska
delete table bridge rd_skuska
table bridge rd_skuska {{
  set odpojene {{ type ether_addr; flags timeout; elements = {{ {prvky} }}; }}
  chain prechod {{
    type filter hook forward priority 0; policy accept;
    meta pkttype {{ broadcast, multicast }} accept
    ether saddr @odpojene meta l4proto {{ tcp, udp }} th dport {{ 53, 853 }} drop
    ether saddr @odpojene ether type ip ip daddr != {siet} drop
    ether saddr @odpojene ether type ip6 ip6 daddr != {{ fe80::/10, fc00::/7 }} drop
  }}
}}
"""


# --- skúška ----------------------------------------------------------------------------

class Skuska:
    def __init__(self, vysledky: Vysledky, odpovede: dict | None, meranie: Meranie):
        self.v, self.odp, self.meranie = vysledky, odpovede, meranie
        self.stav = vysledky.stav
        self._ha: Ha | None = None
        self._pokusy: dict = {}
        self._navod = " ".join("\n".join((STROM / "docs" / n).read_text(encoding="utf-8")
                                         for n in ("NAVOD-AGENT.md", "NAVOD-CLOVEK.md")).split())
        self.pred = {"05-ucty": self.bez_uctu_ai, "06-domacnost": self.ukazkovy_dom, "09-moduly": self.vyber_modulov,
                     "11-kanal": self.bez_kanala}
        # Človek koná, až keď krok povie, že naňho čaká. Potom sa krok zopakuje, tak to hovorí aj bin/domov dalsi.
        self.na_rade = {"03-trezor": self.obnovovaci_kod, "04-ha": self.ucet_a_token, "06-domacnost": self.profil_a_domacnost,
                        "12-zalohy": self.zalohy, "13-odovzdanie": self.prevezme_dom, "14-siet": self.rozhodne_o_sieti}
        self.po = {"08-hlas": self.skusobna_veta}

    @contextlib.contextmanager
    def _meraj(self, co: str):
        """Na čo ide čas. Tabuľka v správe ukáže, kde sa oplatí zrýchľovať."""
        zaciatok = time.monotonic()
        try:
            yield
        finally:
            casy = self.stav.setdefault("casy", {})
            casy[co] = round(casy.get(co, 0) + time.monotonic() - zaciatok, 1)

    # --- príkazy ---

    def domov(self, *argumenty, cas: float = 4 * 3600) -> tuple[int, dict | None, list]:
        """Spustí bin/domov s --json. Vráti kód, údaje a hlásenia presne tak, ako ich dostal agent."""
        zaciatok = time.time()
        kod, text, chyba = spusti([DOMOV, *argumenty, "--json"], cas=cas)
        data, riadky = rozbor_json(text)
        if data is not None and riadky:
            self.v.nalez(argumenty[0], f"bin/domov {argumenty[0]} --json vypíše pred JSON aj obyčajné vety, agent výstup "
                                       f"nemôže prečítať ako JSON.")
        riadky += [r for r in chyba.splitlines() if r.strip()]
        self.v.zapis("prikaz", prikaz=["bin/domov", *argumenty], kod=kod, trvanie_s=round(time.time() - zaciatok, 1),
                     data=data, hlasenia=riadky)
        for r in riadky + [h for h in (data or {}).get("hlasenia", []) if isinstance(h, str)]:
            self.posud(argumenty[1] if len(argumenty) > 1 else argumenty[0], r)
        return kod, data, riadky

    def _stroje(self) -> dict:
        try:
            return {m: z["id"] for m, z in json.loads(STROJE.read_text(encoding="utf-8")).items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}

    def mozog(self, *prikaz) -> list:
        id_ = self._stroje().get("mozog")
        if id_ is None:
            raise ChybaSkusky(f"V {STROJE} nie je číslo stroja mozog.")
        return ["pct", "exec", str(id_), "--", *prikaz]

    def ha(self) -> Ha:
        if self._ha is None:
            self._ha = Ha(self.adresa_ha(), self.v, self.stav["ucet"])
        return self._ha

    def adresa_ha(self) -> str:
        """Adresu vypíše kontrola kroku 01, tak to hovorí návod."""
        _, data, _ = self.domov("over", "01-stroje", cas=900)
        for z in self._zistenia(data):
            if m := re.search(r"Home Assistant beží na http://([\w.:-]*\w)", z["co"]):
                self.stav["adresa_ha"] = m[1]
                return m[1]
        raise ChybaHa("Kontrola kroku 01-stroje nevypísala adresu Home Assistanta.")

    @staticmethod
    def _zistenia(data: dict | None) -> list:
        if not data:
            return []
        zoznam = data.get("zistenia") or [z for k in data.get("kroky", []) for z in k.get("zistenia", [])]
        return [{"ok": z.get("ok") is True, "co": str(z.get("co", "")), "rada": str(z.get("rada", ""))} for z in zoznam]

    # --- hlásenia, ktorým by človek nerozumel ---

    def posud(self, krok: str, text: str) -> None:
        preco = [f"návod nespomína „{p}“" for p in dict.fromkeys(PRIKAZ_V_TEXTE.findall(text)) if p not in self._navod]
        if slova := list(dict.fromkeys(ZARGON.findall(text))):
            preco.append("odborné slová: " + ", ".join(slova))
        vzor = re.sub(r"\d+", "#", self.v.cisti(text))
        if preco and all(re.sub(r"\d+", "#", h["text"]) != vzor for h in self.stav["hlasenia"]):
            self.stav["hlasenia"].append({"krok": krok, "text": self.v.cisti(text), "preco": "; ".join(preco)})

    # --- kroky ---

    def over(self, id_: str) -> tuple[int, list]:
        """Kód a čo v kroku nie je v poriadku; prázdny zoznam znamená hotový krok."""
        kod, data, riadky = self.domov("over", id_, cas=3600)
        return kod, self._zle(id_, kod, data, riadky)

    def _zle(self, id_: str, kod: int, data, riadky: list) -> list:
        zistenia = self._zistenia(data)
        for z in zistenia:
            self.posud(id_, f"{z['co']} {'' if z['ok'] else z['rada']}".strip())
        zle = [{"co": z["co"], "rada": z["rada"]} for z in zistenia if not z["ok"]]
        if not zle and (kod != 0 or not zistenia):
            zle = [{"co": " ".join(riadky) or f"Príkaz skončil kódom {kod} bez vysvetlenia.", "rada": ""}]
        return zle

    def _caka_na(self, id_: str, zle: list) -> str:
        """Čo krok potrebuje a skúška to nemá. Vec, ktorá sa skúsila a nefungovala, je chyba, nie čakanie."""
        vzor, co = CAKA_NA.get(id_, ("(?!)", ""))
        return co if zle and all(re.search(vzor, z["co"]) and "Nefungovalo" not in z["rada"] for z in zle) else ""

    def _pockaj(self, id_: str, kod: int, zle: list) -> tuple[int, list]:
        """Hlásenie radí počkať, tak agent čaká a overuje."""
        koniec = time.time() + CAKANIE_S
        while (kod != CAKA_NA_CLOVEKA and any(POCKAJ.search(f"{z['co']} {z['rada']}") for z in zle)
               and time.time() < koniec and not self._caka_na(id_, zle)):
            with self._meraj("čakanie, keď hlásenie radí počkať"):
                time.sleep(PAUZA_S)
                kod, zle = self.over(id_)
        return kod, zle

    def _clovek(self, id_: str, kedy: str) -> str:
        """Odohrá časť človeka. Vráti chybu vetou, alebo prázdny text."""
        rola = getattr(self, kedy).get(id_)
        if rola is None:
            return ""
        try:
            with self._meraj("úlohy človeka aj s prvou zálohou"):
                rola()
        except (ChybaSkusky, OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError) as e:
            text = self.v.cisti(e if isinstance(e, (ChybaSkusky, OSError)) else f"Nečakaná odpoveď ({type(e).__name__}: {e}).")
            self.v.nalez(id_, f"Človeku sa jeho časť nepodarila: {text}")
            return text
        self.stav["kroky"][id_].setdefault("clovek_hotove", []).append(kedy)
        self.v.uloz()
        return ""

    def _uloha(self, id_: str, co: str, **polia) -> None:
        self.stav["kroky"].setdefault(id_, {"pokusy": []}).setdefault("clovek", []).append({"co": co, **polia})
        self.v.zapis("clovek", f"  človek: {co}", krok=id_, co=co, **polia)
        self.v.uloz()

    def _je_rad_na_cloveku(self, id_: str, kod: int, zle: list) -> bool:
        """Vec, ktorá človeku nefungovala, sa skúša znova aj bez toho, aby naňho krok čakal."""
        if id_ == "13-odovzdanie":
            return bool(zle)
        return id_ in self.na_rade and kod == CAKA_NA_CLOVEKA and not self._caka_na(id_, zle)

    def _po_dokonceni(self, id_: str) -> None:
        """Skúšobná veta nie je podmienkou kroku 08, človek ju povie raz, keď krok prejde."""
        if id_ in self.po and "po" not in self.stav["kroky"][id_].get("clovek_hotove", []):
            self._clovek(id_, "po")

    def _sprav(self, id_: str, zaznam: dict) -> tuple[int, list]:
        zaciatok = time.time()
        with self._meraj("prvé behy krokov"):
            kod, data, riadky = self.domov("sprav", id_)
        zle = self._zle(id_, kod, data, riadky)
        zaznam.update(kod=kod, hlasenia=riadky, zistenia=self._zistenia(data),
                      sprav_s=round(zaznam.get("sprav_s", 0) + time.time() - zaciatok, 1))
        return self._pockaj(id_, kod, zle) if data is not None else (kod, zle)

    def pokus(self, id_: str) -> list:
        """Jeden pokus o krok od začiatku do konca. Vráti, čo ostalo zle."""
        zaznam = {"zaciatok": cas_text(), "koniec": None, "kod": None, "hlasenia": [], "zle": []}
        self.stav["kroky"][id_]["pokusy"].append(zaznam)
        self.v.uloz()
        zaciatok = time.time()
        self.v.zapis("krok", f"{id_}: začínam", krok=id_)
        if chyba := self._clovek(id_, "pred"):
            zle = [{"co": chyba, "rada": ""}]
        else:
            kod, zle = self._sprav(id_, zaznam)
            predtym = None
            while zle != predtym and self._je_rad_na_cloveku(id_, kod, zle) and not self._clovek(id_, "na_rade"):
                predtym = zle                    # čo človek urobil a nič sa tým nezmenilo, to neopakuje
                kod, zle = self._sprav(id_, zaznam)
        zaznam.update(koniec=cas_text(), trvanie_s=round(time.time() - zaciatok, 1), zle=zle)
        self.v.uloz()
        return zle

    def krok(self, id_: str, nazov: str) -> bool:
        """Krok s jedným opakovaním. False znamená, že skúška končí."""
        self.meranie.faza = id_
        k = self.stav["kroky"].setdefault(id_, {"pokusy": []})
        k["nazov"] = nazov
        zle = []
        while self._pokusy.setdefault(id_, 0) < 2:
            self._pokusy[id_] += 1
            zle = self.pokus(id_)
            if not zle:
                self._hotovy(id_)
                self.v.zapis("krok", f"{id_}: hotový", krok=id_, stav="hotovy")
                self._po_dokonceni(id_)
                self.druhy_beh(id_)
                return True
            if co := self._caka_na(id_, zle):
                k["stav"], self.stav["cakaju"][id_] = "caka", co
                self.v.neskusane(id_, f"{NEDOKONCENY} {co}.")
                self.v.zapis("krok", f"{id_}: čaká na {co}", krok=id_, stav="caka")
                return True
            self.v.zapis("krok", f"{id_}: neprešiel: {zle[0]['co']}", krok=id_, stav="neprešiel", zle=zle)
        k["stav"] = "zlyhal"
        self.v.nalez(id_, "Krok zlyhal aj po zopakovaní: " + " ".join(f"{z['co']} {z['rada']}".strip() for z in zle) if zle
                     else "Krok sa po dokončení znova ukázal ako nehotový.")
        return False

    def _hotovy(self, id_: str) -> None:
        """Krok, ktorý minule čakal a dnes prešiel, už medzi neskúšané nepatrí."""
        self.stav["kroky"][id_]["stav"] = "hotovy"
        self.stav["neskusane"] = [x for x in self.stav["neskusane"]
                                  if x["krok"] != id_ or not x["co"].startswith(NEDOKONCENY)]

    def dalsi(self) -> tuple | None:
        """Ďalší krok podľa bin/domov dalsi. Keď ukazuje na krok, ktorý čaká, hľadá sa v zozname krokov."""
        with self._meraj("bin/domov dalsi, kontrola všetkých krokov"):
            kod, data, riadky = self.domov("dalsi", cas=3600)
        if data is None or "dalsi" not in data:
            self.v.nalez("dalsi", f"bin/domov dalsi zlyhal (kód {kod}): {' '.join(riadky)}")
            time.sleep(PAUZA_S)
            kod, data, riadky = self.domov("dalsi", cas=3600)
        if data is None or "dalsi" not in data:
            raise ChybaSkusky(f"bin/domov dalsi nepovedal ďalší krok (kód {kod}): {' '.join(riadky)}")
        d = data["dalsi"]
        if d is None:
            return None
        if d.get("clovek"):
            self.posud(d["id"], d["clovek"])
        if d["id"] not in self.stav["cakaju"]:
            return d["id"], d["nazov"]
        ostatne = [k for k in self._kroky() if k["stav"] == "nehotovy" and k["id"] not in self.stav["cakaju"]]
        if ostatne:
            self.v.nalez(d["id"], "bin/domov dalsi ukazuje stále na tento krok, hoci čaká na človeka. Agent, ktorý ide podľa "
                                  "neho, sa k ďalším krokom nedostane.")
        return (ostatne[0]["id"], ostatne[0]["nazov"]) if ostatne else None

    def _kroky(self) -> list:
        kod, data, riadky = self.domov("kroky", cas=3600)
        if data is None or "kroky" not in data:
            raise ChybaSkusky(f"bin/domov kroky nevypísal zoznam (kód {kod}): {' '.join(riadky)}")
        return data["kroky"]

    def dorovnaj(self) -> None:
        """Kroky hotové bez nás a kroky dokončené tesne pred prerušením; každý dostane aj druhý beh."""
        zoznam = self._kroky()
        self.stav["zoznam_krokov"] = [k["id"] for k in zoznam]
        for p in (p for k in self.stav["kroky"].values() for p in k["pokusy"] if p["koniec"] is None):
            p["prerusene"] = True
        for popis in zoznam:
            if popis["stav"] != "hotovy":
                continue
            id_, novy = popis["id"], popis["id"] not in self.stav["kroky"]
            k = self.stav["kroky"].setdefault(id_, {"pokusy": []})
            k["nazov"] = popis["nazov"]
            if novy:
                k["stav"] = "predtym"
            elif k.get("stav") != "predtym":
                self._hotovy(id_)
                self._po_dokonceni(id_)
            if "druhy_beh" not in k:
                self.druhy_beh(id_)

    def instaluj(self) -> int:
        self.stav["instalacia"] = "beží"
        self.stav["ucet"] = self.odp["ucet"]["prihlasenie"]
        self.stav["vety_plan"], self.stav["kontroly"] = self.odp["vety"], self.odp.get("kontroly")
        self.stav.setdefault("zaciatok", cas_text())
        self.v.uloz()
        self.stav["cakaju"] = {}                 # čo minule chýbalo, mohol správca medzitým doplniť
        self.dorovnaj()
        while (d := self.dalsi()) is not None:
            if not self.krok(*d):
                self.stav["instalacia"] = "zlyhala"
                return 1
        self.stav.update(instalacia="hotova", koniec=cas_text())
        self.v.zapis("instalacia", "Inštalácia prešla. Pokračujte príkazom nastroje/skuska_pocitac.py zaver.")
        return 0

    # --- druhý beh ---

    def druhy_beh(self, id_: str) -> None:
        pred, od = self.odtlacok(), time.time()
        with self._meraj("druhé behy krokov"):
            kod, _, riadky = self.domov("sprav", id_)
        zmeny, nezname = rozdiely(pred, self.odtlacok(od))
        self.stav["kroky"][id_]["druhy_beh"] = {"kod": kod, "trvanie_s": round(time.time() - od, 1), "zmeny": zmeny,
                                                "neporovnane": nezname, "hlasenia": riadky}
        if kod or zmeny:
            self.v.nalez(id_, f"Druhý beh hotového kroku skončil kódom {kod} a zmenil: {', '.join(zmeny[:8]) or 'nič'}"
                              + (f" a ďalších {len(zmeny) - 8}." if len(zmeny) > 8 else "."))
        self.v.uloz()

    def odtlacok(self, od: float | None = None) -> dict:
        """Stav domácnosti po častiach; None je časť, ktorá sa nedala prečítať. `od` je začiatok druhého behu.
        Časti na seba nečakajú, porovnanie by inak trvalo tak dlho ako samotný krok."""
        casti: dict = {"počítač": self._odtlacok_pocitaca}
        if "mozog" in self._stroje():
            casti["mozog"] = self._odtlacok_mozgu
        with self._meraj("porovnanie stavu pred druhým behom a po ňom"):
            if self.stav.get("ucet_ha"):
                with contextlib.suppress(ChybaHa):       # adresu zisťuje bin/domov, ten nesmie bežať popri ostatnom
                    self.ha()
                casti["Home Assistant"] = lambda: self._odtlacok_ha(od)
            with concurrent.futures.ThreadPoolExecutor(len(casti)) as bazen:
                return dict(zip(casti, bazen.map(lambda cast: cast(), casti.values())))

    def _odtlacok_mozgu(self) -> dict | None:
        kod, text, _ = spusti(self.mozog("sh", "-c", ODTLACOK_MOZGU), cas=600)
        return rozbor_odtlacku(text) or None if kod == 0 else None

    def _odtlacok_pocitaca(self) -> dict:
        vysledok, stroje = {}, self._stroje()
        for vzor in SUBORY_POCITACA:
            for c in sorted(Path("/").glob(vzor.lstrip("/"))):
                with contextlib.suppress(OSError):
                    vysledok[f"súbor {c}"] = hashlib.sha256(c.read_bytes()).hexdigest()
        with concurrent.futures.ThreadPoolExecutor(max(len(stroje), 1)) as bazen:       # nastavenie strojov je medzi súbormi
            stavy = bazen.map(lambda m: spusti(["qm" if m == "ha" else "pct", "status", stroje[m]])[1], stroje)
            vysledok.update(zip((f"stav stroja {m}" for m in stroje), stavy))
        return vysledok

    def _odtlacok_ha(self, od: float | None) -> dict | None:
        try:
            return self._nastavenie_ha(od)
        except ChybaHa:
            return None

    def _nastavenie_ha(self, od: float | None) -> dict:
        with self.ha().spojenie() as z:
            c = z("get_config")
            v = {"základné nastavenie": {k: c.get(k) for k in ("language", "country", "currency", "time_zone", "unit_system")}}
            for e in z("config_entries/get"):
                v[f"integrácia {e.get('domain')} {e.get('title')}"] = e.get("entry_id")
            for o in z("config/area_registry/list"):
                v[f"izba {o.get('area_id')}"] = o.get("name")
            for e in z("config/entity_registry/list"):
                v[f"entita {e.get('entity_id')}"] = [e.get(k) for k in ("name", "area_id", "disabled_by", "hidden_by")]
            for meno, komu in (z("homeassistant/expose_entity/list") or {}).get("exposed_entities", {}).items():
                v[f"ponuka pre hlas {meno}"] = komu
            v["reštart"] = od is not None and najstarsi_stav(z("get_states")) > od
        return v

    # --- úloha človeka -----------------------------------------------------------

    def obnovovaci_kod(self) -> None:
        self._odpis_kod("03-trezor", "v konzole stroja mozog si zobrazil obnovovací kód",
                        f"{V_KONZOLE}/domov-trezor", "obnovovaci-kluc")
        self.v.neskusane("03-trezor", "Vytlačenie obnovovacieho kódu a jeho odloženie mimo počítača.")

    def zaloz_domacnost(self) -> None:
        self._odpis_kod("06-domacnost", "v konzole stroja mozog založil domácnosť", f"{V_KONZOLE}/domov-clenovia", "zaloz")
        self.v.neskusane("06-domacnost", "Potvrdenie zmeny člena na skutočnom telefóne.")

    def _odpis_kod(self, krok: str, uloha: str, *prikaz) -> None:
        """Človek si v konzole zobrazí kód a prepíše poslednú skupinu. Kód ostane len v pamäti."""
        videl = {"zobrazil_sa": False, "znakov": 0}

        def posledna_skupina(text: str) -> str:
            m = OBNOVOVACI_KOD.search(text)
            if not m:
                raise ChybaCloveka("Konzola si pýta poslednú skupinu kódu, ale kód sa nezobrazil.")
            self.v.utaj(m[0])
            videl.update(zobrazil_sa=True, znakov=len(m[0].replace(" ", "")))
            return m[0].split()[-1]
        kod, text = v_terminali(self.mozog(*prikaz), [(re.compile(r"poslednú skupinu[^:]*: ?"), posledna_skupina)])
        self._uloha(krok, uloha, kod=kod, **videl)
        if kod or not videl["zobrazil_sa"]:
            dovod = "" if videl["zobrazil_sa"] else " " + " ".join(text.split())[-300:]
            raise ChybaCloveka(f"Obnovovací kód sa v konzole nepodarilo potvrdiť (kód {kod}).{dovod}")

    def ucet_a_token(self) -> None:
        self.v.neskusane("01-stroje", "Rezervácia adries strojov v routeri.")
        if self.stav.get("token_vlozeny"):
            return
        ha = self.ha()
        urobene = ha.zaloz_ucet(self.odp["ucet"]["meno"])
        self.stav["ucet_ha"] = True
        self._uloha("04-ha", "v Home Assistante vytvoril účet správcu", casti=urobene)
        token = ha.dlhodoby_token()
        kod, text = v_terminali(self.mozog(f"{V_KONZOLE}/domov-trezor", "vloz", "HA_TOKEN"),
                                [(re.compile(r"Hodnota \(nezobrazuje sa\): ?"), lambda _: token),
                                 (re.compile(r"Hodnota znova: ?"), lambda _: token)])
        self._uloha("04-ha", "v konzole stroja mozog vložil prístupový token", kod=kod)
        if token in text:
            self.v.nalez("04-ha", "Konzola pri vkladaní zobrazila token.")
        if kod:
            raise ChybaCloveka(f"Token sa nepodarilo vložiť do trezora (kód {kod}): {' '.join(self.v.cisti(text).split())[-300:]}")
        self.stav["token_vlozeny"] = True

    def bez_uctu_ai(self) -> None:
        self.v.neskusane("05-ucty", "Vloženie kľúča účtu AI a rozhovor s asistentkou.")

    def bez_kanala(self) -> None:
        self.v.neskusane("11-kanal", "Registrácia domácnosti u Redima a výmena správ.")

    def ukazkovy_dom(self) -> None:
        """Človek pridá zariadenia a zaradí ich do izieb. Sú vymyslené, do nastavenia ich pridá skuska_pocitac_dom.yaml."""
        ha = self.ha()
        if "demo" not in ha.zavolaj("get_config")["components"]:
            self._zapni_demo(ha)
        chcene = {e: (izba["nazov"], meno) for izba in self.odp["izby"] for e, meno in izba["zariadenia"].items()}
        dovod = self._pridaj_kameru(ha) if KAMERA in chcene else ""
        entity = self._pockaj_na_zariadenia(ha, set(chcene))
        with ha.spojenie() as z:
            izby = {o["name"]: o["area_id"] for o in z("config/area_registry/list")}
            if navyse := sorted(set(izby) - {i["nazov"] for i in self.odp["izby"]}):
                self.v.nalez("06-domacnost", f"Home Assistant už má izby, ktoré si človek nevybral: {', '.join(navyse)}. "
                                             f"Návod nehovorí, čo s nimi.")
            for izba in self.odp["izby"]:
                if izba["nazov"] not in izby:
                    izby[izba["nazov"]] = z("config/area_registry/create", name=izba["nazov"])["area_id"]
            self.stav["chybaju_zariadenia"] = chybaju = sorted(set(chcene) - set(entity))
            for e in sorted(set(chcene) & set(entity)):
                izba, meno = chcene[e]
                if entity[e].get("device_id"):
                    z("config/device_registry/update", device_id=entity[e]["device_id"], name_by_user=meno, area_id=izby[izba])
                else:
                    z("config/entity_registry/update", entity_id=e, name=meno, area_id=izby[izba])
        if chybaju:
            self.v.nalez("06-domacnost", f"Zariadenia zo súboru s odpoveďami v Home Assistante nie sú: {', '.join(chybaju)}.")
        if KAMERA in chybaju:                    # modul bez kamery by v kroku 09 zastavil celú skúšku
            self.odp["profil"]["domacnost"].setdefault("moduly", {})["kamery"] = False
            self.v.neskusane("06-domacnost", f"Kamery, vymyslená kamera sa nepridala. {dovod}".strip())
        self._uloha("06-domacnost", "pridal vymyslené zariadenia a zaradil ich do izieb",
                    izieb=len(self.odp["izby"]), zariadeni=len(chcene) - len(chybaju))
        self.v.neskusane("06-domacnost", "Pridanie skutočných zariadení, v skúške sú len vymyslené. Reproduktor dostane, čo má "
                                         "hrať, zvuk však nevydá. Telefón v dome nemá nikto.")

    def _pridaj_kameru(self, ha: Ha) -> str:
        """Kamera so súborom namiesto obrazu sa pridáva len formulárom. Druhú s tým istým súborom Home Assistant nezaloží. Vráti,
        prečo sa to nepodarilo."""
        try:
            tok = ha.http("POST", "/api/config/config_entries/flow", {"handler": "local_file"}, prihlaseny=True)
            odpoved = ha.http("POST", f"/api/config/config_entries/flow/{tok['flow_id']}", {"file_path": OBRAZ_KAMERY},
                              prihlaseny=True)
        except (ChybaHa, KeyError) as e:
            return str(e)
        return f"Formulár odmietol súbor: {odpoved['errors']}." if odpoved.get("errors") else ""

    def _pockaj_na_zariadenia(self, ha: Ha, chcene: set) -> dict:
        """Záznamy z registra. Čo nie je v nastavení Home Assistanta priamo, objaví sa v nich o chvíľu."""
        koniec = time.monotonic() + ZARIADENIA_S
        while True:
            entity = {e["entity_id"]: e for e in ha.zavolaj("config/entity_registry/list")}
            if chcene <= set(entity) or time.monotonic() > koniec:
                return entity
            time.sleep(PAUZA_STAVU_S)

    def _zapni_demo(self, ha: Ha) -> None:
        """Nové nastavenie sa najprv pripraví celé vedľa. Prerušený zápis by inak nechal Home Assistant s polovicou súboru."""
        skript = (f"f=/config/configuration.yaml; echo {OBRAZ} | base64 -d > {OBRAZ_KAMERY} && {{ grep -q '^demo:' $f || "
                  "{ cp -p $f $f.skuska && { [ -z \"$(tail -c1 $f)\" ] || echo; cat; } >> $f.skuska && mv $f.skuska $f; }; }")
        kod, _, chyba = spusti(self.mozog(
            "ssh", "-i", "/etc/kardea/ha_ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o",
            "ConnectTimeout=15", "-o", "UserKnownHostsFile=/etc/kardea/ha_known_hosts", f"root@{ha.host}", skript),
            vstup=VYMYSLENY_DOM.read_text(encoding="utf-8"))
        if kod:
            raise ChybaCloveka(f"Vymyslené zariadenia sa nepodarilo pridať (kód {kod}): {chyba.strip()[-300:]}")
        kontrola = ha.http("POST", "/api/config/core/check_config", {}, prihlaseny=True, cas=300)
        if kontrola.get("result") != "valid":
            raise ChybaCloveka(f"Home Assistant neprijal nastavenie s vymyslenými zariadeniami: {kontrola.get('errors')}")
        if kontrola.get("warnings"):             # časť s chybou by len potichu vynechal
            self.v.nalez("06-domacnost", f"Home Assistant má k vymysleným zariadeniam výhradu: {kontrola['warnings']}")
        ha.http("POST", "/api/config/automation/config/skuska_sirena", TICHA_SIRENA, prihlaseny=True)
        od = time.time()
        with contextlib.suppress(ChybaHa):       # reštart spojenie preruší skôr, než príde odpoveď
            ha.zavolaj("call_service", domain="homeassistant", service="restart", service_data={})
        while not ha.nabehol(od):
            if time.time() - od > NABEH_HA_S:
                raise ChybaCloveka("Home Assistant po pridaní vymyslených zariadení nenabehol do 15 minút.")
            time.sleep(PAUZA_NABEHU_S)

    # --- profil ---

    def _zo_stroja(self, cesta: str):
        kod, text, chyba = spusti(self.mozog("cat", cesta))
        if kod:
            raise ChybaCloveka(f"Súbor {cesta} sa nedá prečítať: {chyba.strip()}")
        return json.loads(text)

    def _na_stroj(self, cesta: str, data) -> None:
        """`tee` nechá súboru vlastníka aj práva."""
        kod, _, chyba = spusti(self.mozog("tee", cesta), vstup=json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        if kod:
            raise ChybaCloveka(f"Súbor {cesta} sa nedá zapísať: {chyba.strip()}")

    def profil_a_domacnost(self) -> None:
        """Prijatý návrh zanikne, po prerušení preto ostane len založiť domácnosť."""
        if not spusti(self.mozog("test", "-f", f"{NAVRH}/otazky.json"))[0]:
            self.potvrd_profil()
        self.zaloz_domacnost()

    def potvrd_profil(self) -> None:
        otazky = self._zo_stroja(f"{NAVRH}/otazky.json")
        profil = self.odp["profil"]
        bez_odpovede = [o["otazka"] for o in otazky if not ma_odpoved(o["id"], profil)]
        for text in bez_odpovede:
            self.v.nalez("06-domacnost", f"Na otázku súbor s odpoveďami nemá odpoveď, ostal návrh: {text}")
        for subor in ("domacnost", "miestnosti", "roly"):
            cesta = f"{NAVRH}/{subor}.json"
            data = self._zo_stroja(cesta)
            nove = dopln_profil(subor, data, profil.get(subor) or {})
            if subor == "roly":
                nove = bez_chybajucich(nove, self.stav.get("chybaju_zariadenia") or ())
            if nove != data:
                self._na_stroj(cesta, nove)
        self._uloha("06-domacnost", "odpovedal na otázky a súhlasil s návrhom", otazky=[o["otazka"] for o in otazky],
                    bez_odpovede=len(bez_odpovede))
        kod, data, riadky = self.domov("prijmi-profil")
        if kod:
            raise ChybaCloveka(f"Návrh profilu sa neprijal: {' '.join((data or {}).get('hlasenia', []) + riadky)}")

    def vyber_modulov(self) -> None:
        for id_, zapnuty in (self.odp["profil"].get("domacnost", {}).get("moduly") or {}).items():
            self._rozhodol("09-moduly", f"{'chce' if zapnuty else 'nechce'} modul {id_}", "modul",
                           "zapni" if zapnuty else "vypni", id_)

    # --- zálohy ---

    def zalohy(self) -> None:
        """Vyberie miesto zálohy alebo zálohu odloží. Keď miesto už je, spustí prvú zálohu."""
        try:
            data = json.loads(NASTAVENIE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        if data.get("zalohy"):                   # čo už v nastavení je, to neprepisuje
            self.stav["ulozisko"] = data["zalohy"]["ulozisko"]
            self.prva_zaloha()
        elif self.odp.get("zalohy"):
            data["zalohy"] = self.odp["zalohy"]
            zapis_subor(NASTAVENIE, json.dumps(data, ensure_ascii=False, indent=2) + "\n", 0o644)
            self._uloha("12-zalohy", "vybral miesto zálohy", ulozisko=data["zalohy"]["ulozisko"])
        else:
            self._rozhodol("12-zalohy", "nemá kam zálohovať a zálohu odložil", "zalohy", "odlozit")
            self.v.neskusane("12-zalohy", "Záloha a obnova z nej, počítač nemá iný disk na zálohy.")

    def _rozhodol(self, krok: str, co: str, *prikaz) -> None:
        """Rozhodnutie človeka, ktoré agent zapíše príkazom bin/domov."""
        kod, data, riadky = self.domov(*prikaz)
        self._uloha(krok, co, kod=kod)
        if kod:
            raise ChybaCloveka(f"Rozhodnutie sa nezapísalo: {' '.join((data or {}).get('hlasenia', []) + riadky)}")

    def rozhodne_o_sieti(self) -> None:
        """Vymyslená domácnosť medzi skutočné nepatrí."""
        self._rozhodol("14-siet", "sieť domácností nechce", "modul", "vypni", "siet")
        self.v.neskusane("14-siet", "Zapojenie do siete domácností.")

    def prva_zaloha(self) -> None:
        """To isté, čo v Proxmoxe tlačidlo Run now, a potom skúška obnovy."""
        kod, _, chyba = spusti(["vzdump", *self._stroje().values(), "--storage", self.stav["ulozisko"], "--mode", "snapshot",
                                "--compress", "zstd", "--quiet", "1"], cas=4 * 3600)
        self._uloha("12-zalohy", "spustil prvú zálohu", kod=kod)
        if kod:
            raise ChybaCloveka(f"Prvá záloha zlyhala (kód {kod}): {chyba.strip()[-300:]}")
        self.stav["obnova"] = self.skus_obnovu()

    def skus_obnovu(self) -> dict:
        zaciatok = time.time()
        kod, data, riadky = self.domov("skus-obnovu")
        return {"ok": kod == 0, "kod": kod, "trvanie_s": round(time.time() - zaciatok, 1),
                "hlasenia": (data or {}).get("hlasenia", []) + riadky}

    # --- vety a internet ---

    def veta(self, text: str, zariadenia: list, stav: str, *, staci_jedno=False) -> dict:
        """Pošle vetu ako aplikácia a pozrie sa, či sa zariadenia naozaj zmenili. Vopred ich dá do opačného stavu."""
        opak, dost = "off" if stav == "on" else "on", any if staci_jedno else all
        with self.ha().spojenie() as z:
            def stavy() -> dict:
                su = {s["entity_id"]: s["state"] for s in z("get_states")}
                return {e: su.get(e, "nie je") for e in zariadenia}

            def pockaj(hotovo) -> dict:
                koniec = time.monotonic() + ZMENA_STAVU_S
                while not hotovo(su := stavy()) and time.monotonic() < koniec:
                    time.sleep(0.5)
                return su
            for e, je in stavy().items():
                if je == stav:
                    z("call_service", domain=e.split(".")[0], service=f"turn_{opak}", service_data={}, target={"entity_id": e})
            pred, zaciatok = pockaj(lambda su: stav not in su.values()), time.monotonic()
            o = (z("conversation/process", text=text, language="sk") or {}).get("response") or {}
            trvanie = round(time.monotonic() - zaciatok, 2)
            po = pockaj(lambda su: dost(je == stav for je in su.values()))
        ok = (o.get("response_type") not in (None, "error") and stav not in pred.values()
              and dost(pred[e] == opak and po[e] == stav for e in zariadenia))
        return {"cas": cas_text(), "veta": text, "odpoved": rec(o), "ok": ok, "trvanie_s": trvanie, "pred": pred, "po": po}

    def _veta_z_planu(self, p: dict) -> dict:
        return self.veta(p["text"], [p["zariadenie"]], p["stav"])

    def zapis_vetu(self, kde: str, vysledok: dict) -> dict:
        self.stav["vety"].append({"kde": kde, **vysledok})
        if not vysledok["ok"]:
            chyba, odpoved = vysledok.get("chyba"), vysledok["odpoved"]
            if not chyba:
                chyba, odpoved = f"Veta „{vysledok['veta']}“ neurobila, čo mala. Dom odpovedal: „{odpoved}“.", ""
            self.v.nalez(kde, chyba + (f" Na vetu „{vysledok['veta']}“ dom odpovedal: „{odpoved}“." if odpoved else ""))
        self.v.zapis("veta", f"  veta „{vysledok['veta']}“: {'fungovala' if vysledok['ok'] else 'nefungovala'}", **vysledok)
        self.v.uloz()
        return vysledok

    def skusobna_veta(self) -> None:
        p = self.stav["vety_plan"][0]
        self.zapis_vetu("08-hlas", self._veta_z_planu(p))
        self.v.neskusane("08-hlas", "Veta povedaná nahlas do telefónu alebo hlasovej jednotky, v skúške sa vety píšu.")

    def _ide_internet(self) -> bool:
        return spusti(self.mozog("curl", "-sS", "-m", "8", "-o", "/dev/null", INTERNET[0]), cas=30)[0] == 0

    @contextlib.contextmanager
    def bez_internetu(self):
        """Odpojí stroje domácnosti od internetu, domáca sieť ide ďalej. Najviac na tri minúty, potom sa pripoja samy."""
        if not self._ide_internet():
            raise ChybaSkusky("Internet nešiel už pred odpojením.")
        mac, most = [], "vmbr0"
        for meno, id_ in self._stroje().items():
            text = spusti(["qm" if meno == "ha" else "pct", "config", id_])[1]
            mac += re.findall(r"^net\d+:.*?(?:hwaddr|virtio)=((?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2})", text, re.M)
            if m := re.search(r"^net0:.*\bbridge=(\w+)", text, re.M):
                most = m[1]
        try:
            a = next(a for r in json.loads(spusti(["ip", "-j", "-4", "addr", "show", most])[1]) for a in r["addr_info"])
            siet = str(ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}").network)
        except (ValueError, KeyError, StopIteration, TypeError):
            raise ChybaSkusky("Nedá sa zistiť domáca sieť, internet sa neodpojil.") from None
        if len(mac) < len(self._stroje()) or not mac:
            raise ChybaSkusky("Nedajú sa zistiť sieťové karty strojov, internet sa neodpojil.")
        od = time.monotonic()
        kod, _, chyba = spusti(["nft", "-f", "-"], vstup=pravidla_odpojenia(mac, siet))
        if kod:
            raise ChybaSkusky(f"Internet sa nepodarilo odpojiť: {chyba.strip()[:200]}")
        try:
            if self._ide_internet():
                raise ChybaSkusky("Internet šiel aj po odpojení, skúška by nič nedokázala.")
            yield
            if time.monotonic() - od > ODPOJENIE_S - 5:
                raise ChybaSkusky("Skúška trvala dlhšie než odpojenie internetu, nič nedokázala.")
        finally:
            spusti(["nft", "delete", "table", "bridge", "rd_skuska"])

    def veta_bez_internetu(self, kde: str, text: str, zariadenia: list, stav: str, **volby) -> dict | None:
        """None, keď sa internet nepodarilo odpojiť alebo skúška nič nedokázala."""
        try:
            self.ha().pristup()                  # adresa a prihlásenie sa zistia vopred, odpojenie trvá len tri minúty
            with self.bez_internetu():
                try:
                    vysledok = self.veta(text, zariadenia, stav, **volby)
                except ChybaHa as e:             # práve toto sa bez internetu stať nesmie
                    vysledok = {"cas": cas_text(), "veta": text, "odpoved": str(e), "ok": False, "trvanie_s": 0, "pred": {},
                                "po": {}}
        except ChybaSkusky as e:
            self.v.nalez(kde, f"Veta bez internetu sa nevyskúšala: {e}")
            self.v.neskusane(kde, f"Veta bez internetu „{text}“.")
            return None
        return self.zapis_vetu(kde, {**vysledok, "bez_internetu": True})

    # --- tri veci na odovzdanie ---

    def _vyskusaj(self, vec: str, co: str) -> dict | None:
        """Urobí presne to, čo je napísané v návrhu. None je vec, ktorú vie vyskúšať len človek."""
        kde, vety = "13-odovzdanie", [v.strip() for v in re.findall(r"„([^“]+)“", co)]
        svetla = [e for i in self.odp["izby"] for e in i["zariadenia"] if e.startswith("light.")]
        if vec == "povel" and vety:
            return self.zapis_vetu(kde, self.veta(vety[0], svetla, "on", staci_jedno=True))
        if vec == "bez-internetu" and vety:
            return self.veta_bez_internetu(kde, vety[0], svetla, "on", staci_jedno=True)
        if vec == "zhasni" and vety:
            return self.zapis_vetu(kde, self.veta(vety[-1], svetla[:2], "off"))
        if vec == "ticho" and len(vety) == 2:
            prepinac = ["input_boolean.redimo_domov_ticho"]
            zapnutie = self.zapis_vetu(kde, self.veta(vety[0], prepinac, "on"))
            vypnutie = self.zapis_vetu(kde, self.veta(vety[1], prepinac, "off"))
            return {**vypnutie, "ok": zapnutie["ok"] and vypnutie["ok"]}
        return None

    def tri_veci(self) -> None:
        """Zapisuje len to, čo sa naozaj stalo. Do poznámky dá, že to skúšal program."""
        kod, data, riadky = self.domov("skus-s-clovekom")
        if not data or "navrh" not in data:
            raise ChybaCloveka(f"Nedá sa zistiť, čo vyskúšať (kód {kod}): {' '.join(riadky)}")
        fungovalo = sum(v.get("vysledok") == "ano" for v in data["navrh"] + data["nahradne"])
        for v in data["navrh"] + data["nahradne"]:
            if fungovalo >= 3:
                break
            if v.get("vysledok") == "ano":
                continue
            if v["id"] == "budik" and self.stav["kontroly"]:       # zazvoní v závere
                continue
            vysledok = self._vyskusaj(v["id"], v["co"])
            if vysledok is None:
                self.v.neskusane("13-odovzdanie", v["co"])
                continue
            fungovalo += vysledok["ok"]
            self.domov("skus-s-clovekom", v["id"], "ano" if vysledok["ok"] else "nie", "skúšal program cez rozhranie, nie telefón")
        self.v.neskusane("13-odovzdanie", "Tri veci vyskúšal program, nie človek. Doklad nikto neprečítal a agentovi "
                                             "nikto neodobral prístup.")

    def potvrdi_pristup(self) -> None:
        """Kto skúšobný počítač spravuje, prihlasuje sa naň vlastným kľúčom. Agent je v skúške program a kľúč nemá."""
        kod, data, riadky = self.domov("pristup")
        if not data or "zoznam" not in data:
            raise ChybaCloveka(f"Nedá sa zistiť, kto má k počítaču prístup (kód {kod}): {' '.join(riadky)}")
        for p in (p for p in data["zoznam"] if p["stav"] == "cudzi"):
            kod, text = v_terminali([DOMOV, "pristup", "moj", p["id"]], [(re.compile(r"Napíšte áno: ?"), lambda _: "áno")])
            self._uloha("13-odovzdanie", f"vo svojom termináli potvrdil vlastný prístup „{p['meno']}“", kod=kod)
            if kod:
                raise ChybaCloveka(f"Vlastný prístup sa nepodarilo potvrdiť (kód {kod}): {' '.join(text.split())[-300:]}")

    def prevezme_dom(self) -> None:
        self.tri_veci()
        self.potvrdi_pristup()

    # --- záver ---------------------------------------------------------------------

    def zaver(self) -> int:
        z = self.stav["zaver"]
        if "restart" in z and z["restart"]["boot_id"] != BOOT_ID.read_text(encoding="ascii").strip():
            return self._po_restarte(z)
        for nazov, co, praca in (
                ("pokoj", "tiché minúty na meranie", self._pokoj), ("over_pred", "celá kontrola", self._cela_kontrola),
                ("obnova", "skúška obnovy", self._obnova), ("vety", "vety", self._vety),
                ("ozve_sa", "budík, rádio a zámok", self._ozve_sa)):
            if nazov not in z:
                self.meranie.faza = nazov
                self.v.zapis("zaver", f"Záver: {co}")
                with self._meraj(f"záver, {co}"):
                    z[nazov] = praca()
                self.v.uloz()
        self._restartuj(z)
        return 0

    def _pokoj(self) -> dict:
        time.sleep(TICHO_S)
        try:
            disk = self.ha().zavolaj("supervisor/api", endpoint="/host/info", method="get")
            return {"trvanie_s": TICHO_S, "disk_ha_gb": (disk or {}).get("disk_used")}
        except ChybaHa:
            return {"trvanie_s": TICHO_S, "disk_ha_gb": None}

    def _cela_kontrola(self) -> dict:
        return self._zhodnot(*self.domov("over", cas=3600))

    def _zhodnot(self, kod: int, data: dict | None, riadky: list) -> dict:
        zle = {k["id"]: [f"{n['co']} {n['rada']}".strip() for n in k["zistenia"] if not n["ok"]]
               for k in (data or {}).get("kroky", []) if not k["ok"]}
        if data is None:
            zle = {"over": riadky or [f"Kontrola skončila kódom {kod}."]}
        for id_ in zle:
            if id_ not in self.stav["cakaju"]:
                self.v.nalez(id_, f"Celá kontrola neprešla: {zle[id_][0] if zle[id_] else 'bez vysvetlenia'}")
        return {"cas": cas_text(), "kod": kod, "zle": zle}

    def _obnova(self) -> dict | None:
        if not self.stav.get("ulozisko"):
            self.v.neskusane("12-zalohy", "Skúška obnovy zo zálohy, počítač nemá iný disk na zálohy.")
            return None
        vysledok = self.stav.get("obnova") or {}
        if not vysledok.get("ok"):               # tú istú zálohu raz obnovil už krok 12, druhá obnova by nič nové nedokázala
            vysledok = self.skus_obnovu()
        if not vysledok["ok"]:
            self.v.nalez("12-zalohy", f"Skúška obnovy neprešla: {' '.join(vysledok['hlasenia'])}")
        return vysledok

    def _vety(self) -> list:
        vysledky = []
        for p in self.stav["vety_plan"]:
            try:
                vysledky.append(self.zapis_vetu("záver", self._veta_z_planu(p)))
            except ChybaHa as e:
                self.v.nalez("záver", f"Veta „{p['text']}“ sa nedala poslať: {e}")
            if p.get("bez_internetu"):
                vysledky.append(self.veta_bez_internetu("záver", p["text"], [p["zariadenie"]], p["stav"]))
        return [v for v in vysledky if v]

    # --- dom sa ozve a počúva ---

    def _povedz(self, text: str) -> str:
        """Napíše vetu ako človek v aplikácii a vráti, čo dom odpovedal."""
        return rec((self.ha().zavolaj("conversation/process", cas=30, text=text, language="sk") or {}).get("response") or {})

    def _pockaj_na(self, eid: str, hotovo, do: float) -> bool:
        while not (ano := hotovo(self.ha().stav(eid))) and time.monotonic() < do:
            time.sleep(PAUZA_STAVU_S)
        return ano

    def _stichne(self, eid: str, co: str) -> bool:
        """Medzi dvoma prehratiami melódie je chvíľu ticho aj vtedy, keď budík zvoní ďalej, preto sa pozrie dvakrát."""
        if not self._pockaj_na(eid, lambda s: not hra(co)(s), time.monotonic() + STICHNUTIE_S):
            return False
        time.sleep(PRESTAVKA_S)
        return not hra(co)(self.ha().stav(eid))

    def _ozve_sa(self) -> list:
        """Budík, rádio a žiadosť o odomknutie. Kým budík čaká na svoj čas, vyskúša sa ostatné."""
        k, zaciatok = self.stav.get("kontroly"), time.monotonic()
        if not k:
            self.v.neskusane("záver", "Budík, rádio a žiadosť o odomknutie, súbor s odpoveďami pre ne nemá vety.")
            return []

        def kontrola(praca, meno: str, veta: str = "text") -> dict:
            od = time.monotonic()
            try:
                odpoved, chyba = praca(k[meno], min(od + KONTROLA_S, zaciatok + OZVE_SA_S))
            except ChybaHa as e:                 # výpadok je výsledok tejto kontroly, ostatné môžu prejsť
                odpoved, chyba = "", str(e)
            return self.zapis_vetu("záver", {"cas": cas_text(), "veta": k[meno][veta], "odpoved": odpoved, "ok": not chyba,
                                             "trvanie_s": round(time.monotonic() - od, 1), "chyba": chyba})
        vysledky = [kontrola(self._nastav_budik, "budik"), kontrola(self._pusti_radio, "hudba"),
                    kontrola(self._poziada_o_zamok, "zamok")]
        if vysledky[0]["ok"]:
            time.sleep(max(0.0, zaciatok + BUDIK_NAJSKOR_S - time.monotonic()))
            vysledky.append(kontrola(self._zazvoni, "budik", "potom"))
        self.v.neskusane("záver", "Potvrdenie odomknutia. Telefón v dome nemá nikto a vymyslené tlačidlo sa stlačiť nedá.")
        return vysledky

    def _nastav_budik(self, p: dict, _do: float) -> tuple:
        odpoved = self._povedz(p["text"])
        return odpoved, "" if "zobudím" in odpoved else "Budík sa nenastavil, na zvonenie sa nečakalo."

    def _zazvoni(self, p: dict, do: float) -> tuple:
        zazvonil = self._pockaj_na(p["zariadenie"], hra(MELODIA), do)
        odpoved = self._povedz(p["potom"])       # aj budík, ktorý zvoní inde, má pred reštartom počítača stíchnuť
        if not zazvonil:
            return odpoved, f"Budík nezazvonil, na reproduktore {p['zariadenie']} sa melódia nepustila."
        return odpoved, "" if self._stichne(p["zariadenie"], MELODIA) else "Budík zazvonil, ale nedal sa vypnúť."

    def _pusti_radio(self, p: dict, do: float) -> tuple:
        odpoved, eid = self._povedz(p["text"]), p["zariadenie"]
        if not self._pockaj_na(eid, hra(RADIO), do):
            return odpoved, f"Reproduktor {eid} rádio nepustil."

        def vie(s: dict) -> bool:                # dom po ôsmich sekundách sám overí, či stanica naozaj hrá
            return (((s.get("attributes") or {}).get("prehravace") or {}).get(eid) or {}).get("stav") == "hra"
        overil = self._pockaj_na(STAV_HUDBY, vie, do)
        self._povedz(p["potom"])
        if not self._stichne(eid, RADIO):
            return odpoved, f"Rádio hralo, ale po vete „{p['potom']}“ neprestalo."
        return odpoved, "" if overil else "Reproduktor hral, ale dom si to neoveril."

    def _poziada_o_zamok(self, p: dict, do: float) -> tuple:
        """Kým dom pri tlačidle povie, o čo ide, a dohovorí, mal by chybný dom dosť času zámok odomknúť."""
        zamok, reproduktor = p["zariadenie"], p["reproduktor"]
        self.ha().zavolaj("call_service", domain="lock", service="lock", service_data={}, target={"entity_id": zamok})
        odpoved = self._povedz(p["text"])
        if "potvrďte" not in odpoved:
            chyba = "Dom o potvrdenie nepožiadal."
        elif not self._pockaj_na(reproduktor, hra(HLAS_DOMU), do) or not self._stichne(reproduktor, HLAS_DOMU):
            chyba = "Žiadosť čaká, ale dom pri tlačidle nepovedal, čo sa má stať."
        else:
            chyba = ""
        if (je := self.ha().stav(zamok)["state"]) != "locked":
            chyba = f"Zámok nie je zamknutý (stav {je}), hoci odomknutie nikto nepotvrdil."
        return odpoved, chyba

    def _restartuj(self, z: dict) -> None:
        """Po nábehu pokračuje jednotka systemd, aby sa čas meral hneď a nie až po prihlásení človeka. Reštart uprostred nočnej
        zálohy by nechal stroj zamknutý, preto sa na ňu najprv počká, tak ako to radí návod."""
        kod, _, riadky = self.domov("zalohy", "pockaj", cas=2 * 3600)
        if kod:
            self.v.nalez("záver", f"Počítač sa reštartuje počas zálohy. {' '.join(riadky)}".strip())
        zapis_subor(JEDNOTKA, "[Unit]\nDescription=Redimo Domov: dokončenie skúšky počítača\nWants=network-online.target\n"
                              "After=network-online.target pve-cluster.service\n\n[Service]\nType=exec\n"
                              f"ExecStart=/usr/bin/python3 -I {Path(__file__).resolve()} zaver\n\n"
                              "[Install]\nWantedBy=multi-user.target\n", 0o644)
        for prikaz in (["systemctl", "daemon-reload"], ["systemctl", "enable", JEDNOTKA.name]):
            kod, _, chyba = spusti(prikaz)
            if kod:
                raise ChybaSkusky(f"Pokračovanie po reštarte sa nepodarilo pripraviť, počítač sa nereštartoval: {chyba.strip()}")
        z["restart"] = {"zaciatok": cas_text(), "od": time.time(), "boot_id": BOOT_ID.read_text(encoding="ascii").strip()}
        self.v.uloz()
        self.v.zapis("restart", "Počítač sa reštartuje. Skúška sa po nábehu dokončí sama, výsledok bude v "
                                f"{self.v.priecinok / 'sprava.md'}.")
        kod, _, chyba = spusti(["systemctl", "reboot"])
        if kod:
            raise ChybaSkusky(f"Počítač sa nepodarilo reštartovať: {chyba.strip()}")

    def _po_restarte(self, z: dict) -> int:
        r = z["restart"]
        self.meranie.faza = "po reštarte"
        if "dom_nesiel_min" not in r:
            r["dom_nesiel_min"] = self._cakaj_na_dom(r["od"])
            if r["dom_nesiel_min"] is None:
                self.v.nalez("záver", "Dom sa po reštarte počítača do hodiny nerozbehol.")
            self.v.uloz()
        if "over_po" not in z:
            pred, koniec = set(z["over_pred"]["zle"]), time.time() + CAKANIE_S
            while True:
                kod, data, riadky = self.domov("over", cas=3600)
                if data and {k["id"] for k in data["kroky"] if not k["ok"]} <= pred or time.time() > koniec:
                    break
                time.sleep(PAUZA_S)
            r["kontrola_presla_min"] = round((time.time() - r["od"]) / 60, 1)
            z["over_po"] = self._zhodnot(kod, data, riadky)
            self.stav.setdefault("casy", {})["reštart počítača, kým prejde kontrola"] = round(r["kontrola_presla_min"] * 60)
        self.stav["skuska_dokoncena"] = cas_text()
        self.v.uloz()
        spusti(["systemctl", "disable", JEDNOTKA.name])
        JEDNOTKA.unlink(missing_ok=True)
        spusti(["systemctl", "daemon-reload"])
        self.v.zapis("zaver", "Skúška je dokončená.")
        return 0 if r["dom_nesiel_min"] is not None and set(z["over_po"]["zle"]) <= set(z["over_pred"]["zle"]) else 1

    def _cakaj_na_dom(self, od: float) -> float | None:
        """Dom ide, keď znova poslúchne vetu. Vráti minúty od príkazu na reštart."""
        p = self.stav["vety_plan"][0]
        self._ha = Ha(self.stav["adresa_ha"], self.v, self.stav["ucet"])
        pokusov = 0
        while time.time() - od < NABEH_POCITACA_S:
            with contextlib.suppress(ChybaSkusky, KeyError, TypeError):     # Home Assistant ešte len nabieha
                if (v := self._veta_z_planu(p))["ok"]:
                    self.zapis_vetu("po reštarte", v)
                    return round((time.time() - od) / 60, 1)
            time.sleep(PAUZA_NABEHU_S)
            pokusov += 1
            if pokusov % 12 == 0:                # router mohol dať inú adresu
                with contextlib.suppress(ChybaSkusky):
                    self._ha = Ha(self.adresa_ha(), self.v, self.stav["ucet"])
        return None


# --- odpovede na profil ------------------------------------------------------------

def ma_odpoved(id_: str, profil: dict) -> bool:
    d, miestnosti = profil.get("domacnost") or {}, profil.get("miestnosti") or {}
    if id_ == "vlastnik":
        return any(o.get("rola") == "vlastnik" for o in d.get("osoby", []))
    if id_ == "nazov-domacnosti":
        return "nazov" in d and "id" in d
    if id_ == "meno-asistentky":
        return "asistent" in d
    if id_ == "citlive":
        return "citlive" in d
    if id_ == "budiace-slovo":
        return "budiace_slovo" in (d.get("asistentka") or {})
    if id_ in ("kamery", "zavlaha"):
        return id_ in (d.get("moduly") or {})
    if rola := {"budik": "budik.reproduktor", "pocasie": "pocasie.domov", "kalendar": "kalendar.rodina"}.get(id_):
        return rola in (profil.get("roly") or {})
    druh, _, izba = id_.partition("-")
    if druh == "termostat":
        return f"termostat.{izba}" in (profil.get("roly") or {})
    return {"miestnost": "kde"}.get(druh, druh) in miestnosti.get(izba, {})


def dopln_profil(subor: str, data, odpovede):
    """Odpovede človeka vloží do návrhu, ostatné z návrhu nechá."""
    if subor == "miestnosti":
        return [{**m, **odpovede.get(m["id"], {})} for m in data]
    nove = {**data}
    for pole, hodnota in odpovede.items():
        if pole == "osoby":
            nove[pole] = _dopln_osoby(data.get("osoby", []), hodnota)
        elif isinstance(hodnota, dict) and isinstance(data.get(pole), dict):
            nove[pole] = {**data[pole], **hodnota}
        else:
            nove[pole] = hodnota
    return nove


def bez_chybajucich(roly: dict, chybaju) -> dict:
    """Rola so zariadením, ktoré v dome nie je, by zastavila krok 09 aj celú skúšku. Že chýba, hovorí už nález."""
    zoznamy = {r: [e for e in ([h] if isinstance(h, str) else h) if e not in chybaju] for r, h in roly.items()}
    return {r: roly[r] if isinstance(roly[r], str) else z for r, z in zoznamy.items() if z}


def _dopln_osoby(su: list, odpovede: list) -> list:
    osoby = [dict(o) for o in su]
    for o in odpovede:
        znama = next((s for s in osoby if s["meno"] == o["meno"] or s["id"] == o.get("id")), None)
        if znama is not None:
            znama.update({k: h for k, h in o.items() if k != "id"})
        else:
            osoby.append({"pritomnost": None, "oslovenie": o["meno"].split()[0], **o})
    return osoby


def nacitaj_odpovede(cesta: str) -> dict:
    try:
        data = json.loads(Path(cesta).read_text(encoding="utf-8"))
        dobre = (all(isinstance(data["ucet"][k], str) for k in ("meno", "prihlasenie"))
                 and all(isinstance(i["nazov"], str) and isinstance(i["zariadenia"], dict) for i in data["izby"])
                 and isinstance(data["profil"], dict) and len(data["vety"]) >= 2
                 and all(v["text"] and "." in v["zariadenie"] and v["stav"] in ("on", "off") for v in data["vety"])
                 and any(v.get("bez_internetu") for v in data["vety"])
                 and (data.get("kontroly") is None or all(isinstance(data["kontroly"][k][p], str)
                                                          for k, polia in KONTROLY.items() for p in polia))
                 and (data.get("zalohy") is None or isinstance(data["zalohy"]["ulozisko"], str)))
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ChybaSkusky(f"Súbor s odpoveďami {cesta} sa nedá použiť ({type(e).__name__}: {e}). Vzor je v "
                          f"nastroje/skuska_pocitac_odpovede.json.") from None
    if not dobre:
        raise ChybaSkusky(f"Súbor s odpoveďami {cesta} nie je úplný: treba dve vety, z nich jednu bez internetu. Vzor je v "
                          f"nastroje/skuska_pocitac_odpovede.json.")
    return data


# --- izolácia --------------------------------------------------------------------------

def nacitaj_zakazane(cesta: str) -> list:
    zoznam = []
    try:
        riadky = Path(cesta).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        raise ChybaSkusky(f"Zoznam zakázaných adries {cesta} sa nedá prečítať.") from None
    for cislo, riadok in enumerate(riadky, 1):
        casti = riadok.split("#")[0].split()
        if not casti:
            continue
        if len(casti) != 2 or not casti[1].isdigit() or not 0 < int(casti[1]) < 65536:
            raise ChybaSkusky(f"Zoznam zakázaných adries, riadok {cislo}: čaká sa „adresa port“.")
        try:
            ipaddress.ip_address(casti[0])       # meno, ktoré sa nedá rozlíšiť, by vyzeralo ako adresa bez odpovede
        except ValueError:
            raise ChybaSkusky(f"Zoznam zakázaných adries, riadok {cislo}: prvá má byť číselná adresa.") from None
        zoznam.append((cislo, casti[0], int(casti[1])))
    if not zoznam:
        raise ChybaSkusky(f"Zoznam zakázaných adries {cesta} je prázdny, izolácia sa nedá overiť.")
    return zoznam


def odpovie(adresa: str, port: int) -> bool:
    """Aj odmietnuté spojenie je odpoveď: adresa je dosiahnuteľná."""
    try:
        socket.create_connection((adresa, port), timeout=2).close()
        return True
    except ConnectionRefusedError:
        return True
    except OSError:
        return False


def ide_internet() -> bool:
    for url in INTERNET:
        try:
            urllib.request.urlopen(url, timeout=10).close()
            return True
        except urllib.error.HTTPError:
            return True
        except OSError:
            continue
    return False


def over_izolaciu(v: Vysledky, subor: str) -> bool:
    """Adresy sa do záznamu nepíšu, len čísla riadkov."""
    zoznam = nacitaj_zakazane(subor)
    with concurrent.futures.ThreadPoolExecutor(16) as bazen:
        zle = [c for (c, _, _), ano in zip(zoznam, bazen.map(lambda z: odpovie(z[1], z[2]), zoznam)) if ano]
    internet = ide_internet()
    v.stav["izolacia"] = {"cas": cas_text(), "ok": internet and not zle, "internet": internet, "adries": len(zoznam),
                          "odpovedali_riadky": zle, "subor": str(Path(subor).resolve())}
    v.uloz()
    v.zapis("izolacia", "Internet ide." if internet else "Internet nejde, inštalácia by nič nestiahla.", internet=internet)
    v.zapis("izolacia", f"Zo zakázaných adries odpovedali riadky {', '.join(map(str, zle))}. Skúška nie je oddelená, "
                        "inštalácia sa nespustí." if zle else f"Zo {len(zoznam)} zakázaných adries neodpovedala žiadna.")
    return v.stav["izolacia"]["ok"]


# --- správa -------------------------------------------------------------------------------

STAVY = {"hotovy": "hotový", "predtym": "hotový bez zásahu", "caka": "čaká", "zlyhal": "zlyhal"}
JEDNOTKY = {"pamat": ("pamäť", 1024 ** 3, "GB"), "jadra": ("procesor", 1, "jadra"), "disk": ("disk", 1024 ** 3, "GB")}


def _cas_slovom(s) -> str:
    return "–" if s is None else f"{s:.0f} s" if s < 90 else f"{s / 60:.1f} min"


def _bunka(text) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def udaje_spravy(v: Vysledky) -> dict:
    s = v.stav
    udaje = {k: s.get(k) for k in ("zaciatok", "koniec", "instalacia", "skuska_dokoncena", "izolacia", "kroky", "cakaju", "nalezy",
                                   "hlasenia", "neskusane", "vety", "zaver", "zoznam_krokov", "casy")}
    return {"vytvorene": cas_text(), **udaje, "merania": prehlad_merani(v.priecinok / "merania.jsonl")}


def _tabulka_krokov(kroky: dict, zoznam: list) -> list:
    r = ["| Krok | Stav | Začiatok | Koniec | Trvanie | Pokusov | Kód | Druhý beh |", "|---|---|---|---|---|---|---|---|"]
    for id_, k in sorted(kroky.items()):
        p, d = k["pokusy"], k.get("druhy_beh")
        druhy = "neskúšané" if d is None else (
            f"kód {d['kod']}, zmien {len(d['zmeny'])}" + (f", neporovnané: {', '.join(d['neporovnane'])}" if d["neporovnane"] else ""))
        r.append(f"| {id_} | {STAVY.get(k.get('stav'), 'nedokončený')} | {p[0]['zaciatok'] if p else '–'} | "
                 f"{(p[-1]['koniec'] or 'prerušené') if p else '–'} | "
                 f"{_cas_slovom(sum(x.get('trvanie_s') or 0 for x in p) if p else None)} | {len(p)} | "
                 f"{p[-1]['kod'] if p else '–'} | {druhy} |")
    r += [f"| {id_} | neskúšané | – | – | – | 0 | – | neskúšané |" for id_ in zoznam if id_ not in kroky]
    return r


def _tabulka_merani(merania: dict) -> list:
    if not merania:
        return ["neskúšané"]
    r = ["Bežne je priemer z celej skúšky, v pokoji priemer z tichých minút na začiatku záveru.", "",
         "| Čo | Veličina | Najviac | Bežne | V pokoji |", "|---|---|---|---|---|"]
    for meno, polia in sorted(merania.items()):
        for pole, h in sorted(polia.items()):
            nazov, delitel, jednotka = JEDNOTKY[pole]
            cisla = ["neskúšané" if h[k] is None else f"{h[k] / delitel:.1f} {jednotka}" for k in ("najviac", "bezne", "v_pokoji")]
            r.append(f"| {_bunka(meno)} | {nazov} | {' | '.join(cisla)} |")
    return r


def _zaver_textom(z: dict) -> list:
    def kontrola(k):
        if k is None:
            return "neskúšané"
        return "prešla" if not k["zle"] else "neprešla v krokoch " + ", ".join(sorted(k["zle"]))
    obnova, restart, ozve = z.get("obnova"), z.get("restart") or {}, z.get("ozve_sa")
    neslo = [f"„{v['veta']}“" for v in ozve or () if not v["ok"]]
    nesiel = restart.get("dom_nesiel_min", "neskúšané")
    disk = (z.get("pokoj") or {}).get("disk_ha_gb")
    return [f"- Celá kontrola pred reštartom: {kontrola(z.get('over_pred'))}",
            "- Skúška obnovy zo zálohy: " + ("neskúšané" if not obnova else
                                             f"{'prešla' if obnova['ok'] else 'neprešla'}, {_cas_slovom(obnova['trvanie_s'])}"),
            "- Dom zazvonil, zahral rádio a pri zámku počkal na potvrdenie: " + (
                "neskúšané" if not ozve else f"nie, neprešlo {', '.join(neslo)}" if neslo else "áno"),
            "- Dom po reštarte počítača nešiel: " + ("viac než hodinu" if nesiel is None else
                                                    nesiel if isinstance(nesiel, str) else f"{nesiel} min"),
            f"- Celá kontrola po reštarte: {kontrola(z.get('over_po'))}"
            + (f", skončila {restart['kontrola_presla_min']} min po reštarte" if "kontrola_presla_min" in restart else ""),
            f"- Obsadený disk Home Assistanta: {'neskúšané' if disk is None else f'{disk} GB'}"]


def text_spravy(u: dict) -> str:
    izolacia = u["izolacia"]
    r = ["# Skúška inštalácie na čistom počítači", "",
         f"Inštalácia: **{u['instalacia'] or 'neskúšané'}**. Začiatok {u['zaciatok'] or '–'}, koniec {u['koniec'] or '–'}.",
         f"Celá skúška: {'dokončená ' + u['skuska_dokoncena'] if u['skuska_dokoncena'] else 'nedokončená'}.",
         "Izolácia: " + ("neskúšané" if not izolacia else "v poriadku" if izolacia["ok"] else "neprešla") + ".",
         "", "## Kroky", "", *_tabulka_krokov(u["kroky"], u["zoznam_krokov"] or []), "", "## Nálezy", ""]
    r += [f"- {n['krok']}: {_bunka(n['co'])}" for n in u["nalezy"]] or ["Žiadne."]
    casy = sorted((u["casy"] or {}).items(), key=lambda x: -x[1])
    r += ["", "## Na čo išiel čas", "", *(["| Čo | Čas |", "|---|---|", *(f"| {co} | {_cas_slovom(s)} |" for co, s in casy)]
                                          if casy else ["neskúšané"])]
    zmeny = [f"- {i}: {_bunka(z)}" for i, k in sorted(u["kroky"].items()) for z in (k.get("druhy_beh") or {}).get("zmeny", [])]
    r += ["", "## Čo zmenil druhý beh hotového kroku", "", *(zmeny or ["Nič z toho, čo sa porovnalo."])]
    r += ["", "## Namerané hodnoty", "", *_tabulka_merani(u["merania"]), "", "## Vety", ""]
    if u["vety"]:
        r += ["| Kde | Veta | Internet | Výsledok | Odpoveď | Čas |", "|---|---|---|---|---|---|"]
        r += [f"| {v['kde']} | {_bunka(v['veta'])} | {'odpojený' if v.get('bez_internetu') else 'ide'} | "
              f"{'fungovala' if v['ok'] else 'nefungovala'} | {_bunka(v['odpoved'])} | {v['trvanie_s']} s |" for v in u["vety"]]
    else:
        r.append("neskúšané")
    r += ["", "## Záver", "", *_zaver_textom(u["zaver"]), "", "## Hlásenia, na ktorých by sa človek zasekol", "",
          "Vybral ich program podľa odborných slov a príkazov, ktoré návod nespomína. Prečítajte aj celý `zaznam.jsonl`.", ""]
    r += [f"- {h['krok']}: „{_bunka(h['text'])}“ ({h['preco']})" for h in u["hlasenia"]] or ["Žiadne."]
    r += ["", "## Neskúšané", "", *([f"- {n['krok']}: {_bunka(n['co'])}" for n in u["neskusane"]] or ["Nič."])]
    return "\n".join(r) + "\n"


def zapis_spravu(v: Vysledky) -> None:
    udaje = udaje_spravy(v)
    zapis_subor(v.priecinok / "sprava.json", v.cisti(json.dumps(udaje, ensure_ascii=False, indent=1)) + "\n")
    zapis_subor(v.priecinok / "sprava.md", v.cisti(text_spravy(udaje)))


# --- spustenie ------------------------------------------------------------------------------

def smie_bezat() -> bool:
    try:
        return ZNACKA.read_text(encoding="utf-8").strip() == "ano"
    except (OSError, UnicodeDecodeError):
        return False


@contextlib.contextmanager
def _priecinok_vysledkov():
    """Priečinok číta len správca a naraz v ňom pracuje jedna skúška."""
    VYSTUP.mkdir(mode=0o700, exist_ok=True)
    s = VYSTUP.lstat()
    if VYSTUP.is_symlink() or s.st_uid != os.geteuid() or s.st_mode & 0o077:
        raise ChybaSkusky(f"Priečinok {VYSTUP} vytvoril niekto iný alebo ho môžu čítať aj iní. Pozrite ho a premenujte.")
    with open(VYSTUP / "zamok", "w", encoding="utf-8") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ChybaSkusky("Skúška už beží. Počkajte, kým skončí.") from None
        yield


def _priprav(args, v: Vysledky) -> dict | None:
    """Čo musí platiť, skôr než sa niečo zmení. Vráti odpovede."""
    if args.prikaz == "zaver":
        if v.stav.get("instalacia") != "hotova":
            raise ChybaSkusky("Inštalácia ešte nie je hotová. Najprv dokončite príkaz instaluj.")
        return None
    odpovede = nacitaj_odpovede(args.odpovede)
    izolacia = v.stav.get("izolacia")
    if not izolacia:
        raise ChybaSkusky("Najprv overte izoláciu: nastroje/skuska_pocitac.py izolacia --zakazane SUBOR.")
    if not over_izolaciu(v, izolacia["subor"]):      # od poslednej kontroly sa sieť mohla zmeniť
        raise ChybaSkusky("Izolácia neprešla, inštalácia sa nespustila.")
    return odpovede


def _bez(args) -> int:
    with _priecinok_vysledkov():
        v = Vysledky(VYSTUP)
        if args.prikaz == "izolacia":
            ok = over_izolaciu(v, args.zakazane)
            zapis_spravu(v)
            return 0 if ok else 1
        odpovede = _priprav(args, v)
        meranie = Meranie(VYSTUP / "merania.jsonl")
        skuska = Skuska(v, odpovede, meranie)
        meranie.start()
        try:
            return skuska.instaluj() if args.prikaz == "instaluj" else skuska.zaver()
        except ChybaSkusky as e:
            v.nalez(args.prikaz, str(e))
            if args.prikaz == "instaluj":
                v.stav["instalacia"] = "zlyhala"
            return 1
        except KeyboardInterrupt:
            if args.prikaz == "instaluj":
                v.stav["instalacia"] = "prerušená"
            raise
        finally:
            meranie.zastav()
            v.uloz()
            zapis_spravu(v)


def _prerus(*_):
    raise KeyboardInterrupt


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="skuska_pocitac.py", description="Skúška inštalácie na čistom počítači.")
    pod = parser.add_subparsers(dest="prikaz", required=True)
    pod.add_parser("izolacia", help="overí, že skúška je oddelená").add_argument("--zakazane", required=True, metavar="SUBOR")
    pod.add_parser("instaluj", help="prejde celú inštaláciu").add_argument("--odpovede", required=True, metavar="SUBOR")
    pod.add_parser("zaver", help="záverečné skúšky a reštart počítača")
    args = parser.parse_args(argv)
    if not smie_bezat():
        print(f"Tento počítač nie je skúšobný: v {ZNACKA} nie je text „ano“. Nič sa nespustilo.", file=sys.stderr)
        return 2
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _prerus)
    try:
        return _bez(args)
    except ChybaSkusky as e:
        print(e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Prerušené. Ten istý príkaz bude pokračovať tam, kde skončil.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
