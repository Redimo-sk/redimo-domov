"""Popis pripojenej služby (docs/SLUZBY.md): pevné tvary, stropy a vety ako údaje.

Čistá časť bez siete a bez Home Assistanta. Tú istú kópiu používa stroj mozog, ktorý so službou hovorí, aj integrácia, ktorá
z popisu robí entity a povely. Čo príde zo služby, je cudzí text: prejde len presný tvar a dôvod odmietnutia ho nikdy neopakuje.
"""
from __future__ import annotations

import json
import math
import re

try:                                            # v integrácii je súčasťou balíka, na stroji mozog stojí samostatne
    from .triedenie import ADRESA, _norm, podla_nazvu
except ImportError:
    from triedenie import ADRESA, _norm, podla_nazvu

VERZIA = 1
POPIS_NAJVIAC, ODPOVED_NAJVIAC = 32 * 1024, 16 * 1024               # bajtov
TEXT_STAVU, TEXT_POLA = 120, 100                                    # znakov
NAJVIAC = {"vety": 40, "stavy": 16, "upozornenia": 16, "povely": 24, "povie": 8, "polia": 6, "moznosti": 20}
JEDNOTKY = ("%", "°C", "min", "s", "dB", "W", "kWh", "MB", "GB")
ZDRAVIE = ("ok", "pozor", "chyba")
CISLO_DO = 10 ** 9
# Čo sa služba o dome vôbec môže dozvedieť. Vždy len áno alebo nie, bez miestnosti, mena a času.
SIGNALY = {"budik": "či práve zvoní budík", "ticho": "či je zapnutý tichý režim", "poplach": "či znie poplach",
           "rozhovor": "či asistentka práve počúva alebo hovorí"}

MENO_SLUZBY = re.compile(r"[a-z][a-z0-9]{1,23}")                    # bez podčiarkovníka, aby sa mená entít neplietli
MENO = re.compile(r"[a-z][a-z0-9_]{0,31}")
CISLO_VERZIE = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,5}){0,3}")
_PISMENA = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u017f"
VETA = re.compile(rf"[{_PISMENA}0-9 .,!?:;()'\"„“‚‘–/%°+&-]+")      # zátvorky šablón, značky ani riadiace znaky v nej nie sú
ODKAZ = re.compile(rf"(?i)\bwww\.|[{_PISMENA}0-9-]\.[A-Za-z]{{2,}}")        # adresa aj bez https://
# Služba s názvom „Svetlo“ by si privlastnila vetu „zapni svetlo“. Vety bez jej názvu sa neprijmú, preto stačí strážiť názov.
SLOVA_DOMU = re.compile(r"\W*(?:redimo|kardea|domov|svetl|lamp|kuren|teplot|budik|hudb|radio|televiz|alarm|dver|bran|garaz|okn|rolet"
                        r"|zaluz|zavlah|zahrad|pripom|pocas|vsetk|zhasn|zasviet|zapn|vypn|pust|stis|zastav|pokrac|nastav|zrus|otvor|zatvor"
                        r"|zavri|zamk|odomk|kamer|plyn|rezim|(?:pomoc|dobre|dobry|dobru|kolko|kto|kde|kedy|ako|voda|vodu|ticho)\b)")
POVIE = re.compile(rf"[{_PISMENA}0-9]+(?: [{_PISMENA}0-9]+){{1,7}}")


class ZlyPopis(ValueError):
    """Popis alebo odpoveď služby nemá dohodnutý tvar. Text je pre človeka a nie je v ňom nič z toho, čo služba poslala."""


class ZlaHodnota(ValueError):
    """Človek alebo automatizácia dali povelu inú hodnotu, než služba prijíma."""


# --- čítanie ------------------------------------------------------------------------------------------------


def _bez_opakovania(dvojice: list) -> dict:
    von = dict(dvojice)
    if len(von) != len(dvojice):
        raise ValueError
    return von


def _nie_cislo(_text: str):
    raise ValueError


