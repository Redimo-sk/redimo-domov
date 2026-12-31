"""Centrála: obyčajný uzol s ďalšou úlohou (docs/CENTRALA.md). Vydáva preukazy, denne uzatvára denník a zapisuje
rozhodnutia ľudí.

Čistá logika nad skladom siete, bez HTTP a bez kľúčov. Komu kód uzla patrí, nevie: meno, účet ani adresa sem nikdy neprídu.
V domácnosti sa neinštaluje, v repozitári je preto, aby ju po dlhom tichu mohol spustiť aj zvolený nástupca.

  Podpisy                     kľúče centrály; kým sieť po spustení nepotvrdí, kde je, nepodpíšu nič (`nedobehol`)
  Centrala.kolo()             každých desať minút: čo priniesli uzly, overenie po spustení, denná uzávierka, tep
  Centrala.raz(kluc, …)       požiadavka portálu prebehne najviac raz
  vydaj_preukaz, obnov, zrus, sposobilost, odchod, vydaj_znova              preukazy
  rozhodni, vymaz, oznac_vetvu, vybav_namietku, rozhodni_o_rade             rozhodnutia ľudí, každé je zápis denníka
  oznam_vydanie, rozhodni_o_vydani                                          hlavné vydanie, ktoré domy nasadzujú postupne
  zaloz, prevezmi             začiatok siete a prevzatie vedenia, oboje len na príkaz človeka
  over_rele                   nový zoznam prepojovacích serverov, ktorý nikoho neodpojí

Do skladu píše aj služba pre uzly, ktorá je na internete. Čo ide pod podpis, sa preto overí ešte raz tu.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import timedelta
from pathlib import Path

from . import ciele as ci
from . import hodnotenie as ho
from . import podpisovac as po
from . import ponuka as pn
from . import preukaz as pr
from . import rada as ra
from . import sklad as sk
from . import spojenie as sp
from . import suhrny as su
from . import useky as us
from . import uzavierka as uz
from . import vetva as ve
from . import zapis
from .zapis import ChybaSiete, proto

DRUHY = frozenset(("rozhodnutie", "vymaz", "zrusenie", "vydanie", "ciele"))      # iný zápis centrála do denníka nepíše
# Text týchto zápisov smie centrála zmazať. Hlas ani rozhodnutie nie, tým by menila výsledok.
MAZATELNE = frozenset(("poznatok", "odporucanie", "sprava", "riesenie", "hodnotenie", "posudok", "vetva", "vydanie", "preveruje"))
PLATNOST_MESIACOV, OBNOVA_DNI = 12, 60
POTVRDIT_DNI = 14               # dokedy sa vrátená centrála vyjadrí k rozhodnutiam rady
NAMIETKA_MESIACOV = 1
TEP_PO = timedelta(hours=6)     # tep platí deň, jeden či dva stratené teda ticho nespôsobia
ODCHODOV = 200                  # výmazov uzla medzi dvoma uzávierkami, viac ich uzávierka neunesie
HLASOVANI, ZRUSENYCH = 50, 30   # výsledkov hlasovaní a zrušených súhrnov, aby sa s nimi zmestila do jedného zápisu
DRZI_DNI = {"tep": 8, "clen": uz.VAZBA_DNI, "clenstvo": uz.VAZBA_DNI}
ODPOVEDE_DNI = 30               # odpovede portálu; zálohy centrály nežijú dlhšie
_ZAKLAD_BALIKA = re.compile(rb"# v2 git bundle\n-([0-9a-f]{40})")
NEDOBEHOL = ("Centrála sa po spustení ešte nedohodla so sieťou, kde je. Kým jej to uzly nepotvrdia, nič nepodpíše. Skúste to "
             "o desať minút.")
VYLUCENY = "Tento dom je zo siete vylúčený. Vrátiť ho môže len správca siete."


def _chyba(dovod, text):
    raise ChybaSiete(dovod, text)


def _prijmi(v, co: str):
    """Výsledok zo skladu pri veci, ktorú si centrála pripravila sama."""
    if v.stav not in ("prijaty", "znamy"):
        _chyba(v.dovod or "sklad", f"{co} sklad siete neprijal. {v.text}")


# --- kľúče -----------------------------------------------------------------------------------------------------------


class Podpisy:
    """Pracovný kľúč centrály a podpisový a sieťový kľúč jej uzla. V prevádzke ich drží proces bez siete
    (`sluzba_centrala.py podpis`).

    Že je počítač obnovený zo staršej zálohy, sám nevie. Po každom spustení preto odmietne všetko, kým mu sieť nepotvrdí, pri
    ktorej uzávierke a pri ktorom zápise je. Každý príkaz pozná tvar toho, čo podpisuje, holé bajty neprijme. Záznamy
    v `priecinok` sa nezálohujú: starý by dovolil podpísať to isté číslo druhý raz."""

    PRIKAZY = ("stav", "znova", "zaloz", "dobehni", "uzavierka", "zapis", "preukaz", "zrusenie", "odchod", "tep", "rele")

    def __init__(self, pracovny, podpisovy, sietovy, priecinok, *, teraz):
        self._pracovny, self._sietovy, self._teraz = pracovny, sietovy, teraz
        self._uzavierky = uz.PodpisovacCentraly(Path(priecinok) / "uzavierky", pracovny)
        self._dennik = po.Podpisovac(podpisovy, Path(priecinok) / "dennik")
        self.znova()

    def stav(self) -> dict:
        """`posledna` je id uzávierky, ktorú sieť potvrdila alebo sme ju podpísali, None pred potvrdením a "" pred prvou."""
        return {"pracovny": self._pracovny.jwk["x"], "podpisovy": self._dennik.verejny, "vyzva": self._vyzva, "od": self._od,
                "posledna": self._posledna, "koniec": self._koniec, "tep": self._tep}

    def znova(self) -> dict:
        """Zabudne, čo sieť potvrdila, a dá novú výzvu. Treba to aj vtedy, keď do reťaze pribudla uzávierka niekoho iného."""
        self._vyzva, self._posledna, self._koniec = proto.b64url(secrets.token_bytes(16)), None, None
        self._zapis, self._tep, self._odchodov = None, None, 0
        self._od = self._teraz().strftime("%Y-%m-%dT%H:%M:%SZ")
        return self.stav()

    def zaloz(self) -> dict:
        """Prvá uzávierka siete, na príkaz človeka. Centrála, ktorá prišla o databázu, by inak potichu začala druhú sieť."""
        if self._uzavierky._db.execute("SELECT cislo FROM podpisane").fetchone():
            raise po.Odmietnute("zalozena", "Táto centrála už uzávierky podpisovala, sieť založená je. Počkajte, kým ju dobehne "
                                "od uzlov.")
        self._vyzva, self._posledna, self._koniec = None, "", [0, None]
        return self.stav()

    def dobehni(self, telo, vrcholy, koniec) -> dict:
        """`telo` je posledná uzávierka overenej reťaze, `vrcholy` odpovede členov jej rady na našu výzvu a `koniec` číslo a id
        posledného zápisu nášho denníka, ako ho potvrdili iné uzly."""
        if self._vyzva is not None:
            c = uz.Clanok(telo, zapis.id_uzavierky(telo), frozenset(), 0, telo["den"], None, 0)
            self._uzavierky.dobehni(c, self._vyzva, vrcholy)
            self._vyzva, self._posledna, self._koniec = None, c.id, koniec
        return self.stav()

    def _over(self):
        if self._posledna is None:
            raise po.Odmietnute("nedobehol", NEDOBEHOL)

    def uzavierka(self, telo) -> dict:
        self._over()
        podpis = self._uzavierky.podpis(telo)
        self._posledna, self._odchodov = zapis.id_uzavierky(telo), 0
        return podpis

    def zapis(self, hlavicka, telo) -> dict:
        """Zápis denníka musí nadväzovať na jeho potvrdený koniec. Tú istú hlavičku podpíše znova, odpoveď sa mohla stratiť."""
        self._over()
        if self._zapis and self._zapis[0] == hlavicka:
            return self._zapis[1]
        if hlavicka["druh"] not in DRUHY:
            raise po.Odmietnute("druh", "Taký zápis centrála do denníka nepíše.")
        if [hlavicka["cislo"] - 1, hlavicka["predosly"]] != self._koniec:
            raise po.Odmietnute("koniec", "Zápis nenadväzuje na koniec denníka centrály, ktorý potvrdila sieť. Nepodpísal sa.")
        self._dennik.schval(hlavicka["druh"], telo)
        von = self._dennik.podpis(hlavicka, telo)
        self._zapis, self._koniec = (hlavicka, von), [hlavicka["cislo"], zapis.id_zapisu(von)]
        return von

    def preukaz(self, preukaz) -> dict:
        self._over()
        von = pr.podpis({**preukaz, "vydavatel": []}, self._pracovny)
        pr.skontroluj(von)
        return von

    def zrusenie(self, uzol, seria, od_uzavierky) -> dict:
        self._over()
        p = pr.zrusenie(self._pracovny, uzol=uzol, seria=seria, od_uzavierky=od_uzavierky, podpisal="centrala")
        pr.skontroluj_pokyn(p)
        return p

    def odchod(self, uzol, obnovovaci, uzavierka) -> dict:
        """Výmaz sa nedá vrátiť, preto má denný strop: ani kto by ovládol portál, nezmaže celú sieť."""
        self._over()
        if self._odchodov >= ODCHODOV:
            raise po.Odmietnute("strop", f"Dnes centrála zmazala už {ODCHODOV} uzlov, viac ich jedna uzávierka neunesie. "
                                "Skúste to zajtra.")
        self._odchodov += 1
        p = pr.odchod(self._pracovny, uzol=uzol, obnovovaci=obnovovaci, uzavierka=uzavierka, podpisal="centrala")
        pr.skontroluj_pokyn(p)
        return p

    def tep(self, uzol, verzia, uzavierka, cas) -> dict:
        self._over()
        if uzavierka[1] != self._posledna:
            raise po.Odmietnute("tep", "Tep nesmie uvádzať inú uzávierku než tú, ktorú sieť potvrdila.")
        self._tep = zapis.tep(self._sietovy, uzol=uzol, verzia=verzia, uzavierka=uzavierka, cas=cas)
        return self._tep

    def rele(self, seria, centrala, rele) -> dict:
        self._over()
        return sp.zoznam_rele(self._pracovny, seria=seria, centrala=centrala, rele=rele)


# --- vlastné tabuľky -------------------------------------------------------------------------------------------------


class Zaznamy:
    """Tabuľka centrály: druh a kľúč -> údaj. Riadok, ktorý niečo hovorí o uzle, má jeho kód v stĺpci `uzol`, aby zmizol s ním.

    `centrala.udaje` patria len vedeniu. `centrala_schranka` je jediné miesto, kde mu odkazy necháva služba pre uzly."""

    def __init__(self, db, tabulka: str):
        self.db, self.tabulka = db, tabulka

    def daj(self, druh, kluc=""):
        r = self.db.jeden(f"SELECT udaj FROM {self.tabulka} WHERE druh=%s AND kluc=%s", druh, kluc)
        return r and json.loads(r["udaj"])

    def vsetky(self, druh) -> dict:
        return {r["kluc"]: json.loads(r["udaj"]) for r in self.db.riadky(
            f"SELECT kluc, udaj FROM {self.tabulka} WHERE druh=%s ORDER BY kluc", druh)}

    def uloz(self, druh, kluc, udaj, *, uzol="", den=""):
        self.db.zmen(f"REPLACE INTO {self.tabulka} (druh, kluc, uzol, den, udaj) VALUES (%s,%s,%s,%s,%s)", druh, kluc, uzol, den,
                     sk._json(udaj))

    def zmaz(self, druh, kluc=None):
        if kluc is None:
            self.db.zmen(f"DELETE FROM {self.tabulka} WHERE druh=%s", druh)
        else:
            self.db.zmen(f"DELETE FROM {self.tabulka} WHERE druh=%s AND kluc=%s", druh, kluc)

    def uprac(self, dnes: str):
        """Kto odišiel, po tom tu neostane nič."""
        self.db.zmen(f"DELETE FROM {self.tabulka} WHERE uzol<>'' AND uzol NOT IN (SELECT uzol FROM siet_preukazy)")
        for druh, dni in DRZI_DNI.items():
            self.db.zmen(f"DELETE FROM {self.tabulka} WHERE druh=%s AND den<>'' AND den<%s", druh, sk._minus_dni(dnes, dni))


# --- prepojovacie servery --------------------------------------------------------------------------------------------


def over_rele(stare, rele) -> None:
    """Domy prejdú na nový zoznam s vydaním, každý inokedy. Starý a nový preto musia mať dve spoločné relé, inak by sa časť
    domov nestretla. Výmena servera sú tak dve vydania: v prvom pribudne nový, až v druhom zmizne starý. `stare` je None pri
    prvom zozname."""
    stale = {r["adresa"]: r["prevadzkuje"] for r in rele if r["prevadzkuje"] != "dobrovolnik"}
    if len(stale) < 2 or set(stale.values()) == {"redimo"}:
        _chyba("rele", "Treba aspoň dve relé od nezávislých prevádzkovateľov, samotné Redimo nestačí. Relé dobrovoľníka sa "
               "neráta, dom ho použije len so súhlasom.")
    if stare is not None and len(stale.keys() & set(sp.vyber_rele(stare))) < 2:
        _chyba("rele", "S doterajším zoznamom by neostali dve spoločné relé a časť domov by sa nestretla. V tomto vydaní nové "
               "len pridajte, staré uberte až v ďalšom, keď ho majú všetci.")


# --- centrála --------------------------------------------------------------------------------------------------------


def kto_som(sklad, podpisovy: str):
    """Kód uzla, ktorého preukaz nesie tento podpisový kľúč, alebo None."""
    return next((r["uzol"] for r in sklad.db.riadky("SELECT uzol, preukaz FROM siet_preukazy ORDER BY seria DESC")
                 if json.loads(r["preukaz"])["podpisovy"] == podpisovy), None)


class Centrala:
    """`sklad` je sklad siete a jeho `uzol` kód centrály, `podpisy` je Podpisy alebo zásuvka k nim, `teraz` vráti čas v UTC.
    `verzia` je posledné vydanie, nesie ju tep. `zalozne` sú uzly záložnej centrály, ich preukaz sa obnovuje sám ako vlastný."""

    def __init__(self, sklad, podpisy, *, teraz, verzia=None, zalozne=()):
        sklad.navyse = sk.VSETKO            # centrála drží všetky úseky, preto ich vie aj prepočítať
        self.sklad, self.db, self.podpisy, self.teraz = sklad, sklad.db, podpisy, teraz
        self.verzia, self.zalozne = verzia, tuple(zalozne)
        self.udaje, self.schranka = Zaznamy(self.db, "centrala.udaje"), Zaznamy(self.db, "centrala_schranka")
        self._poziadavka = None

    @property
    def dnes(self) -> str:
        return self.teraz().date().isoformat()

    def _hodina(self, spat=timedelta()) -> str:
        return (self.teraz() - spat).strftime("%Y-%m-%dT%H:00:00Z")

    def retaz(self) -> list:
        """Všetky uzávierky, znova overené od hlavného kľúča."""
        tela = [json.loads(r["telo"]) for r in self.db.riadky("SELECT telo FROM siet_uzavierky ORDER BY cislo")]
        return uz.over_retaz(tela, uz.over_poverenia(self.sklad._poverenia(), self.sklad.hlavny)) if tela else []

    # --- smiem podpisovať? ---

    def _moje(self, s=None):
        """Poverenie, ktorým táto centrála vedie sieť od ďalšej uzávierky, alebo None."""
        s = s or self.podpisy.stav()
        p = pr.pracovny(self.sklad._vedenia(), self.sklad.posledna()["cislo"] + 1)
        return p if p and (p["uzol"], p["pracovny"]) == (self.sklad.uzol, s["pracovny"]) else None

    def _vydala_som(self, u, moje) -> bool:
        p = pr.pracovny(self.sklad._vedenia(), u["cislo"])
        return u["vydal"] == "centrala" and p is not None and (p["seria"], p["pracovny"]) == (moje["seria"], moje["pracovny"])

    def over_vedenie(self, rozhoduje: bool = True) -> dict:
        """Poverenie, alebo ChybaSiete, keď táto centrála práve podpisovať nesmie. Rozhodovať smie až od vlastnej uzávierky: po
        návrate ňou najprv nadviaže na to, čo bez nej spravila rada alebo iná centrála."""
        s, u = self.podpisy.stav(), self.sklad.posledna()
        moje = self._moje(s) or _chyba("nevedie", "Sieť teraz nevedie táto centrála, preto nič nepodpíše. Vedenie prevezme len "
                                       "na príkaz povereného človeka.")
        if s["posledna"] != (u["id"] or ""):
            _chyba("nedobehol", NEDOBEHOL)
        if rozhoduje and u["cislo"] and not self._vydala_som(u, moje):
            _chyba("odovzdanie", "Centrála sa práve vrátila a najprv nadviaže uzávierkou na to, čo rozhodla rada. Skúste to "
                   "o desať minút.")
        return moje

    def zaloz(self) -> dict:
        """Začiatok siete, raz a na príkaz človeka. Vráti prvú uzávierku."""
        self.sklad.obnov_koniec(self.sklad.uzol, None, (), zaklada_siet=True)
        self.podpisy.zaloz()
        return self.uzavierka()

    def prevezmi(self, poverenie) -> None:
        """Poverenie podpísané hlavným kľúčom je príkaz povereného človeka. Bez neho záložná centrála len drží kópiu."""
        pr.over_poverenie(poverenie, self.sklad.hlavny)
        if (poverenie["uzol"], poverenie["pracovny"]) != (self.sklad.uzol, self.podpisy.stav()["pracovny"]):
            _chyba("cudzie", "Poverenie je pre inú centrálu alebo iný pracovný kľúč.")
        n = self.sklad.posledna()["cislo"] + 1
        stara = max((t["cislo"] for t in self.sklad._tela_dozadu() if t["vydal"] == "centrala"), default=0)
        if not stara < poverenie["od_uzavierky"] <= n:      # inak by prestala platiť uzávierka, ktorú sieť už má
            _chyba("cislo", f"Poverenie platí od uzávierky {poverenie['od_uzavierky']}, sieť je pred číslom {n}. Podpíšte nové "
                   f"od {n}.")
        _prijmi(self.sklad.pridaj_poverenie(poverenie), "Poverenie")

    def _over_dvojnika(self, s, u) -> None:
        """Beží niekde druhá centrála s tými istými kľúčmi? Prezradí ju uzávierka alebo tep, ktoré tento podpisovač nepodpísal."""
        t, moje = self.sklad.tep(self.sklad.uzol), self._moje(s)
        cudzia = s["posledna"] is not None and s["posledna"] != (u["id"] or "") and moje and self._vydala_som(u, moje)
        if cudzia or t and t["cas"] > max(s["od"], (s["tep"] or {"cas": ""})["cas"]):
            _chyba("dvojnik", "S kľúčmi tejto centrály beží ešte jedna. Jednu z nich vypnite a podpisovač tej druhej "
                   "reštartujte. Dovtedy táto nič nepodpíše.")

    def dobehni(self, clovek: bool = False) -> None:
        """Dohodne sa so sieťou, kde je. Volá sa dookola: výzvu a odpovede nosí služba pre uzly schránkou, kým ich nie je dosť.
        S `clovek` stačí namiesto chýbajúcich potvrdení uzlov človek, ktorý ručí, že databáza nie je zo zálohy; radu, keď ju
        sieť má, nenahradí."""
        s, u = self.podpisy.stav(), self.sklad.posledna()
        self._over_dvojnika(s, u)
        if s["posledna"] == (u["id"] or ""):
            return
        if s["vyzva"] is None:                      # pribudla uzávierka rady, treba nové potvrdenie
            s = self.podpisy.znova()
        if self.schranka.daj("vyzva") != s["vyzva"]:
            self.schranka.zmaz("odpoved")
            self.schranka.uloz("vyzva", "", s["vyzva"])
        if not u["cislo"]:
            _chyba("nedobehol", "Databáza je prázdna, centrála čaká na uzávierky od uzlov. Novú sieť založí len príkaz človeka.")
        odpovede = [o for o in self.schranka.vsetky("odpoved").values() if self.sklad._odpoved_plati(
            self.sklad.uzol, s["vyzva"], o["potvrdenka"], o["hlavicka"])]
        if 2 * sum(o["potvrdenka"]["uzavierka"][0] > u["cislo"] for o in odpovede) > len(odpovede):
            _chyba("nedobehol", "Uzly poznajú novšiu uzávierku než táto databáza. Centrála ju najprv dobehne.")
        k = self.sklad._koniec(self.sklad.uzol)
        koniec = [k["cislo"], k["id"]] if k else [0, None]
        if (preco := self._koniec_dennika(s["vyzva"], odpovede)) and (
                not clovek or any(o["potvrdenka"]["cislo"] > koniec[0] for o in odpovede)):
            _chyba("nedobehol", preco)
        try:
            self.podpisy.dobehni(telo=json.loads(u["telo"]), koniec=koniec,
                                 vrcholy=[o["vrchol"] for o in odpovede if o["vrchol"]])
        except ChybaSiete as e:
            _chyba("nedobehol", str(e))
        for druh in ("vyzva", "odpoved"):
            self.schranka.zmaz(druh)
        rozpisany = self.udaje.daj("rozpisany")
        if rozpisany and rozpisany["hlavicka"]["cislo"] <= koniec[0]:       # zo zálohy, sieť ho už má
            self.udaje.zmaz("rozpisany")

    def _koniec_dennika(self, vyzva, odpovede):
        """None, keď uzly potvrdili, že náš denník končí tam, kde aj v databáze, inak veta prečo nie. Chybný dôkaz jedného z nich
        nesmie zastaviť všetko, preto sa skúsia všetky."""
        preco, dvojice = None, [(o["potvrdenka"], o["hlavicka"]) for o in odpovede]
        for dokaz in (*(o["dokaz"] for o in odpovede if o["dokaz"]), None):
            try:
                self.sklad.obnov_koniec(self.sklad.uzol, vyzva, dvojice, dokaz)
                return None
            except ChybaSiete as e:
                preco = preco or str(e)
        return preco

    # --- denník a požiadavky portálu ---

    def _napis(self, druh: str, polia: dict, **odpoved) -> dict:
        """Zápis do denníka centrály. Uloží sa skôr, než dostane podpis: po výpadku sa dokončí ten istý, druhý s jeho číslom
        nevznikne."""
        self.over_vedenie()
        self.sklad._pise = self.sklad.uzol          # kde denník končí, stráži podpisovač
        telo = zapis.nove_telo(polia)
        h = self.sklad.priprav(self.sklad.uzol, druh, telo, self._hodina())
        self.udaje.uloz("rozpisany", "", {"hlavicka": h, "telo": telo, "odpoved": odpoved, "poziadavka": self._poziadavka})
        return self.dokonci()

    def dokonci(self):
        """Dopíše zápis, ktorý ostal rozpísaný. None, keď taký nie je."""
        x = self.udaje.daj("rozpisany")
        if x is None:
            return None
        h = self.podpisy.zapis(hlavicka=x["hlavicka"], telo=x["telo"])
        with self.db.transakcia():
            v = self.sklad.vloz(h, x["telo"])
            _prijmi(v, "Zápis centrály")
            self.udaje.zmaz("rozpisany")
            von = self._hotovo({**x["odpoved"], "zapis": zapis.id_zapisu(h)}, x["poziadavka"])
        if v.telo == "chyba":                       # uzol z textu medzitým odišiel; na zápis bez textu by sa čakalo navždy
            self._poziadavka = None                 # jej odpoveď je už uložená
            self._napis("vymaz", {"zapis": von["zapis"], "dovod": "ziadost_osoby"})
        return von

    def _hotovo(self, odpoved: dict, poziadavka) -> dict:
        """Odpoveď sa uloží v tej istej transakcii ako jej účinok, preto opakovaná požiadavka nič nezopakuje."""
        if poziadavka:
            self.db.zmen("REPLACE INTO centrala.poziadavky (kluc, odtlacok, kto, den, odpoved) VALUES (%s,%s,%s,%s,%s)",
                         *poziadavka, self.dnes, sk._json(odpoved))
        return odpoved

    def raz(self, kluc: str, co: list, kto: str, praca) -> dict:
        """Prevedie `praca()` pre požiadavku s jedinečným kľúčom najviac raz, inak vráti pôvodnú odpoveď. `co` je celá požiadavka,
        `kto` rola a náhodné číslo človeka v portáli. Kľúč s iným obsahom je chyba."""
        self.dokonci()
        odtlacok = proto.odtlacok([kluc, co])
        r = self.db.jeden("SELECT odtlacok, odpoved FROM centrala.poziadavky WHERE kluc=%s", kluc)
        if r and (r["odtlacok"] != odtlacok or r["odpoved"] is None):
            _chyba("poziadavka", "Kľúč požiadavky už patrí inej alebo dávno vybavenej. Pošlite ju s novým kľúčom.")
        if r:
            return json.loads(r["odpoved"])
        self.over_vedenie()
        self._poziadavka = [kluc, odtlacok, kto]
        try:
            praca()
        finally:
            self._poziadavka = None
        # Zápis mohol medzitým dokončiť `kolo`, odpoveď je preto tá uložená.
        return json.loads(self.db.jeden("SELECT odpoved FROM centrala.poziadavky WHERE kluc=%s", kluc)["odpoved"])

    # --- preukazy ---

    def _posledny_preukaz(self, uzol) -> dict:
        serie = self.sklad._preukazy(uzol)
        return json.loads(serie[-1]["preukaz"]) if serie else _chyba("nenajdene", "Taký uzol v sieti nie je.")

    def _podpisany(self, z, stary, *, hlas, rada, od, plati_do=None) -> dict:
        p = pr.vydaj(z, uzol=stary["uzol"] if stary else pr.novy_kod_uzla(), seria=stary["seria"] + 1 if stary else 1,
                     od_uzavierky=max(od, stary["od_uzavierky"] if stary else 0), hlas=hlas, rada=rada,
                     plati_do=plati_do or pr.posun_mesiace(self.dnes, PLATNOST_MESIACOV))
        return self.podpisy.preukaz(preukaz=p)

    def _vydaj(self, z, stary, *, hlas, rada, od, plati_do=None, vloz=True) -> dict:
        p = self._podpisany(z, stary, hlas=hlas, rada=rada, od=od, plati_do=plati_do)
        with self.db.transakcia():
            if vloz:
                _prijmi(self.sklad.pridaj_preukaz(p), "Preukaz")
            return self._hotovo({"preukaz": p, "podpise_uzol": not vloz}, self._poziadavka)

    def _od(self, moje) -> int:
        return max(self.sklad.posledna()["cislo"], moje["od_uzavierky"])

    def vydaj_preukaz(self, ziadost, vyzva: str, hlas: bool, schvalil: bool = False) -> dict:
        """Preukaz zo žiadosti podpísanej všetkými tromi kľúčmi. `vyzva` je náhodná hodnota, ktorú uzlu dal portál po prihlásení
        majiteľa. Nový podpisový alebo sieťový kľúč musí uzol potvrdiť aj sám starým alebo obnovovacím, centrála mu ho nevie
        vnútiť: taký preukaz (`podpise_uzol`) ešte podpíše a do siete ho pošle on. Dom vylúčený za zneužitie vráti len
        schvaľovateľ (`schvalil`)."""
        moje = self.over_vedenie()
        pr.over_ziadost(ziadost, vyzva)
        kde = {r["uzol"] for k in pr.TRI_KLUCE for r in self.db.riadky(
            "SELECT uzol FROM siet_preukazy WHERE INSTR(preukaz, %s)>0", ziadost[k])}
        if ziadost["uzol"] is None:
            if schvalil:
                _chyba("tvar", "Pri vrátení domu musí žiadosť obsahovať jeho kód uzla.")
            # Jediný zhodný kľúč ešte nedokazuje, čí je dom. O výluke sa dozvie len ten, kto má jeho obnovovací kľúč.
            self._nie_vylucene([u for u in sorted(kde) if self._posledny_preukaz(u)["obnovovaci"] == ziadost["obnovovaci"]], False)
            if not kde:
                return self._vydaj(ziadost, None, hlas=hlas, rada=False, od=self._od(moje))
            p = self._posledny_preukaz(min(kde))    # žiadosť už prešla, len sa stratila odpoveď
            if len(kde) == 1 and all(p[k] == ziadost[k] for k in (*pr.TRI_KLUCE, "prezyvka", "uschova")) and p["hlas"] is hlas:
                return self._hotovo({"preukaz": p, "podpise_uzol": False}, self._poziadavka)
            _chyba("kluce", "Niektorý z týchto kľúčov už v sieti je. Uzol si vytvorí nové.")
        stary = self._posledny_preukaz(ziadost["uzol"])
        if kde - {ziadost["uzol"]} or ziadost["obnovovaci"] != stary["obnovovaci"]:
            _chyba("kluce", "Niektorý z kľúčov patrí inému uzlu alebo sa mení obnovovací kľúč. Taký preukaz by sieť neprijala.")
        self._nie_vylucene([stary["uzol"]], schvalil)       # až teraz: s cudzími kľúčmi sa o stave domu nič nedozvie
        vymena = any(ziadost[k] != stary[k] for k in ("podpisovy", "sietovy"))
        self._smie_hlas(stary, hlas)
        stary = self._nad_zrusenim(stary, moje)
        # Doterajším kľúčom uzol dopíše dnešok. Keď už neplatí, nový preukaz platí hneď.
        od = self._od(moje) + (vymena and self.sklad.preukaz(stary["uzol"]) is not None)
        rada = stary["rada"] and stary["plati_do"] > self.dnes          # nový kľúč spôsobilosť neberie ani nepredĺži
        return self._vydaj(ziadost, stary, hlas=hlas, rada=rada, od=od, plati_do=stary["plati_do"] if rada else None,
                           vloz=not vymena)

    def _dalsia_seria(self, stary, *, hlas, rada, **kw) -> dict:
        """Ďalší preukaz bez zmeny kľúčov. Uzol pri ňom nič nepodpisuje, obnovovací kľúč teda netreba hľadať každý rok."""
        moje = self.over_vedenie()
        if self._zruseny(stary):
            _chyba("zruseny", "Preukaz je zrušený. Nový vznikne len zo žiadosti, ktorú uzol podpíše všetkými tromi kľúčmi.")
        z = {k: stary[k] for k in (*pr.TRI_KLUCE, "uzol", "uschova", "prezyvka")}
        return self._vydaj(z, stary, hlas=hlas, rada=rada, od=self._od(moje), **kw)

    def _zruseny(self, p) -> bool:
        return any(z["seria"] >= p["seria"] for z in self.sklad._zrusenia(p["uzol"]))

    def _vylucene(self, uzol) -> bool:
        """Vylúčila sieť uzol za zneužitie? Rozhoduje denník: zápis `zrusenie` s dôvodom `zneuzitie`, ktorý napísala terajšia
        alebo bývalá centrála a ktorého pokyn pokrýva poslednú sériu uzla. Pokyn v sklade rozhodnúť nemôže, tú istú sériu mohol
        skôr zrušiť aj majiteľ, a nezáleží ani na tom, kto sieť vedie teraz. Ďalšie zrušenie s iným dôvodom zneužitie nezmaže,
        inak by si ho vylúčený majiteľ zmenil sám. Keď centrála preukaz zrušila, ale jej zápis s dôvodom chýba, platí áno:
        o návrate rozhodne človek. Zrušenie obnovovacím kľúčom bez zápisu centrály je rozhodnutie majiteľa, nie vylúčenie."""
        seria, zapisane = self._posledny_preukaz(uzol)["seria"], self._zrusila_centrala(uzol)
        if any(t["dovod"] == "zneuzitie" and t["pokyn"]["seria"] >= seria for t in zapisane):
            return True
        kluce, znamy = [v["pracovny"] for v in self.sklad._vedenia()], [t["pokyn"] for t in zapisane]
        return any(z["podpisal"] == "centrala" and z not in znamy and any(pr.over_pokyn(z, k) for k in kluce)
                   for z in (json.loads(r["pokyn"]) for r in self.sklad._zrusenia(uzol) if r["seria"] >= seria))

    def _zrusila_centrala(self, uzol) -> list:
        """Telá zápisov, ktorými preukaz uzla zrušila terajšia alebo bývalá centrála."""
        centraly = self.sklad.centraly()
        return [t for h, t in ve._zapisy(self.sklad, "zrusenie") if h["uzol"] in centraly and t["pokyn"]["uzol"] == uzol]

    def _nie_vylucene(self, uzly, schvalil: bool) -> None:
        if not schvalil and any(self._vylucene(u) for u in uzly):
            _chyba("zruseny", VYLUCENY)

    def _nad_zrusenim(self, stary, moje) -> dict:
        """Vylúčenie zruší aj sériu nad poslednou (`zrus`), nový preukaz preto musí byť ešte vyššie. Tú sériu najprv zaplní kópia
        doterajšieho preukazu, ktorú zrušenie tiež pokrýva. Opakovaná požiadavka ju už nájde v sklade a druhú nevydá."""
        zrusene = [r["seria"] for r in self.sklad._zrusenia(stary["uzol"])]
        zrusene += [t["pokyn"]["seria"] for t in self._zrusila_centrala(stary["uzol"])]      # pokyn mohol v sklade chýbať
        if max(zrusene, default=0) <= stary["seria"]:
            return stary
        p = self._podpisany(stary, stary, hlas=stary["hlas"], rada=stary["rada"], od=self._od(moje), plati_do=stary["plati_do"])
        _prijmi(self.sklad.pridaj_preukaz(p), "Preukaz")
        return p

    def _smie_hlas(self, stary, hlas):
        """Dom, ktorý vstúpil bez hlasu, ho dostane až po prvom prijatom príspevku. Účet si založí ktokoľvek a koľkokrát chce,
        príspevok posúdi človek."""
        if hlas and not stary["hlas"] and not self.prijatych(stary["uzol"]):
            _chyba("podmienky", "Hlas dostane dom po prvom prijatom príspevku. Skôr mu ho smie dať len schvaľovateľ.")

    def prijatych(self, uzol) -> int:
        """Koľko príspevkov uzla prijali do spoločnej knižnice alebo vydania, podľa poslednej uzávierky."""
        return sum(b["dovod"] == "prijaty" for b in (self.udaje.daj("hodnotenie", uzol) or {"body": []})["body"])

    def obnov(self, uzol: str, hlas: bool, schvalil: bool = False) -> dict:
        """Obnova na ďalší rok, najskôr šesťdesiat dní vopred. `schvalil`: o hlase rozhodol schvaľovateľ, lebo majiteľa pozná
        alebo hlas presúva z iného jeho domu."""
        stary = self._posledny_preukaz(uzol)
        if not schvalil:
            self._smie_hlas(stary, hlas)
        if stary["rada"]:
            _chyba("posudit", "Uzol je spôsobilý do rady a to sa pri obnove posudzuje znova. Rozhodne schvaľovateľ, preukaz sa "
                   "obnoví s tým.")
        if stary["hlas"] is hlas and stary["plati_do"] > self._koniec_o(OBNOVA_DNI) and not self._zruseny(stary):
            _chyba("skoro", f"Preukaz platí do {stary['plati_do']}, obnoví sa najskôr {OBNOVA_DNI} dní vopred.")
        return self._dalsia_seria(stary, hlas=hlas, rada=False)

    def _koniec_o(self, dni: int) -> str:
        return sk._minus_dni(self.dnes, -dni)

    def sposobilost(self, uzol: str, uznat: bool) -> dict:
        """Uzná alebo odoberie spôsobilosť do rady a preukaz pritom obnoví na rok. Činnosť a príspevky overí centrála, zvyšok
        človek."""
        stary = self._posledny_preukaz(uzol)
        if uznat:
            h, prva = self.udaje.daj("hodnotenie", uzol) or {"body": [], "cinnych": 0}, self.sklad._uzavierka(1)
            treba = min(ra.ROK, ho.mesiacov(prva["den"], self.dnes) if prva else 0)
            prijatych = self.prijatych(uzol)
            if not stary["hlas"] or prijatych < 3 or h["cinnych"] < treba:
                _chyba("podmienky", f"Do rady treba hlas, tri prijaté príspevky a {treba} činných mesiacov. Tento uzol má "
                       f"{prijatych} prijatých a {h['cinnych']} mesiacov.")
        return self._dalsia_seria(stary, hlas=stary["hlas"], rada=uznat)

    def zrus(self, uzol: str, dovod: str) -> dict:
        """Od najbližšej uzávierky preukaz neplatí. Dôvod vidia ostatní len ako druh zo zoznamu. Vylúčenie za zneužitie zruší aj
        ďalšiu sériu: tú mohla centrála podpísať pri výmene kľúčov a čaká na podpis uzla (`podpise_uzol`). Sieť by ju prijala,
        lebo nadväzuje na zrušenú a sama zrušená nie je, a vylúčený dom by sa ňou vrátil."""
        self.over_vedenie()
        stary, od = self._posledny_preukaz(uzol), self.sklad.posledna()["cislo"] + 1
        pokyn = self.podpisy.zrusenie(uzol=uzol, seria=stary["seria"] + (dovod == "zneuzitie"), od_uzavierky=od)
        return self._napis("zrusenie", {"pokyn": pokyn, "dovod": dovod}, od_uzavierky=od)

    def odchod(self, uzol: str) -> dict:
        """Zmaže uzol v celej sieti na žiadosť majiteľa, ktorého overil portál. Vrátiť sa to nedá."""
        self.over_vedenie()
        stary, n = self._posledny_preukaz(uzol), self.sklad.posledna()["cislo"]
        if uzol in self.sklad.centraly():
            _chyba("centrala", "Uzol, ktorý sieť vedie alebo viedol, sa nezmaže. Zmizli by s ním rozhodnutia o všetkých.")
        pokyn = self.podpisy.odchod(uzol=uzol, obnovovaci=stary["obnovovaci"], uzavierka=n)
        with self.db.transakcia():
            _prijmi(self.sklad.prijmi_odchod(pokyn), "Pokyn na odchod")
            self.db.zmen("UPDATE centrala.poziadavky SET odpoved=NULL WHERE INSTR(odpoved, %s)>0", uzol)
            self._zabudni_odidenych()
            return self._hotovo({"uzavierka": n + 1, "spracovane_do": self._koniec_o(2)}, self._poziadavka)

    def _zabudni_odidenych(self):
        for t in (self.udaje, self.schranka):
            t.uprac(self.dnes)
        for id in self.udaje.vsetky("nahlasenie"):
            if not (z := self.sklad.daj([id])) or z[0][1] is None:      # text už zmazal autor alebo skoršie rozhodnutie
                self.udaje.zmaz("nahlasenie", id)
        x = self.udaje.daj("tabulka")
        if x and (prec := [u for u in x["tabulka"]["uzly"] if not self.sklad._preukazy(u)]):
            for u in prec:
                x["tabulka"] = us.tabulka_bez(x["tabulka"], u)
            self.udaje.uloz("tabulka", "", x)

    def vydaj_znova(self, po: int) -> tuple:
        """Po zneužití pracovného kľúča (poverenie so `stare_plati` nie) neplatí žiadny preukaz, ktorý ním centrála vydala. Vydajú
        sa znova tie, ktoré boli vydané pred uzávierkou `po` a pri nej platili; čo pribudlo neskôr, mohol vydať zlodej a posúdi
        to človek. Vráti (obnovené, na posúdenie)."""
        self.over_vedenie()
        u, von, bokom = self.sklad._uzavierka(po) or _chyba("nenajdene", "Takú uzávierku sieť nemá."), [], []
        for uzol in [r["uzol"] for r in self.db.riadky("SELECT DISTINCT uzol FROM siet_preukazy ORDER BY uzol")]:
            if self.sklad.preukaz(uzol) is not None:
                continue
            serie = [json.loads(r["preukaz"]) for r in self.sklad._preukazy(uzol)]
            dobry = pr.platny([p for p in serie if p["od_uzavierky"] < po], (), po, u["den"], u["vydal"] == "rada")
            if dobry is None or self._zruseny(serie[-1]):       # čo bolo zrušené, ostane zrušené
                bokom.append(uzol)
                continue
            self._dalsia_seria(serie[-1], hlas=dobry["hlas"], rada=dobry["rada"],
                               plati_do=max(dobry["plati_do"], self._koniec_o(OBNOVA_DNI)))
            von.append(uzol)
        return von, bokom

    def obnov_preukazy(self) -> None:
        """Vlastný preukaz a preukaz záložnej centrály, aby nevypršal bez povšimnutia. Vlastný aj po prevzatí vedenia: doterajší
        podpísal iný pracovný kľúč a do ďalšieho vydania patrí taký, ktorý si dom overí z poverenia."""
        moj = self.podpisy.stav()["pracovny"]
        for uzol in (self.sklad.uzol, *self.zalozne):
            p = self._posledny_preukaz(uzol)
            if p["plati_do"] <= self._koniec_o(OBNOVA_DNI) or uzol == self.sklad.uzol and not pr.podpisal(p, moj):
                self._dalsia_seria(p, hlas=p["hlas"], rada=p["rada"])

    # --- rozhodnutia ľudí ---

    def _s_textom(self, id: str, druhy) -> tuple:
        r = self.sklad._zapis(id)
        t = r and r["druh"] in druhy and r["stav"] != "caka" and self.sklad.daj([id])[0][1]
        return (r, t) if t else _chyba("nenajdene", "Taký zápis v sieti nie je, alebo jeho text už niekto zmazal.")

    def _rozhodnutie(self, vec, uzol, vysledok, dovod) -> dict:
        return self._napis("rozhodnutie", {"vec": vec, "uzol": uzol, "hlasy": [], "vysledok": vysledok, "dovod": dovod})

    def rozhodni(self, prispevok: str, vysledok: str, dovod) -> dict:
        """Prijme alebo vráti poznatok, odporúčanie či riešenie. Uvádza sa vždy zápis aj autor: ten istý balík môže ponúkať aj
        niekto, kto ho len skopíroval. Dôvod `pomohlo` je uznanie, že po riešení trápenie domov kleslo; dá sa len, keď to
        ukázalo meranie."""
        r, _ = self._s_textom(prispevok, ho.PRISPEVKY)
        if vysledok == "vratit" and dovod is None:
            _chyba("dovod", "Vrátený príspevok musí mať dôvod, autor ho dostane.")
        if vysledok == "prijat" and dovod not in (None, "bezpecnost", "pomohlo"):
            _chyba("dovod", "Pri prijatí sa dôvod uvádza len vtedy, keď mal príspevok bezpečnostný nález alebo domom merateľne "
                   "pomohol.")
        if vysledok == "prijat" and r["druh"] == "riesenie" and dovod != "bezpecnost":
            self._over_ucinok(prispevok, dovod)
        elif dovod == "pomohlo":
            _chyba("dovod", "Účinok sa meria len pri riešení.")
        return self._rozhodnutie(prispevok, r["uzol"], {"prijat": "prijate", "vratit": "vratene"}[vysledok], dovod)

    def _over_ucinok(self, prispevok, dovod) -> None:
        if ci.rieseny_ciel(self.sklad, prispevok)[2] is None and dovod is None:
            return                                  # riešenie nie je z cieľov, nie je čo merať
        u = ci.ucinok(self.sklad, prispevok)
        if u.vysledok == "uskodilo":
            _chyba("ucinok", "V domoch, ktoré riešenie skúšali, začalo niečo trápiť viac ľudí než predtým. Vráťte ho autorovi.")
        if dovod == "pomohlo" and u.vysledok != "pomohlo":
            _chyba("ucinok", f"Meranie zatiaľ nepotvrdilo, že riešenie pomohlo (skúšalo ho {u.skusalo} domov, ktoré to trápilo). "
                   "Počkajte na ďalšie hlásenia.")

    def urci_ciele(self) -> None:
        """Raz za obdobie zverejní, čo domy trápi najviac. Keď hlásení ešte nie je dosť, nezapíše nič."""
        plati, n = ci.platne(self.sklad), self.sklad.posledna()["cislo"]
        if (plati is None or n - plati[0] >= ci.OBDOBIE) and (polia := ci.navrh(ci.stav(self.sklad))):
            self._napis("ciele", polia)

    def vymaz(self, id: str, dovod: str) -> dict:
        """Zmaže text jedného zápisu všade."""
        self._s_textom(id, MAZATELNE)
        return self._napis("vymaz", {"zapis": id, "dovod": dovod})

    def nahlas(self, id: str, dovod: str) -> dict:
        """Nahlásený obsah čaká na človeka v portáli. Nahlásiť ho smie aj ten, kto v sieti nie je; kto to bol, vie len portál."""
        r, _ = self._s_textom(id, MAZATELNE)
        x = self.udaje.daj("nahlasenie", id) or {"dovody": [], "kolko": 0, "od": self.dnes}
        with self.db.transakcia():
            self.udaje.uloz("nahlasenie", id, {**x, "dovody": sorted({*x["dovody"], dovod}), "kolko": x["kolko"] + 1},
                            uzol=r["uzol"])
            return self._hotovo({"prijate": True}, self._poziadavka)

    def vybav_nahlasenie(self, id: str, odstranit: bool, dovod) -> dict:
        if self.udaje.daj("nahlasenie", id) is None:
            _chyba("nenajdene", "Také nahlásenie na vybavenie nečaká.")
        if odstranit and dovod is None:
            _chyba("dovod", "Odstránený obsah musí mať dôvod.")
        von = self.vymaz(id, dovod) if odstranit else None
        with self.db.transakcia():
            self.udaje.zmaz("nahlasenie", id)
            return von or self._hotovo({"ponechane": True}, self._poziadavka)

    def oznac_vetvu(self, vetva: str, vydanie, vysledok: str, dovod) -> dict:
        """Vetvu alebo jedno jej vydanie stiahne z ponuky, alebo ju vráti (`obnovene`). Domom, ktoré ju majú, to povie ich vlastný
        uzol."""
        r, _ = self._s_textom(vetva, ("vetva",))
        if vysledok != "obnovene" and dovod is None:
            _chyba("dovod", "Stiahnutá vetva musí mať dôvod.")
        return self._rozhodnutie(vydanie or vetva, r["uzol"], vysledok, dovod)

    def vybav_namietku(self, id: str, uznat: bool) -> dict:
        r, t = self._s_textom(id, ("preveruje",))
        if t["zapis"] == ho.VEC_BEZ_HODNOTENIA:
            _chyba("nenajdene", "Toto nie je námietka, uzol si len neželá hodnotenie.")
        return self._rozhodnutie(t["zapis"], r["uzol"], "uznane" if uznat else "zamietnute", None)

    # --- hlavné vydanie ---

    def _vydanie(self, verzia: str):
        """Odtlačok súpisu hlavného vydania, ktoré centrála oznámila, alebo None."""
        return next((t["odtlacok"] for h, t in ve._zapisy(self.sklad, "vydanie") if (t["vetva"], t["verzia"]) == (None, verzia)
                     and h["uzol"] == self.sklad.centrala(h["uzavierka"][0])), None)

    def oznam_vydanie(self, verzia: str, odtlacok: str, zmeny: list) -> dict:
        """Od tohto zápisu ho domy nasadzujú postupne, podľa toho, ako sa darí ostatným (`vydanie.smie`)."""
        self.dokonci()
        if self._vydanie(verzia):
            _chyba("zname", f"Vydanie {verzia} už sieť pozná.")
        return self._napis("vydanie", {"vetva": None, "verzia": verzia, "odtlacok": odtlacok, "zmeny": zmeny, "podpisy": []})

    def rozhodni_o_vydani(self, verzia: str, dovod=None) -> dict:
        """S dôvodom vydanie všade zastaví, bez neho ho pustí ďalej, aj keď sa pre poruchy zastavilo samo."""
        self.dokonci()
        odtlacok = self._vydanie(verzia) or _chyba("nenajdene", f"O vydaní {verzia} sieť nevie.")
        return self._rozhodnutie(odtlacok, None, "pozastavene" if dovod else "obnovene", dovod)

    # --- čo rozhodla rada ---

    def _rozhodnutia_centraly(self) -> list:
        return [(h, t) for h, t in ve._zapisy(self.sklad, "rozhodnutie")
                if h["uzol"] == self.sklad.centrala(h["uzavierka"][0])]

    def rozhodnutia_rady(self, retaz=None) -> list:
        """Čo rada prijala počas ticha a uzávierka centrály to ešte nepotvrdila ani nezrušila. `volba` je rozhodnutie človeka,
        ktoré na ňu čaká."""
        retaz = self.retaz() if retaz is None else retaz
        navrhy = {zapis.id_zapisu(h): t for h, t in ve._zapisy(self.sklad, "navrh")}
        volby = {t["vec"]: (h["uzavierka"][0], t["vysledok"]) for h, t in self._rozhodnutia_centraly()}
        stav, von = uz.stav_rozhodnuti(retaz), []
        for i, c in enumerate(retaz):
            navrat = next((x.telo["den"] for x in retaz[i:] if x.telo["vydal"] == "centrala"), self.dnes)
            for h in c.telo["hlasovania"] if c.telo["vydal"] == "rada" else ():
                if h["vysledok"] != "prijate" or stav[h["navrh"]] != "plati":
                    continue
                t = navrhy.get(h["navrh"])          # autor návrhu mohol odísť, potom je vecou sám návrh
                vec = t["odtlacok"] if t else h["navrh"]
                kedy, vysledok = volby.get(vec, (0, None))
                volba = {"prijate": "potvrdit", "zrusene": "zrusit"}.get(vysledok) if kedy >= c.cislo else None
                von.append({"navrh": h["navrh"], "druh": t and t["vec"], "vec": vec, "uzavierka": c.cislo, "den": c.telo["den"],
                            "za": h["za"], "proti": h["proti"], "do": sk._minus_dni(navrat, -POTVRDIT_DNI), "volba": volba})
        return von

    def rozhodni_o_rade(self, navrh: str, potvrdit: bool, dovod) -> dict:
        """Potvrdí alebo s dôvodom zruší rozhodnutie rady. Zápis platí hneď, reťaz uzávierok ho uzná najbližšou. Vlastné
        rozhodnutie centrály podrží autorovi body, aj keby ten, kto vec navrhol, zo siete odišiel."""
        self.over_vedenie()
        x = next((x for x in self.rozhodnutia_rady() if x["navrh"] == navrh), None) or _chyba(
            "nenajdene", "Také rozhodnutie rady na potvrdenie nečaká.")
        if not potvrdit and dovod is None:
            _chyba("dovod", "Zrušené rozhodnutie rady musí mať dôvod.")
        autori = {r["uzol"] for r in self.db.riadky("SELECT uzol FROM siet_odkazy WHERE druh='balik' AND hodnota=%s UNION "
                                                    "SELECT uzol FROM siet_zapisy WHERE id=%s", x["vec"], x["vec"])}
        return self._rozhodnutie(x["vec"], autori.pop() if len(autori) == 1 else None, "prijate" if potvrdit else "zrusene",
                                 None if potvrdit else dovod)

    def _odovzdanie(self, retaz) -> list:
        """Do uzávierky: čo z rozhodnutí rady človek potvrdil alebo zrušil a čo centrála rozhodla sama v oddelenej časti siete."""
        volby = {v: [x["navrh"] for x in self.rozhodnutia_rady(retaz) if x["volba"] == v] for v in ("potvrdit", "zrusit")}
        uvedene = {h["hlasovanie"] for c in retaz for h in c.telo["hlasovania"]}
        vlastne = {zapis.id_zapisu(h) for h, _ in self._rozhodnutia_centraly() if h["uzol"] == self.sklad.uzol
                   and (u := self.sklad._uzavierka(h["uzavierka"][0])) and u["id"] != h["uzavierka"][1]}
        return uz.odovzdavacia(retaz, potvrdene=volby["potvrdit"], zrusene=volby["zrusit"], vlastne=vlastne - uvedene)

    # --- každých desať minút ---

    def kolo(self) -> list:
        """Čo treba práve teraz. Medzi behmi nič nedrží, preto ho smie kedykoľvek prerušiť aj výpadok prúdu. Vráti vety pre
        človeka a nechá ich aj pre prehľad."""
        vety = self._kolo()
        self.udaje.uloz("kolo", "", {"cas": self.teraz().strftime("%Y-%m-%dT%H:%M:%SZ"), "vety": vety})
        return vety

    def _kolo(self) -> list:
        self._zabudni_odidenych()
        self.db.zmen("UPDATE centrala.poziadavky SET odpoved=NULL WHERE den<%s", sk._minus_dni(self.dnes, ODPOVEDE_DNI))
        self._zber()
        if self._moje() is None:
            return ["Sieť vedie iná centrála, táto len drží kópiu."]
        vety = []
        for praca in (self._dokonci_uzavierku, self.dobehni, self.uzavierka, self.obnov_preukazy, self.dokonci, self.urci_ciele,
                      self.posli_tep):
            try:
                if (t := praca()) and "cislo" in t:
                    vety.append(f"Uzávierka {t['cislo']} z {t['den']} je v sieti.")
            except ChybaSiete as e:
                return [*vety, str(e)]
        return vety

    def _zber(self) -> None:
        """Tepy a týždenné kľúče kandidátov rady a obnovovacie kľúče nových uzlov, aby sa ich odchod dal neskôr overiť."""
        uzly, znacky = self.sklad.uzly(), {r["znacka"] for r in self.db.riadky("SELECT znacka FROM siet_znacky")}
        zname = self.udaje.vsetky("obnovovaci")
        for r in self.db.riadky("SELECT znacka, preukaz FROM siet_preukazy WHERE seria=1"):
            p = json.loads(r["preukaz"])
            if r["znacka"] not in zname and self.sklad._kto_vydal(p)[0] and r["znacka"] == pr.znacka(p["uzol"], p["obnovovaci"]):
                self.udaje.uloz("obnovovaci", r["znacka"], p["obnovovaci"])
        uvedene = {z for t in self.sklad._tela_dozadu() for z in t["odchody"]}
        for znacka in set(zname) & znacky & uvedene:
            self.udaje.zmaz("obnovovaci", znacka)
        kandidati = {u: p for u, p in uzly.items() if p["rada"]}
        for r in self.db.riadky("SELECT uzol, tep FROM siet_tepy"):
            t, p = json.loads(r["tep"]), kandidati.get(r["uzol"])
            if p and zapis.over_spravu("tep", t, p["sietovy"]):
                self.udaje.uloz("tep", f"{r['uzol']} {t['cas'][:10]}", t, uzol=r["uzol"], den=t["cas"][:10])
        for c in self.schranka.vsetky("clenstvo").values():
            p = kandidati.get(c.get("uzol")) if isinstance(c, dict) else None
            if p and uz.over_clenstvo(c, p["podpisovy"], c.get("uzavierka")) and self._pozna(c["uzavierka"]):
                self.udaje.uloz("clenstvo", c["tyzdenny"], c, uzol=c["uzol"], den=self.dnes)
        self.schranka.zmaz("clenstvo")

    def _pozna(self, vrchol) -> bool:
        u = self.sklad._uzavierka(vrchol[0])
        return u is not None and u["id"] == vrchol[1]

    def posli_tep(self) -> None:
        """„Žijem“, len kým centrála naozaj uzatvára. Tep polomŕtvej by rade bránil prevziať vedenie a sieť by stála."""
        u, stary = self.sklad.posledna(), self.sklad.tep(self.sklad.uzol)
        if u["den"] < sk._minus_dni(self.dnes, 1):
            _chyba("uzavierka", "Dnešná ani včerajšia uzávierka nevyšla, centrála preto o sebe nedá vedieť a po dni smie "
                   "prevziať vedenie rada.")
        if stary and stary["uzavierka"] == [u["cislo"], u["id"]] and stary["cas"] > self._hodina(TEP_PO):
            return
        if not proto.VERZIA(self.verzia):
            _chyba("verzia", "Tep potrebuje číslo posledného vydania. Doplňte ho do nastavenia centrály.")
        t = self.podpisy.tep(uzol=self.sklad.uzol, verzia=self.verzia, uzavierka=[u["cislo"], u["id"]], cas=self._hodina())
        _prijmi(self.sklad.vloz_tep(t, self.teraz()), "Tep")

    def skontroluj_baliky(self, hlavna, karantena, kontrola, najviac: int = 20) -> None:
        """Balíky riešení rozbalí v karanténe a zapíše, čo menia, alebo prečo neprešli. Kód z nich sa nikdy nespustí. Balík nad
        verziou, ktorú centrála ešte nemá, skúsi znova až po ďalšej."""
        hotove, verzia = self.udaje.vsetky("balik"), pn.riadok(hlavna, "rev-parse", "refs/heads/main")
        for h, t in ve._zapisy(self.sklad, "riesenie"):
            i = zapis.id_zapisu(h)
            if not najviac or i in hotove and hotove[i].get("skusene", verzia) == verzia or (
                    obsah := self.sklad.balik(t["odtlacok"])) is None:
                continue
            m, najviac = _ZAKLAD_BALIKA.match(obsah), najviac - 1
            zaklad = m[1].decode("ascii") if m else ""
            try:
                p = pn.prijmi(hlavna, karantena, obsah, t["odtlacok"], zaklad, h["uzol"], kontrola)
                x = {"kod": None, "zaklad": zaklad, "zapis": p.zapis, "subory": [list(s) for s in p.subory]}
            except ChybaSiete as e:
                x = {"kod": e.dovod, "veta": str(e), **({"skusene": verzia} if e.dovod == "zaklad" else {})}
            except (ValueError, LookupError):       # cudzie bajty, na ktoré kontrola nemyslela, nesmú zdržať ostatné
                x = {"kod": "tvar", "veta": "Balík ponuky sa nedá prečítať."}
            self.udaje.uloz("balik", i, x, uzol=h["uzol"])

    # --- denná uzávierka ---

    def uzavierka(self):
        """Dnešná uzávierka, alebo None, keď už je. Po návrate z ticha vyjde hneď, nech je hocikoľko hodín."""
        moje, u = self.over_vedenie(rozhoduje=False), self.sklad.posledna()
        if u["cislo"] and self._vydala_som(u, moje) and u["den"] >= self.dnes:
            return None
        x = self.udaje.daj("uzavierka")
        if x is None or (x["telo"]["predosla"], x["seria"]) != (u["id"], moje["seria"]):
            self.udaje.uloz("uzavierka", "", self._spocitaj(moje))
        return self._dokonci_uzavierku(podpisana=False)

    def _dokonci_uzavierku(self, podpisana: bool = True):
        """Podpíše a zapíše rozpísanú uzávierku. Uložila sa pred podpisom, po výpadku sa preto pokračuje v tej istej; inú s tým
        istým číslom by podpisovač odmietol. S `podpisana` len vtedy, keď podpis už má."""
        x, u = self.udaje.daj("uzavierka"), self.sklad.posledna()
        if x is None or x["telo"]["predosla"] != u["id"]:
            return None
        telo, n, id = x["telo"], x["telo"]["cislo"], zapis.id_uzavierky(x["telo"])
        if podpisana and self.podpisy.stav()["posledna"] != id:
            return None
        retaz, poverenia = self.retaz(), self.sklad._poverenia()
        t = uz.pridaj_podpisy(telo, [self.podpisy.uzavierka(telo=telo)])
        uz.over_dalsiu(retaz[-1], t, poverenia) if retaz else uz.over_prvu(t, poverenia)
        suhrny = dict(x["suhrny"])
        with self.db.transakcia():
            if x["tabulka"] is not None:            # aj z nej sa pri prvom delení siete určia výbory
                self.sklad.pridaj_zoznam(id, "tabulka", x["tabulka"], vlastny=True)
                self.udaje.uloz("tabulka", "", {"cislo": n, "tabulka": x["tabulka"]})
            _prijmi(self.sklad.pridaj_uzavierku(t, self.dnes), "Uzávierku")
            if x["listy"]:
                _prijmi(self.sklad.pridaj_listy(n, x["listy"]), "Strom uzávierky")
            for usek, s in suhrny.items():
                _prijmi(self.sklad.pridaj_suhrn(s, [], us.cesta_useku(suhrny, s["bity"], usek)), "Súhrn úseku")
            if x["katalog"] is not None:
                self.sklad.vlastny_katalog(x["katalog"])
            self.udaje.zmaz("uzavierka")
        return t

    def _spocitaj(self, moje) -> dict:
        """Všetko k uzávierke po poslednej. Číta sa z jedného obrazu databázy, zápisy pribúdajú aj počas výpočtu."""
        s, retaz = self.sklad, self.retaz()
        p = retaz[-1] if retaz else None
        x = {"seria": moje["seria"], "suhrny": [], "listy": [], "tabulka": None, "katalog": None}
        with self.db.transakcia(zamkni=False):          # tabuľky siete len číta a vo veľkej sieti trvá minúty
            b = us.delenie(p.telo)["dalsie"] if p else 0
            self._over_sklad(zapisy=not b)          # vo veľkej sieti ručia za zápisy podpisy výborov
            if b:
                zrusene, vinnici = self._zrusene(p)
                suhrny = su.na_uzavierku(s)
                for u in (y for z in zrusene for y in us.nastupcovia(z, us.delenie(p.telo)["bity"], b)):
                    suhrny.pop(u, None)
                obsah = {"suhrny": suhrny, "zrusene": zrusene, "vinnici": vinnici}
                x["suhrny"] = [[u, y] for u, y in sorted(suhrny.items())]
                uzly = [ho.uzol_z_udaja(y) for z in s.predosle((0, 0)) for y in s.zoznam(s._id_zoznamov(*z) or "", "hodnotenia")
                        or () if isinstance(y, list)]
            else:
                v, x["listy"] = su.mala_siet(s, self.dnes, self._predosla_tabulka(p))
                obsah, uzly = {"stvorice": x["listy"], "hodnotenie": ho.odtlacok(v.tabulka)}, list(v.uzly.values())
                x["tabulka"], x["katalog"] = v.tabulka, su.polozky_katalogu(s, v, self.dnes)
            for u in uzly:
                self.udaje.uloz("hodnotenie", u.kod, _pre_portal(u), uzol=u.kod, den=self.dnes)
            vysledky, hlasuje_sa = su.hlasovania(s, self.dnes, self._clenovia)
            obsah |= {"den": self.dnes, "vydal": "centrala", "seria": moje["seria"], "verzia_hodnotenia": ho.VERZIA,
                      "rada": self._rada(p, uzly), "hlasuje_sa": hlasuje_sa,
                      "hlasovania": (vysledky + self._odovzdanie(retaz))[:HLASOVANI]}
            volne = zapis.MAX_TELO - 512 - len(proto.canonical(uz.vytvor(p, **obsah)))      # 512 je na podpis
            x["telo"] = uz.vytvor(p, odchody=self._odchody()[:min(ODCHODOV, max(0, volne // 67))], **obsah)
        return x

    def _over_sklad(self, zapisy: bool) -> None:
        """Podpis každého preukazu a zápisu ešte raz. Kto by ovládol službu pre uzly, dostal by sa k databáze, nie však do
        uzávierky. Keď niečo nesedí, uzávierka nevyjde a po dni ticha vedenie prevezme rada."""
        for r in self.db.riadky("SELECT DISTINCT uzol FROM siet_preukazy"):
            serie, kluce = [json.loads(x["preukaz"]) for x in self.sklad._preukazy(r["uzol"])], {}
            for p in serie:
                pr.skontroluj(p)
                kluce[zapis.kid(p["podpisovy"])] = p["podpisovy"]
            if any(p["uzol"] != r["uzol"] or self.sklad._kto_vydal(p)[0] is None for p in serie) or any(
                    h["uzol"] != r["uzol"] or h["kid"] not in kluce or not zapis.over_zapis(h, kluce[h["kid"]])
                    or t is not None and not zapis.telo_patri(h, t) for h, t in (self.sklad.dennik(r["uzol"]) if zapisy else ())):
                _chyba("poskodeny", "V databáze centrály je preukaz alebo zápis bez platného podpisu. Uzávierka sa nepodpísala. "
                       "Zastavte službu pre uzly, zistite príčinu a databázu nechajte znova stiahnuť od uzlov.")

    def _predosla_tabulka(self, p):
        """Tabuľka hodnotenia, z ktorej sa počíta ďalej: vlastná kópia, po tichu tá, ktorú priniesol niektorý člen rady. Keď ju
        nemá nikto, počíta sa z poslednej známej; chýbajú v nej len známky uzlov, ktoré medzitým odišli."""
        if p is None:
            return None
        if us.delenie(p.telo)["bity"]:              # dva úseky sa práve spojili do jediného
            return ho.spoj_tabulky(su._tabulky(self.sklad, (0, 0), p.cislo))
        moja, zo_siete = self.udaje.daj("tabulka"), self.sklad.zoznam(p.id, "tabulka")
        if moja and moja["cislo"] == p.cislo:
            return moja["tabulka"]
        return zo_siete if zo_siete and ho.odtlacok(zo_siete) == p.telo["hodnotenie"] else moja and moja["tabulka"]

    def _odchody(self) -> list:
        """Značky odídených uzlov. V uzávierke centrály zmažú uzol všade, preto sa pokyn overí kľúčom, ktorý si vedenie
        poznačilo skôr samo."""
        kluce, n, von = self.udaje.vsetky("obnovovaci"), self.sklad.posledna()["cislo"], []
        for pokyn in su.odchody(self.sklad):
            kluc = kluce.get(pokyn["znacka"]) if pokyn["podpisal"] == "obnovovaci" else pr.vydavatel(
                self.sklad._vedenia(), min(pokyn["uzavierka"], n), n)
            if kluc and pr.over_pokyn(pokyn, kluc):
                von.append(pokyn["znacka"])
        if self.sklad.deleny():                     # text, ktorý zmazala centrála, zmizne z katalógu všetkých hneď, nie o tri dni
            mam = {r["id"] for r in self.db.riadky("SELECT id FROM siet_katalog")}
            von += [t["zapis"] for h, t in ve._zapisy(self.sklad, "vymaz")
                    if t["zapis"] in mam and h["uzol"] == self.sklad.centrala(h["uzavierka"][0])]
        return list(dict.fromkeys(von))

    # --- rada a kontrola úsekov ---

    def _clenovia(self, n: int) -> dict:
        """{uzol: váha} rady pri uzávierke `n`. Väzba týždenného kľúča na uzol po tridsiatich dňoch zmizne."""
        kluce = json.loads(self.sklad._uzavierka(n)["telo"])["rada"]
        return {c["uzol"]: c["vaha"] for k in kluce if (c := self.udaje.daj("clen", k))}

    def _rada(self, p, uzly) -> list:
        """Týždenné kľúče rady. Zloženie platí sedem dní. Keď sa nové zložiť nedá, ostáva doterajšie: sieť musí mať kto viesť,
        keby centrála stíchla."""
        stara, od, cislo = p.telo["rada"] if p else [], self.dnes, 0
        for t in self.sklad._tela_dozadu():
            if t["rada"] != stara:
                break
            od, cislo = t["den"], t["cislo"]
        if p is None or stara and uz._dni(od, self.dnes) < ra.ZLOZENIE_DNI:
            return stara
        clenstva = {c["uzol"]: c["tyzdenny"]
                    for c in sorted(self.udaje.vsetky("clenstvo").values(), key=lambda c: c["uzavierka"][0])
                    if c["tyzdenny"] not in stara and (c["uzavierka"][0] >= cislo or not stara)}
        tepy = {}
        for t in self.udaje.vsetky("tep").values():
            tepy.setdefault(t["uzol"], []).append(t)
        podla = {u.kod: u for u in uzly if u.kod in clenstva}
        nova = ra.zloz(podla.values(), self.sklad.uzly(), tepy, den=p.telo["den"], uzavierka=p.vrchol, centrala=self.sklad.uzol,
                       vek_siete=ho.mesiacov(self.sklad._uzavierka(1)["den"], self.dnes))
        if len(nova) < ra.NAJMENEJ:
            return stara
        for u in nova:
            self.udaje.uloz("clen", clenstva[u], {"uzol": u, "vaha": podla[u].vaha}, uzol=u, den=self.dnes)
        return [clenstva[u] for u in nova]

    def _zrusene(self, p) -> tuple:
        """(úseky, ktorých včerajší súhrn neplatí, kľúče tých, čo ho podpísali). Päť náhodných úsekov centrála každý deň prepočíta
        celých, ostatné vtedy, keď niekto namieta."""
        zrusene, vinnici, b = set(), set(), us.delenie(p.telo)["bity"]
        nahodne = us.na_kontrolu(b, p.id) if b else []
        for u in sorted(range(1 << b), key=lambda u: u not in nahodne) if b else ():
            r = self.sklad.zaradeny_suhrn(p.cislo, u)
            if r is None or len(zrusene) == ZRUSENYCH:
                continue
            s, podpisy = json.loads(r["suhrn"]), json.loads(r["podpisy"])
            namietky = [(y["namietka"], y["uzol"]) for y in self.sklad.zoznam(r["id"], "namietky") or ()]
            if u in nahodne and (moja := su.namietka(self.sklad, s)):
                namietky.append((moja, None))
            for co, kto in namietky:
                try:
                    vinnici |= su.posud(self.sklad, s, podpisy, co, kto=kto, naposledy=True)
                    zrusene.add(u)
                except ChybaSiete:
                    continue                        # námietka neplatí
        self.udaje.uloz("kontrola", "", {"uzavierka": p.cislo, "useky": nahodne, "zrusene": sorted(zrusene)})
        return sorted(zrusene), sorted(vinnici)


def _pre_portal(u: ho.Uzol) -> dict:
    """Hodnotenie jedného uzla s dôvodom každého bodu."""
    return {"uzol": u.kod, "hodnotenie": u.hodnotenie, "uroven": u.uroven, "vaha": u.vaha, "od": u.od, "cinnych": u.cinnych,
            "zlozky": [u.doveryhodnost, u.spolahlivost, u.prinos, u.vek], "bez_hodnotenia": u.bez_hodnotenia,
            "preveruje_sa": list(u.preveruje_sa),
            "body": [{"zlozka": b.zlozka, "hodnota": b.hodnota, "zapis": b.zapis, "dovod": b.dovod, "veta": ho.veta(b)}
                     for b in u.body]}
