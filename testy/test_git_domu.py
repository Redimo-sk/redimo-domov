"""Git domu od inštalácie po ponuku: krok 16-git, bin/domov git, kardea_git.py a uzol vývojára. Git je skutočný, hostiteľmi sú
miestne sklady, stroje sú priečinky. Čo by kontrola údajov v repozitári našla, sa skladá za behu."""
import base64
import configparser
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from rd import git as G
from rd import kroky as K
from rd import navrhy as N
from rd.kroky import k16_git as k16
from rd.kroky.k03_trezor import SPUSTAC
from rd.stroj import ChybaPrikazu, Nasucho, Stroj, Vystup, len_cita
from testy.test_krok_agenti import nacitaj_domov
from testy.test_navrhy import ROLA, SUBORY, dom, kn  # noqa: F401  dom je fixture

sys.path[:0] = [str(k16.REPO / "nastroje")]
import kardea_git as kg  # noqa: E402
import uzol_vyvojara as uv  # noqa: E402

gd, po = kg.gd, kg.po
KROK = k16.KROK
TOKEN = "tajny" + "-" + "pristup 42"
MAIL = "jana" + "@" + "domacnost.sk"
CLOVEK = {f"GIT_{k}_{p}": h for k in ("AUTHOR", "COMMITTER") for p, h in
          (("NAME", "Jana Vymyslená"), ("EMAIL", MAIL), ("DATE", "2027-03-01T03:12:45+01:00"))}
PRVY, DRUHY = "https://git.priklad.example/dom.git", "https://zaloha.example/dom.git"
PROGRAM_V1 = {"jadro/kurenie.py": "teplota = 21\n" + "# riadok\n" * 9, "README.md": "Vzor\n"}


def git(sklad, *a, vstup=None, **prostredie):
    r = subprocess.run(["git", "-C", str(sklad), "-c", "core.autocrlf=false", *a], input=vstup, capture_output=True,
                       env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, **CLOVEK, **prostredie})
    assert r.returncode == 0, r.stderr.decode()
    return r.stdout.decode().strip()


class Pocitac(Stroj):
    """Stroj ako priečinok. Programy na ňom bežia naozaj, len bez systemd, a zapíše sa, čo by smeli."""

    def __init__(self, meno, koren):
        self.meno, self.koren, self.volania, self.sluzby = meno, koren, [], {}
        self.ucty, self.trezor, self.behy = set(), {}, []

    def cesta(self, c) -> Path:
        return self.koren / str(c).lstrip("/")

    def citaj(self, cesta):
        try:
            return self.cesta(cesta).read_bytes()
        except OSError:
            raise ChybaPrikazu(f"cat: {cesta}") from None

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.cesta(cesta).parent.mkdir(parents=True, exist_ok=True)
        self.cesta(cesta).write_bytes(obsah.encode() if isinstance(obsah, str) else obsah)

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        p = [str(x) for x in prikaz]
        assert not cita or len_cita(p), p
        self.volania.append(p)
        kod, text = self.vykonaj(p, vstup)
        if over and kod:
            raise ChybaPrikazu(f"Stroj {self.meno}: príkaz '{p[0]}' skončil kódom {kod}")
        return Vystup(kod, text, "")

    def vykonaj(self, p, vstup):
        if p[0] == "test":
            return 0 if self.cesta(p[2]).exists() else 1, ""
        if p[0] == "id":
            return 0 if p[-1] in self.ucty else 1, ""
        if p[0] == "useradd":
            self.ucty.add(p[-1])
        elif p[0] == "rm":
            self.cesta(p[-1]).unlink(missing_ok=True)
        elif p[0] == "systemctl":
            return self._systemctl(p[1], p[-1])
        elif p[0] == SPUSTAC:
            return self._trezor(*p[1:], vstup=vstup)
        elif p[:3] == ["python3", "-I", N.PROGRAM]:
            return beh(kn.main, p[3:], self.dom.n, vstup)
        elif p[0] == "systemd-run":
            return self._oddelene(p, vstup)
        else:
            assert p[0] == "install", p
        return 0, ""

    def _systemctl(self, co, j):
        if co in ("is-active", "is-enabled"):
            ano = co.removeprefix("is-") in self.sluzby.get(j, set())
            return (0, co.removeprefix("is-") + "\n") if ano else (3, "inactive\n")
        if co in ("enable", "start"):
            assert self.cesta(f"/etc/systemd/system/{j}").exists()
            self.sluzby.setdefault(j, set()).add({"enable": "enabled", "start": "active"}[co])
        return 0, ""

    def _trezor(self, co, meno="", vstup=None):
        if co == "vloz":
            self.trezor[meno] = vstup
        elif co == "odober":
            return (0, "") if self.trezor.pop(meno, None) else (1, "")
        elif co == "napln":
            mapa = json.loads(self.citaj("/etc/kardea/trezor_mapa.json"))["subory"]
            for subor, z in mapa.items():
                c = self.cesta(f"/run/kardea/trezor/{subor}")
                if z.get("kluc") in self.trezor:
                    self.zapis(f"/run/kardea/trezor/{subor}", self.trezor[z["kluc"]])
                else:
                    c.unlink(missing_ok=True)
        return 0, ""

    def git_domu(self, pristup=False):
        docasne = self.koren / "run" / "git"
        docasne.mkdir(parents=True, exist_ok=True)
        tajne = json.loads(self.citaj(G.V_PAMATI)) if pristup else {}
        return kg.GitDomu(self.cesta(G.KDE), self.dom.n.sklad, self.cesta(G.BUNDLE), docasne, tajne, self.dom.profil(), lambda: self.dom.t)

    def _oddelene(self, p, vstup):
        assert p[-4:-1] == ["/usr/bin/python3", "-I", G.PROGRAM] and self.cesta(G.PROGRAM).exists()
        vlastnosti = [x.removeprefix("--property=") for x in p if x.startswith("--property=")]
        self.behy.append((p[-1], vlastnosti))
        pristup = f"LoadCredential=git_zrkadla:{G.V_PAMATI}" in vlastnosti
        return beh(kg.main, p[-1:], self.git_domu(pristup), vstup)

    def casovac(self):
        """Beh jednotky redimo-domov-git.service."""
        kod, text = beh(kg.main, ["dobehni"], self.git_domu(self.cesta(G.V_PAMATI).exists()), "")
        assert kod == 0, text
        return json.loads(text)["vety"]


def beh(program, argv, nad, vstup):
    with contextlib.redirect_stdout(io.StringIO()) as von:
        kod = program(argv, nad, io.StringIO(vstup or ""))
    return kod, von.getvalue()


class Clovek:
    """Odpovedá podľa kúska otázky, inak áno. Všetko, čo videl, si pamätá."""

    def __init__(self, tajne=TOKEN, **nie):
        self.videl, self.nie, self.pytal_tajne, self._tajne = [], set(nie.get("nie", ())), 0, tajne

    def povedz(self, text):
        self.videl.append(text)

    def potvrd(self, text, otazka):
        self.videl += [text, otazka]
        return not any(kus in otazka for kus in self.nie)

    def opytaj(self, otazka):
        self.videl.append(otazka)
        return "Svetlo zhasne skôr."

    def tajne(self, otazka):
        self.pytal_tajne += 1
        return self._tajne


