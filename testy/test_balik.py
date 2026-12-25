"""Balík z doplnku domácnosti: kontrola, archív, ponuka cez kanál a nahratie. Bez siete, domácnosť je vymyslená.

Hodnoty, ktoré kontrola údajov nesmie v repozitári nájsť, sa skladajú za behu.
"""
import gzip
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tarfile
from pathlib import Path

import pytest

from rd import balik as rd_balik
from rd import kroky as K
from rd.stroj import Stroj, Vystup

from test_kanal import Redimo, Svet

import kardea_balik as kb
import kardea_domacnost
import kardea_kanal as kka

REPO = Path(__file__).resolve().parents[1]
PROFIL = kardea_domacnost.nacitaj(REPO / "domacnost-vzor")
POPIS = {"nazov": "Akvárium", "popis": "Svetlo a krmenie rýb.", "verzia": "1.0.0", "modul": "doplnok_akvarium",
         "pre_verziu": "2027.1.0", "licencia": "AGPL-3.0"}
MODUL = {"id": "doplnok_akvarium", "nazov": "Akvárium", "popis": "Svetlo.", "zavisi": [], "roly": [], "nastavenia": [],
         "pre_ai": [], "zvuky": [{"subor": "akvarium.wav", "program": "zvuk.py"}]}
PLATNE = "# Podmienky\n\nVerzia: 1.0\nStav: platí\n\nPonúkam vlastné dielo.\n".encode()
HODINA, DEN = 3600, 86400


@pytest.fixture
def doplnok(tmp_path):
    """Správny doplnok typu modul. Jeho kód by po spustení nechal stopu."""
    c = tmp_path / "doplnky" / "akvarium"
    stopa = f"open({str(tmp_path / 'stopa')!r}, 'w')\n"
    for meno, text in {
            "doplnok.json": json.dumps(POPIS), "modul.json": json.dumps(MODUL), "NAVOD.md": "# Akvárium\nZapne svetlo.\n",
            "balicek.yaml.tpl": "input_boolean: {redimo_domov_doplnok_akvarium: {name: Vzor}}\n",
            "zvuk.py": stopa, "conftest.py": stopa, "testy/test_akvarium.py": stopa,
            ".git/config": "tajne", "__pycache__/x.pyc": "x"}.items():
        (c / meno).parent.mkdir(parents=True, exist_ok=True)
        (c / meno).write_text(text, encoding="utf-8")
    yield c
    assert not (tmp_path / "stopa").exists()                       # z doplnku sa nikdy nič nespustilo


def priprav(c):
    return kb.priprav(c.name, PROFIL, c.parent)


def chyba(c) -> str:
    with pytest.raises(kb.ChybaBaliku) as e:
        priprav(c)
    return "\n".join(e.value.vety)


# --- archív -------------------------------------------------------------------------------------

def test_archiv_ma_len_subory_doplnku_a_rovnaky_vstup_da_rovnaky_odtlacok(doplnok, tmp_path):
    prvy = priprav(doplnok)
    with tarfile.open(fileobj=io.BytesIO(prvy.archiv), mode="r:gz") as tar:
        polozky = tar.getmembers()
    assert [p.name for p in polozky] == [f"akvarium/{s}" for s in (
        "NAVOD.md", "balicek.yaml.tpl", "conftest.py", "doplnok.json", "modul.json", "testy/test_akvarium.py", "zvuk.py")]
    assert {(p.mtime, p.uid, p.gid, p.uname, p.gname, p.mode, p.isreg()) for p in polozky} == {(0, 0, 0, "", "", 0o644, True)}
    kopia = tmp_path / "inde" / "akvarium"                         # iné poradie vzniku, čas aj práva
    kopia.mkdir(parents=True)
    for cesta, data in sorted(prvy.subory.items(), reverse=True):
        (kopia / cesta).parent.mkdir(exist_ok=True)
        (kopia / cesta).write_bytes(data)
        os.utime(kopia / cesta, (1, 1))
        (kopia / cesta).chmod(0o755)
    assert priprav(kopia).archiv == prvy.archiv and prvy.odtlacok == hashlib.sha256(prvy.archiv).hexdigest()
    (kopia / "NAVOD.md").write_text("Iné.", encoding="utf-8")
    assert priprav(kopia).odtlacok != prvy.odtlacok


