#!/usr/bin/env python3
"""Spojenie domov na skutočnej knižnici iroh: dva prepojovacie servery a dva domy, do minúty.

  python3 skusky/siet_spojenie.py <program iroh-relay> [--adresa IP] [--obal-a "príkaz"] [--obal-b "príkaz"]

Nie je to bežný test: potrebuje knižnicu iroh a program iroh-relay, ich verzie a odtlačky sú v SUCASTI.json. Domy majú
skutočné sklady zápisov (nad SQLite) a vymyslené kľúče. `--obal-…` pustí dom v oddelenej sieti (docker, ip netns); bez
neho sú oba na jednom stroji, nájdu si skratku a že ide spojenie cez server, sa overiť nedá.
Každá kontrola je jedna veta, pri chybe program skončí kódom 1.
"""

import argparse
import asyncio
import hashlib
import json
import shlex
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

KOREN = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(KOREN / "testy"), str(KOREN / "jadro"), str(KOREN / "jadro/kardea/bin")]

try:
    import iroh
except ImportError:
    sys.exit("Knižnica iroh tu nie je. Pridajte ju do PYTHONPATH, verzia je v SUCASTI.json.")
from test_siet_vymena import Podpisany, Siet, balik, kluc  # noqa: E402
from test_siet_zapis import TEXT_SEMIENKA, h32  # noqa: E402

from siet import spojenie as sp  # noqa: E402
from siet import zapis  # noqa: E402

PORTY = (33411, 33412)
SLUCKA = ("127.0.0.1:", "[::1]:")
OBSAH = hashlib.shake_256(b"balik").digest(2 * 1024 * 1024)
CHYBY = []


def over(co: str, plati, podrobnosti=""):
    print(("dobre  " if plati else "ZLE    ") + co + (f" ({podrobnosti})" if podrobnosti else ""), flush=True)
    if not plati:
        CHYBY.append(co)


def teraz():
    return datetime.now(timezone.utc)


class Dom:
    """Dom so skladom, sieťou a domácou skupinou. Dom b má navyše vlastný zápis a balík 2 MiB."""

    def __init__(self, meno: str, rele: list):
        self.meno, self.rele, svet = meno, rele, Podpisany("abc")
        self.siet = Siet(svet, "abc")
        self.vymena = self.siet.uzly[meno]
        self.vymena.sklad.vloz(*svet.zapis(meno))
        if meno == "b":
            self.vymena.sklad.vloz(*balik(svet, "b", OBSAH))
            self.vymena.sklad.vloz_balik(OBSAH)
        self.skupina = sp.Skupina(b"k" * 32, kluc(meno), clenovia=lambda: {kluc("a"), kluc("b")}, teraz=teraz,
                                  prijmi=lambda od, obsah, poplach: None)
        self.obsluhy = {sp.OZNACENIE_SIETE: self.vymena.odpovedz, sp.OZNACENIE_SKUPINY: self.skupina.odpovedz}

    async def zapoj(self):
        self.cesta = sp.CestaIroh(h32(TEXT_SEMIENKA + f"{self.meno}-sietovy"), self.rele)
        await self.cesta.spusti(self.obsluhy)
        self.prijem = asyncio.create_task(self.cesta.prijimaj(self.obsluhy))

    async def hovor(self, kto="b", cas_spojenia=15):
        s = sp.Spojenia([self.cesta], teraz=teraz, cas_spojenia=cas_spojenia)
        zac = time.monotonic()
        p = await s.rozhovor(kluc(kto), sp.OZNACENIE_SIETE, lambda: self.vymena.rozhovor(kluc(kto)))
        return p, time.monotonic() - zac


async def dom_b(rele):
    b = Dom("b", rele)
    await b.zapoj()
    print("@pripraveny", flush=True)
    await b.prijem


