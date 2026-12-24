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

KOREN = Path(__file__).resolve().parents[1]


def nacitaj(cesta):
    spec = importlib.util.spec_from_file_location("t_" + cesta.stem, cesta)
    modul = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modul
    spec.loader.exec_module(modul)
    return modul


sp = nacitaj(KOREN / "nastroje" / "skuska_pocitac.py")
ODPOVEDE = KOREN / "nastroje" / "skuska_pocitac_odpovede.json"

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
    if a[0] == "domov-trezor" and a[1] == "obnovovaci-kluc":
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            sys.exit(3)
        kod = citaj("kod")
        print("Obnovovací kód trezoru domácnosti:\n\n" + kod + "\n")
        if input("Pre potvrdenie prepíšte poslednú skupinu znakov kódu: ") != kod.split()[-1]:
            sys.exit(1)
        pis("potvrdeny")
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
        pis("demo")
    elif a[0] == "sh":
        print("%%064x  /etc/kardea/x" %% len(citaj("zmena_v_mozgu")))
        print("Id=mariadb.service\nActiveEnterTimestampMonotonic=5")
    elif a[0] == "curl":
        sys.exit(28 if je("nft") and not je("internet_nejde_vypnut") else 0)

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
        return je("potvrdeny"), "Obnovovací kód trezoru.", "Zadajte domov-trezor obnovovaci-kluc."
    if id_ == "06-domacnost":
        return je("profil"), "Profil domácnosti.", "Potvrďte ho: bin/domov prijmi-profil."
    if id_ == "12-zalohy":
        if "zalohy" not in json.loads(citaj("instalacia.json", "{}")):
            return False, "Miesto zálohy ešte nie je vybrané, domácnosť sa nezálohuje.", "Vyberte iný disk."
        return je("obnova"), "Obnova zo zálohy.", "Spustite bin/domov skus-obnovu."
    if id_ == "13-odovzdanie":
        v = json.loads(citaj("veci", "{}"))
        nie = [k for k in v if v[k] == "nie"]
        return (list(v.values()).count("ano") >= 3, "Skúška s človekom nie je hotová.",
                f"Nefungovalo: {', '.join(nie)}." if nie else "Prejdite veci s človekom.")
    return True, "V poriadku.", ""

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
        kod = 0 if all(k["ok"] for k in zoznam) else 1
        von = {"ok": not kod, "kroky": zoznam}
    elif a[0] == "sprav":
        i = a[1]
        if je("prerus/" + i):
            os.remove(c("prerus/" + i))
            os.kill(os.getppid(), signal.SIGTERM)
            time.sleep(30)
        zlyhani = int(citaj("zlyha/" + i, "0"))
        if zlyhani:
            pis("zlyha/" + i, str(zlyhani - 1))
            sys.exit("Nepodarilo sa dokončiť: disk je plný, pozrite journalctl -u nieco.")
        if i == "04-ha" and not je("trezor/HA_TOKEN"):
            sys.exit("Nepodarilo sa dokončiť: chýba token.")
        if i == "06-domacnost" and not je("profil"):
            for m, d in json.loads(citaj("navrh")).items():
                pis(f"mozog/etc/kardea/domacnost-navrh/{m}.json", json.dumps(d))
        if je("neposlusny/" + i):
            pis("zmena_v_mozgu", "x", "a")
        pis("sprav/" + i)
        print("Priebežné hlásenie kroku.")
        von, kod = {"id": i, "ok": z(i)["ok"], "zistenia": [z(i)]}, 0
        kod = 0 if von["ok"] else 3
    elif a[0] == "prijmi-profil":
        pis("profil")
        von, kod = {"hlasenia": ["Profil prijatý."]}, 0
    elif a[0] == "skus-obnovu":
        pis("obnova")
        von, kod = {"hlasenia": ["Skúška obnovy prešla."]}, 0
    elif a[0] == "modul":
        von, kod = {"hlasenia": []}, 0
    elif a[0] == "skus-s-clovekom":
        v = json.loads(citaj("veci", "{}"))
        if a[1:]:
            v[a[1]] = a[2]
            pis("veci", json.dumps(v))
        veci = [("povel", "Napíšte: „Zapni svetlo v obývačke.“ Svetlo sa má rozsvietiť."),
                ("bez-internetu", "Odpojte internet a napíšte: „Zapni svetlo v obývačke.“ Svetlo sa má rozsvietiť."),
                ("doklad", "Prečítajte si doklad."), ("zhasni", "Rozsvieťte dve svetlá a povedzte: „Zhasni všetky svetlá.“")]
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
        self.izby = {"kuchyna": "Kuchyňa", "obyvacia_izba": "Obývacia izba"}
        self.entity, self.stavy, self.komponenty = {}, {}, ["light"]
        self.pridaj("zone.home", "0")

    def pridaj(self, eid, stav, zariadenie=None):
        self.entity[eid] = {"entity_id": eid, "name": None, "area_id": None, "device_id": zariadenie}
        self.stavy[eid] = {"entity_id": eid, "state": stav, "attributes": {}}
        self.zmenene(eid)

    def zmenene(self, eid):
        self.stavy[eid]["last_updated"] = datetime.now(timezone.utc).isoformat()

    def nastav(self, eid, stav):
        self.stavy[eid]["state"] = stav
        self.zmenene(eid)

    def restart(self):
        if (self.svet / "demo").exists() and "demo" not in self.komponenty:
            self.komponenty.append("demo")
            for i, e in enumerate(("light.ceiling_lights", "light.kitchen_lights", "light.bed_light", "cover.garage_door")):
                self.pridaj(e, "on", f"zar{i}")
            self.pridaj("lock.front_door", "locked")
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
                self.nastav(m["target"]["entity_id"], m["service"].removeprefix("turn_"))
            return {}
        if typ == "conversation/process":
            return self.veta(m["text"])
        return {"config_entries/get": [], "homeassistant/expose_entity/list": {"exposed_entities": {}},
                "supervisor/api": {"disk_used": 9.4}}[typ]

    def veta(self, text):
        odpojene = (self.svet / "nft").exists()
        self.vety.append((text, odpojene))
        ide = not (odpojene and self.hluchy_bez_internetu)
        if ide:
            for e in {"Zapni svetlo v obývačke.": ["light.ceiling_lights"], "Zhasni svetlo v kuchyni.": ["light.kitchen_lights"],
                      "Zhasni všetky svetlá.": ["light.ceiling_lights", "light.kitchen_lights"]}[text]:
                self.nastav(e, "on" if text.startswith("Zapni") else "off")
        return {"response": {"response_type": "action_done" if ide else "error",
                             "speech": {"plain": {"speech": "Hotovo." if ide else "Nepodarilo sa."}}}}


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
KROKY = ["00-pripravenost", "01-stroje", "03-trezor", "04-ha", "06-domacnost", "08-hlas", "12-zalohy", "13-odovzdanie"]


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
            "ZMENA_STAVU_S": 0.6, "TICHO_S": 0.5}.items():
        monkeypatch.setattr(sp, meno, hodnota)
    # Sieť v testoch nie je. Skutočné rozpoznanie odpovede majú vlastné testy nižšie.
    monkeypatch.setattr(sp, "ide_internet", lambda: True)
    monkeypatch.setattr(sp, "odpovie", lambda adresa, port: False)
    povodny = signal.getsignal(signal.SIGTERM)
    zakazane = s.pis("zakazane", "192.0.2.77 443\n")
    assert sp.main(["izolacia", "--zakazane", str(zakazane)]) == 0
    yield s
    signal.signal(signal.SIGTERM, povodny)
    s.ha.shutdown()
    s.ha.server_close()