class Vydavatel:
    """Vydania s jedinou verejnou vetvou main. Zároveň autor cudzích balíkov."""

    def __init__(self, kde):
        self.sklad, self.koren = kde / "vydania", kde / "redimo-domov"
        self.sklad.mkdir()
        git(self.sklad, "init", "-q", "-b", "main")

    def vydaj(self, verzia, subory):
        """Ako po aktualizácii: súbor vedľa vydania. Vráti zápis."""
        for c, text in subory.items():
            (self.sklad / c).parent.mkdir(parents=True, exist_ok=True)
            (self.sklad / c).write_text(text, encoding="utf-8")
        git(self.sklad, "add", "-A")
        git(self.sklad, "commit", "-q", "-m", verzia)
        (self.koren / verzia).mkdir(parents=True)
        (self.koren / verzia / "VERZIA").write_text(verzia + "\n", encoding="utf-8")
        git(self.sklad, "bundle", "create", "--version=2", "-q", str(self.balik(verzia)), "refs/heads/main")
        self.zaklad = git(self.sklad, "rev-parse", "HEAD")
        return self.zaklad

    def balik(self, verzia):
        return self.koren / f".hlavna-{verzia}.bundle"

    def zly_balik(self, *ukazky, strom=None, uzol="uzol-bcdfghjklm"):
        index = {"GIT_INDEX_FILE": str(self.sklad / ".git" / "zly-index")}
        git(self.sklad, "read-tree", self.zaklad, **index)
        for rezim, objekt, cesta in ukazky:
            git(self.sklad, "update-index", "--index-info", vstup=f"{rezim} {objekt}\t{cesta}\n".encode(), **index)
        kto = {f"GIT_{k}_{p}": h for k in ("AUTHOR", "COMMITTER") for p, h in
               (("NAME", uzol), ("EMAIL", f"{uzol}@uzol.invalid"), ("DATE", "1803906000 +0000"))}
        z = git(self.sklad, "commit-tree", strom or git(self.sklad, "write-tree", **index), "-p", self.zaklad, vstup=b"Opis\n", **kto)
        git(self.sklad, "update-ref", "refs/x/y", z)
        return subprocess.run(["git", "-C", str(self.sklad), "bundle", "create", "-q", "-", "refs/x/y", f"^{self.zaklad}"],
                              capture_output=True, check=True).stdout

    def objekt(self, obsah=b"text\n"):
        return git(self.sklad, "hash-object", "-w", "--stdin", vstup=obsah)


class Svet:
    """Dom s vydaním 2027.1.0, dvaja hostitelia a človek, ktorý u nich pracuje."""

    def __init__(self, dom, kde, monkeypatch):  # noqa: F811
        self.dom, self.kde, self.mp = dom, kde, monkeypatch
        self.vydavatel = Vydavatel(kde)
        self.mozog, self.hostitel = Pocitac("mozog", kde / "mozog"), Pocitac("hostitel", kde / "hostitel")
        self.mozog.dom = dom
        self.hlasenia = []
        self.k = K.Kontext({"hostitel": self.hostitel, "mozog": self.mozog}, {}, None, self.hlasenia.append)
        self.sklady, self.spojenia = {PRVY: kde / "prvy.git", DRUHY: kde / "druhy.git"}, []
        for sklad in self.sklady.values():
            gd.zaloz(sklad)
        povodny = gd.git

        def git_(sklad, *prikaz, prostredie=None, nastavenie=(), **kw):
            """Adresa hostiteľa vedie do priečinka, všetko ostatné je skutočné."""
            if set(prikaz) & set(self.sklady):
                askpass = (prostredie or {}).get("GIT_ASKPASS")
                heslo = askpass and subprocess.run([askpass, "Password for x"], capture_output=True, check=True).stdout.decode()
                self.spojenia.append((prikaz, prostredie, heslo))
                prikaz = [str(self.sklady.get(p, p)) for p in prikaz]
                nastavenie = (*nastavenie, "protocol.file.allow=always")
            return povodny(sklad, *prikaz, prostredie=prostredie, nastavenie=nastavenie, **kw)
        monkeypatch.setattr(gd, "git", git_)
        self.v1 = self.vydaj("2027.1.0", PROGRAM_V1)

    def vydaj(self, verzia, subory):
        zapis = self.vydavatel.vydaj(verzia, subory)
        self.zapni(verzia)
        return zapis

    def zapni(self, verzia):
        self.mp.setattr(G, "REPO", self.vydavatel.koren / verzia)

    def sprav(self):
        KROK.sprav(self.k)
        z = K.over_krok(KROK, self.k)
        assert all(x.ok for x in z), z                # nič z Gitu domu nesmie vrátiť aktualizáciu
        return [x.co for x in z if x.priznaj]

    def pripoj(self, adresa=PRVY, **clovek):
        c = Clovek(**clovek)
        return (*G.pripoj(self.k, adresa, c), c)

    def doplnok(self, meno, cesta, text):
        """Človek si doplnok v dome napísal sám."""
        c = self.dom.n.sklad / meno / cesta
        c.parent.mkdir(parents=True, exist_ok=True)
        c.write_text(text, encoding="utf-8")

    @property
    def domov(self):
        return self.mozog.cesta(G.KDE) / "domov.git"

    def hlava(self, vetva="domov", kde=None):
        return gd.hlava(kde or self.domov, vetva)

    def subor(self, cesta, vetva="domov", kde=None):
        return po.git(kde or self.domov, "show", f"{vetva}:{cesta}", over=False).stdout.decode()

    def subory(self, vetva="domov", kde=None):
        return set(po.riadok(kde or self.domov, "ls-tree", "-r", "--name-only", vetva).split("\n"))

    def u_hostitela(self, subory, adresa=PRVY, od="domov", na=None, sprava="Zmena od priateľa", spoj=None):
        """Človek si sklad naklonuje, zmení a pošle späť pod svojím menom."""
        praca = self.kde / "praca"
        shutil.rmtree(praca, ignore_errors=True)
        git(self.kde, "clone", "-q", "-b", od, str(self.sklady[adresa]), str(praca))
        if spoj:
            git(praca, "merge", "-q", "-X", "ours", "-m", sprava, f"origin/{spoj}")
        for c, text in subory.items():
            (praca / c).parent.mkdir(parents=True, exist_ok=True)
            (praca / c).unlink() if text is None else (praca / c).write_text(text, encoding="utf-8")
        git(praca, "add", "-A")
        git(praca, "commit", "-q", "--allow-empty", "-m", sprava)
        git(praca, "push", "-q", "origin", f"HEAD:refs/heads/{na or od}")
        return git(praca, "rev-parse", "HEAD")

    def stiahni(self, vetva=None, meno=None, clovek=None):
        kod, vety = G.stiahni(self.k, vetva, meno, clovek)
        return kod, " ".join(vety)

    def schval(self, cislo):
        self.dom.schval(cislo)
        G.po_rozhodnuti(self.k, cislo)


@pytest.fixture
def svet(dom, tmp_path, monkeypatch):  # noqa: F811
    (tmp_path / "svet").mkdir()
    s = Svet(dom, tmp_path / "svet", monkeypatch)
    s.priznane = s.sprav()
    return s


CHODBA = {f"doplnky/chodba/{c}": t for c, t in SUBORY.items()} | {"doplnky/profil.json": json.dumps(ROLA)}


# --- domáci sklad ---------------------------------------------------------------------------------------------------------


def test_domaci_sklad_funguje_bez_hostitela_a_opakovanie_nic_nemeni(svet):
    assert svet.priznane == [] and svet.hlava("hlavna") == svet.v1 == svet.hlava()
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    svet.doplnok("lampa", ".od-agenta", "od agenta\n")
    svet.sprav()
    assert svet.subory() == {*PROGRAM_V1, "doplnky/lampa/NAVOD.md"} and svet.hlava("hlavna") == svet.v1
    assert MAIL not in po.riadok(svet.domov, "log", "--format=%ae %an", f"{svet.v1}..domov")
    pred, zapisy = svet.hlava(), len(svet.mozog.volania)
    balik = svet.mozog.cesta(G.BUNDLE)
    obsah = balik.read_bytes()
    os.utime(balik, (1, 1))
    svet.sprav()
    assert svet.hlava() == pred and not any(p[0] in ("useradd", "rm") for p in svet.mozog.volania[zapisy:]) and svet.spojenia == []
    assert balik.stat().st_mtime == 1                                 # hlavná verzia sa druhý raz neprenáša
    balik.write_bytes(b"iny")
    svet.sprav()
    svet.sprav()
    assert balik.read_bytes() == obsah and svet.hlava() == pred       # poškodená na stroji mozog sa prenesie znova
    assert G.stav(svet.k)[0] == 0 and "Kópia u hostiteľa nie je pripojená a netreba ju" in " ".join(G.stav(svet.k)[1])


def test_nove_vydanie_aj_navrat_posunu_hlavnu_a_doplnky_ostanu(svet):
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    v2 = svet.vydaj("2027.2.0", {"jadro/kurenie.py": "teplota = 22\n", "jadro/nove.py": "x = 1\n"})
    assert svet.sprav() == [] and svet.hlava("hlavna") == v2
    assert svet.subor("jadro/kurenie.py") == "teplota = 22\n" and svet.subor("doplnky/lampa/NAVOD.md") == "# Lampa\n"
    svet.pripoj()
    svet.zapni("2027.1.0")                                            # aktualizácia sa vrátila
    assert svet.sprav() == [] and svet.hlava("hlavna") == svet.v1
    assert svet.subory() == {*PROGRAM_V1, "doplnky/lampa/NAVOD.md"} and svet.subor("jadro/kurenie.py").startswith("teplota = 21")
    assert gd.hlava(svet.mozog.cesta(G.KDE) / "ponuky" / "hlavna.git", "main") == svet.v1
    assert G.posli(svet.k, None, Clovek())[0] == 0 and svet.hlava("hlavna", svet.sklady[PRVY]) == v2     # u hostiteľa sa nič nevracia
    svet.zapni("2027.2.0")
    assert svet.sprav() == [] and svet.subor("jadro/nove.py") == "x = 1\n" and svet.subor("doplnky/lampa/NAVOD.md")


