"""Príchod a odchod podľa telefónu: súhlas človeka, hlásenie na pozadí, stav v Home Assistante a čo z toho urobí modul odchod.

Dom, ľudia a telefóny sú zo skúšky servera aplikácie (testy/test_app.py), Home Assistant je falošný. Kľúče aj adresy vznikajú za
behu. Či hlásenie prišlo z domácej siete, tu určuje skúška, v dome rozhoduje tabuľka trás stroja (domaca_adresa). Hlásenie má
tvar, ktorý posiela obal pre Android (Sluzba.posli): kluc, co, pred, percent a nabija.
"""
import hashlib
import ipaddress
import json
import re
import secrets
import socket
import sys
import threading
from datetime import datetime, timedelta, timezone
from types import MappingProxyType

import pytest

import test_ha_clenovia as tc
from testy import pomoc_ha as ph
from testy import test_ha_aplikacia as tha
from testy import test_modul_odchod as tmo
from testy.test_app import DOMA, INDE, MOBIL_JANY, Telefon, Zasuvka, app, over, posun, svet, teraz, zdroj  # noqa: F401 - svet je pre všetky skúšky

sys.path.insert(0, str(tc.RA / "jadro" / "kardea" / "bin"))
import kardea_pritomnost as kp  # noqa: E402
import kardea_udaje as KU  # noqa: E402

from rd import udaje as U  # noqa: E402

ZAPNUTE = {"pritomnost_aplikacia": True}
NEROZUMIEM = {"ok": False, "sprava": "Tejto požiadavke nerozumiem. Aktualizujte, prosím, aplikáciu."}
NEHLASI = {"ok": False, "sprava": app.NEHLASI}
OK = {"ok": True}


def minut(n: float) -> timedelta:
    return timedelta(minutes=n)


# --- falošný Home Assistant: príkaz prítomnosti a osoby ---------------------------------------------------------------


def _pritomnost(ha, m):
    """Integrácia z aplikacia.py: stav telefónov a pre každého účet a entitu, ktorú server pridá k osobe."""
    ha.telefony = {o: s["stav"] for o, s in m["stavy"].items()}
    return {"ok": True, "zmazane": m["zmazat"], "osoby": {o: {"ucet": "ucet-" + o, "entita": app.TELEFON + o} for o in m["stavy"]}}


def _zmen_osobu(ha, m):
    next(p for p in ha.osoby if p["id"] == m["person_id"])["device_trackers"] = m["device_trackers"]


PRIKAZY_HA = {"redimo_domov/aplikacia_pritomnost": _pritomnost,
              "person/list": lambda ha, m: {"storage": ha.osoby, "config": []},
              "person/update": _zmen_osobu}


@pytest.fixture
def dom(svet, monkeypatch):
    """Svet, v ktorom domácnosť príchod a odchod z telefónu dovolila. Jana má v Home Assistante osobu so svojím telefónom."""
    povodny = Zasuvka.send

    def send(self, text):
        m = json.loads(text)
        if m.get("type") in PRIKAZY_HA:
            return self._vysledok(m["id"], PRIKAZY_HA[m["type"]](self.ha, m))
        return povodny(self, text)
    monkeypatch.setattr(Zasuvka, "send", send)
    svet.ha.telefony = {}
    svet.ha.osoby = [{"id": "jana", "user_id": "ucet-" + svet.osoba("jana"), "device_trackers": [MOBIL_JANY]}]
    svet.jadro.pritomnost = app.Pritomnost(svet.priecinok / "stav")
    svet.siet = {"doma": True}
    monkeypatch.setattr(svet.jadro, "v_domacej_sieti", lambda adresa: svet.siet["doma"])
    svet.profil(suhlasy=MappingProxyType(ZAPNUTE))
    return svet


def stav(svet, kto):
    """Stav telefónu človeka v Home Assistante po najbližšej kontrole strážcu; None, keď tam nie je."""
    svet.jadro.obnov()
    svet.jadro.pritomnost_do_domu(nutne=True)
    return svet.ha.telefony.get(svet.osoba(kto))


def ulozene(svet) -> dict:
    return json.loads((svet.priecinok / "stav" / "pritomnost.json").read_text(encoding="utf-8"))


