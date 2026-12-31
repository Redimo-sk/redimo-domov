"""Obnova nového počítača zo zálohy u iného domu skupiny, od začiatku do konca (docs/ZALOHY.md).

Stroje sú falošné, ale krok 14, bin/domov, program skupiny, šifrovanie aj sťahovanie sú skutočné. Domy sú vymyslené,
databáza je SQLite a sieť medzi domami v pamäti (test_siet_skupina.py). Papierový kód vkladá do trezora test ako človek.
Úplná záloha má všetky tabuľky zo schema/, správy pre podporu posiela skutočný program kanála falošnému Redimu (test_kanal.py).
"""

import base64
import io
import json
import re
import sys
import tarfile
from datetime import timedelta

import pytest

from testy.test_kroky import zamok_kroku  # noqa: F401

import test_siet_sklad as tss
from test_kanal import DOM, PAR_DOMOV, PAR_NAHRADNY, PAR_REDIMO, VZORKY, Redimo
from test_krok14 import SIETE, Mozog, domov, k, stav  # noqa: F401
from test_siet_clenstvo import cislo, odmietne
from test_siet_skupina import POKOJ, SCHEMA, TREZOR, Siet, odober, suhlas
from test_siet_zapis import RA, h32

import kardea_domacnost
import kardea_kanal as kka
from rd import skupina as S
from rd import zaloha as Z
from rd.kroky import k14_siet as k14
from rd.kroky.k03_trezor import KLUC
from rd.stroj import ChybaPrikazu
from siet import skupina as sk
from siet import sluzba_skupiny as ss
from siet.zapis import ChybaSiete

NOVY_TREZOR = h32("trezor noveho pocitaca")
D = "/var/tmp/redimo-zaloha.aB3dE5fG7h"
PROFIL = f"{k14.PROFIL}/domacnost.json"
TABULKA = r"CREATE TABLE IF NOT EXISTS `(\w+)` \((.*?)\n\) ENGINE"
CELA_SCHEMA = "".join(c.read_text(encoding="utf-8") for c in sorted((RA / "schema").glob("*.sql")))
ZAKLAD = {m for m, _ in re.findall(TABULKA, (RA / "schema" / "001_zaklad.sql").read_text(encoding="utf-8"), re.S)}


