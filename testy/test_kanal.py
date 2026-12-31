"""Testy pre jadro/kardea/bin/kardea_kanal.py.

Bez siete a bez MariaDB: klient beží nad SQLite v pamäti, ktorá si tabuľky vytvorí zo
skutočnej schémy, takže sa overia aj príkazy SQL a návrat transakcie. Čas je pevný a posúva
ho test. Hodnoty, ktoré kontrola údajov nesmie nájsť, sa skladajú za behu.
"""

import http.client
import io
import json
import re
import sqlite3
import sys
import urllib.error
import urllib.parse
import uuid
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

RA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RA / "jadro" / "kardea" / "bin"))

import kardea_domacnost
import kardea_kanal as kka
import kardea_kanal_protokol as proto

ZACIATOK = datetime(2027, 1, 10, 8, 15, tzinfo=timezone.utc)
DOM = "dom-bkrtzmwqfh"
VLAKNO = "33333333-3333-4333-8333-333333333333"
SPOLOCNE = json.loads((RA / "testy" / "data" / "kanal_vzorky.json").read_text(encoding="utf-8"))
VZORKY = {(v["akcia"], v["cast"]): v["spravne"][0] for v in SPOLOCNE["vzorky"]}
OBNOVA = SPOLOCNE["obnova"]
PAR_DOMOV = proto.novy_par_podpisovy()
PAR_REDIMO = proto.novy_par_podpisovy()
PAR_NAHRADNY = proto.novy_par_podpisovy()


# --- databáza, čas a druhá strana ---------------------------------------------------------


def schema_pre_sqlite():
    text = "".join((RA / "schema" / s).read_text(encoding="utf-8") for s in ("002_kanal.sql", "005_balik.sql"))
    zaklad = (RA / "schema" / "001_zaklad.sql").read_text(encoding="utf-8")
    for tabulka in ("hlasenia", "udalosti"):
        text += re.search(rf"CREATE TABLE IF NOT EXISTS `{tabulka}` .*?;", zaklad, re.S).group(0)
    for meno, telo in re.findall(r"CREATE TABLE IF NOT EXISTS `(\w+)` \((.*?)\n\) ENGINE", text, re.S):
        stlpce = []
        for r in (r.strip().rstrip(",") for r in telo.strip().splitlines()):
            if r.startswith("KEY"):
                continue
            r = re.sub(r"CHARACTER SET \w+ COLLATE \w+| unsigned", "", r)
            r = re.sub(r"UNIQUE KEY `\w+`", "UNIQUE", r)
            r = re.sub(r"(`\w+`) enum\((.*?)\)", r"\1 text CHECK (\1 IN (\2))", r)
            r = re.sub(r"(`\w+`) (?:var)?char\((\d+)\)", r"\1 text CHECK (length(\1) <= \2)", r)
            stlpce.append(r.replace("bigint(20) NOT NULL AUTO_INCREMENT", "integer")
                          .replace("current_timestamp()", "CURRENT_TIMESTAMP"))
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


class Redimo:
    """Druhá strana presne v tvare z docs/KANAL-PROTOKOL.md: čísluje, rozpozná opakovanie,
    vedie vlákna a schránku. Chyba sa dá nachystať do `odpovede`."""

    def __init__(self):
        self.volania, self.obalky, self.vlakna, self.schranka = [], [], {}, []
        self.potvrdenia, self.medzery, self.odpovede = [], [], []
        self.odpoved_medzier = None
        self.prijate, self.ocakavane, self.strat_odpoved, self.viac = {}, 1, None, False
        self.zneplatnene, self.citania_klucov, self.odpoved_klucov = set(), 0, None
        self.neaktivne = {PAR_NAHRADNY.kid}  # náhradný je pending, v odpovedi ho nevidno
        self.citania_me, self.odpoved_me = 0, (200, b"{}")  # GET /me, predvolene nečitateľná
        self.skusky_cisla, self.odpoved_cisla = [], None    # skúška, ktorou sa dom pýta, aké číslo čakáme

    def obnov(self, od):
        """Redimo ID sa vrátilo k zálohe, v ktorej správy od tohto čísla ešte neboli."""
        self.prijate = {id: o for id, o in self.prijate.items() if o["seq"] < od}
        self.ocakavane = od

    def kluce(self):
        self.citania_klucov += 1
        if self.odpoved_klucov is not None:
            return self.odpoved_klucov
        platne = [{**p.jwk, "kid": p.kid, "status": "active"} for p in (PAR_REDIMO, PAR_NAHRADNY, PAR_DOMOV)
                  if p.kid not in self.zneplatnene | self.neaktivne]
        return 200, json.dumps({"peers": [{"gateway": "redimo-podpora", "keys": platne}], "revoked": [
            {"kid": kid, "status": "compromised", "gateway": "redimo-podpora"} for kid in self.zneplatnene]}).encode()

    def chyba(self, kod, error, **dalsie):
        return kod, json.dumps({"error": error, "message": "opis", "request_id": "r1", **dalsie}).encode()

    def volaj(self, metoda, cesta, data=None):
        telo = json.loads(data) if data else None
        if cesta == "/peers":
            return self.kluce()
        if cesta == "/me":
            self.citania_me += 1
            if isinstance(self.odpoved_me, Exception):
                raise self.odpoved_me
            return self.odpoved_me
        if cesta == "/messages" and telo["seq"] == proto.MAX_CISLO:
            self.skusky_cisla.append(telo)
            return self.odpoved_cisla or self.chyba(409, "seq_conflict", expected_seq=self.ocakavane)
        self.volania.append((metoda, cesta, telo))
        if metoda == "POST" and not cesta.endswith("/receipts") and self.odpovede:
            o = self.odpovede.pop(0)
            if cesta == "/messages":
                self.obalky.append(telo)
            if isinstance(o, Exception):
                raise o
            if o is not None:
                return o
            if cesta == "/messages":
                self.obalky.pop()
        kod, odp = self._vybav(cesta, telo)
        if self.strat_odpoved and cesta.endswith(self.strat_odpoved):
            self.strat_odpoved = None
            raise kka.ChybaKanala("nedostupne", "TimeoutError")
        return kod, odp if isinstance(odp, bytes) else json.dumps(odp).encode()

    def _vybav(self, cesta, telo):
        if cesta == f"/projects/{DOM}/threads":
            assert set(telo) == {"slug", "subject", "kind", "agent", "task_id", "milestone_id"}
            id = self.vlakna.setdefault((telo["slug"], telo["subject"]), str(uuid.uuid4()))
            return 201, {"thread": {"id": id, "slug": telo["slug"]}}
        if cesta == "/messages":
            self.obalky.append(telo)
            if telo["id"] in self.prijate:
                return (200, {}) if self.prijate[telo["id"]] == telo else self.chyba(409, "duplicate_conflict")
            if telo["seq"] != self.ocakavane:
                return self.chyba(409, "seq_conflict", expected_seq=self.ocakavane)
            self.prijate[telo["id"]] = telo
            self.ocakavane += 1
            return 201, {}
        if cesta == "/inbox?limit=50":
            return 200, {"deliveries": self.schranka, "more": self.viac}
        if cesta.endswith("/receipts"):
            self.potvrdenia.append((cesta.split("/")[2], telo))
            return 200, {}
        adresa, otazka = cesta.split("?")
        q = dict(urllib.parse.parse_qsl(otazka))
        assert adresa == "/gaps" and set(q) == {"project", "from", "after", "before"}
        assert (q["project"], q["from"]) == (DOM, "redimo-podpora")
        po, pred = int(q["after"]), int(q["before"])
        assert 0 <= po < pred <= po + 10000
        if self.odpoved_medzier is not None:
            return 200, self.odpoved_medzier
        return 200, {"from": "redimo-podpora", "after": po, "before": pred, "gaps": [
            {**m, "first": max(m["first"], po + 1), "last": min(m["last"], pred - 1)}
            for m in self.medzery if m["last"] > po and m["first"] < pred]}

    def posli(self, *obalky):
        self.schranka = [{"delivery_id": f"d-{o['id'] if isinstance(o, dict) else i}", "project": DOM,
                          "accepted_at": "2027-01-10T08:15:00Z", "attempt": 1, "lease_until": None,
                          "meta": {"from": "niekto iny"}, "envelope": o} for i, o in enumerate(obalky)]


class Svet:
    def __init__(self, tmp_path, auto=()):
        self.cas, self.tmp = ZACIATOK, tmp_path
        self.db, self.redimo = kka.Ulozisko(Sqlite()), Redimo()
        self.nastavenie = kka.Nastavenie(DOM, auto)
        self.profil = kardea_domacnost.nacitaj(RA / "domacnost-vzor")
        self.kluce = {p.kid: p.jwk for p in (PAR_REDIMO, PAR_NAHRADNY)}  # hlavný je prvý
        self.restart()

    def restart(self):
        self.kanal = kka.Kanal(self.db, self.redimo, PAR_DOMOV, self.kluce,
                               self.nastavenie, profil=self.profil,
                               cesta_stop=self.tmp / "kanal_STOP", teraz=lambda: self.cas,
                               ponuky=self.tmp / "ponuky")

    def zalohuj(self):
        zaloha = sqlite3.connect(":memory:")
        self.db.conn.c.backup(zaloha)
        return zaloha

    def obnov(self, zaloha):
        zaloha.backup(self.db.conn.c)
        self.restart()

    def posun(self, sekundy):
        self.cas += timedelta(seconds=sekundy)

    def navrh(self, akcia="navrh.novy", vlakno=None, schval=True, **zmeny):
        telo = {"subject": "Skúška", "params": {**VZORKY[akcia, "params"], **zmeny}}
        id = self.kanal.navrhni(akcia, telo, vlakno)
        if schval:
            self.kanal.schval(id, self.sprava(id)["telo_sha256"], "clovek")
        return id

    def sprava(self, id):
        return self.db.jeden("SELECT * FROM kanal_odchadzajuce WHERE id=%s", id)

    def odosli(self):
        self.posun(31)
        return self.kanal.odosli_dalsiu()

    def prijmi(self, *obalky):
        self.posun(31)
        self.redimo.posli(*obalky)
        self.redimo.potvrdenia.clear()
        return self.kanal.prijmi()

    @property
    def prud(self):
        return self.kanal._prud()

    @property
    def dennik(self):
        return [r["popis"] for r in self.db.riadky("SELECT popis FROM udalosti ORDER BY id")]

    @property
    def hlasenia(self):
        return [r["text"] for r in self.db.riadky("SELECT text FROM hlasenia ORDER BY id")]


@pytest.fixture
def svet(tmp_path):
    return Svet(tmp_path)


def od_redima(seq, akcia="vydanie.oznam", par=PAR_REDIMO, ts=ZACIATOK, **zmeny):
    if akcia in proto.VYSLEDKY and akcia != "ping":
        typ, telo = "response", {"subject": "x", "status": "ok", "result": VZORKY[akcia, "result"], "text": "Rada."}
    else:
        typ, telo = "request", {"subject": "x", "action": akcia, "params": VZORKY[akcia, "params"],
                                "needs_approval": False, "text": None}
    return proto.zabal({
        "id": str(uuid.uuid4()), "ts": ts.isoformat(), "from": "redimo-podpora", "agent": None,
        "to": "side:client", "project": DOM, "thread": VLAKNO, "type": typ, "priority": "info",
        "reply_to": VLAKNO if typ == "response" else None, "seq": seq, "body": telo, **zmeny}, par)


# --- návrh, schválenie a vlákna --------------------------------------------------------------


def test_neschvaleny_navrh_neodide(svet):
    svet.navrh(schval=False)
    assert svet.odosli() is None and svet.redimo.volania == []


def test_odoslana_obalka_ma_presny_tvar(svet):
    id = svet.navrh()
    assert svet.odosli() == {"id": id, "stav": "odoslana", "seq": 1}
    (_, _, vlakno), (_, _, o) = svet.redimo.volania
    assert vlakno["subject"] == "Návrh" and vlakno["agent"] == f"{DOM}-agent"
    assert set(o) == proto.POLIA_OBALKY and proto.je_ts(o["ts"]) and o["human"] is None
    assert (o["from"], o["project"], o["agent"], o["to"], o["type"], o["reply_to"]) == (
        DOM, DOM, f"{DOM}-agent", "side:redimo", "request", None)
    assert o["thread"] == list(svet.redimo.vlakna.values())[0]
    assert o["body"]["needs_approval"] is False and proto._podpis_sedi(o, PAR_DOMOV.jwk)
    assert proto.canonical(o["body"]).decode() == svet.sprava(id)["telo"]  # presne schválené znenie
    assert o["id"] == id


def test_schvalenie_ineho_znenia_neplati(svet):
    id = svet.navrh(schval=False)
    with pytest.raises(kka.ChybaKanala):
        svet.kanal.schval(id, "0" * 64, "clovek")
    assert svet.sprava(id)["stav"] == "navrh"


@pytest.mark.parametrize("uz_odosielana", [False, True])
def test_zmena_po_schvaleni_neodide(svet, uz_odosielana):
    id = svet.navrh()
    if uz_odosielana:
        svet.redimo.odpovede = [None, kka.ChybaKanala("nedostupne", "x")]
        svet.odosli()
    pocet = len(svet.redimo.volania)
    ine = svet.sprava(id)["telo"].replace("Skúška", "Podvrh")
    svet.db.zmen("UPDATE kanal_odchadzajuce SET telo=%s, telo_sha256=%s WHERE id=%s", ine, kka._sha(ine), id)
    assert svet.odosli()["chyba"] == "zmenene_po_schvaleni"
    assert svet.sprava(id)["stav"] == "navrh" and len(svet.redimo.volania) == pocet
    assert svet.prud["dalsie_seq"] == 1


def test_doplnenie_otazky_ide_do_toho_isteho_vlakna(svet):
    prva = svet.navrh("podpora.otazka")
    slug = svet.sprava(prva)["vlakno"]
    druha = svet.navrh("podpora.otazka", vlakno=slug)  # vlákno sa dá použiť aj pred založením
    svet.odosli(), svet.odosli()
    tretia = svet.navrh("podpora.otazka", vlakno=svet.redimo.obalky[0]["thread"])
    svet.odosli()
    assert len({o["thread"] for o in svet.redimo.obalky}) == 1 and len(svet.redimo.obalky) == 3
    assert {svet.sprava(i)["vlakno"] for i in (prva, druha, tretia)} == {slug}
    assert len(svet.redimo.vlakna) == 1
    for akcia, vlakno in (("navrh.novy", slug), ("podpora.otazka", "podpora-neznama")):
        with pytest.raises(kka.ChybaKanala):
            svet.navrh(akcia, vlakno=vlakno)


def test_navrhni_odmietne_zle_pole_cudziu_akciu_a_nic_neulozi(svet):
    for akcia, telo, miesto in (
            ("navrh.novy", {"subject": "x", "params": {"nazov": "x"}}, "modul"),
            ("vydanie.oznam", {"subject": "x", "params": VZORKY["vydanie.oznam", "params"]}, "navrh")):
        with pytest.raises(kka.ChybaKanala) as e:
            svet.kanal.navrhni(akcia, telo)
        assert e.value.miesto == miesto
    assert svet.db.riadky("SELECT * FROM kanal_odchadzajuce") == []


