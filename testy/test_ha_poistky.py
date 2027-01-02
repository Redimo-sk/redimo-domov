"""Citlivé zariadenia mimo dosahu hlasu; falošný Home Assistant sa správa podľa exposed_entities.py."""
import asyncio
import copy
import json
import sys
from pathlib import Path
from types import MappingProxyType

import pytest
import yaml

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_domacnost  # noqa: E402
import kardea_ha_poistky as p  # noqa: E402

from rd import kroky as K  # noqa: E402
from rd.kroky import k08_hlas as k08  # noqa: E402
from rd.stroj import ChybaPrikazu, Stroj, Vystup  # noqa: E402

PROFIL = kardea_domacnost.nacitaj(KOREN / "domacnost-vzor")
ZNAMI = ("cloud.alexa", "cloud.google_assistant", "conversation")
SAMY = {"climate", "cover", "fan", "humidifier", "light", "media_player", "scene", "switch", "todo", "vacuum",
        "water_heater"}                                                              # DEFAULT_EXPOSED_DOMAINS


CLENOVIA = {"zalozena": True, "spojeny": True, "clenov": 2, "ucet": True, "potvrdi": True, "spravcovia_navyse": []}
STRAZ = {"straz": True, "ziadosti": True, "obchadzky": [], "potvrdia": ["Jana"], "nepotvrdia": [], "tlacidlo": False,
         "zle_tlacidla": [], "spustace": [], "spustace_neiste": []}


class FalosnyHa:
    def __init__(self):
        self.stav, self.zariadenia, self.entity, self.stavy = "RUNNING", [], {}, {}
        self.ulozene, self.nove, self.zmeny, self.volania = {}, {"conversation": True}, [], []
        self.skripty, self.oblasti, self.rozdelene, self.upozornenia = {}, [], {}, []
        self.straz, self.zapisy, self.jej = dict(STRAZ), [], None       # jej: čo vybavila integrácia, None príkaz nepozná

    def pridaj(self, eid, meno=None, zariadenie=None, trieda=None, rucna=None, aliasy=(None,), clenovia=None, register=True,
               atributy=None, **e):
        """Ako skutočný: o novej entite sa pre rozhovor hneď rozhodne podľa expose_new a domény."""
        if register:
            self.entity[eid] = {"id": "cislo-" + eid.replace(".", "-"), "unique_id": eid.split(".")[1],
                                "platform": eid.split(".")[0], "entity_id": eid, "device_id": zariadenie, "name": None, "original_name": meno,
                                "hidden_by": None, "disabled_by": None, "entity_category": None, **e,
                                "_viac": {"aliases": list(aliasy), "device_class": rucna, "original_device_class": trieda}}
        atributy = {**(atributy or {}), "friendly_name": meno, "device_class": rucna or trieda, "entity_id": clenovia}
        self.stavy[eid] = {"entity_id": eid, "state": "on", "attributes": {k: v for k, v in atributy.items() if v}}
        self.ulozene.setdefault(eid, {})["conversation"] = self.nove.get("conversation", False) and eid.split(".")[0] in SAMY

    def skript(self, eid, meno, *kroky):
        self.pridaj(eid, meno)
        self.ponukni(eid)
        self.skripty[eid] = {"alias": meno, "sequence": list(kroky)}

    def ponukni(self, eid, *asistenti):
        self.ulozene.setdefault(eid, {}).update({a: True for a in asistenti or ("conversation",)})

    def ponuknute(self, asistent="conversation"):
        return {eid for eid, kam in self.ulozene.items() if kam.get(asistent)}

    def __call__(self, adresa, tajomstva):
        assert adresa == PROFIL.adresa("ha")
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *chyba):
        return False

    async def zavolaj(self, typ, cas=30, **polia):
        self.volania.append(typ)
        if typ == "get_config":
            return {"state": self.stav}
        if typ == "redimo_domov/stav":
            if self.straz is None:
                raise p.ChybaHa("Unknown command.")
            return self.straz
        if typ == "redimo_domov/nove":
            if self.jej is None:
                raise p.ChybaHa("Unknown command.")
            return copy.deepcopy(self.jej)
        if typ == "get_states":
            return copy.deepcopy(list(self.stavy.values()))
        if typ == "config/device_registry/list":
            return copy.deepcopy(self.zariadenia)
        if typ == "config/entity_registry/list":
            return [{k: v for k, v in e.items() if k != "_viac"} for e in self.entity.values()]
        if typ == "config/entity_registry/get_entries":
            assert polia["entity_ids"]
            return {eid: {**self.entity[eid], **self.entity[eid]["_viac"]} if eid in self.entity else None
                    for eid in polia["entity_ids"]}
        if typ == "script/config":
            return {"config": copy.deepcopy(self.skripty.get(polia["entity_id"], {"sequence": []}))}
        if typ == "config/area_registry/list":
            return copy.deepcopy(self.oblasti)
        if typ == "config/device_registry/list_composite_splits":
            return copy.deepcopy(self.rozdelene)
        if typ == "call_service":                                                   # jediná služba, akú smie zavolať
            assert (polia["domain"], polia["service"]) == ("persistent_notification", "create")
            assert set(polia["service_data"]) == {"notification_id", "title", "message"}
            self.upozornenia.append(polia["service_data"])
            return None
        if typ == "homeassistant/expose_entity/list":
            vsetko = {eid: {a: True for a, je in kam.items() if je} for eid, kam in self.ulozene.items()}
            return {"exposed_entities": {eid: kam for eid, kam in vsetko.items() if kam}}
        if typ == "homeassistant/expose_new_entities/get":
            assert polia["assistant"] in ZNAMI
            return {"expose_new": self.nove.get(polia["assistant"], False)}
        assert typ in ("homeassistant/expose_entity", "homeassistant/expose_new_entities/set"), typ      # nič iné nemení
        self.zmeny.append(typ)
        if typ.endswith("/set"):
            assert set(polia) == {"assistant", "expose_new"} and polia["assistant"] in ZNAMI
            self.nove[polia["assistant"]] = polia["expose_new"]
            return None
        assert set(polia) == {"assistants", "entity_ids", "should_expose"} and set(polia["assistants"]) <= set(ZNAMI)
        for eid in polia["entity_ids"]:
            self.ulozene.setdefault(eid, {}).update({a: polia["should_expose"] for a in polia["assistants"]})
        return {"changed_entity_ids": polia["entity_ids"]}


