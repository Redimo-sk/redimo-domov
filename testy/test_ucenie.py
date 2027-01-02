"""Dom sa učí z viet, ktorým nerozumel: jadro/kardea/bin/kardea_ucenie.py, modul ucenie, stránka Domov a podklady agenta.

Git a návrhy sú skutočné, Home Assistant a domácnosť vymyslené. Heslá, kódy a telefóny sa skladajú za behu."""
import dataclasses
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "jadro" / "kardea" / "bin"))
import kardea_domacnost  # noqa: E402
import kardea_navrhy as kn  # noqa: E402
import kardea_doplnok  # noqa: E402
import kardea_podklady as kp  # noqa: E402
import kardea_ucenie as ku  # noqa: E402
from test_navrhy import Ha, stav  # noqa: E402

import pomoc_moduly as p  # noqa: E402
from rd import suhlasy
from rd.kroky import k09_moduly as k09, k14_siet  # noqa: E402
from test_ha_stranka import FalosnyHa, beh, domacnost, pohlad  # noqa: E402

T = datetime(2027, 3, 3, 10).timestamp()            # streda o desiatej, cez deň
T0 = 1_800_000_000
LAMPA, GARAZ, SKRYTA = "light.vzor_lampa", "cover.vzor_garaz", "light.vzor_skryta"
VETY = ("nalej kávu", "pusti rozprávku", "kde je mačka", "zalej kvety", "upeč koláč", "zahraj sa so psom")


def profil(**zmena):
    p_ = kardea_domacnost.nacitaj(REPO / "domacnost-vzor")
    return dataclasses.replace(p_, **{"suhlasy": {"ucenie": True}, "moduly": {**p_.moduly, "ucenie": True}, **zmena})


def iso(cas):
    return datetime.fromtimestamp(cas, timezone.utc).isoformat()


# --- čo sa zapíše ----------------------------------------------------------------------------------------------------

def test_zapise_len_text_a_tu_istu_vetu_raz():
    s = ku.prazdny()
    assert ku.zapis(s, "  Nalej   kávu! ", T, "kuchyna") and not ku.zapis(s, "nalej kavu", T + 60, None)
    (v,) = s["vety"]
    assert (v["text"], v["izba"], v["pocet"], v["naposledy"]) == ("Nalej kávu!", "kuchyna", 2, T + 60)
    assert set(v) == {"cislo", "text", "izba", "prvy", "naposledy", "pocet"}          # nikdy zvuk ani kto hovoril


@pytest.mark.parametrize("veta", [
    "môj pin je " + " ".join(str(i) for i in range(4)),
    "zavolaj na " + "09" + "1" * 8,
    "číslo karty je " + "4" * 16,
    "heslo je " + "jablko",
    "napíš na x" + chr(64) + "vzor.invalid",
    "kód je " + " ".join(("jeden", "dva", "tri", "štyri")),
    "ab",
    "".join(a + str(i) for i, a in enumerate("AB-CD", 1)),
    "A" + "1B2" + "-C3" + "D4",
    "Tr" + str(0) + "ub" + str(4) + "dor" + str(3) + "!",
    "použi " + "X" + str(8) + "Y",

])
def test_heslo_kod_kartu_ani_telefon_nezapise(veta):
    s = ku.prazdny()
    assert not ku.zapis(s, veta, T, None) and s["vety"] == []


def test_najviac_dvesto_viet_a_tridsat_dni():
    s = ku.prazdny()
    ku.zapis(s, "stará veta", T - 31 * 86400, None)
    for i in range(205):
        ku.zapis(s, f"veta {'a' * (i % 50 + 1)} {'b' * (i // 50 + 1)}", T + i, None)
    assert len(s["vety"]) == ku.NAJVIAC_VIET and "stará veta" not in [v["text"] for v in s["vety"]]
    assert min(v["naposledy"] for v in s["vety"]) == T + 5                            # najstaršie odišli prvé