# --- inštalácia ---------------------------------------------------------------------------

def test_cela_instalacia_odohra_agenta_aj_cloveka(svet, capfd):
    assert svet.instaluj() == 0
    u = svet.json()
    assert svet.kroky() == KROKY
    assert {i: k["stav"] for i, k in u["kroky"].items()} == {
        **dict.fromkeys(KROKY, "hotovy"), "00-pripravenost": "predtym", "12-zalohy": "caka"}
    assert u["instalacia"] == "hotova"

    # Človek: kód sa zobrazil a potvrdil, účet vznikol raz, trezor dostal práve ten token, ktorý vydal Home Assistant.
    kod = u["kroky"]["03-trezor"]["clovek"][0]
    assert (kod["zobrazil_sa"], kod["znakov"], kod["kod"]) == (True, 56, 0)
    assert svet.ha.hotove == ["user", "core_config", "analytics", "integration"] and len(svet.ha.ucty) == 1
    assert (svet.d / "trezor" / "HA_TOKEN").read_text() == svet.ha.dlhodobe[0]
    svetlo = svet.ha.entity["light.ceiling_lights"]
    assert (svet.ha.izby[svetlo["area_id"]], svetlo["meno"]) == ("Obývačka", "Stropné svetlo")
    assert svet.ha.entity["lock.front_door"]["meno"] == "Vchodové dvere"        # entita bez zariadenia

    # Odpovede sú v návrhu, ostatné z neho ostalo a nezodpovedaná otázka je v správe.
    d = json.loads((svet.d / "mozog/etc/kardea/domacnost-navrh/domacnost.json").read_text(encoding="utf-8"))
    assert [(o["id"], o["rola"], o["pritomnost"]) for o in d["osoby"]] == [
        ("jana_vzorova", "vlastnik", "person.jana_vzorova"), ("peter", "dospely", None)]
    assert d["moduly"] == {"hlas": True, "svetla": True, "kanal": False}
    nalezy = " ".join(n["co"] for n in u["nalezy"])
    assert "Ktorý satelit má počúvať?" in nalezy and "Kto z osôb je vlastník" not in nalezy
    assert "Obývacia izba" in nalezy                          # izba, ktorú si človek nevybral

    # Čakajúci krok 12 agenta zdrží, program to zapíše a pokračuje; tri veci naozaj vyskúšal, doklad nechal človeku.
    assert any(n["krok"] == "12-zalohy" and "dalsi" in n["co"] for n in u["nalezy"])
    assert json.loads((svet.d / "veci").read_text()) == {"povel": "ano", "bez-internetu": "ano", "zhasni": "ano"}
    assert ("Zapni svetlo v obývačke.", True) in svet.ha.vety
    neskusane = " ".join(n["co"] for n in u["neskusane"])
    assert "Prečítajte si doklad." in neskusane and "iný disk na zálohy" in neskusane

    # Hotový krok sa spustil druhýkrát a nič nezmenil. Hlásenia sú zapísané presne.
    for i in ("00-pripravenost", "01-stroje", "03-trezor", "04-ha", "06-domacnost", "08-hlas", "13-odovzdanie"):
        assert u["kroky"][i]["druhy_beh"]["zmeny"] == [] and u["kroky"][i]["druhy_beh"]["neporovnane"] == [], i
    assert u["kroky"]["04-ha"]["pokusy"][0]["hlasenia"] == ["Priebežné hlásenie kroku."]
    assert any("domov-trezor obnovovaci-kluc" in h["preco"] for h in u["hlasenia"])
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
    assert "| 12-zalohy | čaká |" in sprava and "Celá skúška: nedokončená" in sprava and "neskúšané" in sprava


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


