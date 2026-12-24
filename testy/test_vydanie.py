"""Testy pre nastroje/vydaj.py a rd/vydanie.py: zostavenie, podpis a overenie vydania.

Kľúče a dočasné repozitáre vznikajú za behu v dočasných priečinkoch; žiadna
skutočná hodnota ani tajomstvo sa sem nepíše.
"""

import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

import rd.vydanie as vydanie_modul
from rd.vydanie import ChybaVydania

import test_siet_uzavierka as siet

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("vydaj", ROOT / "nastroje" / "vydaj.py")
vydaj = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vydaj)

VERZIA = "2026.12.1"
NAJSTARSIA = "2026.1.0"
ZAKAZANE_SLOVO = "zakazaneslovoq"


def _spusti(prikaz, cwd=None):
    return subprocess.run(prikaz, cwd=cwd, capture_output=True, check=True)


def _git(repo, *argumenty):
    _spusti(["git", "-C", str(repo), "-c", "user.name=test", "-c",
             "user.email=test@example.com", *argumenty])


def _mini_repo(cesta, verzia, zmeny, extra_subor=None):
    """Malý dočasný git repozitár s VERZIA, ZMENY.md a jedným súborom."""
    cesta = Path(cesta)
    _spusti(["git", "init", "-q", str(cesta)])
    (cesta / "VERZIA").write_text(verzia + "\n", encoding="utf-8")
    (cesta / "ZMENY.md").write_text(zmeny, encoding="utf-8")
    (cesta / "rd").mkdir()
    (cesta / "rd" / "mod.py").write_text("# modul\nHODNOTA = 1\n", encoding="utf-8")
    if extra_subor:
        meno, obsah = extra_subor
        (cesta / meno).write_text(obsah, encoding="utf-8")
    _git(cesta, "add", "-A")
    _git(cesta, "commit", "-qm", "zaklad vydania")
    sha = _spusti(["git", "-C", str(cesta), "rev-parse", "HEAD"], ).stdout.decode().strip()
    return cesta, sha


@pytest.fixture(scope="session")
def kluce(tmp_path_factory):
    """Dočasný pár Ed25519 kľúčov vytvorený cez openssl."""
    cesta = tmp_path_factory.mktemp("kluce")
    sukromny = cesta / "sukromny.pem"
    verejny = cesta / "verejny.pub"
    _spusti(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(sukromny)])
    _spusti(["openssl", "pkey", "-in", str(sukromny), "-pubout", "-out", str(verejny)])
    return {"dir": cesta, "sukromny": sukromny, "verejny": verejny}


@pytest.fixture(scope="session")
def verejne_kluce(kluce, tmp_path_factory):
    """Priečinok s verejným kľúčom tak, ako ho číta rd/vydanie.over."""
    cesta = tmp_path_factory.mktemp("kluce-over")
    shutil.copy(kluce["verejny"], cesta / "redimo-test.pub")
    return cesta


@pytest.fixture(scope="session")
def repo(tmp_path_factory):
    cesta, sha = _mini_repo(
        tmp_path_factory.mktemp("repo"), VERZIA,
        "## %s\nModuly: rd\nSúhlas: žiadny\n- Prvá zmena pre ľudí.\n" % VERZIA)
    zakazane = cesta.parent / "zakazane.txt"
    zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")
    return {"cesta": cesta, "sha": sha, "zakazane": zakazane}


@pytest.fixture(scope="session")
def podpis_kluce(kluce, verejne_kluce, tmp_path_factory):
    """Nastaví nástroju podpisu cestu k verejným kľúčom z dočasného priečinka."""
    stara = vydaj.KLUCE_CESTA
    vydaj.KLUCE_CESTA = str(verejne_kluce)
    yield verejne_kluce
    vydaj.KLUCE_CESTA = stara


@pytest.fixture(scope="session")
def vydanie(repo, kluce, podpis_kluce, tmp_path_factory):
    """Zostavené a podpísané vydanie; podpis beží s kľúčom z otvoreného deskriptora."""
    vystup = tmp_path_factory.mktemp("vydanie")
    kod = vydaj.main(["zostav", "--repo", str(repo["cesta"]), "--ref", repo["sha"],
                      "--vystup", str(vystup), "--zakazane", str(repo["zakazane"]),
                      "--najstarsia", NAJSTARSIA, "--zavaznost", "dolezita"])
    assert kod == 0
    fd = os.open(kluce["sukromny"], os.O_RDONLY)
    try:
        kod = vydaj.main(["podpis", "--vystup", str(vystup), "--kluc-fd", str(fd)])
    finally:
        os.close(fd)
    assert kod == 0
    return vystup


@pytest.fixture()
def kopia(vydanie, tmp_path):
    """Kópia hotového vydania pre test, ktorý ho pozmení."""
    ciel = tmp_path / "vydanie"
    shutil.copytree(vydanie, ciel)
    return ciel


def _archiv(kopia):
    return kopia / ("redimo-domov-%s.tar.gz" % VERZIA)


