#!/usr/bin/env python3
"""Hlasové jednotky v izbách (všetko, čo Home Assistant pozná ako assist_satellite).

  kardea_ha_satelity.py over                        nič nemení
  kardea_ha_satelity.py nastav                      doplní, čo chýba; dá sa opakovať
  kardea_ha_satelity.py nastav --skuska <miestnost> to isté a na jednotkách v miestnosti prehrá skúšobný zvuk

Každá jednotka dostane asistentku Kardea, keď má vybranú len predvolenú, a najvyššiu citlivosť, keď ju má ešte z
výroby. Budiace slovo program nemení, ostáva to, ktoré má jednotka zapnuté, aj keď profil uvádza iné. Zapamätá si ho, aby
doklad o odovzdaní povedal to pravé. Zvuk bez `--skuska` nikdy neprehrá, doma môže niekto spať.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = niečo chýba, 2 = chybné použitie,
3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
from kardea_ha_povely import MENO
from kardea_ha_priprava import CLOVEK, ETC, ChybaHa, Ha, zistenie

STAV = Path("/var/lib/kardea/satelity.json")     # ktorým voľbám citlivosti sme sa už venovali a na čo jednotky počúvajú
PREDVOLENA = "preferred"                         # výber asistentky, ktorý človek nechal na predvolenej
# Voľba „Wake word sensitivity“ jednotky Voice PE od najnižšej po najvyššiu; prvá je z výroby.
CITLIVOST = ("Slightly sensitive", "Moderately sensitive", "Very sensitive")
NEZNAME = (None, "unavailable", "unknown")
VIE_ZACAT = 2                                    # AssistSatelliteEntityFeature.START_CONVERSATION
RADA = "Spustite krok 09-moduly."
BEZ_JEDNOTKY = "Hlasovú jednotku Home Assistant nemá. Povely sa dajú písať aj hovoriť v aplikácii Home Assistant."


@dataclass(frozen=True)
class Jednotka:
    entita: str
    meno: str
    oblast: str | None
    vybery: tuple                                # voľby (select) toho istého zariadenia z registra entít

    def zistenie(self, cast: str, ok: bool, co: str, rada: str = "", caka: str = "") -> dict:
        return zistenie(f"satelit-{self.entita.partition('.')[2]}-{cast}", ok, co, rada, caka)


def slova(text: str) -> str:
    """„Okay, Nabu!“ aj „okay nabu“ je to isté slovo."""
    bez = "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if unicodedata.category(c) != "Mn")
    return " ".join("".join(c if c.isalnum() else " " for c in bez).split())


def vymenuj(mena) -> str:
    return ", ".join(f"„{m}“" for m in mena)


async def jednotky(ha) -> list:
    zariadenia = {z["id"]: z for z in await ha.zavolaj("config/device_registry/list")}
    entity = [e for e in await ha.zavolaj("config/entity_registry/list") if not e.get("disabled_by")]
    vysledok = []
    for e in sorted(entity, key=lambda e: e["entity_id"]):
        if not e["entity_id"].startswith("assist_satellite."):
            continue
        cislo = e.get("device_id")
        z = zariadenia.get(cislo) or {}
        meno = z.get("name_by_user") or z.get("name") or e.get("name") or e["entity_id"]
        vybery = tuple(x for x in entity if cislo and x.get("device_id") == cislo and x["entity_id"].startswith("select."))
        vysledok.append(Jednotka(e["entity_id"], meno, e.get("area_id") or z.get("area_id"), vybery))
    return vysledok


async def stavy(ha) -> dict:
    return {s["entity_id"]: s for s in await ha.zavolaj("get_states")}


async def vyber(ha, entita: str, volba: str) -> str | None:
    """Prepne voľbu a vráti, čo potom naozaj platí."""
    await ha.zavolaj("call_service", domain="select", service="select_option",
                     service_data={"option": volba}, target={"entity_id": entita})
    return ((await stavy(ha)).get(entita) or {}).get("state")


def izba(j: Jednotka, profil) -> dict:
    m = profil.miestnost_podla_oblasti(j.oblast) if j.oblast else None
    if m is None:
        return j.zistenie("izba", False, f"Hlasová jednotka „{j.meno}“ nie je v žiadnej miestnosti z profilu domácnosti.",
                          "V Home Assistante jej zariadeniu nastavte oblasť miestnosti, v ktorej stojí. Keď je miestnosť "
                          "nová, pripravte nový návrh profilu: bin/domov navrh-profilu.", caka=CLOVEK)
    doplnit = "" if m.satelit else " Aby tam dom aj hlásil, pripravte nový návrh profilu: bin/domov navrh-profilu."
    return j.zistenie("izba", True, f"Hlasová jednotka „{j.meno}“ je {m.kde}.{doplnit}")


async def asistentka(ha, menit: bool, j: Jednotka, su: dict, konf: dict) -> dict:
    entita = next((x["entity_id"] for x in j.vybery if x.get("translation_key") == "pipeline"),
                  konf.get("pipeline_entity_id"))
    if not entita:
        return j.zistenie("asistentka", True, f"„{j.meno}“ nemá vlastný výber asistentky, používa predvolenú.")
    s = su.get(entita) or {}
    je, moznosti = s.get("state"), (s.get("attributes") or {}).get("options") or []
    if je == PREDVOLENA and menit and MENO in moznosti:
        je = await vyber(ha, entita, MENO)
    if je == MENO:
        return j.zistenie("asistentka", True, f"„{j.meno}“ používa asistentku {MENO}.")
    if je == PREDVOLENA:
        return j.zistenie("asistentka", False, f"„{j.meno}“ ešte nemá vybranú asistentku {MENO}.",
                          RADA if MENO in moznosti else "Najprv dokončite krok 08-hlas.")
    if je in NEZNAME:
        return j.zistenie("asistentka", False, f"„{j.meno}“ zatiaľ nehlási, ktorú asistentku používa.", RADA)
    return j.zistenie("asistentka", True, f"„{j.meno}“ má vybranú asistentku „{je}“, nechávam ju.")


async def citlivost(ha, menit: bool, j: Jednotka, su: dict, pamat: list) -> list:
    """Nikdy neznižuje. Zdvihne len hodnotu z výroby a len raz; čo je potom nastavené, patrí človeku."""
    z = []
    for x in j.vybery:
        s = su.get(x["entity_id"]) or {}
        je = s.get("state")
        if set((s.get("attributes") or {}).get("options") or []) != set(CITLIVOST) or je not in CITLIVOST:
            continue
        kluc = x.get("unique_id") or x["entity_id"]
        if je == CITLIVOST[0] and kluc not in pamat and menit:
            je = await vyber(ha, x["entity_id"], CITLIVOST[-1])
        if menit and je != CITLIVOST[0]:
            pamat.append(kluc)
        if je == CITLIVOST[-1]:
            z.append(j.zistenie("citlivost", True, f"„{j.meno}“ má najvyššiu citlivosť na budiace slovo."))
        elif je != CITLIVOST[0] or kluc in pamat:
            z.append(j.zistenie("citlivost", True, f"„{j.meno}“ má citlivosť „{je}“, nemením ju. Keď vás nepočuje, "
                                                   "zvýšte ju na stránke zariadenia."))
        else:
            z.append(j.zistenie("citlivost", False, f"„{j.meno}“ má citlivosť na budiace slovo z výroby, najnižšiu.", RADA))
    return z


def budiace_slovo(j: Jednotka, konf: dict, chcem: str, pocuva: dict) -> dict:
    """Platí slovo, ktoré má jednotka zapnuté. Že profil uvádza iné, nie je porucha, človek sa to len dozvie."""
    ponuka = {w["id"]: w["wake_word"] for w in konf.get("available_wake_words") or []}
    if not ponuka:
        return j.zistenie("slovo", True, f"„{j.meno}“ neohlasuje budiace slová, preto ich neoverujem.")
    zapnute = [ponuka.get(i, i) for i in konf.get("active_wake_words") or []]
    if not zapnute:
        return j.zistenie("slovo", False, f"„{j.meno}“ nemá zapnuté žiadne budiace slovo, ponúka {vymenuj(ponuka.values())}.",
                          "Zapnite jedno v Home Assistante na stránke zariadenia.", caka=CLOVEK)
    pocuva[j.entita] = zapnute
    ine = "" if slova(chcem) in map(slova, zapnute) else f", nie na „{chcem}“ z profilu"
    return j.zistenie("slovo", True, f"„{j.meno}“ počúva na {vymenuj(zapnute)}{ine}; iné z ponuky "
                                     f"({vymenuj(ponuka.values())}) zapnete v Home Assistante na stránke zariadenia.")


def pocuvanie(j: Jednotka, su: dict) -> list:
    """Že jednotka po otázke ďalej nepočúva, nie je porucha. Človek má však vedieť, prečo ju musí znova osloviť."""
    vie = (su[j.entita].get("attributes") or {}).get("supported_features")
    if vie is None or vie & VIE_ZACAT:
        return []
    return [j.zistenie("pocuvanie", True, f"„{j.meno}“ po otázke ďalej nepočúva, treba ju znova osloviť. Pomôcť môže novší "
                                          "firmvér.")]


async def skuska(ha, j: Jednotka) -> dict:
    """Jednotka si zvuk stiahne a prehrá. Či ho bolo počuť, Home Assistant nevie."""
    try:
        o = await ha.zavolaj("assist_satellite/test_connection", cas=45, entity_id=j.entita)
    except ChybaHa as e:
        return j.zistenie("skuska", False, f"„{j.meno}“ skúšobný zvuk neprijala: {e}.", "Skontrolujte ju a skúste to znova.")
    ok = (o or {}).get("status") == "success"
    return j.zistenie("skuska", ok, f"„{j.meno}“ si skúšobný zvuk stiahla. Či ho bolo počuť, vie len ten, kto je pri nej." if ok
                      else f"„{j.meno}“ si skúšobný zvuk do pol minúty nevyzdvihla.",
                      "Skontrolujte napájanie a Wi-Fi jednotky a skúste to znova.")


async def jedna(ha, menit: bool, profil, j: Jednotka, su: dict, pamat: dict, skusat: bool) -> list:
    """Chyba jednej jednotky ostatné nezastaví."""
    z = [izba(j, profil)]
    if (su.get(j.entita) or {}).get("state") in (None, "unavailable"):
        return [*z, j.zistenie("spojenie", False, f"„{j.meno}“ je nedostupná.",
                               "Skontrolujte, či je zapojená a v dosahu domácej Wi-Fi.", caka=CLOVEK)]
    z.append(j.zistenie("spojenie", True, f"Home Assistant má s „{j.meno}“ spojenie."))
    try:
        konf = await ha.zavolaj("assist_satellite/get_configuration", entity_id=j.entita)
        z.append(await asistentka(ha, menit, j, su, konf))
        z += await citlivost(ha, menit, j, su, pamat["citlivost"])
        z.append(budiace_slovo(j, konf, profil.asistentka.budiace_slovo, pamat["slova"]))
        z += pocuvanie(j, su)
    except ChybaHa as e:
        return [*z, j.zistenie("nastavenie", False, f"„{j.meno}“ sa nepodarilo skontrolovať: {e}.", RADA)]
    if skusat:
        z.append(await skuska(ha, j))
    return z


def nacitaj_pamat() -> dict:
    """{"citlivost": voľby, ktorým sme sa už venovali, "slova": jednotka -> na čo počúva}"""
    try:
        data = json.loads(STAV.read_text(encoding="utf-8"))
        return {"citlivost": sorted(data["citlivost"]), "slova": dict(data.get("slova") or {})}
    except FileNotFoundError:
        return {"citlivost": [], "slova": {}}


def uloz_pamat(pamat: dict) -> None:
    STAV.parent.mkdir(parents=True, exist_ok=True)
    novy = STAV.with_suffix(".novy")
    novy.write_text(json.dumps(pamat, ensure_ascii=False), encoding="utf-8")
    os.replace(novy, STAV)


async def vsetky(ha, menit: bool, profil, miestnost) -> list:
    najdene = await jednotky(ha)
    v_izbe = [j for j in najdene if miestnost and j.oblast == miestnost.oblast_ha]
    z = []
    if miestnost and not v_izbe:
        z.append(zistenie("skuska", False, f"{miestnost.kde[:1].upper()}{miestnost.kde[1:]} nie je žiadna hlasová jednotka, zvuk som neprehrala.",
                          "Skontrolujte, či má jednotka v Home Assistante nastavenú oblasť tejto miestnosti."))
    pamat = nacitaj_pamat()
    pamat["slova"] = {e: s for e, s in pamat["slova"].items() if e in {j.entita for j in najdene}}
    su = await stavy(ha) if najdene else {}
    try:
        for j in najdene:
            z += await jedna(ha, menit, profil, j, su, pamat, j in v_izbe)
    finally:                                     # čo sa stihlo zmeniť, to si pamätá aj po výpadku
        pamat["citlivost"] = sorted(set(pamat["citlivost"]))
        if menit and pamat != nacitaj_pamat():
            uloz_pamat(pamat)
    return z if najdene else [*z, zistenie("satelity", True, BEZ_JEDNOTKY)]


async def priprav(menit: bool, profil, token: str, miestnost=None, spojenie=Ha) -> tuple[int, list]:
    try:
        async with spojenie(profil.adresa("ha"), {"token": token}) as ha:
            z = await vsetky(ha, menit, profil, miestnost)
    except ChybaHa as e:
        return 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Spustite kontrolu kroku 04-ha.")]
    except Exception as e:                    # sieť, výpadok alebo nečitateľná pamäť; do výpisu ide len druh chyby
        return 3, [zistenie("spojenie", False, f"Hlasové jednotky sa nedajú skontrolovať ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží, a zopakujte krok.")]
    return (0 if all(x["ok"] for x in z) else 1), z


def hladaj_miestnost(profil, meno: str):
    return next((m for m in profil.miestnosti if slova(meno) in (slova(m.id), slova(m.nazov))), None)


def main(argv: list) -> int:
    skusat = len(argv) == 3 and argv[:2] == ["nastav", "--skuska"]
    if not skusat and argv not in (["over"], ["nastav"]):
        print("Použitie: kardea_ha_satelity.py over | nastav [--skuska <miestnost>]", file=sys.stderr)
        return 2
    try:
        profil = kardea_domacnost.nacitaj()
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    except (kardea_domacnost.ChybaProfilu, OSError) as e:
        kod, z = 3, [zistenie("profil", False, f"Chýba profil domácnosti alebo token ({type(e).__name__}).",
                              "Najprv dokončite kroky 04-ha a 06-domacnost.")]
    else:
        miestnost = hladaj_miestnost(profil, argv[2]) if skusat else None
        if skusat and miestnost is None:
            kod, z = 2, [zistenie("skuska", False, f"Miestnosť „{argv[2]}“ v profile nie je.",
                                  "Použite jednu z: " + ", ".join(m.id for m in profil.miestnosti) + ".")]
        else:
            kod, z = asyncio.run(priprav(argv[0] == "nastav", profil, token, miestnost))
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
