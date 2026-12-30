"""Hlasové jednotky: program kardea_ha_satelity.py proti falošnému Home Assistantovi a strážca v module hlas."""
import asyncio
import copy
import dataclasses
import json
import sys
from pathlib import Path

import pytest

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_ha_povely  # noqa: E402
import kardea_ha_satelity as s  # noqa: E402

from testy import pomoc_moduly as p  # noqa: E402

from rd.stroj import len_cita  # noqa: E402

VYBER = "select.vzor_obyvacka_asistentka"
CIT = "select.vzor_obyvacka_citlivost"
JEDNOTKA = "assist_satellite.vzor_obyvacka"
KLUC = "satelit-vzor_obyvacka-"


def profil(slovo="okay nabu"):
    vzor = p.vzor()
    return p.uprav(vzor, asistentka=dataclasses.replace(vzor.asistentka, budiace_slovo=slovo))


class FalosnyHa:
    """Zariadenia, entity a stavy v tvare, v akom ich vracia Home Assistant; mení sa len volaním služby."""

    def __init__(self, miestnosti=("obyvacka",)):
        self.zariadenia, self.entity, self.su, self.konf, self.zmeny, self.zvuky = [], [], {}, {}, [], []
        self.skuska_stav, self.chyby = "success", set()
        for m in miestnosti:
            self.pridaj(m)

    def pridaj(self, m):
        cislo, jednotka = f"zar-{m}", f"assist_satellite.vzor_{m}"
        self.zariadenia.append({"id": cislo, "name": f"Jednotka {m}", "name_by_user": None, "area_id": f"vzor_{m}"})
        vyber, cit = f"select.vzor_{m}_asistentka", f"select.vzor_{m}_citlivost"
        self.entity += [{"entity_id": jednotka, "device_id": cislo, "area_id": None, "disabled_by": None},
                        {"entity_id": vyber, "device_id": cislo, "translation_key": "pipeline", "unique_id": f"{m}-pipeline"},
                        {"entity_id": cit, "device_id": cislo, "translation_key": None, "unique_id": f"{m}-citlivost"}]
        self.su |= {jednotka: {"state": "idle", "attributes": {}},
                    vyber: {"state": "preferred", "attributes": {"options": ["preferred", "Kardea", "Iná"]}},
                    cit: {"state": s.CITLIVOST[0], "attributes": {"options": list(s.CITLIVOST)}}}
        self.konf[jednotka] = {"available_wake_words": [{"id": "okay_nabu", "wake_word": "Okay Nabu"},
                                                        {"id": "hey_jarvis", "wake_word": "Hey Jarvis"}],
                               "active_wake_words": ["okay_nabu"], "pipeline_entity_id": vyber}

    def __call__(self, adresa, tajomstva):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *chyba):
        return False

    async def zavolaj(self, typ, cas=30, **polia):
        if typ == "config/device_registry/list":
            return copy.deepcopy(self.zariadenia)
        if typ == "config/entity_registry/list":
            return copy.deepcopy(self.entity)
        if typ == "get_states":
            return [{"entity_id": e, **copy.deepcopy(v)} for e, v in self.su.items()]
        if typ == "call_service":
            entita, volba = polia["target"]["entity_id"], polia["service_data"]["option"]
            assert (polia["domain"], polia["service"]) == ("select", "select_option")
            self.zmeny.append((entita, volba))
            self.su[entita]["state"] = volba
            return None
        if polia.get("entity_id") in self.chyby:
            raise s.ChybaHa("Entity not found")
        if typ == "assist_satellite/get_configuration":
            return copy.deepcopy(self.konf[polia["entity_id"]])
        if typ == "assist_satellite/test_connection":
            self.zvuky.append(polia["entity_id"])
            return {"status": self.skuska_stav}
        raise AssertionError(typ)


@pytest.fixture(autouse=True)
def pamat(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "STAV", tmp_path / "stav" / "satelity.json")
    return s.STAV


def beh(ha, menit=True, pr=None, miestnost=None):
    kod, z = asyncio.run(s.priprav(menit, pr or profil(), "vzor", miestnost, spojenie=ha))
    return kod, {x["id"]: x for x in z}


