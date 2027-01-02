"""Testy pre jadro/kardea/bin/kardea_navrh_profilu.py.

Falošný Home Assistant (trieda nahrádza HaSpojenie), vymyslené údaje s predponou
vzor_. Hodnoty sa skladajú za behu, aby ich nechytila kontrola údajov.
Bez siete, bez práv správcu, bez závislosti od dátumu.
"""

import asyncio
import json
import sys
from pathlib import Path

import pytest

RA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RA / "jadro" / "kardea" / "bin"))

import kardea_domacnost as kd
import kardea_moduly as km
import kardea_navrh_profilu as knp


def vzor(text):
    return "vzor_" + text


def falosne_udaje(nove_oblasti=()):
    """Vymyslené oblasti, zariadenia, entity a stavy z Home Assistanta."""
    oblasti = [
        {"area_id": vzor("obyvacka"), "name": "Obývačka"},
        {"area_id": vzor("kuchyna"), "name": "Kuchyňa"},
        {"area_id": vzor("chodba"), "name": "Chodba"},
        {"area_id": vzor("garaz"), "name": "Garáž"},
        {"area_id": vzor("kinosala"), "name": "Kinosála"},
    ] + [{"area_id": vzor(a), "name": n} for a, n in nove_oblasti]
    zariadenia = [
        {"id": vzor("zar_kuchyna"), "area_id": vzor("kuchyna")},
        {"id": vzor("zar_bez_oblasti"), "area_id": None},
    ]
    entity = [
        {"entity_id": "light." + vzor("svetlo_obyvacka_a"), "area_id": vzor("obyvacka")},
        {"entity_id": "light." + vzor("svetlo_obyvacka_b"), "area_id": vzor("obyvacka")},
        # oblasť až cez zariadenie
        {"entity_id": "light." + vzor("svetlo_kuchyna"),
         "device_id": vzor("zar_kuchyna"), "area_id": None},
        # skrytá, vypnutá a diagnostická entita sa vynechajú
        {"entity_id": "light." + vzor("svetlo_skryte"), "area_id": vzor("obyvacka"),
         "hidden_by": "user"},
        {"entity_id": "switch." + vzor("vypnute"), "area_id": vzor("obyvacka"),
         "disabled_by": "user"},
        {"entity_id": "sensor." + vzor("teplota"), "area_id": vzor("obyvacka"),
         "entity_category": "diagnostic"},
        # entita bez oblasti (zariadenie bez oblasti) sa nezaradí nikam
        {"entity_id": "light." + vzor("svetlo_nikde"),
         "device_id": vzor("zar_bez_oblasti"), "area_id": None},
        {"entity_id": "assist_satellite." + vzor("sat_obyvacka"),
         "area_id": vzor("obyvacka")},
        {"entity_id": "media_player." + vzor("repr_b"), "area_id": vzor("obyvacka"),
         "device_class": "speaker"},
        {"entity_id": "media_player." + vzor("repr_a"), "area_id": vzor("obyvacka"),
         "device_class": "speaker"},
        {"entity_id": "media_player." + vzor("repr_garaz"), "area_id": vzor("garaz"),
         "device_class": "speaker"},
        {"entity_id": "media_player." + vzor("tv_obyvacka"), "area_id": vzor("obyvacka"),
         "device_class": "tv"},
        {"entity_id": "climate." + vzor("termostat"), "area_id": vzor("obyvacka")},
        {"entity_id": "binary_sensor." + vzor("dvere_chodba"),
         "area_id": vzor("chodba"), "device_class": "door"},
        {"entity_id": "binary_sensor." + vzor("dvere_vchod"),
         "area_id": vzor("obyvacka"), "device_class": "door"},
        {"entity_id": "weather." + vzor("pocasie")},
        {"entity_id": "person." + vzor("jana")},
        {"entity_id": "person." + vzor("peter")},
    ]
    stavy = [
        {"entity_id": "person." + vzor("jana"),
         "state": "home", "attributes": {"friendly_name": "Jana"}},
        {"entity_id": "person." + vzor("peter"),
         "state": "home", "attributes": {"friendly_name": "Peter"}},
        {"entity_id": "binary_sensor." + vzor("dvere_vchod"), "state": "off",
         "attributes": {"friendly_name": "Vchodové dvere"}},
        {"entity_id": "climate." + vzor("termostat"), "state": "heat",
         "attributes": {"max_temp": 30, "temperature_unit": "°C"}},
    ]
    return oblasti, zariadenia, entity, stavy


class FalosnyHA:
    """Náhrada za HaSpojenie: vráti vopred pripravené údaje."""

    def __init__(self, udaje):
        self.udaje = udaje

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def nacitaj_vsetko(self):
        return self.udaje

    async def budiace_slova(self, entity):
        return {}


def navrh(udaje=None, existujuci=None, slova=None):
    if udaje is None:
        udaje = falosne_udaje()
    return knp.navrh_z_udajov(*udaje, existujuci=existujuci,
                              ha_adresa="http://192.0.2.10:8123", slova=slova)


def miestnost(n, id_):
    return next(m for m in n["miestnosti"] if m["id"] == id_)


