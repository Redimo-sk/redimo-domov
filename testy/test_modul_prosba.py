"""Modul prosba: dom poprosí jedného človeka doma, overí výsledok, neotravuje a s dohľadom a spotrebičmi nehovorí to isté dvakrát."""
from copy import deepcopy
from datetime import timedelta

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import TERAZ, uprav, vzor

import prosby

BDENIE, DETI = "sensor.redimo_domov_bdenie", "input_boolean.redimo_domov_prosba_deti"
JANA, PETER, EMA = "device_tracker.vzor_telefon_jana", "device_tracker.vzor_telefon_peter", "person.vzor_ema"
TEL_JANA, TEL_PETER = "notify.vzor_jana", "notify.vzor_peter"
SATELITY = [f"assist_satellite.vzor_{x}" for x in ("obyvacka", "kuchyna", "detska")]
POHYB, BATERIA = "binary_sensor.vzor_pohyb_kuchyna", "sensor.vzor_okno_bateria"
VEC = "dohlad bateria " + BATERIA
PREC = {"stav": "not_home", "zariadenie": "tel_peter"}
MIN, HOD = 60, 3600
VYZVA = " Odpovedzte v aplikácii hotovo, neskôr alebo nejde to."


def profil(*, host=False, **roly):
    """Vzorová domácnosť, v ktorej má každý svoju polohu a dospelí telefón. S host=True je Peter hosť."""
    d = vzor()
    osoby = tuple(uprav(o, pritomnost=o.pritomnost or EMA, rola="host" if host and o.id == "peter" else o.rola) for o in d.osoby)
    return uprav(d, osoby=osoby, roly={"oznamenia.telefony": (TEL_JANA, TEL_PETER), **roly})


def ohlas(dom, entita, data):
    dom._zmen(entita, "responding")
    dom.naplanuj(3, lambda: dom._zmen(entita, "idle"))


def ulozisko(dom):
    dom.rad_prosieb = {}

    def sluzba(dom, entita, data):
        t = int(dom.teraz.timestamp())
        moje = None
        if "kluc" in data and dom.ucet:
            moje = {e for s in dom.states.person if s.attributes.get("user_id") == dom.ucet
                    for e in [s.entity_id, *s.attributes.get("device_trackers", [])]}
        dom.rad_prosieb = prosby.uprav(dom.rad_prosieb, data, moje, t)
        return {"ok": True} if data else dom.rad_prosieb

    dom.odpovede["redimo_domov.prosby"] = sluzba


def v_izbe(dom, osoba=JANA, izba="kuchyna"):
    dom.zmen(osoba, "home", redimo_domov_izba=izba, redimo_domov_izba_cas=int(dom.teraz.timestamp()))


class Dom(p.Dom):
    """Jana a Ema sú doma, Peter podľa stavov. Čo dom povedal alebo napísal, je v spravy."""

    def __init__(self, stavy=None, *, d=None, moduly=("hlas", "prosba"), teraz=TERAZ):
        zaklad = {**dict.fromkeys(SATELITY, "idle"), BDENIE: "hore", EMA: "home",
                  JANA: {"stav": "home", "zariadenie": "tel_jana"}, PETER: {"stav": "home", "zariadenie": "tel_peter"},
                  TEL_JANA: {"stav": "unknown", "zariadenie": "tel_jana"}, TEL_PETER: {"stav": "unknown", "zariadenie": "tel_peter"},
                  POHYB: {"stav": "off", "atributy": {"device_class": "motion"}, "oblast": "vzor_kuchyna"}, BATERIA: "10"}
        super().__init__(d or profil(), {**zaklad, **(stavy or {})}, teraz, moduly=moduly,
                         sluzby={"assist_satellite.announce": ohlas})
        ulozisko(self)
        self.spravy, povodny = [], self._skript

        def zapisuj(entita, data):
            meno = entita.partition(".")[2]
            if meno in ("redimo_domov_povedz", "redimo_domov_napis"):
                self.spravy.append((meno.rsplit("_", 1)[1], dict(data)))
            return povodny(entita, data)
        self._skript = zapisuj

    @property
    def povedane(self):
        return [d["text"] for kto, d in self.spravy if kto == "povedz"]

    @property
    def napisane(self):
        return [d for kto, d in self.spravy if kto == "napis"]

    @property
    def pamat(self):
        return self.rad_prosieb

    def popros(self, vec=VEC, **polia):
        """Udalosť pevného tvaru, akú posiela dohľad."""
        self._udalost("redimo_domov_prosba", {"vec": vec, "co": "vymeniť batériu v zariadení Okno", "miesto": "kuchyna",
                                              "preco": "Batéria je slabá.", "hotovo": {"entita": BATERIA, "nad": 25},
                                              "deti": False, **polia})
        self._bez()

    def odpovedz(self, zamer):
        return self.povedz("RedimoDomovProsba" + zamer)

    def restart(self, sekund):
        """Nový beh Home Assistanta: pamäť a pomocníci ostanú, všetky stavy majú čerstvý čas zmeny."""
        novy = Dom(d=self.profil, teraz=self.teraz + timedelta(seconds=sekund))
        for e, s in self.stavy.items():
            if not e.startswith("script."):
                novy.stavy[e] = {**s, "zmenene": novy.teraz}
        novy.rad_prosieb = deepcopy(self.pamat)
        novy.start()
        return novy


