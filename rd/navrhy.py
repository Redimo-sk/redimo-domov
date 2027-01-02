"""Návrhy agenta domácnosti z pohľadu človeka: bin/domov navrhy, ukaz, schval, zamietni a vrat <číslo>.

O obsah sa stará program kardea_navrhy.py na stroji mozog. Tu je postup okolo neho: človek vidí, čo sa zmení, súhlasí, návrh sa
zlúči do Gitu domácnosti a nasadí krokom 09-moduly. Keď po nasadení pribudne problém, ktorý predtým nebol, všetko sa vráti samo.
"""
from __future__ import annotations

import contextlib
import json
import re
import time
from datetime import datetime

from rd import balik
from rd import kroky as K
from rd.kroky.k02_mozog import REPO
from rd.kroky.k04_ha import rozbor_zisteni
from rd.kroky.k09_moduly import PROGRAM as MODULY
from rd.stroj import ChybaPrikazu

KAM = "/opt/kardea/navrhy"
PROGRAM = f"{KAM}/kardea_navrhy.py"
NEPRIPRAVENE = ("Pracovisko agenta ešte nie je pripravené. Zapnite ho: bin/domov modul zapni agenti, potom bin/domov sprav "
                "09-moduly a bin/domov sprav 10-agenti.")
POKUSY, PAUZA = 4, 30        # po načítaní modulov sa hlasové jednotky a zariadenia ozvú až o chvíľu
NEDOKONCENE = "Nasadenie návrhu č. {0} sa nedokončilo. Vráťte ho: bin/domov vrat {0}."


def subory_programu() -> dict:
    """Meno na stroji -> súbor vo vydaní."""
    bin_, siet = REPO / "jadro" / "kardea" / "bin", REPO / "jadro" / "siet"
    return {**balik.subory_programu(),
            **{m: bin_ / m for m in ("kardea_navrhy.py", "kardea_git.py", "kardea_odovzdavka.py", "kardea_podklady.py",
                                     "kardea_limity.py")},
            **{f"siet/{m}": siet / m for m in ("git_domu.py", "ponuka.py", "zapis.py")}}


def program(k, *argumenty, vstup: str | None = None) -> tuple[int, dict]:
    """(kód, odpoveď programu); vety pre človeka sú v poli `vety`."""
    s = k.stroje.get("mozog")
    if s is None or s.spusti(["test", "-f", PROGRAM], over=False, cita=True).kod != 0:
        return 1, {"vety": [NEPRIPRAVENE]}
    out = s.spusti(["python3", "-I", PROGRAM, *map(str, argumenty)], vstup=vstup, cas=600, over=False)
    try:
        v = json.loads(out.text)
        if not isinstance(v, dict):
            raise ValueError
        return out.kod, v
    except ValueError:
        return out.kod or 1, {"vety": ["Program návrhov na stroji mozog neodpovedal. Spustite bin/domov over 10-agenti."]}


def _miestny(cas: str) -> str:
    c = datetime.fromisoformat(cas).astimezone()
    return f"{c.day}. {c.month}. {c.year} {c:%H:%M}"


def slovami(n: dict) -> str:
    casti = [f"Návrh č. {n['cislo']} z {_miestny(n['cas'])}, {STAV_SLOVOM.get(n['stav'], n['stav'])}.",
             _kto_pise(n), "", "Čo sa zmení:", *n["popis"]]
    if n["pozor"]:
        casti += ["", "Na toto si dajte pozor, a keď tomu nerozumiete, spýtajte sa agenta:", *(f"  {p}" for p in n["pozor"])]
    return "\n".join(casti)


def _kto_pise(n: dict) -> str:
    if h := n.get("hostitel"):
        return (f"Prišiel z vetvy {h['vetva']} od hostiteľa {h['zrkadlo']}, zápis {h['zapis'][:12]}. Schválite presne tento.\n"
                f"Autor píše: {n['sprava']}")
    return f"Agent píše: {n['sprava']}"


def rozdiel(n: dict) -> str:
    return "Rozdiel súborov:\n" + n["rozdiel"].rstrip()


STAV_SLOVOM = {"caka": "čaká na vaše rozhodnutie", "nahradeny": "nahradil ho novší", "zamietnuty": "zamietli ste ho",
               "nasadzuje": "nasadenie sa nedokončilo", "schvaleny": "schválený a nasadený",
               "neuspesny": "nasadenie neprešlo a vrátil sa sám", "vrateny": "vrátený"}


