"""Správanie modulu kúrenie vo virtuálnom čase: plán, ručná zmena, okno, budík, pokazený termostat, kotol a odpovede."""
from datetime import datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import TERAZ, Dom, km, uprav, vzor

SPALNA, KUCHYNA, OKNO, KOTOL = "climate.vzor_s", "climate.vzor_k", "binary_sensor.vzor_okno", "switch.vzor_kotol"
SENZOR, RUCNE = "sensor.redimo_domov_kurenie", "input_text.redimo_domov_kurenie_rucne_spalna"
PREC, DOVOLENKA = "input_boolean.redimo_domov_odchod_prec", "input_boolean.redimo_domov_dovolenka"
TEPLOTY = "input_number.redimo_domov_kurenie_"
PRECO, STUPNE = "RedimoDomovKureniePreco", "RedimoDomovKurenieStupne"
NASTAV, ZMEN = "RedimoDomovKurenieNastav", "RedimoDomovKurenieZmen"
_vypln = p.vypln


def termostat(je=20.0, ma=19.0, stav="heat", izba="spalna", **atributy):
    return {"stav": stav, "oblast": "vzor_" + izba, "atributy": {
        "friendly_name": "Hlavica", "temperature_unit": "°C", "min_temp": 5, "max_temp": 30, "target_temp_step": 0.5,
        "hvac_modes": ["off", "heat"], "temperature": ma, "current_temperature": je, **atributy}}


def okno(stav="off"):
    return {"stav": stav, "oblast": "vzor_spalna", "atributy": {"device_class": "window"}}


def nastav_teplotu(dom, entita, data):
    if entita not in dom.pokazene:
        dom._zmen(entita, dom.states(entita), {"temperature": data["temperature"]})


def dom_s_kurenim(stavy=None, teraz=TERAZ, *, roly=None, navyse=("budik", "odchod"), profil=None, zaciatok=True):
    """Spálňa s jedným termostatom a oknom. Navyse sú moduly, s ktorými kúrenie počíta a v strome ešte nemusia byť."""
    profil = uprav(profil or vzor(), roly=roly or {})
    with mock.patch.object(p, "vypln", lambda pr, id_, nasadene, hlas: _vypln(pr, id_, (*nasadene, *navyse), hlas)):
        dom = Dom(profil, {SPALNA: termostat(), OKNO: okno(), **(stavy or {})}, teraz, moduly=("hlas", "kurenie"),
                  sluzby={"climate.set_temperature": nastav_teplotu})
    if zaciatok:
        dom.cakaj(120)                                      # prvá minúta nastaví teploty izieb, druhá pošle plán
    return dom


def s_kotlom(stavy=None, kotol=KOTOL, stav="off", **k):
    return dom_s_kurenim({kotol: stav, **(stavy or {})}, roly={"kurenie.kotol": kotol}, **k)


def povely(dom, entita=SPALNA):
    return [d["temperature"] for _, d in dom.sluzby_volane("climate.set_temperature") if entita in d["entity_id"]]


def ma(dom, entita=SPALNA):
    return dom.stavy[entita]["atributy"]["temperature"]


def otoc(dom, stupne, entita=SPALNA):
    """Človek otočil kolieskom."""
    dom.zmen(entita, dom.states(entita), temperature=stupne)


def zmeraj(dom, stupne, entita=SPALNA):
    """Termostat sa ozval s novou teplotou."""
    dom.zmen(entita, dom.states(entita), current_temperature=stupne)
    dom.stavy[entita]["zmenene"] = dom.teraz


def oznamy(dom):
    return [d["message"] for _, d in dom.sluzby_volane("persistent_notification.create")]


def restart(dom):
    """Pamäť a pomocníci ostanú, zariadeniam sa stratí čas poslednej zmeny."""
    for e, s in dom.stavy.items():
        if not e.startswith(("input_", "sensor.redimo")):
            s["zmenene"] = dom.teraz
    dom._behy = []
    dom.start()


