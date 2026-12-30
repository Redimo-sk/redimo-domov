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
  prejdi(k, tela, dnes)                   prechod na víťaznú reťaz uzávierok, zápisy ostanú
  tema(id)                                rozhovor v poradí aj s medzerami
  drzane, drzim(uzol)                     čo uzol drží, keď má sieť viac úsekov
  pridaj_suhrn, pridaj_zoznam             súhrny úsekov a z čoho sú spočítané
  vloz_cudzi, pridaj_vahu                 zápis z iného úseku o uzle z nášho a váha jeho autora
  pridaj_katalog, pridaj_polozku, hladaj  katalóg celej siete, hľadá sa v ňom len tu

Podpisy uzávierky overuje úloha uzávierok ešte pred `pridaj_uzavierku`. Kým má sieť jediný úsek, uzol drží všetko a do
tabuliek úsekov sa nič nezapíše.
"""

from __future__ import annotations

import hashlib
import heapq
import json
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from . import katalog as ka
from . import preukaz as pr
from . import useky as us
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
                "siet_tepy", "siet_potvrdenky", "siet_vahy", "siet_katalog", "siet_rada", "siet_skusenosti")

VSETKO = ((0, 0),)          # úsek, ktorý drží každý, kým je jediný
# Podľa ktorých polí tela sa zápis týka iného uzla. Taký zápis ide aj do jeho úseku.
TYKA_SA = {"hodnotenie": ("odtlacok",), "posudok": ("odtlacok",), "navrh": ("odtlacok",), "rozhodnutie": ("vec", "uzol"),
           "vymaz": ("zapis",), "sprava": ("tema", "odpoved_na")}
DRZI_SUHRNY = 14            # uzávierok, potom súhrny a zoznamy zmiznú; potrebné na výpočet ostanú
NAMIETOK = 32               # od rôznych členov proti jednému súhrnu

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
    "usek": "Patrí inému úseku siete, tento uzol ho nedrží.",
    "ciel": "Netýka sa žiadneho uzla, ktorý tu máme.",
    "suhrn": "Súhrn nepatrí k uzávierkam, ktoré máme, alebo ho nepodpísal výbor úseku.",
    "zoznam": "Zoznam nesedí so súhrnom úseku.",
    "dokaz": "Dôkaz váhy nesedí s konečným súhrnom.",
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


def TVAR_DOKAZU_KONCA(x) -> bool:
    """Dôkaz z uzávierky siete s jedným úsekom, alebo cez súhrn úseku."""
    return zapis.TVAR_DOKAZU_KONCA(x) or zapis._objekt(uzavierka=zapis.CISLO, list=zapis.STVORICA, dokaz=us.TVAR_DOKAZU)(x)


def _json(x) -> str:
    return proto.canonical(x).decode("utf-8")


def _minus_dni(den: str, dni: int) -> str:
    return (date.fromisoformat(den) - timedelta(days=dni)).isoformat()


# --- sklad -----------------------------------------------------------------------------------------------


class Sklad:
    """`db` je Ulozisko z kardea_kanal, `hlavny` verejný hlavný kľúč centrály z vydania. `uroven` vráti
    úroveň uzla pri uzávierke, musí závisieť len od nej. `uzol` je kód domácnosti, ktorej sklad je; podľa neho sa vie,
    ktorý úsek drží. `navyse` sú ďalšie (úsek, bity), ktoré si centrála alebo rada vzala na kontrolu."""

    def __init__(self, db, hlavny: str, *, uroven=lambda uzol, uzavierka: "novy", lehoty=None,
                 kontrola=zapis.skontroluj_udaje, uzol=None):
        self.db, self.hlavny, self.uroven, self.kontrola = db, hlavny, uroven, kontrola
        self.lehoty = lehoty or nacitaj_lehoty()
        self._pise = None   # uzol, ktorého koniec denníka je od spustenia overený
        self.uzol, self.navyse = uzol, ()
        self._delenie, self._drzane, self._predosle = (None, us.JEDEN), (None, VSETKO), (None, {})
        self._miesta, self._z_katalogu, self._zname, self._platny = {}, {}, {}, (None, ({}, []))
        self._zvoleni = (None, [])          # uzávierky, v ktorých si rada zvolila nástupcu centrály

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

    def _den_lehot(self):
        """Ku ktorému dňu sa maže, čo uplynulo. Vo veľkej sieti o uzávierku neskôr: súhrn, ktorý sa včera spočítal a dnes overuje,
        by inak po výmaze nevyšiel už nikomu. Ďalší výpočet uplynuté zápisy neráta, aj keď ešte ležia tu (`uplynie`)."""
        u = self.posledna()
        return self._uzavierka(u["cislo"] - 1)["den"] if u["cislo"] > 1 and self.deleny() else u["den"]

    def _hranica_mesiace(self, mesiace: int, den=None) -> int:
        den = den or self._den_lehot()
        return -1 if den is None else self._hranica(pr.posun_mesiace(den, -mesiace))

    def uplynie(self, den: str) -> tuple:
        """({druh: uzávierka}, uzávierka): zápisy druhu, ktoré sú z nej alebo staršie, ku dňu `den` uplynuli, a rovnako uzly,
        ktoré odvtedy nič nezapísali."""
        return ({druh: self._hranica_mesiace(m, den) for druh, m in self.lehoty["druhy"].items() if m is not None},
                self._hranica_necinnosti(self.lehoty["necinnost_dni_po_upozorneni"], den))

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
        predtym = self.drzane() if self.deleny() else None
        with self.db.transakcia():
            self.db.zmen("INSERT INTO siet_uzavierky (cislo, id, den, vydal, telo) VALUES (%s,%s,%s,%s,%s)",
                         cislo, id, telo["den"], telo["vydal"], _json(telo))
            for znacka in telo["odchody"]:
                self._odchod_z_uzavierky(znacka, telo)
            if self.deleny() or predtym is not None:
                self._prestav(predtym)
            elif self.db.jeden("SELECT id FROM siet_zoznamy"):      # staré tabuľky hodnotenia a zvyšky z väčšej siete
                self._uprac_cudzich()
            self._uprac()
            self._zarad(self._cakajuce())
        return Vysledok("prijaty")

    def _odchod_z_uzavierky(self, znacka, telo):
        """Uzávierka nesie značky natrvalo, preto ich má aj uzol, ktorý pokyn nestihol. Rada nemá právo
        zmazať domácnosť: jej uzávierka bez pokynu len zabráni, aby odídený uzol pridal niečo nové. Údaje zmaže
        až pokyn, keď príde."""
        # Značka autora, alebo id položky, ktorú centrála zmazala: v katalógu zmizne každému hneď touto uzávierkou.
        autori = [x["uzol"] for x in self.db.riadky("SELECT DISTINCT uzol FROM siet_katalog WHERE znacka=%s", znacka)]
        self._zmaz_polozky([r["id"] for r in self.db.riadky(
            "SELECT id FROM siet_katalog WHERE znacka=%s OR id=%s", znacka, znacka)])
        r = self.db.jeden("SELECT uzol FROM siet_preukazy WHERE znacka=%s", znacka)
        if r and r["uzol"] in self.centraly():
            return
        if telo["vydal"] != "rada":                 # skúsenosti domácnosti sa zo siete obnoviť nedajú
            for uzol in autori:
                self.db.zmen("DELETE FROM siet_skusenosti WHERE uzol=%s", uzol)
        if r and telo["vydal"] != "rada":
            self._zmaz_uzol(r["uzol"])
        self._zapis_znacku(znacka, telo["cislo"], None)

    def stvorice(self, kde=(0, 0)) -> list:
        """[sol, uzol, číslo, id] posledného zápisu každého denníka v úseku, z nich je koreň uzávierky alebo súhrnu."""
        vysledok = []
        for r in self.db.riadky("SELECT DISTINCT uzol FROM siet_zapisy WHERE stav='platny' ORDER BY uzol"):
            if self.v_useku(r["uzol"], (kde,)):
                koniec = self._koniec(r["uzol"])
                vysledok.append([self._sol(r["uzol"]), r["uzol"], koniec["cislo"], koniec["id"]])
        return vysledok

    def _sol(self, uzol) -> str:
        posledna, preukazy = self.posledna()["cislo"], [json.loads(p["preukaz"]) for p in self._preukazy(uzol)]
        return max(preukazy, key=lambda p: (p["od_uzavierky"] <= posledna, p["seria"]))["sol"]

    def stvorice_koncov(self, ids):
        """Štvorice stromu z id koncov denníkov, ako ich uvádza návrh rady, alebo None, kým niektorý z nich nemáme."""
        zapisy = [r for i in ids if (r := self._zapis(i)) and r["stav"] == "platny"]
        if len(zapisy) != len(ids) or len({r["uzol"] for r in zapisy}) != len(ids):
            return None
        return sorted(([self._sol(r["uzol"]), r["uzol"], r["cislo"], r["id"]] for r in zapisy), key=lambda s: s[1])

    # --- prechod na inú reťaz ---

    def prejdi(self, k: int, tela: list, dnes: str, *, po_prechode=None) -> bool:
        """Uzávierky po čísle `k` nahradí vetvou, ktorá podľa pravidiel vyhrala; jej podpisy sú už overené. Naraz, alebo vôbec.

        Zápisy ostanú všetky. Tie, ktoré sa odvolávajú na prehraté uzávierky, počkajú a zaradia sa podľa víťazných čísel, rovnako
        ako u toho, kto na víťaznej reťazi bol od začiatku. Prehraté uzávierky sa na mesiac odložia do `siet_rada`."""
        drzal = self.drzane() if self.deleny() else None
        try:
            with self.db.transakcia():
                self._odloz_uzavierky(k)
                for telo in tela:
                    if self.pridaj_uzavierku(telo, dnes).stav != "prijaty":
                        raise ChybaSiete("retaz", "Víťazná reťaz sa nedala uložiť, ostáva doterajšia.")
                self._prever_prechod(k)
                if drzal is not None or self.deleny():
                    self._prestav(drzal)
                if po_prechode:
                    po_prechode()  # odchod musí prežiť pád presne vtedy, keď ho prežije celá výmena vetvy
        except BaseException as e:
            self._zabudni_vypocty()             # databáza sa vrátila, výpočty z nej musia tiež
            if not isinstance(e, ChybaSiete):
                raise
            return False
        return True

    def _zabudni_vypocty(self):
        self._delenie, self._drzane, self._predosle = (None, us.JEDEN), (None, VSETKO), (None, {})
        self._miesta, self._z_katalogu, self._platny, self._zname = {}, {}, (None, ({}, [])), {}
        self._zvoleni = (None, [])

    def _odloz_uzavierky(self, k):
        for r in self.db.riadky("SELECT cislo, id, den, telo FROM siet_uzavierky WHERE cislo>%s", k):
            self.db.zmen("REPLACE INTO siet_rada (druh, kluc, den, udaj) VALUES ('odlozena',%s,%s,%s)",
                         f"{r['cislo']} {r['id']}", r["den"], r["telo"])
            self.db.zmen("DELETE FROM siet_zoznamy WHERE id=%s", r["id"])
        self.db.zmen("DELETE FROM siet_zoznamy WHERE id IN (SELECT id FROM siet_suhrny WHERE uzavierka>%s)", k)
        for tabulka in ("siet_listy", "siet_suhrny", "siet_vahy", "siet_katalogy"):
            self.db.zmen(f"DELETE FROM {tabulka} WHERE uzavierka>%s", k)
        self.db.zmen("DELETE FROM siet_uzavierky WHERE cislo>%s", k)
        # Značka s pokynom platí v každej reťazi, bez neho ju priniesla len prehratá uzávierka.
        self.db.zmen("DELETE FROM siet_znacky WHERE uzavierka>%s AND pokyn IS NULL", k)
        self.db.zmen("UPDATE siet_zapisy SET stav='caka' WHERE uzavierka>%s AND stav='platny'", k)
        self.db.zmen("UPDATE siet_zapisy SET zaradeny=0 WHERE zaradeny>%s", k)
        for r in self.db.riadky("SELECT kluc FROM siet_rada WHERE druh='vaha'"):
            if int(r["kluc"].split()[0]) > k:
                self.db.zmen("DELETE FROM siet_rada WHERE druh='vaha' AND kluc=%s", r["kluc"])
        self._zabudni_vypocty()

    def _prever_prechod(self, k):
        """Čo v prehratej vetve vydala rada alebo zvolený nástupca, vo víťaznej nemusí platiť. Tep, ktorý sa na ňu odvoláva, by
        bránil novému."""
        for r in self.db.riadky("SELECT uzol, seria, preukaz FROM siet_preukazy WHERE od_uzavierky>%s ORDER BY uzol, seria", k):
            if self._kto_vydal(json.loads(r["preukaz"]))[1]:
                self.db.zmen("DELETE FROM siet_preukazy WHERE uzol=%s AND seria>=%s", r["uzol"], r["seria"])
                self._prever(r["uzol"])
        for r in self.db.riadky("SELECT uzol, uzavierka, tep FROM siet_tepy WHERE uzavierka>%s", k):
            u = self._uzavierka(r["uzavierka"])
            if u is None or u["id"] != json.loads(r["tep"])["uzavierka"][1]:
                self.db.zmen("DELETE FROM siet_tepy WHERE uzol=%s", r["uzol"])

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
        if us.delenie(json.loads((self._uzavierka(uzavierka) or {"telo": "{}"})["telo"]))["bity"]:
            d = self._dokaz_uzla(uzavierka, uzol, "zapisy")
            return d and {"uzavierka": uzavierka, "list": d[0], "dokaz": d[1]}
        riadky = self.db.riadky("SELECT * FROM siet_listy WHERE uzavierka=%s", uzavierka)
        r = next((r for r in riadky if r["uzol"] == uzol), None)
        return r and {"uzavierka": uzavierka, "list": [r["sol"], uzol, r["cislo"], r["id"]],
                      "dokaz": zapis.dokaz([x["odtlacok"] for x in riadky], r["odtlacok"])}

    # --- úseky: čo uzol drží ---

    def delenie(self) -> dict:
        """Na koľko úsekov sa sieť delí podľa poslednej uzávierky."""
        u = self.posledna()
        if self._delenie[0] != u["id"]:
            self._delenie = (u["id"], us.delenie(u["telo"] and json.loads(u["telo"])))
        return self._delenie[1]

    def deleny(self) -> bool:
        return self.delenie() is not us.JEDEN

    def _tela_dozadu(self, od=None):
        n = self.posledna()["cislo"] if od is None else od
        while n and (u := self._uzavierka(n)):
            yield json.loads(u["telo"])
            n -= 1

    def miesto(self, uzol):
        """Miesto uzla v sieti, z neho je jeho úsek. None, kým po jeho prvom preukaze nevyšla uzávierka."""
        if uzol in self._z_katalogu:
            return self._z_katalogu[uzol]
        if uzol not in self._miesta:
            u = self.db.jeden("SELECT u.id FROM siet_preukazy p JOIN siet_uzavierky u ON u.cislo=p.od_uzavierky+1 "
                              "WHERE p.uzol=%s AND p.seria=1", uzol)
            if u is None:                       # autora z katalógu poznáme aj bez preukazu
                r = self.db.jeden("SELECT miesto FROM siet_katalog WHERE uzol=%s", uzol)
                if r:
                    self._z_katalogu[uzol] = r["miesto"]
                return r and r["miesto"]
            self._miesta[uzol] = us.miesto(uzol, u["id"])
        return self._miesta[uzol]

    def _zabudni_miesto(self, uzol):
        self._miesta.pop(uzol, None)
        self._z_katalogu.pop(uzol, None)

    def drzane(self) -> tuple:
        """Úseky, ktoré tento uzol drží, ako (úsek, bity). Jediný úsek je (0, 0), teda všetko. Nový uzol nedrží nič, kým
        nevyjde uzávierka, ktorá mu úsek určí."""
        if not self.deleny():
            return VSETKO
        m = self.uzol and self.miesto(self.uzol)
        kluc = (self.posledna()["id"], m, tuple(self.navyse))
        if self._drzane[0] != kluc:
            moj = () if m is None else (us.drzi(m, self._tela_dozadu()),)
            self._drzane = (kluc, tuple(dict.fromkeys((*moj, *self.navyse))))
        return self._drzane[1]

    def v_useku(self, uzol, useky) -> bool:
        if (0, 0) in useky:
            return True
        m = self.miesto(uzol)
        return m is not None and any(us.usek(m, b) == u for u, b in useky)

    def drzim(self, uzol) -> bool:
        """Drží tento sklad denník uzla? Vlastný vždy."""
        drzane = self.drzane()
        return uzol == self.uzol or self.v_useku(uzol, drzane)

    def uzly_useku(self, kde) -> list:
        return [r["uzol"] for r in self.db.riadky("SELECT uzol FROM siet_preukazy WHERE seria=1 ORDER BY uzol")
                if self.v_useku(r["uzol"], (kde,))]

    def _prestav(self, predtym):
        """Uzávierka mohla zmeniť, čo uzol drží. Z denníkov, ktoré pustil, ostane len to, čo sa týka jeho uzlov. Zápisy
        uzlov, ktoré pribudli, sa zaradia do ich denníkov a zvyšok si vypýta od susedov."""
        if predtym is None:                     # sieť sa práve prestala zmestiť do jedného úseku
            for druh in TYKA_SA:
                for r in self.db.riadky("SELECT id FROM siet_zapisy WHERE druh=%s AND stav='platny'", druh):
                    self._dorob_ciele(r["id"])
        elif predtym != self.drzane():
            for r in self.db.riadky("SELECT DISTINCT uzol FROM siet_zapisy WHERE stav<>'cudzi'"):
                if not self.drzim(r["uzol"]):
                    self._pusti(r["uzol"])
        for r in self.db.riadky("SELECT DISTINCT uzol FROM siet_zapisy WHERE stav='cudzi'"):
            if self.drzim(r["uzol"]):           # po spojení, alebo nový uzol, ktorému uzávierka určila náš úsek
                self.db.zmen("UPDATE siet_zapisy SET stav='caka', zaradeny=0 WHERE uzol=%s AND stav='cudzi'", r["uzol"])
        if self.delenie()["dalsie"] > self.delenie()["bity"]:
            # Čo si dve polovice povedali doteraz, je v tabuľke spoločného úseku. Do ich súhrnov pribudne až ďalšie.
            self.db.zmen("UPDATE siet_zapisy SET zaradeny=%s WHERE stav='platny' AND zaradeny=0 AND id IN "
                         "(SELECT id FROM siet_odkazy WHERE druh='ciel')", self.posledna()["cislo"])
        for u in self.delenie()["zrusene"]:     # zrušený súhrn nič nezaradil
            n = self.posledna()["cislo"] - 1
            kde = ((u, us.delenie(json.loads(self._uzavierka(n)["telo"]))["bity"]),)
            for r in self.db.riadky("SELECT z.id, o.hodnota FROM siet_zapisy z JOIN siet_odkazy o ON o.id=z.id "
                                    "WHERE o.druh='ciel' AND z.zaradeny=%s", n):
                if self.v_useku(r["hodnota"], kde):
                    self.db.zmen("UPDATE siet_zapisy SET zaradeny=0 WHERE id=%s", r["id"])
        self._preber_katalog()
        if not self.deleny():                   # a zas je jediný
            self.db.zmen("DELETE FROM siet_odkazy WHERE druh IN ('ciel','vec')")
        self._uprac_cudzich()

    def _pusti(self, uzol):
        baliky = self._baliky("uzol", uzol)
        for r in self.db.riadky("SELECT id, hodnota FROM siet_odkazy WHERE uzol=%s AND druh='ciel'", uzol):
            if self.drzim(r["hodnota"]):
                self.db.zmen("UPDATE siet_zapisy SET stav='cudzi' WHERE id=%s", r["id"])
        for tabulka in ("siet_tela", "siet_odkazy"):
            self.db.zmen(f"DELETE FROM {tabulka} WHERE uzol=%s AND id NOT IN "
                         "(SELECT id FROM siet_zapisy WHERE uzol=%s AND stav='cudzi')", uzol, uzol)
        self.db.zmen("DELETE FROM siet_zapisy WHERE uzol=%s AND stav<>'cudzi'", uzol)
        self.db.zmen("DELETE FROM siet_odkazy WHERE druh='ciel' AND hodnota=%s AND id IN "      # známky o ňom patria k nemu
                     "(SELECT id FROM siet_zapisy WHERE stav='cudzi')", uzol)
        self.db.zmen("DELETE FROM siet_potvrdenky WHERE uzol=%s OR predmet=%s", uzol, uzol)    # náš denník už nedrží ani on
        self._zmaz_siroty(baliky)

    def _uprac_cudzich(self):
        """Z iných úsekov ostanú len zápisy o našich uzloch, preukazy ich autorov, centrála a pár kontaktov."""
        for druh, mesiace in self.lehoty["druhy"].items():
            if mesiace is not None:
                self._zmaz_zapisy([r["id"] for r in self.db.riadky(
                    "SELECT id FROM siet_zapisy WHERE stav='cudzi' AND druh=%s AND uzavierka<=%s", druh,
                    self._hranica_mesiace(mesiace))])
        # Koho už nepoznáme z preukazu ani z katalógu, toho kód tu nemá čo robiť: mohol medzitým odísť.
        self.db.zmen("DELETE FROM siet_odkazy WHERE druh='ciel' AND hodnota NOT IN (SELECT uzol FROM siet_preukazy) "
                     "AND hodnota NOT IN (SELECT uzol FROM siet_katalog)")
        self._zmaz_zapisy([r["id"] for r in self.db.riadky(
            "SELECT id FROM siet_zapisy WHERE stav='cudzi' AND id NOT IN (SELECT id FROM siet_odkazy WHERE druh='ciel')")])
        posledna, potrebne = self.posledna()["cislo"], {p["uzol"] for p in self._vedenia()}
        potrebne |= {r["uzol"] for r in self.db.riadky("SELECT DISTINCT uzol FROM siet_zapisy WHERE stav='cudzi'")}
        # Koho spomína text, ktorý držíme, alebo komu ešte niečo ideme doručiť: bez preukazu by sme nezistili, že odišiel.
        potrebne |= {r["hodnota"] for r in self.db.riadky(
            "SELECT DISTINCT hodnota FROM siet_odkazy WHERE druh IN ('uzol','ciel')")}
        kontakty, b = {}, self.delenie()["dalsie"]
        for uzol in us.los(self.uzol or "", "kontakt", self.uzly_useku((0, 0))):    # každý uzol si nechá iné
            if self.drzim(uzol) or uzol in potrebne:
                continue
            useku = kontakty.setdefault(m if (m := self.miesto(uzol)) is None else us.usek(m, b), [])
            useku.append(uzol)
            if len(useku) > us.KONTAKTOV:
                for tabulka in ("siet_preukazy", "siet_zrusenia", "siet_tepy", "siet_vahy"):
                    self.db.zmen(f"DELETE FROM {tabulka} WHERE uzol=%s", uzol)
        for r in self.db.riadky("SELECT v.uzol, v.uzavierka FROM siet_vahy v JOIN (SELECT uzol, MAX(uzavierka) AS n FROM "
                                "siet_vahy GROUP BY uzol) x ON x.uzol=v.uzol WHERE v.uzavierka<x.n AND v.uzavierka<=%s",
                                posledna - DRZI_SUHRNY):
            self.db.zmen("DELETE FROM siet_vahy WHERE uzol=%s AND uzavierka=%s", r["uzol"], r["uzavierka"])
        treba = {self._id_zoznamov(*x) for kde in self.drzane() for x in self.predosle(kde)}
        # Návrh s podpismi počká, kým príde ten istý súhrn z uzávierky: bez podpisov by sa vinník nenašiel.
        for r in self.db.riadky("SELECT id FROM siet_suhrny WHERE uzavierka<=%s OR (cesta IS NULL AND uzavierka<%s)",
                                posledna - DRZI_SUHRNY, posledna):
            if r["id"] not in treba:
                self.db.zmen("DELETE FROM siet_suhrny WHERE id=%s", r["id"])
        for r in self.db.riadky("SELECT DISTINCT id FROM siet_zoznamy WHERE id NOT IN (SELECT id FROM siet_suhrny)"):
            if r["id"] not in treba:
                self.db.zmen("DELETE FROM siet_zoznamy WHERE id=%s", r["id"])
        # Kandidáti výboru a celá tabuľka sú len na dnešný výpočet a na overenie včerajšieho. V kandidátoch je aj kód uzla,
        # ktorý medzitým odišiel.
        treba = {self._id_zoznamov(*x) for kde in self.drzane() for n in (posledna, posledna - 1) for aj in (False, True)
                 for x in self.predosle(kde, n, aj)} | {
            r["id"] for r in self.db.riadky("SELECT id FROM siet_suhrny WHERE uzavierka>=%s", posledna - 1)}
        for r in self.db.riadky("SELECT id FROM siet_zoznamy WHERE strom IN ('vybor','tabulka')"):
            if r["id"] not in treba:
                self.db.zmen("DELETE FROM siet_zoznamy WHERE id=%s AND strom IN ('vybor','tabulka')", r["id"])

    # --- úseky: denné súhrny ---

    def predosle(self, kde, n=None, aj_predbezne=False) -> list:
        """[(číslo uzávierky, úsek)]: posledné konečné súhrny, ktoré úsek `kde` pokrývajú. Jeho vlastný, po delení starý,
        po spojení oba. Úsek None je uzávierka z času, keď bol jediný. `n` je uzávierka, ku ktorej sa to pýta. S
        `aj_predbezne` sa ráta aj jej súhrn: na ňom stojí výpočet ďalšieho dňa."""
        if self._predosle[0] != (posledna := self.posledna()["id"]):
            self._predosle = (posledna, {})
        if (kluc := (kde, n, aj_predbezne)) in self._predosle[1]:
            return self._predosle[1][kluc]
        nepokryte, von = [kde], []
        dalsia = self._uzavierka(n + 1) if n is not None and aj_predbezne else None
        dalsia, dobre = dalsia and json.loads(dalsia["telo"]), ("konecny", "predbezny")[:1 + aj_predbezne]
        for t in self._tela_dozadu(n):
            d, ostava = us.delenie(t)["bity"], []
            for u, b in nepokryte:
                if d == 0:
                    von.append((t["cislo"], None))
                    continue
                for x in us.nastupcovia(u, b, d):
                    if us.stav_suhrnu(t, dalsia, x) in dobre:
                        von.append((t["cislo"], x))
                    else:
                        ostava.append((x, d) if d > b else (u, b))
            nepokryte, dalsia = ostava, t
            if not nepokryte:
                break
        return self._predosle[1].setdefault(kluc, list(dict.fromkeys(von)))

    def zaradeny_suhrn(self, uzavierka: int, usek: int):
        """Súhrn, ktorý uzávierka siete naozaj obsahuje, aj s cestou, ktorá to dokáže."""
        return self.db.jeden("SELECT * FROM siet_suhrny WHERE uzavierka=%s AND usek=%s AND cesta IS NOT NULL", uzavierka, usek)

    def bez_textu(self, kde) -> list:
        """[id] zápisov úseku, ku ktorým text ešte neprišiel."""
        riadky = self.db.riadky("SELECT id, uzol FROM siet_zapisy WHERE stav='platny' AND telo_stav='chyba' ORDER BY id")
        return [[r["id"]] for r in riadky if self.v_useku(r["uzol"], (kde,))]

    def konce_vtedy(self, uzavierka, usek) -> tuple:
        """(štvorice koncov denníkov, [id] zápisov, ktoré vtedy boli bez textu) zo súhrnu, alebo z uzávierky siete s jediným
        úsekom. None je zoznam, ktorý nemáme."""
        if usek is None:
            r = self.db.riadky("SELECT sol, uzol, cislo, id FROM siet_listy WHERE uzavierka=%s AND uzol IS NOT NULL", uzavierka)
            return [[x["sol"], x["uzol"], x["cislo"], x["id"]] for x in r], None
        return tuple(self.zoznam(self._id_zoznamov(uzavierka, usek) or "", x) for x in ("zapisy", "bez_textu"))

    def _id_zoznamov(self, uzavierka, usek):
        r = self._uzavierka(uzavierka) if usek is None else self.zaradeny_suhrn(uzavierka, usek)
        return r and r["id"]

    def zoznam(self, id, strom):
        r = self.db.jeden("SELECT zoznam FROM siet_zoznamy WHERE id=%s AND strom=%s", id, strom)
        return r and json.loads(r["zoznam"])

    def pridaj_zoznam(self, id: str, strom: str, zoznam, *, vlastny=False) -> Vysledok:
        """Z čoho je súhrn `id` spočítaný. Sieť s jediným úsekom súhrny nemá, `id` je potom jej uzávierka: tá nesie odtlačok
        tabuľky hodnotenia a z nej sú kandidáti prvých výborov. `vlastny` je výpočet tohto uzla."""
        r = self.db.jeden("SELECT * FROM siet_suhrny WHERE id=%s", id)
        if r is None and not vlastny:
            u = self.db.jeden("SELECT telo FROM siet_uzavierky WHERE id=%s", id)
            if u is None or strom != "tabulka":
                return Vysledok("odlozeny", "suhrn")
            if not isinstance(zoznam, dict) or proto.odtlacok(zoznam) != json.loads(u["telo"])["hodnotenie"]:
                return Vysledok("odmietnuty", "zoznam")
        if r and not us.sedi_zoznam(json.loads(r["suhrn"]), strom, zoznam):
            return Vysledok("odmietnuty", "zoznam")
        with self.db.transakcia():
            self.db.zmen("REPLACE INTO siet_zoznamy (id, strom, zoznam) VALUES (%s,%s,%s)", id, strom, _json(zoznam))
            if r is None and strom == "tabulka":
                hodnotenia = {u: x["hodnotenie"] for u, x in zoznam["uzly"].items() if x["vaha"] and x["hodnotenie"]}
                miesta = {u: m for u in hodnotenia if (m := self.miesto(u)) is not None}
                self.db.zmen("REPLACE INTO siet_zoznamy (id, strom, zoznam) VALUES (%s,'vybor',%s)", id, _json(
                    us.kandidati({u: hodnotenia[u] for u in miesta}, miesta)))
            if strom == "cudzie" and r and r["cesta"]:
                self._zarad_cudzie(r["uzavierka"], zoznam)
        return Vysledok("prijaty")

    def _zarad_cudzie(self, uzavierka, zoznam):
        """Poznačí, v ktorom súhrne už zápisy z iných úsekov sú, aby ich ďalší nezaradil znova."""
        for id, _ in zoznam or ():
            self.db.zmen("UPDATE siet_zapisy SET zaradeny=%s WHERE id=%s", uzavierka, id)

    def dopln_cudzie(self, polozky):
        """Čo o cudzích zápisoch vie sused z nášho úseku: [(id, uzávierka, v ktorej súhrne už je, alebo 0, uzol, ktorého sa
        týka)]. Keby klamal, výpočet mi len nevyjde ako ostatným a nič nepodpíšem."""
        for id, n, uzol in polozky:
            r = self.db.jeden("SELECT uzol, stav, zaradeny FROM siet_zapisy WHERE id=%s AND stav<>'caka'", id)
            if r is None or not uzol or not self.drzim(uzol) or not self._preukazy(uzol):
                continue
            if n and not r["zaradeny"] and self._mohol_zaradit(n, uzol):
                self.db.zmen("UPDATE siet_zapisy SET zaradeny=%s WHERE id=%s", n, id)
            if r["stav"] == "cudzi":
                self.db.zmen("REPLACE INTO siet_odkazy (id, druh, hodnota, uzol) VALUES (%s,'ciel',%s,%s)", id, uzol, r["uzol"])

    def _mohol_zaradit(self, n, uzol) -> bool:
        """Je v uzávierke `n` platný súhrn úseku, v ktorom je uzol, alebo mala vtedy sieť jediný úsek?"""
        u, m, dalsia = self._uzavierka(n), self.miesto(uzol), self._uzavierka(n + 1)
        if u is None or m is None:
            return False
        b = us.delenie(telo := json.loads(u["telo"]))["bity"]
        return not b or us.stav_suhrnu(telo, dalsia and json.loads(dalsia["telo"]), us.usek(m, b)) in ("konecny", "predbezny")

    def vybor(self, usek: int, n=None):
        """Kto smie podpísať súhrn úseku do uzávierky po `n`, predvolene do ďalšej. None, kým nemáme kandidátov."""
        u = self.posledna() if n is None else self._uzavierka(n)
        b = us.delenie(json.loads(u["telo"]))["dalsie"]
        zoznamy = [self.zoznam(self._id_zoznamov(*x) or "", "vybor") for x in self.predosle((usek, b), n)]
        return None if None in zoznamy else us.vybor([k for z in zoznamy for k in z], u["id"], usek, b)

    def kluce_vyboru(self, usek: int, n=None):
        vybor = self.vybor(usek, n)
        return None if vybor is None else [p["podpisovy"] for u in vybor if (p := self.preukaz(u, n))]

    def pridaj_suhrn(self, s, podpisy, cesta=None) -> Vysledok:
        """S cestou je to súhrn z uzávierky siete. Bez nej je to návrh do ďalšej: platia len podpisy výboru a spájajú sa."""
        if not us.TVAR_SUHRNU(s) or s["usek"] >> s["bity"] or not zapis.PODPISY(podpisy):
            return Vysledok("odmietnuty", "tvar")
        n, posledna, id = s["uzavierka"], self.posledna(), us.id_suhrnu(s)
        if n > posledna["cislo"] + (cesta is None):
            return Vysledok("odlozeny", "uzavierka")
        if cesta is not None:
            if not us.je_v_uzavierke(json.loads(self._uzavierka(n)["telo"]), s, cesta):
                return Vysledok("odmietnuty", "suhrn")
        elif (n, s["predosla"], s["bity"]) != (posledna["cislo"] + 1, posledna["id"], self.delenie()["dalsie"]):
            return Vysledok("odmietnuty", "suhrn")
        else:
            kluce = self.kluce_vyboru(s["usek"])
            if kluce is None:
                return Vysledok("odlozeny", "suhrn")
            podpisy = [p for p in podpisy if us.podpisali(s, [p], kluce)]
            if not {p["kid"] for p in podpisy} - self._dvojiti(s):
                return Vysledok("odmietnuty", "suhrn")
        with self.db.transakcia():
            r = self.db.jeden("SELECT podpisy, cesta FROM siet_suhrny WHERE id=%s", id)
            bolo = json.loads(r["podpisy"]) if r else []
            if cesta is not None and (kluce := self.kluce_vyboru(s["usek"], n - 1)) is not None:
                podpisy = [p for p in podpisy if us.podpisali(s, [p], kluce)]
            elif cesta is not None and r:   # overiť ich nevieme a cudzie by sa len lepili
                podpisy = []
            spolu = list({p["kid"]: p for p in (*podpisy, *bolo)}.values())
            if r and len(spolu) == len(bolo) and (cesta is None or r["cesta"]):
                return Vysledok("znamy")
            self.db.zmen("REPLACE INTO siet_suhrny (id, uzavierka, usek, suhrn, podpisy, cesta) VALUES (%s,%s,%s,%s,%s,%s)",
                         id, n, s["usek"], _json(s), _json(sorted(spolu, key=lambda p: p["kid"])),
                         _json(cesta) if cesta else r and r["cesta"])
            if cesta is not None:
                self.db.zmen("DELETE FROM siet_suhrny WHERE uzavierka=%s AND usek=%s AND cesta IS NULL", n, s["usek"])
                self._zarad_cudzie(n, self.zoznam(id, "cudzie"))
        return Vysledok("prijaty")

    def pridaj_namietku(self, x) -> Vysledok:
        """Námietka proti súhrnu, podpísaná členom jeho úseku. Tu sa overí len to, že je o tom súhrne; či má pravdu, zistí,
        kto úsek prepočíta (`suhrny.posud`). Jeden člen má k súhrnu jednu, aby ich nebola kopa."""
        try:
            proto._skontroluj(zapis.TVAR_NAMIETKY, x, "namietka")
        except proto.ChybaProtokolu:
            return Vysledok("odmietnuty", "tvar")
        r = self.db.jeden("SELECT * FROM siet_suhrny WHERE id=%s AND cesta IS NOT NULL", x["suhrn"])
        if r is None or not self._preukazy(x["uzol"]):
            return Vysledok("odlozeny", "suhrn")
        s = json.loads(r["suhrn"])
        try:
            us.posud_namietku(x["namietka"], s, [], [], lambda strom, udaj: None)
        except ChybaSiete:
            return Vysledok("odmietnuty", "tvar")
        if not self.v_useku(x["uzol"], ((s["usek"], s["bity"]),)) or self._over_sietovu("namietka", x):
            return Vysledok("odmietnuty", "podpis")
        mam = self.zoznam(x["suhrn"], "namietky") or []
        if any(y["uzol"] == x["uzol"] for y in mam) or len(mam) >= NAMIETOK:
            return Vysledok("znamy")
        self.db.zmen("REPLACE INTO siet_zoznamy (id, strom, zoznam) VALUES (%s,'namietky',%s)", x["suhrn"],
                     _json(sorted([*mam, x], key=lambda y: y["uzol"])))
        return Vysledok("prijaty")

    def _dvojiti(self, s) -> set:
        """Kto z výboru podpísal dva rôzne návrhy. Ďalší s jeho podpisom už netreba, inak by nimi zaplnil miesto."""
        kid = [p["kid"] for r in self.navrhy(s["uzavierka"], s["usek"]) if r["id"] != us.id_suhrnu(s)
               for p in json.loads(r["podpisy"])]
        return {k for k in kid if kid.count(k) > 1}

    def navrhy(self, uzavierka: int, usek: int) -> list:
        """Návrhy súhrnu, ktoré ešte nie sú v uzávierke, s najviac podpismi prvé."""
        return sorted(self.db.riadky("SELECT * FROM siet_suhrny WHERE uzavierka=%s AND usek=%s AND cesta IS NULL",
                                     uzavierka, usek), key=lambda r: (-len(json.loads(r["podpisy"])), r["id"]))

    def _dokaz_uzla(self, uzavierka, uzol, strom):
        """(údaj uzla zo súhrnu jeho úseku, dôkaz až po uzávierku siete), alebo None."""
        b, m = us.delenie(json.loads(self._uzavierka(uzavierka)["telo"]))["bity"], self.miesto(uzol)
        r = None if m is None else self.zaradeny_suhrn(uzavierka, us.usek(m, b))
        zoznam = r and self.zoznam(r["id"], strom)
        udaj = next((x for x in zoznam or () if isinstance(x, list) and x[1] == uzol), None)
        return udaj and (udaj, us.dokaz(json.loads(r["suhrn"]), json.loads(r["cesta"]), strom, zoznam, udaj))

    def _dokaz_sedi(self, u, strom, list_, d) -> bool:
        telo, dalsia = json.loads(u["telo"]), self._uzavierka(u["cislo"] + 1)
        if not us.delenie(telo)["bity"]:
            return zapis.over_dokaz(telo["koren"], list_, d)
        return us.over_dokaz(telo, dalsia and json.loads(dalsia["telo"]), strom, list_, d)

    def _uzavierka_s_koncom(self, uzol) -> dict:
        """Od ktorej uzávierky sa ráta koniec denníka: posledná, v ktorej má úsek uzla konečný súhrn."""
        m = self.miesto(uzol)
        for n, _ in self.predosle((us.usek(m, us.MAX_BITOV), us.MAX_BITOV)) if m is not None else ():
            return self._uzavierka(n)
        return self.posledna()

    def _zabudni_v_zoznamoch(self, uzol):
        """V strome ostane po odídenom uzle len odtlačok listu, aby sa koreň dal spočítať ďalej. Kandidáti výboru ostanú dva či
        tri dni, kým ich nenahradia ďalšie konečné súhrny: bez nich by každému vyšiel iný výbor."""
        for r in self.db.riadky("SELECT id, strom, zoznam FROM siet_zoznamy WHERE strom<>'vybor' AND zoznam LIKE %s",
                                f"%{uzol}%"):
            z = json.loads(r["zoznam"])
            if r["strom"] == "namietky":
                z = [x for x in z if uzol not in _json(x)]
            elif r["strom"] == "tabulka":
                z = us.tabulka_bez(z, uzol)
            else:
                z = [us.STROMY[r["strom"]](*x) if isinstance(x, list) and uzol in x else x for x in z]
            self.db.zmen("UPDATE siet_zoznamy SET zoznam=%s WHERE id=%s AND strom=%s", _json(z), r["id"], r["strom"])

    # --- úseky: zápisy, ktoré sa týkajú uzla v inom úseku ---

    def _ciele(self, id, autor, druh, telo) -> set:
        """Uzly, ktorých sa zápis týka: autor hodnoteného riešenia, zápisu, o ktorom sa rozhodlo, alebo správy, na ktorú
        sa odpovedá. Výmaz vlastného zápisu ide všade tam, kam išiel ten zápis."""
        von = set()
        for vec in [telo[k] for k in TYKA_SA.get(druh, ()) if telo[k]]:
            if zapis.UZOL(vec):
                von.add(vec)
                continue
            von |= {r["uzol"] for r in self.db.riadky("SELECT uzol FROM siet_zapisy WHERE id=%s", vec)}
            von |= {r["uzol"] for r in self.db.riadky("SELECT uzol FROM siet_odkazy WHERE druh='balik' AND hodnota=%s", vec)}
            von |= {r["uzol"] for r in self.db.riadky("SELECT uzol FROM siet_katalog WHERE id=%s OR balik=%s", vec, vec)}
            if druh == "vymaz":
                von |= {r["hodnota"] for r in self.db.riadky("SELECT hodnota FROM siet_odkazy WHERE druh='ciel' AND id=%s", vec)}
        return von - {autor}

    def _prirad_ciele(self, id, autor, druh, telo):
        ciele = self._ciele(id, autor, druh, telo)
        caka = () if ciele else [telo[k] for k in TYKA_SA.get(druh, ()) if telo[k]]
        for odkaz, hodnota in (*(("ciel", x) for x in sorted(ciele)), *(("vec", x) for x in caka)):
            self.db.zmen("REPLACE INTO siet_odkazy (id, druh, hodnota, uzol) VALUES (%s,%s,%s,%s)", id, odkaz, hodnota, autor)

    def _dosiel_ciel(self, *veci):
        """Prišlo to, na čo ukazuje skorší zápis, napríklad riešenie po svojej známke. Až teraz sa vie, koho sa týka."""
        for vec in veci if self.deleny() else ():
            for r in self.db.riadky("SELECT id FROM siet_odkazy WHERE druh='vec' AND hodnota=%s", vec):
                self.db.zmen("DELETE FROM siet_odkazy WHERE druh='vec' AND id=%s", r["id"])
                self._dorob_ciele(r["id"])

    def _dorob_ciele(self, id):
        r = self.db.jeden("SELECT t.uzol, t.telo, z.druh, z.hlavicka FROM siet_tela t JOIN siet_zapisy z ON z.id=t.id "
                          "WHERE t.id=%s", id)
        if r and zapis.znama(json.loads(r["hlavicka"])):
            self._prirad_ciele(id, r["uzol"], r["druh"], json.loads(r["telo"]))

    def vloz_cudzi(self, h, telo, ciele=()) -> Vysledok:
        """Zápis uzla z iného úseku, ktorý sa týka uzla v našom: hodnotenie, posudok, rozhodnutie, výmaz alebo odpoveď.
        Denník autora tento sklad nedrží, preto platí sám, s telom, podpisom a platným preukazom. Bez tela len vtedy, keď ho
        zmazal výmaz, ktorý tu už je. `ciele` povie sused z nášho úseku: pri zmazanom alebo ešte nestiahnutom riešení sa
        autor inak nájsť nedá."""
        try:
            zapis.skontroluj_hlavicku(h)
            if self.drzim(h["uzol"]):
                return self.vloz(h, telo)
            if telo is None and not self._je_vymazany({**h, "id": zapis.id_zapisu(h)}):
                return Vysledok("odlozeny", "usek")
            if not zapis.znama(h) or h["druh"] not in TYKA_SA or telo is not None and not zapis.telo_patri(h, telo):
                return Vysledok("odmietnuty", "tvar")
            if telo is not None:
                zapis.skontroluj_telo(h["druh"], telo)
                self.kontrola(telo)
        except proto.ChybaProtokolu:
            return Vysledok("odmietnuty", "tvar")
        except ChybaSiete:
            return Vysledok("odmietnuty", "udaje")
        id, uzol, n = zapis.id_zapisu(h), h["uzol"], h["uzavierka"][0]
        if self._odisiel(uzol):
            return Vysledok("odmietnuty", "odisiel")
        if n > self.posledna()["cislo"]:
            return Vysledok("odlozeny", "uzavierka")
        p = self.preukaz(uzol, n)
        if p is None:
            return Vysledok("odlozeny", "preukaz")
        if zapis.kid(p["podpisovy"]) != h["kid"]:
            return Vysledok("odmietnuty", "kluc")
        if not zapis.over_zapis(h, p["podpisovy"]):
            return Vysledok("odmietnuty", "podpis")
        if h["druh"] == "rozhodnutie" and uzol != self.centrala(n) or h["druh"] == "navrh" and not p["rada"]:
            return Vysledok("odmietnuty", "kluc")
        if self._uplynul({"druh": h["druh"], "uzavierka": n}):
            return Vysledok("odmietnuty", "uplynuty")
        with self.db.transakcia():
            ciele = {u for u in telo and self._ciele(id, uzol, h["druh"], telo) or ciele
                     if u and self.drzim(u) and self._preukazy(u)}
            spomenute = zapis.spomenute(telo) - {uzol}
            if not ciele or not all(self._preukazy(u) for u in spomenute):
                return Vysledok("odlozeny", "ciel")
            if self._zapis(id):
                return Vysledok("znamy")
            self.db.zmen("INSERT INTO siet_zapisy (id, uzol, cislo, predosly, uzavierka, druh, kid, seria, stav, telo_stav, "
                         "telo_bajtov, hlavicka) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'cudzi',%s,%s,%s)", id, uzol, h["cislo"],
                         h["predosly"], n, h["druh"], h["kid"], p["seria"], "mam" if telo else "zmazane", h["telo_bajtov"],
                         _json(h))
            if telo is not None:
                self.db.zmen("INSERT INTO siet_tela (id, uzol, telo) VALUES (%s,%s,%s)", id, uzol, _json(telo))
            self._zapis_odkazy(id, h, {*(("uzol", u) for u in spomenute), *(("ciel", u) for u in ciele),
                                       *(self._odkazy(id, h, telo) if telo else ())})
            if telo and self._je_vymazany(self._zapis(id)):
                self._zmaz_telo(id, "zmazane")
            self._ucinok(id)
            for r in self.db.riadky("SELECT s.uzavierka, z.zoznam FROM siet_zoznamy z JOIN siet_suhrny s ON s.id=z.id "
                                    "WHERE z.strom='cudzie' AND s.cesta IS NOT NULL AND z.zoznam LIKE %s", f"%{id}%"):
                self.db.zmen("UPDATE siet_zapisy SET zaradeny=%s WHERE id=%s", r["uzavierka"], id)
            if uzol != self.centrala(n):        # rovnaké v každom poradí: ostanú najnižšie čísla, zaradené sa už nemenia
                # Výmaz toho, čo tu je, prejde aj nad limit.
                self._zmaz_zapisy([r["id"] for r in self.db.riadky(
                    "SELECT id, zaradeny, cislo FROM siet_zapisy WHERE uzol=%s AND stav='cudzi' AND uzavierka=%s AND id NOT IN "
                    "(SELECT o.id FROM siet_odkazy o JOIN siet_zapisy z ON z.id=o.hodnota WHERE o.druh='vymaz') "
                    "ORDER BY zaradeny=0, cislo, id", uzol, n)[LIMITY["novy"][0]:]])
        return Vysledok("prijaty") if self._zapis(id) else Vysledok("odmietnuty", "limit")

    def _o_useku(self, kde, podmienka, *args) -> list:
        """Zápisy uzlov mimo úseku `kde`, ktoré sa týkajú uzla v ňom: id, druh, uzol (autor), ciel, zaradeny a pri známke
        vaha, teda uzávierka, z ktorej vieme dokázať váhu autora."""
        riadky = [r for r in self.db.riadky(
            "SELECT z.id, z.druh, z.uzol, z.uzavierka, z.zaradeny, o.hodnota AS ciel FROM siet_odkazy o JOIN siet_zapisy z "
            f"ON z.id=o.id WHERE o.druh='ciel' AND {podmienka} ORDER BY z.id", *args)
            if self.v_useku(r["ciel"], (kde,)) and not self.v_useku(r["uzol"], (kde,))]
        vahy = {u: self.uzavierka_vahy(u) for u in {r["uzol"] for r in riadky if r["druh"] == "hodnotenie"}}
        return [{**r, "vaha": vahy[r["uzol"]] if r["druh"] == "hodnotenie" else 0} for r in riadky]

    def cudzie(self, kde) -> list:
        """Kým po delení držím celý starý úsek, sú si navzájom cudzie aj jeho polovice."""
        b = max(kde[1], self.delenie()["dalsie"])
        return [r for u in us.nastupcovia(*kde, b) for r in self._o_useku((u, b), "z.stav<>'caka'")]

    def na_dorucenie(self, kde, len_moje=False) -> list:
        """Čo z denníkov, ktoré tu sú, má dostať cudzí úsek `kde`: vlastné zápisy, kým ich odtiaľ nikto nepotvrdil, a čerstvé
        od ostatných, keby autor medzitým zhasol."""
        moje = self._o_useku(kde, "z.stav='platny' AND z.uzol=%s AND z.id NOT IN (SELECT predmet FROM siet_potvrdenky)",
                             self.uzol)
        return moje if len_moje else moje + self._o_useku(kde, "z.stav='platny' AND z.uzol<>%s AND z.uzavierka>=%s",
                                                          self.uzol or "", self.posledna()["cislo"] - us.DOBEH)

    def kam_dorucit(self) -> list:
        """Úseky, ktoré ešte nepotvrdili môj zápis o ich uzle."""
        b, von = self.delenie()["dalsie"], set()
        for r in self.db.riadky("SELECT o.hodnota FROM siet_odkazy o JOIN siet_zapisy z ON z.id=o.id WHERE o.druh='ciel' AND "
                                "z.stav='platny' AND z.uzol=%s AND z.id NOT IN (SELECT predmet FROM siet_potvrdenky)",
                                self.uzol or ""):
            m = self.miesto(r["hodnota"])
            if m is not None and not self.drzim(r["hodnota"]):
                von.add((us.usek(m, b), b))
        return sorted(von)

    def mam_cudzi(self, id) -> bool:
        """Zápis z iného úseku je tu, a keď je to známka, aj s váhou autora. Skôr sa mu nepotvrdí, bez nej sa neráta."""
        r = self.db.jeden("SELECT uzol, druh FROM siet_zapisy WHERE id=%s AND stav='cudzi'", id)
        return bool(r and (r["druh"] != "hodnotenie" or self.uzavierka_vahy(r["uzol"])))

    def hodnotenia(self) -> dict:
        """{uzol: hodnotenie} z posledných konečných súhrnov úsekov, ktoré držím."""
        von = {}
        for kde in self.drzane():
            for x in self.predosle(kde):
                zoznam = self.zoznam(self._id_zoznamov(*x) or "", "hodnotenia")
                von.update({y[1]: y[2] for y in zoznam or () if isinstance(y, list)})
        return von

    def pridaj_vahu(self, udaj, dokaz) -> Vysledok:
        """Hodnotenie uzla z iného úseku s dôkazom z konečného súhrnu. Bez neho sa jeho známka neráta."""
        if not us.UDAJ_HODNOTENIA(udaj) or not us.TVAR_DOKAZU(dokaz):
            return Vysledok("odmietnuty", "tvar")
        uzol, n = udaj[1], dokaz["suhrn"]["uzavierka"]
        if n >= self.posledna()["cislo"]:
            return Vysledok("odlozeny", "uzavierka")
        if not self._dokaz_sedi(self._uzavierka(n), "hodnotenia", us.list_hodnotenia(*udaj), dokaz):
            return Vysledok("odmietnuty", "dokaz")
        if udaj[0] not in {json.loads(r["preukaz"])["sol"] for r in self._preukazy(uzol)}:
            return Vysledok("odlozeny", "preukaz")
        if self.db.jeden("SELECT uzol FROM siet_vahy WHERE uzol=%s AND uzavierka=%s", uzol, n):
            return Vysledok("znamy")
        self.db.zmen("INSERT INTO siet_vahy (uzol, uzavierka, udaj, dokaz) VALUES (%s,%s,%s,%s)", uzol, n, _json(udaj),
                     _json(dokaz))
        return Vysledok("prijaty")

    def uzavierka_vahy(self, uzol) -> int:
        """Z ktorej uzávierky vieme dokázať hodnotenie uzla: z cudzieho dôkazu, alebo zo súhrnu úseku, ktorý držíme."""
        r = self.db.jeden("SELECT MAX(uzavierka) AS n FROM siet_vahy WHERE uzol=%s", uzol)["n"] or 0
        m = self.miesto(uzol)
        if m is not None and self.deleny() and self.drzim(uzol):
            for n, usek in self.predosle((m, us.MAX_BITOV)):
                if usek is not None and uzol in self._hodnoteni(self._id_zoznamov(n, usek)):
                    return max(r, n)
        return r

    def _hodnoteni(self, id) -> frozenset:
        """Uzly zo zoznamu hodnotení súhrnu. Pamätá sa, inak by sa pre každého autora čítal celý."""
        if id and id not in self._zname and (zoznam := self.zoznam(id, "hodnotenia")) is not None:
            self._zname = {**dict(list(self._zname.items())[-3:]), id: frozenset(x[1] for x in zoznam if isinstance(x, list))}
        return self._zname.get(id, frozenset())

    def vaha_pri(self, uzol, n: int):
        """Údaj o hodnotení uzla presne z uzávierky `n`, alebo None."""
        r = self.db.jeden("SELECT udaj FROM siet_vahy WHERE uzol=%s AND uzavierka=%s", uzol, n)
        if r:
            return json.loads(r["udaj"])
        x = self._dokaz_uzla(n, uzol, "hodnotenia")
        return x and x[0]

    def vaha(self, uzol):
        """(údaj, dôkaz) o hodnotení uzla z najnovšieho konečného súhrnu, ktorý o ňom máme, alebo None."""
        n = self.uzavierka_vahy(uzol)
        r = self.db.jeden("SELECT udaj, dokaz FROM siet_vahy WHERE uzol=%s AND uzavierka=%s", uzol, n)
        if r:
            return json.loads(r["udaj"]), json.loads(r["dokaz"])
        return self._dokaz_uzla(n, uzol, "hodnotenia") if n else None

    # --- katalóg ---

    def pridaj_katalog(self, s, cesta, zoznam) -> Vysledok:
        """Čo má v katalógu jeden úsek, dosvedčené jeho konečným súhrnom. Platí najnovšie, ktoré poznáme."""
        if not us.TVAR_SUHRNU(s) or not us.sedi_zoznam(s, "katalog", zoznam):
            return Vysledok("odmietnuty", "tvar")
        n, kde = s["uzavierka"], (s["usek"], s["bity"])
        if n >= self.posledna()["cislo"]:
            return Vysledok("odlozeny", "uzavierka")
        telo, dalsia = (json.loads(self._uzavierka(i)["telo"]) for i in (n, n + 1))
        if not us.je_v_uzavierke(telo, s, cesta) or us.stav_suhrnu(telo, dalsia, s["usek"]) != "konecny":
            return Vysledok("odmietnuty", "suhrn")
        if len(zoznam) > ka.MAX_POLOZIEK >> s["bity"] or any(us.usek(x[1], s["bity"]) != s["usek"] for x in zoznam):
            return Vysledok("odmietnuty", "zoznam")
        r = self.db.jeden("SELECT uzavierka FROM siet_katalogy WHERE usek=%s AND bity=%s", *kde)
        if r and r["uzavierka"] >= n:
            return Vysledok("znamy")
        self._uloz_katalog(kde, n, zoznam, s, cesta)
        return Vysledok("prijaty")

    def vlastny_katalog(self, zoznam):
        """Katalóg siete s jediným úsekom. Zápisy má každý, zoznam si preto každý spočíta sám (`suhrny.polozky_katalogu`)."""
        self._uloz_katalog((0, 0), self.posledna()["cislo"], zoznam)

    def _uloz_katalog(self, kde, n, zoznam, s=None, cesta=None):
        with self.db.transakcia():
            self._platny = (None, ({}, []))
            self.db.zmen("REPLACE INTO siet_katalogy (usek, bity, uzavierka, suhrn, cesta, zoznam) VALUES (%s,%s,%s,%s,%s,%s)",
                         *kde, n, s and _json(s), cesta and _json(cesta), _json(zoznam))
            platne, useky = self._platny_katalog()
            for r in self.db.riadky("SELECT usek, bity FROM siet_katalogy"):
                if (r["usek"], r["bity"]) not in useky:
                    self.db.zmen("DELETE FROM siet_katalogy WHERE usek=%s AND bity=%s", r["usek"], r["bity"])
            self._zmaz_polozky([r["id"] for r in self.db.riadky("SELECT id FROM siet_katalog") if r["id"] not in platne])
            for id in self.chybaju_polozky():       # čo je v denníkoch, ktoré držíme, netreba sťahovať
                for h, t in self.daj([id]):
                    if t is not None:
                        self.pridaj_polozku(h, t)

    def _platny_katalog(self) -> tuple:
        """({id: položka}, úseky, ktorých zoznam ešte platí). Novší zoznam nahradí starší len v rozsahu miest, ktorý pokrýva:
        po delení starý platí, kým nepríde nový oboch polovíc."""
        r = self.db.jeden("SELECT COUNT(*) AS n, SUM(uzavierka) AS s FROM siet_katalogy")
        if self._platny[0] != (r["n"], r["s"]):
            platne, nove = {}, []
            for x in self.db.riadky("SELECT usek, bity, zoznam FROM siet_katalogy ORDER BY uzavierka DESC, bity DESC, usek"):
                kde = x["usek"], x["bity"]
                if not us.pokryva(nove, kde):
                    platne.update({y[0]: y for y in json.loads(x["zoznam"])
                                   if not any(us.usek(y[1], b) == u for u, b in nove)})
                    nove.append(kde)
            self._platny = ((r["n"], r["s"]), (platne, nove))
        return self._platny[1]

    def chybaju_polozky(self) -> list:
        """Položky, ktoré do katalógu patria, a text k nim ešte neprišiel."""
        mam = {r["id"] for r in self.db.riadky("SELECT id FROM siet_katalog")}
        return [i for i, x in sorted(self._platny_katalog()[0].items()) if i not in mam and not self._zmazana(x)]

    def _zmazana(self, x) -> bool:
        """Autor položky odišiel, alebo ju zmazala centrála. Zoznam úseku ju prestane uvádzať až o deň či dva."""
        return self.db.jeden("SELECT znacka FROM siet_znacky WHERE znacka=%s OR znacka=%s", x[0], x[3]) is not None

    def pridaj_polozku(self, h, t) -> Vysledok:
        """Zápis, ktorého id dosvedčil úsek autora. Podpis netreba, overil ho úsek; osobné údaje sa skontrolujú aj tu."""
        try:
            zapis.skontroluj_hlavicku(h)
            zapis.skontroluj_telo(h["druh"], t)
            if h["druh"] not in ka.DRUHY or not zapis.telo_patri(h, t):
                return Vysledok("odmietnuty", "tvar")
            self.kontrola(t)
        except proto.ChybaProtokolu:
            return Vysledok("odmietnuty", "tvar")
        except ChybaSiete:
            return Vysledok("odmietnuty", "udaje")
        id = zapis.id_zapisu(h)
        x = self._platny_katalog()[0].get(id)
        if x is None or self._zmazana(x):
            return Vysledok("odlozeny", "zoznam")
        _, miesto, stav, znacka = x
        self.db.zmen("REPLACE INTO siet_katalog (id, uzol, znacka, miesto, stav, balik, hlavicka, telo) VALUES "
                     "(%s,%s,%s,%s,%s,%s,%s,%s)", id, h["uzol"], znacka, miesto, stav, t.get("odtlacok"), _json(h), _json(t))
        self._dosiel_ciel(id, *([t["odtlacok"]] if "odtlacok" in t else ()))
        return Vysledok("prijaty")

    def _zmaz_polozky(self, ids):
        self._z_katalogu.clear()
        for id in ids:
            r = self.db.jeden("SELECT balik FROM siet_katalog WHERE id=%s", id)
            self.db.zmen("DELETE FROM siet_katalog WHERE id=%s", id)
            self._zmaz_siroty([r["balik"]] if r and r["balik"] else [])

    def _preber_katalog(self):
        """Keď sa súhrn nášho úseku stal konečným, jeho katalóg platí aj pre nás. Rovnaký zoznam sa neprepisuje, aby ho susedia
        nesťahovali každý deň znova."""
        for kde in self.drzane():
            for n, usek in self.predosle(kde):
                r = usek is not None and self.zaradeny_suhrn(n, usek)
                s = r and json.loads(r["suhrn"])
                zoznam = r and self.zoznam(r["id"], "katalog")
                bolo = s and self.db.jeden("SELECT zoznam FROM siet_katalogy WHERE usek=%s AND bity=%s", usek, s["bity"])
                if zoznam is not None and s and not (bolo and us.sedi_zoznam(s, "katalog", json.loads(bolo["zoznam"]))):
                    self.pridaj_katalog(s, json.loads(r["cesta"]), zoznam)

    def katalogy(self) -> dict:
        """{(úsek, bity): odtlačok jeho zoznamu} na porovnanie so susedom."""
        return {(r["usek"], r["bity"]): json.loads(r["suhrn"])["katalog"] for r in self.db.riadky(
            "SELECT usek, bity, suhrn FROM siet_katalogy WHERE suhrn IS NOT NULL")}

    def katalog_useku(self, usek: int, b: int):
        """(súhrn, cesta, zoznam) pre suseda, alebo None."""
        r = self.db.jeden("SELECT * FROM siet_katalogy WHERE usek=%s AND bity=%s AND suhrn IS NOT NULL", usek, b)
        return r and tuple(json.loads(r[k]) for k in ("suhrn", "cesta", "zoznam"))

    def polozka(self, id):
        r = self.db.jeden("SELECT hlavicka, telo FROM siet_katalog WHERE id=%s", id)
        return r and [json.loads(r["hlavicka"]), json.loads(r["telo"])]

    def katalog(self) -> list:
        """Položky katalógu na čítanie: id, uzol, stav a `katalog.opis`."""
        return [{"id": r["id"], "uzol": r["uzol"], "stav": r["stav"], **ka.opis(json.loads(r["hlavicka"]), json.loads(r["telo"]))}
                for r in self.db.riadky("SELECT * FROM siet_katalog ORDER BY id")]

    def hladaj(self, otazka: str, **kw) -> list:
        """Hľadá sa len tu, otázka z domu neodíde."""
        return ka.hladaj(self.katalog(), otazka, **kw)

    def cudzie_riesenia(self, kde) -> dict:
        """{id zápisu: (odtlačok balíka, značka autora)} riešení z iných úsekov."""
        riadky = self.db.riadky("SELECT id, balik, miesto, znacka FROM siet_katalog WHERE balik IS NOT NULL")
        return {r["id"]: (r["balik"], r["znacka"]) for r in riadky if us.usek(r["miesto"], kde[1]) != kde[0]}

    # --- kľúče centrály a preukazy ---

    def _poverenia(self) -> list:
        return [json.loads(r["poverenie"]) for r in self.db.riadky("SELECT poverenie FROM siet_poverenia")]

    def _vedenia(self) -> list:
        """Kto smel sieť viesť: poverenia hlavným kľúčom a nástupcovia, ktorých po roku ticha zvolila rada."""
        if self._zvoleni[0] != (posledna := self.posledna()["id"]):
            self._zvoleni = (posledna, [json.loads(r["telo"]) for r in self.db.riadky(
                "SELECT telo FROM siet_uzavierky WHERE vydal='rada' AND INSTR(telo, %s)>0 ORDER BY cislo", '"nastupca":')])
        von = self._poverenia()
        for telo in self._zvoleni[1]:
            von.append(pr.zvoleny(telo, von))
        return von

    def centrala(self, uzavierka=None):
        """Kód uzla centrály pri uzávierke, predvolene pri poslednej."""
        n = self.posledna()["cislo"] if uzavierka is None else uzavierka
        p = pr.pracovny(self._vedenia(), n)
        return p and p["uzol"]

    def centraly(self, uzavierka=None) -> set:
        """Uzly, ktoré sieť viedli po uzávierku, predvolene po poslednú. Aj keď už mlčia, ostávajú: v ich denníku sú rozhodnutia
        a výmazy, ktoré sa týkajú všetkých."""
        n = self.posledna()["cislo"] if uzavierka is None else uzavierka
        return {p["uzol"] for p in self._vedenia() if p["od_uzavierky"] <= n}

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
            pracovny = pr.vydavatel(self._vedenia(), p["od_uzavierky"], n)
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
            self._zabudni_miesto(uzol)
            self.db.zmen("DELETE FROM siet_preukazy WHERE uzol=%s AND seria>=%s", uzol, seria)
            self.db.zmen(
                "INSERT INTO siet_preukazy (uzol, seria, id, od_uzavierky, vydal, kid, znacka, preukaz) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", uzol, seria, pr.id_preukazu(p), p["od_uzavierky"],
                vydal, zapis.kid(p["podpisovy"]), znacka, _json(p))
            self._prever(uzol)
        return Vysledok("prijaty")

    def _kto_vydal(self, p):
        """(vydavateľ, None), alebo (None, prečo sa preukaz neprijal)."""
        od, poverenia = p["od_uzavierky"], self._vedenia()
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
                    else pr.vydavatel(self._vedenia(), od, self.posledna()["cislo"]))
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
        if not self.drzim(h["uzol"]):
            return Vysledok("odlozeny", "usek")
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
            if r is None or r["stav"] != "caka":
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
        self._dosiel_ciel(r["id"])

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
            "WHERE o.druh='vymaz' AND o.hodnota=%s AND z.stav<>'caka'", r["id"]))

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
        if self.deleny():
            self._prirad_ciele(id, h["uzol"], h["druh"], telo)
            self._dosiel_ciel(*(x for druh, x in self._odkazy(id, h, telo) if druh == "balik"))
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
                "WHERE o.id=%s AND o.druh='vymaz' AND z.stav<>'caka'", id):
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
            if not self._treba_balik(b):
                self.db.zmen("DELETE FROM siet_baliky WHERE odtlacok=%s", b)

    def _treba_balik(self, odtlacok) -> bool:
        return bool(self.db.jeden("SELECT id FROM siet_odkazy WHERE druh='balik' AND hodnota=%s", odtlacok)
                    or self.db.jeden("SELECT id FROM siet_katalog WHERE balik=%s", odtlacok))

    def _zmaz_telo(self, id, stav):
        baliky = self._baliky("id", id)
        self.db.zmen("DELETE FROM siet_tela WHERE id=%s", id)
        self.db.zmen("DELETE FROM siet_odkazy WHERE id=%s"
                     + (" AND druh NOT IN ('tema','odpoved','ciel')" if stav == "zmazane" else ""), id)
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
        self.db.zmen("DELETE FROM siet_odkazy WHERE druh='ciel' AND hodnota=%s", uzol)
        self.db.zmen("UPDATE siet_listy SET uzol=NULL, cislo=NULL, id=NULL, sol=NULL WHERE uzol=%s", uzol)
        self._zabudni_v_zoznamoch(uzol)
        self._zabudni_miesto(uzol)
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
                poverenie = pr.pracovny(self._vedenia(), posledna)
                kluc = poverenie and poverenie["pracovny"]
            if not kluc or not pr.over_pokyn(pokyn, kluc):
                return Vysledok("odmietnuty", "podpis")
            if r and r["uzol"] in self.centraly():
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
        for uzol in self.centraly():
            cinnost.pop(uzol, None)
        # O činnosti uzla z iného úseku tento sklad nevie nič, jeho denník nedrží.
        return {u: n for u, n in cinnost.items() if self.drzim(u)} if self.deleny() else cinnost

    def _hranica_necinnosti(self, dni, den=None) -> int:
        den = den or self._den_lehot()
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
                "WHERE o.druh='tema' AND o.hodnota=%s AND z.stav<>'caka'", tema):
            cas = json.loads(r["hlavicka"])["cas"]
            spravy[r["id"]] = {
                "id": r["id"], "stav": r["telo_stav"], "uzol": r["uzol"], "cas": cas,
                "odpoved_na": r["odpoved_na"], "text": r["telo"] and json.loads(r["telo"])["text"],
                "po": r["odpoved_na"] or (tema if r["id"] != tema else None),
                "kluc": (r["uzavierka"], cas, r["id"])}
        for id in ({tema} | {s["po"] for s in spravy.values() if s["po"]} if spravy else set()) - set(spravy):
            z = self.db.jeden("SELECT * FROM siet_zapisy WHERE id=%s AND stav<>'caka'", id)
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
            if len(obsah) > zapis.MAX_BALIK or not self._treba_balik(odtlacok):
                return Vysledok("odmietnuty", "balik")
            self.db.zmen("INSERT INTO siet_baliky (odtlacok, obsah) VALUES (%s,%s)", odtlacok, obsah)
        return Vysledok("prijaty")

    def balik(self, odtlacok):
        r = self.db.jeden("SELECT obsah FROM siet_baliky WHERE odtlacok=%s", odtlacok)
        return r and bytes(r["obsah"])

    def drzitelia(self, odtlacok) -> list:
        """Kto okrem centrály a oporných uzlov, ktoré majú všetko, drží balík alebo starý zápis."""
        posledna = self.posledna()["cislo"]
        uzly = [u for u, p in self.uzly().items() if p["hlas"] and u != self.centrala()
                and self.uroven(u, posledna) != "oporny"]
        if self.deleny() and self.drzane() != VSETKO:
            return drzitelia(odtlacok, [u for u in uzly if self.drzim(u)], us.DRZITELOV)
        return drzitelia(odtlacok, uzly)

    def baliky_katalogu(self) -> list:
        """Balíky z katalógu, ktoré má držať tento uzol a ešte ich nemá. Drží ich dvanásť uzlov úseku, ktorý určí odtlačok."""
        if not self.deleny() or self.drzane() == VSETKO:
            return []
        return [r["balik"] for r in self.db.riadky(
            "SELECT DISTINCT balik FROM siet_katalog WHERE balik IS NOT NULL AND balik NOT IN (SELECT odtlacok FROM siet_baliky)")
            if any(us.usek_balika(r["balik"], b) == u for u, b in self.drzane()) and self.uzol in self.drzitelia(r["balik"])]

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
            moj = self.deleny() and not p["cislo"] and self._zapis(p["predmet"])
            if moj and moj["uzol"] == self.uzol:        # doručené do iného úseku; kto to potvrdil, si nepamätáme
                self.db.zmen("REPLACE INTO siet_potvrdenky (uzol, predmet, cislo, id, potvrdenka) VALUES (%s,%s,0,NULL,'{}')",
                             self.uzol, p["predmet"])
                return Vysledok("prijaty")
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
                              "WHERE z.id=%s AND z.stav<>'caka'", id)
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
        ohlasena = self._uzavierka_s_koncom(uzol) if self.deleny() else posledna
        cisla = [*platne.values(), self._koniec_z_dokazu(uzol, dokaz, ohlasena, max(platne.values(), default=0))]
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
        if not self.drzim(p["uzol"]):       # uzol z iného úseku môj denník nedrží a jeho nula by ma pomýlila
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
        if not TVAR_DOKAZU_KONCA(dokaz):
            raise ChybaSiete("koniec", "Dôkaz nemá správny tvar. Vyžiadajte ho od iného uzla.")
        sol, kto, cislo, id = dokaz["list"]
        soli = {json.loads(r["preukaz"])["sol"] for r in self._preukazy(uzol)}
        if (dokaz["uzavierka"], kto) != (posledna["cislo"], uzol) or sol not in soli or not self._dokaz_sedi(
                posledna, "zapisy", zapis.list_stromu(sol, kto, cislo, id), dokaz["dokaz"]):
            raise ChybaSiete("koniec", "Dôkaz nepatrí k poslednej uzávierke. Vyžiadajte ho od iného uzla.")
        return cislo

    def priprav(self, uzol, druh, telo, cas) -> dict:
        """Hlavička ďalšieho vlastného zápisu na podpis. Všetko, čo by iný uzol odmietol, sa zistí tu, skôr
        než podpisovač číslo minie."""
        if self._pise != uzol:
            raise ChybaSiete("koniec", "Najprv treba zistiť, kde denník končí (obnov_koniec). Inak by sa rozdvojil.")
        if self._cakajuce(uzol):
            raise ChybaSiete("koniec", "Vaše posledné zápisy ešte čakajú, kým ich sieť po spojení zaradí. Skúste to neskôr, inak by "
                             "sa denník rozdvojil.")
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