def test_hosta_ani_izbu_pre_hosti_nezapise():
    host = kardea_domacnost.Osoba("hostka", "Hosť", "Hosť", "host", "person.vzor_host")
    p_ = profil(osoby=(*profil().osoby, host))
    assert ku.smie_zapisat(p_, None, {"person.vzor_host": "not_home"})
    assert not ku.smie_zapisat(p_, None, {"person.vzor_host": "home"})
    hostovska = dataclasses.replace(p_.miestnosti[0], id="hostovska", nazov="Hosťovská")
    assert not ku.smie_zapisat(p_, hostovska, {})
    bez_suhlasu = dataclasses.replace(p_, moduly={**p_.moduly, "ucenie": False})
    assert not ku.smie_zapisat(bez_suhlasu, None, {})


def beh_asistentky(text, kod, cas=T + 100, satelit="assist_satellite.vzor_kuchyna"):
    odpoved = {"response_type": "error", "data": {"code": kod}} if kod else {"response_type": "action_done", "data": {}}
    return [{"type": "intent-start", "timestamp": iso(cas), "data": {"intent_input": text, "satellite_id": satelit}},
            {"type": "intent-end", "timestamp": iso(cas + 1), "data": {"intent_output": {"response": odpoved}}}, {"type": "run-end"}]


def test_nerozumela_len_ked_nevedel_dom_ani_ai():
    assert ku.nerozumela(beh_asistentky("nalej kávu", "no_intent_match"))["text"] == "nalej kávu"
    assert ku.nerozumela(beh_asistentky("zhasni", None)) is None                     # AI alebo dom odpovedali
    assert ku.nerozumela(beh_asistentky("zhasni", "unknown")) is None                # výpadok AI nie je nepochopenie


# --- ponuka správcovi ------------------------------------------------------------------------------------------------

def test_ponukne_raz_za_tyzden_cez_den_a_len_s_novou_vetou():
    s = ku.prazdny()
    for veta in VETY[:4]:
        ku.zapis(s, veta, T, None)
    assert ku.ponuka(s, T, 10, False) is None                                         # menej než päť
    ku.zapis(s, VETY[4], T, None)
    assert ku.ponuka(s, T, 10, False).startswith("Nerozumela som piatim vetám, chcete ich naučiť?")
    assert ku.ponuka(s, T, 10, False, tykanie=True).startswith("Nerozumela som piatim vetám, chceš ich naučiť?")
    assert ku.ponuka(s, T, 22, False) is None and ku.ponuka(s, T, 6, False) is None   # v noci mlčí
    assert ku.ponuka(s, T, 10, True) is None                                          # tichý režim
    ku.ponuknute(s, T)
    assert ku.ponuka(s, T + 3 * 86400, 10, False) is None                             # raz za týždeň
    assert ku.ponuka(s, T + 8 * 86400, 10, False) is None                             # na tú istú vec sa neozve znova
    ku.zapis(s, VETY[5], T + 8 * 86400, None)
    assert ku.ponuka(s, T + 8 * 86400, 10, False).startswith("Nerozumela som šiestim vetám")


# --- služba ----------------------------------------------------------------------------------------------------------

class Zasuvka:
    def __init__(self):
        self.poslane = []

    def send(self, text):
        self.poslane.append(json.loads(text))

    def posledna(self, typ, **polia):
        return [m for m in self.poslane if m["type"] == typ and all(m.get(k) == h for k, h in polia.items())][-1]


def odpovedz(sl, ws, typ, vysledok, **polia):
    sl.sprava({"id": ws.posledna(typ, **polia)["id"], "type": "result", "success": True, "result": vysledok})


def sluzba(tmp_path, monkeypatch, cas, u=None):
    monkeypatch.setattr(ku, "navrhy_modul", lambda: SimpleNamespace(Navrhy=lambda: SimpleNamespace(kde=tmp_path / "ziadne")))
    ws = Zasuvka()
    p_ = profil()
    return ku.Sluzba(ws, u or ku.Ulozisko(tmp_path / "ucenie.json"), "vzor", teraz=lambda: cas[0], profil=lambda: p_), ws