def profil(*povolene, **zmeny):
    citlive = MappingProxyType({d: d in povolene for d in p.DRUHY})
    return PROFIL.__class__(**{**PROFIL.__dict__, "citlive": citlive, **zmeny})


async def zapis(ha, subory, menit):
    """Zápis súborov skúša test_ha_subory.py, tu stačí vedieť, čo a v akom poradí sa zapisuje."""
    ha.zapisy.append((menit, subory))
    return [p.zistenie("subory", True, "Súbory sú aktuálne.")]


def beh(ha, menit, *povolene, zapis=zapis, **zmeny):
    kod, z = asyncio.run(p.priprav(menit, profil(*povolene, **zmeny), "vzor", spojenie=ha, zapis=zapis))
    assert not any(eid in x["co"] + x["rada"] for x in z for eid in ha.stavy)          # ľudské mená, nie čísla entít
    return kod, {x["id"]: x for x in z}


def dom():
    """Domácnosť, v ktorej človek ponúkol hlasu aj to, čo nemal."""
    ha = FalosnyHa()
    ha.zariadenia = [{"id": "z1", "name": "Pohon", "name_by_user": None}]
    ha.pridaj("light.vzor_a", "Stropné svetlo")
    ha.pridaj("lock.vzor_a", "Vchodové dvere")
    ha.pridaj("cover.vzor_garaz", "Pohon", "z1", trieda="garage")
    ha.pridaj("button.vzor_impulz", "Pohon Impulz", "z1")
    ha.pridaj("switch.vzor_rele", "Pohon Relé", "z1")
    ha.pridaj("cover.vzor_roleta", "Roleta v kuchyni", trieda="shutter")
    ha.pridaj("alarm_control_panel.vzor_a", "Dom")
    ha.pridaj("siren.vzor_a", "Húkačka")
    ha.pridaj("camera.vzor_a", "Dvor")
    ha.pridaj("valve.vzor_a", "Voda")
    ha.pridaj("script.vzor_a", "Príchod", aliasy=[None, "Odomkni dom"])
    ha.pridaj("script.vzor_b", "Večer pri filme")
    for eid in ("lock.vzor_a", "button.vzor_impulz", "alarm_control_panel.vzor_a", "siren.vzor_a", "camera.vzor_a",
                "valve.vzor_a", "script.vzor_a", "script.vzor_b"):
        ha.ponukni(eid)
    return ha


NECITLIVE = {"light.vzor_a", "cover.vzor_roleta", "script.vzor_b"}


