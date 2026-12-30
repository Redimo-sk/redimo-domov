"""Nové zariadenia: od pripojenia po odpoveď človeka. Skutočná je integrácia, Home Assistant je z pomoc_ha.py, čas virtuálny."""
import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from testy import pomoc_ha as ph
from testy.pomoc_ha import Kontext
from testy.test_ha_straz import JANA, PETER, domacnost, nastavenie, povedz, spusti

PAT_MINUT = 300
OBYVACKA, PIVNICA, CHODBA = "vzor_obyvacka", "vzor_pivnica", "vzor_chodba"


def pridaj(ha, cislo, meno, *entity, oblast=None):
    """Nové zariadenie tak, ako ho pridá integrácia: prístroj a hneď po ňom jeho entity (entita, meno, stav, atribúty)."""
    ha.zariadenia[cislo] = ph.Zariadenie(id=cislo, name=meno, name_by_user=None, area_id=oblast)
    for eid, *zvysok in entity:
        nazov, stav, atributy = [*zvysok, None, None, None][:3]
        ha.pridaj(eid, nazov or meno, stav or "off", ponuka=False, zariadenie=cislo, **(atributy or {}))


def beh(monkeypatch, praca, *povolene, ha=None, **dalsie):
    """praca(ha, domov); zariadenia, ktoré dom mal pri štarte, sú pre program známe."""
    async def cele():
        h = ha or domacnost()
        modul = ph.integracia(monkeypatch)
        domov = await spusti(h, modul, nastavenie(*povolene, **dalsie))
        h.oznamy.clear()
        await praca(h, domov)
        await h.dokonci()
    asyncio.run(cele())


def otazky(ha, telefon="telefon-jana"):
    return [o for o in ha.oznamy if o["komu"] == telefon and "actions" in o]


def posledna(ha):
    return [o["text"] for o in ha.oznamy if o["text"] != "clear_notification"][-1]


def tlacidla(o):
    return {a["title"]: a["action"] for a in o["actions"]}


async def tukni(ha, o, ktore, ucet=JANA, **data):
    ha.udalost("mobile_app_notification_action", {"action": tlacidla(o)[ktore], **data}, Kontext(ucet))
    await ha.dokonci()


def neskor(monkeypatch, cas="2026-01-02T04:04:05+00:00"):
    """Skutočný čas; po štvrťhodine sa nové zariadenia už k starej otázke nepripájajú."""
    monkeypatch.setitem(ph.HODINY, "teraz", cas)


def pozna(ha, eid):
    return bool(ha.ponuka.ulozene.get(("conversation", eid)))


DRUHY = [
    ("light.vzor_nova", {}, "svetlo Nová", True), ("switch.vzor_nova", {"trieda": "outlet"}, "zásuvka Nová", True),
    ("cover.vzor_nova", {"trieda": "shutter"}, "roleta Nová", True), ("vacuum.vzor_nova", {}, "vysávač Nová", True),
    ("binary_sensor.vzor_nova", {"trieda": "motion"}, "snímač pohybu Nová", True),
    ("sensor.vzor_nova", {"trieda": "temperature"}, "teplomer Nová", True),
    ("media_player.vzor_nova", {}, "prehrávač Nová", True),
    ("lawn_mower.vzor_nova", {}, "kosačka Nová", False), ("lock.vzor_nova", {}, "zámok Nová", False),
    ("camera.vzor_nova", {}, "kamera Nová", False), ("cover.vzor_nova", {"trieda": "garage"}, "garážová brána Nová", False)]


