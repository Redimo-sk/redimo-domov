"""Modul kamery: osoba vonku, snímka na požiadanie, výpadok a mazanie vo virtuálnom čase. Najviac sa skúša, čo sa stať nesmie:
obraz komu nepatrí, stará snímka ako nová a ovládanie kamery hlasom."""
import dataclasses
from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import km
from triedenie import NEISTE
from triedenie import Dom as Triedenie

PASMO = ZoneInfo("Europe/Bratislava")
NOC, DEN = datetime(2026, 1, 14, 23, 30, tzinfo=PASMO), datetime(2026, 1, 14, 14, 0, tzinfo=PASMO)
DVOR, BRANA, DVERE = "binary_sensor.vzor_dvor_osoba", "binary_sensor.vzor_brana_osoba", "binary_sensor.vzor_vchod"
KAM_DVOR, KAM_BRANA = "camera.vzor_dvor", "camera.vzor_brana"
JANA, PETER, EMA = (f"device_tracker.vzor_{x}" for x in ("jana", "peter", "ema"))
T_JANA, T_PETER, T_EMA = "notify.vzor_jana", "notify.mobile_app_telefon_peter", "notify.vzor_ema"
PAMAT, NAHLAS = "sensor.redimo_domov_kamery", "input_boolean.redimo_domov_kamery_nahlas_noc"
PRIECINOK, PRAZDNY = "/media/redimo_domov/kamery/", "znak Home Assistanta"


def profil(roly=None, tyka=False, telefony=(T_JANA, T_PETER, T_EMA), osoby=()):
    """Vzorová domácnosť s dvorom, dvomi kamerami a telefónom každého člena: Jana je vlastník, Peter dospelý, Ema dieťa."""
    d = p.vzor()
    dvor = p.uprav(d.miestnosti[2], id="dvor", nazov="Dvor", kde="na dvore", kam="do dvora", oblast_ha="vzor_dvor")
    ludia = tuple(p.uprav(o, pritomnost=t) for o, t in zip(d.osoby, (JANA, PETER, EMA))) + tuple(osoby)
    zaklad = {"kamery.zoznam": (KAM_DVOR, KAM_BRANA), "kamery.osoba_dvor": (DVOR,), "kamery.osoby": (BRANA,),
              "dvere.vchod": (DVERE,), "oznamenia.telefony": telefony}
    zaklad.update(roly or {})
    return p.uprav(d, miestnosti=(*d.miestnosti, dvor), osoby=ludia, roly={k: v for k, v in zaklad.items() if v},
                   asistentka=p.uprav(d.asistentka, oslovovanie="tykanie" if tyka else "vykanie"),
                   moduly={**d.moduly, "kamery": True})


def vec(stav, meno=None, zariadenie=None, oblast=None, **atributy):
    atributy.update({"friendly_name": meno} if meno else {})
    return {"stav": stav, "zariadenie": zariadenie, "oblast": oblast, "atributy": atributy}


