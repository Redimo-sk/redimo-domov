"""Správanie modulov hlas a svetla vo virtuálnom čase a slovenčina spoločných makier."""
import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import TERAZ, ChybaSluzby, Dom, km, uprav, vyhodnot, vzor

MAKRA = ("{% from 'redimo_domov.jinja' import cas_slovom, teplota_slovom, pocet_slovom, zoznam_slovom, kde, miesto, "
         "svetla_domu, cislo_slovom, niekto_doma, je_noc, je_ticho %}")
POSCHODIA = {"prizemie": ("Prízemie", ["vzor_kuchyna", "vzor_obyvacka"]), "poschodie": ("Poschodie", ["vzor_spalna"])}
NOC = TERAZ.replace(hour=23)


def makro(volanie, stavy=None, teraz=TERAZ, **k):
    return vyhodnot(MAKRA + "{{ " + volanie + " }}", stavy, teraz, **k)


# --- makrá -------------------------------------------------------------------------------------

@pytest.mark.parametrize("volanie, text", [
    ("cas_slovom('06:30')", "je pol siedmej"), ("cas_slovom('00:30')", "je pol jednej"),
    ("cas_slovom('07:15:00', 'o')", "o štvrť na osem"), ("cas_slovom('19:45')", "je trištvrte na osem"),
    ("cas_slovom('14:00')", "sú dve hodiny"), ("cas_slovom('13:05')", "je jedna hodina a päť minút"),
    ("cas_slovom('06:00', 'o')", "o šiestej"), ("cas_slovom('07:05', 'o')", "o siedmej nula päť"),
    ("cas_slovom('07:00', 'na')", "na siedmu"), ("cas_slovom('00:00', 'o')", "o polnoci"),
    ("cas_slovom('20:00', 'o', true)", "o ôsmej večer"), ("cas_slovom(now())", "je šesť hodín"),
    ("cas_slovom('zle')", ""), ("cas_slovom('25:00')", ""), ("cas_slovom('unknown')", ""),
    ("teplota_slovom(21)", "dvadsaťjeden stupňov"), ("teplota_slovom('21.4')", "dvadsaťjeden a pol stupňa"),
    ("teplota_slovom(1)", "jeden stupeň"), ("teplota_slovom(-3)", "mínus tri stupne"), ("teplota_slovom('unknown')", ""),
    ("pocet_slovom(1, 'okno', 'okná', 'okien')", "jedno okno"), ("pocet_slovom(2, 'okno', 'okná', 'okien')", "dve okná"),
    ("pocet_slovom(5, 'okno', 'okná', 'okien')", "päť okien"), ("pocet_slovom(0, 'okno', 'okná', 'okien')", "nula okien"),
    ("zoznam_slovom(['kuchyňa', 'spálňa', 'kúpeľňa'])", "kuchyňa, spálňa a kúpeľňa"),
    ("zoznam_slovom(['kuchyňa'])", "kuchyňa"), ("zoznam_slovom([])", ""), ("cislo_slovom(1999)", "tisícdeväťstodeväťdesiatdeväť"),
    ("kde('kuchyna')", "v kuchyni"), ("kde('vzor_spalna')", "v spálni"), ("kde('prizemie')", "na prízemí"), ("kde('x')", ""),
    ("miesto('na prízemí')", "prizemie"), ("miesto('hore')", "poschodie"), ("miesto('v kuchyni')", "kuchyna"),
    ("miesto('na chate')", ""), ("miesto('')", "")])
def test_slovencina(volanie, text):
    assert makro(volanie, poschodia=POSCHODIA) == text


def test_niekto_doma_len_ked_to_vieme():
    vsetci = p.bohata()
    prec = {o.pritomnost: "not_home" for o in vsetci.osoby}
    jana = vsetci.osoby[0].pritomnost
    assert makro("niekto_doma()", prec, profil=vsetci) == ""
    for stav in ("home", "unknown", "unavailable"):
        assert makro("niekto_doma()", {**prec, jana: stav}, profil=vsetci) == "true"
    assert makro("niekto_doma()", {o.pritomnost: "not_home" for o in vzor().osoby if o.pritomnost}) == "true"  # o Eme nevie
    s_hostom = uprav(vsetci, osoby=(*vsetci.osoby, uprav(vsetci.osoby[0], id="host", rola="host", pritomnost="person.host")))
    assert makro("niekto_doma()", {**prec, "person.host": "unknown"}, profil=s_hostom) == ""
    assert makro("niekto_doma()", {**prec, "person.host": "home"}, profil=s_hostom) == "true"


@pytest.mark.parametrize("od, po, hodina, noc", [("22:00:00", "06:00:00", 23, True), ("22:00:00", "06:00:00", 5, True),
                                                 ("22:00:00", "06:00:00", 6, False), ("01:00:00", "05:00:00", 23, False),
                                                 ("unknown", "06:00:00", 3, False)])
def test_noc_aj_cez_polnoc(od, po, hodina, noc):
    stavy = {"input_datetime.redimo_domov_noc_od": od, "input_datetime.redimo_domov_noc_do": po}
    assert makro("je_noc()", stavy, TERAZ.replace(hour=hodina)) == ("true" if noc else "")


# --- povedz ------------------------------------------------------------------------------------

def hovori(trva=4):
    """Satelit alebo reproduktor, ktorý hlásenie naozaj prehrá."""
    def sluzba(dom, entita, data):
        if entita.startswith("tts."):
            entita = data["media_player_entity_id"]
        ako, potom = ("responding", "idle") if entita.startswith("assist_satellite.") else ("playing", "idle")
        if dom.states(entita) != "unavailable":
            dom._zmen(entita, ako)
            dom.naplanuj(trva, lambda: dom._zmen(entita, potom))
    return sluzba