def test_bez_jednotky_je_v_poriadku_a_povie_co_ide(pamat):
    kod, z = beh(FalosnyHa(()))
    assert kod == 0 and "v aplikácii" in z["satelity"]["co"] and not pamat.exists()


def test_over_nic_nemeni_nastav_raz_a_druhy_beh_nic(pamat):
    ha = FalosnyHa()
    kod, z = beh(ha, False)
    assert kod == 1 and ha.zmeny == [] and ha.zvuky == [] and not pamat.exists()
    assert not z[KLUC + "asistentka"]["ok"] and not z[KLUC + "citlivost"]["ok"]
    kod, z = beh(ha)
    assert kod == 0, z
    assert ha.zmeny == [(VYBER, "Kardea"), (CIT, "Very sensitive")] and ha.zvuky == []
    assert "v obývačke" in z[KLUC + "izba"]["co"]
    zapisane, cas = pamat.read_bytes(), pamat.stat().st_mtime_ns
    ha.zmeny.clear()
    assert beh(ha)[0] == 0 and beh(ha, False)[0] == 0
    assert ha.zmeny == [] and pamat.read_bytes() == zapisane and pamat.stat().st_mtime_ns == cas


@pytest.mark.parametrize("vie", [3, 1, None])
def test_jednotka_ktora_nepocuva_dalej_nehlasi_poruchu(vie):
    ha = FalosnyHa()
    ha.su[JEDNOTKA]["attributes"] = {} if vie is None else {"supported_features": vie}
    kod, z = beh(ha)
    assert kod == 0 and KLUC + "pocuvanie" not in z


def test_po_zmene_mena_prejde_jednotka_na_nove(tmp_path, monkeypatch):
    monkeypatch.setattr(kardea_ha_povely, "ASISTENTKA", tmp_path / "asistentka.json")
    ha, vzor = FalosnyHa(), profil()
    beh(ha)
    ha.zmeny.clear()
    iris = p.uprav(vzor, asistentka=dataclasses.replace(vzor.asistentka, meno="Iris"))
    kod, z = beh(ha, pr=iris)                                          # Home Assistant nové meno ešte neponúka
    assert kod == 1 and ha.zmeny == [] and "08-hlas" in z[KLUC + "asistentka"]["rada"]
    ha.su[VYBER]["attributes"]["options"].append("Iris")
    assert beh(ha, pr=iris)[0] == 0 and ha.zmeny == [(VYBER, "Iris")]


def test_volbu_cloveka_necha_aj_ked_potom_citlivost_znizi():
    ha = FalosnyHa()
    beh(ha)
    ha.su[CIT]["state"], ha.su[VYBER]["state"] = s.CITLIVOST[0], "Iná"
    ha.zmeny.clear()
    kod, z = beh(ha)
    assert kod == 0 and ha.zmeny == [] and "nemením" in z[KLUC + "citlivost"]["co"] and "Iná" in z[KLUC + "asistentka"]["co"]


@pytest.mark.parametrize("volba", s.CITLIVOST[1:])
def test_citlivost_ktoru_clovek_zvysil_neznizi_ani_neskor(volba):
    ha = FalosnyHa()
    ha.su[CIT]["state"] = volba
    assert beh(ha)[0] == 0 and ha.zmeny == [(VYBER, "Kardea")]
    ha.su[CIT]["state"] = s.CITLIVOST[0]                      # potom ju sám stíšil
    assert beh(ha)[0] == 0 and ha.zmeny == [(VYBER, "Kardea")]


def test_bez_asistentky_kardea_posle_na_krok_hlas():
    ha = FalosnyHa()
    ha.su[VYBER]["attributes"]["options"] = ["preferred"]
    kod, z = beh(ha)
    assert kod == 1 and "08-hlas" in z[KLUC + "asistentka"]["rada"] and (VYBER, "Kardea") not in ha.zmeny


