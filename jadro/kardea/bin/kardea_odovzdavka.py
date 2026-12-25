#!/usr/bin/env python3
"""Odovzdávka: jediné, čo stroj agenti na stroji mozog vie spustiť. Beží cez SSH ako používateľ bez práv.

Kľúč agenta má v authorized_keys vynútený tento program, terminál ani presmerovanie nedostane. Pozná tri slová:

  podklady   pošle balík na čítanie: zariadenia, profil bez ľudí a adries, chyby, želania a Git domácnosti
  navrh      zo vstupu prijme `git bundle` jednej vetvy, najviac 5 MiB
  stav       ako dopadli odovzdané návrhy

Balík od agenta sa rozbalí tu, bez práv a so stropom pamäte, času a veľkosti. Ďalej ide len zoznam zmenených súborov, cudzia
história nikdy. Na údaje, na ktoré tento používateľ právo nemá, sa cez zásuvku spýta programu kardea_navrhy.py.

Výstup je JSON. Kód 0 = v poriadku, 1 = nedá sa, 2 = iný príkaz.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kardea_navrhy import ChybaNavrhu, ako_json, km, over_cesty, udaje
from siet import git_domu as gd
from siet import ponuka as po
from siet.ponuka import git
from siet.zapis import ChybaSiete

PRIKAZY = ("podklady", "navrh", "stav")
NAJVIAC_BALIK = 5 * 1024 * 1024
NAJVIAC_ODPOVED = 64 * 1024 * 1024
ZASUVKA = "/run/redimo-navrhy.sock"
CAS = 300
# Kontrola balíka je spoločná so sieťou domácností, vety o nej by agenta domácnosti plietli.
VETY = {
    "tvar": "Balík nemá správny tvar. Vyrobte ho príkazom domov-agent odovzdaj.",
    "zaklad": "Balík má mať jednu vetvu nad stavom doplnkov, ktorý dom má. Spustite domov-agent podklady a odovzdajte znova.",
    "objekty": "Balík je poškodený alebo má nedovolené objekty.",
    "zapis": "Balík neukazuje na zápis Gitu.",
    "prazdna": "Návrh nič nemení.",
    "velkost": "Návrh je priveľký: smie zmeniť najviac 200 súborov a 16 MiB. Rozdeľte ho.",
    "druh": "V návrhu je odkaz alebo cudzí sklad. Povolené sú len obyčajné súbory.",
    "cas": "Spracovanie balíka trvalo pridlho, návrh sa neprijal. Zmenšite ho.",
    "git": "Git balík nespracoval, návrh sa neprijal.",
}


def z_balika(balik: bytes, sklad: Path) -> dict:
    """Zmenené súbory a opis z git bundle. Nič z neho v dome neostane: rozbalí sa v dočasnom sklade, ktorý zmizne."""
    if len(balik) > NAJVIAC_BALIK:
        raise ChybaNavrhu("Balík má viac než 5 MiB. Do doplnku patrí text, nie obrázky ani nahrávky.")
    zaklad = re.search(rb"^-([0-9a-f]{40})", balik[:4096], re.M)
    if not zaklad:
        raise ChybaNavrhu(VETY["zaklad" if balik.startswith(b"# v2 git bundle\n") else "tvar"])
    zaklad = zaklad[1].decode("ascii")
    try:
        zapis, data = po._rozober(balik, zaklad)
        hlava = gd.hlava(sklad, gd.DOMOV)
        if not hlava or not gd._predok(sklad, zaklad, hlava):
            raise ChybaNavrhu(VETY["zaklad"])
        with tempfile.TemporaryDirectory() as d:
            docasny = Path(d) / "karantena.git"
            gd.zaloz(docasny)
            (docasny / "objects" / "info").mkdir(exist_ok=True)
            objekty = (Path(sklad).resolve() / ".git" / "objects").as_posix()
            (docasny / "objects" / "info" / "alternates").write_bytes(objekty.encode("utf-8") + b"\n")
            if git(docasny, "index-pack", "--stdin", "--fix-thin", "--strict", f"--max-input-size={NAJVIAC_BALIK}", vstup=data,
                   over=False, strop=True).returncode:
                raise ChybaNavrhu(VETY["objekty"])
            if po.riadok(docasny, "cat-file", "-t", zapis) != "commit":
                raise ChybaNavrhu(VETY["zapis"])
            po.over_hlavicku(docasny, zapis)
            over_cesty(c for _, c, _, _ in po._zmeny(docasny, zaklad, zapis))
            zmeny = po.over_zmeny(docasny, zaklad, zapis, udaje)
            sprava = git(docasny, "log", "-1", "--format=%B", zapis).decode("utf-8", "replace").strip()
            subory = {c: None if druh == "D" else git(docasny, "cat-file", "blob", f"{zapis}:{c}") for druh, c in zmeny}
    except ChybaSiete as e:
        if e.dovod == "udaje":
            raise ChybaNavrhu(str(e).replace("ktorý do siete nesmie", "ktorý v návrhu byť nesmie"),
                              "Odstráňte ho. Heslá a kľúče patria len do trezora, zadáva ich človek.") from None
        raise ChybaNavrhu(VETY.get(e.dovod) or str(e).replace("ponuky", "návrhu").replace("ponuke", "návrhu")
                          .replace("ponuku", "návrh").replace("Ponuka", "Návrh")) from None
    return {"zaklad": zaklad, "sprava": sprava[:2000], "subory": subory}


def spytaj_sa(otazka: dict, zasuvka: str = ZASUVKA) -> dict:
    """Jedna otázka programu s právami správcu. Odpoveď sa len odovzdá ďalej."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(CAS)
        s.connect(zasuvka)
        s.sendall(json.dumps(otazka, ensure_ascii=False).encode("utf-8"))
        s.shutdown(socket.SHUT_WR)
        kusy, spolu = [], 0
        while kus := s.recv(65536):
            kusy.append(kus)
            spolu += len(kus)
            if spolu > NAJVIAC_ODPOVED:
                raise ValueError("priveľká odpoveď")
    odpoved = json.loads(b"".join(kusy))
    if not isinstance(odpoved, dict):
        raise ValueError("nečitateľná odpoveď")
    return odpoved


