#!/usr/bin/env python3
"""Vzorová služba pre Redimo Domov podľa docs/SLUZBY.md. Sama nič nehrá, len ukazuje, ako sa s domom hovorí.

  python3 skusky/sluzba_vzor.py --priecinok <priečinok>      kľúč a spojenie s domom ostanú v priečinku aj po reštarte
  python3 skusky/sluzba_vzor.py                              všetko zabudne, len čo skončí

Potrebuje len Python a program openssl a z produktu nič nepoužíva, preto sa dá skopírovať a prepísať do iného jazyka. V dome sa
potom pripojí príkazom `bin/domov sluzba pridaj <adresa>`, adresu aj kód vypíše tento program.
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

POPIS = {
    "redimo_sluzba": 1, "meno": "vzorka", "nazov": "Vzorka", "verzia": "1.0.0",
    "vety": {"pustam": "Púšťam to.", "ziadny_kanal": "Taký kanál nemám.", "zmazane": "Nahrávka je zmazaná.",
             "nahrane": "Nahrávka je hotová."},
    "stavy": [{"meno": "hra", "nazov": "Čo hrá", "druh": "text"},
              {"meno": "hlasitost", "nazov": "Hlasitosť", "druh": "cislo", "jednotka": "%"},
              {"meno": "nahrava", "nazov": "Nahráva", "druh": "ano_nie"}],
    "upozornenia": ["nahrane"],
    "povely": [
        {"meno": "pusti", "nazov": "Pustiť kanál", "hotovo": "pustam",
         "polia": [{"meno": "kanal", "nazov": "Kanál", "druh": "cislo", "od": 1, "do": 99}],
         "povie": [{"veta": "pusti na vzorke jednotku", "polia": {"kanal": 1}}]},
        {"meno": "stis", "nazov": "Stíšiť", "povie": [{"veta": "stíš vzorku"}]},
        {"meno": "zmaz", "nazov": "Zmazať nahrávku", "citlive": True, "hotovo": "zmazane",
         "polia": [{"meno": "ktoru", "nazov": "Nahrávka", "druh": "vyber", "moznosti": ["film", "seriál"]}]}],
    "chce": ["budik", "poplach"]}

ABECEDA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
KOD_PLATI, POKUSOV = 15 * 60, 5
NAJVIAC = 16 * 1024                             # bajtov v požiadavke od domu
TYP, SKUPINA, PORT_MDNS = "_redimo-sluzba._tcp.local", (0xE00000FB).to_bytes(4, "big"), 5353


def dokaz(kod, kto, odtlacok, nahoda_domu, nahoda_sluzby, kluc=""):
    casti = ["redimo-sluzba/v1", kto, odtlacok, nahoda_domu, nahoda_sluzby, hashlib.sha256(kluc.encode()).hexdigest() if kluc else ""]
    return hmac.new(kod.encode(), "\n".join(casti).encode(), hashlib.sha256).hexdigest()


class Sluzba:
    """Všetko okrem siete. `odtlacok` je odtlačok vlastného kľúča TLS, `kluc` dostane služba od domu pri párovaní."""

    def __init__(self, odtlacok, kluc=None, popis=None, hodiny=time.monotonic):
        self.odtlacok, self.kluc, self.popis, self._hodiny = odtlacok, kluc, popis or POPIS, hodiny
        self.kod, self._kod_do, self._pokusy, self._nahody = None, 0.0, 0, None
        self.stav = {"hra": "nič", "hlasitost": 40, "nahrava": False}
        self.zdravie, self.upozornenia, self.dom, self.povely = "ok", [], {}, []

    def novy_kod(self):
        """Kód na obrazovku. Platí štvrťhodinu a na jedno spárovanie."""
        self.kod = "".join(secrets.choice(ABECEDA) for _ in range(12))
        self._kod_do, self._pokusy, self._nahody = self._hodiny() + KOD_PLATI, 0, None
        return "-".join(self.kod[i:i + 4] for i in (0, 4, 8))

    def upozorni(self, veta):
        """Číslo musí rásť aj po reštarte, preto je z hodín."""
        cislo = max([int(time.time() * 1000), *(u["cislo"] + 1 for u in self.upozornenia)])
        self.upozornenia = [*self.upozornenia, {"cislo": cislo, "veta": veta}][-8:]

    def odpovedz(self, metoda, cesta, opravnenie, telo):
        """(kód HTTP, odpoveď)"""
        if (metoda, cesta) == ("GET", "/.well-known/redimo-sluzba.json"):
            return 200, self.popis
        if metoda != "POST" or not isinstance(telo, dict):
            return 400, {}
        if cesta == "/redimo/v1/parovanie":
            return self._paruj(telo)
        if not self.kluc or not hmac.compare_digest(opravnenie.encode(), f"Redimo {self.kluc}".encode()):
            return 401, {}
        if cesta == "/redimo/v1/stav":
            self.dom = telo.get("dom") or {}
            tichsie = self.dom.get("budik") or self.dom.get("poplach")          # keď zvoní budík, dom má prednosť
            return 200, {"zdravie": self.zdravie, "upozornenia": self.upozornenia,
                         "stavy": {**self.stav, "hlasitost": 0 if tichsie else self.stav["hlasitost"]}}
        if cesta == "/redimo/v1/povel":
            self.povely.append((telo.get("povel"), telo.get("polia")))
            return 200, self.vykonaj(telo.get("povel"), telo.get("polia") or {})
        return 404, {}

    def vykonaj(self, povel, polia):
        if povel == "pusti":
            if polia["kanal"] > 3:
                return {"ok": False, "veta": "ziadny_kanal"}
            self.stav["hra"] = f"Kanál {polia['kanal']}"
        elif povel == "stis":
            self.stav["hlasitost"] = 10
        elif povel != "zmaz":
            return {"ok": False}
        return {"ok": True}

    def _paruj(self, x):
        if self.kod is None or self._hodiny() > self._kod_do or self._pokusy >= POKUSOV:
            return 403, {}
        if x.get("krok") == "zaciatok" and isinstance(x.get("nahoda_domu"), str) and len(x["nahoda_domu"]) == 64:
            self._nahody = x["nahoda_domu"], secrets.token_hex(32)
            return 200, {"nahoda_sluzby": self._nahody[1], "dokaz": dokaz(self.kod, "sluzba", self.odtlacok, *self._nahody)}
        if x.get("krok") == "koniec" and self._nahody and isinstance(x.get("kluc"), str) and 32 <= len(x["kluc"]) <= 100:
            self._pokusy += 1
            if x.get("nahoda_sluzby") == self._nahody[1] and hmac.compare_digest(
                    str(x.get("dokaz")).encode(), dokaz(self.kod, "dom", self.odtlacok, *self._nahody, x["kluc"]).encode()):
                self.kluc, self.kod, self._nahody = x["kluc"], None, None
                return 200, {"ok": True}
        return 403, {}


# --- sieť ------------------------------------------------------------------------------------------------------------


def certifikat(priecinok, meno="sluzba"):
    """(certifikát, kľúč, odtlačok kľúča). Kľúč vznikne raz: keby sa zmenil, dom službu nespozná."""
    cert, kluc = Path(priecinok) / f"{meno}.crt", Path(priecinok) / f"{meno}.kluc"
    if not kluc.exists():
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "3650",
                        "-subj", "/CN=redimo-sluzba", "-keyout", str(kluc), "-out", str(cert)], check=True, capture_output=True)
        os.chmod(kluc, 0o600)
    verejny = subprocess.run(["openssl", "pkey", "-in", str(kluc), "-pubout", "-outform", "DER"], check=True, capture_output=True).stdout
    return cert, kluc, base64.urlsafe_b64encode(hashlib.sha256(verejny).digest()).rstrip(b"=").decode()


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, adresa, sluzba, cert, kluc, uloz=lambda sluzba: None):
        self.sluzba, self.uloz = sluzba, uloz
        super().__init__(adresa, Poziadavka)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(cert, kluc)
        # Podanie rúk spraví až vlákno požiadavky, inak by jeden mlčiaci program zastavil všetkých.
        self.socket = tls.wrap_socket(self.socket, server_side=True, do_handshake_on_connect=False)

    def handle_error(self, request, client_address):
        pass                                    # niekto sa pripojil a odišiel


class Poziadavka(BaseHTTPRequestHandler):
    timeout = 10

    def _vybav(self):
        try:
            dlzka = int(self.headers.get("Content-Length") or 0)
            telo = json.loads(self.rfile.read(dlzka)) if 0 < dlzka <= NAJVIAC else None
        except ValueError:
            telo = None
        kod, von = self.server.sluzba.odpovedz(self.command, self.path, self.headers.get("Authorization") or "", telo)
        self.server.uloz(self.server.sluzba)
        obsah = json.dumps(von, ensure_ascii=False).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(obsah)))
        self.end_headers()
        self.wfile.write(obsah)

    do_GET = do_POST = _vybav

    def log_message(self, *a):
        pass


# --- ohlásenie v sieti (mDNS) --------------------------------------------------------------------------------------------


def _meno(text):
    return b"".join(bytes([len(c)]) + c.encode("ascii") for c in text.split(".")) + b"\0"


def odpoved_mdns(port, id=0, instancia="vzorka"):
    """PTR na inštanciu a SRV s portom. Adresu si dom vezme z toho, odkiaľ odpoveď prišla."""
    cela = f"{instancia}.{TYP}"
    ptr = _meno(TYP) + struct.pack("!2HIH", 12, 1, 120, len(_meno(cela))) + _meno(cela)
    ciel = struct.pack("!3H", 0, 0, port) + _meno(f"{instancia}.local")
    return struct.pack("!6H", id, 0x8400, 0, 2, 0, 0) + ptr + _meno(cela) + struct.pack("!2HIH", 33, 1, 120, len(ciel)) + ciel


def ohlasuj(port):
    """Odpovie každému v domácej sieti, kto sa na služby pre Redimo Domov opýta."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", PORT_MDNS))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, SKUPINA + bytes(4))
        while True:
            sprava, odkial = s.recvfrom(9000)
            if len(sprava) > 12 and not sprava[2] & 0x80 and _meno(TYP) in sprava.lower():
                s.sendto(odpoved_mdns(port, int.from_bytes(sprava[:2], "big")), odkial)


