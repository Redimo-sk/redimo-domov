"""Aktualizácia domácnosti: skutočné podpisy a stromy v dočasnom priečinku, vymyslené stroje, zadaný čas."""
import fcntl
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from testy.test_kroky import zamok_kroku  # noqa: F401

from test_krok_aplikacia import mariadb  # noqa: F401
from test_siet_vetva import HLAVNY, Skupina, ve
from test_vydanie import vydaj

from rd import aktualizacia as A
from rd import kroky as K
from rd import vetva as V
from rd.kontext import ChybaNastavenia
from rd.kroky import k11_kanal as k11
from rd.stroj import ChybaPrikazu, Lokalny, Stroj, Vystup
from rd.vydanie import ChybaVydania, cas_z_textu
from rd.zaloha import ChybaZalohy

ROOT = Path(__file__).resolve().parent.parent
ZACIATOK = cas_z_textu("2027-02-05T10:00:00Z")
HOD, DEN = 3600, 86400
STAVY = {"01-a": "hotovy", "02-b": "hotovy", "03-c": "nehotovy", "04-d": "caka"}
KLUC = "redimo-2027-1.pub"
HLAVNE = {}                                                                       # hlavná vetva vydania sa vyrobí raz


class Vypadok(BaseException):
    """Počítač sa vypol: program už nič nestihne upratať."""


def openssl(*volby):
    subprocess.run(["openssl", *map(str, volby)], check=True, capture_output=True)


@pytest.fixture(scope="session")
def kluc(tmp_path_factory):
    p = tmp_path_factory.mktemp("kluc")
    openssl("genpkey", "-algorithm", "ED25519", "-out", p / "sukromny")
    (p / "verejne").mkdir()
    openssl("pkey", "-in", p / "sukromny", "-pubout", "-out", p / "verejne" / KLUC)
    return p


class Hostitel(Stroj):
    """Počítač s Proxmoxom: web je priečinok, príkaz `domov` len mení, akú verziu majú programy na strojoch."""

    meno = "hostitel"

    def __init__(self, web):
        self.web, self.programy, self.volania, self.kroky = web, "2027.1.0", [], []
        self.kazi, self.nejdu, self.volne, self.po, self.kod_webu = set(), set(), 10 ** 12, {}, "200"
        self.snimky, self.snimka_nejde, self.otazky = {}, None, {}
        self.zamknute, self.zdvihnute = [], []
        self.zavisi, self.kody, self.nasucho, self.jednotky = {}, {}, {}, {f"{A.JEDNOTKY}/redimo-domov-kontrola.timer": "01:20"}

    def _kroky(self, verzia):
        """Kroky verzie a od čoho závisia; `zavisi` má len verziu, ktorá sa líši."""
        return {i: SimpleNamespace(zavisi=z, posledny=False)
                for i, z in {**dict.fromkeys(STAVY, ()), **self.zavisi.get(verzia, {})}.items()}

    def _plan(self, verzia, volby):
        hotove, zname, pokazene = (set(filter(None, volby[volby.index(v) + 1].split(","))) for v in (
            "--hotove", "--zname", "--pokazene"))
        chyby = self.nasucho.get(verzia, {})
        kroky = [{"id": i, "nazov": f"Krok {i}", "musi": m, "novy": n, "chyba": chyby.get(i), "zmeny": []}
                 for i, m, n in K._na_beh(self._kroky(verzia), hotove, pokazene, zname)]
        return Vystup(1 if chyby else 0, json.dumps({"ok": not chyby, "kroky": kroky}), "")

    def _bod(self, meno):
        akcia = self.po.pop(meno, None)
        if akcia:
            akcia()

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(list(prikaz))
        if prikaz == ["test", "-f", K.DOKLAD_HTML]:
            return Vystup(1, "", "")
        if prikaz[0] == "df":
            return Vystup(0, f"Avail\n{self.volne}\n", "")
        if prikaz[0] in ("find", "systemctl", "rm"):
            if prikaz[0] == "rm":
                del self.jednotky[prikaz[-1]]
            return Vystup(0, "".join(f"{c}\n" for c in self.jednotky) if prikaz[0] == "find" else "", "")
        if prikaz[0] == "prlimit":
            zdroj = self.web / prikaz[-1].split("example.com/", 1)[1]
            if self.kod_webu != "200" and self.kod_webu != "301" or not zdroj.exists():
                raise ChybaPrikazu("curl: nedá sa pripojiť")
            assert zdroj.stat().st_size <= int(prikaz[1].split("=")[1])
            shutil.copy(zdroj, prikaz[prikaz.index("--output") + 1])
            self._bod(zdroj.name)
            return Vystup(0, self.kod_webu, "")
        assert prikaz[:3] == ["python3", "-I", "-B"], prikaz
        strom, co = Path(prikaz[3]).parents[1], prikaz[4]
        if (strom / "aktualna").is_symlink() and "--tento-strom" not in prikaz:           # rovnako ako bin/domov
            strom = (strom / "aktualna").resolve()
        verzia = (strom / "VERZIA").read_text().strip()
        self._bod(co)
        if verzia in self.nejdu:
            return Vystup(1, "", "Traceback")
        if co == "plan":
            return self._plan(verzia, prikaz)
        if co == "suhlas":
            return Vystup(1, "", "") if self.otazky is None else Vystup(0, json.dumps({"ok": True, "cakaju": self.otazky}), "")
        if co == "kroky":
            dobre = self.programy == verzia and verzia not in self.kazi
            stavy = {i: STAVY.get(i) or ("hotovy" if (verzia, i) in self.kroky else "nehotovy") for i in self._kroky(verzia)}
            return Vystup(0, json.dumps({"kroky": [
                {"id": i, "stav": s if dobre or s != "hotovy" else "nehotovy"} for i, s in stavy.items()]}), "")
        self._bod(prikaz[5])
        kod = self.kody.get((verzia, prikaz[5]), 0)
        if not kod:
            self.kroky.append((verzia, prikaz[5]))
        self.programy = verzia
        return Vystup(kod, "", "Nešlo to." if kod else "")

    def citaj(self, cesta):
        return self.jednotky[cesta].encode()

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.jednotky[cesta] = obsah

    # náhrada za rd.zaloha, ktorá má vlastné testy
    def snimka(self, k, meno):
        if self.snimka_nejde:
            raise ChybaZalohy(self.snimka_nejde)
        self.snimky[meno] = self.programy
        self._bod("snimka")

    def vrat_snimku(self, k, meno):
        self._bod("vrat_snimku")
        self.programy = self.snimky[meno]

    def zmaz_snimku(self, k, meno):
        self.snimky.pop(meno, None)

    def zdvihni_potichu(self, k):
        self.zdvihnute, self.zamknute = self.zdvihnute + self.zamknute, []


class Mozog(Stroj):
    meno = "mozog"

    def __init__(self):
        self.spravy, self.odpoveda, self.dovody, self.podpore, self.kanal = [], True, [], [], None
        self.siet = None                                      # {verzia: čo o nej povedia výsledky ostatných domov}

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        if not self.odpoveda:
            return Vystup(3, "", "")
        if prikaz[0].endswith("kardea_ha_upozornenie.py"):
            self.spravy.append(vstup)
            return Vystup(0, "", "")
        if prikaz == ["test", "-x", V.SPUSTAC[4]]:
            return Vystup(1 if self.siet is None else 0, "", "")
        if prikaz[0] == "runuser":
            assert prikaz[:7] == [*V.SPUSTAC[:-1], f"{V.SIET}/{V.VYDANIE}"]
            return self.siet(*prikaz[7:])
        if prikaz == [A.KANAL, "vysledok"]:
            self.podpore.append(json.loads(vstup))
            return Vystup(0, "", "")
        return Vystup(1 if self.dovody else 0, json.dumps({"pokoj": not self.dovody, "dovody": self.dovody}), "")

    def citaj(self, cesta):
        if self.kanal is None:
            raise ChybaPrikazu("nie je")
        return json.dumps({"moduly": {"kanal": self.kanal}, "suhlasy": {"kanal": self.kanal}}).encode()

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        assert cesta.startswith(("/opt/kardea/bin/kardea_ha_", f"{V.SIET}/{V.VYDANIE}"))


class HaStroj:
    def adresa(self):
        return "192.0.2.10"


class Dom:
    """Jedna domácnosť s verziou 2027.1.0 a Redimo, ktoré pre ňu vydáva."""

    def __init__(self, tmp, kluc):
        self.koren, self.web, self.kluc, self.t = tmp / "opt", tmp / "web", kluc, ZACIATOK
        (self.koren / "bin").mkdir(parents=True)
        (self.koren / "VERZIA").write_text("2027.1.0\n")
        self.web.mkdir()
        self.h, self.mozog, self.polozky, self.poradie = Hostitel(self.web), Mozog(), [], 0
        self.nastav(adresa="https://example.com/")
        A.nastav_aktualizacie("vsetky")

    def nastav(self, **n):
        A._zapis_json(A.NASTAVENIE_SUBOR, {**A.nacitaj_nastavenie(), **n})

    def a(self):
        k = K.Kontext({"hostitel": self.h, "ha": HaStroj(), "mozog": self.mozog}, {"stav_subor": str(self.koren / "kroky.json")},
                      None, lambda m: None)
        return A.Aktualizacia(k, cas=lambda: self.t, miestny=time.gmtime, nahoda=lambda n: 40, cakaj=lambda s: None)

    def beh(self, po=0):
        self.t += po
        return self.a().samo()

    def verzia(self):
        return self.a().verzia()

    def podpis(self, subor, sig):
        openssl("pkeyutl", "-sign", "-rawin", "-inkey", self.kluc / "sukromny", "-in", subor, "-out", sig)

    def vydaj(self, verzia, zavaznost="bezna", najstarsia="2027.1.0", suhlas=(), zmeny=("Lepšie kúrenie.",), **pole):
        p = self.web / verzia
        p.mkdir()
        nove = {"VERZIA": verzia.encode() + b"\n", f"rd/kluce/{KLUC}": (self.kluc / "verejne" / KLUC).read_bytes()}
        with tarfile.open(p / f"redimo-domov-{verzia}.tar.gz", "w:gz") as tar:
            for cesta, obsah in nove.items():
                info = tarfile.TarInfo(cesta)
                info.size, info.mode = len(obsah), 0o644
                tar.addfile(info, io.BytesIO(obsah))
        archiv = (p / f"redimo-domov-{verzia}.tar.gz").read_bytes()
        if verzia not in HLAVNE:
            hlavna = vydaj._hlavna_vetva(str(p), str(p / f"redimo-domov-{verzia}.tar.gz"), "Vydanie\n", 1, None, None)
            HLAVNE[verzia] = hlavna, (p / "hlavna.bundle").read_bytes()
        (p / "hlavna.bundle").write_bytes(HLAVNE[verzia][1])
        supis = {"verzia": verzia, "commit": "a" * 40, "najstarsia": najstarsia, "zavaznost": zavaznost,
                 "suhlas": list(suhlas), "odtlacok_archivu": hashlib.sha256(archiv).hexdigest(),
                 "hlavna_vetva": HLAVNE[verzia][0],
                 "subory": [{"cesta": c, "velkost": len(o), "prava": "0644", "sha256": hashlib.sha256(o).hexdigest()}
                            for c, o in nove.items()]}
        (p / "SUPIS.json").write_text(json.dumps(supis))
        self.podpis(p / "SUPIS.json", p / "SUPIS.sig")
        self.polozky.append({
            "verzia": verzia, "zavaznost": zavaznost, "najstarsia": najstarsia, "kanal": "stabilne", "podiel": 100,
            "zmeny": list(zmeny), "cesta": verzia + "/", "velkost": len(archiv),
            "odtlacok_supisu": hashlib.sha256((p / "SUPIS.json").read_bytes()).hexdigest(), **pole})
        self.zverejni()

    def zverejni(self, dni=30):
        self.poradie += 1

        def cas(t):
            return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
        (self.web / "vydania.json").write_text(json.dumps({
            "format": 1, "poradie": self.poradie, "vydane": cas(self.t), "plati_do": cas(self.t + dni * DEN),
            "vydania": self.polozky}))
        self.podpis(self.web / "vydania.json", self.web / "vydania.sig")


@pytest.fixture
def dom(tmp_path, kluc, monkeypatch):
    for meno, cesta in {"KOREN": "opt", "NASTAVENIE_SUBOR": "etc/aktualizacie.json", "STAV_SUBOR": "var/aktualizacie.json",
                        "ZAMOK": "zamok", "POVEDANE": "povedane"}.items():
        monkeypatch.setattr(A, meno, str(tmp_path / cesta))
    monkeypatch.setattr(A, "KLUCE", str(kluc / "verejne"))
    monkeypatch.setattr(A.K, "stav", lambda k, extra: dict(STAVY))
    d = Dom(tmp_path, kluc)
    for meno in ("snimka", "vrat_snimku", "zmaz_snimku", "zdvihni_potichu"):
        monkeypatch.setattr(A.zaloha, meno, getattr(d.h, meno))
    return d


# --- bežný priebeh ---------------------------------------------------------------

def test_hodinovy_beh_zdvihne_zamknute_stroje_aj_ked_aktualizacie_nejdu(dom):
    """Stroj zamknutý po prerušenej zálohe zdvihne počítač hneď po štarte. Keď sa to vtedy nepodarí, skúsi to toto."""
    dom.nastav(adresa="")
    dom.h.zamknute = ["redimo-domov-mozog"]
    assert dom.beh().kod == 0 and dom.h.zdvihnute == ["redimo-domov-mozog"]


