"""Správanie modulov hlas a svetla vo virtuálnom čase a slovenčina spoločných makier."""
import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from rd import licencie
from testy import pomoc_moduly as p
from testy.pomoc_moduly import TERAZ, ChybaSluzby, Dom, km, uprav, vyhodnot, vzor
import sviatky  # noqa: E402 - z integrácie, cestu k nej pripravil pomocník

MAKRA = ("{% from 'redimo_domov.jinja' import cas_slovom, teplota_slovom, pocet_slovom, zoznam_slovom, kde, miesto, "
         "svetla_domu, cislo_slovom, niekto_doma, je_noc, je_ticho, sviatok, termin_od, clen, clen_uctu, volno_komu %}")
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
    ("miesto('na chate')", ""), ("miesto('')", ""),
    ("sviatok('2026-04-03')", "Veľký piatok"), ("sviatok('2027-03-29')", "Veľkonočný pondelok"),
    ("sviatok('2028-04-17')", "Veľkonočný pondelok"), ("sviatok('2027-01-06')", "Traja králi"), ("sviatok('2027-09-01')", ""),
    ("sviatok('2027-04-02')", ""), ("sviatok('2150-04-10')", ""),
    ("sviatok('unknown')", ""), ("termin_od('2026-12-20', 'p', '2026-12-24')", "2026-12-28"),
    ("termin_od('2027-01-01', 'p', '2027-01-06')", "2027-01-07"), ("clen('Petrovi')", "Peter"), ("clen('Janu', 'koho')", "Jana"), ("clen('Karola', 'koho')", ""),
    ("volno_komu('Voľno')", "vsetci"), ("volno_komu('Dovolenka Petra a Jany')", "Peter,Jana"), ("volno_komu('voľný deň')", "vsetci"),
    ("volno_komu('Voľný vstup')", ""), ("volno_komu('jana volno')", "Jana"), ("volno_komu('Máme dovolenku')", "vsetci"),
    ("volno_komu('Schváliť dovolenku')", ""),
    ("volno_komu('Voľno v škole')", ""), ("volno_komu('Dovolenka?')", ""), ("volno_komu(none)", "")])
def test_slovencina(volanie, text):
    assert makro(volanie, poschodia=POSCHODIA) == text


def test_sviatky_v_sablone_su_tie_iste_ako_v_rozhovore():
    """Zoznam a Veľká noc sú na jednom mieste. Tabuľka pre Home Assistant z neho musí dať každý deň to isté, päť rokov dopredu."""
    v_sablone = vyhodnot(
        MAKRA + "{% set ns = namespace(z=[]) %}{% for i in range(1826) %}"
        "{% set d = (strptime('2026-01-01', '%Y-%m-%d') + timedelta(days=i)).strftime('%Y-%m-%d') %}"
        "{% if sviatok(d) %}{% set ns.z = ns.z + [[d, sviatok(d)]] %}{% endif %}{% endfor %}{{ ns.z }}")
    dni = [date(2026, 1, 1) + timedelta(days=i) for i in range(1826)]
    assert [x for x in v_sablone if x[1] != "Veľkonočná nedeľa"] == [[str(d), sviatky.sviatok(d)] for d in dni if sviatky.sviatok(d)]
    assert ["2026-04-06", "Veľkonočný pondelok"] in v_sablone and len(v_sablone) == 5 * 14


def test_jana_a_jan_v_stvrtom_pade():
    """„Zobuď Jána“ je Ján, „zobuď Janu“ Jana. AI posiela meno v prvom páde, preto „Jana“ je Jana. Bez dĺžňov v kalendári tiež."""
    dvaja = uprav(vzor(), osoby=(vzor().osoby[0], uprav(vzor().osoby[1], oslovenie="Ján")))
    assert [makro(f"clen('{m}', 'koho')", profil=dvaja) for m in ("Jána", "Janu", "Jana", "Jánovi", "jan")] == [
        "Ján", "Jana", "Jana", "Ján", "Ján"]
    nazvy = ("Jana voľno", "Dovolenka Jána", "volno janovi", "jana volno")       # posledné môže byť aj Jánovo, budík radšej zazvoní
    assert [makro(f"volno_komu('{n}')", profil=dvaja) for n in nazvy] == ["Jana", "Ján", "Ján", ""]


def test_clen_podla_uctu():
    ucet = {"person.vzor": {"stav": "home", "atributy": {"user_id": "u1", "device_trackers": [vzor().osoby[1].pritomnost]}}}
    assert (makro("clen_uctu('u1')", ucet), makro("clen_uctu('u2')", ucet), makro("clen_uctu(none)", ucet)) == ("Peter", "", "")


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


