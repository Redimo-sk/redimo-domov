#!/usr/bin/env python3
"""Moduly domácnosti v Home Assistante: overenie, vyplnenie z profilu a nasadenie.

  kardea_moduly.py zoznam   moduly, čo robia a či sú zapnuté; Home Assistant nepotrebuje
  kardea_moduly.py over     nič nemení, povie, čo ešte chýba
  kardea_moduly.py nastav   nasadí zapnuté moduly a vypnuté odstráni; dá sa opakovať

Čo je modul, opisuje docs/MODULY.md. Balík poistiek teploty je súčasť jadra a nasadzuje sa vždy. Hodnotu, ktorú
nastavil človek, a skript, ktorý z ponuky hlasu stiahol, program nevráti späť.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = niečo chýba, 3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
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
from dataclasses import dataclass
from pathlib import Path

import jinja2
import yaml
from markupsafe import Markup

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
from kardea_ha_poistky import BALIK_SKRIPTOV, podla_nazvu, zoznam_skriptov
from kardea_ha_poistky import MODULY as STAV
from kardea_ha_povely import HLAS, MENO, _stroj
from kardea_ha_priprava import ETC, ChybaHa, Ha, zistenie
from kardea_ha_subory import MENO_ZVUKU, ZVUK_NAJVIAC, ZVUKY, chyba_zvuku
# Cestu k triedeniu pripravil kardea_ha_poistky vyššie.
from triedenie import CINNOSTI, DOMENY, NEVIDNO, OHREV, Dom, _akcie, _texty, odtlacok, povolene_skripty, volane_skripty

# V repozitári sú moduly v jadro/moduly, na stroji mozog v /opt/kardea/moduly.
_TU = Path(__file__).resolve()
JADRO = next((p for p in _TU.parents[1:3] if (p / "moduly").is_dir()), _TU.parents[1])
MODULY = JADRO / "moduly"
SABLONY = JADRO / "homeassistant" / "balicky"
MAKRA = JADRO / "homeassistant" / "sablony"

POISTKY = "redimo_domov_poistky.yaml"
MAKRA_SUBOR = "redimo_domov.jinja"
PREDPONA = "redimo_domov_"
ZAKLAD = "hlas"                               # spoločný základ: jeho veci nemajú v mene id modulu
IZBA = "{miestnost}"
ASISTENT = "conversation"
RADA = "Spustite krok 09-moduly."
RADA_VYDANIE = "Stiahnite vydanie Redimo Domov znova."
CAKANIE, PAUZA = 30, 1                        # po načítaní sa pomocníci objavia o chvíľu
VYROBA = 60                                   # sekundy, za ktoré musí program vyrobiť zvuk

# Časti balíka: pomenované kľúčom, zoznam s id alebo unique_id a zoznamy vnorené o úroveň nižšie.
KLUCOVE = {"input_boolean", "input_button", "input_datetime", "input_number", "input_select", "input_text", "counter",
           "timer", "schedule", "script", "rest_command"}
ZOZNAMOVE = {"automation", "scene", "sensor", "binary_sensor", "media_player", "light", "switch"}
VNORENE = {"template", "mqtt"}
UPRATUJE = {*KLUCOVE, "automation", "template"} - {"rest_command"}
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


@dataclass(frozen=True)
class Rola:
    rola: str
    domena: tuple
    povinna: bool
    viac: bool
    otazka: str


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


@dataclass(frozen=True)
class Hlas:
    """Hlas asistentky a miestny náhradný hlas. None znamená, že ho domácnosť nemá."""
    entita: str | None = None
    jazyk: str | None = None
    volby: Mapping | None = None
    miestny: str | None = HLAS[3]
    miestny_jazyk: str | None = "sk_SK"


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
    _polia(r, {"rola": str, "domena": (str, list), "povinna": bool, "viac": bool, "otazka": str}, subor, "rola")
    domena = tuple([r["domena"]] if isinstance(r["domena"], str) else r["domena"])
    _ziadaj(domena and all(isinstance(d, str) and re.fullmatch(r"[a-z_]+", d) for d in domena), subor,
            f"rola {r['rola']} má zlú doménu")
    _ziadaj(RE_ROLA.fullmatch(r["rola"]), subor, f"rola {r['rola']} má zlé meno")
    _ziadaj(not (r["povinna"] and IZBA in r["rola"]), subor, f"rola {r['rola']} pre každú miestnosť nemôže byť povinná")
    return Rola(r["rola"], domena, r["povinna"], r["viac"], r["otazka"])


def _nastavenie(n, modul: str, subor: str) -> tuple:
    _polia(n, {"entita": str, "predvolene": object}, subor, "nastavenie")
    entita, hodnota = n["entita"], n["predvolene"]
    domena, _, meno = entita.partition(".")
    _ziadaj(domena in PREDVOLBY, subor, f"nastavenie {entita} nie je pomocník")
    _ziadaj(patri(modul, meno), subor, f"nastavenie {entita} nepatrí modulu")
    druh = PREDVOLBY[domena][2]
    ok = hodnota is None or (isinstance(hodnota, druh) and (druh is bool or not isinstance(hodnota, bool)))
    if ok and domena == "input_datetime" and hodnota is not None:
        ok = RE_CAS.fullmatch(hodnota)
    _ziadaj(ok, subor, f"nastavenie {entita} má zlú predvolenú hodnotu")
    return entita, hodnota


def _zvuk(z, cesta: Path, subor: str) -> tuple:
    _polia(z, {"subor": str, "program": str}, subor, "zvuk")
    _ziadaj(MENO_ZVUKU.fullmatch(z["subor"]), subor,
            f"zvuk {z['subor']} má zlé meno, smie mať len malé písmená, číslice, _ a - a príponu .wav")
    program = cesta / z["program"]
    _ziadaj(re.fullmatch(r"[A-Za-z0-9_-]+\.py", z["program"]) and program.is_file() and not program.is_symlink(), subor,
            f"program {z['program']} pre zvuk {z['subor']} nie je v priečinku modulu")
    return z["subor"], z["program"]


def nacitaj_modul(cesta: Path) -> Modul:
    subor = f"{cesta.name}/modul.json"
    try:
        dane = json.loads((cesta / "modul.json").read_text(encoding="utf-8"),
                          object_pairs_hook=kardea_domacnost._bez_opakovania)
    except (OSError, ValueError) as e:
        raise ChybaModulu(f"{subor} sa nedá prečítať ({type(e).__name__}). {RADA_VYDANIE}") from None
    if isinstance(dane, dict):
        dane.setdefault("zvuky", [])          # jediné nepovinné pole
    _polia(dane, {"id": str, "nazov": str, "popis": str, "zavisi": list, "roly": list, "nastavenia": list, "pre_ai": list,
                  "zvuky": list}, subor, "modul")
    _ziadaj(dane["id"] == cesta.name and dane["id"] in kardea_domacnost.ZNAME_MODULY, subor,
            "id nie je známy modul alebo nesedí s priečinkom")
    _ziadaj(all(z in kardea_domacnost.ZNAME_MODULY and z != dane["id"] for z in dane["zavisi"]), subor,
            "závisí od neznámeho modulu")
    for skript in dane["pre_ai"]:
        domena, _, meno = str(skript).partition(".")
        _ziadaj(domena == "script" and patri(dane["id"], meno), subor, f"{skript} v pre_ai nie je skript modulu")
    roly = tuple(_rola(r, subor) for r in dane["roly"])
    nastavenia = tuple(_nastavenie(n, dane["id"], subor) for n in dane["nastavenia"])
    zvuky = tuple(_zvuk(z, cesta, subor) for z in dane["zvuky"])
    for mena in ([r.rola for r in roly], [e for e, _ in nastavenia], dane["pre_ai"], [s for s, _ in zvuky]):
        _ziadaj(len(mena) == len(set(mena)), subor, "niečo je uvedené dvakrát")
    return Modul(dane["id"], dane["nazov"], dane["popis"], tuple(dane["zavisi"]), roly, nastavenia,
                 tuple(dane["pre_ai"]), zvuky, cesta)


def nacitaj_moduly(priecinok: Path = MODULY) -> dict:
    moduly = {c.name: nacitaj_modul(c) for c in sorted(priecinok.iterdir()) if c.is_dir()}
    zvuky = [s for m in moduly.values() for s, _ in m.zvuky]
    if dvakrat := sorted({s for s in zvuky if zvuky.count(s) > 1}):       # vypnutý modul by zmazal zvuk zapnutého
        raise ChybaModulu(f"Zvuk {', '.join(dvakrat)} má viac modulov. {RADA_VYDANIE}")
    return moduly


# --- čo sa z profilu nasadí --------------------------------------------------------------------

def patri(modul: str, meno: str) -> bool:
    """Patrí meno modulu? Spoločný základ má všetky mená, ktoré nezačínajú id iného modulu."""
    if meno == PREDPONA + modul or meno.startswith(PREDPONA + modul + "_"):
        return True
    return modul == ZAKLAD and meno.startswith(PREDPONA) and not any(
        patri(m, meno) for m in kardea_domacnost.ZNAME_MODULY if m != ZAKLAD)


def roly_modulu(modul: Modul, profil) -> list:
    """Dvojice rola a jej meno v profile. Rola s {miestnost} platí pre každú miestnosť zvlášť."""
    return [(r, r.rola.replace(IZBA, m)) for r in modul.roly
            for m in ([x.id for x in profil.miestnosti] if IZBA in r.rola else [""])]


def otazky(modul: Modul, profil) -> list:
    """Čo treba doplniť alebo opraviť v roly.json, aby sa modul dal zapnúť."""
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
    z = [zistenie("modul-" + i, True, f"Modul {moduly[i].nazov} má všetko, čo potrebuje.") for i in plan.nasadit]
    z += [zistenie("modul-" + i, False, f"Modulu {moduly[i].nazov} niečo chýba, zatiaľ ostáva, ako bol.",
                   " ".join(co) + " Doplňte profil a zopakujte krok 09-moduly.") for i, co in plan.caka.items()]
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


def _prostredie(priecinok: Path) -> jinja2.Environment:
    p = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(priecinok)), undefined=jinja2.StrictUndefined, autoescape=True,
        finalize=_len_bezpecne, trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True,
        variable_start_string="[[", variable_end_string="]]", block_start_string="[%", block_end_string="%]",
        comment_start_string="[#", comment_end_string="#]")
    p.filters.update(y=_y, slova=slova, kod=kod)
    return p


class _Yaml(yaml.SafeLoader):
    """Opakovaný kľúč by YAML potichu prepísal posledným, tu je to chyba."""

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
    return {"profil": profil, "roly": roly, "rola": lambda meno: (roly(meno) or [None])[0], "modul": zapnuty, "hlas": hlas}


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


def _over_pre_ai(skript: str, skripty: dict) -> None:
    """Skript pre AI ani nič, čo spúšťa, nesmie siahnuť na nič citlivé. Strážca mu potom podľa odtlačku verí."""
    for eid, obsah in volane_skripty(skript, skripty).items():
        for akcia in _akcie((obsah or {}).get("sequence")):
            sluzba = str(akcia.get("action") or akcia.get("service") or akcia.get("domain") or "")
            domena = sluzba.partition(".")[0]
            if domena in {*DOMENY, *NEVIDNO, *CINNOSTI, "cover"} - {"script"} or "scene" in akcia:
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
    vybrane = [s for i in plan.nasadit for s in moduly[i].pre_ai if s in skripty]
    for skript in vybrane:
        _over_pre_ai(skript, skripty)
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


def dopln_vety(modul: str, vety: dict) -> dict:
    """Skontroluje vety modulu a ku každej s diakritikou pridá variant bez nej."""
    if set(vety) - {"language", "intents", "lists", "expansion_rules"} or vety.get("language") != "sk":
        raise ChybaModulu("vety smú mať len language: sk, intents, lists a expansion_rules")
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
    if zoznamy:
        vysledok["lists"] = {m: {**z, "values": [x for v in z["values"] for x in _hodnota_zoznamu(v)]} if "values" in z else z
                             for m, z in zoznamy.items()}
    if pravidla:
        vysledok["expansion_rules"] = {**pravidla, **{f"{m}_bez": _druha(pravidla[m], menene) for m in sorted(menene)}}
    return vysledok


# --- súbory pre Home Assistant -----------------------------------------------------------------

# Na tieto vety odpovedá integrácia redimo_domov, lebo žiadosť musí potvrdiť človek. V intent_script byť nesmú.
Z_INTEGRACIE = {ZAKLAD: {"RedimoDomovPoziadaj", "RedimoDomovZabezpec"}}


def cesty(modul: str) -> dict:
    subory = {"balik": f"packages/{PREDPONA}{modul}.yaml", "vety": f"custom_sentences/sk/{PREDPONA}{modul}.yaml"}
    return {**subory, **({"makra": f"custom_templates/{MAKRA_SUBOR}"} if modul == ZAKLAD else {})}


def vypln_modul(modul: Modul, profil, nasadene, hlas: Hlas = Hlas()) -> tuple[dict, set]:
    """Súbory jedného modulu a mená všetkého, čo v Home Assistante vytvoria."""
    kam, data = cesty(modul.id), hodnoty(profil, modul, nasadene, hlas)
    subory = dict.fromkeys(kam.values())
    subory[kam["balik"]] = vypln_text("balicek.yaml.tpl", data, modul.cesta)
    try:
        balik = nacitaj_yaml(subory[kam["balik"]], "balicek.yaml.tpl")
        mena = skontroluj_balik(modul, balik)
        zamery = set()
        if (modul.cesta / "vety.yaml.tpl").exists():
            vety = dopln_vety(modul.id, nacitaj_yaml(vypln_text("vety.yaml.tpl", data, modul.cesta), "vety.yaml.tpl"))
            zamery = set(vety["intents"])
            subory[kam["vety"]] = (f"# Vety modulu {modul.id}, vznikli z vydania Redimo Domov. Ručné zmeny sa prepíšu.\n"
                                   + yaml.safe_dump(vety, allow_unicode=True, sort_keys=False, width=1000))
        if zamery - Z_INTEGRACIE.get(modul.id, set()) != set(balik.get("intent_script", {})):
            raise ChybaModulu("vety a odpovede v intent_script nemajú rovnaké zámery")
    except ChybaModulu as e:
        raise ChybaModulu(f"Modul {modul.id}: {e}") from None
    if "makra" in kam:
        subory[kam["makra"]] = vypln_text(MAKRA_SUBOR, data, MAKRA)
    return subory, mena


def subory_domacnosti(profil, moduly: dict, plan: Plan, hlas: Hlas = Hlas()) -> tuple[dict, set]:
    """Všetko, čo má Home Assistant mať. None je súbor vypnutého modulu; čo čaká na človeka, tu nie je."""
    subory, vsetky = {f"packages/{POISTKY}": poistky(profil)}, set()
    for id_ in kardea_domacnost.ZNAME_MODULY:
        if id_ in plan.nasadit:
            nove, mena = vypln_modul(moduly[id_], profil, plan.nasadit, hlas)
            if vsetky & mena:
                raise ChybaModulu(f"Modul {id_}: {', '.join(sorted(vsetky & mena))} už má iný modul.")
            subory.update(nove)
            vsetky |= mena
        elif id_ not in plan.caka:
            subory.update(dict.fromkeys(cesty(id_).values()))
    return subory, vsetky


def vyrob_zvuk(modul: Modul, subor: str, program: str) -> bytes:
    """Spustí program modulu, výsledok skontroluje a vráti. V Home Assistante sa tým nič nezmení."""
    try:
        with tempfile.TemporaryDirectory() as docasny:
            ciel = Path(docasny) / subor
            kod = subprocess.run([sys.executable, "-I", str(modul.cesta / program), str(ciel)], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=VYROBA).returncode
            if kod:
                chyba = f"program {program} skončil s kódom {kod}"
            else:
                with ciel.open("rb") as f:
                    zvuk = f.read(ZVUK_NAJVIAC + 1)
                chyba = chyba_zvuku(zvuk)
    except (OSError, subprocess.TimeoutExpired) as e:
        chyba = f"program {program} ho nevyrobil, {type(e).__name__}"
    if chyba:
        raise ChybaModulu(f"Modul {modul.id}: zvuk {subor} sa nedá použiť ({chyba}).")
    return zvuk


def zvuky_domacnosti(moduly: dict, plan: Plan) -> dict:
    """Zvuky zapnutých modulov; None je zvuk vypnutého. Modul, ktorý čaká na človeka, tu nie je."""
    return {ZVUKY + subor: vyrob_zvuk(m, subor, program) if m.id in plan.nasadit else None
            for m in moduly.values() if m.id not in plan.caka for subor, program in m.zvuky}


# --- práca s Home Assistantom ------------------------------------------------------------------

async def hlas_asistentky(ha) -> Hlas:
    """Hlas, ktorý má dnes asistentka Kardea, aj keď si ho vybrala domácnosť, a miestny náhradný."""
    miestny, jazyk = await _stroj(ha, "tts", HLAS[3])
    zoznam = (await ha.zavolaj("assist_pipeline/pipeline/list"))["pipelines"]
    p = next((p for p in zoznam if p["name"] == MENO and p["language"] == "sk"), {})
    entita = p.get("tts_engine") or ""
    if not entita.startswith("tts."):
        return Hlas(miestny=miestny, miestny_jazyk=jazyk)
    return Hlas(entita, p.get("tts_language"), {"voice": p["tts_voice"]} if p.get("tts_voice") else {}, miestny, jazyk)


async def chybajuce_entity(ha, profil, moduly: dict, plan: Plan) -> list:
    """Roly a miestnosti, ktoré ukazujú na zariadenie, aké Home Assistant nemá. Telefón môže byť aj služba notify."""
    zname = {s["entity_id"] for s in await ha.zavolaj("get_states")}
    zname |= {f"notify.{s}" for s in (await ha.zavolaj("get_services")).get("notify", {})}
    pouzite = {(e, meno) for i in plan.nasadit for _, meno in roly_modulu(moduly[i], profil) for e in profil.roly_zoznam(meno)}
    if ZAKLAD in plan.nasadit:
        pouzite |= {(e, m.nazov) for m in profil.miestnosti for e in (m.satelit, m.reproduktor) if e}
    zle = sorted(f"{e} ({kde})" for e, kde in pouzite if e not in zname)
    return [zistenie("zariadenia", False, "Home Assistant nemá zariadenia, ktoré má profil: " + ", ".join(zle) + ".",
                     "Opravte ich v roly.json a miestnosti.json alebo ich pridajte do Home Assistanta.")] if zle else []


def nacitaj_stav(cesta: Path) -> dict:
    """Čo program už raz nastavil alebo ponúkol a odtlačky skriptov pre AI. Pokazený súbor je ako žiadny.

    Staršie vydanie odtlačky nemalo, vtedy je „skripty“ None.
    """
    try:
        dane = json.loads(cesta.read_text(encoding="utf-8"))
        return {**{k: [str(x) for x in dane[k]] for k in ("nastavene", "ponuknute")},
                "skripty": povolene_skripty(dane) if "skripty" in dane else None}
    except (OSError, ValueError, KeyError, TypeError):
        return {"nastavene": [], "ponuknute": [], "skripty": {}}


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


async def ponuka(ha, menit: bool, chcem: set, stiahni: set, stav: dict) -> dict:
    """Skripty zapnutých modulov ponúkne hlasu raz, skripty vypnutých stiahne."""
    async def zmen(idcka, ponukni: bool):
        if idcka and menit:
            await ha.zavolaj("homeassistant/expose_entity", assistants=[ASISTENT], entity_ids=sorted(idcka),
                             should_expose=ponukni)
    dnes = {e for e, a in (await ha.zavolaj("homeassistant/expose_entity/list"))["exposed_entities"].items()
            if a.get(ASISTENT)}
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


async def po_zapise(ha, menit: bool, moduly: dict, plan: Plan, mena: set, cesta: Path, stav: dict) -> list:
    nasadene = [moduly[i] for i in plan.nasadit]
    drzi = [moduly[i] for i in plan.caka]
    chcem = {s for m in nasadene for s in m.pre_ai if s in mena}
    ponechat = chcem | {s for m in drzi for s in m.pre_ai}
    stiahni = ({s for m in moduly.values() for s in m.pre_ai} | set(stav["ponuknute"])) - ponechat
    # Vypnutému modulu sa predvolené hodnoty zabudnú, po zapnutí začne odznova.
    stav["nastavene"] = [e for e in stav["nastavene"] if e in mena or any(patri(m.id, e.partition(".")[2]) for m in drzi)]
    try:
        return [await predvolby(ha, menit, {e: h for m in nasadene for e, h in m.nastavenia if e in mena}, stav),
                await ponuka(ha, menit, chcem, stiahni, stav), await uprac(ha, menit, mena, plan.caka)]
    finally:                                  # čo sa stihlo nastaviť, sa druhý raz neprepíše
        if menit:
            zapis_stav(cesta, stav)


async def priprav(menit: bool, profil, token: str, spojenie=Ha, zapis=None, moduly=None, cesta: Path = STAV) -> tuple[int, list]:
    try:
        zapis = zapis or importlib.import_module("kardea_ha_subory").nastav
        moduly = nacitaj_moduly() if moduly is None else moduly
        plan = rozvrh(profil, moduly)
        zvuky = zvuky_domacnosti(moduly, plan)                            # výroba trvá, spojenie by medzitým čakalo
        async with spojenie(profil.adresa("ha"), {"token": token}) as ha:
            subory, mena = subory_domacnosti(profil, moduly, plan, await hlas_asistentky(ha))
            z = [*zistenia_planu(plan, profil, moduly), *await chybajuce_entity(ha, profil, moduly, plan)]
            stav, skripty = nacitaj_stav(cesta), skripty_modulov(plan, subory)
            pre_ai = skripty_pre_ai(moduly, plan, skripty)
            if stav["skripty"] is None:
                stav.update(skripty={}, ponuknute=_bez_stiahnutych(stav["ponuknute"], skripty))
            # Modul, ktorý čaká na človeka, beží s doterajším obsahom, preto mu ostáva doterajší odtlačok.
            pre_ai.update({s: stav["skripty"][s] for i in plan.caka for s in moduly[i].pre_ai if s in stav["skripty"]})
            subory[BALIK_SKRIPTOV] = zoznam_skriptov(pre_ai)
            if menit and pre_ai != stav["skripty"]:
                # Poistky bežia aj počas zápisu. Kým sa obsah v Home Assistante vymieňa, platí doterajší odtlačok aj nový.
                oba = {s: sorted({*pre_ai.get(s, ()), *stav["skripty"].get(s, ())}) for s in {*pre_ai, *stav["skripty"]}}
                zapis_stav(cesta, {**stav, "skripty": oba})
            zapisane = await zapis(ha, {**subory, **zvuky}, menit)
            z += zapisane
            # Keď Home Assistant súbory neprijal, vrátil sa doterajší stav a nemá sa čo nastavovať.
            # Zvuk, ktorý Home Assistant nenájde, nič nevracia: modul beží s náhradou a svoje hodnoty potrebuje.
            if not menit or all(x["ok"] or x["id"].startswith("zvuk-") for x in zapisane):
                z += await po_zapise(ha, menit, moduly, plan, mena, cesta, {**stav, "skripty": pre_ai})
    except ChybaModulu as e:
        return 3, [zistenie("moduly", False, str(e), RADA_VYDANIE)]
    except ChybaHa as e:
        return 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Spustite kontrolu kroku 04-ha.")]
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        return 3, [zistenie("spojenie", False, f"Moduly sa nedajú nasadiť ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží, a zopakujte krok.")]
    return (0 if all(x["ok"] for x in z) else 1), z


def zoznam(profil, moduly: dict) -> list:
    return [{"id": m.id, "nazov": m.nazov, "popis": m.popis, "zapnuty": profil.modul(m.id), "zavisi": list(m.zavisi),
             "otazky": otazky(m, profil), "nastavenia": [e for e, _ in m.nastavenia]} for m in moduly.values()]


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("zoznam", "over", "nastav"):
        print("Použitie: kardea_moduly.py zoznam | over | nastav", file=sys.stderr)
        return 2
    try:
        profil = kardea_domacnost.nacitaj()
        if argv[0] == "zoznam":
            kod, z = 0, zoznam(profil, nacitaj_moduly())
        else:
            token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
            kod, z = asyncio.run(priprav(argv[0] == "nastav", profil, token))
    except ChybaModulu as e:
        kod, z = 3, [zistenie("moduly", False, str(e), RADA_VYDANIE)]
    except (kardea_domacnost.ChybaProfilu, OSError) as e:
        kod, z = 3, [zistenie("profil", False, f"Chýba profil domácnosti alebo token ({type(e).__name__}).",
                              "Najprv dokončite kroky 04-ha a 06-domacnost.")]
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
