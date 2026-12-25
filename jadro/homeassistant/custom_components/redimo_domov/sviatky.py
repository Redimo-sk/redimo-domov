"""Slovenské sviatky, v ktoré sa nepracuje. Čistý výpočet bez Home Assistanta a bez internetu, riadi sa ním aj budík a prehľad.

Zákon 241/1993 Z. z., znenie od roku 2027. Deň Ústavy (1. 9.), 28. október a 17. november sú sviatky,
no pracuje sa v ne, preto tu nie sú.
"""
from __future__ import annotations

from datetime import date, timedelta

# Názvy sa hovoria aj nahlas, preto bez skratiek.
PEVNE = {(1, 1): "Deň vzniku Slovenskej republiky", (1, 6): "Traja králi", (5, 1): "Sviatok práce",
         (5, 8): "Deň víťazstva nad fašizmom", (7, 5): "Cyril a Metod", (8, 29): "výročie Slovenského národného povstania",
         (9, 15): "Sedembolestná Panna Mária", (11, 1): "Všetkých svätých", (12, 24): "Štedrý deň",
         (12, 25): "prvý sviatok vianočný", (12, 26): "druhý sviatok vianočný"}


def velkonocna_nedela(rok: int) -> date:
    """Gregoriánsky kalendár, postup Meeus, Jones a Butcher."""
    a, (b, c) = rok % 19, divmod(rok, 100)
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mesiac, den = divmod(h + m - 7 * n + 114, 31)
    return date(rok, mesiac, den + 1)


def sviatok(den: date) -> str:
    """Názov sviatku, v ktorý sa nepracuje, inak prázdny text."""
    od_velkej_noci = (den - velkonocna_nedela(den.year)) / timedelta(days=1)
    return {-2: "Veľký piatok", 1: "Veľkonočný pondelok"}.get(od_velkej_noci) or PEVNE.get((den.month, den.day), "")
