"""PIN na spoločnom tablete: dospelý si ho nastaví vo svojom telefóne, správny PIN prepne tablet na jeho práva na dve minúty, ktoré
predĺži len dotyk, a po piatich pokusoch sa zadávanie zamkne. Pri budíku vidno, kto ho naposledy nastavil. Dom, ľudia a telefóny
sú zo skúšky servera aplikácie (testy/test_app.py). PIN-y vznikajú až za behu."""
import time
from concurrent.futures import ThreadPoolExecutor
from types import MappingProxyType

import pytest

from testy.test_app import (BUDIK, ROLETA, TERMOSTAT, ZAMOK, app, cakaj, opis, over, over_dom, polia, posun,  # noqa: F401
                            svet, teraz)
from testy.test_app_zamok import vyzva

TABLET = "Spoločný tablet"


def pin(n):
    """Sedem číslic s krokom tri: nie rad ani rovnaké číslice, pre každé n iné."""
    return "".join(str((n * 7 + i * 3) % 10) for i in range(7))


def iny(kod, i=1):
    """Iný PIN, líši sa poslednou číslicou."""
    return kod[:-1] + str((int(kod[-1]) + i) % 10)


@pytest.fixture
def dom(svet):
    """Svet, v ktorom domácnosť PIN na tablete dovolila."""
    svet.profil(suhlasy=MappingProxyType({"tablet_pin": True}))
    return svet


def nastav(t, kod):
    """Človek v telefóne nastaví PIN hneď po overení odtlačkom, tvárou alebo heslom telefónu."""
    v = vyzva(t)
    return t.post("/app/pin/moj", akcia="nastav", pin=kod, vyzva=v, podpis=t.podpis("pin", v))


def zadaj(tablet, svet, kto, kod):
    return tablet.post("/app/pin", osoba=svet.osoba(kto) if kto != "nikto" else "o_nikto", pin=kod)


def meno(t):
    return t.dom()["relacia"]["meno"]


def pin_tabletu(svet, t):
    return svet.mozog.db.jeden("SELECT pin_chyby, pin_zamknute, pin_komu FROM aplikacia_zariadenia WHERE id=%s", t.id)


def spravy_o_pin(svet):
    return [s for s in svet.ha.spravy if "nesprávny PIN" in s["text"]]


def test_bez_suhlasu_domacnosti_pin_nie_je(svet):
    jana, tablet = svet.telefon("Jana"), svet.telefon(None)
    o = jana.get("/app/pin/moj")
    assert o.json == {"ok": True, "mozno": False, "nastaveny": False, "toto": False, "sprava": app.PIN_VYPNUTY}
    assert set(o.json) == polia(opis("/app/pin/moj", "get")["description"])
    o = nastav(jana, pin(1))
    assert (o.kod, o.json) == (403, {"ok": False, "sprava": app.PIN_VYPNUTY})
    o = zadaj(tablet, svet, "jana", pin(1))
    assert (o.kod, o.json) == (401, {"chyba": app.PIN_VYPNUTY})
    s = tablet.dom()["spolocny"]
    assert (s["povysenie"], s["s_pin"]) == (None, []) and meno(tablet) == TABLET
    assert svet.mozog.db.riadky("SELECT id FROM aplikacia_zariadenia WHERE pin IS NOT NULL OR pin_chyby>0") == []