def o(hodina, minuta=0, den=14):
    return TERAZ.replace(day=den, hour=hodina, minute=minuta)


# --- plán --------------------------------------------------------------------------------------

def test_plan_posle_kazdu_teplotu_len_raz():
    dom = dom_s_kurenim(teraz=o(5, 30))
    assert ma(dom) == 18
    dom.cakaj(24 * 3600)
    assert povely(dom) == [18, 21, 18, 21, 18]              # noc, ráno, deň, večer a noc; nič sa neopakuje, šetrí batériu


@pytest.mark.parametrize("kedy, stupne", [
    (o(6), 21), (o(8), 18), (o(15), 21), (o(22), 18), (o(0, 0, 15), 18), (o(7, 50, 17), 18), (o(9, 0, 17), 21), (o(6, 30, 19), 21)])
def test_cast_dna_vikend_a_polnoc(kedy, stupne):
    assert ma(dom_s_kurenim(teraz=kedy)) == stupne          # 17. je sobota, 19. pondelok


def test_noc_po_polnoci_patri_predoslemu_dnu():
    dom = dom_s_kurenim({"input_datetime.redimo_domov_kurenie_noc": "00:30:00"}, teraz=o(23, 50))
    assert ma(dom) == 21
    dom.cakaj(45 * 60)
    assert ma(dom) == 18


@pytest.mark.parametrize("den", ["2026-10-25", "2027-03-28"])
def test_zmena_casu_nepokazi_rano(den):
    zona = ZoneInfo("Europe/Bratislava")                    # nedeľa, ráno od 8:00 miestneho času
    for cas, stupne in (("07:50", 18), ("08:01", 21)):
        assert ma(dom_s_kurenim(teraz=datetime.fromisoformat(f"{den} {cas}").replace(tzinfo=zona))) == stupne


@pytest.mark.parametrize("casy", ["00:00:00", "unknown"])
def test_bez_casov_nic_neposiela_a_prizna_to(casy):
    mena = [f"input_datetime.redimo_domov_kurenie_{v}{c}" for v in ("", "vikend_") for c in ("rano", "den", "vecer", "noc")]
    dom = dom_s_kurenim(dict.fromkeys(mena, casy))
    assert povely(dom) == []
    assert "nemá nastavené časy" in dom.povedz(PRECO)
    assert "nič nezmenila" in dom.povedz(NASTAV, izba="spalna", stupne=20)


def test_hranice_profilu_a_mraz_platia_pre_vsetko():
    dom = dom_s_kurenim(profil=uprav(vzor(), teplota=(5, 20)))
    assert ma(dom) == 20                                    # aj začiatočných 21 sa zmestí pod najviac
    dom.povedz(NASTAV, izba="spalna", stupne=30)
    assert ma(dom) == 20
    dom.povedz(NASTAV, izba="spalna", stupne=5)
    assert ma(dom) == 7
    otoc(dom, 5)
    dom.cakaj(120)
    assert ma(dom) == 7                                     # ani rukou sa pod ochranu pred mrazom nedá


def test_teploty_izby_zacnu_rozumne_a_nastavenie_cloveka_ostane():
    dom = dom_s_kurenim()
    pohoda = TEPLOTY + "pohoda_spalna"
    assert float(dom.states(pohoda)) == 21
    dom.zmen(pohoda, "7.0")                                 # aj najnižšia hodnota je voľba človeka
    dom.cakaj(120)
    assert dom.states(pohoda) == "7.0" and ma(dom) == 7
    # Zmena hraníc v profile by pomocníka zhodila na najnižšiu hodnotu a izba by vychladla.
    dom.stavy[SENZOR]["atributy"]["zavedene"] = {"spalna": "7 22"}
    dom.cakaj(120)
    assert float(dom.states(pohoda)) == 21 and ma(dom) == 21


# --- preč a dovolenka ---------------------------------------------------------------------------

