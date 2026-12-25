"""Kým je niekto hore, dom nič nezhasne, nestíši ani neuberie z tepla len podľa hodín. Balík redimo_domov_bdenie a moduly, ktoré
sa ho pýtajú, vo virtuálnom čase: film po nočnej hodine, zabudnuté svetlo, návrat o tretej ráno a reštart uprostred.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as Ns

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import km

BDENIE, POHYB = "sensor.redimo_domov_bdenie", "binary_sensor.vzor_pohyb"
SVETLO, LAMPA, TV = "light.vzor_svetla_obyvacka", "light.vzor_lampa", "media_player.vzor_tv"
JEDNOTKA, JANA = "assist_satellite.vzor_obyvacka", "person.vzor_jana"
NIKTO, UCET = Ns(id="vypinac", user_id=None, parent_id=None), Ns(id="appka", user_id="ucet-jana", parent_id=None)
DOM = Ns(id="beh", user_id=None, parent_id=None)              # skript spustený hlasom účet nemá, prezradí ho len číslo behu


def o(hodina, minuta=0, den=14):
    return datetime(2026, 1, den, hodina, minuta, tzinfo=timezone.utc)


class Stavy(p.Stavy):
    """Stavy aj s tým, kto ich zmenil."""

    def _stav(self, entity_id):
        s = super()._stav(entity_id)
        if s:
            s.context = self._dom.kto.get(entity_id) or (
                DOM if entity_id.startswith("script.redimo_domov_") else Ns(id="c." + entity_id, user_id=None, parent_id=None))
        return s

    def __getattr__(self, meno):
        x = super().__getattr__(meno)
        return Stavy(self._dom, meno) if isinstance(x, p.Stavy) else x


class Dom(p.Dom):
    """Dom s balíkom redimo_domov_bdenie. Navyše vie, čo bolo predtým, kto zmenu urobil, a spúšťač na atribút."""

    def __init__(self, stavy=None, teraz=p.TERAZ, *, moduly=("hlas",), snimac=True, profil=None, roly=None, **k):
        self.kto, self._pred = {}, None
        profil = profil or p.vzor()
        roly = {**{r: h for r, h in profil.roly.items()}, "svetla.obyvacka": (), "tv.televizory": (TV,),
                **({"svetla.pohyb_obyvacka": (POHYB,)} if snimac else {}), **(roly or {})}
        profil = p.uprav(profil, roly=roly)
        zaklad = {"input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00",
                  "input_text.redimo_domov_predstavenie_osoby": " ".join(x.id for x in profil.osoby),
                  "input_text.redimo_domov_predstavenie_izby": "obyvacka kuchyna detska",
                  SVETLO: {"stav": "off", "oblast": "vzor_obyvacka"}, LAMPA: {"stav": "off", "oblast": "vzor_obyvacka"},
                  JEDNOTKA: {"stav": "idle", "oblast": "vzor_obyvacka", "zariadenie": "j_obyvacka"},
                  TV: {"stav": "off", "oblast": "vzor_obyvacka", "atributy": {"device_class": "tv"}},
                  **{x.pritomnost: "home" for x in profil.osoby if x.pritomnost},
                  **({POHYB: {"stav": "off", "oblast": "vzor_obyvacka", "atributy": {"device_class": "motion"}}}
                     if snimac else {})}
        super().__init__(profil, {**zaklad, **(stavy or {})}, teraz, moduly=moduly, **k)
        self.states = Stavy(self)
        self.env.globals["states"] = self.env.filters["states"] = self.states
        self.baliky.append(p.ako_ha(km.nacitaj_yaml(km.bdenie(profil), "bdenie")))
        self.automatizacie += self.baliky[-1]["automation"]
        self.cakaj(60)

    def _zmen(self, entita, stav, atributy=None):
        self._pred = self.states[entita]
        super()._zmen(entita, stav, atributy)
        for a in self.automatizacie:
            for t in a["triggers"]:
                if "attribute" in t and entita in t["entity_id"] and self._pred and (
                        self._pred.attributes.get(t["attribute"]) != self.stavy[entita]["atributy"].get(t["attribute"])):
                    self._spust_automatizaciu(a, t, {"entity_id": entita, "from_state": self._pred,
                                                     "to_state": self.states[entita]})

    def _spust_automatizaciu(self, a, t, polia):
        if "from_state" in polia and "for" not in t:
            polia = {**polia, "from_state": self._pred}
        super()._spust_automatizaciu(a, t, polia)

    def _stav_spustac(self, a, t, *zmena):
        if "attribute" not in t:
            super()._stav_spustac(a, t, *zmena)

    def _sluzba(self, sluzba, entity, data):
        self.kto.update({e: DOM for e in entity})
        return super()._sluzba(sluzba, entity, data)

    def _udalost_spustaca(self, druh, sedi, polia=None):
        data = polia["event"].data if druh == "event" else {}
        super()._udalost_spustaca(druh, lambda t: sedi(t) and all(data.get(k) == v for k, v in t.get("event_data", {}).items()),
                                  polia)

    def urob(self, entita, stav, kto=NIKTO, **atributy):
        """Zmena, ktorú urobil človek vypínačom (NIKTO) alebo účtom v aplikácii."""
        self.kto[entita] = kto
        self.zmen(entita, stav, **atributy)

    def restart(self, minut=1):
        """Po reštarte je každý čas zmeny čerstvý, atribúty spúšťaných senzorov ostanú a spúšťače dostanú štart."""
        self.cakaj(minut * 60)
        self._behy.clear()
        for s in self.stavy.values():
            s["zmenene"] = self.teraz
        self.start()

    def pridaj_svetlo(self, entita):
        """Svetlo, ktoré pribudlo až po nasadení modulov; dom o ňom vie len z miestnosti."""
        self.stavy[entita] = {"stav": "off", "atributy": {}, "oblast": "vzor_kuchyna", "zmenene": self.teraz}
        self.cakaj(60)
        assert not self.hore()
        self.urob(entita, "on")

    def hore(self):
        return self.states(BDENIE) == "hore"

    def do(self, hodina, minuta=0):
        """Posunie čas po najbližší takýto."""
        kedy = self.teraz.replace(hour=hodina, minute=minuta, second=0)
        self.cakaj((kedy + timedelta(days=kedy <= self.teraz) - self.teraz).total_seconds())


def makro(dom, vyraz):
    """Áno je „true“, nie je prázdny text."""
    ma = "{% from 'redimo_domov.jinja' import niekto_hore, upokojil_sa, dom_spi %}"
    return dom.sablona(ma + "{{ " + vyraz + " }}", {}) == "true"


# --- čo je znamenie človeka -----------------------------------------------------------------------------------

@pytest.mark.parametrize("snimac, minut", [(True, 45), (False, 120)])
def test_po_poslednom_znameni_este_chvilu_pocka(snimac, minut):
    d = Dom(teraz=o(20), snimac=snimac)
    assert not d.hore() and not makro(d, "niekto_hore()")
    d.urob(SVETLO, "on")
    assert d.hore() and makro(d, "niekto_hore()")
    d.cakaj((minut - 1) * 60)
    assert d.hore()
    d.cakaj(3 * 60)
    assert not d.hore()


@pytest.mark.parametrize("znamenie", [
    lambda d: d.zmen(POHYB, "on"), lambda d: d.zmen(JEDNOTKA, "listening"), lambda d: d.urob(LAMPA, "on"),
    lambda d: d.urob(LAMPA, "on", UCET), lambda d: d.urob(TV, "on"),
    lambda d: d.zmen("binary_sensor.vzor_dvere", "on") or d.cakaj(60),
    lambda d: d.urob("switch.vzor_strop", "off") or d.cakaj(60), lambda d: d.pridaj_svetlo("light.vzor_dnesne"),
    lambda d: d.zmen("event.vzor_gombik", d.teraz.isoformat()) or d.cakaj(60),
    lambda d: d.zmen(JANA, "not_home") or d.cakaj(600) or d.zmen(JANA, "home"),
    lambda d: d.zmen("binary_sensor.vzor_telefon_interactive", "on") or d.cakaj(60)],
    ids=["pohyb", "hlas", "vypinac", "aplikacia", "televizor", "dvere", "rele so svetlom", "svetlo pridane dnes", "tlacidlo",
         "prichod", "telefon v ruke"])
def test_znamenie_cloveka(znamenie):
    d = dom_so_vsetkym()
    assert not d.hore()
    znamenie(d)
    assert d.hore()


def dom_so_vsetkym():
    d = Dom({"binary_sensor.vzor_dvere": {"stav": "off", "atributy": {"device_class": "door"}},
             "event.vzor_gombik": {"stav": "unknown", "oblast": "vzor_kuchyna", "atributy": {"device_class": "button"}},
             "automation.vzor": "on", "script.vzor": "off", "switch.vzor_strop": "on",
             JANA: {"stav": "home", "zariadenie": "telefon", "atributy": {"device_trackers": []}},
             "binary_sensor.vzor_telefon_interactive": {"stav": "off", "zariadenie": "telefon"},
             "binary_sensor.vzor_telefon_is_charging": {"stav": "off", "zariadenie": "telefon"}}, teraz=o(23, 30),
            profil=p.uprav(p.vzor(), osoby=(p.uprav(p.vzor().osoby[0], pritomnost=JANA),)),
            roly={"svetla.kuchyna": "switch.vzor_strop"})
    d.kto["automation.vzor"] = Ns(id="beh-1", user_id=None, parent_id=None)
    return d


def test_co_urobil_dom_alebo_siet_nie_je_znamenie():
    d = dom_so_vsetkym()
    d.urob(LAMPA, "on", Ns(id="beh-1", user_id=None, parent_id=None))               # povel našej automatizácie podľa času
    d.urob(LAMPA, "off", Ns(id="beh-2", user_id=None, parent_id="pohyb"))           # a podľa inej zmeny
    d.cakaj(60)
    d.urob(SVETLO, "on", Ns(id="beh-3", user_id=None, parent_id="pohyb"))
    d.cakaj(60)
    for stav in ("unavailable", "on", "unavailable", "unknown", "on"):              # žiarovka, ktorá stráca Wi-Fi
        d.urob(SVETLO, stav)
        d.cakaj(60)
    d.zmen(TV, "unavailable")
    d.cakaj(60)
    d.zmen(TV, "idle")
    assert not d.hore()
    d.zmen("binary_sensor.vzor_telefon_is_charging", "on")                          # na nabíjačke obrazovku rozsvieti správa
    d.zmen("binary_sensor.vzor_telefon_interactive", "on")
    d.cakaj(120)
    assert not d.hore()
    d.zmen(TV, "unavailable")
    d.cakaj(600)
    d.zmen(TV, "on")                                                                # televízor, ktorý sa po vypnutí odpája
    assert d.hore()


def test_zariadenie_ktore_sa_len_vytvara_a_hlasitost_od_domu_nie_su_znamenie():
    d = Dom(teraz=o(23))
    d.zmen(TV, "playing", volume_level=0.3)
    d._pred = None                                                                  # po štarte ešte nemá žiadny predošlý stav
    a = next(a for a in d.automatizacie if a["id"] == "redimo_domov_bdenie")
    t = next(t for t in a["triggers"] if t.get("id") == "televizor")
    d.povedz("RedimoDomovHlasDobruNoc")
    d.cakaj(240)                                                                    # po ceste do postele už platí každé znamenie
    d._spust_automatizaciu(a, t, {"entity_id": TV, "from_state": None, "to_state": d.states[TV]})
    d.cakaj(1)
    assert not d.hore()
    d.kto[TV] = DOM
    d.zmen(TV, "playing", volume_level=0.1)                                         # dom stíšil televízor kvôli hláseniu
    assert not d.hore()
    d.kto[TV] = NIKTO
    d.zmen(TV, "playing", volume_level=0.2)
    assert d.hore()


def test_zaseknuty_snimac_dom_neudrzi_hore_donekonecna():
    d = Dom(teraz=o(18))
    d.zmen(POHYB, "on")
    d.cakaj(3 * 3600)
    assert d.hore()
    d.cakaj(2 * 3600)
    assert not d.hore()


@pytest.mark.parametrize("izba, trieda, hore", [("spalna", "occupancy", False), ("spalna", "motion", True),
                                                ("kuchyna", "occupancy", True)])
def test_snimac_pritomnosti_v_spalni_vidi_aj_spiaceho(izba, trieda, hore):
    snimac = {"stav": "off", "oblast": "vzor_" + izba, "atributy": {"device_class": trieda}}
    d = Dom({"binary_sensor.vzor_pritomnost": snimac}, o(22))
    d.zmen("binary_sensor.vzor_pritomnost", "on")
    d.cakaj(60)
    assert d.hore()                                                                 # vošiel, ešte nespí
    d.cakaj(3600)
    assert d.hore() is hore


def test_film_bez_jedineho_pohybu_a_zabudnuty_televizor():
    d = Dom(teraz=o(20))
    d.urob(TV, "playing")
    d.cakaj(3 * 3600 + 1800)
    assert d.hore()                                                                 # dlhý film, nikto sa nepohol
    d.zmen(TV, "playing", volume_level=0.2)                                         # pridal si hlasitosť, je stále hore
    d.cakaj(3 * 3600)
    assert d.hore()
    d.cakaj(3600 + 120)
    assert not d.hore() and d.states(TV) == "playing"                               # zaspal pri ňom, dom ho nedrží navždy
    d.urob(TV, "off")
    assert d.hore()                                                                 # zobudil sa a vypol ho


def test_prazdny_dom_nie_je_hore_kym_sa_v_nom_niekto_nepohne():
    d = Dom(teraz=o(18), profil=p.uprav(p.vzor(), osoby=p.vzor().osoby[:2]))
    d.urob(LAMPA, "on")
    d.povedz("RedimoDomovHlasSomHore")
    for x in d.profil.osoby:
        d.zmen(x.pritomnost, "not_home")
    d.zmen(POHYB, "on")                                                             # vo dverách
    d.zmen(POHYB, "off")
    d.cakaj(60)
    assert not d.hore()
    d.cakaj(600)
    d.zmen(POHYB, "on")                                                             # ostal tam niekto, koho telefón dom nepozná
    assert d.hore()


def test_macka_neudrzi_dom_hore_celu_noc():
    d = Dom(teraz=o(21))
    for i in range(27):                                                             # každú štvrťhodinu prejde pred snímačom
        d.zmen(POHYB, "on")
        d.cakaj(60)
        assert d.hore() is (d.teraz < o(1, 0, 15)), d.teraz
        d.zmen(POHYB, "off")
        d.cakaj(840)
    d.urob(LAMPA, "on")                                                             # teraz vstal človek
    d.cakaj(60)
    assert d.hore()


def test_dobru_noc_skonci_hned_a_som_hore_podrzi():
    d = Dom(teraz=o(21, 50))
    d.zmen(POHYB, "on")
    d.zmen(POHYB, "off")
    d.cakaj(1800)
    assert d.hore() and not makro(d, "dom_spi()")
    assert d.povedz("RedimoDomovHlasDobruNoc") == "Dobrú noc." and not d.hore()
    assert d.stavy[BDENIE]["atributy"]["dobru_noc"] == int(d.teraz.timestamp()) and makro(d, "dom_spi()")
    d.zmen(POHYB, "on")                                                             # ešte zhasol a prešiel sa do postele
    d.urob(LAMPA, "on")
    d.urob(LAMPA, "off")
    d.zmen(POHYB, "off")
    d.cakaj(240)
    assert not d.hore()
    d.zmen(POHYB, "on")                                                             # o chvíľu predsa len vstal
    assert d.hore() and makro(d, "dom_spi()")
    d.zmen(POHYB, "off")
    d.cakaj(3600)
    assert not d.hore()
    d.povedz("RedimoDomovHlasSomHore")
    d.cakaj(3 * 3600 - 120)
    assert d.hore()                                                                 # povedal to, znamenie netreba
    d.cakaj(300)
    assert not d.hore()


def test_dobru_noc_z_modulu_rano_a_vecer_povie_domu_ze_sa_spi():
    d = Dom(teraz=o(21, 50), moduly=("hlas", "rano_vecer"))
    d.urob(SVETLO, "on")
    assert "RedimoDomovHlasDobruNoc" not in d.zamery                                # celý večerný povel má len jeden modul
    assert d.povedz("RedimoDomovRanoVecerNoc").startswith("Dobrú noc. Zhasla som svetlá.") and d.states(SVETLO) == "off"
    d.cakaj(120)
    assert not d.hore() and makro(d, "dom_spi()")                                   # vlastné zhasnutie nie je znamenie človeka


def test_noc_sa_zacne_az_po_upokojeni_a_cesta_po_vodu_ju_nezrusi():
    d = Dom(teraz=o(21, 50))
    for _ in range(9):                                                              # do pol dvanástej sa po dome chodí
        d.zmen(POHYB, "on")
        d.cakaj(600)
        d.zmen(POHYB, "off")
    assert d.teraz > o(23) and not makro(d, "dom_spi()")
    d.do(0, 30)
    assert makro(d, "dom_spi()")
    d.do(3)
    d.urob(LAMPA, "on")
    assert d.hore() and makro(d, "dom_spi()")
    d.restart()
    assert d.hore() and makro(d, "dom_spi()")                                       # ani reštart
    d.do(6, 1)
    assert not makro(d, "dom_spi()")


def test_restart_stav_nezabudne_ani_sam_nevytvori():
    d = Dom(teraz=o(23))
    d.urob(TV, "playing")
    d.cakaj(3600)
    d.restart(2)
    d.cakaj(120)
    assert d.hore()
    d.zmen(TV, "off")
    d.do(3)
    assert not d.hore()
    d.restart(2)
    d.cakaj(300)
    assert not d.hore()                                                             # čerstvé časy po štarte nie sú pohyb


# --- snímač, ktorý mlčí ---------------------------------------------------------------------------------------

MLCI = ("Snímač pohybu v obývačke neodpovedá, preto neviem, či už všetci spia. Ak sa nikto neozve, o štvrť hodiny to budem brať "
        "tak, že áno. Keď ešte nespíte, povedzte „som hore“ alebo prepnite vypínač.")


def test_mlciaci_snimac_neznamena_ze_vsetci_spia():
    from testy.test_modul_kurenie import SPALNA, ma, nastav_teplotu, termostat
    d = Dom({SPALNA: termostat()}, o(7, 30), moduly=("hlas", "svetla", "kurenie"),
            sluzby={"climate.set_temperature": nastav_teplotu})
    d.zmen("input_datetime.redimo_domov_svetla_noc_cas", "22:00:00")
    d.urob(LAMPA, "on")
    d.zmen(POHYB, "unavailable")
    d.do(14)
    assert d.hore() and ma(d) == 21 and spravy(d) == []                             # úsporná teplota od ôsmej počká bez otázky
    d.do(22, 14)
    assert d.hore() and not makro(d, "dom_spi()") and spravy(d) == [MLCI]
    assert (d.states(LAMPA), ma(d)) == ("on", 21)
    d.do(22, 17)
    assert not d.hore() and makro(d, "dom_spi()") and spravy(d) == [MLCI]           # nikto sa neozval, druhá otázka nepríde
    assert (d.states(LAMPA), ma(d)) == ("off", 18)


def test_mlciaci_snimac_sa_pyta_raz_za_noc_a_noc_nikdy_nevypne():
    d = svetla(o(19), roly={"oznamenia.telefony": "notify.mobile_app_vzor"})

    def otazky():
        return [data["message"] for _, sluzba, data in d.volania if sluzba == "notify.mobile_app_vzor"]
    d.urob(LAMPA, "on")
    d.zmen(POHYB, "unavailable")
    d.do(22, 5)
    (sprava,) = [data for _, sluzba, data in d.volania if sluzba == "notify.mobile_app_vzor"]
    assert sprava["message"] == MLCI and sprava["data"]["actions"] == [{"action": "REDIMO_BDENIE_HORE", "title": "Som hore"}]
    d._udalost("mobile_app_notification_action", {"action": "REDIMO_BDENIE_HORE"})
    d.do(1, 4)
    assert d.hore()
    d.do(1, 6)
    assert not d.hore() and otazky() == [MLCI, OTAZKA]                              # ozval sa, na jeho svetlo sa dom ešte spýta
    d.do(1, 30)
    assert d.states(LAMPA) == "off"
    d.do(3)
    d.urob(SVETLO, "on")                                                            # cesta po vodu otázku znova nepoloží
    d.do(5, 2)
    assert not d.hore() and len(otazky()) == 2
    d.do(7)
    d.urob(SVETLO, "on")
    d.do(21, 59)
    assert d.hore()
    d.do(22, 16)
    assert not d.hore() and otazky() == [MLCI, OTAZKA, MLCI]                        # snímač mlčí ďalej, noc prišla aj tak


@pytest.mark.parametrize("co", ["snímač hlási pokoj", "dobrú noc", "nikto nie je doma", "už bol pokoj"])
def test_mlciaci_snimac_neprebije_co_dom_vie(co):
    d = Dom(teraz=o(19), profil=p.uprav(p.vzor(), osoby=p.vzor().osoby[:2]))
    if co != "už bol pokoj":
        d.urob(LAMPA, "on")
    d.zmen(POHYB, "unavailable")
    d.do(21, 30)
    assert d.hore() is (co != "už bol pokoj")
    if co == "snímač hlási pokoj":
        d.zmen(POHYB, "off")
    elif co == "dobrú noc":
        d.povedz("RedimoDomovHlasDobruNoc")
    elif co == "nikto nie je doma":
        for x in d.profil.osoby:
            d.zmen(x.pritomnost, "not_home")
    d.cakaj(60)
    assert not d.hore()
    d.do(23)
    assert not d.hore()
    d.urob(SVETLO, "on")                                                            # kto v noci vstane, toho otázka nezobudí
    assert d.hore()
    d.do(1, 2)
    assert not d.hore() and spravy(d) == []


def test_dom_kde_snimac_prestal_odpovedat_caka_ako_dom_bez_neho():
    d = Dom(teraz=o(20))
    d.urob(LAMPA, "on")
    d.cakaj(3000)
    assert not d.hore()
    d.zmen(POHYB, "unavailable")                                                    # tri štvrte hodiny platili, len kým videl
    d.cakaj(60)
    assert d.hore()
    d.do(22)
    assert d.hore() and spravy(d) == []
    d.do(22, 5)
    assert d.hore() and spravy(d) == [MLCI]


def test_restart_kym_dom_caka_na_odpoved():
    d = Dom(teraz=o(19))
    d.urob(LAMPA, "on")
    d.zmen(POHYB, "unavailable")
    d.do(22, 5)
    d.restart(2)
    d.do(22, 14)
    assert d.hore()
    d.do(22, 16)
    assert not d.hore() and spravy(d) == [MLCI]


def test_po_restarte_da_snimacom_chvilu_a_az_potom_sa_pyta():
    d = Dom({"automation.redimo_domov_bdenie": "on"}, o(19))
    d.urob(LAMPA, "on")
    d.zmen(POHYB, "unavailable")
    d.do(21, 58)
    d.restart()
    d.do(22, 1)
    assert d.hore() and spravy(d) == []
    d.zmen(POHYB, "off")
    d.cakaj(60)
    assert not d.hore() and spravy(d) == []


def test_dom_bez_nastavenej_noci_sa_na_mlciaci_snimac_spyta_tiez():
    d = Dom({"input_datetime.redimo_domov_noc_do": "22:00:00"}, o(18))              # začiatok aj koniec rovnaký
    d.urob(LAMPA, "on")
    d.zmen(POHYB, "unknown")
    d.do(20, 15)
    assert d.hore() and spravy(d) == [MLCI]
    d.do(20, 17)
    assert not d.hore() and len(spravy(d)) == 1


@pytest.mark.parametrize("stav, hore", [("hore", True), ("pokoj", False), ("unavailable", True), ("unknown", True),
                                        (None, False)])
def test_kym_sa_stav_neda_zistit_plati_ze_je_niekto_hore(stav, hore):
    text = "{% from 'redimo_domov.jinja' import niekto_hore, upokojil_sa %}{{ [niekto_hore(), upokojil_sa(1)] }}"
    stavy = {BDENIE: {"stav": stav, "atributy": {}}} if stav else {}                # bez modulu hlas entita nie je vôbec
    assert p.vyhodnot(text, stavy) == (["true", ""] if hore else ["", "true"])


# --- svetlá ---------------------------------------------------------------------------------------------------

def svetla(teraz, **k):
    """Zabudnuté svetlá sa smú zhasnúť najskôr o jednej v noci."""
    return Dom(k.pop("stavy", None), teraz, moduly=("hlas", "svetla"), **k)


def spravy(d):
    return [x[2]["message"] for x in d.volania if x[1] in ("notify.send_message", "persistent_notification.create")]


OTAZKA = ("Ešte svieti svetlo v obývačke. Ak sa nikto neozve, o štvrť hodiny ho zhasnem. Keď ho chcete nechať, povedzte „nechaj "
          "svietiť“ alebo prepnite vypínač.")


def test_film_po_nocnej_hodine_svetlo_nezhasne_a_potom_ano():
    d = svetla(o(22))
    d.urob(TV, "playing")
    d.urob(LAMPA, "on")
    d.zmen("input_boolean.redimo_domov_svetla_pohyb", "off")                        # toto rieši nočné zhasnutie, nie snímač
    d.do(1, 30)
    assert d.hore() and d.states(LAMPA) == "on" and spravy(d) == []
    d.urob(TV, "off")
    d.do(2, 14)
    assert d.states(LAMPA) == "on"
    d.do(2, 20)
    assert not d.hore() and d.states(LAMPA) == "off" and spravy(d) == []            # upokojil sa, izba má snímač, nepýta sa


def test_pri_televizore_snimac_nezhasne_co_si_zapol_clovek():
    d = svetla(o(20))
    d.urob(TV, "playing")
    d.zmen(POHYB, "on")
    d.cakaj(30)
    d.zmen(POHYB, "off")
    d.urob(LAMPA, "on")                                                             # automatika už rozsvietila, toto pridal on
    d.zmen("input_select.redimo_domov_svetla_stav_obyvacka", "rozsvietil človek")
    d.cakaj(3600)
    assert d.states(LAMPA) == "on"
    d.urob(TV, "off")
    d.cakaj(180)
    assert d.states(LAMPA) == "off"


def test_vsetci_spia_a_svieti_zabudnute_svetlo():
    d = svetla(o(22))
    d.urob(LAMPA, "on")
    d.zmen("input_boolean.redimo_domov_svetla_pohyb", "off")
    d.do(0, 59)
    assert not d.hore() and d.states(LAMPA) == "on"                                 # skôr nie, čas platí najskôr od
    d.do(1, 1)
    assert d.states(LAMPA) == "off"


def test_navrat_o_tretej_rano_neostane_potme():
    d = svetla(o(0, 50), snimac=False)
    d.urob(SVETLO, "on")
    d.do(3)
    assert d.states(SVETLO) == "on" and spravy(d) == [OTAZKA]                       # posledné znamenie o 0:50, dve hodiny ticha
    d.do(3, 10)
    assert d.states(SVETLO) == "off"
    d.urob(SVETLO, "on")                                                            # prišiel a zažal si znova
    d.do(5, 59)
    assert d.states(SVETLO) == "on" and len(spravy(d)) == 1                         # čo si zažal znova, to mu dom tú noc nechá


def test_bez_snimaca_sa_raz_spyta_a_pocka():
    d = svetla(o(22), snimac=False)
    d.urob(SVETLO, "on")
    d.do(1, 1)
    assert not d.hore() and d.states(SVETLO) == "on" and spravy(d) == [OTAZKA]
    d.povedz("RedimoDomovHlasSomHore")
    d.do(3, 59)
    assert d.states(SVETLO) == "on"
    d.do(4, 5)
    assert d.states(SVETLO) == "off" and len(spravy(d)) == 1                        # druhýkrát sa nepýta
    d.do(1, 1)
    d.urob(LAMPA, "on")
    d.do(5)
    assert d.states(LAMPA) == "off" and len(spravy(d)) == 2                         # ďalšiu noc áno


def test_na_otazku_sa_da_odpovedat_tlacidlom_pod_spravou():
    d = svetla(o(22), snimac=False, roly={"oznamenia.telefony": "notify.mobile_app_vzor"})
    d.urob(SVETLO, "on")
    d.do(1, 1)
    (sprava,) = [data for _, sluzba, data in d.volania if sluzba == "notify.mobile_app_vzor"]
    assert sprava["message"] == OTAZKA
    assert sprava["data"]["actions"] == [{"action": "REDIMO_BDENIE_HORE", "title": "Nechať svietiť"}]
    d._udalost("mobile_app_notification_action", {"action": "INE"})
    d.cakaj(60)
    assert not d.hore()
    d._udalost("mobile_app_notification_action", {"action": "REDIMO_BDENIE_HORE"})
    d.do(4)
    assert d.states(SVETLO) == "on"


def test_otazku_nemoze_podsunut_modul_z_ineho_domu():
    d = svetla(o(22), snimac=False)
    d._udalost("redimo_domov_svetla_otazka", {"svetla": ["Potvrďte otvorenie brány", "lock.vzor_vchod"]})
    d.cakaj(5)
    assert spravy(d) == []                                                          # nič z toho nie je svetlo domu
    d._udalost("redimo_domov_svetla_otazka", {"svetla": [LAMPA, "Potvrďte otvorenie brány"]})
    d.cakaj(5)
    assert spravy(d) == [OTAZKA]


def test_restart_uprostred_otazky():
    d = svetla(o(22), snimac=False)
    d.urob(SVETLO, "on")
    d.do(1, 5)
    d.restart()
    d.cakaj(1500)
    assert d.states(SVETLO) == "on" and len(spravy(d)) == 1                         # po štarte nevie, ako dlho svieti
    d.cakaj(900)
    assert d.states(SVETLO) == "off" and len(spravy(d)) == 1


@pytest.mark.parametrize("preco", ["dobrú noc", "nikto nie je doma"])
def test_koho_sa_netreba_pytat(preco):
    d = svetla(o(22), snimac=False, profil=p.uprav(p.vzor(), osoby=p.vzor().osoby[:2]))
    d.urob(SVETLO, "on")
    d.zmen("input_boolean.redimo_domov_svetla_prazdny_dom", "off")
    if preco == "dobrú noc":
        d.povedz("RedimoDomovHlasDobruNoc")
    else:
        for x in d.profil.osoby:
            d.zmen(x.pritomnost, "not_home")
    d.do(1, 1)
    assert d.states(SVETLO) == "off" and spravy(d) == []


def test_nocne_a_nedostupne_svetlo_a_vypnute_nastavenie():
    d = svetla(o(22), roly={"svetla.nocne": LAMPA},
               stavy={"light.vzor_mrtve": {"stav": "unavailable", "oblast": "vzor_obyvacka"}})
    d.zmen("input_boolean.redimo_domov_svetla_pohyb", "off")
    d.urob(LAMPA, "on")
    d.urob(SVETLO, "on")
    d.pokazene.add(SVETLO)                                                          # povel prijme, ale nezhasne
    d.do(1, 5)
    assert d.states(LAMPA) == "on" and d.stavy["sensor.redimo_domov_svetla_v_noci"]["atributy"]["zhasnute"] == []
    d.pokazene.clear()
    d.do(1, 11)
    assert (d.states(LAMPA), d.states(SVETLO)) == ("on", "off")                     # skúsil to znova
    vypnute = svetla(o(22))
    vypnute.zmen("input_boolean.redimo_domov_svetla_pohyb", "off")
    vypnute.zmen("input_boolean.redimo_domov_svetla_noc", "off")
    vypnute.urob(LAMPA, "on")
    vypnute.do(3)
    assert vypnute.states(LAMPA) == "on"


# --- kúrenie --------------------------------------------------------------------------------------------------

def test_teplo_neubudne_pri_filme_ale_po_dobrej_noci_hned():
    from testy.test_modul_kurenie import SPALNA, ma, nastav_teplotu, termostat
    d = Dom({SPALNA: termostat()}, o(21), moduly=("hlas", "kurenie"), sluzby={"climate.set_temperature": nastav_teplotu})
    d.urob(TV, "playing")
    d.do(23, 30)
    assert ma(d) == 21                                                              # noc je v nastavení od desiatej
    d.restart()
    d.cakaj(300)
    assert ma(d) == 21
    d.povedz("RedimoDomovHlasDobruNoc")
    d.cakaj(120)
    assert ma(d) == 18
    d.cakaj(3600)
    d.urob(LAMPA, "on")                                                             # v noci vstal
    d.cakaj(600)
    assert d.hore() and ma(d) == 18


def test_balik_sa_nasadi_so_zakladom_a_v_chudobnom_dome_tiez():
    for profil in (p.bohata(), p.chudobna()):
        moduly = p.nacitane()
        subory, mena = km.subory_domacnosti(profil, moduly, km.rozvrh(profil, moduly), p.HLAS)
        balik = km.nacitaj_yaml(subory["packages/redimo_domov_bdenie.yaml"], "bdenie")
        assert [a["id"] for a in balik["automation"]] == ["redimo_domov_bdenie", "redimo_domov_bdenie_otazka"]
        assert p.ako_ha(balik) == balik and {"automation.redimo_domov_bdenie", "template.redimo_domov_bdenie",
                                            "automation.redimo_domov_bdenie_otazka"} <= mena       # po vypnutí sa uprace
    bez = p.uprav(p.vzor(), moduly={m: False for m in p.vzor().moduly})
    assert km.subory_domacnosti(bez, moduly, km.rozvrh(bez, moduly))[0]["packages/redimo_domov_bdenie.yaml"] is None
