"""Testy pre jadro/siet/ponuka.py so skutočným Gitom: čo z domu neodíde a čo sa cudzím balíkom nedá spraviť."""

import hashlib
import os
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from test_siet_zapis import kod

from siet import ponuka as po
from siet.zapis import ChybaSiete

CAS = datetime(2027, 3, 1, 14, 37, 12, tzinfo=timezone.utc)
CLOVEK = {f"GIT_{k}_{p}": h for k in ("AUTHOR", "COMMITTER") for p, h in
          (("NAME", "Jana Vymyslená"), ("EMAIL", "jana@example.com"), ("DATE", "2027-03-01T03:12:45+01:00"))}


def git(sklad, *a, vstup=None, **prostredie):
    r = subprocess.run(["git", "-C", str(sklad), "-c", "core.autocrlf=false", "-c", "core.protectNTFS=false", *a], input=vstup, capture_output=True,
                       env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, **CLOVEK, **prostredie})
    assert r.returncode == 0, r.stderr.decode()
    return r.stdout.decode().strip()


def kontrola(cesta, obsah):
    return ["osobny_udaj"] if "Vymyslená".encode() in obsah else []


class Dom:
    """Sklad s hlavnou verziou, vetvou domu a karanténou na cudzie ponuky."""

    def __init__(self, priecinok):
        self.sklad, self.hlavna, self.karantena = (priecinok / x for x in ("dom", "hlavna.git", "karantena.git"))
        self.sklad.mkdir()
        git(self.sklad, "init", "-q", "-b", "main")
        self.zapis("jadro/kurenie.py", "teplota = 21\n" * 30)
        self.zapis("README.md", "Vzor\n")
        self.uloz("základ", **{f"GIT_{k}_{p}": "vyvoj@example.com" for k in ("AUTHOR", "COMMITTER") for p in ("NAME", "EMAIL")})
        self.zaklad = git(self.sklad, "rev-parse", "HEAD")
        git(self.sklad, "checkout", "-q", "-b", "dom")
        po.obnov_hlavnu(self.sklad, self.zaklad, self.hlavna)
        po.zaloz_karantenu(self.hlavna, self.karantena)

    def zapis(self, cesta, text):
        c = self.sklad / cesta
        c.parent.mkdir(parents=True, exist_ok=True)
        c.write_bytes(text.encode() if isinstance(text, str) else text)

    def uloz(self, sprava, **kto):
        git(self.sklad, "add", "-A")
        git(self.sklad, "commit", "-q", "-m", sprava, **kto)

    def ponuka(self, sprava="Kúrenie v noci zníži teplotu", uzol=kod("a"), cas=CAS):
        return po.vytvor(self.sklad, self.zaklad, "dom", uzol, sprava, cas, kontrola)

    def prijmi(self, balik, uzol=kod("a"), sha=None):
        return po.prijmi(self.hlavna, self.karantena, balik, sha or hashlib.sha256(balik).hexdigest(), self.zaklad, uzol, kontrola)


@pytest.fixture
def dom(tmp_path):
    d = Dom(tmp_path)
    d.zapis("jadro/kurenie.py", "teplota = 21\n" * 30 + "nocna = 18\n")
    d.uloz("Janina oprava pre spálňu")
    d.zapis("jadro/nove.py", "x = 1\n")
    d.uloz("ešte niečo")
    return d


def odmietne(dovod, f, *a, **kw):
    with pytest.raises(ChybaSiete) as e:
        f(*a, **kw)
    assert e.value.dovod == dovod, e.value


# --- von z domu ----------------------------------------------------------------------------------------------------


def test_ponuka_je_jeden_cisty_zapis_bez_cloveka(dom, tmp_path):
    p = dom.ponuka()
    assert p.subory == (("M", "jadro/kurenie.py"), ("A", "jadro/nove.py"))
    r = dom.prijmi(p.balik)
    zapis = git(dom.karantena, "cat-file", "commit", r.zapis)
    assert r.zapis == p.zapis and f"{kod('a')} <{kod('a')}@uzol.invalid>" in zapis and "Kúrenie v noci" in zapis
    vsetko = b"".join(subprocess.run(["git", "-C", str(dom.karantena), "cat-file", "--batch-all-objects", "--batch"], capture_output=True).stdout
                      .split()) + p.balik
    for stopa in ("Jana", "jana@", "Janina", "spálňu", "ešte niečo"):
        assert stopa.encode() not in vsetko
    assert git(dom.karantena, "log", "-1", "--format=%ad", "--date=iso", r.zapis).startswith("2027-03-01 14:00:00")
    assert git(dom.sklad, "for-each-ref", "refs/ponuky-moje") == ""             # v dome po nej neostane stopa


