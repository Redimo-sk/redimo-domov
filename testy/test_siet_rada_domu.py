"""Testy člena rady v dome: jadro/siet/clen_rady.py, schranka.py, sluzba_rady.py a prechod na víťaznú reťaz.

Tridsaťtri a viac domov v pamäti, každý má vlastný sklad, výmenu aj podpisovač. Centrála po založení rady mlčí a skúša sa, či
sieť uzatvára dni ďalej. Čas je vymyslený, kľúče sú na skúšku, von sa nevolá nikto.
"""

import asyncio
import json
import os
import random
import re
import shutil
import socket
import subprocess
import threading
from datetime import date, datetime, timedelta, timezone

import pytest

import test_krok14 as tk
import test_siet_centrala as tc
import test_siet_sklad as ts
import test_siet_suhrny as th
import test_siet_useky as tu
from test_siet_sklad import HLAVNY, novy_sklad
from test_siet_zapis import hexa, kod, par, sol, telo, tri, vydany

from siet import centrala as ce
from siet import clen_rady as cr
from siet import hodnotenie as ho
from siet import preukaz as pr
from siet import sklad as sk
from siet import suhrny as su
from siet import podpisovac as po
from siet import rada as ra
from siet import sluzba_centrala as sc
from siet import sluzba_rady as sr
from siet import sluzba_siet as sl
from siet import useky as us
from siet import uzavierka as uz
from siet import vymena as vy
from siet import zapis
from siet.schranka import Schranka
from siet.zapis import ChybaSiete, proto

import kardea_kanal as kanal
from rd.kroky import k14_siet as k14

male, k, domov = tu.male, tk.k, tk.domov
JEDNOTKY = k14.REPO / "instalacia" / "mozog" / "systemd"
ZACIATOK = date(2026, 12, 20)


def cas(den, hodina=0, minuta=5):
    return datetime(den.year, den.month, den.day, hodina, minuta, tzinfo=timezone.utc)


class Kurzor:
    """To isté čo kurzor z test_siet_sklad, len sa nevyrába trieda pri každom príkaze: domov je tu tridsaťpäť."""

    def __init__(self, c):
        self.k = c.cursor()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.k.close()

    def execute(self, sql, args=()):
        self.k.execute(sql.replace("%s", "?"), args)

    def fetchall(self):
        return self.k.fetchall()

    @property
    def rowcount(self):
        return self.k.rowcount


class Db(ts.Sqlite):
    def cursor(self):
        return Kurzor(self.c)


def kopia(sklad):
    """Druhá databáza s tým istým obsahom, rýchlo a presne ako záloha."""
    db = Db()
    sklad.db.conn.c.backup(db.c)
    return sk.Sklad(kanal.Ulozisko(db), HLAVNY, uzol=sklad.uzol)


class Hodiny:
    def __init__(self, teraz):
        self.teraz = teraz


class Dom:
    """Jeden dom: sklad, výmena, podpisovač a program člena rady, zapojené ako v jeho službách."""

    def __init__(self, meno, hodiny, tmp, sklad=None):
        self.meno, self.hodiny, self.tmp, self.kluce = meno, hodiny, tmp / meno, tri(meno)
        self.tmp.mkdir(parents=True, exist_ok=True)
        self.sietovy, self.chce, self.beh = self.kluce["sietovy"].jwk["x"], True, 0
        self.zapni(sklad)

    def zapni(self, sklad=None):
        """Štart služieb. Bez `zapecat` je to ako po výpadku prúdu alebo obnove zo zálohy."""
        self.beh += 1
        self.sklad = sklad or self.sklad
        self.sklad.uzol = kod(self.meno)
        self.podpisy = cr.PodpisyRady(self.kluce["podpisovy"], self.tmp, self.tmp / f"bezi{self.beh}", smie=lambda: self.chce,
                                      cas=lambda: self.hodiny.teraz.timestamp())
        self.vymena = vy.Vymena(self.sklad, kod(self.meno), self.kluce["sietovy"], teraz=lambda: self.hodiny.teraz)
        self.schranka = Schranka(self.sklad)
        self.vymena.rada, self.vymena.tabulky, self.vymena.clen = self.schranka, True, self.schranka.pre_centralu
        self.clen = cr.ClenRady(self.sklad, self, teraz=lambda: self.hodiny.teraz)

    def __getattr__(self, prikaz):
        """Zásuvka podpisovača: čo ide cez ňu, musí prežiť cestu cez JSON."""
        if prikaz not in cr.PodpisyRady.PRIKAZY:
            raise AttributeError(prikaz)
        return lambda **kw: json.loads(proto.canonical({"von": getattr(self.podpisy, prikaz)(
            **json.loads(proto.canonical(kw)))}))["von"]

    @property
    def posledna(self):
        return json.loads(self.sklad.posledna()["telo"])

    def tep(self):
        if not self.chce:
            return
        u = self.sklad.posledna()
        stary = self.sklad.tep(self.sklad.uzol)
        den = self.hodiny.teraz.date().isoformat()
        if stary is None or stary["cas"][:10] < den or stary["uzavierka"][0] < u["cislo"]:
            self.sklad.vloz_tep(zapis.tep(self.kluce["sietovy"], uzol=self.sklad.uzol, verzia="2027.1.0", uzavierka=[
                u["cislo"], u["id"]], cas=self.hodiny.teraz.strftime("%Y-%m-%dT%H:00:00Z")), self.hodiny.teraz)

    def napis(self, druh, **zmeny):
        self.sklad._pise = self.sklad.uzol
        t = telo(druh, sol=sol(f"{self.meno} {self.hodiny.teraz} {druh} {zmeny}"), **zmeny)
        h = zapis.podpis_zapis(self.sklad.priprav(self.sklad.uzol, druh, t, self.hodiny.teraz.strftime("%Y-%m-%dT%H:00:00Z")),
                               self.kluce["podpisovy"])
        assert self.sklad.vloz(h, t).telo == "mam"
        self.vymena.zmena()
        return zapis.id_zapisu(h)


class Stred:
    """Centrála so službou pre uzly a vedením, zapojená ako v test_siet_centrala.Centrum."""

    def __init__(self, hodiny, tmp, sklad, meno="centrala", pracovny="pracovny"):
        self.meno, self.sklad, kluc = meno, sklad, par(f"{meno}-sietovy")
        self.sietovy = kluc.jwk["x"]
        tc.tabulky_centraly(sklad.db)
        (tmp / f"podpis-{meno}").mkdir(parents=True)
        self.podpisy = ce.Podpisy(par(pracovny), par(f"{meno}-podpisovy"), kluc, tmp / f"podpis-{meno}", teraz=lambda: hodiny.teraz)
        sklad.uzol = ce.kto_som(sklad, self.podpisy.stav()["podpisovy"])
        self.c = ce.Centrala(sklad, self.podpisy, teraz=lambda: hodiny.teraz, verzia="2027.1.0")
        self.vymena = sc.VymenaCentraly(sklad, sklad.uzol, kluc, teraz=lambda: hodiny.teraz,
                                        strop=sc.StropCentraly(lambda: hodiny.teraz, na_den=sc.PRENOS_DENNE))

    @property
    def posledna(self):
        return json.loads(self.sklad.posledna()["telo"])


