"""Návody integrácií: strojový zoznam `docs/integracie/zoznam.json` a návod ku každej položke (bin/domov navod).

Len číta súbory tohto stromu, stroje domácnosti nepotrebuje. Ide preto aj na prázdnom počítači pred inštaláciou.
"""
import json
import re
from pathlib import Path

PRIECINOK = Path(__file__).resolve().parents[1] / "docs" / "integracie"
ZOZNAM = PRIECINOK / "zoznam.json"
# Každý návod má tieto časti ako nadpisy druhej úrovne, v tomto poradí.
CASTI = ("Na čo to je", "Čo potrebujete", "Postup pre človeka", "Postup pre agenta", "Nastavenie v Redimo Domov",
         "Ako overíte, že to funguje", "Časté chyby", "Ako to odpojiť a vymazať", "Súkromie a čo odchádza von",
         "Oficiálna dokumentácia", "Overené")
POLIA = ("kluc", "nazov", "na_co", "moduly", "kroky", "obrazovka", "internet", "ucet", "platba", "udaje", "suhlas", "navod")
NEOVERENE = "zatiaľ neoverené na zariadení"


def zoznam() -> list:
    return json.loads(ZOZNAM.read_text(encoding="utf-8"))["integracie"]


def polozka(kluc: str) -> dict | None:
    """Kľúč sa len porovná so zoznamom, cesta k súboru je vždy zo zoznamu."""
    return next((p for p in zoznam() if p["kluc"] == kluc), None)


def navod(p: dict) -> str:
    return (PRIECINOK / p["navod"]).read_text(encoding="utf-8")


def casti(text: str) -> dict:
    """Nadpis druhej úrovne -> jeho text bez prázdnych okrajov, v poradí z návodu."""
    kusy = re.split(r"(?m)^## (.+)\n", text)
    return {nadpis.strip(): telo.strip() for nadpis, telo in zip(kusy[1::2], kusy[2::2])}


def riadok(p: dict) -> str:
    """Jeden riadok zoznamu pre človeka."""
    return f"{p['kluc']:<20} {p['nazov']}: {p['na_co']}"
