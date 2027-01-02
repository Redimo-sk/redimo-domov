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
from test_siet_vetva import TERAZ as CAS_VETVY
from test_siet_vetva import Skupina

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("vydaj", ROOT / "nastroje" / "vydaj.py")
vydaj = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vydaj)

VERZIA = "2026.12.1"
NAJSTARSIA = "2026.1.0"
ZAKAZANE_SLOVO = "zakazaneslovoq"
POUZIVANY, ZALOZNY, TRETI, SKUSOBNY = "redimo-2026-1.pub", "redimo-2026-2.pub", "redimo-2028-1.pub", "skusobny-1.pub"
PRVE = ["--predosle", "nic"]


def _spusti(prikaz, cwd=None):
    return subprocess.run(prikaz, cwd=cwd, capture_output=True, check=True)


def _git(repo, *argumenty):
    _spusti(["git", "-C", str(repo), "-c", "core.autocrlf=false", "-c", "user.name=test", "-c",
             "user.email=test@example.com", *argumenty])


def _mini_repo(cesta, verzia, zmeny, extra_subor=None, bez=None):
    """Malý dočasný git repozitár s VERZIA, ZMENY.md, licenciou, kľúčmi a jedným súborom."""
    cesta = Path(cesta)
    _spusti(["git", "init", "-q", str(cesta)])
    subory = {"VERZIA": verzia + "\n", "ZMENY.md": zmeny, "rd/mod.py": "# modul\nHODNOTA = 1\n",
              **{meno: "%s\n" % meno for meno in vydaj.LICENCIA},
              **{f"rd/kluce/{meno}": f"{meno}\n" for meno in (POUZIVANY, ZALOZNY)}, **dict([extra_subor] if extra_subor else [])}
    sha = _zapis_do(cesta, {c: o for c, o in subory.items() if c != bez}, "zaklad vydania")
    return cesta, sha


def _zapis_do(repo, subory, sprava):
    for meno, obsah in subory.items():
        (repo / meno).parent.mkdir(parents=True, exist_ok=True)
        if obsah is None:
            (repo / meno).unlink()
        else:
            (repo / meno).write_bytes(obsah if isinstance(obsah, bytes) else obsah.encode())
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", sprava)
    return _spusti(["git", "-C", str(repo), "rev-parse", "HEAD"]).stdout.decode().strip()


@pytest.fixture(scope="session")
def kluce(tmp_path_factory):
    """Dočasné páry Ed25519 kľúčov vytvorené cez openssl: meno verejného kľúča -> (súkromný, verejný)."""
    cesta, pary = tmp_path_factory.mktemp("kluce"), {}
    for meno in (POUZIVANY, ZALOZNY, TRETI, SKUSOBNY):
        sukromny, verejny = cesta / f"{meno}.pem", cesta / meno
        _spusti(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(sukromny)])
        _spusti(["openssl", "pkey", "-in", str(sukromny), "-pubout", "-out", str(verejny)])
        pary[meno] = (sukromny, verejny)
    return {"dir": cesta, "sukromny": pary[POUZIVANY][0], "verejny": pary[POUZIVANY][1], "pary": pary}


@pytest.fixture(scope="session")
def verejne_kluce(kluce, tmp_path_factory):
    """Priečinok s verejnými kľúčmi tak, ako ho číta rd/vydanie.over."""
    cesta = tmp_path_factory.mktemp("kluce-over")
    for meno in (POUZIVANY, ZALOZNY):
        shutil.copy(kluce["pary"][meno][1], cesta / meno)
    return cesta


@pytest.fixture(scope="session")
def repo(tmp_path_factory, kluce):
    cesta, _ = _mini_repo(
        tmp_path_factory.mktemp("repo"), VERZIA,
        "## %s\nModuly: rd\nSúhlas: žiadny\n- Prvá zmena pre ľudí.\n" % VERZIA)
    sha = _zapis_do(cesta, {f"rd/kluce/{m}": kluce["pary"][m][1].read_bytes() for m in (POUZIVANY, ZALOZNY)}, "skutočné kľúče")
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
                      "--najstarsia", NAJSTARSIA, "--zavaznost", "dolezita", *PRVE])
    assert kod == 0 and _podpis_vydania(vystup, kluce["sukromny"]) == 0
    return vystup


def _podpis_vydania(vystup, sukromny, co="vydanie"):
    fd = os.open(sukromny, os.O_RDONLY)
    try:
        return vydaj.main(["podpis", "--co", co, "--vystup", str(vystup), "--kluc-fd", str(fd)])
    finally:
        os.close(fd)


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


def test_stary_kluc_schovany_vo_vydani_sa_za_zachovany_neberie(monkeypatch, tmp_path):
    """Kto má jeden kľúč, by inak vydal verziu, po ktorej dom verí už len jeho novému kľúču."""
    monkeypatch.setattr(vydanie_modul, "skusobny_pocitac", lambda: False)
    assert vydanie_modul._je_kluc("rd/kluce/redimo-2027-1.pub")
    for cesta in ("rd/kluce/stary", "rd/kluce/skusobny-stary.pub", "rd/kluce/pod/stary.pub", "rd/kluce/.stary.pub",
                  "rd/kluce/stary.pub.txt", "docs/rd/kluce/stary.pub"):
        assert not vydanie_modul._je_kluc(cesta), cesta
    # To isté pravidlo ako načítanie kľúčov po zapnutí.
    for meno in ("redimo-2027-1.pub", "stary", "skusobny-stary.pub", ".stary.pub"):
        (tmp_path / meno).write_text("x")
    nacitane = {os.path.basename(c) for c in vydanie_modul.platne_kluce(str(tmp_path))}
    assert nacitane == {m.name for m in tmp_path.iterdir() if vydanie_modul._je_kluc(f"rd/kluce/{m.name}")}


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
                      "--zakazane", str(zakazane), *PRVE])
    assert kod == 1
    assert not vystup.exists() or not any(vystup.iterdir())