@pytest.mark.parametrize("satelit, znie", [("idle", "responding"), ("unavailable", "playing")])
def test_povedz_trva_kym_hlasenie_naozaj_znie(satelit, znie):
    """Podľa toho ostatné moduly vedia, že hlásenie nesmú pretnúť. Hlas je tu skoro dvakrát pomalší, než dom odhadol."""
    dom = hlasny(assist_satellite__vzor_kuchyna=satelit, sluzby={"assist_satellite.announce": hovori(100), "tts.speak": hovori(100)})
    kde = "assist_satellite.vzor_kuchyna" if satelit == "idle" else "media_player.vzor_reproduktor_kuchyna"
    dom._skript("script.redimo_domov_povedz", {"text": "Pozor, vodu hlási kúpeľňa. " * 27, "miestnost": "kuchyna"})
    dom._bez()
    for s in range(100):
        assert (dom.states(kde), dom.states("script.redimo_domov_povedz")) == (znie, "on"), f"po {s} s"
        dom.cakaj(1)
    dom.cakaj(2)
    assert dom.states("script.redimo_domov_povedz") == "off" and napisane(dom) == []


BEZNA, DYM, VODA = "Zajtra bude polooblačno. " * 36, "Pozor, dym v kuchyni.", "Pozor, voda na zemi v kúpeľni."


def s_recou(jednotky=True, nevie=""):
    reci = p.Reci(jednotky, nevie)
    return hlasny(sluzby=reci.sluzby(), **{e.replace(".", "__"): s for e, s in reci.stavy.items()}), reci


@pytest.mark.parametrize("po", [0.5, 5, 60])
@pytest.mark.parametrize("ako", ["jednotky", "reproduktory", "jedna_sa_prerusit_neda"])
def test_poplach_prerusi_bezne_hlasenie_a_zaznie_do_par_sekund(ako, po):
    """Bežná správa trvá minútu a pol. Poplachy zaznejú hneď a v poradí, správa sa neopakuje, len príde písomne."""
    dom, reci = s_recou(ako != "reproduktory", "kuchyna" if ako == "jedna_sa_prerusit_neda" else "")
    dom._skript("script.redimo_domov_povedz", {"text": BEZNA, "miestnost": "dom"})
    dom.cakaj(po)
    for text in (DYM, VODA):
        dom._skript("script.redimo_domov_povedz", {"text": text, "miestnost": "dom", "naliehave": True, "vsade": True})
    dom.cakaj(240)
    kedy = {(v["izba"], v["text"]): v for v in reci.vety if v["text"] in (DYM, VODA)}
    for izba in ("obyvacka", "kuchyna", "detska"):
        dym, voda = kedy[izba, DYM], kedy[izba, VODA]
        neskoro = izba == reci.nevie                        # táto najprv dohovorí, čo začala
        assert neskoro or dym["od"] - po <= 6, (izba, dym)
        assert neskoro or voda["od"] >= dym["od"] + 2 and dym["cela"] and voda["cela"], (izba, dym, voda)
    assert napisane(dom) == [BEZNA.strip()] and sum(v["text"] == BEZNA.strip() for v in reci.vety) == 3
    assert dom.states("script.redimo_domov_povedz") == "off"


def test_naliehave_v_jednej_izbe_a_odvolatelne_pocka_na_rad():
    """Minútka, otázka pri tlačidle ani budík nie sú poplach. Bežné hlásenie sa pre ne nepreruší."""
    dom, reci = s_recou()
    dom.zmen("input_boolean.redimo_domov_dovolenka", "on")
    dom._skript("script.redimo_domov_povedz", {"text": BEZNA, "miestnost": "dom"})
    dom.cakaj(5)
    od = dom.teraz.timestamp()
    for polia in ({"miestnost": "kuchyna"}, {"plati_kym": "input_boolean.redimo_domov_dovolenka", "plati_od": od}):
        dom._skript("script.redimo_domov_povedz", {"text": "Minútka na cestoviny skončila.", "naliehave": True, **polia})
    dom.cakaj(200)
    assert [v["cela"] for v in reci.vety] == [True] * 7 and napisane(dom) == [], reci.vety
    assert min(v["od"] for v in reci.vety if v["text"].startswith("Minútka")) >= 89


def test_prazdna_sprava_nic_nerobi():
    dom = hlasny()
    dom.spusti("redimo_domov_povedz", text="  ")
    dom.spusti("redimo_domov_napis", text="")
    assert zaznelo(dom) == napisane(dom) == []


def test_chudobna_domacnost_aspon_napise():
    dom = Dom(p.chudobna(), moduly=("hlas",))
    assert dom.spusti("redimo_domov_povedz", text="Ahoj.", miestnost="kuchyna") == {"povedane": False, "napisane": True}
    assert napisane(dom) == ["Ahoj."]


@pytest.mark.parametrize("kde", ["nic-nehovori", "noc", "bez-hlaseni", "chudobna"])
def test_s_len_nahlas_sa_hlasenie_ktore_nezaznie_nenapise(kde):
    """Hlásenie z kamery nesmie nahradiť správa všetkým. Bez údaja len_nahlas sa nič nemení."""
    def dom():
        if kde == "chudobna":
            return Dom(p.chudobna(), moduly=("hlas",))
        if kde == "bez-hlaseni":
            return hlasny(uprav(vzor(), miestnosti=tuple(uprav(m, hlasenia=False) for m in vzor().miestnosti)))
        return hlasny(teraz=NOC if kde == "noc" else TERAZ,
                      sluzby={"assist_satellite.announce": pokazene, "tts.speak": pokazene} if kde == "nic-nehovori" else None)
    for polia, napise in (({}, True), ({"len_nahlas": True}, False)):
        h = dom()
        assert h.spusti("redimo_domov_povedz", text="Ahoj.", **polia) == {"povedane": False, "napisane": napise}
        assert napisane(h) == (["Ahoj."] if napise else [])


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


