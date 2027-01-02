"""Náklady na AI medzi bránou modelov, databázou a Home Assistantom. Volá ho strážca hlasu pri každej kontrole.

Brána (kardea_brana_strop.py) ku každému dňu a druhu práce pripočítava odhad v dolároch. Tu sa z toho spraví prehľad pre stránku
Domov, uloží sa do tabuľky `naklady_ai` a opačným smerom ide mesačný strop, ktorý určil človek. Text rozhovoru tu nie je nikde.
"""
from __future__ import annotations

import contextlib
import json
import os
from datetime import date
from pathlib import Path

NAPOCITANE = Path("/var/lib/kardea-brana/naklady.json")      # píše brána
STROP = Path("/var/lib/kardea/strop_ai.json")                # číta brána
NAZVY = {"rozhovor": "rozhovor", "prepis": "prepis reči", "hlas": "prirodzený hlas", "pamat": "pamäť",
         "skuska": "skúška rozhovoru", "ine": "ostatné"}
UPOZORNI = 0.8                                               # od tejto časti sumy príde prvá správa
_POLIA = ("pocet", "zlyhalo", "bez_ceny", "cena")


def nacitaj() -> dict | None:
    """Čo napočítala brána, alebo None, kým nič nespočítala."""
    try:
        d = json.loads(NAPOCITANE.read_text(encoding="utf-8"))
        dni = {str(den): {str(k): {p: h[p] for p in _POLIA} for k, h in druhy.items()} for den, druhy in d["dni"].items()}
        return {"vynechane": d.get("vynechane", {}), "dni": dni, "modely": [str(m) for m in d["modely"]], "zlyhania": {k: int(v) for k, v in d["zlyhania"].items()}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def prehlad(dni: dict, dnes: str, modely=()) -> dict:
    """Dnes a tento mesiac v dolároch, mesiac aj podľa druhu práce od najdrahšieho. S `bez_ceny` je skutočná suma vyššia."""
    mesiac: dict = {}
    for den, druhy in dni.items():
        for druh, d in druhy.items() if den[:7] == dnes[:7] else ():
            m = mesiac.setdefault(druh, dict.fromkeys(_POLIA, 0))
            for p in _POLIA:
                m[p] += d[p]
    bez_ceny = sum(m["bez_ceny"] for m in mesiac.values())
    return {"den": dnes, "dnes": round(sum(d["cena"] for d in dni.get(dnes, {}).values()), 4),
            "mesiac": round(sum(m["cena"] for m in mesiac.values()), 4),
            "druhy": [{"co": NAZVY.get(k, k), "pocet": m["pocet"], "cena": round(m["cena"], 4)}
                      for k, m in sorted(mesiac.items(), key=lambda x: (-x[1]["cena"], x[0]))],
            "bez_ceny": bez_ceny, "modely": list(modely) if bez_ceny else []}


def uroven(suma: float, strop: float) -> int:
    """Koľko percent stropu už treba človeku povedať: 0, 80 alebo 100."""
    return 0 if strop <= 0 or suma < UPOZORNI * strop else 80 if suma < strop else 100


def _strop_v_subore() -> float | None:
    try:
        return float(json.loads(STROP.read_text(encoding="utf-8"))["strop"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def doniesol_strop() -> float:
    return _strop_v_subore() or 0.0


def zapis_strop(strop: float, zrusil_clovek: bool = False) -> None:
    """Číta ho služba brány, ktorá nebeží ako správca. Nula v súbore znamená, že sumu zrušil človek, a brána potom posiela bez
    obmedzenia. Nula, ktorú nikto nezadal, môže byť aj stratené nastavenie: súbor vtedy zmizne a kde suma bola, tam brána stojí."""
    strop, zapisany = max(strop, 0.0), _strop_v_subore()
    if strop == 0 and not zrusil_clovek:
        if zapisany != 0:
            STROP.unlink(missing_ok=True)
    elif zapisany != strop:
        docasny = STROP.with_name(f".{STROP.name}.{os.getpid()}")
        docasny.write_text(json.dumps({"strop": strop}), encoding="utf-8")
        docasny.chmod(0o644)
        os.replace(docasny, STROP)


def pripoj():
    import pymysql
    return pymysql.connect(unix_socket="/run/mysqld/mysqld.sock", user="root", database="kardea", charset="utf8mb4",
                           autocommit=True, connect_timeout=4, read_timeout=8, write_timeout=8)


def uloz(dni: dict, spojenie=pripoj) -> None:
    """Súčty dňa len rastú. Keby brána o svoj súbor prišla, v databáze ostane, čo už bolo."""
    prikaz = (f"INSERT INTO naklady_ai (den, druh, {', '.join(_POLIA)}) VALUES (%s, %s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE "
              + ", ".join(f"{p}=GREATEST({p}, VALUES({p}))" for p in _POLIA))
    with contextlib.closing(spojenie()) as db, db.cursor() as c:
        for den, druhy in sorted(dni.items()):
            c.executemany(prikaz, [(date.fromisoformat(den), druh[:20], *(d[p] for p in _POLIA)) for druh, d in druhy.items()])


# --- vety ---------------------------------------------------------------------------------------------------

def suma_slovom(x: float) -> str:
    return f"{x:.2f}".replace(".", ",") + " $"


def veta_strop(cast: int, mesiac: float, strop: float, tyka: bool) -> str:
    zvysis = "zvýšiš" if tyka else "zvýšite"
    if cast == 100:
        return (f"Mesačná suma na AI {suma_slovom(strop)} sa minula, voľný rozhovor preto stojí do prvého v mesiaci, alebo kým "
                f"ju na stránke Domov ne{zvysis}; povely aj automatizácie fungujú ďalej.")
    return (f"AI stála tento mesiac asi {suma_slovom(mesiac)} z {suma_slovom(strop)}; keď sa suma minie, voľný rozhovor do konca "
            f"mesiaca prestane, povely aj automatizácie pôjdu ďalej.")


def veta_bez_ceny(modely: list, tyka: bool) -> str:
    return (f"Mesačnú sumu na AI neviem ustrážiť, lebo cenu modelu {', '.join(modely) or 'AI'} nepoznám; skutočné náklady "
            f"{'uvidíš' if tyka else 'uvidíte'} v účte u poskytovateľa.")
