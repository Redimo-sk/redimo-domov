"""Čo robí skript a čo sa stane s novým zariadením; falošný Home Assistant je spoločný s test_ha_poistky.py."""
import asyncio
import configparser
import json

import pytest

from test_ha_poistky import KOREN, FalosnyHa, beh, k08, p, profil

IZBA = {"max_temp": 30, "min_temp": 5, "temperature_unit": "°C"}


@pytest.fixture(autouse=True)
def zoznam(tmp_path, monkeypatch):
    monkeypatch.setattr(p, "PONUKA", tmp_path / "ponuka.json")
    return p.PONUKA


def beh_nove(ha, *povolene, **zmeny):
    kod, z = asyncio.run(p.ponukni_nove(profil(*povolene, **zmeny), "vzor", spojenie=ha))
    vety = [x["co"] + x["rada"] for x in z] + [u["message"] for u in ha.upozornenia]
    assert not any(eid in veta for veta in vety for eid in ha.stavy)
    return kod, z


# --- ohrev ------------------------------------------------------------------------------------------------

def test_ohrev_je_vsetko_co_nestrazi_poistka_teploty():
    ha = FalosnyHa()
    ha.pridaj("climate.vzor_izba", "Obývačka", atributy=IZBA)
    ha.pridaj("climate.vzor_kotol", "Kotol", "z9", atributy={**IZBA, "max_temp": 65})
    ha.pridaj("climate.vzor_chladnicka", "Chladnička", atributy={**IZBA, "max_temp": 8})
    ha.pridaj("climate.vzor_neznamy", "Neznámy")
    ha.pridaj("climate.vzor_fahrenheit", "Hosťovská", atributy={**IZBA, "temperature_unit": "°F"})
    ha.pridaj("water_heater.vzor_a", "Bojler")
    ha.pridaj("switch.vzor_boost", "Rýchle spustenie", "z9")                          # vypínač na kotle
    vsetky = ha.ponuknute()
    kod, z = beh(ha, False)
    assert kod == 1 and "Bojler, Chladnička, Hosťovská, Kotol, Neznámy" in z["ohrev"]["co"]
    assert "citlive.ohrev" in z["ohrev"]["rada"] and "Obývačka" not in z["ohrev"]["co"]
    kod, z = beh(ha, True)
    assert kod == 0 and ha.ponuknute() == {"climate.vzor_izba"}
    assert z["ohrev"]["co"].endswith("patrí sem aj Chladnička, Hosťovská, Kotol, Neznámy.")
    ha.ulozene = {eid: {"conversation": True} for eid in vsetky}
    assert beh(ha, True, "ohrev")[0] == 0 and ha.ponuknute() == {"climate.vzor_izba"}         # povolenie znamená len žiadosť


# --- čo robí skript -----------------------------------------------------------------------------------------

OTVOR = {"action": "cover.open_cover", "target": {"entity_id": "cover.vzor_vjazd"}}


def dom_so_skriptom(*kroky):
    ha = FalosnyHa()
    ha.oblasti = [{"area_id": "dvor", "floor_id": "prizemie", "labels": ["vonku"]}]
    ha.zariadenia = [{"id": "z1", "name": "Pohon", "area_id": "dvor"}, {"id": "z2", "name": "Lampa", "area_id": "dvor"}]
    ha.rozdelene = {"stare": {"split_ids": ["z1"], "primary_id": "z1"}}
    ha.pridaj("cover.vzor_vjazd", "Vjazd", "z1", trieda="gate")
    ha.pridaj("button.vzor_impulz", "Impulz", "z1")
    ha.pridaj("light.vzor_dvor", "Lampa", "z2")
    ha.pridaj("lock.vzor_a", "Vchod")
    ha.pridaj("scene.vzor_noc", "Noc", clenovia=["lock.vzor_a"])
    ha.skript("script.vzor_povodny", "Pomocný", OTVOR)
    ha.entity["script.vzor_povodny"]["unique_id"] = "davny_nazov"                      # človek ho premenoval
    ha.skript("script.vzor_odchod", "Odchod", *kroky)
    return ha