def test_spravne_vydanie_prejde(vydanie, verejne_kluce):
    v = vydanie_modul_over(vydanie, verejne_kluce, "2026.6.0")
    assert v.verzia == VERZIA
    assert v.najstarsia == NAJSTARSIA
    assert v.zavaznost == "dolezita"
    assert v.moduly == ("rd",)
    assert len(v.odtlacok_archivu) == 64
    assert "VERZIA" in v.subory
    assert v.subory["VERZIA"]["prava"] in (0o644, 0o664)  # git archive drží režim z stromu


def vydanie_modul_over(priecinok, kluce, teraz):
    return vydanie_modul.over(str(priecinok), str(kluce), teraz)


def test_zmeneny_bajt_v_supise_neprejde(kopia, verejne_kluce):
    cesta = kopia / "SUPIS.json"
    data = cesta.read_bytes()
    assert b'"dolezita"' in data
    cesta.write_bytes(data.replace(b'"dolezita"', b'"bezpecna"'))
    with pytest.raises(ChybaVydania, match="odpis"):
        vydanie_modul_over(kopia, verejne_kluce, "2026.6.0")


def test_zmeneny_bajt_v_archive_neprejde(kopia, verejne_kluce):
    with open(_archiv(kopia), "ab") as f:
        f.write(b"x")
    with pytest.raises(ChybaVydania, match="Odtlačok archívu"):
        vydanie_modul_over(kopia, verejne_kluce, "2026.6.0")


def test_zmeneny_bajt_v_podpise_neprejde(kopia, verejne_kluce):
    sig = kopia / "SUPIS.sig"
    data = bytearray(sig.read_bytes())
    data[0] ^= 0xFF
    sig.write_bytes(bytes(data))
    with pytest.raises(ChybaVydania, match="odpis"):
        vydanie_modul_over(kopia, verejne_kluce, "2026.6.0")


def test_cudzi_kluc_neprejde(kopia, tmp_path):
    cudzi = tmp_path / "cudzi"
    cudzi.mkdir()
    _spusti(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(cudzi / "priv.pem")])
    _spusti(["openssl", "pkey", "-in", str(cudzi / "priv.pem"), "-pubout",
             "-out", str(cudzi / "iny.pub")])
    with pytest.raises(ChybaVydania, match="neoveril"):
        vydanie_modul_over(kopia, cudzi, "2026.6.0")


def test_bez_kluca_over_vzdy_odmietne(kopia, tmp_path):
    prazdne = tmp_path / "prazdne"
    prazdne.mkdir()
    with pytest.raises(ChybaVydania, match="žiadny verejný kľúč"):
        vydanie_modul_over(kopia, prazdne, "2026.6.0")


def test_navrat_na_starsiu_alebo_rovnaku_neprejde(vydanie, verejne_kluce):
    for teraz in (VERZIA, "2027.1.0", "2025.12.9"):
        with pytest.raises(ChybaVydania):
            vydanie_modul_over(vydanie, verejne_kluce, teraz)


def _vytvor_archiv(cesta, cleny):
    """cleny: zoznam (TarInfo, obsah bytes alebo None)."""
    with tarfile.open(cesta, "w:gz") as tar:
        for info, obsah in cleny:
            if obsah is None:
                tar.addfile(info)
            else:
                info.size = len(obsah)
                tar.addfile(info, io.BytesIO(obsah))


def _vydanie_z_kopie(vydanie, verejne_kluce, kopia):
    """Overenie pôvodného vydania, ale so súpisom z kópie (tam je pozmenený archív)."""
    import dataclasses
    v = vydanie_modul_over(vydanie, verejne_kluce, "2026.6.0")
    return dataclasses.replace(v, priecinok=str(kopia))


def test_archiv_s_cestou_mimo_stromu_odmietnuty(vydanie, verejne_kluce, tmp_path):
    info = tarfile.TarInfo("../zlom")
    kopia = tmp_path / "kopie"
    shutil.copytree(vydanie, kopia)
    _vytvor_archiv(_archiv(kopia), [(info, b"zly obsah")])
    v = _vydanie_z_kopie(vydanie, verejne_kluce, kopia)
    koren = tmp_path / "koren"
    with pytest.raises(ChybaVydania, match="mimo strom"):
        vydanie_modul.rozbal(v, str(koren))
    assert not (tmp_path / "zlom").exists()
    assert list(koren.iterdir()) == [] if koren.exists() else True


def test_odkaz_mimo_stromu_odmietnuty(vydanie, verejne_kluce, tmp_path):
    kopia = tmp_path / "kopie"
    shutil.copytree(vydanie, kopia)
    info = tarfile.TarInfo("von")
    info.type = tarfile.SYMTYPE
    info.linkname = "../../vonku"
    _vytvor_archiv(_archiv(kopia), [(info, None)])
    v = _vydanie_z_kopie(vydanie, verejne_kluce, kopia)
    koren = tmp_path / "koren"
    with pytest.raises(ChybaVydania, match="zakázaný člen"):
        vydanie_modul.rozbal(v, str(koren))
    assert not (tmp_path / "vonku").exists()