def prihlas(dom, kto):
    """Ďalšie vety prídu z aplikácie, v ktorej je prihlásený tento človek. Účet je vymyslený."""
    dom.ucet = "ucet_" + kto
    dom.stavy["person.vzor_" + kto] = dom._stav({"stav": "home", "atributy": {
        "user_id": dom.ucet, "device_trackers": [{"jana": JANA, "peter": PETER, "ema": EMA}[kto]]}})


def jana_sama(**stavy):
    """Doma je z dospelých len Jana a v kuchyni bol práve pohyb."""
    dom = Dom({PETER: PREC, **stavy})
    dom.zmen(POHYB, "on")
    v_izbe(dom)
    prihlas(dom, "jana")
    return dom


BATERIA_JANE = "Jana, mám prosbu. V kuchyni treba vymeniť batériu v zariadení Okno. Batéria je slabá." + VYZVA


# --- prosba a odpoveď -------------------------------------------------------------------------------------------------

def test_poprosi_jedneho_dospeleho_v_potvrdenej_izbe_a_bez_odpovede_sa_neopakuje():
    dom = jana_sama()
    dom.popros()
    dom.cakaj(MIN)
    assert dom.povedane == [BATERIA_JANE] and [d["miestnost"] for kto, d in dom.spravy if kto == "povedz"] == ["kuchyna"]
    assert not [d for d in dom.napisane if d.get("osoby")]
    dom.cakaj(3 * HOD)
    assert dom.povedane == [BATERIA_JANE] and VEC in dom.pamat["bolo"] and VEC not in dom.pamat["rad"]
    prihlas(dom, "jana")
    assert dom.odpovedz("Dnes") == "Dnes som prosila o toto. Jana: vymeniť batériu v zariadení Okno, bez odpovede."


def test_hotovo_overi_snimacom_a_kym_ho_nevidi_neprosi_nikoho_dalsieho():
    dom = jana_sama()
    dom.popros()
    dom.cakaj(MIN + 5)
    assert dom.odpovedz("Hotovo") == "Ďakujem. Snímač to zatiaľ neukazuje, ešte to sledujem."
    dom.cakaj(10 * MIN)
    assert dom.povedane == [BATERIA_JANE]
    dom.zmen(BATERIA, "100")                                                # snímač sa ozval s novou batériou
    dom.cakaj(MIN)
    prihlas(dom, "jana")
    assert dom.pamat["rad"] == {} and dom.odpovedz("Dnes").endswith("Okno, je to hotové.")


def test_snimac_ukaze_hotovo_skor_nez_to_clovek_povie():
    dom = jana_sama()
    dom.popros()
    dom.cakaj(MIN + 5)
    dom.zmen(BATERIA, "100")
    dom.cakaj(MIN)
    assert dom.odpovedz("Hotovo") == "Ďakujem, už to vidím."
    assert dom.odpovedz("Hotovo") == "Teraz nič nepotrebujem."


