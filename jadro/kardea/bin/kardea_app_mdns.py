"""Meno domov.local v domácej sieti: odpovie na otázku mDNS (RFC 6762) a nič iné neponúka.

Skupinová adresa mDNS platí len v tej istej sieti, smerovače ju ďalej nepúšťajú. Keď meno používa iné zariadenie, program ho
nepreberá a povie to; aplikácia sa vtedy pripája číselnou adresou z pozvánky.
"""
from __future__ import annotations

import ipaddress
import socket
import struct
import sys
import threading
import time

MENO, PORT = "domov.local", 5353
SKUPINA = ipaddress.ip_address(0xE00000FB)              # pevná adresa mDNS z RFC 6762
A, NSEC, VSETKO, IN = 1, 47, 255, 1
TTL, OPAKUJ, SKUS_ZNOVA = 120, 60, 600                  # sekúnd: platnosť odpovede, kontrola vlastnej adresy, obsadené meno
ODPOVED = 0x8400                                        # odpoveď a za meno ručí odosielateľ


def zakoduj(meno: str) -> bytes:
    return b"".join(bytes([len(c)]) + c.encode("ascii") for c in meno.split(".")) + b"\0"


def _meno(sprava: bytes, i: int) -> tuple:
    """(meno, kde pokračovať). Každý odkaz smie ukazovať len pred miesto, odkiaľ sa práve číta, inak by sa čítanie zacyklilo."""
    casti, koniec, od = [], None, i
    while True:
        dlzka = sprava[i]
        if dlzka >= 0xC0:
            kam = struct.unpack_from("!H", sprava, i)[0] & 0x3FFF
            koniec = i + 2 if koniec is None else koniec
            if kam >= od:
                raise ValueError("odkaz dopredu alebo dokola")
            i = od = kam
            continue
        if dlzka > 63:
            raise ValueError("zlá dĺžka")
        i += 1
        if dlzka == 0:
            return ".".join(casti).lower(), i if koniec is None else koniec
        casti.append(sprava[i:i + dlzka].decode("ascii"))
        i += dlzka


def rozober(sprava: bytes) -> tuple:
    """(id, je to odpoveď, otázky (meno, typ, trieda), adresy, ktoré k menu domov.local hlási niekto iný)"""
    id, priznaky, otazok, *zaznamov = struct.unpack_from("!6H", sprava)
    i, otazky, adresy = 12, [], []
    for _ in range(otazok):
        meno, i = _meno(sprava, i)
        otazky.append((meno, *struct.unpack_from("!2H", sprava, i)))
        i += 4
    for _ in range(sum(zaznamov)):
        meno, i = _meno(sprava, i)
        typ, _, _, dlzka = struct.unpack_from("!2HIH", sprava, i)
        i += 10
        if (meno, typ, dlzka) == (MENO, A, 4):
            adresy.append(str(ipaddress.IPv4Address(sprava[i:i + 4])))
        i += dlzka
    return id, bool(priznaky & 0x8000), otazky, adresy


def odpoved(adresa: str, id: int = 0, otazka: tuple | None = None) -> bytes:
    """Adresa domu a potvrdenie, že inú (IPv6) nemá. `otazka` sa zopakuje len obyčajnému programu, ktorý mDNS nepozná."""
    meno, vlastne = zakoduj(MENO), 0 if otazka else 0x8000                      # len my hovoríme, čo je pravda
    hlavicka = struct.pack("!6H", id, ODPOVED, 1 if otazka else 0, 1, 0, 1)
    zopakuj = meno + struct.pack("!2H", otazka[1], IN) if otazka else b""
    adresa_z = meno + struct.pack("!2HIH", A, IN | vlastne, TTL, 4) + ipaddress.ip_address(adresa).packed
    typy = meno + b"\0\x01\x40"                                                 # jediný typ záznamu, ktorý meno má, je A
    return hlavicka + zopakuj + adresa_z + meno + struct.pack("!2HIH", NSEC, IN | vlastne, TTL, len(typy)) + typy


def co_odpovedat(sprava: bytes, odkial: tuple, adresa: str) -> tuple | None:
    """(správa, komu), alebo None. Otázka spoza domácej siete odpoveď nedostane."""
    if not ipaddress.ip_address(odkial[0]).is_private:
        return None
    id, je_odpoved, otazky, _ = rozober(sprava)
    nase = [o for o in otazky if o[0] == MENO and o[1] != NSEC and o[2] & 0x7FFF in (IN, VSETKO)]
    if je_odpoved or not nase:
        return None
    if odkial[1] != PORT:                               # program, ktorý sa pýta ako bežného DNS
        return odpoved(adresa, id, nase[0]), odkial
    return odpoved(adresa), odkial if all(o[2] & 0x8000 for o in nase) else (str(SKUPINA), PORT)


class Ohlasovac(threading.Thread):
    """`adresa()` vráti dnešnú adresu stroja. `obsadene` je True, keď meno domov.local v sieti používa niekto iný."""

    def __init__(self, adresa):
        super().__init__(name="mdns", daemon=True)
        self._adresa, self.obsadene = adresa, False

    def run(self) -> None:
        while True:
            try:
                self._cele(self._adresa())
            except Exception as e:                      # sieť sa práve mení, o chvíľu sa to skúsi znova
                print(f"Aplikácia: meno {MENO} sa teraz nedá oznámiť ({type(e).__name__}).", file=sys.stderr, flush=True)
            time.sleep(5)

    def _cele(self, adresa: str) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("", PORT))
            nasa = ipaddress.ip_address(adresa).packed
            s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, SKUPINA.packed + nasa)
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, nasa)
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            s.sendto(struct.pack("!6H", 0, 0, 1, 0, 0, 0) + zakoduj(MENO) + struct.pack("!2H", VSETKO, IN), (str(SKUPINA), PORT))
            zaciatok, ohlasene, self.obsadene = time.monotonic(), 0, False
            kontrola = zaciatok + OPAKUJ
            while True:
                teraz = time.monotonic()
                if self.obsadene and teraz - zaciatok > SKUS_ZNOVA:
                    return
                if teraz >= kontrola:
                    if self._adresa() != adresa:
                        return
                    kontrola = teraz + OPAKUJ
                # Najprv sekunda ticha, aby sa stihol ozvať ten, kto meno už má. Potom sa meno oznámi dva razy.
                if ohlasene < 2 and teraz >= zaciatok + 1 + ohlasene and not self.obsadene:
                    s.sendto(odpoved(adresa), (str(SKUPINA), PORT))
                    ohlasene += 1
                s.settimeout(1 if ohlasene < 2 else 10)
                try:
                    sprava, odkial = s.recvfrom(9000)
                    self._prijmi(s, sprava, odkial, adresa)
                except (TimeoutError, struct.error, IndexError, ValueError):
                    continue                            # ticho alebo správa, ktorá nie je mDNS

    def _prijmi(self, s, sprava: bytes, odkial: tuple, adresa: str) -> None:
        if odkial[0] != adresa and set(rozober(sprava)[3]) - {adresa}:
            self.obsadene = True
        elif not self.obsadene and (von := co_odpovedat(sprava, odkial, adresa)):
            s.sendto(*von)