def kolo(sl, ws, behy, odpovede):
    sl.minuta()
    odpovedz(sl, ws, "get_states", [{"entity_id": ku.TICHO, "state": "off"}])
    odpovedz(sl, ws, "assist_pipeline/pipeline/list", {"pipelines": [{"id": "p"}]})
    pred = len(ws.poslane)
    odpovedz(sl, ws, "assist_pipeline/pipeline_debug/list",
             {"pipeline_runs": [{"pipeline_run_id": k, "timestamp": iso(c)} for k, c in behy.items()]})
    ziadosti = [m for m in ws.poslane[pred:] if m["type"] == "assist_pipeline/pipeline_debug/get"]
    for m in ziadosti:
        sl.sprava({"id": m["id"], "type": "result", "success": True, "result": {"events": odpovede[m["pipeline_run_id"]]}})
    return [m["pipeline_run_id"] for m in ziadosti]


def test_sluzba_zapise_vetu_ukaze_ju_a_po_restarte_ju_nezopakuje(tmp_path, monkeypatch):
    cas = [T]
    sl, ws = sluzba(tmp_path, monkeypatch, cas)
    sl.minuta()
    assert sl._u.citaj()["videne_do"] == T                                           # rozhovory spred zapnutia sa nečítajú
    cas[0] = T + 300
    heslo = "pin je " + " ".join(str(i) for i in range(4))
    behy = {"stary": T - 600, "dobry": T + 100, "rozumel": T + 110, "heslo": T + 120, "nedohovoreny": T + 290}
    odpovede = {"dobry": beh_asistentky("nalej kávu", "no_intent_match"), "rozumel": beh_asistentky("zhasni", None),
                "heslo": beh_asistentky(heslo, "no_intent_match")}
    assert kolo(sl, ws, behy, odpovede) == ["dobry", "rozumel", "heslo"]
    assert [(v["text"], v["izba"]) for v in sl._u.citaj()["vety"]] == [("nalej kávu", "kuchyna")]
    zapis = ws.posledna("fire_event")
    assert zapis["event_type"] == ku.ZAPIS and zapis["event_data"]["cakaju"] == 1
    assert zapis["event_data"] == {"cakaju": 1}
    assert "nalej" not in json.dumps(ws.poslane)
    ws2 = Zasuvka()                                                                    # reštart služby aj Home Assistanta
    sl2 = ku.Sluzba(ws2, sl._u, "vzor", teraz=lambda: T + 400, profil=lambda: sl._profil)
    odpovede["nedohovoreny"] = beh_asistentky("nalej kávu", "no_intent_match", cas=T + 290)
    assert kolo(sl2, ws2, behy, odpovede) == ["nedohovoreny"]                          # prečítané sa nečíta znova
    assert [v["pocet"] for v in sl._u.citaj()["vety"]] == [2] and ws2.posledna("fire_event")["event_data"]["cakaju"] == 1


def test_vypnutim_modulu_dom_vsetko_zabudne(tmp_path, monkeypatch):
    cas = [T]
    sl, ws = sluzba(tmp_path, monkeypatch, cas)
    with sl._u.uprav() as s:
        ku.zapis(s, "nalej kávu", T, None)
    vypnuty = dataclasses.replace(profil(), moduly={**profil().moduly, "ucenie": False})
    sl._nacitaj_profil = lambda: vypnuty
    sl.minuta()
    assert sl._u.citaj()["vety"] == [] and [m["type"] for m in ws.poslane] == []


def test_ucit_smie_len_spravca_a_zahodit_ide_aj_bez_navrhov(tmp_path, monkeypatch):
    cas = [T]
    sl, ws = sluzba(tmp_path, monkeypatch, cas)
    with sl._u.uprav() as s:
        ku.zapis(s, "nalej kávu", T, None)
    sl.minuta()
    odpovedz(sl, ws, "get_states", [])
    ucty = [{"id": "spravca", "group_ids": ["system-admin"]}, {"id": "dieta", "group_ids": ["system-users"]}]
    sl._odber = 123
    for kto, ostane in (("dieta", 1), ("spravca", 0)):
        d = {"cislo": 42, "kto": kto}
        sl.sprava({"type": "event", "id": 123, "event": d})
        odpovedz(sl, ws, "config/auth/list", ucty)
        data = ws.posledna(ku.FORMULAR, cislo=42)["vysledok"]
        if kto == "dieta":
            assert "vety" not in data and "nalej" not in str(data)
        else:
            assert data["vety"][0]["text"] == "nalej kávu"
        d["volba"] = {"veta": 1, "vyznam": ku.kluc_volby(ku.ZAHODIT_VOLBA)}
        sl.sprava({"type": "event", "id": 123, "event": d})
        odpovedz(sl, ws, "config/auth/list", ucty)
        assert len(sl._u.citaj()["vety"]) == ostane