def test_neskor_dvakrat_potom_iny_dospely_ale_najviac_tri_prosby_za_den():
    dom = jana_sama()
    dom.popros()
    dom.cakaj(MIN + 5)
    for i in range(2):
        assert dom.odpovedz("Neskor").startswith("Dobre, pripomeniem to o ")
        dom.cakaj(HOD - 30)
        assert len(dom.povedane) == i + 1
        v_izbe(dom)
        dom.cakaj(MIN + 30)
        assert len(dom.povedane) == i + 2
    assert dom.odpovedz("Neskor") == "Dobre, poprosím niekoho iného."
    dom.zmen(PETER, "home")
    dom.cakaj(HOD)
    assert len(dom.povedane) == 3 and not [d for d in dom.napisane if d.get("osoby")]       # tretia prosba dňa už bola
    assert dom.pamat["rad"][VEC]["skusene"] == ["jana"]


def test_tlacidlo_v_telefone_plati_pre_svoju_prosbu_a_len_raz():
    dom = Dom()                                                                           # dvaja dospelí a pohyb nikde
    dom.popros(hotovo={})
    dom.cakaj(MIN)
    (sprava,) = [d for d in dom.napisane if d.get("osoby")]
    assert sprava["osoby"] == ["jana"] and sprava["sukromne"] is True and dom.povedane == []
    assert sprava["text"] == "Jana, mám prosbu. V kuchyni treba vymeniť batériu v zariadení Okno. Batéria je slabá."
    assert [t["title"] for t in sprava["tlacidla"]] == ["Hotovo", "Neskôr", "Nejde to"]
    prihlas(dom, "jana")
    dom._udalost("mobile_app_notification_action", {"action": sprava["tlacidla"][2]["action"]})
    dom.cakaj(5)
    odpoved = [d for d in dom.napisane if d.get("osoby")][-1]
    assert odpoved["text"] == "Dobre, poprosím niekoho iného." and odpoved["osoby"] == ["jana"]
    dom.cakaj(MIN)
    peter = [d for d in dom.napisane if d.get("osoby")][-1]
    assert peter["osoby"] == ["peter"] and peter["text"].startswith("Peter, mám prosbu. V kuchyni treba vymeniť")
    prihlas(dom, "peter")
    hotovo = peter["tlacidla"][0]["action"]
    dom._udalost("mobile_app_notification_action", {"action": hotovo})
    dom.cakaj(5)
    odpoved = [d for d in dom.napisane if d.get("osoby")][-1]
    assert odpoved["text"] == "Ďakujem." and odpoved["osoby"] == ["peter"] and dom.pamat["rad"] == {}
    pocet = len([d for d in dom.napisane if d.get("osoby")])
    dom._udalost("mobile_app_notification_action", {"action": hotovo})                   # staré tlačidlo už nič neurobí
    dom.cakaj(5)
    assert len([d for d in dom.napisane if d.get("osoby")]) == pocet and VEC in dom.pamat["bolo"]


def test_hostovi_ani_hlasovej_jednotke_prosba_z_telefonu_nepatri():
    dom = Dom(d=profil(host=True))                                     # doma je Jana, Ema a hosť Peter, pohyb nikde
    dom.popros(hotovo={})
    dom.cakaj(MIN)
    (sprava,) = [d for d in dom.napisane if d.get("osoby")]
    assert sprava["osoby"] == ["jana"]
    nepovie = "O čo som dnes koho prosila, poviem každému len to jeho, keď sa ma spýta v aplikácii."
    assert dom.odpovedz("Hotovo") == "Odpovedzte tlačidlom pod správou v telefóne."         # kto hovorí, jednotka nevie
    assert dom.odpovedz("Dnes") == nepovie
    prihlas(dom, "peter")
    assert dom.odpovedz("Hotovo") == "Teraz od vás nič nepotrebujem."
    assert dom.odpovedz("Nejde") == "Teraz od vás nič nepotrebujem."
    assert dom.odpovedz("Dnes") == nepovie
    assert VEC in dom.pamat["rad"] and dom.pamat["rad"][VEC]["skusene"] == [] and dom.pamat["teraz"]["komu"] == "jana"
    prihlas(dom, "jana")
    assert dom.odpovedz("Dnes") == "Dnes som prosila o toto. Jana: vymeniť batériu v zariadení Okno, čakám na odpoveď."
    assert dom.odpovedz("Hotovo") == "Ďakujem." and dom.pamat["rad"] == {}