class Dom(p.Dom):
    """Dopĺňa súbory so snímkami, odpoveď Home Assistanta na vlastnej adrese a telefóny: čo na obrázku naozaj uvidia."""

    def __init__(self, teraz=NOC, *, d=None, moduly=("hlas", "kamery"), doma="home", ucet=None, **stavy):
        self.subory, self.adresa, self.nema, self.telefony = {}, 200, set(), []
        zaklad = {
            **{t: vec(doma, zariadenie=z) for t, z in ((JANA, "Telefón Jana"), (PETER, "Telefón Peter"), (EMA, "Telefón Ema"))},
            T_JANA: vec("unknown", zariadenie="Telefón Jana"), T_EMA: vec("unknown", zariadenie="Telefón Ema"),
            **{f"person.vzor_{m}": vec("home", user_id=f"ucet-{m}", device_trackers=[t])
               for m, t in (("jana", JANA), ("peter", PETER), ("ema", EMA))},
            KAM_DVOR: vec("idle", "Dvor", "Kamera na dvore"), KAM_BRANA: vec("streaming", "Kamera Brána", "Kamera pri bráne"),
            DVOR: vec("off", "Dvor osoba", "Kamera na dvore"), BRANA: vec("off", "Brána osoba", "Kamera pri bráne"),
            "image.redimo_domov_kamery_prazdny_obrazok": "2026-01-14T00:00:00", DVERE: "off",
            "assist_satellite.vzor_obyvacka": "idle",
            "input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00"}
        zaklad.update({k.replace("__", "."): v for k, v in stavy.items()})
        sluzby = {"image.snapshot": lambda dom, e, data: self.subory.update({data["filename"]: PRAZDNY}),
                  "camera.snapshot": self._kamera, "assist_satellite.announce": self._ohlas}
        super().__init__(d or profil(), zaklad, teraz, moduly=moduly, sluzby=sluzby)
        self.env.globals.update(as_local=lambda x: x.astimezone(PASMO), context=SimpleNamespace(user_id=ucet))

    def _akcia(self, k, premenne):
        if k["action"] == "rest_command.redimo_domov_kamery_dostupnost":
            premenne[k["response_variable"]] = {"status": self.adresa}
            return
        yield from super()._akcia(k, premenne)

    def _kamera(self, dom, entita, data):
        if entita in self.nema:
            return                                         # Home Assistant vtedy súbor nezmení a nič nepovie
        if entita in self.pokazene:
            raise p.ChybaSluzby("kamera neodpovedá")
        self.subory[data["filename"]] = (entita, self.teraz)

    def _ohlas(self, dom, entita, data):
        dom._zmen(entita, "responding")
        dom.naplanuj(4, lambda: dom._zmen(entita, "idle"))

    def _sluzba(self, sluzba, entity, data):
        super()._sluzba(sluzba, entity, data)
        if sluzba.startswith(("notify.", "persistent_notification.")):
            obraz = data.get("data", {}).get("image", "")
            assert not obraz or obraz.startswith("/media/local/redimo_domov/kamery/")
            for kam in entity or [sluzba]:
                self.telefony.append((kam, data["message"], obraz and self.subory[obraz.replace("/media/local/", "/media/")]))

    def restart(self, sekund=60):
        """Home Assistant chvíľu nebeží: behy zmiznú, pamäť ostane a všetky zmeny stavov sú čerstvé."""
        self._behy, self._planovane, self._drzi = [], [], {}
        self.teraz += timedelta(seconds=sekund)
        for s in self.stavy.values():
            s["zmenene"] = self.teraz
        self.start()

    def vidi(self, snimac=DVOR, ako_dlho=10):
        self.zmen(snimac, "on")
        self.cakaj(ako_dlho)

    def spravy(self):
        return [t for _, t, _ in self.telefony]

    def obrazy(self):
        """Kto dostal obrázok a z ktorej kamery."""
        return {(kam, o[0] if o != PRAZDNY else o) for kam, _, o in self.telefony if o}

    def nahlas(self):
        return [unquote(d.get("message") or d["media_id"]) for s, d in self.sluzby_volane("assist_satellite.announce")]

    def kto(self, miesto=""):
        return self.povedz("RedimoDomovKameryKto", miesto=miesto)

    def posli(self, miesto=""):
        veta = self.povedz("RedimoDomovKameryPosli", miesto=miesto)
        self.cakaj(1)
        return veta


# --- osoba vonku --------------------------------------------------------------------------------

def test_osoba_v_noci_pride_s_miestom_a_obraz_len_dospelym():
    h = Dom()
    h.vidi(ako_dlho=9)
    h.zmen(DVOR, "off")
    h.cakaj(300)
    assert not h.telefony                                                # menej než desať sekúnd je okoloidúci alebo omyl
    h.vidi()
    assert h.spravy() == ["Vidím niekoho na dvore."] * 3 and not h.nahlas()
    assert h.obrazy() == {("notify.mobile_app_telefon_jana", KAM_DVOR), (T_PETER, KAM_DVOR)}      # Ema je dieťa
    h.vidi(BRANA)
    assert h.spravy()[3:] == ["Vidím niekoho na kamere Brána."] * 3