class Hlasic:
    """Služba obalu pre Android na pozadí: kľúč, ktorý jej vydala aplikácia, a hlásenia presne tak, ako ich pošle."""

    def __init__(self, t, kluc=None):
        self.t, self.kluc = t, kluc

    def zapni(self):
        """Človek ťukol na Zapnúť, aplikácia pošle len akciu a id obalu. Kľúč si obal uloží."""
        o = self.t.post("/app/pozadie", id=self.t.id, akcia="zapni")
        if o.kod == 200:
            self.kluc = o.json["kluc"]
        return o

    def volaj(self, polia):
        """Bez cookie a bez csrf, ako služba na pozadí."""
        susienka, self.t.susienka = self.t.susienka, ""
        try:
            return self.t.volaj("POST", "/app/pozadie/stav", polia)
        finally:
            self.t.susienka = susienka

    def posli(self, co, pred=timedelta(), kluc=None, **navyse):
        """`pred` je, pred koľkými sekundami sa zmena stala (Sluzba.posli)."""
        return self.volaj({"kluc": self.kluc if kluc is None else kluc, "co": co, "pred": int(pred.total_seconds()),
                           "percent": 80, "nabija": 0, **navyse})


def zapnuty(svet, kto):
    t = svet.telefon(kto)
    h = Hlasic(t)
    assert h.zapni().kod == 200
    return t, h


# --- súhlas ----------------------------------------------------------------------------------------------------------


def test_zapina_len_dospely_sam_za_seba_a_len_ked_to_domacnost_dovolila(dom):
    jana, ema, hugo, tablet = (dom.telefon(m) for m in ("Jana", "Ema", "Hugo", None))
    dom.profil(suhlasy=MappingProxyType({}))                                # bez odpovede domácnosti je to vypnuté
    o = jana.get("/app/pozadie/stav")
    over(o.json, ("/app/pozadie/stav", "get"), "Jana")
    assert (o.json["mozno"], o.json["zapnute"], o.json["sprava"]) == (False, False, app.PRITOMNOST_NIE)
    o = Hlasic(jana).zapni()
    assert (o.kod, o.json["sprava"]) == (403, app.PRITOMNOST_NIE) and "kluc" not in o.json
    dom.profil(suhlasy=MappingProxyType(ZAPNUTE))
    for t, veta in ((ema, app.PRITOMNOST_DOSPELY), (hugo, app.PRITOMNOST_DOSPELY), (tablet, app.PRITOMNOST_TABLET)):
        o = t.get("/app/pozadie/stav")
        over(o.json, ("/app/pozadie/stav", "get"), veta)
        assert (o.json["mozno"], o.json["sprava"]) == (False, veta)
        o = Hlasic(t).zapni()
        assert (o.kod, o.json) == (403, {"ok": False, "sprava": veta})
    assert tablet.post("/app/pozadie", id=tablet.id, akcia="vypni").kod == 403
    # dospelá Jana: vidí celé znenie a zapne si to sama, kľúč dostane len jej obal
    o = jana.get("/app/pozadie/stav").json
    assert (o["mozno"], o["zapnute"], o["toto"], o["sprava"], o["prisiel"]) == (True, False, False, "", None)
    assert o["suhlas"] == app.PRITOMNOST_SUHLAS and "Polohu telefón nezisťuje" in o["suhlas"] and o["verzia"]
    h = Hlasic(jana)
    o = h.zapni()
    assert (o.kod, o.json["ok"], o.json["spravy"]) == (200, True, False)
    assert app.KLUC_POZADIA.fullmatch(h.kluc)                                       # tvar, ktorý prijme obal
    o = jana.get("/app/pozadie/stav").json
    over(o, ("/app/pozadie/stav", "get"), "Jana")
    assert (o["zapnute"], o["toto"]) == (True, True)
    z = ulozene(dom)[dom.osoba("jana")]
    odtlacok = hashlib.sha256(h.kluc.encode()).hexdigest()
    assert (z["zariadenie"], z["kluc"], z["stav"], z["prisiel"]) == (jana.id, "sha256:" + odtlacok, app.NEVIE, None)
    assert dom.mozog.db.jeden("SELECT pozadie FROM aplikacia_zariadenia WHERE id=%s", jana.id)["pozadie"] == odtlacok
    assert h.kluc not in json.dumps(ulozene(dom))                                   # kľúč sám dom nemá
    assert stav(dom, "jana") == app.NEVIE                                           # kým sa telefón neozve, nevie sa


# --- hlásenia ----------------------------------------------------------------------------------------------------------