@contextlib.contextmanager
def _po_jednom():
    """Git smie pri jednom balíku vziať až gigabajt pamäte. Viac naraz by ju stroju mozog vzalo celú, preto ostatné počkajú."""
    try:
        import fcntl
    except ImportError:                       # Windows, len pri vývoji
        yield
        return
    with open(__file__, "rb") as f:           # zapisovať tento používateľ nemá kam, na zámok stačí súbor, ktorý číta
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def vybav(prikaz: str, vstup, sklad: Path = km.DOPLNKY, spytaj=spytaj_sa) -> dict:
    otazka = {"prikaz": prikaz}
    if prikaz == "navrh":
        balik = vstup.read(NAJVIAC_BALIK + 1)
        with _po_jednom():
            otazka["navrh"] = ako_json(z_balika(balik, sklad))
    return spytaj(otazka)


def main(prostredie=None, vstup=None, **kw) -> int:
    prikaz = (os.environ if prostredie is None else prostredie).get("SSH_ORIGINAL_COMMAND", "")
    if prikaz not in PRIKAZY:
        print("Tento kľúč pozná len príkazy podklady, navrh a stav. Nič iné sa ním spustiť nedá.", file=sys.stderr)
        return 2
    try:
        v = vybav(prikaz, vstup or sys.stdin.buffer, **kw)
    except ChybaNavrhu as e:
        v = {"ok": False, "vety": e.vety}
    except Exception as e:                    # hlásenie knižnice môže niesť obsah súboru, preto len jej druh
        v = {"ok": False, "vety": [f"Stroj mozog teraz neodpovedá ({type(e).__name__}). Nech človek spustí bin/domov over "
                                   "10-agenti."]}
    print(json.dumps(v, ensure_ascii=False))
    return 0 if v.get("ok") is True else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")      # cez SSH príde bez nastaveného jazyka
    sys.exit(main())