@pytest.mark.parametrize("teraz, stavy, sprava", [
    (DEN, {}, None), (DEN, {"doma": "not_home"}, "Vidím niekoho na dvore. Doma nikto nie je."),
    (DEN, {"input_boolean__redimo_domov_odchod_prec": "on"}, "Vidím niekoho na dvore. Doma nikto nie je."),
    (DEN, {"doma": "unavailable"}, None), (NOC.replace(hour=5, minute=59), {}, "Vidím niekoho na dvore."),
    (NOC.replace(hour=6, minute=0), {}, None),
], ids=["cez-den", "prazdny-dom", "odchod", "nevie-kto-je-doma", "koniec-noci", "rano"])
def test_kedy_osobu_hlasi(teraz, stavy, sprava):
    h = Dom(teraz, moduly=("hlas", "odchod", "kamery"), **stavy)
    h.vidi()
    assert {t for t in h.spravy() if t.startswith("Vidím")} == ({sprava} if sprava else set())


@pytest.mark.parametrize("pred, hlasi", [(100, False), (150, True)])
def test_obyvatel_ktory_prave_vysiel_nie_je_zlodej(pred, hlasi):
    h = Dom()
    h.zmen(DVERE, "on")
    h.zmen(DVERE, "off")
    h.cakaj(pred)
    h.vidi()
    assert bool(h.telefony) is hlasi


def test_obyvatel_ktory_ostal_vonku_dlhsie_je_stale_obyvatel():
    """Snímač preblikáva a dvere sa otvorili už dávno, no je to stále ten istý človek."""
    h = Dom()
    h.zmen(DVERE, "on")
    for _ in range(8):
        h.vidi(ako_dlho=50)
        h.zmen(DVOR, "off")
        h.cakaj(40)
    assert not h.telefony


def test_jedno_miesto_raz_za_desat_minut_aj_s_dvomi_snimacmi():
    druhy = "binary_sensor.vzor_dvor_pohyb_osoby"
    h = Dom(d=profil({"kamery.osoba_dvor": (DVOR, druhy)}), **{druhy.replace(".", "__"): "off"})
    h._zmen(DVOR, "on")
    h.vidi(druhy)
    assert len(h.spravy()) == 3
    for s in (DVOR, druhy):
        h.zmen(s, "off")
    h.cakaj(8 * 60)
    h.vidi()
    assert len(h.spravy()) == 3
    h.zmen(DVOR, "off")
    h.cakaj(120)
    h.vidi()
    assert len(h.spravy()) == 6


@pytest.mark.parametrize("stavy, nahlas", [
    ({}, False), ({NAHLAS: "on"}, True), ({NAHLAS: "on", "input_boolean.redimo_domov_ticho": "on"}, False),
    ({NAHLAS: "on", "doma": "not_home"}, False)], ids=["predvolene", "zapnute", "tichy-rezim", "nikto-doma"])
def test_nahlas_v_noci_len_ked_to_domacnost_zapla(stavy, nahlas):
    h = Dom(**{k.replace(".", "__"): v for k, v in stavy.items()})
    h.vidi()
    h.cakaj(5)
    assert bool(h.nahlas()) is nahlas and all("Vidím niekoho na dvore." in v for v in h.nahlas()) and len(h.spravy()) == 3


def test_bez_snimacov_osob_nic_nehlasi_a_povie_to():
    h = Dom(d=profil({"kamery.osoba_dvor": (), "kamery.osoby": ()}))
    h.vidi(ako_dlho=600)
    assert not h.telefony and h.kto() == "Neviem, nemám snímač, ktorý rozpozná osobu."
    assert NAHLAS not in h.stavy


# --- obraz: pravda a stará snímka ---------------------------------------------------------------

