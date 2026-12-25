#!/usr/bin/env python3
"""Postupné vydanie: smie tento dom novú hlavnú verziu už nasadiť? (docs/SIET.md, Od vetiev k verzii)

Rozhoduje, ako sa vydanie podarilo u ostatných. Každý dom si to spočíta sám zo zápisov `nasadenie` vo vlastnom úseku, preto sa
vydanie, ktoré sa domom vracia, zastaví aj vtedy, keď centrála mlčí. Pravidlo je v `lievik.otvorene`. Rovnako sa zastaví
vydanie, po ktorom domy začalo niečo trápiť viac než tie, čo ho ešte nemajú (`ciele.uskodilo_vydanie`).

  vydanie.py <odtlačok súpisu> [bezpecnostna]    na stroji mozog, výstup je JSON pre rd/aktualizacia.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):               # spustené ako súbor, balík je o priečinok vyššie
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from siet import ciele as ci
from siet import hodnotenie as ho
from siet import lievik as li
from siet import vetva as ve
from siet import zapis
from siet.zapis import ChybaSiete

POVOLI = ("prijate", "obnovene")            # `rozhodnutie` centrály, že sa pokračuje napriek hláseným poruchám


def smie(sklad, uzol: str, odtlacok: str, bezpecnostna: bool, teraz: datetime) -> dict:
    """{smie, otvorene}: `otvorene` je podiel domov v desaťtisícinách, ktoré už vydanie smú nasadiť. Nula ho zastavila."""
    z_centraly = [(h, t) for h, t in ve._zapisy(sklad, "vydanie", "rozhodnutie")
                  if h["uzol"] == sklad.centrala(h["uzavierka"][0])]
    vydane = next(((h, t) for h, t in z_centraly
                   if h["druh"] == "vydanie" and (t["vetva"], t["odtlacok"]) == (None, odtlacok)), None)
    if vydane is None:
        raise ChybaSiete("vydanie", "O tomto vydaní sieť ešte nevie.")
    rozhodla = [t["vysledok"] for h, t in z_centraly if h["druh"] == "rozhodnutie" and t["vec"] == odtlacok]
    if rozhodla and rozhodla[-1] in ve.STIAHNE:
        return {"smie": False, "otvorene": 0}
    (kde, *_) = sklad.drzane() or _bez_useku()
    domov = [u for u in sklad.uzly_useku(kde) if u != sklad.centrala()]
    vysledky = {h["uzol"]: t["podarilo"] for h, t in ve._zapisy(sklad, "nasadenie")      # platí posledný zápis domu
                if t["odtlacok"] == odtlacok and h["uzol"] in domov}
    povolene = bool(rozhodla) and rozhodla[-1] in POVOLI
    hodin = int((teraz - datetime.fromisoformat(vydane[0]["cas"])).total_seconds() // 3600)
    otvorene = li.otvorene(len(domov), hodin, [(_vaha(sklad, u), ano) for u, ano in vysledky.items()],
                           bezpecnostna=bezpecnostna, povolene=povolene)
    if otvorene and not povolene and ci.uskodilo_vydanie(sklad, vydane, set(domov)):
        otvorene = 0
    return {"smie": li.miesto(uzol, vydane[1]["verzia"]) < otvorene, "otvorene": otvorene}


def _vaha(sklad, uzol: str) -> int:
    """Rastie s časom v sieti. Kto založí sto nových domov, vydanie nimi nezastaví ani nepretlačí."""
    od = sklad._uzavierka(json.loads(sklad._preukazy(uzol)[0]["preukaz"])["od_uzavierky"])
    return ho.vaha_uzla(0, ho.mesiacov(od["den"], sklad.posledna()["den"]) if od else 0)


def _bez_useku():
    raise ChybaSiete("usek", "Tento uzol ešte nemá svoj úsek siete.")


def main(argv: list) -> int:
    if not argv or not zapis.ID(argv[0]) or argv[1:] not in ([], ["bezpecnostna"]):
        print("Použitie: vydanie.py <odtlačok súpisu> [bezpecnostna]", file=sys.stderr)
        return 2
    try:
        from siet import sklad as sk
        from siet import sluzba_siet as sl
        uzol = sl._json_subor(sl.STAV).get("kto_som")
        if not uzol:
            raise ChybaSiete("preukaz", "Tento dom ešte nemá preukaz siete.")
        sklad = sk.Sklad(sl.databaza(), sl.over_vydanie(sl._json_subor(sl.VYDANIE))["hlavny"], uzol=uzol)
        von = smie(sklad, uzol, argv[0], bool(argv[1:]), datetime.now(timezone.utc))
    except ChybaSiete as e:
        print(str(e), file=sys.stderr)
        return 1
    except Exception as e:                  # databáza; obsah do výpisu nepatrí
        print(f"Sieť domácností sa teraz nedá prečítať ({type(e).__name__}).", file=sys.stderr)
        return 1
    print(json.dumps(von))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