def pokazene(dom, entita, data):
    raise ChybaSluzby("vzorová porucha")


def hlasny(profil=None, teraz=TERAZ, hlas=p.HLAS, sluzby=None, **stavy):
    profil = profil or vzor()
    zariadenia = {e: "idle" for m in profil.miestnosti for e in (m.satelit, m.reproduktor) if e}
    return Dom(profil, {**zariadenia, "tts.piper": "unknown", "tts.vzor_hlas": "unknown", **{k.replace("__", "."): v for k, v in stavy.items()}},
               teraz, moduly=("hlas",), hlas=hlas,
               sluzby={"assist_satellite.announce": hovori(), "tts.speak": hovori(), **(sluzby or {})})


def zaznelo(dom):
    return [d["entity_id"][0] if s.startswith("assist") else d["media_player_entity_id"]
            for s, d in dom.sluzby_volane("assist_satellite.announce", "tts.speak")]


def napisane(dom):
    return [d["message"] for _, d in dom.sluzby_volane("persistent_notification.create")]


def test_povie_v_miestnosti_satelitom_a_nepise():
    dom = hlasny()
    assert dom.spusti("redimo_domov_povedz", text="Ahoj.", miestnost="kuchyna") == {"povedane": True, "napisane": False}
    assert dom.sluzby_volane("assist_satellite.announce", "tts.speak") == [
        ("assist_satellite.announce", {"message": "Ahoj.", "entity_id": ["assist_satellite.vzor_kuchyna"]})]
    assert napisane(dom) == []


def test_dom_su_miestnosti_s_hlaseniami():
    profil = vzor()
    izby = tuple(uprav(m, hlasenia=m.id != "detska") for m in profil.miestnosti)
    dom = hlasny(uprav(profil, miestnosti=izby))
    dom.spusti("redimo_domov_povedz", text="Ahoj.")
    assert set(zaznelo(dom)) == {"assist_satellite.vzor_kuchyna", "assist_satellite.vzor_obyvacka"}


def test_bez_satelitu_hovori_reproduktor_hlasom_asistentky():
    dom = hlasny(assist_satellite__vzor_kuchyna="unavailable")
    dom.spusti("redimo_domov_povedz", text="Ahoj.", miestnost="kuchyna")
    assert dom.sluzby_volane("assist_satellite.announce", "tts.speak") == [("tts.speak", {
        "media_player_entity_id": "media_player.vzor_reproduktor_kuchyna", "message": "Ahoj.", "language": "sk-SK",
        "options": {"voice": "vzor"}, "entity_id": ["tts.vzor_hlas"]})]


def test_ked_hlas_asistentky_zlyha_ozve_sa_miestny():
    def len_miestny(dom, entita, data):
        if "media_id" not in data:
            raise ChybaSluzby("hlas nejde")
        hovori()(dom, entita, data)
    dom = hlasny(sluzby={"assist_satellite.announce": len_miestny})
    assert dom.spusti("redimo_domov_povedz", text="Čaj & káva?", miestnost="kuchyna")["povedane"]
    posledne = dom.sluzby_volane("assist_satellite.announce")[-1][1]
    assert posledne["media_id"] == "media-source://tts/tts.piper?message=%C4%8Caj%20%26%20k%C3%A1va%3F&language=sk_SK"


def test_ked_nic_nehovori_napise_to_raz():
    dom = hlasny(sluzby={"assist_satellite.announce": pokazene, "tts.speak": pokazene})
    assert dom.spusti("redimo_domov_povedz", text="Ahoj.") == {"povedane": False, "napisane": True}
    assert napisane(dom) == ["Ahoj."]
    # Každá z troch miestností skúsila satelit aj reproduktor oboma hlasmi.
    assert len(zaznelo(dom)) == 12


def test_reproduktor_s_vlozenym_hlasenim_stav_nemeni():
    dom = hlasny(assist_satellite__vzor_kuchyna="unavailable", sluzby={"tts.speak": lambda *a: None},
                 media_player__vzor_reproduktor_kuchyna={"stav": "idle", "atributy": {"supported_features": 1048576}})
    assert dom.spusti("redimo_domov_povedz", text="Ahoj.", miestnost="kuchyna")["povedane"]
    assert len(zaznelo(dom)) == 1


@pytest.mark.parametrize("cas, ticho", [(NOC, "off"), (TERAZ, "on")])
def test_v_noci_a_v_tichu_len_napise_nebezpecenstvo_povie_miestnym_hlasom(cas, ticho):
    dom = hlasny(teraz=cas, input_boolean__redimo_domov_ticho=ticho)
    assert dom.spusti("redimo_domov_povedz", text="Práčka je hotová.") == {"povedane": False, "napisane": True}
    assert zaznelo(dom) == [] and napisane(dom) == ["Práčka je hotová."]
    assert dom.spusti("redimo_domov_povedz", text="Uniká voda.", miestnost="kuchyna", naliehave=True)["povedane"]
    (_, data), = dom.sluzby_volane("assist_satellite.announce")
    assert "media_id" in data and napisane(dom) == ["Práčka je hotová."]