def test_prichod_odchod_stare_a_zopakovane_hlasenia(dom, monkeypatch):
    jana, h = zapnuty(dom, "Jana")
    ja, t0 = dom.osoba("jana"), teraz()
    o = h.posli("wifi", minut(60))
    assert (o.kod, o.json) == (200, OK)                                             # odpoveď nič z domu nepovie
    assert stav(dom, "jana") == app.DOMA
    # zopakované hlásenie a staršia udalosť nič nezmenia
    assert h.posli("wifi", minut(60)).json == OK and h.posli("bezwifi", minut(70)).json == OK
    assert stav(dom, "jana") == app.DOMA and ulozene(dom)[ja]["odisiel"] is None
    # odchod: telefón je dlhšie bez Wi-Fi a hlásenie príde odinakiaľ, so skutočným časom
    posun(monkeypatch, hours=1)
    dom.siet["doma"] = False
    assert h.posli("bezwifi", minut(2)).json == OK
    assert stav(dom, "jana") == app.PREC
    assert h.posli("tep").json == OK and stav(dom, "jana") == app.PREC               # stále preč
    o = jana.get("/app/pozadie/stav").json
    assert (o["prisiel"], o["odisiel"]) == (app.cas(t0 - minut(60)), app.cas(teraz() - minut(2)))
    # pripojenie k inej Wi-Fi, ktoré sa dostane domov, nie je príchod
    posun(monkeypatch, minutes=16)
    assert h.posli("wifi", minut(1)).json == OK
    assert stav(dom, "jana") == app.NEVIE and jana.get("/app/pozadie/stav").json["prisiel"] == app.cas(t0 - minut(60))
    # pravidelné hlásenie z domácej siete nesie súčasný čas a napraví, čo dom nevedel
    dom.siet["doma"] = True
    assert h.posli("tep").json == OK and stav(dom, "jana") == app.DOMA
    assert jana.get("/app/pozadie/stav").json["prisiel"] == app.cas(teraz())
    # chybné hlásenie s platným kľúčom: odpoveď 400 bez čohokoľvek z domu
    for zle in ({"co": "doma", "pred": "1"}, {"co": "wifi", "pred": "-1"}, {"co": "wifi"}, {"co": "wifi", "pred": "1e3"},
                {"pred": "1"}):
        o = h.volaj({"kluc": h.kluc, **zle})
        assert (o.kod, o.json) == (400, NEROZUMIEM)


def test_mlciaci_telefon_neznamena_doma_ani_prec(dom, monkeypatch):
    _, h = zapnuty(dom, "Jana")
    assert h.posli("wifi", minut(1)).json == OK and stav(dom, "jana") == app.DOMA
    posun(monkeypatch, hours=1, minutes=29)
    assert stav(dom, "jana") == app.DOMA
    posun(monkeypatch, minutes=2)
    assert stav(dom, "jana") == app.NEVIE
    assert h.posli("tep").json == OK                                               # pravidelné hlásenie z domácej siete
    assert stav(dom, "jana") == app.DOMA


def test_dva_telefony_hlasi_ten_zapnuty_naposledy(dom):
    prvy, a = zapnuty(dom, "Jana")
    assert a.posli("wifi", minut(5)).json == OK and stav(dom, "jana") == app.DOMA
    druhy, b = zapnuty(dom, "Jana")
    assert prvy.get("/app/pozadie/stav").json["toto"] is False and druhy.get("/app/pozadie/stav").json["toto"] is True
    o = a.posli("bezwifi", minut(2))
    assert (o.kod, o.json) == (401, NEHLASI)                                        # predošlý telefón zmaže kľúč a prestane
    assert stav(dom, "jana") == app.NEVIE                                           # nový sa ešte neozval
    assert b.posli("wifi", minut(1)).json == OK and stav(dom, "jana") == app.DOMA
    assert list(ulozene(dom)) == [dom.osoba("jana")]


def test_kto_hlasi_urci_len_kluc(dom):
    jana, h = zapnuty(dom, "Jana")
    peter = dom.telefon("Peter")
    ja = dom.osoba("jana")
    zle = (secrets.token_urlsafe(32), h.kluc[:-1], h.kluc + "A", "")               # cudzí, skrátený, predĺžený a žiadny kľúč
    for kluc in zle:
        o = h.posli("wifi", minut(1), kluc=kluc)
        assert (o.kod, o.json) == (401, NEHLASI)
    assert stav(dom, "jana") == app.NEVIE and ulozene(dom)[ja]["poradie"] == 0
    # pole id ani zariadenie nerozhoduje: Janin kľúč s číslom Petrovho telefónu hlási za Janu
    assert h.posli("wifi", minut(1), id=peter.id, zariadenie=peter.id).json == OK
    assert stav(dom, "jana") == app.DOMA and list(ulozene(dom)) == [ja]
    for _ in range(app.POKUSOV - len(zle)):
        assert h.posli("bezwifi", minut(1), kluc=zle[0]).kod == 401
    o = h.posli("bezwifi", minut(1))
    assert (o.kod, o.json["ok"]) == (429, False)                                     # hádať sa nedá ani pomaly
    assert stav(dom, "jana") == app.DOMA


