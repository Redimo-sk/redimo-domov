"""Testy pre kardea_skusobna.py: čo sa pustí samo, ako je beh oddelený, že sa neverí ničomu, čo cudzí kód vypíše, a kedy sa smie.

Skutočné oddelenie skúša naživo skusky/skusobna.py, potrebuje systemd a práva správcu. Tu je namiesto jednotky obyčajný proces.
Vnútorný program sa nikdy nevolá priamo z testu, zabil by všetky procesy, ktoré pytest spustil."""

import json
import os
import signal
import sys
import threading
import time
from contextlib import nullcontext, suppress
from pathlib import Path
from types import SimpleNamespace

import pytest

BIN = Path(__file__).resolve().parents[1] / "jadro/kardea/bin"
sys.path.append(str(BIN))
import kardea_skusobna as ks  # noqa: E402
import kardea_skusobna_vnutri as kv  # noqa: E402
from skusky.skusobna import DOBRY, PODVODY, Dom  # noqa: E402

LINUX = pytest.mark.skipif(os.name != "posix", reason="zámok, odkazy a signály Linuxu")
SHA = "ab" * 32


@pytest.mark.parametrize("druh, cesta, dovod", (
    ("M", "jadro/siet/rada.py", ""), ("A", "testy/test_novy.py", ""), ("A", "jadro/moduly/tv/modul.json", ""),
    ("M", "testy/test_siet_rada.py", "meni_testy"), ("D", "testy/test_siet_rada.py", "meni_testy"), ("A", "testy/conftest.py", "meni_kontrolu"),
    ("A", "conftest.py", "meni_kontrolu"), ("A", "json.py", "meni_kontrolu"), ("A", "jadro/x.pth", "meni_kontrolu"), ("A", "pytest.ini", "meni_kontrolu"),
    ("M", "nastroje/kontrola_udajov.py", "meni_kontrolu"), ("M", "jadro/kardea/bin/kardea_skusobna_vnutri.py", "meni_kontrolu"),
    ("A", "jadro/sitecustomize.py", "meni_kontrolu"), ("M", "rd/skusobna.py", "meni_kontrolu"),
    ("M", "instalacia/agenti/skusobna.lock", "meni_kontrolu")))
def test_ponuka_si_neupravi_vlastnu_kontrolu(druh, cesta, dovod):
    assert ks.pripustna([("A", "docs/x.md"), (druh, cesta)]) == dovod


@pytest.mark.parametrize("druh, cesta, testy", (
    ("M", "jadro/siet/rada.py", "siet_rada"), ("D", "jadro/siet/rada.py", "siet_rada"), ("A", "jadro/siet/rada.py", ""),
    ("M", "jadro/moduly/odchod/modul.json", "modul_odchod moduly"), ("A", "jadro/moduly/novy/modul.json", "moduly"),
    ("M", "jadro/kardea/bin/kardea_ha_poistky.py", "ha_poistky"), ("M", "rd/kroky/k05_ucty.py", "krok_ucty"),
    ("A", "docs/NOVY.md", "dokumenty"), ("M", "jadro/a.py", ""), ("M", "SUCASTI.json", "")))
def test_testy_vybera_hlavna_verzia_a_len_cielene(druh, cesta, testy):
    vsetky = "siet_rada siet_sklad modul_odchod modul_tv moduly ha_poistky krok14 krok_ucty dokumenty"
    von = ks.testy_suboru(druh, cesta, ["pomoc_moduly.py", *(f"test_{x}.py" for x in vsetky.split())])
    assert von == [f"test_{x}.py" for x in testy.split()]


def test_beh_je_oddeleny_od_domu():
    p = ks.prikaz("j", Path("/k"), Path("/v"), "test_x.py")
    assert p[-3:] == ["-I", "/vstup/vnutri.py", "test_x.py"]
    volby = dict(x.split("=", 1) for a, x in zip(p, p[1:]) if a == "-p")
    assert volby["RootDirectory"] == "/k" and volby["BindReadOnlyPaths"] == "/usr /etc/ld.so.cache /v:/vstup"
    for v in ("PrivateNetwork", "DynamicUser", "NoNewPrivileges", "RestrictNamespaces", "PrivateDevices", "PrivateIPC"):
        assert volby[v] == "yes"
    assert volby["CapabilityBoundingSet"] == "" and volby["RestrictAddressFamilies"] == "AF_UNIX" and volby["InaccessiblePaths"] == "/tmp /var/tmp"
    for v in ("MemoryMax", "TasksMax", "RuntimeMaxSec", "LimitFSIZE", "CPUQuota"):
        assert volby[v]
    assert "size=256M" in volby["TemporaryFileSystem"] and "BindPaths" not in volby and "ReadWritePaths" not in volby