def test_poplach_vsade_zaznie_aj_v_izbe_s_vypnutymi_hlaseniami():
    profil = vzor()
    profil = uprav(profil, miestnosti=tuple(uprav(m, hlasenia=False) for m in profil.miestnosti))
    dom = hlasny(profil, teraz=NOC, input_boolean__redimo_domov_ticho="on", input_boolean__redimo_domov_dovolenka="on")
    assert dom.spusti("redimo_domov_povedz", text="Dym.", miestnost="dom", naliehave=True, vsade=True)["povedane"]
    assert len(set(zaznelo(dom))) == 3
    # Samotné „všade“ nestačí a naliehavé hlásenie bez neho ostáva v izbách so zapnutými hláseniami.
    for polia in ({"vsade": True}, {"naliehave": True}):
        dom = hlasny(profil)
        assert dom.spusti("redimo_domov_povedz", text="Ahoj.", miestnost="dom", **polia)["napisane"] and zaznelo(dom) == []
    assert "vsade" not in p.vypln(profil, "hlas")[0]["script"]["redimo_domov_povedz"]["fields"]       # AI ho nemá


def test_miestnost_bez_zariadenia_a_neznama_miestnost():
    for izba in ("spalna", "neviem"):
        dom = hlasny()
        assert dom.spusti("redimo_domov_povedz", text="Ahoj.", miestnost=izba)["napisane"] and zaznelo(dom) == []
        dom.spusti("redimo_domov_povedz", text="Uniká voda.", miestnost=izba, naliehave=True)
        assert len(zaznelo(dom)) == 3                                    # nebezpečenstvo ide do celého domu


def test_dve_hlasenia_sa_neprekrikuju_a_stare_sa_napise():
    dom = hlasny(sluzby={"assist_satellite.announce": hovori(40)})
    for text in ("Prvá.", "Druhá.", "Tretia."):
        dom._skript("script.redimo_domov_povedz", {"text": text, "miestnost": "kuchyna"})
    dom.cakaj(200)
    casy = {d["message"]: s for s, sluzba, d in dom.volania if sluzba == "assist_satellite.announce"}
    assert set(casy) == {"Prvá.", "Druhá."} and casy["Druhá."] - casy["Prvá."] >= 40
    assert napisane(dom) == ["Tretia."]                                  # čakala by viac než minútu


def test_prazdna_sprava_nic_nerobi():
    dom = hlasny()
    dom.spusti("redimo_domov_povedz", text="  ")
    dom.spusti("redimo_domov_napis", text="")
    assert zaznelo(dom) == napisane(dom) == []


def test_chudobna_domacnost_aspon_napise():
    dom = Dom(p.chudobna(), moduly=("hlas",))
    assert dom.spusti("redimo_domov_povedz", text="Ahoj.", miestnost="kuchyna") == {"povedane": False, "napisane": True}
    assert napisane(dom) == ["Ahoj."]


def test_pise_do_telefonov_a_chybny_nezastavi_dalsi():
    profil = vzor()
    profil = uprav(profil, roly={**profil.roly, "oznamenia.telefony": ("notify.sluzba_jana", "notify.telefon_peter")})
    dom = hlasny(profil, sluzby={"notify.sluzba_jana": pokazene}, notify__telefon_peter="unknown")
    dom.spusti("redimo_domov_napis", text="Ahoj.")
    dom.cakaj(1)
    assert dom.sluzby_volane("notify.sluzba_jana", "notify.send_message") == [
        ("notify.sluzba_jana", {"title": "Kardea", "message": "Ahoj."}),
        ("notify.send_message", {"title": "Kardea", "message": "Ahoj.", "entity_id": ["notify.telefon_peter"]})]
    assert napisane(dom) == [] and dom.chyby
    nedostupny = hlasny(uprav(profil, roly={"oznamenia.telefony": "notify.telefon_peter"}), notify__telefon_peter="unavailable")
    nedostupny.spusti("redimo_domov_napis", text="Ahoj.")
    assert napisane(nedostupny) == ["Ahoj."]


def test_tichy_rezim_a_dovolenka_hlasom():
    dom = hlasny()
    dom.povedz("RedimoDomovHlasTichoZapni")
    assert dom.states("input_boolean.redimo_domov_ticho") == "on"
    assert dom.povedz("RedimoDomovHlasTichoVypni") == "Tichý režim je vypnutý."
    assert "začnem hovoriť o šiestej" in hlasny(teraz=NOC).povedz("RedimoDomovHlasTichoVypni")
    dom.povedz("RedimoDomovHlasDovolenkaZapni")
    assert dom.states("input_boolean.redimo_domov_dovolenka") == "on"
    assert dom.povedz("RedimoDomovHlasDovolenkaVypni") == "Dovolenka je vypnutá. Vitajte doma."
    assert dom.states("input_boolean.redimo_domov_dovolenka") == "off"


# --- predstavenie asistentky -------------------------------------------------------------------

VETA = ("Ešte sa predstavím. Som Kardea, hlasová asistentka s umelou inteligenciou. Môžem sa mýliť, "
        "dôležité veci si preto overte.")
ZNAME, IZBY = "input_text.redimo_domov_predstavenie_osoby", "input_text.redimo_domov_predstavenie_izby"
RANO = TERAZ.replace(day=15, hour=8)


def rozhovor(dom, izba="kuchyna"):
    """Človek osloví jednotku a tá mu odpovie."""
    for stav in ("listening", "processing", "responding", "idle"):
        dom.zmen(f"assist_satellite.vzor_{izba}", stav)
    dom.cakaj(10)


def povedane(dom):
    """Kde a čo jednotka ohlásila."""
    return [(d["entity_id"][0].rsplit("_", 1)[1], d["message"]) for _, d in dom.sluzby_volane("assist_satellite.announce")]


def pokracuje(dom, profil=None, teraz=None):
    """Tá istá domácnosť po novom nasadení: pomocníci si pamätajú, čo mali."""
    pamat = {k.replace(".", "__"): dom.states(k) for k in (ZNAME, IZBY)}
    return hlasny(profil or dom.profil, teraz or dom.teraz, **pamat)