def test_stara_predvolba_neschvali_technicky_stav(tmp_path):
    svet = Svet(tmp_path, auto=("stav.technicky",))
    id = svet.navrh("stav.technicky", schval=False)
    assert svet.sprava(id)["stav"] == "navrh"
    svet.kanal.schval(id, svet.sprava(id)["telo_sha256"], "clovek")
    assert svet.odosli()["stav"] == "odoslana"
    with pytest.raises(kka.ChybaKanala):
        kka.Nastavenie(DOM, ("podpora.otazka",))


# --- kontrola údajov ---------------------------------------------------------------------------


@pytest.mark.parametrize("text, druh", [
    ("Svieti light." + "nieco_v_izbe stále", "entita"),
    ("stav\nswitch." + "xyz", "entita"),
    ("Stroj nas-pivnica." + "local neodpovedá", "sietove_meno"),
    ("Stroj server." + "lan.", "sietove_meno"), ("Stroj nas." + "home", "sietove_meno"),
    ("Volala Jana", "meno_z_profilu"), ("poznámka\nJana volala", "meno_z_profilu"),
    ("Povedzte Janinej mame", "meno_z_profilu"), ("Poslal som to Petrovi", "meno_z_profilu"),
    ("Bez Petra to nejde", "meno_z_profilu"), ("Zvuk v obyvacke mlčí", "meno_z_profilu"),
    ("V detskej izbe je ticho", "meno_z_profilu"), ("Na chate to nejde", "meno_z_profilu"), ("Píšte na niekto@" + "adresa.sk", "email"),
    ("Volajte 0905 " + "123 456", "telefon"), ("Odtlačok " + "ab" * 32, "odtlacok"),
])
def test_kontrola_zachyti(svet, text, druh):
    with pytest.raises(kka.ChybaKanala) as e:
        svet.kanal.navrhni("navrh.novy", {"subject": "x", "params": VZORKY["navrh.novy", "params"], "text": text})
    assert e.value.druh == druh and e.value.miesto == "pole text"
    assert text.split()[-1] not in str(e.value)


@pytest.mark.parametrize("text", ["Pani Vzorová volala", "Písal som Vzorovej", "Povedzte to Pavlovi", "Pavlov telefón mlčí"])
def test_aj_samotne_priezvisko_a_vypadnute_o_neodide(text):
    p = kardea_domacnost.nacitaj(RA / "domacnost-vzor")
    osoby = (replace(p.osoby[0], meno="Ing. Jana Vzorová"), replace(p.osoby[1], meno="Pavol Novotný", oslovenie="Pavol"))
    vzor = kka._mena_z_profilu(replace(p, osoby=osoby))
    assert vzor.search(kka._bez_diakritiky(text)) and not vzor.search(kka._bez_diakritiky("Inžinier volal kvôli kúreniu"))


def test_kontrola_zachyti_aj_params_a_adresu_stroja(svet):
    for hodnota in ("light." + "kuchyna", svet.profil.adresa("mozog")):
        with pytest.raises(kka.ChybaKanala) as e:
            svet.navrh("vydanie.vysledok", kod=hodnota)
        assert e.value.miesto == "pole kod"


def test_kontrola_pusti_bezny_text_a_odtlacok_v_poli(svet):
    text = ("V januári sa hlas po aktualizácii 2027.1.0 spomalil. Email neposielame, mozog beží.\n"
            "Pozri kardea_kanal.py a krok 08-hlas, emócie bokom.")
    svet.kanal.navrhni("navrh.novy", {"subject": "x", "params": VZORKY["navrh.novy", "params"], "text": text})
    telefon = "0905" + "123456" + "0905" + "123456"
    svet.navrh("balik.ponuka", odtlacok=(telefon * 4)[:64])
    with pytest.raises(kka.ChybaKanala):
        svet.navrh("navrh.novy", nazov=telefon[:10])


def test_priezvisko_podobne_menu_akcie_nezablokuje_navrh(svet):
    osoba = svet.profil.osoby[0]
    svet.profil = replace(svet.profil, osoby=(replace(osoba, meno="Nový", oslovenie="Nový"),))
    svet.restart()
    svet.navrh("navrh.novy")
    with pytest.raises(kka.ChybaKanala):
        svet.navrh("navrh.novy", nazov="Pre Nového")


def test_bez_kontroly_udajov_nic_neodide(svet, tmp_path):
    svet.nastavenie = kka.Nastavenie(DOM, (), str(tmp_path / "chyba.py"))
    svet.restart()
    with pytest.raises(kka.ChybaKanala):
        svet.navrh()


# --- odosielanie a chyby -------------------------------------------------------------------------


def test_strata_odpovede_po_prijati_a_restart(svet):
    id = svet.navrh()
    svet.redimo.strat_odpoved = "/messages"
    assert svet.odosli() == {"id": id, "chyba": "nedostupne"}
    svet.restart()
    assert svet.odosli()["stav"] == "odoslana"
    assert svet.redimo.obalky[0] == svet.redimo.obalky[1] and len(svet.redimo.prijate) == 1


def test_strata_odpovede_pri_zalozeni_vlakna(svet):
    svet.navrh()
    svet.redimo.strat_odpoved = "/threads"
    assert svet.odosli()["chyba"] == "nedostupne" and svet.prud["dalsie_seq"] == 1
    assert svet.odosli()["stav"] == "odoslana" and len(svet.redimo.vlakna) == 1


def test_503_opakuje_s_odstupom_do_15_minut(svet):
    svet.navrh()
    svet.redimo.odpovede = [None] + [svet.redimo.chyba(503, "unavailable")] * 40
    casy = []
    for _ in range(400):
        svet.posun(10)
        pred = len(svet.redimo.obalky)
        svet.kanal.odosli_dalsiu()
        if len(svet.redimo.obalky) > pred:
            casy.append(svet.cas)
    odstupy = [(b - a).total_seconds() for a, b in zip(casy, casy[1:])]
    assert odstupy[:5] == [30, 60, 120, 240, 480] and set(odstupy[5:]) == {900}
    assert len({o["id"] for o in svet.redimo.obalky}) == 1 and svet.hlasenia == []


NEPOVIE = (422, b'{"error": "params_invalid"}')     # Redimo, ktoré na otázku o čísle nepovie, aké čaká


def test_po_obnove_dom_nepodpise_nove_znenie_pod_cislom_ktore_uz_podpisal(svet):
    odosli_spravy(svet, 2)
    zaloha = svet.zalohuj()
    odosli_spravy(svet, 2)
    svet.obnov(zaloha)
    assert svet.kanal.over_odoslane()                      # poslednú známu správu Redimo má, o obnove to nepovie nič
    assert svet.prud["dalsie_seq"] == 3 and svet.hlasenia == []
    svet.redimo.obalky.clear()
    id = svet.navrh()
    assert svet.odosli() == {"id": id, "stav": "odoslana", "seq": 5}
    assert [o["seq"] for o in svet.redimo.obalky] == [5] and svet.hlasenia == [kka.T_OBNOVA]
    skuska = svet.redimo.skusky_cisla[-1]
    assert skuska["body"]["action"] == "ping" and skuska["id"] != id and proto._podpis_sedi(skuska, PAR_DOMOV.jwk)
    assert set(skuska) == proto.POLIA_OBALKY and svet.prud["dalsie_seq"] == 6


def test_na_cislo_sa_pyta_raz_po_spusteni_a_ked_sa_databaza_vrati_pod_beziacou_sluzbou(svet):
    odosli_spravy(svet, 2)
    assert len(svet.redimo.skusky_cisla) == 1
    zaloha = svet.zalohuj()
    odosli_spravy(svet, 1)
    zaloha.backup(svet.db.conn.c)                          # program beží ďalej
    svet.redimo.obalky.clear()
    svet.navrh()
    assert svet.odosli()["seq"] == 4 and [o["seq"] for o in svet.redimo.obalky] == [4]
    assert len(svet.redimo.skusky_cisla) == 2


def test_kym_redimo_cislo_nepovie_pre_vypadok_nic_sa_nepodpise(svet):
    id = svet.navrh()
    svet.redimo.ocakavane, svet.redimo.odpoved_cisla = 9, (503, b"")
    assert svet.odosli() == {"id": id, "chyba": "http_503"}
    assert svet.sprava(id)["obalka"] is None and svet.redimo.obalky == [] and svet.prud["dalsie_seq"] == 1
    svet.redimo.odpoved_cisla = None
    assert svet.odosli()["seq"] == 9


def test_prevzatie_cisla_pred_spravou_je_jedna_transakcia(svet, monkeypatch):
    svet.navrh()
    svet.redimo.ocakavane = 9

    def pad(*a):
        raise RuntimeError("pád programu")
    with monkeypatch.context() as m:
        m.setattr(svet.kanal, "upozorni", pad)
        with pytest.raises(RuntimeError):
            svet.odosli()
    assert svet.prud["dalsie_seq"] == 1
    assert svet.odosli()["seq"] == 9 and svet.hlasenia == [kka.T_OBNOVA]


def test_obnova_zo_zalohy_prevezme_cislo_bez_noveho_schvalenia(svet):
    id = svet.navrh()
    svet.redimo.ocakavane, svet.redimo.odpoved_cisla = 9, NEPOVIE
    assert svet.odosli() == {"id": id, "stav": "odosiela", "seq": 9, "chyba": "seq_conflict"}
    assert svet.prud["dalsie_seq"] == 10 and svet.sprava(id)["obalka"] is None
    assert svet.odosli()["stav"] == "odoslana"
    stara, nova = svet.redimo.obalky
    assert stara["id"] == nova["id"] == id and nova["seq"] == 9
    assert nova["ts"] == svet.cas.isoformat()  # podpísaná až tesne pred odoslaním
    svet.navrh()
    assert svet.odosli()["seq"] == 10
    assert svet.hlasenia == [kka.T_OBNOVA]


def test_prevzatie_cisla_je_jedna_transakcia(svet, monkeypatch):
    id = svet.navrh()
    svet.redimo.ocakavane, svet.redimo.odpoved_cisla = 9, NEPOVIE
    povodne = svet.kanal.upozorni

    def pad(*a):
        raise RuntimeError("pád programu")
    monkeypatch.setattr(svet.kanal, "upozorni", pad)
    with pytest.raises(RuntimeError):
        svet.odosli()
    assert svet.prud["dalsie_seq"] == 2 and json.loads(svet.sprava(id)["obalka"])["seq"] == 1
    monkeypatch.setattr(svet.kanal, "upozorni", povodne)
    svet.odosli()
    assert svet.odosli()["seq"] == 9


def test_sprava_odoslana_uz_pred_obnovou_neodide_druhykrat(svet):
    id = svet.navrh()
    # Stav pred obnovou: druhá strana už má túto správu aj ďalšie po nej.
    svet.redimo.prijate[id] = "obálka spred obnovy"
    svet.redimo.ocakavane = 5
    assert svet.odosli() == {"id": id, "stav": "odoslana"}
    svet.navrh()
    assert svet.odosli()["stav"] == "odoslana" and svet.redimo.ocakavane == 6


def test_cislo_pred_najstarsou_ulozenou_zastavi_rad_a_pokracuj_ho_spusti(svet):
    svet.db.zmen("UPDATE kanal_prud SET dalsie_seq=5")
    svet.redimo.ocakavane = 5
    svet.navrh(), svet.odosli()
    id = svet.navrh()
    svet.redimo.ocakavane = 4
    svet.odosli()
    svet.restart()
    pocet = len(svet.redimo.volania)
    assert svet.odosli() == {"chyba": "zastavene"} and len(svet.redimo.volania) == pocet
    assert svet.hlasenia == [kka.T_STARSIE_REDIMO] and kka.T_STARSIE_REDIMO.count(".") == 1
    svet.redimo.ocakavane = 6
    assert svet.kanal.pokracuj() == {"id": id, "stav": "odoslana", "seq": 6}
    assert svet.kanal.pokracuj() is None


def test_obnova_zo_starej_zalohy_neposle_odoslanu_spravu_druhykrat(svet):
    prva = svet.navrh()
    svet.posun(1)
    druha = svet.navrh()
    zaloha = svet.zalohuj()
    svet.redimo.odpovede = [None, svet.redimo.chyba(422, "ts_out_of_window")]
    svet.odosli(), svet.odosli()  # po zálohe sa prvá podpísala znova a odišla
    assert list(svet.redimo.prijate) == [prva]
    svet.obnov(zaloha)
    assert svet.odosli() == {"id": prva, "stav": "odoslana"}
    assert svet.odosli() == {"id": druha, "stav": "odoslana", "seq": 2}
    assert list(svet.redimo.prijate) == [prva, druha] and svet.hlasenia == [kka.T_OBNOVA]


def test_rozrobena_obalka_ide_po_restarte_ta_ista_kym_nie_je_stara(svet):
    id = svet.navrh()
    svet.redimo.odpovede = [None, kka.ChybaKanala("nedostupne", "x")]
    svet.odosli()
    svet.posun(3600)
    svet.restart()
    svet.redimo.odpovede = [svet.redimo.chyba(422, "ts_out_of_window")]
    svet.odosli()
    assert svet.odosli()["stav"] == "odoslana"
    a, b, c = svet.redimo.obalky
    assert a == b and c["id"] == id and c["seq"] == a["seq"] and c["ts"] == svet.cas.isoformat()
    assert svet.hlasenia == []


@pytest.mark.parametrize("kod, error", [
    (422, "signature_invalid"), (422, "body_hash_mismatch"), (422, "key_invalid"),
    (507, "storage_full"), (409, "seq_conflict"), (400, "nieco_nove")])
def test_chyby_ktore_zastavia_rad(svet, kod, error):
    id = svet.navrh()
    svet.redimo.odpovede = [None, svet.redimo.chyba(kod, error)]
    svet.odosli()
    assert svet.prud["zastavene"] == error and svet.sprava(id)["stav"] == "odosiela"
    assert svet.hlasenia == [kka.T_ZASTAVENE]


@pytest.mark.parametrize("kod, error, dovod, text", [
    (422, "params_invalid", "params_invalid: modul", kka.T_NEPRIJATA),
    (422, "dlp_rejected", "dlp_rejected: modul", kka.T_OSOBNY_UDAJ),
    (422, "action_unknown", "action_unknown: modul", kka.T_NEPRIJATA),
    (413, "too_large", "too_large: modul", kka.T_NEPRIJATA)])
def test_odmietnuta_sprava_prenecha_cislo_dalsej(svet, kod, error, dovod, text):
    id = svet.navrh()
    svet.redimo.odpovede = [None, svet.redimo.chyba(kod, error, field="modul", rules=["x"])]
    assert svet.odosli() == {"id": id, "stav": "odmietnuta", "chyba": dovod}
    svet.navrh()
    assert svet.odosli()["seq"] == 1 and svet.hlasenia == [text]


def zakladania(svet):
    return [telo["slug"] for _, cesta, telo in svet.redimo.volania if cesta.endswith("/threads")]


