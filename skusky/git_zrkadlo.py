#!/usr/bin/env python3
"""Skúška naživo: Git domu proti skutočnému serveru SSH a HTTPS na tomto stroji, bez práv správcu a bez internetu.

Spúšťa sa na Linuxe s OpenSSH a openssl: python3 skusky/git_zrkadlo.py. Skončí do minúty a kódom 1, keď niečo nesedí. Všetko je v
dočasnom priečinku, servery počúvajú len na 127.0.0.1 a s koncom skúšky zaniknú."""

import base64
import getpass
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STROM = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(STROM / "jadro"), str(STROM / "jadro/kardea/bin")]

from siet import git_domu as gd  # noqa: E402
from siet.zapis import ChybaSiete  # noqa: E402

chyby = 0


def over(co, plati, viac=""):
    global chyby
    chyby += not plati
    print(f"  {'OK ' if plati else 'ZLE'} {co}{f' → {viac}' if viac else ''}", flush=True)


def dovod(f, *a, **kw):
    try:
        f(*a, **kw)
    except ChybaSiete as e:
        return e.dovod
    return "nič sa nestalo"


def server(d: Path, meno: str) -> tuple:
    """(proces, port). Prijme jediný kľúč a pustí len príkazy Gitu."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(d / f"{meno}_host")], check=True)
    (d / f"{meno}.cfg").write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {d}/{meno}_host\nPidFile none\nUsePAM no\nStrictModes no\n"
                                   f"PasswordAuthentication no\nKbdInteractiveAuthentication no\nAuthorizedKeysFile {d}/dovolene\n")
    p = subprocess.Popen([shutil.which("sshd") or "/usr/sbin/sshd", "-D", "-f", str(d / f"{meno}.cfg")], stderr=subprocess.DEVNULL)
    for _ in range(50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return p, port
        time.sleep(0.1)
    raise SystemExit("Server SSH sa nespustil.")


class Hostitel(BaseHTTPRequestHandler):
    """Git cez HTTPS s menom a tokenom, ako ho má GitHub. Pamätá si, čo mu kto poslal."""
    koren, token, prisli = "", "", []
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def _vybav(self):
        self.prisli.append((self.path, self.headers.get("Authorization", "")))
        if self.path.startswith("/presun"):
            return self._odpovedz(302, [("Location", self.path.replace("/presun", f"https://localhost:{self.server.server_port}"))])
        if self.headers.get("Authorization") != "Basic " + base64.b64encode(f"git:{self.token}".encode()).decode():
            return self._odpovedz(401, [("WWW-Authenticate", 'Basic realm="Git"')])
        cesta, _, otazka = self.path.partition("?")
        telo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        r = subprocess.run(["git", "http-backend"], input=telo, capture_output=True, env={
            "PATH": os.environ["PATH"], "GIT_PROJECT_ROOT": self.koren, "GIT_HTTP_EXPORT_ALL": "1", "PATH_INFO": cesta, "QUERY_STRING": otazka,
            "REQUEST_METHOD": self.command, "CONTENT_TYPE": self.headers.get("Content-Type", ""), "REMOTE_USER": "dom",
            "HTTP_GIT_PROTOCOL": self.headers.get("Git-Protocol", ""), "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding", ""),
            "CONTENT_LENGTH": str(len(telo))}).stdout
        hlavicky, _, obsah = r.partition(b"\r\n\r\n")
        riadky = [h.split(": ", 1) for h in hlavicky.decode().split("\r\n")]
        self._odpovedz(int(dict(riadky).get("Status", "200")[:3]), [(k, h) for k, h in riadky if k != "Status"], obsah)

    def _odpovedz(self, kod, hlavicky, obsah=b""):
        self.send_response(kod)
        for k, h in (*hlavicky, ("Content-Length", str(len(obsah)))):
            self.send_header(k, h)
        self.end_headers()
        self.wfile.write(obsah)

    do_GET = do_POST = _vybav


def https(d: Path) -> None:
    """Token cez HTTPS: poslať, stiahnuť, zlý token, presmerovanie na iný server, neznámy certifikát."""
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=skuska", "-addext",
                    "subjectAltName=IP:127.0.0.1,DNS:localhost", "-keyout", str(d / "tls.key"), "-out", str(d / "tls.pem")], check=True, capture_output=True)
    domov, karantena, tam = d / "domov.git", d / "zrkadla.git", d / "web.git"
    gd.zaloz(tam)
    gd.git(tam, "config", "http.receivepack", "true")
    Hostitel.koren, Hostitel.token = str(d), base64.b32encode(os.urandom(20)).decode()
    web = ThreadingHTTPServer(("127.0.0.1", 0), Hostitel)
    kontext = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    kontext.load_cert_chain(d / "tls.pem", d / "tls.key")
    web.socket = kontext.wrap_socket(web.socket, server_side=True)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    z = gd.Zrkadlo("web", f"https://127.0.0.1:{web.server_port}/web.git")
    posli = dict(tajomstva=lambda c, o: [], docasne=d)
    over("neznámemu certifikátu dom nič nepošle", dovod(gd.posli, domov, z, lambda m: Hostitel.token, **posli) == "certifikat" and not Hostitel.prisli)
    povodny = gd.git
    gd.git = lambda sklad, *a, nastavenie=(), **kw: povodny(sklad, *a, nastavenie=(*nastavenie, f"http.sslCAInfo={d}/tls.pem"), **kw)
    try:
        over("zlý token hostiteľ odmietne", dovod(gd.posli, domov, z, lambda m: "nespravny", **posli) == "pristup")
        z = gd.posli(domov, z, lambda m: Hostitel.token, **posli)
        over("s tokenom dom poslal obe vetvy", gd.hlava(tam, "domov") == gd.hlava(domov, "domov") and bool(gd.hlava(tam, "hlavna")))
        over("u hostiteľa nič nové nie je", gd.stiahni(domov, karantena, z, lambda m: Hostitel.token, lambda c, o: [], d) is None)
        Hostitel.prisli.clear()
        presun = replace(z, adresa=z.adresa.replace("/web.git", "/presun/web.git"), poslane={})
        over("na presmerovanú adresu token nejde", dovod(gd.posli, domov, presun, lambda m: Hostitel.token, **posli) == "presmerovanie"
             and all(c.startswith("/presun") for c, _ in Hostitel.prisli), str([c for c, _ in Hostitel.prisli]))
    finally:
        gd.git = povodny
        web.shutdown()


def main() -> int:
    procesy = []
    with tempfile.TemporaryDirectory(prefix="git-zrkadlo-") as t:
        d = Path(t)
        try:
            domov, karantena, tam = d / "domov.git", d / "zrkadla.git", d / "tam.git"
            for x in (domov, karantena, tam):
                gd.zaloz(x)
            strom = gd.riadok(domov, "hash-object", "-t", "tree", "-w", "--stdin", vstup=b"")
            prvy = gd.riadok(domov, "commit-tree", strom, vstup=b"1.0\n", prostredie=gd._podpis_domu(1_800_000_000))
            gd.posun_hlavnu(domov, prvy)
            sukromny, verejny = gd.novy_kluc(d)
            (d / "dovolene").write_text(f'command="git shell -c \\"$SSH_ORIGINAL_COMMAND\\"",restrict {verejny}\n')
            p, port = server(d, "pravy")
            procesy.append(p)
            a = gd.rozober_adresu(f"ssh://{getpass.getuser()}@127.0.0.1:{port}{tam}")
            kluce = gd.kluce_servera(a)
            podla_ssh = subprocess.run(["ssh-keygen", "-lf", str(d / "pravy_host.pub")], capture_output=True, text=True).stdout.split()[1]
            over("odtlačok servera, ktorý uvidí človek, je skutočný", kluce[0][1] == podla_ssh, kluce[0][1])
            z = gd.Zrkadlo("server", a.text, server=kluce[0][2], samo=True)
            z = gd.posli(domov, z, lambda m: sukromny, lambda c, o: [], d)
            over("dom poslal obe vetvy", gd.hlava(tam, "domov") == gd.hlava(tam, "hlavna") == prvy)

            novy = gd.riadok(tam, "commit-tree", gd.riadok(tam, "mktree", vstup=f"100644 blob {_blob(tam)}\tdoplnky.txt\n".encode()), "-p", prvy,
                             vstup=b"zmena\n", prostredie=gd._podpis_domu(1_800_000_100))
            gd.git(tam, "update-ref", "refs/heads/domov", novy)
            n = gd.stiahni(domov, karantena, z, lambda m: sukromny, lambda c, o: [], d)
            over("zmena u hostiteľa prišla ako návrh, dom ostal, aký bol", n.hlava == novy and gd.hlava(domov, "domov") == prvy, str(n.subory))
            over("po súhlase je v dome", gd.prijmi_navrh(domov, karantena, n, 1_800_000_200) == [] and gd.hlava(domov, "domov") == novy)

            cudzi, _ = gd.novy_kluc(d)
            stare = replace(z, poslane={})
            over("cudzí kľúč server odmietne", dovod(gd.posli, domov, stare, lambda m: cudzi, lambda c, o: [], d) == "pristup")
            p.terminate()
            p.wait(10)
            over("vypnutý server sa len neozýva", dovod(gd.posli, domov, stare, lambda m: sukromny, lambda c, o: [], d) == "neozyva_sa")
            podvrh, port2 = server(d, "podvrh")
            procesy.append(podvrh)
            zly = replace(stare, adresa=a.text.replace(f":{port}/", f":{port2}/"), server=kluce[0][2].replace(f":{port}", f":{port2}"))
            over("podvrhnutý server sa spozná a nedostane nič", dovod(gd.posli, domov, zly, lambda m: sukromny, lambda c, o: [], d) == "server")
            https(d)
            ostalo = [x.name for x in d.iterdir() if x.name.startswith("zrkadlo-")]
            over("po kľúčoch neostal žiadny dočasný priečinok", not ostalo, str(ostalo) if ostalo else "")
        finally:
            for p in procesy:
                p.kill()
    print(f"VÝSLEDOK: {'v poriadku' if not chyby else f'neprešlo {chyby}'}")
    return 1 if chyby else 0


def _blob(sklad) -> str:
    return gd.riadok(sklad, "hash-object", "-w", "--stdin", vstup=b"doplnok\n")


if __name__ == "__main__":
    sys.exit(main())
