"""Čo smie doplnok, ktorý napísal agent domácnosti. Platí pri posúdení návrhu aj pri každom ďalšom nasadení.

Agent číta aj cudzie texty a ktosi ho môže oklamať. Človek jeho návrh schvaľuje, ale rozdielu súborov rozumieť nemusí. Preto:

- **Neovládne nič citlivé.** Zámok, brána, alarm, kamera, uzáver ani ohrev. Každé zariadenie musí byť v povele napísané priamo,
  šablóna, izba, prístroj ani štítok ho vybrať nesmú. Povel potom ide cez strážcu v Home Assistante ako pri vetve cudzích domov
  a ten pri každom znova rozhodne podľa skutočného zariadenia, teda aj podľa toho, čo je v skupine.
- **Nedozvie sa, kto v dome býva.** Šablóny vypĺňa oddelený proces z profilu bez ľudí a v tom, čo vyplní, meno byť nesmie.
  Do Home Assistanta by sa totiž dostalo ako názov a odtiaľ by ho agent v podkladoch prečítal.

Schválený doplnok nesie súbor `.od-agenta`, podľa neho ho spozná kardea_moduly.py. Človek, ktorý si doplnok prevezme do
vlastných rúk, ho môže na stroji mozog zmazať, odvtedy preň platia bežné pravidlá modulov.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
import kardea_vetva
from triedenie import (BEZNE, CIELE, CINNOSTI, DOMENY, DOPLNOK, DRUHY, ENTITA, JADRO, SLUZBY_DOPLNKU, _hodnoty, _norm,
                       _sablona, podla_nazvu, vlastny_pomocnik)

ZNACKA = ".od-agenta"
TEXT_ZNACKY = ("Tento doplnok navrhol agent a schválil ho človek. Kým tu je tento súbor, nesmie ovládať nič citlivé "
               "(docs/MODULY.md).\n")
# Osoby, telefóny, kamery, kalendáre, správy a rozhovory. Agent ich označenia nedostane.
SUKROMNE = re.compile(r"\b(?:person|device_tracker|zone|geo_location|camera|image|calendar|notify|conversation|stt|tts|"
                      r"assist_satellite|wake_word|ai_task|todo)\.\w+")
ROLY_LUDI = ("potvrdenie.", "oznamenia.")            # kto potvrdzuje a komu dom píše
LEN_CITA = {"binary_sensor", "sensor", "weather", "event", "calendar"}           # nedá sa ním nič zapnúť


def je_od_agenta(priecinok: Path) -> bool:
    return (priecinok / ZNACKA).is_file()


def bez_vetvy(chyba) -> str:
    """Pravidlá sú spoločné s vetvami cudzích domov, hlásenie má hovoriť o doplnku. Mená služieb a zariadení sa nemenia."""
    text = str(chyba)
    for co, cim in (("z vetvy", "z doplnku"), ("vetvy", "doplnku"), ("vetva", "doplnok")):
        text = re.sub(rf"(?<![\w.]){co}(?!\w)", cim, text)
    return kardea_vetva.cisty(text)


# --- čo ovláda -------------------------------------------------------------------------------------

def je_citlive(entita: str, urcene) -> bool:
    """Podľa slova vlastníka, druhu a označenia. Skutočné meno, typ a členov skupiny pozná až `nesmie`. Čo robí cudzí skript,
    scéna či automatizácia alebo vec modulu jadra, odtiaľto nevidno."""
    druh, _, meno = entita.partition(".")
    if meno.startswith(JADRO + DOPLNOK):
        return False                                        # vec doplnku, jej povely idú cez strážcu
    return (druh in {*DOMENY, *CINNOSTI} or meno.startswith(JADRO) or urcene.get(entita, BEZNE) != BEZNE
            or bool(podla_nazvu(druh, meno)))


class _Doplnok(kardea_vetva._Modul):
    """Balík rovnako prísny ako z vetvy, s povelmi cez strážcu. Zapíše aj, čo ovláda, aby to človek videl pred schválením."""

    def __init__(self, id_: str, balik: dict, urcene):
        super().__init__(id_, balik)
        self.urcene, self.ovlada = urcene, {}

    def _povel(self, k: dict) -> dict:
        sluzba, ciel, udaje = k["action"], k.get("target") or {}, k.get("data") or {}
        if not isinstance(sluzba, str) or _sablona(sluzba):
            raise ValueError("službu si vyberá až pri spustení, musí byť napísaná priamo")
        domena, _, nazov = sluzba.partition(".")
        if domena != "script" and nazov not in SLUZBY_DOPLNKU.get(domena, ()):          # skripty pozná spoločná kontrola nižšie
            raise ValueError(f"službu {sluzba} doplnok volať nesmie")
        if not isinstance(ciel, dict) or not isinstance(udaje, dict):
            raise ValueError(f"{sluzba}: target a data musia byť vypísané po poliach, nie jednou šablónou")
        if (set(ciel) | set(udaje) & set(CIELE)) - {"entity_id"} or "entity_id" in ciel and "entity_id" in udaje:
            raise ValueError(f"{sluzba}: zariadenia musia byť vymenované v target.entity_id")
        entity = _hodnoty(ciel.get("entity_id", udaje.get("entity_id")))
        if not entity and "entity_id" in {**ciel, **udaje}:
            raise ValueError(f"{sluzba}: chýba zariadenie")
        self.ovlada.setdefault(sluzba, set()).update(self._zariadenie(sluzba, e) for e in entity)
        return super()._povel(k)

    def _zariadenie(self, sluzba: str, entita: str) -> str:
        domena, (druh, _, meno) = sluzba.partition(".")[0], entita.partition(".")
        if _sablona(entita):
            raise ValueError(f"{sluzba}: zariadenie si vyberá až pri spustení, musí byť vymenované")
        if not ENTITA.fullmatch(entita) or druh != domena and domena != "homeassistant":
            raise ValueError(f"{sluzba} sa na {entita} použiť nedá")
        if domena == "script" or vlastny_pomocnik(self.id, entita):       # zo skriptov prešiel len vlastný, reč a správa
            return entita
        if meno.startswith(JADRO):
            raise ValueError(f"{entita} patrí inému modulu, doplnok to meniť nesmie")
        if je_citlive(entita, self.urcene):
            raise ValueError(f"{entita} je citlivé zariadenie (zámok, brána, alarm, uzáver, ohrev), to doplnok ovládať nesmie")
        return entita

    def _template(self, x: dict) -> dict:
        for s in (s for druh in ("sensor", "binary_sensor") for s in x.get(druh) or []):
            if _sablona(s.get("name")) or "friendly_name" in map(str, s.get("attributes") or ()):
                raise ValueError("názov snímača musí byť napísaný priamo, nie šablónou, ktorá sa vyplní až za behu")
        return super()._template(x)


def over(id_: str, balik: dict, urcene) -> tuple[dict, dict]:
    """(balík s povelmi cez strážcu, {služba: zariadenia, ktoré ovláda}), alebo ChybaVetvy s dôvodom. `urcene` je, čo
    o zariadeniach povedal vlastník."""
    try:
        tvar = _Doplnok(id_, balik, urcene)
        return tvar.casti(balik), tvar.ovlada
    except (kardea_vetva.ChybaVetvy, ValueError) as e:
        raise kardea_vetva.ChybaVetvy(bez_vetvy(e)) from None
    except (AttributeError, KeyError, TypeError, RecursionError) as e:
        raise kardea_vetva.ChybaVetvy(f"balík má zlý tvar ({type(e).__name__})") from None


def nesmie(entity, dom, ponuka: dict) -> list:
    """Prečo doplnok v tomto dome niektoré zariadenie neovládne. `dom` je triedenie skutočných zariadení, rovnaké má strážca:
    pozná typ, mená, prístroj aj členov skupiny."""
    von, nezname = [], dom.nezname()
    for eid in sorted(e for e in entity if not e.partition(".")[2].startswith(JADRO)):
        druhy = dom.druhy.get(eid)
        if druhy is None:
            von.append(f"{eid} Home Assistant nepozná.")
        elif druhy:
            co = ", ".join(DRUHY[d].lower() for d in druhy if d in DRUHY) or "nevieme, čo naozaj ovláda"
            von.append(f"{eid} je alebo môže byť citlivé ({co}), doplnok ho ovládať nesmie.")
        elif eid in nezname:
            von.append(f"O {eid} dom nevie, čo na ňom je. Nech to človek doplní do profilu, pole citlive.zariadenia.")
        elif ponuka.get(eid, {}).get("conversation") is False:
            von.append(f"{eid} nesmie ovládať hlas, preto ani doplnok. Povolí to človek v časti Nastavenia, Hlasoví asistenti.")
    return von


# --- mená ľudí -------------------------------------------------------------------------------------

def _tvary(slovo: str) -> str:
    """Tvary mena podľa kardea_domacnost.tvary_mena. Od štyroch písmen platí aj začiatok zlepeného slova (janatelefon)."""
    presne = f"{kardea_domacnost.tvary_mena(slovo)}(?![a-z])"
    return f"(?:{presne}|{slovo})" if len(slovo) > 3 else presne


def mena_ludi(profil) -> re.Pattern | None:
    slova = kardea_domacnost.slova_mien(profil) | {s for o in profil.osoby for s in re.findall(r"[a-z]{2,}", _norm(o.id))}
    vzory = "|".join(sorted(map(_tvary, slova - {"osoba"})))      # osoba_1 je náhrada za meno
    return re.compile(rf"(?<![a-z])(?:{vzory})") if vzory else None


def ma_meno(text, mena: re.Pattern | None) -> bool:
    """Aj meno schované v označení: lampa_janina, LampaJana."""
    return bool(mena and mena.search(_norm(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(text)))))


def over_mena(obsah, profil) -> None:
    text = json.dumps(obsah, ensure_ascii=False)
    if ma_meno(text, mena_ludi(profil)):
        raise kardea_vetva.ChybaVetvy("je v ňom meno človeka z domácnosti. Mená do doplnku nepatria, ani v názve či označení "
                                      "zariadenia; také zariadenie nech človek v Home Assistante premenuje")
    if "person.osoba_" in text:
        raise kardea_vetva.ChybaVetvy("sleduje konkrétneho človeka, toho doplnok nepozná. Koľko ľudí je doma, povie stav "
                                      "zone.home")


# --- profil bez ľudí -------------------------------------------------------------------------------

def _izby(izby: list, mena) -> list:
    von = []
    for i, m in enumerate(izby, 1):
        if ma_meno(f"{m['id']} {m['oblast_ha']}", mena):
            continue
        if ma_meno(f"{m['nazov']} {m['kde']} {m['kam']}", mena):
            m = {**m, "nazov": f"Izba {i}", "kde": f"v izbe {i}", "kam": f"do izby {i}"}
        von.append({**m, **{p: None for p in ("satelit", "reproduktor") if ma_meno(m[p] or "", mena)}})
    return von or [{"id": "izba", "nazov": "Izba", "kde": "v izbe", "kam": "do izby", "oblast_ha": "izba", "satelit": None,
                    "reproduktor": None, "hlasenia": False}]


def bez_ludi(profil) -> dict:
    """Súbory profilu, aké vidí agent a z akých sa vypĺňa jeho doplnok. Ľudia sú osoba_1, osoba_2 a adresy sú dokumentačné.
    Izba, rola a zariadenie, ktoré majú meno človeka vo svojom označení, chýbajú."""
    cesta, mena = Path(profil.cesta), mena_ludi(profil)
    dom, roly, izby = (json.loads((cesta / f"{m}.json").read_text(encoding="utf-8")) for m in ("domacnost", "roly", "miestnosti"))
    osoby = {o["id"]: f"osoba_{i}" for i, o in enumerate(dom["osoby"], 1)}
    dom = {**dom, "id": "domacnost", "nazov": "Domácnosť", "miesta": [], "osoby": [
        {"id": osoby[o["id"]], "meno": f"Osoba {i}", "oslovenie": f"Osoba {i}", "rola": o["rola"],
         "pritomnost": f"person.{osoby[o['id']]}" if o["pritomnost"] else None} for i, o in enumerate(dom["osoby"], 1)]}
    citlive = dict(dom.get("citlive", {}))
    if "potvrdzuju" in citlive:
        citlive["potvrdzuju"] = [osoby[x] for x in citlive["potvrdzuju"]]
    if "brany_s_ochranou" in citlive:
        citlive["brany_s_ochranou"] = [e for e in citlive["brany_s_ochranou"] if not ma_meno(e, mena)]
    if "zariadenia" in citlive:
        citlive["zariadenia"] = {e: druh for e, druh in citlive["zariadenia"].items() if not ma_meno(e, mena)}
    nove_roly = {}
    for rola, h in roly.items():
        entity = [e for e in (h if isinstance(h, list) else [h]) if not SUKROMNE.match(e) and not ma_meno(e, mena)]
        if entity and not rola.startswith(ROLY_LUDI) and not ma_meno(rola, mena):
            nove_roly[rola] = entity if isinstance(h, list) else entity[0]
    return {"domacnost.json": {**dom, **({"citlive": citlive} if citlive else {})}, "roly.json": nove_roly,
            "stroje.json": {m: {"adresa": f"192.0.2.{i}", "port": 80} for m, i in (("ha", 10), ("mozog", 20), ("agenti", 30))},
            "miestnosti.json": _izby(izby, mena)}


def profil_doplnku(profil, id_: str, kam: Path):
    """Profil bez ľudí v priečinku `kam`, s vlastnými údajmi doplnku."""
    (kam / "moduly").mkdir(parents=True)
    for meno, data in bez_ludi(profil).items():
        (kam / meno).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    if (udaje := Path(profil.cesta) / "moduly" / f"{id_}.json").is_file():
        shutil.copyfile(udaje, kam / "moduly" / udaje.name)
    return kardea_domacnost.nacitaj(kam)
