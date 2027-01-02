"""Režim film, vlastné scény a ozdobné svetlá modulu svetla vo virtuálnom čase. Odpoveď hovorí, čo svetlá naozaj hlásia."""
import copy
from datetime import datetime, timezone

from testy import pomoc_moduly as p, test_modul_svetla_povely as tsp

MODULY = ("hlas", "svetla")
FILM, KONIEC = "RedimoDomovSvetlaFilm", "RedimoDomovSvetlaFilmKoniec"
ULOZ, ZAPNI, ZABUDNI, ZOZNAM = (f"RedimoDomovSvetlaScena{z}" for z in ("Uloz", "Zapni", "Zabudni", "Zoznam"))
OZDOBNE_ZAPNI, OZDOBNE_VYPNI = "RedimoDomovSvetlaOzdobneZapni", "RedimoDomovSvetlaOzdobneVypni"
TICHO, SCENY, STAV_OZDOB = "input_boolean.redimo_domov_ticho", "sensor.redimo_domov_svetla_sceny", "sensor.redimo_domov_svetla_ozdobne"
NOCNE_TICHO, STAV_FILMU = "input_boolean.redimo_domov_rano_vecer_ticho", "sensor.redimo_domov_svetla_film"
STROP, LAMPA, RELE, NOCNA = "light.vzor_strop", "light.vzor_lampa", "switch.vzor_rele", "light.vzor_nocna"
KUCH, RELE_K, ZAMOK, ZASUVKA = "light.vzor_kuchyna", "switch.vzor_kuchyna_rele", "lock.vzor_dvere", "switch.vzor_zasuvka"
TV, STROMCEK, GIRLANDA = "media_player.vzor_tv", "switch.vzor_stromcek", "switch.vzor_girlanda"
SLNKO, BDENIE = "sun.sun", "sensor.redimo_domov_bdenie"
VECER = datetime(2026, 1, 14, 20, 0, tzinfo=timezone.utc)


def domov(stavy, roly, teraz=VECER, sluzby=None, **zmeny):
    profil = p.uprav(p.vzor(), roly=roly, **zmeny)
    return p.Dom(profil, stavy, teraz, moduly=MODULY, sluzby=sluzby or {"light.turn_on": tsp.zapni})


# --- film --------------------------------------------------------------------------------------

def obyvacka(tv="off", **stavy):
    return {STROP: tsp.svetlo("on", "Strop", "obyvacka", rezimy=("hs",), brightness=204, color_mode="hs", hs_color=[30, 80]),
            LAMPA: tsp.svetlo("on", "Lampa", "obyvacka", rezimy=("onoff",)),
            RELE: {"stav": "on", "atributy": {"friendly_name": "Relé"}},
            NOCNA: tsp.svetlo("on", "Nočná", "obyvacka", brightness=51),
            KUCH: tsp.svetlo("on", "Kuchyňa", "kuchyna", brightness=255),
            TV: {"stav": tv, "oblast": "vzor_obyvacka", "atributy": {"device_class": "tv", "friendly_name": "Televízor"}}, **stavy}


def film(**stavy):
    return domov(obyvacka(**stavy), {"svetla.obyvacka": (RELE,), "svetla.nocne": (NOCNA,)})


def test_film_stlmi_izbu_s_televizorom_zhasne_co_stmievat_nevie_a_nocne_necha():
    d = film()
    assert d.povedz(FILM, preferred_area_id="vzor_obyvacka") == (
        "Dobrý film. Svetlá v obývačke som stlmila a čo stmievať nevie, zhasla. Čo neponáhľa, kým film beží, len napíšem.")
    assert (tsp.jas(d, STROP), d.states(LAMPA), d.states(RELE)) == (10, "off", "off")
    assert (tsp.jas(d, NOCNA), tsp.jas(d, KUCH), d.states(TICHO)) == (20, 100, "on")
    assert d.povedz(FILM) == "Režim film už beží v obývačke."