@pytest.mark.parametrize("porucha", ["nedostupna", "spadla", "adresa"])
def test_ked_kamera_obraz_neda_sprava_pride_a_povie_to(porucha):
    h = Dom()
    h.subory[PRIECINOK + "vzor_dvor_osoba.jpg"] = (KAM_DVOR, NOC - timedelta(hours=5))
    if porucha == "nedostupna":
        h.zmen(KAM_DVOR, "unavailable")
    elif porucha == "spadla":
        h.pokazene.add(KAM_DVOR)
    else:
        h.adresa = 502
    h.vidi()
    assert h.spravy() == ["Vidím niekoho na dvore. Kamera obraz nedala."] * 3 and not h.obrazy()


def test_kamera_ktora_mlci_nikdy_neposle_staru_snimku():
    """Home Assistant pri takej kamere nepovie chybu a súbor nechá tak. Telefón uvidí prázdny obrázok, nie včerajší dvor."""
    h = Dom(ucet="ucet-jana")
    for druh in ("osoba", "ziadost"):
        h.subory[PRIECINOK + f"vzor_dvor_{druh}.jpg"] = (KAM_DVOR, NOC - timedelta(hours=5))
    h.nema.add(KAM_DVOR)
    h.vidi()
    assert h.obrazy() == {("notify.mobile_app_telefon_jana", PRAZDNY), (T_PETER, PRAZDNY)}
    h.telefony.clear()
    h.cakaj(1)                                                          # správa má číslo podľa času
    h.posli("dvor")
    assert h.telefony == [("notify.mobile_app_telefon_jana",
                           "Kamera Dvor. Ak je na obrázku len znak Home Assistanta, kamera obraz nedala.", PRAZDNY)]


# --- kto bol vonku ------------------------------------------------------------------------------

def test_kto_bol_vonku_z_poslednych_24_hodin_aj_cez_polnoc():
    h = Dom(NOC.replace(hour=20, minute=0))
    h.start()
    h.cakaj(60)
    assert h.kto() == "Teraz nikoho nevidím. Sledovať som začala dnes o ôsmej večer, odvtedy som nikoho nevidela."
    h.vidi(ako_dlho=30 * 60 - 60)
    assert h.kto() == "Práve teraz vidím niekoho na dvore." and h.kto("brana").startswith("Teraz nikoho nevidím.")
    h.zmen(DVOR, "off")
    assert h.kto() == "Teraz nikoho nevidím. Naposledy dnes o pol deviatej večer na dvore."
    h.cakaj(4 * 3600)
    h.vidi(BRANA)
    h.zmen(BRANA, "off")
    assert h.kto("dvor") == "Teraz nikoho nevidím. Naposledy včera o pol deviatej večer na dvore."
    assert "dnes o pol jednej" in h.kto() and h.kto().endswith("v noci na kamere Brána.")
    h.cakaj(20 * 3600)
    assert "Ani za posledných dvadsaťštyri hodín som nikoho nevidela." in h.kto("na dvore")
    assert h.kto("brána").endswith("na kamere Brána.") and h.kto("vonku") == h.kto()
    assert h.kto("terasa") == "Na tom mieste nemám snímač, ktorý rozpozná osobu."


def test_snimac_ktory_mlci_prizna():
    h = Dom(**{BRANA.replace(".", "__"): vec("unavailable", zariadenie="Kamera pri bráne")})
    h.start()
    assert h.kto().endswith("Neodpovedá mi snímač na kamere Brána.")
    assert h.kto("brana").startswith("Teraz to neviem, snímače osôb mi neodpovedajú.") and "Nikoho" not in h.kto("brana")


# --- reštart ------------------------------------------------------------------------------------

@pytest.mark.parametrize("ohlasena", [False, True])
def test_restart_uprostred_navstevy_osobu_ohlasi_prave_raz(ohlasena):
    h = Dom()
    h.vidi(ako_dlho=20 if ohlasena else 5)
    bolo = len(h.spravy())
    h.restart()
    h.cakaj(59)
    assert len(h.spravy()) == bolo
    h.cakaj(60)
    assert len(h.spravy()) == 3 and h.kto() == "Práve teraz vidím niekoho na dvore."