def test_chybajuci_nadpis_verzie_v_zmeny(tmp_path):
    repo, sha = _mini_repo(tmp_path / "repo", VERZIA, "# Zmeny\n- bez nadpisu verzie\n")
    zakazane = tmp_path / "zakazane.txt"
    zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")
    kod = vydaj.main(["zostav", "--repo", str(repo), "--ref", sha, "--vystup",
                      str(tmp_path / "vystup"), "--zakazane", str(zakazane), *PRVE])
    assert kod == 1


def test_nalez_v_historii_zastavi_zostav(tmp_path):
    repo, sha = _mini_repo(tmp_path / "repo", VERZIA,
                           "## %s\nSúhlas: žiadny\n- zmena\n" % VERZIA,
                           extra_subor=("poznam.txt", "toto obsahuje %s vo vete\n" % ZAKAZANE_SLOVO))
    zakazane = tmp_path / "zakazane.txt"
    zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")
    kod = vydaj.main(["zostav", "--repo", str(repo), "--ref", sha, "--vystup",
                      str(tmp_path / "vystup"), "--zakazane", str(zakazane), *PRVE])
    assert kod == 1


def test_dve_zostavy_toho_isteho_commitu_su_bajt_po_bajte_rovnake(repo, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for ciel in (a, b):
        kod = vydaj.main(["zostav", "--repo", str(repo["cesta"]), "--ref", repo["sha"],
                          "--vystup", str(ciel), "--zakazane", str(repo["zakazane"]),
                          "--najstarsia", NAJSTARSIA, *PRVE])
        assert kod == 0
    assert (_archiv(a).read_bytes() == _archiv(b).read_bytes())
    assert (a / "SUPIS.json").read_bytes() == (b / "SUPIS.json").read_bytes()
    assert (a / "hlavna.bundle").read_bytes() == (b / "hlavna.bundle").read_bytes()


def test_zapis_druhykrat_do_vydania_odmietnuty(repo, kluce, podpis_kluce, tmp_path):
    vystup = tmp_path / "vydanie"
    zak = ["--zakazane", str(repo["zakazane"]), *PRVE]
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
                       "--vystup", str(vystup), "--zakazane", str(repo["zakazane"]), *PRVE]) == 0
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


def test_vydanie_je_na_disku_skor_nez_dostane_svoje_meno(vydanie, verejne_kluce, tmp_path, monkeypatch):
    """Po páde stroja ostali zo stromu rozbaleného minútu predtým len prázdne súbory. Značka by ich vydávala za overené."""
    v, koren, videne = vydanie_modul_over(vydanie, verejne_kluce, "2026.6.0"), tmp_path / "koren", []

    def sync():
        (docasny,) = koren.glob(".rozbal-*")
        videne.append(((docasny / "VERZIA").read_text().strip(), [p.name for p in koren.iterdir() if p != docasny]))
    monkeypatch.setattr(vydanie_modul.os, "sync", sync, raising=False)
    vydanie_modul.rozbal(v, str(koren))
    assert videne == [(VERZIA, [])] and (koren / f".overene-{VERZIA}").is_file()
    (tmp_path / "vetva").mkdir()
    o, videne[:] = OdVetvy(tmp_path / "vetva", ZMENA), []
    monkeypatch.setattr(vydanie_modul.os, "sync", lambda: videne.append((tmp_path / "v").exists()), raising=False)
    vydanie_modul.rozbal_vetvu(o.over(), str(tmp_path / "v"), o.odtlacok)
    assert videne == [False] and (tmp_path / "v").is_dir()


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
                       "--zakazane", str(repo["zakazane"]), *PRVE]) == 0
    assert (tmp_path / "vystup" / ("redimo-domov-%s.tar.gz" % VERZIA)).is_file()
    assert not (repo["cesta"] / "vystup").exists()


# --- súhlas a zoznam vydaní ---------------------------------------------------

OTAZKA = "Smie si dom raz za hodinu pýtať počasie z internetu?"


