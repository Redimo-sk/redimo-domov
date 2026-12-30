"""Testy pre jadro/siet/sklad.py a schema/003_siet.sql.

Bez siete a bez MariaDB: sklad beží nad SQLite v pamäti, ktorá si tabuľky vytvorí zo skutočnej schémy.
Čas určujú uzávierky, nie hodiny. Domácnosti, kľúče aj texty sú vymyslené.
"""

import copy
import hashlib
import json
import random
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

import pytest

from test_siet_zapis import CAS, RA, hexa, kod, par, sol, telo, tri, vydany

from siet import preukaz as pr
from siet import sklad as sk
from siet import zapis
from siet.zapis import ChybaSiete, proto

import kardea_kanal as kanal

HLAVNY = par("hlavny").jwk["x"]
SCHEMA = (RA / "schema" / "003_siet.sql").read_text(encoding="utf-8")


# --- databáza a vymyslená sieť ------------------------------------------------------------------------


def schema_pre_sqlite():
    for meno, obsah in re.findall(r"CREATE TABLE IF NOT EXISTS `(\w+)` \((.*?)\n\) ENGINE", SCHEMA, re.S):
        stlpce = []
        for r in (r.strip().rstrip(",") for r in obsah.strip().splitlines()):
            if r.startswith("KEY"):
                continue
            r = re.sub(r"(`\w+`) enum\((.*?)\)", r"\1 text CHECK (\1 IN (\2))", r.replace(" unsigned", ""))
            stlpce.append(re.sub(r"(`\w+`) (?:var)?char\((\d+)\)", r"\1 text CHECK (length(\1) <= \2)", r))
        yield f"CREATE TABLE `{meno}` ({', '.join(stlpce)})"


class Sqlite:
    """Spojenie s rozhraním, aké má pymysql v režime autocommit."""

    def __init__(self):
        self.c = sqlite3.connect(":memory:", isolation_level=None)
        self.c.row_factory = lambda k, r: {s[0]: h for s, h in zip(k.description, r)}
        for prikaz in schema_pre_sqlite():
            self.c.execute(prikaz)
        self.begin, self.commit, self.rollback = (
            lambda p=p: self.c.execute(p) for p in ("BEGIN", "COMMIT", "ROLLBACK"))
        self.ozivene = 0

    def ping(self, reconnect):
        self.ozivene += reconnect

    @contextmanager
    def cursor(self):
        k = self.c.cursor()

        class Kurzor:
            fetchall = staticmethod(k.fetchall)
            rowcount = property(lambda self: k.rowcount)

            def execute(self, sql, args=()):
                k.execute(sql.replace("%s", "?"), args)
        yield Kurzor()


def novy_sklad(**kw):
    s = sk.Sklad(kanal.Ulozisko(Sqlite()), HLAVNY, **kw)
    assert s.pridaj_poverenie(POVERENIE).stav == "prijaty"
    return s


def tabulky(s) -> dict:
    """Celý obsah databázy bez ohľadu na poradie vkladania."""
    mena = [r["name"] for r in s.db.riadky("SELECT name FROM sqlite_master WHERE type='table'")]
    return {m: sorted(map(repr, s.db.riadky(f"SELECT * FROM {m}"))) for m in mena}


POVERENIE = pr.poverenie(par("hlavny"), uzol=kod("centrala"), pracovny=par("pracovny").jwk["x"],
                         seria=1, od_uzavierky=0)


class Svet:
    """Sieť, z ktorej si test berie uzávierky a zápisy. `s` je sklad, ktorý má všetko v poradí."""

    def __init__(self, uzly="abcd", dni=1, **kw):
        self.s, self.uzavierky, self.preukazy, self.konce = novy_sklad(**kw), [], [], {}
        self.napisanych = 0
        for m in ("centrala", *uzly):
            self.preukaz(vydany(m, do="2031-01-01"))
        for i in range(dni):
            self.uzavierka((date(2027, 1, 1) + timedelta(days=i)).isoformat())

    def preukaz(self, p):
        v = self.s.pridaj_preukaz(p)
        self.preukazy.append(p)
        return v

    def uzavierka(self, den, **zmeny):
        u = self.s.posledna()
        t = telo("uzavierka", cislo=u["cislo"] + 1, predosla=u["id"], den=den, **zmeny)
        self.uzavierky.append(t)
        assert self.s.pridaj_uzavierku(t, den).stav == "prijaty"
        return t

    def zapis(self, meno, druh="sprava", t=None, n=None, kluc=None, vloz=True, po=None, **zmeny):
        """Ďalší zápis uzla (alebo zápis nadväzujúci na `po`) ako (hlavička, telo)."""
        n = len(self.uzavierky) if n is None else n
        self.napisanych += 1        # každé telo má vlastnú soľ, inak by dva zápisy mohli mať rovnaké id
        t = t or telo(druh, sol=sol(f"zapis {self.napisanych}"), **zmeny)
        pred = po or self.konce.get(meno)
        k = par(kluc or f"{meno}-podpisovy")
        h = zapis.podpis_zapis(zapis.hlavicka(
            druh, t, uzol=kod(meno), kid=k.kid, cislo=pred[0]["cislo"] + 1 if pred else 1,
            predosly=pred and zapis.id_zapisu(pred[0]), cas=CAS,
            uzavierka=(n, zapis.id_uzavierky(self.uzavierky[n - 1]))), k)
        if not po:
            self.konce[meno] = (h, t)
        if vloz:
            v = self.s.vloz(h, t)
            assert v.stav == "prijaty", v
        return h, t

    def sklad(self, uzavierok=None, **kw):
        """Iný uzol s tými istými preukazmi a uzávierkami, zatiaľ bez denníkov."""
        s = novy_sklad(**kw)
        for p in self.preukazy:
            s.pridaj_preukaz(p)
        for u in self.uzavierky[:uzavierok]:
            assert s.pridaj_uzavierku(u, u["den"]).stav == "prijaty"
        return s