# --- záver ----------------------------------------------------------------------------------

def test_zaver_vyskusa_vety_restartuje_a_po_nabehu_sa_dokonci(svet):
    assert sp.main(["zaver"]) == 2                            # bez hotovej inštalácie nie je čo skúšať
    assert svet.instaluj() == 0
    svet.ha.vety.clear()
    assert sp.main(["zaver"]) == 0
    assert svet.ha.vety == [("Zapni svetlo v obývačke.", False), ("Zapni svetlo v obývačke.", True),
                            ("Zhasni svetlo v kuchyni.", False)]
    pravidla = (svet.d / "nft_naposledy").read_text()
    assert all(f"00:00:5E:00:53:0{i} timeout 180s" in pravidla for i in (1, 2, 3))
    assert "ip daddr != 192.0.2.0/24 drop" in pravidla and not (svet.d / "nft").exists()
    assert svet.argv("systemctl")[-1] == ["reboot"] and " -I " in sp.JEDNOTKA.read_text(encoding="utf-8")
    u = svet.json()
    assert u["skuska_dokoncena"] is None and u["zaver"]["obnova"] is None
    assert "po reštarte počítača nešiel: neskúšané" in (svet.vystup / "sprava.md").read_text(encoding="utf-8")

    stav = svet.json("stav.json")
    stav["zaver"]["restart"]["od"] -= 180                     # od príkazu na reštart prešli tri minúty
    (svet.vystup / "stav.json").write_text(json.dumps(stav), encoding="utf-8")
    svet.pis("boot_id", "druhy\n")
    assert sp.main(["zaver"]) == 0
    u = svet.json()
    assert 3.0 <= u["zaver"]["restart"]["dom_nesiel_min"] < 4 and list(u["zaver"]["over_po"]["zle"]) == ["12-zalohy"]
    assert u["skuska_dokoncena"] and not sp.JEDNOTKA.exists()
    assert u["merania"]["redimo-domov-mozog"]["pamat"]["v_pokoji"] == 2 * 1024 ** 3
    assert svet.argv("systemctl").count(["reboot"]) == 1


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