@pytest.mark.parametrize("riadok,zavaznost,suhlas", [
    ("Súhlas: žiadny", "bezpecnostna", []),
    ("Súhlas: Žiadny.", "bezna", []),
    ("Súhlas: pocasie: %s; kamery: Chcete zapnúť kamery?" % OTAZKA, "bezna",
     ["pocasie: " + OTAZKA, "kamery: Chcete zapnúť kamery?"]),
    ("Súhlas: pocasie: " + OTAZKA, "bezpecnostna", None),
    ("Súhlas: rozpoznavanie: Smie dom rozpoznávať tváre?", "bezna", None),       # v kóde to nič nedrží vypnuté
    ("- bez riadku", "bezna", None), ("Súhlas:", "bezna", None), ("Súhlas: ;", "bezna", None),
    ("Súhlas: žiadne nové", "bezna", None), ("Súhlas: žiadny\nSúhlas: kamera", "bezna", None),
    ("Súhlas: pocasie: počasie z nového zdroja", "bezna", None),                  # na to sa nedá odpovedať áno alebo nie
    ("Súhlas: žiadny\n- zmena\n\n## 2026.11.5\nSúhlas: kamera", "bezna", None),    # domácnosť číta aj staršie verzie
])
def test_bez_jasneho_suhlasu_sa_vydanie_nezostavi(tmp_path, riadok, zavaznost, suhlas):
    repo, _ = _mini_repo(tmp_path / "repo", VERZIA, "## %s\n%s\n- zmena\n\n## 2026.11.1\nSúhlas: žiadny\n"
                         % (VERZIA, riadok))
    sha = _zapis_do(repo, {"jadro/moduly/kamery/modul.json": "{}\n",
                           "jadro/moduly/dohlad/balicek.yaml.tpl": '[% if suhlas("pocasie") %]a: 1[% endif %]\n'}, "vypínače")
    zakazane, vystup = tmp_path / "zakazane.txt", tmp_path / "vystup"
    zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")
    kod = vydaj.main(["zostav", "--repo", str(repo), "--ref", sha, "--vystup", str(vystup), "--zakazane", str(zakazane),
                      "--zavaznost", zavaznost, "--najstarsia", NAJSTARSIA, *PRVE])
    assert kod == (1 if suhlas is None else 0)
    if suhlas is None:
        assert not vystup.exists()
    else:
        assert json.loads((vystup / "SUPIS.json").read_text(encoding="utf-8"))["suhlas"] == suhlas


def test_supis_nesie_povod_z_vydavaneho_stromu(tmp_path):
    """Pôvod a kontakt na vývojára idú do súpisu tak, ako sú v jadro/povod.json vydávaného commitu. Údaje sú vymyslené."""
    povod = {"nazov": "Redimo Domov", "vyvojar": "Vymyslený vývojár", "web": "https://example.org"}
    repo, sha = _mini_repo(tmp_path / "repo", VERZIA, "## %s\nModuly: rd\nSúhlas: žiadny\n- Zmena pre ľudí.\n" % VERZIA,
                           extra_subor=("jadro/povod.json", json.dumps(povod, ensure_ascii=False) + "\n"))
    zakazane = tmp_path / "zakazane.txt"
    zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")

    def zostav(ref, vystup):
        return vydaj.main(["zostav", "--repo", str(repo), "--ref", ref, "--vystup", str(vystup), "--zakazane", str(zakazane),
                           "--zavaznost", "bezna", "--najstarsia", NAJSTARSIA, *PRVE])
    assert zostav(sha, tmp_path / "v1") == 0
    assert json.loads((tmp_path / "v1" / "SUPIS.json").read_text(encoding="utf-8"))["povod"] == povod
    zly = _zapis_do(repo, {"jadro/povod.json": "[]\n"}, "pokazeny povod")
    assert zostav(zly, tmp_path / "v2") == 1 and not (tmp_path / "v2" / "SUPIS.json").exists()


CAS = "2027-02-05T18:00:00Z"


def _zoznam(vystup, *volby, predosly="nic", vydane=CAS):
    return vydaj.main(["zoznam", "--predosly", str(predosly), "--vystup", str(vystup), "--vydane", vydane, *map(str, volby)])


def _podpis_zoznamu(vystup, kluce):
    return _podpis_vydania(vystup, kluce["sukromny"], "zoznam")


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
    assert {"VERZIA", "ZMENY.md", "rd/mod.py", *vydaj.LICENCIA} <= cesty


# --- hlavná vetva, kľúče a licencia vo vydaní ----------------------------------