def test_kto_odisiel_pocas_vypadku_uz_vonku_nie_je_a_dom_netvrdi_viac_nez_vie():
    h = Dom()
    h.cakaj(26 * 3600)
    h.vidi()
    h._zmen(DVOR, "off")
    h.stavy[PAMAT]["atributy"]["navstevy"] = {DVOR: [[int(h.teraz.timestamp()) - 9, 0]]}
    h.restart(3600)
    assert h.kto().startswith("Teraz nikoho nevidím. Naposledy včera o") or "Naposledy dnes o" in h.kto()
    assert "Sledovať som začala" in h.kto("brana")                       # hodinu nevidel nič, celý deň preto sľúbiť nesmie


# --- snímka na požiadanie -----------------------------------------------------------------------

JANE, PETROVI = ("notify.mobile_app_telefon_jana", KAM_DVOR), (T_PETER, KAM_DVOR)


@pytest.mark.parametrize("ucet, kto, komu", [
    ("ucet-peter", "do vášho telefónu", PETROVI), (None, "správcovi domácnosti", JANE),
    ("ucet-ema", "správcovi domácnosti", JANE), ("ucet-cudzi", "správcovi domácnosti", JANE)],
    ids=["dospely", "hlasova-jednotka", "dieta", "cudzi"])
def test_snimku_dostane_kto_sa_pytal_inak_vlastnik(ucet, kto, komu):
    h = Dom(DEN, ucet=ucet)
    assert h.posli("dvor").startswith("Obraz z kamery Dvor posielam ") and h.obrazy() == {komu}
    assert len(h.telefony) == 1 and kto in h.posli("dvor")


def test_host_obraz_nedostane_ani_ked_ma_telefon_v_oznamoch():
    host = p.uprav(p.vzor().osoby[1], id="hosto", rola="host", pritomnost="device_tracker.vzor_host")
    d = profil(telefony=(T_JANA, "notify.vzor_host"), osoby=(host,))
    h = Dom(d=d, ucet="ucet-host", notify__vzor_host=vec("unknown", zariadenie="Telefón hosťa"),
            device_tracker__vzor_host=vec("home", zariadenie="Telefón hosťa"),
            person__vzor_host=vec("home", user_id="ucet-host", device_trackers=["device_tracker.vzor_host"]))
    h.posli("dvor")
    h.vidi()
    # Udalosť so žiadosťou vie poslať aj aplikácia v jeho telefóne. Kto nemá právo, tomu obraz nepríde ani tak.
    h._udalost("redimo_domov_kamery_ziadost", {"kamera": KAM_DVOR, "meno": "Dvor", "osoby": ["hosto", "ema"]})
    h.cakaj(5)
    assert h.obrazy() == {JANE} and ("notify.vzor_host", "Vidím niekoho na dvore.", "") in h.telefony


@pytest.mark.parametrize("telefony", [(), (T_EMA,), ("notify.neznamy",)], ids=["ziadny", "len-dieta", "nevie-ci-je"])
def test_bez_telefonu_vlastnika_obraz_nejde_nikam(telefony):
    h = Dom(d=profil(telefony=telefony), notify__neznamy=vec("unknown", zariadenie="Neznámy telefón"))
    assert h.posli("dvor") == "Obraz smiem poslať len do telefónu správcu domácnosti a ten nepoznám."
    assert not h.telefony and not h.sluzby_volane("camera.snapshot")
    h.vidi()
    assert h.spravy() == ["Vidím niekoho na dvore. Obraz nemám komu poslať."] and not h.obrazy()
    assert not h.sluzby_volane("camera.snapshot")                        # snímka, ktorú nemá kto dostať, ani nevznikne


def test_vyber_kamery_a_co_ked_nejde():
    h = Dom(ucet="ucet-jana")
    assert h.posli() == "Povedzte, z ktorej kamery. Mám kamery Dvor a Brána." and not h.telefony
    assert h.posli("garaz") == "Takú kameru nemám. Mám kamery Dvor a Brána."
    assert h.posli("brana") == "Obraz z kamery Brána posielam do vášho telefónu." and {k for _, k in h.obrazy()} == {KAM_BRANA}
    h.zmen(KAM_DVOR, "unavailable")
    assert h.posli("dvor") == "Kamera Dvor teraz nedáva obraz."
    h.pokazene.add(KAM_BRANA)
    h.posli("brana")
    assert h.telefony[-1] == ("notify.vzor_jana", "Kamera Brána mi obraz nedala, snímku nemám.", "")
    jedna = Dom(d=profil({"kamery.zoznam": (KAM_DVOR,)}, tyka=True), ucet="ucet-jana")
    assert jedna.posli() == "Obraz z kamery Dvor posielam do tvojho telefónu." and jedna.obrazy() == {JANE}


