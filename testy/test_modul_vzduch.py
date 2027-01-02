"""Modul vzduch: ventilátor podľa vlhkosti so stropom, čistička v noci potichu, odpoveď z merania a jedno vyvetranie za deň."""
from datetime import timedelta

import pytest

from testy import pomoc_moduly as p
from testy.test_moduly_hlas_svetla import hovori, pokazene, zaznelo

BDENIE, KUCHYNA = "sensor.redimo_domov_bdenie", "assist_satellite.vzor_kuchyna"
VETRAK, SPINAC = "fan.vzor_vetrak", "switch.vzor_zasuvka"
VLHKO, VLHKO2, CO2, PRACH = "sensor.vzor_vlhkost", "sensor.vzor_vlhkost_spalna", "sensor.vzor_co2", "sensor.vzor_prach"
CISTICKA, OKNO, POCASIE = "fan.vzor_cisticka", "binary_sensor.vzor_okno", "weather.vzor_domov"
JANA, PETER = "person.vzor_jana", "person.vzor_peter"
MIN, HOD = 60, 3600
VON = "sensor.vzor_vonkajsi_prach"
ROLY = {"vzduch.prach_vonku": VON, "vzduch.ventilator_kupelna": VETRAK, "vzduch.cisticky": (CISTICKA,), "pocasie.domov": POCASIE}


def profil(*bez, **roly):
    d = p.vzor()
    ludia = tuple(p.uprav(o, pritomnost=e) for o, e in zip(d.osoby, (JANA, PETER)))
    return p.uprav(d, osoby=ludia, roly={k: v for k, v in {**ROLY, **roly}.items() if k not in bez})


def snimac(hodnota, druh, izba, **k):
    """Snímač, ktorý sa stále hlási. Kto má mlčať, dostane čas zmeny."""
    zivy = {} if "zmenene" in k else {"ohlasene": p.TERAZ + timedelta(days=3)}
    return {"stav": hodnota, "oblast": f"vzor_{izba}", "atributy": {"device_class": druh}, **zivy, **k}


def vykon(dom, e, data):
    dom._zmen(e, "on", {**dom.stavy[e]["atributy"], "percentage": data["percentage"], "preset_mode": None})


def rezim(dom, e, data):
    dom._zmen(e, "on", {**dom.stavy[e]["atributy"], "preset_mode": data["preset_mode"], "percentage": 10})


def zapni(dom, e, data):
    (vykon if "percentage" in data else rezim if "preset_mode" in data else lambda d, e, _: d._zmen(e, "on"))(dom, e, data)