@pytest.mark.parametrize("eid, atributy, slovom, hned", DRUHY, ids=[d[2] for d in DRUHY])
def test_kazdy_druh_sa_ponukne_do_piatich_minut_a_po_odpovedi_funguje(monkeypatch, eid, atributy, slovom, hned):
    citlive = eid.startswith(("lock.", "camera.")) or atributy.get("trieda") == "garage"

    async def skuska(ha, domov):
        pridaj(ha, "z-nova", "Nová", (eid, None, None, atributy))
        await ha.posun(60)
        assert ha.cas - 1000 < PAT_MINUT and len(otazky(ha)) == 1
        o = otazky(ha)[0]
        assert o["text"].startswith(f"Pribudlo: {slovom}. V ktorej miestnosti je?") and pozna(ha, eid) is hned
        assert ("správca v profile" in o["text"]) is citlive and "nove_zariadenia" in ha.opravy
        assert list(tlacidla(o)) == ["Obývačka", "Pivnica", "Iná miestnosť"]
        assert ("dom", ) == tuple({kde for kde, _ in ha.povedane})                      # opýta sa aj nahlas
        await tukni(ha, o, "Pivnica")
        assert ha.zariadenia["z-nova"].area_id == PIVNICA and pozna(ha, eid) is (not citlive)
        zaradit = domov.nove.stav()["zaradit"]
        if atributy.get("trieda") == "motion":                                          # rozsvecovať smie, len keď to človek chce
            assert zaradit == [] and otazky(ha)[-1]["text"] == "Má snímač pohybu Nová rozsvecovať svetlo, keď niekto vojde?"
            await tukni(ha, otazky(ha)[-1], "Áno")
            assert domov.nove.stav()["zaradit"] == [{"entita": eid, "oblast": PIVNICA, "svieti": True, "trieda": "motion"}]
        else:
            assert [z["entita"] for z in zaradit] == ([] if citlive else [eid])
        assert not domov.nove.caka and "nove_zariadenia" not in ha.opravy
        n = len(ha.oznamy)
        await ha.posun(3600)
        await domov.nove.prezri()
        assert len(ha.oznamy) == n                                                      # druhýkrát sa neozve
    beh(monkeypatch, skuska)


def test_tridsat_entit_naraz_je_jedna_sprava(monkeypatch):
    async def skuska(ha, domov):
        for i in range(10):                                                             # integrácia ich pridáva postupne
            pridaj(ha, f"z-{i}", f"Zásuvka {i}", (f"switch.vzor_{i}", f"Zásuvka {i}", "off", {"trieda": "outlet"}),
                   (f"sensor.vzor_vykon_{i}", f"Zásuvka {i} výkon", "5", {"trieda": "power"}),
                   (f"sensor.vzor_teplota_{i}", f"Zásuvka {i} teplota", "21", {"trieda": "temperature"}))
            await ha.posun(10)
        await ha.posun(60)
        assert [o["text"][:24] for o in otazky(ha)] == ["Pribudlo: 10 zásuviek. A"] and len(ha.povedane) == 0
        pridaj(ha, "z-svetlo", "Lampa", ("light.vzor_nova",))
        await ha.posun(60)
        prva, druha = otazky(ha)
        assert prva["tag"] == druha["tag"] and "10 zásuviek a 1 svetlo" in druha["text"].replace("1 svetlo a 10", "10")  \
            or "1 svetlo a 10 zásuviek" in druha["text"]                                # tá istá správa sa len doplnila
        await tukni(ha, druha, "Obývačka")
        assert {ha.zariadenia[f"z-{i}"].area_id for i in range(10)} == {OBYVACKA} == {ha.zariadenia["z-svetlo"].area_id}
        assert len(domov.nove.stav()["zaradit"]) == 31 and all(pozna(ha, f"switch.vzor_{i}") for i in range(10))
    beh(monkeypatch, skuska)


def test_odmietnute_druhykrat_neponuka_ani_po_restarte(monkeypatch):
    ha = domacnost()
    del ha.oblasti[CHODBA]                                                              # aby sa zmestilo aj odmietnutie

    async def skuska(h, domov):
        pridaj(h, "z-nova", "Lampa", ("light.vzor_nova",))
        await h.posun(60)
        assert pozna(h, "light.vzor_nova")
        await tukni(h, otazky(h)[0], "Nepoužívať")
        assert not pozna(h, "light.vzor_nova") and posledna(h) == "Dobre, svetlo Lampa používať nebudem."
        h.pridaj("sensor.vzor_nova_teplota", "Lampa teplota", "30", ponuka=False, zariadenie="z-nova", trieda="temperature")
        await h.posun(60)
        assert not pozna(h, "sensor.vzor_nova_teplota") and len(otazky(h)) == 1 and domov.nove.stav()["zaradit"] == []
        assert "cislo-light-vzor_nova" in domov.nove.stav()["vybavene"]                 # ani časovač na mozgu ho neponúkne
    beh(monkeypatch, skuska, ha=ha)

    async def po_restarte(h, domov):
        h.oznamy.clear()
        await h.posun(PAT_MINUT)
        assert h.oznamy == [] and not pozna(h, "light.vzor_nova") and "nove_zariadenia" not in h.opravy
    beh(monkeypatch, po_restarte, ha=ha)