def s_novou_osobou(profil):
    return uprav(profil, osoby=(*profil.osoby, uprav(profil.osoby[1], id="novy")))


def bez_jednotky(profil=None):
    profil = profil or vzor()
    return uprav(profil, miestnosti=tuple(uprav(m, satelit=None) for m in profil.miestnosti))


def test_po_prvom_rozhovore_sa_v_miestnosti_predstavi_raz():
    dom = hlasny()
    rozhovor(dom)
    assert povedane(dom) == [("kuchyna", VETA)] and napisane(dom) == []
    rozhovor(dom)                                                        # druhý rozhovor už nie
    assert povedane(dom) == [("kuchyna", VETA)]
    rozhovor(dom, "obyvacka")                                            # v ďalšej miestnosti áno
    assert povedane(dom) == [("kuchyna", VETA), ("obyvacka", VETA)]


def test_meno_a_tykanie_z_profilu():
    profil = vzor()
    dom = hlasny(uprav(profil, asistentka=uprav(profil.asistentka, meno="Iris", oslovovanie="tykanie")))
    rozhovor(dom)
    assert povedane(dom) == [("kuchyna", VETA.replace("Kardea", "Iris").replace("overte", "over"))]


def test_hlasenie_domu_nie_je_rozhovor():
    dom = hlasny()
    dom.spusti("redimo_domov_povedz", text="Ahoj.", miestnost="kuchyna")
    dom.cakaj(60)
    assert povedane(dom) == [("kuchyna", "Ahoj.")] and napisane(dom) == []


def test_necaka_do_reci_ked_jednotka_hned_pocuva_dalej():
    dom = hlasny()
    satelit = "assist_satellite.vzor_kuchyna"
    for stav in ("listening", "processing", "responding", "idle", "listening"):
        dom.zmen(satelit, stav)
    dom.cakaj(20)
    assert povedane(dom) == []
    dom.zmen(satelit, "idle")                                            # človek už nič nepovedal
    dom.cakaj(10)
    assert povedane(dom) == [("kuchyna", VETA)]


def test_ked_jednotka_neskonci_nic_si_nepoznaci():
    dom = hlasny()
    for stav in ("listening", "processing", "responding", "unavailable"):
        dom.zmen("assist_satellite.vzor_kuchyna", stav)
    dom.cakaj(700)
    assert povedane(dom) == [] and napisane(dom) == [] and "kuchyna" not in dom.states(IZBY)


@pytest.mark.parametrize("teraz, ticho", [(NOC, "off"), (TERAZ, "on")])
def test_v_noci_a_v_tichu_pocka_na_rozhovor_cez_den(teraz, ticho):
    dom = hlasny(teraz=teraz, input_boolean__redimo_domov_ticho=ticho)
    rozhovor(dom)
    rozhovor(dom)
    assert povedane(dom) == [] and napisane(dom) == []
    assert dom.states(IZBY).split()[0] == "?kuchyna" and len(dom.states(IZBY).split()) == 2
    rano = pokracuje(dom, teraz=RANO)
    rozhovor(rano)
    assert povedane(rano) == [("kuchyna", VETA)] and rano.states(IZBY) == "kuchyna"
    rano.cakaj(90000)
    assert napisane(rano) == []


def test_po_dni_cakania_to_napise_raz():
    dom = hlasny(teraz=NOC, input_boolean__redimo_domov_ticho="on")
    rozhovor(dom)
    rozhovor(dom, "obyvacka")
    dom.cakaj(23 * 3600)
    assert napisane(dom) == []
    dom.cakaj(2 * 3600)
    assert napisane(dom) == [VETA] and povedane(dom) == []
    assert sorted(dom.states(IZBY).split()) == ["kuchyna", "obyvacka"]
    dom.cakaj(90000)
    dom.zmen("input_boolean.redimo_domov_ticho", "off")
    rozhovor(dom)
    assert napisane(dom) == [VETA] and povedane(dom) == []


def test_cakajuca_miestnost_ostane_ked_druha_uz_pocula():
    dom = hlasny(teraz=NOC)
    rozhovor(dom, "obyvacka")
    rano = pokracuje(dom, teraz=RANO)
    rozhovor(rano)
    assert povedane(rano) == [("kuchyna", VETA)]
    assert "?obyvacka" in rano.states(IZBY).split() and "@" in rano.states(IZBY)


def test_po_pribudnuti_osoby_sa_predstavi_znova_v_kazdej_miestnosti():
    dom = hlasny()
    rozhovor(dom)
    rozhovor(dom, "obyvacka")
    novy = pokracuje(dom, s_novou_osobou(dom.profil))
    novy.cakaj(600)
    assert povedane(novy) == []                                          # čaká na rozhovor
    for izba in ("kuchyna", "obyvacka", "kuchyna"):
        rozhovor(novy, izba)
    assert povedane(novy) == [("kuchyna", VETA), ("obyvacka", VETA)]
    assert novy.states(ZNAME) == "jana peter ema novy"


def test_odobratie_osoby_ani_restart_to_nezopakuju():
    dom = hlasny()
    rozhovor(dom)
    mensia = pokracuje(dom, uprav(dom.profil, osoby=dom.profil.osoby[:2]))
    mensia.start()
    mensia.cakaj(600)
    rozhovor(mensia)
    assert povedane(mensia) == [] and napisane(mensia) == []
    assert mensia.states(ZNAME) == "jana peter"
    po_restarte = pokracuje(mensia)
    po_restarte.start()
    rozhovor(po_restarte)
    assert povedane(po_restarte) == []