class Dom(p.Dom):
    def __init__(self, d=None, stavy=None, sluzby=None, **k):
        d = d or profil()
        jednotky = {e: "idle" for m in d.miestnosti for e in (m.satelit, m.reproduktor) if e}
        zaklad = {**jednotky, "tts.piper": "unknown", "tts.vzor_hlas": "unknown", JANA: "home", PETER: "home", BDENIE: "hore",
                  VETRAK: {"stav": "off", "oblast": "vzor_kupelna"}, VLHKO: snimac(50, "humidity", "kupelna"),
                  CISTICKA: {"stav": "off", "oblast": "vzor_spalna", "atributy": {
                      "percentage": 100, "percentage_step": 25, "preset_mode": None, "preset_modes": []}},
                  VON: snimac(12, "pm25", "zahrada"),
                  POCASIE: {"stav": "cloudy", "zmenene": k.get("teraz", p.TERAZ),
                            "atributy": {"temperature": 3, "humidity": 80, "wind_gust_speed": 12}},
                  "input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00"}
        super().__init__(d, {**zaklad, **(stavy or {})}, moduly=("hlas", "vzduch"),
                         sluzby={"assist_satellite.announce": hovori(), "tts.speak": hovori(), "fan.set_percentage": vykon,
                                 "fan.set_preset_mode": rezim, "fan.turn_on": zapni, **(sluzby or {})}, **k)
        self.env.globals.update(as_local=lambda x: x.astimezone(self.teraz.tzinfo))

    def vlhkost(self, *hodnoty, krok=2 * MIN, e=VLHKO):
        """Vlhkomer postupne nameria tieto hodnoty."""
        for h in hodnoty:
            self.zmen(e, h)
            self.cakaj(krok)

    def povely(self, *e):
        """Čo dom poslal ventilátoru: (kedy v minútach, zapnúť alebo vypnúť)."""
        return [(round(t / 60), s.rpartition("_")[2]) for t, s, d in self.volania
                if s.startswith("homeassistant.turn_") and d["entity_id"] == [(e or (VETRAK,))[0]]]

    def cistenie(self):
        """Čo na čističke nastavil dom sám."""
        povely = self.sluzby_volane("fan.set_percentage", "fan.set_preset_mode")
        return [d.get("preset_mode") or d["percentage"] for _, d in povely]

    @property
    def povedane(self):
        return [d["message"] for _, d in self.sluzby_volane("assist_satellite.announce") if d["entity_id"] == [KUCHYNA]]

    @property
    def napisane(self):
        return [d["message"] for _, d in self.sluzby_volane("persistent_notification.create")]

    def stav(self, izba="", **k):
        return self.povedz("RedimoDomovVzduchStav", **({"izba": izba} if izba else {}), **k)

    def restart(self, sekund, **stavy):
        """Nový beh po `sekund`. Pamäť modulu a pomocníci ostanú, ostatné stavy majú čerstvý čas zmeny."""
        novy = Dom(self.profil, teraz=self.teraz + timedelta(seconds=sekund), sluzby=self.sluzby)
        for e, s in self.stavy.items():
            if not e.startswith("script."):
                novy.stavy[e] = {**s, "zmenene": novy.teraz, **({"stav": stavy[e]} if e in stavy else {})}
        novy.start()
        return novy


# --- ventilátor ----------------------------------------------------------------------------------------------------------

def test_ventilator_ide_pri_vlhku_a_kolisanie_okolo_hranice_ho_neprepina():
    dom = Dom()
    dom.vlhkost(60, 64, 64.9)
    assert dom.povely() == []
    dom.vlhkost(66)
    assert dom.povely() == [(7, "on")]
    dom.vlhkost(78, 64, 66, 63, 65, 58, 55.5)                                # kolíše, ale ešte nevyschlo
    assert dom.povely() == [(7, "on")]
    dom.vlhkost(54)
    assert dom.povely() == [(7, "on"), (23, "off")] and dom.povedane == dom.napisane == []


def test_najdlhsi_beh_a_novy_az_pri_novom_naraste():
    dom = Dom()
    dom.vlhkost(72)
    dom.cakaj(3 * HOD)
    assert dom.povely() == [(1, "on"), (61, "off")]                          # vonku prší, nižšie to nepôjde
    dom.vlhkost(76, 79)
    assert dom.povely()[2:] == []
    dom.vlhkost(80)                                                          # niekto sa sprchuje
    assert [x for _, x in dom.povely()[2:]] == ["on"]
    dom.vlhkost(50)
    dom.vlhkost(66)
    assert [x for _, x in dom.povely()[2:]] == ["on", "off", "on"]


def test_ked_vlhkomer_stichne_ventilator_skonci():
    dom = Dom()
    dom.vlhkost(75)
    dom.vlhkost("unavailable", krok=10 * MIN)
    assert dom.povely() == [(1, "on"), (8, "off")]
    dom.cakaj(HOD)
    assert len(dom.povely()) == 2                                            # naslepo sa znova nezapne
    stare = Dom(stavy={VLHKO: snimac(90, "humidity", "kupelna", zmenene=p.TERAZ - timedelta(hours=5))})
    stare.cakaj(10 * MIN)
    assert stare.povely() == [] and stare.stav("kupelna") == "V kúpeľni nemám čím vzduch zmerať."


