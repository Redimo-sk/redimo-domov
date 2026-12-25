"""Testy pre jadro/kardea/bin/kardea_domacnost.py.

Hodnoty v testoch sa skladajú za behu, aby ich nechytila kontrola údajov.
Bez siete, bez práv správcu, bez závislosti od dátumu.
"""

import dataclasses
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

RA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RA / "jadro" / "kardea" / "bin"))

import kardea_domacnost as kd

VZOR = RA / "domacnost-vzor"
SKRIPT = RA / "jadro" / "kardea" / "bin" / "kardea_domacnost.py"


def ip(n):
    return "192.0." + str(2) + "." + str(n)


def zaklad_domacnost():
    return {
        "verzia": 1,
        "id": "test-domacnost",
        "nazov": "Testovacia domácnosť",
        "jazyk": "sk",
        "casove_pasmo": "Europe/Bratislava",
        "asistentka": {"meno": "Kardea", "budiace_slovo": "hej kardea",
                       "oslovovanie": "tykanie"},
        "osoby": [
            {"id": " Jana ".strip().lower(), "meno": "Jana", "oslovenie": "Jana",
             "rola": "vlastnik", "pritomnost": None},
            {"id": "peter", "meno": "Peter", "oslovenie": "Peter",
             "rola": "dospely",
             "pritomnost": "device_tracker.vzor_" + "telefon_peter"},
        ],
        "moduly": {"hlas": True, "svetla": False},
    }


def zaklad_stroje():
    return {
        "ha": {"adresa": ip(10), "port": 8123},
        "mozog": {"adresa": ip(20), "port": 8080},
        "agenti": {"adresa": "vzor-" + "agenti", "port": 8000},
    }


def zaklad_miestnosti():
    return [
        {"id": "obyvacka", "nazov": "Obývačka", "kde": "v obývačke",
         "kam": "do obývačky", "oblast_ha": "vzor_" + "obyvacka",
         "satelit": "assist_satellite.vzor_obyvacka",
         "reproduktor": "media_player.vzor_reproduktor",
         "hlasenia": True},
        {"id": "spalna", "nazov": "Spálňa", "kde": "v spálni",
         "kam": "do spálne", "oblast_ha": "vzor_spalna",
         "satelit": None, "reproduktor": None, "hlasenia": False},
    ]


def zaklad_roly():
    return {
        "termostat.hlavny": "climate.vzor_termostat",
        "dvere.vchod": ["binary_sensor.vzor_dvere_a",
                         "binary_sensor.vzor_dvere_b"],
    }


_NEPIS = object()


def uloz(tmp_path, domacnost=_NEPIS, stroje=_NEPIS, miestnosti=_NEPIS, roly=_NEPIS):
    data = {
        "domacnost.json": zaklad_domacnost() if domacnost is _NEPIS else domacnost,
        "stroje.json": zaklad_stroje() if stroje is _NEPIS else stroje,
        "miestnosti.json": zaklad_miestnosti() if miestnosti is _NEPIS else miestnosti,
        "roly.json": zaklad_roly() if roly is _NEPIS else roly,
    }
    for meno, obsah in data.items():
        if obsah is None:
            continue
        (tmp_path / meno).write_text(json.dumps(obsah, ensure_ascii=False),
                                     encoding="utf-8")
    return tmp_path


@pytest.fixture
def profil(tmp_path):
    return kd.nacitaj(uloz(tmp_path))


# --- Načítanie a rozhranie -------------------------------------------------

def test_vzor_sa_nacita_cez_cestu():
    d = kd.nacitaj(VZOR)
    assert d.id == "vzorova-" + "domacnost"
    assert d.nazov == "Vzorová domácnosť"
    assert len(d.osoby) == 3
    assert len(d.miestnosti) == 5


def test_premenna_prostredia_prepise_cestu(tmp_path, monkeypatch):
    uloz(tmp_path)
    monkeypatch.setenv("KARDEA_DOMACNOST", str(tmp_path))
    d = kd.nacitaj()
    assert d.id == "test-domacnost"


