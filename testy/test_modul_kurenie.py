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
    for e, stav in dom.stavy.items():
        if e.startswith("climate.") and "zmenene" not in (stavy or {}).get(e, {}):
            stav["zmenene"] = teraz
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


BDENIE = "sensor.redimo_domov_bdenie"


def bdie(dom, pokoj=0):
    dom.zmen(BDENIE, "hore", pokoj=pokoj)


def test_nocna_a_usporna_teplota_pocka_kym_je_niekto_hore():
    d = dom_s_kurenim({BDENIE: {"stav": "hore", "atributy": {"pokoj": 0}}}, TERAZ.replace(hour=21, minute=50), zaciatok=False)
    d.cakaj(3600)
    assert d.teraz.hour == 22 and ma(d) == 21                              # noc sa mala začať o desiatej, dom ešte nespí
    assert "Platí, kým sa dom neupokojí." in d.povedz(NASTAV, izba="spalna", stupne=22) and ma(d) == 22
    d.zmen(BDENIE, "pokoj", pokoj=int(d.teraz.timestamp()))
    d.cakaj(120)
    assert ma(d) == 18                                                     # ručná zmena platila do noci, tá sa začala teraz
    bdie(d, int(d.teraz.timestamp()))
    d.cakaj(7200)
    assert ma(d) == 18                                                     # kto sa v noci zobudí, plán nevráti
    d.cakaj(((8 - d.teraz.hour) % 24) * 3600)
    assert d.teraz.hour == 8 and ma(d) == 21                               # ráno prišlo na čas, úsporná cez deň zasa počká
    d.zmen(BDENIE, "pokoj")
    d.cakaj(120)
    assert ma(d) == 18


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


@pytest.mark.parametrize("kotol", [KOTOL, "climate.vzor_hala"], ids=["vypinac", "termostat"])
def test_kotol_sa_vypne_a_izby_kuria_aj_ked_hociktory_povel_skonci_chybou(kotol):
    izby = (SPALNA, KUCHYNA)
    vypni = ("climate.set_temperature" if kotol != KOTOL else "switch.turn_off", kotol)

    def dej():
        dom = s_kotlom({SPALNA: termostat(je=18), KUCHYNA: termostat(je=18, izba="kuchyna")}, kotol, zaciatok=False,
                       stav="off" if kotol == KOTOL else termostat(je=22, ma=15, izba="chodba", max_temp=35))
        dom.cakaj(240)
        dom.podla_planu = [e for e in izby if ma(dom, e) == 21]
        dom.poslane.clear()
        for e in izby:                                      # dom prestane vidieť, koľko je v izbách, kotol nesmie bežať naslepo
            dom.zmen(e, "unavailable")
        dom.cakaj(66 * 60)
        return dom

    def slub(dom, povel):
        skript, komu = povel or ("", None)
        assert set(dom.podla_planu) >= set(izby) - {komu}
        if komu == kotol and dom.states(kotol) in ("off", "heat") and vypni not in dom.poslane:
            return                                          # kotol sa ani nezapol
        assert dom.poslane.count(vypni) == (1 if komu != kotol else 2)
        vypnuty = dom.states(kotol) == "off" if kotol == KOTOL else ma(dom, kotol) == 15
        assert skript.startswith("script.") or any("kotol vypínam" in x for x in oznamy(dom)) is vypnuty, oznamy(dom)
    p.kazdy_povel(dej, slub, okrem=[("persistent_notification.create", None)])


def nemy(dom, entita, sluzba, **udaje):
    """Zariadenie, ktoré na povel nikdy neodpovie. Služba naň čaká donekonečna."""
    povodna = dom.sluzby.get(sluzba, lambda d, e, u: d._zmen(e, sluzba[-2:].strip("_") if e == KOTOL else d.states(e)))
    dom.sluzby[sluzba] = lambda d, e, u: p.Trva(30 * 86400) if e == entita else povodna(d, e, u)