def test_funkcne_vydanie_upozorni_den_vopred_a_nasadi_sa_samo(dom):
    dom.vydaj("2027.2.0", zmeny=["Prvá veta. Druhá veta.", "Tretia veta.", "Štvrtá veta."])
    assert dom.beh().kod == 0 and dom.verzia() == "2027.1.0"
    assert "najskôr 6. 2. o 10:00" in dom.mozog.spravy[0] and "odloží alebo vypne" in dom.mozog.spravy[0]
    dom.beh(23 * HOD)
    assert dom.verzia() == "2027.1.0" and len(dom.mozog.spravy) == 1 and dom.h.snimky == {}
    assert dom.beh(HOD).kod == 0
    assert dom.verzia() == dom.h.programy == "2027.2.0"
    assert dom.h.kroky == [("2027.2.0", "01-a"), ("2027.2.0", "02-b")]        # len kroky, ktoré boli hotové
    assert dom.mozog.spravy[1] == ("Domácnosť má novú verziu 2027.2.0. Prvá veta. Druhá veta. Tretia veta. "
                                   "Nemusíte robiť nič.")
    assert len(dom.h.snimky) == 1
    dom.beh(23 * HOD)
    assert len(dom.h.snimky) == 1
    dom.beh(HOD)
    assert dom.h.snimky == {} and len(dom.mozog.spravy) == 2


def test_bezpecnostna_oprava_pride_do_hodiny_aj_s_vypnutymi_funkcnymi(dom):
    A.nastav_druh("funkcne", False)
    dom.vydaj("2027.1.1", "bezpecnostna", podiel=100)
    dom.vydaj("2027.2.0")
    dom.beh()
    assert dom.verzia() == "2027.1.0" and len(dom.mozog.spravy) == 1             # má čas ju odložiť
    dom.beh(HOD)
    assert dom.verzia() == "2027.1.1"
    dom.beh(3 * DEN)
    assert dom.verzia() == "2027.1.1"


def test_oprava_necaka_na_funkcne_vydanie_ani_ho_nezrusi(dom):
    dom.vydaj("2027.2.0")
    dom.beh()
    dom.vydaj("2027.1.1", "bezpecnostna")
    dom.beh(HOD)
    dom.beh(HOD)
    assert dom.verzia() == "2027.1.1"
    dom.beh(22 * HOD)
    assert dom.verzia() == "2027.2.0"


def test_vypnute_bezpecnostne_opravy_sa_nenasadia(dom):
    A.nastav_druh("bezpecnostne", False)
    dom.vydaj("2027.1.1", "bezpecnostna")
    dom.beh()
    dom.beh(2 * DEN)
    assert dom.verzia() == "2027.1.0" and dom.mozog.spravy == []
    assert "bezpečnostné opravy máte vypnuté" in dom.a().prehlad().text


def test_mimo_okna_sa_caka(dom):
    dom.vydaj("2027.1.1", "bezpecnostna")
    dom.t = cas_z_textu("2027-02-05T19:30:00Z")
    dom.zverejni()
    dom.beh()
    assert "najskôr 6. 2. o 9:00" in dom.mozog.spravy[0]
    dom.beh(HOD)
    assert dom.verzia() == "2027.1.0"
    dom.beh(13 * HOD)
    assert dom.verzia() == "2027.1.1"


def test_okno_cez_polnoc():
    def o(hodina):
        return A.v_okne(time.gmtime(hodina * HOD), ["22:00", "05:00"])
    assert o(23) and o(4) and not o(5) and not o(12)


def test_odlozenie_plati_a_upozornenie_pride_znova(dom):
    dom.vydaj("2027.2.0")
    dom.beh()
    assert "5 dní" in A.odloz(5, dom.t).text
    dom.beh(2 * DEN)
    assert dom.verzia() == "2027.1.0" and len(dom.mozog.spravy) == 1
    dom.beh(2 * DEN)
    assert len(dom.mozog.spravy) == 2 and dom.verzia() == "2027.1.0"
    dom.beh(DEN)
    assert dom.verzia() == "2027.2.0"
    for dni in (0, 15):
        with pytest.raises(ChybaNastavenia, match="1 až 14"):
            A.odloz(dni, dom.t)


def test_odlozene_ani_vypnute_funkcne_nezdrzi_bezpecnostnu_opravu(dom):
    dom.vydaj("2027.2.0")
    dom.beh()
    assert "Bezpečnostné opravy to nemení" in A.odloz(14, dom.t).text
    dom.beh(HOD)
    dom.vydaj("2027.1.1", "bezpecnostna")
    dom.beh()
    assert "odlozit 7 bezpecnostne" in dom.mozog.spravy[-1]
    dom.beh(HOD)
    assert dom.verzia() == "2027.1.1"
    dom.beh(12 * DEN)
    assert dom.verzia() == "2027.1.1" and "odložená do 19. 2." in dom.beh(HOD).text
    p = dom.a().prehlad().text
    assert "Funkčné aktualizácie sú zapnuté, odložené do 19. 2." in p and "Bezpečnostné opravy sú zapnuté." in p
    dom.beh(22 * HOD)                                                            # deň pred koncom príde upozornenie znova
    dom.beh(DEN)
    assert dom.verzia() == "2027.2.0"


def test_odlozena_oprava_nezdrzi_funkcne_vydanie(dom):
    A.odloz(5, dom.t, "bezpecnostne")
    dom.vydaj("2027.1.1", "bezpecnostna")
    dom.beh()
    assert dom.mozog.spravy == []
    dom.vydaj("2027.2.0")
    dom.vydaj("2027.2.1", "bezpecnostna", najstarsia="2027.2.0")
    dom.beh()
    dom.beh(DEN)
    assert dom.verzia() == "2027.2.0"
    dom.beh(3 * DEN)
    assert dom.verzia() == "2027.2.0"
    dom.beh(DEN)
    dom.beh(HOD)
    assert dom.verzia() == "2027.2.1"


@pytest.mark.parametrize("dovod", ["alarm", "rozhovor", "casovac"])
def test_ked_doma_nieco_bezi_caka_sa(dom, dovod):
    dom.vydaj("2027.2.0")
    dom.beh()
    dom.mozog.dovody = [dovod]
    dom.beh(DEN)
    assert dom.verzia() == "2027.1.0" and dom.h.snimky == {}
    dom.mozog.dovody = []
    dom.beh(HOD)
    assert dom.verzia() == "2027.2.0"


def test_opravu_po_dni_nezdrzi_casovac_ani_vypadok_ale_alarm_ano(dom):
    dom.vydaj("2027.1.1", "bezpecnostna")
    dom.mozog.odpoveda = False
    dom.beh()
    dom.beh(HOD)
    assert dom.verzia() == "2027.1.0"
    dom.mozog.odpoveda, dom.mozog.dovody = True, ["alarm", "casovac"]
    dom.beh(DEN)
    dom.beh(HOD)
    assert dom.verzia() == "2027.1.0"
    dom.mozog.odpoveda = False
    dom.beh(HOD)
    assert dom.verzia() == "2027.1.1"
    dom.mozog.odpoveda, dom.mozog.dovody = True, []
    dom.beh(HOD)
    assert "2027.1.1" in dom.mozog.spravy[-1]                                    # správa počkala na Home Assistant


def test_funkcne_vydanie_bez_doruceneho_upozornenia_caka(dom):
    dom.vydaj("2027.2.0")
    dom.mozog.odpoveda = False
    dom.beh()
    dom.beh(2 * DEN)
    dom.mozog.odpoveda = True
    dom.beh(HOD)
    assert dom.verzia() == "2027.1.0" and len(dom.mozog.spravy) == 1
    dom.beh(DEN)
    assert dom.verzia() == "2027.2.0"


def test_medzistupen_podiel_a_kanal(dom):
    dom.vydaj("2027.2.0")
    dom.vydaj("2027.3.0", najstarsia="2027.2.0")
    dom.vydaj("2027.4.0", podiel=40)                                             # naše číslo je 40, smú 0 až 39
    dom.vydaj("2027.5.0", kanal="skusobne")
    dom.beh()
    dom.beh(DEN)
    assert dom.verzia() == "2027.2.0"
    dom.beh(HOD)
    dom.beh(DEN)
    assert dom.verzia() == "2027.3.0" and A.nacitaj_stav()["cislo_podielu"] == 40
    dom.polozky[2]["podiel"] = 41
    dom.zverejni()
    dom.beh(HOD)
    dom.beh(DEN)
    assert dom.verzia() == "2027.4.0"
    dom.nastav(kanal="skusobne")
    dom.beh(HOD)
    dom.beh(DEN)
    assert dom.verzia() == "2027.5.0"


@pytest.mark.parametrize("ako", ["vypnuté", "odložené"])
def test_nedostupnu_opravu_povie_raz_a_nic_nevnuti(dom, ako):
    A.nastav_druh("funkcne", False) if ako == "vypnuté" else A.odloz(14, dom.t)
    dom.vydaj("2027.2.0")
    dom.vydaj("2027.2.1", "bezpecnostna", najstarsia="2027.2.0")
    for _ in range(3):
        dom.beh(DEN)
    assert dom.verzia() == "2027.1.0" and len(dom.mozog.spravy) == 1
    assert "2027.2.1" in dom.mozog.spravy[0] and f"ktoré máte {ako}" in dom.mozog.spravy[0] and "je na vás" in dom.mozog.spravy[0]


def test_na_suhlas_sa_spyta_jednou_otazkou(dom, monkeypatch, tmp_path):
    dom.vydaj("2027.2.0")
    dom.h.otazky = {"pocasie": "Smie si dom pýtať počasie z internetu?", "kamery": "Chcete zapnúť kamery?"}
    dom.beh()
    dom.beh(DEN)
    sprava = dom.mozog.spravy[-1]
    assert "Jedna otázka: Smie si dom pýtať počasie z internetu? Kým neodpoviete, ostáva to vypnuté." in sprava
    assert sprava.count("?") == 1 and "bin/domov suhlas" in sprava and "Nemusíte robiť nič" not in sprava
    # Čo ešte čaká, povie prehľad podľa profilu. Keď stroj mozog neodpovedá, zvyšok prehľadu to nezdrží.
    (tmp_path / "ZMENY.md").write_text("Súhlas: pocasie: Smie si dom pýtať počasie z internetu?\n", encoding="utf-8")
    monkeypatch.setattr("rd.suhlasy.REPO", tmp_path)
    monkeypatch.setattr("rd.kroky.k14_siet.KROK.caka_na_suhlas", lambda *a: "")            # sieť má vlastné testy
    assert dom.a().prehlad().udaje["suhlas"] == {}
    dom.mozog.citaj = lambda cesta: b'{"moduly": {}}'
    p = dom.a().prehlad()
    assert p.kod == 0 and list(p.udaje["suhlas"])[0] == "pocasie" and "Na vašu odpoveď čaká: Smie si dom" in p.text
    assert set(p.udaje["suhlas"]) == {"pocasie", "kanal"}
    # Bez odpovede novej verzie sa nasadenie nevráti, len sa nespýta.
    dom.h.otazky = None
    dom.vydaj("2027.3.0")
    dom.beh()
    dom.beh(DEN)
    assert dom.verzia() == "2027.3.0" and "Jedna otázka" not in dom.mozog.spravy[-1]


# --- neúspech a návrat --------------------------------------------------------------

def test_neuspesna_kontrola_vrati_verziu_aj_stroje_a_znova_to_neskusa(dom):
    dom.vydaj("2027.2.0")
    dom.h.kazi = {"2027.2.0"}
    dom.beh()
    assert dom.beh(DEN).kod == 1
    assert dom.verzia() == dom.h.programy == "2027.1.0" and dom.h.snimky == {}
    assert "neprešla kontrolou" in dom.mozog.spravy[-1] and "Nemusíte robiť nič" in dom.mozog.spravy[-1]
    kroky = list(dom.h.kroky)
    dom.beh(HOD)
    dom.beh(3 * DEN)
    assert dom.h.kroky == kroky and len(dom.mozog.spravy) == 2
    dom.vydaj("2027.3.0")
    dom.beh(HOD)
    dom.beh(DEN)
    assert dom.verzia() == "2027.3.0" and "zlyhane" in A.nacitaj_stav() and A.nacitaj_stav()["zlyhane"] == []


def test_po_neuspechu_sa_nenasadi_ani_starsie_funkcne(dom):
    dom.vydaj("2027.2.0")
    dom.vydaj("2027.3.0")
    dom.h.kazi = {"2027.3.0"}
    dom.beh()
    dom.beh(DEN)
    dom.beh(HOD)
    dom.beh(2 * DEN)
    assert dom.verzia() == "2027.1.0"
    dom.vydaj("2027.2.1", "bezpecnostna")
    dom.beh(HOD)
    dom.beh(HOD)
    assert dom.verzia() == "2027.2.1"


def _pokaz_nasucho(h):
    h.nasucho["2027.2.0"] = {"02-b": "Krok 02-b nevie povedať, čo by zmenil: program neodpovedal"}


@pytest.mark.parametrize("pokaz, preco", [(lambda h: h.nejdu.add("2027.2.0"), "nedá spustiť"),
                                          (_pokaz_nasucho, "Krok 02-b nevie povedať")])
def test_vydanie_ktore_neprejde_nasucho_nic_nezmeni(dom, pokaz, preco):
    dom.vydaj("2027.2.0")
    pokaz(dom.h)
    dom.beh()
    for po in (DEN, HOD):                                                        # mohol to byť len výpadok domu
        assert preco in dom.beh(po).text and len(dom.mozog.spravy) == 1
    dom.beh(HOD)
    assert "nedá nasadiť" in dom.mozog.spravy[-1] and A.nacitaj_stav()["zlyhane"] == ["2027.2.0"]
    dom.beh(HOD)
    assert len(dom.mozog.spravy) == 2 and dom.verzia() == "2027.1.0" and dom.h.kroky == [] and dom.h.snimky == {}
    assert "rozrobene" not in A.nacitaj_stav() and not (dom.koren / "aktualna").exists()