class StrojDomu(Mozog):
    """Stroj mozog jedného domu. Program skupiny je skutočný, súbory a databáza sú v pamäti."""

    def __init__(self, uzol, kluc, disk):
        self.uzol, self.kluc, self.disk = uzol, kluc, disk
        super().__init__()

    def program(self, co, *arg, vstup=None):
        subor = self.disk / "zaloha.tgz"
        if co == "zaloha-uloz":
            subor.write_bytes(self.subory[arg[0]])
        stary_kod = "/run/kardea/trezor/skupina_stary_kod" in self.subory
        try:
            kod, riadky = sk.prikaz(self.uzol.j, co, *([str(subor)] if co in ("zaloha-uloz", "zaloha-rozbal") else arg),
                                    vstup=vstup or "", kluc_trezora=lambda: TREZOR if stary_kod else self.kluc)
        except ChybaSiete as e:
            return 1, str(e)
        finally:
            if co == "zaloha-rozbal" and subor.exists():
                self.subory[arg[0]] = subor.read_bytes()
            subor.unlink(missing_ok=True)
        return kod, "\n".join(riadky) + "\n"

    def _mariadb(self, prikaz, vstup):
        if m := re.fullmatch(r"SELECT COUNT\(\*\) FROM (skupina_\w+)(?: WHERE meno='(\w+)')?", prikaz[-1]):
            if 4 not in self.schemy:
                return ""                                                   # tabuľka ešte nie je
            riadky = self.uzol.db.riadky(f"SELECT * FROM {m[1]}")
            return f"{len([r for r in riadky if m[2] in (None, r.get('meno'))])}\n"
        if prikaz[-1].startswith("source "):
            obsah = json.loads(self.subory[prikaz[-1].removeprefix("source ")],
                               object_hook=lambda x: base64.b64decode(x["bajty"]) if set(x) == {"bajty"} else x)
            for tabulka, riadky in obsah.items():
                if tabulka not in ZAKLAD | self.tabulky:                    # klient databázy skončí pri prvej chybe
                    raise ChybaPrikazu(f"Table 'kardea.{tabulka}' doesn't exist")
                for r in riadky:
                    hodnoty = ", ".join(["%s"] * len(r))
                    self.uzol.db.zmen(f"REPLACE INTO {tabulka} ({', '.join(r)}) VALUES ({hodnoty})", *r.values())
        self.schemy |= {int(v) for v in re.findall(r"`rd_schema` \(`verzia`,`popis`\) VALUES \((\d+),", vstup or "")}
        return super()._mariadb(prikaz, vstup)

    def _subor(self, prikaz):
        """Príkazy so súbormi, ktoré záloha a obnova používajú."""
        def presun(z, na):
            for c in [c for c in self.subory if c.startswith(z + "/")]:
                self.subory[na + c.removeprefix(z)] = self.subory[c]
        if prikaz[0] == "mariadb-dump":
            vynechat = {p.rpartition(".")[2] for p in prikaz if p.startswith("--ignore-table=")}
            obsah = {t: self.uzol.db.riadky(f"SELECT * FROM {t}") for t in sorted(tss.tabulky(self.uzol.j)) if t not in vynechat}
            self.subory[f"{D}/obsah/databaza.sql"] = json.dumps(
                obsah, default=lambda b: {"bajty": base64.b64encode(b).decode("ascii")}).encode()
        elif prikaz[0] == "cp":
            presun(prikaz[2], prikaz[3])
        elif "-czf" in prikaz:
            von = io.BytesIO()
            with tarfile.open(fileobj=von, mode="w:gz") as f:
                for c in [c for c in self.subory if c.startswith(f"{D}/obsah/")]:
                    t = tarfile.TarInfo(c.removeprefix(f"{D}/obsah/"))
                    t.size = len(self.subory[c])
                    f.addfile(t, io.BytesIO(self.subory[c]))
            self.subory[f"{D}/zaloha.tgz"] = von.getvalue()
        elif "-xzf" in prikaz:
            with tarfile.open(fileobj=io.BytesIO(self.subory[f"{D}/zaloha.tgz"])) as f:
                for c in f:
                    self.subory[f"{D}/obsah/{c.name}"] = f.extractfile(c).read()

    def spusti(self, prikaz, **kw):
        out = super().spusti(prikaz, **kw)
        self._subor(prikaz)
        return type(out)(out.kod, f"{D}\n", "") if prikaz[0] == "mktemp" else out


@pytest.fixture
def dom(k, domov, monkeypatch, capsys, tmp_path, zamok_kroku):
    """Spustí bin/domov na zvolenom stroji a vráti (kód, čo človek uvidel)."""
    monkeypatch.setattr(tss, "SCHEMA", SCHEMA)
    monkeypatch.setattr(sk, "KUSOK", 1000)

    def spusti(stroj, *prikaz, vstup=""):
        k.stroje["mozog"] = stroj
        k.hlasenia.clear()
        monkeypatch.setattr(sys, "stdin", io.StringIO(vstup))
        kod = domov(list(prikaz))
        von = capsys.readouterr()
        spusti.videl += (text := "\n".join([*k.hlasenia, von.out, von.err]))
        return kod, text
    spusti.videl = ""
    return spusti