class Siet:
    """Domy a ich susedia. `vypnute` sú domy bez prúdu, `skupiny` časti rozdelenej siete, None je celá. `centraly` sú tie, ktoré
    bežia, domy volajú prvú z nich."""

    def __init__(self, domy, hodiny, nahoda=1):
        self.domy, self.hodiny, self.nahoda, self.vypnute, self.skupiny = domy, hodiny, random.Random(nahoda), set(), None
        self.centraly, self.najvacsia, self.sprav = [], 0, 0

    def zive(self):
        return [d for m, d in self.domy.items() if m not in self.vypnute]

    def vidi(self, a, b) -> bool:
        return self.skupiny is None or any(a.meno in s and b.meno in s for s in self.skupiny)

    def hovor(self, a, b) -> vy.Priebeh:
        g = a.vymena.rozhovor(b.sietovy)
        try:
            von = next(g)
            while (dnu := b.vymena.odpovedz(a.sietovy, von)) is not None:
                self.sprav, self.najvacsia = self.sprav + 1, max(self.najvacsia, len(von), len(dnu))
                von = g.send(dnu)
        except StopIteration as e:
            assert e.value.dovod != "nezmysel", (a.meno, b.meno)
            return e.value
        finally:
            g.close()

    def kolo(self):
        """Desať minút: každý živý dom sa ozve jednému zo štyroch, ktorým volajú všetci, a potom beží program člena."""
        for d in self.zive():
            d.tep()
            mozni = [x for x in self.zive() if x is not d and self.vidi(d, x)]
            if mozni:
                self.hovor(d, self.nahoda.choice(mozni[:4]))
            zije = [not self.hovor(d, c).dovod for c in self.centraly if self.vidi(d, c)]
            teraz = self.hodiny.teraz.strftime("%Y-%m-%dT%H:%M:%SZ")
            d.schranka.uloz("kontakt", "", {"skusane": teraz, "centrala": teraz if any(zije) else None,
                                            "iny": teraz if mozni else None})
        for d in self.zive():
            d.clen.kolo()
        for c in self.centraly:
            c.c.kolo()
        self.hodiny.teraz += timedelta(minutes=10)

    def den(self, den, hodin=(0,), kol=5):
        for h in hodin:
            self.hodiny.teraz = cas(den, h)
            for _ in range(kol):
                self.kolo()

    def rozhodne(self, den, cislo):
        """Deň sa uzavrie, najneskôr keď príde rad na živého navrhovateľa."""
        for h in range(0, 24, 2):
            self.hodiny.teraz = cas(den, h)
            for _ in range(6):
                self.kolo()
                if all(d.posledna["cislo"] >= cislo for d in self.zive()):
                    return self.kolo()                      # ešte tepy, ktoré tú uzávierku už uvádzajú
        raise AssertionError({d.meno: (d.posledna["cislo"], d.schranka.daj("stav")) for d in self.zive()})


def _uzavri(s, den, rada, stvorice=None):
    """Uzávierka centrály, spočítaná tým istým výpočtom ako v dome."""
    p = uz.over_retaz([t for t in reversed(list(s._tela_dozadu()))], s._poverenia())[-1] if s.posledna()["cislo"] else None
    v, konce = su.mala_siet(s, den, p and s.zoznam(p.id, "tabulka"))
    t = uz.vytvor(p, den=den, vydal="centrala", seria=1, stvorice=konce, hodnotenie=ho.odtlacok(v.tabulka),
                  verzia_hodnotenia=ho.VERZIA, rada=rada, sol=sol(f"uzavierka {den}"))
    t = uz.pridaj_podpisy(t, [uz.podpis(t, par("pracovny"))])
    assert s.pridaj_uzavierku(t, den).stav == "prijaty"
    assert s.pridaj_listy(t["cislo"], konce).stav == "prijaty"
    s.pridaj_zoznam(zapis.id_uzavierky(t), "tabulka", v.tabulka, vlastny=True)
    return t


def postav(tmp, domov, clenov):
    """Sieť v deň, keď sa centrála odmlčala: osem uzávierok, v poslednej je rada. Sklady aj podpisovače sa potom kopírujú."""
    s, mena = novy_sklad(), [f"dom{i:02}" for i in range(domov)]
    centrala = vydany("centrala", od=0, do="2036-01-01", hlas=False)
    assert s.pridaj_preukaz(centrala).stav == "prijaty"
    for m in mena:
        z = pr.ziadost(tri(m), sol("vyzva"))
        p = pr.podpis(pr.vydaj(z, uzol=kod(m), seria=1, od_uzavierky=0, plati_do="2036-01-01", hlas=True, rada=True,
                               sol=sol(f"preukaz {m}")), par("pracovny"))
        assert s.pridaj_preukaz(p).stav == "prijaty"
    hodiny = Hodiny(cas(ZACIATOK))
    _uzavri(s, ZACIATOK.isoformat(), [])
    for m in mena:                                          # bez jediného zápisu by dom nebol činný
        t = telo("poznatok", sol=sol(f"prvý {m}"), nadpis=f"Rada z {m}")
        k, u = tri(m)["podpisovy"], s.posledna()
        h = zapis.podpis_zapis(zapis.hlavicka("poznatok", t, uzol=kod(m), kid=k.kid, cislo=1, predosly=None,
                                              uzavierka=(1, u["id"]), cas="2026-12-20T10:00:00Z"), k)
        assert s.vloz(h, t).telo == "mam"
    domy = {m: Dom(m, hodiny, tmp, kopia(s)) for m in mena}
    clenstva = [d.podpisy.clenstvo(d.sklad.uzol, [1, s.posledna()["id"]]) for d in domy.values()]
    for i in range(1, 8):
        _uzavri(s, (ZACIATOK + timedelta(days=i)).isoformat(),
                sorted(c["tyzdenny"] for c in clenstva[:clenov]) if i == 7 else [])
    hodiny.teraz = cas(ZACIATOK + timedelta(days=7), 1)
    cen = zapis.tep(par("centrala-sietovy"), uzol=kod("centrala"), verzia="2027.1.0",
                    uzavierka=[8, s.posledna()["id"]], cas="2026-12-27T01:00:00Z")
    assert s.vloz_tep(cen, hodiny.teraz).stav == "prijaty"
    schranka = Schranka(s)
    for c in clenstva:
        assert schranka.prijmi("clenstvo", c)
    return s, {m: d.tmp / "rada" for m, d in domy.items()}, hodiny.teraz


@pytest.fixture(scope="module", autouse=True)
def rychly_json():
    """Kontrola znakov, ktorá čistý text ASCII preskočí. Výsledok je rovnaký, domy v teste si však pošlú milióny znakov."""
    povodna = proto._skontroluj_hodnotu
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(proto, "_skontroluj_hodnotu", lambda x: None if isinstance(x, str) and x.isascii() else povodna(x))
        yield


@pytest.fixture(scope="module")
def zaklad(tmp_path_factory):
    """Malá sieť: deväť domov, všetky v rade."""
    return postav(tmp_path_factory.mktemp("zaklad"), 9, 9)


@pytest.fixture
def siet(zaklad, tmp_path):
    return rozbal(zaklad, tmp_path)