def test_vyvojova_verzia_bez_vydania_ma_aspon_doplnky(dom, tmp_path, monkeypatch):  # noqa: F811
    (tmp_path / "svet").mkdir()
    svet = Svet(dom, tmp_path / "svet", monkeypatch)
    svet.vydavatel.balik("2027.1.0").unlink()
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    assert svet.sprav() == [] and svet.subory() == {"doplnky/lampa/NAVOD.md"} and svet.hlava("hlavna") is None
    assert "s najbližšou aktualizáciou" in " ".join(G.ponukni(svet.k, ["lampa"], "Opis", None)[1])
    v2 = svet.vydaj("2027.2.0", {"README.md": "Druhé\n"})
    assert svet.sprav() == [] and svet.hlava("hlavna") == v2 and svet.subor("README.md") == "Druhé\n"
    assert svet.subor("doplnky/lampa/NAVOD.md") == "# Lampa\n"


@pytest.mark.parametrize("cesta, text, dovod", [("NAVOD.md", "heslo: \"" + "Kx7" + "qLm92Zt\"\n", "údaj, ktorý do Gitu nepatrí"),
                                                ("odkaz", None, "obsahuje odkaz")])
def test_doplnok_s_tajomstvom_ostane_v_predoslej_podobe(svet, cesta, text, dovod):
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    svet.sprav()
    if text is None:
        (svet.dom.n.sklad / "lampa" / cesta).symlink_to("/etc/passwd")
    else:
        svet.doplnok("lampa", cesta, text)
    svet.doplnok("rolety", "NAVOD.md", "# Rolety\n")
    assert svet.sprav() == ["Doplnok lampa nie je v Gite domu v novej podobe. Dôvod povie bin/domov git stav."]
    vety = " ".join(G.stav(svet.k)[1])
    assert dovod in vety and "qLm92Zt" not in vety
    assert svet.subory() == {*PROGRAM_V1, "doplnky/lampa/NAVOD.md", "doplnky/rolety/NAVOD.md"}
    assert svet.subor("doplnky/lampa/NAVOD.md") == "# Lampa\n"
    (svet.dom.n.sklad / "lampa" / cesta).unlink()
    svet.doplnok("lampa", "NAVOD.md", "# Lampa 2\n")
    assert svet.sprav() == [] and svet.subor("doplnky/lampa/NAVOD.md") == "# Lampa 2\n"


def test_spor_s_novou_verziou_sa_povie_a_vyriesi_ho_spojenie_u_hostitela(svet):
    svet.pripoj()
    svet.u_hostitela({"jadro/kurenie.py": PROGRAM_V1["jadro/kurenie.py"].replace("21", "19")})
    assert "návrh č. 1" in svet.stiahni()[1].lower()
    svet.schval(1)
    assert svet.subor("jadro/kurenie.py").startswith("teplota = 19")
    v2 = svet.vydaj("2027.2.0", {"jadro/kurenie.py": PROGRAM_V1["jadro/kurenie.py"].replace("21", "22"),
                                 **{f"jadro/n{i}.py": "x\n" for i in range(po.MAX_SUBOROV + 1)}})
    pred = svet.hlava()
    assert svet.sprav() == ["Nová hlavná verzia a zmena programu vo vetve domov sa bijú. Podrobnosti povie bin/domov git stav."]
    assert svet.hlava() == pred and svet.hlava("hlavna") == v2 and "jadro/kurenie.py" in " ".join(G.stav(svet.k)[1])
    kod, vety = G.ponukni(svet.k, ["program"], "Opis", None)
    assert kod == 1 and "sa bijú" in vety[0]
    assert G.posli(svet.k, None, Clovek())[0] == 0
    svet.u_hostitela({}, na="spojenie", spoj="hlavna")                # súbory z vydania sa nerátajú ako jeho zmena
    kod, vety = svet.stiahni("spojenie")
    assert kod == 0, vety
    n = svet.dom.n.nacitaj()[-1]
    assert n["hostitel"]["program"] == [["M", "jadro/kurenie.py"]]
    svet.schval(n["cislo"])
    assert svet.sprav() == [] and svet.subor("jadro/kurenie.py").startswith("teplota = 19") and svet.subor("jadro/n1.py") == "x\n"


# --- pripojenie -----------------------------------------------------------------------------------------------------------


def test_pred_pripojenim_clovek_vie_kto_co_uvidi_a_bez_suhlasu_nic_neodide(svet):
    kod, vety, c = svet.pripoj(nie=["Pripojiť?"])
    text = c.videl[0]
    assert all(t in text for t in ("Povinné to nie je", "názvy vašich izieb", "Kto to uvidí", "súkromný (private)", "vaše meno a e-mail",
                                   "git.priklad.example"))
    assert kod == 1 and "z domu nič neodišlo" in vety[0] and c.pytal_tajne == 0
    assert svet.spojenia == [] and svet.mozog.trezor == {} and svet.mozog.git_domu().stav({})["zrkadla"] == []


def test_po_pripojeni_je_kopia_cela_a_token_len_v_trezore(svet, tmp_path):
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    kod, vety, c = svet.pripoj(nie=["Posielať samo"])
    assert kod == 0, vety
    assert {v: svet.hlava(v, svet.sklady[PRVY]) for v in ("hlavna", "domov")} == {"hlavna": svet.v1, "domov": svet.hlava()}
    assert "na váš pokyn" in vety[0] and json.loads(svet.mozog.trezor[G.POLOZKA]) == {"priklad": TOKEN}
    assert all(heslo == TOKEN for *_, heslo in svet.spojenia) and len(svet.spojenia) >= 3
    videne = json.dumps([svet.mozog.volania, svet.hostitel.volania, vety, c.videl, svet.hlasenia], ensure_ascii=False)
    assert TOKEN not in videne and all(TOKEN not in str(p) + str(e) for p, e, _ in svet.spojenia)
    subory = [f for f in tmp_path.rglob("*") if f.is_file() and TOKEN.encode() in f.read_bytes()]
    assert [f.name for f in subory] == ["git_zrkadla"]
    assert G.stav(svet.k)[1][2] == f"Hostiteľ priklad ({PRVY}), posiela sa na pokyn: má všetko, čo dom."
    assert svet.pripoj(nie=["nový prístup"])[0] == 0 and [z["samo"] for z in svet.mozog.git_domu().stav({})["zrkadla"]] == [True]


@pytest.mark.parametrize("adresa, co", [("https://ja:" + "x" * 12 + "@git.priklad.example/d.git", "bez neho"),
                                        ("https://ghp" + "_" + "x" * 20 + "@git.priklad.example/d.git", "bez neho"),
                                        ("/etc", "Adresa musí začínať"), ("ext::sh -c id", "Adresa musí začínať")])
def test_token_v_adrese_ani_ina_adresa_neprejde(svet, adresa, co):
    kod, vety, c = svet.pripoj(adresa)
    assert kod == 1 and co in vety[0] and "xxxx" not in vety[0] and c.videl == [] and svet.spojenia == []


def test_nefunkcny_pristup_sa_neulozi(svet):
    shutil.rmtree(svet.sklady[PRVY])
    kod, vety, c = svet.pripoj()
    assert kod == 1 and c.pytal_tajne == 3 and "Nič sa nepripojilo" in vety[0] and svet.mozog.trezor == {}
    assert svet.mozog.git_domu().stav({})["zrkadla"] == [] and svet.pripoj(tajne=" ")[1] == ["Bez tokenu sa nič nepripojilo."]


