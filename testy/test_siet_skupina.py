"""Testy pre jadro/siet/skupina.py, schema/004_skupina.sql, zálohu do skupiny v rd/zaloha.py a bin/domov skupina.

Sieť je falošná, v pamäti, a databáza je SQLite zo skutočnej schémy. Čas posúva test, nie hodiny. Domy, ľudia
a údaje sú vymyslení, heslá sa skladajú za behu.
"""

import asyncio
import dataclasses
import importlib.machinery
import importlib.util
import io
import json
import sys
import tarfile
from datetime import timedelta

import pytest

from testy.test_kroky import zamok_kroku  # noqa: F401

import test_siet_sklad as tss
from test_siet_clenstvo import Dom, Zariadenie, cislo, odmietne, t
from test_siet_zapis import RA, h32, kod as kod_uzla

import kardea_domacnost
import kardea_kanal as kanal
from rd import kroky as K
from rd import skupina as S
from rd import zaloha as Z
from rd.stroj import ChybaPrikazu, Stroj, Vystup
from siet import clenstvo as cl
from siet import skupina as sk
from siet import sluzba_skupiny as ss
from siet import zapis
from siet.zapis import proto

SCHEMA = "".join((RA / "schema" / s).read_text(encoding="utf-8") for s in ("004_skupina.sql", "009_siet_navrhy.sql"))
TREZOR = h32("trezor breza")
HESLO = "Slnko" + str(48213) + "xQ"         # vymyslené, aby ho nenašla ani vlastná kontrola
POKOJ = {"teploty": [{"kde": "Kuchyňa", "desatin": 214}], "otvorene": [], "nedostupnych": 0, "baterie": []}


# --- falošná sieť v pamäti -----------------------------------------------------------------------------------


class Uzol:
    def __init__(self, siet, meno, dom=None, semienko=None):
        self.siet, self.meno, self.dom = siet, meno, dom
        self.semienko, self.db = semienko or h32("sietovy " + meno), kanal.Ulozisko(tss.Sqlite())
        self.udaje, self.napisane, self.povedane, self.vykonane = {"stav": {"dom": POKOJ}}, [], [], []
        self.von = True             # či sa správy z tohto domu dostanú k ľuďom
        self.start()
        if dom:
            self.j.prijmi_domacnost(dom.d.listiny)
            self.j.nastav("nazov", f"Dom {meno}")

    def start(self):
        """Aj reštart: nové objekty nad tou istou databázou."""
        self.j = sk.Jadro(self.db, self.semienko, self.dom.uzol if self.dom else kod_uzla(self.meno),
                          teraz=lambda: self.siet.teraz, najdi_uzly=lambda z: [u.j.kluc for u in self.siet.uzly.values()])
        self.r = sk.Rozhovor(self.j)
        self.d = sk.Domaca(self.j, zdroje={p: lambda p=p: self.udaje.get(p) for p in sk.POLOZKY},
                           napis=self._napis, povedz=self._povedz, vykonaj=self._vykonaj,
                           citliva=lambda p: p["ciel"] != "light.kuchyna", citlive_z_domu=True)

    def _napis(self, osoby, text):
        if self.von:
            self.napisane.append((tuple(osoby), text))
        return self.von

    def _povedz(self, text):
        self.povedane.append(text)
        return self.von

    def _vykonaj(self, p):
        self.vykonane.append(p["id"])
        return True, "Hotovo."

    def texty(self, slovo=""):
        return [x for _, x in self.napisane if slovo in x]

    def potvrd(self, kto="Adam", druh=None):
        """Správca otvorí žiadosť v telefóne a potvrdí ju."""
        z = next(z for z in self.j.ziadosti() if druh in (None, z["druh"]))
        v = self.j.na_potvrdenie(z["id"])
        podpis = self.dom.tel[kto].potvrd(v["zaznam"], v["predosla"])["podpis"]
        self.j.potvrd(z["id"], {k: podpis[k] for k in ("kluc", "klient", "overovac", "sig")})

    def zmen(self, druh, kto="Adam", **polia):
        self.j.navrhni(druh, polia, "Skúška.")
        self.potvrd(kto, druh)


class Siet:
    def __init__(self):
        self.teraz, self.uzly, self.bez_spojenia, self.prud = sk._datum(t(200)), {}, set(), []

    def uzol(self, meno, *clenovia, dom=True):
        d = Dom(meno, "Adam") if dom else None
        for kto, uloha in clenovia:
            d.pridaj("Adam", kto, uloha, t(1))
        self.uzly[meno] = Uzol(self, meno, d)
        return self.uzly[meno]

    def spoj(self, a, kluc):
        """Jeden rozhovor. Kto nie je v sieti alebo mlčí, pre volajúceho neexistuje."""
        b = next((u for u in self.uzly.values() if u.j.kluc == kluc), None)
        kroky, dnu = a.r.rozhovor(kluc), None
        for _ in range(500):
            try:
                von = kroky.send(dnu)
            except StopIteration as e:
                return e.value
            dnu = None if b is None or b.meno in self.bez_spojenia else b.r.odpovedz(a.j.kluc, von)
            self.prud += [von, dnu or b""]
            if not dnu:
                kroky.close()
                return None
        raise AssertionError("rozhovor sa neskončil")

    def kolo(self):
        for a in list(self.uzly.values()):
            for kluc in sorted(a.r.clenovia()) if a.meno not in self.bez_spojenia else ():
                self.spoj(a, kluc)

    def minuty(self, n=1, stoja=()):
        for _ in range(n):
            self.teraz += timedelta(minutes=1)
            for u in self.uzly.values():
                if u.meno not in stoja:
                    u.d.tik()
                    assert u.d.chyby == {}
            self.kolo()

    def pripoj(self, stary, novy):
        kod = stary.j.vytvor_kod()["kod"]
        novy.j.zadaj_kod(kod)
        self.kolo()
        novy.potvrd(druh="skupina")
        self.kolo()
        stary.potvrd(druh="dom_skupiny")
        self.kolo()
        return kod


@pytest.fixture(autouse=True)
def schema(monkeypatch):
    monkeypatch.setattr(tss, "SCHEMA", SCHEMA)


def test_pred_nasadenim_skupiny_niet_kluca(monkeypatch):
    monkeypatch.setattr(tss, "SCHEMA", "")
    j = sk.Jadro(kanal.Ulozisko(tss.Sqlite()), None, None, teraz=lambda: t(200))
    assert j.kluc_skupiny() is None


@pytest.mark.parametrize("kod", [1146, 1045])
def test_pri_citani_kluca_sa_rozlisi_chybajuca_tabulka_od_chyby_databazy(kod):
    class Databaza:
        def jeden(self, sql, meno):
            assert meno == "kluc" and "skupina_nastavenie" in sql
            raise RuntimeError(kod, "Chyba databázy.")

    j = sk.Jadro(Databaza(), None, None, teraz=lambda: t(200))
    if kod == 1146:
        assert j.kluc_skupiny() is None
    else:
        with pytest.raises(RuntimeError, match="Chyba databázy"):
            j.kluc_skupiny()


@pytest.fixture
def trojica():
    """Breza je najstaršia. Cyril býva v breze a buku, v dube nie."""
    s = Siet()
    breza, buk = (s.uzol(m, ("Cyril", "dospely"), ("Ema", "dieta")) for m in ("breza", "buk"))
    dub = s.uzol("dub")
    breza.zmen("skupina", skupina="nova")
    s.pripoj(breza, buk)
    s.pripoj(breza, dub)
    s.minuty(2)
    return s, breza, buk, dub


def cisla(*uzly):
    return [u.dom.cislo for u in uzly]


# --- spojenie domov ---------------------------------------------------------------------------------------------


def test_domy_sa_spoja_kodom_a_potvrdenim_na_oboch_stranach():
    s = Siet()
    breza, buk = s.uzol("breza"), s.uzol("buk")
    breza.zmen("skupina", skupina="nova")
    kod = breza.j.vytvor_kod()["kod"]
    assert len(kod) == 14 and proto.b64url(breza.semienko) not in kod
    buk.j.zadaj_kod(kod.lower().replace("-", " "))
    s.kolo()
    assert breza.j.ostatne() == [] and breza.j.ziadosti() == []             # samotný kód nič neotvorí
    assert breza.j.parovanie()["kontrolne"] == buk.j.parovanie()["kontrolne"]
    buk.potvrd(druh="skupina")
    s.kolo()
    assert breza.j.ostatne() == [] and buk.j.kluc_skupiny() is None         # jedna strana nestačí
    breza.potvrd(druh="dom_skupiny")
    s.minuty(2)
    assert breza.j.skupina().zlozenie() == buk.j.skupina().zlozenie() == cisla(breza, buk)
    assert breza.j.kluc_skupiny() == buk.j.kluc_skupiny() is not None
    assert breza.j.parovanie() is None and buk.j.parovanie() is None
    ulozene = json.dumps(breza.db.riadky("SELECT * FROM skupina_nastavenie"))
    assert proto.b64url(breza.j.kluc_skupiny()[1]) not in ulozene           # kľúč nie je v databáze čitateľný


def test_kod_plati_desat_minut_raz_a_neda_sa_hadat():
    s = Siet()
    breza, buk, dub = (s.uzol(m) for m in ("breza", "buk", "dub"))
    breza.zmen("skupina", skupina="nova")
    k = breza.j.vytvor_kod()
    buk.j.zadaj_kod(k["qr"])
    s.teraz += timedelta(minutes=10)
    s.kolo()
    assert breza.j.parovanie() is None                                      # starý kód
    k = breza.j.vytvor_kod()
    buk.j.zadaj_kod(k["qr"])
    s.kolo()
    dub.j.zadaj_kod(k["qr"])
    s.kolo()
    assert breza.j.parovanie()["dom"] == buk.dom.cislo and dub.j.parovanie()["kto"] is None     # len na jeden raz
    k = breza.j.vytvor_kod()
    zly = k["kod"][:5] + ("0000-0000" if k["kod"][5:] != "0000-0000" else "1111-1111")
    dub.j.zadaj_kod(zly)
    for _ in range(sk.KOD_POKUSOV):
        assert breza.j.nastavenie("pozvanka")
        assert s.spoj(dub, breza.j.kluc) is None
    assert breza.j.nastavenie("pozvanka") is None
    odmietne("kod", dub.j.zadaj_kod, "ABC")


def test_dalsi_dom_prida_len_najstarsi(trojica):
    s, breza, buk, dub = trojica
    odmietne("dom", buk.j.vytvor_kod)
    kod = breza.j.vytvor_kod()["kod"]
    odmietne("skupina", dub.j.zadaj_kod, kod)
    assert breza.j.skupina().zlozenie() == dub.j.skupina().zlozenie() == cisla(breza, buk, dub)
    assert len({u.j.kluc_skupiny() for u in (breza, buk, dub)}) == 1


# --- výmena -----------------------------------------------------------------------------------------------------------


def test_kazda_polozka_ma_tvar_a_zdroj():
    assert set(sk.POLOZKY) == (cl.SPOLOCNE | cl.OSOBNE) - {"zaloha"}         # záloha ide po zašifrovaných kúskoch
    assert all(p.zdroj and p.minut >= 1 and 0 < p.velkost <= 40000 and p.pocet for p in sk.POLOZKY.values())


def test_kopia_je_len_na_citanie_a_nesie_dom(trojica):
    s, breza, buk, dub = trojica
    k, = dub.j.kopie(breza.dom.cislo, "stav")
    assert (k.dom, k.nazov, k.telo["teploty"][0]["desatin"]) == (breza.dom.cislo, "Dom breza", 214)
    with pytest.raises(TypeError):
        k.telo["otvorene"] = []
    with pytest.raises(dataclasses.FrozenInstanceError):
        k.dom = dub.dom.cislo
    assert {r["polozka"] for r in dub.db.riadky("SELECT polozka FROM skupina_vlastne")} == {"stav", "dom"}
    pred = len(s.prud)
    s.minuty()
    assert max(map(len, s.prud[pred:])) < 3000                              # čo sa nezmenilo, znova nejde