def test_dom_bez_jednotky_to_dostane_raz_pisomne():
    dom = hlasny(bez_jednotky())
    dom.zmen("media_player.vzor_reproduktor_kuchyna", "playing")
    dom.start()
    dom.cakaj(90000)
    assert napisane(dom) == [VETA] and povedane(dom) == []
    po_restarte = pokracuje(dom)
    po_restarte.start()
    po_restarte.cakaj(600)
    assert napisane(po_restarte) == []
    novy = pokracuje(po_restarte, s_novou_osobou(dom.profil))
    novy.cakaj(600)
    assert napisane(novy) == [VETA]


def test_po_nasadeni_to_napise_hned():
    dom = hlasny(bez_jednotky())
    dom._udalost("automation_reloaded", {})
    dom._bez()
    assert napisane(dom) == [VETA]


def test_bez_nacitanych_pomocnikov_nic_neposle():
    for stav in (None, "unavailable"):
        dom = hlasny(bez_jednotky())
        if stav is None:
            del dom.stavy[IZBY]
        else:
            dom.stavy[IZBY]["stav"] = stav
        dom.start()
        dom.cakaj(600)
        assert napisane(dom) == []


def test_nedorucene_predstavenie_nie_je_vybavene():
    dom = hlasny()
    dom.skripty["redimo_domov_povedz"] = {"mode": "parallel", "sequence": [
        {"variables": {"vysledok": {"povedane": False, "napisane": False}}}, {"stop": "Nič.", "response_variable": "vysledok"}]}
    rozhovor(dom)
    assert dom.states(IZBY).startswith("?kuchyna @")                     # nezaznelo, po dni príde písomne
    dom.cakaj(25 * 3600)
    assert napisane(dom) == [VETA] and dom.states(IZBY) == "kuchyna"


def test_velka_domacnost_sa_predstavi_v_kazdej_miestnosti():
    profil = vzor()
    osoby = tuple(uprav(profil.osoby[0], id=f"osoba_{i:02d}".ljust(24, "x")) for i in range(14))
    izby = tuple(uprav(profil.miestnosti[1], id=f"izba_{i:02d}".ljust(24, "x"), satelit=f"assist_satellite.vzor_i{i:02d}",
                       oblast_ha=f"vzor_{i}") for i in range(12))
    dom = hlasny(uprav(profil, osoby=osoby, miestnosti=izby))
    for i in (*range(12), 11):
        rozhovor(dom, f"i{i:02d}")
    assert [izba for izba, _ in povedane(dom)] == [f"i{i:02d}" for i in range(12)]
    assert len(dom.states(IZBY).split()) == 12 and len(dom.states(ZNAME).split()) == 14


def test_domacnost_ktora_vyrastla_dostane_znacky():
    profil = vzor()
    izby = [uprav(profil.miestnosti[1], id=f"izba_{i:02d}".ljust(24, "x"), satelit=f"assist_satellite.vzor_i{i:02d}",
                  oblast_ha=f"vzor_{i}") for i in range(12)]
    mala = hlasny(uprav(profil, miestnosti=tuple(izby[:9])))
    for i in range(9):
        rozhovor(mala, f"i{i:02d}")
    assert len(mala.states(IZBY)) > 220
    velka = pokracuje(mala, uprav(profil, miestnosti=tuple(izby)))
    for i in range(12):
        rozhovor(velka, f"i{i:02d}")
    assert [izba for izba, _ in povedane(velka)] == [f"i{i:02d}" for i in range(12)] and len(velka.states(IZBY)) < 80


def test_dlhe_zoznamy_sa_zmestia_do_pomocnikov():
    profil = vzor()
    osoby = tuple(uprav(profil.osoby[0], id=f"osoba_{i:02d}".ljust(24, "x")) for i in range(14))
    izby = tuple(uprav(profil.miestnosti[1], id=f"izba_{i:02d}".ljust(24, "x"), satelit=f"assist_satellite.vzor_i{i:02d}",
                       oblast_ha=f"vzor_{i}") for i in range(12))
    dom = hlasny(uprav(profil, osoby=osoby, miestnosti=izby), teraz=NOC)
    for i in range(12):
        rozhovor(dom, f"i{i:02d}")
    assert len(dom.states(IZBY)) <= 255
    dom.cakaj(600)
    assert len(dom.states(ZNAME)) <= 255
    assert len([1 for _, sluzba, d in dom.volania if sluzba == "input_text.set_value" and ZNAME in d["entity_id"]]) == 1


def test_predstavenie_sa_neda_vypnut_ani_nastavit():
    balik = p.vypln(vzor(), "hlas")[0]
    automatizacie = {a["id"]: a for a in balik["automation"]}
    assert len(balik["input_text"]) == 2 and set(automatizacie) == {"redimo_domov_predstavenie", "redimo_domov_jednotka_strazca"}
    assert automatizacie["redimo_domov_predstavenie"]["initial_state"] is True
    assert not [e for e, _ in p.nacitane()["hlas"].nastavenia if "predstav" in e]


def test_na_otazku_kto_to_je_povie_pravdu():
    assert hlasny().povedz("RedimoDomovHlasKtoSom") == "Som Kardea, hlasová asistentka s umelou inteligenciou."


