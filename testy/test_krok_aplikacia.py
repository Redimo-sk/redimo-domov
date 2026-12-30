"""Krok 15-aplikacia, príkaz bin/domov aplikacia a odklad aktualizácií aplikácie. Stroj mozog je falošný."""
import configparser
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from types import SimpleNamespace

import pytest

from testy.test_kroky import zamok_kroku  # noqa: F401

from rd import aktualizacia as A
from rd import kroky as K
from rd.kroky import k03_trezor as k03
from rd.kroky import k15_aplikacia as k15
from rd.kroky.k15_aplikacia import CASOVAC, CERT, PROGRAM, SLUZBA, STAV, ZNACKA
from rd.stroj import ChybaPrikazu, Stroj, Vystup, len_cita

REPO = k15.REPO
KROK = k15.KROK
JEDNOTKY = REPO / "instalacia" / "mozog" / "systemd"


class Mozog(Stroj):
    """Stroj po kroku 08-hlas. Služba sa rozbehne, len keď má všetko, čo potrebuje."""

    def __init__(self):
        self.meno, self.subory, self.volania, self.zapisy, self.vstupy = "mozog", {}, [], [], []
        self.bezi, self.zapnute, self.pouzivatelia, self.schemy = set(), set(), set(), {4, 6}
        self.balik, self.terminaly = False, []
        self.ha, self.vystup, self.nedostupny = True, Vystup(0, "Aplikácia ešte nie je v žiadnom zariadení.\n", ""), False

    def tep(self, **zmeny):
        s = {"tep": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "ha": self.ha, "dovod": None, "databaza": True,
             "zariadeni": 0, "meno_obsadene": False, "subory": False, **zmeny}
        self.subory[STAV] = json.dumps(s).encode()

    def _systemctl(self, co, j):
        if co in ("is-active", "is-enabled"):
            ano = j in (self.bezi if co == "is-active" else self.zapnute)
            return (0, "active" if co == "is-active" else "enabled") if ano else (3, "inactive")
        if co == "enable":
            self.zapnute.add(j)
        if co in ("start", "restart"):
            assert f"/etc/systemd/system/{j}" in self.subory and "/run/kardea/trezor/app_kluc" in self.subory, j
            if j == CERT:
                self.subory["/var/lib/redimo-app-cert/server.pem"] = b"certifikat"
            else:
                self.bezi.add(j)
            if j == SLUZBA:
                assert "/var/lib/redimo-app-cert/server.pem" in self.subory and {7, 10} <= self.schemy and self.balik
                assert self.pouzivatelia == {k15.POUZIVATEL, k15.POUZIVATEL_CERT}
                self.subory[k15.STAV_PRIECINOK] = b""
                self.tep()
        return 0, ""

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        p = [str(x) for x in prikaz]
        assert not cita or len_cita(p), p
        if self.nedostupny:
            raise ChybaPrikazu("Stroj mozog neodpovedá.")
        self.volania.append(p)
        kod, text = 0, ""
        if p[0] == "systemctl":
            kod, text = self._systemctl(p[1], p[-1])
        elif p[0] == "id":
            kod = 0 if p[1] in self.pouzivatelia else 1
        elif p[0] == "useradd":
            self.pouzivatelia.add(p[-1])
        elif p[0] == "dpkg-query":
            text = f"installed {k15.BALIK}\n" if self.balik else ""
        elif "apt-get" in p:
            self.balik = self.balik or "install" in p
        elif p[0] == "mariadb" and vstup:
            self.vstupy.append(vstup)
            if "CREATE TABLE" in vstup:
                self.schemy.add(10 if "aplikacia_merace" in vstup else 7)
        elif p[0] == "mariadb":
            text = "\n".join(map(str, sorted(self.schemy)))
        elif p[:2] == [k15.SPUSTAC, "napln"]:
            mapa = json.loads(self.subory[k03.MAPA_NA_STROJI])["subory"]
            vygenerovane = {v[2] for v in self.volania if v[:2] == [k15.SPUSTAC, "generuj"]}
            self.subory.update({f"/run/kardea/trezor/{m}": b"tajne" for m, z in mapa.items() if z.get("kluc") in vygenerovane})
        elif p[0] == "test":
            kod = 0 if p[2] in self.subory else 1
        elif p[0] == "find":
            text = "\n".join(sorted(c for c in self.subory if c.startswith(p[1] + "/")))
        elif p[0] == "rm":
            for c in p[2:]:
                self.subory.pop(c, None)
        elif p[0] == "python3":
            return self.vystup
        return Vystup(kod, text, "")

    def terminal(self, prikaz):
        self.terminaly.append(prikaz)
        return 0

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(cesta)
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        assert not self.nedostupny
        self.zapisy.append((cesta, prava))
        self.subory[cesta] = obsah.encode() if isinstance(obsah, str) else obsah