def test_prec_a_spat_vrati_plan_nie_staru_hodnotu():
    dom = dom_s_kurenim({PREC: "off"})
    otoc(dom, 23)
    dom.cakaj(60)
    for _ in range(3):                                      # opakovaný odchod teplotu ďalej neznižuje
        dom.zmen(PREC, "on")
        dom.cakaj(120)
        assert ma(dom) == 18
        dom.zmen(PREC, "off")
        dom.cakaj(120)
        assert ma(dom) == 21


def test_rucna_zmena_z_jedneho_odchodu_neplati_pri_dalsom():
    dom = dom_s_kurenim({PREC: "on"})
    otoc(dom, 23)
    dom.cakaj(120)
    assert ma(dom) == 23
    for stav, stupne in (("off", 21), ("on", 18)):
        dom.zmen(PREC, stav)
        dom.cakaj(120)
        assert ma(dom) == stupne


@pytest.mark.parametrize("stavy, navyse, stupne", [
    ({PREC: "on", DOVOLENKA: "on"}, ("odchod",), 16), ({PREC: "on"}, ("odchod",), 17), ({PREC: "on"}, (), 16)])
def test_dovolenka_pred_prec_pred_nocou(stavy, navyse, stupne):
    dom = dom_s_kurenim(stavy, teraz=o(23), navyse=navyse)
    dom.zmen(TEPLOTY + "usporna_spalna", "17")
    dom.zmen(TEPLOTY + "noc_spalna", "16")
    dom.cakaj(60)
    assert ma(dom) == stupne                                # bez modulu odchod sa prepínač neberie do úvahy


# --- budík --------------------------------------------------------------------------------------

BUDIK = "input_datetime.redimo_domov_budik_najblizsie_spalna"


def budik(cas, opakovanie="raz"):
    return {BUDIK: cas, "input_select.redimo_domov_budik_opakovanie_spalna": opakovanie}


def test_budik_posunie_rano_a_po_zazvoneni_sa_noc_nevrati():
    dom = dom_s_kurenim(budik("2026-01-15 05:00:00"), teraz=o(3, 50, 15))
    assert ma(dom) == 18
    dom.cakaj(10 * 60)
    assert ma(dom) == 21                                    # hodina pred budíkom
    dom.cakaj(65 * 60)
    dom.zmen(BUDIK, "2026-01-16 05:00:00")                  # odzvonil a čaká na ďalší deň
    dom.cakaj(5 * 60)
    assert ma(dom) == 21


@pytest.mark.parametrize("cas, opakovanie, predstih, kedy, stupne", [
    ("2026-01-15 05:00:00", "vypnutý", "60", o(4, 30, 15), 18), ("2026-01-15 09:00:00", "raz", "60", o(6, 5, 15), 21),
    ("unknown", "raz", "60", o(4, 30, 15), 18), ("2026-01-15 05:00:00", "raz", "300", o(3, 20, 15), 18),
    ("2026-01-15 05:00:00", "raz", "300", o(3, 35, 15), 21)])
def test_budik_vypnuty_neskory_a_strop_predstihu(cas, opakovanie, predstih, kedy, stupne):
    stavy = {**budik(cas, opakovanie), TEPLOTY + "predstih": predstih}
    assert ma(dom_s_kurenim(stavy, teraz=kedy)) == stupne


# --- ručná zmena --------------------------------------------------------------------------------

def test_koliesko_plati_do_dalsej_zmeny_planu_a_prezije_restart():
    dom = dom_s_kurenim(teraz=o(21, 30))
    otoc(dom, 23.5)
    dom.cakaj(60)
    assert dom.states(RUCNE) == "23.5;vecer 2026-01-14"
    restart(dom)
    dom.cakaj(20 * 60)
    assert ma(dom) == 23.5 and povely(dom) == [21]
    dom.cakaj(12 * 60)
    assert ma(dom) == 18 and dom.states(RUCNE) == ""