class Redimo:
    """Vydavateľ s vlastným repozitárom. Kľúče v strome vydania a vedľa nástroja sa dajú meniť zvlášť."""

    def __init__(self, tmp, kluce, monkeypatch):
        self.tmp, self.pary = tmp, kluce["pary"]
        self.repo, _ = _mini_repo(tmp / "repo", "0.1.0-vyvoj", "# Zmeny\n")
        self.zakazane = tmp / "zakazane.txt"
        self.zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")
        monkeypatch.setattr(vydaj, "KLUCE_CESTA", str(tmp / "vedla"))
        self.kluce(POUZIVANY, ZALOZNY)

    def kluce(self, *mena):
        self.v_strome = {f"rd/kluce/{m}": self.pary[m][1].read_bytes() for m in mena}
        self.vedla(*mena)

    def vedla(self, *mena):
        shutil.rmtree(self.tmp / "vedla", ignore_errors=True)
        (self.tmp / "vedla").mkdir()
        for m in mena:
            shutil.copy(self.pary[m][1], self.tmp / "vedla" / m)

    def zostav(self, verzia, predosle, *volby):
        su = {c.relative_to(self.repo).as_posix() for c in (self.repo / "rd/kluce").glob("*.pub")}
        _zapis_do(self.repo, {"rd/mod.py": f"# {verzia}\n", **{c: None for c in su - set(self.v_strome)}}, "vývoj: rozrobená vec")
        _zapis_do(self.repo, {"VERZIA": verzia + "\n", "ZMENY.md": f"## {verzia}\nSúhlas: žiadny\n- Zmena {verzia}.\n",
                              **self.v_strome}, "vývoj: príprava vydania")
        ciel = self.tmp / f"{verzia}-{len(list(self.tmp.iterdir()))}"
        kod = vydaj.main(["zostav", "--repo", str(self.repo), "--ref", "HEAD", "--vystup", str(ciel),
                          "--zakazane", str(self.zakazane), "--predosle", str(predosle), *volby])
        assert kod == 0 or not list(ciel.glob("*"))                              # po chybe neostane nič rozrobené
        return ciel if kod == 0 else None

    def podpis(self, ciel, kluc=POUZIVANY, co="vydanie"):
        return _podpis_vydania(ciel, self.pary[kluc][0], co) == 0

    def vydaj(self, verzia, predosle, *volby, kluc=POUZIVANY):
        ciel = self.zostav(verzia, predosle, *volby)
        assert self.podpis(ciel, kluc)
        return ciel

    def zoznam(self, *vydania, predosly="nic"):
        ciel = self.tmp / f"zoznam-{len(list(self.tmp.iterdir()))}"
        return ciel / "vydania.json" if _zoznam(ciel, *(["--vydanie", *vydania, "--podiel", 100, "--kanal", "stabilne"] if vydania
                                                         else []), predosly=predosly) == 0 else None

    def doma(self, *mena):
        """Kľúče domácnosti, ktorá má vydanie s týmito kľúčmi."""
        ciel = self.tmp / f"doma-{len(list(self.tmp.iterdir()))}"
        ciel.mkdir()
        for m in mena:
            shutil.copy(self.pary[m][1], ciel / m)
        return ciel


@pytest.fixture
def redimo(tmp_path, kluce, monkeypatch):
    return Redimo(tmp_path, kluce, monkeypatch)


def _supis(p):
    return json.loads((p / "SUPIS.json").read_text(encoding="utf-8"))


def test_hlavna_vetva_ma_jeden_zapis_na_vydanie_a_ziadny_vyvoj(redimo, tmp_path):
    prve = redimo.vydaj("2027.1.0", "nic")
    druhe = redimo.vydaj("2027.2.0", prve)
    sklad = tmp_path / "sklad"
    _spusti(["git", "clone", "-q", "--bare", str(druhe / "hlavna.bundle"), str(sklad)])

    def git(*a):
        return _spusti(["git", "-C", str(sklad), *a]).stdout.decode()
    zapisy = [_supis(p)["hlavna_vetva"]["zapis"] for p in (druhe, prve)]
    assert git("rev-list", "main").split() == zapisy and git("for-each-ref", "--format=%(refname)").split() == ["refs/heads/main"]
    assert git("log", "--format=%an <%ae> %s %b", "main").count("Redimo Domov <noreply@redimo.sk> Redimo Domov 2027.") == 2
    assert "vývoj" not in git("log", "--format=%B", "main")
    subory = git("ls-tree", "-r", "--name-only", "-z", "main").split("\0")[:-1]
    assert sorted(subory) == sorted(z["cesta"] for z in _supis(druhe)["subory"]) and git("show", "main:VERZIA") == "2027.2.0\n"
    v = vydanie_modul_over(druhe, redimo.doma(POUZIVANY, ZALOZNY), "2027.1.0")
    assert v.zapis == zapisy[0]
    # Zostavené na staršom vydaní, než je posledné zverejnené: domácnosti by dostali dve rôzne hlavné vetvy.
    z = redimo.zoznam(prve, druhe)
    assert redimo.zoznam(redimo.vydaj("2027.3.0", prve), predosly=z) is None
    tretie = redimo.vydaj("2027.3.0", druhe)
    assert [x["verzia"] for x in json.loads(redimo.zoznam(tretie, predosly=z).read_text())["vydania"]] == [
        "2027.1.0", "2027.2.0", "2027.3.0"]


def test_strom_zapisu_iny_nez_archiv_sa_nevyda_ani_neprijme(redimo, kluce):
    prve, druhe = redimo.vydaj("2027.1.0", "nic"), redimo.zostav("2027.2.0", "nic")
    shutil.copy(prve / "hlavna.bundle", druhe / "hlavna.bundle")
    supis = {**_supis(druhe), "hlavna_vetva": _supis(prve)["hlavna_vetva"]}
    (druhe / "SUPIS.json").write_text(json.dumps(supis), encoding="utf-8")
    assert not redimo.podpis(druhe) and not (druhe / "SUPIS.sig").exists()
    _spusti(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(kluce["sukromny"]), "-in", str(druhe / "SUPIS.json"),
             "-out", str(druhe / "SUPIS.sig")])
    assert redimo.zoznam(druhe) is None
    _odmietne("nemá presne tie súbory", vydanie_modul_over, priecinok=druhe, kluce=redimo.doma(POUZIVANY, ZALOZNY),
              teraz="2027.1.0")


@pytest.mark.parametrize("veta, pokaz", [
    ("chýba súbor 'hlavna.bundle'", lambda p, s: (p / "hlavna.bundle").unlink()),
    ("hlavna.bundle nesedí", lambda p, s: (p / "hlavna.bundle").write_bytes((p / "hlavna.bundle").read_bytes() + b"x")),
    ("chýba hlavná vetva", lambda p, s: s.pop("hlavna_vetva")),
    ("nie je vetva main", lambda p, s: s["hlavna_vetva"].update(zapis="a" * 40)),
    ("nie je vetva main", lambda p, s: s["hlavna_vetva"].update(objekt=s["hlavna_vetva"]["objekt"] + "x"))])