@pytest.fixture
def k(monkeypatch, tmp_path, zamok_kroku):
    hlasenia = []
    monkeypatch.setattr(A, "STAV_SUBOR", str(tmp_path / "stav.json"))
    monkeypatch.setattr(A, "NASTAVENIE_SUBOR", str(tmp_path / "aktualizacie.json"))
    monkeypatch.setattr(k15, "PAUZA", 0)
    kontext = K.Kontext({"mozog": Mozog()}, {}, None, hlasenia.append)
    kontext.hlasenia = hlasenia
    return kontext


def vety(k):
    return [(z.ok, z.co) for z in K.over_krok(KROK, k)]


# --- krok -------------------------------------------------------------------------------------------------------


def test_krok_sa_da_dokoncit_a_druhy_beh_nic_nemeni(k, monkeypatch):
    monkeypatch.setattr(k15, "subory_aplikacie", list)          # vydanie bez obrazoviek, krok to prizná
    s = k.stroje["mozog"]
    assert K.nacitaj_kroky()["15-aplikacia"].zavisi == ("08-hlas",)
    assert vety(k) == [(False, "Aplikácia do telefónu ešte nie je pripravená.")] and s.zapisy == []
    KROK.sprav(k)
    assert vety(k) == [(True, "Server aplikácie beží a dom vidí na adrese https://domov.local."), (True, k15.BEZ_SUBOROV)]
    assert k.hlasenia == [k15.BEZ_SUBOROV] and {SLUZBA, CASOVAC} == s.zapnute == s.bezi
    assert "tajne" not in str(s.volania) + str(s.vstupy) + str(k.hlasenia)
    s.volania.clear(), s.zapisy.clear()
    KROK.sprav(k)
    zmeny = [v for v in s.volania if not len_cita(v)]
    assert s.zapisy == [] and [v[0] for v in zmeny] == ["install", "mariadb", "systemctl"]
    assert zmeny[-1] == ["systemctl", "start", CERT]


def test_zmena_programu_alebo_strata_spojenia_sluzbu_restartuje(k):
    s = k.stroje["mozog"]
    KROK.sprav(k)
    for co in ("program", "jednotka", "spojenie"):
        if co == "spojenie":
            s.tep(ha=False, dovod="token neplatí")
            assert not vety(k)[0][0] and "token neplatí" in K.over_krok(KROK, k)[0].rada
        else:
            s.subory[{"program": PROGRAM, "jednotka": f"/etc/systemd/system/{SLUZBA}"}[co]] = b"stare"
        s.volania.clear()
        KROK.sprav(k)
        assert ["systemctl", "restart", SLUZBA] in s.volania and vety(k)[0][0], co


def test_poruchy_povie_kontrola(k):
    s = k.stroje["mozog"]
    KROK.sprav(k)
    s.tep(meno_obsadene=True, subory=True, meno="domov-abcd.local")
    assert vety(k)[0] == (True, "Server aplikácie beží a dom vidí na adrese https://domov-abcd.local.")
    assert vety(k)[1][0] and vety(k)[1][1].startswith("Meno domov.local v sieti používa iné zariadenie alebo iný dom.")
    s.tep(databaza=False)
    assert vety(k)[1] == (False, "Server aplikácie sa nedostane k databáze, nikto sa neprihlási.")
    s.tep(tep="2026-01-01T00:00:00Z")
    assert vety(k) == [(False, "Server aplikácie beží, ale dlho o sebe nedal vedieť.")]
    s.subory[STAV] = b"pokazene"
    assert not vety(k)[0][0]
    s.bezi.discard(SLUZBA)
    assert vety(k) == [(False, "Server aplikácie na stroji mozog nebeží.")]
    assert "01-stroje" in KROK.over(K.Kontext({}, {}, None, print))[0].rada


