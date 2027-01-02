"""Výpis údajov domácnosti: bin/domov udaje vyber, rd/udaje.py, jadro/kardea/bin/kardea_udaje.py a súpis docs/UDAJE.md.

Databáza je SQLite so všetkými tabuľkami zo schema/, trezor šifruje naozaj a výpis sa vždy otvára heslom z obrazovky, ako
ho otvorí človek. Home Assistant a stroje sú falošné, domácnosť je vymyslená. Heslá a kľúče sa skladajú za behu.
"""
import base64
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

from testy.test_kroky import zamok_kroku  # noqa: F401

REPO = Path(__file__).resolve().parents[1]
for _cesta in (REPO / "jadro", REPO / "jadro" / "kardea" / "bin"):
    sys.path.insert(0, str(_cesta))
import kardea_udaje as KU  # noqa: E402
from rd import kroky as K  # noqa: E402
from rd import udaje as U  # noqa: E402
from rd.kontext import ChybaNastavenia  # noqa: E402
from rd.stroj import ChybaPrikazu, Stroj, Vystup  # noqa: E402

TERAZ = 1_803_000_000
KLUC_TREZORA = hashlib.sha256(b"trezor na skusku").digest()
HESLO_KAMERY = "Slnko" + str(48213) + "xQ"                       # vymyslené, aby ho nenašla ani vlastná kontrola
TOKEN = "s" + "k-" + "a1B2" * 8
PEM = "-----BEGIN " + "PRIVATE KEY-----\n" + "Qk1" * 12 + "\n-----END " + "PRIVATE KEY-----"
JANA, PETER, EMA, OTA = ("o_" + z * 20 for z in "abcd")
DOM, CUDZI_DOM = "d_" + "a" * 20, "d_" + "b" * 20
UZOL, CUDZI_UZOL = "uzol-bcdfghjkmn", "uzol-zzzzzzzzzz"
CUDZIE = "cudziaspravanasniedoma"


# --- vymyslená domácnosť -------------------------------------------------------------------------

def tabulky_schemy() -> dict:
    """{tabuľka: stĺpce} zo všetkých súborov schema/."""
    text = "".join(c.read_text(encoding="utf-8") for c in sorted((REPO / "schema").glob("*.sql")))
    casti = re.findall(r"CREATE TABLE IF NOT EXISTS `(\w+)` \((.*?)\n\) ENGINE", text, re.S)
    assert len(casti) == text.count("CREATE TABLE")
    return {meno: re.findall(r"^\s*`(\w+)` ", obsah, re.M) for meno, obsah in casti}


class Databaza:
    """Spojenie ako z pymysql. Nič iné než čítanie nedovolí."""

    def __init__(self):
        self.c = sqlite3.connect(":memory:")
        self.tabulky, self.navyse, self.pokazene = tabulky_schemy(), (), {}
        for meno, stlpce in self.tabulky.items():
            self.c.execute(f"CREATE TABLE {meno} ({', '.join(f'`{s}`' for s in stlpce)})")
        for meno in ("trezor_domov", "trezor_domov_historia"):
            self.c.execute(f"CREATE TABLE {meno} (meno, bal, aktivny, ulozene)")

    def vloz(self, tabulka, **stlpce):
        self.c.execute(f"INSERT INTO {tabulka} ({', '.join(f'`{s}`' for s in stlpce)}) VALUES ({', '.join('?' * len(stlpce))})",
                       [json.dumps(h) if isinstance(h, (dict, list)) else h for h in stlpce.values()])

    @contextlib.contextmanager
    def cursor(self, slovnik=True):
        db, k = self, self.c.cursor()
        k.row_factory = (lambda k, r: {s[0]: h for s, h in zip(k.description, r)}) if slovnik else None

        class Kurzor:
            fetchall = staticmethod(k.fetchall)

            def execute(self, sql, hodnoty=None):
                assert sql.startswith("SELECT "), sql
                for meno, chyba in db.pokazene.items():
                    if re.search(rf"\b{meno}\b", sql):
                        raise chyba
                if "information_schema" in sql:
                    su = [*db.tabulky, "trezor_domov", "trezor_domov_historia", *db.navyse] if "AS meno" in sql else []
                    pocet = "SELECT 1 AS n" if "clenovia_ucty" in db.tabulky else "SELECT 0 AS n"
                    sql = " UNION ALL ".join(f"SELECT '{m}' AS meno" for m in su) or pocet
                k.execute(re.sub(r"%\((\w+)\)s", r":\1", sql), hodnoty or ())
        yield Kurzor()

    def close(self):
        pass


class Ha:
    """Home Assistant s dvomi zoznamami a jedným nastavením modulu. Pozná len otázky na čítanie."""

    def __init__(self):
        self.volania, self.chyba = [], None
        self.zoznamy = {"todo.redimo_domov_pamat_pripomienky": [
            {"uid": "1", "summary": "Ema má tréning", "status": "needs_action", "due": "2027-03-01"},
            {"uid": "2", "summary": "Kúpiť žiarovky", "status": "completed"}],
            "todo.redimo_domov_agenti_zelania": [{"uid": "3", "summary": "Nech svetlo zhasína skôr", "status": "needs_action"}]}
        self.stavy = {"input_datetime.redimo_domov_budik_cas_detska": "07:00:00", "light.vzor_chodba": "on"}

    def __call__(self, adresa, tajomstva):
        assert adresa == "192.0.2.10" and tajomstva == {"token": TOKEN}
        return self

    async def __aenter__(self):
        if self.chyba:
            raise self.chyba
        return self

    async def __aexit__(self, *chyba):
        pass

    async def zavolaj(self, typ, **polia):
        self.volania.append(typ)
        return {"get_states": lambda: [{"entity_id": e, "state": s, "attributes": {}} for e, s in self.stavy.items()] + [
            {"entity_id": e, "state": "1", "attributes": {"friendly_name": "Pripomienky domu" if "pamat" in e else "Želania"}}
            for e in self.zoznamy], "todo/item/list": lambda: {"items": self.zoznamy[polia["entity_id"]]}}[typ]()