@pytest.mark.parametrize("vystup", (
    b"", b"nezmysel", b"[1]", b"[1, 0, 0]", b'[1, 0, "0", 1]', b"[-1, 0, 0, 1]", b"[true, 0, 0, 1]", b"[1e9, 0, 0, 1]",
    b"[1, 0, 0, 2]", b'{"a": [1, 0, 0, 1]}', b"[0, 1, 0, 1]\n[9, 0, 0, 1]", "[1, 0, 0, 1] ž".encode(), b"9" * 5000,
    pytest.param(b"[" * 60000, id="vnorene")))
def test_nezmyselnemu_vystupu_sa_neveri(vystup):
    assert ks.rozbor(vystup) is None and ks.rozbor(b"[5, 0, 1, 1]\n") == (5, 0, 1, 1)


def test_posudenie():
    z = {"a": (5, 0, 1, 1), "b": (0, 3, 0, 1)}                                 # `b` tu neprešlo ani predtým

    def posud(ponuka, vlastne=(), zaklad=z, podla_suboru=(["a", "b"],)):
        return ks.posud(zaklad, {**zaklad, **ponuka}, vlastne, podla_suboru)
    assert posud({"a": (6, 0, 0, 1), "b": None}) == posud({"n": (1, 0, 0, 1)}, ["n"]) == ("presla", "")
    assert posud({"a": (4, 0, 2, 1)}) == ("nepresla", "testy") and posud({"a": None}) == ("nepresla", "spadla")
    assert {posud({"n": n}, ["n"]) for n in ((2, 1, 0, 1), (0, 0, 1, 1), None)} == {("nepresla", "vlastne_testy")}
    assert posud({"a": (4, 1, 0, 1), "b": (3, 0, 0, 0)}) == ("na_cloveka", "podozriva")        # jeden stačí, neverí sa už ničomu
    assert {posud({}, zaklad={**z, "a": a}) for a in (None, (5, 0, 0, 0))} == {("nebezalo", "zaklad")}


@pytest.mark.parametrize("podla_suboru", ([], [["a"], []], [["a"], ["b"]]))
def test_vlastne_testy_ponuky_nestacia(podla_suboru):
    """Každý zmenený súbor potrebuje test hlavnej verzie, ktorý tu naozaj prešiel. Preskočený ani pokazený sa neráta."""
    z = {"a": (5, 0, 0, 1), "b": (0, 1, 4, 1)}
    assert ks.posud(z, {**z, "n": (9, 0, 0, 1)}, ["n"], podla_suboru) == ("na_cloveka", "bez_testov")


def test_pocty_zo_spravy(tmp_path):
    def pocty(text):
        (tmp_path / "a.xml").write_text(f"<testsuites><testsuite>{text}")
        return kv.spocitaj(tmp_path / "a.xml", "k")
    koniec, kanarik = "</testsuite></testsuites>", "<testcase name='k'><failure/></testcase>"
    ostatne = "<testcase name='a'/><testcase><failure/></testcase><testcase><skipped/></testcase><testcase><error/></testcase>"
    assert pocty(ostatne + kanarik + koniec) == [1, 2, 1, 1]
    for prepisany in ("", kanarik * 2, "<testcase name='k'/>", "<testcase name='k'><skipped/></testcase>"):
        assert pocty(ostatne + prepisany + koniec) == [1, 2, 1, 0]
    assert pocty(ostatne + kanarik) is None and kv.spocitaj(tmp_path / "nie-je.xml", "k") is None


# --- kedy sa smie ------------------------------------------------------------------------------------------------------