@pytest.mark.parametrize("odkaz", ["subor", "priecinok", "pevny", "rura", "doplnok"])
def test_odkaz_ani_zvlastny_subor_neprejde(doplnok, tmp_path, odkaz):
    cudzi = tmp_path / "cudzie"
    cudzi.mkdir()
    (cudzi / "x").write_text("cudzie", encoding="utf-8")
    if odkaz == "rura":
        os.mkfifo(doplnok / "vec")
    elif odkaz == "pevny":
        os.link(cudzi / "x", doplnok / "vec")
    elif odkaz == "doplnok":
        doplnok.rename(cudzi / "akvarium")
        doplnok.symlink_to(cudzi / "akvarium")
    else:
        (doplnok / "vec").symlink_to(cudzi / "x" if odkaz == "subor" else cudzi)
    assert ("nie je v priečinku" if odkaz == "doplnok" else "vec je odkaz alebo zvláštny súbor") in chyba(doplnok)


def test_limity_poctu_velkosti_a_mien(doplnok, monkeypatch):
    for i in range(200 - 7):
        (doplnok / f"p{i}.md").write_text("x", encoding="utf-8")
    assert len(priprav(doplnok).subory) == 200
    (doplnok / "navyse.md").write_text("x", encoding="utf-8")
    assert "viac než 200 súborov" in chyba(doplnok)
    (doplnok / "navyse.md").rename(doplnok / "P1.md")
    (doplnok / "p2.md").unlink()
    assert "len veľkosťou písmen" in chyba(doplnok)
    (doplnok / "P1.md").rename(doplnok / "má medzeru.md")
    assert "má zlé meno" in chyba(doplnok)
    (doplnok / "má medzeru.md").unlink()
    monkeypatch.setattr(kb, "NAJVIAC_ARCHIV", 100)
    assert "viac než 2 MiB" in chyba(doplnok)
    monkeypatch.setattr(kb, "NAJVIAC_ROZBALENE", 100)
    assert "viac než 16 MiB" in chyba(doplnok)


# --- stavba -------------------------------------------------------------------------------------

@pytest.mark.parametrize("subor, obsah, co", [
    ("doplnok.json", None, "Chýba súbor doplnok.json"),
    ("doplnok.json", "{", "nie je platný JSON"),
    ("doplnok.json", {**POPIS, "autor": "x"}, "má mať presne polia"),
    ("doplnok.json", {**POPIS, "zaklad": "a" * 64}, "je úprava modulu jadra"),
    ("doplnok.json", {**POPIS, "nazov": "a\u202eb"}, "má mať presne polia"),
    ("doplnok.json", {**POPIS, "verzia": "1.0"}, "verzia má tvar 1.0.0"),
    ("doplnok.json", {**POPIS, "pre_verziu": "1.0.0"}, "pre_verziu je vydanie"),
    ("doplnok.json", {**POPIS, "licencia": "MIT"}, "licencia je AGPL-3.0"),
    ("doplnok.json", {**POPIS, "modul": "doplnok_iny"}, "modul je doplnok_akvarium"),
    ("NAVOD.md", " \n", "Chýba NAVOD.md"),
    ("testy/test_akvarium.py", None, "Chýbajú testy"),
    ("modul.json", None, "chýba mu modul.json"),
    ("modul.json", {**MODUL, "id": "akvarium"}, "nesedí s priečinkom"),
    ("modul.json", {**MODUL, "roly": [[]]}, "má byť objekt"),
    ("balicek.yaml.tpl", None, "Chýba súbor balicek.yaml.tpl"),
    ("vety.yaml.tpl", "language: sk\n", "potrebuje vzorky.json"),
])
def test_chybna_stavba_povie_co_treba(doplnok, subor, obsah, co):
    if obsah is None:
        (doplnok / subor).unlink()
    else:
        (doplnok / subor).write_text(obsah if isinstance(obsah, str) else json.dumps(obsah), encoding="utf-8")
    text = chyba(doplnok)
    assert co in text and "Stiahnite vydanie" not in text