def test_jednotka_mimo_miestnosti_povie_jednou_vetou_s_menom():
    ha = FalosnyHa()
    ha.zariadenia[0].update(area_id=None, name_by_user="Mikrofón pri okne")
    kod, z = beh(ha)
    co = z[KLUC + "izba"]["co"]
    assert kod == 1 and co.count(".") == 1 and "„Mikrofón pri okne“" in co and "oblasť" in z[KLUC + "izba"]["rada"]


def test_jednotka_ktoru_profil_nepozna_si_pyta_novy_navrh():
    bez = profil()
    bez = p.uprav(bez, miestnosti=tuple(p.uprav(m, satelit=None) for m in bez.miestnosti))
    kod, z = beh(FalosnyHa(), pr=bez)
    assert kod == 0 and "navrh-profilu" in z[KLUC + "izba"]["co"]
    assert "navrh-profilu" not in beh(FalosnyHa())[1][KLUC + "izba"]["co"]


@pytest.mark.parametrize("slovo, sedi", [("okay nabu", True), ("Okay, Nabu!", True), ("hej kardea", False)])
def test_budiace_slovo_ostane_na_jednotke_a_ine_v_profile_krok_nezdrzi(slovo, sedi, pamat):
    ha = FalosnyHa()
    kod, z = beh(ha, pr=profil(slovo))
    co = z[KLUC + "slovo"]["co"]
    assert kod == 0 and z[KLUC + "slovo"]["ok"] and co.count(".") == 1
    assert "počúva na „Okay Nabu“" in co and "„Hey Jarvis“" in co and "na stránke zariadenia" in co
    assert ("nie na „hej kardea“ z profilu" in co) is not sedi
    assert ha.konf[JEDNOTKA]["active_wake_words"] == ["okay_nabu"]
    assert json.loads(pamat.read_text(encoding="utf-8"))["slova"] == {JEDNOTKA: ["Okay Nabu"]}      # odtiaľ ho vezme doklad


def test_co_musi_urobit_clovek_ma_znacku():
    ha = FalosnyHa()
    ha.konf[JEDNOTKA]["active_wake_words"] = []
    ha.zariadenia[0]["area_id"] = None
    kod, z = beh(ha)
    assert kod == 1 and [i for i, x in z.items() if x.get("caka") == "clovek"] == [KLUC + "izba", KLUC + "slovo"]
    ha.su[JEDNOTKA]["state"] = "unavailable"
    assert beh(ha)[1][KLUC + "spojenie"]["caka"] == "clovek"
    ha = FalosnyHa()
    assert not any(x.get("caka") for x in beh(ha, False)[1].values())          # asistentku a citlivosť dorobí krok


def test_vypnute_a_neohlasene_budiace_slovo():
    ha = FalosnyHa()
    ha.konf[JEDNOTKA]["active_wake_words"] = []
    assert not beh(ha)[1][KLUC + "slovo"]["ok"]
    ha.konf[JEDNOTKA]["available_wake_words"] = []
    z = beh(ha)[1][KLUC + "slovo"]
    assert z["ok"] and "neoverujem" in z["co"]


def test_zvuk_len_pri_skuske_a_len_v_tej_miestnosti():
    ha = FalosnyHa(("obyvacka", "kuchyna"))
    assert beh(ha)[0] == 0 and beh(ha, False)[0] == 0 and ha.zvuky == []
    kod, z = beh(ha, miestnost=profil().miestnost("kuchyna"))
    assert kod == 0 and ha.zvuky == ["assist_satellite.vzor_kuchyna"] and z["satelit-vzor_kuchyna-skuska"]["ok"]
    ha.skuska_stav = "timeout"
    kod, z = beh(ha, miestnost=profil().miestnost("kuchyna"))
    assert kod == 1 and not z["satelit-vzor_kuchyna-skuska"]["ok"]
    ha.zvuky.clear()
    kod, z = beh(ha, miestnost=profil().miestnost("spalna"))
    assert kod == 1 and ha.zvuky == [] and "neprehrala" in z["skuska"]["co"]


