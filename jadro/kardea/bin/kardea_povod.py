"""Pôvod Redimo Domov: názov, vývojár, web, kontakt a licencia.

Jediný zdroj je jadro/povod.json. Príkazový riadok, záver inštalácie, aplikácia, hlas aj opis uzla siete berú údaje len
odtiaľto, nikde inde sa neopisujú. Profil domácnosti ani meno asistentky ich nemenia. Nič z toho sa nikam neposiela samo.

V repozitári a v /opt/redimo-app leží povod.json v priečinku jadro, na stroji mozog v /opt/kardea vedľa priečinka bin.
"""
from __future__ import annotations

import json
from pathlib import Path

SUBOR = "povod.json"
POLIA = ("nazov", "vyvojar", "web", "kontakt", "licencia", "dodatky", "podpis")
ODKAZY = ("web", "kontakt")                      # otvorí ich len človek ťuknutím, preto len https
_TU = Path(__file__).resolve()

# Pevná odpoveď na „kto ťa vytvoril“ v jazyku otázky. Údaje dopĺňa povod.json, meno asistentky v nej nie je.
ODPOVEDE = {
    "sk": "{nazov} vytvoril {vyvojar}. Web: {web}, kontakt: {kontakt}.",
    "cs": "{nazov} vytvořil {vyvojar}. Web: {web}, kontakt: {kontakt}.",
    "en": "{nazov} was created by {vyvojar}. Website: {web}, contact: {kontakt}.",
}


class ChybaPovodu(Exception):
    """Súbor s pôvodom chýba alebo nemá správny tvar."""


def _najdi(meno: str, priecinky) -> Path | None:
    return next((p / meno for p in priecinky if (p / meno).is_file()), None)


def udaje() -> dict:
    """Všetky polia z povod.json. Chýbajúci súbor alebo iný tvar je chyba, nie prázdny pôvod."""
    cesta = _najdi(SUBOR, _TU.parents[1:3])
    if cesta is None:
        raise ChybaPovodu(f"Chýba súbor {SUBOR} s pôvodom programu. Stiahnite vydanie Redimo Domov znova.")
    try:
        data = json.loads(cesta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if (not isinstance(data, dict) or set(data) != set(POLIA) or not all(isinstance(data[k], str) and data[k].strip() for k in POLIA)
            or not all(data[k].startswith("https://") for k in ODKAZY)):
        raise ChybaPovodu(f"Súbor {SUBOR} nemá správny tvar. Stiahnite vydanie Redimo Domov znova.")
    return data


def verzia() -> str:
    """Číslo vydania zo súboru VERZIA, prázdne, keď tu nie je."""
    cesta = _najdi("VERZIA", _TU.parents[1:4])
    return cesta.read_text(encoding="utf-8").strip() if cesta else ""


def text() -> str:
    """Výpis pre človeka: bin/domov o-programe a záver inštalácie."""
    u, v = udaje(), verzia()
    return (f"{u['nazov']}{f', verzia {v}' if v else ''}\n"
            f"Vývojár: {u['vyvojar']}\n"
            f"Web: {u['web']}\n"
            f"Kontakt: {u['kontakt']}\n"
            f"Licencia: {u['licencia']} s dodatkami podľa {u['dodatky']}\n")


def pre_aplikaciu() -> dict:
    """Časť „O Redimo Domov“ v aplikácii a riadok na prihlasovacej obrazovke. Rovnaké pre každého, bez údaja domácnosti."""
    return {**udaje(), "verzia": verzia()}


def opis_uzla() -> dict:
    """Verejný opis uzla siete domácností: názov produktu a odkaz na pôvod, nič o domácnosti."""
    u = udaje()
    return {"produkt": u["nazov"], "povod": u["web"]}


def odpovede() -> dict:
    """Pevná odpoveď hlasu a rozhovoru v slovenčine, češtine a angličtine, bez modelu."""
    u = udaje()
    return {jazyk: veta.format(**u) for jazyk, veta in ODPOVEDE.items()}