def test_doplnok_bez_modulu_a_meno_modulu_jadra(doplnok):
    (doplnok / "modul.json").unlink()
    (doplnok / "doplnok.json").write_text(json.dumps({**POPIS, "modul": "svetla"}), encoding="utf-8")
    assert priprav(doplnok).popis["modul"] == "svetla"
    (doplnok / "modul.json").write_text(json.dumps(MODUL), encoding="utf-8")
    assert "Meno svetla má modul jadra" in chyba(doplnok.rename(doplnok.with_name("svetla")))
    with pytest.raises(kb.ChybaBaliku, match="2 až 24 znakov"):
        kb.priprav("../akvarium", PROFIL, doplnok.parent)


# --- osobné údaje, tajomstvá a rizikové príkazy ---------------------------------------------------

OSOBA = PROFIL.osoby[0].meno
UDAJE = {
    "telefon": ("NAVOD.md", "Volajte +421" + "900" + "123" + "456", "telefónne číslo"),
    "tajomstvo": ("zvuk.py", "x = '" + "sk-" + "a1B2" * 6 + "'", "tajomstvo"),
    "adresa": ("balicek.yaml.tpl", "# 192." + "168.7.8", "sieťová adresa"),
    "meno": ("NAVOD.md", f"Pre {OSOBA}.", "meno alebo zariadenie"),
    "meno_v_kode": ("zvuk.py", f"lampa_{kka._bez_diakritiky(OSOBA)}_dole = 1", "meno alebo zariadenie"),
    "entita": ("balicek.yaml.tpl", "# " + next(e for r in PROFIL.roly for e in PROFIL.roly_zoznam(r)), "meno alebo zariadenie"),
    "domacnost": ("NAVOD.md", f"Vzniklo v {PROFIL.id}.", "meno alebo zariadenie"),
    "pocitac": ("NAVOD.md", "Otvorte nas" + ".local v prehliadači.", "meno počítača"),
}


@pytest.mark.parametrize("druh", UDAJE)
def test_osobny_udaj_alebo_tajomstvo_balik_zastavi_a_hodnotu_nepovie(doplnok, druh):
    subor, hodnota, co = UDAJE[druh]
    with open(doplnok / subor, "a", encoding="utf-8") as f:
        f.write("\n" + hodnota + "\n")
    text = chyba(doplnok)
    riadok = (doplnok / subor).read_text(encoding="utf-8").splitlines().index(hodnota) + 1
    assert f"  {subor}, riadok {riadok}: {co}" in text
    assert hodnota not in text and OSOBA not in text and not any(c in text for c in hodnota.split() if len(c) > 7)


def test_udaj_v_nazve_suboru_sa_nevypise_a_netextovy_subor_neprejde(doplnok):
    meno = kka._bez_diakritiky(OSOBA)
    (doplnok / f"izba_{meno}.md").write_text("x", encoding="utf-8")
    (doplnok / "obrazok.bin").write_bytes(b"\x00\x01")
    text = chyba(doplnok)
    assert "súbor s údajom v názve" in text and meno not in text and "obrazok.bin: súbor, ktorý nie je text" in text