# --- čo dom vie a naučenie -------------------------------------------------------------------------------------------

@pytest.fixture
def navrhy(tmp_path, monkeypatch):
    monkeypatch.setattr(kn.kardea_vetva, "ODDELENE", [])
    monkeypatch.setattr(kn, "ETC", tmp_path)
    (tmp_path / "ha_token").write_text("vzor", encoding="utf-8")
    for vola_ha in (kn.povedz_pocet, kn.zariadenia_domu):
        monkeypatch.setattr(vola_ha, "__defaults__", (Ha,))
    for zoznam in ("pristroje", "zaznamy", "zelania", "volania"):
        monkeypatch.setattr(Ha, zoznam, [])
    janina = "light.vzor_lampa_" + "jana"                                             # meno človeka zo vzorovej domácnosti
    monkeypatch.setattr(Ha, "stavy", [stav(LAMPA, "Lampa"), stav(GARAZ, "Garáž", device_class="garage"),
                                      stav(SKRYTA, "Skrytá"), stav(janina, "Lampička")])
    monkeypatch.setattr(Ha, "entity", [{"entity_id": e, "area_id": "vzor_kuchyna"} for e in (LAMPA, GARAZ, SKRYTA, janina)])
    monkeypatch.setattr(Ha, "ponuka", {LAMPA: {"conversation": True}, GARAZ: {"conversation": True},
                                       SKRYTA: {"conversation": False}, janina: {"conversation": True}})
    shutil.copytree(REPO / "domacnost-vzor", tmp_path / "profil")
    cesta = tmp_path / "profil" / "domacnost.json"
    data = json.loads(cesta.read_text())
    data["moduly"]["ucenie"] = True
    data.setdefault("suhlasy", {})["ucenie"] = True
    cesta.write_text(json.dumps(data))
    n = kn.Navrhy(tmp_path / "navrhy", tmp_path / "opt" / "doplnky", tmp_path / "profil", teraz=lambda: T0)
    n.zaloz()
    return n


def test_dom_ponukne_len_co_smie_ovladat_hlas(navrhy):
    p_ = navrhy._profil()
    dom, ponuka_hlasu = kn.zariadenia_domu(p_)
    volby = ku.moznosti(p_, dom, ponuka_hlasu, kardea_doplnok.mena_ludi(p_))
    assert [v["nazov"] for v in volby if v["druh"] != "zamer"] == [ku.ZAHODIT, "Prezývka izby: Kuchyňa", "Zapnúť: Lampa (Kuchyňa)",
                                           "Vypnúť: Lampa (Kuchyňa)", "Prezývka zariadenia: Lampa (Kuchyňa)"]


def zapisane(tmp_path, *vety):
    u = ku.Ulozisko(tmp_path / "ucenie.json")
    with u.uprav() as s:
        for veta in vety:
            ku.zapis(s, veta, T, "kuchyna")
    return u


def nauc(u, navrhy, cislo, volba):
    return ku.nauc(u, cislo, volba, navrhy._profil(), navrhy, teraz=lambda: T, pre_verziu=lambda: "2027.1.0")


ZAPNI = {"nazov": "Zapnúť: Lampa (Kuchyňa)", "druh": "povel", "akcia": "on", "entity": [LAMPA], "meno": "Lampa"}
VYPNI = {**ZAPNI, "nazov": "Vypnúť: Lampa (Kuchyňa)", "akcia": "off"}


