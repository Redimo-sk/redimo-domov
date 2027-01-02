"""Hlásenia vedľa seba, každá izba zvlášť, stíšená známa porucha a svetlá jedným povelom vo virtuálnom čase."""
from testy import pomoc_moduly as p, test_moduly_hlas_svetla as hs, test_modul_svetla_povely as sp
from testy.pomoc_moduly import ChybaSluzby, uprav, vzor

POVEDANE, NEZAZNELO, STISENE = "sensor.redimo_domov_povedane", "sensor.redimo_domov_nezaznelo", "sensor.redimo_domov_stisene"
PORUCHY, ZELANIA = "sensor.redimo_domov_poruchy", "sensor.redimo_domov_svetla_zelania"
SATELITY = ["assist_satellite.vzor_detska", "assist_satellite.vzor_kuchyna", "assist_satellite.vzor_obyvacka"]
NOCNA = "light.vzor_nocna"
FILTER = {"text": "Vyčistite filter práčky.", "miestnost": "kuchyna", "porucha": "pracka_filter", "stisitelne": True}


def atribut(dom, entita, meno):
    return (dom.stavy.get(entita) or {"atributy": {}})["atributy"].get(meno)


# --- hlásenia ----------------------------------------------------------------------------------

def test_subeh_dvoch_hlaseni_jedno_druhemu_neprepise_kde_zaznelo():
    """Kuchyňa dohovorí skôr. Medzitým príde správa o inom hlásení; dom aj tak vie, že tu zaznelo, a nezopakuje ho."""
    def rec(dom, e, data):
        hs.hovori(10 if e == "assist_satellite.vzor_kuchyna" else 40)(dom, e, data)
    dom = hs.hlasny(sluzby={"assist_satellite.announce": rec})
    dom._skript("script.redimo_domov_povedz", {"text": "Obed je na stole.", "miestnost": "dom"})
    dom.naplanuj(20, lambda: dom._udalost("redimo_domov_povedane", {"hovor": "h_ine", "izba": "kuchyna", "ok": True}))
    dom.cakaj(150)
    assert dom.states("script.redimo_domov_povedz") == "off"
    assert sorted(hs.zaznelo(dom)) == SATELITY and hs.napisane(dom) == []
    hovory = atribut(dom, POVEDANE, "hovory")
    (moje,) = [h for h in hovory if h != "h_ine"]
    assert hovory["h_ine"] == {"hotove": ["kuchyna"], "pocute": ["kuchyna"]}
    assert sorted(hovory[moje]["pocute"]) == ["detska", "kuchyna", "obyvacka"]
    assert dom.states(NEZAZNELO) == "0" and atribut(dom, NEZAZNELO, "izby") == []


def test_izba_bez_reproduktora_a_ticha_izba_dostane_hlasenie_este_raz():
    """Detská má len jednotku, kuchyňa len reproduktor, jednotka v obývačke mlčí a reproduktor tam nie je."""
    profil = vzor()
    izby = tuple(uprav(m, reproduktor=None) if m.id in ("detska", "obyvacka") else m for m in profil.miestnosti)

    def rec(dom, e, data):
        if e == "assist_satellite.vzor_obyvacka":
            raise ChybaSluzby("jednotka mlčí")
        hs.hovori()(dom, e, data)
    dom = hs.hlasny(uprav(profil, miestnosti=izby), assist_satellite__vzor_kuchyna="unavailable",
                    sluzby={"assist_satellite.announce": rec})
    assert dom.spusti("redimo_domov_povedz", text="Obed je na stole.") == {"povedane": True, "napisane": False}
    kde = hs.zaznelo(dom)
    assert kde.count("assist_satellite.vzor_detska") == 1 and kde.count("media_player.vzor_reproduktor_kuchyna") == 1
    assert kde.count("assist_satellite.vzor_obyvacka") == 4                 # dva hlasy, potom ešte raz to isté
    assert dom.states(NEZAZNELO) == "1" and atribut(dom, NEZAZNELO, "izby") == ["obyvacka"]
    assert atribut(dom, NEZAZNELO, "veta") == "Hlásenie nezaznelo v obývačke."
    assert hs.napisane(dom) == []                                           # inde zaznelo


