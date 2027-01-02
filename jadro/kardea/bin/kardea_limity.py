#!/usr/bin/env python3
"""Limity služieb, ktoré si domácnosť sama pripojila: čo z nich ešte ide a čo ich pri vyčerpaní nahrádza.

  kardea_limity.py prehlad    JSON prehľad pre správcu {"sluzby": [...]}; nič nemení ani neposiela

Merania sú len z oficiálnych zdrojov, ktoré nič navyše nestoja: hlavičky odpovedí, ktoré brána modelov dostane pri bežnej
práci domu, a odmietnutie pre limit. Čo poskytovateľ nedáva, je „nemerané“, nikdy nula ani „voľné“. Tento modul nič
neposiela, nečíta cookies ani neverejné adresy a nesleduje ľudí.

Stav zapisuje len brána modelov (kardea_brana_strop.py) do jedného súboru. Strážca hlasu z neho raz povie, čo sa vyčerpalo,
bin/domov limity a aplikácia ho ukazujú správcovi, dospelý vidí len vetu, agent domácnosti ho dostane v podkladoch. V súbore
ani vo výpise nie je kľúč, token, e-mail účtu ani text rozhovoru: polia sú vymenované a cudzie sa zahodia.

Platený režim, dobitie ani vyšší strop tu nič nezapína. Mesačný strop domácnosti stráži brána pred každým volaním aj po výbere
náhrady. Núdzové a miestne povely limity nečítajú.
"""
from __future__ import annotations

import email.utils
import json
import math
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

SUBOR = Path("/var/lib/kardea-brana/limity.json")           # píše brána modelov, priečinok zakladá kardea-litellm.service
NASTAVENIE = Path("/opt/kardea/litellm/config.yaml")       # je to JSON, píše ho kardea_brana_config.py
ETC = Path("/etc/kardea")                                   # súbory z trezora; zisťuje sa len, či jestvujú
VOLNE, DOCHADZA, VYCERPANE, NEVIEME = "voľné", "dochádza", "vyčerpané", "nevieme"
POSKYTOVATEL, ODMIETNUTIE, ODHAD = "poskytovateľ", "odmietnutie pre limit", "vlastný odhad"
NEMERANE = "nemerané"
MIESTNA = "miestna"
DOCHADZA_OD = 80                                            # percent čerpania najviac vyčerpaného okna
ZASTARANE = 3600                                            # staršie meranie poskytovateľa už nič nehovorí
PAUZA, NAJDLHSIA = 60, 3600                                 # sekundy po odmietnutí bez času obnovy; každé ďalšie ju zdvojnásobí
TA_ISTA = 5                                                 # odmietnutie hlásené viac ráz za tento čas je jedno
NEZAVISLE = ("povel", "nudza")                              # na limitoch nikdy nezávisia
NAJVIAC_BAJTOV, NAJVIAC_SLUZIEB, NAJVIAC_OKIEN = 256 * 1024, 64, 8
RE_ID = re.compile(r"[a-z][a-z0-9_]{1,31}")
NAZVY = {"mistral": "Mistral", "anthropic": "Anthropic", "openai": "OpenAI", "gemini": "Google", "elevenlabs": "ElevenLabs"}
# Model brány -> práca. Náhradné účty robia tú istú prácu ako hlavný.
PRACE = {"kardea-auto": "rozhovor", "kardea-hlbka": "rozhovor", "kardea-stt": "prepis", "kardea-embed": "pamat"}
SLOVOM = {"rozhovor": "rozhovor", "prepis": "prepis reči", "hlas": "prirodzený hlas", "pamat": "pamäť",
          "agent": "agent domácnosti"}
# Práca, s ktorou domácnosť súhlasila pre jedného poskytovateľa (súhlas v ZMENY.md). Iný ju pri vyčerpaní nedostane,
# zastúpi ho dom sám. Rozhovor ide po účtoch v poradí, ako ich domácnosť vložila do trezora.
VIAZANE = {"prepis": "prepis_uctom", "hlas": "prirodzeny_hlas", "pamat": "pamat_vyznam", "agent": "ucenie_agent"}
# Čo robí dom, keď práca nemá pripojenú náhradu.
MIESTNE = {"rozhovor": "miestne povely", "prepis": "miestny prepis reči", "hlas": "miestny hlas",
           "pamat": "pamäť bez hľadania podľa významu", "agent": "nič, agent počká na obnovu"}