def test_over_vymenuje_ludskymi_menami_a_nic_nezmeni():
    ha = dom()
    kod, z = beh(ha, False)
    assert kod == 1 and ha.zmeny == []
    assert z["zamky"]["co"].endswith("ešte ponúknuté: Príchod, Vchodové dvere.")
    assert z["brany"]["co"].endswith("ešte ponúknuté: Pohon, Pohon Impulz, Pohon Relé.")
    assert "Dom, Húkačka" in z["alarm"]["co"] and "Dvor" in z["kamery"]["co"] and "Voda" in z["ventily"]["co"]
    assert not z["nove"]["ok"] and "citlive.zamky" in z["zamky"]["rada"]


def test_nastav_stiahne_citlive_ostatne_ostane_a_druhy_beh_nic_nemeni():
    ha = dom()
    kod, z = beh(ha, True)
    assert kod == 0 and all(x["ok"] for x in z.values()) and ha.ponuknute() == NECITLIVE
    ha.zmeny.clear()
    assert beh(ha, True)[0] == 0 and beh(ha, False)[0] == 0 and ha.zmeny == []


def test_hlasovi_asistenti_v_cloude():
    ha = dom()
    ha.nove["cloud.alexa"] = True
    ha.ponukni("lock.vzor_a", "cloud.alexa", "cloud.google_assistant")
    ha.ponukni("light.vzor_a", "cloud.alexa")
    ha.ulozene["lock.vzor_a"]["conversation"] = False
    assert "Vchodové dvere" in beh(ha, False)[1]["zamky"]["co"]
    assert beh(ha, True)[0] == 0
    assert ha.ponuknute("cloud.alexa") == {"light.vzor_a"} and ha.ponuknute("cloud.google_assistant") == set()
    assert not any(ha.nove.values())


def test_nove_zariadenie_sa_samo_neponukne():
    ha = dom()
    beh(ha, True)
    ha.pridaj("cover.vzor_nova", "Nová brána", trieda="gate")
    assert ha.ponuknute() == NECITLIVE and beh(ha, False)[0] == 0


def test_povolenie_znamena_len_ziadost_v_ponuke_nic_citlive_neostane():
    for povolene in (("zamky", "brany"), p.DRUHY):
        ha = dom()
        kod, z = beh(ha, False, *povolene)
        assert kod == 1 and "ešte ponúknuté: Príchod, Vchodové dvere." in z["zamky"]["co"]
        kod, z = beh(ha, True, *povolene)
        assert kod == 0 and ha.ponuknute() == NECITLIVE and z["nove"]["ok"] and not any(ha.nove.values())
        assert "po potvrdení človekom" in z["zamky"]["co"] and "Jana" in z["potvrdenie"]["co"]
    assert "nič nemení" in z["kamery"]["co"] and "po potvrdení" not in beh(dom(), True)[1]["zamky"]["co"]


# --- strážca v Home Assistante ------------------------------------------------------------------------------

def test_strazca_sa_nahra_pred_nastavenim_a_over_nic_nezapise():
    ha = dom()
    beh(ha, True, "zamky", "ohrev", brany_s_ochranou=("cover.vzor_garaz",), potvrdzuju=("peter",),
        roly={"potvrdenie.tlacidlo": "event.vzor_tlacidlo"})
    (_, kod), (_, balik) = ha.zapisy
    vydane = {c.relative_to(p.INTEGRACIA).as_posix() for c in k08.subory_strazcu(p.INTEGRACIA)}
    assert {c.removeprefix(p.KAM + "/") for c in kod} == vydane == set(p.SUBORY_INTEGRACIE)
    assert kod[p.KAM + "/straz.py"] == (p.INTEGRACIA / "straz.py").read_text("utf-8")
    assert set(balik) == {"packages/redimo_domov_straz.yaml"}
    udaje = yaml.safe_load(balik[p.BALIK])["redimo_domov"]
    assert udaje["povolene"] == ["ohrev", "zamky"] and udaje["brany_s_ochranou"] == ["cover.vzor_garaz"]
    assert udaje["tlacidla"] == ["event.vzor_tlacidlo"]
    assert udaje["osoby"] == [
        {"id": "jana", "meno": "Jana", "entita": "device_tracker.vzor_telefon_jana", "vlastnik": True},
        {"id": "peter", "meno": "Peter", "entita": "device_tracker.vzor_telefon_peter", "vlastnik": False}]
    assert udaje["miestnosti"]["vzor_obyvacka"] == {"id": "obyvacka", "nazov": "Obývačka", "hovori": True,
                                                  "satelit": "assist_satellite.vzor_obyvacka"}
    assert udaje["miestnosti"]["vzor_spalna"]["hovori"] is False
    ha.zapisy.clear()
    beh(ha, False)
    assert [(menit, set(subory) == {*kod, *balik}) for menit, subory in ha.zapisy] == [(False, True)]