@pytest.mark.parametrize("co, minut, text", [
    ("okno", 35, "V spálni je vyše pol hodiny otvorené okno."), ("mlci", 65, "Termostat v spálni už hodinu neodpovedá"),
    ("naslepo", 70, "Hodinu neviem, koľko je v miestnostiach, preto kotol vypínam."),
    ("slepy", 65, "Termostat v spálni sa hodinu neozval, hoci kotol bežal.")])
def test_oznam_ktory_neodisiel_pride_neskor_a_len_raz(co, minut, text):
    """Za ohlásené platí, až keď sa hlásenie naozaj začalo. Nestratí sa ani to, čoho príčina trvala len chvíľu."""
    dom = s_kotlom({SPALNA: termostat(je=18)})
    dom.spadne = frozenset({("script.redimo_domov_povedz", None), ("script.redimo_domov_napis", None)})
    if co == "okno":
        dom.zmen(OKNO, "on")
    elif co != "slepy":
        dom.zmen(SPALNA, "unavailable")
    dom.cakaj(minut * 60)
    assert oznamy(dom) == []
    dom.spadne = frozenset()
    dom.cakaj(3 * 60)
    dom.cakaj(3600)
    assert len([x for x in oznamy(dom) if text in x]) == 1, oznamy(dom)


def test_oznam_ktory_sa_neda_povedat_pride_hned_pisomne():
    dom = dom_s_kurenim()
    dom.spadne = frozenset({("script.redimo_domov_povedz", None)})
    dom.zmen(OKNO, "on")
    dom.cakaj(3600)
    assert len([x for x in oznamy(dom) if "otvorené okno" in x]) == 1, oznamy(dom)


def test_oznam_pride_raz_aj_ked_v_tej_istej_minute_skonci_rucna_zmena():
    """Vymazanie ručnej zmeny spustí automatizáciu znova. Dovtedy musí byť zapísané aj to, čo už povedala."""
    dom = dom_s_kurenim(teraz=TERAZ.replace(month=1, hour=21, minute=20))
    dom.povedz(NASTAV, izba="spalna", stupne=20)
    dom.cakaj((dom.teraz.replace(minute=30, second=0) - dom.teraz).total_seconds())
    dom.zmen(OKNO, "on")
    dom.cakaj(40 * 60)
    assert len([x for x in oznamy(dom) if "otvorené okno" in x]) == 1 and dom.states(RUCNE) == ""


def test_termostat_ktory_mlci_nezaberie_povely_ostatnym():
    dom = dom_s_kurenim({KUCHYNA: termostat(izba="kuchyna")}, zaciatok=False)
    dom.skripty["redimo_domov_kurenie_povel"]["max"] = 5    # skutočný strop by sa vyčerpal až o dva dni
    nemy(dom, SPALNA, "climate.set_temperature")
    dom.cakaj(6 * 3600)
    assert ma(dom, KUCHYNA) == 18 and len(povely(dom, KUCHYNA)) == 2, "nočný povel už neprišiel"


@pytest.mark.parametrize("kotol", [KOTOL, "climate.vzor_hala"], ids=["vypinac", "termostat"])
def test_kotol_ktory_na_povel_neodpovie_dostane_dalsi_a_clovek_sa_to_dozvie(kotol):
    dom = s_kotlom({SPALNA: termostat(je=18)}, kotol, zaciatok=False,
                   stav="off" if kotol == KOTOL else termostat(je=22, ma=15, izba="chodba", max_temp=35))
    nemy(dom, kotol, "switch.turn_on" if kotol == KOTOL else "climate.set_temperature")
    dom.cakaj(40 * 60)
    assert len([1 for _, d in dom.sluzby_volane("switch.turn_on", "climate.set_temperature") if d["entity_id"] == [kotol]]) == 3
    assert [x for x in oznamy(dom) if "Kotol trikrát neprijal povel" in x]


