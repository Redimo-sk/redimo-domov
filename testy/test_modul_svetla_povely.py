"""Jas, farba a „vypni všetko“ vo virtuálnom čase. Odpoveď hovorí, čo svetlá naozaj hlásia, nie čo mali urobiť."""
from types import MappingProxyType

import pytest

from testy import pomoc_moduly as p, test_modul_hudba as th
from testy.pomoc_moduly import km

JAS, FARBA, VSETKO = "RedimoDomovSvetlaJas", "RedimoDomovSvetlaFarba", "RedimoDomovSvetlaVypniVsetko"
BEZ_IZBY = "Neviem, v ktorej miestnosti. Povedzte aj miestnosť, napríklad "
STROP, LAMPA, RELE, AKVARIUM = "light.vzor_strop", "light.vzor_lampa", "switch.vzor_rele", "light.vzor_akvarium"
TV, RADIO = "media_player.vzor_tv", "media_player.vzor_radio"


def svetlo(stav="off", meno="Strop", izba="spalna", rezimy=("color_temp", "hs"), **atributy):
    return {"stav": stav, "oblast": izba and f"vzor_{izba}", "atributy": {
        "friendly_name": meno, "supported_color_modes": list(rezimy), "min_color_temp_kelvin": 2200, "max_color_temp_kelvin": 5000,
        **atributy}}


def prehravac(stav="playing", meno="Rádio", izba="kuchyna", vie=256, **atributy):
    return {"stav": stav, "oblast": f"vzor_{izba}", "atributy": {"friendly_name": meno, "supported_features": vie, **atributy}}


def zapni(dom, e, data):
    """light.turn_on: skutočné svetlo spraví len to, čo vie, a zvyšok povelu potichu zahodí."""
    if e in dom.pokazene:
        return
    a = dict(dom.stavy[e]["atributy"])
    rezimy = set(a.get("supported_color_modes", ()))
    if "brightness_pct" in data and rezimy - {"onoff"}:
        a["brightness"] = round(data["brightness_pct"] * 2.55)
    if "hs_color" in data and "hs" in rezimy:
        a.update(hs_color=list(data["hs_color"]), color_temp_kelvin=None)
    if "color_temp_kelvin" in data and "color_temp" in rezimy:
        a.update(color_temp_kelvin=data["color_temp_kelvin"], hs_color=[28, 60])
    elif "color_temp_kelvin" in data and "hs" in rezimy:
        a.update(hs_color=[28, 60])
    dom._zmen(e, "on", a)


def dom(stavy=None, roly=None, moduly=("hlas", "svetla"), svetla=None, oslovovanie="vykanie", **k):
    vzor = p.vzor()
    profil = p.uprav(vzor, roly=roly or {}, udaje_modulov=MappingProxyType({"svetla": {"svetla": svetla}} if svetla else {}),
                     asistentka=p.uprav(vzor.asistentka, oslovovanie=oslovovanie))
    return p.Dom(profil, {STROP: svetlo(), **(stavy or {})}, moduly=moduly, sluzby={"light.turn_on": zapni, **k})


def jas(d, e=STROP):
    return round((d.stavy[e]["atributy"].get("brightness") or 0) / 2.55) if d.states(e) == "on" else None


# --- jas ---------------------------------------------------------------------------------------

def test_izba_dostane_jas_v_percentach_a_odpoved_hovori_co_plati():
    d = dom()
    assert d.povedz(JAS, povel="jas", rozsviet="ano", izba="spalna", hodnota=50) == "Svetlo v spálni svieti na päťdesiat percent."
    assert jas(d) == 50
    assert d.povedz(JAS, povel="jas", hodnota=100, preferred_area_id="vzor_spalna") == "Svetlo v spálni svieti naplno."
    assert d.povedz(JAS, povel="jas", hodnota=1, izba="spalna") == "Svetlo v spálni svieti na jedno percento." and jas(d) == 1


def test_viac_a_menej_ide_po_dvadsiatich_a_nikdy_nezhasne():
    d = dom({STROP: svetlo("on", brightness=128)})
    assert d.povedz(JAS, povel="viac", izba="spalna") == "Svetlo v spálni svieti na sedemdesiat percent."
    for chcem in (50, 30, 10, 5, 3, 2, 1, 1):
        d.povedz(JAS, povel="menej", izba="spalna")
        assert jas(d) == chcem
    for _ in range(6):
        d.povedz(JAS, povel="viac", izba="spalna")
    assert jas(d) == 100


