"""Skúška inštalácie na čistom počítači: celý beh proti falošnému bin/domov, pct a Home Assistantu.

Falošné príkazy sú skutočné procesy a Home Assistant skutočný server na tomto stroji. Tajomstvá vznikajú za behu.
"""
import base64
import hashlib
import importlib.util
import json
import os
import re
import secrets
import signal
import socket
import struct
import subprocess
import sys
import tarfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

from testy import pomoc_moduly as p
from testy import test_ha_straz as straz
from testy.test_modul_hudba import Stavy

KOREN = Path(__file__).resolve().parents[1]


def nacitaj(cesta):
    spec = importlib.util.spec_from_file_location("t_" + cesta.stem, cesta)
    modul = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modul
    spec.loader.exec_module(modul)
    return modul


sp = nacitaj(KOREN / "nastroje" / "skuska_pocitac.py")
ODPOVEDE = KOREN / "nastroje" / "skuska_pocitac_odpovede.json"
DOPLNOK = yaml.safe_load(sp.VYMYSLENY_DOM.read_text(encoding="utf-8"))
SVETLA = ("light.ceiling_lights", "light.kitchen_lights", "light.bed_light", "light.entrance_color_white_lights")
OBYVACKA, SPALNA, TELEVIZOR = (f"media_player.skuska_{x}" for x in ("obyvacka", "spalna", "televizor"))
ZAMOK, TLACIDLO = "lock.skuska_zamok", "binary_sensor.skuska_tlacidlo"
MELODIA, STANICA = "media-source://media_source/local/redimo_domov/budik.wav", "https://example.com/stanica.mp3"


def zariadenia(doplnok) -> dict:
    """entity_id -> (stav, atribúty, prístroj): čo z nastavenia vytvorí Home Assistant. Bez unique_id by nemalo záznam."""
    von = {}
    for h in doplnok["media_player"]:
        von["media_player." + p.slugify(h["name"])] = ("off" if h["device_class"] == "tv" else "idle"), h
    for domena, x in ((d, x) for blok in doplnok["template"] for d, zoznam in blok.items() for x in zoznam):
        von[f"{domena}.{p.slugify(x['name'])}"] = {"lock": "locked", "binary_sensor": "off"}.get(domena, x["state"]), x
    for x in (x["binary_sensor"] for x in doplnok["mqtt"]):
        von["binary_sensor." + p.slugify(x["device"]["name"])] = "unknown", x
    assert all(x.get("unique_id") for _, x in von.values())
    return {e: (stav, {k: x[k] for k in ("device_class", "unit_of_measurement") if k in x},
                (x.get("device") or {}).get("identifiers")) for e, (stav, x) in von.items()}