def zoznam(navrhy: list) -> str:
    vety = [f"č. {n['cislo']:<4}{_miestny(n['cas'])}  {STAV_SLOVOM.get(n['stav'], n['stav'])}: {n['sprava'][:90]}"
            for n in navrhy]
    vety += [NEDOKONCENE.format(n["cislo"]) for n in navrhy if n["stav"] == "nasadzuje"]
    if any(n["stav"] == "caka" for n in navrhy):
        vety.append("Pozrite si návrh: bin/domov ukaz <číslo>. Potom bin/domov schval <číslo> alebo bin/domov zamietni <číslo>.")
    return "\n".join(vety) or "Agent zatiaľ nič nenavrhol."


def _bez_cisel(text: str) -> str:
    """Ten istý problém má čísla zakaždým iné."""
    return re.sub(r"\d+", "#", text)


def _problemy(krok, k) -> dict:
    """Čo dnes na moduloch nie je v poriadku."""
    try:
        zistenia = K.over_krok(krok, k)
    except (ChybaPrikazu, OSError) as e:
        zistenia = [K.Zistenie(False, f"Kontrola modulov zlyhala: {e}")]
    return {_bez_cisel(z.co): f"{z.co} {z.rada}".strip() for z in zistenia if not z.ok}


def _nasad(krok, k, pred: dict) -> list:
    """Nasadí moduly a vráti nové problémy. Čo nešlo už predtým, napríklad odpojená hlasová jednotka, návrh nezdrží."""
    hlasi = {}
    try:
        krok.sprav(k)
    except (ChybaPrikazu, OSError) as e:       # či je nasadené, povie kontrola; krok hlási aj to, čo s návrhom nesúvisí
        k.zapis(f"Krok 09-moduly hlási: {e}")
        # Prečo Home Assistant súbor neprijal, povie len nasadenie. Kontrola po ňom už vidí iba to, že súbor chýba.
        hlasi = {_bez_cisel(z.co): z.co for z in getattr(e, "zistenia", ())}
    for pokus in range(POKUSY):
        if pokus:
            time.sleep(PAUZA)
        nove = {problem: veta for problem, veta in _problemy(krok, k).items() if problem not in pred}
        if not nove:
            return []
    return [*(co for problem, co in hlasi.items() if problem not in pred and problem not in nove), *nove.values()]


def _nedostupne(k) -> list:
    """Bez Home Assistanta sa nasadenie nedá overiť, vtedy sa ani nezačne. Kód 3 dáva program modulov."""
    out = k.stroje["mozog"].spusti([MODULY, "over"], cas=300, over=False, cita=True)
    return [f"{z.co} {z.rada}".strip() for z in rozbor_zisteni(out.text) if not z.ok] if out.kod == 3 else []


def schval(k, krok, cislo: int, potvrd, zamok=contextlib.nullcontext) -> tuple[int, list]:
    """`potvrd(text)` ukáže návrh človeku a vráti, či súhlasí. Schváli sa presne to, čo videl. `zamok` platí až po jeho slove:
    kým sa rozhoduje, smie bežať aktualizácia."""
    kod, n = program(k, "ukaz", cislo)
    if kod:
        return 1, n["vety"]
    if n["stav"] != "caka":
        return 1, [f"Návrh č. {cislo}: {STAV_SLOVOM.get(n['stav'], n['stav'])}. Schváliť sa už nedá."]
    if not potvrd(f"{rozdiel(n)}\n\n{slovami(n)}"):          # slová sú posledné, aby ich mal človek pri otázke pred očami
        return 1, ["Nič sa nezmenilo, návrh čaká ďalej."]
    with zamok():
        return _len_do_gitu(k, cislo, n["odtlacok"]) if _len_program(n) else _nasad_schvaleny(k, krok, cislo, n["odtlacok"])


def _len_program(n: dict) -> bool:
    """Zmena programu od hostiteľa sa v dome nenasadzuje, ostáva len v Gite domu."""
    return bool(n.get("hostitel")) and not n["zmeny"] and not any(n["profil"].values())


def _len_do_gitu(k, cislo: int, odtlacok: str) -> tuple[int, list]:
    kod, v = program(k, "pripoj", cislo, odtlacok)
    kod, v = (kod, v) if kod else program(k, "potvrd", cislo)
    if kod:
        return 1, v["vety"]
    _povedz_gitu(k, cislo)
    return 0, [f"Návrh č. {cislo} je v Gite domu, v dome sa nič nezmenilo. Ostatným domácnostiam ho pripraví bin/domov git ponukni "
               "program."]


