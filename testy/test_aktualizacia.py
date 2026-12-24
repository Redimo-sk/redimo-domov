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

import pytest

from rd import aktualizacia as A
from rd import kroky as K
from rd.kontext import ChybaNastavenia
from rd.stroj import ChybaPrikazu, Lokalny, Stroj, Vystup
from rd.vydanie import ChybaVydania, cas_z_textu
from rd.zaloha import ChybaZalohy

ROOT = Path(__file__).resolve().parent.parent
ZACIATOK = cas_z_textu("2027-02-05T10:00:00Z")
HOD, DEN = 3600, 86400
STAVY = {"01-a": "hotovy", "02-b": "hotovy", "03-c": "nehotovy", "04-d": "caka"}


class Vypadok(BaseException):
    """Počítač sa vypol: program už nič nestihne upratať."""


def openssl(*volby):
    subprocess.run(["openssl", *map(str, volby)], check=True, capture_output=True)


@pytest.fixture(scope="session")
def kluc(tmp_path_factory):
    p = tmp_path_factory.mktemp("kluc")
    openssl("genpkey", "-algorithm", "ED25519", "-out", p / "sukromny")
    (p / "verejne").mkdir()
    openssl("pkey", "-in", p / "sukromny", "-pubout", "-out", p / "verejne" / "skusobny.pub")
    return p


class Hostitel(Stroj):
    """Počítač s Proxmoxom: web je priečinok, príkaz `domov` len mení, akú verziu majú programy na strojoch."""

    meno = "hostitel"

    def __init__(self, web):
        self.web, self.programy, self.volania, self.kroky = web, "2027.1.0", [], []
        self.kazi, self.nejdu, self.volne, self.po, self.kod_webu = set(), set(), 10 ** 12, {}, "200"
        self.snimky, self.snimka_nejde = {}, None

    def _bod(self, meno):
        akcia = self.po.pop(meno, None)
        if akcia:
            akcia()

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(list(prikaz))
        if prikaz[0] == "df":
            return Vystup(0, f"Avail\n{self.volne}\n", "")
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
        verzia = (strom / "VERZIA").read_text().strip()
        self._bod(co)
        if co == "kroky":
            if verzia in self.nejdu:
                return Vystup(1, "", "Traceback")
            dobre = self.programy == verzia and verzia not in self.kazi
            return Vystup(0, json.dumps({"kroky": [
                {"id": i, "stav": s if dobre or s != "hotovy" else "nehotovy"} for i, s in STAVY.items()]}), "")
        self.kroky.append((verzia, prikaz[5]))
        self.programy = verzia
        return Vystup(0, "", "")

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


class Mozog(Stroj):
    meno = "mozog"

    def __init__(self):
        self.spravy, self.odpoveda, self.dovody = [], True, []

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        if not self.odpoveda:
            return Vystup(3, "", "")
        if prikaz[0].endswith("kardea_ha_upozornenie.py"):
            self.spravy.append(vstup)
            return Vystup(0, "", "")
        return Vystup(1 if self.dovody else 0, json.dumps({"pokoj": not self.dovody, "dovody": self.dovody}), "")

    def citaj(self, cesta):
        raise ChybaPrikazu("nie je")

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        assert cesta.startswith("/opt/kardea/bin/kardea_ha_")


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

    def nastav(self, **n):
        A._zapis_json(A.NASTAVENIE_SUBOR, {**A.nacitaj_nastavenie(), **n})

    def a(self):
        k = K.Kontext({"hostitel": self.h, "ha": HaStroj(), "mozog": self.mozog}, {}, None, lambda m: None)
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
        obsah = verzia.encode() + b"\n"
        with tarfile.open(p / f"redimo-domov-{verzia}.tar.gz", "w:gz") as tar:
            info = tarfile.TarInfo("VERZIA")
            info.size, info.mode = len(obsah), 0o644
            tar.addfile(info, io.BytesIO(obsah))
        archiv = (p / f"redimo-domov-{verzia}.tar.gz").read_bytes()
        supis = {"verzia": verzia, "commit": "a" * 40, "najstarsia": najstarsia, "zavaznost": zavaznost,
                 "suhlas": list(suhlas), "odtlacok_archivu": hashlib.sha256(archiv).hexdigest(),
                 "subory": [{"cesta": "VERZIA", "velkost": len(obsah), "prava": "0644",
                             "sha256": hashlib.sha256(obsah).hexdigest()}]}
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
    for meno in ("snimka", "vrat_snimku", "zmaz_snimku"):
        monkeypatch.setattr(A.zaloha, meno, getattr(d.h, meno))
    return d


# --- bežný priebeh ---------------------------------------------------------------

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


def test_nedostupnu_opravu_povie_raz_a_nic_nevnuti(dom):
    A.nastav_druh("funkcne", False)
    dom.vydaj("2027.2.0")
    dom.vydaj("2027.2.1", "bezpecnostna", najstarsia="2027.2.0")
    for _ in range(3):
        dom.beh(DEN)
    assert dom.verzia() == "2027.1.0" and len(dom.mozog.spravy) == 1
    assert "2027.2.1" in dom.mozog.spravy[0] and "je na vás" in dom.mozog.spravy[0]