def test_vzor_odpovedi_da_platny_profil_bez_otvorenych_otazok(tmp_path):
    """Vzor sa skúša proti skutočnému návrhu aj skutočnej kontrole profilu."""
    navrh = nacitaj(KOREN / "jadro" / "kardea" / "bin" / "kardea_navrh_profilu.py")
    odpovede = sp.nacitaj_odpovede(str(ODPOVEDE))
    oblasti = [{"area_id": f"izba{i}", "name": izba["nazov"]} for i, izba in enumerate(odpovede["izby"])]
    entity = [{"entity_id": e, "area_id": f"izba{i}"} for i, izba in enumerate(odpovede["izby"]) for e in izba["zariadenia"]]
    entity.append({"entity_id": "person.jana_vzorova"})
    stavy = [{"entity_id": "cover.garage_door", "attributes": {"device_class": "garage"}},
             {"entity_id": "person.jana_vzorova", "attributes": {"friendly_name": odpovede["ucet"]["meno"]}}]
    n = navrh.navrh_z_udajov(oblasti, [], entity, stavy, ha_adresa="http://192.0.2.10")
    assert n["otazky"] and all(sp.ma_odpoved(o["id"], odpovede["profil"]) for o in n["otazky"])
    for subor in ("domacnost", "miestnosti", "roly", "stroje"):
        data = sp.dopln_profil(subor, n[subor], odpovede["profil"].get(subor, {})) if subor != "stroje" else n[subor]
        (tmp_path / f"{subor}.json").write_text(json.dumps(data), encoding="utf-8")
    v = subprocess.run([sys.executable, "-I", str(KOREN / "jadro/kardea/bin/kardea_domacnost.py"), "over", str(tmp_path)],
                       capture_output=True, text=True)
    assert v.returncode == 0, v.stdout


def test_neuplne_odpovede_povedia_co_treba(tmp_path):
    data = json.loads(ODPOVEDE.read_text(encoding="utf-8"))
    for zmena in ({"vety": data["vety"][1:] * 2}, {"izby": None}, {"zalohy": {}}):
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
    repo = tmp_path / "repo"

    def git(*a):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.com", *a],
                              check=True, capture_output=True, text=True).stdout.strip()
    (repo / "nastroje").mkdir(parents=True)
    git("init", "-q")
    (repo / "VERZIA").write_text("2026.12.9\n")
    (repo / "ZMENY.md").write_text("## 2026.12.9\nSúhlas: žiadny\n- Zmena.\n", encoding="utf-8")
    (repo / "nastroje" / "iny.py").write_text("")
    (tmp_path / "zakazane").write_text("slovo:nenajdeslo\n")
    for cislo, subory in enumerate(((), vydaj.MIMO_VYDANIA)):       # aj staršie vydanie, ktoré skúšku ešte nemá
        for s in subory:
            (repo / s).parent.mkdir(exist_ok=True)
            (repo / s).write_text("{}")
        git("add", "-A")
        git("commit", "-q", "-m", "zmena")
        von = tmp_path / f"von{cislo}"
        assert vydaj.main(["zostav", "--repo", str(repo), "--ref", "HEAD", "--vystup", str(von),
                           "--zakazane", str(tmp_path / "zakazane")]) == 0
        with tarfile.open(next(von.glob("*.tar.gz"))) as t:
            assert {c.name for c in t if c.isfile()} == {"VERZIA", "ZMENY.md", "nastroje/iny.py"}
    assert all((KOREN / s).is_file() for s in vydaj.MIMO_VYDANIA)