def ciel(sluzba, **kam):
    return {"action": sluzba, "target": kam}


@pytest.mark.parametrize("krok, druh, dovod", [
    (OTVOR, "brany", "ovláda: Vjazd"),
    ({"service": "cover.toggle", "data": {"entity_id": "light.vzor_dvor, cover.vzor_vjazd"}}, "brany", "ovláda: Vjazd"),
    ({"service": "cover.toggle", "entity_id": ["cover.vzor_vjazd"]}, "brany", "ovláda: Vjazd"),
    (ciel("cover.open_cover", device_id=["z1"]), "brany", "ovláda: Vjazd"),
    (ciel("cover.open_cover", device_id="stare"), "brany", "ovláda: Vjazd"),
    (ciel("cover.open_cover", area_id="dvor"), "brany", "ovláda: Vjazd"),
    (ciel("cover.open_cover", floor_id="prizemie"), "brany", "ovláda: Vjazd"),
    (ciel("cover.open_cover", label_id="vonku"), "brany", "ovláda: Vjazd"),
    (ciel("cover.open_cover", entity_id="all"), "brany", "ovláda: Vjazd"),
    (ciel("homeassistant.turn_on", area_id="dvor"), "brany", "ovláda: "),
    (ciel("button.press", entity_id="button.vzor_impulz"), "brany", "ovláda: Impulz"),
    ({"device_id": "z1", "domain": "cover", "type": "open", "entity_id": "cislo-cover-vzor_vjazd"}, "brany", "ovláda: Vjazd"),
    ({"device_id": "z1", "domain": "vzor", "type": "impulz"}, "brany", "ovláda: "),
    ({"device_id": "z8", "domain": "lock", "type": "unlock", "entity_id": "x"}, "zamky", "ovláda: zámky"),
    (ciel("lock.unlock", entity_id="{{ dvere }}"), "zamky", "ovláda: zámky"),
    ({"action": "water_heater.set_temperature", "data": {"temperature": 60}}, "ohrev", "ovláda: kotly"),
    ({"scene": "scene.vzor_noc"}, "zamky", "ovláda: Noc"),
    ({"action": "scene.apply", "data": {"entities": {"lock.vzor_a": "unlocked"}}}, "zamky", "ovláda: Vchod"),
    ({"action": "script.davny_nazov"}, "brany", "spúšťa: Pomocný"),
    (ciel("script.turn_on", entity_id="script.vzor_povodny"), "brany", "spúšťa: Pomocný"),
    ({"if": "{{ true }}", "then": [], "else": [OTVOR]}, "brany", "ovláda: Vjazd"),
    ({"if": "{{ true }}", "then": OTVOR}, "brany", "ovláda: Vjazd"),
    ({"choose": [{"conditions": [], "sequence": [OTVOR]}]}, "brany", "ovláda: Vjazd"),
    ({"choose": [], "default": OTVOR}, "brany", "ovláda: Vjazd"),
    ({"parallel": [{"sequence": [OTVOR]}]}, "brany", "ovláda: Vjazd"),
    ({"repeat": {"count": 2, "sequence": [{"sequence": [OTVOR]}]}}, "brany", "ovláda: Vjazd"),
])
def test_skript_podla_toho_co_robi(krok, druh, dovod):
    ha = dom_so_skriptom({"delay": 1}, krok)
    kod, z = beh(ha, False)
    assert kod == 1 and "Odchod" in z[druh]["co"] and f"Odchod ({dovod}" in z["skripty"]["co"]
    assert beh(ha, True)[0] == 0 and "script.vzor_odchod" not in ha.ponuknute()
    ha.zmeny.clear()
    assert beh(ha, True)[0] == 0 and ha.zmeny == []


