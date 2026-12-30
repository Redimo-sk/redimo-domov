"""Služba pamäte: čo uloží, čo odmietne, čo nájde a čo o obsahu neprezradí. Databáza je SQLite, sieť len vlastný stroj."""
import contextlib
import http.client
import io
import json
import re
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_pamat as kp  # noqa: E402

TOKEN = "vzorovy-" + "token"
RODNE = next(str(n) for n in range(8501011000, 8501011011) if n % 11 == 0)          # sedí mu kontrolný súčet
TELEFON, UCET = "09" + "05 123 456", "SK31 1200 " + "0000 1987 4263 7541"


class Sqlite:
    """Spojenie s rozhraním pymysql v režime autocommit nad skutočnou tabuľkou znalosti zo schémy."""

    def __init__(self):
        self.c = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
        self.c.row_factory = lambda k, r: {s[0]: h for s, h in zip(k.description, r)}
        telo = re.search(r"CREATE TABLE IF NOT EXISTS `znalosti` \((.*?)\n\) ENGINE",
                         (KOREN / "schema" / "001_zaklad.sql").read_text(encoding="utf-8"), re.S).group(1)
        stlpce = [r.strip().rstrip(",") for r in telo.strip().splitlines() if not r.strip().startswith("KEY")]
        stlpce = [re.sub(r"UNIQUE KEY `\w+`", "UNIQUE", r).replace("int(11) NOT NULL AUTO_INCREMENT", "integer")
                  .replace("current_timestamp() ON UPDATE current_timestamp()", "CURRENT_TIMESTAMP") for r in stlpce]
        self.c.execute(f"CREATE TABLE znalosti ({', '.join(stlpce)})")
        for meno, typ in re.findall(r"ADD COLUMN IF NOT EXISTS `(\w+)` ([^,;]+)",
                                    (KOREN / "schema" / "013_pamat_osoba.sql").read_text(encoding="utf-8")):
            self.c.execute(f"ALTER TABLE znalosti ADD COLUMN {meno} {typ}")

        self.c.execute("CREATE TABLE znalosti_clenov (id INTEGER PRIMARY KEY AUTOINCREMENT, kluc TEXT UNIQUE, "
                       "hodnota TEXT, zdroj TEXT, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP, osoba TEXT NOT NULL, "
                       "vektor TEXT, vektor_kedy DATETIME)")
        self.c.execute("INSERT INTO sqlite_sequence(name,seq) VALUES('znalosti_clenov',2147483647)")

    @contextlib.contextmanager
    def cursor(self):
        k = self.c.cursor()

        class Kurzor:
            fetchall = staticmethod(k.fetchall)

            @staticmethod
            def execute(prikaz, hodnoty=()):
                k.execute(prikaz.replace("%s", "?"), hodnoty)
                return k.rowcount
        yield Kurzor

    def close(self):
        """Testy držia jednu databázu, služba si pri každej požiadavke otvára novú."""


@pytest.fixture
def pamat():
    return kp.Pamat(Sqlite())


def texty(v):
    return [x["text"] for x in v["najdene"]]


# --- ukladanie ----------------------------------------------------------------------------------

def test_ulozi_vetu_a_tu_istu_druhy_raz_nie(pamat):
    assert pamat.uloz("že náhradné kľúče sú  u susedov.") == {"ok": True, "stav": "nove", "text": "náhradné kľúče sú u susedov"}
    assert pamat.uloz("Nahradne kluce su u susedov")["stav"] == "zname"
    (v,) = pamat.vsetko()
    assert (v["kluc"], v["hodnota"]) == ("náhradné kľúče", "náhradné kľúče sú u susedov")


def test_nove_miesto_nahradi_stare_a_povie_ake_bolo(pamat):
    pamat.uloz("náhradné kľúče sú u susedov")
    v = pamat.uloz("náhradný kľúč je v zásuvke v chodbe")
    assert v["stav"] == "zmenene" and v["predtym"] == "náhradné kľúče sú u susedov"
    assert texty(pamat.zoznam()) == ["náhradný kľúč je v zásuvke v chodbe"]


def test_dve_rozne_veci_o_tom_istom_ostanu_obe(pamat):
    for t in ("Jana má rada čokoládu", "Jana má alergiu na orechy", "Jana je učiteľka", "kotol treba každý rok vyčistiť",
              "kotol je v pivnici"):
        assert pamat.uloz(t)["stav"] == "nove"
    assert pamat.zoznam()["pocet"] == 5 and len({v["kluc"] for v in pamat.vsetko()}) == 5
    assert set(texty(pamat.hladaj("Jane"))) == {"Jana má rada čokoládu", "Jana má alergiu na orechy", "Jana je učiteľka"}