def rozbal(zaklad, tmp_path):
    s, podpisy, teraz = zaklad
    hodiny, domy = Hodiny(teraz), {}
    for m, subor in podpisy.items():
        (tmp_path / m).mkdir()
        (tmp_path / m / "rada").write_bytes(subor.read_bytes())
        (tmp_path / m / "bezi1").touch()                    # ten istý beh, kľúče ostanú
        domy[m] = Dom(m, hodiny, tmp_path, kopia(s))
    return Siet(domy, hodiny)


def retaz(sklad):
    """Celá reťaz domu, znova overená od hlavného kľúča."""
    return uz.over_retaz(list(reversed(list(sklad._tela_dozadu()))), uz.over_poverenia(sklad._poverenia(), HLAVNY))


def dni_po(n):
    return ZACIATOK + timedelta(days=7 + n)


# --- päť dní bez centrály --------------------------------------------------------------------------------------------


def test_pat_dni_bez_jedinej_spravy_od_centraly(tmp_path):
    """Tridsaťtri členov a dva domy, ktoré sa do rady nezmestili."""
    siet = rozbal(postav(tmp_path / "zaklad", 35, 33), tmp_path)
    siet.den(dni_po(0), (2,), kol=3)
    a = siet.domy["dom00"]
    assert a.clen.kolo()["rola"] == "clen" and siet.domy["dom33"].clen.kolo()["rola"] == "kandidat"
    siet.den(dni_po(1), (0,), kol=2)
    assert a.posledna["cislo"] == 8                         # od posledného tepu neprešiel deň, rada ešte mlčí
    navrh = a.napis("navrh", hlasovanie=None, odtlacok=hexa("poznatok"), vec="poznatok", bezpecnostny=False)
    pri = a.sklad.posledna()["id"]
    siet.rozhodne(dni_po(2), 9)
    for m in list(siet.domy)[:20]:
        siet.domy[m].napis("hlas", hlasovanie=navrh, navrh=navrh, uzavierka=pri, hlas="ano", dovod=None)
    for _ in range(3):
        siet.kolo()                                         # čo sa napíše tesne pred polnocou, uzavrie sa až o deň
    for i in range(3, 7):
        siet.rozhodne(dni_po(i), 7 + i)
    konce = {d.sklad.posledna()["id"] for d in siet.domy.values()}
    assert len(konce) == 1 and a.posledna["cislo"] == 13
    r = retaz(a.sklad)
    assert [c.telo["vydal"] for c in r[8:]] == ["rada"] * 5 and all(len(c.podpisali) >= 17 for c in r[8:])
    vysledok = [h for c in r[8:] for h in c.telo["hlasovania"]]
    assert [(h["navrh"], h["vysledok"], h["za"]) for h in vysledok] == [(navrh, "prijate", 20)]
    assert siet.najvacsia < vy.MAX_SPRAVA and all(d.vymena.strop.stav()["spolu"] < vy.PRENOS_DENNE for d in siet.domy.values())


# --- výpadok, obnova, pozvanie a odmietnutie ----------------------------------------------------------------------------


def kluc_v_rade(d):
    rada = d.posledna["rada"]
    return next(k for k in d.podpisy.stav()["kluce"] if k in rada)


def zhoda(siet):
    """Všetky živé domy majú tú istú reťaz a nik nepodpísal dve uzávierky s jedným číslom."""
    assert len({d.sklad.posledna()["id"] for d in siet.zive()}) == 1
    assert not any(d.schranka.vsetky("dvojity") or d.schranka.daj("spor") for d in siet.zive())
    assert siet.najvacsia < vy.MAX_SPRAVA
    return retaz(siet.zive()[0].sklad)


def test_bez_mensiny_rady_ide_dalej_bez_vacsiny_pocka(siet):
    siet.vypnute = {"dom05", "dom06", "dom07", "dom08"}
    siet.rozhodne(dni_po(2), 9)
    siet.vypnute.add("dom04")
    siet.den(dni_po(3), (0, 12), kol=3)
    assert {d.posledna["cislo"] for d in siet.zive()} == {9}                # štyria z deviatich nie sú väčšina
    siet.vypnute.clear()
    siet.rozhodne(dni_po(4), 10)
    siet.den(dni_po(4), (22,), kol=4)
    # Včerajší návrh sa dokončí, len ak ho stihol podať niektorý zo štyroch. Dnešok sa uzavrie vždy a nič sa nepreskočí.
    nove = zhoda(siet)[8:]
    dni = [c.telo["den"] for c in nove]
    assert all(len(c.podpisali) >= 5 for c in nove) and dni == sorted(set(dni))
    assert {dni_po(2).isoformat(), dni_po(4).isoformat()} <= set(dni) <= {dni_po(i).isoformat() for i in (2, 3, 4)}
    assert all(d.posledna["den"] == dni[-1] for d in siet.zive()) and len(siet.zive()) == 9


def test_po_obnove_zo_zalohy_nikdy_nepodpise_druhy_raz(siet, tmp_path):
    siet.rozhodne(dni_po(2), 9)
    d = siet.domy["dom00"]
    stary_sklad, kluc = kopia(d.sklad), kluc_v_rade(d)
    shutil.copytree(d.tmp, tmp_path / "zaloha")
    siet.rozhodne(dni_po(3), 10)
    podpisana = d.podpisy.podpisana(cislo=10)
    assert podpisana is not None
    d.podpisy._tyzdenne._db.close()
    shutil.rmtree(d.tmp)
    shutil.copytree(tmp_path / "zaloha", d.tmp)
    d.zapni(stary_sklad)
    assert d.posledna["cislo"] == 9 and d.podpisy.stav()["kluce"] == [] and d.podpisy.podpisana(cislo=10) is None
    with pytest.raises(ChybaSiete):
        d.podpisy.uzavierka(telo={**podpisana, "sol": sol("iná"), "podpisy": []}, kluc=kluc)
    assert d.clen.kolo()["rola"] == "kandidat"
    for i in range(4, 9):                                   # od ďalšieho zloženia je v rade s novým kľúčom
        siet.rozhodne(dni_po(i), 7 + i)
    siet.den(dni_po(8), (22,), kol=3)
    r = zhoda(siet)
    assert not any(kluc in c.podpisali for c in r[10:]) and d.schranka.daj("stav")["rola"] == "clen"


def test_podpis_o_ktorom_podpisovac_nevie_znamena_stary_zaznam(siet):
    """Beží ďalej, ale jeho priečinok niekto vrátil zo zálohy: prezradí to vlastný podpis v reťazi."""
    siet.rozhodne(dni_po(2), 9)
    podpisali = retaz(siet.domy["dom00"].sklad)[-1].podpisali
    d = next(d for d in siet.domy.values() if kluc_v_rade(d) in podpisali)
    d.podpisy._tyzdenne._db.execute("DELETE FROM podpisane")
    siet.den(dni_po(3), (0,), kol=2)
    assert d.podpisy.stav()["kluce"] != [] and d.schranka.daj("stav")["rola"] == "kandidat"
    assert not set(d.podpisy.stav()["kluce"]) & set(d.posledna["rada"])


def medzitym(d, tmp_path, telo, kluc):
    """Čo dom podpísal po snímke: na kópii záznamov, takže tie pôvodné ostanú do bajtu také, ako keď sa snímka vráti."""
    shutil.copytree(d.tmp, tmp_path / "medzitym")
    (tmp_path / "bezi").touch()
    return cr.PodpisyRady(d.kluce["podpisovy"], tmp_path / "medzitym", tmp_path / "bezi").uzavierka(telo=telo, kluc=kluc)