def test_uzavrete_vlakno_dostane_novy_slug(svet):
    id = svet.navrh("podpora.otazka")
    svet.redimo.odpovede = [None, svet.redimo.chyba(409, "thread_closed")]
    svet.odosli()
    svet.restart()
    assert svet.odosli()["stav"] == "odoslana"
    a, b = svet.redimo.obalky
    assert a["id"] == b["id"] == id and a["seq"] == b["seq"] == 1 and a["body"] == b["body"]
    assert a["thread"] != b["thread"] and len(set(zakladania(svet))) == 2 and svet.hlasenia == []


@pytest.mark.parametrize("akcia", ["stav.technicky", "vydanie.vysledok", "ping"])
def test_uzavrete_stale_vlakno_zastavi_rad(svet, akcia):
    svet.navrh(akcia)
    svet.redimo.odpovede = [None, svet.redimo.chyba(409, "thread_closed")]
    svet.odosli(), svet.odosli()
    assert svet.prud["zastavene"] == "thread_closed" and svet.hlasenia == [kka.T_ZASTAVENE]
    assert len(svet.redimo.obalky) == 1 and len(zakladania(svet)) == 1


@pytest.mark.parametrize("akcia", ["podpora.otazka", "stav.technicky"])
def test_nezname_vlakno_sa_zalozi_to_iste_znova(svet, akcia):
    id = svet.navrh(akcia)
    svet.redimo.odpovede = [None, svet.redimo.chyba(422, "thread_unknown")]
    svet.odosli()
    svet.redimo.vlakna.clear()
    svet.restart()
    assert svet.odosli()["stav"] == "odoslana"
    a, b = svet.redimo.obalky
    assert a["id"] == b["id"] == id and a["seq"] == b["seq"] == 1 and a["thread"] != b["thread"]
    prve, druhe = zakladania(svet)
    assert prve == druhe == svet.sprava(id)["vlakno"] and svet.hlasenia == []


@pytest.mark.parametrize("kod, error", [(409, "thread_closed"), (422, "thread_unknown")])
def test_vlakno_sa_meni_najviac_raz_aj_cez_inu_chybu(svet, kod, error):
    svet.navrh("podpora.otazka")
    vlakno = svet.redimo.chyba(kod, error)
    svet.redimo.odpovede = [None, vlakno, None, svet.redimo.chyba(422, "ts_out_of_window"), vlakno]
    svet.odosli(), svet.odosli(), svet.odosli()
    assert svet.prud["zastavene"] == error and len(svet.redimo.obalky) == 3


def test_po_pokracuj_smie_vlakno_vymenit_znova(svet):
    svet.navrh("podpora.otazka")
    zavrete = svet.redimo.chyba(409, "thread_closed")
    svet.redimo.odpovede = [None, zavrete, None, zavrete]
    svet.odosli(), svet.odosli()
    svet.redimo.odpovede = [zavrete]
    assert svet.kanal.pokracuj()["chyba"] == "thread_closed" and svet.prud["zastavene"] is None
    assert svet.odosli()["stav"] == "odoslana"


@pytest.mark.parametrize("kde, chyba, slug", [
    ("cudzie", "thread_closed", "stav"), ("cudzie", "thread_unknown", "stav"),
    ("podpora", "thread_closed", "stav"), ("podpora", "thread_unknown", "podpora"),
    ("stav", "thread_closed", None)])
def test_odpoved_na_ping_a_chyba_vlakna(svet, kde, chyba, slug):
    vlakno = VLAKNO
    if kde != "cudzie":
        svet.navrh("podpora.otazka" if kde == "podpora" else "stav.technicky"), svet.odosli()
        vlakno = svet.redimo.obalky[0]["thread"]
    svet.prijmi(od_redima(1, "ping", thread=vlakno))
    svet.redimo.odpovede = [svet.redimo.chyba(409, chyba)]
    svet.odosli()
    if slug is None:
        assert svet.prud["zastavene"] == chyba
        return
    assert svet.odosli()["stav"] == "odoslana"
    r = svet.db.jeden("SELECT * FROM kanal_odchadzajuce WHERE akcia='ping'")
    assert r["vlakno"].split("-")[0] == slug and svet.redimo.obalky[-1]["id"] == r["id"]
    if kde == "podpora" and chyba == "thread_unknown":
        assert zakladania(svet) == [r["vlakno"]] * 2


def test_uzavrete_vlakno_druhykrat_zastavi_rad(svet):
    svet.navrh("podpora.otazka")
    zavrete = svet.redimo.chyba(409, "thread_closed")
    svet.redimo.odpovede = [None, zavrete, None, zavrete]
    svet.odosli(), svet.odosli()
    assert svet.prud["zastavene"] == "thread_closed"


def test_neodoslane_doplnenie_prejde_do_noveho_vlakna(svet):
    prva = svet.navrh("podpora.otazka")
    druha = svet.navrh("podpora.otazka", vlakno=svet.sprava(prva)["vlakno"])
    svet.redimo.odpovede = [None, svet.redimo.chyba(409, "thread_closed")]
    for _ in range(3):
        svet.odosli()
    assert svet.sprava(prva)["vlakno"] == svet.sprava(druha)["vlakno"]
    assert svet.redimo.obalky[1]["thread"] == svet.redimo.obalky[2]["thread"]


def test_zle_hodiny_podpise_nanovo_a_povie_az_druhykrat(svet):
    svet.navrh()
    zle = svet.redimo.chyba(422, "ts_out_of_window")
    svet.redimo.odpovede = [None, zle, zle]
    svet.odosli()
    assert svet.hlasenia == []
    svet.odosli()
    assert svet.hlasenia == [kka.T_HODINY]
    assert svet.odosli()["stav"] == "odoslana"
    a, b, c = svet.redimo.obalky
    assert a["id"] == b["id"] == c["id"] and a["ts"] < b["ts"] < c["ts"]
    assert {o["seq"] for o in (a, b, c)} == {1}
    assert c["ts"] == svet.cas.isoformat()  # podpísané až tesne pred odoslaním


def test_403_povie_raz_a_po_naprave_moze_znova(svet):
    svet.navrh()
    svet.redimo.odpovede = [svet.redimo.chyba(403, "paused")] * 3
    for _ in range(3):
        svet.posun(900)
        assert svet.kanal.odosli_dalsiu()["chyba"] == "http_403"
        svet.prijmi()  # fungujúca schránka upozornenie nesmie zopakovať
    assert svet.hlasenia == [kka.T_PRISTUP]
    svet.posun(900)
    assert svet.kanal.odosli_dalsiu()["stav"] == "odoslana"
    svet.navrh()
    svet.redimo.odpovede = [svet.redimo.chyba(404, "not_found")]
    svet.odosli()
    assert svet.hlasenia == [kka.T_PRISTUP] * 2


def test_429_pocka_podla_retry_after(svet):
    svet.navrh()
    svet.redimo.odpovede = [None, svet.redimo.chyba(429, "rate_limited", retry_after=2000)]
    svet.odosli()
    svet.posun(1999)
    assert svet.kanal.odosli_dalsiu() == {"chyba": "caka"}
    svet.posun(1)
    assert svet.kanal.odosli_dalsiu()["stav"] == "odoslana"


def test_posun_hodin_dozadu_nezastavi_odosielanie(svet):
    svet.navrh()
    svet.redimo.odpovede = [svet.redimo.chyba(503, "unavailable")]
    svet.odosli()
    svet.posun(-86400)
    assert svet.kanal.odosli_dalsiu()["stav"] == "odoslana"


# --- obnova Redima zo zálohy ---------------------------------------------------------------------


def odosli_spravy(svet, pocet):
    """Schválené otázky v jednom vlákne, odoslané po jednej; vráti ich id."""
    ids = []
    for _ in range(pocet):
        ids.append(svet.navrh("podpora.otazka", svet.sprava(ids[0])["vlakno"] if ids else None))
        assert svet.odosli()["stav"] == "odoslana"
    return ids


def do_konca(svet):
    """Odosiela, kým je čo; každý krok po reštarte programu."""
    for _ in range(30):
        svet.restart()
        if svet.odosli() is None:
            return
    raise AssertionError("rad sa nevyprázdnil")


def cisla(svet):
    return {id: o["seq"] for id, o in svet.redimo.prijate.items()}


def test_obnova_redima_posle_ulozene_spravy_znova_a_nove_pockaju(svet):
    a, b, c = odosli_spravy(svet, 3)
    povodne = {o["id"]: o for o in svet.redimo.obalky}
    svet.redimo.obnov(2)
    svet.posun(86400)
    d = svet.navrh()
    svet.posun(1)
    e = svet.navrh("stav.technicky")
    assert svet.odosli() == {"id": d, "stav": "odosiela", "seq": 4, "chyba": "seq_conflict"}
    svet.redimo.obalky.clear()
    svet.restart()
    assert svet.odosli() == {"id": b, "stav": "odoslana", "seq": 2}
    znova = svet.redimo.obalky[0]
    assert znova["ts"] == svet.cas.isoformat() and proto._podpis_sedi(znova, PAR_DOMOV.jwk)
    assert {k for k in znova if znova[k] != povodne[b][k]} == {"ts", "sig"}
    assert svet.hlasenia == [] and svet.prud["zosuladit_do"] == 4
    do_konca(svet)
    assert cisla(svet) == {a: 1, b: 2, c: 3, d: 4, e: 5} and len(svet.redimo.obalky) == 4
    assert svet.hlasenia == [kka.T_ZOSULADENE] and svet.prud["zosuladit_do"] is None
    assert svet.prud["dalsie_seq"] == 6


def test_ticha_domacnost_zisti_stratu_otazky_sama(svet):
    """Redimo sa vráti k zálohe a domácnosť už nič neposiela. Bez denného overenia by na odpoveď čakala navždy."""
    a, b = odosli_spravy(svet, 2)
    svet.kanal.cyklus()
    pred = len(svet.redimo.obalky)
    svet.posun(86401)
    svet.kanal.cyklus()                                    # správu má: len potvrdí, nič sa nezmení a človek nič nepočuje
    assert len(svet.redimo.obalky) == pred + 1 and svet.prud["zosuladit_do"] is None and svet.hlasenia == []
    svet.kanal.cyklus()
    svet.posun(3600)
    svet.kanal.cyklus()
    assert len(svet.redimo.obalky) == pred + 1              # raz za deň
    svet.redimo.obnov(2)
    svet.posun(86401)
    svet.redimo.odpovede = [svet.redimo.chyba(422, "ts_out_of_window")]     # skutočná brána starú obálku novej správy neprijme
    svet.kanal.cyklus()
    do_konca(svet)
    assert b in {o["id"] for o in svet.redimo.prijate.values()} and cisla(svet)[b] == 2 and svet.hlasenia == [kka.T_ZOSULADENE]


@pytest.mark.parametrize("vzorka", OBNOVA["po_obnove_druhej_strany"], ids=lambda v: v["nazov"])
def test_spolocne_vzorky_opatovneho_poslania(svet, vzorka):
    odosli_spravy(svet, vzorka["nase_seq"] - 1)
    povodne = {o["seq"]: o["id"] for o in svet.redimo.obalky}
    for seq in set(povodne) - set(vzorka["ulozene"]):
        svet.db.zmen("DELETE FROM kanal_odchadzajuce WHERE seq=%s", seq)
    od = vzorka["odpoved"]["expected_seq"]
    svet.redimo.obnov(od)
    nova = svet.navrh()
    if not vzorka["poslat_znova"]:
        svet.odosli()
        assert svet.odosli() == {"chyba": "zastavene"} and svet.hlasenia == [kka.T_STARSIE_REDIMO]
        return
    do_konca(svet)
    znova = {o["seq"]: o for o in svet.redimo.prijate.values() if o["seq"] >= od}
    assert list(znova) == [*vzorka["poslat_znova"], vzorka["nase_seq"]]
    for seq in vzorka["poslat_znova"]:
        ping = seq in vzorka["obsadit_ping"]
        assert (znova[seq]["id"] != povodne[seq]) is ping
        assert (znova[seq]["body"]["action"] == "ping") is ping
    assert znova[vzorka["nase_seq"]]["id"] == nova and svet.hlasenia == [kka.T_ZOSULADENE]


def test_zmeneny_alebo_odmietnuty_text_nahradi_ping(svet):
    a, b, c = odosli_spravy(svet, 3)
    svet.db.zmen("UPDATE kanal_odchadzajuce SET telo='{}' WHERE id=%s", a)  # text niekto vymazal
    svet.redimo.obnov(1)
    d = svet.navrh()
    svet.odosli()
    assert svet.odosli() == {"id": a, "chyba": "zmenene_po_schvaleni"}
    svet.odosli()
    svet.redimo.odpovede = [svet.redimo.chyba(422, "dlp_rejected")]  # filter medzitým sprísnel
    assert svet.odosli()["stav"] == "odmietnuta"
    do_konca(svet)
    prijate = list(svet.redimo.prijate.values())
    assert [o["body"]["action"] for o in prijate] == ["ping", "ping", "podpora.otazka", "navrh.novy"]
    assert [o["id"] for o in prijate[2:]] == [c, d] and not {a, b} & set(svet.redimo.prijate)
    assert svet.hlasenia == [kka.T_OSOBNY_UDAJ, kka.T_ZOSULADENE]
    assert svet.sprava(a)["stav"] == "odoslana"  # vymazaný text sa nestane novým návrhom


def test_odmietnuty_ping_na_obsadenie_cisla_zastavi_rad(svet):
    odosli_spravy(svet, 2)
    svet.db.zmen("DELETE FROM kanal_odchadzajuce WHERE seq=2")
    svet.redimo.obnov(2)
    svet.navrh(), svet.odosli()
    svet.redimo.odpovede = [None, svet.redimo.chyba(422, "action_unknown")]
    svet.odosli()
    assert svet.prud["zastavene"] == "action_unknown" and svet.hlasenia == [kka.T_ZASTAVENE]


@pytest.mark.parametrize("nanovo", [False, True])
def test_prerusenie_uprostred_opatovneho_posielania(svet, nanovo):
    ids = odosli_spravy(svet, 3)
    svet.redimo.obnov(1)
    ids.append(svet.navrh())
    svet.odosli()
    svet.redimo.strat_odpoved = "/messages"
    assert svet.odosli() == {"id": ids[0], "chyba": "nedostupne"}
    svet.restart()
    if nanovo:  # iný podpis tej istej správy vráti 409 duplicate_conflict namiesto 200
        svet.db.zmen("UPDATE kanal_odchadzajuce SET obalka=NULL WHERE seq=1")
    assert svet.odosli() == {"id": ids[0], "stav": "odoslana", "seq": 1}
    do_konca(svet)
    assert cisla(svet) == dict(zip(ids, (1, 2, 3, 4))) and svet.hlasenia == [kka.T_ZOSULADENE]


def test_druha_obnova_pocas_prvej(svet):
    ids = odosli_spravy(svet, 4)
    svet.redimo.obnov(3)
    ids.append(svet.navrh())
    svet.odosli()
    assert svet.odosli()["seq"] == 3
    svet.redimo.obnov(2)
    assert svet.odosli() == {"id": ids[3], "stav": "odosiela", "seq": 4, "chyba": "seq_conflict"}
    do_konca(svet)
    assert cisla(svet) == dict(zip(ids, (1, 2, 3, 4, 5)))
    assert svet.hlasenia == [kka.T_ZOSULADENE] and svet.prud["dalsie_seq"] == 6