def test_api_domacnosti(profil):
    assert profil.osoba("jana").meno == "Jana"
    assert profil.osoba("neexistuje") is None
    assert [o.id for o in profil.vlastnici()] == ["jana"]
    assert len(profil.miestnosti) == 2
    assert profil.miestnost("spalna").hlasenia is False
    assert profil.miestnost("xyz") is None
    assert profil.miestnost_podla_oblasti("vzor_obyvacka").id == "obyvacka"
    assert profil.miestnost_podla_oblasti("vzor_ziadna") is None
    assert profil.rola("termostat.hlavny") == "climate.vzor_termostat"
    assert profil.rola("dvere.vchod") == "binary_sensor.vzor_dvere_a"
    assert profil.rola("chybajuca", predvolene="x") == "x"
    assert profil.roly_zoznam("dvere.vchod") == (
        "binary_sensor.vzor_dvere_a", "binary_sensor.vzor_dvere_b")
    assert profil.roly_zoznam("termostat.hlavny") == ("climate.vzor_termostat",)
    assert profil.roly_zoznam("chybajuca") == ()
    assert profil.modul("hlas") is True
    assert profil.modul("svetla") is False
    assert profil.modul("pamat") is False
    assert profil.adresa("ha") == ip(10)
    assert profil.adresa("ziadny", predvolene="rezerva") == "rezerva"
    assert profil.url("ha") == f"http://{ip(10)}:8123"
    assert profil.url("ha", cesta="/api") == f"http://{ip(10)}:8123/api"
    assert profil.url("mozog", cesta="stav", schema="https") == \
        f"https://{ip(20)}:8080/stav"


def test_neznama_modul_je_chyba(profil):
    with pytest.raises(kd.ChybaProfilu, match="Neznámy modul"):
        profil.modul("roboticka vysavac")


def test_doplnok_domacnosti_je_modul(tmp_path):
    d = zaklad_domacnost()
    d["moduly"]["doplnok_akvarium"] = True
    uloz(tmp_path, domacnost=d)
    (tmp_path / "moduly").mkdir()
    (tmp_path / "moduly" / "doplnok_akvarium.json").write_text('{"ryby": 3}', encoding="utf-8")
    p = kd.nacitaj(tmp_path)
    assert p.modul("doplnok_akvarium") and p.udaje("doplnok_akvarium")["ryby"] == 3 and not p.modul("doplnok_iny")
    for zle in ("doplnok_", "doplnok_a", "doplnok_Akvarium", "akvarium", "doplnok_" + "a" * 25):
        d["moduly"] = {zle: True}
        with pytest.raises(kd.ChybaProfilu, match="neznámy modul"):
            kd.nacitaj(uloz(tmp_path, domacnost=d))


def test_objekty_sa_nedaju_menit(profil):
    with pytest.raises(dataclasses.FrozenInstanceError):
        profil.nazov = "Iná"
    with pytest.raises(dataclasses.FrozenInstanceError):
        profil.osoba("jana").meno = "Iné"
    with pytest.raises(TypeError):
        profil.moduly["hlas"] = False
    with pytest.raises(TypeError):
        profil.roly["x.y"] = "light.x"
    assert isinstance(profil.osoby, tuple)
    assert isinstance(profil.miestnosti, tuple)
    assert isinstance(profil.moduly, type(profil.roly))


# --- Chyby overenia ---------------------------------------------------------

def test_chybajuci_subor(tmp_path):
    uloz(tmp_path, roly=None)
    with pytest.raises(kd.ChybaProfilu, match="roly.json"):
        kd.nacitaj(tmp_path)


def test_necitately_json(tmp_path):
    uloz(tmp_path)
    (tmp_path / "stroje.json").write_text("{nie json", encoding="utf-8")
    with pytest.raises(kd.ChybaProfilu, match="stroje.json"):
        kd.nacitaj(tmp_path)


def test_vsetky_chyby_naraz(tmp_path):
    d = zaklad_domacnost()
    d["id"] = "Neplatné ID!"
    d["neznama vec"] = 1
    for o in d["osoby"]:
        o["rola"] = "dospely"
    d["moduly"]["tajny_modul"] = True
    uloz(tmp_path, domacnost=d)
    with pytest.raises(kd.ChybaProfilu) as exc:
        kd.nacitaj(tmp_path)
    riadky = str(exc.value).splitlines()
    assert len(riadky) >= 4
    assert any("'id'" in r for r in riadky)
    assert any("neznáme pole" in r and "neznama vec" in r for r in riadky)
    assert any("vlastnik" in r for r in riadky)
    assert any("tajny_modul" in r for r in riadky)


def test_id_mimo_vzor(tmp_path):
    d = zaklad_domacnost()
    d["id"] = "AB"
    uloz(tmp_path, domacnost=d)
    with pytest.raises(kd.ChybaProfilu, match="id"):
        kd.nacitaj(tmp_path)


