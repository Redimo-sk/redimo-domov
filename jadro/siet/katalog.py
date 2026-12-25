"""Katalóg prijatých a odporúčaných riešení a poznatkov (docs/SIET.md, Katalóg).

Má ho každý dom celý, preto sa v ňom hľadá doma a nikto sa nedozvie, čo dom hľadá ani aké má zariadenia. Čo doň patrí, určí
úsek autora z rozhodnutí centrály a rady a dosvedčí to vo svojom dennom súhrne. Čisté funkcie bez siete a databázy.

  vyber(kandidati, hranica, b)     zoznam jedného úseku so stropom
  odtlacok_balika, opis(h, t)      čo z položky vidí človek a agent
  hladaj(polozky, otazka)          hľadanie bez diakritiky, od najlepšej zhody
"""

from __future__ import annotations

import re
import unicodedata

MAX_POLOZIEK = 20000                    # v celej sieti; úsek má rovnaký diel
MAX_BAJTOV = 20 * 1024 * 1024
BEZ_POUZITIA_MESIACOV = 12              # potom položka ostane len v denníku autora
DRUHY = frozenset(("poznatok", "odporucanie", "riesenie"))
STAVY = ("prijate", "odporucane")
_SLOVO = re.compile(r"[a-z0-9]+")


def vyber(kandidati, hranica: int, b: int) -> list:
    """[[id, miesto, stav, značka autora]] z [(id, miesto, stav, značka, uzávierka posledného použitia, bajtov)]. Čo sa od
    uzávierky `hranica` nepoužilo, vypadne. Nad stropom ide prvé preč to, čo sa nepoužilo najdlhšie."""
    zoznam, spolu = [], 0
    for id, miesto, stav, znacka, naposledy, bajtov in sorted(kandidati, key=lambda x: (-x[4], x[0])):
        if naposledy <= hranica or len(zoznam) >= MAX_POLOZIEK >> b or spolu + bajtov > MAX_BAJTOV >> b:
            break
        zoznam.append([id, miesto, stav, znacka])
        spolu += bajtov
    return sorted(zoznam)


def opis(h: dict, t: dict) -> dict:
    """Položka rovnako pre poznatok aj riešenie."""
    return {"druh": h["druh"], "modul": t["modul"], "nazov": t.get("nazov") or t["nadpis"], "text": t.get("popis") or t["text"],
            "komu_pomoze": t.get("komu_pomoze", ""), "odtlacok": t.get("odtlacok"), "verzia": t.get("verzia")}


def _slova(text: str) -> list:
    bez = "".join(z for z in unicodedata.normalize("NFD", text) if not unicodedata.combining(z))
    return _SLOVO.findall(bez.casefold())


def hladaj(polozky, otazka: str, *, modul: str | None = None, najviac: int = 20) -> list:
    """Položky, v ktorých je začiatok každého slova otázky. Zhoda v názve váži trikrát viac než v texte."""
    hladane = _slova(otazka)
    von = []
    for p in polozky:
        if modul not in (None, p["modul"]):
            continue
        nazov, text = _slova(p["nazov"]), _slova(" ".join((p["modul"], p["text"], p["komu_pomoze"])))
        body = [3 * any(s.startswith(x) for s in nazov) + any(s.startswith(x) for s in text) for x in hladane]
        if hladane and all(body):
            von.append((-sum(body), p["id"], p))
    return [p for *_, p in sorted(von, key=lambda x: x[:2])[:najviac]]