def test_zaznam_o_obnove_je_jedna_transakcia(svet, monkeypatch):
    odosli_spravy(svet, 2)
    svet.db.zmen("DELETE FROM kanal_odchadzajuce WHERE seq=2")
    svet.redimo.obnov(2)
    svet.navrh()

    def pad(*a):
        raise RuntimeError("pád programu")
    monkeypatch.setattr(svet.kanal, "_zapis_spravu", pad)
    with pytest.raises(RuntimeError):
        svet.odosli()
    assert svet.prud["zosuladit_do"] is None
    do_konca(svet)
    assert list(cisla(svet).values()) == [1, 2, 3]


def test_429_uprostred_opatovneho_posielania(svet):
    ids = odosli_spravy(svet, 3)
    svet.redimo.obnov(1)
    ids.append(svet.navrh())
    svet.odosli(), svet.odosli()
    svet.redimo.odpovede = [svet.redimo.chyba(429, "rate_limited", retry_after=5000)]
    assert svet.odosli() == {"id": ids[1], "chyba": "http_429"}
    svet.posun(4999)
    assert svet.kanal.odosli_dalsiu() == {"chyba": "caka"}
    svet.posun(1)
    assert svet.kanal.odosli_dalsiu() == {"id": ids[1], "stav": "odoslana", "seq": 2}
    do_konca(svet)
    assert cisla(svet) == dict(zip(ids, (1, 2, 3, 4)))


def test_limity_platia_aj_pri_opatovnom_posielani_okrem_stavu(svet):
    for _ in range(2):
        svet.navrh("stav.technicky"), svet.odosli()
        svet.posun(3600)
    odosli_spravy(svet, 30)
    svet.redimo.obnov(1)
    svet.posun(3600)
    svet.navrh(), svet.odosli()
    for _ in range(32):
        svet.posun(1)
        svet.kanal.odosli_dalsiu()
    assert len(svet.redimo.prijate) == 30  # oba technické stavy hneď za sebou, limit správ platí
    assert svet.odosli()["chyba"] == "limit"
    svet.posun(3600)
    do_konca(svet)
    assert len(svet.redimo.prijate) == 33


def test_obnova_zalohy_na_oboch_stranach_naraz(svet):
    a, b = odosli_spravy(svet, 2)
    svet.prijmi(od_redima(1))
    zaloha = svet.zalohuj()
    prijata = od_redima(2, "podpora.odpoved")
    svet.prijmi(prijata)
    odosli_spravy(svet, 2)
    svet.obnov(zaloha)  # domácnosť zabudla správy 3 a 4, Redimo aj správu 2
    svet.redimo.obnov(2)
    pred = len(svet.hlasenia)
    c = svet.navrh()
    svet.prijmi(prijata)
    do_konca(svet)
    assert cisla(svet) == {a: 1, b: 2, c: 3} and svet.prud["posledne_prijate"] == 2
    assert svet.hlasenia[pred:] == [kka.T_ODPOVED, kka.T_ZOSULADENE]


def test_vyssie_cislo_uprostred_nestrati_ziadnu_spravu(svet):
    """Človek v Redime medzitým posunul číslovanie: zvyšok ide pod vyššími číslami, id ostáva."""
    ids = odosli_spravy(svet, 3)
    svet.redimo.obnov(1)
    ids.append(svet.navrh())
    svet.odosli(), svet.odosli()
    svet.redimo.ocakavane = 3
    svet.odosli()
    do_konca(svet)
    assert cisla(svet) == dict(zip(ids, (1, 3, 4, 5))) and svet.prud["dalsie_seq"] == 6
    assert svet.hlasenia == [kka.T_ZOSULADENE]


def test_stratene_vlakno_sa_zalozi_znova_aj_pri_plnom_limite_vlakien(svet):
    a, b = odosli_spravy(svet, 2)
    for i in range(19):  # s vláknom otázok ich je dnes 20
        svet.db.zmen("INSERT INTO kanal_vlakna (slug, id, predmet, druh, zalozene) VALUES (%s,%s,'x','x',%s)",
                     f"navrh-{i}", VLAKNO, kka._cas(svet.cas))
    slug = svet.sprava(a)["vlakno"]
    c = svet.navrh("podpora.otazka", slug)
    svet.redimo.obnov(1)
    svet.redimo.vlakna.clear()
    svet.odosli()
    svet.redimo.odpovede = [svet.redimo.chyba(422, "thread_unknown")]
    svet.odosli()
    do_konca(svet)
    assert cisla(svet) == {a: 1, b: 2, c: 3} and set(zakladania(svet)) == {slug}
    assert {o["thread"] for o in svet.redimo.prijate.values()} == set(svet.redimo.vlakna.values())


def test_odoslane_spravy_vydrzia_35_dni(svet):
    id, = odosli_spravy(svet, 1)
    telo = svet.sprava(id)["telo"]
    for _ in range(35):
        svet.posun(86400)
        svet.kanal.cyklus()
    svet.redimo.obnov(1)
    svet.navrh()
    do_konca(svet)
    assert proto.canonical(svet.redimo.prijate[id]["body"]).decode() == telo


def test_odpoved_na_neznamu_spravu_caka_s_odstupom_a_po_hodine_povie_raz(svet):
    svet.prijmi(od_redima(1, "ping"))
    svet.posun(1)  # odpoveď na ping je staršia, preto ide prvá
    dalsia, casy = svet.navrh(), []
    for _ in range(600):
        svet.redimo.odpovede = [svet.redimo.chyba(422, "reply_invalid")]
        svet.posun(10)
        pred = len(svet.redimo.obalky)
        svet.kanal.odosli_dalsiu()
        if len(svet.redimo.obalky) > pred:
            casy.append(svet.cas)
            po_hodine = svet.cas - casy[0] >= timedelta(hours=1)
            assert svet.hlasenia == ([kka.T_CAKA_ODPOVED] if po_hodine else [])
    odstupy = [(b - a).total_seconds() for a, b in zip(casy, casy[1:])]
    assert odstupy[:5] == [30, 60, 120, 240, 480] and set(odstupy[5:]) == {900}
    assert {(o["type"], o["seq"]) for o in svet.redimo.obalky} == {("response", 1)}
    assert len({o["id"] for o in svet.redimo.obalky}) == 1
    svet.redimo.odpovede = []
    svet.posun(900)
    assert svet.kanal.odosli_dalsiu()["seq"] == 1 and svet.redimo.obalky[-1]["ts"] == svet.cas.isoformat()
    assert svet.odosli() == {"id": dalsia, "stav": "odoslana", "seq": 2}


# --- limity ----------------------------------------------------------------------------------------


def test_limit_30_sprav_za_hodinu_prezije_restart(svet):
    prve = svet.navrh("podpora.otazka")
    for _ in range(31):
        svet.navrh("podpora.otazka", vlakno=svet.sprava(prve)["vlakno"])
    for _ in range(32):
        svet.posun(1)
        svet.kanal.odosli_dalsiu()
        svet.restart()
    assert len(svet.redimo.prijate) == 30
    svet.posun(3601)
    assert svet.kanal.odosli_dalsiu()["stav"] == "odoslana"


def test_limit_stavu_nezdrzi_ine_spravy(svet):
    svet.navrh("stav.technicky"), svet.odosli()
    druhy = svet.navrh("stav.technicky")
    svet.posun(5)
    otazka = svet.navrh("podpora.otazka")
    assert svet.odosli()["id"] == otazka and svet.odosli() is None
    svet.posun(3600)
    assert svet.odosli()["id"] == druhy


def test_limit_20_vlakien_za_den(svet):
    for i in range(21):
        svet.navrh()
        svet.posun(200)
        svet.kanal.odosli_dalsiu()
    assert len(svet.redimo.vlakna) == 20
    svet.posun(86401)
    assert svet.kanal.odosli_dalsiu()["stav"] == "odoslana"


def test_limit_pokusov_a_sprav_za_den(svet):
    svet.navrh()
    for _ in range(239):
        svet.kanal._zapis_pokus("odoslanie")
    assert svet.odosli()["chyba"] == "limit" and len(svet.redimo.volania) == 1  # vlákno áno, správa už nie
    assert svet.db.jeden("SELECT obalka FROM kanal_odchadzajuce")["obalka"] is None
    svet.posun(3601)
    assert svet.odosli()["stav"] == "odoslana"
    assert svet.redimo.obalky[0]["ts"] == svet.cas.isoformat()
    svet.navrh()
    for i in range(199):
        svet.db.zmen("INSERT INTO kanal_prijate (id,seq,akcia,telo,vlakno,stav,obsah_sha256,prijate)"
                     " VALUES (%s,%s,'ping','{}',%s,'spracovana','x',%s)", str(i), i, VLAKNO, kka._cas(svet.cas))
    assert svet.odosli() is None


def test_schranka_najviac_raz_za_10_sekund_aj_po_restarte(svet):
    svet.kanal.prijmi()
    svet.restart()
    svet.posun(9)
    assert svet.kanal.prijmi() == {"chyba": "caka"}
    svet.posun(2)
    assert "spravy" in svet.kanal.prijmi() and len(svet.redimo.volania) == 2


# --- prijatie ----------------------------------------------------------------------------------------


def test_prijatie_ulozi_potvrdi_na_delivery_id_a_nepouzije_meta(svet):
    o = od_redima(1, "podpora.odpoved")
    svet.redimo.viac = True
    v = svet.prijmi(o)
    assert v == {"spravy": [{"id": o["id"], "vysledok": "nova", "seq": 1}], "viac": True}
    assert svet.redimo.potvrdenia == [(f"d-{o['id']}", {"state": "delivered"})]
    r = svet.db.jeden("SELECT * FROM kanal_prijate")
    assert (r["stav"], r["akcia"], r["odpoved_na"], r["vlakno"]) == ("spracovana", "podpora.odpoved", VLAKNO, VLAKNO)
    assert svet.hlasenia == [kka.T_ODPOVED] and "Rada." not in " ".join(svet.hlasenia)


def test_potvrdenie_az_po_ulozeni_a_restart_medzi_nimi(svet, monkeypatch):
    o = od_redima(1)
    svet.prijmi()  # kľúče Redima sú už overené, ďalej ide len o uloženie správy
    monkeypatch.setattr(svet.db, "transakcia", lambda: (_ for _ in ()).throw(RuntimeError("tajny obsah")))
    v = svet.prijmi(o)
    assert v["spravy"] == [{"vysledok": "chyba", "dovod": "RuntimeError"}] and svet.redimo.potvrdenia == []
    monkeypatch.undo()
    svet.redimo.strat_odpoved = "/receipts"
    svet.prijmi(o)  # uložená, odpoveď na potvrdenie sa stratila
    svet.restart()
    assert svet.prijmi(o)["spravy"][0]["vysledok"] == "zname"
    assert svet.redimo.potvrdenia == [(f"d-{o['id']}", {"state": "delivered"})]
    assert svet.db.jeden("SELECT COUNT(*) AS n FROM kanal_prijate")["n"] == 1
    assert len(svet.hlasenia) == 1


def test_chyba_jednej_spravy_nezastavi_ostatne(svet):
    zla = {**od_redima(1), "seq": 1.5}
    podvrh = {**od_redima(1), "body": {}}
    zle_telo = od_redima(1, body={"subject": "x"})
    dobra = od_redima(2)
    v = svet.prijmi("nezmysel", zla, podvrh, zle_telo, dobra)
    assert [s.get("dovod") for s in v["spravy"]] == ["schema", "schema", "body_hash", "schema", None]
    assert [p[1].get("reason_code", "delivered") for p in svet.redimo.potvrdenia] == [
        "schema", "schema", "body_hash", "schema", "delivered"]
    assert svet.prud["posledne_prijate"] == 2  # číslo zlého tela sa spotrebovalo
    svet.prijmi(zle_telo)
    assert svet.redimo.potvrdenia[0][1] == {"state": "rejected", "reason_code": "schema"}


def test_duplicitny_kluc_v_jednej_sprave_nezastavi_davku(svet, monkeypatch):
    dobra = od_redima(1)
    svet.redimo.posli(dobra)
    text = json.dumps({"deliveries": svet.redimo.schranka, "more": False})
    text = text.replace('"deliveries": [', '"deliveries": [{"delivery_id": "d-1", "envelope": {"a": 1, "a": 2}}, ')
    monkeypatch.setattr(svet.redimo, "_vybav", lambda cesta, telo: (200, text.encode()))
    assert [s["vysledok"] for s in svet.kanal.prijmi()["spravy"]] == ["odmietnuta", "nova"]


def test_neznamy_kluc_sa_nepotvrdi_a_povie_raz(svet):
    o = od_redima(1, par=PAR_DOMOV)
    svet.prijmi(o), svet.prijmi(o)
    assert svet.redimo.potvrdenia == [] and svet.hlasenia == [kka.T_NEZNAMY_KLUC]
    assert svet.db.riadky("SELECT * FROM kanal_prijate") == []


def test_znama_sprava_s_novou_obalkou_sa_potvrdi_a_nespracuje_znova(svet):
    o = od_redima(1, "podpora.odpoved")
    svet.prijmi(o)
    znova = od_redima(1, "podpora.odpoved", id=o["id"], ts=ZACIATOK + timedelta(days=1), thread=o["id"])
    assert znova["sig"] != o["sig"] and svet.prijmi(znova)["spravy"][0]["vysledok"] == "zname"
    assert svet.redimo.potvrdenia[0][1] == {"state": "delivered"} and svet.hlasenia == [kka.T_ODPOVED]
    svet.prijmi({**znova, "ts": o["ts"]})  # podpis musí platiť aj pri známej správe
    assert svet.redimo.potvrdenia[0][1]["reason_code"] == "signature"


def test_znama_sprava_pod_inym_cislom_obsadi_aj_to_cislo(svet):
    o = od_redima(1)
    svet.prijmi(o)
    svet.prijmi(od_redima(3, id=o["id"]), od_redima(3))
    assert [p[1].get("reason_code") for p in svet.redimo.potvrdenia] == [None, "replay"]
    assert svet.kanal.medzera() == (2, 2)
    svet.prijmi(od_redima(2))
    assert svet.prud["posledne_prijate"] == 3 and svet.kanal.medzera() is None


@pytest.mark.parametrize("zmena", [
    {"to": f"agent:{DOM}-agent"}, {"type": "response", "reply_to": VLAKNO},
    {"body": {"subject": "iné", "action": "ping", "params": {}, "needs_approval": False, "text": None}}])
def test_zname_id_s_inym_obsahom_je_replay(svet, zmena):
    o = od_redima(1)
    svet.prijmi(o)
    svet.prijmi(od_redima(2, id=o["id"], **zmena))
    assert svet.redimo.potvrdenia[0][1] == {"state": "rejected", "reason_code": "replay"}
    assert svet.prud["posledne_prijate"] == 1