def test_naucena_veta_je_doplnok_po_schvaleni_a_da_sa_vratit(tmp_path, navrhy):
    u = zapisane(tmp_path, "lampička svieť", "svetielko preč")
    assert "návrh č. 1" in nauc(u, navrhy, 1, ZAPNI)[0]
    n = navrhy.ukaz(1)
    assert n["stav"] == "caka" and n["sprava"] == ku.SPRAVA                          # agent nevidí vetu ani zariadenie
    assert "  Bude rozumieť vetám: „lampička svieť“." in n["popis"] and "Zapne sa doplnok naucene." in n["popis"]
    assert any(LAMPA in r and "light.turn_on" in r for r in n["popis"]) and not (navrhy.sklad / "naucene").exists()
    nauc(u, navrhy, 2, VYPNI)                                                          # druhá veta skôr, než človek rozhodol
    assert [x["stav"] for x in navrhy.nacitaj()] == ["nahradeny", "caka"] and u.citaj()["vety"] == []
    assert [(x["navrh"], x["vzor"], x["znamena"]) for x in u.citaj()["pre_siet"]] == [
        (2, "{svetlo} svieť", "zapnúť {svetlo}"), (2, "svetielko preč", "vypnúť {svetlo}")]
    navrhy.pripoj(2, navrhy.ukaz(2)["odtlacok"])
    navrhy.potvrd(2)
    doplnok = navrhy.sklad / "naucene"
    naucene = json.loads((doplnok / "naucene.json").read_text(encoding="utf-8"))
    assert [(x["id"], x["vety"], x["akcia"]) for x in naucene["vety"]] == [
        ("V1", ["lampička svieť"], "on"), ("V2", ["svetielko preč"], "off")]
    assert (doplnok / ".od-agenta").is_file() and navrhy._profil().modul("doplnok_naucene")      # povely idú cez strážcu
    balik = (doplnok / "balicek.yaml.tpl").read_text(encoding="utf-8")
    assert "Zapla som" in balik and "Nepodarilo sa vypnúť" in balik and "wait_template" in balik
    navrhy.vrat(2)
    assert not [c for c in doplnok.rglob("*") if c.is_file()]


def test_veta_ktora_by_sa_bila_s_inou_alebo_siahla_na_branu_sa_nenauci(tmp_path, navrhy):
    u = zapisane(tmp_path, "čo navrhol agent", "garáž hore")
    with pytest.raises(ku.ChybaUcenia, match="naučiť nedá"):
        nauc(u, navrhy, 1, ZAPNI)                                                      # na ňu odpovedá modul agenti
    brana = {"nazov": "Otvoriť: Garáž", "druh": "povel", "akcia": "open", "entity": [GARAZ], "meno": "Garáž"}
    with pytest.raises(ku.ChybaUcenia, match="naučiť nedá"):
        nauc(u, navrhy, 2, brana)                                                      # aj keby voľbu niekto podstrčil
    assert len(u.citaj()["vety"]) == 2 and navrhy.nacitaj() == [] and u.citaj()["pre_siet"] == []


def test_prezyvka_izby_a_zariadenia():
    izba = {"druh": "izba", "entity": [LAMPA]}
    nove = ku.pridaj({"verzia": 1, "vety": []}, "Rozsvieť v obýváku", izba, "2027-03-03")
    assert [(x["vety"], x["akcia"]) for x in nove["vety"]] == [
        (["(rozsvieť|zasvieť|zapni svetlo|zapni svetlá) [v|vo|na] obýváku"], "on"),
        (["(zhasni|vypni svetlo|vypni svetlá) [v|vo|na] obýváku"], "off")]
    roleta = ku.pridaj(nove, "stiahni žalúzie", {"druh": "zariadenie", "entity": ["cover.vzor_roleta"]}, "2027-03-03")
    assert [x["id"] for x in roleta["vety"]] == ["V1", "V2", "V3", "V4"] and roleta["vety"][2]["akcia"] == "open"
    assert ku._priklad(roleta["vety"][3]["vety"][0]) == "zatvor žalúzie"
    with pytest.raises(ku.ChybaUcenia, match="už dom pozná"):
        ku.pridaj(roleta, "zatvor žalúzie", {"druh": "zariadenie", "entity": ["cover.vzor_roleta"]}, "2027-03-03")
    with pytest.raises(ku.ChybaUcenia, match="prezývka"):
        ku.prezyvka("zapni", False)


# --- ostatné domy ----------------------------------------------------------------------------------------------------