def test_suborov_aplikacie_je_na_stroji_presne_tolko_co_vo_vydani(k, monkeypatch):
    s = k.stroje["mozog"]
    vydane = k15.subory_aplikacie()                     # popis priečinka aplikáciou nie je
    assert "jadro/aplikacia/index.html" in vydane and "jadro/aplikacia/README.md" not in vydane
    assert len({p.split("/")[3] for p in vydane if p.startswith("jadro/aplikacia/s/")}) == 1     # práve jedno vydanie obrazoviek
    monkeypatch.setattr(k15, "subory_aplikacie", lambda: ["jadro/aplikacia/README.md"])       # akýkoľvek súbor z priečinka
    KROK.sprav(k)
    assert f"{k15.ZAKLAD}/jadro/aplikacia/README.md" in s.subory and k.hlasenia == []
    s.subory[f"{k15.ZAKLAD}/jadro/aplikacia/stary.js"] = b""
    s.volania.clear()
    KROK.sprav(k)
    assert ["rm", "-f", f"{k15.ZAKLAD}/jadro/aplikacia/stary.js"] in s.volania and ["systemctl", "restart", SLUZBA] in s.volania
    assert f"{k15.ZAKLAD}/jadro/aplikacia/stary.js" not in s.subory and PROGRAM in s.subory


def test_nasucho_nic_nezmeni(k):
    suchy = K.nasucho(k)
    KROK.sprav(suchy)
    s = k.stroje["mozog"]
    assert s.zapisy == [] and not [v for v in s.volania if not len_cita(v)]
    assert any(z.get("zapis") == PROGRAM for z in suchy.stroje["mozog"].zaznam)


def test_programy_su_na_stroji_cele(tmp_path):
    """Skutočné súbory v samostatnom strome: nič nechýba, ani keď sa program načíta celý."""
    for p in k15.PROGRAMY:
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / p, tmp_path / p)

    def spusti(*prikaz):
        return subprocess.run([sys.executable, "-I", "-X", "utf8", *prikaz], capture_output=True, text=True, encoding="utf-8",
                              cwd=tmp_path, timeout=60)
    program = tmp_path / "jadro/kardea/bin/kardea_app.py"
    r = spusti(str(program))
    assert r.returncode == 2 and "Použitie" in r.stderr, r.stderr
    r = spusti(str(program), "pozvi")                   # bez terminálu človeka sa pozvánka neukáže
    assert r.returncode == 3 and "len človek" in r.stderr and r.stdout == ""
    assert spusti(str(program.with_name("kardea_app_cert.py"))).returncode == 2
    r = spusti("-c", f"import sys; sys.path.insert(0, {str(program.parent)!r}); import kardea_app as a, kardea_app_mdns, "
                     "kardea_kanal, kardea_domacnost; print(len(a.kd.nacitaj_meniny(a.MENINY.read_text(encoding='utf-8'))))")
    assert r.stdout.strip() == "12", r.stderr


def jednotka(meno):
    j = configparser.RawConfigParser(strict=False)
    j.optionxform = str
    j.read(JEDNOTKY / meno, encoding="utf-8")
    return j["Service"], (JEDNOTKY / meno).read_text(encoding="utf-8")


def test_sluzby_maju_vlastnych_pouzivatelov_strop_a_len_svoje_tajomstva():
    mapa = json.loads(k03.MAPA_V_REPO.read_text(encoding="utf-8"))["subory"]
    for polozka, subor in k15.TREZOR.items():
        assert mapa[subor] == {"kluc": polozka, "volitelny": True}
    server, text = jednotka(SLUZBA)
    assert (server["User"], server["MemoryMax"], server["ProtectSystem"]) == (k15.POUZIVATEL, "200M", "strict")
    assert server["ExecStart"] == f"/usr/bin/python3 -I {PROGRAM} sluzba"
    assert server["CapabilityBoundingSet"] == "CAP_NET_BIND_SERVICE"
    assert set(re.findall(r"LoadCredential=(\w+):", text)) == {"ha_token", "kluc"} and "autorita" not in server["ExecStart"]
    assert "app_autorita" not in text                   # tajomstvo autority služba, ktorá hovorí so sieťou, nikdy nedostane
    certifikat, text = jednotka(CERT)
    assert certifikat["User"] == k15.POUZIVATEL_CERT and certifikat["CapabilityBoundingSet"] == ""
    assert set(re.findall(r"LoadCredential=(\w+):", text)) == {"autorita", "kluc"} and "IPAddressAllow" not in text
    assert "AF_UNIX" in certifikat["RestrictAddressFamilies"] and "After=mariadb.service " in text       # číslo domácnosti
    for s in (server, certifikat):
        assert s["NoNewPrivileges"] == "yes" and s["IPAddressDeny"] == "any" and s["ProtectHome"] == "yes"


