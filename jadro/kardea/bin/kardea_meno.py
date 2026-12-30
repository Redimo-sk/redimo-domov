#!/usr/bin/env python3
"""Meno asistentky: keď si ho má vybrať sama a keď ho domácnosť zmení hlasom.

  kardea_meno.py vrat-meno          pri návrate programov po snímke pripraví predošlý tvar mena aj v návrhu
  kardea_meno.py vyber <priečinok>  v návrhu profilu nahradí odpoveď „nech si vyberie sama“ menom, s účtom AI navrhne tri na výber
  kardea_meno.py zmen               meno, ktoré správca potvrdil v telefóne, zapíše do profilu a zmení ho všade; spúšťa ho
                                    redimo-domov-zariadenia.service

Žiadosť o zmenu prijme a dá potvrdiť integrácia redimo_domov (meno.py), tento program si ju od nej len vyzdvihne. Bez potvrdenej
žiadosti nemení nič. K účtu AI pri výbere nejde nič o domácnosti, len prosba o tri mená.

Výstup `zmen` je JSON zoznam {"id", "ok", "co", "rada"}, výstup `vyber` {"meno", "navrhy"}. Kód 0 = v poriadku, 1 = niečo sa
nepodarilo, 2 = chybné použitie, 3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
import http.client
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

BIN = Path(__file__).resolve().parent
sys.path.insert(0, str(BIN))
import kardea_domacnost as kd

ETC = Path("/etc/kardea")
STAV = Path("/var/lib/kardea/meno.json")             # koľkokrát sa už zmena nepodarila dokončiť
POKUSOV = 3
BRANA_CONFIG, BRANA = Path("/opt/kardea/litellm/config.yaml"), "http://127.0.0.1:4000"
MODEL, CAKAJ_AI, ODPOVED_NAJVIAC = "kardea-auto", 30, 64 * 1024
APLIKACIA = "redimo-domov-aplikacia.service"         # profil číta len pri štarte
BEH_APLIKACIE = Path("/run/redimo-app")
CAKAJ_APLIKACIU = 20                                 # sekúnd, Type=simple potvrdí štart skôr ako samotná aplikácia
# „Nech si vyberie sama“, „vyber si sama“. Bez diakritiky.
SAMA = re.compile(r"\bvyb(?:er|ra)\w*\b.*\bsam[aey]?\b|\bsam[aey]?\b.*\bvyb(?:er|ra)\w*")
# Rovnakú prosbu má integrácia (meno.py), zhodu stráži test.
PROSBA = ("Vyber si meno, ktorým sa chceš volať ako hlasová asistentka v slovenskej domácnosti. Navrhni tri rôzne krátke ženské "
          "mená, každé z jedného slova, ktoré sa po slovensky ľahko vyslovuje. Odpovedz len tromi menami oddelenými čiarkou.")
# Programy, ktoré meno rozniesť vedia, najdlhší čas a zistenia, podľa ktorých sa pozná, že sa to podarilo.
ROZNESU = (("kardea_ha_povely.py", 600, r"asistent|spojenie|profil"),
           ("kardea_ha_rozhovor.py", 600, r"rozhovor|asistentka|brana|zadanie|spojenie|profil"),
           ("kardea_moduly.py", 1200, r"subory|nacitanie|spojenie|moduly|vznik|profil"),
           ("kardea_ha_satelity.py", 300, r"satelit-.+-asistentka|spojenie|profil"))


# --- výber mena ----------------------------------------------------------------------------------------

def ma_ucet() -> bool:
    try:
        nastavenie = json.loads(BRANA_CONFIG.read_text(encoding="utf-8"))
        return any(m["model_name"] == MODEL and "mock_response" not in m["litellm_params"] for m in nastavenie["model_list"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def opytaj_ai() -> str:
    """Odpoveď účtu AI, prázdna, keď neodpovedal."""
    try:
        kluc = (ETC / "litellm_key").read_text(encoding="utf-8").strip()
        ziadost = urllib.request.Request(
            BRANA + "/v1/chat/completions",
            json.dumps({"model": MODEL, "messages": [{"role": "user", "content": PROSBA}], "max_tokens": 200}).encode(),
            {"Authorization": "Bearer " + kluc, "Content-Type": "application/json"})
        with urllib.request.urlopen(ziadost, timeout=CAKAJ_AI) as odpoved:
            dane = json.loads(odpoved.read(ODPOVED_NAJVIAC))
        return str(dane["choices"][0]["message"]["content"] or "")
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError):
        return ""


def vyber_do_navrhu(priecinok: Path) -> dict:
    """{"meno": čo si vybrala, "navrhy": z čoho má vybrať správca}. Obe prázdne, keď si meno zvolil človek."""
    subor = priecinok / "domacnost.json"
    dom = json.loads(subor.read_text(encoding="utf-8"))
    asistent = dom.get("asistent") if isinstance(dom, dict) else None
    if not isinstance(asistent, dict):
        return {"meno": "", "navrhy": []}
    meno = str(asistent.get("meno") or "")
    if not SAMA.search(kd.bez_diakritiky(meno)) and (meno or asistent.get("vybrala_sama") is not True):
        return {"meno": "", "navrhy": []}
    with tempfile.TemporaryDirectory() as d:             # ostatné chyby návrhu povie jeho kontrola, tu sú výnimka
        kopia = Path(d) / "profil"
        shutil.copytree(priecinok, kopia)
        (kopia / "domacnost.json").write_text(json.dumps({k: v for k, v in dom.items() if k != "asistent"}), encoding="utf-8")
        profil = kd.nacitaj(kopia)
    if ma_ucet():
        return {"meno": "", "navrhy": kd.mena_na_vyber(profil, opytaj_ai())[:3]}
    nove = "".join(kd.mena_na_vyber(profil)[:1])
    if nove:
        zapis(subor, _s_menom(subor, {"meno": nove, "vybrala_sama": True}))
    return {"meno": nove, "navrhy": []}


# --- profil ----------------------------------------------------------------------------------------------

def _s_menom(subor: Path, asistent: dict) -> str:
    """domacnost.json so zvoleným menom. Meno zo staršieho profilu zanikne, aby ostalo na jednom mieste."""
    dane = json.loads(subor.read_text(encoding="utf-8"))
    dane["asistent"] = asistent
    if isinstance(dane.get("asistentka"), dict):
        dane["asistentka"].pop("meno", None)
    return json.dumps(dane, ensure_ascii=False, indent=2) + "\n"


def zapis(ciel: Path, text: str) -> None:
    """Naraz a s právami, aké súbor mal: číta ho aj skupina kardea."""
    docasny = ciel.with_name(f".{ciel.name}.docasny-{os.getpid()}")
    docasny.write_text(text, encoding="utf-8", newline="\n")
    shutil.copymode(ciel, docasny)
    os.chown(docasny, ciel.stat().st_uid, ciel.stat().st_gid)
    os.replace(docasny, ciel)


def zapis_meno(profil, asistent: dict, kam: str) -> object:
    """Nový profil najprv na kópii skontroluje, doterajší odloží do domacnost-zalohy/<kam> a až potom ho zapíše."""
    cesta = Path(profil.cesta)
    text = _s_menom(cesta / "domacnost.json", asistent)
    with tempfile.TemporaryDirectory() as d:
        kopia = Path(d) / "profil"
        shutil.copytree(cesta, kopia)
        (kopia / "domacnost.json").write_text(text, encoding="utf-8", newline="\n")
        kd.nacitaj(kopia)                                # neplatný profil je výnimka a nič sa nezmenilo
    shutil.copytree(cesta, cesta.with_name(cesta.name + "-zalohy") / kam, dirs_exist_ok=True)
    zapis(cesta / "domacnost.json", text)
    return kd.nacitaj(cesta)


def zapis_do_navrhu(profil, asistent: dict) -> None:
    """Rozrobený návrh dostane to isté meno, inak by sa po jeho prijatí vrátilo. Ide aj vtedy, keď profil nové meno už má: zápis
    návrhu mohol prerušiť pád."""
    cesta = Path(profil.cesta)
    navrh = cesta.with_name(cesta.name + "-navrh") / "domacnost.json"
    if navrh.is_file() and (text := _s_menom(navrh, asistent)) != navrh.read_text(encoding="utf-8"):
        zapis(navrh, text)


# --- zmena, ktorú potvrdil správca -----------------------------------------------------------------------

def _spusti(prikaz: list, cas: int) -> tuple[int, str]:
    """(návratový kód, výstup); -1, keď sa príkaz nedal spustiť alebo neskončil včas."""
    try:
        vysledok = subprocess.run(prikaz, stdin=subprocess.DEVNULL, capture_output=True, timeout=cas)
        return vysledok.returncode, vysledok.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return -1, ""


def _jednotka(spusti) -> dict:
    kod, text = spusti(["systemctl", "show", "--all", "--property=LoadState,ActiveState,InvocationID", APLIKACIA], 5)
    if kod:
        return {}
    return {k: v for riadok in text.splitlines() if "=" in riadok for k, v in [riadok.split("=", 1)]}


def _nacitane(meno: str, pred: str, spusti) -> bool:
    stav = _jednotka(spusti)
    beh = stav.get("InvocationID", "")
    if (stav.get("LoadState") != "loaded" or stav.get("ActiveState") != "active"
            or not re.fullmatch("[0-9a-f]{32}", beh) or beh == pred):
        return False
    try:
        znak = (BEH_APLIKACIE / kd.doklad_mena(beh, meno)).lstat()
    except OSError:
        return False
    return stat.S_ISREG(znak.st_mode) and znak.st_size == 0 and stav == _jednotka(spusti)


def _aplikacia(meno: str, spusti) -> tuple[bool, str]:
    stav = _jednotka(spusti)
    if stav.get("LoadState") == "not-found":
        return True, ""                              # inštalácia sa ešte nedostala ku kroku 15
    pred = stav.get("InvocationID", "")
    if stav.get("LoadState") != "loaded" or not pred and stav.get("ActiveState") not in ("inactive", "failed"):
        return False, pred
    if spusti(["systemctl", "restart", APLIKACIA], 120)[0]:
        return False, pred                           # ani kód 5 po zistení jednotky nie je úspech
    koniec = time.monotonic() + CAKAJ_APLIKACIU
    while not _nacitane(meno, pred, spusti):
        if time.monotonic() >= koniec:
            return False, pred
        time.sleep(0.5)
    return True, pred


def roznes(meno: str, spusti=_spusti) -> list:
    """Meno dostane asistentka, rozhovor, vety modulov, hlasové jednotky aj aplikácia. Vráti, čo sa nepodarilo."""
    zle = []
    for program, cas, treba in ROZNESU:
        try:
            kod, text = spusti([sys.executable, "-I", str(BIN / program), "nastav"], cas)
            vysledok = json.loads(text)
            if not isinstance(vysledok, list):
                raise ValueError
            chyby = [x for x in vysledok if not x["ok"] and re.fullmatch(treba, x["id"])]
            if kod and not chyby:
                raise ValueError
            zle += chyby
        except (ValueError, KeyError, TypeError):
            zle.append({"id": program, "ok": False, "co": f"Program {program} neskončil.", "rada": "Spustite krok 08-hlas."})
    ok, pred = _aplikacia(meno, spusti)
    if not ok:
        zle.append({"id": "aplikacia", "ok": False, "co": "Aplikácia nepotvrdila načítanie nového mena.",
                    "rada": "Spustite krok 15-aplikacia.", "pred": pred})
    return zle


def _stav(stav: Path, ziada: dict) -> dict:
    try:
        dane = json.loads(stav.read_text(encoding="utf-8"))
        if dane["meno"] == ziada["meno"] and dane.get("id", ziada["id"]) == ziada["id"]:
            return dane
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"id": ziada["id"], "meno": ziada["meno"], "pokusy": 0}


def zapis_stav(stav: Path, postup: dict) -> None:
    docasny = stav.with_suffix(".novy")
    docasny.write_text(json.dumps(postup, ensure_ascii=False), encoding="utf-8")
    os.replace(docasny, stav)


async def zmen(profil, token: str, spojenie, zistenie, rozniest=roznes, stav: Path = STAV,
               teraz=time.localtime) -> tuple[int, list]:
    async def oznam(ok: bool, veta: str, **dalsie) -> None:
        async with spojenie(profil.adresa("ha"), {"token": token}) as ha:
            await ha.zavolaj("redimo_domov/meno_hotovo", zmena=ziada["id"], ok=ok, veta=veta, **dalsie)

    async with spojenie(profil.adresa("ha"), {"token": token}) as ha:
        ziada = (await ha.zavolaj("redimo_domov/meno"))["zmena"]
    if not ziada:
        return 0, [zistenie("meno", True, "Zmena mena asistentky nečaká.")]
    asistent = {"meno": ziada["meno"], "vybrala_sama": ziada["vybrala_sama"]}
    postup = _stav(stav, ziada)
    sedi = (profil.asistentka.meno, profil.asistentka.vybrala_sama) == (asistent["meno"], asistent["vybrala_sama"])
    chyba = kd.chyba_mena_v_dome(profil, asistent["meno"])
    if "pred" in postup:
        # Po poslednom pokuse ostáva len pasívna kontrola. Žiadosť nesmie prepísať novšiu voľbu ani upravený návrh.
        if not sedi or chyba:
            return 1, [zistenie("meno", False, "Profil sa počas čakania na aplikáciu zmenil.",
                                "Skontrolujte voľbu mena v profile domácnosti aj v čakajúcej žiadosti.")]
        if not await asyncio.to_thread(_nacitane, asistent["meno"], postup["pred"], _spusti):
            return 1, [zistenie("aplikacia", False, "Aplikácia ešte nepotvrdila nové meno.", "Spustite krok 15-aplikacia.")]
        zle = [zistenie("meno", False, "Iné časti domu nepotvrdili nové meno.")] if postup["ine"] else []
    else:
        if chyba:
            await oznam(False, f"Meno ostáva, aké bolo. {chyba}")
            return 1, [zistenie("meno", False, f"Zvolené meno sa nedá použiť. {chyba}", "Zvoľte iné meno.")]
        if not sedi:
            profil = zapis_meno(profil, asistent, time.strftime("%Y%m%d-%H%M%S", teraz()))
        zapis_do_navrhu(profil, asistent)
        postup["pokusy"] += 1
        zle = await asyncio.to_thread(rozniest, asistent["meno"])
        chyba_app = next((z for z in zle if z["id"] == "aplikacia"), None)
        if chyba_app and postup["pokusy"] >= POKUSOV:
            postup.update(pred=chyba_app.pop("pred", ""), ine=len(zle) > 1)
        if zle:
            zapis_stav(stav, postup)
            if "pred" in postup:
                await oznam(False, "Aplikácia ešte nepotvrdila nové meno. Požiadajte agenta o krok 15-aplikacia. "
                            "Dovtedy zostáva zmena otvorená.", caka=True)
                return 1, zle
            if postup["pokusy"] < POKUSOV:
                return 1, zle                            # časovač to skúsi znova
    await oznam(not zle, "" if not zle else "Nové meno je zapísané, niektoré miesta ho však ešte nemajú. Povedzte agentovi, nech "
                "spustí kroky 08-hlas a 09-moduly.")
    stav.unlink(missing_ok=True)
    return (1 if zle else 0), [*zle, zistenie("meno", not zle, f"Nové meno asistentky platí: {asistent['meno']}." if not zle else
                                              f"Meno {asistent['meno']} je v profile, ale nie všade sa ho podarilo zmeniť.",
                                              "Spustite kroky 08-hlas a 09-moduly.")]


def _zmen() -> int:
    from kardea_ha_priprava import ChybaHa, Ha, zistenie
    if not all((BIN / program).is_file() for program, _, _ in ROZNESU):      # inštalácia je ešte len pri kroku 08-hlas
        return 0
    try:
        kod, z = asyncio.run(zmen(kd.nacitaj(), (ETC / "ha_token").read_text(encoding="utf-8").strip(), Ha, zistenie))
    except (kd.ChybaProfilu, OSError) as e:
        kod, z = 3, [zistenie("profil", False, f"Meno asistentky sa nedá zmeniť ({type(e).__name__}).",
                              "Skontrolujte profil domácnosti a spojenie s Home Assistantom: bin/domov over.")]
    except ChybaHa as e:
        kod, z = 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Spustite krok 08-hlas.")]
    except Exception as e:                    # výpadok spojenia; do výpisu ide len druh chyby
        kod, z = 3, [zistenie("spojenie", False, f"Home Assistant neodpovedá ({type(e).__name__}).",
                              "Skontrolujte, či stroj ha beží.")]
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


def vrat_meno(etc: Path) -> None:
    """Pre verzie do 2026.12.7. Spúšťa iba návrat so snímkou, na stroji mozog."""
    zmeny = []
    for nazov in ("domacnost", "domacnost-navrh"):
        priecinok = etc / nazov
        subor = priecinok / "domacnost.json"
        if priecinok.is_symlink() or subor.is_symlink():
            raise ValueError("Odkaz namiesto profilu.")
        try:
            povodne = subor.read_bytes()
        except FileNotFoundError:
            continue
        dane = json.loads(povodne)
        if not isinstance(dane, dict):
            raise ValueError("Neplatný profil.")
        if "asistent" not in dane:
            continue
        volba = dane.pop("asistent")
        hlas = dane.get("asistentka")
        if not isinstance(volba, dict) or not isinstance(hlas, dict) or kd.chyba_tvaru_mena(volba.get("meno")):
            raise ValueError("Neplatné meno v profile alebo návrhu.")
        hlas["meno"] = volba["meno"]
        zmeny.append((subor, povodne, json.dumps(dane, ensure_ascii=False, indent=2) + "\n"))
    if not zmeny:
        return
    zalohy = etc / "domacnost-zalohy"
    if zalohy.is_symlink():
        raise ValueError("Odkaz namiesto záloh.")
    zalohy.mkdir(mode=0o700, exist_ok=True)
    ciel = Path(tempfile.mkdtemp(prefix="navrat-mena-", dir=zalohy))
    for subor, povodne, _ in zmeny:
        zaloha = ciel / subor.parent.name
        zaloha.mkdir(mode=0o700)
        (zaloha / subor.name).write_bytes(povodne)
    for subor, povodne, text in zmeny:
        if subor.read_bytes() != povodne:
            raise ValueError("Profil sa počas návratu zmenil.")
        zapis(subor, text)


def main(argv: list) -> int:
    if argv == ["vrat-meno"]:
        try:
            vrat_meno(ETC)
            return 0
        except (OSError, ValueError):
            print("Profil alebo jeho návrh sa nedá pripraviť pre staršiu verziu.", file=sys.stderr)
            return 1
    if argv == ["zmen"]:
        return _zmen()
    if len(argv) != 2 or argv[0] != "vyber":
        print("Použitie: kardea_meno.py vyber <priečinok návrhu> | zmen | vrat-meno", file=sys.stderr)
        return 2
    try:
        print(json.dumps(vyber_do_navrhu(Path(argv[1])), ensure_ascii=False))
        return 0
    except (OSError, ValueError) as e:                   # ChybaProfilu je tiež ValueError; celú ju vypíše kontrola návrhu
        print(f"Meno sa zatiaľ nedá vybrať ({type(e).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
