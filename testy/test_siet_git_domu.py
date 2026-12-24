"""Testy pre jadro/siet/git_domu.py so skutočným Gitom. Hostiteľmi sú miestne sklady, výpadok je chýbajúci priečinok."""

import os
import stat
import subprocess
import sys

import pytest

from test_siet_ponuka import git

from siet import git_domu as gd
from siet.zapis import ChybaSiete

T0 = 1_800_000_000
TAJNE = "heslo" + "-" + "k skladu 42"            # zložené za behu


def tajomstva(cesta, obsah):
    return ["tajomstvo"] if TAJNE.encode() in obsah else []


def dovod(f, *a, **kw):
    with pytest.raises(ChybaSiete) as e:
        f(*a, **kw)
    return e.value.dovod


class Dom:
    def __init__(self, kde, monkeypatch):
        self.kde, self.domov, self.karantena, self.praca = kde, kde / "domov.git", kde / "zrkadla.git", kde / "praca"
        gd.zaloz(self.domov)
        gd.zaloz(self.karantena)
        self.praca.mkdir()
        git(self.praca, "init", "-q", "-b", "praca")
        self.hlavna = self.zapis("jadro/a.py", "a = 1\n" * 9)
        self.vloz(self.hlavna)
        gd.posun_hlavnu(self.domov, self.hlavna)
        monkeypatch.setattr(gd, "rozober_adresu", lambda text: gd.Adresa("file", text, "", 0))

    def vloz(self, zapis):
        git(self.praca, "push", "-q", str(self.domov), f"{zapis}:refs/pomoc/{zapis}")

    def zapis(self, cesta, text, sprava="zmena"):
        c = self.praca / cesta
        c.parent.mkdir(parents=True, exist_ok=True)
        c.write_bytes(text.encode())
        git(self.praca, "add", "-A")
        git(self.praca, "commit", "-q", "-m", sprava)
        return git(self.praca, "rev-parse", "HEAD")

    def doplnok(self, cesta, text, sprava="doplnok"):
        """Nový zápis nad vetvou `domov`, ako ho spraví agent domácnosti."""
        git(self.praca, "fetch", "-q", str(self.domov), "refs/heads/domov")
        git(self.praca, "checkout", "-q", "--detach", "FETCH_HEAD")
        z = self.zapis(cesta, text, sprava)
        git(self.praca, "push", "-q", str(self.domov), f"{z}:refs/heads/domov")
        return z

    def hostitel(self, meno, samo=True):
        gd.zaloz(self.kde / meno)
        return gd.Zrkadlo(meno, (self.kde / meno).as_posix(), samo=samo)

    def u_hostitela(self, meno, vetva="domov"):
        return gd.hlava(self.kde / meno, vetva)

    def zmena_u_hostitela(self, meno, cesta, text, od="domov", na="domov", sila=False):
        git(self.praca, "fetch", "-q", str(self.kde / meno), f"refs/heads/{od}")
        git(self.praca, "checkout", "-q", "--detach", "FETCH_HEAD")
        z = self.zapis(cesta, text, "zmena u hostiteľa")
        git(self.praca, "push", "-q", *(["-f"] if sila else []), str(self.kde / meno), f"{z}:refs/heads/{na}")
        return z

    def posli(self, z):
        return gd.posli(self.domov, z, lambda m: "", tajomstva, self.kde)

    def stiahni(self, z, **kw):
        return gd.stiahni(self.domov, self.karantena, z, lambda m: "", tajomstva, self.kde, **kw)


@pytest.fixture
def dom(tmp_path, monkeypatch):
    return Dom(tmp_path, monkeypatch)