def test_vzor_bez_mien_izieb_a_prezyvok():
    p_ = profil()
    kavovar = {"druh": "povel", "akcia": "on", "entity": ["switch.vzor_kavovar"], "meno": "Kávovar"}
    assert ku.vzor("nalej kávu", kavovar, p_) == {"vzor": "nalej {spotrebič}", "znamena": "zapnúť {spotrebič}"}
    meno = "Jane"                                                                      # osoba zo vzorovej domácnosti
    assert ku.vzor(f"nalej {meno} kávu v kuchyni", kavovar, p_)["vzor"] == "nalej {osoba} {spotrebič} v {izba}"
    assert ku.vzor("kávovar", kavovar, p_) is None                                    # nič všeobecné neostalo
    assert ku.vzor("stiahni žalúzie", {"druh": "zariadenie", "entity": ["cover.vzor_roleta"]}, p_) is None


def test_vzor_ide_do_siete_az_po_schvaleni_a_ked_siet_bezi():
    s = {**ku.prazdny(), "pre_siet": [{"navrh": 2, "vzor": "nalej {spotrebič}", "znamena": "zapnúť {spotrebič}",
                                       "stav": "caka_na_navrh"},
                                      {"navrh": 3, "vzor": "uvar čaj", "znamena": "zapnúť {spotrebič}", "stav": "caka_na_navrh"}]}
    poslane = []

    def pero(polia):
        poslane.append(polia)
        return 0, "Zápis 7 čaká na človeka."
    assert ku.do_siete(s, {2: "caka", 3: "caka"}, pero) == [] and poslane == []        # človek ešte nerozhodol
    assert ku.do_siete(s, {2: "schvaleny", 3: "zamietnuty"}, lambda polia: (None, "")) == []      # sieť nebeží, čaká
    assert [x["stav"] for x in s["pre_siet"]] == ["pripraveny"]
    assert ku.do_siete(s, {2: "schvaleny"}, pero) == ["Vzor naučenej vety pre ostatné domy čaká na vaše schválenie. Zápis 7 čaká "
                                                      "na človeka."]
    assert s["pre_siet"] == [] and poslane[0]["druh"] == "poznatok" and poslane[0]["modul"] == "ucenie"
    assert set(poslane[0]) == {"druh", "nadpis", "modul", "text", "komu_pomoze"} and len(poslane[0]["nadpis"]) <= 120
    assert ku.SPUSTAC_PERA == k14_siet.SPUSTAC_PERA and ku.PERO == k14_siet.PERO


# --- agent domácnosti ------------------------------------------------------------------------------------------------

def test_agent_dostane_vety_len_so_suhlasom_a_bez_mien(tmp_path):
    u = zapisane(tmp_path, "nalej kávu", "zavolaj " + "Janu")
    with u.uprav() as s:
        ku.zapis(s, "nalej kávu", T + 1, None)
    bez = profil()
    assert kp.nerozumene(bez, kardea_doplnok.mena_ludi(bez), u) == (None, [])
    so = profil(suhlasy={"ucenie_agent": True, "ucenie": True})
    vety, _ = kp.nerozumene(so, kardea_doplnok.mena_ludi(so), u, lambda: T + 1)
    assert vety["vety"] == [{"veta": "nalej kávu", "pocet": 2}] and vety["vynechane"] == 1
    assert "izba" not in json.dumps(vety) and "kuchyna" not in json.dumps(vety)


# --- Home Assistant ------------------------------------------------------------------------------------------------

def test_modul_povie_iba_pocet():
    d = p.Dom(profil(), moduly=("hlas", "ucenie"))
    assert d.povedz("RedimoDomovUcenieKolko") == "Zoznam viet, ktorým som nerozumela, sa mi neozýva."
    d._udalost(ku.ZAPIS, {"cakaju": 3})
    d._bez()
    assert d.povedz("RedimoDomovUcenieKolko").startswith("Vety, ktorým som nerozumela, mám zapísané: tri vety.")
    balik = (REPO / "jadro/moduly/ucenie/balicek.yaml.tpl").read_text()
    assert "input_select" not in balik and "attributes:" not in balik


class SoSpravcami(FalosnyHa):
    async def zavolaj(self, typ, **p_):
        if typ == "config/auth/list":
            return [{"id": "spravca", "group_ids": ["system-admin"]}, {"id": "dieta", "group_ids": ["system-users"]},
                    {"id": "doplnok", "group_ids": ["system-admin"], "system_generated": True}]
        return await super().zavolaj(typ, **p_)


