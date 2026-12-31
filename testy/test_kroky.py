"""Testy pre rd/kroky: objavovanie, cyklus, stav, sprav a CLI bin/domov cez podproces."""
import json
import os
import re
import subprocess
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from types import SimpleNamespace

import pytest

from rd import kroky as K
from rd.kontext import ZOSTAVY
from rd.kroky.k03_trezor import SPUSTAC
from rd.stroj import ChybaPrikazu, Stroj, Vystup, len_cita
from testy.test_zaloha import FalosnyProxmox

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOMOV = os.path.join(REPO, "bin", "domov")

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
        if list(prikaz) == ["test", "-f", K.DOKLAD_HTML]:       # dom, ktorý ešte nikto neodovzdal
            kod = 1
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
    with pytest.raises(K.NesplneneZavislosti) as chyba:
        K.sprav("03-caka", kontext(), str(tmp_path))
    assert chyba.value.priciny == [("02-zly", 1, "kontrola")]
    assert "Oprav to." not in str(chyba.value)


def test_zavislost_zo_zistenych_vysledkov_bez_opakovania():
    class Vetva(K.Krok):
        zavisi = ("08-hlas", "iny")

    kroky = {"medzi": Vetva(), "08-hlas": K.Krok(), "iny": K.Krok()}
    tajne = "nepreberaj obsah z programu"
    vysledky = {"medzi": [], "08-hlas": [K.Zistenie(True, ""), K.Zistenie(False, tajne)],
                "iny": [K.Zistenie(False, tajne, caka=K.CLOVEK)]}
    dovody = K._priciny(kroky, vysledky, {"08-hlas": ["povely", "dohlad"]}, "medzi")
    assert dovody == [("08-hlas", 2, "dohlad"), ("iny", 1, "clovek")]
    e = K._prekazka("15-aplikacia", "medzi", dovody)
    assert tajne not in str(e) and "stav dohľadu" in str(e) and "človeka" in str(e)


def test_zdroj_08_presne_podla_poradia_a_bez_textu():
    from rd.kroky.k04_ha import rozbor_zisteni
    from rd.kroky.k08_hlas import _zdroj

    mena = []

    def oznac(ident):
        mena.append(_zdroj("povely", ident))

    polia = [{"id": meno, "ok": False, "co": "cudzí text", "rada": ""} for meno in
             ("skuska", "profil", "spojenie", "neschvaleny_text", ["skuska"])]
    vysledky = rozbor_zisteni(json.dumps(polia), oznac=oznac)
    assert mena == ["textova_otazka", "profil", "spojenie", "nerozpoznany", "nerozpoznany"]
    dovody = K._priciny({}, {"08-hlas": vysledky}, {"08-hlas": mena}, "08-hlas")
    assert dovody == [("08-hlas", i, zdroj) for i, zdroj in enumerate(mena, 1)]
    chyba = str(K._prekazka("15-aplikacia", "08-hlas", dovody))
    assert "cudzí text" not in chyba and "neschvaleny_text" not in chyba and "textovú otázku" in chyba
    assert _zdroj("dohlad", "skuska") == "dohlad"
    for chybny in ("", "[]", json.dumps([polia[0], {}])):
        mena.clear()
        vysledky = rozbor_zisteni(chybny, oznac=oznac)
        assert mena == ["bez_odpovede"] and len(vysledky) == 1 and not vysledky[0].ok


# --- CLI bin/domov cez podproces -------------------------------------------

