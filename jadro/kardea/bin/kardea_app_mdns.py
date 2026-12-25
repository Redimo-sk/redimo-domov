"""Mená domu v domácej sieti, domov.local a vlastné: odpovie na otázku mDNS (RFC 6762) a nič iné neponúka.

Skupinová adresa mDNS platí len v tej istej sieti, smerovače ju ďalej nepúšťajú. Keď meno používa iné zariadenie, program ho
nepreberá a povie to; aplikácia sa vtedy pripája vlastným menom domu alebo číselnou adresou z pozvánky.
"""
from __future__ import annotations

import ipaddress
import socket
import struct
import sys
import threading
import time
from dataclasses import dataclass

MENO, PORT = "domov.local", 5353
SKUPINA = ipaddress.ip_address(0xE00000FB)              # pevná adresa mDNS z RFC 6762
A, NSEC, VSETKO, IN = 1, 47, 255, 1
TTL, OPAKUJ, SKUS_ZNOVA = 120, 60, 600                  # sekúnd: platnosť odpovede, kontrola vlastnej adresy, obsadené meno
OTAZOK, PAUZY, OBRAN = 3, (0.25, 0.25, 0.5, 1, float("inf")), 3    # prestávka po každej otázke a po dvoch ohláseniach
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
    """(id, je to odpoveď, otázky (meno, typ, trieda), adresy (meno, adresa), ktoré správa k menám uvádza)"""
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
        if (typ, dlzka) == (A, 4):
            adresy.append((meno, str(ipaddress.IPv4Address(sprava[i:i + 4]))))
        i += dlzka
    return id, bool(priznaky & 0x8000), otazky, adresy


def sonda(meno: str) -> bytes:
    """Otázka, či meno už niekto má."""
    return struct.pack("!6H", 0, 0, 1, 0, 0, 0) + zakoduj(meno) + struct.pack("!2H", VSETKO, IN)


def odpoved(adresa: str, id: int = 0, otazka: tuple | None = None, meno: str = MENO) -> bytes:
    """Adresa domu a potvrdenie, že inú (IPv6) nemá. `otazka` sa zopakuje len obyčajnému programu, ktorý mDNS nepozná."""
    meno, vlastne = zakoduj(meno), 0 if otazka else 0x8000                      # len my hovoríme, čo je pravda
    hlavicka = struct.pack("!6H", id, ODPOVED, 1 if otazka else 0, 1, 0, 1)
    zopakuj = meno + struct.pack("!2H", otazka[1], IN) if otazka else b""
    adresa_z = meno + struct.pack("!2HIH", A, IN | vlastne, TTL, 4) + ipaddress.ip_address(adresa).packed
    typy = meno + b"\0\x01\x40"                                                 # jediný typ záznamu, ktorý meno má, je A
    return hlavicka + zopakuj + adresa_z + meno + struct.pack("!2HIH", NSEC, IN | vlastne, TTL, len(typy)) + typy


def co_odpovedat(sprava: bytes, odkial: tuple, adresa: str, mena: tuple = (MENO,)) -> list:
    """[(správa, komu)], pre každé z našich mien, na ktoré sa pýta, jedna. Otázka spoza domácej siete odpoveď nedostane."""
    id, je_odpoved, otazky, _ = rozober(sprava)
    if je_odpoved or not ipaddress.ip_address(odkial[0]).is_private:
        return []
    von = []
    for meno in mena:
        nase = [o for o in otazky if o[0] == meno and o[1] != NSEC and o[2] & 0x7FFF in (IN, VSETKO)]
        if nase and odkial[1] != PORT:                  # program, ktorý sa pýta ako bežného DNS
            von.append((odpoved(adresa, id, nase[0], meno), odkial))
        elif nase:
            kam = odkial if all(o[2] & 0x8000 for o in nase) else (str(SKUPINA), PORT)
            von.append((odpoved(adresa, meno=meno), kam))
    return von


@dataclass
class _Drzane:
    """Jedno meno. Najprv sa OTAZOK ráz opýta, či ho niekto nemá, potom ho dva razy ohlási. `dalej` je čas ďalšieho kroku."""
    dalej: float
    krok: int = 0
    obsadene: bool = False
    obrany: int = 0
    branene: float = 0.0

    @property
    def nase(self) -> bool:
        return self.krok > OTAZOK