def test_ticha_sprava_telefon_nezobudi():
    """Android berie dôležitosť kanála, iPhone úroveň prerušenia. Entita notify vie poslať len text, ten by zazvonil."""
    profil = uprav(vzor(), roly={**vzor().roly, "oznamenia.telefony": ("notify.sluzba_jana", "notify.telefon_peter")})
    dom = hlasny(profil, notify__telefon_peter="unknown")
    dom.stavy["notify.telefon_peter"]["zariadenie"] = "telefon-peter"
    dom.spusti("redimo_domov_napis", text="Ahoj.", potichu=True)
    dom.cakaj(1)
    volane = dict(dom.sluzby_volane(*(v for _, v, _ in dom.volania if v.startswith("notify."))))
    assert "notify.send_message" not in volane and len(volane) == 2
    assert all(d["data"] == {"push": {"interruption-level": "passive"}, "importance": "low", "channel": "Potichu"}
               for d in volane.values())


@pytest.mark.parametrize("satelity", ["idle", "unavailable"])
def test_ziadna_chyba_hlasu_ani_telefonu_nezoberie_spravu_ostatnym(satelity):
    """Povel, ktorý skončí nečakanou chybou: izba sa ozve inak, ostatné izby a telefóny o ničom nevedia a odpoveď je pravda."""
    telefony = ("notify.sluzba_jana", "notify.sluzba_peter")
    profil = uprav(vzor(), roly={**vzor().roly, "oznamenia.telefony": telefony})

    def dej():
        dom = hlasny(profil, **{m.satelit.replace(".", "__"): satelity for m in profil.miestnosti if m.satelit})
        dom.odpoved = dom.spusti("redimo_domov_povedz", text="Ahoj.", naliehave=True)
        dom._skript("script.redimo_domov_napis", {"text": "Ahoj."})
        dom.cakaj(30)
        return dom

    def slub(dom, povel):
        assert dom.odpoved == {"povedane": True, "napisane": False} and len(set(zaznelo(dom))) == 3, zaznelo(dom)
        assert {s for s, _ in dom.sluzby_volane(*telefony)} == {t for t in telefony if (t, None) != povel}
    p.kazdy_povel(dej, slub, okrem=[("script.redimo_domov_napis", None)])


@pytest.mark.parametrize("telefony, pokazeny, ukaze", [
    (["notify.sluzba_jana"], "notify.sluzba_jana", ["Ahoj."]), (["notify.sluzba_jana"], None, []),
    (["notify.sluzba_jana", "notify.sluzba_peter"], "notify.sluzba_jana", [])], ids=["jediny", "ziadny", "jeden_z_dvoch"])
def test_sprava_ktora_neodisla_do_ziadneho_telefonu_je_aspon_v_aplikacii(telefony, pokazeny, ukaze):
    dom = hlasny(uprav(vzor(), roly={**vzor().roly, "oznamenia.telefony": tuple(telefony)}))
    dom.spadne = {(pokazeny, None)}
    dom.spusti("redimo_domov_napis", text="Ahoj.")
    dom.cakaj(60)
    assert napisane(dom) == ukaze and {s for s, _ in dom.sluzby_volane(*telefony)} == set(telefony) - {pokazeny}


def test_sprava_povie_kolkym_telefonom_odisla():
    """Súkromná správa bez dostupného telefónu neodišla nikam. Volajúci to z odpovede pozná a skúsi ju znova."""
    profil = uprav(vzor(), roly={**vzor().roly, "oznamenia.telefony": ("notify.telefon_peter",)})
    nedostupny = hlasny(profil, notify__telefon_peter="unavailable")
    assert nedostupny.spusti("redimo_domov_napis", text="Ahoj.", osoby=["peter"], sukromne=True) == {"poslane": 0}
    assert napisane(nedostupny) == []
    assert hlasny(profil, notify__telefon_peter="unknown").spusti("redimo_domov_napis", text="Ahoj.") == {"poslane": 1}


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


def test_suhrn_dna_do_rozhovoru_sa_vypne_vetou_a_bez_suhlasu_sa_zapnut_neda():
    prepinac = "input_boolean.redimo_domov_dnes"
    dom = hlasny(uprav(vzor(), suhlasy={"rozhovor_dnes": True}), **{prepinac.replace(".", "__"): "on"})
    assert "nepôjde" in dom.povedz("RedimoDomovHlasDnesVypni") and dom.states(prepinac) == "off"
    assert "budem" in dom.povedz("RedimoDomovHlasDnesZapni") and dom.states(prepinac) == "on"
    for odpoved in ({}, {"rozhovor_dnes": None}, {"rozhovor_dnes": False}):
        dom = hlasny(uprav(vzor(), suhlasy=odpoved))
        assert "správca" in dom.povedz("RedimoDomovHlasDnesZapni") and prepinac not in dom.stavy