# Jeden program hrá všetky príkazy počítača; ktorý, pozná podľa mena. Svet si pamätá v súboroch vedľa.
PRIKAZY = r'''#!%(python)s
import getpass, json, os, signal, sys, time
D = %(svet)r
meno, a = os.path.basename(sys.argv[0]), sys.argv[1:]
c = lambda m: os.path.join(D, m)
je = lambda m: os.path.exists(c(m))
def citaj(m, inak=""):
    return open(c(m), encoding="utf-8").read() if je(m) else inak
def pis(m, text="1", ako="w"):
    os.makedirs(os.path.dirname(c(m)), exist_ok=True)
    open(c(m), ako, encoding="utf-8").write(text)
pis("argv.log", json.dumps([meno, *a]) + "\n", "a")

def stroj(a):
    if a[0] in ("domov-trezor", "domov-clenovia"):
        sys.exit("lxc-attach: Failed to exec " + a[0])       # PATH cez pct exec je /sbin:/bin:/usr/sbin:/usr/bin
    a = [a[0].replace("/usr/local/sbin/", ""), *a[1:]]
    if a in (["domov-trezor", "obnovovaci-kluc"], ["domov-clenovia", "zaloz"]):
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            sys.exit(3)
        kod = citaj("kod")
        print("Obnovovací kód trezora:\n\n" + kod + "\n")
        if input("Pre potvrdenie prepíšte poslednú skupinu znakov kódu: ") != kod.split()[-1]:
            sys.exit(1)
        pis("potvrdeny" if a[0] == "domov-trezor" else "zalozena")
        print("\033[2JObnovovací kód je potvrdený a zmazaný z obrazovky.")
    elif a[0] == "domov-trezor" and a[1] == "vloz":
        h = getpass.getpass("Hodnota (nezobrazuje sa): ")
        if h != getpass.getpass("Hodnota znova: "):
            sys.exit(1)
        pis("trezor/" + a[2], h)
    elif a[0] == "cat":
        if not je("mozog" + a[1]):
            sys.exit("cat: nie je")
        print(citaj("mozog" + a[1]), end="")
    elif a[0] == "tee":
        pis("mozog" + a[1], sys.stdin.read())
    elif a[0] == "ssh":
        pis("demo", sys.stdin.read())
    elif a[0] == "sh":
        print("%%064x  /etc/kardea/x" %% len(citaj("zmena_v_mozgu")))
        print("Id=mariadb.service\nActiveEnterTimestampMonotonic=5")
    elif a[0] == "curl":
        sys.exit(28 if je("nft") and not je("internet_nejde_vypnut") else 0)

def pristupy():
    return [{"id": i, "meno": m, "stav": "moj" if i in citaj("moje").split() else "cudzi"}
            for i, m in json.loads(citaj("kluce", "{}")).items()]

def zisti(id_):
    """Kontrola jedného kroku: (v poriadku, čo, rada)."""
    if id_ == "00-pripravenost":
        return True, "Počítač stačí.", ""
    if id_ != "12-zalohy" and not je("sprav/" + id_):
        return False, f"Krok {id_} ešte neprebehol.", f"Spustite krok {id_}."
    if id_ == "01-stroje":
        if not je("ha_stiahnuty"):
            pis("ha_stiahnuty")
            return False, "Home Assistant sa ešte pripravuje.", "Prvý štart trvá dlho; počkajte a overte znova."
        return True, f"Home Assistant beží na http://127.0.0.1:{citaj('port')}.", ""
    if id_ == "03-trezor":
        return je("potvrdeny"), "Obnovovací kód trezora.", "Zadajte domov-trezor vymysleny-prikaz."
    if id_ == "04-ha" and not je("trezor/HA_TOKEN"):
        return False, "Token Home Assistanta.", "Vložte ho v konzole."
    if id_ == "04-ha":
        return je("ha_nastaveny"), "Doplnky Home Assistanta.", "Spustite krok 04-ha."
    if id_ == "06-domacnost":
        return je("profil") and je("zalozena"), "Profil domácnosti.", "Potvrďte ho: bin/domov prijmi-profil."
    if id_ == "12-zalohy":
        if "zalohy" not in json.loads(citaj("instalacia.json", "{}")):
            return je("odlozena"), "Domácnosť sa nezálohuje.", "Vyberte iný disk, alebo zálohu odložte."
        return je("obnova"), "Prvá záloha a obnova z nej.", "Spustite zálohu."
    if id_ == "14-siet":
        return je("bez_siete"), "Sieť domácností čaká na vaše rozhodnutie.", "Chcete ju?"
    if id_ == "13-odovzdanie":
        v = json.loads(citaj("veci", "{}"))
        nie = [k for k in v if v[k] == "nie"]
        if list(v.values()).count("ano") < 3:
            return (False, "Skúška s človekom nie je hotová.",
                    f"Nefungovalo: {', '.join(nie)}." if nie else "Prejdite veci s človekom.")
        cudzie = [p["meno"] for p in pristupy() if p["stav"] == "cudzi"]
        return not cudzie, f"Do počítača sa dá prihlásiť cudzím kľúčom: {cudzie}.", "Odoberte ho."
    return True, "V poriadku.", ""

def kod_kroku(id_):
    """Ako bin/domov: 3 len vtedy, keď sa čaká už len na človeka."""
    ok, co, rada = zisti(id_)
    ludia = ("03-trezor", "04-ha", "06-domacnost", "12-zalohy", "13-odovzdanie", "14-siet")
    return 0 if ok else 1 if id_ not in ludia or rada.startswith(("Spustite krok", "Nefungovalo")) else 3

def domov(a):
    kroky = json.loads(citaj("kroky"))
    a = [x for x in a if x != "--json"]
    z = lambda i: dict(zip(("ok", "co", "rada"), zisti(i)))
    stavy = {i: "hotovy" if z(i)["ok"] else "nehotovy" for i in kroky} if a[0] in ("dalsi", "kroky") else {}
    popis = lambda i: {"id": i, "nazov": "Krok " + i, "stav": stavy[i], "clovek": ""}
    if a[0] == "kroky":
        von, kod = {"kroky": [popis(i) for i in kroky]}, 0
    elif a[0] == "dalsi":
        von, kod = {"dalsi": next((popis(i) for i in kroky if stavy[i] != "hotovy"), None)}, 0
    elif a[0] == "over":
        zoznam = [{"id": i, "ok": z(i)["ok"], "zistenia": [z(i)]} for i in (a[1:] or kroky)]
        kody = [kod_kroku(k["id"]) for k in zoznam]
        kod = 1 if 1 in kody else max(kody)
        von = {"ok": not kod, "kroky": zoznam}
    elif a[0] == "sprav":
        i = a[1]
        if je("prerus/" + i) and (i != "04-ha" or je("trezor/HA_TOKEN")):
            os.remove(c("prerus/" + i))
            os.kill(os.getppid(), signal.SIGTERM)
            time.sleep(30)
        zlyhani = int(citaj("zlyha/" + i, "0"))
        if zlyhani:
            pis("zlyha/" + i, str(zlyhani - 1))
            sys.exit("Nepodarilo sa dokončiť: disk je plný, pozrite journalctl -u nieco.")
        if i == "06-domacnost" and not je("profil"):
            for m, d in json.loads(citaj("navrh")).items():
                pis(f"mozog/etc/kardea/domacnost-navrh/{m}.json", json.dumps(d))
        if je("neposlusny/" + i):
            pis("zmena_v_mozgu", "x", "a")
        pis("sprav/" + i)
        if i == "04-ha" and je("trezor/HA_TOKEN"):
            pis("ha_nastaveny")
        print("Priebežné hlásenie kroku.")
        von, kod = {"id": i, "ok": z(i)["ok"], "zistenia": [z(i)]}, kod_kroku(i)
    elif a[0] == "prijmi-profil":
        pis("profil")
        von, kod = {"hlasenia": ["Profil prijatý."]}, 0
    elif a[0] == "skus-obnovu":
        pis("obnova")
        von, kod = {"hlasenia": ["Skúška obnovy prešla."]}, 0
    elif a[0] == "modul":
        if a[1:] == ["vypni", "siet"]:
            pis("bez_siete")
        von, kod = {"hlasenia": []}, 0
    elif a == ["zalohy", "pockaj"]:
        von, kod = {"hlasenia": ["Záloha beží už vyše hodiny."] if je("zaloha_bezi") else []}, int(je("zaloha_bezi"))
    elif a == ["zalohy", "odlozit"]:
        pis("odlozena")
        von, kod = {"hlasenia": ["Záloha je odložená."]}, 0
    elif a[0] == "pristup" and a[1:]:
        if not (sys.stdin.isatty() and sys.stdout.isatty()) or input("Je váš? Napíšte áno: ") != "áno":
            sys.exit(3)
        pis("moje", a[2] + "\n", "a")
        sys.exit(0)
    elif a[0] == "pristup":
        von, kod = {"zoznam": pristupy()}, 3 if any(p["stav"] == "cudzi" for p in pristupy()) else 0
    elif a[0] == "skus-s-clovekom":
        v = json.loads(citaj("veci", "{}"))
        if a[1:]:
            v[a[1]] = a[2]
            pis("veci", json.dumps(v))
        veci = [("povel", "Napíšte: „Zapni svetlo v obývačke.“ Svetlo sa má rozsvietiť."),
                ("bez-internetu", "Odpojte internet a napíšte: „Zapni svetlo v obývačke.“ Svetlo sa má rozsvietiť."),
                ("budik", "Nastavte budík o päť minút a počkajte. Má zazvoniť."), ("doklad", "Prečítajte si doklad."),
                ("zhasni", "Rozsvieťte dve svetlá a povedzte: „Zhasni všetky svetlá.“")]
        veci = [{"id": i, "co": co, "vysledok": v.get(i)} for i, co in veci]
        von, kod = {"navrh": veci[:3], "nahradne": veci[3:]}, 0 if a[1:] else 3
    print(json.dumps(von, ensure_ascii=False))
    sys.exit(kod)

if meno == "domov":
    domov(a)
elif meno == "pct" and a[0] == "exec":
    stroj(a[3:])
elif meno in ("pct", "qm"):
    if a[0] == "config":
        druh = "hwaddr" if meno == "pct" else "virtio"
        print(f"cores: 2\nnet0: name=eth0,bridge=vmbr0,{druh}=00:00:5E:00:53:0{a[1][-1]},ip=dhcp")
    else:
        print("status: running")
elif meno == "pvesh":
    print(json.dumps([{"type": "lxc", "status": "running", "name": "redimo-domov-mozog", "mem": 2 * 1024 ** 3, "maxmem": 9,
                       "cpu": 0.5, "maxcpu": 4, "disk": 3 * 1024 ** 3}]))
elif meno == "ip":
    print(json.dumps([{"addr_info": [{"local": "192.0.2.5", "prefixlen": 24}]}]))
elif meno == "nft":
    if a[0] == "-f":
        pis("nft", sys.stdin.read())
        pis("nft_naposledy", citaj("nft"))
    else:
        os.remove(c("nft"))
elif meno == "vzdump":
    pis("zaloha")
'''