def test_kto_je_pri_dverach_su_len_miesta_vonku():
    """„Kto je v kuchyni“ sa pýta na ľudí doma, aj keď je v kuchyni kamera. Dvor, ktorý je v profile miestnosťou, má svoje id."""
    vety = p.vypln(profil({"kamery.osoba_kuchyna": (BRANA,)}), "kamery")[1]
    zoznamy = {z: {v["in"]: v["out"] for v in vety["lists"]["redimo_domov_kamery_" + z]["values"]} for z in ("von", "kamera")}
    assert zoznamy["von"]["pri dverách"] == "dvere" and zoznamy["von"]["na dvore"] == "dvor" and "v kuchyni" not in zoznamy["von"]
    assert zoznamy["kamera"]["v kuchyni"] == "kuchyna" == zoznamy["kamera"]["kuchyňa"] and zoznamy["kamera"]["pri bráne"] == "brana"


# --- výpadok kamery -----------------------------------------------------------------------------

def test_vypadnuta_kamera_sa_ohlasi_raz_a_vynechana_nikdy():
    h = Dom(DEN, d=profil({"kamery.nehlasit": (KAM_BRANA,)}))
    h.zmen(KAM_DVOR, "unavailable")
    h.zmen(KAM_BRANA, "unavailable")
    h.cakaj(59 * 60)
    assert not h.telefony
    h.restart()                                                          # po reštarte sa hodina neráta odznova
    h.cakaj(15 * 60)
    assert h.spravy() == ["Kamera Dvor už viac než hodinu nedáva obraz."] * 3
    h.cakaj(48 * 3600)
    assert len(h.spravy()) == 3
    h.zmen(KAM_DVOR, "idle")
    h.cakaj(20 * 60)
    h.zmen(KAM_DVOR, "unavailable")
    h.cakaj(80 * 60)
    assert len(h.spravy()) == 6


def test_dve_kamery_naraz_su_jedna_sprava_a_preblikavajuca_najviac_raz_za_den():
    h = Dom(DEN)
    h.zmen(KAM_DVOR, "unavailable")
    h.zmen(KAM_BRANA, "unavailable")
    for _ in range(6):
        h.cakaj(80 * 60)
        h.zmen(KAM_DVOR, "idle")
        h.cakaj(15 * 60)
        h.zmen(KAM_DVOR, "unavailable")
    assert h.spravy() == ["Kamery Dvor a Brána už viac než hodinu nedávajú obraz."] * 3


# --- mazanie snímok -----------------------------------------------------------------------------

def test_snimka_neostane_dlhsie_nez_den_ani_ked_bol_dom_vypnuty():
    h = Dom(ucet="ucet-jana")
    h.vidi()
    h.posli("brana")
    h.cakaj(23 * 3600)
    assert {type(o) for o in h.subory.values()} == {tuple, str} and h.subory[PRIECINOK + "vzor_dvor_osoba.jpg"][0] == KAM_DVOR
    h.adresa = 502                                                       # neprepísaná snímka sa nesmie zapísať ako prepísaná
    h.cakaj(40 * 60)
    assert h.subory[PRIECINOK + "vzor_dvor_osoba.jpg"][0] == KAM_DVOR
    h.adresa = 200
    h.cakaj(30 * 60)
    assert set(h.subory.values()) == {PRAZDNY} and all(s.startswith(PRIECINOK) for s in h.subory)
    h.posli("dvor")
    h.restart(30 * 3600)
    h.cakaj(1)
    assert set(h.subory.values()) == {PRAZDNY}