def nacitaj(obsah: bytes, strop: int = ODPOVED_NAJVIAC) -> dict:
    """JSON objekt s najviac `strop` bajtmi. Opakované pole, NaN ani priveľké vnorenie neprejdú."""
    if len(obsah) > strop:
        raise ZlyPopis(f"Odpoveď služby je väčšia než {strop // 1024} KiB.")
    try:
        von = json.loads(obsah.decode("utf-8"), object_pairs_hook=_bez_opakovania, parse_constant=_nie_cislo)
    except (ValueError, RecursionError):
        raise ZlyPopis("Odpoveď služby nie je platný JSON v UTF-8.") from None
    if not isinstance(von, dict):
        raise ZlyPopis("Odpoveď služby nie je objekt.")
    return von


def _tvar(x, kde: str, povinne: set, volitelne: set = frozenset()) -> dict:
    if not isinstance(x, dict) or not povinne <= set(x) <= povinne | volitelne:
        raise ZlyPopis(f"{kde}: čakám polia {', '.join(sorted(povinne))}"
                       + (f", voliteľne {', '.join(sorted(volitelne))}." if volitelne else "."))
    return x


def _zoznam(x, kde: str, strop: int) -> list:
    if not isinstance(x, list) or len(x) > strop:
        raise ZlyPopis(f"{kde}: má to byť zoznam, najviac {strop} položiek.")
    return x


def _meno(x, kde: str, vzor=MENO) -> str:
    if not isinstance(x, str) or not vzor.fullmatch(x):
        raise ZlyPopis(f"{kde}: meno má byť z malých písmen bez diakritiky a číslic.")
    return x


def _cislo(x) -> bool:
    return type(x) in (int, float) and math.isfinite(x) and abs(x) <= CISLO_DO


def je_veta(x, najviac: int) -> bool:
    """Obyčajný text na jednom riadku: bez odkazu, šablóny, značiek a riadiacich znakov."""
    return (isinstance(x, str) and 0 < len(x) <= najviac and x == x.strip() and VETA.fullmatch(x) is not None
            and not ADRESA.search(x) and not ODKAZ.search(x))


def _veta(x, kde: str, najviac: int) -> str:
    if not je_veta(x, najviac):
        raise ZlyPopis(f"{kde}: má to byť obyčajný text do {najviac} znakov, bez odkazu, šablóny a značiek.")
    return x


def _rozne(mena: list, kde: str) -> None:
    if len(set(mena)) != len(mena):
        raise ZlyPopis(f"{kde}: to isté meno je tam dvakrát.")


# --- popis --------------------------------------------------------------------------------------------------


def over_popis(x: dict) -> dict:
    """Nový, úplne overený popis. Neznáme pole je chyba, aby nikto nečakal niečo, čo dom nerobí."""
    x = _tvar(x, "Popis služby", {"redimo_sluzba", "meno", "nazov", "verzia"},
              {"vety", "stavy", "upozornenia", "povely", "chce"})
    if type(x["redimo_sluzba"]) is not int or x["redimo_sluzba"] != VERZIA:
        raise ZlyPopis(f"Popis služby: dom pozná len rozhranie verzie {VERZIA}.")
    if not isinstance(x["verzia"], str) or not CISLO_VERZIE.fullmatch(x["verzia"]):
        raise ZlyPopis("verzia: čakám čísla oddelené bodkami, napríklad 1.4.0.")
    nazov = _veta(x["nazov"], "nazov", 40)
    if len((_slova(nazov) or [""])[0]) < 3 or SLOVA_DOMU.match(_norm(nazov)):
        raise ZlyPopis("nazov: prvé slovo má mať aspoň tri písmená a nesmie to byť slovo, ktorým sa ovláda dom. Človek ním službu "
                       "oslovuje.")
    vety = x.get("vety", {})
    if not isinstance(vety, dict) or len(vety) > NAJVIAC["vety"]:
        raise ZlyPopis(f"vety: má to byť objekt, najviac {NAJVIAC['vety']} viet.")
    vety = {_meno(m, "vety"): _veta(v, f"vety, {i}. veta", 160) for i, (m, v) in enumerate(vety.items(), 1)}
    stavy = [_stav(s, f"stavy, {i}. položka") for i, s in enumerate(_zoznam(x.get("stavy", []), "stavy", NAJVIAC["stavy"]), 1)]
    upozornenia = [_odkaz_na_vetu(u, "upozornenia", vety)
                   for u in _zoznam(x.get("upozornenia", []), "upozornenia", NAJVIAC["upozornenia"])]
    povely = [_povel(p, f"povely, {i}. povel", vety, _slova(nazov)[0])
              for i, p in enumerate(_zoznam(x.get("povely", []), "povely", NAJVIAC["povely"]), 1)]
    chce = _zoznam(x.get("chce", []), "chce", len(SIGNALY))
    if not all(isinstance(s, str) and s in SIGNALY for s in chce):
        raise ZlyPopis(f"chce: z domu sa dá dozvedieť len {', '.join(SIGNALY)}.")
    for mena, kde in (([s["meno"] for s in stavy], "stavy"), ([p["meno"] for p in povely], "povely"), (upozornenia, "upozornenia"),
                      (chce, "chce"), ([_norm(v["veta"]) for p in povely for v in p["povie"]], "povie")):
        _rozne(mena, kde)
    return {"redimo_sluzba": VERZIA, "meno": _meno(x["meno"], "meno", MENO_SLUZBY), "nazov": nazov, "verzia": x["verzia"],
            "vety": vety, "stavy": stavy, "upozornenia": upozornenia, "povely": povely, "chce": list(chce)}