@pytest.mark.parametrize("krok, dovod", [
    (ciel("cover.open_cover", entity_id="{{ co }}"), "zariadenie vyberá až"),
    ({"action": "switch.turn_on", "data": {"entity_id": ["light.vzor_dvor", "{% if a %}x{% endif %}"]}}, "zariadenie vyberá až"),
    ({"action": "homeassistant.turn_on", "target": "{{ ciel }}"}, "zariadenie vyberá až"),
    (ciel("button.press", device_id="zmazane"), "zariadenie vyberá až"),
    ({"device_id": "zmazane", "domain": "vzor", "type": "x"}, "zariadenie vyberá až"),
    ({"action": "{{ sluzba }}"}, "čo urobí, vyberá až"), ({"service_template": "lock.{{ co }}"}, "čo urobí, vyberá až"),
    ({"action": "shell_command.vzor"}, "nevidí"), ({"action": "rest_command.vzor"}, "nevidí"),
    ({"action": "python_script.vzor"}, "nevidí"), ({"action": "automation.trigger"}, "nevidí"),
    ({"event": "vzor"}, "udalosť"), ({"action": "script.zmazany"}, "ktorý sa nenašiel")])
def test_nejasny_skript_hlas_nedostane_a_povie_preco(krok, dovod):
    ha = dom_so_skriptom(krok)
    assert beh(ha, False)[0] == 1
    kod, z = beh(ha, True)
    assert kod == 0 and "script.vzor_odchod" not in ha.ponuknute()
    assert any(dovod in cast for cast in z["skripty"]["co"].split("Odchod (")[1:])


@pytest.mark.parametrize("krok", [
    ciel("light.turn_on", area_id="dvor"), ciel("light.turn_on", entity_id="{{ co }}"),
    ciel("homeassistant.update_entity", entity_id="lock.vzor_a"), ciel("cover.stop_cover", entity_id="none"),
    {"action": "notify.vzor", "data": {"message": "x"}}, {"variables": {"a": "{{ 1 }}"}},
    {"condition": "device", "device_id": "z1", "domain": "cover", "type": "is_open", "entity_id": "cover.vzor_vjazd"},
    {"condition": "state", "entity_id": "lock.vzor_a", "state": "locked"}, "{{ is_state('lock.vzor_a', 'locked') }}",
    {"wait_for_trigger": [{"trigger": "state", "entity_id": "lock.vzor_a"}]},
    {"device_id": "z2", "domain": "light", "type": "turn_on", "entity_id": "cislo-light-vzor_dvor"}])
def test_bezpecny_skript_ostane(krok):
    ha = dom_so_skriptom(krok)
    assert beh(ha, True)[0] == 0 and "script.vzor_odchod" in ha.ponuknute()


def test_automatizacia_hlas_nedostane_ani_s_nevinnym_menom():
    ha = FalosnyHa()
    ha.pridaj("automation.vzor_vecer", "Večer")
    ha.ponukni("automation.vzor_vecer")
    kod, z = beh(ha, False)
    assert kod == 1 and "Večer (automatizáciu by hlas vedel aj vypnúť)" in z["skripty"]["co"]
    assert beh(ha, True)[0] == 0 and "automation.vzor_vecer" not in ha.ponuknute()
    ha.ponukni("automation.vzor_vecer")
    assert beh(ha, True, *p.DRUHY)[0] == 0 and "automation.vzor_vecer" not in ha.ponuknute()


def test_skripty_v_kruhu_a_vnorene():
    ha = dom_so_skriptom({"action": "script.vzor_b"})
    ha.skript("script.vzor_b", "Druhý", {"action": "script.vzor_odchod"}, {"action": "script.vzor_c"})
    ha.skript("script.vzor_c", "Tretí", OTVOR)
    ha.skript("script.vzor_d", "Štvrtý", {"action": "script.vzor_d"})
    kod, z = beh(ha, True)
    assert kod == 0 and {e for e in ha.ponuknute() if e.startswith("script.")} == {"script.vzor_d"}
    assert "Odchod (spúšťa: Druhý)" in z["skripty"]["co"] and "Tretí (ovláda: Vjazd)" in z["skripty"]["co"]