def test_beh_pre_spravy_bez_suhlasu_s_prichodmi_nic_nezapise(dom):
    """Kto má beh na pozadí len pre správy z domu, tomu telefón hlási tiež. Dom to prijme, no príchod ani odchod nezapíše."""
    dom.profil(suhlasy=MappingProxyType({"pozadie_spravy": True}))
    t, h = zapnuty(dom, "Ema")                                                      # dieťa, príchody nehlási
    assert h.posli("wifi", minut(1)).json == OK
    assert stav(dom, "ema") is None and dom.osoba("ema") not in dom.jadro.pritomnost.ludia
    dom.profil(suhlasy=MappingProxyType({}))                                        # domácnosť súhlas odvolala
    assert h.posli("tep").json == NEHLASI and t.post("/app/pozadie", id=t.id, akcia="zapni").kod == 403


def test_beh_pre_polohu_prichody_nezapne_tie_maju_vlastny_suhlas(dom):
    """Zdieľanie polohy zapne beh na pozadí s ucel=poloha presne tak, ako to posiela behnapozadi.js. Príchod a odchod tým nezačne
    hlásiť ani dospelý v domácnosti, ktorá ich dovolila; zapne si ich až sám. Kto ich už hlási, tomu ich zapnutie pre polohu nevezme."""
    dom.profil(suhlasy=MappingProxyType({**ZAPNUTE, "poloha": True}))
    js = zdroj("behnapozadi.js")
    volanie = re.search(r'vybav\("/app/pozadie", \{akcia: "(zapni)", ucel: "(\w+)", id: cely\(\)\.id\}\)', js)
    assert volanie and re.search(r"export const zapni = .*prepni\(true, false, true\);", js)    # cesta z kdesme.js
    jana, ja = dom.telefon("Jana"), dom.osoba("jana")
    o = jana.post("/app/pozadie", id=jana.id, akcia=volanie[1], ucel=volanie[2])
    assert o.kod == 200 and app.KLUC_POZADIA.fullmatch(o.json["kluc"])
    h = Hlasic(jana, o.json["kluc"])
    assert jana.get("/app/pozadie/stav").json["zapnute"] is False and ja not in dom.jadro.pritomnost.ludia
    assert h.posli("wifi", minut(1)).json == OK and stav(dom, "jana") is None       # hlásenie prijme, príchod nezapíše
    assert jana.post("/app/pozadie", id=jana.id, akcia="zapni", ucel="vsetko").kod == 400
    # príchody a odchody zapne až výslovne; ďalšie zapnutie pre polohu v tom istom telefóne ich nevypne
    assert h.zapni().kod == 200 and jana.get("/app/pozadie/stav").json["toto"] is True
    o = jana.post("/app/pozadie", id=jana.id, akcia="zapni", ucel="poloha")
    assert o.kod == 200 and jana.get("/app/pozadie/stav").json["toto"] is True
    assert Hlasic(jana, o.json["kluc"]).posli("wifi", minut(1)).json == OK and stav(dom, "jana") == app.DOMA
    assert h.posli("tep").json == NEHLASI                                          # starý kľúč už neplatí


def test_bez_wifi_kratsie_ako_90_sekund_nic_nezmeni(dom):
    _, h = zapnuty(dom, "Jana")
    ja = dom.osoba("jana")
    assert h.posli("wifi", minut(5)).json == OK and stav(dom, "jana") == app.DOMA
    dom.siet["doma"] = False
    for sekund in (0, app.ODCHOD_S - 1):
        assert h.posli("bezwifi", timedelta(seconds=sekund)).json == OK
    assert stav(dom, "jana") == app.DOMA and ulozene(dom)[ja]["odisiel"] is None
    assert h.posli("bezwifi", timedelta(seconds=app.ODCHOD_S)).json == OK and stav(dom, "jana") == app.PREC


def test_prepnutie_telefonu_je_cele_alebo_nijake(dom, monkeypatch):
    prvy, a = zapnuty(dom, "Jana")
    ja = dom.osoba("jana")
    assert a.posli("wifi", minut(5)).json == OK and stav(dom, "jana") == app.DOMA
    druhy = dom.telefon("Jana")

    def zlyha(*_):
        raise RuntimeError("zápis do databázy neprešiel")

    with monkeypatch.context() as m:
        m.setattr(dom.jadro.pozadie, "novy_kluc", zlyha)
        o = Hlasic(druhy).zapni()
    assert o.kod == 503 and "kluc" not in o.json
    assert ulozene(dom)[ja]["zariadenie"] == prvy.id and druhy.get("/app/pozadie/stav").json["toto"] is False
    dom.siet["doma"] = False
    assert a.posli("bezwifi", minut(2)).json == OK and stav(dom, "jana") == app.PREC    # pôvodný telefón hlási ďalej

    def plno(*_):
        raise OSError("Plný disk")

    with monkeypatch.context() as m:                                               # zlyhá zápis príchodov: databáza sa vráti
        m.setattr(app.os, "replace", plno)
        assert Hlasic(druhy).zapni().kod == 503
    odtlacok = hashlib.sha256(a.kluc.encode()).hexdigest()
    assert dom.mozog.db.jeden("SELECT pozadie FROM aplikacia_zariadenia WHERE id=%s", prvy.id)["pozadie"] == odtlacok
    assert not dom.mozog.db.jeden("SELECT pozadie FROM aplikacia_zariadenia WHERE id=%s", druhy.id)["pozadie"]
    assert ulozene(dom)[ja]["zariadenie"] == prvy.id


