"""Prehľady domu vo virtuálnom čase, bez siete."""
import asyncio
import importlib
import json
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as Vec

import pytest

from testy import pomoc_ha as ph, pomoc_moduly as p
from testy import test_modul_dohlad as doh, test_modul_odchod as od, test_modul_otazky as ot
from rd.kroky.k06_domacnost import zaznamenaj
from rd.suhlasy import otazky
import kardea_app as app
import kardea_app_dom as kd
from siet.skupina import osobny_program


def test_suhlasy_a_zapis_bez_hodnot():
    assert {"bateria_telefonu", "osobny_kalendar", "dennik_30_dni"} <= otazky().keys()
    sql = []
    stroj = Vec(spusti=lambda prikaz, **k: sql.append(k["vstup"]) or Vec(kod=0))
    profil = {"moduly": {"svetla": True}, "suhlasy": {"dennik_30_dni": False}, "iny": "nezverejnit"}
    zaznamenaj(None, stroj, {}, profil, True)
    zaznamenaj(None, stroj, profil, profil)
    assert len(sql) == 1 and "nezverejnit" not in sql[0]
    assert all(x in sql[0] for x in ("prijatie", "svetla", "dennik_30_dni", "nie"))


def test_odchod_prizna_svetla_a_varuje_pri_prietoku_raz():
    voda = "sensor.vzor_prietok"
    h = od.dom(od.stavy(**{"light.vzor_a": od.vec("unavailable", meno="Lampa", oblast="vzor_kuchyna"),
                            voda: od.vec("0", "volume_flow_rate")}))
    h.pokazene.add(od.SVETLO)
    h.povedz("RedimoDomovOdchodOdchadzame")
    assert any("Nezhaslo" in s and "Lampa" in s for s in od.spravy(h))
    h.zmen(voda, "4")
    h.cakaj(185)
    assert sum("V prázdnom dome tečie" in d["message"] for _, s, d in h.volania if s.startswith("notify.")) == 1


def test_noc_len_nefunkcne_dvere():
    h = doh.dom_vecer(doh.o(22, 10), stavy={doh.OKNO: doh.vec("off", "window"),
                                            doh.VCHOD: doh.vec("unavailable", "door", meno="Vchod")})
    doh.zhasni(h)
    h.cakaj(600)
    assert doh.napisane(h) == ["Neviem overiť: Vchod."]


def test_udrzba_spolu_aj_po_vypadku_a_v_nedelu():
    e, f = "binary_sensor.vzor_nadrz", "sensor.vzor_filter"
    h = doh.dom_s_udrzbou({e: "on", f: "7"}, roly={"vzduch.nadrz": (e,), "vzduch.filter": (f,)}, dalsie=("vzduch",))
    h.cakaj(600)
    (sprava,) = doh.napisane(h)
    assert "nádrž" in sprava and "filter" in sprava
    h.zmen(e, "unavailable")
    h.zmen(f, "90")
    h.cakaj(900)
    assert len(doh.napisane(h)) == 1
    h.zmen(e, "on")
    h.teraz += timedelta(days=(6 - h.teraz.weekday()) % 7 or 7)
    h.cakaj(900)
    assert "nádrž" in doh.napisane(h)[-1] and len(doh.napisane(h)) == 2
    h.zmen(e, "off")
    h.cakaj(900)
    assert doh.napisane(h)[-1] == "clear_notification"


def test_telefon_len_po_suhlase():
    d = p.bohata()
    e = d.rola("telefon.bateria")
    assert e not in json.dumps(p.vypln(d, "rano_vecer")[0])
    d = p.uprav(d, suhlasy={"bateria_telefonu": True})
    a = next(a for a in p.vypln(d, "rano_vecer")[0]["automation"] if a["id"].endswith("vecer_bateria"))
    assert p.vyhodnot(a["variables"]["slabe"], {e: "15"}) == [e]
    assert not p.vyhodnot(a["variables"]["slabe"], {e: "unavailable"})


def test_kalendar_nahlas_bez_sukromia_hovorov_a_duplicit():
    data = {ot.RODINA: [ot.udalost(x, "2026-01-14") for x in
                        ("Výlet", "Výlet", "Súkromný tréning", "Zmeškaný hovor", "Odmietnutý hovor")]}
    assert ot.odpoved(ot.dom(ot.ZIVE, udalosti=data), "Kalendar", den="dnes") == "Dnes máte v kalendári: celý deň Výlet."
    hostia = {**ot.ZIVE, "input_boolean.redimo_domov_hostia": "on"}
    assert "návštevou" in ot.odpoved(ot.dom(hostia, udalosti=data), "Kalendar", den="dnes")


def aplikacia(**suhlasy):
    d = p.vzor()
    osoba = p.uprav(d.osoby[0], kalendar=ot.OSOBNY)
    d = p.uprav(d, osoby=(osoba,), suhlasy=suhlasy, roly={"kalendar.rodina": (ot.RODINA, ot.OSOBNY)})
    dom = kd.Dom(d, bytes(32), [])
    zaznamy = []
    db = Vec(transakcia=nullcontext, zmen=lambda *a: zaznamy.append(a), riadky=lambda *a: zaznamy.append(a) or [])
    j = app.Jadro(dom, lambda f: f(db), "", None, Vec(), lambda: p.TERAZ)
    j._ludia = {"a": {"profil": osoba.id}}
    return j, zaznamy