def test_pozmenena_hlavna_vetva_neprejde(kopia, verejne_kluce, kluce, veta, pokaz):
    supis = _supis(kopia)
    pokaz(kopia, supis)
    (kopia / "SUPIS.json").write_text(json.dumps(supis), encoding="utf-8")
    _spusti(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(kluce["sukromny"]), "-in", str(kopia / "SUPIS.json"),
             "-out", str(kopia / "SUPIS.sig")])
    _odmietne(veta, vydanie_modul_over, priecinok=kopia, kluce=verejne_kluce, teraz="2026.6.0")


def test_novy_kluc_prinesie_vydanie_podpisane_starym(redimo, capsys):
    prve = redimo.vydaj("2027.1.0", "nic")
    redimo.kluce(TRETI)
    assert redimo.zostav("2027.2.0", prve) is None                              # jeden kľúč nestačí
    redimo.kluce(TRETI, SKUSOBNY)
    assert redimo.zostav("2027.2.0", prve) is None                              # skúšobný sa neráta
    redimo.kluce(ZALOZNY, TRETI)
    druhe = redimo.zostav("2027.2.0", prve)
    assert not redimo.podpis(druhe, TRETI) and "ešte nepoznajú" in capsys.readouterr().err
    assert redimo.podpis(druhe, ZALOZNY)
    stara = redimo.doma(POUZIVANY, ZALOZNY)
    assert vydanie_modul_over(druhe, stara, "2027.1.0").verzia == "2027.2.0"
    tretie = redimo.vydaj("2027.3.0", druhe, kluc=TRETI)
    _odmietne("neoveril žiadnym", vydanie_modul_over, priecinok=tretie, kluce=stara, teraz="2027.1.0")       # musí cez druhé
    assert vydanie_modul_over(tretie, redimo.doma(ZALOZNY, TRETI), "2027.2.0").verzia == "2027.3.0"
    z = redimo.zoznam(druhe, tretie)
    assert redimo.podpis(z.parent, TRETI, "zoznam") and "POZOR" not in capsys.readouterr().out
    # Vydanie, po ktorom by domácnosť nemala čím overiť ďalšie, neprijme ani s platným podpisom.
    redimo.vedla(POUZIVANY, ZALOZNY)
    iba_stary = redimo.vydaj("2027.2.1", prve)
    _odmietne("žiadny z kľúčov", vydanie_modul_over, priecinok=iba_stary, kluce=redimo.doma(POUZIVANY), teraz="2027.1.0")


def test_skusobny_kluc_ostra_domacnost_nepozna(redimo, tmp_path, monkeypatch, capsys):
    redimo.kluce(POUZIVANY, ZALOZNY, SKUSOBNY)
    ostre = redimo.zostav("2027.1.0", "nic")
    assert "rd/kluce/" + SKUSOBNY not in {z["cesta"] for z in _supis(ostre)["subory"]}
    assert not redimo.podpis(ostre, SKUSOBNY) and "sa sem nehodí" in capsys.readouterr().err
    skusobne = redimo.zostav("2027.2.0", "nic", "--skusobne")
    assert not redimo.podpis(skusobne) and redimo.podpis(skusobne, SKUSOBNY) and redimo.podpis(ostre)
    assert redimo.zostav("2027.3.0", ostre, "--skusobne") is None and redimo.zoznam(ostre, skusobne) is None
    z = redimo.zoznam(skusobne)
    assert not redimo.podpis(z.parent, co="zoznam") and redimo.podpis(z.parent, SKUSOBNY, "zoznam")
    doma = redimo.doma(POUZIVANY, ZALOZNY, SKUSOBNY)
    znacka = tmp_path / "znacka"
    monkeypatch.setattr(vydanie_modul, "SKUSOBNY_POCITAC", str(znacka))
    for text in (None, "nie\n"):
        if text:
            znacka.write_text(text)
        _odmietne("neoveril žiadnym", vydanie_modul_over, priecinok=skusobne, kluce=doma, teraz="2027.1.0")
    znacka.write_text("ano\n")
    assert vydanie_modul_over(skusobne, doma, "2027.1.0").verzia == "2027.2.0"


@pytest.mark.parametrize("subor", vydaj.LICENCIA)
def test_bez_licencie_a_autora_sa_vydanie_nezostavi(tmp_path, subor, capsys):
    repo, sha = _mini_repo(tmp_path / "repo", VERZIA, "## %s\nSúhlas: žiadny\n- zmena\n" % VERZIA, bez=subor)
    zakazane = tmp_path / "zakazane.txt"
    zakazane.write_text("slovo:%s\n" % ZAKAZANE_SLOVO, encoding="utf-8")
    assert vydaj.main(["zostav", "--repo", str(repo), "--ref", sha, "--vystup", str(tmp_path / "v"), "--zakazane", str(zakazane),
                       *PRVE]) == 1
    assert subor in capsys.readouterr().err and not (tmp_path / "v").exists()