def test_prazdny_prepis_prizna_bez_otvorenia_mikrofonu():
    udaje = {"jednotka": "assist_satellite.vzor_kuchyna", "pocuva": True}
    povely = ("assist_satellite.start_conversation", "assist_satellite.announce")
    dom = hlasny()
    dom._udalost("redimo_domov_nerozumela", udaje)
    dom.cakaj(1)
    ((povel, d),) = dom.sluzby_volane(*povely)
    assert povel == "assist_satellite.announce"
    assert d["message"] == "Nerozumela som. Oslovte ma a skúste to znova." and d["entity_id"] == [udaje["jednotka"]]
    assert d["preannounce"] is False and "extra_system_prompt" not in d
    for ticho in (hlasny(teraz=NOC), hlasny(input_boolean__redimo_domov_ticho="on")):
        ticho._udalost("redimo_domov_nerozumela", udaje)                         # v noci a v tichom režime nikoho nebudí
        ticho.cakaj(1)
        assert ticho.sluzby_volane(*povely) == []
    tyka = uprav(vzor(), asistentka=uprav(vzor().asistentka, oslovovanie="tykanie"))
    dom = hlasny(tyka)
    dom._udalost("redimo_domov_nerozumela", udaje)
    dom.cakaj(1)
    assert dom.sluzby_volane("assist_satellite.announce")[0][1]["message"] == "Nerozumela som. Oslov ma a skús to znova."


def test_pocuvanie_bez_oslovenia_ostane_vypnute():
    volba = "input_select.redimo_domov_pocuva_dalej"
    dom = hlasny(**{volba.replace(".", "__"): "nikdy"})
    for rezim in ("vždy", "po otázke", "stále"):
        assert "vypnuté" in dom.povedz("RedimoDomovHlasPocuvanie", rezim=rezim) and dom.states(volba) == "nikdy"
    assert "nepočúvam" in dom.povedz("RedimoDomovHlasPocuvanie", rezim="nikdy") and dom.states(volba) == "nikdy"
    bez = hlasny(bez_jednotky())
    assert "Hlasovú jednotku" in bez.povedz("RedimoDomovHlasPocuvanie", rezim="vždy") and volba not in bez.stavy


PRIRODZENY = p.km.Hlas(p.km.HLAS_DOMU, "sk-SK", {}, "tts.piper", "sk_SK", ("Sulafat", "Aoede", "Kore"))


def s_prirodzenym(**k):
    """Domácnosť, ktorá prirodzený hlas povolila a má naň účet."""
    return hlasny(uprav(vzor(), suhlasy={"prirodzeny_hlas": True}), hlas=PRIRODZENY, tts__redimo_domov_hlas="unknown",
                  input_select__redimo_domov_hlas="miestny", **k)


@pytest.mark.parametrize("satelit", ["idle", "unavailable"])
def test_vodu_a_dym_hlasi_miestny_hlas_aj_ked_je_vybrany_prirodzeny(satelit):
    """Nebezpečenstvo nesmie čakať na internet. Obyčajné hlásenie hovorí hlasom, ktorý si domácnosť vybrala."""
    for naliehave in (True, False):
        dom = s_prirodzenym(assist_satellite__vzor_kuchyna=satelit)
        assert dom.spusti("redimo_domov_povedz", text="Tečie voda.", miestnost="kuchyna", naliehave=naliehave)["povedane"]
        ((sluzba, d),) = dom.sluzby_volane("assist_satellite.announce", "tts.speak")
        miestne = "tts.piper" in (d.get("media_id") or "") or d["entity_id"] == ["tts.piper"]
        assert miestne is naliehave and sluzba == ("tts.speak" if satelit == "unavailable" else "assist_satellite.announce")


def test_pri_nebezpecenstve_sa_prirodzeny_hlas_skusi_az_celkom_posledny():
    """Kým sa miestny hlas dá povedať na čomkoľvek v izbe, na internet sa nečaká."""
    dom = s_prirodzenym(sluzby={"assist_satellite.announce": pokazene, "tts.speak": pokazene})
    dom.spusti("redimo_domov_povedz", text="Tečie voda.", miestnost="kuchyna", naliehave=True)
    skusene = [str(d.get("media_id") or d["entity_id"]) for _, d in dom.sluzby_volane("assist_satellite.announce", "tts.speak")]
    assert ["tts.piper" in x for x in skusene] == [True, True, False, False]