def test_koniec_filmu_vrati_jas_aj_farbu_a_co_clovek_prepol_necha():
    d = film()
    d.povedz(FILM, preferred_area_id="vzor_obyvacka")
    d.zmen(LAMPA, "on")                                         # lampu si medzitým zažal človek
    assert d.povedz(KONIEC) == ("Film skončil. Svetlá v obývačke som vrátila, ako boli. "
                                "Svetlo, ktoré niekto medzitým prepol, som nechala tak.")
    assert (tsp.jas(d, STROP), d.stavy[STROP]["atributy"]["hs_color"], d.states(RELE)) == (80, [30, 80], "on")
    assert d.states(TICHO) == "off" and d.povedz(KONIEC) == "Režim film nebeží."


def test_svetlo_ktoremu_clovek_pri_filme_zmenil_len_farbu_ostane_jeho():
    d = film()
    d.povedz(FILM, preferred_area_id="vzor_obyvacka")
    d.zmen(STROP, "on", hs_color=[200, 80])                     # jas ostal, farba je iná
    assert d.povedz(KONIEC) == ("Film skončil. Svetlá v obývačke som vrátila, ako boli. "
                                "Svetlo, ktoré niekto medzitým prepol, som nechala tak.")
    assert (tsp.jas(d, STROP), d.stavy[STROP]["atributy"]["hs_color"]) == (10, [200, 80])
    assert (d.states(LAMPA), d.states(RELE)) == ("on", "on")


def test_ticho_ktore_zapol_clovek_po_filme_ostane():
    d = film(**{TICHO: "on"})
    d.povedz(FILM, preferred_area_id="vzor_obyvacka")
    d.povedz(KONIEC)
    assert d.states(TICHO) == "on" and tsp.jas(d, STROP) == 80


def test_ticho_ktore_prevzala_noc_alebo_prepol_clovek_koniec_filmu_nevypne():
    d = film()
    d = p.Dom(d.profil, copy.deepcopy(d.stavy), d.teraz, moduly=(*MODULY, "rano_vecer"), sluzby={"light.turn_on": tsp.zapni})
    d.povedz(FILM, preferred_area_id="vzor_obyvacka")
    d.zmen(NOCNE_TICHO, "on")                                   # „dobrú noc“ počas filmu: ticho teraz patrí noci
    d.povedz(KONIEC)
    assert d.states(TICHO) == "on" and tsp.jas(d, STROP) == 80
    d = film()
    d.povedz(FILM, preferred_area_id="vzor_obyvacka")
    d.cakaj(120)
    d.zmen(TICHO, "off")
    d.zmen(TICHO, "on")                                         # človek si ho zapol sám
    d.povedz(KONIEC)
    assert d.states(TICHO) == "on"


def test_vypnuty_televizor_po_minute_vrati_svetla_a_restart_nic_nestrati():
    d = film()
    d.povedz(FILM, preferred_area_id="vzor_obyvacka")
    d = p.Dom(d.profil, copy.deepcopy(d.stavy), d.teraz, moduly=MODULY, sluzby={"light.turn_on": tsp.zapni})   # reštart
    d.zmen(TV, "on")
    d.cakaj(60)
    d.zmen(TV, "off")
    d.cakaj(50)
    assert tsp.jas(d, STROP) == 10                              # krátke vypnutie ešte nie je koniec
    d.cakaj(70)
    assert (tsp.jas(d, STROP), d.states(RELE), d.states(TICHO)) == (80, "on", "off")
    assert d.states(STAV_FILMU) == "nie"


def test_televizor_ktory_neodpoveda_nie_je_koniec_filmu():
    d = film()
    d.povedz(FILM, preferred_area_id="vzor_obyvacka")
    d.zmen(TV, "on")
    d.cakaj(60)
    for stav in ("unavailable", "unknown"):
        d.zmen(TV, stav)
        d.cakaj(40 * 60)
        assert tsp.jas(d, STROP) == 10 and d.states(STAV_FILMU) == "obyvacka", stav
    d.zmen(TV, "off")
    d.cakaj(121)
    assert tsp.jas(d, STROP) == 80 and d.states(STAV_FILMU) == "nie"


def test_pol_hodiny_ticha_vrati_svetla_aj_ked_televizor_nikto_nezapol():
    d = film()
    d.povedz(FILM, preferred_area_id="vzor_obyvacka")
    d.cakaj(29 * 60)
    assert tsp.jas(d, STROP) == 10                              # vypnutý pred filmom ešte neznamená koniec
    d.cakaj(2 * 60)
    assert tsp.jas(d, STROP) == 80