def test_nastavenie_strazcu_integracia_precita():
    import ziadosti
    text = p.nastavenie_strazcu(profil("zamky", potvrdzuju=("peter", "ema")))
    n = ziadosti.nacitaj_nastavenie(yaml.safe_load(text)["redimo_domov"])
    assert n.povolene == {"zamky"} and [(o.id, o.vlastnik, bool(o.entita)) for o in n.osoby] == [
        ("jana", True, True), ("peter", False, True), ("ema", False, False)]
    dane = yaml.safe_load(p.nastavenie_strazcu(profil()))["redimo_domov"]       # na prepojenie členov treba všetkých
    assert [o["id"] for o in dane["osoby"]] == ["jana"] and [o["id"] for o in dane["ludia"]] == ["jana", "peter", "ema"]


def test_skusky_strazcu_hlasu_nezaplnia_aktivitu_domu():
    """Každých päť minút dva zápisy o miestnom hlase a prepise by z prehľadu Aktivita spravili nepoužiteľný zoznam."""
    d = profil()
    assert yaml.safe_load(p.nastavenie_strazcu(d))["logbook"] == {"exclude": {"entities": ["stt.faster_whisper", "tts.piper"]}}
    for vypnuty in ("hlas", "samokontrola"):
        bez = d.__class__(**{**d.__dict__, "moduly": {**d.moduly, vypnuty: False}})
        assert set(yaml.safe_load(p.nastavenie_strazcu(bez))) == {"redimo_domov"}


def test_zaradenie_z_profilu_dostane_strazca_aj_mozog():
    import ziadosti
    urcene = {"switch.vzor_1": "ohrev", "switch.vzor_2": "bezne", "cover.vzor_garaz": "bezne", "lock.vzor_a": "bezne",
              "switch.vzor_3": "bezne", "switch.vzor_preklep": "brany"}
    dane = yaml.safe_load(p.nastavenie_strazcu(profil(zariadenia=urcene)))["redimo_domov"]
    assert ziadosti.nacitaj_nastavenie(dane) and ziadosti.urcene_zariadenia(dane) == urcene
    ha = dom()
    ha.pridaj("switch.vzor_1", "Kanál 1")
    ha.pridaj("switch.vzor_2", "Svetlo pohonu", "z1")                          # prístroj brány, ale len svetlo
    ha.pridaj("switch.vzor_3", "Brána na obrázku")                             # meno brány slovo „bezne“ neprebije
    ha.ponukni("switch.vzor_3")
    ha.ponukni("switch.vzor_2")
    kod, z = beh(ha, True, zariadenia=urcene)
    assert kod == 0 and ha.ponuknute() == NECITLIVE | {"switch.vzor_2"}
    assert z["bezne"]["co"].count("nedostane: Brána na obrázku, Pohon, Vchodové dvere.") == 1 and "switch.vzor_preklep" in z["urcene"]["co"]
    assert "nezname" not in z


def test_termostat_z_roly_kotol_je_ohrev_aj_ked_ho_profil_oznaci_za_bezny():
    kotol = "climate.vzor_spolocny"
    upraveny = {"roly": {**PROFIL.roly, "kurenie.kotol": kotol}, "zariadenia": {kotol: "bezne"}}
    dane = yaml.safe_load(p.nastavenie_strazcu(profil(**upraveny)))["redimo_domov"]
    assert dane["zariadenia"] == {kotol: "ohrev"}
    ha = FalosnyHa()
    ha.pridaj(kotol, "Prízemie", atributy={"max_temp": 35, "temperature_unit": "°C"})
    ha.pridaj("climate.vzor_c", "Obývačka", atributy={"max_temp": 30, "temperature_unit": "°C"})
    assert beh(ha, True, **upraveny)[0] == 0 and ha.ponuknute() == {"climate.vzor_c"}


def test_kotol_medzi_kurenim_je_citlivy_kotolna_nie():
    ha = FalosnyHa()
    izba = {"max_temp": 30, "temperature_unit": "°C"}
    ha.pridaj("climate.vzor_a", "Kotol", atributy=izba)
    ha.pridaj("climate.vzor_b", "Prízemie", aliasy=[None, "Bojler"], atributy=izba)
    ha.pridaj("climate.vzor_c", "Kotolňa", atributy=izba)
    assert beh(ha, True)[0] == 0 and ha.ponuknute() == {"climate.vzor_c"}
    ha.ponukni("climate.vzor_a")
    ha.ponukni("climate.vzor_b")
    kod, z = beh(ha, True, zariadenia={"climate.vzor_a": "bezne"})             # ani slovo vlastníka kotol neodkryje
    assert kod == 0 and ha.ponuknute() == {"climate.vzor_c"} and "nedostane: Kotol." in z["bezne"]["co"]


