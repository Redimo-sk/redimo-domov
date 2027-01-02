"""Beh na pozadí telefónu: osobné správy a poloha.

* Beh na pozadí má vlastný kľúč viazaný na jediný telefón človeka. Dom pozná len jeho odtlačok (`aplikacia_zariadenia.pozadie`), kľúč
  zanikne vypnutím, zapnutím v inom telefóne aj odhlásením telefónu. Tým istým kľúčom sa telefón ohlási (príchod a odchod) aj prevezme správy.
* Správy idú otvoreným spojením /app/pozadie/prud. Po dávke sa spojenie zavrie a telefón ďalším spojením povie číslo poslednej prevzatej
  (`Last-Event-ID`). Čo nezobrazil, aj to, čo pri vypnutých oznámeniach ani nezobrazí, ide bežnou cestou ako bez telefónu.
* Polohu posiela ten istý kľúč (Meranie.posli), len kým ju človek potvrdil. Každé potvrdenie a vymazanie začína nové obdobie s náhodnou
  značkou. Telefón ju posiela s každou správou a body so starou značkou dom neprijme, nech prídu akokoľvek neskoro.
* Polohu vidia len ľudia, ktorých vybral sám človek, za dieťa správca. Stálych príjemcov ani iných čitateľov dom nemá. Vypnutie vymaže
  všetky body. Súradnice nejdú do záznamov ani do chýb.
"""
import contextlib
import hashlib
import hmac
import json
import math
import re
import secrets
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

DEN = 86400000
RODINA = ("vlastnik", "dospely", "dieta")
DOSPELI = RODINA[:2]
SUHLAS = ("Telefón pri pohybe posiela polohu domov. Uvidia ju iba vybraní ľudia aj s trasou za zvolený počet dní. "
          "Bez histórie ostane iba posledný bod. Vypnutím sa všetky body vymažú.")
ZAKAZ = "Túto možnosť nemáte povolenú. Skontrolujte súhlas a zariadenie."
BEZ_BEHU = "Najprv, prosím, zapnite v tomto telefóne beh na pozadí."
KLUC = re.compile(r"[A-Za-z0-9_-]{43}")                # tvar, ktorý prijme obal (Obrazovka.KLUC)
NADPIS, ZAMKNUTA = "Správa z domu", "Otvorte aplikáciu Redimo Domov a odomknite ju."
DRUH = 1                                                # bity kanálov v telefóne: 1 bežné správy, 2 poplach; správy z domu sú bežné
DAVKA = 20
NAHRADA = 2                                             # ponuknuta: správa ide bežnou cestou, kým ňou naozaj neodíde
VYPNUTA = "poloha-vypnuta"                              # X-Portal-Chyba pri 403, len podľa nej telefón prestane merať (Poloha.odpoved)
NAJVIAC_BODOV, NAJSTARSI_S, NAJHORSIA_M = 60, 86400, 2000   # Poloha.DAVKA, NAJSTARSI_MS a NAJHORSIA_M v telefóne
ROZOSTUP_MS = 20000                                     # častejšie sa jeden telefón ozvať nesmie, sám čaká 25 sekúnd
ZHODNY_MS = 15000                                       # bod trasy bližšie k uloženému je ten istý, poslaný znova
TRASA_BODOV = 25 * 3600000 // ZHODNY_MS + 1             # viac bodov za deň (aj s 25 hodinami) trasa mať nemôže
MLCI_MS = 25 * 60000                                    # v pokoji sa telefón ozve každých desať minút, dva razy vynechal
MIESTO_M = 50
NAJVIAC_DNI = 30
VYMAZAT = "Vymazať celú históriu polohy? Nedá sa to vrátiť."


