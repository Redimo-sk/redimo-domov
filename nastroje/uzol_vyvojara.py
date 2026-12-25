#!/usr/bin/env python3
"""Uzol vývojára, ktorý Redimo Domov doma nemá: ponúka zmeny, posudzuje a sťahuje cudzie (docs/SIET.md, Git domu a jeho ponuka).

  uzol_vyvojara.py zaloz <hlavna.bundle>              hlavná verzia z vydania; s novším vydaním to zopakujte
  uzol_vyvojara.py stav                               kód uzla, hlavná verzia a ponuky, ktoré máte
  uzol_vyvojara.py ponukni <sklad> <vetva> <súbor> --opis "…"      z vašej vetvy jediný zápis bez mena, času a histórie
  uzol_vyvojara.py prijmi <súbor>                     cudzia ponuka: overí ju a odloží, nič z nej nespustí
  uzol_vyvojara.py ukaz <odtlačok>                    čo by zmenila, riadok po riadku
  uzol_vyvojara.py posud <odtlačok> prijat|vratit [--nalez kód[:súbor[:riadok]]] <súbor>         posudok v tvare, aký má sieť
  uzol_vyvojara.py stiahni <odtlačok> <sklad>         do vášho skladu ako vetva ponuka/<začiatok odtlačku>, na skúšku

Uzol je v priečinku --kde. Svoj Git na GitHube či inde pripájate bežným `git remote`, sem netreba nijaký účet ani prístup. Nič
sa neposiela samo, ponuka aj posudok sú súbory. Cudziu zmenu spúšťajte len tam, kde nemá čo pokaziť.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

KOREN = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(KOREN / "nastroje"), str(KOREN / "jadro"), str(KOREN / "jadro" / "kardea" / "bin")]
import kardea_domacnost  # noqa: E402
import kontrola_udajov  # noqa: E402
from siet import ponuka as po  # noqa: E402
from siet import zapis  # noqa: E402
from siet.zapis import ChybaSiete  # noqa: E402

KDE = Path.home() / ".local" / "share" / "redimo-uzol"


def _chyba(text: str) -> ChybaSiete:
    return ChybaSiete("uzol", text)


def _na_obrazovku(text: str) -> str:
    """Cudzí text bez znakov, ktorými by vedel prepísať, čo na obrazovke vidíte."""
    return "".join(z if z in "\n\t" or unicodedata.category(z)[0] != "C" else "\ufffd" for z in text)


class Uzol:
    def __init__(self, kde=KDE):
        self.kde = Path(kde)
        self.hlavna, self.karantena, self.zaznam = self.kde / "hlavna.git", self.kde / "karantena.git", self.kde / "uzol.json"

    def _nacitaj(self) -> dict:
        try:
            return json.loads(self.zaznam.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise _chyba("Uzol ešte nie je založený. Stiahnite z vydania hlavna.bundle a spustite: uzol_vyvojara.py zaloz <súbor>") from None

    def zaloz(self, balik) -> dict:
        """Kód uzla vznikne raz a ostáva, hlavná verzia sa vymení."""
        balik = Path(balik)
        with balik.open("rb") as f:
            m = re.match(rb"# v2 git bundle\n([0-9a-f]{40}) refs/heads/main\n\n", f.read(200))
        if not m:
            raise _chyba("Toto nie je hlavna.bundle z vydania.")
        self.kde.mkdir(mode=0o700, parents=True, exist_ok=True)
        zapis_ = m[1].decode("ascii")
        po.obnov_hlavnu(balik, zapis_, self.hlavna)
        po.zaloz_karantenu(self.hlavna, self.karantena)
        uzol = self._nacitaj()["uzol"] if self.zaznam.exists() else \
            "uzol-" + "".join(secrets.choice("bcdfghjklmnpqrstvwxz") for _ in range(10))
        s = {"uzol": uzol, "hlavna": zapis_}
        self.zaznam.write_text(json.dumps(s) + "\n", encoding="utf-8")
        return s

    def ponuky(self) -> dict:
        """Odtlačok balíka -> zápis v karanténe."""
        self._nacitaj()
        vypis = po.riadok(self.karantena, "for-each-ref", "--format=%(refname:lstrip=2) %(objectname)", "refs/ponuky/")
        return dict(r.split() for r in vypis.splitlines())

    def najdi(self, zaciatok: str) -> tuple:
        mozne = [x for x in self.ponuky().items() if re.fullmatch(r"[0-9a-f]{8,64}", zaciatok) and x[0].startswith(zaciatok)]
        if len(mozne) != 1:
            raise _chyba("Takú ponuku tu nemáte. Odtlačky vypíše uzol_vyvojara.py stav, stačí prvých osem znakov.")
        return mozne[0]

    def ponukni(self, sklad, vetva: str, opis: str, cas: datetime) -> po.Ponuka:
        """Hlavná verzia musí byť v sklade vývojára. Keď v ňom nie je, doplní sa, jeho vetvy sa nemenia."""
        s = self._nacitaj()
        po.git(sklad, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(self.hlavna.resolve()),
               "+refs/heads/main:refs/redimo/hlavna", nastavenie=("protocol.file.allow=always",))
        return po.vytvor(sklad, s["hlavna"], vetva, s["uzol"], opis, cas, kontrola(sklad, s["hlavna"], _moje_mena(sklad)))

    def prijmi(self, balik: bytes) -> po.Prijata:
        self._nacitaj()
        return po.prijmi(self.hlavna, self.karantena, balik, hashlib.sha256(balik).hexdigest(), po.zaklad_balika(balik), None, udaje)

    def ukaz(self, zaciatok: str) -> str:
        _, z = self.najdi(zaciatok)
        opis = po.git(self.karantena, "log", "-1", "--format=%an%n%n%B", z)
        rozdiel = po.git(self.karantena, "diff-tree", "-p", "--no-renames", "--no-ext-diff", "--no-textconv", f"{z}^", z)
        return _na_obrazovku((opis + b"\n" + rozdiel).decode("utf-8", "replace"))

    def posud(self, zaciatok: str, vysledok: str, nalezy: list) -> dict:
        """Telo posudku tak, ako ho pozná sieť. Podpis k nemu pridá až sieť."""
        telo = zapis.nove_telo({"odtlacok": self.najdi(zaciatok)[0], "vysledok": vysledok, "rodina": "clovek",
                                "nalezy": [_nalez(n) for n in nalezy]})
        zapis.skontroluj_telo("posudok", telo)
        return telo

    def stiahni(self, zaciatok: str, sklad) -> str:
        odtlacok, _ = self.najdi(zaciatok)
        vetva = f"ponuka/{odtlacok[:12]}"
        po.git(sklad, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(self.karantena.resolve()),
               f"refs/ponuky/{odtlacok}:refs/heads/{vetva}", nastavenie=("protocol.file.allow=always",))
        return vetva


def _nalez(text: str) -> dict:
    kod, subor, riadok = (text.split(":", 2) + ["", ""])[:3]
    return {"kod": kod, "subor": subor or None, "riadok": int(riadok) if riadok.isdigit() else None}


# --- čo z ponuky nesmie odísť ---------------------------------------------------------------------------------------------


def udaje(cesta: str, obsah: bytes) -> list:
    return sorted({n.druh for n in kontrola_udajov.kontroluj_obsah(cesta, obsah, [], ())} - {"interny_odkaz"})


def _moje_mena(sklad) -> list:
    """Slová z mena, pod ktorým vývojár zapisuje do Gitu. Do ponuky nepatria ani skloňované."""
    r = subprocess.run(["git", "-C", str(sklad), "config", "user.name"], capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
    return re.findall(r"[a-z]{3,}", kardea_domacnost.bez_diakritiky(r.stdout.decode("utf-8", "replace")))


def kontrola(sklad, hlavna: str, mena: list):
    """Údaje v celom súbore a meno autora v riadkoch, ktoré v hlavnej verzii nie sú."""
    vzor = re.compile(rf"(?<![a-z])(?:{'|'.join(map(kardea_domacnost.tvary_mena, mena))})(?![a-z])") if mena else None

    def over(cesta: str, obsah: bytes) -> list:
        stary = po.git(sklad, "cat-file", "blob", f"{hlavna}:{cesta}", over=False).stdout.splitlines() if vzor else ()
        nove = b"\n".join(r for r in obsah.splitlines() if r not in set(stary)).decode("utf-8", "replace")
        moje = vzor and any(vzor.search(kardea_domacnost.bez_diakritiky(t)) for t in (cesta, nove))
        return udaje(cesta, obsah) + (["vaše meno"] if moje else [])
    return over


# --- príkazy ------------------------------------------------------------------------------------------------------------------


def _zapis_novy(cesta, data: bytes) -> None:
    with open(cesta, "xb") as f:                 # cudzí súbor sa nikdy neprepíše
        f.write(data)


def _citaj_balik(cesta) -> bytes:
    with open(cesta, "rb") as f:
        return f.read(po.MAX_BALIK + 1)


def _vykonaj(a, u: Uzol) -> list:
    if a.prikaz == "zaloz":
        s = u.zaloz(a.balik)
        return [f"Uzol {s['uzol']} je pripravený nad hlavnou verziou {s['hlavna'][:12]}."]
    if a.prikaz == "stav":
        s = u._nacitaj()
        return [f"Uzol {s['uzol']}, hlavná verzia {s['hlavna'][:12]}.", *(f"ponuka {o}" for o in u.ponuky())]
    if a.prikaz == "ponukni":
        p = u.ponukni(a.sklad, a.vetva, a.opis, datetime.now(timezone.utc))
        _zapis_novy(a.subor, p.balik)
        return [f"Ponuka je v súbore {a.subor}, odtlačok {p.sha256}.", "Je v nej len toto:", *(f"  {d} {c}" for d, c in p.subory)]
    if a.prikaz == "prijmi":
        balik = _citaj_balik(a.subor)
        p = u.prijmi(balik)
        return [f"Ponuka {hashlib.sha256(balik).hexdigest()} je overená a odložená. Uvádza sa pod ňou {p.uzol}, podpis to nepotvrdzuje.",
                *(f"  {d} {c}" for d, c in p.subory)]
    if a.prikaz == "ukaz":
        return [u.ukaz(a.ponuka)]
    if a.prikaz == "posud":
        telo = u.posud(a.ponuka, a.vysledok, a.nalez)
        _zapis_novy(a.subor, (json.dumps(telo, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        return [f"Posudok je v súbore {a.subor}."]
    return [f"Zmena je vo vašom sklade ako vetva {u.stiahni(a.ponuka, a.sklad)}. Skôr než ju spustíte, prečítajte si ju."]


def main(argv=None, uzol: Uzol | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--kde", default=KDE, help="priečinok uzla")
    pod = p.add_subparsers(dest="prikaz", required=True)
    for meno, argumenty in (("zaloz", ("balik",)), ("stav", ()), ("ponukni", ("sklad", "vetva", "subor")), ("prijmi", ("subor",)),
                            ("ukaz", ("ponuka",)), ("posud", ("ponuka", "vysledok", "subor")), ("stiahni", ("ponuka", "sklad"))):
        x = pod.add_parser(meno)
        for a in argumenty:
            x.add_argument(a, **({"choices": ("prijat", "vratit")} if a == "vysledok" else {}))
    pod.choices["ponukni"].add_argument("--opis", required=True, help="čo zmena robí a prečo, bez mien a adries")
    pod.choices["posud"].add_argument("--nalez", action="append", default=[], help="kód[:súbor[:riadok]], napríklad mensia_chyba:rd/git.py:12")
    a = p.parse_args(argv)
    try:
        print("\n".join(_vykonaj(a, uzol or Uzol(a.kde))))
        return 0
    except FileExistsError as e:
        print(f"Súbor {e.filename} už existuje, neprepísal sa. Zvoľte iné meno.", file=sys.stderr)
    except zapis.proto.ChybaPola as e:
        print(f"Posudok nemá správne pole: {e}.", file=sys.stderr)
    except (ChybaSiete, OSError) as e:
        print(f"Nepodarilo sa to: {e}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