def test_oprava_neprinesie_funkcie_tomu_kto_ich_nechce(redimo, capsys):
    prve = redimo.vydaj("2027.1.0", "nic")
    druhe = redimo.vydaj("2027.2.0", prve)
    z = redimo.zoznam(prve, druhe)
    assert redimo.zostav("2027.2.1", druhe, "--zavaznost", "bezpecnostna") is None          # nepovedala, čo opravuje
    siroka = redimo.vydaj("2027.2.1", druhe, "--zavaznost", "bezpecnostna", "--najstarsia", "2027.1.0")
    assert redimo.zoznam(siroka, predosly=z) is None and "priniesla aj funkcie z 2027.2.0" in capsys.readouterr().err
    oprava = redimo.vydaj("2027.2.1", druhe, "--zavaznost", "bezpecnostna", "--najstarsia", "2027.2.0")
    assert redimo.zoznam(oprava, predosly=z) and "na verziách 2027.1.0 túto opravu nedostane" in capsys.readouterr().out
    stary_rad = redimo.vydaj("2027.1.1", oprava, "--zavaznost", "bezpecnostna", "--najstarsia", "2027.1.0")
    assert redimo.zoznam(oprava, stary_rad, predosly=z) and "POZOR" not in capsys.readouterr().out


# --- vydanie, ktoré schválila rada domácností ---------------------------------