class Systemd:
    """Jednotka je obyčajný proces, ktorý zapíše svoje číslo a urobí `kod`."""
    PRESLO = "print('[3, 0, 0, 1]')"
    NESKONCI = "time.sleep(600)"
    # Skutočný vnútorný program. Vlastný priečinok na prácu má každá jednotka, presne ako naozaj.
    NAOZAJ = ("sys.path.append(sys.argv[2]); import kardea_skusobna_vnutri as kv; from pathlib import Path; "
              "kv.VSTUP, kv.PRACA, kv.KNIZNICE = map(Path, (sys.argv[1], *sys.argv[3:5])); os.makedirs(kv.PRACA); "
              "os.chdir(kv.VSTUP / 'strom'); sys.exit(kv.main(sys.argv[5:]))")

    def __init__(self, kde: Path):
        self.pid, self.praca, self.kod, self.spustene = kde / "pid", kde / "praca", self.PRESLO, []

    def prikaz(self, jednotka, koren, vstup, test, cas=0, pamat=""):
        self.spustene.append((jednotka.split("-")[2], test))
        zapis = f"open({str(self.pid)!r}, 'w').write(str(os.getpid()))"
        return [sys.executable, "-c", f"import os, sys, time; {zapis}; {self.kod}", str(vstup), str(BIN),
                str(self.praca / jednotka), str(self.praca / "nie-je"), test]

    def bezi(self) -> bool:
        try:
            return Path(f"/proc/{self.pid.read_text()}/stat").read_text().split()[2] != "Z"
        except (OSError, ValueError):
            return False

    def systemctl(self, co, *volby) -> str:
        if co == "kill" and self.bezi():
            os.kill(int(self.pid.read_text()), signal.SIGKILL)
        return "kardea-skusobna-x.service loaded active running\n" if co == "list-units" and self.bezi() else ""


@pytest.fixture
def s(tmp_path, monkeypatch):
    """Zapnutá skúšobňa v dome, kde je práve pokoj. V karanténe čaká jedna poctivá ponuka."""
    systemd = Systemd(tmp_path)
    monkeypatch.setattr(ks, "PRIECINOK", tmp_path)
    monkeypatch.setattr(ks, "prikaz", systemd.prikaz)
    monkeypatch.setattr(ks, "_systemctl", systemd.systemctl)
    monkeypatch.setattr(ks, "os", SimpleNamespace(geteuid=lambda: 0))
    if os.name != "posix":
        monkeypatch.setattr(ks, "_sam", lambda cakaj=0: nullcontext())
    ks.zapni()
    systemd.pokoj = tmp_path / "povolenie"
    systemd.pokoj.touch()
    systemd.karantena = tmp_path / "karantena.git"
    return systemd


@pytest.fixture
def ponuka(s, tmp_path):
    return Dom(tmp_path).ponuka({"jadro/vzor.py": DOBRY + "\n\nX = 1\n"})


def spusti(s, sha, capsys) -> tuple:
    """Tak, ako to príde zo siete: príkazom."""
    kod, von = ks.main(["spusti", str(s.karantena), sha]), capsys.readouterr().out
    v = json.loads(von)
    assert von.isascii() and v["vyznam"] == ks.VYZNAM[v["vysledok"]]           # diakritika by sa cestou zo stroja mohla pokaziť
    return kod, v["vysledok"], v["dovod"]


def vlakno(s, sha) -> tuple:
    von = []
    t = threading.Thread(target=lambda: von.append(ks.spusti(s.karantena, sha)))
    t.start()
    for _ in range(100):
        if s.bezi():
            return t, von
        time.sleep(0.1)
    raise AssertionError("skúška sa nezačala")


def nic_neostalo(s) -> bool:
    return not s.bezi() and not list(ks.PRIECINOK.glob("beh-*"))


def test_vypnuta_sa_nespusti_ani_na_prikaz_siete(s, capsys, monkeypatch):
    ks.vypni()
    s.pokoj.touch()
    monkeypatch.setattr(ks.subprocess, "Popen", lambda *a, **kw: pytest.fail("spustil sa program"))
    assert spusti(s, SHA, capsys) == (3, "nebezalo", "vypnuta") and s.spustene == []
    assert not (ks.PRIECINOK / "stav.json").exists()                           # nezaráta sa ani pokus, ani čas


@pytest.mark.parametrize("vek", (None, 61, -30))
def test_bez_cerstveho_potvrdenia_pokoja_sa_nespusti(s, capsys, vek):
    """V noci, pri budíku, rozhovore a aktualizácii ho počítač domácnosti neobnoví. Čas z budúcnosti sú posunuté hodiny."""
    s.pokoj.unlink() if vek is None else os.utime(s.pokoj, (time.time() - vek,) * 2)
    assert spusti(s, SHA, capsys) == (3, "nebezalo", "nie_je_pokoj") and s.spustene == []