def vymen(z, do):
    """Jeden smer výmeny so susedom presne podľa toho, čo ponúkne sklad."""
    ponuka = z.chyba_druhemu(do.suhrn())
    for kluc, prijmi in (("odchody", do.prijmi_odchod), ("poverenia", do.pridaj_poverenie),
                         ("uzavierky", lambda u: do.pridaj_uzavierku(u, u["den"])),
                         ("preukazy", do.pridaj_preukaz), ("zrusenia", do.pridaj_zrusenie)):
        for x in ponuka[kluc]:
            prijmi(x)
    for h, t in z.daj(do.nezname(ponuka["zapisy"])) + z.daj(do.chybajuce_tela()):
        do.vloz(h, t)


def id(z):
    return zapis.id_zapisu(z[0])


def stav_tela(s, z):
    return s._zapis(id(z))["telo_stav"]


# --- schéma ----------------------------------------------------------------------------------------------


def test_kazda_tabulka_s_uzlom_sa_pri_odchode_vycisti():
    s_uzlom = {m for m, obsah in re.findall(r"EXISTS `(\w+)` \((.*?)\n\) ENGINE", SCHEMA, re.S)
               if re.search(r"^\s*`uzol`", obsah, re.M)}
    assert s_uzlom == set(sk.TABULKY_UZLA) | {"siet_listy"}