class FalosnyHa(ThreadingHTTPServer):
    """Len to, čo skúška používa: úvodné nastavenie, prihlásenie a WebSocket."""

    daemon_threads = True

    def __init__(self, svet: Path):
        super().__init__(("127.0.0.1", 0), Obsluha)
        self.svet, self.port = svet, self.server_address[1]
        self.hotove, self.ucty, self.pristupy, self.dlhodobe = [], [], set(), []
        self.kody, self.vety, self.hluchy_bez_internetu = set(), [], False
        self.izby, self.automatizacie = {"kuchyna": "Kuchyňa", "obyvacia_izba": "Obývacia izba"}, []
        self.entity, self.stavy, self.komponenty = {}, {}, ["light"]
        self.chybaju, self.pokazene, self.formulare, self.zvoni = set(), set(), [], False    # čo dom nemá a čo nefunguje
        self.pridaj("zone.home", "0")

    def pridaj(self, eid, stav, zariadenie=None, **atributy):
        if eid not in self.chybaju:
            self.entity[eid] = {"entity_id": eid, "name": None, "area_id": None, "device_id": zariadenie}
            self.stavy[eid] = {"entity_id": eid, "state": stav, "attributes": atributy}
            self.zmenene(eid)

    def zmenene(self, eid):
        self.stavy[eid]["last_updated"] = datetime.now(timezone.utc).isoformat()

    def nastav(self, eid, stav, **atributy):
        self.stavy[eid]["state"] = stav
        self.stavy[eid]["attributes"].update(atributy)
        self.zmenene(eid)

    def hraj(self, eid, co, sekund=None):
        """Reproduktor dostal, čo má hrať. Melódiu a hlásenie dohrá, rádio hrá ďalej."""
        self.nastav(eid, "playing" if co else "idle", source=co)
        if sekund:
            threading.Timer(sekund, lambda: self.stavy[eid]["attributes"]["source"] == co and self.hraj(eid, "")).start()

    def restart(self):
        if (self.svet / "demo").exists() and "demo" not in self.komponenty:
            self.komponenty.append("demo")
            for i, e in enumerate((*SVETLA, "cover.garage_door", "valve.front_garden", "valve.orchard")):
                self.pridaj(e, "on", f"zar{i}")
            nastavenie = yaml.safe_load((self.svet / "demo").read_text(encoding="utf-8"))
            for e, (stav, atributy, zariadenie) in zariadenia(nastavenie).items():
                self.pridaj(e, stav, zariadenie, **atributy)
        if "demo" in self.komponenty:             # ukážková siréna po každom štarte húka
            stichne = any(a["triggers"][0]["event"] == "start" and a["actions"][0]["action"] == "siren.turn_off"
                          for a in self.automatizacie)
            self.pridaj("siren.siren", "off" if stichne else "on")
        for eid in self.stavy:
            self.zmenene(eid)

    def prikaz(self, m):
        typ = m["type"]
        if typ == "auth/long_lived_access_token":
            self.dlhodobe.append(secrets.token_urlsafe(100))
            return self.dlhodobe[-1]
        if typ == "get_config":
            return {"components": self.komponenty, "state": "RUNNING", "language": "sk"}
        if typ == "get_states":
            return list(self.stavy.values())
        if typ == "config/area_registry/list":
            return [{"area_id": i, "name": n} for i, n in self.izby.items()]
        if typ == "config/area_registry/create":
            self.izby["izba_%d" % len(self.izby)] = m["name"]
            return {"area_id": "izba_%d" % (len(self.izby) - 1), "name": m["name"]}
        if typ == "config/entity_registry/list":
            return list(self.entity.values())
        if typ in ("config/device_registry/update", "config/entity_registry/update"):
            for e in self.entity.values():
                if m.get("device_id", 0) == e["device_id"] or m.get("entity_id") == e["entity_id"]:
                    e.update(area_id=m["area_id"], meno=m.get("name_by_user") or m.get("name"))
            return {}
        if typ == "call_service":
            if m["service"] == "restart":
                self.restart()
            else:
                self.nastav(m["target"]["entity_id"], {"lock": "locked"}.get(m["service"], m["service"].removeprefix("turn_")))
            return {}
        if typ == "conversation/process":
            return self.veta(m["text"])
        return {"config_entries/get": [], "homeassistant/expose_entity/list": {"exposed_entities": {}},
                "supervisor/api": {"disk_used": 9.4}}[typ]

    def veta(self, text):
        odpojene = (self.svet / "nft").exists()
        self.vety.append((text, odpojene))
        ide, rec = not (odpojene and self.hluchy_bez_internetu), "Hotovo."
        if ide and text in self.dej:
            rec = self.dej[text](self) or rec
        elif ide:
            for e in {"Zapni svetlo v obývačke.": ["light.ceiling_lights"], "Zhasni svetlo v kuchyni.": ["light.kitchen_lights"],
                      "Vypni televízor.": [TELEVIZOR],
                      "Zhasni všetky svetlá.": ["light.ceiling_lights", "light.kitchen_lights"]}[text]:
                self.nastav(e, "on" if text.startswith("Zapni") else "off")
        return {"response": {"response_type": "action_done" if ide else "error",
                             "speech": {"plain": {"speech": rec if ide else "Nepodarilo sa."}}}}

    # --- čo dom robí s reproduktormi a so zámkom; čo je v `pokazene`, to nefunguje

    def budik(self):
        if "nastavenie" in self.pokazene:
            return "Nerozumela som, na kedy budík nastaviť. Nič som nemenila."
        self.zvoni = "budík" not in self.pokazene
        threading.Timer(0.3, self.melodia).start()
        return "Dobre, zobudím vás dnes o šiestej ráno."

    def melodia(self):
        """Kým budík nikto nevypne, melódia sa opakuje."""
        if self.zvoni:
            self.hraj(SPALNA, MELODIA, 0.5)
            threading.Timer(0.52, self.melodia).start()

    def vypni_budik(self):
        self.zvoni = "vypnutie" in self.pokazene
        if not self.zvoni:
            self.hraj(SPALNA, "")
        return "Budík je vypnutý."

    def radio(self):
        if "rádio" not in self.pokazene:
            self.hraj(OBYVACKA, STANICA)
            self.pridaj(sp.STAV_HUDBY, "teraz", prehravace={} if "overenie" in self.pokazene else {OBYVACKA: {"stav": "hra"}})
        return "Púšťam Rádio Slovensko v obývačke."

    def odomkni(self):
        if "zámok" in self.pokazene:
            self.nastav(ZAMOK, "unlocked")
        if "potvrdenie" in self.pokazene:
            return "Nikto nemá telefón ani tlačidlo na potvrdenie, urobte to ručne."
        if "hlásenie" not in self.pokazene:
            self.hraj(OBYVACKA, "media-source://tts/tts.vzor?message=x", 0.4)
        return "Poviem pri tlačidle, o čo ide, a potom ním žiadosť do minúty potvrďte."

    dej = {"Zobuď ma o tri minúty.": budik, "Vypni budík.": vypni_budik, "Pusti rádio v obývačke.": radio,
           "Vypni rádio v obývačke.": lambda self: self.hraj(OBYVACKA, ""), "Odomkni vchodové dvere.": odomkni}


class Obsluha(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, data, kod=200):
        telo = json.dumps(data).encode()
        self.send_response(kod)
        self.send_header("Content-Length", str(len(telo)))
        self.end_headers()
        self.wfile.write(telo)

    def _kod(self):
        self.server.kody.add(kod := secrets.token_hex(8))
        return kod

    def do_GET(self):
        s = self.server
        if self.path == "/api/websocket":
            return self._websocket()
        if self.path.startswith("/api/states/"):
            ma = self.headers["Authorization"].removeprefix("Bearer ") in s.pristupy
            stav = s.stavy.get(self.path.rsplit("/", 1)[1])
            return self._json(stav or {}, 401 if not ma else 200 if stav else 404)
        self._json([{"step": k, "done": k in s.hotove} for k in ("user", "core_config", "analytics", "integration")])

    def do_POST(self):
        s, telo = self.server, self.rfile.read(int(self.headers["Content-Length"]))
        prihlaseny = (self.headers.get("Authorization") or "").removeprefix("Bearer ") in s.pristupy
        if self.path == "/auth/token":
            kod = re.search(rb"(?:^|&)code=(\w+)", telo)[1].decode()
            if kod not in s.kody:
                return self._json({}, 400)
            s.kody.remove(kod)
            s.pristupy.add(p := secrets.token_urlsafe(60))
            return self._json({"access_token": p, "refresh_token": secrets.token_hex(20), "expires_in": 1800})
        data = json.loads(telo)
        if self.path == "/api/onboarding/users":
            s.ucty.append(data)
            s.hotove.append("user")
            return self._json({"auth_code": self._kod()})
        if self.path == "/auth/login_flow":
            return self._json({"flow_id": "tok1", "type": "form"})
        if self.path == "/auth/login_flow/tok1":
            ok = any((u["username"], u["password"]) == (data["username"], data["password"]) for u in s.ucty)
            return self._json({"type": "create_entry", "result": self._kod()} if ok else {"type": "form"})
        if not prihlaseny:
            return self._json({}, 401)
        if self.path.startswith("/api/onboarding/"):
            s.hotove.append(self.path.rsplit("/", 1)[1])
        if self.path.startswith("/api/config/automation/config/"):
            s.automatizacie.append(data)
        if self.path.startswith("/api/config/config_entries/flow"):
            s.formulare.append(data)
            if "file_path" not in data:
                return self._json({"type": "form", "flow_id": "f1"})
            if "kamera" in s.pokazene:
                return self._json({"type": "form", "errors": {"file_path": "not_readable_path"}})
            s.pridaj("camera." + Path(data["file_path"]).stem, "idle")
            return self._json({"type": "create_entry"})
        self._json({"result": "valid"})

    # --- WebSocket ---

    def _posli(self, data, druh=1, kus=None):
        telo = data if isinstance(data, bytes) else json.dumps(data).encode()
        casti = [telo] if kus is None else [telo[:kus], telo[kus:]]
        for i, c in enumerate(casti):
            hlava = bytes([(0x80 if i == len(casti) - 1 else 0) | (druh if i == 0 else 0)])
            dlzka = bytes([len(c)]) if len(c) < 126 else b"\x7e" + struct.pack(">H", len(c))
            self.connection.sendall(hlava + dlzka + c)

    def _prijmi(self):
        while True:
            a, b = self.rfile.read(2)
            n = b & 0x7F
            n = struct.unpack(">H", self.rfile.read(2))[0] if n == 126 else n
            assert b & 0x80, "klient musí rámce maskovať"
            maska, telo = self.rfile.read(4), self.rfile.read(n)
            telo = bytes(x ^ maska[i % 4] for i, x in enumerate(telo))
            if a & 0x0F == 10:
                assert telo == b"ping"
                continue
            return json.loads(telo)

    def _websocket(self):
        kluc = self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
        self.connection.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                                b"Sec-WebSocket-Accept: " + base64.b64encode(hashlib.sha1(kluc.encode()).digest()) + b"\r\n\r\n")
        self.close_connection = True
        self._posli({"type": "auth_required"})
        if self._prijmi()["access_token"] not in self.server.pristupy:
            return self._posli({"type": "auth_invalid"})
        self._posli(b"ping", 9)
        self._posli({"type": "auth_ok"}, kus=5)
        try:
            while True:
                m = self._prijmi()
                self._posli({"id": m["id"], "type": "result", "success": True, "result": self.server.prikaz(m)})
        except (ValueError, OSError):            # klient skončil
            pass