@pytest.mark.parametrize("text, dovod", [
    ("heslo na wifi je " + "modra" + "obloha", "heslo"), ("PIN ku karte je 12" + "34", "heslo"), ("pinkód je v lete", "heslo"),
    ("kód od brány je 45" + "12", "heslo"), ("kod od alarmu je jedna dva tri styri", "heslo"),
    ("prihlásenie je aB3dE6gH9" + "jK2mN5p", "heslo"),
    ("karta 4111 1111 " + "1111 1111", "karta"), ("číslo karty je na zadnej strane", "karta"),
    ("Ema má 850101/" + "1234", "rodne"), ("rodné číslo Emy je v obálke", "rodne"), ("Ema " + RODNE, "rodne"),
    ("...", "prazdne"), ("si to", "prazdne"), ("toto", "prazdne"), ("kde sú kľúče", "prazdne"),
    ("kľúče " + "sú veľmi ďaleko " * 40, "dlhe")])
def test_citlive_prazdne_a_pridlhe_odmietne(pamat, text, dovod):
    assert pamat.uloz(text) == {"ok": False, "dovod": dovod}
    assert pamat.zoznam()["pocet"] == 0


@pytest.mark.parametrize("text", [
    "telefón na lekára je " + TELEFON, "mobil na Petra je " + TELEFON.replace(" ", ""), "účet školy je " + UCET,
    "spínač je za skriňou", "kód v kuchárke znamená mierny oheň", "televízor má uhlopriečku 55", "mlieko sme kúpili 24. 12. 2026",
    "Peter má narodeniny 15. 6. 1985", "kotol treba napustiť na 1,5 baru"])
def test_bezne_vety_s_cislami_prejdu(pamat, text):
    assert pamat.uloz(text)["stav"] == "nove"


# --- hľadanie -----------------------------------------------------------------------------------

@pytest.mark.parametrize("co, najde", [
    ("náhradné kľúče", "náhradné kľúče sú u susedov"), ("nahradnych klucoch", "náhradné kľúče sú u susedov"),
    ("kotle", "kotol treba na jeseň napustiť"), ("kotlom", "kotol treba na jeseň napustiť"),
    ("psovi", "pes je alergický na kura"), ("susedoch", "náhradné kľúče sú u susedov"),
    ("Petrovi", "Peter nosí číslo 43"), ("sviečky", "zapaľovač a sviečok pár je v špajzi")])
def test_najde_aj_iny_tvar_slova(pamat, co, najde):
    for t in ("náhradné kľúče sú u susedov", "kotol treba na jeseň napustiť", "pes je alergický na kura", "Peter nosí číslo 43",
              "zapaľovač a sviečok pár je v špajzi"):
        pamat.uloz(t)
    v = pamat.hladaj(co)
    assert v["presne"] and texty(v) == [najde]


def test_co_sedi_len_ciastocne_nie_je_presne(pamat):
    pamat.uloz("kľúče od auta sú v miske")
    v = pamat.hladaj("kľúče od bicykla")
    assert not v["presne"] and texty(v) == ["kľúče od auta sú v miske"]
    for co in ("bicykel", "", "kde je to", "modrý bicykel od Jany"):
        assert pamat.hladaj(co) == {"ok": True, "presne": False, "pocet": 0, "najdene": []}


def test_novsia_veta_je_prva_a_vypise_najviac_pat(pamat):
    for i in range(7):
        pamat.uloz(f"kľúč číslo {i} otvára skrinku {i}")
    v = pamat.hladaj("kľúč")
    assert v["pocet"] == 7 and len(v["najdene"]) == 5 and v["najdene"][0]["text"].startswith("kľúč číslo 6")


def test_k_celej_otazke_najde_len_co_s_nou_suvisi(pamat):
    for t in ("náhradné kľúče sú u susedov", "kľúče od auta sú v miske", "dáždnik je v aute", "dnes večer chodí Ema na tanec",
              "kotol treba na jeseň napustiť"):
        pamat.uloz(t)
    assert texty(pamat.suvisi("mám si dnes vziať dáždnik?")) == ["dáždnik je v aute"]
    # Vzácnejšie spoločné slovo ide prvé, aj keď je iná veta novšia.
    assert texty(pamat.suvisi("Kde by mohli byť náhradné kľúče, keď ich nemám?")) == [
        "náhradné kľúče sú u susedov", "kľúče od auta sú v miske"]
    for bezna in ("čo ma dnes čaká", "treba dnes niečo", "", "?"):
        assert pamat.suvisi(bezna) == {"ok": True, "pocet": 0, "najdene": []}
    for i in range(9):
        pamat.uloz(f"kľúč číslo {i} otvára skrinku {i}")
    assert len(pamat.suvisi("ktorý kľúč otvára skrinku")["najdene"]) == 5