def test_osobny_kalendar_len_vlastnik_a_jednoznacne():
    j, _ = aplikacia()
    assert j.kalendar("a") is None
    j, _ = aplikacia(osobny_kalendar=True, tablet_ludia=True)
    assert j.kalendar("a")[1] == ot.OSOBNY and not j.kalendar(None)
    j._ludia["b"] = j._ludia["a"]
    assert j.kalendar("a") is None
    d = j.dom
    assert d.kalendare == (ot.RODINA,)
    d.spojene = True
    d.udalosti = {e: [{"start": "2026-01-14", "end": "2026-01-15", "summary": meno}]
                  for e, meno in ((ot.OSOBNY, "Tréning"), (ot.RODINA, "Súkromné"))}
    def plan(kto):
        return d.pohlad(kto, p.TERAZ).stena.get("plan", [])
    vlastnik = kd.Kto("a", "", ludia=True)
    assert not plan(vlastnik)
    d.osobne = {"a": ot.OSOBNY}
    assert plan(vlastnik)[0]["osobne"] and not plan(kd.TABLET) and not plan(kd.Kto("b", "", ludia=True))


def test_skupina_necita_bez_oboch_potvrdeni():
    j, _ = aplikacia(osobny_kalendar=True)
    d = j.dom.profil
    o = d.osoby[0]
    db = Vec(riadky=lambda sql: [{"osoba": "a", "profil": o.id, "entita": o.kalendar}])
    skupina = Vec(ja="dom", ostatne=lambda: ["druhy"], db=db, _smie=lambda *a: False)
    assert not osobny_program(skupina, d, {o.id: "a"}, lambda e: pytest.fail(e))
    skupina._smie = lambda *a: True
    vysledok = osobny_program(skupina, d, {o.id: "a"}, lambda e: [{"start": "2026-01-14", "end": "2026-01-15"}])
    assert [kto for _, kto in vysledok] == ["a"]


def test_dennik_potrebuje_suhlas_aj_pravo_a_cisti_po_30_dnoch():
    j, sql = aplikacia()
    kto = kd.Kto("a", "", ludia=True)
    with pytest.raises(app.Odmietnute):
        j.dennik(kto, {})
    j, sql = aplikacia(dennik_30_dni=True)
    for iny in (kd.TABLET, kd.Kto("b", "")):
        with pytest.raises(app.Odmietnute):
            j.dennik(iny, {})
    teraz = int(p.TERAZ.timestamp())
    j.dom.zariadenia["light.vzor"] = {"izba": "izba"}
    j.dom.zapis_zmenu(dict(beh="beh", cas=teraz, druh="light off", entita="light.vzor", automatizacia="Pohyb"))
    j.uloz_dennik(True)
    assert sql[0][1] == teraz - 30 * 86400
    assert sql[-1][1:6] == ("beh", teraz, "light off", "izba", "Pohyb")
    j.dennik(kto, {"den": "2026-01-13", "izba": "izba"})
    assert sql[-1][-2:] == ("izba", "izba") and sql[-1][2] - sql[-1][1] == 86400


def test_pauza_prava_trvanie_a_restart(monkeypatch):
    m = importlib.import_module(ph.integracia(monkeypatch).__name__ + ".prehlady")
    ha = ph.Hass()
    ha.states.async_set = ha.stav
    ha.stav(m.POHYB, "on")
    clen = {"uloha": "dieta"}
    domov = Vec(clenovia=Vec(podla_uctu=lambda u: clen, smie=lambda c, co: True))
    v = Vec(context=ph.Kontext("vzor"), data={"co": "svetla_pohyb", "dokedy": "trvalo"})
    async def skus():
        sluzba = m.Prehlady(ha, domov)
        await sluzba.spusti()
        assert not (await sluzba.pozastav(v))["ok"]
        clen["uloha"] = "dospely"
        assert (await sluzba.pozastav(v))["ok"]
        await m.Prehlady(ha, domov).spusti()
        assert ha.states.get(m.PAUZA).state == "-1"
        v.data["co"] = "dohlad"
        assert not (await sluzba.pozastav(v))["ok"]
    asyncio.run(skus())
    assert m.koniec("zajtra", p.TERAZ) == int((p.TERAZ + timedelta(days=1)).replace(hour=6).timestamp())
    assert m.koniec("obnov", p.TERAZ) == 0
    for n in (1, 4, 24):
        assert m.koniec(str(n), p.TERAZ) == int(p.TERAZ.timestamp()) + 3600*n
    balik, vety = p.vypln(p.bohata(), "svetla")
    assert "RedimoDomovSvetlaPauza" in vety["intents"]
    sablona = next(a["variables"]["povolene"] for a in balik["automation"] if "svetla_pohyb_" in a["id"])
    assert not p.vyhodnot(sablona, {m.POHYB: "on", m.PAUZA: "-1"})
    assert p.vyhodnot(sablona, {m.POHYB: "on", m.PAUZA: "0"})


def test_vypadok_podiel_cas_a_obnova(monkeypatch):
    m = importlib.import_module(ph.integracia(monkeypatch).__name__ + ".prehlady")
    register = [Vec(platform="vzor", entity_id=str(i), hidden_by=None, disabled_by=None) for i in range(11)]
    stavy = {e.entity_id: Vec(state="unavailable" if i < 5 else "on", last_changed=p.TERAZ) for i, e in enumerate(register)}
    t = p.TERAZ.timestamp() + 180
    assert not m.vypadky(register, stavy, t) and not m.vypadky(register[:10], stavy, t-1)
    assert m.vypadky(register[:10], stavy, t) == {"vzor": 5}
    stavy["0"].state = "on"
    assert not m.vypadky(register[:8], stavy, t)