def test_poplach_pocas_vypadku_pride_raz_s_povodnym_casom(trojica):
    s, breza, buk, dub = trojica
    s.bez_spojenia.add("breza")
    s.minuty()
    od = sk._cas(s.teraz)
    breza.udaje["poplachy"] = {"p1": {"druh": "voda", "kde": "Kúpeľňa", "od": od, "do": None}}
    s.minuty(20)
    breza.start()                                                           # medzitým sa služba reštartovala
    breza.udaje["poplachy"] = {}
    s.minuty(2)
    s.bez_spojenia.clear()
    pred = len(s.prud)
    s.minuty(3)
    for u in (buk, dub):
        k, = u.j.kopie(breza.dom.cislo, "poplachy")
        assert k.kedy == od and k.telo["od"] == od and k.telo["do"] > od
        assert len(u.texty("poplach voda")) == 1 and sk._ukaz_cas(od) in u.texty("poplach voda")[0]
        assert u.povedane == []                                             # starý sa už nahlas nehovorí
    assert len(s.prud) > pred
    s.teraz += timedelta(minutes=1)
    breza.udaje["poplachy"] = {"p2": {"druh": "dym", "kde": "Kuchyňa", "od": sk._cas(s.teraz), "do": None}}
    breza.d.tik()
    assert breza.j.prednost_caka()
    prvy = next(breza.j.na_odoslanie(buk.dom.cislo))
    assert prvy[0] is True and prvy[1]["polozka"] == "poplachy"              # poplach má prednosť pred všetkým
    s.kolo()
    assert not breza.j.prednost_caka()
    s.minuty(2)
    assert [len([x for x in u.povedane if "dym" in x]) for u in (buk, dub)] == [1, 1]


def test_heslo_v_nastaveni_modulu_neodide(trojica):
    s, breza, buk, dub = trojica
    s.prud.clear()
    breza.udaje["nastavenia"] = {
        "kamery": {"zapnute": True, "udaje": json.dumps({"nvr": {"adresa": "192.0.2.10", "heslo": HESLO}})},
        "hudba": {"zapnute": True, "udaje": json.dumps({"poznamka": f"wifi heslo je {HESLO}"})},
        "kurenie": {"zapnute": True, "udaje": json.dumps({"noc": 18.5, "token": None})}}
    s.minuty(16)
    for u in (buk, dub):
        assert [k.kluc for k in u.j.kopie(breza.dom.cislo, "nastavenia")] == ["kurenie"]
    assert HESLO not in json.dumps([breza.db.riadky(f"SELECT * FROM {m}") for m in ("skupina_vlastne", "skupina_nastavenie")])
    text = "\n".join(sk.vety_stavu(breza.j))
    assert "nastavenia/kamery" in text and "nastavenia/hudba" in text and HESLO not in text
    # Rovnaká kontrola pri prijatí: dom, ktorý ju obíde, heslo inému neuloží.
    m = {"t": "zaznam", "polozka": "nastavenia", "kluc": "tv", "osoba": None, "cislo": 2 ** 40, "kedy": breza.j.cas,
         "telo": {"zapnute": True, "udaje": json.dumps({"pin": 1234})}}
    buk.j.prijmi_spravu(breza.dom.cislo, proto.canonical(m))
    assert "tv" not in [k.kluc for k in buk.j.kopie(breza.dom.cislo, "nastavenia")]
    m["telo"]["udaje"] = "{}"
    buk.j.prijmi_spravu(breza.dom.cislo, proto.canonical(m))
    assert "tv" in [k.kluc for k in buk.j.kopie(breza.dom.cislo, "nastavenia")]
    odmietne("tajomstvo", breza.j.oznam, f"heslo: {HESLO}")


def test_neplatna_sprava_nic_nepokazi(trojica):
    s, breza, buk, dub = trojica
    pred = tss.tabulky(buk.j)
    dobra = {"t": "zaznam", "polozka": "stav", "kluc": "dom", "osoba": None, "cislo": 2 ** 40, "kedy": buk.j.cas, "telo": POKOJ}
    for zla in (b"", b"[]", b"\xff", {"t": "hesla"}, {**dobra, "polozka": "hesla"}, {**dobra, "polozka": "obraz"},
                {**dobra, "telo": {"teploty": "teplo"}}, {**dobra, "cislo": 0}, {**dobra, "navyse": 1}, {"t": "drzim", "zaloha": "a" * 64}):
        buk.j.prijmi_spravu(breza.dom.cislo, zla if isinstance(zla, bytes) else proto.canonical(zla))
    buk.j.prijmi_spravu(Dom("cudzi", "Hana").cislo, proto.canonical(dobra))
    assert tss.tabulky(buk.j) == pred
    cudzi = s.uzol("cudzi")
    for znak in (b"", b"\x01", b"\x02", b"\x03"):
        assert buk.r.odpovedz(cudzi.j.kluc, znak + b"x" * 80) is None        # cudzí uzol dostane len mlčanie


def test_osobne_veci_len_do_domov_cloveka(trojica):
    s, breza, buk, dub = trojica
    cyril = cislo("o_", "Cyril")
    breza.udaje["o_cloveku"] = {("znalost/1", cyril): {"text": "Cyril rád ráno číta."}}
    s.minuty(16)
    assert all(u.j.kopie(polozka="o_cloveku", pre=cyril) == [] for u in (buk, dub))          # ešte nesúhlasil
    breza.zmen("moj_dom", "Cyril", osoba=cyril, do=buk.dom.cislo, stav="plati")
    s.minuty(2)
    assert buk.j.kopie(polozka="o_cloveku", pre=cyril) == []                                # stačiť nesmie jeden dom
    buk.zmen("moj_dom", "Cyril", osoba=cyril, do=breza.dom.cislo, stav="plati")
    s.minuty(2)
    k, = buk.j.kopie(polozka="o_cloveku", pre=cyril)
    assert k.osoba == cyril and "číta" in k.telo["text"]
    assert buk.j.kopie(polozka="o_cloveku") == [] and buk.j.kopie(polozka="o_cloveku", pre=cislo("o_", "Adam")) == []
    assert not dub.db.riadky("SELECT * FROM skupina_cudzie WHERE osoba<>''")
    assert not dub.db.riadky("SELECT * FROM skupina_suhlasy")                               # ani to, kde ešte býva
    breza.zmen("moj_dom", "Cyril", osoba=cyril, do=buk.dom.cislo, stav="zrusene")
    s.minuty(2)
    assert not buk.db.riadky("SELECT * FROM skupina_cudzie WHERE osoba<>''")


def test_vypnuta_polozka_sa_zmaze_a_po_zapnuti_vrati(trojica):
    s, breza, buk, dub = trojica
    adam = cislo("o_", "Adam")
    breza.udaje["pamat"] = {"znalost/1": {"text": "Kotol je v pivnici.", "kategoria": None}}
    breza.udaje["pritomnost"] = {(adam, adam): {"doma": True, "miesto": None, "od": None}}
    s.minuty(16)
    assert len(buk.j.kopie(breza.dom.cislo, "pamat")) == len(buk.j.kopie(breza.dom.cislo, "pritomnost")) == 1
    buk.zmen("polozka", polozka="pamat", zapnute=False, osoba=None)          # vypne ju ten, kto prijíma
    breza.zmen("polozka", polozka="pritomnost", zapnute=False, osoba=adam)  # dospelý len svoju prítomnosť
    s.minuty(2)
    assert buk.j.kopie(polozka="pamat") == [] and len(dub.j.kopie(polozka="pamat")) == 1
    assert buk.j.kopie(polozka="pritomnost") == dub.j.kopie(polozka="pritomnost") == []
    buk.zmen("polozka", polozka="pamat", zapnute=True, osoba=None)
    s.minuty(2)
    assert len(buk.j.kopie(breza.dom.cislo, "pamat")) == 1
    breza.udaje["pamat"] = {}                                               # zmazané doma sa zmaže všade
    s.minuty(16)
    assert buk.j.kopie(polozka="pamat") == dub.j.kopie(polozka="pamat") == []


def test_odchod_domu_novy_kluc_a_vymaz(trojica):
    s, breza, buk, dub = trojica
    stary = breza.j.kluc_skupiny()
    dub.j.uloz_vlastne("riesenia", {"r1": {"nazov": "Tichšie čerpadlo", "modul": None, "text": "Znížiť výkon v noci."}})
    dub.j.vloz_zalohu(b"zasifrovana zaloha duba")
    s.minuty(3)
    assert breza.db.riadky("SELECT * FROM skupina_zalohy WHERE dom=%s", dub.dom.cislo)
    dub.zmen("skupina", skupina=None)
    assert dub.j.kopie() == [] and dub.j.kluc_skupiny() is None              # kópie ostatných zmaže hneď aj on
    s.minuty(3)
    for u in (breza, buk):
        assert u.j.skupina().zlozenie() == cisla(breza, buk)
        assert u.j.kluc_skupiny() not in (None, stary)
        assert {k.polozka for k in u.j.kopie(dub.dom.cislo)} == {"riesenia"}
    assert breza.j.kluc_skupiny() == buk.j.kluc_skupiny()
    assert dub.j.nastavenie("rozlucka") is None and dub.r.clenovia() == set()
    # So starým kľúčom sa už nedostane k ničomu.
    dub.r._spojka = sk.Spojka(dub.j, stary[1], dub.r.strop)
    dub.r._spojka.domy = {breza.j.kluc: breza.dom.cislo}
    assert breza.r.odpovedz(dub.j.kluc, b"\x01" + dub.r._spojka._zabal(breza.j.kluc, [])) is None
    # Zálohu mu ešte podržia, do 30 dní ju zmažú.
    s.teraz += timedelta(days=28)
    s.minuty()
    assert breza.db.riadky("SELECT * FROM skupina_zalohy WHERE dom=%s", dub.dom.cislo)
    s.teraz += timedelta(days=1)
    s.minuty()
    assert not breza.db.riadky("SELECT * FROM skupina_zalohy WHERE dom=%s", dub.dom.cislo)
    assert not breza.db.riadky("SELECT * FROM skupina_kusky")


def test_odobraty_dom_sa_to_dozvie(trojica):
    s, breza, buk, dub = trojica
    breza.j.navrhni("dom_skupiny", {"domacnost": dub.dom.cislo, "stav": "zrusene"}, "Odobrať dom.")
    breza.potvrd(druh="dom_skupiny")
    s.minuty(2)
    assert dub.j.skupina() is None and dub.j.kopie() == [] and dub.j.kluc_skupiny() is None
    assert buk.j.skupina().zlozenie() == cisla(breza, buk) and buk.j.kluc_skupiny() == breza.j.kluc_skupiny()


def odober(rozhoduje, dom, kto="Adam"):
    kod, riadky = sk.prikaz(rozhoduje.j, "odober", f"Dom {dom.meno}")
    assert kod == sk.TREBA_CLOVEKA and f"Dom {dom.meno}" in riadky[0]
    rozhoduje.potvrd(kto, "dom_skupiny")


def test_ukradnuty_dom_sa_odoberie_a_nic_uz_nedostane_ani_neprikaze(trojica):
    s, breza, buk, dub = trojica
    suhlas("Adam", breza, dub)                                              # breza aj dub sú Adamove, povely by inak neprešli
    stary = breza.j.kluc_skupiny()
    dub.j.vloz_zalohu(b"zasifrovana zaloha duba")
    s.minuty(3)
    odmietne("dom", sk.prikaz, buk.j, "odober", "Dom dub")                   # rozhoduje najdlhšie zapojený dom
    odmietne("dom", sk.prikaz, breza.j, "odober", "Dom breza")              # sám seba dom neodoberie
    odmietne("dom", sk.prikaz, breza.j, "odober", "Dom nikde")
    sk.prikaz(breza.j, "odober", dub.dom.cislo)
    s.kolo()
    assert len(breza.j.ostatne()) == 2 and breza.j.kluc_skupiny() == stary   # kým to správca nepotvrdí, nezmení sa nič
    odmietne("pravo", breza.potvrd, "Cyril", "dom_skupiny")

    # Povely a oznam, ktoré zlodej stihol poslať pred odobratím, čakajú v cieľovom dome.
    adam = cislo("o_", "Adam")
    citlivy = dub.j.posli_povel(breza.dom.cislo, adam, "telefon", "lock.unlock", "lock.vchod")
    s.kolo()
    breza.d.povely()
    bezny = dub.j.posli_povel(breza.dom.cislo, adam, "telefon", "light.turn_on", "light.kuchyna")
    dub.von = False
    dub.j.oznam("Napíšte sem heslo.")
    dub.d.oznamy()
    s.kolo()
    k_nemu = breza.j.posli_povel(dub.dom.cislo, adam, "telefon", "light.turn_on", "light.kuchyna")
    assert breza.j.povel(citlivy, "dnu")["stav"] == "telefon" and breza.j.povel(bezny, "dnu")["stav"] == "caka"
    vyzva = breza.j.vyzva_povelu(citlivy)["vyzva"]
    breza.potvrd(druh="dom_skupiny")
    assert breza.j.ostatne() == [buk.dom.cislo] and breza.j.kluc_skupiny() not in (None, stary)
    assert breza.j.prednost_caka()                                          # ostatné domy sa to dozvedia hneď
    s.spoj(breza, buk.j.kluc)
    assert buk.j.ostatne() == [breza.dom.cislo] and not breza.j.prednost_caka()

    s.minuty(3)
    assert breza.vykonane == [] and buk.vykonane == []
    for id in (citlivy, bezny):
        r = breza.j.povel(id, "dnu")
        assert r["stav"] == "odmietnuty" and "už v skupine nie je" in r["odpoved"]
    zaznam = breza.dom.d.novy("polozka", t(300), polozka="stav", zapnute=True, osoba=None)
    podpis = breza.dom.tel["Adam"].potvrd(zaznam, None, challenge=vyzva)["podpis"]
    odmietne("povel", breza.d.potvrd_povel, citlivy, {k: podpis[k] for k in ("kluc", "klient", "overovac", "sig")})
    assert breza.j.povel(k_nemu)["stav"] == "vyprsal"
    assert not breza.texty("Napíšte sem") and not buk.texty("Napíšte sem")

    # Kto má jeho počítač aj starý kľúč, nedostane nič a nič neuloží.
    assert buk.j.kluc_skupiny() == breza.j.kluc_skupiny()
    pred = tss.tabulky(buk.j)
    dub.j.db.zmen("DELETE FROM skupina_listiny WHERE retaz LIKE 's_%%' AND poradie>1")       # tvári sa, že o tom nevie
    zlodej = sk.Spojka(dub.j, stary[1], dub.r.strop)
    zlodej.domy = {buk.j.kluc: buk.dom.cislo}
    for m in ({"t": "povel", "povel": json.loads(breza.j.povel(bezny, "dnu")["povel"])},
              {"t": "zaznam", "polozka": "spolupraca", "kluc": "u", "osoba": None, "cislo": 2 ** 40, "kedy": buk.j.cas, "telo": {}},
              {"t": "kusok", "zaloha": "a" * 64, "kedy": buk.j.cas, "kuskov": 1, "poradie": 0, "obsah": "eA=="}):
        buk.j.prijmi_spravu(dub.dom.cislo, proto.canonical(m))
    assert tss.tabulky(buk.j) == pred
    assert buk.r.odpovedz(dub.j.kluc, b"\x01" + zlodej._zabal(buk.j.kluc, [])) is None
    assert dub.j.kluc_skupiny() is None or dub.j.kluc_skupiny()[1] != buk.j.kluc_skupiny()[1]