def test_vypadok_pri_skuske_nasucho_vydanie_nezablokuje(dom):
    dom.vydaj("2027.2.0")
    _pokaz_nasucho(dom.h)
    dom.beh()
    dom.beh(DEN)
    dom.h.nasucho.clear()
    dom.beh(HOD)
    assert dom.verzia() == "2027.2.0" and "nasucho" not in A.nacitaj_stav()


def test_novy_krok_ide_pred_tym_co_na_nom_zacalo_stat(dom):
    """Poradie čísel nestačí: na kroku 09 začal stáť krok 02 a na ňom ešte jeden nový."""
    dom.h.zavisi["2027.2.0"] = {"02-b": ("09-novy",), "09-novy": ("01-a",), "10-druhy": ("09-novy",), "11-iny": ("03-c",)}
    dom.vydaj("2027.2.0")
    dom.beh()
    dom.beh(DEN)
    assert [k for _, k in dom.h.kroky] == ["01-a", "09-novy", "02-b", "10-druhy"] and dom.verzia() == "2027.2.0"
    assert "Nemusíte robiť nič." in dom.mozog.spravy[-1]                         # 11 stojí na kroku, ktorý tu nikdy nebol


@pytest.mark.parametrize("krok, kod", [("09-novy", 1), ("09-novy", 3), ("02-b", 1), ("10-sam", 1)])
def test_zlyhanie_noveho_kroku_vrati_vsetko_aj_na_pocitaci(dom, krok, kod):
    """Kód 3 znamená, že krok čaká na človeka. Keď na ňom stojí krok, ktorý fungoval, je to tiež zlyhanie."""
    dom.h.zavisi["2027.2.0"] = {"02-b": ("09-novy",), "09-novy": ("01-a",), "10-sam": ()}
    dom.h.kody["2027.2.0", krok] = kod
    pred = dict(dom.h.jednotky)

    def nova_jednotka():
        dom.h.jednotky[f"{A.JEDNOTKY}/redimo-domov-novy.timer"] = "nový"
        dom.h.jednotky[f"{A.JEDNOTKY}/redimo-domov-kontrola.timer"] = "iný čas"
    dom.h.po["01-a"] = nova_jednotka
    dom.vydaj("2027.2.0")
    dom.beh()
    assert dom.beh(DEN).kod == 1
    assert dom.verzia() == dom.h.programy == "2027.1.0" and dom.h.snimky == {} and dom.h.jednotky == pred
    assert ["systemctl", "disable", "--now", "redimo-domov-novy.timer"] in dom.h.volania
    assert "neprešla kontrolou" in dom.mozog.spravy[-1] and A.nacitaj_stav()["zlyhane"] == ["2027.2.0"]


def test_novy_krok_ktory_caka_na_cloveka_vydanie_nezdrzi(dom):
    dom.h.zavisi["2027.2.0"] = {"10-sam": ()}
    dom.h.kody["2027.2.0", "10-sam"] = A.KROK_CAKA
    dom.vydaj("2027.2.0")
    dom.beh()
    assert dom.beh(DEN).kod == 0 and dom.verzia() == "2027.2.0"
    assert "Pribudlo: Krok 10-sam. Čaká to na vás" in dom.mozog.spravy[-1] and "Nemusíte" not in dom.mozog.spravy[-1]


def test_so_sietou_rozhoduju_vysledky_ostatnych_domov(dom):
    """Naše náhodné číslo je 40. Bez siete by prvé vydanie nesmelo a druhé smelo, sieť povie opak."""
    dom.vydaj("2027.2.0", podiel=10)
    dom.beh()
    dom.beh(DEN)
    assert dom.verzia() == "2027.1.0" and dom.mozog.spravy == []
    supis, smie, pytali_sa = {x["odtlacok_supisu"]: x["verzia"] for x in dom.polozky}, {"2027.2.0": True}, []

    def siet(odtlacok, *druh):
        pytali_sa.append(druh)
        verzia = supis[odtlacok]
        return Vystup(0, json.dumps({"smie": smie[verzia]}), "") if verzia in smie else Vystup(1, "", "Sieť o ňom nevie.")
    dom.mozog.siet = siet
    dom.beh()
    dom.beh(DEN)
    assert dom.verzia() == "2027.2.0" and set(pytali_sa) == {()}
    dom.vydaj("2027.2.1", "bezpecnostna")
    supis.update({x["odtlacok_supisu"]: x["verzia"] for x in dom.polozky})
    smie["2027.2.1"] = True
    dom.beh()
    assert "2027.2.1" in dom.mozog.spravy[-1]                                       # upozornenie prišlo
    smie["2027.2.1"] = False                                                        # medzitým sa u iných vracalo
    dom.beh(HOD)
    dom.beh(DEN)
    assert dom.verzia() == "2027.2.0" and ("bezpecnostna",) in pytali_sa and "2027.2.1" not in dom.a().prehlad().text
    assert dom.a().aktualizuj("2027.2.1").kod == 1                                  # ani na príkaz človeka
    del smie["2027.2.1"]                                                            # sieť mlčí: platí podiel zo zoznamu
    dom.beh()
    dom.beh(HOD)
    assert dom.verzia() == "2027.2.1"
    dom.vydaj("2027.3.0", podiel=0)                                                 # Redimo uvoľňovanie zastavilo
    supis.update({x["odtlacok_supisu"]: x["verzia"] for x in dom.polozky})
    smie["2027.3.0"] = True
    dom.beh()
    dom.beh(DEN)
    assert dom.verzia() == "2027.2.1"


def test_podpora_dostane_len_pevne_polia_a_len_so_zapnutym_kanalom(dom):
    protokol = importlib.util.spec_from_file_location(
        "kanal_protokol", ROOT / "jadro" / "kardea" / "bin" / "kardea_kanal_protokol.py")
    proto = importlib.util.module_from_spec(protokol)
    sys.modules[protokol.name] = proto
    protokol.loader.exec_module(proto)

    def nasad(verzia, **pole):
        dom.vydaj(verzia, **pole)
        dom.h.po["sprav"] = lambda: setattr(dom, "t", dom.t + 90)                   # nasadenie chvíľu trvá
        dom.beh(HOD)
        dom.beh(DEN)
        x = dom.mozog.podpore.pop() if dom.mozog.podpore else None
        if x:
            proto.skontroluj_params("vydanie.vysledok", x)                          # to isté overí program kanála
        assert dom.mozog.podpore == []
        return x
    dom.h.kody["2027.2.0", "02-b"] = 1
    assert nasad("2027.2.0") is None                                                # kanál tu ani nie je nasadený
    dom.mozog.kanal = False
    assert nasad("2027.2.1") is None and dom.verzia() == "2027.2.1"
    dom.mozog.kanal = True
    assert nasad("2027.3.0") == {"verzia": "2027.3.0", "z_verzie": "2027.2.1", "vysledok": "nasadena", "kod": None,
                                 "trvanie_s": 90}
    assert dom.a().vrat(potvrd=lambda text: True).kod == 0
    assert dom.mozog.podpore.pop() == {"verzia": "2027.3.0", "z_verzie": "2027.2.1", "vysledok": "vratena",
                                       "kod": "clovek", "trvanie_s": 90}
    dom.h.kody["2027.4.0", "02-b"] = 1
    assert (x := nasad("2027.4.0"))["vysledok"] == "vratena" and x["kod"] == "krok.02-b"
    dom.h.kazi.add("2027.5.0")
    assert (x := nasad("2027.5.0"))["vysledok"] == "vratena" and x["kod"] == "kontrola.01-a"
    dom.h.nasucho["2027.6.0"] = {"02-b": "Krok 02-b nevie povedať, čo by zmenil: x"}
    assert nasad("2027.6.0") is None                                                # pokazil to možno krátky výpadok
    dom.beh(HOD)
    dom.beh(HOD)
    assert dom.mozog.podpore == [{"verzia": "2027.6.0", "z_verzie": "2027.2.1", "vysledok": "odmietnuta",
                                  "kod": "nasucho.02-b", "trvanie_s": 0}]


@pytest.mark.parametrize("ide", [True, False])
def test_co_nefungovalo_uz_predtym_sa_skusi_ale_nezdrzi(dom, ide):
    """Bez toho by po výpadku Home Assistanta ostala polovica domu v staršej verzii a nikto by o tom nevedel."""
    (dom.koren / "kroky.json").write_text(json.dumps({"01-a": {"ok": True}, "03-c": {"ok": True}, "04-d": {"ok": False}}))
    dom.h.kody["2027.2.0", "03-c"] = 0 if ide else 1
    dom.vydaj("2027.2.0")
    dom.beh()
    assert dom.beh(DEN).kod == 0 and dom.verzia() == "2027.2.0"
    assert (("2027.2.0", "03-c") in dom.h.kroky) == ide and ("2027.2.0", "04-d") not in dom.h.kroky
    assert ("Toto nefungovalo už predtým a ostalo, ako bolo: Krok 03-c." in dom.mozog.spravy[-1]) == (not ide)


def test_vypadok_pri_zapnuti_overenej_verzie_ju_dokonci(dom, monkeypatch):
    """Všetko je nasadené a skontrolované, chýba len prepnutie. Návrat by zbytočne zahodil novšie údaje."""
    dom.vydaj("2027.2.0")
    dom.h.otazky = {"vec": "Chcete novú vec?"}
    dom.beh()
    povodne = A.vydanie.prepni

    def vypadok(*_):
        raise Vypadok
    monkeypatch.setattr(A.vydanie, "prepni", vypadok)
    with pytest.raises(Vypadok):
        dom.beh(DEN)
    assert dom.verzia() == "2027.1.0" and A.nacitaj_stav()["rozrobene"]["faza"] == "overene"
    monkeypatch.setattr(A.vydanie, "prepni", povodne)
    monkeypatch.setattr(A.zaloha, "vrat_snimku", lambda *_: pytest.fail("vrátilo by sa overené nasadenie"))
    assert dom.beh(5 * 60).kod == 0 and dom.verzia() == dom.h.programy == "2027.2.0"
    assert "novú verziu 2027.2.0" in dom.mozog.spravy[-1] and "Jedna otázka: Chcete novú vec?" in dom.mozog.spravy[-1]


@pytest.mark.parametrize("bod", ["snimka", "SUPIS.sig", "plan", "prepnutie", "sprav", "02-b", "vrat_snimku", "vratene"])
def test_prerusenie_v_kazdom_bode_skonci_v_overenom_stave(dom, monkeypatch, bod):
    dom.vydaj("2027.2.0")
    dom.beh()

    def vypadok(*_):
        raise Vypadok
    if bod == "prepnutie":
        povodne = A.vydanie.prepni
        monkeypatch.setattr(A.vydanie, "prepni", lambda *a: (povodne(*a), vypadok()))
    elif bod == "vratene":                                                       # snímka je vrátená, kontrola už nestihla
        dom.h.kazi = {"2027.2.0"}
        dom.h.po["vrat_snimku"] = lambda: dom.h.po.update(kroky=vypadok)
    else:
        dom.h.po[bod] = vypadok
        dom.h.kazi = {"2027.2.0"} if bod == "vrat_snimku" else set()
    with pytest.raises(Vypadok):
        dom.beh(DEN)
    if bod == "prepnutie":
        monkeypatch.setattr(A.vydanie, "prepni", povodne)
    if bod == "vratene":
        dom.h.vrat_snimku = None
        monkeypatch.setattr(A.zaloha, "vrat_snimku", lambda *_: pytest.fail("druhé vrátenie by zmazalo nové údaje"))
    dom.h.kazi = set()
    dom.beh(5 * 60)
    s = A.nacitaj_stav()
    if bod in ("SUPIS.sig", "plan", "prepnutie"):                                # nič sa nezačalo, alebo už bolo hotové
        assert dom.verzia() == dom.h.programy == "2027.2.0" and "rozrobene" not in s
        return
    assert dom.verzia() == dom.h.programy == "2027.1.0" and "rozrobene" not in s and dom.h.snimky == {}
    assert not list(dom.koren.glob(".rozbal-*")) and not list(Path(A.STAV_SUBOR).parent.glob(".vydanie-*"))
    dom.beh(HOD)
    # Samotné prerušenie dostane druhý pokus, vydanie s neúspešnou kontrolou nie.
    assert dom.verzia() == ("2027.1.0" if bod in ("vrat_snimku", "vratene") else "2027.2.0")


def test_druhe_prerusenie_tej_istej_verzie_uz_nestaci(dom):
    dom.vydaj("2027.2.0")
    dom.beh()

    def vypadok():
        raise Vypadok
    for po in (DEN, HOD):
        dom.h.po["sprav"] = vypadok
        with pytest.raises(Vypadok):
            dom.beh(po)
        dom.beh(5 * 60)
    dom.beh(DEN)
    assert dom.verzia() == dom.h.programy == "2027.1.0" and A.nacitaj_stav()["zlyhane"] == ["2027.2.0"]


def test_nedokonceny_navrat_sa_skusa_dalej_a_povie_sa_raz(dom, monkeypatch):
    dom.vydaj("2027.2.0")
    dom.h.kazi = {"2027.2.0"}
    dom.beh()

    def zamknute(*_):
        raise ChybaZalohy("Stroj je zamknutý.")
    monkeypatch.setattr(A.zaloha, "vrat_snimku", zamknute)
    dom.beh(DEN)
    dom.beh(HOD)
    assert [("každú hodinu" in s) for s in dom.mozog.spravy] == [False, True]
    monkeypatch.setattr(A.zaloha, "vrat_snimku", dom.h.vrat_snimku)
    dom.beh(HOD)
    assert dom.verzia() == dom.h.programy == "2027.1.0" and "neprešla kontrolou" in dom.mozog.spravy[-1]


