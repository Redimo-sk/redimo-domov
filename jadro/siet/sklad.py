"""Sklad siete domácností: denníky všetkých uzlov, ich telá, preukazy a uzávierky (docs/SIET.md).

Zásada: stav skladu závisí len od toho, čo doň prišlo, nie od poradia ani času. Vloženie sa dá
opakovať. Limity, lehoty aj platnosť kľúčov sa počítajú z hlavičiek a z uzávierok, preto vyjdú na
každom uzle rovnako. Výsledok vloženia je hodnota, nie výnimka: chyba jedného zápisu nezastaví ostatné.

  vloz(hlavicka, telo)                    kontrola a uloženie zápisu; stav, dôvod a stav tela
  pridaj_poverenie, pridaj_preukaz        kľúče centrály a uzlov
  pridaj_zrusenie, prijmi_odchod          pokyny; odchod zmaže uzol jedným prechodom
  pridaj_uzavierku(telo, dnes)            posunie čas siete, uplynuté zmaže a čakajúce zaradí
  suhrn, chyba_druhemu, nezname, daj      výmena so susedom
  obnov_koniec, priprav                   vlastný zápis, až keď je istý koniec denníka
  tema(id)                                rozhovor v poradí aj s medzerami

Podpisy uzávierky overuje úloha uzávierok ešte pred `pridaj_uzavierku`.
"""

from __future__ import annotations

import hashlib
import heapq
import json
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from . import preukaz as pr
from . import zapis
from .zapis import ChybaSiete, proto

# Najviac zápisov a bajtov tiel jedného uzla medzi dvoma uzávierkami.
LIMITY = {"novy": (10, 64 * 1024), "overeny": (30, 256 * 1024),
          "spolahlivy": (100, 1024 * 1024), "oporny": (200, 2048 * 1024)}
NASOBOK_HLAVICIEK = 5       # nad toľkonásobok počtu sa neprijme ani hlavička
MAX_VARIANT = 2             # na dôkaz o rozdvojení stačia dva zápisy s jedným číslom
MAX_CAKAJUCICH = 1000       # na jeden uzol
MAX_UZAVIEROK_NARAZ = 100
KOPIE = 3                   # koľko iných uzlov potvrdí uloženie aj koniec denníka
DRZITELIA = 7
TICHO_PRE_NOVY_UZOL_DNI = 30

# Všetko, čo sa pri odchode zmaže podľa stĺpca `uzol`.
TABULKY_UZLA = ("siet_zapisy", "siet_tela", "siet_odkazy", "siet_preukazy", "siet_zrusenia",
                "siet_tepy", "siet_potvrdenky")

DOVODY = {
    "tvar": "Nemá predpísaný tvar, preto sa neuložil.",
    "podpis": "Podpis nesedí, preto sa neuložil.",
    "preukaz": "Preukaz tohto uzla ešte nemáme. Skúsi sa znova, keď príde.",
    "kluc": "Kľúč, ktorým je podpísaný, v tom čase neplatil.",
    "odisiel": "Uzol zo siete odišiel, jeho údaje sa už neprijímajú.",
    "predosly": "Čaká na predošlý zápis.",
    "uzavierka": "Čaká na uzávierku, ktorú ešte nemáme.",
    "retaz": "Nenadväzuje na predošlý, preto sa neuložil.",
    "rozdvojeny": "Dva zápisy s týmto číslom už máme ako dôkaz, ďalší sa neukladá.",
    "limit": "Uzol medzi dvoma uzávierkami poslal priveľa zápisov, tento sa neuložil.",
    "nad_limit": "Uzol prekročil limit, text zápisu sa nešíri.",
    "uplynuty": "Lehota zápisu uplynula.",
    "uplynute": "Lehota textu uplynula.",
    "plno": "Od tohto uzla čaká priveľa zápisov bez predošlých. Skúsi sa neskôr.",
    "telo_nesedi": "Text nepatrí k hlavičke, skúsi sa od iného uzla.",
    "telo_tvar": "Text nemá predpísaný tvar, uložila sa len hlavička.",
    "udaje": "Obsahuje osobný údaj alebo tajomstvo, preto sa text neuložil.",
    "zmazane": "Text bol zmazaný a znova sa neprijme.",
    "neznamy_uzol": "Spomína uzol, ktorého preukaz nemáme, preto sa text neuložil.",
    "seria": "Preukaz nenadväzuje na sériu, ktorú máme.",
    "vymena": "Výmenu kľúčov nepodpísal starý ani obnovovací kľúč.",
    "centrala": "Kľúč centrály ešte nemáme alebo sa jej tento pokyn netýka.",
    "ina_uzavierka": "Uzávierku s týmto číslom máme inú. Rozhodne sa podľa pravidiel rady.",
    "hodiny": "Je z budúcnosti. Skontrolujte dátum a čas počítača.",
    "stary_tep": "Novší tep už máme.",
    "balik": "Balík nepatrí k žiadnemu riešeniu alebo je priveľký.",
}


@dataclass(frozen=True)
class Vysledok:
    """stav: prijaty, znamy, caka (uložený, ešte neplatí), odlozeny (neuložený, skúsiť znova),
    odmietnuty. `telo` je stav tela pri zápise."""
    stav: str
    dovod: str = ""
    telo: str = ""

    @property
    def text(self) -> str:
        return DOVODY.get(self.dovod, "")


# --- výpočty bez databázy ----------------------------------------------------------------------------


def nacitaj_lehoty(cesta=Path(__file__).with_name("lehoty.json")) -> dict:
    lehoty = json.loads(Path(cesta).read_text(encoding="utf-8"))
    if set(lehoty["druhy"]) != set(zapis.DRUHY):
        raise ChybaSiete("lehoty", "V lehoty.json musí byť každý druh zápisu práve raz. Doplňte ho.")
    return lehoty


def drzitelia(odtlacok: str, uzly, pocet: int = DRZITELIA) -> list:
    """Uzly, ktoré držia balík alebo starý zápis. Každý uzol má pre odtlačok vlastné poradie, preto sa
    pri príchode alebo odchode uzla presunie len to, čo sa týka jeho."""
    def vaha(uzol):
        return hashlib.sha256(b"redimo-domov-drzitel/v1\n" + proto.canonical([odtlacok, uzol])).digest()
    return sorted(set(uzly), key=vaha, reverse=True)[:pocet]


def zorad_temu(spravy: list) -> list:
    """Odpoveď ide vždy za správou, na ktorú odpovedá, inak rozhoduje uzávierka, čas a id. `spravy` majú
    `id`, `po` (id správy, za ktorú patria, alebo None) a `kluc` (None, keď správu nemáme)."""
    podla_id = {s["id"]: s for s in spravy}
    deti = {}
    for s in spravy:
        deti.setdefault(s["po"] if s["po"] in podla_id else None, []).append(s)

    def kluc(s):    # chýbajúca správa sa ukáže tesne pred prvou odpoveďou na ňu
        return s["kluc"] or min((kluc(d) for d in deti.get(s["id"], ())), default=(0, "", s["id"]))
    halda = [(kluc(s), s["id"]) for s in deti.get(None, ())]
    heapq.heapify(halda)
    poradie = []
    while halda:
        id = heapq.heappop(halda)[1]
        poradie.append(podla_id[id])
        for d in deti.get(id, ()):
            heapq.heappush(halda, (kluc(d), d["id"]))
    return poradie


def _json(x) -> str:
    return proto.canonical(x).decode("utf-8")


def _minus_dni(den: str, dni: int) -> str:
    return (date.fromisoformat(den) - timedelta(days=dni)).isoformat()


# --- sklad -----------------------------------------------------------------------------------------------