def odtlacok(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _cislo(x, najmenej, najviac):
    """Číslo v rozsahu. NaN ani nekonečno porovnaním neprejdú, pravdivostná hodnota nie je číslo."""
    return type(x) in (int, float) and najmenej <= x <= najviac


def body(text):
    """[(pred sekundami, šírka, dĺžka, presnosť)] z tela Poloha.telo, od najstaršieho. None = zlý tvar, nepoužiteľný bod sa len vynechá."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if type(data) is not list or not 0 < len(data) <= NAJVIAC_BODOV or not all(type(b) is list and len(b) == 4 for b in data):
        return None
    von = [(p, s, d, math.ceil(m)) for p, s, d, m in data
           if _cislo(p, 0, NAJSTARSI_S) and _cislo(s, -90, 90) and _cislo(d, -180, 180) and _cislo(m, 0, NAJHORSIA_M)]
    return sorted(von, key=lambda b: -b[0])


def metre(a, b):
    """Metre medzi dvoma miestami (šírka, dĺžka) v stupňoch, ako Poloha.metre v telefóne."""
    f1, f2, dl = math.radians(a[0]), math.radians(b[0]), math.radians(b[1] - a[1])
    h = math.sin((f2 - f1) / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * 6371008.8 * math.asin(min(1, math.sqrt(h)))


def z_hlavicky(text, najviac):
    """Celé číslo z hlavičky od nuly po `najviac`, inak 0. Nečitateľná hlavička žiadosť neodmietne."""
    return int(text) if re.fullmatch(r"[0-9]{1,15}", text or "") and int(text) <= najviac else 0


def udalosti(davka):
    """Dávka v tvare text/event-stream, ako ju číta telefón (Udalosti.riadok): udalosť sprava, číslo má až posledná."""
    von = ["event: sprava\ndata: %s\n" % json.dumps(data, ensure_ascii=False, allow_nan=False) for _, data in davka]
    if von:
        von[-1] += "id: %d\n" % davka[-1][0]
    return "".join(x + "\n" for x in von)


class Nedovolene(Exception):
    """Teraz to nejde, prihlásenie pritom platí ďalej. `kod` je stav odpovede, `ine` ďalšie polia do nej, text je pre človeka."""

    def __init__(self, kod: int, sprava: str, **ine):
        super().__init__(sprava)
        self.kod, self.ine = kod, ine


class Pozadie:
    def __init__(self, jadro):
        self.j = jadro
        self.prudy = {}                                 # osoba → otvorené spojenie (threading.Event, nastavené = koniec)
        self.otvorenych = 0                             # všetky spojenia až do ich konca, aj tie, ktorým už koniec povedalo nové
        self._nahradza = set()                          # (osoba, číslo, značka) správ, ktoré práve idú bežnou cestou
        self.zamok = threading.Lock()
        self.zmena, self.zmien = threading.Condition(), 0   # nová správa alebo zmena odberu zobudí otvorené spojenia
        self.vypnute = {}                               # osoba → kanály, ktoré jej telefón pri poslednom spojení nezobrazí
        self._davky = {}                                # osoba → (číslo poslednej, čísla správ) poslednej odoslanej dávky
        self._ozval = {}                                # odtlačok kľúča → kedy poslal polohu, len posledných ROZOSTUP_MS

    def smie(self, kto, vec):
        return bool(kto and kto.uloha in RODINA and self.j.dom.profil.suhlas(vec))

    def smie_spravy(self, osoba):
        kto = self.j.kto(osoba)
        return self.smie(kto, "pozadie_spravy") and bool(kto.profil)

    def telefon(self, h):
        """(osoba, telefón), ktorému patrí odtlačok kľúča behu na pozadí, None, keď kľúč neplatí alebo beh na pozadí človek mať
        nesmie. Kto hlási, určuje len kľúč, nie polia, ktoré telefón pošle."""
        for id, z in (list(self.j._zariadenia.items()) if h else ()):
            if z.get("pozadie") and hmac.compare_digest(z["pozadie"], h):
                return (z["osoba"], id) if self.j._smie_bezat(z["osoba"], id) else None
        return None

    def zobud(self):
        with self.zmena:
            self.zmien += 1
            self.zmena.notify_all()

    def novy_kluc(self, db, r, h):
        """Kľúč behu na pozadí patrí jedinému telefónu človeka. Kľúč predošlého prestane platiť, odber správ prejde na nový."""
        db.zmen("UPDATE aplikacia_zariadenia SET pozadie=NULL WHERE osoba=%s AND id<>%s", r.osoba, r.zariadenie)
        db.zmen("UPDATE aplikacia_zariadenia SET pozadie=%s WHERE id=%s AND odhlasene IS NULL", h, r.zariadenie)
        db.zmen("UPDATE aplikacia_odbery SET telefon=%s, odtlacok=%s WHERE osoba=%s", r.zariadenie, h, r.osoba)

    def vypni(self, db, osoba):
        """Beh na pozadí skončí vo všetkých telefónoch človeka, s ním aj správy, ktoré naň čakali."""
        db.zmen("UPDATE aplikacia_zariadenia SET pozadie=NULL WHERE osoba=%s", osoba)
        self.zrus_odber(db, osoba)

    def spravy_idu(self, osoba, telefon):
        """Či správy z domu chodia do tohto telefónu."""
        if not self.smie_spravy(osoba):
            return False
        r = self.j.sklad(lambda db: db.jeden("SELECT telefon FROM aplikacia_odbery WHERE osoba=%s", osoba))
        return bool(r and r["telefon"] == telefon)

    @contextlib.contextmanager
    def spojenie(self, osoba, najviac):
        """Jedno otvorené spojenie na človeka, nové ukončí staré, ktoré po výpadku siete ešte nemusí vedieť, že je mŕtve. None, keď je
        otvorených spojení priveľa. Staré sa ráta, kým naozaj neskončí, nové ho teda pri plnom počte len ukončí a telefón to skúsi
        znova."""
        s = threading.Event()
        with self.zamok:
            stare = self.prudy.get(osoba)
            if stare is not None:
                stare.set()
            if self.otvorenych >= najviac:
                s = None
            else:
                self.otvorenych += 1
                self.prudy[osoba] = s
        if stare is not None:
            self.zobud()
        try:
            yield s
        finally:
            if s is not None:
                with self.zamok:
                    self.otvorenych -= 1
                    if self.prudy.get(osoba) is s:
                        del self.prudy[osoba]

    def plati(self, osoba, telefon):
        z = self.j._zariadenia.get(telefon)
        return bool(z and z["telefon"] and z["osoba"] == osoba)

    def zapis(self, praca, *args):
        def spolu(db):
            with db.transakcia():
                return praca(db, *args)
        return self.j.sklad(spolu)

    @staticmethod
    def zrus_odber(db, osoba):
        """Správy pre telefón zaniknú s odberom. Tie, ktoré už idú bežnou cestou, ostanú, kým ňou neodídu."""
        db.zmen("DELETE FROM aplikacia_spravy WHERE osoba=%s AND ponuknuta<>%s", osoba, NAHRADA)
        db.zmen("DELETE FROM aplikacia_odbery WHERE osoba=%s", osoba)

    def odber(self, db, r, kto, hodnota):
        """Správy z domu do telefónu, v ktorom beží beh na pozadí. Prevezme ich ten istý kľúč, ktorý dostal obal pri zapnutí."""
        if hodnota == "0":
            self.zrus_odber(db, r.osoba)
            return {"ok": True, "pozadie_spravy": False, "spravy": False}
        if hodnota != "1":
            raise ValueError()
        if not self.smie(kto, "pozadie_spravy") or not self.j._telefon(r) or not kto.profil:
            raise Nedovolene(403, ZAKAZ)
        h = (self.j._zariadenia.get(r.zariadenie) or {}).get("pozadie")
        if not h:
            raise Nedovolene(409, BEZ_BEHU, spravy=False)
        stary = db.jeden("SELECT osoba FROM aplikacia_odbery WHERE osoba=%s", r.osoba)
        if stary:
            db.zmen("UPDATE aplikacia_odbery SET telefon=%s, odtlacok=%s WHERE osoba=%s", r.zariadenie, h, r.osoba)
        else:                                           # čísla pokračujú za správami, ktoré ešte idú bežnou cestou
            n = (db.jeden("SELECT MAX(cislo) AS n FROM aplikacia_spravy WHERE osoba=%s", r.osoba) or {}).get("n") or 0
            db.zmen("INSERT INTO aplikacia_odbery (osoba,telefon,odtlacok,posledne,potvrdene) VALUES (%s,%s,%s,%s,%s)",
                    r.osoba, r.zariadenie, h, n, n)
        return {"ok": True, "pozadie_spravy": True, "spravy": True}

    def zarad(self, data):
        """Vráti profily, pre ktoré sa už nemá volať notify. Opakovanie s tým istým číslom nič nepridá. Telefón s vypnutými
        oznámeniami správu nedostane, pôjde bežnou cestou."""
        if not self.j.dom.profil.suhlas("pozadie_spravy"):
            return []
        if "prevzate" in data:
            # Kým odosielateľ nepotvrdí výber cesty, telefón správu neuvidí.
            sql = ("UPDATE aplikacia_spravy SET poziadavka=NULL" if data["prevzate"] else "DELETE FROM aplikacia_spravy")
            self.j.sklad(lambda db: db.zmen(sql + " WHERE poziadavka=%s", data["poziadavka"]))
            self.zobud()
            return []
        znacka = odtlacok(str(data["znacka"]))
        obsah = json.dumps({k: data[k] for k in ("text", "potichu", "tlacidla") if k in data}, ensure_ascii=False)
        if len(obsah) > 8192 or not isinstance(data["text"], str) or not data["text"].strip():
            return []

        def vloz(db):
            prijali = []
            for r in db.riadky("SELECT * FROM aplikacia_odbery"):
                o = r["osoba"]
                kto = self.j.kto(o)
                if (not self.smie(kto, "pozadie_spravy") or not self.plati(o, r["telefon"]) or not kto.profil
                        or self.vypnute.get(o, 0) & DRUH):
                    continue
                if data.get("sukromne") and (not isinstance(data.get("osoby"), (list, set))
                                            or kto.profil not in data["osoby"]):
                    continue
                if not db.jeden("SELECT cislo FROM aplikacia_spravy WHERE osoba=%s AND znacka=%s", o, znacka):
                    n = r["posledne"] + 1
                    db.zmen("INSERT INTO aplikacia_spravy (osoba,cislo,znacka,kedy,obsah,poziadavka,oznamena) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                            o, n, znacka, self.j._ms(), obsah, data.get("poziadavka"), int(data.get("oznam", False)))
                    db.zmen("UPDATE aplikacia_odbery SET posledne=%s WHERE osoba=%s", n, o)
                    db.zmen("DELETE FROM aplikacia_spravy WHERE osoba=%s AND cislo<=%s AND ponuknuta<>%s", o, n - 200, NAHRADA)
                prijali.append(kto.profil)
            return prijali
        prijali = self.zapis(vloz)
        self.zobud()
        return prijali

    @staticmethod
    def _bez_poziadavky(spravy):
        """Správy po prvú, ktorej odosielateľ ešte nepotvrdil výber cesty. Poradie sa nepreskakuje."""
        for i, sprava in enumerate(spravy):
            if sprava["poziadavka"]:
                return spravy[:i]
        return spravy

    def _odber(self, db, osoba, telefon):
        r = db.jeden("SELECT telefon,potvrdene FROM aplikacia_odbery WHERE osoba=%s", osoba)
        return r if r and r["telefon"] == telefon else None

    def davka(self, db, osoba, telefon, po=0):
        """Ďalšie správy pre otvorené spojenie telefónu ako [(číslo, údaje pre telefón)], None, keď odber už tomuto telefónu nepatrí.
        Kým je aplikácia v telefóne zamknutá, ide len druh a veta, čo robiť. `po` je posledná, ktorú toto spojenie už poslalo."""
        r = self._odber(db, osoba, telefon)
        if r is None:
            return None
        spravy = self._bez_poziadavky(db.riadky(
            "SELECT cislo,znacka,kedy,obsah,poziadavka FROM aplikacia_spravy WHERE osoba=%s AND cislo>%s AND kedy>%s "
            f"ORDER BY cislo LIMIT {DAVKA}", osoba, max(po, r["potvrdene"]), self.j._ms() - DEN))
        if spravy:
            db.zmen("UPDATE aplikacia_spravy SET ponuknuta=1 WHERE osoba=%s AND cislo<=%s AND ponuknuta=0", osoba, spravy[-1]["cislo"])
        zamok = (self.j._zariadenia.get(telefon) or {}).get("zamok") and not any(
            x.zariadenie == telefon and self.j._zije(x) and not self.j.zamknute(x)
            for x in self.j.relacie.copy().values())
        return [(s["cislo"], {"nadpis": NADPIS, "text": ZAMKNUTA, "znacka": s["znacka"]} if zamok else
                 {"nadpis": NADPIS, "text": json.loads(s["obsah"])["text"], "znacka": s["znacka"], "cas": s["kedy"] / 1000})
                for s in spravy]

    def odoslane(self, osoba, davka):
        """Čo bolo v poslednej dávke. Telefón pri ďalšom spojení povie poradím v nej, čo nezobrazil."""
        self._davky[osoba] = (davka[-1][0], [c for c, _ in davka])

    def prevezmi(self, db, osoba, telefon, posledna, vypnute, nezobrazene):
        """Telefón pri spojení potvrdí poslednú prevzatú dávku. Vráti správy pre bežnú cestu: čo z dávky nezobrazil (bity 1 a 2 sú
        kanály, od 4 poradie v dávke) a čo pri vypnutých oznámeniach ani nezobrazí. Neznáme číslo nič nepotvrdí. Správy pre bežnú
        cestu ostanú označené v rade, kým ňou naozaj neodídu (nahrad)."""
        self.vypnute[osoba] = vypnute
        r = self._odber(db, osoba, telefon)
        if r is None:
            return []
        nahrada, potvrdene = [], r["potvrdene"]
        if posledna > potvrdene and db.jeden("SELECT cislo FROM aplikacia_spravy WHERE osoba=%s AND cislo=%s AND ponuknuta=1",
                                              osoba, posledna):
            riadky = db.riadky("SELECT cislo,znacka,kedy,obsah FROM aplikacia_spravy WHERE osoba=%s AND cislo>%s AND cislo<=%s "
                               "AND ponuknuta=1 ORDER BY cislo", osoba, potvrdene, posledna)
            koniec, davka = self._davky.get(osoba, (None, ()))
            if koniec == posledna:
                zle = {c for i, c in enumerate(davka) if nezobrazene & (DRUH | 4 << i)}
            else:                                       # po reštarte sa nevie, čo bolo v dávke: radšej dvakrát než vôbec
                zle = {x["cislo"] for x in riadky} if nezobrazene else set()
            for x in riadky:
                if x["cislo"] in zle:
                    nahrada.append(x)
                else:
                    db.zmen("DELETE FROM aplikacia_spravy WHERE osoba=%s AND cislo=%s", osoba, x["cislo"])
            potvrdene = posledna
        if vypnute & DRUH:
            caka = self._bez_poziadavky(db.riadky(
                "SELECT cislo,znacka,kedy,obsah,poziadavka FROM aplikacia_spravy WHERE osoba=%s AND cislo>%s ORDER BY cislo LIMIT 200",
                osoba, potvrdene))
            nahrada += caka
            potvrdene = caka[-1]["cislo"] if caka else potvrdene
        for x in nahrada:
            db.zmen("UPDATE aplikacia_spravy SET ponuknuta=%s WHERE osoba=%s AND cislo=%s", NAHRADA, osoba, x["cislo"])
        if potvrdene != r["potvrdene"]:
            db.zmen("UPDATE aplikacia_odbery SET potvrdene=%s WHERE osoba=%s", potvrdene, osoba)
        return nahrada

    def nahrad(self, osoba, riadky):
        """Bežnou cestou, ako keby telefón správy nedostával. Zmaže sa len ten istý záznam a len po doručení. Čo sa nepodarí, ostane
        v rade, upratovanie to skúša znova (na_nahradu) a do piatich minút o tom povie správcom."""
        for x in riadky:
            kluc = (osoba, x["cislo"], x["znacka"])
            with self.zamok:
                if kluc in self._nahradza:              # to isté práve posiela iné vlákno
                    continue
                self._nahradza.add(kluc)
            zaznam = "FROM aplikacia_spravy WHERE osoba=%s AND cislo=%s AND znacka=%s AND kedy=%s"
            try:
                if not self.j.sklad(lambda db, x=x: db.jeden("SELECT cislo " + zaznam, osoba, x["cislo"], x["znacka"], x["kedy"])):
                    continue                            # medzitým odišla alebo zanikla
                if self.j._napis({osoba}, json.loads(x["obsah"])["text"], dorucit=True, telefonom=False):
                    self.j.sklad(lambda db, x=x: db.zmen("DELETE " + zaznam, osoba, x["cislo"], x["znacka"], x["kedy"]))
            except Exception:                           # databáza alebo Home Assistant práve nejde, ostatné správy to skúsia
                continue
            finally:
                with self.zamok:
                    self._nahradza.discard(kluc)

    @staticmethod
    def na_nahradu(db):
        """Správy, ktoré majú ísť bežnou cestou a ešte neodišli, ako {osoba: [riadky]}."""
        von = {}
        for x in db.riadky("SELECT osoba,cislo,znacka,kedy,obsah FROM aplikacia_spravy WHERE ponuknuta=%s ORDER BY osoba,cislo "
                           "LIMIT 200", NAHRADA):
            von.setdefault(x["osoba"], []).append(x)
        return von

    @staticmethod
    def zrus_polohu(db, o):
        for t in ("trasa", "divaci", "poloha"):
            db.zmen(f"DELETE FROM aplikacia_{t} WHERE osoba=%s", o)

    def volba(self, db, osoba):
        """Platné zdieľanie s dnešným súhlasom domácnosti aj človeka, inak None. Iná úloha (z dieťaťa je dospelý) súhlas zruší."""
        r = db.jeden("SELECT * FROM aplikacia_poloha WHERE osoba=%s", osoba)
        kto = self.j.kto(osoba)
        if (not r or not self.smie(kto, "poloha") or r["uloha"] != kto.uloha or r["suhlas"] != odtlacok(SUHLAS)
                or r["koniec"] <= self.j._ms()):
            return None
        r["divaci"] = [d["divak"] for d in db.riadky("SELECT divak FROM aplikacia_divaci WHERE osoba=%s", osoba)]
        return r

    def _cas(self, ms):
        return datetime.fromtimestamp(ms / 1000, ZoneInfo(self.j.dom.profil.casove_pasmo)).isoformat(timespec="seconds")

    def _miesto(self, v):
        """Posledná poloha: stav caka (ešte nič neprišlo), zive, alebo mlci (telefón sa dlho neozval), odkedy je na mieste a kedy
        sa naposledy ozval."""
        if v["kedy"] is None:
            return {"stav": "caka"}
        naposledy = v["naposledy"] or v["kedy"]
        return {"stav": "mlci" if self.j._ms() - naposledy > MLCI_MS else "zive", "sirka": v["sirka"], "dlzka": v["dlzka"],
                "presnost": v["presnost"] or 0, "od": self._cas(v["od"] or v["kedy"]), "naposledy": self._cas(naposledy)}

    @staticmethod
    def _clovek(o, kto):
        return {"osoba": o, "meno": kto.meno}

    def _mozni(self, o):
        """Koho si človek môže vybrať: iného dospelého člena. Hosť ani dieťa cudziu polohu nevidia."""
        return [self._clovek(d, k) for d in self.j._ludia
                if d != o and (k := self.j.kto(d)) and k.uloha in DOSPELI and self.smie(k, "poloha")]

    def _volby(self, db, o, kto, v):
        """Nastavenie jedného človeka. Stálych príjemcov ani iných čitateľov dom nemá, polohu vidí len ten, koho človek vybral."""
        mozni, vybrani = self._mozni(o), set(v["divaci"]) if v else set()
        return {**self._clovek(o, kto), "zapnute": bool(v), "uchovat": v["uchovat"] if v else 0, "koniec": v["koniec"] if v else None,
                "divaci": [m for m in mozni if m["osoba"] in vybrani], "stali": [], "citaju": [], "mozni": mozni,
                "historia": bool(db.jeden("SELECT kedy FROM aplikacia_trasa WHERE osoba=%s", o))}

    def _vidi(self, kto, v):
        """Len dospelý, ktorého človek vybral, a len kým je sám členom, ktorému to domácnosť dovolila."""
        return bool(v and kto and kto.osoba in v["divaci"] and kto.uloha in DOSPELI and self.smie(kto, "poloha"))

    def nastav(self, db, r, kto, u):
        """Každý dospelý len sám za seba, za dieťa jeho správca. Vypnutie vymaže všetky body, vymazanie čaká na potvrdenie."""
        o, akcia = u.get("osoba") or r.osoba, u.get("akcia")
        ciel = self.j.kto(o)
        if (not self.smie(ciel, "poloha") or kto.uloha not in DOSPELI
                or not (kto.spravca if ciel.uloha == "dieta" else o == r.osoba)):
            raise Nedovolene(403, ZAKAZ)
        teraz = self.j._ms()
        if akcia == "vypni":
            self.zrus_polohu(db, o)
            return {"sprava": "Zdieľanie polohy je vypnuté. Všetky uložené polohy sú vymazané."}
        if akcia == "vymaz":
            if u.get("potvrdene") != "ano":
                raise Nedovolene(409, VYMAZAT, otazka=VYMAZAT)
            db.zmen("DELETE FROM aplikacia_trasa WHERE osoba=%s", o)
            db.zmen("UPDATE aplikacia_poloha SET zaciatok=%s,obdobie=%s,kedy=NULL,sirka=NULL,dlzka=NULL,presnost=NULL,od=NULL,"
                    "naposledy=NULL WHERE osoba=%s", teraz + 1, secrets.token_urlsafe(16), o)
            return {"sprava": "História polohy je vymazaná."}
        if akcia != "potvrd":
            raise ValueError()
        if u.get("suhlas") != SUHLAS:
            raise Nedovolene(409, "Prečítajte si, prosím, aktuálny súhlas a potvrďte ho.")
        divaci = u.get("divaci", "")
        if divaci.count("[") > 1:
            raise ValueError()
        divaci = json.loads(divaci) if divaci.startswith("[") else divaci.split(",")
        dni, trvanie, mozni = int(u.get("uchovat", "0")), int(u.get("trvanie", "1")), {m["osoba"] for m in self._mozni(o)}
        if (not isinstance(divaci, list) or not 1 <= len(divaci) <= 100 or not 0 <= dni <= NAJVIAC_DNI
                or not 1 <= trvanie <= 365 or any(not isinstance(d, str) or d not in mozni for d in divaci)):
            raise ValueError()
        self.zrus_polohu(db, o)
        db.zmen("INSERT INTO aplikacia_poloha (osoba,uloha,suhlas,zaciatok,koniec,uchovat,obdobie) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                o, ciel.uloha, odtlacok(SUHLAS), teraz, teraz + trvanie * DEN, dni, secrets.token_urlsafe(16))
        for d in set(divaci):
            db.zmen("INSERT INTO aplikacia_divaci (osoba,divak) VALUES (%s,%s)", o, d)
        return {}

    def prehlad(self, db, r, kto, u=None):
        """/app/poloha: moje nastavenie a poloha, ľudia, ktorí mi ju ukazujú, správcovi deti a text súhlasu."""
        if not r.osoba or not self.smie(kto, "poloha"):
            raise Nedovolene(403, ZAKAZ)
        vysledok = self.nastav(db, r, kto, u) if u is not None else {}
        v = self.volba(db, r.osoba)
        ja = {**self._volby(db, r.osoba, kto, v), "smie": kto.uloha in DOSPELI, **(self._miesto(v) if v else {})}
        ludia, deti = [], []
        for o in self.j._ludia:
            clovek = self.j.kto(o)
            if o == r.osoba or not self.smie(clovek, "poloha"):
                continue
            v = self.volba(db, o)
            if self._vidi(kto, v):
                ludia.append({**self._clovek(o, clovek), "trasa": v["uchovat"] > 0, **self._miesto(v)})
            if kto.spravca and kto.uloha in DOSPELI and clovek.uloha == "dieta":
                deti.append(self._volby(db, o, clovek, v))
        return dict(vysledok, ok=True, ja=ja, ludia=ludia, deti=deti, suhlas=SUHLAS)

    def trasa(self, db, r, kto, u):
        """Body jedného dňa pre samotného človeka a toho, koho si vybral, najviac za dobu uchovania a nikdy spred obdobia."""
        o = u["osoba"]
        v = self.volba(db, o)
        if (not r.osoba or not self.smie(kto, "poloha") or not v or not v["uchovat"]
                or r.osoba != o and not self._vidi(kto, v)):
            raise Nedovolene(403, ZAKAZ)
        if not re.fullmatch(r"[1-9][0-9]{3}-[0-9]{2}-[0-9]{2}", u["den"]) or u["den"].startswith("9999"):
            raise ValueError()
        den = datetime.strptime(u["den"], "%Y-%m-%d").replace(tzinfo=ZoneInfo(self.j.dom.profil.casove_pasmo))
        od = max(int(den.timestamp() * 1000), self.j._ms() - v["uchovat"] * DEN, v["zaciatok"])
        do = int((den + timedelta(days=1)).timestamp() * 1000)
        body = db.riadky("SELECT kedy,sirka,dlzka FROM aplikacia_trasa WHERE osoba=%s AND kedy>=%s AND kedy<%s "
                         f"ORDER BY kedy LIMIT {TRASA_BODOV + 1}", o, od, do)
        if len(body) > TRASA_BODOV:                     # body sú od seba aspoň ZHODNY_MS, celý deň sa zmestí; inak radšej chyba než kus
            raise Nedovolene(503, "Trasa sa teraz nedá načítať celá. Skúste to, prosím, neskôr.")
        return {"ok": True, "body": [[b["kedy"], b["sirka"], b["dlzka"]] for b in body]}

    def poloha_z_telefonu(self, u):
        """/app/pozadie/poloha presne podľa Meranie.posli: kluc behu na pozadí, obdobie, co=body s body (Poloha.telo) alebo co=rovnaka.
        Vráti (stav, telo) podľa Poloha.odpoved a vybavene: 401 kľúč neplatí a telefón ho zahodí, 403 zdieľanie skončilo (s hlavičkou
        VYPNUTA telefón prestane merať), 409 nové obdobie v tele, 400 tvar, ktorý dom neprijme ani nabudúce, 429 priskoro, 503 skúsi to
        znova. Kto posiela, určuje len kľúč."""
        teraz, kluc = self.j._ms(), u.get("kluc", "")
        h = odtlacok(kluc) if KLUC.fullmatch(kluc) else None
        with self.zamok:
            if h in self._ozval and 0 <= teraz - self._ozval[h] < ROZOSTUP_MS:
                return 429, {"ok": False, "sprava": "Ďalšiu polohu pošlite o chvíľu."}
        telefon = self.telefon(h)
        if telefon is None:
            return 401, {"ok": False, "sprava": ZAKAZ}
        co = u.get("co")
        moje = body(u.get("body", "")) if co == "body" else []
        if co not in ("body", "rovnaka") or moje is None:
            return 400, {"ok": False, "sprava": "Tejto polohe nerozumiem. Aktualizujte, prosím, aplikáciu."}
        with self.zamok:
            self._ozval = {k: t for k, t in self._ozval.items() if 0 <= teraz - t < ROZOSTUP_MS}
            self._ozval[h] = teraz
        return self.zapis(self._prijmi, telefon[0], u.get("obdobie", ""), moje, co == "rovnaka", teraz)

    def _prijmi(self, db, osoba, obdobie, moje, rovnaka, teraz):
        """Body z telefónu pod súhlasom, ktorý platí práve teraz. Vek bodov sa ráta od príchodu žiadosti."""
        v = self.volba(db, osoba)
        if not v:
            return 403, {"ok": False, "sprava": "Zdieľanie polohy je vypnuté."}
        if not v["obdobie"]:                            # zdieľanie potvrdené skôr, než dom poznal obdobia
            v["obdobie"] = secrets.token_urlsafe(16)
            db.zmen("UPDATE aplikacia_poloha SET obdobie=%s WHERE osoba=%s", v["obdobie"], osoba)
        nove = 409, {"ok": False, "obdobie": v["obdobie"]}  # telefón značku hľadá v prvých 200 bajtoch tela (Meranie.OBDOBIE)
        if obdobie != v["obdobie"]:
            return nove
        if teraz < v["zaciatok"]:                       # hodiny domu sa vrátili pred začiatok obdobia, potvrdiť sa nedá nič
            return 503, {"ok": False, "sprava": "Skúste to, prosím, o chvíľu."}
        stare = None if v["kedy"] is None else (v["sirka"], v["dlzka"], v["presnost"] or 0, v["kedy"], v["od"] or v["kedy"])
        if rovnaka and stare is None:                   # „nič sa nezmenilo“ nestačí, kým dom nevie, kde telefón je
            return nove
        platne = [b for b in ((teraz - round(p * 1000), s, d, m) for p, s, d, m in moje) if b[0] >= v["zaciatok"]]
        miesto = stare
        for k, s, d, m in platne:
            if miesto and k <= miesto[3]:
                continue                                # oneskorený bod patrí len do trasy
            stoji = miesto and metre(miesto, (s, d)) <= max(MIESTO_M, min(m, 200))
            miesto = (s, d, m, k, miesto[4] if stoji else k)
        if miesto != stare:
            db.zmen("UPDATE aplikacia_poloha SET sirka=%s,dlzka=%s,presnost=%s,kedy=%s,od=%s WHERE osoba=%s", *miesto, osoba)
        # Živá je poloha len podľa „nič sa nezmenilo“ alebo podľa času nového merania. Nepoužiteľné ani oneskorené body ju neoživia.
        naposledy = teraz if rovnaka else max(v["naposledy"] or 0, miesto[3]) if miesto != stare else None
        if naposledy is not None:
            db.zmen("UPDATE aplikacia_poloha SET naposledy=%s WHERE osoba=%s", naposledy, osoba)
        hranica = max(v["zaciatok"], teraz - v["uchovat"] * DEN)
        for k, s, d, m in platne if v["uchovat"] else ():
            if k >= hranica and not db.jeden("SELECT kedy FROM aplikacia_trasa WHERE osoba=%s AND kedy>%s AND kedy<%s",
                                             osoba, k - ZHODNY_MS, k + ZHODNY_MS):
                db.zmen("INSERT INTO aplikacia_trasa (osoba,kedy,sirka,dlzka,presnost) VALUES (%s,%s,%s,%s,%s)", osoba, k, s, d, m)
        return 200, {"ok": True}

    def uprac(self, db):
        teraz = self.j._ms()
        for r in db.riadky("SELECT osoba FROM aplikacia_poloha"):
            o = r["osoba"]
            if v := self.volba(db, o):
                db.zmen("DELETE FROM aplikacia_trasa WHERE osoba=%s AND kedy<%s", o, teraz - v["uchovat"] * DEN)
            else:
                self.zrus_polohu(db, o)
        for r in db.riadky("SELECT osoba,telefon FROM aplikacia_odbery"):
            if not self.smie(self.j.kto(r["osoba"]), "pozadie_spravy") or not self.plati(r["osoba"], r["telefon"]):
                self.zrus_odber(db, r["osoba"])
        db.zmen("DELETE FROM aplikacia_spravy WHERE kedy<=%s OR (poziadavka IS NOT NULL AND kedy<=%s)",
                teraz - DEN, teraz - 30000)
        return db.riadky("SELECT osoba,cislo FROM aplikacia_spravy WHERE oznamena=0 AND kedy<=%s LIMIT 200", teraz - 300000)
