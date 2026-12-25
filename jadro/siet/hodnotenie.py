"""Hodnotenie uzlov: dôveryhodnosť, spoľahlivosť, prínos, vek, úroveň a váha (docs/SIET.md).

Čistá funkcia bez siete, databázy a hodín. Počíta len v celých číslach, preto na každom stroji vyjde to
isté, aj keď zápisy prišli v inom poradí. Vstupom je denník, uzávierky a tabuľka z predošlej uzávierky,
ktorej odtlačok predošlá uzávierka nesie. Z nej sa berie váha hodnotiteľov a uzavreté mesiace činnosti:
bez nej by si uzol vedel činnosť spätne dopísať zápismi so starou uzávierkou.

  vypocitaj(zapisy, …)        hodnotenie každého uzla, dôvody bodov, podozrivé kruhy a tabuľka
  spoj_tabulky, rozloz, zloz  základ výpočtu po delení alebo spojení úsekov a tabuľka po častiach
  udaj, uzol_z_udaja          čo z hodnotenia nesie súhrn úseku
  odtlacok(tabulka)           hodnota poľa `hodnotenie` v uzávierke
  poradie(uzly)               od najlepšieho; pri zhode starší uzol, potom menší odtlačok kódu
  veta(bod)                   dôvod bodu jednou vetou pre človeka

Každý bod má `zapis`, id toho, z čoho vznikol. Súčet bodov zložky a jej začiatku je presne jej hodnota.
O vylúčení výpočet nerozhoduje, vie len znížiť čísla.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date

from . import preukaz as pr
from . import useky as us
from . import zapis as zp
from .zapis import proto

VERZIA = 1
JEDNOTKA = 1000                     # váha 1 je 1000 tisícin
ZACIATOK_D, ZACIATOK_S = 500, 500
PRIJATY, PRIJATE_NAJVIAC = 25, 500
POKUTY = {"osobny_udaj": 150, "tajomstvo": 150, "nepravdivy_popis": 400}
ROZDVOJENIE = 200
VEK_MESIACOV = 36
PLNA_VAHA_MESIACOV = 24
NAJMENEJ_PROMILE = 100              # váha neklesne pod desatinu
NAJMENSIA_VAHA = JEDNOTKA * NAJMENEJ_PROMILE // 1000
NAMIETOK_NARAZ = 3
BODY_UCINKU = 200                   # za riešenie, po ktorom trápenie domov preukázateľne kleslo
STROP_NOVYCH_DELITEL = 4            # noví spolu najviac štvrtina váhy, ktorú dali vyššie úrovne
STROP_NOVYCH_NAJMENEJ = JEDNOTKA
KRUH_NAJVIAC = 10                   # väčší kruh, v ktorom je nad tretinu autorov, je bežný život siete
UROVNE = ("novy", "overeny", "spolahlivy", "oporny")
PRAHY = (("oporny", 650, 5), ("spolahlivy", 400, 5), ("overeny", 150, 1))    # úroveň, hodnotenie, prijaté
# floor(1000 / 2^(k/18)): riešenie za 18 mesiacov stratí polovicu, k je mesiac v poslednej osemnástine.
STARNUTIE = (1000, 962, 925, 890, 857, 824, 793, 763, 734, 707, 680, 654, 629, 606, 583, 561, 540, 519)

PRISPEVKY = frozenset(("poznatok", "odporucanie", "riesenie"))
CINNOST = PRISPEVKY | {"hodnotenie", "posudok"}      # a odpoveď v téme
ZLE_ROZHODNUTIA = frozenset(("vratene", "zrusene", "skryte"))


def _pevne_id(co: str) -> str:
    return hashlib.sha256(f"redimo-domov-{co}/v1".encode("ascii")).hexdigest()


# Dve veci o uzle, ktoré sa z denníka inak nedajú zistiť, nesú zápisy známeho druhu s pevným id.
VEC_OPORNY = _pevne_id("oporny")                        # `rozhodnutie` centrály: uzol splnil podmienky
VEC_BEZ_HODNOTENIA = _pevne_id("bez-hodnotenia")        # `preveruje` uzla: nechce byť hodnotený; zruší ho `vymaz`

VETY = {
    "prijaty": "Príspevok prijali do spoločnej knižnice alebo vydania.",
    "osobny_udaj": "V príspevku bol osobný údaj.",
    "tajomstvo": "V príspevku bolo heslo alebo iné tajomstvo.",
    "nepravdivy_popis": "Popis príspevku nebol pravdivý.",
    "skodlivy_kod": "Príspevok obsahoval škodlivý kód.",
    "rozdvojeny": "Denník sa rozdvojil: s jedným číslom vznikli dva rôzne zápisy.",
    "falosny_suhrn": "Uzol podpísal súhrn svojho úseku, ktorý nebol pravdivý.",
    "riesenie_prijate": "Riešenie prešlo posúdením.",
    "riesenie_vratene": "Riešenie sa vrátilo alebo sa po chybe stiahlo.",
    "pouzivane": "Riešenie používajú iné domácnosti a ohodnotili ho.",
    "znizilo": "Po riešení domy preukázateľne prestalo trápiť to, čo malo napraviť.",
    "cinny_mesiac": "V tomto mesiaci uzol prispel, odpovedal alebo hodnotil.",
    "tichy_mesiac": "V tomto mesiaci bol uzol v sieti, ale neprispel; ráta sa polovicou.",
}


@dataclass(frozen=True)
class Bod:
    zlozka: str         # D, S, P, V
    hodnota: int
    zapis: str          # id zápisu, pri tichom mesiaci id uzávierky, ktorá ho uzavrela
    dovod: str          # kľúč do VETY


@dataclass(frozen=True)
class Uzol:
    kod: str
    doveryhodnost: int
    spolahlivost: int
    prinos: int
    vek: int
    hodnotenie: int
    uroven: str
    vaha: int           # tisíciny
    cinnych: int        # činné mesiace bez porušenia
    od: str | None      # deň prvého preukazu s hlasom
    bez_hodnotenia: bool
    preveruje_sa: tuple # id bodov, ktoré sa pre námietku zatiaľ nerátajú
    body: tuple


@dataclass(frozen=True)
class Vysledok:
    uzly: dict          # kód -> Uzol
    tabulka: dict       # čo potrebuje ďalšia uzávierka; jej odtlačok je v uzávierke
    kruhy: tuple        # uzly, ktoré si dávajú hodnotenie prevažne navzájom; pre centrálu na preverenie
    katalog: tuple = () # (id zápisu, prijate alebo odporucane, uzávierka posledného použitia); do tabuľky ani odtlačku nejde


def veta(b: Bod) -> str:
    return f"{VETY[b.dovod]} ({b.hodnota:+d})"


def odtlacok(tabulka: dict) -> str:
    return proto.odtlacok(tabulka)


def poradie(uzly) -> list:
    return sorted(uzly, key=lambda u: (-u.hodnotenie, u.od or "9999",
                                       hashlib.sha256(u.kod.encode("ascii")).hexdigest()))


# --- celočíselné vzorce ----------------------------------------------------------------------------


def log100(vaha: int) -> int:
    """floor(100 · log2(1 + váha)), váha v tisícinách. Presne, bez desatinných čísel."""
    return ((JEDNOTKA + vaha) ** 100 // JEDNOTKA ** 100).bit_length() - 1


def body_riesenia(vaha: int, sucin: int, mesiacov: int) -> int:
    """100 · log2(1 + v) · (h - 1) / 4, za každých 18 mesiacov polovica. `sucin` je súčet váha · (známka - 1).
    Zaokrúhľuje sa raz, nadol. Najnižšia známka nepridá nič, inak by pomohlo aj riešenie, ktoré nik nechce."""
    if vaha <= 0:
        return 0
    return (log100(vaha) * sucin * STARNUTIE[mesiacov % 18]
            // (vaha * 4 * 1000 * 2 ** (mesiacov // 18)))


def vaha_uzla(hodnotenie: int, cinnych: int) -> int:
    """1 až 5 podľa hodnotenia, krátené, kým uzol nemá dva roky činnosti; v tisícinách."""
    promile = max(NAJMENEJ_PROMILE, 1000 * min(cinnych, PLNA_VAHA_MESIACOV) // PLNA_VAHA_MESIACOV)
    return (JEDNOTKA + 4 * hodnotenie) * promile // 1000


def hodnotenie_zo_zloziek(d: int, s: int, p: int, v: int) -> int:
    return d * (3 * s + 5 * p + 2 * v) // 10000


def mesiacov(od: str, den: str) -> int:
    """Koľko celých mesiacov uplynulo; deň, ktorý v mesiaci chýba, nahradí jeho posledný."""
    a, b = date.fromisoformat(od), date.fromisoformat(den)
    m = (b.year - a.year) * 12 + b.month - a.month
    return max(0, m - (pr.posun_mesiace(od, m) > den))


def _zloz_novych(vyssie, novi):
    strop = max(vyssie[0] // STROP_NOVYCH_DELITEL, STROP_NOVYCH_NAJMENEJ)
    n = min(novi[0], strop)
    return vyssie[0] + n, vyssie[1] + (novi[1] * n // novi[0] if novi[0] else 0)


# --- čítanie denníka ----------------------------------------------------------------------------------


class _Dennik:
    """Zápisy zoradené a prezreté raz. Nič v ňom nezávisí od poradia, v akom prišli."""

    def __init__(self, zapisy, uzavierky, centrala, usek=False):
        self.uzavierky, self.usek = uzavierky, usek
        self.zapisy = {zp.id_zapisu(h): (h, t) for h, t in zapisy}
        poradie_ = sorted(self.zapisy, key=lambda i: (self.zapisy[i][0]["uzol"], self.zapisy[i][0]["cislo"], i))
        self.uzla = defaultdict(list)
        self.podla_druhu = defaultdict(list)
        for i in poradie_:
            h, t = self.zapisy[i]
            self.uzla[h["uzol"]].append(i)
            if t is not None and zp.znama(h):
                self.podla_druhu[h["druh"]].append(i)
        self.balik = defaultdict(list)
        for i in self.podla_druhu["riesenie"]:
            self.balik[self.zapisy[i][1]["odtlacok"]].append(i)
        self._rozhodnutia(centrala)

    def _rozhodnutia(self, centrala):
        """Posledné rozhodnutie o každom zápise: (výsledok, dôvod, id, uzávierka). Berie sa len od centrály
        a z výsledkov rady v uzávierkach. Posudok ani tvrdenie iného uzla nikomu body nevezme."""
        udalosti, self.oporne, self.namietky, self.odporucane = [], {}, {}, {}
        self.ucinne = {}                    # zápis -> (id rozhodnutia, uzávierka), že naozaj pomohol
        for i in self.podla_druhu["rozhodnutie"]:
            h, t = self.zapisy[i]
            n = h["uzavierka"][0]
            if h["uzol"] == centrala(n):
                udalosti.append(((n, 0, h["cislo"], i), t["vec"], t["uzol"], t["vysledok"], t["dovod"], i, n))
        for n, u in self.uzavierky.items():
            for p, v in enumerate(u["hlasovania"]):
                navrh = self.zapisy.get(v["navrh"])
                if (navrh and navrh[1] is not None and navrh[0]["druh"] == "navrh"
                        and navrh[1]["vec"] in ("poznatok", "riesenie", "ucinok") and v["vysledok"] in ("prijate", "zrusene")):
                    udalosti.append(((n, 1, p, v["navrh"]), navrh[1]["odtlacok"], None, v["vysledok"],
                                     "pomohlo" if navrh[1]["vec"] == "ucinok" else None,
                                     v["navrh"], n))
                elif navrh and navrh[1] is not None and navrh[0]["druh"] == "navrh" and v["vysledok"] == "odporucane":
                    if zapis := self._vec(navrh[1]["odtlacok"], None):
                        self.odporucane[zapis] = n
        self.rozhodnute = {}
        for _, vec, uzol, vysledok, dovod, i, n in sorted(udalosti, key=lambda u: u[0]):
            if vec == VEC_OPORNY and uzol:
                self.oporne[uzol] = vysledok == "prijate"
            elif vysledok in ("uznane", "zamietnute"):
                self.namietky[vec] = vysledok
            elif (zapis := self._vec(vec, uzol)) and vysledok not in ("pozastavene", "vylucene"):
                if dovod == "pomohlo":      # uznanie navyše; prijaté už bolo a starne odvtedy
                    self._ucinok(zapis, vysledok, i, n)
                    if vysledok != "prijate" or self.rozhodnute.get(zapis, ("",))[0] == "prijate":
                        continue
                self.rozhodnute[zapis] = (vysledok, dovod, i, n)

    def _ucinok(self, zapis, vysledok, i, n):
        if vysledok == "prijate":
            self.ucinne.setdefault(zapis, (i, n))
        else:
            self.ucinne.pop(zapis, None)

    def _vec(self, vec, uzol):
        """Zápis, o ktorom sa rozhodlo. Keď ten istý balík ponúkajú dvaja a rozhodnutie nepovie ktorý, nedostane
        body nikto; inak by si cudzie riešenie privlastnil, kto ho skopíruje so staršou uzávierkou. V úseku nevidno, či ho
        neponúka aj niekto odinakiaľ, preto tam rozhodnutie musí uviesť zápis alebo uzol vždy."""
        if vec in self.zapisy:
            return vec
        if self.usek and uzol is None:
            return None
        ponuky = [i for i in self.balik.get(vec, ()) if uzol in (None, self.zapisy[i][0]["uzol"])]
        return ponuky[0] if len({self.zapisy[i][0]["uzol"] for i in ponuky}) == 1 else None

    def den(self, n):
        """Deň uzávierky; pred prvou platí deň prvej, None pri tej, ktorá sa ešte len počíta."""
        u = self.uzavierky.get(max(n, min(self.uzavierky, default=n)))
        return u and u["den"]

    def rozdvojenia(self, uzol) -> list:
        """[(id, uzávierka)] začiatkov rozdvojenia. Súvislý úsek dvojíc je jedna príhoda, napríklad zlá obnova."""
        cisla = defaultdict(list)
        for i in self.uzla[uzol]:
            cisla[self.zapisy[i][0]["cislo"]].append(i)
        return [(ids[0], max(self.zapisy[i][0]["uzavierka"][0] for i in ids))
                for c, ids in cisla.items() if len(ids) > 1 and len(cisla.get(c - 1, ())) < 2]


# --- hodnotenia medzi uzlami ------------------------------------------------------------------------------


def _kruhy(hrany: dict) -> dict:
    """Uzol -> číslo kruhu. Dva uzly sú v jednom, keď od každého vedie reťaz hodnotení k druhému (Tarjan)."""
    index, najnizsi, zasobnik, v_kruhu, pocet = {}, {}, [], {}, 0
    for koren in sorted(hrany):
        if koren in index:
            continue
        praca = [(koren, iter(sorted(hrany[koren])))]
        index[koren] = najnizsi[koren] = len(index)
        zasobnik.append(koren)
        while praca:
            u, dalsie = praca[-1]
            for w in dalsie:
                if w not in index:
                    index[w] = najnizsi[w] = len(index)
                    zasobnik.append(w)
                    praca.append((w, iter(sorted(hrany.get(w, ())))))
                    break
                if w not in v_kruhu:
                    najnizsi[u] = min(najnizsi[u], index[w])
            else:
                praca.pop()
                if praca:
                    najnizsi[praca[-1][0]] = min(najnizsi[praca[-1][0]], najnizsi[u])
                if najnizsi[u] == index[u]:
                    while True:
                        w = zasobnik.pop()
                        v_kruhu[w] = pocet
                        if w == u:
                            break
                    pocet += 1
    return v_kruhu


class _Prinos:
    """Kto komu dal akú známku a s akou váhou."""

    def __init__(self, d: _Dennik, s_hlasom, predosla, preveruje, cudzi, cudzie_baliky):
        self.d, self.s_hlasom, self.preveruje = d, s_hlasom, preveruje
        self.vahy = {**(predosla["uzly"] if predosla else {}),
                     **{u: {"vaha": vaha, "uroven": uroven} for u, (_, vaha, uroven) in cudzi.items()}}
        self.stare = predosla or {"hodnotenia": {}, "sucty": {}}
        self.skupiny = defaultdict(list)            # (autor, modul, názov) -> prijaté verzie
        self.skupina_balika = {}
        for i in d.podla_druhu["riesenie"]:
            h, t = d.zapisy[i]
            kluc = (h["uzol"], t["modul"], " ".join(t["nazov"].casefold().split()))
            if d.rozhodnute.get(i, ("",))[0] == "prijate" and d.rozhodnute[i][2] not in preveruje:
                self.skupiny[kluc].append(i)
                self.skupina_balika[t["odtlacok"]] = kluc
            elif len({d.zapisy[j][0]["uzol"] for j in d.balik[t["odtlacok"]]}) == 1:
                self.skupina_balika.setdefault(t["odtlacok"], kluc)
        self._posledne()
        self.hrany = defaultdict(set)               # len prijaté riešenia, inak by kruhy menili falošné uzly
        for kto, skupina in self.znamky:
            if skupina in self.skupiny:
                self.hrany[kto].add(skupina[0])
        for i in d.podla_druhu["hodnotenie"] if cudzie_baliky else ():     # náš uzol hodnotí autora z iného úseku
            autor = cudzie_baliky.get(d.zapisy[i][1]["odtlacok"])
            if autor and autor != d.zapisy[i][0]["uzol"]:
                self.hrany[d.zapisy[i][0]["uzol"]].add(autor)
        self.v_kruhu = _kruhy(self.hrany)
        self.velkost = Counter(self.v_kruhu.values())
        self.autorov = len({skupina[0] for skupina in self.skupiny})
        self._zanechane()

    def _posledne(self):
        """Každá domácnosť má na jedno riešenie jednu známku, poslednú, aj keď vyjde viac jeho verzií."""
        self.znamky = {}
        for i in self.d.podla_druhu["hodnotenie"]:      # zoradené podľa uzla a čísla, posledná prepíše staršie
            h, t = self.d.zapisy[i]
            skupina = self.skupina_balika.get(t["odtlacok"])
            if skupina and h["uzol"] in self.s_hlasom and h["uzol"] != skupina[0] and i not in self.preveruje:
                self.znamky[h["uzol"], skupina] = (i, t["odtlacok"], t["znamka"])

    def _vaha(self, kto, autor) -> tuple:
        """(váha hodnotiteľa z predošlej uzávierky, či je Nový); vzájomné hodnotenie má polovicu."""
        r = self.vahy.get(kto) or {"vaha": NAJMENSIA_VAHA, "uroven": "novy"}
        return r["vaha"] // (2 if self._navzajom(kto, autor) else 1), r["uroven"] == "novy"

    def _zanechane(self):
        """Známka, ktorej zápis už v denníku nie je (uzol odišiel alebo uplynula lehota), ostane len v súčte
        bez kódu. Zmazaná výmazom má hlavičku ďalej, tá sa stráca."""
        self.sucty = {b: list(s) for b, s in self.stare["sucty"].items() if b in self.d.balik}
        for b, znamky in self.stare["hodnotenia"].items():
            for i, (vaha, znamka, novy) in znamky.items():
                if i not in self.d.zapisy and b in self.d.balik:
                    s = self.sucty.setdefault(b, [0, 0, 0, 0])
                    s[2 * novy] += vaha
                    s[2 * novy + 1] += vaha * (znamka - 1)
        self.hodnotenia = defaultdict(dict)
        for (kto, skupina), (i, b, znamka) in self.znamky.items():
            vaha, novy = self._vaha(kto, skupina[0])
            self.hodnotenia[b][i] = [vaha, znamka, int(novy)]

    def _bezny_zivot(self, kruh) -> bool:
        """Keď ľudia skúšajú riešenia iných, spojí reťaz hodnotení skoro všetkých autorov. To nie je dohoda;
        keby sa rátala, získal by najviac ten, kto nikoho nehodnotí."""
        return self.velkost[kruh] > KRUH_NAJVIAC and 3 * self.velkost[kruh] > self.autorov

    def _navzajom(self, kto, autor) -> bool:
        kruh = self.v_kruhu.get(kto)
        if kruh is None or kruh != self.v_kruhu.get(autor):
            return False
        return not self._bezny_zivot(kruh) or kto in self.hrany.get(autor, ())

    def spocitaj(self, den) -> dict:
        """{autor: [(id riešenia alebo rozhodnutia o účinku, body, dôvod)]}"""
        triedy = defaultdict(lambda: [0, 0, 0, 0])      # váha a súčin vyšších úrovní, to isté pri nových
        for (_, skupina), (i, b, _) in self.znamky.items():
            vaha, znamka, novy = self.hodnotenia[b][i]
            triedy[skupina][2 * novy] += vaha
            triedy[skupina][2 * novy + 1] += vaha * (znamka - 1)
        for b, s in self.sucty.items():
            if skupina := self.skupina_balika.get(b):
                triedy[skupina] = [a + x for a, x in zip(triedy[skupina], s)]
        body = defaultdict(list)
        for skupina, verzie in sorted(self.skupiny.items()):
            vaha, sucin = _zloz_novych(triedy[skupina][:2], triedy[skupina][2:])
            i = max(verzie, key=lambda i: (self.d.rozhodnute[i][3], i))      # starne posledná prijatá verzia
            vek = mesiacov(self.d.den(self.d.rozhodnute[i][3]), den)
            body[skupina[0]].append((i, body_riesenia(vaha, sucin, vek), "pouzivane"))
            # Raz za riešenie, nie za každú jeho verziu.
            if ucinne := [x for j in verzie if (x := self.d.ucinne.get(j)) and x[0] not in self.preveruje]:
                r, n = max(ucinne, key=lambda x: (x[1], x[0]))
                vek = mesiacov(self.d.den(n), den)
                body[skupina[0]].append((r, BODY_UCINKU * STARNUTIE[vek % 18] // (1000 * 2 ** (vek // 18)), "znizilo"))
        return body

    def podozrive(self) -> tuple:
        """Kruhy, ktorých členovia majú viac hodnotení zvnútra než zvonka."""
        vnutri, zvonka, clenovia = Counter(), Counter(), defaultdict(list)
        for kto, autori in self.hrany.items():
            for autor in autori:
                (vnutri if self.v_kruhu[kto] == self.v_kruhu[autor] else zvonka)[self.v_kruhu[autor]] += 1
        for u, c in sorted(self.v_kruhu.items()):
            clenovia[c].append(u)
        return tuple(sorted(tuple(u) for c, u in clenovia.items()
                            if len(u) > 1 and not self._bezny_zivot(c) and vnutri[c] > zvonka[c]))


# --- jeden uzol ----------------------------------------------------------------------------------------------


def _postupne(zlozka, zaciatok, udalosti, vzorec):
    """Body sú rozdiely vzorca po každej udalosti, takže ich súčet so začiatkom dá presne výsledok."""
    hodnota, body = zaciatok, []
    for k, (i, dovod) in enumerate(udalosti, start=1):
        nova = vzorec([d for _, d in udalosti[:k]])
        body.append(Bod(zlozka, nova - hodnota, i, dovod))
        hodnota = nova
    return hodnota, body


def _d(dovody) -> int:
    if "skodlivy_kod" in dovody or "falosny_suhrn" in dovody:
        return 0
    pokuty = sum(POKUTY.get(d, ROZDVOJENIE if d == "rozdvojeny" else 0) for d in dovody)
    return max(0, ZACIATOK_D + min(PRIJATE_NAJVIAC, PRIJATY * dovody.count("prijaty")) - pokuty)


def _s(dovody) -> int:
    return 1000 * (dovody.count("riesenie_prijate") + 2) // (len(dovody) + 4)


def _namietane(d: _Dennik, uzol) -> tuple:
    """(id bodov, ktoré sa nerátajú, z nich tie, o ktorých sa ešte nerozhodlo, chce byť bez hodnotenia)."""
    uznane, caka, bez = [], [], False
    for i in d.uzla[uzol]:
        h, t = d.zapisy[i]
        if h["druh"] != "preveruje" or t is None:
            continue
        if t["zapis"] == VEC_BEZ_HODNOTENIA:
            bez = True
        elif d.namietky.get(t["zapis"]) == "uznane":
            uznane.append(t["zapis"])
        elif t["zapis"] not in d.namietky and t["zapis"] not in caka and len(caka) < NAMIETOK_NARAZ:
            caka.append(t["zapis"])
    return {*uznane, *caka}, tuple(caka), bez


def _falosne_suhrny(d: _Dennik, preukazy) -> list:
    """[(číslo uzávierky, id tej, ktorá súhrn zrušila)] za súhrny, ktoré uzol podpísal a námietka ich zvrátila."""
    von = []
    for n, u in d.uzavierky.items():
        if vinnici := us.delenie(u)["vinnici"]:
            majak = d.uzavierky[n - 1]["predosla"]
            if any(us.vinnik(zp.kid(p["podpisovy"]), majak) in vinnici for p in preukazy):
                von.append((n, zp.id_uzavierky(u)))
    return von


def _udalosti(d: _Dennik, uzol, nerata, falosne=()):
    """Udalosti dôveryhodnosti a spoľahlivosti v poradí rozhodnutí a mesiace s porušením ako dni."""
    pre_d, pre_s, porusenia = [], [], []
    for i in d.uzla[uzol]:
        if i not in d.rozhodnute:
            continue
        vysledok, dovod, r, n = d.rozhodnute[i]
        if r in nerata or i in nerata or dovod == "omyl":
            continue
        if vysledok == "prijate" and dovod != "bezpecnost" and d.zapisy[i][0]["druh"] in PRISPEVKY:
            pre_d.append((n, r, "prijaty"))
        elif vysledok in ZLE_ROZHODNUTIA and (dovod in POKUTY or dovod == "skodlivy_kod"):
            pre_d.append((n, r, dovod))
            porusenia.append(d.den(n))
        if d.zapisy[i][0]["druh"] == "riesenie" and vysledok in ("prijate", "vratene", "zrusene"):
            pre_s.append((n, r, "riesenie_prijate" if vysledok == "prijate" else "riesenie_vratene"))
    for n, i in falosne:
        pre_d.append((n, i, "falosny_suhrn"))
        porusenia.append(d.den(n))
    for i, n in d.rozdvojenia(uzol):
        if i not in nerata:
            pre_d.append((n, i, "rozdvojeny"))
            porusenia.append(d.den(n))
    return ([(i, x) for _, i, x in sorted(pre_d)], [(i, x) for _, i, x in sorted(pre_s)], porusenia)


def _cinny(d: _Dennik, uzol, po) -> str | None:
    """Prvý zápis s číslom nad `po`, ktorý sa ráta ako činnosť a nikto ho neodmietol."""
    for i in d.uzla[uzol]:
        h, t = d.zapisy[i]
        odpoved = h["druh"] == "sprava" and t is not None and t["tema"] is not None
        if (h["cislo"] > po and t is not None and (h["druh"] in CINNOST or odpoved)
                and d.rozhodnute.get(i, ("",))[0] not in ZLE_ROZHODNUTIA):
            return i
    return None


def _mesiace(d: _Dennik, uzol, od, den, uzavretie, stary):
    """Uzavreté mesiace sa už nemenia. Činnosť sa pozná podľa čísla zápisu, ktoré v denníku pribudlo od
    posledného uzavretia, nie podľa uzávierky, ktorú si uzol do zápisu napísal."""
    r = stary or {"mesiac": 0, "po": 0, "cinne": [], "tiche": []}
    teraz, cinne, tiche, po = mesiacov(od, den), list(r["cinne"]), list(r["tiche"]), r["po"]
    if teraz > r["mesiac"]:
        i = _cinny(d, uzol, po)
        (cinne if i else tiche).append([r["mesiac"], i or uzavretie])
        tiche += [[m, uzavretie] for m in range(r["mesiac"] + 1, teraz)]     # mesiace, keď sieť nemala uzávierku
        po = max((d.zapisy[i][0]["cislo"] for i in d.uzla[uzol]), default=po)
    return {"mesiac": teraz, "po": po, "cinne": cinne, "tiche": tiche}


def _vek(mesiace, porusene):
    cinne = [(m, i, 2) for m, i in mesiace["cinne"] if m not in porusene]
    tiche = [(m, i, 1) for m, i in mesiace["tiche"] if m not in porusene]
    hodnota, pol, body = 0, 0, []
    for _, i, k in sorted(cinne + tiche):
        pol += k
        nova = min(1000, 1000 * pol // (2 * VEK_MESIACOV))
        if nova != hodnota:         # po troch rokoch vek ďalej nerastie
            body.append(Bod("V", nova - hodnota, i, "cinny_mesiac" if k == 2 else "tichy_mesiac"))
        hodnota = nova
    return hodnota, body, len(cinne)


def _uroven(b, prijatych, oporny) -> str:
    for uroven, prah, treba in PRAHY:
        if b >= prah and prijatych >= treba and (uroven != "oporny" or oporny):
            return uroven
    return "novy"


# --- celý výpočet ------------------------------------------------------------------------------------------------


def vypocitaj(zapisy, *, den: str, uzavierky: dict, preukazy: dict, centrala, predosla: dict | None = None,
              cudzi: dict | None = None, cudzie_baliky: dict | None = None) -> Vysledok:
    """Hodnotenie pre uzávierku z dňa `den`.

    zapisy      (hlavička, telo alebo None) všetkých denníkov po koniec, ktorý uzávierka uvádza
    uzavierky   {číslo: telo} doterajších uzávierok
    preukazy    {uzol: [jeho preukazy]} uzlov s platným preukazom; kto odišiel, tu už nie je
    centrala    funkcia: číslo uzávierky -> kód uzla centrály
    predosla    tabuľka z predošlej uzávierky, None len pri prvej
    cudzi       len pre úsek: {uzol: [uzávierka, váha, úroveň]} hodnotiteľov z iných úsekov, ako ju dokázali. Kto tu nie je,
                toho známka sa neráta. `preukazy` sú vtedy len uzly úseku a `zapisy` aj cudzie zápisy o nich
    cudzie_baliky   len pre úsek: {odtlačok: autor} riešení tých istých hodnotiteľov, aby sa našlo vzájomné hodnotenie dvojice

    Odchody, ktoré uzávierka uvádza, sa musia spracovať pred výpočtom, inak by sa výsledky uzlov líšili.
    """
    d = _Dennik(zapisy, uzavierky, centrala, usek=cudzi is not None)
    zaciatky = {}
    for uzol, zoznam in preukazy.items():
        prvy = min((p for p in zoznam if p["hlas"]), key=lambda p: p["seria"], default=None)
        zaciatky[uzol] = min(d.den(prvy["od_uzavierky"]) or den, den) if prvy else None
    s_hlasom = {u for u, zoznam in preukazy.items() if max(zoznam, key=lambda p: p["seria"])["hlas"]}
    s_hlasom |= {u for u, (_, vaha, _) in (cudzi or {}).items() if vaha}
    namietky = {u: _namietane(d, u) for u in preukazy}
    prinos = _Prinos(d, s_hlasom, predosla, _vlastne_namietky(d, namietky), cudzi or {}, cudzie_baliky)
    body_p = prinos.spocitaj(den)
    stare = predosla["uzly"] if predosla else {}
    posledna = max(uzavierky, default=0)
    uzavretie = zp.id_uzavierky(uzavierky[posledna]) if posledna else zp.koren([])
    uzly, riadky = {}, {}
    for uzol in sorted(preukazy):
        mesiace = _mesiace(d, uzol, zaciatky[uzol] or den, den, uzavretie, stare.get(uzol))
        u = _uzol(d, uzol, zaciatky[uzol], mesiace, body_p.get(uzol, ()), namietky[uzol], uzol in s_hlasom,
                  _falosne_suhrny(d, preukazy[uzol]))
        uzly[uzol] = u
        riadky[uzol] = {**mesiace, "od": u.od, "uroven": u.uroven, "vaha": u.vaha, "hodnotenie": u.hodnotenie,
                        "zlozky": [u.doveryhodnost, u.spolahlivost, u.prinos, u.vek]}
    tabulka = {"v": VERZIA, "den": den, "uzly": riadky, "sucty": prinos.sucty,
               "hodnotenia": dict(prinos.hodnotenia)}
    if cudzi is not None:       # váha cudzieho hodnotiteľa platí, kým nepríde s novým zápisom a dôkazom
        znamkovali = {d.zapisy[i][0]["uzol"] for i in d.podla_druhu["hodnotenie"]}
        tabulka["cudzi"] = {u: list(x) for u, x in cudzi.items() if u in znamkovali}
    return Vysledok(uzly, tabulka, prinos.podozrive(), _katalog(d, preukazy))


def _katalog(d: _Dennik, preukazy) -> tuple:
    """Prijaté a radou odporúčané príspevky, ktoré nikto nevrátil. Z verzií jedného riešenia len posledná prijatá. Použitie je
    prijatie a každá neskoršia známka."""
    naposledy = defaultdict(int)
    for i in d.podla_druhu["hodnotenie"]:
        h, t = d.zapisy[i]
        naposledy[t["odtlacok"]] = max(naposledy[t["odtlacok"]], h["uzavierka"][0])
    posledne = {}
    for i in [i for druh in sorted(PRISPEVKY) for i in d.podla_druhu[druh]]:
        h, t = d.zapisy[i]
        vysledok, _, _, n = d.rozhodnute.get(i, ("", None, None, 0))
        if h["uzol"] not in preukazy or vysledok in ZLE_ROZHODNUTIA or not (vysledok == "prijate" or i in d.odporucane):
            continue
        stav, n = ("prijate", n) if vysledok == "prijate" else ("odporucane", d.odporucane[i])
        pouzite = max(n, naposledy[i], naposledy[t["odtlacok"]] if h["druh"] == "riesenie" else 0)
        vec = (stav, h["uzol"], t["modul"], " ".join(t["nazov"].casefold().split())) if h["druh"] == "riesenie" else i
        posledne[vec] = max(posledne.get(vec, (0, 0, "", "", 0)), (n, h["cislo"], i, stav, pouzite))
    return tuple(sorted(x[2:] for x in posledne.values()))


def _vlastne_namietky(d, namietky) -> set:
    """Autor smie namietať rozhodnutie o svojom zápise a hodnotenie svojho riešenia, nie cudzie body."""
    platne = set()
    for uzol, (nerata, _, _) in namietky.items():
        for i in nerata:
            h, t = d.zapisy.get(i, (None, None))
            if h is None or t is None:
                continue
            ciele = d.balik.get(t["odtlacok"], ()) if h["druh"] == "hodnotenie" else [
                z for z, r in d.rozhodnute.items() if r[2] == i]
            if any(d.zapisy[c][0]["uzol"] == uzol for c in ciele):
                platne.add(i)
    return platne


def _uzol(d, uzol, od, mesiace, riesenia, namietky, hlas, falosne=()) -> Uzol:
    nerata, caka, bez = namietky
    if bez:
        return Uzol(uzol, 0, 0, 0, 0, 0, "novy", NAJMENSIA_VAHA if hlas else 0, 0, od, True, caka, ())
    pre_d, pre_s, porusenia = _udalosti(d, uzol, nerata, falosne)
    dov, body_d = _postupne("D", ZACIATOK_D, pre_d, _d)
    spol, body_s = _postupne("S", ZACIATOK_S, pre_s, _s)
    porusene = {mesiacov(od, x) for x in porusenia} if od else set()
    vek, body_v, cinnych = _vek(mesiace, porusene)
    pri, body_p = 0, []
    for i, hodnota, dovod in sorted(riesenia, key=lambda r: (-r[1], r[0])):
        body_p.append(Bod("P", min(1000, pri + hodnota) - pri, i, dovod))
        pri = min(1000, pri + hodnota)
    b = hodnotenie_zo_zloziek(dov, spol, pri, vek)
    prijatych = sum(x == "prijaty" for _, x in pre_d)
    return Uzol(uzol, dov, spol, pri, vek, b, _uroven(b, prijatych, d.oporne.get(uzol, False)),
                vaha_uzla(b, cinnych) if hlas else 0, cinnych, od, False, caka,
                (*body_d, *body_s, *body_p, *body_v))


# --- úsek --------------------------------------------------------------------------------------------------------------


def spoj_tabulky(tabulky) -> dict | None:
    """Z čoho sa počíta úsek: vlastná tabuľka, po delení tabuľka starého úseku, po spojení obe. Riadky uzlov, ktoré do úseku
    nepatria, výpočet nepoužije. Balík, ktorý ponúkajú dva úseky, má v oboch tie isté známky, preto sa súčty nesčítajú."""
    von = {"v": VERZIA, "den": "", "uzly": {}, "sucty": {}, "hodnotenia": {}, "cudzi": {}, "baliky": {}}
    for t in tabulky:
        von["den"] = max(von["den"], t["den"])
        von["uzly"].update(t["uzly"])
        for b, s in t["sucty"].items():
            von["sucty"][b] = [max(x) for x in zip(s, von["sucty"].get(b, s))]
        for b, znamky in t["hodnotenia"].items():
            von["hodnotenia"][b] = {**von["hodnotenia"].get(b, {}), **znamky}
        for u, x in t.get("cudzi", {}).items():
            von["cudzi"][u] = max(x, von["cudzi"].get(u, x))
        von["baliky"].update(t.get("baliky", {}))
    return von if tabulky else None


_CASTI = ("baliky", "cudzi", "hodnotenia", "sucty", "uzly", "zmazane")


def rozloz(tabulka: dict) -> list:
    """Tabuľka po riadkoch, aby sa dala poslať po častiach."""
    return [["", k, {} if k in _CASTI else h] for k, h in sorted(tabulka.items())] + [
        [cast, k, h] for cast in _CASTI if cast in tabulka for k, h in sorted(tabulka[cast].items())]


def zloz(riadky):
    """Opak `rozloz`, alebo None pri nezmysle. Či je to naozaj ona, povie odtlačok v súhrne."""
    t = {}
    for r in riadky:
        if (not isinstance(r, list) or len(r) != 3 or r[0] not in ("", *_CASTI) or not isinstance(r[1], str)
                or r[0] == "" and (r[1] in _CASTI) != (r[2] == {})):
            return None
        if r[0] == "":
            t.setdefault(r[1], r[2])
        else:
            t.setdefault(r[0], {})[r[1]] = r[2]
    return t


def udaj(u: Uzol, sol: str) -> list:
    """Čo z hodnotenia uzla nesie súhrn úseku, pozri `useky.UDAJ_HODNOTENIA`."""
    return [sol, u.kod, u.hodnotenie, u.uroven, u.vaha, u.cinnych, u.od]


def uzol_z_udaja(x: list) -> Uzol:
    """Hodnotenie, ktoré uzol dokázal zo súhrnu svojho úseku. Na zloženie rady stačí, zložky ani dôvody v ňom nie sú."""
    _, kod, hodnotenie, uroven, vaha, cinnych, od = x
    return Uzol(kod, 0, 0, 0, 0, hodnotenie, uroven, vaha, cinnych, od, False, (), ())