# Hlavičky, ktoré poskytovateľ oficiálne opisuje. Ostatní ich nedávajú alebo ich tvar nie je istý, ich okná sú nemerané.
HLAVICKY = {
    "openai": re.compile(r"x-ratelimit-(?P<co>limit|remaining|reset)-(?P<okno>requests|tokens)"),
    "anthropic": re.compile(r"anthropic-ratelimit-(?P<okno>requests|tokens|input-tokens|output-tokens)-(?P<co>limit|remaining|reset)"),
}
OKNA = {"requests": "požiadavky", "tokens": "tokeny", "input-tokens": "tokeny otázok", "output-tokens": "tokeny odpovedí"}
RE_TRVANIE = re.compile(r"(\d+(?:\.\d+)?)(ms|h|m|s)")
RE_OTAZKA = re.compile(r"\blimit")


# --- pripojené služby ---------------------------------------------------------------------------------------

def sluzba_modelu(zaznam: dict) -> str | None:
    """Služba, cez ktorú ide model brány, podľa mena kľúča v nastavení. Kľúč samotný tu nikdy nie je."""
    parametre = zaznam.get("litellm_params") or {}
    if "/kardea/google" in str(parametre.get("api_base") or ""):
        return "gemini"                                     # prepis cez Google ide cestou v bráne
    m = re.fullmatch(r"os\.environ/([A-Z]+)_API_KEY", str(parametre.get("api_key") or ""))
    return m[1].lower() if m else None


def nacitaj_nastavenie(cesta: Path | None = None) -> dict:
    try:
        nastavenie = json.loads((cesta or NASTAVENIE).read_text(encoding="utf-8"))
        return nastavenie if isinstance(nastavenie, dict) else {}
    except (OSError, ValueError):
        return {}


def _ucet_hlasu(nastavenie: dict) -> str | None:
    """Účet prirodzeného hlasu. Pozná ho len kardea_brana_config.py, ten je na stroji mozog, v bráne nie."""
    try:
        from kardea_brana_config import hlas
        meno = (hlas(nastavenie) or {}).get("ucet")
    except (ImportError, KeyError, TypeError, AttributeError):
        return None
    return next((k for k, v in NAZVY.items() if v == meno), None)


def pripojene(nastavenie: dict | None = None, etc: Path | None = None) -> dict:
    """id služby -> {"nazov", "na_co": [práce]} v poradí domácnosti. Len čo si domácnosť sama pripojila na stroji mozog.
    Nástroj agenta je na stroji agenti, pridáva ho bin/domov limity a jeho spúšťač."""
    nastavenie = nacitaj_nastavenie() if nastavenie is None else nastavenie
    sluzby: dict = {}

    def pridaj(sluzba, praca=None):
        s = sluzby.setdefault(sluzba, {"nazov": NAZVY.get(sluzba, sluzba), "na_co": []})
        if praca and praca not in s["na_co"]:
            s["na_co"].append(praca)

    for z in nastavenie.get("model_list") or []:
        if not isinstance(z, dict) or not isinstance(z.get("litellm_params") or {}, dict):
            continue
        praca = PRACE.get(re.sub(r"-zaloha\d+$", "", str(z.get("model_name"))))
        if praca and (sluzba := sluzba_modelu(z)):
            pridaj(sluzba, praca)
    if ucet := _ucet_hlasu(nastavenie):
        pridaj(ucet, "hlas")
    try:
        if ((etc or ETC) / "elevenlabs_key").exists():     # kľúč je v trezore; dom ho zatiaľ na nič nepoužíva
            pridaj("elevenlabs")
    except OSError:                                         # bez práva vidieť priečinok o ňom nevieme
        pass
    return sluzby


# --- súbor stavu --------------------------------------------------------------------------------------------

def _cele(x, od: float = 0, do: float = math.inf) -> int | None:
    return int(x) if type(x) in (int, float) and math.isfinite(x) and od <= x <= do else None


def _okno(o: dict) -> dict:
    if not isinstance(o, dict) or not isinstance(o.get("nazov"), str):
        raise ValueError("okno")
    return {"nazov": o["nazov"][:40], "cerpane": _cele(o.get("cerpane"), 0, 100), "obnova": _cele(o.get("obnova"))}