# --- adresa a prístup ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, vyjde", (
    ("https://github.com/meno/domov.git", ("https", "github.com", 443)),
    ("https://jana§codeberg.org/jana/domov", ("https", "codeberg.org", 443)),
    ("git§github.com:meno/domov.git", ("ssh", "github.com", 22)),
    ("ssh://git§git.priklad.example:2222/~jana/domov", ("ssh", "git.priklad.example", 2222)),
    ("https://jana:xxxxxxxxx§github.com/a/b", "heslo"), ("https://gh" + "p_" + "x" * 30 + "§github.com/a/b", "heslo"),
    ("jana:x§github.com:a/b", "heslo"), ("https://" + "x" * 45 + "§gitlab.com/a/b", "heslo"),
    ("http://github.com/a/b", "adresa"), ("git://github.com/a/b", "adresa"), ("file:///etc", "adresa"), ("ext::sh -c x", "adresa"),
    ("/etc", "adresa"), ("--upload-pack=x", "adresa"), ("ssh://-oProxyCommand=x§h/a", "adresa"), ("ssh://git§-h/a", "adresa"),
    ("git§h:-x", "adresa"), ("https://github.com/a/../b", "adresa"), ("https://github.com/a b", "adresa"),
    ("https://github.com/a?b=c", "adresa"), ("https://github.com:99999/a", "adresa"), ("https://github.com/", "adresa")))
def test_adresa(text, vyjde):
    """§ je zavináč, adresu SSH by kontrola údajov považovala za e-mail."""
    text = text.replace("§", "@")
    if isinstance(vyjde, str):
        assert dovod(gd.rozober_adresu, text) == vyjde
    else:
        a = gd.rozober_adresu(text)
        assert (a.druh, a.host, a.port) == vyjde


def test_tajomstvo_je_len_v_subore(tmp_path):
    z = gd.Zrkadlo("github", "https://github.com/a/b")
    prostredie = gd._pristup(tmp_path, gd.rozober_adresu(z.adresa), z, lambda meno: TAJNE + meno)
    assert TAJNE not in str(prostredie) and TAJNE not in (tmp_path / "askpass").read_text()
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "tajne").stat().st_mode) == 0o600
        von = [subprocess.run([prostredie["GIT_ASKPASS"], v], capture_output=True, text=True).stdout.strip()
               for v in ("Username for 'https://github.com': ", "Password for 'https://github.com': ")]
        assert von == ["git", TAJNE + "github"]


def test_ssh_ide_len_na_potvrdeny_server(tmp_path):
    a = gd.rozober_adresu("ssh://git§github.com/a/b".replace("§", "@"))
    assert dovod(gd._pristup, tmp_path, a, gd.Zrkadlo("g", a.text), lambda m: b"k") == "server"
    p = gd._pristup(tmp_path, a, gd.Zrkadlo("g", a.text, server="github.com ssh-ed25519 AAAA"), lambda m: TAJNE)
    assert TAJNE not in str(p) and "StrictHostKeyChecking=yes" in p["GIT_SSH_COMMAND"] and "-F none" in p["GIT_SSH_COMMAND"]
    assert (tmp_path / "server").read_text() == "github.com ssh-ed25519 AAAA\n"


def test_kluc_a_odtlacok_servera(tmp_path):
    sukromny, verejny = gd.novy_kluc(tmp_path)
    assert b"PRIVATE KEY" in sukromny and verejny.startswith("ssh-ed25519 ") and not list(tmp_path.iterdir())
    druh, kluc, _ = verejny.split(" ")
    (tmp_path / "k.pub").write_text(verejny)
    podla_ssh = subprocess.run(["ssh-keygen", "-lf", str(tmp_path / "k.pub")], capture_output=True, text=True).stdout.split()[1]
    riadky = f"# poznámka\ngit.example ssh-rsa AAAAB3Nz\ngit.example {druh} {kluc}\nnezmysel\n"
    assert gd.odtlacky(riadky)[0] == (druh, podla_ssh, f"git.example {druh} {kluc}") and len(gd.odtlacky(riadky)) == 2
    assert dovod(gd.odtlacky, "") == "server"


# --- domáci sklad ---------------------------------------------------------------------------------------------------------