def test_restart_uprostred_otazky_ani_zariadenie_z_vypadku_nestrati(monkeypatch):
    ha = domacnost()

    async def pred(h, domov):
        pridaj(h, "z-nova", "Lampa", ("light.vzor_nova",))
        await h.posun(60)
    beh(monkeypatch, pred, ha=ha)
    stara = otazky(ha)[0]
    ha.pocuvaju.clear()
    ha.opravy.clear()
    ha.po_starte.clear()
    pridaj(ha, "z-vypadok", "Zámok", ("lock.vzor_novy", "Zámok", "locked"))             # pribudol, kým dom nebežal
    neskor(monkeypatch)

    async def po(h, domov):
        assert "Lampa" in h.opravy["nove_zariadenia"]["translation_placeholders"]["co"]
        await tukni(h, stara, "Obývačka")                                               # tlačidlo spred reštartu platí
        assert h.zariadenia["z-nova"].area_id == OBYVACKA and list(domov.nove.caka) == ["z-vypadok"]
    beh(monkeypatch, po, ha=ha)


@pytest.mark.parametrize("ktore, napise, lampa", [("Obývačka", "", OBYVACKA), ("Iná miestnosť", "obývačka", OBYVACKA),
                                                  ("Nepoužívať", "", None)])
def test_stare_tlacidlo_urobi_len_to_co_ukazovalo(monkeypatch, ktore, napise, lampa):
    """Na telefóne je otázka na lampu a pribudne k nej roleta. Podľa mena patrí inam, preto sa zmení aj poradie miestností."""
    ha = domacnost()
    if ktore == "Nepoužívať":
        del ha.oblasti[CHODBA]                                                          # aby sa zmestilo aj odmietnutie

    async def skuska(h, domov):
        pridaj(h, "z-lampa", "Lampa", ("light.vzor_nova",))
        await h.posun(60)
        pridaj(h, "z-roleta", "Roleta v pivnici", ("cover.vzor_nova", None, "open", {"trieda": "shutter"}))
        await h.posun(60)
        stara, nova = otazky(h)
        assert stara["tag"] == nova["tag"] and [list(tlacidla(o))[0] for o in (stara, nova)] == ["Obývačka", "Pivnica"]
        for _ in range(2):                                                              # ani druhé ťuknutie nič nepridá
            await tukni(h, stara, ktore, reply_text=napise)
            assert h.zariadenia["z-lampa"].area_id == lampa and domov.nove.odmietnute == (set() if lampa else {"z-lampa"})
            assert h.zariadenia["z-roleta"].area_id is None and list(domov.nove.caka) == ["z-roleta"]
        await tukni(h, nova, "Pivnica")                                                 # nová správa ukazuje oboje
        assert h.zariadenia["z-roleta"].area_id == PIVNICA and h.zariadenia["z-lampa"].area_id == lampa
    beh(monkeypatch, skuska, ha=ha)


def test_tlacidlo_miestnosti_ktora_uz_nie_je_ani_zo_starsej_verzie_neurobi_nic(monkeypatch):
    async def skuska(ha, domov):
        pridaj(ha, "z-1", "Lampa", ("light.vzor_1",))
        await ha.posun(60)
        o = otazky(ha)[0]
        cislo = o["tag"].rpartition("_")[2]
        del ha.oblasti[PIVNICA]
        await tukni(ha, o, "Pivnica")
        assert posledna(ha).startswith("Miestnosť sa mi nepodarilo zapísať.")
        for volba in ("0", "1", "nie", "1_0", "1_", ""):                                # staršia verzia posielala len poradie
            ha.udalost("mobile_app_notification_action", {"action": f"REDIMO_NOVE_{cislo}_{volba}"}, Kontext(JANA))
            await ha.dokonci()
        assert ha.zariadenia["z-1"].area_id is None and list(domov.nove.caka) == ["z-1"] and not domov.nove.odmietnute
    beh(monkeypatch, skuska)


