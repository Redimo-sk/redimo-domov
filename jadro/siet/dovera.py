"""Vlastné hodnotenie iných domov: komu verí tento dom a prečo (docs/SIET.md, Hodnotenie prínosu).

Podľa neho sa dom rozhoduje. Spoločné číslo z uzávierky je len informácia, preto to ide aj bez centrály a bez uzávierky.
Počíta sa v celých číslach a nezávisí od poradia zápisov. Deň sa podáva zvonka.

  vlastne(pocty)               -1000 až 999 z toho, čo si dom overil u seba
  povest(hlasy)                -99 až 99 z hodnotení, ktoré zverejnili iné domy, len jeden krok ďaleko
  Dovera(sklad, ja, den)       hodnotenie každého domu; `daj`, `poradie`, `ponuknut`, `ponuky`, `najviac`
  zapis_skusenost(...)         čo dom zistil o jednom zápise zo siete; ostáva doma
  na_zverejnenie(dovera, …)    ktoré zverejnené hodnotenia už neplatia a čo má byť namiesto nich

Povesť samotných nových a navzájom sa chváliacich domov neprekročí 9 bodov. Rozhoduje len povesť z hlasov domov, ktoré si dom
overil, a pod 10 bodov ani tá. Koľkokoľvek falošných domov preto nezmení ani poradie, ani ponuku, ani spolu s pravými hlasmi.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import hodnotenie as ho
from . import zapis
from .zapis import ChybaSiete

PRAX_DNI = 14                       # riešenie sa osvedčilo, keď v dome ostalo aspoň toľko dní
ZACIATOK = 4                        # jedna skúsenosť ešte nie je istota
DOBRE = {"ponechane": 3, "pomohlo": 1, "potvrdeny": 1}
ZLE = {"vratene": 3, "vyvrateny": 1}
POSUDKY_NAJVIAC = 2                 # potvrdiť známe je ľahké, posudky samy nikoho vysoko nevynesú
OSVEDCENY = 600
HODNOTY = {"skodi": -1000, "sklamal": -500, "pomohol": 500, "osvedceny": 1000}       # čo znamená zverejnené hodnotenie
CHVALA = ("pomohol", "osvedceny")
MALA_VAHA, STROP = 10, 100          # nový alebo navzájom sa chváliaci dom a všetci takí spolu
OPATRNOST = 1000                    # váha, ktorou povesť jedného domu ťahá k nule
ROZHODUJE = 10                      # menšia povesť nič nerozhodne; strop vyššie sa k nej nedostane
NEPONUKAT = -500                    # od koho sa dom sklamal viac, od toho riešenie na skúšku neponúkne
STAVY = {"riesenie": ("nasadene", "vratene", "skodlive"),
         **dict.fromkeys(("poznatok", "odporucanie", "sprava"), ("pomohlo", "skodlive"))}
_HORSIE = ("pomohlo", "nasadene", "vratene", "skodlive")
ZVEREJNI_NARAZ = 3                  # medzi dvoma uzávierkami; na zápisy človeka musí ostať miesto


# --- výpočet ----------------------------------------------------------------------------------------------------------


def _podiel(a: int, b: int) -> int:
    """Celé číslo smerom k nule, aby sa chvála a výčitka zaokrúhľovali rovnako."""
    return a // b if a >= 0 else -(-a // b)


def vlastne(pocty) -> int:
    """1000 · (dobré − zlé) / (dobré + zlé + 4). Jediné škodlivé riešenie preváži všetko dobré."""
    if pocty.get("skodlive"):
        return -1000
    posudky = min(pocty.get("potvrdeny", 0), POSUDKY_NAJVIAC)
    dobre = sum(b * (posudky if co == "potvrdeny" else pocty.get(co, 0)) for co, b in DOBRE.items())
    zle = sum(b * pocty.get(co, 0) for co, b in ZLE.items())
    return _podiel(1000 * (dobre - zle), dobre + zle + ZACIATOK)


def povest(hlasy) -> int:
    """`hlasy` sú (úroveň, váha hodnotiteľa); váha 0 je nový alebo navzájom sa chváliaci dom. Zaokrúhľuje sa raz."""
    overene = [(HODNOTY[co], vaha) for co, vaha in hlasy if vaha]
    ostatne = [HODNOTY[co] for co, vaha in hlasy if not vaha]
    n, ich_vaha = len(ostatne) or 1, min(MALA_VAHA * len(ostatne), STROP)
    sucet = n * sum(h * vaha for h, vaha in overene) + ich_vaha * sum(ostatne)
    return _podiel(100 * sucet, 1000 * n * (sum(vaha for _, vaha in overene) + ich_vaha + OPATRNOST))


@dataclass(frozen=True)
class Hodnotenie:
    """`pocty` je vlastná skúsenosť, `hlasy` zverejnené hodnotenia iných ako (úroveň, váha)."""
    uzol: str
    pocty: dict = field(default_factory=dict)
    hlasy: tuple = ()

    @property
    def priame(self) -> bool:
        """Skúsil dom od neho niečo sám? Posudky o cudzích riešeniach na to nestačia."""
        return any(self.pocty.get(x) for x in ("ponechane", "pomohlo", "vratene", "skodlive"))

    @property
    def vlastne(self) -> int:
        return vlastne(self.pocty)

    @property
    def cislo(self) -> int:
        """Na zobrazenie: povesť zo všetkých hlasov."""
        return self._s_povestou(povest(self.hlasy))

    @property
    def rozhoduje(self) -> int:
        """Podľa toho sa dom rozhoduje: povesť len z overených hlasov a pod 10 bodov žiadna, ani pri vlastnej skúsenosti."""
        p = povest([x for x in self.hlasy if x[1]])
        return self._s_povestou(p if abs(p) >= ROZHODUJE else 0)

    def _s_povestou(self, p: int) -> int:
        """Povesť posunie vlastnú skúsenosť najviac o polovicu, nikdy ju neotočí."""
        v = self.vlastne
        if not self.overene or v == -1000:
            return v or p
        najviac = abs(v) // 2
        return max(-999, min(999, v + max(-najviac, min(najviac, p))))

    @property
    def overene(self) -> bool:
        """Je tu akákoľvek vlastná skúsenosť, aj posudok?"""
        return any(self.pocty.get(x) for x in (*DOBRE, *ZLE, "skodlive"))

    @property
    def uroven(self) -> str:
        v = self.vlastne
        if self.pocty.get("skodlive"):
            return "skodi"
        if v < 0:
            return "sklamal"
        if not self.priame:
            return "novy"
        return "zmiesany" if v == 0 else "osvedceny" if v >= OSVEDCENY else "pomohol"

    @property
    def poradie(self) -> tuple:
        """Koho si dom overil v dobrom, je pred každým, koho pozná len z počutia, a koho v zlom, za ním."""
        trieda = -1 if self.vlastne < 0 else int(self.uroven in CHVALA)
        return trieda, self.rozhoduje

    @property
    def ponuknut(self) -> bool:
        return self.rozhoduje > (NEPONUKAT if self.overene else -ROZHODUJE)


# --- jednou vetou -----------------------------------------------------------------------------------------------------


_POCTY = {"ponechane": ("riešenie sa u vás osvedčilo", "riešenia sa u vás osvedčili", "riešení sa u vás osvedčilo"),
          "pomohlo": ("rada pomohla", "rady pomohli", "rád pomohlo"),
          "potvrdeny": ("posudok sa potvrdil", "posudky sa potvrdili", "posudkov sa potvrdilo"),
          "vratene": ("riešenie sa vrátilo", "riešenia sa vrátili", "riešení sa vrátilo"),
          "vyvrateny": ("posudok sa nepotvrdil", "posudky sa nepotvrdili", "posudkov sa nepotvrdilo"),
          "skodlive": ("vec uškodila", "veci uškodili", "vecí uškodilo"),
          "skusa": ("riešenie ešte skúšate", "riešenia ešte skúšate", "riešení ešte skúšate")}


def _pocet(n: int, tvary) -> str:
    return f"{n} {tvary[0] if n == 1 else tvary[1] if n <= 4 else tvary[2]}"


def _o_povesti(h: Hodnotenie) -> str:
    if not h.hlasy:
        return ""
    if not any(vaha for _, vaha in h.hlasy):
        return "hodnotia ho len domy, ktoré ešte nepoznáte, a to nič nerozhodne"
    p = povest(h.hlasy)
    return ("domy, ktorým veríte, ho " + ("chvália" if p > 0 else "nechvália")) if p else "domy, ktorým veríte, sa na ňom nezhodnú"


def veta(h: Hodnotenie, spolocne: int | None = None) -> str:
    """Prečo má dom také hodnotenie. Spoločné číslo je len na porovnanie."""
    casti = [_pocet(h.pocty[co], tvary) for co, tvary in _POCTY.items() if h.pocty.get(co)]
    dovod = ", ".join([*(casti or ["vlastnú skúsenosť s ním ešte nemáte"]), *([x] if (x := _o_povesti(h)) else [])])
    inak = f" Spoločné číslo siete je {spolocne} z 1000, u vás však platí vaše." if spolocne is not None else ""
    return f"Vaše hodnotenie {str(h.cislo).replace('-', '−')} z 1000: {dovod}.{inak}"


# --- zo skladu --------------------------------------------------------------------------------------------------------


def _zapisy(sklad, *druhy, stavy=("platny",)) -> list:
    """[(id, hlavička, telo)] podľa autora a čísla. Rozdvojený denník má pevné poradie podľa id."""
    d, s = (",".join(["%s"] * len(x)) for x in (druhy, stavy))
    return [(r["id"], json.loads(r["hlavicka"]), json.loads(r["telo"])) for r in sklad.db.riadky(
        f"SELECT z.id, z.hlavicka, t.telo FROM siet_zapisy z JOIN siet_tela t ON t.id=z.id WHERE z.druh IN ({d}) "
        f"AND z.stav IN ({s}) ORDER BY z.uzol, z.cislo, z.id", *druhy, *stavy)]


def _riesenia(sklad) -> dict:
    """{id zápisu: (autor, odtlačok balíka)} z denníkov aj z katalógu iných úsekov."""
    von = {r["id"]: (r["uzol"], r["balik"]) for r in sklad.db.riadky(
        "SELECT id, uzol, balik FROM siet_katalog WHERE balik IS NOT NULL")}
    von.update({i: (h["uzol"], t["odtlacok"]) for i, h, t in _zapisy(sklad, "riesenie", stavy=("platny", "cudzi"))})
    return von


def _z_dennika(sklad, ja) -> dict:
    """{odtlačok balíka: (stav, odkedy)} z vlastných zápisov o nasadení a z odpovedí človeka po 30 a 90 dňoch."""
    von = {}
    for _, h, t in _zapisy(sklad, "nasadenie", "hodnotenie"):
        den = h["cas"][:10]
        if h["uzol"] != ja:
            continue
        if h["druh"] == "nasadenie":
            von[t["odtlacok"]] = ("nasadene" if t["podarilo"] else "vratene", den)
        elif t["znamka"] >= 3:
            von[t["odtlacok"]] = ("nasadene", (date.fromisoformat(den) - timedelta(days=t["dni"])).isoformat())
        else:
            von.pop(t["odtlacok"], None)            # používal ho, ale nadšený nebol: ani dobré, ani zlé
    return von


class _Skusenosti:
    """Čo si dom overil: {(autor, vec): (stav, odkedy)}. Vec je odtlačok balíka, pri rade id zápisu. Balík, ktorý sa nedá pripísať
    jednému autorovi, je v `nepripisane`: body nikomu nedá, ale ako dopadol, platí ďalej."""

    def __init__(self, sklad, ja):
        self.riesenia, self.veci = _riesenia(sklad), {}
        autori, dennik = defaultdict(set), _z_dennika(sklad, ja)
        for uzol, balik in self.riesenia.values():
            autori[balik].add(uzol)
        for balik, x in dennik.items():
            if len(autori[balik]) == 1:             # čo ponúkajú dvaja, sa nedá pripísať ani jednému
                self.veci[next(iter(autori[balik])), balik] = x
        povedane = {}
        for r in sklad.db.riadky("SELECT vec, uzol, stav, den FROM siet_skusenosti ORDER BY vec"):
            kluc = r["uzol"], self.riesenia.get(r["vec"], (None, r["vec"]))[1]
            x = r["stav"], r["den"]
            povedane[kluc] = max(povedane.get(kluc, x), x, key=lambda y: (_HORSIE.index(y[0]), y[1]))
        self.veci.update(povedane)                  # čo povedal človek, platí viac než odvodené
        self.veci = {k: x for k, x in self.veci.items() if k[0] != ja}
        povedal = {vec for _, vec in povedane}
        self.nepripisane = {b: x for b, x in dennik.items() if len(autori[b]) > 1 and b not in povedal}

    def pocty(self, dnes: str) -> tuple:
        """({uzol: počty}, {odtlačok balíka: osvedčil sa?})"""
        von, vysledky = defaultdict(Counter), {}
        for (uzol, vec), (stav, den) in [*self.veci.items(), *(((None, b), x) for b, x in self.nepripisane.items())]:
            if stav == "nasadene":
                ostalo = (date.fromisoformat(dnes) - date.fromisoformat(den)).days >= PRAX_DNI
                stav = "ponechane" if ostalo else "skusa"
            if uzol is not None:
                von[uzol][stav] += 1
            if stav not in ("skusa", "pomohlo"):
                vysledky[vec] = stav == "ponechane" and vysledky.get(vec, True)
        return von, vysledky


def _posudky(sklad, ja, vysledky, autori, pocty) -> None:
    """Posledný posudok každého domu o riešení, ktoré si dom overil sám."""
    posledne = {(h["uzol"], t["odtlacok"]): t["vysledok"] for _, h, t in
                (_zapisy(sklad, "posudok", stavy=("platny", "cudzi")) if vysledky else ())}
    for (kto, balik), vysledok in posledne.items():
        if balik in vysledky and kto != ja and (kto, balik) not in autori:
            pocty[kto]["potvrdeny" if (vysledok == "prijat") == vysledky[balik] else "vyvrateny"] += 1


def _zverejnene(sklad) -> dict:
    """{(kto, koho): úroveň alebo None, keď ju odvolal}: každému platí jeho posledný zápis o tom istom dome."""
    # Staršia verzia prijala nové zápisy bez výkladu tela. Pred prvým použitím overiť ich tvar.
    von = {}
    for _, h, t in _zapisy(sklad, "dovera"):
        if h.get("v") != 2:
            continue
        try:
            zapis.skontroluj_hlavicku(h)
            zapis.skontroluj_telo("dovera", t)
            if zapis.telo_patri(h, t):
                von[h["uzol"], t["uzol"]] = t["uroven"]
        except zapis.proto.ChybaProtokolu:
            continue
    return von


class _Navzajom:
    """Kto sa s kým chváli dookola, rovnakým pravidlom ako v spoločnom výpočte: vo veľkom kruhu bežného života len dvojica."""

    def __init__(self, zverejnene, ja):
        self.hrany = defaultdict(set)
        for (kto, koho), uroven in zverejnene.items():
            if uroven in CHVALA and ja not in (kto, koho):
                self.hrany[kto].add(koho)
        self.kruh = ho._kruhy(self.hrany)
        self.velkost, self.hodnotenych = Counter(self.kruh.values()), len({x for v in self.hrany.values() for x in v})

    def __call__(self, kto, koho) -> bool:
        k = self.kruh.get(kto)
        if k is None or k != self.kruh.get(koho):
            return False
        bezny = self.velkost[k] > ho.KRUH_NAJVIAC and 3 * self.velkost[k] > self.hodnotenych
        return not bezny or kto in self.hrany.get(koho, ())


class Dovera:
    """Hodnotenie všetkých domov, ako ich vidí dom `ja` v deň `den`. Bez vlastného kódu je prázdne a nič nemení."""

    def __init__(self, sklad, ja: str | None, den: str):
        self.sklad, self.ja, self.uzly, self.moje, self.zle = sklad, ja, {}, {}, set()
        if ja is None:
            return
        s = _Skusenosti(sklad, ja)
        pocty, vysledky = s.pocty(den)
        self.zle = {vec for vec, dobre in vysledky.items() if not dobre}
        _posudky(sklad, ja, vysledky, set(s.riesenia.values()), pocty)
        vlastne_ = {u: Hodnotenie(u, dict(p)) for u, p in pocty.items()}
        zverejnene = _zverejnene(sklad)
        self.moje = {koho: x for (kto, koho), x in zverejnene.items() if kto == ja}
        navzajom, hlasy = _Navzajom(zverejnene, ja), defaultdict(list)
        for (kto, koho), uroven in zverejnene.items():
            if uroven is None or ja in (kto, koho) or kto == koho:
                continue
            hodnotitel = vlastne_.get(kto, Hodnotenie(kto))
            if hodnotitel.vlastne >= 0:             # komu dom neverí, toho slovo sa neráta
                overeny = hodnotitel.uroven in CHVALA and not navzajom(kto, koho)
                hlasy[koho].append((uroven, hodnotitel.vlastne if overeny else 0))
        for u in {*vlastne_, *hlasy}:
            self.uzly[u] = Hodnotenie(u, vlastne_[u].pocty if u in vlastne_ else {}, tuple(sorted(hlasy.get(u, ()))))

    def daj(self, uzol) -> Hodnotenie:
        return self.uzly.get(uzol) or Hodnotenie(uzol)

    def poradie(self, uzol) -> tuple:
        """Viac je lepšie. Samo to stačí na zoradenie zostupne."""
        return self.daj(uzol).poradie

    def ponuky(self, zapisy: list) -> list:
        """Zápisy zo siete v poradí, v akom ich má dom vidieť, s vetou prečo. Čo by na skúšku neponúkol, chýba; vlastné nie."""
        von = [{**x, "dovera": veta(self.daj(x["uzol"])) if x["uzol"] != self.ja else ""} for x in zapisy
               if x["uzol"] == self.ja or self.daj(x["uzol"]).ponuknut and not {x["id"], x.get("odtlacok")} & self.zle]
        return sorted(von, key=lambda x: self.poradie(x["uzol"]), reverse=True)       # pri zhode ostane pôvodné poradie

    def susedia(self, uzly) -> list:
        """Koho sa dom pýta najradšej, od najlepšieho. Pri zhode toho, kto je v sieti dlhšie. Komu neverí, ten je na konci."""
        od = {r["uzol"]: r["od"] for r in self.sklad.db.riadky("SELECT uzol, MIN(od_uzavierky) AS od FROM siet_preukazy GROUP BY uzol")}
        return sorted(uzly, key=lambda u: (*(-x for x in self.poradie(u)), od.get(u, 0), u))

    def najviac(self, kolko: int = 3) -> list:
        """Komu dom verí najviac. Nikoho si nevymyslí: bez skúsenosti aj bez dobrej povesti je zoznam prázdny."""
        dobri = [h for h in self.uzly.values() if h.poradie > (0, 0) and h.ponuknut]
        return sorted(dobri, key=lambda h: (*(-x for x in h.poradie), h.uzol))[:kolko]


def spolocne(sklad) -> dict:
    """{uzol: spoločné číslo} z uzávierky, ak ho dom má. Rozhodnutia ho nečítajú, je len na porovnanie."""
    if sklad.deleny():
        return sklad.hodnotenia()
    tabulka = sklad.zoznam(sklad.posledna()["id"] or "", "tabulka") or {}
    return {u: r["hodnotenie"] for u, r in tabulka.get("uzly", {}).items() if "hodnotenie" in r}


def prehlad(dovera: Dovera) -> list:
    """Pre stav a stránku Domov: komu dom verí najviac a prečo."""
    cisla = spolocne(dovera.sklad)
    return [{"uzol": h.uzol, "hodnotenie": h.cislo, "spolocne": cisla.get(h.uzol), "veta": veta(h, cisla.get(h.uzol))}
            for h in dovera.najviac()]


# --- čo si dom zapíše a čo zverejní -----------------------------------------------------------------------------------


def _autor(sklad, vec: str) -> tuple:
    """(autor, druh) práve tohto zápisu, aj keď je len v katalógu."""
    r = sklad.db.jeden("SELECT uzol, druh FROM siet_zapisy WHERE id=%s AND stav<>'caka'", vec)
    if r:
        return r["uzol"], r["druh"]
    if x := sklad.polozka(vec):
        return x[0]["uzol"], x[0]["druh"]
    raise ChybaSiete("nenajdene", "Taký zápis v sieti nie je. Jeho id ukáže bin/domov siet precitaj.")


def zapis_skusenost(sklad, ja: str | None, vec: str, stav: str, den: str) -> str:
    """Zapamätá si, ako zápis v dome dopadol, a vráti kód jeho autora. `zabudni` skúsenosť zruší. Pri opakovanom `nasadene`
    platí prvý deň, inak by sa 14 dní nikdy nenaplnilo. Zabudnúť sa dá aj skúsenosť, ktorej pôvodný zápis tu už nie je."""
    if not zapis.ID(vec):
        raise ChybaSiete("tvar", "Id zápisu má 64 znakov. Ukáže ho bin/domov siet precitaj.")
    with sklad.db.transakcia():                     # pôvodný stav a deň sa čítajú v tej istej transakcii ako zápis
        stare = sklad.db.jeden("SELECT uzol, stav, den FROM siet_skusenosti WHERE vec=%s", vec)
        if stav == "zabudni" and stare:
            sklad.db.zmen("DELETE FROM siet_skusenosti WHERE vec=%s", vec)
            return stare["uzol"]
        uzol, druh = _autor(sklad, vec)
        if uzol == ja:
            raise ChybaSiete("vlastny", "Tento zápis je z vášho domu. Hodnotiť sa dajú len veci od iných.")
        if stav != "zabudni" and stav not in STAVY.get(druh, ()):
            smie = ", ".join((*STAVY[druh], "zabudni")) if druh in STAVY else "nič"
            raise ChybaSiete("stav", f"Pri zápise druhu {druh} sa dá povedať: {smie}.")
        sklad.db.zmen("DELETE FROM siet_skusenosti WHERE vec=%s", vec)
        if stav != "zabudni":
            den = stare["den"] if stare and stare["stav"] == stav else den
            sklad.db.zmen("INSERT INTO siet_skusenosti (vec, uzol, stav, den) VALUES (%s,%s,%s,%s)", vec, uzol, stav, den)
    return uzol


def chcene_urovne(dovera: Dovera) -> dict:
    """{uzol: úroveň}, ktorú má mať v sieti podľa vlastnej skúsenosti; kto tu chýba, nemá mať žiadnu."""
    return {u: h.uroven if h.priame and h.uroven in HODNOTY else None for u, h in dovera.uzly.items()}


def na_zverejnenie(dovera: Dovera, cakaju: dict, volnych: int) -> list:
    """[(uzol, úroveň alebo None)]: čo sa od posledného zverejnenia zmenilo. Hovorí sa len vlastná skúsenosť, nikdy povesť, inak
    by sa chvála šírila dookola. `cakaju` je {uzol: úroveň}, ktorá je už na ceste. Varovanie ide prvé, potom odvolanie."""
    platne, chcene = {**dovera.moje, **cakaju}, chcene_urovne(dovera)
    zmeny = [(u, chcene.get(u)) for u in {*platne, *chcene} if chcene.get(u) != platne.get(u) and dovera.sklad._preukazy(u)]
    zmeny.sort(key=lambda x: (x[1] != "skodi", x[1] is not None, x[0]))
    return zmeny[:max(0, volnych)]