def test_necitatelny_skript_hlas_nedostane_ani_pri_vsetkom_povolenom():
    class Zabudlivy(FalosnyHa):
        async def zavolaj(self, typ, cas=30, **polia):
            if polia.get("entity_id") == "script.vzor_a" or typ == "config/device_registry/list_composite_splits":
                raise p.ChybaHa("Entity not found")                          # jedna chyba nezastaví ostatné
            return await super().zavolaj(typ, cas, **polia)
    ha = Zabudlivy()
    for eid, meno in (("script.vzor_a", "Prvý"), ("script.vzor_b", "Druhý"), ("script.vzor_c", "Tretí")):
        ha.skript(eid, meno)
    ha.skripty.update({"script.vzor_b": None, "script.vzor_c": {"use_blueprint": {"path": "vzor.yaml"}}})
    kod, z = beh(ha, True, *p.DRUHY)
    assert kod == 0 and ha.ponuknute() == set() and z["skripty"]["co"].count("nastavenie sa nedá prečítať") == 3


def test_vypadok_uprostred_nenecha_zamok_ponuknuty():
    class Vypadok(FalosnyHa):
        async def zavolaj(self, typ, cas=30, **polia):
            if typ == "script/config":
                raise ConnectionResetError
            return await super().zavolaj(typ, cas, **polia)
    ha = Vypadok()
    ha.pridaj("lock.vzor_a", "Vchod")
    ha.ponukni("lock.vzor_a")
    ha.skript("script.vzor_a", "Večer")
    assert beh(ha, True)[0] == 3 and "lock.vzor_a" not in ha.ponuknute() and not ha.nove["conversation"]


# --- nové zariadenia -----------------------------------------------------------------------------------------

def po_prvom_behu(trieda=FalosnyHa):
    ha = trieda()
    ha.pridaj("light.vzor_stare", "Staré svetlo")
    ha.pridaj("switch.vzor_vypnuty", "Ventilátor")
    ha.ulozene["switch.vzor_vypnuty"]["conversation"] = False
    kod, z = beh_nove(ha)
    assert kod == 0 and "pamätám" in z[0]["co"] and ha.ponuknute() == {"light.vzor_stare"} and not ha.nove["conversation"]
    ha.zmeny.clear()
    return ha


def test_prvy_beh_si_vsetko_zapamata_a_nic_neponukne(zoznam):
    po_prvom_behu()
    videne = json.loads(zoznam.read_text(encoding="utf-8"))["videne"]
    assert {"light.vzor_stare", "cislo-light-vzor_stare", "switch.vzor_vypnuty"} <= set(videne)
    assert zoznam.stat().st_mode & 0o777 == 0o600 and [c.name for c in zoznam.parent.iterdir()] == ["ponuka.json"]


def test_bezpecne_nove_ponukne_o_citlivych_raz_povie():
    ha = po_prvom_behu()
    ha.pridaj("light.vzor_nove", "Nové svetlo")
    ha.pridaj("sensor.vzor_teplota", "Teplota", trieda="temperature")
    ha.pridaj("sensor.vzor_signal", "Signál", trieda="signal_strength")                # Home Assistant ho neponúka
    ha.pridaj("light.vzor_skryte", "Skryté", hidden_by="user")
    ha.pridaj("switch.vzor_pomocny", "Pomocný", entity_category="config")
    ha.pridaj("climate.vzor_izba", "Spálňa", atributy=IZBA)
    ha.pridaj("climate.vzor_kotol", "Kotol", atributy={**IZBA, "max_temp": 65})
    ha.pridaj("lock.vzor_novy", "Nový zámok")
    ha.pridaj("cover.vzor_neisty", "Pohon")
    ha.pridaj("scene.vzor_noc", "Noc", clenovia=["lock.vzor_novy"])
    ha.pridaj("script.vzor_vecer", "Večer")
    kod, z = beh_nove(ha)
    assert kod == 0 and "Nové svetlo, Spálňa, Teplota." in z[0]["co"]
    assert ha.ponuknute() == {"light.vzor_stare", "light.vzor_nove", "sensor.vzor_teplota", "climate.vzor_izba"}
    veta = ha.upozornenia[0]["message"]
    assert len(ha.upozornenia) == 1 and veta.count(".") == 1 and "Kotol, Noc, Nový zámok, Pohon;" in veta
    ha.zmeny.clear()
    ha.ulozene["light.vzor_nove"]["conversation"] = False                               # človek ho vypol
    assert "Žiadne nové" in beh_nove(ha)[1][0]["co"] and ha.zmeny == [] and len(ha.upozornenia) == 1
    assert "light.vzor_nove" not in ha.ponuknute()