def test_snimky_z_cias_ked_bol_modul_vypnuty_sa_prepisu():
    h = Dom(DEN)
    h.subory[PRIECINOK + "vzor_brana_ziadost.jpg"] = (KAM_BRANA, DEN - timedelta(days=30))
    h.cakaj(30 * 60)
    assert set(h.subory.values()) == {PRAZDNY} and len(h.sluzby_volane("image.snapshot")) == 4
    h.cakaj(24 * 3600)
    assert len(h.sluzby_volane("image.snapshot")) == 4                   # prázdny súbor sa neprepisuje stále dokola


# --- chyba, ktorú continue_on_error nezachytí ---------------------------------------------------

@pytest.mark.parametrize("dvere", ["osoba", "ziadost"])
def test_sprava_pride_a_povie_pravdu_nech_skonci_chybou_hociktory_povel(dvere):
    """O osobe vonku sa dozvie každý telefón, ktorý ide, aj bez snímky. Kto o snímku požiadal, dozvie sa, že nie je."""
    def dej():
        h = Dom(ucet="ucet-jana", **{NAHLAS.replace(".", "__"): "on"})
        for meno in ("vzor_dvor_osoba.jpg", "vzor_dvor_ziadost.jpg"):
            h.subory[PRIECINOK + meno] = (KAM_DVOR, NOC - timedelta(hours=5))
        if dvere == "osoba":
            h.vidi(ako_dlho=60)
        else:
            h.posli("dvor")
            h.cakaj(30)
        return h

    def slub(h, povel):
        sluzba, komu = povel or ("", None)
        prislo = {k.replace("mobile_app_telefon_jana", "vzor_jana") for k, *_ in h.telefony}
        # Jane, ktorej neprišiel obrázok, príde aspoň text. Petrov telefón iný spôsob nemá.
        komu_ide = {T_JANA, T_PETER, T_EMA} if dvere == "osoba" else set() if "notify" in sluzba else {T_JANA}
        assert sluzba.endswith("napis") or prislo >= komu_ide - {sluzba, komu}, prislo
        assert dvere != "osoba" or sluzba.endswith(("povedz", "announce")) or h.nahlas(), "nezaznelo"
        obrazy = {o for _, _, o in h.telefony if o}
        assert not [o for o in obrazy if o != PRAZDNY and o[1] < NOC], "stará snímka ako nová"
        if sluzba in ("rest_command.redimo_domov_kamery_dostupnost", "image.snapshot", "camera.snapshot"):
            assert not obrazy and all("nedala" in t for t in h.spravy()), h.spravy()
    p.kazdy_povel(dej, slub)


@pytest.mark.parametrize("co", ["osoba", "vypadok"])
def test_sprava_ktora_neodisla_sa_skusi_znova_a_pride_raz(co):
    """Osoba vonku ani kamera bez obrazu neplatia za ohlásené, kým sa správa naozaj nezačala posielať."""
    h = Dom(NOC if co == "osoba" else DEN)
    h.spadne = frozenset({("script.redimo_domov_napis", None)})
    if co == "osoba":
        h.vidi(ako_dlho=60)
        h.zmen(DVOR, "off")
        h.cakaj(60)
    else:
        h.zmen(KAM_DVOR, "unavailable")
        h.cakaj(80 * 60)
    assert not h.telefony
    h.spadne = frozenset()
    h.cakaj(70 if co == "osoba" else 11 * 60)
    text = "Vidím niekoho na dvore." if co == "osoba" else "Kamera Dvor už viac než hodinu nedáva obraz."
    assert h.spravy() == [text] * 3
    h.cakaj(30 * 60)
    assert len(h.telefony) == 3


