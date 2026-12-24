"""Testy pre rd/kroky: objavovanie, cyklus, stav, sprav a CLI bin/domov cez podproces."""
import json
import os
import subprocess
import sys

import pytest

from rd import kroky as K
from rd.stroj import ChybaPrikazu, Stroj, Vystup

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DOBRY_CPUINFO = (
    "processor\t: 0\nflags\t\t: fpu vmx\n"
    "processor\t: 1\nflags\t\t: fpu vmx\n"
    "processor\t: 2\nprocessor\t: 3\n"
)
ZLY_CPUINFO = "processor\t: 0\nflags\t\t: fpu\n"
DOBRA_MEMINFO = "MemTotal:       16000000 kB\n"
ZLA_MEMINFO = "MemTotal:        8000000 kB\n"
DOBRY_PVESM = (
    "Name        Type     Status        Total      Used   Available  Use%\n"
    "local       dir      active     98542112   10000000    88542112   10.14%\n"
    "local-lvm   lvmthin  active    200000000   10000000   190000000    5.00%\n"
    "zaloha      nfs      inactive   50000000    1000000    49000000    2.00%\n"
)
ZLY_PVESM = (
    "Name        Type     Status        Total      Used   Available  Use%\n"
    "local       dir      active     98542112   98000000      542112   99.14%\n"
)
DOBRY_MOST = "3: vmbr0: <BROADCAST,MULTICAST,UP> mtu 1500\n    inet 192.0.2.1/24 scope global vmbr0\n"


class Falosny(Stroj):
    """Stroj s pripravenými výstupmi pre krok 00-pripravenost."""

    def __init__(self, dobre=True, meno="falosny"):
        self.meno = meno
        self.dobre = dobre
        self.volania = []

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(list(prikaz))
        if self.dobre:
            odp = {
                "pveversion": (0, "pve-manager/8.3.1 (running kernel: 6.8.12-1-pve)\n", ""),
                "pvesm": (0, DOBRY_PVESM, ""),
                "ip": (0, DOBRY_MOST, ""),
                "curl": (0, "200", ""),
                "timedatectl": (0, "yes\n", ""),
            }
        else:
            odp = {
                "pveversion": (1, "", "command not found\n"),
                "pvesm": (0, ZLY_PVESM, ""),
                "ip": (1, "", "Device \"vmbr0\" does not exist.\n"),
                "curl": (0, "000", ""),
                "timedatectl": (0, "no\n", ""),
            }
        kod, text, chyba = odp.get(prikaz[0], (0, "", ""))
        if over and kod != 0:
            raise ChybaPrikazu(f"Stroj {self.meno}: '{prikaz[0]}' skončil kódom {kod}: {chyba.strip()}")
        return Vystup(kod, text, chyba)

    def citaj(self, cesta):
        self.volania.append(["citaj", cesta])
        if cesta == "/proc/cpuinfo":
            return (DOBRY_CPUINFO if self.dobre else ZLY_CPUINFO).encode()
        if cesta == "/proc/meminfo":
            return (DOBRA_MEMINFO if self.dobre else ZLA_MEMINFO).encode()
        raise OSError(cesta)

    def zapis(self, cesta, obsah, *, prava=0o644, vlastnik="root:root"):
        self.volania.append(["zapis", cesta])


def stroje():
    """Vstup pre bin/domov cez REDIMO_DOMOV_STROJE (vyberie sa cez TEST_FALOSNY)."""
    dobre = os.environ.get("TEST_FALOSNY", "dobry") == "dobry"
    return {"hostitel": Falosny(dobre), "ha": None, "mozog": None, "agenti": None}


def kontext(falosny=None):
    return K.Kontext(
        stroje={"hostitel": falosny or Falosny(), "ha": None, "mozog": None, "agenti": None},
        nastavenie={}, profil=None, zapis=lambda m: None,
    )


def napis_krok(adresar, meno, obsah):
    (adresar / meno).write_text(obsah, encoding="utf-8")


KROK_OK = (
    "from rd.kroky import Krok, Zistenie\n"
    "class T(Krok):\n"
    "    def over(self, k): return [Zistenie(True, 'OK.')]\n"
    "    def sprav(self, k): pass\n"
)
KROK_ZLY = (
    "from rd.kroky import Krok, Zistenie\n"
    "class T(Krok):\n"
    "    def over(self, k): return [Zistenie(False, 'Chyba.', 'Oprav to.')]\n"
    "    def sprav(self, k): pass\n"
)


def test_objavenie_k00():
    kroky = K.nacitaj_kroky()
    assert "00-pripravenost" in kroky
    assert kroky["00-pripravenost"].nazov


