#!/usr/bin/env python3
"""Slovenské povely, miestny prepis a hlas v Home Assistante podľa profilu domácnosti.

  kardea_ha_povely.py over    nič nemení
  kardea_ha_povely.py nastav  doplní, čo chýba; dá sa opakovať

Home Assistant pozná oblasť len pod jej menom, „v obývačke“ ani „do obývačky“ nerozozná. Tvary má profil
domácnosti, program ich pridá oblastiam ako ďalšie mená. Mená, ktoré si pridal človek, ostávajú.
Povely, prepis reči aj hlas potom fungujú bez internetu a bez účtu AI.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = niečo chýba, 3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
from kardea_ha_priprava import ETC, ChybaHa, Ha, doplnok, integracia, zistenie

ROZHOVOR = "conversation.home_assistant"        # povely spracuje priamo Home Assistant
# Ako sa asistentka volá v Home Assistante a ako sa volala: {"id": asistentka, "mena": od posledného}. Podľa toho ju po zmene mena
# nájde každý program a druhá nevznikne. Bez súboru má predvolené meno.
ASISTENTKA = Path("/var/lib/kardea/asistentka.json")
# Pri návrate programov môže krok 06 obnoviť starší profil skôr, než krok 08 obnoví tento modul.
# Strážca musí aj vtedy vedieť prečítať stav. Bez predvoleného mena nesmieme založiť druhú asistentku.
MENO = getattr(kardea_domacnost, "PREDVOLENE_MENO", None)
PREDLOZKY = {"v", "vo", "na", "do", "k", "ku", "pri", "za", "pod", "nad", "u"}
RADA = "Spustite krok 08-hlas znova."
# Miestny prepis a hlas: doplnok, meno, voľby, ktoré potrebujeme, a entita, ktorú z neho urobí Home Assistant.
# Knižnica sherpa má pre slovenčinu model Fluid Speech Pro. Na 60 ľudských nahrávkach mal 10,5 % zlých slov za 0,6 s,
# Whisper doladený na slovenčinu 16,6 % za 2,5 s. Na „auto“ by si počítač s väčšou pamäťou vybral Canary (13,3 %).
PREPIS = ("core_whisper", "Whisper", {"language": "sk", "model": "auto", "stt_library": "sherpa"}, "stt.faster_whisper")
HLAS = ("core_piper", "Piper", {"voice": "sk_SK-lili-medium"}, "tts.piper")
HLAS_DOMU = "tts.redimo_domov_hlas"             # integrácia redimo_domov: prirodzený hlas, ktorý miestny vždy zastúpi


def tvary(miestnost) -> list:
    """„v obývačke“ a „do obývačky“ → obývačke, obývačky. Všeobecné „v miestnosti X“ nič nepridá."""
    vysledok = []
    for tvar in (miestnost.kde, miestnost.kam):
        prve, _, zvysok = tvar.partition(" ")
        if prve.lower() in PREDLOZKY and zvysok and not zvysok.startswith("miestnosti "):
            vysledok.append(zvysok)
    return list(dict.fromkeys(t for t in vysledok if t.lower() != miestnost.nazov.lower()))


async def izby(ha, menit: bool, miestnosti) -> dict:
    oblasti = {o["area_id"]: o for o in await ha.zavolaj("config/area_registry/list")}
    nezname, chyba = [], []
    for m in miestnosti:
        oblast = oblasti.get(m.oblast_ha)
        if oblast is None:
            nezname.append(m.nazov)
            continue
        ma = oblast.get("aliases") or []
        nove = [t for t in tvary(m) if t.lower() not in {a.lower() for a in ma}]
        if nove and menit:
            await ha.zavolaj("config/area_registry/update", area_id=m.oblast_ha, aliases=[*ma, *nove])
        elif nove:
            chyba.append(m.nazov)
    if nezname:
        return zistenie("izby", False, "V Home Assistante chýba oblasť pre: " + ", ".join(nezname) + ".",
                        "Vráťte ju tam, alebo miestnosť zmeňte v profile: bin/domov navrh-profilu --uprav.")
    return zistenie("izby", not chyba, "Home Assistant rozumie skloňovaným menám miestností." if not chyba
                    else "Home Assistant ešte nerozumie tvarom miestností: " + ", ".join(chyba) + ".", RADA)


async def miestny_hlas(ha, menit: bool) -> list:
    """Prepis a hlas priamo v domácnosti. Ostatné voľby doplnkov ostanú, ako sú."""
    z = [await doplnok(ha, menit, slug, meno, lambda ma, nase=nase: {**ma, **nase}, {})
         for slug, meno, nase, _ in (PREPIS, HLAS)]

    async def hotovo():                       # nie počet integrácií, ale náš prepis aj hlas so slovenčinou
        return all([(await _stroj(ha, "stt", PREPIS[3]))[0], (await _stroj(ha, "tts", HLAS[3]))[0]])
    return [*z, await integracia(ha, menit and all(x["ok"] for x in z), "wyoming", "prepisu a hlasu", hotovo)]


async def _stroj(ha, druh: str, entita: str):
    """Entita a jej označenie slovenčiny, alebo (None, None), keď ju Home Assistant nemá."""
    for p in (await ha.zavolaj(f"{druh}/engine/list", language="sk"))["providers"]:
        jazyky = [j for j in p.get("supported_languages") or [] if j.lower()[:2] == "sk"]
        if p["engine_id"] == entita and jazyky:
            return entita, jazyky[0]
    return None, None


def _pamat() -> tuple[str | None, list]:
    try:
        dane = json.loads(ASISTENTKA.read_text(encoding="utf-8"))
        return dane["id"], [m for m in dane["mena"] if isinstance(m, str)]
    except (OSError, ValueError, KeyError, TypeError):
        return None, []


def mena() -> list:
    """Mená, pod ktorými môže asistentka v Home Assistante byť, od posledného."""
    ulozene = _pamat()[1]
    return list(dict.fromkeys([*ulozene, MENO] if MENO else ulozene))


def zapamataj(id_: str | None, meno: str) -> None:
    """Skôr než sa asistentka premenuje, aby ju po výpadku uprostred zmeny bolo podľa čoho nájsť."""
    nove = {"id": id_, "mena": list(dict.fromkeys([meno, *mena()]))}
    if (nove["id"], nove["mena"]) == _pamat() or meno == MENO and not ASISTENTKA.exists():
        return
    ASISTENTKA.parent.mkdir(parents=True, exist_ok=True)
    docasny = ASISTENTKA.with_name(f"{ASISTENTKA.name}.docasny-{os.getpid()}")
    docasny.write_text(json.dumps(nove, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(docasny, ASISTENTKA)


def nasa(zoznam: list) -> dict | None:
    """Naša asistentka medzi všetkými, ktoré Home Assistant má, aj keď medzitým dostala iné meno."""
    slovenske, id_ = [p for p in zoznam if p["language"] == "sk"], _pamat()[0]
    return next((p for p in slovenske if id_ and p["id"] == id_),
                next((p for m in mena() for p in slovenske if p["name"] == m), None))


async def uprav_asistentku(ha, je: dict, **zmena) -> None:
    udaje = {k: v for k, v in je.items() if k != "id" and (v is not None or k != "acknowledge_media_id")}
    await ha.zavolaj("assist_pipeline/pipeline/update", pipeline_id=je["id"], **{**udaje, **zmena})


async def hlas_odpovedi(ha, menit: bool, prirodzeny: bool) -> str | None:
    """Čím asistentka hovorí. Medzi hlasom domu a miestnym prepne podľa súhlasu, iný hlas si vybrala domácnosť a ten ostáva."""
    zoznam = (await ha.zavolaj("assist_pipeline/pipeline/list"))["pipelines"]
    je = nasa(zoznam) or {}
    ma = je.get("tts_engine")
    if ma not in (HLAS[3], HLAS_DOMU):
        return ma
    chcem, jazyk = await _stroj(ha, "tts", HLAS_DOMU) if prirodzeny else (None, None)
    if chcem is None:
        chcem, jazyk = await _stroj(ha, "tts", HLAS[3])
    if menit and chcem not in (None, ma):
        await uprav_asistentku(ha, je, tts_engine=chcem, tts_language=jazyk, tts_voice=None)
        return chcem
    return ma


async def asistent(ha, menit: bool, s_hlasom: bool, meno: str = MENO) -> dict:
    """Asistentka má meno z profilu, je predvolená a so zapnutým modulom hlas má prepis aj hlas."""
    if not MENO:
        raise ChybaHa("Prebieha výmena programu asistentky. Po dokončení skontrolujte krok 08-hlas.")

    async def nas():
        z = await ha.zavolaj("assist_pipeline/pipeline/list")
        return nasa(z["pipelines"]), z["preferred_pipeline"]
    prepis, prepis_jazyk = await _stroj(ha, "stt", PREPIS[3])
    hlas, hlas_jazyk = await _stroj(ha, "tts", HLAS[3])
    chcem = {"stt_engine": prepis, "stt_language": prepis_jazyk, "tts_engine": hlas, "tts_language": hlas_jazyk}
    je, predvoleny = await nas()
    if je is None and menit:
        zapamataj(None, meno)
        await ha.zavolaj("assist_pipeline/pipeline/create", name=meno, language="sk", conversation_engine=ROZHOVOR,
                         conversation_language="sk", tts_voice=None, wake_word_entity=None, wake_word_id=None, **chcem)
        je, predvoleny = await nas()
    if je and menit:
        zapamataj(je["id"], meno)
        if je["name"] != meno:
            await uprav_asistentku(ha, je, name=meno)
            je, predvoleny = await nas()
    if je and je.get("tts_engine") == HLAS_DOMU and not (await _stroj(ha, "tts", HLAS_DOMU))[0]:
        je = {**je, "tts_engine": None, "tts_language": None}      # integrácia ho nemá a asistentka by vôbec neodpovedala
    # Vyplní sa len to, čo je prázdne; lepší hlas alebo prepis, ktorý si domácnosť vybrala, ostáva.
    chyba = {k: v for k, v in chcem.items() if v and je and not je.get(k)}
    if chyba and menit:
        await uprav_asistentku(ha, je, **chyba)
        je, predvoleny = await nas()
        chyba = {k: v for k, v in chcem.items() if v and not je.get(k)}
    if je and predvoleny != je["id"] and menit:
        await ha.zavolaj("assist_pipeline/pipeline/set_preferred", pipeline_id=je["id"])
        je, predvoleny = await nas()
    ok = (bool(je) and je["name"] == meno and predvoleny == je["id"] and not chyba
          and not (s_hlasom and [k for k in chcem if not je.get(k)]))
    return zistenie("asistent", ok, f"Slovenská asistentka je predvolená, jej meno je {meno}." if ok
                    else f"Slovenská asistentka nie je celá nastavená alebo nie je predvolená. Jej meno má byť {meno}.", RADA)


async def skuska(ha) -> dict:
    """Otázka, ktorá nič nezapne ani nezmení."""
    o = await ha.zavolaj("conversation/process", text="koľko je hodín", language="sk", agent_id=ROZHOVOR)
    ok = ((o or {}).get("response") or {}).get("response_type") == "action_done"
    return zistenie("skuska", ok, "Slovenská otázka dostala odpoveď." if ok else "Slovenská otázka ostala bez odpovede.",
                    "Skontrolujte, či má Home Assistant v Nastavenia, Systém, Všeobecné slovenčinu.")


async def priprav(menit: bool, profil, token: str, spojenie=Ha) -> tuple[int, list]:
    try:
        async with spojenie(profil.adresa("ha"), {"token": token}) as ha:
            z = [await izby(ha, menit, profil.miestnosti),
                 *(await miestny_hlas(ha, menit) if profil.modul("hlas") else []),
                 await asistent(ha, menit, profil.modul("hlas"), profil.asistentka.meno), await skuska(ha)]
    except ChybaHa as e:
        return 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Spustite kontrolu kroku 04-ha.")]
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        return 3, [zistenie("spojenie", False, f"Home Assistant neodpovedá ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží, a zopakujte krok.")]
    return (0 if all(x["ok"] for x in z) else 1), z


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("over", "nastav"):
        print("Použitie: kardea_ha_povely.py over | nastav", file=sys.stderr)
        return 2
    try:
        profil = kardea_domacnost.nacitaj()
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    except (kardea_domacnost.ChybaProfilu, OSError) as e:
        kod, z = 3, [zistenie("profil", False, f"Chýba profil domácnosti alebo token ({type(e).__name__}).",
                              "Najprv dokončite kroky 04-ha a 06-domacnost.")]
    else:
        kod, z = asyncio.run(priprav(argv[0] == "nastav", profil, token))
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