def test_tvrdy_odkaz_odmietnuty(vydanie, verejne_kluce, tmp_path):
    kopia = tmp_path / "kopie"
    shutil.copytree(vydanie, kopia)
    info = tarfile.TarInfo("tvrdok")
    info.type = tarfile.LNKTYPE
    info.linkname = "VERZIA"
    _vytvor_archiv(_archiv(kopia), [(info, None)])
    v = _vydanie_z_kopie(vydanie, verejne_kluce, kopia)
    koren = tmp_path / "koren"
    with pytest.raises(ChybaVydania, match="zakázaný člen"):
        vydanie_modul.rozbal(v, str(koren))


def test_vyvojova_verzia_sa_nezostavi(tmp_path):
    repo, sha = _mini_repo(tmp_path / "repo", "2026.12.1-vyvoj",
                           "## 2026.12.1-vyvoj\nSúhlas: žiadny\n- zmena\n")
    zakazane = tmp_path / "zakazane.txt"
    zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")
    vystup = tmp_path / "vystup"
    kod = vydaj.main(["zostav", "--repo", str(repo), "--ref", sha, "--vystup", str(vystup),
                      "--zakazane", str(zakazane)])
    assert kod == 1
    assert not vystup.exists() or not any(vystup.iterdir())


def test_chybajuci_nadpis_verzie_v_zmeny(tmp_path):
    repo, sha = _mini_repo(tmp_path / "repo", VERZIA, "# Zmeny\n- bez nadpisu verzie\n")
    zakazane = tmp_path / "zakazane.txt"
    zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")
    kod = vydaj.main(["zostav", "--repo", str(repo), "--ref", sha, "--vystup",
                      str(tmp_path / "vystup"), "--zakazane", str(zakazane)])
    assert kod == 1


def test_nalez_v_historii_zastavi_zostav(tmp_path):
    repo, sha = _mini_repo(tmp_path / "repo", VERZIA,
                           "## %s\nSúhlas: žiadny\n- zmena\n" % VERZIA,
                           extra_subor=("poznam.txt", "toto obsahuje %s vo vete\n" % ZAKAZANE_SLOVO))
    zakazane = tmp_path / "zakazane.txt"
    zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")
    kod = vydaj.main(["zostav", "--repo", str(repo), "--ref", sha, "--vystup",
                      str(tmp_path / "vystup"), "--zakazane", str(zakazane)])
    assert kod == 1