def test_snimka_vypnuteho_pocitaca_vratena_do_par_minut_nepodpise_druhy_raz(siet, tmp_path):
    """Záznam zo snímky je do bajtu ten, ktorý dom pri vypnutí nechal. Že medzitým podpísal číslo 10, sa z neho zistiť nedá."""
    siet.rozhodne(dni_po(2), 9)
    siet.hodiny.teraz = cas(dni_po(3))
    d = siet.domy["dom00"]
    kluc, prva = kluc_v_rade(d), d.clen._zostav(retaz(d.sklad)[-1], dni_po(3).isoformat())[0]
    d.podpisy.zapecat()
    medzitym(d, tmp_path, prva, kluc)
    siet.hodiny.teraz += timedelta(minutes=5)
    d.zapni()
    with pytest.raises(ChybaSiete, match="Týždenný kľúč tu nie je"):
        d.podpisy.uzavierka(telo={**prva, "sol": sol("iná")}, kluc=kluc)
    assert d.podpisy.stav()["kluce"] == []


def test_kym_dom_nepocul_suseda_nepodpise_a_podla_neho_spozna_stary_zaznam(siet, tmp_path):
    """Snímka bežiaceho stroja vráti aj jeho pamäť, podpisovač teda nič nespozná. Povie mu to až sused."""
    siet.rozhodne(dni_po(2), 9)
    siet.hodiny.teraz = cas(dni_po(3))
    p = retaz(siet.domy["dom00"].sklad)[-1]
    na_rade = uz.navrhovatel(p.telo["rada"], 10, timedelta(minutes=5))
    d = next(d for d in siet.domy.values() if kluc_v_rade(d) == na_rade)
    sused = next(x for x in siet.domy.values() if x is not d)
    telo_, konce, _ = d.clen._zostav(p, dni_po(3).isoformat())
    podpisana = uz.pridaj_podpisy(telo_, [medzitym(d, tmp_path, telo_, na_rade)])
    assert sused.schranka.prijmi("navrh", {"telo": podpisana, "konce": [k[3] for k in konce]})
    assert "susedovi" in d.clen.kolo()["caka"] and d.podpisy.podpisana(cislo=10) is None
    siet.hovor(d, sused)
    d.schranka.uloz("kontakt", "", {"skusane": None, "centrala": None, "iny": siet.hodiny.teraz.strftime("%Y-%m-%dT%H:%M:%SZ")})
    assert d.clen.kolo()["rola"] == "kandidat" and d.podpisy.podpisana(cislo=10) is None
    assert na_rade not in d.podpisy.stav()["kluce"]


def test_podpis_ktory_sused_ukaze_pocas_vypoctu_zastavi_druhy(siet, tmp_path, monkeypatch):
    """Výmena beží popri programe člena. Porovnáva sa preto ešte raz, tesne pred podpisom."""
    siet.rozhodne(dni_po(2), 9)
    siet.hodiny.teraz = cas(dni_po(3))
    p = retaz(siet.domy["dom00"].sklad)[-1]
    na_rade = uz.navrhovatel(p.telo["rada"], 10, timedelta(minutes=5))
    d = next(d for d in siet.domy.values() if kluc_v_rade(d) == na_rade)
    telo_, konce, _ = d.clen._zostav(p, dni_po(3).isoformat())
    ina = {**telo_, "den": dni_po(4).isoformat()}
    ina = uz.pridaj_podpisy(ina, [medzitym(d, tmp_path, ina, na_rade)])
    d.schranka.uloz("kontakt", "", {"skusane": None, "centrala": None, "iny": siet.hodiny.teraz.strftime("%Y-%m-%dT%H:%M:%SZ")})
    povodny = d.clen._vyber_navrh

    def vyber_navrh(*a):
        x = povodny(*a)
        assert d.schranka.prijmi("navrh", {"telo": ina, "konce": [k[3] for k in konce]})
        return x
    monkeypatch.setattr(d.clen, "_vyber_navrh", vyber_navrh)
    assert "podpis, o ktorom" in d.clen.kolo()["caka"] and d.podpisy.podpisana(cislo=10) is None
    assert na_rade not in d.podpisy.stav()["kluce"]


@pytest.mark.parametrize("co, ostanu", [
    ("pad sluzby", True), ("restart sluzby", True), ("restart pocitaca", False), ("vypadok prudu", False),
    ("obnoveny subor rada", False), ("obnoveny subor vybor", False)])
def test_ktory_start_podpisovaca_si_kluc_necha(tmp_path, co, ostanu):
    priecinok = tmp_path / "podpis"
    priecinok.mkdir()

    def start(bezi):
        return cr.PodpisyRady(par("podpisovy"), priecinok, tmp_path / bezi)
    p = start("beh1")
    p.clenstvo(kod("dom"), [1, hexa("u")])
    (priecinok / "vybor_caka").unlink()
    if co in ("pad sluzby", "vypadok prudu"):
        p._tyzdenne._db.close()
    else:
        p.zapecat()
    if co.startswith("obnoveny subor"):
        subor = priecinok / co.split()[-1]
        shutil.copy2(subor, tmp_path / "z")
        subor.unlink()
        shutil.copy2(tmp_path / "z", subor)
    p = start("beh2" if co in ("restart pocitaca", "vypadok prudu") else "beh1")
    assert bool(p.stav()["kluce"]) is ostanu and (priecinok / "vybor_caka").exists() is not ostanu


def test_falosne_pozvanie_do_rady_nic_nespusti(siet):
    siet.den(dni_po(0), (2,), kol=3)
    a, b, c = (siet.domy[m] for m in ("dom00", "dom01", "dom08"))
    # Cudzí týždenný kľúč pod kódom iného domu.
    vlastne = uz.clenstvo(b.sklad.uzol, c.kluce["podpisovy"], par("utocnik"), a.posledna["cislo"] and [8, a.sklad.posledna()["id"]])
    assert a.schranka.prijmi("clenstvo", vlastne) is False
    # Uzávierka „centrály“, ktorá do rady zaradí a, ale podpísal ju útočník.
    p = retaz(a.sklad)[-1]
    moj = a.schranka.daj("moje")["tyzdenny"]
    falosna = uz.vytvor(p, den=dni_po(1).isoformat(), vydal="centrala", seria=1, hodnotenie=p.telo["hodnotenie"],
                        verzia_hodnotenia=ho.VERZIA, rada=sorted([moj, par("u1").jwk["x"], par("u2").jwk["x"]]), sol=sol("falošná"))
    falosna = uz.pridaj_podpisy(falosna, [uz.podpis(falosna, par("utocnik"))])
    with pytest.raises(vy.Nezmysel):
        a.vymena._dalsia_uzavierka(falosna)
    # Ani keď ju do databázy zapíše niekto, kto ovládol službu s internetom.
    assert a.sklad.pridaj_uzavierku(falosna, dni_po(1).isoformat()).stav == "prijaty"
    siet.hodiny.teraz = cas(dni_po(3))
    v = a.clen.kolo()
    assert v["rola"] == "kandidat" and "nepodpísal platný pracovný kľúč" in v["caka"]
    assert a.podpisy.podpisana(cislo=10) is None and a.schranka.vsetky("prevzatie") == {}


