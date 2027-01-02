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

from testy.test_kroky import zamok_kroku  # noqa: F401

from rd import balik, navrhy
from rd import kroky as K
from rd.kroky import k06_domacnost as k06
from rd.kroky import k09_moduly as k09
from rd.stroj import ChybaPrikazu, Stroj, Vystup

REPO = Path(__file__).resolve().parents[1]
DOBRE = json.dumps([{"id": "modul-hlas", "ok": True, "co": "Modul Hlásenia má všetko.", "rada": ""}])
ZLE = json.dumps([{"id": "modul-hlas", "ok": False, "co": "Niečo chýba.", "rada": "Doplňte to."}])
JEDNOTKY = json.dumps([{"id": "satelity", "ok": True, "co": "Jednotky sú v poriadku.", "rada": ""}])
STRANKA = json.dumps([{"id": "stranka", "ok": True, "co": "Stránka Domov je pripravená.", "rada": ""}])
ZOZNAM = json.dumps([{"id": "nakup", "ok": True, "co": "Zoznam nákupu je v Home Assistante.", "rada": ""}])
ZLA_JEDNOTKA = json.dumps([{"id": "satelit", "ok": False, "co": "Jednotka je nedostupná.", "rada": "Zapojte ju."}])


class Mozog(Stroj):
    """Cesty stroja sú pod priečinkom koren, kontrola profilu beží naozaj."""

    def __init__(self, koren: Path):
        self.meno, self.koren, self.vystup, self.volania, self.cas = "mozog", koren, DOBRE, [], "20260114-180000\n"
        self.satelity, self.stranka, self.zoznam = JEDNOTKY, STRANKA, ZOZNAM
        self.jednotky = {}                                  # (otázka systemctl, jednotka) -> odpoveď

    def _c(self, cesta) -> Path:
        return self.koren / str(cesta).lstrip("/")

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        p = [str(x) for x in prikaz]
        self.volania.append(p)
        if p == ["mariadb", "kardea"]:
            assert vstup.startswith("INSERT INTO portal_zmeny (kto,typ,ruka,ciel,polia) VALUES ")
            return Vystup(0, "", "")
        if p[0] == k09.PROGRAM:
            return Vystup(0, self.vystup, "")
        if p[0] == k09.STRANKA:
            return Vystup(0, self.stranka, "")
        if p[0] == k09.SATELITY:
            return Vystup(0, self.satelity, "")
        if p[0] == k09.ZOZNAMY:
            return Vystup(0, self.zoznam, "")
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
        elif p[0] == "systemctl":
            zapni = {"enable": ("is-enabled", "enabled"), "restart": ("is-active", "active")}.get(p[1])
            if zapni:
                self.jednotky[zapni[0], p[2]] = zapni[1]
            return Vystup(0, self.jednotky.get(tuple(p[1:]), "") + "\n", "")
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
    for meno in ("VERZIA", "NOTICE"):
        shutil.copy(REPO / meno, vydanie / meno)
    monkeypatch.setattr(k09, "REPO", vydanie)
    stroj = Mozog(tmp_path / "stroj")
    shutil.copytree(REPO / "domacnost-vzor", stroj._c(k06.PROFIL))
    hlasenia = []
    kontext = K.Kontext({"mozog": stroj}, {}, None, hlasenia.append)
    kontext.hlasenia = hlasenia
    return kontext


def moduly(k):
    return json.loads(k.stroje["mozog"].citaj(f"{k06.PROFIL}/domacnost.json"))["moduly"]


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
    assert not [c for c in k09.subory_vydania() if c.endswith(".pyc")]
    assert s.volania[-3:] == [[k09.PROGRAM, "nastav"], [k09.STRANKA, "nastav"], [k09.SATELITY, "nastav"]]    # po moduloch
    for cesta in ("bin/kardea_ha_stranka.py", "bin/kardea_ha_pomoc.py", "VERZIA", "NOTICE", "povod.json", "bin/kardea_povod.py"):
        assert s._c(f"{k09.KARDEA}/{cesta}").is_file(), cesta
    assert [v for v in s.volania if v[0] == k09.SATELITY] == [[k09.SATELITY, "nastav"]]
    k.nastavenie["aktualizacia"] = True                       # opakovanie kroku potom nie je súhlas človeka
    k09.KROK.sprav(k)
    assert s.volania[-3:] == [[k09.PROGRAM, "nastav", "aktualizacia"], [k09.STRANKA, "nastav"], [k09.SATELITY, "nastav"]]
    assert ["zapis", k09.PROGRAM, "0o755", "root:root"] in s.volania
    assert ["zapis", k09.SATELITY, "0o755", "root:root"] in s.volania
    s.volania.clear()
    k09.KROK.sprav(k)
    assert not [v for v in s.volania if v[0] in ("zapis", "rm")]