def test_novy_pocitac_po_kroku_04_sa_obnovi_zo_zalohy_ineho_domu(k, dom, tmp_path):
    s = Siet()
    breza, buk, dub = (s.uzol(m) for m in ("breza", "buk", "dub"))
    breza.zmen("skupina", skupina="nova")
    s.pripoj(breza, buk)
    s.pripoj(breza, dub)
    s.minuty(2)

    # Starý počítač dá zálohu dvom domom a potom zhorí. Sieť domácností ani centrála o tom nevedia.
    stary = StrojDomu(breza, TREZOR, tmp_path)
    assert dom(stary, "siet", "suhlasim")[0] == 0 and S.SLUZBA in stary.bezi
    stary.subory[f"{k14.PROFIL}/roly.json"] = b'{"svetla.kuchyna": "light.kuchyna"}'
    assert dom(stary, "skupina", "zaloha")[0] == 0
    assert not [c for c in stary.subory if c.startswith(D)]                 # nezašifrovaná kópia neostala
    s.minuty(2)
    del s.uzly["breza"]

    # Nový počítač má za sebou kroky 00 až 04: trezor s vlastným kľúčom, žiadny profil.
    novy = StrojDomu(s.uzol("novy", dom=False), NOVY_TREZOR, tmp_path)
    del novy.subory[PROFIL]
    kod, text = dom(novy, "skupina", "obnov")
    assert kod == 1 and "kroky 00 až 04" in text
    novy.subory[KLUC] = b""
    assert dom(novy, "skupina", "stav") == (0, f"{Z.SAMA}\n\n")
    kod, text = dom(novy, "skupina", "obnov", vstup="nic sa necita")
    assert kod == 3 and k14.OBRAZOVKA in text and "siet suhlasim" in text and novy.zapisy == []
    assert k14.OBRAZOVKA in dom(novy, "siet", "stav")[1]
    kod, text = dom(novy, "siet", "suhlasim")
    assert kod == 0 and text.startswith(k14.PRED_OBNOVOU) and novy.zapisy == [k14.SUHLAS]

    # Kód vydá iný dom. Do príkazu sa nedostane, záloha sa sťahuje bez profilu.
    qr = sk.prikaz(buk.j, "vydaj-zalohu", "Dom breza")[1][-1].removeprefix("Text QR kódu: ")
    assert dom(novy, "skupina", "obnov", vstup=qr + "\n")[0] == 0
    assert {k14.SLUZBA, S.SLUZBA} <= novy.bezi and novy.trezor[S.TREZOR_KLUC] and PROFIL not in novy.subory
    kod, text = dom(novy, "skupina", "obnov", "dokonci")
    assert kod == 1 and "ešte nie je stiahnutá" in text
    s.kolo()
    assert "obnov dokonci" in dom(novy, "skupina", "stav")[1]

    # Zálohu otvorí len papierový kód starého počítača, ktorý vloží človek v konzole.
    kod, text = dom(novy, "skupina", "obnov", "dokonci")
    assert kod == 1 and f"domov-trezor vloz {Z.STARY_KOD}" in text and PROFIL not in novy.subory
    novy.trezor[Z.STARY_KOD] = True
    kod, text = dom(novy, "skupina", "obnov", "dokonci")
    assert kod == 3 and "potvrdenie správcu v telefóne" in text and "bin/domov dalsi" in text
    assert novy.subory[f"{k14.PROFIL}/roly.json"] == stary.subory[f"{k14.PROFIL}/roly.json"]
    assert ["chown", "-R", "root:kardea", k14.PROFIL] in novy.volania
    assert not novy.trezor[Z.STARY_KOD] and not [c for c in novy.subory if c.startswith(D) or c == Z.OBNOVA_ZACATA]
    for tajne in (qr, qr.rpartition(":")[2], "tajne"):
        assert tajne not in str(novy.volania) + dom.videl

    # Správca potvrdí nový počítač a ostatné domy ho uznajú. Skupina má ten istý kľúč, krok 14 prejde.
    assert buk.j.domy()[breza.dom.cislo]["kluc"] == breza.j.kluc and ss.stav(novy.uzol.j)["caka_na_spravcu"]
    novy.uzol.dom = breza.dom
    odmietne("zladenie", novy.uzol.potvrd, druh="umiestnenie")              # ešte nevie, čo sa zmenilo po zálohe
    s.kolo()
    novy.uzol.potvrd(druh="umiestnenie")
    assert not ss.stav(novy.uzol.j)["caka_na_spravcu"]
    s.minuty(12)
    novy.uzol.udaje["stav"] = {"dom": {**POKOJ, "nedostupnych": 7}}
    s.minuty(2)
    for u in (buk, dub):
        assert u.j.domy()[breza.dom.cislo]["kluc"] == novy.uzol.j.kluc and u.j.kluc_skupiny() == novy.uzol.j.kluc_skupiny()
        assert u.j.kopie(breza.dom.cislo, "stav")[0].telo["nedostupnych"] == 7
    k.stroje["mozog"] = novy
    k14.KROK.sprav(k)
    novy.stav_sluzby()
    novy.stav_skupiny()
    assert [ok for ok, _ in stav(k)] == [True, True]
    # Hotovú domácnosť obnova neprepíše, ani obnovenú, ani tú, ktorá tu bola vždy.
    for stroj, prikaz in ((novy, ("obnov", "dokonci")), (StrojDomu(buk, TREZOR, tmp_path), ("obnov",))):
        stroj.subory[KLUC] = b""
        kod, text = dom(stroj, "skupina", *prikaz, vstup=qr)
        assert kod == 1 and ("už domácnosť je" in text)