def _slova(text: str) -> list:
    return re.findall(r"[a-z0-9]+", _norm(text))


def _je_oslovenie(slovo: str, nazov: str) -> bool:
    """To isté slovo aj v inom páde: vzorka, vzorku, vzorkami. Rádio nie je radiátor."""
    kmen = nazov[:-1] if len(nazov) > 3 and nazov[-1] in "aeiouy" else nazov
    return slovo.startswith(kmen) and len(slovo) <= len(kmen) + 3


def _odkaz_na_vetu(x, kde: str, vety: dict) -> str:
    if not isinstance(x, str) or x not in vety:
        raise ZlyPopis(f"{kde}: čakám meno vety z poľa vety.")
    return x


def _stav(x, kde: str) -> dict:
    x = _tvar(x, kde, {"meno", "nazov", "druh"}, {"jednotka"})
    # „spojenie“ a „zdravie“ zakladá pri každej službe dom sám.
    if x["druh"] not in ("text", "cislo", "ano_nie") or x["meno"] in ("spojenie", "zdravie"):
        raise ZlyPopis(f"{kde}: druh je text, cislo alebo ano_nie a mená spojenie a zdravie sú obsadené.")
    if "jednotka" in x and (x["druh"] != "cislo" or x["jednotka"] not in JEDNOTKY):
        raise ZlyPopis(f"{kde}: jednotku má len číslo a je to jedna z {', '.join(JEDNOTKY)}.")
    return {"meno": _meno(x["meno"], kde), "nazov": _veta(x["nazov"], kde, 40), "druh": x["druh"], "jednotka": x.get("jednotka")}


def _povel(x, kde: str, vety: dict, oslovenie: str) -> dict:
    x = _tvar(x, kde, {"meno", "nazov"}, {"citlive", "polia", "povie", "hotovo"})
    if type(x.get("citlive", False)) is not bool:
        raise ZlyPopis(f"{kde}: citlive je true alebo false.")
    polia = [_pole(p, f"{kde}, {i}. pole") for i, p in enumerate(_zoznam(x.get("polia", []), kde, NAJVIAC["polia"]), 1)]
    _rozne([p["meno"] for p in polia], kde)
    povel = {"meno": _meno(x["meno"], kde), "nazov": _veta(x["nazov"], kde, 60), "citlive": x.get("citlive", False), "polia": polia,
             "povie": [], "hotovo": _odkaz_na_vetu(x["hotovo"], kde, vety) if "hotovo" in x else None}
    for v in _zoznam(x.get("povie", []), kde, NAJVIAC["povie"]):
        v = _tvar(v, f"{kde}, povie", {"veta"}, {"polia"})
        if not isinstance(v["veta"], str) or len(v["veta"]) > 60 or not POVIE.fullmatch(v["veta"]):
            raise ZlyPopis(f"{kde}, povie: veta má dve až osem slov z písmen a číslic, bez interpunkcie, do 60 znakov.")
        # Bez toho by si služba mohla privlastniť vetu, ktorá patrí domu, napríklad „zhasni svetlo“.
        if not any(_je_oslovenie(s, oslovenie) for s in _slova(v["veta"])):
            raise ZlyPopis(f"{kde}, povie: vo vete musí zaznieť prvé slovo z názvu služby.")
        try:
            povel["povie"].append({"veta": v["veta"], "polia": over_hodnoty(povel, v.get("polia", {}))})
        except ZlaHodnota:
            raise ZlyPopis(f"{kde}, povie: hodnoty vety nesedia s poľami povelu.") from None
    return povel