def test_film_bez_televizora_nic_nezmeni():
    d = film()
    assert d.povedz(FILM, izba="kuchyna") == "Nevidím v kuchyni televízor."
    del d.stavy[TV]
    assert d.povedz(FILM) == "Nevidím televízor v žiadnej izbe."
    assert not d.sluzby_volane("light.turn_on", "homeassistant.turn_off") and d.states(TICHO) == "off"


# --- scény -------------------------------------------------------------------------------------

def kuchyna(sluzby=None, **zmeny):
    stavy = {KUCH: tsp.svetlo("on", "Strop", "kuchyna", rezimy=("hs",), brightness=77, color_mode="hs", hs_color=[240, 100]),
             RELE_K: {"stav": "on", "atributy": {"friendly_name": "Kuchynské relé"}},
             ZAMOK: {"stav": "locked", "oblast": "vzor_kuchyna"},
             ZASUVKA: {"stav": "off", "oblast": "vzor_kuchyna", "atributy": {"friendly_name": "Zásuvka"}}}
    return domov(stavy, {"svetla.kuchyna": (RELE_K,)}, sluzby=sluzby, **zmeny)


def sceny(d):
    return d.stavy[SCENY]["atributy"]["sceny"] if SCENY in d.stavy else {}


def test_scena_si_zapamata_jas_a_farbu_izby_a_vrati_ich():
    d = kuchyna()
    assert d.povedz(ULOZ, meno="Večera", izba="kuchyna") == "Zapamätala som si svetlá v kuchyni ako večera."
    assert set(sceny(d)["vecera"]["svetla"]) == {KUCH, RELE_K}  # zámok ani zásuvka do scény nepatria
    d.zmen(KUCH, "on", brightness=255, hs_color=[0, 100])
    d.zmen(RELE_K, "off")
    assert d.povedz(ZAPNI, meno="večera") == "Scéna večera je zapnutá."
    assert (tsp.jas(d, KUCH), d.stavy[KUCH]["atributy"]["hs_color"], d.states(RELE_K)) == (30, [240, 100], "on")
    assert d.povedz(ZOZNAM) == "Mám scénu večera."
    assert d.povedz(ULOZ, meno="večera", preferred_area_id="vzor_kuchyna") == "Scénu večera som prepísala podľa svetiel v kuchyni."
    assert d.povedz(ZABUDNI, meno="večera") == "Zabudla som scénu večera." and sceny(d) == {}
    assert d.povedz(ZOZNAM) == "Zatiaľ nemám žiadnu scénu. Uložte ju napríklad vetou ulož svetlá ako večera."
    assert d.povedz(ZAPNI, meno="večera") == "Scénu večera nepoznám. Zatiaľ nemám žiadnu."


def test_meno_ktore_sa_bije_s_izbou_zariadenim_alebo_povelom_odmietne():
    d = kuchyna()
    for meno, s_cim in (("kuchyňa", "s miestnosťou"), ("film", "s iným povelom"), ("Kuchynské relé", "so zariadením")):
        assert d.povedz(ULOZ, meno=meno, izba="kuchyna") == f"Meno {meno.lower()} sa bije {s_cim}. Vyberte iné."
    assert d.povedz(ULOZ, meno="večera").startswith("Neviem, v ktorej miestnosti.")
    assert sceny(d) == {}


def test_meno_ktore_je_celym_povelom_odmietne():
    d = kuchyna()
    for meno in ("vypni všetko", "Zhasni lampu", "rozsvieť naplno", "večera pre všetky"):
        assert d.povedz(ULOZ, meno=meno, izba="kuchyna") == f"Meno {meno.lower()} sa bije s iným povelom. Vyberte iné.", meno
    assert sceny(d) == {}
    assert d.povedz(ULOZ, meno="zapnutá lampa", izba="kuchyna") == "Zapamätala som si svetlá v kuchyni ako zapnutá lampa."