def test_po_tme_uberat_nerozsvieti_a_pridat_rozsvieti_slabo():
    d = dom()
    assert d.povedz(JAS, povel="menej", izba="spalna") == "Svetlo v spálni nesvieti."
    assert d.states(STROP) == "off" and not d.sluzby_volane("light.turn_on")
    assert d.povedz(JAS, povel="viac", izba="spalna") == "Svetlo v spálni svieti na dvadsať percent."


def test_kto_ma_rozsvietenu_lampu_tomu_sa_nerozsvieti_cela_izba():
    d = dom({LAMPA: svetlo("on", "Lampa", brightness=255)})
    assert d.povedz(JAS, povel="jas", hodnota=20, izba="spalna") == "Svetlo v spálni svieti na dvadsať percent."
    assert (jas(d, LAMPA), d.states(STROP)) == (20, "off")
    assert d.povedz(JAS, povel="jas", rozsviet="ano", hodnota=40, izba="spalna") == "Svetlá v spálni svietia na štyridsať percent."


def test_svetlo_ktore_jas_nevie_to_povie_a_zapne_sa_len_na_rozsviet():
    d = dom({LAMPA: svetlo("off", "Lampa", rezimy=("onoff",))})
    del d.stavy[STROP]
    assert d.povedz(JAS, povel="jas", hodnota=20, izba="spalna") == "Lampa nevie meniť jas."
    assert d.povedz(JAS, povel="viac", izba="spalna") == "Lampa nevie meniť jas." and d.states(LAMPA) == "off"
    assert d.povedz(JAS, povel="jas", rozsviet="ano", hodnota=20, izba="spalna") == "Lampa nevie meniť jas, preto len svieti."
    assert d.states(LAMPA) == "on"
    d = dom({RELE: {"stav": "off", "atributy": {"friendly_name": "Relé"}}, STROP: svetlo()}, {"svetla.spalna": RELE})
    assert d.povedz(JAS, povel="jas", rozsviet="ano", hodnota=20, izba="spalna") == (
        "Svetlo v spálni svieti na dvadsať percent. Relé nevie meniť jas, preto len svieti.")
    d = dom({RELE: {"stav": "off", "atributy": {"friendly_name": "Relé"}}}, {"svetla.spalna": RELE})
    d.pokazene.add(RELE)
    assert "Relé nevie meniť jas, a ani sa nezaplo." in d.povedz(JAS, povel="jas", rozsviet="ano", hodnota=20, izba="spalna")


def test_nepotvrdeny_jas_prizna_a_mrtve_svetlo_pomenuje():
    d = dom({STROP: svetlo("on", brightness=255)})
    d.pokazene.add(STROP)
    assert d.povedz(JAS, povel="jas", hodnota=20, izba="spalna") == "Nový jas nepotvrdilo: Strop."
    d = dom({STROP: svetlo("unavailable")})
    assert d.povedz(JAS, povel="jas", hodnota=20, izba="spalna") == "Svetlo v spálni neodpovedá."
    d = dom({LAMPA: svetlo("unavailable", "Lampa")})
    assert d.povedz(JAS, povel="jas", hodnota=20, izba="spalna") == (
        "Svetlo v spálni svieti na dvadsať percent. Jedno svetlo je nedostupné: Lampa.")
    assert d.povedz(JAS, povel="jas", hodnota=20, izba="kupelna") == "Nevidím v kúpeľni žiadne svetlo."


def test_bez_izby_si_ju_vypyta_a_nic_nezmeni():
    d = dom()
    assert d.povedz(JAS, povel="jas", rozsviet="ano", hodnota=50).startswith(BEZ_IZBY)
    assert d.povedz(FARBA, farba="modra", preferred_area_id="vzor_neznama").startswith(BEZ_IZBY)
    assert dom(oslovovanie="tykanie").povedz(JAS, povel="viac").startswith("Neviem, v ktorej miestnosti. Povedz aj miestnosť")
    assert not d.sluzby_volane("light.turn_on")


# --- farba -------------------------------------------------------------------------------------