def test_obnova_bez_udajov_centraly_povie_co_pouzit(k, dom, tmp_path):
    """Kým vydanie nemá údaje centrály, sieť nejde a nový počítač sa u iného domu obnoviť nedá. Nič sa nepokazí."""
    k.vydanie(hlavny=None)
    novy = StrojDomu(Siet().uzol("novy", dom=False), NOVY_TREZOR, tmp_path)
    del novy.subory[PROFIL]
    novy.subory[KLUC] = b""
    kod, text = dom(novy, "skupina", "obnov")
    assert kod == 1 and "zálohy na disku" in text and novy.zapisy == [] and novy.zmeny() == []


def test_zalozenie_skupiny_zapne_sluzbu_a_bez_siete_sa_nezacne(k, dom, tmp_path):
    s = Siet()
    breza = s.uzol("breza")
    stroj = StrojDomu(breza, TREZOR, tmp_path)
    kod, text = dom(stroj, "skupina", "zaloz")
    assert kod == 1 and "krok 14-siet" in text
    assert dom(stroj, "siet", "suhlasim")[0] == 0 and S.JEDNOTKA not in stroj.subory
    assert dom(stroj, "skupina", "zaloz")[0] == 3 and S.SLUZBA in stroj.bezi and stroj.trezor[S.TREZOR_KLUC]
    stroj.bezi.discard(k14.SLUZBA)
    for prikaz in ("odid", "pridaj", "zaloz"):
        kod, text = dom(stroj, "skupina", prikaz)
        assert kod == 1 and "Sieť domácností nebeží" in text                # o odchode by sa ostatní nedozvedeli
    stroj.bezi.add(k14.SLUZBA)
    s.teraz += sk.timedelta(days=1)                                         # založenie nikto nepotvrdil
    dom(stroj, "skupina", "pridaj")
    assert S.SLUZBA not in stroj.bezi and S.JEDNOTKA not in stroj.subory
    assert stroj.pouzivatelia == SIETE


# --- dom, ktorý používal podporu a mal všetko zapnuté --------------------------------------------------------------------


def cela_databaza():
    """Všetky tabuľky domu zo schema/ v SQLite. Pravidlá hodnôt ostávajú, kľúče na hľadanie nie."""
    for meno, obsah in re.findall(TABULKA, CELA_SCHEMA, re.S):
        stlpce = []
        for r in (r.strip().rstrip(",") for r in obsah.strip().splitlines()):
            if re.match(r"(?:VECTOR |FULLTEXT )?(?:KEY|INDEX)|CONSTRAINT", r):
                continue
            r = re.sub(r"CHARACTER SET \w+|COLLATE \w+|COMMENT '[^']*'| unsigned|ON UPDATE current_timestamp\(\)", "", r)
            r = re.sub(r"GENERATED ALWAYS AS .* STORED", "DEFAULT NULL", r)
            r = re.sub(r"UNIQUE KEY `\w+`", "UNIQUE", r)
            r = re.sub(r"(`\w+`) enum\((.*?)\)", r"\1 text CHECK (\1 IN (\2))", r)
            r = re.sub(r"(?:big)?int(?:\(\d+\))? NOT NULL AUTO_INCREMENT", "integer", r)
            stlpce.append(re.sub(r"current_timestamp\(\)|utc_timestamp\(6\)", "CURRENT_TIMESTAMP", r))
        yield f"CREATE TABLE `{meno}` ({', '.join(stlpce)})"