def test_ked_nezaznie_nikde_neopakuje_sa_a_napise_sa():
    dom = hs.hlasny(sluzby={"assist_satellite.announce": hs.pokazene, "tts.speak": hs.pokazene})
    assert dom.spusti("redimo_domov_povedz", text="Obed je na stole.") == {"povedane": False, "napisane": True}
    assert len(hs.zaznelo(dom)) == 12 and dom.states(NEZAZNELO) == "3"


# --- stíšenie známej poruchy -------------------------------------------------------------------

def s_jankou(**stavy):
    """Jana je dospelá; jej účet dom spozná podľa telefónu, ktorý má v profile."""
    ucet = "u" + "7" * 6
    telefon = next(o for o in vzor().osoby if o.oslovenie == "Jana").pritomnost
    dom = hs.hlasny(person__vzor_jana={"stav": "home", "atributy": {"user_id": ucet, "device_trackers": [telefon]}}, **stavy)
    return dom, ucet


def stis(dom, ucet, porucha="pracka_filter", minuty=60):
    dom.ucet = ucet
    try:
        return dom.spusti("redimo_domov_stis", porucha=porucha, minuty=minuty)
    finally:
        dom.ucet = None


def test_znamu_poruchu_mozno_stisit_na_cas_naliehave_nikdy():
    dom, ucet = s_jankou()
    assert dom.spusti("redimo_domov_povedz", **FILTER)["povedane"]
    assert atribut(dom, PORUCHY, "poruchy")["pracka_filter"]["trva"] is True
    assert stis(dom, ucet, minuty=2) == {"ok": True, "veta": "Porucha je stíšená."}
    zaznam = atribut(dom, STISENE, "stisene")["pracka_filter"]
    assert zaznam["kto"] == "Jana" and zaznam["koniec"] > dom.teraz.timestamp()
    pred = len(hs.zaznelo(dom))
    assert dom.spusti("redimo_domov_povedz", **FILTER) == {"povedane": False, "napisane": False, "stisene": True}
    assert len(hs.zaznelo(dom)) == pred and hs.napisane(dom) == []
    # Iná porucha a naliehavé hlásenie tej istej zaznejú.
    assert dom.spusti("redimo_domov_povedz", **{**FILTER, "porucha": "pracka_dvierka"})["povedane"]
    assert dom.spusti("redimo_domov_povedz", **FILTER, naliehave=True)["povedane"]
    # Po zvolenom čase sa ozve znova.
    dom.cakaj(130)
    pred = len(hs.zaznelo(dom))
    assert dom.spusti("redimo_domov_povedz", **FILTER)["povedane"] and len(hs.zaznelo(dom)) == pred + 1
    # Nula stíšenie zruší.
    stis(dom, ucet, minuty=5)
    assert stis(dom, ucet, minuty=0)["veta"] == "Porucha už nie je stíšená."
    assert "pracka_filter" not in (atribut(dom, STISENE, "stisene") or {})


def test_stisit_ide_len_poruchu_ktoru_modul_ohlasil_ako_stisitelnu():
    """Kotol nie je stíšiteľný podľa mena, ale preto, že ho modul tak neohlási. Bez toho nepomôže ani zapísané stíšenie."""
    dom, ucet = s_jankou()
    kotol = {"text": "Kotol má nízky tlak.", "miestnost": "kuchyna", "porucha": "kotol_tlak"}
    assert dom.spusti("redimo_domov_povedz", **kotol)["povedane"]
    for porucha in ("kotol_tlak", "dym_kuchyna", "", "nieco_ine"):
        odpoved = stis(dom, ucet, porucha=porucha)
        assert odpoved["ok"] is False, porucha
    assert atribut(dom, STISENE, "stisene") is None
    koniec = int(dom.teraz.timestamp()) + 3600
    dom._udalost("redimo_domov_stisene", {"porucha": "kotol_tlak", "koniec": koniec, "kto": ""})
    assert dom.spusti("redimo_domov_povedz", **kotol)["povedane"]
    dom._udalost("redimo_domov_stisene", {"porucha": "pracka_filter", "koniec": koniec, "kto": ""})
    dym = {**FILTER, "text": "Dym v kuchyni.", "naliehave": True, "vsade": True}
    dom.zmen("input_boolean.redimo_domov_ticho", "on")
    assert dom.spusti("redimo_domov_povedz", **dym)["povedane"]


