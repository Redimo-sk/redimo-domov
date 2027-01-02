"""Zámok aplikácie: zariadenie človeka, ktoré si ho zaplo, sa otvorí až po podpise druhým kľúčom, ktorý telefón použije len po
overení človeka. Rozhoduje server na jednom mieste. Dom, ľudia a telefóny sú zo skúšky servera aplikácie (testy/test_app.py)."""
import base64
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from rd.kroky import k15_aplikacia as k15
from testy.test_app import (SVETLO, ZMLUVA, Telefon, app, cakaj, over, posun, prechod, svet,  # noqa: F401 - svet je pre všetky skúšky
                            teraz)

ZAMKNUTE = {"ok": False, "sprava": app.ZAMKNUTA, "zamknute": True}
# Trasy bez prihlásenia, ktoré zamknuté zariadenie smie, lebo cookie nečítajú a nič o domácnosti nevracajú.
VEREJNE = {("GET", "/app/"), ("GET", "/tablet"), ("GET", "/app/obal"), ("GET", "/app/redimo-domov.apk"), ("GET", "/autorita.crt"),
           ("POST", "/zariadenie/nove"), ("POST", "/zariadenie/vyzva"), ("POST", "/zariadenie/prihlas"), ("POST", "/app/pozadie/stav"),
           ("GET", "/app/pozadie/prud"), ("POST", "/app/pozadie/poloha"), ("GET", "/app/povod.json")}


def novy_kluc():
    from cryptography.hazmat.primitives.asymmetric import ec
    return ec.generate_private_key(ec.SECP256R1())


def verejny(kluc):
    from cryptography.hazmat.primitives import serialization as s
    return app.b64url(kluc.public_key().public_bytes(s.Encoding.DER, s.PublicFormat.SubjectPublicKeyInfo))