def test_duplikatne_id_osoby(tmp_path):
    d = zaklad_domacnost()
    d["osoby"][1]["id"] = d["osoby"][0]["id"]
    uloz(tmp_path, domacnost=d)
    with pytest.raises(kd.ChybaProfilu, match="duplicitné id"):
        kd.nacitaj(tmp_path)


def test_zla_rola_osoby(tmp_path):
    d = zaklad_domacnost()
    d["osoby"][0]["rola"] = "pan"
    uloz(tmp_path, domacnost=d)
    with pytest.raises(kd.ChybaProfilu, match="rola"):
        kd.nacitaj(tmp_path)


def test_zle_entity_id_pritomnosti(tmp_path):
    d = zaklad_domacnost()
    d["osoby"][1]["pritomnost"] = "Velke.Pole"
    uloz(tmp_path, domacnost=d)
    with pytest.raises(kd.ChybaProfilu, match="pritomnost"):
        kd.nacitaj(tmp_path)


def test_zly_kluc_roly(tmp_path):
    uloz(tmp_path, roly={"ZlyKluc": "light.vzor_x"})
    with pytest.raises(kd.ChybaProfilu, match="kľúč"):
        kd.nacitaj(tmp_path)


def test_tri_stare_roly_su_jedna(tmp_path):
    uloz(tmp_path, roly={"dohlad.nestrazit": "binary_sensor.vzor_a", "odchod.nehlasit": ["cover.vzor_b", "binary_sensor.vzor_a"],
                         "rano_vecer.nevsimat": ["lock.vzor_c"], "dom.nehlasit": "switch.vzor_d", "dvere.vchod": "binary_sensor.vzor_e"})
    d = kd.nacitaj(tmp_path)
    assert d.roly_zoznam("dom.nehlasit") == ("switch.vzor_d", "binary_sensor.vzor_a", "cover.vzor_b", "lock.vzor_c")
    assert set(d.roly) == {"dom.nehlasit", "dvere.vchod"}


def test_stara_rola_televizora_je_v_zozname_televizorov(tmp_path):
    uloz(tmp_path, roly={"tv.televizor": "media_player.vzor_a"})
    assert dict(kd.nacitaj(tmp_path).roly) == {"tv.televizory": ("media_player.vzor_a",)}
    uloz(tmp_path, roly={"tv.televizor": ["media_player.vzor_a"],
                         "tv.televizory": ["media_player.vzor_b", "media_player.vzor_a"]})
    assert dict(kd.nacitaj(tmp_path).roly) == {"tv.televizory": ("media_player.vzor_b", "media_player.vzor_a")}


def test_nova_rola_ostane_ako_je(tmp_path):
    uloz(tmp_path, roly={"dom.nehlasit": ["binary_sensor.vzor_a"]})
    assert dict(kd.nacitaj(tmp_path).roly) == {"dom.nehlasit": ("binary_sensor.vzor_a",)}


def test_zle_entity_v_zozname_roly(tmp_path):
    uloz(tmp_path, roly={"dvere.vchod": ["binary_sensor.vzor_a", "zle"]})
    with pytest.raises(kd.ChybaProfilu, match="dvere.vchod"):
        kd.nacitaj(tmp_path)


def test_neplatna_adresa_stroja(tmp_path):
    s = zaklad_stroje()
    s["ha"]["adresa"] = "nie adresa!"
    uloz(tmp_path, stroje=s)
    with pytest.raises(kd.ChybaProfilu, match="adresa"):
        kd.nacitaj(tmp_path)


def test_zly_port_stroja(tmp_path):
    s = zaklad_stroje()
    s["mozog"]["port"] = 70000
    uloz(tmp_path, stroje=s)
    with pytest.raises(kd.ChybaProfilu, match="port"):
        kd.nacitaj(tmp_path)


def test_hostnam_a_ipv6_su_ok(tmp_path):
    s = zaklad_stroje()
    s["ha"]["adresa"] = "vzor-" + "ha.local"
    s["agenti"]["adresa"] = "2001:db8::" + "10"
    uloz(tmp_path, stroje=s)
    d = kd.nacitaj(tmp_path)
    assert d.adresa("ha") == "vzor-ha.local"
    assert d.adresa("agenti") == "2001:db8::10"