# hassil tu nemusí byť, preto stačí preklad vzoru na regulárny výraz s voľnými medzerami.
def test_vety_na_otazku_kto_to_je():
    vety = p.vypln(vzor(), "hlas")[1]

    def vyraz(veta):
        veta = re.sub(r"<(\w+)>", lambda m: vety["expansion_rules"][m[1]], veta)
        return veta.replace("(", "(?:").replace("[", "(?:").replace("]", ")?").replace(" ", " ?")

    vzory = [vyraz(v) for d in vety["intents"]["RedimoDomovHlasKtoSom"]["data"] for v in d["sentences"]]
    vzorky = json.loads((p.nacitane()["hlas"].cesta / "vzorky.json").read_text("utf-8"))
    assert {"si človek", "si robot", "si umelá inteligencia", "s kým sa rozprávam"} <= {
        v["veta"] for v in vzorky if v["zamer"] == "RedimoDomovHlasKtoSom"}
    for v in vzorky:
        for text in (v["veta"], km.bez_diakritiky(v["veta"])):
            assert any(re.fullmatch(x, text) for x in vzory) == (v["zamer"] == "RedimoDomovHlasKtoSom"), text


# --- svetlá na povel ---------------------------------------------------------------------------

SVETLA = {
    "light.kuchyna": {"stav": "on", "oblast": "vzor_kuchyna", "atributy": {"friendly_name": "Kuchynské"}},
    "light.spalna": {"stav": "off", "oblast": "vzor_spalna", "atributy": {"friendly_name": "Nočná lampa"}},
    "light.chodba": {"stav": "on", "atributy": {"friendly_name": "Chodba"}},
    "light.skryte": {"stav": "on", "skryte": True},
    "light.kruzok": {"stav": "on", "oblast": "vzor_kuchyna", "zariadenie": "jednotka"},
    "assist_satellite.vzor_kuchyna": {"stav": "idle", "zariadenie": "jednotka"},
}


def svietiaci(stavy=None, roly=None, profil=None, teraz=TERAZ, **k):
    profil = profil or vzor()
    profil = uprav(profil, roly=roly or {})
    return Dom(profil, {**SVETLA, **(stavy or {})}, teraz, moduly=("hlas", "svetla"), poschodia=POSCHODIA, **k)


def svietia(dom):
    return {e for e, s in dom.stavy.items() if e.startswith(("light.", "switch.")) and s["stav"] == "on"}


def test_zhasni_vsetko():
    dom = svietiaci({"switch.rele": {"stav": "on", "atributy": {"friendly_name": "Relé"}}}, {"svetla.spalna": "switch.rele"})
    assert dom.povedz("RedimoDomovSvetlaZhasniVsetky") == "Zhasla som všetky svetlá."
    assert svietia(dom) == {"light.skryte", "light.kruzok"}
    assert dom.povedz("RedimoDomovSvetlaZhasniVsetky") == "Nič nesvieti."


def test_zhasni_prizna_co_nezhaslo_co_nechalo_a_co_nevidi():
    dom = svietiaci({"light.akvarium": {"stav": "on", "atributy": {"friendly_name": "Akvárium"}},
                     "light.mrtve": {"stav": "unavailable", "atributy": {"friendly_name": "Terasa"}}},
                    {"svetla.nezhasinat": "light.akvarium"})
    dom.pokazene.add("light.chodba")
    assert dom.povedz("RedimoDomovSvetlaZhasniVsetky") == (
        "Nepodarilo sa mi zhasnúť jedno svetlo. Svietiť ostáva Akvárium. Jedno svetlo je nedostupné: Terasa.")
    assert "light.akvarium" in svietia(dom)


def test_poschodie_z_home_assistanta():
    dom = svietiaci()
    assert dom.povedz("RedimoDomovSvetlaZhasniPoschodie", poschodie="prizemie") == "Zhasla som svetlá na prízemí."
    assert "light.chodba" in svietia(dom) and "light.kuchyna" not in svietia(dom)
    assert dom.povedz("RedimoDomovSvetlaZhasniPoschodie", poschodie="prizemie") == "Svetlá na prízemí už sú zhasnuté."
    assert dom.povedz("RedimoDomovSvetlaZapniPoschodie", poschodie="hore") == "Zapla som svetlá na poschodí."
    assert "light.spalna" in svietia(dom)
    assert dom.povedz("RedimoDomovSvetlaZapniPoschodie", poschodie="podkrovie") == (
        "Neviem, kde to je. Poschodia, ktoré poznám: Prízemie a Poschodie.")
    assert len(dom.sluzby_volane("homeassistant.turn_on")) == 1


def test_skript_pre_ai_pozna_miestnost_menom_a_bez_miesta_nezapne_dom():
    dom = svietiaci()
    assert dom.spusti("redimo_domov_svetla_zapni", kde="Spálňa") == {"ok": True, "veta": "Zapla som svetlá v spálni."}
    assert dom.spusti("redimo_domov_svetla_zapni")["ok"] is False
    assert dom.spusti("redimo_domov_svetla_zapni", kde="detska")["veta"] == "Nevidím v detskej izbe žiadne svetlo."
    dom.pokazene.add("light.spalna")
    dom.stavy["light.spalna"]["stav"] = "off"
    assert dom.spusti("redimo_domov_svetla_zapni", kde="spalna")["veta"] == "Nepodarilo sa mi zapnúť v spálni jedno svetlo."


def test_stav_izby_a_co_svieti():
    dom = svietiaci()
    assert dom.povedz("RedimoDomovSvetlaStavIzby", izba="kuchyna") == "Áno, v kuchyni svieti jedno svetlo."
    assert dom.povedz("RedimoDomovSvetlaStavIzby", izba="spalna") == "Nie, v spálni nič nesvieti."
    assert dom.povedz("RedimoDomovSvetlaStavIzby", izba="kupelna") == "Nevidím v kúpeľni žiadne svetlo."
    assert dom.povedz("RedimoDomovSvetlaKtoreSvietia") == "Svieti sa v kuchyni. Mimo izieb svieti Chodba."
    dom.zmen("light.spalna", "unavailable")
    assert dom.povedz("RedimoDomovSvetlaStavIzby", izba="spalna") == "Neviem. Jedno svetlo je nedostupné: Nočná lampa."
    dom.povedz("RedimoDomovSvetlaZhasniVsetky")
    assert dom.povedz("RedimoDomovSvetlaKtoreSvietia") == "Nič nesvieti. Jedno svetlo je nedostupné: Nočná lampa."


