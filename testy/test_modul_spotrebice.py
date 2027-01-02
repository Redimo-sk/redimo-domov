"""Modul spotrebice: koniec prania z odberu aj zo stavu, čo počká na ráno či na návrat, a vysávač s dôvodom, prečo neupratal."""
from datetime import timedelta

import pytest

from testy import pomoc_moduly as p
from testy.test_moduly_hlas_svetla import hovori, pokazene, zaznelo

PAMAT, BDENIE, KUCHYNA = "sensor.redimo_domov_spotrebice", "sensor.redimo_domov_bdenie", "assist_satellite.vzor_kuchyna"
PRACKA, SUSICKA, UMYVACKA = "sensor.vzor_pracka", "sensor.vzor_susicka", "sensor.vzor_umyvacka"
DVERE, VYSAVAC, KOS, BATERIA = "binary_sensor.vzor_dvere", "vacuum.vzor_vysavac", "binary_sensor.vzor_kos", "sensor.vzor_bateria"
JANA, PETER = "person.vzor_jana", "person.vzor_peter"
SAM = "input_boolean.redimo_domov_spotrebice_vysavac_sam"
MIN, HOD = 60, 3600
VATY = {"unit_of_measurement": "W", "device_class": "power"}
ROLY = {"spotrebice.pracka": PRACKA, "spotrebice.susicka": SUSICKA, "spotrebice.umyvacka": UMYVACKA,
        "spotrebice.pracka_dvere": DVERE, "spotrebice.vysavac": VYSAVAC, "spotrebice.vysavac_kos": KOS}


def profil(*bez, osoby=(JANA, PETER), **polia):
    d = p.vzor()
    ludia = tuple(p.uprav(o, pritomnost=e) for o, e in zip(d.osoby, osoby))
    return p.uprav(d, osoby=ludia, roly={k: v for k, v in ROLY.items() if k not in bez}, **polia)


def vacuum(stav, za=5):
    """Vysávač, ktorý povel splní o chvíľu."""
    return lambda dom, e, data: dom.naplanuj(za, lambda: dom._zmen(e, stav))


class Dom(p.Dom):
    def __init__(self, d=None, stavy=None, sluzby=None, **k):
        d = d or profil()
        jednotky = {e: "idle" for m in d.miestnosti for e in (m.satelit, m.reproduktor) if e}
        zaklad = {**jednotky, "tts.piper": "unknown", "tts.vzor_hlas": "unknown", JANA: "home", PETER: "home", BDENIE: "hore",
                  **{e: {"stav": "0.4", "atributy": VATY} for e in (PRACKA, SUSICKA, UMYVACKA)}, DVERE: "off", KOS: "off",
                  VYSAVAC: {"stav": "docked", "zariadenie": "robot", "atributy": {"supported_features": 8 | 16 | 8192}},
                  BATERIA: {"stav": "95", "zariadenie": "robot", "atributy": {"device_class": "battery"}},
                  "input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00"}
        vysavac = {"vacuum.start": vacuum("cleaning"), "vacuum.stop": vacuum("idle"), "vacuum.pause": vacuum("paused"),
                   "vacuum.return_to_base": vacuum("returning")}
        super().__init__(d, {**zaklad, **(stavy or {})}, moduly=("hlas", "spotrebice"),
                         sluzby={"assist_satellite.announce": hovori(), "tts.speak": hovori(), **vysavac, **(sluzby or {})}, **k)
        self.env.globals.update(as_local=lambda x: x.astimezone(self.teraz.tzinfo))

    def pracuj(self, minut, *co, w=300):
        """Spotrebiče berú prúd, potom stíchnu."""
        for e in co or (PRACKA,):
            self.zmen(e, w)
        self.cakaj(minut * MIN)
        for e in co or (PRACKA,):
            self.zmen(e, 0.4)

    @property
    def povedane(self):
        return [d["message"] for _, d in self.sluzby_volane("assist_satellite.announce") if d["entity_id"] == [KUCHYNA]]

    @property
    def napisane(self):
        return [d["message"] for _, d in self.sluzby_volane("persistent_notification.create")]

    def stav(self, ktory=""):
        return self.povedz("RedimoDomovSpotrebiceStav", **({"ktory": ktory} if ktory else {}))

    def vysavac(self, povel):
        return self.povedz("RedimoDomovSpotrebiceVysavac", povel=povel)

    def povely(self):
        return [s for s, _ in self.sluzby_volane("vacuum.start", "vacuum.stop", "vacuum.pause", "vacuum.return_to_base")]

    def restart(self, sekund, **stavy):
        """Nový beh po `sekund`. Pamäť modulu a pomocníci ostanú, ostatné stavy majú čerstvý čas zmeny."""
        novy = Dom(self.profil, teraz=self.teraz + timedelta(seconds=sekund), sluzby=self.sluzby)
        for e, s in self.stavy.items():
            if not e.startswith("script."):
                novy.stavy[e] = {**s, "zmenene": novy.teraz, **({"stav": stavy[e]} if e in stavy else {})}
        novy.start()
        return novy