def napln_ostatne(db, uz_maju):
    """Do každej ďalšej tabuľky jeden vymyslený riadok. Vráti mená naplnených."""
    sql = {r["name"]: r["sql"] for r in db.riadky("SELECT name, sql FROM sqlite_master WHERE type='table'")}
    for t in (t for t in sql if t not in uz_maju and not t.startswith("sqlite_")):
        r = {}
        for c in db.riadky(f"PRAGMA table_info({t})"):
            moznosti = re.search(rf"`{c['name']}` IN \('([^']*)'", sql[t])
            r[c["name"]] = moznosti[1] if moznosti else 1 if "int" in c["type"].lower() else "1"
        db.zmen(f"INSERT INTO {t} ({', '.join(f'`{m}`' for m in r)}) VALUES ({', '.join(['%s'] * len(r))})", *r.values())
        yield t


class Podpora:
    """Program kanála nad databázou jedného počítača. Redimo je pre starý aj nový to isté."""

    def __init__(self, s, uzol, redimo, tmp_path, par=PAR_DOMOV):
        self.s, self.db = s, uzol.db
        self.k = kka.Kanal(uzol.db, redimo, par, {p.kid: p.jwk for p in (PAR_REDIMO, PAR_NAHRADNY)}, kka.Nastavenie(DOM, ()),
                           profil=kardea_domacnost.nacitaj(RA / "domacnost-vzor"), cesta_stop=tmp_path / "kanal_STOP",
                           teraz=lambda: s.teraz, ponuky=tmp_path / "ponuky")

    def navrh(self, schval=True):
        self.s.teraz += timedelta(seconds=1)                                    # poradie správ z tej istej sekundy by bolo náhodné
        id = self.k.navrhni("navrh.novy", {"subject": "Skúška", "params": VZORKY["navrh.novy", "params"]})
        if schval:
            self.k.schval(id, self.stav(id)["telo_sha256"], "clovek")
        return id

    def stav(self, id):
        return self.db.jeden("SELECT * FROM kanal_odchadzajuce WHERE id=%s", id)

    def odosli(self):
        self.s.teraz += timedelta(seconds=31)
        return self.k.odosli_dalsiu()


def pamat_z_databazy(u):
    """Pamäť a poučenia ide do skupiny z tej istej databázy, ktorá sa zálohuje."""
    u.d.zdroje["pamat"] = lambda: {f"znalost/{r['id']}": {"text": r["hodnota"], "kategoria": None} for r in u.db.riadky(
        "SELECT id, hodnota FROM znalosti WHERE kluc<>'súkromné'")}
    u.d.zdroje["poucenia"] = lambda: {r["id"]: {"potreba": None, "sprav": r["sprav"], "nerob": None} for r in u.db.riadky(
        "SELECT id, sprav FROM poznatky")}


def veta(u, id, kluc, hodnota):
    u.db.zmen("INSERT INTO znalosti (id, kluc, hodnota) VALUES (%s,%s,%s)", id, kluc, hodnota)


def poucenie(u, id, sprav):
    u.db.zmen("INSERT INTO poznatky (id, osoba, situacie, potreba, sprav, dokazy, opora, stav, autor) "
              "VALUES (%s,'dom','[]','',%s,'[]','[]','plati','dom')", id, sprav)


def obnov_na_novom(dom, s, vydava, meno, tmp_path):
    """Kroky 00 až 04, súhlas so sieťou, kód z iného domu, papierový kód a obnova. Vráti stroj a text pre človeka."""
    novy = StrojDomu(s.uzol("novy", dom=False), NOVY_TREZOR, tmp_path)
    del novy.subory[PROFIL]
    novy.subory[KLUC] = b""
    assert dom(novy, "siet", "suhlasim")[0] == 0
    qr = sk.prikaz(vydava.j, "vydaj-zalohu", meno)[1][-1].removeprefix("Text QR kódu: ")
    assert dom(novy, "skupina", "obnov", vstup=qr + "\n")[0] == 0
    s.kolo()
    novy.trezor[Z.STARY_KOD] = True
    kod, text = dom(novy, "skupina", "obnov", "dokonci")
    assert kod == 3 and "potvrdenie správcu v telefóne" in text, text
    return novy, text


def zi(novy, stary):
    """Nový počítač prevzal domácnosť: číta svoju databázu a správca má svoj telefón."""
    novy.dom = stary.dom
    novy.j.nastav("nazov", f"Dom {stary.meno}")
    pamat_z_databazy(novy)