def test_druhy_termostat_v_izbe_sa_prida():
    dom = dom_s_kurenim({"climate.vzor_s2": termostat()})
    otoc(dom, 23)
    dom.cakaj(60)
    assert ma(dom, "climate.vzor_s2") == 23


def test_hlasom_povie_co_nastavila_a_dokedy():
    dom = dom_s_kurenim()
    assert dom.povedz(NASTAV, izba="spalna", stupne=20) == "Nastavila som v spálni dvadsať stupňov. Platí do desiatej v noci."
    assert dom.povedz(ZMEN, izba="spalna", o_kolko=1.5, smer="viac").startswith("Nastavila som v spálni dvadsaťjeden a pol stupňa.")
    assert dom.povedz(ZMEN, preferred_area_id="vzor_spalna", smer="menej").startswith("Nastavila som v spálni dvadsať a pol stupňa.")
    assert dom.povedz(NASTAV, izba="spalna", stupne=30).startswith(
        "Viac než dvadsaťšesť stupňov sa nastaviť nedá. Nastavila som v spálni dvadsaťšesť stupňov.")
    dom.zmen(DOVOLENKA, "on")
    assert dom.povedz(NASTAV, izba="spalna", stupne=20).endswith("Platí, kým je zapnutá dovolenka.")


@pytest.mark.parametrize("je, pocit, stupne", [(23, "zima", 24), (19, "zima", 22), (24, "teplo", 20), (19, "teplo", 18)])
def test_pocit_sa_riadi_aj_tym_kolko_v_izbe_naozaj_je(je, pocit, stupne):
    dom = dom_s_kurenim({SPALNA: termostat(je=je)})
    dom.povedz(ZMEN, pocit=pocit)                           # jediná izba s termostatom, netreba ju menovať
    assert ma(dom) == stupne


def test_co_termostat_nepotvrdil_netvrdi():
    dom = dom_s_kurenim()
    dom.pokazene.add(SPALNA)
    veta = dom.povedz(NASTAV, izba="spalna", stupne=23)
    assert "zatiaľ nepotvrdil" in veta and "Nastavila som" not in veta
    assert dom.spusti("redimo_domov_kurenie_nastav", kde="Spálňa", teplota=23)["ok"] is False


@pytest.mark.parametrize("stavy, data, text", [
    ({SPALNA: "unavailable"}, {"kde": "spálňa", "teplota": 20}, "Nevidím v spálni"),
    ({SPALNA: termostat(stav="unavailable", temperature=None)}, {"kde": "spálňa", "teplota": 20}, "neodpovedá"),
    ({SPALNA: termostat(stav="off")}, {"kde": "spálňa", "zmena": 1}, "vypnuté na termostate"),
    ({SPALNA: termostat(stav="cool")}, {"kde": "spálňa", "teplota": 20}, "nedovolí"),
    ({}, {"kde": "kúpeľňa", "teplota": 20}, "Nevidím v kúpeľni"), ({}, {"kde": "pivnica", "teplota": 20}, "nepoznám"),
    ({}, {"kde": "spálňa"}, "koľko stupňov"), ({}, {"kde": "dom", "teplota": 20}, "v ktorej miestnosti"),
    ({KUCHYNA: termostat(izba="kuchyna")}, {"zmena": 1}, "v ktorej miestnosti")])
def test_ked_sa_neda_povie_preco_a_nic_nezmeni(stavy, data, text):
    dom = dom_s_kurenim(stavy)
    pred = len(povely(dom))
    odpoved = dom.spusti("redimo_domov_kurenie_nastav", **data)
    assert odpoved["ok"] is False and text in odpoved["veta"]
    assert len(povely(dom)) == pred and dom.states(RUCNE) in ("unknown", "")