# --- koniec prania -----------------------------------------------------------------------------------------------------

def test_pracka_skoncila_raz_a_prestavka_koniec_nie_je():
    dom = Dom()
    dom.pracuj(30)
    dom.cakaj(6 * MIN)                                                       # namáčanie
    dom.pracuj(20)
    for _ in range(4):                                                       # každé tri minúty len na chvíľu pootočí bubnom
        dom.cakaj(3 * MIN + 10)
        dom.zmen(PRACKA, 180)
        dom.cakaj(5)
        dom.zmen(PRACKA, 3)
    dom.cakaj(6 * MIN)
    assert dom.povedane == [] and "ešte pracuje, zatiaľ jednu hodinu a" in dom.stav("pracka")
    dom.cakaj(5 * MIN)
    assert dom.povedane == ["Práčka skončila."] and dom.stav("pracka") == "Práčka skončila o siedmej nula deväť večer."
    dom.zmen(PRACKA, 40)                                                     # rozsvietila sa pri otvorení
    dom.cakaj(MIN)
    dom.zmen(PRACKA, 0.4)
    dom.cakaj(2 * HOD)
    assert dom.povedane[0] == "Práčka skončila." and len([v for v in dom.povedane if "skončila" in v]) == 1
    assert not [s for _, s, _ in dom.volania if s.startswith(("switch.", "homeassistant."))]       # zásuvky sa nedotkne nikdy


def test_kratke_zapnutie_nie_je_pranie():
    dom = Dom()
    dom.pracuj(5)
    dom.cakaj(HOD)
    assert dom.povedane == [] and dom.stav("pracka") == "Práčka nepracuje."


def test_vypadok_zasuvky_nie_je_koniec():
    dom = Dom()
    dom.pracuj(20)
    dom.zmen(PRACKA, "unavailable")
    dom.cakaj(40 * MIN)
    assert dom.povedane == [] and dom.stav("pracka") == "Práčku teraz nevidím."
    dom.pracuj(10)                                                           # vrátila sa a ešte perie
    dom.cakaj(12 * MIN)
    assert dom.povedane == ["Práčka už nepracuje, ale kus času som ju nevidela. Radšej ju skontrolujte."]


def test_restart_pocas_prania():
    dom = Dom()
    dom.zmen(PRACKA, 300)
    dom.cakaj(20 * MIN)
    novy = dom.restart(3 * MIN, **{PRACKA: "unavailable"})
    novy.cakaj(30)
    novy.zmen(PRACKA, 300)
    novy.cakaj(20 * MIN)
    novy.zmen(PRACKA, 0.4)
    novy.cakaj(10 * MIN)
    assert novy.povedane == ["Práčka skončila."]


