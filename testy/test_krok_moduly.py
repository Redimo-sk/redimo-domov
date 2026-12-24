"""Krok 09-moduly a príkaz bin/domov modul cez falošný stroj, ktorý má súbory v dočasnom priečinku."""
import json
import os
import shutil
import subprocess
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from types import SimpleNamespace

import pytest

from rd import kroky as K
from rd.kroky import k09_moduly as k09
from rd.stroj import ChybaPrikazu, Stroj, Vystup

REPO = Path(__file__).resolve().parents[1]
DOBRE = json.dumps([{"id": "modul-hlas", "ok": True, "co": "Modul Hlásenia má všetko.", "rada": ""}])
ZLE = json.dumps([{"id": "modul-hlas", "ok": False, "co": "Niečo chýba.", "rada": "Doplňte to."}])
JEDNOTKY = json.dumps([{"id": "satelity", "ok": True, "co": "Jednotky sú v poriadku.", "rada": ""}])
ZLA_JEDNOTKA = json.dumps([{"id": "satelit", "ok": False, "co": "Jednotka je nedostupná.", "rada": "Zapojte ju."}])


class Mozog(Stroj):
    """Cesty stroja sú pod priečinkom koren, kontrola profilu beží naozaj."""

    def __init__(self, koren: Path):
        self.meno, self.koren, self.vystup, self.volania, self.cas = "mozog", koren, DOBRE, [], "20260114-180000\n"
        self.satelity = JEDNOTKY

    def _c(self, cesta) -> Path:
        return self.koren / str(cesta).lstrip("/")

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        p = [str(x) for x in prikaz]
        self.volania.append(p)
        if p[0] == k09.PROGRAM:
            return Vystup(0, self.vystup, "")
        if p[0] == k09.SATELITY:
            return Vystup(0, self.satelity, "")
        if p[0] == "date":
            return Vystup(0, self.cas, "")
        if p[0] == "python3":
            r = subprocess.run([sys.executable, "-I", REPO / "jadro/kardea/bin/kardea_domacnost.py", "over", self._c(p[4])],
                               capture_output=True, text=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            return Vystup(r.returncode, r.stdout, r.stderr)
        if p[0] == "cp":
            ciel = self._c(p[3])                             # do priečinka, ktorý už je, cp kopíruje dovnútra
            shutil.copytree(self._c(p[2]), ciel / Path(p[2]).name if ciel.exists() else ciel, dirs_exist_ok=True)
        elif p[:2] == ["rm", "-rf"]:
            shutil.rmtree(self._c(p[2]), ignore_errors=True)
        elif p[0] == "rm":
            for c in p[3:]:
                self._c(c).unlink()
        elif p[0] in ("install", "mkdir"):
            for c in (x for x in p[1:] if x.startswith("/")):
                self._c(c).mkdir(parents=True, exist_ok=True)
        elif p[0] == "test":
            return Vystup(0 if self._c(p[2]).is_file() else 1, "", "")
        elif p[0] == "find":
            su = [c for x in p[1:-2] for c in sorted(self._c(x).rglob("*")) if c.is_file()]
            return Vystup(0, "".join(f"/{c.relative_to(self.koren).as_posix()}\n" for c in su), "")
        else:
            raise AssertionError(p)
        return Vystup(0, "", "")

    def citaj(self, cesta):
        try:
            return self._c(cesta).read_bytes()
        except OSError as e:
            raise ChybaPrikazu(str(cesta)) from e

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self._c(cesta).parent.mkdir(parents=True, exist_ok=True)
        self._c(cesta).write_bytes(obsah if isinstance(obsah, bytes) else obsah.encode())
        self.volania.append(["zapis", cesta, oct(prava), vlastnik])


@pytest.fixture
def k(tmp_path, monkeypatch):
    """Vydanie je kópia skutočného; zápis súborov píše iný agent, tu ho zastúpi prázdny súbor."""
    vydanie = tmp_path / "vydanie"
    shutil.copytree(REPO / "jadro", vydanie / "jadro", ignore=shutil.ignore_patterns("__pycache__"))
    zapis = vydanie / "jadro/kardea/bin/kardea_ha_subory.py"
    if not zapis.exists():
        zapis.write_text("# zápis súborov do Home Assistanta\n", encoding="utf-8")
    monkeypatch.setattr(k09, "REPO", vydanie)
    stroj = Mozog(tmp_path / "stroj")
    shutil.copytree(REPO / "domacnost-vzor", stroj._c(k09.PROFIL))
    hlasenia = []
    kontext = K.Kontext({"mozog": stroj}, {}, None, hlasenia.append)
    kontext.hlasenia = hlasenia
    return kontext


def moduly(k):
    return json.loads(k.stroje["mozog"].citaj(f"{k09.PROFIL}/domacnost.json"))["moduly"]


# --- krok --------------------------------------------------------------------------------------

def test_krok_je_v_poradi_a_bez_stroja_povie_co_robit(k):
    kroky = K.nacitaj_kroky()
    assert kroky["09-moduly"].zavisi == ("08-hlas",)
    prazdny = K.Kontext({}, {}, None, print)
    (z,) = k09.KROK.over(prazdny)
    assert not z.ok and "01-stroje" in z.rada


def test_prenesie_programy_moduly_a_makra_a_druhy_raz_nic_nepise(k):
    s = k.stroje["mozog"]
    k09.KROK.sprav(k)
    for cesta in ("bin/kardea_moduly.py", "bin/kardea_ha_subory.py", "moduly/hlas/modul.json", "moduly/svetla/balicek.yaml.tpl",
                  "homeassistant/sablony/redimo_domov.jinja", "homeassistant/balicky/redimo_domov_poistky.yaml.tpl"):
        assert s._c(f"{k09.KARDEA}/{cesta}").is_file(), cesta
    assert s._c(f"{k09.KARDEA}/bin/triedenie.py").is_file()                # poistky ho potrebujú vedľa seba
    assert not [c for c in k09.subory_vydania() if c.endswith(".pyc")]
    assert s.volania[-2:] == [[k09.PROGRAM, "nastav"], [k09.SATELITY, "nastav"]]    # jednotky po moduloch
    assert [v for v in s.volania if v[0] == k09.SATELITY] == [[k09.SATELITY, "nastav"]]
    assert ["zapis", k09.PROGRAM, "0o755", "root:root"] in s.volania
    assert ["zapis", k09.SATELITY, "0o755", "root:root"] in s.volania
    s.volania.clear()
    k09.KROK.sprav(k)
    assert not [v for v in s.volania if v[0] in ("zapis", "rm")]


def test_zmaze_len_subor_ktory_z_modulu_vypadol(k):
    s = k.stroje["mozog"]
    s.zapis(f"{k09.KARDEA}/moduly/hlas/stary.tpl", "x")
    s.zapis(f"{k09.KARDEA}/moduly/vlastny/modul.json", "x")
    k09.KROK.sprav(k)
    assert not s._c(f"{k09.KARDEA}/moduly/hlas/stary.tpl").exists()
    assert s._c(f"{k09.KARDEA}/moduly/vlastny/modul.json").is_file()


def test_neuspech_programu_je_chyba_aj_v_kontrole(k):
    s = k.stroje["mozog"]
    assert [z.ok for z in K.over_krok(k09.KROK, k)] == [True, True]
    assert s.volania[-2:] == [[k09.PROGRAM, "over"], [k09.SATELITY, "over"]]
    s.satelity = ZLA_JEDNOTKA
    assert [z.ok for z in K.over_krok(k09.KROK, k)] == [True, False]
    with pytest.raises(ChybaPrikazu, match="Jednotka je nedostupná. Zapojte ju."):
        k09.KROK.sprav(k)
    s.satelity, s.vystup = JEDNOTKY, ZLE
    assert [z.ok for z in K.over_krok(k09.KROK, k)] == [False, True]
    with pytest.raises(ChybaPrikazu, match="Niečo chýba. Doplňte to."):
        k09.KROK.sprav(k)
    s.vystup = "pád programu"
    s.satelity = ""
    assert [z.co for z in K.over_krok(k09.KROK, k)] == ["Moduly ešte nie sú nasadené.",
                                                        "Hlasové jednotky ešte nie sú skontrolované."]
    with pytest.raises(ChybaPrikazu, match="nedokončil"):
        k09.KROK.sprav(k)


# --- zapnutie a vypnutie -----------------------------------------------------------------------

def test_zapne_modul_a_doterajsi_profil_odlozi(k):
    s = k.stroje["mozog"]
    pred = s.citaj(f"{k09.PROFIL}/domacnost.json")
    assert k09.KROK.prepni(k, "tv", True) == 0
    assert moduly(k)["tv"] is True and moduly(k)["hlas"] is True
    assert s.citaj(f"{k09.ZALOHY}/20260114-180000/domacnost.json") == pred
    assert ["zapis", f"{k09.PROFIL}/domacnost.json", "0o640", "root:kardea"] in s.volania
    assert not s._c(k09.SKUSKA).exists()
    assert "Modul tv je v profile zapnutý." in k.hlasenia[-1] and "sprav 09-moduly" in k.hlasenia[-1]
    s.volania.clear()
    assert k09.KROK.prepni(k, "tv", True) == 0
    assert not [v for v in s.volania if v[0] in ("zapis", "cp")]


def test_modul_mimo_home_assistanta_ukaze_svoj_krok(k):
    assert k09.KROK.prepni(k, "kanal", True) == 0
    assert "sprav 11-kanal" in k.hlasenia[-1] and "09-moduly" not in k.hlasenia[-1]
    assert k09.KROK.prepni(k, "kanal", False) == 0 and k.hlasenia[-1] == "Modul kanal je v profile vypnutý."


def test_povie_co_s_modulom_suvisi(k):
    assert k09.KROK.prepni(k, "hlas", False) == 0
    veta = next(v for v in k.hlasenia[-1].split(". ") if "nebude fungovať" in v)
    assert "svetla" in veta and "hlas" not in veta
    k09.KROK.prepni(k, "svetla", False)
    k09.KROK.prepni(k, "svetla", True)
    assert "Potrebuje aj hlas" in k.hlasenia[-1]


def test_neznamy_modul_a_neplatny_profil_nic_nezmenia(k):
    s = k.stroje["mozog"]
    pred = s.citaj(f"{k09.PROFIL}/domacnost.json")
    assert k09.KROK.prepni(k, "neviem", True) == 2 and "neznámy modul 'neviem'" in k.hlasenia[-1]
    s.zapis(f"{k09.PROFIL}/roly.json", "{")
    assert k09.KROK.prepni(k, "tv", True) == 1 and "roly.json" in k.hlasenia[-1]
    assert s.citaj(f"{k09.PROFIL}/domacnost.json") == pred
    assert not s._c(k09.SKUSKA).exists() and not s._c(k09.ZALOHY).exists()


def test_bez_zalohy_sa_profil_nezmeni(k):
    k.stroje["mozog"].cas = ""
    with pytest.raises(ChybaPrikazu, match="záloha profilu nevznikla"):
        k09.KROK.prepni(k, "tv", True)
    assert moduly(k)["tv"] is False


def test_cakajuci_navrh_a_chybajuci_profil(k):
    s = k.stroje["mozog"]
    s.zapis(f"{k09.NAVRH}/domacnost.json", "{}")
    assert k09.KROK.prepni(k, "tv", True) == 1 and "prijmi-profil" in k.hlasenia[-1] and moduly(k)["tv"] is False
    s._c(f"{k09.NAVRH}/domacnost.json").unlink()
    s._c(f"{k09.PROFIL}/domacnost.json").unlink()
    assert k09.KROK.prepni(k, "tv", True) == 1 and "06-domacnost" in k.hlasenia[-1]


def test_prikaz_domov_modul(k, monkeypatch, capsys):
    zdroj = SourceFileLoader("domov_prikaz", str(REPO / "bin" / "domov"))
    domov = module_from_spec(spec_from_loader("domov_prikaz", zdroj))
    zdroj.exec_module(domov)
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: k)
    zastavene = []
    kanal = SimpleNamespace(sprav=lambda kontext: zastavene.append(moduly(k)["kanal"]))
    monkeypatch.setattr(domov.K, "nacitaj_kroky", lambda *a: {"09-moduly": k09.KROK, "11-kanal": kanal})
    assert domov.main(["modul", "zapni", "tv", "--json"]) == 0
    von = json.loads(capsys.readouterr().out)
    assert von["id"] == "tv" and von["modul"] == 0 and "zapnutý" in von["hlasenia"][-1]
    assert domov.main(["modul", "vypni", "tv"]) == 0 and moduly(k)["tv"] is False
    assert domov.main(["modul", "vypni", "neviem"]) == 2 and zastavene == []
    assert domov.main(["modul", "zapni", "kanal"]) == 0 and zastavene == []
    assert domov.main(["modul", "vypni", "kanal"]) == 0 and zastavene == [False]
    with pytest.raises(SystemExit) as e:
        domov.main(["modul", "prepni", "tv"])
    assert e.value.code == 2