def test_rizikove_prikazy_balik_nezastavia_a_clovek_ich_uvidi(doplnok):
    (doplnok / "zvuk.py").write_text("import subprocess\n\x1b[31m exec(x)\nself.home = 1\n", encoding="utf-8")
    (doplnok / "balicek.yaml.tpl").write_text(
        "a: light.turn_on\nb: lock.unlock\nc: light.neznama_lampa\nd: light.redimo_domov_doplnok_akvarium\n", encoding="utf-8")
    b = priprav(doplnok)
    # Súbory z prípravku nesú cestu dočasného priečinka. V /run alebo /var je tiež rizikom, tu však nejde o ňu.
    rizika = [r for r in b.rizika if r[0] not in ("conftest.py", "testy/test_akvarium.py")]
    assert rizika == [("balicek.yaml.tpl", 2, "volá citlivé zariadenie", "b: lock.unlock"),
                      ("balicek.yaml.tpl", 3, "pozná konkrétne zariadenie", "c: light.neznama_lampa"),
                      ("zvuk.py", 1, "spúšťa programy", "import subprocess"),
                      ("zvuk.py", 2, "spúšťa poskladaný kód", "[31m exec(x)"),
                      ("zvuk.py", 2, "má neviditeľné znaky", "[31m exec(x)")]
    assert "  zvuk.py, riadok 1, spúšťa programy: import subprocess" in kb._vety(b, Path("x"))


# --- príkaz a podmienky --------------------------------------------------------------------------