def test_kto_rade_neveri_podpis_ani_prevzatie_od_cudzich_nevezme(siet):
    siet.den(dni_po(0), (2,), kol=2)
    a, u = siet.domy["dom00"], siet.domy["dom00"].sklad.posledna()
    cudzie = {"v": 1, "uzavierka": [8, u["id"]], "epocha": a.posledna["epocha"] + 1, "tep": None, "podpisy": []}
    for i in range(5):
        cudzie = ra.podpis_prevzatia(cudzie, par(f"utocnik{i}"))
    assert a.schranka.prijmi("prevzatie", cudzie) is False
    with pytest.raises(ChybaSiete):
        a.schranka.prijmi("vyzva", sol("x"))                # miestne údaje cez výmenu nikto neprepíše


def test_kto_odmietol_nepodpisuje_a_dalsia_rada_je_bez_neho(siet):
    d = siet.domy["dom03"]
    d.chce, kluc = False, kluc_v_rade(d)
    for i in range(2, 9):
        siet.rozhodne(dni_po(i), 7 + i)
    r = zhoda(siet)
    assert not any(kluc in c.podpisali for c in r[8:]) and d.podpisy.podpisana(cislo=9) is None
    assert d.schranka.daj("stav")["rola"] == "odmietol" and d.schranka.daj("moje") is None
    assert len(r[-1].telo["rada"]) == 8 and not set(r[-1].telo["rada"]) & set(d.podpisy.stav()["kluce"])
    with pytest.raises(po.Odmietnute) as e:
        d.podpisy.clenstvo(uzol=d.sklad.uzol, uzavierka=r[-1].vrchol)
    assert e.value.dovod == "odmietol"


def test_po_odchode_uzla_v_schranke_nic_neostane_a_vazba_kluca_po_mesiaci_zmizne(siet):
    siet.den(dni_po(0), (2,), kol=4)
    a, uzol = siet.domy["dom00"], kod("dom08")

    def druhy():
        return {r["druh"] for r in a.sklad.db.riadky("SELECT druh, kluc, udaj FROM siet_rada") if uzol in r["kluc"] + r["udaj"]}
    assert druhy() == {"tep", "clenstvo", "vaha"}
    assert a.sklad.prijmi_odchod(ts.odchod("dom08")).stav == "prijaty"
    assert druhy() == set()
    # Kľúč, ktorý v rade skončil, po tridsiatich dňoch nikomu nepatrí. Ten, ktorý v nej ešte je, áno.
    uzol = kod("dom07")
    stary = next(c for c in a.schranka.vsetky("clenstvo").values() if c["uzol"] == uzol and c["uzavierka"][0] == 1)
    s = kopia(a.sklad)
    schranka = Schranka(s)
    _uzavri(s, dni_po(40).isoformat(), a.posledna["rada"])
    schranka.uprac()
    assert schranka.daj("clenstvo", stary["tyzdenny"]) == stary
    for i in (41, 60):
        _uzavri(s, dni_po(i).isoformat(), [])
    schranka.uprac()
    assert schranka.daj("clenstvo", stary["tyzdenny"]) is None and schranka.prijmi("clenstvo", stary) is False


# --- návrat centrály, rozdelenie a nástupca ----------------------------------------------------------------------------


def centrala(siet, sklad, tmp_path, **kw):
    c = Stred(siet.hodiny, tmp_path, sklad, **kw)
    siet.centraly.append(c)
    return c


def test_navrat_centraly_potvrdi_co_rada_rozhodla(siet, zaklad, tmp_path):
    a = siet.domy["dom00"]
    siet.rozhodne(dni_po(2), 9)
    navrh = a.napis("navrh", hlasovanie=None, odtlacok=hexa("poznatok"), vec="poznatok", bezpecnostny=False)
    pri = a.sklad.posledna()["id"]
    for _ in range(3):
        siet.kolo()
    for m in list(siet.domy)[1:7]:
        siet.domy[m].napis("hlas", hlasovanie=navrh, navrh=navrh, uzavierka=pri, hlas="ano", dovod=None)
    for _ in range(3):
        siet.kolo()
    for i in range(3, 6):
        siet.rozhodne(dni_po(i), 7 + i)
    assert uz.stav_rozhodnuti(zhoda(siet)) == {navrh: "plati"}
    c = centrala(siet, kopia(zaklad[0]), tmp_path)          # databáza spred ticha
    siet.den(dni_po(5), (12,), kol=5)
    r = zhoda(siet)
    assert (r[-1].telo["vydal"], r[-1].cislo, r[-1].telo["epocha"]) == ("centrala", 13, r[-2].telo["epocha"] + 1)
    c.c.raz("p1", [], "x", lambda: c.c.rozhodni_o_rade(navrh, True, None))
    siet.den(dni_po(6), (0,), kol=4)
    r = zhoda(siet)
    assert r[-1].telo["vydal"] == "centrala" and uz.stav_rozhodnuti(r) == {navrh: "potvrdene"}
    assert c.sklad.posledna()["id"] == r[-1].id


def test_rozdelena_siet_prejde_na_vitaznu_retaz_bez_straty_zapisov(siet, zaklad, tmp_path):
    c = centrala(siet, kopia(zaklad[0]), tmp_path)
    siet.den(dni_po(0), (2,), kol=4)
    assert c.podpisy.stav()["posledna"] == c.sklad.posledna()["id"]
    s_radou, s_centralou = set(list(siet.domy)[:6]), {*list(siet.domy)[6:], "centrala"}
    siet.skupiny = [s_radou, s_centralou]
    for i in (1, 2, 3):
        siet.den(dni_po(i), (0, 6), kol=4)
    a, z = siet.domy["dom00"], siet.domy["dom08"]
    assert a.posledna["vydal"] == "rada" and z.posledna["vydal"] == "centrala"
    prehrata = a.sklad.posledna()
    a.napis("poznatok", nadpis="Pred spojením")
    zapisy = {d.meno: d.sklad.db.riadky("SELECT id FROM siet_zapisy WHERE uzol=%s", d.sklad.uzol) for d in siet.domy.values()}
    siet.skupiny = None
    siet.den(dni_po(3), (12,), kol=5)
    r = zhoda(siet)
    assert [x.telo["vydal"] for x in r] == ["centrala"] * len(r) and r[-1].id == c.sklad.posledna()["id"]
    assert f"{prehrata['cislo']} {prehrata['id']}" in a.schranka.vsetky("odlozena")
    siet.den(dni_po(4), (0,), kol=5)
    for d in siet.domy.values():
        for m, moje in zapisy.items():
            assert {x["id"] for x in moje} <= {x["id"] for x in d.sklad.db.riadky(
                "SELECT id FROM siet_zapisy WHERE uzol=%s AND stav='platny'", siet.domy[m].sklad.uzol)}
    a.napis("poznatok", nadpis="Po spojení")                # denník pokračuje, nerozdvojil sa
    zhoda(siet)