def test_miestnost_vybrana_pri_pridavani_alebo_rucne_otazku_netreba(monkeypatch):
    async def skuska(ha, domov):
        pridaj(ha, "z-hned", "Lampa", ("light.vzor_hned",), oblast=OBYVACKA)
        await ha.posun(60)
        assert otazky(ha) == [] and posledna(ha) == "Obývačka: svetlo Lampa. Hlas to už pozná."
        assert [z["entita"] for z in domov.nove.stav()["zaradit"]] == ["light.vzor_hned"]
        pridaj(ha, "z-potom", "Roleta v pivnici", ("cover.vzor_potom", None, "open", {"trieda": "shutter"}))
        await ha.posun(60)
        assert list(tlacidla(otazky(ha)[0]))[0] == "Pivnica"                            # miestnosť z mena je prvá
        ha.zariadenia["z-potom"].area_id = CHODBA                                       # človek ju medzitým zaradil v aplikácii
        ha.udalost("device_registry_updated", {"action": "update", "device_id": "z-potom", "changes": {"area_id": None}})
        await ha.posun(60)
        assert not domov.nove.caka and "nove_zariadenia" not in ha.opravy
        assert any(o["text"] == "clear_notification" for o in ha.oznamy)                # stará otázka z telefónu zmizla
    beh(monkeypatch, skuska)


def test_vypinac_o_ktorom_nic_nevieme_sa_opyta_aj_co_ovlada(monkeypatch):
    async def skuska(ha, domov):
        for i, cas in ((1, "2026-01-02T03:04:05+00:00"), (2, "2026-01-02T03:24:05+00:00")):
            neskor(monkeypatch, cas)                                                    # každý sám, nie jedna spoločná otázka
            pridaj(ha, f"z-{i}", f"Kanál {i}", (f"switch.vzor_kanal_{i}",))
            await ha.posun(60)
        prvy, druhy = otazky(ha)
        await tukni(ha, prvy, "Obývačka")
        assert not pozna(ha, "switch.vzor_kanal_1") and domov.nove.stav()["zaradit"] == []
        co = otazky(ha)[-1]
        assert co["text"] == "Neviem, čo ovláda vypínač Kanál 1. Čo na ňom je?"
        await tukni(ha, co, "Svetlo")
        assert pozna(ha, "switch.vzor_kanal_1")
        assert domov.nove.stav()["zaradit"] == [{"entita": "switch.vzor_kanal_1", "oblast": OBYVACKA, "svieti": False,
                                                 "trieda": "svetlo"}]
        await tukni(ha, druhy, "Pivnica")
        await tukni(ha, otazky(ha)[-1], "Niečo iné")
        assert not pozna(ha, "switch.vzor_kanal_2") and len(domov.nove.stav()["zaradit"]) == 1
        assert "povedzte to agentovi" in posledna(ha) and not domov.nove.caka
    beh(monkeypatch, skuska)


def test_na_telefon_a_sluzbu_sa_nepyta_a_vypinac_svetla_spozna_podla_mena(monkeypatch):
    async def skuska(ha, domov):
        pridaj(ha, "z-pocasie", "Predpoveď", ("sensor.vzor_vonku", "Vonku", "7", {"trieda": "temperature"}))
        ha.zariadenia["z-pocasie"].entry_type = "service"
        pridaj(ha, "z-telefon", "Telefón", ("sensor.vzor_svetlo_telefonu", "Svetlo telefónu", "3", {"trieda": "illuminance"}))
        ha.register["sensor.vzor_svetlo_telefonu"].polia["platform"] = "mobile_app"
        await ha.posun(60)
        assert ha.oznamy == [] and domov.nove.stav() == {"vybavene": [], "zaradit": []}       # postará sa o ne časovač na mozgu
        pridaj(ha, "z-rele", "Relé", ("switch.vzor_1", "Svetlo v chodbe"), ("switch.vzor_2", "Ventilátor"), oblast=CHODBA)
        await ha.posun(60)
        assert [(z["entita"], z["trieda"]) for z in domov.nove.stav()["zaradit"]] == [
            ("switch.vzor_1", "svetlo"), ("switch.vzor_2", "")]
    beh(monkeypatch, skuska)