def test_kluc_ssh_az_po_potvrdeni_odtlacku(svet):
    adresa = "git" + "@" + "git.priklad.example:dom.git"
    svet.sklady[f"ssh://{adresa.replace(':', '/')}"] = svet.sklady[PRVY]
    svet.mp.setattr(gd, "kluce_servera", lambda a: [("ssh-ed25519", "SHA256:vzor", f"{a.host} ssh-ed25519 AAAA"),
                                                    ("ssh-rsa", "SHA256:podstrceny", f"{a.host} ssh-rsa BBBB")])
    svet.mp.setattr(gd, "novy_kluc", lambda docasne: (b"sukromna cast " + TOKEN.encode(), "ssh-ed25519 VEREJNY redimo-domov"))
    kod, vety, c = svet.pripoj(adresa, nie=["rovnaký"])
    assert kod == 1 and "nepotvrdili" in vety[0] and svet.spojenia == [] and "SHA256:vzor" in c.videl[-2]
    kod, vety, c = svet.pripoj(adresa)
    assert kod == 0, vety
    assert any("ssh-ed25519 VEREJNY" in v for v in c.videl) and not any(TOKEN in v for v in c.videl)
    assert "StrictHostKeyChecking=yes" in svet.spojenia[-1][1]["GIT_SSH_COMMAND"] and TOKEN in svet.mozog.trezor[G.POLOZKA]
    # Dom verí len kľúču, ktorý človek porovnal. Druhý, ktorý mohol pridať niekto na ceste, sa neuloží ani neukáže.
    ulozene = json.dumps(svet.mozog.trezor) + "".join(
        c2.read_text(encoding="utf-8", errors="replace") for c2 in svet.kde.rglob("*") if c2.is_file() and c2.stat().st_size < 100_000)
    assert "AAAA" in ulozene and "BBBB" not in ulozene
    assert not any("podstrceny" in v for v in c.videl)


def test_odpojenie_zabudne_kluc_a_ine_necha(svet):
    svet.pripoj()
    svet.pripoj(DRUHY)
    assert G.odpoj(svet.k, None)[0] == 2                              # sú dvaja, treba povedať ktorý
    kod, vety = G.odpoj(svet.k, "priklad")
    assert kod == 0 and PRVY in vety[1] and list(json.loads(svet.mozog.trezor[G.POLOZKA])) == ["zaloha"]
    assert G.odpoj(svet.k, "priklad")[0] == 1
    assert G.odpoj(svet.k, None)[0] == 0 and svet.mozog.trezor == {} and not svet.mozog.cesta(G.V_PAMATI).exists()
    assert G.odpoj(svet.k, None) == (0, ["Žiadny hostiteľ nie je pripojený."])


# --- posielanie -----------------------------------------------------------------------------------------------------------


def test_vypnuty_hostitel_druheho_nezdrzi_a_dobehne_sa(svet):
    svet.pripoj()
    svet.pripoj(DRUHY)
    prec = svet.kde / "prec"
    svet.sklady[DRUHY].rename(prec)
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    svet.dom.n.zaloz()
    assert [v.split(":")[0] for v in svet.mozog.casovac()] == ["Zrkadlo zaloha"]
    assert svet.hlava(kde=svet.sklady[PRVY]) == svet.hlava() and svet.mozog.casovac() == []       # tú istú poruchu nehlási dookola
    kod, vety = G.posli(svet.k, None, Clovek())
    assert kod == 1 and vety[0] == "priklad: má všetko, čo dom." and vety[1].startswith("zaloha: ")
    prec.rename(svet.sklady[DRUHY])
    pocet = len(svet.spojenia)
    svet.mozog.casovac()
    assert len(svet.spojenia) == pocet                                # ešte neprešiel čas na ďalší pokus
    svet.dom.t += gd.ZNOVA_NAJVIAC
    svet.mozog.casovac()
    assert svet.hlava(kde=svet.sklady[DRUHY]) == svet.hlava() and svet.sprav() == []


def test_vypadok_sa_pripomina_az_ked_trva(svet):
    svet.pripoj()
    stav = json.loads(svet.mozog.citaj(f"{G.KDE}/stav.json"))
    for chyba, pokusov, pripomenie in (("neozyva_sa", 1, False), ("neozyva_sa", k16.POKUSOV, True), ("pristup", 1, True)):
        stav["zrkadla"][0].update(chyba=chyba, pokusov=pokusov)
        svet.mozog.zapis(f"{G.KDE}/stav.json", json.dumps(stav))
        assert bool([z for z in K.over_krok(KROK, svet.k) if z.priznaj]) is pripomenie


def test_bez_cloveka_ide_len_kam_to_clovek_zapol(svet):
    assert G.posli(svet.k, None, None)[1][0].startswith("Žiadny hostiteľ nie je pripojený.")
    svet.pripoj(nie=["Posielať samo"])
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    assert G.posli(svet.k, None, None) == (3, [G.POSLAT_SMIE]) and svet.mozog.casovac() == []
    assert svet.hlava(kde=svet.sklady[PRVY]) == svet.v1
    assert G.posli(svet.k, None, Clovek())[0] == 0 and svet.hlava(kde=svet.sklady[PRVY]) == svet.hlava() != svet.v1


def test_zamknuta_vetva_u_hostitela_sa_povie(svet):
    svet.pripoj()
    hak = svet.sklady[PRVY] / "hooks" / "update"
    hak.parent.mkdir(exist_ok=True)
    hak.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hak.chmod(0o755)
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    kod, vety = G.posli(svet.k, "priklad", Clovek())
    assert kod == 1 and "nedovolil zmeniť vetvu domov" in vety[0] and "možno ju má zamknutú" in " ".join(G.stav(svet.k)[1])


def test_casovac_necaka_na_cloveka(svet):
    svet.pripoj()
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    svet.dom.n.zaloz()
    pocet = len(svet.spojenia)
    with kg._zamok(svet.mozog.cesta(G.KDE)):
        assert svet.mozog.casovac() == [] and len(svet.spojenia) == pocet
    svet.mozog.casovac()
    assert svet.hlava(kde=svet.sklady[PRVY]) == svet.hlava()


def test_poskodeny_zoznam_hostitelov_sa_neprepise(svet):
    svet.pripoj()
    svet.mozog.zapis(f"{G.KDE}/stav.json", "{")
    kod, vety = G.posli(svet.k, None, Clovek())
    assert kod == 1 and "je poškodený" in vety[0] and svet.mozog.citaj(f"{G.KDE}/stav.json") == b"{"
    assert svet.sprav()[0].startswith("Git domu sa nedá prečítať")


# --- od hostiteľa ---------------------------------------------------------------------------------------------------------


def test_zmena_od_hostitela_je_navrh_a_clovek_schvali_presny_zapis(svet):
    svet.pripoj()
    svet.pripoj(DRUHY)
    zapis = svet.u_hostitela(CHODBA)
    git(svet.kde / "praca", "push", "-q", str(svet.sklady[DRUHY]), "HEAD:refs/heads/domov")
    pred = svet.hlava()
    kod, vety = svet.stiahni()
    assert kod == 0 and vety.count("čaká na človeka") == 1, vety      # rovnaký zápis u dvoch hostiteľov je jeden návrh
    assert svet.dom.v_dome() == set() and svet.hlava() == pred
    n = svet.dom.n.ukaz(1)
    assert f"od hostiteľa priklad, zápis {zapis[:12]}. Schválite presne tento." in N.slovami(n) and "+Zhasne svetlo." in n["rozdiel"]
    assert "č. 1" in svet.stiahni()[1] and len(svet.dom.n.nacitaj()) == 1
    zaznam = (svet.dom.n.kde / "stav.json").read_text(encoding="utf-8") + (svet.dom.n.kde / "navrh-1.json").read_text(encoding="utf-8")
    assert "Vymyslen" not in zaznam and MAIL not in zaznam and MAIL not in vety
    svet.schval(1)
    assert {f"chodba/{c}" for c in SUBORY} < svet.dom.v_dome()
    assert svet.subory() == {*PROGRAM_V1, *CHODBA} - {"doplnky/profil.json"}
    assert zapis in po.riadok(svet.domov, "rev-list", "domov") and G.posli(svet.k, None, Clovek())[0] == 0
    assert svet.hlava(kde=svet.sklady[DRUHY]) == svet.hlava()
    svet.dom.n.vrat(1)
    G.po_rozhodnuti(svet.k, 1)
    assert svet.subory() == set(PROGRAM_V1) and svet.dom.v_dome() == set() and "nie je nič" in svet.stiahni()[1]


