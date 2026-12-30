#!/usr/bin/env python3
"""Vetva: vlastná verzia domu, skupiny alebo oblasti, jej vydania a ich overenie (docs/SIET.md, Vetvy a hlavná aktualizácia).

Všetky tri druhy majú spoločné jediné pravidlo: platí vydanie, pod ktorým je dohodnutý počet podpisov správcov vetvy nad
tým istým odtlačkom súpisu. Odkiaľ sa jeho kód stiahol, nerozhoduje. Čo smie zmeniť, hovorí `lievik.Oblasti.smie_vetva`.

  zaloz, zalozenie, nastupca      zakladajúci zápis, súhlas všetkých zakladateľov a ich zmena
  podpis_vydania, vydania         podpis kľúčom vetvy a vydania s dosť podpismi
  stiahnute                       čo centrála označila za škodlivé alebo inak stiahla
  prehlad, doklad                 zoznam vetiev a doklad o vydaní z vlastného uzla
  over_doklad                     to isté si domácnosť overí sama, len z hlavného kľúča centrály

Zakladateľ podpisuje zápisom vo vlastnom denníku, preto nikoho nemožno uviesť bez jeho súhlasu. Podpis v denníku aj podpis
kľúčom vetvy majú inú predponu než podpis hlavnej verzie, jeden druhý teda nikdy nenahradí.

  vetva.py zoznam | doklad <id>   na stroji mozog, výstup je JSON pre bin/domov vetva
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

if __package__ in (None, ""):               # spustené ako súbor, balík je o priečinok vyššie
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from siet import preukaz as pr
from siet import uzavierka as uz
from siet import zapis
from siet.zapis import ChybaSiete, proto

SPRAVCOV_OBLASTI, PODPISOV_OBLASTI = 5, 3
UDAJE_NAJVIAC_DNI = 7                       # starší údaj zo siete by nemusel vedieť, že je vetva škodlivá
STIAHNE = ("skryte", "zrusene", "pozastavene")
DOM = "domu"                                # takto sa vetva domu volá v súpise aj v príkaze
# Meno vidí človek pri rozhodovaní, preto v ňom nesmie byť písmo, ktoré latinku len napodobňuje.
MENO = re.compile(r"[0-9A-Za-z\u00c0-\u017e][0-9A-Za-z\u00c0-\u017e .,'&-]*")


@dataclass(frozen=True)
class Vetva:
    druh: str                   # domu, skupiny, oblasti
    id: str                     # zakladajúci zápis, pri dome DOM, pri oblasti jej meno
    nazov: str
    spravcovia: tuple
    podpisov: int               # koľko z nich musí podpísať vydanie
    kluc: str | None = None     # kľúč vydaní; má ho len vetva skupiny a pri zmene zakladateľov ostáva
    rozdiel: str = ""
    obsah: str = ""             # odtlačok zakladajúceho zápisu bez soli, podľa neho sa pozná súhlas
    od: int = 0                 # uzávierka, po ktorej vetva vznikla


@dataclass(frozen=True)
class Vydanie:
    verzia: str
    odtlacok: str               # SUPIS.json
    zmeny: tuple
    podpisali: tuple


def _chyba(dovod, text):
    raise ChybaSiete(dovod, text)


# --- založenie ------------------------------------------------------------------------------------------------


def vetva_domu() -> Vetva:
    """Vlastné doplnky domu, do siete nejdú. Jediný podpis je súhlas majiteľa s presným vydaním, dáva ho pri zapnutí."""
    return Vetva("domu", DOM, "Vlastné doplnky domu", ("majiteľ tohto domu",), 1)


def vetva_oblasti(oblast: str, spravcovia) -> Vetva:
    """Správcov určuje `lievik.spravcovia` a po troch mesiacoch sa menia, preto tu nie sú zakladatelia ani kľúč."""
    if len(set(spravcovia)) != SPRAVCOV_OBLASTI:
        _chyba("spravcovia", f"Oblasť {oblast} nemá {SPRAVCOV_OBLASTI} správcov, rozhoduje o nej centrála alebo rada.")
    return Vetva("oblasti", oblast, f"Oblasť {oblast}", tuple(spravcovia), PODPISOV_OBLASTI)


def over_nazov(nazov: str) -> None:
    holy = re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", nazov).lower())
    if not MENO.fullmatch(nazov) or "redimo" in holy.translate(str.maketrans("1l0", "iio")):
        _chyba("nazov", "Názov vetvy smie mať len latinku, číslice a medzery a nesmie sa podobať na názov Redimo Domov.")


def zaloz(nazov: str, zakladatelia, podpisov: int, kluc: str, rozdiel: str) -> dict:
    """Telo zakladajúceho zápisu. Prvý zakladateľ ho zverejní a jeho id je vetva. Ostatní súhlasia tak, že ten istý obsah
    zverejnia tiež."""
    over_nazov(nazov)
    telo = zapis.nove_telo({"nazov": nazov, "zakladatelia": list(zakladatelia), "podpisov": podpisov, "kluc": kluc,
                            "rozdiel": rozdiel})
    try:
        zapis.skontroluj_telo("vetva", telo)
    except proto.ChybaPola as e:
        _chyba("tvar", f"Vetvu takto založiť nemožno, pole {e.pole} nesedí. Treba aspoň troch zakladateľov a dva podpisy.")
    return telo


def _obsah(telo: dict) -> str:
    return proto.odtlacok({k: v for k, v in telo.items() if k != "sol"})


def _suhlasia(obsah: str, zapisy, ma_hlas) -> set:
    return {h["uzol"] for h, t in zapisy if h["druh"] == "vetva" and _obsah(t) == obsah and ma_hlas(h)}


def zalozenie(id: str, zapisy, ma_hlas) -> Vetva:
    """Vetva zo zakladajúceho zápisu `id`, keď s ním súhlasia všetci zakladatelia.

    zapisy    [(hlavička, telo)] s už overenými podpismi
    ma_hlas   (hlavička) -> mal jej autor v tom čase preukaz s hlasom
    """
    h, t = next(((h, t) for h, t in zapisy if h["druh"] == "vetva" and zapis.id_zapisu(h) == id), (None, None))
    if h is None:
        _chyba("nenajdena", "Takú vetvu v sieti nemáme. Zoznam ukáže bin/domov vetva zoznam.")
    over_nazov(t["nazov"])
    if h["uzol"] != t["zakladatelia"][0]:
        _chyba("zakladatel", "Zakladajúci zápis nezverejnil prvý zo zakladateľov, vetva neplatí.")
    chyba = set(t["zakladatelia"]) - _suhlasia(_obsah(t), zapisy, ma_hlas)
    if chyba:
        _chyba("suhlas", f"Založenie vetvy potvrdilo len {len(t['zakladatelia']) - len(chyba)} z {len(t['zakladatelia'])} "
               "uvedených zakladateľov s hlasom, vetva zatiaľ neplatí.")
    return Vetva("skupiny", id, t["nazov"], tuple(t["zakladatelia"]), t["podpisov"], t["kluc"], t["rozdiel"], _obsah(t),
                 h["uzavierka"][0])


def nastupca(stara: Vetva, nova: Vetva, zapisy, ma_hlas) -> bool:
    """Zmena zakladateľov je neskoršie založenie s tým istým kľúčom vetvy. Pokračovaním je, len keď ho okrem všetkých nových
    potvrdilo aj toľko doterajších zakladateľov, koľko ich podpisuje vydanie. Inak si cudzia skupina požičala meno."""
    return (stara.kluc is not None and nova.kluc == stara.kluc and nova.od > stara.od
            and len(_suhlasia(nova.obsah, zapisy, ma_hlas) & set(stara.spravcovia)) >= stara.podpisov)


# --- vydania ------------------------------------------------------------------------------------------------------


def _vstup_vydania(vetva: str, verzia: str, odtlacok: str) -> bytes:
    return zapis.vstup("vydanie-vetvy", {"v": 1, "vetva": vetva, "verzia": verzia, "odtlacok": odtlacok})


def podpis_vydania(par: proto.ParKlucov, vetva: str, verzia: str, odtlacok: str) -> dict:
    """Podpis kľúčom vetvy do poľa `podpisy` zápisu `vydanie`. Stačí v jednom zo zápisov zakladateľov."""
    return {"kid": par.kid, "sig": zapis.podpis(par, _vstup_vydania(vetva, verzia, odtlacok))}


def _podpisal_kluc(v: Vetva, t: dict, sedi) -> bool:
    return any(x["kid"] == zapis.kid(v.kluc) and sedi(v.kluc, x["sig"], _vstup_vydania(v.id, t["verzia"], t["odtlacok"]))
               for x in t["podpisy"])


def _poradie(verzia: str) -> tuple:
    return tuple(map(int, verzia.split(".")))


def vydania(v: Vetva, zapisy, plati, sedi=zapis.podpis_sedi) -> list:
    """Platné vydania vetvy od najnovšieho. `plati(hlavička)` povie, či autor ešte má kľúč, ktorým ju podpísal.

    Kto pod jedným číslom podpísal dve rôzne vydania, nepodpísal žiadne. Číslo s dvoma platnými vydaniami neplatí vôbec."""
    podla_verzie = defaultdict(lambda: defaultdict(dict))
    for h, t in zapisy:
        if h["druh"] == "vydanie" and t["vetva"] == v.id and h["uzol"] in v.spravcovia and plati(h):
            podla_verzie[t["verzia"]][h["uzol"]].setdefault(t["odtlacok"], []).append(t)
    von = []
    for verzia, podla_uzla in podla_verzie.items():
        tela = defaultdict(dict)
        for uzol, odtlacky in podla_uzla.items():
            if len(odtlacky) == 1:
                (odtlacok, t), = odtlacky.items()
                tela[odtlacok][uzol] = t
        dobre = [(o, t) for o, t in tela.items() if len(t) >= v.podpisov and (
            v.kluc is None or any(_podpisal_kluc(v, x, sedi) for zoznam in t.values() for x in zoznam))]
        if len(dobre) == 1:
            (odtlacok, t), = dobre
            podpisali = tuple(u for u in v.spravcovia if u in t)
            von.append(Vydanie(verzia, odtlacok, tuple(t[podpisali[0]][0]["zmeny"]), podpisali))
    return sorted(von, key=lambda x: _poradie(x.verzia), reverse=True)


def stiahnute(rozhodnutia) -> dict:
    """{id vetvy alebo odtlačok vydania: dôvod} z rozhodnutí centrály v poradí. Posledné platí, `obnovene` ich ruší."""
    von = {}
    for _, t in rozhodnutia:
        if t["vysledok"] in STIAHNE:
            von[t["vec"]] = t["dovod"] or "bezpecnost"
        elif t["vysledok"] == "obnovene":
            von.pop(t["vec"], None)
    return von


# --- z vlastného uzla ----------------------------------------------------------------------------------------------


def _zapisy(sklad, *druhy) -> list:
    znaky = ",".join(["%s"] * len(druhy))
    return [(json.loads(r["hlavicka"]), json.loads(r["telo"])) for r in sklad.db.riadky(
        f"SELECT z.hlavicka, t.telo FROM siet_zapisy z JOIN siet_tela t ON t.id=z.id WHERE z.druh IN ({znaky}) "
        "AND z.stav='platny' ORDER BY z.uzavierka, z.uzol, z.cislo, z.id", *druhy)]


class _Uzol:
    """Čo o vetvách vie sklad tejto domácnosti."""

    def __init__(self, sklad):
        self.sklad, self.zalozenia, self.vydane, obsahy = sklad, {}, defaultdict(list), defaultdict(list)
        for h, t in _zapisy(sklad, "vetva", "vydanie"):
            if h["druh"] == "vydanie":
                self.vydane[t["vetva"]].append((h, t))
            else:                   # id zápisu -> všetky zápisy s rovnakým obsahom, teda aj súhlasy
                self.zalozenia[zapis.id_zapisu(h)] = obsahy[_obsah(t)]
                obsahy[_obsah(t)].append((h, t))
        self.stiahnute = stiahnute([(h, t) for h, t in _zapisy(sklad, "rozhodnutie")
                                    if h["uzol"] == sklad.centrala(h["uzavierka"][0])])

    def ma_hlas(self, h) -> bool:
        p = self.sklad.preukaz(h["uzol"], h["uzavierka"][0])
        return p is not None and p["hlas"]

    def kluc(self, uzol: str) -> str | None:
        """Odtlačok podpisového kľúča, ktorý uzol s hlasom má teraz."""
        p = self.sklad.preukaz(uzol)
        return zapis.kid(p["podpisovy"]) if p is not None and p["hlas"] else None

    def vetva(self, id: str) -> Vetva:
        return zalozenie(id, self.zalozenia.get(id, ()), self.ma_hlas)

    def vydania(self, v: Vetva) -> list:
        return [x for x in vydania(v, self.vydane[v.id], lambda h: self.kluc(h["uzol"]) == h["kid"])
                if x.odtlacok not in self.stiahnute]


def _pre_cloveka(sklad, uzol: str) -> str:
    p = sklad.preukaz(uzol)
    return f"{p['prezyvka']} ({uzol})" if p and p["prezyvka"] else uzol


def _podla_domu(vetvy: list, stiahnute, dovera) -> list:
    """Vetvy od tej, ktorej zakladateľom dom verí najviac. Odporučí najviac jednu: s vydaním, s aspoň jedným zakladateľom, ktorého si
    overil sám, a bez takého, ktorému neverí."""
    for v in vetvy:
        h = [dovera.daj(u) for u in v.pop("zakladatelia")]
        v["dovera"], v["odporuca"] = sum(x.poradie[1] for x in h) // len(h), False
        v["neverim"], v["overeni"] = not all(x.ponuknut for x in h), sum(x.poradie[0] > 0 for x in h)
    vetvy.sort(key=lambda v: (v["neverim"], -v["dovera"]))
    dobra = next((v for v in vetvy if v["vydania"] and not v["pokracuje"] and v["overeni"] and not v["neverim"]
                  and v["id"] not in stiahnute), None)
    if dobra and dobra["dovera"] > 0:
        dobra["odporuca"] = True
    return vetvy


def prehlad(sklad, dovera=None) -> dict:
    """{vetvy, stiahnute}: platné vetvy s ich vydaniami a všetko, čo centrála stiahla. Kto má takú vetvu zapnutú, dozvie sa to
    aj vtedy, keď už jej zakladajúci zápis v sieti nie je. `pokracuje` je id vetvy po zmene zakladateľov. S `dovera` ich zoradí
    vlastné hodnotenie domu a najviac jednu odporučí."""
    u, platne, von = _Uzol(sklad), [], []
    for id in u.zalozenia:
        try:
            platne.append(u.vetva(id))
        except ChybaSiete:
            continue                # súhlas iného zakladateľa alebo vetva, ktorú ešte nepotvrdili všetci
    for v in platne:
        dalsie = sorted((n.od, n.id) for n in platne if nastupca(v, n, u.zalozenia[n.id], u.ma_hlas))
        von.append({"id": v.id, "nazov": v.nazov, "vydavaju": [_pre_cloveka(sklad, x) for x in v.spravcovia],
                    "podpisov": v.podpisov, "rozdiel": v.rozdiel, "pokracuje": dalsie[-1][1] if dalsie else None,
                    "vydania": [{"verzia": x.verzia, "odtlacok": x.odtlacok, "zmeny": list(x.zmeny)} for x in u.vydania(v)],
                    **({"zakladatelia": v.spravcovia} if dovera else {})})
    return {"vetvy": _podla_domu(von, u.stiahnute, dovera) if dovera else von, "stiahnute": u.stiahnute}


def doklad(sklad, id: str) -> dict:
    """{doklad, stav} k poslednému platnému vydaniu vetvy: podpísané zápisy na overenie doma a to, čo z nich nevidno."""
    u = _Uzol(sklad)
    v = u.vetva(id)
    platne = u.vydania(v)
    if not platne:
        _chyba("vydanie", f"Vetva {v.nazov} zatiaľ nemá vydanie, ktoré by podpísalo dosť jej zakladateľov.")
    x, posledna = platne[0], sklad.posledna()
    zapisy = [{"hlavicka": h, "telo": t} for h, t in [*u.zalozenia[id], *u.vydane[id]]
              if h["uzol"] in v.spravcovia and t.get("verzia", x.verzia) == x.verzia]
    poverenia = sklad.db.riadky("SELECT poverenie FROM siet_poverenia ORDER BY seria")
    preukazy = [r for s in v.spravcovia for r in sklad.db.riadky(
        "SELECT preukaz FROM siet_preukazy WHERE uzol=%s ORDER BY seria", s)]
    return {"doklad": {"v": 1, "vetva": id, "odtlacok": x.odtlacok, "zapisy": zapisy,
                       "poverenia": [json.loads(r["poverenie"]) for r in poverenia],
                       "preukazy": [json.loads(r["preukaz"]) for r in preukazy]},
            "stav": {"uzavierka": [posledna["cislo"], posledna["id"]], "den": posledna["den"],
                     "ticho": posledna["vydal"] == "rada", "kluce": {s: u.kluc(s) for s in v.spravcovia},
                     "stiahnute": u.stiahnute}}


# --- overenie u domácnosti -------------------------------------------------------------------------------------------

_JE_OBJEKT = lambda x: isinstance(x, dict)  # noqa: E731 - podrobný tvar overí pravidlo každej časti
_TVAR_DOKLADU = proto._objekt(
    v=proto._cislo(1, 1), vetva=zapis.ID, odtlacok=zapis.ID, poverenia=proto._zoznam(1, 100, _JE_OBJEKT),
    preukazy=proto._zoznam(3, 1000, _JE_OBJEKT),
    zapisy=proto._zoznam(3, 1000, proto._objekt(hlavicka=_JE_OBJEKT, telo=_JE_OBJEKT)))
_TVAR_STAVU = proto._objekt(
    uzavierka=lambda x: zapis._uzavierka(x) and x[0] > 0, den=zapis.DEN, ticho=proto._logicke, kluce=_JE_OBJEKT,
    stiahnute=_JE_OBJEKT)


def _over_preukazy(preukazy, poverenia, stav, dnes: str, sedi) -> tuple:
    """({uzol: {kid: (kľúč, mal hlas)}} zo všetkých sérií vydaných centrálou, {uzol: kid}, ktorý s hlasom platí aj dnes)."""
    n, podla_uzla = stav["uzavierka"][0], defaultdict(list)
    for p in preukazy:
        pr.skontroluj(p)
        k = pr.vydavatel(poverenia, p["od_uzavierky"], n)
        if k is None or not any(x["kid"] == zapis.kid(k) and sedi(k, x["sig"], pr._vstup(p)) for x in p["vydavatel"]):
            _chyba("preukaz", "Preukaz zakladateľa vetvy nevydala centrála. Vydanie sa odmieta.")
        podla_uzla[p["uzol"]].append(p)
    dnesne = {uzol: pr.platny(serie, (), n, dnes, stav["ticho"]) for uzol, serie in podla_uzla.items()}
    kluce = {uzol: {zapis.kid(p["podpisovy"]): (p["podpisovy"], any(
        x["hlas"] for x in serie if x["podpisovy"] == p["podpisovy"])) for p in serie} for uzol, serie in podla_uzla.items()}
    return (kluce,
            {uzol: zapis.kid(p["podpisovy"]) for uzol, p in dnesne.items()
             if p and p["hlas"] and stav["kluce"].get(uzol) == zapis.kid(p["podpisovy"])})


def _over_zapis(z, kluce, sedi) -> tuple:
    h, t = z["hlavicka"], z["telo"]
    try:
        zapis.skontroluj_hlavicku(h)
        zapis.skontroluj_telo(h["druh"], t)
    except proto.ChybaProtokolu:
        _chyba("tvar", "Zápis v doklade o vetve nemá správny tvar.")
    kluc, _ = kluce.get(h["uzol"], {}).get(h["kid"], (None, False))
    if kluc is None or not zapis.telo_patri(h, t) or not sedi(kluc, h["sig"], zapis.vstup("siet", h)):
        _chyba("podpis", "Zápis v doklade nepodpísal zakladateľ vetvy. Vydanie sa odmieta.")
    return h, t


def over_doklad(d, hlavny: str, stav, teraz: datetime, sedi=zapis.podpis_sedi) -> tuple:
    """(vetva, vydanie) z dokladu, overené len hlavným kľúčom centrály. `stav` je z vlastného uzla a môže len sprísniť:
    povie, ktoré kľúče zakladateľov ešte platia a či centrála vetvu nestiahla."""
    if not _TVAR_DOKLADU(d):
        _chyba("tvar", "Doklad o vydaní vetvy nemá správny tvar.")
    if not _TVAR_STAVU(stav) or not 0 <= (teraz.date() - date.fromisoformat(stav["den"])).days + 1 <= UDAJE_NAJVIAC_DNI + 1:
        _chyba("stav", "Domácnosť nemá čerstvé údaje zo siete, a tak nevie, či vetvu centrála medzitým neoznačila za škodlivú. "
               "Skúste to, keď sieť pôjde.")
    for vec in (d["vetva"], d["odtlacok"]):
        if vec in stav["stiahnute"]:
            _chyba("skodliva", f"Vetvu alebo jej vydanie centrála stiahla ({stav['stiahnute'][vec]}). Nezapne sa.")
    poverenia = uz.over_poverenia(d["poverenia"], hlavny, sedi)
    kluce, dnesne = _over_preukazy(d["preukazy"], poverenia, stav, teraz.date().isoformat(), sedi)
    zapisy = [_over_zapis(z, kluce, sedi) for z in d["zapisy"]]
    if any(h["uzavierka"][0] > stav["uzavierka"][0] for h, _ in zapisy):
        _chyba("stav", "Doklad o vetve je novší než údaje, ktoré domácnosť zo siete má. Skúste to neskôr.")
    v = zalozenie(d["vetva"], zapisy, lambda h: kluce[h["uzol"]][h["kid"]][1])
    platne = vydania(v, zapisy, lambda h: dnesne.get(h["uzol"]) == h["kid"], sedi)
    x = next((x for x in platne if x.odtlacok == d["odtlacok"]), None)
    if x is None:
        _chyba("podpisy", f"Vydanie vetvy {v.nazov} nepodpísalo {v.podpisov} z jej zakladateľov platným kľúčom alebo chýba "
               "podpis kľúčom vetvy. Odmieta sa.")
    return v, x


# --- program na stroji mozog --------------------------------------------------------------------------------------------


def _dovera(sklad):
    """Vlastné hodnotenie domu, alebo None. Kým krok 14-siet nedoplní jeho tabuľku, zoznam vetiev ide bez neho."""
    try:
        from siet import dovera as do
        from siet import schranka as sch
        return do.Dovera(sklad, sch.Schranka(sklad).daj("ja"), datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    except Exception:
        return None


def main(argv: list) -> int:
    if not (argv == ["zoznam"] or len(argv) == 2 and argv[0] == "doklad" and zapis.ID(argv[1])):
        print("Použitie: vetva.py zoznam | doklad <id vetvy>", file=sys.stderr)
        return 2
    try:
        from siet import sklad as sk
        from siet import sluzba_siet as sl
        vydanie = sl.over_vydanie(sl._json_subor(sl.VYDANIE))
        sklad = sk.Sklad(sl.databaza(), vydanie["hlavny"])
        von = prehlad(sklad, _dovera(sklad)) if argv[0] == "zoznam" else doklad(sklad, argv[1])
    except ChybaSiete as e:
        print(str(e), file=sys.stderr)
        return 1
    except Exception as e:                  # databáza; obsah do výpisu nepatrí
        print(f"Sieť domácností sa teraz nedá prečítať ({type(e).__name__}). Skontrolujte krok 14-siet.", file=sys.stderr)
        return 1
    print(json.dumps(von, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