def test_hlas_si_vyberie_clovek_a_bez_suhlasu_povie_preco_nejde():
    volba, dom = "input_select.redimo_domov_hlas", s_prirodzenym()
    ukazka = dom.povedz("RedimoDomovHlasUkazky")
    assert [ukazka.count(f"{x} hlas: ") for x in ("Prvý", "Druhý", "Tretí")] == [1, 1, 1] and ukazka.endswith("?")
    for ktory, slovom, meno in ((2, "Druhý", "Aoede"), (0, "Miestny", "miestny"), (3, "Tretí", "Kore")):
        assert dom.povedz("RedimoDomovHlasVyber", ktory=ktory).startswith(slovom + " hlas: ") and dom.states(volba) == meno
    povolene, miestny = uprav(vzor(), suhlasy={"prirodzeny_hlas": True}), p.km.Hlas("tts.piper", "sk_SK", {})
    for bez, preco in ((hlasny(hlas=miestny), "povoliť správca"), (hlasny(povolene, hlas=miestny), "účet Google alebo Mistral"),
                       (hlasny(), "vybraný v Home Assistante")):
        assert preco in bez.povedz("RedimoDomovHlasUkazky") and volba not in bez.stavy
        assert bez.povedz("RedimoDomovHlasVyber", ktory=2) == bez.povedz("RedimoDomovHlasUkazky")


def test_mikrofon_a_udaje_pre_ai_meni_len_veta_cloveka():
    """Každý zámer z balíka dostane AI ako nástroj, okrem toho, čo patrí druhu zariadení, ktorý v ponuke hlasu nie je."""
    zamery = p.vypln(uprav(vzor(), suhlasy={"rozhovor_dnes": True}), "hlas")[0]["intent_script"]
    for co in ("Pocuvanie", "Koniec", "DnesZapni", "DnesVypni", "Ukazky", "Vyber"):
        assert zamery["RedimoDomovHlas" + co]["platforms"] == ["redimo_domov"]


def test_ticho_skonci_rozhovor_bez_slov():
    dom = hlasny()
    assert dom.povedz("RedimoDomovHlasKoniec") == "" and dom.volania == []


# --- predstavenie asistentky -------------------------------------------------------------------

VETA = ("Ešte sa predstavím. Som Kardea, hlasová asistentka s umelou inteligenciou. Môžem sa mýliť, "
        "dôležité veci si preto overte.")
CELA = VETA + " Pamäť mám vypnutú."                                        # prvá v dome; tu beží len modul hlas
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
    assert povedane(dom) == [("kuchyna", CELA)] and napisane(dom) == []
    rozhovor(dom)                                                        # druhý rozhovor už nie
    assert povedane(dom) == [("kuchyna", CELA)]
    rozhovor(dom, "obyvacka")                                            # v ďalšej miestnosti áno
    assert povedane(dom) == [("kuchyna", CELA), ("obyvacka", VETA)]


def test_meno_a_tykanie_z_profilu():
    profil = vzor()
    dom = hlasny(uprav(profil, asistentka=uprav(profil.asistentka, meno="Iris", oslovovanie="tykanie")))
    rozhovor(dom)
    assert povedane(dom) == [("kuchyna", CELA.replace("Kardea", "Iris").replace("overte", "over"))]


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
    assert povedane(dom) == [("kuchyna", CELA)]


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
    assert povedane(rano) == [("kuchyna", CELA)] and rano.states(IZBY) == "kuchyna"
    rano.cakaj(90000)
    assert napisane(rano) == []


def test_po_dni_cakania_to_napise_raz():
    dom = hlasny(teraz=NOC, input_boolean__redimo_domov_ticho="on")
    rozhovor(dom)
    rozhovor(dom, "obyvacka")
    dom.cakaj(23 * 3600)
    assert napisane(dom) == []
    dom.cakaj(2 * 3600)
    assert napisane(dom) == [CELA] and povedane(dom) == []
    assert sorted(dom.states(IZBY).split()) == ["kuchyna", "obyvacka"]
    dom.cakaj(90000)
    dom.zmen("input_boolean.redimo_domov_ticho", "off")
    rozhovor(dom)
    assert napisane(dom) == [CELA] and povedane(dom) == []


def test_cakajuca_miestnost_ostane_ked_druha_uz_pocula():
    dom = hlasny(teraz=NOC)
    rozhovor(dom, "obyvacka")
    rano = pokracuje(dom, teraz=RANO)
    rozhovor(rano)
    assert povedane(rano) == [("kuchyna", CELA)]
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
    assert povedane(novy) == [("kuchyna", CELA), ("obyvacka", VETA)]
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
    assert napisane(dom) == [CELA] and povedane(dom) == []
    po_restarte = pokracuje(dom)
    po_restarte.start()
    po_restarte.cakaj(600)
    assert napisane(po_restarte) == []
    novy = pokracuje(po_restarte, s_novou_osobou(dom.profil))
    novy.cakaj(600)
    assert napisane(novy) == [CELA]


def test_po_nasadeni_to_napise_hned():
    dom = hlasny(bez_jednotky())
    dom._udalost("automation_reloaded", {})
    dom._bez()
    assert napisane(dom) == [CELA]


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
    assert napisane(dom) == [CELA] and dom.states(IZBY) == "kuchyna"


