#!/usr/bin/env python3
"""Trvalé upozornenie v Home Assistante. Text sa číta zo štandardného vstupu.

  kardea_ha_upozornenie.py --ha <adresa> --nadpis <nadpis> [--id <označenie>] < text

Upozornenie s rovnakým označením nahradí predošlé, aby sa človeku nehromadili. Kód 0 = Home Assistant
ho prijal, 2 = chybné použitie, 3 = Home Assistant neodpovedá alebo príkaz neprijal.

Programy, ktoré už spojenie majú, volajú `do_telefonu`: správa ide do telefónov domácnosti ako každá iná správa domu.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kardea_ha_priprava import ETC, ChybaHa, Ha

PREDVOLENE_ID = "redimo_domov"
NAPIS = "script.redimo_domov_napis"                      # modul hlas


async def trvale(ha, nadpis: str, text: str, id_: str) -> None:
    await ha.zavolaj("call_service", domain="persistent_notification", service="create",
                     service_data={"notification_id": id_, "title": nadpis, "message": text})


async def do_telefonu(ha, nadpis: str, text: str, id_: str = PREDVOLENE_ID) -> None:
    """Skript, ktorý niekto premenoval alebo má priveľa behov, sa nezačne a nepovie to. Vtedy správu ukáže aspoň aplikácia."""
    async def naposledy():
        stavy = await ha.zavolaj("get_states")
        return next((s["attributes"].get("last_triggered") for s in stavy if s["entity_id"] == NAPIS), None)
    pred = await naposledy()
    with contextlib.suppress(ChybaHa):
        await ha.zavolaj("call_service", domain="script", service=NAPIS.partition(".")[2], service_data={"text": text})
        if await naposledy() != pred:
            return
    await trvale(ha, nadpis, text, id_)


async def upozorni(adresa: str, token: str, nadpis: str, text: str, id_: str = PREDVOLENE_ID, spojenie=Ha) -> int:
    try:
        async with spojenie(adresa, {"token": token}) as ha:
            await trvale(ha, nadpis, text, id_)
    except ChybaHa as e:
        print(f"Home Assistant upozornenie neprijal: {e}.", file=sys.stderr)
        return 3
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        print(f"Home Assistant neodpovedá ({type(e).__name__}).", file=sys.stderr)
        return 3
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="kardea_ha_upozornenie.py", description="Trvalé upozornenie v Home Assistante.")
    p.add_argument("--ha", required=True, help="adresa Home Assistanta")
    p.add_argument("--nadpis", required=True)
    p.add_argument("--id", default=PREDVOLENE_ID)
    a = p.parse_args(argv)
    text = sys.stdin.buffer.read().decode("utf-8", "replace").strip()
    if not text:
        print("Text upozornenia je prázdny.", file=sys.stderr)
        return 2
    try:
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    except OSError:
        print("Chýba token Home Assistanta. Dokončite krok 04-ha.", file=sys.stderr)
        return 3
    return asyncio.run(upozorni(a.ha, token, a.nadpis, text, a.id))


if __name__ == "__main__":
    sys.exit(main())