class Sklad:
    """`db` je Ulozisko z kardea_kanal, `hlavny` verejný hlavný kľúč centrály z vydania. `uroven` vráti
    úroveň uzla pri uzávierke, musí závisieť len od nej."""

    def __init__(self, db, hlavny: str, *, uroven=lambda uzol, uzavierka: "novy", lehoty=None,
                 kontrola=zapis.skontroluj_udaje):
        self.db, self.hlavny, self.uroven, self.kontrola = db, hlavny, uroven, kontrola
        self.lehoty = lehoty or nacitaj_lehoty()
        self._pise = None   # uzol, ktorého koniec denníka je od spustenia overený

    # --- uzávierky a čas siete ---

    def _uzavierka(self, cislo):
        return self.db.jeden("SELECT * FROM siet_uzavierky WHERE cislo=%s", cislo)

    def posledna(self) -> dict:
        return (self.db.jeden("SELECT * FROM siet_uzavierky ORDER BY cislo DESC")
                or {"cislo": 0, "id": None, "den": None, "vydal": "centrala", "telo": None})

    def _hranica(self, den: str) -> int:
        """Posledná uzávierka najneskôr z daného dňa, -1 ak žiadna taká nie je."""
        n = self.db.jeden("SELECT MAX(cislo) AS n FROM siet_uzavierky WHERE den<=%s", den)["n"]
        return -1 if n is None else n

    def _hranica_mesiace(self, mesiace: int) -> int:
        den = self.posledna()["den"]
        return -1 if den is None else self._hranica(pr.posun_mesiace(den, -mesiace))

    def pridaj_uzavierku(self, telo, dnes: str) -> Vysledok:
        """Uzávierka s už overenými podpismi. `dnes` je dnešný deň: uzávierka z budúcnosti by zmazala
        texty, ktorým lehota ešte neuplynula, a to sa nedá vrátiť."""
        try:
            zapis.skontroluj_telo("uzavierka", telo)
        except proto.ChybaProtokolu:
            return Vysledok("odmietnuty", "tvar")
        id, cislo, posledna = zapis.id_uzavierky(telo), telo["cislo"], self.posledna()
        if cislo <= posledna["cislo"]:
            zname = self._uzavierka(cislo)["id"] == id
            return Vysledok("znamy") if zname else Vysledok("odmietnuty", "ina_uzavierka")
        if cislo != posledna["cislo"] + 1:
            return Vysledok("odlozeny", "uzavierka")
        if telo["predosla"] != posledna["id"] or telo["den"] < (posledna["den"] or ""):
            return Vysledok("odmietnuty", "retaz")
        if telo["den"] > _minus_dni(dnes, -1):
            return Vysledok("odlozeny", "hodiny")
        with self.db.transakcia():
            self.db.zmen("INSERT INTO siet_uzavierky (cislo, id, den, vydal, telo) VALUES (%s,%s,%s,%s,%s)",
                         cislo, id, telo["den"], telo["vydal"], _json(telo))
            for znacka in telo["odchody"]:
                self._odchod_z_uzavierky(znacka, telo)
            self._uprac()
            self._zarad(self._cakajuce())
        return Vysledok("prijaty")

    def _odchod_z_uzavierky(self, znacka, telo):
        """Uzávierka nesie značky natrvalo, preto ich má aj uzol, ktorý pokyn nestihol. Rada nemá právo
        zmazať domácnosť: jej uzávierka bez pokynu len zabráni, aby odídený uzol pridal niečo nové. Údaje zmaže
        až pokyn, keď príde."""
        r = self.db.jeden("SELECT uzol FROM siet_preukazy WHERE znacka=%s", znacka)
        if r and r["uzol"] == self.centrala():
            return
        if r and telo["vydal"] != "rada":
            self._zmaz_uzol(r["uzol"])
        self._zapis_znacku(znacka, telo["cislo"], None)

    def stvorice(self) -> list:
        """[sol, uzol, číslo, id] posledného zápisu každého denníka, z nich je koreň uzávierky."""
        posledna, vysledok = self.posledna()["cislo"], []
        for r in self.db.riadky("SELECT DISTINCT uzol FROM siet_zapisy WHERE stav='platny' ORDER BY uzol"):
            preukazy = [json.loads(p["preukaz"]) for p in self._preukazy(r["uzol"])]
            p = max(preukazy, key=lambda p: (p["od_uzavierky"] <= posledna, p["seria"]))
            koniec = self._koniec(r["uzol"])
            vysledok.append([p["sol"], r["uzol"], koniec["cislo"], koniec["id"]])
        return vysledok

    def pridaj_listy(self, uzavierka: int, stvorice) -> Vysledok:
        """Listy stromu k uzávierke. Pri uzle, ktorý už odišiel, sa uloží len odtlačok."""
        u = self._uzavierka(uzavierka)
        if u is None:
            return Vysledok("odlozeny", "uzavierka")
        if not isinstance(stvorice, list) or not all(map(zapis.STVORICA, stvorice)):
            return Vysledok("odmietnuty", "tvar")
        listy = {zapis.list_stromu(*s): s for s in stvorice}
        telo = json.loads(u["telo"])
        if zapis.koren(listy) != telo["koren"] or len(listy) != telo["listov"]:
            return Vysledok("odmietnuty", "ina_uzavierka")
        with self.db.transakcia():
            for odtlacok, (sol, uzol, cislo, id) in listy.items():
                udaje = (uzol, cislo, id, sol) if self._preukazy(uzol) else (None,) * 4
                self.db.zmen("REPLACE INTO siet_listy (uzavierka, odtlacok, uzol, cislo, id, sol) "
                             "VALUES (%s,%s,%s,%s,%s,%s)", uzavierka, odtlacok, *udaje)
        return Vysledok("prijaty")

    def dokaz_konca(self, uzavierka: int, uzol: str):
        """Dôkaz, ktorým zápisom denník v uzávierke končil. Uzol, ktorý prišiel o disk, si ho overí."""
        riadky = self.db.riadky("SELECT * FROM siet_listy WHERE uzavierka=%s", uzavierka)
        r = next((r for r in riadky if r["uzol"] == uzol), None)
        return r and {"uzavierka": uzavierka, "list": [r["sol"], uzol, r["cislo"], r["id"]],
                      "dokaz": zapis.dokaz([x["odtlacok"] for x in riadky], r["odtlacok"])}

    # --- kľúče centrály a preukazy ---

    def _poverenia(self) -> list:
        return [json.loads(r["poverenie"]) for r in self.db.riadky("SELECT poverenie FROM siet_poverenia")]

    def centrala(self, uzavierka=None):
        """Kód uzla centrály pri uzávierke, predvolene pri poslednej."""
        n = self.posledna()["cislo"] if uzavierka is None else uzavierka
        p = pr.pracovny(self._poverenia(), n)
        return p and p["uzol"]

    def pridaj_poverenie(self, p) -> Vysledok:
        try:
            pr.over_poverenie(p, self.hlavny)
        except ChybaSiete as e:
            return Vysledok("odmietnuty", e.dovod)
        with self.db.transakcia():
            r = self.db.jeden("SELECT poverenie FROM siet_poverenia WHERE seria=%s", p["seria"])
            if r:
                return (Vysledok("znamy") if json.loads(r["poverenie"]) == p
                        else Vysledok("odmietnuty", "seria"))
            self.db.zmen("INSERT INTO siet_poverenia (seria, poverenie) VALUES (%s,%s)", p["seria"], _json(p))
            for r in self.db.riadky("SELECT DISTINCT uzol FROM siet_preukazy"):
                self._prever(r["uzol"])
        return Vysledok("prijaty")

    def _preukazy(self, uzol) -> list:
        return self.db.riadky("SELECT * FROM siet_preukazy WHERE uzol=%s ORDER BY seria", uzol)

    def _zrusenia(self, uzol) -> list:
        return self.db.riadky("SELECT seria, od_uzavierky, pokyn FROM siet_zrusenia WHERE uzol=%s "
                              "ORDER BY seria", uzol)

    def preukaz(self, uzol: str, uzavierka=None):
        """Preukaz, ktorý platil pri uzávierke (predvolene pri poslednej), alebo None."""
        u = self.posledna() if uzavierka is None else self._uzavierka(uzavierka)
        n = u["cislo"] if u else uzavierka
        riadky = {r["seria"]: r for r in self._preukazy(uzol)}
        p = pr.platny([json.loads(r["preukaz"]) for r in riadky.values()], self._zrusenia(uzol), n,
                      u and u["den"], bool(u) and u["vydal"] == "rada")
        if p and riadky[p["seria"]]["vydal"] == "centrala":
            pracovny = pr.vydavatel(self._poverenia(), p["od_uzavierky"], n)
            if pracovny is None or not any(x["kid"] == zapis.kid(pracovny) for x in p["vydavatel"]):
                return None
        return p

    def uzly(self) -> dict:
        """Uzly s preukazom platným pri poslednej uzávierke."""
        zoznam = self.db.riadky("SELECT DISTINCT uzol FROM siet_preukazy ORDER BY uzol")
        return {r["uzol"]: p for r in zoznam if (p := self.preukaz(r["uzol"]))}

    def pridaj_preukaz(self, p) -> Vysledok:
        try:
            pr.skontroluj(p)
            self.kontrola({"prezyvka": p["prezyvka"]})
        except ChybaSiete as e:
            return Vysledok("odmietnuty", e.dovod if e.dovod == "udaje" else "tvar")
        uzol, seria, znacka = p["uzol"], p["seria"], pr.znacka(p["uzol"], p["obnovovaci"])
        with self.db.transakcia():
            if self.db.jeden("SELECT znacka FROM siet_znacky WHERE znacka=%s", znacka):
                return Vysledok("odmietnuty", "odisiel")
            zname = {r["seria"]: r for r in self._preukazy(uzol)}
            stary = zname.get(seria)
            if stary and stary["id"] == pr.id_preukazu(p):
                return Vysledok("znamy")
            if seria > 1 and seria - 1 not in zname:
                return Vysledok("odlozeny", "seria")
            try:
                if seria > 1:
                    pr.nadvazuje(json.loads(zname[seria - 1]["preukaz"]), p)
            except ChybaSiete as e:
                return Vysledok("odmietnuty", e.dovod)
            vydal, chyba = self._kto_vydal(p)
            if chyba:
                return chyba
            # Rovnakú sériu smie nahradiť len centrála, a len to, čo počas jej ticha vydala rada.
            if stary and (stary["vydal"], vydal, stary["znacka"]) != ("rada", "centrala", znacka):
                return Vysledok("odmietnuty", "seria")
            self.db.zmen("DELETE FROM siet_preukazy WHERE uzol=%s AND seria>=%s", uzol, seria)
            self.db.zmen(
                "INSERT INTO siet_preukazy (uzol, seria, id, od_uzavierky, vydal, kid, znacka, preukaz) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", uzol, seria, pr.id_preukazu(p), p["od_uzavierky"],
                vydal, zapis.kid(p["podpisovy"]), znacka, _json(p))
            self._prever(uzol)
        return Vysledok("prijaty")

    def _kto_vydal(self, p):
        """(vydavateľ, None), alebo (None, prečo sa preukaz neprijal)."""
        od, poverenia = p["od_uzavierky"], self._poverenia()
        if not poverenia:
            return None, Vysledok("odlozeny", "centrala")
        pracovny = pr.vydavatel(poverenia, od, od)
        if pracovny and pr.podpisal(p, pracovny):
            return "centrala", None
        u = self._uzavierka(od - 1)     # rada, ktorá preukaz vydala, je v uzávierke pred ním
        if u is None:
            return None, Vysledok("odlozeny" if od - 1 > self.posledna()["cislo"] else "odmietnuty", "podpis")
        rada_smie = (u["vydal"] == "rada" and not p["hlas"] and not p["rada"]
                     and (p["seria"] > 1 or self._ticho_dni(u) >= TICHO_PRE_NOVY_UZOL_DNI))
        if rada_smie and pr.podpisala_vacsina(p, json.loads(u["telo"])["rada"]):
            return "rada", None
        return None, Vysledok("odmietnuty", "podpis")

    def _ticho_dni(self, u) -> int:
        r = self.db.jeden("SELECT den FROM siet_uzavierky WHERE vydal='centrala' AND cislo<%s "
                          "ORDER BY cislo DESC", u["cislo"])
        return (date.fromisoformat(u["den"]) - date.fromisoformat(r["den"])).days if r else 0

    def pridaj_zrusenie(self, pokyn) -> Vysledok:
        try:
            pr.skontroluj_pokyn(pokyn)
        except ChybaSiete:
            return Vysledok("odmietnuty", "tvar")
        if pokyn["pokyn"] != "zrusenie":
            return Vysledok("odmietnuty", "tvar")
        uzol, seria, od = pokyn["uzol"], pokyn["seria"], pokyn["od_uzavierky"]
        with self.db.transakcia():
            preukazy = self._preukazy(uzol)
            if not preukazy:
                return Vysledok("odlozeny", "preukaz")
            kluc = (json.loads(preukazy[0]["preukaz"])["obnovovaci"] if pokyn["podpisal"] == "obnovovaci"
                    else pr.vydavatel(self._poverenia(), od, self.posledna()["cislo"]))
            if kluc is None or not pr.over_pokyn(pokyn, kluc):
                return Vysledok("odmietnuty", "podpis")
            if any(z["seria"] == seria and z["od_uzavierky"] <= od for z in self._zrusenia(uzol)):
                return Vysledok("znamy")
            self.db.zmen("REPLACE INTO siet_zrusenia (uzol, seria, od_uzavierky, pokyn) VALUES (%s,%s,%s,%s)",
                         uzol, seria, od, _json(pokyn))
            self._prever(uzol)
        return Vysledok("prijaty")

    def _prever(self, uzol):
        """Po zmene kľúčov: čo bolo podpísané kľúčom, ktorý pri svojej uzávierke neplatil, zmizne a čo naň
        nadväzovalo, čaká. Výsledok je preto rovnaký, aj keď preukaz prišiel až po zápisoch."""
        platne, zle = {}, []
        for r in self.db.riadky("SELECT id, cislo, uzavierka, kid, seria FROM siet_zapisy "
                                "WHERE uzol=%s AND stav='platny' ORDER BY cislo", uzol):
            n = r["uzavierka"]
            if n not in platne:
                platne[n] = self.preukaz(uzol, n)
            p = platne[n]
            if p is None or zapis.kid(p["podpisovy"]) != r["kid"]:
                zle.append(r)
            elif p["seria"] != r["seria"]:
                self.db.zmen("UPDATE siet_zapisy SET seria=%s WHERE id=%s", p["seria"], r["id"])
        if zle:
            self._zmaz_zapisy([r["id"] for r in zle])
            self.db.zmen("UPDATE siet_zapisy SET stav='caka' WHERE uzol=%s AND cislo>%s",
                         uzol, zle[0]["cislo"])
            for n in {r["uzavierka"] for r in zle}:
                self._limity(uzol, n)
        self._zarad(self._cakajuce(uzol))

    # --- prijatie zápisu ---

    def _zapis(self, id):
        return self.db.jeden("SELECT * FROM siet_zapisy WHERE id=%s", id)

    def vloz(self, h, telo=None) -> Vysledok:
        """Zápis od kohokoľvek, v akomkoľvek poradí a aj opakovane. Telo smie prísť neskôr."""
        try:
            zapis.skontroluj_hlavicku(h)
        except proto.ChybaProtokolu:
            return Vysledok("odmietnuty", "tvar")
        id, dovod = zapis.id_zapisu(h), ""
        with self.db.transakcia():
            novy = self._zapis(id) is None
            if novy and (chyba := self._nova_hlavicka(id, h)):
                return chyba
            if telo is not None:
                dovod = self._nove_telo(id, h, telo)
            dovody = self._zarad([id])
            r = self._zapis(id)
        if r is None:
            return Vysledok("odmietnuty", dovody.get(id, "limit"))
        stav = "caka" if r["stav"] == "caka" else "prijaty" if novy else "znamy"
        if r["telo_stav"] in ("zmazane", "nad_limit", "uplynute"):
            dovod = r["telo_stav"]
        return Vysledok(stav, dovod or dovody.get(id, ""), r["telo_stav"])

    def _odisiel(self, uzol) -> bool:
        return bool(self.db.jeden("SELECT p.uzol FROM siet_preukazy p JOIN siet_znacky z ON z.znacka=p.znacka "
                                  "WHERE p.uzol=%s", uzol))

    def _nova_hlavicka(self, id, h):
        if self._odisiel(h["uzol"]):
            return Vysledok("odmietnuty", "odisiel")
        r = self.db.jeden("SELECT preukaz FROM siet_preukazy WHERE uzol=%s AND kid=%s", h["uzol"], h["kid"])
        if r is None:
            return Vysledok("odlozeny", "kluc" if self._preukazy(h["uzol"]) else "preukaz")
        if not zapis.over_zapis(h, json.loads(r["preukaz"])["podpisovy"]):
            return Vysledok("odmietnuty", "podpis")
        caka = self.db.jeden("SELECT COUNT(*) AS n FROM siet_zapisy WHERE uzol=%s AND stav='caka'", h["uzol"])
        if caka["n"] >= MAX_CAKAJUCICH:
            return Vysledok("odlozeny", "plno")
        self.db.zmen("INSERT INTO siet_zapisy (id, uzol, cislo, predosly, uzavierka, druh, kid, telo_bajtov, "
                     "hlavicka) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", id, h["uzol"], h["cislo"], h["predosly"],
                     h["uzavierka"][0], h["druh"], h["kid"], h["telo_bajtov"], _json(h))
        return None

    def _cakajuce(self, uzol=None) -> list:
        podmienka, args = (" AND uzol=%s", (uzol,)) if uzol else ("", ())
        return [r["id"] for r in self.db.riadky(
            f"SELECT id FROM siet_zapisy WHERE stav='caka'{podmienka} ORDER BY uzol, cislo, id", *args)]

    def _zarad(self, ids) -> dict:
        """Posúdi čakajúce zápisy a po každom prijatom aj tie, ktoré čakali naň. Vráti dôvody."""
        fronta, dovody = deque(ids), {}
        while fronta:
            r = self._zapis(fronta.popleft())
            if r is None or r["stav"] == "platny":
                continue
            seria, dovod = self._posud(r)
            if dovod in ("predosly", "uzavierka"):
                dovody[r["id"]] = dovod
            elif dovod:
                dovody[r["id"]] = dovod
                self._zmaz_zapisy([r["id"]])
            else:
                dovody.pop(r["id"], None)
                self._prijmi({**r, "seria": seria})
                fronta.extend(d["id"] for d in self.db.riadky(
                    "SELECT id FROM siet_zapisy WHERE predosly=%s AND stav='caka'", r["id"]))
        return dovody

    def _posud(self, r):
        """(séria preukazu, prečo zápis ešte alebo vôbec neplatí)."""
        uzol, cislo, n = r["uzol"], r["cislo"], r["uzavierka"]
        if n > self.posledna()["cislo"]:
            return 0, "uzavierka"
        p = self.preukaz(uzol, n)
        if p is None or zapis.kid(p["podpisovy"]) != r["kid"]:
            return 0, "kluc"
        platne = "FROM siet_zapisy WHERE uzol=%s AND stav='platny' AND"
        if self.db.jeden(f"SELECT id {platne} cislo<=%s AND seria>%s AND kid<>%s",
                         uzol, cislo, p["seria"], r["kid"]):
            return 0, "kluc"        # denník tu už pokračuje novším kľúčom
        if self._uplynul(r) and self.db.jeden(f"SELECT id {platne} cislo>%s", uzol, cislo):
            return 0, "uplynuty"
        if self.db.jeden(f"SELECT COUNT(*) AS n {platne} cislo=%s", uzol, cislo)["n"] >= MAX_VARIANT:
            return 0, "rozdvojeny"
        return p["seria"], self._nadvazuje(r)

    def _nadvazuje(self, r) -> str:
        if r["cislo"] == 1:
            return ""
        pred = self.db.jeden("SELECT uzol, cislo, uzavierka FROM siet_zapisy WHERE id=%s AND stav='platny'",
                             r["predosly"])
        if pred is None:
            return "" if self._smie_chybat(r) else "predosly"
        sedi = (pred["uzol"], pred["cislo"]) == (r["uzol"], r["cislo"] - 1)
        return "" if sedi and pred["uzavierka"] <= r["uzavierka"] else "retaz"

    def _smie_chybat(self, r) -> bool:
        """Predošlý zápis mohol uplynúť, preto ho už nemusí mať nikto. Stane sa to, len keď je posledný
        zápis pred medzerou starší než najkratšia lehota."""
        nizsi = self.db.jeden("SELECT cislo, uzavierka FROM siet_zapisy WHERE uzol=%s AND stav='platny' "
                              "AND cislo<%s ORDER BY cislo DESC", r["uzol"], r["cislo"])
        if nizsi and nizsi["cislo"] == r["cislo"] - 1:
            return False
        od = nizsi["uzavierka"] if nizsi else self._preukazy(r["uzol"])[0]["od_uzavierky"]
        return od <= self._hranica_mesiace(min(m for m in self.lehoty["druhy"].values() if m))

    def _prijmi(self, r):
        """Zápis platí. Nahradí to, čo na jeho mieste vzniklo starším, už vymeneným kľúčom."""
        uzol, cislo, n = r["uzol"], r["cislo"], r["uzavierka"]
        self.db.zmen("UPDATE siet_zapisy SET stav='platny', seria=%s WHERE id=%s", r["seria"], r["id"])
        stare = self.db.riadky("SELECT id, uzavierka FROM siet_zapisy WHERE uzol=%s AND stav='platny' "
                               "AND cislo>=%s AND seria<%s AND kid<>%s", uzol, cislo, r["seria"], r["kid"])
        self._zmaz_zapisy([s["id"] for s in stare])
        if self._je_vymazany(r):
            self._zmaz_telo(r["id"], "zmazane")
        elif self._uplynul(r):
            self._zmaz_telo(r["id"], "uplynute")
        for m in {n} | {s["uzavierka"] for s in stare}:
            self._limity(uzol, m)
        # Uplynutú hlavičku držal len koniec denníka. Ten je teraz ďalej.
        nizsie = self.db.riadky("SELECT id, druh, uzavierka FROM siet_zapisy WHERE uzol=%s AND cislo<%s AND "
                                "stav='platny' AND telo_stav IN ('uplynute','zmazane','nad_limit')", uzol, cislo)
        if self._zapis(r["id"]):
            self._zmaz_zapisy([s["id"] for s in nizsie if self._uplynul(s)])
        self._ucinok(r["id"])

    def _limity(self, uzol, n):
        """Prepočíta celé obdobie medzi uzávierkami podľa čísel zápisov a veľkostí z hlavičiek, preto
        nezáleží na poradí doručenia. Výmaz prejde aj nad limit, na ten má každý právo vždy."""
        if uzol == self.centrala(n):
            return
        zapisov, bajtov = LIMITY[self.uroven(uzol, n)]
        spolu, nadbytok = 0, []
        riadky = self.db.riadky("SELECT id, druh, telo_stav, telo_bajtov FROM siet_zapisy WHERE uzol=%s "
                                "AND uzavierka=%s AND stav='platny' ORDER BY cislo, id", uzol, n)
        for i, r in enumerate(riadky, start=1):
            spolu += r["telo_bajtov"]
            nad = (i > zapisov or spolu > bajtov) and r["druh"] != "vymaz"
            if i > NASOBOK_HLAVICIEK * zapisov:
                nadbytok.append(r["id"])
            elif nad and r["telo_stav"] in ("mam", "chyba", "odmietnute"):
                self._zmaz_telo(r["id"], "nad_limit")
            elif not nad and r["telo_stav"] == "nad_limit":
                self._stav_tela(r["id"], "chyba")
        self._zmaz_zapisy(nadbytok)

    # --- telá ---

    def _stav_tela(self, id, stav):
        self.db.zmen("UPDATE siet_zapisy SET telo_stav=%s WHERE id=%s", stav, id)

    def _uplynul(self, r) -> bool:
        mesiace = self.lehoty["druhy"].get(r["druh"])       # neznámy druh novšej verzie neuplynie
        return mesiace is not None and r["uzavierka"] <= self._hranica_mesiace(mesiace)

    def _smie_vymazat(self, kto, uzavierka, ciel) -> bool:
        return ciel["druh"] != "vymaz" and kto in (ciel["uzol"], self.centrala(uzavierka))

    def _je_vymazany(self, r) -> bool:
        return any(self._smie_vymazat(v["uzol"], v["uzavierka"], r) for v in self.db.riadky(
            "SELECT z.uzol, z.uzavierka FROM siet_odkazy o JOIN siet_zapisy z ON z.id=o.id "
            "WHERE o.druh='vymaz' AND o.hodnota=%s AND z.stav='platny'", r["id"]))

    def _nove_telo(self, id, h, telo) -> str:
        """Uloží telo, alebo vráti dôvod, prečo nie. Chybné telo hlavičku nezruší, reťaz musí pokračovať."""
        r = self._zapis(id)
        if r["telo_stav"] not in ("chyba", "odmietnute", "zmazane"):
            return ""
        if not zapis.telo_patri(h, telo):
            return "telo_nesedi"
        if r["telo_stav"] == "zmazane" or self._je_vymazany(r):
            self._zmaz_telo(id, "zmazane")
            self._zapis_miesto_v_teme(id, h, telo)
            return "zmazane"
        if self._uplynul(r):
            self._zmaz_telo(id, "uplynute")
            return "uplynute"
        try:
            if zapis.znama(h):
                zapis.skontroluj_telo(h["druh"], telo)
            self.kontrola(telo)
        except (proto.ChybaProtokolu, ChybaSiete) as e:
            self._stav_tela(id, "odmietnute")
            return "udaje" if isinstance(e, ChybaSiete) else "telo_tvar"
        if zapis.znama(h) and (dovod := self._vnorene(id, h["druh"], telo)):
            return dovod
        spomenute = zapis.spomenute(telo) - {h["uzol"]}
        if not all(self._preukazy(u) for u in spomenute):
            return "neznamy_uzol"
        if self._zapis(id) is None:     # vnorený preukaz medzitým zneplatnil autora
            return "kluc"
        self.db.zmen("INSERT INTO siet_tela (id, uzol, telo) VALUES (%s,%s,%s)", id, h["uzol"], _json(telo))
        self._zapis_odkazy(id, h, {*(("uzol", u) for u in spomenute), *self._odkazy(id, h, telo)})
        self._stav_tela(id, "mam")
        self._ucinok(id)
        return ""

    def _zapis_odkazy(self, id, h, odkazy):
        for druh, hodnota in odkazy:
            self.db.zmen("REPLACE INTO siet_odkazy (id, druh, hodnota, uzol) VALUES (%s,%s,%s,%s)",
                         id, druh, hodnota, h["uzol"])

    def _zapis_miesto_v_teme(self, id, h, telo):
        """Zo zmazanej správy ostane len jej miesto v téme, rovnako, či výmaz prišiel pred ňou alebo po nej."""
        try:
            if zapis.znama(h) and h["druh"] == "sprava":
                zapis.skontroluj_telo("sprava", telo)
                self._zapis_odkazy(id, h, self._odkazy(id, h, telo))
        except proto.ChybaProtokolu:
            pass    # telo v zlom tvare miesto v téme nemá

    def _vnorene(self, id, druh, telo) -> str:
        """Preukaz a zrušenie si nesú vlastný podpis, platia preto samy, nech ich priniesol ktokoľvek."""
        if druh == "preukaz":
            v = self.pridaj_preukaz(telo["preukaz"])
        elif druh == "zrusenie":
            v = self.pridaj_zrusenie(telo["pokyn"])
        else:
            return ""
        if v.dovod == "odisiel":
            self._zmaz_telo(id, "zmazane")
            return "zmazane"
        if v.stav == "odmietnuty":
            self._stav_tela(id, "odmietnute")
        return "" if v.stav in ("prijaty", "znamy") else v.dovod

    @staticmethod
    def _odkazy(id, h, telo):
        if not zapis.znama(h):
            return
        if h["druh"] == "sprava":
            yield "tema", telo["tema"] or id
            if telo["odpoved_na"]:
                yield "odpoved", telo["odpoved_na"]
        elif h["druh"] == "vymaz":
            yield "vymaz", telo["zapis"]
        elif h["druh"] in ("riesenie", "vydanie"):
            yield "balik", telo["odtlacok"]

    def _ucinok(self, id):
        """Platný výmaz s telom zmaže svoj cieľ. Keď cieľ ešte neprišiel, vybaví to _je_vymazany."""
        for v in self.db.riadky(
                "SELECT z.uzol, z.uzavierka, o.hodnota FROM siet_odkazy o JOIN siet_zapisy z ON z.id=o.id "
                "WHERE o.id=%s AND o.druh='vymaz' AND z.stav='platny'", id):
            ciel = self._zapis(v["hodnota"])
            if ciel and self._smie_vymazat(v["uzol"], v["uzavierka"], ciel):
                self._zmaz_telo(ciel["id"], "zmazane")

    # --- mazanie ---

    def _baliky(self, stlpec, hodnota) -> list:
        return [r["hodnota"] for r in self.db.riadky(
            f"SELECT hodnota FROM siet_odkazy WHERE druh='balik' AND {stlpec}=%s", hodnota)]

    def _zmaz_siroty(self, baliky):
        """Balík, na ktorý už nič neukazuje. Čo je vo vydaní, ostáva."""
        for b in baliky:
            if not self.db.jeden("SELECT id FROM siet_odkazy WHERE druh='balik' AND hodnota=%s", b):
                self.db.zmen("DELETE FROM siet_baliky WHERE odtlacok=%s", b)

    def _zmaz_telo(self, id, stav):
        baliky = self._baliky("id", id)
        self.db.zmen("DELETE FROM siet_tela WHERE id=%s", id)
        self.db.zmen("DELETE FROM siet_odkazy WHERE id=%s"
                     + (" AND druh NOT IN ('tema','odpoved')" if stav == "zmazane" else ""), id)
        self._stav_tela(id, stav)
        self._zmaz_siroty(baliky)

    def _zmaz_zapisy(self, ids):
        for id in ids:
            baliky = self._baliky("id", id)
            ciele = self.db.riadky("SELECT hodnota FROM siet_odkazy WHERE id=%s AND druh='vymaz'", id)
            for tabulka in ("siet_tela", "siet_odkazy", "siet_zapisy"):
                self.db.zmen(f"DELETE FROM {tabulka} WHERE id=%s", id)
            self._zmaz_siroty(baliky)
            for c in ciele:     # výmaz ukradnutým kľúčom prestal platiť, text smie prísť znova
                r = self._zapis(c["hodnota"])
                if r and r["telo_stav"] == "zmazane" and not self._je_vymazany(r):
                    self._stav_tela(r["id"], "chyba")

    def _zmaz_uzol(self, uzol, aj_baliky=True):
        """Jeden prechod: všetko podľa stĺpca `uzol` a cudzie telá, ktoré uzol spomínajú. Z listov
        uzávierok ostane odtlačok, aby sa koreň dal spočítať ďalej."""
        baliky = self._baliky("uzol", uzol) if aj_baliky else []
        for r in self.db.riadky("SELECT id FROM siet_odkazy WHERE druh='uzol' AND hodnota=%s", uzol):
            self._zmaz_telo(r["id"], "zmazane")
        for tabulka in TABULKY_UZLA:
            self.db.zmen(f"DELETE FROM {tabulka} WHERE uzol=%s", uzol)
        self.db.zmen("DELETE FROM siet_potvrdenky WHERE predmet=%s", uzol)
        self.db.zmen("UPDATE siet_listy SET uzol=NULL, cislo=NULL, id=NULL, sol=NULL WHERE uzol=%s", uzol)
        self._zmaz_siroty(baliky)

    def _zapis_znacku(self, znacka, uzavierka, pokyn):
        if not self.db.jeden("SELECT znacka FROM siet_znacky WHERE znacka=%s", znacka):
            self.db.zmen("INSERT INTO siet_znacky (znacka, uzavierka, pokyn) VALUES (%s,%s,%s)",
                         znacka, uzavierka, pokyn and _json(pokyn))
        elif pokyn:                                             # značku priniesla uzávierka rady, doklad až teraz
            self.db.zmen("UPDATE siet_znacky SET pokyn=%s WHERE znacka=%s", _json(pokyn), znacka)

    def prijmi_odchod(self, pokyn) -> Vysledok:
        """Pokyn obnovovacím kľúčom uzla, alebo na žiadosť majiteľa centrálou. Mazanie sa nedá vrátiť,
        preto pri centrále platí len jej súčasný pracovný kľúč."""
        try:
            pr.skontroluj_pokyn(pokyn)
        except ChybaSiete:
            return Vysledok("odmietnuty", "tvar")
        if pokyn["pokyn"] != "odchod":
            return Vysledok("odmietnuty", "tvar")
        znacka, posledna = pokyn["znacka"], self.posledna()["cislo"]
        with self.db.transakcia():
            r = self.db.jeden("SELECT uzol, preukaz FROM siet_preukazy WHERE znacka=%s", znacka)
            if r is None and self.db.jeden("SELECT znacka FROM siet_znacky WHERE znacka=%s", znacka):
                return Vysledok("znamy")
            if pokyn["podpisal"] == "obnovovaci":
                if r is None:
                    return Vysledok("odlozeny", "preukaz")
                kluc = json.loads(r["preukaz"])["obnovovaci"]
            else:
                poverenie = pr.pracovny(self._poverenia(), posledna)
                kluc = poverenie and poverenie["pracovny"]
            if not kluc or not pr.over_pokyn(pokyn, kluc):
                return Vysledok("odmietnuty", "podpis")
            if r and r["uzol"] == self.centrala():
                return Vysledok("odmietnuty", "centrala")   # s ňou by zmizli preukazy všetkých
            if r:
                self._zmaz_uzol(r["uzol"])
            self._zapis_znacku(znacka, min(pokyn["uzavierka"], posledna), pokyn)
        return Vysledok("prijaty")

    # --- lehoty ---

    def _uprac(self):
        """Po každej uzávierke zmaže, čomu uplynula lehota. Na každom uzle vyjde to isté."""
        den = self.posledna()["den"]
        for druh, mesiace in self.lehoty["druhy"].items():
            if mesiace is not None:
                self._zmaz_uplynute(druh, self._hranica_mesiace(mesiace))
        for uzol, posledna in self._cinnost().items():
            if posledna <= self._hranica_necinnosti(self.lehoty["necinnost_dni_po_upozorneni"]):
                self._zapis_znacku(self._preukazy(uzol)[0]["znacka"], self.posledna()["cislo"], None)
                self._zmaz_uzol(uzol, aj_baliky=False)      # riešenie ostane, len bez autora
        self.db.zmen("DELETE FROM siet_listy WHERE uzavierka<=%s",
                     self._hranica(_minus_dni(den, self.lehoty["listy_uzavierok_dni"])))
        self.db.zmen("UPDATE siet_znacky SET pokyn=NULL WHERE uzavierka<=%s",
                     self._hranica(_minus_dni(den, self.lehoty["doklad_odchodu_dni"])))
        self._zmaz_zapisy([r["id"] for r in self.db.riadky(
            "SELECT id FROM siet_zapisy WHERE stav='caka' AND uzavierka<=%s",
            self._hranica(_minus_dni(den, self.lehoty["cakajuce_dni"])))])

    def _zmaz_uplynute(self, druh, hranica):
        """Posledná hlavička denníka ostane aj po lehote, inak by uzol nevedel, akým číslom pokračovať."""
        for r in self.db.riadky(
                "SELECT z.id, z.cislo, (SELECT MAX(m.cislo) FROM siet_zapisy m WHERE m.uzol=z.uzol AND "
                "m.stav='platny') AS koniec FROM siet_zapisy z WHERE z.druh=%s AND z.uzavierka<=%s "
                "AND z.stav='platny'", druh, hranica):
            if r["cislo"] < r["koniec"]:
                self._zmaz_zapisy([r["id"]])
            else:
                self._zmaz_telo(r["id"], "uplynute")

    def _cinnost(self) -> dict:
        """Uzávierka posledného zápisu každého uzla okrem centrály, bez zápisov prvého preukazu."""
        cinnost = {r["uzol"]: r["n"] for r in self.db.riadky(
            "SELECT uzol, MIN(od_uzavierky) AS n FROM siet_preukazy GROUP BY uzol")}
        cinnost.update({r["uzol"]: r["n"] for r in self.db.riadky(
            "SELECT uzol, MAX(uzavierka) AS n FROM siet_zapisy WHERE stav='platny' GROUP BY uzol")})
        cinnost.pop(self.centrala(), None)
        return cinnost

    def _hranica_necinnosti(self, dni) -> int:
        den = self.posledna()["den"]
        if den is None:
            return -1
        return self._hranica(pr.posun_mesiace(_minus_dni(den, dni), -self.lehoty["necinnost_mesiacov"]))

    def upozornit_na_necinnost(self, uzol) -> bool:
        """Majiteľ má dostať upozornenie, že sa uzol čoskoro zmaže."""
        return self._cinnost().get(uzol, 1 << 62) <= self._hranica_necinnosti(0)

    # --- čítanie ---

    def _koniec(self, uzol):
        return self.db.jeden("SELECT * FROM siet_zapisy WHERE uzol=%s AND stav='platny' "
                             "ORDER BY cislo DESC, id", uzol)

    def dennik(self, uzol) -> list:
        """Platné zápisy uzla ako (hlavička, telo alebo None)."""
        return [(json.loads(r["hlavicka"]), r["telo"] and json.loads(r["telo"])) for r in self.db.riadky(
            "SELECT z.hlavicka, t.telo FROM siet_zapisy z LEFT JOIN siet_tela t ON t.id=z.id "
            "WHERE z.uzol=%s AND z.stav='platny' ORDER BY z.cislo, z.id", uzol)]

    def rozdvojenia(self, uzol) -> list:
        """Dôkazy o rozdvojení: dvojice podpísaných hlavičiek s rovnakým číslom. Prázdne = v poriadku."""
        cisla = self.db.riadky("SELECT cislo FROM siet_zapisy WHERE uzol=%s AND stav='platny' "
                               "GROUP BY cislo HAVING COUNT(*)>1 ORDER BY cislo", uzol)
        return [[json.loads(r["hlavicka"]) for r in self.db.riadky(
            "SELECT hlavicka FROM siet_zapisy WHERE uzol=%s AND cislo=%s AND stav='platny' ORDER BY id",
            uzol, c["cislo"])] for c in cisla]

    def tema(self, tema: str) -> list:
        """Celá téma v poradí. Položka má id, stav (mam, zmazane, chyba, …), uzol, cas, odpoved_na a text;
        správa, ktorú poznáme len z odpovede na ňu, má stav `neznama`."""
        spravy = {}
        for r in self.db.riadky(
                "SELECT z.id, z.uzol, z.uzavierka, z.telo_stav, z.hlavicka, t.telo, p.hodnota AS odpoved_na "
                "FROM siet_odkazy o JOIN siet_zapisy z ON z.id=o.id LEFT JOIN siet_tela t ON t.id=o.id "
                "LEFT JOIN siet_odkazy p ON p.id=o.id AND p.druh='odpoved' "
                "WHERE o.druh='tema' AND o.hodnota=%s AND z.stav='platny'", tema):
            cas = json.loads(r["hlavicka"])["cas"]
            spravy[r["id"]] = {
                "id": r["id"], "stav": r["telo_stav"], "uzol": r["uzol"], "cas": cas,
                "odpoved_na": r["odpoved_na"], "text": r["telo"] and json.loads(r["telo"])["text"],
                "po": r["odpoved_na"] or (tema if r["id"] != tema else None),
                "kluc": (r["uzavierka"], cas, r["id"])}
        for id in ({tema} | {s["po"] for s in spravy.values() if s["po"]} if spravy else set()) - set(spravy):
            z = self.db.jeden("SELECT * FROM siet_zapisy WHERE id=%s AND stav='platny'", id)
            if z is None or z["druh"] == "sprava" and z["telo_stav"] != "mam":
                spravy[id] = {"id": id, "stav": z["telo_stav"] if z else "neznama",
                              "uzol": z and z["uzol"], "cas": None, "odpoved_na": None, "text": None,
                              "po": tema if id != tema else None, "kluc": None}
        return [{k: v for k, v in s.items() if k not in ("po", "kluc")}
                for s in zorad_temu(list(spravy.values()))]

    # --- balíky ---

    def vloz_balik(self, obsah: bytes) -> Vysledok:
        odtlacok = hashlib.sha256(obsah).hexdigest()
        with self.db.transakcia():
            if self.balik(odtlacok) is not None:
                return Vysledok("znamy")
            if len(obsah) > zapis.MAX_BALIK or not self.db.jeden(
                    "SELECT id FROM siet_odkazy WHERE druh='balik' AND hodnota=%s", odtlacok):
                return Vysledok("odmietnuty", "balik")
            self.db.zmen("INSERT INTO siet_baliky (odtlacok, obsah) VALUES (%s,%s)", odtlacok, obsah)
        return Vysledok("prijaty")

    def balik(self, odtlacok):
        r = self.db.jeden("SELECT obsah FROM siet_baliky WHERE odtlacok=%s", odtlacok)
        return r and bytes(r["obsah"])

    def drzitelia(self, odtlacok) -> list:
        """Kto okrem centrály a oporných uzlov, ktoré majú všetko, drží balík alebo starý zápis."""
        posledna = self.posledna()["cislo"]
        return drzitelia(odtlacok, [u for u, p in self.uzly().items() if p["hlas"] and u != self.centrala()
                                    and self.uroven(u, posledna) != "oporny"])

    # --- tep a potvrdenky ---

    def _over_sietovu(self, nazov, sprava):
        p = self.preukaz(sprava["uzol"])
        if p is None:
            return Vysledok("odlozeny", "preukaz")
        return None if zapis.over_spravu(nazov, sprava, p["sietovy"]) else Vysledok("odmietnuty", "podpis")

    def vloz_tep(self, tep, teraz: datetime) -> Vysledok:
        """Drží sa len posledný. Poradie určuje uzávierka, pri rovnakej čas."""
        try:
            proto._skontroluj(zapis.TVAR_TEPU, tep, "tep")
        except proto.ChybaProtokolu:
            return Vysledok("odmietnuty", "tvar")
        uzol, poradie = tep["uzol"], (tep["uzavierka"][0], tep["cas"])
        with self.db.transakcia():
            if chyba := self._over_sietovu("tep", tep):
                return chyba
            if tep["cas"] > (teraz + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"):
                return Vysledok("odmietnuty", "hodiny")
            if uzol == self.centrala() and poradie[0] < self.posledna()["cislo"]:
                return Vysledok("odmietnuty", "stary_tep")
            r = self.db.jeden("SELECT tep, uzavierka, cas FROM siet_tepy WHERE uzol=%s", uzol)
            if r and json.loads(r["tep"]) == tep:
                return Vysledok("znamy")
            # Tep starým sieťovým kľúčom nesmie blokovať nový.
            if r and json.loads(r["tep"])["kid"] == tep["kid"] and (r["uzavierka"], r["cas"]) >= poradie:
                return Vysledok("odmietnuty", "stary_tep")
            self.db.zmen("REPLACE INTO siet_tepy (uzol, uzavierka, cas, tep) VALUES (%s,%s,%s,%s)",
                         uzol, *poradie, _json(tep))
        return Vysledok("prijaty")

    def tep(self, uzol):
        r = self.db.jeden("SELECT tep FROM siet_tepy WHERE uzol=%s", uzol)
        return r and json.loads(r["tep"])

    def vloz_potvrdenku(self, p) -> Vysledok:
        try:
            zapis.skontroluj_potvrdenku(p)
        except proto.ChybaProtokolu:
            return Vysledok("odmietnuty", "tvar")
        with self.db.transakcia():
            if chyba := self._over_sietovu("potvrdenka", p):
                return chyba
            if p["cislo"]:
                z = self._zapis(p["id"])
                if z is None or (z["uzol"], z["cislo"]) != (p["predmet"], p["cislo"]):
                    return Vysledok("odlozeny", "predosly")
            r = self.db.jeden("SELECT cislo FROM siet_potvrdenky WHERE uzol=%s AND predmet=%s",
                              p["uzol"], p["predmet"])
            if r and r["cislo"] >= p["cislo"]:
                return Vysledok("znamy")
            self.db.zmen("REPLACE INTO siet_potvrdenky (uzol, predmet, cislo, id, potvrdenka) "
                         "VALUES (%s,%s,%s,%s,%s)", p["uzol"], p["predmet"], p["cislo"], p["id"], _json(p))
        return Vysledok("prijaty")

    def potvrdili(self, predmet, autor, cislo=0) -> list:
        """Iné uzly s hlasom, ktoré majú denník aspoň po `cislo`, alebo balík."""
        return [r["uzol"] for r in self.db.riadky(
            "SELECT uzol FROM siet_potvrdenky WHERE predmet=%s AND cislo>=%s AND uzol<>%s ORDER BY uzol",
            predmet, cislo, autor) if (p := self.preukaz(r["uzol"])) and p["hlas"]]

    def ulozene_v_sieti(self, predmet, autor, cislo=0) -> bool:
        return len(self.potvrdili(predmet, autor, cislo)) >= KOPIE

    def mam_po(self, uzol):
        """(číslo, id), po ktoré máme denník aj s telami. To smie uzol potvrdiť. Text, ktorý sa neuložil,
        potvrdenky zastaví, kým ho autor nezmaže, a tak sa o ňom dozvie."""
        koniec = (0, None)
        for r in self.db.riadky("SELECT id, cislo, telo_stav FROM siet_zapisy WHERE uzol=%s AND stav='platny' "
                                "ORDER BY cislo, id", uzol):
            if r["telo_stav"] in ("chyba", "odmietnute", "nad_limit"):
                break
            koniec = (r["cislo"], r["id"])
        return koniec

    # --- výmena so susedom ---

    def _ids(self) -> dict:
        ids = {}
        for r in self.db.riadky("SELECT uzol, cislo, id FROM siet_zapisy WHERE stav='platny' "
                                "ORDER BY uzol, cislo, id"):
            ids.setdefault(r["uzol"], []).append((r["cislo"], r["id"]))
        return ids

    def _odtlacok_preukazov(self, uzol) -> str:
        return proto.odtlacok([[r["id"] for r in self._preukazy(uzol)],
                               [[z["seria"], z["od_uzavierky"]] for z in self._zrusenia(uzol)]])

    def suhrn(self) -> dict:
        """„Čo mám“. Keď sa zhoduje `odtlacok`, netreba porovnávať nič ďalšie."""
        u = self.posledna()
        s = {"uzavierka": [u["cislo"], u["id"]],
             "poverenia": proto.odtlacok(sorted(self._poverenia(), key=lambda p: p["seria"])),
             "preukazy": {r["uzol"]: self._odtlacok_preukazov(r["uzol"]) for r in self.db.riadky(
                 "SELECT DISTINCT uzol FROM siet_preukazy")},
             "odchody": proto.odtlacok([r["znacka"] for r in self.db.riadky(
                 "SELECT znacka FROM siet_znacky ORDER BY znacka")]),
             "denniky": {uzol: [ids[-1][0], proto.odtlacok([id for _, id in ids])]
                         for uzol, ids in self._ids().items()}}
        return {**s, "odtlacok": proto.odtlacok(s)}

    def chyba_druhemu(self, jeho: dict) -> dict:
        """Čo druhému podľa jeho súhrnu chýba, v poradí, v akom to má prijať: najprv odchody. Zo zápisov
        sú tu len id, druhý si vypýta tie, ktoré nepozná (`nezname`)."""
        if not zapis.TVAR_SUHRNU(jeho):
            raise ChybaSiete("tvar", "Súhrn od suseda nemá správny tvar. Výmena sa preskočí.")
        moj = self.suhrn()
        ponuka = {"odchody": [], "poverenia": [], "uzavierky": [], "preukazy": [], "zrusenia": [], "zapisy": []}
        if jeho["odtlacok"] == moj["odtlacok"]:
            return ponuka
        if jeho["odchody"] != moj["odchody"]:
            ponuka["odchody"] = [json.loads(r["pokyn"]) for r in self.db.riadky(
                "SELECT pokyn FROM siet_znacky WHERE pokyn IS NOT NULL ORDER BY znacka")]
        if jeho["poverenia"] != moj["poverenia"]:
            ponuka["poverenia"] = sorted(self._poverenia(), key=lambda p: p["seria"])
        ponuka["uzavierky"] = [json.loads(r["telo"]) for r in self.db.riadky(
            "SELECT telo FROM siet_uzavierky WHERE cislo>%s AND cislo<=%s ORDER BY cislo",
            jeho["uzavierka"][0], jeho["uzavierka"][0] + MAX_UZAVIEROK_NARAZ)]
        for uzol, odtlacok in moj["preukazy"].items():
            if jeho["preukazy"].get(uzol) != odtlacok:
                ponuka["preukazy"] += [json.loads(r["preukaz"]) for r in self._preukazy(uzol)]
                ponuka["zrusenia"] += [json.loads(r["pokyn"]) for r in self._zrusenia(uzol)]
        for uzol, ids in self._ids().items():
            ponuka["zapisy"] += self._chybaju_v_denniku(ids, jeho["denniky"].get(uzol), moj["denniky"][uzol])
        return ponuka

    @staticmethod
    def _chybaju_v_denniku(ids, jeho, moj) -> list:
        """Kto má kratší denník, dostane pokračovanie. Keď sa líši aj spoločná časť, dostane id všetkých;
        opačný rozdiel zistí druhá strana, keď bude mať aspoň toľko, čo my."""
        if jeho == moj or jeho and jeho[0] > moj[0]:
            return []
        spolocne = [id for cislo, id in ids if jeho and cislo <= jeho[0]]
        if jeho and proto.odtlacok(spolocne) == jeho[1]:
            return [id for cislo, id in ids if cislo > jeho[0]]
        return [id for _, id in ids]

    def nezname(self, ids) -> list:
        return [id for id in ids if zapis.ID(id) and self._zapis(id) is None]

    def daj(self, ids) -> list:
        """(hlavička, telo alebo None) pre známe platné zápisy, v poradí žiadosti."""
        vysledok = []
        for id in ids:
            r = self.db.jeden("SELECT z.hlavicka, t.telo FROM siet_zapisy z LEFT JOIN siet_tela t ON t.id=z.id "
                              "WHERE z.id=%s AND z.stav='platny'", id)
            if r:
                vysledok.append((json.loads(r["hlavicka"]), r["telo"] and json.loads(r["telo"])))
        return vysledok

    def chybajuce_tela(self, najviac=1000) -> list:
        """Zápisy, ku ktorým telo ešte neprišlo, od najnovších."""
        return [r["id"] for r in self.db.riadky(
            "SELECT id FROM siet_zapisy WHERE stav='platny' AND telo_stav='chyba' "
            "ORDER BY uzavierka DESC, id LIMIT %s", najviac)]

    # --- vlastný zápis ---

    def obnov_koniec(self, uzol, vyzva, odpovede, dokaz=None, zaklada_siet=False) -> int:
        """Zistí, kde vlastný denník končí, a až potom dovolí písať. Robí sa po každom spustení, lebo počítač
        obnovený zo zálohy o tom sám nevie. `odpovede` sú dvojice (potvrdenka s našou výzvou, hlavička nášho
        posledného zápisu, ktorý druhý uzol má), `dokaz` je z dokaz_konca hociktorého uzla."""
        posledna = self.posledna()
        if zaklada_siet:
            if posledna["cislo"] or self.centrala() != uzol:
                raise ChybaSiete("koniec", "Sieť môže založiť len centrála, kým nie je prvá uzávierka.")
            self._pise = uzol
            return 0
        if not posledna["cislo"]:
            raise ChybaSiete("koniec", "Uzol ešte nemá uzávierky. Najprv ich stiahnite od iných uzlov.")
        platne = {p["uzol"]: p["cislo"] for p, h in odpovede if self._odpoved_plati(uzol, vyzva, p, h)}
        inych = max(len(set(self.uzly()) - {uzol}), json.loads(posledna["telo"])["listov"] - 1)
        if len(platne) < min(KOPIE, inych):
            raise ChybaSiete("koniec", f"Kde váš denník končí, zatiaľ potvrdili {len(platne)} iné uzly, treba "
                             f"{min(KOPIE, inych)}. Zápis počká, kým sa ozvú.")
        cisla = [*platne.values(), self._koniec_z_dokazu(uzol, dokaz, posledna, max(platne.values(), default=0))]
        moj = self._koniec(uzol)
        if (moj["cislo"] if moj else 0) < max(cisla):
            raise ChybaSiete("koniec", f"Sieť má váš denník po číslo {max(cisla)}, tu chýba. Najprv ho stiahnite.")
        self._pise = uzol
        return max(cisla)

    def _odpoved_plati(self, uzol, vyzva, p, h) -> bool:
        """Číslo sa verí len s podpísanou hlavičkou, inak by jeden uzol vymysleným číslom písanie zastavil."""
        try:
            zapis.skontroluj_potvrdenku(p)
            if p["cislo"]:
                zapis.skontroluj_hlavicku(h)
        except proto.ChybaProtokolu:
            return False
        if (p["predmet"], p["vyzva"]) != (uzol, vyzva) or p["uzol"] == uzol or self._over_sietovu("potvrdenka", p):
            return False
        return p["cislo"] == 0 or (
            (h["uzol"], h["cislo"], zapis.id_zapisu(h)) == (uzol, p["cislo"], p["id"])
            and any(zapis.over_zapis(h, json.loads(r["preukaz"])["podpisovy"]) for r in self._preukazy(uzol)))

    def _koniec_z_dokazu(self, uzol, dokaz, posledna, potvrdene) -> int:
        """Číslo z poslednej uzávierky. Dôkaz netreba, len keď v nej denník ešte nemohol byť."""
        if dokaz is None:
            prvy = self.db.jeden("SELECT uzavierka FROM siet_zapisy WHERE uzol=%s AND cislo=1 "
                                 "AND stav='platny'", uzol)
            if potvrdene and not (prvy and prvy["uzavierka"] >= posledna["cislo"]):
                raise ChybaSiete("koniec", "Chýba dôkaz z poslednej uzávierky. Vyžiadajte ho od iného uzla.")
            return 0
        if not zapis.TVAR_DOKAZU_KONCA(dokaz):
            raise ChybaSiete("koniec", "Dôkaz nemá správny tvar. Vyžiadajte ho od iného uzla.")
        sol, kto, cislo, id = dokaz["list"]
        soli = {json.loads(r["preukaz"])["sol"] for r in self._preukazy(uzol)}
        if (dokaz["uzavierka"], kto) != (posledna["cislo"], uzol) or sol not in soli or not zapis.over_dokaz(
                json.loads(posledna["telo"])["koren"], zapis.list_stromu(sol, kto, cislo, id), dokaz["dokaz"]):
            raise ChybaSiete("koniec", "Dôkaz nepatrí k poslednej uzávierke. Vyžiadajte ho od iného uzla.")
        return cislo

    def priprav(self, uzol, druh, telo, cas) -> dict:
        """Hlavička ďalšieho vlastného zápisu na podpis. Všetko, čo by iný uzol odmietol, sa zistí tu, skôr
        než podpisovač číslo minie."""
        if self._pise != uzol:
            raise ChybaSiete("koniec", "Najprv treba zistiť, kde denník končí (obnov_koniec). Inak by sa rozdvojil.")
        p, posledna, koniec = self.preukaz(uzol), self.posledna(), self._koniec(uzol)
        if p is None:
            raise ChybaSiete("preukaz", "Preukaz tohto uzla neplatí. Požiadajte o nový.")
        try:
            zapis.skontroluj_telo(druh, telo)
        except proto.ChybaProtokolu as e:
            raise ChybaSiete("tvar", f"Zápis nemá správny tvar: {e}.") from None
        self.kontrola(telo)
        h = zapis.hlavicka(druh, telo, uzol=uzol, kid=zapis.kid(p["podpisovy"]),
                           cislo=koniec["cislo"] + 1 if koniec else 1, predosly=koniec and koniec["id"],
                           uzavierka=[posledna["cislo"], posledna["id"]], cas=cas)
        self._over_vlastny_limit(uzol, h)
        return h

    def _over_vlastny_limit(self, uzol, h):
        n = h["uzavierka"][0]
        r = self.db.jeden("SELECT COUNT(*) AS zapisov, SUM(telo_bajtov) AS bajtov FROM siet_zapisy "
                          "WHERE uzol=%s AND uzavierka=%s AND stav='platny'", uzol, n)
        zapisov, bajtov = LIMITY[self.uroven(uzol, n)]
        zapisov *= NASOBOK_HLAVICIEK if h["druh"] == "vymaz" else 1
        nad = r["zapisov"] >= zapisov or (h["druh"] != "vymaz"
                                          and int(r["bajtov"] or 0) + h["telo_bajtov"] > bajtov)
        if nad and uzol != self.centrala(n):
            raise ChybaSiete("limit", "Dnešný limit zápisov je vyčerpaný. Pošlite to po ďalšej uzávierke.")