def test_predstavenie_ktore_sa_nezacalo_posielat_nie_je_vybavene():
    """Skript s vyčerpaným počtom behov skončí hneď a bez chyby. Zákonné predstavenie sa tým nesmie stratiť."""
    dom = hlasny(bez_jednotky())
    strop = dom.skripty["redimo_domov_napis"].get("max")
    dom.skripty["redimo_domov_napis"]["max"] = 0
    dom.cakaj(600)
    assert napisane(dom) == [] and "@pisane" not in dom.states(IZBY)
    dom.skripty["redimo_domov_napis"]["max"] = strop
    dom.cakaj(1200)
    assert napisane(dom) == [CELA] and dom.states(IZBY) == "@pisane"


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
    assert set(balik["input_text"]) == {"redimo_domov_predstavenie_osoby", "redimo_domov_predstavenie_izby",
                                        "redimo_domov_predstavenie_telefon", "redimo_domov_vypnute_dnes"}
    assert set(automatizacie) == {"redimo_domov_predstavenie", "redimo_domov_jednotka_strazca",
                                 "redimo_domov_nerozumela", "redimo_domov_koniec_hosti"}
    assert automatizacie["redimo_domov_predstavenie"]["initial_state"] is True
    assert not [e for e, _ in p.nacitane()["hlas"].nastavenia if "predstav" in e]


def test_v_dome_s_pamatou_raz_povie_co_si_pamata_a_kto_to_vypne():
    for oslovovanie, sloveso in (("vykanie", "požiadate"), ("tykanie", "požiadaš")):
        profil = uprav(vzor(), asistentka=uprav(vzor().asistentka, oslovovanie=oslovovanie))
        cele = next(a for a in p.vypln(profil, "hlas", ("hlas", "pamat"))[0]["automation"]
                    if a["id"] == "redimo_domov_predstavenie")["variables"]["cele"]
        assert cele.endswith(f" Pamätám si len to, o čo ma {sloveso} slovami zapamätaj si. Na povel zabudni to zmažem. Celú pamäť "
                             "vypne správca domácnosti, je to modul Pamäť a pripomienky.")


JEJ, JEHO, CAKA = "notify.vzor_jana", "notify.vzor_novy", "input_text.redimo_domov_predstavenie_telefon"


def s_telefonmi(profil=None, stav="unknown", **pamat):
    """Jana a nový člen majú telefón, ktorý dom pozná podľa ich polohy."""
    profil = profil or vzor()
    profil = uprav(profil, roly={**profil.roly, "oznamenia.telefony": (JEJ, JEHO)})
    dom = hlasny(profil, sluzby={"notify.send_message": lambda *_: None}, **pamat)
    for e, kto, s in ((JEJ, "jana", "unknown"), (JEHO, "novy", stav), (profil.osoby[0].pritomnost, "jana", "home"),
                      ("device_tracker.vzor_novy", "novy", "home")):
        dom.stavy[e] = dom._stav({"stav": s, "zariadenie": kto})
    return dom


def s_novym(dom, stav="unknown"):
    novy = uprav(dom.profil.osoby[1], id="novy", pritomnost="device_tracker.vzor_novy")
    return s_telefonmi(uprav(dom.profil, osoby=(*dom.profil.osoby, novy)), stav,
                       **{k.replace(".", "__"): dom.states(k) for k in (ZNAME, IZBY)})


def do_telefonu(dom):
    return [(d["entity_id"][0], d["message"]) for _, d in dom.sluzby_volane("notify.send_message")]


def test_novy_clen_to_dostane_raz_do_svojho_telefonu():
    dom = s_telefonmi()
    dom.cakaj(1200)
    assert do_telefonu(dom) == [] and dom.states(ZNAME) == "jana peter ema"         # pri zakladaní domu sa predstaví nahlas
    novy = s_novym(dom)
    novy.cakaj(3600)
    assert do_telefonu(novy) == [(JEHO, CELA)] and novy.states(CAKA) == ""


def test_v_dome_bez_jednotky_to_novy_clen_nedostane_dvakrat_a_ostatni_znova():
    dom = s_telefonmi(bez_jednotky())
    dom.cakaj(1200)
    assert do_telefonu(dom) == [(JEJ, CELA), (JEHO, CELA)]                         # prvý raz píše všetkým telefónom domu
    novy = s_novym(dom)
    novy.cakaj(3600)
    assert do_telefonu(novy) == [(JEHO, CELA)] and novy.states(CAKA) == ""


def test_novy_clen_pocka_kym_jeho_telefon_ide():
    dom = s_telefonmi()
    dom.cakaj(600)
    novy = s_novym(dom, "unavailable")
    novy.cakaj(1800)
    assert do_telefonu(novy) == [] and napisane(novy) == [] and novy.states(CAKA) == "novy"
    novy.zmen(JEHO, "unknown")
    novy.cakaj(3600)
    assert do_telefonu(novy) == [(JEHO, CELA)] and novy.states(CAKA) == ""


NAHRAVKY = "Nahrávky si neukladám. Počúvam, až keď ma oslovíte. Pred každou ďalšou odpoveďou ma treba osloviť znova. "
HISTORIA = " Text povelov ostáva doma v histórii Home Assistanta, zvyčajne desať dní."