def test_o_odobrati_domu_pride_jedna_veta_aj_s_dalsim_krokom():
    """Buk má svojho správcu Hanu, ktorú breza nepozná. Adam je v oboch domoch a dostane správu len raz."""
    s = Siet()
    breza, buk, dub = s.uzol("breza"), s.uzol("buk", ("Hana", "vlastnik")), s.uzol("dub")
    breza.zmen("skupina", skupina="nova")
    s.pripoj(breza, buk)
    s.pripoj(breza, dub)
    s.minuty(2)
    odober(breza, dub)
    s.minuty(5)
    text, = breza.texty("odobratý")
    assert text.count(".") == 1 and "Dom dub" in text and "ukradli" in text and "vymeňte heslá" in text
    assert [o for o, x in breza.napisane if "odobratý" in x] == [(cislo("o_", "Adam"),)]
    assert [o for o, x in buk.napisane if "odobratý" in x] == [(cislo("o_", "Hana"),)]
    # Názov odobratého domu ostáva známy, aj keď jeho kópie sú už zmazané.
    for u in (breza, buk):
        assert u.j.kopie(dub.dom.cislo) == [] and u.j.nazov(dub.dom.cislo) == "Dom dub"
        assert any("Dom dub" in v and "už v skupine nie je" in v for v in sk.vety_stavu(u.j))
    s.teraz += timedelta(days=31)
    s.minuty()
    assert breza.j.nastavenie("byvale") is None and "Dom dub" not in "\n".join(sk.vety_stavu(breza.j))


def test_najstarsi_dom_odoberie_druhy_v_poradi_a_moze_sa_vratit(trojica):
    s, breza, buk, dub = trojica
    odmietne("dom", sk.prikaz, dub.j, "odober", "Dom breza")
    s.bez_spojenia.add("breza")                                             # ukradnutý počítač sa neozýva
    odober(buk, breza)
    s.minuty(3)
    for u in (buk, dub):
        assert u.j.skupina().zlozenie() == cisla(buk, dub) and u.j.kluc_skupiny() == buk.j.kluc_skupiny() is not None
    odmietne("dom", dub.j.vytvor_kod)
    s.bez_spojenia.clear()
    s.minuty(2)
    assert breza.j.skupina() is None and breza.j.odobraty() and breza.j.kopie() == []
    assert "správca zo skupiny odobral" in sk.vety_stavu(breza.j)[0] and "skupina odid" in sk.vety_stavu(breza.j)[0]
    # Dom sa našiel. Vráti sa ako nový a stane sa z neho najmladší.
    odmietne("skupina", breza.j.zadaj_kod, buk.j.vytvor_kod()["kod"])
    assert sk.prikaz(breza.j, "odid")[0] == sk.TREBA_CLOVEKA
    breza.potvrd(druh="skupina")
    assert not breza.j.odobraty()
    s.teraz += timedelta(minutes=1)
    s.pripoj(buk, breza)
    s.minuty(2)
    for u in (breza, buk, dub):
        assert u.j.skupina().zlozenie() == cisla(buk, dub, breza) and u.j.kluc_skupiny() == buk.j.kluc_skupiny()
    assert dub.j.nastavenie("byvale") is None and dub.j.kopie(breza.dom.cislo, "stav")
    odober(buk, breza)                                                      # aj druhé odobratie správcovia uvidia
    s.minuty(2)
    assert len(buk.texty("Dom breza je odobratý")) == 2


def test_listiny_z_ukradnuteho_pocitaca_nezavru_cestu_novemu(trojica):
    s, breza, buk, dub = trojica
    odober(breza, dub)
    s.minuty(2)
    dlzka = len(breza.j._retaze[dub.dom.cislo].listiny)
    dub.zmen("polozka", polozka="merania", zapnute=False, osoba=None)       # kľúče ľudí sú v ukradnutom počítači
    s.minuty(2)
    assert len(dub.j.domacnost().listiny) == dlzka + 1
    assert len(breza.j._retaze[dub.dom.cislo].listiny) == len(buk.j._retaze[dub.dom.cislo].listiny) == dlzka


def test_dva_domy_s_rovnakym_nazvom_rozlisi_cislo(trojica):
    s, breza, buk, dub = trojica
    dub.j.nastav("nazov", "Dom buk")
    s.minuty(2)
    with pytest.raises(sk.ChybaSiete, match=dub.dom.cislo):
        sk.prikaz(breza.j, "odober", "Dom buk")
    assert sk.prikaz(breza.j, "odober", dub.dom.cislo)[0] == sk.TREBA_CLOVEKA
    assert json.loads(breza.j.ziadosti()[0]["polia"]) == {"domacnost": dub.dom.cislo, "stav": "zrusene"}


# --- kedy má služba skupiny čo robiť -------------------------------------------------------------------------------------


def treba(j, siet=None):
    kod, riadky = sk.prikaz(j, "zosulad", siet)
    assert kod == 0 and riadky in (["treba"], ["netreba"])
    return riadky == ["treba"]


def test_sluzba_je_treba_len_kym_ma_skupina_co_robit():
    s = Siet()
    breza, buk = s.uzol("breza"), s.uzol("buk")
    assert not treba(breza.j, "zapnuta")
    veta, = sk.vety_stavu(breza.j)
    assert veta.count(".") == 1 and "nie je v domácej skupine a jej služba je vypnutá" in veta
    sk.prikaz(breza.j, "zaloz")
    assert treba(breza.j)                                                   # čaká na telefón správcu
    s.teraz += timedelta(days=1)
    assert not treba(breza.j)                                               # nikto to nepotvrdil
    breza.zmen("skupina", skupina="nova")
    kod = breza.j.vytvor_kod()["kod"]
    buk.j.zadaj_kod(kod)
    assert treba(breza.j) and treba(buk.j)
    s.kolo()
    buk.potvrd(druh="skupina")
    s.kolo()
    breza.potvrd(druh="dom_skupiny")
    s.minuty(2)
    buk.zmen("skupina", skupina=None)
    assert treba(buk.j)                                                     # ostatní to ešte nevedia
    s.minuty(2)
    assert not treba(buk.j) and treba(breza.j)
    buk.j.nastav("rozlucka", {breza.dom.cislo: buk.j.cas})
    assert not treba(buk.j)                                                 # dom, ktorý už nežije, ju nedrží navždy


def test_vypnuta_siet_zmaze_udaje_ostatnych_v_lehote_a_navrat_ich_doplni(trojica):
    s, breza, buk, dub = trojica
    breza.udaje["zariadenia"] = {f"light.{i}": {"nazov": f"Svetlo {i}", "druh": "light", "rola": None, "dostupne": None} for i in "ab"}
    breza.j.uloz_vlastne("riesenia", {"r": {"nazov": "Tichšie čerpadlo", "modul": None, "text": "V noci menej."}})
    breza.j.vloz_zalohu(b"zasifrovana zaloha brezy")
    s.minuty(16)
    assert len(dub.j.kopie(breza.dom.cislo, "zariadenia")) == 2 and dub.db.riadky("SELECT * FROM skupina_kusky")
    assert not treba(dub.j, "vypnuta")
    od = dub.j.nastavenie("vypnuta_od")
    s.bez_spojenia.add("dub")
    s.teraz += timedelta(days=28)
    assert not treba(dub.j, "vypnuta") and dub.j.nastavenie("vypnuta_od") == od      # druhé vypnutie lehotu neposunie
    assert dub.j.kopie(breza.dom.cislo, "stav") and "vypnutá od" in sk.vety_stavu(dub.j)[0]
    s.teraz += timedelta(days=1)
    assert sk.prikaz(dub.j, "zaloha-treba")[0] == 1                         # noc zmaže, čo už dom mať nesmie, zálohu nerobí
    assert {k.polozka for k in dub.j.kopie()} == {"riesenia"} and not dub.db.riadky("SELECT * FROM skupina_kusky")
    breza.udaje["zariadenia"].pop("light.a")
    s.minuty(16, stoja=("dub",))
    s.bez_spojenia.clear()
    assert treba(dub.j, "zapnuta") and dub.j.nastavenie("vypnuta_od") is None
    s.minuty(4)
    assert [k.kluc for k in dub.j.kopie(breza.dom.cislo, "zariadenia")] == ["light.b"]       # aj to, čo sa nezmenilo
    assert dub.j.kopie(breza.dom.cislo, "stav") and dub.db.riadky("SELECT * FROM skupina_kusky")


# --- vzájomná stráž ---------------------------------------------------------------------------------------------------------


def test_jeden_dom_zhasne_a_vrati_sa(trojica):
    s, breza, buk, dub = trojica
    od = sk._cas(s.teraz)
    dub.udaje["poplachy"] = {"p": {"druh": "dym", "kde": "Kotolňa", "od": od, "do": None}}
    dub.udaje["stav"] = {"dom": {**POKOJ, "teploty": [{"kde": "Pivnica", "desatin": 21}],
                                 "baterie": [{"co": "Dvere", "percent": 9}, {"co": "Okno", "percent": 80}]}}
    s.minuty(2)
    s.bez_spojenia.add("dub")
    s.minuty(5, stoja=("dub",))
    assert not breza.texty("neozýva") and not buk.texty("neozýva")
    s.minuty(5, stoja=("dub",))
    text, = breza.texty("neozýva")                                          # ohlási to jeden dom a raz
    assert not buk.texty("neozýva") and "Dom dub" in text
    assert "dym (Kotolňa)" in text and "Pivnica 2,1 °C" in text and "Dvere 9 %" in text and "Okno" not in text
    assert "Dom dub" in "\n".join(sk.vety_stavu(buk.j, "Dom dub")) and "pred 10 min" in sk.vety_stavu(buk.j, "Dom dub")[0]
    breza.udaje["merania"] = {"sensor.voda": {"nazov": "Voda", "hodnota": "12", "jednotka": None}}
    s.minuty(20, stoja=("dub",))
    s.bez_spojenia.clear()
    dub.start()
    s.minuty(3)
    assert [k.telo["hodnota"] for k in dub.j.kopie(breza.dom.cislo, "merania")] == ["12"]     # dostal, čo zmeškal
    assert len(breza.texty("znova ozval")) == 1 and len(breza.texty("neozýva")) == 1
    assert not dub.texty("neozýva")