NACITAJ = """import importlib, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
for p in sorted(Path(sys.argv[1]).glob("kardea_*.py")):
    try:
        importlib.import_module(p.stem)
    except ImportError as e:
        print(p.name, e)
"""


def nenacitane(kam) -> str:
    """Programy v priečinku `kam`, ktorým tam niečo chýba. Repozitár nevidia."""
    r = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", NACITAJ, str(kam)], capture_output=True, text=True,
                       encoding="utf-8", cwd=kam, timeout=100)
    return r.stdout + r.stderr


@pytest.mark.parametrize("sada", ("moduly", "balik", "navrhy"))
def test_programom_staci_co_na_stroj_preniesol_krok(k, tmp_path, sada):
    """V repozitári má program všetko poruke. Súbor, ktorý krok zabudol preniesť, by chýbal až v dome, tak ako raz sviatky."""
    if sada == "moduly":
        k09.KROK.sprav(k)
        kam = k.stroje["mozog"]._c(f"{k09.KARDEA}/bin")
    else:
        kam = tmp_path / "program"
        for meno, zdroj in {"balik": balik, "navrhy": navrhy}[sada].subory_programu().items():
            (kam / meno).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(zdroj, kam / meno)
    assert len(list(kam.glob("kardea_*.py"))) > 10 and nenacitane(kam) == ""


def test_nakupny_zoznam_zalozi_skor_nez_vety_a_len_ked_je_modul_zapnuty(k):
    s = k.stroje["mozog"]
    def beh():
        s.volania.clear()
        k09.KROK.sprav(k)
        return [v for v in s.volania if v[0] in (k09.ZOZNAMY, k09.PROGRAM)]
    assert moduly(k)["nakup"] and beh() == [[k09.ZOZNAMY, "nastav", "nakup"], [k09.PROGRAM, "nastav"]]
    assert s._c(k09.ZOZNAMY).is_file()
    assert "Zoznam nákupu je v Home Assistante." in [z.co for z in k09.KROK.over(k)]
    s.zoznam = ZOZNAM.replace("true", "false")
    with pytest.raises(ChybaPrikazu, match="Zoznam nákupu"):                       # moduly sa aj tak nasadia
        k09.KROK.sprav(k)
    assert s.volania[-1] == [k09.SATELITY, "nastav"]
    k09.KROK.prepni(k, "nakup", False)
    assert beh() == [[k09.PROGRAM, "nastav"]] and all(z.ok for z in k09.KROK.over(k))


def test_zmaze_len_subor_ktory_z_modulu_vypadol(k):
    s = k.stroje["mozog"]
    s.zapis(f"{k09.KARDEA}/moduly/hlas/stary.tpl", "x")
    s.zapis(f"{k09.KARDEA}/moduly/vlastny/modul.json", "x")
    k09.KROK.sprav(k)
    assert not s._c(f"{k09.KARDEA}/moduly/hlas/stary.tpl").exists()
    assert s._c(f"{k09.KARDEA}/moduly/vlastny/modul.json").is_file()


def test_neuspech_programu_je_chyba_aj_v_kontrole(k):
    s = k.stroje["mozog"]
    k09.KROK.prepni(k, "nakup", False)
    profil = k06.nacitaj_profil(s)
    assert not any(profil["suhlasy"].get(m) for m in ("ucenie", "pritomnost"))
    ucenie, moduly, jednotky = K.over_krok(k09.KROK, k)
    assert ucenie.ok and ucenie.co == "Učenie z viet zodpovedá súhlasu."
    assert moduly.ok and jednotky.ok
    assert s.volania[-2:] == [[k09.PROGRAM, "over"], [k09.SATELITY, "over"]]
    s.satelity = ZLA_JEDNOTKA
    assert [z.ok for z in K.over_krok(k09.KROK, k)] == [True, True, False]
    with pytest.raises(ChybaPrikazu, match="Jednotka je nedostupná. Zapojte ju.") as chyba:
        k09.KROK.sprav(k)
    assert [z.co for z in chyba.value.zistenia] == ["Jednotka je nedostupná."]         # návrh agenta z nich vyberie len nové
    s.satelity, s.vystup = JEDNOTKY, ZLE
    assert [z.ok for z in K.over_krok(k09.KROK, k)] == [True, False, True]
    with pytest.raises(ChybaPrikazu, match="Niečo chýba. Doplňte to."):
        k09.KROK.sprav(k)
    s.vystup = "pád programu"
    s.satelity = ""
    assert [z.co for z in K.over_krok(k09.KROK, k)] == [ucenie.co, "Moduly ešte nie sú nasadené.",
                                                        "Hlasové jednotky ešte nie sú skontrolované."]
    with pytest.raises(ChybaPrikazu, match="nedokončil"):
        k09.KROK.sprav(k)


