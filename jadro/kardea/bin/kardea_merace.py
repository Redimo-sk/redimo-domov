"""Miestne odpočty v databáze domu. Údaje o osobe prichádzajú iba z overenej relácie."""
import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

DRUHY = {"Studená voda": "m3", "Teplá voda": "m3", "Plyn": "m3", "Elektrina": "kWh", "Teplo": "GJ"}


class Chyba(ValueError):
    """Správa pre používateľa bez obsahu súkromných údajov."""


class Zastarana(Chyba):
    pass


class Zakazane(Chyba):
    pass


def _polia(data, *kluce):
    if not isinstance(data, dict) or set(data) != set(kluce):
        raise Chyba("Chýbajúce alebo neznáme pole. Obnovte prehľad.")


def _bez_duplicit(pary):
    if len(pary) != len(dict(pary)):
        raise Chyba("Pole sa opakuje.")
    return dict(pary)


def nacitaj(text):
    try:
        return json.loads(text, object_pairs_hook=_bez_duplicit)
    except (RecursionError, json.JSONDecodeError):
        raise Chyba("Zápis sa nedá prečítať.") from None


def _oznac(text):
    if not isinstance(text, str) or not re.fullmatch(r"[^\W_][\w ./+-]{0,47}", text) or text.endswith(" "):
        raise Chyba("Použite označenie do 48 znakov a začnite písmenom alebo číslicou.")
    return text


def _stav(text, miesta=6):
    if not isinstance(text, str) or not re.fullmatch(r"(0|[1-9][0-9]{0,11})([.,][0-9]{1,6})?", text):
        raise Chyba("Zadajte nezáporný stav, najviac 12 číslic a ďalších 6 po čiarke.")
    text = text.replace(",", ".")
    if len(text.partition(".")[2]) > miesta:
        raise Chyba("Stav má viac desatinných miest než číselník.")
    return text


def _utc(datum):
    return datum.astimezone(timezone.utc).isoformat(timespec="seconds")


def okamih(text, pasmo, teraz):
    if text == "":
        return _utc(teraz)
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2})?", text):
        raise Chyba("Vyberte miestny dátum aj čas.")
    try:
        t = datetime.fromisoformat(text)
        mozne = {t.replace(tzinfo=pasmo, fold=i).astimezone(timezone.utc) for i in (0, 1)}
        platne = [d for d in mozne if d.astimezone(pasmo).replace(tzinfo=None) == t]
    except (ValueError, OverflowError):
        raise Chyba("Skontrolujte dátum a čas.") from None
    if len(platne) != 1:
        raise Chyba("Pri zmene času táto hodina chýba alebo sa opakuje. Vyberte jednoznačný čas.")
    if platne[0] > teraz:
        raise Chyba("Meranie nemôže byť v budúcnosti.")
    return _utc(platne[0])


def _id():
    return str(uuid4())


def _najdi(riadky, kluc, hodnota):
    for r in riadky:
        if r[kluc] == hodnota:
            return r
    raise Chyba("Záznam sa zmenil alebo už nie je aktuálny. Obnovte prehľad.")