# --- nič sa nezmení, keď niečo chýba ---------------------------------------------------

def _pokaz_podpis(dom):
    (dom.web / "vydania.json").write_bytes((dom.web / "vydania.json").read_bytes() + b" ")


def _pokaz_archiv(dom):
    archiv = next((dom.web / "2027.2.0").glob("*.tar.gz"))
    archiv.write_bytes(archiv.read_bytes()[:-1] + b"x")


def _vymen_supis(dom):
    p = dom.web / "2027.2.0" / "SUPIS.json"
    p.write_text(p.read_text() + "\n")
    dom.podpis(p, p.with_name("SUPIS.sig"))


@pytest.mark.parametrize("pokaz,veta", [
    (lambda d: setattr(d.h, "kod_webu", "000"), "internet"),
    (lambda d: setattr(d.h, "kod_webu", "301"), "internet"),
    (lambda d: setattr(d.h, "volne", 10 ** 6), "miesta"),
    (lambda d: setattr(d.h, "snimka_nejde", "Úložisko je plné."), "záloha"),
    (_pokaz_podpis, "overiť"), (_pokaz_archiv, "overiť"), (_vymen_supis, "overiť"),
])
def test_porucha_nic_nezmeni_a_povie_sa_raz_za_tyzden(dom, pokaz, veta):
    dom.vydaj("2027.2.0")
    dom.beh()
    dom.zverejni(dni=60)
    pokaz(dom)
    spravy = []
    for den in range(1, 10):
        assert dom.beh(DEN).kod == 1
        spravy.append(len(dom.mozog.spravy) - 1)
    assert spravy == [0, 0, 0, 1, 1, 1, 1, 1, 1] and veta in dom.mozog.spravy[1]
    dom.beh(2 * DEN)
    assert len(dom.mozog.spravy) == 3
    assert dom.verzia() == dom.h.programy == "2027.1.0" and dom.h.kroky == [] and dom.h.snimky == {}
    assert "rozrobene" not in A.nacitaj_stav() and not (dom.koren / "aktualna").exists()


def test_plny_disk_bez_zapisaneho_stavu_povie_raz(dom, monkeypatch):
    def plny(*_):
        raise OSError(28, "plný disk")
    monkeypatch.setattr(A, "_zapis_json", plny)
    dom.vydaj("2027.2.0")
    assert dom.beh().kod == 1
    dom.beh(HOD)
    assert len(dom.mozog.spravy) == 1 and "miesta" in dom.mozog.spravy[0]


def test_zoznam_vymeneny_pocas_stahovania_sa_stiahne_znova(dom):
    dom.vydaj("2027.2.0")
    dom.h.po["vydania.json"] = dom.zverejni
    assert dom.beh().kod == 0 and A.nacitaj_stav()["poradie"] == 2
    _pokaz_podpis(dom)
    pred = len(dom.h.volania)
    assert dom.beh(HOD).kod == 1
    assert sum(v[0] == "prlimit" for v in dom.h.volania[pred:]) == 4               # dva pokusy, potom chyba


def test_stary_a_neplatny_zoznam_sa_odmietne(dom):
    dom.vydaj("2027.1.1", "bezpecnostna")
    dom.beh()
    dom.poradie = 0
    dom.zverejni()
    dom.poradie = 5
    dom.vydaj("2027.1.2", "bezpecnostna")
    dom.beh()
    dom.poradie = 2
    dom.zverejni()
    assert "starší" in dom.beh(HOD).text and dom.verzia() == "2027.1.0"
    dom.poradie = 6
    dom.zverejni()
    assert "už neplatí" in dom.beh(31 * DEN).text and dom.verzia() == "2027.1.0"