def _pole(x, kde: str) -> dict:
    druh = x.get("druh") if isinstance(x, dict) else None
    navyse = {"cislo": {"od", "do"}, "vyber": {"moznosti"}, "text": set(), "ano_nie": set()}.get(druh if isinstance(druh, str) else "")
    if navyse is None:
        raise ZlyPopis(f"{kde}: druh je cislo, vyber, ano_nie alebo text.")
    x = _tvar(x, kde, {"meno", "nazov", "druh"} | navyse, {"povinne"})
    von = {"meno": _meno(x["meno"], kde), "nazov": _veta(x["nazov"], kde, 40), "druh": druh, "povinne": x.get("povinne", True)}
    if type(von["povinne"]) is not bool:
        raise ZlyPopis(f"{kde}: povinne je true alebo false.")
    if druh == "cislo":
        if not _cislo(x["od"]) or not _cislo(x["do"]) or x["od"] > x["do"]:
            raise ZlyPopis(f"{kde}: od a do sú čísla a od nie je väčšie.")
        von.update(od=x["od"], do=x["do"])
    if druh == "vyber":
        von["moznosti"] = [_veta(m, kde, 40) for m in _zoznam(x["moznosti"], kde, NAJVIAC["moznosti"])]
        _rozne(von["moznosti"], kde)
        if not von["moznosti"]:
            raise ZlyPopis(f"{kde}: výber nemá žiadnu možnosť.")
    return von


# --- čo sa s popisom robí -----------------------------------------------------------------------------------


def povel(popis: dict, meno: str) -> dict | None:
    return next((p for p in popis["povely"] if p["meno"] == meno), None)


def citlivy(p: dict) -> bool:
    """Citlivý je povel, ktorý tak označila služba, aj ten, ktorý podľa mena otvára, vypína alarm či púšťa vodu."""
    return p["citlive"] or bool(podla_nazvu("script", " | ".join([p["meno"], p["nazov"], *(v["veta"] for v in p["povie"])])))


def spolocne(schvaleny: dict, zivy: dict) -> set:
    """Mená povelov, ktoré služba ponúka presne tak, ako ich správca schválil. Zmenený povel je nový povel."""
    return {p["meno"] for p in schvaleny["povely"] if p in zivy["povely"]}


def rovnaky(schvaleny: dict, zivy: dict) -> bool:
    return {**schvaleny, "verzia": ""} == {**zivy, "verzia": ""}


def over_hodnoty(p: dict, hodnoty: dict) -> dict:
    """Hodnoty povelu podľa jeho polí. Nič sa nedomýšľa a nič navyše sa nepošle."""
    polia = {f["meno"]: f for f in p["polia"]}
    if not isinstance(hodnoty, dict) or set(hodnoty) - set(polia):
        raise ZlaHodnota(f"Povel „{p['nazov']}“ také pole nemá.")
    von = {}
    for meno, f in polia.items():
        h = hodnoty.get(meno)
        if h is None:
            if f["povinne"]:
                raise ZlaHodnota(f"Povel „{p['nazov']}“ potrebuje pole „{f['nazov']}“.")
            continue
        if f["druh"] == "cislo" and not (_cislo(h) and f["od"] <= h <= f["do"]):
            raise ZlaHodnota(f"„{f['nazov']}“ má byť číslo od {f['od']} do {f['do']}.")
        if f["druh"] == "vyber" and h not in f["moznosti"]:
            raise ZlaHodnota(f"„{f['nazov']}“ má byť jedno z: {', '.join(f['moznosti'])}.")
        if f["druh"] == "ano_nie" and type(h) is not bool:
            raise ZlaHodnota(f"„{f['nazov']}“ má byť áno alebo nie.")
        if f["druh"] == "text" and not (isinstance(h, str) and 0 < len(h) <= TEXT_POLA and h.isprintable()):
            raise ZlaHodnota(f"„{f['nazov']}“ má byť text do {TEXT_POLA} znakov na jednom riadku.")
        von[meno] = h
    return von