def test_odstavka_domu_nie_je_pokoj_pracky():
    dom = Dom()
    dom.pracuj(20)
    dom.cakaj(2 * MIN)                                                       # sotva stíchla a dom sa na sedem minút vypol
    novy = dom.restart(7 * MIN)
    novy.cakaj(7 * MIN)
    assert novy.povedane == [] and novy.stav("pracka") == "Práčka ešte pracuje, zatiaľ tridsaťšesť minút."
    novy.cakaj(2 * MIN)
    assert novy.povedane == ["Práčka skončila."]


def test_koniec_v_noci_pocka_kym_je_niekto_hore():
    dom = Dom(teraz=p.TERAZ.replace(hour=23), stavy={BDENIE: "pokoj"})
    dom.pracuj(60)
    dom.cakaj(20 * MIN)
    dom = dom.restart(6 * HOD)
    dom.cakaj(10 * MIN)                                                      # pol siedmej ráno, všetci ešte spia
    assert dom.povedane == [] and dom.napisane == []
    dom.zmen(BDENIE, "hore")
    dom.cakaj(MIN)
    assert dom.povedane == ["Práčka skončila o polnoci."]
    dlho = Dom(teraz=p.TERAZ.replace(hour=23), stavy={BDENIE: "pokoj"})
    dlho.pracuj(60)
    dlho.cakaj(20 * MIN)
    dlho = dlho.restart(8 * HOD)
    dlho.cakaj(38 * MIN)
    assert dlho.povedane == []
    dlho.cakaj(3 * MIN)                                                      # o deviatej už nečaká
    assert dlho.povedane == ["Práčka skončila o polnoci."]


def test_dva_spotrebice_naraz_jednou_vetou():
    dom = Dom()
    dom.pracuj(40, PRACKA, SUSICKA)
    dom.cakaj(20 * MIN)
    assert dom.povedane == ["Sušička skončila.", "Práčka skončila."]         # sušička má kratší pokoj
    spolu = Dom(stavy={"input_number.redimo_domov_spotrebice_pokoj_susicka": "8"})
    spolu.pracuj(40, PRACKA, SUSICKA)
    spolu.cakaj(20 * MIN)
    assert spolu.povedane == ["Práčka a sušička skončili."]


def test_prazdny_dom_pocka_na_navrat():
    dom = Dom()
    dom.zmen(PRACKA, 300)
    dom.zmen(JANA, "not_home"), dom.zmen(PETER, "not_home")
    dom.pracuj(30)
    dom.cakaj(3 * HOD)
    assert dom.povedane == [] and dom.napisane == []
    dom.zmen(JANA, "home")
    dom.cakaj(MIN)
    assert dom.povedane == []                                                # vo dverách by to nepočula
    dom.cakaj(2 * MIN)
    assert dom.povedane == ["Práčka skončila o pol siedmej večer."]


@pytest.mark.parametrize("otvori, pripomenie", [(False, True), (True, False)])
def test_po_hodine_jedna_pripomienka_ked_ju_nikto_neotvoril(otvori, pripomenie):
    dom = Dom()
    dom.pracuj(40)
    dom.cakaj(15 * MIN)
    if otvori:
        dom.zmen(DVERE, "on")
        dom.cakaj(MIN)
        dom.zmen(DVERE, "off")
    dom.cakaj(4 * HOD - 30 * MIN)
    assert dom.povedane == ["Práčka skončila."] + ["Práčka je hotová a ešte ju nikto neotvoril."] * pripomenie


def test_bez_snimaca_dveri_a_po_restarte_nic_netvrdi():
    dom = Dom(profil("spotrebice.pracka_dvere"))
    dom.pracuj(40)
    dom.cakaj(2 * HOD)
    assert dom.povedane == ["Práčka skončila."]
    dom = Dom()
    dom.pracuj(40)
    dom.cakaj(15 * MIN)
    novy = dom.restart(10 * MIN)                                             # medzitým ju mohol niekto otvoriť
    novy.cakaj(2 * HOD)
    assert novy.povedane == []