class Evidencia:
    def __init__(self, db, dom, osoba, uloha, pasmo, teraz, do_frontu=None):
        if not dom or not osoba or uloha not in ("vlastnik", "dospely"):
            raise Zakazane("K meračom nemáte prístup.")
        self.db, self.dom, self.osoba = db, dom, osoba
        self.vlastnik = uloha == "vlastnik"
        self.pasmo, self.teraz, self.do_frontu = ZoneInfo(pasmo), teraz, do_frontu
        self.zmeny = []

    def verzia(self):
        r = self.db.jeden("SELECT id FROM aplikacia_odpocty WHERE dom=%s ORDER BY poradie DESC", self.dom)
        return r["id"] if r else "0"

    def riadky(self, historia=False):
        sql = """SELECT m.id AS merac, m.druh, m.cislo, m.jednotka, m.zaciatok, m.predchodca,
                        n.zaciatok AS koniec, c.id AS ciselnik, c.kod, c.smer, c.miesta, c.nasobitel,
                        o.id AS odpocet, o.merane, o.hodnota, o.autor, o.zapisane,
                        o.opravuje, z.id AS nahradeny
                 FROM aplikacia_merace m
                 JOIN aplikacia_ciselniky c ON c.dom=m.dom AND c.merac=m.id
                 JOIN aplikacia_odpocty o ON o.dom=m.dom AND o.ciselnik=c.id
                 LEFT JOIN aplikacia_merace n ON n.dom=m.dom AND n.predchodca=m.id
                 LEFT JOIN aplikacia_odpocty z ON z.dom=m.dom AND z.opravuje=o.id
                 WHERE m.dom=%s"""
        if not historia:
            sql += " AND z.id IS NULL"
        return self.db.riadky(sql + " ORDER BY m.zaciatok,m.id,c.kod,o.merane,o.poradie", self.dom)

    def prehlad(self):
        vysledok = []
        for r in self.riadky(True):
            moj = r.pop("autor") == self.osoba
            r["moj"] = moj
            r["opravitelny"] = not r["nahradeny"] and (self.vlastnik or moj)
            vysledok.append(r)
        return dict(ok=True, verzia=self.verzia(), vlastnik=self.vlastnik, druhy=DRUHY,
                    pasmo=self.pasmo.key, riadky=vysledok)

    def vloz(self, ciselnik, cas, hodnota, opravuje=None):
        ident = _id()
        self.db.zmen("""INSERT INTO aplikacia_odpocty
                     (dom,id,ciselnik,merane,hodnota,autor,zapisane,opravuje)
                     VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
                     self.dom, ident, ciselnik, cas, hodnota, self.osoba, _utc(self.teraz), opravuje)
        self.zmeny.append(ident)

    def dopln(self, riadky, ciselnik, cas, hodnota):
        historia = [r for r in riadky if r["ciselnik"] == ciselnik and not r["koniec"]]
        if not historia:
            raise Chyba("Číselník nie je otvorený.")
        posledny = historia[-1]
        stav = _stav(hodnota, posledny["miesta"])
        for stary in historia:
            if cas == stary["merane"]:
                if Decimal(stary["hodnota"]) == Decimal(stav):
                    return
                raise Chyba("V tomto čase už je iný stav. Otvorte históriu a vyberte opravu.")
        if cas < posledny["merane"] or Decimal(stav) < Decimal(posledny["hodnota"]):
            raise Chyba("Nový čas musí byť neskorší a stav nesmie klesnúť. Skontrolujte aj výmenu.")
        self.vloz(ciselnik, cas, stav)

    def oprav(self, riadky, ident, hodnota):
        povodny = _najdi(riadky, "odpocet", ident)
        if not self.vlastnik and self.osoba != povodny["autor"]:
            raise Zakazane("Cudzí odpočet smie opraviť iba vlastník.")
        stav = _stav(hodnota, povodny["miesta"])
        if Decimal(stav) == Decimal(povodny["hodnota"]):
            return
        c, cas = povodny["ciselnik"], povodny["merane"]
        for r in riadky:
            if r["ciselnik"] != c:
                continue
            if ((r["merane"] < cas and Decimal(r["hodnota"]) > Decimal(stav))
                    or (r["merane"] > cas and Decimal(r["hodnota"]) < Decimal(stav))):
                raise Chyba("Oprava nesedí so susednými stavmi. Skontrolujte históriu číselníka.")
        self.vloz(c, cas, stav, ident)

    def pridaj(self, druh, cislo, zaciatky, cas, predchodca=None):
        if not isinstance(druh, str) or druh not in DRUHY:
            raise Chyba("Vyberte druh merača.")
        if not isinstance(zaciatky, list) or not 1 <= len(zaciatky) <= 32:
            raise Chyba("Zadajte od 1 do 32 číselníkov.")
        if self.db.jeden("SELECT id FROM aplikacia_merace WHERE dom=%s AND druh=%s AND cislo=%s",
                         self.dom, druh, _oznac(cislo)):
            raise Chyba("Tento merač už v evidencii je.")
        merac = _id()
        self.db.zmen("""INSERT INTO aplikacia_merace(dom,id,druh,cislo,jednotka,zaciatok,predchodca)
                     VALUES(%s,%s,%s,%s,%s,%s,%s)""", self.dom, merac, druh, cislo, DRUHY[druh], cas, predchodca)
        kody = set()
        for p in zaciatky:
            _polia(p, "kod", "smer", "miesta", "nasobitel", "stav")
            kod, miesta = _oznac(p["kod"]), p["miesta"]
            nasobitel = _stav(p["nasobitel"])
            if kod in kody or p["smer"] not in ("odber", "dodavka"):
                raise Chyba("Skontrolujte jedinečné označenia a smer číselníkov.")
            if type(miesta) is not int or not 0 <= miesta <= 6 or not Decimal(nasobitel):
                raise Chyba("Zvoľte 0 až 6 desatinných miest a kladný násobiteľ.")
            kody.add(kod)
            c = _id()
            self.db.zmen("""INSERT INTO aplikacia_ciselniky(dom,id,merac,kod,smer,miesta,nasobitel)
                         VALUES(%s,%s,%s,%s,%s,%s,%s)""", self.dom, c, merac, kod, p["smer"], miesta, nasobitel)
            self.vloz(c, cas, _stav(p["stav"], miesta))

    def vymen(self, riadky, d, cas):
        stare = {r["ciselnik"]: r for r in riadky if r["merac"] == d["merac"] and not r["koniec"]}
        if not stare or not isinstance(d["konce"], dict) or stare.keys() != d["konce"].keys():
            raise Chyba("Zadajte koncové stavy všetkých číselníkov otvoreného merača.")
        for c, r in stare.items():
            if cas <= r["zaciatok"] or cas < r["merane"]:
                raise Chyba("Skontrolujte čas výmeny voči posledným odpočtom.")
            self.dopln(riadky, c, cas, d["konce"][c])
        self.pridaj(next(iter(stare.values()))["druh"], d["cislo"], d["zaciatky"], cas, d["merac"])

    def zapis(self, d):
        self.zmeny = []
        if not isinstance(d, dict) or d.get("verzia") != self.verzia():
            raise Zastarana("Evidencia sa zmenila. Obnovte prehľad a skontrolujte údaje.")
        co = d.get("akcia")
        if co in ("pridaj", "vymen") and not self.vlastnik:
            raise Zakazane("Pridanie a výmena patria vlastníkovi.")
        polia = ("akcia", "verzia")
        if co == "oprav":
            _polia(d, *polia, "odpocet", "hodnota")
            self.oprav(self.riadky(), d["odpocet"], d["hodnota"])
        else:
            cas = okamih(d.get("cas"), self.pasmo, self.teraz)
            if co == "pridaj":
                _polia(d, *polia, "cas", "druh", "cislo", "zaciatky")
                self.pridaj(d["druh"], d["cislo"], d["zaciatky"], cas)
            elif co == "vymen":
                _polia(d, *polia, "cas", "merac", "konce", "cislo", "zaciatky")
                self.vymen(self.riadky(), d, cas)
            elif co == "odpocet":
                _polia(d, *polia, "cas", "ciselnik", "hodnota")
                self.dopln(self.riadky(), d["ciselnik"], cas, d["hodnota"])
            else:
                raise Chyba("Neznámy úkon.")
        if self.zmeny and self.do_frontu is not None:
            # Budúca časť C iba uloží udalosti. Rovnaká transakcia, nijaké odosielanie.
            self.do_frontu(self.db, self.dom, self.osoba, co, tuple(self.zmeny))
        return bool(self.zmeny)
