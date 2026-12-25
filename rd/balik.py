"""Príkaz bin/domov balik: kontrola a archív doplnku na stroji mozog, prípadne návrh ponuky pre Redimo.

Programy idú do vlastného priečinka. V /opt/kardea/bin by si krok 11-kanal nevšimol, že sa zmenili, a službu kanála by
nereštartoval.
"""
from __future__ import annotations

import json

from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import nahrad_subor
from rd.kroky.k08_hlas import SPOLOCNE
from rd.kroky.k09_moduly import PROGRAMY

KAM = "/opt/kardea/balik"
PROGRAM = f"{KAM}/kardea_balik.py"


def subory_programu() -> dict:
    """Meno na stroji -> súbor vo vydaní."""
    bin_ = REPO / "jadro" / "kardea" / "bin"
    programy = ("kardea_balik.py", "kardea_kanal.py", "kardea_kanal_protokol.py", "kardea_trezor_domov.py", *PROGRAMY)
    return {**{meno: bin_ / meno for meno in programy}, **SPOLOCNE,
            "kontrola_udajov.py": REPO / "nastroje" / "kontrola_udajov.py",
            "PRISPIEVANIE.md": REPO / "docs" / "PRISPIEVANIE.md"}


def zabal(k, meno: str, ponuknut: bool, podakovat: bool) -> tuple[int, dict]:
    """Vráti (kód, výsledok); vety pre človeka sú v poli `vety`."""
    s = k.stroje.get("mozog")
    if s is None:
        return 1, {"vety": ["Stroj mozog nie je zapojený. Najprv dokončite krok 01-stroje."]}
    if meno.startswith("-"):                  # program by to čítal ako voľbu
        return 2, {"vety": ["Meno doplnku má 2 až 24 znakov: malé písmená bez diakritiky, číslice a _."]}
    s.spusti(["install", "-d", "-m", "755", KAM])
    for nazov, zdroj in subory_programu().items():
        nahrad_subor(s, zdroj, f"{KAM}/{nazov}", 0o644)
    volby = ["--ponuknut", "--podakovat", "ano" if podakovat else "nie"] if ponuknut else []
    out = s.spusti(["python3", "-I", PROGRAM, meno, *volby], cas=300, over=False)
    try:
        vysledok = json.loads(out.text)
        if not isinstance(vysledok["vety"], list):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return 1, {"vety": ["Kontrola doplnku na stroji mozog neprebehla. Spustite krok 09-moduly a zopakujte príkaz."]}
    return out.kod, vysledok
