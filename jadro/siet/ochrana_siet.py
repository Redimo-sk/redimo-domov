#!/usr/bin/env python3
"""Ochrana služby siete: jej používateľ smie von len na preklad mien, relé a centrálu, nikam inam.

  ochrana_siet.py over    nič nemení; 0 = ochrana naozaj platí, 1 = neplatí
  ochrana_siet.py nastav  zistí adresy z podpísaného zoznamu a načíta pravidlá; dá sa opakovať

Pravidlá sú vo vlastnej tabuľke nftables a týkajú sa len jedného používateľa. Zakázaná je aj domáca sieť, slučka
a multicast, lebo knižnica spojenia inak sama hľadá router. Z domácej siete ostane len port 53 servera, ktorý prekladá
mená. Keď sa mená nedajú preložiť, chvíľu sa to skúša a potom sa pravidlá načítajú prísnejšie, nie voľnejšie. Adresy obnovuje
časovač.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import pwd
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SUBOR = Path("/etc/redimo-domov/siet/ochrana.nft")
VYDANIE = Path("/etc/redimo-domov/siet/vydanie.json")
NASTAVENIE = Path("/etc/redimo-domov/siet/nastavenie.json")
RESOLV = Path("/etc/resolv.conf")
NFT = "/usr/sbin/nft"
POUZIVATEL = "redimo-siet"
TABULKA = "redimo_siet"
SKUSOBNY_UZOL = "uzol-skbsnskbsn"           # skúšobná centrála, rovnaký ako v preukaz.py
POKUSY, PAUZA = 7, 5
MULTICAST_A_REZERVA = str(ipaddress.ip_network((0b111 << 29, 3)))      # všetko od 224 vyššie
# Kam nesmie ani priame spojenie: domáce siete, slučka, zdieľané adresy operátora a multicast.
SUKROMNE = {4: ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
                "192.168.0.0/16", MULTICAST_A_REZERVA),
            6: ("::/127", "fc00::/7", "fe80::/10", "ff00::/8")}


class ChybaOchrany(Exception):
    pass


def _json(cesta: Path) -> dict:
    try:
        x = json.loads(cesta.read_text(encoding="utf-8"))
        return x if isinstance(x, dict) else {}
    except (OSError, ValueError):
        return {}


def mena(vydanie: dict, dobrovolnicke: bool) -> list:
    """Mená serverov zo zoznamu. Zoznam overila inštalácia, služba si podpis overí ešte raz sama."""
    z = vydanie.get("zoznam") or {}
    adresy = [z.get("centrala"), *(r["adresa"] for r in z.get("rele", ())
                                   if dobrovolnicke or r.get("prevadzkuje") != "dobrovolnik")]
    return sorted({a.removeprefix("https://") for a in adresy if a})


def prekladace(text: str) -> list:
    """Adresy serverov z resolv.conf."""
    vysledok = []
    for r in text.splitlines():
        casti = r.split()
        if len(casti) >= 2 and casti[0] == "nameserver":
            try:
                vysledok.append(ipaddress.ip_address(casti[1].partition("%")[0]))
            except ValueError:
                continue
    return vysledok


def _verejna(a) -> bool:
    return not any(a in ipaddress.ip_network(s) for s in SUKROMNE[a.version])


def laboratorium(vydanie: dict) -> bool:
    """Skúšobná centrála stojí vo vnútornej sieti. Pustí sa len na skúšobnom počítači a len s jej poverením, to ostré vydanie
    nikdy nemá."""
    return vydanie.get("skusobny") is True and any(p.get("uzol") == SKUSOBNY_UZOL for p in vydanie.get("poverenia") or ())


def preloz(meno: str, vnutorne: bool = False) -> list:
    """Len verejné adresy: keby niekto menu podsunul adresu v domácej sieti, nepustí sa."""
    try:
        najdene = {x[4][0] for x in socket.getaddrinfo(meno, 443, type=socket.SOCK_STREAM)}
    except OSError:
        return []
    return [a for a in map(ipaddress.ip_address, najdene) if _verejna(a) or vnutorne and a.is_private and not a.is_loopback]


def adresy(servery: list, vnutorne: bool = False) -> set:
    """Po zapnutí počítača preklad mien ešte pár sekúnd nejde. Bez čakania by bol dom odrezaný, kým pravidlá neobnoví časovač."""
    for pokus in range(POKUSY if servery else 0):
        if pokus:
            time.sleep(PAUZA)
        if najdene := {a for m in servery for a in preloz(m, vnutorne)}:
            return najdene
    return set()


def text_pravidiel(uid: int, dns, servery, priame: bool = False) -> str:
    """Súbor pre `nft -f`. Všetko platí naraz; posledné pravidlo zakáže, čo sa nevymenovalo."""
    ja = f"meta skuid {uid}"
    pravidla = [f"meta skuid != {uid} accept"]
    for v, meno in ((4, "ip"), (6, "ip6")):
        d = ", ".join(sorted(str(a) for a in dns if a.version == v))
        s = ", ".join(sorted(str(a) for a in servery if a.version == v))
        if d:
            pravidla += [f"{meno} daddr {{ {d} }} {p} dport 53 accept" for p in ("udp", "tcp")]
        if s:
            pravidla.append(f"{meno} daddr {{ {s} }} tcp dport 443 accept")
        if priame:
            pravidla.append(f"{meno} daddr != {{ {', '.join(SUKROMNE[v])} }} meta l4proto udp accept")
    odtlacok = hashlib.sha256("\n".join(pravidla).encode()).hexdigest()[:16]
    pravidla.append(f'{ja} counter reject comment "redimo {odtlacok}"')
    return "\n".join([
        "# Redimo Domov: súbor zapisuje ochrana_siet.py, ručné zmeny sa prepíšu.",
        f"table inet {TABULKA}", f"delete table inet {TABULKA}", f"table inet {TABULKA} {{", "  chain vystup {",
        "    type filter hook output priority 0; policy accept;", *(f"    {p}" for p in pravidla), "  }", "}"]) + "\n"


def znacka(text: str):
    """Odtlačok v komentári posledného pravidla súboru."""
    zaciatok, je, zvysok = text.rpartition('comment "redimo ')
    return zvysok.partition('"')[0] if je else None


def plati(vypis: str, text: str) -> bool:
    """`vypis` je z `nft -j list table`. Reťaz musí strážiť výstup a niesť značku práve tohto súboru."""
    try:
        polozky = json.loads(vypis)["nftables"]
        tabulky = [p["table"] for p in polozky if "table" in p]
        retaze = [(r["hook"], r["type"]) for r in (p["chain"] for p in polozky if "chain" in p)]
        komentare = [p["rule"].get("comment") for p in polozky if "rule" in p]
    except (ValueError, KeyError, TypeError):
        return False
    return (len(tabulky) == 1 and not tabulky[0].get("flags") and retaze == [("output", "filter")]
            and bool(komentare) and komentare[-1] == f"redimo {znacka(text)}")


def nft(*argumenty):
    try:
        return subprocess.run([NFT, *argumenty], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ChybaOchrany(f"Program nft sa nedá spustiť ({type(e).__name__}). Spustite krok 02-mozog.") from None


def _uid() -> int:
    try:
        return pwd.getpwnam(POUZIVATEL).pw_uid
    except KeyError:
        raise ChybaOchrany(f"Používateľ {POUZIVATEL} neexistuje. Spustite krok 14-siet.") from None


def _precitaj(cesta: Path) -> str:
    try:
        return cesta.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def zapis(text: str):
    SUBOR.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    fd, docasny = tempfile.mkstemp(dir=SUBOR.parent, prefix=".ochrana.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(docasny, 0o644)
        os.replace(docasny, SUBOR)
    except BaseException:
        os.unlink(docasny)
        raise


def over() -> bool:
    text, hotovo = _precitaj(SUBOR), nft("-j", "list", "table", "inet", TABULKA)
    return f"meta skuid != {_uid()} accept" in text and hotovo.returncode == 0 and plati(hotovo.stdout, text)


def nastav():
    n, vydanie = _json(NASTAVENIE), _json(VYDANIE)
    servery = adresy(mena(vydanie, n.get("dobrovolnicke_rele") is True), laboratorium(vydanie))
    text = text_pravidiel(_uid(), prekladace(_precitaj(RESOLV)), servery, n.get("priame_spojenie") is True)
    if _precitaj(SUBOR) != text:
        zapis(text)
    if not over() and (hotovo := nft("-f", str(SUBOR))).returncode != 0:
        raise ChybaOchrany(f"Pravidlá sa nepodarilo načítať: {hotovo.stderr.strip()[:200]}")


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("over", "nastav"):
        print("Použitie: ochrana_siet.py over | nastav", file=sys.stderr)
        return 2
    try:
        if argv[0] == "nastav":
            nastav()
        ok = over()
    except (ChybaOchrany, OSError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print("Služba siete smie len na relé, centrálu a preklad mien." if ok else
          "Ochrana služby siete neplatí. Spustite krok 14-siet.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