EXTRA_KROKY = {
    "k97_uspech.py": KROK_OK + "class U(T):\n    id = '97-uspech'\n    nazov = 'Test uspech'\nKROK = U()\n",
    "k98_caka.py": KROK_OK + "class C(T):\n    id = '98-caka'\n    zavisi = ('99-clovek',)\nKROK = C()\n",
    "k99_clovek.py": (
        "from rd.kroky import Krok, Zistenie\n"
        "class L(Krok):\n"
        "    id = '99-clovek'\n"
        "    nazov = 'Test clovek'\n"
        "    clovek = 'Co v kroku robi clovek.'\n"
        "    def over(self, k): return [Zistenie(False, 'Nespravene.', 'Oprav to rucne.', 'clovek')]\n"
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
        [sys.executable, DOMOV, *args],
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
    assert r.stdout == "✗ Nespravene. Treba človeka: Oprav to rucne.\n"


OK, ZLE = K.Zistenie(True, "a"), K.Zistenie(False, "b", "Opravte to.")
CAKA, SIET = K.Zistenie(False, "c", "Urobte to.", K.CLOVEK), K.Zistenie(False, "d", "Počkajte.", K.INTERNET)


def test_krok_vie_ci_ho_spusta_clovek_alebo_aktualizacia(monkeypatch, capsys):
    """Aktualizácia neúspešný krok zopakuje. Krok, ktorý druhé spustenie berie ako súhlas človeka, to musí rozoznať."""
    domov, videne = _spustac(), []
    k = K.Krok()
    k.id, k.nazov, k.clovek, k.over = "01-a", "Krok", "Prehľad.", lambda _: [OK]
    k.sprav = lambda s_cim: videne.append(s_cim.nastavenie["aktualizacia"])
    monkeypatch.setattr(domov.K, "nacitaj_kroky", lambda *a: {"01-a": k})
    monkeypatch.setattr(domov, "vytvor_kontext", kontext)
    monkeypatch.setattr(K, "zapis_stav", lambda *a: None)
    assert domov.main(["sprav", "01-a"]) == domov.main(["sprav", "01-a", "--json", "--tento-strom"]) == 0
    assert videne == [False, True]


@pytest.mark.parametrize("zistenia, kod", [
    ([OK], 0), ([], 1), ([OK, ZLE], 1), ([OK, CAKA], 3), ([CAKA, ZLE], 1), ([CAKA, SIET], 1), ([SIET], 1)])
def test_kod_3_len_ked_sa_caka_uz_len_na_cloveka(zistenia, kod, monkeypatch, capsys, zamok_kroku):
    domov = _spustac()
    k = K.Krok()
    k.id, k.nazov, k.clovek, k.over, k.sprav = "01-a", "Krok", "Prehľad.", lambda _: zistenia, lambda _: None
    monkeypatch.setattr(domov.K, "nacitaj_kroky", lambda *a: {"01-a": k})
    monkeypatch.setattr(domov, "vytvor_kontext", kontext)
    monkeypatch.setattr(K, "zapis_stav", lambda *a: None)
    assert K.kod(zistenia) == domov.main(["over", "01-a"]) == domov.main(["over"]) == domov.main(["sprav", "01-a"]) == kod
    vystup = capsys.readouterr().out
    assert "Prehľad." not in vystup and ("Treba človeka: Urobte to." in vystup) is (CAKA in zistenia)


def test_bez_internetu_sa_na_dome_pracovat_da(monkeypatch):
    def krok(id_, zistenie, *zavisi):
        k = K.Krok()
        k.id, k.zavisi, k.over, k.sprav = id_, zavisi, lambda _: [zistenie], lambda _: None
        return k
    kroky = {k.id: k for k in (krok("00-a", SIET), krok("01-b", OK, "00-a"), krok("02-c", ZLE, "01-b"), krok("03-d", OK, "02-c"))}
    monkeypatch.setattr(K, "nacitaj_kroky", lambda *a: kroky)
    monkeypatch.setattr(K, "zapis_stav", lambda *a: None)
    assert K.stav(kontext()) == {"00-a": "nehotovy", "01-b": "hotovy", "02-c": "nehotovy", "03-d": "caka"}
    assert K.sprav("01-b", kontext()) == [OK]
    with pytest.raises(K.NesplneneZavislosti):
        K.sprav("03-d", kontext())


def test_kontrola_domu_nespusti_ziadny_krok_dvakrat(monkeypatch, capsys):
    """Odovzdanie kontroluje aj všetky ostatné kroky. Bez toho, čo sa o nich už vie, by celá kontrola trvala dvojnásobne."""
    from rd.kroky.k13_odovzdanie import KROK as odovzdanie
    beh = []

    def krok(id_, *zavisi):
        k = K.Krok()
        k.id, k.nazov, k.zavisi, k.over = id_, "Krok", zavisi, lambda _: beh.append(id_) or [OK]
        return k
    kroky = {"01-a": krok("01-a"), "13-odovzdanie": odovzdanie, "15-b": krok("15-b", "01-a")}
    for meno, hodnota in (("zavisi", ("01-a",)), ("kroky", lambda: kroky), ("vlastne", lambda k: [])):
        monkeypatch.setattr(odovzdanie, meno, hodnota)
    monkeypatch.setattr(K, "nacitaj_kroky", lambda *a: kroky)
    assert set(K.stav(kontext()).values()) == {"hotovy"} and sorted(beh) == ["01-a", "15-b"]
    beh.clear()
    domov = _spustac()
    monkeypatch.setattr(domov, "vytvor_kontext", kontext)
    assert domov.main(["over"]) == 0 and sorted(beh) == ["01-a", "15-b"]
    beh.clear()
    assert domov.main(["over", "13-odovzdanie"]) == 0 and sorted(beh) == ["01-a", "15-b"]       # sám o nich nevie nič


def test_vypadok_internetu_krok_00_pomenuje():
    class BezInternetu(Falosny):
        def spusti(self, prikaz, **volby):
            if prikaz[0] == "curl":
                assert volby.get("over") is False
                return Vystup(6, "000", "")
            return Vystup(0, "no\n", "") if prikaz[0] == "timedatectl" else super().spusti(prikaz, **volby)
    zle = [z for z in K.over_krok(K.nacitaj_kroky()["00-pripravenost"], kontext(BezInternetu())) if not z.ok]
    assert zle[0].co == "Internet práve nejde." and len(zle) == 2 and K.len_internet(zle)

    class JednaStrankaStoji(Falosny):
        def spusti(self, prikaz, **volby):
            return Vystup(6, "000", "") if prikaz[-1] == "https://www.home-assistant.io" else super().spusti(prikaz, **volby)
    assert K.kod(K.over_krok(K.nacitaj_kroky()["00-pripravenost"], kontext(JednaStrankaStoji()))) == 0


def test_mala_rezerva_disku_hotovy_dom_nezastavi():
    k = kontext()
    male = DOBRY_PVESM.replace("88542112", "14000000").replace("190000000", "10000000")
    k.stroje["hostitel"].spusti = lambda prikaz, **v: Vystup(0, male, "") if prikaz[0] == "pvesm" else (
        Falosny.spusti(k.stroje["hostitel"], prikaz, **v))
    krok = K.nacitaj_kroky()["00-pripravenost"]
    assert [z.co for z in K.over_krok(krok, k) if not z.ok] == ["Voľné miesto na úložisku local pre stroje domácnosti: 13 GiB."]
    k.stroje.update(ha=Falosny(), mozog=Falosny(), agenti=Falosny())
    assert K.kod(K.over_krok(krok, k)) == 0


def test_rada_o_zaznamoch_povie_aj_na_ktorom_stroji():
    najdene = [(c.name, r) for d in ("rd", "jadro") for c in Path(REPO, d).rglob("*.py")
               for r in c.read_text(encoding="utf-8").splitlines() if "journalctl -u" in r]
    assert najdene and not [x for x in najdene if not re.search(r"[Nn]a stroji", x[1])]
    assert K.pozri_zaznam("mozog", "a", "b") == "na stroji mozog pozrite journalctl -u a a journalctl -u b"


def test_jednotky_spustaju_domov_cez_python_a_nezavisia_od_prava_suboru():
    riadky = [r for c in Path(REPO, "instalacia").rglob("*.service") for r in c.read_text(encoding="utf-8").splitlines()
              if r.startswith("Exec") and "/bin/domov " in r]
    assert len(riadky) >= 2
    assert all(r.partition("=")[2].startswith("/usr/bin/python3 -I -B /opt/redimo-domov/bin/domov ") for r in riadky), riadky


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


# --- poradie a skúška celého nasadenia nasucho -------------------------------

def _kroky(**zavisi):
    return {i.replace("_", "-").lstrip("k"): SimpleNamespace(zavisi=tuple(z.split()), posledny=False) for i, z in zavisi.items()}


def test_poradie_je_podla_zavislosti_nie_podla_cisla():
    assert K.poradie(_kroky(k01="", k02="15", k03="02", k15="01", k16="")) == ["01", "15", "02", "03", "16"]


def test_co_pojde_pri_aktualizacii():
    kroky = _kroky(k01="", k02="01 07", k03="02", k04="", k05="04", k07="", k15="01", k16="04", k17="15")
    # 07 domácnosť nemala hotový a začal na ňom stáť 02; 15 a 17 sú nové, 16 nový nemá na čom stáť, 03 je teraz pokazený.
    assert K._na_beh(kroky, {"01", "02", "99"}, {"03"}, {"01", "02", "03", "04", "05", "07", "99"}) == [
        ("01", True, False), ("07", True, False), ("02", True, False), ("03", False, False), ("15", False, True),
        ("17", False, True)]


def test_krok_ktory_musi_prejst_bez_svojich_zavislosti():
    """Kanál bez súhlasu sa zastaví aj v dome, ktorý nemá hotový profil."""
    kroky = _kroky(k01="", k06="01", k11="01 06")
    assert K._na_beh(kroky, {"01"}, set(), set(kroky), {"11"}) == [("01", True, False), ("11", True, False)]


class Hotovy(Stroj):
    """Stroj hotovej domácnosti: na otázku odpovie, akoby všetko bežalo. Čo by niečo zmenilo, sa pri skúške nesmie ani spustiť."""

    def __init__(self, meno):
        self.meno = meno
        self.subory = {f"/etc/kardea/domacnost/{c.name}": c.read_bytes() for c in Path(REPO, "domacnost-vzor").iterdir()}
        self.subory["/etc/kardea/kanal.json"] = b'{"domacnost": "dom-bkrtzmwqfh"}'
        self.subory["/etc/redimo-domov/siet/suhlas.json"] = b'{"verzia": 9}'
        self.subory["/etc/kardea/sluzby.json"] = b'{"sluzby": []}'

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        p = [str(x) for x in prikaz]
        assert cita and len_cita(p), p
        pevne = {"systemctl": {"is-active": "active", "is-enabled": "enabled"}.get(p[1], "@1766500000"), "date": "1766500000",
                 "ip": "2: eth0    inet 192.0.2.11/24 scope global eth0", "mariadb": "\n".join(map(str, range(1, 99))),
                 "/opt/kardea/bin/kardea_moduly.py": "[]", "/opt/kardea/bin/kardea_brana_config.py": "Účty AI: žiadny",
                 SPUSTAC: "HA_TOKEN aktívny\nKARDEA_HA_SSH aktívny"}
        return Vystup(0, pevne.get(p[0], ""), "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(f"cat: {cesta}")
        return self.subory[cesta]


class HaStroj:
    meno = "ha"

    def adresa(self):
        return "192.0.2.10"


def _hotova_domacnost(moduly=None):
    mozog, pocitac = Hotovy("mozog"), FalosnyProxmox()
    pocitac.subory["/opt/redimo-domov/bin/domov"] = b""
    pocitac._test = lambda cmd: (0, "", "")
    pocitac._systemctl = lambda cmd: (0, "active\n" if cmd[1] == "is-active" else "enabled\n", "")
    profil = json.loads(mozog.subory["/etc/kardea/domacnost/domacnost.json"])
    profil["moduly"].update(moduly or {})
    mozog.subory["/etc/kardea/domacnost/domacnost.json"] = json.dumps(profil).encode()
    k = K.Kontext({"hostitel": pocitac, "ha": HaStroj(), "mozog": mozog, "agenti": Hotovy("agenti")},
                  {"stroje": ZOSTAVY["odporucana"], "zalohy": {"ulozisko": "zalohy", "cas": "03:30",
                                                              "drz": {"denne": 7, "tyzdenne": 4, "mesacne": 3}}},
                  None, lambda m: None)
    return k, pocitac


@pytest.mark.parametrize("moduly", [{}, {"kanal": True, "siet": False, "pamat": False}], ids=["bežné", "s kanálom"])
def test_kazdy_krok_vie_povedat_co_by_zmenil(moduly):
    """Vydanie s krokom, ktorý to nevie, by sa v žiadnej domácnosti nenasadilo. Nový krok sa sem pridá sám."""
    k, pocitac = _hotova_domacnost(moduly)
    plan = K.plan(k, hotove=list(K.nacitaj_kroky()))
    assert [p["id"] for p in plan] == K.poradie(K.nacitaj_kroky())
    assert [p["chyba"] for p in plan if p["chyba"]] == []
    assert not [v for v in pocitac.volania if not len_cita(v)]
    zmeny = {p["id"]: p["zmeny"] for p in plan}
    for krok, program in (("04-ha", "kardea_ha_priprava.py"), ("05-ucty", "kardea_brana_siet.py"),
                          ("08-hlas", "kardea_ha_povely.py"), ("09-moduly", "kardea_moduly.py")):
        assert any(z.get("prikaz", [""])[0] == f"/opt/kardea/bin/{program}" for z in zmeny[krok]), krok
    # Ten istý súbor prenášajú dva kroky. Druhý ho už nájde na mieste, preto sa neukáže dvakrát.
    zapisy = [(z["stroj"], z["zapis"]) for p in plan for z in p["zmeny"] if "zapis" in z]
    assert len(zapisy) == len(set(zapisy)) and ("mozog", "/opt/kardea/bin/kardea_ha_poistky.py") in zapisy


def test_krok_ktory_zmeny_nepozna_plan_zastavi(tmp_path, capsys):
    napis_krok(tmp_path, "k96_hluchy.py", KROK_OK.replace("def sprav(self, k): pass", "def sprav(self, k): raise ValueError('x')")
               + "class H(T):\n    id, nazov = '96-hluchy', 'Hluchý'\nKROK = H()\n")
    napis_krok(tmp_path, "k97_dobry.py", KROK_OK + "class D(T):\n    id, nazov = '97-dobry', 'Dobrý'\nKROK = D()\n")
    extra, vsetky = {"REDIMO_DOMOV_KROKY_EXTRA": str(tmp_path)}, K.nacitaj_kroky(str(tmp_path))

    def domov(hotove, *volby, nove=()):
        r = spusti_domov(["plan", "--json", "--hotove", hotove, "--zname", ",".join(set(vsetky) - set(nove)), *volby], extra)
        return r.returncode, {k["id"]: k["chyba"] for k in json.loads(r.stdout)["kroky"]}
    hluchy = "Krok 96-hluchy nevie povedať, čo by zmenil: x"
    assert domov("96-hluchy", nove=["97-dobry"]) == (1, {"96-hluchy": hluchy, "97-dobry": None})
    assert domov("00-pripravenost") == (0, {"00-pripravenost": None}) and domov("97-dobry", nove=["96-hluchy"])[0] == 1
    # Krok, ktorý nefungoval už predtým, vydanie nezdrží.
    assert domov("97-dobry", "--pokazene", "96-hluchy") == (0, {"96-hluchy": hluchy, "97-dobry": None})
    r = spusti_domov(["plan"], extra)
    assert r.returncode == 1 and "✗ Krok 96-hluchy nevie" in r.stdout and "✓ 97-dobry Dobrý, počet zmien: 0" in r.stdout


def test_domov_sprav_nesplnena_zavislost_kod_2(extra_adresar):
    r = spusti_domov(["sprav", "98-caka"], {"REDIMO_DOMOV_KROKY_EXTRA": extra_adresar})
    assert r.returncode == 2
    assert "čaká sa na človeka" in r.stderr


def test_domov_zavislost_json_bez_obsahu(extra_adresar):
    r = spusti_domov(["sprav", "98-caka", "--json"], {"REDIMO_DOMOV_KROKY_EXTRA": extra_adresar})
    assert r.returncode == 2
    assert json.loads(r.stdout) == {"id": "98-caka", "ok": False,
                                   "priciny": [{"krok": "99-clovek", "poradie": 1, "zdroj": "clovek"}]}
    assert "Nespravene." not in r.stdout + r.stderr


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


@pytest.fixture
def zamok_kroku(tmp_path, monkeypatch):
    """Každá skúšobná domácnosť má svoj zámok aj pri súbežnom spustení testov."""
    monkeypatch.setattr(K, "ZAMOK_KROKU", str(tmp_path / "beh" / "krok.lock"))
    monkeypatch.delenv("REDIMO_DOMOV_ZAMOK_FD", raising=False)


def _spustac():
    """bin/domov ako modul, aby sa dal volať bez nového procesu."""
    domov = module_from_spec(spec_from_loader("domov_skuska", SourceFileLoader("domov_skuska", DOMOV)))
    domov.__loader__.exec_module(domov)
    return domov


def test_napoveda_ukaze_opis_kazdeho_prikazu_a_chyba_je_po_slovensky(capsys):
    domov = _spustac()

    def povie(*argumenty):
        with pytest.raises(SystemExit) as koniec:
            domov.main(list(argumenty))
        von = capsys.readouterr()
        return koniec.value.code, von.out + von.err
    kod, cela = povie("-h")
    prikazy = re.findall(r"^  domov ([a-z-]+)", domov.__doc__, re.M)
    assert kod == 0 and re.findall(r"^  domov ([a-z-]+)", cela, re.M) == prikazy
    for p in set(prikazy):
        kod, text = povie(p, "-h")
        assert kod == 0 and set(re.findall(r"^  domov ([a-z-]+)", text, re.M)) == {p}, p
    assert "schváli ju človek cez kanal schval" in povie("balik", "-h")[1]             # aj pokračovanie opisu
    assert povie("nieco")[0] == 2 and "Nerozumiem príkazu" in povie("nieco")[1] and "chýba krok" in povie("sprav")[1]


def test_domov_json_plati_pre_kazdy_prikaz(monkeypatch, capsys, zamok_kroku):
    domov = _spustac()
    argumenty = {"sprav": ["x"], "zalohy": ["odlozit"], "modul": ["zapni", "x"], "aktualizacie": ["odlozit", "3"],
                 "kanal-kod": ["x"], "kanal": ["stav"], "siet": ["stav"], "skupina": ["stav"], "vetva": ["zoznam"],
                 "balik": ["x"], "agent": ["claude"], "ukaz": ["1"], "schval": ["1"], "zamietni": ["1"], "skusobna": ["stav"],
                 "udaje": ["vyber"], "aplikacia": ["zariadenia"], "git": ["stav"],
                 "sluzba": ["stav"]}
    prikazy = {meno.removeprefix("prikaz_").replace("_", "-"): meno for meno in dir(domov) if meno.startswith("prikaz_")}
    assert set(prikazy) == set(re.findall(r"^  domov ([a-z-]+)", domov.__doc__, re.M))      # každý príkaz je opísaný v nápovede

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
    with open(DOMOV, encoding="utf-8") as f:
        assert f.read().count("print(json.dumps(") == 1                              # iná cesta na výstup nie je


def test_domov_dalsi_vypise_prvy_nehotovy(extra_adresar, tmp_path):
    r = spusti_domov(["dalsi"], {"TEST_FALOSNY": "zly", "REDIMO_DOMOV_KROKY_EXTRA": extra_adresar,
                                 "REDIMO_DOMOV_STAV_SUBOR": str(tmp_path / "stav.json")})
    assert r.returncode == 0
    assert r.stdout == "✗ 00-pripravenost Pripravenosť hostiteľa. Spustite: bin/domov sprav 00-pripravenost\n"


def test_dalsi_povie_co_ma_urobit_clovek_az_ked_to_naozaj_ide(monkeypatch, capsys, tmp_path):
    domov, zistenia = _spustac(), [OK, CAKA]
    k = K.Krok()
    k.id, k.nazov, k.clovek, k.over, k.sprav = "07-a", "Krok sedem", "Prehľad.", lambda _: zistenia, lambda _: None
    monkeypatch.setattr(domov.K, "nacitaj_kroky", lambda *a: {"07-a": k})
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: K.Kontext({}, {"stav_subor": str(tmp_path / "stav.json")}, None, print))

    def dalsi():
        assert domov.main(["dalsi"]) == 0
        text = capsys.readouterr().out
        assert domov.main(["dalsi", "--json"]) == 0
        return text, json.loads(capsys.readouterr().out)["dalsi"]
    text, udaje = dalsi()                                        # krok ešte nebežal, človek nemá čo robiť
    assert text == "✗ 07-a Krok sedem. Spustite: bin/domov sprav 07-a\n"
    assert udaje == {"id": "07-a", "nazov": "Krok sedem", "stav": "nehotovy", "prikaz": "bin/domov sprav 07-a",
                     "clovek": "", "zle": []}
    assert domov.main(["sprav", "07-a"]) == 3
    capsys.readouterr()
    text, udaje = dalsi()
    assert text == ("✗ 07-a Krok sedem. Čaká sa na človeka.\n✗ c Treba človeka: Urobte to.\n"
                    "Potom spustite: bin/domov sprav 07-a\n")
    assert udaje["clovek"] == "Urobte to." and [z["co"] for z in udaje["zle"]] == ["c"]
    zistenia.append(ZLE)                                         # chybu opraví agent, človeka zatiaľ netreba
    text, udaje = dalsi()
    assert "Treba to opraviť.\n" in text and "✗ b Rada: Opravte to." in text and udaje["clovek"] == ""
    zistenia[:] = [OK]
    text, udaje = dalsi()
    assert text == "Všetky kroky sú hotové.\n" and udaje is None


def test_dalsi_ponukne_novy_krok_skor_nez_ten_co_na_nom_zacal_stat(monkeypatch, capsys):
    domov = _spustac()

    def krok(id_, hotovy, *zavisi):
        k = K.Krok()
        k.id, k.nazov, k.zavisi, k.over = id_, f"Krok {id_}", zavisi, lambda _: [K.Zistenie(hotovy, "Stav.")]
        return k
    kroky = {k.id: k for k in (krok("07-a", True), krok("08-b", False, "07-a", "15-c"), krok("15-c", False, "07-a"))}
    monkeypatch.setattr(domov.K, "nacitaj_kroky", lambda *a: kroky)
    monkeypatch.setattr(domov, "vytvor_kontext", kontext)
    assert domov.main(["dalsi", "--json"]) == 0 and json.loads(capsys.readouterr().out)["dalsi"]["id"] == "15-c"
    assert domov.main(["kroky", "--json"]) == 0
    assert [k["id"] for k in json.loads(capsys.readouterr().out)["kroky"]] == ["07-a", "15-c", "08-b"]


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