# --- pohyb -------------------------------------------------------------------------------------

POHYB, LAMPA = "binary_sensor.pohyb", "light.spalna"
STAV = "input_select.redimo_domov_svetla_stav_spalna"


def chodba(roly=None, **stavy):
    return svietiaci({POHYB: "off", "sun.sun": {"stav": "below_horizon", "atributy": {"elevation": -10}},
                      **{k.replace("__", "."): v for k, v in stavy.items()}}, {"svetla.pohyb_spalna": POHYB, **(roly or {})})


def pohni(dom, trva=5):
    dom.zmen(POHYB, "on")
    dom.cakaj(trva)
    dom.zmen(POHYB, "off")


def test_pohyb_v_tme_rozsvieti_a_po_troch_minutach_zhasne():
    dom = chodba()
    pohni(dom)
    assert dom.states(LAMPA) == "on" and dom.states(STAV) == "rozsvietila automatika"
    dom.cakaj(170)
    assert dom.states(LAMPA) == "on"
    pohni(dom)                                                           # ďalší pohyb čas predĺži
    dom.cakaj(170)
    assert dom.states(LAMPA) == "on"
    dom.cakaj(75)
    assert dom.states(LAMPA) == "off" and dom.states(STAV) == "zhasnuté"
    pohni(dom)
    assert dom.states(LAMPA) == "on"                                     # a znova rozsvieti
    assert "light.kuchyna" in svietia(dom)                               # iných izieb sa nedotkne


def test_za_svetla_ani_ked_je_vypnuta_nerozsvieti():
    slnko = {"stav": "above_horizon", "atributy": {"elevation": 30}}
    for dom in (chodba(sun__sun=slnko), chodba(input_boolean__redimo_domov_svetla_pohyb="off")):
        pohni(dom)
        assert dom.states(LAMPA) == "off"


def test_jas_ma_prednost_pred_slnkom():
    roly = {"svetla.jas_spalna": "sensor.jas"}
    slnko = {"stav": "above_horizon", "atributy": {"elevation": 30}}
    for jas, slnko_, ma in (("20", slnko, "on"), ("300", None, "off"), ("unavailable", slnko, "off"), ("unavailable", None, "on")):
        dom = chodba(roly, sensor__jas=jas, **({"sun__sun": slnko_} if slnko_ else {}))
        pohni(dom)
        assert dom.states(LAMPA) == ma, jas


def test_rucne_zapnute_svieti_aspon_dvakrat_tak_dlho():
    dom = chodba()
    pohni(dom, 1)
    dom.cakaj(600)
    dom.zmen(LAMPA, "on")
    assert dom.states(STAV) == "rozsvietil človek"
    dom.cakaj(355)
    assert dom.states(LAMPA) == "on"
    dom.cakaj(70)
    assert dom.states(LAMPA) == "off"


def test_rucne_zhasnute_sa_pri_pohybe_nerozsvieti_kym_izba_nebola_prazdna():
    dom = chodba()
    pohni(dom)
    dom.zmen(LAMPA, "off")
    assert dom.states(STAV) == "zhasol človek"
    for _ in range(4):
        dom.cakaj(120)
        pohni(dom)
        assert dom.states(LAMPA) == "off"
    dom.cakaj(430)
    pohni(dom)
    assert dom.states(LAMPA) == "on"


def test_nedostupny_snimac_nezhasina():
    dom = chodba()
    pohni(dom)
    dom.zmen(POHYB, "unavailable")
    dom.cakaj(3600)
    assert dom.states(LAMPA) == "on"


def test_rozsvecuje_len_svetla_z_roly_a_necha_nezhasinat():
    dom = chodba({"svetla.spalna": "switch.strop", "svetla.nezhasinat": "light.akvarium"},
                 switch__strop={"stav": "off", "oblast": "vzor_spalna"},
                 light__akvarium={"stav": "on", "oblast": "vzor_spalna"})
    pohni(dom)
    assert dom.states("switch.strop") == "on" and dom.states(LAMPA) == "off"
    dom.cakaj(300)
    assert dom.states("switch.strop") == "off" and dom.states("light.akvarium") == "on"


def test_nesplneny_povel_sa_nezasekne():
    dom = chodba()
    dom.pokazene.add(LAMPA)
    pohni(dom)
    dom.cakaj(180)
    assert dom.states(LAMPA) == "off" and dom.states(STAV) == "zhasnuté"
    dom.pokazene.clear()
    pohni(dom)
    assert dom.states(LAMPA) == "on"


def test_svetlo_ktore_nezhaslo_skusi_zhasnut_znova():
    dom = chodba()
    pohni(dom)
    dom.pokazene.add(LAMPA)
    dom.cakaj(310)
    assert dom.states(LAMPA) == "on" and dom.states(STAV) == "rozsvietil človek"
    dom.pokazene.clear()
    dom.cakaj(420)
    assert dom.states(LAMPA) == "off"


# --- prázdny dom a noc -------------------------------------------------------------------------