def test_premenovana_entita_nie_je_nova():
    ha = po_prvom_behu()
    for kde in (ha.entity, ha.stavy, ha.ulozene):
        kde["switch.vzor_iny"] = kde.pop("switch.vzor_vypnuty")
    ha.entity["switch.vzor_iny"]["entity_id"] = ha.stavy["switch.vzor_iny"]["entity_id"] = "switch.vzor_iny"
    assert beh_nove(ha)[0] == 0 and ha.zmeny == []
    del ha.entity["switch.vzor_iny"]                                                    # aj nové meno si zapamätal
    assert beh_nove(ha)[0] == 0 and ha.zmeny == []


def test_vec_modulu_sama_neponukne():
    """Pripomienky patria skriptom modulu. Cez zoznam úloh by AI pridala pripomienku bez času a tá by nikdy nezaznela."""
    ha = FalosnyHa()
    beh_nove(ha)
    ha.pridaj("todo.redimo_domov_pamat_pripomienky", "Pripomienky domu")
    ha.pridaj("todo.vzor_nakup", "Nákup")
    beh_nove(ha)
    assert "todo.vzor_nakup" in ha.ponuknute() and "todo.redimo_domov_pamat_pripomienky" not in ha.ponuknute()


def test_citlive_bez_povolenia_vlastnika_sa_stiahne_aj_ked_nie_je_nove():
    ha = po_prvom_behu()
    ha.pridaj("lock.vzor_stary", "Starý zámok")
    assert beh_nove(ha)[0] == 0
    ha.ponukni("lock.vzor_stary")                                                       # niekto ho ponúkol v Home Assistante
    ha.pridaj("lock.vzor_novy", "Nový zámok")
    ha.ponukni("lock.vzor_novy", "conversation", "cloud.alexa")
    assert beh_nove(ha)[0] == 0
    assert not {"lock.vzor_stary", "lock.vzor_novy"} & (ha.ponuknute() | ha.ponuknute("cloud.alexa"))
    assert [("Starý zámok" in u["message"], "Hlas už neovláda" in u["message"]) for u in ha.upozornenia] == [
        (True, False), (True, True), (False, False)]
    assert len({u["notification_id"] for u in ha.upozornenia}) == 3                     # žiadne neprepíše iné
    ha.ponukni("lock.vzor_stary")
    assert beh_nove(ha, *p.DRUHY)[0] == 0 and "lock.vzor_stary" not in ha.ponuknute()  # povolenie na tom nič nemení
    assert "potvrdí človek" in ha.upozornenia[-1]["message"]


