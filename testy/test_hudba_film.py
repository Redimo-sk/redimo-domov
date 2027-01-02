"""Hudba v skupine, po zastavení a pri filme vo virtuálnom čase."""
from datetime import timedelta

from testy import pomoc_moduly as p
from testy.test_modul_hudba import Dom, EXPRES, KUCHYNA, OBYVACKA, TV, VSETKO, hra

SKUPINA = "media_player.vzor_skupina"
FILM = "sensor.redimo_domov_tv_pozeranie"


def skupina(stav="idle"):
    d = Dom({SKUPINA: {"stav": stav, "atributy": {"supported_features": VSETKO, "entity_id": [KUCHYNA, OBYVACKA]}}},
            profil=p.uprav(p.vzor(), roly={"hudba.skupina": SKUPINA}))
    d.skutocna[SKUPINA] = 0.5
    return d


def test_skupina_hra_raz_hlasitost_kazdemu_a_pri_vypadku_jedna_nahrada():
    d = skupina()
    assert "všade" in d.povel("Pusti", izba="dom", stanica="expres")
    d.cakaj(12)
    assert d.pustene(SKUPINA) == EXPRES[:1] and not d.pustene() and not d.pustene(OBYVACKA)
    assert "zastaviť" in d.povel("Pusti", stanica="expres")
    d.povel("Hlasitost", smer="tichsie", izba="dom")
    assert d.hlasitosti() == d.hlasitosti(OBYVACKA) == [0.4] and not d.hlasitosti(SKUPINA)
    d.zmen(SKUPINA, "unavailable")
    d.cakaj(15)
    assert d.pustene() + d.pustene(OBYVACKA) == EXPRES[:1]


def test_nedostupna_skupina_a_cudzia_hudba():
    d = skupina("unavailable")
    d.povel("Pusti", izba="dom", stanica="expres")
    d.cakaj(12)
    assert d.pustene() == EXPRES[:1] and not d.pustene(SKUPINA)
    d = skupina()
    d.zmen(KUCHYNA, "playing", media_content_id="vlastna")
    assert "Nechám" in d.povel("Pusti", izba="dom", stanica="expres")
    assert not d.pustene(SKUPINA)


def test_pokracovanie_stanice_z_inej_izby_a_hranica_styroch_hodin():
    d = hra(Dom())
    d.povel("Zastav")
    assert "filme alebo" in d.povel("Pokracuj", co="neurcene")
    t = d.teraz
    d.teraz = t + timedelta(seconds=14399)
    assert "Expres v kuchyni" in d.povel("Pokracuj", "vzor_obyvacka", co="hudba")
    d.cakaj(12)
    assert d.pustene() == EXPRES[:1] * 2 and not d.pustene(OBYVACKA)
    assert "štyri hodiny" in d.povel("Pokracuj", co="hudba")


def test_pokracovanie_tej_istej_skladby_a_zmazana_skladba():
    d = hra(Dom(), co="hudba")
    d.povel("Zastav")
    d.povel("Pokracuj", co="hudba")
    d.cakaj(12)
    assert len(d.pustene()) == 2 and d.pustene()[0] == d.pustene()[1]
    d.povel("Zastav")
    d.pesnicky = ("Iná.mp3",)
    assert "už nevidím" in d.povel("Pokracuj", co="hudba")


def test_film_v_kuchyni_inde_neprekaza_a_pauza_ma_prednost():
    d = Dom({TV: {"stav": "paused", "oblast": "vzor_kuchyna", "atributy": {"supported_features": 16384}}},
            profil=p.uprav(p.vzor(), roly={"tv.televizory": (TV,)}, suhlasy={"tv_pozeranie": True}),
            moduly=("hlas", "tv", "hudba"))
    d.zmen(FILM, "pozera", televizory={TV: {"stav": "pozera"}})
    d.sluzby["media_player.media_play"] = lambda dom, e, data: dom._zmen(e, "playing")
    assert "televízore" in d.povel("Pusti", stanica="expres")
    assert d.povel("Pokracuj", co="neurcene") == "Pokračujem."
    assert "v obývačke" in d.povel("Pusti", izba="obyvacka", stanica="expres")
    d.cakaj(12)
    assert d.pustene(OBYVACKA) == EXPRES[:1] and not d.pustene()
    d.zmen(FILM, "neviem", televizory={TV: {"stav": "neviem"}})
    assert "televízore" in d.spusti("redimo_domov_hudba_pusti", miestnost="kuchyna", automaticky=True)["odpoved"]
    hra(d)