def opusteny(stavy=None, roly=None):
    vsetci = p.bohata()
    osoby = tuple(uprav(o, pritomnost=f"person.{o.id}") for o in vsetci.osoby)
    dom = svietiaci({**{o.pritomnost: "home" for o in osoby}, **(stavy or {})}, roly, uprav(vsetci, osoby=osoby))
    dom.cakaj(60)
    return dom, [o.pritomnost for o in osoby]


def odidu(dom, osoby):
    for o in osoby:
        dom.zmen(o, "not_home")


def test_prazdny_dom_zhasne_po_desiatich_minutach_a_potom_uz_nie():
    dom, osoby = opusteny({"light.akvarium": "on"}, {"svetla.nezhasinat": "light.akvarium"})
    odidu(dom, osoby[:-1])
    dom.cakaj(1200)
    assert "light.kuchyna" in svietia(dom)                               # jeden je ešte doma
    odidu(dom, osoby[-1:])
    dom.cakaj(300)
    dom.zmen("light.spalna", "on")                                       # niekto zasvietil na diaľku
    dom.cakaj(290)
    assert "light.kuchyna" in svietia(dom)
    dom.cakaj(3600)
    assert svietia(dom) == {"light.skryte", "light.kruzok", "light.akvarium", "light.spalna"}


def test_prazdny_dom_nezhasne_ked_sa_vratia_vypnu_to_alebo_sa_niekto_hybe():
    dom, osoby = opusteny()
    odidu(dom, osoby)
    dom.cakaj(540)
    dom.zmen(osoby[0], "home")
    dom.cakaj(1200)
    assert "light.kuchyna" in svietia(dom)
    dom, osoby = opusteny({"input_boolean.redimo_domov_svetla_prazdny_dom": "off"})
    odidu(dom, osoby)
    dom.cakaj(1200)
    assert "light.kuchyna" in svietia(dom)
    dom, osoby = opusteny({POHYB: "off"}, {"svetla.pohyb_spalna": POHYB})
    odidu(dom, osoby)
    dom.cakaj(400)
    pohni(dom)
    dom.cakaj(400)
    assert "light.kuchyna" in svietia(dom)
    dom.cakaj(600)
    assert "light.kuchyna" not in svietia(dom)                           # pohyb ustal


def test_prazdny_dom_po_restarte_dobehne():
    dom, osoby = opusteny()
    for o in osoby:
        dom.stavy[o]["stav"] = "not_home"
    dom._sleduj()
    dom._drzi.clear()                                                    # reštart zabudol, že sa počítalo
    dom.start()
    dom.cakaj(500)
    assert "light.kuchyna" in svietia(dom)
    dom.cakaj(200)
    assert "light.kuchyna" not in svietia(dom)


def nocny(teraz, roly=None, **stavy):
    return svietiaci({"input_boolean.redimo_domov_svetla_noc": "on", **{k.replace("__", "."): v for k, v in stavy.items()}},
                     roly, teraz=teraz)


PRED_JEDNOU = datetime(2026, 1, 15, 0, 58, tzinfo=timezone.utc)


def test_v_noci_zhasne_zabudnute_raz():
    dom = nocny(PRED_JEDNOU)
    dom.zmen("light.spalna", "on")                                       # zasvietené pred chvíľou
    dom.cakaj(180)
    assert svietia(dom) & {"light.kuchyna", "light.spalna", "light.chodba"} == {"light.spalna"}
    dom.zmen("light.kuchyna", "on")
    dom.cakaj(3600)
    assert "light.kuchyna" in svietia(dom)                               # druhý raz tú noc už nie
    dom.start()                                                          # ani po reštarte
    dom.cakaj(1900)
    assert "light.kuchyna" in svietia(dom)
    vypnute = nocny(PRED_JEDNOU, input_boolean__redimo_domov_svetla_noc="off")
    vypnute.cakaj(180)
    assert "light.kuchyna" in svietia(vypnute)


def test_v_noci_necha_izbu_kde_je_pohyb():
    dom = nocny(PRED_JEDNOU, {"svetla.pohyb_kuchyna": POHYB}, binary_sensor__pohyb="on",
                input_boolean__redimo_domov_svetla_pohyb="off")
    dom.cakaj(180)
    assert "light.kuchyna" in svietia(dom) and "light.chodba" not in svietia(dom)


@pytest.mark.parametrize("po_hodinach, zhasne", [(1, True), (5, False)])
def test_zmeskana_noc_dobehne_len_kym_ma_zmysel(po_hodinach, zhasne):
    dom = nocny(PRED_JEDNOU + timedelta(hours=po_hodinach))
    dom.start()
    dom.cakaj(60)
    assert "light.kuchyna" in svietia(dom)
    dom.cakaj(1900)
    assert ("light.kuchyna" not in svietia(dom)) is zhasne


# --- pomocník ----------------------------------------------------------------------------------

def test_pomocnik_vracia_druhy_hodnot_a_neznamu_vec_ohlasi():
    stavy = {"light.a": "on", "sensor.t": {"stav": "21.5", "atributy": {"x": [1]}}}
    assert vyhodnot("{{ is_state('light.a', 'on') }}", stavy) is True
    assert vyhodnot("{{ states('sensor.t') }}", stavy) == 21.5 and vyhodnot("{{ '007' }}", {}) == "007"
    assert vyhodnot("{{ states.light | map(attribute='entity_id') | list }}", stavy) == ["light.a"]
    assert vyhodnot("{{ 'x' if false }}|{{ states('light.nie') }}", stavy) == "|unknown"
    assert vyhodnot("{{ cislo + 1 }}", {}, cislo=2) == 3
    with pytest.raises(p.jinja2.UndefinedError):
        vyhodnot("{{ preklep }}", {})
    assert km.MAKRA_SUBOR == "redimo_domov.jinja"