@pytest.mark.parametrize("prvy, druhy", [("off", []), ("on", [])])
def test_co_prepol_clovek_plati_dve_hodiny(prvy, druhy):
    dom = Dom()
    if prvy == "off":                                                        # vypol ho uprostred odsávania
        dom.vlhkost(80)
        dom.zmen(VETRAK, "off")
        dom.cakaj(118 * MIN)
        assert dom.povely() == [(1, "on")]
        dom.cakaj(5 * MIN)
        assert [x for _, x in dom.povely()] == ["on", "on"]
    else:                                                                    # zapol si ho, hoci vlhko nie je
        dom.zmen(VETRAK, "on")
        dom.cakaj(118 * MIN)
        assert dom.povely() == []
        dom.cakaj(5 * MIN)
        assert [x for _, x in dom.povely()] == ["off"]


def test_restart_uprostred_behu_dodrzi_strop_a_nie_je_clovek():
    dom = Dom()
    dom.vlhkost(80, krok=20 * MIN)
    novy = dom.restart(5 * MIN)
    novy.cakaj(30 * MIN)
    assert novy.povely() == []
    novy.cakaj(10 * MIN)
    assert [x for _, x in novy.povely()] == ["off"]                          # hodina od začiatku, nie od reštartu
    vypadok = dom.restart(5 * MIN, **{VETRAK: "off"})                        # výpadok prúdu ho vypol
    vypadok.cakaj(2 * MIN)
    assert [x for _, x in vypadok.povely()] == ["on"]
    dom.zmen(VETRAK, "unavailable"), dom.cakaj(MIN), dom.zmen(VETRAK, "off"), dom.cakaj(2 * MIN)
    assert [x for _, x in dom.povely()] == ["on", "on"]


def test_ked_dom_spi_odsava_najviac_dvadsat_minut_a_rano_dokonci():
    dom = Dom(teraz=p.TERAZ.replace(hour=23), stavy={BDENIE: "pokoj"})
    dom.vlhkost(75, krok=HOD)
    assert dom.povely() == [(1, "on"), (21, "off")]
    dom.zmen("input_datetime.redimo_domov_noc_do", "23:59:59")
    dom.zmen(BDENIE, "hore")
    dom.zmen("input_datetime.redimo_domov_noc_od", "23:59:00")
    dom.cakaj(3 * MIN)
    assert [x for _, x in dom.povely()] == ["on", "off", "on"]
    hore = Dom(teraz=p.TERAZ.replace(hour=23))                               # kým je niekto hore, platí celý čas
    hore.vlhkost(75, krok=50 * MIN)
    assert hore.povely() == [(1, "on")]


def test_neposlusny_ventilator_skusa_po_piatich_minutach():
    dom = Dom(sluzby={"homeassistant.turn_on": lambda *_: None})
    dom.vlhkost(80, krok=12 * MIN)
    assert dom.povely() == [(1, "on"), (6, "on"), (11, "on")]
    assert len(dom.napisane) == 1 and "nezapol" in dom.napisane[0]


def test_zasuvky_s_neznamym_spotrebicom_sa_nedotkne():
    dom = Dom(profil("vzduch.ventilator_kupelna", "vzduch.cisticky"), {SPINAC: {"stav": "off", "oblast": "vzor_kupelna"}})
    dom.vlhkost(95, krok=HOD)
    assert not [s for _, s, _ in dom.volania if s.startswith(("homeassistant.", "switch.", "fan."))]
    assert "input_boolean.redimo_domov_vzduch_odsavat" not in dom.stavy
    spinac = Dom(profil(**{"vzduch.ventilator_kupelna": SPINAC}), {SPINAC: {"stav": "off", "oblast": "vzor_kupelna"}})
    spinac.vlhkost(80)                                                       # túto človek určil
    assert [x for _, x in spinac.povely(SPINAC)] == ["on"]