def test_databaza_len_pre_aplikaciu_a_bez_uctov_a_klucov():
    prvy, druhy, certifikat, *prava = k15.prikazy_databazy()
    assert certifikat == "GRANT SELECT ON kardea.aplikacia_listiny TO 'redimo-app-cert'@'localhost';"
    assert "unix_socket" in prvy and "unix_socket" in druhy and all(re.search(r" ON kardea\.aplikacia_\w+ TO 'redimo-app'", p) for p in prava)
    assert not any("DELETE" in p for p in prava) and [p for p in prava if "aplikacia_l" in p and "INSERT" in p] == []
    schema = k15.SCHEMA.read_text(encoding="utf-8")
    vznikne = re.findall(r"CREATE (?:TABLE|VIEW) IF NOT EXISTS `(\w+)`", schema)
    merace = re.findall(r"CREATE TABLE IF NOT EXISTS `(\w+)`", k15.MERACE.read_text(encoding="utf-8"))
    assert set(merace) == {"aplikacia_merace", "aplikacia_ciselniky", "aplikacia_odpocty"}
    for m in merace:
        assert [p for p in prava if f"kardea.{m} " in p] == [f"GRANT SELECT, INSERT ON kardea.{m} TO 'redimo-app'@'localhost';"]
    assert set(re.findall(r"kardea\.(\w+)", " ".join(prava))) == set(vznikne + merace)
    pohlad = schema[schema.index("CREATE VIEW IF NOT EXISTS `aplikacia_ludia`"):]
    assert "ucet" not in pohlad and "telefony" not in pohlad