@pytest.mark.parametrize("porucha", ["spadne", "visi"])
@pytest.mark.parametrize("kotol", [KOTOL, "climate.vzor_hala"], ids=["vypinac", "termostat"])
def test_o_vypnuti_kotla_povie_az_ked_je_naozaj_vypnuty(kotol, porucha):
    dom = s_kotlom({SPALNA: termostat(je=18)}, kotol,
                   stav="off" if kotol == KOTOL else termostat(je=22, ma=15, izba="chodba", max_temp=35))

    def bezi():
        return zapnuty(dom) if kotol == KOTOL else ma(dom, kotol) == 30
    assert bezi()
    sluzba = "switch.turn_off" if kotol == KOTOL else "climate.set_temperature"
    povodna = dom.sluzby.get(sluzba)
    if porucha == "spadne":
        dom.spadne = frozenset({(sluzba, kotol)})
    else:
        nemy(dom, kotol, sluzba)
    dom.zmen(SPALNA, "unavailable")                         # dom prestane vidieť, koľko je v izbách
    dom.cakaj(63 * 60)
    assert (sluzba, kotol) in dom.poslane and bezi() and not [x for x in oznamy(dom) if "vypínam" in x], oznamy(dom)
    dom.spadne = frozenset()
    dom.sluzby.pop(sluzba, None)
    if povodna:
        dom.sluzby[sluzba] = povodna
    dom.cakaj(12 * 60)
    assert not bezi() and len([x for x in oznamy(dom) if "vypínam" in x]) == 1, oznamy(dom)


def test_divne_udaje_cudzich_zariadeni_nezastavia_kotol_ani_plan():
    """Všetko počíta jedna šablóna. Zariadenie s nečakaným atribútom v ktorejkoľvek izbe by inak nechalo kotol bežať."""
    divne = [{}, {"max_temp": 30}, {"max_temp": "30", "temperature_unit": "°C"},
             {"max_temp": 30, "temperature_unit": "°C", "temperature": "18", "current_temperature": "5", "hvac_modes": None},
             {"max_temp": 30, "temperature_unit": "°C", "temperature": 20, "target_temp_step": "0.5", "min_temp": None}]
    zoo = {f"climate.divne_{stav}_{i}": {"stav": stav, "oblast": "vzor_spalna" if i % 2 else "vzor_kuchyna", "atributy": a}
           for i, a in enumerate(divne) for stav in ("heat", "auto", "off", "unavailable", "unknown")}
    for druh, trieda in (("sensor", "temperature"), ("binary_sensor", "window")):
        zoo |= {f"{druh}.divne_{i}": {"stav": stav, "oblast": "vzor_spalna",
                                      "atributy": {"device_class": trieda, "unit_of_measurement": "°C"}}
                for i, stav in enumerate(("unknown", "", "abc"))}
    dom = s_kotlom({SPALNA: termostat(je=18), KUCHYNA: termostat(je=21, izba="kuchyna"), **zoo})
    assert zapnuty(dom) and ma(dom) == ma(dom, KUCHYNA) == 21
    zmeraj(dom, 22)
    dom.cakaj(12 * 60)
    assert not zapnuty(dom) and dom.povedz(PRECO).startswith("Nekúri sa, lebo v izbách je dosť teplo.")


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
    # Predstavenie asistentky, ktoré príde po piatich minútach, patrí modulu hlas.
    assert not [s for _, s, _ in dom.volania if s.startswith("climate.") or "kurenie" in s]
    assert dom.povedz(PRECO) == "Nevidím žiadny izbový termostat."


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


@pytest.mark.parametrize("teplota, studena, bezi", [(21.5, 18, True), (21.6, 18, True), (21.6, 21, False), (23, 15, True)])
def test_strop_izby_neblokuje_ochranu(teplota, studena, bezi):
    """Výhrada: prehriata kuchyňa nesmie zastaviť kotol, kým spálňa pýta teplo. Sama ho zastaví, len keď ho nepýta nikto."""
    dom = s_kotlom({SPALNA: termostat(je=studena), KUCHYNA: termostat(je=teplota, izba="kuchyna")})
    dom.cakaj(660)
    assert zapnuty(dom) is bezi
    if not bezi:
        assert "prehriata" in dom.povedz(PRECO)