@pytest.mark.parametrize("stav", ["home", "unknown", None])
def test_pred_hostom_ani_pri_neistej_pritomnosti_neprezradi_obsah_v_izbe(stav):
    d = profil(host=True)
    if stav is None:
        d = uprav(d, osoby=tuple(uprav(o, pritomnost=None) if o.rola == "host" else o for o in d.osoby))
    dom = Dom({PETER: stav or "not_home"}, d=d)
    v_izbe(dom)
    dom.popros()
    dom.cakaj(MIN)
    assert not dom.povedane
    (sprava,) = dom.napisane
    assert sprava["sukromne"] and sprava["osoby"] == ["jana"]


def test_stratene_potvrdenie_telefonu_nevyvola_opakovane_spravy(monkeypatch):
    dom = Dom()
    udalost = dom._udalost
    monkeypatch.setattr(dom, "_udalost", lambda meno, data: None if meno == "redimo_domov_prijate" else udalost(meno, data))
    dom.popros()
    dom.cakaj(2 * HOD + 2 * MIN)
    assert len(dom.napisane) == 1 and VEC in dom.pamat["bolo"] and not dom.pamat["rad"]


def test_kto_nema_telefon_ani_pohyb_toho_dom_neprosi_nahlas_v_celom_dome():
    dom = Dom({PETER: PREC, TEL_JANA: {"stav": "unavailable", "zariadenie": "tel_jana"}})
    dom.popros(hotovo={})
    dom.cakaj(10 * MIN)
    assert dom.povedane == [] and not [d for d in dom.napisane if "prosbu" in d["text"]]
    assert VEC in dom.pamat["rad"] and not dom.pamat.get("teraz")                          # počká v rade
    dom.zmen(POHYB, "on")
    dom.cakaj(MIN)
    assert dom.povedane == [] and VEC in dom.pamat["rad"]
    v_izbe(dom)
    dom.cakaj(MIN)
    assert dom.povedane == [BATERIA_JANE]


def test_jedna_prosba_naraz_a_najviac_tri_veci_za_den():
    dom = jana_sama()
    for i in range(5):
        dom.popros(f"skuska vec{i}", co=f"urobiť vec {i}", hotovo={})
    for i in range(3):
        v_izbe(dom)
        dom.cakaj(3 * MIN)
        assert len(dom.povedane) == i + 1 and f"urobiť vec {i}." in dom.povedane[-1]
        assert dom.odpovedz("Hotovo") == "Ďakujem."
    dom.cakaj(3 * HOD)
    assert len(dom.povedane) == 3 and len(dom.pamat["rad"]) == 2                          # ostatné počkajú na zajtra


@pytest.mark.parametrize("stavy, teraz", [
    ({}, TERAZ.replace(hour=23)),                                                         # nočné ticho
    ({"media_player.vzor_tv": {"stav": "on", "atributy": {"device_class": "tv"}}}, TERAZ),  # film
    ({"assist_satellite.vzor_obyvacka": "listening"}, TERAZ),                             # rozhovor s domom
    *[({"media_player.vzor_film": {"stav": stav, "atributy": {"media_content_type": "movie"}}}, TERAZ)
      for stav in ("playing", "paused", "buffering")],
    ({BDENIE: "pokoj"}, TERAZ),                                                            # všetci spia
])
def test_nie_v_noci_pocas_filmu_rozhovoru_ani_ked_vsetci_spia(stavy, teraz):
    dom = Dom({PETER: PREC, **stavy}, teraz=teraz)
    dom.zmen(POHYB, "on")
    dom.popros(hotovo={})
    dom.cakaj(10 * MIN)
    assert dom.povedane == [] and not [d for d in dom.napisane if d.get("osoby")]


def test_dieta_len_drobnosti_ked_to_rodic_povolil_a_hosta_nikdy():
    dom = Dom({JANA: {"stav": "not_home", "zariadenie": "tel_jana"}}, d=profil(host=True))   # doma je hosť Peter a Ema
    dom.zmen(POHYB, "on")
    dom.popros("skuska okno", co="zavrieť okno", preco="", hotovo={}, deti=True)
    dom.popros(hotovo={})
    dom.cakaj(10 * MIN)
    assert dom.povedane == []
    prihlas(dom, "ema")
    v_izbe(dom, EMA)
    dom.zmen(PETER, "not_home")                                  # hosť odišiel, Ema môže počuť prosbu
    dom.zmen(DETI, "on")
    dom.cakaj(MIN + 5)
    assert dom.povedane == ["Ema, mám prosbu. V kuchyni treba zavrieť okno." + VYZVA]
    assert dom.odpovedz("Hotovo") == "Ďakujem."
    dom.cakaj(10 * MIN)
    assert len(dom.povedane) == 1                                                         # batéria nie je pre dieťa


