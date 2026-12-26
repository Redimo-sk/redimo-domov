"""Vydania z GitHubu: skúšobný kľúč, miestny server HTTPS so zoznamom vo vetve a prílohami za presmerovaním ako na GitHube,
skutočné curl a prlimit. Adresy sú tie z programu, curl ich dostane na tento počítač voľbou --connect-to."""
import http.server
import json
import os
import shutil
import socket
import ssl
import subprocess
import threading
import time
from urllib.parse import urlsplit

import pytest

from test_aktualizacia import DEN, HOD, KLUC, Hostitel, dom, kluc, openssl  # noqa: F401  dom a kluc sú fixture
from test_vydanie import POUZIVANY, ZALOZNY, _mini_repo, _zapis_do, kluce, podpis_kluce, verejne_kluce, vydaj  # noqa: F401

from rd import aktualizacia as A
from rd import vydanie
from rd.kroky import k13_odovzdanie as k13
from rd.stroj import Lokalny, Nasucho

pytestmark = pytest.mark.skipif(not all(map(shutil.which, ("curl", "prlimit", "openssl", "git"))),
                                reason="treba curl, prlimit, openssl a git")

VYVOJ = "0.1.0-vyvoj"
PRVE = "2026.12.1"
DALSIE = "%d.%d.%d" % (*vydanie._cisla(PRVE)[:2], vydanie._cisla(PRVE)[2] + 1)
ZOZNAM = urlsplit(vydanie.ADRESA_ZOZNAMU).hostname, urlsplit(vydanie.ADRESA_ZOZNAMU).path
PRILOHY = urlsplit(vydanie.ADRESA_PRILOH).hostname, urlsplit(vydanie.ADRESA_PRILOH).path
SUBORY = "release-assets.githubusercontent.com", "/skuska/"            # server, na ktorý GitHub prílohy presmeruje
CUDZIE = ("cudzi.example", "github.com.cudzi.example")


@pytest.fixture(scope="session")
def tls(tmp_path_factory):
    """Certifikát pre servery GitHubu aj cudzie mená, vyrobený za behu. Verí mu len curl v týchto testoch."""
    p = tmp_path_factory.mktemp("tls")
    mena = ",".join(f"DNS:{h}" for h in sorted(vydanie.HOSTITELIA_GITHUBU | set(CUDZIE)))
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=skuska", "-addext",
            f"subjectAltName={mena}", "-keyout", p / "kluc.pem", "-out", p / "cert.pem")
    return p