def test_duplikatna_miestnost_a_oblast(tmp_path):
    m = zaklad_miestnosti()
    m.append(dict(m[1], id="kupelna"))
    uloz(tmp_path, miestnosti=m)
    with pytest.raises(kd.ChybaProfilu, match="duplicitná oblasť"):
        kd.nacitaj(tmp_path)


def test_nezname_pole_v_miestnosti(tmp_path):
    m = zaklad_miestnosti()
    m[0]["tajne"] = True
    uloz(tmp_path, miestnosti=m)
    with pytest.raises(kd.ChybaProfilu, match="neznáme pole"):
        kd.nacitaj(tmp_path)


def test_chybajuci_stroj_ha(tmp_path):
    s = zaklad_stroje()
    del s["ha"]
    uloz(tmp_path, stroje=s)
    with pytest.raises(kd.ChybaProfilu, match="'ha'"):
        kd.nacitaj(tmp_path)


# --- Citlivé zariadenia ------------------------------------------------------

def s_citlivymi(tmp_path, citlive):
    return uloz(tmp_path, domacnost={**zaklad_domacnost(), "citlive": citlive})


def test_citlive_su_bez_povolenia_vypnute(tmp_path, profil):
    assert not any(profil.citlive_povolene(d) for d in kd.ZNAME_CITLIVE)        # starší profil bez poľa
    assert profil.teplota_hranice() == (7, 26)
    d =kd.nacitaj(s_citlivymi(tmp_path, {"brany": True, "ohrev": True, "teplota": {"najviac": 24}}))
    assert d.citlive_povolene("brany") is True and d.citlive_povolene("zamky") is False
    assert d.citlive_povolene("ohrev") is True and profil.citlive_povolene("ohrev") is False
    assert d.teplota_hranice() == (7, 24)
    assert kd.nacitaj(VZOR).teplota_hranice() == (7, 26)
    with pytest.raises(kd.ChybaProfilu, match="Neznámy druh"):
        d.citlive_povolene("okna")
    with pytest.raises(TypeError):
        d.citlive["zamky"] = True


def test_ochrana_pred_mrazom_je_zapnuta_kym_ju_clovek_nevypne(tmp_path, profil):
    assert profil.mraz is True and kd.nacitaj(VZOR).mraz is True and kd.TEPLOTA_MRAZU == 7
    d = kd.nacitaj(s_citlivymi(tmp_path, {"teplota": {"mraz": False, "najmenej": 5}}))
    assert d.mraz is False and d.teplota_hranice() == (5, 26)        # nižšiu hranicu smie zadať človek


def test_bez_odpovede_ano_suhlas_nie_je(tmp_path, profil):
    def s(**suhlasy):
        return kd.nacitaj(uloz(tmp_path, domacnost={**zaklad_domacnost(), "suhlasy": suhlasy}))
    assert s(pocasie=True).suhlas("pocasie") is True
    for bez in (profil, s(), s(pocasie=None), s(pocasie=False), s(ine=True)):
        assert bez.suhlas("pocasie") is False
    for zle in ({"pocasie": "ano"}, {"Počasie": True}):
        with pytest.raises(kd.ChybaProfilu, match="suhlasy"):
            s(**zle)


def test_kto_potvrdzuje_a_ktoru_branu_smie_hlas_zatvorit(tmp_path, profil):
    assert profil.brany_s_ochranou == () and profil.potvrdzovatelia() == profil.vlastnici()
    osoby = zaklad_domacnost()["osoby"]
    iny = next(o["id"] for o in osoby if o["rola"] != "vlastnik")
    d = kd.nacitaj(s_citlivymi(tmp_path, {"brany_s_ochranou": ["cover.vzor_brana"], "potvrdzuju": [iny]}))
    assert d.brany_s_ochranou == ("cover.vzor_brana",) and d.potvrdzuju == (iny,)
    assert {o.id for o in d.potvrdzovatelia()} == {iny, *(o.id for o in d.vlastnici())}


def test_co_ovladaju_vypinace(tmp_path, profil):
    assert dict(profil.zariadenia) == {}                                        # starší profil bez poľa
    zariadenia = {"switch.kanal_1": "ohrev", "switch.kanal_2": "bezne"}
    d = kd.nacitaj(s_citlivymi(tmp_path, {"zariadenia": zariadenia}))
    assert dict(d.zariadenia) == zariadenia
    with pytest.raises(TypeError):
        d.zariadenia["switch.kanal_1"] = "bezne"