def test_vypnuta_volba_ventilator_dotoci_a_dalej_nezapina():
    dom = Dom()
    dom.vlhkost(80)
    assert dom.povedz("RedimoDomovVzduchSam", co="ventilator", zapnut="nie") == "Dobre, ventilátor sama zapínať nebudem."
    dom.cakaj(HOD)
    assert [x for _, x in dom.povely()] == ["on", "off"]
    assert dom.povedz("RedimoDomovVzduchOdsavanie", zapnut="ano") == "Odsávam v kúpeľni."
    dom.cakaj(3 * HOD)
    assert dom.states(VETRAK) == "on"                                        # zapol si ho sám


# --- veta o odsávaní -----------------------------------------------------------------------------------------------------

def test_odsavanie_hlasom():
    dom = Dom()

    def povedz(**k):
        return dom.povedz("RedimoDomovVzduchOdsavanie", **k)
    assert povedz(zapnut="ano", preferred_area_id="vzor_kuchyna") == "Odsávam v kúpeľni."
    assert povedz(zapnut="nie") == "Ventilátor v kúpeľni stojí."
    assert povedz(zapnut="ano", izba="kuchyna") == "Odsávať viem v kúpeľni. Povedzte aj miestnosť."
    dva = Dom(profil(**{"vzduch.ventilator_kuchyna": SPINAC}), {SPINAC: {"stav": "off", "oblast": "vzor_kuchyna"}})
    assert dva.povedz("RedimoDomovVzduchOdsavanie", zapnut="ano") == "Odsávať viem v kuchyni a v kúpeľni. Povedzte aj miestnosť."
    assert dva.povedz("RedimoDomovVzduchOdsavanie", zapnut="ano", preferred_area_id="vzor_kuchyna") == "Odsávam v kuchyni."
    hluchy = Dom(sluzby={"homeassistant.turn_on": lambda *_: None})
    assert hluchy.povedz("RedimoDomovVzduchOdsavanie", zapnut="ano") == "Ventilátor v kúpeľni sa nezapol."


# --- čistička ------------------------------------------------------------------------------------------------------------

def noc(**cisticka):
    dom = Dom(teraz=p.TERAZ.replace(hour=23), stavy={BDENIE: "hore"})
    dom._zmen(CISTICKA, "on", {**dom.stavy[CISTICKA]["atributy"], **cisticka})
    dom.cakaj(5 * MIN)
    return dom


@pytest.mark.parametrize("ma, ticho, rano", [
    ({"percentage": 100}, 25, 100), ({"percentage": 25}, None, None),
    ({"percentage": 80, "preset_mode": "auto", "preset_modes": ["auto", "Sleep"]}, "Sleep", "auto"),
    ({"percentage": 75, "preset_modes": ["Night", "Turbo"]}, "Night", 75),
    ({"percentage": 90, "percentage_step": 1}, 20, 90)])
def test_cisticka_je_v_noci_ticha_a_rano_ako_predtym(ma, ticho, rano):
    dom = noc(**ma)
    assert dom.cistenie() == []                                              # kým je niekto hore, nič nemení
    dom.zmen(BDENIE, "pokoj")
    dom.cakaj(10 * MIN)
    assert dom.cistenie() == ([ticho] if ticho else [])
    if ticho in ("Sleep", "Night"):                                          # v režime si výkon mení sama, človek to nebol
        dom._zmen(CISTICKA, "on", {**dom.stavy[CISTICKA]["atributy"], "percentage": 30})
        dom.cakaj(5 * MIN)
    assert dom.stavy["sensor.redimo_domov_vzduch"]["atributy"]["cisticky"][CISTICKA]["clovek"] == 0
    rano_ = dom.restart(7 * HOD, **{BDENIE: "hore"})
    rano_.cakaj(10 * MIN)
    assert rano_.cistenie() == ([rano] if rano else [])
    assert not dom.sluzby_volane("fan.turn_on", "fan.turn_off")