def test_klimatizacie_vypnuteho_termostatu_ani_bojlera_sa_nedotkne():
    dom = dom_s_kurenim({"climate.a": termostat(stav="cool"), "climate.b": termostat(stav="off"),
                         "climate.c": termostat(stav="auto", hvac_modes=["auto", "cool"]), "climate.d": termostat(max_temp=60),
                         "climate.e": termostat(friendly_name="Bojler"), "climate.f": termostat(stav="auto")})
    dom.cakaj(300)
    assert [e for e in "abcdef" if povely(dom, "climate." + e)] == ["f"]


# --- okno --------------------------------------------------------------------------------------

def test_okno_po_dvoch_minutach_a_spat_na_rucnu_zmenu():
    dom = dom_s_kurenim()
    otoc(dom, 23)
    dom.cakaj(60)
    dom.zmen(OKNO, "on")
    dom.cakaj(100)
    assert ma(dom) == 23
    dom.cakaj(80)
    assert ma(dom) == 7
    restart(dom)
    dom.cakaj(60)
    assert ma(dom) == 7                                     # reštart okno nezatvoril
    veta = dom.povedz(NASTAV, izba="spalna", stupne=22)
    assert "otvorené okno" in veta and "nastavím dvadsaťdva stupňov" in veta and ma(dom) == 7
    dom.zmen(OKNO, "off")
    dom.cakaj(60)
    assert ma(dom) == 22


def test_hlavica_ktoru_vypol_nas_povel_sa_po_zatvoreni_okna_vrati():
    def hlavica(dom, entita, data):
        dom._zmen(entita, "off" if data["temperature"] <= 7 else "heat", {"temperature": data["temperature"]})
    dom = dom_s_kurenim()
    dom.sluzby["climate.set_temperature"] = hlavica
    dom.zmen(OKNO, "on")
    dom.cakaj(240)
    assert dom.states(SPALNA) == "off"
    dom.zmen(OKNO, "off")
    dom.cakaj(60)
    assert dom.states(SPALNA) == "heat" and ma(dom) == 21


def test_nedostupny_snimac_okna_nenecha_izbu_vychladnut():
    dom = dom_s_kurenim({OKNO: okno("unavailable")})
    assert ma(dom) == 21
    dom.zmen(OKNO, "on")
    dom.cakaj(240)
    dom.zmen(OKNO, "unavailable")
    dom.cakaj(1800)
    assert ma(dom) == 7
    dom.cakaj(2000)
    assert ma(dom) == 21


@pytest.mark.parametrize("mesiac, pocet", [(1, 1), (6, 0)])
def test_otvorene_okno_pripomenie_raz_a_len_v_zime(mesiac, pocet):
    dom = dom_s_kurenim(teraz=TERAZ.replace(month=mesiac))
    dom.zmen(OKNO, "on")
    dom.cakaj(29 * 60)
    assert oznamy(dom) == []
    dom.cakaj(3 * 3600)
    assert len(oznamy(dom)) == pocet and all("V spálni" in x for x in oznamy(dom))


def test_o_okne_ktore_smie_ostat_otvorene_nepise_ale_nekuri():
    dom = dom_s_kurenim(roly={"dom.nehlasit": (OKNO,)})
    dom.zmen(OKNO, "on")
    dom.cakaj(2 * 3600)
    assert oznamy(dom) == [] and ma(dom) == 7
    druhe = "binary_sensor.vzor_okno2"
    dom = dom_s_kurenim({druhe: okno()}, roly={"dom.nehlasit": (OKNO,)})
    dom.zmen(OKNO, "on")
    dom.zmen(druhe, "on")
    dom.cakaj(2 * 3600)
    assert len(oznamy(dom)) == 1


# --- termostat, ktorý neposlúcha ----------------------------------------------------------------

def test_povel_skusi_trikrat_povie_raz_a_potom_skusa_raz_za_hodinu():
    dom = dom_s_kurenim(zaciatok=False)
    dom.pokazene.add(SPALNA)
    dom.cakaj(13 * 60)
    assert povely(dom) == [21, 21, 21] and oznamy(dom) == []
    dom.cakaj(6 * 60)
    assert len(oznamy(dom)) == 1 and "trikrát neprijal" in oznamy(dom)[0]
    dom.cakaj(2 * 3600)
    assert len(povely(dom)) == 5 and len(oznamy(dom)) == 1
    dom.pokazene.clear()
    dom.cakaj(3600)
    assert ma(dom) == 21