def test_over_vypise_nezname_vypinace_s_radou_a_nezablokuje():
    ha = FalosnyHa()
    ha.zariadenia = [{"id": "z1", "name": "Relé"}]
    ha.nove["conversation"] = False
    for eid, meno, zariadenie in (("switch.vzor_1", "Kanál 1", None), ("switch.vzor_2", "Kanál 2", "z1"), ("light.vzor_a", "Strop", "z1"),
                                  ("switch.vzor_3", "Práčka", None), ("switch.vzor_4", "TV", None), ("switch.vzor_5", "Čerpadlo", None),
                                  ("switch.vzor_6", "Rúra", None), ("input_boolean.vzor_a", "Hostia", None), ("switch.vzor_7", "Brána", None)):
        ha.pridaj(eid, meno, zariadenie)
    kod, z = beh(ha, False)
    assert kod == 0 and z["nezname"]["ok"] is True
    assert z["nezname"]["co"].startswith("Neviem, čo ovládajú vypínače Čerpadlo, Hostia, Kanál 1 a Rúra, preto ich hlasu neponúkam.")
    assert '"switch.kanal_1": "ohrev"' in z["nezname"]["co"] and "citlive.zariadenia" in z["nezname"]["co"]


@pytest.mark.parametrize("prikaz", ["nastav", "nove"])
def test_mozog_necha_v_ponuke_len_nezmeneny_skript_zapnuteho_modulu(tmp_path, monkeypatch, prikaz):
    from triedenie import odtlacok
    nas, pomocny, cudzi = "script.redimo_domov_tv_zapni", "script.redimo_domov_tv_pomocny", "script.redimo_domov_tv_zapni_2"
    monkeypatch.setattr(p, "MODULY", tmp_path / "moduly.json")
    monkeypatch.setattr(p, "PONUKA", tmp_path / "ponuka.json")

    def skus(zoznam=True, zmena=None):
        ha = FalosnyHa()
        ha.skript(pomocny, "Pomocný", {"action": "{{ sluzba }}"})
        for eid in (nas, cudzi):
            ha.skript(eid, "Zapni televízor", {"action": "script.turn_on", "target": {"entity_id": pomocny}})
        p.MODULY.write_text(json.dumps({"skripty": {nas: [odtlacok(nas, ha.skripty)]} if zoznam else {}}), encoding="utf-8")
        if zmena:
            ha.skripty[zmena]["sequence"].append({"action": "{{ iné }}"})
        if prikaz == "nastav":
            beh(ha, True)
        else:
            p.PONUKA.write_text(json.dumps({"videne": sorted(ha.stavy)}), encoding="utf-8")
            asyncio.run(p.ponukni_nove(profil(), "vzor", spojenie=ha))
        return ha.ponuknute()
    assert skus() == {nas}
    assert skus(zoznam=False) == skus(zmena=nas) == skus(zmena=pomocny) == set()


def test_ked_sa_strazca_neda_nahrat_nastavenie_sa_nezapise():
    async def odmietne(ha, subory, menit):
        ha.zapisy.append(subory)
        return [p.zistenie("nacitanie", False, "Potrebuje na to reštart, ale práve beží časovač.", "Zopakujte krok.")]
    ha = dom()
    kod, z = beh(ha, True, zapis=odmietne)
    assert kod == 1 and len(ha.zapisy) == 1 and "straz" not in z and "časovač" in z["nacitanie"]["co"]
    assert ha.ponuknute() == NECITLIVE                                    # druhá vrstva platí aj tak