def test_co_program_ponukol_a_potom_sa_ukazalo_ako_brana_znova_stiahne():
    ha = po_prvom_behu()
    ha.pridaj("switch.vzor_rele", "Zásuvka 1")
    ha.pridaj("light.vzor_a", "Lampa")
    ha.pridaj("cover.vzor_vjazd", "Vjazd", trieda="gate")
    assert beh_nove(ha)[0] == 0 and "switch.vzor_rele" in ha.ponuknute()
    ha.stavy["switch.vzor_rele"]["attributes"]["friendly_name"] = "Brána"               # človek ho až potom pomenoval
    kod, z = beh_nove(ha)
    assert kod == 0 and "Brána" in z[0]["co"] and "switch.vzor_rele" not in ha.ponuknute()
    ha.skript("script.vzor_kino", "Kino", ciel("light.turn_off", entity_id="light.vzor_a"))
    ha.ponukni("script.vzor_kino")
    assert beh_nove(ha)[0] == 0 and "script.vzor_kino" in ha.ponuknute()
    ha.skript("script.vzor_kino", "Kino", OTVOR)                                        # skript dostal nový obsah
    ha.ponukni("script.vzor_kino")
    assert beh_nove(ha)[0] == 0 and "script.vzor_kino" not in ha.ponuknute()


def test_citlive_povoleneho_druhu_program_sam_neponukne():
    ha = po_prvom_behu()
    ha.pridaj("lock.vzor_novy", "Nový zámok")
    assert beh_nove(ha, "zamky")[0] == 0 and "lock.vzor_novy" not in ha.ponuknute() and len(ha.upozornenia) == 1


class Odmieta(FalosnyHa):
    """Vybraný príkaz spadne, alebo sa jeho zmena potichu neprejaví."""
    zle, ticho = None, False

    async def zavolaj(self, typ, cas=30, **polia):
        if self.zle and self.zle(typ, polia):
            if self.ticho:
                return {"changed_entity_ids": []}
            raise ConnectionResetError
        return await super().zavolaj(typ, cas, **polia)


@pytest.mark.parametrize("zle, ticho, kod", [
    (lambda typ, polia: typ == "call_service", False, 3),
    (lambda typ, polia: typ == "script/config", False, 3),
    (lambda typ, polia: polia.get("should_expose") is True, False, 3),
    (lambda typ, polia: polia.get("should_expose") is True, True, 1),
    (lambda typ, polia: polia.get("should_expose") is False, True, 1)])
def test_co_sa_nepodarilo_skusi_dalsi_beh(zle, ticho, kod):
    ha = po_prvom_behu(Odmieta)
    ha.pridaj("light.vzor_nove", "Nové svetlo")
    ha.pridaj("script.vzor_a", "Večer")
    ha.pridaj("lock.vzor_novy", "Nový zámok")
    ha.ponukni("lock.vzor_novy")
    ha.zle, ha.ticho = zle, ticho
    assert beh_nove(ha)[0] == kod
    ha.zle = None
    assert beh_nove(ha)[0] == 0 and ha.ponuknute() == {"light.vzor_stare", "light.vzor_nove"}
    assert len(ha.upozornenia) == 1


def test_co_vybavila_integracia_uz_program_neponuka_a_ostatne_ano(tmp_path, monkeypatch):
    monkeypatch.setattr(p, "CAKAJU", tmp_path / "cakaju")
    ha = po_prvom_behu()
    ha.jej = {"vybavene": ["cislo-light-vzor_nove", "cislo-lock-vzor_novy", "cislo-switch-vzor_1"], "zaradit": []}
    ha.pridaj("light.vzor_nove", "Nové svetlo")                                         # človek ho v otázke odmietol
    ha.pridaj("lock.vzor_novy", "Nový zámok")
    ha.pridaj("switch.vzor_1", "Kanál 1")
    ha.pridaj("todo.vzor_nakup", "Nákup")                                               # o toto sa integrácia nestará
    assert beh_nove(ha)[0] == 0 and ha.ponuknute() == {"light.vzor_stare", "todo.vzor_nakup"} and ha.upozornenia == []
    assert ha.volania.index("redimo_domov/nove") < ha.volania.index("get_states") and not p.CAKAJU.exists()
    ha.jej["zaradit"] = [{"entita": "light.vzor_nove"}]
    assert beh_nove(ha)[0] == 0 and p.CAKAJU.read_text(encoding="ascii") == "1\n"        # moduly ho dostanú aj touto cestou
    ha.ponukni("lock.vzor_novy")                                                        # citlivé stráži program ďalej
    assert beh_nove(ha)[0] == 0 and "lock.vzor_novy" not in ha.ponuknute() and len(ha.upozornenia) == 1