def test_farba_a_teplota_svetla_sa_overia():
    d = dom()
    assert d.povedz(FARBA, farba="modra", izba="spalna") == "Svetlo v spálni svieti na modro."
    assert d.stavy[STROP]["atributy"]["hs_color"] == [240, 100]
    assert d.povedz(FARBA, farba="tepla", izba="spalna") == "Svetlo v spálni svieti teplou bielou."
    assert d.povedz(FARBA, farba="studena", izba="spalna") == "Svetlo v spálni svieti studenou bielou."
    assert d.stavy[STROP]["atributy"]["color_temp_kelvin"] == 5000              # viac toto svetlo nevie
    d.pokazene.add(STROP)
    assert d.povedz(FARBA, farba="cervena", izba="spalna") == "Farbu nepotvrdilo: Strop."


@pytest.mark.parametrize("rezimy, farba, odpoved", [
    (("hs",), "biela", "Svetlo v spálni svieti na bielo."),                     # bielu si namieša z farieb
    (("color_temp",), "zelena", "Strop nevie meniť farbu."),
    (("brightness",), "tepla", "Strop nevie meniť teplotu svetla."),
    (("color_temp",), "biela", "Svetlo v spálni svieti na bielo.")])
def test_co_svetlo_s_farbou_vie(rezimy, farba, odpoved):
    d = dom({STROP: svetlo(rezimy=rezimy)})
    assert d.povedz(FARBA, farba=farba, izba="spalna") == odpoved
    assert (d.states(STROP) == "on") == ("nevie" not in odpoved)


def test_dve_svetla_ktore_farbu_nevedia_sa_povedia_v_mnoznom_cisle():
    d = dom({STROP: svetlo(rezimy=("onoff",)), LAMPA: svetlo("off", "Lampa", rezimy=("onoff",))})
    assert d.povedz(FARBA, farba="modra", rozsviet="ano", izba="spalna") == "Lampa a Strop nevedia meniť farbu, preto len svietia."


# --- jedno svetlo ------------------------------------------------------------------------------

def test_jedno_svetlo_sa_vola_tvarom_z_profilu_a_nie_hadanym():
    lampa = [{"entita": LAMPA, "tvary": ["Nočnú lampu", "nočná lampa"]}]
    d = dom({LAMPA: svetlo("off", "Nočná lampa", izba=None)}, svetla=lampa)
    assert d.povedz(JAS, povel="jas", hodnota=20, svetlo=LAMPA) == "Nočná lampa svieti na dvadsať percent."
    assert d.states(STROP) == "off"
    del d.stavy[LAMPA]
    assert d.povedz(JAS, povel="jas", hodnota=20, svetlo=LAMPA) == "Nevidím žiadne svetlo."
    vety = p.vypln(d.profil, "svetla", ("hlas", "svetla"))[1]
    assert {"in": "nočnú lampu", "out": LAMPA} in vety["lists"]["redimo_domov_svetla_svetlo"]["values"]
    assert "redimo_domov_svetla_svetlo" not in str(p.vypln(p.vzor(), "svetla", ("hlas", "svetla"))[1])


@pytest.mark.parametrize("zle", [{"entita": "lock.vzor", "tvary": ["dvere"]}, {"entita": LAMPA}, {"entita": LAMPA, "tvary": "lampu"}])
def test_chyba_v_tvaroch_svetla_sa_vypise_slovami(zle):
    with pytest.raises(km.ChybaModulu, match="moduly/svetla.json opravte svetlo"):
        dom(svetla=[zle])


# --- vypni všetko ------------------------------------------------------------------------------

VOLNE = {"climate.vzor_kurenie": "heat", "switch.vzor_chladnicka": "on", "switch.vzor_router": "on", "lock.vzor_dvere": "locked",
         "alarm_control_panel.vzor_alarm": "armed_home", "water_heater.vzor_bojler": "on"}