def test_nedostupny_termostat_povie_po_hodine_raz_a_ostatne_ide_dalej():
    dom = dom_s_kurenim({KUCHYNA: termostat(izba="kuchyna")})
    dom.zmen(SPALNA, "unavailable")
    otoc(dom, 22, KUCHYNA)
    dom.cakaj(58 * 60)
    assert oznamy(dom) == [] and ma(dom, KUCHYNA) == 22
    dom.cakaj(4 * 60)
    assert len(oznamy(dom)) == 1 and "v spálni" in oznamy(dom)[0]
    dom.zmen(SPALNA, "heat")                                # krátke spamätanie správu nezopakuje
    dom.cakaj(120)
    dom.zmen(SPALNA, "unavailable")
    dom.cakaj(2 * 3600)
    assert len(oznamy(dom)) == 1


def test_termostat_ktory_len_mlci_je_v_poriadku():
    dom = dom_s_kurenim({SPALNA: {**termostat(je=21), "zmenene": TERAZ - timedelta(hours=20)}})
    dom.cakaj(3 * 3600)
    assert oznamy(dom) == [] and povely(dom) == [21]


# --- kotol --------------------------------------------------------------------------------------

def zapnuty(dom):
    return dom.states(KOTOL) == "on"


def test_kotol_ide_len_podla_potreby_a_drzi_beh_aj_prestavku():
    dom = s_kotlom({SPALNA: termostat(je=20.7)})
    dom.cakaj(600)
    assert not zapnuty(dom)                                 # rozdiel pod pol stupňa
    zmeraj(dom, 20.4)
    dom.cakaj(60)
    assert zapnuty(dom)
    zmeraj(dom, 21)
    dom.cakaj(8 * 60)
    assert zapnuty(dom)                                     # najkratší beh
    dom.cakaj(3 * 60)
    assert not zapnuty(dom)
    zmeraj(dom, 20)
    dom.cakaj(8 * 60)
    assert not zapnuty(dom) and "prestávku" in dom.povedz(PRECO)
    dom.cakaj(3 * 60)
    assert zapnuty(dom)


@pytest.mark.parametrize("stavy", [{SPALNA: termostat(je=15), OKNO: okno("on")}, {SPALNA: termostat(je=15, stav="off")}])
def test_kotol_pre_okno_ani_vypnuty_termostat_nebezi(stavy):
    dom = s_kotlom(stavy)
    dom.cakaj(1800)
    assert not zapnuty(dom)


def test_kotol_bez_udajov_do_hodiny_vypne():
    dom = s_kotlom({SPALNA: termostat(je=18)})
    assert zapnuty(dom)
    dom.zmen(SPALNA, "unavailable")
    dom.cakaj(30 * 60)
    assert zapnuty(dom)
    restart(dom)                                            # reštart hodinu nezačne odznova
    dom.cakaj(30 * 60)
    assert not zapnuty(dom) and any("kotol vypínam" in x for x in oznamy(dom))
    dom.zmen(SPALNA, "heat")
    dom.cakaj(12 * 60)
    assert zapnuty(dom)


def test_kotol_nebezi_naslepo_podla_starej_hodnoty():
    dom = s_kotlom({SPALNA: termostat(je=18)})
    dom.cakaj(60 * 60)
    assert not zapnuty(dom) and "neozval" in " ".join(oznamy(dom))
    dom.cakaj(2 * 3600)
    assert not zapnuty(dom) and len(oznamy(dom)) == 1
    assert "neozval" in dom.povedz(PRECO) and "neozval" in dom.povedz(PRECO, izba="spalna")
    zmeraj(dom, 17.5)
    dom.cakaj(60)
    assert zapnuty(dom)


