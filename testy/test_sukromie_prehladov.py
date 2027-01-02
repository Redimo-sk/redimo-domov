"""Overenie vlastníka, odovzdania údajov a časov z hlasového povelu."""
import importlib
import json
from types import SimpleNamespace as Vec

import pytest

from testy import pomoc_ha as ph, pomoc_moduly as p, test_ha_dennik as den
from testy.test_prehlady import aplikacia
import kardea_app as app
import kardea_app_dom as kd
from kardea_ha_poistky import SUBORY_INTEGRACIE, nastavenie_strazcu


def test_osobny_kalendar_necita_asistent_ani_bez_zapnutia(monkeypatch):
    balik = ph.integracia(monkeypatch).__name__
    zi = importlib.import_module(balik + ".ziadosti")
    clenovia = importlib.import_module(balik + ".clenovia")
    d = aplikacia()[0].dom.profil
    data = json.loads(nastavenie_strazcu(d).split("\n", 1)[1])["redimo_domov"]
    c = clenovia.Clenovia(ph.Hass(), None, None, zi.nacitaj_nastavenie(data))
    assert not c.smie_ziadatel(d.osoby[0].kalendar)


def test_potvrdenie_sa_viaze_na_osobu_a_kalendar():
    j, sql = aplikacia(osobny_kalendar=True)
    stav = []
    http = Vec(server=Vec(jadro=j), _json=lambda kod, data: stav.append(kod))
    kto = kd.Kto("a", "")
    relacia = j.relacia(Vec(csrf=""), kto)
    assert relacia["vazba_kalendara"] == j.vazba("a") and "vazba" not in relacia
    for osoba, podpis in (("b", j.vazba("a")), ("a", "iny"), (None, None)):
        app.Rozhranie.kalendar(http, Vec(osoba=osoba), kto, {"volba": "ano", "vazba": podpis})
    assert stav == [403, 403, 403] and not sql
    for volba in ("ano", "nie"):
        app.Rozhranie.kalendar(http, Vec(osoba="a"), kto, {"volba": volba, "vazba": j.vazba("a")})
    assert stav[-2:] == [200, 200]
    assert sql[0][1:] == ("a", *j.kalendar("a")) and sql[2][1:] == ("a",)


def test_dennik_iba_skutocna_zmena_po_suhlase(monkeypatch):
    d = p.uprav(p.vzor(), suhlasy={"dennik_30_dni": True})
    balik = p.vypln(d, "samokontrola")[0]
    a = next(s["attributes"] for t in balik["template"] for s in t.get("sensor", [])
             if s.get("unique_id") == "redimo_domov_samokontrola")
    async def praca(dom):
        dom.zmen(den.B, "off", dom.spust())
        dom.ha.stavy[den.SENZOR].attributes.update({k: p.vyhodnot(a[k]) for k in ("archiv", "slova", "dovody")})
        beh = dom.spust()
        dom.zmen(den.A, "off", beh)
        dom.zmen(den.A, "off", beh)
        dom.zmen(den.B, "on")
        z, = [v for k, v in dom.ha.vyslane if k == "redimo_domov_dennik_zmena"]
        assert z["beh"] == beh.id and z["preco"] == "lebo dom ostal prázdny"
        j, sql = aplikacia(dennik_30_dni=True)
        j.dom.zapis_zmenu(dict(z, cas=int(p.TERAZ.timestamp())))
        j.uloz_dennik(False)
        assert sql[0][-1] == z["preco"]
    den.skus(monkeypatch, praca)


def test_chybny_filter_necita_databazu():
    j, sql = aplikacia(dennik_30_dni=True)
    for data in ({"den": "chyba"}, {"den": "2000-01-01"}, {"izba": []}):
        with pytest.raises(app.Odmietnute):
            j.dennik(kd.Kto("a", "", ludia=True), data)
    assert not sql


def test_prenos_sluzby_a_ciselny_slot(monkeypatch):
    assert "prehlady.py" in SUBORY_INTEGRACIE
    m = importlib.import_module(ph.integracia(monkeypatch).__name__ + ".prehlady")
    assert m.koniec(4, p.TERAZ) == int(p.TERAZ.timestamp()) + 14400
    assert m.koniec([], p.TERAZ) is None and m.koniec(True, p.TERAZ) is None
