"""Poplach a dovolenka s miestnymi hodinami virtuálneho domu."""
from datetime import timedelta

import pytest

from rd import suhlasy
from testy import pomoc_moduly as p, test_modul_dohlad as doh, test_modul_svetla_povely as sp

ALARM = "alarm_control_panel.vzor_alarm"
SVIET = "input_boolean.redimo_domov_dohlad_svetla"
DOVOLENKA = "input_boolean.redimo_domov_dovolenka"
VECER = "input_boolean.redimo_domov_odchod_svetla"
PREC = "input_boolean.redimo_domov_odchod_prec"


def poplach(druh, pred="off", plyn="off", zapnute="on", porucha=False):
    def zapni(d, e, data):
        if "brightness" in data:
            d._zmen(e, "on", data)
        else:
            sp.zapni(d, e, data)

    d = doh.dom_s_dohladom({doh.DYM: doh.vec(pred, druh), doh.PLYN: doh.vec(plyn, "gas"),
                            sp.STROP: sp.svetlo("on", brightness=51), sp.LAMPA: sp.svetlo(), SVIET: zapnute,
                            ALARM: "disarmed"}, roly={"svetla.poplach": (sp.STROP, sp.LAMPA), "dohlad.alarm": ALARM},
                           sluzby={"light.turn_on": zapni})
    if porucha:
        d.spadne = {("light.turn_on", sp.STROP)}
    stary = d.states[doh.DYM]
    d._zmen(doh.DYM, "on")
    d._udalost("state_changed", {"entity_id": doh.DYM, "old_state": stary, "new_state": d.states[doh.DYM]})
    d.cakaj()
    return d


@pytest.mark.parametrize("druh", ["moisture", "smoke", "carbon_monoxide"])
def test_poplach_vrati_len_nezmenene_svetla_a_pocka_na_ustrednu(druh):
    d = poplach(druh)
    assert sp.jas(d) == sp.jas(d, sp.LAMPA) == 100
    d.zmen(ALARM, "unavailable")
    d.zmen(doh.DYM, "off")
    d.cakaj(125)
    assert sp.jas(d) == 100
    d.zmen(sp.LAMPA, "on", brightness=80)
    d.zmen(ALARM, "disarmed")
    assert sp.jas(d) == 20 and d.states[sp.LAMPA].attributes["brightness"] == 80


def test_chyba_jedneho_svetla_nezastavi_druhe():
    d = poplach("smoke", porucha=True)
    assert sp.jas(d) == 20 and sp.jas(d, sp.LAMPA) == 100
    d.zmen(doh.DYM, "off")
    d.cakaj(125)
    assert d.states(sp.LAMPA) == "off"


@pytest.mark.parametrize("druh, volby", [("gas", {}), ("moisture", {"plyn": "on"}), ("smoke", {"pred": "unavailable"}),
                                         ("carbon_monoxide", {"zapnute": "off"})])
def test_plyn_obnova_a_vypnuty_prepinac_nespinaju(druh, volby):
    d = poplach(druh, **volby)
    d.cakaj(61)
    assert not d.sluzby_volane("light.turn_on", "light.turn_off")


def test_plyn_zadrzi_aj_navrat_a_po_dvoch_hodinach_sa_uz_nevracia():
    d = poplach("smoke")
    d.zmen(doh.PLYN, "on")
    d.zmen(doh.DYM, "off")
    d.cakaj(125)
    assert sp.jas(d) == 100
    d.teraz += timedelta(seconds=7100)
    d.cakaj()
    d.zmen(doh.PLYN, "off")
    d.cakaj(125)
    assert sp.jas(d) == 100


@pytest.mark.parametrize("druh", ["smoke", "moisture", "carbon_monoxide", "gas"])
def test_povel_cloveka_pocas_poplachu_zastavi_len_plyn(druh):
    """Výhrada: kým hlásil dym alebo voda, nedalo sa hlasom zapnúť, nastaviť ani zhasnúť žiadne svetlo v dome."""
    d = sp.dom({"binary_sensor.vzor_snimac": {"stav": "on", "atributy": {"device_class": druh}}})
    plyn = druh == "gas"
    veta = d.povedz(sp.JAS, povel="jas", rozsviet="ano", izba="spalna", hodnota=50)
    assert veta == ("Počas poplachu svetlá nemením." if plyn else "Svetlo v spálni svieti na päťdesiat percent.")
    assert sp.jas(d) == (None if plyn else 50)
    d.zmen(sp.STROP, "on", brightness=128)
    veta = d.povedz("RedimoDomovSvetlaZhasniVsetky")
    assert veta == ("Nepodarilo sa mi zhasnúť jedno svetlo." if plyn else "Zhasla som všetky svetlá.")
    assert d.states(sp.STROP) == ("on" if plyn else "off")
    if plyn:
        assert not d.sluzby_volane("light.turn_on", "light.turn_off", "homeassistant.turn_on", "homeassistant.turn_off")
    # automatika sa ani pri dyme nerozbehne: pomalé zhasínanie ostáva zastavené
    assert d.povedz(sp.POMALY, izba="spalna", minuty=2) == "Počas poplachu svetlá nemením."


def prazdny(suhlas=True, den=0):
    profil = p.uprav(p.bohata(), roly={"svetla.dovolenka": (sp.STROP,)}, suhlasy={"svetla_dovolenka": suhlas})
    stavy = {o.pritomnost: "not_home" for o in profil.osoby}
    stavy.update({PREC: "on", DOVOLENKA: "on", sp.STROP: "off", "input_datetime.redimo_domov_odchod_svetla_od": "18:01:00",
                  "input_datetime.redimo_domov_odchod_svetla_do": "18:30:00"})
    return p.Dom(profil, stavy, p.TERAZ + timedelta(days=den), moduly=("hlas", "odchod"))


def test_dovolenka_bez_suhlasu_bez_zapnutia_a_pri_beznom_odchode():
    assert "svetla_dovolenka" in suhlasy.otazky()
    assert VECER not in prazdny(False).stavy
    d = prazdny()
    assert d.states(VECER) == "off"
    d.zmen(DOVOLENKA, "off")
    d.zmen(VECER, "on")
    d.cakaj(1800)
    assert not d.sluzby_volane("light.turn_on")


def test_casy_sa_menia_a_neuspesny_povel_ma_len_pat_pokusov():
    casy = []
    for den in (0, 1):
        d = prazdny(den=den)
        d.zmen(VECER, "on")
        d.pokazene.add(sp.STROP)
        d.cakaj(1800)
        zapnutia = [t for t, sluzba, _ in d.volania if sluzba == "light.turn_on"]
        assert len(zapnutia) == 5 and zapnutia[-1] - zapnutia[0] == 240
        casy.append(zapnutia[0])
    assert casy[0] != casy[1]


@pytest.mark.parametrize("zasah", ["navrat", "plyn", "nic"])
def test_dovolenkove_svetlo_po_navrate_ani_pri_plyne_nezhasne(zasah):
    d = prazdny()
    d.zmen(VECER, "on")
    d.cakaj(720)
    assert d.states(sp.STROP) == "on"
    if zasah == "navrat":
        d.zmen(d.profil.osoby[0].pritomnost, "home")
    elif zasah == "plyn":
        d.zmen(doh.PLYN, "on", device_class="gas")
    d.cakaj(1200)
    assert d.states(sp.STROP) == ("off" if zasah == "nic" else "on")