@pytest.mark.parametrize("citlive, veta", [
    ({"zariadenia": ["switch.a"]}, "'citlive.zariadenia': má byť objekt"), ({"zariadenia": {"Kanál 1": "ohrev"}}, "nie je platné entity_id"),
    ({"zariadenia": {"switch.a": "kotol"}}, "citlive.zariadenia.switch.a': má byť druh zariadenia"),
    ({"zariadenia": {"switch.a": True}}, "má byť druh zariadenia"),
    ({"zariadenia": {"lock.a": "bezne"}}, "lock.a': toto zariadenie je citlivé vždy"),
    ({"zariadenia": {"alarm_control_panel.a": "bezne"}}, "citlivé vždy"), ({"zariadenia": {"valve.a": "bezne"}}, "citlivé vždy"),
    ({"brany_s_ochranou": "cover.a"}, "citlive.brany_s_ochranou': má byť zoznam"),
    ({"brany_s_ochranou": ["cover.a", "cover.a"]}, "neopakuje"), ({"brany_s_ochranou": [None]}, "má byť zoznam textov"),
    ({"brany_s_ochranou": ["Brána"]}, "nie je platné entity_id"), ({"brany_s_ochranou": ["lock.a"]}, "patria sem len"),
    ({"potvrdzuju": True}, "citlive.potvrdzuju': má byť zoznam"), ({"potvrdzuju": ["nikto_taky"]}, "nie je medzi osobami"),
    (None, "'citlive': má byť objekt"), ([], "'citlive': má byť objekt"),
    ({"okna": True}, "citlive.okna': neznáme pole"),
    ({"zamky": "true"}, "citlive.zamky': má byť true alebo false"), ({"zamky": 1}, "citlive.zamky"),
    ({"alarm": None}, "citlive.alarm"),
    ({"teplota": 20}, "'citlive.teplota': má byť objekt"), ({"teplota": {"stred": 20}}, "citlive.teplota.stred': neznáme"),
    ({"teplota": {"najmenej": 4}}, "teplota.najmenej': má byť celé číslo 5 až 30"),
    ({"teplota": {"najviac": 31}}, "teplota.najviac'"), ({"teplota": {"najviac": 25.5}}, "teplota.najviac'"),
    ({"teplota": {"najmenej": True}}, "teplota.najmenej'"), ({"teplota": {"najviac": "26"}}, "teplota.najviac'"),
    ({"teplota": {"mraz": "false"}}, "teplota.mraz': má byť true alebo false"), ({"teplota": {"mraz": 0}}, "teplota.mraz"),
    ({"teplota": {"najmenej": 26}}, "má byť nižšie"),({"teplota": {"najmenej": 22, "najviac": 20}}, "má byť nižšie")])
def test_zle_citlive_je_chyba(tmp_path, citlive, veta):
    with pytest.raises(kd.ChybaProfilu, match=veta):
        kd.nacitaj(s_citlivymi(tmp_path, citlive))


# --- Miesta a údaje modulov --------------------------------------------------

def test_miesta_a_udaje_modulov(tmp_path, profil):
    assert profil.miesta == () and dict(profil.udaje("hudba")) == {}          # starší profil bez nich platí
    assert kd.nacitaj(VZOR).miesto("chata").kde == "na chate" and profil.miesto("chata") is None
    d = uloz(tmp_path, domacnost={**zaklad_domacnost(), "miesta": [{"id": "domov", "nazov": "Domov", "kde": "doma", "opis": None}]})
    (Path(d) / "moduly").mkdir()
    (Path(d) / "moduly" / "hudba.json").write_text('{"stanice": [{"meno": "Vzor"}]}', encoding="utf-8")
    nacitany = kd.nacitaj(d)
    assert nacitany.udaje("hudba")["stanice"][0]["meno"] == "Vzor"
    with pytest.raises(TypeError):
        nacitany.udaje("hudba")["stanice"] = ()
    with pytest.raises(kd.ChybaProfilu, match="Neznámy modul"):
        nacitany.udaje("hudbaa")
    for meno, obsah, veta in (("hudbaa.json", "{}", "nepatrí žiadnemu"), ("tv.json", "[]", "moduly/tv.json"), ("tv.json", "{", "čitateľný JSON")):
        zly = Path(d) / "moduly" / meno
        zly.write_text(obsah, encoding="utf-8")
        with pytest.raises(kd.ChybaProfilu, match=veta):
            kd.nacitaj(d)
        zly.unlink()