# --- prijatie zápisov ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("semienko", range(6))
def test_poradie_ani_opakovanie_nerozhoduje(semienko):
    svet = Svet(dni=3)
    davka = [svet.zapis("a", n=1 + i // 3) for i in range(7)]
    davka += [svet.zapis("b", "riesenie", n=2), svet.zapis("a", "vymaz", zapis=id(davka[2]))]
    davka.append(svet.zapis("centrala", "vymaz", zapis=id(davka[7])))
    druhy, nahoda = svet.sklad(uzavierok=1), random.Random(semienko)
    kroky = [("z", z) for z in davka * 2] + [("t", z) for z in davka[:3]]
    nahoda.shuffle(kroky)
    for i, u in ((nahoda.randrange(len(kroky)), u) for u in svet.uzavierky[1:]):
        kroky.insert(i, ("u", u))
    for _ in range(2):      # uzávierka mimo poradia sa ponúkne znova
        for co, x in kroky:
            if co == "u":
                druhy.pridaj_uzavierku(x, x["den"])
            else:
                druhy.vloz(x[0], x[1] if co == "z" else None)
    assert tabulky(druhy) == tabulky(svet.s)
    assert [stav_tela(druhy, z) for z in (davka[2], davka[7], davka[0])] == ["zmazane", "zmazane", "mam"]


def test_zapis_bez_predosleho_pocka():
    svet = Svet()
    z1, z2 = svet.zapis("a"), svet.zapis("a")
    s = svet.sklad()
    assert (s.vloz(*z2).stav, s.vloz(*z2).dovod) == ("caka", "predosly")
    assert s.dennik(kod("a")) == [] and s.daj([id(z2)]) == []
    assert s.vloz(*z1).stav == "prijaty"
    assert [t for _, t in s.dennik(kod("a"))] == [z1[1], z2[1]]


def test_podvrhnuty_podpis_a_zmenene_telo():
    svet = Svet()
    h, t = svet.zapis("a", vloz=False)
    s = svet.s
    cudzi = zapis.podpis_zapis({k: v for k, v in h.items() if k != "sig"}, par("b-podpisovy"))
    assert s.vloz(cudzi, t).dovod == "podpis"
    assert s.vloz({**h, "cas": "2027-01-12T11:00:00Z"}, t).dovod == "podpis"
    assert s.vloz({**h, "navyse": 1}, t).dovod == "tvar"
    v = s.vloz(h, {**t, "text": "Podvrhnutý text."})
    assert (v.stav, v.dovod, v.telo) == ("prijaty", "telo_nesedi", "chyba") and "iného uzla" in v.text
    assert s.chybajuce_tela() == [zapis.id_zapisu(h)]
    assert s.vloz(h, t).telo == "mam"       # správne telo od iného suseda sa prijme
    neznamy = Svet("e").zapis("e")
    assert (s.vloz(*neznamy).stav, s.vloz(*neznamy).dovod) == ("odlozeny", "preukaz")


def test_zapis_s_chybnym_textom_nezastavi_dalsie():
    svet = Svet()
    adresa = "jana" + "@" + "domacnost" + ".sk"
    udaj = svet.zapis("a", vloz=False, text=f"Napíšte mi na {adresa}")
    dalsi = svet.zapis("a", vloz=False)
    v = svet.s.vloz(*udaj)
    assert (v.stav, v.dovod, v.telo) == ("prijaty", "udaje", "odmietnute")
    assert adresa not in str(tabulky(svet.s)) and adresa not in v.text
    assert svet.s.vloz(*dalsi).stav == "prijaty"
    assert svet.s.mam_po(kod("a")) == (0, None)     # nepotvrdí text, ktorý nemá
    svet.zapis("a", "vymaz", zapis=id(udaj))
    assert svet.s.mam_po(kod("a"))[0] == 3
    zly = {**telo("sprava"), "navyse": 1}
    h = zapis.hlavicka("sprava", zly, uzol=kod("b"), kid=par("b-podpisovy").kid, cislo=1, predosly=None,
                       uzavierka=(1, hexa("u")), cas=CAS)
    assert svet.s.vloz(zapis.podpis_zapis(h, par("b-podpisovy")), zly).dovod == "telo_tvar"


def test_neznama_verzia_sa_ulozi_a_posle_dalej_ale_nevyhodnoti():
    svet = Svet()
    ciel = svet.zapis("a")
    t = {"sol": sol("v2"), "nove_pole": f"spomína {kod('b')}", "zapis": id(ciel)}
    h = {**zapis.hlavicka("vymaz", t, uzol=kod("a"), kid=par("a-podpisovy").kid, cislo=2, predosly=id(ciel),
                          uzavierka=ciel[0]["uzavierka"], cas=CAS), "v": 2, "pribudlo": 1}
    novsi = (zapis.podpis_zapis(h, par("a-podpisovy")), t)
    assert svet.s.vloz(*novsi).telo == "mam"
    assert stav_tela(svet.s, ciel) == "mam"         # výmaz v neznámom tvare sa nevykoná
    s = svet.sklad()
    vymen(svet.s, s)
    assert s.daj([id(novsi)]) == [novsi]
    s.prijmi_odchod(odchod("b"))
    assert stav_tela(s, novsi) == "zmazane"         # aj v novšom tvare sa kód uzla nájde


# --- rozdvojenie a výmena kľúčov ------------------------------------------------------------------------------


def test_rozdvojeny_dennik_ostane_cely_ako_dokaz():
    svet = Svet()
    z1 = svet.zapis("a")
    lavy, pravy, treti = (svet.zapis("a", po=z1, vloz=False) for _ in range(3))
    za_lavym, za_pravym = (svet.zapis("a", po=z, vloz=False) for z in (lavy, pravy))
    vsetky = [z1, lavy, pravy, za_lavym, za_pravym]
    stavy = []
    for poradie in (vsetky, vsetky[::-1]):
        s = svet.sklad()
        for z in poradie:
            s.vloz(*z)
        assert s.vloz(*treti).dovod == "rozdvojeny"
        stavy.append(tabulky(s))
    assert stavy[0] == stavy[1]
    assert [{zapis.id_zapisu(h) for h in d} for d in s.rozdvojenia(kod("a"))] == [
        {id(lavy), id(pravy)}, {id(za_lavym), id(za_pravym)}]
    assert len(s.dennik(kod("a"))) == 5 and s.rozdvojenia(kod("b")) == []


def test_stary_kluc_po_vymene():
    svet = Svet(dni=5)
    z1 = svet.zapis("a", n=2)
    novy_preukaz = vydany("a", seria=2, od=4, do="2031-01-01", podpisy=("pracovny", "a-obnovovaci"))
    zlodej_spatne = svet.zapis("a", n=3, po=z1, vloz=False)             # starý kľúč, staré číslo uzávierky
    zlodej_dalej = svet.zapis("a", n=5, po=zlodej_spatne, vloz=False)   # starý kľúč po výmene
    pravy = svet.zapis("a", n=4, kluc="a-podpisovy-2", po=z1, vloz=False)
    po_vymene = svet.sklad()
    assert po_vymene.pridaj_preukaz(novy_preukaz).stav == "prijaty"
    assert po_vymene.vloz(*z1).stav == "prijaty"        # históriu starý kľúč overuje ďalej
    assert po_vymene.vloz(*pravy).stav == "prijaty"
    assert po_vymene.vloz(*zlodej_spatne).dovod == "kluc"
    assert po_vymene.vloz(*zlodej_dalej).dovod == "kluc"
    neskoro = svet.sklad()                              # preukaz prišiel až po zápisoch zlodeja
    for z in (z1, zlodej_spatne, zlodej_dalej):
        assert neskoro.vloz(*z).stav == "prijaty"
    assert neskoro.vloz(*pravy) == sk.Vysledok("odlozeny", "kluc")
    neskoro.pridaj_preukaz(novy_preukaz)
    assert neskoro._zapis(id(zlodej_dalej)) is None
    assert neskoro.vloz(*pravy).stav == "prijaty"
    for s in (po_vymene, neskoro):
        assert [zapis.id_zapisu(h) for h, _ in s.dennik(kod("a"))] == [id(z1), id(pravy)]
        assert s.rozdvojenia(kod("a")) == []            # zlodej majiteľovi rozdvojenie nevyrobí
    assert po_vymene.suhrn() == neskoro.suhrn()


def test_vymaz_ukradnutym_klucom_sa_po_vymene_vrati():
    svet = Svet(dni=4)
    z1 = svet.zapis("a", n=1)
    vymaz = svet.zapis("a", "vymaz", n=4, zapis=id(z1))
    assert stav_tela(svet.s, z1) == "zmazane"
    svet.preukaz(vydany("a", seria=2, od=4, do="2031-01-01", podpisy=("pracovny", "a-obnovovaci")))
    assert svet.s._zapis(id(vymaz)) is None and stav_tela(svet.s, z1) == "chyba"
    assert svet.s.vloz(*z1).telo == "mam"


def test_zrusenie_preukazu():
    svet = Svet(dni=3)
    for z in (svet.zapis("a", n=1), svet.zapis("a", n=3)):
        pass
    udaje = {"uzol": kod("a"), "seria": 1, "od_uzavierky": 2}
    assert svet.s.pridaj_zrusenie(pr.zrusenie(par("a-podpisovy"), **udaje)).dovod == "podpis"
    assert svet.s.pridaj_zrusenie(pr.zrusenie(par("b-obnovovaci"), **udaje)).dovod == "podpis"
    pokyn = pr.zrusenie(par("pracovny"), **udaje, podpisal="centrala")
    svet.zapis("centrala", "zrusenie", dovod="ukradnuty_kluc", pokyn=pokyn)     # stačí, že príde v denníku
    assert [h["cislo"] for h, _ in svet.s.dennik(kod("a"))] == [1]
    assert svet.s.pridaj_zrusenie(pokyn).stav == "znamy" and svet.s.preukaz(kod("a")) is None


# --- preukazy ---------------------------------------------------------------------------------------------------


def test_preukaz_musi_vydat_centrala_a_serie_idu_po_poradi():
    svet = Svet("a")
    assert svet.s.pridaj_preukaz(vydany("b", podpisy=("b-podpisovy",))).dovod == "podpis"
    assert svet.s.pridaj_preukaz(vydany("b", seria=2, kluce=tri("b"))).stav == "odlozeny"
    assert svet.s.pridaj_preukaz(vydany("a", seria=2)).dovod == "vymena"
    iny = vydany("a", do="2030-05-05")
    assert svet.s.pridaj_preukaz(iny).dovod == "seria"      # vydaná séria sa neprepíše
    prezyvka = "0905" + " 123 456"
    assert svet.s.pridaj_preukaz(vydany("b", prezyvka=prezyvka)).dovod == "udaje"


def test_preukaz_od_rady_len_v_tichu_a_bez_hlasu():
    svet = Svet("a")
    clenovia = ("clen0", "clen1", "clen2")
    rada = [par(c).jwk["x"] for c in clenovia]
    svet.uzavierka("2027-01-02", vydal="rada", rada=rada)
    skoro = vydany("b", od=3, hlas=False, podpisy=clenovia[:2])
    assert svet.s.pridaj_preukaz(skoro).dovod == "podpis"       # nový uzol až po 30 dňoch ticha
    svet.uzavierka("2027-02-01", vydal="rada", rada=rada)
    assert svet.s.pridaj_preukaz(vydany("b", od=4, hlas=True, podpisy=clenovia)).dovod == "podpis"
    assert svet.s.pridaj_preukaz(vydany("b", od=4, hlas=False, podpisy=clenovia[:1])).dovod == "podpis"
    assert svet.preukaz(vydany("b", od=4, hlas=False, podpisy=clenovia[:2])).stav == "prijaty"
    svet.uzavierka("2027-02-02", vydal="rada", rada=rada)
    svet.zapis("b")
    assert kod("b") in svet.s.uzly()


def test_platnost_preukazu_sa_v_tichu_predlzi():
    svet = Svet("")
    svet.preukaz(vydany("a", do="2027-03-01"))
    svet.uzavierka("2027-03-02", vydal="rada")
    svet.zapis("a")
    svet.uzavierka("2027-03-03")        # centrála sa vrátila, preukaz mal byť obnovený
    h, t = svet.zapis("a", vloz=False)
    assert svet.s.vloz(h, t).dovod == "kluc"


def test_zneuzity_pracovny_kluc_centraly():
    svet = Svet("a", dni=3)
    svet.zapis("a", n=1), svet.zapis("a", n=3)
    p = pr.poverenie(par("hlavny"), uzol=kod("centrala"), pracovny=par("pracovny 2").jwk["x"], seria=2,
                     od_uzavierky=3, stare_plati=False)
    assert svet.s.pridaj_poverenie({**p, "seria": 3}).dovod == "podpis"
    assert svet.s.pridaj_poverenie(p).stav == "prijaty"
    assert svet.s.preukaz(kod("a")) is None and len(svet.s.dennik(kod("a"))) == 1
    assert svet.s.pridaj_preukaz(vydany("e", od=3)).dovod == "podpis"       # zlodej už nikoho nepridá
    znova = vydany("a", seria=2, od=3, kluce=tri("a"), podpisy=("pracovny 2",))
    assert svet.s.pridaj_preukaz(znova).stav == "prijaty" and svet.s.preukaz(kod("a")) == znova


# --- výmaz a odchod ------------------------------------------------------------------------------------------------


def test_vymaz_smie_autor_a_centrala():
    svet = Svet()
    z, balik = svet.zapis("a"), b"balik s riesenim"
    r = svet.zapis("a", "riesenie", odtlacok=hashlib.sha256(balik).hexdigest(), velkost=len(balik))
    assert svet.s.vloz_balik(b"cudzi balik").dovod == "balik"
    assert svet.s.vloz_balik(balik).stav == "prijaty" and svet.s.balik(r[1]["odtlacok"]) == balik
    svet.zapis("b", "vymaz", zapis=id(z))
    assert stav_tela(svet.s, z) == "mam"                    # cudzí výmaz nič nezmaže
    svet.zapis("a", "vymaz", zapis=id(z))
    svet.zapis("centrala", "vymaz", zapis=id(r), dovod="pravo")
    assert z[1]["text"] not in str(tabulky(svet.s)) and svet.s.balik(r[1]["odtlacok"]) is None
    v = svet.s.vloz(*z)                                     # zmazané telo ponúknuté znova
    assert (v.stav, v.dovod, v.telo) == ("znamy", "zmazane", "zmazane")
    assert svet.s.daj([id(z)]) == [(z[0], None)]


def odchod(meno, kluc=None, **kw):
    return pr.odchod(par(kluc or f"{meno}-obnovovaci"), uzol=kod(meno),
                     obnovovaci=par(f"{meno}-obnovovaci").jwk["x"], uzavierka=1, **kw)


def odchadzajuci(svet):
    """Uzol `x`, po ktorom ostali stopy vo všetkých tabuľkách. Vráti, čo sa po ňom nesmie nájsť."""
    s, x = svet.s, kod("x")
    p = vydany("x", od=1, do="2031-01-01", prezyvka="Lesná chata")
    svet.zapis("centrala", "preukaz", preukaz=p)            # preukaz prišiel v denníku centrály
    svet.preukazy.append(p)
    otazka = svet.zapis("x", text="Ako ticho nastaviť čerpadlo?")
    svet.zapis("b", tema=id(otazka), odpoved_na=id(otazka), text="Skúste nižšie otáčky.")
    svet.zapis("x", "riesenie", popis="Čerpadlo v noci spomalí.", odtlacok=hexa("balik x"))
    svet.zapis("c", "vetva", zakladatelia=[kod("b"), kod("c"), x])
    svet.zapis("centrala", "rozhodnutie", uzol=x, vysledok="uznane")
    svet.zapis("d", text=f"Uzol {x} mi veľmi pomohol.")
    s.pridaj_zrusenie(pr.zrusenie(par("x-obnovovaci"), uzol=x, seria=1, od_uzavierky=90))
    u = svet.uzavierka("2027-01-02", koren=zapis.koren([zapis.list_stromu(*q) for q in s.stvorice()]),
                       listov=len(s.stvorice()))
    assert s.pridaj_listy(u["cislo"], s.stvorice()).stav == "prijaty"
    udaje = {"uzol": x, "uzavierka": (2, zapis.id_uzavierky(u))}
    assert s.vloz_tep(zapis.tep(par("x-sietovy"), verzia="2027.1.3", cas=CAS, **udaje), TERAZ).stav == "prijaty"
    cislo, posledny = s.mam_po(kod("b"))
    s.vloz_potvrdenku(zapis.potvrdenka(par("x-sietovy"), predmet=kod("b"), cislo=cislo, id=posledny, **udaje))
    cislo, posledny = s.mam_po(x)
    s.vloz_potvrdenku(zapis.potvrdenka(par("b-sietovy"), predmet=x, cislo=cislo, id=posledny,
                                       **{**udaje, "uzol": kod("b")}))
    k = tri("x")
    return [x, "Lesná chata", "čerpadlo?", "Čerpadlo v noci", "veľmi pomohol", p["sol"],
            *(v.jwk["x"] for v in k.values()), k["podpisovy"].kid, k["sietovy"].kid]


TERAZ = datetime(2027, 1, 12, 10, 30, tzinfo=timezone.utc)


def najdene(s, stopy):
    obsah = str(tabulky(s))
    return [i for i, x in enumerate(stopy) if x in obsah]


def test_po_odchode_neostane_nikde_nic():
    svet = Svet()
    stopy = odchadzajuci(svet)
    assert najdene(svet.s, stopy) == list(range(len(stopy)))
    pred = {m for m, r in tabulky(svet.s).items() if kod("x") in str(r)}
    # Stopa bola naozaj v každej tabuľke. Váhy, katalóg a schránka rady majú vlastné skúšky (test_siet_useky.py,
    # test_siet_katalog.py, test_siet_rada_domu.py), vlastná skúsenosť tiež (test_siet_dovera.py).
    assert pred >= (set(sk.TABULKY_UZLA) - {"siet_vahy", "siet_katalog", "siet_rada", "siet_skusenosti"}) | {"siet_listy"}
    for zly in (odchod("x", "x-podpisovy"), odchod("x", "x-sietovy"), odchod("x", "b-obnovovaci"),
                odchod("x", "x-podpisovy", podpisal="centrala")):
        assert svet.s.prijmi_odchod(zly).dovod == "podpis"
    assert najdene(svet.s, stopy) == list(range(len(stopy)))
    assert svet.s.prijmi_odchod(odchod("x")).stav == "prijaty"
    assert najdene(svet.s, stopy) == []
    assert svet.s.prijmi_odchod(odchod("x")).stav == "znamy"
    odpovede = [t["text"] for _, t in svet.s.dennik(kod("b"))]
    assert odpovede == ["Skúste nižšie otáčky."]                # cudzie texty ostali
    listy = [r["odtlacok"] for r in svet.s.db.riadky("SELECT odtlacok FROM siet_listy")]
    assert zapis.koren(listy) == svet.uzavierky[1]["koren"]     # koreň sa dá spočítať ďalej


def test_starym_preukazom_sa_odideny_uzol_nevrati_ani_po_roku():
    svet = Svet()
    stopy = odchadzajuci(svet)
    zaloha, stary = svet.s.dennik(kod("x")), svet.preukazy[-1]
    preukaz_v_denniku = next(z for z in svet.s.dennik(kod("centrala")) if z[0]["druh"] == "preukaz")
    svet.s.prijmi_odchod(odchod("x"))
    for den in (None, "2027-05-02", "2028-02-01"):
        if den:
            svet.uzavierka(den)
        assert svet.s.pridaj_preukaz(stary).dovod == "odisiel"
        assert {svet.s.vloz(h, t).stav for h, t in zaloha} == {"odlozeny"}
        assert svet.s.vloz(*preukaz_v_denniku).telo == "zmazane"
        assert najdene(svet.s, stopy) == []
        doklad = svet.s.db.jeden("SELECT pokyn FROM siet_znacky")["pokyn"]
        assert (doklad is None) == (den is not None)            # doklad len 120 dní, potom len značka


def test_vypnuty_uzol_zmazane_nevrati():
    svet = Svet()
    stopy = odchadzajuci(svet)
    vypnuty, novy = svet.sklad(), svet.sklad()
    vymen(svet.s, vypnuty)
    assert kod("x") in str(tabulky(vypnuty))
    svet.s.prijmi_odchod(odchod("x"))
    vymen(vypnuty, svet.s)                      # vypnutý ponúkne, čo si pamätá
    assert najdene(svet.s, stopy) == []
    vymen(svet.s, vypnuty)
    assert najdene(vypnuty, stopy) == []
    # Uzol, ktorý pokyn nikdy nedostal, má značku z uzávierky centrály.
    svet.uzavierka("2027-06-10", odchody=[odchod("x")["znacka"]])
    assert kod("x") in str(tabulky(novy))
    novy.pridaj_uzavierku(svet.uzavierky[-1], "2027-06-10")
    assert najdene(novy, stopy) == []


def test_odchod_centralou_a_poistky():
    svet = Svet(dni=2)
    svet.zapis("a")
    assert svet.s.prijmi_odchod(odchod("centrala")).dovod == "centrala"
    svet.s.pridaj_poverenie(pr.poverenie(par("hlavny"), uzol=kod("centrala"), seria=2, od_uzavierky=2,
                                         pracovny=par("pracovny 2").jwk["x"]))
    assert svet.s.prijmi_odchod(odchod("a", "pracovny", podpisal="centrala")).dovod == "podpis"
    svet.uzavierka("2027-01-03", vydal="rada", odchody=[odchod("a")["znacka"]])
    assert svet.s.dennik(kod("a"))              # rada domácnosť nezmaže, len jej nedovolí nič pridať
    with pytest.raises(AssertionError, match="odisiel"):
        svet.zapis("a")
    assert svet.s.pridaj_preukaz(vydany("a", seria=2)).dovod == "odisiel"
    assert svet.s.prijmi_odchod(odchod("a", "pracovny 2", podpisal="centrala")).stav == "prijaty"
    assert svet.s.db.jeden("SELECT pokyn FROM siet_znacky")["pokyn"]        # doklad ide ďalej aj ostatným
    assert svet.s.prijmi_odchod(odchod("a", "pracovny 2", podpisal="centrala")).stav == "znamy"
    assert kod("a") not in str(tabulky(svet.s))


# --- lehoty ----------------------------------------------------------------------------------------------------------


def test_lehoty_podla_druhu():
    svet = Svet()
    stara = svet.zapis("a", text="Správa na rok.")
    svet.zapis("a", "hodnotenie"), svet.zapis("a", "poznatok")
    posledna = svet.zapis("b", text="Jediná správa.")
    svet.uzavierka("2027-12-31")
    assert stav_tela(svet.s, stara) == "mam"
    svet.uzavierka("2028-01-01")
    assert svet.s._zapis(id(stara)) is None and "Správa na rok." not in str(tabulky(svet.s))
    assert stav_tela(svet.s, posledna) == "uplynute"        # koniec denníka drží číslo, text nie
    assert svet.s.vloz(*stara).dovod == "uplynuty"
    novy = svet.sklad()                                     # denník sa začína až druhým zápisom
    vymen(svet.s, novy)
    assert tabulky(novy) == tabulky(svet.s)
    svet.zapis("a", n=3), svet.zapis("b", n=3)
    assert svet.s._zapis(id(posledna)) is None
    svet.uzavierka("2030-01-01")
    assert [h["druh"] for h, _ in svet.s.dennik(kod("a"))] == ["poznatok", "sprava"]


def test_medzera_sa_neodpusti_kym_mohla_byt_len_nedorucena():
    svet = Svet()
    z = [svet.zapis("a") for _ in range(3)]
    svet.uzavierka("2027-11-01")
    s = svet.sklad()
    assert s.vloz(*z[2]).stav == "caka"
    svet.uzavierka("2028-01-01")
    s.pridaj_uzavierku(svet.uzavierky[-1], "2028-01-01")
    assert s._zapis(id(z[2])) is None or stav_tela(s, z[2]) == "uplynute"


def test_zmena_lehoty_nemeni_tabulky():
    lehoty = copy.deepcopy(sk.nacitaj_lehoty())
    lehoty["druhy"]["poznatok"] = 1
    svet = Svet(lehoty=lehoty)
    svet.zapis("a", "poznatok"), svet.zapis("a", "preveruje")
    svet.uzavierka("2027-02-01")
    assert [h["druh"] for h, _ in svet.s.dennik(kod("a"))] == ["preveruje"]


def test_uzol_bez_cinnosti_zmizne_po_24_mesiacoch_a_30_dnoch(tmp_path):
    svet = Svet()
    balik = b"balik, ktory prezije"
    svet.zapis("a", "riesenie", odtlacok=hashlib.sha256(balik).hexdigest(), velkost=len(balik))
    svet.s.vloz_balik(balik)
    svet.uzavierka("2028-12-31")
    svet.zapis("b")
    assert not svet.s.upozornit_na_necinnost(kod("a"))
    svet.uzavierka("2029-01-01")
    assert svet.s.upozornit_na_necinnost(kod("a")) and not svet.s.upozornit_na_necinnost(kod("b"))
    svet.uzavierka("2029-01-30")
    assert svet.s.preukaz(kod("a"))
    svet.uzavierka("2029-01-31")
    assert kod("a") not in str(tabulky(svet.s)) and kod("c") not in str(tabulky(svet.s))
    assert set(svet.s.uzly()) == {kod("b"), kod("centrala")}        # centrála sa nečinnosťou nezmaže
    assert svet.s.balik(hashlib.sha256(balik).hexdigest()) == balik
    assert svet.s.pridaj_preukaz(svet.preukazy[1]).dovod == "odisiel"
    zle = tmp_path / "lehoty.json"
    zle.write_text(json.dumps({"druhy": {"sprava": 12}}), encoding="utf-8")
    with pytest.raises(ChybaSiete, match="každý druh"):
        sk.nacitaj_lehoty(zle)


# --- limity ------------------------------------------------------------------------------------------------------------


def test_limit_vyjde_rovnako_v_kazdom_poradi():
    svet = Svet()
    z = [svet.zapis("a", vloz=False) for _ in range(51)]
    vymaz = svet.zapis("a", "vymaz", po=z[48], zapis=id(z[0]), vloz=False)      # padesiaty zápis obdobia
    z = z[:49] + [vymaz]
    navyse = svet.zapis("a", po=vymaz, vloz=False)
    stavy = []
    for poradie in (z, z[::-1], random.Random(1).sample(z, len(z))):
        s = svet.sklad()
        for x in poradie:
            s.vloz(*x)
        assert s.vloz(*navyse) == sk.Vysledok("odmietnuty", "limit")
        assert [stav_tela(s, x) for x in z] == ["zmazane"] + ["mam"] * 9 + ["nad_limit"] * 39 + ["mam"]
        stavy.append(tabulky(s))
    assert stavy[0] == stavy[1] == stavy[2]
    svet.uzavierka("2027-01-02")
    s.pridaj_uzavierku(svet.uzavierky[-1], "2027-01-02")
    assert s.vloz(*svet.zapis("a", po=vymaz, vloz=False)).telo == "mam"         # po uzávierke znova smie


def test_limit_velkosti_a_urovne():
    urovne = {kod("b"): "overeny"}
    svet = Svet(uroven=lambda uzol, n: urovne.get(uzol, "novy"))
    velky = "Dlhý popis. " * 2000                          # asi 26 KiB
    for m, mam in (("a", 2), ("b", 3), ("centrala", 3)):
        z = [svet.zapis(m, text=velky) for _ in range(3)]
        assert [stav_tela(svet.s, x) for x in z] == ["mam"] * mam + ["nad_limit"] * (3 - mam)
    assert [r["telo_stav"] for r in svet.s.db.riadky(
        "SELECT telo_stav FROM siet_zapisy WHERE uzol=%s", kod("a"))].count("nad_limit") == 1


# --- uzávierky, strom a obnova ---------------------------------------------------------------------------------------------


def test_uzavierka_musi_nadvazovat_a_nebyt_z_buducnosti():
    svet = Svet(dni=2)
    u = svet.s.posledna()
    def t(**zmeny):
        return telo("uzavierka", **{"cislo": 3, "predosla": u["id"], "den": "2027-01-03", **zmeny})
    assert svet.s.pridaj_uzavierku(svet.uzavierky[1], "2027-01-03").stav == "znamy"
    for telo_u, dnes, dovod in (
            (t(cislo=2, listov=9), "2027-01-03", "ina_uzavierka"), (t(cislo=4), "2027-01-03", "uzavierka"),
            (t(predosla=hexa("x")), "2027-01-03", "retaz"), (t(den="2026-12-31"), "2027-01-03", "retaz"),
            (t(den="2029-01-03"), "2027-01-03", "hodiny"), (t(navyse=1), "2027-01-03", "tvar")):
        assert svet.s.pridaj_uzavierku(telo_u, dnes).dovod == dovod
    assert svet.s.pridaj_uzavierku(t(), "2027-01-02").stav == "prijaty"     # deň rezervy na časové pásma


def uzavri(svet, den):
    """Uzávierka s koreňom z denníkov, aké má sklad."""
    stvorice = svet.s.stvorice()
    u = svet.uzavierka(den, koren=zapis.koren([zapis.list_stromu(*q) for q in stvorice]), listov=len(stvorice))
    return u["cislo"], stvorice


def test_dokaz_ze_zapis_do_uzavierky_patri():
    svet = Svet()
    for m in "aabc":
        svet.zapis(m)
    n, stvorice = uzavri(svet, "2027-01-02")
    assert svet.s.pridaj_listy(n, stvorice[1:]).dovod == "ina_uzavierka"
    assert svet.s.pridaj_listy(n, [["x"]]).dovod == "tvar"
    assert svet.s.pridaj_listy(n, stvorice).stav == "prijaty"
    svet.zapis("a")
    d = svet.s.dokaz_konca(n, kod("a"))
    assert d["list"][2:] == [2, svet.s._ids()[kod("a")][1][1]]
    assert zapis.over_dokaz(svet.uzavierky[1]["koren"], zapis.list_stromu(*d["list"]), d["dokaz"])
    assert svet.s.dokaz_konca(n, kod("d")) is None
    svet.uzavierka("2027-04-02")
    assert svet.s.dokaz_konca(n, kod("a")) is None      # listy sa držia 90 dní


def odpoved(kto, s, vyzva=sol("vyzva"), **zmeny):
    """Čo uzol `kto` so skladom `s` odpovie na otázku, kde denník uzla `a` končí."""
    koniec = s._koniec(kod("a"))
    h = koniec and json.loads(koniec["hlavicka"])
    udaje = {"cislo": h["cislo"], "id": zapis.id_zapisu(h)} if h else {}
    u = s.posledna()
    return zapis.potvrdenka(par(f"{kto}-sietovy"), uzol=kod(kto), predmet=kod("a"), vyzva=vyzva,
                            uzavierka=(u["cislo"], u["id"]), **{**udaje, **zmeny}), h


def test_obnova_po_strate_disku():
    svet = Svet()
    for _ in range(3):
        svet.zapis("a")
    skor = [odpoved(k, svet.s) for k in "bcd"]
    svet.zapis("a")
    n, stvorice = uzavri(svet, "2027-01-02")
    svet.s.pridaj_listy(n, stvorice)
    svet.zapis("a")
    ja, vyzva, dokaz = svet.sklad(), sol("vyzva"), svet.s.dokaz_konca(n, kod("a"))
    odpovede = [odpoved(k, svet.s) for k in "bcd"]

    def nesmie(match, *args):
        with pytest.raises(ChybaSiete, match=match):
            ja.obnov_koniec(kod("a"), vyzva, *args)
        with pytest.raises(ChybaSiete, match="obnov_koniec"):
            ja.priprav(kod("a"), "sprava", telo("sprava"), CAS)
    nesmie("2 iné uzly, treba 3", odpovede[:2], dokaz)
    nesmie("2 iné uzly", odpovede[:2] + odpovede[:1], dokaz)                            # jeden uzol dvakrát
    nesmie("2 iné uzly", odpovede[:2] + [odpoved("d", svet.s, sol("ina"))], dokaz)      # stará odpoveď
    nesmie("2 iné uzly", odpovede[:2] + [odpoved("d", svet.s, cislo=900)], dokaz)       # vymyslené číslo
    nesmie("po číslo 5", odpovede, dokaz)                                               # ešte nie je stiahnutý
    for z in svet.s.dennik(kod("a"))[:3]:
        ja.vloz(*z)
    nesmie("Chýba dôkaz", skor, None)
    nesmie("po číslo 4", skor, dokaz)               # traja by zatajili štvrtý, prezradí ho uzávierka
    nesmie("nepatrí k poslednej", skor, {**dokaz, "list": [*dokaz["list"][:2], 3, dokaz["list"][3]]})
    vymen(svet.s, ja)
    assert ja.obnov_koniec(kod("a"), vyzva, odpovede, dokaz) == 5
    h = ja.priprav(kod("a"), "sprava", telo("sprava"), CAS)
    assert (h["cislo"], h["predosly"]) == (6, id(svet.konce["a"]))
    assert ja.vloz(zapis.podpis_zapis(h, par("a-podpisovy")), telo("sprava")).stav == "prijaty"
    with pytest.raises(ChybaSiete, match="obnov_koniec"):       # po reštarte sa zisťuje znova
        sk.Sklad(ja.db, HLAVNY).priprav(kod("a"), "sprava", telo("sprava"), CAS)


def test_prve_uzly_siete_a_vlastne_kontroly_pred_podpisom():
    s = novy_sklad()
    s.pridaj_preukaz(vydany("centrala", od=0))
    with pytest.raises(ChybaSiete, match="len centrála"):
        s.obnov_koniec(kod("a"), sol("v"), [], zaklada_siet=True)
    with pytest.raises(ChybaSiete, match="uzávierky"):
        s.obnov_koniec(kod("centrala"), sol("v"), [])
    s.obnov_koniec(kod("centrala"), sol("v"), [], zaklada_siet=True)
    assert s.priprav(kod("centrala"), "sprava", telo("sprava"), CAS)["uzavierka"] == [0, None]
    svet = Svet("ab")       # len dvaja ďalší: stačia všetci, ktorí sú
    svet.s.obnov_koniec(kod("a"), sol("vyzva"), [odpoved(k, svet.s) for k in ("b", "centrala")])
    for i in range(10):
        h = svet.s.priprav(kod("a"), "sprava", telo("sprava", text=f"Správa {i}."), CAS)
        svet.s.vloz(zapis.podpis_zapis(h, par("a-podpisovy")), telo("sprava", text=f"Správa {i}."))
    for dovod, druh, t in (("limit", "sprava", telo("sprava")), ("tvar", "sprava", telo("hlas")),
                           ("udaje", "sprava", telo("sprava", text="light" + ".kuchyna"))):
        with pytest.raises(ChybaSiete) as e:
            svet.s.priprav(kod("a"), druh, t, CAS)
        assert e.value.dovod == dovod
    assert svet.s.priprav(kod("a"), "vymaz", telo("vymaz"), CAS)["cislo"] == 11     # na výmaz limit nie je


# --- výmena, kópie, tep ---------------------------------------------------------------------------------------------------


def test_vymena_dorovna_rozdvojenie_aj_dieru():
    svet = Svet(dni=2)
    z = [svet.zapis("a", n=1) for _ in range(4)]
    for m in "bc":
        svet.zapis(m)
    druhy = svet.sklad(uzavierok=1)
    for x in z[:2]:
        druhy.vloz(*x)
    druhy.vloz(*svet.zapis("a", n=1, po=z[0], vloz=False))      # vie o druhej vetve denníka
    druhy.vloz(z[2][0])                                          # hlavička bez tela
    for _ in range(3):
        vymen(svet.s, druhy)
        vymen(druhy, svet.s)
    assert tabulky(druhy) == tabulky(svet.s)
    assert druhy.suhrn() == svet.s.suhrn() and len(druhy.rozdvojenia(kod("a"))) == 1
    assert not any(svet.s.chyba_druhemu(druhy.suhrn()).values())
    dalsi = svet.zapis("b")
    assert svet.s.chyba_druhemu(druhy.suhrn())["zapisy"] == [id(dalsi)]     # len to, čo naozaj chýba
    with pytest.raises(ChybaSiete, match="súhrn|Súhrn"):
        svet.s.chyba_druhemu({"odtlacok": "x"})


def test_ulozene_v_sieti_potvrdia_tri_ine_uzly_s_hlasom():
    svet = Svet()
    svet.preukaz(vydany("e", hlas=False))
    svet.zapis("a"), svet.zapis("a")
    u = svet.s.posledna()
    def potvrd(kto, cislo=2, kluc=None):
        return svet.s.vloz_potvrdenku(zapis.potvrdenka(
            par(kluc or f"{kto}-sietovy"), uzol=kod(kto), predmet=kod("a"), cislo=cislo,
            id=svet.s._ids()[kod("a")][cislo - 1][1], uzavierka=(1, u["id"])))
    assert potvrd("b", kluc="b-podpisovy").dovod == "podpis"
    assert [potvrd(k).stav for k in "abe"] == ["prijaty"] * 3
    potvrd("c", 1), potvrd("d")
    assert not svet.s.ulozene_v_sieti(kod("a"), kod("a"), 2)        # vlastná, bez hlasu a po staršie číslo
    assert svet.s.ulozene_v_sieti(kod("a"), kod("a"), 1)
    potvrd("c")
    assert potvrd("c", 1).stav == "znamy"
    assert svet.s.potvrdili(kod("a"), kod("a"), 2) == sorted(map(kod, "bcd"))


def test_drzitelia_sa_pri_zmene_presunu_len_nevyhnutne():
    uzly, baliky = [kod(f"u{i}") for i in range(40)], [hexa(f"b{i}") for i in range(60)]
    pred = {b: sk.drzitelia(b, uzly) for b in baliky}
    assert all(len(set(d)) == 7 for d in pred.values()) and pred == {b: sk.drzitelia(b, uzly[::-1]) for b in baliky}
    for b in baliky:
        bez = sk.drzitelia(b, uzly[1:])
        s_novym = sk.drzitelia(b, uzly + [kod("novy")])
        assert set(pred[b]) - set(bez) <= {uzly[0]} and set(s_novym) - set(pred[b]) <= {kod("novy")}
    assert set(sk.drzitelia(baliky[0], uzly[:3])) == set(uzly[:3])      # v malej sieti drží každý
    svet = Svet(uroven=lambda uzol, n: "oporny" if uzol == kod("b") else "novy")
    svet.preukaz(vydany("e", hlas=False))
    assert set(svet.s.drzitelia(baliky[0])) == {kod("a"), kod("c"), kod("d")}


def test_tep_drzi_len_posledny():
    svet = Svet(dni=3)
    def tep(kto, n, hodina, kluc=None):
        t = zapis.tep(par(kluc or f"{kto}-sietovy"), uzol=kod(kto), verzia="2027.1.3",
                      uzavierka=(n, zapis.id_uzavierky(svet.uzavierky[n - 1])), cas=f"2027-01-12T{hodina:02}:00:00Z")
        return svet.s.vloz_tep(t, TERAZ).dovod or t
    prvy = tep("a", 2, 8)
    assert tep("a", 2, 7) == tep("a", 1, 9) == "stary_tep" and svet.s.tep(kod("a")) == prvy
    novsi = tep("a", 2, 9)
    assert svet.s.tep(kod("a")) == novsi and svet.s.vloz_tep(novsi, TERAZ).stav == "znamy"
    assert tep("a", 3, 6) == svet.s.tep(kod("a"))           # novšia uzávierka je viac než čas
    assert tep("a", 3, 12) == "hodiny" and tep("a", 3, 9, "a-podpisovy") == "podpis"
    assert tep("centrala", 2, 9) == "stary_tep"             # centrála zo zálohy
    assert tep("centrala", 3, 9) == svet.s.tep(kod("centrala"))


# --- téma rozhovoru -----------------------------------------------------------------------------------------------------------


def test_tema_v_poradi_aj_s_medzerami():
    svet = Svet(dni=2)
    otazka = svet.zapis("a", text="Otázka?")
    t = id(otazka)
    o1 = svet.zapis("b", tema=t, odpoved_na=t, text="Odpoveď.")
    chyba = svet.zapis("c", tema=t, odpoved_na=id(o1), text="Nedoručené.")
    # Autor má pomalšie hodiny aj uzávierku, odpoveď preto vyzerá staršia než správa, na ktorú reaguje.
    o3 = svet.zapis("d", n=1, tema=t, odpoved_na=id(chyba), text="Ďakujem.")
    svet.zapis("a", text="Iná téma.")
    cela = svet.s.tema(t)
    assert [p["text"] for p in cela] == ["Otázka?", "Odpoveď.", "Nedoručené.", "Ďakujem."]
    s = svet.sklad()
    for z in (o3, o1):
        s.vloz(*z)
    assert [(p["id"], p["stav"]) for p in s.tema(t)] == [
        (t, "neznama"), (id(chyba), "neznama"), (id(o3), "mam"), (id(o1), "mam")]
    s.vloz(chyba[0]), s.vloz(*otazka)
    svet.zapis("b", "vymaz", zapis=id(o1))
    s.vloz(*svet.konce["b"])
    polozky = s.tema(t)
    assert {p["id"]: p["stav"] for p in polozky} == {t: "mam", id(o1): "zmazane", id(chyba): "chyba", id(o3): "mam"}
    poradie = [p["id"] for p in polozky]
    assert poradie.index(t) == 0 and poradie.index(id(chyba)) < poradie.index(id(o3))
    s.vloz(*chyba)
    assert [p["id"] for p in s.tema(t)] == [p["id"] for p in cela] and s.tema(hexa("nic")) == []
