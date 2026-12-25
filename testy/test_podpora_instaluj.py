"""Testy pre podpora/instaluj.py. Stroj je priečinok a príkazy systému predstiera zástupca, správcu netreba."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RA = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RA), str(RA / "podpora")]

import instaluj as ins
import podpora as pp
import test_podpora as tp
from rd.stroj import Vystup

NESPOJENA = "POZOR brána: Služba sa 15 minút nespojila s Redimo ID.\nPOZOR brána: Zoznam výmazov sa 24 hodín nečítal.\n"


class Stroj:
    """Čistý Debian 13 v priečinku. Pamätá si každý príkaz aj jeho vstup."""

    def __init__(self, koren):
        self.koren, self.prikazy, self.baliky, self.ucty = koren, [], {"sudo"}, {"root"}
        self.sluzba, self.disk, self.stav, self.visudo = False, False, (1, NESPOJENA), 0
        (koren / "etc/systemd/system").mkdir(parents=True)
        for d in ("etc/sudoers.d", "usr/local/sbin", "var/lib", "mnt", "run"):
            (koren / d).mkdir(parents=True)
        (koren / "etc/os-release").write_text('PRETTY_NAME="Debian"\nVERSION_ID="13"\nID=debian\n')

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.prikazy.append((prikaz, vstup))
        kod, text = getattr(self, "_" + prikaz[0].replace("-", "_"))(prikaz[1:])
        assert kod == 0 or not over, prikaz
        return Vystup(kod, text, "")

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        Path(cesta).write_text(obsah, encoding="utf-8")
        os.chmod(cesta, prava)

    def zmeny(self):
        return [p for p, _ in self.prikazy if p[0] not in ("dpkg-query", "runuser") and p[1] not in ("is-active", "is-enabled")]

    def _dpkg_query(self, a):
        return (0, "install ok installed") if a[-1] in self.baliky else (1, "")

    def _env(self, a):
        if a[2] == "install":
            self.baliky |= set(a[5:])
        return 0, ""

    def _useradd(self, a):
        assert a[-1] not in self.ucty
        self.ucty.add(a[-1])
        return 0, ""

    def _install(self, a):
        Path(a[-1]).mkdir(exist_ok=True)
        os.chmod(a[-1], int(a[a.index("-m") + 1], 8))
        return 0, ""

    def _chown(self, a):
        return 0, ""

    def _chmod(self, a):
        os.chmod(a[1], int(a[0], 8))
        return 0, ""

    def _visudo(self, a):
        return self.visudo, ""

    def _runuser(self, a):
        assert a[:3] == ["-u", ins.UCET, "--"] and a[3:] == ["/usr/bin/python3", "-I", "-B", ins.PROGRAM, "stav"]
        (self.koren / "var/lib/redimo-podpora/brana.db").touch()
        return self.stav

    def _systemctl(self, a):
        if a[0] == "restart":              # čo spraví služba v prvom kole
            (self.koren / "run/redimo-podpora-stav").mkdir(exist_ok=True)
            (self.koren / ins.STAV[1:]).touch()
            if self.disk:
                shutil.copy(self.koren / "var/lib/redimo-podpora/brana.db", self.koren / "mnt/redimo-podpora-kopia/brana.db")
        if a[0] in ("restart", "disable"):
            self.sluzba = a[0] == "restart"
        return 0 if not a[0].startswith("is-") or self.sluzba else 3, ""


@pytest.fixture
def stroj(tmp_path, monkeypatch):
    s = Stroj(tmp_path)
    repo = tmp_path / "opt/redimo-podpora"
    (repo / "instalacia").mkdir(parents=True)
    shutil.copytree(RA / "podpora", repo / "podpora", ignore=shutil.ignore_patterns("__pycache__"))
    (repo / "instalacia" / ins.KLUCE_VYDANIA.name).write_text("[]")
    for c in (repo, *repo.rglob("*")):
        c.chmod(0o755 if c.is_dir() else 0o644)
    monkeypatch.setattr(ins, "REPO", repo.resolve())
    monkeypatch.setattr(ins, "KLUCE_VYDANIA", repo / "instalacia" / ins.KLUCE_VYDANIA.name)
    monkeypatch.setattr(ins.os.path, "ismount", lambda c: s.disk)
    monkeypatch.setattr(ins.time, "sleep", lambda kolko: None)
    s.vypis = []
    s.i = ins.Instalacia(s, tmp_path, s.vypis.append)
    s.i.uid = lambda meno: os.getuid() if meno in s.ucty else None
    s.i._nedostupne = lambda: ""                                     # test nesmie na sieť
    s.spust = lambda *a: ins.main(list(a), s.i)
    return s


def prines_kluce(s, podpis=None):
    """Správca zapíše kľúče z trezora do pamäte stroja a vydanie pozná ten podpisový."""
    kam = s.koren / ins.KLUCE[1:]
    kam.mkdir(mode=0o700, exist_ok=True)
    pary = {"podpis": podpis or ins.proto.novy_par_podpisovy(), "prihlasenie": ins.proto.novy_par_prihlasovaci()}
    for meno, par in pary.items():
        (kam / f"{meno}.pem").write_bytes(tp.pem(par))
        (kam / f"{meno}.pem").chmod(0o600)
    ins.KLUCE_VYDANIA.write_text(json.dumps([pary["podpis"].jwk]))
    return kam


def pripoj_disk(s):
    s.disk = True
    (s.koren / ins.KOPIA[1:]).mkdir(exist_ok=True)


def hotovy(s):
    """Nainštalovaný stroj, ktorý má kľúče aj disk s kópiou a s Redimo ID sa spája."""
    s.stav = 0, ""
    pripoj_disk(s)
    prines_kluce(s)
    assert s.spust("nainstaluj") == 0
    s.prikazy.clear(), s.vypis.clear()


# --- inštalácia ------------------------------------------------------------------------------------------------


def test_instalacia_po_castiach_sa_da_zopakovat_a_tajomstvo_neukaze(stroj, capsys):
    s = stroj
    assert s.spust("nainstaluj") == 3                                # disk s kópiou ani kľúče ešte nikto nepriniesol
    assert any(ins.PRIPOJ in r for r in s.vypis) and not any(r.startswith("CHYBA") for r in s.vypis) and not s.sluzba
    ucty = {p[-1]: p for p in s.zmeny() if p[0] == "useradd"}
    assert set(ucty) == {ins.UCET, ins.AGENT} and {"--system", "--no-create-home", "/usr/sbin/nologin"} <= set(ucty[ins.UCET])
    priecinky = {p[-1].removeprefix(str(s.koren)): p[3:8] for p in s.zmeny() if p[:3] == ["install", "-d", "-o"]}
    sluzby = [ins.UCET, "-g", ins.UCET, "-m", "700"]                 # aj prázdny priečinok kópie, inak by doň služba nevidela
    assert priecinky == {ins.ETC: ["root", "-g", "root", "-m", "755"], ins.SKLAD: sluzby, ins.KOPIA: sluzby}
    assert not (s.koren / ins.KLUCE[1:]).exists()                    # ten plní len správca

    (s.koren / "mnt/redimo-podpora-kopia/lost+found").mkdir()
    s.disk = True
    s.prikazy.clear(), s.vypis.clear()
    assert s.spust("nainstaluj") == 3 and s.sluzba                   # služba beží a na kľúče čaká sama
    assert "ČAKÁ" in s.vypis[-3] and ins.PRINES in s.vypis[-3] and "Služba beží." in s.vypis[-1]
    assert (s.koren / "mnt/redimo-podpora-kopia" / pp.ZNACKA).is_file()
    assert [p[0] for p in s.zmeny() if p[0] in ("useradd", "env", "visudo")] == []

    kam = prines_kluce(s)
    obsah = {c.name: c.read_text() for c in kam.iterdir()}
    assert s.spust("over") == 3 and "Služba sa 15 minút nespojila" in s.vypis[-1]        # Redimo ID ich ešte nepozná
    assert s.spust("kluce") == 0
    verejne = json.loads(capsys.readouterr().out)
    assert {m: (k["alg"], "d" in k) for m, k in verejne.items()} == {"podpis": ("EdDSA", False), "prihlasenie": ("ES256", False)}
    s.stav = 3, ""                                                   # čaká návrh na schválenie, to nie je porucha
    assert s.spust("nainstaluj") == s.spust("over") == 0
    assert {c.name: c.read_text() for c in kam.iterdir()} == obsah
    von = json.dumps([s.prikazy, s.vypis, verejne], default=str) + "".join(capsys.readouterr())
    for pem in obsah.values():
        assert "PRIVATE KEY" in pem and not any(r in von for r in pem.splitlines() if "-----" not in r)


def test_bez_kopie_len_na_ziadost_spravcu_a_pripojeny_disk_to_zrusi(stroj):
    prines_kluce(stroj)
    stroj.stav = 0, ""
    znacka = stroj.koren / ins.BEZ_KOPIE[1:]
    assert stroj.spust("nainstaluj") == 3 and not stroj.sluzba and not znacka.exists()
    assert stroj.spust("nainstaluj", "--bez-kopie") == 0 and stroj.sluzba and znacka.exists()
    assert stroj.spust("nainstaluj") == 0 and any("rozhodol správca" in r for r in stroj.vypis)     # rozhodnutie platí ďalej
    stroj.disk = True
    assert stroj.spust("over") == 1 and any("ešte sa nepoužíva" in r for r in stroj.vypis)
    assert stroj.spust("nainstaluj") == 0 and not znacka.exists()
    stroj.disk = False                                               # odpojený disk už rozhodnutie nie je
    assert stroj.spust("over") == 3


@pytest.mark.parametrize("pripad", ["system", "domacnost", "cudzi zapis", "iny priecinok"])
def test_na_nevhodnom_stroji_sa_nic_nezmeni(stroj, capsys, monkeypatch, pripad):
    if pripad == "system":
        (stroj.koren / "etc/os-release").write_text('ID=debian\nVERSION_ID="12"\n')
    elif pripad == "domacnost":
        (stroj.koren / "etc/kardea").mkdir()
        (stroj.koren / "etc/kardea/kanal.json").write_text("{}")
    elif pripad == "cudzi zapis":
        (ins.REPO / "podpora/podpora.py").chmod(0o664)
    else:
        monkeypatch.setattr(ins, "REPO", stroj.koren)
    assert stroj.spust("nainstaluj") == 1 and "Nič sa nezmenilo." in capsys.readouterr().err
    assert stroj.prikazy == [] and not (stroj.koren / "etc/redimo-podpora").exists()


def test_cudzi_disk_ani_zle_pravidlo_sudo_sa_nepouzije(stroj, capsys):
    stroj.visudo = 1
    assert stroj.spust("nainstaluj") == 1 and not (stroj.koren / ins.SUDOERS[1:]).exists()
    stroj.visudo, stroj.disk = 0, True
    kopia = stroj.koren / "mnt/redimo-podpora-kopia"
    kopia.mkdir()
    (kopia / "fotky").mkdir()
    assert stroj.spust("nainstaluj") == 1 and "Pripojte prázdny disk" in capsys.readouterr().err
    assert [c.name for c in kopia.iterdir()] == ["fotky"] and not stroj.sluzba


def test_odobratie_necha_udaje_a_instalacia_na_ne_nadviaze(stroj):
    hotovy(stroj)
    assert stroj.spust("odober") == stroj.spust("odober") == 0
    assert ["systemctl", "disable", "--now", ins.JEDNOTKA] in stroj.zmeny() and not stroj.sluzba
    assert not any((stroj.koren / c[1:]).exists() for c in (ins.SUDOERS, ins.PRIKAZ, ins.JEDNOTKA_NA_STROJI))
    assert (stroj.koren / "var/lib/redimo-podpora/brana.db").exists() and ins.SKLAD in stroj.vypis[0]
    assert stroj.spust("nainstaluj") == 0


# --- kontrola ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("co, kod, veta", [
    ("balik", 1, "Chýbajú balíky: nano."), ("jednotka", 1, "Líšia sa: " + ins.JEDNOTKA_NA_STROJI),
    ("prava", 1, "nesedia"), ("cudzie prava", 3, "Kľúče nepatria účtu služby"), ("kluc", 3, "poškodený"),
    ("bez kluca", 3, "Služba čaká na kľúče"), ("iny kluc", 3, "Vydanie podpisový kľúč podpory nepozná"),
    ("stara kopia", 1, "staršia než dve hodiny: brana.db"), ("kopia domu", 1, "staršia než dve hodiny: dom-bkrtzmwqfh.db"),
    ("disk", 3, "Disk s kópiou nie je pripojený"), ("stoji", 1, "Služba nebeží."),
    ("odpojena", 3, "Služba sa 15 minút nespojila"), ("bez siete", 3, "nedá dosiahnuť: timed out"),
    ("porucha", 1, "Sklad sa nedá skopírovať"), ("padla", 1, "stav sa nedal")])
def test_kontrola_pomenuje_chybu_a_nic_nezmeni(stroj, co, kod, veta):
    hotovy(stroj)
    kluc, brana = stroj.koren / ins.KLUCE[1:] / "podpis.pem", stroj.koren / "mnt/redimo-podpora-kopia/brana.db"
    {"balik": lambda: stroj.baliky.remove("nano"),
     "jednotka": lambda: (stroj.koren / ins.JEDNOTKA_NA_STROJI[1:]).write_text("[Service]\n"),
     "prava": lambda: (stroj.koren / ins.SKLAD[1:]).chmod(0o755), "cudzie prava": lambda: kluc.chmod(0o640),
     "kluc": lambda: kluc.write_text("pokazený"), "bez kluca": kluc.unlink,
     "iny kluc": lambda: ins.KLUCE_VYDANIA.write_text(json.dumps([ins.proto.novy_par_podpisovy().jwk])),
     "stara kopia": lambda: os.utime(brana, (0, 0)),
     "kopia domu": lambda: [(stroj.koren / "var/lib/redimo-podpora/domy").mkdir(),
                            (stroj.koren / "var/lib/redimo-podpora/domy/dom-bkrtzmwqfh.db").touch()],
     "disk": lambda: setattr(stroj, "disk", False), "stoji": lambda: setattr(stroj, "sluzba", False),
     "odpojena": lambda: setattr(stroj, "stav", (1, NESPOJENA)),
     "bez siete": lambda: [setattr(stroj, "stav", (1, NESPOJENA)), setattr(stroj.i, "_nedostupne", lambda: "timed out")],
     "porucha": lambda: setattr(stroj, "stav", (1, NESPOJENA + f"POZOR brána: {pp.T_KOPIA}\n")),
     "padla": lambda: setattr(stroj, "stav", (1, ""))}[co]()
    assert stroj.spust("over") == kod
    zle = [r for r in stroj.vypis if not r.startswith("OK")]
    assert len(zle) == 1 and veta in zle[0]
    assert stroj.zmeny() == []


@pytest.mark.skipif(ins.Instalacia().na_stroji_podpory(), reason="na stroji podpory sa kľúč nevytvorí")
def test_novy_kluc_ide_len_rurou_do_trezora(tmp_path):
    def novy(meno, **kam):
        return subprocess.run([sys.executable, "-I", "-B", str(RA / "podpora" / "instaluj.py"), "novy-kluc", meno],
                              stderr=subprocess.PIPE, timeout=60, **kam)
    for meno, alg in (("podpis", "EdDSA"), ("prihlasenie", "ES256")):
        v = novy(meno, stdout=subprocess.PIPE)
        par = pp.kk._par_z_pem(v.stdout.decode("ascii"))             # služba ho takto prečíta
        verejna = json.loads(v.stderr[:v.stderr.rindex(b"}") + 1])
        assert v.returncode == 0 and verejna[meno] == {**par.jwk, "kid": par.kid, "use": "sig", "alg": alg}
        assert not any(t in v.stderr for t in tp.sukromne(par))
    subor = tmp_path / "kluc"
    with open(subor, "wb") as f:
        v = novy("podpis", stdout=f)
    assert v.returncode == 1 and subor.read_bytes() == b"" and "nepatrí na disk" in v.stderr.decode()
    assert novy("podpis", stdout=subprocess.DEVNULL).returncode == 1


def test_sukromny_kluc_nie_je_na_disku_ani_v_zalohe(stroj, capfd):
    """Do pamäte ho prinesie správca. Čokoľvek mimo /run prežije reštart a odnesie to záloha stroja aj kópia."""
    kam = prines_kluce(stroj)
    tajne = [t for par in pp.nacitaj_kluce(kam) for t in tp.sukromne(par)]
    stroj.stav = 0, ""
    pripoj_disk(stroj)
    for prikaz in (["nainstaluj"], ["over"], ["kluce"], ["odober"], ["nainstaluj"]):
        assert stroj.spust(*prikaz) == 0
    assert stroj.spust("novy-kluc", "podpis") == 1 and "Na stroji podpory" in capfd.readouterr().err
    mimo = {c: c.read_bytes() for c in stroj.koren.rglob("*") if c.is_file() and c.parent != kam}
    assert stroj.koren / "mnt/redimo-podpora-kopia/brana.db" in mimo
    assert [c for c, data in mimo.items() if b"PRIVATE KEY" in data or any(t in data for t in tajne)] == []


# --- súbory, ktoré na stroji ostanú --------------------------------------------------------------------------------


def test_jednotka_sudo_a_prikaz_sedia_s_programom():
    text = (RA / "podpora" / ins.JEDNOTKA).read_text(encoding="utf-8")
    assert {"MemoryMax=512M", "MemorySwapMax=0", "CPUQuota=100%", "TasksMax=32",
            "SystemCallFilter=~listen accept accept4"} <= set(text.splitlines())
    assert (ins.SKLAD, ins.KOPIA, ins.ZNACKA) == (str(pp.SKLAD), str(pp.KOPIA), pp.ZNACKA) and str(pp.STOP.parent) == ins.ETC
    pravidlo, = [r for r in ins.TEXT_SUDOERS.splitlines() if not r.startswith("#")]
    assert re.findall(r"podpora\.py (\w+)", pravidlo) == ["dalsia", "navrh"] and f"ALL=({ins.UCET}) NOPASSWD: /usr" in pravidlo
    assert ins.TEXT_PRIKAZU.splitlines()[-1] == f'exec runuser -u {ins.UCET} -- /usr/bin/python3 -I -B {ins.PROGRAM} "$@"'


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="systém nemá systemd")
def test_volby_jednotky_pozna_systemd(tmp_path):
    """Preklep v názve voľby systemd len potichu preskočí a služba by bežala bez stropu."""
    def nezname(text):
        (tmp_path / "skuska.service").write_text(text, encoding="utf-8")
        r = subprocess.run(["systemd-analyze", "verify", "--man=no", str(tmp_path / "skuska.service")],
                           capture_output=True, text=True, timeout=60)
        return [x for x in r.stderr.splitlines() if re.search(r"skuska\.service:\d+:", x)]
    text = (RA / "podpora" / ins.JEDNOTKA).read_text(encoding="utf-8")
    if not nezname(text.replace("CPUQuota=", "Nezmysel=")):
        pytest.skip("systemd-analyze tu jednotky neoveruje")
    assert nezname(text) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="ako správca by sa kontrola naozaj spustila")
def test_program_sa_spusti_v_oddelenom_rezime_a_chce_spravcu(tmp_path):
    def spusti(*a):
        return subprocess.run([sys.executable, "-I", "-B", str(RA / "podpora" / "instaluj.py"), *a], cwd=tmp_path,
                              capture_output=True, encoding="utf-8", timeout=60)
    assert spusti("--help").returncode == 0
    v = spusti("nainstaluj")
    assert v.returncode == 2 and "správca" in v.stderr
