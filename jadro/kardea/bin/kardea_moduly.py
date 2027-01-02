#!/usr/bin/env python3
"""Moduly domácnosti v Home Assistante: overenie, vyplnenie z profilu a nasadenie.

  kardea_moduly.py zoznam   moduly, čo robia a či sú zapnuté; Home Assistant nepotrebuje
  kardea_moduly.py over     nič nemení, povie, čo ešte chýba
  kardea_moduly.py nastav   nasadí zapnuté moduly a vypnuté odstráni; dá sa opakovať
  kardea_moduly.py doplnok <id>   kópia modulu na úpravu v doplnky/<id>/; existujúcu neprepíše
  kardea_moduly.py sablony | zvuk   časť cudzieho modulu; spúšťa to kardea_vetva.py v oddelenom procese
  kardea_moduly.py odstav   pri návrate z vetvy, ktorá zahltila Home Assistant: naštartuje ho bez jej súborov
  kardea_moduly.py odstav <id>…   to isté po návrhu agenta, bez súborov týchto modulov, a počká, kým Home Assistant beží

Nad modulom hlavnej verzie smie ležať jeho úprava v domácnosti a nad ňou modul zo zapnutej vetvy (kardea_vetva.py), platí
najvyšší. Chybný nič nezastaví, platí za neho ten pod ním. Úpravu, vetvu aj doplnok od agenta mohol napísať niekto cudzí, preto
ich šablóny a program úpravy na zvuk bežia v oddelenom procese. Nastavenie, aké mali moduly pred vetvou, si program odloží skôr,
než niečo zmení, a po návrate na hlavnú verziu ho vráti.

Čo je modul, opisuje docs/MODULY.md. Vlastné moduly domácnosti (doplnky) číta z /opt/kardea/doplnky a volajú sa
doplnok_<meno>. Chybný doplnok ostane, ako bol, a moduly jadra nezastaví. Balík poistiek teploty je súčasť jadra a
nasadzuje sa vždy. Hodnotu, ktorú nastavil človek, a skript, ktorý z ponuky hlasu stiahol, program nevráti späť.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = niečo chýba, 3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

import jinja2
import jinja2.sandbox
import yaml
from markupsafe import Markup

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_brana_config
import kardea_domacnost
import kardea_doplnok
import kardea_vetva
from kardea_ha_poistky import BALIK_SKRIPTOV, podla_nazvu, zoznam_skriptov
from kardea_ha_poistky import MODULY as STAV
from kardea_ha_povely import HLAS, HLAS_DOMU, _stroj, hlas_odpovedi, nasa
from kardea_ha_priprava import CLOVEK, ETC, ChybaHa, Ha, zistenie
from kardea_ha_subory import MENO_ZVUKU, ODMIETOL, ZVUK_NAJVIAC, ZVUKY, Miesto, chyba_zvuku
# Cestu k triedeniu a sviatkom pripravil kardea_ha_poistky vyššie.
from sviatky import PEVNE, velkonocna_nedela
from triedenie import (SKRYT_UDALOST, DAR, NUDZA, OSOBNE, TIESEN, CINNOSTI, DOMENY, NEVIDNO, OHREV, SPOLOCNE_VETVE, Dom, _akcie, _norm, _texty, odtlacok, povolene_skripty,
                       volane_skripty)

# V repozitári sú moduly v jadro/moduly, na stroji mozog v /opt/kardea/moduly.
_TU = Path(__file__).resolve()
UPRAV = "bin/domov navrh-profilu --uprav"
JADRO = next((p for p in _TU.parents[1:3] if (p / "moduly").is_dir()), _TU.parents[1])
MODULY = JADRO / "moduly"
DOPLNKY = JADRO / "doplnky"                   # vlastný Git domácnosti, vydanie sa ho nikdy nedotkne
SABLONY = JADRO / "homeassistant" / "balicky"
MAKRA = JADRO / "homeassistant" / "sablony"

POISTKY = "redimo_domov_poistky.yaml"
BDENIE = "redimo_domov_bdenie.yaml"           # je niekto hore? spoločný stav pre všetky moduly
MAKRA_SUBOR = "redimo_domov.jinja"
MENINY = "rano_vecer/meniny.tpl"              # kalendár menín, ktorý smie čítať aj iný modul
PREDPONA = "redimo_domov_"
DOPLNOK = "doplnok_"                          # začiatok id vlastného modulu domácnosti
ZAKLAD = "hlas"                               # spoločný základ: jeho veci nemajú v mene id modulu
IZBA = "{miestnost}"
# Slovo „kamery“ v názve patrí citlivému zariadeniu a hlasu sa neponúkne. Skript modulu, ktorý odpovedá len vetou, sa preto smie
# volať podľa toho, čo povie: kto bol vonku.
INE_MENO = {"kamery": "vonku"}
ASISTENT = "conversation"
DNES = "redimo_domov/dnes"                    # príkaz integrácie: z čoho sa skladá súhrn dňa pre rozhovor
HLAS_WS = "redimo_domov/hlas"                 # príkaz integrácie: z ktorých prirodzených hlasov sa smie vyberať
RADA = "Spustite krok 09-moduly."
RADA_VYDANIE = "Stiahnite vydanie Redimo Domov znova."
RADA_VETVA = f"Ak to nevyrieši profil domácnosti ({UPRAV}), vráťte sa na hlavnú verziu: bin/domov vetva hlavna."
CAKANIE, PAUZA = 30, 1                        # po načítaní sa pomocníci objavia o chvíľu
NABEH, PAUZA_NABEHU = 900, 5                  # sekundy, za ktoré má po štarte bežať, a ako často sa pýtať
VYROBA = 60                                   # sekundy, za ktoré musí program vyrobiť zvuk
MIESTO_TOKENU = "TOKEN_PAMATE_DOPLNI_ZAKLAD"  # čo namiesto tokenu dostane šablóna v oddelenom procese

# Časti balíka: pomenované kľúčom, zoznam s id alebo unique_id a zoznamy vnorené o úroveň nižšie.
KLUCOVE = {"input_boolean", "input_button", "input_datetime", "input_number", "input_select", "input_text", "counter",
           "timer", "schedule", "script", "rest_command"}
ZOZNAMOVE = {"automation", "scene", "sensor", "binary_sensor", "media_player", "light", "switch"}
VNORENE = {"template", "mqtt"}
BEZ_ENTITY = {"rest_command"}                 # služba bez entity, medzi stavmi sa neukáže
UPRATUJE = {*KLUCOVE, "automation", "template"} - BEZ_ENTITY
# Úprava z iného domu, ktorú nepotvrdil správca, má vedľa seba značku s odtlačkom (rd/aktualizacia.py). Od hlavnej verzie sa smie
# líšiť len v týchto súboroch a v balíku len v číslach a časoch pod týmito kľúčmi. Rovnaké pozná siet/spolupraca.py, zhodu stráži
# test. Čo dom povie alebo napíše, medzi nimi nie je: to vždy potvrdí správca.
Z_DOMU = ".{}.z-domu"
INE_SUBORY = {"balicek.yaml.tpl", "NAVOD.md", kardea_domacnost.POPIS_DOPLNKU}
INE_HODNOTY = {"delay", "timeout", "for", "at", "hours", "minutes", "seconds", "milliseconds", "delay_on", "delay_off",
               "transition", "brightness", "brightness_pct", "color_temp_kelvin"}
# Pomocník, ktorý sa dá prednastaviť: služba, pole, druh hodnoty a stav, kým ho nikto nenastavil.
PREDVOLBY = {
    "input_boolean": ("", "", bool), "input_number": ("set_value", "value", (int, float)),
    "input_datetime": ("set_datetime", "time", str), "input_select": ("select_option", "option", str),
    "input_text": ("set_value", "value", str),
}
RE_CAS = re.compile(r"([01]\d|2[0-3]):[0-5]\d:[0-5]\d")
RE_ROLA = re.compile(r"[a-z_]+(\.([a-z0-9_]|\{miestnost\})+)+")


class ChybaModulu(Exception):
    """Modul alebo balík sa nedá použiť; text je pre človeka."""


class ChybaDoplnku(ChybaModulu):
    """Chyba v tom, čo nie je z hlavnej verzie: vlastný modul, úprava alebo modul z vetvy. Vyradí len to, ostatné idú ďalej."""

    def __init__(self, id_: str, text: str):
        self.id = id_                         # v texte môže byť kúsok cudzieho súboru a nové vydanie ho neopraví
        super().__init__(kardea_vetva.cisty(text.replace(RADA_VYDANIE, ""), 2000).strip(" .") + ".")


def _chyba_v(modul: Modul, text: str) -> ChybaModulu:
    return ChybaDoplnku(modul.id, text) if modul.mimo_vydania else ChybaModulu(text)


@dataclass(frozen=True)
class Rola:
    rola: str
    domena: tuple
    povinna: bool
    viac: bool
    otazka: str
    nove: Mapping = field(default_factory=dict)      # doména -> typy, ktoré sa do roly zapíšu samy, keď pribudnú


@dataclass(frozen=True)
class Modul:
    id: str
    nazov: str
    popis: str
    zavisi: tuple
    roly: tuple
    nastavenia: tuple                         # dvojice entita, predvolená hodnota
    pre_ai: tuple
    zvuky: tuple                              # dvojice súbor, program
    cesta: Path
    programy: Path                            # programy modulu sú vždy z hlavnej verzie, doplnok má vlastné
    chyba: str = ""                           # len mimo vydania: prečo sa nedá použiť
    nizsi: Modul | None = None                # úprava a modul z vetvy: modul o vrstvu nižšie, ktorý platí, keď sa použiť nedajú
    vyradene: tuple = ()                      # za čo tento modul zaskočil: dvojice "uprava" alebo "vetva" a dôvod
    pozastavit: tuple = ()
    len_novy: frozenset = frozenset()         # voľby, ktoré sa samy nastavia len tam, kde modul ešte nebežal

    @property
    def z_vetvy(self) -> bool:
        return self.programy != self.cesta

    @property
    def uprava(self) -> bool:
        return self.nizsi is not None and not self.z_vetvy

    @property
    def vrstvy(self) -> list:
        """Modul a pod ním všetko, čo za neho môže zaskočiť."""
        return [self, *(self.nizsi.vrstvy if self.nizsi else ())]

    @property
    def mimo_vydania(self) -> bool:
        """Nie je z hlavnej verzie, jeho chyba preto nesmie zastaviť ostatné moduly."""
        return self.id.startswith(DOPLNOK) or self.nizsi is not None or self.z_vetvy


@dataclass(frozen=True)
class Hlas:
    """Hlas asistentky a miestny náhradný hlas, None znamená, že ho domácnosť nemá. Ponuka sú prirodzené hlasy na výber;
    prizvuk, keď žiaden z nich nie je slovenský; rozhovor je účet AI, bez neho na všetko odpovedajú len vety modulov."""
    entita: str | None = None
    jazyk: str | None = None
    volby: Mapping | None = None
    miestny: str | None = HLAS[3]
    miestny_jazyk: str | None = "sk_SK"
    ponuka: tuple = ()
    prizvuk: bool = False
    rozhovor: bool = True


# --- modul.json --------------------------------------------------------------------------------

def _ziadaj(podmienka, subor: str, co: str) -> None:
    if not podmienka:
        raise ChybaModulu(f"{subor}: {co}. Opravte ho podľa docs/MODULY.md.")


def _polia(dane, polia: dict, subor: str, kde: str) -> None:
    """Presne tieto polia a druhy; neznáme aj chýbajúce pole je chyba."""
    _ziadaj(isinstance(dane, dict), subor, f"{kde} má byť objekt")
    navyse, chyba = sorted(set(dane) - set(polia)), sorted(set(polia) - set(dane))
    _ziadaj(not navyse, subor, f"{kde} má neznáme pole {', '.join(navyse)}")
    _ziadaj(not chyba, subor, f"{kde} nemá povinné pole {', '.join(chyba)}")
    for pole, druh in polia.items():
        _ziadaj(isinstance(dane[pole], druh) and dane[pole] != "", subor, f"{kde} má zlú hodnotu poľa {pole}")


def _rola(r, subor: str) -> Rola:
    if isinstance(r, dict):
        r.setdefault("nove", {})              # nepovinné
    _polia(r, {"rola": str, "domena": (str, list), "povinna": bool, "viac": bool, "otazka": str, "nove": dict}, subor, "rola")
    domena = tuple([r["domena"]] if isinstance(r["domena"], str) else r["domena"])
    _ziadaj(domena and all(isinstance(d, str) and re.fullmatch(r"[a-z_]+", d) for d in domena), subor,
            f"rola {r['rola']} má zlú doménu")
    _ziadaj(RE_ROLA.fullmatch(r["rola"]), subor, f"rola {r['rola']} má zlé meno")
    _ziadaj(not (r["povinna"] and IZBA in r["rola"]), subor, f"rola {r['rola']} pre každú miestnosť nemôže byť povinná")
    _ziadaj(all(d in domena and isinstance(t, list) and all(isinstance(x, str) for x in t) for d, t in r["nove"].items()), subor,
            f"rola {r['rola']} má zlé pole nove, majú v ňom byť jej domény a pri každej zoznam typov")
    return Rola(r["rola"], domena, r["povinna"], r["viac"], r["otazka"], r["nove"])


def _nastavenie(n, modul: str, subor: str) -> tuple:
    if isinstance(n, dict):
        n.setdefault("len_novy_dom", False)
    _polia(n, {"entita": str, "predvolene": object, "len_novy_dom": bool}, subor, "nastavenie")
    entita, hodnota = n["entita"], n["predvolene"]
    domena, _, meno = entita.partition(".")
    _ziadaj(domena in PREDVOLBY, subor, f"nastavenie {entita} nie je pomocník")
    _ziadaj(patri(modul, meno), subor, f"nastavenie {entita} nepatrí modulu")
    druh = PREDVOLBY[domena][2]
    ok = hodnota is None or (isinstance(hodnota, druh) and (druh is bool or not isinstance(hodnota, bool)))
    if ok and domena == "input_datetime" and hodnota is not None:
        ok = RE_CAS.fullmatch(hodnota)
    _ziadaj(ok, subor, f"nastavenie {entita} má zlú predvolenú hodnotu")
    _ziadaj(not n["len_novy_dom"] or domena in ("input_boolean", "input_select"), subor,
            f"len_novy_dom smie mať len prepínač alebo výber z možností, nie {entita}")
    return entita, hodnota


def _zvuk(z, cesta: Path, subor: str) -> tuple:
    _polia(z, {"subor": str, "program": str}, subor, "zvuk")
    _ziadaj(MENO_ZVUKU.fullmatch(z["subor"]), subor,
            f"zvuk {z['subor']} má zlé meno, smie mať len malé písmená, číslice, _ a - a príponu .wav")
    program = cesta / z["program"]
    _ziadaj(re.fullmatch(r"[A-Za-z0-9_-]+\.py", z["program"]) and program.is_file() and not program.is_symlink(), subor,
            f"program {z['program']} pre zvuk {z['subor']} nie je v priečinku modulu")
    return z["subor"], z["program"]


def nacitaj_modul(cesta: Path, programy: Path | None = None, *, id_: str | None = None) -> Modul:
    """Modul jadra aj vetvy má id ako priečinok; doplnok má id doplnok_<priečinok>, to odovzdá volajúci."""
    programy = programy or cesta
    subor = f"{cesta.name}/modul.json"
    try:
        dane = json.loads((cesta / "modul.json").read_text(encoding="utf-8"),
                          object_pairs_hook=kardea_domacnost._bez_opakovania)
    except (OSError, ValueError) as e:
        raise ChybaModulu(f"{subor} sa nedá prečítať ({type(e).__name__}). {RADA_VYDANIE}") from None
    if isinstance(dane, dict):
        dane.setdefault("zvuky", [])
        dane.setdefault("pozastavit", [])
    _polia(dane, {"id": str, "nazov": str, "popis": str, "zavisi": list, "roly": list, "nastavenia": list, "pre_ai": list,
                  "zvuky": list, "pozastavit": list}, subor, "modul")
    _ziadaj(not dane["pozastavit"] or (dane["id"] == "svetla" and dane["pozastavit"] == ["svetla_pohyb"]),
            subor, "nepovolené pozastavenie automatizácie")
    # Meno doplnku smie mať len doplnok, vydanie ani vetva si ho privlastniť nesmú.
    znamy = kardea_domacnost.je_modul(dane["id"]) if id_ else dane["id"] in kardea_domacnost.ZNAME_MODULY
    _ziadaj(dane["id"] == (id_ or cesta.name) and znamy, subor, "id nie je známy modul alebo nesedí s priečinkom")
    _ziadaj(all(z in kardea_domacnost.ZNAME_MODULY and z != dane["id"] for z in dane["zavisi"]), subor,
            "závisí od neznámeho modulu")
    for skript in dane["pre_ai"]:
        domena, _, meno = str(skript).partition(".")
        _ziadaj(domena == "script" and patri(dane["id"], meno), subor, f"{skript} v pre_ai nie je skript modulu")
    roly = tuple(_rola(r, subor) for r in dane["roly"])
    nastavenia = tuple(_nastavenie(n, dane["id"], subor) for n in dane["nastavenia"])
    zvuky = tuple(_zvuk(z, programy, subor) for z in dane["zvuky"])
    for mena in ([r.rola for r in roly], [e for e, _ in nastavenia], dane["pre_ai"], [s for s, _ in zvuky]):
        _ziadaj(len(mena) == len(set(mena)), subor, "niečo je uvedené dvakrát")
    _ziadaj(all(t.isprintable() for t in _texty(dane)), subor, "v texte je riadiaci znak")      # texty idú aj do terminálu
    return Modul(dane["id"], dane["nazov"], dane["popis"], tuple(dane["zavisi"]), roly, nastavenia,
                 tuple(dane["pre_ai"]), zvuky, cesta, programy,
                 pozastavit=tuple(dane["pozastavit"]),
                 len_novy=frozenset(n["entita"] for n in dane["nastavenia"] if n["len_novy_dom"]))


def _skus(cesta: Path, programy: Path | None = None, id_: str | None = None) -> Modul | str:
    """Modul mimo vydania, alebo veta, prečo sa nedá použiť."""
    try:
        return nacitaj_modul(cesta, programy, id_=id_)
    except ChybaModulu as e:
        return str(ChybaDoplnku(cesta.name, str(e)))
    except Exception as e:                    # pole zlého druhu hlboko v súbore
        return f"Súbor {cesta.name}/modul.json má zlý tvar ({type(e).__name__})."


def _prazdny(id_: str, cesta: Path, chyba: str) -> Modul:
    """Modul s chybou sa nestratí: ostane v zozname aj s dôvodom, aby sa to človek dozvedel."""
    return Modul(id_, id_, "", (), (), (), (), (), cesta, cesta, chyba)


def _vrstva(id_: str, nizsi: Modul | None, cesta: Path, programy: Path, chyba: str = "") -> Modul:
    """Úprava alebo modul z vetvy. Chybný nesie dôvod a nižšiu vrstvu za neho dosadí bez_chybnych, jeho názvu sa už neverí."""
    modul = chyba or _skus(cesta, programy)
    if isinstance(modul, Modul):
        return replace(modul, nizsi=nizsi)
    return replace(nizsi or _prazdny(id_, cesta, modul), cesta=cesta, programy=programy, nizsi=nizsi, chyba=modul)


def _s_upravou(hlavny: Modul, cesta: Path) -> Modul:
    """Úprava modulu v domácnosti platí, kým vydanie nezmení modul, z ktorého vznikla."""
    zaklad = kardea_domacnost.zaklad_upravy(cesta)
    if zaklad is None or zaklad and zaklad != kardea_domacnost.odtlacok_modulu(kardea_domacnost.subory_modulu(hlavny.cesta)):
        return hlavny
    chyba = "" if zaklad else f"Súbor {cesta.name}/{kardea_domacnost.POPIS_DOPLNKU} sa nedá prečítať."
    return _vrstva(hlavny.id, hlavny, cesta, cesta, chyba)


def zaloz_upravu(id_: str, koren: Path = JADRO) -> Path:
    """Kópia modulu z vydania, ktorú smie agent domácnosti meniť."""
    zdroj, ciel = koren / MODULY.name / id_, koren / DOPLNKY.name / id_
    if id_ not in kardea_domacnost.ZNAME_MODULY or not zdroj.is_dir():
        raise ChybaModulu(f"Modul {id_} vydanie nemá. Mená ukáže kardea_moduly.py zoznam.")
    if ciel.exists():
        raise ChybaModulu(f"{ciel} už existuje a ostáva, ako je. Upravte ho, alebo ho najprv presuňte inam.")
    subory = kardea_domacnost.subory_modulu(zdroj)
    ciel.mkdir(parents=True)
    for meno, obsah in subory.items():
        (ciel / meno).write_bytes(obsah)
    meta = {"zaklad": kardea_domacnost.odtlacok_modulu(subory), "treba": []}
    (ciel / kardea_domacnost.POPIS_DOPLNKU).write_text(json.dumps(meta) + "\n", encoding="utf-8")
    for c in (ciel, *ciel.iterdir()):         # číta ich aj oddelený proces bez práv
        c.chmod(0o755 if c.is_dir() else 0o644)
    return ciel


def _cudzie_zvuky(modul: Modul, ine: dict) -> str:
    """Prečo modul mimo vydania nemôže mať svoje zvuky. Prázdne, keď ich nemá nikto iný."""
    zvuky = {s for m in ine.values() if m.id != modul.id for v in m.vrstvy for s, _ in v.zvuky} & {s for s, _ in modul.zvuky}
    return f"Zvuk {', '.join(sorted(zvuky))} už má iný modul. Premenujte ho." if zvuky else ""


def nacitaj_moduly(priecinok: Path = MODULY) -> dict:
    """Čo platí pre každý modul: hlavná verzia, nad ňou úprava domácnosti a nad ňou zapnutá vetva (docs/MODULY.md). Modul,
    ktorý vetva vynechala, tu nie je."""
    hlavne = [nacitaj_modul(c) for c in sorted(priecinok.iterdir()) if c.is_dir()]
    zvuky = [s for m in hlavne for s, _ in m.zvuky]
    if dvakrat := sorted({s for s in zvuky if zvuky.count(s) > 1}):       # vypnutý modul by zmazal zvuk zapnutého
        raise ChybaModulu(f"Zvuk {', '.join(dvakrat)} má viac modulov. {RADA_VYDANIE}")
    moduly = {m.id: _s_upravou(m, priecinok.with_name(DOPLNKY.name) / m.id) for m in hlavne}
    try:
        vetva = kardea_vetva.zapnuta() or {"moduly": ()}
    except kardea_vetva.ChybaVetvy as e:
        raise ChybaModulu(str(e)) from None
    for id_ in vetva["moduly"]:
        nizsi = moduly.pop(id_, None)
        if (cesta := kardea_vetva.subory() / "moduly" / id_).is_dir():
            moduly[id_] = _vrstva(id_, nizsi, cesta, priecinok / id_)
    return dict(sorted(moduly.items()))


JE_UPRAVA = ("Podľa poľa zaklad v doplnok.json je to úprava modulu jadra. Tá sa nezapína, platí sama a len v priečinku s menom "
             "svojho modulu. Vlastný modul toto pole nemá.")


def _nacitaj_doplnok(id_: str, cesta: Path, ine: dict) -> Modul:
    modul = JE_UPRAVA if kardea_domacnost.zaklad_upravy(cesta) else _skus(cesta, id_=id_)
    if isinstance(modul, str):
        return _prazdny(id_, cesta, modul)
    kratsi = next((i for i in ine if i.startswith(DOPLNOK) and id_.startswith(i + "_")), None)
    if kratsi:                                # mená vecí v Home Assistante by sa nedali rozlíšiť
        return _prazdny(id_, cesta, f"Meno sa začína menom doplnku {kratsi[len(DOPLNOK):]}. Premenujte ho.")
    if chyba := _cudzie_zvuky(modul, ine):
        return _prazdny(id_, cesta, chyba)
    return modul


def spiace_upravy(moduly: dict, priecinok: Path, vetva: dict | None) -> dict:
    """Úpravy, ktoré teraz neplatia: id -> prečo. `moduly` sú tie, čo sa naozaj nasadia; o chybnej povie zistenia_planu."""
    von = {}
    for id_ in kardea_domacnost.ZNAME_MODULY:
        modul = moduly.get(id_)
        if kardea_domacnost.zaklad_upravy(priecinok / id_) is None or modul and (
                modul.uprava or "uprava" in dict(modul.vyradene)):
            continue
        von[id_] = (f"Úprava modulu {id_} počká, kým je zapnutá vetva, ktorá ho mení." if vetva and id_ in vetva["moduly"] else
                    f"Úprava modulu {id_} sa nepoužíva, vydanie ho medzitým zmenilo. Presuňte ju inam, kardea_moduly.py doplnok "
                    f"{id_} pripraví novú kópiu a zmeny do nej preneste.")
    return von


def pridaj_doplnky(profil, jadro: dict, priecinok: Path = DOPLNKY) -> tuple[dict, dict]:
    """K modulom jadra pridá vlastné moduly domácnosti. Vráti aj vynechané: meno -> prečo sa nepoužijú. Úpravy modulov jadra
    už použilo nacitaj_moduly."""
    moduly, vynechane = dict(jadro), {}
    for cesta in sorted(priecinok.iterdir()) if priecinok.is_dir() else ():
        meno, id_ = cesta.name, DOPLNOK + cesta.name
        if meno.startswith(".") or not (cesta / "modul.json").is_file():
            continue                          # .git a doplnok bez modulu
        if not kardea_domacnost.RE_DOPLNOK.fullmatch(id_):
            vynechane[_cista(meno)] = (f"Doplnok {_cista(meno)} má zlé meno, nepoužije sa. Povolené sú 2 až 24 znakov "
                                       "a-z, 0-9 a _.")
        elif meno in kardea_domacnost.ZNAME_MODULY and kardea_domacnost.zaklad_upravy(cesta) is not None:
            continue                          # úprava modulu jadra
        elif meno in kardea_domacnost.ZNAME_MODULY:
            zapni = f" Zapnete ho: bin/domov modul zapni {meno}." if meno in jadro and not profil.modul(meno) else ""
            vynechane[meno] = (f"Meno {meno} má aj modul jadra, preto platí ten a doplnok sa nepoužije.{zapni}"
                               " Ak chcete aj doplnok, premenujte ho.")
        else:
            moduly[id_] = _nacitaj_doplnok(id_, cesta, moduly)
    for id_ in profil.moduly:
        meno = id_[len(DOPLNOK):]
        if id_.startswith(DOPLNOK) and profil.modul(id_) and id_ not in moduly and meno not in vynechane:
            cesta = priecinok / meno
            chyba = JE_UPRAVA if kardea_domacnost.zaklad_upravy(cesta) else f"Chýba súbor {cesta}/modul.json."
            moduly[id_] = _prazdny(id_, cesta, chyba)
    return moduly, vynechane


# --- čo sa z profilu nasadí --------------------------------------------------------------------

def patri(modul: str, meno: str) -> bool:
    """Patrí meno modulu? Spoločný základ má všetky mená, ktoré nezačínajú id iného modulu ani doplnku."""
    if any(meno == PREDPONA + m or meno.startswith(PREDPONA + m + "_") for m in {modul, INE_MENO.get(modul, modul)}):
        return True
    return modul == ZAKLAD and meno.startswith(PREDPONA) and not meno.startswith(PREDPONA + DOPLNOK) and not any(
        patri(m, meno) for m in kardea_domacnost.ZNAME_MODULY if m != ZAKLAD)


def roly_modulu(modul: Modul, profil) -> list:
    """Dvojice rola a jej meno v profile. Rola s {miestnost} platí pre každú miestnosť zvlášť."""
    return [(r, r.rola.replace(IZBA, m)) for r in modul.roly
            for m in ([x.id for x in profil.miestnosti] if IZBA in r.rola else [""])]


def otazky(modul: Modul, profil) -> list:
    """Čo treba doplniť alebo opraviť v roly.json, aby sa modul dal zapnúť. Chybný doplnok povie svoju chybu."""
    if modul.chyba:
        return [modul.chyba]
    z = []
    for r, meno in roly_modulu(modul, profil):
        entity = profil.roly_zoznam(meno)
        if not entity and r.povinna:
            z.append(f"{r.otazka} (roly.json, {meno})")
        elif any(e.partition(".")[0] not in r.domena for e in entity):
            z.append(f"Rola {meno} má byť {' alebo '.join(r.domena)}.")
        elif len(entity) > 1 and not r.viac:
            z.append(f"Rola {meno} má mať len jedno zariadenie.")
    return z


@dataclass(frozen=True)
class Plan:
    """Nasadiť, nechať tak (niečo jej treba doplniť) a odstrániť."""
    nasadit: tuple
    caka: Mapping                             # id -> otázky pre človeka
    chyba: Mapping                            # id -> moduly, ktoré treba najprv zapnúť


def rozvrh(profil, moduly: dict) -> Plan:
    zapnute = [m for m in moduly.values() if profil.modul(m.id)]
    chyba: dict = {}
    while True:                               # vypnutý základ vyradí aj moduly, ktoré sú na ňom postavené cez iný
        bezia = {m.id for m in zapnute} - set(chyba)
        nove = {m.id: [z for z in m.zavisi if z not in bezia] for m in zapnute if m.id in bezia}
        nove = {k: v for k, v in nove.items() if v}
        if not nove:
            break
        chyba.update(nove)
    caka = {m.id: otazky(m, profil) for m in zapnute if m.id not in chyba}
    caka = {k: v for k, v in caka.items() if v}
    while nove := {m.id: ["Čaká na modul " + ", ".join(moduly[z].nazov for z in m.zavisi if z in caka) + "."]
                   for m in zapnute if m.id not in {*caka, *chyba} and set(m.zavisi) & set(caka)}:
        caka.update(nove)
    return Plan(tuple(m.id for m in zapnute if m.id not in {*caka, *chyba}), caka, chyba)


def zistenia_planu(plan: Plan, profil, moduly: dict) -> list:
    z = [zistenie("modul-" + i, True, f"Modul {moduly[i].nazov} má všetko, čo potrebuje"
                  f"{' a platí jeho úprava v domácnosti' if moduly[i].uprava else ''}.") for i in plan.nasadit]
    for m in (m for m in moduly.values() if profil.modul(m.id)):          # vypnutý modul nikoho neobťažuje
        for druh, chyba in m.vyradene:
            if druh == "vetva":               # pri zapínaní vetvy vidí človek len túto vetu, dôvod preto musí byť v nej
                plati = "jeho úprava v domácnosti" if m.uprava else "modul hlavnej verzie"
                z.append(zistenie("vetva-" + m.id, False, f"Modul {m.nazov} z vetvy sa nedá použiť, platí {plati}. {chyba}",
                                  RADA_VETVA))
            else:
                z.append(zistenie("uprava-" + m.id, False, f"Úprava modulu {m.nazov} sa nedá použiť, platí modul hlavnej verzie.",
                                  f"{chyba} Opravte ju v {DOPLNKY / m.id} a zopakujte krok 09-moduly, alebo priečinok presuňte "
                                  "inam."))
    z += [zistenie("modul-" + i, False, f"Modulu {moduly[i].nazov} niečo chýba, zatiaľ ostáva, ako bol.",
                   " ".join(co) + f" Odpoveď patrí do profilu ({UPRAV}), potom zopakujte krok 09-moduly.", CLOVEK)
          for i, co in plan.caka.items() if not moduly[i].chyba]
    z += [zistenie("vetva-" + i, False, f"Modul {i} z vetvy sa nedá použiť a hlavná verzia ho nemá. {moduly[i].chyba}",
                   RADA_VETVA) if moduly[i].z_vetvy else
          zistenie("modul-" + i, False, f"Doplnok {i[len(DOPLNOK):]} sa nedá použiť, zatiaľ ostáva, ako bol.",
                   f"{moduly[i].chyba} Opravte ho a zopakujte krok 09-moduly, alebo ho vypnite: "
                   f"bin/domov modul vypni {i}.") for i in plan.caka if moduly[i].chyba]
    z += [zistenie("modul-" + i, False, f"Modul {moduly[i].nazov} potrebuje modul {', '.join(co)}, ten je vypnutý.",
                   f"Zapnite ho: bin/domov modul zapni {co[0]}. Alebo vypnite {i}.") for i, co in plan.chyba.items()]
    ine = [m for m in kardea_domacnost.ZNAME_MODULY if profil.modul(m) and m not in moduly]
    if ine:
        z.append(zistenie("bez-balika", True, f"V Home Assistante nič nepotrebujú: {', '.join(ine)}."))
    return z


# --- šablóny -----------------------------------------------------------------------------------

def _cista(x):
    """Hodnota bez znakov, ktoré by Home Assistant vykonal ako šablónu, a bez riadiacich znakov."""
    if isinstance(x, str):
        return " ".join("".join(" " if c in "{}" or unicodedata.category(c)[0] == "C" else c for c in x).split())
    if isinstance(x, Mapping):
        return {_cista(k): _cista(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_cista(v) for v in x]
    if x is None or isinstance(x, (bool, int, float)):
        return x
    raise jinja2.TemplateRuntimeError(f"filter y nepozná hodnotu druhu {type(x).__name__}")


def _y(x) -> Markup:
    """Zápis, ktorý rovnako prečíta YAML aj šablóna Home Assistanta."""
    if isinstance(x, jinja2.Undefined):
        str(x)                                # StrictUndefined povie, ktoré meno chýba
    return Markup(json.dumps(_cista(x), ensure_ascii=False))


def slova(text: str) -> str:
    """Text z profilu, ktorý sa dá vložiť do vety; zátvorky a interpunkcia by vo vete mali iný význam."""
    return " ".join(re.sub(r"[^\w\s-]", " ", _cista(text)).split())


def zhoda(text: str) -> str:
    """Podľa čoho Home Assistant porovnáva mená: „Predný záhon“ a „predny-zahon“ sú preňho to isté."""
    return "_".join(re.findall(r"[a-z0-9]+", _norm(text)))


def pady(meno: str) -> dict:
    """Ako sa ohýba oslovenie: koho („zobuď Janu, Petra“) a všetky tvary, ktoré dom pozná. Pri mene na -er a -el je možné
    „Petra“ aj „Olivera“, preto pozná oba. Čo ohnúť nevie, ostane v základnom tvare."""
    m = slova(meno).strip().lower()
    if m.endswith("a"):
        koho, ine = [m[:-1] + "u"], [m[:-1] + x for x in ("y", "e", "i", "ou")]
    elif not m or m[-1] in "eéiíuúyý":
        koho, ine = [m], []
    else:
        kmene = [m[:-1]] if m.endswith("o") else [m[:-2] + m[-1], m] if len(m) > 4 and m[-2] == "e" else [m]
        koho, ine = [k + "a" for k in kmene], [k + x for k in kmene for x in ("ovi", "om")]
    return {"koho": koho, "tvary": list(dict.fromkeys([*koho, m, *ine]))}


def kod(id_: str) -> str:
    """Krátka značka miestnosti alebo osoby pre pomocníka, ktorý udrží len 255 znakov. Nemení sa, kým sa nezmení id."""
    return hashlib.sha256(id_.encode()).hexdigest()[:5]


def _len_bezpecne(x):
    """Do šablóny sa bez filtra y dostane len číslo, id alebo entita."""
    if hasattr(x, "__html__"):
        return x
    text = str(x)
    if x is None or not re.fullmatch(r"[A-Za-z0-9_.-]*", text):
        raise jinja2.TemplateRuntimeError("text z profilu musí ísť cez filter y")
    return Markup(text)


def _spolocna_sablona(meno: str) -> str | None:
    return (MODULY / meno).read_text(encoding="utf-8") if meno == MENINY else None


def _prostredie(priecinok: Path) -> jinja2.Environment:
    # Úprava aj vetva mohli prísť z iného domu, šablóna sa preto nesmie dostať k samotnému programu.
    # Zdieľa sa len kalendár menín, aby ho modul otazky nemusel mať druhý raz.
    zdroje = jinja2.ChoiceLoader([jinja2.FileSystemLoader(str(priecinok)), jinja2.FunctionLoader(_spolocna_sablona)])
    p = jinja2.sandbox.SandboxedEnvironment(
        loader=zdroje, undefined=jinja2.StrictUndefined, autoescape=True,
        finalize=_len_bezpecne, trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True,
        variable_start_string="[[", variable_end_string="]]", block_start_string="[%", block_end_string="%]",
        comment_start_string="[#", comment_end_string="#]")
    p.filters.update(y=_y, slova=slova, kod=kod, pady=pady, zhoda=zhoda)
    return p


class _Yaml(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    """Opakovaný kľúč by YAML potichu prepísal posledným, tu je to chyba. Čítačka v jazyku C je ako u Home Assistanta, s čítačkou
    v Pythone by kontrola modulov trvala aj desať sekúnd."""

    def construct_mapping(self, node, deep=False):
        kluce = [self.construct_object(k, deep=True) for k, _ in node.value if k.tag != "tag:yaml.org,2002:merge"]
        opakovane = {str(k) for k in kluce if kluce.count(k) > 1}
        if opakovane:
            raise yaml.constructor.ConstructorError(None, None, f"opakovaný kľúč {', '.join(sorted(opakovane))}",
                                                    node.start_mark)
        return super().construct_mapping(node, deep)


def vypln_text(nazov: str, hodnoty: dict, priecinok: Path) -> str:
    try:
        return _prostredie(priecinok).get_template(nazov).render(**hodnoty)
    except jinja2.TemplateError as e:
        raise ChybaModulu(f"{priecinok.name}/{nazov} sa nedá pripraviť ({type(e).__name__}: {e}). {RADA_VYDANIE}") from None


def nacitaj_yaml(text: str, nazov: str) -> dict:
    try:
        obsah = yaml.load(text, _Yaml)        # noqa: S506 - potomok SafeLoader
    except yaml.YAMLError as e:
        raise ChybaModulu(f"{nazov} sa nedá pripraviť ({type(e).__name__}: {e}). {RADA_VYDANIE}") from None
    if not isinstance(obsah, dict) or not obsah or not all(obsah.values()):
        raise ChybaModulu(f"{nazov} je prázdny alebo neúplný. {RADA_VYDANIE}")
    return obsah


def poistky(profil, sablony: Path = SABLONY) -> str:
    """Balík poistiek: cieľová teplota izbového kúrenia v hraniciach z profilu a ochrana pred zamrznutím."""
    najmenej, najviac = profil.teplota_hranice()
    strop_od, strop_do = kardea_domacnost.IZBOVY_STROP
    mrazu = kardea_domacnost.TEPLOTA_MRAZU
    text = vypln_text(POISTKY + ".tpl", {
        "najmenej": najmenej, "najviac": najviac, "strop_od": strop_od, "strop_do": strop_do,
        "mraz": profil.mraz, "teplota_mrazu": mrazu, "ciel_mrazu": max(mrazu, najmenej),
        "kotly": list(profil.roly_zoznam("kurenie.kotol")), "ohrev": OHREV.pattern}, sablony)
    nacitaj_yaml(text, POISTKY)
    return text


def bdenie(profil, sablony: Path = SABLONY) -> str:
    """Balík, ktorý vie, či je v dome niekto hore. Potrebuje ho každý modul, ktorý niečo zhasína, stišuje alebo uberá."""
    text = vypln_text(BDENIE + ".tpl", {"profil": profil}, sablony)
    nacitaj_yaml(text, BDENIE)
    return text


def token_pamate() -> str:
    """Token, ktorým sa modul pamat hlási službe na stroji mozog. Prázdny, kým ho nevytvoril krok 07-pamat."""
    try:
        return (ETC / "pamat_token").read_text(encoding="utf-8").partition("=")[2].strip()
    except OSError:
        return ""


# Sviatky pre šablóny, aby Home Assistant nič nerátal: deň v roku a od roku 2026 počet dní od 22. marca po Veľkonočnú nedeľu.
SVIATKY = {f"{mesiac:02}-{den:02}": nazov for (mesiac, den), nazov in PEVNE.items()}
VELKA_NOC = [(velkonocna_nedela(rok) - date(rok, 3, 22)).days for rok in range(2026, 2100)]


def hodnoty(profil, modul: Modul, nasadene, hlas: Hlas) -> dict:
    """Mená, ktoré pozná šablóna modulu. Rolu, ktorú modul nemá v modul.json, by sa domácnosti nikto neopýtal."""
    znama = {meno for _, meno in roly_modulu(modul, profil)}

    def roly(meno: str) -> list:
        if meno not in znama:
            raise jinja2.TemplateRuntimeError(f"rola {meno} nie je v modul.json")
        return list(profil.roly_zoznam(meno))

    def zapnuty(meno: str) -> bool:
        if meno not in kardea_domacnost.ZNAME_MODULY:
            raise jinja2.TemplateRuntimeError(f"neznámy modul {meno}")
        return meno in nasadene

    ochrana = {}
    if modul.id == "agenti":
        from kardea_pamat import HESLO, RODNE, CISLO_KARTY, NAHODNE
        ochrana = {"ochrana": Markup(json.dumps("|".join(r.pattern for r in (HESLO, RODNE, CISLO_KARTY)))),
                   "nahodne": Markup(json.dumps(NAHODNE.pattern))}
    return {**ochrana, "profil": profil, "roly": roly, "rola": lambda meno: (roly(meno) or [None])[0], "modul": zapnuty, "hlas": hlas,
            "pozastavit": modul.pozastavit, "skryt_udalost": SKRYT_UDALOST, "suhlas": profil.suhlas, "tiesen": TIESEN, "nudza": NUDZA, "dar": DAR, "osobne": OSOBNE,
            **({"token_pamate": token_pamate()} if modul.id == "pamat" else {}),
            **({"sviatky": SVIATKY, "velka_noc": VELKA_NOC, "povod": povod()} if modul.id == ZAKLAD else {})}      # pre spoločné makrá


def povod() -> dict:
    """Pevná odpoveď na „kto ťa vytvoril“ z jadro/povod.json. Profil domácnosti ani meno asistentky ju nemenia. Program sa
    načíta až tu: kontrola doplnku v /opt/kardea/balik ho nepotrebuje."""
    import kardea_povod
    try:
        return kardea_povod.odpovede()
    except kardea_povod.ChybaPovodu as e:
        raise ChybaModulu(str(e)) from None


# --- balík -------------------------------------------------------------------------------------

def _polozky(domena: str, cast) -> list:
    """Mená a názvy všetkého, čo časť balíka vytvorí."""
    if domena in KLUCOVE and isinstance(cast, dict):
        return [(meno, (v or {}).get("alias") or (v or {}).get("name")) for meno, v in cast.items()]
    if domena in ZOZNAMOVE and isinstance(cast, list):
        return [(v.get("id") or v.get("unique_id"), v.get("alias") or v.get("name")) for v in cast]
    if domena in VNORENE:
        bloky = cast if isinstance(cast, list) else [cast]
        if any("unique_id" in blok for blok in bloky):
            raise ChybaModulu(f"{domena}: unique_id patrí entite, nie celej časti")
        return [p for blok in bloky for druh, v in blok.items()
                if druh not in ("triggers", "conditions", "actions", "variables")
                for p in _polozky("sensor", v if isinstance(v, list) else [v])]
    raise ChybaModulu(f"časť balíka {domena} modul nemôže použiť")


def _zamery(modul: str) -> re.Pattern:
    return re.compile("RedimoDomov" + "".join(c.capitalize() for c in modul.split("_")) + r"[A-Z]\w*")


# Mená služieb, ktoré skript pre AI nesmie zavolať, ani keď si službu vyberá premennou.
CITLIVE_SLUZBY = re.compile(
    r"(?<![\w.])(?:lock\.(?:lock|unlock|open)|(?:cover|valve)\.(?:toggle|(?:open|close|stop|toggle|set)_(?:cover|valve)\w*)"
    r"|alarm_control_panel\.alarm_\w+|(?:siren|water_heater)\.(?:turn_on|turn_off|toggle|set_\w+)|automation\.(?:trigger|toggle|turn_on|turn_off))(?![\w.])")


# Jediný príkaz mimo Home Assistanta, ktorý smie skript pre AI spustiť: pamäť domácnosti na stroji mozog.
PAMAT = "rest_command.redimo_domov_pamat"


def _over_pre_ai(skript: str, skripty: dict) -> None:
    """Skript pre AI ani nič, čo spúšťa, nesmie siahnuť na nič citlivé. Strážca mu potom podľa odtlačku verí."""
    for eid, obsah in volane_skripty(skript, skripty).items():
        for akcia in _akcie((obsah or {}).get("sequence")):
            sluzba = str(akcia.get("action") or akcia.get("service") or akcia.get("domain") or "")
            domena = sluzba.partition(".")[0]
            if sluzba != PAMAT and domena in {*DOMENY, *NEVIDNO, *CINNOSTI, "cover"} - {"script"} or "scene" in akcia:
                raise ChybaModulu(f"skript {skript} pre AI volá {sluzba or 'scénu'}, to AI spúšťať nesmie")
            vybera = domena == "script" and any("{" in text for text in _texty(akcia.get("target")))
            if vybera or "{" in sluzba and not re.fullmatch(r"\{\{ \w+ \}\}", sluzba):
                raise ChybaModulu(f"skript {skript} pre AI si vyberá službu alebo skript tak, že sa to nedá overiť")
        if zla := next((s for text in _texty(obsah) for s in CITLIVE_SLUZBY.findall(text)), None):
            raise ChybaModulu(f"{eid} pre AI má v sebe službu {zla}, to AI spúšťať nesmie")


def skripty_modulov(plan: Plan, subory: dict) -> dict:
    """Všetky skripty zapnutých modulov s obsahom, aký dostane Home Assistant."""
    return {f"script.{meno}": obsah for i in plan.nasadit for meno, obsah in
            nacitaj_yaml(subory[cesty(i)["balik"]], "balicek.yaml.tpl").get("script", {}).items()}


def skripty_pre_ai(moduly: dict, plan: Plan, skripty: dict) -> dict:
    """Skripty, ktoré zapnuté moduly určili pre AI, s odtlačkom ich obsahu aj s tým, čo spúšťajú z iných modulov."""
    vybrane = {s: i for i in plan.nasadit for s in moduly[i].pre_ai if s in skripty}
    for skript, id_ in vybrane.items():
        for eid, obsah in volane_skripty(skript, skripty).items():
            try:
                _over_pre_ai(eid, {eid: obsah})
            except ChybaModulu as e:          # citlivý povel mohla pridať úprava iného modulu, ktorého skript sa odtiaľto volá
                kto = next((i for i in plan.nasadit if moduly[i].nizsi and patri(i, eid.partition(".")[2])), id_)
                raise _chyba_v(moduly[kto], str(e)) from None
    return {s: [odtlacok(s, skripty)] for s in vybrane}


def _bez_stiahnutych(ponuknute: list, skripty: dict) -> list:
    """Skripty, ktoré volajú ďalšie, strážca predtým z ponuky sťahoval sám. To nebolo rozhodnutie človeka, ponúknu sa znova."""
    dom = Dom([], {}, [], [{"entity_id": s} for s in skripty], {}, skripty)
    return [s for s in ponuknute if not dom.druhy.get(s)]


def skontroluj_balik(modul: Modul, balik: dict) -> set:
    """Mená, ktoré balík vytvorí. Cudzie alebo nepomenované nič nesmie obsahovať."""
    mena: list = []
    for domena, cast in balik.items():
        if domena == "intent_script":
            zle = [m for m in cast if not _zamery(modul.id).fullmatch(m)]
            if zle:
                raise ChybaModulu(f"zámer {zle[0]} nemá meno podľa modulu")
            continue
        # Iba vlastný stav pozerania smie televízor vyňať z histórie.
        if modul.id == "tv" and domena == "recorder" and cast == {
                "exclude": {"entities": ["sensor.redimo_domov_tv_pozeranie"]}}:
            continue
        for meno, nazov in _polozky(domena, cast):
            if not isinstance(meno, str) or not patri(modul.id, meno):
                raise ChybaModulu(f"{domena}: meno {meno} nepatrí modulu")
            if not nazov and domena != "rest_command":
                raise ChybaModulu(f"{domena}: {meno} nemá názov")
            mena.append(f"{domena}.{meno}")
    if len(mena) != len(set(mena)):
        raise ChybaModulu("niečo má rovnaké meno dvakrát")
    skripty = balik.get("script", {})
    for skript in (s.partition(".")[2] for s in modul.pre_ai if s in mena):
        opis = skripty[skript]
        if not opis.get("description") or any(not (p or {}).get("description") for p in (opis.get("fields") or {}).values()):
            raise ChybaModulu(f"skript {skript} pre AI alebo jeho pole nemá popis")
        if podla_nazvu("script", opis["alias"]) or podla_nazvu("script", skript):
            raise ChybaModulu(f"skript {skript} sa volá ako citlivé zariadenie, hlasu sa nesmie ponúknuť")
        _over_pre_ai(f"script.{skript}", {f"script.{meno}": obsah for meno, obsah in skripty.items()})
    return set(mena)


# --- vety --------------------------------------------------------------------------------------

ODKAZ = re.compile(r"(\{[^{}]*\}|<[^<>]*>)")
Z_HOME_ASSISTANTA = {"area", "floor", "name"}
POLIA_VETY = {"sentences", "slots", "requires_context", "excludes_context"}
# Čo Home Assistant povie, keď vete nerozumie. Platí pre celý dom, preto to smie zmeniť len jeden modul.
CHYBOVY_MODUL = "otazky"


def bez_diakritiky(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


def _odkazy(text: str, znak: str) -> set:
    return {c[1:-1].partition(":")[0] for c in ODKAZ.findall(text) if c[0] == znak}


def _druha(text: str, menene: set) -> str:
    """Veta bez diakritiky. Mená zoznamov ostanú, pravidlo sa vymení za svoj variant."""
    return "".join((f"<{c[1:-1]}_bez>" if c[1:-1] in menene else c) if ODKAZ.fullmatch(c) else bez_diakritiky(c)
                   for c in ODKAZ.split(text))


def _hodnota_zoznamu(v) -> list:
    v = v if isinstance(v, dict) else {"in": v, "out": v}
    druha = {**v, "in": bez_diakritiky(str(v["in"]))}
    return [v] if druha["in"] == v["in"] else [v, druha]


def _chybove_vety(modul: str, odpovede) -> dict:
    """Vety, ktorými dom prizná, že nerozumel. Home Assistant ich číta ako šablónu, preto smú byť len holý text."""
    chyby = odpovede.get("errors") if isinstance(odpovede, dict) and set(odpovede) == {"errors"} else None
    if modul != CHYBOVY_MODUL or not isinstance(chyby, dict) or not chyby or not all(
            re.fullmatch(r"[a-z_]+", str(k)) and isinstance(v, str) and v.strip() and "{" not in v for k, v in chyby.items()):
        raise ChybaModulu(f"responses smie mať len modul {CHYBOVY_MODUL} a v nich len errors s holým textom")
    return {"errors": chyby}


def dopln_vety(modul: str, vety: dict) -> dict:
    """Skontroluje vety modulu a ku každej s diakritikou pridá variant bez nej."""
    if set(vety) - {"language", "intents", "lists", "expansion_rules", "responses"} or vety.get("language") != "sk":
        raise ChybaModulu("vety smú mať len language: sk, intents, lists, expansion_rules a modul otazky aj responses")
    pravidla, zoznamy = vety.get("expansion_rules") or {}, vety.get("lists") or {}
    for meno in {*pravidla, *zoznamy}:
        if not patri(modul, meno):
            raise ChybaModulu(f"pravidlo alebo zoznam {meno} nepatrí modulu")
    data = [d for z in vety["intents"].values() for d in z["data"]]
    if any(set(d) - POLIA_VETY or not d.get("sentences") for d in data):
        raise ChybaModulu("veta má neznáme pole alebo chýba")
    vsetko = [*pravidla.values(), *(s for d in data for s in d["sentences"])]
    neznama = {o for t in vsetko for o in _odkazy(t, "<") - set(pravidla)} | {
        o for t in vsetko for o in _odkazy(t, "{") - set(zoznamy) - Z_HOME_ASSISTANTA}
    if neznama:
        raise ChybaModulu(f"veta odkazuje na {', '.join(sorted(neznama))}, čo v module nie je")
    menene = {m for m, t in pravidla.items() if _druha(t, set()) != t}
    while nove := {m for m, t in pravidla.items() if m not in menene and _odkazy(t, "<") & menene}:
        menene |= nove
    for d in data:
        d["sentences"] = list(dict.fromkeys(v for s in d["sentences"] for v in (s, _druha(s, menene))))
    vysledok = {"language": "sk", "intents": vety["intents"]}
    if "responses" in vety:
        vysledok["responses"] = _chybove_vety(modul, vety["responses"])
    if zoznamy:
        vysledok["lists"] = {m: {**z, "values": [x for v in z["values"] for x in _hodnota_zoznamu(v)]} if "values" in z else z
                             for m, z in zoznamy.items()}
    if pravidla:
        vysledok["expansion_rules"] = {**pravidla, **{f"{m}_bez": _druha(pravidla[m], menene) for m in sorted(menene)}}
    return vysledok


# --- súbory pre Home Assistant -----------------------------------------------------------------

# Na tieto vety odpovedá integrácia redimo_domov: žiadosť musí potvrdiť človek, nové zariadenie zaraďuje ona a len ona vie, čo
# v miestnosti naposledy zaznelo. V intent_script byť nesmú.
Z_INTEGRACIE = {ZAKLAD: {"RedimoDomovPoziadaj", "RedimoDomovZabezpec", "RedimoDomovNoveKde", "RedimoDomovHlasZnova",
                         "RedimoDomovHlasAkoSaVolas", "RedimoDomovHlasNoveMeno",
                         "RedimoDomovHlasNeskorCo", "RedimoDomovHlasNeskorZrus"},
                "zavlaha": {"RedimoDomovZavlahaPolej"}}


def cesty(modul: str) -> dict:
    subory = {"balik": f"packages/{PREDPONA}{modul}.yaml", "vety": f"custom_sentences/sk/{PREDPONA}{modul}.yaml"}
    return {**subory, **({"makra": f"custom_templates/{MAKRA_SUBOR}"} if modul == ZAKLAD else {})}


def _stratilo_by_sa(x) -> bool:
    if isinstance(x, list):
        return not all(x)
    return not x or any(_stratilo_by_sa(v) for v in x.values() if isinstance(v, (dict, list)))


def _literal(x) -> str:
    """Hodnota zapísaná tak, ako ju prečíta šablóna Home Assistanta."""
    if isinstance(x, dict):
        return "{" + ", ".join(f"{_literal(k)}: {_literal(v)}" for k, v in x.items()) + "}"
    if isinstance(x, list):
        return "[" + ", ".join(map(_literal, x)) + "]"
    return "none" if x is None else json.dumps(x, ensure_ascii=False)


def bez_straty(text: str) -> str:
    """Home Assistant pri skladaní balíkov vynechá prázdny slovník a zo zoznamov prázdne položky. Premenná skriptu by tak v dome bez
    reproduktora neexistovala a skript hlásenia by skončil chybou. Taká hodnota sa preto zapíše ako šablóna s tým istým výsledkom."""
    riadky, odsadenie = text.split("\n"), None
    for i, r in enumerate(riadky):
        hlbka = len(r) - len(r.lstrip(" "))
        if r.strip() and odsadenie is not None and hlbka <= odsadenie:
            odsadenie = None
        if r.strip() in ("variables:", "- variables:"):
            odsadenie = hlbka
        elif odsadenie is not None and (m := re.fullmatch(r"( +\w+: )([{\[].*[}\]])", r)):
            try:
                hodnota = yaml.load(m[2], _Yaml)  # noqa: S506 - potomok SafeLoader
            except yaml.YAMLError:
                continue                          # chybu povie načítanie celého balíka
            if _stratilo_by_sa(hodnota):
                riadky[i] = m[1] + json.dumps("{{ " + _literal(hodnota) + " }}", ensure_ascii=False)
    return "\n".join(riadky)


def vypln_sablony(modul: Modul, data: dict) -> dict:
    vety = (modul.cesta / "vety.yaml.tpl").exists()
    return {"balicek": bez_straty(vypln_text("balicek.yaml.tpl", data, modul.cesta)),
            "vety": vypln_text("vety.yaml.tpl", data, modul.cesta) if vety else None}


def _vzorky_inych(modul: Modul, moduly) -> list:
    """Vzorové vety modulov hlavnej verzie, ktoré vetva nemení. Nemení ani ten, za ktorý v `moduly` zaskočila nižšia vrstva."""
    jej = {modul.id, *(i for i in (kardea_vetva.zapnuta() or {"moduly": ()})["moduly"] if i not in moduly or moduly[i].z_vetvy)}
    return [v["veta"] for c in sorted(modul.programy.parent.glob("*/vzorky.json")) if c.parent.name not in jej
            for v in json.loads(c.read_text(encoding="utf-8")) if v.get("zamer")]


def _vzorky_jadra() -> list:
    return [v["veta"] for c in sorted(MODULY.glob("*/vzorky.json"))
            for v in json.loads(c.read_text(encoding="utf-8")) if v.get("zamer")]


def _vypln_z_vetvy(modul: Modul, profil, nasadene, moduly=()) -> dict:
    """Šablóny vetvy vyplní oddelený proces. Balík sa potom prepíše tak, aby zariadenia ovládal len cez strážcu."""
    texty = kardea_vetva.vypln(__file__, modul, profil, nasadene)
    balik = nacitaj_yaml(kardea_vetva.bez_odkazov(texty["balicek"]), "balicek.yaml.tpl")
    skontroluj_balik(modul, balik)
    if texty["vety"] is not None:
        vety = nacitaj_yaml(kardea_vetva.bez_odkazov(texty["vety"]), "vety.yaml.tpl")
        if zla := next((v for v in _texty(vety) if podla_nazvu("script", v)), None):
            raise ChybaModulu(f"veta „{zla[:80]}“ hovorí o zámkoch, bránach, alarme alebo inom citlivom zariadení, tú vetva "
                              "pridať nesmie")
        if cudzia := kardea_vetva.zachyti(vety, _vzorky_inych(modul, moduly)):
            raise ChybaModulu(f"na vetu „{cudzia}“ odpovedá iný modul, vetva ju zachytiť nesmie")
    return {**texty, "balicek": f"# Modul {modul.id} z vetvy, povely idú cez strážcu. Ručné zmeny sa prepíšu.\n"
            + bez_straty(kardea_vetva.ako_yaml(kardea_vetva.cez_strazcu(modul.id, balik)))}


def vypln_od_agenta(modul: Modul, profil, nasadene) -> tuple[dict, dict, dict | None, dict]:
    """(texty na nasadenie, balík, vety, čo ovláda) doplnku, ktorý navrhol agent. Návrh aj každé nasadenie idú touto cestou, preto
    sa nasadí presne to, čo človek videl. Šablóny vyplní oddelený proces z profilu bez ľudí a každý povel ide cez strážcu."""
    with tempfile.TemporaryDirectory() as d:
        texty = kardea_vetva.vypln(__file__, modul, kardea_doplnok.profil_doplnku(profil, modul.id, Path(d) / "profil"), nasadene)
    balik, vety = (texty[t] and nacitaj_yaml(kardea_vetva.bez_odkazov(texty[t]), f"{t}.yaml.tpl") for t in ("balicek", "vety"))
    kardea_doplnok.over_mena([balik, vety], profil)
    if vety and (cudzia := kardea_vetva.zachyti(vety, _vzorky_jadra())):
        raise ChybaModulu(f"na vetu „{cudzia}“ odpovedá modul jadra, doplnok ju zachytiť nesmie")
    skontroluj_balik(modul, balik)
    prepisany, ovlada = kardea_doplnok.over(modul.id, balik, profil.urcene_zariadenia())
    return {**texty, "balicek": f"# {modul.id}, navrhol ho agent, povely idú cez strážcu. Ručné zmeny sa prepíšu.\n"
            + kardea_vetva.ako_yaml(prepisany)}, balik, vety, ovlada


def _sluzba_pamate(balicek: str) -> tuple:
    sluzba = nacitaj_yaml(balicek, "balicek.yaml.tpl").get("rest_command", {}).get("redimo_domov_pamat", {})
    return sluzba.get("url"), sluzba.get("headers")


def _nepotvrdena(modul: Modul) -> bool:
    """Značka platí len pre presne tie súbory, ktoré prišli. Čo si v nich dom zmenil sám, je jeho vlastná úprava."""
    try:
        znacka = modul.cesta.with_name(Z_DOMU.format(modul.id)).read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        return False
    return znacka == kardea_domacnost.odtlacok_modulu(kardea_domacnost.subory_modulu(modul.cesta))


def _kostra(x, kluc=""):
    """Balík bez časov a jasu: ostanú povely, spúšťače, podmienky, mená a všetko, čo dom povie. Ostane aj veta pod kľúčom času,
    z premennej s takým menom by sa dala povedať."""
    if isinstance(x, dict):
        return {k: _kostra(v, k) for k, v in x.items()}
    if isinstance(x, list):
        return [_kostra(v) for v in x]
    cas = isinstance(x, (int, float)) and not isinstance(x, bool) or isinstance(x, str) and re.fullmatch(r"[0-9:.]+", x)
    return None if kluc in INE_HODNOTY and cas else x


def _over_nepotvrdenu(modul: Modul, balicek: str, hlavny: str) -> None:
    """Povely úpravy, ktorú nepotvrdil správca, musia byť do písmena tie isté ako v hlavnej verzii. Je to prísnejšie než strážca
    vetvy, ktorý by navyše prestal ovládať svetlá, čo človek neponúkol hlasu, a nepustil by hudbu ani televízor. Posúdi sa hotový
    balík pri každom nasadení, takže ani iný profil neodkryje nič, čo v ňom pri prevzatí nebolo vidno."""
    subory = [{m: o for m, o in kardea_domacnost.subory_modulu(c).items() if m not in INE_SUBORY}
              for c in (modul.cesta, modul.nizsi.cesta)]
    kostry = [json.dumps(_kostra(nacitaj_yaml(text, "balicek.yaml.tpl")), default=str) for text in (balicek, hlavny)]
    if subory[0] != subory[1] or kostry[0] != kostry[1]:
        raise ChybaModulu("úprava prišla z iného domu a správca ju nepotvrdil, preto smie zmeniť len časy a jas svetla, "
                          "nie čo dom povie")


def _vypln_upravu(modul: Modul, profil, nasadene, hlas: Hlas) -> dict:
    """Šablóny úpravy vyplní oddelený proces, jej balík sa potom posúdi ako balík hlavnej verzie. Token pamäte cudzia šablóna
    nevidí, má len jeho miesto. Dosadí sa až tu a len do služby s rovnakou adresou a hlavičkami, aké má hlavná verzia."""
    texty = kardea_vetva.vypln(__file__, modul, profil, nasadene, hlas)
    for text in filter(None, texty.values()):
        kardea_vetva.bez_odkazov(text)
    data = hodnoty(profil, modul.nizsi, nasadene, hlas)
    if _nepotvrdena(modul):
        _over_nepotvrdenu(modul, texty["balicek"], vypln_sablony(modul.nizsi, data)["balicek"])
    if modul.id != "pamat" or MIESTO_TOKENU not in texty["balicek"]:
        return texty
    balicek = texty["balicek"].replace(MIESTO_TOKENU, data["token_pamate"])
    hlavny = vypln_sablony(modul.nizsi, data)["balicek"]
    if texty["balicek"].count(MIESTO_TOKENU) > 1 or _sluzba_pamate(balicek) != _sluzba_pamate(hlavny):
        raise ChybaModulu("token pamäte smie ísť len službe pamäte v tomto dome, tak ako v hlavnej verzii")
    return {**texty, "balicek": balicek}


# Iba miestne povely s pevnými parametrami z vydania. Potvrdenia, súhlasy a citlivé zariadenia sem nepatria.
BEZPECNE_ZAMERY = {
    "nakup": {"Pridaj", "Zoznam", "Kupene"},
    "casovac": {"Nastav", "Stav", "Posun", "Pozastav", "Zrus"},
    "otazky": {"Cas", "Datum", "KtoSi", "CoVies", "Dakujem", "Slnko", "Sviatok", "Meniny", "Pocasie"},
    "svetla": {"KtoreSvietia"}, "tv": {"Stav"}, "hudba": {"CoHra"}, "budik": {"Kedy"},
    "vzduch": {"Stav"}, "spotrebice": {"Stav"}, "dohlad": {"Stav", "Baterie"}, "zavlaha": {"Kedy", "Preco"},
    "samokontrola": {"Stav", "Naklady"}, "ucenie": {"Kolko"},
}


def katalog(moduly, nasadene):
    """Jedna voľba na kombináciu zámeru a parametrov. Odtlačok zabráni zmene významu po aktualizácii."""
    for meno, konce in BEZPECNE_ZAMERY.items():
        if meno not in nasadene or moduly[meno].mimo_vydania:
            continue
        dovolene = {"RedimoDomov" + meno.capitalize() + koniec for koniec in konce}
        videne = set()
        for v in json.loads((MODULY / meno / "vzorky.json").read_text(encoding="utf-8")):
            zamer, hodnoty = v.get("zamer"), v.get("hodnoty", {})
            if zamer not in dovolene or (not hodnoty and zamer.endswith(("Pridaj", "Kupene", "Nastav", "Posun"))):
                continue
            kluc = hashlib.sha256(json.dumps([zamer, hodnoty], sort_keys=True).encode()).hexdigest()[:24]
            if kluc not in videne:
                videne.add(kluc)
                yield kluc, {"nazov": f"{moduly[meno].nazov}: {v['veta']}", "zamer": zamer, "hodnoty": hodnoty}


def naucene_vety(vety, moduly, nasadene):
    """Po bežných kontrolách presmeruje presné vety na pôvodný zámer. Vypnutý modul nechá s náhradnou odpoveďou."""
    vyznamy = dict(katalog(moduly, nasadene))
    zamery = vety["intents"]
    for z in list(zamery):
        kluc = z.partition("X")[2]
        if kluc not in vyznamy:
            continue
        vyznam = vyznamy[kluc]
        ciel = zamery.setdefault(vyznam["zamer"], {"data": []})
        for d in zamery.pop(z)["data"]:
            if set(d) != {"sentences"} or any(not re.fullmatch(r"[\w ]+", veta) for veta in d["sentences"]):
                raise ChybaModulu("Naučený povel musí byť presná veta.")
            ciel["data"].append({"sentences": d["sentences"], "slots": vyznam["hodnoty"]})


def vypln_modul(modul: Modul, profil, nasadene, hlas: Hlas = Hlas(), moduly=()) -> tuple[dict, set]:
    """Súbory jedného modulu a mená všetkého, čo v Home Assistante vytvoria. `moduly` sú všetky, ktoré sa s ním nasadia."""
    if modul.chyba:
        raise _chyba_v(modul, modul.chyba)
    kam, data = cesty(modul.id), hodnoty(profil, modul, nasadene, hlas)
    subory = dict.fromkeys(kam.values())
    try:
        if modul.z_vetvy:
            texty = _vypln_z_vetvy(modul, profil, nasadene, moduly)
        elif modul.uprava:
            texty = _vypln_upravu(modul, profil, nasadene, hlas)
        elif modul.id.startswith(DOPLNOK) and kardea_doplnok.je_od_agenta(modul.cesta):
            texty, *_ = vypln_od_agenta(modul, profil, nasadene)
        else:
            texty = vypln_sablony(modul, data)
        subory[kam["balik"]] = texty["balicek"]
        balik = nacitaj_yaml(subory[kam["balik"]], "balicek.yaml.tpl")
        mena = skontroluj_balik(modul, balik)
        zamery = set()
        if texty["vety"] is not None:
            vety = dopln_vety(modul.id, nacitaj_yaml(texty["vety"], "vety.yaml.tpl"))
            zamery = set(vety["intents"])
            if modul.id == "doplnok_naucene" and moduly:
                naucene_vety(vety, moduly, nasadene)
            subory[kam["vety"]] = (f"# Vety modulu {modul.id}, vznikli z vydania Redimo Domov. Ručné zmeny sa prepíšu.\n"
                                   + yaml.safe_dump(vety, allow_unicode=True, sort_keys=False, width=1000))
        if zamery - Z_INTEGRACIE.get(modul.id, set()) != set(balik.get("intent_script", {})):
            raise ChybaModulu("vety a odpovede v intent_script nemajú rovnaké zámery")
    except (ChybaModulu, kardea_vetva.ChybaVetvy) as e:
        raise _chyba_v(modul, f"Modul {modul.id}{' z vetvy' if modul.z_vetvy else ''}: {e}") from None
    except Exception as e:
        if not modul.mimo_vydania:
            raise
        raise ChybaDoplnku(modul.id, f"Modul {modul.id}: balík alebo vety majú zlý tvar ({type(e).__name__}).") from None
    if "makra" in kam:
        subory[kam["makra"]] = vypln_text(MAKRA_SUBOR, data, MAKRA)
    return subory, mena


def subory_domacnosti(profil, moduly: dict, plan: Plan, hlas: Hlas = Hlas(), zaniknute=()) -> tuple[dict, set]:
    """Všetko, čo má Home Assistant mať. None je súbor vypnutého modulu alebo zaniknutého doplnku; čo čaká na človeka,
    tu nie je."""
    subory, vsetky = {f"packages/{POISTKY}": poistky(profil), f"packages/{BDENIE}": None}, set()
    if ZAKLAD in plan.nasadit:
        subory[f"packages/{BDENIE}"] = text = bdenie(profil)
        vsetky = {f"{domena}.{meno}" for domena, cast in nacitaj_yaml(text, BDENIE).items() for meno, _ in _polozky(domena, cast)}
    for id_ in (*kardea_domacnost.ZNAME_MODULY, *(i for i in moduly if i.startswith(DOPLNOK)), *zaniknute):
        if id_ in plan.nasadit:
            nove, mena = vypln_modul(moduly[id_], profil, plan.nasadit, hlas, moduly)
            if vsetky & mena:
                raise _chyba_v(moduly[id_], f"Modul {id_}: {', '.join(sorted(vsetky & mena))} už má iný modul.")
            subory.update(nove)
            vsetky |= mena
        elif id_ not in plan.caka:
            subory.update(dict.fromkeys(cesty(id_).values()))
    return subory, vsetky


def _spusti_program(program: Path, subor: str) -> bytes:
    """Čo program zapísal, najviac o bajt viac, než smie zvuk mať."""
    try:
        with tempfile.TemporaryDirectory() as docasny:
            ciel = Path(docasny) / subor
            kod = subprocess.run([sys.executable, "-I", str(program), str(ciel)], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=VYROBA).returncode
            if kod:
                raise ChybaModulu(f"program {program.name} skončil s kódom {kod}")
            with ciel.open("rb") as f:
                return f.read(ZVUK_NAJVIAC + 1)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ChybaModulu(f"program {program.name} ho nevyrobil, {type(e).__name__}") from None


def vyrob_zvuk(modul: Modul, subor: str, program: str) -> bytes:
    """Spustí program modulu, výsledok skontroluje a vráti. V Home Assistante sa tým nič nezmení."""
    try:
        if modul.uprava:                      # program úpravy mohol prísť z iného domu, preto beží oddelene ako jej šablóny
            kod, zvuk, vypis = kardea_vetva.spusti(__file__, "zvuk", str(modul.programy / program), subor)
            if kod:
                raise ChybaModulu((vypis.strip().splitlines() or [f"program {program} ho nevyrobil"])[-1])
        else:
            zvuk = _spusti_program(modul.programy / program, subor)
        chyba = chyba_zvuku(zvuk)
    except (ChybaModulu, OSError) as e:
        chyba = str(e)
    if chyba:
        raise _chyba_v(modul, f"Modul {modul.id}: zvuk {subor} sa nedá použiť ({chyba}).")
    return zvuk


def zvuky_domacnosti(moduly: dict, plan: Plan) -> dict:
    """Zvuky zapnutých modulov; None je zvuk vypnutého. Modul, ktorý čaká na človeka, tu nie je."""
    return {ZVUKY + subor: vyrob_zvuk(m, subor, program) if m.id in plan.nasadit else None
            for m in moduly.values() if m.id not in plan.caka for subor, program in m.zvuky}


# --- chybné vrstvy a doplnky pri nasadení ------------------------------------------------------

def _chyba_vrstvy(id_: str, profil, moduly: dict, plan: Plan) -> str:
    """Prečo sa úprava alebo modul z vetvy nedá použiť, hoci niečo pod ním áno. Inak prázdne."""
    modul = moduly[id_]
    if modul.nizsi is None:
        return ""
    if chyba := modul.chyba or _cudzie_zvuky(modul, moduly):              # aj vypnutý by zmazal zvuk zapnutého
        return chyba
    if not profil.modul(id_) or id_ in plan.nasadit or not any(
            id_ in rozvrh(profil, {**moduly, id_: v}).nasadit for v in modul.vrstvy[1:]):
        return ""
    return " ".join(plan.caka.get(id_) or [f"Potrebuje modul {', '.join(plan.chyba[id_])}, ten je vypnutý."])


def _nahrad(modul: Modul, chyba: str) -> Modul:
    """Za chybnú úpravu alebo modul z vetvy platí nižšia vrstva. Čo ju nemá, ostane v Home Assistante, ako bolo."""
    if modul.nizsi is None:
        return replace(modul, chyba=chyba)
    return replace(modul.nizsi, vyradene=(*modul.vyradene, ("vetva" if modul.z_vetvy else "uprava", chyba)))


def bez_chybnych(profil, moduly: dict, robota) -> tuple[dict, Plan, object]:
    """Zopakuje robotu bez doplnku, úpravy alebo modulu z vetvy, ktorý ju zastavil. Chyba hlavnej verzie ju zastaví celú."""
    while True:
        plan = rozvrh(profil, moduly)
        try:
            for id_ in moduly:
                if chyba := _chyba_vrstvy(id_, profil, moduly, plan):
                    raise ChybaDoplnku(id_, chyba)
            return moduly, plan, robota(moduly, plan)
        except ChybaDoplnku as e:
            moduly = {**moduly, e.id: _nahrad(moduly[e.id], str(e))}


def _obsah(profil, hlas: Hlas, zaniknute):
    def robota(moduly: dict, plan: Plan) -> tuple:
        subory, mena = subory_domacnosti(profil, moduly, plan, hlas, zaniknute)
        skripty = skripty_modulov(plan, subory)
        return subory, mena, skripty, skripty_pre_ai(moduly, plan, skripty)
    return robota


def _drzane(plan: Plan, moduly: dict, skripty) -> set:
    """Skripty modulov, ktoré čakajú na človeka. Chybný doplnok ich zoznam mať nemusí, spoznajú sa podľa mena."""
    return {s for i in plan.caka for s in skripty
            if s in moduly[i].pre_ai or moduly[i].chyba and patri(i, s.partition(".")[2])}


def _zaniknute(stav: dict, moduly: dict, vynechane: dict) -> dict:
    """Doplnky, po ktorých treba upratať, s ich zvukmi: priečinok zmizol alebo ich meno dostal modul jadra."""
    return {i: stav["doplnky"].get(i, []) for i in (*stav["doplnky"], *(DOPLNOK + m for m in vynechane))
            if i not in moduly and kardea_domacnost.RE_DOPLNOK.fullmatch(i)}


# --- práca s Home Assistantom ------------------------------------------------------------------

async def hlas_asistentky(ha) -> Hlas:
    """Hlas, ktorý má dnes asistentka domácnosti, aj keď si ho vybrala domácnosť, a miestny náhradný."""
    miestny, jazyk = await _stroj(ha, "tts", HLAS[3])
    zoznam = (await ha.zavolaj("assist_pipeline/pipeline/list"))["pipelines"]
    p = nasa(zoznam) or {}
    entita = p.get("tts_engine") or ""
    if not entita.startswith("tts."):
        return Hlas(miestny=miestny, miestny_jazyk=jazyk)
    return Hlas(entita, p.get("tts_language"), {"voice": p["tts_voice"]} if p.get("tts_voice") else {}, miestny, jazyk)


def ma_rozhovor() -> bool:
    """Má domácnosť účet AI? Keď sa to nedá zistiť, je to áno, aby moduly rozhovoru nebrali pozdravy."""
    try:
        return kardea_brana_config.rozhovor(json.loads(Path(kardea_brana_config.CIEL).read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError):
        return True


def ucet_hlasu() -> dict | None:
    """Prirodzený hlas cez účet, ktorý má domácnosť v bráne modelov."""
    try:
        return kardea_brana_config.hlas(json.loads(Path(kardea_brana_config.CIEL).read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError):
        return None


async def prirodzeny_hlas(ha, menit: bool, profil) -> tuple[dict, list]:
    """Hlasy na výber a zistenia. Bez súhlasu alebo účtu integrácia nedostane nič a asistentka hovorí miestnym hlasom."""
    suhlas = profil.modul(ZAKLAD) and profil.suhlas("prirodzeny_hlas")
    ucet = ucet_hlasu() if suhlas else None
    chcem = {k: ucet[k] for k in ("cesta", "hlavicky", "telo", "hlasy")} if ucet else None
    try:
        ma = await ha.zavolaj(HLAS_WS)
        if menit and ma != chcem:
            ma = await ha.zavolaj(HLAS_WS, nastavenie=chcem)
    except ChybaHa:                           # strážca sa nenačítal alebo je starší
        ma = None
    hovori = await hlas_odpovedi(ha, menit, bool(chcem) and ma == chcem)
    if chcem is None:
        ok = ma is None and hovori != HLAS_DOMU
        co = ("Asistentka má stále prirodzený hlas, hoci naň už nie je súhlas alebo účet." if not ok
              else "Prirodzený hlas potrebuje účet Google alebo Mistral. Kým ho domácnosť nemá, hovorí miestny." if suhlas else "")
        return {}, [zistenie("prirodzeny-hlas", ok, co, RADA)] if co else []
    if hovori not in (HLAS[3], HLAS_DOMU):
        return {}, [zistenie("prirodzeny-hlas", True, "Asistentka hovorí hlasom, ktorý si vybrala domácnosť. Prirodzený hlas sa "
                                                      "preto neponúka.")]
    ok = ma == chcem and hovori == HLAS_DOMU
    return {"ponuka": tuple(ucet["hlasy"]), "prizvuk": ucet["prizvuk"]} if ok else {}, [zistenie(
        "prirodzeny-hlas", ok, f"Asistentka vie hovoriť prirodzeným hlasom cez účet {ucet['ucet']}. Vypočujte si ho vetou „predstav "
        "hlasy“ a jeden si vyberte." if ok else "Prirodzený hlas ešte nie je pripravený, hovorí miestny.",
        "Spustite krok 08-hlas a potom krok 09-moduly.")]


async def chybajuce_entity(ha, profil, moduly: dict, plan: Plan) -> list:
    """Roly a miestnosti, ktoré ukazujú na zariadenie, aké Home Assistant nemá. Telefón môže byť aj služba notify."""
    zname = {s["entity_id"] for s in await ha.zavolaj("get_states")}
    zname |= {f"notify.{s}" for s in (await ha.zavolaj("get_services")).get("notify", {})}
    pouzite = {(e, meno) for i in plan.nasadit for _, meno in roly_modulu(moduly[i], profil) for e in profil.roly_zoznam(meno)}
    if ZAKLAD in plan.nasadit:
        pouzite |= {(e, m.nazov) for m in profil.miestnosti for e in (m.satelit, m.reproduktor) if e}
    zle = sorted(f"{e} ({kde})" for e, kde in pouzite if e not in zname)
    return [zistenie("zariadenia", False, "Home Assistant nemá zariadenia, ktoré má profil: " + ", ".join(zle) + ".",
                     f"Opravte ich v profile ({UPRAV}), alebo ich pridajte do Home Assistanta.")] if zle else []


def nacitaj_stav(cesta: Path) -> dict:
    """Čo program už raz nastavil alebo ponúkol, odtlačky skriptov pre AI, nasadené doplnky s ich zvukmi a vety, ktorým dom
    rozumel. Pokazený súbor je ako žiadny.

    Staršie vydanie odtlačky nemalo, vtedy je „skripty“ None.
    """
    try:
        dane = json.loads(cesta.read_text(encoding="utf-8"))
        return {**{k: [str(x) for x in dane[k]] for k in ("nastavene", "ponuknute")},
                "skripty": povolene_skripty(dane) if "skripty" in dane else None,
                "doplnky": {i: [str(z) for z in zvuky] for i, zvuky in dict(dane.get("doplnky", {})).items()},
                "vety": {"odtlacky": [str(o) for o in dict(dane.get("vety", {})).get("odtlacky", [])],
                         "rozumie": {str(v): str(z) for v, z in dict(dict(dane.get("vety", {})).get("rozumie", {})).items()}}}
    except (OSError, ValueError, KeyError, TypeError):
        return {"nastavene": [], "ponuknute": [], "skripty": {}, "doplnky": {}, "vety": {"odtlacky": [], "rozumie": {}}}


def zapis_stav(cesta: Path, stav: dict) -> None:
    docasny = cesta.with_name(f"{cesta.name}.docasny-{os.getpid()}")
    docasny.write_text(json.dumps(stav, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(docasny, cesta)


def _nedotknuty(stav: dict) -> bool:
    """Má pomocník ešte hodnotu, akú dostane sám od Home Assistanta?"""
    domena, hodnota, a = stav["entity_id"].partition(".")[0], stav["state"], stav.get("attributes") or {}
    if domena == "input_number":
        return hodnota == "unknown" or float(hodnota) == float(a.get("min", 0))
    if domena == "input_select":
        return hodnota == "unknown" or hodnota == (a.get("options") or [None])[0]
    return hodnota in ("unknown", "", "off", "00:00:00")


async def _nastav_hodnotu(ha, entita: str, hodnota) -> None:
    domena = entita.partition(".")[0]
    sluzba, pole, _ = PREDVOLBY[domena]
    if domena == "input_boolean":
        sluzba, udaje = ("turn_on" if hodnota else "turn_off"), {}
    else:
        udaje = {pole: hodnota}
    await ha.zavolaj("call_service", domain=domena, service=sluzba, service_data=udaje, target={"entity_id": entita})


async def _stavy(ha, treba: set) -> dict:
    """Stavy entít; po načítaní balíka chvíľu trvá, kým sa objavia všetky."""
    for i in range(CAKANIE):
        if i:
            await asyncio.sleep(PAUZA)
        stavy = {s["entity_id"]: s for s in await ha.zavolaj("get_states")}
        if treba <= {e for e, s in stavy.items() if s["state"] != "unavailable"}:
            break
    return stavy


async def vznik(ha, menit: bool, mena: set) -> dict:
    """Skript alebo pomocníka s chybou v zápise Home Assistant vynechá a zvyšok načíta. Súbory sú vtedy v poriadku, časť modulu nie je."""
    treba = {m for m in mena if m.partition(".")[0] in KLUCOVE and m.partition(".")[0] not in BEZ_ENTITY}
    stavy = await _stavy(ha, treba) if menit else {s["entity_id"]: s for s in await ha.zavolaj("get_states")}
    chyba = sorted(e for e in treba if stavy.get(e, {}).get("state", "unavailable") == "unavailable")
    return zistenie("vznik", not chyba, "Home Assistant vytvoril všetky skripty a pomocníkov modulov." if not chyba
                    else f"Home Assistant vynechal časť modulov: {', '.join(chyba)}.", RADA if not menit else RADA_VYDANIE)


def chcene_predvolby(nasadene: list, mena: set, nastavene: list) -> dict:
    """Entita a jej predvolená hodnota. Kde modul už beží, tam sa nová voľba `len_novy_dom` sama nezapne (None): dom sa po
    aktualizácii správa ako doteraz a zapne ju človek. Tieto sú prvé, aby prerušené prvé nasadenie nevyzeralo ako bežiaci modul."""
    treba = {}
    for m in nasadene:
        bezal = any(patri(m.id, e.partition(".")[2]) for e in nastavene)
        treba.update({e: None if bezal and e in m.len_novy else h for e, h in m.nastavenia if e in mena})
    prve = {e for m in nasadene for e in m.len_novy}
    return dict(sorted(treba.items(), key=lambda x: x[0] not in prve))


async def predvolby(ha, menit: bool, treba: dict, stav: dict) -> dict:
    """Predvolená hodnota sa nastaví raz a len pomocníkovi, ktorého ešte nikto nenastavil."""
    nove = {e: h for e, h in treba.items() if e not in stav["nastavene"]}
    chyba = []
    if menit and nove:
        stavy = await _stavy(ha, set(nove))
        for entita, hodnota in nove.items():
            if stavy.get(entita, {}).get("state", "unavailable") == "unavailable":
                chyba.append(entita)
                continue
            if hodnota is not None and _nedotknuty(stavy[entita]):
                await _nastav_hodnotu(ha, entita, hodnota)
            stav["nastavene"].append(entita)
    elif nove:
        chyba = list(nove)
    return zistenie("predvolby", not chyba, "Predvolené hodnoty modulov sú nastavené." if not chyba
                    else f"Predvolenú hodnotu ešte nemá: {', '.join(chyba)}.", RADA)


# --- súhrn dňa pre rozhovor --------------------------------------------------------------------

def podklady_dna(profil, nasadene) -> dict | None:
    """Z čoho integrácia skladá súhrn dňa pre AI. Bez súhlasu None a AI z neho nedostane nič."""
    if ZAKLAD not in nasadene or not profil.suhlas("rozhovor_dnes"):
        return None
    return {"pocasie": profil.rola("pocasie.domov"), "kalendare": list(profil.roly_zoznam("kalendar.rodina")),
            "nehlasit": list(profil.roly_zoznam("dom.nehlasit")),
            "ludia": [{"meno": o.oslovenie, "entita": o.pritomnost, "host": o.rola == "host"}
                      for o in profil.osoby if o.pritomnost]}


async def suhrn_dna(ha, menit: bool, chcem: dict | None) -> list:
    """Integrácia ho dostane priamo, nie súborom: odvolaný súhlas platí hneď a bez reštartu. Kde súhlas nie je, tam mlčí."""
    try:
        ma = await ha.zavolaj(DNES)
        if menit and ma != chcem:
            ma = await ha.zavolaj(DNES, nastavenie=chcem)
    except ChybaHa:                           # strážca sa nenačítal alebo je starší, súhrn vtedy AI nedostane
        ma = None
    if chcem is None and ma is None:
        return []
    return [zistenie("rozhovor-dnes", ma == chcem, "Rozhovor dostáva krátky súhrn dňa." if ma == chcem
                     else "Rozhovor ešte nedostáva súhrn dňa podľa profilu." if chcem
                     else "Rozhovor stále dostáva súhrn dňa, hoci naň už nie je súhlas.",
                     "Spustite krok 08-hlas a potom krok 09-moduly.")]


async def _v_ponuke(ha) -> set:
    return {e for e, a in (await ha.zavolaj("homeassistant/expose_entity/list"))["exposed_entities"].items() if a.get(ASISTENT)}


async def ponuka(ha, menit: bool, chcem: set, stiahni: set, stav: dict) -> dict:
    """Skripty zapnutých modulov ponúkne hlasu raz, skripty vypnutých stiahne."""
    async def zmen(idcka, ponukni: bool):
        if idcka and menit:
            await ha.zavolaj("homeassistant/expose_entity", assistants=[ASISTENT], entity_ids=sorted(idcka),
                             should_expose=ponukni)
    dnes = await _v_ponuke(ha)
    nove, prec = chcem - dnes - set(stav["ponuknute"]), stiahni & dnes
    await zmen(nove, True)
    await zmen(prec, False)
    if menit:
        stav["ponuknute"] = sorted((set(stav["ponuknute"]) | chcem) - stiahni)
    ok = menit or not (nove or prec)
    return zistenie("ponuka", ok, "Hlas a AI majú v ponuke skripty zapnutých modulov." if ok
                    else f"Ponuka pre hlas a AI ešte nesedí: {', '.join(sorted(nove | prec))}.", RADA)


async def uprac(ha, menit: bool, mena: set, caka) -> dict:
    """Po vypnutom module ostane v registri názov bez zariadenia. Odstráni sa, len keď ho už nič nevytvára."""
    ziju = {m.partition(".")[2] for m in mena} | {PREDPONA + "poistka_teploty"}
    stavy = {s["entity_id"]: s for s in await ha.zavolaj("get_states")}
    zvysky = []
    for e in await ha.zavolaj("config/entity_registry/list"):
        meno, s = str(e.get("unique_id")), stavy.get(e["entity_id"])
        if e["platform"] in UPRATUJE and meno.startswith(PREDPONA) and meno not in ziju \
                and not any(patri(m, meno) for m in caka) and (s is None or s["state"] == "unavailable"):
            zvysky.append(e["entity_id"])
    for entita in zvysky if menit else ():
        await ha.zavolaj("config/entity_registry/remove", entity_id=entita)
    ok = menit or not zvysky
    return zistenie("zvysky", ok, "Po vypnutých moduloch nič neostalo." if ok
                    else f"Po vypnutých moduloch ostalo: {', '.join(sorted(zvysky))}.", RADA)


# --- nastavenie, ktorého sa vetva nedotkne ------------------------------------------------------

def _jej(moduly, entita: str) -> bool:
    return any(patri(m, entita.partition(".")[2]) for m in moduly)


async def pred_vetvou(ha, vetva: dict, stav: dict) -> None:
    """Skôr než vetva niečo zmení, odloží sa, čo mali jej moduly nastavené, a skripty, ktoré človek stiahol z ponuky hlasu.
    Ďalšie vydanie vetvy pridá len moduly, ktorých sa predošlé nedotklo, pri ostatných by odložilo už zmenené hodnoty."""
    cesta = kardea_vetva.PRIESTOR / "zapnuta" / "hlavna.json"
    ma = spred_vetvy(cesta)
    nove = set(vetva["moduly"]) - set(ma["moduly"] if ma else ())
    if ma and not nove:
        return
    ma, ponuka_dnes = ma or {"moduly": [], "hodnoty": {}, "nastavene": [], "stiahnute": []}, await _v_ponuke(ha)
    hodnoty = {s["entity_id"]: s["state"] for s in await ha.zavolaj("get_states")
               if s["entity_id"].partition(".")[0] in PREDVOLBY and s["state"] not in ("unknown", "unavailable")
               and (_jej(nove, s["entity_id"]) or s["entity_id"] in SPOLOCNE_VETVE)}
    zapis_stav(cesta, {"moduly": sorted({*ma["moduly"], *nove}), "hodnoty": {**hodnoty, **ma["hodnoty"]},
                       "nastavene": ma["nastavene"] + [e for e in stav["nastavene"] if _jej(nove, e)],
                       "stiahnute": ma["stiahnute"] + [s for s in stav["ponuknute"] if _jej(nove, s) and s not in ponuka_dnes]})


def spred_vetvy(cesta: Path) -> dict | None:
    """Čo pred_vetvou odložilo, alebo None. Pri návrate súbor presunie bin/domov vetva hlavna do vratit.json."""
    try:
        ma = json.loads(cesta.read_text(encoding="utf-8"))
        return {"hodnoty": dict(ma["hodnoty"]), **{k: [str(x) for x in ma[k]] for k in ("moduly", "nastavene", "stiahnute")}}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        raise ChybaModulu(f"Nastavenie modulov spred vetvy sa nedá prečítať. Vráťte ho v Home Assistante ručne a súbor {cesta} "
                          "zmažte.") from None


def _ako_pred_vetvou(stav: dict, ma: dict) -> dict:
    """Moduly, ktoré vetva menila, majú zase svoje spred nej. Čo človek medzitým zmenil v iných, ostáva."""
    ine = {k: [x for x in stav[k] if not _jej(ma["moduly"], x)] for k in ("nastavene", "ponuknute")}
    return {"nastavene": ine["nastavene"] + ma["nastavene"], "ponuknute": ine["ponuknute"] + ma["stiahnute"]}


def _ako_hodnota(entita: str, stav: str) -> tuple:
    """Stav pomocníka ako služba a údaje, ktorými ho nastaví."""
    domena = entita.partition(".")[0]
    if domena == "input_boolean":
        return "turn_on" if stav == "on" else "turn_off", {}
    sluzba, pole, _ = PREDVOLBY[domena]
    if domena == "input_datetime":
        pole = "datetime" if " " in stav else "date" if "-" in stav else "time"
    return sluzba, {pole: stav}


async def po_vetve(ha, menit: bool, ulozene: dict, mena: set) -> dict:
    """Pomocníci dostanú hodnoty, aké mali pred vetvou. Súbor zmizne až potom, prerušený návrat sa preto dokončí."""
    if not menit:
        return zistenie("po-vetve", False, "Nastavenie modulov spred vetvy ešte nie je vrátené.", RADA)
    chcem, nejde = {e: h for e, h in ulozene["hodnoty"].items() if e in mena | SPOLOCNE_VETVE}, []
    stavy = await _stavy(ha, set(chcem))
    for entita, hodnota in chcem.items():
        if stavy.get(entita, {}).get("state") != hodnota:
            sluzba, udaje = _ako_hodnota(entita, hodnota)
            try:
                await ha.zavolaj("call_service", domain=entita.partition(".")[0], service=sluzba, service_data=udaje,
                                 target={"entity_id": entita})
            except ChybaHa:                   # hodnota, ktorú hlavná verzia už nepozná, nesmie zdržať ostatné
                nejde.append(entita)
    (kardea_vetva.PRIESTOR / "vratit.json").unlink()
    return zistenie("po-vetve", True, "Moduly majú nastavenie, aké bolo pred vetvou"
                    + (f", okrem: {', '.join(nejde)}. Nastavte ich v Home Assistante." if nejde else "."))


def vety_na_skusku(moduly: dict, plan: Plan, subory: dict) -> dict:
    """Vzorové vety z vydania, v ktorých nie je izba, meno ani iná hodnota: {veta: zámer}. Od domácnosti preto nezávisia."""
    von = {}
    for m in (moduly[i] for i in plan.nasadit if not moduly[i].mimo_vydania and subory.get(cesty(i)["vety"])):
        zamery = set(yaml.safe_load(subory[cesty(m.id)["vety"]])["intents"])
        with contextlib.suppress(FileNotFoundError):
            von.update({v["veta"]: v["zamer"] for v in json.loads((m.cesta / "vzorky.json").read_text(encoding="utf-8"))
                        if v["zamer"] in zamery and not v.get("hodnoty")})
    return von


async def skus_vety(ha, vety: dict, odtlacok_viet: str, cesta: Path, clovek: bool = True) -> dict:
    """Po nasadení dom skúsi vety z vydania. Ladiaca otázka Home Assistanta vetu len rozpozná, nič nevykoná. Neúspech je iba veta,
    ktorej tento dom ešte pred zmenou rozumel: pokazené vydanie sa tak samo vráti skôr, než si to niekto všimne, a veta, ktorá sa
    bije s menom zariadenia, aktualizáciu nezastaví. Ten istý obsah pri druhom nasadení už platí, človek ho tak vie prijať.
    Aktualizácia neúspešný krok opakuje sama, jej opakovanie súhlas nie je."""
    stav = nacitaj_stav(cesta)
    pred = stav["vety"]
    try:
        o = await ha.zavolaj("conversation/agent/homeassistant/debug", cas=300, sentences=list(vety), language="sk")
        rozumie = {veta: zamer for (veta, zamer), r in zip(vety.items(), o["results"], strict=True)
                   if r and r.get("match") and (r.get("intent") or {}).get("name") == zamer}
    except Exception:                         # skúška je navyše; čo Home Assistant nevie alebo povie inak, nasadenie nezastaví
        return zistenie("vety", True, "Vety sa tu skúšobne rozpoznať nedajú, preto ich dom po nasadení neskúšal.")
    nove = odtlacok_viet not in pred["odtlacky"]
    chyba = [v for v, zamer in pred["rozumie"].items() if nove and vety.get(v) == zamer and v not in rozumie]
    if clovek or not chyba:
        zapis_stav(cesta, {**stav, "vety": {"odtlacky": [*pred["odtlacky"][-1:], odtlacok_viet] if chyba else [odtlacok_viet],
                                           "rozumie": pred["rozumie"] if chyba else rozumie}})
    if chyba:
        ine = "" if len(chyba) == 1 else f" a ešte ďalším, spolu {len(chyba)}"
        return zistenie("vety", False, f"Dom po tejto zmene prestal rozumieť vete „{chyba[0]}“{ine}.", RADA_VYDANIE)
    return zistenie("vety", True, "Dom rozumie vetám, ktorým rozumel doteraz." if pred["rozumie"] else
                    "Dom si zapamätal, ktorým vetám rozumie, a po ďalšej zmene ich znova vyskúša.")


async def po_zapise(ha, menit: bool, moduly: dict, plan: Plan, mena: set, cesta: Path, stav: dict) -> list:
    nasadene = [moduly[i] for i in plan.nasadit]
    drzi = [moduly[i] for i in plan.caka]
    chcem = {s for m in nasadene for s in m.pre_ai if s in mena}
    ponechat = chcem | {s for m in drzi for s in m.pre_ai} | _drzane(plan, moduly, stav["ponuknute"])
    stiahni = ({s for m in moduly.values() for s in m.pre_ai} | set(stav["ponuknute"])) - ponechat
    # Vypnutému modulu sa predvolené hodnoty zabudnú, po zapnutí začne odznova.
    stav["nastavene"] = [e for e in stav["nastavene"] if e in mena or any(patri(m.id, e.partition(".")[2]) for m in drzi)]
    try:
        return [await vznik(ha, menit, mena),
                await predvolby(ha, menit, chcene_predvolby(nasadene, mena, stav["nastavene"]), stav),
                await ponuka(ha, menit, chcem, stiahni, stav), await uprac(ha, menit, mena, plan.caka)]
    finally:                                  # čo sa stihlo nastaviť, sa druhý raz neprepíše
        if menit:
            zapis_stav(cesta, stav)


async def priprav(menit: bool, profil, token: str, spojenie=Ha, zapis=None, moduly=None, cesta: Path = STAV,
                  doplnky: Path = DOPLNKY, clovek: bool = True) -> tuple[int, list]:
    try:
        zapis = zapis or importlib.import_module("kardea_ha_subory").nastav
        moduly, vynechane = pridaj_doplnky(profil, nacitaj_moduly() if moduly is None else moduly, doplnky)
        vetva = kardea_vetva.zapnuta()
        ulozene = None if vetva else spred_vetvy(kardea_vetva.PRIESTOR / "vratit.json")
        so_zvukmi, _, vyrobene = bez_chybnych(profil, moduly, zvuky_domacnosti)       # trvá to, spojenie by medzitým čakalo
        tajomstva = {"token": token, **({"pamat": t} if (t := token_pamate()) else {})}      # z hlásení ich spojenie vynechá
        async with spojenie(profil.adresa("ha"), tajomstva) as ha:
            stav = nacitaj_stav(cesta)
            zaniknute = _zaniknute(stav, so_zvukmi, vynechane)
            hlasy, o_hlase = await prirodzeny_hlas(ha, menit, profil)
            obsah = _obsah(profil, replace(await hlas_asistentky(ha), **hlasy, rozhovor=ma_rozhovor()), zaniknute)
            # Čo vypadne až teraz, vypadne aj so zvukmi a tie z nižšej vrstvy ešte nikto nevyrobil.
            moduly, plan, ((subory, mena, skripty, pre_ai), zvuky) = bez_chybnych(profil, so_zvukmi, lambda m, plan: (
                obsah(m, plan), vyrobene if m == so_zvukmi else zvuky_domacnosti(m, plan)))
            for subor in (s for mena_zvukov in zaniknute.values() for s in mena_zvukov):
                zvuky.setdefault(ZVUKY + subor, None)
            z = [*zistenia_planu(plan, profil, moduly), *o_hlase, *await chybajuce_entity(ha, profil, moduly, plan),
                 *(zistenie("doplnok-" + meno, True, preco)
                   for meno, preco in {**vynechane, **spiace_upravy(moduly, doplnky, vetva)}.items())]
            if stav["skripty"] is None:
                stav.update(skripty={}, ponuknute=_bez_stiahnutych(stav["ponuknute"], skripty))
            if ulozene:
                stav.update(_ako_pred_vetvou(stav, ulozene))
            if vetva:
                meni = [i for i in vetva["moduly"] if i not in moduly or moduly[i].z_vetvy]
                z.append(zistenie("vetva", True, f"Platí vetva {vetva['nazov']}, neoverená Redimom. Mení moduly: "
                                  f"{', '.join(meni) or 'žiadne'}."))
                if menit:
                    await pred_vetvou(ha, vetva, stav)
            # Modul, ktorý čaká na človeka, beží s doterajším obsahom, preto mu ostáva doterajší odtlačok.
            pre_ai.update({s: stav["skripty"][s] for s in _drzane(plan, moduly, stav["skripty"])})
            nasadene = {i: [s for s, _ in moduly[i].zvuky] for i in plan.nasadit if i.startswith(DOPLNOK)}
            subory[BALIK_SKRIPTOV] = zoznam_skriptov(pre_ai)
            if menit and (pre_ai != stav["skripty"] or nasadene.keys() - stav["doplnky"].keys()):
                # Poistky bežia aj počas zápisu. Kým sa obsah v Home Assistante vymieňa, platí doterajší odtlačok aj nový.
                oba = {s: sorted({*pre_ai.get(s, ()), *stav["skripty"].get(s, ())}) for s in {*pre_ai, *stav["skripty"]}}
                zapis_stav(cesta, {**stav, "skripty": oba, "doplnky": {**nasadene, **stav["doplnky"]}})
            zapisane = await zapis(ha, {**subory, **zvuky}, menit)
            z += zapisane
            # Keď Home Assistant súbory neprijal, vrátil sa doterajší stav a nemá sa čo nastavovať.
            # Zvuk, ktorý Home Assistant nenájde, nič nevracia: modul beží s náhradou a svoje hodnoty potrebuje.
            if not menit or all(x["ok"] or x["id"].startswith("zvuk-") for x in zapisane):
                nasadene.update({i: s for i, s in stav["doplnky"].items() if i in plan.caka})
                z += await po_zapise(ha, menit, moduly, plan, mena, cesta, {**stav, "skripty": pre_ai, "doplnky": nasadene})
                z += await suhrn_dna(ha, menit, podklady_dna(profil, plan.nasadit))
                if menit and (skusane := vety_na_skusku(moduly, plan, subory)):
                    texty = json.dumps({c: t for c, t in sorted(subory.items()) if c.startswith("custom_sentences/")})
                    z.append(await skus_vety(ha, skusane, hashlib.sha256(texty.encode()).hexdigest(), cesta, clovek))
                if ulozene:
                    z.append(await po_vetve(ha, menit, ulozene, mena))
    except (ChybaModulu, kardea_vetva.ChybaVetvy) as e:
        return 3, [zistenie("moduly", False, str(e), RADA_VYDANIE)]
    except ChybaHa as e:
        return 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Spustite kontrolu kroku 04-ha.")]
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        return 3, [zistenie("spojenie", False, f"Moduly sa nedajú nasadiť ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží, a zopakujte krok.")]
    odmietol = next((x["co"] for x in z if ODMIETOL in x["co"]), "")
    jadro = {i: m for i, m in moduly.items() if not i.startswith(DOPLNOK)}
    if odmietol and (navyse := [i for i in plan.nasadit if i in jadro and jadro[i].mimo_vydania]):
        # Chybu, ktorú nájde až Home Assistant, nevieme pripísať jednému modulu. O vrstvu nižšie sa ostatné dokončí.
        chyba = f"Home Assistant to neprijal: {odmietol.partition(ODMIETOL)[2].strip(' .:').removeprefix('Dôvod: ')}."
        jadro.update({i: _nahrad(jadro[i], chyba) for i in navyse})
        kod, nizsie = await priprav(menit, profil, token, spojenie, zapis, jadro, cesta, doplnky)
        if not any(ODMIETOL in x["co"] for x in nizsie):
            return kod, nizsie
    return (0 if all(x["ok"] for x in z) else 1), z


async def _odpoveda(adresa: str, token: str, spojenie) -> bool:
    try:
        async with spojenie(adresa, {"token": token}) as ha:
            return bool(await ha.zavolaj("get_states"))
    except Exception:
        return False


async def _nabehol(adresa: str, token: str, spojenie) -> bool:
    """Počká, kým po štarte beží celý. Skôr by súbory neprijal."""
    hodiny = asyncio.get_running_loop().time
    koniec = hodiny() + NABEH
    while hodiny() < koniec:
        await asyncio.sleep(PAUZA_NABEHU)
        with contextlib.suppress(Exception):
            async with spojenie(adresa, {"token": token}) as ha:
                if (await ha.zavolaj("get_config")).get("state") == "RUNNING":
                    return True
    return False


async def odstav(profil, token: str, spojenie=Ha, miesto=Miesto, moduly=()) -> tuple[int, list]:
    """Núdza pri návrate: šablóna z vetvy alebo z návrhu agenta vie Home Assistant zahltiť tak, že neprijme ani predošlé súbory.
    Bez `moduly` ide o vetvu, z ktorej sa dom vracia. Návrat potom dokončí `nastav`. V poriadku je, len keď sa naozaj niečo
    odstavilo, inak treba hľadať inú príčinu."""
    adresa = profil.adresa("ha")
    odkial, ma = ("zmeny", {"moduly": moduly}) if moduly else ("vetvy", spred_vetvy(kardea_vetva.PRIESTOR / "vratit.json"))
    if ma is None or await _odpoveda(adresa, token, spojenie):
        return 1, [zistenie("odstav", False, f"Súbory {odkial} netreba odstaviť.", RADA)]
    try:
        bolo = await miesto(adresa).odstav([c for m in ma["moduly"] for c in cesty(m).values()])
    except Exception as e:
        return 3, [zistenie("odstav", False, f"Home Assistant neodpovedá ani cez SSH ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží, a zopakujte krok.")]
    if bolo and moduly:
        bolo = await _nabehol(adresa, token, spojenie)
    veta = (f"Home Assistant neodpovedal, štartuje znova bez súborov {odkial}." if bolo
            else f"Home Assistant neodpovedá, hoci súbory {odkial} už nemá.")
    return (0 if bolo else 1), [zistenie("odstav", bolo, veta, RADA)]


def zoznam(profil, moduly: dict) -> list:
    return [{"id": m.id, "nazov": m.nazov, "popis": m.popis, "zapnuty": profil.modul(m.id), "zavisi": list(m.zavisi),
             "otazky": otazky(m, profil), "nastavenia": [e for e, _ in m.nastavenia]} for m in moduly.values()]


def sablony_z_vetvy(vstup: dict) -> dict:
    """Beží v oddelenom procese ako používateľ vetvy: z profilu na vstupe vyplní šablóny jedného modulu a nič iné. Rovnako sa
    vypĺňa úprava modulu a doplnok od agenta, aj keď ho človek ešte neschválil (kardea_navrhy.py)."""
    with tempfile.TemporaryDirectory() as p:
        for meno, text in vstup["profil"].items():
            (Path(p) / meno).parent.mkdir(exist_ok=True)
            (Path(p) / meno).write_text(text, encoding="utf-8")
        profil = kardea_domacnost.nacitaj(p)
    id_ = vstup["id"] if vstup["id"].startswith(DOPLNOK) else None      # návrh agenta je doplnok, vetva mení len moduly jadra
    modul = nacitaj_modul(Path(vstup["modul"]), Path(vstup["programy"]), id_=id_)
    data = hodnoty(profil, modul, vstup["nasadene"], Hlas(**vstup["hlas"]))
    return vypln_sablony(modul, {**data, **({"token_pamate": MIESTO_TOKENU} if "token_pamate" in data else {})})


def main(argv: list) -> int:
    if len(argv) == 2 and argv[0] == "doplnok":
        try:
            print(f"Upravujte súbory v {zaloz_upravu(argv[1])}. Do doplnok.json, poľa treba, napíšte roly, bez ktorých úprava "
                  "nemá zmysel. Potom spustite krok 09-moduly.")
            return 0
        except (ChybaModulu, OSError) as e:
            print(e, file=sys.stderr)
            return 1
    if argv == ["sablony"] or len(argv) == 3 and argv[0] == "zvuk":
        try:
            sys.stdout.buffer.write(_spusti_program(Path(argv[1]), argv[2]) if argv[0] == "zvuk" else
                                    json.dumps(sablony_z_vetvy(json.load(sys.stdin))).encode())
            return 0
        except (ChybaModulu, ValueError, OSError) as e:
            print(e, file=sys.stderr)
            return 1
    sam = argv == ["nastav", "aktualizacia"]
    argv = argv[:1] if sam else argv
    ktore = argv[1:] if argv[:1] == ["odstav"] and all(map(kardea_domacnost.je_modul, argv[1:])) else []
    if len(argv) != 1 + len(ktore) or argv[0] not in ("zoznam", "over", "nastav", "odstav"):
        print("Použitie: kardea_moduly.py zoznam | over | nastav | doplnok <id>", file=sys.stderr)
        return 2
    try:
        profil = kardea_domacnost.nacitaj()
        if argv[0] == "zoznam":
            kod, z = 0, zoznam(profil, pridaj_doplnky(profil, nacitaj_moduly(), DOPLNKY)[0])
        else:
            token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
            kod, z = asyncio.run(odstav(profil, token, moduly=ktore) if argv[0] == "odstav"
                                 else priprav(argv[0] == "nastav", profil, token, clovek=not sam))
    except ChybaModulu as e:
        kod, z = 3, [zistenie("moduly", False, str(e), RADA_VYDANIE)]
    except (kardea_domacnost.ChybaProfilu, OSError) as e:
        kod, z = 3, [zistenie("profil", False, f"Chýba profil domácnosti alebo token ({type(e).__name__}).",
                              "Najprv dokončite kroky 04-ha a 06-domacnost.")]
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