def test_neznamy_ucet_dieta_ani_hlasova_jednotka_poruchu_nestisia():
    profil = vzor()
    osoby = tuple(uprav(o, pritomnost="person.vzor_dieta") if o.rola == "dieta" else o for o in profil.osoby)
    dieta = "u" + "3" * 6
    dom = hs.hlasny(uprav(profil, osoby=osoby), person__vzor_dieta={"stav": "home", "atributy": {"user_id": dieta}})
    dom.spusti("redimo_domov_povedz", **FILTER)
    for ucet in (dieta, "u" + "9" * 6, None):
        odpoved = stis(dom, ucet)
        assert odpoved["ok"] is False and "dospelý" in odpoved["veta"], ucet
    assert atribut(dom, STISENE, "stisene") is None


def test_porucha_ktora_hodinu_nebola_a_vratila_sa_stisenie_zrusi():
    dom, ucet = s_jankou()
    dom.spusti("redimo_domov_povedz", **FILTER)
    stis(dom, ucet, minuty=7 * 24 * 60)
    # Skončila a o pol hodiny sa vrátila: stále je to tá istá porucha.
    dom._udalost("redimo_domov_porucha", {"porucha": "pracka_filter", "trva": False})
    dom.cakaj(1800)
    assert dom.spusti("redimo_domov_povedz", **FILTER)["stisene"]
    # Skončila a vrátila sa po vyše hodine: to je nová porucha, ozve sa a stíšenie skončí.
    dom._udalost("redimo_domov_porucha", {"porucha": "pracka_filter", "trva": False})
    dom.cakaj(3700)
    assert dom.spusti("redimo_domov_povedz", **FILTER)["povedane"]
    assert "pracka_filter" not in (atribut(dom, STISENE, "stisene") or {})
    assert dom.spusti("redimo_domov_povedz", **FILTER)["povedane"]


def test_pripomienku_vetrania_ohlasuje_vzduch_ako_stisitelnu_poruchu():
    balik, _ = p.vypln(p.bohata(), "vzduch")
    volania = [k["data"]["variables"] for a in balik["automation"] for k in a["actions"]
               if isinstance(k, dict) and isinstance(k.get("target"), dict)
               and k["target"].get("entity_id") == "script.redimo_domov_povedz"]
    assert volania and all(v.get("porucha") == "vzduch_vetranie" and v.get("stisitelne") is True for v in volania)


# --- svetlá ------------------------------------------------------------------------------------

def zelania(d):
    return atribut(d, ZELANIA, "zelania") or {}


def test_vypnute_ziarovky_dostanu_farbu_jednym_povelom():
    d = sp.dom({sp.LAMPA: sp.svetlo("off", "Lampa")})
    assert d.povedz(sp.FARBA, farba="modra", rozsviet="ano", izba="spalna") == "Svetlá v spálni svietia na modro."
    (_, data), = d.sluzby_volane("light.turn_on")
    assert sorted(data["entity_id"]) == sorted([sp.STROP, sp.LAMPA]) and data["hs_color"] == [240, 100]
    assert all(d.stavy[e]["atributy"]["hs_color"] == [240, 100] for e in (sp.STROP, sp.LAMPA))


def test_nedostupna_ziarovka_dostane_posledne_zelanie_ked_sa_ozve():
    d = sp.dom({sp.STROP: sp.svetlo("on", brightness=128), sp.LAMPA: sp.svetlo("on", "Lampa", brightness=128),
                NOCNA: sp.svetlo("unavailable", "Nočná lampa")})
    assert d.povedz(sp.FARBA, farba="modra", izba="spalna") == (
        "Svetlá v spálni svietia na modro. Jedno svetlo je nedostupné: Nočná lampa.")
    (_, data), = d.sluzby_volane("light.turn_on")
    assert sorted(data["entity_id"]) == sorted([sp.STROP, sp.LAMPA])
    assert set(zelania(d)) == {NOCNA} and zelania(d)[NOCNA]["povel"] == "farba"
    d.cakaj(180)
    d.zmen(NOCNA, "on", hs_color=[28, 60], brightness=255)
    d.cakaj(61)
    assert d.stavy[NOCNA]["atributy"]["hs_color"] == [240, 100] and zelania(d) == {}


