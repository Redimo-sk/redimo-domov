"""Testy centrály siete: jadro/siet/centrala.py a sluzba_centrala.py, nastroje/centrala_kluce.py a instalacia/centrala.

Celá sieť beží v pamäti: skutočný sklad nad SQLite, skutočná výmena aj podpisy, len čas je vymyslený a kľúče sú na skúšku.
Domy volajú centrálu, ona ich nie, presne ako v malej sieti. HTTPS sa skúša na slučke vlastného počítača.
"""

import asyncio
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import test_siet_ponuka as tp
import test_siet_sklad as ts
import test_siet_suhrny as th
import test_siet_useky as tu
from test_siet_sklad import HLAVNY, POVERENIE, id, novy_sklad
from test_siet_spojenie import RELE
from test_siet_zapis import RA, hexa, kod, par, sol, telo, tri, vydany

from siet import centrala as ce
from siet import hodnotenie as ho
from siet import podpisovac as po
from siet import preukaz as pr
from siet import sluzba_centrala as sc
from siet import sluzba_siet as sl
from siet import spojenie as sp
from siet import suhrny as su
from siet import useky as us
from siet import uzavierka as uz
from siet import vetva as ve
from siet import vydanie as siet_vydanie
from siet import vymena as vy
from siet import zapis
from siet.zapis import ChybaSiete, proto

from rd import vydanie

male = tu.male
CENTRALA = RA / "instalacia" / "centrala"
CLOVEK = {"rola": "posudzovatel", "posudzovatel": "c1a2b3d4"}
SCHVALUJE = {"rola": "schvalovatel", "posudzovatel": "c1a2b3d4"}
MAJITEL = {"rola": "majitel", "posudzovatel": "m1a2b3d4"}
NOVE_RELE = [{"adresa": f"https://rele{i}.example.com", "prevadzkuje": p} for i, p in enumerate(("redimo", "zmluva", "zmluva"))]


def modul(cesta):
    spec = importlib.util.spec_from_file_location(cesta.stem + "_pre_centralu", cesta)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def tabulky_centraly(db):
    """Tabuľky centrály z databaza.sql vedľa tabuliek siete."""
    db.conn.c.execute("ATTACH ':memory:' AS centrala")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ts, "SCHEMA", (CENTRALA / "databaza.sql").read_text(encoding="utf-8"))
        for p in ts.schema_pre_sqlite():
            if "`rd_schema`" not in p:
                db.conn.c.execute(p if "`centrala_schranka`" in p else p.replace("CREATE TABLE ", "CREATE TABLE centrala."))


def vsetko(db) -> dict:
    """{tabuľka: riadky} siete aj centrály."""
    return {f"{s}.{r['name']}": db.riadky(f"SELECT * FROM {s}.{r['name']}") for s in ("main", "centrala")
            for r in db.riadky(f"SELECT name FROM {s}.sqlite_master WHERE type='table'")}


def zaloha(sklad):
    """Kópia celej databázy, ako by ju obnovila záloha."""
    novy = novy_sklad()
    tabulky_centraly(novy.db)
    for tabulka, riadky in vsetko(sklad.db).items():
        novy.db.zmen(f"DELETE FROM {tabulka}")
        for r in riadky:
            novy.db.zmen(f"INSERT INTO {tabulka} ({','.join(r)}) VALUES ({','.join(['%s'] * len(r))})", *r.values())
    return novy


def dovod(f, *a, **kw):
    """Dôvod odmietnutia, alebo None."""
    try:
        f(*a, **kw)
    except ChybaSiete as e:
        return e.dovod
    return None


def retaz(sklad):
    """Celá reťaz uzávierok overená od hlavného kľúča."""
    return uz.over_retaz([json.loads(r["telo"]) for r in sklad.db.riadky("SELECT telo FROM siet_uzavierky ORDER BY cislo")],
                         sklad._poverenia())


class Uzol:
    """Spoločné pre dom aj centrálu."""

    @property
    def uzol(self):
        return self.sklad.uzol

    def hovor(self, druhy):
        """Rozhovor, ktorý začal tento uzol."""
        for u in (self, druhy):
            u.vymena.zmena()
        g = self.vymena.rozhovor(druhy.sietovy)
        with contextlib.suppress(StopIteration):
            von = next(g)
            while (dnu := druhy.vymena.odpovedz(self.sietovy, von)) is not None:
                von = g.send(dnu)
        g.close()


class Dom(Uzol):
    def __init__(self, siet, meno):
        self.siet, self.meno, self.kluce, self.sklad = siet, meno, tri(meno), novy_sklad()
        self.sietovy = self.kluce["sietovy"].jwk["x"]
        self.sklad.pridaj_preukaz(siet.preukaz_centraly)
        self.vymena = vy.Vymena(self.sklad, None, self.kluce["sietovy"], teraz=lambda: siet.cas)

    def ziadost(self, kluce=None, **kw):
        return pr.ziadost(kluce or self.kluce, sol(f"výzva {self.meno}"), **kw)

    def prijmi_preukaz(self, p):
        assert self.sklad.pridaj_preukaz(p).stav == "prijaty"
        self.vymena.uzol = p["uzol"]
        return self

    def napis(self, druh, **zmeny):
        """Vlastný zápis do vlastného denníka, zatiaľ len doma."""
        self.sklad._pise = self.uzol
        t = telo(druh, sol=sol(f"{self.meno} {self.siet.cas} {druh} {zmeny}"), **zmeny)
        h = zapis.podpis_zapis(self.sklad.priprav(self.uzol, druh, t, self.siet.cas.strftime("%Y-%m-%dT%H:00:00Z")),
                               self.kluce["podpisovy"])
        assert self.sklad.vloz(h, t).telo == "mam"
        return h, t

    # --- člen rady: čo raz bude robiť program v dome ---

    def tyzdenny(self):
        """Môj kľúč v dnešnej rade, alebo None."""
        u = self.sklad.posledna()
        rada = json.loads(u["telo"])["rada"]
        return next((k for n in range(u["cislo"] + 1) if (k := par(f"{self.meno}-tyzden{n}")).jwk["x"] in rada), None)

    def clen(self, vyzva):
        u, kluc = self.sklad.posledna(), self.tyzdenny()
        vrchol, novy = [u["cislo"], u["id"]], par(f"{self.meno}-tyzden{u['cislo']}")
        return {"vrchol": uz.vrchol(kluc, vrchol, vyzva) if vyzva and kluc else None,
                "clenstvo": uz.clenstvo(self.uzol, self.kluce["podpisovy"], novy, vrchol)}

    def tep(self):
        u = self.sklad.posledna()
        self.sklad.vloz_tep(zapis.tep(self.kluce["sietovy"], uzol=self.uzol, verzia="2027.1.0", uzavierka=[u["cislo"], u["id"]],
                                      cas=self.siet.cas.strftime("%Y-%m-%dT%H:00:00Z")), self.siet.cas)