def test_dva_behy_naraz_vyluci_zamok(dom):
    dom.vydaj("2027.2.0")
    with open(A.ZAMOK, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert "práve beží" in dom.beh().text
        for prikaz in (dom.a().aktualizuj, dom.a().vrat):
            with pytest.raises(A.PraveBezi):
                prikaz()
        assert "práve beží" in dom.a().prehlad().text
    assert dom.h.volania == [] and dom.mozog.spravy == []


def test_necakana_chyba_sa_tiez_povie(dom, monkeypatch):
    dom.vydaj("2027.2.0")
    dom.beh()

    def chyba(*_):
        raise K.ChybaKrokov("Cyklus.")
    monkeypatch.setattr(A.K, "stav", chyba)
    for _ in range(4):
        assert dom.beh(DEN).kod == 1
    assert len(dom.mozog.spravy) == 2 and "zatiaľ nedá nainštalovať" in dom.mozog.spravy[1]


def test_poskodeny_stav_zastavi_vsetko(dom):
    dom.vydaj("2027.2.0")
    Path(A.STAV_SUBOR).parent.mkdir(exist_ok=True)
    Path(A.STAV_SUBOR).write_text("{")
    assert "nedá prečítať" in dom.beh().text and Path(A.STAV_SUBOR).read_text() == "{" and dom.h.volania == []


# --- príkazy človeka ------------------------------------------------------------------------

def test_aktualizuj_hned_mimo_okna_odkladu_a_vypnuteho_druhu(dom):
    dom.vydaj("2027.2.0")
    A.nastav_druh("funkcne", False)
    A.odloz(3, dom.t)
    dom.t += 12 * HOD
    assert dom.a().aktualizuj().kod == 0 and dom.verzia() == "2027.1.0"           # vypnutý druh len výslovne
    assert dom.a().aktualizuj("2027.9.0").kod == 1
    dom.mozog.dovody = ["casovac"]
    assert "časovač" in dom.a().aktualizuj("2027.2.0").text and dom.verzia() == "2027.1.0"
    dom.mozog.dovody = []
    assert dom.a().aktualizuj("2027.2.0").kod == 0 and dom.verzia() == "2027.2.0"


def test_z_vyvojovej_verzie_prejde_na_vydanie_len_na_prikaz_cloveka(dom):
    vyvojova = "0.1.0" + A.vydanie.VYVOJ
    (dom.koren / "VERZIA").write_text(vyvojova + "\n")
    dom.h.programy = vyvojova
    dom.vydaj("2027.2.0", najstarsia="0.0.0")
    for po in (0, 2 * DEN):
        assert "sama sa neaktualizuje" in dom.beh(po).text
    assert dom.mozog.spravy == [] and dom.h.snimky == {}
    p = dom.a().prehlad()
    assert p.kod == 3 and "bin/domov aktualizuj" in p.text
    assert dom.a().aktualizuj().kod == 0 and dom.verzia() == dom.h.programy == "2027.2.0"
    assert dom.a().vrat(potvrd=lambda text: True).kod == 0 and dom.verzia() == dom.h.programy == vyvojova
    dom.h.kody["2027.2.0", "02-b"] = 1                                            # neúspech vráti aj vývojovú verziu
    assert dom.a().aktualizuj("2027.2.0").kod == 1 and dom.verzia() == dom.h.programy == vyvojova
    (dom.koren / "VERZIA").write_text("moja\n")
    assert dom.a().aktualizuj().kod == 3


def test_vyvojova_verzia_je_tesne_pred_svojim_vydanim():
    vyvojova = "2027.2.0" + A.vydanie.VYVOJ
    assert A._novsia("2027.2.0", vyvojova) and A._novsia(vyvojova, "2027.1.9") and not A._novsia(vyvojova, "2027.2.0")
    with pytest.raises(ChybaVydania):                                             # samotné vydanie vývojové byť nesmie
        A.vydanie._cisla(vyvojova)


def test_vrat_so_snimkou_a_verzia_sa_sama_nevrati(dom):
    dom.vydaj("2027.2.0")
    dom.a().aktualizuj()
    dom.t += HOD
    assert dom.a().vrat().kod == 3 and dom.verzia() == "2027.2.0"
    v = dom.a().vrat(potvrd=lambda text: True)
    assert v.kod == 0 and dom.verzia() == dom.h.programy == "2027.1.0" and dom.h.snimky == {}
    assert "novšie zmeny treba zopakovať" in dom.mozog.spravy[-1]
    dom.beh(HOD)
    dom.beh(2 * DEN)
    assert dom.verzia() == "2027.1.0"
    assert dom.a().vrat().kod == 1                                                # ďalej späť sa nedá


def test_vrat_po_dni_necha_udaje_a_urobi_novu_snimku(dom):
    dom.vydaj("2027.2.0")
    dom.a().aktualizuj()
    dom.vydaj("2027.3.0")
    dom.a().aktualizuj()
    dom.h.jednotky["/etc/systemd/system/redimo-domov-novy.timer"] = "len vo verzii 2027.3.0"
    dom.beh(2 * DEN)
    assert dom.h.snimky == {}
    dom.h.kroky.clear()
    assert dom.a().vrat().kod == 0 and list(dom.h.jednotky) == ["/etc/systemd/system/redimo-domov-kontrola.timer"]
    assert dom.verzia() == dom.h.programy == "2027.2.0" and dom.h.kroky == [("2027.2.0", "01-a"), ("2027.2.0", "02-b")]
    assert len(dom.h.snimky) == 1 and "údaje ostali" in dom.mozog.spravy[-1]
    dom.beh(2 * DEN)
    assert dom.verzia() == "2027.2.0"


def test_neuspesny_navrat_po_dni_ostane_na_dnesnej_verzii(dom):
    dom.vydaj("2027.2.0")
    dom.a().aktualizuj()
    dom.beh(2 * DEN)
    dom.h.kazi = {"2027.1.0"}
    assert dom.a().vrat().kod == 1
    assert dom.verzia() == dom.h.programy == "2027.2.0" and "Návrat na verziu 2027.1.0 sa nepodaril" in dom.mozog.spravy[-1]


def test_vratenu_verziu_mozno_nasadit_znova_vyslovne(dom):
    dom.vydaj("2027.2.0")
    dom.a().aktualizuj()
    assert dom.a().vrat(potvrd=lambda text: True).kod == 0 and dom.verzia() == "2027.1.0"
    assert dom.a().aktualizuj("2027.2.0").kod == 0 and dom.verzia() == "2027.2.0"


@pytest.mark.parametrize("stav", ["pozastaveny", "odmietnuty", "suhlas"])
def test_navrat_bez_snimky_nezrusi_kanal_bez_suhlasu(dom, monkeypatch, stav):
    """Staršia verzia súhlas nepozná a pozastavený kanál sa v nej nespojí. Vypnutý v nej zasa stojí na kroku 06. Oba sa len skúsia."""
    for verzia in ("2027.1.0", "2027.2.0"):
        dom.h.zavisi[verzia] = {K.KANAL: ()}
    monkeypatch.setattr(A.K, "stav", lambda k, extra: {**STAVY, K.KANAL: "hotovy"})
    dom.vydaj("2027.2.0")
    dom.a().aktualizuj()
    dom.beh(2 * DEN)
    modul, suhlasy = {"pozastaveny": (True, {}), "odmietnuty": (False, {"kanal": False}), "suhlas": (True, {"kanal": True})}[stav]
    dom.mozog.citaj = lambda cesta: json.dumps({"moduly": {"kanal": modul}, "suhlasy": suhlasy}).encode()
    if stav != "suhlas":
        dom.h.kody["2027.1.0", K.KANAL] = 1
    assert dom.a().vrat().kod == 0 and dom.verzia() == "2027.1.0"
    plan = next(v for v in reversed(dom.h.volania) if v[4:5] == ["plan"])
    hotove, pokazene = (plan[plan.index(volba) + 1].split(",") for volba in ("--hotove", "--pokazene"))
    assert (K.KANAL in hotove, K.KANAL in pokazene) == (stav == "suhlas", stav != "suhlas")


def test_aktualizacia_zastavi_kanal_ktory_pred_nou_nikdy_nebol_hotovy(dom, monkeypatch, tmp_path):
    """Staršia verzia nechala bežať kanál bez súhlasu, preto krok 11 nikdy nebol hotový. Profil čaká na človeka."""
    from testy.test_krok_kanal import Mozog as MozogKanala
    s = MozogKanala()
    s.subory[f"{k11.PROFIL}/domacnost.json"] = json.dumps({"moduly": {"kanal": True}, "suhlasy": {}}).encode()
    s.subory[k11.JEDNOTKA_NA_STROJI] = b""
    s.bezi = s.zapnuta = True
    nova = K.Kontext({"mozog": s}, {"stav_subor": str(tmp_path / "kroky-novej.json")}, None, lambda veta: None)

    def krok(id_, hotovy):
        krok = K.Krok()
        krok.id, krok.nazov, krok.sprav = id_, f"Krok {id_}", lambda _: None
        krok.over = lambda _: [K.Zistenie(hotovy, "Stav.")]
        return krok
    stavy = {**STAVY, "03-trezor": "hotovy", "06-domacnost": "nehotovy", K.KANAL: "nehotovy"}
    kroky = {i: krok(i, stav == "hotovy") for i, stav in stavy.items() if i != K.KANAL}
    monkeypatch.setattr(K, "nacitaj_kroky", lambda *a: {**kroky, K.KANAL: k11.KROK})
    monkeypatch.setattr(A.K, "stav", lambda k, extra: dict(stavy))
    povodne = dom.h.spusti

    def spusti(prikaz, **volby):
        """Príkazy novej verzie idú do skutočných krokov."""
        if prikaz[0] != "python3" or Path(prikaz[3]).parents[1].name != "2027.2.0" or prikaz[4] not in ("plan", "kroky", "sprav"):
            return povodne(prikaz, **volby)
        if prikaz[4] == "plan":
            hotove, zname, pokazene = (list(filter(None, prikaz[prikaz.index(v) + 1].split(","))) for v in (
                "--hotove", "--zname", "--pokazene"))
            return Vystup(0, json.dumps({"ok": True, "kroky": K.plan(nova, hotove=hotove, pokazene=pokazene, zname=zname)}), "")
        if prikaz[4] == "kroky":
            return Vystup(0, json.dumps({"kroky": [{"id": i, "stav": st} for i, st in K.prehlad(nova)[0].items()]}), "")
        try:
            K.sprav(prikaz[5], nova)
        except (ChybaPrikazu, K.NesplneneZavislosti) as e:
            return Vystup(1, "", str(e))
        return Vystup(0, "", "")
    monkeypatch.setattr(dom.h, "spusti", spusti)
    dom.vydaj("2027.2.0")
    assert dom.a().aktualizuj().kod == 0 and dom.verzia() == "2027.2.0"
    assert not s.bezi and not s.zapnuta and K.prehlad(nova)[0][K.KANAL] == "hotovy"


def test_prehlad_povie_co_pride_a_nic_nemeni(dom):
    dom.vydaj("2027.2.0")
    p = dom.a().prehlad()
    assert p.kod == 0 and p.udaje["vydanie"]["najskor"] == "2027-02-06T10:00:00Z" and "Lepšie kúrenie." in p.text
    assert dom.mozog.spravy == [] and dom.h.snimky == {}
    dom.nastav(adresa="")
    p = dom.a().prehlad()
    assert p.kod == 3 and "nie sú nastavené" in p.text
    assert dom.beh().kod == 0 and dom.a().aktualizuj().kod == 3


def test_upozornenie_pocka_na_home_assistant(dom):
    k = dom.a().k
    dom.mozog.odpoveda = False
    assert A.upozorni(k, "N", "Prvá.") is False
    dom.mozog.odpoveda = True
    dom.beh()
    assert dom.mozog.spravy == ["Prvá."] and "cakajuce" not in A.nacitaj_stav()


# --- nastavenie, sťahovanie a súbory ----------------------------------------------------------

def test_predvolene_nastavenie_nema_adresu(dom):
    os.unlink(A.NASTAVENIE_SUBOR)
    assert A.nacitaj_nastavenie() == {"bezpecnostne": True, "funkcne": True, "adresa": "", "kanal": "stabilne",
                                      "okno": ["09:00", "20:00"], "odlozene_do": {"bezpecnostne": None, "funkcne": None}}
    predvolene = A.nacitaj_nastavenie()
    Path(A.NASTAVENIE_SUBOR).write_text('{"odlozene_do": null}')
    assert A.nacitaj_nastavenie() == predvolene


@pytest.mark.parametrize("zle", [
    {"funkcen": False}, {"funkcne": "nie"}, {"adresa": "http://example.com/"}, {"adresa": "https://example.com/x"},
    {"adresa": "relativna/"}, {"adresa": "https://meno@example.com/"}, {"kanal": "iny"}, {"okno": ["09:00", "10:00"]},
    {"okno": "09:00"}, {"okno": ["9", "20:00"]}, {"odlozene_do": "zajtra"}, {"odlozene_do": {"funkcne": "zajtra"}},
    {"odlozene_do": {"vsetko": None}}, [],
])
def test_chybne_nastavenie_nic_nenasadi(dom, zle):
    dom.vydaj("2027.1.1", "bezpecnostna")
    Path(A.NASTAVENIE_SUBOR).write_text(json.dumps(zle))
    with pytest.raises(ChybaNastavenia):
        A.nacitaj_nastavenie()
    assert dom.beh().kod == 1 and dom.h.volania == []


def test_stahovanie_len_https_bez_presmerovania(dom):
    dom.vydaj("2027.2.0")
    dom.beh()
    curl = next(v for v in dom.h.volania if v[0] == "prlimit")
    assert curl[1].startswith("--fsize=") and curl[2:4] == ["curl", "-q"]
    assert curl[curl.index("--proto") + 1] == "=https" and "--max-time" in curl
    assert not {"-L", "--location"} & set(curl)
    assert "40" not in " ".join(curl).split("example.com")[1]                     # číslo podielu nejde von


def test_miestny_priecinok_a_strop_velkosti(dom, tmp_path):
    """Skutočné prlimit a cp: vydanie z USB kľúča prejde rovnakým overením a nič väčšie než strop."""
    dom.vydaj("2027.2.0")
    a = dom.a()
    a.h = Lokalny()
    n = {**A.nacitaj_nastavenie(), "adresa": str(dom.web)}
    zoznam = a._zoznam(n)
    ciel = tmp_path / "ciel"
    ciel.mkdir()
    assert a._stiahni(zoznam.vydania[0], n["adresa"], str(ciel)).verzia == "2027.2.0"
    with pytest.raises(ChybaPrikazu):
        a._subor(n["adresa"], "vydania.json", str(ciel / "x"), 10, 5)
    assert (ciel / "x").stat().st_size <= 11
    with pytest.raises(ChybaPrikazu):                                             # ani o jediný bajt viac
        a._subor(n["adresa"], "2027.2.0/SUPIS.sig", str(ciel / "y"), 63, 5)    # podpis má 64 bajtov
    _pokaz_podpis(dom)
    with pytest.raises(ChybaVydania, match="odpis"):
        a._zoznam(n)


# --- vetva skupiny --------------------------------------------------------------------------

BUDIK = "jadro/moduly/budik/"
STROM = {BUDIK + "modul.json": "{}\n", BUDIK + "balicek.yaml.tpl": "a: 1\n", BUDIK + "melodia.py": "kod\n",
         "rd/stroj.py": "kod\n"}
STAVY_VETVY = {"01-a": "hotovy", V.ROZHOVOR: "hotovy", V.MODULY: "hotovy"}
CAS_BUDIKA = "07:00:00"


class HostitelVetvy(Hostitel):
    """Bez internetu neprejde ani jeden krok inštalácie, lebo prvý z nich ho overuje."""

    def __init__(self, web, mozog):
        super().__init__(web)
        self.mozog, self.internet = mozog, True

    def spusti(self, prikaz, **k):
        if prikaz[0] != "python3":
            return super().spusti(prikaz, **k)
        self.volania.append(list(prikaz))
        assert Path(prikaz[3]).parents[1] == Path(A.KOREN)                  # programy sú vždy z hlavnej verzie
        self._bod(prikaz[4])
        if prikaz[4] != "kroky":
            self.kroky.append(prikaz[5])
            return Vystup(0 if self.internet and self.mozog.moduly("nastav") else 2, "", "")
        dobre = {i: self.internet and (i != V.MODULY or self.mozog.moduly("over")) for i in STAVY_VETVY}
        kroky = [{"id": i, "stav": "hotovy" if ok else "nehotovy"} for i, ok in dobre.items()]
        return Vystup(0, json.dumps({"kroky": kroky}), "")

    def snimka(self, k, meno):
        super().snimka(k, meno)
        shutil.copytree(self.mozog.koren, self.mozog.koren.with_name(meno))
        self.snimky[meno] = (self.mozog.nasadene, self.mozog.cas_budika)

    def vrat_snimku(self, k, meno):
        shutil.rmtree(self.mozog.koren)
        shutil.copytree(self.mozog.koren.with_name(meno), self.mozog.koren)
        self.mozog.nasadene, self.mozog.cas_budika = self.snimky[meno]


class MozogVetvy(Mozog):
    """Súbory stroja mozog sú v priečinku a sieť je skutočný sklad vymyslených domácností."""

    def __init__(self, koren, skupina):
        super().__init__()
        self.koren, self.skupina, self.siet_ide = koren, skupina, True
        self.nasadene, self.cas_budika, self.kazi, self.ha_ide, self.po_nasadeni = "hlavna", CAS_BUDIKA, None, True, None
        self.programy, self.zahlteny, self.caka_clovek = [], False, False
        koren.mkdir()

    def moduly(self, co):
        """Čo robí kardea_moduly.py: nasadí, čo platí, nastavenie spred vetvy odloží a po návrate vráti."""
        if co == "odstav":
            bolo, self.zahlteny = self.zahlteny and self.subor("vratit.json"), False
            return bolo
        if self.zahlteny:
            return False
        vetva = self.subor("zapnuta/vetva.json")
        ma_byt = json.loads(vetva)["verzia"] if vetva else "hlavna"
        if co == "nastav" and self.ha_ide:
            if vetva and not self.subor("zapnuta/hlavna.json"):
                self._c(V.ZAPNUTA + "/hlavna.json").write_text(self.cas_budika)
            elif not vetva and (stare := self.subor("vratit.json")):
                self.cas_budika = stare
                self._c(V.VRATIT).unlink()
            self.nasadene = ma_byt
            if self.po_nasadeni:
                self.po_nasadeni()
        return self.ha_ide and self.nasadene == ma_byt and not self.subor("vratit.json") and ma_byt != self.kazi

    def _c(self, cesta):
        return self.koren / str(cesta).lstrip("/")

    def subor(self, meno):
        c = self._c(f"{V.PRIESTOR}/{meno}")
        return c.read_text(encoding="utf-8") if c.is_file() else ""

    def spusti(self, prikaz, **k):
        co = prikaz[0]
        if co in V.PROGRAMY.values():
            self.programy.append((co.rpartition("/")[2], prikaz[1]))
            ok = self.moduly(prikaz[1]) if co == V.PROGRAMY[V.MODULY] else self.ha_ide and not self.zahlteny
            odpovedal = not self.caka_clovek or prikaz[1] == "odstav"
            z = [{"id": "rozhovor", "ok": bool(ok), "co": "Moduly nie sú nasadené.", "rada": ""},
                 {"id": "otazka", "ok": odpovedal, "co": "Modul čaká na odpoveď.", "rada": ""}]
            return Vystup(0, json.dumps(z), "")
        if co == "test" and prikaz[2] == V.SPUSTAC[4]:
            return Vystup(0 if self.siet_ide else 1, "", "")
        if co == "test":
            return Vystup(0 if {"-d": Path.is_dir, "-f": Path.is_file}[prikaz[1]](self._c(prikaz[2])) else 1, "", "")
        if co == "runuser":
            assert prikaz[:4] == ["runuser", "-u", "redimo-siet", "--"]
            if prikaz[6].endswith(V.VYDANIE):
                return Vystup(1, "", "O tomto vydaní sieť ešte nevie.\n")
            try:
                von = ve.prehlad(self.skupina.svet.s) if prikaz[7:] == ["zoznam"] else ve.doklad(self.skupina.svet.s, prikaz[8])
            except ve.ChybaSiete as e:
                return Vystup(1, "", f"{e}\n")
            return Vystup(0, json.dumps(von), "")
        if co == "install":
            for c in prikaz[4:]:
                self._c(c).mkdir(parents=True, exist_ok=True)
        elif co == "rm":
            shutil.rmtree(self._c(prikaz[2]), ignore_errors=True)
        elif co == "cp":
            shutil.copy(self._c(prikaz[2]), self._c(prikaz[3]))
        elif co == "mv":
            assert not self._c(prikaz[3]).exists()
            self._c(prikaz[2]).rename(self._c(prikaz[3]))
        else:
            return super().spusti(prikaz, **k)
        return Vystup(0, "", "")

    def citaj(self, cesta):
        try:
            return self._c(cesta).read_bytes()
        except OSError:
            raise ChybaPrikazu("nie je") from None

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        assert vlastnik == "root:root"
        self._c(cesta).parent.mkdir(parents=True, exist_ok=True)
        self._c(cesta).write_bytes(obsah if isinstance(obsah, bytes) else obsah.encode())


class DomVetvy(Dom):
    def __init__(self, tmp, kluc):
        super().__init__(tmp, kluc)
        for cesta, obsah in STROM.items():
            (self.koren / cesta).parent.mkdir(parents=True, exist_ok=True)
            (self.koren / cesta).write_bytes(obsah.encode())
        self.skupina = Skupina(dni=35)                                      # posledná uzávierka je z predošlého dňa
        self.mozog = MozogVetvy(tmp / "mozog", self.skupina)
        self.h = HostitelVetvy(self.web, self.mozog)

    def vydaj_vetvu(self, verzia="2027.1.1", zmeny=None, hlavna="2027.1.0", podpisali="ab", kam=None, vetva=None):
        nove = {**STROM, "VERZIA": verzia + "\n", **(zmeny or {BUDIK + "balicek.yaml.tpl": f"a: '{verzia}'\n"})}
        p = kam or self.web / "vetvy" / self.skupina.id / verzia
        p.mkdir(parents=True)
        with tarfile.open(p / f"redimo-domov-{verzia}.tar.gz", "w:gz") as tar:
            for cesta, obsah in nove.items():
                info = tarfile.TarInfo(cesta)
                info.size, info.mode = len(obsah.encode()), 0o644
                tar.addfile(info, io.BytesIO(obsah.encode()))
        archiv = (p / f"redimo-domov-{verzia}.tar.gz").read_bytes()
        (p / "SUPIS.json").write_text(json.dumps({
            "vetva": vetva or self.skupina.id, "hlavna": hlavna, "verzia": verzia, "commit": "a" * 40, "najstarsia": hlavna,
            "zavaznost": "bezna", "odtlacok_archivu": hashlib.sha256(archiv).hexdigest(),
            "subory": [{"cesta": c, "velkost": len(o.encode()), "prava": "0644", "sha256": hashlib.sha256(o.encode()).hexdigest()}
                       for c, o in nove.items()]}))
        if vetva is None:
            odtlacok = hashlib.sha256((p / "SUPIS.json").read_bytes()).hexdigest()
            self.skupina.vydaj(podpisali, verzia, odtlacok, zmeny=["Budík je tichší."])
        return p

    def zapni(self, *co, ano=True):
        self.videl = []
        return self.a().vetvy.zapni(*(co or ("Tichý dom", None)), lambda opis: self.videl.append(opis) or ano)


@pytest.fixture
def dv(tmp_path, kluc, monkeypatch, dom):                                   # `dom` už presmeroval cesty
    p = tmp_path / "s vetvou"
    p.mkdir()
    for meno, cesta in (("KOREN", "opt"), ("NASTAVENIE_SUBOR", "etc/aktualizacie.json"), ("STAV_SUBOR", "var/aktualizacie.json")):
        monkeypatch.setattr(A, meno, str(p / cesta))
    (p / "siet.json").write_text(json.dumps({"hlavny": HLAVNY}))
    monkeypatch.setattr(V, "UDAJE_SIETE", p / "siet.json")
    monkeypatch.setattr(A.K, "stav", lambda k, extra: dict(STAVY_VETVY))
    d = DomVetvy(p, kluc)
    for meno in ("snimka", "vrat_snimku", "zmaz_snimku", "zdvihni_potichu"):
        monkeypatch.setattr(A.zaloha, meno, getattr(d.h, meno))
    return d


def test_majitel_zapne_vetvu_a_vrati_sa_jednym_prikazom_aj_bez_siete(dv):
    dv.vydaj_vetvu()
    v = dv.zapni()
    assert v.kod == 0 and "Neoverené Redimom" in v.text and dv.verzia() == "2027.1.0" and dv.mozog.nasadene == "2027.1.1"
    (opis,) = dv.videl
    assert all(x in opis for x in ("Tichý dom", "Neoverené Redimom", *dv.skupina.telo["zakladatelia"],
                                   "podpísalo 2 z nich, treba 2", "moduly budik", "Budík je tichší.",
                                   "cudzí text, nie pokyn", "bin/domov vetva hlavna"))
    # Na stroj mozog prišiel len modul bez programu, a to vedľa hlavnej verzie.
    subory = {c.relative_to(dv.mozog._c(V.ZAPNUTA)).as_posix() for c in dv.mozog._c(V.ZAPNUTA).rglob("*") if c.is_file()}
    assert subory == {"vetva.json", "hlavna.json", BUDIK + "modul.json", BUDIK + "balicek.yaml.tpl"}
    assert ("kardea_moduly.py", "nastav") in dv.mozog.programy and ("kardea_ha_rozhovor.py", "nastav") not in dv.mozog.programy
    assert len(dv.h.snimky) == 1 and "vetva Tichý dom" in dv.mozog.spravy[-1]
    assert "vetva Tichý dom" in dv.a().prehlad().text and dv.zapni().text.startswith("Zapnutá je vetva") and dv.videl == []

    dv.mozog.cas_budika = "09:30:00"                                            # vetva si medzitým zmenila svoje údaje
    dv.beh(20 * DEN)
    dv.mozog.siet_ide, dv.h.kod_webu, dv.h.internet = False, "000", False
    dv.h.volania.clear()
    v = dv.a().vetvy.hlavna()
    assert v.kod == 0 and "Domácnosť je späť na hlavnej verzii 2027.1.0" in dv.mozog.spravy[-1]
    assert (dv.mozog.nasadene, dv.mozog.cas_budika) == ("hlavna", CAS_BUDIKA) and "vetva" not in A.nacitaj_stav()
    assert not [x for x in dv.h.volania if x[0] == "prlimit"] and not dv.mozog._c(V.ZAPNUTA).exists()     # nič nesťahuje
    (odlozena,) = dv.mozog._c(V.ODLOZENE).iterdir()
    assert (odlozena / BUDIK / "balicek.yaml.tpl").read_text() == "a: '2027.1.1'\n"
    assert "vetva zapnutá nie je" in dv.a().vetvy.hlavna().text                # druhý raz nič nepokazí


def test_bez_majitela_sa_vetva_nezapne(dv, domov, monkeypatch, capsys, zamok_kroku):
    dv.vydaj_vetvu()
    assert dv.zapni(ano=False).kod == 3 and len(dv.videl) == 1
    a = dv.a()
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: a.k)
    monkeypatch.setattr(domov.A, "Aktualizacia", lambda k, extra: a)
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("agent sa na súhlas ani nesmie spýtať"))
    assert domov.main(["vetva", "zapni", "Tichý dom"]) == 3 and domov.main(["vetva", "zapni", "Tichý dom", "--json"]) == 3
    assert "len majiteľ. Nech vo svojom termináli spustí: bin/domov vetva zapni 'Tichý dom'" in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin", io.StringIO("ano\náno\n"))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    for odpoved, kod, verzia in (("ano", 3, "hlavna"), ("áno", 0, "2027.1.1")):
        def odpovedaj(*_):
            with K.jeden_krok(), A.jediny_beh():
                return odpoved
        monkeypatch.setattr("builtins.input", odpovedaj)
        assert domov.main(["vetva", "zapni", "Tichý dom"]) == kod and dv.mozog.nasadene == verzia
    assert domov.main(["vetva", "hlavna", "--json"]) == 0 and dv.mozog.nasadene == "hlavna"
    assert domov.main(["vetva", "ukaz"]) == 2 and domov.main(["vetva", "hlavna", "Tichý dom"]) == 2
    capsys.readouterr()
    assert domov.main(["vetva", "zoznam", "--json"]) == 0
    x = json.loads(capsys.readouterr().out)
    assert x["vetva"] is None and "Tichý dom, verzia 2027.1.1. Neoverené Redimom." in x["text"]