def test_teraz_ma_nepros_odlozi_aj_rozbehnutu_prosbu():
    dom = jana_sama()
    dom.popros()
    dom.cakaj(MIN + 5)
    assert dom.odpovedz("Pauza") == "Dobre, do deviatej nula jeden nikoho o nič prosiť nebudem."
    assert "Do deviatej nula jeden o nič neprosím." in dom.odpovedz("Dnes")
    dom.cakaj(3 * HOD - 30)
    v_izbe(dom)
    assert dom.povedane == [BATERIA_JANE]
    dom.cakaj(10 * MIN)
    prihlas(dom, "jana")
    assert dom.povedane == [BATERIA_JANE] * 2 and "čakám na odpoveď" in dom.odpovedz("Dnes")


def test_po_restarte_sa_prosba_nestrati_ani_nezopakuje():
    dom = jana_sama()
    dom.popros()
    dom.cakaj(MIN + 5)
    novy = dom.restart(5 * MIN)
    novy.cakaj(30 * MIN)
    assert novy.povedane == []
    prihlas(novy, "jana")
    novy.zmen(BATERIA, "100")
    assert novy.odpovedz("Hotovo") == "Ďakujem, už to vidím."


def test_tu_istu_vec_prijme_raz_a_zly_tvar_zahodi():
    dom = Dom()
    dom.popros(hotovo={})
    dom.popros(hotovo={}, co="niečo iné")
    dom.popros("skuska zla entita", hotovo={"entita": "nie entita"})
    dom.popros("skuska bez co", co="", hotovo={})
    dom.popros("skuska zly dovod", preco=5, hotovo={})
    dom.popros("skuska dlhy zoznam", hotovo={"entita": BATERIA, "stav": ["off"] * 13})
    dom.popros("skuska dlhy stav", hotovo={"entita": BATERIA, "stav": ["x" * 81]})
    assert list(dom.pamat["rad"]) == [VEC] and dom.pamat["rad"][VEC]["co"] == "vymeniť batériu v zariadení Okno"


# --- s dohľadom a spotrebičmi ----------------------------------------------------------------------------------------

def test_dohlad_slabu_bateriu_odovzda_prosbe_a_do_spravy_o_udrzbe_ju_neda():
    bateria = {"stav": "10", "oblast": "vzor_kuchyna",
               "atributy": {"device_class": "battery", "unit_of_measurement": "%", "friendly_name": "Okno batéria"}}
    dom = Dom({PETER: PREC, BATERIA: bateria}, moduly=("hlas", "dohlad", "prosba"))
    dom.zmen(POHYB, "on")
    dom.cakaj(20 * MIN)
    assert [d["text"] for d in dom.napisane if "batéria" in d["text"].lower()] == [BATERIA_JANE.removesuffix(VYZVA)]
    assert not dom.povedane


OKNO, DAZD = "binary_sensor.vzor_okno", "binary_sensor.vzor_dazd"
OKNO_V_DAZDI = {DAZD: "on", OKNO: {"stav": "on", "atributy": {"device_class": "window"}, "oblast": "vzor_kuchyna"}}


def test_dohlad_okno_v_dazdi_povie_jednemu_cez_prosbu_a_nenapise_to_iste():
    dom = Dom({PETER: PREC, **OKNO_V_DAZDI}, d=profil(**{"pocasie.dazd": (DAZD,)}), moduly=("hlas", "dohlad", "prosba"))
    dom.zmen(POHYB, "on")
    dom.cakaj(10 * MIN)
    assert not dom.povedane
    assert [d["text"] for d in dom.napisane if d.get("osoby")] == ["Jana, mám prosbu. V kuchyni treba zavrieť okno. Prší."]
    prihlas(dom, "jana")
    dom.cakaj(10 * MIN)
    assert not [d for d in dom.napisane if "otvorené okno" in d["text"]]
    dom.zmen(OKNO, "off")
    dom.cakaj(MIN)
    assert dom.odpovedz("Hotovo") == "Ďakujem, už to vidím."