# --- zapnutie a vypnutie -----------------------------------------------------------------------

def test_zapne_modul_a_doterajsi_profil_odlozi(k):
    s = k.stroje["mozog"]
    pred = s.citaj(f"{k06.PROFIL}/domacnost.json")
    assert k09.KROK.prepni(k, "tv", True) == 0
    assert moduly(k)["tv"] is True and moduly(k)["hlas"] is True
    assert s.citaj(f"{k06.ZALOHY}/20260114-180000/domacnost.json") == pred
    assert ["zapis", f"{k06.PROFIL}/domacnost.json", "0o640", "root:kardea"] in s.volania
    assert not s._c(k06.SKUSKA).exists()
    assert "Modul tv je v profile zapnutý." in k.hlasenia[-1] and "sprav 09-moduly" in k.hlasenia[-1]
    s.volania.clear()
    assert k09.KROK.prepni(k, "tv", True) == 0
    assert not [v for v in s.volania if v[0] in ("zapis", "cp")]


def test_modul_ktory_caka_na_odpoved_zapne_len_clovek(k):
    s, cesta = k.stroje["mozog"], f"{k06.PROFIL}/domacnost.json"

    def suhlasy():
        return json.loads(s.citaj(cesta)).get("suhlasy")
    s.zapis(cesta, json.dumps({**json.loads(s.citaj(cesta)), "suhlasy": {"tv": None}}))
    k09.KROK.sprav(k)
    assert suhlasy() == {"tv": None} and moduly(k)["tv"] is False                  # nasadenie na odpoveď nemá vplyv
    for zapnut in (False, True, False):
        assert k09.KROK.prepni(k, "tv", zapnut) == 0 and suhlasy() == {"tv": zapnut} and moduly(k)["tv"] is zapnut
    assert k09.KROK.prepni(k, "kamery", True) == 0 and suhlasy() == {"tv": False}


def test_modul_mimo_home_assistanta_ukaze_svoj_krok(k):
    assert k09.KROK.prepni(k, "kanal", True) == 1 and "suhlas" in k.hlasenia[-1]
    s, cesta = k.stroje["mozog"], f"{k06.PROFIL}/domacnost.json"
    s.zapis(cesta, json.dumps({**json.loads(s.citaj(cesta)), "suhlasy": {"kanal": True}}))
    assert k09.KROK.prepni(k, "kanal", True) == 0
    assert "sprav 11-kanal" in k.hlasenia[-1] and "09-moduly" not in k.hlasenia[-1]
    assert k09.KROK.prepni(k, "kanal", False) == 0 and k.hlasenia[-1] == "Modul kanal je v profile vypnutý."


def test_agenti_maju_vety_aj_vlastne_pracovisko(k):
    assert k09.KROK.prepni(k, "agenti", False) == 0 and k.hlasenia[-1].endswith("zmiznú po príkaze bin/domov sprav 09-moduly.")
    assert k09.KROK.prepni(k, "agenti", True) == 0
    assert k.hlasenia[-1].endswith("príkazmi bin/domov sprav 09-moduly a potom bin/domov sprav 10-agenti.")


def test_pamat_ma_okrem_viet_aj_sluzbu(k):
    for zapnut in (False, True):
        assert k09.KROK.prepni(k, "pamat", zapnut) == 0
        assert k.hlasenia[-1].endswith("príkazmi bin/domov sprav 07-pamat a potom bin/domov sprav 09-moduly.")


def test_povie_co_s_modulom_suvisi(k):
    assert k09.KROK.prepni(k, "hlas", False) == 0
    veta = next(v for v in k.hlasenia[-1].split(". ") if "nebude fungovať" in v)
    assert "svetla" in veta and "hlas" not in veta
    k09.KROK.prepni(k, "svetla", False)
    k09.KROK.prepni(k, "svetla", True)
    assert "Potrebuje aj hlas" in k.hlasenia[-1]