def test_pin_si_nastavi_len_dospely_vo_svojom_telefone_a_ulozi_sa_len_odtlacok(dom):
    jana, peter, ema, hugo, tablet = (dom.telefon(k) for k in ("Jana", "Peter", "Ema", "Hugo", None))
    for t, veta in ((ema, app.PIN_DOSPELY), (hugo, app.PIN_DOSPELY), (tablet, app.PIN_TELEFON)):
        assert t.get("/app/pin/moj").json == {"ok": True, "mozno": False, "nastaveny": False, "toto": False, "sprava": veta}
        assert nastav(t, pin(1)).json == {"ok": False, "sprava": veta}
    for slaby in ("1" * 6, "123456", "9876543", pin(1)[:3], pin(1) * 2, pin(1)[:-1] + "x"):
        o = nastav(jana, slaby)
        assert (o.kod, o.json["sprava"]) == (400, app.PIN_TVAR), slaby
    v = vyzva(jana)                                                         # podpis s iným účelom tu neplatí
    assert jana.post("/app/pin/moj", akcia="nastav", pin=pin(1), vyzva=v, podpis=jana.podpis("prihlasenie", v)).kod == 403
    assert nastav(jana, pin(1)).json["ok"] and nastav(peter, pin(1)).json["ok"]
    ulozene = {t: dom.mozog.db.jeden("SELECT pin FROM aplikacia_zariadenia WHERE id=%s", t.id)["pin"] for t in (jana, peter)}
    for u in ulozene.values():
        sol, odtlacok = u.split("$")
        assert (len(sol), len(odtlacok)) == (32, 64) and pin(1) not in u
    assert ulozene[jana] != ulozene[peter]                                  # ten istý PIN, každý má vlastnú soľ
    assert jana.get("/app/pin/moj").json == {"ok": True, "mozno": True, "nastaveny": True, "toto": True, "sprava": ""}
    assert ema.get("/app/pin/moj").json["nastaveny"] is False
    druhy = dom.telefon("Jana")                                             # v ďalšom telefóne predošlý PIN zanikne
    assert nastav(druhy, pin(2)).json["ok"]
    stav = jana.get("/app/pin/moj").json
    assert (stav["nastaveny"], stav["toto"]) == (True, False)
    assert dom.mozog.db.jeden("SELECT pin FROM aplikacia_zariadenia WHERE id=%s", jana.id)["pin"] is None
    assert druhy.post("/zariadenie/odhlas").kod == 200                      # odhlásením telefónu PIN zanikne
    assert dom.mozog.db.jeden("SELECT pin FROM aplikacia_zariadenia WHERE id=%s", druhy.id)["pin"] is None
    assert jana.get("/app/pin/moj").json["nastaveny"] is False
    assert peter.post("/app/pin/moj", akcia="zrus").json == {"ok": True, "sprava": "PIN je zrušený, na tablete už neplatí."}
    assert peter.post("/app/pin/moj", akcia="zrus").json == {"ok": True, "sprava": "PIN nastavený nebol."}
    assert dom.mozog.db.riadky("SELECT id FROM aplikacia_zariadenia WHERE pin IS NOT NULL") == []


def test_pin_ma_v_telefone_aj_na_tablete_sest_az_osem_cislic(dom):
    assert "6 až 8 číslic" in app.PIN_TVAR
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    for kod in (pin(1)[:4], pin(1)[:5], pin(1) + "48"):
        o = nastav(jana, kod)
        assert (o.kod, o.json["sprava"]) == (400, app.PIN_TVAR)
        assert not app.over_pin(kod, app.odtlacok_pinu(kod))  # ani so starším uloženým odtlačkom
    for kod in (pin(1)[:6], pin(1) + "4"):
        assert nastav(jana, kod).kod == 200 and zadaj(tablet, dom, "jana", kod).kod == 200
        assert tablet.post("/app/zamkni").kod == 200