async def dom_a(rele, izolovany):
    """Všetky kontroly. Riadky so zavináčom sú prosby na zadávateľa: vypnúť alebo zapnúť server."""
    a = Dom("a", rele)
    await a.zapoj()
    body = list(a.cesta.kniznica.body.values())
    zasuvky = [x for b in body for x in b.bound_sockets()]
    over("dom počúva len na slučke", len(body) == 2 and all(x.startswith(SLUCKA) for x in zasuvky), ", ".join(zasuvky))

    p, trval = await a.hovor()
    for _ in range(12):                                          # veľký balík príde po častiach
        if p.zhoda and a.vymena.sklad.balik(hashlib.sha256(OBSAH).hexdigest()) is not None:
            break
        a.vymena.zmena()
        p, dalej = await a.hovor()
        trval += dalej
    over("dva domy si vymenili zápisy a balík 2 MiB", p.zhoda and len(a.vymena.sklad.dennik(a.siet.uzly["b"].uzol)) == 2
         and a.vymena.sklad.balik(hashlib.sha256(OBSAH).hexdigest()) is not None, f"{trval:.1f} s")
    adresy = [b.addr() for b in body]
    over("adresa pre ostatných neprezradí domácu sieť", all(x.startswith(SLUCKA) for x in sum((x.direct_addresses() for x in adresy), [])),
         " a ".join(str(x.relay_url()) for x in adresy))
    k = await sp.Spojenia([a.cesta], teraz=teraz).otvor(kluc("b"), sp.OZNACENIE_SIETE)
    await asyncio.sleep(1)                                       # keby sa dala nájsť skratka, teraz ju má
    cesty = [(x.is_relay, x.remote_addr) for x in k.prud.spojenie.paths()]
    if izolovany:
        over("spojenie ide len cez prepojovací server", cesty and all(r for r, _ in cesty), str(cesty))
    else:
        print("neoverené: spojenie cez server, domy sú na jednom stroji", cesty)
    await k.zavri()

    casy = [(await a.hovor())[1] * 1000 for _ in range(5)]
    over("ďalšie rozhovory sú rýchle", max(casy) < 2000, " / ".join(f"{c:.0f}" for c in casy) + " ms")
    p, trval = await a.hovor("c", cas_spojenia=3)
    over("vypnutý dom sa ohlási ako nedostupný a nezdrží", p.dovod == "nedostupny" and trval < 5, f"{trval:.1f} s")

    cudzi = sp.KniznicaIroh()
    await cudzi.spusti(b"z" * 32, rele, [sp.OZNACENIE_SIETE], False)
    ciel = [iroh.EndpointAddr(iroh.EndpointId.from_bytes(zapis.z_b64url(kluc("b"))), r, []) for r in rele]
    visia = await asyncio.gather(*(asyncio.wait_for(cudzi.body[rele[i % 2]].connect(ciel[i % 2], sp.OZNACENIE_SIETE.encode()), 5)
                                   for i in range(12)), return_exceptions=True)
    p, trval = await a.hovor()
    over("cudzí uzol, ktorý sa pripojí a mlčí, nezdrží ostatných", p.zhoda and trval < 3,
         f"viselo {sum(not isinstance(v, BaseException) for v in visia)}, rozhovor {trval * 1000:.0f} ms")
    await asyncio.wait_for(cudzi.zavri(), 10)

    for i in range(60):                                          # 60 správ po 60 kB, spolu 3,6 MB
        a.skupina.posli(kluc("b"), bytes([i]) * 60000)
    s = sp.Spojenia([a.cesta], teraz=teraz)
    bezna = asyncio.create_task(s.rozhovor(kluc("b"), sp.OZNACENIE_SKUPINY, lambda: a.skupina.rozhovor(kluc("b"))))
    await asyncio.sleep(0.02)
    caka = a.skupina.caka(kluc("b"))
    a.skupina.posli(kluc("b"), b"voda v pivnici", poplach=True)
    zac = time.monotonic()
    while a.skupina.poplach_caka() and time.monotonic() - zac < 10:
        await asyncio.sleep(0.005)
    trval, este = time.monotonic() - zac, a.skupina.caka(kluc("b"))
    await bezna
    over("poplach predbehne čakajúce správy skupiny", trval < 1 and este > 0, f"{trval * 1000:.0f} ms, pred ním čakalo {caka}, po ňom {este}")

    for vypni, ostava in (PORTY, PORTY[::-1]):
        print(f"@vypni {vypni}", flush=True)
        await asyncio.sleep(0.5)
        zac, pokusov, p = time.monotonic(), 0, None
        while time.monotonic() - zac < 45 and not (p and p.zhoda):
            (p, _), pokusov = await a.hovor(cas_spojenia=5), pokusov + 1
        over(f"po výpadku servera {vypni} sa domy do 10 s spoja cez {ostava}", p and p.zhoda and time.monotonic() - zac < 10, f"za {time.monotonic() - zac:.1f} s, pokusov {pokusov}")
        print(f"@zapni {vypni}", flush=True)
        await asyncio.sleep(8)                                    # server sa vráti a domy sa naň znova prihlásia

    pamat = next(int(r.split()[1]) // 1024 for r in open("/proc/self/status", encoding="utf-8") if r.startswith("VmRSS:"))
    over("dom sa zmestí do stropu pamäte služby 128 MB", pamat < 128, f"{pamat} MB")
    zac = time.monotonic()
    a.prijem.cancel()
    await asyncio.wait_for(a.cesta.zavri(), 10)
    await asyncio.sleep(0.2)
    ostalo = [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
    over("po zatvorení nič nevisí", not ostalo and time.monotonic() - zac < 8, f"{time.monotonic() - zac:.1f} s, úloh {len(ostalo)}")


class Rele:
    def __init__(self, program: str, adresa: str, priecinok: Path):
        self.program, self.adresa, self.priecinok, self.bezi = program, adresa, priecinok, {}

    def zapni(self, port: int):
        n = self.priecinok / f"{port}.toml"
        n.write_text(f'enable_relay = true\nrelay_urls = ["http://{self.adresa}:{port}"]\nhttp_bind_addr = "{self.adresa}:{port}"\n'
                     "enable_quic_addr_discovery = false\nenable_metrics = false\n", encoding="utf-8")
        self.bezi[port] = subprocess.Popen([self.program, "--dev", "--config-path", str(n)], stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL)

    def vypni(self, port: int):
        p = self.bezi.pop(port, None)
        if p:
            p.kill()
            p.wait()


def main(argv) -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("rele")
    a.add_argument("--adresa", default="127.0.0.1")
    a.add_argument("--obal-a", default="")
    a.add_argument("--obal-b", default="")
    a.add_argument("--dom", choices=("a", "b"), help="vnútorné: tento proces je jeden dom, `rele` je zoznam adries")
    a.add_argument("--izolovany", action="store_true")
    n = a.parse_args(argv)
    if n.dom:
        asyncio.run(dom_b(json.loads(n.rele)) if n.dom == "b" else dom_a(json.loads(n.rele), n.izolovany))
        return 1 if CHYBY else 0
    adresy = json.dumps([f"http://{n.adresa}:{p}" for p in PORTY])
    ja = [sys.executable, "-B", str(Path(__file__).resolve()), adresy, "--dom"]
    izolovany = ["--izolovany"] if n.obal_a and n.obal_b else []
    with tempfile.TemporaryDirectory(prefix="rd-siet-") as d:
        rele, b = Rele(n.rele, n.adresa, Path(d)), None
        try:
            for port in PORTY:
                rele.zapni(port)
            time.sleep(0.7)
            b = subprocess.Popen([*shlex.split(n.obal_b), *ja, "b"], stdout=subprocess.PIPE, text=True)
            if b.stdout.readline().strip() != "@pripraveny":
                over("druhý dom sa spustil", False)
                return 1
            pa = subprocess.Popen([*shlex.split(n.obal_a), *ja, "a", *izolovany], stdout=subprocess.PIPE, text=True)
            for r in pa.stdout:
                if r.startswith("@"):
                    co, port = r[1:].split()
                    getattr(rele, co)(int(port))
                else:
                    print(r, end="", flush=True)
            kod = pa.wait(20)
        finally:
            for port in list(rele.bezi):
                rele.vypni(port)
            if b:
                b.terminate()
                try:
                    b.wait(5)
                except subprocess.TimeoutExpired:
                    b.kill()
    print("VÝSLEDOK:", "v poriadku" if not kod else "chyba")
    return 1 if kod else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
