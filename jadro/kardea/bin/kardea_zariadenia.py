#!/usr/bin/env python3
"""Nové zariadenie do modulov: zapíše ho do rolí v profile domácnosti a moduly hneď nasadí.

  kardea_zariadenia.py zarad   spúšťa ho redimo-domov-zariadenia.path, len čo človek povie, v ktorej miestnosti zariadenie je

Zoznam dá integrácia redimo_domov (nove.py). Do ktorej roly čo patrí, hovorí modul sám poľom `nove` v modul.json (docs/MODULY.md).
Program do rolí len pridáva: nič neodoberie, nemení poradie a citlivé zariadenie nezaradí nikdy. Doterajší profil odloží a nový
najprv skontroluje. Keď sa moduly nepodarí nasadiť, skúsi to pri ďalších behoch ešte dvakrát a potom to povie správcovi.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = niečo sa nepodarilo, 3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
from kardea_ha_poistky import Dom, nacitaj_udaje
from kardea_ha_priprava import ETC, ChybaHa, Ha, zistenie

STAV = Path("/var/lib/kardea/zariadenia.json")       # koľkokrát sa už nasadenie nepodarilo
POKUSOV = 3
IZBA = "{miestnost}"
TELEVIZORY = "tv.televizory"
# Bez týchto zistení modul so zmenou nebeží. Ostatné, napríklad otázka, na ktorú domácnosť ešte neodpovedala, tu neprekáža.
NASADENIE = {"subory", "nacitanie", "spojenie", "moduly", "vznik"}


def _svetla_izby(dom: Dom, oblast: str) -> list:
    return sorted(e for e in dom.entity if e.startswith("light.") and dom.bezna(e) and oblast in dom._miesta(e)["area_id"])


def _skupina(dom: Dom, eid: str) -> bool:
    """Samostatný skupinový prehrávač. Bežný člen môže tiež hlásiť skupinu, vtedy je v zozname aj sám."""
    a = dom.atributy.get(eid, {})
    clenovia = a.get("entity_id") or a.get("group_members")
    return (isinstance(clenovia, list) and 2 <= len(clenovia) <= 100 and eid not in clenovia
            and all(isinstance(e, str) and e.startswith("media_player.") and not dom.druhy.get(e, True) for e in clenovia)
            and len(set(clenovia)) > 1)


def doplnene(profil, moduly: dict, nove: list, dom: Dom) -> tuple[dict, list]:
    """(roly, ktoré sa zmenia: meno -> zoznam, názvy modulov, ktoré nové zariadenia používajú)."""
    roly, pouziju = {}, []
    for z in nove:
        eid, (domena, _, _) = z["entita"], z["entita"].partition(".")
        izba = profil.miestnost_podla_oblasti(z["oblast"])
        if dom.druhy.get(eid, True):                       # citlivé, alebo ho Home Assistant už nemá
            continue
        trieda = z["trieda"]
        if domena == "media_player" and trieda in ("", "speaker") and _skupina(dom, eid):
            trieda = "group"
        for modul in (m for m in moduly.values() if profil.modul(m.id) and not m.chyba):
            for r in modul.roly:
                typy = r.nove.get(domena)
                if typy is None or typy and trieda not in typy or IZBA in r.rola and izba is None:
                    continue
                if r.rola.startswith("svetla.pohyb_") and not z["svieti"]:
                    continue                               # človek povedal, že týmto snímačom sa rozsvecovať nemá
                meno = r.rola.replace(IZBA, izba.id if izba else "")
                ma = list(roly.get(meno, profil.roly_zoznam(meno)))
                if eid not in ma:
                    if ma and not r.viac or meno == TELEVIZORY and _uz_je(dom, eid, ma):
                        continue
                    if domena == "light" and not ma:       # bez zoznamu si modul svetlá izby hľadá podľa oblasti sám
                        pouziju.append(modul.nazov)
                        continue
                    if z["trieda"] == "svetlo" and not ma:  # prvý vypínač svetla nesmie zo zoznamu vyradiť ostatné svetlá
                        ma = _svetla_izby(dom, z["oblast"])
                    roly[meno] = [*ma, eid]
                pouziju.append(modul.nazov)
    return roly, list(dict.fromkeys(pouziju))


def _uz_je(dom: Dom, eid: str, televizory: list) -> bool:
    """Ten istý televízor sa cez viac integrácií hlási viackrát. Dvakrát zapísaný by sa pri rozhovore dvakrát stišoval."""
    oblast = dom._miesta(eid)["area_id"] if eid in dom.entity else {None}
    return any(t in dom.entity and dom._miesta(t)["area_id"] & oblast - {None} for t in televizory)


# --- profil ----------------------------------------------------------------------------------------------

def _s_rolami(cesta: Path, roly: dict) -> str:
    """Súbor roly.json s doplnenými rolami. Číta sa surový, aby v ňom ostalo všetko tak, ako to človek napísal."""
    dane = json.loads(cesta.read_text(encoding="utf-8"))
    for meno, zoznam in roly.items():
        stare = dane.get(meno, [])
        stare = [stare] if isinstance(stare, str) else stare
        dane[meno] = [*stare, *(e for e in zoznam if e not in stare)]
    return json.dumps(dane, ensure_ascii=False, indent=2) + "\n"


def _zapis(ciel: Path, text: str) -> None:
    """Naraz a s právami, aké súbor mal: číta ho aj skupina kardea."""
    docasny = ciel.with_name(f".{ciel.name}.docasny-{os.getpid()}")
    docasny.write_text(text, encoding="utf-8", newline="\n")
    shutil.copymode(ciel, docasny)
    if hasattr(os, "chown"):
        os.chown(docasny, ciel.stat().st_uid, ciel.stat().st_gid)
    os.replace(docasny, ciel)


def zapis_roly(profil, roly: dict, kam: str) -> object:
    """Nový profil najprv na kópii skontroluje, doterajší odloží do domacnost-zalohy/<kam> a až potom ho zapíše. Rozrobený návrh
    profilu dostane to isté, inak by nové zariadenie po jeho prijatí z rolí vypadlo."""
    cesta = Path(profil.cesta)
    with tempfile.TemporaryDirectory() as d:
        kopia = Path(d) / "profil"
        shutil.copytree(cesta, kopia)
        (kopia / "roly.json").write_text(text := _s_rolami(cesta / "roly.json", roly), encoding="utf-8", newline="\n")
        kardea_domacnost.nacitaj(kopia)                    # neplatný profil je výnimka a nič sa nezmenilo
    shutil.copytree(cesta, cesta.with_name(cesta.name + "-zalohy") / kam, dirs_exist_ok=True)
    _zapis(cesta / "roly.json", text)
    navrh = cesta.with_name(cesta.name + "-navrh") / "roly.json"
    if navrh.is_file():
        _zapis(navrh, _s_rolami(navrh, roly))
    return kardea_domacnost.nacitaj(cesta)


# --- celý postup -------------------------------------------------------------------------------------------

def _pokusy(stav: Path) -> int:
    try:
        return int(json.loads(stav.read_text(encoding="utf-8"))["pokusy"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0


async def zarad(profil, token: str, moduly: dict, nasad, spojenie=Ha, stav: Path = STAV,
                teraz=time.localtime) -> tuple[int, list]:
    tajomstva = {"token": token}
    async with spojenie(profil.adresa("ha"), tajomstva) as ha:
        nove = (await ha.zavolaj("redimo_domov/nove"))["zaradit"]
        if not nove:
            return 0, [zistenie("zariadenia", True, "Žiadne nové zariadenie nečaká na zaradenie do modulov.")]
        dom = Dom(*await nacitaj_udaje(ha), urcene=profil.urcene_zariadenia())
    roly, pouziju = doplnene(profil, moduly, nove, dom)
    pokusy, ok, z = _pokusy(stav), True, []
    if roly:
        profil = zapis_roly(profil, roly, time.strftime("%Y%m%d-%H%M%S", teraz()))
        z.append(zistenie("roly", True, f"Do profilu pribudli nové zariadenia, roly: {', '.join(sorted(roly))}."))
    if roly or pokusy:                                     # inak si ich moduly nájdu podľa miestnosti a nasadiť netreba nič
        stav.write_text(json.dumps({"pokusy": pokusy + 1}), encoding="utf-8")
        _, vysledok = await nasad(True, profil, token)
        ok = all(x["ok"] for x in vysledok if x["id"] in NASADENIE)
        z += [x for x in vysledok if not x["ok"]]
        if not ok and pokusy + 1 < POKUSOV:
            return 1, z                                    # zoznam ostáva v integrácii, časovač to skúsi znova
        stav.unlink(missing_ok=True)
    async with spojenie(profil.adresa("ha"), tajomstva) as ha:
        await ha.zavolaj("redimo_domov/nove_zaradene", entity=[x["entita"] for x in nove], moduly=pouziju, ok=ok)
    return 0 if ok else 1, [*z, zistenie("zariadenia", ok, f"Nové zariadenia sú zaradené, počet: {len(nove)}." if ok
                                         else "Nové zariadenia sú v profile, moduly sa však nepodarilo nasadiť.",
                                         "Spustite krok 09-moduly.")]


def main(argv: list) -> int:
    if argv != ["zarad"]:
        print("Použitie: kardea_zariadenia.py zarad", file=sys.stderr)
        return 2
    try:
        import kardea_moduly as km
    except ImportError:                                    # inštalácia je ešte len pri kroku 08-hlas, moduly prinesie krok 09
        return 0
    try:
        profil = kardea_domacnost.nacitaj()
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
        moduly, _ = km.pridaj_doplnky(profil, km.nacitaj_moduly())
        kod, z = asyncio.run(zarad(profil, token, moduly, km.priprav))
    except (kardea_domacnost.ChybaProfilu, km.ChybaModulu, OSError) as e:
        kod, z = 3, [zistenie("profil", False, f"Nové zariadenia sa nedajú zaradiť ({type(e).__name__}).",
                              "Skontrolujte profil domácnosti a moduly: bin/domov over.")]
    except ChybaHa as e:
        kod, z = 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Spustite krok 08-hlas.")]
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        kod, z = 3, [zistenie("spojenie", False, f"Home Assistant neodpovedá ({type(e).__name__}).",
                              "Skontrolujte, či stroj ha beží.")]
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
