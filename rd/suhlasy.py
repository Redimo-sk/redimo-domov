"""Súhlasy: čo vydanie prinesie vypnuté a zapne sa, až keď človek odpovie áno (docs/VYDAVANIE.md).

Voliteľné možnosti sú v ponuke podľa tém. Samostatné otázky majú v ZMENY.md riadok
`Súhlas: vec: otázka?`. V kóde ho drží vypínač `suhlas("vec")`, alebo je to nový modul s tým istým id. Odpovede sú v profile
domácnosti, pole `suhlasy`. Na čo človek neodpovedal, to je vypnuté.

Sieť domácností má vlastnú obrazovku a jej súhlas je na stroji mozog. Keď ju prinesie až nová verzia, alebo keď nová verzia
posiela viac, pýta sa tu tiež.
"""
from __future__ import annotations

import re
from pathlib import Path

from jadro.kardea.bin.kardea_suhlasy import PONUKA, TEMY, zapnute
from rd.stroj import ChybaPrikazu

REPO = Path(__file__).resolve().parents[1]
RE_VEC = re.compile(r"([a-z][a-z0-9_]{1,39}): (\S[^;]{8,298}\?)")
ZIADNY = "žiadny"
SIET = "siet"
POZASTAVENY_KANAL = ("Spojenie s podporou, ktoré ste používali, je pozastavené. "
                     "Znova ho zapnete, keď ho potvrdíte: bin/domov suhlas kanal ano.")
OTAZKA_KANALA = "Chcete pripojiť domácnosť k podpore Redimo, prijímať odpovede a odosielať jednotlivo schválené správy?"
VLASTNY_SUHLAS = {"ucenie": "Učenie", "pritomnost": "Domáca sieť", "kanal": "Kanál",
                  "prosba": "Prosba", "odkazy": "Modul Odkazy", "filmy": "Modul Filmy"}
INY_KROK = {"prepis_uctom": "08-hlas", "kanal": "11-kanal"}       # ostatné odpovede prejaví krok 09-moduly


def rozbor(hodnota: str) -> dict:
    """{vec: otázka} z riadku Súhlas; číta ho aj vydávací nástroj. Otázka, na ktorú sa nedá odpovedať áno alebo nie, je chyba
    (ValueError)."""
    if hodnota.strip().rstrip(".").lower() == ZIADNY:
        return {}
    veci = [RE_VEC.fullmatch(cast.strip()) for cast in hodnota.split(";")]
    if None in veci or len({m[1] for m in veci}) != len(veci):
        raise ValueError(hodnota)
    return {m[1]: m[2] for m in veci}


def zo_zmien(zmeny: str) -> dict:
    """Otázky zo všetkých verzií: domácnosť mohla niektorú preskočiť alebo začať až touto. Platí znenie najnovšej, tá je prvá."""
    vsetky: dict = {}
    for riadok in zmeny.splitlines():
        if riadok.lower().startswith("súhlas:"):
            vsetky = {**rozbor(riadok.split(":", 1)[1]), **vsetky}
    return vsetky


def povinne_otazky() -> dict:
    """Na čo sa pýta táto verzia. Vývojová zmeny ešte nepíše."""
    subor = REPO / "ZMENY.md"
    zmeny = zo_zmien(subor.read_text(encoding="utf-8")) if subor.exists() else {}
    zmeny.setdefault("kanal", OTAZKA_KANALA)
    return zmeny


def otazky() -> dict:
    """Všetky prípustné odpovede vrátane voliteľných možností."""
    return {**{vec: m.udaje for vec, m in PONUKA.items()}, **povinne_otazky()}


def prehlad(k, tema=None):
    s, domacnost, _ = _mozog(k)
    volby = domacnost.nacitaj_profil(s)["suhlasy"]
    return {id_: {"nazov": nazov, "moznosti": {
        vec: {**vars(m), "zapnute": zapnute(volby, vec)} for vec, m in moznosti.items()}}
        for id_, (nazov, moznosti) in TEMY.items() if tema is None or id_ == tema}


