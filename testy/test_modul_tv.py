"""Modul tv vo virtuálnom čase: povely, stíšenie pri rozhovore, odložené vypnutie a televízor v prázdnej izbe."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import TERAZ, Dom, uprav, vzor

TV, TV2, VYPINAC = "media_player.vzor_tv", "media_player.vzor_tv2", "switch.vzor_zasuvka"
SATELIT, POHYB, POHYB2 = "assist_satellite.vzor_obyvacka", "binary_sensor.vzor_pohyb", "binary_sensor.vzor_pohyb_2"
CAKA, KEDY = "input_boolean.redimo_domov_tv_vypnut_vzor_tv", "input_datetime.redimo_domov_tv_vypnut_vzor_tv"
STISENE, VYPINA = "input_boolean.redimo_domov_tv_stisene_vzor_tv", "input_boolean.redimo_domov_tv_vypni_prazdnu"
PAUZA, HLASITOST, STLM, ZAPNI, VYPNI, KROK, ZDROJ, STOP, HRAJ = 1, 4, 8, 128, 256, 1024, 2048, 4096, 16384
VSETKO = PAUZA | HLASITOST | STLM | ZAPNI | VYPNI | KROK | ZDROJ | STOP | HRAJ
NEPOTVRDIL = "Povel som poslala, ale televízor ho nepotvrdil."
MLCI = " sa neozýva. Možno je vypnutý alebo odpojený od siete."
PRAZDNA = "Televízor beží už aspoň hodinu a v izbe sa nikto nehýbe."
DOMY = []


def televizor(stav="playing", vie=VSETKO, izba="obyvacka", hlasitost=0.4, **atributy):
    """Vypnutý televízor hlasitosť ani zdroj nehlási, tak ako v Home Assistante."""
    bezi = {"volume_level": hlasitost, "is_volume_muted": False, "source": "HDMI 1"}
    return {"stav": stav, "oblast": "vzor_" + izba, "atributy": {
        "supported_features": vie, "source_list": ["HDMI 1", "HDMI 2", "Netflix", "Disney+"],
        **({} if stav in ("off", "unavailable", "unknown") else bezi), **atributy}}


def _povel(co):
    """Služba prehrávača: čo sa v televízore zmení. Pokazený televízor povel prijme a neurobí nič."""
    def sluzba(dom, e, data):
        if e not in dom.pokazene:
            dom.naplanuj(dom.mesk, lambda: dom._zmen(e, *co(dom, e, data))) if dom.mesk else dom._zmen(e, *co(dom, e, data))
    return sluzba


def _vypni(dom, e, _):
    dom.pamat[e] = {k: v for k, v in dom.stavy[e]["atributy"].items() if k in ("volume_level", "is_volume_muted", "source")}
    return "off", dict.fromkeys(dom.pamat[e])


SLUZBY = {"media_player." + k: _povel(v) for k, v in {
    "turn_on": lambda dom, e, d: ("on", dom.pamat.get(e, {"volume_level": 0.4, "is_volume_muted": False})), "turn_off": _vypni,
    "volume_set": lambda dom, e, d: (dom.states(e), {"volume_level": round(d["volume_level"], 2)}),
    "volume_mute": lambda dom, e, d: (dom.states(e), {"is_volume_muted": d["is_volume_muted"]}),
    "volume_down": lambda dom, e, d: (dom.states(e), {"volume_level": round(dom.stavy[e]["atributy"]["volume_level"] - 0.02, 2)}),
    "volume_up": lambda dom, e, d: (dom.states(e), {"volume_level": round(dom.stavy[e]["atributy"]["volume_level"] + 0.02, 2)}),
    "media_pause": lambda *_: ("paused", {}), "media_stop": lambda *_: ("idle", {}), "media_play": lambda *_: ("playing", {}),
    "select_source": lambda dom, e, d: (dom.states(e), {"source": d["source"]})}.items()}


def _ohlas(dom, e, data):
    """Hlasová jednotka vetu povie a stíchne."""
    dom._zmen(e, "responding")
    dom.naplanuj(4, lambda: dom._zmen(e, "idle"))


class DomTv(Dom):
    def _casove(self):
        """Spúšťač s dátumom aj časom, spoločný pomocník pozná len čas."""
        super()._casove()
        self._udalost_spustaca("time", lambda t: self.states(t["at"])[:16] == self.teraz.strftime("%Y-%m-%d %H:%M"))


def dom(stavy=None, teraz=TERAZ, *, d=None, roly=None, mesk=0, oslovovanie="vykanie", zapina=False):
    """Obývačka s televízorom, hlasovou jednotkou a snímačom pohybu. `zapina` je len pre testy, kde o zapnutie niekto požiadal."""
    d = d or vzor()
    d = uprav(d, osoby=tuple(uprav(o, pritomnost=f"person.vzor_{o.id}") for o in d.osoby))
    roly = {"tv.televizory": (TV,), "svetla.pohyb_obyvacka": (POHYB, POHYB2), **(roly or {})}
    h = DomTv(uprav(d, roly=roly, asistentka=uprav(d.asistentka, oslovovanie=oslovovanie)),
            {TV: televizor(), POHYB: "off", POHYB2: "off", "input_datetime.redimo_domov_noc_od": "22:00:00",
             "input_datetime.redimo_domov_noc_do": "06:00:00", **{f"person.vzor_{x}": "home" for x in ("jana", "peter", "ema")},
             "input_text.redimo_domov_predstavenie_osoby": "jana peter ema",             # asistentka sa už predstavila
             "input_text.redimo_domov_predstavenie_izby": "obyvacka kuchyna detska",
             **{f"assist_satellite.vzor_{i}": "idle" for i in ("obyvacka", "kuchyna", "detska")}, **(stavy or {})},
            teraz, moduly=("hlas", "tv"), sluzby={**SLUZBY, "assist_satellite.announce": _ohlas})
    h.mesk, h.pamat, h.zapina = mesk, {}, zapina
    DOMY.append(h)
    return h


@pytest.fixture(autouse=True)
def televizor_sa_nikdy_nezapne_sam():
    DOMY.clear()
    yield
    assert not [v for h in DOMY if not h.zapina for v in h.sluzby_volane("media_player.turn_on", "switch.turn_on")]


def povedz(h, co, izba="vzor_obyvacka", **sloty):
    return h.povedz("RedimoDomovTv" + co, **({"preferred_area_id": izba} if izba else {}), **sloty)


def poslane(h):
    return [s.partition(".")[2] for _, s, _ in h.volania if s.startswith("media_player.")]


def zvuk(h, e=TV):
    return h.stavy[e]["atributy"].get("volume_level")


def povedane(h):
    """Každá veta raz, hoci zaznie vo viacerých izbách."""
    return list(dict.fromkeys(d["message"] for _, s, d in h.volania if s == "assist_satellite.announce" and "message" in d))


def rozhovor(h, uprostred=lambda: None, dlho=6):
    h.zmen(SATELIT, "listening")
    h.cakaj(dlho)
    uprostred()
    h.zmen(SATELIT, "responding")
    h.cakaj(4)
    h.zmen(SATELIT, "idle")
    h.cakaj(10)


def restart(h):
    """Pomocníci ostanú, bežiace skripty sa stratia a zariadeniam sa stratí čas poslednej zmeny."""
    for e, s in h.stavy.items():
        if not e.startswith("input_"):
            s["zmenene"] = h.teraz
    h._behy, h._drzi = [], {}
    h.start()


def o(hodina, minuta=0, den=14):
    return TERAZ.replace(day=den, hour=hodina, minute=minuta)


# --- povely ------------------------------------------------------------------------------------

@pytest.mark.parametrize("co, sloty, pred, sluzba, po, odpoved", [
    ("Zapni", {}, "off", "turn_on", ("on", 0.4), "Zapla som televízor."),
    ("Vypni", {}, "playing", "turn_off", ("off", None), "Vypla som televízor."),
    ("Stis", {}, "playing", "volume_set", ("playing", 0.2), "Stíšila som televízor."),
    ("Zosilni", {}, "playing", "volume_set", ("playing", 0.5), "Zosilnila som televízor."),
    ("Hlasitost", {"hlasitost": 25}, "on", "volume_set", ("on", 0.25), "Hlasitosť televízora je dvadsaťpäť."),
    ("Zastav", {}, "playing", "media_pause", ("paused", 0.4), "Zastavila som to."),
    ("Pokracuj", {}, "paused", "media_play", ("playing", 0.4), "Pokračujem."),
    ("Zdroj", {"zdroj": "HDMI 2"}, "on", "select_source", ("on", 0.4), "Prepla som na HDMI 2."),
])
def test_povel_sa_overi_a_co_televizor_nevie_sa_neposle(co, sloty, pred, sluzba, po, odpoved):
    h = dom({TV: televizor(pred)}, mesk=5, zapina=co == "Zapni")
    assert povedz(h, co, **sloty) == odpoved and poslane(h) == [sluzba]
    assert (h.states(TV), zvuk(h)) == po and h.teraz - h.zaciatok < timedelta(seconds=7)

    nevie = dom({TV: televizor(pred, vie=0)})
    chyba = "Televízor na diaľku zapnúť neviem." if co == "Zapni" else "Toto televízor na diaľku nevie."
    assert povedz(nevie, co, **sloty) == chyba and not poslane(nevie)

    pokazeny = dom({TV: televizor(pred)}, zapina=co == "Zapni")
    pokazeny.pokazene.add(TV)
    chyba = "Povel na zapnutie som poslala, ale televízor sa zatiaľ neozval." if co == "Zapni" else NEPOTVRDIL
    assert povedz(pokazeny, co, **sloty) == chyba
    assert timedelta(seconds=14) < pokazeny.teraz - pokazeny.zaciatok <= timedelta(seconds=16)


def test_zosilni_aj_televizor_ktory_ma_len_kroky_alebo_je_stlmeny():
    h = dom({TV: televizor(vie=KROK)})
    assert povedz(h, "Zosilni") == "Zosilnila som televízor." and poslane(h) == ["volume_up"] * 3 and zvuk(h) == 0.46
    h = dom({TV: televizor(vie=STLM, is_volume_muted=True)})
    assert povedz(h, "Zosilni") == "Zosilnila som televízor." and h.stavy[TV]["atributy"]["is_volume_muted"] is False
    h = dom({TV: televizor(is_volume_muted=True)})
    assert povedz(h, "Zosilni") == "Zosilnila som televízor." and h.stavy[TV]["atributy"]["is_volume_muted"] is False
    h = dom({TV: televizor(hlasitost=1.0)})
    assert povedz(h, "Zosilni") == "Televízor už hrá naplno." and not poslane(h)


def test_hole_vety_ma_televizor_len_v_dome_bez_hudby():
    """Jednu vetu nesmú mať dva moduly. Kde hudba je, „vypni to“ má ona a televízor v izbe si nájde sama."""
    def vety(moduly):
        v = p.vypln(uprav(vzor(), roly={"tv.televizory": (TV,)}, moduly=moduly), "tv", ("hlas", "tv"))[1]["intents"]
        return {z: v[f"RedimoDomovTv{z}"]["data"][0]["sentences"] for z in ("Vypni", "Stis", "Zosilni")}
    bez, s_hudbou = vety({"tv": True}), vety({"tv": True, "hudba": True})
    for zamer, veta in (("Vypni", "(vypni|vypnite) to"), ("Stis", "(stíš|stíšte) [to|zvuk] [trochu]"),
                        ("Zosilni", "(zosilni|zosilnite) [to|zvuk] [trochu]")):
        assert veta in bez[zamer] and veta not in s_hudbou[zamer]


def test_televizor_co_sa_ozve_az_na_opytanie_alebo_hlasi_chybu():
    h = dom()
    h.sluzby["media_player.turn_off"] = lambda dom, e, d: None
    h.sluzby["homeassistant.update_entity"] = lambda dom, e, d: dom._zmen(e, "off")
    assert povedz(h, "Vypni") == "Vypla som televízor."

    def chyba(dom, e, data):
        raise p.ChybaSluzby("televízor odmietol povel")
    h = dom()
    h.sluzby.update(dict.fromkeys(("media_player.turn_off", "homeassistant.update_entity"), chyba))
    assert povedz(h, "Vypni") == NEPOTVRDIL and h.teraz - h.zaciatok <= timedelta(seconds=16)


def test_vypnuty_a_odpojeny_televizor_povel_nedostane():
    for stav, odpoved in (("off", " je vypnutý."), ("unavailable", MLCI), ("unknown", MLCI)):
        h = dom({TV: televizor(stav)})
        for co, sloty in (("Vypni", {}), ("Stis", {}), ("Hlasitost", {"hlasitost": 90}), ("Zdroj", {"zdroj": "Netflix"}),
                          ("Pokracuj", {}), ("VypniO", {"minuty": 60}), ("Stav", {})):
            assert povedz(h, co, **sloty) == "Televízor" + odpoved
        assert not poslane(h) and h.states(CAKA) == "off"


def test_co_uz_plati_sa_neposiela():
    assert povedz(dom(), "Zapni") == "Televízor už je zapnutý." and not poslane(DOMY[-1])
    assert povedz(dom(), "Pokracuj") == "Televízor už hrá." and not poslane(DOMY[-1])
    assert povedz(dom({TV: televizor("idle")}), "Zastav") == "V televízore teraz nič nehrá." and not poslane(DOMY[-1])


def test_odpojeny_televizor_zapne_len_vypinac_a_len_raz():
    roly = {"tv.zapnutie": (VYPINAC,)}
    h = dom({TV: televizor("unavailable"), VYPINAC: "off"}, roly=roly, zapina=True)
    h.sluzby["switch.turn_on"] = lambda dom, e, d: dom.naplanuj(6, lambda: dom._zmen(TV, "on", {"volume_level": 0.3}))
    assert povedz(h, "Zapni") == "Zapla som televízor."
    assert [s for _, s, _ in h.volania if s.endswith("turn_on")] == ["switch.turn_on"]
    # Vypínač, ktorý sa neozýva, neznamená, že sa televízor zapol.
    h = dom({TV: televizor("unavailable"), VYPINAC: "unavailable"}, roly=roly)
    assert povedz(h, "Zapni") == "Televízor teraz zapnúť neviem, to, čím sa zapína, sa neozýva."
    assert povedz(dom({TV: televizor("unavailable")}), "Zapni") == "Televízor sa neozýva a na diaľku ho zapnúť neviem."


def test_povel_plati_v_izbe_kde_zaznel_inak_pre_prvy():
    def dva():
        return dom({TV2: televizor(izba="spalna")}, roly={"tv.televizory": (TV, TV2)})
    for izba, vypnuty, bezi, kde in (("vzor_spalna", TV2, TV, "v spálni"), ("vzor_obyvacka", TV, TV2, "v obývačke"),
                                     ("vzor_kuchyna", TV, TV2, "v obývačke"), (None, TV, TV2, "v obývačke")):
        h = dva()
        assert povedz(h, "Vypni", izba) == f"Vypla som televízor {kde}."
        assert (h.states(vypnuty), h.states(bezi)) == ("off", "playing")
        assert povedz(h, "Stav", izba) == f"Televízor {kde} je vypnutý."
    h = dva()                                                               # AI povie názov izby, nie jej id
    assert h.spusti("redimo_domov_tv_povel", povel="vypni", miestnost="Spálňa")["ok"] is True and h.states(TV2) == "off"
    assert povedz(h, "Stav", "vzor_obyvacka") == "V televízore v obývačke beží HDMI 1."


def test_zdroj_sa_najde_podla_nazvu_a_nejasny_sa_neprepne():
    h = dom()
    for zdroj, vybrany in (("HDMI dva", "HDMI 2"), ("hdmi jednotka", "HDMI 1"), ("Disney Plus", "Disney+"),
                           ("netflix", "Netflix")):
        assert povedz(h, "Zdroj", zdroj=zdroj) == f"Prepla som na {vybrany}."
    pocet = len(poslane(h))
    assert povedz(h, "Zdroj", zdroj="konzola") == "Taký zdroj televízor nemá."
    assert povedz(h, "Zdroj", zdroj="HDMI") == "Takých zdrojov je viac, treba povedať celý názov."
    assert len(poslane(h)) == pocet


def test_co_bezi():
    for tv, veta in ((televizor(media_series_title="Vymyslený seriál", media_title="Prvý diel"),
                      "V televízore beží Vymyslený seriál, Prvý diel."),
                     (televizor("paused", app_name="Netflix"), "V televízore je pozastavené Netflix."),
                     (televizor(source=None), "Televízor je zapnutý, ale čo v ňom beží, nehlási.")):
        assert povedz(dom({TV: tv}), "Stav") == veta


def test_ai_dostane_vetu_aj_pri_nezmysle():
    h = dom()
    for data in ({"povel": "otvor"}, {"povel": "hlasitost", "cislo": 150}, {"povel": "vypni_o"}, {"povel": "zdroj"}):
        assert h.spusti("redimo_domov_tv_povel", **data) == {"ok": False, "veta": "Tomu som nerozumela."}
    assert not poslane(h)


# --- stíšenie pri rozhovore --------------------------------------------------------------------

def test_pri_rozhovore_stisi_a_potom_vrati():
    h = dom()
    h.zmen(SATELIT, "listening")
    h.cakaj(3)
    assert zvuk(h) == 0.12
    for stav in ("processing", "responding", "listening", "responding"):     # jeden dlhší rozhovor
        h.zmen(SATELIT, stav)
        h.cakaj(20)
        assert zvuk(h) == 0.12
    h.zmen(SATELIT, "idle")
    h.cakaj(1)
    assert zvuk(h) == 0.12                                                   # hneď sa môže pýtať znova
    h.cakaj(5)
    assert zvuk(h) == 0.4 and h.states(STISENE) == "off" and len(poslane(h)) == 2


def test_koho_sa_rozhovor_netyka_ten_povel_nedostane():
    for kto, tv in (("pozastavený", televizor("paused")), ("vypnutý", televizor("off")),
                    ("stlmený", televizor(is_volume_muted=True)), ("tichý", televizor(hlasitost=0.05)),
                    ("hlasitosť nevie", televizor(vie=KROK | VYPNI)), ("v inej izbe", televizor(izba="spalna"))):
        h = dom({TV: tv})
        rozhovor(h)
        assert not poslane(h), kto


def test_hlasitost_ktoru_zmenil_clovek_ostane():
    h = dom()
    rozhovor(h, lambda: h.zmen(TV, "playing", volume_level=0.25))             # ovládačom
    assert zvuk(h) == 0.25 and h.states(STISENE) == "off"
    h = dom()
    rozhovor(h, lambda: povedz(h, "Hlasitost", hlasitost=60))                 # slovom, odpoveď znie zasa potichu
    assert zvuk(h) == 0.6
    h = dom()
    rozhovor(h, lambda: povedz(h, "Stis"))                                    # polovica z hlasitosti pred rozhovorom
    assert zvuk(h) == 0.2


def test_ani_televizor_co_neposlucha_postupne_nestichne():
    """Keď sa hlasitosť hneď nevráti, ďalší rozhovor nesmie za pôvodnú pokladať už stíšenú."""
    h = dom()
    rozhovor(h, lambda: h.pokazene.add(TV))
    assert zvuk(h) == 0.12 and h.states(STISENE) == "on"
    rozhovor(h, lambda: h.pokazene.discard(TV))
    assert zvuk(h) == 0.4 and h.states(STISENE) == "off"
    h = dom()
    rozhovor(h, lambda: h.pokazene.add(TV))
    h.cakaj(4 * 60)
    pocet = len(poslane(h))
    assert h.states(STISENE) == "off" and pocet <= 6                          # s ovládačom sa nepretláča donekonečna
    h.cakaj(3600)
    assert len(poslane(h)) == pocet


def test_restart_a_vypnutie_uprostred_rozhovoru():
    h = dom()
    h.zmen(SATELIT, "listening")
    h.cakaj(4)
    h.zmen(SATELIT, "idle")
    h.zmen(TV, "unavailable", volume_level=None)
    restart(h)
    h.cakaj(90)
    assert h.states(STISENE) == "on"
    h.zmen(TV, "playing", volume_level=0.12)
    h.cakaj(70)
    assert zvuk(h) == 0.4 and h.states(STISENE) == "off"

    h = dom()
    rozhovor(h, lambda: povedz(h, "Vypni"))
    h.cakaj(12 * 3600)
    assert h.states(TV) == "off" and poslane(h) == ["volume_set", "turn_off"]
    h.zmen(TV, "on", volume_level=0)                                          # zapína sa a hlasitosť ešte nepozná
    h.cakaj(10)
    h.zmen(TV, "on", volume_level=0.12)
    h.cakaj(70)
    assert zvuk(h) == 0.4


# --- odložené vypnutie -------------------------------------------------------------------------

def test_odlozene_vypnutie_cez_polnoc():
    h = dom(teraz=o(23, 30))
    assert povedz(h, "VypniO", minuty=60) == "Televízor vypnem o pol jednej."
    h.cakaj(59 * 60)
    assert h.states(TV) == "playing"
    h.cakaj(2 * 60)
    assert h.states(TV) == "off" and h.states(CAKA) == "off"
    h.zmen(TV, "on")
    h.cakaj(24 * 3600)
    assert h.states(TV) == "on"                                               # platilo raz


def test_novy_cas_plati_a_stary_nie():
    h = dom()
    povedz(h, "VypniO", minuty=10)
    povedz(h, "VypniO", minuty=30)
    h.cakaj(15 * 60)
    assert h.states(TV) == "playing"
    h.cakaj(16 * 60)
    assert h.states(TV) == "off"


def test_odlozene_vypnutie_sa_da_zrusit():
    h = dom()
    povedz(h, "VypniO", minuty=20)
    assert povedz(h, "Zapni") == "Televízor už je zapnutý. Sám sa už nevypne."
    h.cakaj(3600)
    assert h.states(TV) == "playing"

    h = dom()
    povedz(h, "VypniO", minuty=20)
    h.zmen(TV, "off")                                                         # vypol ho človek a neskôr zasa zapol
    h.cakaj(90)
    h.zmen(TV, "on")
    h.cakaj(3600)
    assert h.states(TV) == "on" and h.states(CAKA) == "off"

    h = dom()
    povedz(h, "VypniO", minuty=20)
    h.zmen(TV, "off")                                                         # len vypadla sieť, plán platí ďalej
    h.cakaj(20)
    h.zmen(TV, "on")
    h.cakaj(20 * 60)
    assert h.states(TV) == "off"


@pytest.mark.parametrize("vypadok, stav", [(5, "off"), (29, "off"), (90, "playing")])
def test_zmeskane_vypnutie_po_restarte(vypadok, stav):
    h = dom({TV: televizor("unavailable"), CAKA: "on", KEDY: "2026-01-14 18:00:00"}, TERAZ + timedelta(minutes=vypadok))
    h.start()
    h.cakaj(40)
    h.zmen(TV, "playing", volume_level=0.4)                                   # televízor sa po štarte ozve neskôr
    h.cakaj(60)
    assert h.states(TV) == stav and h.states(CAKA) == "off"


def test_jarna_noc_so_zmenou_casu():
    """O druhej sa hodiny posunú na tretiu. Čas 2:40, ktorý nejestvuje, príde o 3:40 a zmeškané vypnutie to nie je."""
    zona = ZoneInfo("Europe/Bratislava")
    h = dom(teraz=datetime(2027, 3, 28, 1, 40, tzinfo=zona))
    povedz(h, "VypniO", minuty=60)
    casovac = next(a for a in h.automatizacie if a["id"] == "redimo_domov_tv_casovac_vzor_tv")
    h.teraz = datetime(2027, 3, 28, 3, 40, tzinfo=zona)
    h._spust_automatizaciu(casovac, casovac["triggers"][0], {})
    h.cakaj(20)
    assert h.states(TV) == "off"


def test_nevypnuty_televizor_prizna():
    h = dom()
    povedz(h, "VypniO", minuty=5)
    h.pokazene.add(TV)
    h.cakaj(6 * 60)
    assert povedane(h) == ["Televízor sa mal vypnúť, ale nepotvrdil to."] and h.states(CAKA) == "off"


# --- prázdna izba ------------------------------------------------------------------------------

def sleduj(h):
    """Senzor s hodinovým oneskorením pomocník nepozná, preto jeho šablónu každú minútu vyhodnotí tento kúsok."""
    senzor = next(s for b in h.baliky for blok in b.get("template", []) for s in blok.get("binary_sensor", []))
    assert senzor["delay_on"] == {"hours": 1}
    od = {}

    def minuta():
        if h.sablona(senzor["state"], {}):
            od.setdefault("cas", h.teraz)
        else:
            od.clear()
        h._zmen(senzor["default_entity_id"], "on" if od and h.teraz - od["cas"] >= timedelta(hours=1) else "off")
        h.naplanuj(60, minuta)
    minuta()
    return h


def test_prazdnu_izbu_pripomenie_raz_a_nevypne():
    h = sleduj(dom())
    h.cakaj(59 * 60)
    assert not povedane(h)
    h.cakaj(5 * 3600 - 60)
    assert povedane(h) == [PRAZDNA] and h.states(TV) == "playing" and "turn_off" not in poslane(h)
    assert len([1 for _, s, d in h.volania if s == "assist_satellite.announce"]) == 3      # raz v každej izbe
    h.cakaj(24 * 3600)                                                         # ďalší večer zasa raz
    assert len([1 for _, s, d in h.volania if s == "assist_satellite.announce"]) == 6
    assert not h.sluzby_volane("persistent_notification.create")
    h = sleduj(dom({f"person.vzor_{x}": "not_home" for x in ("jana", "peter", "ema")}))    # odišli a nechali ho hrať
    h.cakaj(61 * 60)
    assert [d["message"] for _, d in h.sluzby_volane("persistent_notification.create")] == [PRAZDNA]


@pytest.mark.parametrize("zmena", [
    {POHYB2: "unavailable"}, {POHYB: "on"}, {TV: televizor("off")}, {TV: televizor(izba="spalna")}],
    ids=["snimac-mlci", "pohyb", "vypnuty", "bez-snimaca"])
def test_ked_nevie_ze_je_izba_prazdna_mlci(zmena):
    h = sleduj(dom(zmena))
    h.cakaj(5 * 3600)
    assert not povedane(h)


def test_pred_vecerom_a_po_polnoci_mlci():
    h = sleduj(dom(teraz=o(10)))
    h.cakaj(7 * 3600 + 58 * 60)
    assert not povedane(h)
    h.cakaj(5 * 60)
    assert povedane(h) == [PRAZDNA]
    h = sleduj(dom(teraz=o(0, 5)))
    h.cakaj(5 * 3600)
    assert not h.sluzby_volane("persistent_notification.create") and not povedane(h)


def test_vypne_len_na_zelanie_a_az_po_dvoch_minutach():
    veta = PRAZDNA + " O dve minúty ho vypnem. Ak ho pozeráte, pohnite sa."
    h = sleduj(dom({VYPINA: "on"}))
    h.cakaj(61 * 60)
    assert povedane(h) == [veta] and h.states(TV) == "playing"
    h.cakaj(3 * 60)
    assert h.states(TV) == "off" and povedane(h) == [veta]
    h = sleduj(dom({VYPINA: "on"}, oslovovanie="tykanie"))
    h.cakaj(61 * 60)
    h.zmen(POHYB, "on")                                                        # niekto pri filme len ticho sedel
    h.cakaj(3 * 3600)
    assert povedane(h) == [PRAZDNA + " O dve minúty ho vypnem. Ak ho pozeráš, pohni sa."] and h.states(TV) == "playing"
    h = sleduj(dom({VYPINA: "on"}))
    h.pokazene.add(TV)
    h.cakaj(70 * 60)
    assert povedane(h) == [veta, "Televízor sa mi nepodarilo vypnúť."]


@pytest.mark.parametrize("ako, viet, trva", [("v_dohodnutom_case", 20, 20), ("prazdna_izba", 20, 20), ("prazdna_izba", 90, 150)],
                         ids=["v_dohodnutom_case", "prazdna_izba", "dlhe_hlasenie"])
def test_televizor_ktorym_dom_hovori_dopovie_hlasenie_a_az_potom_sa_vypne(ako, viet, trva):
    """Práve môže znieť poplach, aj dlhý. Povel človeka platí hneď, samočinné vypnutie počká."""
    d = vzor()
    d = uprav(d, miestnosti=tuple(uprav(m, satelit=None, reproduktor=TV if m.id == "obyvacka" else None) for m in d.miestnosti))
    h = dom({VYPINA: "on"}, d=d)

    def poplach():
        h._skript("script.redimo_domov_povedz", {"text": "Pozor, dym v kuchyni. " * viet, "naliehave": True})
    if ako == "v_dohodnutom_case":
        povedz(h, "VypniO", minuty=5, izba=None)
        h.cakaj(4 * 60 + 50)
        poplach()
    else:
        sleduj(h)
        for _ in range(3900):
            if h.sluzby_volane("tts.speak"):
                break
            h.cakaj(1)
        assert h.sluzby_volane("tts.speak")
        h.cakaj(125)
        poplach()
    h.cakaj(trva)
    assert h.states("script.redimo_domov_povedz") == "on" and h.states(TV) == "playing"
    h.cakaj(4 * viet)
    assert h.states("script.redimo_domov_povedz") == "off" and h.states(TV) == "off"


def test_dom_bez_snimacov_a_jednotiek_ma_len_povely():
    d = vzor()
    miestnosti = tuple(uprav(m, satelit=None, reproduktor=None) for m in d.miestnosti)
    balik, _ = p.vypln(uprav(d, roly={"tv.televizory": (TV,)}, miestnosti=miestnosti), "tv", ("hlas", "tv"))
    assert "template" not in balik and VYPINA.partition(".")[2] not in balik["input_boolean"]
    assert [a["id"] for a in balik["automation"]] == [f"redimo_domov_tv_casovac{co}_vzor_tv" for co in ("", "_zrus")]


# --- chyba, ktorú continue_on_error nezachytí --------------------------------------------------

@pytest.mark.parametrize("vypina_sa", [True, False], ids=["posluchne", "neposluchne"])
def test_hlasitost_sa_vrati_a_odlozene_vypnutie_sa_dokonci_nech_skonci_chybou_hociktory_povel(vypina_sa):
    def dej():
        h = dom()
        rozhovor(h)
        h.cakaj(240)
        h.po = zvuk(h), h.states(STISENE)
        h.odpoved = povedz(h, "VypniO", minuty=5)
        if not vypina_sa:
            h.pokazene.add(TV)
        h.cakaj(6 * 60)
        return h

    def slub(h, povel):
        assert h.po == (0.4, "off") and h.odpoved.startswith("Televízor vypnem"), (h.po, h.odpoved)
        assert h.states(CAKA) == "off", "odložené vypnutie ostalo čakať"
        if povel != ("script.redimo_domov_povedz", None):
            vety = povedane(h) + [d["message"] for _, d in h.sluzby_volane("persistent_notification.create")]
            assert h.states(TV) == "off" or vety == ["Televízor sa mal vypnúť, ale nepotvrdil to."], vety
    p.kazdy_povel(dej, slub)


def test_prazdna_izba_sa_pripomenie_a_vypne_nech_skonci_chybou_hociktory_povel():
    def dej():
        h = sleduj(dom({VYPINA: "on"}))
        h.cakaj(70 * 60)
        return h

    def slub(h, povel):
        if povel != ("script.redimo_domov_povedz", None):                      # bez upozornenia sa nevypína
            assert povedane(h)[0].startswith(PRAZDNA) and (h.states(TV) == "off" or "nepodarilo vypnúť" in povedane(h)[-1])
    p.kazdy_povel(dej, slub)


POZERANIE = "sensor.redimo_domov_tv_pozeranie"
SIET = "binary_sensor.vzor_dostupnost"
OVLADAC = "remote.vzor_tv"


def s_filmom():
    return dom(d=uprav(vzor(), suhlasy={"tv_pozeranie": True}))


def precitaj(h):
    h._pamate(lambda t: t["trigger"] == "time_pattern", None)
    return h.states(POZERANIE)


def test_pozeranie_len_so_suhlasom_bez_historie_a_titulu():
    from rd import suhlasy
    assert "tv_pozeranie" in suhlasy.otazky()
    h = dom()
    assert "recorder" not in h.baliky[-1] and precitaj(h) == "unknown"
    h = s_filmom()
    assert h.baliky[-1]["recorder"] == {"exclude": {"entities": [POZERANIE]}}
    h.zmen(TV, "playing", media_title="Názov filmu")
    assert precitaj(h) == "pozera" and "Názov filmu" not in str(h.stavy[POZERANIE])
    h.zmen(TV, "unavailable")
    assert precitaj(h) == "pozera"
    h.teraz += timedelta(seconds=120)
    assert precitaj(h) == "neviem"
    h.zmen(TV, "off")
    assert precitaj(h) == "vypnuty"


@pytest.mark.parametrize("pozicia,sekundy", [(89, 1200), (90, 120)])
def test_prestavka_a_neaktualne_hlasenie(pozicia, sekundy):
    h = s_filmom()
    h.zmen(TV, "paused", media_position=pozicia, media_duration=100)
    h.teraz += timedelta(seconds=sekundy - 1)
    h.stavy[TV]["ohlasene"] = h.teraz
    assert precitaj(h) == "pozera"
    h.teraz += timedelta(seconds=1)
    assert precitaj(h) == "volny"
    h.teraz += timedelta(seconds=901)
    assert precitaj(h) == "pozera"


def test_zmena_aplikacie_a_odklad_oznamu():
    h = s_filmom()
    h.zmen(TV, "playing", app_id="prva")
    assert precitaj(h) == "pozera"
    h.zmen(TV, "idle", app_id="druha")
    assert precitaj(h) == "pozera"
    h.odpovede["redimo_domov.odloz_hlasenie"] = lambda *_: {"ok": True}
    assert h.spusti("redimo_domov_povedz", text="Práčka doprala.")["odlozene"]
    assert h.spusti("redimo_domov_povedz", text="Minútka.", bez_odkladu=True)["povedane"]
    h.teraz = h.zaciatok + timedelta(seconds=180)
    assert precitaj(h) == "volny"
    assert h.spusti("redimo_domov_povedz", text="Práčka doprala.")["povedane"]


@pytest.mark.parametrize("stav,siet,vek", [("off", "on", 0), ("unknown", "off", 0), ("off", "off", 61),
                                           ("unavailable", "off", 61), ("off", "unknown", 0)])
def test_prepinac_bez_istoty_nedostane_povel(stav, siet, vek):
    h = dom({TV: televizor(stav), OVLADAC: "off", SIET: {"stav": siet, "zmenene": TERAZ - timedelta(seconds=vek)}},
            roly={"tv.zapnutie": (OVLADAC,), "tv.dostupnost": (SIET,)})
    assert "Neviem potvrdiť" in povedz(h, "Zapni")
    assert not h.sluzby_volane("remote.turn_on")


@pytest.mark.parametrize("stav,rola", [("off", False), ("unavailable", False), ("unavailable", True)],
                         ids=["bez_roly", "bez_roly_odpojeny", "odpojeny_cerstvy_snimac"])
def test_prepinac_bez_roly_dostupnosti_a_odpojeny_s_cerstvym_snimacom_zapne(stav, rola):
    """Výhrada: po aktualizácii prepínací ovládač bez novej roly tv.dostupnost televízor nezapol, s ňou ani odpojený televízor."""
    roly = {"tv.zapnutie": (OVLADAC,), **({"tv.dostupnost": (SIET,)} if rola else {})}
    h = dom({TV: televizor(stav), OVLADAC: "off", SIET: {"stav": "off", "zmenene": TERAZ}}, roly=roly, zapina=True)
    h.sluzby["remote.turn_on"] = lambda d, e, data: d.naplanuj(6, lambda: d._zmen(TV, "on", {"volume_level": 0.3}))
    assert "Neviem potvrdiť" not in povedz(h, "Zapni")
    assert len(h.sluzby_volane("remote.turn_on")) == 1 and h.states(TV) == "on"


def test_pomaly_start_len_jeden_povel_a_sprava():
    h = dom({TV: televizor("off"), OVLADAC: "off", SIET: {"stav": "off", "zmenene": TERAZ}},
            roly={"tv.zapnutie": (OVLADAC,), "tv.dostupnost": (SIET,)}, zapina=True)
    h.sluzby["remote.turn_on"] = lambda d, e, data: d.naplanuj(47, lambda: d._zmen(TV, "on"))
    assert "zatiaľ" in povedz(h, "Zapni")
    assert "čakám" in povedz(h, "Zapni")
    h.cakaj(80)
    assert len(h.sluzby_volane("remote.turn_on")) == 1
    assert [d["message"] for _, d in h.sluzby_volane("persistent_notification.create")] == ["Televízor sa už zapol."]


def test_lehota_a_vypadok_ovladaca():
    h = dom({TV: televizor("off"), "input_number.redimo_domov_tv_cakanie": "30"}, zapina=True)
    h.pokazene.add(TV)
    povedz(h, "Zapni")
    h.cakaj(16)
    assert "Skontrolujte" in h.sluzby_volane("persistent_notification.create")[0][1]["message"]
    h = dom({OVLADAC: "off"}, roly={"tv.zapnutie": (OVLADAC,)})
    h.zmen(OVLADAC, "unavailable")
    h.cakaj(300)
    assert len(h.sluzby_volane("persistent_notification.create")) == 1