def test_co_na_cisticke_nastavi_clovek_plati_dve_hodiny_aj_v_noci():
    dom = noc()
    dom.zmen(BDENIE, "pokoj")
    dom.cakaj(5 * MIN)
    dom._zmen(CISTICKA, "on", {**dom.stavy[CISTICKA]["atributy"], "percentage": 75})
    dom.cakaj(118 * MIN)
    assert dom.cistenie() == [25]
    dom.cakaj(5 * MIN)
    assert dom.cistenie() == [25, 25]
    hlasom = noc()
    assert hlasom.povedz("RedimoDomovVzduchCisticka", povel="naplno") == "Čistička čistí naplno."
    hlasom.zmen(BDENIE, "pokoj")
    hlasom.cakaj(HOD)
    assert hlasom.cistenie() == [] and hlasom.stavy[CISTICKA]["atributy"]["percentage"] == 100
    vypnute = noc()
    vypnute.povedz("RedimoDomovVzduchSam", co="cisticka", zapnut="nie")
    vypnute.zmen(BDENIE, "pokoj")
    vypnute.cakaj(HOD)
    assert vypnute.cistenie() == []


def test_vykon_cisticky_podla_prachu_bez_skakania():
    dom = Dom(stavy={PRACH: snimac(8, "pm25", "spalna")})
    dom._zmen(CISTICKA, "on", {**dom.stavy[CISTICKA]["atributy"], "percentage": 25})
    dom.cakaj(5 * MIN)
    dom.vlhkost(14, 16, 14, 12, 40, 33, 30, 25, 12, 10, krok=6 * MIN, e=PRACH)
    assert dom.cistenie() == [75, 100, 75, 25]


def test_cisticka_hlasom():
    dom = Dom()

    def povedz(povel):
        return dom.povedz("RedimoDomovVzduchCisticka", povel=povel)
    assert povedz("zapni") == "Čistička čistí vzduch." and povedz("ticho") == "Čistička čistí potichu."
    assert dom.stavy[CISTICKA]["atributy"]["percentage"] == 25 and povedz("vypni") == "Čistička nečistí."
    mlci = Dom(sluzby={"fan.turn_on": lambda *_: None})
    assert mlci.povedz("RedimoDomovVzduchCisticka", povel="zapni") == "Čistička ma neposlúchla."


# --- aký je tu vzduch ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("stavy, izba, veta", [
    ({}, "kupelna", "V kúpeľni je vlhkosť päťdesiat percent, to je v poriadku."),
    ({VLHKO: snimac(71, "humidity", "kupelna"), VETRAK: "on"}, "kupelna",
     "V kúpeľni je vlhkosť sedemdesiatjeden percent, to je veľa. Ventilátor už odsáva."),
    ({VLHKO2: snimac(71, "humidity", "spalna")}, "spalna",
     "V spálni je vlhkosť sedemdesiatjeden percent, to je veľa. Vyvetrajte, prosím, na desať minút."),
    ({VLHKO2: snimac(71, "humidity", "spalna"), POCASIE: {"stav": "rainy", "zmenene": p.TERAZ, "atributy": {"temperature": 22, "humidity": 90}}},
     "spalna", "V spálni je vlhkosť sedemdesiatjeden percent, to je veľa. Vonku nie je dosť suchý vzduch na vyvetranie."),
    ({CO2: snimac(1650, "carbon_dioxide", "spalna"), PRACH: snimac(20, "pm25", "spalna")}, "spalna",
     "V spálni je vzduch vydýchaný. Jemného prachu je viac, než je dobré. Vyvetrajte, prosím, na desať minút."),
    ({VLHKO2: snimac(28, "humidity", "spalna"), CO2: snimac(600, "carbon_dioxide", "spalna")}, "spalna",
     "V spálni je vlhkosť dvadsaťosem percent, to je málo. Vzduch je čerstvý."),
    ({}, "obyvacka", "V obývačke nemám čím vzduch zmerať."),
    ({VLHKO2: snimac(42, "humidity", "spalna")}, "",
     "Vzduch v dome je v poriadku, vlhkosť je od štyridsaťdva do päťdesiat percent."),
    ({VLHKO: snimac(70, "humidity", "kupelna"), CO2: snimac(1100, "carbon_dioxide", "spalna")}, "",
     "V spálni je vydýchaný vzduch a v kúpeľni je vlhko. Vyvetrajte, prosím, na desať minút."),
    ({VLHKO: "unavailable"}, "", "Vzduch nemám čím zmerať, v dome nie je vlhkomer ani snímač kvality vzduchu.")])