def popis_hodnot(p: dict, hodnoty: dict) -> str:
    """„Nahrávka: 3“ pre človeka, ktorý povel potvrdzuje: má vidieť všetko, čo odíde."""
    slovom = {True: "áno", False: "nie"}
    return ", ".join(f"{f['nazov']}: {slovom[hodnoty[f['meno']]] if type(hodnoty[f['meno']]) is bool else hodnoty[f['meno']]}"
                     for f in p["polia"] if f["meno"] in hodnoty)


def over_stav(popis: dict, x: dict) -> dict:
    """Stav služby. Zlý tvar odmietne celý, hodnotu, ktorá nesedí, a neznáme meno len vynechá: to dom povie ako „neviem“."""
    x = _tvar(x, "Stav služby", {"zdravie"}, {"stavy", "upozornenia"})
    if not isinstance(x["zdravie"], str) or x["zdravie"] not in ZDRAVIE:
        raise ZlyPopis(f"Stav služby: zdravie je {', '.join(ZDRAVIE)}.")
    hodnoty = x.get("stavy", {})
    if not isinstance(hodnoty, dict) or len(hodnoty) > NAJVIAC["stavy"]:
        raise ZlyPopis(f"Stav služby: stavy sú objekt, najviac {NAJVIAC['stavy']} hodnôt.")
    dobre = {"text": lambda h: je_veta(h, TEXT_STAVU), "cislo": _cislo, "ano_nie": lambda h: type(h) is bool}
    stavy = {s["meno"]: h if dobre[s["druh"]](h := hodnoty.get(s["meno"])) else None for s in popis["stavy"]}
    upozornenia = []
    for u in _zoznam(x.get("upozornenia", []), "Stav služby, upozornenia", 8):
        u = _tvar(u, "Stav služby, upozornenia", {"cislo", "veta"})
        if type(u["cislo"]) is not int or not 0 <= u["cislo"] < 2 ** 53:
            raise ZlyPopis("Stav služby, upozornenia: cislo je celé nezáporné číslo.")
        if isinstance(u["veta"], str) and u["veta"] in popis["upozornenia"]:
            upozornenia.append({"cislo": u["cislo"], "veta": u["veta"]})
    return {"zdravie": x["zdravie"], "stavy": stavy, "upozornenia": sorted(upozornenia, key=lambda u: u["cislo"])}


def over_odpoved(popis: dict, x: dict) -> dict:
    """Odpoveď na povel. Vetu služba len pomenuje, znenie platí to, ktoré schválil správca."""
    x = _tvar(x, "Odpoveď na povel", {"ok"}, {"veta"})
    if type(x["ok"]) is not bool:
        raise ZlyPopis("Odpoveď na povel: ok je true alebo false.")
    veta = x.get("veta")
    return {"ok": x["ok"], "veta": veta if isinstance(veta, str) and veta in popis["vety"] else None}


def zhrnutie(popis: dict) -> list:
    """Riadky, ktoré si človek prečíta skôr, než službu pripojí."""
    von = [f"Služba {popis['nazov']} ({popis['meno']}), verzia {popis['verzia']}", "",
           "Čo domu povie: spojenie, zdravie" + "".join(f", {s['nazov']}" for s in popis["stavy"])]
    if popis["upozornenia"]:
        von += ["Na čo vás smie upozorniť:", *(f"  {popis['vety'][u]}" for u in popis["upozornenia"])]
    if popis["povely"]:
        von += ["Čo na povel urobí:"]
        for p in popis["povely"]:
            polia = f" ({', '.join(f['nazov'] for f in p['polia'])})" if p["polia"] else ""
            von += [f"  {p['nazov']}{polia}{', vždy až po potvrdení v telefóne' if citlivy(p) else ''}",
                    *(f"    „{v['veta']}“" for v in p["povie"])]
    return von