def test_ovlada_ju_len_spravca_stroja(s, capsys, monkeypatch):
    ks.vypni()
    monkeypatch.setattr(ks, "os", SimpleNamespace(geteuid=lambda: 1000))
    for prikaz in (["zapni"], ["stav"], ["spusti", str(s.karantena), SHA]):
        assert ks.main(prikaz) == 2 and "len správca" in capsys.readouterr().err
    assert ks.prekazka() == "vypnuta" and s.spustene == []


@LINUX
def test_poctiva_ponuka_prejde_celou_cestou(s, ponuka, capsys):
    assert ks.stav()["caka"] == [ponuka]
    assert spusti(s, ponuka, capsys) == (0, "presla", "") and nic_neostalo(s)
    assert s.spustene == [(beh, test) for beh in ("zaklad", "ponuka") for test in ("test_vzor.py", "test_vzor_druhy.py")]
    stav = ks.stav()
    vysledok = stav["ponuky"][ponuka]["vysledok"]
    assert vysledok["testov"] == 6 and "Zlý úmysel to nevylučuje" in vysledok["vyznam"]
    assert stav["caka"] == [] and 0 < stav["dnes"] < 60 and not stav["bezi"]


@LINUX
@pytest.mark.parametrize("podvod", PODVODY)
def test_podvod_neprejde(s, tmp_path, podvod):
    s.kod, (subory, caka) = s.NAOZAJ, PODVODY[podvod]
    v = Dom(tmp_path).skus(subory, cas=60)
    assert (v["vysledok"], v["dovod"]) == caka and bool(s.spustene) == (caka[1] != "bez_testov")
    for p in Path("/proc").glob("[0-9]*/cmdline"):                             # po skúške z nej nežije žiadny proces
        with suppress(OSError):
            assert str(s.praca) not in p.read_text(errors="replace")


@LINUX
def test_privela_testov_ide_na_cloveka(s, ponuka, capsys, monkeypatch):
    """Skrátený výber by zatajil, že sa časť nevyskúšala."""
    monkeypatch.setattr(ks, "MAX_TESTOV", 1)
    assert spusti(s, ponuka, capsys) == (3, "na_cloveka", "vela_testov") and s.spustene == []


@LINUX
def test_strom_je_na_konci_cesty(s, tmp_path):
    """Testy jadra nájdu jeho moduly, ale cudzí priečinok v koreni nezatieni knižnicu, ktorou sa skúša."""
    s.kod, (koren, vstup) = s.NAOZAJ, ks._strom(tmp_path / "beh", "x", [])
    for cesta, obsah in (("rd/sucet.py", "A = 1\n"), ("json/__init__.py", "raise SystemExit(3)\n"),
                         ("testy/test_sucet.py", "from rd.sucet import A\n\n\ndef test_a():\n    assert A\n"),
                         ("testy/test_zly.py", "def test_b():\n    assert 0\n")):
        (vstup / "strom" / cesta).parent.mkdir(parents=True, exist_ok=True)
        (vstup / "strom" / cesta).write_text(obsah, encoding="utf-8")
    vysledky = [ks._jednotka("x", koren, vstup, test, 60, "", lambda: "") for test in ("test_sucet.py", "test_zly.py")]
    assert vysledky == [(1, 0, 0, 1), (0, 1, 0, 1)]


@LINUX
def test_dve_skusky_naraz_nebezia(s, ponuka, capsys):
    s.kod = s.NESKONCI
    t, von = vlakno(s, ponuka)
    assert ks.stav()["bezi"] and spusti(s, SHA, capsys) == (3, "nebezalo", "bezi_ina") and len(s.spustene) == 1
    assert s.bezi() and SHA not in ks.stav()["ponuky"]                         # prvú to neruší a druhej sa neráta pokus
    s.pokoj.unlink()                                                           # doma niekto prehovoril
    t.join(10)
    assert (von[0]["vysledok"], von[0]["dovod"]) == ("nebezalo", "prerusena") and nic_neostalo(s)
    assert ks.stav()["caka"] == [ponuka]                                       # o ponuke to nehovorí nič, skúsi sa znova


@LINUX
def test_vypnutie_pocas_skusky_ju_hned_zastavi_a_nic_nenecha(s, ponuka, capsys):
    s.kod = s.NESKONCI
    t, von = vlakno(s, ponuka)
    od = time.monotonic()
    assert ks.main(["vypni"]) == 0 and time.monotonic() - od < 8 and nic_neostalo(s)
    assert not json.loads(capsys.readouterr().out)["zapnuta"] and not s.karantena.exists() and not s.pokoj.exists()
    t.join(10)
    assert (von[0]["vysledok"], von[0]["dovod"]) == ("nebezalo", "prerusena")
    assert spusti(s, ponuka, capsys) == (3, "nebezalo", "vypnuta") and len(s.spustene) == 1