# --- vypínače, o ktorých nič nevieme ---------------------------------------------------------------------------

def test_pri_prvom_behu_sa_opyta_raz_na_vsetky_nezname(zoznam):
    ha = FalosnyHa()
    ha.nove["conversation"] = False                                                     # hlas ich ešte nemá
    for eid, meno in (("switch.vzor_1", "Kanál 1"), ("switch.vzor_2", "Chodba 2"), ("switch.vzor_3", "Kávovar"),
                      ("switch.vzor_4", "Lampa"), ("lock.vzor_a", "Vchod"), ("input_boolean.redimo_domov_ticho", "Tichý režim")):
        ha.pridaj(eid, meno)
    assert beh_nove(ha)[0] == 0
    assert [u["message"] for u in ha.upozornenia] == ["Neviem, čo ovládajú vypínače Chodba 2 a Kanál 1, preto ich hlasu "
                                                      "neponúkam. Povedzte agentovi, čo na nich je."]
    assert ha.zmeny == [] and beh_nove(ha)[0] == 0 and len(ha.upozornenia) == 1
    stary = json.loads(zoznam.read_text(encoding="utf-8"))                              # súbor z verzie, ktorá sa nepýtala
    del stary["nezname"]
    zoznam.write_text(json.dumps(stary), encoding="utf-8")
    assert beh_nove(ha)[0] == 0 and beh_nove(ha)[0] == 0 and len(ha.upozornenia) == 2


def test_novy_neznamy_vypinac_dostane_hlas_az_ked_clovek_povie_co_to_je():
    ha = po_prvom_behu()
    ha.pridaj("switch.vzor_1", "Kanál 1")
    ha.pridaj("switch.vzor_2", "Kanál 2")
    assert beh_nove(ha)[0] == 0 and ha.ponuknute() == {"light.vzor_stare"}
    ha.pridaj("button.vzor_3", "Impulz")
    ha.pridaj("switch.vzor_zasuvka", "Zásuvka")                                         # bezpečný sa ponúkne ako doteraz
    assert beh_nove(ha)[0] == 0 and ha.ponuknute() == {"light.vzor_stare", "switch.vzor_zasuvka"}
    assert [u["message"].split(",")[1] for u in ha.upozornenia] == [
        " čo ovládajú vypínače Kanál 1 a Kanál 2", " čo ovláda tlačidlo Impulz"]
    urcene = {"switch.vzor_1": "bezne", "switch.vzor_2": "ohrev", "button.vzor_3": "bezne"}
    assert beh_nove(ha, zariadenia=urcene)[0] == 0
    assert ha.ponuknute() == {"light.vzor_stare", "switch.vzor_zasuvka", "switch.vzor_1", "button.vzor_3"}
    ha.ulozene["switch.vzor_1"]["conversation"] = False                                 # človek si to rozmyslel
    assert beh_nove(ha, zariadenia=urcene)[0] == 0 and "switch.vzor_1" not in ha.ponuknute() and len(ha.upozornenia) == 2


def test_neznamy_vypinac_ktory_uz_hlas_ma_sa_nestahuje():
    ha = po_prvom_behu()
    ha.pridaj("switch.vzor_1", "Kanál 1")
    ha.ponukni("switch.vzor_1")
    assert beh_nove(ha)[0] == 0 and "switch.vzor_1" in ha.ponuknute()
    veta = ha.upozornenia[0]["message"]
    assert "Hlas už ovláda" in veta and "Kanál 1" in veta and "neponúkam" not in veta
    kod, z = beh(ha, True)
    assert kod == 0 and "switch.vzor_1" in ha.ponuknute() and "Hlas už ovláda" in z["nezname"]["co"]