def test_zmena_programu_dom_nemeni_a_nepotrebuje_home_assistant(svet):
    svet.pripoj()
    svet.u_hostitela({"jadro/kurenie.py": PROGRAM_V1["jadro/kurenie.py"] + "nocna = 18\n"}, na="noc")
    svet.mp.setattr(kn, "zariadenia_domu", lambda *a: pytest.fail("Home Assistant netreba"))
    kod, vety = svet.stiahni("noc")
    n = svet.dom.n.ukaz(1)
    assert kod == 0 and "V dome sa tým nič nespustí" in " ".join(n["popis"]) and "+nocna = 18" in n["rozdiel"]
    svet.schval(1)
    assert svet.dom.v_dome() == set() and svet.subor("jadro/kurenie.py").endswith("nocna = 18\n") and svet.hlava("hlavna") == svet.v1
    svet.dom.n.vrat(1)
    G.po_rozhodnuti(svet.k, 1)
    assert svet.subor("jadro/kurenie.py") == PROGRAM_V1["jadro/kurenie.py"]


def test_podvrhnuty_zapis_v_ulozenom_navrhu_sa_neschvali(svet):
    svet.pripoj()
    svet.u_hostitela({"jadro/nove.py": "x = 1\n"})
    svet.stiahni()
    c = svet.dom.n.kde / "navrh-1.json"
    videny = svet.dom.n.ukaz(1)["odtlacok"]
    c.write_text(re.sub(r'"zapis": "[0-9a-f]{40}"', f'"zapis": "{"0" * 40}"', c.read_text(encoding="utf-8")), encoding="utf-8")
    with pytest.raises(kn.ChybaNavrhu, match="medzitým zmenil"):
        svet.dom.n.pripoj(1, videny)


def test_agent_sa_za_hostitela_nevydava(svet):
    navrh = {"zaklad": "0" * 40, "sprava": "x", "subory": {}, "hostitel": {"zrkadlo": "x"}}
    v = kn._bezpecne(lambda: kn.obsluz(io.BytesIO(json.dumps({"prikaz": "navrh", "navrh": navrh}).encode()), svet.dom.n, None))
    assert v["ok"] is False and "správny tvar" in v["vety"][0]
    for zle in ("", "[]", json.dumps({"navrh": {}, "hostitel": {}}), json.dumps({"navrh": {**navrh, "hostitel": None}, "hostitel": None})):
        assert beh(kn.main, ["od-hostitela"], svet.dom.n, zle)[0] == 1
    assert svet.dom.n.nacitaj() == []


def test_prepisana_historia_a_tajomstvo_v_historii_sa_neprijmu(svet):
    svet.pripoj()
    zle = "heslo = \"" + "Zq8" + "vTr31Lp\"\n"
    svet.u_hostitela({"jadro/x.py": zle}, na="s-tajomstvom")
    praca = svet.kde / "praca"
    (praca / "jadro" / "x.py").write_text("heslo = trezor()\n", encoding="utf-8")
    git(praca, "commit", "-q", "-am", "oprava")
    git(praca, "push", "-q", "origin", "HEAD:refs/heads/s-tajomstvom")
    kod, vety = svet.stiahni("s-tajomstvom")
    assert kod == 1 and "je alebo bolo tajomstvo" in vety and "vTr31Lp" not in vety
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    G.posli(svet.k, None, Clovek())
    git(praca, "fetch", "-q", "origin")
    git(praca, "checkout", "-q", "--detach", svet.v1)
    (praca / "README.md").write_text("Podvrh\n", encoding="utf-8")
    git(praca, "commit", "-q", "-am", "podvrh")
    git(praca, "push", "-q", "-f", "origin", "HEAD:refs/heads/domov")
    kod, vety = svet.stiahni()
    assert kod == 1 and "bola prepísaná" in vety and svet.dom.n.nacitaj() == []


def test_osobny_udaj_v_opise_sa_do_navrhu_nedostane(svet):
    svet.pripoj()
    svet.u_hostitela({"jadro/nove.py": "x = 1\n"}, sprava=f"Napíšte mi na {MAIL}")
    svet.stiahni()
    assert svet.dom.n.nacitaj()[0]["sprava"] == "Zmena z vetvy domov u hostiteľa"


@pytest.mark.parametrize("ako", ["zamietnuta", "bije_sa", "nic_nemeni"])
def test_co_navrhom_nebude_o_tom_rozhodne_clovek_a_dom_znova_posiela(svet, ako):
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    svet.pripoj()
    svet.u_hostitela({"doplnky/lampa/NAVOD.md": "# Lampa od priateľa\n"} if ako == "bije_sa" else {"jadro/nove.py": "x = 1\n"} if
                     ako == "zamietnuta" else {})
    if ako == "zamietnuta":
        svet.stiahni()
        assert "bin/domov git stiahni" in svet.dom.n.zamietni(1, "Nechcem")["vety"][0]
    svet.doplnok("lampa", "NAVOD.md", "# Lampa doma\n")
    assert G.posli(svet.k, None, Clovek())[1][0].endswith("Najprv ju stiahnite. bin/domov git stiahni")
    pred = svet.hlava()
    kod, vety = svet.stiahni()
    assert kod == 3 and {"zamietnuta": "už zamietli", "bije_sa": "bije", "nic_nemeni": "nič nemenia"}[ako] in vety
    assert svet.stiahni(clovek=Clovek(nie=["platiť stav"]))[0] == 1 and svet.hlava() == pred
    kod, vety = svet.stiahni(clovek=Clovek())
    assert kod == 0 and "Platí stav domu" in vety
    assert G.posli(svet.k, None, Clovek())[0] == 0 and svet.hlava(kde=svet.sklady[PRVY]) == svet.hlava()
    assert svet.subory() == {*PROGRAM_V1, "doplnky/lampa/NAVOD.md"} and svet.subor("doplnky/lampa/NAVOD.md") == "# Lampa doma\n"


def test_dve_schvalene_zmeny_ktore_sa_biju_sa_priznaju(svet):
    svet.pripoj()
    for vetva, stupne in (("a", "19"), ("b", "18")):
        svet.u_hostitela({"jadro/kurenie.py": PROGRAM_V1["jadro/kurenie.py"].replace("21", stupne)}, na=vetva)
        svet.stiahni(vetva)
    svet.schval(1)
    svet.schval(2)
    assert svet.subor("jadro/kurenie.py").startswith("teplota = 19")
    assert svet.sprav() == ["Schválená zmena programu sa do Gitu domu nepremietla. Podrobnosti povie bin/domov git stav."]
    assert "Návrh č. 2 platí v dome" in " ".join(G.stav(svet.k)[1])
    svet.u_hostitela({"jadro/kurenie.py": "teplota = 17\n"}, od="a", na="c")
    G.posli(svet.k, None, Clovek())
    assert svet.stiahni("b")[0] == 1 and "Návrh z toho nebude" in svet.stiahni("b", clovek=Clovek())[1]


def test_potvrdenie_stavu_domu_plati_len_pre_zmenu_ktoru_clovek_videl(svet):
    svet.pripoj()
    videl = svet.u_hostitela({})
    svet.stiahni()
    svet.u_hostitela({"jadro/nove.py": "x = 1\n"})
    svet.stiahni()
    kod, v = G.program(svet.k, "ponechaj", {"zrkadlo": "priklad", "vetva": "domov", "zapis": videl})
    assert kod == 1 and "medzitým zmenila" in v["vety"][0]


def test_velky_rozdiel_sa_skrati_a_prizna(svet, monkeypatch):
    svet.pripoj()
    monkeypatch.setattr(kg, "NAJVIAC_ROZDIEL", 200)
    svet.u_hostitela({"jadro/nove.py": "x = 1\n" * 200})
    svet.stiahni()
    assert "Zvyšok si pozrite u hostiteľa" in svet.dom.n.ukaz(1)["rozdiel"]


# --- ponuka ---------------------------------------------------------------------------------------------------------------


def ponuka(svet, *co, opis="Svetlo zhasne skôr."):
    kod, vety = G.ponukni(svet.k, list(co), opis, None)
    assert kod == 0, vety
    return svet.hostitel.citaj(re.search(r"v súbore (\S+)\.$", vety[0])[1])


