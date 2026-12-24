"""Testy pre kardea_skusobna.py: čo sa pustí samo, ako je beh oddelený a že sa neverí ničomu, čo cudzí kód vypíše.

Skutočné oddelenie skúša naživo skusky/skusobna.py, potrebuje systemd a práva správcu."""

import json
import sys
from pathlib import Path

import pytest

BIN = Path(__file__).resolve().parents[1] / "jadro/kardea/bin"
sys.path.append(str(BIN))
import kardea_skusobna as ks  # noqa: E402
import kardea_skusobna_vnutri as kv  # noqa: E402


@pytest.mark.parametrize("druh, cesta, dovod", (
    ("M", "jadro/siet/rada.py", ""), ("A", "testy/test_novy.py", ""), ("A", "jadro/moduly/tv/modul.json", ""),
    ("M", "testy/test_siet_rada.py", "meni_testy"), ("D", "testy/test_siet_rada.py", "meni_testy"), ("A", "testy/conftest.py", "meni_kontrolu"),
    ("A", "conftest.py", "meni_kontrolu"), ("A", "json.py", "meni_kontrolu"), ("A", "jadro/x.pth", "meni_kontrolu"), ("A", "pytest.ini", "meni_kontrolu"),
    ("M", "nastroje/kontrola_udajov.py", "meni_kontrolu"), ("M", "jadro/kardea/bin/kardea_skusobna_vnutri.py", "meni_kontrolu"),
    ("A", "jadro/sitecustomize.py", "meni_kontrolu")))
def test_ponuka_si_neupravi_vlastnu_kontrolu(druh, cesta, dovod):
    assert ks.pripustna([("A", "docs/x.md"), (druh, cesta)]) == dovod


def test_testy_vybera_hlavna_verzia_a_len_cielene():
    vsetky = ["test_siet_rada.py", "test_siet_sklad.py", "test_modul_odchod.py", "test_moduly.py", "test_ha_poistky.py", "test_krok14.py", "test_krok_ucty.py",
              "pomoc_moduly.py"]
    assert ks.vyber_testy([("M", "jadro/siet/rada.py")], vsetky) == ["test_siet_rada.py"]
    assert ks.vyber_testy([("M", "jadro/moduly/odchod/balicek.yaml.tpl"), ("A", "testy/test_x.py")], vsetky) == [
        "test_modul_odchod.py", "test_moduly.py"]
    assert ks.vyber_testy([("M", "jadro/kardea/bin/kardea_ha_poistky.py"), ("M", "rd/kroky/k05_ucty.py")], vsetky) == ["test_ha_poistky.py", "test_krok_ucty.py"]
    assert ks.vyber_testy([("M", "docs/MODULY.md"), ("M", "a.py")], vsetky) == []


def test_beh_je_oddeleny_od_domu():
    p = ks.prikaz("j", Path("/k"), Path("/v"))
    volby = dict(x.split("=", 1) for a, x in zip(p, p[1:]) if a == "-p")
    assert volby["RootDirectory"] == "/k" and volby["BindReadOnlyPaths"] == "/usr /etc/ld.so.cache /v:/vstup"
    for v in ("PrivateNetwork", "DynamicUser", "NoNewPrivileges", "RestrictNamespaces", "PrivateDevices", "PrivateIPC"):
        assert volby[v] == "yes"
    assert volby["CapabilityBoundingSet"] == "" and volby["RestrictAddressFamilies"] == "AF_UNIX" and volby["InaccessiblePaths"] == "/tmp /var/tmp"
    for v in ("MemoryMax", "TasksMax", "RuntimeMaxSec", "LimitFSIZE", "CPUQuota"):
        assert volby[v]
    assert "size=256M" in volby["TemporaryFileSystem"] and "BindPaths" not in volby and "ReadWritePaths" not in volby


@pytest.mark.parametrize("vystup", (
    b"", b"nezmysel", b"[1]", b'{"test_a.py": [1, 0]}', b'{"test_a.py": [1, 0, "0"]}', b'{"test_a.py": [-1, 0, 0]}', b'{"test_a.py": [true, 0, 0]}',
    b'{"cudzi.py": [1, 0, 0]}', b'{"test_a.py": [1e9, 0, 0]}', '{"test_a.py": [1, 0, 0], "ž": [1, 0, 0]}'.encode(), b"9" * 5000))
def test_nezmyselnemu_vystupu_sa_neveri(vystup):
    assert ks.rozbor(vystup, ["test_a.py"]) is None


def test_posudenie():
    z = {"a": (5, 0, 1), "b": (0, 3, 0)}                                       # `b` tu neprešlo ani predtým
    assert ks.rozbor(b'text\n{"a": [5, 0, 1]}\n', ["a"]) == {"a": (5, 0, 1)}
    assert ks.posud(z, {"a": (6, 0, 0), "b": (0, 3, 0)}, []) == ("presla", "")
    assert ks.posud(z, {"a": (4, 0, 2)}, []) == ("nepresla", "testy") == ks.posud(z, {"b": (0, 0, 0)}, [])
    assert ks.posud(z, None, []) == ("nepresla", "spadla") and ks.posud(None, None, []) == ("nebezalo", "zaklad")
    assert ks.posud(z, {"a": (5, 0, 0), "n": (2, 1, 0)}, ["n"]) == ("nepresla", "vlastne_testy") == ks.posud(z, {"a": (5, 0, 0)}, ["n"])
    assert ks.posud({}, {}, []) == ("na_cloveka", "bez_testov")


def test_pocty_zo_spravy(tmp_path):
    (tmp_path / "pol.xml").write_text("<testsuites><testsuite><testca")
    assert kv.spocitaj(tmp_path / "nie-je.xml") == kv.spocitaj(tmp_path / "pol.xml") == [0, 1, 0]
    (tmp_path / "a.xml").write_text("<testsuites><testsuite><testcase/><testcase><failure/></testcase><testcase><skipped/></testcase>"
                                    "<testcase><error/></testcase></testsuite></testsuites>")
    assert kv.spocitaj(tmp_path / "a.xml") == [1, 2, 1] and json.dumps(kv.spocitaj(tmp_path / "a.xml")) == "[1, 2, 1]"