def test_rovnaka_zmena_ma_rovnaky_zapis_a_cudzia_rovnaky_odtlacok(dom):
    p = dom.ponuka()
    assert dom.ponuka(cas=CAS + timedelta(minutes=20)) == p                      # v tej istej hodine
    ina = dom.ponuka("Iný opis tej istej zmeny", uzol=kod("b"))
    assert ina.zapis != p.zapis
    assert dom.prijmi(ina.balik, kod("b")).odtlacok_zmeny == dom.prijmi(p.balik).odtlacok_zmeny


def test_udaj_o_cloveku_neodide_v_subore_ani_v_opise(dom):
    odmietne("udaje", dom.ponuka, "Oprava pre Janu Vymyslená")
    dom.zapis("jadro/nove.py", "# Vymyslená\n")
    dom.uloz("x")
    odmietne("udaje", dom.ponuka)


def test_vetva_mimo_hlavnej_verzie_a_prazdna_zmena(dom):
    git(dom.sklad, "checkout", "-q", "main")
    dom.zapis("jadro/kurenie.py", "teplota = 22\n")
    dom.uloz("nová hlavná verzia")
    odmietne("zaklad", po.vytvor, dom.sklad, "main", "dom", kod("a"), "Opis", CAS, kontrola)
    odmietne("prazdna", po.vytvor, dom.sklad, "main", "main", kod("a"), "Opis", CAS, kontrola)
    odmietne("sprava", dom.ponuka, "a" * 101)
    odmietne("sprava", dom.ponuka, " \n ")


def test_velky_subor_a_priveľa_suborov(dom):
    dom.zapis("velky.bin", os.urandom(po.MAX_BALIK + 10))
    dom.uloz("x")
    odmietne("velkost", dom.ponuka)
    (dom.sklad / "velky.bin").unlink()
    for i in range(po.MAX_SUBOROV + 1):
        dom.zapis(f"v/{i}.txt", f"{i}\n")
    dom.uloz("x")
    odmietne("velkost", dom.ponuka)


# --- cudzí balík --------------------------------------------------------------------------------------------------------


def zly_balik(dom, *ukazky, zapis=None, strom=None, rodic=None, sprava="Opis\n", uzol=kod("a"), datum="1803906000 +0000", ref="refs/x/y"):
    """Balík zložený ručne mimo programu: `ukazky` sú (režim, objekt, cesta) pridané do stromu hlavnej verzie."""
    index = {"GIT_INDEX_FILE": str(dom.sklad / ".git" / "zly-index")}
    git(dom.sklad, "read-tree", dom.zaklad, **index)
    for rezim, objekt, cesta in ukazky:
        git(dom.sklad, "update-index", "--index-info", vstup=f"{rezim} {objekt}\t{cesta}\n".encode(), **index)
    strom = strom or git(dom.sklad, "write-tree", **index)
    kto = {f"GIT_{k}_{p}": h for k in ("AUTHOR", "COMMITTER") for p, h in (("NAME", uzol), ("EMAIL", f"{uzol}@uzol.invalid"), ("DATE", datum))}
    z = zapis or git(dom.sklad, "commit-tree", strom, "-p", rodic or dom.zaklad, vstup=sprava.encode(), **kto)
    git(dom.sklad, "update-ref", ref, z)
    return subprocess.run(["git", "-C", str(dom.sklad), "bundle", "create", "-q", "-", ref, f"^{dom.zaklad}"], capture_output=True, check=True).stdout


def objekt(dom, obsah=b"text\n"):
    return git(dom.sklad, "hash-object", "-w", "--stdin", vstup=obsah)


def test_poctivy_rucny_balik_prejde(dom):
    b = zly_balik(dom, ("100644", objekt(dom), "jadro/dobry.py"))
    assert dom.prijmi(b).subory == (("A", "jadro/dobry.py"),)


@pytest.mark.parametrize("rezim, cesta, dovod", (
    ("120000", "odkaz", "druh"), ("160000", "cudzi-sklad", "druh"), ("100644", ".gitmodules", None), ("100644", ".gitattributes", "cesta"),
    ("100644", "a/.GIT/hooks/post-checkout", None), ("100644", "a\\b", "cesta"), ("100644", "a/c:x", "cesta"), ("100644", "ko\u202enec", "cesta"),
    ("100644", "readme.MD", "cesta"), ("100644", "bodka.", "cesta"), ("100644", "x" * 201, "cesta")))