def test_jednotka_bez_skusky_to_povie():
    class BezOznamov(FalosnyHa):
        async def zavolaj(self, typ, cas=30, **polia):
            if typ == "assist_satellite/test_connection":
                raise s.ChybaHa("Entity does not support announce")
            return await super().zavolaj(typ, cas, **polia)
    kod, z = beh(BezOznamov(), miestnost=profil().miestnost("obyvacka"))
    assert kod == 1 and "neprijala" in z[KLUC + "skuska"]["co"]


def test_nedostupna_a_pokazena_jednotka_nezastavia_ostatne():
    ha = FalosnyHa(("obyvacka", "kuchyna", "detska"))
    ha.su[JEDNOTKA]["state"] = "unavailable"
    ha.chyby.add("assist_satellite.vzor_kuchyna")
    kod, z = beh(ha)
    assert kod == 1 and not z[KLUC + "spojenie"]["ok"] and KLUC + "asistentka" not in z
    assert not z["satelit-vzor_kuchyna-nastavenie"]["ok"]
    assert ha.zmeny == [("select.vzor_detska_asistentka", "Kardea"), ("select.vzor_detska_citlivost", "Very sensitive")]


def test_vypnutu_jednotku_v_home_assistante_necha():
    ha = FalosnyHa()
    ha.entity[0]["disabled_by"] = "user"
    assert beh(ha)[1].keys() == {"satelity"} and ha.zmeny == []


def test_nedostupny_home_assistant_a_pokazena_pamat(pamat):
    class Mrtvy(FalosnyHa):
        async def __aenter__(self):
            raise ConnectionRefusedError
    kod, z = beh(Mrtvy())
    assert kod == 3 and not z["spojenie"]["ok"]
    pamat.parent.mkdir(parents=True)
    pamat.write_text("nie je to json", encoding="utf-8")
    ha = FalosnyHa()
    assert beh(ha)[0] == 3 and ha.zmeny == []                 # bez pamäti radšej nič nezdvíha


def test_prikazovy_riadok(monkeypatch, tmp_path, capsys):
    assert s.main([]) == 2 and s.main(["over", "--skuska", "obyvacka"]) == 2
    monkeypatch.setattr(s, "ETC", tmp_path)
    hotovy = profil()
    monkeypatch.setattr(s.kardea_domacnost, "nacitaj", lambda: hotovy)
    capsys.readouterr()
    assert s.main(["over"]) == 3 and "token" in json.loads(capsys.readouterr().out)[0]["co"]
    (tmp_path / "ha_token").write_text("vzor", encoding="utf-8")
    volane = []

    async def falosny(menit, pr, token, miestnost):
        volane.append((menit, miestnost and miestnost.id))
        return 0, []
    monkeypatch.setattr(s, "priprav", falosny)
    assert s.main(["nastav", "--skuska", "Obývačka"]) == 0 and s.main(["over"]) == 0
    assert volane == [(True, "obyvacka"), (False, None)]
    capsys.readouterr()
    assert s.main(["nastav", "--skuska", "pivnica"]) == 2 and "obyvacka" in json.loads(capsys.readouterr().out)[0]["rada"]
    assert len(volane) == 2


def test_cita_len_over():
    cesta = "/opt/kardea/bin/kardea_ha_satelity.py"
    assert len_cita([cesta, "over"]) and not len_cita([cesta, "nastav"])
    assert not len_cita([cesta, "nastav", "--skuska", "obyvacka"])


# --- strážca v module hlas ---------------------------------------------------------------------

OBNOVA = "homeassistant.reload_config_entry"


def dom():
    """Jednotka, ktorú profil nepozná, sa stráži rovnako. Obnova sama stav nemení, ako keď nepomôže."""
    return p.Dom(stavy={JEDNOTKA: {"stav": "idle", "oblast": "vzor_obyvacka"},
                        "assist_satellite.vzor_nova": {"stav": "idle"}}, moduly=("hlas",))


def obnovy(d):
    return [u["entity_id"][0] for _, u in d.sluzby_volane(OBNOVA)]


def spravy(d):
    """Texty o zaseknutej jednotke, každý v čase raz bez ohľadu na počet telefónov."""
    return sorted({(cas, u["message"]) for cas, _, u in d.volania if "ostala visieť" in str(u.get("message", ""))})