def test_pole_navyse_v_schranke_nevadi_ale_v_obalke_ano(svet, monkeypatch):
    dobra, zla = od_redima(1), {**od_redima(2), "navyse": 1}
    svet.redimo.posli(dobra, zla)
    dodavky = [{**d, "novinka": 1.5} for d in svet.redimo.schranka]
    povodne = svet.redimo._vybav
    monkeypatch.setattr(svet.redimo, "_vybav", lambda cesta, telo: povodne(cesta, telo)
                        if cesta.endswith("/receipts")
                        else (200, {"deliveries": dodavky, "more": False, "server": {"x": None}}))
    assert [s["vysledok"] for s in svet.kanal.prijmi()["spravy"]] == ["nova", "odmietnuta"]
    assert [p[1] for p in svet.redimo.potvrdenia] == [
        {"state": "delivered"}, {"state": "rejected", "reason_code": "schema"}]


@pytest.mark.parametrize("data", [b"nie json", b"\xff", b"[]", b'{"deliveries": 5}'])
def test_necitatelna_schranka(svet, monkeypatch, data):
    monkeypatch.setattr(svet.redimo, "_vybav", lambda *a: (200, data))
    assert svet.kanal.prijmi() == {"chyba": "necitatelna_odpoved"}


def test_prijate_spravy_nic_nespustia_ani_neodoslu(svet, monkeypatch):
    def zakazane(*a, **k):
        raise AssertionError("prijatá správa nesmie nič spustiť")
    monkeypatch.setattr("subprocess.run", zakazane)
    monkeypatch.setattr("os.system", zakazane)
    akcie = ("podpora.odpoved", "vydanie.oznam", "poznatok.ponuka", "balik.stav")
    svet.prijmi(*(od_redima(i, a) for i, a in enumerate(akcie, start=1)))
    assert svet.prud["posledne_prijate"] == 4
    assert svet.db.riadky("SELECT * FROM kanal_odchadzajuce") == []
    assert {c for _, c, _ in svet.redimo.volania if "receipts" not in c} == {"/inbox?limit=50"}
    assert svet.hlasenia == [kka.T_ODPOVED, kka.T_VYDANIE.format("2027.2.0")]
    svet.prijmi(od_redima(5))
    assert len(svet.hlasenia) == 2  # tá istá verzia sa neohlási znova


def test_ping_dvakrat_za_10_minut(svet):
    prvy = od_redima(1, "ping")
    svet.redimo.posli(prvy)
    assert svet.kanal.cyklus()["odoslanie"]["stav"] == "odoslana"  # hneď a bez človeka
    o = svet.redimo.obalky[0]
    assert (o["type"], o["agent"], o["reply_to"], o["thread"]) == ("response", None, prvy["id"], VLAKNO)
    assert o["body"]["result"] == {"pong": True, "last_seq": 1}
    proto.skontroluj_telo("response", o["body"])
    svet.prijmi(od_redima(2, "ping"))
    assert svet.odosli() is None
    svet.posun(600)
    svet.prijmi(od_redima(3, "ping"))
    assert svet.odosli()["stav"] == "odoslana" and len(svet.redimo.obalky) == 2


def test_odpoved_na_ping_nevyvola_dalsiu(svet):
    pong = {"subject": "Ping", "status": "ok", "result": {"pong": True, "last_seq": 1}, "text": None}
    svet.prijmi(od_redima(1, "ping", type="response", reply_to=VLAKNO, body=pong))
    assert svet.db.jeden("SELECT * FROM kanal_prijate")["stav"] == "spracovana" and svet.odosli() is None


def test_stop_zastavi_oba_smery(svet):
    svet.navrh()
    (svet.tmp / "kanal_STOP").write_text("")
    assert svet.kanal.cyklus() == {"prijatie": {"stop": True}, "odoslanie": {"stop": True}}
    assert svet.redimo.volania == []


# --- dva kľúče podpory ------------------------------------------------------------------------------------


def dovody(svet):
    return [p[1].get("reason_code") for p in svet.redimo.potvrdenia]


PEERS = {p["nazov"]: p for p in OBNOVA["peers"]}
POZASTAVENY, BEZNY, NAHRADNY_CAKA, NAHRADNY_AKTIVNY, OBA_NEPLATIA = PEERS
OBALKY = {v["nazov"]: v["obalka"] for v in OBNOVA["prijem"]}
KID = {meno: k["kid"] for meno, k in OBNOVA["skusobne_kluce"].items()}


def portal(svet, nazov):
    """Portál odteraz odpovedá na GET /peers touto spoločnou vzorkou, program sa spustí nanovo."""
    svet.redimo.odpoved_klucov = 200, json.dumps(PEERS[nazov]["odpoved"]).encode()
    svet.restart()


def neplatne(svet):
    return {r["kid"] for r in svet.db.riadky("SELECT kid FROM kanal_zneplatnene_kluce")}


@pytest.fixture
def vzorkovy(svet):
    """Domácnosť s kľúčmi zo spoločných vzoriek, posledná spracovaná správa má číslo 17."""
    svet.kluce = {k["kid"]: k for k in OBNOVA["skusobne_kluce"].values()}
    svet.cas = datetime.fromisoformat(OBNOVA["teraz"])
    svet.db.zmen("UPDATE kanal_prud SET posledne_prijate=%s", OBNOVA["uz_prijata"]["seq"] - 1)
    portal(svet, BEZNY)
    assert svet.prijmi(OBNOVA["uz_prijata"])["spravy"][0]["vysledok"] == "nova"
    return svet


@pytest.mark.parametrize("nazov", PEERS)
def test_odpovede_portalu_cez_klienta(vzorkovy, nazov):
    svet, vzorka = vzorkovy, PEERS[nazov]
    zle = {KID[m] for m in vzorka["zneplatnene"]}
    portal(svet, nazov)
    chyba = svet.prijmi().get("chyba")
    assert chyba == {POZASTAVENY: "necitatelna_odpoved", OBA_NEPLATIA: "zneplatnene_kluce"}.get(nazov)
    assert neplatne(svet) == zle and (kka.T_KLUCE in svet.hlasenia) is (nazov == OBA_NEPLATIA)
    for neskor in (BEZNY, POZASTAVENY):  # stará odpoveď ani pozastavený súhlas kľúč nevrátia
        portal(svet, neskor)
        svet.prijmi()
        assert neplatne(svet) == zle


@pytest.mark.parametrize("nazov", [NAHRADNY_CAKA, NAHRADNY_AKTIVNY])
def test_po_zneplatneni_hlavneho_plati_nahradny(vzorkovy, nazov):
    svet = vzorkovy
    portal(svet, nazov)
    svet.prijmi(OBALKY["zneplatnený hlavný kľúč"], OBALKY["náhradný kľúč"])
    assert dovody(svet) == ["unknown_key", None]
    assert svet.prud["posledne_prijate"] == 18 and svet.prud["kluc_redima"] == KID["nahradny"]


def test_pozastaveny_suhlas_o_klucoch_nic_nehovori(vzorkovy):
    svet = vzorkovy
    svet.redimo.odpoved_klucov = 200, json.dumps(PEERS[POZASTAVENY]["odpoved"]).encode()
    svet.posun(kka.VEK_KLUCOV_S)
    assert svet.prijmi()["spravy"] == [] and neplatne(svet) == set()  # doterajší kľúč platí ďalej
    svet.restart()  # po spustení sa bez čitateľnej odpovede nič neprijme ani nepotvrdí
    assert svet.prijmi(OBALKY["náhradný kľúč"]) == {"chyba": "necitatelna_odpoved"}
    assert svet.redimo.potvrdenia == [] and neplatne(svet) == set()
    portal(svet, BEZNY)  # súhlas je späť
    svet.prijmi(OBALKY["náhradný kľúč"])
    assert dovody(svet) == [None]


@pytest.mark.parametrize("vzorka", OBNOVA["prijem"], ids=lambda v: v["nazov"])
def test_spolocne_vzorky_prijatia_cez_klienta(vzorkovy, vzorka):
    svet = vzorkovy
    portal(svet, next(n for n, p in PEERS.items() if p["citatelna"] and p["zneplatnene"] == vzorka["zneplatnene"]))
    svet.prijmi(vzorka["obalka"])
    assert [p[1] for p in svet.redimo.potvrdenia] == [p for p in [vzorka["potvrdenie"]] if p]
    assert (kka.T_NEZNAMY_KLUC in svet.hlasenia) is (vzorka["potvrdenie"] is None)


def test_iny_kluc_nez_doteraz_caka_na_odpoved_o_klucoch(svet):
    svet.prijmi()
    svet.prijmi(od_redima(1))  # prvý kľúč vydania je hlavný, ten sa čaká
    assert svet.redimo.citania_klucov == 1
    dalsia, ina = od_redima(2), od_redima(3, par=PAR_NAHRADNY)
    svet.redimo.odpoved_klucov = svet.redimo.chyba(503, "unavailable")
    v = svet.prijmi(ina, dalsia)
    assert v["spravy"][0] == {"vysledok": "nepotvrdena", "dovod": "kluc_sa_overuje"}
    assert svet.redimo.potvrdenia == [(f"d-{dalsia['id']}", {"state": "delivered"})]
    assert not svet.db.riadky("SELECT id FROM kanal_prijate WHERE seq=3")
    svet.redimo.odpoved_klucov = None
    svet.prijmi(ina)
    assert dovody(svet) == [None] and svet.prud["posledne_prijate"] == 3
    citania = svet.redimo.citania_klucov
    svet.prijmi(od_redima(4, par=PAR_NAHRADNY))
    assert svet.redimo.citania_klucov == citania  # náhradný je odteraz ten doterajší
    svet.prijmi(od_redima(5))
    assert svet.redimo.citania_klucov == citania + 1 and svet.hlasenia == [kka.T_VYDANIE.format("2027.2.0")]


def test_zneplatneny_kluc_sa_nevrati_ani_po_starej_odpovedi(svet):
    svet.redimo.zneplatnene = {PAR_REDIMO.kid}
    svet.prijmi(od_redima(1))
    assert dovody(svet) == ["unknown_key"] and svet.db.riadky("SELECT id FROM kanal_prijate") == []
    svet.redimo.zneplatnene = set()
    svet.restart()
    svet.prijmi(od_redima(1), od_redima(1, par=PAR_NAHRADNY))
    assert dovody(svet) == ["unknown_key", None] and svet.hlasenia == [kka.T_VYDANIE.format("2027.2.0")]


def test_po_obnove_domacnosti_sa_zneplatnenie_zisti_znova(svet):
    svet.prijmi(od_redima(1))
    zaloha = svet.zalohuj()
    svet.redimo.zneplatnene = {PAR_REDIMO.kid}
    svet.posun(86400)
    svet.prijmi()
    svet.obnov(zaloha)
    svet.redimo.odpoved_klucov = svet.redimo.chyba(503, "unavailable")
    pocet = len(svet.redimo.volania)
    assert svet.prijmi(od_redima(2)) == {"chyba": "http_503"} and len(svet.redimo.volania) == pocet
    svet.redimo.odpoved_klucov = None
    svet.prijmi(od_redima(2))
    assert dovody(svet) == ["unknown_key"]


@pytest.mark.parametrize("data", [b"nie json", b"[]", b'{"peers": []}', b'{"peers":[],"revoked":[]}'])
def test_necitatelna_odpoved_o_klucoch_nic_nepotvrdi(svet, data):
    svet.redimo.odpoved_klucov = 200, data
    assert svet.prijmi(od_redima(1)) == {"chyba": "necitatelna_odpoved"} and svet.redimo.potvrdenia == []


@pytest.mark.parametrize("kde", ["kluce", "schranka"])
def test_trvalo_necitatelnu_odpoved_povie_raz_a_po_naprave_prijima(svet, monkeypatch, kde):
    """Spojenie vtedy funguje a kontrola kroku je zelená, inak by sa nikto nedozvedel, že správy nechodia."""
    vybav = svet.redimo._vybav
    if kde == "kluce":
        svet.redimo.odpoved_klucov = 200, b'{"peers": []}'
    else:
        monkeypatch.setattr(svet.redimo, "_vybav", lambda *a: (200, {}))
    for _ in range(9):
        assert svet.prijmi(od_redima(1)) == {"chyba": "necitatelna_odpoved"} and svet.hlasenia == []
    for _ in range(5):
        svet.prijmi(od_redima(1))
    assert svet.hlasenia == [kka.T_NEZROZUMITELNE]
    svet.redimo.odpoved_klucov = None
    monkeypatch.setattr(svet.redimo, "_vybav", vybav)
    svet.prijmi(od_redima(1))
    assert dovody(svet) == [None] and not svet.db.riadky("SELECT kluc FROM kanal_upozornenia WHERE kluc LIKE 'necit%'")


def test_kluce_sa_citaju_kazdy_den_a_vypadok_doterajsi_kluc_nezastavi(svet):
    for den in range(1, 4):
        svet.prijmi(od_redima(den))
        assert svet.redimo.citania_klucov == den
        svet.posun(86000)
    svet.redimo.odpoved_klucov = svet.redimo.chyba(503, "unavailable")
    svet.prijmi(od_redima(4))
    assert dovody(svet) == [None] and svet.redimo.citania_klucov == 4


def test_peers_neprida_kluc_mimo_vydania(svet):
    svet.prijmi(od_redima(1, par=PAR_DOMOV))  # druhá strana ho v /peers uvádza ako platný
    assert svet.redimo.potvrdenia == [] and svet.hlasenia == [kka.T_NEZNAMY_KLUC]


def test_oba_kluce_zneplatnene_zastavia_kanal_do_noveho_vydania(svet):
    svet.navrh()
    svet.redimo.zneplatnene = {PAR_REDIMO.kid, PAR_NAHRADNY.kid}
    svet.redimo.posli(od_redima(1))
    stoji = {"chyba": "zneplatnene_kluce"}
    for _ in range(2):
        svet.posun(31)
        assert svet.kanal.cyklus() == {"prijatie": stoji, "odoslanie": stoji}
        svet.restart()
    assert svet.redimo.volania == [] and svet.hlasenia == [kka.T_KLUCE]
    svet.kluce = {PAR_DOMOV.kid: PAR_DOMOV.jwk}  # nové vydanie s novým kľúčom
    svet.restart()
    svet.prijmi(od_redima(1, par=PAR_DOMOV), od_redima(2))
    assert dovody(svet) == [None, "unknown_key"] and svet.odosli()["stav"] == "odoslana"
    assert svet.db.jeden("SELECT COUNT(*) AS n FROM kanal_zneplatnene_kluce")["n"] == 2


def test_oba_kluce_zneplatnene_az_po_stiahnuti_davky(svet):
    svet.prijmi(od_redima(1))
    svet.redimo.zneplatnene = {PAR_REDIMO.kid, PAR_NAHRADNY.kid}
    assert svet.prijmi(od_redima(2, par=PAR_NAHRADNY)) == {"chyba": "zneplatnene_kluce"}
    assert svet.redimo.potvrdenia == [] and svet.hlasenia[-1] == kka.T_KLUCE


# --- medzery --------------------------------------------------------------------------------------------