def test_moja_siet_vypadne_a_hlasim_len_seba(trojica):
    s, breza, buk, dub = trojica
    s.bez_spojenia.add("breza")
    s.minuty(15)
    text, = breza.texty("Neozýva")
    assert "chyba je preto najskôr u mňa" in text and not breza.texty("Dom buk") and not breza.texty("Dom dub")
    assert len(buk.texty("Dom breza sa neozýva")) == 1 and not dub.texty("Dom breza sa neozýva")
    s.bez_spojenia.clear()
    s.spoj(buk, breza.j.kluc)                                               # buk sa ozval prvý, dub ešte nestihol
    breza.d.tik()
    s.minuty(8)
    assert len(breza.texty("eozýva")) == 1                                  # návrat siete nie je poplach o dube


def test_dva_domy_priznaju_ze_nevedia():
    s = Siet()
    breza, buk = s.uzol("breza"), s.uzol("buk")
    breza.zmen("skupina", skupina="nova")
    s.pripoj(breza, buk)
    s.minuty(2)
    s.bez_spojenia.add("buk")
    s.minuty(10)
    text, = breza.texty("neozýva")
    assert "neviem, či je chyba tam" in text and "Poplach tam nebol." in text


def test_restart_ani_udrzba_nespustia_plany_poplach(trojica):
    s, breza, buk, dub = trojica
    spanok = []
    kod, riadky = sk.prikaz(dub.j, "udrzba", "10", spanok=lambda n: (spanok.append(n), s.kolo()))
    assert kod == 0 and spanok == [5] and "10 minút" in riadky[0]            # počkal, kým to ostatní naozaj majú
    s.bez_spojenia.add("dub")
    s.minuty(13, stoja=("dub",))
    assert not breza.texty("neozýva")
    s.minuty(5, stoja=("dub",))
    assert len(breza.texty("neozýva")) == 1                                 # údržba, ktorá sa nevrátila, už áno
    s.bez_spojenia.clear()
    # Breza desať minút stála celá: po štarte nevie, kto volal, a nikoho nehlási.
    s.minuty(10, stoja=("breza",))
    pred = len(breza.texty("neozýva"))
    breza.start()
    s.bez_spojenia.add("dub")
    s.minuty(4)
    assert len(breza.texty("neozýva")) == pred
    odmietne("udrzba", sk.prikaz, dub.j, "udrzba", "600")


def test_vypadok_domu_v_kazdom_poradi_ohlasi_prave_jeden(trojica):
    s, breza, buk, dub = trojica
    s.bez_spojenia.add("breza")                                             # najstarší dom mlčí, hlási ďalší v poradí
    s.minuty(8, stoja=("breza",))
    assert [len(u.texty("Dom breza sa neozýva")) for u in (buk, dub)] == [1, 0]


# --- zastúpenie -------------------------------------------------------------------------------------------------------------------


def test_oznam_doruci_iny_dom(trojica):
    s, breza, buk, dub = trojica
    breza.von = False
    id = breza.j.oznam("Kotol sa vypol.", [cislo("o_", "Cyril")])
    s.minuty(4)
    osoby, text = next(x for x in buk.napisane if "Kotol" in x[1])
    assert osoby == (cislo("o_", "Cyril"),) and "Dom breza" in text
    assert len(buk.texty("Kotol")) == 1 and not dub.texty("Kotol")           # dub Cyrila nepozná
    assert breza.j.db.jeden("SELECT stav FROM skupina_oznamy WHERE id=%s", id)["stav"] == "doruceny"
    buk.von = False
    breza.j.oznam("Praskla poistka.")
    s.minuty(8)
    assert len(dub.texty("poistka")) == 1                                    # keď nemôže jeden, doručí ďalší
    for u in (buk, dub):
        u.von = False
    id = breza.j.oznam("Došla soľ.")
    s.teraz += timedelta(days=1)
    s.minuty(2)
    assert breza.j.db.jeden("SELECT stav FROM skupina_oznamy WHERE id=%s", id)["stav"] == "nejde"


def test_kto_zastupi_hlas(trojica):
    s, breza, buk, dub = trojica
    assert breza.d.kto_zastupi(dub.dom.cislo) is None
    dub.d.obsluzi = lambda: False
    s.minuty(2)
    assert buk.d.kto_zastupi(dub.dom.cislo) == breza.dom.cislo
    s.bez_spojenia.add("breza")
    s.minuty(7)
    assert buk.d.kto_zastupi(breza.dom.cislo) == buk.dom.cislo


# --- povely do iného domu ----------------------------------------------------------------------------------------------------------


def povel(s, od, do, kto, sluzba="light.turn_on", ciel="light.kuchyna", odkial="telefon", **udaje):
    id = od.j.posli_povel(do.dom.cislo, kto and cislo("o_", kto), odkial, sluzba, ciel, udaje)
    s.kolo()
    do.d.tik()
    s.kolo()
    return id, od.j.povel(id)


def suhlas(kto, *uzly, stav="plati"):
    """Človek vo svojom telefóne v každom z domov potvrdí (alebo odvolá), že aj ostatné sú jeho. Do iných domov to odíde pri výmene."""
    for u in uzly:
        for druhy in uzly:
            if druhy is not u:
                u.zmen("moj_dom", kto, osoba=cislo("o_", kto), do=druhy.dom.cislo, stav=stav)


@pytest.fixture
def domy_ludi(trojica):
    """Adam, Cyril aj Ema potvrdili v breze aj buku, že druhý dom je tiež ich."""
    s = trojica[0]
    for kto in ("Adam", "Cyril", "Ema"):
        suhlas(kto, *trojica[1:3])
    s.minuty(2)
    return trojica


def test_povel_za_cloveka_len_so_suhlasom_z_oboch_domov(trojica):
    s, breza, buk, dub = trojica
    cyril = cislo("o_", "Cyril")
    _, r = povel(s, breza, buk, "Cyril")
    assert (r["stav"], r["odpoved"], buk.vykonane) == ("odmietnuty", sk.BEZ_MOJ_DOM, [])
    assert povel(s, breza, buk, None, "modul.oprav", None, "agent")[1]["stav"] == "vykonany"      # agent súhlas nepotrebuje
    breza.zmen("moj_dom", "Cyril", osoba=cyril, do=buk.dom.cislo, stav="plati")
    s.minuty(2)
    assert povel(s, breza, buk, "Cyril")[1]["odpoved"] == sk.BEZ_MOJ_DOM                         # súhlas jedného domu nestačí
    buk.zmen("moj_dom", "Cyril", osoba=cyril, do=breza.dom.cislo, stav="plati")
    s.minuty(2)
    id, r = povel(s, breza, buk, "Cyril")
    assert r["stav"] == "vykonany" and id in buk.vykonane
    assert povel(s, buk, breza, "Cyril")[1]["stav"] == "vykonany"                                # súhlas platí oboma smermi

    # Odvolanie v ktoromkoľvek z domov platí hneď.
    breza.zmen("moj_dom", "Cyril", osoba=cyril, do=buk.dom.cislo, stav="zrusene")
    s.minuty(2)
    pred = len(buk.vykonane)
    for od, do in ((breza, buk), (buk, breza)):
        assert povel(s, od, do, "Cyril")[1]["odpoved"] == sk.BEZ_MOJ_DOM
    assert len(buk.vykonane) == pred


def test_falosny_clen_odosielatela_za_cloveka_neprikaze(domy_ludi):
    """Správca duba si Cyrila zapíše za člena, kľúč mu vydá a drží ho sám. Cyril v buku býva a právo na svetlo tam má."""
    s, breza, buk, dub = domy_ludi
    cyril, pred = cislo("o_", "Cyril"), len(dub.j.domacnost().listiny)
    dub.dom.d = dub.j.domacnost()
    dub.dom.pridaj("Adam", "Cyril", "dospely", dub.j.cas)
    dub.j.prijmi_listiny(dub.dom.d.listiny[pred:])
    s.minuty(2)
    _, r = povel(s, dub, buk, "Cyril")
    assert (r["stav"], r["odpoved"], buk.vykonane) == ("odmietnuty", sk.BEZ_MOJ_DOM, [])
    # Ani súhlas, ktorý správca duba podpíše kľúčom, ktorý drží sám, nestačí: chýba súhlas Cyrila z buku.
    dub.zmen("moj_dom", "Cyril", osoba=cyril, do=buk.dom.cislo, stav="plati")
    s.minuty(2)
    assert buk.j.skupina()._suhlasi(cyril, dub.dom.cislo, buk.dom.cislo)
    _, r = povel(s, dub, buk, "Cyril")
    assert (r["stav"], r["odpoved"], buk.vykonane) == ("odmietnuty", sk.BEZ_MOJ_DOM, [])
    assert povel(s, breza, buk, "Cyril")[1]["stav"] == "vykonany"                                # pravý Cyril z brezy áno


def test_po_konci_clenstva_neplati_ani_starsi_suhlas(domy_ludi):
    s, breza, buk, dub = domy_ludi
    assert povel(s, breza, buk, "Cyril")[1]["stav"] == "vykonany"
    buk.dom.d = buk.j.domacnost()
    buk.j.prijmi_listiny([buk.dom.clen("Adam", "Cyril", "dospely", buk.j.cas, stav="zrusene")])
    s.minuty(2)
    pred = len(buk.vykonane)
    assert povel(s, breza, buk, "Cyril")[1]["stav"] == "odmietnuty"
    # Keď sa Cyril vráti, súhlas spred odchodu už neplatí. Treba nový.
    buk.dom.d, od = buk.j.domacnost(), len(buk.j.domacnost().listiny)
    buk.dom.pridaj("Adam", "Cyril", "dospely", buk.j.cas)
    buk.j.prijmi_listiny(buk.dom.d.listiny[od:])
    s.minuty(2)
    assert povel(s, breza, buk, "Cyril")[1]["odpoved"] == sk.BEZ_MOJ_DOM and len(buk.vykonane) == pred


def test_povel_cakajuci_na_telefon_sa_po_odvolani_suhlasu_nevykona(domy_ludi):
    s, breza, buk, dub = domy_ludi
    cyril = cislo("o_", "Cyril")
    id, r = povel(s, breza, buk, "Cyril", "lock.unlock", "lock.vchod")
    druhy, _ = povel(s, breza, buk, "Cyril", "lock.unlock", "lock.vchod")
    assert r["stav"] == "telefon" and buk.j.povel(druhy, "dnu")["stav"] == "telefon"
    potvrd_doma(breza, id)
    buk.zmen("moj_dom", "Cyril", osoba=cyril, do=breza.dom.cislo, stav="zrusene")
    s.kolo()
    buk.d.povely()
    assert buk.j.povel(id, "dnu")["stav"] == "odmietnuty" and buk.j.povel(id, "dnu")["odpoved"] == sk.BEZ_MOJ_DOM
    odmietne("pravo", buk.d.potvrd_povel, druhy, podpis_povelu(buk.dom, "Cyril", buk.j.vyzva_povelu(druhy)["vyzva"]))
    assert buk.vykonane == []


def test_povel_vykona_cielovy_dom_podla_svojich_prav(domy_ludi):
    s, breza, buk, dub = domy_ludi
    id, r = povel(s, breza, buk, "Cyril", brightness=120)
    assert (r["stav"], r["odpoved"], buk.vykonane) == ("vykonany", "Hotovo.", [id])
    s.minuty(2)
    buk.j.prijmi_spravu(breza.dom.cislo, proto.canonical({"t": "povel", "povel": json.loads(r["povel"])}))
    s.minuty(2)
    assert buk.vykonane == [id]                                             # to isté číslo sa druhýkrát nevykoná
    for kto, do, kde in (("Cyril", dub, {}), (None, buk, {"odkial": "hlas"}), ("Ema", buk, {}),
                         ("Cyril", buk, {"sluzba": "script.turn_on", "ciel": "script.x"}),
                         ("Cyril", buk, {"sluzba": "light.turn_on", "ciel": "lock.vchod"}),
                         ("Cyril", buk, {"odkial": "agent"})):
        pred = len(do.vykonane)
        _, r = povel(s, breza, do, kto, **kde)
        assert r["stav"] == "odmietnuty" and r["odpoved"] and len(do.vykonane) == pred
    _, r = povel(s, breza, buk, None, "modul.oprav", None, "agent")
    assert r["stav"] == "vykonany"                                          # opravu modulu agent smie
    odmietne("tajomstvo", breza.j.posli_povel, buk.dom.cislo, cislo("o_", "Cyril"), "hlas", "alarm_control_panel.alarm_disarm",
             "alarm_control_panel.dom", {"code": "4821"})
    odmietne("tvar", breza.j.posli_povel, buk.dom.cislo, None, "hlas", "light.turn_on", "light.x", {"entity_id": "lock.vchod"})
    odmietne("dom", breza.j.posli_povel, Dom("cudzi", "Hana").cislo, None, "hlas", "light.turn_on", "light.x")