@pytest.mark.parametrize("snimac, slova", [
    ("sensor.vzor_pracka", ["delayedstart", "run", "pause", "run", "finished"]),
    ("sensor.vzor_pracka", ["detecting", "running", "rinsing", "spinning", "end", "power_off"]),
    ("sensor.vzor_pracka", ["programmed", "in_use", "Program ended"]),
    ("sensor.vzor_pracka", ["stop", "run", "stop"]), ("binary_sensor.vzor_pracka", ["off", "on", "off"])])
def test_koniec_zo_stavu_spotrebica(snimac, slova):
    d = profil()
    dom = Dom(p.uprav(d, roly={**d.roly, "spotrebice.pracka": snimac}), {snimac: slova[0]})
    dom.cakaj(2 * MIN)
    for slovo in slova[1:]:
        dom.zmen(snimac, slovo)
        dom.cakaj(15 * MIN)
    assert dom.povedane == ["Práčka skončila."]


def test_vypnute_hlasenia_a_co_nevie():
    dom = Dom()
    assert dom.povedz("RedimoDomovSpotrebiceHlasit", zapnut="nie") == "Dobre, o konci prania už hovoriť nebudem."
    dom.pracuj(40)
    dom.cakaj(20 * MIN)
    assert dom.povedz("RedimoDomovSpotrebiceHlasit", zapnut="ano") == "Dobre, poviem, keď spotrebič skončí."
    dom.cakaj(HOD)
    assert dom.povedane == []                                                # starý koniec už neprekvapí
    prazdny = p.Dom(p.chudobna(), moduly=("hlas", "spotrebice"))
    assert prazdny.povedz("RedimoDomovSpotrebiceStav") == "O žiadnom spotrebiči zatiaľ neviem."
    assert prazdny.povedz("RedimoDomovSpotrebiceStav", ktory="pracka").startswith("O práčke nič neviem")
    assert dom.stav() == "Práčka skončila o šiestej štyridsať večer. Sušička nepracuje. Umývačka nepracuje."


def test_sprava_o_konci_sa_nestrati_nech_skonci_chybou_hociktory_povel():
    def dej():
        dom = Dom()
        dom.pracuj(40)
        dom.cakaj(20 * MIN)
        return dom

    def slub(dom, povel):
        assert len(dom.povedane) <= 1 and (zaznelo(dom) or dom.napisane), "nikto sa to nedozvedel"
    p.kazdy_povel(dej, slub)
    mlci = Dom(sluzby={"assist_satellite.announce": pokazene, "tts.speak": pokazene})
    mlci.pracuj(40)
    mlci.cakaj(30 * MIN)
    assert mlci.napisane == ["Práčka skončila."]


# --- vysávač ------------------------------------------------------------------------------------------------------------

def test_povely_vysavaca():
    dom = Dom()
    assert dom.vysavac("vysavaj") == "Vysávač ide upratovať." and dom.vysavac("vysavaj") == "Vysávač už upratuje."
    assert dom.vysavac("domov") == "Vysávač ide na nabíjačku."
    dom.zmen(VYSAVAC, "docked")
    assert dom.vysavac("domov") == "Vysávač je na nabíjačke." and dom.vysavac("zastav") == "Vysávač stojí."
    dom.vysavac("vysavaj")
    assert dom.vysavac("zastav") == "Vysávač stojí."
    assert dom.povely() == ["vacuum.start", "vacuum.return_to_base", "vacuum.start", "vacuum.stop"]
    slabsi = Dom(stavy={VYSAVAC: {"stav": "cleaning", "atributy": {"supported_features": 4 | 8192}}})
    slabsi.vysavac("zastav")
    assert slabsi.povely() == ["vacuum.pause"]