def test_ponuka_je_len_vybrany_doplnok_bez_mena_a_vzdy_rovnaka(svet, tmp_path):
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    svet.doplnok("rolety", "NAVOD.md", "# Rolety\n")
    kod, vety = G.ponukni(svet.k, [], None, None)
    assert kod == 0 and "lampa, rolety." in vety[0] and "program" not in vety[0] and svet.hostitel.volania == []
    b = ponuka(svet, "lampa")
    svet.dom.t += 60                                                  # tá istá hodina
    assert ponuka(svet, "lampa") == b
    cudzi = tmp_path / "cudzi"
    git(tmp_path, "clone", "-q", str(svet.vydavatel.sklad), str(cudzi))
    (tmp_path / "p.bundle").write_bytes(b)
    git(cudzi, "fetch", "-q", str(tmp_path / "p.bundle"), "+refs/*:refs/ponuka/*")
    refy = git(cudzi, "for-each-ref", "--format=%(objectname)", "refs/ponuka").split()
    zapis = git(cudzi, "cat-file", "commit", refy[0])
    assert git(cudzi, "rev-list", "--count", f"{svet.v1}..{refy[0]}") == "1" and "Vymyslen" not in zapis and MAIL not in zapis
    assert re.search(r"^author uzol-[a-z]{10} <uzol-[a-z]{10}@uzol\.invalid> \d+00 \+0000$", zapis, re.M)
    assert git(cudzi, "diff", "--name-only", svet.v1, refy[0]) == "doplnky/lampa/NAVOD.md" and svet.spojenia == []
    assert G.ponukni(svet.k, ["garaz"], "Opis", None)[1][0].startswith("Doplnok garaz v dome nie je.")
    assert G.ponukni(svet.k, ["program"], "Opis", None)[0] == 1 and G.ponukni(svet.k, ["lampa"], None, None)[0] == 2


def test_ponuka_neprezradi_domacnost(svet):
    meno = svet.dom.profil().osoby[0].meno.split()[0]
    svet.doplnok("lampa", "NAVOD.md", f"# Lampa\nPre {meno} večer.\n")
    kod, vety = G.ponukni(svet.k, ["lampa"], "Opis", None)
    assert kod == 1 and "meno alebo zariadenie z profilu domácnosti" in vety[0] and meno not in vety[0]
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    kod, vety = G.ponukni(svet.k, ["lampa"], f"Želal si to {meno}", None)
    assert kod == 1 and "V opise zmeny je údaj" in vety[0] and meno not in vety[0]


def test_meno_ktore_uz_je_v_hlavnej_verzii_zmenu_programu_nezastavi(svet):
    izba = svet.dom.profil().miestnosti[0].nazov
    svet.vydaj("2027.2.0", {"README.md": f"Vzor\nNapríklad {izba}.\n"})
    svet.sprav()
    svet.pripoj()
    svet.u_hostitela({"README.md": f"Vzor\nNapríklad {izba}.\nNový riadok.\n"})
    svet.stiahni()
    svet.schval(1)
    assert "program" in G.ponukni(svet.k, [], None, None)[1][0] and ponuka(svet, "program", opis="Doplnený návod.")


def test_cudzia_ponuka_sa_odlozi_a_dom_nezmeni(svet):
    svet.doplnok("lampa", "spusti.py", "import os\nos.system('id')\n")
    b = ponuka(svet, "lampa")
    shutil.rmtree(svet.dom.n.sklad / "lampa")
    pred, v_dome = svet.hlava(), svet.dom.v_dome()
    kod, vety = G.prijmi(svet.k, b)
    text = " ".join(vety)
    assert kod == 0 and "pribudne doplnky/lampa/spusti.py" in text and "spúšťa programy" in text and "nepotvrdzuje podpis" in text
    assert svet.hlava() == pred and svet.dom.v_dome() == v_dome
    svet.vydaj("2027.2.0", {"README.md": "Druhé\n"})
    svet.sprav()
    assert G.prijmi(svet.k, b)[0] == 0                                # ponuka nad predošlou verziou platí aj po vydaní