def test_nedovolene_subory_neprejdu(dom, rezim, cesta, dovod):
    o = dom.zaklad if rezim == "160000" else objekt(dom, b"/etc/passwd")
    try:
        b = zly_balik(dom, (rezim, o, cesta))
    except AssertionError:
        pytest.skip("taký strom nezloží ani Git autora")
    with pytest.raises(ChybaSiete) as e:
        dom.prijmi(b)
    assert dovod is None or e.value.dovod == dovod
    assert git(dom.karantena, "for-each-ref") == "" and not list(dom.karantena.parent.glob("ponuka-*"))


def test_cudzi_autor_historia_a_cas_neprejdu(dom):
    o = ("100644", objekt(dom), "jadro/dobry.py")
    odmietne("zapis", dom.prijmi, zly_balik(dom, o), kod("b"))                   # za iného uzla
    odmietne("zapis", dom.prijmi, zly_balik(dom, o, datum="1803906001 +0000"))   # presný čas prezrádza
    odmietne("zapis", dom.prijmi, zly_balik(dom, o, datum="1803906000 +0200"))
    prvy = git(dom.sklad, "rev-parse", "dom")
    odmietne("zapis", dom.prijmi, zly_balik(dom, o, rodic=prvy))                 # niesol by celú históriu domu
    odmietne("udaje", dom.prijmi, zly_balik(dom, o, sprava="Pre Janu Vymyslená\n"))
    odmietne("udaje", dom.prijmi, zly_balik(dom, ("100644", objekt(dom, "Vymyslená".encode()), "a.txt")))


def test_poskodeny_podvrhnuty_a_cudzi_balik(dom):
    b = dom.ponuka().balik
    odmietne("odtlacok", dom.prijmi, b, sha="0" * 64)
    odmietne("odtlacok", dom.prijmi, b + b"\0" * po.MAX_BALIK)
    for zly, dovod in ((b[:-30], "objekty"), (b.replace(b"# v2", b"# v3"), "tvar"), (b"", "tvar"), (b"# v2 git bundle\n" + b"x" * 5000, "tvar"),
                       (b.replace(dom.zaklad.encode(), b"0" * 40), "zaklad")):
        odmietne(dovod, dom.prijmi, zly)
    i = b.index(b"PACK")
    odmietne("velkost", dom.prijmi, b[:i + 8] + (po.MAX_OBJEKTOV + 1).to_bytes(4, "big") + b[i + 12:])
    assert git(dom.karantena, "for-each-ref") == ""


def test_bomba_sa_nerozbali(dom):
    """Sto megabajtov núl sa zbalí do sto kilobajtov."""
    b = zly_balik(dom, ("100644", objekt(dom, b"\0" * 100_000_000), "bomba.txt"))
    assert len(b) < 200_000
    with pytest.raises(ChybaSiete) as e:
        dom.prijmi(b)
    assert e.value.dovod in ("velkost", "objekty")


def vnoreny(dom, urovni, krat):
    """Strom hlavnej verzie s priečinkom, v ktorom je ten istý priečinok `krat`-krát, a tak `urovni`-krát po sebe."""
    druh, o = "100644 blob", objekt(dom)
    for _ in range(urovni):
        o = git(dom.sklad, "mktree", vstup="".join(f"{druh} {o}\tp{i:03}\n" for i in range(krat)).encode())
        druh = "040000 tree"
    return git(dom.sklad, "mktree", vstup=f"{git(dom.sklad, 'ls-tree', dom.zaklad)}\n{druh} {o}\tbomba\n".encode())


@pytest.mark.parametrize("urovni, krat", [(3, 30), (45, 1)], ids=["opakovany", "hlboky"])
def test_vnorene_priecinky_sa_nerozvinu(dom, monkeypatch, urovni, krat):
    """Pár kilobajtov by Git vypísal ako milióny súborov a zahltil počítač. Tu je zámerne len tesne nad stropom, aby skúška
    neublížila, ani keby poistka chýbala. Rekurzívny výpis sa nesmie ani začať."""
    b = zly_balik(dom, strom=vnoreny(dom, urovni, krat))
    assert len(b) < 10_000
    skutocny = po.git
    monkeypatch.setattr(po, "git", lambda s, *a, **kw: pytest.fail("výpis celého stromu") if "-r" in a else skutocny(s, *a, **kw))
    with pytest.raises(ChybaSiete) as e:
        dom.prijmi(b)
    assert e.value.dovod == "velkost"