def zasekni(d, stav, jednotka=JEDNOTKA):
    d.zmen(jednotka, "idle")
    d.zmen(jednotka, stav)
    d.cakaj({"listening": 121, "responding": 601}[stav] + 59)


@pytest.mark.parametrize("stav", ["listening", "responding"])
def test_zaseknutu_obnovi_dvakrat_za_hodinu_a_potom_to_povie_raz(stav):
    d = dom()
    zasekni(d, stav)
    zasekni(d, stav)
    assert obnovy(d) == [JEDNOTKA, JEDNOTKA] and spravy(d) == []
    zasekni(d, stav)
    assert len(obnovy(d)) == 2 and len(spravy(d)) == 1 and "v obývačke" in spravy(d)[0][1]
    d.cakaj(1800)                                             # stále visí, znova to nehovorí
    assert len(obnovy(d)) == 2 and len(spravy(d)) == 1


def test_ked_obnova_nic_nezmeni_pocka_pred_dalsim_pokusom():
    d = dom()
    d.zmen(JEDNOTKA, "listening")
    d.cakaj(119)
    assert obnovy(d) == []
    d.cakaj(61)
    assert len(obnovy(d)) == 1                                # pokus v druhej minúte, v tretej ešte nič
    d.cakaj(59)
    assert len(obnovy(d)) == 1
    d.cakaj(1)
    assert len(obnovy(d)) == 2 and spravy(d) == []
    d.cakaj(119)
    assert spravy(d) == []
    d.cakaj(61)
    assert len(obnovy(d)) == 2 and len(spravy(d)) == 1


def test_sprava_o_zaseknutej_jednotke_ktora_neodisla_pride_neskor_a_raz():
    d = dom()
    d.spadne = frozenset({("script.redimo_domov_napis", None)})
    d.zmen(JEDNOTKA, "listening")
    d.cakaj(600)
    assert len(obnovy(d)) == 2 and spravy(d) == []
    d.spadne = frozenset()
    d.cakaj(60)
    assert len(spravy(d)) == 1
    d.cakaj(1200)
    assert len(spravy(d)) == 1


def test_po_hodine_smie_obnovit_znova():
    d = dom()
    zasekni(d, "listening")
    zasekni(d, "listening")
    d.zmen(JEDNOTKA, "idle")
    d.cakaj(3700)
    zasekni(d, "listening")
    assert len(obnovy(d)) == 3 and spravy(d) == []


def test_kazda_jednotka_ma_svoje_pocitadlo():
    d = dom()
    zasekni(d, "listening")
    zasekni(d, "listening")
    d.zmen(JEDNOTKA, "idle")
    zasekni(d, "responding", jednotka="assist_satellite.vzor_nova")
    assert obnovy(d) == [JEDNOTKA, JEDNOTKA, "assist_satellite.vzor_nova"] and spravy(d) == []


def test_chyba_pri_obnove_nezastavi_druhu_jednotku_ani_spravu():
    jednotky = (JEDNOTKA, "assist_satellite.vzor_nova")

    def dej():
        d = dom()
        for e in jednotky:
            d.zmen(e, "listening")
        d.cakaj(600)
        return d

    def slub(d, povel):
        assert [d.poslane.count((OBNOVA, e)) for e in jednotky] == [2, 2]
        assert povel == ("script.redimo_domov_napis", None) or len({text for _, text in spravy(d)}) == 2, spravy(d)
    p.kazdy_povel(dej, slub, okrem=[("persistent_notification.create", None)])


def test_kratke_a_bezne_stavy_necha():
    d = dom()
    for stav in ("listening", "processing", "responding"):
        d.zmen(JEDNOTKA, stav)
        d.cakaj(59)
    d.zmen(JEDNOTKA, "processing")                            # premýšľanie nie je zaseknutie
    d.cakaj(600)
    d.zmen(JEDNOTKA, "responding")                            # dlhá odpoveď ani rozprávka tiež nie
    d.cakaj(595)
    d.zmen(JEDNOTKA, "idle")
    d.cakaj(600)
    assert obnovy(d) == []