def podpis(t, kluc, ucel, vyzva):
    """Podpis tak, ako ho telefón urobí kľúčom zámku hneď po overení človeka."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    return app.b64url(kluc.sign(app.na_podpis(ucel, t.svet.jadro._domacnost.cislo, t.svet.jadro.odtlacok, vyzva),
                                ec.ECDSA(hashes.SHA256())))


def vyzva(t):
    """Výzva pre prihlásenie, ktoré drží telefón `t` (cookie ide s ňou)."""
    o = t.volaj("POST", "/zariadenie/vyzva", {"id": t.id})
    assert o.kod == 200, o.telo
    return o.json["vyzva"]


def zapni(t, kluc=None):
    t.zamok = kluc or novy_kluc()
    v = vyzva(t)
    return t.post("/app/zamok", akcia="zapni", kluc=verejny(t.zamok), vyzva=v, podpis=podpis(t, t.zamok, "zamok-zapni", v))


def odomkni(t, kluc=None, ucel="odomknutie"):
    v = vyzva(t)
    return t.post("/app/odomkni", vyzva=v, podpis=podpis(t, kluc or t.zamok, ucel, v))


def vypni(t, kluc=None):
    v = vyzva(t)
    return t.post("/app/zamok", akcia="vypni", vyzva=v, podpis=podpis(t, kluc or t.zamok, "zamok-vypni", v))


def druhe_prihlasenie(t):
    """To isté zariadenie prihlásené druhýkrát, napríklad druhé okno."""
    d = Telefon(t.svet)
    d.kluc, d.id = t.kluc, t.id
    assert d.prihlas().kod == 200
    return d


def ms(kedy):
    return int(kedy.timestamp() * 1000)


def stav(t):
    return t.get("/relacia.json").json["zamok"]


def relacia(svet, t):
    """Prihlásenie telefónu `t` na serveri."""
    return next(r for r in svet.jadro.relacie.values() if r.zariadenie == t.id and f"={r.token}" in t.susienka)


def test_bez_zapnuteho_zamku_sa_nic_nemeni_a_tablet_zamok_nema(svet):
    jana, tablet = svet.telefon("Jana"), svet.telefon(None)
    r = jana.get("/relacia.json").json
    over(r, "Relacia", "Jana")
    assert r["zamok"] == {"zapnuty": False, "mozno": True, "do": None} and r["meno"] == "Jana"
    o = jana.post("/app/dotyk")
    assert (o.kod, o.json) == (200, {"ok": True, "povysenie": None, "zamok": r["zamok"]})
    assert jana.post("/app/zamkni").kod == 200 and jana.dom()["v"] == 1                     # zamknúť nie je čo
    o = jana.post("/app/odomkni", vyzva=vyzva(jana), podpis="x")
    assert (o.kod, o.json["sprava"]) == (409, app.BEZ_ZAMKU)
    assert stav(tablet) == {"zapnuty": False, "mozno": False, "do": None}
    o = zapni(tablet)
    assert (o.kod, o.json["sprava"]) == (403, app.ZAMOK_TABLET) and tablet.dom()["v"] == 1
    assert svet.mozog.db.riadky("SELECT id FROM aplikacia_zariadenia WHERE zamok IS NOT NULL") == []


def test_kazda_trasa_bez_odomknutia_je_zamknuta(svet):
    """Trasy sa berú zo servera, aj tie bez prihlásenia: každá, ktorú niekto pridá neskôr, je zamknutá, kým ju nedá do krátkeho
    zoznamu výnimiek. Prehľad zariadení na stránke bez prihlásenia zamknuté zariadenie nedostane."""
    assert app.ZAMKNUTE_SMIE == {("GET", "/relacia.json"), ("POST", "/app/odomkni"), ("POST", "/app/zamkni"),
                                 ("GET", "/app/prud"), ("POST", "/app/zariadenie"), *VEREJNE}
    assert app.ZAMKNUTE_SMIE <= set(app.TRASY) and {t for t, (_, v) in app.TRASY.items() if v} - VEREJNE == {
        ("GET", "/app/instalacia")}
    jana = svet.telefon("Jana")
    assert zapni(jana).kod == 200 and jana.dom()["v"] == 1                  # kto zámok zapol, je práve overený
    jana.hlas(3)                                                            # obal sa ozve, správkyňa má prehľad zariadení
    assert "Zariadenia s aplikáciou" in jana.get("/app/instalacia").telo.decode()
    assert jana.post("/app/zamkni").kod == 200
    volane = []
    zamknute = [(m, c, meno) for (m, c), (meno, _) in app.TRASY.items() if (m, c) not in app.ZAMKNUTE_SMIE]
    assert len(zamknute) >= 15
    with pytest.MonkeyPatch.context() as m:                                 # obsluha trasy sa nesmie ani začať
        for _, _, meno in zamknute:
            m.setattr(app.Rozhranie, meno, lambda self, *_, meno=meno: volane.append(meno) or self._json(200, {}))
        for metoda, cesta, _ in zamknute:
            if cesta == "/app/hlas":                   # zvuk má CSRF v hlavičke, zamknutý server telo nečíta
                o = jana.volaj(metoda, cesta, b"", **{"Content-Type": "audio/wav", "X-Portal-CSRF": jana.csrf})
            else:
                o = jana.get(cesta) if metoda == "GET" else jana.post(cesta)
            assert (o.kod, o.json) == (423, ZAMKNUTE), (metoda, cesta)
    assert volane == [] and svet.ha.povely == [] and svet.ha.otazky == []
    # výnimky: relácia bez mena a práv, obal sa smie ozvať, návod bez prihlásenia ide len bez cookie
    r = jana.get("/relacia.json").json
    assert set(r) == {"csrf", "zamok"} and r["zamok"] == {"zapnuty": True, "mozno": True, "do": None}
    assert jana.hlas(3) == 0 and Telefon(svet).get("/app/instalacia").kod == 200
    with jana.prud() as dalsia:
        assert dalsia() == ("zamknute", {"druhy": []})
    assert jana.post("/app/zamkni", odchod="1").kod == 200
    o = odomkni(jana)
    do = ms(teraz() + timedelta(minutes=5))
    assert (o.kod, o.json) == (200, {"ok": True, "zamok": {"zapnuty": True, "mozno": True, "do": do}})
    assert jana.dom()["v"] == 1 and "Zariadenia s aplikáciou" in jana.get("/app/instalacia").telo.decode()
    over(jana.get("/relacia.json").json, "Relacia", "Jana")


def test_odomknute_5_minut_od_dotyku_minutu_po_odchode_nove_otvorenie_zamkne(svet, monkeypatch):
    jana, peter = svet.telefon("Jana"), svet.telefon("Peter")
    assert zapni(jana).kod == 200
    posun(monkeypatch, minutes=4, seconds=59)
    assert jana.dom()["v"] == 1
    o = jana.post("/app/dotyk")
    assert o.json["zamok"]["do"] == ms(teraz() + timedelta(minutes=5))
    posun(monkeypatch, minutes=4, seconds=59)
    assert jana.get("/app/dom.json").kod == 200
    posun(monkeypatch, seconds=1)
    assert jana.get("/app/dom.json").json == ZAMKNUTE
    o = jana.post("/app/dotyk")                                             # dotyk zamknuté neodomkne
    assert (o.kod, stav(jana)["do"]) == (423, None)
    # predĺži len dotyk človeka, nie požiadavky na pozadí
    assert odomkni(jana).kod == 200
    posun(monkeypatch, minutes=3)
    assert jana.dom()["v"] == 1 and jana.get("/relacia.json").kod == 200 and jana.hlas(3) == 0
    with jana.prud() as dalsia:
        dalsia("zmena")
    posun(monkeypatch, minutes=2)
    assert jana.get("/app/dom.json").kod == 423
    # odchod z aplikácie: ešte minútu
    assert odomkni(jana).kod == 200
    o = jana.post("/app/zamkni", odchod="1")
    assert o.json["zamok"]["do"] == ms(teraz() + timedelta(minutes=1))
    posun(monkeypatch, seconds=59)
    assert jana.get("/app/dom.json").kod == 200
    posun(monkeypatch, seconds=1)
    assert jana.get("/app/dom.json").kod == 423
    # nové otvorenie: aplikácia zamkne hneď, aj keby odomknutie ešte bežalo
    assert odomkni(jana).kod == 200 and jana.post("/app/zamkni").kod == 200 and jana.get("/app/dom.json").kod == 423
    # hodiny servera sa vrátili pred čas odomknutia
    assert odomkni(jana).kod == 200
    posun(monkeypatch, seconds=-1)
    assert jana.get("/app/dom.json").kod == 423
    assert peter.dom()["v"] == 1 and stav(peter)["zapnuty"] is False   # kto zámok nemá, tomu sa nič nezmenilo


def test_stary_alebo_cudzi_podpis_neodomkne(svet):
    jana = svet.telefon("Jana")
    k = novy_kluc()
    o = zapni(jana, k)
    assert (o.kod, o.json["zamok"]["zapnuty"]) == (200, True)
    assert zapni(jana).json["sprava"] == app.ZAMOK_JE                       # vymeniť kľúč sa dá až po vypnutí
    assert jana.post("/app/zamkni").kod == 200
    v = vyzva(jana)
    p = podpis(jana, k, "odomknutie", v)
    assert jana.post("/app/odomkni", vyzva=v, podpis=p).kod == 200
    assert jana.post("/app/zamkni").kod == 200
    assert jana.post("/app/odomkni", vyzva=v, podpis=p).kod == 403          # výzva platí raz
    for ucel in ("prihlasenie", "nove", "pin", "zamok-zapni", "zamok-vypni"):
        assert odomkni(jana, k, ucel).kod == 403, ucel                      # podpis s iným účelom tu neplatí
    v = vyzva(jana)
    assert jana.post("/app/odomkni", vyzva=v, podpis=jana.podpis("odomknutie", v)).kod == 403   # kľúč zariadenia nestačí
    druhe = druhe_prihlasenie(jana)
    v = vyzva(druhe)
    assert jana.post("/app/odomkni", vyzva=v, podpis=podpis(jana, k, "odomknutie", v)).kod == 403   # výzva iného prihlásenia
    bez = Telefon(svet)
    bez.id = jana.id
    v = vyzva(bez)
    assert jana.post("/app/odomkni", vyzva=v, podpis=podpis(jana, k, "odomknutie", v)).kod == 403   # výzva bez prihlásenia
    with pytest.MonkeyPatch.context() as m:
        m.setattr(app, "VYZVA", -1)
        assert odomkni(jana, k).kod == 403                                  # výzva po minúte
    o = jana.get("/relacia.json")
    assert o.kod == 200 and o.json["zamok"]["do"] is None                   # nepodarené pokusy prihlásenie nekončia
    assert odomkni(jana, k).kod == 200 and druhe.get("/app/dom.json").kod == 423     # odomknuté je len toto prihlásenie
    # vypnúť len čerstvým podpisom kľúčom zámku s vlastným účelom
    for ucel in ("odomknutie", "zamok-zapni"):
        v = vyzva(jana)
        assert jana.post("/app/zamok", akcia="vypni", vyzva=v, podpis=podpis(jana, k, ucel, v)).kod == 403
    v = vyzva(jana)
    assert jana.post("/app/zamok", akcia="vypni", vyzva=v, podpis=jana.podpis("zamok-vypni", v)).kod == 403
    assert stav(jana)["zapnuty"] is True
    o = vypni(jana, k)
    assert (o.kod, o.json["zamok"]) == (200, {"zapnuty": False, "mozno": True, "do": None})
    assert druhe.dom()["v"] == 1                                            # bez zámku je odomknuté každé prihlásenie
    # nový kľúč: starý už neplatí
    novy = novy_kluc()
    assert zapni(jana, novy).kod == 200 and jana.post("/app/zamkni").kod == 200
    assert odomkni(jana, k).kod == 403 and odomkni(jana, novy).kod == 200


def test_kluc_zariadenia_nejde_ako_kluc_zamku_ani_inak_zapisany(svet):
    """Výhrada: kľúč zariadenia s pridaným „=“ je iný reťazec, ale ten istý kľúč. Zámok by sa potom odomykal bez overenia."""
    jana = svet.telefon("Jana")
    for kluc in (jana.verejny, jana.verejny + "=", jana.verejny + "==", "=" + jana.verejny, jana.verejny[:40] + "\n" +
                 jana.verejny[40:]):
        v = vyzva(jana)
        o = jana.post("/app/zamok", akcia="zapni", kluc=kluc, vyzva=v, podpis=jana.podpis("zamok-zapni", v))
        assert (o.kod, o.json["sprava"]) == (403, app.NEPOTVRDENE), kluc
    iny = novy_kluc()
    v = vyzva(jana)                                                         # aj nový kľúč len v jedinom možnom zápise
    o = jana.post("/app/zamok", akcia="zapni", kluc=verejny(iny) + "=", vyzva=v, podpis=podpis(jana, iny, "zamok-zapni", v))
    assert o.kod == 403 and stav(jana)["zapnuty"] is False
    assert svet.mozog.db.riadky("SELECT id FROM aplikacia_zariadenia WHERE zamok IS NOT NULL") == []
    assert app.spki(jana.verejny + "=") is None and app.spki(jana.verejny + "=", presne=False) == app.spki(jana.verejny)


def test_odomknutie_patri_jednemu_klucu_zamku(svet):
    """Výhrada: dve prihlásenia odomknuté kľúčom K1, jedno zámok vypne a zapne s K2. Druhé nesmie ostať odomknuté bez K2."""
    jana = svet.telefon("Jana")
    k1, k2 = novy_kluc(), novy_kluc()
    druhe = druhe_prihlasenie(jana)
    assert zapni(jana, k1).kod == 200 and odomkni(druhe, k1).kod == 200 and druhe.dom()["v"] == 1
    assert vypni(jana, k1).kod == 200 and zapni(jana, k2).kod == 200
    assert druhe.get("/app/dom.json").json == ZAMKNUTE and stav(druhe)["do"] is None
    assert jana.dom()["v"] == 1                                             # kto kľúč nastavil, je práve overený
    assert odomkni(druhe, k1).kod == 403 and odomkni(druhe, k2).kod == 200


def test_vypnutie_ktore_medzitym_predbehla_zmena_kluca_nic_nevypne(svet):
    """Výhrada: vypnutie s K1 dobehne až po tom, čo iné prihlásenie zámok vypne a zapne s K2. Zámok s K2 musí ostať."""
    jana = svet.telefon("Jana")
    k1, k2 = novy_kluc(), novy_kluc()
    assert zapni(jana, k1).kod == 200
    povodne = svet.jadro._cerstve

    def medzitym(r, vyzva_, podpis_, ucel, kluc):
        povodne(r, vyzva_, podpis_, ucel, kluc)
        if ucel == "zamok-vypni":                                           # iné prihlásenie bolo rýchlejšie
            svet.mozog.db.zmen("UPDATE aplikacia_zariadenia SET zamok=%s WHERE id=%s", verejny(k2), jana.id)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(svet.jadro, "_cerstve", medzitym)
        o = vypni(jana, k1)
    assert (o.kod, o.json["sprava"]) == (409, app.ZAMOK_ZMENENY)
    assert svet.mozog.db.jeden("SELECT zamok FROM aplikacia_zariadenia WHERE id=%s", jana.id)["zamok"] == verejny(k2)
    assert stav(jana) == {"zapnuty": True, "mozno": True, "do": None}       # odomknuté bolo len kľúčom K1


def test_subeh_tej_istej_vyzvy_a_dvoch_zapnuti(svet):
    jana = svet.telefon("Jana")
    k = novy_kluc()
    assert zapni(jana, k).kod == 200 and jana.post("/app/zamkni").kod == 200
    v = vyzva(jana)
    p = podpis(jana, k, "odomknutie", v)
    with ThreadPoolExecutor(8) as naraz:
        kody = list(naraz.map(lambda _: jana.post("/app/odomkni", vyzva=v, podpis=p).kod, range(8)))
    assert sorted(kody) == [200] + [403] * 7
    assert vypni(jana, k).kod == 200
    # dve prihlásenia toho istého zariadenia zapínajú zámok naraz, každé s iným kľúčom: platí práve jeden
    druhe = druhe_prihlasenie(jana)
    kluce = {jana: novy_kluc(), druhe: novy_kluc()}
    vyzvy = {t: vyzva(t) for t in kluce}
    with ThreadPoolExecutor(2) as naraz:
        vysledky = dict(zip(kluce, naraz.map(lambda t: t.post(
            "/app/zamok", akcia="zapni", kluc=verejny(kluce[t]), vyzva=vyzvy[t],
            podpis=podpis(t, kluce[t], "zamok-zapni", vyzvy[t])), kluce)))
    assert [o.kod for o in vysledky.values()].count(200) == 1
    vitaz = next(t for t, o in vysledky.items() if o.kod == 200)
    porazeny = next(t for t in kluce if t is not vitaz)
    # druhé sa dozvie, že zámok už je, alebo ho zastaví už zámok, ktorý medzitým zapol prvý
    assert (vysledky[porazeny].kod, vysledky[porazeny].json["sprava"]) in ((409, app.ZAMOK_JE), (423, app.ZAMKNUTA))
    ulozeny = svet.mozog.db.jeden("SELECT zamok FROM aplikacia_zariadenia WHERE id=%s", jana.id)["zamok"]
    assert ulozeny == verejny(kluce[vitaz])
    assert vitaz.dom()["v"] == 1 and porazeny.get("/app/dom.json").kod == 423
    assert odomkni(porazeny, kluce[porazeny]).kod == 403 and odomkni(porazeny, kluce[vitaz]).kod == 200


def test_po_restarte_servera_je_vsetko_zamknute(svet):
    jana, peter = svet.telefon("Jana"), svet.telefon("Peter")
    assert zapni(jana).kod == 200 and jana.dom()["v"] == 1
    j = svet.jadro
    nove = app.Jadro(j.dom, j.sklad, j.odtlacok, j.subory, j.obal, teraz)
    nove.ha = j.ha
    nove.obnov()
    svet.server.jadro = nove                                                # služba sa spustila znova, prihlásenia boli v pamäti
    assert jana.get("/app/dom.json").kod == 401 and peter.get("/app/dom.json").kod == 401
    assert jana.prihlas().kod == 200 and peter.prihlas().kod == 200
    assert jana.get("/app/dom.json").json == ZAMKNUTE and stav(jana) == {"zapnuty": True, "mozno": True, "do": None}
    assert peter.dom()["v"] == 1                                            # bez zámku ako doteraz
    assert odomkni(jana).kod == 200 and jana.dom()["v"] == 1


def test_zamknuty_prud_povie_len_druh_poplachu(svet):
    svet.ha.stav("binary_sensor.vzor_dym", "on")
    svet.ha.stav("sensor.redimo_domov_dohlad", "x", poplachy={
        "binary_sensor.vzor_dym": {"druh": "dym", "od": 1, "kde": "v detskej izbe"}})
    jana = svet.telefon("Jana")
    assert zapni(jana).kod == 200
    assert cakaj(lambda: jana.dom()["stena"]["pozor"])[0]["text"] == "Dym v detskej izbe."
    with jana.prud() as dalsia:
        assert "Dym v detskej izbe." in str(dalsia("zmena")[1])
        assert jana.post("/app/zamkni").kod == 200                          # obrazovka sa zamkne aj bez zmeny v dome
        assert dalsia("zamknute") == ("zamknute", {"druhy": ["Dym"]})
        svet.ha.stav(SVETLO, "on")                                          # zmena v dome sa zamknutému nepošle
        cakaj(lambda: svet.jadro.dom.svieti(SVETLO))
        assert odomkni(jana).kod == 200
        cez_zamok = []
        while (udalost := dalsia())[0] != "popis":
            cez_zamok.append(udalost)
        assert {u[0] for u in cez_zamok} <= {"zamknute", "ozvena"} and "detsk" not in str(cez_zamok)
        assert len(dalsia("zmena")[1]["stavy"]) > 1                         # po odomknutí znova celý stav


def test_prud_nepusti_stav_domu_ked_sa_zamkol_pocas_skladania(svet, monkeypatch):
    """Výhrada: prúd zistí odomknuté, medzitým príde /app/zamkni a on by aj tak poslal celú zmenu so stavom domu."""
    jana = svet.telefon("Jana")
    assert zapni(jana).kod == 200
    svetlo = jana.prvok("Obývačka Strop")[0]
    r, povodny, pasce = relacia(svet, jana), svet.jadro._popis, []

    def zamkne_sa_pocas(r_, kto):                                           # /app/zamkni príde práve, keď sa skladá popis
        vysledok = povodny(r_, kto)
        if r_ is r and pasce:
            pasce.pop()
            svet.jadro.zamkni(r, False)
        return vysledok
    monkeypatch.setattr(svet.jadro, "_popis", zamkne_sa_pocas)
    with jana.prud() as dalsia:
        dalsia("zmena")
        pasce.append(1)
        svet.ha.stav(SVETLO, "on")
        pred_zamkom = []
        while (udalost := dalsia())[0] != "zamknute":
            pred_zamkom.append(udalost)
        assert udalost == ("zamknute", {"druhy": []}) and not pasce
        assert not [u for u in pred_zamkom if u[0] == "zmena" and u[1]["stavy"].get(svetlo, {}).get("zapnuty")]
    assert jana.get("/app/dom.json").json == ZAMKNUTE


def test_zamknutie_pri_poslednom_merani_zastavi_aj_prvu_zmenu(svet, monkeypatch):
    t = svet.telefon("Jana")
    assert zapni(t).kod == 200 and t.dom()["zamok"]
    j, r = svet.jadro, relacia(svet, t)
    meranie = j._meranie

    def zamkni_pri_merani(p, prvky):
        j.zamkni(r, False)
        return meranie(p, prvky)

    monkeypatch.setattr(j, "_meranie", zamkni_pri_merani)
    assert next(j.prud(r)) == ("zamknute", {"druhy": []})


def test_prechod_schemy_v_dome_ktory_uz_bezi(svet):
    """Zariadenia a prihlásenia spred schémy 15 ostanú bez zámku a bez PIN-u a fungujú ďalej. Schéma len pridá prázdne stĺpce."""
    jana, tablet = svet.telefon("Jana"), svet.telefon(None)
    schema = k15.ZAMOK_PIN.read_text(encoding="utf-8")
    assert k15.ZAMOK_PIN_VERZIA == 15 and "(15," in schema and "DROP" not in schema
    nove = {"zamok": None, "pin": None, "pin_chyby": 0, "pin_zamknute": None, "pin_komu": None, "pin_oznam": None}
    c = svet.mozog.db.conn.c
    for stlpec in nove:                                                     # tabuľka, ako ju mal dom pred touto zmenou
        c.execute(f"ALTER TABLE aplikacia_zariadenia DROP COLUMN {stlpec}")
    pred = c.execute("SELECT * FROM aplikacia_zariadenia ORDER BY id").fetchall()
    prechod(c, schema)
    prechod(c, schema)                                                      # dá sa spustiť znova
    po = c.execute("SELECT * FROM aplikacia_zariadenia ORDER BY id").fetchall()
    assert [{k: v for k, v in r.items() if k not in nove} for r in po] == pred
    assert all({k: r[k] for k in nove} == nove for r in po)
    assert jana.dom()["v"] == 1 and tablet.dom()["v"] == 1                  # bez nového prihlásenia
    assert stav(jana) == {"zapnuty": False, "mozno": True, "do": None}
    assert zapni(jana).kod == 200 and jana.post("/app/zamkni").kod == 200 and jana.get("/app/dom.json").kod == 423
    assert tablet.dom()["v"] == 1


ODOMKNI = "/app/odomkni"


def vyzva_obalu(t):
    return t.post(ODOMKNI, akcia="vyzva").json["volby"]["challenge"]


def dokaz_obalu(k, v, pridat=False, adresa="domov.local"):
    """Biometria.java odovzdá stránke aj výzvu, tá ju pri odoslaní vynechá."""
    from cryptography.hazmat.primitives import hashes, serialization as s
    from cryptography.hazmat.primitives.asymmetric import ec

    def b64(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    der = k.public_key().public_bytes(s.Encoding.DER, s.PublicFormat.SubjectPublicKeyInfo)
    text = ("redimo-domov/odomknutie/v1\nhttps://" + adresa + "\n" + v).encode()
    data = {"id": "o." + b64(hashlib.sha256(der).digest()), "podpis": b64(k.sign(text, ec.ECDSA(hashes.SHA256())))}
    if pridat:
        return dict(data, akcia="obal_pridaj", verejny=b64(der), nazov="Telefón", stary="")
    return dict(data, akcia="obal_podpis")


def test_obal_vydania_10_zapnutie_a_odomknutie(svet):
    t, k = svet.telefon("Jana"), novy_kluc()
    t.hlas(10)
    pred = t.volaj("POST", ODOMKNI, {"akcia": "stav"}).json
    assert pred == dict(ok=True, csrf=t.csrf, zamyka=False, zamknute=False, kluc=False, pridat=True, daSaPridat=True)
    data = dokaz_obalu(k, vyzva_obalu(t), True, svet.jadro.meno)
    po = t.post(ODOMKNI, **data)
    assert po.kod == 200 and po.json == dict(pred, zamyka=True, pridat=False, daSaPridat=False, ostava=300)
    assert t.post(ODOMKNI, **data).kod == 403
    assert t.post("/app/zamkni", hned=1).json["zamknute"]
    assert t.get("/app/dom.json").kod == 423
    assert t.post(ODOMKNI, akcia="stav").json == dict(pred, zamyka=True, zamknute=True, pridat=False, daSaPridat=False)
    for adresa in (t.meno, svet.server.server_address[0]):
        data = dokaz_obalu(k, vyzva_obalu(t), adresa=adresa)
        assert t.post(ODOMKNI, **data).json == po.json and t.dom()["zamok"]
        assert t.post("/app/zamkni", hned=1).json["zamknute"]
        assert t.post(ODOMKNI, **data).kod == 403
        assert t.get("/app/dom.json").kod == 423


def test_obal_neprida_cudzi_ani_prihlasovaci_kluc(svet):
    t, k = svet.telefon("Jana"), novy_kluc()
    tablet = svet.telefon(None)
    assert not tablet.post(ODOMKNI, akcia="stav").json["daSaPridat"]
    assert tablet.post(ODOMKNI, **dokaz_obalu(k, vyzva_obalu(tablet), True)).kod == 403
    assert t.post(ODOMKNI, **dokaz_obalu(t.kluc, vyzva_obalu(t), True)).kod == 403
    for zmena in ({"id": t.id}, {"verejny": verejny(novy_kluc())}, {"verejny": verejny(k) + "="}, {"vyzva": "ina"}):
        data = dokaz_obalu(k, vyzva_obalu(t), True)
        assert t.post(ODOMKNI, **(data | zmena)).kod in (401, 403)
        assert t.post(ODOMKNI, **data).kod == 403
    assert not stav(t)["zapnuty"]
    assert t.post(ODOMKNI, **dokaz_obalu(k, vyzva_obalu(t))).json["zrusene"]


def test_obal_ucel_sa_nezmeni_ani_ked_ine_okno_zapne_alebo_vypne_zamok(svet):
    t, k = svet.telefon("Jana"), novy_kluc()
    druhe = druhe_prihlasenie(t)
    v = vyzva_obalu(t)
    assert zapni(druhe, k).kod == 200
    assert t.post(ODOMKNI, **dokaz_obalu(k, v)).kod == 403
    assert t.get("/app/dom.json").kod == 423
    v = vyzva_obalu(t)
    assert vypni(druhe, k).kod == 200
    assert t.post(ODOMKNI, **dokaz_obalu(k, v, True)).kod == 403
    assert not stav(t)["zapnuty"]


def test_obal_vyzva_patri_relacii_a_klucu_a_plati_minutu(svet, monkeypatch):
    t, k, iny = svet.telefon("Jana"), novy_kluc(), novy_kluc()
    druhe = druhe_prihlasenie(t)
    assert zapni(druhe, k).kod == 200
    data = dokaz_obalu(k, vyzva_obalu(t))
    assert druhe.post(ODOMKNI, **data).kod == 403
    assert vypni(druhe, k).kod == 200 and zapni(druhe, iny).kod == 200
    assert t.post(ODOMKNI, **data).json["zrusene"]
    assert t.post(ODOMKNI, **dokaz_obalu(k, vyzva_obalu(t))).json["zrusene"]
    v = vyzva_obalu(t)
    assert t.post(ODOMKNI, **dokaz_obalu(iny, v, adresa="cudzi.example"), adresa="cudzi.example").kod == 403
    assert t.post(ODOMKNI, **dokaz_obalu(iny, v)).kod == 403
    v = vyzva_obalu(t)
    assert t.post(ODOMKNI, vyzva=v, podpis=podpis(t, iny, "odomknutie", v)).kod == 403
    assert t.post(ODOMKNI, **dokaz_obalu(iny, vyzva(t))).kod == 403
    v = vyzva_obalu(t)
    data = dokaz_obalu(iny, v)
    assert t.post(ODOMKNI, **(data | {"podpis": dokaz_obalu(k, v)["podpis"]})).kod == 403
    v = vyzva_obalu(t)
    assert t.post(ODOMKNI, akcia="obal_podpis", id=t.id, podpis=podpis(t, iny, "pin", v)).kod == 403
    monkeypatch.setattr(app, "VYZVA", -1)
    assert t.post(ODOMKNI, **dokaz_obalu(iny, vyzva_obalu(t))).kod == 403
    assert t.get("/app/dom.json").kod == 423


def test_zmluva_obalu_a_dlzka_pinu():
    trasa = ZMLUVA["x-volitelne-trasy"][ODOMKNI]
    assert all(pole in trasa for pole in ("daSaPridat", "verejny", "redimo-domov/odomknutie/v1"))
    assert "4 až 8 číslic" not in str(ZMLUVA)
    assert "6 až 8 číslic" in ZMLUVA["paths"]["/app/pin/moj"]["post"]["description"]


def test_obal_dostane_stav_vyzvu_a_po_hodine_sa_zamkne(svet, monkeypatch):
    t, k = svet.telefon("Jana"), novy_kluc()
    t.hlas(4)
    cesta = ODOMKNI
    stav = t.volaj("POST", cesta, {"akcia": "stav"}).json
    assert stav["csrf"] == t.csrf and not stav["zamyka"] and stav["pridat"]
    assert t.volaj("POST", cesta, {"akcia": "dotyk"}).kod == 403
    v = vyzva_obalu(t)
    o = t.post(cesta, akcia="obal_pridaj", id=t.ident, kluc=verejny(k), podpis=podpis(t, k, "zamok-zapni", v))
    assert o.json["ostava"] == 300 and t.dom()["zamok"]
    assert t.post("/app/zamkni").json["ostava"] == 60
    assert t.post("/app/zamkni", hned=1).json["zamknute"]
    assert t.post(cesta, akcia="stav").json["zamknute"]
    v = vyzva_obalu(t)
    data = {"akcia": "obal_podpis", "id": t.ident, "podpis": podpis(t, k, "odomknutie", v)}
    assert t.post(cesta, **data).json["ostava"] == 300
    assert t.post(cesta, **data).kod == 403
    for _ in range(14):
        posun(monkeypatch, minutes=4)
        assert not t.post(cesta, akcia="dotyk").json["zamknute"]
    posun(monkeypatch, minutes=4)
    assert t.post(cesta, akcia="dotyk").json["zamknute"]
    assert t.get("/app/dom.json").kod == 423


def test_stare_zariadenie_po_prechode_nie_je_overeny_telefon(svet):
    t = svet.telefon("Jana")
    c = svet.mozog.db.conn.c
    schema = k15.TELEFON.read_text(encoding="utf-8")
    assert k15.TELEFON_VERZIA == 16 and "(16," in schema
    for tabulka in ("aplikacia_zariadenia", "aplikacia_pozvanky"):
        c.execute(f"ALTER TABLE {tabulka} DROP COLUMN telefon")
    c.execute("ALTER TABLE aplikacia_zariadenia DROP COLUMN pin_pokusy")
    prechod(c, schema)
    prechod(c, schema)
    z = svet.mozog.db.jeden("SELECT telefon, pin_pokusy FROM aplikacia_zariadenia WHERE id=%s", t.id)
    assert z["telefon"] == 0 and z["pin_pokusy"] is None
    assert t.dom()["relacia"]["meno"] == "Jana" and "pozadie" not in t.dom()


def test_kluc_behu_neodomkne_telefon_ani_polohu_a_zamknuta_aplikacia_dostane_len_vetu(svet, monkeypatch):
    monkeypatch.setattr(app, "PRUD_POZADIA", 1)
    t = svet.telefon("Jana")
    svet.profil(suhlasy={"pozadie_spravy": True, "poloha": True})
    kluc = t.post("/app/pozadie", akcia="zapni", id=t.id).json["kluc"]
    assert t.post("/app/pozadie", akcia="spravy", hodnota=1, id=t.id).json["spravy"] is True
    assert zapni(t).kod == 200
    assert svet.jadro._napis({svet.osoba("jana")}, "Oznam.")
    assert t.post("/app/zamkni").kod == 200
    assert t.get("/app/poloha").kod == 423
    poloha = t.post("/app/pozadie/poloha", kluc=kluc, obdobie="", co="rovnaka")     # zdieľanie Jana nepotvrdila
    assert (poloha.kod, poloha.hlavicky["X-Portal-Chyba"]) == (403, "poloha-vypnuta")
    (druh, sprava, cislo), = t.pozadie_prud(kluc)[1]
    assert (druh, cislo, set(sprava)) == ("sprava", 1, {"nadpis", "text", "znacka"}) and "Oznam." not in json.dumps(sprava)
    assert odomkni(t).kod == 200
    (_, sprava, _), = t.pozadie_prud(kluc)[1]                                    # nepotvrdená správa príde znova, už celá
    assert sprava["text"] == "Oznam." and sprava["cas"]