@pytest.mark.parametrize("stavy, veta", [
    ({}, "Vysávač sa nerozbehol."), ({KOS: "on"}, "Vysávač sa nerozbehol, má plný kôš."),
    ({BATERIA: {"stav": "9", "zariadenie": "robot", "atributy": {"device_class": "battery"}}},
     "Vysávač sa nerozbehol, má slabú batériu."),
    ({VYSAVAC: "error"}, "Vysávač hlási poruchu, pozrite sa naň."), ({VYSAVAC: "unavailable"}, "Vysávač neodpovedá")])
def test_nerozbehnuty_vysavac_povie_preco(stavy, veta):
    dom = Dom(stavy=stavy, sluzby={"vacuum.start": lambda dom, e, data: None})
    assert dom.vysavac("vysavaj").startswith(veta)


def odchod(dom):
    for e in (JANA, PETER):
        dom.zmen(e, "not_home")


def test_upratuje_ked_nikto_nie_je_doma_raz_za_den():
    dom = Dom(teraz=p.TERAZ.replace(hour=8), stavy={SAM: "on"})
    odchod(dom)
    dom.cakaj(55 * MIN)
    assert dom.povely() == []                                                # najskôr o deviatej
    dom.cakaj(10 * MIN)
    assert dom.povely() == ["vacuum.start"]
    dom.cakaj(HOD)
    dom.zmen(VYSAVAC, "docked")
    dom.cakaj(3 * HOD)
    assert dom.povely() == ["vacuum.start"]                                  # druhý raz v ten istý deň nie
    zajtra = dom.restart(19 * HOD)
    zajtra.cakaj(HOD)
    assert zajtra.povely() == ["vacuum.start"]
    assert Dom(teraz=p.TERAZ.replace(hour=8)).stav("vysavac") == (
        "Vysávač dnes neupratoval. Sama ho pošlem, len keď to zapnete na stránke Domov.")


def test_bez_suhlasu_a_bez_znalosti_ludi_sam_neupratuje():
    rano = p.TERAZ.replace(hour=9)
    for dom in (Dom(teraz=rano), Dom(profil(osoby=(JANA, PETER, None)), {SAM: "on"}, teraz=rano),
                Dom(stavy={SAM: "on", PETER: "unavailable"}, teraz=rano)):
        dom.zmen(JANA, "not_home")
        if dom.states(PETER) == "home" and dom.states(SAM) == "off":
            dom.zmen(PETER, "not_home")
        dom.cakaj(2 * HOD)
        assert dom.povely() == []
    nevie = Dom(profil(osoby=(JANA, PETER, None)), {SAM: "on"}, teraz=p.TERAZ.replace(hour=12))
    assert nevie.stav("vysavac") == "Vysávač dnes neupratoval. Neviem o každom, či je doma, preto ho sama neposielam."


def test_kto_sa_vrati_toho_hluk_neruci_a_dovod_sa_povie():
    dom = Dom(teraz=p.TERAZ.replace(hour=10), stavy={SAM: "on"})
    assert "bol stále niekto doma" in dom.stav("vysavac")
    odchod(dom)
    dom.cakaj(20 * MIN)
    assert dom.stav("vysavac") == "Vysávač práve upratuje."
    dom.cakaj(2 * MIN)
    dom.zmen(JANA, "home")
    dom.cakaj(10)
    assert dom.povely() == ["vacuum.start", "vacuum.return_to_base"]
    assert dom.stav("vysavac") == "Vysávač dnes začal, ale prišli ste domov, preto som ho poslala na nabíjačku."


def test_vysavac_ktory_pustil_clovek_navrat_nezastavi():
    dom = Dom(teraz=p.TERAZ.replace(hour=10), stavy={SAM: "on"})
    dom.vysavac("vysavaj")
    odchod(dom)
    dom.cakaj(30 * MIN)
    dom.zmen(JANA, "home")
    dom.cakaj(MIN)
    assert dom.povely() == ["vacuum.start"]
    dom.zmen(VYSAVAC, "docked")
    assert dom.stav("vysavac") == "Vysávač dnes upratoval, začal o desiatej dopoludnia."