def test_neznamy_modul_a_neplatny_profil_nic_nezmenia(k):
    s = k.stroje["mozog"]
    pred = s.citaj(f"{k06.PROFIL}/domacnost.json")
    assert k09.KROK.prepni(k, "neviem", True) == 2 and "neznámy modul 'neviem'" in k.hlasenia[-1]
    s.zapis(f"{k06.PROFIL}/roly.json", "{")
    assert k09.KROK.prepni(k, "tv", True) == 1 and "roly.json" in k.hlasenia[-1]
    assert s.citaj(f"{k06.PROFIL}/domacnost.json") == pred
    assert not s._c(k06.SKUSKA).exists() and not s._c(k06.ZALOHY).exists()


def test_bez_zalohy_sa_profil_nezmeni(k):
    k.stroje["mozog"].cas = ""
    with pytest.raises(ChybaPrikazu, match="záloha profilu nevznikla"):
        k09.KROK.prepni(k, "tv", True)
    assert moduly(k)["tv"] is False


def test_cakajuci_navrh_a_chybajuci_profil(k):
    s = k.stroje["mozog"]
    s.zapis(f"{k06.NAVRH}/domacnost.json", "{}")
    assert k09.KROK.prepni(k, "tv", True) == 1 and "prijmi-profil" in k.hlasenia[-1] and moduly(k)["tv"] is False
    s._c(f"{k06.NAVRH}/domacnost.json").unlink()
    s._c(f"{k06.PROFIL}/domacnost.json").unlink()
    assert k09.KROK.prepni(k, "tv", True) == 1 and "06-domacnost" in k.hlasenia[-1]


def test_prikaz_domov_modul(k, monkeypatch, capsys, zamok_kroku):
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
    assert domov.main(["modul", "zapni", "kanal"]) == 1 and zastavene == []
    assert domov.main(["modul", "vypni", "kanal"]) == 0 and zastavene == [False]
    with pytest.raises(SystemExit) as e:
        domov.main(["modul", "prepni", "tv"])
    assert e.value.code == 2


def test_zapnuty_modul_bez_vlastneho_suhlasu_stale_caka(k, monkeypatch):
    from rd import aktualizacia, suhlasy
    from rd.kroky import k14_siet

    # Otázky skúšobného vydania nezávisia od toho, ktoré už vyšli v hlavnej verzii.
    otazky = ("ucenie", "pritomnost", "navsteva", "prosba", "odkazy", "filmy")
    (k09.REPO / "ZMENY.md").write_text("Súhlas: " + "; ".join(f"{m}: {suhlasy.PONUKA[m].udaje}" for m in otazky),
                                       encoding="utf-8")
    monkeypatch.setattr(suhlasy, "REPO", k09.REPO)
    monkeypatch.setattr(aktualizacia, "suhlas", lambda vec: False)
    monkeypatch.setattr(k14_siet.KROK, "caka_na_suhlas", lambda k, s: None)
    s = k.stroje["mozog"]
    cesta = f"{k06.PROFIL}/domacnost.json"
    profil = k06.nacitaj_profil(s)
    profil["moduly"].update(dict.fromkeys(suhlasy.VLASTNY_SUHLAS, True))
    profil["suhlasy"] = {"filmy": False}
    s.zapis(cesta, json.dumps(profil))
    otazky = suhlasy.cakaju(k)
    assert {"ucenie", "pritomnost", "navsteva", "prosba", "odkazy"} <= otazky.keys()
    assert "filmy" not in otazky
    for meno in suhlasy.VLASTNY_SUHLAS:
        assert k09.KROK.prepni(k, meno, True) == 1


