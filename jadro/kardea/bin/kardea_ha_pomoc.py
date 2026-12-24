#!/usr/bin/env python3
"""Doklad o odovzdaní v Home Assistante: stránka Domov, časť Pomoc.

  kardea_ha_pomoc.py over    nič nemení
  kardea_ha_pomoc.py nastav  vloží doklad do časti Pomoc alebo ho v nej vymení; dá sa opakovať

Stránku ani časť program nevytvára. Kým ich domácnosť nemá, je to v poriadku a doklad ostáva len v počítači.
Stránka Domov má v Home Assistante adresu `redimo-domov`, časť Pomoc sa volá Pomoc alebo má adresu `pomoc`.
Mení len svoju kartu, spozná ju podľa značky na začiatku textu. Ostatné karty nechá, ako sú.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = niečo chýba, 3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
from kardea_ha_priprava import ETC, ChybaHa, Ha, zistenie

DOKLAD = "odovzdanie.md"
STRANKA, CAST = "redimo-domov", "pomoc"
ZNACKA = "<!-- redimo-domov-odovzdanie -->\n"          # Home Assistant poznámku nezobrazí
RADA = "Spustite krok 13-odovzdanie."
BEZ_STRANKY = "Stránka Domov s časťou Pomoc v Home Assistante ešte nie je, doklad je zatiaľ len v počítači."


def cast_pomoc(nastavenie) -> dict | None:
    """Časť Pomoc zo stránky, alebo None."""
    for cast in (nastavenie or {}).get("views") or []:
        if CAST in (str(cast.get("path", "")).lower(), str(cast.get("title", "")).strip().lower()):
            return cast
    return None


def nasa_karta(cast: dict) -> dict | None:
    """Naša karta; novší druh časti má karty až vo svojich oddieloch."""
    for zoznam in (cast, *(cast.get("sections") or [])):
        for karta in zoznam.get("cards") or []:
            if karta.get("type") == "markdown" and str(karta.get("content", "")).startswith(ZNACKA):
                return karta
    return None


def vloz(cast: dict, text: str) -> None:
    karta = nasa_karta(cast)
    if karta is not None:
        karta["content"] = ZNACKA + text
        return
    karta = {"type": "markdown", "content": ZNACKA + text}
    if cast.get("type") == "sections":
        cast["sections"] = [*(cast.get("sections") or []), {"type": "grid", "cards": [karta]}]
    else:
        cast["cards"] = [*(cast.get("cards") or []), karta]


async def _stranka(ha) -> dict | None:
    """Nastavenie stránky Domov, alebo None, keď ju domácnosť nemá alebo si ju píše sama v súbore."""
    stranky = {s.get("url_path"): s for s in await ha.zavolaj("lovelace/dashboards/list")}
    if stranky.get(STRANKA, {}).get("mode") != "storage":
        return None
    try:
        return await ha.zavolaj("lovelace/config", url_path=STRANKA)
    except ChybaHa:                           # stránka je založená, ale ešte prázdna
        return None


async def pomoc(ha, menit: bool, text: str) -> dict:
    nastavenie = await _stranka(ha)
    cast = cast_pomoc(nastavenie)
    if cast is None:
        return zistenie("pomoc", True, BEZ_STRANKY)

    def sedi(cast) -> bool:
        return cast is not None and (nasa_karta(cast) or {}).get("content") == ZNACKA + text
    if menit and not sedi(cast):
        vloz(cast, text)
        await ha.zavolaj("lovelace/config/save", url_path=STRANKA, config=nastavenie)
        cast = cast_pomoc(await _stranka(ha))
    ok = sedi(cast)
    return zistenie("pomoc", ok, "Doklad je aj v Home Assistante, stránka Domov, časť Pomoc." if ok
                    else "V Home Assistante, stránka Domov, časť Pomoc, doklad chýba alebo je starý.", RADA)


async def priprav(menit: bool, adresa: str, token: str, text: str, spojenie=Ha) -> tuple[int, list]:
    try:
        async with spojenie(adresa, {"token": token}) as ha:
            z = await pomoc(ha, menit, text)
    except ChybaHa as e:
        return 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Spustite kontrolu kroku 04-ha.")]
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        return 3, [zistenie("spojenie", False, f"Home Assistant neodpovedá ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží, a zopakujte krok.")]
    return (0 if z["ok"] else 1), [z]


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("over", "nastav"):
        print("Použitie: kardea_ha_pomoc.py over | nastav", file=sys.stderr)
        return 2
    try:
        adresa = kardea_domacnost.nacitaj().adresa("ha")
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
        text = (ETC / DOKLAD).read_text(encoding="utf-8")
    except (kardea_domacnost.ChybaProfilu, OSError) as e:
        kod, z = 3, [zistenie("podklady", False, f"Chýba profil domácnosti, token alebo doklad ({type(e).__name__}).", RADA)]
    else:
        kod, z = asyncio.run(priprav(argv[0] == "nastav", adresa, token, text))
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
