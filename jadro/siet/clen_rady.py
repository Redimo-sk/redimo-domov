"""Člen rady v dome: čo spraví, keď ho sieť zaradila do rady alebo do výboru úseku (docs/SIET.md, Program člena rady).

Čistá logika nad skladom siete. Kým centrála žije, člen len drží pripravený týždenný kľúč a potvrdí jej, kde sieť je. Keď
stíchne, rada bez jediného vedúceho uzatvára deň ďalej: každý si uzávierku prepočíta sám a podpíše len to, čo vyšlo aj jemu.

  PodpisyRady              kľúče člena; po obnove zo zálohy ich zahodí, aby nikdy nepodpísal dve veci s jedným číslom
  ClenRady.kolo()          každých desať minút: čo treba práve teraz; vráti, čím dom v sieti je
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import hodnotenie as ho
from . import podpisovac as po
from . import rada as ra
from . import sklad as sk
from . import suhrny as su
from . import useky as us
from . import uzavierka as uz
from . import zapis
from .schranka import HLASUJE_NAJVIAC_DNI, Schranka
from .zapis import ChybaSiete, proto

VYBOR_CAKA = timedelta(days=2)      # po štarte počítača; deň navyše je na hodiny domov, ktoré nejdú presne
NEDAVNO = timedelta(hours=1)
HLASOVANI = 50                      # toľko výsledkov unesie jedna uzávierka
ODCHODOV = 150                      # aby sa s nimi uzávierka zmestila do jedného zápisu


def _chyba(dovod, text):
    raise ChybaSiete(dovod, text)


# --- kľúče -----------------------------------------------------------------------------------------------------------


class PodpisyRady:
    """Podpisový kľúč uzla a jeho týždenné kľúče. V prevádzke ich drží proces bez internetu aj bez databázy.

    Že je počítač obnovený zo zálohy, sám nevie. Pozná len reštart svojej služby: značka `bezi` je v pamäti stroja, zmizne s jeho
    vypnutím a po riadnom zastavení služby v nej ostane, aké súbory nechala. Inak týždenné kľúče zahodí a dom podpisuje až od
    ďalšieho zloženia rady. Aj obyčajný reštart počítača vyzerá ako snímka vrátená hneď po vypnutí, preto výnimku nemá."""

    PRIKAZY = ("stav", "clenstvo", "prevzatie", "uzavierka", "podpisana", "vrchol", "suhrn", "zabudni")

    def __init__(self, podpisovy, priecinok, bezi, *, smie=lambda: True, cas=time.time):
        self._podpisovy, self._smie, self._cas = podpisovy, smie, cas
        *self._zaznamy, self._caka = (Path(priecinok) / m for m in ("rada", "vybor", "vybor_caka"))
        self._bezi = Path(bezi)
        verim = self._nechal_som_ich_tak()
        self._tyzdenne = uz.Podpisovac(self._zaznamy[0])
        self._vybor = po.Podpisovac(podpisovy, self._zaznamy[1])
        if not verim:
            self._tyzdenne.zabudni_kluce()
            self._caka.write_text(str(int(cas())), encoding="ascii")
            _uloz_naisto(self._caka)
            _uloz_naisto(self._caka.parent)
        self._bezi.write_text("", encoding="ascii")

    def _stopa(self) -> list:
        """Súbor obnovený zo zálohy má iné číslo alebo iný čas zmeny, aj keď je v ňom to isté."""
        return [[s.st_ino, s.st_ctime_ns, s.st_size] for s in map(os.stat, self._zaznamy)]

    def _nechal_som_ich_tak(self) -> bool:
        """Beží ešte ten istý štart počítača a záznamy nikto nevymenil? Po páde služby je značka prázdna, vtedy starý záznam
        prezradí vlastný podpis, ktorý ukáže reťaz alebo sused."""
        try:
            nechal = self._bezi.read_text(encoding="ascii")
            return not nechal or json.loads(nechal) == self._stopa()
        except (OSError, ValueError):
            return False

    def zapecat(self) -> None:
        """Pri riadnom zastavení, ako posledná vec."""
        self._tyzdenne._db.close()
        self._vybor._db.close()
        self._bezi.write_text(json.dumps(self._stopa()), encoding="ascii")

    def _over(self):
        if not self._smie():
            raise po.Odmietnute("odmietol", "Domácnosť pomoc v rade vypla, preto sa nič nepodpísalo.")

    def stav(self) -> dict:
        return {"podpisovy": self._podpisovy.jwk["x"], "smie": self._smie(),
                "kluce": sorted(k for (k,) in self._tyzdenne._db.execute("SELECT verejny FROM kluce"))}

    def clenstvo(self, uzol, uzavierka) -> dict:
        self._over()
        if not zapis.UZOL(uzol) or not zapis._uzavierka(uzavierka):
            raise po.Odmietnute("tvar", "Kľúč do rady potrebuje kód uzla a uzávierku.")
        return uz.clenstvo(uzol, self._podpisovy, self._tyzdenne.par(self._tyzdenne.novy_kluc()), uzavierka)

    def prevzatie(self, prevzatie, kluc) -> dict:
        self._over()
        proto._skontroluj(ra._TVAR_PREVZATIA, prevzatie, "prevzatie")
        return ra.podpis_prevzatia({**prevzatie, "podpisy": []}, self._tyzdenne.par(kluc))

    def uzavierka(self, telo, kluc) -> dict:
        self._over()
        return self._tyzdenne.podpis(telo, kluc)

    def podpisana(self, cislo):
        return self._tyzdenne.podpisana(cislo)

    def vrchol(self, kluc, uzavierka, vyzva) -> dict:
        self._over()
        if not zapis._uzavierka(uzavierka) or not zapis.SOL(vyzva):
            raise po.Odmietnute("tvar", "Odpoveď centrále potrebuje uzávierku a jej výzvu.")
        return self._tyzdenne.vrchol(kluc, uzavierka, vyzva)

    def suhrn(self, suhrn, den, videne) -> dict:
        """Súhrn úseku sa podpisuje stálym kľúčom, ten sa zahodiť nedá. Po štarte počítača preto člen výboru podpíše až číslo,
        ktoré vtedy ešte podpísať nemohol: `den` je deň uzávierky pred ním. Kým sieť deň neuzavrie, nestačí ani dlhé čakanie.

        `videne` sú id súhrnov s týmto číslom, pod ktorými je v sieti podpis tohto domu. Ak o niektorom nevie, má starý záznam."""
        self._over()
        if self._caka.exists():
            start = datetime.fromtimestamp(int(self._caka.read_text(encoding="ascii")), timezone.utc)
            if den < (start + VYBOR_CAKA).date().isoformat():
                raise po.Odmietnute("obnova", "Počítač sa nedávno zapol alebo obnovil. Súhrny úseku podpíše znova, až keď sieť "
                                    "uzavrie deň aspoň dva dni po tom. Jedno číslo tak nepodpíše dvakrát.")
            self._caka.unlink()
        zapisany = self._vybor._jeden("SELECT odtlacok FROM podpisane WHERE kluc=?",
                                      f"suhrn/{self._podpisovy.kid}/{suhrn['uzavierka']}")
        if set(videne) - {zapisany[0] if zapisany else us.id_suhrnu(suhrn)}:
            raise po.Odmietnute("obnova", "V sieti je podpis tohto domu, o ktorom jeho záznam nevie, záznam je teda starý. Iný "
                                "súhrn úseku s týmto číslom nepodpíše, pokračuje po ďalšej uzávierke.")
        self._vybor.dovol_uzavierky(suhrn["uzavierka"])
        return self._vybor.podpis_suhrnu(suhrn)

    def zabudni(self, okrem) -> dict:
        self._tyzdenne.zabudni_kluce(okrem)
        return self.stav()


def _uloz_naisto(cesta) -> None:
    f = os.open(cesta, os.O_RDONLY)
    try:
        os.fsync(f)
    finally:
        os.close(f)


# --- člen ------------------------------------------------------------------------------------------------------------


def _cas(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


class ClenRady:
    """`sklad` je sklad siete s kódom domu v `uzol`, `podpisy` je PodpisyRady alebo zásuvka k nim, `teraz` vráti čas v UTC."""

    def __init__(self, sklad, podpisy, *, teraz):
        self.sklad, self.db, self.podpisy, self.teraz = sklad, sklad.db, podpisy, teraz
        self.schranka = Schranka(sklad)
        self._overena = []                          # overená reťaz, pri ďalšom behu sa overí len to, čo pribudlo

    @property
    def dnes(self) -> str:
        return self.teraz().date().isoformat()

    # --- každých desať minút ---

    def kolo(self) -> dict:
        """{"rola", "caka", "podpisal", "cas"}. Rola je clen, kandidat, vybor, odmietol alebo None, `caka` veta, prečo sa teraz
        nedá pokračovať."""
        von = {"rola": None, "caka": "", "podpisal": (self.schranka.daj("stav") or {}).get("podpisal", 0)}
        if self.sklad.uzol and self.sklad.posledna()["cislo"]:
            self.schranka.uprac()
            for praca in (self._rola, self._vybor, self._katalog):
                try:
                    praca(von)
                except ChybaSiete as e:
                    von["caka"] = von["caka"] or str(e)
        self.schranka.uloz("stav", "", {**von, "cas": self.teraz().strftime("%Y-%m-%dT%H:%M:%SZ")})
        return von

    def _rola(self, von) -> None:
        p = self.schranka.kandidat(self.sklad.uzol)
        if p is None:
            return
        s = self.podpisy.stav()
        von["rola"] = "kandidat" if s["smie"] else "odmietol"
        if not s["smie"]:
            self.schranka.zmaz("moje")
            return
        if s["podpisovy"] != p["podpisovy"]:
            _chyba("kluc", "Preukaz domu je na iný podpisový kľúč, než má podpisovač. V rade podpisovať nemôže.")
        clanok = self.retaz()[-1]
        self._zber()
        kluc = self._over_kluce(clanok, s)
        self._priprav_kluc(clanok, s)
        if kluc is None:
            return
        von["rola"] = "clen"
        self._odpovedz_centrale(clanok, kluc)
        if self.sklad.deleny():
            _chyba("useky", "Sieť je rozdelená na úseky a dennú uzávierku v nej zatiaľ skladá len centrála.")
        if self._prevzate(clanok, kluc) and (n := self._uzavri(clanok, kluc)):
            von["podpisal"] = n

    def retaz(self) -> list:
        """Všetky uzávierky overené od hlavného kľúča. Služba s internetom ich overila tiež, ale kto by ju ovládol, mohol by do
        databázy zapísať vlastné pozvanie do rady."""
        poverenia = uz.over_poverenia(self.sklad._poverenia(), self.sklad.hlavny)
        r = self.db.riadky("SELECT id, telo FROM siet_uzavierky ORDER BY cislo")
        k = next((i for i, (c, x) in enumerate(zip(self._overena, r)) if c.id != x["id"]), min(len(self._overena), len(r)))
        clanky = self._overena[:k]
        for x in r[k:]:
            telo = json.loads(x["telo"])
            clanky.append(uz.over_dalsiu(clanky[-1], telo, poverenia) if clanky else uz.over_prvu(telo, poverenia))
        self._overena = clanky
        return clanky

    # --- kľúč a údaje pre ďalšie zloženie ---

    def _zber(self) -> None:
        """Tepy kandidátov za posledný týždeň a váhy členov, ktoré si z tabuľky hodnotenia neskôr už nemá kto prečítať."""
        for r in self.db.riadky("SELECT tep FROM siet_tepy"):
            self.schranka.prijmi("tep", json.loads(r["tep"]))
        for u in self.db.riadky("SELECT cislo, id, den, telo FROM siet_uzavierky WHERE cislo>=%s",
                                self.sklad.posledna()["cislo"] - 1):
            pred, rada = self.sklad._uzavierka(u["cislo"] - 1), json.loads(u["telo"])["rada"]
            if not rada or pred and json.loads(pred["telo"])["rada"] == rada or self.db.jeden(
                    "SELECT kluc FROM siet_rada WHERE druh='vaha' AND kluc LIKE %s", f"{u['cislo']} %"):
                continue
            tabulka = self.sklad.zoznam(u["id"], "tabulka")
            for uzol in self.schranka.kandidati() if tabulka else ():
                if uzol in tabulka["uzly"]:
                    self.schranka.uloz("vaha", f"{u['cislo']} {uzol}", tabulka["uzly"][uzol]["vaha"], uzol=uzol, den=u["den"])

    def _over_kluce(self, clanok, s):
        """Môj kľúč v rade, alebo None. V rade som, len keď je tam: komukoľvek inému, kto ma pozýva, sa neverí. Keď niekde vidím
        svoj podpis, o ktorom podpisovač nevie, má starý záznam a kľúčmi sa už podpisovať nesmie."""
        kluc = next((k for k in clanok.telo["rada"] if k in s["kluce"]), None)
        moje = {zapis.kid(k) for k in s["kluce"]}
        videne = [c.telo for c in self._overena[-uz.VAZBA_DNI:]] + [x["telo"] for x in self.schranka.vsetky("navrh").values()]
        for telo in videne:
            if not any(x["kid"] in moje for x in telo["podpisy"]):
                continue
            podpisana = self.podpisy.podpisana(cislo=telo["cislo"])
            if podpisana is None or zapis.id_uzavierky(podpisana) != zapis.id_uzavierky(telo):
                s["kluce"] = self.podpisy.zabudni(okrem=[])["kluce"]
                return None
        return kluc

    def _zlozena(self, n: int) -> int:
        """Číslo uzávierky, v ktorej vznikla rada z uzávierky `n`."""
        rada = json.loads(self.sklad._uzavierka(n)["telo"])["rada"]
        while n > 1 and json.loads(self.sklad._uzavierka(n - 1)["telo"])["rada"] == rada:
            n -= 1
        return n

    def _priprav_kluc(self, clanok, s) -> None:
        """Kľúč na ďalšie zloženie sa zverejní hneď po tom doterajšom, aby ho všetci mali včas. Staré sa zmažú."""
        moje, od = self.schranka.daj("moje"), self._zlozena(clanok.cislo)
        if (moje is None or moje["tyzdenny"] not in s["kluce"] or moje["tyzdenny"] in clanok.telo["rada"]
                or moje["uzavierka"][0] < od or not self.schranka.pozna(moje["uzavierka"])):
            moje = self.podpisy.clenstvo(uzol=self.sklad.uzol, uzavierka=clanok.vrchol)
            self.schranka.uloz("moje", "", moje, uzol=self.sklad.uzol)
        self.schranka.prijmi("clenstvo", moje)
        treba = [k for k in s["kluce"] if k in clanok.telo["rada"]] + [moje["tyzdenny"]]
        if set(s["kluce"]) - set(treba):
            self.podpisy.zabudni(okrem=treba)

    def _odpovedz_centrale(self, clanok, kluc) -> None:
        vyzva, v = self.schranka.daj("vyzva"), self.schranka.daj("vrchol")
        if vyzva and (v is None or (v["vyzva"], v["uzavierka"]) != (vyzva, clanok.vrchol)):
            self.schranka.uloz("vrchol", "", self.podpisy.vrchol(kluc=kluc, uzavierka=clanok.vrchol, vyzva=vyzva))

    # --- ticho centrály ---

    def _nedavno(self, co) -> bool:
        k = self.schranka.daj("kontakt") or {}
        return bool(k.get(co)) and self.teraz() - _cas(k[co]) <= NEDAVNO

    def _cesty(self, tep) -> dict:
        """Či centrálu zastihla služba siete. Keď ju neskúsila, alebo sa nedovolala vôbec nikomu, nevieme o nej nič."""
        if not self._nedavno("skusane") or not self._nedavno("iny"):
            return {}
        return {"vymena": self._nedavno("centrala") and bool(tep) and self.teraz() - _cas(tep["cas"]) < ra.TICHO}

    def _pocul_suseda(self) -> None:
        """Po obnove je stará aj databáza. Čo dom podpísal po zálohe, mu povie až sused, preto najprv vypočuje jeho."""
        if not self._nedavno("iny"):
            _chyba("sused", "Dom sa za poslednú hodinu nedovolal žiadnemu susedovi, preto nič nepodpíše. Skúsi to, keď sa ozve.")

    def _prevzate(self, p, kluc) -> bool:
        """Smie rada uzatvárať? Prvý raz treba prevzatie podpísané väčšinou, potom len to, že sa centrála neozvala."""
        spor = self.schranka.daj("spor")                    # služba ho obnovuje, kým sa s druhou reťazou stretáva
        if spor and spor["den"] >= sk._minus_dni(self.dnes, 1) and not (p.telo["vydal"] == "centrala" and p.cislo > spor["cislo"]):
            _chyba("spor", "Sieť má dve reťaze uzávierok a pravidlá medzi nimi nerozhodli. Člen rady dovtedy nepodpisuje, rozhodne "
                   "centrála.")
        tep = self.sklad.tep(self.sklad.centrala())
        if p.telo["vydal"] == "rada":
            return not uz.vyvracia(self._overena, tep)
        zname = list(self.schranka.vsetky("prevzatie").values())
        for x in zname:
            if not ra.centrala_zije(x, tep) and ra.over_prevzatie(x, p.vrchol, p.telo["epocha"], p.telo["rada"]):
                return True
        if self.dnes <= p.telo["den"]:
            return False
        moje = ra.prevzatie(p.vrchol, p.telo["epocha"] + 1, tep)
        for x in sorted([*zname, moje], key=lambda x: (-len(x["podpisy"]), x["tep"] or "")):
            try:
                ra.smie_podpisat_prevzatie(x, moj_tep=tep, cesty=self._cesty(tep), posledny_den=p.telo["den"], teraz=self.teraz())
            except ChybaSiete:
                continue
            if not any(y["kid"] == zapis.kid(kluc) for y in x["podpisy"]):
                self.schranka.prijmi("prevzatie", self.podpisy.prevzatie(prevzatie=x, kluc=kluc))
            break
        return any(ra.over_prevzatie(x, p.vrchol, p.telo["epocha"], p.telo["rada"])
                   for x in self.schranka.vsetky("prevzatie").values())

    # --- denná uzávierka ---

    def _uzavri(self, p, kluc):
        """Podpíše dnešný návrh, alebo ho podá, keď je na rade. Návrh s väčšinou podpisov zapíše. Vráti číslo, ktoré podpísal."""
        n, podpisal = p.cislo + 1, None
        if self.dnes <= p.telo["den"]:
            return None
        if (moj := self.podpisy.podpisana(cislo=n)) is None:
            x = self._vyber_navrh(p, kluc)
            if x:
                self.schranka.uloz("rozpisany", "", x)      # po výpadku sa pokračuje v tom istom
                moj = x["telo"]
        if moj is not None and (x := self.schranka.daj("rozpisany")) and zapis.id_uzavierky(x["telo"]) == zapis.id_uzavierky(moj):
            self._pocul_suseda()
            if self._over_kluce(self.retaz()[-1], self.podpisy.stav()) != kluc:     # kým sa počítalo, mohol sused niečo ukázať
                _chyba("obnova", "Sieť medzitým ukázala novšiu radu alebo podpis, o ktorom tento dom nevie. Nič nepodpísal.")
            podpis = self.podpisy.uzavierka(telo={**x["telo"], "podpisy": []}, kluc=kluc)
            self.schranka.prijmi("navrh", {**x, "telo": uz.pridaj_podpisy(x["telo"], [podpis])})
            podpisal = n
        for x in self._navrhy():
            if ra.ma_vacsinu(len(x["telo"]["podpisy"]), len(p.telo["rada"])):
                self._zapis(p, x)
                break
        return podpisal

    def _navrhy(self) -> list:
        """Najprv ten s najviac podpismi: kto už podpísal, iný nepodpíše."""
        return sorted(self.schranka.vsetky("navrh").values(),
                      key=lambda x: (-len(x["telo"]["podpisy"]), zapis.id_uzavierky(x["telo"])))

    def _vyber_navrh(self, p, kluc):
        pockat, dovod = False, None
        for x in self._navrhy():
            try:
                self._over_navrh(p, x)
                return x
            except ChybaSiete as e:
                if e.dovod == "chyba":                      # zápis ešte cestuje; navždy sa naň však nečaká
                    dovod, pockat = e, pockat or self._novy(zapis.id_uzavierky(x["telo"]))
        od = datetime.combine(datetime.fromisoformat(p.telo["den"]), datetime.min.time(), timezone.utc) + timedelta(days=1)
        if not pockat and uz.navrhovatel(p.telo["rada"], p.cislo + 1, self.teraz() - od) == kluc:
            telo, konce, _ = self._zostav(p, self.dnes, odchody=[x["znacka"] for x in su.odchody(self.sklad)][:ODCHODOV])
            return {"telo": telo, "konce": [s[3] for s in konce]}
        if dovod:
            raise dovod
        return None

    def _novy(self, id) -> bool:
        videny = self.schranka.daj("videny") or {}
        if videny.get("id") != id:
            videny = {"id": id, "cas": self.teraz().strftime("%Y-%m-%dT%H:%M:%SZ")}
            self.schranka.uloz("videny", "", videny)
        return self.teraz() - _cas(videny["cas"]) < uz.NAVRHOVATEL_MA

    def _zostav(self, p, den, *, konce=None, odchody=(), rada=None) -> tuple:
        """(telo, štvorice koncov, hodnotenie) uzávierky rady po `p`. Z rovnakých koncov vyjde každému to isté."""
        tabulka = self.sklad.zoznam(p.id, "tabulka")
        if tabulka is None:
            _chyba("chyba", "Chýba tabuľka hodnotenia poslednej uzávierky, pošle ju niektorý sused.")
        if p.telo["verzia_hodnotenia"] != ho.VERZIA:
            _chyba("verzia", "Sieť hodnotí podľa inej verzie pravidiel, než má tento dom. Aktualizujte ho.")
        v, stvorice = su.mala_siet(self.sklad, den, tabulka, konce)
        ticho = uz._dni(p.prva_rady or den, den) + 1
        vysledky = su.hlasovania(self.sklad, den, lambda n: self._clenovia(n, den), ticho, stvorice)[0][:HLASOVANI]
        telo = uz.vytvor(p, den=den, vydal="rada", stvorice=stvorice, hodnotenie=ho.odtlacok(v.tabulka),
                         verzia_hodnotenia=ho.VERZIA, rada=self._rada(p, den, v) if rada is None else rada,
                         hlasovania=vysledky, odchody=odchody, nastupca=self._nastupca(vysledky, v))
        # Soľ si nikto nevolí, inak by navrhovateľ skúšaním vybral, ktorý návrh komu sedí.
        return {**telo, "sol": us.sol_uzavierky(telo["cislo"], telo["predosla"], telo["koren"])}, stvorice, v

    def _over_navrh(self, p, x) -> tuple:
        """Prepočíta návrh iného člena. ChybaSiete s dôvodom `chyba` znamená, že niečo ešte nedorazilo."""
        t = x["telo"]
        if t["den"] not in (self.dnes, sk._minus_dni(self.dnes, 1)) or t["den"] <= p.telo["den"]:
            _chyba("den", "Návrh uzávierky nie je z dneška ani zo včerajška.")
        if not set(t["odchody"]) <= {y["znacka"] for y in su.odchody(self.sklad)}:
            _chyba("chyba", "Návrh uvádza odchod uzla, ku ktorému tu ešte nie je pokyn.")
        telo, konce, v = self._zostav(p, t["den"], konce=x["konce"], odchody=t["odchody"], rada=t["rada"])
        po = {uzol: cislo for _, uzol, cislo, _ in konce}
        for r in self.db.riadky("SELECT uzol, cislo FROM siet_listy WHERE uzavierka=%s AND uzol IS NOT NULL", p.cislo):
            if po.get(r["uzol"], 0) < r["cislo"] and self.sklad._koniec(r["uzol"]):
                _chyba("konce", "Návrh vynecháva zápisy, ktoré už v predošlej uzávierke boli.")
        if t["rada"] != p.telo["rada"] and t["rada"] != self._rada(p, t["den"], v):
            _chyba("chyba", "Nová rada vyšla tomuto domu inak. Počká, kým mu susedia pošlú zvyšné údaje.")
        if uz.rozdiely(t, telo) or t["sol"] != telo["sol"]:
            _chyba("rozdiel", "Návrh uzávierky vyšiel tomuto domu inak, preto ho nepodpísal.")
        return konce, v

    def _zapis(self, p, x) -> None:
        """Uzávierka s väčšinou podpisov, jej strom a tabuľka naraz. Ostatné domy ju dostanú bežnou výmenou."""
        t = x["telo"]
        uz.over_dalsiu(p, t, self.sklad._poverenia())
        konce = self.sklad.stvorice_koncov(x["konce"])
        try:
            v = self._over_navrh(p, x)[1]
        except ChybaSiete:                                  # tabuľku potom pošle niektorý z tých, čo podpísali
            v = None
        with self.db.transakcia():
            stav = self.sklad.pridaj_uzavierku(t, self.dnes)
            if stav.stav != "prijaty":
                _chyba(stav.dovod, f"Uzávierku rady sklad neprijal. {stav.text}")
            if konce is not None:
                self.sklad.pridaj_listy(t["cislo"], konce)
            if v is not None:
                self.sklad.pridaj_zoznam(zapis.id_uzavierky(t), "tabulka", v.tabulka, vlastny=True)
            self.schranka.zmaz("rozpisany")
            self.schranka.zmaz("videny")
            self.schranka.uprac()
        self._zber()

    # --- z čoho sa rozhoduje ---

    def _clenovia(self, n: int, den: str) -> dict:
        """{uzol: váha} rady pri uzávierke `n`. Kto medzitým zo siete odišiel, miesto v rade stále zaberá, len bez váhy."""
        u = self.sklad._uzavierka(n)
        if uz._dni(u["den"], den) > HLASUJE_NAJVIAC_DNI:
            return {}
        zlozena, von, chyba = self._zlozena(n), {}, []
        for k in json.loads(u["telo"])["rada"]:
            c = self.schranka.daj("clenstvo", k)
            vaha = c and self.schranka.daj("vaha", f"{zlozena} {c['uzol']}")
            if vaha is None:
                chyba.append(k)
            else:
                von[c["uzol"]] = vaha
        odislo = self.db.jeden("SELECT COUNT(*) AS n FROM siet_znacky WHERE uzavierka>=%s", zlozena - 1)["n"]
        if len(chyba) > odislo:
            _chyba("chyba", "O niektorom členovi rady tu ešte nie je, ktorý uzol to je. Hlasy sa nedajú spočítať.")
        return {**von, **{k: 0 for k in chyba}}

    def _rada(self, p, den, v) -> list:
        """Týždenné kľúče ďalšej rady, rovnako ako ich skladá centrála. Berie len to, čo bolo v sieti už pred poslednou uzávierkou,
        aby to dovtedy mali všetci."""
        stara, od = p.telo["rada"], self._zlozena(p.cislo)
        if uz._dni(p.rada_od, den) < ra.ZLOZENIE_DNI:
            return stara
        clenstva = {c["uzol"]: c["tyzdenny"] for c in sorted(self.schranka.vsetky("clenstvo").values(),
                                                              key=lambda c: c["uzavierka"][0])
                    if c["tyzdenny"] not in stara and od <= c["uzavierka"][0] <= max(od, p.cislo - 1)}
        tepy = {}
        for t in self.schranka.vsetky("tep").values():
            tepy.setdefault(t["uzol"], []).append(t)
        nova = ra.zloz([u for u in v.uzly.values() if u.kod in clenstva], self.sklad.uzly(), tepy, den=p.telo["den"],
                       uzavierka=p.vrchol, centrala=self.sklad.centrala(),
                       vek_siete=ho.mesiacov(self.sklad._uzavierka(1)["den"], den))
        return sorted(clenstva[u] for u in nova) if len(nova) >= ra.NAJMENEJ else stara

    def _nastupca(self, vysledky, v):
        """Koho rada práve zvolila viesť sieť. Musí to byť oporný uzol a presne tá ponuka, o ktorej sa hlasovalo."""
        prijate = {h["navrh"] for h in vysledky if h["vysledok"] == "prijate"}
        for h, t in self.sklad.daj(sorted(prijate)):
            if t is None or t["vec"] != "centrala":
                continue
            x = next((x for x in self.schranka.vsetky("nastupca").values() if proto.odtlacok(x) == t["odtlacok"]), None)
            if x and self.schranka.kandidat(x["uzol"]) and x["uzol"] in v.uzly and v.uzly[x["uzol"]].uroven == "oporny":
                return {"navrh": zapis.id_zapisu(h), "uzol": x["uzol"], "pracovny": x["pracovny"]}
        return None

    # --- výbor úseku a katalóg ---

    def _vybor(self, von) -> None:
        """Vo veľkej sieti denný súhrn úseku. Kto vo výbore nie je, tu hneď skončí."""
        if not self.sklad.deleny():
            return
        useky = [u for u, b in self.sklad.drzane() if self.sklad.uzol in (self.sklad.vybor(u) or ())]
        s = self.podpisy.stav() if useky else None
        if not s:
            return
        if not s["smie"]:
            von["rola"] = "odmietol"
            return
        von["rola"] = von["rola"] if von["rola"] == "clen" else "vybor"
        u = self.sklad.posledna()
        od = datetime.combine(datetime.fromisoformat(u["den"]), datetime.min.time(), timezone.utc)

        def podpisuj(suhrn):
            self._pocul_suseda()
            videne = [r["id"] for r in self.sklad.navrhy(suhrn["uzavierka"], suhrn["usek"])
                      if any(x["kid"] == zapis.kid(s["podpisovy"]) for x in json.loads(r["podpisy"]))]
            try:
                return self.podpisy.suhrn(suhrn=suhrn, den=u["den"], videne=videne)
            except po.Odmietnute as e:
                if e.dovod == "cislo":
                    return None
                raise
        for usek in useky:
            na_rade = uz.navrhovatel(self.sklad.vybor(usek), u["cislo"] + 1, self.teraz() - od) == self.sklad.uzol
            su.clen(self.sklad, usek, podpisuj, navrhuje=na_rade)

    def _katalog(self, von) -> None:
        """V malej sieti si katalóg spočíta každý dom sám, raz po každej uzávierke."""
        u = self.sklad.posledna()
        if self.sklad.deleny() or self.schranka.daj("katalog") == u["id"]:
            return
        v, _ = su.mala_siet(self.sklad, u["den"], self.sklad.zoznam(u["id"], "tabulka"))
        with self.db.transakcia():
            self.sklad.vlastny_katalog(su.polozky_katalogu(self.sklad, v, u["den"]))
            self.schranka.uloz("katalog", "", u["id"])
