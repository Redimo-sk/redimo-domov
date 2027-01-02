"""Čo aplikácia ukáže a čo smie povel: z profilu, zoznamu zariadení a stavov odpovede podľa docs/ROZHRANIE-APP.yaml.

Čisté funkcie bez siete a bez hodín. Kto čo vidí, rozhoduje `Kto.smie()`. Čo človek vidieť nesmie alebo čo dom nemá, to v odpovedi
nie je; `null` znamená, že to dom má, ale teraz o tom nevie. Adresa snímky neprezradí meno entity.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from kardea_app_ha import NAKUP, ms

sys.path.append(str(Path(__file__).resolve().parents[2] / "homeassistant" / "custom_components" / "redimo_domov"))
import app_volby
from triedenie import skryt_udalost
from ziadosti import AKCIE as ZIADOSTI, POLEJ, S_POTVRDENIM, STAVY as STAV_SLOVOM, ZAVLAHA_PUSTI

PLNE = ("ovladat", "vidiet", "kurenie", "kamery", "budik", "citlive")
TICHO_MS = 3 * 3600 * 1000                          # po tomto čase ticha sa pri údaji ukáže, kedy bol nameraný
JADRO = "redimo_domov_"
# Roleta a zámok: čo znamená stav a čo povel aplikácie. Stav, ktorý tu nie je (zaseknutý zámok), sa ako áno či nie netvrdí.
ZAPNUTE = {"roleta": {"open": True, "opening": True, "closed": False, "closing": False},
           "zamok": {"locked": True, "locking": True, "unlocked": False, "unlocking": False, "open": False, "opening": False}}
PREKLAD = {"roleta": {"zapni": "otvor", "vypni": "zatvor", "zastav": "zastav"}, "zamok": {"zapni": "zamkni", "vypni": "odomkni"}}
BEZ_SLOV = ("open", "closed", "locked", "unlocked")          # povie ich už `zapnuty`
# Rutiny, ktoré spúšťa aj hlas a tlačidlo na stránke domu.
RUTINY = {f"script.{JADRO}rano_vecer_noc": "Dobrú noc", f"script.{JADRO}odchod_odchadzame": "Odchádzame",
          f"script.{JADRO}odchod_prisli": "Prišli sme", f"script.{JADRO}zavlaha_zastav": "Zastaviť závlahu"}
REZIMY = {f"input_boolean.{JADRO}ticho": "Tichý režim", f"input_boolean.{JADRO}dovolenka": "Dovolenka"}
DOHLAD, HLASITOST_BUDIKA = f"sensor.{JADRO}dohlad", f"input_number.{JADRO}budik_hlasitost"
POPLACH = {"plyn": "Uniká plyn", "co": "Oxid uhoľnatý", "dym": "Dym", "voda": "Voda na zemi"}
SPOTREBICE = ("switch", "fan", "humidifier", "input_boolean")
SPUSTANE = ("scene", "script", "button", "input_button")        # ich stav je čas posledného použitia
DNI = ("pondelok", "utorok", "streda", "štvrtok", "piatok", "sobota", "nedeľa")
MESIACE = ("januára", "februára", "marca", "apríla", "mája", "júna", "júla", "augusta", "septembra", "októbra", "novembra",
           "decembra")
MNOZNE = re.compile(r"\b(?:svetlá|svetielka|lampy|lampičky|žiarovky|bodovky|pásy|rolety|žalúzie|závesy|zásuvky)\b", re.I)
OPAKOVANIA = ("raz", "pracovné dni", "každý deň")
DALSIE_BUDIKY = {"": "", "_druhy": ", druhý", "_treti": ", tretí"}      # koncovka označenia v module budik a jej názov
# O zariadení, ktoré neodpovedá, sa posledný stav netvrdí.
NEVIE_SA = {"zapnuty": False, "hodnota": None, "teplota": None, "volba": None, "popis": "neodpovedá"}
SLNKO, KURENIE = "sun.sun", f"sensor.{JADRO}kurenie"
OTVARA_SA = {"door": "dvere", "garage_door": "dvere", "garage": "dvere", "gate": "dvere", "window": "okno", "opening": "okno"}
OTVORENE = ("on", "open", "opening")
# Rovnaké slová hovorí ranný prehľad modulu rano_vecer.
POCASIE = {"clear-night": ("Jasno", "mesiac"), "sunny": ("Slnečno", "slnko"), "partlycloudy": ("Polooblačno", "polojasno"),
           "cloudy": ("Oblačno", "oblak"), "fog": ("Hmla", "hmla"), "rainy": ("Dážď", "dazd"), "pouring": ("Silný dážď", "dazd"),
           "lightning": ("Búrky", "burka"), "lightning-rainy": ("Búrky s dažďom", "burka"), "snowy": ("Sneženie", "sneh"),
           "snowy-rainy": ("Dážď so snehom", "sneh"), "hail": ("Krupobitie", "dazd"), "windy": ("Veterno", "vietor"),
           "windy-variant": ("Veterno a oblačno", "vietor"), "exceptional": ("Výnimočné počasie", None)}
NAJVIAC_UDALOSTI, NAJVIAC_NAZOV = 12, 120
NAJVIAC_NAKUPU = 100
AKURAT = 0.5                                        # o koľko stupňov sa izba smie líšiť od nastavenej teploty
NAJTICHSIE, NAJHLASNEJSIE, KROK = 5, 100, 5         # hlasitosť budíka; rovnaké medze má modul budik
CAS = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)(?::00)?")
# Pevné id ponúk, podľa nich ich hľadajú obrazovky. Iné id sú nepriehľadné a také krátke nikdy nie sú.
TELEVIZOR, HUDBA, HUDBA_STOP, ODTIENE = "televizor", "hudba", "hudba_stop", "odtiene"
SPOLOCNE = ("hudba", "stop", "kurenie")             # ponuky, ktorých povel ide do viacerých zariadení
STAV_HUDBY, STANICE, PUSTI = f"sensor.{JADRO}hudba_stav", f"input_select.{JADRO}hudba_stanica", f"script.{JADRO}hudba_pusti"
DRUHY_HUDBY = {"radio": "Obľúbené rádio", "hudba": "Vaša hudba"}
HLASITOST_HUDBY = (5, 60)                           # v tomto rozsahu sa hudba z obrazovky púšťa; nočný strop drží modul hudba
KROK_HUDBY, NAJVIAC_STANIC, NAJVIAC_ZDROJOV = 10, 40, 30     # o 10 % pridá a uberie aj modul hudba
HRA = ("playing", "buffering")
FAREBNE = {"hs", "xy", "rgb", "rgbw", "rgbww"}      # farebná žiarovka si bielu namieša sama
BIELE = {"Teplá biela": 2700, "Neutrálna biela": 4000, "Studená biela": 6500}
FARBY = {"Červená": 0, "Oranžová": 30, "Žltá": 55, "Zelená": 120, "Tyrkysová": 180, "Modrá": 235, "Fialová": 275, "Ružová": 320}
BIELA_OD, BIELA_DO = 2000, 6500                     # keď žiarovka svoj rozsah nepovie
# Kláves ovládača → (nápis, znak, bity MediaPlayerEntityFeature). Stačí jedna zo skupín bitov, v nej musia byť všetky.
KLAVESY = {"hlasnejsie": ("Hlasnejšie", "plus", (4, 1024)), "tichsie": ("Tichšie", "minus", (4, 1024)),
           "stlmit": ("Stlmiť", "stisit", (8,)), "program_dalej": ("Ďalší program", "hore", (32,)),
           "program_spat": ("Predošlý program", "dolu", (16,)), "prehrat": ("Prehrať alebo pozastaviť", "prehrat", (16385,))}
ZDROJ = 2048                                        # SELECT_SOURCE

NEZNAMY = "Toto zariadenie teraz nevidím. Obnovte, prosím, obrazovku."
NESMIE = "Na toto v tejto domácnosti nemáte právo. Požiadajte jej správcu."
NEVIEM = "Tento povel zariadenie nepozná."
ZLA_HODNOTA = "Tejto hodnote nerozumiem, nič som nezmenila."
ZLY_CAS = "Napíšte, prosím, čas budíka, napríklad 6:30."
BEZ_NAKUPU = "Nákupný zoznam táto domácnosť nemá zapnutý."
BEZ_FARBY = "Toto svetlo farbu meniť nevie."
BEZ_BIELEJ = "Takú bielu toto svetlo nevie. Vyberte, prosím, inú."
TICHO_HUDBY = "Teraz nič nehrá."
NEVIEM_HLASITOST = "Teraz neviem, ako je to nahlas. Nastavte, prosím, hlasitosť priamo."


class ZlyPovel(Exception):
    """Povel sa ani nepošle; text je odpoveď pre človeka."""


@dataclass(frozen=True)
class Kto:
    """Prihlásený. Bez `osoba` je to spoločný tablet: človekom nie je, ovláda a vidí, nič iné nesmie."""
    osoba: str | None
    meno: str
    prava: dict = field(default_factory=dict)       # právo → True, alebo miestnosti, v ktorých platí
    uloha: str | None = None
    spravca: bool = False
    ludia: bool = False                             # smie vidieť, kto je doma, a rodinný kalendár
    profil: str | None = None                       # id človeka v profile domácnosti, podľa neho sa pozná jeho budík

    def smie(self, co: str, kde: str | None = None) -> bool:
        ma = self.prava.get(co, False)
        return ma is True or ma is not False and kde in ma

    @property
    def plny(self) -> bool:
        """Smie všetko v celom dome? Bez plánovania viet má rozhovor len taký človek, AI práva v miestnostiach nepozná."""
        return self.osoba is not None and all(self.prava.get(p) is True for p in PLNE)


TABLET = Kto(None, "Spoločný tablet", {"ovladat": True, "vidiet": True})


@dataclass
class Pohlad:
    """Odpoveď pre jedného človeka. Na serveri ostávajú `ciele`: id prvku → (entita, čo s ním, popis prvku), `zhasni`:
    id zhasnutia miestnosti alebo bytu → svetlá, ktoré smie tento človek zhasnúť, a `ponuky`: id → (druh, …) toho, čo
    prvok alebo ponuka navyše vie (hudba, televízor, odtiene svetla, kúrenie celého bytu)."""
    popis: dict
    stavy: dict
    stena: dict
    ciele: dict
    zhasni: dict = field(default_factory=dict)
    ponuky: dict = field(default_factory=dict)
    merania: dict = field(default_factory=dict)


def znacka(kluc: bytes, text: str) -> str:
    """Nepriehľadné id: po reštarte rovnaké, v inom dome iné a meno entity sa z neho nedá zistiť."""
    return base64.b32encode(hmac.digest(kluc, text.encode(), "sha256")).decode().lower()[:16]


def cislo(x) -> float | None:
    try:
        x = float(x)
        return x if x == x and abs(x) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _na_desatiny(x: float | None) -> float | None:
    return None if x is None else round(x, 1)


def nacitaj_meniny(text: str) -> list:
    """Kalendár mien modulu rano_vecer: jeden text na mesiac, dni oddelené zvislou čiarou."""
    return json.loads(re.search(r"MENINY = (\[.*?\]) %\]", text, re.S)[1])


def den(teraz: datetime) -> str:
    return f"{DNI[teraz.weekday()]} {teraz.day}. {MESIACE[teraz.month - 1]}"


def _spoj(mena: list) -> str:
    return " a ".join(filter(None, (", ".join(mena[:-1]), mena[-1]))) if mena else ""


def _bez_prazdnych(x: dict) -> dict:
    return {k: v for k, v in x.items() if v not in (None, "")}


def _miestny(text, pasmo) -> datetime | None:
    """Čas z Home Assistanta v pásme domácnosti. Deň bez hodiny je jeho polnoc."""
    try:
        if len(text) == 10:
            return datetime.combine(date.fromisoformat(text), time(), pasmo)
        t = datetime.fromisoformat(text)
        return t.astimezone(pasmo) if t.tzinfo else t.replace(tzinfo=pasmo)
    except (TypeError, ValueError):
        return None


def _iso(t: datetime | None) -> str | None:
    return t and t.isoformat(timespec="seconds")


def _svieti(n: int) -> str:
    return "" if not n else "svieti jedno svetlo" if n == 1 else f"svietia {n} svetlá" if n < 5 else f"svieti {n} svetiel"


def _slovom(pocasie: str | None) -> dict:
    text, ikona = POCASIE.get(pocasie, (None, None))
    return _bez_prazdnych({"text": text, "ikona": ikona})


def _tepelne(termostaty: list) -> dict:
    """{izba: akurát, chladno alebo teplo} podľa najchladnejšieho termostatu. Zo starého merania sa nesúdi."""
    rozdiely: dict = {}
    for (rezim, _), izba, s in termostaty:
        if rezim != "off" and "kedy" not in s and None not in (s["hodnota"], s.get("teplota")):
            rozdiely.setdefault(izba, []).append(s["teplota"] - s["hodnota"])
    return {i: "chladno" if min(r) < -AKURAT else "teplo" if min(r) > AKURAT else "akurát" for i, r in rozdiely.items()}


class Dom:
    """`zariadenia` sú z integrácie redimo_domov, `stavy` z Home Assistanta. `kedy(entita)` vráti čas posledného merania v ms,
    `od(entita)` odkedy je otvorená. `predpoved` sú dni od počasia, `udalosti` kalendár → jeho udalosti, keď ho dom prečítal,
    `nakup` veci na nákupnom zozname aj odškrtnuté, None, kým ho nepozná."""

    def __init__(self, profil, kluc: bytes, meniny: list, kedy=lambda eid: None):
        self.profil, self.meniny, self.kedy, self.od, self._kluc = profil, meniny, kedy, lambda eid: None, kluc
        self.inventar, self.ozvania, self.uplny = {}, {}, False
        self.pripomienky = None
        self.zariadenia, self.stavy, self.spojene, self.predpoved, self.udalosti, self.nakup = {}, {}, False, [], {}, None
        self.pocasie, self.kalendare = profil.rola("pocasie.domov"), profil.roly_zoznam("kalendar.rodina")
        self.osobne = {}
        self.archiv = profil.suhlas("dennik_30_dni")
        self._vonku = [e for e in profil.roly_zoznam("pocasie.teplota") if e.startswith("sensor.")]
        self._pritomnost = [(o.meno, o.pritomnost) for o in profil.osoby if o.pritomnost and o.rola != "host"]
        # Čo je na stene a medzi zariadeniami to nie je. Zmena sa má ukázať hneď.
        self.sledovane = {SLNKO, self.pocasie, *self._vonku, *(e for _, e in self._pritomnost)}
        self._dvere = {*profil.roly_zoznam("dvere.vchod"), *profil.roly_zoznam("dvere.garaz")}
        self._nehlasit = {*profil.roly_zoznam("dom.nehlasit"), *profil.roly_zoznam("pocasie.dazd")}
        self._televizory = set(profil.roly_zoznam("tv.televizory"))
        self._rolou = {e: m.id for m in profil.miestnosti for e in (*profil.roly_zoznam(f"svetla.{m.id}"), m.reproduktor) if e}
        self.hudba = {m.reproduktor for m in profil.miestnosti if m.reproduktor and profil.modul("hudba")}
        self._svetla = {e for m in profil.miestnosti for e in profil.roly_zoznam(f"svetla.{m.id}")}
        self._mimo_izby = {e for r in ("chladenie.mraznicka", "chladenie.chladnicka", "pocasie.teplota", "kurenie.kotol")
                           for e in profil.roly_zoznam(r)}

    @property
    def tablet_vidi_ludi(self) -> bool:
        """Kto je doma a rodinný kalendár na spoločnom tablete. Vidí ich aj návšteva, preto to musí správca najprv dovoliť."""
        return self.profil.suhlas("tablet_ludia")

    @property
    def _tv(self) -> str | None:
        """Hlavný televízor, ten má v aplikácii celý ovládač. Obsluhuje ho modul tv."""
        return next(iter(self.profil.roly_zoznam("tv.televizory")), None) if self.profil.modul("tv") else None

    @property
    def planuje(self) -> bool:
        """Písanú vetu najprv naplánuje AI a o povele rozhodne dom podľa práv človeka. Vety členov s menšími právami tým
        prvýkrát odídu k poskytovateľovi AI, preto to musí domácnosť najprv dovoliť."""
        return getattr(self, "rozhovor_povely", False) and self.profil.suhlas("rozhovor_plan")

    def rozhovor(self, kto: Kto) -> bool:
        """Má človek v aplikácii písaný rozhovor? Spoločný tablet nie je človek, nemá ho nikdy."""
        return kto.plny or kto.osoba is not None and self.planuje

    def id(self, text: str) -> str:
        return znacka(self._kluc, text)

    # --- jedno zariadenie ---------------------------------------------------------------------------------

    def _stav(self, eid: str) -> tuple:
        s = self.stavy.get(eid) or {}
        return s.get("state", "unavailable"), s.get("attributes") or {}

    def _dostupny(self, eid: str) -> bool:
        """Kým sa Home Assistant neozýva, nevie sa o žiadnom zariadení nič, hoci posledný stav si pamätáme."""
        stav, a = self._stav(eid)
        neznamy = stav == "unknown" and eid.partition(".")[0] not in SPUSTANE and not a.get("assumed_state")
        return self.spojene and stav != "unavailable" and not neznamy

    def _druh(self, eid: str) -> str | None:
        domena = eid.partition(".")[0]
        if domena == "light" or eid in self._svetla:
            return "svetlo"
        if domena == "media_player":
            return "televizor" if eid in self._televizory or self._stav(eid)[1].get("device_class") == "tv" else "zvuk"
        return {**dict.fromkeys(SPOTREBICE, "spotrebic"), "cover": "roleta", "climate": "kurenie"}.get(domena)

    def _popis(self, eid: str, druh: str) -> dict:
        """Čo sa pri prvku nemení: ponuka a rozsah hodnôt."""
        a, von = self._stav(eid)[1], {}
        if druh == "svetlo":
            mody = set(a.get("supported_color_modes") or ())
            von["jas"] = any(m not in ("onoff", "unknown") for m in mody)
            karta = {"rezimy": [{"id": self.id(f"scena#{eid}#{x}"), "nazov": x, "skupina": "scena", "farby": []}
                                for x in app_volby.sceny(a)]}
            if mody & FAREBNE:
                von["farby"] = karta["farba"] = True
            if biela := self._biela(eid):
                karta["biela"] = list(biela)
            if karta["rezimy"] or len(karta) > 1:
                von["svetlo"] = karta
        elif druh in ("zvuk", "televizor") and self._vie(eid, 4):
            von.update(krok=5, min=0, max=100)
        elif druh == "kurenie":                     # rozsah dovoľuje profil domácnosti, nie termostat
            od, do = self.profil.teplota_hranice()
            von.update(krok=cislo(a.get("target_temp_step")) or 0.5, min=max(od, cislo(a.get("min_temp")) or od),
                       max=min(do, cislo(a.get("max_temp")) or do))
        if MNOZNE.search(self.zariadenia[eid]["nazov"]):
            von["mnozne"] = True
        return von

    def _vie(self, eid: str, vlastnost: int) -> bool:
        return bool(int(self._stav(eid)[1].get("supported_features") or 0) & vlastnost)

    def _odtien(self, a: dict) -> str | None:
        """Ktorý z ponúkaných odtieňov svetlo práve má. Čo sa nepodobá na žiadny, to nie je ani jeden."""
        if a.get("color_mode") == "color_temp" and (k := cislo(a.get("color_temp_kelvin"))):
            x = min(BIELE.values(), key=lambda x: abs(k - x))
            return self.id(f"odtien#biela#{x}") if abs(k - x) <= 0.1 * x else None
        hs = a.get("hs_color")
        if a.get("color_mode") in FAREBNE and isinstance(hs, (list, tuple)) and len(hs) == 2 and (cislo(hs[1]) or 0) >= 50:
            uhol = cislo(hs[0]) or 0
            x = min(FARBY.values(), key=lambda x: abs((uhol - x + 180) % 360 - 180))
            return self.id(f"odtien#farba#{x}") if abs((uhol - x + 180) % 360 - 180) <= 20 else None
        return None

    def _biela(self, eid: str) -> tuple | None:
        """(najteplejšia, najstudenejšia) biela v kelvinoch, ktorú žiarovka vie, None, keď vie len jednu."""
        a = self._stav(eid)[1]
        mody = set(a.get("supported_color_modes") or ())
        if "color_temp" in mody:
            od, do = (cislo(a.get(k)) for k in ("min_color_temp_kelvin", "max_color_temp_kelvin"))
            od, do = round(od or BIELA_OD), round(do or BIELA_DO)
            return (od, do) if 1000 <= od < do <= 20000 else None
        return (BIELA_OD, BIELA_DO) if mody & FAREBNE else None

    def _hlasitost(self, eid: str) -> int | None:
        x = cislo(self._stav(eid)[1].get("volume_level"))
        return None if x is None else round(x * 100)

    def _hra(self, eid: str) -> bool:
        return self._dostupny(eid) and self._stav(eid)[0] in HRA

    def _hodnoty(self, eid: str, druh: str, popis: dict) -> dict:
        """Dnešný stav. Hodnotu, ktorú zariadenie vôbec nemá, neuvádza; tú, ktorú teraz nepovedalo, uvádza ako None."""
        stav, a = self._stav(eid)
        if druh == "svetlo":
            jas = cislo(a.get("brightness")) if stav == "on" else None
            karta = popis.get("svetlo", {})
            efekt = a.get("effect")
            scena = stav == "on" and efekt and str(efekt).lower() not in ("none", "off", "normal")
            ukaz = stav == "on" and not scena
            odtien = {"odtien": self._odtien(a) if ukaz else None, "odtien_ide": ukaz} if popis.get("farby") else {}
            if scena:
                for r in karta.get("rezimy", ()):
                    if r["nazov"] == efekt:
                        odtien.update(rezim=r["id"], zalozka="scena")
            hs = a.get("hs_color")
            if ukaz and karta.get("farba") and a.get("color_mode") in FAREBNE and isinstance(hs, (list, tuple)) and len(hs) == 2:
                if all(cislo(x) is not None for x in hs):
                    odtien["farba"] = [cislo(x) for x in hs]
            if ukaz and karta.get("biela") and a.get("color_mode") == "color_temp" and (k := cislo(a.get("color_temp_kelvin"))):
                odtien["biela"] = round(k)
            return {"zapnuty": stav == "on", **({"hodnota": jas and round(jas / 2.55)} if popis.get("jas") else {}),
                    **odtien}
        if druh in ZAPNUTE:
            return {"popis": "" if stav in BEZ_SLOV else STAV_SLOVOM.get(stav, ""),
                    **({"zapnuty": ZAPNUTE[druh][stav]} if stav in ZAPNUTE[druh] else {}),
                    **({"hodnota": cislo(a.get("current_position"))} if druh == "roleta" and self._vie(eid, 4) else {})}
        if druh == "kurenie":
            robi = {"heating": "kúri", "preheating": "kúri", "cooling": "chladí", "idle": "nekúri"}
            meria = "current_temperature" in a or not self._dostupny(eid)
            return {"zapnuty": stav != "off", "hodnota": cislo(a.get("temperature")),
                    **({"teplota": _na_desatiny(cislo(a.get("current_temperature")))} if meria else {}),
                    "popis": "vypnuté" if stav == "off" else robi.get(a.get("hvac_action"), ""), **self._namerane(eid)}
        if druh in ("zvuk", "televizor"):
            hra, hlasitost = stav in ("playing", "buffering"), cislo(a.get("volume_level"))
            co = [str(a[k]) for k in ("media_artist", "media_title") if a.get(k) and (hra or stav == "paused")]
            return {"zapnuty": hra if druh == "zvuk" else stav not in ("off", "standby", "unavailable", "unknown"),
                    **({"hodnota": None if hlasitost is None else round(hlasitost * 100)} if "max" in popis else {}),
                    "popis": " – ".join(co)}
        return {"zapnuty": stav == "on"}

    def _namerane(self, eid: str) -> dict:
        """Snímač, ktorý mlčí, má pri sebe čas posledného merania. Inak by stará teplota vyzerala ako dnešná."""
        kedy = self.kedy(eid)
        return {"kedy": kedy} if kedy and self._teraz_ms - kedy >= TICHO_MS else {}

    # --- celý dom pre jedného človeka --------------------------------------------------------------------------

    def pohlad(self, kto: Kto, teraz: datetime) -> Pohlad:
        self._teraz_ms = int(teraz.timestamp() * 1000)
        p = Pohlad({"izby": [], "prvky": {}, "akcie": [], "rezimy": []}, {}, {}, {})
        podla_izby: dict = {}
        for eid, z in self.zariadenia.items():
            podla_izby.setdefault(self._rolou.get(eid) or z["izba"], []).append(eid)
        for m in self.profil.miestnosti:
            if kto.smie("vidiet", m.id):
                self._izba(p, kto, m.id, m.nazov, m.kde, podla_izby.get(m.id, ()))
        if kto.smie("vidiet"):                              # čo v Home Assistante nemá priradenú miestnosť
            self._izba(p, kto, None, "Ostatné", "", podla_izby.get(None, ()))
        self._akcie(p, kto)
        self._kurenie_bytu(p, kto)
        self._televizor(p)
        self._odtiene(p)
        self._hudba(p, kto)
        p.popis.update({
            "domacnost": {"nazov": self.profil.nazov, "hlavna": True}, "asistentka": self.profil.asistentka.meno,
            "kamery": bool(self._vidno_kamery(kto)), "rozhovor": self.rozhovor(kto), "budik": bool(self._budiky(kto))})
        if kto.smie("ovladat"):                             # čo má svietiť stále, zhasne len človek, ktorý povie tú miestnosť
            stale = self.profil.roly_zoznam("svetla.nezhasinat")
            p.popis.update(self._zhasnut(p, "dom", [e for svetla in p.zhasni.values() for e in svetla if e not in stale]))
        p.stena = self._stena(p, kto, teraz)
        return p

    def _zhasnut(self, p: Pohlad, kde: str, svetla: list) -> dict:
        """Id, ktoré akciou vypni zhasne tieto svetlá. Bez svetiel nie je čo ponúknuť."""
        if not svetla:
            return {}
        id = self.id(f"zhasni#{kde}")
        p.zhasni[id] = tuple(svetla)
        return {"zhasnut": id}

    def svieti(self, eid: str) -> bool | None:
        """None, keď o svetle teraz nič nevieme."""
        return self._stav(eid)[0] == "on" if self._dostupny(eid) else None

    def _pridaj(self, p: Pohlad, ciel: tuple, izba, druh: str, nazov: str, smie: bool, stav: dict, id_: str | None = None,
                **popis) -> str:
        """`ciel` je (entita, povel); povel má len prvok druhu akcia. `id_` je pevné id, ktoré hľadá obrazovka."""
        id = id_ or self.id("#".join(ciel))
        p.popis["prvky"][id] = {"druh": druh, "nazov": nazov, "izba": izba, "smie": smie, **popis}
        dostupny = self._dostupny(ciel[0])
        if not dostupny:                                    # o rolete a zámku sa ani „nie“ povedať nedá: znelo by to ako odomknuté
            stav = {k: NEVIE_SA[k] for k in stav if k in NEVIE_SA and not (k == "zapnuty" and druh in ZAPNUTE)}
        p.stavy[id] = {"dostupny": dostupny, **{k: v for k, v in stav.items() if v != ""}}
        p.ciele[id] = (*ciel, p.popis["prvky"][id])
        s = self.stavy.get(ciel[0]) or {}
        p.merania[id] = ms(s.get("last_reported") or s.get("last_updated")) if dostupny else 0
        return id

    def _prvky_izby(self, kto: Kto, tu):
        """Zariadenia miestnosti, ktoré ovláda aj hlas a človek ich smie vidieť: (entita, druh)."""
        poradie = {d: i for i, d in enumerate(("svetlo", "roleta", "spotrebic", "kurenie", "televizor", "zvuk"))}
        najdene = [(eid, d) for eid in tu if self.zariadenia[eid]["hlas"] and (d := self._druh(eid))
                   and not eid.partition(".")[2].startswith(JADRO) and kto.smie("vidiet", self.zariadenia[eid]["izba"])]
        return sorted(najdene, key=lambda x: (poradie[x[1]], self.zariadenia[x[0]]["nazov"].lower()))

    def _izba(self, p: Pohlad, kto: Kto, miestnost, nazov: str, kde: str, tu) -> None:
        id, prvky, svetla = self.id(f"izba#{miestnost}"), [], {}

        def kratko(meno: str) -> str:
            bez = re.sub(rf"^{re.escape(nazov)}\b[\s:–-]*", "", meno, flags=re.I) or meno
            return bez[:1].upper() + bez[1:]
        for eid, druh in self._prvky_izby(kto, tu):
            z, popis = self.zariadenia[eid], self._popis(eid, druh)
            smie = kto.smie("kurenie" if druh == "kurenie" else "ovladat", z["izba"])
            if smie and kto.smie("ovladat", z["izba"]) and self._volby(eid):
                popis["moznosti"] = True
            hlavny = TELEVIZOR if eid == self._tv and druh == "televizor" and smie else None
            prvky.append(self._pridaj(p, (eid, ""), id, druh, z["nazov"], smie, self._hodnoty(eid, druh, popis), hlavny,
                                      kratko=kratko(z["nazov"]), **popis))
            if druh == "svetlo":
                svetla[eid] = smie
                if (biela := self._biela(eid)) or popis.get("farby"):
                    p.ponuky[prvky[-1]] = ("svetlo", bool(popis.get("farby")), biela)
        for eid in sorted(tu, key=lambda e: self.zariadenia[e]["nazov"].lower()):
            z = self.zariadenia[eid]
            if not z["ziadosti"] or not kto.smie("citlive", z["izba"]):
                continue
            if eid.startswith("lock."):                     # odomknutie potvrdzuje človek v telefóne, zamknutie ide hneď
                prvky.append(self._pridaj(p, (eid, ""), id, "zamok", z["nazov"], True, self._hodnoty(eid, "zamok", {}),
                                          kratko=kratko(z["nazov"]), potvrdit=True))
                continue
            stav = {"popis": STAV_SLOVOM.get(self._stav(eid)[0], "zapnuté")}
            prvky += [self._pridaj(p, (eid, a), id, "akcia", f"{ZIADOSTI[a]}: {z['nazov']}", True, stav,
                                   kratko=ZIADOSTI[a], potvrdit=a in S_POTVRDENIM) for a in z["ziadosti"]]
        if miestnost is None and not prvky:
            return
        p.popis["izby"].append({"id": id, "nazov": nazov, **_bez_prazdnych({"kde": kde}), "prvky": prvky,
                                **self._zhasnut(p, f"izba#{miestnost}", [e for e, smie in svetla.items() if smie])})
        p.stavy[id] = self._stav_izby([self.svieti(e) for e in svetla], self._teplomery(kto, tu))

    def _volby(self, eid):
        z = self.zariadenia.get(eid)
        if not z or z["citlive"] or not z["hlas"] or not self._dostupny(eid):
            return {}
        von = {}
        for ciel, nazov in z.get("volby", {}).items():
            stav, a = self._stav(ciel)
            if stav == "unavailable" or ciel == eid or self.zariadenia.get(ciel, {}).get("citlive"):
                continue
            if pole := app_volby.moznost(ciel, nazov, stav, a):
                von[self.id(f"volba#{eid}#{ciel}")] = ciel, pole
        return von

    def moznosti(self, p, id):
        if id not in p.ciele or p.ciele[id][2].get("moznosti") is not True:
            raise ZlyPovel(NESMIE)
        return self._volby(p.ciele[id][0])

    def nastav(self, p, id, udaje):
        ciel, pole = self.moznosti(p, id).get(udaje.get("entita"), (None, None))
        x = udaje.get("hodnota")
        if not app_volby.sluzba(pole, x):
            raise ZlyPovel(ZLA_HODNOTA)
        return p.ciele[id][0], "nastav", {"entita": ciel, "hodnota": x}

    def veci(self, teraz, hladane=None):
        """Správcovi iba dostupnosť a čas, nikdy obsah snímačov ani nastavenia."""
        miesta, izby = {}, {m.id: m.nazov for m in self.profil.miestnosti}
        inventar = self.inventar
        uplny = self.uplny and self.spojene
        if not inventar and not self.uplny:
            inventar = {e: dict(z, entity=[e]) for e, z in self.zariadenia.items()}
        for cislo, z in inventar.items():
            ident = self.id("vec#" + cislo)
            if hladane is not None and ident != hladane:
                continue
            entity = z["entity"]
            dostupne = any(self._dostupny(e) for e in entity)
            if any(e not in self.stavy for e in entity):
                uplny = False
            kedy = max((self.kedy(e) or self.ozvania.get(e, 0) for e in entity), default=0)
            vec = {"id": ident, "nazov": z["nazov"], "dostupne": dostupne,
                   "stav": "Dostupné" if dostupne else "Neozýva sa"}
            if 0 < kedy <= teraz.timestamp() * 1000:
                t = datetime.fromtimestamp(kedy / 1000, ZoneInfo(self.profil.casove_pasmo))
                vec["kedy"] = f"Naposledy {t.day}. {t.month}. {t.year} o {t.hour}:{t.minute:02}"
            if not dostupne:
                vec["kedy"] = "Neozýva sa" + (" · " + vec["kedy"] if "kedy" in vec else "")
            if hladane is not None:
                rada = "Skontrolujte napájanie, batériu a spojenie zariadenia." if self.spojene else "Skontrolujte spojenie s domom."
                return dict(vec, ok=True, vety=[] if dostupne else [rada])
            miesto = izby.get(z["izba"], "Ostatné")
            miesta.setdefault(miesto, []).append(vec)
        if hladane is not None:
            raise ZlyPovel(NEZNAMY)
        von = {"miesta": [{"nazov": m, "veci": sorted(v, key=lambda x: x["nazov"].lower())} for m, v in sorted(miesta.items())]}
        if not uplny:
            von["sprava"] = "Zoznam nemusí byť úplný. Skúste to o chvíľu znova."
        return von

    def _stav_izby(self, svetla: list, teplomery: list) -> dict:
        """Bez teplomera sa o teplote nehovorí nič, s teplomerom, ktorý mlčí, je None. O svetlách, ktoré mlčia všetky, tiež nič."""
        teplota = next((x for eid in teplomery if (x := self._teplota(eid))), {"teplota": None}) if teplomery else {}
        if all(s is None for s in svetla):
            return teplota
        n = svetla.count(True)
        return {**teplota, **_bez_prazdnych({"popis": _svieti(n)}), "svieti": n}

    def _teplomery(self, kto: Kto, tu) -> list:
        """Termostat má prednosť pred teplomerom. Mraznička, vonkajší teplomer ani kotol teplotu izby nemerajú a termostat,
        ktorý ju nehlási, tiež nie."""
        return sorted((e for e in tu if e.startswith(("climate.", "sensor.")) and e not in self._mimo_izby
                       and not self.zariadenia[e]["citlive"] and kto.smie("vidiet", self.zariadenia[e]["izba"])
                       and not (e.startswith("climate.") and self._dostupny(e) and "current_temperature" not in self._stav(e)[1])))

    def _teplota(self, eid: str) -> dict | None:
        stav, a = self._stav(eid)
        t = cislo(a.get("current_temperature") if eid.startswith("climate.") else stav)
        return None if t is None or not self._dostupny(eid) else {"teplota": _na_desatiny(t), **self._namerane(eid)}

    def _akcie(self, p: Pohlad, kto: Kto) -> None:
        """Scény, rutiny a režimy celého domu. Vlastný skript domácnosti sa ukáže, keď ho smie spustiť aj hlas."""
        for eid, z in sorted(self.zariadenia.items(), key=lambda x: (x[0] not in RUTINY, x[1]["nazov"].lower())):
            domena, _, meno = eid.partition(".")
            if (domena in SPUSTANE and z["hlas"] and (eid in RUTINY or not meno.startswith(JADRO))
                    and kto.smie("vidiet", z["izba"])):
                p.popis["akcie"].append(self._pridaj(p, (eid, "spusti"), None, "akcia", RUTINY.get(eid, z["nazov"]),
                                                     kto.smie("ovladat", z["izba"]), {}))
        if f"script.{ZAVLAHA_PUSTI}" in self.zariadenia and self.profil.citlive_povolene("ventily") and kto.smie("citlive"):
            p.popis["akcie"].append(self._pridaj(p, (f"script.{ZAVLAHA_PUSTI}", POLEJ), None, "akcia", ZIADOSTI[POLEJ],
                                                 True, {}, potvrdit=True))
        for eid, nazov in REZIMY.items():
            if eid in self.zariadenia and kto.smie("vidiet"):
                smie = kto.osoba is not None and kto.smie("ovladat")
                p.popis["rezimy"].append(self._pridaj(p, (eid, ""), None, "rezim", nazov, smie,
                                                      self._hodnoty(eid, "rezim", {})))

    # --- ponuky: čo sa ovláda z vlastného panelu ----------------------------------------------------------------

    def _ponuka(self, p: Pohlad, id: str, nazov: str, dostupny: bool, ponuka: tuple, **popis) -> str:
        """Prvok bez vlastnej entity. Do `ciele` nepatrí, jeho povely skladá povely_ponuky()."""
        p.popis["prvky"][id] = {"druh": "akcia", "nazov": nazov, "izba": None, "smie": True, **popis}
        p.stavy[id], p.ponuky[id] = {"dostupny": dostupny}, ponuka
        return id

    def _kurenie_bytu(self, p: Pohlad, kto: Kto) -> None:
        """O stupeň teplejšie alebo chladnejšie všade, kde človek kúrenie smie meniť. Spoločný tablet kúrenie nemení a vypnutý
        termostat sa tým nezapne: zapnutie ohrevu potvrdzuje človek."""
        termostaty = tuple(id for id, (eid, _, x) in p.ciele.items() if x["druh"] == "kurenie" and x["smie"]
                           and self._stav(eid)[0] != "off")
        if kto.osoba is None or not termostaty:
            return
        ide = any(p.stavy[id]["dostupny"] for id in termostaty)
        p.popis["kurenie"] = {"akcie": [
            self._ponuka(p, self.id(f"kurenie#{smer}"), f"Všade o stupeň {slovo}", ide, ("kurenie", smer, termostaty),
                         kratko=f"O stupeň {slovo}") for smer, slovo in ((1, "teplejšie"), (-1, "chladnejšie"))]}

    def _televizor(self, p: Pohlad) -> None:
        """Ovládač hlavného televízora: len tlačidlá a zdroje, ktoré televízor v Home Assistante naozaj má."""
        if TELEVIZOR not in p.ciele:
            return
        a = self._stav(p.ciele[TELEVIZOR][0])[1]
        vie = int(cislo(a.get("supported_features")) or 0)
        klavesy = {k: {"nazov": n, "znak": z} for k, (n, z, bity) in KLAVESY.items() if any(vie & b == b for b in bity)}
        zdroje = {self.id(f"tv#{s}"): str(s) for s in (a.get("source_list") or ())[:NAJVIAC_ZDROJOV] if vie & ZDROJ}
        if klavesy or zdroje:
            p.popis["televizor"] = {"klavesy": klavesy, **_bez_prazdnych({"aplikacie": [
                {"id": i, "nazov": s} for i, s in zdroje.items()] or None})}
            p.ponuky[TELEVIZOR] = ("televizor", tuple(klavesy), zdroje)

    def _odtiene(self, p: Pohlad) -> None:
        """Biele a farby na výber, keď človek vidí aspoň jedno farebné svetlo."""
        if not any(x.get("farby") for x in p.popis["prvky"].values()):
            return
        biele = [{"id": self.id(f"odtien#biela#{k}"), "nazov": n, "kelvin": k} for n, k in BIELE.items()]
        farby = [{"id": self.id(f"odtien#farba#{u}"), "nazov": n, "uhol": u} for n, u in FARBY.items()]
        p.popis["odtiene"] = {"biele": biele, "farby": farby}
        p.ponuky[ODTIENE] = ("odtiene", {**{b["id"]: ("biela", b["kelvin"]) for b in biele},
                                         **{f["id"]: ("farba", f["uhol"]) for f in farby}})

    def _hudba(self, p: Pohlad, kto: Kto) -> None:
        """Izby s reproduktorom, ktoré človek smie ovládať a ktoré modul hudba v Home Assistante naozaj obsluhuje."""
        if not self.profil.modul("hudba") or PUSTI not in self.stavy:
            return
        miesta = {self.id(f"hudba#{m.id}"): (m.reproduktor, m) for m in self.profil.miestnosti
                  if m.reproduktor in self.zariadenia and self.zariadenia[m.reproduktor]["hlas"] and kto.smie("ovladat", m.id)}
        if not miesta:
            return
        stanice = [str(s) for s in self._stav(STANICE)[1].get("options") or ()] if self._dostupny(STANICE) else []
        stanice = stanice[:NAJVIAC_STANIC]
        druhy = {self.id(f"hudba#co#{d}"): (d, "") for d in DRUHY_HUDBY}
        vyber = {self.id(f"hudba#stanica#{s}"): ("radio", s) for s in stanice}
        p.popis["hudba"] = {"kde": [{"id": i, "nazov": m.nazov} for i, (_, m) in miesta.items()],
                            "co": [{"id": i, "nazov": DRUHY_HUDBY[d]} for i, (d, _) in druhy.items()],
                            **_bez_prazdnych({"stanice": [{"id": i, "nazov": s} for i, (_, s) in vyber.items()] or None}),
                            "hlasitost": list(HLASITOST_HUDBY)}
        p.ponuky[HUDBA] = ("hudba", miesta, {**druhy, **vyber})
        hraju = tuple(rep for rep, _ in miesta.values() if self._hra(rep))
        self._ponuka(p, HUDBA_STOP, "Zastaviť hudbu", bool(hraju), ("stop", hraju))

    def povely_ponuky(self, p: Pohlad, id: str, akcia: str, udaje: dict) -> list:
        """[(entita, povel, hodnota)] pre hudbu, jej zastavenie alebo kúrenie celého bytu. Práva zúžil už pohľad, znova ich
        posúdi integrácia pri každom povele."""
        druh, *ma = p.ponuky[id]
        if druh == "hudba":
            return self._povely_hudby(*ma, akcia, udaje)
        if akcia != "spusti":
            raise ZlyPovel(NEVIEM)
        if druh == "stop":
            if not ma[0]:
                raise ZlyPovel(TICHO_HUDBY)
            return [(rep, "hudba_vypni", None) for rep in ma[0]]
        smer, termostaty, povely = *ma, []
        for t in termostaty:
            eid, _, x = p.ciele[t]
            teraz = p.stavy[t].get("hodnota") if p.stavy[t]["dostupny"] else None
            if teraz is not None and (nova := min(x["max"], max(x["min"], teraz + smer))) != teraz:
                povely.append((eid, "teplota", nova))
        if not povely:
            raise ZlyPovel("Teplotu teraz nemám kde zmeniť: termostaty neodpovedajú alebo sú už na kraji.")
        return povely

    def _povely_hudby(self, miesta: dict, druhy: dict, akcia: str, udaje: dict) -> list:
        hraju = [rep for rep, _ in miesta.values() if self._hra(rep)]
        if akcia == "pust":
            rep, m = miesta.get(udaje.get("kde"), (None, None))
            if rep is None or udaje.get("co") not in druhy:
                raise ZlyPovel(NEZNAMY)
            if not self._dostupny(rep):
                raise ZlyPovel(f"Reproduktor {m.kde} neodpovedá. Skúste, prosím, inú miestnosť.")
            co, stanica = druhy[udaje["co"]]
            povely = [(rep, "hudba_pust", {"co": co, "stanica": stanica})]
            if udaje.get("hodnota", "") != "":              # hlasitosť až po pustení, nočný strop pritom drží modul hudba
                povely.append((rep, "hudba_hlasitost", round(_v_rozsahu(udaje["hodnota"], *HLASITOST_HUDBY))))
            return povely
        if akcia not in ("tichsie", "hlasnejsie", "dalsia"):
            raise ZlyPovel(NEVIEM)
        if not hraju:
            raise ZlyPovel(TICHO_HUDBY)
        if akcia == "dalsia":                               # modul prepne naraz všetko, čo hrá to isté
            return [(hraju[0], "hudba_dalsia", None)]
        if any(self._hlasitost(rep) is None for rep in hraju):
            raise ZlyPovel(NEVIEM_HLASITOST)
        povely = [(rep, "hudba_hlasitost", nova) for rep in hraju if (nova := _krok_hudby(self._hlasitost(rep), akcia)) is not None]
        if not povely:
            raise ZlyPovel("Hudba je už na kraji. Viac sa to nedá.")
        return povely

    # --- čo je stále na očiach ------------------------------------------------------------------------------------

    def _stena(self, p: Pohlad, kto: Kto, teraz: datetime) -> dict:
        mena = self.meniny[teraz.month - 1].split("|")[teraz.day - 1] if self.meniny else ""
        von = {"den": den(teraz), "meniny": _spoj([m for m in mena.split(",") if m]), "dom_ide": self.spojene,
               "pripaja": not self.spojene, "pozor": self._pozor(kto)}
        alarmy = [e for e, z in self.zariadenia.items()
                  if e.startswith("alarm_control_panel.") and kto.smie("citlive", z["izba"])]
        if alarmy:
            stavy = {self._stav(e)[0] if self._dostupny(e) else None for e in alarmy}
            von["alarm"] = ("poplach" if "triggered" in stavy else None if None in stavy else
                            "vypnuty" if stavy == {"disarmed"} else "zapnuty")
        von |= {**self._slnko(teraz), **self._pocasie(teraz), **self._kurenie(p), **self._otvorene(kto, teraz),
                **self._stav_hudby(p), **self._budik_steny(kto, teraz)}
        if kto.ludia if kto.osoba is not None else self.tablet_vidi_ludi:
            von |= self._doma()
            if kto.osoba or self._stav("input_boolean.redimo_domov_hostia")[0] != "on":
                von |= self._plan(teraz, kto)
        elif kto.osoba in self.osobne:
            von |= self._plan(teraz, kto)
        if self.profil.modul("nakup") and kto.smie("ovladat"):
            treba = [v for v in self.nakup or () if v.get("status") == "needs_action"][:NAJVIAC_NAKUPU]
            von["nakup"] = [{"id": self._id_nakupu(v), "text": str(v.get("summary") or "")[:NAJVIAC_NAZOV]} for v in treba
                            ] if self.spojene and self.nakup is not None else None
        if self.spojene and (kto.smie("budik") or kto.smie("vidiet")):
            von["hodiny"] = self.hodiny(kto, teraz)
        return von

    def casovace(self, kto: Kto, teraz: datetime) -> list:
        if not self.spojene or not self.profil.modul("casovac"):
            return []
        izby = {m.id: m.nazov for m in self.profil.miestnosti}
        bezia = self._stav("sensor.redimo_domov_casovac")[1].get("bezia")
        von = []
        for c in bezia[:12] if isinstance(bezia, list) else ():
            if not isinstance(c, dict) or type(c.get("id")) is not int or type(c.get("kedy")) is not int:
                continue
            kde, komu = c.get("izba"), c.get("osoba")
            if (not isinstance(kde, str) or not isinstance(komu, str) or komu and komu != kto.profil
                    or not kto.smie("vidiet", kde or None) or c["kedy"] <= teraz.timestamp()):
                continue
            von.append({"id": str(c["id"]), "nazov": str(c.get("nazov") or "Minútka")[:80],
                        "kde": izby.get(kde, ""), "koniec": c["kedy"] * 1000})
        return von

    def hodiny(self, kto: Kto, teraz: datetime) -> dict:
        budiky, pripomienky, uplne = [], [], True
        if self.profil.modul("budik") and (zoznam := self._budiky(kto)):
            for b in self.budik(kto)["riadky"]:
                ma = self._nastavene(zoznam[b["id"]][0]) if b["zapnuty"] else None
                budiky.append({**{k: b[k] for k in ("id", "nazov", "cas", "zapnuty")},
                               "dni": ma[0] if ma else "", "termin": _kedy(ma[2]) if ma else ""})
        if self.profil.modul("pamat") and kto.ludia and kto.smie("vidiet"):
            uplne = self.pripomienky is not None and len(self.pripomienky) <= 100
            for u in (self.pripomienky or [])[:100]:
                if not isinstance(u, dict) or not (t := _miestny(u.get("due"), teraz.tzinfo)):
                    uplne = False
                    continue
                if u.get("status") != "needs_action" or u.get("osoba") and u["osoba"] != kto.profil:
                    continue
                pripomienky.append({"kedy": t.isoformat(), "komu": kto.meno if u.get("osoba") else "domácnosť",
                                    "text": str(u.get("summary") or "")[:250]})
        casovace = self.casovace(kto, teraz)
        return {"budiky": budiky, "casovace": casovace, "pripomienky": sorted(pripomienky, key=lambda x: x["kedy"]),
                "uplne": uplne, "zrusit": bool(casovace and kto.osoba and kto.smie("ovladat"))}

    def _id_nakupu(self, vec: dict) -> str:
        return self.id(f"nakup#{vec.get('uid')}")

    def povel_nakupu(self, kto: Kto, udaje: dict) -> tuple:
        """(entita, povel, hodnota) pre integráciu. Nákup je spoločný, mení ho, kto ovláda celý dom."""
        if not self.profil.modul("nakup") or not kto.smie("ovladat"):
            raise ZlyPovel(NESMIE if self.profil.modul("nakup") else BEZ_NAKUPU)
        akcia, text = udaje.get("akcia"), " ".join(udaje.get("text", "").split())
        if akcia == "pridaj":
            if not text:
                raise ZlyPovel("Napíšte, prosím, čo treba kúpiť.")
            return NAKUP, "nakup_pridaj", text[:500]
        uid = next((v["uid"] for v in self.nakup or () if self._id_nakupu(v) == udaje.get("id")), None)
        if akcia not in ("kupene", "spat") or uid is None:
            raise ZlyPovel(NEVIEM if uid else "Túto vec už na zozname nevidím. Obnovte, prosím, obrazovku.")
        return NAKUP, f"nakup_{akcia}", uid

    # Každá z týchto častí vráti {meno poľa: údaj}, alebo {}, keď dom také nič nemá alebo by o tom teraz nehovoril pravdu.

    def _slnko(self, teraz: datetime) -> dict:
        a = self._stav(SLNKO)[1] if self._dostupny(SLNKO) else {}
        casy = {"vychod": "next_rising", "zapad": "next_setting"}
        return {"slnko": {k: _iso(_miestny(a.get(v), teraz.tzinfo)) for k, v in casy.items()}} if SLNKO in self.stavy else {}

    def _pocasie(self, teraz: datetime) -> dict:
        """Vonku meria radšej vlastný snímač. Snímač, ktorý hodiny mlčí, nahradí údaj z predpovede."""
        vonku = [e for e in self._vonku if e in self.stavy]
        if not vonku and self.pocasie not in self.stavy:
            return {}
        pred = cislo(self._stav(self.pocasie)[1].get("temperature")) if self._dostupny(self.pocasie) else None
        merane = [_na_desatiny(t) for e in vonku if self._dostupny(e)
                  and (t := cislo(self._stav(e)[0])) is not None and -60 <= t <= 60
                  and (kedy := self.kedy(e)) is not None and 0 <= teraz.timestamp() * 1000 - kedy <= 1_800_000
                  and (pred is None or abs(t - pred) <= 12)]
        if self.pocasie not in self.stavy or not self._dostupny(self.pocasie):
            return {"pocasie": {"teplota": merane[0] if merane else None}}
        stav, a = self._stav(self.pocasie)
        von = {**_slovom(stav), "teplota": merane[0] if merane else _na_desatiny(cislo(a.get("temperature")))}
        if "apparent_temperature" in a:
            von["pocitova"] = _na_desatiny(cislo(a["apparent_temperature"]))
        for kedy, den_ in (("dnes", teraz.date()), ("zajtra", teraz.date() + timedelta(days=1))):
            f = next((f for f in self.predpoved if (t := _miestny(f.get("datetime"), teraz.tzinfo)) and t.date() == den_), None)
            if f:
                von[kedy] = {**_slovom(f.get("condition")), **_bez_prazdnych({
                    "min": _na_desatiny(cislo(f.get("templow"))), "max": _na_desatiny(cislo(f.get("temperature"))),
                    "zrazky": cislo(f.get("precipitation_probability"))})}
        return {"pocasie": von}

    def _kurenie(self, p: Pohlad) -> dict:
        """Čo robí kúrenie v miestnostiach, ktoré človek vidí. Klimatizácia, ktorá len chladí, medzi kúrenie nepatrí."""
        ma = [(eid, popis["izba"], p.stavy[id]) for id, (eid, _, popis) in p.ciele.items() if popis["druh"] == "kurenie"
              and {"heat", "heat_cool", "auto"} & set(self._stav(eid)[1].get("hvac_modes") or ["heat"])]
        if not ma or not self.spojene:
            return {"kurenie": None} if ma else {}
        kde = {i["id"]: i.get("kde", "") for i in p.popis["izby"]}

        def veta(zaciatok: str, izby: list) -> str:
            miesta = _spoj([kde[i] for i in dict.fromkeys(izby) if kde[i]])
            return f"{zaciatok} {miesta}".strip() + "." if izby else ""
        zive = [(self._stav(eid), izba, s) for eid, izba, s in ma if s["dostupny"]]
        kuri = [izba for (_, a), izba, _ in zive if a.get("hvac_action") in ("heating", "preheating")]
        vie_sa = all(stav == "off" or a.get("hvac_action") for (stav, a), _, _ in zive)         # nie každá hlavica povie, či hreje
        stav = "porucha" if not zive else "kúri" if kuri else "nekúri" if vie_sa else ""
        mlcia = [izba for _, izba, s in ma if not s["dostupny"]]
        otvorene = self._stav(KURENIE)[1].get("okna") or {}
        okna = [i for m, od in otvorene.items() if od and (i := self.id(f"izba#{m}")) in {izba for _, izba, _ in zive}]
        vety = (veta("Kúri sa", kuri) or ("Nekúri sa." if stav == "nekúri" else ""), veta("Termostat neodpovedá", mlcia))
        return {"kurenie": {**_bez_prazdnych({"stav": stav, "veta": " ".join(filter(None, vety)),
                                              "pauza": veta("Pre otvorené okno sa nekúri", okna)}), "izby": _tepelne(zive)}}

    def _otvorene(self, kto: Kto, teraz: datetime) -> dict:
        """Otvorené dvere a okná. Bránu na diaľku vidí len ten, kto o ňu smie žiadať, obyčajný snímač každý, kto vidí miestnosť."""
        druhy = {e: "dvere" if e in self._dvere else OTVARA_SA[trieda] for e in self.zariadenia
                 if e.startswith(("binary_sensor.", "cover.")) and e not in self._nehlasit
                 and (trieda := self._stav(e)[1].get("device_class")) in OTVARA_SA}
        vidi = [e for e in druhy if kto.smie("citlive" if (z := self.zariadenia[e])["citlive"] else "vidiet", z["izba"])]
        if not vidi or not self.spojene:
            return {}
        vidi.sort(key=lambda e: (druhy[e], self.zariadenia[e]["nazov"].lower()))
        return {"otvorene": [{"id": self.id(f"otvorene#{e}"), "nazov": self.zariadenia[e]["nazov"], "druh": druhy[e],
                              "od": _iso(_miestny(self.od(e), teraz.tzinfo))} for e in vidi if self._stav(e)[0] in OTVORENE]}

    def _stav_hudby(self, p: Pohlad) -> dict:
        """Čo hrá v izbách z ponuky hudby. Keď reproduktor neodpovedá, povie to namiesto toho, aby tlačidlo nerobilo nič."""
        if HUDBA not in p.ponuky:
            return {}
        if not self.spojene:
            return {"hudba": None}
        miesta, nase = p.ponuky[HUDBA][1], self._stav(STAV_HUDBY)[1].get("prehravace") or {}
        mrtve = {i: f"Reproduktor {m.kde} neodpovedá." for i, (rep, m) in miesta.items() if not self._dostupny(rep)}
        hraju = [(rep, m) for rep, m in miesta.values() if self._hra(rep)]
        von = {"dostupny": len(mrtve) < len(miesta), "zapnuty": bool(hraju), "text": TICHO_HUDBY}
        if hraju:
            a, h = self._stav(hraju[0][0])[1], self._hlasitost(hraju[0][0])
            co = " – ".join(str(a[k]) for k in ("media_artist", "media_title") if a.get(k)) or "hudba"
            von |= {"text": f"Hrá: {co} · {_spoj([m.kde for _, m in hraju])}", "kratko": co, "hodnota": h,
                    "hlasnejsie": _krok_hudby(h, "hlasnejsie"), "tichsie": _krok_hudby(h, "tichsie"),
                    "dalsia": any(rep in nase for rep, _ in hraju), "neznamy": any(rep not in nase for rep, _ in hraju)}
        if mrtve:
            von["radio_zakaz"] = mrtve
        if len(mrtve) == len(miesta):
            von["zakaz"] = next(iter(mrtve.values())) if len(mrtve) == 1 else "Reproduktory neodpovedajú."
        return {"hudba": von}

    def _patri(self, kto: Kto, oznacenie: str) -> bool | None:
        """Budík s menom patrí tomu človeku, bez mena izbe, a tak každému, kto ho v nej smie meniť. None, keď sa to nevie."""
        pre = f"input_text.{JADRO}budik_pre_{oznacenie}"
        if pre not in self.stavy:
            return True
        if not self._dostupny(pre):
            return None
        meno, o = self._stav(pre)[0].strip().casefold(), kto.profil and self.profil.osoba(kto.profil)
        return not meno or meno in {x.casefold() for x in (kto.meno, *((o.meno, o.oslovenie) if o else ())) if x}

    def _budik_steny(self, kto: Kto, teraz: datetime) -> dict:
        """Kedy zazvoní budík tohto človeka. Cudzí budík na jeho stene nie je a neznámy čas je prázdny údaj, nie odhad."""
        casy, jeho = [], False
        for oznacenie, *_ in self._budiky(kto).values():
            if (patri := self._patri(kto, oznacenie)) is False:
                continue
            ma = self._nastavene(oznacenie)
            if ma is not None and ma[0] not in OPAKOVANIA:  # vypnutý nezazvoní, nech je čí chce
                jeho = jeho or patri
                continue
            kedy = _miestny(ma[2], teraz.tzinfo) if ma and patri else None
            if kedy is None:
                return {"budik": None}
            casy.append((kedy, ma[2]))
        if casy:
            kedy, text = min(casy)
            return {"budik": {"veta": f"Budík zazvoní {_kedy(text)}.", "kedy": _iso(kedy)}}
        return {"budik": {"veta": "Budík nie je zapnutý.", "kedy": None}} if jeho else {}

    def _doma(self) -> dict:
        ludia = [{"meno": meno, "doma": self._stav(e)[0] in ("home", "on") if self._dostupny(e) else None}
                 for meno, e in self._pritomnost]
        return {"doma": ludia} if ludia else {}

    def _plan(self, teraz: datetime, kto: Kto = TABLET) -> dict:
        """Osobný zdroj sa vyberá výhradne podľa overeného člena."""
        if not self.spojene or not self.udalosti:
            return {}
        koniec, udalosti = _miestny((teraz.date() + timedelta(days=2)).isoformat(), teraz.tzinfo), set()
        vlastny = self.osobne.get(kto.osoba) if kto.osoba else None
        zdroje = self.kalendare if kto.ludia or kto.osoba is None and self.tablet_vidi_ludi else ()
        for e, u in ((e, u) for e in (*zdroje, *((vlastny,) if vlastny else ())) for u in self.udalosti.get(e, ())[:500]):
            if not isinstance(u, dict) or e != vlastny and skryt_udalost(u):
                continue
            od, do = (_miestny(u.get(k), teraz.tzinfo) for k in ("start", "end"))
            if od and do and od < koniec and (do > teraz or od >= teraz):
                nazov = " ".join(str(u.get("summary") or "").split())[:NAJVIAC_NAZOV] or "Udalosť bez názvu"
                udalosti.add((od, len(u["start"]) != 10, nazov, do, e == vlastny))
        return {"plan": [{"od": _iso(od), "do": _iso(do), "nazov": nazov, **({} if hodina else {"cely": True}),
                          **({"osobne": True} if moje else {})}
                         for od, hodina, nazov, do, moje in sorted(udalosti)[:NAJVIAC_UDALOSTI]]}

    def udrzba(self) -> dict:
        """Len známe nálezy údržby. Poplachy, chladenie a otázky majú vlastnú cestu."""
        druhy = {"bateria": "Slabá batéria", "stoji": "Údaj sa nemení", "ticho": "Zariadenie sa neozýva",
                 "tyzden": "Týždeň bez údaja", "nikdy": "Zatiaľ bez údaja"}
        nalezy = self._stav(DOHLAD)[1].get("udrzba")
        von = {}
        for n in nalezy[:200] if isinstance(nalezy, list) else ():
            if not isinstance(n, (list, tuple)) or len(n) != 3 or not all(isinstance(x, str) for x in n):
                continue
            kluc, druh, meno = n
            if (druh in druhy and kluc.partition(" ")[0] in ("bateria", "stoji", "ticho")
                    and len(kluc) <= 300 and not kluc.endswith(" *") and "?" not in meno):
                von[self.id("udrzba#" + kluc)] = kluc, f"{druhy[druh]} – {meno}"[:300]
        return von

    def _pozor(self, kto: Kto) -> list:
        """Nebezpečenstvo, ktoré práve hlási modul dohľadu."""
        von = []
        for eid, x in (self._stav(DOHLAD)[1].get("poplachy") or {}).items():
            if self._stav(eid)[0] == "on" and kto.smie("vidiet", (self.zariadenia.get(eid) or {}).get("izba")):
                co, kde = POPLACH.get(x.get("druh"), "Nebezpečenstvo"), str(x.get("kde") or "").strip(" ,")
                von.append({"id": self.id(f"pozor#{eid}"), "text": f"{co}{' ' + kde if kde else ''}.", "kratko": co,
                            "kriticke": True})
        return von

    # --- kamery ------------------------------------------------------------------------------------------------------

    def _vidno_kamery(self, kto: Kto) -> list:
        return [e for e in self.profil.roly_zoznam("kamery.zoznam")
                if self.profil.modul("kamery") and e in self.zariadenia and kto.smie("kamery", self.zariadenia[e]["izba"])]

    def _bateriova(self, eid: str) -> bool:
        if eid in self.profil.roly_zoznam("kamery.bateriove") or self._stav(eid)[1].get("battery_level") is not None:
            return True
        return any(eid in z["entity"] and any(self._stav(e)[1].get("device_class") == "battery" for e in z["entity"])
                   for z in self.inventar.values())

    def _obraz(self, eid: str) -> str | None:
        if self.profil.suhlas("obraz_kamery") and self._dostupny(eid) and re.fullmatch(r"camera\.[a-z0-9_]+", eid):
            return "/app/snimka/" + self.id("kamera:" + eid)

    def kamera(self, kto: Kto, cesta: str) -> str | None:
        return next((e for e in self._vidno_kamery(kto) if self._obraz(e) == cesta), None)

    def kamery(self, kto: Kto) -> list:
        return [{"nazov": self.zariadenia[e]["nazov"], "dom": self.profil.nazov, "ide": self._dostupny(e),
                 "stav": "Kamera ide." if self._dostupny(e) else "Kamera neodpovedá.",
                 "bateria": self._bateriova(e), "obraz": self._obraz(e)} for e in self._vidno_kamery(kto)]

    def pri_dverach(self, kto: Kto, teraz: int) -> dict | None:
        if not (self.spojene and self.profil.suhlas("osoba_pri_dverach") and self.profil.suhlas("obraz_kamery")):
            return None
        # Pri vlastnom príchode alebo odchode sa stav telefónu môže zmeniť aj chvíľu po snímači.
        pohyb = [ms(self.stavy.get(e, {}).get("last_changed")) for _, e in self._pritomnost]
        pohyb.extend(ms(self._stav(e)[1].get("last_triggered")) for e in RUTINY if "odchod_" in e)
        kamery = self.profil.roly_zoznam("kamery.zoznam")
        vidno = self._vidno_kamery(kto)
        najnovsia = None
        for snimac in self.profil.roly_zoznam("kamery.osoby"):
            stav = self.stavy.get(snimac, {})
            cas = stav.get("last_changed")
            kedy = ms(cas)
            if (stav.get("state") != "on" or not 0 <= teraz - kedy < 90000
                    or any(abs(t - kedy) < 90000 for t in pohyb)):
                continue
            izba = self.zariadenia.get(snimac, {}).get("izba")
            spolocne = {e for z in self.inventar.values() if snimac in z["entity"] for e in z["entity"] if e in kamery}
            moznosti = list(spolocne) or [e for e in kamery if not izba or self.zariadenia.get(e, {}).get("izba") == izba]
            if len(moznosti) != 1 or moznosti[0] not in vidno:
                continue
            e = moznosti[0]
            if not self._bateriova(e) and (obraz := self._obraz(e)) and (not najnovsia or kedy > ms(najnovsia["kedy"])):
                m = self.profil.miestnost(izba)
                najnovsia = {"kedy": cas, "kde": m.kde if m else "pri dverách", "obraz": obraz, "stranka": None}
        return najnovsia

    # --- budík --------------------------------------------------------------------------------------------------------

    def _reproduktory(self):
        """(označenie budíka v module, miestnosť alebo None, koncovka). V jednej izbe môže mať budík viac ľudí, preto sú tri."""
        for e in self.profil.roly_zoznam("budik.reproduktor"):
            m = next((m for m in self.profil.miestnosti if m.reproduktor == e), None)
            id = m.id if m else "r_" + e.partition(".")[2]
            for ktory in DALSIE_BUDIKY:
                yield id + ktory, m or self.profil.miestnost((self.zariadenia.get(e) or {}).get("izba")), ktory

    def _budiky(self, kto: Kto) -> dict:
        """{id: (označenie v module, miestnosť, koncovka)} budíkov, na ktoré má človek právo: v celom dome, inak v svojich izbách."""
        if kto.osoba is None or not kto.smie("budik"):
            return {}
        return {self.id(f"budik#{oznacenie}"): (oznacenie, m, ktory) for oznacenie, m, ktory in self._reproduktory()
                if m and kto.smie("ovladat", m.id) and f"input_datetime.{JADRO}budik_cas_{oznacenie}" in self.stavy}

    def _nastavene(self, oznacenie: str) -> tuple | None:
        """(opakovanie, čas, najbližšie zvonenie) alebo None, keď budík teraz neodpovedá."""
        entity = [f"input_{co}_{oznacenie}" for co in (
            f"select.{JADRO}budik_opakovanie", f"datetime.{JADRO}budik_cas", f"datetime.{JADRO}budik_najblizsie")]
        return tuple(self._stav(e)[0] for e in entity) if all(self._dostupny(e) for e in entity[:2]) else None

    def zvonenia(self) -> list:
        """Kedy zazvonia zapnuté budíky domu, v sekundách od roku 1970."""
        budiky = [ma for oznacenie, *_ in self._reproduktory() if (ma := self._nastavene(oznacenie)) and ma[0] in OPAKOVANIA]
        return [t.timestamp() for ma in budiky if (t := _miestny(ma[2], ZoneInfo(self.profil.casove_pasmo)))]

    def _hlasitost_budika(self) -> int | None:
        x = cislo(self._stav(HLASITOST_BUDIKA)[0]) if self._dostupny(HLASITOST_BUDIKA) else None
        return None if x is None else round(x)

    def nastavene_budiky(self) -> dict:
        """{označenie: (čas HH:MM, opakovanie)} budíkov domu, ktoré práve odpovedajú."""
        return {oznacenie: (ma[1][:5], ma[0]) for oznacenie, *_ in self._reproduktory() if (ma := self._nastavene(oznacenie))}

    def budik(self, kto: Kto, zmeny: dict | None = None) -> dict:
        """`zmeny` sú {označenie: (meno, čas, opakovanie)} poslednej zmeny z aplikácie. Meno sa ukáže, len kým je budík zapnutý
        presne tak, ako ho ten človek nastavil; zmenu odinakiaľ (hlas, Home Assistant) by inak pripísalo jemu."""
        riadky, vety, nahlas, volne = [], [], self._hlasitost_budika(), set()
        for id, (oznacenie, m, ktory) in self._budiky(kto).items():
            ma = self._nastavene(oznacenie)
            opakovanie, cas, zvoni = ma or (None, "", "")
            zapnuty, zvoni = opakovanie in OPAKOVANIA if ma else None, _kedy(zvoni)
            # Ďalší budík izby sa ukáže, až keď je zapnutý alebo sú zapnuté všetky pred ním. Bez toho by ho nebolo ako pridať.
            zaklad, pre = oznacenie.removesuffix(ktory), f"input_text.{JADRO}budik_pre_{oznacenie}"
            if ktory and not zapnuty and (zaklad in volne or not ma):
                continue
            if not zapnuty:
                volne.add(zaklad)
            meno = self._stav(pre)[0] if zapnuty and self._dostupny(pre) else ""
            nazov = m.nazov + (f", {meno}" if meno else DALSIE_BUDIKY[ktory])
            riadky.append({"id": id, "nazov": nazov, "pole": f"cas_{id}", "cas": cas[:5] if CAS.fullmatch(cas) else None,
                           "zapnuty": zapnuty, "mozno": bool(ma)})
            zmena = (zmeny or {}).get(oznacenie)
            if zapnuty and zmena and zmena[1:] == (cas[:5], opakovanie):
                riadky[-1]["zmenil"] = zmena[0]
            if not ma:
                vety.append(f"{nazov}: budík teraz neodpovedá.")
            elif zapnuty:
                vety.append(f"{nazov}: {opakovanie}{', zazvoní ' + zvoni if zvoni else ''}.")
        stav = hashlib.sha256(json.dumps([riadky, vety, nahlas], ensure_ascii=False).encode()).hexdigest()[:16]
        von = {"veta": " ".join(vety) or "Žiadny budík nie je zapnutý.", "verzia": 1, "budik_stav": stav,
               "smie": bool(riadky) and self.spojene, "riadky": riadky}
        if riadky and HLASITOST_BUDIKA in self.stavy:       # je spoločná pre všetky budíky, mení ju len ten, kto ovláda celý dom
            smie = kto.smie("ovladat")
            von["hlasitost"] = None if nahlas is None else {
                "teraz": f"{nahlas} %", "tichsie": smie and nahlas > NAJTICHSIE, "hlasnejsie": smie and nahlas < NAJHLASNEJSIE}
        return von

    def povely_budika(self, kto: Kto, udaje: dict) -> list:
        """[(miestnosť, povel, hodnota)] pre integráciu."""
        akcia, izby, teraz = udaje.get("akcia", ""), self._budiky(kto), self.budik(kto)
        if akcia in ("tichsie", "hlasnejsie") and teraz.get("hlasitost"):
            if not teraz["hlasitost"][akcia]:
                raise ZlyPovel("Budík je už na kraji. Viac sa to nedá." if kto.smie("ovladat") else NESMIE)
            nova = self._hlasitost_budika() + (KROK if akcia == "hlasnejsie" else -KROK)
            return [("", "budik_hlasitost", min(NAJHLASNEJSIE, max(NAJTICHSIE, nova)))]
        # Obrazovka môže ešte ukazovať riadok, ktorý sa medzitým skryl, preto rozhodujú budíky domu, nie riadky poslednej odpovede.
        nastavene = {id: ma for id, b in izby.items() if (ma := self._nastavene(b[0]))}
        casy = {id: ma[1][:5] if CAS.fullmatch(ma[1]) else None for id, ma in nastavene.items()}
        if akcia == "ulozit":
            poslane = [id for id in izby if f"cas_{id}" in udaje]
            if not poslane:
                raise ZlyPovel(ZLY_CAS)
            nove = {id: _cas(udaje[f"cas_{id}"]) for id in poslane if id in casy}
            if len(poslane) > 1:                            # aplikácia pošle všetky riadky, vypnutý budík tým zapnúť nechceme
                nove = {id: cas for id, cas in nove.items() if cas != casy[id]}
            return [self._nastav(izby[id], cas) for id, cas in nove.items()]
        id, _, co = akcia.rpartition("_")
        if id not in izby or co not in ("zapni", "vypni"):
            raise ZlyPovel(NEVIEM)
        if co == "vypni":
            return [(izby[id][1].id, "budik_zrus", {"budik": izby[id][0]})]
        return [self._nastav(izby[id], _cas(casy.get(id) or ""))]

    def _nastav(self, budik: tuple, cas: str) -> tuple:
        """Zmena času nesmie z budíka na pracovné dni urobiť budík na raz."""
        opakovanie = (self._nastavene(budik[0]) or ("",))[0]
        return budik[1].id, "budik_nastav", {"cas": cas, "opakovanie": opakovanie if opakovanie in OPAKOVANIA else "raz",
                                             "budik": budik[0]}


def _cas(text: str) -> str:
    m = CAS.fullmatch(text.strip())
    if m is None:
        raise ZlyPovel(ZLY_CAS)
    return f"{int(m[1]):02}:{m[2]}"


def _krok_hudby(h: int | None, akcia: str) -> int | None:
    """Hlasitosť o krok hlasnejšie alebo tichšie, None, keď sa nevie alebo už ďalej nejde."""
    if h is None:
        return None
    if akcia == "hlasnejsie":
        return min(100, h + KROK_HUDBY) if h < 100 else None
    return max(HLASITOST_HUDBY[0], h - KROK_HUDBY) if h > HLASITOST_HUDBY[0] else None


def _kedy(text: str) -> str:
    """„24. 12. o 6:30“ z času, ktorý si budík pamätá."""
    try:
        t = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ""
    return f"{t.day}. {t.month}. o {t.hour}:{t.minute:02}"


# --- povel z aplikácie → povel pre integráciu -----------------------------------------------------------------------


def povel(p: Pohlad, id: str, akcia: str, hodnota: str, hudba=()) -> tuple:
    """(entita, povel, hodnota). Čo človek nevidí, to ani neovládne, preto sa hľadá len medzi jeho prvkami. Prehrávač z
    `hudba` je reproduktor miestnosti, ten ovláda modul hudba."""
    eid, co, h = _povel(p, id, akcia, hodnota)
    return eid, f"hudba_{co}" if eid in hudba and p.ciele[id][2]["druh"] == "zvuk" else co, h


def _povel(p: Pohlad, id: str, akcia: str, hodnota: str) -> tuple:
    if id not in p.ciele:
        raise ZlyPovel(NEZNAMY)
    eid, co, prvok = p.ciele[id]
    if not prvok["smie"]:
        raise ZlyPovel(NESMIE)
    if prvok["druh"] == "akcia":
        if akcia != "spusti":
            raise ZlyPovel(NEVIEM)
        return eid, co, None
    if prvok["druh"] in PREKLAD:
        if akcia == "poloha" and prvok["druh"] == "roleta" and "hodnota" in p.stavy[id]:
            return eid, "poloha", round(_v_rozsahu(hodnota, 0, 100))
        if akcia not in PREKLAD[prvok["druh"]]:
            raise ZlyPovel(NEVIEM)
        return eid, PREKLAD[prvok["druh"]][akcia], None
    dovolene = {"svetlo": ("zapni", "vypni"), "kurenie": (), "zvuk": ("zapni", "vypni", "pust", "dalsia")}
    if akcia in dovolene.get(prvok["druh"], ("zapni", "vypni")):
        return eid, akcia, None
    if akcia == "jas" and prvok.get("jas"):
        jas = _v_rozsahu(hodnota, 0, 100)
        return (eid, "jas", round(jas)) if jas >= 1 else (eid, "vypni", None)
    if akcia == "rezim" and prvok["druh"] == "svetlo":
        for r in prvok.get("svetlo", {}).get("rezimy", ()):
            if r["id"] == hodnota:
                return eid, "rezim", r["nazov"]
        raise ZlyPovel(NEVIEM)
    if akcia in ("odtien", "biela", "farba") and prvok["druh"] == "svetlo":
        return (eid, *_odtien(p, id, akcia, hodnota))
    if akcia in ("klaves", "aplikacia") and id == TELEVIZOR and TELEVIZOR in p.ponuky:
        _, klavesy, zdroje = p.ponuky[TELEVIZOR]
        if akcia == "klaves" and hodnota in klavesy:
            return eid, f"tv_{hodnota}", None
        if akcia == "aplikacia" and hodnota in zdroje:
            return eid, "tv_zdroj", zdroje[hodnota]
        raise ZlyPovel(NEVIEM)
    if akcia == "teplota" and prvok["druh"] == "kurenie":
        return eid, "teplota", _v_rozsahu(hodnota, prvok["min"], prvok["max"])
    if akcia in ("hlasitost", "tichsie", "hlasnejsie") and "max" in prvok and prvok["druh"] in ("zvuk", "televizor"):
        teraz = p.stavy[id]["hodnota"]
        if akcia != "hlasitost" and teraz is None:
            raise ZlyPovel(NEVIEM_HLASITOST)
        nova = _v_rozsahu(hodnota, 0, 100) if akcia == "hlasitost" else teraz + (5 if akcia == "hlasnejsie" else -5)
        return eid, "hlasitost", round(min(100, max(0, nova)))
    raise ZlyPovel(NEVIEM)


def _odtien(p: Pohlad, id: str, akcia: str, hodnota: str) -> tuple:
    """(povel, hodnota) pre bielu v kelvinoch alebo farbu ako uhol farebného kruhu, len ak ju žiarovka vie."""
    _, farebna, biela = p.ponuky.get(id, ("svetlo", False, None))
    if akcia == "odtien":
        akcia, x = p.ponuky.get(ODTIENE, ("", {}))[1].get(hodnota, (None, None))
        if akcia is None:
            raise ZlyPovel(NEVIEM)
    else:
        x = None
    if akcia == "farba":
        if not farebna:
            raise ZlyPovel(BEZ_FARBY)
        if x is None and "," in hodnota:
            uhol, sytost = hodnota.split(",", 1)
            if "," in sytost:
                raise ZlyPovel(ZLA_HODNOTA)
            return "farba", [_v_rozsahu(uhol, 0, 359), _v_rozsahu(sytost, 0, 100)]
        return "farba", round(_v_rozsahu(hodnota, 0, 359) if x is None else x)
    if biela is None:
        raise ZlyPovel(BEZ_FARBY)
    x = _v_rozsahu(hodnota, 1000, 20000) if x is None else x
    if not biela[0] <= x <= biela[1]:
        raise ZlyPovel(BEZ_BIELEJ)
    return "biela", round(x)


def _v_rozsahu(text: str, od: float, do: float) -> float:
    x = cislo(str(text).replace(",", "."))
    if x is None or not od <= x <= do:
        raise ZlyPovel(ZLA_HODNOTA)
    return x
