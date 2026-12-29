"""Most medzi službou siete a službou domácej skupiny, dvoma procesmi toho istého domu (docs/SIET.md, Domáca skupina).

Spojenie s inými uzlami má len služba siete, listiny, kľúč a údaje skupiny len služba skupiny. Miestnou zásuvkou medzi nimi
idú zašifrované správy a sieťové kľúče domov, ktorým treba zavolať. Obsah správ sa k službe siete nedostane.

  Most()                          strana služby siete, objekt pre Sluzba.pripoj_skupinu
  sleduj_prednost(most, poplach)  každé dve sekundy zistí, či netreba zavolať hneď
  pocuvaj(rozhovor)               strana služby skupiny

Keď služba skupiny nebeží, most sa správa ako dom bez skupiny. Keď beží, ale mlčí, minútu sa jej nikto nič nepýta, aby
nezdržala sieť.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import socket
import sys
import time

from .vymena import MAX_SPRAVA, Priebeh

ZASUVKA = "/run/redimo-skupina/most.sock"
SKUPINA_SIETE = "redimo-siet"           # okrem správcu smie zásuvku otvoriť len služba siete
CAKAJ = 25                              # sekúnd na odpoveď, druhý dom čaká na svoju tridsať
CAKAJ_DOM = 60                          # sekúnd, kým služba siete prinesie odpoveď druhého domu
PAUZA = 60


# --- strana služby siete, volá sa z jej slučky, preto bez čakania navyše --------------------------------------------------


def _otvor():
    z = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        z.settimeout(CAKAJ)
        z.connect(ZASUVKA)
    except OSError:
        z.close()
        raise
    return z


def _posli(z, bajty: bytes):
    """Štyri bajty dĺžky a obsah. Prázdny rámec je mlčanie."""
    z.sendall(len(bajty).to_bytes(4, "big") + bajty)


def _citaj(z) -> bytes:
    def presne(n):
        von = bytearray()
        while len(von) < n:
            if not (cast := z.recv(min(n - len(von), 65536))):
                raise ConnectionError("služba skupiny skončila")
            von += cast
        return bytes(von)
    return presne(_dlzka(presne(4)))


def _dlzka(hlavicka: bytes) -> int:
    n = int.from_bytes(hlavicka, "big")
    if n > MAX_SPRAVA:
        raise ConnectionError("priveľký rámec")
    return n


class Most:
    """To isté rozhranie ako rozhovor skupiny. Každá otázka má vlastné spojenie, reštart jednej služby preto druhú nezastaví."""

    def __init__(self, otvor=_otvor, hodiny=time.monotonic):
        self._otvor, self._hodiny, self._ticho_do = otvor, hodiny, float("-inf")
        self.pritomna = False

    @contextlib.contextmanager
    def _spoj(self, co, kto):
        if self._hodiny() < self._ticho_do:
            raise ConnectionError("služba skupiny mlčí")
        try:
            with self._otvor() as z:
                _posli(z, json.dumps([co, kto]).encode("ascii"))
                yield z
        except TimeoutError:
            self._ticho_do = self._hodiny() + PAUZA
            raise

    def _spytaj(self, co, kto=None, bajty=None) -> bytes:
        try:
            with self._spoj(co, kto) as z:
                if bajty is not None:
                    _posli(z, bajty)
                return _citaj(z)
        except OSError:
            return b""

    def clenovia(self) -> set:
        odpoved = self._spytaj("clenovia")
        # Aj prázdny zoznam môže znamenať, že prvý dom práve vydal pozvánku a čaká na spojenie.
        self.pritomna = bool(odpoved)
        return set(json.loads(odpoved or b"[]"))

    def caka_poplach(self) -> bool:
        return self._spytaj("poplach") == b"1"

    def odpovedz(self, kto: str, bajty: bytes):
        return self._spytaj("odpovedz", kto, bajty) or None

    def rozhovor(self, kto: str):
        """Generátor: von dáva bajty pre druhý dom, dnu berie jeho odpoveď. O obsahu rozhoduje služba skupiny."""
        try:
            with self._spoj("rozhovor", kto) as z:
                while von := _citaj(z):
                    _posli(z, (yield von))
        except OSError:
            return Priebeh(dovod="nedostupny")
        return Priebeh(zhoda=True)


async def sleduj_prednost(most: Most, poplach, interval: float = 2):
    """Poplach zapísala do databázy služba skupiny. S ním sa na pravidelnú výmenu nečaká."""
    volane = False
    while True:
        caka = most.caka_poplach()
        if caka and not volane:
            poplach()
        volane = caka
        await asyncio.sleep(interval)


# --- strana služby skupiny ----------------------------------------------------------------------------------------------


async def _odovzdaj(pisac, bajty: bytes):
    pisac.write(len(bajty).to_bytes(4, "big") + bajty)
    await pisac.drain()


async def _prevezmi(citac) -> bytes:
    return await citac.readexactly(_dlzka(await citac.readexactly(4)))


async def _ved(kroky, citac, pisac):
    dnu = None
    while True:
        try:
            von = kroky.send(dnu)
        except StopIteration:
            return
        await _odovzdaj(pisac, von)
        dnu = await asyncio.wait_for(_prevezmi(citac), CAKAJ_DOM)


async def obsluz(rozhovor, citac, pisac):
    """Jedna otázka služby siete. Kým sa čaká na druhý dom, môžu bežať iné rozhovory."""
    kroky = None
    try:
        co, kto = json.loads(await asyncio.wait_for(_prevezmi(citac), CAKAJ))
        von = b""
        if co == "clenovia":
            von = json.dumps(sorted(rozhovor.clenovia())).encode("ascii")
        elif co == "poplach":
            von = b"1" if rozhovor.jadro.prednost_caka() else b"0"
        elif co == "odpovedz":
            von = rozhovor.odpovedz(kto, await asyncio.wait_for(_prevezmi(citac), CAKAJ)) or b""
        elif co == "rozhovor":
            kroky = rozhovor.rozhovor(kto)
            await _ved(kroky, citac, pisac)
        await _odovzdaj(pisac, von)
    except (asyncio.IncompleteReadError, OSError, ValueError):
        pass                        # druhá strana skončila; čo prišlo celé, je uložené
    except Exception as e:          # databáza: do záznamu len druh chyby, spojenie sa skúsi znova
        print(f"Skupina: správa sa nedala spracovať ({type(e).__name__}).", file=sys.stderr, flush=True)
    finally:
        if kroky is not None:
            kroky.close()
        pisac.close()


async def pocuvaj(rozhovor, cesta: str = ZASUVKA):
    stara = os.umask(0o177)         # kým nemá správnu skupinu, neotvorí ju nikto iný
    try:
        server = await asyncio.start_unix_server(lambda c, p: obsluz(rozhovor, c, p), cesta)
    finally:
        os.umask(stara)
    shutil.chown(cesta, group=SKUPINA_SIETE)
    os.chmod(cesta, 0o660)
    return server