DOTERAZ, NOVA = "2028.1.0", "2028.2.0"
MODUL = "jadro/moduly/budik/"
STROM = {"VERZIA": DOTERAZ + "\n", "ZMENY.md": "# Zmeny\n", "bin/domov": "kod\n", "rd/vydanie.py": "kod\n",
         MODUL + "modul.json": "{}\n", MODUL + "balicek.yaml.tpl": "a: 1\n", MODUL + "melodia.py": "kod\n",
         "jadro/moduly/dohlad/balicek.yaml.tpl": "a: 1\n"}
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
        archiv = self.p / f"redimo-domov-{NOVA}.tar.gz"
        _vytvor_archiv(archiv, [(tarfile.TarInfo(c), o) for c, o in nove.items()])
        supis = {"verzia": NOVA, "commit": "a" * 40, "najstarsia": DOTERAZ, "zavaznost": zavaznost, "suhlas": list(suhlas),
                 "hlavna_vetva": vydaj._hlavna_vetva(str(self.p), str(archiv), "Vydanie rady\n", 1, None, None),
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
    ("menej než dve tretiny", {"jadro/moduly/dohlad/balicek.yaml.tpl": "a: 2\n"}, {}),        # stráži dym, plyn a vodu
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


# --- vydanie vetvy skupiny ------------------------------------------------------

ROZHOVOR = "jadro/kardea/data/zadanie_rozhovor.txt.tpl"
ZMENA = {MODUL + "balicek.yaml.tpl": "a: 2\n"}
JEDNOTKA, ZAMOK_KNIZNIC = "instalacia/mozog/systemd/kardea-kanal.service", "instalacia/mozog/litellm.lock"
STROM_VETVY = {**STROM, JEDNOTKA: "User=kardea\n", ZAMOK_KNIZNIC: "balik==1\n", ROZHOVOR: "Si Kardea.\n",
               "rd/kroky/k09_moduly.py": "kod\n", "rd/stroj.py": "kod\n", MODUL + "vety.yaml.tpl": "b: 1\n"}


class OdVetvy:
    """Domácnosť s hlavnou verziou a vydanie vetvy, ktoré sa od nej líši o `zmeny` (None súbor vynechá)."""

    def __init__(self, tmp_path, zmeny, prava=None, clen=None, verzia="2027.1.1", hlavna=DOTERAZ, supis=None, **vydaj):
        self.strom, self.p, self.tmp = tmp_path / DOTERAZ, tmp_path / "vydanie", tmp_path
        self.p.mkdir()
        for cesta, obsah in STROM_VETVY.items():
            (self.strom / cesta).parent.mkdir(parents=True, exist_ok=True)
            (self.strom / cesta).write_bytes(obsah.encode())
            (self.strom / cesta).chmod(0o755 if cesta == "bin/domov" and os.name == "posix" else 0o644)
        nove = {c: o.encode() for c, o in {**STROM_VETVY, "VERZIA": verzia + "\n", **zmeny}.items() if o is not None}
        rezim = {"bin/domov": 0o755 if os.name == "posix" else 0o644, **(prava or {})}
        cleny = []
        for c, o in nove.items():
            info = tarfile.TarInfo(c)
            info.mode = rezim.get(c, 0o644)
            cleny.append((info, o))
        _vytvor_archiv(self.archiv(verzia), [*cleny, *([clen] if clen else [])])
        self.skupina = Skupina()
        self.supis = {"vetva": self.skupina.id, "hlavna": hlavna, "verzia": verzia, "commit": "a" * 40, "najstarsia": DOTERAZ,
                      "zavaznost": "bezna", "odtlacok_archivu": hashlib.sha256(self.archiv(verzia).read_bytes()).hexdigest(),
                      "subory": [{"cesta": c, "velkost": len(o), "prava": "%o" % rezim.get(c, 0o644),
                                  "sha256": hashlib.sha256(o).hexdigest()} for c, o in nove.items()], **(supis or {})}
        (self.p / "SUPIS.json").write_text(json.dumps(self.supis), encoding="utf-8")
        self.odtlacok = hashlib.sha256((self.p / "SUPIS.json").read_bytes()).hexdigest()
        self.skupina.vydaj(verzia="2027.1.1", odtlacok=self.odtlacok, **vydaj)

    def archiv(self, verzia="2027.1.1"):
        return self.p / f"redimo-domov-{verzia}.tar.gz"

    def over(self, **zmeny):
        d = self.skupina.doklad()
        return vydanie_modul.over_vetvu(str(self.p), **{
            "hlavny": siet.HLAVNY, "teraz": DOTERAZ, "strom": str(self.strom), "doklad": d["doklad"], "stav_siete": d["stav"],
            "cas": CAS_VETVY.timestamp(), **zmeny})


def test_vetva_prinesie_len_svoje_subory_a_az_po_potvrdeni_majitelom(tmp_path, monkeypatch):
    o = OdVetvy(tmp_path, {**ZMENA, MODUL + "vety.yaml.tpl": None, ROZHOVOR: "Si Kardea a šepkáš.\n", "ZMENY.md": "# Tichšie\n"})
    d = o.skupina.doklad()
    monkeypatch.setitem(sys.modules, "cryptography", None)                      # v domácnosti stačí openssl
    v = o.over(doklad=d["doklad"], stav_siete=d["stav"])
    assert (v.vetva.nazov, v.vydanie.verzia, v.moduly) == ("Tichý dom", "2027.1.1", ("budik",))
    assert v.vynechane == (MODUL + "vety.yaml.tpl",)
    assert v.zmenene == (ROZHOVOR, MODUL + "balicek.yaml.tpl") and "Neoverené" in vydanie_modul.OZNACENIE_VETVY
    ciel = tmp_path / "vetvy" / "x"
    for potvrdene in (None, True, "a" * 64):
        _odmietne("len majiteľ", vydanie_modul.rozbal_vetvu, v=v, ciel=str(ciel), potvrdeny_supis=potvrdene)
    assert not ciel.exists()
    vydanie_modul.rozbal_vetvu(v, str(ciel), o.odtlacok)
    # Modul je celý, ale bez programu; zo základu neprišlo nič, ani to, čo je rovnaké.
    assert {c.relative_to(ciel).as_posix(): c.read_text(encoding="utf-8") for c in ciel.rglob("*") if c.is_file()} == {
        MODUL + "modul.json": "{}\n", MODUL + "balicek.yaml.tpl": "a: 2\n", ROZHOVOR: "Si Kardea a šepkáš.\n"}
    assert not [c for c in ciel.parent.iterdir() if c.name.startswith(".")]


@pytest.mark.parametrize("veta, zmeny, volby", [
    # priamo
    ("mení súbor 'rd/vydanie.py'", {"rd/vydanie.py": "iné pravidlá\n"}, {}), ("chýba súbor 'bin/domov'", {"bin/domov": None}, {}),
    ("mení súbor 'jadro/moduly/dohlad", {"jadro/moduly/dohlad/balicek.yaml.tpl": "a: 2\n"}, {}),
    # okľukou: súbor s menom modulu základu, pribudnutý krok, skompilovaný modul, program v module, knižnica, jednotka služby
    ("pridáva súbor 'rd/stroj/__init__.py'", {"rd/stroj/__init__.py": "kod\n"}, {}),
    ("pridáva súbor 'json.py'", {"json.py": "kod\n"}, {}),
    ("pridáva súbor 'rd/kroky/k99_vlastny.py'", {"rd/kroky/k99_vlastny.py": "kod\n"}, {}),
    ("pridáva súbor 'rd/__pycache__", {"rd/__pycache__/stroj.cpython-313.pyc": "kod\n"}, {}),
    ("mení súbor 'jadro/moduly/budik/melodia.py'", {MODUL + "melodia.py": "iny kod\n"}, {}),
    ("pridáva súbor 'jadro/moduly/budik/vlastny.py'", {MODUL + "vlastny.py": "kod\n"}, {}),
    ("mení súbor 'instalacia/mozog/litellm.lock'", {ZAMOK_KNIZNIC: "podvrh==1\n"}, {}),
    ("mení súbor 'instalacia/mozog/systemd", {JEDNOTKA: "User=root\n"}, {}),
    ("pridáva súbor 'instalacia/mozog/systemd/nova.service'", {"instalacia/mozog/systemd/nova.service": "User=root\n"}, {}),
    ("pridáva súbor 'jadro/siet/zapis.py'", {"jadro/siet/zapis.py": "kod\n"}, {}),
    ("pridáva súbor 'jadro/kardea/data/trezor", {"jadro/kardea/data/trezor/sablony/x.env.tpl": "X=@vault:Y\n"}, {}),
    # práva
    ("mení práva súboru 'rd/stroj.py'", ZMENA, {"prava": {"rd/stroj.py": 0o4755}}),
    ("mení práva súboru 'rd/stroj.py'", ZMENA, {"prava": {"rd/stroj.py": 0o666}}),
    ("mení práva súboru 'jadro/moduly/budik/balicek", ZMENA, {"prava": {MODUL + "balicek.yaml.tpl": 0o755}}),
    # čo o sebe tvrdí
    ("vychádza z hlavnej verzie 2028.2.0", ZMENA, {"hlavna": NOVA}), ("nelíši ničím", {}, {}),
    ("nepatrí tomuto vydaniu", ZMENA, {"supis": {"vetva": "b" * 64}}), ("nepatrí tomuto vydaniu", ZMENA, {"verzia": "2027.1.9"}),
    ("nemá správny tvar", ZMENA, {"supis": {"subory": [{"cesta": [], "velkost": 1, "prava": "644", "sha256": "a" * 64}]}}),
    ("priveľké", ZMENA, {"supis": {"subory": [{"cesta": "x", "velkost": 10 ** 12, "prava": "644", "sha256": "a" * 64}]}})])
def test_vetva_nezmeni_pevny_zaklad_priamo_ani_oklukou(tmp_path, veta, zmeny, volby):
    _odmietne(veta, OdVetvy(tmp_path, zmeny, **volby).over)


@pytest.mark.parametrize("druh, ciel", [(tarfile.SYMTYPE, "../../../etc"), (tarfile.LNKTYPE, "VERZIA"), (tarfile.CHRTYPE, "")])
def test_odkaz_v_archive_vetvy_sa_nerozbali(tmp_path, druh, ciel):
    info = tarfile.TarInfo(MODUL + "von.tpl")
    info.type, info.linkname = druh, ciel
    o = OdVetvy(tmp_path, ZMENA, clen=(info, None))
    _odmietne("zakázaný člen", vydanie_modul.rozbal_vetvu, v=o.over(), ciel=str(tmp_path / "v"), potvrdeny_supis=o.odtlacok)
    assert not (tmp_path / "v").exists()


def test_bomba_v_archive_vetvy_nezaplni_pamat_ani_disk(tmp_path, monkeypatch):
    o = OdVetvy(tmp_path, ZMENA, clen=(tarfile.TarInfo("bomba"), bytes(9 * 1024 ** 2)))
    monkeypatch.setattr(vydanie_modul, "MAX_VETVA", 1024 ** 2)
    assert o.archiv().stat().st_size < 20000                                    # deväť megabajtov núl sa zbalí do pár kB
    _odmietne("po rozbalení priveľký", vydanie_modul.rozbal_vetvu, v=o.over(), ciel=str(tmp_path / "v"),
              potvrdeny_supis=o.odtlacok)


def test_kluc_vetvy_nepodpise_hlavnu_verziu_ani_naopak(tmp_path, kluce, verejne_kluce):
    o = OdVetvy(tmp_path, ZMENA)
    supis, sig = o.p / "SUPIS.json", o.p / "SUPIS.sig"
    der = tmp_path / "vetva.der"
    der.write_bytes(bytes.fromhex("302e020100300506032b657004220420") + siet.par("vetva").privatny.private_bytes_raw())
    _spusti(["openssl", "pkeyutl", "-sign", "-rawin", "-keyform", "DER", "-inkey", str(der), "-in", str(supis), "-out", str(sig)])
    _odmietne("neoveril žiadnym", vydanie_modul.over, priecinok=str(o.p), kluce=str(verejne_kluce), teraz=DOTERAZ)
    # Ani podpis Redima z vydania vetvy neurobí hlavnú verziu a hlavné vydanie sa nedá vydať za vetvu.
    _spusti(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(kluce["sukromny"]), "-in", str(supis), "-out", str(sig)])
    _odmietne("vydanie vetvy, nie hlavnej", vydanie_modul.over, priecinok=str(o.p), kluce=str(verejne_kluce), teraz=DOTERAZ)
    (tmp_path / "ine").mkdir()
    hlavne = OdVetvy(tmp_path / "ine", ZMENA, supis={"vetva": None})
    _odmietne("nepatrí tomuto vydaniu", hlavne.over)