def je_modul(vec: str) -> bool:
    return (REPO / "jadro" / "moduly" / vec / "modul.json").is_file()


def _mozog(k):
    from rd.kroky import k06_domacnost, k14_siet          # krok 06 číta otázky odtiaľto
    s = k.stroje.get("mozog")
    if s is None:
        raise ChybaPrikazu("Stroj mozog nie je zapojený. Najprv dokončite krok 01-stroje.")
    return s, k06_domacnost, k14_siet


def pozastavuje_kanal(profil: dict) -> bool:
    return profil["moduly"].get("kanal") is True and type(profil["suhlasy"].get("kanal")) is not bool


def cakaju(k, *, pre_oznam=False) -> dict:
    """{vec: otázka}, na ktoré domácnosť ešte neodpovedala. Modul, ktorý má človek zapnutý, otázku nepotrebuje; `null` v profile
    znamená, že modul prišiel s novou verziou a čaká."""
    s, domacnost, siet = _mozog(k)
    from rd import aktualizacia as A
    profil = domacnost.nacitaj_profil(s)
    ot = povinne_otazky()
    aktualizacie = ot.pop("aktualizacie", None)
    kanal = ot.pop("kanal", None)
    caka = {vec: otazka for vec, otazka in ot.items()
            if profil["suhlasy"].get(vec, None if vec in VLASTNY_SUHLAS else profil["moduly"].get(vec) or None) is None}
    if aktualizacie and A.suhlas("aktualizacie") is None:
        caka["aktualizacie"] = aktualizacie
    if kanal and type(profil["suhlasy"].get("kanal")) is not bool:
        caka["kanal"] = kanal
        # Aj aktualizátor .10 berie z výstupu suhlas --json iba prvú hodnotu.
        if pre_oznam and pozastavuje_kanal(profil):
            caka[next(iter(caka))] += " " + POZASTAVENY_KANAL
    try:
        otazka = siet.KROK.caka_na_suhlas(k, s)
    except (OSError, ChybaPrikazu):
        if not (pre_oznam and pozastavuje_kanal(profil)):
            raise
        return caka
    return {**caka, SIET: otazka} if otazka else caka


def odpovedz(k, vec: str, ano: bool, kroky: dict) -> str:
    """Zapíše odpoveď a vráti krok, ktorý ju prejaví."""
    s, domacnost, siet = _mozog(k)
    if type(ano) is not bool:
        raise ChybaPrikazu("Odpoveď musí byť áno alebo nie.")
    if vec == SIET:
        kod, krok = siet.KROK.suhlas(k) if ano else kroky["09-moduly"].prepni(k, SIET, False), siet.KROK.id
    else:
        profil = domacnost.nacitaj_profil(s)
        volby = profil["suhlasy"]
        if ano and vec in PONUKA and (najprv := PONUKA[vec].najprv) and not zapnute(volby, najprv):
            raise ChybaPrikazu(f"Najprv povoľte možnosť {PONUKA[najprv].nazov} ({najprv}).")
        volby[vec] = ano
        if not ano:
            for kluc, moznost in PONUKA.items():
                if moznost.najprv == vec and volby.get(kluc) is True:
                    volby[kluc] = False
                    k.zapis(f"Vypnuté aj {moznost.nazov}. {moznost.vymazanie}".strip())
        if vec in ("kanal", "pritomnost") or je_modul(vec):
            profil["moduly"][vec] = ano
        kod, krok = domacnost.zapis_profil(k, s, profil), INY_KROK.get(vec, "09-moduly")
    if kod:
        raise ChybaPrikazu("Odpoveď sa nezapísala.")
    if vec == "kanal" and not ano:
        # Aj pri nehotových závislostiach kroku 11. Profil už nepovoľuje ďalšie prenosy.
        kroky[krok]._zastav(s)
    if not ano and vec in PONUKA and PONUKA[vec].vymazanie:
        k.zapis(PONUKA[vec].vymazanie)
    return krok