@pytest.fixture
def trojdom(dom, monkeypatch):
    monkeypatch.setattr(tss, "schema_pre_sqlite", cela_databaza)
    monkeypatch.setattr(sk, "KUSOK", 4000)
    s = Siet()
    breza, buk, dub = s.uzol("breza", ("Cyril", "dospely")), s.uzol("buk", ("Cyril", "dospely")), s.uzol("dub")
    breza.zmen("skupina", skupina="nova")
    s.pripoj(breza, buk)
    s.pripoj(breza, dub)
    s.minuty(2)
    return s, breza, buk, dub


def test_dom_s_podporou_a_vsetkym_zapnutym_sa_obnovi_cely_a_nic_neodide_dvakrat(k, dom, trojdom, tmp_path):
    s, breza, buk, dub = trojdom
    adam, cyril, ja = cislo("o_", "Adam"), cislo("o_", "Cyril"), breza.dom.cislo
    suhlas("Cyril", breza, buk)                                             # bez neho by povel z buku do brezy neprešiel
    stary = StrojDomu(breza, TREZOR, tmp_path)
    assert dom(stary, "siet", "suhlasim")[0] == 0

    # V čase zálohy má dom všetko: pamäť, podporu, členov, zápisy do siete, rozbehnutý oznam aj povel.
    redimo = Redimo()
    podpora = Podpora(s, breza, redimo, tmp_path)
    odoslana, schvalena, navrh = podpora.navrh(), podpora.navrh(), podpora.navrh(schval=False)
    podpora.odosli()
    assert podpora.odosli()["stav"] == "odoslana" and len(redimo.prijate) == 2
    neskor = podpora.navrh()                                                # človek ju schválil, odíde až po zálohe
    for id, kluc, hodnota in ((1, "kotol", "Kotol je v pivnici."), (2, "rohožka", "Náhradný kľúč je pod rohožkou."),
                              (3, "súkromné", "Toto ostáva len doma.")):
        veta(breza, id, kluc, hodnota)
    poucenie(breza, "p1", "V noci stíš."), poucenie(breza, "p2", "Ráno rozsvieť naplno.")
    pamat_z_databazy(breza)
    breza.db.zmen("INSERT INTO clenovia_ucty (osoba, profil, meno, telefony) VALUES (%s,'jana','Jana','[]')", adam)
    for c, stav_navrhu in ((1, "odoslany"), (2, "schvaleny"), (3, "caka")):
        breza.db.zmen("INSERT INTO siet_navrhy (cislo, druh, stav, kedy) VALUES (%s,'sprava',%s,%s)", c, stav_navrhu, breza.j.cas)
        if c > 1:
            breza.db.zmen("INSERT INTO siet_navrhy_obsah (cislo, telo, balik) VALUES (%s,'{}',%s)", c, b"\x00balik")
    od = sk._cas(s.teraz)
    buk.udaje["poplachy"] = {"p1": {"druh": "voda", "kde": "Kúpeľňa", "od": od, "do": None}}
    s.minuty(2)
    buk.udaje["poplachy"] = {}
    s.minuty(16)
    assert len(breza.texty("poplach voda")) == 1 and len(buk.j.kopie(ja, "pamat")) == 2
    breza.von = buk.von = dub.von = False
    breza.j.oznam("Kotol sa vypol.")
    povel = buk.j.posli_povel(ja, cyril, "telefon", "lock.unlock", "lock.vchod")
    s.kolo()
    breza.d.povely()
    assert breza.j.povel(povel, "dnu")["stav"] == "telefon"
    svoje = {t for t in tss.tabulky(breza.j) if t.startswith(("skupina_", "kanal_", "siet_navrhy"))} | {
        "znalosti", "poznatky", "clenovia_ucty", "hlasenia", "udalosti"}
    ostatne = set(napln_ostatne(breza.db, svoje))
    assert {"konverzacie", "ulohy", "naklady_ai", "aplikacia_zariadenia", "siet_zapisy", "portal_ucty"} <= ostatne
    assert dom(stary, "skupina", "zaloha")[0] == 0
    v_zalohe = tss.tabulky(breza.j)
    s.minuty(2)

    # Po zálohe dom ešte pol dňa žil: poslal, čo čakalo, človek zmazal vetu aj poučenie a odobral člena.
    breza.von = buk.von = dub.von = True
    s.minuty()
    assert len(breza.texty("Kotol sa vypol")) == 1 and podpora.odosli()["stav"] == "odoslana"
    breza.db.zmen("DELETE FROM znalosti WHERE id=2")
    breza.db.zmen("DELETE FROM poznatky WHERE id='p2'")
    breza.dom.d = breza.j.domacnost()
    breza.j.prijmi_listiny([breza.dom.clen("Adam", "Cyril", "dospely", sk._cas(s.teraz), stav="zrusene")])
    s.minuty(16)
    pred = {u: len(u.napisane) for u in (buk, dub)}
    v_redime = dict(redimo.prijate)
    s.bez_spojenia.add("breza")                                             # počítač niekto odniesol, doma ešte beží

    novy, text = obnov_na_novom(dom, s, buk, "Dom breza", tmp_path)
    n = novy.uzol
    assert "Počet viet: 2" in text and "Počet: 1" in text and "bin/domov siet odide" in text

    # Je tu všetko okrem hesiel, prihlásení a údajov, ktoré sa stiahnu znova.
    chyba = {*Z.BEZ_TABULIEK, *Z._tabulky_siete()}
    for t in (ostatne | {"clenovia_ucty", "siet_navrhy_obsah", "skupina_listiny", "kanal_vlakna", "kanal_prud"}) - chyba:
        assert tss.tabulky(n.j)[t] == v_zalohe[t], t
    for t in ostatne & chyba:
        assert tss.tabulky(n.j)[t] == [], t
    assert [r["id"] for r in n.db.riadky("SELECT id FROM znalosti ORDER BY id")] == [1, 3]
    assert [r["id"] for r in n.db.riadky("SELECT id FROM poznatky")] == ["p1"]
    assert {r["cislo"]: r["stav"] for r in n.db.riadky("SELECT * FROM siet_navrhy")} == {1: "odoslany", 2: "caka", 3: "caka"}

    # Kým sa nespojí s domom, ktorý zálohu vydal, nepodpíše nič. Potom vie aj o členovi odobratom po zálohe.
    zi(n, breza)
    assert cyril in n.j.domacnost().stav.clenovia
    odmietne("zladenie", n.potvrd, druh="umiestnenie")
    s.kolo()
    assert cyril not in n.j.domacnost().stav.clenovia and n.j.domacnost().hlava == buk.j._retaze[ja].hlava
    n.potvrd(druh="umiestnenie")
    s.minuty(16)

    # Žije ďalej ten istý dom a starý počítač už pre ostatné neexistuje.
    s.bez_spojenia.clear()
    breza.udaje["stav"] = {"dom": {**POKOJ, "nedostupnych": 99}}
    zlodejov = breza.j.posli_povel(buk.dom.cislo, adam, "telefon", "light.turn_on", "light.kuchyna")
    n.udaje["stav"] = {"dom": {**POKOJ, "nedostupnych": 7}}
    s.minuty(3)
    for u in (buk, dub):
        assert u.j.skupina().zlozenie() == [ja, buk.dom.cislo, dub.dom.cislo]
        assert u.j.domy()[ja]["kluc"] == n.j.kluc and u.j.kluc_skupiny() == n.j.kluc_skupiny() is not None
        assert u.j.dom_uzla(breza.j.kluc) == (None, False) and u.vykonane == []
        assert u.j.kopie(ja, "stav")[0].telo["nedostupnych"] == 7
        assert [v.kluc for v in u.j.kopie(ja, "pamat")] == ["znalost/1"] and [v.kluc for v in u.j.kopie(ja, "poucenia")] == ["p1"]
    assert breza.j.povel(zlodejov)["stav"] in ("caka", "vyprsal")

    # Nič neodišlo druhýkrát: ani oznam, ani starý poplach, ani povel, ani správa pre podporu.
    assert n.texty("Kotol sa vypol") == n.texty("poplach voda") == [] and n.vykonane == []
    assert not any("Kotol sa vypol" in x or "poplach voda" in x for u in pred for _, x in u.napisane[pred[u]:])
    assert n.j.povel(povel, "dnu")["stav"] == "vyprsal"
    nova_podpora = Podpora(s, n, redimo, tmp_path, kka.proto.novy_par_podpisovy())
    assert nova_podpora.stav(neskor)["stav"] == "schvalena"                 # záloha nevie, že už odišla
    assert nova_podpora.odosli() == {"id": neskor, "stav": "odoslana"} and redimo.prijate == v_redime
    dalsia = nova_podpora.navrh()
    while nova_podpora.stav(dalsia)["stav"] != "odoslana":
        assert "zastavene" not in str(nova_podpora.odosli())
    assert list(redimo.prijate) == [odoslana, schvalena, neskor, dalsia] and nova_podpora.stav(navrh)["stav"] == "navrh"