def _nasad_schvaleny(k, krok, cislo: int, odtlacok: str) -> tuple[int, list]:
    if zle := _nedostupne(k):
        return 1, ["Návrh sa teraz nedá nasadiť, čaká ďalej:", *(f"  {z}" for z in zle)]
    k.zapis("Kontrolujem, či je dom v poriadku, a nasadzujem. Trvá to niekoľko minút.")
    pred = _problemy(krok, k)
    kod, v = program(k, "pripoj", cislo, odtlacok)
    if kod:
        return 1, v["vety"]
    zle = _nasad(krok, k, pred)
    if not zle:
        kod, v = program(k, "potvrd", cislo)
        _povedz_gitu(k, cislo)
        return (1, v["vety"]) if kod else (0, [
            f"Návrh č. {cislo} je nasadený. Vyskúšajte ho. Vrátite ho príkazom bin/domov vrat {cislo}.",
            "Keď je želanie splnené, odškrtnite ho v Home Assistante v zozname Želania pre agenta."])
    k.zapis("Po nasadení niečo nie je v poriadku, vraciam dom do stavu pred návrhom.")
    vety = ["Návrh sa nepodarilo nasadiť:", *(f"  {z}" for z in zle)]
    kod, v = program(k, "vrat", cislo, vstup="\n".join(zle))
    if kod:
        return 1, [*vety, "Vrátiť sa ho nepodarilo:", *v["vety"], NEDOKONCENE.format(cislo)]
    return 1, [*vety, *_dokonci_navrat(krok, k, pred, cislo)]


def _povedz_gitu(k, cislo: int) -> None:
    """Zmena od hostiteľa sa po rozhodnutí premietne aj do Gitu domu."""
    from rd import git                    # stojí na tomto module
    git.po_rozhodnuti(k, cislo)


def _odstav_zahlteny(k, cislo: int) -> None:
    """Šablóna z návrhu vie Home Assistant zahltiť tak, že neprijme ani návrat, a po každom štarte znova. Preto naštartuje bez
    súborov, ktoré návrh menil. Návrat ich potom zapíše také, aké boli pred ním."""
    n = next((n for n in program(k, "zoznam")[1].get("navrhy", []) if n["cislo"] == cislo), None)
    moduly = sorted({*(f"doplnok_{c.partition('/')[0]}" for _, c in n["zmeny"]), *n["profil"]["moduly"]}) if n else []
    if moduly:
        k.zapis("Home Assistant neodpovedá. Štartujem ho bez tejto zmeny, trvá to niekoľko minút.")
        k.stroje["mozog"].spusti([MODULY, "odstav", *moduly], cas=1500, over=False)


def _dokonci_navrat(krok, k, pred: dict, cislo: int) -> list:
    if _nedostupne(k):
        _odstav_zahlteny(k, cislo)
    if ostalo := _nasad(krok, k, pred):
        return ["Súbory sú späť, ale moduly ešte nie sú v poriadku. Spustite bin/domov sprav 09-moduly:",
                *(f"  {z}" for z in ostalo)]
    return ["Dom je v stave, v akom bol pred návrhom."]


def vrat(k, krok, cislo: int) -> tuple[int, list]:
    n = next((n for n in program(k, "zoznam")[1].get("navrhy", []) if n["cislo"] == cislo), None)
    if n and n["stav"] == "schvaleny" and _len_program(n):
        kod, v = program(k, "vrat", cislo)
        _povedz_gitu(k, cislo)
        return kod, v["vety"]
    pred = {} if _nedostupne(k) else _problemy(krok, k)      # nedostupný Home Assistant nie je stav, do ktorého sa treba vrátiť
    kod, v = program(k, "vrat", cislo)
    if kod:
        return 1, v["vety"]
    k.zapis("Vraciam moduly do stavu pred návrhom. Trvá to niekoľko minút.")
    vety = _dokonci_navrat(krok, k, pred, cislo)
    _povedz_gitu(k, cislo)
    return (0 if len(vety) == 1 else 1), [*v["vety"], *vety]


def zamietni(k, cislo: int, dovod: str) -> tuple[int, list]:
    kod, v = program(k, "zamietni", cislo, vstup=dovod)
    return kod, v["vety"]
