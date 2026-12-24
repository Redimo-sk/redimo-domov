#!/usr/bin/env python3
"""Je dom v pokoji? Pred aktualizáciou overí, že doma práve nebeží nič, čo by prerušila. Nič nemení.

  kardea_ha_pokoj.py --ha <adresa>

Vypíše {"pokoj": true|false|null, "dovody": ["alarm", "rozhovor", "casovac"]}. Kód 0 = pokoj, 1 = niečo beží,
3 = nedá sa zistiť. Zapnutý alarm neprekáža, len spustený alebo práve sa zapínajúci. Časovače spustené hlasom
drží hlasová jednotka a Home Assistant ich medzi stavmi neukazuje, preto ich program nevidí.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kardea_ha_priprava import ETC, Ha

# druh entity -> (dôvod, stavy, v ktorých sa dom nesmie rušiť)
RUSNE = {
    "alarm_control_panel": ("alarm", {"triggered", "pending", "arming"}),
    "assist_satellite": ("rozhovor", {"listening", "processing", "responding"}),
    "timer": ("casovac", {"active"}),
}


def dovody(stavy: list) -> list:
    """Prečo dom nie je v pokoji; prázdny zoznam znamená pokoj."""
    najdene = set()
    for s in stavy:
        dovod, rusne = RUSNE.get(s["entity_id"].split(".")[0], ("", ()))
        if s["state"] in rusne:
            najdene.add(dovod)
    return sorted(najdene)


async def pokoj(adresa: str, token: str, spojenie=Ha) -> tuple[int, dict]:
    try:
        async with spojenie(adresa, {"token": token}) as ha:
            if (await ha.zavolaj("get_config")).get("state", "RUNNING") != "RUNNING":
                return 3, {"pokoj": None, "dovody": []}         # po štarte ešte nepozná všetky stavy
            preco = dovody(await ha.zavolaj("get_states"))
    except Exception as e:                    # odmietnutie, sieť alebo výpadok; do výpisu ide len druh chyby
        print(f"Home Assistant neodpovedá ({type(e).__name__}).", file=sys.stderr)
        return 3, {"pokoj": None, "dovody": []}
    return (1 if preco else 0), {"pokoj": not preco, "dovody": preco}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="kardea_ha_pokoj.py", description="Zistí, či je dom v pokoji.")
    p.add_argument("--ha", required=True, help="adresa Home Assistanta")
    a = p.parse_args(argv)
    try:
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    except OSError:
        kod, z = 3, {"pokoj": None, "dovody": []}
    else:
        kod, z = asyncio.run(pokoj(a.ha, token))
    print(json.dumps(z))
    return kod


if __name__ == "__main__":
    sys.exit(main())