class Mena:
    """Ktoré mená dom práve drží. Čas aj správy dostáva zvonka, so sieťou hovorí Ohlasovac.

    Meno, na ktoré už niekto odpovedá, dom nepreberá. Keď sa dva domy ohlásia naraz, napríklad po výpadku prúdu, meno ostane tomu
    s nižšou adresou. Druhý ho prenechá a na svojom vlastnom mene beží ďalej."""

    def __init__(self, adresa: str):
        self.adresa, self._mena = adresa, {}

    def obsadene(self, meno: str) -> bool:
        return meno in self._mena and self._mena[meno].obsadene

    def nase(self) -> tuple:
        return tuple(meno for meno, m in self._mena.items() if m.nase)

    def cakaj(self, teraz: float) -> float:
        """Koľko sekúnd sa dá len počúvať."""
        return min(10.0, max(0.01, min((m.dalej for m in self._mena.values()), default=teraz) - teraz))

    def tik(self, mena, teraz: float) -> list:
        """Správy pre celú sieť, na ktoré práve prišiel čas."""
        self._mena, von = {meno: self._mena.get(meno) or _Drzane(teraz) for meno in mena}, []
        for meno, m in self._mena.items():
            if teraz < m.dalej:
                continue
            von.append(sonda(meno) if m.krok < OTAZOK else odpoved(self.adresa, meno=meno))
            m.dalej = teraz + PAUZY[m.krok]
            m.krok += 1
            m.obsadene = m.obsadene and not m.nase
        return von

    def prijmi(self, sprava: bytes, odkial: tuple, teraz: float) -> list:
        """[(správa, komu)]. Meno má niekto iný, len keď to tvrdí odpoveď. Telefón môže k otázke priložiť našu starú adresu."""
        _, je_odpoved, _, adresy = rozober(sprava)
        if not je_odpoved:
            return co_odpovedat(sprava, odkial, self.adresa, self.nase())
        von = []
        for meno, m in self._mena.items():
            cudzie = [a for komu, a in adresy if komu == meno and a != self.adresa]
            if odkial[0] == self.adresa or not cudzie:
                continue
            if m.nase and self._branit(m, cudzie, teraz):
                von.append((odpoved(self.adresa, meno=meno), (str(SKUPINA), PORT)))
            else:
                self._mena[meno] = _Drzane(teraz + SKUS_ZNOVA, obsadene=True)
        return von

    def _branit(self, m: _Drzane, cudzie: list, teraz: float) -> bool:
        """Najviac OBRAN ráz za sebou: kto meno ani potom nepustí, tomu ostane, aby sa oň nebili donekonečna."""
        if teraz - m.branene > SKUS_ZNOVA:
            m.obrany = 0
        m.obrany, m.branene = m.obrany + 1, teraz
        return m.obrany <= OBRAN and ipaddress.ip_address(self.adresa) < min(map(ipaddress.ip_address, cudzie))


class Ohlasovac(threading.Thread):
    """`adresa()` vráti dnešnú adresu stroja, `mena()` mená, ktoré má dom ohlasovať. `obsadene` je True, keď meno domov.local
    v sieti používa niekto iný."""

    def __init__(self, adresa, mena=lambda: (MENO,)):
        super().__init__(name="mdns", daemon=True)
        self._adresa, self._mena, self.obsadene = adresa, mena, False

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
            drzi, kontrola = Mena(adresa), time.monotonic() + OPAKUJ
            while True:
                teraz = time.monotonic()
                if teraz >= kontrola:
                    if self._adresa() != adresa:
                        return
                    kontrola = teraz + OPAKUJ
                for sprava in drzi.tik(self._mena(), teraz):        # nová domácnosť dostane meno bez reštartu
                    s.sendto(sprava, (str(SKUPINA), PORT))
                self.obsadene = drzi.obsadene(MENO)
                s.settimeout(drzi.cakaj(teraz))
                try:
                    sprava, odkial = s.recvfrom(9000)
                    for von in drzi.prijmi(sprava, odkial, time.monotonic()):
                        s.sendto(*von)
                except (TimeoutError, struct.error, IndexError, ValueError):
                    continue                            # ticho alebo správa, ktorá nie je mDNS