@pytest.mark.parametrize("stav", ["vlastné", "cudzie", "odmietnuté"])
def test_navrat_odlozi_len_vlastny_balik_a_vety_a_vyzaduje_nacitanie(tmp_path, monkeypatch, stav):
    import asyncio
    import hashlib
    from contextlib import nullcontext
    from rd import odlozene

    cesty = {"balik": "packages/redimo_domov_hudba.yaml", "vety": "custom_sentences/sk/redimo_domov_hudba.yaml"}
    obsah = dict.fromkeys(cesty.values(), b"{}")
    odtlacok = lambda data: hashlib.sha256(data).hexdigest()
    odtlacky = {} if stav == "cudzie" else {c: odtlacok(o) for c, o in obsah.items()}
    volania = []

    async def prehlad(c):
        assert set(c) == set(obsah)
        return SimpleNamespace(obsah=obsah, udaje=lambda subor: odtlacky)

    async def nastav(ha, subory, menit):
        volania.append((subory, menit))
        return [{"ok": stav != "odmietnuté"}]

    monkeypatch.setattr(odlozene, "ULOZISKO", tmp_path / "odlozene")
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setitem(sys.modules, "kardea_ha_subory", SimpleNamespace(
        Miesto=lambda adresa: SimpleNamespace(prehlad=prehlad), ODTLACKY="odtlacky", _odtlacok=odtlacok, nastav=nastav))
    profil = SimpleNamespace(adresa=lambda stroj: "192.0.2.10")
    (tmp_path / "ha_token").write_text("")
    monkeypatch.setitem(sys.modules, "kardea_moduly", SimpleNamespace(
        kardea_domacnost=SimpleNamespace(nacitaj=lambda: profil), cesty=lambda meno: cesty,
        Ha=lambda *a: nullcontext(), ETC=tmp_path))
    with pytest.raises(ValueError) if stav != "vlastné" else nullcontext():
        asyncio.run(odlozene._ha({"hudba"}))
    if stav == "cudzie":
        assert not volania
    else:
        assert volania == [(dict.fromkeys(obsah), True)]
        for cesta, data in obsah.items():
            assert (odlozene.ULOZISKO / "ha" / cesta).read_bytes() == data


@pytest.mark.parametrize("chyba", ["", "09-moduly", "15-aplikacia"])
def test_pred_navratom_sa_zastavi_aj_aplikacia_a_zapamata_stav_casovaca(tmp_path, monkeypatch, chyba):
    from rd import aktualizacia as a
    from rd.kroky import k15_aplikacia as app
    from rd.stroj import Lokalny

    ciel = tmp_path / "2026.12.12"
    zdroj = ciel / "jadro/kardea/bin/kardea_domacnost.py"
    zdroj.parent.mkdir(parents=True)
    zdroj.write_text("ZNAME_MODULY = ()")
    (ciel / "rd").mkdir()
    (ciel / "rd/__init__.py").touch()
    (ciel / "rd/suhlasy.py").write_text("def otazky(): return {'kanal': True}")
    (ciel / "ZMENY.md").write_text("")
    monkeypatch.setattr(a, "KOREN", str(tmp_path))
    monkeypatch.setattr(a, "STAV_SUBOR", str(tmp_path / "stav.json"))
    timer = "redimo-domov-skusobna.timer"
    cesta = f"{a.JEDNOTKY}/{timer}"
    zasuvka = "redimo-domov-pozadie.socket"
    zaznam = {"verzia": ciel.name, "jednotky": {cesta: "obsah"}}
    volania = []

    def spusti(prikaz, **volby):
        volania.append(prikaz)
        if prikaz[0] == "python3":
            return Lokalny().spusti(prikaz)
        if prikaz[0] == "test":
            ma = (app.PROGRAM, k09.PROGRAM, f"{a.JEDNOTKY}/{zasuvka}")
            return Vystup(int(prikaz[2] not in ma), "", "")
        if prikaz[0] == "prlimit":
            assert ["systemctl", "stop", app.SLUZBA] in volania
            assert ["systemctl", "disable", "--now", zasuvka] in volania
            assert "'jednotky': ['" + zasuvka + "']" in volby["vstup"]
        if prikaz[1] == "disable" and timer in prikaz:
            assert a.nacitaj_stav()["rozrobene"]["odlozene_jednotky"][timer]["prava"] == 0o640
        return Vystup(0, {"is-active": "active", "is-enabled": "enabled", "-c": "640"}.get(prikaz[1], ""), "")

    stroj = SimpleNamespace(spusti=spusti)
    aktualizacia = a.Aktualizacia(K.Kontext({"hostitel": stroj, "mozog": stroj}, {}, None, lambda veta: None))
    plan = [{"id": i, "musi": False} for i in (app.KROK.id, k09.KROK.id) if i != chyba]
    if chyba:
        with pytest.raises(a.ChybaAktualizacie, match=chyba):
            aktualizacia._odloz_programy(zaznam, plan, None)
        assert not any(p[0] == "prlimit" for p in volania)
        return
    assert aktualizacia._odloz_programy(zaznam, plan, None) == {}
    assert all(krok["musi"] for krok in plan)
    aktualizacia._obnov_jednotky(zaznam["odlozene_jednotky"])
    assert volania[-3:] == [["chmod", "640", cesta], ["systemctl", "enable", timer], ["systemctl", "start", timer]]