@pytest.fixture
def mariadb():
    """Dočasná databáza s tým, na čom schéma aplikácie stojí. Počúva len na vlastnom sokete, cesta k nemu musí byť krátka."""
    if not shutil.which("mariadbd") or not shutil.which("mariadb-install-db"):
        pytest.skip("MariaDB tu nie je")
    d = tempfile.mkdtemp(prefix="rdapp")
    soket, server = f"{d}/s", None

    def sql(text, kto="root"):
        return subprocess.run(["mariadb", "--no-defaults", f"--socket={soket}", "-u", kto, "-N", "-B", "kardea"], input=text,
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
    try:
        subprocess.run(["mariadb-install-db", "--no-defaults", f"--datadir={d}/data", "--auth-root-authentication-method=normal",
                        "--skip-test-db"], check=True, capture_output=True, timeout=120)
        server = subprocess.Popen(["mariadbd", "--no-defaults", f"--datadir={d}/data", f"--socket={soket}", "--skip-networking",
                                   "--innodb-buffer-pool-size=32M"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            if subprocess.run(["mariadb", "--no-defaults", f"--socket={soket}", "-u", "root", "-e", "CREATE DATABASE kardea"],
                              capture_output=True, timeout=60).returncode == 0:
                break
            time.sleep(0.5)
        zaklad = (REPO / "schema" / "001_zaklad.sql").read_text(encoding="utf-8")
        for schema in (re.search(r"CREATE TABLE IF NOT EXISTS `rd_schema`.*?;", zaklad, re.S)[0],
                       *((REPO / "schema" / m).read_text(encoding="utf-8") for m in ("004_skupina.sql", "006_clenovia.sql"))):
            r = sql(schema)
            assert r.returncode == 0, r.stderr
        yield sql
    finally:
        if server:
            server.kill()
            server.wait(30)
        shutil.rmtree(d, ignore_errors=True)


def test_schema_a_prava_v_databaze(mariadb):
    for _ in range(2):                                  # dá sa spustiť znova
        r = mariadb(k15.SCHEMA.read_text(encoding="utf-8") + "\n" + k15.MERACE.read_text(encoding="utf-8"))
        assert r.returncode == 0, r.stderr
    listina = "INSERT INTO skupina_listiny VALUES ('{0}', {1}, REPEAT('{2}', 64), '{{\"n\": {1}}}');"
    r = mariadb("".join(listina.format(dom, n, z) for dom, n, z in (("d_nas", 2, "b"), ("d_nas", 1, "a"), ("d_cudzi", 1, "c")))
                + "INSERT INTO skupina_nastavenie VALUES ('dom', '\"d_nas\"'), ('ine', '\"d_cudzi\"');"
                + "INSERT INTO clenovia_ucty VALUES ('o_1', 'jana', 'Jana', 'ucet', '[]');"
                + "INSERT INTO aplikacia_pozvanky (odtlacok, osoba, do) VALUES (REPEAT('0', 64), 'o_1', '2027-01-01T00:00:00Z');")
    assert r.returncode == 0, r.stderr
    prava = "\n".join(k15.prikazy_databazy())
    assert mariadb(prava + prava).returncode == 0        # prihlásenie cez účet stroja sa tu vyskúšať nedá, práva áno
    assert mariadb(prava.replace("redimo-app", "skuska").replace("IDENTIFIED VIA unix_socket", "")).returncode == 0

    def ako_sluzba(text):
        return mariadb(text, "skuska")
    assert ako_sluzba("SELECT id FROM aplikacia_listiny ORDER BY poradie").stdout.split() == ["a" * 64, "b" * 64]
    assert ako_sluzba("SELECT osoba, profil, meno FROM aplikacia_ludia").stdout == "o_1\tjana\tJana\n"
    assert len(mariadb("SELECT listina FROM aplikacia_listiny", "skuska-cert").stdout.splitlines()) == 2
    for tabulka in ("aplikacia_merace", "aplikacia_ciselniky", "aplikacia_odpocty"):
        assert ako_sluzba(f"SELECT id FROM {tabulka}").returncode == 0
        assert "denied" in ako_sluzba(f"UPDATE {tabulka} SET id=id WHERE 0").stderr
        assert "denied" in ako_sluzba(f"DELETE FROM {tabulka} WHERE 0").stderr
        assert "denied" in mariadb(f"SELECT id FROM {tabulka}", "skuska-cert").stderr
    assert "denied" in mariadb("SELECT id FROM aplikacia_zariadenia", "skuska-cert").stderr
    zapis = ("INSERT INTO aplikacia_zariadenia (id, osoba, nazov, kluc, pridane, naposledy) "
             "VALUES ('{}', NULL, 'Tablet', 'k', '', '')")
    assert ako_sluzba(zapis.format("a")).returncode == 0 and "Duplicate" in ako_sluzba(zapis.format("b")).stderr
    pouzi = "UPDATE aplikacia_pozvanky SET pouzita='x' WHERE pouzita IS NULL; SELECT ROW_COUNT();"
    assert [ako_sluzba(pouzi).stdout.strip() for _ in range(2)] == ["1", "0"]
    for zakazane in ("SELECT ucet FROM clenovia_ucty", "SELECT * FROM skupina_listiny", "SELECT * FROM skupina_nastavenie",
                     "DELETE FROM aplikacia_zariadenia", "INSERT INTO aplikacia_pozvanky (odtlacok, do) VALUES ('x', 'y')"):
        assert "denied" in ako_sluzba(zakazane).stderr, zakazane


# --- odklad aktualizácií ---------------------------------------------------------------------------------------------


@pytest.fixture
def domov(k, monkeypatch):
    program = SourceFileLoader("domov_aplikacia", str(REPO / "bin" / "domov"))
    modul = module_from_spec(spec_from_loader("domov_aplikacia", program))
    modul.__loader__.exec_module(modul)
    monkeypatch.setattr(modul, "vytvor_kontext", lambda: k)

    def spusti(*argv, terminal=True):
        monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: terminal))
        monkeypatch.setattr(sys.stdout, "isatty", lambda: terminal, raising=False)
        return modul.main(list(argv))
    return spusti


def test_odlozenie_a_vypnutie_plati_aj_pre_aplikaciu(k, domov, capsys):
    s = k.stroje["mozog"]
    assert domov("aktualizacie", "odlozit", "3") == 0 and ZNACKA not in s.subory           # aplikácia ešte nasadená nie je
    KROK.sprav(k)
    znacka = json.loads(s.subory[ZNACKA])               # odklad spred nasadenia doplnil krok
    assert znacka == {"cislo": 0, "do": A.nacitaj_nastavenie()["odlozene_do"]["funkcne"]}
    vydanie = f"{k15.ZAKLAD}/jadro/aplikacia/obal/vydanie.txt"
    s.subory[vydanie] = b"4 100 abc 28\n"
    assert domov("aktualizacie", "odlozit", "7") == 0
    nova = json.loads(s.subory[ZNACKA])
    assert nova["cislo"] == 4 and nova["do"] > znacka["do"]
    s.zapisy.clear()
    KROK.sprav(k)                                       # bezpečnostná oprava počas odkladu značku nemení, jej vydanie smie ísť
    assert ZNACKA not in [c for c, _ in s.zapisy] and json.loads(s.subory[ZNACKA]) == nova
    assert domov("aktualizacie", "funkcne", "vypnut") == 0 and json.loads(s.subory[ZNACKA])["do"] is None
    A._zapis_json(A.NASTAVENIE_SUBOR, {"funkcne": False})
    assert domov("aktualizacie", "funkcne", "zapnut") == 0 and ZNACKA not in s.subory
    assert domov("aktualizacie", "odlozit", "2", "bezpecnostne") == 0 and ZNACKA not in s.subory
    s.nedostupny = True
    capsys.readouterr()
    assert domov("aktualizacie", "odlozit", "2") == 0 and "odložené o 2 dni" in capsys.readouterr().out       # odložiť sa dá vždy


# --- bin/domov aplikacia ---------------------------------------------------------------------------------------------------


def test_pozvanku_vidi_len_clovek(k, domov, capsys):
    s = k.stroje["mozog"]
    assert domov("aplikacia", "zariadenia") == 1 and "sprav 15-aplikacia" in capsys.readouterr().err
    KROK.sprav(k)
    assert domov("aplikacia", "pozvi", terminal=False) == 3 and domov("aplikacia", "pozvi", "--json", terminal=False) == 3
    assert s.terminaly == [] and "bin/domov aplikacia pozvi" in capsys.readouterr().err
    s.volania.clear()
    assert domov("aplikacia", "pozvi") == 0 and s.terminaly == [["python3", "-I", PROGRAM, "pozvi"]]
    assert ["systemctl", "start", CERT] in s.volania    # meno z pozvánky je v certifikáte skôr, než sa ním telefón pripojí


def test_zoznam_a_odhlasenie(k, domov, capsys):
    s = k.stroje["mozog"]
    KROK.sprav(k)
    capsys.readouterr()
    assert domov("aplikacia", "zariadenia") == 0 and capsys.readouterr().out == "Aplikácia ešte nie je v žiadnom zariadení.\n"
    assert domov("aplikacia", "odhlas", "abc234") == 0 and s.volania[-1] == ["python3", "-I", PROGRAM, "odhlas", "abc234"]
    capsys.readouterr()
    s.vystup = Vystup(1, "Také zariadenie pridané nie je.\n", "")
    assert domov("aplikacia", "odhlas", "abc234", "--json") == 1
    assert json.loads(capsys.readouterr().out) == {
        "id": "15-aplikacia", "aplikacia": 1, "hlasenia": ["Také zariadenie pridané nie je."]}
    for argv in (("odhlas",), ("odhlas", "A; ls"), ("pozvi", "x"), ("zariadenia", "x")):
        assert domov("aplikacia", *argv) == 2


def test_krok_zobrazi_iba_zname_stavy_a_pocty():
    stav = {"vydanie_aplikacie": {"balik": 5, "vybrane": True, "vydane": True, "overene": False,
                                 "zhoda": 0, "ine": 1, "necerstve": 2},
            "posledne": {"povel": "neznámy vstup", "rozhovor": "neuspesne"}}
    vety = KROK._vysledky(stav)
    assert "výdaj začal" in vety[0] and "rovnakej verzie 0" in vety[0]
    assert vety[1:] == ["Povel v aplikácii – výsledok neznámy.", "Rozhovor v aplikácii – služba hlásila neúspech."]
    stav["vydanie_aplikacie"]["zhoda"] = True
    assert KROK._vysledky(stav)[0] == "Stav vydania aplikácie sa nedá overiť."


def test_buduci_tep_nepotvrdi_server(monkeypatch):
    monkeypatch.setattr(k15, "time", SimpleNamespace(time=lambda: 100))
    monkeypatch.setattr(type(KROK), "_je", staticmethod(lambda *a: True))
    monkeypatch.setattr(type(KROK), "_otazka", staticmethod(lambda *a: "active"))
    monkeypatch.setattr(type(KROK), "_stav", staticmethod(lambda s: {"tep": "2099-01-01T00:00:00Z"}))
    z = KROK._over_server(None)
    assert not z[0].ok and "budúcnosti" in z[0].co