def test_stranka_ukaze_vety_len_spravcom(tmp_path):
    stavy, oblasti = domacnost()
    ha = SoSpravcami(stavy, oblasti)
    kod, z = beh(ha, tmp_path, profil())
    assert kod == 0, z
    (oddiel,) = [o for o in pohlad(ha, "nastavenia")["sections"] if o["cards"][0]["heading"] == "Učenie z viet"]
    assert oddiel["visibility"] == [{"condition": "user", "users": ["spravca"]}]
    karty = oddiel["cards"][1:]
    assert [k["type"] for k in karty] == ["markdown", "custom:redimo-ucenie"]


def test_suhlasy_a_sluzba(tmp_path, monkeypatch):
    assert {"ucenie", "ucenie_agent"} <= suhlasy.otazky().keys()
    assert not profil(suhlasy={}).modul("ucenie")
    assert not profil(suhlasy={"ucenie": False}).modul("ucenie")
    assert "kardea_ucenie.py" in k09.PROGRAMY
    dane = {"moduly": {"ucenie": True}, "suhlasy": {}}
    monkeypatch.setattr(k09, "nacitaj_profil", lambda s: dane)

    class Stroj:
        stav = {"is-enabled": "disabled", "is-active": "inactive"}
        prikazy = []

        def spusti(self, prikaz, **volby):
            if volby.get("cita"):
                return SimpleNamespace(text=self.stav.get(prikaz[1], ""), kod=1)
            self.prikazy.append(prikaz)
            if prikaz[1] == "enable":
                self.stav["is-enabled"] = "enabled"
            if prikaz[1] == "restart":
                self.stav["is-active"] = "active"

        def citaj(self, cesta):
            return (tmp_path / Path(cesta).name).read_bytes() if (tmp_path / Path(cesta).name).exists() else b""

        def zapis(self, cesta, obsah, **volby):
            (tmp_path / Path(cesta).name).write_bytes(obsah)

    s = Stroj()
    krok = k09.KROK
    krok._nastav_ucenie(s, False)
    assert not s.prikazy
    dane["suhlasy"]["ucenie"] = True
    assert not krok._over_ucenie(s)[0].ok
    krok._nastav_ucenie(s, False)
    krok._nastav_ucenie(s, False)
    assert krok._over_ucenie(s)[0].ok
    assert [p[1] for p in s.prikazy] == ["daemon-reload", "enable", "restart"]
    assert "kardea_ucenie.py sluzba" in (tmp_path / k09.UCENIE).read_text()
    dane["suhlasy"]["ucenie"] = False
    krok._nastav_ucenie(s, False)
    assert s.prikazy[-1] == ["systemctl", "disable", "--now", k09.UCENIE]


def test_uprace_aj_bez_novej_vety_a_pred_exportom(tmp_path, monkeypatch):
    cas = [T + 30 * 86400]
    u = zapisane(tmp_path, *VETY)
    sl, ws = sluzba(tmp_path, monkeypatch, cas, u)
    sl.minuta()
    odpovedz(sl, ws, "get_states", [])
    assert not u.citaj()["vety"] and ws.posledna("fire_event")["event_data"] == {"cakaju": 0}
    assert not any(m.get("domain") == "persistent_notification" for m in ws.poslane)
    u = zapisane(tmp_path, *VETY)
    so = profil(suhlasy={"ucenie": True, "ucenie_agent": True})
    assert not kp.nerozumene(so, set(), u, lambda: cas[0])[0]["vety"]
    assert not u.citaj()["vety"]