def test_nastroj_zostavi_aj_vydanie_vetvy(repo, tmp_path):
    volby = ["zostav", "--repo", str(repo["cesta"]), "--ref", repo["sha"], "--zakazane", str(repo["zakazane"]), "--vystup"]
    assert vydaj.main([*volby, str(tmp_path / "v"), "--vetva", "a" * 64, "--hlavna", DOTERAZ]) == 0
    supis = json.loads((tmp_path / "v" / "SUPIS.json").read_text(encoding="utf-8"))
    assert (supis["vetva"], supis["hlavna"], supis["verzia"]) == ("a" * 64, DOTERAZ, VERZIA)
    assert vydaj.main([*volby, str(tmp_path / "d"), "--vetva", "domu", "--hlavna", DOTERAZ]) == 0
    for zle in (["--vetva", "a" * 64], ["--hlavna", DOTERAZ], ["--vetva", "x", "--hlavna", DOTERAZ],
                ["--vetva", "a" * 64, "--hlavna", "1"]):
        assert vydaj.main([*volby, str(tmp_path / "zle"), *zle]) == 1


def test_vydanie_vetvy_musi_byt_to_ktore_podpisali(tmp_path):
    o = OdVetvy(tmp_path, ZMENA)
    _odmietne("chýba strom", o.over, strom=str(tmp_path / "nic"))
    _odmietne("nepodpísal jej hlavný kľúč", o.over, hlavny=siet.par("cudzi").jwk["x"])
    with open(o.archiv(), "ab") as f:
        f.write(b"x")
    _odmietne("Odtlačok archívu", o.over)
    (o.p / "SUPIS.json").write_text(json.dumps({**o.supis, "zavaznost": "dolezita"}), encoding="utf-8")
    _odmietne("nie je to, ktoré podpísali", o.over)
