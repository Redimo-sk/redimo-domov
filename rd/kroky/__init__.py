"""Kroky inštalácie Redima Domov: objavovanie modulov, stav a spúšťanie."""
from __future__ import annotations

import importlib.util
import json
import os
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from rd.stroj import LenCitanie, Nasucho

STAV_SUBOR = "/var/lib/redimo-domov/instalacia.json"


@dataclass(frozen=True)
class Zistenie:
    ok: bool
    co: str                        # čo sa overilo, vetou pre človeka
    rada: str = ""                 # čo urobiť, keď ok je False


@dataclass
class Kontext:
    stroje: dict                   # "hostitel", "ha", "mozog", "agenti"
    nastavenie: dict               # voľby inštalácie (veľkosti, adresy, úložisko)
    profil: object | None          # profil domácnosti z rd/profil.py
    zapis: object                  # funkcia na priebežné hlásenie


class Krok:
    id: str = ""                   # "00-pripravenost"
    nazov: str = ""
    zavisi: tuple = ()
    clovek: str = ""               # čo musí urobiť človek, prázdne ak nič

    def over(self, k: Kontext) -> list[Zistenie]:
        """Len číta; krok je hotový, keď všetky zistenia sú ok."""
        raise NotImplementedError

    def sprav(self, k: Kontext) -> None:
        """Opakovateľná akcia kroku."""
        raise NotImplementedError


class ChybaKrokov(Exception):
    """Chybná definícia krokov: duplicitné id, neznáma závislosť alebo cyklus."""


class NesplneneZavislosti(Exception):
    """Krok čaká na iný krok, ktorý ešte nie je hotový."""


def _nacitaj_modul(cesta: Path):
    meno = f"rd_krok_{cesta.stem}_{abs(hash(str(cesta))) & 0xFFFFFF:x}"
    spec = importlib.util.spec_from_file_location(meno, cesta)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _skontroluj_cykly(kroky: dict) -> None:
    rozostup = {}

    def navstiv(kluc: str, retazec: list) -> None:
        rozostup[kluc] = "vo výpočte"
        for zav in kroky[kluc].zavisi:
            if rozostup.get(zav) == "vo výpočte":
                cyklus = " -> ".join(retazec + [kluc, zav])
                raise ChybaKrokov(f"Cyklus v závislostiach krokov: {cyklus}.")
            if rozostup.get(zav) is None:
                navstiv(zav, retazec + [kluc])
        rozostup[kluc] = "hotovo"

    for kluc in kroky:
        if rozostup.get(kluc) is None:
            navstiv(kluc, [])


def nacitaj_kroky(extra_cesta=None) -> dict:
    """Načíta všetky moduly k??_*.py z tohto balíka (a voliteľne z extra adresára).

    Vráti slovník id -> Krok. Duplicitné id, neznáma závislosť alebo cyklus
    sú chyba (ChybaKrokov).
    """
    adresare = [Path(__file__).parent]
    if extra_cesta:
        adresare.append(Path(extra_cesta))
    kroky: dict = {}
    for adresar in adresare:
        for subor in sorted(adresar.glob("k??_*.py")):
            krok = _nacitaj_modul(subor).KROK
            if krok.id in kroky:
                raise ChybaKrokov(
                    f"Id kroku '{krok.id}' je použité dvakrát (naposledy v {subor.name})."
                )
            kroky[krok.id] = krok
    for krok in kroky.values():
        for zav in krok.zavisi:
            if zav not in kroky:
                raise ChybaKrokov(
                    f"Krok '{krok.id}' závisí od neznámeho kroku '{zav}'."
                )
    _skontroluj_cykly(kroky)
    return kroky


def _vsetky_ok(zistenia: list) -> bool:
    """Bez jediného zistenia nie je dôkaz, a teda ani hotový krok."""
    return bool(zistenia) and all(z.ok for z in zistenia)


def _obal(kontext: Kontext, trieda) -> Kontext:
    stroje = {m: (trieda(s) if s is not None else None) for m, s in kontext.stroje.items()}
    return replace(kontext, stroje=stroje)


def over_krok(krok: Krok, kontext: Kontext) -> list:
    """Kontrola kroku na strojoch, na ktorých sa nedá nič zmeniť."""
    return krok.over(_obal(kontext, LenCitanie))


def _hotove(kroky: dict, kontext: Kontext):
    """Funkcia kluc -> True, keď je hotový krok aj všetko, od čoho závisí."""
    overene: dict = {}

    def hotovy(kluc: str) -> bool:
        if kluc not in overene:
            krok = kroky[kluc]
            overene[kluc] = all([hotovy(z) for z in krok.zavisi]) and _vsetky_ok(over_krok(krok, kontext))
        return overene[kluc]

    return hotovy


def stav(kontext: Kontext, extra_cesta=None) -> dict:
    """Pre každý krok vráti 'hotovy', 'nehotovy' alebo 'caka' (čaká na iný krok)."""
    kroky = nacitaj_kroky(extra_cesta)
    hotovy = _hotove(kroky, kontext)
    vysledok = {}
    for kluc in sorted(kroky):
        if hotovy(kluc):
            vysledok[kluc] = "hotovy"
        else:
            vysledok[kluc] = "nehotovy" if all(hotovy(z) for z in kroky[kluc].zavisi) else "caka"
    return vysledok


def zapis_stav(cesta: str, krok_id: str, zistenia: list) -> None:
    """Zapíše výsledok kontroly do stavového súboru atomicky (dočasný súbor + premenovanie)."""
    cesta = os.path.abspath(cesta)
    os.makedirs(os.path.dirname(cesta), exist_ok=True)
    data = {}
    if os.path.exists(cesta):
        with open(cesta, encoding="utf-8") as f:
            data = json.load(f)
    data[krok_id] = {
        "ok": _vsetky_ok(zistenia),
        "zistenia": [asdict(z) for z in zistenia],
        "cas": time.time(),
    }
    docasny = f"{cesta}.docasny-{os.getpid()}"
    with open(docasny, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(docasny, cesta)


def nasucho(kontext: Kontext) -> Kontext:
    """Kontext, v ktorom sa zmeny len zaznamenajú."""
    return _obal(kontext, Nasucho)


def sprav(krok_id: str, kontext: Kontext, extra_cesta=None, nanecisto=False) -> list:
    """Vykoná krok, znova ho overí a výsledok zapíše do stavového súboru.

    Krok s nesplnenou závislosťou odmietne (NesplneneZavislosti). S `nanecisto` nič
    nezmení, neoveruje ani nezapisuje a vráti zoznam zamýšľaných zmien.
    """
    kroky = nacitaj_kroky(extra_cesta)
    if krok_id not in kroky:
        raise ChybaKrokov(f"Neznámy krok '{krok_id}'. Známe: {', '.join(sorted(kroky))}.")
    krok = kroky[krok_id]
    hotovy = _hotove(kroky, kontext)
    for zav in krok.zavisi:
        if not hotovy(zav):
            raise NesplneneZavislosti(
                f"Krok '{krok_id}' čaká na krok '{zav}', ten ešte nie je hotový."
            )
    if nanecisto:
        skuska = nasucho(kontext)
        krok.sprav(skuska)
        return [{"stroj": m, **z} for m, s in skuska.stroje.items() if s is not None for z in s.zaznam]
    krok.sprav(kontext)
    zistenia = over_krok(krok, kontext)
    zapis_stav(kontext.nastavenie.get("stav_subor", STAV_SUBOR), krok_id, zistenia)
    return zistenia