def test_dve_zostavy_toho_isteho_commitu_su_bajt_po_bajte_rovnake(repo, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for ciel in (a, b):
        kod = vydaj.main(["zostav", "--repo", str(repo["cesta"]), "--ref", repo["sha"],
                          "--vystup", str(ciel), "--zakazane", str(repo["zakazane"]),
                          "--najstarsia", NAJSTARSIA])
        assert kod == 0
    assert (_archiv(a).read_bytes() == _archiv(b).read_bytes())
    assert (a / "SUPIS.json").read_bytes() == (b / "SUPIS.json").read_bytes()


def test_zapis_druhykrat_do_vydania_odmietnuty(repo, kluce, podpis_kluce, tmp_path):
    vystup = tmp_path / "vydanie"
    zak = ["--zakazane", str(repo["zakazane"])]
    assert vydaj.main(["zostav", "--repo", str(repo["cesta"]), "--ref", repo["sha"],
                       "--vystup", str(vystup), *zak]) == 0
    assert vydaj.main(["zostav", "--repo", str(repo["cesta"]), "--ref", repo["sha"],
                       "--vystup", str(vystup), *zak]) == 1
    fd = os.open(kluce["sukromny"], os.O_RDONLY)
    try:
        assert vydaj.main(["podpis", "--vystup", str(vystup), "--kluc-fd", str(fd)]) == 0
        assert vydaj.main(["podpis", "--vystup", str(vystup), "--kluc-fd", str(fd)]) == 1
    finally:
        os.close(fd)


def test_sukromny_kluc_nie_je_v_argumentoch(monkeypatch, repo, kluce, podpis_kluce, tmp_path):
    zaznam = []
    real_run = subprocess.run

    def wrapper(prikaz, *a, **kw):
        zaznam.append([str(c) for c in prikaz])
        return real_run(prikaz, *a, **kw)

    monkeypatch.setattr(vydaj.subprocess, "run", wrapper)
    vystup = tmp_path / "vydanie"
    assert vydaj.main(["zostav", "--repo", str(repo["cesta"]), "--ref", repo["sha"],
                       "--vystup", str(vystup), "--zakazane", str(repo["zakazane"])]) == 0
    sukromny_obsah = kluce["sukromny"].read_text()
    fd = os.open(kluce["sukromny"], os.O_RDONLY)
    try:
        assert vydaj.main(["podpis", "--vystup", str(vystup), "--kluc-fd", str(fd)]) == 0
    finally:
        os.close(fd)
    vsetky = [cast for prikaz in zaznam for cast in prikaz]
    assert all(sukromny_obsah not in cast for cast in vsetky)
    assert all("PRIVATE KEY" not in cast for cast in vsetky)
    assert any("/dev/fd/" in cast for cast in vsetky)


def test_rozbal_prepni_a_vrat(vydanie, verejne_kluce, tmp_path):
    v = vydanie_modul_over(vydanie, verejne_kluce, "2026.6.0")
    koren = tmp_path / "koren"
    cesta = vydanie_modul.rozbal(v, str(koren))
    assert cesta == str(koren / VERZIA)
    assert (koren / VERZIA / "VERZIA").read_text().strip() == VERZIA
    assert (koren / VERZIA / "rd" / "mod.py").exists()
    with pytest.raises(ChybaVydania, match="existuje"):          # hotové vydanie sa neprepíše
        vydanie_modul.rozbal(v, str(koren))
    assert vydanie_modul.prepni(str(koren), VERZIA) is None and vydanie_modul.aktualna(str(koren)) == VERZIA
    (koren / "2026.12.2").mkdir()
    for cudzia in ("2026.12.2", "2099.1.0"):                     # bez overenia sa nezapne
        with pytest.raises(ChybaVydania, match="nie je overená"):
            vydanie_modul.prepni(str(koren), cudzia)
    (tmp_path / "cudzie").mkdir()
    for cesta in (str(tmp_path / "cudzie"), "../cudzie", "", "."):
        with pytest.raises(ChybaVydania, match="Neplatná verzia"):
            vydanie_modul.prepni(str(koren), cesta)
    assert vydanie_modul.aktualna(str(koren)) == VERZIA

    (koren / ".overene-2026.12.2").write_text("x")
    assert vydanie_modul.prepni(str(koren), "2026.12.2") == VERZIA
    with pytest.raises(ChybaVydania, match="nie je novšia"):     # späť len výslovným návratom
        vydanie_modul.prepni(str(koren), VERZIA)
    assert vydanie_modul.vrat(str(koren)) == VERZIA == vydanie_modul.aktualna(str(koren))


def test_neuspesne_zapnutie_nezabudne_kam_sa_vratit(tmp_path, monkeypatch):
    koren = tmp_path / "koren"
    for verzia in ("2026.1.1", "2026.1.2", "2026.1.4"):
        (koren / verzia).mkdir(parents=True)
        (koren / f".overene-{verzia}").write_text("x")
    vydanie_modul.prepni(str(koren), "2026.1.1")
    vydanie_modul.prepni(str(koren), "2026.1.2")
    with pytest.raises(ChybaVydania, match="nie je overená"):
        vydanie_modul.prepni(str(koren), "2026.1.3")

    def plny_disk(*_):
        raise OSError(28, "plný disk")
    monkeypatch.setattr(vydanie_modul, "_prehod", plny_disk)
    with pytest.raises(OSError):
        vydanie_modul.prepni(str(koren), "2026.1.4")
    monkeypatch.undo()
    assert vydanie_modul.aktualna(str(koren)) == "2026.1.2" and vydanie_modul.vrat(str(koren)) == "2026.1.1"


def test_supis_vymeneny_po_overeni_sa_nepouzije(kopia, verejne_kluce, monkeypatch):
    povodne = vydanie_modul._openssl

    def openssl(argumenty):
        vysledok = povodne(argumenty)
        (kopia / "SUPIS.json").write_text("{}", encoding="utf-8")
        return vysledok
    monkeypatch.setattr(vydanie_modul, "_openssl", openssl)
    assert vydanie_modul_over(kopia, verejne_kluce, "2026.6.0").verzia == VERZIA


def test_relativny_vystup_ide_kam_ma(repo, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert vydaj.main(["zostav", "--repo", str(repo["cesta"]), "--ref", repo["sha"], "--vystup", "vystup",
                       "--zakazane", str(repo["zakazane"])]) == 0
    assert (tmp_path / "vystup" / ("redimo-domov-%s.tar.gz" % VERZIA)).is_file()
    assert not (repo["cesta"] / "vystup").exists()


# --- súhlas a zoznam vydaní ---------------------------------------------------

@pytest.mark.parametrize("riadok,zavaznost,suhlas", [
    ("Súhlas: žiadny", "bezpecnostna", []),
    ("Súhlas: Žiadny.", "bezna", []),
    ("Súhlas: počasie z nového zdroja, raz za hodinu; nový poskytovateľ AI", "bezna",
     ["počasie z nového zdroja, raz za hodinu", "nový poskytovateľ AI"]),
    ("Súhlas: nový poskytovateľ AI", "bezpecnostna", None),
    ("- bez riadku", "bezna", None), ("Súhlas:", "bezna", None), ("Súhlas: ;", "bezna", None),
    ("Súhlas: žiadne nové", "bezna", None), ("Súhlas: žiadny\nSúhlas: kamera", "bezna", None),
])
def test_bez_jasneho_suhlasu_sa_vydanie_nezostavi(tmp_path, riadok, zavaznost, suhlas):
    repo, sha = _mini_repo(tmp_path / "repo", VERZIA, "## %s\n%s\n- zmena\n\n## 2026.11.1\nSúhlas: žiadny\n"
                           % (VERZIA, riadok))
    zakazane, vystup = tmp_path / "zakazane.txt", tmp_path / "vystup"
    zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")
    kod = vydaj.main(["zostav", "--repo", str(repo), "--ref", sha, "--vystup", str(vystup), "--zakazane", str(zakazane),
                      "--zavaznost", zavaznost])
    assert kod == (1 if suhlas is None else 0)
    if suhlas is None:
        assert not vystup.exists()
    else:
        assert json.loads((vystup / "SUPIS.json").read_text(encoding="utf-8"))["suhlas"] == suhlas


CAS = "2027-02-05T18:00:00Z"


def _zoznam(vystup, *volby, predosly="nic", vydane=CAS):
    return vydaj.main(["zoznam", "--predosly", str(predosly), "--vystup", str(vystup), "--vydane", vydane, *map(str, volby)])


def _podpis_zoznamu(vystup, kluce):
    fd = os.open(kluce["sukromny"], os.O_RDONLY)
    try:
        return vydaj.main(["podpis", "--co", "zoznam", "--vystup", str(vystup), "--kluc-fd", str(fd)])
    finally:
        os.close(fd)


def _over_zoznam(p, kluce, teraz="2027-02-06T00:00:00Z", poradie=0):
    return vydanie_modul.over_zoznam((p / "vydania.json").read_bytes(), (p / "vydania.sig").read_bytes(), str(kluce),
                                     vydanie_modul.cas_z_textu(teraz), poradie)


def test_zoznam_vydani_od_vyroby_po_overenie(vydanie, kluce, verejne_kluce, podpis_kluce, tmp_path):
    prvy, druhy = tmp_path / "prvy", tmp_path / "druhy"
    assert _zoznam(prvy, "--vydanie", vydanie, "--podiel", 10, "--kanal", "stabilne") == 0
    assert _podpis_zoznamu(prvy, kluce) == 0 and _podpis_zoznamu(prvy, kluce) == 1
    z = _over_zoznam(prvy, verejne_kluce)
    v = z.vydania[0]
    assert (z.poradie, z.plati_do - z.vydane) == (1, 30 * 86400) and z.vydane == vydanie_modul.cas_z_textu(CAS)
    assert (v.verzia, v.zavaznost, v.najstarsia, v.kanal, v.podiel, v.zmeny, v.cesta) == (
        VERZIA, "dolezita", NAJSTARSIA, "stabilne", 10, ("Prvá zmena pre ľudí.",), VERZIA + "/")
    assert v.velkost == _archiv(vydanie).stat().st_size
    assert _zoznam(prvy, predosly=prvy / "vydania.json") == 1                    # hotový zoznam sa neprepíše

    # Predĺženie platnosti bez nového vydania a potom väčší podiel tej istej verzie.
    assert _zoznam(druhy, predosly=prvy / "vydania.json", vydane="2027-02-19T18:00:00Z") == 0
    assert _podpis_zoznamu(druhy, kluce) == 0
    assert _over_zoznam(druhy, verejne_kluce, poradie=1).vydania == z.vydania
    assert _over_zoznam(druhy, verejne_kluce, poradie=2).poradie == 2
    treti = tmp_path / "treti"
    assert _zoznam(treti, "--vydanie", vydanie, "--podiel", 50, "--kanal", "stabilne", predosly=druhy / "vydania.json",
                   vydane="2027-02-20T18:00:00Z") == 0
    data = json.loads((treti / "vydania.json").read_text(encoding="utf-8"))
    assert data["poradie"] == 3 and [x["podiel"] for x in data["vydania"]] == [50]


def test_zoznam_odmietne_nepodpisane_zmenene_a_nejasne(vydanie, kopia, podpis_kluce, tmp_path):
    volby = ("--podiel", 10, "--kanal", "stabilne")
    ciel = tmp_path / "ciel"
    assert _zoznam(ciel, "--vydanie", vydanie) == 1                              # chýba podiel a kanál
    assert _zoznam(ciel, "--vydanie", vydanie, "--podiel", 101, "--kanal", "stabilne") == 1
    assert _zoznam(ciel, "--vydanie", vydanie, *volby, vydane="včera") == 1
    assert _zoznam(ciel, predosly=vydanie / "SUPIS.json") == 1
    prvy = tmp_path / "prvy"
    assert _zoznam(prvy, "--vydanie", vydanie, *volby) == 0
    assert _zoznam(ciel, predosly=prvy / "vydania.json", vydane="2027-02-04T18:00:00Z") == 1
    data = json.loads((prvy / "vydania.json").read_text(encoding="utf-8"))
    data["vydania"][0]["odtlacok_supisu"] = "0" * 64
    iny = tmp_path / "iny.json"
    iny.write_text(json.dumps(data), encoding="utf-8")
    assert _zoznam(ciel, "--vydanie", vydanie, *volby, predosly=iny) == 1         # rovnaké číslo, iný obsah
    with open(_archiv(kopia), "ab") as f:
        f.write(b"x")
    assert _zoznam(ciel, "--vydanie", kopia, *volby) == 1
    (kopia / "SUPIS.sig").unlink()
    assert _zoznam(ciel, "--vydanie", kopia, *volby) == 1
    assert not ciel.exists()


def _podpisany(tmp_path, kluce, data):
    (tmp_path / "vydania.json").write_text(json.dumps(data), encoding="utf-8")
    _spusti(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(kluce["sukromny"]), "-in",
             str(tmp_path / "vydania.json"), "-out", str(tmp_path / "vydania.sig")])
    return tmp_path


def _data(**zmeny):
    polozka = {"verzia": "2027.2.0", "zavaznost": "bezna", "najstarsia": "2027.1.0", "kanal": "stabilne", "podiel": 10,
               "zmeny": ["Zmena."], "cesta": "2027.2.0/", "velkost": 10, "odtlacok_supisu": "a" * 64}
    zoznam = {p: zmeny.pop(p) for p in ("format", "poradie", "vydane", "plati_do", "vydania") if p in zmeny}
    return {"format": 1, "poradie": 12, "vydane": CAS, "plati_do": "2027-03-07T18:00:00Z",
            "vydania": [{**polozka, **zmeny}], **zoznam}


@pytest.mark.parametrize("zmeny", [
    {"format": 2}, {"poradie": "12"}, {"poradie": True}, {"vydania": {}}, {"vydania": [{}]}, {"vydane": "dnes"},
    {"plati_do": None}, {"verzia": "../x"}, {"najstarsia": None}, {"zavaznost": "ina"}, {"kanal": "iny"}, {"podiel": 101},
    {"podiel": "10"}, {"velkost": 10 ** 12}, {"odtlacok_supisu": "x"}, {"zmeny": []}, {"zmeny": "Zmena."},
    {"cesta": "../2027.2.0/"}, {"cesta": "/etc/"}, {"cesta": "https://example.com/"}, {"cesta": "a//"}, {"cesta": "2027.2.0"},
    {"vydania": _data()["vydania"] * 2},
])
def test_chybny_zoznam_sa_nepouzije_ani_s_platnym_podpisom(zmeny, kluce, verejne_kluce, tmp_path):
    with pytest.raises(ChybaVydania):
        _over_zoznam(_podpisany(tmp_path, kluce, _data(**zmeny)), verejne_kluce)


def test_zoznam_stary_neplatny_a_pozmeneny(kluce, verejne_kluce, tmp_path):
    p = _podpisany(tmp_path, kluce, _data(zavaznost="bezpecnostna"))
    assert _over_zoznam(p, verejne_kluce, poradie=12).vydania[0].podiel == 100   # oprava patrí hneď všetkým
    with pytest.raises(vydanie_modul.StaryZoznam, match="starší"):
        _over_zoznam(p, verejne_kluce, poradie=13)
    with pytest.raises(vydanie_modul.StaryZoznam, match="už neplatí"):
        _over_zoznam(p, verejne_kluce, teraz="2027-03-07T18:00:00Z")
    (p / "vydania.json").write_bytes((p / "vydania.json").read_bytes() + b" ")
    with pytest.raises(vydanie_modul.ChybaPodpisu, match="zoznamu"):
        _over_zoznam(p, verejne_kluce)


def test_suhlas_sa_prenesie_do_domacnosti():
    supis = {"verzia": VERZIA, "commit": "a" * 40, "najstarsia": NAJSTARSIA, "zavaznost": "bezna",
             "odtlacok_archivu": "a" * 64, "subory": []}
    assert vydanie_modul._rozbor_supisu(json.dumps(supis).encode())[0]["suhlas"] == []
    for zle in ("kamera", [""], [1], None):
        with pytest.raises(ChybaVydania, match="suhlas"):
            vydanie_modul._rozbor_supisu(json.dumps({**supis, "suhlas": zle}).encode())


def test_supis_obsahuje_odtlacok_a_zaznamy(vydanie):
    with open(vydanie / "SUPIS.json", encoding="utf-8") as f:
        supis = json.load(f)
    assert supis["verzia"] == VERZIA
    assert supis["najstarsia"] == NAJSTARSIA
    assert supis["zavaznost"] == "dolezita"
    assert supis["moduly"] == ["rd"]
    assert len(supis["odtlacok_archivu"]) == 64
    cesty = {z["cesta"] for z in supis["subory"]}
    assert {"VERZIA", "ZMENY.md", "rd/mod.py"} <= cesty


# --- vydanie, ktoré schválila rada domácností ---------------------------------

DOTERAZ, NOVA = "2028.1.0", "2028.2.0"
MODUL = "jadro/moduly/budik/"
STROM = {"VERZIA": DOTERAZ + "\n", "ZMENY.md": "# Zmeny\n", "bin/domov": "kod\n", "rd/vydanie.py": "kod\n",
         MODUL + "modul.json": "{}\n", MODUL + "balicek.yaml.tpl": "a: 1\n", MODUL + "melodia.py": "kod\n"}
NOVY_MODUL = {"jadro/moduly/vetranie/modul.json": "{}\n", "jadro/moduly/vetranie/vety.yaml.tpl": "b: 1\n"}


class OdRady:
    """Domácnosť s nainštalovanou verziou a vydanie, ktoré sa od nej líši o `zmeny` (None súbor odoberie)."""

    def __init__(self, tmp_path, zmeny, zavaznost="bezna", suhlas=(), **rada):
        self.strom, self.p = tmp_path / DOTERAZ, tmp_path / "vydanie"
        self.p.mkdir()
        for cesta, obsah in STROM.items():
            (self.strom / cesta).parent.mkdir(parents=True, exist_ok=True)
            (self.strom / cesta).write_text(obsah, encoding="utf-8")
            (self.strom / cesta).chmod(0o644)
        nove = {c: o.encode() for c, o in {**STROM, "VERZIA": NOVA + "\n", **zmeny}.items() if o is not None}
        _vytvor_archiv(self.p / f"redimo-domov-{NOVA}.tar.gz", [(tarfile.TarInfo(c), o) for c, o in nove.items()])
        supis = {"verzia": NOVA, "commit": "a" * 40, "najstarsia": DOTERAZ, "zavaznost": zavaznost, "suhlas": list(suhlas),
                 "odtlacok_archivu": hashlib.sha256((self.p / f"redimo-domov-{NOVA}.tar.gz").read_bytes()).hexdigest(),
                 "subory": [{"cesta": c, "velkost": len(o), "prava": "644", "sha256": hashlib.sha256(o).hexdigest()}
                            for c, o in nove.items()]}
        (self.p / "SUPIS.json").write_text(json.dumps(supis), encoding="utf-8")
        self.odtlacok = hashlib.sha256((self.p / "SUPIS.json").read_bytes()).hexdigest()
        bezp = zavaznost == "bezpecnostna"
        self.siet, self.doklad = siet.doklad(**{
            "clenov": 3, "ticho": 14 if bezp else 30, "bezpecnostny": bezp, **rada,
            "navrh": {"odtlacok": self.odtlacok, **rada.get("navrh", {})}})
        (self.p / "RADA.json").write_text(json.dumps(self.doklad), encoding="utf-8")

    def over(self, **zmeny):
        return vydanie_modul.over_radou(str(self.p), **{
            "hlavny": siet.HLAVNY, "teraz": DOTERAZ, "strom": str(self.strom), "zapnute_moduly": ["budik", "hudba"],
            "stav_siete": siet.stav(self.siet), "potvrdeny_supis": self.odtlacok, "cas": siet.cas(40).timestamp(), **zmeny})


def _odmietne(veta, volanie, **zmeny):
    with pytest.raises(ChybaVydania, match=veta):
        volanie(**zmeny)


def test_vydanie_rady_s_novym_vypnutym_modulom(tmp_path, verejne_kluce, monkeypatch):
    o = OdRady(tmp_path, {**NOVY_MODUL, "ZMENY.md": "# Zmeny\n- vetranie\n"})
    monkeypatch.setitem(sys.modules, "cryptography", None)                      # v domácnosti stačí openssl
    v = o.over()
    assert v.od_rady and v.verzia == NOVA and "Redimo ho neposúdilo" in vydanie_modul.OZNACENIE_RADY
    assert (Path(vydanie_modul.rozbal(v, str(tmp_path / "koren"))) / "jadro/moduly/vetranie/modul.json").is_file()
    # Bežná cesta ho neprijme: rozhodnutie rady podpis Redima nenahrádza.
    _odmietne("chýba súbor 'SUPIS.sig'", vydanie_modul.over, priecinok=str(o.p), kluce=str(verejne_kluce), teraz=DOTERAZ)


def test_vydanie_s_podpisom_redima_nie_je_od_rady(vydanie, verejne_kluce):
    assert vydanie_modul_over(vydanie, verejne_kluce, "2026.6.0").od_rady is False


def test_vydanie_rady_potrebuje_majitela_siet_aj_pravy_doklad(tmp_path):
    o = OdRady(tmp_path, NOVY_MODUL)
    for potvrdene in (None, True, "", "a" * 64):                                # súhlas platí pre jedno presné vydanie
        _odmietne("musí najprv potvrdiť majiteľ", o.over, potvrdeny_supis=potvrdene)
    _odmietne("nevie, pri ktorej uzávierke", o.over, stav_siete=None)
    _odmietne("nepodpísal jej hlavný kľúč", o.over, hlavny=siet.par("cudzi").jwk["x"])
    _odmietne("neprešlo 24 hodín", o.over, cas=siet.cas(31).timestamp())
    _odmietne("centrála v tom čase žila", o.over,
              stav_siete=siet.stav(o.siet, tep=siet.tep(5, [1, o.siet.retaz[0].id])))
    _odmietne("v profile zapnutý", o.over, zapnute_moduly=["vetranie"])
    _odmietne("chýba strom", o.over, strom=str(tmp_path / "nic"))
    _odmietne("nie je novšie", o.over, teraz="2028.3.0")
    with open(o.p / f"redimo-domov-{NOVA}.tar.gz", "ab") as f:
        f.write(b"x")
    _odmietne("Odtlačok archívu", o.over)
    for zly in ("{}", "[", '{"v": 1, "v": 1}'):
        (o.p / "RADA.json").write_text(zly, encoding="utf-8")
        _odmietne("Rozhodnutie rady sa neoverilo", o.over)
    (o.p / "RADA.json").unlink()
    _odmietne("chýba súbor 'RADA.json'", o.over)


def test_pozmeneny_podpis_v_doklade_neprejde_ani_cez_openssl(tmp_path):
    o = OdRady(tmp_path, NOVY_MODUL)
    d = json.loads(json.dumps(o.doklad))
    d["uzavierky"][1]["podpisy"][0]["sig"] = d["uzavierky"][2]["podpisy"][0]["sig"]
    (o.p / "RADA.json").write_text(json.dumps(d), encoding="utf-8")
    _odmietne("viac než polovica", o.over)


@pytest.mark.parametrize("veta, rada", [
    ("mlčala 29 dní", {"ticho": 29}), ("nestačí", {"za": 1}), ("o inom vydaní", {"navrh": {"odtlacok": "b" * 64}}),
    ("o inom vydaní", {"navrh": {"vec": "riesenie"}})])
def test_vydanie_rady_len_podla_pravidiel(tmp_path, veta, rada):
    _odmietne(veta, OdRady(tmp_path, NOVY_MODUL, **rada).over)


@pytest.mark.parametrize("veta, zmeny", [
    ("aj niečo iné", {**NOVY_MODUL, "bin/domov": "iny kod\n"}), ("aj niečo iné", {**NOVY_MODUL, "bin/novy": "kod\n"}),
    ("aj niečo iné", {**NOVY_MODUL, "jadro/moduly/vetranie/program.py": "kod\n"}),
    ("aj niečo iné", {MODUL + "vety.yaml.tpl": "x\n"}), ("aj niečo iné", {"ZMENY.md": "# Nič nové\n"}),
    ("odoberá súbor", {**NOVY_MODUL, MODUL + "modul.json": None}),
    ("smie meniť len Redimo", {**NOVY_MODUL, "rd/kluce/novy.pub": "kluc\n"})])
def test_nove_riesenie_od_rady_je_len_novy_modul(tmp_path, veta, zmeny):
    _odmietne(veta, OdRady(tmp_path, zmeny).over)


OPRAVA_MODULU, OPRAVA_ZAKLADU = {MODUL + "balicek.yaml.tpl": "a: 2\n"}, {"bin/domov": "opraveny kod\n"}


@pytest.mark.parametrize("veta, zmeny, volby", [
    (None, OPRAVA_MODULU, {}), (None, OPRAVA_ZAKLADU, {"za": 3, "podpisov": 3}),
    ("menej než dve tretiny", OPRAVA_ZAKLADU, {"za": 2, "podpisov": 3}),
    ("menej než dve tretiny", OPRAVA_ZAKLADU, {"za": 3, "podpisov": 2}),
    ("menej než dve tretiny", {MODUL + "melodia.py": "opraveny kod\n"}, {}),
    ("mlčala 13 dní", OPRAVA_MODULU, {"ticho": 13}),
    ("pridáva niečo nové", {**OPRAVA_MODULU, "bin/novy": "kod\n"}, {"za": 3, "podpisov": 3}),
    ("pridáva niečo nové", OPRAVA_MODULU, {"suhlas": ["kamera"]}),
    ("smie meniť len Redimo", {"rd/vydanie.py": "iné pravidlá\n"}, {"za": 3, "podpisov": 3})])
def test_bezpecnostna_oprava_od_rady(tmp_path, veta, zmeny, volby):
    o = OdRady(tmp_path, zmeny, zavaznost="bezpecnostna", **volby)
    if veta:
        _odmietne(veta, o.over)
    else:
        assert o.over().zavaznost == "bezpecnostna"


def test_bezne_vydanie_sa_nevyda_za_opravu(tmp_path):
    """Oprava smie prísť už po 14 dňoch, preto musí sedieť, čo rada odhlasovala, aj čo tvrdí súpis."""
    _odmietne("pridáva niečo nové", OdRady(tmp_path, OPRAVA_MODULU, ticho=30, bezpecnostny=True).over)