# --- vypnutie a reštart --------------------------------------------------------------------------------------------------


def test_siet_a_aplikacia_obnovia_zdroje_pri_jednej_osobe(dom):
    jana, h = zapnuty(dom, "Jana")
    ja = dom.osoba("jana")
    osoba = dom.ha.osoby[0]
    siet = kp.PREDPONA + ja
    chcem = {osoba["user_id"]: siet}
    assert h.posli("wifi", minut(1)).json == OK
    assert stav(dom, "jana") == app.DOMA
    # Sieť zapísala zoznam načítaný ešte pred pridaním aplikácie.
    osoba["device_trackers"] = [MOBIL_JANY, siet]
    assert stav(dom, "jana") == app.DOMA
    spolu = [MOBIL_JANY, siet, app.TELEFON + ja]
    assert osoba["device_trackers"] == spolu
    kp.k_osobam(dom.jadro.ha, chcem)
    assert osoba["device_trackers"] == spolu
    assert jana.post("/app/pozadie", id=jana.id, akcia="vypni").kod == 200
    assert osoba["device_trackers"] == [MOBIL_JANY, siet]


def test_vypnutim_sa_hlasenia_zmazu_a_dom_po_sebe_uprace(dom):
    jana, h = zapnuty(dom, "Jana")
    ja = dom.osoba("jana")
    assert h.posli("wifi", minut(1)).json == OK and stav(dom, "jana") == app.DOMA
    assert dom.ha.osoby[0]["device_trackers"] == [MOBIL_JANY, app.TELEFON + ja]      # pri osobe ako ostatné zdroje
    o = jana.post("/app/pozadie", id=jana.id, akcia="vypni")
    assert (o.kod, o.json["sprava"], o.json["spravy"]) == (200, "Vypnuté. Dom zabudol, kedy ste prišli a odišli.", False)
    assert ja not in ulozene(dom)
    assert h.posli("wifi", minut(1)).json == NEHLASI                                # kľúč už neplatí
    assert stav(dom, "jana") is None and dom.ha.osoby[0]["device_trackers"] == [MOBIL_JANY]
    assert jana.post("/app/pozadie", id=jana.id, akcia="vypni").json["sprava"] == "Príchody a odchody z telefónu zapnuté neboli."
    # odhlásený telefón už nehlási a dom ho zabudne
    jana2, h2 = zapnuty(dom, "Jana")
    assert h2.posli("wifi", minut(1)).json == OK and stav(dom, "jana") == app.DOMA
    assert dom.jadro.odhlas(jana2.id)
    assert h2.posli("tep").json == NEHLASI
    assert stav(dom, "jana") is None and ulozene(dom) == {}
    # domácnosť súhlas vypne: dom zabudne každého a zapnúť sa to nedá, kým ho nevráti; potom si to každý zapne znova
    peter, hp = zapnuty(dom, "Peter")
    assert hp.posli("wifi", minut(1)).json == OK and stav(dom, "peter") == app.DOMA
    dom.profil(suhlasy=MappingProxyType({"pritomnost_aplikacia": False}))
    assert stav(dom, "peter") is None and ulozene(dom) == {} and dom.ha.telefony == {}
    assert hp.posli("wifi", minut(1)).json == NEHLASI
    assert peter.get("/app/pozadie/stav").json["mozno"] is False and Hlasic(peter).zapni().kod == 403
    dom.profil(suhlasy=MappingProxyType(ZAPNUTE))
    assert peter.get("/app/pozadie/stav").json["zapnute"] is False


def test_po_restarte_sluzby_plati_posledny_stav_a_stare_hlasenie_sa_neprijme(dom, monkeypatch):
    _, h = zapnuty(dom, "Jana")
    assert h.posli("wifi", minut(1)).json == OK and stav(dom, "jana") == app.DOMA
    j = dom.jadro
    restart = app.Jadro(j.dom, j.sklad, j.odtlacok, j.subory, j.obal, teraz, pritomnost=app.Pritomnost(dom.priecinok / "stav"))
    restart.ha = j.ha
    restart.obnov()
    monkeypatch.setattr(restart, "v_domacej_sieti", lambda adresa: dom.siet["doma"])
    dom.server.jadro = dom.jadro = restart
    assert stav(dom, "jana") == app.DOMA                                            # osoba medzitým z domu neodišla
    dom.siet["doma"] = False
    assert h.posli("bezwifi", minut(3)).json == OK and h.posli("wifi", minut(1)).json == OK   # staršie a zopakované nič nezmenia
    assert stav(dom, "jana") == app.DOMA
    poskodeny = dom.priecinok / "stav" / "pritomnost.json"
    poskodeny.write_text("{", encoding="utf-8")
    assert app.Pritomnost(dom.priecinok / "stav").ludia == {}                       # pokazený súbor: zapne sa znova


