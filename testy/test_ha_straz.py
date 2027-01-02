"""Strážca a žiadosti s potvrdením: integrácia redimo_domov nad falošným Home Assistantom z pomoc_ha.py."""
import asyncio
import copy
import functools
import json
import re
import sys
from types import SimpleNamespace

import pytest

from testy import pomoc_ha as ph
from testy.pomoc_ha import ASISTENTI, Hass, HomeAssistantError, Kontext, integracia
from testy.pomoc_moduly import bohata as bohaty_profil, km, nacitane, uprav

JANA, PETER, CUDZI = "ucet-jana", "ucet-peter", "ucet-cudzi"
VSETKO = ["alarm", "brany", "ohrev", "ventily", "zamky"]
OSOBY = [{"id": "jana", "meno": "Jana", "entita": "device_tracker.vzor_jana", "vlastnik": True}]
PETROV = {"id": "peter", "meno": "Peter", "entita": "person.peter", "vlastnik": False}
VCHOD, GARAZ = "lock.vzor_vchod", "cover.vzor_garaz"


def nastavenie(*povolene, **dalsie):
    return {"povolene": list(povolene), "osoby": OSOBY, "tlacidla": [], "brany_s_ochranou": [],
            "miestnosti": {"vzor_obyvacka": {"id": "obyvacka", "nazov": "Obývačka", "hovori": True},
                           "vzor_pivnica": {"id": "pivnica", "nazov": "Pivnica", "hovori": False}}, **dalsie}


def domacnost():
    ha = Hass()
    ha.obyvacka, ha.chodba = ha.izba("vzor_obyvacka", "Obývačka HA"), ha.izba("vzor_chodba", "Chodba")
    ha.izba("vzor_pivnica", "Pivnica HA")
    ha.pridaj(VCHOD, "Predné dvere", "locked", supported_features=0)
    ha.pridaj(GARAZ, "Garáž", "closed", trieda="garage", supported_features=3)
    ha.pridaj("light.vzor_a", "Lampa", "off")
    ha.telefon("jana", JANA, "device_tracker.vzor_jana")
    return ha


async def spusti(ha, modul, dane=None, **config):
    assert await modul.async_setup(ha, {"redimo_domov": nastavenie() if dane is None else dane, **config}) is True
    for f in ha.po_starte:
        await f(ha)
    return ha.data["redimo_domov"]


def beh(monkeypatch, praca, *povolene, ha=None, dane=None, zmeny=None, **dalsie):
    """Spustí integráciu a na nej asynchrónnu skúšku praca(ha, domov, modul)."""
    async def cele():
        h, modul = ha or domacnost(), integracia(monkeypatch, **(zmeny or {}))
        domov = await spusti(h, modul, dane or nastavenie(*povolene, **dalsie))
        await praca(h, domov, modul)
        await h.dokonci()
    asyncio.run(cele())


async def povedz(ha, co, zariadenie="", odkial=None, zamer=None, **sloty):
    """Veta alebo nástroj AI, oboje ide cez zámer. Vráti odpoveď."""
    zamer = zamer or ("Poziadaj" if co in ("odomkni", "otvor", "vypni_alarm", "zapni_ohrev") else "Zabezpec")
    sloty = {k: {"value": v} for k, v in {"co": co, "zariadenie": zariadenie, **sloty}.items() if v}
    odpoved = ph.Odpoved()
    await ha.zamery["RedimoDomov" + zamer].async_handle(SimpleNamespace(
        slots=sloty, device_id=odkial, context=Kontext("ucet-hlasu"), create_response=lambda: odpoved))
    return odpoved


def ziadosti_v_telefone(ha, telefon="telefon-jana"):
    return [o for o in ha.oznamy if o["komu"] == telefon and "actions" in o]


def znacka(ha, ano=True, ktora=-1, telefon="telefon-jana"):
    return ziadosti_v_telefone(ha, telefon)[ktora]["actions"][0 if ano else 1]["action"]


async def tukni(ha, akcia, ucet=JANA):
    ha.udalost("mobile_app_notification_action", {"action": akcia}, Kontext(ucet))
    await ha.dokonci()


def otvorene(ha):
    return [v for v in ha.volania if not v[0].endswith((".lock", ".close_cover", ".turn_off"))]


# --- strážca --------------------------------------------------------------------------------------------------