class Obsluha(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        s, host, cesta = self.server, self.headers.get("Host", "").partition(":")[0], self.path.partition("?")[0]
        s.ziadosti.append((host, cesta))
        if s.vypadok:
            return self._prazdna(503)
        for (server, zaciatok), koren in ((ZOZNAM, s.zoznam), (SUBORY, s.prilohy)):
            if host == server and cesta.startswith(zaciatok):
                return self._subor(koren / cesta[len(zaciatok):])
        if host == PRILOHY[0] and cesta.startswith(PRILOHY[1]):
            return self._prazdna(302, Location=f"{s.ciel}{cesta[len(PRILOHY[1]):]}?podpis=skuska")
        self._prazdna(404)

    def _subor(self, cesta):
        if not cesta.is_file():
            return self._prazdna(404)
        data = cesta.read_bytes()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _prazdna(self, kod, **hlavicky):
        self.send_response(kod)
        for meno, hodnota in {**hlavicky, "Content-Length": "0"}.items():
            self.send_header(meno, hodnota)
        self.end_headers()

    def log_message(self, *args):
        pass


class GitHub(http.server.ThreadingHTTPServer):
    """Zoznam vo vetve, prílohy vydaní s presmerovaním a server súborov na jednej adrese tohto počítača."""

    def __init__(self, web, tls):
        super().__init__(("127.0.0.1", 0), Obsluha)
        spojenie = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        spojenie.load_cert_chain(tls / "cert.pem", tls / "kluc.pem")
        self.socket = spojenie.wrap_socket(self.socket, server_side=True)
        self.zoznam = self.prilohy = web
        self.ciel, self.vypadok, self.ziadosti = f"https://{SUBORY[0]}{SUBORY[1]}", False, []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def hostitelia(self):
        return {h for h, _ in self.ziadosti}


class Pocitac(Hostitel):
    """Hostiteľ z testov aktualizácie, ktorý sťahuje naozaj: curl pod prlimit, len spojenie vedie na miestny server."""

    def __init__(self, web, server, tls):
        super().__init__(web)
        self.navyse = ["--cacert", str(tls / "cert.pem"), "--connect-to", f"::127.0.0.1:{server.server_address[1]}"]

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        if prikaz[0] != "prlimit":
            return super().spusti(prikaz, vstup=vstup, cas=cas, over=over, cita=cita)
        self.volania.append(list(prikaz))
        return Lokalny("hostitel").spusti([*prikaz[:-1], *self.navyse, prikaz[-1]], cas=cas, over=over)


@pytest.fixture
def dom_gh(dom, tls, monkeypatch):  # noqa: F811
    """Dom z testov aktualizácie bez adresy vydaní, Redimo vydáva na GitHub."""
    dom.server = GitHub(dom.web, tls)
    dom.h = Pocitac(dom.web, dom.server, tls)
    for meno in ("snimka", "vrat_snimku", "zmaz_snimku", "zdvihni_potichu"):
        monkeypatch.setattr(A.zaloha, meno, getattr(dom.h, meno))
    povodne = dom.zverejni

    def zverejni(dni=30):                       # zoznam na GitHube hovorí, kde sú prílohy
        povodne(dni)
        zoznam = dom.web / "vydania.json"
        zoznam.write_text(json.dumps({**json.loads(zoznam.read_text()), "prilohy": vydanie.ADRESA_PRILOH}))
        dom.podpis(zoznam, dom.web / "vydania.sig")
    dom.zverejni = zverejni
    A._zapis_json(A.NASTAVENIE_SUBOR, {})
    A.zapis_stav(suhlas_aktualizacie=None)
    yield dom
    dom.server.shutdown()
    dom.server.server_close()


def stary_dom(d, zdroj="archiv"):
    """Domácnosť s doterajšou vývojovou verziou: bez kľúčov vydaní a bez adresy, strom z archívu alebo z gitu."""
    assert VYVOJ.endswith(vydanie.VYVOJ)
    (d.koren / "VERZIA").write_text(VYVOJ + "\n")
    d.h.programy = VYVOJ
    if zdroj == "git":
        subprocess.run(["git", "init", "-q", str(d.koren)], check=True, capture_output=True)


def na_vydaniach(d):
    """Domácnosť nainštalovaná z vydania: kľúč v strome a adresa vydaní po súhlase."""
    (d.koren / "VERZIA").write_text(PRVE + "\n")
    (d.koren / "rd" / "kluce").mkdir(parents=True)
    shutil.copy(d.kluc / "verejne" / KLUC, d.koren / "rd" / "kluce" / KLUC)
    os.chmod(d.koren / "rd" / "kluce" / KLUC, 0o644)
    d.h.programy = PRVE
    A.nastav_aktualizacie("vsetky")
    d.vydaj(PRVE, najstarsia="0.0.0")


def kontext(d):
    k, spravy = d.a().k, []
    k.zapis = spravy.append
    return k, spravy


def povedane(d, co):
    return sum(A.VETY[co] in s for s in d.mozog.spravy)


def zavrety_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# --- prvé nastavenie ----------------------------------------------------------------------------

def test_prve_nastavenie_zapise_adresu_a_zapne_podpisane_vydanie(dom_gh):
    d = dom_gh
    (d.koren / "VERZIA").write_text(PRVE + "\n")                                  # inštalácia zo značky vydania
    d.vydaj(PRVE, najstarsia="0.0.0")
    k, spravy = kontext(d)
    A.nastav_aktualizacie("vsetky")
    k13.Odovzdanie(cas=lambda: d.t)._vydanie(k, d.h)
    assert A.nacitaj_nastavenie()["adresa"] == vydanie.ADRESA_ZOZNAMU
    assert vydanie.aktualna(A.KOREN) == PRVE and f"Domácnosť beží z podpísaného vydania {PRVE}." in spravy
    assert (PRILOHY[0], f"{PRILOHY[1]}{PRVE}/SUPIS.json") in d.server.ziadosti                   # príloha ide cez presmerovanie
    assert (SUBORY[0], f"{SUBORY[1]}{PRVE}/{vydanie.HLAVNA}") in d.server.ziadosti
    assert not [c for c in d.h.volania if c[0] == "prlimit" and {"-L", "--location"} & set(c)]


@pytest.mark.parametrize("nastavenie", [{}, {"funkcne": False}, {"adresa": vydanie.ADRESA_ZOZNAMU}])
def test_bez_odpovede_nic_nestiahne_ani_so_starou_adresou(dom_gh, nastavenie):
    A._zapis_json(A.NASTAVENIE_SUBOR, nastavenie)
    k, spravy = kontext(dom_gh)
    A.K.zapis_stav(k.nastavenie["stav_subor"], "13-odovzdanie", [A.K.Zistenie(True, "Hotovo.")])
    k13.KROK._vydanie(k, dom_gh.h)
    assert "GitHub" in spravy[-1] and dom_gh.a().aktualizuj().kod == dom_gh.a().prehlad().kod == 3
    assert dom_gh.beh().kod == dom_gh.beh(HOD).kod == 0
    assert len(dom_gh.mozog.spravy) == 1 and not dom_gh.server.ziadosti
    assert A.nacitaj_nastavenie()["adresa"] == nastavenie.get("adresa", "")


def test_skuska_nasucho_adresu_nezapise(dom_gh):
    k, _ = kontext(dom_gh)
    k13.Odovzdanie(cas=lambda: dom_gh.t)._vydanie(k, Nasucho(dom_gh.h))
    assert A.nacitaj_nastavenie()["adresa"] == "" and dom_gh.server.ziadosti == []


def test_bez_klucov_vydania_nezacali_a_nic_sa_nestiahne(dom_gh, tmp_path, monkeypatch):
    d, bez = dom_gh, tmp_path / "bez-klucov"
    bez.mkdir()
    monkeypatch.setattr(A, "KLUCE", str(bez))
    (d.koren / "VERZIA").write_text(PRVE + "\n")
    d.vydaj(PRVE, najstarsia="0.0.0")
    k, spravy = kontext(d)
    A.nastav_aktualizacie("vsetky")
    k13.Odovzdanie(cas=lambda: d.t)._vydanie(k, d.h)
    assert any("ešte nezačali" in s for s in spravy)
    (z,) = k13.KROK._over_vydanie(k)
    assert z.ok and "ešte nezačali" in z.co
    assert "ešte nezačali" in d.beh().text and d.a().prehlad().kod == 3
    assert d.a().aktualizuj().kod == 3
    stary_dom(d)                                                                  # ani starý dom na príkaz človeka
    assert "ešte nezačali" in d.a().aktualizuj().text
    assert d.server.ziadosti == [] and vydanie.aktualna(A.KOREN) is None


# --- prechod starého domu a návrat ----------------------------------------------------------------

@pytest.mark.parametrize("zdroj", ["archiv", "git"])
def test_stary_dom_prejde_na_vydania_po_suhlase(dom_gh, zdroj):
    d = dom_gh
    stary_dom(d, zdroj)
    d.vydaj(PRVE, najstarsia="0.0.0")
    assert d.a().aktualizuj().kod == 3 and not d.server.ziadosti
    A.nastav_aktualizacie("vsetky")
    assert "sama sa neaktualizuje" in d.beh().text and d.server.ziadosti == []    # časovač sám nikdy
    v = d.a().aktualizuj()
    assert v.kod == 0 and d.verzia() == d.h.programy == PRVE
    assert A.nacitaj_nastavenie()["adresa"] == vydanie.ADRESA_ZOZNAMU
    assert d.server.hostitelia() == {ZOZNAM[0], PRILOHY[0], SUBORY[0]}
    d.vydaj(DALSIE, najstarsia=PRVE)                                              # ďalšie vydanie príde samo
    d.beh()
    assert d.verzia() == PRVE and DALSIE in d.mozog.spravy[-1]
    d.beh(DEN)
    assert d.verzia() == d.h.programy == DALSIE


def test_navrat_z_prveho_vydania_na_vyvojovu_verziu(dom_gh):
    d = dom_gh
    stary_dom(d)
    d.vydaj(PRVE, najstarsia="0.0.0")
    A.nastav_aktualizacie("vsetky")
    assert d.a().aktualizuj().kod == 0
    d.t += HOD
    assert d.a().vrat(potvrd=lambda text: True).kod == 0 and d.verzia() == d.h.programy == VYVOJ and vydanie.aktualna(A.KOREN) is None
    assert "sama sa neaktualizuje" in d.beh(HOD).text and d.verzia() == VYVOJ
    assert A.nacitaj_nastavenie()["adresa"] == vydanie.ADRESA_ZOZNAMU
    assert d.a().aktualizuj(PRVE).kod == 0 and d.verzia() == PRVE    # znova už len výslovne


# --- poruchy: dom ide ďalej na svojej verzii a povie to raz po troch dňoch -------------------------

def _tri_dni(d, co):
    d.beh(2 * DEN)
    assert povedane(d, co) == 0
    d.beh(DEN)
    assert povedane(d, co) == 1
    d.beh(HOD)
    assert povedane(d, co) == 1 and d.verzia() == PRVE


def test_zly_podpis_zoznamu(dom_gh, tmp_path):
    d = dom_gh
    na_vydaniach(d)
    d.vydaj(DALSIE, najstarsia=PRVE)
    openssl("genpkey", "-algorithm", "ED25519", "-out", tmp_path / "cudzi")
    openssl("pkeyutl", "-sign", "-rawin", "-inkey", tmp_path / "cudzi", "-in", d.web / "vydania.json", "-out",
            d.web / "vydania.sig")
    v = d.beh()
    assert v.kod == 1 and v.udaje["porucha"] == "overenie" and povedane(d, "overenie") == 0
    _tri_dni(d, "overenie")
    d.zverejni()                                                                  # opravený podpis
    assert d.beh(HOD).kod == 0 and DALSIE in d.mozog.spravy[-1]


def test_pozmeneny_balik_sa_nenasadi(dom_gh):
    d = dom_gh
    na_vydaniach(d)
    d.vydaj(DALSIE, najstarsia=PRVE)
    archiv = d.web / DALSIE / f"redimo-domov-{DALSIE}.tar.gz"
    archiv.write_bytes(archiv.read_bytes()[:-1] + b"x")
    assert d.beh().kod == 0 and DALSIE in d.mozog.spravy[0]                       # upozornenie deň vopred
    v = d.beh(DEN)
    assert v.kod == 1 and v.udaje["porucha"] == "overenie" and d.verzia() == PRVE
    _tri_dni(d, "overenie")
    assert not (d.koren / DALSIE).exists()


@pytest.mark.parametrize("vypadok", ["503", "spojenie"])
def test_vypadok_githubu(dom_gh, vypadok):
    d = dom_gh
    na_vydaniach(d)
    spojenie = d.h.navyse[-1]
    if vypadok == "503":
        d.server.vypadok = True
    else:
        d.h.navyse[-1] = f"::127.0.0.1:{zavrety_port()}"
    v = d.beh()
    assert v.kod == 1 and v.udaje["porucha"] == "siet"
    _tri_dni(d, "siet")
    d.server.vypadok, d.h.navyse[-1] = False, spojenie                            # GitHub sa vrátil
    assert d.beh(HOD).kod == 0 and "zoznam" not in A.nacitaj_stav().get("poruchy", {})


# --- presmerovanie ----------------------------------------------------------------------------------

@pytest.mark.parametrize("ciel", [f"https://{CUDZIE[0]}/skuska/", f"https://{CUDZIE[1]}/skuska/",
                                  f"http://{SUBORY[0]}{SUBORY[1]}", f"https://{SUBORY[0]}:8443{SUBORY[1]}"])
def test_presmerovanie_len_na_github_cez_https(dom_gh, tmp_path, ciel):
    dom_gh.vydaj(PRVE, najstarsia="0.0.0")
    dom_gh.server.ciel = ciel
    with pytest.raises(A.ChybaAktualizacie, match="inam než na GitHub"):
        dom_gh.a()._subor(vydanie.ADRESA_PRILOH, f"{PRVE}/SUPIS.json", str(tmp_path / "supis"), A.MAX_SUPIS, 60)
    assert dom_gh.server.hostitelia() == {PRILOHY[0]}


def test_presmerovanie_v_kruhu_sa_zastavi(dom_gh, tmp_path):
    dom_gh.server.ciel = vydanie.ADRESA_PRILOH
    with pytest.raises(A.ChybaAktualizacie, match="viac než"):
        dom_gh.a()._subor(vydanie.ADRESA_PRILOH, f"{PRVE}/SUPIS.json", str(tmp_path / "supis"), A.MAX_SUPIS, 60)
    assert len(dom_gh.server.ziadosti) == A.MAX_PRESMEROVANI + 1


# --- vydávací nástroj ---------------------------------------------------------------------------------

def test_nastroj_pripravi_priecinok_ktory_dom_prijme(dom_gh, kluce, podpis_kluce, verejne_kluce, tmp_path,  # noqa: F811
                                                     monkeypatch):
    repo, _ = _mini_repo(tmp_path / "repo", PRVE, f"## {PRVE}\nSúhlas: žiadny\n- Prvé podpísané vydanie.\n")
    sha = _zapis_do(repo, {f"rd/kluce/{m}": kluce["pary"][m][1].read_bytes() for m in (POUZIVANY, ZALOZNY)}, "kľúče")
    zakazane, vystup = tmp_path / "zakazane.txt", tmp_path / "na-github"
    zakazane.write_text("slovo:zakazaneslovoq\n", encoding="utf-8")
    fd = os.open(kluce["sukromny"], os.O_RDONLY)
    try:
        kod = vydaj.main(["github", "--repo", str(repo), "--ref", sha, "--zakazane", str(zakazane), "--predosle", "nic",
                          "--predosly", "nic", "--podiel", "100", "--kanal", "stabilne", "--kluc-fd", str(fd),
                          "--vystup", str(vystup)])
    finally:
        os.close(fd)
    assert kod == 0
    assert sorted(p.name for p in (vystup / "vetva").iterdir()) == ["vydania.json", "vydania.sig"]
    assert {"SUPIS.json", "SUPIS.sig", vydanie.HLAVNA, f"redimo-domov-{PRVE}.tar.gz"} <= {
        p.name for p in (vystup / "prilohy" / PRVE).iterdir()}
    assert json.loads((vystup / "vetva" / "vydania.json").read_text())["prilohy"] == vydanie.ADRESA_PRILOH
    # Starý dom si priečinok stiahne tak, ako bude ležať na GitHube.
    monkeypatch.setattr(A, "KLUCE", str(verejne_kluce))
    dom_gh.server.zoznam, dom_gh.server.prilohy = vystup / "vetva", vystup / "prilohy"
    dom_gh.t = time.time()                                                        # zoznam nástroja platí od teraz
    stary_dom(dom_gh)
    A.nastav_aktualizacie("vsetky")
    assert dom_gh.a().aktualizuj().kod == 0 and dom_gh.verzia() == PRVE


def test_nastroj_odmietne_kluc_z_rury(tmp_path):
    citaj, pis = os.pipe()
    try:
        assert vydaj.main(["github", "--ref", "HEAD", "--zakazane", "x", "--predosle", "nic", "--predosly", "nic",
                           "--podiel", "10", "--kanal", "stabilne", "--kluc-fd", str(citaj),
                           "--vystup", str(tmp_path / "von")]) == 1
    finally:
        os.close(citaj), os.close(pis)
    assert not (tmp_path / "von").exists()


def test_zoznam_nesie_adresu_priloh_dalej(tmp_path):
    predosly = tmp_path / "vydania.json"
    predosly.write_text(json.dumps({"format": 1, "poradie": 3, "vydania": [], "prilohy": vydanie.ADRESA_PRILOH}))
    assert vydaj.main(["zoznam", "--predosly", str(predosly), "--vystup", str(tmp_path / "novy")]) == 0
    assert json.loads((tmp_path / "novy" / "vydania.json").read_text())["prilohy"] == vydanie.ADRESA_PRILOH
    assert vydaj.main(["zoznam", "--predosly", "nic", "--vystup", str(tmp_path / "zly"), "--prilohy", "http://x/"]) == 1