def test_duplicitne_id_je_chyba(tmp_path):
    napis_krok(tmp_path, "k01_a.py", KROK_OK + "KROK = T()\nT.id = '01-x'\n")
    napis_krok(tmp_path, "k02_a.py", KROK_OK + "KROK = T()\nT.id = '01-x'\n")
    with pytest.raises(K.ChybaKrokov):
        K.nacitaj_kroky(str(tmp_path))


def test_neznama_zavislost_je_chyba(tmp_path):
    napis_krok(tmp_path, "k01_a.py",
               KROK_OK + "class T2(T):\n    zavisi = ('99-x',)\nKROK = T2()\nT2.id = '01-a'\n")
    with pytest.raises(K.ChybaKrokov):
        K.nacitaj_kroky(str(tmp_path))


def test_cyklus_zavislosti_je_chyba(tmp_path):
    napis_krok(tmp_path, "k01_a.py",
               KROK_OK + "class A(T):\n    id = '01-a'\n    zavisi = ('02-b',)\nKROK = A()\n")
    napis_krok(tmp_path, "k02_b.py",
               KROK_OK + "class B(T):\n    id = '02-b'\n    zavisi = ('01-a',)\nKROK = B()\n")
    with pytest.raises(K.ChybaKrokov):
        K.nacitaj_kroky(str(tmp_path))


def test_stav_hotovy_nehotovy_caka(tmp_path):
    napis_krok(tmp_path, "k01_ok.py", KROK_OK + "class A(T):\n    id = '01-ok'\nKROK = A()\n")
    napis_krok(tmp_path, "k02_zly.py", KROK_ZLY + "class B(T):\n    id = '02-zly'\nKROK = B()\n")
    napis_krok(tmp_path, "k03_caka.py",
               KROK_OK + "class C(T):\n    id = '03-caka'\n    zavisi = ('02-zly',)\nKROK = C()\n")
    stavy = K.stav(kontext(), str(tmp_path))
    assert stavy["01-ok"] == "hotovy"
    assert stavy["02-zly"] == "nehotovy"
    assert stavy["03-caka"] == "caka"


def test_sprav_zapisuje_stav_subor_atomicky(tmp_path):
    napis_krok(tmp_path, "k01_ok.py", KROK_OK + "class A(T):\n    id = '01-ok'\nKROK = A()\n")
    stav_subor = tmp_path / "stav" / "instalacia.json"
    k = K.Kontext(stroje={"hostitel": Falosny()}, nastavenie={"stav_subor": str(stav_subor)},
                   profil=None, zapis=lambda m: None)
    zistenia = K.sprav("01-ok", k, str(tmp_path))
    assert all(z.ok for z in zistenia)
    data = json.loads(stav_subor.read_text(encoding="utf-8"))
    assert data["01-ok"]["ok"] is True
    assert data["01-ok"]["zistenia"][0]["co"] == "OK."
    assert not list(stav_subor.parent.glob("*.docasny-*"))  # dočasný súbor zmizol


def test_sprav_odmieta_nesplnenu_zavislost(tmp_path):
    napis_krok(tmp_path, "k02_zly.py", KROK_ZLY + "class B(T):\n    id = '02-zly'\nKROK = B()\n")
    napis_krok(tmp_path, "k03_caka.py",
               KROK_OK + "class C(T):\n    id = '03-caka'\n    zavisi = ('02-zly',)\nKROK = C()\n")
    with pytest.raises(K.NesplneneZavislosti):
        K.sprav("03-caka", kontext(), str(tmp_path))


# --- CLI bin/domov cez podproces -------------------------------------------

EXTRA_KROKY = {
    "k97_uspech.py": KROK_OK + "class U(T):\n    id = '97-uspech'\n    nazov = 'Test uspech'\nKROK = U()\n",
    "k98_caka.py": KROK_OK + "class C(T):\n    id = '98-caka'\n    zavisi = ('99-clovek',)\nKROK = C()\n",
    "k99_clovek.py": (
        "from rd.kroky import Krok, Zistenie\n"
        "class L(Krok):\n"
        "    id = '99-clovek'\n"
        "    nazov = 'Test clovek'\n"
        "    clovek = 'Oprav to rucne.'\n"
        "    def over(self, k): return [Zistenie(False, 'Nespravene.', 'Oprav to.')]\n"
        "    def sprav(self, k): pass\n"
        "KROK = L()\n"
    ),
}


@pytest.fixture
def extra_adresar(tmp_path):
    adresar = tmp_path / "extra"
    adresar.mkdir()
    for meno, obsah in EXTRA_KROKY.items():
        napis_krok(adresar, meno, obsah)
    return str(adresar)


def spusti_domov(args, extra_env=None):
    env = dict(os.environ)
    env["REDIMO_DOMOV_STROJE"] = "testy.test_kroky"
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, os.path.join(REPO, "bin", "domov"), *args],
        capture_output=True, text=True, cwd=REPO, env=env, timeout=60,
    )