@pytest.mark.parametrize("stavy, stred", [
    ({}, "Všetko, čo poviete, spracuje dom sám a nikam to neposiela."),
    ({"stt.faster_whisper": "unknown", "conversation.home_assistant": "unknown"},
     "Všetko, čo poviete, spracuje dom sám a nikam to neposiela."),
    ({"conversation.kardea": "unavailable"}, "Cez internet posielam poskytovateľovi umelej inteligencie vety, ktorým sama "
                                             "nerozumiem. Kto to je, nájdete na stránke Domov v časti Pomoc."),
    ({"stt.vzor": "unknown", "conversation.kardea": "unknown"},
     "Cez internet posielam poskytovateľovi umelej inteligencie zvuk na prepis a vety, ktorým sama nerozumiem. Kto to je, "
     "nájdete na stránke Domov v časti Pomoc.")])
def test_kam_idu_slova_sedi_s_tym_co_dom_pouziva(stavy, stred):
    dom = hlasny()
    dom.stavy.update({e: dom._stav(s) for e, s in stavy.items()})
    assert dom.povedz("RedimoDomovHlasSukromie") == NAHRAVKY + stred + HISTORIA


def test_priznava_aj_text_odpovedi_pre_prirodzeny_hlas():
    dom = hlasny(uprav(vzor(), suhlasy={"prirodzeny_hlas": True}), hlas=p.km.Hlas("tts.redimo_domov_hlas", "sk-SK", {},
                                                                                 ponuka=("Sulafat", "Aoede", "Kore")))
    assert "svojich odpovedí" not in dom.povedz("RedimoDomovHlasSukromie")
    dom.zmen("input_select.redimo_domov_hlas", "Aoede")
    assert "poskytovateľovi umelej inteligencie text svojich odpovedí." in dom.povedz("RedimoDomovHlasSukromie")


def test_na_otazku_kto_to_je_povie_pravdu():
    assert hlasny().povedz("RedimoDomovHlasKtoSom") == "Som Kardea, hlasová asistentka s umelou inteligenciou."


def test_na_otazku_kto_ho_vytvoril_odpovie_z_povodu_v_jazyku_otazky():
    """Pevná odpoveď bez modelu z jadro/povod.json. Premenovaná asistentka ani iný profil ju nezmenia."""
    povod = licencie.povod()
    odpovede, udaje = povod.odpovede(), povod.udaje()
    iris = uprav(vzor(), asistentka=uprav(vzor().asistentka, meno="Iris"))
    for profil in (vzor(), iris):
        dom = hlasny(profil)
        assert [dom.povedz("RedimoDomovHlasPovod", jazyk=j) for j in ("sk", "cs", "en")] == [odpovede[j] for j in ("sk", "cs", "en")]
    for veta in odpovede.values():
        assert all(udaje[k] in veta for k in ("nazov", "vyvojar", "web", "kontakt")) and "Iris" not in veta and "Kardea" not in veta


# hassil tu nemusí byť, preto stačí preklad vzoru na regulárny výraz s voľnými medzerami.
def vzory(zamer, nasadene=None):
    vety = p.vypln(vzor(), "hlas", nasadene)[1]

    def vyraz(veta):
        veta = re.sub(r"<(\w+)>", lambda m: vety["expansion_rules"][m[1]], veta)
        return veta.replace("(", "(?:").replace("[", "(?:").replace("]", ")?").replace(" ", " ?")

    return [vyraz(v) for d in vety["intents"][zamer]["data"] for v in d["sentences"]]


@pytest.mark.parametrize("zamer, musi", [
    ("RedimoDomovHlasKtoSom", {"si človek", "si robot", "si umelá inteligencia", "s kým sa rozprávam", "kto si"}),
    ("RedimoDomovHlasSukromie", {"nahrávaš ma", "kam posielaš moje slová"}),
    ("RedimoDomovHlasPovod", {"kto ťa vytvoril", "kto je tvoj vývojár", "ako sa spojím s redimom", "kdo tě vytvořil",
                              "jak se spojím s redimem", "who created you", "who is your developer", "how do i contact redimo"})])
def test_vety_na_otazku_kto_to_je(zamer, musi):
    vzorky = json.loads((p.nacitane()["hlas"].cesta / "vzorky.json").read_text("utf-8"))
    assert musi <= {v["veta"] for v in vzorky if v["zamer"] == zamer}
    for v in vzorky:
        for text in (v["veta"], km.bez_diakritiky(v["veta"])):
            assert any(re.fullmatch(x, text) for x in vzory(zamer)) == (v["zamer"] == zamer), text


def test_kde_su_moje_slova_ma_vzdy_prave_jeden_modul():
    def rozumie(nasadene):
        return any(re.fullmatch(x, "kde sú moje slová") for x in vzory("RedimoDomovHlasSukromie", nasadene))
    assert rozumie(("hlas",)) and not rozumie(("hlas", "pamat"))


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