def test_vypni_vsetko_bez_modulov_vypne_svetla_televizor_a_hudbu_a_nic_ine():
    jednotka = {**prehravac(meno="Jednotka"), "zariadenie": "jednotka"}
    d = dom({**VOLNE, STROP: svetlo("on"), TV: prehravac("on", "Televízor", device_class="tv"), RADIO: prehravac(),
             "media_player.vzor_jednotka": jednotka,
             "assist_satellite.vzor_kuchyna": {"stav": "processing", "zariadenie": "jednotka"}})
    assert d.povedz(VSETKO) == "Vypla som svetlá, televízor a hudbu."
    assert [d.states(e) for e in (STROP, TV, RADIO)] == ["off"] * 3
    assert {e: d.states(e) for e in VOLNE} == VOLNE and d.states("media_player.vzor_jednotka") == "playing"
    assert d.povedz(VSETKO) == "Nič nesvieti ani nehrá."
    d = dom({STROP: svetlo("on"), RADIO: {**prehravac(), "oblast": None}})              # v žiadnej izbe domu nie je
    assert d.povedz(VSETKO) == "Vypla som svetlá." and d.states(RADIO) == "playing"


def test_vypni_vsetko_prizna_co_sa_nevyplo_a_co_ostava():
    d = dom({STROP: svetlo("on"), AKVARIUM: svetlo("on", "Akvárium"), LAMPA: svetlo("on", "Lampa"), RADIO: prehravac(),
             TV: prehravac("on", "Televízor", device_class="tv")}, {"svetla.nezhasinat": AKVARIUM})
    d.pokazene |= {LAMPA, TV, RADIO}
    assert d.povedz(VSETKO) == "Nepodarilo sa mi vypnúť jedno svetlo, televízor a hudbu. Svietiť ostáva Akvárium."
    d.pokazene.clear()
    assert d.povedz(VSETKO) == "Vypla som svetlá, televízor a hudbu. Svietiť ostáva Akvárium."


@pytest.mark.parametrize("vie, sluzba", [(256 | 4096, "turn_off"), (4096 | 1, "media_stop"), (1, "media_pause")])
def test_prehravac_sa_zastavi_tym_co_vie(vie, sluzba):
    d = dom({RADIO: prehravac(vie=vie)}, **{f"media_player.{s}": lambda dom, e, _: dom._zmen(e, "idle") for s in (
        "turn_off", "media_stop", "media_pause")})
    assert d.povedz(VSETKO) == "Vypla som hudbu."
    assert [s for s, _ in d.sluzby_volane("media_player.turn_off", "media_player.media_stop", "media_player.media_pause")] == [
        "media_player." + sluzba]


def test_budik_pri_vypni_vsetko_zvoni_dalej():
    d = dom({STROP: svetlo("on"), RADIO: prehravac(), "input_boolean.redimo_domov_budik_zvoni_spalna": "on"})
    assert d.povedz(VSETKO) == "Vypla som svetlá. Zvoní budík. Vypnete ho vetou: vypni budík." and d.states(RADIO) == "playing"


def s_modulmi():
    """Televízor a hudbu vypínajú ich vlastné moduly, tie si popri tom strážia hlásenie aj odložené vypnutie."""
    d = th.Dom({STROP: svetlo("on"), TV: prehravac("playing", "Televízor", "obyvacka", device_class="tv", volume_level=0.4)},
               profil=p.uprav(p.vzor(), roly={"tv.televizory": (TV,)}), moduly=("hlas", "svetla", "tv", "hudba"))
    d.skutocna[TV] = 0.4
    return th.hra(d)


def test_vypni_vsetko_s_modulmi_tv_a_hudba():
    d = s_modulmi()
    assert d.povedz(VSETKO) == "Vypla som svetlá, televízor a hudbu."
    assert (d.states(TV), d.states(th.KUCHYNA), d.zaznam()) == ("off", "idle", None)
    assert d.povedz(VSETKO) == "Nič nesvieti ani nehrá."
    d = s_modulmi()
    d.hluche = {TV, th.KUCHYNA}
    assert d.povedz(VSETKO) == "Vypla som svetlá. Nepodarilo sa mi vypnúť televízor a hudbu."


def test_vypni_vsetko_nepretne_hlasenie_na_reproduktore():
    d = th.hra(th.Dom({STROP: svetlo("on")}, moduly=("hlas", "svetla", "hudba"), jednotky=False))
    th.poplach(d)
    d.cakaj(5)
    assert d.povedz(VSETKO) == "Vypla som svetlá. Hudba skončí hneď po hlásení." and not th.pretate(d)
