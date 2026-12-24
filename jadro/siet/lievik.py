"""Lievik: ako z vetiev tisícov až miliónov domov vznikne jedna overená verzia (docs/SIET.md, Od vetiev k verzii).

Nikto nečíta milión ponúk. Tri náhodné domy zopakujú testy, rovnaké zmeny sa spoja, riešenia tej istej poruchy sa
vyskúšajú v praxi a do vetvy oblasti ide najlepšie z nich. Čisté funkcie bez siete, databázy a hodín. Počíta sa v celých
číslach, aby každému vyšlo to isté.

  overovatelia, overenie            kto zopakuje testy a čo z toho vyplýva
  skupiny, pridel, skore, rebricek  spojenie rovnakých zmien, prax a poradie
  Oblasti, spravcovia, schvalena    komu súbor patrí a kto ho smie podpísať
  miesto, otvorene                  postupné vydanie, ktoré sa pri poruchách zastaví samo

Centrála má najvyššie právo a lievik nepotrebuje, výsledok je pre ňu odporúčanie.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from fnmatch import fnmatchcase
from math import isqrt

from .useky import cislo_losu, los
from .zapis import ChybaSiete, proto

OVEROVATELOV, PRI_SPORE, ZA_PRI_SPORE = 3, 7, 5
PRAX_DNI = 14
SPRAVCOV, PODPISOV = 5, 3               # vymieňajú sa po troch mesiacoch
MAX_OBLASTI = 64
CELOK = 10000                           # podiely sú v desaťtisícinách
STUPNE = (100, 1000, 5000, CELOK)       # 1, 10, 50 a 100 % domov
PO_HODINACH = {False: (0, 24, 72, 168), True: (0, 2, 6, 24)}        # bežné vydanie, bezpečnostná oprava
PRVYCH_DOMOV = 5                        # v malej sieti by jedno percento nebol nikto
OHLASOV, OHLASOV_STACI = 3000, 200      # ďalší stupeň čaká na výsledok 30 % domov alebo dvesto
MAX_ZLYHANI = 150
Z2 = (384, 100)                         # 1,96 na druhú


def dolna_hranica(za: int, spolu: int, stvorce: int) -> int:
    """Najnižší podiel, ktorý sa s výsledkom ešte znáša (Wilsonov interval, 95 %). Päť z piatich je menej než 480 z 500.
    `za` a `spolu` sú súčty váh, `stvorce` súčet ich štvorcov."""
    if spolu <= 0:
        return 0
    z, d = Z2
    odmocnina = isqrt(z * z * stvorce * stvorce + 4 * z * d * za * (spolu - za) * stvorce) + 1
    return max(0, CELOK * (2 * d * za * spolu + z * stvorce - odmocnina) // (2 * (d * spolu * spolu + z * stvorce)))


def _podiel(vysledky) -> int:
    """Dolná hranica podielu z [(váha, áno)]."""
    v = list(vysledky)
    return dolna_hranica(sum(x for x, ano in v if ano), sum(x for x, _ in v), sum(x * x for x, _ in v))


# --- zopakovanie testov u iných ----------------------------------------------------------------------------------


def overovatelia(balik: str, majak: str, kandidati, vynechaj=(), *, spor: bool = False, mlcia=()) -> list:
    """`majak` je prvá uzávierka, v ktorej ponuka je, preto ich autor pri písaní nepozná. Za mlčiaceho nastúpi ďalší.
    Pri spore ostávajú prví traja a pridajú sa štyria."""
    volni = los(majak, f"overenie {balik}", set(kandidati) - set(vynechaj) - set(mlcia))
    return volni[:PRI_SPORE if spor else OVEROVATELOV]


def overenie(vybrani: list, vysledky: dict) -> str:
    """"presla", "nepresla", "spor" alebo "caka" z {uzol: prešli testy}. Traja sa musia zhodnúť. Jediný nesúhlas nestačí na
    odmietnutie ani dvaja klamári na prijatie, rozhodne päť zo siedmich. V sieti s menej domami rozhodne centrála."""
    dali = [vysledky[u] for u in vybrani if u in vysledky]
    za, proti = sum(dali), len(dali) - sum(dali)
    if len(vybrani) <= OVEROVATELOV:
        if za and proti:
            return "spor"
        return "caka" if len(dali) < OVEROVATELOV else "presla" if za else "nepresla"
    if za >= ZA_PRI_SPORE:
        return "presla"
    return "nepresla" if proti > PRI_SPORE - ZA_PRI_SPORE else "caka"


def mylili_sa(vybrani: list, vysledky: dict) -> list:
    """Koho výsledok sa líši od konečného. Ich spoľahlivosť klesne."""
    konecny = overenie(vybrani, vysledky)
    return [u for u in vybrani if u in vysledky and konecny in ("presla", "nepresla") and vysledky[u] != (konecny == "presla")]


# --- rovnaké zmeny a riešenia tej istej poruchy ---------------------------------------------------------------------


@dataclass(frozen=True)
class Ponuka:
    id: str
    autor: str
    zmena: str              # `ponuka.Prijata.odtlacok_zmeny`
    porucha: str | None     # čo rieši; None je vylepšenie
    uzavierka: int          # prvá, v ktorej je


@dataclass(frozen=True)
class Riesenie:
    ponuka: Ponuka          # najstaršia
    autori: tuple           # kto zmenu zapísal v tej istej, prvej uzávierke; o uznanie sa delia
    tiez: tuple             # kto prišiel s rovnakou neskôr


def skupiny(ponuky) -> dict:
    """{vec: [riešenia]}. Tisíc rovnakých zmien je jedno riešenie. Poruchu určuje najstaršia ponuka, preto sa opísaním
    cudzej zmeny k inej poruche nedajú dve skupiny spojiť."""
    rovnake, von = defaultdict(list), defaultdict(list)
    for p in sorted(ponuky, key=lambda p: (p.uzavierka, p.id)):
        rovnake[p.zmena].append(p)
    for zmena, p in rovnake.items():
        autori = tuple(dict.fromkeys(x.autor for x in p if x.uzavierka == p[0].uzavierka))
        tiez = tuple(dict.fromkeys(x.autor for x in p if x.autor not in autori))
        von[p[0].porucha or zmena].append(Riesenie(p[0], autori, tiez))
    return dict(von)


def pridel(uzol: str, riesenia: dict):
    """Ktoré skúšobné riešenie dom dostane. `riesenia` sú {id: maják}, maják je prvá uzávierka s riešením. Keby si dom
    vyberal sám, dohodnutí hodnotitelia by si vždy vybrali kamaráta. Nové riešenie zmení len svoj podiel domov."""
    return min(riesenia, key=lambda i: cislo_losu(riesenia[i], "prax", [uzol, i])) if riesenia else None


@dataclass(frozen=True)
class Ohlas:
    uzol: str
    vaha: int               # `hodnotenie.vaha_uzla`, nové uzly majú malú
    pomohlo: bool
    dni: int


def skore(r: Riesenie, ohlasy, riesenia: dict) -> int:
    """Ráta sa posledný ohlas domu, ktorému riešenie pridelil los, po štrnástich dňoch a nie od autora."""
    posledne = {o.uzol: o for o in sorted(ohlasy, key=lambda o: o.dni)}
    return _podiel((o.vaha, o.pomohlo) for o in posledne.values()
                   if o.dni >= PRAX_DNI and o.uzol not in r.autori and pridel(o.uzol, riesenia) == r.ponuka.id)


def rebricek(skupiny_: dict, skore_: dict, domov: dict) -> list:
    """[(vec, víťazné riešenie)], prvé to, čo pomôže najviac domom. `domov` je {vec: koľkých sa týka}."""
    vitazi = {vec: min(r, key=lambda x: (-skore_.get(x.ponuka.id, 0), x.ponuka.uzavierka, x.ponuka.id))
              for vec, r in skupiny_.items()}
    s_praxou = {vec: r for vec, r in vitazi.items() if skore_.get(r.ponuka.id, 0)}
    return sorted(s_praxou.items(), key=lambda x: (-skore_[x[1].ponuka.id] * domov.get(x[0], 1), x[0]))


# --- oblasti a ich správcovia ------------------------------------------------------------------------------------------


class Oblasti:
    """Zoznam z `oblasti.json`. Každý súbor patrí práve do jednej, do prvej, ktorej vzor sedí."""

    def __init__(self, zoznam: list):
        mena = [o["meno"] for o in zoznam]
        if not 0 < len(zoznam) <= MAX_OBLASTI or len(set(mena)) != len(mena) or zoznam[-1]["subory"] != ["*"] or not zoznam[-1]["zaklad"]:
            raise ChybaSiete("oblasti", "Zoznam oblastí je chybný. Posledná musí byť základ a patrí do nej všetko ostatné.")
        self._zoznam = zoznam

    def _najdi(self, cesta):
        return next(o for o in self._zoznam if any(fnmatchcase(cesta, v) for v in o["subory"]))

    def zmeny(self, cesty) -> tuple:
        """Oblasti, ktorých sa zmena týka. Schváliť ju musí každá z nich."""
        return tuple(sorted({self._najdi(c)["meno"] for c in cesty}))

    def zaklad(self, cesty) -> bool:
        """Taká zmena ide k domom len hlavnou verziou, nikdy rovno z vetvy oblasti."""
        return any(self._najdi(c)["zaklad"] for c in cesty)


def spravcovia(oblast: str, prinosy: dict, hodnotenia: dict, predosli=(), majak: str = "") -> list:
    """Päť najlepšie hodnotených spomedzi tých, čo v oblasti naozaj prispeli. Doterajší dajú miesto iným, ak ich je dosť.
    Prázdny zoznam znamená, že oblasť správcov nemá a rozhoduje centrála alebo rada."""
    vsetci = [u for u, n in prinosy.items() if n > 0 and u in hodnotenia]
    ini = [u for u in vsetci if u not in predosli]
    kandidati = ini if len(ini) >= SPRAVCOV else vsetci
    poradie = sorted(kandidati, key=lambda u: (-hodnotenia[u], cislo_losu(majak, f"spravca {oblast}", u)))
    return poradie[:SPRAVCOV] if len(poradie) >= SPRAVCOV else []


def schvalena(oblasti, podpisali: dict, spravcovia_: dict, autori=()) -> bool:
    """Traja správcovia každej dotknutej oblasti podpísali ten istý výsledný celok. Vlastnú zmenu si nikto neschváli."""
    return bool(oblasti) and all(
        len((set(podpisali.get(o, ())) & set(spravcovia_.get(o, ()))) - set(autori)) >= PODPISOV for o in oblasti)


# --- postupné vydanie ----------------------------------------------------------------------------------------------------


def miesto(uzol: str, verzia: str) -> int:
    """0 až 9 999. Pri každej verzii iné, aby neboli prví vždy tí istí."""
    return int.from_bytes(hashlib.sha256(b"redimo-domov-vydanie/v1\n" + proto.canonical([uzol, verzia])).digest()[:8], "big") % CELOK


def otvorene(domov: int, hodin: int, vysledky, *, bezpecnostna: bool = False, povolene: bool = False) -> int:
    """Domy s `miesto` menším než výsledok smú vydanie nasadiť. Počíta si to každý sám z podpísaných výsledkov
    [(váha, podarilo sa)], príkaz centrály netreba. Nula znamená, že sa vydanie zastavilo.

    `povolene` je podpísané rozhodnutie centrály alebo rady, že sa pokračuje napriek hláseným poruchám."""
    v = list(vysledky)
    if not povolene and _podiel((vaha, not ano) for vaha, ano in v) > MAX_ZLYHANI:
        return 0
    smu = [max(s, min(CELOK, -(-PRVYCH_DOMOV * CELOK // max(domov, 1)))) for s in STUPNE]
    teraz = smu[0]
    for cakat, novy in zip(PO_HODINACH[bezpecnostna][1:], smu[1:]):
        if hodin < cakat or not povolene and len(v) < min(OHLASOV_STACI, domov * teraz * OHLASOV // CELOK ** 2):
            break
        teraz = novy
    return teraz