def test_rucne_vypnuty_kotol_necha_do_zmeny_planu():
    dom = s_kotlom({SPALNA: termostat(je=17)}, teraz=o(14, 30))
    assert zapnuty(dom)
    dom.zmen(KOTOL, "off")
    dom.cakaj(20 * 60)
    assert not zapnuty(dom) and len(oznamy(dom)) == 1 and "ručne" in oznamy(dom)[0]
    assert "prepol ručne" in dom.povedz(PRECO, izba="spalna")
    dom.cakaj(12 * 60)
    assert zapnuty(dom)


def test_kotol_po_vypadku_neprepol_clovek():
    dom = s_kotlom({SPALNA: termostat(je=18)})
    dom.zmen(KOTOL, "unavailable")
    dom.cakaj(12 * 60)
    dom.zmen(KOTOL, "off")
    dom.cakaj(60)
    assert zapnuty(dom) and oznamy(dom) == []


def test_kotol_ktory_neprijal_povel_povie_raz():
    dom = s_kotlom({SPALNA: termostat(je=18)}, zaciatok=False)
    dom.pokazene.add(KOTOL)
    dom.cakaj(40 * 60)
    assert len(dom.sluzby_volane("switch.turn_on")) == 3 and len(oznamy(dom)) == 1
    assert "neprijal povel" in dom.povedz(PRECO)


def test_kotol_cez_termostat():
    hala = "climate.vzor_hala"
    dom = s_kotlom({SPALNA: termostat(je=18)}, hala, termostat(je=22, ma=21, izba="kuchyna", max_temp=35))
    assert povely(dom, hala) == [30]                        # nie je to izbový termostat, plán sa ho netýka
    dom.cakaj(600)
    zmeraj(dom, 21.5)
    dom.cakaj(120)
    assert povely(dom, hala) == [30, 15]
    otoc(dom, 22, hala)
    dom.cakaj(1200)
    assert ma(dom, hala) == 22
    dom = s_kotlom({SPALNA: termostat(je=18)}, hala, termostat(stav="off", izba="kuchyna"))
    assert povely(dom, hala) == [] and "vypnutý na svojom termostate" in dom.povedz(PRECO)


# --- odpovede ----------------------------------------------------------------------------------

def test_kolko_je_v_izbe():
    dom = dom_s_kurenim({SPALNA: termostat(je=19.4), "sensor.vlhka": {
        "stav": "22.0", "oblast": "vzor_kupelna", "atributy": {"device_class": "temperature", "unit_of_measurement": "°C"}}})
    assert dom.povedz(STUPNE, izba="spalna") == "V spálni je devätnásť a pol stupňa, nastavené je dvadsaťjeden stupňov."
    assert dom.povedz(STUPNE, preferred_area_id="vzor_kupelna") == "V kúpeľni je dvadsaťdva stupňov."
    assert dom.povedz(STUPNE, izba="kuchyna") == "Neviem, v kuchyni nemám čím merať teplotu."
    assert dom.povedz(STUPNE).startswith("Neviem, v ktorej miestnosti.")
    dom.zmen(SPALNA, "unavailable")
    assert dom.povedz(STUPNE, izba="spalna") == "Neviem, termostat v spálni neodpovedá."


MRTVY = termostat(stav="unavailable", temperature=None)