# --- noc ---------------------------------------------------------------------------------------------------------------


def test_v_noci_odide_peter_jana_ostane_doma_a_jej_neskore_hlasenie_odchod_nespusti(dom):
    jana, hj = zapnuty(dom, "Jana")
    _, hp = zapnuty(dom, "Peter")
    for h in (hj, hp):
        assert h.posli("wifi", timedelta(hours=5)).json == OK
    assert datetime.fromisoformat(ph.HODINY["teraz"]).hour < 5                     # skúška beží v noci
    # Jana vyšla na chvíľu pred dom bez Wi-Fi; hlásenie o tom príde až z domácej siete, keď už je späť
    assert hj.posli("bezwifi", minut(1.5)).json == OK and stav(dom, "jana") == app.DOMA
    assert hj.posli("wifi", minut(0.5)).json == OK and stav(dom, "jana") == app.DOMA
    o = jana.get("/app/pozadie/stav").json
    assert (o["odisiel"], o["prisiel"]) == (app.cas(teraz() - minut(1.5)), app.cas(teraz() - minut(0.5)))
    # Peter naozaj odišiel, hlásenie príde odinakiaľ
    dom.siet["doma"] = False
    assert hp.posli("bezwifi", minut(2)).json == OK
    assert stav(dom, "peter") == app.PREC and stav(dom, "jana") == app.DOMA


def test_modul_odchod_v_noci_nevypne_dom_ked_je_doma_niekto_iny():
    """Stavy, ktoré server aplikácie dá telefónom (predošlá skúška), použije modul odchod ako ostatné zdroje."""
    h = tmo.dom(teraz=datetime(2026, 1, 14, 23, 0, tzinfo=timezone.utc))
    h.cakaj(60)
    h.zmen(tmo.TELEFONY[1], app.PREC)                                                # Peter odišiel
    h.cakaj(30 * 60)
    assert h.states(tmo.PREC) == "off" and h.states(tmo.SVETLO) == "on"
    h.zmen(tmo.TELEFONY[0], app.NEVIE)                                               # Janin telefón dlho mlčí
    h.cakaj(30 * 60)
    assert h.states(tmo.PREC) == "off" and h.states(tmo.SVETLO) == "on"


# --- domáca sieť, Home Assistant a výpis údajov -------------------------------------------------------------------------


def test_domacu_siet_urci_dom_podla_smerovaca_nie_telefon():
    def hexa(adresa):
        return f"{int.from_bytes(ipaddress.IPv4Address(adresa).packed, sys.byteorder):08X}"
    nic = str(ipaddress.IPv4Address(0))
    lan, vpn = (ipaddress.ip_network(a + "/24", strict=False) for a in (DOMA, INDE))

    def cesta(karta, siet, brana, priznaky):
        return f"{karta}\t{hexa(siet.network_address)}\t{hexa(brana)}\t{priznaky}\t0\t0\t0\t{hexa(siet.netmask)}\t0\t0\t0"
    hlavicka = "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT"
    trasy = "\n".join((hlavicka, cesta("eth0", ipaddress.ip_network(nic + "/0"), lan[1], "0003"), cesta("eth0", lan, nic, "0001"),
                       cesta("wg0", vpn, nic, "0001")))
    assert app.domaca_adresa(str(lan[77]), trasy)
    assert not app.domaca_adresa(str(vpn[5]), trasy)                                # VPN je mimo domu
    assert not app.domaca_adresa("127.0.0.1", trasy) and not app.domaca_adresa("niekde", trasy)
    assert not app.domaca_adresa(str(lan[77]), "\n".join((hlavicka, cesta("eth0", lan, nic, "0001"))))   # bez smerovača
    assert app.domaca_adresa(str(lan[77]), hlavicka + "\nzle") is None