def test_domov_over_ok_kod_0():
    r = spusti_domov(["over", "00-pripravenost"], {"TEST_FALOSNY": "dobry"})
    assert r.returncode == 0, r.stderr
    assert "✓" in r.stdout


def test_domov_over_kontrola_nepresla_kod_1():
    r = spusti_domov(["over", "00-pripravenost"], {"TEST_FALOSNY": "zly"})
    assert r.returncode == 1
    assert "✗" in r.stdout
    assert "Rada:" in r.stdout


def test_domov_neznamy_krok_kod_2():
    r = spusti_domov(["over", "99-neexistuje"])
    assert r.returncode == 2


def test_domov_pouzitie_kod_2():
    r = spusti_domov(["nechapem"])
    assert r.returncode == 2


def test_domov_skus_obnovu_bez_vybraneho_miesta_kod_3():
    r = spusti_domov(["skus-obnovu"])
    assert r.returncode == 3 and "sieťový disk" in r.stdout
    data = json.loads(spusti_domov(["skus-obnovu", "--json"]).stdout)
    assert data["skus_obnovu"] == 3 and "sieťový disk" in data["hlasenia"][0]


def test_domov_zle_nastavenie_povie_vetou_kod_1(tmp_path):
    (tmp_path / "zle_nastavenie.py").write_text(
        "from rd.kontext import ChybaNastavenia\ndef stroje(): raise ChybaNastavenia('Opravte cas zálohy.')\n",
        encoding="utf-8")
    r = spusti_domov(["skus-obnovu"], {"REDIMO_DOMOV_STROJE": "zle_nastavenie", "PYTHONPATH": str(tmp_path)})
    assert r.returncode == 1 and "Opravte cas zálohy." in r.stderr and "Traceback" not in r.stderr


def test_domov_clovek_kod_3(extra_adresar):
    r = spusti_domov(["over", "99-clovek"], {"REDIMO_DOMOV_KROKY_EXTRA": extra_adresar})
    assert r.returncode == 3
    assert "Oprav to rucne." in r.stdout


def test_domov_sprav_nasucho_kod_0(extra_adresar, tmp_path):
    stav = tmp_path / "instalacia.json"
    r = spusti_domov(
        ["sprav", "97-uspech", "--nasucho"],
        {"REDIMO_DOMOV_KROKY_EXTRA": extra_adresar,
         "REDIMO_DOMOV_STAV_SUBOR": str(stav)},
    )
    assert r.returncode == 0, r.stderr
    assert "nič sa nezmenilo" in r.stdout
    assert not stav.exists()                       # skúška nasucho stav nezapisuje


def test_nasucho_vrati_plan_a_nic_nespusti(tmp_path):
    (tmp_path / "k96_plan.py").write_text(
        "from rd.kroky import Krok\n"
        "class P(Krok):\n"
        "    id, nazov = '96-plan', 'Plán'\n"
        "    def over(self, k): return []\n"
        "    def sprav(self, k):\n"
        "        assert k.stroje['hostitel'].spusti(['test', '-d', '/'], cita=True).kod == 0\n"
        "        k.stroje['hostitel'].spusti(['rm', '/nikdy'])\n"
        "        k.stroje['hostitel'].zapis('/etc/x', 'tajne', prava=0o600)\n"
        "KROK = P()\n", encoding="utf-8")
    from rd.stroj import Lokalny
    k = K.Kontext({"hostitel": Lokalny("h"), "ha": None}, {}, None, print)
    plan = K.sprav("96-plan", k, tmp_path, nanecisto=True)
    assert [("prikaz" in z, z.get("zapis")) for z in plan] == [(True, None), (False, "/etc/x")]
    assert "tajne" not in str(plan)


def test_domov_sprav_nesplnena_zavislost_kod_2(extra_adresar):
    r = spusti_domov(["sprav", "98-caka"], {"REDIMO_DOMOV_KROKY_EXTRA": extra_adresar})
    assert r.returncode == 2


def test_domov_kroky_json(extra_adresar):
    r = spusti_domov(["kroky", "--json"],
                     {"TEST_FALOSNY": "dobry", "REDIMO_DOMOV_KROKY_EXTRA": extra_adresar})
    assert r.returncode == 0
    data = json.loads(r.stdout)
    idcka = {k["id"]: k for k in data["kroky"]}
    assert idcka["00-pripravenost"]["stav"] == "hotovy"
    assert idcka["99-clovek"]["stav"] == "nehotovy"
    assert idcka["98-caka"]["stav"] == "caka"