def test_hlasom(monkeypatch):
    async def skuska(ha, domov):
        async def nove(izba, ktore=""):
            return (await povedz(ha, None, zamer="NoveKde", izba=izba, ktore=ktore)).text
        assert await nove("pivnica") == "Žiadne nové zariadenie na miestnosť nečaká."
        assert "RedimoDomovNoveKde" in ha.zamery and not domov.nove.zamer.da_sa()       # AI ho dovtedy nevidí
        pridaj(ha, "z-1", "Lampa", ("light.vzor_1",))
        pridaj(ha, "z-2", "Kávovar", ("switch.vzor_2",))
        pridaj(ha, "z-3", "Vchod", ("lock.vzor_3", "Vchod", "locked"))
        pridaj(ha, "z-4", "Lustre", ("light.vzor_4",))
        await ha.posun(60)
        assert domov.nove.zamer.da_sa() and (await nove("obyvacka")).startswith("Je ich viac: ")
        assert (await nove("obyvacka", "nové svetlo")).startswith("Je ich viac: svetlo Lampa a svetlo Lustre.")
        assert await nove("v pivnici", "kávovar") == "Pivnica: vypínač Kávovar. Hlas to už pozná."
        assert "Miestnosť podkrovie nepoznám" in await nove("podkrovie", "lampa")
        assert "správca v telefóne" in await nove("obyvacka", "zámok") and "z-3" in domov.nove.caka
        assert await nove("obyvacka", "nové svetlá") == "Obývačka: svetlo Lampa a svetlo Lustre. Hlas to už pozná."
        assert ha.zariadenia["z-4"].area_id == OBYVACKA
        assert await nove("-") == "Dobre, zámok Vchod používať nebudem." and not domov.nove.caka
    beh(monkeypatch, skuska)


def test_odpovedat_smie_len_spravca_a_miestnost_sa_da_napisat(monkeypatch):
    ha = domacnost()
    ha.telefon("peter", PETER, "device_tracker.vzor_peter")

    async def skuska(h, domov):
        h.data["mobile_app"]["config_entries"]["telefon-jana"].data["os_name"] = "iOS"
        pridaj(h, "z-1", "Lampa", ("light.vzor_1",))
        await h.posun(60)
        o = otazky(h)[0]
        assert {x["komu"] for x in h.oznamy} == {"telefon-jana"}
        assert list(tlacidla(o)) == ["Obývačka", "Pivnica", "Chodba", "Nepoužívať"]     # iPhone ukáže všetky
        await tukni(h, o, "Pivnica", ucet=PETER)
        assert h.zariadenia["z-1"].area_id is None
        h.data["mobile_app"]["config_entries"]["telefon-jana"].data["os_name"] = "Android"
        pridaj(h, "z-2", "Stolná", ("light.vzor_2",))
        await h.posun(60)
        o = otazky(h)[-1]
        ina = next(a for a in o["actions"] if a["title"] == "Iná miestnosť")
        assert ina["behavior"] == "textInput"
        await tukni(h, o, "Iná miestnosť", reply_text="hocikde")
        assert "„hocikde“ nepoznám" in posledna(h) and h.zariadenia["z-2"].area_id is None
        await tukni(h, o, "Iná miestnosť", reply_text=" na chodbe ")
        assert h.zariadenia["z-2"].area_id == CHODBA
        await tukni(h, o, "Obývačka")                                                   # druhé ťuknutie už nič nezmení
        assert h.zariadenia["z-2"].area_id == CHODBA and posledna(h) == "Toto je už vybavené."
    beh(monkeypatch, skuska, ha=ha)