@pytest.mark.parametrize("zmena, id_, ok, veta", [
    (None, "straz", False, "nebeží"), ({"straz": False}, "straz", False, "neplatí"),
    ({"ziadosti": False}, "ziadosti", False, "nefungujú"), ({"obchadzky": None}, "obchadzky", False, "nepodarilo skontrolovať"),
    ({"obchadzky": ["Pusti ma"]}, "obchadzky", True, "Pozor, tieto vlastné vety"),
    ({"clenovia": {**CLENOVIA, "spojeny": False}}, "clenovia", True, "nie je spojený so službou členov"),
    ({"clenovia": {**CLENOVIA, "ucet": False, "potvrdi": False}}, "clenovia", True, "do poľa pritomnost"),
    ({"clenovia": {**CLENOVIA, "potvrdi": False}}, "clenovia", True, "nemá čím potvrdzovať"),
    ({"clenovia": {**CLENOVIA, "spravcovia_navyse": ["Peter"]}}, "clenovia", True, "kto nie je správcom domácnosti: Peter"),
    ({"spustace": ["Príchod"]}, "spustace", True, "Tieto prepínače spúšťajú otváranie, preto ich hlas nedostane: Príchod."),
    ({"spustace_neiste": ["Hostia"]}, "spustace_neiste", True, "nevidím, čo všetko spustia"),
    ({"zle_tlacidla": ["Vypínač"]}, "zle_tlacidla", True, "skutočného prístroja: Vypínač."),
    ({"potvrdia": [], "nepotvrdia": ["Jana"]}, "potvrdenie", True, "nemá kto potvrdiť"),
    ({"potvrdia": [], "tlacidlo": True}, "potvrdenie", True, "tlačidlo vnútri")])
def test_over_povie_ako_je_na_tom_strazca(zmena, id_, ok, veta):
    ha = dom()
    beh(ha, True, "zamky")
    ha.straz = zmena and {**STRAZ, **zmena}
    kod, z = beh(ha, False, "zamky")
    assert z[id_]["ok"] is ok and veta in z[id_]["co"] and kod == (0 if ok else 1)


def test_sceny_a_skupiny_podla_obsahu():
    ha = FalosnyHa()
    ha.pridaj("lock.vzor_a", "Vchod")
    ha.pridaj("light.vzor_a", "Lampa")
    ha.pridaj("group.vzor_vnutorna", "Vnútorná", clenovia=["lock.vzor_a"], register=False)
    ha.pridaj("group.vzor_vonkajsia", "Vonkajšia", clenovia=["group.vzor_vnutorna", "light.vzor_a"], register=False)
    ha.pridaj("scene.vzor_odchod", "Odchod", clenovia=["light.vzor_a", "lock.vzor_a"])
    ha.pridaj("scene.vzor_film", "Film", clenovia=["light.vzor_a"])
    ha.ponukni("group.vzor_vonkajsia")
    assert "Odchod, Vonkajšia" in beh(ha, False)[1]["zamky"]["co"]
    assert beh(ha, True)[0] == 0 and ha.ponuknute() == {"light.vzor_a", "scene.vzor_film"}


def test_neisty_kryt_je_citlivy_a_povie_sa_to():
    ha = FalosnyHa()
    ha.pridaj("cover.vzor_1", "Pohon dvor")                                       # bez typu a mena rolety
    ha.pridaj("cover.vzor_2", "Žalúzia spálňa")                                   # typ chýba, meno je jasné
    ha.pridaj("cover.vzor_3", "Garážová roleta", trieda="shutter")
    ha.pridaj("cover.vzor_4", "Garážová roleta 2", trieda="garage", rucna="shutter")      # typ zvolil človek
    ha.pridaj("cover.vzor_5", "Roleta balkónové dvere", trieda="shutter")
    ha.pridaj("cover.vzor_6", "Všetko", clenovia=["cover.vzor_2"])
    kod, z = beh(ha, True)
    assert kod == 0 and ha.ponuknute() == {"cover.vzor_2", "cover.vzor_4", "cover.vzor_5", "cover.vzor_6"}
    assert "Garážová roleta, Pohon dvor." in z["neiste"]["co"] and "Zobraziť ako" in z["neiste"]["co"]
    assert "neiste" not in beh(dom(), True)[1]


def test_vypinac_a_tlacidlo_na_zamku_alebo_alarme():
    ha = FalosnyHa()
    ha.pridaj("lock.vzor_a", "Vchod", "z2")
    ha.pridaj("switch.vzor_a", "Vchod Západka", "z2")
    ha.pridaj("light.vzor_a", "Vchod Podsvietenie", "z2")
    ha.pridaj("switch.vzor_b", "Vchod Nastavenie", "z2", entity_category="config")
    kod, z = beh(ha, True)
    assert kod == 0 and ha.ponuknute() == {"light.vzor_a"}
    assert "Vchod Západka." in z["neiste"]["co"] and "Nastavenie" not in z["neiste"]["co"]      # pomocné nezaujíma


