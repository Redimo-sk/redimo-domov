"""Inštalácia počúvania, údaje pre jednotku a vysvetlenie súkromia v hotovom balíku."""
import asyncio

from testy import pomoc_moduly as p
from testy.test_ha_poistky import FalosnyHa, profil, zapis
from testy.test_moduly_hlas_svetla import HISTORIA, NAHRAVKY, hlasny

import kardea_ha_poistky as poistky


def test_prenos_okna_s_kodom_jednotky():
    ha = FalosnyHa()
    asyncio.run(poistky.strazca(ha, True, profil(), zapis))
    (_, kod), (_, balik) = ha.zapisy
    assert kod[poistky.KAM + "/okno.py"] == (poistky.INTEGRACIA / "okno.py").read_text("utf-8")
    assert "assist_satellite.vzor_obyvacka" in balik[poistky.BALIK]


def test_co_povie_o_sukromi_a_co_vypne():
    dom = hlasny(p.uprav(p.vzor(), suhlasy={"pocuvanie_po_odpovedi": True}))
    dom.zmen("input_boolean.redimo_domov_mlcat", "on")
    izby = ["input_boolean.redimo_domov_okno_" + m.id for m in p.vzor().miestnosti if m.satelit]
    for e in izby:
        dom.zmen(e, "on")
    veta = dom.povedz("RedimoDomovHlasSukromie")
    assert "ešte chvíľu počúvať" in veta and "prepis reči iných ľudí" in veta and veta.endswith(HISTORIA)
    assert "stránke Domov" in dom.povedz("RedimoDomovHlasPocuvanie", rezim="vždy")
    assert all(dom.states(e) == "on" for e in izby)
    assert "už nepočúvam" in dom.povedz("RedimoDomovHlasPocuvanie", rezim="nikdy")
    assert all(dom.states(e) == "off" for e in izby)


def test_samostatne_mlcanie_nepovoli_mikrofon():
    dom = hlasny(p.uprav(p.vzor(), suhlasy={"mlcanie": True}))
    dom.zmen("input_boolean.redimo_domov_mlcat", "on")
    veta = dom.povedz("RedimoDomovHlasSukromie")
    assert veta.startswith(NAHRAVKY) and "prepis reči iných ľudí" in veta
    assert not any(e.startswith("input_boolean.redimo_domov_okno_") for e in dom.stavy)


def test_aj_televizor_z_profilu_musi_byt_znamy():
    tv = "media_player.vzor_televizor"
    d = p.vzor()
    d = p.uprav(d, roly={**d.roly, "tv.televizory": (tv,)}, suhlasy={"pocuvanie_po_odpovedi": True})
    a = p.vypln(d, "hlas")[0]["template"][0]["sensor"][0]["attributes"]
    dom = hlasny(d)
    assert dom.sablona(a["pocuvanie_po_odpovedi"], {}) is True
    assert set(dom.sablona(a["prehravace"], {})) >= {tv, *(m.reproduktor for m in d.miestnosti if m.reproduktor)}