@pytest.mark.parametrize("miesta, veta", [
    ({}, "'miesta': má byť zoznam"), ([1], "miesta\\[0\\]"), ([{"id": "x"}], "miesta\\[0\\].id"),
    ([{"id": "domov", "nazov": "", "kde": "doma", "opis": None}], "miesta\\[0\\].nazov"),
    ([{"id": "domov", "nazov": "Domov", "kde": "doma"}], "miesta\\[0\\].opis"),
    ([{"id": "domov", "nazov": "Domov", "kde": "doma", "opis": None}] * 2, "miesta\\[1\\].id")])
def test_zle_miesta_su_chyba(tmp_path, miesta, veta):
    with pytest.raises(kd.ChybaProfilu, match=veta):
        kd.nacitaj(uloz(tmp_path, domacnost={**zaklad_domacnost(), "miesta": miesta}))


# --- Rozhranie príkazového riadka -------------------------------------------

def _spusti(*args):
    return subprocess.run([sys.executable, "-I", str(SKRIPT), *args],
                          capture_output=True, text=True, timeout=60)


def test_cli_over_vzor_ok():
    vysledok = _spusti("over", str(VZOR))
    assert vysledok.returncode == 0
    assert "v poriadku" in vysledok.stdout


def test_cli_over_chyby_vypise_riadky(tmp_path):
    d = zaklad_domacnost()
    d["id"] = "X"
    uloz(tmp_path, domacnost=d)
    vysledok = _spusti("over", str(tmp_path))
    assert vysledok.returncode == 1
    assert "domacnost.json" in vysledok.stdout
    assert "pole 'id'" in vysledok.stdout


def test_nemenne_roly_ipv6_a_opakovane_pole(tmp_path):
    import shutil
    priecinok = tmp_path / "profil"
    shutil.copytree(VZOR, priecinok)
    d = kd.nacitaj(priecinok)
    assert isinstance(d.roly["dvere.vchod"], tuple)
    stroje = json.loads((priecinok / "stroje.json").read_text(encoding="utf-8"))
    stroje["ha"]["adresa"] = "2001:db8::10"
    (priecinok / "stroje.json").write_text(json.dumps(stroje), encoding="utf-8")
    assert kd.nacitaj(priecinok).url("ha", "/api") == "http://[2001:db8::10]:80/api"
    (priecinok / "roly.json").write_text('{"a.b": "light.vzor_a", "a.b": "light.vzor_b"}', encoding="utf-8")
    with pytest.raises(kd.ChybaProfilu, match="opakované pole a.b"):
        kd.nacitaj(priecinok)


# --- mená ľudí v texte, ktorý má odísť z domu ------------------------------------------------------------------------------

@pytest.mark.parametrize("meno, tvary", [
    ("Jana", "Jany Jane Janu Janou Janin Janina Janiným"), ("Mária", "Márie Márii Máriu Máriou Máriina"),
    ("Peter", "Petra Petrovi Petrom Petrova Petrovho"), ("Pavol", "Pavla Pavlovi Pavlom Pavlove"),
    ("Marek", "Marka Markovi Markom"), ("Juraj", "Juraja Jurajovi Jurajom"), ("Mišo", "Miša Mišovi Mišom Mišova"),
    ("Honza", "Honzovi Honzu Honzom"), ("Vlčok", "Vlčka Vlčkovi Vlčkom Vlčkovci"), ("Hudáček", "Hudáčka Hudáčkovi Hudáčkovej"),
    ("Mravec", "Mravca Mravcovi Mravcom"), ("Novotný", "Novotného Novotnému Novotnom Novotným Novotných Novotní"),
    ("Vzorová", "Vzorovej Vzorovú Vzorovou"), ("Jiří", "Jiřího Jiřímu Jiřím"), ("René", "Reného Renému Reném"),
])
def test_meno_sa_spozna_vo_vsetkych_padoch(meno, tvary):
    vzor = re.compile(kd.tvary_mena(meno))
    assert not [t for t in (meno, *tvary.split()) if not vzor.fullmatch(kd.bez_diakritiky(t))]


def test_z_mena_sa_strazi_aj_samotne_priezvisko():
    osoba = SimpleNamespace(meno="Ing. Jana Vzorová, PhD.", oslovenie="Janka")
    assert kd.slova_mien(SimpleNamespace(osoby=(osoba,))) == {"jana", "vzorova", "janka"}