def rozsah(prve, posledne, dovod="expired"):
    return {"first": prve, "last": posledne, "reason": dovod}


def test_vysvetlena_medzera_sa_preskoci(svet):
    svet.prijmi(od_redima(1), od_redima(4, "podpora.odpoved"))
    assert [p[1] for p in svet.redimo.potvrdenia] == [{"state": "delivered"}] * 2
    assert svet.prud["posledne_prijate"] == 1 and kka.T_ODPOVED not in svet.hlasenia
    svet.redimo.medzery = [rozsah(2, 2, "expired"), rozsah(3, 3, "erased")]
    assert svet.kanal.vyries_medzeru() is None
    assert svet.prud["posledne_prijate"] == 4 and svet.hlasenia[-1] == kka.T_ODPOVED
    assert svet.redimo.volania[-1][1] == f"/gaps?project={DOM}&from=redimo-podpora&after=1&before=4"
    assert svet.dennik == []


def test_spolocna_vzorka_medzery_so_skipped(svet):
    vzorka = OBNOVA["medzery"]
    svet.db.zmen("UPDATE kanal_prud SET posledne_prijate=%s", vzorka["posledne_spracovane"])
    prva = od_redima(vzorka["prve_za_medzerou"], "podpora.odpoved")
    svet.prijmi(prva)
    svet.redimo.odpoved_medzier = vzorka["odpoved"]
    assert svet.kanal.vyries_medzeru() is None and svet.hlasenia == [kka.T_ODPOVED]
    assert svet.prud["posledne_prijate"] == vzorka["spracovane_potom"] + 1 == prva["seq"]


def test_medzera_sa_zaplni_neskorsou_spravou(svet):
    svet.prijmi(od_redima(2)), svet.prijmi(od_redima(1))
    assert svet.prud["posledne_prijate"] == 2 and svet.kanal.vyries_medzeru() is None
    assert all(r["stav"] == "spracovana" for r in svet.db.riadky("SELECT stav FROM kanal_prijate"))


def test_nevysvetlena_medzera_drzi_a_po_hodine_povie_raz(svet):
    svet.prijmi(od_redima(3))
    for _ in range(118):
        svet.posun(30)
        svet.kanal.vyries_medzeru()
    assert svet.hlasenia == []
    otazky = [c for _, c, _ in svet.redimo.volania if c.startswith("/gaps")]
    assert 38 <= len(otazky) <= 59  # najviac raz za 60 s
    svet.restart()
    for _ in range(20):
        svet.posun(30)
        assert svet.kanal.vyries_medzeru() == (1, 2)
    assert svet.hlasenia == [kka.T_MEDZERA] and svet.prud["posledne_prijate"] == 0
    with pytest.raises(kka.ChybaKanala):
        svet.kanal.preskoc((1, 1))
    svet.kanal.preskoc((1, 2))
    assert svet.prud["posledne_prijate"] == 3 and svet.kanal.medzera() is None


def odpoved_medzier(*gaps, **zmeny):
    return {"from": "redimo-podpora", "after": 0, "before": 5, "gaps": list(gaps), **zmeny}


@pytest.mark.parametrize("odpoved", [
    odpoved_medzier(rozsah(1, 4), **{"from": DOM}),
    odpoved_medzier(rozsah(1, 4), after=1), odpoved_medzier(rozsah(1, 4), before=6),
    odpoved_medzier(rozsah(1, 4), after=False), odpoved_medzier(rozsah(1, 4), before=5.0),
    odpoved_medzier(gaps=None), odpoved_medzier(rozsah(1, 2), None),
    odpoved_medzier(rozsah(3, 4), rozsah(1, 2)), odpoved_medzier(rozsah(1, 2), rozsah(2, 4)),
    odpoved_medzier(rozsah(0, 4)), odpoved_medzier(rozsah(1, 5)),
    odpoved_medzier(rozsah(1, 2), rozsah(4, 3)), odpoved_medzier(rozsah(1, 2), rozsah(3, 4, "ine")),
    odpoved_medzier(rozsah("1", 4)), odpoved_medzier(rozsah(True, 4)), odpoved_medzier(rozsah(1, 4.0)),
    {"gaps": [rozsah(1, 4)]},
])
def test_zla_odpoved_o_medzere_nepreskoci_nic(svet, odpoved):
    svet.prijmi(od_redima(5))
    svet.redimo.odpoved_medzier = odpoved
    assert svet.kanal.vyries_medzeru() == (1, 4)
    assert svet.prud["posledne_prijate"] == 0 and svet.dennik == []
    svet.redimo.odpoved_medzier = odpoved_medzier(rozsah(1, 2), rozsah(3, 4, "quarantined"), navyse=1)
    svet.posun(61)
    assert svet.kanal.vyries_medzeru() is None and svet.prud["posledne_prijate"] == 5


def test_velka_medzera_sa_pyta_po_castiach(svet):
    svet.prijmi(od_redima(25001))
    svet.redimo.medzery = [rozsah(1, 25000)]
    for _ in range(3):
        svet.posun(61)
        svet.kanal.vyries_medzeru()
    otazky = [c.split("&", 2)[2] for _, c, _ in svet.redimo.volania if c.startswith("/gaps")]
    assert otazky == ["after=0&before=10000", "after=9999&before=19999", "after=19998&before=25001"]
    assert svet.prud["posledne_prijate"] == 25001
    assert svet.hlasenia == [kka.T_VYDANIE.format("2027.2.0")]


def test_obnova_zo_starej_zalohy_preskoci_uz_potvrdene_a_zapise_do_dennika(svet):
    zaloha = svet.zalohuj()
    svet.prijmi(od_redima(1), od_redima(2))
    svet.obnov(zaloha)
    svet.redimo.medzery = [rozsah(1, 1, "delivered"), rozsah(2, 2, "rejected")]
    svet.prijmi(od_redima(3, "podpora.odpoved"))
    assert svet.kanal.vyries_medzeru() is None and svet.prud["posledne_prijate"] == 3
    assert len(svet.dennik) == 1 and "1 – 1" in svet.dennik[0]
    assert svet.hlasenia == [kka.T_ODPOVED]  # o medzere sa človeku nehovorí


def test_do_dennika_ide_len_to_co_sa_naozaj_preskocilo(svet):
    svet.prijmi(od_redima(4))
    svet.redimo.medzery = [rozsah(1, 1, "delivered"), rozsah(3, 3, "delivered")]
    assert svet.kanal.vyries_medzeru() == (2, 3) and len(svet.dennik) == 1
    svet.prijmi(od_redima(2))
    svet.posun(61)
    assert svet.kanal.vyries_medzeru() is None
    assert len(svet.dennik) == 2 and "3 – 3" in svet.dennik[1]


def test_zapis_do_dennika_a_posun_su_jedna_transakcia(svet):
    svet.prijmi(od_redima(2))
    svet.redimo.medzery = [rozsah(1, 1, "delivered")]
    svet.db.conn.c.execute("DROP TABLE udalosti")
    with pytest.raises(sqlite3.OperationalError):
        svet.kanal.vyries_medzeru()
    assert svet.prud["posledne_prijate"] == 0


def test_cislo_ulozene_za_medzerou_sa_neda_pouzit_znova(svet):
    svet.prijmi(od_redima(3), od_redima(3))
    assert [p[1].get("reason_code") for p in svet.redimo.potvrdenia] == [None, "replay"]


# --- sieť a prihlásenie ----------------------------------------------------------------------------------


class Odpoved(io.BytesIO):
    def __init__(self, status, data=b"{}"):
        super().__init__(data)
        self.status = status


class Opener:
    def __init__(self, *odpovede):
        self.odpovede, self.poziadavky = list(odpovede), []

    def open(self, poziadavka, timeout):
        self.poziadavky.append(poziadavka)
        o = self.odpovede.pop(0)
        if isinstance(o, Exception):
            raise o
        return o


def http_chyba(kod):
    return urllib.error.HTTPError(kka.ADRESA_API, kod, "x", {}, io.BytesIO(b'{"error": "invalid_token"}'))


def prihlasenie(*odpovede, cas=None):
    odpovede, volania = list(odpovede), []

    def posli(metoda, url, data, hlavicky):
        volania.append((url, dict(urllib.parse.parse_qsl(data.decode()))))
        return odpovede.pop(0)
    hlasene = []
    p = kka.Prihlasenie(DOM, proto.novy_par_prihlasovaci(), posli, lambda: cas[0], lambda: hlasene.append(1))
    return p, volania, hlasene


def token(meno):
    return 200, json.dumps({"access_token": meno, "expires_in": 300}).encode()


def test_token_sa_obnovi_30_sekund_pred_koncom():
    cas = [ZACIATOK]
    p, volania, _ = prihlasenie(token("a"), token("b"), cas=cas)
    assert p.token() == "a"
    cas[0] += timedelta(seconds=269)
    assert p.token() == "a"
    cas[0] += timedelta(seconds=1)
    assert p.token() == "b"
    url, polia = volania[0]
    assert url == kka.ADRESA_PRIHLASENIA and polia["client_id"] == DOM
    assert set(polia) == {"grant_type", "client_id", "client_assertion_type", "client_assertion"}


def test_odmietnute_prihlasenie_caka_minutu_a_po_troch_povie():
    cas = [ZACIATOK]
    tajne = "tajna-" + "odpoved"
    p, volania, hlasene = prihlasenie(*[(401, tajne.encode())] * 4, token("a"), cas=cas)
    for pokus in range(1, 5):
        for _ in range(2):  # druhý pokus hneď potom sa vôbec neodošle
            with pytest.raises(kka.ChybaKanala) as e:
                p.token()
            assert tajne not in str(e.value) and volania[-1][1]["client_assertion"] not in str(e.value)
        assert len(volania) == pokus and len(hlasene) == (pokus >= 3)
        cas[0] += timedelta(seconds=60)
    assert p.token() == "a"


class Token:
    def __init__(self):
        self.poradie = 0

    def token(self):
        return f"t{self.poradie}"

    def zahod(self):
        self.poradie += 1


def test_401_raz_vyziada_novy_token():
    spoj = kka.Spojenie(Token())
    spoj._opener = Opener(http_chyba(401), Odpoved(201))
    assert spoj.volaj("POST", "/messages", b"{}") == (201, b"{}")
    assert [p.get_header("Authorization") for p in spoj._opener.poziadavky] == ["Bearer t0", "Bearer t1"]
    spoj._opener = Opener(http_chyba(401), http_chyba(401))
    assert spoj.volaj("GET", "/me")[0] == 401


@pytest.mark.parametrize("chyba", [
    TimeoutError(), urllib.error.URLError("x"), http.client.IncompleteRead(b"tajne"), ConnectionResetError()])
def test_vypadok_siete_aj_po_401_je_nedostupne(chyba):
    spoj = kka.Spojenie(Token())
    spoj._opener = Opener(http_chyba(401), chyba)
    with pytest.raises(kka.ChybaKanala) as e:
        spoj.volaj("GET", "/me")
    assert e.value.druh == "nedostupne" and "tajne" not in str(e.value)


def test_len_dve_adresy_a_obmedzena_odpoved(monkeypatch):
    spoj = kka.Spojenie(Token())
    spoj._opener = Opener()
    for url in ("https://iny.example.com/x", kka.ADRESA_API.replace("https", "http") + "/me",
                kka.ADRESA_API + "x/me"):
        with pytest.raises(kka.ChybaKanala):
            spoj.posli("GET", url, None, {})
    assert kka._BezPresmerovania().redirect_request(None, None, 302, "", {}, "https://iny.example.com") is None
    monkeypatch.setattr(kka, "MAX_ODPOVED_BAJTOV", 10)
    spoj._opener = Opener(Odpoved(200, b"x" * 11))
    with pytest.raises(kka.ChybaKanala):
        spoj.volaj("GET", "/me")


# --- nastavenie, kľúče a príkazy -----------------------------------------------------------------------------


def test_kanal_json_ma_len_kod_domacnosti(tmp_path):
    cesta = tmp_path / "kanal.json"
    with pytest.raises(kka.ChybaKanala) as e:
        kka._nacitaj_nastavenie(cesta)
    assert e.value.druh == "nie_pripojeny"
    cesta.write_text(json.dumps({"domacnost": DOM}))
    nastavenie, _ = kka._nacitaj_nastavenie(cesta)
    assert (nastavenie.domacnost, nastavenie.agent) == (DOM, DOM + "-agent")
    for zle in ("[]", "nie", '{"projekt": "x"}', '{"domacnost": "dom-aaaaaaaaaa"}', '{"domacnost": 5}'):
        cesta.write_text(zle)
        with pytest.raises(kka.ChybaKanala) as e:
            kka._nacitaj_nastavenie(cesta)
        assert e.value.druh == "nastavenie"


def test_kluce_vytvori_chybajuce_a_vypise_len_verejne(monkeypatch, capsys):
    trezor, behy = {}, []

    def run(prikaz, *, input, **k):
        behy.append(prikaz)
        assert prikaz[-2] == "vloz" and "PRIVATE" not in " ".join(prikaz)
        trezor[prikaz[-1]] = input.decode().removesuffix("\n")  # tak ho uloží program trezora
        return type("Beh", (), {"returncode": 0})
    monkeypatch.setattr(kka, "_hodnoty_trezora", lambda: dict(trezor))
    monkeypatch.setattr(kka.subprocess, "run", run)
    assert kka.main(["kluce"]) == 0
    prvy = capsys.readouterr().out
    ec, okp = json.loads(prvy)["keys"]
    assert set(ec) == {"kty", "crv", "x", "y", "kid", "use", "alg"} and ec["alg"] == "ES256"
    assert set(okp) == {"kty", "crv", "x", "kid", "use", "alg"} and okp["alg"] == "EdDSA"
    assert okp["kid"] == proto.kid(okp) and okp["use"] == "sig"
    assert kka.main(["kluce"]) == 0
    assert capsys.readouterr().out == prvy and len(behy) == 2  # existujúce kľúče sa nemenia

    trezor.clear()
    monkeypatch.setattr(kka.subprocess, "run", lambda *a, **k: type("Beh", (), {"returncode": 1}))
    assert kka.main(["kluce"]) == 1
    vystup = capsys.readouterr()
    assert "PRIVATE" not in vystup.out + vystup.err


@pytest.fixture
def prikaz(svet, monkeypatch):
    monkeypatch.setattr(kka, "_zostav_kanal", lambda **_: svet.kanal)

    def spusti(*args, odpoved=None):
        if odpoved is not None:
            monkeypatch.setattr(sys, "stdin", type("Terminal", (), {"isatty": staticmethod(lambda: True)}))
            monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
            monkeypatch.setattr("builtins.input", lambda otazka: odpoved)
        return kka.main(list(args))
    return spusti


def test_schval_len_clovek_v_terminali(svet, prikaz, capsys):
    id = svet.navrh(schval=False)
    assert prikaz("schval", id) == 2 and svet.sprava(id)["stav"] == "navrh"
    assert prikaz("schval", id, odpoved="nie") == 1 and svet.sprava(id)["stav"] == "navrh"
    assert prikaz("schval", id, odpoved="áno") == 0 and svet.sprava(id)["stav"] == "schvalena"
    assert svet.db.conn.ozivene == 1                    # kým človek čítal, databáza mohla tiché spojenie ukončiť
    assert svet.sprava(id)["telo"] in capsys.readouterr().out
    assert prikaz("ukaz", "neexistuje") == 1