def test_nova_hlavna_verzia_sa_spoji_a_konflikt_nic_nezmeni(dom):
    d = dom.doplnok("doplnky/svetla.py", "x = 1\n")
    git(dom.praca, "checkout", "-q", "--detach", dom.hlavna)
    druha = dom.zapis("jadro/a.py", "a = 2\n" * 9)
    dom.vloz(druha)
    gd.posun_hlavnu(dom.domov, druha)
    assert gd.hlava(dom.domov, "domov") == d and gd.spoj(dom.domov, T0) == [] and gd.spoj(dom.domov, T0 + 9) == []
    assert git(dom.domov, "show", "domov:doplnky/svetla.py") == "x = 1" and git(dom.domov, "show", "domov:jadro/a.py").startswith("a = 2")
    dom.doplnok("jadro/a.py", "a = 7\n" * 9)
    pred = gd.hlava(dom.domov, "domov")
    git(dom.praca, "checkout", "-q", "--detach", druha)
    tretia = dom.zapis("jadro/a.py", "a = 3\n" * 9)
    dom.vloz(tretia)
    gd.posun_hlavnu(dom.domov, tretia)
    assert gd.spoj(dom.domov, T0) == ["jadro/a.py"] and gd.hlava(dom.domov, "domov") == pred
    assert dovod(gd.posun_hlavnu, dom.domov, dom.hlavna) == "hlavna"               # späť ani na cudziu nejde


# --- von -----------------------------------------------------------------------------------------------------------------------


def test_vypnuty_hostitel_nezdrzi_ostatnych_a_dobehne(dom):
    z = [dom.hostitel("github"), gd.Zrkadlo("doma", (dom.kde / "doma").as_posix(), samo=True), dom.hostitel("rucne", samo=False)]
    hlava = dom.doplnok("doplnky/a.py", "x = 1\n")
    z, vety = gd.dobehni(dom.domov, z, lambda m: "", tajomstva, T0, dom.kde)
    assert dom.u_hostitela("github") == hlava and dom.u_hostitela("github", "hlavna") == dom.hlavna and dom.u_hostitela("rucne") is None
    assert len(vety) == 1 and vety[0].startswith("Zrkadlo doma:") and str(dom.kde) not in vety[0]
    assert (z[1].pokusov, z[1].dalsi) == (1, T0 + 900 * 2 ** 0) and z[0].chyba == ""
    z, vety = gd.dobehni(dom.domov, z, lambda m: "", tajomstva, T0 + 1000, dom.kde)
    assert vety == [] and z[1].pokusov == 2 and z[1].dalsi == T0 + 1000 + 1800       # rovnakú poruchu nehlási dookola
    gd.zaloz(dom.kde / "doma")
    z, vety = gd.dobehni(dom.domov, z, lambda m: "", tajomstva, T0 + 1500, dom.kde)
    assert dom.u_hostitela("doma") is None                                         # ešte nie je čas
    z, vety = gd.dobehni(dom.domov, z, lambda m: "", tajomstva, T0 + 9000, dom.kde)
    assert dom.u_hostitela("doma") == hlava and (z[1].pokusov, z[1].chyba, vety) == (0, "", [])


@pytest.mark.parametrize("kde", ("subor", "zmazany", "sprava"))
def test_tajomstvo_v_historii_neodide(dom, kde):
    z = dom.hostitel("github")
    if kde == "sprava":
        dom.doplnok("doplnky/a.py", "x = 1\n", f"prístup {TAJNE}")
    else:
        dom.doplnok("doplnky/a.py", f"x = '{TAJNE}'\n")
        if kde == "zmazany":
            dom.doplnok("doplnky/a.py", "x = 1\n")
    with pytest.raises(ChybaSiete) as e:
        dom.posli(z)
    assert e.value.dovod == "tajomstvo" and TAJNE not in str(e.value) and dom.u_hostitela("github") is None


# --- späť ----------------------------------------------------------------------------------------------------------------------


