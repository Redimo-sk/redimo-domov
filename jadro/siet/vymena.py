"""Výmena zápisov medzi dvoma uzlami, bez siete a bez hodín (docs/SIET.md, Výmena so susedom).

Jeden uzol sa pýta, druhý odpovedá. Najprv porovnajú jediný odtlačok všetkého. Pri rozdiele si pýtajúci
stiahne, čo mu chýba, a potom sa úlohy obrátia tým istým spojením. Stačí preto, že sa dovolá jeden z nich.
Stav rozhovoru drží len ten, kto sa pýta, a všetko prijaté hneď uloží: po prerušení pokračuje tam, kde bol.
Keď má sieť viac úsekov, rozdiely v úseku sa hľadajú po rozsahoch odtlačkov a sused z iného úseku dá len to, čo majú
všetky, a zápisy o našich uzloch.

  Vymena.rozhovor(kto)          generátor: dáva bajty žiadostí a prijíma bajty odpovedí
  Vymena.odpovedz(kto, bajty)   bajty odpovede, alebo None: susedovi sa neodpovedá
  Vymena.zisti_koniec(…)        kde podľa suseda končí vlastný denník
  Vymena.koho_volat(nahoda)     susedia v sieti s viacerými úsekmi
  Vymena.zober_suhrny(…)        súhrny úsekov pre toho, kto skladá uzávierku a úseky nedrží
  Strop                         denný prenos a miesto, pätina je vyhradená pre dôležité

`kto` je sieťový kľúč druhej strany, ktorý overilo spojenie. Všetko prijaté prejde kontrolou skladu. Kto
pošle dokázateľný nezmysel alebo priveľa správ, tomu sa na čas neodpovedá a nikto sa ho nepýta.

Dom, ktorého sused nepozná ani s preukazom, sa ho najviac raz za hodinu opýta na pokyn o vlastnom odchode (`odisiel`). Pokyn
vykoná, až keď nesie značku jeho preukazu a podpis, ktorý overí sklad. Potom `odisiel` drží pokyn, kým ho neprevezme služba.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import secrets
from bisect import bisect_left
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import timedelta

from . import hodnotenie as ho
from . import preukaz as pr
from . import dovera as do
from . import schranka as sch
from . import useky as us
from . import uzavierka as uz
from . import zapis
from .sklad import DRZI_SUHRNY, KOPIE, NAMIETOK, TVAR_DOKAZU_KONCA, TYKA_SA, VSETKO
from .zapis import ChybaSiete, proto

VERZIA = 1
# Žiadosť `odisiel` ide s týmto číslom. Starší program na ňu odpovie „verzia“ a nikoho nepotrestá, nový ju vybaví ako VERZIA.
VERZIA_ODCHODU = 2
VERZIA_DOKLADU = 3  # starší sused novú otázku slušne odmietne
MAX_SPRAVA = 256 * 1024
DAVKA = 128 * 1024              # po toľkoto bajtoch sa odpoveď uzavrie, zvyšok ide ďalšou
KUSOK = 64 * 1024               # časť balíka v jednej správe
PRIECINKOV = 64                 # na toľko častí sa delia uzly, porovnajú sa len rozdielne
MAX_ID = 500
MAX_UZLOV = 500
MAX_TEPOV = 2000
MAX_ROZROBENYCH = 8             # balíkov naraz v pamäti, spolu najviac 16 MB
MAX_SPRAV = 1200                # od jedného suseda za OKNO
MAX_NEZNAMYCH = 60              # žiadostí od neznámych uzlov spolu za OKNO
OKNO = timedelta(minutes=10)
MLCANIE = (timedelta(minutes=10), timedelta(hours=1), timedelta(hours=24))
ODPUSTENIE = timedelta(days=7)
MAX_PREDPON = 64                # rozsahov v jednej správe
MAX_ROZSAHOV = 16384            # v jednom porovnaní; toľko by nemal ani úsek s 50 000 uzlami, klamár by delil donekonečna
MAX_CUDZICH = 1500              # zápisov z iných úsekov v jednej správe
V_ROZSAHU = 16                  # toľko uzlov sa vymenuje, väčší rozsah sa rozdelí na šestnásť
MAX_VAH = 40                    # preukazov s dôkazom váhy v jednej správe
MAX_VETVA = 400                 # uzávierok, o ktoré sa dve reťaze smú líšiť, aby sa ešte porovnali samy
MAX_VETVA_BAJTOV = 8 * 1024 * 1024
HEX = "0123456789abcdef"
NEMA = timedelta(hours=1)       # kedy sa suseda znova spýtať na to, čo nemal
ZASTARANE = timedelta(hours=24)  # bez výmeny tak dlho: najprv výmazy, texty sa zatiaľ nevydajú

PRENOS_DENNE = 200 * 1024 * 1024
MIESTO = 2 * 1024 * 1024 * 1024

# Druhy, ktoré idú vždy, aj keď je bežný prenos alebo miesto vyčerpané.
DOLEZITE = frozenset(("uzavierka", "preukaz", "zrusenie", "vymaz", "hlas", "navrh", "rozhodnutie", "preveruje"))

_o, _z, _n, _c = proto._objekt, proto._zoznam, proto._null, proto._cislo
_VEC = lambda x: isinstance(x, dict)                    # presný tvar overí sklad
_VECI = _z(0, 5000, _VEC)
_IDS = _z(0, 5000, zapis.ID)
_NAROK = lambda x: (isinstance(x, list) and len(x) == 3 and zapis.OD_NULY(x[0]) and _n(zapis.ID)(x[1])
                    and zapis.OD_NULY(x[2]))
_ZAPIS = lambda x: isinstance(x, list) and len(x) == 2 and _VEC(x[0]) and _n(_VEC)(x[1])
_BASE64 = lambda x: isinstance(x, str) and len(x) <= KUSOK * 4 // 3 + 4


_USEK = lambda x: isinstance(x, list) and len(x) == 2 and _c(0, us.MAX_BITOV)(x[1]) and _c(0, (1 << x[1]) - 1)(x[0])
_KRATKY = proto._vzor(r"[0-9a-f]{12}")
_STAV = proto._vzor(r"[0-9a-f]{8}([0-9a-f]{16})?")       # preukazy, denník a cudzie zápisy o uzle, každé osem znakov
_MENO = proto._vzor(zapis.UZOL_RE.pattern + r"|[0-9]{1,5}/[0-9]{1,2}")          # uzol, alebo úsek v katalógu
# id zápisu, autor, uzávierka dôkazu jeho váhy, uzávierka, v ktorej súhrne už zápis je, a uzol, ktorého sa týka
_CUDZI = lambda x: (isinstance(x, list) and len(x) == 5 and zapis.ID(x[0]) and zapis.UZOL(x[1])
                    and zapis.OD_NULY(x[2]) and zapis.OD_NULY(x[3]) and _n(zapis.UZOL)(x[4]))
_VAHA = lambda x: isinstance(x, list) and len(x) == 2 and us.UDAJ_HODNOTENIA(x[0]) and us.TVAR_DOKAZU(x[1])


def _mapa(najviac, hodnota, kluc=zapis.UZOL):
    return lambda x: isinstance(x, dict) and len(x) <= najviac and all(kluc(k) and hodnota(h) for k, h in x.items())


# typ: (polia žiadosti, polia odpovede). Každá správa má navyše `v` a `t`.
TVARY = {
    "ahoj": ({"preukaz": _n(_VEC)},
             {"odtlacok": zapis.ID, "tepy": zapis.ID, "listy": _n(zapis.CISLO), "chce": proto._logicke}),
    "prehlad": ({}, {"uzavierka": zapis._uzavierka, "poverenia": zapis.ID, "odchody": zapis.ID,
                     "priecinky": _z(PRIECINKOV, PRIECINKOV, zapis.ID)}),
    "priecinky": ({"cisla": _z(1, PRIECINKOV, _c(0, PRIECINKOV - 1))},
                  {"priecinky": _z(1, PRIECINKOV, _o(
                      cislo=_c(0, PRIECINKOV - 1), preukazy=_mapa(5000, zapis.ID),
                      denniky=_mapa(5000, lambda x: zapis._uzavierka(x) and x[0] > 0)))}),
    "odchody": ({"po": _n(zapis.ID)}, {"veci": _VECI, "dalej": _n(zapis.ID)}),
    "poverenia": ({}, {"veci": _VECI}),
    "uzavierky": ({"od": zapis.OD_NULY}, {"veci": _VECI}),
    "preukazy": ({"uzly": _z(1, MAX_UZLOV, zapis.UZOL)},
                 {"uzly": _mapa(MAX_UZLOV, _o(preukazy=_VECI, zrusenia=_VECI))}),
    "idcka": ({"denniky": _mapa(MAX_UZLOV, _NAROK)}, {"denniky": _mapa(MAX_UZLOV, _IDS)}),
    "zapisy": ({"ids": _z(1, MAX_ID, zapis.ID)}, {"zapisy": _z(0, MAX_ID, _ZAPIS), "nemam": _IDS}),
    "tela": ({"ids": _z(1, MAX_ID, zapis.ID), "dolezite": proto._logicke},
             {"tela": _mapa(MAX_ID, _VEC, zapis.ID), "nemam": _IDS}),
    "tepy": ({"mam": _mapa(MAX_TEPOV, lambda x: isinstance(x, list) and len(x) == 2 and zapis.OD_NULY(x[0])
                           and zapis.CAS(x[1]))}, {"veci": _VECI}),
    "listy": ({"uzavierka": zapis.CISLO, "od": zapis.OD_NULY},
              {"listy": _z(0, 5000, zapis.STVORICA), "spolu": zapis.OD_NULY}),
    "balik": ({"odtlacok": zapis.ID, "od": _c(0, zapis.MAX_BALIK)},
              {"velkost": _c(0, zapis.MAX_BALIK), "kusok": _BASE64}),
    "potvrdenky": ({"baliky": _z(0, 50, zapis.ID)}, {"veci": _VECI}),
    "koniec": ({"vyzva": zapis.SOL},
               {"potvrdenka": _VEC, "hlavicka": _n(_VEC), "dokaz": _n(TVAR_DOKAZU_KONCA)}),
    "obrat": ({"cislo": _c(0, 100000), "odpoved": _n(_VEC)}, {"ziadost": _n(_VEC)}),
    # Ďalšie správy sa používajú, len keď má sieť viac úsekov.
    "usek": ({"drzi": _z(0, 8, _USEK)},
             {"drzi": _z(0, 8, _USEK), "uzavierka": zapis._uzavierka, "poverenia": zapis.ID, "odchody": zapis.ID,
              "katalog": zapis.ID, "suhrny": zapis.ID}),
    "suhrny": ({"usek": _USEK, "od": zapis.CISLO}, {"veci": _z(0, 100, _o(
        suhrn=us.TVAR_SUHRNU, podpisy=zapis.PODPISY, cesta=_n(zapis.TVAR_DOKAZU), namietky=_z(0, NAMIETOK, _VEC)))}),
    "zoznam": ({"suhrn": zapis.ID, "strom": proto._jedno(*us.OBSAH), "od": zapis.OD_NULY},
               {"polozky": _z(0, 5000, lambda x: isinstance(x, (list, str))), "spolu": zapis.OD_NULY}),
    "rozsahy": ({"usek": _n(_USEK), "sol": zapis.SOL, "predpony": _z(1, MAX_PREDPON, proto._vzor(r"[0-9a-f]{0,8}"))},
                {"rozsahy": _z(1, MAX_PREDPON, _o(predpona=proto._vzor(r"[0-9a-f]{0,8}"), odtlacky=_n(_z(16, 16, _KRATKY)),
                                                  uzly=_n(_mapa(V_ROZSAHU, _STAV, _MENO))))}),
    "katalog": ({"usek": _USEK, "od": zapis.OD_NULY},
                {"suhrn": _n(us.TVAR_SUHRNU), "cesta": _n(zapis.TVAR_DOKAZU), "polozky": _z(0, 5000, us.ZOZNAMY["katalog"]),
                 "spolu": zapis.OD_NULY}),
    "polozky": ({"ids": _z(1, MAX_ID, zapis.ID)}, {"zapisy": _z(0, MAX_ID, _ZAPIS), "nemam": _IDS}),
    "cudzie": ({"usek": _USEK, "uzly": _z(0, MAX_UZLOV, zapis.UZOL), "po": _n(zapis.ID)},
               {"zapisy": _z(0, MAX_CUDZICH, _CUDZI), "dalej": _n(zapis.ID)}),
    "vahy": ({"uzly": _z(1, MAX_VAH, zapis.UZOL)},
             {"uzly": _mapa(MAX_VAH, _o(preukazy=_VECI, zrusenia=_VECI, vaha=_n(_VAHA)))}),
    "kontakty": ({"usek": _USEK}, {"veci": _z(0, us.KONTAKTOV, _VEC)}),
    # Pýta sa len centrála: kde je podľa člena rady reťaz uzávierok a jeho kľúč na ďalší týždeň.
    "rada": ({"vyzva": _n(zapis.SOL)}, {"vrchol": _n(_VEC), "clenstvo": _n(_VEC)}),
    # Pýta sa dom, ktorý sused nepozná ani s preukazom: pokyn o jeho odchode, alebo nič.
    "odisiel": ({"preukaz": _VEC}, {"pokyn": _n(_VEC)}),
    "doklad_odchodu": ({"preukaz": _VEC, "od": zapis.OD_NULY}, {"veci": _VECI}),
    # Len medzi kandidátmi rady: schránka, vďaka ktorej sa dohodnú bez centrály. Bez čísel častí sa len porovnáva.
    "schranka": ({"cisla": _z(0, sch.CASTI, _c(0, sch.CASTI - 1)), "mam": _z(0, 5000, _KRATKY)},
                 {"casti": _z(0, sch.CASTI, _KRATKY),
                  "veci": _z(0, 5000, _o(druh=proto._jedno(*sch.SPOLOCNE), udaj=_VEC))}),
}
ODMIETNUTIA = ("neznamy", "neskor", "strop", "verzia", "usek")
_NIE = {"dovod": proto._jedno(*ODMIETNUTIA)}
BEZNE = frozenset(("tela", "balik", "polozky"))


class Nezmysel(Exception):
    """Sused poslal niečo, čo poctivý uzol poslať nemôže."""


# --- správy -----------------------------------------------------------------------------------------------


def sprava(typ: str, **polia) -> dict:
    return {"v": VERZIA, "t": typ, **polia}


def _over_tvar(polia, m):
    try:
        proto._skontroluj({"v": _c(VERZIA, VERZIA), "t": proto._retazec, **polia}, m, "sprava")
    except proto.ChybaProtokolu as e:
        raise Nezmysel(str(e)) from None
    return m


def _over_ziadost(m) -> dict:
    typ = m.get("t")
    if not isinstance(typ, str) or typ not in TVARY:
        raise Nezmysel("neznámy druh správy")
    return _over_tvar(TVARY[typ][0], m)


def _over_odpoved(typ, m):
    """Odpoveď na žiadosť `typ`, alebo None, keď sused slušne odmietol."""
    if m.get("t") == "nie":
        _over_tvar(_NIE, m)
        return None
    if m.get("t") != typ:
        raise Nezmysel("odpoveď na niečo iné")
    return _over_tvar(TVARY[typ][1], m)


def _otvor(bajty) -> dict:
    if len(bajty) > MAX_SPRAVA:
        raise Nezmysel("priveľká správa")
    try:
        m = proto.nacitaj_prisne(bytes(bajty).decode("utf-8"))
    except ValueError:              # aj nesprávne UTF-8
        raise Nezmysel("správa nie je platný JSON") from None
    if not isinstance(m, dict):
        raise Nezmysel("správa nie je objekt")
    return m


def _velkost(x) -> int:
    return len(proto.canonical(x)) + 1


def _davka(polozky):
    """Začiatok zoznamu, ktorý sa zmestí do jednej odpovede; aspoň jedna položka vždy."""
    davka, spolu = [], 0
    for x in polozky:
        spolu += _velkost(x)
        if davka and spolu > DAVKA:
            break
        davka.append(x)
    return davka


def priecinok(uzol: str) -> int:
    return hashlib.sha256(uzol.encode("ascii")).digest()[0] % PRIECINKOV


class Rozsahy:
    """Krátke odtlačky stavu uzlov úseku pre jeden rozhovor. Soľ volí pýtajúci. Bez nej by si autor vedel pripraviť dva
    rôzne denníky s rovnakým krátkym odtlačkom a rozdvojenie by si susedia nevšimli."""

    def __init__(self, stavy: dict, sol: str):
        s = sol.encode("ascii")
        self.stavy = {u: "".join(hashlib.sha256(s + x.encode("ascii")).hexdigest()[:8] for x in casti)
                      for u, casti in stavy.items()}
        self._poradie = sorted((hashlib.sha256(u.encode("ascii")).hexdigest(), u) for u in stavy)

    def uzly(self, predpona: str) -> list:
        od, po = (bisect_left(self._poradie, (predpona + koniec,)) for koniec in ("", "g"))
        return [u for _, u in self._poradie[od:po]]

    def odtlacok(self, predpona: str) -> str:
        return hashlib.sha256("".join(u + self.stavy[u] for u in self.uzly(predpona)).encode("ascii")).hexdigest()[:12]

    def odpoved(self, predpona: str) -> dict:
        uzly = self.uzly(predpona)
        if len(uzly) <= V_ROZSAHU:
            return {"predpona": predpona, "odtlacky": None, "uzly": {u: self.stavy[u] for u in uzly}}
        return {"predpona": predpona, "odtlacky": [self.odtlacok(predpona + z) for z in HEX], "uzly": None}


# --- strop prenosu a miesta ------------------------------------------------------------------------------------


class Strop:
    """Denný prenos v oboch smeroch. Bežné veci smú minúť štyri pätiny, z toho cudzím žiadostiam pripadne
    polovica; zvyšok ostane pre tep, uzávierky, preukazy a hlasy. `na_den` None je bez stropu (centrála)."""

    def __init__(self, teraz, na_den=PRENOS_DENNE, miesto=lambda: 0, miesto_najviac=MIESTO, stav=None):
        self.teraz, self.na_den, self.miesto, self.miesto_najviac = teraz, na_den, miesto, miesto_najviac
        self._stav = {"den": "", "spolu": 0, "bezne": 0, "cudzim": 0}
        if isinstance(stav, dict) and set(stav) == set(self._stav):
            self._stav = dict(stav)
        self._susedia = {}

    def _dnes(self) -> dict:
        den = self.teraz().date().isoformat()
        if self._stav["den"] != den:
            self._stav, self._susedia = {"den": den, "spolu": 0, "bezne": 0, "cudzim": 0}, {}
        return self._stav

    def stav(self) -> dict:
        """Na uloženie, aby reštart služby strop nevynuloval."""
        return dict(self._dnes())

    def zapocitaj(self, kto, bajtov, bezne=False, cudzim=False):
        bajtov += bajtov // 5 + 100         # réžia spojenia a šifrovania
        s = self._dnes()
        s["spolu"] += bajtov
        s["bezne"] += bajtov if bezne else 0
        s["cudzim"] += bajtov if bezne and cudzim else 0
        self._susedia[kto] = self._susedia.get(kto, 0) + bajtov

    def smie(self, kto) -> bool:
        return self.na_den is None or (self._dnes()["spolu"] < self.na_den
                                       and self._susedia.get(kto, 0) < self.na_den // 4)

    def smie_bezne(self, kto, cudzim=False) -> bool:
        if not self.smie(kto) or not cudzim and self.miesto() * 5 >= self.miesto_najviac * 4:
            return False
        if self.na_den is None:
            return True
        s = self._dnes()
        return s["bezne"] * 5 < self.na_den * 4 and not (cudzim and s["cudzim"] * 5 >= self.na_den * 2)

    def smie_ukladat(self) -> bool:
        return self.miesto() < self.miesto_najviac


# --- správanie susedov --------------------------------------------------------------------------------------------


class Susedia:
    """Komu sa na čas neodpovedá. Tretí nezmysel za týždeň umlčí suseda na deň."""

    def __init__(self, teraz):
        self.teraz, self._tresty, self._okno, self._od = teraz, OrderedDict(), {}, None

    def potrestaj(self, kto):
        stupen, od = self._tresty.pop(kto, (0, self.teraz()))
        stupen = stupen + 1 if self.teraz() - od < ODPUSTENIE else 1
        self._tresty[kto] = (stupen, self.teraz())
        while len(self._tresty) > 10000:
            self._tresty.popitem(last=False)

    def mlci(self, kto) -> bool:
        stupen, od = self._tresty.get(kto, (0, None))
        return stupen > 0 and self.teraz() < od + MLCANIE[min(stupen, len(MLCANIE)) - 1]

    def umlcanych(self) -> int:
        return sum(map(self.mlci, self._tresty))

    def dalsia(self, kto, najviac=MAX_SPRAV) -> bool:
        """Započíta správu; False, keď ich je za okno priveľa."""
        if self._od is None or self.teraz() - self._od >= OKNO:
            self._od, self._okno = self.teraz(), {}
        self._okno[kto] = self._okno.get(kto, 0) + 1
        return self._okno[kto] <= najviac


# --- výmena --------------------------------------------------------------------------------------------------------


@dataclass
class Priebeh:
    """Čo jeden rozhovor priniesol. `zhoda` znamená, že na konci mali obaja to isté."""
    zhoda: bool = False
    prijate: int = 0            # nové zápisy
    dovod: str = ""             # prečo sa skončilo predčasne
    schranka: bool = False      # susedovi v schránke rady niečo chýba


@dataclass
class _Rozrobeny:
    velkost: int
    obsah: bytearray = field(default_factory=bytearray)
    zdroje: set = field(default_factory=set)


@dataclass
class _Obrat:
    """Rozpracované otáčanie u odpovedajúceho. Zopakovaná správa dostane tú istú odpoveď."""
    kroky: object
    od: object
    cislo: int = 0
    typ: str | None = None
    odpoved: dict | None = None


class Vymena:
    """`uzol` a `par` sú kód a sieťový kľúč tohto uzla, `teraz` vráti čas so zónou. Kým uzol nemá preukaz, je `uzol`
    None a neodpovedá sa nikomu. `tabulky` zapne ten, kto hodnotenie úseku sám počíta a tabuľku mu treba stiahnuť."""

    def __init__(self, sklad, uzol: str | None, par, *, teraz, strop: Strop | None = None, tabulky: bool = False):
        self.sklad, self.par, self.teraz, self.tabulky = sklad, par, teraz, tabulky
        self.uzol = uzol
        self.strop = strop or Strop(teraz)
        self.susedia = Susedia(teraz)
        self.ina_uzavierka = None       # číslo uzávierky, od ktorej má sused inú reťaz
        self._dobehnute = None          # kedy naposledy skončilo sťahovanie hlavičiek a výmazov
        self._pamat = {}                # výpočty z celej databázy, platia minútu alebo do zmeny
        self._nema, self._odmietnute, self._sporne = OrderedDict(), OrderedDict(), OrderedDict()
        self._ticho = (None, [])        # overený koniec reťaze od poslednej uzávierky centrály
        self._rozrobene, self._obraty = OrderedDict(), OrderedDict()
        self._rozsahy = (None, None)
        self._nove, self._tiel = OrderedDict(), [None, 0]      # zápisy, ktoré pribudli za behu, a bajty ich textov dnes
        self.clen = None                # program člena rady: funkcia(výzva) -> {"vrchol": …, "clenstvo": …}
        self.odisiel = None             # pokyn alebo uzávierka, ktorá tento dom zmazala, kým to neprevezme služba
        self.pri_odchode = None         # funkcia bez argumentov: zapíše vlastný odchod v tej istej transakcii ako výmaz
        self.rada = None            # schranka.Schranka, keď sa dom smie a chce zúčastniť na rade

    @property
    def uzol(self):
        """Kód drží sklad: podľa neho vie, ktorý úsek je jeho."""
        return self.sklad.uzol

    @uzol.setter
    def uzol(self, uzol):
        self.sklad.uzol = uzol

    # --- čo mám ---

    def _raz(self, meno, vypocet):
        kedy, hodnota = self._pamat.get(meno, (None, None))
        if kedy is None or not timedelta() <= self.teraz() - kedy < timedelta(minutes=1):
            hodnota = vypocet()
            self._pamat[meno] = (self.teraz(), hodnota)
        return hodnota

    def zmena(self, kluce=True):
        """Do skladu pribudlo niečo, čo mohlo zmeniť súhrn. Zoznam kľúčov sa po bežnom zápise neprepočítava."""
        for meno in ("suhrn", "tepy", "stavy", "spolocne", "katalog", *(("kluce",) if kluce else ())):
            self._pamat.pop(meno, None)

    def _suhrn(self) -> dict:
        def vypocet():
            s = self.sklad.suhrn()
            casti = [{"preukazy": {}, "denniky": {}} for _ in range(PRIECINKOV)]
            for co in ("preukazy", "denniky"):
                for uzol, hodnota in s[co].items():
                    casti[priecinok(uzol)][co][uzol] = hodnota
            return {**s, "casti": casti, "priecinky": [proto.odtlacok(c) for c in casti]}
        return self._raz("suhrn", vypocet)

    def _podla_kluca(self) -> dict:
        """Sieťový kľúč -> kód uzla, ktorého preukaz teraz platí."""
        return self._raz("kluce", lambda: {p["sietovy"]: u for u, p in self.sklad.uzly().items()})

    def _vsetky_tepy(self) -> dict:
        return {r["uzol"]: json.loads(r["tep"]) for r in self.sklad.db.riadky(
            "SELECT uzol, tep FROM siet_tepy ORDER BY uzol LIMIT %s", MAX_TEPOV)}

    def _odtlacok_tepov(self, kto) -> str:
        """Úseky držia len tepy svojich uzlov, so susedom z iného sa preto porovná len tep centrály."""
        tepy = self._raz("tepy", lambda: {"": proto.odtlacok(list(self._vsetky_tepy().values()))})
        if not self.sklad.deleny():
            return tepy[""]
        kde, centrala = self._spolocny_usek(kto), self.sklad.centrala()
        if kde not in tepy:
            tepy[kde] = proto.odtlacok([x for u, x in self._vsetky_tepy().items()
                                        if u == centrala or kde and self.sklad.v_useku(u, (kde,))])
        return tepy[kde]

    def _mam_listy(self):
        """Číslo poslednej uzávierky, ak k nej máme celý strom, inak None."""
        n = self.sklad.posledna()["cislo"]
        return n if n and self.sklad.db.jeden("SELECT odtlacok FROM siet_listy WHERE uzavierka=%s", n) else None

    # --- čo mám, keď má sieť viac úsekov ---

    def _spolocny_usek(self, kto):
        """Úsek, ktorý držím aj ja, aj sused s kľúčom `kto`, inak None."""
        uzol = self._podla_kluca().get(kto)
        return next((x for x in self.sklad.drzane() if uzol and self.sklad.v_useku(uzol, (x,))), None)

    def _spolocne(self) -> dict:
        """Čo majú rovnaké všetky úseky."""
        def vypocet():
            u = self.sklad.posledna()
            return {"uzavierka": [u["cislo"], u["id"]],
                    "poverenia": proto.odtlacok(sorted(self.sklad._poverenia(), key=lambda p: p["seria"])),
                    "odchody": proto.odtlacok([r["znacka"] for r in self.sklad.db.riadky(
                        "SELECT znacka FROM siet_znacky WHERE pokyn IS NOT NULL ORDER BY znacka")]),
                    "katalog": proto.odtlacok([[*kde, x] for kde, x in sorted(self.sklad.katalogy().items())])}
        return self._raz("spolocne", vypocet)

    def _stavy(self, kde) -> dict:
        """{uzol: (preukazy, denník, zápisy z iných úsekov o ňom)}, z toho sa porovnáva úsek."""
        stavy = self._raz("stavy", dict)
        if kde not in stavy:
            ids, cudzie = self.sklad._ids(), {}
            for r in self.sklad.cudzie(kde):
                cudzie.setdefault(r["ciel"], []).append([r["id"], r["vaha"] > 0, r["zaradeny"] > 0])
            stavy[kde] = {u: (self.sklad._odtlacok_preukazov(u), proto.odtlacok([i for _, i in ids.get(u, ())]),
                              proto.odtlacok(cudzie.get(u, []))) for u in self.sklad.uzly_useku(kde)}
        return stavy[kde]

    def _odtlacok_pre(self, kto, davam: bool) -> str:
        """Prvé porovnanie. So susedom z môjho úseku je to všetko, s cudzím len spoločné veci a to, čo má dostať odo mňa."""
        if not self.sklad.deleny():
            return self._suhrn()["odtlacok"]
        kde = self._spolocny_usek(kto)
        if kde is None:
            navyse = [z["id"] for z in self._na_dorucenie(kto)] if davam else []
        else:
            navyse = [[[u, *x] for u, x in sorted(self._stavy(kde).items())], self._stav_suhrnov((kde,))]
        return proto.odtlacok([self._spolocne(), navyse])

    def _na_dorucenie(self, kto) -> list:
        """Zápisy, ktoré tu sú a týkajú sa uzlov v úseku suseda `kto`."""
        uzol = self._podla_kluca().get(kto)
        m = uzol and self.sklad.miesto(uzol)
        b = self.sklad.delenie()["dalsie"]
        return [] if m is None else self.sklad.na_dorucenie((us.usek(m, b), b))

    def _treba_dorucit(self, kto) -> bool:
        """Mám zápis o uzle z úseku suseda, ktorý mi odtiaľ ešte nikto nepotvrdil. Sused o ňom sám nevie."""
        uzol = self._podla_kluca().get(kto)
        return bool(self.sklad.deleny() and uzol and not self.sklad.drzim(uzol) and self._nepotvrdil(uzol))

    def _stav_suhrnov(self, useky) -> str:
        """Aj koľko zoznamov k súhrnu máme, kto proti nemu namieta, a pri návrhu kto ho podpísal: to všetko sa ešte zbiera."""
        zoznamov = {r["id"]: r["n"] for r in self.sklad.db.riadky(
            "SELECT id, COUNT(*) AS n FROM siet_zoznamy WHERE strom NOT IN ('tabulka','namietky') GROUP BY id")}
        return proto.odtlacok([[r["id"], zoznamov.get(r["id"], 0), self._namietli(r["id"]),
                                [] if r["cesta"] else [p["kid"] for p in json.loads(r["podpisy"])]]
                               for r in self._moje_suhrny(useky)])

    def _namietli(self, id) -> list:
        return [x["uzol"] for x in self.sklad.zoznam(id, "namietky") or ()]

    def _moje_suhrny(self, useky, od=None) -> list:
        """Súhrny úsekov, ktoré ležia v `useky`: posledné dve uzávierky, návrhy do ďalšej a konečné, z ktorých sa počíta ďalej,
        aj keď úsek odvtedy pár dní vynechal. Alebo všetky od čísla `od`."""
        von, treba, posledna = [], set(), self.sklad.posledna()["cislo"]
        if od is None:
            od = posledna - 1
            treba = {self.sklad._id_zoznamov(*x) for kde in useky for x in self.sklad.predosle(kde)}
        for r in self.sklad.db.riadky("SELECT * FROM siet_suhrny ORDER BY uzavierka, usek, id"):
            if r["uzavierka"] < od and r["id"] not in treba or r["cesta"] is None and r["uzavierka"] <= posledna:
                continue
            s = json.loads(r["suhrn"])
            if any(us.prienik((s["usek"], s["bity"]), x) for x in useky):
                von.append(r)
        return von

    @property
    def dobehol(self) -> bool:
        return self._dobehnute is not None and self.teraz() - self._dobehnute < ZASTARANE

    # --- odpovedajúci ---

    def odpovedz(self, kto: str, bajty: bytes):
        """Odpoveď na jednu žiadosť. None znamená zavrieť spojenie bez slova."""
        if self.odisiel or self.uzol is None or self.susedia.mlci(kto) or not self.strop.smie(kto):
            return None
        bezne = False
        try:
            if not self.susedia.dalsia(kto):
                raise Nezmysel("priveľa správ")
            m = _otvor(bajty)
            if m.get("t") == "doklad_odchodu" and m.get("v") == VERZIA_DOKLADU:
                m["v"] = VERZIA
            if m.get("t") == "odisiel" and m.get("v") == VERZIA_ODCHODU:
                m["v"] = VERZIA
            if m.get("v") != VERZIA and _c(1, 1000)(m.get("v")):
                odpoved = sprava("nie", dovod="verzia")
            else:
                _over_ziadost(m)
                odpoved, bezne = self._obrat(kto, m) if m["t"] == "obrat" else (
                    self._vybav(kto, m), m["t"] in BEZNE)
        except Nezmysel:
            self.susedia.potrestaj(kto)
            self._obraty.pop(kto, None)
            return None
        if odpoved is None:
            return None
        von = proto.canonical(odpoved)
        self.strop.zapocitaj(kto, len(bajty) + len(von), bezne, cudzim=True)
        return von

    def _vybav(self, kto, m) -> dict:
        """Odpoveď na žiadosť v správnom tvare. Komu, to rozhodne platný preukaz s týmto kľúčom."""
        uzol = self._podla_kluca().get(kto)
        if uzol is None:
            if not self.susedia.dalsia(None, MAX_NEZNAMYCH):
                return sprava("nie", dovod="neznamy")
            if m["t"] == "doklad_odchodu":
                return sprava("doklad_odchodu", **self._daj_doklad_odchodu(None, kto, m))
            if m["t"] == "odisiel":
                return sprava("odisiel", **self._daj_odisiel(None, kto, m))
            if not self._predstavil_sa(kto, m):
                return sprava("nie", dovod="neznamy")
            uzol = self._podla_kluca()[kto]
        if m["t"] in BEZNE and not m.get("dolezite"):
            if not self.dobehol:
                return sprava("nie", dovod="neskor")
            if not self.strop.smie_bezne(kto, cudzim=True):
                return sprava("nie", dovod="strop")
        if m["t"] == "koniec" and not self.sklad.drzim(uzol):       # o denníku, ktorý nedržím, nesmiem povedať, že je prázdny
            return sprava("nie", dovod="usek")
        return sprava(m["t"], **getattr(self, "_daj_" + m["t"])(uzol, kto, m))

    def _predstavil_sa(self, kto, m) -> bool:
        p = m.get("preukaz") if m["t"] == "ahoj" else None
        if not p or p.get("sietovy") != kto:
            return False
        self.sklad.pridaj_preukaz(p)
        self.zmena()
        return kto in self._podla_kluca()

    def _daj_ahoj(self, uzol, kto, m):
        return {"odtlacok": self._odtlacok_pre(kto, True), "tepy": self._odtlacok_tepov(kto),
                "listy": self._mam_listy(), "chce": self._chcem_od(kto, uzol)}

    def _bez_tabulky(self) -> list:
        """[(id, číslo uzávierky, úsek)] súhrnov, z ktorých sa počíta ďalej a chýba mi ich tabuľka hodnotenia. Treba ju tomu, kto
        úsek počíta, a pri prvom delení siete každému: z tabuľky jej poslednej uzávierky sú kandidáti výborov."""
        if not self.sklad.deleny():
            u = self.sklad.posledna()
            treba = self.tabulky and u["cislo"] and self.sklad.zoznam(u["id"], "tabulka") is None
            return [(u["id"], u["cislo"], None)] if treba and not self._pamata(self._nema, ("", u["id"])) else []
        mam = {r["id"] for r in self.sklad.db.riadky("SELECT id FROM siet_zoznamy WHERE strom='tabulka'")}
        zaklad = {x for kde in self.sklad.drzane() for aj in (False, True) for x in self.sklad.predosle(kde, aj_predbezne=aj)}
        return [(id, *x) for x in sorted(zaklad, key=str) if (x[1] is None or self.tabulky)
                and (id := self.sklad._id_zoznamov(*x)) and id not in mam and not self._pamata(self._nema, ("", id))]

    def _tabulky(self, kto):
        for id, *_ in self._bez_tabulky():
            if not self._pamata(self._nema, (kto, id)):
                self._zapamataj(self._nema, (kto, id))
                if not (yield from self._zoznam(id, "tabulka")):
                    return

    def _chcem_od(self, kto, uzol) -> bool:
        return bool(self._chybajuce(kto, False) or self._chcem_baliky(kto) or self._nepotvrdil(uzol)
                    or any(not self._pamata(self._nema, (kto, x[0])) for x in self._bez_tabulky())
                    or self._chybaju_polozky(kto))

    def _daj_prehlad(self, uzol, kto, m):
        s = self._suhrn()
        return {k: s[k] for k in ("uzavierka", "poverenia", "odchody", "priecinky")}

    def _daj_priecinky(self, uzol, kto, m):
        casti = self._suhrn()["casti"]
        return {"priecinky": _davka({"cislo": i, **casti[i]} for i in dict.fromkeys(m["cisla"]))}

    def _daj_usek(self, uzol, kto, m):
        return {"drzi": [list(x) for x in self.sklad.drzane()], **self._spolocne(),
                "suhrny": self._stav_suhrnov(tuple(map(tuple, m["drzi"])))}

    def _daj_suhrny(self, uzol, kto, m):
        return {"veci": _davka({"suhrn": json.loads(r["suhrn"]), "podpisy": json.loads(r["podpisy"]),
                                "cesta": r["cesta"] and json.loads(r["cesta"]),
                                "namietky": self.sklad.zoznam(r["id"], "namietky") or []}
                               for r in self._moje_suhrny((tuple(m["usek"]),), m["od"])[:100])}

    def _daj_zoznam(self, uzol, kto, m):
        zoznam = self.sklad.zoznam(m["suhrn"], m["strom"]) or []
        if m["strom"] == "tabulka":
            zoznam = ho.rozloz(zoznam or {})
        return {"polozky": _davka(zoznam[m["od"]:m["od"] + 5000]), "spolu": len(zoznam)}

    def _stavy_katalogu(self) -> dict:
        return self._raz("katalog", lambda: {f"{u}/{b}": (x,) for (u, b), x in self.sklad.katalogy().items()})

    def _daj_rozsahy(self, uzol, kto, m):
        """Rozsahy úseku, alebo bez neho katalógu."""
        kde, stavy = m["usek"] and tuple(m["usek"]), {}
        if kde is None:
            stavy = self._stavy_katalogu()
        elif any(us.prienik(x, kde) == kde for x in self.sklad.drzane()):
            stavy = self._stavy(kde)
        if self._rozsahy[0] != (kde, m["sol"], id(stavy)):
            self._rozsahy = ((kde, m["sol"], id(stavy)), Rozsahy(stavy, m["sol"]))
        return {"rozsahy": [self._rozsahy[1].odpoved(x) for x in dict.fromkeys(m["predpony"])]}

    def _daj_katalog(self, uzol, kto, m):
        s, cesta, zoznam = self.sklad.katalog_useku(*m["usek"]) or (None, None, [])
        return {"suhrn": s, "cesta": cesta, "polozky": _davka(zoznam[m["od"]:m["od"] + 5000]), "spolu": len(zoznam)}

    def _daj_polozky(self, uzol, kto, m):
        mam = {i: x for i in dict.fromkeys(m["ids"]) if (x := self.sklad.polozka(i))}
        davka = _davka([i, x] for i, x in mam.items())
        return {"zapisy": [x for _, x in davka], "nemam": [i for i in m["ids"] if i not in mam]}

    def _daj_cudzie(self, uzol, kto, m):
        """Zápisy z iných úsekov o vymenovaných uzloch. Bez mien to, čo tu máme pre úsek, ktorý nedržíme."""
        kde, uzly = tuple(m["usek"]), set(m["uzly"])
        zapisy = [r for r in self.sklad.cudzie(kde) if r["ciel"] in uzly] if uzly else self.sklad.na_dorucenie(kde)
        von = sorted([r["id"], r["uzol"], r["vaha"], *((r["zaradeny"], r["ciel"]) if uzly else (0, None))] for r in zapisy
                     if r["id"] > (m["po"] or "") and (not uzly or r["ciel"] in uzly))
        return {"zapisy": von[:MAX_CUDZICH], "dalej": von[MAX_CUDZICH - 1][0] if len(von) > MAX_CUDZICH else None}

    def _daj_vahy(self, uzol, kto, m):
        def polozky():
            for u in m["uzly"]:
                vaha = self.sklad.vaha(u)
                yield [u, {"preukazy": [json.loads(r["preukaz"]) for r in self.sklad._preukazy(u)],
                           "zrusenia": [json.loads(r["pokyn"]) for r in self.sklad._zrusenia(u)],
                           "vaha": vaha and list(vaha)}]
        return {"uzly": dict(_davka(polozky()))}

    def _daj_kontakty(self, uzol, kto, m):
        """Osem členov úseku. Kto ho drží, vyberie každý týždeň tých istých ako ostatní, iný dá tých, ktorých pozná."""
        kde, n = tuple(m["usek"]), self.sklad.posledna()["cislo"]
        znami = [p for u in self._podla_kluca().values() if self.sklad.v_useku(u, (kde,)) and (p := self.sklad.preukaz(u))
                 and p["hlas"]]
        majak = (self.sklad._uzavierka(n - n % 7) or {"id": ""})["id"]
        vybrani = us.kontakty([p["uzol"] for p in znami], majak, kde[0])
        return {"veci": [p for p in znami if p["uzol"] in vybrani]}

    def _daj_odchody(self, uzol, kto, m):
        riadky = self.sklad.db.riadky("SELECT znacka, pokyn FROM siet_znacky WHERE pokyn IS NOT NULL AND znacka>%s "
                                      "ORDER BY znacka LIMIT 400", m["po"] or "")
        return {"veci": [json.loads(r["pokyn"]) for r in riadky],
                "dalej": riadky[-1]["znacka"] if len(riadky) == 400 else None}

    def _daj_poverenia(self, uzol, kto, m):
        return {"veci": _davka(sorted(self.sklad._poverenia(), key=lambda p: p["seria"]))}

    def _daj_uzavierky(self, uzol, kto, m):
        return {"veci": _davka(json.loads(r["telo"]) for r in self.sklad.db.riadky(
            "SELECT telo FROM siet_uzavierky WHERE cislo>%s ORDER BY cislo LIMIT 100", m["od"]))}

    def _daj_preukazy(self, uzol, kto, m):
        polozky = ([u, {"preukazy": [json.loads(r["preukaz"]) for r in self.sklad._preukazy(u)],
                        "zrusenia": [json.loads(r["pokyn"]) for r in self.sklad._zrusenia(u)]}] for u in m["uzly"])
        return {"uzly": dict(_davka(polozky))}

    def _ids(self, uzol) -> list:
        return [(r["cislo"], r["id"]) for r in self.sklad.db.riadky(
            "SELECT cislo, id FROM siet_zapisy WHERE uzol=%s AND stav='platny' ORDER BY cislo, id", uzol)]

    @staticmethod
    def _stav_dennika(ids):
        return [ids[-1][0], proto.odtlacok([id for _, id in ids])] if ids else None

    def _daj_idcka(self, uzol, kto, m):
        """Id zápisov, ktoré pýtajúcemu chýbajú; tretie číslo hovorí, koľko z nich už dostal."""
        von, spolu = {}, 0
        for u, (cislo, odtlacok, preskoc) in m["denniky"].items():
            ids = self._ids(u)
            chybaju = self.sklad._chybaju_v_denniku(ids, [cislo, odtlacok] if cislo else None,
                                                    self._stav_dennika(ids)) if ids else []
            von[u] = chybaju[preskoc:preskoc + max(0, 1500 - spolu)]
            spolu += len(von[u])
            if spolu >= 1500:
                break
        return {"denniky": von}

    def _daj_zapisy(self, uzol, kto, m):
        def aj_telo(h):     # zápis pre iný úsek ide celý, bez textu by tam nevedeli, koho sa týka
            return h["druh"] in DOLEZITE or (h["druh"] in TYKA_SA and self.sklad.deleny() and self.dobehol
                                             and not self._spolu(uzol, h["uzol"]))
        mam = {zapis.id_zapisu(h): [h, t if aj_telo(h) else None] for h, t in self.sklad.daj(m["ids"])}
        davka = _davka([i, mam[i]] for i in dict.fromkeys(m["ids"]) if i in mam)
        return {"zapisy": [z for _, z in davka], "nemam": [i for i in m["ids"] if i not in mam]}

    def _daj_tela(self, uzol, kto, m):
        mam = {zapis.id_zapisu(h): t for h, t in self.sklad.daj(m["ids"])
               if t is not None and (not m["dolezite"] or h["druh"] in DOLEZITE)}
        davka = _davka([i, mam[i]] for i in dict.fromkeys(m["ids"]) if i in mam)
        return {"tela": dict(davka), "nemam": [i for i in m["ids"] if i not in mam]}

    def _daj_tepy(self, uzol, kto, m):
        def novsi(t):
            jeho = m["mam"].get(t["uzol"])
            return jeho is None or [t["uzavierka"][0], t["cas"]] > jeho
        centrala = self.sklad.centrala()
        tepy = sorted(filter(novsi, self._vsetky_tepy().values()), key=lambda t: (t["uzol"] != centrala, t["uzol"]))
        return {"veci": _davka(tepy)}

    def _daj_listy(self, uzol, kto, m):
        riadky = self.sklad.db.riadky("SELECT sol, uzol, cislo, id FROM siet_listy WHERE uzavierka=%s ORDER BY odtlacok",
                                      m["uzavierka"])
        if any(r["uzol"] is None for r in riadky):      # niekto odišiel, celý strom už nemá nikto
            riadky = []
        stvorice = ([r["sol"], r["uzol"], r["cislo"], r["id"]] for r in riadky[m["od"]:])
        return {"listy": _davka(stvorice), "spolu": len(riadky)}

    def _daj_balik(self, uzol, kto, m):
        obsah = self.sklad.balik(m["odtlacok"]) or b""
        return {"velkost": len(obsah),
                "kusok": base64.b64encode(obsah[m["od"]:m["od"] + KUSOK]).decode("ascii")}

    def _potvrdenka(self, predmet, cislo=0, id=None, vyzva=None):
        u = self.sklad.posledna()
        return zapis.potvrdenka(self.par, uzol=self.uzol, predmet=predmet, uzavierka=(u["cislo"], u["id"]),
                                cislo=cislo, id=id, vyzva=vyzva)

    def _spolu(self, a, b) -> bool:
        """Sú dva uzly podľa poslednej uzávierky v jednom úseku?"""
        x, y, bity = self.sklad.miesto(a), self.sklad.miesto(b), self.sklad.delenie()["dalsie"]
        return x is not None and y is not None and us.usek(x, bity) == us.usek(y, bity)

    def _daj_potvrdenky(self, uzol, kto, m):
        cislo, id = self.sklad.mam_po(uzol)
        veci = [self._potvrdenka(uzol, cislo, id)] if cislo else []
        return {"veci": veci + [self._potvrdenka(b) for b in m["baliky"] if self._mam_balik(b) or self.sklad.mam_cudzi(b)]}

    def _daj_koniec(self, uzol, kto, m):
        """Po ktorý zápis poznám denník pýtajúceho. Nezáleží na texte, číslo sa nesmie použiť znova."""
        r = self.sklad._koniec(uzol)
        cislo, id = (r["cislo"], r["id"]) if r else (0, None)
        n = self.sklad._uzavierka_s_koncom(uzol)["cislo"] if self.sklad.deleny() else self.sklad.posledna()["cislo"]
        return {"potvrdenka": self._potvrdenka(uzol, cislo, id, m["vyzva"]),
                "hlavicka": r and json.loads(r["hlavicka"]),
                "dokaz": self.sklad.dokaz_konca(n, uzol)}

    def _daj_rada(self, uzol, kto, m):
        """Ktorému uzlu patrí týždenný kľúč, sa nikto iný než centrála takto nedozvie. Je ňou aj tá, ktorá sieť povedie od ďalšej
        uzávierky: bez odpovedí rady by ju nemohla vydať."""
        n = self.sklad.posledna()["cislo"]
        vedie = uzol is not None and uzol in (self.sklad.centrala(n), self.sklad.centrala(n + 1))
        return self.clen(m["vyzva"]) if self.clen and vedie else {"vrchol": None, "clenstvo": None}

    def _daj_odisiel(self, uzol, kto, m):
        """Pokyn o odchode, ktorého značka patrí predloženému preukazu, len tomu, kto drží jeho sieťový kľúč. Inak nič: kto
        preukaz len odpísal, sa nedozvie ani to, či jeho dom odišiel. Kto by do odpísaného preukazu dal svoj kľúč, toho prezradí
        podpis vydavateľa, ktorý sa overí bez uloženia preukazu."""
        znacka = self._znacka_pre(kto, m["preukaz"])
        r = znacka and self.sklad.db.jeden("SELECT pokyn FROM siet_znacky WHERE znacka=%s AND pokyn IS NOT NULL", znacka)
        return {"pokyn": json.loads(r["pokyn"]) if r else None}

    def _znacka_pre(self, kto, p):
        try:
            pr.skontroluj(p)
        except ChybaSiete:
            return None
        if p["sietovy"] != kto or self.sklad._kto_vydal(p)[1] is not None:
            return None
        return pr.znacka(p["uzol"], p["obnovovaci"])

    def _daj_doklad_odchodu(self, uzol, kto, m):
        """Po vypršaní pokynu iba podpísané uzávierky po odchod držiteľa, bez denníkov a textov."""
        znacka = self._znacka_pre(kto, m["preukaz"])
        if not znacka or not self.sklad.db.jeden("SELECT znacka FROM siet_znacky WHERE znacka=%s", znacka):
            return {"veci": []}
        # Číslo v siet_znacky môže označovať skorší pokyn. Rozhoduje prvá uzávierka so značkou.
        koniec = self.sklad.db.jeden("SELECT cislo, telo FROM siet_uzavierky WHERE INSTR(telo, %s)>0 ORDER BY cislo",
                                     '"' + znacka + '"')
        if not koniec or znacka not in json.loads(koniec["telo"])["odchody"]:
            return {"veci": []}
        riadky = self.sklad.db.riadky("SELECT telo FROM siet_uzavierky WHERE cislo>%s AND cislo<=%s ORDER BY cislo LIMIT 100",
                                      m["od"], koniec["cislo"])
        return {"veci": _davka(json.loads(r["telo"]) for r in riadky)}

    def _v_schranke(self, uzol) -> bool:
        return bool(self.rada and uzol and self.rada.kandidat(uzol))

    def _daj_schranka(self, uzol, kto, m):
        if not self._v_schranke(uzol):
            return {"casti": [], "veci": []}
        if m["cisla"]:
            return {"casti": [], "veci": _davka(self.rada.veci(m["cisla"], m["mam"]))}
        return {"casti": self.rada.casti(), "veci": []}

    def _obrat(self, kto, m):
        """Teraz sa pýtam ja: žiadosť ide v odpovedi, odpoveď na ňu v ďalšej správe. (odpoveď, bežný prenos)"""
        if self._podla_kluca().get(kto) is None:
            return sprava("nie", dovod="neznamy"), False
        o = self._obraty.get(kto)
        if m["cislo"] == 0:
            o = self._obraty[kto] = _Obrat(self._tahaj(kto, Priebeh(), odchod=False), self.teraz())
            self._obraty.move_to_end(kto)
            while len(self._obraty) > 32:
                self._obraty.popitem(last=False)
            vstup = None
        elif o is None or self.teraz() - o.od > OKNO or m["cislo"] not in (o.cislo, o.cislo + 1):
            self._obraty.pop(kto, None)
            return sprava("obrat", ziadost=None), False
        elif m["cislo"] == o.cislo:
            return o.odpoved, o.typ in BEZNE
        else:
            if o.typ is None or m["odpoved"] is None:
                raise Nezmysel("odpoveď na nič")
            vstup = _over_odpoved(o.typ, m["odpoved"])
        bezne = o.typ in BEZNE
        try:
            ziadost = o.kroky.send(vstup)
        except StopIteration:
            ziadost = None
        o.cislo, o.typ = m["cislo"], ziadost and ziadost["t"]
        o.odpoved = sprava("obrat", ziadost=ziadost)
        return o.odpoved, bezne

    # --- pýtajúci ---

    def rozhovor(self, kto: str):
        """Generátor jednej výmeny. Vráti Priebeh. Prerušiť sa dá kedykoľvek, uložené ostane."""
        p = Priebeh()
        if self.susedia.mlci(kto):
            p.dovod = "mlci"
            return p
        try:
            a = yield from self._drotom(kto, self._tahaj(kto, p))
            if a is None:
                p.dovod = p.dovod or ("odisiel" if self.odisiel else "odmietol")
                return p
            if a["chce"] or not self._zhoda(kto, a) or self._treba_dorucit(kto) or p.schranka:
                yield from self._otoc(kto)
                yield from self._drotom(kto, self._potvrdenky(kto))
                a = yield from self._drotom(kto, self._ahoj())
            p.zhoda = a is not None and self._zhoda(kto, a)
        except Nezmysel:
            self.susedia.potrestaj(kto)
            p.dovod = "nezmysel"
        return p

    def stiahni(self, kto: str):
        """Generátor pre uzol, ktorý svoj preukaz ešte nemá: nič nepodpisuje ani neponúka, len si stiahne, čo má centrála. Tá ho
        pozná podľa sieťového kľúča, hneď ako mu preukaz vydá, a s ostatnými mu dá aj ten jeho."""
        p = Priebeh()
        try:
            p.zhoda = (yield from self._drotom(kto, self._tahaj(kto, p))) is not None
            p.dovod = p.dovod or ("" if p.zhoda else "neznamy")
        except Nezmysel:
            self.susedia.potrestaj(kto)
            p.dovod = "nezmysel"
        return p

    def zober_suhrny(self, kto: str, useky):
        """Generátor ako `rozhovor`, pre centrálu alebo radu: posledné konečné súhrny vymenovaných úsekov s kandidátmi výboru,
        preukazy výboru, návrhy do ďalšej uzávierky a námietky. Denníky sa nesťahujú. Vráti, či sa podarilo všetko."""
        def kroky():
            for kde in useky:
                od = min((n for n, _ in self.sklad.predosle(kde)), default=1)
                o = yield sprava("suhrny", usek=list(kde), od=max(1, od))
                if o is None:
                    return False
                for x in sorted(o["veci"], key=lambda x: x["cesta"] is None):
                    if x["cesta"] is None and self.sklad.vybor(x["suhrn"]["usek"]) is None:
                        yield from self._vybor(x["suhrn"]["usek"])
                    self._prijmi(self.sklad.pridaj_suhrn(x["suhrn"], x["podpisy"], x["cesta"]), kluce=False)
                    for y in x["namietky"]:
                        self._prijmi(self.sklad.pridaj_namietku(y), kluce=False)
            return True
        try:
            return bool((yield from self._drotom(kto, kroky())))
        except Nezmysel:
            self.susedia.potrestaj(kto)
            return False

    def _vybor(self, usek):
        """Kandidáti a preukazy, z ktorých sa overí výbor úseku do ďalšej uzávierky."""
        b = self.sklad.delenie()["dalsie"]
        for x in self.sklad.predosle((usek, b)):
            if x[1] is not None and (r := self.sklad.zaradeny_suhrn(*x)):
                yield from self._zoznam(r["id"], "vybor")
        yield from self._vahy([u for u in self.sklad.vybor(usek) or () if not self.sklad._preukazy(u)])

    def zisti_koniec(self, kto: str, vyzva: str):
        """Generátor; vráti (potvrdenka, hlavička, dôkaz) pre Sklad.obnov_koniec, alebo None."""
        def kroky():
            return (yield sprava("koniec", vyzva=vyzva))
        try:
            o = yield from self._drotom(kto, kroky())
        except Nezmysel:
            self.susedia.potrestaj(kto)
            return None
        return o and (o["potvrdenka"], o["hlavicka"], o["dokaz"])

    def _zhoda(self, kto, a) -> bool:
        return (a["odtlacok"], a["tepy"]) == (self._odtlacok_pre(kto, False), self._odtlacok_tepov(kto))

    def _drotom(self, kto, kroky):
        """Žiadosti z `kroky` premení na bajty a odpovede overí skôr, než ich `kroky` uvidia."""
        vstup = None
        while True:
            try:
                ziadost = kroky.send(vstup)
            except StopIteration as e:
                return e.value
            if self.odisiel or not self.strop.smie(kto):
                return None
            von = proto.canonical(ziadost)
            dnu = yield von
            typ = (ziadost.get("odpoved") or ziadost)["t"]
            self.strop.zapocitaj(kto, len(von) + len(dnu), typ in BEZNE)
            vstup = _over_odpoved(ziadost["t"], _otvor(dnu))

    def _otoc(self, kto):
        """Druhá strana si tým istým spojením stiahne, čo chýba jej."""
        def kroky():
            cislo, odpoved = 0, None
            while o := (yield sprava("obrat", cislo=cislo, odpoved=odpoved)):
                if o["ziadost"] is None:
                    return
                m = _over_ziadost(o["ziadost"])
                if m["t"] == "obrat":
                    raise Nezmysel("dvojité otočenie")
                cislo, odpoved = cislo + 1, self._vybav(kto, m)
        return self._drotom(kto, kroky())

    def _tahaj(self, kto, p, odchod=True):
        """Stiahne od suseda, čo tu chýba: najprv odchody a výmazy, texty a balíky až po nich. Vráti jeho `ahoj`. Pri otočení
        (`odchod` False) sa na odchod nepýta: žiadosť by išla vnútri správy `obrat` a tam by ju sused vzal za nezmysel."""
        a = yield from self._ahoj(kto if odchod else None)
        if a is None:
            return None
        if a["odtlacok"] != self._odtlacok_pre(kto, False) and not (yield from self._rozdiely(p)):
            return None
        if self.odisiel:                # vlastný pokyn prišiel medzi odchodmi, ďalej sa dom nepýta na nič
            return None
        if not (yield from self._tela(kto, dolezite=True)):
            return None
        self._dobehnute = self.teraz()
        yield from self._tabulky(kto)
        if a["tepy"] != self._odtlacok_tepov(kto):
            yield from self._tepy()
        if a["listy"] == self.sklad.posledna()["cislo"] and self._mam_listy() is None:
            yield from self._listy(a["listy"])
        yield from self._schranka(kto, p)
        if (yield from self._tela(kto, dolezite=False)):
            yield from self._polozky(kto)
            yield from self._baliky(kto)
        yield from self._potvrdenky(kto)
        return a

    def _ahoj(self, kto=None):
        """Preukaz sa posiela, len keď nás sused nepozná. Nový uzol ho má skôr než uzávierku, od ktorej platí. Kto nás nepozná
        ani s ním, toho sa najviac raz za hodinu opýtame, či dom zo siete neodišiel. Každého suseda, aby sa to dom dozvedel aj
        bez centrály."""
        a = yield sprava("ahoj", preukaz=None)
        if a is None and (moje := self.sklad._preukazy(self.uzol)):
            p = json.loads(moje[-1]["preukaz"])
            a = yield sprava("ahoj", preukaz=p)
            if a is None and kto is not None and not self._pamata(self._nema, ("odisiel", kto)):
                self._zapamataj(self._nema, ("odisiel", kto))
                o = yield sprava("odisiel", v=VERZIA_ODCHODU, preukaz=p)
                if o and o["pokyn"]:
                    self._odchod(o["pokyn"], p)
                elif o:
                    yield from self._doklad_odchodu(p)
        return a

    def _doklad_odchodu(self, p):
        """Neveríme odmietnutiu ani značke od suseda. Overíme súvislú reťaz od vlastného stavu."""
        znacka = pr.znacka(p["uzol"], p["obnovovaci"])
        nove = []
        while not self.odisiel and len(nove) < MAX_VETVA:
            od = nove[-1].cislo if nove else self.sklad.posledna()["cislo"]
            o = yield sprava("doklad_odchodu", v=VERZIA_DOKLADU, preukaz=p, od=od)
            if not o or not o["veci"]:
                return
            for telo in o["veci"]:
                if len(nove) >= MAX_VETVA:
                    return
                clanok = self._over_uzavierku(nove[-1] if nove else self._clanok(), telo)
                if clanok is None:
                    return
                nove.append(clanok)
                if znacka in clanok.telo["odchody"]:
                    if uz.vyvracia(self._koniec_retaze() + nove, self.sklad.tep(self.sklad.centrala())):
                        return
                    for c in nove:
                        if not self._uloz_uzavierku(c) or self.odisiel:
                            break
                    return

    def _odchod(self, pokyn, p) -> bool:
        """Vykoná pokyn o odchode tohto domu. Cudzí pokyn sa pozná podľa značky, podvrhnutý podľa podpisu: sklad prijme len
        obnovovací kľúč domu alebo súčasný kľúč centrály. Sklad potom zmaže preukaz aj všetky záznamy o tomto uzle."""
        if pokyn.get("znacka") != pr.znacka(self.uzol, p["obnovovaci"]) or self._prijmi_odchod(pokyn).stav != "prijaty":
            return False
        self.zmena()
        return True

    def _prijmi_odchod(self, pokyn):
        return self._zmaze_ma([pokyn.get("znacka")] if isinstance(pokyn, dict) else [],
                              lambda: self.sklad.prijmi_odchod(pokyn), pokyn)

    def _zmaze_ma(self, znacky, uloz, doklad):
        """`uloz()` vloží do skladu pokyn o odchode alebo uzávierku so značkami odchodov. Keď tým zmizne preukaz tohto domu,
        odkiaľkoľvek pokyn prišiel, zapíše sa odchod v tej istej transakcii ako výmaz: dom bez preukazu a bez záznamu o odchode
        by sa po reštarte služby pýtal na preukaz ako nový."""
        with self.sklad.db.transakcia():
            moje = {r["znacka"] for r in self.sklad._preukazy(self.uzol)} if self.uzol else set()
            v = uloz()
            zmazany = (bool(moje & {z for z in znacky if isinstance(z, str)}) and v.stav == "prijaty"
                       and not self.sklad._preukazy(self.uzol))
            if zmazany and self.pri_odchode:
                self.pri_odchode()
        if zmazany:
            self.odisiel = doklad
        return v

    def _prijmi(self, v, tresta=("tvar",), kluce=True):
        """Výsledok zo skladu. Potrestá sa len to, čo poctivý sused nemohol mať uložené."""
        if v.stav == "odmietnuty" and v.dovod in tresta:
            raise Nezmysel(v.dovod)
        if v.stav not in ("znamy", "odmietnuty"):
            self.zmena(kluce)
        return v

    def _rozdiely(self, p):
        delena = self.sklad.deleny()
        o = yield sprava("usek", drzi=[list(x) for x in self.sklad.drzane()]) if delena else sprava("prehlad")
        if o is None:
            return False
        moj = self._spolocne() if delena else self._suhrn()
        if o["odchody"] != moj["odchody"] and not (yield from self._odchody()):
            return False
        if self.odisiel:
            return False
        if o["poverenia"] != moj["poverenia"]:
            if (x := (yield sprava("poverenia"))) is None:
                return False
            for v in x["veci"]:
                self._prijmi(self.sklad.pridaj_poverenie(v), ("tvar", "podpis"))
        if not (yield from self._uzavierky(o["uzavierka"])) or self.odisiel:
            return False
        if self.sklad.deleny():
            # Kto sa o delení dozvedel práve teraz, opýta sa ešte raz a už len na svoj úsek.
            return (yield from self._useky(o, p)) if delena else (yield from self._rozdiely(p))
        if delena:
            return (yield from self._rozdiely(p))
        if not self.strop.smie_ukladat():       # plný disk: už len výmazy a uzávierky, tie miesto uvoľňujú
            p.dovod = "plno"
            return True
        rozdielne = [i for i, h in enumerate(o["priecinky"]) if h != self._suhrn()["priecinky"][i]]
        return not rozdielne or (yield from self._priecinky(rozdielne, p))

    # --- sieť s viacerými úsekmi ---

    def _useky(self, o, p):
        """Súhrny môjho úseku, potom rozdiely v tom, čo so susedom držíme obaja. Od suseda odinakiaľ zápisy o mojich uzloch
        a kontakty na jeho úsek."""
        moje, jeho = self.sklad.drzane(), tuple(map(tuple, o["drzi"]))
        if not self.strop.smie_ukladat():
            p.dovod = "plno"
            return True
        if o["suhrny"] != self._stav_suhrnov(moje) and not (yield from self._suhrny(moje)):
            return False
        if o["katalog"] != self._spolocne()["katalog"] and not (yield from self._katalog()):
            return False
        # Kto po delení ešte drží starý úsek, porovná s druhým len jeho polovicu.
        spolu = sorted({us.prienik(x, y) for x in moje for y in jeho} - {None})
        for kde in spolu:
            if not (yield from self._usek(kde, p)):
                return False
        if spolu:
            return True
        for kde in moje:
            if not (yield from self._cudzie(kde, [], p)):
                return False
        for kde in (*moje, *jeho, *self._chybaju_kontakty()):       # nový uzol v svojom úseku ešte nikoho nepozná
            if not (yield from self._kontakty(kde)):
                return False
        return True

    def _suhrny(self, moje):
        n = self.sklad.posledna()["cislo"]
        for kde in moje:
            mam = {(r["uzavierka"], r["usek"]) for r in self._moje_suhrny((kde,), 1) if r["cesta"]}

            def chyba(i):
                t = us.delenie(json.loads(self.sklad._uzavierka(i)["telo"]))
                return t["bity"] and any(u not in t["vynechali"] and (i, u) not in mam
                                         for u in us.nastupcovia(*kde, t["bity"]))
            od = next((i for i in range(max(1, n - DRZI_SUHRNY + 1), n) if chyba(i)), n)      # k poslednému aj námietky
            o = yield sprava("suhrny", usek=list(kde), od=od)
            if o is None:
                return False
            for x in o["veci"]:
                self._prijmi(self.sklad.pridaj_suhrn(x["suhrn"], x["podpisy"], x["cesta"]), kluce=False)
                for y in x["namietky"]:
                    self._prijmi(self.sklad.pridaj_namietku(y), kluce=False)
        for r in self._moje_suhrny(moje):
            for strom in us.ZOZNAMY:
                if self.sklad.zoznam(r["id"], strom) is None and not (yield from self._zoznam(r["id"], strom)):
                    return False
        return True

    def _zoznam(self, id, strom):
        """Z čoho je súhrn spočítaný. Kto si ho spočítal sám, zoznamy už má."""
        polozky = []
        while True:
            o = yield sprava("zoznam", suhrn=id, strom=strom, od=len(polozky))
            if o is None:
                return False
            polozky += o["polozky"]
            if not o["polozky"] or len(polozky) >= o["spolu"] or len(polozky) > 200000:
                break
        zoznam = ho.zloz(polozky) if strom == "tabulka" else polozky
        v = self._prijmi(self.sklad.pridaj_zoznam(id, strom, zoznam), (), kluce=False)
        if polozky and strom == "tabulka" and v.stav == "odmietnuty":
            # Tabuľka spoločnej uzávierky po odchode uzla už nesedí nikomu. Pýtať ju hneď od každého by stálo veľa prenosu.
            self._zapamataj(self._nema, ("", id))
        return True

    def _rozsahove_rozdiely(self, kde, stavy):
        """{meno: krátky stav} toho, čo má sused iné alebo navyše, a moje rozsahy. Rozsah, v ktorom sa líšime, sa rozdelí na
        šestnásť, kým v ňom nie je len pár mien. Prenesie sa tak zlomok toho, čo by stál zoznam všetkých."""
        sol, predpony, rozdielne = proto.b64url(secrets.token_bytes(16)), [""], {}
        moje, spolu = Rozsahy(stavy, sol), 0
        while predpony:
            spolu += len(predpony[:MAX_PREDPON])
            if spolu > MAX_ROZSAHOV:
                raise Nezmysel("rozsahy bez konca")
            pytam, predpony = predpony[:MAX_PREDPON], predpony[MAX_PREDPON:]
            o = yield sprava("rozsahy", usek=kde and list(kde), sol=sol, predpony=pytam)
            if o is None:
                return None, moje
            if [r["predpona"] for r in o["rozsahy"]] != pytam:
                raise Nezmysel("nevyžiadaný rozsah")
            for r in o["rozsahy"]:
                q = r["predpona"]
                if r["uzly"] is not None:
                    if any(zapis.UZOL(u) == (kde is None) for u in r["uzly"]):
                        raise Nezmysel("rozsah niečoho iného")
                    if any(not hashlib.sha256(u.encode("ascii")).hexdigest().startswith(q) for u in r["uzly"]):
                        raise Nezmysel("uzol v cudzom rozsahu")
                    rozdielne.update({u: x for u, x in r["uzly"].items() if x != moje.stavy.get(u)})
                elif r["odtlacky"] is None or len(q) >= 8:
                    raise Nezmysel("rozsah bez obsahu")
                else:
                    predpony += [q + z for z, x in zip(HEX, r["odtlacky"]) if x != moje.odtlacok(q + z)]
        return rozdielne, moje

    def _katalog(self):
        """Zoznamy úsekov, v ktorých sa katalóg líši. Platí novší konečný súhrn, texty položiek prídu po nich."""
        rozdielne, _ = yield from self._rozsahove_rozdiely(None, self._stavy_katalogu())
        if rozdielne is None:
            return False
        for meno in sorted(rozdielne):
            zoznam, usek = [], [int(x) for x in meno.split("/")]
            if not _USEK(usek):
                raise Nezmysel("úsek, ktorý nemôže byť")
            while True:
                o = yield sprava("katalog", usek=usek, od=len(zoznam))
                if o is None:
                    return False
                zoznam += o["polozky"]
                if o["suhrn"] is None or not o["polozky"] or len(zoznam) >= min(o["spolu"], 20000):
                    break
            if o["suhrn"]:
                self._prijmi(self.sklad.pridaj_katalog(o["suhrn"], o["cesta"], zoznam), kluce=False)
        return True

    def _chybaju_polozky(self, kto) -> list:
        if not self.sklad.deleny():
            return []
        return [i for i in self.sklad.chybaju_polozky() if not self._pamata(self._nema, (kto, i))]

    def _polozky(self, kto):
        ids = self._chybaju_polozky(kto)
        while ids and self.strop.smie_bezne(kto):
            pytam = ids[:MAX_ID]
            o = yield sprava("polozky", ids=pytam)
            if o is None:
                return
            prislo = {zapis.id_zapisu(h): (h, t) for h, t in o["zapisy"]}
            hotovo = prislo.keys() | set(o["nemam"])
            if not hotovo or not hotovo <= set(pytam):
                raise Nezmysel("nevyžiadaná položka")
            for i in hotovo:
                if i not in prislo or self._prijmi(self.sklad.pridaj_polozku(*prislo[i]), kluce=False).stav != "prijaty":
                    self._zapamataj(self._nema, (kto, i))
            ids = [i for i in ids if i not in hotovo]

    def _usek(self, kde, p):
        rozdielne, moje = yield from self._rozsahove_rozdiely(kde, self._stavy(kde))
        if rozdielne is None:
            return False

        def lisi_sa(od):
            return [u for u, x in rozdielne.items() if x[od:od + 8] != moje.stavy.get(u, "")[od:od + 8]]
        return ((yield from self._preukazy(lisi_sa(0))) and (yield from self._denniky(lisi_sa(8), p))
                and (yield from self._cudzie(kde, lisi_sa(16), p, vsetky=False)))

    def _cudzie(self, kde, uzly, p, vsetky=True):
        """Zápisy z iných úsekov o uzloch v `kde`: najprv preukaz a váha ich autorov, potom samé zápisy."""
        po = None
        while uzly or vsetky:
            o = yield sprava("cudzie", usek=list(kde), uzly=uzly[:MAX_UZLOV], po=po)
            if o is None:
                return False
            if o["dalej"] is not None and o["dalej"] <= (po or ""):
                raise Nezmysel("zoznam zápisov sa točí")
            po = o["dalej"]
            if po is None:
                uzly, vsetky = uzly[MAX_UZLOV:], False
            treba = [z for z in o["zapisy"] if not self.sklad.mam_cudzi(z[0]) or z[2] > self.sklad.uzavierka_vahy(z[1])]
            autori = sorted({z[1] for z in treba if z[2] > self.sklad.uzavierka_vahy(z[1]) or not self.sklad._preukazy(z[1])})
            if not (yield from self._vahy(autori)):
                return False
            nove = self.sklad.nezname([z[0] for z in treba if not self._pamata(self._odmietnute, z[0])])
            ciele = {}
            for z in treba:
                ciele.setdefault(z[0], set()).add(z[4])
            if not (yield from self._zapisy(nove, p, ciele)):
                return False
            self.sklad.dopln_cudzie([(z[0], z[3], z[4]) for z in o["zapisy"]])
            self.zmena(kluce=False)
        return True

    def _vahy(self, uzly):
        """Preukazy uzlov z iných úsekov a dôkaz o ich hodnotení."""
        while uzly:
            o = yield sprava("vahy", uzly=uzly[:MAX_VAH])
            if o is None:
                return False
            if not o["uzly"] or not set(o["uzly"]) <= set(uzly):
                raise Nezmysel("nevyžiadaná váha")
            for x in o["uzly"].values():
                for y in x["preukazy"]:
                    self._prijmi(self.sklad.pridaj_preukaz(y))
                for y in x["zrusenia"]:
                    self._prijmi(self.sklad.pridaj_zrusenie(y))
                if x["vaha"]:
                    self._prijmi(self.sklad.pridaj_vahu(*x["vaha"]), kluce=False)
            uzly = [u for u in uzly if u not in o["uzly"]]
        return True

    def _spomenuti(self, tela):
        """Text smie spomenúť uzol z iného úseku. Sused, ktorý ho má, pozná aj preukaz toho uzla: bez neho by sa po jeho odchode
        nevedelo, čo zmazať."""
        if self.sklad.deleny():
            uzly = {u for t in tela for u in zapis.spomenute(t)}
            yield from self._vahy(sorted(u for u in uzly if not self.sklad._preukazy(u))[:MAX_VAH])

    def _chybaju_kontakty(self) -> list:
        """Úseky, ktorým treba niečo doručiť, a nikoho v nich nepoznám."""
        znami = list(self._podla_kluca().values())
        return [kde for kde in self.sklad.kam_dorucit() if not any(self.sklad.v_useku(u, (kde,)) for u in znami)][:4]

    def _kontakty(self, kde):
        if sum(self.sklad.v_useku(u, (kde,)) for u in self._podla_kluca().values()) >= us.KONTAKTOV:
            return True
        o = yield sprava("kontakty", usek=list(kde))
        for x in o["veci"] if o else ():
            self._prijmi(self.sklad.pridaj_preukaz(x))
        return o is not None

    def dovera(self) -> do.Dovera:
        """Ako tento dom hodnotí ostatných práve dnes."""
        return do.Dovera(self.sklad, self.uzol, self.teraz().strftime("%Y-%m-%d"))

    def koho_volat(self, nahoda) -> list:
        """Sieťové kľúče susedov: osem z môjho úseku, traja z iných a po jednom z úsekov, ktorým treba niečo doručiť. Kto je
        v úseku najlepší, určí vlastné hodnotenie domu, nie spoločné číslo."""
        kluce = {u: k for k, u in self._podla_kluca().items() if u != self.uzol and not self.susedia.mlci(k)}
        v_poradi = self.dovera().susedia([u for u in kluce if self.sklad.drzim(u)])
        moji = {u: -i for i, u in enumerate(v_poradi)}
        vybrani = us.susedia(self.uzol, moji, set(kluce) - set(moji), nahoda)
        for kde in self.sklad.kam_dorucit():
            znami = sorted(u for u in kluce if self.sklad.v_useku(u, (kde,)))
            if znami and not set(znami) & set(vybrani):
                vybrani.append(nahoda.choice(znami))
        for _, n, usek in self._bez_tabulky():      # tabuľku má, kto súhrn počítal
            vybor = [u for u in usek is not None and self.sklad.vybor(usek, n - 1) or () if u in kluce and u not in vybrani]
            vybrani += nahoda.sample(vybor, min(2, len(vybor)))
        return [kluce[u] for u in vybrani]

    def _odchody(self):
        po = ""
        while po is not None:
            o = yield sprava("odchody", po=po or None)
            if o is None:
                return False
            for v in o["veci"]:
                self._prijmi(self._prijmi_odchod(v))
            if o["dalej"] is not None and o["dalej"] <= po:
                raise Nezmysel("zoznam odchodov sa točí")
            po = o["dalej"]
        return True

    def _schranka(self, kto, p):
        """Čo majú kandidáti rady navyše. Porovná sa po častiach, prenesie sa len to, čo chýba."""
        if not self._v_schranke(self._podla_kluca().get(kto)) or not self._v_schranke(self.uzol):
            return
        o = yield sprava("schranka", cisla=[], mam=[])
        jeho, moje = o["casti"] if o else [], self.rada.casti()
        if len(jeho) != sch.CASTI or jeho == moje:
            return
        cisla = [i for i in range(sch.CASTI) if jeho[i] != moje[i]]
        mam = [k for k in self.rada.odtlacky() if int(k[0], 16) in cisla]
        mam += [k for druh, k in self._odmietnute if druh == "schranka" and self._pamata(self._odmietnute, (druh, k))]
        for _ in range(100):
            if len(mam) > 5000:                             # veľa vecí: po jednej časti
                cisla, mam = cisla[:1], [k for k in mam if int(k[0], 16) == cisla[0]][-5000:]
            o = yield sprava("schranka", cisla=cisla, mam=mam)
            if not o or not o["veci"]:
                break
            mam += [self._do_schranky(x) for x in o["veci"]]
        p.schranka = jeho != self.rada.casti()

    def _do_schranky(self, x) -> str:
        """Uloží vec a vráti jej krátky odtlačok. Nevzatá sa hodinu nepýta znova."""
        try:
            nova = self.rada.prijmi(x["druh"], x["udaj"])
        except (ChybaSiete, proto.ChybaProtokolu):
            raise Nezmysel("vec rady") from None
        k = sch.kratky(x["druh"], x["udaj"])
        if not nova:
            self._zapamataj(self._odmietnute, ("schranka", k))
        return k

    # --- reťaz uzávierok ---

    def _koniec_retaze(self) -> list:
        """Uzávierky od poslednej, ktorú vydala centrála, s tým, čo treba na overenie ďalšej. Uložené už overené sú, znova sa len
        prečítajú."""
        u = self.sklad.posledna()
        if u["cislo"] and self._ticho[0] != u["id"]:
            self._zapamataj_retaz(self._precitaj_retaz(u["cislo"]))
        return self._ticho[1] if u["cislo"] else []

    def _precitaj_retaz(self, po) -> list:
        tela = [json.loads(r["telo"]) for r in self.sklad.db.riadky(
            "SELECT telo FROM siet_uzavierky WHERE cislo<=%s ORDER BY cislo", po)]
        return uz.over_retaz(tela, self.sklad._poverenia(), sedi=lambda *_: True)

    def _zapamataj_retaz(self, clanky):
        od = max((i for i, c in enumerate(clanky) if c.telo["vydal"] == "centrala"), default=0)
        self._ticho = (clanky[-1].id, clanky[od:])

    def _clanok(self):
        return (self._koniec_retaze() or [None])[-1]

    def _uzavierky(self, jeho):
        """Reťaz sa overí tu, sklad podpisy uzávierok nekontroluje. Uzávierky rady z času, keď podľa jej podpísaného tepu centrála
        žila, sa nevezmú, kým na ne nenadviaže ona sama."""
        moja, nove = self.sklad.posledna(), []
        if 0 < jeho[0] <= moja["cislo"] and self.sklad._uzavierka(jeho[0])["id"] != jeho[1]:
            return (yield from self._ina_retaz(jeho))
        while (od := nove[-1].cislo if nove else self.sklad.posledna()["cislo"]) < jeho[0]:
            o = yield sprava("uzavierky", od=od)
            if o is None:
                return False
            if not o["veci"]:
                raise Nezmysel("sľúbená uzávierka chýba")
            if od and not nove and o["veci"][0].get("predosla") != self.sklad.posledna()["id"]:
                return (yield from self._ina_retaz(jeho))
            for telo in o["veci"]:
                if (c := self._over_uzavierku(nove[-1] if nove else self._clanok(), telo)) is None:
                    return True
                nove.append(c)
            if uz.vyvracia(self._koniec_retaze() + nove, self.sklad.tep(self.sklad.centrala())):
                if len(nove) < MAX_VETVA and nove[-1].cislo < jeho[0]:
                    continue
                self.ina_uzavierka = nove[0].cislo
                return True
            if not all(map(self._uloz_uzavierku, nove)):
                return True
            nove = []
        self.ina_uzavierka = None
        return True

    def _over_uzavierku(self, p, telo):
        poverenia = self.sklad._poverenia()
        try:
            return uz.over_dalsiu(p, telo, poverenia) if p else uz.over_prvu(telo, poverenia)
        except ChybaSiete as e:
            if e.dovod in ("tvar", "podpis", "vacsina"):
                raise Nezmysel(e.dovod) from None
            self.ina_uzavierka = (p.cislo if p else 0) + 1
            return None

    def _uloz_uzavierku(self, c) -> bool:
        retaz = self._koniec_retaze()
        if self._prijmi(self._zmaze_ma(c.telo.get("odchody") or (), lambda: self.sklad.pridaj_uzavierku(
                c.telo, self.teraz().date().isoformat()), c.telo)).stav != "prijaty":
            return False
        self._zapamataj_retaz([*retaz, c])
        return True

    def _dalsia_uzavierka(self, telo) -> bool:
        c = self._over_uzavierku(self._clanok(), telo)
        return c is not None and self._uloz_uzavierku(c)

    def _ina_retaz(self, jeho):
        """Sieť sa rozdelila a sused má inú reťaz. Stiahne sa jeho vetva od spoločnej uzávierky, overí sa rovnako ako vlastná a
        podľa pravidiel (uzavierka.vyber) sa prejde na víťaznú. Keď sa rozhodnúť nedá, nič sa nezmení a stav to povie."""
        moja = self.sklad.posledna()
        spor = ("retaz", moja["id"], jeho[1])
        if self._pamata(self._nema, spor):
            return True
        tela = yield from self._vetva_suseda(jeho, moja["cislo"])
        if tela is None:
            return False
        self._zapamataj(self._nema, spor)
        if not tela or tela[0]["cislo"] == 1:           # priveľa rozdielnych uzávierok, alebo ani jedna spoločná
            self.ina_uzavierka = tela[0]["cislo"] if tela else jeho[0]
            return True
        k = tela[0]["cislo"] - 1
        zaklad, moje = self._precitaj_retaz(k)[-1], [json.loads(r["telo"]) for r in self.sklad.db.riadky(
            "SELECT telo FROM siet_uzavierky WHERE cislo>%s ORDER BY cislo", k)]
        jeho_vetva, moja_vetva = self._over_vetvu(zaklad, tela, prisne=True), self._over_vetvu(zaklad, moje)
        dvojite = self._dvojite(zaklad, moja_vetva, jeho_vetva)
        if dvojite:
            jeho_vetva, moja_vetva = (self._over_vetvu(zaklad, t, dvojite) for t in (tela, moje))
        tep = yield from self._tep_centraly(k, moja_vetva, jeho_vetva)
        platna, _ = uz.vyber([zaklad, *moja_vetva], [zaklad, *jeho_vetva], tep)
        if len(platna) == 1 or moja_vetva == [] == jeho_vetva:
            self._nerozhodnute(k + 1)
        elif jeho_vetva and platna[-1] is jeho_vetva[-1]:
            if self._prejdi(k, [c.telo for c in platna[1:]]):
                self._ticho = (None, [])
                self.zmena()
                self._rozhodnute()
                if tep:
                    self._prijmi(self.sklad.vloz_tep(tep, self.teraz()), ())
        else:
            self._rozhodnute()
        return True

    def _prejdi(self, k, tela):
        """Aj prijatá náhradná vetva môže obsahovať odchod tohto domu."""
        moje = {r["znacka"] for r in self.sklad._preukazy(self.uzol)} if self.uzol else set()
        doklad = next((t for t in tela if moje.intersection(t["odchody"]) and t["vydal"] != "rada"), None)
        zmazany = False

        def po_prechode():
            nonlocal zmazany
            zmazany = doklad is not None and not self.sklad._preukazy(self.uzol)
            if zmazany and self.pri_odchode:
                self.pri_odchode()

        ok = self.sklad.prejdi(k, tela, self.teraz().date().isoformat(), po_prechode=po_prechode)
        if ok and zmazany:
            self.odisiel = doklad
        return ok

    def _nerozhodnute(self, cislo):
        """Kým sa medzi reťazami nerozhodne, člen rady nepodpisuje."""
        self.ina_uzavierka = cislo
        if self.rada:
            self.rada.uloz("spor", "", {"cislo": cislo, "den": self.teraz().date().isoformat()})

    def _rozhodnute(self):
        self.ina_uzavierka = None
        if self.rada:
            self.rada.zmaz("spor")

    def _vetva_suseda(self, jeho, moja):
        """Uzávierky suseda po poslednej spoločnej. Spoločná sa hľadá dozadu stále väčším krokom. [] znamená, že je priďaleko."""
        krok, od = 1, max(0, min(moja, jeho[0]) - 1)
        while True:
            o = yield sprava("uzavierky", od=od)
            if o is None:
                return None
            tela = o["veci"]
            if not tela or tela[0].get("cislo") != od + 1:
                raise Nezmysel("sľúbená uzávierka chýba")
            if od == 0 or self.sklad._uzavierka(od)["id"] == tela[0].get("predosla"):
                break
            if moja - od > MAX_VETVA:
                return []
            krok *= 4
            od = max(0, od - krok)
        bajtov = 0
        while zapis.CISLO(tela[-1].get("cislo")) and tela[-1]["cislo"] < jeho[0]:
            o = yield sprava("uzavierky", od=tela[-1]["cislo"])
            if o is None:
                return None
            if not o["veci"] or o["veci"][0].get("cislo") != tela[-1]["cislo"] + 1:
                raise Nezmysel("sľúbená uzávierka chýba")
            bajtov += _velkost(o["veci"])
            tela = [*tela, *o["veci"]]
            if len(tela) > 2 * MAX_VETVA or bajtov > MAX_VETVA_BAJTOV:
                return []
        spolocne = 0
        for t in tela:
            try:
                uz._tvar(t)
            except ChybaSiete:
                raise Nezmysel("uzávierka") from None
            u = self.sklad._uzavierka(t["cislo"])
            if u is None or u["id"] != zapis.id_uzavierky(t):
                break
            spolocne += 1
        if spolocne == len(tela):
            raise Nezmysel("iná reťaz bez rozdielu")
        return tela[spolocne:]

    def _over_vetvu(self, p, tela, dvojite=frozenset(), prisne=False) -> list:
        """Vetva po `p` aj so skutočnými podpismi podľa dnešných poverení; po prvej neplatnej uzávierke sa skončí."""
        vetva = []
        for telo in tela:
            try:
                p = uz.over_dalsiu(p, telo, self.sklad._poverenia(), dvojite=dvojite)
            except ChybaSiete as e:
                if prisne and e.dovod in ("tvar", "podpis", "vacsina"):
                    raise Nezmysel(e.dovod) from None
                break
            vetva.append(p)
        return vetva

    def _dvojite(self, zaklad, a, b) -> frozenset:
        """Kľúče, ktoré podpísali v oboch vetvách uzávierku s rovnakým číslom: neplatí ani jeden z tých podpisov."""
        von = self.rada.dvojite() if self.rada else frozenset()
        for i, (x, y) in enumerate(zip(a, b)):
            for d in uz.dvojity_podpis(x.telo, y.telo, x.podpisali & y.podpisali):
                von |= {(d["cislo"], d["kluc"])}
                if self.rada and not i:             # dôkaz si overí každý, kto má uzávierku pred ňou
                    self.rada.prijmi("dvojity", d)
        return von

    def _tep_centraly(self, k, a, b):
        """Podpísaný tep centrály, ktorý niektorú z vetiev vyvracia, inak hociktorý. Môj sklad ten susedov mohol odmietnuť, lebo
        uvádza nižšie číslo, než mám."""
        centrala = self.sklad.centrala(k)
        p, moj = self.sklad.preukaz(centrala, k), self.sklad.tep(centrala)
        o = yield sprava("tepy", mam={})
        najneskor = (self.teraz() + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        tepy = [moj] if moj else []
        for t in o["veci"] if o and p else ():
            if t.get("uzol") != centrala:
                continue
            try:
                proto._skontroluj(zapis.TVAR_TEPU, t, "tep")
            except proto.ChybaProtokolu:
                raise Nezmysel("tep") from None
            if t["cas"] <= najneskor and zapis.over_spravu("tep", t, p["sietovy"]):
                tepy.append(t)
        return next((t for t in tepy if uz.vyvracia(a, t) or uz.vyvracia(b, t)), tepy[-1] if tepy else None)

    def _priecinky(self, cisla, p):
        preukazy, denniky = {}, {}
        while cisla:
            o = yield sprava("priecinky", cisla=cisla)
            if o is None:
                return False
            prislo = [c["cislo"] for c in o["priecinky"]]
            if not set(prislo) <= set(cisla):
                raise Nezmysel("nevyžiadaný priečinok")
            for c in o["priecinky"]:
                if any(priecinok(u) != c["cislo"] for co in ("preukazy", "denniky") for u in c[co]):
                    raise Nezmysel("uzol v cudzom priečinku")
                preukazy.update(c["preukazy"])
                denniky.update(c["denniky"])
            cisla = [i for i in cisla if i not in prislo]
        moj = self._suhrn()
        if not (yield from self._preukazy([u for u, h in preukazy.items() if moj["preukazy"].get(u) != h])):
            return False
        moj = self._suhrn()
        return (yield from self._denniky([u for u, h in denniky.items() if moj["denniky"].get(u) != h], p))

    def _preukazy(self, uzly):
        while uzly:
            o = yield sprava("preukazy", uzly=uzly[:MAX_UZLOV])
            if o is None:
                return False
            if not o["uzly"] or not set(o["uzly"]) <= set(uzly):
                raise Nezmysel("nevyžiadaný preukaz")
            for veci in o["uzly"].values():
                for x in veci["preukazy"]:
                    self._prijmi(self.sklad.pridaj_preukaz(x))
                for x in veci["zrusenia"]:
                    self._prijmi(self.sklad.pridaj_zrusenie(x))
            uzly = [u for u in uzly if u not in o["uzly"]]
        return True

    def _denniky(self, uzly, p):
        """Najprv id chýbajúcich zápisov, potom hlavičky. Nárok ostáva počas celého rozhovoru rovnaký, mení sa
        len počet už prijatých id, preto sa pri opakovaní nič nepreskočí."""
        naroky = {u: [*(self._stav_dennika(self._ids(u)) or [0, None]), 0] for u in uzly}
        while naroky:
            o = yield sprava("idcka", denniky=dict(list(naroky.items())[:MAX_UZLOV]))
            if o is None:
                return False
            if not o["denniky"] or not set(o["denniky"]) <= set(naroky):
                raise Nezmysel("nevyžiadaný denník")
            nove = []
            for u, ids in o["denniky"].items():
                naroky[u][2] += len(ids)
                nove += self.sklad.nezname(ids)
                if not ids or naroky[u][2] > 1000000:
                    del naroky[u]
            if not (yield from self._zapisy([i for i in nove if not self._pamata(self._odmietnute, i)], p)):
                return False
        return True

    def _zapisy(self, ids, p, ciele=None):
        """`ciele` sú len pri zápisoch z iných úsekov: {id: uzly, ktorých sa podľa suseda z nášho úseku týka}."""
        ids = list(dict.fromkeys(ids))
        while ids:
            pytam = ids[:MAX_ID]
            o = yield sprava("zapisy", ids=pytam)
            if o is None:
                return False
            prislo = {zapis.id_zapisu(h): (h, t) for h, t in o["zapisy"]}
            hotovo = prislo.keys() | set(o["nemam"])
            if not hotovo or not hotovo <= set(pytam):
                raise Nezmysel("nevyžiadaný zápis")
            yield from self._spomenuti(t for _, t in prislo.values() if t is not None)
            for id, (h, t) in sorted(prislo.items(), key=lambda x: x[1][0]["druh"] != "vymaz"):     # výmaz pred zmazaným
                if self.sklad.drzim(h["uzol"]):
                    v = self.sklad.vloz(h, t)
                else:
                    v = self.sklad.vloz_cudzi(h, t, (ciele or {}).get(id, ()))
                self._prijmi(v, ("tvar", "podpis"), kluce=h["druh"] in ("preukaz", "zrusenie"))
                if v.dovod == "telo_nesedi":
                    raise Nezmysel(v.dovod)
                p.prijate += v.stav in ("prijaty", "caka")
                if v.stav in ("prijaty", "caka") and self.dobehol and self.sklad.deleny():
                    self._zapamataj(self._nove, id)
                if v.stav in ("odmietnuty", "odlozeny"):
                    self._zapamataj(self._odmietnute, id)
            ids = [i for i in ids if i not in hotovo]
        return True

    def _zapamataj(self, kam, co):
        kam[co] = self.teraz() + NEMA
        kam.move_to_end(co)
        while len(kam) > 20000:
            kam.popitem(last=False)

    def _pamata(self, kde, co) -> bool:
        return co in kde and self.teraz() < kde[co]

    def _chybajuce(self, kto, dolezite) -> list:
        """Zápisy bez textu, na ktoré sa oplatí spýtať práve tohto suseda, od najnovších."""
        riadky = [r for r in self.sklad.db.riadky(
            "SELECT id, druh, uzol, telo_bajtov FROM siet_zapisy WHERE stav='platny' AND telo_stav='chyba' "
            "ORDER BY uzavierka DESC, id LIMIT 5000")
            if (not dolezite or r["druh"] in DOLEZITE) and not self._pamata(self._nema, (kto, r["id"]))]
        if dolezite or self.tabulky or not self.sklad.deleny():     # kto úsek počíta, potrebuje všetky
            return [r["id"] for r in riadky]
        # Denný strop úseku platí pre to, čo práve pribúda. Históriu si nový uzol stiahne bez neho.
        hodnotenia, dnes = self.sklad.hodnotenia(), self.teraz().date()
        if self._tiel[0] != dnes:
            self._tiel = [dnes, 0]
        cakaju = [(r["id"], r["uzol"], r["telo_bajtov"], hodnotenia.get(r["uzol"], 0)) for r in riadky
                  if r["id"] in self._nove]
        smie = us.zarad_tela(cakaju, self.sklad.posledna()["id"], us.STROP_TIEL - self._tiel[1])[0]
        return [r["id"] for r in riadky if r["id"] not in self._nove] + smie

    def _tela(self, kto, dolezite):
        ids = self._chybajuce(kto, dolezite)
        while ids and (dolezite or self.strop.smie_bezne(kto)):
            pytam = ids[:MAX_ID]
            o = yield sprava("tela", ids=pytam, dolezite=dolezite)
            if o is None:
                return dolezite     # dôležité sa odmietnuť nemajú, bežné prídu nabudúce
            hotovo = o["tela"].keys() | set(o["nemam"])
            if not hotovo or not hotovo <= set(pytam):
                raise Nezmysel("nevyžiadaný text")
            yield from self._spomenuti(o["tela"].values())
            for id in hotovo:
                # Hlavička mohla medzitým zmiznúť, napríklad výmazom z tej istej dávky.
                znama = self.sklad.daj([id])
                if id in o["tela"] and znama:
                    v = self._prijmi(self.sklad.vloz(znama[0][0], o["tela"][id]), kluce=dolezite)
                    if v.dovod == "telo_nesedi":
                        raise Nezmysel(v.dovod)
                    if v.telo != "chyba":
                        if self._nove.pop(id, None):
                            self._tiel[1] += znama[0][0]["telo_bajtov"]
                        continue
                self._zapamataj(self._nema, (kto, id))
            ids = [i for i in ids if i not in hotovo]
        return True

    def _tepy(self):
        for _ in range(5):
            mam = {u: [t["uzavierka"][0], t["cas"]] for u, t in self._vsetky_tepy().items()}
            o = yield sprava("tepy", mam=mam)
            if o is None:
                return
            stavy = [self._prijmi(self.sklad.vloz_tep(t, self.teraz()), kluce=False).stav for t in o["veci"]]
            if "prijaty" not in stavy:
                return

    def _listy(self, uzavierka):
        listy = []
        while True:
            o = yield sprava("listy", uzavierka=uzavierka, od=len(listy))
            if o is None or not o["listy"]:
                return
            listy += o["listy"]
            if len(listy) >= o["spolu"] or len(listy) > 200000:
                break
        self.sklad.pridaj_listy(uzavierka, listy)

    # --- balíky ---

    def _mam_balik(self, odtlacok) -> bool:
        return self.sklad.db.jeden("SELECT odtlacok FROM siet_baliky WHERE odtlacok=%s", odtlacok) is not None

    def _chcem_baliky(self, kto) -> list:
        """Balíky z posledného roka má každý, staršie len ten, komu ich určil výpočet. V sieti s viacerými úsekmi vždy len
        držitelia, a tých je viac."""
        hranica = self.sklad.posledna()["cislo"] if self.sklad.drzane() != VSETKO else self.sklad._hranica_mesiace(12)
        riadky = self.sklad.db.riadky(
            "SELECT o.hodnota AS odtlacok, MAX(z.uzavierka) AS n FROM siet_odkazy o JOIN siet_zapisy z ON z.id=o.id "
            "LEFT JOIN siet_baliky b ON b.odtlacok=o.hodnota WHERE o.druh='balik' AND z.stav='platny' "
            "AND b.odtlacok IS NULL GROUP BY o.hodnota ORDER BY o.hodnota")
        moje = [r["odtlacok"] for r in riadky if not self._pamata(self._nema, (kto, r["odtlacok"]))
                and (r["n"] > hranica or self.uzol in self.sklad.drzitelia(r["odtlacok"]))]
        return moje + [b for b in self.sklad.baliky_katalogu() if b not in moje and not self._pamata(self._nema, (kto, b))]

    def _kde(self, kto, odtlacok):
        """Balík spolu skladajú všetci susedia, po nezhode každý zvlášť, aby sa ukázalo, kto klame."""
        return (odtlacok, kto) if odtlacok in self._sporne else odtlacok

    def _baliky(self, kto):
        for odtlacok in self._chcem_baliky(kto):
            while self.strop.smie_bezne(kto) and not self._mam_balik(odtlacok):
                r = self._rozrobene.get(self._kde(kto, odtlacok))
                od = len(r.obsah) if r else 0
                o = yield sprava("balik", odtlacok=odtlacok, od=od)
                if o is None:
                    return
                if not o["velkost"]:
                    self._zapamataj(self._nema, (kto, odtlacok))
                    break
                self._pridaj_kusok(kto, odtlacok, od, o)

    def _pridaj_kusok(self, kto, odtlacok, od, o):
        """Pokračuje od miesta, kde sa skončilo, aj keď zvyšok dáva iný sused."""
        try:
            kusok = base64.b64decode(o["kusok"], validate=True)
        except binascii.Error:
            raise Nezmysel("kúsok balíka") from None
        if not 0 < len(kusok) <= min(KUSOK, o["velkost"] - od):
            raise Nezmysel("kúsok balíka")
        kde = self._kde(kto, odtlacok)
        r = self._rozrobene.setdefault(kde, _Rozrobeny(o["velkost"]))
        self._rozrobene.move_to_end(kde)
        while len(self._rozrobene) > MAX_ROZROBENYCH:
            self._rozrobene.popitem(last=False)
        if r.velkost != o["velkost"]:
            self._spor(kto, odtlacok, r)
            return
        if len(r.obsah) != od:                  # medzitým tento kúsok priniesol iný rozhovor
            return
        r.obsah += kusok
        r.zdroje.add(kto)
        if len(r.obsah) < r.velkost:
            return
        if hashlib.sha256(r.obsah).hexdigest() != odtlacok:
            self._spor(kto, odtlacok, r)
            return
        del self._rozrobene[kde]
        self._sporne.pop(odtlacok, None)
        self.sklad.vloz_balik(bytes(r.obsah))

    def _spor(self, kto, odtlacok, r):
        self._rozrobene.pop(self._kde(kto, odtlacok), None)
        if r.zdroje <= {kto}:
            raise Nezmysel("balík nesedí")
        self._zapamataj(self._sporne, odtlacok)

    # --- potvrdenky pre vlastné zápisy a balíky ---

    def _nepotvrdil(self, uzol) -> tuple:
        """Čo z môjho mi `uzol` ešte nepotvrdil: () alebo (denník áno/nie, balíky). Uzol z iného úseku potvrdí len zápisy,
        ktoré sa ho týkajú."""
        if self.sklad.deleny() and not self.sklad.drzim(uzol):
            m, b = self.sklad.miesto(uzol), self.sklad.delenie()["dalsie"]
            ids = [] if m is None else [r["id"] for r in self.sklad.na_dorucenie((us.usek(m, b), b), len_moje=True)]
            return (False, list(dict.fromkeys(ids))[:50]) if ids else ()
        koniec = self.sklad._koniec(self.uzol)
        mam = {r["predmet"]: r["cislo"] for r in self.sklad.db.riadky(
            "SELECT predmet, cislo FROM siet_potvrdenky WHERE uzol=%s", uzol)}
        baliky = [r["hodnota"] for r in self.sklad.db.riadky(
            "SELECT DISTINCT hodnota FROM siet_odkazy WHERE druh='balik' AND uzol=%s ORDER BY hodnota", self.uzol)]
        baliky = [b for b in baliky if b not in mam and self._mam_balik(b)][:50]
        dennik = bool(koniec) and mam.get(self.uzol, 0) < koniec["cislo"]
        return (dennik, baliky) if dennik or baliky else ()

    def _potvrdenky(self, kto):
        uzol = self._podla_kluca().get(kto)
        if uzol is None or not (chyba := self._nepotvrdil(uzol)):
            return
        o = yield sprava("potvrdenky", baliky=chyba[1])
        for v in o["veci"] if o else ():
            if v.get("uzol") != uzol or v.get("predmet") not in (self.uzol, *chyba[1]):
                raise Nezmysel("nevyžiadaná potvrdenka")
            self._prijmi(self.sklad.vloz_potvrdenku(v), ("tvar", "podpis"), kluce=False)

    def caka(self) -> dict:
        """Vlastné zápisy, ktoré ešte nepotvrdili tri iné uzly: počet a uzávierka najstaršieho. V sieti, kde ich toľko nie je,
        stačia všetky. Inak by dom o týždeň hlásil poruchu, ktorú nemá ako odstrániť."""
        potvrdene = [r["cislo"] for r in self.sklad.db.riadky(
            "SELECT uzol, cislo FROM siet_potvrdenky WHERE predmet=%s ORDER BY cislo DESC", self.uzol)
            if self.uzol != r["uzol"] and (p := self.sklad.preukaz(r["uzol"])) and p["hlas"]]
        ostatne = {u for u, p in self.sklad.uzly().items() if p["hlas"]} - {self.uzol, self.sklad.centrala()}
        treba = min(KOPIE, len(ostatne))
        if not treba:                       # okrem centrály tu ešte nikto nie je
            return {"pocet": 0, "od": None}
        po = potvrdene[treba - 1] if len(potvrdene) >= treba else 0
        r = self.sklad.db.jeden("SELECT COUNT(*) AS n, MIN(uzavierka) AS od FROM siet_zapisy WHERE uzol=%s "
                                "AND stav='platny' AND cislo>%s", self.uzol, po)
        od = r["n"] and self.sklad._uzavierka(r["od"])
        return {"pocet": r["n"], "od": od["den"] if od else None}