def test_spravny_pin_povysi_tablet_na_dve_minuty_a_predlzi_ho_len_dotyk(dom, monkeypatch):
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == 200
    d = tablet.dom()
    over_dom(d, "tablet")
    ludia = [{"osoba": dom.osoba("jana"), "meno": "Jana"}, {"osoba": dom.osoba("peter"), "meno": "Peter"}]
    assert d["spolocny"]["s_pin"] == ludia and d["spolocny"]["povysenie"] is None      # aj Peter, hoci PIN nemá
    assert d["relacia"]["meno"] == TABLET and not d["budik"]
    with tablet.prud() as dalsia:
        dalsia("zmena")
        o = zadaj(tablet, dom, "jana", pin(1))
        povysenie = {"meno": "Jana", "sekund": 120, "osoba": dom.osoba("jana"), "id": o.json["povysenie"]["id"]}
        assert povysenie["id"] and (o.kod, o.json) == (200, {"ok": True, "povysenie": povysenie})
        dalsia("popis")                                                     # otvorená obrazovka si vypýta nový popis
    d = tablet.dom()
    over_dom(d, "tablet po PIN-e")
    assert (d["relacia"]["meno"], d["relacia"]["spravca"], d["budik"], d["rozhovor"]) == ("Jana", True, True, False)
    assert d["spolocny"]["tablet"] and d["spolocny"]["povysenie"] == povysenie
    assert tablet.povel("Termostat", "teplota", "22")["ok"]                 # obyčajný tablet kúrenie nemení
    assert dom.ha.povely[-1] == (dom.osoba("jana"), TERMOSTAT, "teplota", 22)          # zmena nesie jej meno
    posun(monkeypatch, minutes=1, seconds=59)
    assert meno(tablet) == "Jana" and tablet.get("/relacia.json").json["meno"] == "Jana"
    assert tablet.post("/app/dotyk").json["povysenie"] == povysenie
    posun(monkeypatch, minutes=1, seconds=59)                               # ostatné požiadavky čas nepredĺžili
    assert meno(tablet) == "Jana"
    posun(monkeypatch, seconds=1)
    assert meno(tablet) == TABLET and tablet.post("/app/dotyk").json["povysenie"] is None      # skončený dotyk nevráti
    assert not tablet.povel("Termostat", "teplota", "22")["ok"]
    assert tablet.povel("Obývačka Strop", "zapni")["ok"] and dom.ha.povely[-1][0] is None   # ako obyčajný tablet
    # koniec hneď: odchod z aplikácie, zrušený PIN, domácnosť PIN vypla
    assert zadaj(tablet, dom, "jana", pin(1)).json["povysenie"]["id"] != povysenie["id"]
    o = tablet.post("/app/zamkni", odchod="1")
    assert o.json["povysenie"] is None and meno(tablet) == TABLET
    assert zadaj(tablet, dom, "jana", pin(1)).kod == 200
    assert jana.post("/app/pin/moj", akcia="zrus").json["ok"] and meno(tablet) == TABLET
    assert nastav(jana, pin(2)).kod == 200 and zadaj(tablet, dom, "jana", pin(2)).kod == 200 and meno(tablet) == "Jana"
    dom.profil(suhlasy=MappingProxyType({}))
    d = tablet.dom()
    assert (d["relacia"]["meno"], d["spolocny"]["povysenie"], d["spolocny"]["s_pin"]) == (TABLET, None, [])


def test_hadanie_pin(dom, monkeypatch):
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == 200
    pocitane, povodny = [], app.over_pin
    monkeypatch.setattr(app, "over_pin", lambda *a: pocitane.append(a[1] is not None) or povodny(*a))
    # zlý PIN, správny PIN pod iným menom, dieťa a hosť bez PIN-u aj vymyslený človek: tá istá odpoveď a ten istý výpočet
    for kto, kod in (("jana", iny(pin(1))), ("ema", pin(1)), ("hugo", pin(1)), ("nikto", pin(1))):
        o = zadaj(tablet, dom, kto, kod)
        assert (o.kod, o.json) == (401, {"chyba": app.PIN_ZLY}), kto
    assert pocitane == [True, False, False, False] and spravy_o_pin(dom) == []
    o = zadaj(tablet, dom, "peter", pin(1))                                 # piaty: Peter PIN nemá, nikto sa to nedozvie
    assert (o.kod, o.json) == (423, {"chyba": app.PIN_PRIVELA})
    sprava = cakaj(lambda: spravy_o_pin(dom))
    assert [s["osoby"] for s in sprava] == [["jana"]] and "päťkrát" in sprava[0]["text"]     # len ten, kto PIN má
    for kto in ("jana", "peter", "nikto"):                                  # zamknuté pre každého rovnako, aj správny PIN
        assert zadaj(tablet, dom, kto, pin(1)).json == {"chyba": app.PIN_PRIVELA}
    assert len(pocitane) == 5 and meno(tablet) == TABLET
    druhy = dom.telefon(None)                                               # iný tablet zámok nemá
    assert zadaj(druhy, dom, "jana", pin(1)).kod == 200
    posun(monkeypatch, minutes=14, seconds=59)
    assert zadaj(tablet, dom, "jana", pin(1)).kod == 423
    posun(monkeypatch, seconds=1)
    assert zadaj(tablet, dom, "jana", pin(1)).kod == 200 and meno(tablet) == "Jana"
    assert pin_tabletu(dom, tablet) == {"pin_chyby": 0, "pin_zamknute": None, "pin_komu": None}
    o = zadaj(jana, dom, "jana", pin(1))                                    # telefón PIN nezadáva
    assert (o.kod, o.json) == (401, {"chyba": app.PIN_LEN_TABLET}) and len(spravy_o_pin(dom)) == 1