@pytest.mark.parametrize("nazov, druhy", [
    ("Odomkni", {"zamky"}), ("Odomknúť vchod", {"zamky"}), ("Zamkni dom", {"zamky"}), ("Otočenie zámkom", {"zamky"}),
    ("unlock_all", {"zamky"}), ("Otvor bránu", {"brany"}), ("Otvoriť bránku", {"brany"}), ("Pohyb brány", {"brany"}),
    ("Zavri vráta", {"brany"}), ("Garáž", {"brany"}), ("Zatvor garážové vráta, prosím", {"brany"}),
    ("Svetlo v garáži", {"brany"}), ("Vypni alarm", {"alarm"}), ("Odkóduj dom", {"alarm"}), ("Zapni stráženie", {"alarm"}),
    ("Vypni kamery", {"kamery"}), ("Zavri vodu", {"ventily"}), ("Pustiť hlavnú vodu", {"ventily"}),
    ("Uzáver plynu", {"ventily"}), ("Otvor dvere", {"zamky", "brany"}), ("Otvor", {"zamky", "brany"}),
    ("Otvor rolety", set()), ("Zapni ventilátor", set()), ("Plynulé stmievanie", set()), ("Zapni teplú vodu", set()),
    ("Zapni bojler", {"ohrev"}), ("Upratovanie kotolne", set()),
    ("Vrátane chodby", set()), ("Návrat domov", set()), ("Večer", set())])
def test_slova_v_nazve_skriptu(nazov, druhy):
    assert p.podla_nazvu("script", nazov) == druhy


@pytest.mark.parametrize("nazov, druhy", [
    ("Svetlo v garáži", set()), ("Lampa pri bráne", set()), ("Zásuvka garáž", set()), ("Svietidlo pri dverách", set()),
    ("Zásuvka brána", {"brany"}), ("Garáž", {"brany"}), ("Garážová brána", {"brany"}), ("Elektrický zámok", {"zamky"}),
    ("Bojler", {"ohrev"}), ("Čerpadlo kotla", {"ohrev"}), ("Sauna", {"ohrev"}), ("Ohrev vody", {"ohrev"}),
    ("Svetlo v kotolni", set()), ("Zásuvka kotolňa", set()), ("Svetlo v saune", set())])
def test_slova_v_nazve_vypinaca(nazov, druhy):
    assert p.podla_nazvu("switch", nazov) == druhy


def test_kazdy_nazov_sa_posudi_zvlast_a_svetlo_sa_podla_nazvu_neskryje():
    ha = FalosnyHa()
    ha.pridaj("switch.vzor_smart_plug", "Garážová brána")                         # „plug“ v označení nič neospravedlní
    ha.pridaj("light.vzor_garaz", "Garáž")
    beh(ha, True)
    assert ha.ponuknute() == {"light.vzor_garaz"}


def test_entita_ktora_uz_v_home_assistante_nie_je():
    ha = FalosnyHa()
    ha.ponukni("lock.vzor_stary")
    kod, z = beh(ha, False)
    assert kod == 1 and "zariadenie bez mena" in z["zamky"]["co"]
    assert beh(ha, True)[0] == 0 and "config/entity_registry/get_entries" not in ha.volania


def test_zmena_ktora_sa_neprejavi_nie_je_uspech():
    class Hluchy(FalosnyHa):
        async def zavolaj(self, typ, cas=30, **polia):
            if typ == "homeassistant/expose_entity":
                return {"changed_entity_ids": []}
            return await super().zavolaj(typ, cas, **polia)
    ha = Hluchy()
    ha.pridaj("lock.vzor_a", "Vchod")
    ha.ponukni("lock.vzor_a")
    kod, z = beh(ha, True)
    assert kod == 1 and "Vchod" in z["zamky"]["co"]


def test_startujuci_odmietajuci_a_nedostupny_home_assistant():
    ha = dom()
    ha.stav = "STARTING"
    kod, z = beh(ha, True)
    assert kod == 3 and ha.zmeny == [] and "štartuje" in z["spojenie"]["co"]

    def zlyhava(chyba):
        class Zly(FalosnyHa):
            async def zavolaj(self, typ, cas=30, **polia):
                raise chyba
        return beh(Zly(), True)
    kod, z = zlyhava(p.ChybaHa("Unauthorized"))
    assert kod == 3 and "príkaz neprijal: Unauthorized" in z["spojenie"]["co"]
    kod, z = zlyhava(ConnectionResetError())
    assert kod == 3 and "neodpovedá (ConnectionResetError)" in z["spojenie"]["co"]