@pytest.mark.parametrize("uspech", [True, False])
def test_nedokonceny_alebo_odmietnuty_beh_skusi_znova_aj_po_novsom(tmp_path, monkeypatch, uspech):
    cas = [T]
    sl, ws = sluzba(tmp_path, monkeypatch, cas)
    sl.minuta()
    cas[0] += 300
    behy = {"pipeline_runs": [{"pipeline_run_id": k, "timestamp": iso(T + i)} for i, k in enumerate(("a", "b"), 1)]}
    sl._rozhovory("p", behy)
    typ = "assist_pipeline/pipeline_debug/get"
    odpovedz(sl, ws, typ, {"events": beh_asistentky(VETY[1], "no_intent_match")}, pipeline_run_id="b")
    sl.sprava({"id": ws.posledna(typ, pipeline_run_id="a")["id"], "type": "result", "success": uspech,
               "result": {"events": beh_asistentky(VETY[0], "no_intent_match")[:-1]}})
    sl._rozhovory("p", behy)
    assert [m["pipeline_run_id"] for m in ws.poslane if m["type"] == typ] == ["a", "b", "a"]
    odpovedz(sl, ws, typ, {"events": beh_asistentky(VETY[0], "no_intent_match")}, pipeline_run_id="a")
    assert {v["text"] for v in sl._u.citaj()["vety"]} == set(VETY[:2])


def test_pero_po_chybe_zopakuje_len_nepotvrdene():
    s = ku.prazdny()
    s["pre_siet"] = [{"navrh": 8, "stav": "caka_na_navrh", "vzor": "zasvieť", "znamena": "zapnúť {svetlo}"}]
    ku.do_siete(s, {8: "schvaleny"}, lambda p: (1, "chyba"))
    assert len(s["pre_siet"]) == 1
    ku.do_siete(s, {8: "schvaleny"}, lambda p: (0, "prijaté"))
    assert not s["pre_siet"]


def test_vybery_spravcov_sa_nepomiesaju(tmp_path, monkeypatch):
    u = zapisane(tmp_path, *VETY[:2])
    sl, ws = sluzba(tmp_path, monkeypatch, [T], u)
    sl._odber = 100
    ucty = [{"id": x, "group_ids": ["system-admin"]} for x in ("a", "b")]
    for i, ucet in enumerate(ucty, 1):
        vyznam = ku.kluc_volby(ku.ZAHODIT_VOLBA if i == 1 else ZAPNI)
        sl.sprava({"id": 100, "type": "event", "event": {"kto": ucet["id"], "cislo": i,
                                                         "volba": {"veta": i, "vyznam": vyznam}}})
    for m in reversed(ws.poslane[:]):
        sl.sprava({"id": m["id"], "type": "result", "success": True, "result": ucty})
    assert [v["cislo"] for v in u.citaj()["vety"]] == [2]
    assert "zmenila" in ws.posledna(ku.FORMULAR, cislo=2)["vysledok"]["sprava"]
    assert "zabudla" in ws.posledna(ku.FORMULAR, cislo=1)["vysledok"]["sprava"]


def test_katalog_nasadenych_zamerov_s_parametrami(tmp_path, navrhy):
    km = ku.km
    prof = navrhy._profil()
    volby = ku.moznosti(prof, *kn.zariadenia_domu(prof), set())
    u = zapisane(tmp_path, "mliečna zásoba došla", "stopni mi varenie vajec")
    for i, (zamer, hodnoty) in enumerate((("RedimoDomovNakupPridaj", {"veci": "mlieko"}),
                                          ("RedimoDomovCasovacNastav", {"minuty": 300})), 1):
        vyber = next(v for v in volby if v.get("zamer") == zamer and v["hodnoty"] == hodnoty)
        nauc(u, navrhy, i, vyber)
        assert any(vyber["nazov"] in r for r in navrhy.ukaz(i)["popis"])
    assert not (navrhy.sklad / "naucene").exists()
    navrhy.pripoj(2, navrhy.ukaz(2)["odtlacok"])
    navrhy.potvrd(2)
    modul = km.nacitaj_modul(navrhy.sklad / "naucene", id_="doplnok_naucene")
    moduly = km.nacitaj_moduly()
    subory, _ = km.vypln_modul(modul, navrhy._profil(), ("hlas", "nakup", "casovac"), moduly=moduly)
    zamery = yaml.safe_load(subory[km.cesty(modul.id)["vety"]])["intents"]
    assert zamery["RedimoDomovNakupPridaj"]["data"][0]["slots"] == {"veci": "mlieko"}
    assert zamery["RedimoDomovCasovacNastav"]["data"][0]["slots"] == {"minuty": 300}
    assert not list(km.katalog(moduly, ("kurenie", "kamery", "hlas")))