def test_vlastny_pin_nevynuluje_pokusy_za_niekoho_ineho(dom):
    """Výhrada: dospelý štyrikrát skúsi PIN správkyne a potom zadá svoj. Keby to vynulovalo pokusy, hádal by donekonečna."""
    jana, peter, tablet = dom.telefon("Jana"), dom.telefon("Peter"), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == nastav(peter, pin(2)).kod == 200
    for i in range(1, 4):
        assert zadaj(tablet, dom, "jana", iny(pin(1), i)).kod == 401
    assert zadaj(tablet, dom, "peter", pin(2)).kod == 200 and meno(tablet) == "Peter"      # svoj PIN zadať smie
    assert pin_tabletu(dom, tablet)["pin_chyby"] == 4                                       # pokusy za Janu ostali
    o = zadaj(tablet, dom, "jana", iny(pin(1), 4))                          # piaty pokus zadávanie zamkne
    assert (o.kod, o.json) == (423, {"chyba": app.PIN_PRIVELA})
    assert [s["osoby"] for s in cakaj(lambda: spravy_o_pin(dom))] == [["jana"]]
    assert zadaj(tablet, dom, "peter", pin(2)).kod == 423
    # vlastné preklepy a potom správny PIN: to pokusy vynuluje
    druhy = dom.telefon(None)
    for i in (1, 2):
        assert zadaj(druhy, dom, "peter", iny(pin(2), i)).kod == 401
    assert zadaj(druhy, dom, "peter", pin(2)).kod == 200
    assert pin_tabletu(dom, druhy) == {"pin_chyby": 0, "pin_zamknute": None, "pin_komu": None}


def test_pad_sluzby_pri_piatom_pokuse_nezamkne_tablet_navzdy(dom, monkeypatch):
    """Výhrada: služba skončí po započítaní piateho pokusu, ešte pred zámkom. Zadávanie nesmie ostať zamknuté natrvalo."""
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == 200
    for i in range(1, 5):
        assert zadaj(tablet, dom, "jana", iny(pin(1), i)).kod == 401
    povodny = app.over_pin

    def pad(*_):
        raise RuntimeError("služba skončila")
    monkeypatch.setattr(app, "over_pin", pad)
    assert zadaj(tablet, dom, "jana", pin(1)).kod == 503
    monkeypatch.setattr(app, "over_pin", povodny)
    z = pin_tabletu(dom, tablet)
    assert z["pin_chyby"] == app.PIN_POKUSOV and z["pin_zamknute"] == app.cas(teraz() + app.PIN_ZAMKNUTE)
    assert zadaj(tablet, dom, "jana", pin(1)).kod == 423
    posun(monkeypatch, minutes=15)
    assert zadaj(tablet, dom, "jana", pin(1)).kod == 200 and meno(tablet) == "Jana"