# --- spustenie --------------------------------------------------------------------------------------------------------------


def moja_adresa():
    """Adresa, ktorou stroj hovorí von. Pripojenie UDP nič neposiela."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main():
    p = argparse.ArgumentParser(description="Vzorová služba pre Redimo Domov")
    p.add_argument("--priecinok", help="kde ostane kľúč a spojenie s domom; bez neho všetko zanikne s koncom programu")
    p.add_argument("--port", type=int, default=8443)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as docasny:
        kde = Path(a.priecinok or docasny)
        kde.mkdir(mode=0o700, parents=True, exist_ok=True)
        cert, kluc, odtlacok = certifikat(kde)
        spojenie = kde / "dom.json"
        sluzba = Sluzba(odtlacok, json.loads(spojenie.read_text())["kluc"] if spojenie.exists() else None)

        def uloz(s):
            if s.kluc and (not spojenie.exists() or json.loads(spojenie.read_text())["kluc"] != s.kluc):
                with open(spojenie, "w", opener=lambda c, f: os.open(c, f, 0o600)) as f:
                    json.dump({"kluc": s.kluc}, f)
                print("Dom sa pripojil.", flush=True)
        server = Server(("0.0.0.0", a.port), sluzba, cert, kluc, uloz)
        threading.Thread(target=ohlasuj, args=(a.port,), daemon=True).start()
        print(f"Adresa: {moja_adresa()}:{a.port}\nOdtlačok kľúča: {odtlacok}\nKód na 15 minút: {sluzba.novy_kod()}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    sys.exit(main())