def test_vysledok_aktualizacie_je_navrh_kym_majitel_nepovoli_viac(svet, prikaz, capsys, monkeypatch):
    def vysledok(**zmena):
        udaje = {"verzia": "2027.3.0", "z_verzie": "2027.2.0", "vysledok": "vratena", "kod": "krok.04-ha", "trvanie_s": 95}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({**udaje, **zmena})))
        kod = prikaz("vysledok")
        return kod, capsys.readouterr().out.strip()
    kod, id = vysledok()
    assert kod == 0 and svet.sprava(id)["stav"] == "navrh" and svet.sprava(id)["akcia"] == "vydanie.vysledok"
    assert vysledok(kod="Prihlásenie zlyhalo")[0] == vysledok(poznamka="x")[0] == 1        # nič okrem pevných polí
    svet.kanal.nastavenie = kka.Nastavenie(DOM, ("vydanie.vysledok",))
    assert svet.sprava(vysledok()[1])["stav"] == "navrh"


def test_preskoc_len_clovek_v_terminali(svet, prikaz):
    assert prikaz("preskoc") == 0
    svet.prijmi(od_redima(3))
    assert prikaz("preskoc") == 2 and svet.kanal.medzera() == (1, 2)
    assert prikaz("preskoc", odpoved="nie") == 1 and svet.kanal.medzera() == (1, 2)
    assert prikaz("preskoc", odpoved="áno") == 0 and svet.prud["posledne_prijate"] == 3 and svet.db.conn.ozivene == 1


def test_prehlady_a_neznama_chyba_bez_obsahu(svet, prikaz, capsys, monkeypatch):
    svet.navrh()
    assert prikaz("stav") == prikaz("navrhy") == prikaz("pokracuj") == prikaz("raz") == 0
    capsys.readouterr()

    def pad():
        raise RuntimeError("tajny " + "text spravy")
    monkeypatch.setattr(svet.kanal, "cyklus", pad)
    assert prikaz("raz") == 1
    vystup = capsys.readouterr()
    assert "RuntimeError" in vystup.err and "tajny" not in vystup.out + vystup.err


def test_cas_spojenia_sa_zapise_len_po_uspechu(svet):
    def spojenia():
        return [r["cas"] for r in svet.db.riadky("SELECT cas FROM kanal_pokusy WHERE druh='spojenie'")]

    povodne = svet.kanal.spoj.volaj
    svet.kanal.spoj.volaj = lambda *a, **k: (403, b"{}")
    assert svet.prijmi() == {"chyba": "http_403"} and spojenia() == []
    svet.kanal.spoj.volaj = povodne
    assert "spravy" in svet.prijmi()                          # po spustení sa navyše čítajú kľúče Redima
    for _ in range(2):                                        # ostáva jeden riadok s posledným časom
        svet.cas += timedelta(minutes=16)
        assert "spravy" in svet.prijmi() and spojenia() == [kka._cas(svet.cas)]


def test_citacie_prikazy_nic_nezapisu(svet, prikaz, capsys, monkeypatch):
    svet.db.zmen("DELETE FROM kanal_prud")
    volby = []
    monkeypatch.setattr(kka, "_zostav_kanal", lambda **k: volby.append(k) or svet.kanal)
    pred = svet.db.conn.c.total_changes
    assert prikaz("stav") == prikaz("navrhy") == 0 and prikaz("ukaz", "x") == 1
    assert svet.db.conn.c.total_changes == pred and "dalsie_seq: 1, posledne_prijate: 0" in capsys.readouterr().out
    assert volby == [{"zaloz_prud": False}] * 3
    kka.Kanal(svet.db, svet.redimo, PAR_DOMOV, {}, svet.kanal.nastavenie, zaloz_prud=False)
    assert svet.db.conn.c.total_changes == pred
    kka.Kanal(svet.db, svet.redimo, PAR_DOMOV, {}, svet.kanal.nastavenie)
    assert svet.db.conn.c.total_changes == pred + 1


# --- prečo kanál stojí (GET /me) -----------------------------------------------------------------


def me(*stavy, otvoreny=True, projekty=None):
    """Odpoveď GET /me; bez `projekty` s jednou položkou domácnosti a súhlasmi v daných stavoch."""
    if projekty is None:
        projekty = [{"project": DOM, "channel_open": otvoreny,
                     "grants": [{"status": s} for s in stavy or ("active",)]}]
    return 200, json.dumps({"projects": projekty}).encode()


PRAZDNE = 200, b'{"peers":[],"revoked":[]}'
BRANA = 403, b'{"error":"gateway_inactive"}'
VYPNUTY_KANAL = 403, b'{"error":"channel_paused"}'


@pytest.mark.parametrize("odpoved, kod, slova", [
    (me(projekty=[]), "suhlas_chyba", "odvolaný alebo ešte nebol udelený"),
    (me("pending"), "suhlas_caka", "čaká na potvrdenie"),
    (me("suspended"), "suhlas_pozastaveny", "Súhlas domácnosti je pozastavený"),
    (me("pending", "suspended", otvoreny=False), "suhlas_pozastaveny", "pozastavený"),
    (me("pending", otvoreny=False), "suhlas_caka", "čaká na potvrdenie"),
    (me("active"), "suhlas_podpory", "súhlas pre podporu Redimo"),
    (me(otvoreny=False), "kanal_vypnuty", "Kanál je v portáli Redimo vypnutý"),
    (BRANA, "brana_pozastavena", "Celá brána domácnosti je pozastavená"),
], ids=["odvolany", "caka", "pozastaveny", "prednost", "caka-aj-vypnuty", "podpora", "vypnuty", "brana"])
def test_prazdne_zoznamy_povedia_dovod_z_me(svet, odpoved, kod, slova):
    svet.redimo.odpoved_klucov, svet.redimo.odpoved_me = PRAZDNE, odpoved
    for _ in range(12):  # viac než MAX_NECITATELNYCH
        assert svet.prijmi(od_redima(1)) == {"chyba": kod}
    svet.restart()
    assert svet.prijmi(od_redima(1)) == {"chyba": kod}
    assert svet.redimo.citania_me == 1 and svet.redimo.potvrdenia == []
    assert svet.hlasenia == [proto.veta_dovodu(kod)] and slova in svet.hlasenia[0]
    svet.redimo.odpoved_klucov = None  # prekážka pominula
    svet.prijmi(od_redima(1))
    assert dovody(svet) == [None] and svet.kanal.dovod() == (None, None)
    assert svet.hlasenia[1:] == [kka.T_VYDANIE.format("2027.2.0")]  # pribudla už len prijatá správa


def test_zmenu_dovodu_zisti_po_hodine_a_povie(svet):
    svet.redimo.odpoved_klucov, svet.redimo.odpoved_me = PRAZDNE, me("pending")
    svet.prijmi()
    svet.redimo.odpoved_me = me("suspended")
    svet.posun(1800)
    assert svet.prijmi() == {"chyba": "suhlas_caka"} and svet.redimo.citania_me == 1
    svet.posun(1800)
    assert svet.prijmi() == {"chyba": "suhlas_pozastaveny"} and svet.redimo.citania_me == 2
    assert svet.hlasenia == [proto.veta_dovodu("suhlas_caka"), proto.veta_dovodu("suhlas_pozastaveny")]


@pytest.mark.parametrize("odpoved", [
    (200, b"nie json"), (200, b"{}"), (200, b'{"projects":{}}'), me("expired"), me("active", "expired"),
    me(projekty=[{"project": "dom-" + "ccccccccdd", "grants": [{"status": "active"}]}]),
    me(projekty=[{"project": DOM, "grants": []}]),
    me(projekty=[{"project": DOM, "grants": [{"status": "active"}]}]),
    me(projekty=[{"project": DOM, "grants": [{"status": "pending"}]}] * 2),
    (503, b"{}"), kka.ChybaKanala("nedostupne", "TimeoutError"),
], ids=["nie-json", "bez-projects", "projects-objekt", "neznamy-stav", "jeden-neznamy", "cudzia-polozka",
        "bez-suhlasov", "bez-channel-open", "dve-polozky", "503", "siet"])
def test_necitatelne_me_ostava_nerozumiem(svet, odpoved):
    svet.redimo.odpoved_klucov, svet.redimo.odpoved_me = PRAZDNE, odpoved
    for _ in range(12):
        assert svet.prijmi(od_redima(1)) == {"chyba": "necitatelna_odpoved"}
    assert svet.hlasenia == [kka.T_NEZROZUMITELNE] and svet.kanal.dovod() == (None, None)
    assert svet.redimo.citania_me == 1 and svet.redimo.potvrdenia == []


@pytest.mark.parametrize("odpoved, ostane", [
    ((200, b"{}"), None), (me("expired"), None),
    ((503, b"{}"), "suhlas_caka"), (kka.ChybaKanala("nedostupne", "TimeoutError"), "suhlas_caka"),
], ids=["necitatelne", "neznamy-stav", "503", "siet"])
def test_stary_dovod_po_necitatelnom_me_netvrdi_po_vypadku_ano(svet, odpoved, ostane):
    svet.redimo.odpoved_klucov, svet.redimo.odpoved_me = PRAZDNE, me("pending")
    svet.prijmi()
    svet.redimo.odpoved_me = odpoved
    svet.posun(3600)
    assert svet.prijmi() == {"chyba": ostane or "necitatelna_odpoved"}
    assert svet.kanal.dovod()[0] == ostane and svet.redimo.citania_me == 2


@pytest.mark.parametrize("data", [b'{"peers": []}', b'{"revoked": []}', b"{}",
                                  b'{"peers":[{"gateway":"redimo-id","keys":[]}],"revoked":[]}'])
def test_me_cita_len_pri_oboch_prazdnych_zoznamoch(svet, data):
    svet.redimo.odpoved_klucov, svet.redimo.odpoved_me = (200, data), me("pending")
    assert svet.prijmi() == {"chyba": "necitatelna_odpoved"} and svet.redimo.citania_me == 0


def test_dovod_pri_zmene_kluca_neodklada_dalsie_citanie_o_12_hodin(svet):
    svet.prijmi(od_redima(1))
    svet.redimo.odpoved_klucov, svet.redimo.odpoved_me = PRAZDNE, me("suspended")
    svet.prijmi(od_redima(2, par=PAR_NAHRADNY))
    assert svet.kanal.dovod() == ("suhlas_pozastaveny", "peers")
    svet.redimo.odpoved_klucov = None
    citania = svet.redimo.citania_klucov
    svet.prijmi()
    assert svet.redimo.citania_klucov == citania + 1 and svet.kanal.dovod() == (None, None)


def test_vypnuty_kanal_spravy_cakaju_a_odidu_same(svet):
    svet.prijmi()
    id = svet.navrh()
    svet.redimo.odpoved_me = me(otvoreny=False)
    svet.redimo.odpovede = [None] + [VYPNUTY_KANAL] * 3  # vlákno sa založí, správa neprejde
    for _ in range(3):
        svet.posun(900)
        assert svet.kanal.odosli_dalsiu()["chyba"] == "http_403"
        svet.prijmi()  # schránka aj kľúč podpory fungujú, dôvod tým nezmizne
        assert svet.kanal.dovod() == ("kanal_vypnuty", "channel_paused")
    assert svet.hlasenia == [proto.veta_dovodu("kanal_vypnuty")] and svet.redimo.citania_me == 1
    svet.restart()
    assert svet.odosli()["stav"] == "odoslana" and svet.sprava(id)["stav"] == "odoslana"
    assert svet.kanal.dovod() == (None, None) and len(svet.hlasenia) == 1
    svet.navrh()  # nové vypnutie sa zistí hneď, nie až o hodinu od minulého
    svet.redimo.odpovede = [None, VYPNUTY_KANAL]
    svet.odosli()
    assert svet.redimo.citania_me == 2 and len(svet.hlasenia) == 2


@pytest.mark.parametrize("chyba", ["role_forbidden", "agent_inactive"])
def test_pozastaveny_suhlas_pri_odosielani(svet, chyba):
    svet.prijmi()
    id = svet.navrh()
    svet.redimo.odpoved_me = me("suspended")
    svet.redimo.odpovede = [None, (403, json.dumps({"error": chyba}).encode())]
    svet.posun(900)
    assert svet.kanal.odosli_dalsiu()["chyba"] == "http_403"
    assert svet.kanal.dovod() == ("suhlas_pozastaveny", chyba)
    assert svet.hlasenia == [proto.veta_dovodu("suhlas_pozastaveny")]
    svet.redimo.odpoved_me = me()
    svet.restart()
    assert svet.odosli()["stav"] == "odoslana" and svet.sprava(id)["stav"] == "odoslana"
    assert svet.kanal.dovod() == (None, None)


def test_role_forbidden_z_ineho_dovodu_ostane_pri_povodnej_vete(svet):
    svet.prijmi()
    svet.navrh()
    svet.redimo.odpoved_me = me()  # súhlas aj kanál sú v poriadku, prekážka je iná
    svet.redimo.odpovede = [None, (403, b'{"error":"role_forbidden"}')]
    svet.posun(900)
    svet.kanal.odosli_dalsiu()
    assert svet.kanal.dovod() == (None, None) and len(svet.hlasenia) == 1


def test_koniec_vypnutia_zisti_aj_bez_cakajucej_spravy(svet, monkeypatch):
    svet.prijmi()
    vybav = svet.redimo._vybav
    monkeypatch.setattr(svet.redimo, "_vybav", lambda *a: (403, {"error": "channel_paused"}))
    svet.redimo.odpoved_me = me(otvoreny=False)
    assert svet.prijmi() == {"chyba": "http_403"} and svet.hlasenia == [proto.veta_dovodu("kanal_vypnuty")]
    monkeypatch.setattr(svet.redimo, "_vybav", vybav)
    svet.redimo.odpoved_me = me()
    svet.posun(1800)
    assert "spravy" in svet.kanal.cyklus()["prijatie"]
    assert svet.kanal.dovod()[0] == "kanal_vypnuty" and svet.redimo.citania_me == 1
    (svet.tmp / "kanal_STOP").touch()
    svet.posun(1801)
    svet.kanal.cyklus()
    assert svet.redimo.citania_me == 1  # vypínač v domácnosti zastaví aj túto otázku
    (svet.tmp / "kanal_STOP").unlink()
    svet.kanal.cyklus()
    assert svet.kanal.dovod() == (None, None) and svet.redimo.citania_me == 2 and len(svet.hlasenia) == 1