NAVRH_PROFILU = {
    "domacnost": {"id": "nova-domacnost", "nazov": "Nová domácnosť", "moduly": {"hlas": False, "kanal": False}, "citlive": {},
                  "osoby": [{"id": "jana_vzorova", "meno": "Jana Vzorová", "oslovenie": "Jana", "rola": "dospely",
                             "pritomnost": "person.jana_vzorova"}]},
    "miestnosti": [{"id": "obyvacka", "nazov": "Obývačka", "kde": "v obývačke"}], "roly": {},
    "otazky": [{"id": "vlastnik", "otazka": "Kto z osôb je vlastník domácnosti?"},
               {"id": "satelit-obyvacka", "otazka": "Ktorý satelit má počúvať?"}]}
KROKY = ["00-pripravenost", "01-stroje", "03-trezor", "04-ha", "06-domacnost", "08-hlas", "12-zalohy", "14-siet", "13-odovzdanie"]


class Svet:
    def __init__(self, tmp: Path):
        self.d = tmp / "svet"
        self.vystup = tmp / "vystup"
        self.odpovede = json.loads(ODPOVEDE.read_text(encoding="utf-8"))
        abeceda = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
        self.kod = " ".join("".join(secrets.choice(abeceda) for _ in range(4)) for _ in range(14))
        self.pis("kod", self.kod)
        self.pis("kroky", json.dumps(KROKY))
        self.pis("navrh", json.dumps(NAVRH_PROFILU))
        self.ha = FalosnyHa(self.d)
        self.pis("port", str(self.ha.port))
        threading.Thread(target=self.ha.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def pis(self, meno, text="1"):
        c = self.d / meno
        c.parent.mkdir(parents=True, exist_ok=True)
        c.write_text(text, encoding="utf-8")
        return c

    def argv(self, meno="domov"):
        c = self.d / "argv.log"
        riadky = [json.loads(r) for r in c.read_text(encoding="utf-8").splitlines()] if c.exists() else []
        return [r[1:] for r in riadky if meno in (None, r[0])]

    def kroky(self):
        """Kroky v poradí, v akom ich program robil, bez druhého behu hneď po dokončení."""
        poradie = [a[1] for a in self.argv() if a[0] == "sprav"]
        return [k for i, k in enumerate(poradie) if i == 0 or poradie[i - 1] != k]

    def instaluj(self):
        cesta = self.pis("odpovede.json", json.dumps(self.odpovede))
        return sp.main(["instaluj", "--odpovede", str(cesta)])

    def json(self, meno="sprava.json"):
        return json.loads((self.vystup / meno).read_text(encoding="utf-8"))

    def tajomstva(self):
        return [self.kod, self.kod.replace(" ", ""), *self.ha.dlhodobe, *self.ha.pristupy, *(u["password"] for u in self.ha.ucty)]


@pytest.fixture
def svet(tmp_path, monkeypatch):
    s = Svet(tmp_path)
    prikazy = tmp_path / "prikazy"
    prikazy.mkdir()
    program = PRIKAZY % {"python": sys.executable, "svet": str(s.d)}
    for meno in ("domov", "pct", "qm", "pvesh", "ip", "nft", "systemctl", "vzdump"):
        (prikazy / meno).write_text(program, encoding="utf-8")
        (prikazy / meno).chmod(0o755)
    s.pis("stroje.json", json.dumps({"ha": {"id": 101}, "mozog": {"id": 102}, "agenti": {"id": 103}}))
    for meno, hodnota in {
            "DOMOV": prikazy / "domov", "VYSTUP": s.vystup, "ZNACKA": s.pis("skusobny", "ano\n"), "STROJE": s.d / "stroje.json",
            "NASTAVENIE": s.d / "instalacia.json", "BOOT_ID": s.pis("boot_id", "prvy\n"), "JEDNOTKA": tmp_path / "rd.service",
            "MEMINFO": s.pis("meminfo", "MemTotal: 4194304 kB\nMemAvailable: 1048576 kB\n"), "SUBORY_POCITACA": (),
            "CESTA_PROGRAMOV": f"{prikazy}:{sp.CESTA_PROGRAMOV}", "MERAJ_S": 0.2, "PAUZA_S": 0, "PAUZA_NABEHU_S": 0.05,
            "ZMENA_STAVU_S": 0.6, "TICHO_S": 0.5, "ZARIADENIA_S": 0.3, "KONTROLA_S": 1.5, "OZVE_SA_S": 9, "BUDIK_NAJSKOR_S": 0.4,
            "STICHNUTIE_S": 0.8, "PRESTAVKA_S": 0.12, "PAUZA_STAVU_S": 0.02}.items():
        monkeypatch.setattr(sp, meno, hodnota)
    # Sieť v testoch nie je. Skutočné rozpoznanie odpovede majú vlastné testy nižšie.
    monkeypatch.setattr(sp, "ide_internet", lambda: True)
    monkeypatch.setattr(sp, "odpovie", lambda adresa, port: False)
    povodny = signal.getsignal(signal.SIGTERM)
    zakazane = s.pis("zakazane", "192.0.2.77 443\n")
    assert sp.main(["izolacia", "--zakazane", str(zakazane)]) == 0
    yield s
    s.ha.zvoni = False
    signal.signal(signal.SIGTERM, povodny)
    s.ha.shutdown()
    s.ha.server_close()


# --- inštalácia ---------------------------------------------------------------------------

def test_cela_instalacia_odohra_agenta_aj_cloveka(svet, capfd):
    svet.pis("kluce", json.dumps({"SHA256:spravca": "jana@notebook"}))
    assert svet.instaluj() == 0
    u = svet.json()
    assert svet.kroky() == KROKY
    assert {i: k["stav"] for i, k in u["kroky"].items()} == {
        **dict.fromkeys(KROKY, "hotovy"), "00-pripravenost": "predtym"}
    assert u["instalacia"] == "hotova" and all(len(k["pokusy"]) == 1 for i, k in u["kroky"].items() if i != "00-pripravenost")

    # Človek: kód sa zobrazil a potvrdil, účet vznikol raz, trezor dostal práve ten token, ktorý vydal Home Assistant.
    kod = u["kroky"]["03-trezor"]["clovek"][0]
    assert (kod["zobrazil_sa"], kod["znakov"], kod["kod"]) == (True, 56, 0)
    assert svet.ha.hotove == ["user", "core_config", "analytics", "integration"] and len(svet.ha.ucty) == 1
    assert (svet.d / "trezor" / "HA_TOKEN").read_text() == svet.ha.dlhodobe[0]
    svetlo = svet.ha.entity["light.ceiling_lights"]
    assert (svet.ha.izby[svetlo["area_id"]], svetlo["meno"]) == ("Obývačka", "Stropné svetlo")
    # Do Home Assistanta prišlo presne to, čo je v súbore. Zámok prístroj nemá, tlačidlo áno, kamera je z formulára.
    assert (svet.d / "demo").read_text(encoding="utf-8") == sp.VYMYSLENY_DOM.read_text(encoding="utf-8")
    assert [svet.ha.entity[e]["meno"] for e in (ZAMOK, TLACIDLO, sp.KAMERA)] == [
        "Vchodové dvere", "Tlačidlo na potvrdenie", "Kamera pri bráne"]
    assert svet.ha.formulare == [{"handler": "local_file"}, {"file_path": sp.OBRAZ_KAMERY}]
    # Počas alarmu sa Home Assistant nereštartuje a krok 08 by sa nedokončil.
    assert svet.ha.stavy["siren.siren"]["state"] == "off"

    # Odpovede sú v návrhu, ostatné z neho ostalo a nezodpovedaná otázka je v správe.
    d = json.loads((svet.d / "mozog/etc/kardea/domacnost-navrh/domacnost.json").read_text(encoding="utf-8"))
    assert [(o["id"], o["rola"], o["pritomnost"]) for o in d["osoby"]] == [
        ("jana_vzorova", "vlastnik", "person.jana_vzorova"), ("peter", "dospely", None)]
    chce = json.loads(ODPOVEDE.read_text(encoding="utf-8"))["profil"]["domacnost"]["moduly"]
    assert d["moduly"] == {**chce, "kanal": False}
    nalezy = " ".join(n["co"] for n in u["nalezy"])
    assert "Ktorý satelit má počúvať?" in nalezy and "Kto z osôb je vlastník" not in nalezy
    assert "v Home Assistante nie sú" not in nalezy
    assert "Obývacia izba" in nalezy                          # izba, ktorú si človek nevybral

    # Človek koná, až keď ho krok zavolá, a krok sa potom zopakuje. Bez iného disku zálohu odložil, sieť odmietol.
    prikazy = svet.argv()
    for krok, co in (("12-zalohy", ["zalohy", "odlozit", "--json"]), ("14-siet", ["modul", "vypni", "siet", "--json"])):
        i = prikazy.index(co)
        assert prikazy[i - 1] == prikazy[i + 1] == ["sprav", krok, "--json"], krok
    # Tri veci naozaj vyskúšal, doklad nechal človeku.
    assert json.loads((svet.d / "veci").read_text()) == {"povel": "ano", "bez-internetu": "ano", "zhasni": "ano"}
    assert ("Zapni svetlo v obývačke.", True) in svet.ha.vety
    neskusane = " ".join(n["co"] for n in u["neskusane"])
    assert "Prečítajte si doklad." in neskusane and "iný disk na zálohy" in neskusane
    assert "budík" not in neskusane                           # ten zazvoní v závere
    # Kľúč, ktorým sa na počítač prihlasuje, potvrdil vo svojom termináli. Bez toho by krok 13 hotový nebol.
    assert ["pristup", "moj", "SHA256:spravca"] in prikazy
    assert "potvrdil vlastný prístup „jana@notebook“" in u["kroky"]["13-odovzdanie"]["clovek"][-1]["co"]

    # Hotový krok sa spustil druhýkrát a nič nezmenil. Hlásenia sú zapísané presne.
    for i in KROKY:
        assert u["kroky"][i]["druhy_beh"]["zmeny"] == [] and u["kroky"][i]["druhy_beh"]["neporovnane"] == [], i
    assert u["kroky"]["04-ha"]["pokusy"][0]["hlasenia"] == ["Priebežné hlásenie kroku."]
    assert any("domov-trezor vymysleny-prikaz" in h["preco"] for h in u["hlasenia"])       # návod ho nespomína
    assert u["merania"]["redimo-domov-mozog"]["jadra"]["najviac"] == 2.0
    assert u["merania"]["počítač"]["pamat"]["najviac"] == 3 * 1024 ** 3

    # Tajomstvo nie je v argumentoch, na obrazovke ani v zázname. Heslo je len vo svojom súbore 600.
    out = capfd.readouterr()
    texty = [out.out, out.err, (svet.d / "argv.log").read_text(encoding="utf-8")]
    texty += [c.read_text(encoding="utf-8") for c in svet.vystup.iterdir() if c.name != "heslo_ha"]
    assert len(svet.tajomstva()) >= 5
    assert not [t[:4] for t in svet.tajomstva() for text in texty if t in text]
    assert (svet.vystup / "heslo_ha").stat().st_mode & 0o777 == 0o600
    sprava = (svet.vystup / "sprava.md").read_text(encoding="utf-8")
    assert "| 12-zalohy | hotový |" in sprava and "Celá skúška: nedokončená" in sprava and "neskúšané" in sprava
    # Správa povie, na čo išiel čas.
    assert {"prvé behy krokov", "druhé behy krokov", "bin/domov dalsi, kontrola všetkých krokov"} <= set(u["casy"])
    assert "| druhé behy krokov |" in sprava


def test_co_v_dome_chyba_nezastavi_instalaciu(svet):
    """Nález stačí. Rola s neznámym zariadením ani modul bez kamery by krokom 09 neprešli."""
    svet.ha.chybaju, svet.ha.pokazene = {TLACIDLO}, {"kamera"}
    assert svet.instaluj() == 0
    u = svet.json()
    assert any(n["co"].endswith(f"nie sú: {TLACIDLO}, {sp.KAMERA}.") for n in u["nalezy"])
    navrh = svet.d / "mozog/etc/kardea/domacnost-navrh"
    roly = json.loads((navrh / "roly.json").read_text(encoding="utf-8"))
    assert "potvrdenie.tlacidlo" not in roly and roly["pocasie.domov"] == "weather.demo_weather_south"
    assert json.loads((navrh / "domacnost.json").read_text(encoding="utf-8"))["moduly"]["kamery"] is False
    assert any("not_readable_path" in n["co"] for n in u["neskusane"])


def test_prerusena_skuska_pokracuje_kde_skoncila(svet):
    svet.pis("prerus/04-ha")
    assert svet.instaluj() == 1
    assert svet.json()["instalacia"] == "prerušená"
    urobene = len(svet.argv())
    assert svet.instaluj() == 0
    pokracovanie = [a[1] for a in svet.argv()[urobene:] if a[0] == "sprav"]
    assert pokracovanie[0] == "04-ha" and not {"01-stroje", "03-trezor"} & set(pokracovanie)
    assert len(svet.ha.ucty) == 1 and len(svet.ha.dlhodobe) == 1
    pokusy = svet.json()["kroky"]["04-ha"]["pokusy"]
    assert pokusy[0]["prerusene"] and pokusy[0]["koniec"] is None and pokusy[1]["kod"] == 0


def test_krok_ktory_zlyha_dvakrat_skusku_skonci(svet):
    svet.pis("zlyha/04-ha", "2")
    assert svet.instaluj() == 1
    u = svet.json()
    assert u["instalacia"] == "zlyhala" and u["kroky"]["04-ha"]["stav"] == "zlyhal"
    assert [p["kod"] for p in u["kroky"]["04-ha"]["pokusy"]] == [1, 1]
    assert svet.kroky()[-1] == "04-ha" and "06-domacnost" not in u["kroky"]
    assert any("disk je plný" in n["co"] for n in u["nalezy"])
    assert any("journalctl" in h["preco"] for h in u["hlasenia"])
    assert "| 06-domacnost | neskúšané |" in (svet.vystup / "sprava.md").read_text(encoding="utf-8")


def test_krok_ktory_zlyha_raz_sa_zopakuje(svet):
    svet.pis("zlyha/04-ha", "1")
    svet.pis("neposlusny/08-hlas")
    assert svet.instaluj() == 0
    u = svet.json()
    assert [p["kod"] for p in u["kroky"]["04-ha"]["pokusy"]] == [1, 0]
    # Krok, ktorý druhým behom niečo zmení, je nález, nie koniec skúšky.
    assert u["kroky"]["08-hlas"]["druhy_beh"]["zmeny"] == ["mozog: súbor /etc/kardea/x"]
    assert any(n["krok"] == "08-hlas" and "zmenil" in n["co"] for n in u["nalezy"])


def test_nefungujuca_vec_je_chyba_a_nie_cakanie(svet):
    svet.ha.hluchy_bez_internetu = True
    svet.pis("kroky", json.dumps([k for k in KROKY if k != "12-zalohy"]))
    assert svet.instaluj() == 1
    u = svet.json()
    assert u["kroky"]["13-odovzdanie"]["stav"] == "zlyhal" and json.loads((svet.d / "veci").read_text())["bez-internetu"] == "nie"
    assert any("neurobila, čo mala" in n["co"] for n in u["nalezy"])


def test_zaloha_na_vybrany_disk_necha_ostatne_nastavenie(svet):
    svet.pis("instalacia.json", json.dumps({"zostava": "najmensia"}))
    svet.odpovede["zalohy"] = {"ulozisko": "zalohy"}
    assert svet.instaluj() == 0
    assert json.loads((svet.d / "instalacia.json").read_text()) == {"zostava": "najmensia", "zalohy": {"ulozisko": "zalohy"}}
    assert svet.argv("vzdump")[0][:5] == ["101", "102", "103", "--storage", "zalohy"]
    assert svet.json()["kroky"]["12-zalohy"]["stav"] == "hotovy"
    # Tú istú zálohu záver druhý raz neobnovuje, výsledok prevezme.
    assert sp.main(["zaver"]) == 0
    assert svet.json()["zaver"]["obnova"]["ok"] and svet.argv().count(["skus-obnovu", "--json"]) == 1


# --- záver ----------------------------------------------------------------------------------

def test_zaver_vyskusa_vety_restartuje_a_po_nabehu_sa_dokonci(svet):
    assert sp.main(["zaver"]) == 2                            # bez hotovej inštalácie nie je čo skúšať
    assert svet.instaluj() == 0
    svet.ha.vety.clear()
    assert sp.main(["zaver"]) == 0
    assert svet.ha.vety == [("Zapni svetlo v obývačke.", False), ("Zapni svetlo v obývačke.", True), *((v, False) for v in (
        "Zhasni svetlo v kuchyni.", "Vypni televízor.", "Zobuď ma o tri minúty.", "Pusti rádio v obývačke.",
        "Vypni rádio v obývačke.", "Odomkni vchodové dvere.", "Vypni budík."))]
    assert [v["ok"] for v in svet.json()["zaver"]["ozve_sa"]] == [True] * 4
    assert svet.ha.stavy[ZAMOK]["state"] == "locked" and svet.ha.stavy[TELEVIZOR]["state"] == "off"
    assert "počkal na potvrdenie: áno" in (svet.vystup / "sprava.md").read_text(encoding="utf-8")
    pravidla = (svet.d / "nft_naposledy").read_text()
    assert all(f"00:00:5E:00:53:0{i} timeout 180s" in pravidla for i in (1, 2, 3))
    assert "ip daddr != 192.0.2.0/24 drop" in pravidla and not (svet.d / "nft").exists()
    assert svet.argv("systemctl")[-1] == ["reboot"] and " -I " in sp.JEDNOTKA.read_text(encoding="utf-8")
    assert ["zalohy", "pockaj", "--json"] in svet.argv()      # reštart uprostred nočnej zálohy by nechal stroj zamknutý
    u = svet.json()
    assert u["skuska_dokoncena"] is None and u["zaver"]["obnova"] is None and u["zaver"]["over_pred"]["zle"] == {}
    assert "po reštarte počítača nešiel: neskúšané" in (svet.vystup / "sprava.md").read_text(encoding="utf-8")

    stav = svet.json("stav.json")
    stav["zaver"]["restart"]["od"] -= 180                     # od príkazu na reštart prešli tri minúty
    (svet.vystup / "stav.json").write_text(json.dumps(stav), encoding="utf-8")
    svet.pis("boot_id", "druhy\n")
    kontrol = svet.argv().count(["over", "--json"])
    assert sp.main(["zaver"]) == 0
    assert svet.argv().count(["over", "--json"]) == kontrol + 1        # kontrola, ktorá prešla, sa hneď neopakuje
    u = svet.json()
    assert 3.0 <= u["zaver"]["restart"]["dom_nesiel_min"] < 4 and u["zaver"]["over_po"]["zle"] == {}
    assert u["skuska_dokoncena"] and not sp.JEDNOTKA.exists()
    assert u["merania"]["redimo-domov-mozog"]["pamat"]["v_pokoji"] == 2 * 1024 ** 3
    assert svet.argv("systemctl").count(["reboot"]) == 1


@pytest.mark.parametrize("pokazene, kontrol, slova", [
    ("nastavenie", 3, "Budík sa nenastavil"), ("budík", 4, f"Budík nezazvonil, na reproduktore {SPALNA}"),
    ("vypnutie", 4, "nedal sa vypnúť"), ("rádio", 4, f"Reproduktor {OBYVACKA} rádio nepustil"),
    ("overenie", 4, "dom si to neoveril"), ("potvrdenie", 4, "Dom o potvrdenie nepožiadal"),
    ("hlásenie", 4, "nepovedal, čo sa má stať"), ("zámok", 4, "stav unlocked")])
def test_dom_ktory_sa_neozve_ma_v_sprave_jasnu_vetu(svet, monkeypatch, pokazene, kontrol, slova):
    monkeypatch.setattr(sp, "KONTROLA_S", 0.8)
    monkeypatch.setattr(sp, "TICHO_S", 0)
    svet.pis("kroky", json.dumps(KROKY[:6]))
    svet.ha.pokazene = {pokazene}
    assert svet.instaluj() == 0 and sp.main(["zaver"]) == 0
    u = svet.json()
    vysledky = u["zaver"]["ozve_sa"]
    assert len(vysledky) == kontrol and [v["ok"] for v in vysledky].count(False) == 1
    assert [slova in n["co"] for n in u["nalezy"] if n["krok"] == "záver"] == [True]
    assert "počkal na potvrdenie: nie, neprešlo" in (svet.vystup / "sprava.md").read_text(encoding="utf-8")


def test_internet_ktory_sa_neodpojil_nic_nedokazuje(svet):
    svet.pis("internet_nejde_vypnut")
    svet.pis("kroky", json.dumps(KROKY[:-1]))
    assert svet.instaluj() == 0 and sp.main(["zaver"]) == 0
    u = svet.json()
    assert not any(v.get("bez_internetu") for v in u["vety"]) and not (svet.d / "nft").exists()
    assert any("Veta bez internetu" in n["co"] for n in u["neskusane"])


# --- kde sa skúšať nesmie ---------------------------------------------------------------------

@pytest.mark.parametrize("obsah", [None, "", "nie"])
def test_bez_znacky_sa_nic_nestane(tmp_path, monkeypatch, obsah):
    znacka = tmp_path / "skusobny"
    if obsah is not None:
        znacka.write_text(obsah)
    monkeypatch.setattr(sp, "ZNACKA", znacka)
    monkeypatch.setattr(sp, "VYSTUP", tmp_path / "vystup")
    monkeypatch.setattr(sp.subprocess, "Popen", lambda *a, **k: pytest.fail("nesmie nič spustiť"))
    monkeypatch.setattr(sp.socket, "create_connection", lambda *a, **k: pytest.fail("nesmie sa nikam pripojiť"))
    for prikaz in (["izolacia", "--zakazane", "x"], ["instaluj", "--odpovede", str(ODPOVEDE)], ["zaver"]):
        assert sp.main(prikaz) == 2
    assert not (tmp_path / "vystup").exists()


def test_zakazana_adresa_ktora_odpovie_zastavi_instalaciu(svet, monkeypatch, capfd):
    server = socket.create_server(("127.0.0.1", 0))
    skutocne = nacitaj(KOREN / "nastroje" / "skuska_pocitac.py")
    monkeypatch.setattr(sp, "odpovie", skutocne.odpovie)
    zoznam = svet.pis("zakazane", f"# cudzia domácnosť\n127.0.0.1 {server.getsockname()[1]}\n")
    assert sp.main(["izolacia", "--zakazane", str(zoznam)]) == 1
    assert svet.json()["izolacia"]["odpovedali_riadky"] == [2]
    assert svet.instaluj() == 2 and svet.argv() == []
    out = capfd.readouterr()
    assert "127.0.0.1" not in out.out + out.err + (svet.vystup / "zaznam.jsonl").read_text(encoding="utf-8")
    server.close()


@pytest.mark.parametrize("chyba, odpoved", [(TimeoutError(), False), (OSError(113, "nedá sa"), False),
                                            (ConnectionRefusedError(), True)])
def test_odmietnute_spojenie_je_odpoved(monkeypatch, chyba, odpoved):
    def pripoj(kam, timeout):
        assert timeout == 2
        raise chyba
    monkeypatch.setattr(sp.socket, "create_connection", pripoj)
    assert sp.odpovie("192.0.2.77", 443) is odpoved


@pytest.mark.parametrize("obsah", ["", "# nič\n", "192.0.2.77\n", "192.0.2.77 http\n", "preklep.example.com 443\n", "192.0.2.77 70000\n"])
def test_chybny_zoznam_adries_nie_je_dobra_izolacia(tmp_path, obsah):
    (tmp_path / "z").write_text(obsah, encoding="utf-8")
    with pytest.raises(sp.ChybaSkusky):
        sp.nacitaj_zakazane(str(tmp_path / "z"))


# --- časti -------------------------------------------------------------------------------------

def navrhni(odpovede, *navyse):
    """Skutočný návrh profilu nad vymysleným domom, v ktorom už človek zariadenia pomenoval a zaradil."""
    navrh = nacitaj(KOREN / "jadro" / "kardea" / "bin" / "kardea_navrh_profilu.py")
    vymyslene = zariadenia(DOPLNOK)
    oblasti = [{"area_id": f"izba{i}", "name": izba["nazov"]} for i, izba in enumerate(odpovede["izby"])]
    mena = {e: (meno, f"izba{i}") for i, izba in enumerate(odpovede["izby"]) for e, meno in izba["zariadenia"].items()}
    entity = [{"entity_id": e, "area_id": izba, "name": meno} for e, (meno, izba) in mena.items()]
    entity += [{"entity_id": e} for e in ("person.jana_vzorova", "weather.demo_weather_north", "weather.demo_weather_south")]
    entity += [{"entity_id": e} for e in navyse]
    stavy = [{"entity_id": e, "attributes": {**vymyslene.get(e, ("", {}))[1], "friendly_name": meno}}
             for e, (meno, _) in mena.items()]
    stavy += [{"entity_id": "cover.garage_door", "attributes": {"device_class": "garage"}},
              {"entity_id": "person.jana_vzorova", "attributes": {"friendly_name": odpovede["ucet"]["meno"]}}]
    assert set(vymyslene) <= set(mena)                        # čo je v súbore, to človek aj zaradil
    return navrh.navrh_z_udajov(oblasti, [], entity, stavy, ha_adresa="http://192.0.2.10")


def profil(tmp_path, *navyse):
    """Návrh, do ktorého človek zapísal odpovede zo vzoru, prečítaný skutočným programom."""
    odpovede = sp.nacitaj_odpovede(str(ODPOVEDE))
    n = navrhni(odpovede, *navyse)
    assert [o["otazka"] for o in n["otazky"] if not sp.ma_odpoved(o["id"], odpovede["profil"])] == []
    for subor in ("domacnost", "miestnosti", "roly", "stroje"):
        data = sp.dopln_profil(subor, n[subor], odpovede["profil"].get(subor, {})) if subor != "stroje" else n[subor]
        (tmp_path / f"{subor}.json").write_text(json.dumps(data), encoding="utf-8")
    return n, p.kardea_domacnost.nacitaj(tmp_path)


def test_vymysleny_dom_navrh_spozna_a_na_vsetko_ma_odpoved(tmp_path):
    n, prof = profil(tmp_path, "assist_satellite.vzor", "calendar.rodina")
    otazky = {o["id"] for o in n["otazky"]}
    assert {"vlastnik", "citlive", "kamery", "zavlaha", "kalendar", "pocasie", "budiace-slovo"} <= otazky and not n["nepolozene"]
    # Zariadenia spoznal návrh sám, v odpovediach sú len tri roly, ktoré vedieť nemohol.
    assert {r: prof.roly_zoznam(r) for r in (
        "budik.reproduktor", "tv.televizory", "dvere.vchod", "svetla.pohyb_predsien", "chladenie.mraznicka",
        "spotrebice.pracka", "kamery.zoznam", "zavlaha.okruhy", "potvrdenie.tlacidlo")} == {
        "budik.reproduktor": (SPALNA,), "tv.televizory": (TELEVIZOR,), "dvere.vchod": ("binary_sensor.skuska_vchod",),
        "svetla.pohyb_predsien": ("binary_sensor.skuska_pohyb",), "chladenie.mraznicka": ("sensor.skuska_mraznicka",),
        "spotrebice.pracka": ("sensor.skuska_pracka",), "kamery.zoznam": (sp.KAMERA,),
        "zavlaha.okruhy": ("valve.front_garden", "valve.orchard"), "potvrdenie.tlacidlo": (TLACIDLO,)}
    assert {m.id: m.reproduktor for m in prof.miestnosti if m.reproduktor} == {"obyvacka": OBYVACKA, "spalna": SPALNA}
    assert prof.moduly["spotrebice"] and prof.citlive_povolene("zamky") and not prof.citlive_povolene("brany")


PRIZNAKY = {"play_media": 512, "media_stop": 4096, "volume_set": 4, "turn_on": 128, "turn_off": 256}


class VymyslenyDom(p.Dom):
    """Skutočné moduly nad prehrávačmi zo súboru. Povel prehrávača je jedna služba so šablónami a jeho stav aj atribúty sú z
    pomocníkov, tak to robí integrácia universal Home Assistanta 2026.12."""

    def __init__(self, prof, **k):
        self.hraci = {"media_player." + p.slugify(h["name"]): h for h in DOPLNOK["media_player"]}
        povely = {povel for h in self.hraci.values() for povel in h["commands"]}
        stavy = {e: "unknown" for e in ("tts.piper", "tts.vzor_hlas", sp.STAV_HUDBY)}
        super().__init__(prof, stavy, moduly=("hlas", "budik", "hudba", "tv"), sluzby={
            "tts.speak": lambda dom, e, d: dom._sluzba("media_player.play_media", [d["media_player_entity_id"]], {
                "media_content_id": f"media-source://tts/{e}?message=x", "media_content_type": "music"}),
            **{f"media_player.{povel}": self._povel_hraca(povel) for povel in povely}}, **k)
        self.kto, self.states = {}, Stavy(self)
        self.env.globals["states"] = self.env.filters["states"] = self.states
        self.skripty.update(DOPLNOK["script skuska"])
        self.stavy.update({f"script.{s}": self._stav("off") for s in DOPLNOK["script skuska"]})
        for domena in ("input_text", "input_number", "input_select"):
            for meno, x in DOPLNOK[domena].items():
                self._zmen(f"{domena}.{meno}", x["initial"])
        self.start()

    @staticmethod
    def _povel_hraca(povel):
        def urob(dom, e, data):
            k = dom.hraci[e]["commands"][povel]
            ciel, udaje = k["target"]["entity_id"], dom.sablona(k["data"], data)
            if k["action"] == "script.turn_on":
                dom._skript(ciel, udaje["variables"])
            else:
                dom._sluzba(k["action"], [ciel], udaje)
        return urob

    def _zmen(self, entita, stav, atributy=None):
        self._pred = self.states[entita]
        super()._zmen(entita, stav, atributy)
        for e, h in self.hraci.items() if entita.startswith("input_") else ():
            zdroje = {meno: self.states(x) for meno, x in h.get("attributes", {}).items()}
            if "volume_level" in zdroje:
                zdroje["volume_level"] = p._cislo(float)(zdroje["volume_level"], None)
            vie = sum(PRIZNAKY[povel] for povel in h["commands"])
            self._pred = self.states[e]
            super()._zmen(e, self.sablona(h["state_template"], {}), {
                **zdroje, "device_class": h["device_class"], "supported_features": vie})

    # Modul hudba sa pýta, čo prehrávač hlásil pred zmenou, a na zmenu samotného atribútu tu netreba reagovať.
    def _spust_automatizaciu(self, a, t, polia):
        pred = {"from_state": self._pred} if "from_state" in polia and "for" not in t else {}
        super()._spust_automatizaciu(a, t, {**polia, **pred})

    def _stav_spustac(self, a, t, *zmena):
        if "attribute" not in t:
            super()._stav_spustac(a, t, *zmena)

    def hra(self, e, co):
        return sp.hra(co)({"state": self.states(e), "attributes": self.stavy[e]["atributy"]})


def test_na_vymyslenych_reproduktoroch_moduly_naozaj_hraju_a_stichnu(tmp_path):
    """To isté, čo v závere, len so skutočnými modulmi vo virtuálnom čase a s podmienkami, podľa ktorých rozhoduje skúška."""
    dom = VymyslenyDom(profil(tmp_path)[1])
    zaciatok = dom.teraz
    assert dom.states(OBYVACKA) == dom.states(SPALNA) == "idle" and dom.states(TELEVIZOR) == "off"
    assert "zobudím" in dom.povedz("RedimoDomovBudikNastav", minuty=3)

    assert "obývačke" in dom.povedz("RedimoDomovHudbaPusti", co="radio", izba="obyvacka")
    dom.cakaj(15)
    assert dom.hra(OBYVACKA, sp.RADIO) and dom.stavy[sp.STAV_HUDBY]["atributy"]["prehravace"][OBYVACKA]["stav"] == "hra"
    dom.povedz("RedimoDomovHudbaZastav", izba="obyvacka")
    dom.cakaj(5)
    assert dom.states(OBYVACKA) == "idle"

    # Hlásenie pri tlačidle: reproduktor ho prijme a po ňom je zase ticho, ďalšie preto nečaká na strop.
    odpoved = dom.spusti("redimo_domov_povedz", text="Čaká žiadosť.", miestnost="obyvacka", naliehave=True)
    assert odpoved == {"povedane": True, "napisane": False} and dom.states(OBYVACKA) == "idle"
    assert any(str(d["value"]).startswith(sp.HLAS_DOMU) for _, d in dom.sluzby_volane("input_text.set_value"))

    while not dom.hra(SPALNA, sp.MELODIA) and (dom.teraz - zaciatok).total_seconds() < 300:
        dom.cakaj(1)
    assert sp.BUDIK_NAJSKOR_S <= (dom.teraz - zaciatok).total_seconds() <= sp.BUDIK_NAJSKOR_S + 65
    dom.cakaj(60)
    # Budík púšťa melódiu znova, až keď dohrala. Reproduktor, ktorý by nestíchol, by ju dostal raz.
    prehrate = [d for _, d in dom.sluzby_volane("media_player.play_media") if d["media_content_id"] == MELODIA]
    assert len(prehrate) >= 6 and dom.hra(SPALNA, sp.MELODIA)
    assert dom.povedz("RedimoDomovBudikVypni", co="vypni").startswith("Budík je vypnutý.")
    dom.cakaj(sp.PRESTAVKA_S)
    assert not dom.hra(SPALNA, sp.MELODIA)
    dom.cakaj(30)
    assert dom.states(SPALNA) == "idle"

    dom._sluzba("media_player.turn_on", [TELEVIZOR], {})
    assert dom.states(TELEVIZOR) == "on"
    dom.povedz("RedimoDomovTvVypni")
    assert dom.states(TELEVIZOR) == "off"


def test_vymyslene_tlacidlo_staci_na_ziadost_ktora_caka(monkeypatch):
    """Tlačidlo z MQTT patrí prístroju, preto naň žiadosť bez telefónu čaká. Podľa slova „potvrďte“ to v závere spozná skúška."""
    async def dej(ha, domov, modul):
        vety = modul.vybavenie.zi
        ha.data.pop("mobile_app")
        odpoved = (await straz.povedz(ha, "odomkni", "predné dvere")).text
        assert odpoved == vety.POSLANA_TLACIDLO and "potvrďte" in odpoved
        assert not any("potvrďte" in veta for veta in (vety.NIKTO, vety.NEPOVOLENE, vety.NESMIE, vety.RUCNE))
        await ha.posun(70)
        assert straz.otvorene(ha) == []
    dom = straz.s_tlacidlom(eid=TLACIDLO, stav=zariadenia(DOPLNOK)[TLACIDLO][0], platforma="mqtt")
    straz.beh(monkeypatch, dej, "zamky", ha=dom, tlacidla=[TLACIDLO])


def test_neuplne_odpovede_povedia_co_treba(tmp_path):
    data = json.loads(ODPOVEDE.read_text(encoding="utf-8"))
    bez_zamku = {k: v for k, v in data["kontroly"].items() if k != "zamok"}
    for zmena in ({"vety": data["vety"][1:] * 2}, {"izby": None}, {"zalohy": {}}, {"kontroly": bez_zamku}):
        (tmp_path / "o.json").write_text(json.dumps({**data, **zmena}), encoding="utf-8")
        with pytest.raises(sp.ChybaSkusky, match="skuska_pocitac_odpovede.json"):
            sp.nacitaj_odpovede(str(tmp_path / "o.json"))


def test_odtlacok_pozna_zmenu_restart_aj_cast_ktora_sa_neda_precitat():
    text = ("a" * 64 + "  /etc/x\nprava\t/etc/odkaz\t777 root:root /run/y\n"
            "Id=mariadb.service\nActiveEnterTimestampMonotonic=5\n\nId=qdrant.service\nActiveEnterTimestampMonotonic=7\n")
    pred = {"mozog": sp.rozbor_odtlacku(text), "Home Assistant": {"a": 1}}
    po = {"mozog": sp.rozbor_odtlacku(text.replace("=7", "=9").replace("777", "755")), "Home Assistant": None}
    assert sp.rozdiely(pred, pred) == ([], [])
    assert sp.rozdiely(pred, po) == (["mozog: práva /etc/odkaz", "mozog: štart služby qdrant.service"], ["Home Assistant"])


def test_vydanie_skusku_neobsahuje(tmp_path):
    vydaj = nacitaj(KOREN / "nastroje" / "vydaj.py")
    repo, mimo = tmp_path / "repo", sorted(vydaj.doma.MIMO_VYDANIA)

    def git(*a):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.com", *a],
                              check=True, capture_output=True, text=True).stdout.strip()
    (repo / "nastroje").mkdir(parents=True)
    git("init", "-q")
    (repo / "VERZIA").write_text("2026.12.9\n")
    (repo / "ZMENY.md").write_text("## 2026.12.9\nSúhlas: žiadny\n- Zmena.\n", encoding="utf-8")
    vydane = {"nastroje/iny.py", "rd/kluce/redimo-2026-1.pub", "rd/kluce/redimo-2026-2.pub", *vydaj.LICENCIA}
    (tmp_path / "zakazane").write_text("slovo:nenajdeslo\n")
    for cislo, subory in enumerate((sorted(vydane), mimo)):         # aj staršie vydanie, ktoré skúšku ešte nemá
        for s in subory:
            (repo / s).parent.mkdir(parents=True, exist_ok=True)
            (repo / s).write_text(s)
        git("add", "-A")
        git("commit", "-q", "-m", "zmena")
        von = tmp_path / f"von{cislo}"
        assert vydaj.main(["zostav", "--repo", str(repo), "--ref", "HEAD", "--vystup", str(von), "--predosle", "nic",
                           "--zakazane", str(tmp_path / "zakazane")]) == 0
        with tarfile.open(next(von.glob("*.tar.gz"))) as t:
            assert {c.name for c in t if c.isfile()} == {"VERZIA", "ZMENY.md", *vydane}
    assert all((KOREN / s).is_file() for s in mimo)