def test_sprava_o_hadani_pocka_kym_ju_dom_prijme(dom, monkeypatch):
    """Výhrada: keď Home Assistant správu neprijme, nesmie sa stratiť. Čaká v databáze a strážca ju skúša znova."""
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == 200
    povodny, skusane = dom.jadro._napis, []
    monkeypatch.setattr(dom.jadro, "_napis", lambda osoby, text: "nesprávny PIN" in text and skusane.append(osoby))
    for i in range(1, 6):
        zadaj(tablet, dom, "jana", iny(pin(1), i))
    cakaj(lambda: skusane and not dom.jadro._oznamuje.locked())
    cakaj_oznam = "SELECT pin_oznam FROM aplikacia_zariadenia WHERE id=%s"
    assert dom.mozog.db.jeden(cakaj_oznam, tablet.id)["pin_oznam"] == dom.osoba("jana") and spravy_o_pin(dom) == []
    monkeypatch.setattr(dom.jadro, "_napis", povodny)
    dom.jadro.oznam_pin()                                                   # tak, ako to o sekundu urobí strážca
    assert [s["osoby"] for s in spravy_o_pin(dom)] == [["jana"]]
    assert dom.mozog.db.jeden(cakaj_oznam, tablet.id)["pin_oznam"] is None
    dom.jadro.oznam_pin()
    assert len(spravy_o_pin(dom)) == 1                                      # doručená sa neopakuje


def test_subezne_hadanie_neprekroci_pat_pokusov(dom, monkeypatch):
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == 200
    pocitane, povodny = [], app.over_pin
    monkeypatch.setattr(app, "over_pin", lambda *a: pocitane.append(1) or povodny(*a))
    osoba = dom.osoba("jana")                           # skúšobná databáza má jedno spojenie, číta sa pred súbehom
    with ThreadPoolExecutor(8) as naraz:
        kody = list(naraz.map(lambda i: tablet.post("/app/pin", osoba=osoba, pin=iny(pin(1), i)).kod, range(1, 9)))
    assert set(kody) <= {401, 423} and kody.count(401) <= app.PIN_POKUSOV - 1 and len(pocitane) == app.PIN_POKUSOV
    z = pin_tabletu(dom, tablet)
    assert z["pin_chyby"] == app.PIN_POKUSOV and z["pin_zamknute"] is not None
    cakaj(lambda: spravy_o_pin(dom))
    time.sleep(0.2)
    assert len(spravy_o_pin(dom)) == 1 and zadaj(tablet, dom, "jana", pin(1)).kod == 423


def test_subeh_dvoch_ludi_na_dvoch_tabletoch(dom):
    jana, peter = dom.telefon("Jana"), dom.telefon("Peter")
    prvy, druhy = dom.telefon(None), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == nastav(peter, pin(2)).kod == 200
    with ThreadPoolExecutor(2) as naraz:
        kody = list(naraz.map(lambda x: zadaj(x[0], dom, x[1], x[2]).kod, ((prvy, "jana", pin(1)), (druhy, "peter", pin(2)))))
    assert kody == [200, 200] and (meno(prvy), meno(druhy)) == ("Jana", "Peter")
    # Janin PIN na Petrovom tablete ho prepne na ňu, prvý tablet ostane jej
    assert zadaj(druhy, dom, "jana", pin(1)).kod == 200 and (meno(prvy), meno(druhy)) == ("Jana", "Jana")


def test_nastavenie_v_druhom_telefone_ktory_medzitym_odhlasili_nezrusi_prvy(dom, monkeypatch):
    """Výhrada: PIN sa nastavuje v telefóne B, ktorý správca počas výpočtu odhlási. PIN v telefóne A sa nesmie stratiť."""
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == 200
    druhy, povodny = dom.telefon("Jana"), app.odtlacok_pinu

    def odhlasia_ho(*a):
        dom.jadro.odhlas(druhy.id)                                          # správca ho odhlásil práve teraz
        return povodny(*a)
    monkeypatch.setattr(app, "odtlacok_pinu", odhlasia_ho)
    o = nastav(druhy, pin(2))
    monkeypatch.setattr(app, "odtlacok_pinu", povodny)
    assert (o.kod, o.json["sprava"]) == (401, app.ODHLASENE)
    assert dom.mozog.db.jeden("SELECT pin FROM aplikacia_zariadenia WHERE id=%s", jana.id)["pin"] is not None
    assert jana.get("/app/pin/moj").json["toto"] is True and zadaj(tablet, dom, "jana", pin(1)).kod == 200