def test_sprava_o_neznamom_ktora_neodisla_pride_nabuduce(zoznam):
    for prvy in (True, False):
        ha = Odmieta() if prvy else po_prvom_behu(Odmieta)
        ha.nove["conversation"] = False
        ha.pridaj("switch.vzor_1", "Kanál 1")
        ha.zle = lambda typ, polia: typ == "call_service"
        assert beh_nove(ha)[0] == 3 and ha.upozornenia == []
        ha.zle = None
        assert beh_nove(ha)[0] == 0 and beh_nove(ha)[0] == 0 and len(ha.upozornenia) == 1
        zoznam.unlink()


def test_poskodeny_alebo_nezapisatelny_zoznam_nic_nezmeni(zoznam, monkeypatch):
    ha = po_prvom_behu()
    ha.pridaj("light.vzor_nove", "Nové svetlo")
    dobry = zoznam.read_text(encoding="utf-8")
    for zly in ("{", "[]", '{"videne": "vsetko"}', '{"videne": [1]}', '{"videne": [], "nezname": 1}'):
        zoznam.write_text(zly, encoding="utf-8")
        kod, z = beh_nove(ha)
        assert kod == 1 and "nedá prečítať" in z[0]["co"] and "premenujte" in z[0]["rada"] and ha.zmeny == []
    zoznam.write_text(dobry, encoding="utf-8")

    def plny_disk(*_):
        raise OSError(28, "plný disk")
    monkeypatch.setattr(p.os, "replace", plny_disk)
    kod, z = beh_nove(ha)
    assert kod == 1 and "nedá zapísať" in z[0]["co"] and ha.zmeny == [] and "light.vzor_nove" not in ha.ponuknute()
    assert [c.name for c in zoznam.parent.iterdir()] == ["ponuka.json"] and zoznam.read_text(encoding="utf-8") == dobry


def test_jednotky_casovaca():
    def jednotka(meno):
        c = configparser.ConfigParser(interpolation=None, strict=False)                 # PathChanged smie byť viackrát
        c.optionxform = str
        assert c.read(KOREN / "instalacia" / "mozog" / "systemd" / meno, encoding="utf-8")
        return c
    sluzba, casovac, zarad, spustac = (jednotka(m) for m in k08.JEDNOTKY)
    s = sluzba["Service"]
    assert s["ExecStart"] == k08.POISTKY + " nove" and s["Type"] == "oneshot"
    assert s["MemoryMax"] == "256M" and s["TimeoutStartSec"] == "300" and s["ReadWritePaths"] == "/var/lib/kardea"
    # Sľubujeme päť minút, aj keby integrácia udalosť zmeškala: rozstup, posun aj čas behu sa do nich musia zmestiť.
    rozstup, posun = int(casovac["Timer"]["OnCalendar"].removeprefix("*:0/")), int(casovac["Timer"]["RandomizedDelaySec"])
    assert posun > 0 and rozstup * 60 + posun + 40 <= 300
    assert casovac["Install"]["WantedBy"] == "timers.target"
    z = zarad["Service"]
    assert z["ExecStart"].split() == ["/opt/kardea/bin/kardea_zariadenia.py", "zarad"] and z["Type"] == "oneshot"
    assert z["ReadWritePaths"].split() == ["/etc/kardea", "/var/lib/kardea", "-/var/lib/redimo-vetva", "/run"]
    assert z["MemoryMax"] == "512M"
    text = (KOREN / "instalacia/mozog/systemd" / k08.SPUSTAC).read_text(encoding="utf-8")
    assert {r.partition("=")[2] for r in text.splitlines() if r.startswith("PathChanged=")} == {
        str(p.CAKAJU).replace("\\", "/"), "/run/redimo-clenovia/zariadenia"}
    assert spustac["Path"]["Unit"] == k08.JEDNOTKY[2] and spustac["Install"]["WantedBy"] == "multi-user.target"