def test_oprava_zaradi_vsetko_naraz_aj_po_jednom(monkeypatch):
    ha = domacnost()

    async def cele():
        modul = ph.integracia(monkeypatch)
        domov = await spusti(ha, modul, nastavenie())
        repairs = __import__(modul.__name__ + ".repairs", fromlist=["x"])
        pridaj(ha, "z-1", "Lampa", ("light.vzor_1",))
        pridaj(ha, "z-2", "Kanál 1", ("switch.vzor_2",))
        pridaj(ha, "z-3", "Chodba", ("binary_sensor.vzor_3", None, "off", {"trieda": "motion"}))
        await ha.posun(60)
        f = await repairs.async_create_fix_flow(ha, "nove_zariadenia", None)
        f.hass = ha

        def polia(krok):
            return {str(k): v for k, v in krok["data_schema"].schema.items()}
        k = await f.async_step_init({"issue_id": "nove_zariadenia"})                    # Home Assistant dá prvému kroku toto
        assert k["step_id"] == "vsetky" and [o["label"] for o in polia(k)["izba"]["options"]] == [
            "Každé je inde, zaradím ich po jednom", "Obývačka", "Pivnica", "Chodba", "Žiadne z nich nepoužívať"]
        k = await f.async_step_vsetky({"izba": "po_jednom"})
        assert (k["step_id"], k["description_placeholders"], set(polia(k))) == ("jedno", {"co": "svetlo Lampa"}, {"izba"})
        k = await f.async_step_jedno({"izba": OBYVACKA})
        assert k["description_placeholders"] == {"co": "vypínač Kanál 1"} and set(polia(k)) == {"izba", "ucel"}
        k = await f.async_step_jedno({"izba": PIVNICA, "ucel": "bezne"})
        assert set(polia(k)) == {"izba", "svieti"} and polia(k)["izba"]["options"][0]["label"] == "Chodba"
        assert await f.async_step_jedno({"izba": CHODBA, "svieti": False}) == {"type": "create_entry", "data": {}}
        assert not domov.nove.caka and "nove_zariadenia" not in ha.opravy
        assert {z["entita"]: (z["oblast"], z["svieti"]) for z in domov.nove.stav()["zaradit"]} == {
            "light.vzor_1": (OBYVACKA, False), "switch.vzor_2": (PIVNICA, False), "binary_sensor.vzor_3": (CHODBA, False)}
        for i in (4, 5):
            pridaj(ha, f"z-{i}", f"Lampa {i}", (f"light.vzor_{i}",))
        await ha.posun(60)
        f = await repairs.async_create_fix_flow(ha, "nove_zariadenia", None)
        f.hass = ha
        assert (await f.async_step_vsetky({"izba": "nepouzivat"}))["type"] == "create_entry"
        await ha.posun(5)
        assert not pozna(ha, "light.vzor_4") and domov.nove.odmietnute == {"z-4", "z-5"}
        await ha.dokonci()
    asyncio.run(cele())


def test_oprava_ma_texty_pre_kazdy_krok_a_pole():
    zdroj = (ph.ZDROJ / "repairs.py").read_text(encoding="utf-8")
    texty = json.loads((ph.ZDROJ / "translations/sk.json").read_text(encoding="utf-8"))
    kroky = texty["issues"]["nove_zariadenia"]["fix_flow"]["step"]
    assert set(re.findall(r'step_id="(\w+)"', zdroj)) == set(kroky)
    assert {p for k in kroky.values() for p in k["data"]} == set(re.findall(r'probatio\.Required\("(\w+)"', zdroj))


def test_bez_telefonu_sa_opyta_na_obrazovke_a_bez_strazcu_neponukne_nic(monkeypatch):
    ha = domacnost()
    del ha.data["mobile_app"]

    async def skuska(h, domov):
        domov._straz_plati = lambda: False
        pridaj(h, "z-1", "Lampa", ("light.vzor_1",))
        await h.posun(60)
        assert h.oznamy == [] and not pozna(h, "light.vzor_1")
        domov._straz_plati = lambda: True
        prikaz = next(p for p in h.prikazy if p.__name__ == "_ws_nove")                 # časovač na stroji mozog
        von = []
        await prikaz(h, SimpleNamespace(send_result=lambda _id, v: von.append(v)), {"id": 1})
        assert von == [{"vybavene": ["cislo-light-vzor_1"], "zaradit": [], "meno": False}] and pozna(h, "light.vzor_1")
        assert [o["komu"] for o in h.oznamy] == ["obrazovka"] and "Nastavenia, Systém, Opravy" in h.oznamy[0]["text"]
    beh(monkeypatch, skuska, ha=ha)


def test_mozog_povie_ako_dopadli_moduly(monkeypatch):
    async def skuska(ha, domov):
        volane = []

        async def zavolaj(co, **_):
            volane.append(co)
        domov.clenovia.zavolaj = zavolaj
        pridaj(ha, "z-1", "Lampa", ("light.vzor_1",), oblast=OBYVACKA)
        await ha.posun(60)
        assert volane == ["zariadenia"]                                                 # mozog sa to dozvie hneď
        prikaz = next(p for p in ha.prikazy if p.__name__ == "_ws_zaradene")
        spojenie = SimpleNamespace(send_result=lambda _id: None)
        await prikaz(ha, spojenie, {"id": 1, "entity": ["light.vzor_1"], "moduly": ["Svetlá"], "ok": True})
        assert domov.nove.stav()["zaradit"] == [] and posledna(ha).endswith("aj moduly: Svetlá.")
        await prikaz(ha, spojenie, {"id": 2, "entity": [], "moduly": [], "ok": False})
        assert "krok 09-moduly" in posledna(ha)
    beh(monkeypatch, skuska)