def test_v_home_assistante_ma_stav_len_platny_clen_a_zmizne_ked_ho_server_neposle(monkeypatch):
    monkeypatch.setattr(tc.tss, "SCHEMA", tc.SCHEMA)
    monkeypatch.setitem(ph.HODINY, "teraz", ph.HODINY["teraz"])

    async def skuska(ha, p):
        ha.states.async_set = lambda eid, stav, a: ha.stav(eid, stav, **a)
        ha.states.async_remove = lambda eid: ha.stavy.pop(eid, None)
        zmazane = []

        async def volaj(domena, akcia, data, blocking):
            zmazane.append((domena, akcia, data, blocking))

        ha.services.async_call = volaj
        a, (prikaz,) = p.domov.aplikacia, tha.modul(p.domov).PRIKAZY_PRITOMNOSTI
        jana = p.mozog.clen("jana")
        eid, clen = a.entita_telefonu(jana), p.domov.clenovia.podla_cisla(jana)
        await prikaz(ha, p, {"id": 7, "stavy": {jana: {"stav": app.DOMA}, "o_cudzi": {"stav": app.DOMA}}})
        assert p.von.pop() == {"ok": True, "osoby": {jana: {"ucet": clen["ucet"], "entita": eid}}}
        s = ha.stavy[eid]
        assert s.state == app.DOMA and s.attributes["source_type"] == "router" and clen["meno"] in s.name
        assert [e for e in ha.stavy if e.startswith(app.TELEFON)] == [eid]
        await prikaz(ha, p, {"id": 8, "stavy": {jana: {"stav": "lietam"}}})          # neznámy stav sa nezapíše
        assert p.von.pop()["osoby"] == {} and eid not in ha.stavy
        await prikaz(ha, p, {"id": 9, "stavy": {jana: {"stav": app.NEVIE}}})
        assert p.von.pop()["ok"] and ha.stavy[eid].state == app.NEVIE
        cudzi = tha.Povely(ha, p.domov, p.mozog, ucet=tha.PETER)
        await prikaz(ha, cudzi, {"id": 10, "stavy": {}})
        assert cudzi.chyby == ["not_allowed"] and ha.stavy[eid].state == app.NEVIE    # len stroj mozog
        await prikaz(ha, p, {"id": 11, "stavy": {}, "zmazat": [jana]})
        assert p.von.pop() == {"ok": True, "osoby": {}, "zmazane": [jana]} and eid not in ha.stavy
        assert zmazane == [("recorder", "purge_entities", {"entity_id": [eid], "keep_days": 0}, True)]
    tha.beh(monkeypatch, skuska)


def test_vypis_ukaze_prichod_a_odchod_len_tomu_komu_patri(tmp_path, monkeypatch):
    monkeypatch.setattr(KU, "KOREN", tmp_path)
    jana, peter = "o_jana_cislo", "o_peter_cislo"
    zaznam = {"zariadenie": "abc234", "kluc": "verejny-hlasiaci", "zapnute": "2026-01-02T03:00:00Z", "poradie": 7,
              "stav": app.DOMA, "ozvalo": "2026-01-02T03:04:00Z", "prisiel": "2026-01-02T02:00:00Z", "odisiel": None}
    subor = tmp_path / KU.PRITOMNOST.lstrip("/")
    subor.parent.mkdir(parents=True)
    subor.write_text(json.dumps({jana: zaznam, peter: {**zaznam, "zariadenie": "def567"}}), encoding="utf-8")
    ludia = KU.spoj_ludi([{"id": "jana", "meno": "Jana", "oslovenie": "Jana"},
                          {"id": "peter", "meno": "Peter", "oslovenie": "Peter"}],
                         [{"osoba": jana, "profil": "jana", "meno": "Jana", "ucet": None},
                          {"osoba": peter, "profil": "peter", "meno": "Peter", "ucet": None}])
    v = KU.Vypis()
    v.clovek = KU.Clovek(ludia[0], ludia[1:])
    v.pritomnost_z_telefonu()
    (s,) = v.casti["clenovia"]
    assert s["co"] == "pritomnost_telefon" and s["zdroj"] == 1 and s["preco"] == []
    (r,) = s["udaje"]
    assert r["osoba"] == jana and r["zariadenie"] == "abc234" and "kluc" not in r and "poradie" not in r
    veta = U._riadok(s["co"], r)
    assert "hlási telefón abc234" in veta and "naposledy prišiel" in veta and "odišiel" not in veta
    spolu = KU.Vypis()                                                               # spoločný výpis ich len spočíta
    spolu.pritomnost_z_telefonu()
    assert [(x["udaje"], x["zdroj"], x["preco"]) for x in spolu.casti["clenovia"]] == [([], 2, ["osobne"])]
    subor.unlink()
    bez = KU.Vypis()
    bez.pritomnost_z_telefonu()
    assert bez.casti == {} and bez.chyby == []                                       # kto to nezapol, nemá nič