def test_zakladny_navrh():
    n = navrh()
    # miestnosti z oblastí, tvary podľa názvu
    assert miestnost(n, "obyvacka")["kde"] == "v obývačke"
    assert miestnost(n, "obyvacka")["kam"] == "do obývačky"
    assert miestnost(n, "garaz")["kde"] == "v garáži"
    # neznáma miestnosť: fallback + otázka
    kino = miestnost(n, "kinosala")
    assert kino["kde"] == "v miestnosti Kinosála"
    assert kino["kam"] == "do miestnosti Kinosála"
    assert any(o["id"] == "miestnost-kinosala" for o in n["otazky"])
    # satelit a reproduktory: prvý podľa abecedy, pri dvoch otázka
    assert miestnost(n, "obyvacka")["satelit"] == "assist_satellite." + vzor("sat_obyvacka")
    assert miestnost(n, "obyvacka")["reproduktor"] == "media_player." + vzor("repr_a")
    assert any(o["id"] == "reproduktor-obyvacka" for o in n["otazky"])
    # hlasenia len s reproduktorom a len vo vnútornej miestnosti
    assert miestnost(n, "obyvacka")["hlasenia"] is True
    assert miestnost(n, "garaz")["hlasenia"] is False
    assert miestnost(n, "chodba")["hlasenia"] is False
    # roly: dve svetlá v obývačke, svetlo v kuchyni cez zariadenie, skryté nie
    assert n["roly"]["svetla.obyvacka"] == ["light." + vzor("svetlo_obyvacka_a"),
                                            "light." + vzor("svetlo_obyvacka_b")]
    assert n["roly"]["svetla.kuchyna"] == ["light." + vzor("svetlo_kuchyna")]
    assert all(vzor("svetlo_skryte") not in str(v) for v in n["roly"].values())
    assert all(vzor("svetlo_nikde") not in str(v) for v in n["roly"].values())
    # jediný termostat → hlavny, dvere vchodu, jediné počasie
    assert n["roly"]["termostat.hlavny"] == "climate." + vzor("termostat")
    assert n["roly"]["termostat.obyvacka"] == "climate." + vzor("termostat")
    assert n["roly"]["dvere.vchod"] == ["binary_sensor." + vzor("dvere_chodba"),
                                         "binary_sensor." + vzor("dvere_vchod")]
    assert n["roly"]["pocasie.domov"] == "weather." + vzor("pocasie")
    # osoby z person.*, rola dospely, vlastník na človeka
    assert [o["id"] for o in n["domacnost"]["osoby"]] == [vzor("jana"), vzor("peter")]
    assert all(o["rola"] == "dospely" for o in n["domacnost"]["osoby"])
    assert n["domacnost"]["osoby"][0]["pritomnost"] == "person." + vzor("jana")
    assert n["otazky"][0]["id"] == "vlastnik"
    # moduly podľa nájdených zariadení
    assert n["domacnost"]["moduly"]["hlas"] is True
    assert n["domacnost"]["moduly"]["svetla"] is True
    assert n["domacnost"]["moduly"]["kurenie"] is True
    assert n["domacnost"]["moduly"]["kamery"] is False
    assert len(n["otazky"]) <= 12
    # stroje obsahujú ha adresu z parametra
    assert n["stroje"]["ha"] == {"adresa": "192.0.2.10", "port": 8123}


def test_navrh_prejde_nacitaj_po_doplneni_vlastnika(tmp_path):
    n = navrh()
    knp.zapis_navrh(tmp_path, n)
    dom = json.loads((tmp_path / "domacnost.json").read_text(encoding="utf-8"))
    dom["osoby"][0]["rola"] = "vlastnik"  # človek doplní vlastníka
    (tmp_path / "domacnost.json").write_text(json.dumps(dom, ensure_ascii=False),
                                              encoding="utf-8")
    d = kd.nacitaj(tmp_path)
    assert d.vlastnici()[0].id == vzor("jana")
    assert d.miestnost_podla_oblasti(vzor("obyvacka")).hlasenia is True
    assert d.roly_zoznam("svetla.obyvacka") == (
        "light." + vzor("svetlo_obyvacka_a"), "light." + vzor("svetlo_obyvacka_b"))


def test_samokontrolu_ma_novy_dom_od_prveho_dna_a_beziacemu_sa_sama_nezapne(tmp_path):
    prvy = navrh()
    assert prvy["domacnost"]["moduly"]["samokontrola"] is True
    del prvy["domacnost"]["moduly"]["samokontrola"]                    # profil z verzie, ktorá modul ešte nepoznala
    knp.zapis_navrh(tmp_path, prvy)
    assert navrh(existujuci=tmp_path)["domacnost"]["moduly"]["samokontrola"] is False


def test_existujuci_profil_nic_neprepise(tmp_path):
    prvy = tmp_path / "prvy"
    knp.zapis_navrh(prvy, navrh())
    # človek niečo potvrdil a zmenil: vlastník + vlastný názov miestnosti
    dom = json.loads((prvy / "domacnost.json").read_text(encoding="utf-8"))
    dom["osoby"][0]["rola"] = "vlastnik"
    (prvy / "domacnost.json").write_text(json.dumps(dom, ensure_ascii=False),
                                          encoding="utf-8")
    (prvy / "otazky.json").unlink()                 # prijatý profil otázky nemá
    miest = json.loads((prvy / "miestnosti.json").read_text(encoding="utf-8"))
    for m in miest:
        if m["id"] == "obyvacka":
            m["nazov"] = "Obývacia izba"
    (prvy / "miestnosti.json").write_text(json.dumps(miest, ensure_ascii=False),
                                          encoding="utf-8")

    # nový beh s existujúcim profilom a s novou oblasťou v HA
    udaje = falosne_udaje(nove_oblasti=[("pracovna", "Pracovňa")])
    dalsi = navrh(udaje, existujuci=prvy)
    druhy = tmp_path / "druhy"
    knp.zapis_navrh(druhy, dalsi)

    dom2 = json.loads((druhy / "domacnost.json").read_text(encoding="utf-8"))
    assert dom2["osoby"][0]["rola"] == "vlastnik"  # potvrdené zachované
    miest2 = {m["id"]: m for m in
              json.loads((druhy / "miestnosti.json").read_text(encoding="utf-8"))}
    assert miest2["obyvacka"]["nazov"] == "Obývacia izba"  # nepísané
    assert "pracovna" in miest2  # nová miestnosť navrhnutá
    assert not any(o["id"].endswith(("obyvacka", "vlastnik")) for o in dalsi["otazky"])   # na hotové sa už nepýta
    assert miest2["pracovna"]["kde"] == "v pracovni"
    roly2 = json.loads((druhy / "roly.json").read_text(encoding="utf-8"))
    assert roly2["svetla.obyvacka"] == n_svetla_obyvacka()

    # opakovaný beh s existujúcim = výstup: nič sa nezmení
    udaje2 = falosne_udaje(nove_oblasti=[("pracovna", "Pracovňa")])
    treti = navrh(udaje2, existujuci=druhy)
    for nazov in ("domacnost.json", "stroje.json", "miestnosti.json", "roly.json"):
        assert json.loads((druhy / nazov).read_text(encoding="utf-8")) == treti[nazov[:-5]], nazov


def test_nova_oblast_s_rovnakym_nazvom_dostane_ine_id(tmp_path):
    knp.zapis_navrh(tmp_path, navrh())
    dlhy = "Izba pre hostí na poschodí vpravo od schodov"
    n = navrh(falosne_udaje(nove_oblasti=[("druha", "Obývačka"), ("dlha", dlhy), ("dlha2", dlhy)]), existujuci=tmp_path)
    mena = [m["id"] for m in n["miestnosti"]]
    assert "obyvacka_2" in mena and len(mena) == len(set(mena))
    assert n["roly"]["svetla.obyvacka"] == n_svetla_obyvacka() and "svetla.obyvacka_2" not in n["roly"]
    assert all(2 <= len(i) <= 24 for i in mena)          # viac profil nepovolí
    assert knp.ZNAME_MODULY == kd.ZNAME_MODULY


