"""Modul odchod: prázdny dom, povely, návrat, omyl telefónu a zabudnutá dovolenka vo virtuálnom čase."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p

MODULY = ("hlas", "odchod")
PREC = "input_boolean.redimo_domov_odchod_prec"
PES = "input_boolean.redimo_domov_odchod_niekto_doma"
DOVOLENKA = "input_boolean.redimo_domov_dovolenka"
PAMAT = "sensor.redimo_domov_odchod"
SVETLO, AKVARIUM, CHODBA = "light.vzor_kuchyna", "light.vzor_akvarium", "light.vzor_chodba"
POHYB = "binary_sensor.vzor_pohyb_kuchyna"
HUDBA, TV = "media_player.vzor_hudba", "media_player.vzor_tv"
OKNO, DVERE, IZBOVE = "binary_sensor.vzor_okno", "binary_sensor.vzor_vchod", "binary_sensor.vzor_izbove"
VODA, ZAMOK, ALARM = "binary_sensor.vzor_voda", "lock.vzor_zamok", "alarm_control_panel.vzor_alarm"
OHLASENIE = ("Vyzerá to, že doma nikto nie je. O dve minúty zhasnem a zastavím hudbu. Ak ste doma, ozvite sa mi alebo sa "
             "pohnite.")
TELEFONY = ("device_tracker.vzor_telefon_jana", "device_tracker.vzor_telefon_peter")


def profil(oslovovanie="vykanie", pritomnost=True, host=None):
    """Vzorová domácnosť s rolami modulu; dieťa telefón nemá."""
    d = p.vzor()
    osoby = d.osoby if pritomnost else tuple(p.uprav(o, pritomnost=None) for o in d.osoby)
    if host:
        osoby += (p.uprav(d.osoby[0], id="hosto", rola="host", pritomnost=host),)
    roly = {**d.roly, "svetla.prichod": (CHODBA,), "svetla.nezhasinat": (AKVARIUM,), "dvere.vchod": (DVERE,),
            "oznamenia.telefony": ("notify.vzor_telefon",)}
    return p.uprav(d, roly=roly, osoby=osoby, asistentka=p.uprav(d.asistentka, oslovovanie=oslovovanie),
                   moduly={**d.moduly, "odchod": True})


def vec(stav, trieda=None, meno=None, **dalsie):
    atributy = {k: v for k, v in (("device_class", trieda), ("friendly_name", meno)) if v}
    atributy.update(dalsie.pop("atributy", {}))
    return {"stav": stav, "atributy": atributy, **dalsie}


def stavy(doma="home", **zmeny):
    s = {t: doma for t in TELEFONY}
    s.update({
        SVETLO: vec("on", oblast="vzor_kuchyna"), AKVARIUM: vec("on", oblast="vzor_obyvacka"),
        CHODBA: vec("off"), POHYB: vec("off", "motion", oblast="vzor_kuchyna"),
        HUDBA: vec("playing", "speaker", atributy={"supported_features": 1}),
        TV: vec("off", "tv", atributy={"supported_features": 257}),
        OKNO: vec("off", "window", "Okno v kuchyni"), DVERE: vec("off", "door", "Vchodové dvere"),
        **{f"assist_satellite.vzor_{i}": "idle" for i in ("obyvacka", "kuchyna", "detska")},
        "sun.sun": vec("below_horizon", atributy={"elevation": -10}),
        "input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00"})
    s.update(zmeny)
    return s


def _pauza(dom, e, data):
    dom._zmen(e, "paused")


def _ohlas(dom, e, data):
    """Hlasová jednotka vetu povie a stíchne."""
    dom._zmen(e, "responding")
    dom.naplanuj(4, lambda: dom._zmen(e, "idle"))


def dom(s=None, d=None, teraz=p.TERAZ, moduly=MODULY, **kw):
    sluzby = {"media_player.media_pause": _pauza, "assist_satellite.announce": _ohlas, **kw.pop("sluzby", {})}
    return p.Dom(d or profil(), stavy() if s is None else s, teraz, moduly=moduly, sluzby=sluzby, **kw)


def odidu(h, kam="not_home"):
    """Telefóny boli doma, dom si to poznačil a potom odišli."""
    h.cakaj(60)
    for t in TELEFONY:
        h.zmen(t, kam)


def spravy(h):
    """Správy o odchode do telefónu."""
    return [d["message"] for _, s, d in h.volania if s.startswith("notify.") and d["message"].startswith(("Dom ", "Pri "))]


def hlasenia(h):
    return [d["message"] for _, s, d in h.volania if s == "assist_satellite.announce" and "message" in d]


# --- samočinný odchod --------------------------------------------------------------------------

def test_prazdny_dom_po_desiatich_minutach_to_ohlasi_vypne_a_nezamyka():
    h = dom(stavy(**{OKNO: vec("on", "window", "Okno v kuchyni"), ZAMOK: vec("unlocked", meno="Zadný zámok"),
                     ALARM: vec("disarmed")}))
    odidu(h)
    h.cakaj(9 * 60)
    assert h.states(PREC) == "off" and h.states(SVETLO) == "on" and not hlasenia(h)
    h.cakaj(2 * 60)
    assert set(hlasenia(h)) == {OHLASENIE} and h.states(PREC) == "off" and h.states(SVETLO) == "on"
    h.cakaj(2 * 60)
    assert h.states(PREC) == "on" and h.states(SVETLO) == "off" and h.states(HUDBA) == "paused"
    assert h.states(AKVARIUM) == "on"
    assert h.states(PAMAT) == "prec_sam"
    assert spravy(h)[0] == ("Dom je prázdny. Otvorené ostalo: Okno v kuchyni. Odomknuté ostalo: Zadný zámok. "
                            "Alarm nie je zapnutý.")
    assert not [s for _, s, _ in h.volania if s.startswith(("lock.", "alarm_control_panel."))]


@pytest.mark.parametrize("zmena", [
    {TELEFONY[0]: "home"}, {TELEFONY[0]: "unavailable"}, {TELEFONY[0]: "unknown"}, {PES: "on"},
    {TV: vec("playing", "tv")}, {TV: vec("on", "tv")}, {POHYB: vec("on", "motion", oblast="vzor_kuchyna")},
], ids=["doma", "nedostupny", "neznamy", "pes", "tv-hra", "tv-zapnuty", "pohyb"])
def test_dom_s_clovekom_sa_sam_nevypne(zmena):
    h = dom()
    odidu(h)
    for e, s in zmena.items():
        s = s if isinstance(s, dict) else {"stav": s, "atributy": {}}
        h.zmen(e, s["stav"], **s["atributy"])
    h.cakaj(30 * 60)
    assert h.states(PREC) == "off" and h.states(SVETLO) == "on"


def test_pohyb_za_poslednu_hodinu_odchod_odlozi():
    """Dieťa bez telefónu sa pol hodiny nemusí pohnúť."""
    h = dom()
    odidu(h)
    h.cakaj(8 * 60)
    h.zmen(POHYB, "on")
    h.zmen(POHYB, "off")
    h.cakaj(59 * 60)
    assert h.states(PREC) == "off" and not hlasenia(h)
    h.cakaj(5 * 60)
    assert h.states(PREC) == "on" and set(hlasenia(h)) == {OHLASENIE}


@pytest.mark.parametrize("entita, stav", [
    (POHYB, "on"), ("assist_satellite.vzor_detska", "listening"), (TV, "playing"), (TELEFONY[1], "home"), (PES, "on")],
    ids=["pohyb", "slovo", "televizor", "telefon", "prepinac"])
def test_kto_sa_po_ohlaseni_ozve_tomu_dom_nezhasne(entita, stav):
    h = dom()
    odidu(h)
    h.cakaj(11 * 60)
    assert set(hlasenia(h)) == {OHLASENIE} and h.states(PREC) == "off"
    pocet = len(hlasenia(h))
    h.zmen(entita, stav)
    h.cakaj(5)
    h.zmen(entita, {POHYB: "off", TV: "off", TELEFONY[1]: "home", PES: "off"}.get(entita, "idle"))
    h.cakaj(50 * 60)                                      # hodinu sa už nepýta ani nevypne
    assert h.states(PREC) == "off" and h.states(SVETLO) == "on" and len(hlasenia(h)) == pocet
    h.cakaj(20 * 60)                                      # potom ticho v dome platí znova, ak telefón nie je doma
    assert h.states(PREC) == ("off" if entita == TELEFONY[1] else "on")


def test_v_noci_sa_ohlasenie_len_napise():
    h = dom(teraz=datetime(2026, 1, 14, 23, 0, tzinfo=timezone.utc))
    odidu(h)
    h.cakaj(14 * 60)
    assert not hlasenia(h) and h.states(PREC) == "on"
    assert [d["message"] for _, s, d in h.volania if s.startswith("notify.")] == [OHLASENIE]


def test_ked_dom_nema_cim_hovorit_len_pocka():
    d = profil()
    h = dom(d=p.uprav(d, miestnosti=tuple(p.uprav(m, hlasenia=False) for m in d.miestnosti)))
    odidu(h)
    h.cakaj(11 * 60)
    assert h.states(PREC) == "off"
    h.cakaj(2 * 60)
    assert h.states(PREC) == "on" and not hlasenia(h) and not spravy(h)


def test_pohyb_na_dvore_mimo_miestnosti_neprekaza():
    h = dom(stavy(**{"binary_sensor.vzor_dvor": vec("on", "motion", oblast="vzor_dvor")}))
    odidu(h)
    h.cakaj(14 * 60)
    assert h.states(PREC) == "on"


def test_host_doma_a_dom_bez_telefonov_sa_sam_nevypne():
    s = stavy(**{"person.vzor_host": "home"})
    h = dom(s, profil(host="person.vzor_host"))
    odidu(h)
    h.cakaj(20 * 60)
    assert h.states(PREC) == "off"
    bez = dom(d=profil(pritomnost=False))
    assert PES not in bez.stavy
    assert [a["id"] for a in bez.automatizacie if "odchod" in a["id"]] == ["redimo_domov_odchod_minuta"]
    odidu(bez)
    bez.cakaj(30 * 60)
    assert bez.states(PREC) == "off"


def test_po_starte_v_prazdnom_dome_sa_neopakuje_sprava():
    h = dom(stavy("not_home", **{PREC: "on", OKNO: vec("on", "window", "Okno v kuchyni"),
                                 PAMAT: vec("prec_sam", atributy={"caka": False})}))
    h.start()
    h.cakaj(30 * 60)
    assert not spravy(h) and h.states(PREC) == "on"


def test_so_svetlami_a_dohladom_zhasne_a_napise_len_raz():
    """Svetlá by zhasli aj pri zapnutom televízore a dohľad by o okne napísal druhú správu."""
    kazdy = profil()
    kazdy = p.uprav(kazdy, osoby=tuple(p.uprav(o, pritomnost=o.pritomnost or TELEFONY[0]) for o in kazdy.osoby))
    vsetky = (*MODULY, "svetla", "dohlad")
    otvorene = {OKNO: vec("on", "window", "Okno v kuchyni")}
    h = dom(stavy(**otvorene, **{TV: vec("playing", "tv")}), kazdy, moduly=vsetky)
    odidu(h)
    h.cakaj(30 * 60)
    assert h.states(SVETLO) == "on" and h.states(PREC) == "off"
    h = dom(stavy(**otvorene), kazdy, moduly=vsetky)
    odidu(h)
    h.cakaj(30 * 60)
    assert h.states(SVETLO) == "off"
    okna = [d["message"] for _, s, d in h.volania if s == "notify.vzor_telefon" and "tvorené" in d["message"]]
    assert okna == ["Dom je prázdny. Otvorené ostalo: Okno v kuchyni."]


# --- povely ------------------------------------------------------------------------------------

def test_povel_odchadzame_hned_a_povie_co_ostalo():
    s = stavy(**{VODA: vec("on", "moisture", "Snímač pri práčke"), IZBOVE: vec("on", "door", "Dvere spálne"),
                 "sensor.vzor_prietok": vec("2.5", "volume_flow_rate", "Prietokomer"),
                 "binary_sensor.vzor_okno_2": vec("unavailable", "window", "Okno v spálni")})
    h = dom(s)
    odpoved = h.povedz("RedimoDomovOdchodOdchadzame")
    nalez = "Pozor, vodu hlási Snímač pri práčke. Tečie voda, meria to Prietokomer."
    mlci = "Neozýva sa mi Okno v spálni, preto to neviem overiť."
    # Pri úniku vody musí ostať svetlo aj prehrávač, z ktorého môže znieť poplach.
    assert h.states(SVETLO) == "on" and h.states(HUDBA) == "playing"
    assert odpoved == (f"Dobre, majte sa. Nepodarilo sa mi zhasnúť jedno svetlo. "
                       f"Prehrávanie sa mi nepodarilo zastaviť. {nalez} {mlci}")
    assert spravy(h)[0] == f"Pri odchode: Nezhaslo: {SVETLO}. {nalez} {mlci}"
    assert h.states(PREC) == "on" and h.states(PAMAT) == "prec_povel"


def test_nemy_snimac_do_telefonu_raz_za_den():
    h = dom(stavy(**{OKNO: vec("unavailable", "window", "Okno v kuchyni")}))
    h.povedz("RedimoDomovOdchodOdchadzame")
    assert "Okno v kuchyni" in h.povedz("RedimoDomovOdchodOdchadzame")          # povie to vždy
    assert len(spravy(h)) == 1                                                  # napíše raz
    h.teraz += timedelta(days=1)
    h.povedz("RedimoDomovOdchodOdchadzame")
    assert len(spravy(h)) == 2


def test_co_sa_nepodarilo_to_netvrdi():
    s = stavy(**{"light.vzor_mrtve": vec("unavailable", oblast="vzor_kuchyna")})
    h = dom(s, profil("tykanie"), sluzby={"media_player.media_pause": lambda *a: None})
    h.pokazene.add(SVETLO)
    odpoved = h.povedz("RedimoDomovOdchodOdchadzame")
    assert odpoved == ("Dobre, maj sa. Nepodarilo sa mi zhasnúť jedno svetlo. Prehrávanie sa mi nepodarilo zastaviť. "
                       "Jedno svetlo neodpovedá, o ňom neviem.")


def test_televizor_vypne_a_prehravac_bez_pauzy_zastavi():
    h = dom(stavy(**{TV: vec("paused", "tv", atributy={"supported_features": 257}),
                     HUDBA: vec("playing", atributy={"supported_features": 4096}),
                     "media_player.vzor_ticho": vec("idle", atributy={"supported_features": 257})}),
            sluzby={"media_player.media_stop": lambda h, e, d: h._zmen(e, "idle")})
    h.povedz("RedimoDomovOdchodOdchadzame")
    assert h.sluzby_volane("media_player.turn_off", "media_player.media_stop", "media_player.media_pause") == [
        ("media_player.media_stop", {"entity_id": [HUDBA]}), ("media_player.turn_off", {"entity_id": [TV]})]


def test_prehravac_ktory_sa_neda_zastavit_nenecha_hrat_ostatne():
    """Skupinové volanie by Home Assistant odmietol celé. Zapnutý televízor by potom znamenal, že je niekto doma."""
    def vypni(h, e, d):
        assert h.stavy[e]["atributy"]["supported_features"] & 256, "Home Assistant by celé volanie odmietol"
        h._zmen(e, "off")
    vedla = "media_player.vzor_vedla"
    h = dom(stavy(**{TV: vec("paused", "tv", atributy={"supported_features": 257}), HUDBA: vec("off"),
                     vedla: vec("playing", atributy={"supported_features": 0})}), sluzby={"media_player.turn_off": vypni})
    odpoved = h.povedz("RedimoDomovOdchodOdchadzame")
    assert h.states(TV) == "off" and h.states(vedla) == "playing"
    assert odpoved == "Dobre, majte sa. Zhasla som svetlá. Prehrávanie sa mi nepodarilo zastaviť."


def test_pokazeny_prehravac_nezastavi_ostatne():
    druhy = "media_player.vzor_druhy"
    h = dom(stavy(**{druhy: vec("playing", atributy={"supported_features": 1})}),
            sluzby={"media_player.media_pause": lambda h, e, d: None if e == druhy else _pauza(h, e, d)})
    assert "Prehrávanie sa mi nepodarilo zastaviť." in h.povedz("RedimoDomovOdchodOdchadzame")
    assert h.states(HUDBA) == "paused" and h.states(PREC) == "on"


@pytest.mark.parametrize("vie", [1, 4097], ids=["len_pauza", "pauza_aj_stop"])
def test_pozastaveny_prehravac_je_v_poriadku(vie):
    h = dom(stavy(**{HUDBA: vec("playing", atributy={"supported_features": vie})}))
    assert h.povedz("RedimoDomovOdchodOdchadzame") == "Dobre, majte sa. Zhasla som svetlá a zastavila prehrávanie."
    assert h.states(HUDBA) == "paused"


def test_garaz_z_profilu_hlasi_aj_ked_nema_druh():
    d = profil()
    h = dom(stavy(**{"binary_sensor.vzor_vrata": vec("on", meno="Garáž")}),
            p.uprav(d, roly={**d.roly, "dvere.garaz": ("binary_sensor.vzor_vrata",)}))
    assert h.povedz("RedimoDomovOdchodOdchadzame").endswith("Otvorené ostalo: Garáž.")


def test_po_povele_telefony_este_doma_nezrusia_odchod():
    h = dom()
    h.cakaj(60)
    h.povedz("RedimoDomovOdchodOdchadzame")
    h.zmen(POHYB, "on")
    h.cakaj(10 * 60)
    h.zmen(TELEFONY[0], "unavailable")
    h.zmen(TELEFONY[0], "home")
    assert h.states(PREC) == "on" and h.states(SVETLO) == "off"


def test_po_povele_a_skutocnom_odchode_stihne_navrat_aj_bez_udalosti():
    h = dom(stavy(**{POHYB: vec("off", "motion", oblast="vzor_kuchyna")}))
    h.povedz("RedimoDomovOdchodOdchadzame")
    for t in TELEFONY:
        h.zmen(t, "not_home")
    h.cakaj(120)
    h.stavy[TELEFONY[1]]["stav"] = "home"          # zmena počas reštartu, spúšťač stavu nepríde
    h.cakaj(120)
    assert h.states(PREC) == "off" and h.states(CHODBA) == "on"


def test_ked_po_povele_niekto_ostal_doma_dom_po_pol_hodine_prestane_setrit():
    h = dom()
    h.cakaj(60)
    h.povedz("RedimoDomovOdchodOdchadzame")
    h.zmen(TELEFONY[0], "not_home")
    h.cakaj(28 * 60)
    assert h.states(PREC) == "on"
    h.cakaj(3 * 60)
    assert h.states(PREC) == "off" and h.states(PAMAT) == "doma"
    assert h.states(SVETLO) == "off" and h.states(CHODBA) == "off"
    h.zmen(TELEFONY[1], "not_home")                       # keď potom odíde aj druhý, platí to znova
    h.cakaj(14 * 60)
    assert h.states(PREC) == "on"


def test_po_povele_a_odchode_vsetkych_setri_cely_den():
    h = dom()
    h.povedz("RedimoDomovOdchodOdchadzame")
    for t in TELEFONY:
        h.zmen(t, "not_home")
    h.cakaj(8 * 3600)
    assert h.states(PREC) == "on"


# --- návrat ------------------------------------------------------------------------------------

def po_odchode(s=None, **kw):
    h = dom(s, **kw)
    odidu(h)
    h.cakaj(14 * 60)
    assert h.states(PREC) == "on"
    h.volania.clear()
    return h


@pytest.mark.parametrize("slnko, svieti", [(-10, "on"), (30, "off")])
def test_navrat_prveho_rozsvieti_len_potme(slnko, svieti):
    h = po_odchode(stavy(**{"sun.sun": vec("x", atributy={"elevation": slnko})}))
    h.zmen(TELEFONY[0], "home")
    assert h.states(PREC) == "off" and h.states(CHODBA) == svieti and h.states(PAMAT) == "doma"
    h.zmen(CHODBA, "off")
    h.zmen(TELEFONY[1], "home")
    assert h.states(CHODBA) == "off"


def test_cez_den_privita_az_pri_pohybe_a_len_ked_je_co():
    h = po_odchode()
    h.zmen(OKNO, "on")
    h.zmen(TELEFONY[0], "home")
    h.cakaj(120)
    assert not hlasenia(h)
    h.zmen(POHYB, "on")
    h.cakaj(120)
    assert hlasenia(h) and set(hlasenia(h)) == {"Vitajte doma. Otvorené ostalo: Okno v kuchyni."}


@pytest.mark.parametrize("okno", ["off", "unavailable"])
def test_bez_noviny_nehovori(okno):
    h = po_odchode()
    h.zmen(OKNO, okno)
    h.zmen(TELEFONY[0], "home")
    h.zmen(POHYB, "on")
    h.cakaj(300)
    assert not hlasenia(h) and h.states(PREC) == "off"


@pytest.mark.parametrize("hodina", [23, 0, 5])
def test_v_noci_len_rozsvieti(hodina):
    h = po_odchode(teraz=datetime(2026, 1, 14, hodina, 0, tzinfo=timezone.utc))
    h.zmen(OKNO, "on")
    h.zmen(TELEFONY[0], "home")
    h.zmen(POHYB, "on")
    h.cakaj(300)
    assert h.states(CHODBA) == "on" and not hlasenia(h)
    assert not [s for _, s, _ in h.volania if s.startswith("notify.")]
    assert h.povedz("RedimoDomovOdchodPrisli") == "Vitajte doma."


def test_povel_prisli_sme_zrusi_odchod_a_dom_sa_znova_nevypne():
    h = po_odchode(stavy(**{OKNO: vec("on", "window", "Okno v kuchyni")}))
    assert h.povedz("RedimoDomovOdchodPrisli") == "Vitajte doma. Otvorené ostalo: Okno v kuchyni."
    assert h.states(PREC) == "off" and h.states(CHODBA) == "on"
    h.cakaj(3600)
    assert h.states(PREC) == "off"


# --- omyl telefónu -----------------------------------------------------------------------------

@pytest.mark.parametrize("entita, stav", [(POHYB, "on"), (TV, "playing")])
def test_omyl_vrati_dom_do_minuty_a_znova_ho_nevypne(entita, stav):
    h = po_odchode(sluzby={"media_player.media_play": lambda h, e, d: h._zmen(e, "playing")})
    h.zmen(entita, stav)
    h.cakaj(60)
    assert h.states(PREC) == "off" and h.states(SVETLO) == "on" and h.states(HUDBA) == "playing"
    h.zmen(entita, "off")
    h.cakaj(3600)
    assert h.states(PREC) == "off" and h.states(SVETLO) == "on"


def test_po_hodine_omyl_uz_svetla_nevracia():
    h = po_odchode()
    h.cakaj(2 * 3600)
    h.zmen(POHYB, "on")
    assert h.states(PREC) == "off" and h.states(SVETLO) == "off" and h.states(HUDBA) == "paused"


@pytest.mark.parametrize("neskor, chodba", [(120, "on"), (1200, "off")])
def test_navrat_rozsvieti_aj_ked_pohyb_predide_telefon(neskor, chodba):
    h = po_odchode()
    h.cakaj(5 * 3600)
    h.zmen(POHYB, "on")                                   # dvere otvoril skôr, než sa telefón prihlásil
    h.cakaj(neskor)
    assert h.states(CHODBA) == "off"
    h.zmen(TELEFONY[0], "home")
    assert h.states(CHODBA) == chodba                     # po štvrťhodine to bola skôr mačka


def test_po_povele_pohyb_odchod_nerusi():
    h = dom()
    h.povedz("RedimoDomovOdchodOdchadzame")
    h.zmen(POHYB, "on")
    h.cakaj(300)
    assert h.states(PREC) == "on"


def test_prepinac_vypnuty_clovekom_ostane_vypnuty():
    h = po_odchode()
    h.zmen(PREC, "off")
    h.cakaj(3600)
    assert h.states(PREC) == "off" and h.states(PAMAT) == "doma"


# --- dovolenka ---------------------------------------------------------------------------------

def ponuky(h):
    return {(t, m) for t, s, d in h.volania if s == "assist_satellite.announce"
            for m in [d.get("message", "")] if "Dovolenka" in m}


def test_po_hodine_doma_raz_ponukne_vypnut_dovolenku():
    h = po_odchode(teraz=datetime(2026, 1, 14, 10, 0, tzinfo=timezone.utc))
    h.zmen(DOVOLENKA, "on")
    h.zmen(TELEFONY[0], "home")
    h.cakaj(59 * 60)
    assert not ponuky(h)
    h.cakaj(4 * 3600)
    assert {m for _, m in ponuky(h)} == {"Dovolenka je stále zapnutá. Ak ste už doma, povedzte: vypni dovolenku."}
    assert max(t for t, _ in ponuky(h)) - min(t for t, _ in ponuky(h)) < 120
    assert h.states(DOVOLENKA) == "on"


def test_dovolenku_zapnutu_doma_neponuka_a_v_noci_pocka_do_rana():
    h = dom(stavy(**{DOVOLENKA: "on"}))
    h.cakaj(3 * 3600)
    assert not ponuky(h)
    h = po_odchode(teraz=datetime(2026, 1, 14, 21, 0, tzinfo=timezone.utc))
    h.zmen(DOVOLENKA, "on")
    h.zmen(TELEFONY[0], "home")
    h.cakaj(8 * 3600)
    assert not ponuky(h)
    h.cakaj(2 * 3600)
    assert ponuky(h)


def test_stara_dovolenka_neplati_pre_dalsiu():
    h = dom(stavy(**{PAMAT: vec("doma", atributy={"navrat": p.TERAZ.timestamp() - 90 * 86400})}))
    h.cakaj(120)
    h.zmen(DOVOLENKA, "on")
    h.cakaj(3600)
    assert not ponuky(h)


# --- šablóny nad časom -------------------------------------------------------------------------

@pytest.mark.parametrize("teraz", [datetime(2026, 3, 29, 3, 5), datetime(2026, 10, 25, 2, 5),
                                   datetime(2026, 12, 31, 0, 3)], ids=["letny", "zimny", "polnoc"])
@pytest.mark.parametrize("minuty, prazdny", [(9, False), (11, True)])
def test_desat_minut_plati_aj_cez_zmenu_casu(teraz, minuty, prazdny):
    pasmo = ZoneInfo("Europe/Bratislava")
    teraz = teraz.replace(tzinfo=pasmo)
    zmenene = teraz.astimezone(timezone.utc) - timedelta(minutes=minuty)
    automatizacia = next(a for a in p.vypln(profil(), "odchod")[0]["automation"]
                         if a["id"] == "redimo_domov_odchod_prazdny_dom")
    s = {t: {"stav": "not_home", "zmenene": zmenene} for t in TELEFONY}
    assert p.vyhodnot(automatizacia["conditions"][3], s, teraz, profil=profil()) is prazdny


@pytest.mark.parametrize("dazd", [True, False], ids=["dazd", "voda"])
def test_dazdovy_snimac_nie_je_voda_v_dome(dazd):
    d = profil()
    d = p.uprav(d, roly={**d.roly, "pocasie.dazd": (VODA,)}) if dazd else d
    h = dom(stavy(**{VODA: vec("on", "moisture", "Snímač")}), d)
    assert ("Pozor, vodu" in h.povedz("RedimoDomovOdchodOdchadzame")) is not dazd
    assert ("Pozor, vodu" in h.povedz("RedimoDomovOdchodPrisli")) is not dazd


# --- čo sa hlási a čím sa zastavuje ------------------------------------------------------------

def test_hlasi_brany_a_pridane_veci_zamerne_otvorene_vynecha_a_dlhy_zoznam_skrati():
    s = stavy(**{"cover.vzor_garaz": vec("open", "garage", "Garáž"), "cover.vzor_roleta": vec("open", "blind", "Roleta"),
                 "valve.vzor_kohutik": vec("open", meno="Kohútik"), "valve.vzor_hlavny": vec("open", "water", "Hlavný"),
                 IZBOVE: vec("on", "door", "Dvere spálne"), DVERE: vec("on", "door", "Vchodové dvere")})
    d = profil()
    d = p.uprav(d, roly={**d.roly, "odchod.kontrola": ("valve.vzor_kohutik",), "dom.nehlasit": (DVERE,)})
    odpoved = dom(s, d).povedz("RedimoDomovOdchodOdchadzame")
    assert odpoved.endswith("prehrávanie. Otvorené ostalo: Garáž. Zapnuté alebo otvorené je ešte: Kohútik.")

    okna = {f"binary_sensor.vzor_o{i}": vec("on", "window", f"Okno {i}") for i in range(1, 6)}
    d = profil()
    d = p.uprav(d, roly={k: v for k, v in d.roly.items() if k != "dvere.vchod"})     # bez vchodu hlási všetky dvere
    odpoved = dom(stavy(**okna, **{IZBOVE: vec("on", "door", "Dvere spálne")}), d).povedz("RedimoDomovOdchodOdchadzame")
    assert odpoved.endswith("Otvorené ostalo: Dvere spálne, Okno 1, Okno 2 a ešte tri ďalšie veci.")


def test_prehravac_bez_pauzy_aj_zastavenia_vypne():
    h = dom(stavy(**{HUDBA: vec("playing", atributy={"supported_features": 256})}))
    h.povedz("RedimoDomovOdchodOdchadzame")
    assert h.states(HUDBA) == "off"


def test_bez_telefonov_funguje_na_povel():
    h = dom(d=profil(pritomnost=False))
    assert h.povedz("RedimoDomovOdchodOdchadzame").startswith("Dobre, majte sa.") and h.states(PREC) == "on"
    h.povedz("RedimoDomovOdchodPrisli")
    assert h.states(PREC) == "off"


def test_nedostupne_snimace_odchodu_neprekazaju():
    h = dom(stavy(**{POHYB: vec("unavailable", "motion", oblast="vzor_kuchyna"), TV: vec("unavailable", "tv")}))
    odidu(h)
    h.cakaj(14 * 60)
    assert h.states(PREC) == "on"


def test_televizor_z_profilu_bez_druhu_je_dokaz():
    d = profil()
    h = dom(stavy(**{TV: vec("playing")}), p.uprav(d, roly={**d.roly, "tv.televizory": (TV,)}))
    odidu(h)
    h.cakaj(30 * 60)
    assert h.states(PREC) == "off"


@pytest.mark.parametrize("entita, stav, veta", [
    (VODA, vec("on", "moisture", "Snímač pri práčke"), "Pozor, vodu hlási Snímač pri práčke."),
    ("sensor.vzor_prietok", vec("3", "volume_flow_rate", "Prietokomer"), "Tečie voda, meria to Prietokomer."),
], ids=["mokro", "prietok"])
def test_bez_snimaca_pohybu_privita_po_minute(entita, stav, veta):
    s = stavy(**{entita: stav})
    del s[POHYB]
    h = po_odchode(s)
    h.zmen(TELEFONY[0], "home")
    h.cakaj(30)
    assert not hlasenia(h)
    h.cakaj(120)
    assert set(hlasenia(h)) == {"Vitajte doma. " + veta}


@pytest.mark.parametrize("trieda", ["moisture", "smoke", "gas"])
def test_prisli_sme_pocas_poplachu_rozsvieti_len_ked_nejde_o_plyn(trieda):
    """Výhrada: pri vode alebo dyme „Prišli sme“ potme nerozsvietilo. Pri plyne dom nespína nič."""
    h = dom(stavy(**{VODA: vec("on", trieda, "Snímač")}))
    h.povedz("RedimoDomovOdchodPrisli")
    assert h.states(CHODBA) == ("off" if trieda == "gas" else "on")


def test_nerozsvietene_svetlo_pri_prichode_prizna():
    h = dom(d=profil("tykanie"))
    h.pokazene.add(CHODBA)
    assert h.povedz("RedimoDomovOdchodPrisli") == "Vitaj doma. Nepodarilo sa mi rozsvietiť jedno svetlo."


# --- chyba, ktorú continue_on_error nezachytí --------------------------------------------------

DRUHE, DRUHA = "light.vzor_kuchyna_2", "media_player.vzor_hudba_2"


def dva_z_kazdeho(**k):
    """Dve svetlá, dva prehrávače a otvorené okno. Pokazené je vždy len jedno zariadenie, druhé musí poslúchnuť."""
    s = stavy(**{OKNO: vec("on", "window", "Okno v kuchyni"), DRUHE: vec("on", oblast="vzor_kuchyna"),
                 DRUHA: vec("playing", "speaker", atributy={"supported_features": 1})})
    return dom(s, sluzby={"media_player.media_play": lambda h, e, d: h._zmen(e, "playing")}, **k)


def ostatne(h, povel, stav, *entity):
    """Majú všetky zariadenia okrem pokazeného tento stav?"""
    assert {e: h.states(e) for e in entity if e != (povel or ("", None))[1]} == {
        e: stav for e in entity if e != (povel or ("", None))[1]}


def test_samocinny_odchod_aj_omyl_dokonci_nech_skonci_chybou_hociktory_povel():
    def dej():
        h = dva_z_kazdeho()
        odidu(h)
        h.cakaj(14 * 60)
        v_aplikacii = [d for _, d in h.sluzby_volane("persistent_notification.create") if d["message"].startswith("Dom ")]
        h.po = {e: h.states(e) for e in (PREC, PAMAT, SVETLO, DRUHE, HUDBA, DRUHA)}, len(spravy(h) + v_aplikacii)
        h.zmen(POHYB, "on")
        h.cakaj(60)
        return h

    def slub(h, povel):
        po, sprav = h.po
        komu = (povel or ("", None))[1]
        assert (po[PREC], po[PAMAT]) == ("on", "prec_sam"), po
        assert {e for e in (SVETLO, DRUHE) if po[e] != "off"} | {e for e in (HUDBA, DRUHA) if po[e] != "paused"} <= {komu}, po
        assert sprav == 1 or povel == ("script.redimo_domov_napis", None), "nenapísala"
        assert (h.states(PREC), h.states(PAMAT)) == ("off", "doma")
        ostatne(h, povel, "on", SVETLO, DRUHE)
        ostatne(h, povel, "playing", HUDBA, DRUHA)
    p.kazdy_povel(dej, slub)


def test_navrat_zapne_len_svetla_ktore_dom_zhasol_nech_je_v_udalosti_cokolvek():
    """Udalosť odchodu vie poslať aj aplikácia v telefóne člena, ktorý bránu ani cudziu izbu ovládať nesmie."""
    brana = "switch.vzor_brana"
    h = dom(stavy(**{brana: "off", DRUHE: vec("off", oblast="vzor_kuchyna")}))
    odidu(h)
    h.cakaj(14 * 60)
    assert h.states(PAMAT) == "prec_sam" and h.states(SVETLO) == "off"
    h._udalost("redimo_domov_odchod", {"svetla": [brana, DRUHE, CHODBA]})
    h.zmen(POHYB, "on")
    h.cakaj(60)
    assert {e: h.states(e) for e in (SVETLO, DRUHE, CHODBA, brana)} == {SVETLO: "on", DRUHE: "off", CHODBA: "off", brana: "off"}


def test_prazdny_dom_prepnuty_rukou_nema_co_rozsvietit():
    """Skript odchodu nebežal, dom teda nič nezhasol. Neplatí ani zoznam z predošlého odchodu."""
    h = po_odchode()
    h.povedz("RedimoDomovOdchodPrisli")
    h.zmen(PREC, "on")
    h._udalost("redimo_domov_odchod", {"stav": "prec_sam", "kedy": h.teraz.timestamp(), "svetla": [SVETLO]})
    h.zmen(POHYB, "on")
    h.cakaj(60)
    assert h.states(PREC) == "off" and h.states(SVETLO) == "off"


def test_povely_odchadzame_a_prisli_dokoncia_a_povedia_pravdu_nech_skonci_chybou_hociktory_povel():
    def dej():
        h = dva_z_kazdeho(teraz=p.TERAZ.replace(hour=10))
        h.odpoved = h.povedz("RedimoDomovOdchodOdchadzame")
        h.po = h.states(PREC), h.states(PAMAT)
        h.zmen(DOVOLENKA, "on")
        h.vitaj = h.povedz("RedimoDomovOdchodPrisli")
        h.cakaj(70 * 60)                                      # po hodine sa opýta na dovolenku, raz
        return h

    def slub(h, povel):
        komu = (povel or ("", None))[1]
        assert h.po == ("on", "prec_povel") and h.odpoved.endswith("Otvorené ostalo: Okno v kuchyni."), (h.po, h.odpoved)
        assert ("zhasnúť jedno svetlo" in h.odpoved) is (komu in (SVETLO, DRUHE)), h.odpoved
        assert ("nepodarilo zastaviť" in h.odpoved) is (komu in (HUDBA, DRUHA)), h.odpoved
        assert (h.states(PREC), h.states(PAMAT)) == ("off", "doma") and h.vitaj.startswith("Vitajte doma."), h.vitaj
        assert ("rozsvietiť jedno svetlo" in h.vitaj) is (komu == CHODBA), h.vitaj
        assert len({t for t, _ in ponuky(h)}) <= 1 and not h.stavy[PAMAT]["atributy"]["navrat"], "dovolenku pripomína dookola"
    p.kazdy_povel(dej, slub)


# --- kým povely odchodu bežia ------------------------------------------------------------------

def pomale(caka, s=5):
    """Svetlo aj prehrávač poslúchnu až o pár sekúnd. Služba na to buď čaká, alebo skončí hneď a stav príde neskôr."""
    def povel(stav):
        def sprav(h, e, d):
            h.naplanuj(s, lambda: h._zmen(e, stav))
            return p.Trva(s) if caka else None
        return sprav
    return {"homeassistant.turn_off": povel("off"), "media_player.media_pause": povel("paused"),
            "media_player.turn_off": povel("off"), "media_player.media_stop": povel("idle"),
            "media_player.media_play": lambda h, e, d: h._zmen(e, "playing")}


def do_zhasinania(h):
    """Dom sa po ohlásení sám rozhodol odísť a práve poslal povely."""
    odidu(h)
    for _ in range(20 * 60):
        if h.sluzby_volane("homeassistant.turn_off"):
            return
        h.cakaj(1)
    raise AssertionError("dom sa sám nevypol")


OTVORENE = {OKNO: vec("on", "window", "Okno v kuchyni")}


@pytest.mark.parametrize("caka", [True, False], ids=["sluzba_caka", "stav_pride_neskor"])
def test_navrat_pocas_zhasinania_nenecha_dom_potme(caka):
    h = dom(stavy(**OTVORENE, **{CHODBA: "on"}), sluzby=pomale(caka))
    h._skript("script.redimo_domov_odchod_odchadzame", {})
    h.cakaj(2)
    h.povedz("RedimoDomovOdchodPrisli")
    h.cakaj(30)
    assert {e: h.states(e) for e in (CHODBA, SVETLO, HUDBA)} == {CHODBA: "on", SVETLO: "on", HUDBA: "playing"}
    assert (h.states(PREC), h.states(PAMAT)) == ("off", "doma") and not spravy(h)


@pytest.mark.parametrize("caka", [True, False], ids=["sluzba_caka", "stav_pride_neskor"])
def test_omyl_pocas_zhasinania_vrati_aj_to_co_zhaslo_neskor(caka):
    h = dom(stavy(**OTVORENE), sluzby=pomale(caka))
    do_zhasinania(h)
    h.cakaj(2)
    h.zmen(POHYB, "on")
    h.cakaj(15)
    assert {e: h.states(e) for e in (SVETLO, HUDBA)} == {SVETLO: "on", HUDBA: "playing"}
    h.cakaj(60)
    assert (h.states(PREC), h.states(PAMAT)) == ("off", "doma") and not spravy(h)


@pytest.mark.parametrize("caka", [True, False], ids=["sluzba_caka", "stav_pride_neskor"])
def test_navrat_pocas_vypinania_vrati_televizor_aj_zastavenu_hudbu(caka):
    """Povely už odišli, zariadenia poslúchnu až po návrate. Prehrávač, ktorý stíchol ešte pred ním, ostane ticho."""
    sluzby, prazdny = pomale(caka), {"supported_features": 4096}
    pomaly_stop = sluzby["media_player.media_stop"]
    sluzby["media_player.media_stop"] = lambda h, e, d: h._zmen(e, "idle") if e == DRUHA else pomaly_stop(h, e, d)
    h = dom(stavy(**{TV: vec("paused", "tv", atributy={"supported_features": 257}), HUDBA: vec("playing", atributy=prazdny),
                     DRUHA: vec("playing", atributy=prazdny)}), sluzby=sluzby)
    h._skript("script.redimo_domov_odchod_odchadzame", {})
    h.cakaj(2)
    assert h.states(DRUHA) == "idle" and h.states(HUDBA) == "playing"
    h.povedz("RedimoDomovOdchodPrisli")
    h.cakaj(30)
    assert {e: h.states(e) for e in (TV, HUDBA, DRUHA)} == {TV: "on", HUDBA: "playing", DRUHA: "idle"}


def restart(h):
    """Home Assistant naštartoval: rozbehnuté skripty zanikli, pomocníci a pamäť ostali."""
    h._behy, h._drzi = [], {}
    for e, s in h.stavy.items():
        s["zmenene"], s["stav"] = h.teraz, "off" if e.startswith("script.") else s["stav"]
    h.start()


@pytest.mark.parametrize("vrati_sa", [False, True], ids=["odisli", "vratili_sa"])
def test_svetla_ktore_restart_nedal_zhasnut_zhasnu_a_po_navrate_uz_nie(vrati_sa):
    """Povely zanikli s reštartom. Zhasne len to, čo ešte svieti od odchodu; čo si potom niekto rozsvieti, ostane."""
    brana = "switch.vzor_brana"
    h = dom(stavy(**{DRUHE: vec("on", oblast="vzor_kuchyna"), brana: "on"}), sluzby={"homeassistant.turn_off": lambda *a: None})
    h._skript("script.redimo_domov_odchod_odchadzame", {})
    h.cakaj(1)
    h.sluzby.pop("homeassistant.turn_off")
    h.zmen(DRUHE, "unavailable")                                     # po reštarte sa ozve až o chvíľu
    restart(h)
    zoznam = h.stavy[PAMAT]["atributy"]["nezhasnute"]
    assert (h.states(PREC), h.states(SVETLO), set(zoznam)) == ("on", "on", {SVETLO, DRUHE})
    h._udalost("redimo_domov_odchod", {"nezhasnute": [brana, *zoznam]})            # pamäť vie zapísať aj telefón člena
    if vrati_sa:
        h.povedz("RedimoDomovOdchodPrisli")
    h.cakaj(70)
    h.zmen(DRUHE, "on")
    h.cakaj(70)
    assert [h.states(e) for e in (SVETLO, DRUHE, brana)] == (["on"] * 3 if vrati_sa else ["off", "off", "on"])
    h.zmen(SVETLO, "on")
    h.cakaj(300)
    assert h.states(SVETLO) == "on"


def test_svetlo_ktore_nezhaslo_skusa_znova_a_co_si_rozsvietil_clovek_necha():
    h = dom(stavy(**{DRUHE: vec("on", oblast="vzor_kuchyna")}))
    h.pokazene.add(DRUHE)
    h._skript("script.redimo_domov_odchod_odchadzame", {})
    h.cakaj(3)
    h.zmen(SVETLO, "on")                                             # ešte si obúva topánky
    h.cakaj(120)
    assert (h.states(SVETLO), h.states(DRUHE)) == ("on", "on")
    h.pokazene.clear()
    h.cakaj(60)
    assert (h.states(SVETLO), h.states(DRUHE)) == ("on", "off")


@pytest.mark.parametrize("vrati_sa", [False, True], ids=["odisli", "vratili_sa"])
def test_odchod_nepretne_hlasenie_a_po_navrate_uz_nic_nezastavi(vrati_sa):
    """Práve môže znieť poplach. Prehrávač sa pozastaví, až keď hlásenie skončí, a len keď je dom stále prázdny."""
    def dlho(h, e, d):
        h._zmen(e, "responding")
        h.naplanuj(40, lambda: h._zmen(e, "idle"))
    h = dom(sluzby={"assist_satellite.announce": dlho})
    h._skript("script.redimo_domov_povedz", {"text": "Pozor, dym v kuchyni.", "naliehave": True})
    h.cakaj(5)
    h._skript("script.redimo_domov_odchod_odchadzame", {})
    h.cakaj(10)
    assert h.states(SVETLO) == "off" and h.states(HUDBA) == "playing", "hlásenie sa nesmie prerušiť"
    if vrati_sa:
        h.povedz("RedimoDomovOdchodPrisli")
    h.cakaj(60)
    assert h.states(HUDBA) == ("playing" if vrati_sa else "paused")


def test_sprava_o_odchode_ktora_neodisla_pride_o_minutu():
    h = dom(stavy(**OTVORENE))
    h.spadne = frozenset({("script.redimo_domov_napis", None)})
    h.povedz("RedimoDomovOdchodOdchadzame")
    h.cakaj(150)
    assert not spravy(h)
    h.spadne = frozenset()
    h.cakaj(300)
    assert spravy(h) == ["Pri odchode: Otvorené ostalo: Okno v kuchyni."]


# --- odchod podľa vchodu a telefónov -----------------------------------------------------------

HOSTIA = "input_boolean.redimo_domov_hostia"
HOST = "person.vzor_host"
VCHOD = "sensor.redimo_domov_odchod_vchod"


def pri_dverach(pocet=1, host=False, suhlas=True, dvere=True, hodina=23, **zmeny):
    d = profil(host=HOST if host else None)
    osoby = d.osoby[:pocet] + (d.osoby[-1:] if host else ())
    roly = {k: v for k, v in d.roly.items() if dvere or k != "dvere.vchod"}
    roly["oznamenia.telefony"] = ("notify.mobile_app_vzor_prvy", "notify.mobile_app_vzor_druhy")
    d = p.uprav(d, osoby=osoby, suhlasy={"pritomnost": True} if suhlas is None else {"navsteva": suhlas}, roly=roly)
    s = stavy(**zmeny)
    for t, meno in zip(TELEFONY, ("vzor_prvy", "vzor_druhy")):
        s[t] = vec("home", zariadenie=meno)
    h = dom(s, d, teraz=p.TERAZ.replace(hour=hodina))
    h.cakaj(60)
    h.zmen(POHYB, "on")
    h.zmen(POHYB, "off")
    return h


def zavri(h):
    h.zmen(DVERE, "on")
    h.zmen(DVERE, "off")


def odide(h, kto=0):
    zavri(h)
    h.zmen(TELEFONY[kto], "not_home")


@pytest.mark.parametrize("hodina, rozdiel", [(0, -600), (4, 0), (12, 600), (23, -180)])
def test_rychly_odchod_aj_na_hranici_bez_ohlasenia(hodina, rozdiel):
    h = pri_dverach(hodina=hodina)
    if rozdiel >= 0:
        zavri(h)
        h.cakaj(rozdiel)
    h.zmen(TELEFONY[0], "not_home")
    if rozdiel < 0:
        h.cakaj(-rozdiel)
        zavri(h)
    h.cakaj(max(600 + min(0, rozdiel), 120) - 1)
    assert h.states(PREC) == "off"
    h.cakaj(2)
    assert (h.states(PAMAT), h.states(SVETLO), h.states(HUDBA)) == ("prec_sam", "off", "paused")
    assert not hlasenia(h) and not any(s.startswith(("notify.", "lock.", "alarm_control_panel.")) for _, s, _ in h.volania)


@pytest.mark.parametrize("rozdiel", [-601, 601])
def test_vybity_telefon_sa_nespoji_so_vzdialenymi_dverami_ani_po_starte(rozdiel):
    h = pri_dverach()
    if rozdiel < 0:
        h.zmen(TELEFONY[0], "not_home")
        h.cakaj(-rozdiel)
        zavri(h)
    else:
        zavri(h)
        h.cakaj(rozdiel)
        h.zmen(TELEFONY[0], "not_home")
    restart(h)
    h.cakaj(1200)
    assert h.states(PREC) == "off"


@pytest.mark.parametrize("chyba", ["dvere", "telefon", "cas", "chyba_udaj", "pohyb", "chyba_snimac", "tv", "plyn"])
def test_neisty_odchod_nezhasne(chyba):
    h = pri_dverach()
    if chyba == "telefon":
        h.zmen(TELEFONY[0], "unavailable")
    odide(h)
    if chyba == "dvere":
        h.zmen(DVERE, "on")
    if chyba == "cas":
        h.stavy[VCHOD]["atributy"]["telefony"][TELEFONY[0]]["od"] = "pokazený"
    if chyba == "chyba_udaj":
        del h.stavy[VCHOD]
    if chyba == "chyba_snimac":
        h.zmen(POHYB, "unavailable")
    if chyba == "pohyb":
        h.cakaj(121)
        h.zmen(POHYB, "on")
        h.zmen(POHYB, "off")
    if chyba == "tv":
        h.zmen(TV, "playing")
    if chyba == "plyn":
        h.zmen("binary_sensor.vzor_plyn", "on", device_class="gas")
    h.cakaj(900)
    assert h.states(PREC) == "off" and h.states(SVETLO) == "on"


def test_dve_osoby_maju_kazda_vlastne_zavretie_a_restart_nepredlzi_cakanie():
    h = pri_dverach(2)
    odide(h)
    h.cakaj(1200)
    assert h.states(PREC) == "off"
    odide(h, 1)
    h.cakaj(300)
    restart(h)
    h.cakaj(299)
    assert h.states(PREC) == "off"
    h.cakaj(2)
    assert h.states(PREC) == "on"
    kedy = h.states[PAMAT].attributes["kedy"]
    restart(h)
    h.cakaj(660)
    assert h.states(PREC) == "on" and h.states[PAMAT].attributes["kedy"] == kedy


def test_spiaceho_clena_neodhlasia_dvere_druheho():
    h = pri_dverach(2)
    h.zmen(TELEFONY[0], "not_home")
    h.cakaj(1200)
    odide(h, 1)
    h.cakaj(900)
    assert h.states(PREC) == "off"


def test_navrat_v_polovici_zrusi_aj_rozpracovany_odchod():
    h = pri_dverach()
    odide(h)
    h.cakaj(300)
    h.zmen(TELEFONY[0], "home")
    restart(h)
    h.cakaj(900)
    assert h.states(PREC) == "off"
    h.zmen(TELEFONY[0], "not_home")
    h.cakaj(900)
    assert h.states(PREC) == "off"


@pytest.mark.parametrize("volby", [{"pocet": 3}, {"suhlas": False}, {"suhlas": None}, {"dvere": False}])
def test_bez_uplneho_profilu_alebo_suhlasu_ostane_ohlasenie(volby):
    from rd import suhlasy

    assert {"pritomnost", "navsteva"} <= suhlasy.otazky().keys()
    h = pri_dverach(hodina=12, **volby)
    odidu(h)
    zavri(h)
    h.cakaj(900)
    assert VCHOD not in h.stavy and h.states(PREC) == "off"
    h.cakaj(3000)
    assert h.states(PREC) == "on" and set(hlasenia(h)) == {OHLASENIE}


def otazky(h):
    return [(s, d["data"]["actions"]) for _, s, d in h.volania
            if s.startswith("notify.") and "actions" in d.get("data", {})]


def odpoved(h, tlacidlo, kto):
    from types import SimpleNamespace

    ucet = "vzor_" + str(kto)
    h.zmen("person.vzor_clen", "not_home", user_id=ucet, device_trackers=[TELEFONY[kto]])
    udalost = SimpleNamespace(data={"action": tlacidlo}, context=SimpleNamespace(user_id=ucet))
    h._udalost_spustaca("event", lambda t: t["event_type"] == "mobile_app_notification_action", {"event": udalost})
    h.cakaj(3)


@pytest.mark.parametrize("host", [True, False])
def test_host_dostane_ochranu_a_len_spravca_jednu_otazku(host):
    h = pri_dverach(host=host, **{HOST: "home", HOSTIA: "off" if host else "on"})
    odide(h)
    h.cakaj(660)
    restart(h)
    h.cakaj(3900)
    assert h.states(PREC) == "off" and h.states(HUDBA) == "playing" and h.states(SVETLO) == "on"
    (sluzba, (tlacidlo,)), = otazky(h)
    assert sluzba == "notify.mobile_app_vzor_prvy"
    odpoved(h, tlacidlo["action"], 1)
    odpoved(h, tlacidlo["action"] + "0", 0)
    assert h.states(PREC) == "off"
    odpoved(h, tlacidlo["action"], 0)
    assert h.states(PREC) == "on" and h.states(SVETLO) == "off"


def test_stare_tlacidlo_po_navrate_neplati():
    h = pri_dverach(**{HOSTIA: "on"})
    odide(h)
    h.cakaj(660)
    stare = otazky(h)[0][1][0]["action"]
    h.zmen(TELEFONY[0], "home")
    odide(h)
    h.cakaj(660)
    assert len(otazky(h)) == 2
    odpoved(h, stare, 0)
    assert h.states(PREC) == "off"


@pytest.mark.parametrize("rucne", ["hlas", "prepinac", "nie"])
def test_len_samocinny_koniec_hosti_chrani_aj_cez_den(rucne):
    h = pri_dverach(hodina=3, **{HOSTIA: "on"})
    h.cakaj(3600)
    assert h.states(HOSTIA) == "off"
    restart(h)
    if rucne == "hlas":
        h.povedz("RedimoDomovHlasHostiaVypni")
    if rucne == "prepinac":
        h.zmen(HOSTIA, "on")
        h.zmen(HOSTIA, "off")
    odide(h)
    h.cakaj(900)
    assert (h.states(PREC), len(otazky(h))) == (("off", 1) if rucne == "nie" else ("on", 0))