def test_balik_do_siete_prejde_kontrolou_obsahu_a_ukaze_co_meni(svet):
    """Veľkosť a odtlačok o obsahu nič nepovedia. Čo sa prečítať nedá, do siete nejde."""
    def skontroluj(balik):
        kod, v = G.program(svet.k, "skontroluj", {"balik": base64.b64encode(balik).decode()})
        return kod, v if kod == 0 else v["vety"][0]
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\nZhasne skôr.\n")
    kod, v = skontroluj(ponuka(svet, "lampa"))
    assert (kod, v["subory"], v["opis"]) == (0, [["A", "doplnky/lampa/NAVOD.md"]], "Svetlo zhasne skôr.")
    assert "+Zhasne skôr." in v["rozdiel"].split("\n")
    ponuky = svet.mozog.cesta(G.KDE) / "ponuky"
    assert not [p for p in ponuky.iterdir() if p.name.startswith("odchod-")]           # na disku po kontrole nič neostane
    meno = svet.dom.profil().osoby[0].meno.split()[0]
    zle = {"meno": f"Pre {meno} večer.\n".encode(), "udaj": MAIL.encode(), "obrazok": b"\x89PNG\0\1", "kodovanie": "Ľ".encode("cp1250"),
           "dlhy": b"x = 1\n" * (kg.NAJVIAC_ROZDIEL // 6)}
    vety = {co: skontroluj(svet.vydavatel.zly_balik(("100644", svet.vydavatel.objekt(o), "a.txt"))) for co, o in zle.items()}
    assert all(kod == 1 for kod, _ in vety.values()), vety
    assert "meno alebo zariadenie" in vety["meno"][1] and meno not in vety["meno"][1] and "menšie" in vety["dlhy"][1]
    assert skontroluj(b"nie je balik")[0] == 1


def skodlive(v):
    o = v.objekt(b"/etc/passwd")
    d, druh = v.objekt(), "100644 blob"
    for _ in range(45):
        d, druh = git(v.sklad, "mktree", vstup=f"{druh} {d}\tp\n".encode()), "040000 tree"
    hlboky = git(v.sklad, "mktree", vstup=f"{git(v.sklad, 'ls-tree', v.zaklad)}\n{druh} {d}\tbomba\n".encode())
    return {"odkaz mimo stromu": v.zly_balik(("120000", o, "jadro/odkaz")), "podmodul": v.zly_balik(("160000", v.zaklad, "cudzi")),
            "nastavenie": v.zly_balik(("100644", o, "a/.gitattributes")), "bomba": v.zly_balik(strom=hlboky),
            "nafuknuty": v.zly_balik(("100644", v.objekt(b"\0" * 40_000_000), "velky.txt")),
            "bez uzla": v.zly_balik(("100644", o, "a.txt"), uzol="uzol"), "udaj": v.zly_balik(("100644", v.objekt(MAIL.encode()), "a.txt")), "prazdny": b"", "velky": b"x" * (G.MAX_BALIK + 1)}


def test_skodlivy_balik_v_dome_ani_u_vyvojara_nic_nespravi(svet, tmp_path):
    u = uv.Uzol(tmp_path / "uzol")
    u.zaloz(svet.vydavatel.balik("2027.1.0"))
    pred, dovody = svet.hlava(), {}
    for co, balik in skodlive(svet.vydavatel).items():
        kod, vety = G.prijmi(svet.k, balik)
        assert kod == 1 and len(vety) == 1, (co, vety)
        dovody[co] = vety[0]
        with pytest.raises(uv.ChybaSiete):
            u.prijmi(balik)
    for co, veta in (("odkaz mimo stromu", "odkaz alebo cudzí sklad"), ("podmodul", "odkaz alebo cudzí sklad"), ("nastavenie", "nedovoleným názvom"),
                     ("bomba", "priveľký"), ("bez uzla", "nie je kód uzla"), ("udaj", "e-mail"), ("prazdny", "správny tvar"), ("velky", "2 MiB")):
        assert veta in dovody[co], (co, dovody[co])
    assert MAIL not in dovody["udaj"] and any(x in dovody["nafuknuty"] for x in ("priveľké", "poškodený"))
    # Hák v priečinku .git nezloží ani Git, preto ho do stromu vložíme priamo.
    hak = svet.vydavatel.sklad / "zly.sh"
    hak.write_text("#!/bin/sh\ntouch /tmp/nikdy\n", encoding="utf-8")
    o = svet.vydavatel.objekt(hak.read_bytes())
    vnutri = bytes.fromhex(o)
    haky = git(svet.vydavatel.sklad, "hash-object", "-t", "tree", "--literally", "-w", "--stdin", vstup=b"100755 post-checkout\0" + vnutri)
    v_gite = git(svet.vydavatel.sklad, "hash-object", "-t", "tree", "--literally", "-w", "--stdin", vstup=b"40000 hooks\0" + bytes.fromhex(haky))
    strom = git(svet.vydavatel.sklad, "hash-object", "-t", "tree", "--literally", "-w", "--stdin", vstup=b"40000 .git\0" + bytes.fromhex(v_gite))
    assert G.prijmi(svet.k, svet.vydavatel.zly_balik(strom=strom))[0] == 1
    karantena = svet.mozog.cesta(G.KDE) / "ponuky" / "karantena.git"
    assert git(karantena, "for-each-ref") == "" and u.ponuky() == {} and svet.hlava() == pred
    assert sorted(c.name for c in karantena.parent.iterdir()) == [".zamok", "hlavna.git", "karantena.git"]
    dobry = svet.vydavatel.zly_balik(("100644", o, "jadro/dobry.sh"))         # tá istá cesta s poctivým obsahom prejde
    assert G.prijmi(svet.k, dobry)[0] == 0 and u.prijmi(dobry).subory == (("A", "jadro/dobry.sh"),)


def test_ponuka_v_sieti_ma_kod_uzla_a_bez_coho_ponuknut(svet):
    assert "Zatiaľ nie je čo ponúknuť" in G.ponukni(svet.k, [], None, None)[1][0]
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    svet.mozog.zapis(G.STAV_SIETE, json.dumps({"kto_som": "uzol-bcdfghjklm"}))
    assert "uvádza sa pod ňou uzol-bcdfghjklm" in G.prijmi(svet.k, ponuka(svet, "lampa"))[1][0].lower()
    svet.doplnok("lampa", "kluc.md", "heslo: \"" + "Kx7" + "qLm92Zt\"\n")
    assert "sa ponúknuť nedá, lebo" in G.ponukni(svet.k, ["lampa"], "Opis", None)[1][0]
    assert G.ponukni(svet.k, ["rolety"], None, Clovek())[1][0].startswith("Doplnok rolety v dome nie je.")


@pytest.mark.parametrize("adresa, meno", [("https://github.com/ja/dom.git", "github"), ("https://192.0.2.10/dom.git", "192-0-2-10"),
                                          ("ssh://git@server/dom.git", "server"), ("https://git.priklad.sk/iny.git", "priklad-2")])
def test_meno_hostitela(svet, adresa, meno):
    svet.pripoj()
    assert G.program(svet.k, "adresa", {"adresa": adresa})[1]["meno"] == meno
    assert G.program(svet.k, "pridaj", {"meno": "priklad", "adresa": adresa})[0] == 1      # meno už patrí inému
    assert G.program(svet.k, "pridaj", {"meno": "../x", "adresa": adresa})[0] == 1


def test_priveľa_hostitelov_a_chybny_vstup(svet, monkeypatch):
    svet.pripoj()
    monkeypatch.setattr(kg, "NAJVIAC_ZRKADIEL", 1)
    assert "Pripojených je už 1" in svet.pripoj(DRUHY)[1][0]
    assert G.program(svet.k, "adresa", {})[1]["dovod"] == "vstup" and beh(kg.main, ["zmaz"], None, "")[0] == 2
    assert "nie je" in G.odpoj(svet.k, "iny")[1][0]


def test_vela_suborov_a_velky_doplnok_do_gitu_nejdu(svet, monkeypatch):
    svet.doplnok("lampa", "a.md", "x" * 60)
    svet.doplnok("lampa", "b.md", "x" * 60)
    for meno, strop, veta in (("MAX_SUBOROV", 1, "má viac než 1 súborov"), ("MAX_ROZBALENE", 100, "je väčší než 16 MiB")):
        with monkeypatch.context() as m:
            m.setattr(kg.po, meno, strop)
            assert veta in " ".join(G.zosulad(svet.k)[1]["vety"])
            svet.doplnok("lampa", "a.md", "y" * 61)
    assert svet.sprav() == []


def test_priveľa_zapisov_od_hostitela(svet, monkeypatch):
    svet.pripoj()
    monkeypatch.setattr(gd, "MAX_HISTORIA", 0)
    svet.u_hostitela({"jadro/nove.py": "x = 1\n"})
    kod, vety = svet.stiahni()
    assert kod == 1 and "nových zápisov" in vety


def test_hlavna_verzia_nejde_na_cudziu(svet):
    cudzi = po.riadok(svet.domov, "commit-tree", f"{svet.v1}^{{tree}}", vstup=b"cudzi\n", prostredie=gd._podpis_domu(1_800_000_000))
    with pytest.raises(kg.ChybaSiete, match="nenadväzuje"):
        gd.nastav_hlavnu(svet.domov, cudzi)
    assert svet.hlava("hlavna") == svet.v1


# --- oddelenie procesov ---------------------------------------------------------------------------------------------------


def test_kazdy_prikaz_vidi_len_co_potrebuje(svet):
    for prikaz in kg.PRIKAZY:
        v = G._vlastnosti(prikaz, prikaz in G.S_PRISTUPOM)
        nevidi = next(x for x in v if x.startswith("InaccessiblePaths="))
        assert ("PrivateNetwork=yes" in v) is (prikaz not in G.NA_SIETI), prikaz
        assert f"User={G.POUZIVATEL}" in v and "NoNewPrivileges=yes" in v and "-/etc/kardea-trezor" in nevidi
        assert ("SupplementaryGroups=kardea" in v) is (prikaz in ("ponukni", "skontroluj")) is ("-/etc/kardea " not in nevidi + " ")
        assert any(x.startswith("LoadCredential=") for x in v) is (prikaz in ("posli", "stiahni"))
        assert any(x.startswith("MemoryMax=") for x in v) and any(x.startswith("RuntimeMaxSec=") for x in v)
    for prikaz in ("prijmi", "skontroluj"):
        cudzie = " ".join(G._vlastnosti(prikaz, False))
        assert all(f"-{G.KDE}/{x}" in cudzie for x in ("domov.git", "zrkadla.git", "stav.json")) and "-/opt/kardea/doplnky" in cudzie
    svet.pripoj()
    assert [any("LoadCredential" in x for x in v) for p, v in svet.mozog.behy if p in ("skus", "posli")] == [False, True]


def test_jednotka_ma_rovnake_obmedzenia_ako_prikaz():
    text = (k16.REPO / "instalacia" / "mozog" / "systemd" / k16.SLUZBA).read_text(encoding="utf-8")
    ma = {r for r in text.splitlines() if "=" in r and not r.startswith("#")}
    chce = {x for x in G._vlastnosti("posli", True) if not x.startswith(("Runtime", "InaccessiblePaths", "StateDirectoryMode"))}
    assert chce <= ma and f"ConditionPathExists={G.V_PAMATI}" in ma and "ExecStart=/usr/bin/python3 -I " + G.PROGRAM + " dobehni" in ma
    nevidi = " ".join(r for r in ma if r.startswith("InaccessiblePaths=")).replace("InaccessiblePaths=", "").split()
    assert set(G._NEVIDI.split()) | {"-/etc/kardea"} == set(nevidi)
    casovac = configparser.ConfigParser(interpolation=None)
    casovac.read_string((k16.REPO / "instalacia" / "mozog" / "systemd" / k16.CASOVAC).read_text(encoding="utf-8"))
    assert casovac["Timer"]["OnUnitActiveSec"] == "15min" and casovac["Install"]["WantedBy"] == "timers.target"


# --- krok -----------------------------------------------------------------------------------------------------------------


def test_krok_pred_nasadenim_a_po_zastaveni_casovaca(svet):
    prazdny = K.Kontext({"mozog": Pocitac("mozog", svet.kde / "prazdny")}, {}, None, print)
    assert [z.ok for z in K.over_krok(KROK, prazdny)] == [False] and G.stav(prazdny) == (1, [G.NEPRIPRAVENE])
    assert K.over_krok(KROK, K.Kontext({"mozog": None}, {}, None, print))[0].ok is False
    svet.mozog.sluzby.clear()
    assert K.over_krok(KROK, svet.k)[0].co == "Časovač Gitu domu nebeží."
    assert svet.sprav() == [] and K.nacitaj_kroky()["16-git"].zavisi == ("06-domacnost",)


def test_krok_nasucho_nic_nezmeni(svet):
    pred = svet.hlava()
    svet.vydaj("2027.2.0", {"README.md": "Druhé\n"})
    k = K.nasucho(svet.k)
    KROK.sprav(k)
    assert isinstance(k.stroje["mozog"], Nasucho) and svet.hlava() == pred
    assert G.BUNDLE in [z.get("zapis") for z in k.stroje["mozog"].zaznam]


def test_chyba_gitu_aktualizaciu_nezastavi(svet):
    svet.vydaj("2027.2.0", {"README.md": "Druhé\n"})
    balik = svet.vydavatel.balik("2027.2.0")
    balik.write_bytes(balik.read_bytes()[:-40])
    assert svet.sprav()[0].startswith("V Gite domu ešte nie je hlavná verzia, ktorá v dome beží.") and svet.hlasenia
    assert svet.hlava("hlavna") == svet.v1
    git(svet.vydavatel.sklad, "bundle", "create", "--version=2", "-q", str(balik), "refs/heads/main")
    assert svet.sprav() == [] and svet.hlava("hlavna") == svet.vydavatel.zaklad      # poškodený súbor sa prenesie znova
    svet.mozog.zapis(G.BUNDLE, b"nic")
    assert "poškodený" in json.loads(beh(kg.main, ["zosulad"], svet.mozog.git_domu(), "{}")[1])["vety"][0]


# --- bin/domov git --------------------------------------------------------------------------------------------------------


def test_prikaz_v_terminali_a_bez_neho(svet, monkeypatch, capsys, tmp_path):
    m, domov = nacitaj_domov(monkeypatch, lambda: svet.k)
    adresa = "https://ja:" + "y" * 12 + "@x.example/d.git"
    assert domov("git", "pripoj", adresa, terminal=False) == 3
    chyba = capsys.readouterr().err
    assert "len človek" in chyba and "yyyy" not in chyba and svet.spojenia == []
    for zle in (["pripoj"], ["stav", "x"], ["prijmi"], ["posli", "a", "b"], ["stav", "--od", "x"], ["posli", "--opis", "x"]):
        assert domov("git", *zle) == 2, zle
    monkeypatch.setattr(m.getpass, "getpass", lambda otazka: TOKEN)
    capsys.readouterr()
    assert domov("git", "pripoj", PRVY) == 0
    von = capsys.readouterr()
    assert "Kto to uvidí" in von.out and TOKEN not in von.out + von.err
    assert domov("git", "stav", "--json", terminal=False) == 0
    assert json.loads(capsys.readouterr().out)["id"] == "16-git"
    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n")
    assert domov("git", "posli", terminal=False) == 0 and domov("git", "stiahni", "--od", "priklad", terminal=False) == 0
    assert domov("git", "ponukni", "lampa", "--opis", "Svetlo zhasne skôr.", terminal=False) == 0
    subor = tmp_path / "x.bundle"
    subor.write_bytes(next((svet.hostitel.koren / "var/lib/redimo-domov/ponuky").iterdir()).read_bytes())
    assert domov("git", "prijmi", str(subor), terminal=False) == 0
    assert domov("git", "prijmi", str(tmp_path / "nie-je"), terminal=False) == 1 and "tu nie je" in capsys.readouterr().err
    assert domov("git", "odpoj", terminal=False) == 0

    def prerus(otazka=""):
        raise KeyboardInterrupt
    monkeypatch.setattr("builtins.input", prerus)
    monkeypatch.setattr(m._Clovek, "opytaj", staticmethod(prerus))
    assert domov("git", "pripoj", PRVY) == 1 and "Prerušené" in capsys.readouterr().err and svet.mozog.trezor == {}


def test_schvalenie_cez_bin_domov_zosuladi_git(svet, monkeypatch):
    svet.pripoj()
    zapis = svet.u_hostitela({"jadro/nove.py": "x = 1\n"})
    svet.stiahni()
    kod, vety = N.schval(svet.k, None, 1, lambda text: "zápis " + zapis[:12] in text)      # krok 09 pre zmenu programu nebeží
    assert kod == 0 and "v dome sa nič nezmenilo" in vety[0] and svet.subor("jadro/nove.py") == "x = 1\n"
    assert N.vrat(svet.k, None, 1)[0] == 0 and "jadro/nove.py" not in svet.subory()
    nasadene = []
    krok = SimpleNamespace(sprav=lambda k: nasadene.append(1), over=lambda k: [K.Zistenie(True, "Moduly bežia.")])
    monkeypatch.setattr(N, "_nedostupne", lambda k: [])
    svet.u_hostitela(CHODBA, na="chodba")
    svet.stiahni("chodba")
    kod, vety = N.schval(svet.k, krok, 2, lambda text: True)
    assert kod == 0 and nasadene == [1] and "doplnky/chodba/modul.json" in svet.subory(), vety
    assert N.vrat(svet.k, krok, 2)[0] == 0 and nasadene == [1, 1] and svet.subory() == set(PROGRAM_V1)


# --- vývojár bez domácnosti -----------------------------------------------------------------------------------------------


def test_vyvojar_ponuka_posudzuje_a_stahuje(svet, tmp_path, capsys):
    kde, sklad, von = str(tmp_path / "uzol"), tmp_path / "vyvoj", tmp_path / "moja.bundle"

    def uzol(*a):
        kod = uv.main(["--kde", kde, *map(str, a)])
        return kod, "".join(capsys.readouterr())
    assert uzol("stav")[0] == 1 and uzol("zaloz", svet.vydavatel.sklad / "README.md")[0] == 1
    assert uzol("zaloz", svet.vydavatel.balik("2027.1.0"))[0] == 0
    kod_uzla = re.search(r"uzol-[a-z]{10}", uzol("stav")[1])[0]
    git(tmp_path, "clone", "-q", str(svet.vydavatel.sklad), str(sklad))
    git(sklad, "config", "user.name", "Jana Vymyslená")
    git(sklad, "checkout", "-q", "-b", "moja")
    (sklad / "jadro" / "noc.py").write_text("nocna = 18\n", encoding="utf-8")
    git(sklad, "add", "-A")
    git(sklad, "commit", "-q", "-m", "moja práca")
    kod, text = uzol("ponukni", sklad, "moja", von, "--opis", "Prosila ma Vymyslenej suseda")
    assert kod == 1 and "údaj" in text and "Vymyslen" not in text and not von.exists()
    assert uzol("ponukni", sklad, "moja", von, "--opis", "Nižšia teplota v noci")[0] == 0
    assert uzol("ponukni", sklad, "moja", von, "--opis", "Iné")[0] == 1       # existujúci súbor sa neprepíše
    kod, vety = G.prijmi(svet.k, von.read_bytes())
    assert kod == 0 and kod_uzla in vety[0]                          # dom ponuku od vývojára prijme

    svet.doplnok("lampa", "NAVOD.md", "# Lampa\n\x1b[2J\n")
    od_domu = tmp_path / "domu.bundle"
    od_domu.write_bytes(ponuka(svet, "lampa"))
    kod, text = uzol("prijmi", od_domu)
    odtlacok = re.search(r"[0-9a-f]{64}", text)[0]
    assert kod == 0 and odtlacok in uzol("stav")[1]
    kod, text = uzol("ukaz", odtlacok[:8])
    assert kod == 0 and "+# Lampa" in text and "\x1b" not in text
    posudok = tmp_path / "posudok.json"
    assert uzol("posud", odtlacok, "vratit", posudok, "--nalez", "mensia_chyba:doplnky/lampa/NAVOD.md:2")[0] == 0
    telo = json.loads(posudok.read_text(encoding="utf-8"))
    assert telo["odtlacok"] == odtlacok and telo["nalezy"] == [{"kod": "mensia_chyba", "subor": "doplnky/lampa/NAVOD.md", "riadok": 2}]
    assert uzol("posud", odtlacok, "prijat", tmp_path / "zly.json", "--nalez", "vymyslene")[0] == 1
    pred = git(sklad, "rev-parse", "HEAD")
    assert uzol("stiahni", odtlacok, sklad)[0] == 0 and git(sklad, "rev-parse", "HEAD") == pred
    assert git(sklad, "show", f"ponuka/{odtlacok[:12]}:doplnky/lampa/NAVOD.md").startswith("# Lampa")
    assert uzol("ukaz", "00000000")[0] == 1
    svet.vydaj("2027.2.0", {"README.md": "Druhé\n"})
    assert uzol("zaloz", svet.vydavatel.balik("2027.2.0"))[0] == 0 and kod_uzla in uzol("stav")[1]


def test_uzol_vyvojara_potrebuje_len_standardnu_kniznicu(tmp_path):
    r = subprocess.run([sys.executable, "-I", "-S", str(k16.REPO / "nastroje" / "uzol_vyvojara.py"), "--kde", str(tmp_path / "x"), "stav"],
                       capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    assert r.returncode == 1 and "ešte nie je založený" in r.stderr.decode()