def test_najviac_dvadsat_scen_ale_staru_prepise():
    d = kuchyna()
    d._udalost("redimo_domov_svetla_sceny", {"sceny": {f"s{i}": {"meno": f"s{i}", "izba": "kuchyna", "svetla": {}}
                                                      for i in range(20)}})
    assert d.povedz(ULOZ, meno="večera", izba="kuchyna") == (
        "Mám už dvadsať scén. Najprv niektorú vymažte, napríklad vetou vymaž scénu a jej meno.")
    assert d.povedz(ULOZ, meno="s3", izba="kuchyna") == "Scénu s3 som prepísala podľa svetiel v kuchyni."
    assert len(sceny(d)) == 20


def test_zapisany_zamok_ani_zasuvka_sa_scenou_nezapnu():
    d = kuchyna()
    d._udalost("redimo_domov_svetla_sceny", {"sceny": {"zly": {"meno": "zlý", "izba": "kuchyna", "svetla": {
        ZAMOK: {"stav": "on"}, ZASUVKA: {"stav": "on"}, KUCH: {"stav": "on", "jas": 50}}}}})
    assert d.povedz(ZAPNI, meno="zlý") == (
        "Scéna zlý je zapnutá. Dve zariadenia zo scény som vynechala, teraz do izby nepatria alebo neodpovedajú.")
    assert not [q for q in d.poslane if {ZAMOK, ZASUVKA} & set(q)] and d.states(ZASUVKA) == "off"
    assert tsp.jas(d, KUCH) == 50


def test_scena_ktorej_farbu_svetlo_nepotvrdi_to_prizna():
    def bez_farby(dom, e, data):
        tsp.zapni(dom, e, {k: v for k, v in data.items() if k != "hs_color"})
    d = kuchyna(sluzby={"light.turn_on": bez_farby})
    d.povedz(ULOZ, meno="večera", izba="kuchyna")
    d.zmen(KUCH, "on", hs_color=[0, 100])
    assert d.povedz(ZAPNI, meno="večera") == "Scénu večera som zapla, ale celú ju nepotvrdilo jedno svetlo."
    assert (tsp.jas(d, KUCH), d.stavy[KUCH]["atributy"]["hs_color"]) == (30, [0, 100])


def test_dieta_scenu_zapne_ale_neulozi_ani_nezabudne():
    d = kuchyna(osoby=tuple(p.uprav(o, pritomnost="person.vzor_ema") if o.rola == "dieta" else o for o in p.vzor().osoby))
    d.povedz(ULOZ, meno="večera", izba="kuchyna")
    d.zmen("person.vzor_ema", "home", user_id="ucet_ema")
    d.ucet = "ucet_ema"
    assert d.povedz(ULOZ, meno="kino", izba="kuchyna") == "Scény smie ukladať len dospelý z domácnosti."
    assert d.povedz(ZABUDNI, meno="večera") == "Scény smie mazať len dospelý z domácnosti."
    assert d.povedz(ZAPNI, meno="večera") == "Scéna večera je zapnutá." and set(sceny(d)) == {"vecera"}


# --- ozdobné svetlá ----------------------------------------------------------------------------

def ozdoby(teraz, slnko="above_horizon", bdenie="hore", doma="home", ozdobne=(STROMCEK,), stromcek="off", **zmeny):
    osoby = tuple(p.uprav(o, pritomnost=o.pritomnost or f"device_tracker.vzor_telefon_{o.id}") for o in p.vzor().osoby)
    stavy = {STROMCEK: {"stav": stromcek, "atributy": {"friendly_name": "Stromček"}},
             GIRLANDA: {"stav": "off", "atributy": {"friendly_name": "Girlanda"}},
             ZASUVKA: "off", SLNKO: slnko, BDENIE: bdenie, **{o.pritomnost: doma for o in osoby}}
    return domov(stavy, {"svetla.ozdobne": tuple(ozdobne)}, teraz, osoby=osoby, **zmeny)


def test_ozdobne_svetla_za_sumraku_a_zhasnu_po_case_az_ked_vsetci_spia():
    d = ozdoby(datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc))
    d.cakaj(120)
    assert d.states(STROMCEK) == "off"                          # ešte je svetlo
    d.zmen(SLNKO, "below_horizon")
    d.cakaj(60)
    assert d.states(STROMCEK) == "on"
    d.cakaj(int(7.6 * 3600))                                    # po pol jedenástej, ale niekto je hore
    assert d.states(STROMCEK) == "on"
    d.zmen(BDENIE, "pokoj")
    d.cakaj(60)
    assert d.states(STROMCEK) == "off"
    d.cakaj(600)
    assert d.states(STROMCEK) == "off" and ZASUVKA not in {e for _, e in d.poslane}