def test_ziarovka_ktora_sa_ozvala_tesne_pred_koncom_zelanie_dostane():
    """Kontrola beží raz za minútu. Rozhoduje, kedy sa svetlo ozvalo, nie kedy to dom zbadal."""
    d = sp.dom({sp.STROP: sp.svetlo("on", brightness=128), NOCNA: sp.svetlo("unavailable", "Nočná lampa")})
    d.povedz(sp.FARBA, farba="modra", izba="spalna")
    d.cakaj(590)
    d.zmen(NOCNA, "on", hs_color=[28, 60], brightness=255)
    d.cakaj(15)
    assert d.stavy[NOCNA]["atributy"]["hs_color"] == [240, 100] and zelania(d) == {}


def test_neskora_ziarovka_zhasnuta_ostane_zhasnuta_a_stare_zelanie_sa_zabudne():
    d = sp.dom({sp.STROP: sp.svetlo("on", brightness=255), NOCNA: sp.svetlo("unavailable", "Nočná lampa")})
    d.povedz(sp.JAS, povel="jas", hodnota=30, izba="spalna")
    assert zelania(d)[NOCNA]["hodnota"] == 30
    d.zmen(NOCNA, "off")
    d.cakaj(61)
    assert d.states(NOCNA) == "off" and zelania(d) == {}
    # Po desiatich minútach želanie neplatí.
    d.zmen(NOCNA, "unavailable")
    d.povedz(sp.JAS, povel="jas", hodnota=30, izba="spalna")
    d.cakaj(660)
    assert zelania(d) == {}
    d.zmen(NOCNA, "on", brightness=255)
    d.cakaj(61)
    assert sp.jas(d, NOCNA) == 100


def test_zhasnutie_zrusi_zelanie_neskorej_ziarovky():
    d = sp.dom({sp.STROP: sp.svetlo("on", brightness=255), NOCNA: sp.svetlo("unavailable", "Nočná lampa")})
    d.povedz(sp.FARBA, farba="cervena", izba="spalna")
    assert set(zelania(d)) == {NOCNA}
    d.povedz("RedimoDomovSvetlaZhasniVsetky")
    assert zelania(d) == {} and d.states(sp.STROP) == "off"
    d.zmen(NOCNA, "on", hs_color=[28, 60])
    d.cakaj(61)
    assert d.stavy[NOCNA]["atributy"]["hs_color"] == [28, 60]


def test_kratke_vypnutie_alebo_poplach_zrusi_aj_este_nedostupnu_ziarovku():
    d = sp.dom({sp.RELE: "on", NOCNA: sp.svetlo("unavailable")}, {"svetla.spalna": (sp.RELE,)})
    for e in (sp.RELE, "binary_sensor.vzor_plyn"):
        d.povedz(sp.FARBA, farba="modra", izba="spalna")
        assert NOCNA in zelania(d)
        if e == sp.RELE:
            d.zmen(e, "off")
            d.zmen(e, "on")
        else:
            d.zmen(e, "on", device_class="gas")
            d.zmen(e, "off")
        assert not zelania(d)
    d.zmen(NOCNA, "on", brightness=3)
    d.cakaj(61)
    assert sp.jas(d, NOCNA) == 1


def test_neskore_svetlo_dostane_iba_poslednu_farbu_aj_s_jasom():
    d = sp.dom({NOCNA: sp.svetlo("unavailable")})
    for farba in ("modra", "zelena"):
        d.povedz(sp.FARBA, farba=farba, hodnota=30, izba="spalna")
    d.zmen(NOCNA, "on", brightness=3)
    d.cakaj(1)
    assert sp.jas(d, NOCNA) == 30 and atribut(d, NOCNA, "hs_color") == [120, 100]
    assert not zelania(d)