def test_aky_je_vzduch(stavy, izba, veta):
    assert Dom(stavy=stavy).stav(izba) == veta


def test_otazka_tu_plati_pre_miestnost_z_ktorej_prisla():
    dom = Dom(stavy={VLHKO2: snimac(44, "humidity", "spalna")})
    assert dom.stav(tu="ano", preferred_area_id="vzor_spalna").startswith("V spálni je vlhkosť štyridsaťštyri percent")
    assert dom.stav(preferred_area_id="vzor_spalna").startswith("Vzduch v dome je v poriadku")
    # Vlhkomer v chladničke o kuchyni nič nehovorí a ten, ktorý určil človek, má prednosť.
    chladnicka = {"sensor.vzor_chladnicka": snimac(4, "temperature", "kuchyna", zariadenie="ch"),
                  "sensor.vzor_chladnicka_vlhkost": snimac(88, "humidity", "kuchyna", zariadenie="ch")}
    dom = Dom(profil(**{"chladenie.chladnicka": ("sensor.vzor_chladnicka",), "vzduch.vlhkost_spalna": ("sensor.vzor_vybrany",)}),
              {**chladnicka, VLHKO2: snimac(80, "humidity", "spalna"), "sensor.vzor_vybrany": snimac(51, "humidity", "spalna")})
    assert dom.stav("kuchyna") == "V kuchyni nemám čím vzduch zmerať." and "päťdesiatjeden" in dom.stav("spalna")


# --- vyvetranie ------------------------------------------------------------------------------------------------------------

VETA = "V spálni je vlhkosť sedemdesiatdva percent. Vyvetrajte, prosím, na desať minút."


def vlhka(**k):
    return Dom(stavy={VLHKO2: snimac(72, "humidity", "spalna"), OKNO: {
        "stav": "off", "oblast": "vzor_spalna", "atributy": {"device_class": "window"}}, **k.pop("stavy", {})}, **k)


def test_vyvetrat_navrhne_raz_za_den_az_po_pol_hodine():
    dom = vlhka()
    dom.cakaj(25 * MIN)
    assert dom.povedane == []
    dom.cakaj(3 * HOD)
    assert dom.povedane == [VETA] and dom.povely() == []
    zajtra = dom.restart(20 * HOD)
    zajtra.cakaj(35 * MIN)
    assert zajtra.povedane == [VETA]


@pytest.mark.parametrize("stavy", [
    {OKNO: {"stav": "on", "oblast": "vzor_spalna", "atributy": {"device_class": "window"}}},
    {POCASIE: {"stav": "rainy", "atributy": {"temperature": 24, "humidity": 95}}},
    {JANA: "not_home", PETER: "not_home"}, {"input_boolean.redimo_domov_ticho": "on"},
    {"input_boolean.redimo_domov_vzduch_vetranie": "off"}])
def test_kde_vetranie_nepomoze_alebo_nema_kto_tam_mlci(stavy):
    dom = vlhka(stavy=stavy)
    dom.cakaj(HOD)
    assert dom.povedane == dom.napisane == []


