"""Výmena zápisov medzi dvoma uzlami, bez siete a bez hodín (docs/SIET.md, Výmena so susedom).

Jeden uzol sa pýta, druhý odpovedá. Najprv porovnajú jediný odtlačok všetkého. Pri rozdiele si pýtajúci
stiahne, čo mu chýba, a potom sa úlohy obrátia tým istým spojením. Stačí preto, že sa dovolá jeden z nich.
Stav rozhovoru drží len ten, kto sa pýta, a všetko prijaté hneď uloží: po prerušení pokračuje tam, kde bol.

  Vymena.rozhovor(kto)          generátor: dáva bajty žiadostí a prijíma bajty odpovedí
  Vymena.odpovedz(kto, bajty)   bajty odpovede, alebo None: susedovi sa neodpovedá
  Vymena.zisti_koniec(…)        kde podľa suseda končí vlastný denník
  Strop                         denný prenos a miesto, pätina je vyhradená pre dôležité

`kto` je sieťový kľúč druhej strany, ktorý overilo spojenie. Všetko prijaté prejde kontrolou skladu. Kto
pošle dokázateľný nezmysel alebo priveľa správ, tomu sa na čas neodpovedá a nikto sa ho nepýta.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import timedelta

from . import uzavierka as uz
from . import zapis
from .sklad import KOPIE
from .zapis import ChybaSiete, proto

VERZIA = 1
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
               {"potvrdenka": _VEC, "hlavicka": _n(_VEC), "dokaz": _n(zapis.TVAR_DOKAZU_KONCA)}),
    "obrat": ({"cislo": _c(0, 100000), "odpoved": _n(_VEC)}, {"ziadost": _n(_VEC)}),
}
ODMIETNUTIA = ("neznamy", "neskor", "strop", "verzia")
_NIE = {"dovod": proto._jedno(*ODMIETNUTIA)}
BEZNE = frozenset(("tela", "balik"))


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
    None a neodpovedá sa nikomu."""

    def __init__(self, sklad, uzol: str | None, par, *, teraz, strop: Strop | None = None):
        self.sklad, self.uzol, self.par, self.teraz = sklad, uzol, par, teraz
        self.strop = strop or Strop(teraz)
        self.susedia = Susedia(teraz)
        self.ina_uzavierka = None       # číslo uzávierky, od ktorej má sused inú reťaz
        self._dobehnute = None          # kedy naposledy skončilo sťahovanie hlavičiek a výmazov
        self._pamat = {}                # výpočty z celej databázy, platia minútu alebo do zmeny
        self._nema, self._odmietnute, self._sporne = OrderedDict(), OrderedDict(), OrderedDict()
        self._posledny_clanok = (None, None)
        self._rozrobene, self._obraty = OrderedDict(), OrderedDict()

    # --- čo mám ---

    def _raz(self, meno, vypocet):
        kedy, hodnota = self._pamat.get(meno, (None, None))
        if kedy is None or not timedelta() <= self.teraz() - kedy < timedelta(minutes=1):
            hodnota = vypocet()
            self._pamat[meno] = (self.teraz(), hodnota)
        return hodnota

    def zmena(self, kluce=True):
        """Do skladu pribudlo niečo, čo mohlo zmeniť súhrn. Zoznam kľúčov sa po bežnom zápise neprepočítava."""
        for meno in ("suhrn", "tepy", *(("kluce",) if kluce else ())):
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

    def _odtlacok_tepov(self) -> str:
        return self._raz("tepy", lambda: proto.odtlacok(list(self._vsetky_tepy().values())))

    def _mam_listy(self):
        """Číslo poslednej uzávierky, ak k nej máme celý strom, inak None."""
        n = self.sklad.posledna()["cislo"]
        return n if n and self.sklad.db.jeden("SELECT odtlacok FROM siet_listy WHERE uzavierka=%s", n) else None

    @property
    def dobehol(self) -> bool:
        return self._dobehnute is not None and self.teraz() - self._dobehnute < ZASTARANE

    # --- odpovedajúci ---

    def odpovedz(self, kto: str, bajty: bytes):
        """Odpoveď na jednu žiadosť. None znamená zavrieť spojenie bez slova."""
        if self.uzol is None or self.susedia.mlci(kto) or not self.strop.smie(kto):
            return None
        bezne = False
        try:
            if not self.susedia.dalsia(kto):
                raise Nezmysel("priveľa správ")
            m = _otvor(bajty)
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
            if not self.susedia.dalsia(None, MAX_NEZNAMYCH) or not self._predstavil_sa(kto, m):
                return sprava("nie", dovod="neznamy")
            uzol = self._podla_kluca()[kto]
        if m["t"] in BEZNE and not m.get("dolezite"):
            if not self.dobehol:
                return sprava("nie", dovod="neskor")
            if not self.strop.smie_bezne(kto, cudzim=True):
                return sprava("nie", dovod="strop")
        return sprava(m["t"], **getattr(self, "_daj_" + m["t"])(uzol, kto, m))

    def _predstavil_sa(self, kto, m) -> bool:
        p = m.get("preukaz") if m["t"] == "ahoj" else None
        if not p or p.get("sietovy") != kto:
            return False
        self.sklad.pridaj_preukaz(p)
        self.zmena()
        return kto in self._podla_kluca()

    def _daj_ahoj(self, uzol, kto, m):
        return {"odtlacok": self._suhrn()["odtlacok"], "tepy": self._odtlacok_tepov(),
                "listy": self._mam_listy(), "chce": self._chcem_od(kto, uzol)}

    def _chcem_od(self, kto, uzol) -> bool:
        return bool(self._chybajuce(kto, False) or self._chcem_baliky(kto) or self._nepotvrdil(uzol))

    def _daj_prehlad(self, uzol, kto, m):
        s = self._suhrn()
        return {k: s[k] for k in ("uzavierka", "poverenia", "odchody", "priecinky")}

    def _daj_priecinky(self, uzol, kto, m):
        casti = self._suhrn()["casti"]
        return {"priecinky": _davka({"cislo": i, **casti[i]} for i in dict.fromkeys(m["cisla"]))}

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
        mam = {zapis.id_zapisu(h): [h, t if h["druh"] in DOLEZITE else None] for h, t in self.sklad.daj(m["ids"])}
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

    def _daj_potvrdenky(self, uzol, kto, m):
        cislo, id = self.sklad.mam_po(uzol)
        veci = [self._potvrdenka(uzol, cislo, id)] if cislo else []
        return {"veci": veci + [self._potvrdenka(b) for b in m["baliky"] if self._mam_balik(b)]}

    def _daj_koniec(self, uzol, kto, m):
        """Po ktorý zápis poznám denník pýtajúceho. Nezáleží na texte, číslo sa nesmie použiť znova."""
        r = self.sklad._koniec(uzol)
        cislo, id = (r["cislo"], r["id"]) if r else (0, None)
        return {"potvrdenka": self._potvrdenka(uzol, cislo, id, m["vyzva"]),
                "hlavicka": r and json.loads(r["hlavicka"]),
                "dokaz": self.sklad.dokaz_konca(self.sklad.posledna()["cislo"], uzol)}

    def _obrat(self, kto, m):
        """Teraz sa pýtam ja: žiadosť ide v odpovedi, odpoveď na ňu v ďalšej správe. (odpoveď, bežný prenos)"""
        if self._podla_kluca().get(kto) is None:
            return sprava("nie", dovod="neznamy"), False
        o = self._obraty.get(kto)
        if m["cislo"] == 0:
            o = self._obraty[kto] = _Obrat(self._tahaj(kto, Priebeh()), self.teraz())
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
                p.dovod = p.dovod or "odmietol"
                return p
            if a["chce"] or not self._zhoda(a):
                yield from self._otoc(kto)
                yield from self._drotom(kto, self._potvrdenky(kto))
                a = yield from self._drotom(kto, self._ahoj())
            p.zhoda = a is not None and self._zhoda(a)
        except Nezmysel:
            self.susedia.potrestaj(kto)
            p.dovod = "nezmysel"
        return p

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

    def _zhoda(self, a) -> bool:
        return (a["odtlacok"], a["tepy"]) == (self._suhrn()["odtlacok"], self._odtlacok_tepov())

    def _drotom(self, kto, kroky):
        """Žiadosti z `kroky` premení na bajty a odpovede overí skôr, než ich `kroky` uvidia."""
        vstup = None
        while True:
            try:
                ziadost = kroky.send(vstup)
            except StopIteration as e:
                return e.value
            if not self.strop.smie(kto):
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

    def _tahaj(self, kto, p):
        """Stiahne od suseda, čo tu chýba: najprv odchody a výmazy, texty a balíky až po nich. Vráti jeho `ahoj`."""
        a = yield from self._ahoj()
        if a is None:
            return None
        if a["odtlacok"] != self._suhrn()["odtlacok"] and not (yield from self._rozdiely(p)):
            return None
        if not (yield from self._tela(kto, dolezite=True)):
            return None
        self._dobehnute = self.teraz()
        if a["tepy"] != self._odtlacok_tepov():
            yield from self._tepy()
        if a["listy"] == self.sklad.posledna()["cislo"] and self._mam_listy() is None:
            yield from self._listy(a["listy"])
        if (yield from self._tela(kto, dolezite=False)):
            yield from self._baliky(kto)
        yield from self._potvrdenky(kto)
        return a

    def _ahoj(self):
        """Preukaz sa posiela, len keď nás sused nepozná. Nový uzol ho má skôr než uzávierku, od ktorej platí."""
        a = yield sprava("ahoj", preukaz=None)
        if a is None and (moje := self.sklad._preukazy(self.uzol)):
            a = yield sprava("ahoj", preukaz=json.loads(moje[-1]["preukaz"]))
        return a

    def _prijmi(self, v, tresta=("tvar",), kluce=True):
        """Výsledok zo skladu. Potrestá sa len to, čo poctivý sused nemohol mať uložené."""
        if v.stav == "odmietnuty" and v.dovod in tresta:
            raise Nezmysel(v.dovod)
        if v.stav not in ("znamy", "odmietnuty"):
            self.zmena(kluce)
        return v

    def _rozdiely(self, p):
        o = yield sprava("prehlad")
        if o is None:
            return False
        moj = self._suhrn()
        if o["odchody"] != moj["odchody"] and not (yield from self._odchody()):
            return False
        if o["poverenia"] != moj["poverenia"]:
            if (x := (yield sprava("poverenia"))) is None:
                return False
            for v in x["veci"]:
                self._prijmi(self.sklad.pridaj_poverenie(v), ("tvar", "podpis"))
        if not (yield from self._uzavierky(o["uzavierka"])):
            return False
        if not self.strop.smie_ukladat():       # plný disk: už len výmazy a uzávierky, tie miesto uvoľňujú
            p.dovod = "plno"
            return True
        rozdielne = [i for i, h in enumerate(o["priecinky"]) if h != self._suhrn()["priecinky"][i]]
        return not rozdielne or (yield from self._priecinky(rozdielne, p))

    def _odchody(self):
        po = ""
        while po is not None:
            o = yield sprava("odchody", po=po or None)
            if o is None:
                return False
            for v in o["veci"]:
                self._prijmi(self.sklad.prijmi_odchod(v))
            if o["dalej"] is not None and o["dalej"] <= po:
                raise Nezmysel("zoznam odchodov sa točí")
            po = o["dalej"]
        return True

    def _clanok(self):
        """Posledná uzávierka s tým, čo treba na overenie ďalšej. Uložené už overené sú, znova sa len prečítajú."""
        u = self.sklad.posledna()
        kedy, c = self._posledny_clanok
        if u["cislo"] and kedy != u["id"]:
            tela = [json.loads(r["telo"]) for r in self.sklad.db.riadky("SELECT telo FROM siet_uzavierky ORDER BY cislo")]
            c = uz.over_retaz(tela, self.sklad._poverenia(), sedi=lambda *_: True)[-1]
            self._posledny_clanok = (u["id"], c)
        return c if u["cislo"] else None

    def _uzavierky(self, jeho):
        """Reťaz sa overí tu, sklad podpisy uzávierok nekontroluje. Inú reťaz nahlási, nič nemaže."""
        moja = self.sklad.posledna()
        if 0 < jeho[0] <= moja["cislo"] and self.sklad._uzavierka(jeho[0])["id"] != jeho[1]:
            self.ina_uzavierka = jeho[0]
            return True
        while (od := self.sklad.posledna()["cislo"]) < jeho[0]:
            o = yield sprava("uzavierky", od=od)
            if o is None:
                return False
            if not o["veci"]:
                raise Nezmysel("sľúbená uzávierka chýba")
            for telo in o["veci"]:
                if not self._dalsia_uzavierka(telo):
                    return True
        self.ina_uzavierka = None
        return True

    def _dalsia_uzavierka(self, telo) -> bool:
        p, poverenia = self._clanok(), self.sklad._poverenia()
        try:
            c = uz.over_dalsiu(p, telo, poverenia) if p else uz.over_prvu(telo, poverenia)
        except ChybaSiete as e:
            if e.dovod in ("tvar", "podpis", "vacsina"):
                raise Nezmysel(e.dovod) from None
            self.ina_uzavierka = (p.cislo if p else 0) + 1
            return False
        if self._prijmi(self.sklad.pridaj_uzavierku(telo, self.teraz().date().isoformat())).stav != "prijaty":
            return False
        self._posledny_clanok = (c.id, c)
        return True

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

    def _zapisy(self, ids, p):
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
            for id, (h, t) in prislo.items():
                v = self._prijmi(self.sklad.vloz(h, t), ("tvar", "podpis"), kluce=h["druh"] in ("preukaz", "zrusenie"))
                if v.dovod == "telo_nesedi":
                    raise Nezmysel(v.dovod)
                p.prijate += v.stav in ("prijaty", "caka")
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
        return [r["id"] for r in self.sklad.db.riadky(
            "SELECT id, druh FROM siet_zapisy WHERE stav='platny' AND telo_stav='chyba' "
            "ORDER BY uzavierka DESC, id LIMIT 5000")
            if (not dolezite or r["druh"] in DOLEZITE) and not self._pamata(self._nema, (kto, r["id"]))]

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
            for id in hotovo:
                # Hlavička mohla medzitým zmiznúť, napríklad výmazom z tej istej dávky.
                znama = self.sklad.daj([id])
                if id in o["tela"] and znama:
                    v = self._prijmi(self.sklad.vloz(znama[0][0], o["tela"][id]), kluce=dolezite)
                    if v.dovod == "telo_nesedi":
                        raise Nezmysel(v.dovod)
                    if v.telo != "chyba":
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
        """Balíky z posledného roka má každý, staršie len ten, komu ich určil výpočet."""
        hranica = self.sklad._hranica_mesiace(12)
        riadky = self.sklad.db.riadky(
            "SELECT o.hodnota AS odtlacok, MAX(z.uzavierka) AS n FROM siet_odkazy o JOIN siet_zapisy z ON z.id=o.id "
            "LEFT JOIN siet_baliky b ON b.odtlacok=o.hodnota WHERE o.druh='balik' AND z.stav='platny' "
            "AND b.odtlacok IS NULL GROUP BY o.hodnota ORDER BY o.hodnota")
        return [r["odtlacok"] for r in riadky if not self._pamata(self._nema, (kto, r["odtlacok"]))
                and (r["n"] > hranica or self.uzol in self.sklad.drzitelia(r["odtlacok"]))]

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
        """Čo z môjho mi `uzol` ešte nepotvrdil: () alebo (denník áno/nie, balíky)."""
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
        """Vlastné zápisy, ktoré ešte nepotvrdili tri iné uzly: počet a uzávierka najstaršieho."""
        potvrdene = [r["cislo"] for r in self.sklad.db.riadky(
            "SELECT uzol, cislo FROM siet_potvrdenky WHERE predmet=%s ORDER BY cislo DESC", self.uzol)
            if self.uzol != r["uzol"] and (p := self.sklad.preukaz(r["uzol"])) and p["hlas"]]
        po = potvrdene[KOPIE - 1] if len(potvrdene) >= KOPIE else 0
        r = self.sklad.db.jeden("SELECT COUNT(*) AS n, MIN(uzavierka) AS od FROM siet_zapisy WHERE uzol=%s "
                                "AND stav='platny' AND cislo>%s", self.uzol, po)
        od = r["n"] and self.sklad._uzavierka(r["od"])
        return {"pocet": r["n"], "od": od["den"] if od else None}