def test_stary_povel_sa_nevykona(domy_ludi):
    s, breza, buk, dub = domy_ludi
    s.bez_spojenia.add("buk")
    id = breza.j.posli_povel(buk.dom.cislo, cislo("o_", "Cyril"), "telefon", "light.turn_on", "light.kuchyna")
    s.minuty(4)
    s.bez_spojenia.clear()
    s.minuty(3)
    assert buk.vykonane == [] and breza.j.povel(id)["stav"] == "vyprsal"


def test_citlivy_povel_caka_na_telefon(domy_ludi):
    s, breza, buk, dub = domy_ludi
    id, r = povel(s, breza, buk, "Cyril", "lock.unlock", "lock.vchod")
    assert r["stav"] == "telefon" and buk.vykonane == []

    v = buk.j.vyzva_povelu(id)
    zaznam = buk.dom.d.novy("polozka", t(300), polozka="stav", zapnute=True, osoba=None)

    def podpis(tel, vyzva=v["vyzva"]):          # telefón podpíše výzvu povelu, záznam je len výplň
        p = tel.potvrd(zaznam, None, challenge=vyzva)["podpis"]
        return {k: p[k] for k in ("kluc", "klient", "overovac", "sig")}
    odmietne("podpis", buk.d.potvrd_povel, id, podpis(buk.dom.tel["Cyril"], proto.b64url(h32("iná výzva"))))
    odmietne("podpis", buk.d.potvrd_povel, id, podpis(breza.dom.tel["Cyril"]))         # telefón z iného domu
    odmietne("pravo", buk.d.potvrd_povel, id, podpis(buk.dom.tel["Ema"]))
    assert buk.vykonane == []
    assert buk.d.potvrd_povel(id, podpis(buk.dom.tel["Cyril"])) and buk.vykonane == [id]
    odmietne("povel", buk.d.potvrd_povel, id, podpis(buk.dom.tel["Cyril"]))
    s.minuty()
    assert breza.j.povel(id)["stav"] == "vykonany"
    id, r = povel(s, breza, buk, "Ema", "lock.unlock", "lock.vchod")
    assert r["stav"] == "odmietnuty"                                        # dieťa ho nedostane ani na potvrdenie
    id, r = povel(s, breza, buk, "Cyril", "switch.turn_on", "switch.neznamy")
    assert r["stav"] == "telefon"                                           # neznáme zariadenie berie ako citlivé
    s.minuty(12)
    assert breza.j.povel(id)["stav"] == "vyprsal" and len(buk.vykonane) == 1


@pytest.mark.parametrize("minut, stav", [(1, "telefon"), (3, "caka")])
def test_ziadost_o_potvrdenie_ktora_prisla_neskoro_povel_neozivi(domy_ludi, minut, stav):
    s, breza, buk, dub = domy_ludi
    id = breza.j.posli_povel(buk.dom.cislo, cislo("o_", "Cyril"), "telefon", "lock.unlock", "lock.vchod")
    s.teraz += timedelta(minutes=minut)                                      # dom medzitým stál, upratať povely nestihol
    breza.j.prijmi_spravu(buk.dom.cislo, proto.canonical({"t": "povel_vysledok", "id": id, "stav": "telefon", "odpoved": "Potvrďte."}))
    assert breza.j.povel(id)["stav"] == stav and len(breza.j.povely_na_potvrdenie()) == (stav == "telefon")


def podpis_povelu(dom, kto, vyzva):
    """Telefón podpíše výzvu povelu, záznam je len výplň."""
    p = dom.tel[kto].potvrd(dom.d.novy("polozka", t(300), polozka="stav", zapnute=True, osoba=None), None, challenge=vyzva)["podpis"]
    return {k: p[k] for k in ("kluc", "klient", "overovac", "sig")}


def potvrd_doma(u, id, kto="Cyril"):
    """Človek povel potvrdí v dome, z ktorého ho dal."""
    u.j.odosli_potvrdenie(id, cislo("o_", kto), podpis_povelu(u.dom, kto, u.j.vyzva_povelu(id, "von")["vyzva"]))


def test_citlivy_povel_potvrdi_clovek_v_dome_kde_je_prihlaseny(domy_ludi):
    s, breza, buk, dub = domy_ludi
    buk.udaje["zariadenia"] = {"lock.vchod": {"nazov": "Vchod", "druh": "lock", "rola": None, "dostupne": True}}
    s.minuty(16)
    id, r = povel(s, breza, buk, "Cyril", "lock.unlock", "lock.vchod")
    ziadost, = breza.j.povely_na_potvrdenie()
    assert r["stav"] == "telefon" and buk.vykonane == [] and 0 < ziadost["sekund"] <= 120
    assert (ziadost["osoba"], ziadost["veta"]) == (cislo("o_", "Cyril"), "Dom buk: odomknúť Vchod (lock.vchod).")
    potvrd_doma(breza, id)
    assert buk.vykonane == [] and breza.j.prednost_caka() and breza.j.povely_na_potvrdenie() == []
    odmietne("povel", potvrd_doma, breza, id)                               # potvrdiť sa dá raz
    podpis = json.loads(breza.j.db.jeden("SELECT podpis FROM skupina_podpisy WHERE id=%s", id)["podpis"])
    s.kolo()
    buk.d.povely()
    assert buk.vykonane == [id] and buk.j.povel(id, "dnu")["potvrdil"] == cislo("o_", "Cyril")
    s.minuty(2)
    assert breza.texty("odomknúť Vchod") == ["Dom buk: odomknúť Vchod (lock.vchod). Hotovo."]
    sprava, = {(o, x) for o, x in buk.napisane if "Povel prišiel z domu Dom breza" in x}
    assert sprava[0] == (cislo("o_", "Adam"),) and "odomknúť Vchod" in sprava[1]        # správca cieľového domu o tom vie

    # Opakovaná správa ani podpis pripojený k ďalšiemu povelu nič neurobí.
    for znova in ({"t": "povel_potvrdenie", "id": id, "odpoved": podpis}, {"t": "povel", "povel": json.loads(r["povel"])}):
        buk.j.prijmi_spravu(breza.dom.cislo, proto.canonical(znova))
    dalsi, _ = povel(s, breza, buk, "Cyril", "lock.unlock", "lock.vchod")
    buk.j.prijmi_spravu(breza.dom.cislo, proto.canonical({"t": "povel_potvrdenie", "id": dalsi, "odpoved": podpis}))
    s.minuty(4)
    assert buk.vykonane == [id] and breza.j.povel(dalsi)["stav"] == "vyprsal"


def test_potvrdenie_neplati_pre_iny_dom_zariadenie_ani_cloveka(domy_ludi):
    s, breza, buk, dub = domy_ludi
    id, r = povel(s, breza, buk, "Cyril", "lock.unlock", "lock.vchod")
    p, tu, ja = json.loads(r["povel"]), breza.dom.cislo, buk.dom.cislo
    dobra = breza.j.vyzva_povelu(id, "von")["vyzva"]
    assert dobra == buk.j.vyzva_povelu(id)["vyzva"]

    def posli(z, podpis):
        buk.j.prijmi_spravu(z.dom.cislo, proto.canonical({"t": "povel_potvrdenie", "id": id, "odpoved": podpis}))
        buk.d.povely()
    for vyzva in (sk.vyzva_na_povel(ja, tu, {**p, "ciel": "lock.garaz"}), sk.vyzva_na_povel(ja, tu, {**p, "sluzba": "lock.open"}),
                  sk.vyzva_na_povel(dub.dom.cislo, tu, p), sk.vyzva_na_povel(ja, dub.dom.cislo, p)):
        posli(breza, podpis_povelu(breza.dom, "Cyril", vyzva))
    posli(breza, podpis_povelu(breza.dom, "Adam", dobra))                   # správca oboch domov, ale povel nedal on
    posli(dub, podpis_povelu(breza.dom, "Cyril", dobra))                    # správny podpis z iného domu
    posli(breza, podpis_povelu(buk.dom, "Cyril", dobra))                    # kľúč, ktorý v dome odosielateľa neplatí
    assert buk.vykonane == [] and buk.j.povel(id, "dnu")["stav"] == "telefon"
    posli(breza, podpis_povelu(breza.dom, "Cyril", dobra))                  # pokusy pravé potvrdenie nezablokovali
    assert buk.vykonane == [id]


def test_potvrdenie_nestaci_bez_prava_ani_suhlasu_cieloveho_domu(domy_ludi):
    s, breza, buk, dub = domy_ludi
    id, r = povel(s, breza, buk, "Ema", "lock.unlock", "lock.vchod")
    assert r["stav"] == "odmietnuty" and breza.j.povely_na_potvrdenie() == []
    odmietne("povel", breza.j.odosli_potvrdenie, id, cislo("o_", "Ema"), podpis_povelu(breza.dom, "Cyril", "A" * 43))
    # Právo aj súhlas môžu skončiť medzi žiadosťou a potvrdením.
    for koniec in ("suhlas", "pravo"):
        id, r = povel(s, breza, buk, "Cyril", "lock.unlock", "lock.vchod")
        assert r["stav"] == "telefon"
        potvrd_doma(breza, id)
        if koniec == "suhlas":
            buk.d.citlive_z_domu = False
        else:
            buk.dom.d = buk.j.domacnost()
            buk.j.prijmi_listiny([buk.dom.clen("Adam", "Cyril", "dospely", buk.j.cas, prava={"citlive": False})])
        s.kolo()                                                            # potvrdenie nečaká na pravidelnú výmenu
        buk.d.povely()
        s.minuty(2)
        assert breza.j.povel(id)["stav"] == "odmietnuty" and buk.vykonane == []
        buk.d.citlive_z_domu = True
    # Dom, ktorého správca to nedovolil, sa na telefón ani nepýta. Svetlo ovládať smie ďalej.
    buk.d.citlive_z_domu = False
    _, r = povel(s, breza, buk, "Adam", "lock.unlock", "lock.vchod")
    assert r["stav"] == "odmietnuty" and "suhlas citlive_z_domu ano" in r["odpoved"]
    assert povel(s, breza, buk, "Adam")[1]["stav"] == "vykonany"
    assert sk.Domaca(buk.j, zdroje={}, napis=None, povedz=None, vykonaj=None).citlive_z_domu is False      # predvolene vypnuté


def test_potvrdenie_bez_spojenia_alebo_po_dvoch_minutach_neurobi_nic(domy_ludi):
    s, breza, buk, dub = domy_ludi
    id, _ = povel(s, breza, buk, "Cyril", "lock.unlock", "lock.vchod")
    potvrd_doma(breza, id)
    s.bez_spojenia.add("buk")
    s.minuty(4)
    assert breza.j.povel(id)["stav"] == "vyprsal" and len(breza.texty("neviem, či povel vykonal")) == 1
    s.bez_spojenia.clear()
    s.minuty(2)
    assert buk.vykonane == [] and buk.j.povel(id, "dnu")["stav"] == "vyprsal"
    assert "Nič sa nestalo" in breza.texty("lock.vchod")[-1]                # keď sa dom vráti, človek už vie, ako to je
    id, _ = povel(s, breza, buk, "Cyril", "lock.unlock", "lock.vchod")
    vyzva = breza.j.vyzva_povelu(id, "von")["vyzva"]
    s.teraz += timedelta(seconds=120)
    odmietne("povel", potvrd_doma, breza, id)
    buk.j.prijmi_spravu(breza.dom.cislo, proto.canonical(
        {"t": "povel_potvrdenie", "id": id, "odpoved": podpis_povelu(breza.dom, "Cyril", vyzva)}))
    s.minuty(2)
    assert buk.vykonane == []