def test_jedno_pokazene_svetlo_nezastavi_ostatne():
    """Pohyb rozsvieti aj zhasne druhé svetlo v izbe a povel zhasne zvyšok domu a prizná, čo nie."""
    druhe = "light.spalna_2"

    def dej():
        dom = chodba({"svetla.spalna": (LAMPA, druhe)}, light__spalna_2="off")
        pohni(dom)
        dom.rozsvietene = svietia(dom) & {LAMPA, druhe}
        dom.cakaj(300)
        dom.potom = svietia(dom) & {LAMPA, druhe}
        dom.odpoved = dom.povedz("RedimoDomovSvetlaZhasniVsetky")
        return dom

    def slub(dom, povel):
        sluzba, komu = povel or ("", None)
        assert dom.rozsvietene == {LAMPA, druhe} - ({komu} if sluzba.endswith("on") else set())
        assert dom.potom == ({komu} if sluzba.endswith("off") and komu in (LAMPA, druhe) else set())
        ostalo = svietia(dom) & {LAMPA, druhe, "light.kuchyna", "light.chodba"}
        assert ostalo == ({komu} if sluzba.endswith("off") else set())
        assert ("Nepodarilo sa mi zhasnúť jedno svetlo." in dom.odpoved) is bool(ostalo), dom.odpoved
    p.kazdy_povel(dej, slub)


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


def zhasina_pomaly(dom, caka, s=5):
    """Svetlo zhasne až o pár sekúnd. Služba na to buď čaká, alebo skončí hneď a stav príde neskôr."""
    def zhasni(d, e, _):
        d.naplanuj(s, lambda: d._zmen(e, "off"))
        return p.Trva(s) if caka else None
    dom.sluzby["homeassistant.turn_off"] = zhasni


@pytest.mark.parametrize("caka", [True, False], ids=["sluzba_caka", "stav_pride_neskor"])
def test_kto_vojde_prave_ked_svetlo_zhasina_neostane_potme(caka):
    """Snímač sa pri tej istej osobe druhýkrát neozve, preto by tma trvala, kým by sa neprestala hýbať."""
    dom = chodba()
    zhasina_pomaly(dom, caka)
    pohni(dom)
    assert LAMPA in svietia(dom)
    while not dom.sluzby_volane("homeassistant.turn_off"):
        dom.cakaj(1)
    dom.cakaj(2)
    dom.zmen(POHYB, "on")
    dom.cakaj(20)
    assert LAMPA in svietia(dom) and dom.states(STAV) == "rozsvietila automatika"
    dom.zmen(POHYB, "off")
    dom.cakaj(600)
    assert LAMPA not in svietia(dom)


@pytest.mark.parametrize("caka", [True, False], ids=["sluzba_caka", "stav_pride_neskor"])
def test_kto_sa_vrati_prave_ked_dom_zhasina_neostane_potme(caka):
    dom, osoby = opusteny()
    zhasina_pomaly(dom, caka)
    svietilo = svietia(dom)
    odidu(dom, osoby)
    while not dom.sluzby_volane("homeassistant.turn_off"):
        dom.cakaj(1)
    dom.cakaj(2)
    dom.zmen(osoby[0], "home")
    dom.cakaj(20)
    assert svietia(dom) == svietilo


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
    dom.cakaj(600)
    dom.zmen("light.spalna", "on")                                       # zasvietené pred chvíľou
    dom.cakaj(480)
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
    dom = nocny(PRED_JEDNOU, {"svetla.pohyb_kuchyna": POHYB}, binary_sensor__pohyb="off",
                input_boolean__redimo_domov_svetla_pohyb="off")
    pohni(dom)
    dom.cakaj(1080)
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


def test_pozvanka_potvrdi_len_uspesne_odoslanie():
    profil = uprav(vzor(), roly={**vzor().roly, "oznamenia.telefony": ("notify.telefon_peter",)})
    for porucha in (False, True):
        dom = hlasny(profil, notify__telefon_peter="unknown", device_tracker__vzor_telefon_peter="home",
                     sluzby={"notify.send_message": pokazene} if porucha else {})
        for eid in ("notify.telefon_peter", "device_tracker.vzor_telefon_peter"):
            dom.stavy[eid]["zariadenie"] = "telefon-peter"
        o = dom.spusti("redimo_domov_napis", text="Ahoj.", osoby=["jana", "peter"], sukromne=True, potvrdit=True)
        assert o == {"prijali": [] if porucha else ["peter"]}


def test_priamu_spravu_neposle_znova_ani_nahradna_cesta():
    profil = uprav(vzor(), suhlasy={"pozadie_spravy": True},
                   roly={**vzor().roly, "oznamenia.telefony": ("notify.telefon_peter", "notify.druhy")})
    dom = hlasny(profil, notify__telefon_peter="unknown", device_tracker__vzor_telefon_peter="home")
    for eid in ("notify.telefon_peter", "device_tracker.vzor_telefon_peter"):
        dom.stavy[eid]["zariadenie"] = "telefon-peter"
    dom.odpovede["redimo_domov.spravy"] = lambda d, e, data: {"prijali": ["peter"]}
    assert dom.spusti("redimo_domov_napis", text="Hotovo.", osoby=["peter"], sukromne=True,
                      potvrdit=True) == {"prijali": ["peter"]}
    assert dom.spusti("redimo_domov_napis", text="Hotovo.") == {"poslane": 2}
    dom.cakaj(35)
    assert not napisane(dom) and not dom.sluzby_volane("notify.send_message")
    assert len(dom.sluzby_volane("notify.druhy")) == 1