def test_dve_uzavierky_centraly_s_jednym_cislom_nerozhodne_dom_ani_rada(siet):
    a, b = siet.domy["dom00"], siet.domy["dom01"]
    p = retaz(a.sklad)[-1]
    for d, s in ((a, "prvá"), (b, "druhá")):
        t = uz.vytvor(p, den=dni_po(1).isoformat(), vydal="centrala", seria=1, hodnotenie=p.telo["hodnotenie"],
                      verzia_hodnotenia=ho.VERZIA, rada=p.telo["rada"], sol=sol(s))
        assert d.vymena._dalsia_uzavierka(uz.pridaj_podpisy(t, [uz.podpis(t, par("pracovny"))]))
    pred = a.sklad.posledna()["id"]
    siet.hodiny.teraz = cas(dni_po(3))
    siet.hovor(a, b)
    assert a.vymena.ina_uzavierka == 9 and a.sklad.posledna()["id"] == pred
    teraz = "2026-12-30T00:05:00Z"
    a.schranka.uloz("kontakt", "", {"skusane": teraz, "centrala": None, "iny": teraz})
    assert "dve reťaze" in a.clen.kolo()["caka"] and a.podpisy.podpisana(cislo=10) is None


@pytest.mark.parametrize("vratila_sa", ["na reťaz spred ticha", "na uzávierku rady"])
def test_nastupca_vedie_a_povodna_centrala_sa_s_nim_nepobije(tmp_path, monkeypatch, vratila_sa):
    """Rok ticha: rada zvolí nástupcu, domy ho uznajú, pôvodná centrála mlčí, kým nemá nové poverenie hlavným kľúčom. Platí to,
    aj keď sa vrátila v časti siete, ktorá radu poznala, ale jej voľbu nie: obe reťaze majú vtedy rovnakú epochu."""
    monkeypatch.setattr(ho, "_uroven", lambda *_: "oporny")
    zaklad = postav(tmp_path / "zaklad", 5, 5)
    siet = rozbal(zaklad, tmp_path)
    a = siet.domy["dom00"]
    siet.rozhodne(dni_po(2), 9)
    stary = kopia(zaklad[0] if vratila_sa == "na reťaz spred ticha" else a.sklad)
    for i in range(357, 365):                               # rok sieť stála, potom nabehla aj s kľúčmi spred neho
        siet.rozhodne(dni_po(i), 9 + i - 356)
    ponuka = uz.ponuka(a.sklad.uzol, a.kluce["podpisovy"], par("nastupca"))
    assert a.schranka.prijmi("nastupca", ponuka)
    navrh = a.napis("navrh", hlasovanie=None, odtlacok=proto.odtlacok(ponuka), vec="centrala", bezpecnostny=False)
    pri = a.sklad.posledna()["id"]
    for _ in range(3):
        siet.kolo()
    for m in list(siet.domy)[1:5]:
        siet.domy[m].napis("hlas", hlasovanie=navrh, navrh=navrh, uzavierka=pri, hlas="ano", dovod=None)
    for _ in range(3):
        siet.kolo()
    n = a.posledna["cislo"]
    for i in (365, 366, 367):
        siet.rozhodne(dni_po(i), n + i - 364)
    volba = zhoda(siet)[-1]
    assert volba.telo["nastupca"] == {"navrh": navrh, "uzol": a.sklad.uzol, "pracovny": par("nastupca").jwk["x"]}
    assert volba.ticho_dni >= 365

    # Nástupca spustí program centrály a domy ho uznajú z uzávierky rady, hlavný kľúč nikto nepotreboval.
    siet.vypnute.add("dom00")                               # na tom istom počítači odteraz beží centrála
    b = centrala(siet, kopia(a.sklad), tmp_path, meno="dom00", pracovny="nastupca")
    siet.den(dni_po(368), (0,), kol=8)
    r = zhoda(siet)
    assert r[-1].telo["vydal"] == "centrala" and r[-1].telo["epocha"] == volba.telo["epocha"] + 1
    assert all(d.sklad.centrala() == a.sklad.uzol for d in siet.zive())

    # Pôvodná centrála celý čas uzatvárala sama pre seba. Po spojení prejde na reťaz s nástupcom a mlčí.
    _uzavri(stary, dni_po(3).isoformat(), retaz(stary)[-1].telo["rada"])
    prehrata = stary.posledna()
    assert (retaz(stary)[-1].telo["epocha"] == r[-1].telo["epocha"]) is (vratila_sa == "na uzávierku rady")
    c = centrala(siet, stary, tmp_path)
    siet.den(dni_po(369), (0,), kol=5)
    r = zhoda(siet)
    assert f"{prehrata['cislo']} {prehrata['id']}" in Schranka(c.sklad).vsetky("odlozena")
    assert c.sklad.posledna()["id"] == b.sklad.posledna()["id"] == r[-1].id and r[-1].telo["vydal"] == "centrala"
    assert c.c.udaje.daj("kolo")["vety"] == ["Sieť vedie iná centrála, táto len drží kópiu."]
    assert c.podpisy.stav()["posledna"] is None

    # Nové poverenie hlavným kľúčom má prednosť pred voľbou rady.
    c.c.prevezmi(pr.poverenie(par("hlavny"), uzol=c.sklad.uzol, pracovny=par("pracovny").jwk["x"], seria=2,
                              od_uzavierky=r[-1].cislo + 1))
    siet.den(dni_po(370), (0,), kol=8)
    r = zhoda(siet)
    assert r[-1].seria == 2 and b.c.udaje.daj("kolo")["vety"] == ["Sieť vedie iná centrála, táto len drží kópiu."]
    assert all(d.sklad.centrala() == kod("centrala") for d in siet.zive())


# --- výbor úseku a katalóg ----------------------------------------------------------------------------------------------


def test_clen_vyboru_podpise_suhrn_a_ostatni_hned_skoncia(male, tmp_path, monkeypatch):
    svet = th.dva_useky("p")
    tu.po_useky(svet, 1)
    u = us.usek(svet.s.miesto(kod(svet.doma[0])), 1)
    hodiny = Hodiny(None)

    def ide(po):
        """Členovia výboru spravia svoj beh `po` dňoch od poslednej uzávierky; pred ním sa dovolali susedovi."""
        hodiny.teraz = cas(date.fromisoformat(svet.uzavierky[-1]["den"]) + timedelta(days=po))
        for s, c in domy.values():
            c.schranka.uloz("kontakt", "", {"iny": hodiny.teraz.strftime("%Y-%m-%dT%H:%M:%SZ")})
        vybor, n = svet.s.vybor(u), svet.s.posledna()["cislo"] + 1
        clenovia = [domy[m] for m in svet.doma if kod(m) in vybor]
        return [c.kolo() for _, c in clenovia], [(s, c, r) for s, c in clenovia for r in s.navrhy(n, u)], vybor

    def dom(m):
        (tmp_path / m).mkdir()
        s = th.zivy_dom(svet, m)
        p = cr.PodpisyRady(par(f"{m}-podpisovy"), tmp_path / m, tmp_path / m / "bezi", cas=lambda: zapnute.timestamp())
        return s, cr.ClenRady(s, p, teraz=lambda: hodiny.teraz)
    zapnute = cas(date.fromisoformat(svet.uzavierky[-1]["den"]) + timedelta(days=1))
    domy = {m: dom(m) for m in svet.doma}
    # Po štarte počítača nevie, či nie je zo zálohy. Kým sieť deň neuzavrie, číslo je stále to isté a čas nič nezmení.
    for po in (1, 30):
        behy, navrhy, _ = ide(po)
        assert {v["rola"] for v in behy} == {"vybor"} and any("uzavrie deň" in v["caka"] for v in behy) and not navrhy
    while svet.uzavierky[-1]["den"] < (zapnute + cr.VYBOR_CAKA).date().isoformat():
        svet.dalsia()
    for s, _ in domy.values():
        th.dorovnaj(svet, s)
    behy, navrhli, vybor = ide(1)
    assert len(navrhli) == 1 and len(json.loads(navrhli[0][2]["podpisy"])) == 1                     # navrhuje len ten, kto je na rade
    # Záznam vrátený zo zálohy o podpise nevie, ale sieť ho ukazuje. Iný súhrn s tým číslom už dom nepodpíše, ten istý áno.
    s, c, r = navrhli[0]
    prvy, zaznam = json.loads(r["suhrn"]), c.podpisy._vybor._db
    zaznam.execute("DELETE FROM podpisane")
    with monkeypatch.context() as mp:
        mp.setattr(su, "clen", lambda sklad, usek, podpisuj, navrhuje: podpisuj({**prvy, "zapisov": prvy["zapisov"] + 1}))
        assert "o ktorom jeho záznam nevie" in c.kolo()["caka"]
        assert zaznam.execute("SELECT COUNT(*) FROM podpisane").fetchone() == (0,)
        mp.setattr(su, "clen", lambda sklad, usek, podpisuj, navrhuje: podpisuj(prvy))
        assert c.kolo()["caka"] == "" and zaznam.execute("SELECT odtlacok FROM podpisane").fetchone() == (r["id"],)
        c.schranka.zmaz("kontakt")                          # bez suseda sa nepodpisuje ani súhrn
        assert "susedovi" in c.kolo()["caka"]
    # Kto vo výbore nie je, nič nepočíta ani sa podpisovača nepýta.
    monkeypatch.setattr(s, "vybor", lambda *_: tuple(x for x in vybor if x != s.uzol))
    c.podpisy = None
    monkeypatch.setattr(su, "spocitaj", lambda *a, **kw: pytest.fail("výpočet mimo výboru"))
    v = c.kolo()
    assert (v["rola"], v["caka"]) == (None, "")