MRAZAK = "sensor.vzor_mrazak"


def test_mraznicku_odovzdanu_prosbe_napise_do_telefonov_ked_vsetci_odidu():
    """Výhrada: Prosba vec prijala a potom všetci odišli. Prosba nikoho neosloví, správa do telefónov preto nesmie chýbať."""
    mrazak = {"stav": "-5", "oblast": "vzor_kuchyna",
              "atributy": {"device_class": "temperature", "unit_of_measurement": "°C", "friendly_name": "Mraznička"}}
    dom = Dom({PETER: PREC, MRAZAK: mrazak}, d=profil(**{"chladenie.mraznicka": (MRAZAK,)}),
              moduly=("hlas", "dohlad", "prosba"))
    dom.cakaj(35 * MIN)
    assert [v for v in dom.pamat["rad"] if v.startswith("dohlad mraznicka ")]          # doma je Jana, rieši to Prosba
    assert not [d for d in dom.napisane if d["text"].startswith("Mraznička")] and not dom.povedane
    dom.zmen(JANA, "not_home")
    dom.zmen(EMA, "not_home")
    dom.cakaj(2 * MIN)
    assert [d["text"] for d in dom.napisane if d["text"].startswith("Mraznička")] == [
        "Mraznička v kuchyni je už vyše pol hodiny príliš teplá, ukazuje mínus päť stupňov."]


PRACKA, DVERE = "sensor.vzor_pracka", "binary_sensor.vzor_dvere_pracky"


def s_prackou():
    """Jana je doma sama a práčka s dvierkami so snímačom práve stojí."""
    roly = {"spotrebice.pracka": PRACKA, "spotrebice.pracka_dvere": DVERE}
    stavy = {PETER: PREC, PRACKA: {"stav": "0.4", "atributy": {"unit_of_measurement": "W", "device_class": "power"}},
             DVERE: {"stav": "off", "oblast": "vzor_kuchyna"}}
    return Dom(stavy, d=profil(**roly), moduly=("hlas", "spotrebice", "prosba"))


def test_spotrebice_nevybratu_bielizen_nechaju_na_prosbu():
    dom = s_prackou()
    dom.zmen(POHYB, "on")
    dom.zmen(PRACKA, 300)
    dom.cakaj(30 * MIN)
    dom.zmen(PRACKA, 0.4)
    dom.cakaj(2 * HOD)
    assert dom.povedane == ["Práčka skončila."]
    assert [d["text"] for d in dom.napisane if d.get("osoby")] == [
        "Jana, mám prosbu. V kuchyni treba vybrať bielizeň z práčky. Práčka je hotová a ešte ju nikto neotvoril."]
    prihlas(dom, "jana")
    dom.zmen(DVERE, "on")
    dom.cakaj(MIN)
    assert dom.odpovedz("Hotovo") == "Ďakujem, už to vidím."


def test_pri_plnom_rade_spotrebice_prosbu_nestratia_a_poslu_ju_neskor():
    dom = s_prackou()
    for i in range(20):
        dom.popros(f"skuska vec{i}", co=f"urobiť vec {i}", hotovo={})
    prihlas(dom, "jana")
    assert dom.odpovedz("Pauza").startswith("Dobre, do ")                               # rad sa medzitým sám neuvoľní
    dom.zmen(PRACKA, 300)
    dom.cakaj(30 * MIN)
    dom.zmen(PRACKA, 0.4)
    dom.cakaj(90 * MIN)
    assert len(dom.pamat["rad"]) == 20 and not [v for v in dom.pamat["rad"] if v.startswith("spotrebice ")]
    dom.pamat["rad"].pop("skuska vec19")           # jedna vec sa vybavila
    dom.cakaj(2 * MIN)
    assert [v for v in dom.pamat["rad"] if v.startswith("spotrebice pracka ")]


