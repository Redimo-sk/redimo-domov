"""Dohľad dopredu vo virtuálnom čase: kedy sa batéria minie, čo často vypadáva a nezvyčajná spotreba vody a elektriny."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from testy.test_modul_dohlad import (EMA, PAMAT, STAV, TELEFONY, UZAVER, bateria, dom_s_dohladom, napisane, o, restart,
                                     vec, zatvorenia)

BATERIE = "RedimoDomovDohladBaterie"
OKNO_B = "sensor.vzor_okno_bateria"
VODOMER, PRACKA, ELEKTROMER = "sensor.vzor_vodomer", "sensor.vzor_pracka", "sensor.vzor_elektromer"
OKNO_S, BATERIA_S = "binary_sensor.vzor_okno_s", "sensor.vzor_okno_s_bateria"
PREC = dict.fromkeys(TELEFONY + [EMA], "not_home")
# Osoba vlastníčky s účtom; jej prítomnosť v profile je prvý telefón.
DOSPELY = {"person.vzor_jana": {"stav": "not_home", "atributy": {"user_id": "ucet-jana", "device_trackers": [TELEFONY[0]]}}}


def pamat(dom, cast):
    return (dom.stavy[PAMAT]["atributy"] if isinstance(dom.stavy.get(PAMAT), dict) else {}).get(cast) or {}


def den(dom):
    return int(dom.teraz.timestamp() // 86400)


# --- batérie dopredu ---------------------------------------------------------------------------

def test_bateria_ktora_sa_minie_do_styroch_tyzdnov_raz_v_udrzbe_aj_s_typom():
    dom = dom_s_dohladom({OKNO_B: bateria("50", battery_type="CR2032")}, o(16, 59))
    for i, hodnota in enumerate(range(50, 34, -2)):                       # dve percentá za deň, osem dní
        dom.teraz = o(16, 59, 14 + i)
        dom.zmen(OKNO_B, str(hodnota))
        dom.cakaj(120)
    assert napisane(dom) == ["Údržba domu. Do štyroch týždňov sa minie batéria: Okno (asi o 13 dní, CR2032)."]
    dom.teraz = o(16, 59, 22)
    dom.zmen(OKNO_B, "34")
    dom.cakaj(120)
    assert len(napisane(dom)) == 1                                          # tú istú vec povie raz
    assert len(pamat(dom, "baterie")) == 1


def test_stisena_porucha_nepotlaci_odhad_inej_baterie():
    slaba = "sensor.vzor_b1"
    dom = dom_s_dohladom({OKNO_B: bateria("30"), slaba: bateria("12", "Pivnica")}, o(16, 59))
    d = den(dom)
    dom.stavy[PAMAT]["atributy"].update(tiche=["bateria " + slaba], baterie={OKNO_B: [d - 10, 50, d, 30, 0]})
    dom.cakaj(120)
    assert {n[0] for n in pamat(dom, "udrzba")} == {"bateria " + slaba, "dopredu " + OKNO_B}
    assert pamat(dom, "tiche") == ["bateria " + slaba]
    assert napisane(dom) == ["Údržba domu. Do štyroch týždňov sa minie batéria: Okno (asi o 10 dní)."]


def test_nova_bateria_zacne_odznova_a_nad_60_percent_sa_nezapisuje():
    dom = dom_s_dohladom({OKNO_B: bateria("40"), "sensor.vzor_plna": bateria("90", "Plná batéria")}, o(16, 59))
    dom.cakaj(120)
    assert list(pamat(dom, "baterie")) == [OKNO_B] and pamat(dom, "baterie")[OKNO_B][1] == 40
    dom.teraz = o(16, 59, 15)
    dom.zmen(OKNO_B, "100")
    dom.cakaj(120)
    assert pamat(dom, "baterie") == {}


def test_na_otazku_povie_co_sa_minie_aj_co_odhadnut_nevie():
    dom = dom_s_dohladom({"sensor.vzor_b_okno": bateria("30", battery_type="CR2032"),
                          "sensor.vzor_b_dvere": bateria("45", "Dvere batéria"),
                          "sensor.vzor_b_pivnica": bateria("40", "Pivnica batéria"),
                          "sensor.vzor_b_garaz": bateria("49", "Garáž batéria"),
                          "sensor.vzor_b_zvoncek": bateria("5", "Zvonček batéria")}, o(12))
    d = den(dom)
    dom.stavy[PAMAT] = {"stav": "x", "zmenene": dom.teraz, "atributy": {"baterie": {
        "sensor.vzor_b_okno": [d - 10, 50, d, 30, 0],                     # dve percentá za deň
        "sensor.vzor_b_dvere": [d - 20, 50, d - 1, 45, 3],                # trikrát vyskočila
        "sensor.vzor_b_pivnica": [d - 90, 50, d - 80, 40, 0],             # vyše dvoch mesiacov bez zmeny
        "sensor.vzor_b_garaz": [d - 2, 50, d - 1, 49, 0]}}}               # zapisuje sa len dva dni
    assert dom.povedz(BATERIE) == (
        "Už teraz je slabá batéria: Zvonček. Do štyroch týždňov sa minie batéria: Okno asi o desať dní (CR2032). "
        "Neviem odhadnúť, lebo údaj skáče: Dvere. Neviem odhadnúť, lebo údaj stojí už mesiace: Pivnica. "
        "Pri niektorých ešte nemám dosť záznamov.")


def test_na_otazku_bez_zaznamov_netvrdi_nic_navyse():
    assert dom_s_dohladom({OKNO_B: bateria("80")}, o(12)).povedz(BATERIE) == (
        "Podľa mojich záznamov sa do štyroch týždňov žiadna batéria nemá minúť. Pri niektorých ešte nemám dosť záznamov.")
    assert dom_s_dohladom(teraz=o(12)).povedz(BATERIE) == "Nevidím žiadne zariadenie, ktoré by hlásilo batériu."


@pytest.mark.parametrize("zaznam, veta", [
    ((-20, 50, -1, 45, 3), "Neviem odhadnúť, kedy sa minie batéria, lebo údaj skáče: Dvere."),
    ((-90, 50, -80, 45, 0), "Neviem odhadnúť, kedy sa minie batéria, lebo údaj stojí už mesiace: Dvere.")],
    ids=["skace", "stoji"])
def test_udrzba_raz_prizna_ze_bateriu_odhadnut_nevie(zaznam, veta):
    e = "sensor.vzor_b_dvere"
    dom = dom_s_dohladom({e: bateria("45", "Dvere batéria")}, o(16, 59))
    d = den(dom)
    prvy, hodnota, zmena, teraz, skoky = zaznam
    dom.stavy[PAMAT] = {"stav": "x", "zmenene": dom.teraz,
                        "atributy": {"baterie": {e: [d + prvy, hodnota, d + zmena, teraz, skoky]}}}
    dom.cakaj(120)
    assert napisane(dom) == ["Údržba domu. " + veta]
    dom.teraz = o(16, 59, 15)
    dom.stavy[e]["zmenene"] = dom.teraz
    dom.cakaj(120)
    assert len(napisane(dom)) == 1                                          # priznať to stačí raz


def test_historia_baterii_nevyhodi_rozbehnutu_podla_aktualnej_hodnoty():
    stavy = {f"sensor.vzor_b{i:02}": bateria(str(20 + i), f"Snímač {i:02}") for i in range(30)}
    stavy["sensor.vzor_rychla"] = bateria("58", "Rýchla batéria")       # najvyššia hodnota, ale môže klesať najrýchlejšie
    dom = dom_s_dohladom(stavy, o(12))
    dom.cakaj(900)
    assert len(pamat(dom, "baterie")) == 31 and "sensor.vzor_rychla" in pamat(dom, "baterie")


def test_nova_bateria_dostane_historiu_aj_pri_padesiatich_starsich():
    stavy = {f"sensor.vzor_b{i:02}": bateria("40", f"Snímač {i:02}") for i in range(51)}
    dom = dom_s_dohladom(stavy, o(12))
    d = den(dom)
    dom.stavy[PAMAT] = {"stav": "x", "zmenene": dom.teraz, "atributy": {"baterie": {
        f"sensor.vzor_b{i:02}": [d - 30, 50, d - 1, 40, 0] for i in range(50)}}}
    dom.cakaj(900)
    assert len(pamat(dom, "baterie")) == 51 and pamat(dom, "baterie")["sensor.vzor_b50"] == [d, 40, d, 40, 0]


def test_bateria_zariadenia_v_dom_nehlasit_sa_nehlasi():
    stavy = okno_v_spalni()
    stavy[BATERIA_S]["stav"] = "5"
    dom = dom_s_dohladom(stavy, o(16, 59), roly={"dom.nehlasit": (OKNO_S,)})   # vynechané je okno, nie jeho batéria
    dom.cakaj(120)
    assert napisane(dom) == [] and "Slabú batériu" not in dom.povedz(STAV)
    assert pamat(dom, "baterie") == {}


# --- zariadenia, ktoré vypadávajú -------------------------------------------------------------

def okno_v_spalni(zariadenie="z1", koncovka=""):
    return {OKNO_S + koncovka: vec("off", "window", meno="Okno spálňa", zariadenie=zariadenie),
            BATERIA_S + koncovka: bateria("20", "Okno spálňa batéria", zariadenie=zariadenie)}


def vypadni(dom, stavy, kolkokrat=3):
    """Zariadenia celé zmiznú na päť minút a päť minút sú späť."""
    for _ in range(kolkokrat):
        for e in stavy:
            dom.zmen(e, "unavailable")
        dom.cakaj(300)
        for e, s in stavy.items():
            dom.zmen(e, s["stav"])
        dom.cakaj(300)


def o_tyzden(dom, stavy):
    """O týždeň neskôr pred správou o údržbe. Zariadenia sa medzitým ozývali, inak by išli medzi tie, čo mlčia."""
    dom.teraz = o(16, 59, 21)
    for e in stavy:
        dom.stavy[e]["zmenene"] = dom.teraz
    dom.cakaj(120)


def test_raz_za_tyzden_povie_co_vypadavalo_a_poradi():
    stavy = okno_v_spalni()
    dom = dom_s_dohladom(stavy, o(15, 58))
    dom.cakaj(120)
    vypadni(dom, stavy)
    assert pamat(dom, "vypadky") == {"z1": [0, 3, 900]}
    o_tyzden(dom, stavy)
    assert napisane(dom) == ["Údržba domu. Tento týždeň často vypadávalo: Okno spálňa (3-krát, spolu 15 min, vymeňte batériu)."]
    assert pamat(dom, "vypadky") == {}                                       # nový týždeň sa ráta odznova


@pytest.mark.parametrize("ako", ["hromadne", "nehlasit", "dvakrat"])
def test_hromadny_vypadok_vynechane_a_zriedkave_nehlasi(ako):
    stavy = okno_v_spalni()
    if ako == "hromadne":                                                    # reštart routera: tri zariadenia naraz
        for i in (2, 3):
            stavy.update(okno_v_spalni(f"z{i}", f"_{i}"))
    dom = dom_s_dohladom(stavy, o(15, 58), roly={"dom.nehlasit": (OKNO_S,)} if ako == "nehlasit" else None)
    dom.cakaj(120)
    vypadni(dom, stavy, 2 if ako == "dvakrat" else 3)
    assert pamat(dom, "vypadky") == ({"z1": [0, 2, 600]} if ako == "dvakrat" else {})
    o_tyzden(dom, stavy)
    assert napisane(dom) == [] and pamat(dom, "vypadky") == {}


@pytest.mark.parametrize("stavy, zapise", [
    ({"switch.vzor_zasuvka": vec("on", meno="Zásuvka", zariadenie="z5")}, True),                  # zo siete, bez signálu
    ({"media_player.vzor_prehravac": vec("idle", meno="Prehrávač", zariadenie="z5"),
      "sensor.vzor_prehravac_rssi": vec("-60", "signal_strength", zariadenie="z5")}, True),
    ({"media_player.vzor_radio": vec("idle", zariadenie="z5"),
      "sensor.vzor_radio_bateria": bateria("40", zariadenie="z5")}, False),
    ({"media_player.vzor_tv": vec("off", "tv", meno="Televízor", zariadenie="z5")}, False)],    # po vypnutí mizne bežne
    ids=["zasuvka", "prehravac_so_signalom", "prehravac_len_s_bateriou", "televizor"])
def test_vypadky_rataju_kazde_zariadenie_okrem_odovodnenych(stavy, zapise):
    dom = dom_s_dohladom(stavy, o(15, 58))
    dom.cakaj(120)
    vypadni(dom, stavy)
    assert pamat(dom, "vypadky") == ({"z5": [0, 3, 900]} if zapise else {})


def test_hromadny_vypadok_aj_po_rychlom_navrate_prveho_zariadenia():
    stavy = {f"switch.vzor_{i}": vec("on", zariadenie=f"z{i}") for i in range(3)}
    dom = dom_s_dohladom(stavy, o(12))
    a, b, c = stavy
    vypadni(dom, {a: stavy[a]}, 1)
    dom.zmen(a, "unavailable")
    dom.cakaj(5)
    dom.zmen(a, "on")
    dom.zmen(b, "unavailable")
    dom.cakaj(10)
    dom.zmen(c, "unavailable")
    dom.cakaj(130)
    assert pamat(dom, "vypadky") == {"z0": [0, 1, 300]}
    for e in (b, c):
        dom.zmen(e, "on")
    assert pamat(dom, "vypadky") == {"z0": [0, 1, 300]}


def test_vypadok_styridsiateho_prveho_zariadenia():
    stavy = okno_v_spalni("z40")
    dom = dom_s_dohladom(stavy, o(12))
    skor = {f"z{i}": [0, 1, 10] for i in range(40)}
    dom.stavy[PAMAT]["atributy"] = {"vypadky": skor}
    vypadni(dom, stavy, 1)
    assert pamat(dom, "vypadky") == {**skor, "z40": [0, 1, 300]}


def test_vypadok_medzi_dvoma_kontrolami_sa_zapise():
    stavy = okno_v_spalni()
    dom = dom_s_dohladom(stavy, o(15, 58))
    dom.cakaj(130)                                                           # desať sekúnd po minútovej kontrole
    for e in stavy:
        dom.zmen(e, "unavailable")
    dom.cakaj(20)
    for e, s in stavy.items():
        dom.zmen(e, s["stav"])
    assert pamat(dom, "vypadky") == {"z1": [0, 1, 20]}


def test_po_starte_home_assistanta_sa_vypadok_nerata():
    stavy = okno_v_spalni()
    dom = dom_s_dohladom(stavy, o(15, 58))
    dom.cakaj(120)
    restart(dom)
    vypadni(dom, stavy, 1)                                                   # do desiatich minút po štarte
    assert pamat(dom, "vypadky") == {}
    vypadni(dom, stavy, 1)
    assert pamat(dom, "vypadky")["z1"][1] == 1


# --- voda tečie a nikto nie je doma -----------------------------------------------------------

VETA_VODA = ("Voda tečie už vyše dvadsať minút a nikto nie je doma. Ak sa nepolieva ani nepracuje spotrebič, môže to byť "
             "prasknutá hadica. ")


def dom_s_vodomerom(stavy=None, ventily=True, roly=None, dalsie=()):
    return dom_s_dohladom({**PREC, VODOMER: vec("100.00", "water", izba=None, unit_of_measurement="m³"), UZAVER: "open",
                           **(stavy or {})}, o(12), ventily=ventily, dalsie=dalsie,
                          roly={"voda.uzaver": UZAVER, "oznamenia.telefony": ("notify.vzor_jana",), **(roly or {})})


def tecie(dom, minut, krok=0.01):
    v = float(dom.states(VODOMER))
    for _ in range(minut):
        v += krok
        dom.zmen(VODOMER, f"{v:.2f}")
        dom.cakaj(60)


def stlac(dom, akcia, ucet=None):
    """Tlačidlo pod správou v telefóne; s účtom človeka, ktorý ho stlačil."""
    udalost = SimpleNamespace(event_type="mobile_app_notification_action", data={"action": akcia},
                              **({"context": SimpleNamespace(user_id=ucet)} if ucet else {}))
    dom._udalost_spustaca("event", lambda t: t["event_type"] == udalost.event_type, {"event": udalost})
    dom.cakaj(60)


def test_voda_tecie_v_prazdnom_dome_napise_raz_a_zatvori_az_po_tlacidle():
    dom = dom_s_vodomerom(DOSPELY)
    tecie(dom, 21)
    assert napisane(dom) == []                                              # dvadsať minút ešte nie
    tecie(dom, 15)
    (sprava,) = napisane(dom)
    assert sprava == VETA_VODA + "Mám zatvoriť hlavný uzáver vody? Potvrďte to tlačidlom pod správou."
    (tlacidlo,) = dom.spravy[-1][2]["tlacidla"]
    assert tlacidlo["title"] == "Zatvoriť vodu" and zatvorenia(dom) == [] and dom.states(UZAVER) == "open"
    stlac(dom, tlacidlo["action"], "ucet-jana")
    assert zatvorenia(dom) and dom.states(UZAVER) == "closed"
    assert napisane(dom)[-1] == "Hlavný uzáver vody je zatvorený."


@pytest.mark.parametrize("kto, veta", [
    ("dieta", "Vodu zatvoriť nemôžete, požiadajte dospelého."),
    ("stare", "Táto ponuka už neplatí, uzáver vody som nechala tak.")])
def test_tlacidlo_dietata_a_stare_tlacidlo_vodu_nezatvoria(kto, veta):
    dom = dom_s_vodomerom({**DOSPELY, EMA: {"stav": "not_home", "atributy": {"user_id": "ucet-ema"}}})
    tecie(dom, 25)
    akcia = dom.spravy[-1][2]["tlacidla"][0]["action"]
    stlac(dom, "REDIMO_DOMOV_DOHLAD_ZATVOR_123" if kto == "stare" else akcia, "ucet-ema" if kto == "dieta" else "ucet-jana")
    assert zatvorenia(dom) == [] and dom.states(UZAVER) == "open" and napisane(dom)[-1] == veta


@pytest.mark.parametrize("ucet", [None, "ucet-cudzi"], ids=["bez_uctu", "cudzi_ucet"])
def test_tlacidlo_bez_overeneho_dospeleho_vodu_nezatvori(ucet):
    dom = dom_s_vodomerom(DOSPELY)
    tecie(dom, 25)
    stlac(dom, dom.spravy[-1][2]["tlacidla"][0]["action"], ucet)
    assert zatvorenia(dom) == [] and dom.states(UZAVER) == "open"
    assert napisane(dom)[-1] == "Vodu zatvoriť nemôžete, požiadajte dospelého."


@pytest.mark.parametrize("ako", ["dotieklo", "znova"])
def test_tlacidlo_plati_raz_a_len_kym_voda_tecie(ako):
    dom = dom_s_vodomerom(DOSPELY)
    tecie(dom, 25)
    akcia = dom.spravy[-1][2]["tlacidla"][0]["action"]
    if ako == "dotieklo":
        dom.cakaj(15 * 60)                                                  # voda už netečie
    else:
        stlac(dom, akcia, "ucet-jana")
        dom.zmen(UZAVER, "open")                                            # niekto uzáver otvoril a voda tečie ďalej
        tecie(dom, 2)
    stlac(dom, akcia, "ucet-jana")
    assert len(zatvorenia(dom)) == (0 if ako == "dotieklo" else 1)
    assert napisane(dom)[1:] == ([] if ako == "dotieklo" else ["Hlavný uzáver vody je zatvorený."]) + [
        "Táto ponuka už neplatí, uzáver vody som nechala tak."]


def test_tlacidlo_plati_kym_sa_uzaver_naozaj_nezatvori():
    dom = dom_s_vodomerom(DOSPELY)
    tecie(dom, 25)
    akcia = dom.spravy[-1][2]["tlacidla"][0]["action"]
    dom.spadne = frozenset({("valve.close_valve", UZAVER)})                 # uzáver neposlúchne
    stlac(dom, akcia, "ucet-jana")
    assert dom.states(UZAVER) == "open" and napisane(dom)[-1] == "Hlavný uzáver vody sa nezatvoril, zatvorte ho ručne."
    dom.spadne = frozenset()
    stlac(dom, akcia, "ucet-jana")
    assert dom.states(UZAVER) == "closed" and napisane(dom)[-1] == "Hlavný uzáver vody je zatvorený."


def test_bez_povolenia_uzaver_neponukne():
    dom = dom_s_vodomerom(ventily=False)
    tecie(dom, 25)
    assert napisane(dom) == [VETA_VODA + "Ak je to únik, zatvorte hlavný uzáver vody."]
    assert dom.spravy[-1][2]["tlacidla"] == []


@pytest.mark.parametrize("preco", ["doma", "pracka", "nehlasit"])
def test_voda_mlci_ked_je_niekto_doma_perie_sa_alebo_sa_nema_hlasit(preco):
    stavy = {EMA: "home"} if preco == "doma" else {PRACKA: vec("500", izba=None, unit_of_measurement="W")}
    roly = {"spotrebice.pracka": PRACKA} if preco == "pracka" else {"dom.nehlasit": (VODOMER,)} if preco == "nehlasit" else {}
    dom = dom_s_vodomerom(stavy, roly=roly, dalsie=("spotrebice",) if preco == "pracka" else ())
    tecie(dom, 30)
    assert napisane(dom) == []


def test_po_restarte_tecenie_nezopakuje():
    dom = dom_s_vodomerom()
    tecie(dom, 25)
    restart(dom)
    tecie(dom, 20)
    assert len(napisane(dom)) == 1


# --- elektrina v noci -------------------------------------------------------------------------

def noc(dom, d, kwh):
    stav = float(dom.states(ELEKTROMER))
    dom.teraz = o(0, 0, d)
    dom.cakaj(120)
    dom.teraz = o(5, 0, d)
    dom.zmen(ELEKTROMER, f"{stav + kwh:.2f}")
    dom.cakaj(120)


def test_nocna_spotreba_sa_dva_tyzdne_uci_a_potom_raz_rano_povie():
    dom = dom_s_dohladom({ELEKTROMER: vec("1000.00", "energy", izba=None, unit_of_measurement="kWh")}, o(23, 50, 1),
                         roly={"spotreba.elektromer": ELEKTROMER})
    for d in range(2, 16):
        noc(dom, d, 5.0 if d == 4 else 1.0)                                  # vysokú noc počas učenia nepovie
    assert napisane(dom) == []
    noc(dom, 16, 3.0)
    assert napisane(dom) == []                                              # do šiestej je noc
    dom.cakaj(3 * 3600)
    assert napisane(dom) == ["V noci od polnoci do piatej sa minulo 3,0 kWh elektriny, bežná noc má okolo 1,0 kWh. "
                             "Možno niečo ostalo zapnuté."]
    dom.cakaj(3 * 3600)
    assert len(napisane(dom)) == 1


def test_elektromer_v_dom_nehlasit_rano_nepise():
    dom = dom_s_dohladom({ELEKTROMER: vec("1000.00", "energy", izba=None, unit_of_measurement="kWh")}, o(9),
                         roly={"spotreba.elektromer": ELEKTROMER, "dom.nehlasit": (ELEKTROMER,)})
    dom.stavy[PAMAT] = {"stav": "x", "zmenene": dom.teraz, "atributy": {"elektrina": {
        "den": dom.teraz.strftime("%Y-%m-%d"), "od": 999.0, "noc": 3.0, "noci": [1.0] * 14, "sprava": "Noc bola vysoká."}}}
    dom.cakaj(120)
    assert napisane(dom) == []


def test_rano_neposle_spravu_za_inu_noc():
    """Správa z noci, keď bol elektromer v dom.nehlasit, ostala čakať. Po jeho vybratí z výnimky sa už neposiela."""
    dom = dom_s_dohladom({ELEKTROMER: vec("1000.00", "energy", izba=None, unit_of_measurement="kWh")}, o(9),
                         roly={"spotreba.elektromer": ELEKTROMER})
    dom.stavy[PAMAT] = {"stav": "x", "zmenene": dom.teraz, "atributy": {"elektrina": {
        "den": (dom.teraz - timedelta(days=2)).strftime("%Y-%m-%d"), "od": 999.0, "noc": 3.0, "noci": [1.0] * 14,
        "sprava": "Noc bola vysoká."}}}
    dom.cakaj(120)
    assert napisane(dom) == [] and pamat(dom, "elektrina")["sprava"] == ""