def test_v_noci_nenavrhuje_a_rano_az_ked_je_niekto_hore():
    dom = vlhka(teraz=p.TERAZ.replace(hour=5), stavy={BDENIE: "pokoj"})
    dom.cakaj(2 * HOD)
    assert dom.povedane == dom.napisane == []
    dom.zmen(BDENIE, "hore")
    dom.cakaj(6 * MIN)
    assert dom.povedane == []
    dom.zmen(POCASIE, "sunny")
    dom.cakaj(2 * HOD)
    assert dom.povedane == [VETA]


def test_s_ventilatorom_vlhkost_nehlasi_a_vydychane_ano():
    dom = Dom(stavy={VLHKO: snimac(90, "humidity", "kupelna"), CO2: snimac(1700, "carbon_dioxide", "kupelna")})
    dom.cakaj(HOD)
    assert dom.povedane == ["V kúpeľni je vydýchaný vzduch. Vyvetrajte, prosím, na desať minút."]


def test_navrh_vyvetrat_sa_nestrati_nech_skonci_chybou_hociktory_povel():
    def dej():
        dom = vlhka()
        dom.cakaj(45 * MIN)
        return dom

    def slub(dom, povel):
        assert len(dom.povedane) <= 1 and (zaznelo(dom) or dom.napisane), "nikto sa to nedozvedel"
    p.kazdy_povel(dej, slub)
    mlci = vlhka(sluzby={"assist_satellite.announce": pokazene, "tts.speak": pokazene})
    mlci.cakaj(HOD)
    assert mlci.napisane == [VETA]


def test_pocasie_a_prach_pri_vetrani():
    dom = vlhka()
    assert "Vyvetrajte" in dom.stav("spalna")
    dom.zmen(POCASIE, "rainy")
    assert "Vyvetrajte" not in dom.stav("spalna")
    dom.zmen(POCASIE, "sunny", wind_gust_speed=40)
    assert "fúka" in dom.stav("spalna")
    dom.zmen(POCASIE, "sunny", wind_gust_speed=12, humidity=None)
    assert "Neviem" in dom.stav("spalna")
    dom.stavy[CO2] = dom._stav(snimac(1700, "carbon_dioxide", "spalna"))
    assert "Vyvetrajte" in dom.stav("spalna")
    dom.zmen(VON, "36")
    assert "krátko" in dom.stav("spalna") and "veľa" in dom.stav("vonku")
    dom.stavy[VON] = dom._stav({"stav": "0", "zmenene": p.TERAZ - timedelta(hours=4)})
    assert "nepoznám" in dom.stav("vonku") and "Vyvetrajte" not in dom.stav("spalna")


def test_prach_internet_len_so_suhlasom():
    d = profil("vzduch.prach_vonku", **{"vzduch.prach_internet": VON})
    assert "nepoznám" in Dom(d).stav("vonku")
    assert "málo" in Dom(p.uprav(d, suhlasy={"ovzdusie": True})).stav("vonku")


def test_nadrz_a_filter_nezmiznu_pri_vypadku():
    n, f = "binary_sensor.vzor_nadrz", "sensor.vzor_filter"
    dom = Dom(profil(**{"vzduch.nadrz": (n,), "vzduch.filter": (f,)}), {n: "on", f: "10"})
    dom.cakaj(600)
    assert len(dom.napisane) == 2
    dom.zmen(n, "unavailable")
    dom.zmen(f, "unknown")
    dom.cakaj(300)
    assert not dom.sluzby_volane("persistent_notification.dismiss")
    dom.zmen(n, "off")
    dom.zmen(f, "100")
    dom.cakaj(300)
    assert {d["notification_id"] for _, d in dom.sluzby_volane("persistent_notification.dismiss")} == {
        "vzduch_binary_sensor_vzor_nadrz", "vzduch_sensor_vzor_filter"}


def test_poplach_pozastavi_odsavanie():
    dom = Dom(stavy={"binary_sensor.vzor_plyn": {"stav": "on", "atributy": {"device_class": "gas"}}})
    dom.vlhkost(80)
    assert not dom.povely()