class Mozog(Stroj):
    """Program zberu beží naozaj, len v tomto procese a nad priečinkom namiesto disku stroja."""
    meno = "mozog"

    def __init__(self, dom):
        self.dom, self.zapisane, self.prikazy = dom, {}, []

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.prikazy.append(prikaz)
        if self.dom.mozog_stoji:
            raise ChybaPrikazu("CT 102 not running")
        if prikaz[:3] != ["python3", "-I", U.PROGRAM]:
            return Vystup(0, "", "")
        kod, von = (0, KU.zasifruj(vstup)) if prikaz[3] == "zasifruj" else KU.vyber(*prikaz[4:], spojenie=self.dom.ha)
        return Vystup(kod, json.dumps(von), "")

    def citaj(self, cesta):
        raise ChybaPrikazu(f"cat {cesta}")

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.zapisane[cesta] = obsah


class Pocitac(Stroj):
    """Hostiteľ alebo stroj agenti: súbory a jeden príkaz."""
    meno = "pocitac"

    def __init__(self, **subory):
        self.subory, self.kod = dict(subory), 0

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        assert prikaz[0] in ("systemctl", "test"), prikaz
        return Vystup(self.kod if prikaz[0] == "systemctl" else int(prikaz[2] not in self.subory), "", "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise FileNotFoundError(cesta)
        return self.subory[cesta].encode()


class Dom:
    def __init__(self, tmp_path, monkeypatch):
        self.disk, self.kde, self.terminal = tmp_path / "mozog", tmp_path / "udaje", tmp_path / "terminal"
        self.db, self.ha, self.mozog_stoji, self.heslo = Databaza(), Ha(), False, None
        monkeypatch.setattr(KU, "KOREN", self.disk)
        monkeypatch.setattr(KU, "pripoj", lambda: self.db)
        monkeypatch.setattr(KU.trezor, "db", lambda: self.db.cursor(slovnik=False))
        monkeypatch.setattr(KU.trezor, "nacitaj_kluc", lambda: KLUC_TREZORA)
        monkeypatch.setattr(U, "KDE", str(self.kde))
        monkeypatch.setattr(U, "ZAZNAM", str(tmp_path / "vypisy.jsonl"))
        monkeypatch.setattr(U, "TERMINAL", str(self.terminal))
        monkeypatch.setattr(U.vydanie, "aktualna", lambda koren: "2027.2.0")
        monkeypatch.setattr(U.A, "KOREN", str(tmp_path))
        (tmp_path / ".overene-2027.2.0").write_text("")
        self.pocitac = Pocitac(**{U.kontext.NASTAVENIE_SUBOR: '{"zostava": "odporucana"}',
                                  U.A.STAV_SUBOR: '{"posledna": {"verzia": "2027.2.0", "z_verzie": "2027.1.0"}}'})
        self.agenti = Pocitac(**{U.POZNAMKY: "Chodba má dve svetlá.\n"})
        self.k = K.Kontext({"hostitel": self.pocitac, "mozog": Mozog(self), "agenti": self.agenti}, {}, None, print)
        for meno in ("domacnost", "miestnosti", "roly", "stroje"):
            self.subor(f"{KU.PROFIL}/{meno}.json", (REPO / "domacnost-vzor" / f"{meno}.json").read_text(encoding="utf-8"))
        self.subor("/etc/kardea/ha_token", TOKEN + "\n")
        self.napln()

    def subor(self, cesta, obsah):
        c = self.disk / cesta.lstrip("/")
        c.parent.mkdir(parents=True, exist_ok=True)
        c.write_bytes(obsah if isinstance(obsah, bytes) else (
            obsah if isinstance(obsah, str) else json.dumps(obsah)).encode())
        return c

    def tajomstvo(self, meno, hodnota, tabulka="trezor_domov"):
        aes = KU.trezor.sifra(KLUC_TREZORA)
        self.db.vloz(tabulka, meno=meno.encode(), bal=KU.trezor.zabal(aes, meno, hodnota.encode()), aktivny=1,
                     ulozene="2027-01-05 10:00:00")

    def napln(self):
        v = self.db.vloz
        vety = "Kľúče od pivnice sú v chodbe", "Emin inhalátor je v kuchyni", "Ema a Peter chodia plávať"
        for id_, veta in enumerate(vety, 1):
            v("znalosti", id=id_, kluc="téma", hodnota=veta, zdroj="clovek", updated_at="2027-01-12 10:00:00")
        v("poznatky", id="p1", osoba="ema", potreba="Bojí sa tmy", sprav="Nechaj svietiť lampu", nerob="", stav="plati")
        for osoba, profil, meno in ((JANA, "jana", "Jana"), (PETER, "peter", "Peter"), (EMA, "ema", "Ema"), (OTA, None, "Ota")):
            v("clenovia_ucty", osoba=osoba, profil=profil, meno=meno, ucet=f"ucet{meno}", telefony=[])
        v("skupina_nastavenie", meno="dom", hodnota=json.dumps(DOM))
        v("skupina_nastavenie", meno="kluc", hodnota=json.dumps(CUDZIE))
        v("skupina_nastavenie", meno="prispevky", hodnota=[{"telo": {"nadpis": "Rada pre iné domy"}}])
        listina = {"domacnost": DOM, "cislo": 1, "osoba": EMA, "uloha": "dieta", "miestnosti": ["detska"], "stav": "plati",
                   "kto": JANA, "kedy": "2027-01-06T10:00:00Z", "podpis": {"sig": "podpislistiny"}}
        v("skupina_listiny", retaz=DOM, poradie=0, id="1", listina={**listina, "osoba": JANA, "uloha": "vlastnik"})
        v("skupina_listiny", retaz=DOM, poradie=1, id="2", listina=listina)
        kedy = "2027-01-12T10:00:00Z"
        v("skupina_suhlasy", id="3", listina={
            "druh": "moj_dom", "osoba": EMA, "z": DOM, "do": CUDZI_DOM, "stav": "plati", "kedy": kedy})
        v("skupina_vlastne", polozka="stav", kluc="dom", osoba="", kedy=kedy, telo={"otvorene": ["Okno"]})
        v("skupina_vlastne", polozka="oslovenie", kluc="ema", osoba=EMA, kedy=kedy, telo={"oslovenie": "Emka"})
        for dom in (DOM, CUDZI_DOM):
            v("skupina_domy", dom=dom, uzol=UZOL)
        v("skupina_cudzie", dom=CUDZI_DOM, polozka="stav", kluc="dom", osoba="", telo=CUDZIE)
        v("skupina_oznamy", zdroj=CUDZI_DOM, id="4", osoby=[EMA], text=CUDZIE)
        v("skupina_povely", smer="dnu", id="5", dom=CUDZI_DOM, povel={"osoba": EMA, "ciel": CUDZIE})
        for id_, uzol, text in (("6", UZOL, "Žiarovka po výpadku nesvieti"), ("7", CUDZI_UZOL, CUDZIE)):
            v("siet_zapisy", id=id_, uzol=uzol, cislo=1, druh="poznatok", stav="platny", hlavicka={"cas": kedy, "sig": CUDZIE})
            v("siet_tela", id=id_, uzol=uzol, telo={"nadpis": text})
            v("siet_preukazy", uzol=uzol, seria=1)
        v("kanal_odchadzajuce", id="8", akcia="podpora.otazka", stav="odoslana", vytvorene="2027-01-14 10:00:00", obalka=CUDZIE,
          telo={"subject": "Kúrenie", "text": "Kotol nehreje.", "params": {}})
        v("hlasenia", id=1, cas="2027-01-15 07:00:00", text="Dobré ráno", kde="kuchyna")
        self.tajomstvo("KAMERY_HESLO", HESLO_KAMERY)
        self.subor(KU.UZOL, {"kto_som": UZOL})
        self.subor(f"{KU.NAVRHY}/stav.json", {"navrhy": [
            {"cislo": 1, "stav": "schvaleny", "cas": "2027-01-16T10:00:00Z", "sprava": "Chodba zhasne skôr", "odtlacok": "x"}]})
        self.subor(f"{KU.NAVRHY}/navrh-1.json", {
            "subory": {"chodba/NAVOD.md": base64.b64encode("Zhasne skôr.".encode()).decode()}})
        self.subor(f"{KU.DOPLNKY}/chodba/balicek.yaml.tpl", "automation: []\n")
        self.subor(f"{KU.DOPLNKY}/.git/config", CUDZIE)

    # --- človek pri termináli ---

    def odpovedz(self, otazka=""):
        """Odpíše si heslo z obrazovky a prepíše jeho koniec."""
        self.heslo = re.search(r"\b(?:[0-9A-Z]{4}-){4}[0-9A-Z]{4}\b", self.terminal.read_text(encoding="utf-8"))[0]
        return self.heslo[-4:].lower()

    def vyrob(self, osoba=None, teraz=TERAZ):
        kod, v = U.vyrob(self.k, osoba, U.ukaz_heslo(self.odpovedz), teraz)
        return kod, v, self.otvor(v["subor"]) if "subor" in v else None

    def otvor(self, cesta) -> dict:
        """To isté, čo robí stránka v prehliadači: {súbor v archíve: text}."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        text = Path(cesta).read_text(encoding="utf-8")
        h = json.loads(re.search(r'id="hlavicka">(.*?)</script>', text)[1])
        data = base64.b64decode(re.search(r'id="data">\n(.*?)\n</script>', text, re.S)[1])
        assert h["kol"] >= 600_000 and len(data) == h["bajtov"]
        kluc = hashlib.pbkdf2_hmac("sha256", self.heslo.replace("-", "").encode(), base64.b64decode(h["sol"]), h["kol"], 32)
        with zipfile.ZipFile(io.BytesIO(AESGCM(kluc).decrypt(base64.b64decode(h["iv"]), data, None))) as z:
            assert z.testzip() is None
            return {m: z.read(m).decode("utf-8") for m in z.namelist()}


@pytest.fixture
def dom(tmp_path, monkeypatch):
    return Dom(tmp_path, monkeypatch)


@pytest.fixture
def domov(dom, monkeypatch, zamok_kroku):
    """bin/domov s človekom, ktorý napíše „áno“ a odpíše si heslo."""
    zavadzac = importlib.machinery.SourceFileLoader("domov_udaje", str(REPO / "bin" / "domov"))
    modul = importlib.util.module_from_spec(importlib.util.spec_from_loader("domov_udaje", zavadzac))
    zavadzac.exec_module(modul)
    modul.odpovede = ["áno\n", dom.odpovedz]

    class Vstup(io.StringIO):
        def readline(self):
            o = modul.odpovede.pop(0) if modul.odpovede else ""
            return o() if callable(o) else o
    monkeypatch.setattr(sys, "stdin", Vstup())
    monkeypatch.setattr(modul, "vytvor_kontext", lambda: dom.k)
    monkeypatch.setattr(U, "preco_nie", lambda terminal: "")
    return modul


# --- súpis ---------------------------------------------------------------------------------------

def test_program_na_stroji_mozog_ma_pri_sebe_vsetko_co_potrebuje(tmp_path):
    """Beží v izolovanom režime a vidí len súbory, ktoré doň dal bin/domov. Chýbajúci by výpis zastavil až u človeka."""
    for meno in U.PROGRAMY:
        shutil.copy(REPO / "jadro" / "kardea" / "bin" / meno, tmp_path)
    v = subprocess.run([sys.executable, "-I", "-B", str(tmp_path / "kardea_udaje.py")], capture_output=True)
    assert v.returncode == 2 and b"kardea_udaje.py spolu" in v.stderr, v.stderr


def test_kazda_tabulka_je_v_supise_aj_v_dokumente():
    # Schému domácnosti odlíšime od miestnych pomocných databáz.
    v_kode = {c: c.read_text(encoding="utf-8") for c in (REPO / "jadro").rglob("*.py")}
    assert {c.name for c, t in v_kode.items() if "CREATE TABLE" in t} == {
        "kardea_trezor_domov.py", "podpisovac.py", "uzavierka.py", "kardea_pamat.py"}
    pamat = v_kode[REPO / "jadro" / "kardea" / "bin" / "kardea_pamat.py"]
    assert pamat.count("CREATE TABLE") == 1 and "sqlite3.connect(POCITADLO," in pamat
    assert "CREATE TABLE IF NOT EXISTS pokusy (den TEXT PRIMARY KEY, n INTEGER NOT NULL)" in pamat
    trezor = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", v_kode[Path(KU.trezor.__file__)])
    vsetky = {*tabulky_schemy(), *trezor}
    assert vsetky == {*KU.TABULKY, *KU.MIMO} and not KU.TABULKY.keys() & KU.MIMO.keys()
    assert {t.cast for t in KU.TABULKY.values()} <= U.CASTI.keys()
    dokument = (REPO / "docs" / "UDAJE.md").read_text(encoding="utf-8")
    assert [t for t in sorted(vsetky | {"pokusy"}) if f"`{t}`" not in dokument] == []
    from siet import clenstvo
    assert KU.OSOBNE == clenstvo.OSOBNE and KU.ZNACKA == U.ZNACKA


# --- celý výpis ----------------------------------------------------------------------------------

def test_cely_vypis_ma_vsetko_len_cita_a_nic_neprezradi(dom, domov, capsys):
    pred = {c: c.read_bytes() for c in dom.disk.rglob("*") if c.is_file()}, list(dom.db.c.iterdump())
    assert domov.main(["udaje", "vyber"]) == 0
    von = capsys.readouterr()
    cesta = next(dom.kde.glob("udaje-*.html"))
    a = dom.otvor(cesta)
    assert ({c: c.read_bytes() for c in dom.disk.rglob("*") if c.is_file()}, list(dom.db.c.iterdump())) == pred
    assert set(dom.ha.volania) == {"get_states", "todo/item/list"}
    # Pred výrobou povie, čo v ňom bude, kam ho dať a kedy ho zmaže. Heslo ide len na terminál, odkiaľ sa hneď zmaže.
    for slovo in ("ľudia", "domáca skupina", "zamknete", "nič neposiela", "sám zmaže", str(cesta)):
        assert slovo in von.out
    assert dom.heslo not in von.out + von.err + cesta.read_text(encoding="utf-8") + dom.terminal.read_text(encoding="utf-8")
    assert {f"{c}.{p}" for c in U.CASTI for p in ("json", "txt")} | {
        "PRECITAJTE.html", "vlastne-moduly/chodba/balicek.yaml.tpl", "navrhy/1/chodba/NAVOD.md"} == set(a)
    j = {c: json.loads(a[f"{c}.json"]) for c in U.CASTI}
    assert [o["meno"] for o in j["ludia"]["ludia"]] == ["Jana", "Peter", "Ema"]
    assert len(j["miestnosti"]["izby"]) == 5 and j["moduly"]["zapnute"]["hudba"] is True
    assert j["moduly"]["pomocnici"] == {"input_datetime.redimo_domov_budik_cas_detska": "07:00:00"}
    assert len(j["pamat"]["znalosti"]) == 3 and len(j["pamat"]["todo.redimo_domov_pamat_pripomienky"]) == 2
    assert [x["listina"]["uloha"] for x in j["clenovia"]["skupina_listiny"]] == ["vlastnik", "dieta"]
    assert [x["telo"] for x in j["siet"]["siet_zapisy"]] == [{"nadpis": "Žiarovka po výpadku nesvieti"}]
    assert [x["meno"] for x in j["skupina"]["skupina_nastavenie"]] == ["dom", "prispevky"]
    assert j["podpora"]["kanal_odchadzajuce"][0]["telo"]["text"] == "Kotol nehreje."
    assert j["navrhy"]["poznamky_agenta"] == "Chodba má dve svetlá.\n" and j["aktualizacie"]["verzie"][0]["bezi"] is True
    assert j["tajomstva"]["tajomstva"][0]["meno"] == "KAMERY_HESLO"
    # Osobné veci členov a cudzie údaje sa len spočítajú.
    html = a["PRECITAJTE.html"]
    for veta in ("Zapamätané vety: 3 z 3<", "Čo dom vie o ľuďoch: 0 z 1. Zvyšok sú osobné veci členov",
                 "Čo dáva váš dom vedieť ostatným: 1 z 2. Zvyšok sú osobné", "Ostatné domy skupiny: je ich 1.", "pozná 1."):
        assert veta in html
    vsetko = "\n".join(a.values())
    for nesmie in (CUDZIE, CUDZI_DOM, CUDZI_UZOL, "Bojí sa tmy", "Emka", "podpislistiny", TOKEN):
        assert nesmie not in vsetko
    assert "Ema" in a["clenovia.txt"] and EMA not in a["clenovia.txt"] and "12. 1. 2027" in a["pamat.txt"]
    # Záznam hovorí len kedy, v akom rozsahu a koľko.
    zaznam = json.loads(Path(U.ZAZNAM).read_text(encoding="utf-8"))
    assert zaznam.keys() == {"kedy", "rozsah", "zaznamov"} and zaznam["zaznamov"] == sum(
        U._kolko(h) for c in j.values() for h in c.values())
    if os.name == "posix":
        assert [c.stat().st_mode & 0o777 for c in (cesta, dom.kde, Path(U.ZAZNAM))] == [0o600, 0o700, 0o600]
    assert [c.name for c in dom.kde.iterdir()] == [cesta.name]


def test_osobne_vety_vo_vypise_podla_clena(dom):
    for i, (kto, veta) in enumerate(((PETER, "Cudzia veta pre meno Ema."), (EMA, "Moja tichá veta."))):
        dom.db.vloz("znalosti_clenov", id=2147483648 + i, osoba=kto, hodnota=veta,
                    kluc="súkromná téma", vektor="model", updated_at="2027-01-12 10:00:00")
    kod, _, spolu = dom.vyrob()
    assert kod == 0 and "Osobné vety: 0 z 2." in spolu["PRECITAJTE.html"]
    assert all("Cudzia veta" not in t and "Moja tichá veta" not in t for t in spolu.values())
    kod, _, ja = dom.vyrob("ema")
    assert kod == 0 and all("Cudzia veta" not in t for t in ja.values())
    vety = json.loads(ja["pamat.json"])["znalosti_clenov"]
    assert [r["hodnota"] for r in vety] == ["Moja tichá veta."]
    assert not set(vety[0]).intersection({"kluc", "vektor", "vektor_kedy"})


def test_vypis_osoby_nema_udaje_inych(dom):
    kod, v, a = dom.vyrob("ema")
    assert kod == 0 and set(a) == {"PRECITAJTE.html", "ludia.json", "ludia.txt", "clenovia.json", "clenovia.txt", "skupina.json",
                                   "skupina.txt", "pamat.json", "pamat.txt"}
    pamat, clenovia = json.loads(a["pamat.json"]), json.loads(a["clenovia.json"])
    assert [z["hodnota"] for z in pamat["znalosti"]] == ["Emin inhalátor je v kuchyni"] and pamat["poznatky"][0]["osoba"] == "ema"
    assert [z["summary"] for z in pamat["todo.redimo_domov_pamat_pripomienky"]] == ["Ema má tréning"]
    assert clenovia["skupina_listiny"][0]["listina"]["kto"] == KU.INY and clenovia["skupina_suhlasy"]
    assert "Zapamätané vety: 1 z 2. Zvyšok hovorí aj o niekom inom." in a["PRECITAJTE.html"]
    # Ota má v dome len účet, v profile už nie je. Ani on sa v cudzom výpise neobjaví.
    vsetko = "\n".join(a.values()) + Path(U.ZAZNAM).read_text(encoding="utf-8") + v["subor"]
    assert not re.search(r"(?i)jan[aeuy]|petr|peter|\bot[aeu]\b", vsetko)
    assert not any(o in vsetko for o in (JANA, PETER, OTA, "pivnice")) and "ema" not in v["subor"].replace(str(dom.kde), "")
    assert "jedna osoba" in Path(U.ZAZNAM).read_text(encoding="utf-8")


def test_zariadenie_v_aplikacii_ma_vo_vypise_len_jeho_majitel(dom):
    for i, (osoba, nazov) in enumerate(((EMA, "Mobil"), (JANA, "Janin telefón"), (None, "Stena"))):
        dom.db.vloz("aplikacia_zariadenia", id=f"z{i}", osoba=osoba, nazov=nazov, kluc=f"verejny{i}", verzia=3,
                    pridane="2027-01-12T10:00:00Z", naposledy="2027-01-13T10:00:00Z", odhlasene=None)
    _, _, a = dom.vyrob("ema")
    assert [z["nazov"] for z in json.loads(a["clenovia.json"])["aplikacia_zariadenia"]] == ["Mobil"]
    assert "- Mobil, Ema, pridané 12. 1. 2027" in a["clenovia.txt"] and "verejny" not in "".join(a.values())
    _, _, a = dom.vyrob()
    assert "Janin telefón, Jana," in a["clenovia.txt"] and "- Stena, spoločný tablet, pridané" in a["clenovia.txt"]


def test_merace_len_pre_tento_dom_a_osobny_vypis_podla_autora(dom):
    for d, m, c in ((DOM, "M1", "C1"), (CUDZI_DOM, "M2", "C2")):
        dom.db.vloz("aplikacia_merace", dom=d, id=m, cislo=m)
        dom.db.vloz("aplikacia_ciselniky", dom=d, id=c, merac=m)
    for i, (d, autor) in enumerate(((DOM, EMA), (DOM, JANA), (CUDZI_DOM, EMA), (DOM, OTA))):
        dom.db.vloz("aplikacia_odpocty", dom=d, poradie=i, id=f"O{i}", autor=autor,
                    ciselnik="C1" if d == DOM else "C2", hodnota=f"{i}.000")
    _, _, a = dom.vyrob()
    spolu = json.loads(a["moduly.json"])
    assert [r["id"] for r in spolu["aplikacia_merace"]] == ["M1"]
    assert [r["id"] for r in spolu["aplikacia_ciselniky"]] == ["C1"]
    stavy = spolu["aplikacia_odpocty"]
    assert [r["id"] for r in stavy] == ["O0", "O1", "O3"]
    assert all("autor" not in r and "osoba" not in r for r in stavy)
    for kto, cislo, zaznam in (("ema", EMA, "O0"), (OTA, OTA, "O3")):
        _, _, a = dom.vyrob(kto)
        moje = json.loads(a["moduly.json"])
        assert [(r["id"], r["osoba"]) for r in moje["aplikacia_odpocty"]] == [(zaznam, cislo)]
        assert "aplikacia_merace" not in moje and "aplikacia_ciselniky" not in moje


def test_meno_sa_spozna_aj_v_inych_padoch():
    vzor = KU._vzor([{"mena": {"Pavol Nový", "Jiří"}, "cisla": {PETER}}])
    for text in ("Pavlovi treba liek", "Nového auto", "bez Jiřího", "notify.mobile_app_pavol", f"kto: {PETER}"):
        assert vzor.search(KU._bez_diakritiky(text)), text
    assert not vzor.search("pavilon v zahrade")


def test_neznamy_clovek_a_dom_bez_profilu(dom):
    kod, v, a = dom.vyrob("fero")
    assert kod == 2 and a is None and "ema (Ema)" in v["vety"][0] and "Ota" in v["vety"][0]
    dom.subor(f"{KU.PROFIL}/domacnost.json", "{pokazené")
    kod, v, a = dom.vyrob("ema")
    assert kod == 1 and a is None and "komu patrí" in v["vety"][0]
    kod, v, a = dom.vyrob()                                      # spoločný výpis pokazený profil nezastaví
    assert kod == 1 and "Ľudia" in v["neprecitane"] and "Kotol nehreje." in a["podpora.txt"]


def test_kazda_tabulka_s_riadkom_je_vo_vypise(dom):
    """Tabuľky, ktorým nič nechýba do obyčajného SELECT. Ostatné má už vymyslená domácnosť."""
    obycajne = {m: t for m, t in KU.TABULKY.items() if not t.dotaz}
    for meno, t in obycajne.items():
        dom.db.vloz(meno, **{next(s for s in dom.db.tabulky[meno] if s not in t.bez): f"zrno {meno}."})
    kod, v, a = dom.vyrob()
    assert kod == 0
    assert {m for m, t in obycajne.items() if f"zrno {m}." not in a[f"{t.cast}.json"]} == {"znalosti_clenov", "aplikacia_kalendar"}
    assert "Osobné vety: 0 z 1." in a["PRECITAJTE.html"]
    assert json.loads(a["pamat.json"])["znalosti_clenov"] == []
    assert all("zrno znalosti_clenov." not in subor for subor in a.values())
    assert all("zrno aplikacia_kalendar." not in subor for subor in a.values())
    assert "program nevie" not in a["PRECITAJTE.html"]


# --- tajomstvá -----------------------------------------------------------------------------------

def test_tajomstvo_sa_neobjavi_vo_vypise_ani_v_chybe(dom, capsys):
    # Hodnota z trezora v obyčajnej vete, aj vymenená, heslo, ktoré v ňom nikdy nebolo, kľúč v module a heslo v mene poľa.
    ine, stare = "Vrabec" + str(7781) + "zZ", "brezova" + "alej"
    dom.tajomstvo("KAMERY_HESLO", stare, "trezor_domov_historia")
    dom.db.vloz("znalosti", id=8, kluc="k", hodnota=f"Bránka: {stare}", updated_at="2027-01-12 10:00:00")
    dom.db.vloz("znalosti", id=9, kluc="k", hodnota=f"Kamera sa otvára cez {HESLO_KAMERY} vždy", updated_at="2027-01-12 10:00:00")
    dom.db.vloz("znalosti", id=10, kluc="k", hodnota=f"Heslo na wifi je {ine}", updated_at="2027-01-12 10:00:00")
    dom.db.vloz("udalosti", id=1, cas="2027-01-12 10:00:00", typ="x", popis=f"kľúč {TOKEN}")
    dom.db.vloz("udalosti", id=2, cas="2027-01-12 10:00:00", typ="x", popis="Kód od brány je 73" + "915, kód chyby 404")
    dom.db.vloz("udalosti", id=3, cas="2027-01-12 10:00:00", typ="x", popis="Kontrola s kódom 404")
    dom.subor(f"{KU.PROFIL}/moduly/kamery.json", {"rtsp_heslo": ine, HESLO_KAMERY: 1, "pin": 4826159})
    dom.subor(f"{KU.DOPLNKY}/chodba/kluc.txt", f"úvod\n{PEM}\nkoniec\n")
    dom.ha.stavy["input_text.redimo_domov_wifi_heslo"] = ine
    odkazy = []
    with contextlib.suppress(OSError):                           # Windows odkazy bežne nedovolí
        for meno, kam in (("odkaz", "etc/kardea/ha_token"), ("priecinok", "etc/kardea")):
            (dom.disk / f"{KU.DOPLNKY}/chodba/{meno}".lstrip("/")).symlink_to(dom.disk / kam)
            odkazy.append(f"chodba/{meno}</code>: je to odkaz")
    # Tajný stĺpec, ktorý do výpisu nesmie, nech je v ktorejkoľvek tabuľke.
    tajne = re.compile(r"hesl|tajom|sol$|totp|pozvanka|relacia|rtsp|obalka|vektor|odtlacok")
    for tabulka, t in KU.TABULKY.items():
        if stlpce := [s for s in dom.db.tabulky[tabulka] if tajne.search(s)]:
            dom.db.vloz(tabulka, **{s: f"Zrno{i}{tabulka}Q7" for i, s in enumerate(stlpce)})
    # Chyba, ktorá heslo nesie v texte.
    dom.db.pokazene["hlasenia"] = RuntimeError(f"prihlásenie {ine}")
    dom.ha.chyba = RuntimeError(f"token {TOKEN}")
    kod, v, a = dom.vyrob()
    vsetko = "\n".join([*a, *a.values(), json.dumps(v, ensure_ascii=False), *capsys.readouterr()])
    for nesmie in (HESLO_KAMERY, stare, ine, TOKEN, "Qk1Qk1", "4826159", "73" + "915"):
        assert nesmie not in vsetko
    zrna = set(re.findall(r"Zrno\d+\w+Q7", vsetko))
    assert zrna == set(), zrna
    assert kod == 1 and {"Čo dom oznámil", "Zoznamy v Home Assistante"} <= set(v["neprecitane"])
    assert a["vlastne-moduly/chodba/kluc.txt"] == f"úvod\n{U.ZNACKA}\nkoniec\n"
    html = a["PRECITAJTE.html"]
    assert all(o in html for o in odkazy) and f"vlastne-moduly</code>: 2 z {2 + len(odkazy)}." in html
    assert f"Kamera sa otvára cez {U.ZNACKA} vždy" in a["pamat.txt"] and "namiesto neho" in html
    assert "Kontrola s kódom 404" in a["dennik.txt"]


# --- čo sa nepodarí prečítať ---------------------------------------------------------------------

def test_necitatelna_cast_je_priznana_a_ostatne_ostane(dom):
    dom.db.pokazene["znalosti"] = OSError("x")
    dom.db.navyse = ("nova_tabulka",)
    dom.ha.zoznamy = {"todo.redimo_domov_pamat_x": None}
    dom.agenti.kod = 1
    dom.agenti.spusti = lambda prikaz, **_: Vystup(255, "", "CT 103 not running")
    dom.pocitac.subory[U.A.STAV_SUBOR] = "{pokazené"
    dom.subor(f"{KU.PROFIL}/roly.json", "[")
    dom.subor(f"{KU.PROFIL}/moduly/hudba.json", "nie je json")
    (dom.disk / f"{KU.NAVRHY}/navrh-1.json".lstrip("/")).unlink()
    dom.subor(f"{KU.DOPLNKY}/chodba/logo.png", b"\x89PNG\xff")
    kod, v, a = dom.vyrob()
    cakam = {"Zapamätané vety", "Tabuľka nova_tabulka", "Poznámky agenta", "Posledná aktualizácia", "Ktoré zariadenie čo robí",
             "Nastavenie modulu hudba", "Súbory návrhu č. 1", "Pripomienky domu"}
    html = a["PRECITAJTE.html"]
    assert kod == 1 and cakam <= set(v["neprecitane"]) and all(f"<li>{x} (" in html for x in cakam)
    assert "logo.png</code>: nie je to text" in html and "1 z 2." in html
    assert "Dobré ráno" in a["dennik.txt"] and "Kotol nehreje." in a["podpora.txt"] and "Zapamätané vety:" not in html


def test_bez_databazy_a_bez_stroja_mozog(dom, monkeypatch):
    def nejde():
        raise OSError("x")
    monkeypatch.setattr(KU, "pripoj", nejde)
    kod, v, a = dom.vyrob()
    assert kod == 1 and "Databáza domácnosti" in v["neprecitane"] and "Jana" in a["ludia.txt"] and "pamat.json" in a
    assert "nemá nič" not in a["PRECITAJTE.html"]                 # nevie sa, či nič nemá
    assert dom.vyrob("ema")[::2] == (1, None)
    dom.mozog_stoji = True
    kod, v, a = dom.vyrob(teraz=TERAZ + 5)
    assert kod == 1 and a is None and "Proxmoxe" in v["vety"][0] and len(list(dom.kde.iterdir())) == 1


def test_pocty_sa_porovnaju_so_zdrojom(dom, monkeypatch):
    monkeypatch.setattr(KU, "NAJVIAC_RIADKOV", 2)
    cisto = KU.cisto
    kod, v, a = dom.vyrob()
    assert "Zapamätané vety: 2 z 3. Je ich priveľa, vo výpise sú prvé." in a["PRECITAJTE.html"]
    assert kod == 1 and "Zapamätané vety" in v["neprecitane"]
    monkeypatch.setattr(KU, "NAJVIAC_RIADKOV", 100)
    monkeypatch.setattr(U, "bez_tajomstiev", lambda x: x[1:] if "Emin inhalátor" in str(x) else x)
    kod, v, a = dom.vyrob()
    assert "Zapamätané vety: 2 z 3. Prečo nie sú všetky, program nevie." in a["PRECITAJTE.html"]
    assert kod == 1 and v["neprecitane"] == ["Zapamätané vety"]
    assert cisto('{"a": "[1]", "sig": 2}', ("sig",)) == {"a": [1]}


# --- kto smie, uloženie a zmazanie ---------------------------------------------------------------

def test_smie_len_clovek_vo_svojom_terminali(dom, domov, monkeypatch, capsys):
    monkeypatch.undo()
    smie = lambda terminal=True: U.preco_nie(terminal) == ""                                       # noqa: E731
    for p in U.AGENTI:
        monkeypatch.delenv(p, raising=False)
    monkeypatch.setattr(U, "TERMINAL", str(dom.terminal))
    monkeypatch.setattr(os, "geteuid", lambda: 0, raising=False)
    assert smie() and not smie(False)
    monkeypatch.setenv(U.AGENTI[0], "1")
    assert not smie()
    monkeypatch.delenv(U.AGENTI[0])
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    assert "správca" in U.preco_nie(True)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(U, "TERMINAL", str(dom.terminal / "nikde"))
    assert not smie()
    # Beh bez terminálu: agent, hlas aj časovač. Nič sa neprečíta a povie sa, kto to má spustiť.
    monkeypatch.setattr(sys, "stdin", io.StringIO("áno\n"))
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: pytest.fail("bez človeka sa nečíta nič"))
    assert domov.main(["udaje", "vyber", "--osoba", "ema"]) == 3
    von = capsys.readouterr()
    assert von.out == "" and "bin/domov udaje vyber --osoba ema" in von.err
    assert domov.main(["udaje", "vyber", "--osoba", "../ema"]) == 2


@pytest.mark.parametrize("odpovede", (["nie\n"], [""], ["áno\n", "zle\n", "zle\n", "zle\n"]))
def test_bez_suhlasu_a_odpisaneho_hesla_nic_nevznikne(dom, domov, odpovede):
    domov.odpovede[:] = odpovede
    assert domov.main(["udaje", "vyber"]) == 1
    assert not dom.kde.exists() and dom.k.stroje["mozog"].prikazy == [] and not Path(U.ZAZNAM).exists()
    assert not dom.terminal.exists() or "-" not in dom.terminal.read_text(encoding="utf-8")


def test_po_preruseni_neostane_subor_ani_heslo(dom, domov, monkeypatch, capsys):
    def prerus(*_):
        raise KeyboardInterrupt
    monkeypatch.setattr(os, "link", prerus)                       # posledná chvíľa, dočasný súbor už je na disku
    assert domov.main(["udaje", "vyber"]) == 1 and "Prerušené" in capsys.readouterr().err
    assert list(dom.kde.iterdir()) == [] and not Path(U.ZAZNAM).exists()
    domov.odpovede[:] = ["áno\n", prerus]
    assert domov.main(["udaje", "vyber"]) == 1 and "-" not in dom.terminal.read_text(encoding="utf-8")


def test_nezasifrovany_len_na_vyslovnu_volbu(dom, domov, capsys):
    domov.odpovede[1:] = []
    assert domov.main(["udaje", "vyber", "--nezasifrovany", "--json"]) == 0
    von = capsys.readouterr()
    v = json.loads(von.out)
    assert "nebude zašifrovaný" in von.err and v["udaje"] == 0 and v["subor"].endswith(".zip")
    with zipfile.ZipFile(v["subor"]) as z:
        assert "PRECITAJTE.html" in z.namelist()
    assert "zasifruj" not in [x for p in dom.k.stroje["mozog"].prikazy for x in p]


def test_druhy_vypis_v_ten_isty_den_prvy_neposkodi(dom):
    prvy = Path(dom.vyrob()[1]["subor"])
    obsah, heslo = prvy.read_bytes(), dom.heslo
    druhy = Path(dom.vyrob()[1]["subor"])                         # aj v tej istej sekunde
    assert druhy != prvy and prvy.read_bytes() == obsah and dom.heslo != heslo
    assert len(list(dom.kde.iterdir())) == 2 and len(Path(U.ZAZNAM).read_text(encoding="utf-8").splitlines()) == 2


def test_po_siedmich_dnoch_ho_zmaze_nocna_kontrola(dom, domov, monkeypatch, capsys):
    subor, cudzi = Path(dom.vyrob()[1]["subor"]), dom.kde / "moje.txt"
    zvysok = dom.kde / (U.ROZROBENY + "x")
    for c, vek in ((subor, 0), (cudzi, 0), (zvysok, U.DRZI - 7200)):
        c.touch()
        os.utime(c, (TERAZ + vek, TERAZ + vek))

    def nejde():
        raise ChybaNastavenia("Stroje nejdú.")
    monkeypatch.setattr(domov, "vytvor_kontext", nejde)
    monkeypatch.setattr(time, "time", lambda: TERAZ + U.DRZI - 1)
    assert domov.main(["over", "--samo"]) == 1 and subor.exists() and not zvysok.exists()
    monkeypatch.setattr(time, "time", lambda: TERAZ + U.DRZI)
    assert domov.main(["over"]) == 1 and subor.exists()           # len nočná kontrola
    assert domov.main(["over", "--samo"]) == 1 and not subor.exists() and cudzi.exists()
    dom.pocitac.kod = 3
    assert "Sám sa zatiaľ nezmaže" in U.uvod(dom.k, None, True, TERAZ)


def test_meno_suboru_z_navrhu_neujde_z_priecinka(dom):
    subory = {"../../../etc/cron.d/x": "a", "C:\\x": "a", "chodba/dobry.md": "a", "chodba/../x": "a"}
    dom.subor(f"{KU.NAVRHY}/navrh-1.json", {"subory": {c: base64.b64encode(o.encode()).decode() for c, o in subory.items()}})
    a = dom.vyrob()[2]
    assert [c for c in a if c.startswith("navrhy/")] == ["navrhy/1/chodba/dobry.md"]
    assert a["PRECITAJTE.html"].count("má neprípustné meno") == 3


def test_stranka_s_vypisom_sa_s_nikym_nespoji():
    text = (REPO / "rd" / "vypis.html").read_text(encoding="utf-8")
    assert "default-src 'none'" in text and "form-action 'none'" in text
    assert not re.search(r"https?://|\bfetch\(|XMLHttpRequest|WebSocket|<img|<link|\ssrc=", text)