def test_katalog_malej_siete_si_dom_spocita_raz_po_uzavierke(siet):
    a = siet.domy["dom00"]
    siet.kolo()
    volani = []
    with pytest.MonkeyPatch.context() as mp:
        povodna = su.polozky_katalogu
        mp.setattr(su, "polozky_katalogu", lambda *x, **kw: volani.append(1) or povodna(*x, **kw))
        a.schranka.zmaz("katalog")
        a.clen.kolo()
        a.clen.kolo()
    assert volani == [1] and a.schranka.daj("katalog") == a.sklad.posledna()["id"]


# --- služby v dome --------------------------------------------------------------------------------------------------------


def test_podpisovac_za_zasuvkou_a_volba_domacnosti(tmp_path):
    nastavenie, soket = tmp_path / "nastavenie.json", tmp_path / "soket"
    (tmp_path / "zaznamy").mkdir()

    def sluzba():
        podpisy = cr.PodpisyRady(par("podpisovy"), tmp_path / "zaznamy", tmp_path / "bezi", smie=lambda: sr.smie(nastavenie))
        sr.SluzbaPodpisu(podpisy, os.getuid()).bez(soket)
    threading.Thread(target=sluzba, daemon=True).start()
    z = sr.Zasuvka(soket)
    for _ in range(200):
        if soket.exists():
            break
        threading.Event().wait(0.01)
    assert z.stav() == {"podpisovy": par("podpisovy").jwk["x"], "smie": True, "kluce": []}
    c = z.clenstvo(uzol=kod("dom"), uzavierka=[1, hexa("u")])
    assert uz.over_clenstvo(c, par("podpisovy").jwk["x"], [1, hexa("u")]) and z.stav()["kluce"] == [c["tyzdenny"]]
    nastavenie.write_text('{"rada": false}', encoding="utf-8")                                      # platí hneď, bez reštartu
    with pytest.raises(po.Odmietnute, match="vypla"):
        z.clenstvo(uzol=kod("dom"), uzavierka=[1, hexa("u")])
    with pytest.raises(ChybaSiete):
        z.uzavierka(telo={}, kluc="nezmysel")
    with pytest.raises(AttributeError):
        z.zapecat()                                         # cez zásuvku sa pečať vypýtať nedá


def test_podpisovac_nepocuva_ineho_pouzivatela(tmp_path):
    (tmp_path / "z").mkdir()
    sluzba = sr.SluzbaPodpisu(cr.PodpisyRady(par("podpisovy"), tmp_path / "z", tmp_path / "bezi"), os.getuid() + 1)
    a, b = socket.socketpair()
    with a, b:
        sluzba.obsluz(b)
        assert "hovoriť nesmie" in json.loads(a.recv(10000))["text"]


@pytest.fixture
def sluzba(siet, tmp_path):
    """Služba siete domu dom00 nad jeho skladom. `odpovie` určí, kto sa jej ozve."""
    d = siet.domy["dom00"]
    d.sklad.uzol = None
    s = sl.Sluzba(d.sklad, "", d.kluce["sietovy"], {
        "poverenia": [], "preukaz_centraly": vydany("centrala", od=0, do="2036-01-01", hlas=False), "verzia": "2027.1.0"},
        {}, cesta_stavu=tmp_path / "stav.json", teraz=lambda: siet.hodiny.teraz, nahoda=random.Random(1), miesto=lambda: 0)
    s.volal = []

    async def rozhovor(kto, oznacenie, zacni):
        s.volal.append(kto)
        return vy.Priebeh(dovod=s.odpovie(kto))
    s.spojenia.rozhovor = rozhovor
    return s


def test_sluzba_siete_zapoji_kandidata_a_zapise_koho_zastihla(siet, sluzba):
    centrala_ = par("centrala-sietovy").jwk["x"]
    sluzba.odpovie = lambda kto: "nedostupny" if kto == centrala_ else ""
    asyncio.run(sluzba.kolo())
    assert sluzba.vymena.rada is sluzba.schranka and sluzba.vymena.clen and sluzba.vymena.tabulky
    assert sluzba.schranka.daj("ja") == kod("dom00") and len(sluzba.volal) == len(set(sluzba.volal)) == 9
    k = sluzba.schranka.daj("kontakt")
    assert k["skusane"] == k["iny"] == "2026-12-27T01:05:00Z" and k["centrala"] is None
    sluzba.odpovie = lambda kto: "strop"                    # aj odmietnutie je odpoveď
    asyncio.run(sluzba.kolo())
    assert sluzba.schranka.daj("kontakt")["centrala"] == "2026-12-27T01:05:00Z"
    v = sr.kolo(sluzba.sklad, siet.domy["dom00"], teraz=lambda: siet.hodiny.teraz)
    assert v["rola"] == "clen" and sl.RADA["clen"] in sluzba.stav()["vety"]


def test_sluzba_siete_po_vypnuti_pomoci_nezverejni_nic_do_rady(sluzba):
    sluzba.nastavenie, sluzba.odpovie, sluzba.vymena._dobehnute = {"rada": False}, lambda kto: "", sluzba.teraz()
    asyncio.run(sluzba.kolo())
    assert sluzba.vymena.rada is None and sluzba.vymena.clen is None and sluzba.sklad.tep(kod("dom00")) is None
    sluzba.schranka.uloz("stav", "", {"rola": "odmietol", "caka": "", "podpisal": 0, "cas": "2026-12-27T01:05:00Z"})
    assert sl.RADA["odmietol"] in sluzba.stav()["vety"]
    sluzba.schranka.uloz("stav", "", {"rola": "clen", "caka": "", "podpisal": 0, "cas": "2026-12-27T00:00:00Z"})
    assert sluzba.stav()["rada"] is None                    # hodinu starý stav už nie je pravda