def test_pozadie_len_pre_overeny_telefon_a_samostatny_kluc(dom):
    from rd.suhlasy import otazky
    assert {"tablet_pin", "pritomnost_aplikacia"} <= otazky().keys()
    tablet = Telefon(dom)
    assert tablet.pridaj(dom.pozvanka("Jana", tablet=True), "Telefón").kod == 200 and tablet.prihlas().kod == 200
    assert "pozadie" not in tablet.dom() and tablet.post("/app/pozadie", id=tablet.id, akcia="zapni").kod == 403
    t = dom.telefon("Jana")
    t.hlas(4)
    assert t.dom()["pozadie"] and "pozadie_spravy" not in t.dom()
    assert t.post("/app/pozadie", id=tablet.id, akcia="zapni").kod == 403
    kluc = t.post("/app/pozadie", akcia="zapni", id=t.ident).json["kluc"]           # aplikácia posiela id obalu
    assert len(kluc) == 43 and kluc not in str(ulozene(dom))
    assert kluc not in str(dom.mozog.db.riadky("SELECT * FROM aplikacia_zariadenia"))
    h = Hlasic(t, kluc)
    assert h.posli("wifi", minut(5), kluc=t.csrf).kod == 401
    assert h.posli("wifi", minut(5)).json == OK and stav(dom, "jana") == app.DOMA
    dom.siet["doma"] = False
    assert h.posli("bezwifi", minut(2)).kod == 200 and stav(dom, "jana") == app.PREC
    assert t.post("/app/pozadie", akcia="vypni", id=t.ident).json["ok"] and h.posli("tep").kod == 401


def test_chyba_zapisu_nepotvrdi_zapnutie_hlasenie_ani_vypnutie(dom, monkeypatch):
    t, h = zapnuty(dom, "Jana")
    pred = ulozene(dom)
    c = dom.priecinok / "stav"

    def plno(*a):
        raise OSError("Plný disk")

    monkeypatch.setattr(app.os, "replace", plno)
    assert Hlasic(t).zapni().kod == 503
    assert h.posli("wifi", minut(5)).kod == 503
    assert t.post("/app/pozadie", id=t.id, akcia="vypni").kod == 503
    assert not (c / "pritomnost.json.novy").exists()
    assert app.Pritomnost(c).ludia == pred == dom.jadro.pritomnost.ludia


def test_obnovovanie_ma_strop_zmena_prejde(dom, monkeypatch):
    _, h = zapnuty(dom, "Jana")
    assert h.posli("wifi", minut(10)).kod == 200
    posun(monkeypatch, seconds=1)
    assert h.posli("tep").kod == 200
    posun(monkeypatch, seconds=1)
    assert h.posli("tep").kod == 429                                               # bez zmeny najviac dve za štvrťhodinu
    posun(monkeypatch, minutes=2)                                                # bez Wi-Fi je až po poslednom ozvaní
    dom.siet["doma"] = False
    assert h.posli("bezwifi", minut(1.5)).kod == 200 and stav(dom, "jana") == app.PREC
    posun(monkeypatch, minutes=15)
    assert h.posli("tep").kod == 200 and stav(dom, "jana") == app.PREC


def test_vzdialeny_tls_vstup_neotvori_ine_trasy(dom, monkeypatch):
    t, h = zapnuty(dom, "Jana")
    dom.siet["doma"] = False
    s = socket.create_server(("127.0.0.1", 0))
    with app.Server(s.getsockname(), dom.jadro, dom.server.tls, dom.server.autorita, s) as server:
        monkeypatch.setattr(dom, "port", s.getsockname()[1])
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        try:
            assert t.get("/app/dom.json").kod == t.get("/app/pozadie/stav").kod == 404
            assert t.post("/app/pozadie", id=t.id, akcia="vypni").kod == 404
            assert t.volaj("POST", "/app/pozadie/prud", {"kluc": h.kluc}).kod == 404
            assert t.volaj("GET", "/app/pozadie/prud", **{"X-Pozadie": h.kluc}).kod == 403   # prúd prepustí, správy sú vypnuté
            assert h.posli("bezwifi", minut(2)).kod == 200 and stav(dom, "jana") == app.PREC
            dom.profil(suhlasy=MappingProxyType({}))                                # bez súhlasu vstup nič neprijme
            with pytest.raises(OSError):
                h.posli("tep")
        finally:
            server.shutdown()


def test_vymazanie_historie_sa_po_poruche_zopakuje(dom, monkeypatch):
    t, _ = zapnuty(dom, "Jana")
    with monkeypatch.context() as m:
        m.setitem(PRIKAZY_HA, "redimo_domov/aplikacia_pritomnost", lambda ha, data: {"ok": False})
        assert t.post("/app/pozadie", akcia="vypni", id=t.id).kod == 503
    dom.jadro.pritomnost = app.Pritomnost(dom.priecinok / "stav")
    assert dom.jadro.pritomnost.zmazat == {dom.osoba("jana")}
    assert Hlasic(t).zapni().kod == 503
    assert stav(dom, "jana") is None and ulozene(dom) == {}