def test_pozastavena_brana_z_peers_aj_me_a_navrat(svet):
    svet.redimo.odpoved_klucov = svet.redimo.odpoved_me = BRANA
    assert svet.prijmi(od_redima(1)) == {"chyba": "http_403"}
    for _ in range(3):
        svet.posun(900)
        svet.prijmi(od_redima(1))
    assert svet.redimo.citania_me == 1
    svet.posun(3600)
    svet.prijmi(od_redima(1))
    assert svet.redimo.citania_me == 2 and svet.hlasenia == [proto.veta_dovodu("brana_pozastavena")]
    svet.redimo.odpoved_klucov = None
    svet.posun(900)
    svet.prijmi(od_redima(1))
    assert dovody(svet) == [None] and svet.kanal.dovod() == (None, None) and kka.T_PRISTUP not in svet.hlasenia


@pytest.mark.parametrize("odmietnutie", [BRANA, VYPNUTY_KANAL], ids=["brana", "kanal"])
def test_403_bez_citatelneho_me_povie_vseobecnu_vetu(svet, odmietnutie):
    svet.navrh()
    svet.redimo.odpovede = [odmietnutie]
    assert svet.odosli()["chyba"] == "http_403"
    assert svet.hlasenia == [kka.T_PRISTUP] and svet.redimo.citania_me == 1


def test_dovod_z_prazdnych_zoznamov_zrusi_len_peers(svet):
    svet.prijmi()
    svet.navrh()
    svet.redimo.odpoved_klucov, svet.redimo.odpoved_me = PRAZDNE, me()
    svet.posun(kka.VEK_KLUCOV_S)
    svet.prijmi()
    svet.redimo.odpovede = [None, VYPNUTY_KANAL]
    svet.odosli()  # /me pri tomto príznaku prekážku nevidí, /peers je však stále prázdny
    assert svet.kanal.dovod() == ("suhlas_podpory", "peers") and svet.redimo.citania_me == 2
    assert svet.hlasenia == [proto.veta_dovodu("suhlas_podpory")]
    svet.redimo.odpoved_klucov = 200, b'{"peers": []}'  # už nie prázdne zoznamy, ale nečitateľné
    svet.posun(31)
    svet.prijmi()
    assert svet.kanal.dovod() == (None, None)


def test_stav_ukaze_dovod(svet, prikaz, capsys):
    assert prikaz("stav") == 0 and "kanál stojí" not in capsys.readouterr().out
    svet.redimo.odpoved_klucov, svet.redimo.odpoved_me = PRAZDNE, me("pending")
    svet.prijmi()
    assert prikaz("stav") == 0
    assert f"kanál stojí: {proto.veta_dovodu('suhlas_caka')}" in capsys.readouterr().out


def test_pauza_medzi_cyklami():
    assert kka._pauza({}, -1) == 25 and kka._pauza({"prijatie": {"viac": False}}, 1) == 35
    assert 10 < kka._pauza({"prijatie": {"viac": True}}, 1) < 25


def test_upozornenia_su_kratke_vety_bez_kodov():
    for meno, text in vars(kka).items():
        if meno.startswith("T_"):
            assert text.endswith(".") and len(text) <= 180 and "_" not in text and not re.search(r"\d", text)


def test_procesy_s_rovnakym_zamkom_pisu_po_jednom():
    """MariaDB 11.8 ukončí transakciu, ktorej iný proces medzitým zmenil riadok, chybou 1020. Dve služby nad tými istými
    tabuľkami by preto padali pri bežnom súbehu."""
    class Spojenie:
        def __init__(self, volny=1):
            self.volny, self.videl = volny, []

        def begin(self):
            self.videl.append("BEGIN")

        def commit(self):
            self.videl.append("COMMIT")

        def rollback(self):
            self.videl.append("ROLLBACK")

        @contextmanager
        def cursor(self):
            yield self

        def execute(self, sql, args):
            self.videl.append(re.search(r"GET_LOCK|RELEASE_LOCK|\w+", sql.replace("SELECT ", ""))[0])

        def fetchall(self):
            return [{"mam": self.volny}]

        rowcount = 1

    s = Spojenie()
    db = kka.Ulozisko(s, zamok="skuska")
    with db.transakcia(), db.transakcia():
        db.zmen("INSERT x")
    db.zmen("DELETE y")                                  # aj jediná zmena mimo transakcie
    db.riadky("SELECT z")                                # čítanie nečaká nikdy
    assert s.videl == ["GET_LOCK", "BEGIN", "INSERT", "COMMIT", "RELEASE_LOCK",
                       "GET_LOCK", "BEGIN", "DELETE", "COMMIT", "RELEASE_LOCK", "z"]
    s.videl.clear()
    with pytest.raises(ValueError), db.transakcia():
        raise ValueError
    assert s.videl == ["GET_LOCK", "BEGIN", "ROLLBACK", "RELEASE_LOCK"]
    obsadene = Spojenie(volny=0)
    with pytest.raises(kka.Obsadene):
        kka.Ulozisko(obsadene, zamok="skuska").zmen("INSERT x")
    assert obsadene.videl == ["GET_LOCK"]                # nič sa nezačalo
    bez = Spojenie()
    with kka.Ulozisko(bez, zamok="skuska").transakcia(zamkni=False):
        pass
    kka.Ulozisko(bez).zmen("INSERT x")
    assert bez.videl == ["BEGIN", "COMMIT", "INSERT"]


# --- dva procesy nad tou istou databázou ----------------------------------------------------------------


class DvaProcesy:
    """Služba a príkaz človeka: dve spojenia nad jednou databázou. Pomenovaný zámok patrí spojeniu ako v MariaDB."""

    def __init__(self, svet):
        self.svet, self.zamky = svet, {}
        self.sluzba, self.clovek = (self._proces(meno) for meno in ("sluzba", "clovek"))

    def _proces(self, kto):
        spojenie, zamky = Sqlite.__new__(Sqlite), self.zamky
        spojenie.__dict__.update(self.svet.db.conn.__dict__)

        @contextmanager
        def cursor():
            with Sqlite.cursor(spojenie) as k:
                class Kurzor:
                    rowcount = property(lambda self: k.rowcount)
                    odpoved = None

                    def execute(self, sql, args=()):
                        if "_LOCK(" not in sql:
                            return k.execute(sql, args)
                        mam = zamky.setdefault(args[0], kto) == kto
                        if "RELEASE_LOCK" in sql:
                            del zamky[args[0]]
                        self.odpoved = [{"mam": int(mam), "pustil": 1}]

                    def fetchall(self):
                        return self.odpoved or k.fetchall()
                yield Kurzor()
        spojenie.cursor = cursor
        stare, self.svet.db = self.svet.db, kka.Ulozisko(spojenie, zamok="kanal")
        self.svet.restart()
        proces, self.svet.db = self.svet.kanal, stare
        return proces


def test_tu_istu_spravu_neposlu_dva_procesy_a_cisla_sa_neposunu_dvakrat(svet):
    """Kým služba čaká na odpoveď, človek spustí `raz` alebo `pokracuj`. Redimo je o tri čísla ďalej."""
    id = svet.navrh()
    p, povodne, videne = DvaProcesy(svet), svet.redimo.volaj, []

    def volaj(metoda, cesta, data=None):
        if cesta == "/messages" and not videne:
            videne.append(cesta)
            with suppress(kka.Obsadene):
                p.clovek.odosli_dalsiu()
        return povodne(metoda, cesta, data)
    svet.redimo.volaj, svet.redimo.ocakavane, svet.redimo.odpoved_cisla = volaj, 4, NEPOVIE
    assert p.sluzba.odosli_dalsiu()["chyba"] == "seq_conflict"
    assert [o["seq"] for o in svet.redimo.obalky] == [1] and (svet.sprava(id)["seq"], svet.prud["dalsie_seq"]) == (4, 5)
    svet.posun(31)
    assert p.sluzba.odosli_dalsiu() == {"id": id, "stav": "odoslana", "seq": 4} and p.zamky == {}


def test_kym_jeden_odosiela_druhy_smie_zapisovat_a_zastaveny_rad_nespusti(svet):
    svet.navrh()
    p, povodne = DvaProcesy(svet), svet.redimo.volaj

    def volaj(metoda, cesta, data=None):
        if cesta == "/messages":
            assert p.clovek.navrhni("navrh.novy", {"subject": "Ďalší", "params": VZORKY["navrh.novy", "params"]})
            for praca in (p.clovek.pokracuj, p.clovek.over_odoslane):
                with pytest.raises(kka.Obsadene):
                    praca()
        return povodne(metoda, cesta, data)
    svet.redimo.volaj = volaj
    assert p.sluzba.odosli_dalsiu()["stav"] == "odoslana"


def test_druhe_schvalenie_odoslanu_spravu_neposle_znova(svet):
    """Človek schvaľuje druhýkrát a medzi jeho čítaním a zápisom sa ozve služba, ktorá správu práve odosiela."""
    id = svet.navrh()
    p, odtlacok = DvaProcesy(svet), svet.sprava(id)["telo_sha256"]
    povodne, videne = p.clovek.db.jeden, []

    def jeden(sql, *args):
        r = povodne(sql, *args)
        if sql.startswith("SELECT * FROM kanal_odchadzajuce WHERE id=") and not videne:
            videne.append(sql)
            with suppress(kka.Obsadene):
                p.sluzba.odosli_dalsiu()
        return r
    p.clovek.db.jeden = jeden
    p.clovek.schval(id, odtlacok, "clovek")
    assert videne
    for _ in range(3):
        svet.posun(31)
        p.sluzba.odosli_dalsiu()
    assert len(svet.redimo.obalky) == 1 and svet.sprava(id)["stav"] == "odoslana"


def test_schvalenie_plati_az_ked_sa_naozaj_zapise(svet, monkeypatch):
    """Riadok medzitým zmenil program, ktorý zámok nepozná: schválenie sa neohlási ako hotové a stav sa nevráti späť."""
    id = svet.navrh(schval=False)
    povodne = svet.db.zmen
    monkeypatch.setattr(svet.db, "zmen", lambda sql, *args: povodne(
        sql.replace("WHERE id=%s", "WHERE 0 AND id=%s") if "schvalene_sha256" in sql else sql, *args))
    with pytest.raises(kka.ChybaKanala) as e:
        svet.kanal.schval(id, svet.sprava(id)["telo_sha256"], "clovek")
    assert e.value.druh == "stav" and svet.sprava(id)["stav"] == "navrh"
    monkeypatch.undo()
    svet.kanal.schval(id, svet.sprava(id)["telo_sha256"], "prvý")
    svet.kanal.schval(id, svet.sprava(id)["telo_sha256"], "druhý")
    assert svet.sprava(id)["schvalil"] == "prvý"


def test_obsadena_databaza_sluzbu_neukonci(svet, monkeypatch, capsys):
    vysledky, pauzy = [kka.Obsadene(), {"prijatie": {"viac": True}}, KeyboardInterrupt()], []

    def cyklus():
        v = vysledky.pop(0)
        if isinstance(v, BaseException):
            raise v
        return v
    monkeypatch.setattr(kka, "_zostav_kanal", lambda **_: svet.kanal)
    monkeypatch.setattr(svet.kanal, "cyklus", cyklus)
    monkeypatch.setattr(kka.time, "sleep", pauzy.append)
    with pytest.raises(KeyboardInterrupt):
        kka.main(["sluzba"])
    assert len(pauzy) == 2 and 25 <= pauzy[0] <= 35 and pauzy[1] == 11

    def obsadene():
        raise kka.Obsadene
    monkeypatch.setattr(svet.kanal, "pokracuj", obsadene)
    assert kka.main(["pokracuj"]) == 1 and "nič sa nezmenilo" in capsys.readouterr().err      # príkaz človeka to povie vetou


def test_uviaznuteho_drzitela_zamku_databaza_odpoji(monkeypatch):
    volania = []
    falosny = SimpleNamespace(connect=lambda **k: volania.append(k), cursors=SimpleNamespace(DictCursor=None))
    monkeypatch.setitem(sys.modules, "pymysql", falosny)
    kka._mariadb()
    assert volania[0]["init_command"] == "SET SESSION wait_timeout=600"
    # Pri bežnej práci sa služba ozve oveľa skôr, inak by ju databáza odpájala bez dôvodu.
    assert kka.STROP_TICHA_S >= 10 * max(kka._pauza({}, 1), 4 * kka.CAS_SPOJENIA)


def test_kanal_zastavi_aj_opakovanie_po_odvolani():
    from types import SimpleNamespace
    hlas = iter((True, False))
    profil = SimpleNamespace(modul=lambda m: m == "kanal", suhlas=lambda vec: next(hlas))
    spoj = kka.SpojenieDomacnosti(lambda: profil)
    spoj.prihlasenie = Token()
    spoj._opener = Opener(http_chyba(401), Odpoved(201))
    with pytest.raises(kka.ChybaKanala) as chyba:
        spoj.volaj("GET", "/me")
    assert chyba.value.druh == "suhlas" and len(spoj._opener.poziadavky) == 1


def test_necitatelny_profil_pred_prihlasenim():
    def chyba():
        raise OSError
    spoj = kka.SpojenieDomacnosti(chyba)
    spoj._opener = Opener()
    with pytest.raises(kka.ChybaKanala) as vysledok:
        spoj.posli("POST", kka.ADRESA_PRIHLASENIA, b"", {})
    assert vysledok.value.druh == "suhlas" and not spoj._opener.poziadavky


def test_stare_samocinne_schvalenie_vyzaduje_nove_potvrdenie(svet):
    id = svet.navrh("stav.technicky", schval=False)
    svet.kanal.schval(id, svet.sprava(id)["telo_sha256"], "automat")
    assert svet.kanal.odosli_dalsiu() is None
    assert svet.sprava(id)["stav"] == "schvalena" and svet.sprava(id)["seq"] is None
    svet.kanal.schval(id, svet.sprava(id)["telo_sha256"], "clovek")
    assert svet.odosli()["stav"] == "odoslana"


def test_obnova_nezopakuje_stare_automaticke_odoslanie(svet):
    id = svet.navrh("stav.technicky")
    assert svet.odosli()["stav"] == "odoslana"
    svet.db.zmen("UPDATE kanal_odchadzajuce SET schvalil='automat' WHERE id=%s", id)
    assert svet.kanal.over_odoslane() is False


def test_obnova_vyradi_staru_automaticku_a_obsadi_cislo(svet):
    _, stara, dalsia = odosli_spravy(svet, 3)
    svet.db.zmen("UPDATE kanal_odchadzajuce SET schvalil='automat' WHERE id=%s", stara)
    svet.redimo.obnov(2)
    svet.posun(86400)
    nova = svet.navrh()
    assert svet.odosli()["chyba"] == "seq_conflict"
    svet.redimo.obalky.clear()
    svet.restart()
    assert svet.odosli() == {"id": stara, "stav": "odmietnuta", "chyba": "chyba_schvalenie"}
    assert not svet.redimo.obalky
    assert svet.sprava(stara)["seq"] is None and svet.sprava(stara)["obalka"] is None
    do_konca(svet)
    assert [o["seq"] for o in svet.redimo.obalky] == [2, 3, 4]
    ping, druha, tretia = svet.redimo.obalky
    assert ping["id"] != stara and svet.sprava(ping["id"])["akcia"] == "ping"
    assert (druha["id"], tretia["id"]) == (dalsia, nova)
    assert svet.prud["zosuladit_do"] is None and svet.prud["dalsie_seq"] == 5