def test_ukradnuty_dom_sa_vrati_na_novom_pocitaci_a_zmazane_ostane_zmazane(k, dom, trojdom, tmp_path):
    """Poradie z docs/ZALOHY.md: najprv odobrať, potom obnoviť, odísť a pridať znova."""
    s, breza, buk, dub = trojdom
    stary, ja = StrojDomu(dub, TREZOR, tmp_path), dub.dom.cislo
    assert dom(stary, "siet", "suhlasim")[0] == 0
    veta(dub, 1, "kotol", "Kotol je v pivnici."), veta(dub, 2, "rohožka", "Náhradný kľúč je pod rohožkou.")
    pamat_z_databazy(dub)
    s.minuty(16)
    assert dom(stary, "skupina", "zaloha")[0] == 0
    s.minuty(2)
    dub.db.zmen("DELETE FROM znalosti WHERE id=2")
    s.minuty(16)
    odober(breza, dub)
    s.minuty(2)
    assert not buk.db.riadky("SELECT * FROM skupina_cudzie WHERE dom=%s AND telo IS NOT NULL", ja)

    novy, text = obnov_na_novom(dom, s, buk, "Dom dub", tmp_path)           # názov pozná, aj keď kópie zmazal
    n = novy.uzol
    assert "Počet viet: 1" in text and [r["id"] for r in n.db.riadky("SELECT id FROM znalosti")] == [1]
    s.kolo()
    assert n.j.odobraty() and n.j.kopie() == []
    zi(n, dub)
    n.potvrd(druh="umiestnenie")
    s.kolo()
    assert buk.j.domy()[ja]["kluc"] == n.j.kluc and buk.j.kopie(ja) == []   # nový počítač uznal, v skupine ešte nie je
    assert sk.prikaz(n.j, "odid")[0] == sk.TREBA_CLOVEKA
    n.potvrd(druh="skupina")
    s.teraz += timedelta(minutes=1)
    s.pripoj(breza, n)
    s.minuty(17)
    for u in (breza, buk, n):
        assert u.j.skupina().zlozenie() == [breza.dom.cislo, buk.dom.cislo, ja] and u.j.kluc_skupiny() == n.j.kluc_skupiny()
    for u in (breza, buk):
        assert u.j.domy()[ja]["kluc"] == n.j.kluc and u.j.dom_uzla(dub.j.kluc) == (None, False)
        assert [v.kluc for v in u.j.kopie(ja, "pamat")] == ["znalost/1"]


def test_vydavajuci_dom_ktory_sa_sam_obnovil_ostava_platny(k, dom, trojdom):
    """Kód na obnovu iného domu nesmie zneistiť dom, ktorý ho vydal, len preto, že sa kedysi sám obnovoval."""
    s, breza, buk, dub = trojdom
    buk.j.nastav("obnovena", {"od": "2027-01-01T00:00:00Z", "do": "2027-01-02T00:00:00Z", "zladena": True})
    pred = buk.j.nastavenie("obnovena")
    breza.j.vloz_zalohu(b"zasifrovana zaloha brezy")
    s.minuty(2)
    novy = s.uzol("novy", dom=False)
    novy.j.zadaj_kod(sk.prikaz(buk.j, "vydaj-zalohu", "Dom breza")[1][-1].removeprefix("Text QR kódu: "), "obnova")
    s.kolo()
    assert buk.j.parovanie()["druh"] == "obnova" and buk.j.nastavenie("obnovena") == pred and not buk.j.nezladeny()
