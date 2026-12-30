"""Čo aplikácia ukáže a čo smie povel: z profilu, zoznamu zariadení a stavov odpovede podľa docs/ROZHRANIE-APP.yaml.

Čisté funkcie bez siete a bez hodín. Kto čo vidí, rozhoduje `Kto.smie()`. Čo človek vidieť nesmie alebo čo dom nemá, to v odpovedi
nie je; `null` znamená, že to dom má, ale teraz o tom nevie. Z kamier ide len ich stav, nikdy obraz.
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

from kardea_app_ha import NAKUP

sys.path.append(str(Path(__file__).resolve().parents[2] / "homeassistant" / "custom_components" / "redimo_domov"))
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

NEZNAMY = "Toto zariadenie teraz nevidím. Obnovte, prosím, obrazovku."
NESMIE = "Na toto v tejto domácnosti nemáte právo. Požiadajte jej správcu."
NEVIEM = "Tento povel zariadenie nepozná."
ZLA_HODNOTA = "Tejto hodnote nerozumiem, nič som nezmenila."
ZLY_CAS = "Napíšte, prosím, čas budíka, napríklad 6:30."
BEZ_NAKUPU = "Nákupný zoznam táto domácnosť nemá zapnutý."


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

    def smie(self, co: str, kde: str | None = None) -> bool:
        ma = self.prava.get(co, False)
        return ma is True or ma is not False and kde in ma

    @property
    def plny(self) -> bool:
        """Smie všetko v celom dome? Len taký človek má v aplikácii rozhovor, AI práva v miestnostiach nepozná."""
        return self.osoba is not None and all(self.prava.get(p) is True for p in PLNE)


TABLET = Kto(None, "Spoločný tablet", {"ovladat": True, "vidiet": True})


@dataclass
class Pohlad:
    """Odpoveď pre jedného človeka. Na serveri ostávajú `ciele`: id prvku → (entita, čo s ním, popis prvku), a `zhasni`:
    id zhasnutia miestnosti alebo bytu → svetlá, ktoré smie tento človek zhasnúť."""
    popis: dict
    stavy: dict
    stena: dict
    ciele: dict
    zhasni: dict = field(default_factory=dict)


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
        self.zariadenia, self.stavy, self.spojene, self.predpoved, self.udalosti, self.nakup = {}, {}, False, [], {}, None
        self.pocasie, self.kalendare = profil.rola("pocasie.domov"), profil.roly_zoznam("kalendar.rodina")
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
            von["jas"] = any(m not in ("onoff", "unknown") for m in a.get("supported_color_modes") or ())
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

    def _hodnoty(self, eid: str, druh: str, popis: dict) -> dict:
        """Dnešný stav. Hodnotu, ktorú zariadenie vôbec nemá, neuvádza; tú, ktorú teraz nepovedalo, uvádza ako None."""
        stav, a = self._stav(eid)
        if druh == "svetlo":
            jas = cislo(a.get("brightness")) if stav == "on" else None
            return {"zapnuty": stav == "on", **({"hodnota": jas and round(jas / 2.55)} if popis.get("jas") else {})}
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
        p.popis.update({
            "domacnost": {"nazov": self.profil.nazov, "hlavna": True}, "asistentka": self.profil.asistentka.meno,
            "kamery": bool(self._vidno_kamery(kto)), "rozhovor": kto.plny, "budik": bool(self._budiky(kto))})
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

    def _pridaj(self, p: Pohlad, ciel: tuple, izba, druh: str, nazov: str, smie: bool, stav: dict, **popis) -> str:
        """`ciel` je (entita, povel); povel má len prvok druhu akcia."""
        id = self.id("#".join(ciel))
        p.popis["prvky"][id] = {"druh": druh, "nazov": nazov, "izba": izba, "smie": smie, **popis}
        dostupny = self._dostupny(ciel[0])
        if not dostupny:                                    # o rolete a zámku sa ani „nie“ povedať nedá: znelo by to ako odomknuté
            stav = {k: NEVIE_SA[k] for k in stav if k in NEVIE_SA and not (k == "zapnuty" and druh in ZAPNUTE)}
        p.stavy[id] = {"dostupny": dostupny, **{k: v for k, v in stav.items() if v != ""}}
        p.ciele[id] = (*ciel, p.popis["prvky"][id])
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
            prvky.append(self._pridaj(p, (eid, ""), id, druh, z["nazov"], smie, self._hodnoty(eid, druh, popis),
                                      kratko=kratko(z["nazov"]), **popis))
            if druh == "svetlo":
                svetla[eid] = smie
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
        von |= {**self._slnko(teraz), **self._pocasie(teraz), **self._kurenie(p), **self._otvorene(kto, teraz)}
        if kto.ludia if kto.osoba is not None else self.tablet_vidi_ludi:
            von |= {**self._doma(), **self._plan(teraz)}
        if self.profil.modul("nakup") and kto.smie("ovladat"):
            treba = [v for v in self.nakup or () if v.get("status") == "needs_action"][:NAJVIAC_NAKUPU]
            von["nakup"] = [{"id": self._id_nakupu(v), "text": str(v.get("summary") or "")[:NAJVIAC_NAZOV]} for v in treba
                            ] if self.spojene and self.nakup is not None else None
        return von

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
        merane = [x["teplota"] for e in vonku if (x := self._teplota(e)) and "kedy" not in x]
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

    def _doma(self) -> dict:
        ludia = [{"meno": meno, "doma": self._stav(e)[0] in ("home", "on") if self._dostupny(e) else None}
                 for meno, e in self._pritomnost]
        return {"doma": ludia} if ludia else {}

    def _plan(self, teraz: datetime) -> dict:
        """Rodinný kalendár do konca zajtrajška. Osobné kalendáre dom nepriradí človeku s istotou, preto ich neposiela nikomu."""
        if not self.spojene or not self.udalosti:
            return {}
        koniec, udalosti = _miestny((teraz.date() + timedelta(days=2)).isoformat(), teraz.tzinfo), set()
        for u in (u for zoznam in list(self.udalosti.values()) for u in zoznam):
            od, do = (_miestny(u.get(k), teraz.tzinfo) for k in ("start", "end"))
            if od and do and od < koniec and (do > teraz or od >= teraz):
                nazov = " ".join(str(u.get("summary") or "").split())[:NAJVIAC_NAZOV] or "Udalosť bez názvu"
                udalosti.add((od, len(u["start"]) != 10, nazov, do))
        return {"plan": [{"od": _iso(od), "do": _iso(do), "nazov": nazov, **({} if hodina else {"cely": True})}
                         for od, hodina, nazov, do in sorted(udalosti)[:NAJVIAC_UDALOSTI]]}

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

    def kamery(self, kto: Kto) -> list:
        """Len stav. Obraz z kamier táto služba nemá a neposiela."""
        return [{"nazov": self.zariadenia[e]["nazov"], "dom": self.profil.nazov, "ide": self._dostupny(e),
                 "stav": "Kamera ide." if self._dostupny(e) else "Kamera neodpovedá.", "obraz": None}
                for e in self._vidno_kamery(kto)]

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

    def budik(self, kto: Kto) -> dict:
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
    if akcia == "teplota" and prvok["druh"] == "kurenie":
        return eid, "teplota", _v_rozsahu(hodnota, prvok["min"], prvok["max"])
    if akcia in ("hlasitost", "tichsie", "hlasnejsie") and "max" in prvok and prvok["druh"] in ("zvuk", "televizor"):
        teraz = p.stavy[id]["hodnota"]
        if akcia != "hlasitost" and teraz is None:
            raise ZlyPovel("Teraz neviem, ako je to nahlas. Nastavte, prosím, hlasitosť priamo.")
        nova = _v_rozsahu(hodnota, 0, 100) if akcia == "hlasitost" else teraz + (5 if akcia == "hlasnejsie" else -5)
        return eid, "hlasitost", round(min(100, max(0, nova)))
    raise ZlyPovel(NEVIEM)


def _v_rozsahu(text: str, od: float, do: float) -> float:
    x = cislo(str(text).replace(",", "."))
    if x is None or not od <= x <= do:
        raise ZlyPovel(ZLA_HODNOTA)
    return x
