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


def navrh(udaje=None, existujuci=None):
    if udaje is None:
        udaje = falosne_udaje()
    return knp.navrh_z_udajov(*udaje, existujuci=existujuci,
                              ha_adresa="http://192.0.2.10:8123")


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
    assert n["roly"]["pocasie.hlavne"] == "weather." + vzor("pocasie")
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


def test_existujuci_profil_nic_neprepise(tmp_path):
    prvy = tmp_path / "prvy"
    knp.zapis_navrh(prvy, navrh())
    # človek niečo potvrdil a zmenil: vlastník + vlastný názov miestnosti
    dom = json.loads((prvy / "domacnost.json").read_text(encoding="utf-8"))
    dom["osoby"][0]["rola"] = "vlastnik"
    (prvy / "domacnost.json").write_text(json.dumps(dom, ensure_ascii=False),
                                          encoding="utf-8")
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
    assert [o["id"] for o in n["otazky"]][:3] == ["vlastnik", "nazov-domacnosti", "citlive"]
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


def test_dve_jednotky_v_potvrdenej_miestnosti_su_otazka(tmp_path):
    knp.zapis_navrh(tmp_path, navrh(bez_jednotiek("assist_satellite.")))
    n = navrh(s_entitami(DRUHA_JEDNOTKA), existujuci=tmp_path)
    assert any(o["id"] == "satelit-obyvacka" for o in n["otazky"])