def s_entitami(*nove):
    oblasti, zariadenia, entity, stavy = falosne_udaje()
    return oblasti, zariadenia, entity + [{"entity_id": d + "." + vzor(f"c{i}"), **e} for i, (d, e) in enumerate(nove)], stavy


def test_televizory_navrhne_z_izby_po_jednom_a_opyta_sa_na_hlavny(tmp_path):
    def otazky(n):
        return [o["navrh"] for o in n["otazky"] if o["id"] == "televizory"]
    tv = "media_player." + vzor("tv_obyvacka")
    n = navrh()
    assert n["roly"]["tv.televizory"] == [tv] and not otazky(n)
    # Televízor v obývačke sa hlási druhýkrát, v kinosále je ďalší.
    izby = [("media_player", {"device_class": "tv", "area_id": vzor(i)}) for i in ("obyvacka", "kinosala")]
    dva = [min(tv, "media_player." + vzor("c0")), "media_player." + vzor("c1")]
    n = navrh(s_entitami(*izby))
    assert n["roly"]["tv.televizory"] == sorted(dva) and otazky(n) == [min(dva)]
    # Čo človek už vyplnil, hoci v staršej role, sa nemení ani sa naň nepýta.
    (tmp_path / "roly.json").write_text(json.dumps({"tv.televizor": tv}), encoding="utf-8")
    n = navrh(s_entitami(*izby), existujuci=tmp_path)
    assert list(n["roly"]["tv.televizory"]) == [tv] and "tv.televizor" not in n["roly"] and not otazky(n)


def citliva_otazka(n):
    return [o["otazka"] for o in n["otazky"] if o["id"] == "citlive"]


def test_citlive_zariadenia_navrhne_vypnute_a_opyta_sa_raz(tmp_path):
    n = navrh()
    assert citliva_otazka(n) == [] and not any(v for k, v in n["domacnost"]["citlive"].items() if k != "teplota")
    assert set(n["domacnost"]["citlive"]) == {*kd.ZNAME_CITLIVE, "teplota"}
    assert n["domacnost"]["citlive"]["teplota"] == kd.TEPLOTA_PREDVOLENA
    udaje = s_entitami(("cover", {"device_class": "garage"}), ("lock", {}), ("lock", {}), ("cover", {"device_class": "shutter"}),
                       ("camera", {"disabled_by": "user"}))
    n = navrh(udaje)
    assert citliva_otazka(n) == ["Našiel som zámok a garážovú bránu. Smie ich Kardea ovládať hlasom? Navrhujem nie."]
    assert [o["id"] for o in n["otazky"]][:4] == ["vlastnik", "nazov-domacnosti", "meno-asistentky", "citlive"]
    assert citliva_otazka(navrh(s_entitami(("lock", {}), ("siren", {}), ("valve", {})))) == [
        "Našiel som zámok, sirénu a uzáver vody alebo plynu. Smie ich Kardea ovládať hlasom? Navrhujem nie."]
    assert citliva_otazka(navrh(s_entitami(("alarm_control_panel", {})))) == [
        "Našiel som alarm. Smie ho Kardea ovládať hlasom? Navrhujem nie."]
    for domena in ("water_heater", "climate"):                    # kúrenie s neznámym rozsahom môže byť kotol
        assert citliva_otazka(navrh(s_entitami((domena, {})))) == [
            "Našiel som kotol alebo iný ohrev. Smie ho Kardea ovládať hlasom? Navrhujem nie."]
    # Starší profil bez poľa ho dostane aj s otázkou, rozhodnutie vlastníka sa už nemení ani neopakuje.
    del n["domacnost"]["citlive"]
    knp.zapis_navrh(tmp_path, n)
    n = navrh(udaje, existujuci=tmp_path)
    assert len(citliva_otazka(n)) == 1 and n["domacnost"]["citlive"]["zamky"] is False
    n["domacnost"]["citlive"] = {"zamky": True}
    knp.zapis_navrh(tmp_path, n)
    n = navrh(udaje, existujuci=tmp_path)
    assert citliva_otazka(n) == [] and n["domacnost"]["citlive"] == {"zamky": True}