def test_ozdobne_svetla_rano_do_svitania_a_mimo_obdobia_nie():
    d = ozdoby(datetime(2026, 12, 21, 5, 58, tzinfo=timezone.utc), "below_horizon", "pokoj")
    d.cakaj(60)
    assert d.states(STROMCEK) == "off"
    d.cakaj(120)
    assert d.states(STROMCEK) == "on"
    d.zmen(SLNKO, "above_horizon")
    d.cakaj(60)
    assert d.states(STROMCEK) == "off"
    d = ozdoby(datetime(2026, 11, 20, 17, 0, tzinfo=timezone.utc), "below_horizon")
    d.cakaj(300)
    assert d.states(STROMCEK) == "off"


def test_co_clovek_vypne_dom_v_ten_vecer_znova_nezapne():
    d = ozdoby(datetime(2026, 12, 20, 17, 0, tzinfo=timezone.utc), "below_horizon")
    d.cakaj(60)
    d.zmen(STROMCEK, "off")
    d.cakaj(1800)
    assert d.states(STROMCEK) == "off"


def test_ozdobne_svetlo_ktore_za_sumraku_neodpovedalo_zapne_ked_sa_ozve():
    d = ozdoby(datetime(2026, 12, 20, 17, 0, tzinfo=timezone.utc), "below_horizon", ozdobne=(STROMCEK, GIRLANDA),
               stromcek="unavailable")
    d.cakaj(60)
    assert (d.states(STROMCEK), d.states(GIRLANDA)) == ("unavailable", "on")
    assert d.stavy[STAV_OZDOB]["atributy"]["cakaju"] == [STROMCEK]
    d.zmen(GIRLANDA, "off")                                     # túto vypol človek
    d.cakaj(600)
    d.zmen(STROMCEK, "off")                                     # ozval sa
    d.cakaj(60)
    assert (d.states(STROMCEK), d.states(GIRLANDA)) == ("on", "off")
    d.cakaj(600)
    assert (d.states(STROMCEK), d.states(GIRLANDA)) == ("on", "off") and d.stavy[STAV_OZDOB]["atributy"]["cakaju"] == []


def test_prazdny_dom_ich_vypne_a_po_navrate_zapne_ked_clovek_nechce_inak():
    d = ozdoby(datetime(2026, 12, 20, 17, 0, tzinfo=timezone.utc), "below_horizon")
    d.cakaj(60)
    for o in d.profil.osoby:
        d.zmen(o.pritomnost, "not_home")
    d.cakaj(120)
    assert d.states(STROMCEK) == "off"
    d.zmen(d.profil.osoby[0].pritomnost, "home")
    d.cakaj(120)
    assert d.states(STROMCEK) == "on"
    d = ozdoby(datetime(2026, 12, 20, 17, 0, tzinfo=timezone.utc), "below_horizon", doma="not_home")
    d.zmen("input_boolean.redimo_domov_svetla_ozdobne_prazdny", "off")
    d.cakaj(120)
    assert d.states(STROMCEK) == "on"


def test_prazdny_dom_vypne_co_svieti_aj_bez_zaznamu_a_co_potom_zapne_clovek_necha():
    """Po aktualizácii si dom o ozdobných svetlách ešte nič nezapísal."""
    d = ozdoby(datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc), doma="not_home", stromcek="on")
    assert STAV_OZDOB not in d.stavy
    d.cakaj(60)
    assert d.states(STROMCEK) == "off"
    d.zmen(STROMCEK, "on")                                      # na diaľku z telefónu
    d.cakaj(300)
    assert d.states(STROMCEK) == "on"