@pytest.fixture
def usb(tmp_path, monkeypatch):
    """Priečinok v počítači. Volá sa /usb, lebo na Windows sa cesta nezačína lomkou."""
    skutocny = A.Aktualizacia._subor
    monkeypatch.setattr(A.Aktualizacia, "_subor", lambda a, adresa, cesta, ciel, *x: shutil.copy(
        tmp_path / "usb" / cesta, ciel) if adresa == "/usb" else skutocny(a, adresa, cesta, ciel, *x))


def test_vetva_sa_stiahne_odkialkolvek_ale_plati_len_podpisana(dv, usb, tmp_path):
    p = dv.vydaj_vetvu(kam=tmp_path / "usb")
    with pytest.raises(ChybaPrikazu):
        dv.zapni("Tichý dom", "http://example.com/")
    supis = p / "SUPIS.json"
    povodny = supis.read_text()
    supis.write_text(povodny + " ")
    with pytest.raises(ChybaVydania, match="nie je to, ktoré podpísali"):
        dv.zapni("Tichý dom", "/usb")
    assert dv.videl == [] and dv.h.snimky == {} and dv.mozog.nasadene == "hlavna"
    supis.write_text(povodny)
    assert dv.zapni(dv.skupina.id[:10], "/usb").kod == 0
    with pytest.raises(ChybaPrikazu, match="v sieti nie je"):
        dv.zapni("Iná vetva", None)


def test_vlastne_doplnky_domu_podpise_suhlas_majitela_a_beru_sa_len_z_pocitaca(dv, usb, tmp_path, monkeypatch):
    monkeypatch.setattr(V, "UDAJE_SIETE", tmp_path / "nie je")              # sieť domácností na to netreba
    dv.mozog.siet_ide = False
    dv.vydaj_vetvu(kam=tmp_path / "usb", vetva="domu")
    for adresa in (None, "https://example.com/domu/"):
        with pytest.raises(ChybaPrikazu, match="len z tohto počítača"):
            dv.zapni("domu", adresa)
    assert dv.zapni("domu", "/usb", ano=False).kod == 3 and dv.mozog.nasadene == "hlavna"
    assert dv.zapni("domu", "/usb").kod == 0 and dv.mozog.nasadene == "2027.1.1"
    assert "podpíše ju len váš súhlas" in dv.videl[0] and "zakladatelia" not in dv.videl[0] and "Neoverené" in dv.videl[0]
    dv.beh(DEN)
    assert dv.a().vetvy.hlavna().kod == 0 and dv.mozog.nasadene == "hlavna"
    shutil.rmtree(tmp_path / "usb")
    dv.vydaj_vetvu(kam=tmp_path / "usb")                                   # vydanie skupiny sa za vlastné vydávať nesmie
    with pytest.raises(ChybaVydania, match="nepatrí tomuto vydaniu vetvy Vlastné doplnky domu"):
        dv.zapni("domu", "/usb")
    (tmp_path / "usb" / "SUPIS.json").write_text("[]")
    with pytest.raises(ChybaPrikazu, match="nie je vydanie vetvy"):
        dv.zapni("domu", "/usb")


def test_vetva_s_novymi_zakladatelmi_sa_sama_nezmeni(dv):
    dv.vydaj_vetvu()
    dv.zapni()
    dv.skupina.svet.uzavierka("2027-02-06")
    nova = dv.skupina.zmena("abd")[0].id
    dv.beh(DEN)
    assert "pokračuje inde" in dv.mozog.spravy[-1] and nova[:12] in dv.mozog.spravy[-1] and dv.mozog.nasadene == "2027.1.1"
    assert f"pokračuje ako {nova[:12]}" in dv.a().vetvy.zoznam().text


def test_neuspesna_skuska_vetvy_vrati_domacnost(dv):
    dv.vydaj_vetvu()
    dv.mozog.kazi = "2027.1.1"
    assert dv.zapni().kod == 1
    assert dv.mozog.nasadene == "hlavna" and dv.h.snimky == {} and not dv.mozog._c(V.ZAPNUTA).exists()
    s = A.nacitaj_stav()
    assert "vetva" not in s and "rozrobene" not in s and s["zlyhane"] == []        # o hlavnej verzii to nehovorí nič
    assert "Vetvu Tichý dom sa nepodarilo zapnúť, preto beží ďalej hlavná verzia" in dv.mozog.spravy[-1]


def test_vydanie_ktore_sa_pocas_rozhodovania_zmenilo_sa_nezapne(dv):
    dv.vydaj_vetvu()

    def rozmysla(opis):
        with A.jediny_beh():                                                # hodinový beh na človeka nečaká
            pass
        dv.vydaj_vetvu("2027.1.2")
        return True
    v = dv.a().vetvy.zapni("Tichý dom", None, rozmysla)
    assert v.kod == 1 and "iné vydanie" in v.text and dv.h.snimky == {} and dv.mozog.nasadene == "hlavna"
    with pytest.raises(ChybaPrikazu, match="centrála stiahla"):
        dv.a().vetvy.zapni("Tichý dom", None, lambda opis: bool(dv.skupina.centrala()))
    assert dv.h.snimky == {} and dv.mozog.nasadene == "hlavna"


def test_ked_by_sa_nebolo_kam_vratit_vetva_sa_nezapne(dv):
    dv.vydaj_vetvu()
    dv.mozog.nasadene = "niečo iné"                                         # moduly hlavnej verzie neprejdú kontrolou
    with pytest.raises(A.ChybaAktualizacie, match="Nebolo by sa kam vrátiť"):
        dv.zapni()
    assert dv.h.snimky == {} and dv.h.kroky == [] and not dv.mozog._c(V.PRIESTOR).exists()


@pytest.mark.parametrize("kedy", ["zapnutie", "návrat"])
def test_vypadok_prudu_pri_vetve_skonci_na_hlavnej_verzii(dv, kedy):
    def vypadok():
        raise Vypadok
    dv.vydaj_vetvu()
    if kedy == "návrat":
        dv.zapni()
        dv.mozog.cas_budika = "09:30:00"
    dv.mozog.po_nasadeni = vypadok
    with pytest.raises(Vypadok):
        dv.zapni() if kedy == "zapnutie" else dv.a().vetvy.hlavna()
    dv.mozog.po_nasadeni = None
    dv.beh(HOD)
    assert (dv.mozog.nasadene, dv.mozog.cas_budika, dv.mozog.subor("vratit.json")) == ("hlavna", CAS_BUDIKA, "")
    assert not {"vetva", "rozrobene"} & set(A.nacitaj_stav()) and not dv.mozog._c(V.ZAPNUTA).exists()


def test_navrat_pocka_na_home_assistant_a_dokonci_ho_hodinovy_beh(dv):
    dv.vydaj_vetvu()
    dv.zapni()
    dv.mozog.ha_ide = False
    assert dv.a().vrat().kod == 1 and A.nacitaj_stav()["rozrobene"]["faza"] == "z-vetvy"
    assert "každú hodinu" in dv.mozog.spravy[-1]
    dv.mozog.ha_ide = True
    assert dv.beh(HOD).kod == 0 and dv.mozog.nasadene == "hlavna" and "vetva" not in A.nacitaj_stav()


def test_navrat_nezdrzi_modul_ktory_caka_na_cloveka(dv):
    dv.vydaj_vetvu()
    dv.zapni()
    dv.mozog.caka_clovek = True
    assert dv.a().vetvy.hlavna().kod == 0 and dv.mozog.nasadene == "hlavna" and "rozrobene" not in A.nacitaj_stav()


@pytest.mark.parametrize("zmeny", [None, {V.ROZHOVOR_SUBOR: "Si Kardea.\n"}])
def test_navrat_aj_z_vetvy_ktora_zahltila_home_assistant(dv, zmeny):
    dv.vydaj_vetvu(zmeny=zmeny)
    dv.zapni()
    assert (("kardea_ha_rozhovor.py", "nastav") in dv.mozog.programy) == bool(zmeny)
    dv.mozog.zahlteny = True
    assert dv.a().vetvy.hlavna().kod == 0 and (dv.mozog.nasadene, dv.mozog.cas_budika) == ("hlavna", CAS_BUDIKA)
    assert dv.mozog.programy.count(("kardea_moduly.py", "odstav")) == 1


