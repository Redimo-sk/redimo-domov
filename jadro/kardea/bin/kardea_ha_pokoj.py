#!/usr/bin/env python3
"""Je dom v pokoji? Pred aktualizáciou overí, že doma práve nebeží nič, čo by prerušila. Nič nemení.

  kardea_ha_pokoj.py --ha <adresa> [--prisne] [--kym <sekúnd>]

Vypíše {"pokoj": true|false|null, "dovody": ["alarm", "rozhovor", "casovac"]}. Kód 0 = pokoj, 1 = niečo beží,
3 = nedá sa zistiť. Zapnutý alarm neprekáža, len spustený alebo práve sa zapínajúci. Minútka modulu casovac reštart prežije,
prekáža len vtedy, keď má zazvoniť do štvrťhodiny. Vlastné časovače hlasovej jednotky Home Assistant medzi stavmi neukazuje.

S `--prisne` ruší pokoj aj zvoniaci budík („budik“) a noc alebo tichý režim domácnosti („noc“). S `--kym` program čaká,
kým pokoj trvá, a skončí hneď, ako ho niečo naruší.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kardea_ha_priprava import ETC, ChybaHa, Ha

# druh entity -> (dôvod, stavy, v ktorých sa dom nesmie rušiť)
RUSNE = {
    "alarm_control_panel": ("alarm", {"triggered", "pending", "arming"}),
    "assist_satellite": ("rozhovor", {"listening", "processing", "responding"}),
    "timer": ("casovac", {"active"}),
}
BUDIK = "input_boolean.redimo_domov_budik_zvoni_"
MINUTKY, ZACHVILU = "sensor.redimo_domov_casovac", 900   # stav je čas, kedy zazvoní najbližšia minútka
TICHO = "input_boolean.redimo_domov_ticho"
NOC = ("input_datetime.redimo_domov_noc_od", "input_datetime.redimo_domov_noc_do")


def dovod(s: dict, prisne: bool = False) -> str:
    """Čím ruší pokoj jedna entita; prázdny text, keď ničím."""
    if prisne and s["entity_id"].startswith(BUDIK):
        return "budik" if s["state"] == "on" else ""
    if s["entity_id"] == MINUTKY:
        try:
            ostava = (datetime.fromisoformat(s["state"]) - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError):       # žiadna nebeží
            return ""
        return "casovac" if ostava < ZACHVILU else ""
    druh, rusne = RUSNE.get(s["entity_id"].split(".")[0], ("", ()))
    return druh if s["state"] in rusne else ""


def dovody(stavy: list, prisne: bool = False) -> list:
    """Prečo dom nie je v pokoji; prázdny zoznam znamená pokoj."""
    return sorted(({dovod(s, prisne) for s in stavy} | ({"noc"} if prisne and ma_byt_ticho(stavy) else set())) - {""})


def je_noc(podla: dict) -> bool | None:
    """Noc podľa nastavenia domácnosti, aj cez polnoc. None, keď ju nastavenú nemá."""
    od, do = (podla.get(e, "") for e in NOC)
    if not all(re.fullmatch(r"\d\d:\d\d:\d\d", x) for x in (od, do)):
        return None
    teraz = time.strftime("%H:%M:%S")
    return od <= teraz < do if od <= do else teraz >= od or teraz < do


def ma_byt_ticho(stavy: list) -> bool:
    """Noc alebo tichý režim. Rovnaké pravidlo má makro je_ticho()."""
    podla = {s["entity_id"]: s["state"] for s in stavy}
    if (noc := je_noc(podla)) is None:
        raise ChybaHa("nevie, kedy je doma noc")          # radšej nerušiť, než si noc domyslieť
    return podla.get(TICHO) == "on" or noc


async def straz(ha, sekund: int, prisne: bool) -> list:
    """Počká, kým pokoj trvá, najviac `sekund`. Vráti, čo ho narušilo."""
    koniec = time.monotonic() + sekund
    while (ostava := koniec - time.monotonic()) > 0:
        try:
            udalost = (await ha._prijmi(ostava)).get("event") or {}
        except asyncio.TimeoutError:
            break
        novy = (udalost.get("data") or {}).get("new_state")
        if novy and (preco := dovod(novy, prisne)):
            return [preco]
    return []


async def pokoj(adresa: str, token: str, spojenie=Ha, prisne: bool = False, kym: int = 0) -> tuple[int, dict]:
    try:
        async with spojenie(adresa, {"token": token}) as ha:
            if (await ha.zavolaj("get_config")).get("state", "RUNNING") != "RUNNING":
                return 3, {"pokoj": None, "dovody": []}         # po štarte ešte nepozná všetky stavy
            if kym:                           # skôr než stavy, aby medzi nimi a strážením nič neušlo
                await ha.zavolaj("subscribe_events", event_type="state_changed")
            preco = dovody(await ha.zavolaj("get_states"), prisne) or (await straz(ha, kym, prisne) if kym else [])
    except Exception as e:                    # odmietnutie, sieť alebo výpadok; do výpisu ide len druh chyby
        print(f"Home Assistant neodpovedá ({type(e).__name__}).", file=sys.stderr)
        return 3, {"pokoj": None, "dovody": []}
    return (1 if preco else 0), {"pokoj": not preco, "dovody": preco}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="kardea_ha_pokoj.py", description="Zistí, či je dom v pokoji.")
    p.add_argument("--ha", required=True, help="adresa Home Assistanta")
    p.add_argument("--prisne", action="store_true", help="pokoj ruší aj noc, tichý režim a zvoniaci budík")
    p.add_argument("--kym", type=int, default=0, help="čaká, kým pokoj trvá, najviac toľko sekúnd")
    a = p.parse_args(argv)
    try:
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    except OSError:
        kod, z = 3, {"pokoj": None, "dovody": []}
    else:
        kod, z = asyncio.run(pokoj(a.ha, token, prisne=a.prisne, kym=a.kym))
    print(json.dumps(z))
    return kod


if __name__ == "__main__":
    sys.exit(main())