@pytest.fixture
def prikaz(doplnok, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(kb.kardea_moduly, "DOPLNKY", doplnok.parent)
    monkeypatch.setattr(kb, "BALIKY", tmp_path / "baliky")
    monkeypatch.setenv(kardea_domacnost.PREMENNA_CESTA, str(REPO / "domacnost-vzor"))
    svet = Svet(tmp_path)
    svet.redimo = svet.kanal.spoj = RedimoBaliky()

    def beh(*argumenty, podmienky=None):
        if podmienky is not None:
            monkeypatch.setattr(kb, "_podmienky", lambda: podmienky)
        kod = kb.main(["akvarium", *argumenty], zostav=lambda profil: svet.kanal)
        return kod, json.loads(capsys.readouterr().out)
    beh.svet = svet
    return beh


class RedimoBaliky(Redimo):
    """Druhá strana, ktorá prijíma aj balíky: PUT /packages/{odtlačok} podľa protokolu."""

    def __init__(self):
        super().__init__()
        self.nahrate, self.pokusy, self.na_balik = {}, 0, []

    def volaj(self, metoda, cesta, data=None):
        if not cesta.startswith("/packages/"):
            return super().volaj(metoda, cesta, data)
        assert metoda == "PUT"
        self.pokusy += 1
        o = self.na_balik.pop(0) if self.na_balik else None
        if isinstance(o, Exception):
            raise o
        if o is not None:
            return o
        odtlacok = cesta.split("/")[2]
        ponuknute = {p["body"]["params"].get("odtlacok"): p["body"]["params"]["velkost"] for p in self.prijate.values()
                     if p["body"]["action"] == "balik.ponuka"}
        assert ponuknute[odtlacok] == len(data) and hashlib.sha256(data).hexdigest() == odtlacok
        kod = 200 if odtlacok in self.nahrate else 201
        self.nahrate[odtlacok] = data
        return kod, b'{"status": "quarantined"}'


def test_prikaz_ulozi_archiv_len_pre_spravcu(prikaz, tmp_path):
    kod, v = prikaz()
    archiv = tmp_path / "baliky" / "akvarium.tar.gz"
    assert kod == 0 and hashlib.sha256(archiv.read_bytes()).hexdigest() == v["odtlacok"] and "ponuka" not in v
    assert archiv.stat().st_mode & 0o777 == 0o600 and archiv.parent.stat().st_mode & 0o777 == 0o700
    assert [p.name for p in archiv.parent.iterdir()] == ["akvarium.tar.gz"]


def test_bez_profilu_sa_nebali(prikaz, monkeypatch, tmp_path):
    monkeypatch.setenv(kardea_domacnost.PREMENNA_CESTA, str(tmp_path / "nic"))
    kod, v = prikaz()
    assert kod == 1 and "Profil domácnosti chýba" in v["vety"][0] and not (tmp_path / "baliky").exists()


def test_kym_su_podmienky_navrh_nic_sa_neponukne(prikaz, tmp_path):
    kod, v = prikaz("--ponuknut")                                  # skutočný docs/PRISPIEVANIE.md
    assert kod == 1 and "zatiaľ len návrh" in v["vety"][-1] and v["odtlacok"]
    assert not (tmp_path / "ponuky").exists() and prikaz.svet.db.riadky("SELECT * FROM kanal_odchadzajuce") == []
    assert prikaz("--ponuknut", podmienky=b"Verzia: 1.0\nStav: plati\n")[0] == 1       # čo nie je presne „platí“, neplatí
    kod, v = prikaz("--ponuknut", podmienky=b"Stav: x\n")
    assert kod == 1 and "nemajú verziu alebo stav" in v["vety"][-1]


def test_s_vypnutym_kanalom_ponuka_nevznikne(prikaz):
    vypnuty = PROFIL.__class__(**{**PROFIL.__dict__, "moduly": {**PROFIL.moduly, "kanal": False}})
    with pytest.raises(kb.ChybaBaliku, match="modul zapni kanal"):
        kb._zostav_kanal(vypnuty)


# --- ponuka a schválenie --------------------------------------------------------------------------

def ponuka(prikaz, *argumenty):
    kod, v = prikaz("--ponuknut", *argumenty, podmienky=PLATNE)
    assert kod == 0, v["vety"]
    return v["ponuka"], v


def schval(svet, id):
    svet.kanal.schval(id, svet.sprava(id)["telo_sha256"], "clovek")


def riadok(svet):
    return svet.db.jeden("SELECT * FROM kanal_baliky")


def test_clovek_pred_schvalenim_vidi_presne_co_odide(prikaz, monkeypatch, capsys):
    svet = prikaz.svet
    id, v = ponuka(prikaz, "--podakovat", "ano")
    params = json.loads(svet.sprava(id)["telo"])["params"]
    assert params == {"nazov": "Akvárium", "modul": "doplnok-akvarium", "verzia": "1.0.0", "pre_verziu": "2027.1.0",
                      "odtlacok": v["odtlacok"], "velkost": v["velkost"], "suhlas": "1.0", "uviest_meno": True}
    assert svet.sprava(id)["stav"] == "navrh" and f"kanal schval {id}" in v["vety"][-1]
    monkeypatch.setattr(kka, "_zostav_kanal", lambda zaloz_prud=True: svet.kanal)
    assert kka.main(["ukaz", id]) == 0
    text = capsys.readouterr().out
    for co in ("akvarium/zvuk.py", "7 súborov", f"{v['velkost']} bajtov", v["odtlacok"], "Licencia: AGPL-3.0",
               "poďakovaní: áno", "verzia 1.0", "Ponúkam vlastné dielo."):
        assert co in text
    archiv = svet.kanal.ponuky / f"{v['odtlacok']}.tar.gz"
    archiv.write_bytes(archiv.read_bytes() + b"x")
    monkeypatch.setattr(kka, "_potvrdi_clovek", lambda otazka: pytest.fail("bez prehľadu sa nesmie pýtať"))
    assert kka.main(["schval", id]) == 1 and "chýbajú, prípadne sa zmenili" in capsys.readouterr().err


def test_opakovana_ponuka_nic_nezdvoji_a_zmena_nahradi_len_neschvaleny_navrh(prikaz, doplnok):
    svet = prikaz.svet
    prvy, _ = ponuka(prikaz)
    assert ponuka(prikaz)[0] == prvy
    druhy, _ = ponuka(prikaz, "--podakovat", "ano")
    assert druhy != prvy and (svet.sprava(prvy)["stav"], svet.sprava(prvy)["chyba"]) == ("odmietnuta", "nahradena")
    schval(svet, druhy)
    id, v = ponuka(prikaz)                                         # schválenú už nová voľba nezmení
    assert id == druhy and "už schválený" in v["vety"][-1]
    (doplnok / "NAVOD.md").write_text("Nové znenie.", encoding="utf-8")
    treti, _ = ponuka(prikaz)
    assert treti != druhy and svet.sprava(druhy)["stav"] == "schvalena"
    assert len(svet.db.riadky("SELECT * FROM kanal_baliky")) == 2


def test_osobny_udaj_v_ponuke_nezmeni_ani_starsi_navrh(prikaz, monkeypatch):
    svet = prikaz.svet
    prvy, v = ponuka(prikaz)
    zly = {**json.loads(svet.sprava(prvy)["telo"])["params"], "nazov": f"Pre {OSOBA}", "odtlacok": "a" * 64}
    with pytest.raises(kka.ChybaKanala):
        svet.kanal.ponukni_balik("akvarium", zly, "b" * 64)
    assert svet.sprava(prvy)["stav"] == "navrh" and riadok(svet)["odtlacok"] == v["odtlacok"]


# --- nahratie --------------------------------------------------------------------------------------

@pytest.fixture
def odoslana(prikaz):
    """Schválená ponuka tesne pred prvým cyklom služby."""
    id, v = ponuka(prikaz)
    prikaz.svet.id, prikaz.svet.odtlacok = id, v["odtlacok"]
    prikaz.svet.kanal.cyklus()
    assert prikaz.svet.redimo.pokusy == 0 and riadok(prikaz.svet)["stav"] == "caka"       # bez schválenia nič neodíde
    schval(prikaz.svet, id)
    return prikaz.svet


def cyklus(svet, sekundy=0):
    svet.posun(sekundy)
    return svet.kanal.cyklus().get("balik")


def hlasenia(svet):
    return [r["text"] for r in svet.db.riadky("SELECT text FROM hlasenia ORDER BY id")]


def test_archiv_sa_nahra_raz_aj_po_restarte(odoslana):
    svet = odoslana
    assert cyklus(svet) == {"balik": "akvarium", "stav": "nahrany"}
    assert list(svet.redimo.nahrate) == [svet.odtlacok] and riadok(svet)["stav"] == "nahrany"
    svet.restart()
    svet.kanal.spoj = svet.redimo
    assert cyklus(svet, 60) is None and svet.redimo.pokusy == 1 and hlasenia(svet) == []


def test_vypadok_pocas_nahravania_sa_zopakuje_bez_novej_ponuky(odoslana, prikaz):
    svet = odoslana
    svet.redimo.na_balik = [kka.ChybaKanala("nedostupne", "TimeoutError"), (503, b""), (507, b"{}"), None]
    assert cyklus(svet)["chyba"] == "nedostupne" and riadok(svet)["kod"] == "nedostupne"
    assert cyklus(svet, 5) is None and svet.redimo.pokusy == 1                             # drží odstup
    assert cyklus(svet, 60)["chyba"] == "http_503"
    assert cyklus(svet, 300)["chyba"] == "http_507"
    assert ponuka(prikaz)[0] == svet.id                                                    # čaká sa na tú istú
    assert cyklus(svet, 900)["stav"] == "nahrany" and riadok(svet)["kod"] is None
    assert len([o for o in svet.redimo.obalky if o["body"]["action"] == "balik.ponuka"]) == 1


def test_404_sa_skusa_len_den_a_potom_sa_da_ponuknut_znova(odoslana, prikaz):
    svet = odoslana
    svet.redimo.na_balik = [(404, b'{"error": "not_found"}')] * 3
    assert cyklus(svet)["chyba"] == "http_404" and cyklus(svet, HODINA)["chyba"] == "http_404"
    assert hlasenia(svet) == []                                                            # nie je to chyba prístupu
    assert cyklus(svet, DEN)["stav"] == "zmeskany" and svet.redimo.pokusy == 2
    assert riadok(svet)["kod"] == "http_404" and hlasenia(svet) == [kka.T_BALIK_ZMESKANY]
    assert cyklus(svet, HODINA) is None
    svet.redimo.na_balik = []
    nova, _ = ponuka(prikaz)
    assert nova != svet.id and riadok(svet)["stav"] == "caka"
    schval(svet, nova)
    assert cyklus(svet, HODINA)["stav"] == "nahrany"


@pytest.mark.parametrize("kod, telo, zapisane", [
    (411, {}, "http_411"), (413, {}, "http_413"), (422, {"error": "package_invalid"}, "package_invalid")])
def test_odmietnuty_balik_sa_uz_neposiela(odoslana, prikaz, kod, telo, zapisane):
    svet = odoslana
    svet.redimo.na_balik = [(kod, json.dumps(telo).encode())]
    assert cyklus(svet)["stav"] == "odmietnuty" and riadok(svet)["kod"] == zapisane
    assert hlasenia(svet) == [kka.T_BALIK_ODMIETNUTY] and cyklus(svet, HODINA) is None and svet.redimo.pokusy == 1
    navrat, v = prikaz("--ponuknut", podmienky=PLATNE)
    assert navrat == 1 and "zvýšte jeho verziu" in v["vety"][-1]


def test_429_caka_presne_ako_dlho_redimo_ziada(odoslana):
    svet = odoslana
    svet.redimo.na_balik = [(429, b'{"error": "rate_limited", "retry_after": 7200}')]
    assert cyklus(svet)["chyba"] == "http_429"
    assert cyklus(svet, 7100) is None and svet.redimo.pokusy == 1 and cyklus(svet, 200)["stav"] == "nahrany"


def test_odmietnuty_pristup_povie_raz_a_po_zmeskani_nezostane_visiet(odoslana):
    svet = odoslana
    svet.redimo.na_balik = [(403, b"{}")] * 2
    assert cyklus(svet)["chyba"] == "http_403" and cyklus(svet, HODINA)["chyba"] == "http_403"
    assert hlasenia(svet) == [kka.T_PRISTUP] and cyklus(svet, DEN)["stav"] == "zmeskany"
    assert svet.db.riadky("SELECT * FROM kanal_upozornenia") == []


def test_chybajuci_alebo_zmeneny_archiv_neodide(odoslana, prikaz):
    svet = odoslana
    (svet.kanal.ponuky / f"{svet.odtlacok}.tar.gz").write_bytes(gzip.compress(b"ine"))
    assert cyklus(svet)["chyba"] == "archiv" and cyklus(svet, HODINA)["chyba"] == "archiv"
    assert svet.redimo.pokusy == 0 and hlasenia(svet) == [kka.T_BALIK_ARCHIV]
    assert ponuka(prikaz)[0] == svet.id and cyklus(svet, HODINA)["stav"] == "nahrany"      # tá istá ponuka archív vráti


def test_po_obnove_redima_sa_archiv_nahra_znova_a_vypinac_zastavi_aj_balik(odoslana):
    svet = odoslana
    (svet.tmp / "kanal_STOP").touch()
    assert "balik" not in svet.kanal.cyklus() and svet.redimo.pokusy == 0
    (svet.tmp / "kanal_STOP").unlink()
    assert cyklus(svet)["stav"] == "nahrany"
    svet.redimo.obnov(1)
    svet.redimo.nahrate.clear()
    svet.posun(2 * DEN)
    svet.navrh()
    for _ in range(4):
        cyklus(svet, HODINA)
    assert list(svet.redimo.nahrate) == [svet.odtlacok] and svet.redimo.pokusy == 2


def test_nahratie_ma_spravnu_hlavicku_a_stav_vidno_vo_vypise(odoslana, monkeypatch, capsys):
    hlavicky = {}
    spoj = kka.Spojenie(type("P", (), {"token": lambda self: "x"})())
    monkeypatch.setattr(spoj, "posli", lambda m, u, d, h: hlavicky.setdefault(u.rpartition("/v1")[2], h) and (200, b""))
    spoj.volaj("PUT", "/packages/" + "a" * 64, b"x")
    spoj.volaj("GET", "/peers")
    assert [h["Content-Type"] for h in hlavicky.values()] == ["application/gzip", "application/json"]
    cyklus(odoslana)
    monkeypatch.setattr(kka, "_zostav_kanal", lambda zaloz_prud=True: odoslana.kanal)
    assert kka.main(["stav"]) == 0 and "balik akvarium: nahrany\n" in capsys.readouterr().out


# --- bin/domov balik ------------------------------------------------------------------------------

class Mozog(Stroj):
    def __init__(self, text, kod=0):
        self.meno, self.vysledok, self.volania, self.subory = "mozog", Vystup(kod, text, ""), [], {}

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(prikaz)
        return self.vysledok if prikaz[0] == "python3" else Vystup(0, "", "")

    def citaj(self, cesta):
        return self.subory[cesta] if cesta in self.subory else (_ for _ in ()).throw(OSError(cesta))

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.subory[cesta] = obsah


@pytest.fixture
def domov(monkeypatch):
    nacitanie = importlib.machinery.SourceFileLoader("domov_balik", str(REPO / "bin" / "domov"))
    modul = importlib.util.module_from_spec(importlib.util.spec_from_loader("domov_balik", nacitanie))
    nacitanie.exec_module(modul)

    def beh(mozog, *argumenty):
        monkeypatch.setattr(modul, "vytvor_kontext", lambda: K.Kontext({"mozog": mozog} if mozog else {}, {}, None, print))
        return modul.main(["balik", *argumenty])
    return beh


def test_prikaz_domov_prenesie_programy_a_povie_vysledok(domov, capsys):
    s = Mozog('{"vety": ["Hotovo."], "ponuka": "x"}')
    assert domov(s, "akvarium", "--ponuknut", "--podakovat", "ano") == 0 and capsys.readouterr().out == "Hotovo.\n"
    assert s.volania[-1] == ["python3", "-I", rd_balik.PROGRAM, "akvarium", "--ponuknut", "--podakovat", "ano"]
    assert set(s.subory) == {f"{rd_balik.KAM}/{n}" for n in rd_balik.subory_programu()}
    assert domov(s, "akvarium", "--json") == 0 and s.volania[-1][-1] == "akvarium"
    assert json.loads(capsys.readouterr().out) == {"id": "akvarium", "balik": 0, "vety": ["Hotovo."], "ponuka": "x"}


def test_prikaz_domov_povie_chybu(domov, capsys):
    assert domov(Mozog("", 1), "akvarium") == 1 and "Spustite krok 09-moduly" in capsys.readouterr().out
    assert domov(Mozog('{"vety": ["Zle."]}', 1), "akvarium") == 1 and domov(None, "akvarium") == 1
    assert domov(Mozog(""), "akvarium", "--podakovat", "ano") == 2


def test_prenesene_programy_stacia_samy(tmp_path):
    """Program beží zo svojho priečinka, preto v ňom nesmie chýbať žiadny modul, ktorý číta."""
    import subprocess
    kam = tmp_path / "opt" / "balik"
    kam.mkdir(parents=True)
    for nazov, zdroj in rd_balik.subory_programu().items():
        (kam / nazov).write_bytes(zdroj.read_bytes())
    out = subprocess.run([sys.executable, "-I", str(kam / "kardea_balik.py"), "akvarium"], capture_output=True, text=True,
                         env={kardea_domacnost.PREMENNA_CESTA: str(REPO / "domacnost-vzor")}, timeout=60)
    assert out.returncode == 1 and "Doplnok akvarium nie je v priečinku" in json.loads(out.stdout)["vety"][0], out.stderr
    over = "import sys; sys.path.insert(0, sys.argv[1]); import kardea_balik as b, kardea_trezor_domov; b._kontrola(); b._podmienky()"
    assert subprocess.run([sys.executable, "-I", "-c", over, str(kam)], capture_output=True, timeout=60).returncode == 0