def test_stav_pinu_po_vypnuti_domacnostou_povie_pravdu(dom):
    """Výhrada: domácnosť PIN vypne, odtlačok ostane a po zapnutí znova platí. Človek musí vidieť, že PIN má, a vedieť ho zrušiť."""
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == 200
    dom.profil(suhlasy=MappingProxyType({}))
    assert jana.get("/app/pin/moj").json == {"ok": True, "mozno": False, "nastaveny": True, "toto": True,
                                             "sprava": app.PIN_VYPNUTY}
    assert zadaj(tablet, dom, "jana", pin(1)).json == {"chyba": app.PIN_VYPNUTY}
    assert jana.post("/app/pin/moj", akcia="zrus").json["sprava"] == "PIN je zrušený, na tablete už neplatí."
    assert jana.get("/app/pin/moj").json["nastaveny"] is False


def test_odobraty_clen(dom):
    peter, tablet = dom.telefon("Peter"), dom.telefon(None)
    assert nastav(peter, pin(2)).kod == 200 and zadaj(tablet, dom, "peter", pin(2)).kod == 200 and meno(tablet) == "Peter"
    with tablet.prud() as dalsia:
        dalsia("zmena")
        dom.zmen("odober", osoba=dom.osoba("peter"))
        dom.jadro.obnov()
        dalsia("popis")                                                     # tablet sa vráti hneď, prihlásený ostane
    d = tablet.dom()
    assert (d["relacia"]["meno"], d["spolocny"]["povysenie"]) == (TABLET, None)
    assert [x["meno"] for x in d["spolocny"]["s_pin"]] == ["Jana"]
    assert zadaj(tablet, dom, "peter", pin(2)).json == {"chyba": app.PIN_ZLY}
    assert peter.get("/app/dom.json").kod == 401


def test_restart_servera_pocas_povysenia(dom):
    jana, tablet, druhy = dom.telefon("Jana"), dom.telefon(None), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == 200
    assert zadaj(tablet, dom, "jana", pin(1)).kod == 200 and meno(tablet) == "Jana"
    for i in range(1, app.PIN_POKUSOV + 1):
        zadaj(druhy, dom, "jana", iny(pin(1), i))
    j = dom.jadro
    nove = app.Jadro(j.dom, j.sklad, j.odtlacok, j.subory, j.obal, teraz)
    nove.ha = j.ha
    nove.obnov()
    dom.server.jadro = nove                                                 # služba sa spustila znova, prihlásenia boli v pamäti
    assert tablet.get("/app/dom.json").kod == 401 and tablet.prihlas().kod == 200
    d = tablet.dom()
    assert (d["relacia"]["meno"], d["spolocny"]["povysenie"]) == (TABLET, None)          # PIN treba znova
    assert druhy.prihlas().kod == 200
    assert zadaj(druhy, dom, "jana", pin(1)).json == {"chyba": app.PIN_PRIVELA}           # zámok pokusov platí ďalej
    assert zadaj(tablet, dom, "jana", pin(1)).kod == 200 and meno(tablet) == "Jana"