HOVORNY = (
    "from rd.kroky import Krok, Zistenie\n"
    "class H(Krok):\n"
    "    id, nazov = '96-hovorny', 'Hovorný'\n"
    "    def over(self, k):\n"
    "        k.zapis('Veta z kroku.')\n"
    "        print('Veta mimo hlásenia.')\n"
    "        return [Zistenie(True, 'Hotovo.')]\n"
    "    def sprav(self, k): k.zapis('Robím to.')\n"
    "KROK = H()\n")


@pytest.mark.parametrize("prikaz", [
    ["kroky"], ["over", "96-hovorny"], ["over"], ["sprav", "96-hovorny"], ["sprav", "96-hovorny", "--nasucho"], ["dalsi"],
    ["skus-obnovu"]], ids=" ".join)
def test_domov_json_vypise_na_vystup_len_json(extra_adresar, tmp_path, prikaz):
    napis_krok(tmp_path / "extra", "k96_hovorny.py", HOVORNY)
    r = spusti_domov([*prikaz, "--json"], {"TEST_FALOSNY": "dobry", "REDIMO_DOMOV_KROKY_EXTRA": extra_adresar,
                                          "REDIMO_DOMOV_STAV_SUBOR": str(tmp_path / "stav.json")})
    assert json.loads(r.stdout) and "Veta" not in r.stdout, r.stderr
    if prikaz[-1] == "--nasucho":
        assert "Robím to." in r.stderr
    elif prikaz[0] != "skus-obnovu":
        assert "Veta z kroku." in r.stderr and "Veta mimo hlásenia." in r.stderr


def test_domov_json_plati_pre_kazdy_prikaz(monkeypatch, capsys):
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec, spec_from_loader
    cesta = os.path.join(REPO, "bin", "domov")
    domov = module_from_spec(spec_from_loader("domov_skuska", SourceFileLoader("domov_skuska", cesta)))
    domov.__loader__.exec_module(domov)
    argumenty = {"sprav": ["x"], "modul": ["zapni", "x"], "aktualizacie": ["odlozit", "3"], "kanal-kod": ["x"], "kanal": ["stav"],
                 "siet": ["stav"], "skupina": ["stav"]}
    prikazy = {meno.removeprefix("prikaz_").replace("_", "-"): meno for meno in dir(domov) if meno.startswith("prikaz_")}
    assert len(prikazy) == 18

    def hovorny(args):
        print("Veta pre človeka.")
        domov.vypis_json({"ok": True})
        return 0
    for prikaz, meno in prikazy.items():
        monkeypatch.setattr(domov, meno, hovorny)
        assert domov.main([prikaz, *argumenty.get(prikaz, []), "--json"]) == 0
        von, chyba = capsys.readouterr()
        assert json.loads(von) == {"ok": True} and chyba == "Veta pre človeka.\n", prikaz
        domov.main([prikaz, *argumenty.get(prikaz, [])])
        assert capsys.readouterr().out.startswith("Veta pre človeka.\n")              # bez --json sa nič nemení
    with open(cesta, encoding="utf-8") as f:
        assert f.read().count("json.dumps(") == 1                                    # iná cesta na výstup nie je


def test_domov_dalsi_vypise_prvy_nehotovy(extra_adresar):
    r = spusti_domov(["dalsi"],
                     {"TEST_FALOSNY": "zly", "REDIMO_DOMOV_KROKY_EXTRA": extra_adresar})
    assert r.returncode == 0
    assert "00-pripravenost" in r.stdout


def test_kontrola_kroku_nemoze_nic_zmenit_a_prazdna_nie_je_dokaz(tmp_path):
    (tmp_path / "k95_zly.py").write_text(
        "from rd.kroky import Krok, Zistenie\n"
        "class Z(Krok):\n"
        "    id, nazov = '95-zly', 'Zlý'\n"
        "    def over(self, k):\n"
        "        k.stroje['hostitel'].spusti(['rm', '-rf', '/nikdy'], cita=True)\n"
        "        return [Zistenie(True, 'x')]\n"
        "class P(Krok):\n"
        "    id, nazov = '94-prazdny', 'Prázdny'\n"
        "    def over(self, k): return []\n"
        "KROK = Z()\n", encoding="utf-8")
    (tmp_path / "k94_prazdny.py").write_text(
        "from rd.kroky import Krok\n"
        "class P(Krok):\n"
        "    id, nazov = '94-prazdny', 'Prázdny'\n"
        "    def over(self, k): return []\n"
        "KROK = P()\n", encoding="utf-8")
    from rd.stroj import Lokalny
    k = K.Kontext({"hostitel": Lokalny("h")}, {}, None, print)
    kroky = K.nacitaj_kroky(tmp_path)
    with pytest.raises(ChybaPrikazu, match="smie len čítať"):
        K.over_krok(kroky["95-zly"], k)
    assert K._vsetky_ok(K.over_krok(kroky["94-prazdny"], k)) is False