def test_okno_ktore_nikto_nezavrel_pripomenie_sprava_o_udrzbe():
    dom = Dom(OKNO_V_DAZDI, d=profil(host=True, **{"pocasie.dazd": (DAZD,)}), moduly=("hlas", "dohlad", "prosba"))
    dom.zmen(POHYB, "on")                                                                 # Jana je jediná dospelá
    dom.cakaj(5 * MIN)
    assert not dom.povedane
    assert [d["text"] for d in dom.napisane if d.get("osoby")] == ["Jana, mám prosbu. V kuchyni treba zavrieť okno. Prší."]
    prihlas(dom, "jana")
    assert dom.odpovedz("Nejde") == "Dobre, nechám to na dennú údržbu."
    dom.cakaj(15 * MIN)                                                                   # správa o údržbe ide o 18:15
    (udrzba,) = [d for d in dom.napisane if "Ešte treba: zavrieť okno." in d["text"]]
    assert udrzba["sukromne"] and udrzba["osoby"] == ["jana"]


@pytest.mark.parametrize("kto", [None, "peter"])
def test_cudzi_neodlozi_ani_neuzavrie_aktivnu_prosbu(kto):
    dom = Dom({PETER: PREC}, d=profil(host=True))
    dom.popros()
    dom.cakaj(MIN)
    if kto:
        prihlas(dom, kto)
    pred = deepcopy(dom.pamat)
    dom.odpovedz("Pauza")
    assert dom.pamat == pred
    dom.zmen(BATERIA, "100")
    dom.cakaj(MIN)
    pred = deepcopy(dom.pamat)
    dom.odpovedz("Hotovo")
    assert dom.pamat == pred and dom.pamat["teraz"]["hotove"]


def test_sukromny_rad_a_historia_nepatria_do_stavov_ani_cudziemu_uctu():
    dom = jana_sama()
    dom.popros()
    dom.cakaj(MIN + 5)
    assert "sensor.redimo_domov_prosba" not in dom.stavy
    assert "vymeniť batériu" not in str(dom.stavy)
    moje = prosby.pohlad(dom.pamat, {JANA})
    assert moje["rad"][VEC] and moje["dnes"][moje["teraz"]["kluc"]]["komu"] == "jana"
    cudzie = prosby.pohlad(dom.pamat, {PETER})
    assert not any(cudzie[k] for k in ("rad", "dnes", "teraz"))
    with pytest.raises(ValueError):
        prosby.uprav(dom.pamat, {"teraz": {}, "kluc": moje["teraz"]["kluc"]}, {PETER}, 0)
    with pytest.raises(ValueError):
        prosby.uprav(dom.pamat, {"teraz": {}, "kluc": "ina"}, {JANA}, 0)


@pytest.mark.parametrize("vek", [None, 91, -120])
def test_anonymny_pohyb_ani_neplatny_cas_izby_neprezradia_prosbu(vek):
    dom = Dom({PETER: PREC})
    dom.zmen(POHYB, "on")
    if vek is not None:
        dom.zmen(JANA, "home", redimo_domov_izba="kuchyna", redimo_domov_izba_cas=TERAZ.timestamp() - vek)
    dom.popros()
    dom.cakaj(MIN)
    assert not dom.povedane and dom.napisane[0]["osoby"] == ["jana"] and dom.napisane[0]["sukromne"]


@pytest.mark.parametrize("plny", [False, True])
def test_vyvoz_odpadu_potvrdenie_presneho_vyskytu_alebo_povodna_pripomienka(plny):
    from testy.test_modul_pamat import Dom as Pamat, cas, spi_do, termin

    dom = Pamat(cas(12, 14), moduly=("hlas", "pamat", "prosba"))
    ulozisko(dom)
    if plny:
        dom.rad_prosieb["rad"] = {f"ina {i}": {"od": dom.teraz.timestamp(), "co": "iná vec"} for i in range(20)}
    termin(dom, "vývoz plastu", "d14||", den="streda")
    uid = dom.ulohy[0]["uid"]
    spi_do(dom, cas(12, 15, 17, 58))
    dom.cakaj(3 * MIN)
    vec = f"pamat odpad {uid} 2026-12-16"
    assert [d["vec"] for _, e, d in dom.volania if e == "event.redimo_domov_prosba"] == [vec]
    assert (vec in dom.rad_prosieb["rad"]) is not plny
    assert dom.povedal == dom.napisal == (["Pripomínam na zajtra: vývoz plastu."] if plny else [])