def test_po_pin_e_tablet_nespravi_co_patri_do_telefonu(dom):
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    assert tablet.prvok("Vchodové dvere") is None                           # obyčajný tablet zámok ani nevidí
    assert nastav(jana, pin(1)).kod == 200 and zadaj(tablet, dom, "jana", pin(1)).kod == 200
    for metoda, cesta in sorted(app.BEZ_POVYSENIA):
        o = tablet.get(cesta) if metoda == "GET" else tablet.post(cesta, akcia="zrus", id=jana.id)
        assert (o.kod, o.json) == (403, {"ok": False, "sprava": app.Z_TELEFONU}), cesta
    assert jana.get("/app/dom.json").kod == 200 and jana.get("/app/pin/moj").json["nastaveny"]      # nič sa nezmenilo
    o = tablet.get("/app/instalacia").telo.decode()
    assert "Pridať domácnosť" in o and "Zariadenia s aplikáciou" not in o and "Odobrať" not in o
    assert tablet.post("/app/rozhovor", otazka="Zamkni dvere.").json == {"ok": False, "odpoved": app.Z_TELEFONU,
                                                                          "sprava": app.Z_TELEFONU}
    assert dom.ha.otazky == []
    o = tablet.povel("Vchodové dvere", "zapni")                             # zamknúť by dom urobil hneď, bez telefónu
    assert (o["ok"], o["sprava"]) == (False, app.Z_TELEFONU)
    assert tablet.povel("Vchodové dvere", "vypni")["ok"]                    # odomknutie si dom vypýta v telefóne
    assert tablet.povel("Roleta", "vypni")["ok"]                            # roleta citlivá nie je
    osoba = dom.osoba("jana")
    assert dom.ha.povely == [(osoba, ZAMOK, "odomkni", None), (osoba, ROLETA, "zatvor", None)]


def test_budik_ukaze_kto_ho_naposledy_nastavil_a_zmazany_zmizne(svet):
    svet.jadro.budiky = app.ZmenyBudikov(svet.priecinok / "stav")
    jana = svet.telefon("Jana")
    cas, opakovanie = "input_datetime." + BUDIK.format("cas"), "input_select." + BUDIK.format("opakovanie")
    b = jana.get("/app/budik").json
    id = b["riadky"][0]["id"]
    assert "zmenil" not in b["riadky"][0]
    assert jana.post("/app/budik", akcia="ulozit", budik_stav=b["budik_stav"], **{f"cas_{id}": "7:05"}).json["ok"]
    assert "zmenil" not in jana.get("/app/budik").json["riadky"][0]        # kým to dom neurobí, nepripíše to nikomu
    svet.ha.stav(cas, "07:05:00")
    b = cakaj(lambda: (x := jana.get("/app/budik").json)["riadky"][0].get("zmenil") == "Jana" and x)
    over(b, ("/app/budik", "get"), "Jana")
    ulozene = app.ZmenyBudikov(svet.priecinok / "stav").vsetky()            # prežije reštart služby
    assert ulozene["r_vzor_reproduktor_spalna"]["osoba"] == svet.osoba("jana")
    assert jana.post("/app/budik", akcia=f"{id}_vypni", budik_stav=b["budik_stav"]).json["ok"]
    assert app.ZmenyBudikov(svet.priecinok / "stav").vsetky() == {}        # zmazaný sa zabudne
    svet.ha.stav(opakovanie, "vypnutý")
    r = cakaj(lambda: (x := jana.get("/app/budik").json["riadky"][0])["zapnuty"] is False and x)
    assert "zmenil" not in r
    (svet.priecinok / "stav" / "budiky.json").write_text("pokazene", encoding="utf-8")
    assert app.ZmenyBudikov(svet.priecinok / "stav").vsetky() == {}