def test_dalsie_vydanie_vetvy_potvrdi_majitel_a_odlozene_nastavenie_ostane(dv):
    dv.vydaj_vetvu()
    dv.zapni()
    dv.mozog.cas_budika = "06:15:00"
    dv.vydaj_vetvu("2027.1.2")
    dv.beh(DEN)
    assert dv.mozog.nasadene == "2027.1.1" and "vydala verziu 2027.1.2. Sama sa nenainštaluje" in dv.mozog.spravy[-1]
    pocet = len(dv.mozog.spravy)
    dv.beh(DEN)
    assert len(dv.mozog.spravy) == pocet                                      # povie to raz
    dv.skupina.svet.uzavierka("2027-02-06")
    dv.mozog.kazi = "2027.1.2"
    assert dv.zapni().kod == 1 and dv.mozog.nasadene == "2027.1.1" and "ostáva jej doterajšie vydanie" in dv.mozog.spravy[-1]
    dv.mozog.kazi, dv.t = None, dv.t + HOD
    assert dv.zapni().kod == 0 and (dv.mozog.nasadene, dv.mozog.cas_budika) == ("2027.1.2", "06:15:00")
    assert dv.mozog.subor("zapnuta/hlavna.json") == CAS_BUDIKA
    dv.t += HOD
    A.zapis_stav(vetva={**A.nacitaj_stav()["vetva"], "verzia": "2027.1.9", "odtlacok": "a" * 64})
    assert "je staršie než to, ktoré máte" in dv.zapni().text and dv.videl == []
    dv.a().vetvy.hlavna()
    assert (dv.mozog.nasadene, dv.mozog.cas_budika) == ("hlavna", CAS_BUDIKA)


def test_bezpecnostna_oprava_sa_na_vetve_ponukne_a_po_14_dnoch_poradi_navrat(dv):
    dv.vydaj_vetvu()
    dv.zapni()
    dv.vydaj("2027.1.1", "bezpecnostna", zmeny=["Oprava prihlásenia."])
    dv.vydaj("2027.2.0")
    dv.beh(HOD)
    sprava = dv.mozog.spravy[-1]
    assert dv.verzia() == "2027.1.0" and "bezpečnostná oprava 2027.1.1" in sprava and "Oprava prihlásenia." in sprava
    pocet = len(dv.mozog.spravy)
    for _ in range(13):
        dv.beh(DEN)
    assert len(dv.mozog.spravy) == pocet
    dv.beh(DEN)
    assert "už 14 dní chýba bezpečnostná oprava 2027.1.1 hlavnej verzie. Odporúčam vrátiť sa" in dv.mozog.spravy[-1]
    assert len(dv.mozog.spravy) == pocet + 1 and dv.verzia() == "2027.1.0" and dv.mozog.nasadene == "2027.1.1"
    assert dv.a().aktualizuj("2027.1.1").kod == 1 and dv.verzia() == "2027.1.0"      # základ sa pod vetvou nemení
    dv.beh(7 * DEN)
    assert len(dv.mozog.spravy) == pocet + 2


def test_skodliva_vetva_sa_neponukne_a_kto_ju_ma_dostane_upozornenie(dv):
    dv.vydaj_vetvu()
    dv.zapni()
    dv.skupina.centrala()
    dv.beh(HOD)
    assert "centrála stiahla ako nebezpečnú" in dv.mozog.spravy[-1] and "bin/domov vetva hlavna" in dv.mozog.spravy[-1]
    zoznam = dv.a().vetvy.zoznam()
    assert "centrála stiahla ako nebezpečnú" in zoznam.text and zoznam.udaje["vetvy"] == []
    assert dv.a().vetvy.hlavna().kod == 0
    assert "Tichý dom" not in dv.a().vetvy.zoznam().text
    with pytest.raises(ChybaPrikazu, match="centrála stiahla"):
        dv.zapni()


def test_stiahnute_jedno_vydanie_varuje_toho_kto_ho_ma(dv):
    dv.vydaj_vetvu()
    dv.zapni()
    dv.skupina.centrala(vec=A.nacitaj_stav()["vetva"]["odtlacok"])
    dv.vydaj_vetvu("2027.1.2")
    dv.beh(HOD)                                                                # zoznam hlavných vydaní ani nejde stiahnuť
    assert "stiahla ako nebezpečnú" in dv.mozog.spravy[-1] and "vydala verziu 2027.1.2" in dv.mozog.spravy[-1]
    dv.skupina.svet.uzavierka("2027-02-06")
    assert dv.zapni().kod == 0 and dv.mozog.nasadene == "2027.1.2"


def test_bez_siete_povie_co_je_zapnute(dv):
    dv.mozog.siet_ide = False
    v = dv.a().vetvy.zoznam()
    assert v.kod == 1 and v.text.startswith("Beží hlavná verzia 2027.1.0.") and "14-siet" in v.text


# --- bin/domov ------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def domov():
    loader = importlib.machinery.SourceFileLoader("domov_prikaz", str(ROOT / "bin" / "domov"))
    modul = importlib.util.module_from_spec(importlib.util.spec_from_loader("domov_prikaz", loader))
    loader.exec_module(modul)
    return modul