def test_citlive_nedostane_ziadny_asistent_ani_ked_je_v_ponuke(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.pridaj("climate.vzor_kotol", "Kotol", "heat", max_temp=70, temperature_unit="°C")
        ha.pridaj("climate.vzor_izba", "Izba", "heat", max_temp=30, temperature_unit="°C")
        ha.pridaj("button.vzor_x", "Otvor vchod")
        ha.pridaj("switch.vzor_bojler", "Bojler")
        assert not ha.pytaj("switch.vzor_bojler")
        ha.pridaj("switch.vzor_ventilator", "Ventilátor")
        assert ha.pytaj("switch.vzor_ventilator")
        for asistent in ASISTENTI:
            assert not any(ha.pytaj(eid, asistent) for eid in (VCHOD, GARAZ, "climate.vzor_kotol", "button.vzor_x"))
            assert ha.pytaj("light.vzor_a", asistent) is True and ha.pytaj("climate.vzor_izba", asistent) is True
            assert ha.ponuka.async_get_should_expose(asistent, VCHOD) is False
        ha.pridaj("light.vzor_b", "Neponúknutá", ponuka=False)
        assert ha.pytaj("light.vzor_b") is False
    beh(monkeypatch, skuska, *VSETKO)                       # ani povolenie všetkého na tom nič nemení


def test_zmena_medzi_dvoma_povelmi_plati_hned(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.pridaj("switch.vzor_1", "Spínač 1")
        ha.pridaj("switch.vzor_2", "Spínač 2")
        ha.pridaj("light.vzor_skupina", "Večer", entity_id=["light.vzor_a"])
        ha.pridaj("scene.vzor_a", "Film", entity_id=["light.vzor_a"])
        nevinne = ("switch.vzor_1", "switch.vzor_2", "light.vzor_skupina", "scene.vzor_a")
        assert all(ha.pytaj(e) for e in nevinne)
        ha.stav("switch.vzor_1", "off", friendly_name="Brána")
        ha.register["switch.vzor_2"].polia["aliases"] = [None, "Bzučiak"]
        ha.udalost("entity_registry_updated", {"action": "update", "changes": {"aliases": [None]}})
        for e in nevinne[2:]:
            ha.stav(e, "on", friendly_name="Večer", entity_id=["light.vzor_a", VCHOD])
        assert not any(ha.pytaj(e) for e in nevinne)
    beh(monkeypatch, skuska)


def test_zmena_skriptu_plati_hned_aj_bez_udalosti(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.skript("script.vzor_a", "Večer", {"action": "light.turn_on", "target": {"entity_id": "light.vzor_a"}})
        ha.skript("script.vzor_b", "Odchod", {"action": "script.vzor_a"})
        assert ha.pytaj("script.vzor_a") and ha.pytaj("script.vzor_b")
        ha.data["script"].entities[0].raw_config = {"sequence": [{"action": "lock.unlock", "target": {"entity_id": VCHOD}}]}
        assert not ha.pytaj("script.vzor_a") and not ha.pytaj("script.vzor_b")
        ha.data["script"].entities[0].raw_config = None                     # nedá sa prečítať, teda nevedno
        assert not ha.pytaj("script.vzor_a")
    beh(monkeypatch, skuska)


def test_chyba_znamena_nie_a_neopakuje_sa_stokrat(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.pridaj("switch.vzor_1", "Spínač 1")
        volania, povodne = [], modul.straz.zostav_dom
        monkeypatch.setattr(modul.straz, "zostav_dom", lambda *a: volania.append(1) or povodne(*a))
        id_ = ha.register["switch.vzor_1"].polia.pop("entity_id")
        ha.udalost("entity_registry_updated", {"action": "update", "changes": {"name": None}})
        assert not any(ha.pytaj("switch.vzor_1") for _ in range(100)) and len(volania) == 1
        assert ha.pytaj("light.vzor_a") and not ha.pytaj(VCHOD)
        ha.register["switch.vzor_1"].polia["entity_id"] = id_
        ha.udalost("entity_registry_updated", {"action": "update", "changes": {"name": None}})
        assert ha.pytaj("switch.vzor_1")
        ha.ponuka.ulozene = None                                            # zlyhá aj samotný Home Assistant
        assert ha.pytaj("light.vzor_a") is False
    beh(monkeypatch, skuska)


def test_stovky_entit_sa_zaradia_raz(monkeypatch):
    async def skuska(ha, domov, modul):
        for i in range(600):
            ha.pridaj(f"switch.vzor_{i}", f"Zásuvka {i}")
        volania, povodne = [], modul.straz.zostav_dom
        monkeypatch.setattr(modul.straz, "zostav_dom", lambda *a: volania.append(1) or povodne(*a))
        for _ in range(3):
            assert all(ha.pytaj(f"switch.vzor_{i}") for i in range(600))
            ha.stav("switch.vzor_1", "on")                                  # samotné zapnutie zaradenie nemení
            ha.udalost("entity_registry_updated", {"action": "update", "changes": {"options": {}}})
        assert len(volania) == 1
    beh(monkeypatch, skuska)


def test_samokontrola_pozna_ze_sa_home_assistant_zmenil(monkeypatch):
    def ina_cesta(hass, asistent, eid):                                     # nová verzia sa už obalu nepýta
        return hass.ponuka.ulozene.get((asistent, eid), False)

    async def skuska(ha, domov, modul):
        assert not any(ha.ponuka.ulozene[a, eid] for a in ASISTENTI for eid in (VCHOD, GARAZ))
        assert all(ha.ponuka.ulozene[a, "light.vzor_a"] for a in ASISTENTI) and not any(ha.ponuka.nove.values())
        assert ha.opravy["straz"]["translation_key"] == "straz"
        ha.ponuka.ulozene["conversation", VCHOD] = True
        stav = await domov.stav()                                           # aj neskoršia kontrola z mozgu ju stiahne
        assert stav["straz"] is False and not ha.ponuka.ulozene["conversation", VCHOD]
    beh(monkeypatch, skuska, zmeny={"components__homeassistant": {"async_should_expose": ina_cesta}})


@pytest.mark.parametrize("zmeny", [{"helpers__area_registry": {}}, {"components__script__llm": None}])
def test_ked_sa_strazca_neda_nacitat_citlive_zmizne_z_ponuky(monkeypatch, zmeny):
    async def skuska(ha, domov, modul):
        assert "straz" in ha.opravy and not any(ha.ponuka.ulozene[a, eid] for a in ASISTENTI for eid in (VCHOD, GARAZ))
        assert ha.ponuka.ulozene["conversation", "light.vzor_a"] is True
        assert (await domov.stav())["straz"] is False
    beh(monkeypatch, skuska, zmeny=zmeny)


def test_v_poriadku_je_bez_opravy(monkeypatch):
    async def skuska(ha, domov, modul):
        assert ha.opravy == {}
        assert await domov.stav() == {"straz": True, "ziadosti": True, "obchadzky": [], "potvrdia": ["Jana"],
                                      "nepotvrdia": ["Peter"], "tlacidlo": False, "zle_tlacidla": [], "spustace": [],
                                      "spustace_neiste": [],
                                      "clenovia": {"zalozena": False, "spojeny": False, "clenov": 0, "ucet": False,
                                                   "potvrdi": False, "spravcovia_navyse": []}}
    beh(monkeypatch, skuska, osoby=[*OSOBY, PETROV])


def test_ai_neobide_ponuku_nastrojmi(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.skript("script.vzor_a", "Večer", {"action": "light.turn_on", "target": {"entity_id": "light.vzor_a"}})
        kontext = SimpleNamespace(assistant="conversation")
        skript = modul.straz.ScriptTool("vzor_a")
        assert await skript.async_call(ha, None, kontext) == "spustené"
        ha.data["script"].entities[0].raw_config = {"sequence": [{"action": "lock.unlock"}]}      # po ponúknutí nástroja
        with pytest.raises(HomeAssistantError):
            await skript.async_call(ha, None, kontext)
        ha.pridaj("switch.vzor_brana", "Brána")

        async def akcia(meno, **ciel):
            return await modul.straz.CallActionTool().async_call(
                ha, SimpleNamespace(tool_args={"action": meno, **ciel}), kontext)
        ha.volania.clear()
        for meno, ciel in (("lock.unlock", {"target": {"entity_id": VCHOD}}), ("Lock.Open", {}),
                           ("homeassistant.turn_on", {"data": {"entity_id": "switch.vzor_brana"}}),
                           ("cover.open_cover", {"target": {"entity_id": "{{ 'cover.vzor_garaz' }}"}}),
                           ("script.vzor_a", {}), ("shell_command.x", {})):
            with pytest.raises(HomeAssistantError):
                await akcia(meno, **ciel)
        assert ha.volania == [] and await akcia("light.turn_on", target={"entity_id": "light.vzor_a"}) == "spustené"
    beh(monkeypatch, skuska, *VSETKO)


# --- skripty modulov, ktoré na to modul určil -----------------------------------------------------------------

ODCHOD, POSLI = "script.redimo_domov_odchod_odchadzame", "script.redimo_domov_posli"


@functools.cache                       # zloženie modulov trvá sekundy; každý test dostane vlastnú kópiu
def jadro():
    """Balíky zapnutých modulov tak, ako ich dostane Home Assistant, a zoznam pre strážcu."""
    d, moduly = bohaty_profil(), nacitane()
    d = uprav(d, suhlasy={**d.suhlasy, "prosba": True})
    plan = km.rozvrh(d, moduly)
    subory = km.subory_domacnosti(d, moduly, plan)[0]
    skripty = km.skripty_modulov(plan, subory)
    baliky = [km.nacitaj_yaml(subory[km.cesty(i)["balik"]], i) for i in plan.nasadit]
    return skripty, km.skripty_pre_ai(moduly, plan, skripty), baliky


def s_jadrom():
    skripty, zoznam, baliky = copy.deepcopy(jadro())
    ha = domacnost()
    for balik in baliky:
        for eid, h in ((f"input_boolean.{k}", h) for k, h in balik.get("input_boolean", {}).items()):
            ha.pridaj(eid, h["name"])
        for a in balik.get("automation", []):
            ha.automatizacia("automation." + a["id"], a["alias"], a)
    for eid, config in skripty.items():
        ha._komponent("script", eid, config["alias"], config)
    return ha, zoznam


async def ai(ha, modul, eid, **data):
    """Tri cesty AI k skriptu: vlastný nástroj, ľubovoľná akcia a zapnutie entity. Vráti, ktoré prešli."""
    kontext, preslo = SimpleNamespace(assistant="conversation"), []
    for nastroj, args in ((modul.straz.ScriptTool(eid.partition(".")[2]), data),
                          (modul.straz.CallActionTool(), {"action": eid, "data": data}),
                          (modul.straz.CallActionTool(), {"action": "script.turn_on", "target": {"entity_id": eid},
                                                          "data": {"variables": data}})):
        try:
            await nastroj.async_call(ha, SimpleNamespace(tool_args=args), kontext)
            preslo.append(True)
        except HomeAssistantError:
            preslo.append(False)
    return preslo


def test_skripty_ktore_modul_urcil_pre_ai_pusti_strazca_hlasu_aj_ai(monkeypatch):
    ha, zoznam = s_jadrom()

    async def skuska(ha, domov, modul):
        assert set(zoznam) == {s for m in nacitane().values() for s in m.pre_ai}
        assert [eid for eid in zoznam if not ha.pytaj(eid)] == []
        for eid in zoznam:
            assert await ai(ha, modul, eid) == [True] * 3, eid
        # Pomocné skripty na zozname nie sú, ovládajú to, čo im niekto podá.
        pomocne = {e.entity_id for e in ha.data["script"].entities} - set(zoznam)
        assert POSLI in pomocne and not ha.pytaj(POSLI) and await ai(ha, modul, POSLI) == [False] * 3
        assert not ha.pytaj("script.redimo_domov_svetla_prepni") and ha.opravy == {}
    beh(monkeypatch, skuska, ha=ha, dane=nastavenie(skripty=zoznam))


def zmen_obsah(eid, krok):
    def zmena(ha, zoznam):
        next(e for e in ha.data["script"].entities if e.entity_id == eid).raw_config["sequence"].append(krok)
    return zmena


def cudzi_skript(ha, zoznam):
    """Človek si pod menom nášho skriptu urobil vlastný; náš premenoval."""
    ha.skript(ODCHOD, "Odchádzame", {"action": "script.turn_on", "target": {"entity_id": POSLI}})


def vypnuty_modul(ha, zoznam):
    del zoznam[ODCHOD]


def premenovany(ha, zoznam):
    """Služba script.redimo_domov_posli patrí premenovanému skriptu, pod jeho starým menom môže byť hocičo."""
    ha.register["script.moj"] = ph.Entita("script.moj", platform="script", unique_id="redimo_domov_posli")


def zly_zoznam(ha, zoznam):
    zoznam[ODCHOD] = zoznam[ODCHOD][0]


@pytest.mark.parametrize("zmena", [
    zmen_obsah(ODCHOD, {"delay": 1}), zmen_obsah(POSLI, {"delay": 1}), cudzi_skript, vypnuty_modul, premenovany, zly_zoznam],
    ids=["zmeneny_obsah", "zmeneny_pomocny_skript", "cudzi_skript", "vypnuty_modul", "premenovany_skript", "zly_zoznam"])
def test_iny_skript_nez_ten_z_vydania_sa_posudi_ako_doteraz(monkeypatch, zmena):
    ha, zoznam = s_jadrom()
    zmena(ha, zoznam)

    async def skuska(ha, domov, modul):
        assert not ha.pytaj(ODCHOD) and await ai(ha, modul, ODCHOD) == [False] * 3
        assert ha.pytaj("script.redimo_domov_svetla_zhasni")                   # ostatné platia ďalej
        assert (await domov.stav())["straz"] is True
    beh(monkeypatch, skuska, ha=ha, dane=nastavenie(skripty=zoznam))


def test_skript_s_podobnym_menom_ani_odtlacok_z_cudzieho_mena_nic_neotvori(monkeypatch):
    from triedenie import odtlacok
    ha, zoznam = s_jadrom()
    podobny = "script.redimo_domov_odchod_odchadzame_2"
    ha._komponent("script", podobny, "Odchádzame", next(e for e in ha.data["script"].entities if e.entity_id == ODCHOD).raw_config)
    ha.skript("script.vzor_a", "Večer", {"action": "{{ x }}"})
    zoznam["script.vzor_a"] = [odtlacok("script.vzor_a", {"script.vzor_a": {}})]

    async def skuska(ha, domov, modul):
        for eid in (podobny, "script.vzor_a"):
            assert not ha.pytaj(eid) and await ai(ha, modul, eid) == [False] * 3
    beh(monkeypatch, skuska, ha=ha, dane=nastavenie(skripty=zoznam))


def test_zmena_za_behu_skript_hned_zoberie_a_vrati(monkeypatch):
    ha, zoznam = s_jadrom()

    async def skuska(ha, domov, modul):
        skript = next(e for e in ha.data["script"].entities if e.entity_id == POSLI)
        povodny = skript.raw_config
        assert ha.pytaj(ODCHOD)
        skript.raw_config = {**povodny, "sequence": [{"action": "lock.unlock"}]}
        assert not ha.pytaj(ODCHOD)
        skript.raw_config = povodny
        assert ha.pytaj(ODCHOD)
    beh(monkeypatch, skuska, ha=ha, dane=nastavenie(skripty=zoznam))


def test_odtlacok_neprekryje_to_co_je_isto_citlive(monkeypatch):
    """Aj keby vydanie alebo profil dali do skriptu bránu, a keď rodina na odchod naviazala odomknutie."""
    from triedenie import odtlacok
    ha, zoznam = s_jadrom()
    brana, zasuvka = "script.redimo_domov_x", "script.redimo_domov_y"
    ha.pridaj("switch.vzor_kotol", "Kotol")
    ha.skript(brana, "Večer", OTVOR)
    ha.skript(zasuvka, "Ráno", {"action": "homeassistant.turn_on", "target": {"entity_id": ["light.vzor_a", "switch.vzor_kotol"]}})
    vsetky = dict(modul_skripty(ha))
    zoznam.update({eid: [odtlacok(eid, vsetky)] for eid in (brana, zasuvka)})

    async def skuska(ha, domov, modul):
        assert not ha.pytaj(brana) and not ha.pytaj(zasuvka) and ha.pytaj(ODCHOD)
        ha.automatizacia("automation.vzor_a", "Pusti upratovačku", {
            "triggers": [{"trigger": "state", "entity_id": "input_boolean.redimo_domov_odchod_prec"}],
            "actions": [{"action": "lock.unlock", "target": {"entity_id": VCHOD}}]})
        ha.udalost("automation_reloaded", {})
        assert not ha.pytaj(ODCHOD) and await ai(ha, modul, ODCHOD) == [False] * 3
    beh(monkeypatch, skuska, ha=ha, dane=nastavenie(skripty=zoznam))


def modul_skripty(ha):
    return [(e.entity_id, e.raw_config) for e in ha.data["script"].entities]


def test_ai_overenemu_skriptu_nepodsunie_cudziu_premennu(monkeypatch):
    ha, zoznam = s_jadrom()
    svetla = "script.redimo_domov_svetla_zapni"

    async def skuska(ha, domov, modul):
        akcia, kontext = modul.straz.CallActionTool(), SimpleNamespace(assistant="conversation")
        for args, smie in (
                ({"action": svetla, "data": {"kde": "Kuchyňa"}}, True),
                ({"action": svetla, "data": {"kde": "Kuchyňa", "zapnut": ["switch.vzor_kotol"]}}, False),
                ({"action": svetla, "data": "{{ x }}"}, False),
                ({"action": "script.turn_on", "target": {"entity_id": svetla}, "data": {"variables": {"zapnut": [GARAZ]}}}, False),
                ({"action": "homeassistant.turn_on", "data": {"entity_id": svetla, "variables": {"zapnut": [GARAZ]}}}, False)):
            if smie:
                assert await akcia.async_call(ha, SimpleNamespace(tool_args=args), kontext) == "spustené"
            else:
                with pytest.raises(HomeAssistantError):
                    await akcia.async_call(ha, SimpleNamespace(tool_args=args), kontext)
    beh(monkeypatch, skuska, ha=ha, dane=nastavenie(skripty=zoznam))


def test_novy_zoznam_plati_bez_restartu_a_necitatelny_nic_nepovoli(monkeypatch):
    ha, zoznam = s_jadrom()

    async def skuska(ha, domov, modul):
        odpovede = []
        prikaz = next(f for f in ha.prikazy if f.__name__ == "_ws_skripty")
        assert not ha.pytaj(ODCHOD)
        for yaml, smie in (({"redimo_domov": nastavenie(skripty=zoznam)}, True), ({"redimo_domov": nastavenie(skripty=["x"])}, False),
                           ({"redimo_domov": nastavenie(skripty=zoznam)}, True), ({}, False)):
            ha.yaml = yaml
            await prikaz(ha, SimpleNamespace(send_result=lambda *a: odpovede.append(a)), {"id": 7})
            assert ha.pytaj(ODCHOD) is smie
        assert odpovede == [(7,)] * 4
    beh(monkeypatch, skuska, ha=ha)


def test_zly_zoznam_skriptov_ziadosti_nevyradi(monkeypatch):
    async def skuska(ha, domov, modul):
        assert (await domov.stav())["ziadosti"] is True
        assert (await povedz(ha, "odomkni")).text == modul.vybavenie.zi.POSLANA
    beh(monkeypatch, skuska, "zamky", skripty="nezmysel")


VETA = {"trigger": "conversation", "command": ["pusti ma"]}
OTVOR = {"action": "cover.open_cover", "target": {"entity_id": GARAZ}}


def test_vlastna_veta_na_branu_sa_ohlasi_menom(monkeypatch):
    async def skuska(ha, domov, modul):
        assert ha.opravy == {}
        ha.automatizacia("automation.vzor_a", "Pusti ma", {"triggers": [{"triggers": [VETA]}], "actions": [OTVOR]})
        ha.automatizacia("automation.vzor_b", "Podľa času", {"triggers": [{"trigger": "time"}], "actions": [OTVOR]})
        ha.automatizacia("automation.vzor_c", "Lampa vetou", {"trigger": {"platform": "conversation"}, "action": [
            {"service": "light.turn_on", "entity_id": "light.vzor_a"}]})
        ha.yaml["intent_script"] = {"MojZamer": {"action": [{"action": "lock.unlock"}]}, "MojaLampa": {"speech": {}},
                                    "RedimoDomovSvetlaX": {"action": {"action": "script.neznamy"}}}
        ha.udalost("automation_reloaded", {})
        await ha.dokonci()
        assert ha.opravy["obchadzka"]["translation_placeholders"] == {"mena": "Pusti ma, vlastná veta MojZamer"}
        # Meno vlastného prepínača modulu hovorí, o čom dom napíše. Rovnako pomenovaný prepínač človeka sa hlási ďalej.
        for eid, zamer in (("input_boolean.redimo_domov_vzor", "RedimoDomovVzor"), ("input_boolean.moj", "MojVecer")):
            ha.pridaj(eid, "Večer napísať, čo ostalo otvorené: brána")
            ha.yaml["intent_script"][zamer] = {"action": [{"action": "input_boolean.turn_off", "target": {"entity_id": eid}}]}
        ha.udalost("automation_reloaded", {})
        await ha.dokonci()
        assert (await domov.stav())["obchadzky"] == ["Pusti ma", "vlastná veta MojVecer", "vlastná veta MojZamer"]
        for zamer in ("RedimoDomovVzor", "MojVecer"):
            del ha.yaml["intent_script"][zamer]
        assert (await domov.stav())["obchadzky"] == ["Pusti ma", "vlastná veta MojZamer"]
        ha.yaml["intent_script"] = {}
        ha.automatizacia("automation.vzor_a", "Pusti ma", {"triggers": [{"trigger": "time"}], "actions": [OTVOR]})
        await domov.skontroluj()
        assert ha.opravy == {}
    beh(monkeypatch, skuska)


def test_zle_nastavenie_nic_nepovoli_a_strazca_bezi(monkeypatch):
    async def skuska(ha, domov, modul):
        assert "ziadosti" in ha.opravy and not ha.pytaj(VCHOD)
        stav = await domov.stav()
        assert stav["straz"] is True and stav["ziadosti"] is False
        assert (await povedz(ha, "odomkni")).text == modul.vybavenie.zi.NEPOVOLENE
    for dane in ({"povolene": ["zamky", "vsetko"]}, {"povolene": "zamky"}, {"povolene": ["zamky"], "osoby": [{"id": "x"}]}, ["x"],
                 {"nove_pole": 1}):
        beh(monkeypatch, skuska, dane=dane)


def test_spolocne_udaje_s_mozgom():
    import kardea_domacnost
    import kardea_ha_poistky
    triedenie = sys.modules[kardea_ha_poistky.Dom.__module__]
    assert triedenie.__file__ == str(ph.ZDROJ / "triedenie.py")             # jedna kópia pre obe vrstvy
    assert triedenie.IZBOVY_STROP == kardea_domacnost.IZBOVY_STROP
    assert set(triedenie.DRUHY) == set(kardea_domacnost.ZNAME_CITLIVE)
    preklady = [json.loads((ph.ZDROJ / "translations" / f"{j}.json").read_text("utf-8")) for j in ("sk", "en")]
    def polozky(x):                                     # služby majú popis v oboch jazykoch, ostatné texty sú spoločné
        return {k: polozky(v) for k, v in x.items()} if isinstance(x, dict) else None
    sluzby = [p.pop("services", {}) for p in preklady]
    assert polozky(sluzby[0]) == polozky(sluzby[1])
    assert preklady[0] == preklady[1] and set(preklady[0]["issues"]) == {
        "straz", "obchadzka", "tlacidlo", "ziadosti", "spravca_navyse", "ucet_ostal", "ciastocne", "novy_kod", "nove_zariadenia",
        "pocuvanie"}
    assert set(triedenie.DOMENY) == set(kardea_domacnost.VZDY_CITLIVE) and triedenie.BEZNE == kardea_domacnost.BEZNE


# --- čo povedal vlastník a čo spúšťa otváranie --------------------------------------------------------------------

def test_kotol_medzi_kurenim_hlas_nedostane(monkeypatch):
    async def skuska(ha, domov, modul):
        izba = {"max_temp": 30, "temperature_unit": "°C"}
        for eid, meno in (("climate.vzor_a", "Kotol"), ("climate.vzor_b", "Bojler kúpeľňa"), ("climate.vzor_c", "Sauna")):
            ha.pridaj(eid, meno, "heat", **izba)
            assert not ha.pytaj(eid), meno
        ha.pridaj("climate.vzor_d", "Prízemie", "heat", aliasy=["Kotol"], **izba)
        ha.pridaj("climate.vzor_e", "Kotolňa", "heat", **izba)
        assert not ha.pytaj("climate.vzor_d") and ha.pytaj("climate.vzor_e")
    beh(monkeypatch, skuska)


def test_profil_plati_pred_odhadom_podla_mena(monkeypatch):
    zariadenia = {"switch.vzor_1": "ohrev", "switch.vzor_2": "bezne", "light.vzor_a": "brany", VCHOD: "bezne", GARAZ: "bezne",
                  "switch.vzor_3": "bezne", "switch.vzor_4": "bezne", "climate.vzor_a": "bezne", "cover.vzor_3": "bezne",
                  "switch.vzor_svetlo_brany": "bezne", "switch.vzor_svetlo_kotla": "bezne"}

    async def skuska(ha, domov, modul):
        ha.pridaj("switch.vzor_1", "Kanál 1")
        ha.pridaj("switch.vzor_2", "Kanál 2")
        ha.pridaj("cover.vzor_3", "Kanál 3")
        ha.pridaj("light.vzor_b", "Lampa B")
        assert [ha.pytaj(e) for e in ("switch.vzor_1", "switch.vzor_2", "light.vzor_a", "light.vzor_b")] == [False, True, False, True]
        # Svetlo na prístroji brány slovo „bezne“ uvoľní, svetlo na prístroji kotla nie.
        ha.pridaj("cover.vzor_dvor", "Dvor", zariadenie="pohon", trieda="gate")
        ha.pridaj("water_heater.vzor_a", "Ohrievač", zariadenie="kotol")
        ha.pridaj("switch.vzor_svetlo_brany", "Svetlo", zariadenie="pohon")
        ha.pridaj("switch.vzor_svetlo_kotla", "Svetlo", zariadenie="kotol")
        assert ha.pytaj("switch.vzor_svetlo_brany") and not ha.pytaj("switch.vzor_svetlo_kotla")
        # Zámok, garáž, bránu ani kotol slovo „bezne“ hlasu neodkryje, ani keď je to len odhad podľa mena.
        ha.pridaj("switch.vzor_3", "Bojler")
        ha.pridaj("switch.vzor_4", "Brána dvor")
        ha.pridaj("climate.vzor_a", "Kotol", "heat", max_temp=30, temperature_unit="°C")
        assert not any(ha.pytaj(e) for e in (VCHOD, GARAZ, "switch.vzor_3", "switch.vzor_4", "climate.vzor_a", "cover.vzor_3"))
        assert (await povedz(ha, "zapni_ohrev", "kanál 1")).text == modul.vybavenie.zi.POSLANA
    beh(monkeypatch, skuska, "ohrev", zariadenia=zariadenia)


def test_nejasny_druh_v_nastaveni_je_radsej_citlivy(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.pridaj("switch.vzor_1", "Kanál 1")
        ha.pridaj("switch.vzor_2", "Kanál 2")
        assert "ziadosti" in ha.opravy and not ha.pytaj("switch.vzor_1") and ha.pytaj("switch.vzor_2")
    beh(monkeypatch, skuska, zariadenia={"switch.vzor_1": "kotol"})


PRICHOD = "input_button.vzor_prichod"


def na(spustac, *kroky, ha=None, eid="automation.vzor_a"):
    ha = ha or domacnost()
    if PRICHOD not in ha.stavy:
        ha.pridaj(PRICHOD, "Príchod")
        ha.pridaj("switch.vzor_bojler", "Bojler", "off")
        ha.pridaj("climate.vzor_kotol", "Kotol", "heat", max_temp=70, temperature_unit="°C")
        ha.pridaj("alarm_control_panel.vzor_a", "Alarm", "armed_away")
    ha.automatizacia(eid, "Keď prídeme", {"triggers": spustac, "actions": list(kroky)})
    return ha


def sluzba_na(meno, eid, **data):
    return {"action": meno, "target": {"entity_id": eid}, "data": data}


STLACENIE = {"trigger": "state", "entity_id": PRICHOD}


@pytest.mark.parametrize("spustac", [
    STLACENIE, {"platform": "state", "entity_id": [PRICHOD, "sensor.x"]}, {"triggers": [STLACENIE]},
    {"trigger": "state", "entity_id": "cislo-input_button-vzor_prichod"},
    {"trigger": "numeric_state", "entity_id": PRICHOD, "above": 1},
    {"trigger": "device", "domain": "input_button", "device_id": "x", "entity_id": "cislo-input_button-vzor_prichod"},
    {"trigger": "event", "event_type": "state_changed", "event_data": {"entity_id": PRICHOD}},
    {"trigger": "event", "event_type": "call_service", "event_data": {"service_data": {"entity_id": [PRICHOD]}}},
    {"trigger": "template", "value_template": "{{ states('input_button.vzor_prichod') != 'unknown' }}"},
    {"trigger": "template", "value_template": "{{ states.input_button.vzor_prichod.state }}"}])
def test_spustac_otvarania_hlas_nedostane(monkeypatch, spustac):
    async def skuska(ha, domov, modul):
        assert not ha.pytaj(PRICHOD) and ha.pytaj("light.vzor_a")
        stav = await domov.stav()
        assert stav["spustace"] == ["Príchod"] and stav["spustace_neiste"] == []
        ha.automatizacia("automation.vzor_a", "Keď prídeme", {"triggers": [spustac], "actions": []})
        ha.udalost("automation_reloaded", {})
        assert ha.pytaj(PRICHOD)                                            # po zmene automatizácie hneď platí nová
    beh(monkeypatch, skuska, ha=na([spustac], OTVOR))


@pytest.mark.parametrize("krok, nebezpecny", [
    (sluzba_na("lock.unlock", VCHOD), True), (sluzba_na("lock.lock", VCHOD), False),
    (sluzba_na("cover.close_cover", GARAZ), False), (sluzba_na("cover.toggle", GARAZ), True),
    (sluzba_na("alarm_control_panel.alarm_disarm", "alarm_control_panel.vzor_a"), True),
    (sluzba_na("alarm_control_panel.alarm_arm_night", "alarm_control_panel.vzor_a"), False),
    (sluzba_na("switch.turn_on", "switch.vzor_bojler"), True), (sluzba_na("switch.turn_off", "switch.vzor_bojler"), False),
    (sluzba_na("climate.set_hvac_mode", "climate.vzor_kotol", hvac_mode="heat"), True),
    (sluzba_na("climate.set_hvac_mode", "climate.vzor_kotol", hvac_mode="off"), False),
    (sluzba_na("climate.set_hvac_mode", "climate.vzor_kotol", hvac_mode=False), False),      # YAML bez úvodzoviek
    ({"device_id": "x", "domain": "lock", "type": "unlock", "entity_id": VCHOD}, True),
    ({"device_id": "x", "domain": "lock", "type": "lock", "entity_id": VCHOD}, False),
    (sluzba_na("light.turn_on", "light.vzor_a"), False), (sluzba_na("camera.snapshot", "camera.vzor"), False),
    ({"wait_for_trigger": [STLACENIE]}, False)])
def test_bezpecny_smer_spustac_citlivym_nerobi(monkeypatch, krok, nebezpecny):
    async def skuska(ha, domov, modul):
        assert ha.pytaj("light.vzor_spustac") is not nebezpecny and ha.pytaj(PRICHOD) is not nebezpecny
    ha = domacnost()
    ha.pridaj("light.vzor_spustac", "Lampa pri dverách")
    beh(monkeypatch, skuska, ha=na([{"trigger": "state", "entity_id": ["light.vzor_spustac", PRICHOD]}], krok, ha=ha))


def test_automatizacia_spustena_z_inej_automatizacie_otvara_rovnako(monkeypatch):
    ha = domacnost()
    ha.pridaj("light.vzor_vstup", "Vstup")
    na([{"trigger": "state", "entity_id": "light.vzor_vstup"}], sluzba_na("automation.trigger", "automation.vzor_b"), ha=ha)
    na([{"trigger": "time"}], OTVOR, ha=ha, eid="automation.vzor_b")

    async def skuska(ha, domov, modul):
        assert not ha.pytaj("light.vzor_vstup") and ha.pytaj("light.vzor_a")
    beh(monkeypatch, skuska, ha=ha)


def test_entita_v_udajoch_cudzej_udalosti_nie_je_spustac(monkeypatch):
    spustac = {"trigger": "event", "event_type": "mobile_app_notification_action", "event_data": {"entity_id": "light.vzor_a"}}

    async def skuska(ha, domov, modul):
        assert ha.pytaj("light.vzor_a")
    beh(monkeypatch, skuska, ha=na([spustac], OTVOR))


def test_novy_spustac_a_dom_ktory_sa_neda_zaradit(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.pridaj("light.vzor_b", "Lampa B")
        ha.pridaj("light.vzor_c", "Lampa C", zariadenie="pristroj_c")
        ha.pridaj("light.vzor_d", "Lampa D")
        assert all(ha.pytaj(f"light.vzor_{x}") for x in "abcd")

        def zlyha(*_):
            raise RuntimeError("vzor")
        monkeypatch.setattr(modul.straz, "zostav_dom", zlyha)
        ha.automatizacia("automation.vzor_a", "Vstup", {"triggers": [
            {"trigger": "state", "entity_id": "light.vzor_a"}, {"trigger": "device", "device_id": "pristroj_c", "domain": "light"},
            {"trigger": "device", "device_id": "x", "domain": "light", "entity_id": "cislo-light-vzor_d"}], "actions": [OTVOR]})
        ha.udalost("automation_reloaded", {})
        assert [ha.pytaj(f"light.vzor_{x}") for x in "abcd"] == [False, True, False, False]
        monkeypatch.setattr(modul.straz, "_nastavenia", lambda hass, cast: zlyha() if cast == "automation" else [])
        ha.udalost("automation_reloaded", {})
        assert not ha.pytaj("light.vzor_b")                                 # nevidno ani spúšťače, hlas nedostane nič
        monkeypatch.setattr(modul.straz, "_nastavenia", lambda hass, cast: [])
        ha.udalost("automation_reloaded", {})
        assert not ha.pytaj("light.vzor_b")                                 # platí to, kým sa dom naozaj nezaradí
    beh(monkeypatch, skuska)


def test_vlastny_prepinac_modulu_do_ktoreho_nevidno_cloveka_neplasi(monkeypatch):
    nas = "input_boolean.redimo_domov_vzor"

    async def skuska(ha, domov, modul):
        stav = await domov.stav()
        assert not ha.pytaj(nas) and stav["spustace"] == [] and stav["spustace_neiste"] == []

    async def otvara(ha, domov, modul):
        assert not ha.pytaj(nas) and (await domov.stav())["spustace"] == ["Okruh"]     # čo naozaj otvára, sa prizná vždy
    for krok, praca in (({"event": "vzor"}, skuska), (OTVOR, otvara)):
        ha = domacnost()
        ha.pridaj(nas, "Okruh")
        beh(monkeypatch, praca, ha=na([{"trigger": "state", "entity_id": nas}], krok, ha=ha))


def test_akcia_do_ktorej_program_nevidi_zoberie_hlasu_len_pomocnika(monkeypatch):
    async def skuska(ha, domov, modul):
        assert not ha.pytaj(PRICHOD) and ha.pytaj("light.vzor_a") and ha.pytaj("switch.vzor_x")
        stav = await domov.stav()
        assert stav["spustace"] == [] and stav["spustace_neiste"] == ["Príchod"]
    for krok in ({"action": "shell_command.vzor"}, {"event": "vzor"}, {"action": "cover.open_cover", "target": {"entity_id": "{{ co }}"}}):
        ha = domacnost()
        ha.pridaj("switch.vzor_x", "Zásuvka")
        beh(monkeypatch, skuska, ha=na([{"trigger": "state", "entity_id": [PRICHOD, "light.vzor_a", "switch.vzor_x"]}], krok, ha=ha))


def test_spustac_nie_je_ohrev_a_plati_aj_pre_clena_skupiny(monkeypatch):
    ha = domacnost()
    ha.pridaj("switch.vzor_bojler", "Bojler")
    ha.pridaj("switch.vzor_rano", "Zásuvka ráno")
    ha.pridaj("light.vzor_skupina", "Kúpeľňa", entity_id=["light.vzor_a", "switch.vzor_rano"])
    ha.automatizacia("automation.vzor_a", "Ráno", {"trigger": {"platform": "state", "entity_id": "light.vzor_skupina"},
                                                   "action": sluzba_na("switch.turn_on", "switch.vzor_bojler")})

    async def skuska(ha, domov, modul):
        assert not any(ha.pytaj(e) for e in ("light.vzor_skupina", "light.vzor_a", "switch.vzor_rano"))
        assert (await povedz(ha, "zapni_ohrev", "ohrev")).text == modul.vybavenie.zi.POSLANA
        assert domov.vybavenie.ziadosti.cakajuce()[0].ciel.entita == "switch.vzor_bojler"
        assert (await povedz(ha, "zapni_ohrev", "zásuvka ráno")).text == modul.vybavenie.zi.RUCNE
    beh(monkeypatch, skuska, "ohrev", ha=ha)


def test_spustac_cez_skript_a_dalsiu_automatizaciu(monkeypatch):
    ha = na([STLACENIE], {"action": "script.vzor_privitaj"})
    ha.skript("script.vzor_privitaj", "Privítaj", {"action": "script.vzor_dom"})
    ha.skript("script.vzor_dom", "Dom", OTVOR)
    ha.skript("script.vzor_noc", "Dobrú noc", sluzba_na("lock.lock", VCHOD))
    ha.pridaj("switch.vzor_hostia", "Zásuvka hostia")
    ha.pridaj("switch.vzor_vecer", "Zásuvka večer")
    ha.pridaj("scene.vzor_hostia", "Hostia", entity_id=["switch.vzor_hostia"])
    na([{"trigger": "state", "entity_id": "switch.vzor_hostia"}], sluzba_na("input_button.press", PRICHOD), ha=ha, eid="automation.vzor_b")
    na([{"trigger": "state", "entity_id": "switch.vzor_vecer"}], {"action": "script.vzor_noc"}, ha=ha, eid="automation.vzor_c")
    na([{"trigger": "time"}], {"wait_for_trigger": [{"trigger": "state", "entity_id": "light.vzor_a"}]}, OTVOR, ha=ha, eid="automation.vzor_d")

    async def skuska(ha, domov, modul):
        assert not any(ha.pytaj(e) for e in (PRICHOD, "switch.vzor_hostia", "scene.vzor_hostia", "light.vzor_a"))
        assert ha.pytaj("switch.vzor_vecer")
        assert (await povedz(ha, "odomkni")).text == modul.vybavenie.zi.POSLANA
        # Keď sa dom nedá zaradiť, pre svetlá platí posledné známe zaradenie.
        ha.pridaj("light.vzor_b", "Lampa B")
        ha.register["light.vzor_b"].polia.pop("entity_id")
        ha.udalost("entity_registry_updated", {"action": "update", "changes": {"name": None}})
        assert not ha.pytaj("light.vzor_a") and ha.pytaj("light.vzor_b") and not ha.pytaj(PRICHOD)
    beh(monkeypatch, skuska, "zamky", ha=ha)


# --- žiadosť a potvrdenie telefónom -----------------------------------------------------------------------------

def test_od_vety_po_otvorene_dvere(monkeypatch, caplog):
    async def skuska(ha, domov, modul):
        zi = modul.vybavenie.zi
        o = await povedz(ha, "odomkni", "predné dvere", ha.obyvacka)
        assert o.text == zi.POSLANA == "Posielam žiadosť do telefónu, potvrďte ju do minúty."
        assert otvorene(ha) == [] and not ha.pytaj(VCHOD)
        z = ziadosti_v_telefone(ha)[0]
        assert z["titul"] == "Odomknúť: Predné dvere?" and "Obývačka" in z["text"]
        ano, nie = z["actions"]
        assert ano["authenticationRequired"] is True and z["timeout"] == 60 and z["ttl"] == 0
        assert re.fullmatch(r"REDIMO_DOMOV_[0-9a-f]{32}", ano["action"]) and ano["action"] != nie["action"]
        assert z["tag"][-8:] not in ano["action"]
        await tukni(ha, ano["action"])
        assert otvorene(ha) == [("lock.unlock", VCHOD, JANA)]               # v mene človeka, ktorý potvrdil
        assert ha.povedane == [("obyvacka", "Predné dvere: odomknuté.")]
        assert ha.oznamy[-1] == {"komu": "telefon-jana", "titul": "Redimo Domov", "text":
                                 "Predné dvere: odomknuté. Odkiaľ prišla žiadosť: Obývačka. Potvrdenie: Jana."}
        assert {"komu": "telefon-jana", "text": "clear_notification", "titul": None, "tag": z["tag"]} in ha.oznamy
        zaznam = ha.sklad["redimo_domov"]["ziadosti"]
        assert zaznam == [{"kedy": "2026-01-02T03:04:05+00:00", "co": "Odomknúť: Predné dvere", "entita": VCHOD,
                           "odkial": "Obývačka", "potvrdil": "Jana", "vysledok": "Predné dvere: odomknuté."}]
        assert len(ha.dennik) == 1 and "Potvrdenie: Jana" in ha.dennik[0][1]
        vsade = repr((o.text, ha.dennik, ha.sklad, ha.povedane, domov.vybavenie.ziadosti._cakaju, caplog.text))
        assert ano["action"] not in vsade and nie["action"] not in vsade
    beh(monkeypatch, skuska, "zamky")


def test_co_potvrdit_neda(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.telefon("peter", PETER, "device_tracker.vzor_peter")
        ha.pouzivatelia[CUDZI] = SimpleNamespace(is_active=True)
        await povedz(ha, "odomkni")
        dobra = znacka(ha)
        for zla, ucet in ((dobra, CUDZI), (dobra, None), (dobra, PETER), (dobra[:-1], JANA), ("REDIMO_DOMOV_", JANA),
                          ("INA_AKCIA", JANA), (None, JANA)):
            await tukni(ha, zla, ucet)
        assert otvorene(ha) == []
        ha.pouzivatelia[JANA].is_active = False                             # účet medzitým zrušili
        await tukni(ha, dobra)
        assert otvorene(ha) == []
        ha.pouzivatelia[JANA].is_active = True
        await tukni(ha, dobra)                                              # cudzie pokusy žiadosť nezrušili
        assert len(otvorene(ha)) == 1
        ha.stav(VCHOD, "locked")
        await tukni(ha, dobra)
        assert len(otvorene(ha)) == 1 and "už neplatí" in ha.oznamy[-1]["text"]
    beh(monkeypatch, skuska, "zamky")


def test_dve_osoby_kazda_ma_svoju_znacku(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.telefon("peter", PETER, "device_tracker.vzor_peter")
        await povedz(ha, "odomkni")
        assert znacka(ha) != znacka(ha, telefon="telefon-peter")
        await tukni(ha, znacka(ha), PETER)
        assert otvorene(ha) == []
        await asyncio.gather(*(domov.vybavenie.odpoved_z_telefonu(SimpleNamespace(
            data={"action": znacka(ha, telefon=f"telefon-{kto}")}, context=Kontext(ucet)))
            for kto, ucet in (("peter", PETER), ("jana", JANA), ("peter", PETER))))
        assert otvorene(ha) == [("lock.unlock", VCHOD, PETER)]              # naraz potvrdili obaja, vykoná sa raz
        assert "Potvrdenie: Peter" in [o for o in ha.oznamy if o["komu"] == "telefon-jana"][-1]["text"]        # vlastník vie
    beh(monkeypatch, skuska, "zamky", osoby=[*OSOBY, PETROV])


def test_po_minute_a_po_zamietnuti_sa_nic_neotvori(monkeypatch):
    async def skuska(ha, domov, modul):
        await povedz(ha, "odomkni", odkial=ha.obyvacka)
        stara = znacka(ha)
        ha.cas += 60                                                        # ešte skôr, než zabehne časovač
        await tukni(ha, stara)
        assert otvorene(ha) == []
        await ha.posun(0)
        assert ha.sklad["redimo_domov"]["ziadosti"][-1]["vysledok"] == "nikto nepotvrdil"
        assert ha.povedane == [("obyvacka", "Nikto to nepotvrdil, preto som nič neurobila.")]      # nikto nečaká v neistote
        ha.povedane.clear()
        await povedz(ha, "odomkni", odkial=ha.obyvacka)
        await tukni(ha, znacka(ha, ano=False))
        await tukni(ha, znacka(ha))
        assert otvorene(ha) == [] and ha.povedane == [("obyvacka", "Žiadosť je zamietnutá, nič som neurobila.")]
        assert ha.sklad["redimo_domov"]["ziadosti"][-1]["vysledok"] == "zamietnutá"
        await ha.posun(61)                                                  # časovač zamietnutú neprepíše
        assert ha.sklad["redimo_domov"]["ziadosti"][-1]["vysledok"] == "zamietnutá" and len(ha.povedane) == 1
    beh(monkeypatch, skuska, "zamky")


def test_potvrdenie_v_poslednej_sekunde_nema_v_zazname_ze_nikto_nepotvrdil(monkeypatch):
    async def skuska(ha, domov, modul):
        caka, dalej = asyncio.Event(), asyncio.Event()

        async def pauza(_sekundy):                                          # desať sekúnd, kým sa prečíta skutočný stav
            caka.set()
            await dalej.wait()
        monkeypatch.setattr(modul.vybavenie, "asyncio", SimpleNamespace(sleep=pauza, wait=asyncio.wait, gather=asyncio.gather))
        await povedz(ha, "odomkni", odkial=ha.obyvacka)
        ha.casuj(59)
        ha.udalost("mobile_app_notification_action", {"action": znacka(ha)}, Kontext(JANA))
        await caka.wait()

        def zaznam():
            return {k: domov.vybavenie.zaznamy[0][k] for k in ("potvrdil", "vysledok")}
        assert zaznam() == {"potvrdil": "Jana", "vysledok": "vykonáva sa"}
        ha.casuj(5)                                                         # medzitým uplynie minúta
        assert zaznam() == {"potvrdil": "Jana", "vysledok": "vykonáva sa"}
        ulozene = json.loads(json.dumps(ha.sklad["redimo_domov"]))
        assert modul.vybavenie.zi.nacitaj_zaznamy(ulozene)[0]["vysledok"] == "výsledok neviem, prerušil to reštart"
        dalej.set()
        await ha.dokonci()
        assert zaznam() == {"potvrdil": "Jana", "vysledok": "Predné dvere: odomknuté."}
        assert ha.povedane == [("obyvacka", "Predné dvere: odomknuté.")] and len(ha.dennik) == 1
    beh(monkeypatch, skuska, "zamky")


def test_potvrdenie_tesne_po_minute_ma_v_zazname_ze_vyprsala(monkeypatch):
    async def skuska(ha, domov, modul):
        await povedz(ha, "odomkni", odkial=ha.obyvacka)
        povodne = ha.auth.async_get_user

        async def pomaly(user_id):                                          # minúta uplynie, kým sa overuje účet
            ha.cas += 60
            return await povodne(user_id)
        ha.auth.async_get_user = pomaly
        await tukni(ha, znacka(ha))
        assert otvorene(ha) == []
        await ha.posun(0)
        assert domov.vybavenie.zaznamy[0]["vysledok"] == "nikto nepotvrdil" and len(ha.povedane) == 1
    beh(monkeypatch, skuska, "zamky")


@pytest.mark.parametrize("dorazi, tlacidlo", [(False, False), (True, False), (False, True)])
def test_pomale_odoslanie_ktore_nakoniec_zlyha(monkeypatch, dorazi, tlacidlo):
    async def skuska(ha, domov, modul):
        monkeypatch.setattr(modul.vybavenie, "DORUCENIE", 0)
        ha.push_caka = asyncio.Event()
        assert (await povedz(ha, "odomkni", odkial=ha.obyvacka)).text == modul.vybavenie.zi.POSLANA     # viac netvrdíme
        if not dorazi:
            ha.pokazene.add("push")
        ha.push_caka.set()
        await ha.dokonci()
        nedorucena = ("obyvacka", "Žiadosť sa do telefónu nepodarilo poslať, urobte to, prosím, ručne.")
        zanikla = not dorazi and not tlacidlo
        assert (("obyvacka", modul.vybavenie.zi.NEDORUCENA_TLACIDLO) in ha.povedane) is (not dorazi and tlacidlo)
        assert (nedorucena in ha.povedane) is zanikla and bool(domov.vybavenie.ziadosti.cakajuce()) is not zanikla
        assert domov.vybavenie.zaznamy[0]["vysledok"] == ("do telefónu sa ju nepodarilo poslať" if zanikla else "čaká")
        await ha.posun(61)
        assert sum("nepotvrdil" in veta for _, veta in ha.povedane) == (0 if zanikla else 1)     # o zaniknutej len raz
    beh(monkeypatch, skuska, "zamky", ha=s_tlacidlom() if tlacidlo else None,
        tlacidla=["event.vzor_tlacidlo"] if tlacidlo else [])


def test_restart_pocas_cakania_ziadost_zrusi(monkeypatch):
    stare = {}

    async def pred(ha, domov, modul):
        await povedz(ha, "odomkni")
        stare.update(znacka=znacka(ha), sklad=json.loads(json.dumps(ha.sklad)))
        assert stare["sklad"]["redimo_domov"]["ziadosti"][0]["vysledok"] == "čaká"
    beh(monkeypatch, pred, "zamky")
    ha = domacnost()
    ha.sklad = stare["sklad"]

    async def po(ha, domov, modul):
        await tukni(ha, stare["znacka"])
        assert otvorene(ha) == [] and "už neplatí" in ha.oznamy[-1]["text"]
        assert domov.vybavenie.zaznamy[0]["vysledok"] == "zrušená reštartom"
    beh(monkeypatch, po, "zamky", ha=ha)


@pytest.mark.parametrize("zmena, preco", [
    (lambda ha: ha.stav(VCHOD, "locked", friendly_name="Trezor"), "medzitým zmenilo"),
    (lambda ha: ha.stav(VCHOD, "locked", friendly_name="Predné dvere", code_format="^\\d{4}$"), "Pýta si kód"),
    (lambda ha: ha.stav(VCHOD, "unavailable"), "Neviem, v akom"),
    (lambda ha: ha.stav(VCHOD, "unlocked"), "Predné dvere: odomknuté."),
    (lambda ha: ha.register[VCHOD].polia.update(id="ine"), "medzitým zmenilo"),
    (lambda ha: ha.stavy.pop(VCHOD), "medzitým zmenilo")])
def test_pred_vykonanim_sa_vsetko_overi_znova(monkeypatch, zmena, preco):
    async def skuska(ha, domov, modul):
        await povedz(ha, "odomkni")
        zmena(ha)
        ha.udalost("entity_registry_updated", {"action": "update", "changes": {"x": 1}})
        await tukni(ha, znacka(ha))
        assert otvorene(ha) == [] and any(preco in o["text"] for o in ha.oznamy)
        assert ha.sklad["redimo_domov"]["ziadosti"][-1]["vysledok"].startswith("nevykonané")
    beh(monkeypatch, skuska, "zamky")


def test_odobrate_povolenie_pred_vykonanim(monkeypatch):
    async def skuska(ha, domov, modul):
        await povedz(ha, "odomkni")
        domov.vybavenie.nastavenie = modul.vybavenie.zi.Nastavenie(osoby=domov.vybavenie.nastavenie.osoby)
        await tukni(ha, znacka(ha))
        assert otvorene(ha) == []
    beh(monkeypatch, skuska, "zamky")


def test_vysledok_podla_skutocneho_stavu(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.pokazene.add(("lock", "unlock"))
        await povedz(ha, "odomkni", odkial=ha.obyvacka)
        await tukni(ha, znacka(ha))
        assert ha.povedane == [("obyvacka", "Predné dvere: zamknuté. Skontrolujte to, prosím.")]
        assert "zamknuté" in ha.oznamy[-1]["text"]
    beh(monkeypatch, skuska, "zamky")


def test_najviac_tri_naraz_jedna_na_zariadenie_a_pat_za_desat_minut(monkeypatch):
    async def skuska(ha, domov, modul):
        for i in range(5):
            ha.pridaj(f"lock.vzor_{i}", f"Zámok {i}", "locked")
        texty = [(await povedz(ha, "odomkni", f"zámok {i}")).text for i in (0, 0, 1, 2, 3)]
        poslana = modul.vybavenie.zi.POSLANA
        assert [t == poslana for t in texty] == [True, False, True, True, False]
        assert "už žiadosť čaká" in texty[1] and "už tri žiadosti" in texty[4]
        await ha.posun(60)
        assert [(await povedz(ha, "odomkni", f"zámok {i}")).text == poslana for i in (3, 4)] == [True, True]
        assert "päť žiadostí" in (await povedz(ha, "odomkni", "zámok 0")).text
        await ha.posun(600)
        assert (await povedz(ha, "odomkni", "zámok 0")).text == poslana
    beh(monkeypatch, skuska, "zamky")


def test_nikto_nemoze_potvrdit(monkeypatch):
    def bez_uctu(ha):
        ha.stav("person.jana", "home", user_id=None, device_trackers=["device_tracker.vzor_jana"])

    def iny_ucet(ha):
        ha.stav("person.jana", "home", user_id=CUDZI, device_trackers=["device_tracker.vzor_jana"])

    def bez_upozorneni(ha):
        ha.telefon("jana", JANA, "device_tracker.vzor_jana", push=False)

    def cudzia_osoba(ha):
        ha.stav("person.jana", "home", user_id=JANA, device_trackers=["device_tracker.ina"])

    def neodpoveda(ha):
        ha.pokazene.add("push")

    async def skuska(ha, domov, modul):
        zi = modul.vybavenie.zi
        for uprav in (bez_uctu, iny_ucet, bez_upozorneni, cudzia_osoba, neodpoveda):
            ha.telefon("jana", JANA, "device_tracker.vzor_jana")
            uprav(ha)
            o = await povedz(ha, "odomkni")
            assert o.text == (zi.NEDORUCENA if uprav is neodpoveda else zi.NIKTO), uprav.__name__
        assert not ziadosti_v_telefone(ha) and domov.vybavenie.ziadosti.cakajuce() == []
    beh(monkeypatch, skuska, "zamky")


def test_vlastnik_bez_telefonu_dostane_oznam_na_obrazovku(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.stav("person.jana", "home", user_id=None, device_trackers=[])
        ha.telefon("peter", PETER, "device_tracker.vzor_peter")
        await povedz(ha, "odomkni")
        await tukni(ha, znacka(ha, telefon="telefon-peter"), PETER)
        assert len(otvorene(ha)) == 1 and ha.oznamy[-1]["komu"] == "obrazovka"
    beh(monkeypatch, skuska, "zamky", osoby=[*OSOBY, PETROV])


# --- tlačidlo vnútri ----------------------------------------------------------------------------------------------

def s_tlacidlom(oblast="vzor_obyvacka", eid="event.vzor_tlacidlo", stav="unknown", platforma="vzor"):
    ha = domacnost()
    ha.zariadenia["pristroj"] = ph.Zariadenie(id="pristroj", name="Vypínač", name_by_user=None, area_id=None, entry_type=None)
    ha.pridaj(eid, "Vypínač pri dverách", stav, oblast=oblast, zariadenie="pristroj")
    ha.register[eid].polia["platform"] = platforma
    return ha


def bez_pristroja(ha):
    ha.register["event.vzor_tlacidlo"].polia["device_id"] = None


def sluzba(ha):
    ha.zariadenia["pristroj"].entry_type = "service"


def s_vypinacom(ha):
    ha.pridaj("switch.vzor_rele", "Relé", zariadenie="pristroj")


@pytest.mark.parametrize("eid, platforma, uprav", [
    ("binary_sensor.vzor_tlacidlo", "template", None), ("event.vzor_tlacidlo", "group", None),
    ("binary_sensor.vzor_tlacidlo", "vzor", s_vypinacom),
    ("binary_sensor.vzor_tlacidlo", "threshold", None), ("input_button.vzor_tlacidlo", "input_button", None),
    ("switch.vzor_tlacidlo", "vzor", None), ("event.vzor_tlacidlo", "vzor", bez_pristroja), ("event.vzor_tlacidlo", "vzor", sluzba),
    ("event.vzor_tlacidlo", "vzor", lambda ha: ha.register.pop("event.vzor_tlacidlo"))])
def test_tlacidlo_ktore_nie_je_fyzicke_nepotvrdi_a_povie_sa_to(monkeypatch, eid, platforma, uprav):
    ha = s_tlacidlom(eid=eid, stav="off", platforma=platforma)
    if uprav:
        uprav(ha)

    async def skuska(ha, domov, modul):
        assert ha.opravy["tlacidlo"]["translation_placeholders"] == {"mena": "Vypínač pri dverách"}
        stav = await domov.stav()
        assert stav["zle_tlacidla"] == ["Vypínač pri dverách"] and stav["tlacidlo"] is False and stav["ziadosti"] is True
        await povedz(ha, "odomkni")                                         # telefón funguje ďalej
        domov.vybavenie.ziadosti.cakajuce()[0].ohlasene.add(eid)
        ha.stav(eid, "on")
        await ha.dokonci()
        assert otvorene(ha) == []
        ha.data.pop("mobile_app")
        ha.cas += 60
        assert (await povedz(ha, "odomkni")).text == modul.vybavenie.zi.NIKTO
    beh(monkeypatch, skuska, "zamky", ha=ha, tlacidla=[eid])


def test_zmena_stavu_od_pouzivatela_alebo_automatizacie_nie_je_stlacenie(monkeypatch):
    async def skuska(ha, domov, modul):
        assert "tlacidlo" not in ha.opravy
        await povedz(ha, "odomkni")
        await ha.dokonci()
        for i, kontext in enumerate((Kontext(JANA), Kontext(None, "automatizacia"))):
            ha.stav("event.vzor_tlacidlo", f"2026-01-01T00:00:0{i}", kontext)
            await ha.dokonci()
            assert otvorene(ha) == []
        ha.stav("event.vzor_tlacidlo", "2026-01-01T00:00:09")               # falošné stlačenie skutočné nezdrží
        await ha.dokonci()
        assert len(otvorene(ha)) == 1
    beh(monkeypatch, skuska, "zamky", ha=s_tlacidlom(), tlacidla=["event.vzor_tlacidlo"])


def test_tlacidlo_potvrdi_az_ked_dom_povedal_o_co_ide(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.data.pop("mobile_app")
        ha.stav("event.vzor_tlacidlo", "2026-01-01T00:00:00")              # stlačenie bez žiadosti
        o = await povedz(ha, "otvor", "garáž", ha.chodba)
        assert o.text == modul.vybavenie.zi.POSLANA_TLACIDLO
        ha.stav("event.vzor_tlacidlo", "2026-01-01T00:00:04")              # ešte nezaznelo, čo sa otvorí
        assert domov.vybavenie.ziadosti.cakajuce()
        await ha.dokonci()
        assert any("Otvoriť: Garáž" in t and "Chodba" in t for _, t in ha.povedane) and otvorene(ha) == []
        ha.stav("event.vzor_tlacidlo", "unavailable")                       # výpadok a návrat nie je stlačenie
        ha.stav("event.vzor_tlacidlo", "2026-01-01T00:00:04")
        await ha.dokonci()
        assert otvorene(ha) == []
        await ha.posun(10)
        ha.stav("event.vzor_tlacidlo", "2026-01-01T00:00:10")
        await ha.dokonci()
        assert otvorene(ha) == [("cover.open_cover", GARAZ, None)]
        assert ha.sklad["redimo_domov"]["ziadosti"][-1]["potvrdil"] == "tlačidlo Vypínač pri dverách"
    beh(monkeypatch, skuska, "brany", ha=s_tlacidlom(), tlacidla=["event.vzor_tlacidlo"])


def test_dve_cakajuce_ziadosti_tlacidlo_nepotvrdi_ziadnu(monkeypatch):
    async def skuska(ha, domov, modul):
        await povedz(ha, "otvor", "garáž")
        await povedz(ha, "odomkni", "predné dvere")
        await ha.dokonci()
        ha.stav("event.vzor_tlacidlo", "2026-01-01T00:00:01")
        await ha.dokonci()
        assert otvorene(ha) == [] and "Nič som nepotvrdila" in ha.povedane[-1][1]
        await tukni(ha, znacka(ha))                                         # telefón vie, ktorú myslí
        assert len(otvorene(ha)) == 1
    beh(monkeypatch, skuska, "brany", "zamky", ha=s_tlacidlom(), tlacidla=["event.vzor_tlacidlo"])


def test_tlacidlo_kde_dom_nema_cim_hovorit_nestaci(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.data.pop("mobile_app")
        assert (await povedz(ha, "odomkni")).text == modul.vybavenie.zi.NIKTO
    beh(monkeypatch, skuska, "zamky", ha=s_tlacidlom("vzor_pivnica"), tlacidla=["event.vzor_tlacidlo"])


def test_binarne_tlacidlo_a_nevypocute_hlasenie(monkeypatch):
    async def skuska(ha, domov, modul):
        eid = "binary_sensor.vzor_tlacidlo"
        ha.nahlas = False                                                   # reproduktor hlásenie nepovedal
        await povedz(ha, "odomkni")
        await ha.dokonci()
        ha.stav(eid, "on")
        await ha.dokonci()
        assert otvorene(ha) == []
        ha.nahlas = True
        await ha.posun(60)
        await povedz(ha, "odomkni")
        await ha.dokonci()
        ha.stav(eid, "off")                                                 # pustenie nie je stlačenie
        await ha.dokonci()
        assert otvorene(ha) == []
        ha.stav(eid, "on")
        await ha.dokonci()
        assert len(otvorene(ha)) == 1
    beh(monkeypatch, skuska, "zamky", ha=s_tlacidlom(eid="binary_sensor.vzor_tlacidlo", stav="off"),
        tlacidla=["binary_sensor.vzor_tlacidlo"])


# --- čo sa smie a ktoré zariadenie to je -----------------------------------------------------------------------------

def test_co_ide_bez_potvrdenia(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.stav(VCHOD, "unlocked")
        o = await povedz(ha, "zamkni", odkial=ha.obyvacka)
        assert o.text == "Zamykám: Predné dvere."
        await ha.dokonci()
        assert ha.volania == [("lock.lock", VCHOD, "ucet-hlasu")] and ha.povedane == [] and not ziadosti_v_telefone(ha)
        assert "Predné dvere: zamknuté." in ha.oznamy[-1]["text"]           # vlastník sa dozvie aj toto
        ha.stav(VCHOD, "unlocked")
        ha.pokazene.add(("lock", "lock"))
        await povedz(ha, "zamkni", odkial=ha.obyvacka)
        await ha.dokonci()
        assert ha.povedane == [("obyvacka", "Predné dvere: odomknuté. Skontrolujte to, prosím.")]
        assert [z["potvrdil"] for z in ha.sklad["redimo_domov"]["ziadosti"]] == ["netreba"] * 2
        with pytest.raises(ValueError):                                     # odomknutie sa sem nedá prepašovať
            await povedz(ha, "odomkni", zamer="Zabezpec")
    beh(monkeypatch, skuska, "zamky")


def bohata():
    ha = domacnost()
    ha.pridaj("lock.vzor_zadne", "Zadné dvere", "locked", supported_features=1, aliasy=["Terasa"])
    ha.pridaj("cover.vzor_brana", "Brána", "closed", trieda="gate", supported_features=3)
    ha.pridaj("cover.vzor_roleta", "Roleta", "closed", trieda="shutter", supported_features=3)
    ha.pridaj("valve.vzor_voda", "Hlavná voda", "open", trieda="water", supported_features=3)
    ha.pridaj("valve.vzor_plyn", "Plyn", "open", trieda="gas", supported_features=3)
    ha.pridaj("alarm_control_panel.vzor_a", "Alarm", "disarmed", supported_features=3)
    ha.pridaj("switch.vzor_bojler", "Bojler")
    ha.pridaj("water_heater.vzor_sauna", "Sauna", "off", supported_features=0)
    ha.pridaj("button.vzor_impulz", "Otvor vjazd")
    return ha


@pytest.mark.parametrize("co, slovo, vysledok", [
    ("odomkni", "predné dvere", "lock.unlock lock.vzor_vchod"), ("odomkni", "predných dverí", "lock.unlock lock.vzor_vchod"),
    ("odomkni", "terasu", "lock.unlock lock.vzor_zadne"), ("otvor", "zadné dvere", "lock.open lock.vzor_zadne"),
    ("otvor", "mi garáž", "cover.open_cover cover.vzor_garaz"), ("otvor", "bránu", "cover.open_cover cover.vzor_brana"),
    ("zapni_ohrev", "bojler", "switch.turn_on switch.vzor_bojler"), ("zamkni", "dvere", "už"),
    ("zapni_alarm", "", "alarm_control_panel.alarm_arm_away alarm_control_panel.vzor_a"), ("vypni_alarm", "", "nestráži"),
    ("zatvor", "vodu", "valve.close_valve valve.vzor_voda"), ("zatvor", "hlavný uzáver vody", "valve.close_valve valve.vzor_voda"),
    ("zatvor", "plyn", "valve.close_valve valve.vzor_plyn"),
    ("otvor", "plyn", "Plyn sa hlasom otvoriť nedá"), ("otvor", "dvere", "Nájdem ich viac: Predné dvere, Zadné dvere"),
    ("odomkni", "", "Nájdem ich viac"), ("zapni_ohrev", "saunu", "urobte to ručne"), ("otvor", "vjazd", "urobte to ručne"),
    ("otvor", "roletu", "NENAJDENE"), ("otvor", "okno a dvere", "NENAJDENE"), ("zapni_ohrev", "kotol", "NENAJDENE"),
    ("zatvor", "bránu", "nezatváram")])
def test_ktore_zariadenie_a_ktora_sluzba(monkeypatch, co, slovo, vysledok):
    ha, modul = bohata(), integracia(monkeypatch)
    zi = modul.vybavenie.zi
    if vysledok == "nezatváram":
        ha.stav("cover.vzor_brana", "open")
    dom, stavy = modul.straz.zostav_dom(ha), ha.states.get

    def najdi(*povolene, **dalsie):
        try:
            c = zi.najdi(co, slovo, dom, stavy, zi.nacitaj_nastavenie(nastavenie(*povolene, **dalsie)))
            return f"{c.sluzba} {c.entita}"
        except zi.Nenajdene:
            return "NENAJDENE"
        except zi.Odmietnutie as e:
            return str(e)
    if vysledok == "už":
        assert najdi(*VSETKO) == "Predné dvere: zamknuté. Zadné dvere: zamknuté."
    else:
        assert vysledok in najdi(*VSETKO)
    if vysledok not in ("NENAJDENE",) and "Plyn" not in vysledok:           # bez povolenia nikdy
        assert najdi() == "Toto hlasom neovládam. Povoliť to môže správca v nastavení domácnosti."
    if vysledok == "nezatváram":
        assert najdi("brany", brany_s_ochranou=["cover.vzor_brana"]) == "cover.close_cover cover.vzor_brana"


def test_povolenie_jedneho_druhu_nestaci_na_iny(monkeypatch):
    async def skuska(ha, domov, modul):
        assert (await povedz(ha, "odomkni")).text == modul.vybavenie.zi.NEPOVOLENE
        assert (await povedz(ha, "otvor", "garáž")).text == modul.vybavenie.zi.POSLANA
    beh(monkeypatch, skuska, "brany")


@pytest.mark.parametrize("co, eid, stav, atributy", [
    ("odomkni", VCHOD, "locked", {"code_format": "^\\d+$"}), ("otvor", VCHOD, "locked", {"code_format": "x", "supported_features": 1}),
    ("vypni_alarm", "alarm_control_panel.vzor_a", "armed_away", {"code_format": "number", "supported_features": 2}),
    ("zapni_alarm", "alarm_control_panel.vzor_a", "disarmed", {"code_format": "number", "supported_features": 2})])
def test_kod_sa_zadava_len_na_zariadeni(monkeypatch, co, eid, stav, atributy):
    async def skuska(ha, domov, modul):
        ha.pridaj(eid, "Vec", stav, **atributy)
        assert (await povedz(ha, co, "vec")).text == "Pýta si kód, urobte to na ňom."
        assert ha.volania == [] and not ziadosti_v_telefone(ha)
        if co == "zapni_alarm":                                             # zapnúť sa dá, keď kód pýta len vypnutie
            ha.stav(eid, stav, **{"friendly_name": "Vec", **atributy, "code_arm_required": False})
            assert (await povedz(ha, co, "vec")).text.startswith("Zapínam alarm: Vec. Potom stráži, keď ste preč.")
    beh(monkeypatch, skuska, "zamky", "alarm")


def test_nenajdene_dostane_model_a_prazdny_dom_nespadne(monkeypatch):
    async def skuska(ha, domov, modul):
        o = await povedz(ha, "otvor", "dvere", ktore="na chladničke")
        assert o.chyba == "no_valid_targets"                                # veta sa nezahodí, pokračuje k AI
        monkeypatch.setattr(domov.strazca, "dom", lambda: 1 / 0)
        assert "neviem posúdiť" in (await povedz(ha, "odomkni")).text
    beh(monkeypatch, skuska, *VSETKO)


def test_nastroje_pre_ai(monkeypatch):
    async def skuska(ha, domov, modul):
        import importlib
        llm = importlib.import_module(modul.__name__ + ".llm")
        assert llm.async_get_tools(ha, None, "ine") is None
        nastroje = llm.async_get_tools(ha, None, "assist").tools
        assert [n.name for n in nastroje] == ["redimo_domov__poziadaj", "redimo_domov__zabezpec", "redimo_domov__polej",
                                              "redimo_domov__nove_meno", "redimo_domov__neskor", "redimo_domov__neskor_co", "redimo_domov__neskor_zrus"]
        ha.pokazene.add(("script", "redimo_domov_zavlaha_pusti_vodu"))      # dom bez závlahy ju AI neponúka
        assert len(llm.async_get_tools(ha, None, "assist").tools) == 6
        assert "sám nič neotvorí" in nastroje[0].description and "ktore" not in nastroje[0].parameters
        await povedz(ha, "odomkni")
        # Kým žiadosť čaká, AI skúša všetko ostatné, čo má k dispozícii.
        assert not any(ha.pytaj(VCHOD, a) for a in ASISTENTI)
        assert "už žiadosť čaká" in (await povedz(ha, "odomkni")).text
        for akcia in ("mobile_app_notification_action", "notify.x"):
            with pytest.raises(HomeAssistantError):
                await modul.straz.CallActionTool().async_call(ha, SimpleNamespace(
                    tool_args={"action": "lock.unlock", "data": {"entity_id": VCHOD, "x": akcia}}), SimpleNamespace(assistant="x"))
        assert ha.volania == []
    beh(monkeypatch, skuska, "zamky")


# --- slovenské vety; hassil tu nemusí byť, preto stačí jednoduchý preklad vzorov na regulárny výraz ---------------------

def _vzor(veta, zoznamy):
    def cast(m):
        zoznam, slot = m[1].partition(":")[::2]
        hodnoty = zoznamy[zoznam].get("values")
        return f"(?P<{slot}>{'|'.join(str(h['in'] if isinstance(h, dict) else h) for h in hodnoty) if hodnoty else '.+'})"
    veta = re.sub(r"\[([^\]]*)\] ", r"(?:(?:\1) )?", veta)
    return re.sub(r"\{([^}]*)\}", cast, veta.replace("(", "(?:").replace("(?:?:", "(?:"))


def test_slovenske_vety():
    modul = km.nacitaj_moduly()["hlas"]
    from testy import pomoc_moduly as p
    vety = p.vypln(p.bohata(), "hlas")[1]
    assert {"RedimoDomovPoziadaj", "RedimoDomovZabezpec"} <= set(vety["intents"])

    def rozumie(text):
        najdene = {}
        for zamer in ("RedimoDomovPoziadaj", "RedimoDomovZabezpec"):
            for d in vety["intents"][zamer]["data"]:
                for v in d["sentences"]:
                    if m := re.fullmatch(_vzor(v, vety["lists"]), text):
                        najdene.setdefault((zamer, d["slots"]["co"]), m.groupdict())
        return najdene
    for v in json.loads((modul.cesta / "vzorky.json").read_text("utf-8")):
        for text in (v["veta"], km.bez_diakritiky(v["veta"])):
            nase = rozumie(text)
            if v["zamer"] in ("RedimoDomovPoziadaj", "RedimoDomovZabezpec"):
                assert list(nase) == [(v["zamer"], v["hodnoty"]["co"])], text
            else:
                assert not nase, text
    assert rozumie("otvor zadnú bránu")["RedimoDomovPoziadaj", "otvor"] == {"ktore": "zadnú", "zariadenie": "bránu"}
    # V balíku modulu odpoveď byť nesmie: tá by žiadosť obišla.
    assert not {"RedimoDomovPoziadaj", "RedimoDomovZabezpec"} & set(p.vypln(p.bohata(), "hlas")[0]["intent_script"])