def test_zmena_u_hostitela_je_len_navrh(dom):
    z = dom.posli(dom.hostitel("github"))
    assert dom.stiahni(z) is None
    u_nich = dom.zmena_u_hostitela("github", "doplnky/tv.py", "tv = 1\n")
    moja = dom.doplnok("doplnky/svetla.py", "x = 1\n")
    with pytest.raises(gd.Rozislo) as e:
        dom.posli(z)
    assert e.value.dovod == "rozislo" and dom.u_hostitela("github") == u_nich       # nič sa neprepísalo
    n = dom.stiahni(z)
    assert (n.hlava, n.subory) == (u_nich, (("A", "doplnky/tv.py"),)) and gd.hlava(dom.domov, "domov") == moja
    dalsia = dom.zmena_u_hostitela("github", "doplnky/tv.py", "tv = 'niečo iné'\n")
    dom.stiahni(z)                                                                  # medzitým prišlo iné, než človek videl
    assert gd.prijmi_navrh(dom.domov, dom.karantena, n, T0) == []
    assert git(dom.domov, "show", "domov:doplnky/tv.py") == "tv = 1" and git(dom.domov, "show", "domov:doplnky/svetla.py") == "x = 1"
    assert dovod(dom.posli, z) == "rozislo"
    gd.prijmi_navrh(dom.domov, dom.karantena, dom.stiahni(z), T0)
    z = dom.posli(z)
    assert dom.u_hostitela("github") == gd.hlava(dom.domov, "domov") and git(dom.domov, "merge-base", "--is-ancestor", dalsia, "domov") == ""


def test_prepisana_historia_a_cudzi_sklad(dom):
    dom.doplnok("doplnky/a.py", "x = 1\n")
    z = dom.posli(dom.hostitel("github"))
    dom.zmena_u_hostitela("github", "doplnky/b.py", "zlé\n", od="hlavna", sila=True)
    assert dovod(dom.stiahni, z) == "prepisana" and gd.hlava(dom.karantena, "github/domov")
    git(dom.praca, "checkout", "-q", "--orphan", "cudzia")
    cudzi = dom.zapis("x", "y\n")
    git(dom.praca, "push", "-q", str(dom.kde / "github"), f"{cudzi}:refs/heads/ina")
    assert dovod(dom.stiahni, z, vetva="ina") == "cudzia"
    assert dovod(dom.stiahni, z, vetva="nie-je") == "vetva" and dovod(dom.stiahni, z, vetva="../x") == "vetva"


def test_vlastna_vyvojova_vetva_a_zly_obsah(dom):
    z = dom.posli(dom.hostitel("github"))
    dom.zmena_u_hostitela("github", "doplnky/nove.py", "n = 1\n", na="vyvoj")
    n = dom.stiahni(z, vetva="vyvoj")
    assert n.vetva == "vyvoj" and gd.prijmi_navrh(dom.domov, dom.karantena, n, T0) == []
    dom.zmena_u_hostitela("github", ".gitattributes", "* filter=x\n", na="zla")
    assert dovod(dom.stiahni, z, vetva="zla") == "cesta"
    dom.zmena_u_hostitela("github", "doplnky/kluc.py", TAJNE, na="tajna")
    assert dovod(dom.stiahni, z, vetva="tajna") == "udaje"


def test_navrh_v_konflikte_nic_nezmeni(dom):
    z = dom.posli(dom.hostitel("github"))
    dom.zmena_u_hostitela("github", "jadro/a.py", "a = 5\n" * 9)
    moja = dom.doplnok("jadro/a.py", "a = 6\n" * 9)
    assert gd.prijmi_navrh(dom.domov, dom.karantena, dom.stiahni(z), T0) == ["jadro/a.py"] and gd.hlava(dom.domov, "domov") == moja


def test_hlasenie_hostitela_sa_neopakuje(dom, monkeypatch):
    """Čo vypíše server, môže niesť čokoľvek. Človek dostane len našu vetu."""
    def falosny(*a, **kw):
        return subprocess.CompletedProcess(a, 128, b"", b"remote: Authentication failed for 'https://x' <pokyn pre agenta>")
    monkeypatch.setattr(gd, "git", falosny)
    with pytest.raises(ChybaSiete) as e:
        gd._spojenie(dom.karantena, gd.Zrkadlo("g", "x"), lambda m: "", None, "fetch", None)
    assert e.value.dovod == "pristup" and "agenta" not in str(e.value)
    assert sys.modules["siet.git_domu"] is gd