def test_zmaze_len_urcene_a_oprava_drzi_tie_iste_pravidla(pamat, monkeypatch, capsys):
    pamat.uloz("náhradné kľúče sú u susedov")
    pamat.uloz("kľúče od auta sú v miske")
    auto, nahradne = [v["id"] for v in pamat.zoznam()["najdene"]]
    assert pamat.zmaz([nahradne, 999]) == {"ok": True, "zmazane": 1}
    monkeypatch.setattr(kp, "pripoj", lambda: pamat.db)

    def spusti(*argv, vstup=""):
        monkeypatch.setattr("sys.stdin", io.StringIO(vstup))
        return kp.main(list(argv)), json.loads(capsys.readouterr().out or "null")
    assert spusti("oprav", str(auto), vstup="kľúče od auta sú v zásuvke\n")[1]["predtym"] == "kľúče od auta sú v miske"
    assert spusti("oprav", str(auto), vstup="heslo je v zásuvke")[1] == {"ok": False, "dovod": "heslo"}
    assert spusti("oprav", "999", vstup="nič také nie je") == (1, {"ok": False, "dovod": "neznama"})
    kod, v = spusti("zoznam")
    assert kod == 0 and texty(v) == ["kľúče od auta sú v zásuvke"] and v["najdene"][0]["kedy"][:2] == "20"
    assert spusti("zmaz", "999")[0] == 1 and spusti("zmaz", "vsetko")[1]["zmazane"] == 1
    assert kp.main(["zmaz"]) == 2 and kp.main(["ukaz"]) == 2


# --- rozhranie ----------------------------------------------------------------------------------

@pytest.fixture
def sluzba(monkeypatch, pamat):
    monkeypatch.setattr(kp.Rozhranie, "token", TOKEN)
    monkeypatch.setattr(kp.Rozhranie, "pripoj", staticmethod(lambda: pamat.db))
    monkeypatch.setattr("socket.gethostbyaddr", lambda *_: pytest.fail("štart služby nesmie čakať na DNS"))
    server = kp.Server(("127.0.0.1", 0), kp.Rozhranie)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def volaj(cesta, telo=None, token=TOKEN, metoda="POST"):
        c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        c.request(metoda, cesta, telo if isinstance(telo, (bytes, type(None))) else json.dumps(telo).encode(),
                  {"Authorization": f"Bearer {token}"} if token else {})
        o = c.getresponse()
        return o.status, json.loads(o.read())
    yield volaj
    server.shutdown()
    server.server_close()


def test_rozhranie_pozna_svoje_povely_a_token(sluzba, capfd):
    assert sluzba("/uloz", {"text": "kľúče od auta sú v miske"})[1]["stav"] == "nove"
    kod, v = sluzba("/hladaj", {"co": "auto"})
    assert kod == 200 and texty(v) == ["kľúče od auta sú v miske"]
    assert sluzba("/zoznam", {})[1]["pocet"] == 1 and texty(sluzba("/suvisi", {"co": "vezmem si auto?"})[1]) == texty(v)
    for token in ("", "zly", TOKEN + "x"):
        assert sluzba("/zoznam", {}, token) == (200, {"ok": False, "dovod": "pristup"})
    assert sluzba("/zmaz", {"id": [v["najdene"][0]["id"]]}) == (200, {"ok": True, "zmazane": 1})
    for cesta, telo in (("/zoznam", b"[1]"), ("/zoznam", b"{"), ("/ine", {}), ("/uloz", b"x" * 20000)):
        assert sluzba(cesta, telo) == (200, {"ok": False, "dovod": "poziadavka"})
    assert "auta" not in "".join(capfd.readouterr())                     # ani obsah, ani cesta v zázname


def test_zdravie_bez_tokenu_neprezradi_obsah_a_porucha_len_svoj_druh(sluzba, monkeypatch, capfd):
    sluzba("/uloz", {"text": "kľúče od auta sú v miske"})
    assert sluzba("/zdravie", token=None, metoda="GET") == (200, {"ok": True})
    assert sluzba("/zoznam", token=None, metoda="GET")[0] == 404

    def porucha():
        raise RuntimeError("INSERT kľúče od auta")
    monkeypatch.setattr(kp.Rozhranie, "pripoj", staticmethod(porucha))
    assert sluzba("/zdravie", token=None, metoda="GET") == (503, {"ok": False})
    assert sluzba("/hladaj", {"co": "auto"}) == (200, {"ok": False, "dovod": "databaza"})
    zaznam = capfd.readouterr().err
    assert "RuntimeError" in zaznam and "auta" not in zaznam


def test_bez_tokenu_sa_sluzba_nespusti(monkeypatch, capsys):
    monkeypatch.delenv("KARDEA_PAMAT_TOKEN", raising=False)
    assert kp.main(["sluzba"]) == 1 and "07-pamat" in capsys.readouterr().err