@pytest.mark.parametrize("stavy, kedy, izba, text", [
    ({SPALNA: termostat(je=22)}, TERAZ, "spalna", "V spálni je dvadsaťdva stupňov a nastavené je dvadsaťjeden stupňov. Preto sa nekúri."),
    ({SPALNA: termostat(je=19)}, o(23), "spalna",
     "V spálni je devätnásť stupňov a nastavené je osemnásť stupňov, lebo je noc. Preto sa nekúri."),
    ({SPALNA: termostat(je=19)}, TERAZ, "spalna", "V spálni je devätnásť stupňov a nastavené je dvadsaťjeden stupňov. Termostat má kúriť."),
    ({SPALNA: termostat(je=19, hvac_action="heating")}, TERAZ, None,
     "Kúri sa. V spálni je devätnásť stupňov a nastavené je dvadsaťjeden stupňov."),
    ({SPALNA: termostat(je=19)}, o(23), None, "Nekúri sa, lebo v izbách je dosť teplo. Držím nižšiu teplotu, lebo je noc."),
    ({OKNO: okno("on")}, TERAZ, "spalna", "V spálni je otvorené okno, preto sa tam nekúri. Začnem, keď sa zatvorí."),
    ({OKNO: okno("on")}, TERAZ, None, "Pre otvorené okno sa nekúri v spálni."),
    ({SPALNA: MRTVY}, TERAZ, None, "Termostat neodpovedá v spálni."),
    ({SPALNA: termostat(stav="off")}, TERAZ, "spalna", "Kúrenie v spálni je vypnuté na termostate."),
    ({PREC: "on"}, TERAZ, "spalna",
     "V spálni je dvadsať stupňov a nastavené je osemnásť stupňov, lebo nikto nie je doma. Preto sa nekúri."),
    ({SPALNA: termostat(je=None)}, TERAZ, "spalna", "Neviem, termostat v spálni teplotu nehlási.")])
def test_preco_povie_skutocny_dovod(stavy, kedy, izba, text):
    assert dom_s_kurenim(stavy, teraz=kedy).povedz(PRECO, **({"izba": izba} if izba else {})) == text


@pytest.mark.parametrize("stav, text", [
    ("off", "Kúri sa. V spálni je osemnásť stupňov"), ("unavailable", "Nekúri sa, lebo kotol neodpovedá. V spálni")])
def test_preco_s_kotlom(stav, text):
    assert s_kotlom({SPALNA: termostat(je=18)}, stav=stav).povedz(PRECO).startswith(text)


def test_preco_je_tu_zima_je_o_izbe_a_preco_sa_nekuri_o_dome():
    dom = dom_s_kurenim({SPALNA: termostat(je=22), OKNO: okno("on")})
    assert dom.povedz(PRECO, tu="ano", preferred_area_id="vzor_spalna").startswith("V spálni je otvorené okno")
    assert dom.povedz(PRECO, preferred_area_id="vzor_kuchyna").startswith("Pre otvorené okno")


def test_dom_bez_termostatov_to_povie_a_nic_nerobi():
    dom = Dom(p.chudobna(), moduly=("hlas", "kurenie"))
    dom.cakaj(300)
    assert dom.volania == [] and dom.povedz(PRECO) == "Nevidím žiadny izbový termostat."


# --- väzby na zvyšok systému ----------------------------------------------------------------------

def test_vzor_mena_kotla_je_rovnaky_ako_v_triedeni():
    balik, _ = _vypln(vzor(), "kurenie")
    assert balik["automation"][0]["variables"]["ohrev"] == km.OHREV.pattern


def test_strazca_pusti_skripty_pre_ai_a_kotol_v_nich_nie_je():
    from triedenie import Dom as Triedenie
    balik, _ = _vypln(uprav(vzor(), roly={"kurenie.kotol": KOTOL}), "kurenie", ("hlas", "kurenie", "odchod"))
    skripty = {f"script.{k}": v for k, v in balik["script"].items()}
    dom = Triedenie([], {}, [], [{"entity_id": e, "attributes": {"friendly_name": s["alias"]}} for e, s in skripty.items()], {}, skripty)
    assert [dom.druhy[s] for s in p.nacitane()["kurenie"].pre_ai] == [{}, {}]
    assert KOTOL not in str([s["sequence"] for s in skripty.values()]) and KOTOL not in str(balik["intent_script"])
    # Prepínač v spúšťači automatizácie, ktorá kúri, by strážca hlasu zobral: „ideme na dovolenku“ by prestalo platiť.
    assert "input_boolean" not in str([a["triggers"] for a in balik["automation"]])