def test_prikazovy_riadok(tmp_path, monkeypatch, capsys):
    assert p.main([]) == 2 and p.main(["zmaz"]) == 2
    monkeypatch.setattr(p, "ETC", tmp_path)
    monkeypatch.setenv("KARDEA_DOMACNOST", str(KOREN / "domacnost-vzor"))
    capsys.readouterr()
    assert p.main(["over"]) == 3 and json.loads(capsys.readouterr().out)[0]["id"] == "profil"
    (tmp_path / "ha_token").write_text("vzor\n", encoding="utf-8")
    videne = []

    async def priprav(menit, profil, token):
        videne.append((menit, profil.id, token))
        return 0, [p.zistenie("zamky", True, "Dobre.")]

    async def ponukni_nove(profil, token):
        videne.append(("nove", profil.id, token))
        return 1, []
    monkeypatch.setattr(p, "priprav", priprav)
    monkeypatch.setattr(p, "ponukni_nove", ponukni_nove)
    assert p.main(["over"]) == 0 and p.main(["nastav"]) == 0 and p.main(["nove"]) == 1
    assert videne == [(False, PROFIL.id, "vzor"), (True, PROFIL.id, "vzor"), ("nove", PROFIL.id, "vzor")]


class Mozog(Stroj):
    def __init__(self, vystupy):
        self.meno, self.vystupy, self.prikazy, self.subory = "mozog", vystupy, [], {}
        self.jednotky = {}

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.prikazy.append(tuple(prikaz))
        if prikaz[0] == "systemctl":
            zapni = {"enable": ("is-enabled", "enabled"), "restart": ("is-active", "active")}.get(prikaz[1])
            if zapni:
                self.jednotky[zapni[0], prikaz[2]] = zapni[1]
            return Vystup(0, self.jednotky.get(tuple(prikaz[1:]), "") + "\n", "")
        return Vystup(0, self.vystupy.get(prikaz[0], ""), "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(cesta)
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.subory[cesta] = obsah


def test_krok_spusti_poistky_pred_povelmi_a_zapne_casovac():
    dobre = json.dumps([{"id": "x", "ok": True, "co": "Dobre.", "rada": ""}])
    zle = json.dumps([{"id": "x", "ok": False, "co": "Zámok je ponúknutý.", "rada": "Zopakujte."}])

    def krok(poistky):
        mozog = Mozog({k08.POISTKY: poistky, k08.PROGRAM: dobre, k08.SIET: dobre, k08.ROZHOVOR: dobre, k08.STRAZCA: dobre})
        return mozog, K.Kontext({"mozog": mozog}, {}, None, lambda m: None)
    mozog, k = krok(dobre)
    k08.KROK.sprav(k)
    ponuka, straz = ([("systemctl", "daemon-reload"), *(("systemctl", co, j) for j in co_zapne for co in ("enable", "restart"))]
                     for co_zapne in ((k08.CASOVAC, k08.SPUSTAC), (k08.STRAZ,)))
    assert mozog.prikazy.pop(0) == ("install", "-d", "-m", "755", k08.INTEGRACIA, k08.INTEGRACIA + "/translations")
    assert mozog.subory["/opt/kardea/bin/triedenie.py"] == mozog.subory[k08.INTEGRACIA + "/triedenie.py"]
    assert {k08.INTEGRACIA + "/" + m for m in p.SUBORY_INTEGRACIE} <= set(mozog.subory)
    assert "/opt/kardea/bin/kardea_ha_subory.py" in mozog.subory
    assert [c for c in mozog.prikazy if not c[1].startswith("is-")] == [
        (k08.POISTKY, "nastav"), *ponuka, *((program, "nastav") for program in (k08.PROGRAM, k08.SIET, k08.ROZHOVOR)),
        ("mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"), ("mariadb", "kardea"),       # tabuľka nákladov
        *straz, ("systemctl", "start", k08.SKUSKA)]
    assert [z.ok for z in K.over_krok(k08.KROK, k)] == [True] * 5
    mozog.prikazy.clear()
    k08.KROK.sprav(k)
    assert not {*ponuka, *straz} & set(mozog.prikazy)                     # druhý beh časovače nechá tak
    for co in list(mozog.jednotky):                                       # stačí, že nestráži jediná z nich
        dobry, mozog.jednotky[co] = mozog.jednotky[co], "failed"
        ktora = 4 if co[1] == k08.STRAZ else 3
        assert [z.ok for z in K.over_krok(k08.KROK, k)] == [i != ktora for i in range(5)]
        mozog.jednotky[co] = dobry
    for vystup, veta in ((zle, "Zámok je ponúknutý. Zopakujte."), ("", "nedokončil nastavenie")):
        mozog, k = krok(vystup)
        with pytest.raises(ChybaPrikazu, match=veta):
            k08.KROK.sprav(k)
        assert mozog.prikazy[1:] == [(k08.POISTKY, "nastav")]                 # bez poistiek sa hlas ani časovač nezapne
        assert [z.ok for z in K.over_krok(k08.KROK, k)] == [False, True, True, False, False]