@LINUX
def test_po_zabitom_programe_uprace_dalsi_beh(s, ponuka, capsys):
    """Skúška, ktorú nemá kto strážiť, a priečinok po nej."""
    s.kod = s.NESKONCI
    opustena = ks.subprocess.Popen(s.prikaz("kardea-skusobna-x", None, ks.PRIECINOK, ""))
    (ks.PRIECINOK / "beh-stary" / "strom").mkdir(parents=True)
    while not s.bezi():
        time.sleep(0.05)
    s.kod = s.PRESLO
    assert spusti(s, ponuka, capsys)[1] == "presla" and opustena.wait(5) == -signal.SIGKILL and nic_neostalo(s)


def test_ked_system_neodpoveda_netvrdi_ze_nic_nebezi(s, capsys, monkeypatch):
    monkeypatch.setattr(ks, "_systemctl", lambda *prikaz: None)
    hodiny = iter(range(0, 1000, 6))
    monkeypatch.setattr(ks, "time", SimpleNamespace(monotonic=lambda: next(hodiny), sleep=lambda x: None))
    assert ks.main(["vypni"]) == 1 and "nedá zastaviť" in capsys.readouterr().err and ks.prekazka() == "vypnuta"


def test_vycerpany_denny_strop(s, capsys, monkeypatch):
    trvanie = []
    monkeypatch.setattr(ks, "vyskusaj", lambda karantena, sha, **kw: trvanie.append(sha) or ks.nebezalo(sha, "zaklad"))
    stav = ks.PRIECINOK / "stav.json"

    def minute(sekund, den="%Y-%m-%d"):
        stav.write_text(json.dumps({"den": time.strftime(den), "sekund": sekund, "ponuky": {}}), encoding="utf-8")
    minute(ks.DENNE - 2 * ks.CAS + 1)                                          # celá skúška by sa už nezmestila
    assert spusti(s, SHA, capsys) == (3, "nebezalo", "denny_strop") and not trvanie and not ks.stav()["ma_cas"]
    minute(ks.DENNE - 2 * ks.CAS)
    assert spusti(s, SHA, capsys)[2] == "zaklad" and trvanie == [SHA]
    minute(ks.DENNE, den="2026-01-01")                                         # ráno sa začína odznova
    assert ks.stav()["dnes"] == 0 and spusti(s, SHA, capsys)[2] == "zaklad"
    minute(100)
    ks.vypni()
    ks.zapni()
    assert ks.stav()["dnes"] == 100                                            # vypnutím a zapnutím sa strop nevynuluje
    stav.write_text("{", encoding="utf-8")                                     # poškodený nedá nový čas, ani nezamkne navždy
    s.pokoj.touch()
    assert spusti(s, SHA, capsys)[2] == "denny_strop" and json.loads(stav.read_text(encoding="utf-8"))["sekund"] == ks.DENNE


def test_cas_a_pokus_sa_rataju_aj_ked_program_niekto_zabije(s, monkeypatch):
    def zabity(*a, **kw):
        raise KeyboardInterrupt
    monkeypatch.setattr(ks, "vyskusaj", zabity)
    for pokus in (1, 2, 3):
        with pytest.raises(KeyboardInterrupt):
            ks.spusti(s.karantena, SHA)
        assert ks.stav()["dnes"] == pokus * 2 * ks.CAS and ks.stav()["ponuky"][SHA]["pokusov"] == pokus
    assert ks.spusti(s.karantena, SHA)["dovod"] == "denny_strop"


def test_najprv_ide_najmenej_skusana_ponuka_a_po_troch_pokusoch_uz_nie(s, monkeypatch):
    s.karantena.mkdir()
    monkeypatch.setattr(ks, "riadok", lambda *a: "d\na\nc\nb\ne")
    ponuky = {x: {"pokusov": n, "vysledok": ks.nebezalo(x, "zaklad")} for x, n in (("a", 2), ("b", 1), ("c", 3))}
    ponuky["e"] = {"pokusov": 1, "vysledok": {**ks.nebezalo("e", ""), "vysledok": "na_cloveka"}}
    assert ks.caka({"ponuky": ponuky}) == ["d", "b", "a"]