def test_beh_clena_pocka_kym_sluzba_povie_ktory_uzol_som(siet):
    d = siet.domy["dom00"]
    d.sklad.uzol = None
    assert sr.kolo(d.sklad, None, teraz=lambda: siet.hodiny.teraz) is None


# --- krok 14 a príkaz človeka ---------------------------------------------------------------------------------------------


def test_krok_nasadi_radu_s_vlastnymi_pouzivatelmi_a_opakovanie_nic_nemeni(k):
    s = tk.zapoj(k)
    assert s.bezi == {*k14.BEZIA, k14.SLUZBA_OCHRANY} and s.zapnute == set(k14.BEZIA)
    assert s.pouzivatelia == {"redimo-siet", "redimo-siet-rada", "redimo-siet-podpis", "redimo-siet-pero"}
    kto_cita = {p: "siet_navrhy" in "".join(k14.prikazy_databazy(p)) for p in (k14.POUZIVATEL, k14.POUZIVATEL_RADY)}
    assert kto_cita == {k14.POUZIVATEL: True, k14.POUZIVATEL_RADY: False}       # čo dom ešte neposlal, program rady nevidí
    assert s.prava["redimo-siet-rada"] == s.prava["redimo-siet"] and "redimo-siet-podpis" not in s.prava
    assert s.trezor["KARDEA_SIET_PODPISOVY"] and "/run/kardea/trezor/siet_podpisovy" in s.subory
    for j in ("redimo-domov-siet-podpis.service", "redimo-domov-siet-kolo.service", "redimo-domov-siet-kolo.timer"):
        assert s.subory[f"/etc/systemd/system/{j}"] == (JEDNOTKY / j).read_bytes()
    s.zapisy.clear()
    s.volania.clear()
    k14.KROK.sprav(k)
    assert s.zapisy == [] and [v[1] for v in s.zmeny() if v[0] == "systemctl"] == ["start"]          # len ochrana, tá sa obnovuje


def test_krok_povie_ked_program_rady_stoji_a_vypnutie_siete_ho_zastavi(k):
    s = tk.zapoj(k)
    s.bezi.discard(k14.SLUZBA_PODPISU)
    assert [co for ok, co in tk.stav(k) if not ok] == [
        "Program člena rady siete stojí (redimo-domov-siet-podpis.service). Zvyšok siete aj domácnosti funguje ďalej."]
    k14.KROK.sprav(k)
    assert all(ok for ok, _ in tk.stav(k))
    s.modul(False)
    assert [ok for ok, _ in tk.stav(k)] == [True, False]
    k14.KROK.sprav(k)
    assert s.bezi == {k14.SLUZBA_OCHRANY} and s.zapnute == set() and [ok for ok, _ in tk.stav(k)] == [True]


def test_clovek_pomoc_v_rade_vypne_a_zapne_jednym_prikazom(k, domov):
    s = tk.zapoj(k)
    s.stav_sluzby(vety=["Som uzol-bcdfghjklm.", sl.RADA["clen"]])
    assert domov(["siet", "stav"]) == 0 and sl.RADA["clen"] in k.hlasenia[-1]
    assert domov(["siet", "rada", "vypnut"]) == 0 and "nemá vplyv" in k.hlasenia[-1]
    assert json.loads(s.subory[k14.NASTAVENIE]) == {"rada": False} and s.zmeny()[-1] == ["systemctl", "restart", k14.SLUZBA]
    assert domov(["siet", "rada", "zapnut"]) == 0 and "siet rada vypnut" in k.hlasenia[-1]
    assert json.loads(s.subory[k14.NASTAVENIE]) == {"rada": True}
    assert domov(["siet", "rada"]) == 2


def test_jednotky_rady_maju_strop_kluc_len_podpisovac_a_internet_nikto():
    podpis, kolo = ([r for r in (JEDNOTKY / f"redimo-domov-siet-{m}.service").read_text(encoding="utf-8").splitlines()
                     if not r.startswith("#")] for m in ("podpis", "kolo"))
    for r in ("RestrictAddressFamilies=AF_UNIX", "IPAddressDeny=any", "NoNewPrivileges=yes", "CapabilityBoundingSet=",
              f"ConditionPathExists={k14.SUHLAS}"):
        assert r in podpis and r in kolo, r
    assert "LoadCredential=podpisovy:/run/kardea/trezor/siet_podpisovy" in podpis and not [r for r in kolo if "Credential" in r]
    assert f"User={k14.POUZIVATEL_PODPISU}" in podpis and f"User={k14.POUZIVATEL_RADY}" in kolo and sr.POUZIVATEL == k14.POUZIVATEL_RADY
    assert {"RuntimeDirectoryPreserve=yes", "StateDirectory=redimo-siet-podpis", "MemoryMax=64M"} <= set(podpis)
    assert {"Type=oneshot", "MemoryMax=512M", "TimeoutStartSec=20min"} <= set(kolo)
    assert sr.SOKET == "/run/redimo-siet-podpis/soket" and "-/run/mysqld" in podpis[-4]
    for riadky, prikaz in ((podpis, "podpis"), (kolo, "kolo")):
        _, _, program, co = next(r for r in riadky if r.startswith("ExecStart=")).split()
        assert program.removeprefix(f"{k14.ZAKLAD}/") in k14.PROGRAMY and co == prikaz
    # Služba s internetom ostáva v doterajšom strope.
    assert "MemoryMax=128M" in (JEDNOTKY / k14.SLUZBA).read_text(encoding="utf-8").splitlines()


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="systém nemá systemd")
@pytest.mark.parametrize("meno", ["podpis.service", "kolo.service", "kolo.timer"])
def test_volby_jednotiek_rady_pozna_systemd(tmp_path, meno):
    def nezname(text):
        (tmp_path / meno).write_text(text, encoding="utf-8")
        r = subprocess.run(["systemd-analyze", "verify", "--man=no", str(tmp_path / meno)], capture_output=True, text=True, timeout=60)
        return [x for x in r.stderr.splitlines() if re.search(re.escape(meno) + r":\d+:", x)]
    text = (JEDNOTKY / f"redimo-domov-siet-{meno}").read_text(encoding="utf-8")
    if not nezname(text.replace("Description=", "Nezmysel=")):
        pytest.skip("systemd-analyze tu jednotky neoveruje")
    assert nezname(text) == []


def test_na_stroj_ide_vsetko_co_program_rady_nacita(tmp_path):
    """Z nasadeného stromu, nie z repozitára: chýbajúci modul by sa ukázal až v domácnosti."""
    for p in k14.PROGRAMY:
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(k14.REPO / p, tmp_path / p)
    r = subprocess.run(["python3", "-I", "-B", str(tmp_path / "jadro/siet/sluzba_rady.py"), "podpis"], capture_output=True, text=True,
                       timeout=60, env={"PATH": "/usr/bin:/bin"})
    assert (r.returncode, r.stderr) == (1, "Podpisovač nedostal podpisový kľúč. Zopakujte krok 14-siet.\n")