def test_tolerancia_a_hlavny_teplomer():
    profil = uprav(vzor(), udaje_modulov={"kurenie": {"tolerancia": {"kuchyna": 3}}})
    e = "sensor.vzor_hala"
    dom = dom_s_kurenim({SPALNA: termostat(je=18), KUCHYNA: termostat(je=23, izba="kuchyna"), e: {"stav": "22", "zmenene": TERAZ}, KOTOL: "off"},
                        profil=profil, roly={"kurenie.kotol": KOTOL, "kurenie.hlavny_teplomer": e})
    assert not zapnuty(dom) and "strop" in dom.povedz(PRECO)
    dom.zmen(e, "21")
    dom.cakaj(660)
    assert zapnuty(dom)
    dom.zmen(e, "22")
    dom.cakaj(60)
    assert zapnuty(dom)
    dom.zmen(e, "23")
    dom.cakaj(60)
    assert not zapnuty(dom)


def test_rovnaka_teplota_neomladne_restartom():
    dom = s_kotlom({SPALNA: termostat(je=18)})
    dom.teraz += timedelta(hours=2)
    restart(dom)
    dom.cakaj(60)
    assert not zapnuty(dom) and "neozval" in dom.povedz(PRECO)
    zmeraj(dom, 17)
    dom.cakaj(660)
    assert zapnuty(dom)


def mrazivy_dom(kotol, stav, suhlas=False, vek=0):
    e = "sensor.vzor_von"
    dom = dom_s_kurenim({SPALNA: termostat(je=18), kotol: stav,
                         e: {"stav": "-7", "zmenene": TERAZ - timedelta(seconds=vek)}},
                        profil=uprav(vzor(), suhlasy={"mraz_cykly": suhlas}),
                        roly={"kurenie.kotol": kotol, "pocasie.teplota": (e,)})
    dom.zmen(SPALNA, "unavailable")
    dom.cakaj(60)
    dom.teraz += timedelta(minutes=58)
    dom.cakaj(60)
    return dom


@pytest.mark.parametrize("vek, ciel", [(0, 16), (7201, 15)])
def test_rezerva_iba_pri_cerstvom_mraze(vek, ciel):
    e = "climate.vzor_hala"
    dom = mrazivy_dom(e, termostat(je=20, ma=15, izba="chodba"), vek=vek)
    assert ma(dom, e) == ciel
    dom.zmen("sensor.vzor_von", "-4.5")
    dom.cakaj(120)
    assert ma(dom, e) == ciel
    dom.zmen("sensor.vzor_von", "-4")
    dom.cakaj(120)
    assert ma(dom, e) == 15


@pytest.mark.parametrize("suhlas", [True, False])
def test_mrazivy_cyklus_len_po_potvrdeni(suhlas):
    dom = mrazivy_dom(KOTOL, "off", suhlas)
    assert not zapnuty(dom)
    dom.teraz += timedelta(minutes=44)
    dom.cakaj(60)
    assert zapnuty(dom) is suhlas
    dom.teraz += timedelta(minutes=14)
    dom.cakaj(60)
    assert not zapnuty(dom)


def test_vypadok_kotla_v_chlade_je_naliehavy():
    dom = s_kotlom({SPALNA: termostat(je=14)}, stav="unavailable")
    a = next(a for a in dom.automatizacie if a["id"] == "redimo_domov_kurenie_kotol")
    dom.teraz += timedelta(minutes=28)
    dom.cakaj(60)
    assert dom.premenne(a["variables"], {})["praca"]["naliehave"]
    assert sum("Kotol neodpovedá" in x for x in oznamy(dom)) == 1


def test_pri_plyne_ani_v_chlade_nespina():
    dom = s_kotlom({SPALNA: termostat(je=14), "binary_sensor.vzor_plyn": {"stav": "on", "atributy": {"device_class": "gas"}}})
    assert not zapnuty(dom) and not povely(dom)


def test_kotol_zopakuje_povel_po_dvadsiatich_sekundach():
    dom = s_kotlom({SPALNA: termostat(je=18)}, zaciatok=False)
    dom.pokazene.add(KOTOL)
    dom.cakaj(90)
    assert [t for t, s, d in dom.volania if s == "switch.turn_on" and d["entity_id"] == [KOTOL]] == [60, 80]