def test_vypadok_spojenia_je_zrozumitelna_chyba(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(knp, "nacitaj_token", lambda cesta=None: "vzor")
    assert knp.main(["navrh", "--vystup", str(tmp_path / "x"), "--ha", "http://127.0.0.1:9"]) == 1
    assert "Home Assistant na http://127.0.0.1:9 neodpovedá" in capsys.readouterr().err


def n_svetla_obyvacka():
    return ["light." + vzor("svetlo_obyvacka_a"), "light." + vzor("svetlo_obyvacka_b")]


def test_token_nikde_vo_vystupe_ani_chybe(tmp_path, monkeypatch, capsys):
    token = "vzor_" + "tajny_token_" + "abc123"
    monkeypatch.setattr(knp, "HaSpojenie",
                        lambda adresa, t: FalosnyHA(falosne_udaje()))
    monkeypatch.setattr(knp, "nacitaj_token", lambda cesta=knp.CESTA_TOKEN: token)
    vystup = tmp_path / "vystup"
    kod = knp.main(["navrh", "--vystup", str(vystup), "--ha", "http://192.0.2.10:8123"])
    assert kod == 0
    zachytene = capsys.readouterr()
    for subor in vystup.iterdir():
        assert token not in subor.read_text(encoding="utf-8"), subor.name
    assert token not in zachytene.out and token not in zachytene.err


def test_navrh_neprepise_hotovy_profil(tmp_path):
    n = navrh()
    knp.zapis_navrh(tmp_path / "navrh", n)
    knp.zapis_navrh(tmp_path / "navrh", n)                      # rozrobený návrh sa prepísať smie
    hotovy = tmp_path / "profil"
    hotovy.mkdir()
    (hotovy / "roly.json").write_text("{}", encoding="utf-8")
    with pytest.raises(knp.ChybaNavrhu, match="hotový profil"):
        knp.zapis_navrh(hotovy, n)
    assert [s.name for s in hotovy.iterdir()] == ["roly.json"]
    cudzi, prazdny = tmp_path / "cudzi", tmp_path / "prazdny"
    cudzi.mkdir(), prazdny.mkdir()
    (cudzi / "poznamky.txt").write_text("moje", encoding="utf-8")
    with pytest.raises(knp.ChybaNavrhu, match="iné súbory"):
        knp.zapis_navrh(cudzi, n)
    knp.zapis_navrh(prazdny, n)                                 # prázdny pripraví krok 06 s právami


def test_chyba_odmietnutia_neobsahuje_token(tmp_path, monkeypatch, capsys):
    token = "vzor_" + "tajny_token_" + "xyz789"

    class OdmietnutyHA(FalosnyHA):
        async def nacitaj_vsetko(self):
            raise knp.ChybaNavrhu("Home Assistant odmietol prihlásenie.")

    monkeypatch.setattr(knp, "HaSpojenie",
                        lambda adresa, t: OdmietnutyHA(falosne_udaje()))
    monkeypatch.setattr(knp, "nacitaj_token", lambda cesta=knp.CESTA_TOKEN: token)
    kod = knp.main(["navrh", "--vystup", str(tmp_path / "x"),
                    "--ha", "http://192.0.2.10:8123"])
    assert kod == 1
    zachytene = capsys.readouterr()
    assert token not in zachytene.err


def test_chyba_bez_adresy_ha(tmp_path, capsys):
    kod = knp.main(["navrh", "--vystup", str(tmp_path / "x")])
    assert kod == 1
    assert "--ha" in capsys.readouterr().err


def test_ws_adresa():
    assert knp._ws_adresa("http://192.0.2.10:8123") == "ws://192.0.2.10:8123/api/websocket"
    assert knp._ws_adresa("https://ha.example:8123") == "wss://ha.example:8123/api/websocket"


def test_tvary_maju_dostat_miestnosti():
    tvary = json.loads(knp.TVARY.read_text(encoding="utf-8"))
    assert len(tvary) >= 35
    for kluc, v in tvary.items():
        assert v["kde"] and v["kam"] and isinstance(v["vnutorna"], bool), kluc
    for vonkajsia in ("pivnica", "garáž", "terasa", "záhrada", "balkón"):
        assert tvary[vonkajsia]["vnutorna"] is False


DRUHA_JEDNOTKA = ("assist_satellite", {"area_id": vzor("obyvacka")})      # v entitách dostane meno vzor_c0


def bez_jednotiek(*domeny):
    udaje = falosne_udaje()
    udaje[2][:] = [e for e in udaje[2] if not e["entity_id"].startswith(domeny)]
    return udaje


def test_potvrdenej_miestnosti_doplni_jednotku_pridanu_neskor(tmp_path):
    knp.zapis_navrh(tmp_path, navrh(bez_jednotiek("assist_satellite.", "media_player.")))
    n = navrh(existujuci=tmp_path)
    obyvacka = miestnost(n, "obyvacka")
    assert obyvacka["satelit"] == "assist_satellite." + vzor("sat_obyvacka")
    assert obyvacka["reproduktor"] == "media_player." + vzor("repr_a")
    assert miestnost(n, "kuchyna")["satelit"] is None
    assert [o["id"] for o in n["otazky"] if o["id"].startswith(("satelit", "reproduktor"))] == ["reproduktor-obyvacka"]


def test_potvrdenej_miestnosti_nemeni_vybranu_jednotku_ani_nevezme_obsadenu(tmp_path):
    udaje = s_entitami(DRUHA_JEDNOTKA)
    knp.zapis_navrh(tmp_path, navrh(udaje))
    subor = tmp_path / "miestnosti.json"
    miest = {m["id"]: m for m in json.loads(subor.read_text(encoding="utf-8"))}
    miest["kuchyna"]["satelit"] = "assist_satellite." + vzor("c0")          # človek ju priradil inej izbe
    miest["obyvacka"]["satelit"] = None
    miest["obyvacka"]["reproduktor"] = "media_player." + vzor("repr_b")
    subor.write_text(json.dumps(list(miest.values()), ensure_ascii=False), encoding="utf-8")
    n = navrh(udaje, existujuci=tmp_path)
    assert miestnost(n, "obyvacka")["satelit"] == "assist_satellite." + vzor("sat_obyvacka")
    assert miestnost(n, "obyvacka")["reproduktor"] == "media_player." + vzor("repr_b")
    assert miestnost(n, "kuchyna")["satelit"] == "assist_satellite." + vzor("c0")
    assert not [o for o in n["otazky"] if o["id"].startswith(("satelit", "reproduktor"))]


def idcka(n):
    return {o["id"] for o in n["otazky"]}


def test_hlas_je_zaklad_aj_bez_hlasovej_jednotky():
    n = navrh(bez_jednotiek("assist_satellite."))
    assert n["domacnost"]["moduly"]["hlas"] is True and "budiace-slovo" not in idcka(n)


SAT = "assist_satellite." + vzor("sat_obyvacka")
NABU = {SAT: (["Okay Nabu"], ["Okay Nabu", "Hey Jarvis"])}


def test_na_budiace_slovo_sa_opyta_ked_jednotka_v_dome_je(tmp_path):
    n = navrh(slova=NABU)
    o = next(o for o in n["otazky"] if o["id"] == "budiace-slovo")
    assert n["domacnost"]["asistentka"]["budiace_slovo"] == o["navrh"] == "Okay Nabu"
    assert "zapnuté „Okay Nabu“" in o["otazka"] and "„Hey Jarvis“" in o["otazka"]
    assert o["kam"] == "domacnost.json asistentka.budiace_slovo"
    assert navrh()["domacnost"]["asistentka"]["budiace_slovo"] == "Okay Nabu"        # jednotka práve neodpovedá
    # Profil prijatý bez jednotky mal slovo, ktoré nikto nepotreboval. S prvou jednotkou sa opýta, inak nie.
    knp.zapis_navrh(tmp_path, navrh(bez_jednotiek("assist_satellite.")))
    (tmp_path / "otazky.json").unlink()
    n = navrh(existujuci=tmp_path, slova=NABU)
    assert "budiace-slovo" in idcka(n) and n["domacnost"]["asistentka"]["budiace_slovo"] == "Okay Nabu"
    dom = json.loads((tmp_path / "domacnost.json").read_text(encoding="utf-8"))
    dom["asistentka"]["budiace_slovo"] = "Hey Jarvis"                                   # čo človek vybral, to sa nemení
    (tmp_path / "domacnost.json").write_text(json.dumps(dom), encoding="utf-8")
    n = navrh(existujuci=tmp_path, slova=NABU)
    assert "budiace-slovo" not in idcka(n) and n["domacnost"]["asistentka"]["budiace_slovo"] == "Hey Jarvis"


def test_na_slovo_jednotky_bez_izby_sa_opyta_raz_a_odpoved_ostane(tmp_path):
    udaje = bez_jednotiek("assist_satellite.")
    udaje[2].append({"entity_id": SAT})
    knp.zapis_navrh(tmp_path, navrh(udaje, slova=NABU))
    assert "budiace-slovo" in idcka(navrh(udaje, existujuci=tmp_path, slova=NABU))
    dom = json.loads((tmp_path / "domacnost.json").read_text(encoding="utf-8"))
    dom["asistentka"]["budiace_slovo"] = "hej kardea"
    (tmp_path / "domacnost.json").write_text(json.dumps(dom), encoding="utf-8")
    n = navrh(udaje, existujuci=tmp_path, slova=NABU)
    assert "budiace-slovo" not in idcka(n) and n["domacnost"]["asistentka"]["budiace_slovo"] == "hej kardea"


def test_slova_jednotiek_z_home_assistanta():
    class Spojenie(knp.HaSpojenie):
        async def _zavolaj(self, typ, **polia):
            assert typ == "assist_satellite/get_configuration"
            if polia["entity_id"].endswith("odmietla"):
                raise knp.ChybaNavrhu("Home Assistant odmietol príkaz.")
            if polia["entity_id"].endswith("mlci"):
                raise TimeoutError
            return {"available_wake_words": [{"id": "n", "wake_word": "Okay Nabu"}, {"id": "j", "wake_word": "Hey Jarvis"}],
                    "active_wake_words": ["n"]}
    entity = [{"entity_id": f"assist_satellite.{e}"} for e in ("vzor", "mlci", "odmietla")] + [{"entity_id": "light.vzor"}]
    assert asyncio.run(Spojenie("ws://192.0.2.10", "vzor").budiace_slova(entity)) == {
        "assist_satellite.vzor": (["Okay Nabu"], ["Okay Nabu", "Hey Jarvis"]),
        "assist_satellite.mlci": ([], []), "assist_satellite.odmietla": ([], [])}


def test_opakovany_beh_nezabudne_na_co_sa_este_nedostal_odpoved(tmp_path):
    knp.zapis_navrh(tmp_path, navrh(s_entitami(("lock", {})), slova=NABU))
    pred = idcka(navrh(s_entitami(("lock", {})), slova=NABU))
    assert idcka(navrh(s_entitami(("lock", {})), existujuci=tmp_path, slova=NABU)) == pred
    dom = json.loads((tmp_path / "domacnost.json").read_text(encoding="utf-8"))
    dom["nazov"], dom["asistentka"]["budiace_slovo"], dom["osoby"][0]["rola"] = "Vzorová domácnosť", "Hey Jarvis", "vlastnik"
    (tmp_path / "domacnost.json").write_text(json.dumps(dom), encoding="utf-8")
    n = navrh(s_entitami(("lock", {})), existujuci=tmp_path, slova=NABU)
    assert pred - idcka(n) == {"nazov-domacnosti", "budiace-slovo", "vlastnik"} and "citlive" in idcka(n)
    assert n["domacnost"]["asistentka"]["budiace_slovo"] == "Hey Jarvis"


def test_dve_jednotky_v_potvrdenej_miestnosti_su_otazka(tmp_path):
    knp.zapis_navrh(tmp_path, navrh(bez_jednotiek("assist_satellite.")))
    n = navrh(s_entitami(DRUHA_JEDNOTKA), existujuci=tmp_path)
    assert any(o["id"] == "satelit-obyvacka" for o in n["otazky"])


# --- dom sa ozve od prvého dňa -------------------------------------------------------------------

def dom(izby, entity=(), stavy=(), zariadenia=()):
    """Domácnosť napísaná po izbách: meno izby -> (entita, druh, ďalšie atribúty stavu)."""
    oblasti = [{"area_id": f"o{i}", "name": n} for i, n in enumerate(izby)]
    e = [{"entity_id": v[0], "area_id": f"o{i}"} for i, veci in enumerate(izby.values()) for v in veci] + list(entity)
    s = [{"entity_id": v[0], "attributes": {"device_class": (v[1:] or (None,))[0], **(v[2:] or ({},))[0]}}
         for veci in izby.values() for v in veci] + list(stavy)
    return oblasti, list(zariadenia), e, s


JAS = {"supported_color_modes": ["brightness"]}


def plny_dom():
    """Vymyslený dom, v ktorom je po jednom zo všetkého, čo tabuľka predvolených nastavení sľubuje."""
    return dom({
        "Spálňa": [("light.vzor_lampa", None, JAS), ("light.vzor_strop", None, {"supported_color_modes": ["onoff"]}),
                   ("media_player.vzor_spalna", "speaker"), ("binary_sensor.vzor_pohyb_spalna", "motion")],
        "Obývacia izba": [("light.vzor_obyvacka", None, JAS), ("media_player.vzor_obyvacka", "speaker"),
                          ("media_player.vzor_tv", "tv"), ("climate.vzor_hlavica",)],
        "Horná chodba": [("light.vzor_chodba",), ("binary_sensor.vzor_pohyb_chodba", "occupancy"),
                         ("sensor.vzor_jas", "illuminance")],
        "Predsieň": [("light.vzor_predsien",)],
        "Kúpeľňa": [("sensor.vzor_zasuvka_pracka_odber", "power", {"unit_of_measurement": "W"}), ("vacuum.vzor_vysavac",),
                     ("sensor.vzor_vlhkost", "humidity"), ("fan.vzor_vetrak",)],
        "Kuchyňa": [("sensor.vzor_mraznicka_teplota", "temperature"), ("sensor.vzor_mraznicka_cielova_teplota", "temperature"),
                    ("binary_sensor.vzor_voda", "moisture")],
        "Záhrada": [("valve.vzor_zahon", "water", {"friendly_name": "Predný záhon"}), ("camera.vzor_dvor",),
                    ("camera.vzor_dvor_maly",), ("binary_sensor.vzor_dazdovy_snimac", "moisture")],
    }, [{"entity_id": "person.vzor_jana"}, {"entity_id": "device_tracker.vzor_mobil", "device_id": "z1"},
        {"entity_id": "notify.vzor_mobil", "platform": "mobile_app", "device_id": "z1"},
        {"entity_id": "notify.vzor_stary_tablet", "platform": "mobile_app", "device_id": "z2"},
        {"entity_id": "weather.vzor_pocasie"}, {"entity_id": "calendar.vzor_rodina"},
        {"entity_id": "calendar.vzor_sviatky", "platform": "holiday"}],
        [{"entity_id": "person.vzor_jana",
          "attributes": {"friendly_name": "Jana", "device_trackers": ["device_tracker.vzor_mobil"]}},
         {"entity_id": "calendar.vzor_rodina", "attributes": {"friendly_name": "Rodina"}}])


def test_novy_dom_ma_od_prveho_dna_zapnute_co_vie_a_vie_na_to_zariadenia(tmp_path):
    n = navrh(plny_dom())
    assert {m for m, v in n["domacnost"]["moduly"].items() if v} == {
        "hlas", "svetla", "kurenie", "siet", "dohlad", "rano_vecer", "odchod", "pamat", "samokontrola", "budik", "hudba", "tv",
        "nakup", "casovac", "spotrebice", "vzduch", "otazky"}
    izby ={"svetla.spalna", "svetla.obyvacia_izba", "svetla.horna_chodba", "svetla.predsien"}
    assert {k: v for k, v in n["roly"].items() if k not in izby and not k.startswith("termostat.")} == {
        "oznamenia.telefony": ["notify.vzor_mobil"], "tv.televizory": ["media_player.vzor_tv"],
        "svetla.pohyb_horna_chodba": ["binary_sensor.vzor_pohyb_chodba"], "svetla.jas_horna_chodba": "sensor.vzor_jas",
        "svetla.prichod": ["light.vzor_predsien"], "chladenie.mraznicka": ["sensor.vzor_mraznicka_teplota"],
        "pocasie.domov": "weather.vzor_pocasie", "pocasie.dazd": ["binary_sensor.vzor_dazdovy_snimac"],
        "budik.reproduktor": ["media_player.vzor_spalna"], "budik.svetlo": ["light.vzor_lampa"],
        "kamery.zoznam": ["camera.vzor_dvor", "camera.vzor_dvor_maly"], "zavlaha.okruhy": ["valve.vzor_zahon"],
        "zavlaha.pocasie": "weather.vzor_pocasie", "spotrebice.pracka": "sensor.vzor_zasuvka_pracka_odber",
        "spotrebice.vysavac": "vacuum.vzor_vysavac", "vzduch.ventilator_kupelna": "fan.vzor_vetrak"}
    assert "svetla.pohyb_spalna" not in n["roly"]                       # kto spí alebo číta, tomu svetlo nezhasne
    assert {"kamery", "zavlaha", "kalendar", "svetla-pohyb"} <= idcka(n) and "budik" not in idcka(n)
    text = {o["id"]: o["otazka"] for o in n["otazky"]}
    assert "Predný záhon" in text["zavlaha"] and "Rodina" in text["kalendar"] and "sviatky" not in text["kalendar"]
    # Každú rolu, ktorú návrh vyplní, niektorý modul číta, a zapnutým modulom nič nechýba.
    n["domacnost"]["osoby"][0]["rola"] = "vlastnik"
    n["domacnost"]["moduly"].update(kamery=True, zavlaha=True)
    knp.zapis_navrh(tmp_path, n)
    profil, moduly = kd.nacitaj(tmp_path), km.nacitaj_moduly()
    znama = {meno: r for m in moduly.values() for r, meno in km.roly_modulu(m, profil)}
    assert [r for r in n["roly"] if r not in znama and not r.startswith("termostat.")] == []
    plan = km.rozvrh(profil, moduly)
    assert not plan.caka and not plan.chyba and {"budik", "kamery", "zavlaha", "dohlad"} <= set(plan.nasadit)


def test_prazdny_dom_ma_len_co_zariadenia_nepotrebuje():
    n = navrh(dom({"Obývačka": []}))
    assert {m for m, v in n["domacnost"]["moduly"].items() if v} == {"hlas", "siet", "dohlad", "rano_vecer", "odchod", "pamat",
                                                                     "samokontrola", "nakup", "casovac", "vzduch",
                                                                     "otazky"}
    assert n["roly"] == {} and idcka(n) == {"nazov-domacnosti", "meno-asistentky"}


def prijmi(cesta, n, **moduly):
    """Človek návrh prijal: vlastník je určený a otázky zmizli."""
    n["domacnost"]["osoby"] = n["domacnost"]["osoby"] or [{"id": "jana", "meno": "Jana", "oslovenie": "Jana", "rola": "dospely",
                                                           "pritomnost": None}]
    n["domacnost"]["osoby"][0]["rola"] = "vlastnik"
    n["domacnost"]["moduly"].update(moduly)
    (cesta / "otazky.json").write_text("[]", encoding="utf-8")
    knp.zapis_navrh(cesta, n)
    (cesta / "otazky.json").unlink()
    return kd.nacitaj(cesta)


def test_beziacemu_domu_sa_nic_nezapne_a_co_vypol_ostane_vypnute(tmp_path):
    """Dom z vydania, ktoré tieto moduly nechávalo vypnuté a rolám nerozumelo."""
    n = navrh(plny_dom())
    for rola in [r for r in n["roly"] if r.startswith(tuple(knp.NAJDENE)) or r.startswith(("kamery.", "zavlaha."))]:
        del n["roly"][rola]
    stare = dict.fromkeys(("dohlad", "rano_vecer", "odchod", "pamat", "budik", "hudba", "tv"), False)
    prijmi(tmp_path, n, **stare)
    dom_json = json.loads((tmp_path / "domacnost.json").read_text(encoding="utf-8"))
    del dom_json["moduly"]["dohlad"]                                    # profil staršieho vydania modul ani nepoznal
    (tmp_path / "domacnost.json").write_text(json.dumps(dom_json), encoding="utf-8")
    n = navrh(plny_dom(), existujuci=tmp_path)
    assert {m: n["domacnost"]["moduly"][m] for m in stare} == stare
    # Ponúkne sa len to, čo potrebuje modul, ktorý v dome beží, a vždy s otázkou.
    assert not {"budik.reproduktor", "chladenie.mraznicka", "svetla.prichod", "pocasie.domov"} & set(n["roly"])
    assert {"oznamenia.telefony", "svetla.pohyb_horna_chodba"} <= set(n["roly"])
    assert idcka(n) == {"novinky", "kamery", "zavlaha"}
    text = next(o["otazka"] for o in n["otazky"] if o["id"] == "novinky")
    assert "správy do telefónov" in text and "chodbe" in text and "budík" not in text
    prijmi(tmp_path, n)                                                 # prijaté, aj s kamerami a závlahou, ktoré nechcel
    dalsi = navrh(plny_dom(), existujuci=tmp_path)
    assert not dalsi["otazky"] and dalsi["roly"] == json.loads((tmp_path / "roly.json").read_text(encoding="utf-8"))


def test_modul_ktory_profil_nepozna_sa_beziacemu_domu_raz_ponukne(tmp_path):
    prijmi(tmp_path, navrh(dom({"Spálňa": []})))
    subor = tmp_path / "domacnost.json"
    dom_json = json.loads(subor.read_text(encoding="utf-8"))
    del dom_json["moduly"]["nakup"], dom_json["moduly"]["casovac"]                      # profil staršieho vydania
    subor.write_text(json.dumps(dom_json), encoding="utf-8")
    assert not kd.nacitaj(tmp_path).modul("nakup")                                      # aktualizácia sama nič nezapne
    n = navrh(dom({"Spálňa": []}), existujuci=tmp_path)
    assert idcka(n) == {"novinky"} and "nákupný zoznam, minútky" in n["otazky"][0]["otazka"]
    prijmi(tmp_path, n, casovac=False)                                                  # minútky nechcel, druhýkrát sa neponúkajú
    n = navrh(dom({"Spálňa": []}), existujuci=tmp_path)
    assert n["domacnost"]["moduly"]["nakup"] and not n["domacnost"]["moduly"]["casovac"] and not n["otazky"]


def test_odpovede_na_otazky_sa_beziacemu_domu_len_ponuknu(tmp_path):
    prijmi(tmp_path, navrh(dom({"Spálňa": []})))
    subor = tmp_path / "domacnost.json"
    dom_json = json.loads(subor.read_text(encoding="utf-8"))
    del dom_json["moduly"]["otazky"]                                                    # profil staršieho vydania
    subor.write_text(json.dumps(dom_json), encoding="utf-8")
    assert not kd.nacitaj(tmp_path).modul("otazky")
    n = navrh(dom({"Spálňa": []}), existujuci=tmp_path)
    assert idcka(n) == {"novinky"} and "odpovede na bežné otázky" in n["otazky"][0]["otazka"]


@pytest.mark.parametrize("suhlas", [None, False, True])
def test_prosba_o_pomoc_az_po_suhlase(tmp_path, suhlas):
    from rd import suhlasy

    n = navrh(dom({"Spálňa": []}))
    assert n["domacnost"]["moduly"]["prosba"] is False
    assert "prítomnosti" in suhlasy.otazky()["prosba"]
    prijmi(tmp_path, n)
    subor = tmp_path / "domacnost.json"
    dom_json = json.loads(subor.read_text(encoding="utf-8"))
    del dom_json["moduly"]["prosba"]
    subor.write_text(json.dumps(dom_json), encoding="utf-8")
    n = navrh(dom({"Spálňa": []}), existujuci=tmp_path)
    assert not n["domacnost"]["moduly"]["prosba"] and not n["otazky"]
    dom_json["moduly"]["prosba"] = True
    dom_json["suhlasy"] = {"prosba": suhlas}
    subor.write_text(json.dumps(dom_json), encoding="utf-8")
    assert kd.nacitaj(tmp_path).modul("prosba") is (suhlas is True)


def test_prvy_reproduktor_a_televizor_po_prijati_profilu_ponuknu_budik_hudbu_a_tv(tmp_path):
    prijmi(tmp_path, navrh(dom({"Spálňa": []})))
    izba = {"Spálňa": [("media_player.vzor_spalna", "speaker"), ("media_player.vzor_tv", "tv")]}
    n = navrh(dom(izba), existujuci=tmp_path)
    assert all(n["domacnost"]["moduly"][m] for m in ("budik", "hudba", "tv")) and n["domacnost"]["moduly"]["svetla"] is False
    assert n["roly"] == {"budik.reproduktor": ["media_player.vzor_spalna"], "tv.televizory": ["media_player.vzor_tv"]}
    assert idcka(n) == {"novinky"} and "televízor, budík, hudba" in n["otazky"][0]["otazka"]
    prijmi(tmp_path, n, budik=False)                                    # budík nechcel, druhýkrát sa neponúka
    n = navrh(dom(izba), existujuci=tmp_path)
    assert n["domacnost"]["moduly"]["budik"] is False and not n["otazky"]


def test_spotrebice_podla_mena_a_stavu(tmp_path):
    w = {"unit_of_measurement": "W"}
    izba = {"Práčovňa": [("sensor.vzor_pracka_odber", "power", w), ("sensor.vzor_pracka_operation_state", "enum"),
                         ("sensor.vzor_susicka_na_vlasy", "power", w), ("sensor.vzor_dishwasher_power", "power", w),
                         ("sensor.vzor_pracovna_zasuvka", "power", w), ("sensor.vzor_susicka_spotreba", "energy")],
            "Chodba": [("binary_sensor.vzor_zasobnik", None, {"friendly_name": "Vysávač Plný zásobník"})]}
    e = [{"entity_id": x, "device_id": z} for x, z in (
        ("vacuum.vzor_robot", "r"), ("binary_sensor.vzor_robot_bin_full", "r"), ("binary_sensor.vzor_robot_mop", "r"),
        ("binary_sensor.vzor_dvierka", "u"), ("sensor.vzor_stav", "u"))]
    e[-1]["translation_key"] = "status"
    zariadenia = [{"id": "r", "name": "Robot"}, {"id": "u", "name": "Washer Dryer"}]
    s = [{"entity_id": "binary_sensor.vzor_dvierka", "attributes": {"device_class": "door"}},
         {"entity_id": "sensor.vzor_stav", "attributes": {"device_class": "enum"}}]
    roly = {"spotrebice.pracka": "sensor.vzor_pracka_operation_state", "spotrebice.umyvacka": "sensor.vzor_dishwasher_power",
            "spotrebice.vysavac": "vacuum.vzor_robot", "spotrebice.vysavac_kos": "binary_sensor.vzor_robot_bin_full"}
    assert navrh(dom(izba, e[:3], s, zariadenia))["roly"] == roly
    # Práčka so sušičkou je jeden prístroj a jej dvierka sa poznajú podľa neho.
    assert navrh(dom({"Kúpeľňa": []}, e[3:], s, zariadenia))["roly"] == {"spotrebice.pracka": "sensor.vzor_stav",
                                                                        "spotrebice.pracka_dvere": "binary_sensor.vzor_dvierka",
                                                                        "dom.nehlasit": ["binary_sensor.vzor_dvierka"]}
    # Bežiacemu domu sa s prvým spotrebičom raz ponúknu. Čo nechcel, ostane vypnuté.
    prijmi(tmp_path, navrh(dom({"Kúpeľňa": []})))
    n = navrh(dom(izba, e[:3], s, zariadenia), existujuci=tmp_path)
    assert n["domacnost"]["moduly"]["spotrebice"] and n["roly"] == roly
    assert "spotrebiče a vysávač. Súhlasíte?" in next(o["otazka"] for o in n["otazky"] if o["id"] == "novinky")
    prijmi(tmp_path, n, spotrebice=False)
    n = navrh(dom(izba, e[:3], s, zariadenia), existujuci=tmp_path)
    assert n["domacnost"]["moduly"]["spotrebice"] is False and not n["otazky"]


def test_ventilator_a_cisticka_podla_miestnosti_a_mena(tmp_path):
    izby = {"Kúpeľňa": [("switch.vzor_zasuvka", "outlet"), ("switch.vzor_vetrak", None, {"friendly_name": "Vetrák"})],
            "WC hore": [("fan.vzor_wc",), ("switch.vzor_ventilator_wc",)], "Obývačka": [("fan.vzor_stropny",)],
            "Spálňa": [("fan.vzor_air_purifier",), ("switch.vzor_ventilator_spalna",)]}
    # Čistička, ktorá to v mene nemá, sa spozná podľa vlastného snímača prachu.
    e = [{"entity_id": x, "device_id": "d"} for x in ("sensor.vzor_dyson_prach", "fan.vzor_dyson")]
    s = [{"entity_id": "sensor.vzor_dyson_prach", "attributes": {"device_class": "pm25"}}]
    n = navrh(dom(izby, e, s, [{"id": "d", "name": "Vzor"}]))
    assert {k: v for k, v in n["roly"].items() if k.startswith("vzduch.")} == {
        "vzduch.ventilator_kupelna": "switch.vzor_vetrak", "vzduch.ventilator_wc_hore": "fan.vzor_wc",
        "vzduch.cisticky": ["fan.vzor_air_purifier", "fan.vzor_dyson"]}
    # Zásuvka v kúpeľni, o ktorej nič nevie, sa nepoužije.
    assert not [r for r in navrh(dom({"Kúpeľňa": izby["Kúpeľňa"][:1]}))["roly"] if r.startswith("vzduch.")]
    # Bežiacemu domu sa vzduch ponúkne raz, a len keď ho má čím zmerať.
    prijmi(tmp_path, navrh(dom({"Spálňa": []})))
    subor = tmp_path / "domacnost.json"
    dom_json = json.loads(subor.read_text(encoding="utf-8"))
    del dom_json["moduly"]["vzduch"]
    subor.write_text(json.dumps(dom_json), encoding="utf-8")
    assert not navrh(dom({"Spálňa": []}), existujuci=tmp_path)["otazky"]
    n = navrh(dom({"Spálňa": [("sensor.vzor_vlhkost", "humidity")]}), existujuci=tmp_path)
    assert n["domacnost"]["moduly"]["vzduch"] and "vlhkosť a vzduch" in n["otazky"][0]["otazka"]


def test_reproduktor_na_budenie_a_svitanie_podla_izby():
    def izby(*mena):
        return {m: [(f"media_player.vzor_{i}", "speaker"), (f"light.vzor_{i}", None, JAS)] for i, m in enumerate(mena)}
    # Spálňa je prvá, budí sa aj v detskej. Obývacia ani pracovná izba na spanie nie je.
    n = navrh(dom(izby("Detská izba", "Obývacia izba", "Pracovná izba", "Spálňa", "Detská kúpeľňa")))
    assert n["roly"]["budik.reproduktor"] == ["media_player.vzor_3", "media_player.vzor_0"]
    assert n["roly"]["budik.svetlo"] == ["light.vzor_3", "light.vzor_0"] and "budik" not in idcka(n)
    # Bez spálne budí izba vnútri domu, nie garáž, svetlo sa nerozsvecuje a človek sa opýta.
    n = navrh(dom(izby("Garáž", "Obývačka")))
    assert n["roly"]["budik.reproduktor"] == ["media_player.vzor_1"] and "budik.svetlo" not in n["roly"]
    o = next(o for o in n["otazky"] if o["id"] == "budik")
    assert "v obývačke" in o["otazka"] and o["navrh"] == "media_player.vzor_1"


@pytest.mark.parametrize("nazov, meno, rola", [
    ("Teplota", "Mraznička", "chladenie.mraznicka"), ("Fridge temperature", "Vzor", "chladenie.chladnicka"),
    ("Teplota mrazničky", "Chladnička s mrazničkou", "chladenie.mraznicka"), ("Teplota", "Chladnička s mrazničkou", None),
    ("Cieľová teplota mrazničky", "Vzor", None), ("Teplota", "Spálňa", None)])
def test_teplomer_v_mraznicke_a_chladnicke_podla_mena(nazov, meno, rola):
    e = {"entity_id": "sensor.vzor_t", "original_name": nazov, "device_id": "z"}
    n = navrh(dom({"Kuchyňa": []}, [e], [{"entity_id": "sensor.vzor_t", "attributes": {"device_class": "temperature"}}],
                  [{"id": "z", "name": meno, "area_id": "o0"}]))
    assert n["roly"] == ({rola: ["sensor.vzor_t"]} if rola else {})


def test_telefon_bez_osoby_sa_pouzije_len_ked_iny_nie_je():
    telefon = {"entity_id": "notify.vzor_mobil", "platform": "mobile_app", "device_id": "z1"}
    assert navrh(dom({"Izba": []}, [telefon, {"entity_id": "notify.vzor_mail", "platform": "smtp"}]))["roly"] == {
        "oznamenia.telefony": ["notify.vzor_mobil"]}


def test_co_vyzera_ako_zavlaha_a_co_nie():
    n = navrh(dom({"Kotolňa": [("valve.vzor_hlavny_uzaver", "water"), ("switch.vzor_okruh_kurenia",)],
                   "Terasa": [("switch.vzor_zavlaha_travnik",), ("switch.vzor_svetlo_zahrada",),
                              ("valve.vzor_hlavna_zavlaha", "water")]}))
    assert n["roly"]["zavlaha.okruhy"] == ["switch.vzor_zavlaha_travnik"] and n["domacnost"]["moduly"]["zavlaha"] is False