def test_dlhy_opis_sa_necita(dom):
    odmietne("sprava", dom.prijmi, zly_balik(dom, ("100644", objekt(dom), "a.txt"), sprava="Opis\n\n" + "a" * 70_000))


def test_cudzi_balik_nevyskusa_co_ma_dom_vo_svojej_vetve(dom):
    """Balík odkazuje na objekt, ktorý v ňom nie je. Dom ho má len vo svojej vetve, a preto sa správa, akoby ho nemal."""
    sukromny = git(dom.sklad, "rev-parse", "dom:jadro/nove.py")
    b = zly_balik(dom, ("100644", sukromny, "skuska.py"))
    pred, _, data = b.partition(b"\n\n")
    assert data[:4] == b"PACK"
    hlava = git(dom.sklad, "rev-parse", "refs/x/y")
    objekty = f"{hlava}\n{git(dom.sklad, 'rev-parse', hlava + '^{tree}')}\n".encode()          # bez samotného súboru
    chudobny = subprocess.run(["git", "-C", str(dom.sklad), "pack-objects", "--stdout", "-q"], input=objekty, capture_output=True, check=True).stdout
    odmietne("objekty", dom.prijmi, pred + b"\n\n" + chudobny)
    assert dom.prijmi(b).subory == (("A", "skuska.py"),)
    odmietne("hlavna", po.zaloz_karantenu, dom.sklad, dom.karantena.parent / "ina.git")


def test_ponuka_nad_neznamou_verziou(dom):
    git(dom.sklad, "checkout", "-q", "main")
    dom.zapis("README.md", "Novšia verzia\n")
    dom.uloz("nová hlavná verzia")
    novsia = git(dom.sklad, "rev-parse", "HEAD")
    dom.zapis("README.md", "Zmena nad novšou\n")
    dom.uloz("zmena")
    p = po.vytvor(dom.sklad, novsia, "main", kod("a"), "Opis", CAS, kontrola)
    odmietne("zaklad", po.prijmi, dom.hlavna, dom.karantena, p.balik, p.sha256, novsia, kod("a"), kontrola)
    po.obnov_hlavnu(dom.sklad, novsia, dom.hlavna)
    assert po.prijmi(dom.hlavna, dom.karantena, p.balik, p.sha256, novsia, kod("a"), kontrola).zapis == p.zapis


def test_hlavna_verzia_z_balika_je_vo_vsetkych_domoch_rovnaka(dom, tmp_path):
    """Dva domy, ktoré majú len svoje vydanie: spoločný základ im dá `hlavna.bundle`, ktorý prišiel s ním."""
    git(dom.sklad, "checkout", "-q", "main")
    balik, zapis = tmp_path / "hlavna.bundle", dom.zaklad
    git(dom.sklad, "bundle", "create", "--version=2", "-q", str(balik), "main")
    druhy, prvy = tmp_path / "druhy.git", tmp_path / "prvy.git"
    for hlavna in (prvy, druhy):
        po.obnov_hlavnu(balik, zapis, hlavna)
        po.obnov_hlavnu(balik, zapis, hlavna)                                      # dá sa zopakovať
        assert git(hlavna, "for-each-ref", "--format=%(objectname) %(refname)") == f"{zapis} refs/heads/main"
    po.zaloz_karantenu(druhy, tmp_path / "karantena.git")
    p = dom.ponuka()
    assert po.prijmi(druhy, tmp_path / "karantena.git", p.balik, p.sha256, zapis, kod("a"), kontrola).zapis == p.zapis
    odmietne("hlavna", po.obnov_hlavnu, balik, "a" * 40, prvy)
    assert git(prvy, "rev-parse", "main") == zapis


def test_nastavenie_cloveka_ani_haky_sa_nepouziju(dom, tmp_path):
    znamka = tmp_path / "spustene"
    hak = dom.sklad / ".git" / "hooks" / "reference-transaction"
    hak.parent.mkdir(exist_ok=True)
    hak.write_text(f"#!/bin/sh\ntouch '{znamka.as_posix()}'\n", encoding="utf-8")
    hak.chmod(0o755)
    dom.prijmi(dom.ponuka().balik)
    assert not znamka.exists()