def test_vec_na_suhlas_povie_jednou_vetou(dom):
    dom.vydaj("2027.2.0", suhlas=["počasie z nového zdroja"])
    dom.beh()
    dom.beh(DEN)
    assert "Zapnúť si môžete: počasie z nového zdroja; dovtedy to ostáva vypnuté." in dom.mozog.spravy[-1]
    assert dom.a().prehlad().udaje["suhlas"] == ["počasie z nového zdroja"]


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


def test_verzia_ktora_sa_nespusti_nic_nezmeni(dom):
    dom.vydaj("2027.2.0")
    dom.h.nejdu = {"2027.2.0"}
    dom.beh()
    dom.beh(DEN)
    assert dom.verzia() == "2027.1.0" and dom.h.kroky == [] and dom.h.snimky == {}
    assert "nedá spustiť" in dom.mozog.spravy[-1]
    dom.beh(HOD)
    assert len(dom.mozog.spravy) == 2


@pytest.mark.parametrize("bod", ["snimka", "SUPIS.sig", "prepnutie", "sprav", "vrat_snimku", "vratene"])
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
    if bod == "SUPIS.sig":                                                       # ešte sa nič nezačalo, ide sa ďalej
        assert dom.verzia() == "2027.2.0"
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


def test_vrat_so_snimkou_a_verzia_sa_sama_nevrati(dom):
    dom.vydaj("2027.2.0")
    dom.a().aktualizuj()
    dom.t += HOD
    v = dom.a().vrat()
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
    dom.beh(2 * DEN)
    assert dom.h.snimky == {}
    dom.h.kroky.clear()
    assert dom.a().vrat().kod == 0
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
    dom.a().vrat()
    assert dom.a().aktualizuj("2027.2.0").kod == 0 and dom.verzia() == "2027.2.0"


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
                                      "okno": ["09:00", "20:00"], "odlozene_do": None}


@pytest.mark.parametrize("zle", [
    {"funkcen": False}, {"funkcne": "nie"}, {"adresa": "http://example.com/"}, {"adresa": "https://example.com/x"},
    {"adresa": "relativna/"}, {"adresa": "https://meno@example.com/"}, {"kanal": "iny"}, {"okno": ["09:00", "10:00"]},
    {"okno": "09:00"}, {"okno": ["9", "20:00"]}, {"odlozene_do": "zajtra"}, [],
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


# --- bin/domov ------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def domov():
    loader = importlib.machinery.SourceFileLoader("domov_prikaz", str(ROOT / "bin" / "domov"))
    modul = importlib.util.module_from_spec(importlib.util.spec_from_loader("domov_prikaz", loader))
    loader.exec_module(modul)
    return modul


def test_prikazy_nastavenia(dom, domov, capsys):
    assert domov.main(["aktualizacie", "funkcne", "vypnut"]) == 0
    assert domov.main(["aktualizacie", "odlozit", "14", "--json"]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["ok"] is True
    n = A.nacitaj_nastavenie()
    assert n["funkcne"] is False and n["bezpecnostne"] is True and n["odlozene_do"] and n["adresa"]
    for zle in (["funkcne", "mozno"], ["odlozit", "0"], ["odlozit", "15"], ["odlozit", "zapnut"], ["funkcne", "3"]):
        assert domov.main(["aktualizacie", *zle]) == 2
    assert domov.main(["aktualizuj", "2027.2.0", "--samo"]) == 2


def test_prikazy_aktualizacie(dom, domov, capsys, monkeypatch):
    dom.vydaj("2027.2.0")
    a = dom.a()
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: a.k)
    monkeypatch.setattr(domov.A, "Aktualizacia", lambda k, extra: a)
    for prikaz, verzia in (["aktualizacia"], "2027.1.0"), (["aktualizuj", "--samo"], "2027.1.0"), (
            ["aktualizuj"], "2027.2.0"), (["vrat"], "2027.1.0"):
        assert domov.main([*prikaz, "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["ok"] is True and a.verzia() == verzia
    with open(A.ZAMOK, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert domov.main(["vrat", "--json"]) == 1
    assert "práve beží" in json.loads(capsys.readouterr().out)["text"]


def test_povodny_priecinok_spusti_zapnutu_verziu(tmp_path):
    nova = tmp_path / "2027.2.0" / "bin"
    nova.mkdir(parents=True)
    (tmp_path / "bin").mkdir()
    shutil.copy(ROOT / "bin" / "domov", tmp_path / "bin" / "domov")
    (nova / "domov").write_text("import sys\nprint(__file__, *sys.argv[1:])\n")
    (tmp_path / "aktualna").symlink_to("2027.2.0")
    r = subprocess.run([sys.executable, str(tmp_path / "bin" / "domov"), "kroky", "--json"], capture_output=True, text=True)
    assert r.stdout.split() == [str(nova / "domov"), "kroky", "--json"], r.stderr


def test_casovac_spusta_existujuci_prikaz():
    jednotky = ROOT / "instalacia" / "hostitel" / "systemd"
    sluzba = (jednotky / "redimo-domov-aktualizacia.service").read_text(encoding="utf-8")
    casovac = (jednotky / "redimo-domov-aktualizacia.timer").read_text(encoding="utf-8")
    assert "ExecStart=/opt/redimo-domov/bin/domov aktualizuj --samo\n" in sluzba
    assert {"OnCalendar=hourly", "Persistent=true"} <= set(casovac.splitlines()) and "RandomizedDelaySec=" in casovac
