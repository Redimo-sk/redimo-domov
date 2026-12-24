"""Nočná samokontrola: `bin/domov over --samo`, raz za noc ju spustí časovač.

Človeka netrápi krátkym výpadkom. Povie len problém, ktorý našla dve noci po sebe, a každý povie raz. Keď problém
zmizne a neskôr sa vráti, je to nový problém. Na strojoch nič nemení, zapíše si len vlastný stav.
"""
from __future__ import annotations

import hashlib
import json
import re
import time

from rd import aktualizacia as A
from rd import kroky as K

STAV_SUBOR = "/var/lib/redimo-domov/kontrola.json"
DVE_NOCI = 20 * 3600             # časovač má náhodný posun, medzi dvoma nocami preto nie je presne deň
NAJVIAC = 3                      # viac viet naraz by nikto nečítal
NADPIS = "Domácnosť potrebuje pozornosť"
ID_UPOZORNENIA = "redimo_domov_kontrola_"


def nacitaj_stav() -> dict:
    """Problémy z minula: kľúč -> {"krok", "od", "povedane"}. Pokazený súbor znamená len to, že sa počíta odznova."""
    try:
        with open(STAV_SUBOR, encoding="utf-8") as f:
            data = json.load(f)["problemy"]
        return {str(p): {"krok": str(h["krok"]), "od": float(h["od"]), "povedane": h["povedane"] is True}
                for p, h in data.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def kluc_problemu(krok: str, co: str) -> str:
    """Ten istý problém má každý deň iné čísla, napríklad vek zálohy. Preto sa do kľúča nerátajú."""
    return f"{krok}: {re.sub(r'[0-9]+', '#', co)}"


def problemy(k, kroky: dict) -> tuple:
    """Čo dnes nie je v poriadku: kľúč -> (krok, zistenie), a kroky, ktoré sa nedali posúdiť.

    Krok, ktorý stojí na pokazenom kroku, sa neposudzuje. Človek má dostať príčinu, nie desať jej následkov.
    """
    najdene, zle, preskocene = {}, set(), set()
    for id_ in _poradie(kroky):
        krok = kroky[id_]
        if set(krok.zavisi) & (zle | preskocene):
            preskocene.add(id_)
            continue
        try:
            zistenia = K.over_krok(_BezOpakovania(krok) if hasattr(krok, "vlastne") else krok, k)
        except Exception as e:       # beží to samo, o nečakanej chybe by sa inak nikto nedozvedel
            zistenia = [K.Zistenie(False, f"Krok {id_} sa nedá skontrolovať: {e}", f"Spustite bin/domov over {id_}.")]
        for z in zistenia:
            if not z.ok:
                zle.add(id_)
                najdene[kluc_problemu(id_, z.co)] = (id_, z)
    return najdene, preskocene


class _BezOpakovania:
    """Záverečný krok kontroluje aj všetky ostatné. Tu už skontrolované sú, stačí jeho vlastná časť."""

    def __init__(self, krok):
        self.over = krok.vlastne


def _poradie(kroky: dict) -> list:
    """Najprv to, od čoho krok závisí."""
    hotove: list = []

    def pridaj(id_):
        for z in kroky[id_].zavisi:
            pridaj(z)
        if id_ not in hotove:
            hotove.append(id_)
    for id_ in sorted(kroky):
        pridaj(id_)
    return hotove


def text_upozornenia(nove: list) -> str:
    casti = [f"{z.co} Čo s tým: {z.rada or 'povedzte to agentovi.'}" for z in nove[:NAJVIAC]]
    if len(nove) > NAJVIAC:
        casti.append(f"Ostatné ({len(nove) - NAJVIAC}) vypíše príkaz bin/domov over.")
    return "\n\n".join(casti)


def nocna(k, kroky: dict, *, cas=time.time) -> A.Vysledok:
    """Jedna nočná kontrola. Kód 0 = všetko v poriadku, 1 = niečo treba pozrieť."""
    try:
        with A.jediny_beh():                    # počas aktualizácie by sa dom zdal pokazený
            return _nocna(k, kroky, cas())
    except A.PraveBezi:
        return A.Vysledok(0, "Práve beží aktualizácia, kontrola bude zajtra v noci.", {"nove": []})


def _nocna(k, kroky: dict, teraz: float) -> A.Vysledok:
    stare = nacitaj_stav()
    dnes, preskocene = problemy(k, kroky)
    stav = {p: h for p, h in stare.items() if h["krok"] in preskocene}
    stav.update({p: stare.get(p) or {"krok": id_, "od": teraz, "povedane": False} for p, (id_, _) in dnes.items()})
    nove = [p for p in dnes if not stav[p]["povedane"] and teraz - stav[p]["od"] >= DVE_NOCI]
    if nove and _povedz(k, nove, [dnes[p][1] for p in nove]):
        stav.update({p: {**stav[p], "povedane": True} for p in nove})
    A._zapis_json(STAV_SUBOR, {"cas": teraz, "problemy": stav})
    text = "\n".join(z.co for _, z in dnes.values()) or "Všetko je v poriadku."
    return A.Vysledok(1 if dnes else 0, text, {"nove": [dnes[p][1].co for p in nove]})


def _povedz(k, kluce: list, zistenia: list) -> bool:
    """Každá správa má vlastné označenie, aby neprepísala staršiu, ktorú človek ešte nečítal."""
    id_ = ID_UPOZORNENIA + hashlib.sha256("\n".join(kluce).encode("utf-8")).hexdigest()[:8]
    out = A._program(k, A.UPOZORNENIE, "--nadpis", NADPIS, "--id", id_, vstup=text_upozornenia(zistenia))
    return out is not None and out.kod == 0
