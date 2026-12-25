#!/usr/bin/env python3
"""Zoznamy v Home Assistante, s ktorými pracujú moduly: pripomienky modulu pamat, želania modulu agenti a nákup modulu nakup.

  kardea_ha_pripomienky.py over [zelania|nakup]    nič nemení
  kardea_ha_pripomienky.py nastav [zelania|nakup]  zoznam založí, ak ešte nie je; dá sa opakovať

Je to obyčajný zoznam úloh Home Assistanta (integrácia local_todo), človek ho vidí aj v aplikácii. Čo je v ňom napísané,
program nikdy nečíta ani nemení. Iné zoznamy domácnosti nechá tak.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = niečo chýba, 3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
import json
import sys
import urllib.error
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
from kardea_ha_priprava import ETC, ChybaHa, Ha, zistenie

DOMENA, NAZOV = "local_todo", "Pripomienky domu"
ENTITA = "todo.redimo_domov_pamat_pripomienky"        # pod týmto menom ju pozná modul pamat
# Pri prvom zozname si Home Assistant sťahuje knižnicu. Keby sme skončili skôr než on, založenie by zrušil napoly.
ZALOZENIE = 900
POKUSY, PAUZA = 30, 1                                  # entita sa objaví až chvíľu po založení zoznamu


@dataclass(frozen=True)
class Zoznam:
    id: str
    nazov: str
    entita: str
    coho: str
    krok: str


PRIPOMIENKY = Zoznam("pripomienky", NAZOV, ENTITA, "pripomienok", "07-pamat")
ZELANIA = Zoznam("zelania", "Želania pre agenta", "todo.redimo_domov_agenti_zelania", "želaní pre agenta", "10-agenti")
# Zoznam s názvom Nákup si ľudia často založia sami, náš sa preto volá inak.
NAKUP = Zoznam("nakup", "Nákup domácnosti", "todo.redimo_domov_nakup_zoznam", "nákupu", "09-moduly")
DALSIE = {z.id: z for z in (ZELANIA, NAKUP)}


async def _nasa_entita(ha, z: Zoznam) -> str | None:
    """Entita zoznamu s naším názvom, hoci sa po prerušenom nastavení ešte volá inak."""
    nase = {x["entry_id"] for x in await ha.zavolaj("config_entries/get", domain=DOMENA) if x["title"] == z.nazov}
    return next((e["entity_id"] for e in await ha.zavolaj("config/entity_registry/list")
                 if e["platform"] == DOMENA and e.get("config_entry_id") in nase), None)


async def _zaloz(ha, z: Zoznam) -> None:
    try:
        formular = await asyncio.to_thread(ha._posli, "config_entries/flow", ZALOZENIE, {"handler": DOMENA})
        odpoved = await asyncio.to_thread(ha._posli, f"config_entries/flow/{formular['flow_id']}", ZALOZENIE,
                                          {"todo_list_name": z.nazov})
    except urllib.error.HTTPError as e:
        raise ChybaHa(f"zoznam {z.coho} sa nepodarilo založiť (HTTP {e.code})") from None
    if odpoved.get("type") != "create_entry" and odpoved.get("reason") != "already_configured":
        raise ChybaHa(f"zoznam {z.coho} sa nepodarilo založiť")


async def _nacitaj_prerusene(ha, z: Zoznam) -> None:
    """Zoznam, ktorého zakladanie sa prerušilo, už záznam má, ale entitu nie, a Home Assistant sa oň sám nepostará."""
    for x in await ha.zavolaj("config_entries/get", domain=DOMENA):
        if x["title"] == z.nazov and x.get("state", "loaded") not in ("loaded", "setup_in_progress"):
            await asyncio.to_thread(ha._posli, f"config_entries/entry/{x['entry_id']}/reload", ZALOZENIE)


async def zoznam(ha, menit: bool, z: Zoznam = PRIPOMIENKY) -> dict:
    async def je() -> bool:
        return any(s["entity_id"] == z.entita and s["state"] != "unavailable" for s in await ha.zavolaj("get_states"))
    hotovo = await je()
    if menit and not hotovo:
        await _nacitaj_prerusene(ha, z)
        if await _nasa_entita(ha, z) is None:
            await _zaloz(ha, z)
        for i in range(POKUSY):
            if i:
                await asyncio.sleep(PAUZA)
            entita = await _nasa_entita(ha, z)
            if entita and entita != z.entita:
                # Cez zoznam by AI pridala pripomienku bez času a tá by nikdy nezaznela. Na všetky zoznamy má skripty modulov.
                await ha.zavolaj("homeassistant/expose_entity", assistants=["conversation"], entity_ids=[entita],
                                 should_expose=False)
                await ha.zavolaj("config/entity_registry/update", entity_id=entita, new_entity_id=z.entita)
            if hotovo := await je():
                break
    return zistenie(z.id, hotovo, f"Zoznam {z.coho} je v Home Assistante, volá sa {z.nazov}." if hotovo
                    else f"V Home Assistante ešte nie je zoznam {z.coho}.",
                    f"Spustite krok {z.krok}. Ak nepomôže, pozrite v Home Assistante Nastavenia, Zariadenia a služby, "
                    "Miestny zoznam úloh.")


async def priprav(menit: bool, profil, token: str, spojenie=Ha, co: Zoznam = PRIPOMIENKY) -> tuple[int, list]:
    try:
        async with spojenie(profil.adresa("ha"), {"token": token}) as ha:
            z = [await zoznam(ha, menit, co)]
    except ChybaHa as e:
        return 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Spustite kontrolu kroku 04-ha.")]
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        return 3, [zistenie("spojenie", False, f"Home Assistant neodpovedá ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží, a zopakujte krok.")]
    return (0 if z[0]["ok"] else 1), z


def main(argv: list) -> int:
    if argv[:1] not in (["over"], ["nastav"]) or argv[1:] and argv[1:] not in [[id_] for id_ in DALSIE]:
        print("Použitie: kardea_ha_pripomienky.py over | nastav [zelania | nakup]", file=sys.stderr)
        return 2
    try:
        profil = kardea_domacnost.nacitaj()
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    except (kardea_domacnost.ChybaProfilu, OSError) as e:
        kod, z = 3, [zistenie("profil", False, f"Chýba profil domácnosti alebo token ({type(e).__name__}).",
                              "Najprv dokončite kroky 04-ha a 06-domacnost.")]
    else:
        kod, z = asyncio.run(priprav(argv[0] == "nastav", profil, token, co=DALSIE[argv[1]] if argv[1:] else PRIPOMIENKY))
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