def test_budik_zmeneny_hlasom_sa_nepripise_ani_po_navrate_na_ten_isty_cas(svet):
    """Výhrada: Jana nastaví 7:05, hlas 7:30 a neskôr znova 7:05. Poslednú zmenu urobil hlas, nie Jana."""
    svet.jadro.budiky = app.ZmenyBudikov(svet.priecinok / "stav")
    jana, cas = svet.telefon("Jana"), "input_datetime." + BUDIK.format("cas")
    b = jana.get("/app/budik").json
    id = b["riadky"][0]["id"]
    assert jana.post("/app/budik", akcia="ulozit", budik_stav=b["budik_stav"], **{f"cas_{id}": "7:05"}).json["ok"]
    svet.ha.stav(cas, "07:05:00")
    cakaj(lambda: jana.get("/app/budik").json["riadky"][0].get("zmenil") == "Jana")
    svet.ha.stav(cas, "07:30:00")                                           # hlas
    cakaj(lambda: jana.get("/app/budik").json["riadky"][0]["cas"] == "07:30")
    assert app.ZmenyBudikov(svet.priecinok / "stav").vsetky() == {}        # zabudnuté natrvalo, aj v súbore
    svet.ha.stav(cas, "07:05:00")                                           # hlas znova
    r = cakaj(lambda: (x := jana.get("/app/budik").json["riadky"][0])["cas"] == "07:05" and x)
    assert "zmenil" not in r
    # strážca to zistí aj bez toho, aby sa niekto práve pozeral
    z = app.ZmenyBudikov()
    z.nastavil("b", "o_x", "07:05", "raz", "2026-01-02T04:04:00Z")
    z.over({"b": ("06:30", "raz")})                                         # dom ešte neurobil, čo aplikácia poslala
    assert z.vsetky()["b"]["videne"] is False
    z.over({"b": ("07:05", "raz")})
    assert z.vsetky()["b"]["videne"] is True
    z.over({})                                                              # budík práve neodpovedá: nič sa nevie
    z.over({"b": ("07:30", "raz")})
    z.over({"b": ("07:05", "raz")})
    assert z.vsetky() == {}

def test_pin_najviac_pol_hodiny_a_dvadsat_pokusov_za_den(dom, monkeypatch):
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    kod = pin(2)[:6]
    assert nastav(jana, kod).kod == 200 and zadaj(tablet, dom, "jana", kod).kod == 200
    for _ in range(29):
        posun(monkeypatch, minutes=1)
        assert tablet.post("/app/dotyk").json["povysenie"]
    posun(monkeypatch, minutes=1)
    assert tablet.post("/app/dotyk").json["povysenie"] is None
    for _ in range(25):                             # výhrada: správny PIN sa do denného limitu nepočíta
        assert zadaj(tablet, dom, "jana", kod).kod == 200
    for i in range(1, 21):                          # dvadsať preklepov za deň áno, aj keď ich správny PIN medzitým vynuluje
        assert zadaj(tablet, dom, "jana", iny(kod, i % 4 + 1)).kod == 401
        if i % 4 == 0 and i < 20:
            assert zadaj(tablet, dom, "jana", kod).kod == 200
    o = zadaj(tablet, dom, "jana", kod)
    assert (o.kod, o.json) == (423, {"chyba": "Denný limit pokusov je vyčerpaný. Skúste to neskôr."})
    posun(monkeypatch, days=1)
    assert zadaj(tablet, dom, "jana", kod).kod == 200


def test_osobny_text_neodide_na_tablet_ani_po_pine(dom):
    jana, tablet = dom.telefon("Jana"), dom.telefon(None)
    assert nastav(jana, pin(1)).kod == 200 and zadaj(tablet, dom, "jana", pin(1)).kod == 200
    eid = "todo.redimo_domov_pamat_pripomienky"
    u = {"status": "needs_action", "due": teraz().isoformat(), "summary": "Súkromný odkaz", "osoba": "jana"}
    dom.ha.udaje[eid] = {"items": [u, {**u, "osoba": "peter", "summary": "Iný odkaz"}]}
    dom.ha.stav(eid, "2")
    cakaj(lambda: dom.jadro.dom.pripomienky)
    osobne = jana.dom()["stena"]["hodiny"]["pripomienky"]
    assert [x["text"] for x in osobne] == [u["summary"]]
    assert tablet.dom()["stena"]["hodiny"]["pripomienky"] == [{**osobne[0], "text": ""}]
    with tablet.prud() as dalsia:
        assert u["summary"] not in str(dalsia("zmena"))
    assert jana.dom()["stena"]["hodiny"]["pripomienky"] == osobne