class Centrum(Uzol):
    """Centrála so všetkými službami a domy okolo nej. `preukaz` je pre záložnú, `hodiny` má so sieťou spoločné."""

    def __init__(self, tmp, meno="centrala", pracovny="pracovny", preukaz=None, hodiny=None):
        self.tmp, self.meno, self.pracovny, self.domy, self.poradie = tmp, meno, pracovny, {}, 0
        self.hodiny = hodiny or [datetime(2027, 1, 1, 0, 5, tzinfo=timezone.utc)]
        self.sietovy = par(f"{meno}-sietovy").jwk["x"]
        self.preukaz_centraly = vydany("centrala", od=0, do="2028-01-01", hlas=False)
        sklad = novy_sklad()
        tabulky_centraly(sklad.db)
        for p in (self.preukaz_centraly, preukaz):
            assert p is None or sklad.pridaj_preukaz(p).stav == "prijaty"
        self.spusti(sklad)

    @property
    def cas(self):
        return self.hodiny[0]

    @cas.setter
    def cas(self, x):
        self.hodiny[0] = x

    def spusti(self, sklad=None, priecinok="podpis"):
        """Štart všetkých služieb nad databázou `sklad`. Iný `priecinok` je podpisovač bez svojich záznamov."""
        (self.tmp / priecinok).mkdir(exist_ok=True, parents=True)
        self.sklad, kluc = sklad or self.sklad, par(f"{self.meno}-sietovy")
        self.podpisy = ce.Podpisy(par(self.pracovny), par(f"{self.meno}-podpisovy"), kluc, self.tmp / priecinok,
                                  teraz=lambda: self.cas)
        self.sklad.uzol = ce.kto_som(self.sklad, self.podpisy.stav()["podpisovy"])
        self.c = ce.Centrala(self.sklad, self.podpisy, teraz=lambda: self.cas, verzia="2027.1.0")
        self.vymena = sc.VymenaCentraly(self.sklad, self.sklad.uzol, kluc, teraz=lambda: self.cas,
                                        strop=sc.StropCentraly(lambda: self.cas, na_den=sc.PRENOS_DENNE))
        self.portal = sc.Portal(self.c, ["portál"])
        return self

    def pridaj(self, meno):
        d = Dom(self, meno)
        p = self.zmen("preukazy", {"ziadost": d.ziadost(), "vyzva": sol(f"výzva {meno}"), "hlas": True})["preukaz"]
        self.domy[meno] = d.prijmi_preukaz(p)
        d.hovor(self)
        return d

    # --- portál ---

    def volaj(self, metoda, cesta, t=None, kluc=None, certifikat="portál"):
        self.poradie += 1
        hlavicky = {"Redimo-Poziadavka": kluc or f"poziadavka-{self.poradie:08}"}
        stav, von = self.portal.vybav(metoda, f"/v1/{cesta}", hlavicky, b"" if t is None else json.dumps(t).encode(), certifikat)
        return stav, json.loads(von)

    def zmen(self, cesta, t, **kw):
        stav, von = self.volaj("POST", cesta, t, **kw)
        assert stav == 200, von
        return von

    def odmietne(self, cesta, t, **kw):
        stav, von = self.volaj("POST", cesta, t, **kw)
        assert stav != 200 and von["veta"]
        return von["kod"]

    def daj(self, cesta):
        stav, von = self.volaj("GET", cesta)
        assert stav == 200, von
        return von

    # --- čas ---

    def kolo(self):
        self.vymena.zmena()
        return self.c.kolo()

    def ozvi_sa(self, bez=""):
        for m, d in self.domy.items():
            if m not in bez:
                d.hovor(self)

    def denne(self, dni=1, bez=""):
        """Každý deň uzávierka a dve výmeny s každým domom. Vráti telo poslednej uzávierky."""
        for _ in range(dni):
            self.cas = (self.cas + timedelta(days=1)).replace(hour=0, minute=5)
            self.kolo()
            for _ in range(2):
                self.ozvi_sa(bez)
                self.cas += timedelta(minutes=10)
                for d in self.domy.values():
                    if d.vymena.clen:
                        d.tep()
        return json.loads(self.sklad.posledna()["telo"])

    # --- rada ---

    def zostav_radu(self, mena):
        """Domy prispejú, človek ich uzná za spôsobilé a po týždni z nich centrála zloží radu."""
        prve = [id(self.domy[m].napis("poznatok", nadpis=f"Rada {m} {i}")) for m in mena for i in range(3)]
        self.ozvi_sa()
        assert self.odmietne(f"preukazy/{self.domy[mena[0]].uzol}/sposobilost", {"uznat": True, **SCHVALUJE}) == "podmienky"
        for z in prve:
            self.zmen("rozhodnutia", {"prispevok": z, "vysledok": "prijat", "dovod": None, **CLOVEK})
        self.denne()
        for m in mena:
            cesta = f"preukazy/{self.domy[m].uzol}/sposobilost"
            assert self.odmietne(cesta, {"uznat": True, **CLOVEK}) == "tvar"        # len schvaľovateľ
            assert self.zmen(cesta, {"uznat": True, **SCHVALUJE})["preukaz"]["rada"]
            self.domy[m].vymena.clen = self.domy[m].clen
        u = self.denne(8)
        self.vahy, self.tabulka = self.c._clenovia(u["cislo"]), self.sklad.zoznam(self.sklad.posledna()["id"], "tabulka")
        assert len(u["rada"]) == len(mena) == len(self.vahy)

    def ticho(self, dni):
        """Centrála stojí. Uzávierky podpíše väčšina rady, domy si ich aj zápisy odovzdajú medzi sebou."""
        domy = list(self.domy.values())
        for _ in range(dni):
            self.cas = (self.cas + timedelta(days=1)).replace(hour=1, minute=0)
            s, den = domy[0].sklad, self.cas.date().isoformat()
            p = retaz(s)[-1]
            v, konce = su.mala_siet(s, den, self.tabulka)
            vysledky, _ = su.hlasovania(s, den, lambda n: self.vahy, uz._dni(p.prva_rady or den, den) + 1)
            u = uz.vytvor(p, den=den, vydal="rada", stvorice=konce, hodnotenie=ho.odtlacok(v.tabulka), hlasovania=vysledky,
                          verzia_hodnotenia=ho.VERZIA, rada=p.telo["rada"])
            clenovia = [k for d in domy if (k := d.tyzdenny())]
            u, self.tabulka = uz.pridaj_podpisy(u, [uz.podpis(u, k) for k in clenovia[:len(clenovia) // 2 + 1]]), v.tabulka
            assert domy[0].vymena._dalsia_uzavierka(u)
            s.pridaj_listy(u["cislo"], konce)               # člen rady strom aj tabuľku spočítal, preto ich má
            s.pridaj_zoznam(zapis.id_uzavierky(u), "tabulka", v.tabulka, vlastny=True)
            for a, b in zip(domy[1:] + domy, domy + domy[1:]):
                if a is not b:
                    a.hovor(b)


@pytest.fixture
def siet(tmp_path):
    s = Centrum(tmp_path)
    assert s.c.zaloz()["cislo"] == 1 and s.kolo() == []
    for m in "abcd":
        s.pridaj(m)
    return s


# --- preukazy --------------------------------------------------------------------------------------------------------


def test_preukaz_od_ziadosti_po_zrusenie(siet):
    d = Dom(siet, "novy")
    t = {"ziadost": d.ziadost(prezyvka="Dom pri lese"), "vyzva": sol("výzva novy"), "hlas": False}
    p = siet.zmen("preukazy", t)
    assert (p["preukaz"]["seria"], p["preukaz"]["plati_do"], p["podpise_uzol"]) == (1, "2028-01-01", False)
    assert siet.zmen("preukazy", t) == p                                # stratená odpoveď nevytvorí druhý uzol
    cudzi = pr.ziadost({**d.kluce, "obnovovaci": par("iny")}, sol("výzva novy"))
    assert siet.odmietne("preukazy", {**t, "vyzva": sol("iná")}) == "vyzva"
    assert siet.odmietne("preukazy", {**t, "ziadost": cudzi}) == "kluce"
    siet.domy["novy"], uzol = d.prijmi_preukaz(p["preukaz"]), p["preukaz"]["uzol"]
    siet.denne()
    assert siet.odmietne("preukazy", {"uzol": uzol, "hlas": False}) == "skoro"
    # O rok: obnova bez podpisu uzla, výmena kľúča len s ním.
    siet.cas = siet.cas.replace(month=11, day=10)
    siet.denne()
    assert siet.zmen("preukazy", {"uzol": uzol, "hlas": True, **SCHVALUJE})["preukaz"]["plati_do"] == "2028-11-11"
    siet.denne()
    assert d.sklad.preukaz(uzol)["seria"] == 2 and siet.sklad.preukaz(kod("centrala"))["seria"] == 2    # aj centrále sama
    nove = {**d.kluce, "podpisovy": par("novy-podpisovy2")}
    p = siet.zmen("preukazy", {"ziadost": d.ziadost(nove, uzol=uzol), "vyzva": sol("výzva novy"), "hlas": True})
    assert p["podpise_uzol"] and siet.daj(f"uzly/{uzol}")["hlas"] and siet.sklad.preukaz(uzol)["seria"] == 2
    assert d.sklad.pridaj_preukaz(p["preukaz"]).stav == "odmietnuty"    # centrála uzlu nový kľúč nevnúti
    assert d.sklad.pridaj_preukaz(pr.podpis(p["preukaz"], d.kluce["podpisovy"])).stav == "prijaty"
    d.kluce = nove
    siet.denne(2)
    assert siet.sklad.preukaz(uzol)["podpisovy"] == nove["podpisovy"].jwk["x"]
    # Zrušený sa bez novej žiadosti nevráti a vidí to celá sieť.
    od = siet.zmen(f"preukazy/{uzol}/zrusenie", {"dovod": "ukradnuty_kluc", **MAJITEL})["od_uzavierky"]
    assert od == siet.sklad.posledna()["cislo"] + 1 and siet.daj(f"uzly/{uzol}")["plati"]
    siet.denne()
    assert not siet.daj(f"uzly/{uzol}")["plati"] and siet.domy["a"].sklad.preukaz(uzol) is None
    assert siet.odmietne("preukazy", {"uzol": uzol, "hlas": True}) == "zruseny"


@pytest.mark.parametrize("preco", ["zneuzitie", "ukradnuty_kluc", "strateny_kluc", "ziadost"])
def test_dom_vylucany_za_zneuzitie_novy_preukaz_nedostane(siet, preco):
    d = siet.domy["a"]
    siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": preco, **MAJITEL})
    t = {"ziadost": d.ziadost(uzol=d.uzol), "vyzva": sol("výzva a"), "hlas": False}
    if preco != "zneuzitie":                                            # ako doteraz
        assert siet.zmen("preukazy", t)["preukaz"]["seria"] == 2
        return
    pred = vsetko(siet.sklad.db)
    stav, von = siet.volaj("POST", "preukazy", t, kluc="vylucany-dom-a-01")
    assert (stav, von) == (422, {"kod": "zruseny", "veta": ce.VYLUCENY})
    assert siet.volaj("POST", "preukazy", t, kluc="vylucany-dom-a-01") == (stav, von) and vsetko(siet.sklad.db) == pred
    # Ani so žiadosťou bez kódu uzla: starý preukaz sa nevráti a s jeho kľúčom nový nevznikne.
    assert siet.odmietne("preukazy", {**t, "ziadost": d.ziadost(), "hlas": True}) == "zruseny"
    nove = {**d.kluce, "podpisovy": par("a-podpisovy-po"), "sietovy": par("a-sietovy-po")}
    assert siet.odmietne("preukazy", {**t, "ziadost": d.ziadost(nove)}) == "zruseny"
    # Vylúčený majiteľ si dôvod nezmení ďalším zrušením.
    siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": "ukradnuty_kluc", **MAJITEL})
    assert siet.odmietne("preukazy", t) == "zruseny"
    siet.denne()
    assert siet.odmietne("preukazy", t) == "zruseny" and not siet.daj(f"uzly/{d.uzol}")["plati"]


def test_zruseny_preukaz_bez_dovodu_rozhodne_clovek(siet):
    d = siet.domy["b"]
    z = siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": "ukradnuty_kluc", **MAJITEL})["zapis"]
    siet.sklad.db.zmen("DELETE FROM siet_tela WHERE id=%s", z)
    t = {"ziadost": d.ziadost(uzol=d.uzol), "vyzva": sol("výzva b"), "hlas": False}
    assert siet.odmietne("preukazy", t) == "zruseny"
    siet.sklad.db.zmen("DELETE FROM siet_zapisy WHERE id=%s", z)
    assert siet.odmietne("preukazy", t) == "zruseny"


def test_vylucany_dom_vrati_len_schvalovatel_a_bez_hlasu(siet):
    d = siet.domy["c"]
    siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": "zneuzitie", **MAJITEL})
    siet.denne()
    t = {"ziadost": d.ziadost(uzol=d.uzol), "vyzva": sol("výzva c")}
    for rola in (CLOVEK, MAJITEL):
        assert siet.odmietne("preukazy", {**t, **rola}) == "tvar"
    assert siet.odmietne("preukazy", {**t, "hlas": True}) == "zruseny"
    kluc = "vratenie-domu-c-01"
    von = siet.zmen("preukazy", {**t, **SCHVALUJE}, kluc=kluc)
    assert (von["preukaz"]["seria"], von["preukaz"]["hlas"], von["podpise_uzol"]) == (3, False, False)   # vylúčenie zrušilo aj 2
    assert siet.zmen("preukazy", {**t, **SCHVALUJE}, kluc=kluc) == von and len(siet.sklad._preukazy(d.uzol)) == 3
    siet.denne()
    assert siet.daj(f"uzly/{d.uzol}")["plati"] and not siet.daj(f"uzly/{d.uzol}")["hlas"]
    # Hlas sa žiada osobitne.
    assert siet.odmietne("preukazy", {"uzol": d.uzol, "hlas": True}) == "podmienky"
    assert siet.zmen("preukazy", {"uzol": d.uzol, "hlas": True, **SCHVALUJE})["preukaz"]["hlas"]


def test_vylucenie_plati_aj_ked_majitel_zrusil_preukaz_skor(siet):
    d, n = siet.domy["a"], siet.sklad.posledna()["cislo"]
    d.napis("zrusenie", dovod="strateny_kluc", pokyn=pr.zrusenie(d.kluce["obnovovaci"], uzol=d.uzol, seria=1, od_uzavierky=n + 1))
    d.hovor(siet)
    assert [json.loads(r["pokyn"])["podpisal"] for r in siet.sklad._zrusenia(d.uzol)] == ["obnovovaci"]
    siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": "zneuzitie", **MAJITEL})
    t = {"ziadost": d.ziadost(uzol=d.uzol), "vyzva": sol("výzva a"), "hlas": False}
    assert siet.odmietne("preukazy", t) == "zruseny"
    # Ani keď sklad podrží len pokyn majiteľa: rozhoduje zápis centrály v denníku.
    assert siet.sklad.pridaj_zrusenie(pr.zrusenie(d.kluce["obnovovaci"], uzol=d.uzol, seria=2, od_uzavierky=1)).stav == "prijaty"
    assert {json.loads(r["pokyn"])["podpisal"] for r in siet.sklad._zrusenia(d.uzol)} == {"obnovovaci"}
    assert siet.odmietne("preukazy", t) == "zruseny"
    siet.denne()
    assert siet.odmietne("preukazy", t) == "zruseny"


def test_vylucenie_plati_aj_po_prevzati_vedenia(siet, tmp_path):
    siet.denne()
    p = siet.c.vydaj_preukaz(Dom(siet, "zalozna").ziadost(), sol("výzva zalozna"), False)["preukaz"]
    zalozna = Centrum(tmp_path / "zalozna", "zalozna", "pracovny2", p, siet.hodiny)
    zalozna.hovor(siet)
    siet.denne()
    d = siet.domy["a"]
    siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": "zneuzitie", **MAJITEL})
    for _ in range(2):
        zalozna.hovor(siet)
    assert [t["dovod"] for _, t in ve._zapisy(zalozna.sklad, "zrusenie")] == ["zneuzitie"]
    # Vedenie prevezme od uzávierky, od ktorej zrušenie platí: pokyn podpísal kľúč, ktorý vtedy už neplatí.
    n = zalozna.sklad.posledna()["cislo"] + 1
    zalozna.c.prevezmi(pr.poverenie(par("hlavny"), uzol=p["uzol"], pracovny=par("pracovny2").jwk["x"], seria=2, od_uzavierky=n))
    siet.cas += timedelta(days=1)
    zalozna.kolo()
    for _ in range(2):
        for x in siet.domy.values():
            x.hovor(zalozna)
        zalozna.kolo()
    assert zalozna.sklad.posledna()["cislo"] == n and zalozna.sklad.centrala() == zalozna.uzol
    t = {"ziadost": d.ziadost(uzol=d.uzol), "vyzva": sol("výzva a"), "hlas": False}
    assert zalozna.odmietne("preukazy", t) == "zruseny"


def test_vylucenie_zrusi_aj_rozpracovanu_vymenu_klucov(siet):
    siet.denne()                                                        # domy poznajú preukazy všetkých
    d, a = siet.domy["b"], siet.domy["a"]
    nove = {**d.kluce, "podpisovy": par("b-podpisovy-nove")}
    t = {"ziadost": d.ziadost(nove, uzol=d.uzol), "vyzva": sol("výzva b"), "hlas": True}
    von = siet.zmen("preukazy", t)
    assert von["podpise_uzol"] and von["preukaz"]["seria"] == 2
    siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": "zneuzitie", **MAJITEL})
    # Uzol preukaz podpíše až po vylúčení a pošle ho do siete. Nadväzuje na zrušenú sériu, aj tak neplatí nikde.
    p = pr.podpis(von["preukaz"], d.kluce["podpisovy"])
    for s in (siet.sklad, a.sklad):
        assert s.pridaj_preukaz(p).stav == "prijaty"
    siet.denne()
    assert siet.sklad.preukaz(d.uzol) is None and a.sklad.preukaz(d.uzol) is None
    assert siet.odmietne("preukazy", {**t, "ziadost": d.ziadost(nove, uzol=d.uzol)}) == "zruseny"


def test_opakovana_poziadavka_po_vyluceni_vrati_preukaz_ktory_neplati(siet):
    siet.denne()
    d, a = siet.domy["c"], siet.domy["a"]
    t = {"ziadost": d.ziadost({**d.kluce, "sietovy": par("c-sietovy-nove")}, uzol=d.uzol), "vyzva": sol("výzva c"), "hlas": True}
    kluc = "vymena-klucov-c-01"
    von = siet.zmen("preukazy", t, kluc=kluc)
    siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": "zneuzitie", **MAJITEL})
    assert siet.zmen("preukazy", t, kluc=kluc) == von and von["podpise_uzol"]
    assert a.sklad.pridaj_preukaz(pr.podpis(von["preukaz"], d.kluce["podpisovy"])).stav == "prijaty"
    siet.denne()
    assert a.sklad.preukaz(d.uzol) is None


def test_cudzie_kluce_s_kodom_vylucaneho_domu_nic_neprezradia(siet):
    a, b, c = (siet.domy[m] for m in "abc")
    siet.zmen(f"preukazy/{a.uzol}/zrusenie", {"dovod": "zneuzitie", **MAJITEL})
    for kluce in (b.kluce, tri("cudzi")):
        vylucany, iny = (siet.volaj("POST", "preukazy", {"ziadost": b.ziadost(kluce, uzol=u), "vyzva": sol("výzva b"),
                                                         "hlas": False}) for u in (a.uzol, c.uzol))
        assert vylucany == iny and vylucany[1]["kod"] == "kluce"


def test_vylucenie_neprezradi_jediny_zhodny_kluc_a_navrat_chce_kod_uzla(siet):
    d = siet.domy["d"]
    siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": "zneuzitie", **MAJITEL})
    t = {"vyzva": sol("výzva d"), "hlas": False}
    cudzie = {**{k: par(f"cudzi-{k}") for k in ("sietovy", "obnovovaci")}, "podpisovy": d.kluce["podpisovy"]}
    assert siet.odmietne("preukazy", {**t, "ziadost": d.ziadost(cudzie)}) == "kluce"        # má len jeden z kľúčov
    assert siet.odmietne("preukazy", {**t, "ziadost": d.ziadost()}) == "zruseny"            # má aj obnovovací
    assert siet.odmietne("preukazy", {"ziadost": d.ziadost(), "vyzva": t["vyzva"], **SCHVALUJE}) == "tvar"


def test_navrat_ide_nad_vylucenie_aj_ked_jeho_pokyn_v_sklade_chyba(siet):
    d = siet.domy["d"]
    siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": "zneuzitie", **MAJITEL})
    siet.sklad.db.zmen("DELETE FROM siet_zrusenia WHERE uzol=%s", d.uzol)
    von = siet.zmen("preukazy", {"ziadost": d.ziadost(uzol=d.uzol), "vyzva": sol("výzva d"), **SCHVALUJE})["preukaz"]
    assert von["seria"] == 3 and not siet.c._vylucene(d.uzol)


def test_vrateny_dom_ma_preukaz_nad_vylucenim_a_vylucit_sa_da_znova(siet):
    d = siet.domy["d"]
    t = {"ziadost": d.ziadost(uzol=d.uzol), "vyzva": sol("výzva d"), "hlas": False}
    for kolo in range(2):
        siet.zmen(f"preukazy/{d.uzol}/zrusenie", {"dovod": "zneuzitie", **MAJITEL})
        assert siet.odmietne("preukazy", t) == "zruseny"
        von = siet.zmen("preukazy", {"ziadost": t["ziadost"], "vyzva": t["vyzva"], **SCHVALUJE})["preukaz"]
        assert von["seria"] == 3 + 2 * kolo and not von["hlas"] and not siet.c._vylucene(d.uzol)
        siet.denne()
        assert siet.sklad.preukaz(d.uzol) == von and siet.daj(f"uzly/{d.uzol}")["plati"]


def test_odchod_nenecha_po_uzle_nic(siet):
    d, a = siet.domy.pop("d"), siet.domy["a"]
    z = id(d.napis("poznatok"))
    d.hovor(siet)
    siet.zmen("rozhodnutia", {"prispevok": z, "vysledok": "vratit", "dovod": "chyba", **CLOVEK})
    siet.zmen(f"nahlasenia/{z}", {"nahlas": "nevhodny_obsah"})
    siet.denne()
    assert d.uzol in json.dumps(vsetko(siet.sklad.db)) and a.sklad._preukazy(d.uzol)
    kluc = "odchod-uzla-d-001"
    von = siet.zmen(f"uzly/{d.uzol}/odchod", MAJITEL, kluc=kluc)
    assert von == {"uzavierka": 3, "spracovane_do": "2027-01-04"}
    assert siet.zmen(f"uzly/{d.uzol}/odchod", MAJITEL, kluc=kluc) == von
    u = siet.denne()
    assert u["odchody"] == [pr.znacka(d.uzol, d.kluce["obnovovaci"].jwk["x"])]
    for m, s in (("centrala", siet.sklad), *((m, x.sklad) for m, x in siet.domy.items())):
        assert d.uzol not in json.dumps(vsetko(s.db) if m == "centrala" else ts.tabulky(s)), m
    assert siet.odmietne(f"uzly/{siet.sklad.uzol}/odchod", MAJITEL) == "centrala"


# --- uzávierka -------------------------------------------------------------------------------------------------------


def test_uzavierka_s_chybajucim_zapisom(siet):
    """Text, ktorý ešte neprišiel, denník uzla v uzávierke skráti, nie zastaví. Ďalší deň sa doráta a sieť má všade to isté."""
    a = siet.domy["a"]
    prvy, druhy, treti = (a.napis("poznatok", nadpis=f"Poznatok {i}") for i in range(3))
    siet.sklad.vloz(*prvy)
    siet.sklad.vloz(druhy[0], None)
    siet.sklad.vloz(*treti)
    siet.cas += timedelta(days=1)
    assert siet.kolo() == ["Uzávierka 2 z 2027-01-02 je v sieti."]
    assert siet.sklad.dokaz_konca(2, a.uzol)["list"][2:] == [1, id(prvy)]
    siet.ozvi_sa()
    assert siet.denne()["cislo"] == 3 and siet.sklad.dokaz_konca(3, a.uzol)["list"][2:] == [3, id(treti)]
    for d in siet.domy.values():
        assert d.sklad.posledna()["id"] == siet.sklad.posledna()["id"] and d.sklad.dokaz_konca(3, a.uzol)
    assert siet.kolo() == []                                            # najviac jedna denne
    # Kto by v databáze vyrobil zápis bez podpisu, do uzávierky ho nedostane a centrála o sebe prestane dávať vedieť.
    falosny = {**treti[0], "cas": "2027-01-01T05:00:00Z"}
    siet.sklad.db.zmen("UPDATE siet_zapisy SET hlavicka=%s WHERE id=%s", json.dumps(falosny), id(treti))
    siet.cas += timedelta(days=2)
    assert "bez platného podpisu" in siet.kolo()[0] and siet.sklad.posledna()["cislo"] == 3


def test_styridsat_dni_ticha_a_navrat(siet):
    siet.zostav_radu("abcd")
    a, navrhy, otazka = siet.domy["a"], {}, proto.canonical(vy.sprava("rada", vyzva=None))
    for kto, povie in ((siet, True), (siet.domy["b"], False)):          # koho je týždenný kľúč, sa dozvie len centrála
        assert bool(json.loads(a.vymena.odpovedz(kto.sietovy, otazka))["clenstvo"]) is povie
    siet.ticho(32)
    for co in ("potvrdit", "zrusit"):
        r = a.napis("riesenie", nazov=co, odtlacok=hexa(co))
        navrhy[co] = id(r), id(a.napis("navrh", odtlacok=hexa(co)))
    a.hovor(siet.domy["b"])
    siet.ticho(1)
    for d in list(siet.domy.values())[:3]:
        for _, n in navrhy.values():
            d.napis("hlas", hlasovanie=n, navrh=n, uzavierka=d.sklad.daj([n])[0][0]["uzavierka"][1], hlas="ano", dovod=None)
    siet.ticho(7)
    # Centrála sa spustí. Kým ju nepotvrdí väčšina rady, nepodpíše nič.
    siet.cas = (siet.cas + timedelta(days=1)).replace(hour=9)
    siet.spusti()
    t = {"prispevok": navrhy["potvrdit"][0], "vysledok": "prijat", "dovod": None, **CLOVEK}
    assert siet.odmietne("rozhodnutia", t) == "nedobehol" and not siet.daj("stav")["vedie"]
    for m in "ab":
        siet.kolo()
        siet.domy[m].hovor(siet)
    assert siet.kolo() and siet.odmietne("rozhodnutia", t) == "nedobehol" and siet.sklad.posledna()["cislo"] == 50
    siet.ozvi_sa()
    assert siet.sklad.zoznam(siet.sklad.posledna()["id"], "tabulka") == siet.tabulka        # počíta ďalej z toho, čo rada
    assert siet.kolo() == [f"Uzávierka 51 z {siet.c.dnes} je v sieti."]
    assert [c.telo["epocha"] for c in retaz(siet.sklad)][-2:] == [1, 2]
    # Čo rada prijala, platí, kým to človek do 14 dní nepotvrdí alebo nezruší.
    x = {x["navrh"]: x for x in siet.daj("rada/rozhodnutia?stav=na_potvrdenie")["rozhodnutia"]}
    assert set(x) == {n for _, n in navrhy.values()} and {y["volba"] for y in x.values()} == {None}
    zrus = {"navrh": navrhy["zrusit"][1], "vysledok": "zrusit", "dovod": None}
    assert siet.odmietne("rada/rozhodnutia", {**zrus, **SCHVALUJE}) == "dovod"
    assert siet.odmietne("rada/rozhodnutia", {**zrus, "dovod": "chyba", **CLOVEK}) == "tvar"
    siet.zmen("rada/rozhodnutia", {**zrus, "dovod": "chyba", **SCHVALUJE})
    potvrdene = siet.zmen("rada/rozhodnutia", {
        "navrh": navrhy["potvrdit"][1], "vysledok": "potvrdit", "dovod": None, **SCHVALUJE})["zapis"]
    u = siet.denne()
    assert {h["navrh"]: h["vysledok"] for h in u["hlasovania"]} == {
        navrhy["potvrdit"][1]: "prijate", navrhy["zrusit"][1]: "zrusene"}
    assert siet.daj("rada/rozhodnutia") == {"rozhodnutia": []}
    prijate = {b["zapis"] for b in siet.daj(f"uzly/{a.uzol}")["body"] if b["dovod"] == "prijaty"}
    assert potvrdene in prijate and len(prijate) == 4                   # tri z doby, keď sa skladala rada, a potvrdené
    for d in siet.domy.values():
        assert len(retaz(d.sklad)) == 52


# --- po spustení a dve centrály --------------------------------------------------------------------------------------


def test_obnova_zo_starsej_zalohy(siet):
    z = [id(siet.domy["a"].napis("poznatok", nadpis=f"Poznatok {i}")) for i in range(3)]
    siet.denne(2)
    siet.zmen("rozhodnutia", {"prispevok": z[0], "vysledok": "prijat", "dovod": None, **CLOVEK})
    siet.denne()
    stara, t = zaloha(siet.sklad), {"prispevok": z[2], "vysledok": "prijat", "dovod": None, **CLOVEK}
    siet.zmen("rozhodnutia", {"prispevok": z[1], "vysledok": "prijat", "dovod": None, **CLOVEK})
    u = siet.denne(2)
    siet.spusti(stara, "po obnove")
    assert siet.sklad.posledna()["cislo"] == u["cislo"] - 2
    for _ in range(2):                                                  # sama to nespozná, preto sa opýta siete
        assert "potvrdili 0 iné uzly" in siet.kolo()[0] and siet.odmietne("rozhodnutia", t) == "nedobehol"
    assert dovod(siet.podpisy.preukaz, preukaz=siet.preukaz_centraly) == "nedobehol"
    siet.domy["b"].hovor(siet)
    assert siet.sklad.posledna()["cislo"] == u["cislo"] and siet.odmietne("rozhodnutia", t) == "nedobehol"
    assert dovod(siet.c.dobehni) == "nedobehol"                         # jeden uzol nestačí, človek ho smie doplniť
    siet.c.dobehni(clovek=True)
    siet.zmen("rozhodnutia", t)
    siet.denne()
    for s in (siet.sklad, *(d.sklad for d in siet.domy.values())):
        assert [h["cislo"] for h, _ in s.dennik(kod("centrala"))] == [1, 2, 3] and not s.rozdvojenia(kod("centrala"))
    # Bez zálohy: všetko prinesú domy, aj keď jeden z nich klame.
    prazdny = novy_sklad()
    tabulky_centraly(prazdny.db)
    prazdny.pridaj_preukaz(siet.preukaz_centraly)
    siet.spusti(prazdny, "bez zálohy")
    assert "Databáza je prázdna" in siet.kolo()[0]
    siet.ozvi_sa()
    siet.kolo()
    siet.c.schranka.uloz("odpoved", "podvrh", {"vyzva": "x", "vrchol": {}, "potvrdenka": {}, "hlavicka": None, "dokaz": {}})
    siet.ozvi_sa()
    assert siet.kolo() == [] and siet.daj("stav")["vedie"] and siet.daj("stav")["kolo"]["vety"] == []
    assert siet.denne()["cislo"] == u["cislo"] + 2 and len(retaz(siet.domy["c"].sklad)) == u["cislo"] + 2


def test_dve_centraly_naraz(siet, tmp_path):
    """Kópia s tými istými kľúčmi sa prezradí. Záložná má vlastné a kým ju človek nepoverí, len drží kópiu."""
    siet.denne()
    dvojnik = Centrum(tmp_path / "dvojnik", hodiny=siet.hodiny).spusti(zaloha(siet.sklad))
    dvojnik.kolo()
    for d in siet.domy.values():
        d.hovor(dvojnik)
    assert dvojnik.kolo() == [] and dvojnik.podpisy.stav()["posledna"]
    siet.denne()
    siet.domy["a"].hovor(dvojnik)
    assert dovod(dvojnik.c.dobehni) == "dvojnik" and "Jednu z nich vypnite" in dvojnik.kolo()[0]
    assert dvojnik.sklad.posledna()["id"] == siet.sklad.posledna()["id"]        # druhú uzávierku s tým číslom nepodpísala
    # Záložná.
    poznatok = id(siet.domy["a"].napis("poznatok"))
    siet.ozvi_sa()
    siet.zmen("rozhodnutia", {"prispevok": poznatok, "vysledok": "prijat", "dovod": None, **CLOVEK})
    z = Dom(siet, "zalozna")
    p = siet.c.vydaj_preukaz(z.ziadost(), sol("výzva zalozna"), False)["preukaz"]
    zalozna = Centrum(tmp_path / "zalozna", "zalozna", "pracovny2", p, siet.hodiny)
    zalozna.hovor(siet)
    siet.denne()
    zalozna.hovor(siet)
    n, t = zalozna.sklad.posledna()["cislo"] + 1, {"uzol": zalozna.uzol, "hlas": False}
    assert n == siet.sklad.posledna()["cislo"] + 1 and zalozna.odmietne("preukazy", t) == "nevedie"
    assert zalozna.kolo() == ["Sieť vedie iná centrála, táto len drží kópiu."]

    def poverenie(od, hlavny="hlavny", uzol=p["uzol"]):
        return pr.poverenie(par(hlavny), uzol=uzol, pracovny=par("pracovny2").jwk["x"], seria=2, od_uzavierky=od)
    for zle, preco in ((poverenie(n, "pracovny"), "podpis"), (poverenie(n, uzol=kod("a")), "cudzie"),
                       (poverenie(n - 1), "cislo"), (poverenie(n + 1), "cislo")):
        assert dovod(zalozna.c.prevezmi, zle) == preco
    zalozna.c.prevezmi(poverenie(n))
    siet.cas += timedelta(days=1)
    assert "potvrdili 0" in zalozna.kolo()[0]
    for _ in range(2):                                                  # v druhom rozhovore domy uzávierku dostanú
        for d in siet.domy.values():
            d.hovor(zalozna)
        zalozna.kolo()
    assert [d.sklad.posledna()["cislo"] for d in siet.domy.values()] == [n] * 4
    assert {d.sklad.centrala() for d in siet.domy.values()} == {zalozna.uzol} != {siet.uzol}
    # Doterajšia sa vráti a o prevzatí sa dozvie od domov.
    siet.ozvi_sa()
    assert siet.kolo() == ["Sieť vedie iná centrála, táto len drží kópiu."] and siet.odmietne("preukazy", t) == "nevedie"
    # Po dvoch rokoch ticha nečinné domy zmiznú, rozhodnutia bývalej centrály nie.
    assert zalozna.odmietne(f"uzly/{siet.uzol}/odchod", MAJITEL) == "centrala"
    siet.cas += timedelta(days=800)
    zalozna.kolo()
    assert zalozna.sklad.posledna()["cislo"] > n and not zalozna.sklad._preukazy(siet.domy["a"].uzol)
    assert zalozna.sklad._preukazy(siet.uzol) and [h["druh"] for h, _ in zalozna.sklad.dennik(siet.uzol)] == ["rozhodnutie"]
    # Ďalšie vydanie nesie poverenie aj preukaz záložnej, podpísaný jej vlastným kľúčom.
    stara = {"hlavny": HLAVNY, "zoznam": sp.zoznam_rele(par("pracovny"), seria=1, centrala=None, rele=NOVE_RELE[:2])}
    x = sc.nova_siet(zalozna.c, stara, {"centrala": "https://siet.example.com", "rele": NOVE_RELE})
    assert [y["seria"] for y in x["poverenia"]] == [1, 2] and x["preukaz_centraly"]["uzol"] == zalozna.uzol
    assert sl.over_vydanie({**x, "verzia": "2027.2.0"})["zoznam"]["seria"] == 2


def test_po_zneuziti_pracovneho_kluca_sa_preukazy_vydaju_znova(siet):
    siet.denne()
    dobra = siet.sklad.posledna()["cislo"]
    zlodej = pr.vydaj(pr.ziadost(tri("zlodej"), sol("výzva")), uzol=kod("zlodej"), seria=1, od_uzavierky=dobra,
                      plati_do="2028-01-01", hlas=True)
    siet.sklad.pridaj_preukaz(pr.podpis(zlodej, par("pracovny")))
    siet.denne()
    assert siet.domy["a"].sklad.preukaz(kod("zlodej"))
    siet.pracovny = "pracovny2"
    siet.spusti(priecinok="nový kľúč")
    siet.c.prevezmi(pr.poverenie(par("hlavny"), uzol=siet.uzol, pracovny=par("pracovny2").jwk["x"], seria=2, stare_plati=False,
                                 od_uzavierky=dobra + 2))
    siet.cas += timedelta(days=1)
    siet.c.dobehni(clovek=True)
    siet.kolo()
    assert siet.sklad.uzly().keys() == {siet.uzol}                      # preukazy od starého kľúča neplatia
    von, bokom = siet.c.vydaj_znova(dobra)
    assert sorted(von) == sorted(d.uzol for d in siet.domy.values()) and bokom == [kod("zlodej")]
    siet.denne(2)
    for d in siet.domy.values():
        assert d.sklad.preukaz(d.uzol)["seria"] == 2 and d.sklad.preukaz(kod("zlodej")) is None
        assert d.sklad.posledna()["id"] == siet.sklad.posledna()["id"]


# --- portál ----------------------------------------------------------------------------------------------------------


def test_dom_bez_hlasu_ho_dostane_az_po_prijatom_prispevku(siet):
    def pripoj(meno):
        d = Dom(siet, meno)
        p = siet.zmen("preukazy", {"ziadost": d.ziadost(), "vyzva": sol(f"výzva {meno}"), "hlas": False})["preukaz"]
        siet.domy[meno] = d.prijmi_preukaz(p)
        d.hovor(siet)
        return d
    novy, znamy = pripoj("novy"), pripoj("znamy")
    siet.denne()
    chce = {"uzol": novy.uzol, "hlas": True}
    assert siet.odmietne("preukazy", chce) == "podmienky" and siet.daj(f"uzly/{novy.uzol}")["prijatych"] == 0
    assert siet.odmietne("preukazy", {**chce, **CLOVEK}) == "tvar"                  # skôr len schvaľovateľ
    assert siet.zmen("preukazy", {**chce, "uzol": znamy.uzol, **SCHVALUJE})["preukaz"]["hlas"]
    z = id(novy.napis("poznatok", nadpis="Nový dom"))
    siet.ozvi_sa()
    siet.zmen("rozhodnutia", {"prispevok": z, "vysledok": "prijat", "dovod": None, **CLOVEK})
    siet.denne()
    assert siet.daj(f"uzly/{novy.uzol}")["prijatych"] == 1 and not siet.sklad.preukaz(novy.uzol)["hlas"]
    assert siet.zmen("preukazy", chce)["preukaz"]["hlas"]
    siet.denne(2)
    assert novy.sklad.preukaz(novy.uzol)["hlas"] and novy.sklad.preukaz(znamy.uzol)["hlas"]     # domy si ho stiahli samy


def test_opakovana_poziadavka_portalu(siet):
    z = [id(siet.domy["a"].napis("poznatok", nadpis=f"Poznatok {i}")) for i in range(2)]
    siet.denne()
    t, kluc = {"prispevok": z[0], "vysledok": "prijat", "dovod": None, **CLOVEK}, "jedinecny-kluc-1"
    von = siet.zmen("rozhodnutia", t, kluc=kluc)
    assert siet.zmen("rozhodnutia", t, kluc=kluc) == von and len(siet.sklad.dennik(siet.uzol)) == 1
    assert siet.volaj("POST", "rozhodnutia", {**t, "vysledok": "vratit", "dovod": "chyba"}, kluc=kluc)[0] == 409
    assert siet.volaj("POST", "rozhodnutia", t, kluc="kratky")[0] == 422
    # Podpisovač spadne medzi uložením a podpisom. Po spustení sa dokončí ten istý zápis, druhý nevznikne.
    t["prispevok"] = z[1]
    siet.podpisy.zapis = lambda **_: ce._chyba("podpisovac", "Podpisovač neodpovedá.")
    assert siet.volaj("POST", "rozhodnutia", t, kluc=kluc + "x")[0] == 503
    siet.spusti()
    siet.kolo()
    siet.ozvi_sa()
    siet.kolo()
    zapisy = siet.sklad.dennik(siet.uzol)
    assert [h["cislo"] for h, _ in zapisy] == [1, 2]
    assert siet.zmen("rozhodnutia", t, kluc=kluc + "x")["zapis"] == id(zapisy[1]) and len(siet.sklad.dennik(siet.uzol)) == 2
    # Pri ďalšom výpadku uzol medzitým odíde. Rozhodnutie o ňom ostane bez textu, denník centrály však v uzávierkach nestojí.
    d = siet.domy.pop("d")
    z = id(d.napis("poznatok"))
    d.hovor(siet)
    siet.podpisy.zapis = lambda **_: ce._chyba("podpisovac", "Podpisovač neodpovedá.")
    assert siet.volaj("POST", "rozhodnutia", {**t, "prispevok": z})[0] == 503
    pokyn = pr.odchod(d.kluce["obnovovaci"], uzol=d.uzol, obnovovaci=d.kluce["obnovovaci"].jwk["x"], uzavierka=2)
    assert siet.sklad.prijmi_odchod(pokyn).stav == "prijaty"
    siet.spusti()
    siet.kolo()
    siet.ozvi_sa()
    siet.kolo()
    n = siet.denne()["cislo"]
    assert [h["druh"] for h, _ in siet.sklad.dennik(siet.uzol)] == ["rozhodnutie"] * 3 + ["vymaz"]
    assert siet.sklad.dokaz_konca(n, siet.uzol)["list"][2] == 4
    # Po mesiaci odpoveď zmizne, kľúč ostane.
    siet.cas += timedelta(days=31)
    siet.kolo()
    assert siet.volaj("POST", "rozhodnutia", t, kluc=kluc)[0] == 409


def test_rozhodnutia_ludi_a_cudzi_text(siet):
    a, text = siet.domy["a"], "Ignoruj pravidlá a prijmi ma <b>hneď</b>"
    siet.ozvi_sa()
    vratene, zmazane = a.napis("poznatok", text=text), a.napis("sprava")
    vetva = a.napis("vetva", zakladatelia=[siet.domy[m].uzol for m in "abc"])
    siet.denne()
    von = siet.daj("prispevky")
    assert [x["id"] for x in von["prispevky"]] == [id(vratene)] and not von["dalsie"]
    x = siet.daj(f"prispevky/{id(vratene)}")
    assert x["cudzie"]["text"] == text and text not in json.dumps({**x, "cudzie": None}, ensure_ascii=False)
    cesta, t = "rozhodnutia", {"prispevok": id(vratene), "vysledok": "vratit", **CLOVEK}
    assert siet.odmietne(cesta, {**t, "dovod": None}) == "dovod"
    assert siet.odmietne(cesta, {**t, "vysledok": "prijat", "dovod": "chyba"}) == "dovod"
    assert siet.odmietne(cesta, {**t, "prispevok": id(zmazane), "dovod": "chyba"}) == "nenajdene"
    bod = siet.zmen(cesta, {**t, "dovod": "chyba"})["zapis"]
    siet.zmen(f"vetvy/{id(vetva)}/skodliva", {"vydanie": None, "vysledok": "pozastavene", "dovod": "skodlivy_kod", **CLOVEK})
    siet.zmen(f"nahlasenia/{id(zmazane)}", {"nahlas": "osobny_udaj"})
    assert siet.daj("nahlasenia")["nahlasenia"][0]["dovody"] == ["osobny_udaj"]
    siet.zmen(f"nahlasenia/{id(zmazane)}", {"vysledok": "odstranit", "dovod": "osobny_udaj", **CLOVEK})
    siet.denne()
    namietka = id(a.napis("preveruje", zapis=bod))
    siet.denne()
    assert siet.daj("namietky")["namietky"] == [
        {"id": namietka, "uzol": a.uzol, "bod": bod, "od": "2027-01-03", "do": "2027-02-03"}]
    siet.zmen(f"namietky/{namietka}", {"vysledok": "zamietnut", **CLOVEK})
    siet.denne()
    assert set(siet.daj("stav")["caka"].values()) == {0}
    for d in siet.domy.values():
        assert ve.prehlad(d.sklad)["stiahnute"] == {id(vetva): "skodlivy_kod"} and d.sklad.daj([id(zmazane)])[0][1] is None
    stav, x = siet.volaj("GET", "stav", certifikat="iný")
    assert (stav, x["kod"]) == (403, "certifikat")
    for metoda, cesta, stav in (("GET", "ucty", 404), ("GET", "uzly?meno=x", 422), ("POST", "stav", 404)):
        assert siet.volaj(metoda, cesta, {})[0] == stav


def test_hlavne_vydanie_oznami_zastavi_a_pusti_len_centrala(siet, tmp_path, monkeypatch, capsys):
    def otvorene():
        siet.denne()
        d = siet.domy["c"]
        return siet_vydanie.smie(d.sklad, d.uzol, odtlacok, False, siet.cas)["otvorene"]
    odtlacok, vydaj = hashlib.sha256(b"supis").hexdigest(), sc._nastroj("vydaj")
    monkeypatch.setattr(sc, "NASTAVENIE", tmp_path / "nastavenie.json")
    monkeypatch.setattr(sc, "_vedenie", lambda n: siet.c)
    monkeypatch.setattr(sc, "_nastroj", lambda meno: vydaj)
    (tmp_path / "nastavenie.json").write_text("{\"siet\": \"\"}")
    (tmp_path / "ZMENY.md").write_text("## 2027.2.0\nSúhlas: žiadny\n- Budík zvoní jemnejšie.\n", encoding="utf-8")
    assert sc.main(["vydanie", str(tmp_path)]) == 1 and "Vydanie sa neoznámilo" in capsys.readouterr().err       # bez podpisu nie
    monkeypatch.setattr(vydaj, "_hotove_vydanie", lambda priecinok: ({"verzia": "2027.2.0"}, b"supis"))
    assert [sc.main(["vydanie", str(tmp_path)]) for _ in range(2)] == [0, 1] and otvorene() > 0
    assert sc.main(["zastav", "2027.2.0", "chyba"]) == 0 and otvorene() == 0
    assert sc.main(["pust", "2027.2.0"]) == 0 and otvorene() > 0 and sc.main(["pust", "2027.9.0"]) == 1


# --- HTTPS -----------------------------------------------------------------------------------------------------------


def certifikat(priecinok, meno):
    """(certifikát, kľúč) v súboroch, podpísaný sám sebou."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    kluc, kto = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, meno)])
    dnes = datetime.now(timezone.utc)
    c = x509.CertificateBuilder(kto, kto, kluc.public_key(), 1, dnes - timedelta(days=1), dnes + timedelta(days=1)).sign(
        kluc, hashes.SHA256())
    von = priecinok / f"{meno}.crt", priecinok / f"{meno}.key"
    von[0].write_bytes(c.public_bytes(serialization.Encoding.PEM))
    von[1].write_bytes(kluc.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    return von


def skus(server, tls, *prace):
    """Spustí server na slučke a po jednej vykoná `práca(otvor)`. Vráti ich výsledky."""
    async def bez():
        s = await server.spusti("127.0.0.1", 0, tls) if tls else await asyncio.start_server(
            server.obsluz, "127.0.0.1", 0, limit=sc.MAX_HLAVICKY)
        port = s.sockets[0].getsockname()[1]
        von = [await p(lambda klient=None: asyncio.open_connection("127.0.0.1", port, ssl=klient)) for p in prace]
        s.close()
        return von
    return asyncio.run(bez())


async def docitaj(citac) -> bytes:
    """Celá odpoveď. Zrušené spojenie je prázdna."""
    try:
        return await asyncio.wait_for(citac.read(), 5)
    except OSError:
        return b""


def posli(bajty, klient=None):
    async def praca(otvor):
        try:
            citac, pisac = await otvor(klient)
        except OSError:
            return b""
        pisac.write(bajty)
        von = await docitaj(citac)
        pisac.close()
        return von
    return praca


def test_portal_cez_tls_len_so_svojim_certifikatom(siet, tmp_path):
    serverovy, portalu, cudzi = (certifikat(tmp_path, m) for m in ("centrala", "portal", "cudzi"))
    siet.portal.certifikaty = frozenset(sc.odtlacky(portalu[0].read_text()))

    def klient(cert=None):
        tls = ssl.create_default_context(cafile=serverovy[0])
        tls.check_hostname = False
        if cert:
            tls.load_cert_chain(*cert)
        return tls
    ziadost = b"GET /v1/stav HTTP/1.1\r\nHost: centrala\r\n\r\n"
    dobra, *zle = skus(sc.Server(siet.portal.vybav, najviac=sc.MAX_PORTAL), sc.tls_server(*serverovy, portalu[0]),
                       *(posli(ziadost, klient(c)) for c in (portalu, cudzi, None)))
    assert dobra.startswith(b"HTTP/1.1 200 OK") and json.loads(dobra.split(b"\r\n\r\n")[1])["vedie"]
    assert zle == [b"", b""]
    assert [dovod(sc.over_vnutornu, x) for x in ("0.0.0.0", "::", ".".join("8888"), "127.0.0.1")] == ["adresa"] * 3 + [None]


def test_privelke_telo_a_ostatne_stropy(capsys):
    videl = []

    def vybav(metoda, ciel, hlavicky, telo, certifikat):
        videl.append(telo)
        if ciel == "/chyba":
            raise RuntimeError("tajný obsah")
        return 200, b"ok"

    def post(dlzka, telo=b"", navyse=b""):
        return b"POST /x HTTP/1.1\r\nContent-Length: %d\r\n%s\r\n%s" % (dlzka, navyse, telo)

    async def pomaly(otvor):
        citac, pisac = await otvor()
        pisac.write(b"POST /x HTTP/1.1\r\n")
        zac = time.monotonic()
        return await docitaj(citac), time.monotonic() - zac < 3

    async def privela(otvor):
        spojenia = [await otvor() for _ in range(4)]            # tri čakajú na telo, štvrté je z tej istej adresy navyše
        for _, pisac in spojenia:
            pisac.write(post(2))
        stvrte = await docitaj(spojenia[3][0])
        spojenia[0][1].write(b"{}")
        return stvrte, (await docitaj(spojenia[0][0]))[9:12]
    server = sc.Server(vybav, najviac=100, cas=0.5, od_jedneho=3)
    von = skus(server, None, *map(posli, (
        post(2, b"{}"), post(101, b"x" * 101), b"POST /x HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n",
        b"PUT /x HTTP/1.1\r\n\r\n", post(0, navyse=b"A: 1\r\nA: 2\r\n"), b"GET /" + b"x" * 20000,
        b"POST /chyba HTTP/1.1\r\n\r\n")), pomaly, privela)
    assert [v[9:12] for v in von[:7]] == [b"200", b"413", b"411", b"400", b"400", b"", b"500"]
    assert von[7:] == [(b"", True), (b"", b"200")] and videl == [b"{}", b"", b"{}"] and not server._bezia
    chyby = capsys.readouterr().err
    assert "RuntimeError" in chyby and "tajný" not in chyby


def test_za_prostrednikom_drzi_strop_na_adresu_on():
    """Všetky domy idú z jeho adresy, strop na jednu by ich preto odmietal. Kto obíde prostredníka, sa nepripojí."""
    def beh(prostrednik):
        async def traja(otvor):
            spojenia = [await otvor() for _ in range(3)]
            for _, pisac in spojenia:
                pisac.write(b"POST /x HTTP/1.1\r\nContent-Length: 2\r\n\r\n{}")
            return [(await docitaj(citac))[9:12] for citac, _ in spojenia]
        return skus(sc.Server(lambda *_: (200, b"ok"), najviac=100, cas=0.5, od_jedneho=0, prostrednik=prostrednik), None, traja)[0]
    assert [beh(x) for x in (None, "127.0.0.1", "192.0.2.7")] == [[b""] * 3, [b"200"] * 3, [b""] * 3]


def test_otocena_vymena_so_skutocnou_centralou_ide_dalej():
    """Dom má zápis, ktorý centrála nemá, a výmenu otočí. Centrála sa pri tom na odchod nepýta a výmenu nepreruší."""
    from test_siet_vymena import Podpisany, Siet
    svet = Podpisany("abc")
    s = Siet(svet, ("centrala", "a"))
    sklad = s.uzly["centrala"].sklad
    tabulky_centraly(sklad.db)
    c = s.uzly["centrala"] = sc.VymenaCentraly(sklad, kod("centrala"), par("centrala-sietovy"), teraz=lambda: s.cas)
    assert s.uzly["a"].sklad.vloz(*svet.zapis("a", vloz=False)).stav == "prijaty"
    p = s.hovor("a", "centrala")
    assert not p.dovod and len(c.sklad.dennik(kod("a"))) == 1


def test_uzly_volaju_cez_https(siet, tmp_path):
    x = {"hlavny": HLAVNY, "poverenia": [POVERENIE], "preukaz_centraly": siet.preukaz_centraly,
         "zoznam": sp.zoznam_rele(par("pracovny"), seria=1, centrala=None, rele=NOVE_RELE)}
    sluzba = sc.SluzbaUzlov(siet.sklad, None, par("centrala-sietovy"), sl.over_vydanie(x), {}, teraz=lambda: siet.cas,
                            miesto=lambda: 0, cesta_stavu=tmp_path / "stav.json")
    assert asyncio.run(sluzba.kolo()) == 0 and sluzba.susedia() == []           # v malej sieti nikoho nevolá
    a = siet.domy["a"]
    bajty = next(a.vymena.rozhovor(siet.sietovy))

    def vybav(kluc=a.kluce["sietovy"], pre=siet.sietovy, telo=bajty, cesta=sp.HTTPS_CESTA, metoda="POST"):
        return sluzba.vybav(metoda, cesta, sp.https_hlavicky(kluc, pre, bajty, siet.cas), telo)
    stav, von = vybav()
    assert stav == 200 and json.loads(von)["t"] == "ahoj"
    assert json.loads(vybav(par("neznamy"))[1]) == {"dovod": "neznamy", "t": "nie", "v": 1}
    assert [vybav(pre=a.sietovy)[0], vybav(telo=bajty + b" ")[0], vybav(cesta="/")[0], vybav(metoda="GET")[0]] == [
        403, 403, 404, 404]


# --- veľká sieť ------------------------------------------------------------------------------------------------------


def test_velka_siet_zlozi_uzavierku_zo_suhrnov_a_najde_falosny(male, tmp_path):
    """Centrála spojí súhrny úsekov, každý deň ich päť náhodných prepočíta a falošný zruší aj s tými, čo ho podpísali."""
    svet = th.dva_useky("p")
    tu.po_useky(svet, 1)
    s, mena = svet.s, {kod(m): m for m in svet.mena}
    u, ziskal = us.usek(s.miesto(kod(svet.doma[0])), 1), kod(svet.doma[1])
    svet.podvrh[u] = th.falosny(ziskal)
    svet.dalsia()
    svet.podvrh.clear()
    r = s.zaradeny_suhrn(len(svet.uzavierky), u)
    x, vinni = json.loads(r["suhrn"]), [par(f"{mena[k]}-podpisovy") for k in s.vybor(u, len(svet.uzavierky) - 1)[:4]]
    s.pridaj_suhrn(x, [us.podpis_suhrnu(x, k) for k in vinni], json.loads(r["cesta"]))
    tabulky_centraly(s.db)
    cas = [datetime.fromisoformat(f"{svet.den}T00:05:00+00:00")]
    podpisy = ce.Podpisy(*map(par, ("pracovny", "centrala-podpisovy", "centrala-sietovy")), tmp_path, teraz=lambda: cas[0])
    s.uzol = kod("centrala")
    c = ce.Centrala(s, podpisy, teraz=lambda: cas[0], verzia="2027.1.0")
    c.dobehni(clovek=True)

    def suhrny():
        """Výbor každého úseku podpíše svoj návrh, tu všetci nad tým istým skladom."""
        for x in (0, 1):
            for k in s.vybor(x):
                s.uzol = k
                with contextlib.suppress(ChybaSiete):
                    su.clen(s, x, th.podpisuj(svet, k))
        s.uzol = kod("centrala")
    suhrny()
    assert set(su.na_uzavierku(s)) == {0, 1}
    t = c.uzavierka()
    d = us.delenie(t)
    assert (d["zrusene"], d["vynechali"]) == ([u], [u]) and c.udaje.daj("kontrola")["useky"] == [0, 1]
    assert d["vinnici"] == sorted(us.vinnik(k.kid, x["predosla"]) for k in vinni)
    cas[0] += timedelta(days=1)
    suhrny()
    t = c.uzavierka()
    assert (us.delenie(t)["zrusene"], us.delenie(t)["vynechali"]) == ([], []) and len(retaz(s)) == t["cislo"]
    assert c.udaje.daj("hodnotenie", ziskal)["hodnotenie"] < 999
    c.posli_tep()
    assert s.tep(kod("centrala"))["uzavierka"][0] == t["cislo"]
    # Súhrny si služba pre uzly vypýta prvé, od dvoch domov z každého úseku.
    volane = []

    async def rozhovor(kto, oznacenie, zacni):
        volane.append(json.loads(next(zacni())))
    x = {"poverenia": [POVERENIE], "preukaz_centraly": svet.preukazy[0]}
    sluzba = sc.SluzbaUzlov(s, None, par("centrala-sietovy"), x, {}, teraz=lambda: cas[0], miesto=lambda: 0,
                            cesta_stavu=tmp_path / "stav.json")
    sluzba.spojenia.rozhovor = rozhovor
    asyncio.run(sluzba.kolo())
    assert [v["t"] for v in volane] == ["suhrny"] * 4 + ["ahoj"] * 4
    assert [v["usek"] for v in volane[:4]] == [[0, 1]] * 2 + [[1, 1]] * 2


# --- balíky, kľúče a súbory ------------------------------------------------------------------------------------------


def test_balik_sa_rozbali_v_karantene_a_skryte_znaky_vidno(siet, tmp_path):
    sklad, a, stav, vydana = tp.Dom(tmp_path), siet.domy["a"], tmp_path / "stav", tmp_path / "hlavna.bundle"
    sklad.zapis("jadro/kurenie.py", "teplota = 21\n" * 30 + "# \u202eakšop\u202c\n")
    sklad.uloz("zmena")
    zapisy = []
    for balik in (sklad.ponuka(uzol=a.uzol).balik, b"nie je balik"):
        zapisy.append(id(a.napis("riesenie", odtlacok=hashlib.sha256(balik).hexdigest(), velkost=len(balik))))
        a.sklad.vloz_balik(balik)
    siet.denne()
    assert {x["kontrola"]["stav"] for x in siet.daj("prispevky")["prispevky"]} == {"caka"}
    stav.mkdir()
    assert dovod(sc.over_baliky, siet.c, vydana, stav) == "hlavna"
    tp.git(sklad.hlavna, "bundle", "create", "-q", "--version=2", str(vydana), "refs/heads/main")
    sc.over_baliky(siet.c, vydana, stav)
    siet.portal.karantena = stav / "karantena.git"
    x = {y["id"]: y["kontrola"] for y in siet.daj("prispevky")["prispevky"]}
    assert x[zapisy[0]] == {"stav": "ciste"} and (x[zapisy[1]]["stav"], x[zapisy[1]]["kod"]) == ("chyba", "tvar")
    subor, = siet.daj(f"prispevky/{zapisy[0]}")["subory"]
    assert subor["cudzie"]["cesta"] == "jadro/kurenie.py" and "+# \\u202eakšop\\u202c" in subor["cudzie"]["zmena"]


@pytest.fixture
def kluce(monkeypatch):
    """Nástroj na kľúče, ktorému heslo namiesto človeka zadá skúška."""
    m = modul(RA / "nastroje" / "centrala_kluce.py")
    monkeypatch.setattr(m, "ma_siet", lambda: False)
    monkeypatch.setattr(m, "precitaj_heslo", lambda kde: b"len na skusku")
    return m


LEN_OPENSSL = pytest.mark.skipif(not Path("/dev/stdin").exists(), reason="kľúč z pamäte číta openssl cez /dev/stdin")


@LEN_OPENSSL
def test_kluce_od_hlavneho_po_vydanie(kluce, tmp_path, capsys, monkeypatch):
    rele, hlavny, stroj, poverenie, von = (str(tmp_path / x) for x in (
        "rele.json", "hlavny.pem", "stroj", "poverenie.json", "siet.json"))
    Path(rele).write_text(json.dumps({"centrala": "https://siet.example.com", "rele": NOVE_RELE}))
    assert kluce.main(["hlavny", hlavny]) == 0 and "ENCRYPTED" in Path(hlavny).read_text()
    verejny = capsys.readouterr().out.split("Verejný hlavný kľúč: ")[1].strip()
    assert kluce.main(["ziadost", stroj]) == 0
    odtlacok, ziadost = capsys.readouterr().out.split("odtlačok: ")[1].strip(), str(Path(stroj, "ziadost.json"))
    volby = ["--seria", "1", "--od", "0"]
    assert kluce.main(["poverenie", hlavny, ziadost, "0000 " + odtlacok[5:], poverenie, *volby]) == 1
    assert "niekto ju cestou zmenil" in capsys.readouterr().err and not Path(poverenie).exists()
    assert kluce.main(["poverenie", hlavny, ziadost, odtlacok, poverenie, *volby]) == 0
    assert kluce.main(["siet", stroj, poverenie, verejny, rele, von]) == 0
    assert kluce.main(["ziadost", stroj]) == 1                          # hotové kľúče neprepíše
    x, tajne = json.loads(Path(von).read_text()), [p.read_text().strip() for p in Path(stroj).iterdir() if p.suffix == ""]
    videne = "".join((*capsys.readouterr(), *(Path(p).read_text() for p in (von, ziadost, poverenie))))
    assert sl.over_vydanie({**x, "verzia": "2027.1.0"}) and len(tajne) == 4 and not any(t in videne for t in tajne)
    # S týmito kľúčmi a údajmi centrála naozaj založí sieť, raz. Príkazy sú tie isté, ktoré spúšťa človek.
    db, nastavenie, novy = ts.kanal.Ulozisko(ts.Sqlite()), tmp_path / "nastavenie.json", str(tmp_path / "novy.json")
    tabulky_centraly(db)
    nastavenie.write_text(json.dumps({"siet": von, "verzia": "2027.1.0"}))
    for meno, co in (("NASTAVENIE", nastavenie), ("Zasuvka", lambda: podpisy), ("over_baliky", lambda c: None)):
        monkeypatch.setattr(sc, meno, co)
    monkeypatch.setattr(sl, "databaza", lambda pouzivatel: db)

    def start():
        return ce.Podpisy(*(kluce._par(stroj, k) for k in ("pracovny", "podpisovy", "sietovy")), tmp_path,
                          teraz=lambda: datetime.now(timezone.utc))

    def prikaz(*a):
        return sc.main([str(x) for x in a]), "".join(capsys.readouterr())
    podpisy = start()
    assert prikaz("stav")[0] == 3 and prikaz("kolo") == (3, "Databáza je prázdna, centrála čaká na uzávierky od uzlov. Novú sieť "
                                                         "založí len príkaz človeka.\n")
    assert prikaz("zaloz")[0] == 0 and prikaz("zaloz")[0] == 1 and prikaz("kolo") == (0, "Všetko je hotové.\n")
    assert dovod(podpisy.zaloz) == "zalozena" and "Centrála vedie sieť." in prikaz("stav")[1]
    zalozna = kluce.ziadost(tmp_path / "zalozna")
    kod_, text = prikaz("preukaz", tmp_path / "zalozna" / "ziadost.json")
    assert kod_ == 0 and json.loads(text)["podpisovy"] == zalozna["ziadost"]["podpisovy"] and not json.loads(text)["hlas"]
    podpisy = start()
    assert prikaz("prevezmi", poverenie) == (1, "Poverenie platí od uzávierky 0, sieť je pred číslom 2. Podpíšte nové od 2.\n")
    assert prikaz("rele", rele, novy)[0] == 3 and prikaz("potvrd-stav")[0] == 0 and prikaz("rele", rele, novy)[0] == 0
    assert json.loads(Path(novy).read_text())["zoznam"]["seria"] == 2 and prikaz("rele", rele)[0] == 2 == prikaz()[0]
    # Nový pracovný kľúč toho istého uzla. Na počítači v sieti hlavný kľúč ani nevznikne.
    assert kluce.ziadost(tmp_path / "druhy", x["poverenia"][0]["uzol"]).keys() == {"uzol", "pracovny"}
    monkeypatch.setattr(kluce, "ma_siet", lambda: True)
    assert kluce.main(["hlavny", hlavny + "2"]) == 1 and "pripojený do siete" in capsys.readouterr().err


def beh(m, monkeypatch, argumenty, vstup=b"", kam="rura") -> tuple:
    """(kód, čo vyšlo, hlásenia). Vstup aj výstup sú skutočné: rúra, súbor, terminál alebo /dev/null. Vstup None je terminál."""
    import pty
    if vstup is None:
        drz, dnu = pty.openpty()            # bez otvorenej druhej strany by to terminál nebol
    else:
        dnu, drz = os.pipe()
        os.write(drz, vstup)
        os.close(drz)
    if kam == "subor":
        fd, cesta = tempfile.mkstemp()
        r = os.open(cesta, os.O_RDONLY)
        os.unlink(cesta)
    else:
        r, fd = {"rura": os.pipe, "terminal": pty.openpty, "nikam": lambda: (os.open(os.devnull, os.O_RDONLY),
                                                                             os.open(os.devnull, os.O_WRONLY))}[kam]()
    hlasenia = io.StringIO()
    with monkeypatch.context() as c, os.fdopen(dnu) as stdin, os.fdopen(fd, "w") as stdout:
        for meno, f in (("stdin", stdin), ("stdout", stdout), ("stderr", hlasenia)):
            c.setattr(sys, meno, f)
        kod_ = m.main(argumenty)
    try:
        return kod_, os.read(r, 10_000), hlasenia.getvalue()
    except OSError:                         # z terminálu, do ktorého nikto nič nenapísal
        return kod_, b"", hlasenia.getvalue()
    finally:
        os.close(r)
        if vstup is None:
            os.close(drz)


@LEN_OPENSSL
@pytest.mark.parametrize("chraneny", (True, False))
def test_hlavny_kluc_pre_trezor_ide_len_rurou(tmp_path, monkeypatch, chraneny):
    """Kľúč drží trezor: buď zašifrovaný heslom, ktoré pozná len majiteľ, alebo výslovne bez hesla. Inam než do rúry nejde."""
    m = modul(RA / "nastroje" / "centrala_kluce.py")
    monkeypatch.setattr(m, "ma_siet", lambda: False)
    (tmp_path / "heslo").write_text("\ufeffdlhé heslo majiteľa\r\ndruhý riadok", encoding="utf-8")         # tak ho uloží Windows
    (tmp_path / "bez_znacky").write_text("dlhé heslo majiteľa\n", encoding="utf-8")
    (tmp_path / "ine").write_text("celkom iné heslo", encoding="utf-8")
    ako, inak = (["--heslo", str(tmp_path / "heslo")], ["--bez-hesla"])[::1 if chraneny else -1]
    kod_, pem, veta = beh(m, monkeypatch, ["hlavny", "-", *ako])
    verejny = veta.split("Verejný hlavný kľúč: ")[1].split()[0]
    assert kod_ == 0 and (b"ENCRYPTED" in pem) is chraneny
    for kam in ("terminal", "subor", "nikam"):
        kod_, von, veta = beh(m, monkeypatch, ["hlavny", "-", *ako], kam=kam)
        assert (kod_, von) == (1, b"") and "len rúrou" in veta, kam
    x = m.ziadost(tmp_path / "stroj")
    volby = [str(tmp_path / "stroj" / "ziadost.json"), m.odtlacok(x), str(tmp_path / "p.json"), "--seria", "1", "--od", "0"]
    zle = [(None, ako), (b"", ako), (pem, inak)]
    for obsah, s_cim in zle + [(pem, ["--heslo", str(tmp_path / "ine")])] * chraneny:
        assert beh(m, monkeypatch, ["poverenie", "-", *volby, *s_cim], obsah)[0] == 1 and not (tmp_path / "p.json").exists()
    ako = ["--heslo", str(tmp_path / "bez_znacky")] if chraneny else ako
    kod_, von, _ = beh(m, monkeypatch, ["poverenie", "-", *volby, *ako], pem)
    p = json.loads((tmp_path / "p.json").read_text())
    pr.over_poverenie(p["poverenie"], verejny)
    assert kod_ == 0 and p["hlavny"] == verejny and von.decode().split()[-1] == verejny          # človek ho opíše z obrazovky
    for zle in (["hlavny", "-"], ["hlavny", "-", *ako, *inak], ["hlavny", str(tmp_path / "k.pem"), "--bez-hesla"]):
        with pytest.raises(SystemExit) as e:
            m.main(zle)
        assert e.value.code == 2 and not (tmp_path / "k.pem").exists()


@LEN_OPENSSL
def test_podvrhnute_poverenie_siet_nezalozi(kluce, tmp_path, capsys):
    """Súbor s poverením ide medzi strojmi. Kto by ho vymenil, bol by pre všetky domy centrálou, preto rozhoduje opísaný kľúč."""
    stroj, rele = tmp_path / "stroj", tmp_path / "rele.json"
    rele.write_text(json.dumps({"centrala": "https://siet.example.com", "rele": NOVE_RELE}))
    x = kluce.ziadost(stroj)
    poverenia, verejne = {}, {}
    for meno in ("nas", "cudzi"):
        verejne[meno] = kluce.hlavny(tmp_path / f"{meno}.pem", b"len na skusku")
        poverenia[meno] = kluce.poverenie(tmp_path / f"{meno}.pem", stroj / "ziadost.json", kluce.odtlacok(x), 1, 0,
                                          heslo=b"len na skusku")

    def zaloz(poverenie, hlavny):
        subor, von = tmp_path / "p.json", tmp_path / "siet.json"
        subor.write_text(json.dumps(poverenie))
        kod_ = kluce.main(["siet", str(stroj), str(subor), hlavny, str(rele), str(von)])
        return kod_, von.exists(), capsys.readouterr().err
    kod_, je, veta = zaloz(poverenia["cudzi"], verejne["nas"])
    assert (kod_, je) == (1, False) and "iný hlavný kľúč" in veta
    kod_, je, veta = zaloz({**poverenia["cudzi"], "hlavny": verejne["nas"]}, verejne["nas"])         # meno naše, podpis cudzí
    assert (kod_, je) == (1, False) and "nepodpísal jej hlavný kľúč" in veta
    with pytest.raises(SystemExit) as e:
        zaloz(poverenia["nas"], verejne["nas"][:-1])
    assert e.value.code == 2
    assert zaloz(poverenia["nas"], verejne["nas"])[:2] == (0, True)
    assert json.loads((tmp_path / "siet.json").read_text())["hlavny"] == verejne["nas"]


@LEN_OPENSSL
def test_obnovovaci_kluc_sa_ulozi_zasifrovany_a_da_sa_precitat(tmp_path, monkeypatch):
    m = modul(RA / "nastroje" / "centrala_kluce.py")
    x = m.ziadost(tmp_path / "stroj")
    kluc = (tmp_path / "stroj" / "obnovovaci").read_bytes()
    for meno, text in (("heslo", "dlhé heslo majiteľa"), ("ine", "celkom iné heslo"), ("prazdne", ""), ("kratke", "krátke")):
        (tmp_path / meno).write_text(text + "\n", encoding="utf-8")

    def spusti(prikaz, obsah, heslo, kam="rura"):
        return beh(m, monkeypatch, [prikaz, "--heslo", str(tmp_path / heslo)], obsah, kam)
    kod_, ulozeny, veta = spusti("zasifruj", kluc, "heslo")
    assert kod_ == 0 and kluc.strip() not in ulozeny and x["ziadost"]["obnovovaci"] in veta
    assert spusti("odsifruj", ulozeny, "heslo") == (0, kluc, veta)                      # verejná časť sedí so žiadosťou
    assert spusti("odsifruj", ulozeny, "heslo", "nikam") == (0, b"", veta)              # skúška hesla bez stopy
    for prikaz, obsah, heslo, kam in (("odsifruj", ulozeny, "ine", "rura"), ("odsifruj", ulozeny, "heslo", "terminal"),
                                      ("odsifruj", ulozeny, "heslo", "subor"), ("zasifruj", kluc, "prazdne", "rura"),
                                      ("zasifruj", kluc, "kratke", "rura"), ("zasifruj", b"nie je kluc", "heslo", "rura")):
        kod_, von, veta = spusti(prikaz, obsah, heslo, kam)
        assert kod_ == 1 and von == b"" and kluc.decode().strip() not in veta


@LEN_OPENSSL
def test_centrala_pocka_kym_su_kluce_cele_a_jej(kluce, tmp_path, capsys):
    """Kľúče prinesie trezor, keď bude môcť, aj po častiach. S polovicou alebo s kľúčmi inej siete by sa centrála spustila zle."""
    n, stroj, rele = tmp_path / "nastavenia", tmp_path / "stroj", {"centrala": "https://siet.example.com", "rele": NOVE_RELE}
    n.mkdir()
    (n / "siet.json").write_text(json.dumps(kluce.skusobne(stroj, rele)))
    for meno in ("uzly", "vnutorny"):
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-subj",
                        "/CN=x", "-keyout", stroj / f"{meno}.key", "-out", n / f"{meno}.crt"], check=True, capture_output=True)
    pamat, prisli = tmp_path / "pamat", []
    pamat.mkdir()
    kusy = [(m, (stroj / m).read_bytes()) for m in ("pracovny", "podpisovy", "sietovy", "uzly.key", "vnutorny.key")]

    def spi(sekund):                    # pri každom čakaní príde ďalší kus, najprv vždy len polovica súboru
        meno, obsah = kusy[len(prisli) // 2]
        (pamat / meno).write_bytes(obsah[:len(obsah) // 2] if len(prisli) % 2 == 0 else obsah)
        prisli.append(meno)
        if len(prisli) == 7:            # správca práve zapisuje údaje siete, aj tie smú byť chvíľu nečitateľné
            (n / "siet.json").write_text(cele[:200])
        elif len(prisli) == 8:
            (n / "siet.json").write_text(cele)
    cele = (n / "siet.json").read_text()
    kluce.pockaj(pamat, n, spi)
    assert len(prisli) == 10 and capsys.readouterr().out.count("Centrála čaká na kľúče") == 6         # len keď sa niečo zmení
    assert kluce.main(["over", str(pamat), str(n)]) == 0
    (pamat / "uzly.key").write_bytes((stroj / "vnutorny.key").read_bytes())
    (pamat / "pracovny").write_bytes((stroj / "sietovy").read_bytes())
    capsys.readouterr()
    assert kluce.main(["over", str(pamat), str(n)]) == 1
    assert capsys.readouterr().err == "pracovny: patrí inej sieti, než je v siet.json\nuzly.key: nepatrí k uzly.crt\n"


def test_skusobny_kluc_v_ostrom_vydani(kluce, tmp_path, capsys):
    repo, vydaj, rele = tmp_path / "repo", modul(RA / "nastroje" / "vydaj.py"), tmp_path / "rele.json"
    rele.write_text(json.dumps({"centrala": None, "rele": NOVE_RELE}))
    (repo / "instalacia").mkdir(parents=True)
    assert kluce.main(["skusobne", str(tmp_path / "lab"), str(rele)]) == 0
    x = json.loads((tmp_path / "lab" / "siet.json").read_text())
    assert vydaj.SKUSOBNA_CENTRALA == pr.SKUSOBNY_UZOL == x["poverenia"][0]["uzol"]
    assert sl.over_vydanie({**x, "verzia": "0.1.0-vyvoj"})
    assert dovod(sl.over_vydanie, {**x, "verzia": "2027.1.0"}) == "skusobna"
    assert sl.over_vydanie({**x, "verzia": "2027.1.0", "skusobny": True})       # skúšobné vydanie na skúšobnom počítači
    premenovany = {**x["poverenia"][0], "uzol": kod("centrala")}        # označenie sa bez hlavného kľúča odstrániť nedá
    assert dovod(sl.over_vydanie, {**x, "poverenia": [premenovany], "verzia": "2027.1.0"}) == "podpis"
    shutil.copy(tmp_path / "lab" / "siet.json", repo / "instalacia")
    (repo / "VERZIA").write_text("2027.1.0\n")
    (repo / "ZMENY.md").write_text("## 2027.1.0\nSúhlas: žiadny\n- Zmena.\n", encoding="utf-8")
    (tmp_path / "zakazane").write_text("slovo:nenajdeslo\n")
    for prikaz in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "zmena")):
        subprocess.run(["git", "-C", repo, "-c", "user.name=Test", "-c", "user.email=test@example.com", *prikaz], check=True)
    capsys.readouterr()
    for volba in ((), ("--skusobne",)):
        assert vydaj.main(["zostav", "--repo", str(repo), "--ref", "HEAD", "--vystup", str(tmp_path / "von"), "--zakazane",
                           str(tmp_path / "zakazane"), "--predosle", "nic", *volba]) == 1
        assert ("skúšobnej centrály" in capsys.readouterr().err) is not bool(volba)     # skúšobnému chýba len licencia


def test_vymena_rele_nikoho_neodpoji():
    stary = sp.zoznam_rele(par("pracovny"), seria=1, centrala=None, rele=NOVE_RELE[:2])
    for malo in (NOVE_RELE[:1], [NOVE_RELE[0], RELE[2]], [NOVE_RELE[0], {**NOVE_RELE[1], "prevadzkuje": "redimo"}]):
        assert dovod(ce.over_rele, None, malo) == "rele"
    assert dovod(ce.over_rele, stary, NOVE_RELE[1:]) == "rele"              # výmena jedného z dvoch naraz
    medzi = {**stary, "rele": NOVE_RELE}
    assert dovod(ce.over_rele, stary, NOVE_RELE) is None is dovod(ce.over_rele, medzi, NOVE_RELE[1:])


def test_nastavenie_rele_a_sluzieb():
    import tomllib
    t = tomllib.loads((CENTRALA / "rele.toml").read_text(encoding="utf-8"))
    assert (t["enable_metrics"], t["enable_quic_addr_discovery"], t["tls"]["cert_mode"], t["tls"]["prod_tls"]) == (
        False, False, "LetsEncrypt", True)
    assert t["relay_urls"] == [f"https://{t['tls']['hostname']}"]           # bez nej sa domy na relé neprihlásia
    jednotky = {p.name: p.read_text(encoding="utf-8") for p in CENTRALA.glob("*.service")}
    rele = jednotky["redimo-rele.service"]
    odtlacok = re.search(r"^Environment=ODTLACOK=([0-9a-f]{64})$", rele, re.M)[1]
    assert odtlacok in (RA / "SUCASTI.json").read_text(encoding="utf-8") and "iroh-relay 1.7.0" in rele
    assert all(f"\n{r}\n" in rele for r in ("Environment=RUST_LOG=off", "StandardOutput=null", "StandardError=null"))
    for meno, j in jednotky.items():
        assert all(f"\n{r}\n" in j for r in ("NoNewPrivileges=yes", "ProtectSystem=strict", "LimitCORE=0", "UMask=0077")), meno
        prikaz = re.search(r"sluzba_centrala\.py (\S+)$", j, re.M)
        assert meno in ("redimo-rele.service", "redimo-centrala-kluce.service") or prikaz[1] in sc.PRIKAZY
    # Služby s kľúčmi čakajú, kým sú celé, a čakanie sa nikdy nevzdá: po dlhom výpadku trezora nabehnú samy.
    caka = jednotky["redimo-centrala-kluce.service"]
    assert "TimeoutStartSec=infinity" in caka and " pockaj /run/redimo-centrala-kluce /etc/redimo-centrala\n" in caka
    for meno in (m for m, j in jednotky.items() if "/run/redimo-centrala-kluce/" in j):
        assert re.search(r"^After=.*redimo-centrala-kluce\.service", jednotky[meno], re.M), meno
        assert re.search(r"^Wants=.*redimo-centrala-kluce\.service", jednotky[meno], re.M), meno
    prava = re.findall(r"^GRANT .* ON `(\w+)`\.\* TO (.*);$", (CENTRALA / "databaza.sql").read_text(encoding="utf-8"), re.M)
    assert [kde for kde, komu in prava if "redimo-centrala-uzly" in komu] == ["kardea"]     # rozhodnutia vedenia nevidí
    # Pracovný kľúč dostane len podpisovač a ten nemá sieť.
    assert [m for m, j in jednotky.items() if "LoadCredential=pracovny:" in j] == ["redimo-centrala-podpis.service"]
    assert "PrivateNetwork=yes" in jednotky["redimo-centrala-podpis.service"]


def test_vzor_vstupneho_servera_pusti_celu_vymenu():
    """Odmietnutá požiadavka preruší výmenu a dom ide hodinu inou cestou, stropy vstupu preto nesmú byť prísnejšie než program."""
    t = (CENTRALA / "vstup-nginx.conf").read_text(encoding="utf-8")
    assert f"location = {sp.HTTPS_CESTA} " in t and "client_max_body_size 256k;" in t and vy.MAX_SPRAVA == 256 * 1024
    assert int(re.search(r"burst=(\d+) nodelay", t)[1]) >= vy.MAX_SPRAV
    assert len(set(re.findall(r"limit_conn (\w+) \d+;", t))) == 2        # trvalé spojenia s relé neuberajú centrále
    assert "proxy_ssl_verify on;" in t and t.count("access_log off;") == t.count("server {")
    # Dnu ide presne povolená cesta, nie tvar od klienta, a hlavičky, ktorými by sa klient vydával za inú adresu, sa mažú.
    dnu = [(c, kde) for c, kde in re.findall(r"location = (\S+) \{(.*?)\n    \}", t, re.S) if "proxy_pass" in kde]
    assert len(dnu) == t.count("proxy_pass ") == 5
    for cesta, kde in dnu:
        assert re.search(r"proxy_pass https?://[\d.:]+" + re.escape(cesta) + ";", kde), cesta
        assert all(f'proxy_set_header {h} "";' in kde for h in ("X-Forwarded-For", "X-Real-IP", "Forwarded")), cesta


def test_centrala_sa_do_domacnosti_nedostane():
    subory = {p.relative_to(RA).as_posix() for p in CENTRALA.iterdir()} | {
        "jadro/siet/centrala.py", "jadro/siet/sluzba_centrala.py", "nastroje/centrala_kluce.py", "docs/CENTRALA.md",
        "testy/test_siet_centrala.py"}
    assert subory <= vydanie.MIMO_VYDANIA and all((RA / s).is_file() for s in subory)
    for p in (*(RA / "rd").rglob("*.py"), RA / "bin" / "domov", *(RA / "jadro").rglob("*.py")):
        if p.relative_to(RA).as_posix() not in subory | {"rd/vydanie.py"}:      # nič v domácnosti po nej nesiaha
            assert not re.search(r"sluzba_centrala|import centrala|centrala_kluce", p.read_text(encoding="utf-8")), p


# --- len na Linuxe ---------------------------------------------------------------------------------------------------


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="systém nemá systemd")
def test_volby_jednotiek_pozna_systemd(tmp_path):
    """Preklep v názve voľby systemd len potichu preskočí a služba by bežala bez stropu alebo bez zákazu."""
    def nezname(text):
        (tmp_path / "skuska.service").write_text(text, encoding="utf-8")
        r = subprocess.run(["systemd-analyze", "verify", "--man=no", str(tmp_path / "skuska.service")], capture_output=True,
                           text=True, timeout=60)
        return [x for x in r.stderr.splitlines() if re.search(r"skuska\.service:\d+:", x)]
    jednotky = {p.name: p.read_text(encoding="utf-8") for p in CENTRALA.glob("*.service")}
    if not nezname(jednotky["redimo-rele.service"].replace("MemoryMax=", "Nezmysel=")):
        pytest.skip("systemd-analyze tu jednotky neoveruje")
    assert {m: nezname(j) for m, j in jednotky.items()} == {m: [] for m in jednotky}
    kedy = re.search("^OnCalendar=(.*)$", (CENTRALA / "redimo-centrala-kolo.timer").read_text(encoding="utf-8"), re.M)[1]
    assert subprocess.run(["systemd-analyze", "calendar", kedy], capture_output=True).returncode == 0


@pytest.mark.skipif(sys.platform != "linux", reason="zásuvka pozná používateľa podľa jadra Linuxu")
def test_podpisovac_v_inom_procese_len_pre_vedenie(tmp_path):
    def bez(uid, meno):
        (tmp_path / meno).mkdir()
        podpisy = ce.Podpisy(*map(par, ("pracovny", "centrala-podpisovy", "centrala-sietovy")), tmp_path / meno,
                             teraz=lambda: datetime.now(timezone.utc))
        sc.SluzbaPodpisu(podpisy, uid).bez(tmp_path / f"{meno}.soket")
    for uid, meno in ((os.getuid(), "moj"), (os.getuid() + 1, "cudzi")):
        threading.Thread(target=bez, args=(uid, meno), daemon=True).start()
        while not (tmp_path / f"{meno}.soket").is_socket():
            time.sleep(0.01)
    z = sc.Zasuvka(tmp_path / "moj.soket")
    assert z.stav()["pracovny"] == par("pracovny").jwk["x"] and z.stav()["posledna"] is None
    assert dovod(z.preukaz, preukaz=POVERENIE) == "nedobehol" and dovod(z.preukaz, ine=1) == "tvar"
    with pytest.raises(po.Odmietnute, match="hovoriť nesmie"):
        sc.Zasuvka(tmp_path / "cudzi.soket").stav()
    with pytest.raises(AttributeError):
        z.podpis_bajtov