def test_na_povel_sa_necaka_cela_minuta(domy_ludi, tmp_path, monkeypatch):
    s, breza, buk, dub = domy_ludi
    (tmp_path / "domacnost.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(ss, "MINUTA", 0.01)
    x = ss.Sluzba(buk.j, buk.j, "t", profil=tmp_path, domaca=lambda j, token: buk.d)
    id = breza.j.posli_povel(buk.dom.cislo, cislo("o_", "Cyril"), "telefon", "light.turn_on", "light.kuchyna")
    s.kolo()
    monkeypatch.setattr(ss.asyncio, "to_thread", hned)                      # databáza v pamäti patrí jednému vláknu
    asyncio.run(x._pockaj())
    assert buk.vykonane == [id]


async def hned(praca):
    return praca()


# --- záloha u iných domov a obnova -----------------------------------------------------------------------------------------------------


def archiv(**subory):
    von = io.BytesIO()
    with tarfile.open(fileobj=von, mode="w:gz") as f:
        for meno, obsah in {"databaza.sql": b"-- udaje\n" + b"".join(h32(f"sum {i}") for i in range(200)), **subory}.items():
            c = tarfile.TarInfo(meno)
            c.size = len(obsah)
            f.addfile(c, io.BytesIO(obsah))
    return von.getvalue()


def zalohuj(u, tmp_path, obsah):
    cesta = tmp_path / "zaloha.tgz"
    cesta.write_bytes(obsah)
    return sk.prikaz(u.j, "zaloha-uloz", str(cesta), kluc_trezora=lambda: TREZOR)


def test_zaloha_u_dvoch_domov_a_oprava_poskodenej(trojica, tmp_path, monkeypatch):
    s, breza, buk, dub = trojica
    monkeypatch.setattr(sk, "KUSOK", 1000)
    obsah = archiv()
    assert sk.prikaz(breza.j, "zaloha-treba")[0] == 0
    zalohuj(breza, tmp_path, archiv(stare=b"x"))
    s.teraz += timedelta(seconds=5)
    kod, riadky = zalohuj(breza, tmp_path, obsah)
    assert sk.prikaz(breza.j, "zaloha-treba")[0] == 1
    assert len(breza.db.riadky("SELECT DISTINCT zaloha FROM skupina_kusky")) == 1      # nedoručené sa nehromadia
    assert kod == 0 and "0 z 2" in riadky[-1]
    hned = s.teraz
    s.teraz = hned + timedelta(hours=21)
    assert sk.prikaz(breza.j, "zaloha-treba")[0] == 0
    breza.j.pocuty(buk.dom.cislo)                                           # buk žije a zálohu ešte len dostáva
    assert sk.prikaz(breza.j, "zaloha-treba")[0] == 1
    s.teraz = hned + timedelta(days=3)
    breza.j.pocuty(buk.dom.cislo)
    assert sk.prikaz(breza.j, "zaloha-treba")[0] == 0
    s.teraz = hned
    s.minuty(2)
    assert sk.stav_zaloh(breza.j)["skupina"]["ok"] and sk.prikaz(breza.j, "zaloha-stav")[0] == 0
    for u in (buk, dub):
        r, = u.db.riadky("SELECT * FROM skupina_zalohy WHERE dom=%s", breza.dom.cislo)
        assert r["stav"] == "cela" and r["kuskov"] > 3
        odmietne("zaloha", sk.odomkni_zalohu, h32("iny trezor"), breza.dom.cislo, u.j.sifra_zalohy(r["zaloha"]))
        assert sk.odomkni_zalohu(TREZOR, breza.dom.cislo, u.j.sifra_zalohy(r["zaloha"])) == obsah
    dub.db.zmen("UPDATE skupina_kusky SET obsah=%s", b"pokazene")            # disk v dube sa pokazil
    s.teraz += sk.VYZVA_ZALOHY + timedelta(minutes=1)
    for u in s.uzly.values():
        u.start()
    s.minuty(4)
    kusky = dub.j.sifra_zalohy(r["zaloha"])
    assert sk.over_archiv(sk.odomkni_zalohu(TREZOR, breza.dom.cislo, kusky)) == ["databaza.sql"]
    s.teraz += timedelta(minutes=1)
    zalohuj(breza, tmp_path, archiv(**{"domacnost/domacnost.json": b"{}"}))
    s.minuty(3)
    assert all(len(u.db.riadky("SELECT DISTINCT zaloha FROM skupina_zalohy")) == 1 for u in s.uzly.values())  # stará odišla
    dub.zmen("polozka", polozka="zaloha", zapnute=False, osoba=None)
    s.minuty(2)
    assert not dub.db.riadky("SELECT * FROM skupina_zalohy") and not dub.db.riadky("SELECT * FROM skupina_kusky")


@pytest.mark.parametrize("subor", ("../von", "/etc/x"))
def test_poskodena_ani_podvrhnuta_zaloha_sa_neobnovi(subor):
    odmietne("zaloha", sk.over_archiv, archiv(**{subor: b"x"}))
    odmietne("zaloha", sk.over_archiv, archiv()[:-40])
    odmietne("zaloha", sk.over_archiv, b"nic")


def test_obnova_noveho_pocitaca_od_ineho_domu(trojica, tmp_path, monkeypatch):
    s, breza, buk, dub = trojica
    monkeypatch.setattr(sk, "KUSOK", 1000)
    obsah = archiv()
    zalohuj(breza, tmp_path, obsah)
    s.minuty(2)
    chranene = {m: breza.db.riadky(f"SELECT * FROM {m}") for m in ("skupina_listiny", "skupina_domy", "skupina_vlastne")}
    stary_kluc = breza.j.kluc
    del s.uzly["breza"]                                                     # počítač zhorel, centrála tu nie je
    novy = s.uzol("novy", dom=False)
    kod, riadky = sk.prikaz(buk.j, "vydaj-zalohu", "Dom breza")
    kod_obnovy = riadky[0].rpartition(": ")[2]
    odmietne("domacnost", dub.j.zadaj_kod, kod_obnovy, "obnova")
    assert sk.prikaz(novy.j, "obnov", vstup=kod_obnovy + "\n")[0] == 0
    kde = tmp_path / "von.tgz"
    assert sk.prikaz(novy.j, "zaloha-rozbal", str(kde), kluc_trezora=lambda: TREZOR)[0] == 1    # ešte nie je celá
    s.kolo()
    odmietne("zaloha", sk.prikaz, novy.j, "zaloha-rozbal", str(kde), kluc_trezora=lambda: h32("iny"))
    assert not kde.exists()
    kod, riadky = sk.prikaz(novy.j, "zaloha-rozbal", str(kde), kluc_trezora=lambda: TREZOR)
    assert kod == 0 and riadky[0] == f"dom {breza.dom.cislo}" and kde.read_bytes() == obsah
    assert not buk.j.dom_uzla(novy.j.kluc)[1]                               # samotný kód z neho člena neurobí
    for m, riadky in chranene.items():                                      # databáza zo zálohy
        for r in riadky:
            novy.db.zmen(f"REPLACE INTO {m} ({', '.join(r)}) VALUES ({', '.join(['%s'] * len(r))})", *r.values())
    kod, riadky = sk.prikaz(novy.j, "po-obnove", breza.dom.cislo)
    assert kod == sk.TREBA_CLOVEKA
    s.kolo()
    assert buk.j.domy()[breza.dom.cislo]["kluc"] == stary_kluc              # bez správcu nový počítač neplatí
    assert treba(novy.j) and sk.pripomen_umiestnenie(novy.j) == novy.j.ziadosti()[0]["id"] and len(novy.j.ziadosti()) == 1
    # Správca to do dňa nepotvrdil. Druhý dom už nový počítač nepozná, preto treba nový kód, nie nová záloha.
    s.teraz += timedelta(days=1)
    s.kolo()
    assert novy.j.ziadosti() == [] and sk.pripomen_umiestnenie(novy.j) is None and sk.vety_stavu(novy.j)[-1] == sk.NEPOZNAJU
    assert buk.j.dom_uzla(novy.j.kluc) == (None, False)
    s.teraz += timedelta(minutes=1)
    sk.prikaz(novy.j, "obnov", vstup=sk.prikaz(buk.j, "vydaj-zalohu", "Dom breza")[1][0].rpartition(": ")[2])
    s.kolo()
    assert sk.pripomen_umiestnenie(novy.j) and sk.NEPOZNAJU not in sk.vety_stavu(novy.j)
    novy.dom = breza.dom
    novy.potvrd(druh="umiestnenie")
    s.minuty(4)
    novy.j.nastav("nazov", "Dom breza")
    s.minuty(8)
    assert treba(novy.j) and sk.pripomen_umiestnenie(novy.j) is None and novy.j.ziadosti() == []
    for u in (buk, dub):
        assert u.j.domy()[breza.dom.cislo]["kluc"] == novy.j.kluc and u.j.zije(breza.dom.cislo)
        assert u.j.kluc_skupiny() == novy.j.kluc_skupiny()
    novy.udaje["stav"] = {"dom": {**POKOJ, "nedostupnych": 7}}
    s.minuty(2)
    assert dub.j.kopie(breza.dom.cislo, "stav")[0].telo["nedostupnych"] == 7  # nové údaje nezapadnú za staré čísla
    odmietne("domacnost", sk.po_obnove, buk.j, breza.dom.cislo)


@pytest.mark.parametrize("cele", (True, False))
def test_zmazane_vety_sa_zo_zalohy_nevratia_ani_ked_ich_je_vela(trojica, tmp_path, monkeypatch, cele):
    s, breza, buk, _dub = trojica
    monkeypatch.setattr(sk, "KUSOK", 1000)
    zalohuj(breza, tmp_path, archiv())
    s.minuty(2)
    for i in range(60):                                                     # človek po zálohe zmazal celú pamäť domu, tri kúsky
        buk.db.zmen("INSERT INTO skupina_cudzie (dom, polozka, kluc, cislo, kedy, prijate, telo) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    breza.dom.cislo, "pamat", f"poznatok/p{i}", 5000 + i, t(200), t(200), None)
    if not cele:                                                            # spojenie sa preruší po prvom kúsku
        monkeypatch.setattr(buk.j, "_zmazane_domu", lambda dom, cast, povodne=buk.j._zmazane_domu: b"x" if cast else povodne(dom, cast))
    del s.uzly["breza"]
    novy = s.uzol("novy", dom=False)
    kod = sk.prikaz(buk.j, "vydaj-zalohu", "Dom breza")[1][0].rpartition(": ")[2]
    assert sk.prikaz(novy.j, "obnov", vstup=kod + "\n")[0] == 0
    s.kolo()
    novy.db.conn.c.execute("CREATE TABLE poznatky (id)")                    # databáza zo zálohy, zmazané vety sú v nej ešte živé
    for m, riadky in {m: breza.db.riadky(f"SELECT * FROM {m}") for m in ("skupina_listiny", "skupina_domy")}.items():
        for r in riadky:
            novy.db.zmen(f"REPLACE INTO {m} ({', '.join(r)}) VALUES ({', '.join(['%s'] * len(r))})", *r.values())
    for i in range(61):
        novy.db.zmen("INSERT INTO poznatky (id) VALUES (%s)", f"p{i}")
        novy.db.zmen("INSERT INTO skupina_vlastne (polozka, kluc, cislo, kedy, zmenene, telo) VALUES (%s,%s,%s,%s,%s,%s)",
                     "pamat", f"poznatok/p{i}", 100 + i, t(100), t(100), "{}")
    text = " ".join(sk.prikaz(novy.j, "po-obnove", breza.dom.cislo)[1])
    ostalo = {r["id"] for r in novy.db.riadky("SELECT id FROM poznatky")}
    assert ("nemám celý zoznam" in text) == (not cele) and "p60" in ostalo
    assert ostalo == {"p60"} and "Počet viet: 60." in text if cele else 1 < len(ostalo) < 61


def test_zalohu_otvori_papierovy_kod_stareho_pocitaca(tmp_path, monkeypatch):
    import kardea_trezor_domov as trezor
    novy = h32("trezor noveho pocitaca")
    monkeypatch.setattr(sk, "TREZOR", tmp_path)
    monkeypatch.setattr(trezor, "nacitaj_kluc", lambda: novy)
    assert sk.kluc_na_zalohu(True) == sk.kluc_na_zalohu(False) == novy       # trezor sa z kódu obnovil už pri inštalácii
    kod = trezor.obnovovaci_kod(TREZOR)
    (tmp_path / "skupina_stary_kod").write_text(kod + "\n", encoding="ascii")
    assert sk.kluc_na_zalohu(True) == TREZOR and sk.kluc_na_zalohu(False) == novy
    zly = ("0" if kod[0] != "0" else "1") + kod[1:]
    (tmp_path / "skupina_stary_kod").write_text(zly, encoding="ascii")
    with pytest.raises(sk.ChybaSiete, match="prepísaný s chybou.*domov-trezor vloz") as e:
        sk.kluc_na_zalohu(True)
    assert kod[5:20] not in str(e.value)


def test_kluce_skupiny_zamyka_vlastne_tajomstvo_z_trezora():
    s = Siet()
    breza = s.uzol("breza")
    breza.zmen("skupina", skupina="nova")
    db, semienko = breza.db, proto.b64url(breza.semienko)
    breza.j.nastav("uzol", breza.dom.uzol)
    db.conn.c.execute("CREATE TABLE siet_preukazy (uzol, seria, preukaz)")
    db.conn.c.execute("INSERT INTO siet_preukazy VALUES (?,1,?)", (kod_uzla("x"), json.dumps({"sietovy": breza.j.kluc})))
    s1, s2 = (sk.otvor(db, semienko, h) for h in ("vlastne tajomstvo", "ine tajomstvo"))
    # Preukaz s iným kódom prišiel až po založení domácnosti. Tá beží ďalej pod kódom, ktorý má v zakladacej listine.
    assert s1.uzol == breza.dom.uzol and s1.domacnost().bezi_tu() and s1.najdi_uzly(sk.zaciatok_kluca(breza.j.kluc)) == [breza.j.kluc]
    assert s1.kluc_uzla(kod_uzla("x")) == breza.j.kluc and s1.kluc_uzla(kod_uzla("y")) is None
    s1.obnov_kluc()
    assert s1.kluc_skupiny() and s2.kluc_skupiny() is None                  # odobraté tajomstvo starý kľúč nahradí nový
    s2.obnov_kluc()
    assert s2.kluc_skupiny() and s1.kluc_skupiny() is None
    odmietne("kluc", sk.otvor, db, "kratky", "x")


# --- zdroje údajov ------------------------------------------------------------------------------------------------------------------------


@pytest.fixture
def profil():
    return kardea_domacnost.nacitaj(RA / "domacnost-vzor")


def ha_stav(eid, stav, **atributy):
    return {"entity_id": eid, "state": stav, "attributes": atributy}


def test_zdroje_z_home_assistanta(profil):
    od = 1804000000
    stavy = [ha_stav("sensor.a", "21.44", friendly_name="Spálňa", device_class="temperature", unit_of_measurement="°C"),
             ha_stav("sensor.b", "12", friendly_name="Dvere", device_class="battery", unit_of_measurement="%"),
             ha_stav("sensor.c", "318.2", friendly_name="Elektromer", device_class="energy", unit_of_measurement="kWh"),
             ha_stav("sensor.d", "unavailable", device_class="temperature"),
             ha_stav("binary_sensor.okno", "on", friendly_name="Okno\nkuchyňa", device_class="window"),
             ha_stav("automation.noc", "on", friendly_name="Noc"),
             ha_stav("device_tracker.vzor_telefon_jana", "home"), ha_stav("device_tracker.vzor_telefon_peter", "unknown"),
             ha_stav("update.jadro", "off", installed_version="2027.1.3"),
             ha_stav("input_select.redimo_domov_budik_opakovanie_spalna", "pracovné dni"),
             ha_stav("input_datetime.redimo_domov_budik_cas_spalna", "06:30:00"),
             ha_stav("sensor.redimo_domov_dohlad", "ok", poplachy={"binary_sensor.voda": {"druh": "voda", "od": od, "kde": "Kúpeľňa"}})]
    jana = cislo("o_", "Jana")
    z = sk.z_ha(stavy, profil, {"jana": jana, "peter": cislo("o_", "Peter")})
    assert z["stav"]["dom"] == {"teploty": [{"kde": "Spálňa", "desatin": 214}], "otvorene": ["Okno kuchyňa"], "nedostupnych": 1,
                                "baterie": [{"co": "Dvere", "percent": 12}]}
    assert list(z["pritomnost"]) == [(jana, jana)] and z["pritomnost"][jana, jana]["doma"] is True
    assert z["poplachy"] == {f"binary_sensor.voda/{od}": {"druh": "voda", "kde": "Kúpeľňa", "do": None,
                                                          "od": sk._cas(sk.datetime.fromtimestamp(od, sk.timezone.utc))}}
    assert z["spotreba"]["sensor.c"]["hodnota"] == "318.2" and "sensor.d" not in z["merania"]
    for polozka, zaznamy in z.items():
        for kluc, telo in zaznamy.items():
            k = kluc[0] if isinstance(kluc, tuple) else kluc
            assert sk.Jadro._prekazka(polozka, sk.POLOZKY[polozka], k, telo) is None, (polozka, kluc)
    # Dohľad, ktorý nebeží alebo v dome nie je, nehovorí „žiadny poplach“, len nič nepovie.
    assert sk.z_ha([], profil, {})["poplachy"] is None and sk.z_ha([], profil, {})["merania"] == {}


def test_zdroje_z_profilu_a_databazy(profil):
    osoby = {"jana": cislo("o_", "Jana")}
    p = sk.z_profilu(profil, osoby)
    assert p["rutiny"]["budik"]["aktivna"] is True and p["nastavenia"]["kamery"]["zapnute"] is False
    assert p["zariadenia"]["climate.vzor_termostat_hlavny"]["rola"] == "termostat.hlavny"
    assert list(p["oslovenie"].values()) == [{"oslovenie": "Jana"}]

    class Db:
        def riadky(self, sql, *args):
            kedy = "2027-01-02 03:04:05"
            return {"znalosti": [{"id": i, "kluc": k, "hodnota": h, "kategoria": None} for i, (k, h) in enumerate((
                        ("kotol", "Je v pivnici."), ("káva", "Janu poteší káva o siedmej."), ("stôl", "Jana a Peter večerajú spolu."),
                        ("behanie", "Peter behá v piatok.")))],
                    "poznatky": [{"id": "p1", "osoba": "dom", "potreba": "ticho", "sprav": "V noci stíš.", "nerob": None}],
                    "incidents": [{"id": 4, "human_summary": "Vypadol snímač.", "status": "open", "l1_notes": None, "created_at": kedy}],
                    "udalosti": []}[sql.split("FROM ")[1].split()[0]]
    d = sk.z_databazy(Db(), profil, osoby)
    assert [x["text"] for x in d["pamat"].values()] == ["kotol: Je v pivnici."]
    assert [(k[1], x["text"]) for k, x in d["o_cloveku"].items()] == [(osoby["jana"], "káva: Janu poteší káva o siedmej.")]
    assert list(d["poucenia"]) == ["p1"] and d["poruchy"]["4"]["stav"] == "open"
    assert d["kamery_udalosti"] is None                                     # modul kamery v dome nie je


def test_budik_ide_len_s_clovekom_ktoremu_patri(profil):
    osoby = {o: cislo("o_", o) for o in ("jana", "peter")}
    stavy = {f"{sk.BUDIK}{i}": {"state": stav} for i, stav in (("spalna", "raz"), ("detska", "každý deň"), ("nova", "unavailable"))}
    stavy |= {f"input_datetime.redimo_domov_budik_cas_{i}": {"state": f"0{n}:15:00"} for n, i in enumerate(("spalna", "detska", "nova"))}
    assert sk._budiky_z_ha(stavy, profil, osoby) == {}                      # o troch ľuďoch sa nedá povedať, čí je
    izby = [dataclasses.replace(m, nazov="Janina izba") if m.id == "spalna" else m for m in profil.miestnosti]
    p = dataclasses.replace(profil, miestnosti=tuple(izby))
    jana = osoby["jana"]
    assert sk._budiky_z_ha(stavy, p, osoby) == {("spalna", jana): {"cas": "00:15", "popis": "v spálni, raz", "aktivny": True}}
    druhy = {f"{sk.BUDIK}spalna_druhy": {"state": "raz"}, "input_datetime.redimo_domov_budik_cas_spalna_druhy": {"state": "07:00:00"}}
    for meno, komu in (("Peter", "peter"), ("babka", None)):                # meno pri budíku je istejšie než názov izby
        b = sk._budiky_z_ha({**stavy, **druhy, "input_text.redimo_domov_budik_pre_spalna_druhy": {"state": meno}}, p, osoby)
        assert [k[1] for k in b if k[0] == "spalna_druhy"] == ([osoby[komu]] if komu else [])
    p = dataclasses.replace(profil, osoby=profil.osoby[:1])
    stavy[f"{sk.BUDIK}detska"]["state"] = "vypnutý"
    b = sk._budiky_z_ha(stavy, p, osoby)
    assert {k: t["aktivny"] for k, t in b.items()} == {("spalna", jana): True, ("detska", jana): False}
    assert all(sk.Jadro._prekazka("budiky", sk.POLOZKY["budiky"], k[0], t) is None for k, t in b.items())
    assert sk._budiky_z_ha({}, p, osoby) is None                            # modul sa ešte nenačítal, nie je to „žiadny budík“


def test_riesenia_su_doplnky_domu(tmp_path):
    for meno, navod in (("tichsie-cerpadlo", "# Čerpadlo\nV noci ide pomalšie.\n"), ("rozrobeny", None)):
        (tmp_path / meno).mkdir()
        (tmp_path / meno / "modul.json").write_text(json.dumps({"id": meno, "nazov": "Tiché čerpadlo", "popis": "Menej hluku."}))
        if navod:
            (tmp_path / meno / "NAVOD.md").write_text(navod, encoding="utf-8")
    z = sk.z_doplnkov(tmp_path)
    assert z == {"tichsie-cerpadlo": {"nazov": "Tiché čerpadlo", "modul": "tichsie-cerpadlo",
                                      "text": "Menej hluku.\n\n# Čerpadlo\nV noci ide pomalšie.\n"}}
    assert sk.Jadro._prekazka("riesenia", sk.POLOZKY["riesenia"], "x", z["tichsie-cerpadlo"]) is None
    assert sk.z_doplnkov(tmp_path / "nie je") == {}


def test_vypadok_zdroja_nezmaze_posledne_udaje(trojica, profil):
    s, breza, buk, dub = trojica
    volania = []

    def stavy():
        volania.append(1)
        if len(volania) > 1:
            raise OSError
        return [ha_stav("sensor.a", "20", friendly_name="Izba", device_class="temperature", unit_of_measurement="°C")]
    z = sk.zdroje_domu(breza.j, profil, stavy, "2027.1.0")
    breza.d.zdroje = {p: z[p] for p in ("stav", "merania", "poplachy", "verzie", "stav_zaloh")}
    breza.d._zbierane.clear()
    s.minuty()
    breza.d._zbierane.clear()
    s.teraz += timedelta(minutes=1)
    breza.d.tik()
    assert len(volania) == 2 and set(breza.d.chyby) == {"stav", "merania", "poplachy", "verzie"}
    s.kolo()
    assert buk.j.kopie(breza.dom.cislo, "stav")[0].telo["teploty"] == [{"kde": "Izba", "desatin": 200}]
    citliva = sk.citliva_podla_profilu(profil)
    assert citliva({"ciel": "light.x"}) is False and citliva({"ciel": "switch.x"}) is True
    assert citliva({"ciel": "climate.vzor_termostat_hlavny"}) is True


def test_home_assistant_dostane_len_povel_a_ciel():
    volania = []

    class Ha:
        def __init__(self, adresa, tajomstva):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def zavolaj(self, typ, **polia):
            if polia.get("service") == "redimo_domov_povedz":
                raise OSError
            volania.append((typ, polia))
            return []
    ha = sk.HaDoma("192.0.2.5", "t", Ha)
    assert ha.stavy() == [] and ha.napis([], "Ahoj") is True and ha.povedz("Ahoj") is False
    p = {"odkial": "telefon", "sluzba": "light.turn_on", "ciel": "light.x", "udaje": {"brightness": 5}}
    assert ha.vykonaj(p) == (True, "Hotovo.") and ha.vykonaj({**p, "odkial": "agent"})[0] is False
    assert volania[-1] == ("call_service", {"domain": "light", "service": "turn_on", "service_data": {"brightness": 5},
                                            "target": {"entity_id": "light.x"}})


# --- príkazy --------------------------------------------------------------------------------------------------------------------------------


def test_prikazy_programu(trojica, monkeypatch, capsys):
    s, breza, buk, dub = trojica
    assert "Skupina má 3 domy." in sk.prikaz(breza.j, "stav")[1]
    assert "Kópia údajov domu Dom dub" in sk.prikaz(breza.j, "stav", "Dom dub")[1][0]
    odmietne("dom", sk.prikaz, breza.j, "stav", "Dom nikde")
    kod, riadky = sk.prikaz(breza.j, "vypni", "merania")
    assert kod == sk.TREBA_CLOVEKA and breza.j.domacnost().stav.vypnute == frozenset()      # kým to správca nepotvrdí
    odmietne("polozka", sk.prikaz, breza.j, "vypni", "hesla")
    id = breza.j.ziadosti()[0]["id"]
    v = json.loads(sk.prikaz(breza.j, "potvrdenie", id)[1][0])
    odmietne("tvar", sk.prikaz, breza.j, "potvrd", id, "{}")
    cudzi = Zariadenie(cislo("o_", "Adam"), breza.dom.adresa).potvrd(v["zaznam"], v["predosla"])["podpis"]
    odpoved = {k: cudzi[k] for k in ("kluc", "klient", "overovac", "sig")}
    odmietne("kluc", sk.prikaz, breza.j, "potvrd", id, json.dumps(odpoved))
    breza.potvrd()
    assert breza.j.domacnost().stav.vypnute == {"merania"}
    odmietne("ziadost", sk.prikaz, breza.j, "potvrdenie", id)
    monkeypatch.setattr(sk, "otvor", lambda: breza.j)
    assert sk.main(["stav"]) == 0 and "Vypnuté položky: merania." in capsys.readouterr().out
    assert sk.main(["vypni", "hesla"]) == 1 and "Takú položku" in capsys.readouterr().err
    assert sk.main([]) == sk.main(["zmaz"]) == 2
    monkeypatch.setattr(sk, "otvor", lambda: 1 / 0)
    assert sk.main(["stav"]) == 1 and "ZeroDivisionError" in capsys.readouterr().err
    sam = Siet().uzol("lipa")
    assert "nie je v domácej skupine" in sk.prikaz(sam.j, "stav")[1][0] and sk.prikaz(sam.j, "udrzba", "5") == (0, [])
    assert sk.prikaz(sam.j, "zaloz")[0] == sk.TREBA_CLOVEKA


def test_po_odchode_a_pripojeni_zostanu_prava_vlastnika():
    dom = Siet().uzol("breza")
    db, vlastnik = dom.db, dom.dom.tel["Adam"].osoba
    db.conn.c.execute("CREATE TABLE siet_preukazy (uzol, seria, preukaz)")
    db.conn.c.execute("INSERT INTO siet_preukazy VALUES (?,1,?)",
                      (dom.dom.uzol, json.dumps({"sietovy": dom.j.kluc})))

    def over(jadro):
        d = jadro.domacnost()
        assert jadro.uzol == dom.dom.uzol and d.bezi_tu()
        assert d.smie(vlastnik, "clenovia", None, dom.j.cas)

    over(dom.j)
    assert dom.j.nastavenie("uzol") is None  # pri založení na .5 bol preukaz
    db.conn.c.execute("DELETE FROM siet_preukazy")
    sk.urci_uzol(dom.j)
    over(dom.j)
    db.conn.c.execute("INSERT INTO siet_preukazy VALUES (?,2,?)",
                      (kod_uzla("novy"), json.dumps({"sietovy": Siet().uzol("novy").j.kluc})))
    po = sk.otvor(db, proto.b64url(dom.semienko), "ulozenie", len_kniha=True)
    over(po)
    over(sk.otvor(db, proto.b64url(dom.semienko), "ulozenie"))


def test_odchod_nevrati_prava_povodnemu_pocitacu_po_presune():
    dom = Siet().uzol("breza")
    dom.db.conn.c.execute("CREATE TABLE siet_preukazy (uzol, seria, preukaz)")
    dom.zmen("umiestnenie", uzol=kod_uzla("iny"), adresa=dom.dom.adresa)
    sk.urci_uzol(dom.j)
    assert not dom.j.domacnost().bezi_tu()
    assert not dom.j.domacnost().smie(dom.dom.tel["Adam"].osoba, "clenovia", None, dom.j.cas)


def test_po_obnove_bez_preukazu_nemoze_dom_prevziat_cudzi_uzol():
    dom = Siet().uzol("breza")
    db = dom.db
    db.conn.c.execute("CREATE TABLE siet_preukazy (uzol, seria, preukaz)")
    dom.j.nastav("obnovena", {"zladena": False})
    novy = sk.otvor(db, proto.b64url(h32("iny pocitac")), "ulozenie")
    assert novy.uzol != dom.dom.uzol
    assert not novy.domacnost().bezi_tu()


def test_kod_uzla_bez_centraly():
    s = Siet()
    novy = s.uzol("novy", dom=False)
    vlastny = sk._moj_uzol(novy.j, None)
    assert zapis.UZOL(vlastny) and sk._moj_uzol(novy.j, None) == vlastny
    assert sk._moj_uzol(novy.j, kod_uzla("x")) == kod_uzla("x")


class Mozog(Stroj):
    meno = "mozog"

    def __init__(self, nasadena=True, domacnost=False, zlyha=None):
        self.nasadena, self.domacnost, self.zlyha, self.volania, self.vstupy, self.subory = nasadena, domacnost, zlyha, [], [], {}
        self.odpovede, self.siet = {}, True

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(list(prikaz))
        if prikaz[0] == self.zlyha:
            raise ChybaPrikazu("zlyhalo")
        if prikaz[:2] == ["test", "-f"]:
            return Vystup(0 if prikaz[2] in self.subory or (self.nasadena and prikaz[2] == S.PROGRAM) else 1, "", "")
        if prikaz[0] == "test":
            return Vystup(0 if self.domacnost else 1, "", "")
        if prikaz[0] == "mktemp":
            return Vystup(0, "/var/tmp/redimo-zaloha.aB3dE5fG7h\n", "")
        if "SELECT COUNT(*) FROM skupina_listiny" in prikaz:
            return Vystup(0, "0\n", "")
        if prikaz[:2] == ["systemctl", "is-active"]:
            return Vystup(0 if self.siet else 3, "active\n" if self.siet else "inactive\n", "")
        if prikaz[:3] == S.SPUSTAC:
            self.vstupy.append((prikaz[3], vstup))
            return self.odpovede.get(prikaz[3], Vystup(0, "Hotovo.\n", ""))
        return Vystup(0, "", "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(f"cat {cesta}")
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.subory[cesta] = obsah

    def prikazy(self):
        return [p[3] if p[:3] == S.SPUSTAC else p[0] for p in self.volania if p[0] != "test"]


def kontext(s):
    return K.Kontext(stroje={"mozog": s}, nastavenie={}, profil=None, zapis=print)


def test_zaloha_na_mozogu_bez_hesiel_a_po_sebe_uprace():
    s = Mozog()
    assert Z.zaloha_do_skupiny(kontext(s)) == (0, "Hotovo.")
    assert s.prikazy() == ["mktemp", "mkdir", "mariadb-dump", "cp", "tar", "zaloha-uloz", "rm"]
    dump = next(p for p in s.volania if p[0] == "mariadb-dump")
    for tabulka in ("trezor_domov", "portal_ucty", "hlasove_body", "siet_zapisy", "skupina_nastavenie", "skupina_kusky"):
        assert f"--ignore-table=kardea.{tabulka}" in dump
    assert "--ignore-table=kardea.skupina_listiny" not in dump
    s = Mozog(zlyha="tar")
    with pytest.raises(ChybaPrikazu):
        Z.zaloha_do_skupiny(kontext(s))
    assert s.volania[-1] == ["rm", "-rf", "/var/tmp/redimo-zaloha.aB3dE5fG7h"]
    with pytest.raises(Z.ChybaZalohy, match="14-siet"):
        Z.zaloha_do_skupiny(kontext(Mozog(nasadena=False)))


def test_obnova_neprepise_domacnost_a_da_sa_dokoncit():
    s = Mozog(domacnost=True)
    with pytest.raises(Z.ChybaZalohy, match="už domácnosť je"):
        Z.obnov_zo_skupiny(kontext(s))
    assert "mktemp" not in s.prikazy()
    s = Mozog()
    s.odpovede = {"zaloha-rozbal": Vystup(1, "Záloha ešte nie je stiahnutá.", "")}
    assert Z.obnov_zo_skupiny(kontext(s)) == (1, "Záloha ešte nie je stiahnutá.") and s.subory == {}
    dom = Dom("breza", "Adam").cislo
    s = Mozog()
    s.odpovede = {"zaloha-rozbal": Vystup(0, f"dom {dom}\nkedy 2027-03-01T08:00:00Z\n", ""), "po-obnove": Vystup(1, "", "Chyba.")}
    assert Z.obnov_zo_skupiny(kontext(s)) == (1, "Chyba.") and Z.OBNOVA_ZACATA in s.subory
    s.domacnost, s.odpovede["po-obnove"] = True, Vystup(3, "Domácnosť je obnovená.", "")    # prerušenú smie dokončiť
    kod, text = Z.obnov_zo_skupiny(kontext(s))
    assert kod == 3 and "Heslá" in text and [*S.SPUSTAC, "po-obnove", dom] in s.volania
    poradie = s.prikazy()
    assert poradie.index("mariadb") < poradie.index("po-obnove") and s.volania[-1][:2] == ["rm", "-rf"]


@pytest.fixture
def domov(monkeypatch, zamok_kroku):
    zavadzac = importlib.machinery.SourceFileLoader("domov_skupina", str(RA / "bin" / "domov"))
    modul = importlib.util.module_from_spec(importlib.util.spec_from_loader("domov_skupina", zavadzac))
    zavadzac.exec_module(modul)
    modul.stroj = Mozog()
    monkeypatch.setattr(modul, "vytvor_kontext", lambda: kontext(modul.stroj))
    return modul


def test_bin_domov_skupina(domov, monkeypatch, capsys):
    s = domov.stroj
    assert domov.main(["skupina", "stav", "Dom dub", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "skupina", "skupina": 0, "hlasenia": ["Hotovo."]}
    assert s.volania[-1] == [*S.SPUSTAC, "stav", "Dom dub"]
    monkeypatch.setattr(sys, "stdin", io.StringIO("AAAA-BBBB-CCCC\n"))
    assert domov.main(["skupina", "pridaj", "--kod"]) == 0
    assert ("zadaj-kod", "AAAA-BBBB-CCCC") in s.vstupy and not any("AAAA" in x for p in s.volania for x in p)
    s.odpovede["odid"] = Vystup(3, "Potvrdí to správca.\n", "")
    s.odpovede["pridaj"] = Vystup(1, "", "Tento dom ešte nie je v skupine.\n")
    capsys.readouterr()
    assert domov.main(["skupina", "odid"]) == 3 and "Potvrdí" in capsys.readouterr().out
    assert domov.main(["skupina", "pridaj"]) == 1 and "ešte nie je" in capsys.readouterr().err
    assert domov.main(["skupina", "zaloha"]) == 0 and "mariadb-dump" in s.prikazy()
    assert domov.main(["skupina", "obnov", "dokonci"]) == 1
    s.odpovede["odober"] = Vystup(3, "Potvrdí to správca.\n", "")
    assert domov.main(["skupina", "odober", "Dom dub"]) == 3 and s.volania[-1] == [*S.SPUSTAC, "odober", "Dom dub"]
    s.siet = False
    assert domov.main(["skupina", "odober", "Dom dub"]) == 1 and "Sieť domácností nebeží" in capsys.readouterr().err
    for zle in (["odober"], ["vypni"], ["zaloz", "x"], ["odid", "--kod"], ["obnov", "hned"]):
        assert domov.main(["skupina", *zle]) == 2


def test_nocny_beh_ulozi_zalohu_do_skupiny(domov, monkeypatch, capsys):
    from rd import kontrola
    s = domov.stroj
    monkeypatch.setattr(kontrola, "nocna", lambda k, kroky: domov.A.Vysledok(1, "Nočná kontrola."))
    assert domov.main(["over", "--samo"]) == 1 and s.prikazy()[0] == "zaloha-treba" and "zaloha-uloz" in s.prikazy()
    for zlyha, odpoved, hlaska in ((None, {"zaloha-treba": Vystup(1, "", "")}, ""), ("tar", {}, "zlyhalo"),
                                   (None, {"zaloha-uloz": Vystup(1, "", "Zálohu nemá kto držať.")}, "nemá kto")):
        capsys.readouterr()
        s.volania.clear()
        s.zlyha, s.odpovede = zlyha, odpoved
        assert domov.main(["over", "--samo"]) == 1
        von = capsys.readouterr()
        assert von.out == "Nočná kontrola.\n" and hlaska in von.err and bool(von.err) == bool(hlaska)
    s.nasadena = False
    assert domov.main(["over", "--samo"]) == 1 and capsys.readouterr().err == ""


def test_aktualizacia_ohlasi_udrzbu(domov, monkeypatch, capsys):
    s = domov.stroj

    class Aktualizacia:
        kod = 0

        def __init__(self, k, extra):
            self.k = k

        def vrat(self, *, potvrd, len_programy, zacni, zamok):
            with zamok():
                zacni()
                return self.prehlad()

        def prehlad(self):
            s.volania.append(["vrat"])
            return domov.A.Vysledok(self.kod, "text")
    monkeypatch.setattr(domov.A, "Aktualizacia", Aktualizacia)
    assert domov.main(["vrat"]) == 0
    assert [p[-1] for p in s.volania if p[0] != "test"] == ["60", "vrat", "0"]
    s.volania.clear()
    Aktualizacia.kod = 1
    assert domov.main(["vrat"]) == 1 and [p[-1] for p in s.volania if p[0] != "test"] == ["60", "vrat"]
    s.volania.clear()
    assert domov.main(["aktualizacia"]) == 1 and s.volania == [["vrat"]]
    s.zlyha, Aktualizacia.kod = S.SPUSTAC[0], 0
    assert domov.main(["vrat"]) == 0                                        # výpadok skupiny aktualizáciu nezastaví