def _zaznam(z) -> dict | None:
    """Len vymenované polia. Záznam, ktorý sa nedá prečítať, je preč a zastaví najviac svoju službu."""
    try:
        if not isinstance(z, dict) or not isinstance(z.get("okna", []), list):
            raise ValueError("zaznam")
        von = {"okna": [_okno(o) for o in z.get("okna", [])[:NAJVIAC_OKIEN]]}
        for pole in ("merane", "odmietnute", "odmietnute_do", "odmietnuti", "obnova_odmietnutia"):
            if (hodnota := _cele(z.get(pole))) is not None:
                von[pole] = hodnota
        return {k: v for k, v in von.items() if v}
    except (ValueError, TypeError, AttributeError):
        return None


def nacitaj(cesta: Path | None = None) -> dict:
    """id služby -> záznam. Chýbajúci, priveľký alebo poškodený súbor je prázdny: o službách sa vtedy nevie nič."""
    try:
        with open(cesta or SUBOR, "rb") as f:
            data = f.read(NAJVIAC_BAJTOV + 1)
        sluzby = json.loads(data)["sluzby"] if len(data) <= NAJVIAC_BAJTOV else {}
        vysledok = {k: _zaznam(z) for k, z in list(sluzby.items())[:NAJVIAC_SLUZIEB] if isinstance(k, str) and RE_ID.fullmatch(k)}
        return {k: z for k, z in vysledok.items() if z is not None}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _zapis(udaje: dict, cesta: Path) -> None:
    """Naraz, aby ho nikto nevidel rozpísaný."""
    docasny = cesta.with_name(f".{cesta.name}.{os.getpid()}")
    docasny.write_text(json.dumps({"sluzby": udaje}, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    docasny.chmod(0o644)
    os.replace(docasny, cesta)


def _zmen(sluzba: str, zmena, cesta: Path | None) -> None:
    if not isinstance(sluzba, str) or not RE_ID.fullmatch(sluzba):
        return
    cesta = cesta or SUBOR
    udaje = nacitaj(cesta)
    stare = udaje.get(sluzba, {})
    nove = _zaznam(zmena(dict(stare))) or {}
    if nove != stare:
        udaje[sluzba] = nove
        _zapis({k: z for k, z in udaje.items() if z}, cesta)


# --- meranie z volaní, ktoré dom aj tak robí -----------------------------------------------------------------

def _obnova(text: str, teraz: float) -> int | None:
    """Čas obnovy z hlavičky: trvanie („6m0s“, „20ms“) alebo čas podľa RFC 3339."""
    text = text.strip()
    if text and RE_TRVANIE.sub("", text) == "":
        return int(teraz + sum(float(c) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[j] for c, j in RE_TRVANIE.findall(text)))
    try:
        return int(datetime.fromisoformat(text).timestamp())
    except (ValueError, OverflowError, OSError):
        return None


def _hlavicky(hlavicky) -> dict:
    """LiteLLM podáva hlavičky poskytovateľa aj s predponou llm_provider-."""
    try:
        return {str(k).lower().removeprefix("llm_provider-"): str(v)[:100] for k, v in dict(hlavicky or {}).items()}
    except (TypeError, ValueError):
        return {}


def z_hlaviciek(sluzba: str, hlavicky, teraz: float) -> list:
    """Okná z hlavičiek odpovede. Percento bez limitu alebo zvyšku je nemerané, nie nula."""
    vzor = HLAVICKY.get(sluzba)
    if vzor is None:
        return []
    okna: dict = {}
    for kluc, hodnota in _hlavicky(hlavicky).items():
        if m := vzor.fullmatch(kluc):
            okna.setdefault(m["okno"], {})[m["co"]] = hodnota
    vysledok = []
    for okno, d in sorted(okna.items()):
        try:
            limit, zostava = float(d["limit"]), float(d["remaining"])
            cerpane = round(100 * (limit - zostava) / limit) if limit > 0 and math.isfinite(zostava) else None
        except (KeyError, ValueError, OverflowError):
            cerpane = None
        vysledok.append({"nazov": OKNA[okno], "cerpane": None if cerpane is None else min(max(cerpane, 0), 100),
                         "obnova": _obnova(d["reset"], teraz) if "reset" in d else None})
    return vysledok


def _retry_after(hlavicky, teraz: float) -> int | None:
    text = _hlavicky(hlavicky).get("retry-after", "").strip()
    if text.isdigit():
        return int(teraz) + min(int(text), 31 * 86400)
    try:
        return int(email.utils.parsedate_to_datetime(text).timestamp()) if text else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def zmeraj(sluzba: str, hlavicky=None, teraz: float | None = None, cesta: Path | None = None) -> None:
    """Služba odpovedala. Okná z hlavičiek sa zapíšu; prestávka po odmietnutí sa skončí až vtedy, keď uplynula."""
    teraz = time.time() if teraz is None else teraz
    okna = z_hlaviciek(sluzba, hlavicky, teraz)

    def zmena(z):
        if z.get("odmietnute_do", 0) <= teraz:
            for pole in ("odmietnute", "odmietnute_do", "odmietnuti", "obnova_odmietnutia"):
                z.pop(pole, None)
        if okna:
            z.update(okna=okna, merane=int(teraz))
        return z
    _zmen(sluzba, zmena, cesta)


def odmietnutie(sluzba: str, hlavicky=None, teraz: float | None = None, cesta: Path | None = None) -> None:
    """Poskytovateľ odmietol pre limit alebo kredit. Bez jeho času obnovy sa prestávka s každým ďalším odmietnutím
    zdvojnásobí, aby sa dom medzi službami nekmital."""
    teraz = time.time() if teraz is None else teraz
    obnova = _retry_after(hlavicky, teraz)

    def zmena(z):
        if teraz - z.get("odmietnute", -TA_ISTA) < TA_ISTA:
            return z                                        # to isté odmietnutie hlásené druhý raz
        pocet = z.get("odmietnuti", 0) + 1
        z.update(odmietnute=int(teraz), odmietnuti=pocet,
                 odmietnute_do=obnova or int(teraz + min(PAUZA * 2 ** min(pocet - 1, 16), NAJDLHSIA)))
        z.pop("obnova_odmietnutia", None)
        if obnova:
            z["obnova_odmietnutia"] = obnova
        return z
    _zmen(sluzba, zmena, cesta)


# --- stav a výber ---------------------------------------------------------------------------------------------

def _ukaz(okno: dict) -> dict:
    return {k: NEMERANE if v is None else v for k, v in okno.items()}


def stav(sluzba, udaje: dict | None = None, teraz: float | None = None) -> dict:
    """Stav jednej služby: voľné, dochádza, vyčerpané alebo nevieme, s oknami, časom a zdrojom merania."""
    teraz = time.time() if teraz is None else teraz
    udaje = nacitaj() if udaje is None else udaje
    z = _zaznam(udaje.get(sluzba, {})) if isinstance(sluzba, str) else None
    von = {"id": str(sluzba), "nazov": NAZVY.get(sluzba, str(sluzba)), "stav": NEVIEME, "okna": NEMERANE, "kedy": NEMERANE,
           "zdroj": NEMERANE}
    if not z:
        return von
    if z.get("odmietnute_do", 0) > teraz:
        return {**von, "stav": VYCERPANE, "kedy": z["odmietnute"], "zdroj": ODMIETNUTIE,
                "okna": [_ukaz({"nazov": "limit poskytovateľa", "cerpane": None, "obnova": z.get("obnova_odmietnutia")})]}
    if not z.get("okna") or "merane" not in z:
        return von
    # Po čase obnovy staré percento neplatí a nové poskytovateľ povie až pri ďalšej odpovedi.
    okna = [{**o, "cerpane": None, "obnova": None} if o["obnova"] and o["obnova"] <= teraz else o for o in z["okna"]]
    cisla = [o["cerpane"] for o in okna if o["cerpane"] is not None]
    if not cisla or not 0 <= teraz - z["merane"] <= ZASTARANE:
        hodnota = NEVIEME
    else:
        hodnota = VYCERPANE if max(cisla) >= 100 else DOCHADZA if max(cisla) >= DOCHADZA_OD else VOLNE
    return {**von, "stav": hodnota, "okna": [_ukaz(o) for o in okna], "kedy": z["merane"], "zdroj": POSKYTOVATEL}


def volne(poradie, udaje: dict | None = None, *, smie=None, viazany: str | None = None, teraz: float | None = None) -> list:
    """Služby z poradia domácnosti, ktoré nie sú vyčerpané a domácnosť im prácu dovolila. `smie(sluzba)` je súhlas
    domácnosti; `viazany` je služba, ktorej jedinej domácnosť prácu zverila, inú nedostane nikdy."""
    udaje = nacitaj() if udaje is None else udaje
    return [s for s in poradie if (viazany is None or s == viazany) and (smie is None or smie(s))
            and stav(s, udaje, teraz)["stav"] != VYCERPANE]


def vyber(praca: str, poradie, udaje: dict | None = None, *, smie=None, viazany: str | None = None,
          teraz: float | None = None) -> str:
    """Kto robí prácu teraz: prvá voľná služba z poradia, inak dom sám (MIESTNA). Po obnove sa vráti prvá sama. Práca
    z VIAZANE ostáva pri prvej službe z poradia, s ňou domácnosť súhlasila."""
    if praca in NEZAVISLE:
        return MIESTNA
    poradie = list(poradie)
    if praca in VIAZANE and viazany is None:
        viazany = next(iter(poradie), None)
    return next(iter(volne(poradie, udaje, smie=smie, viazany=viazany, teraz=teraz)), MIESTNA)


# --- čo kto vidí ----------------------------------------------------------------------------------------------

def stav_stropu(mesiac: float, strop: float, teraz: float) -> dict | None:
    """Mesačná suma domácnosti ako vlastný odhad. Bez kladného stropu nie je čo ukázať."""
    if not 0 < strop < math.inf or not 0 <= mesiac < math.inf:
        return None
    cerpane = min(round(100 * mesiac / strop), 100)
    c = time.localtime(teraz)
    prvy = int(time.mktime((c.tm_year + c.tm_mon // 12, c.tm_mon % 12 + 1, 1, 0, 0, 0, 0, 0, -1)))
    return {"id": "strop", "nazov": "Mesačná suma na AI", "na_co": ["všetky platené služby cez bránu modelov"],
            "stav": VYCERPANE if cerpane >= 100 else DOCHADZA if cerpane >= DOCHADZA_OD else VOLNE,
            "okna": [{"nazov": "mesiac", "cerpane": cerpane, "obnova": prvy}], "kedy": int(teraz), "zdroj": ODHAD}


def strop_domu(teraz: float) -> dict | None:
    """Mesačná suma z kardea_naklady.py, kde ten program je. V bráne a v aplikácii nie je, tam ju stráži brána sama."""
    try:
        import kardea_naklady as n
    except ImportError:
        return None
    napocitane = n.nacitaj()
    if not napocitane:
        return None
    mesiac = n.prehlad(napocitane["dni"], time.strftime("%Y-%m-%d", time.localtime(teraz)))["mesiac"]
    return stav_stropu(mesiac, n.doniesol_strop(), teraz)


def prehlad(sluzby: dict, udaje: dict | None = None, teraz: float | None = None, strop: dict | None = None) -> list:
    """Stav každej pripojenej služby pre správcu, aj s mesačnou sumou, keď ju domácnosť má."""
    udaje = nacitaj() if udaje is None else udaje
    vysledok = [{**stav(s, udaje, teraz), "nazov": info["nazov"], "na_co": [SLOVOM[p] for p in info["na_co"]]}
                for s, info in sluzby.items()]
    return [*vysledok, strop] if strop else vysledok


def _poradie(sluzby: dict, praca: str) -> list:
    return [s for s, info in sluzby.items() if praca in info["na_co"]]


def _nahrada(sluzby: dict, praca: str, udaje: dict, teraz) -> str:
    kto = vyber(praca, _poradie(sluzby, praca), udaje, teraz=teraz)
    return MIESTNE[praca] if kto == MIESTNA else sluzby[kto]["nazov"]


def vety_pre_dospeleho(sluzby: dict, udaje: dict | None = None, teraz: float | None = None) -> list:
    """Len čo teraz nejde a čo to nahrádza. Bez percent, časov a účtov."""
    udaje = nacitaj() if udaje is None else udaje
    vety = []
    for praca in SLOVOM:
        poradie = _poradie(sluzby, praca)
        if poradie and stav(poradie[0], udaje, teraz)["stav"] == VYCERPANE:
            vety.append(f"{SLOVOM[praca].capitalize()} cez {sluzby[poradie[0]]['nazov']} teraz nejde. Náhrada: "
                        f"{_nahrada(sluzby, praca, udaje, teraz)}.")
    return vety


def pre_cloveka(spravca: bool, uloha: str | None, sluzby: dict | None = None, udaje: dict | None = None,
                teraz: float | None = None) -> dict | None:
    """Správca vidí celý prehľad, dospelý len vety, dieťa, hosť a tablet nič."""
    if not spravca and uloha not in ("vlastnik", "dospely"):
        return None
    sluzby = pripojene() if sluzby is None else sluzby
    udaje = nacitaj() if udaje is None else udaje
    if spravca:
        zoznam = prehlad(sluzby, udaje, teraz, strop_domu(time.time() if teraz is None else teraz))
        return {"sluzby": zoznam} if zoznam else None
    vety = vety_pre_dospeleho(sluzby, udaje, teraz)
    return {"vety": vety} if vety else None


def _cas(cas, teraz: float) -> str:
    c, dnes = time.localtime(cas), time.localtime(teraz)
    hodina = f"{c.tm_hour}:{c.tm_min:02d}"
    return hodina if c[:3] == dnes[:3] else f"{c.tm_mday}. {c.tm_mon}. o {hodina}"


def riadok(s: dict, teraz: float) -> str:
    """Jedna služba vetou pre správcu."""
    na_co = f" ({', '.join(s['na_co'])})" if s.get("na_co") else ""
    if s["okna"] == NEMERANE:
        okna = "okná nemerané"
    else:
        okna = ", ".join(f"{o['nazov']} {o['cerpane'] if o['cerpane'] == NEMERANE else str(o['cerpane']) + ' %'}"
                         + ("" if o["obnova"] == NEMERANE else f", obnova {_cas(o['obnova'], teraz)}") for o in s["okna"])
    zdroj = "" if s["zdroj"] == NEMERANE else f"; zdroj {s['zdroj']}, {_cas(s['kedy'], teraz)}"
    return f"{s['nazov']}{na_co}: {s['stav']}, {okna}{zdroj}."


def je_otazka(text: str) -> bool:
    """Pýta sa človek na limity služieb? Odpovedá sa bez modelu."""
    return bool(RE_OTAZKA.search(text.lower()))


def odpoved(sluzby: dict | None = None, udaje: dict | None = None, teraz: float | None = None) -> str:
    """Pevná odpoveď správcovi na otázku „ako sme na tom s limitmi“, bez modelu."""
    teraz = time.time() if teraz is None else teraz
    zoznam = prehlad(pripojene() if sluzby is None else sluzby, udaje, teraz, strop_domu(teraz))
    if not zoznam:
        return "Domácnosť nemá pripojenú žiadnu službu s limitmi. Povely v dome fungujú aj bez nich."
    return " ".join(riadok(s, teraz) for s in zoznam) + " Čo je nemerané, poskytovateľ neudáva."


def oznamy(pamat: dict, sluzby: dict, udaje: dict | None = None, teraz: float | None = None) -> list:
    """Vety pre správcu: raz, keď sa služba vyčerpá, a raz, keď práca nemá náhradu. `pamat` {"vycerpane", "bez_nahrady"}
    drží strážca; po obnove sa zabudne, aby ďalšie vyčerpanie dostalo správu znova."""
    udaje = nacitaj() if udaje is None else udaje
    vety = []
    vycerpane = [s for s in sluzby if stav(s, udaje, teraz)["stav"] == VYCERPANE]
    for s in vycerpane:
        if s not in pamat.setdefault("vycerpane", []):
            nahrady = "; ".join(f"náhrada pre {SLOVOM[p]}: {_nahrada(sluzby, p, udaje, teraz)}" for p in sluzby[s]["na_co"])
            vety.append(f"Služba {sluzby[s]['nazov']} dosiahla limit{', ' + nahrady if nahrady else ''}. "
                        "Povely v dome fungujú ďalej.")
    pamat["vycerpane"] = vycerpane
    bez = [p for p in SLOVOM if _poradie(sluzby, p) and vyber(p, _poradie(sluzby, p), udaje, teraz=teraz) == MIESTNA]
    for p in bez:
        if p not in pamat.setdefault("bez_nahrady", []):
            vety.append(f"Pre {SLOVOM[p]} nie je žiadna pripojená služba, ktorá by nebola vyčerpaná. Náhrada: {MIESTNE[p]}. "
                        "Po obnove limitu sa to vráti samo.")
    pamat["bez_nahrady"] = bez
    return vety


def main(argv: list) -> int:
    if argv != ["prehlad"]:
        print("Použitie: kardea_limity.py prehlad", file=sys.stderr)
        return 2
    print(json.dumps({"sluzby": prehlad(pripojene(), strop=strop_domu(time.time()))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
