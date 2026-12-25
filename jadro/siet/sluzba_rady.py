#!/usr/bin/env python3
"""Program člena rady a výboru úseku (docs/SIET.md, Program člena rady). Dva oddelené procesy a ani jeden nemá internet:

  sluzba_rady.py podpis    drží podpisový kľúč domu a týždenné kľúče; spúšťa ho redimo-domov-siet-podpis.service
  sluzba_rady.py kolo      raz za desať minút spraví, čo treba, a skončí; spúšťa ho redimo-domov-siet-kolo.timer

Databázu a cudzie údaje číta len `kolo`, kľúč pozná len `podpis`. Služba siete, ktorá má internet, s podpisovačom hovoriť
nesmie: kto sa pýta, povie jadro systému. Vlastný strop pamäte a času dáva behu jeho jednotka systemd.
"""

from __future__ import annotations

import functools
import os
import signal
import sys
from pathlib import Path

if __package__ in (None, ""):               # spustené ako súbor, balík je o priečinok vyššie
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from siet import clen_rady as cr
from siet import podpisovac as po
from siet import sklad as sk
from siet import sluzba_siet as sl
from siet.zapis import ChybaSiete

POUZIVATEL = "redimo-siet-rada"
SOKET = "/run/redimo-siet-podpis/soket"
KREDENCIAL = "podpisovy"


class Zasuvka:
    """Podpisovač v inom procese, navonok rovnaký ako `clen_rady.PodpisyRady`."""

    def __init__(self, cesta=SOKET):
        self._cesta = cesta

    def __getattr__(self, prikaz):
        if prikaz not in cr.PodpisyRady.PRIKAZY:
            raise AttributeError(prikaz)
        return lambda **polia: po.popros(self._cesta, prikaz, **polia)["von"]


class SluzbaPodpisu(po.Sluzba):
    """Podpis dostane len používateľ `uid`, teda program člena rady."""

    def __init__(self, podpisy, uid: int):
        super().__init__(None, None, uid)
        self._prikazy = {m: (uid, functools.partial(self._sprav, getattr(podpisy, m))) for m in cr.PodpisyRady.PRIKAZY}

    @staticmethod
    def _sprav(f, sprava) -> dict:
        try:
            return {"von": f(**{k: h for k, h in sprava.items() if k != "prikaz"})}
        except po.Odmietnute:
            raise
        except ChybaSiete as e:
            raise po.Odmietnute(e.dovod, str(e)) from None


def smie(cesta=sl.NASTAVENIE) -> bool:
    """Pomoc v rade je zapnutá, kým ju človek nevypne (bin/domov siet rada vypnut). Číta sa pred každým podpisom."""
    return sl._json_subor(cesta).get("rada") is not False


def _podpis(prostredie=os.environ) -> int:
    try:
        text = Path(prostredie.get("CREDENTIALS_DIRECTORY") or "/nikde", KREDENCIAL).read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError):
        raise ChybaSiete("kluc", "Podpisovač nedostal podpisový kľúč. Zopakujte krok 14-siet.") from None
    podpisy = cr.PodpisyRady(sl.par_zo_semienka(text), prostredie["STATE_DIRECTORY"],
                             Path(prostredie["RUNTIME_DIRECTORY"], "bezi"), smie=smie)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))       # systemd zastavuje: pečať je posledná vec
    try:
        SluzbaPodpisu(podpisy, po._uid(POUZIVATEL)).bez(SOKET)
    finally:
        podpisy.zapecat()


def kolo(sklad, podpisy, teraz=sl._teraz):
    """Jeden beh, alebo None, kým služba siete nezistila, ktorý uzol tento dom je."""
    c = cr.ClenRady(sklad, podpisy, teraz=teraz)
    sklad.uzol = c.schranka.daj("ja")
    return c.kolo() if sklad.uzol else None


def _kolo() -> int:
    vydanie = sl.over_vydanie(sl._json_subor(sl.VYDANIE))
    von = kolo(sk.Sklad(sl.databaza(POUZIVATEL), vydanie["hlavny"]), Zasuvka())
    print(von["caka"] if von and von["caka"] else "Hotovo.", flush=True)
    return 0


def main(argv: list) -> int:
    praca = {"podpis": _podpis, "kolo": _kolo}.get(argv[0]) if len(argv) == 1 else None
    if praca is None:
        print("Použitie: sluzba_rady.py podpis | kolo", file=sys.stderr)
        return 2
    try:
        return praca()
    except ChybaSiete as e:
        print(str(e), file=sys.stderr)
    except Exception as e:                  # nič cudzie do záznamu, ďalší beh to skúsi znova
        print(f"Program rady sa nedokončil ({type(e).__name__}), skúsi sa znova.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