def test_co_clovek_zastavil_to_dom_v_ten_den_nepusti():
    dom = Dom(teraz=p.TERAZ.replace(hour=10), stavy={SAM: "on"})
    dom.vysavac("domov")
    odchod(dom)
    dom.cakaj(HOD)
    assert "vacuum.start" not in dom.povely()
    assert dom.stav("vysavac") == "Vysávač dnes neupratal, lebo ho niekto zastavil."


@pytest.mark.parametrize("stavy, sluzby, veta", [
    ({BATERIA: {"stav": "20", "zariadenie": "robot", "atributy": {"device_class": "battery"}}}, {}, "mal slabú batériu"),
    ({KOS: "on"}, {}, "má plný kôš"), ({}, {"vacuum.start": lambda *_: None}, "nerozbehol sa")])
def test_preco_sam_neupratal(stavy, sluzby, veta):
    dom = Dom(teraz=p.TERAZ.replace(hour=10), stavy={SAM: "on", **stavy}, sluzby=sluzby)
    odchod(dom)
    dom.cakaj(2 * HOD)
    assert veta in dom.stav("vysavac") and len(dom.povely()) == (1 if sluzby else 0)
    if BATERIA in stavy:
        dom.zmen(BATERIA, "80")                                              # nabil sa, skúsi to ešte raz
        dom.cakaj(10 * MIN)
        assert dom.povely() == ["vacuum.start"]
    if sluzby:                                                               # po návrate to povie aj sám
        dom.zmen(JANA, "home")
        dom.cakaj(5 * MIN)
        assert dom.povedane == ["Vysávač som poslala upratovať, ale nerozbehol sa."]


def test_porucha_a_plny_kos_raz_a_bez_snimaca_kosa_funguje():
    dom = Dom(teraz=p.TERAZ.replace(hour=10))
    dom.zmen(VYSAVAC, "error")
    dom.cakaj(HOD)
    assert dom.povedane == ["Vysávač sa zastavil a hlási poruchu, pozrite sa naň."]
    dom.zmen(VYSAVAC, "docked")
    dom.zmen(KOS, "on")
    dom.cakaj(HOD)
    assert dom.povedane[1:] == ["Vysávač má plný kôš."]
    dom.zmen(KOS, "off"), dom.cakaj(5 * MIN), dom.zmen(KOS, "on"), dom.cakaj(5 * MIN)
    assert len(dom.povedane) == 3
    assert dom.povedz("RedimoDomovSpotrebiceVysavacHlasit", zapnut="nie").startswith("Dobre, na vysávač už upozorňovať nebudem.")
    dom.zmen(KOS, "off"), dom.cakaj(5 * MIN), dom.zmen(KOS, "on"), dom.cakaj(5 * MIN)
    dom.povedz("RedimoDomovSpotrebiceVysavacHlasit", zapnut="ano")
    dom.cakaj(5 * MIN)
    assert len(dom.povedane) == 3
    bez = Dom(profil("spotrebice.vysavac_kos", "spotrebice.pracka", "spotrebice.susicka", "spotrebice.umyvacka"))
    assert bez.vysavac("vysavaj") == "Vysávač ide upratovať."
    bez.cakaj(HOD)
    assert bez.povedane == []


def test_pri_plyne_sa_vysavac_nerozbehne_po_odchode_ani_na_povel():
    plyn = "binary_sensor.vzor_plyn"
    dom = Dom(teraz=p.TERAZ.replace(hour=10), stavy={SAM: "on", plyn: {"stav": "on", "atributy": {"device_class": "gas"}}})
    odchod(dom)
    dom.cakaj(20 * MIN)
    assert "plynu" in dom.vysavac("vysavaj")
    assert not dom.povely()