def test_vypni_ich_na_dnes_plati_do_rana_a_dieta_to_nesmie():
    d = ozdoby(datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc))
    assert d.povedz(OZDOBNE_VYPNI, dnes="ano") == "Ozdobné svetlá nesvietia. Dnes ich už sama nezapnem."
    d.zmen(SLNKO, "below_horizon")
    d.cakaj(600)
    assert d.states(STROMCEK) == "off"
    assert d.povedz(OZDOBNE_ZAPNI) == "Zapla som ozdobné svetlá." and d.states(STROMCEK) == "on"
    d = ozdoby(datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc))
    ema = next(o for o in d.profil.osoby if o.rola == "dieta").pritomnost
    d.stavy["person.vzor_ema"] = {"stav": "home", "atributy": {"user_id": "ucet_ema", "device_trackers": [ema]},
                                  "zmenene": d.teraz}
    d.ucet = "ucet_ema"
    assert d.povedz(OZDOBNE_VYPNI, dnes="ano") == (
        "Ozdobné svetlá nesvietia. Na celý deň ich smie vypnúť len dospelý z domácnosti.")
    d.ucet = None
    d.zmen(SLNKO, "below_horizon")
    d.cakaj(60)
    assert d.states(STROMCEK) == "on"


def test_citlive_zariadenie_medzi_ozdobne_nepatri():
    d = ozdoby(datetime(2026, 12, 20, 17, 0, tzinfo=timezone.utc), "below_horizon", zariadenia={STROMCEK: "ohrev"})
    assert d.povedz(OZDOBNE_ZAPNI) == "Ozdobné svetlá nemám určené. Povedzte agentovi, ktoré to sú."
    d.cakaj(120)
    assert d.states(STROMCEK) == "off" and STAV_OZDOB not in d.stavy


def test_poplach_odlozi_navrat_po_filme():
    d = film()
    d.povedz(FILM, preferred_area_id="vzor_obyvacka")
    d.zmen(TV, "playing")
    d.cakaj(60)
    d.zmen("binary_sensor.vzor_plyn", "on", device_class="gas")
    d.zmen(TV, "off")
    d.cakaj(120)
    assert tsp.jas(d, STROP) == 10 and d.states(RELE) == "off"
    d.zmen("binary_sensor.vzor_plyn", "off")
    d.cakaj(60)
    assert tsp.jas(d, STROP) == 80 and d.states(RELE) == "on"


def test_plyn_prerusi_aj_rozsvietenie_pred_budikom():
    from testy import test_modul_budik as budik

    d = budik.svitanie()
    d.cakaj(360)
    assert d.states(budik.LAMPA) == "on"
    pred = budik.jas(d)
    d.zmen("binary_sensor.vzor_plyn", "on", device_class="gas")
    d.cakaj(120)
    d.zmen("binary_sensor.vzor_plyn", "off")
    d.cakaj(120)
    assert budik.jas(d) == pred


def test_film_zrusi_stmievanie_a_denna_biela_neprepise_scenu():
    d = film()
    d.povedz(tsp.POMALY, izba="obyvacka")
    d.povedz(FILM, preferred_area_id="vzor_obyvacka")
    assert set(d.states["sensor.redimo_domov_svetla_stmievanie"].attributes["plan"]) == {NOCNA}
    d = domov({KUCH: tsp.svetlo("on", izba="kuchyna", color_mode="color_temp", brightness=102, color_temp_kelvin=3200),
               SLNKO: "above_horizon"}, {"svetla.podla_dna": (KUCH,)})
    d.povedz(ULOZ, meno="Večera", izba="kuchyna")
    d.zmen("input_boolean.redimo_domov_svetla_podla_dna", "on")
    d.povedz(ZAPNI, meno="Večera")
    d.cakaj(300)
    assert d.states[KUCH].attributes["color_temp_kelvin"] == 3200


def test_po_restarte_ma_svetlo_novy_cas_ale_povodny_koniec():
    d = tsp.dom({STROP: tsp.svetlo("on", brightness=255, hs_color=(30, 80))})
    d.povedz(tsp.POMALY, izba="spalna", minuty=3)
    d.cakaj(60)
    d.stavy[STROP]["zmenene"] = d.teraz
    d = p.Dom(d.profil, d.stavy, d.teraz, moduly=MODULY, sluzby=d.sluzby)
    d.start()
    d.cakaj(120)
    assert d.states(STROP) == "off"