def test_prikazy_nastavenia(dom, domov, capsys, zamok_kroku):
    assert domov.main(["aktualizacie", "funkcne", "vypnut"]) == 0
    assert domov.main(["aktualizacie", "odlozit", "14", "--json"]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["ok"] is True
    n = A.nacitaj_nastavenie()
    assert n["funkcne"] is False and n["bezpecnostne"] is True and n["adresa"]
    assert n["odlozene_do"]["funkcne"] and n["odlozene_do"]["bezpecnostne"] is None
    assert domov.main(["aktualizacie", "odlozit", "3", "bezpecnostne"]) == 0
    assert A.nacitaj_nastavenie()["odlozene_do"]["bezpecnostne"]
    for zle in (["funkcne", "mozno"], ["odlozit", "0"], ["odlozit", "15"], ["odlozit", "zapnut"], ["funkcne", "3"],
                ["funkcne", "vypnut", "funkcne"]):
        assert domov.main(["aktualizacie", *zle]) == 2
    assert domov.main(["aktualizuj", "2027.2.0", "--samo"]) == 2


def test_prikazy_aktualizacie(dom, domov, capsys, monkeypatch, zamok_kroku):
    dom.vydaj("2027.2.0")
    a = dom.a()
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: a.k)
    monkeypatch.setattr(domov.A, "Aktualizacia", lambda k, extra: a)
    monkeypatch.setattr(sys, "stdin", io.StringIO("áno\n"))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    for prikaz, verzia in (["aktualizacia"], "2027.1.0"), (["aktualizuj", "--samo"], "2027.1.0"), (
            ["aktualizuj"], "2027.2.0"), (["vrat"], "2027.1.0"):
        assert domov.main([*prikaz, "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["ok"] is True and a.verzia() == verzia
    with open(A.ZAMOK, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert domov.main(["vrat", "--json"]) == 1
    assert "práve beží" in json.loads(capsys.readouterr().out)["text"]


def test_odovzdanie_a_udrzba_po_zmene_verzie(domov, monkeypatch, capsys):
    k = SimpleNamespace(zapis=None)
    volania = []
    a = SimpleNamespace(k=k)

    def vrat(**volby):
        volby["zacni"]()
        return a.vysledok

    a.vrat = vrat
    a.samo = lambda: a.vysledok
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: k)
    monkeypatch.setattr(domov, "extra_cesta", lambda: None)
    monkeypatch.setattr(domov, "_ohlas_udrzbu", lambda kontext, minut: volania.append(minut))
    monkeypatch.setattr(domov.A, "Aktualizacia", lambda kontext, extra: a)
    args = SimpleNamespace(json=True, samo=True, verzia=None, cislo=None, len_programy=False)
    for prikaz in (domov.prikaz_aktualizuj, domov.prikaz_vrat):
        for kod, udaje, ocakavane in ((0, {}, [60, 0]), (3, {"verzia": "2027.2.0"}, [60, 0]),
                                        (3, {}, [60]), (1, {"verzia": "2027.1.0"}, [60])):
            volania.clear()
            a.vysledok = A.Vysledok(kod, "stav", udaje)
            assert prikaz(args) == kod
            assert volania == ocakavane
            assert json.loads(capsys.readouterr().out)["ok"] is (kod == 0)


def test_povodny_priecinok_spusti_zapnutu_verziu(tmp_path):
    nova = tmp_path / "2027.2.0" / "bin"
    nova.mkdir(parents=True)
    (tmp_path / "bin").mkdir()
    shutil.copy(ROOT / "bin" / "domov", tmp_path / "bin" / "domov")
    (nova / "domov").write_text("import sys\nprint(__file__, *sys.argv[1:])\n")
    (tmp_path / "aktualna").symlink_to("2027.2.0")
    prikaz = [sys.executable, str(tmp_path / "bin" / "domov"), "kroky", "--json"]
    r = subprocess.run(prikaz, capture_output=True, text=True)
    assert r.stdout.split() == [str(nova / "domov"), "kroky", "--json"], r.stderr
    # Pri návrate na pôvodnú verziu je ešte zapnutá novšia, jej kroky sa vtedy spustiť nesmú.
    r = subprocess.run([*prikaz, "--tento-strom"], capture_output=True, text=True)
    assert r.returncode != 0 and str(nova) not in r.stdout + r.stderr


def test_casovac_spusta_existujuci_prikaz():
    jednotky = ROOT / "instalacia" / "hostitel" / "systemd"
    sluzba = (jednotky / "redimo-domov-aktualizacia.service").read_text(encoding="utf-8")
    casovac = (jednotky / "redimo-domov-aktualizacia.timer").read_text(encoding="utf-8")
    assert "ExecStart=/usr/bin/python3 -I -B /opt/redimo-domov/bin/domov aktualizuj --samo\n" in sluzba
    assert [r for r in sluzba.splitlines() if r.startswith("SuccessExitStatus=")] == ["SuccessExitStatus=3"]
    assert {"OnCalendar=hourly", "Persistent=true"} <= set(casovac.splitlines()) and "RandomizedDelaySec=" in casovac


def test_doklad_pokusov_bez_textov_a_zameny_pricin():
    def pokus(zdroje, **polia):
        data = {"id": "15-aplikacia", "ok": False, "priciny": [
            {"krok": "08-hlas", "poradie": i, "zdroj": z} for i, z in enumerate(zdroje, 1)]}
        return A._pricina_aplikacie(SimpleNamespace(kod=2, text=json.dumps({**data, **polia})))
    jedna = pokus(["textova_otazka"])
    viac = pokus(["dohlad", "spojenie"])
    nezistena = pokus(["nepatri_sem"])
    assert [p["stav"] for p in (jedna, viac, nezistena)] == ["jedna", "viac", "nezistene"]
    assert nezistena == pokus([]) == pokus(["profil"], ok=0) == pokus(["profil"], text="nepatri_sem")
    text = A._vysvetli_pokusy([jedna, viac, nezistena])
    assert "textovú otázku" in text and "ďalšie príčiny" in text and "nepatri_sem" not in text


def test_aplikacia_neprida_stvrty_pokus_a_neprepise_skorsiu_pricinu():
    out = SimpleNamespace(kod=2, text="", chyba="nepatri_sem")
    volania = []
    def prikaz(*args):
        volania.append(args)
        out.text = json.dumps({"id": "15-aplikacia", "ok": False, "priciny": [
            {"krok": "08-hlas", "poradie": 2, "zdroj": "profil" if len(volania) == 1 else "dohlad"}]})
        return out
    dom = SimpleNamespace(k=SimpleNamespace(zapis=lambda _: None), cakaj=lambda _: None, _domov=prikaz)
    with pytest.raises(A.ChybaAktualizacie) as chyba:
        A.Aktualizacia._sprav_kroky(dom, "2027.1.1", [{"id": "15-aplikacia", "musi": True, "novy": False}])
    assert len(volania) == 3 and chyba.value.kde == "krok.15-aplikacia" and "nepatri_sem" not in str(chyba.value)
    assert [p["priciny"][0]["zdroj"] for p in chyba.value.pokusy_aplikacie] == ["profil", "dohlad", "dohlad"]


def test_oznam_staremu_aktualizatoru_prida_vetu_k_prvej_otazke(monkeypatch):
    s = SimpleNamespace(citaj=lambda _: b'{"moduly":{"kanal":true}}')
    k = SimpleNamespace(stroje={"mozog": s})
    monkeypatch.setattr("rd.kroky.k14_siet.KROK.caka_na_suhlas", lambda *a: "")
    monkeypatch.setattr(A, "suhlas", lambda _: None)
    monkeypatch.setattr(A.suhlasy, "povinne_otazky", lambda: {"kanal": "Podpora?", "aktualizacie": "Aktualizovať?"})
    caka = A.suhlasy.cakaju(k, pre_oznam=True)
    assert list(caka) == ["aktualizacie", "kanal"]
    prva = next(iter(caka.values()))
    assert prva == "Aktualizovať? " + A.suhlasy.POZASTAVENY_KANAL
    a = SimpleNamespace(k=k, _otazka=lambda _: prva)
    r = {"verzia": "2027.2.0", "zmeny": [], "ostalo": {"cakaju": [], "pokazene": []}}
    text = A.Aktualizacia._novinky(a, r)
    assert text.count(A.suhlasy.POZASTAVENY_KANAL) == text.count("?") == 1
    s.citaj = lambda _: b'{"moduly":{"kanal":true},"suhlasy":{"kanal":false}}'
    assert A.suhlasy.cakaju(k, pre_oznam=True) == {"aktualizacie": "Aktualizovať?"}


def test_pokus_po_reci_len_raz_pre_rovnaky_supis_a_nove_meranie():
    v = SimpleNamespace(verzia="2027.2.0", odtlacok_supisu="a" * 64, zavaznost="bezna", kanal="stabilne")
    n = {"kanal": "stabilne", "funkcne": True}
    pricina = {"krok": "08-hlas", "poradie": 2, "zdroj": "ziva_rec"}
    pokus = {"stav": "jedna", "priciny": [pricina]}
    chyba = {"automaticke": True, "kontroly_navratu": True, "len_rec": True, "ukoncene": 100,
             "ciel": v.verzia, "povod": "2027.1.0", "supis": v.odtlacok_supisu, "kanal": n["kanal"],
             "kanal_vydania": v.kanal, "pokusy": [pokus] * 3}
    stav = {"suhlas_aktualizacie": True, "posledna_chyba_aplikacie": chyba, "zlyhane": [v.verzia]}
    meranie = {"cas": 130, "overene_od": 130, "vysledok": "overene",
               "sluzby": {x: {"merane": True, "zle": 0} for x in ("ha", "povely", "hlas", "prepis")}}
    s = SimpleNamespace(citaj=lambda _: json.dumps(meranie))
    def smie(d):
        return A._smie_znova(d, v, "2027.1.0", n, s, 150)
    assert smie(stav)
    for zmena in ({"automaticke": False}, {"kontroly_navratu": False}, {"ukoncene": 130},
                  {"povod": "2027.0.0"}, {"supis": "b" * 64}, {"kanal": "skusobne"}, {"len_rec": False}):
        assert not smie({**stav, "posledna_chyba_aplikacie": {**chyba, **zmena}})
    for zdroj in ("dohlad", "textova_otazka", "profil", "casovac", "spojenie"):
        ina = {**pokus, "priciny": [{**pricina, "zdroj": zdroj}]}
        assert not A._iba_rec([pokus, ina, pokus])
    assert not smie({**stav, "opakovane_aplikacie": {v.verzia: v.odtlacok_supisu}})
    assert not smie({**stav, "suhlas_aktualizacie": False})
    meranie["sluzby"]["prepis"]["merane"] = False
    assert not smie(stav)


def test_pripravenost_ma_vlastnu_pricinu_a_dohlad_nie_je_rec():
    from rd.kroky import k08_hlas
    p = {"krok": "00-pripravenost", "poradie": 1, "zdroj": "kontrola"}
    data = {"id": "15-aplikacia", "ok": False, "priciny": [p]}
    assert A._pricina_aplikacie(SimpleNamespace(kod=2, text=json.dumps(data))) == {"stav": "jedna", "priciny": [p]}
    assert k08_hlas._zdroj("dohlad", "strazca") == "dohlad"
    assert k08_hlas._zdroj("povely", "skuska") == "textova_otazka"
    assert k08_hlas._zdroj("dohlad", "ziva_rec") == "ziva_rec"


def test_dalsi_pokus_sa_spotrebuje_pred_zasahom_aj_pri_preruseni(monkeypatch):
    v = SimpleNamespace(verzia="2027.2.0", odtlacok_supisu="b" * 64)
    stav = {"zlyhane": [v.verzia]}
    n = {"kanal": "stabilne"}
    dom = SimpleNamespace(k=SimpleNamespace(stroje={}), extra=None, verzia=lambda: "2027.1.0", cas=lambda: 150)
    monkeypatch.setattr(A, "nacitaj_stav", lambda: dict(stav))
    monkeypatch.setattr(A, "zapis_stav", lambda **zmeny: stav.update(zmeny))
    monkeypatch.setattr(A, "nacitaj_nastavenie", lambda: n)
    monkeypatch.setattr(A, "_smie_znova", lambda s, *a: v.verzia not in s.get("opakovane_aplikacie", {}))

    def prerus(*args):
        assert stav["opakovane_aplikacie"] == {v.verzia: v.odtlacok_supisu}
        raise InterruptedError

    monkeypatch.setattr(K, "stav", prerus)
    with pytest.raises(InterruptedError):
        A.Aktualizacia._nasad(dom, v, n, samo=True)
    assert A.Aktualizacia._nasad(dom, v, n, samo=True).kod == 1
    assert stav["zlyhane"] == [v.verzia]

def test_ponuka_sa_oznami_raz_a_na_nic_necaka(tmp_path):
    a = SimpleNamespace(_strom=lambda v: tmp_path / v, _otazka=lambda _: "", _kanal_pozastaveny=lambda: False)
    r = {"verzia": "nova", "z_verzie": "stara", "zmeny": ["Novinka."], "ostalo": {"cakaju": [], "pokazene": []}}
    cesta = Path("jadro/kardea/bin/kardea_suhlasy.py")
    for v in ("nova", "stara"):
        subor = a._strom(v) / cesta
        subor.parent.mkdir(parents=True)
        subor.touch()
        text = A.Aktualizacia._novinky(a, r)
        assert text.count("bin/domov suhlasy") == int(v == "nova")
        assert "?" not in text and "Nemusíte robiť nič." in text
        if v == "nova":
            assert "vypnuté" in text
            zmeny = ["Nové možnosti sú vypnuté, pozrite bin/domov suhlasy."]
            assert A.Aktualizacia._novinky(a, dict(r, zmeny=zmeny)).count("bin/domov suhlasy") == 1


# Čítač cieľa odmietne aj nový kľúč osoby, aj údaje modulu mimo hlavného súboru.
STARY_CITATEL = """
import json
ZNAME_MODULY = ("hlas", "kanal")
_Hlasenia = list

def _skontroluj_pola(objekt, povinne, h, subor, pole, nepovinne=()):
    if objekt.keys() - povinne - set(nepovinne):
        raise ValueError

def _over_domacnost(d, h):
    _skontroluj_pola(d, {"osoby", "moduly", "suhlasy"}, h, "", "")
    for o in d["osoby"]:
        _skontroluj_pola(o, {"id"}, h, "", "")

def nacitaj(p):
    d = json.loads((p / "domacnost.json").read_bytes())
    _over_domacnost(d, [])
    if d["moduly"].keys() - set(ZNAME_MODULY) or list((p / "moduly").glob("*.json")):
        raise ValueError
"""


@pytest.mark.parametrize("stav", ["úspech", "chyba", "výpadok", "zmena"])
def test_len_programy_odlozi_pred_krokmi_a_obnovi_po_vypadku_aj_aktualizacii(dom, tmp_path, monkeypatch, stav):
    from rd import odlozene
    from rd.kroky import k06_domacnost as k06

    dom.vydaj("2027.2.0")
    assert dom.a().aktualizuj().kod == 0
    citatel = dom.koren / "jadro/kardea/bin/kardea_domacnost.py"
    citatel.parent.mkdir(parents=True)
    citatel.write_text(STARY_CITATEL)
    systemd = dom.koren / "instalacia/hostitel/systemd"
    systemd.mkdir(parents=True)
    (systemd / "redimo-domov-kontrola.timer").touch()
    (dom.koren / "ZMENY.md").write_text("Súhlas: kanal: Chcete pripojiť podporu?")
    mozog = tmp_path / "mozog"
    (mozog / "var/lib/kardea").mkdir(parents=True)
    modul = mozog / "opt/kardea/moduly/hudba"
    modul.mkdir(parents=True)
    (modul / "modul.json").write_text('{"id":"hudba"}')
    profil = mozog / "etc/kardea/domacnost"
    (profil / "moduly").mkdir(parents=True)
    (profil / "moduly/hudba.json").write_text("{}")
    roly = profil / "roly.json"
    roly.write_text('{"hudba.zdroj":"sensor.vzor", "kalendar.rodina":["calendar.vzor"]}')
    subor = profil / "domacnost.json"
    povodne = json.dumps({"moduly": {"hlas": True, "hudba": True}, "suhlasy": {"kanal": True, "tablet_pin": True},
                          "osoby": [{"id": "aa", "kalendar": "calendar.vzor"}, {"id": "bb"}], "novinka": 1})
    subor.write_text(povodne)
    subor.chmod(0o640)
    shutil.copytree(profil, profil.with_name("domacnost-navrh"))
    timer = mozog / "etc/systemd/system/redimo-domov-pritomnost.timer"
    timer.parent.mkdir(parents=True)
    timer.write_text("časovač")
    timer.chmod(0o644)
    snimka = tmp_path / "snimka"
    shutil.copytree(mozog, snimka)
    povodny, vrat = dom.mozog.spusti, A.zaloha.vrat_snimku
    volania = []

    def vrat_snimku(k, meno):
        vrat(k, meno)
        mozog.rename(tmp_path / "prerusene")
        shutil.copytree(snimka, mozog)

    def spusti(prikaz, **volby):
        if prikaz[:2] == ["test", "-f"]:
            return Vystup(int(not (mozog / prikaz[-1][1:]).is_file()), "", "")
        if prikaz[0] == "systemctl":
            volania.append(prikaz)
            return Vystup(0, "", "")
        if prikaz[0] == "prlimit":
            vstup = volby["vstup"].replace('Path("/', 'Path("' + str(mozog) + '/').replace("os.sync()", "pass")
            return Lokalny().spusti(prikaz, vstup=vstup)
        return povodny(prikaz, **volby)

    monkeypatch.setattr(A.zaloha, "vrat_snimku", vrat_snimku)
    monkeypatch.setattr(dom.mozog, "spusti", spusti)
    overene = []

    def stary_krok():
        assert not modul.exists() and not timer.exists()
        assert ["systemctl", "disable", "--now", timer.name] in volania
        assert json.loads(subor.read_bytes()) == {"moduly": {"hlas": True}, "suhlasy": {"kanal": True},
                                                 "osoby": [{"id": "aa"}, {"id": "bb"}]}
        assert json.loads(roly.read_bytes()) == {}
        assert (profil.with_name("domacnost-navrh") / subor.name).read_bytes() == subor.read_bytes()
        overene.append(True)
        if stav == "výpadok":
            raise Vypadok

    dom.h.po["01-a"] = stary_krok
    spravy = []
    a = dom.a()
    a.k.zapis = spravy.append
    if stav == "chyba":
        dom.h.kody["2027.1.0", "01-a"] = 1
    if stav == "výpadok":
        with pytest.raises(Vypadok):
            a.vrat(len_programy=True)
        assert A.nacitaj_stav()["rozrobene"]["faza"] == "nasadzuje"
        dom.beh(HOD)
    else:
        v = a.vrat(len_programy=True)
        assert v.kod == int(stav == "chyba"), spravy
    assert overene and "rozrobene" not in A.nacitaj_stav()
    if stav in ("úspech", "zmena"):
        assert dom.verzia() == "2027.1.0" and "odložené" in v.text
        if stav == "zmena":
            data = json.loads(subor.read_bytes())
            data["osoby"].reverse()
            data["suhlasy"]["kanal"] = False
            subor.write_text(json.dumps(data))
        # Starší aktualizátor volá sprav zo stromu novej verzie.
        k = dom.a().k
        k.nastavenie["aktualizacia"] = True
        monkeypatch.setattr(k06.KROK, "_programy", lambda s: None)
        monkeypatch.setattr(k06.KROK, "_skutocne_adresy", lambda k: (_ for _ in ()).throw(Vypadok()))
        with pytest.raises(Vypadok):
            k06.KROK.sprav(k)
        odlozene.spusti(dom.mozog)  # opakovanie už nič neprepisuje
        assert volania[-1] == ["systemctl", "daemon-reload"]
    else:
        assert dom.verzia() == "2027.2.0"
    if stav == "zmena":
        data = json.loads(subor.read_bytes())
        assert data["osoby"] == [{"id": "bb"}, {"id": "aa", "kalendar": "calendar.vzor"}]
        assert data["suhlasy"] == {"kanal": False, "tablet_pin": True}
    else:
        assert subor.read_text() == povodne
    assert subor.stat().st_mode & 0o777 == 0o640 and timer.stat().st_mode & 0o777 == 0o644
    assert (modul / "modul.json").is_file() and (profil / "moduly/hudba.json").is_file()
    assert roly.read_bytes() == (snimka / roly.relative_to(mozog)).read_bytes()



def test_vypis_starej_verzie_neprecita_pin_a_aplikacia_ma_svoje_prava(mariadb):
    from rd.kroky import k15_aplikacia as app

    def spusti(prikaz, *, vstup=None, **volby):
        r = mariadb(vstup, argumenty=prikaz[1:])
        assert r.returncode == 0, r.stderr
        return Vystup(0, r.stdout, "")

    s = SimpleNamespace(spusti=spusti)
    app.KROK._databaza(s)
    prava = "\n".join(app.prikazy_databazy()).replace("redimo-app", "skuska").replace("IDENTIFIED VIA unix_socket", "")
    assert mariadb(prava).returncode == 0
    assert mariadb("INSERT INTO aplikacia_zariadenia (id,nazov,kluc,pridane,naposledy,pin) "
                   "VALUES ('a','Tablet','k','','','vzor');", "skuska").returncode == 0
    A._ochran_vypis(s)
    A._ochran_vypis(s)
    assert "vzor" not in mariadb("SELECT * FROM aplikacia_zariadenia").stdout
    assert mariadb("SELECT pin FROM aplikacia_zariadenia WHERE id='a'", "skuska").stdout.strip() == "vzor"
    assert mariadb("SELECT osoba FROM aplikacia_ludia", "skuska").returncode == 0
    assert mariadb("SELECT ucet FROM clenovia_ucty", "skuska").returncode != 0
    assert mariadb("SELECT id FROM aplikacia_zariadenia", "skuska-cert").returncode != 0
    assert set(range(15, 23)) <= A.schema_verzie(mariadb("SELECT verzia FROM rd_schema").stdout)