def test_jeden_subor_ktory_sa_neda_prepisat_nenecha_ostatne_snimky_dlhsie_nez_den():
    def prepis(h, e, data):
        if data["filename"].endswith("vzor_dvor_osoba.jpg") and h.teraz > NOC + timedelta(hours=1):          # prvý v zozname
            raise p.ChybaSkriptu("súbor sa nedá zapísať")
        h.subory[data["filename"]] = PRAZDNY
    h = Dom(ucet="ucet-jana")
    h.sluzby["image.snapshot"] = prepis
    h.vidi()
    h.vidi(BRANA)
    h.posli("dvor")
    h.cakaj(24 * 3600)
    assert {s.rpartition("/")[2] for s, o in h.subory.items() if o != PRAZDNY} == {"vzor_dvor_osoba.jpg"}


# --- hlas a AI ----------------------------------------------------------------------------------

def akcie(x):
    if isinstance(x, dict):
        yield from [x] if "action" in x else []
    for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
        yield from akcie(v)


def test_kameru_modul_len_foti_a_hlas_na_nu_nedosiahne():
    d = profil()
    balik, vety = p.vypln(d, "kamery")
    sluzby = [(a["action"], a.get("data") or {}) for a in akcie(balik) if isinstance(a["action"], str)]
    ovlada = {s for s, _ in sluzby if s.partition(".")[0] in ("camera", "switch", "homeassistant", "image")}
    assert ovlada == {"camera.snapshot", "image.snapshot"}
    assert {u["filename"] for s, u in sluzby if s.endswith(".snapshot")} == {PRIECINOK + "{{ subor }}"}
    assert not [s for z in vety["intents"].values() for x in z["data"] for s in x["sentences"] if "vypni" in s or "zapni" in s]
    # Tak to vidí strážca: kamera a jej skript sú citlivé, veta nič neovláda a AI má jediný skript, ktorý sa jej smie ponúknuť.
    skripty = {f"script.{k}": v for m in ("hlas", "kamery") for k, v in p.vypln(d, m)[0]["script"].items()}
    stavy = [{"entity_id": e, "attributes": {"friendly_name": (skripty.get(e) or {}).get("alias", "Dvor")}}
             for e in (KAM_DVOR, *skripty)]
    dom = Triedenie([], {}, [], stavy, {}, skripty)
    assert dom.druhy[KAM_DVOR] == {"kamery": True} and dom.druhy["script.redimo_domov_kamery_snimka"]["kamery"]
    assert dom.druhy["script.redimo_domov_vonku_kto"] == {}
    for zamer in balik["intent_script"].values():
        assert not set(dom.co_ovladaju(zamer["action"])) - {NEISTE}
    # Detekcia a nahrávanie sú vypínače na prístroji kamery. Aj vedľa jej svetla, ktoré hlasu patrí.
    na_kamere = [{"entity_id": e, "device_id": "k"}
                 for e in (KAM_DVOR, "switch.vzor_dvor_detect", "button.vzor_dvor_restart", "light.vzor_dvor")]
    druhy = Triedenie(na_kamere, {}, [{"id": "k"}], [{"entity_id": x["entity_id"]} for x in na_kamere], {}).druhy
    assert {e for e, d in druhy.items() if "kamery" in d} == {x["entity_id"] for x in na_kamere} - {"light.vzor_dvor"}


def test_ai_dostane_len_vetu_a_obrazok_poslat_nevie():
    modul = p.nacitane()["kamery"]
    assert modul.pre_ai == ("script.redimo_domov_vonku_kto",)
    balik = p.vypln(profil(), "kamery")[0]
    skript = balik["script"]["redimo_domov_vonku_kto"]
    assert not list(akcie(skript)) and set(skript["fields"]) == {"miesto"}
    assert "camera." not in str(Dom().spusti("redimo_domov_vonku_kto"))
    assert set(p.vypln(profil(), "hlas")[0]["script"]["redimo_domov_napis"]["fields"]) == {"text"}
    assert km.patri("kamery", "redimo_domov_vonku_kto") and not km.patri("hlas", "redimo_domov_vonku_kto")
    zle = dataclasses.replace(modul, pre_ai=("script.redimo_domov_kamery_kto",))
    with pytest.raises(km.ChybaModulu, match="citlivé zariadenie"):       # slovo „kamery“ v mene ochrana odmieta ďalej
        km.skontroluj_balik(zle, {"script": {"redimo_domov_kamery_kto": skript}})
