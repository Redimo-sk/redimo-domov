"""Vypnutie rutiny na dnes, skúška nanečisto a predvolené nastavenia, vo virtuálnom čase a nad vymyslenými stavmi."""
from datetime import datetime, timezone

from testy import pomoc_moduly as p

import kardea_ha_stranka as s  # noqa: E402  (cestu k programom pridá pomoc_moduly)

VYPNUTE = "input_text.redimo_domov_vypnute_dnes"
ZHASINA = "{% from 'redimo_domov.jinja' import vypnute_dnes %}{{ vypnute_dnes('zhasinanie') }}"
NOC_OD, TICHO = "input_datetime.redimo_domov_noc_od", "input_boolean.redimo_domov_ticho"
LAMPA, OKNO = "light.vzor_kuchyna", "binary_sensor.vzor_okno"


def cas(den, hodina, minuta=0):
    return datetime(2026, 1, den, hodina, minuta, tzinfo=timezone.utc)


def vec(stav, trieda=None, meno=None, **atributy):
    return {"stav": stav, "atributy": {**{k: v for k, v in (("device_class", trieda), ("friendly_name", meno)) if v}, **atributy}}


def dom(moduly, stavy=None, teraz=p.TERAZ, profil=None):
    return p.Dom(profil or p.vzor(), stavy or {}, teraz, moduly=moduly)


def test_vypnute_na_dnes_skonci_o_stvrtej_a_prezije_restart():
    d = dom(("hlas", "svetla"))
    veta = d.povedz("RedimoDomovHlasNaDnesVypni", co="zhasinanie")
    assert veta.startswith("Dobre, dnes sama nezhasnem") and veta.endswith("Samo sa to vráti o štvrtej ráno.")
    assert d.states(VYPNUTE) == "zhasinanie@2026-01-15T04:00"
    assert d.povedz("RedimoDomovHlasNaDnesCo") == "Dnes mám vypnuté: zhasínanie svetiel. Samo sa to vráti o štvrtej ráno."
    # Home Assistant pomocníka po reštarte obnoví. Nikto ho nemaže, skončí sám.
    po = dom(("hlas", "svetla"), {VYPNUTE: d.states(VYPNUTE)}, cas(15, 3, 59))
    po.start()
    assert po.states(VYPNUTE) == d.states(VYPNUTE) and po.sablona(ZHASINA, {}) == "true"
    po.teraz = cas(15, 4)
    assert po.sablona(ZHASINA, {}) == "" and po.povedz("RedimoDomovHlasNaDnesCo") == "Dnes nemám nič vypnuté."


def test_co_sa_vypnut_neda_a_rano_vypnute_po_polnoci():
    d = dom(("hlas", "rano_vecer"), teraz=cas(15, 0, 30))
    assert "sa vypnúť nedá" in d.povedz("RedimoDomovHlasNaDnesVypni", co="bezpecnost")
    assert d.povedz("RedimoDomovHlasNaDnesVypni", co="zhasinanie") == "Toto dom sám nerobí, nie je čo vypnúť."
    assert d.states(VYPNUTE) == "unknown"
    d.povedz("RedimoDomovHlasNaDnesVypni", co="rano")
    d.povedz("RedimoDomovHlasNaDnesVypni", co="vecer")
    assert d.states(VYPNUTE) == "rano@2026-01-16T04:00 vecer@2026-01-16T04:00"       # ráno a večer, ktoré ešte len prídu
    assert d.povedz("RedimoDomovHlasNaDnesZrus") == "Dobre, všetko robím zase ako zvyčajne." and d.states(VYPNUTE) == ""


def test_dieta_z_vlastneho_uctu_nevypne_nic_ani_nevrati_predvolene():
    vzor = p.vzor()
    dieta = p.uprav(vzor.osoby[0], id="dietavz", rola="dieta", pritomnost="person.vzor_dietavz")
    ucet = "ucet-" + "dietata"
    d = dom(("hlas", "svetla"), {"person.vzor_dietavz": vec("home", user_id=ucet)}, profil=p.uprav(vzor, osoby=vzor.osoby + (dieta,)))
    d.ucet = ucet
    assert d.povedz("RedimoDomovHlasNaDnesVypni", co="zhasinanie") == "Toto smie vypnúť len dospelý z domácnosti."
    assert d.states(VYPNUTE) == "unknown"
    d._zmen(NOC_OD, "23:30:00")
    assert d.spusti("redimo_domov_predvolene", nastavenia={NOC_OD: "22:00:00"})["ok"] is False
    assert d.states(NOC_OD) == "23:30:00"


def test_vratit_predvolene_meni_len_pomocnikov_domu_a_povie_co_sa_stalo():
    d = dom(("hlas", "svetla"), {LAMPA: "on"})
    d._zmen(NOC_OD, "23:30:00")
    d._zmen(TICHO, "on")
    odpoved = d.spusti("redimo_domov_predvolene", nastavenia={NOC_OD: "22:00:00", TICHO: False, LAMPA: False})
    assert odpoved == {"ok": True, "veta": "Vrátila som predvolené nastavenia."}
    assert (d.states(NOC_OD), d.states(TICHO), d.states(LAMPA)) == ("22:00:00", "off", "on")
    d._zmen(NOC_OD, "23:30:00")
    d.pokazene.add(NOC_OD)
    odpoved = d.spusti("redimo_domov_predvolene", nastavenia={NOC_OD: "22:00:00"})
    assert odpoved["ok"] is False and odpoved["veta"].startswith("Nepodarilo sa mi vrátiť:")


def test_skuska_odchodu_nanecisto_nic_nezmeni_a_vidi_to_iste_co_odchod():
    d = dom(("hlas", "odchod"), {LAMPA: "on", OKNO: vec("on", "window", "Okno v kuchyni")})
    veta = d.povedz("RedimoDomovHlasNanecisto", kedy="odchod")
    assert veta == ("Pri odchode by som zhasla jedno svetlo a napísala, čo ostalo otvorené. Otvorené ostalo: Okno v kuchyni. "
                    "Nič nezamknem a alarm nezapnem. Teraz som nič nezmenila.")
    assert d.volania == [] and d.states(LAMPA) == "on" and d.states("input_boolean.redimo_domov_odchod_prec") == "off"
    d.povedz("RedimoDomovHlasNaDnesVypni", co="okna")
    assert "Okno" not in d.povedz("RedimoDomovHlasNanecisto", kedy="odchod")
    d.povedz("RedimoDomovHlasNaDnesZrus")
    skutocny = d.povedz("RedimoDomovOdchodOdchadzame")
    assert "Otvorené ostalo: Okno v kuchyni." in skutocny and d.states(LAMPA) == "off"


def test_svetla_v_noci_nanecisto_stoja_na_podmienke_automatizacie():
    balik, _ = p.vypln(p.vzor(), "svetla", ("hlas", "svetla"))
    noc = next(a for a in balik["automation"] if a["id"] == "redimo_domov_svetla_noc")
    assert noc["conditions"][0].replace("''", "noc_cas") == balik["script"]["redimo_domov_svetla_nanecisto"]["variables"]["noc_zhasina"]
    d = dom(("hlas", "svetla"))
    assert d.povedz("RedimoDomovHlasNanecisto", kedy="noc") == (
        "V noci: Keď už všetci spia, najskôr o jednej zhasnem zabudnuté svetlá. Teraz som nič nezmenila.")
    d.povedz("RedimoDomovHlasNaDnesVypni", co="zhasinanie")
    assert "nezhasnem, zhasínanie je na dnes vypnuté" in d.povedz("RedimoDomovHlasNanecisto", kedy="noc")
    assert d.povedz("RedimoDomovHlasNanecisto", kedy="rano") == (
        "Podľa dnešného stavu a nastavení by som nerobila nič. Teraz som nič nezmenila.")


def test_dohlad_nanecisto_a_okna_vypnute_na_dnes():
    d = dom(("hlas", "dohlad"), {"binary_sensor.vzor_voda": vec("off", "moisture"), OKNO: vec("off", "window")})
    assert d.povedz("RedimoDomovHlasNaDnesVypni", co="okna").startswith("Dobre, dnes nebudem hlásiť otvorené okná.")
    assert d.povedz("RedimoDomovHlasNanecisto", kedy="noc") == (
        "V noci: Keď sa dom uloží spať, napíšem, čo ostalo otvorené alebo odomknuté, okná vynechám, sú na dnes vypnuté. "
        "Vodu, dym a plyn strážim stále, to sa vypnúť nedá. Teraz som nič nezmenila.")


def test_nastavenia_podla_toho_co_clovek_chce():
    moduly = p.nacitane()
    ukazat = [moduly["hlas"], moduly["svetla"]]
    entity = {e: ({"entity_id": e, "attributes": {"unit_of_measurement": "min"} if e.endswith("_minuty") else {}}, None)
              for m in ukazat for e, _ in m.nastavenia}
    entity[s.PREDVOLENE] = ({"entity_id": s.PREDVOLENE, "attributes": {}}, None)
    oddiely, v_skupine = s.skupiny(ukazat, entity)
    assert [o["cards"][0]["heading"] for o in oddiely] == ["Keď odídem", "Svietenie", "Hlas"]
    svietenie = oddiely[1]["cards"][1:]
    assert [k["type"] for k in svietenie] == ["tile", "markdown"] * 10 + ["button"]
    assert svietenie[3]["content"].endswith("dvakrát tak dlho. Predvolene: 3 min.")
    akcia = svietenie[-1]["tap_action"]
    assert akcia["perform_action"] == s.PREDVOLENE and akcia["confirmation"]["text"].startswith("Vrátiť všetky nastavenia")
    assert akcia["data"]["nastavenia"] == {e: h for e, h in moduly["svetla"].nastavenia if e in dict(s.SKUPINY)["Svietenie"]}
    assert "input_boolean.redimo_domov_odchod_prec" not in v_skupine
    del entity[s.PREDVOLENE]                                         # bez skriptu tlačidlo nič nesľubuje
    assert all(k["type"] != "button" for o in s.skupiny(ukazat, entity)[0] for k in o["cards"])


def test_neznamy_ucet_nevypne_rutinu_a_dospely_ju_vypne_aj_pocas_cakania():
    d = dom(("hlas", "svetla"))
    d.ucet = "ucet_" + "neznamy"
    assert "len dospelý" in d.povedz("RedimoDomovHlasNaDnesVypni", co="zhasinanie")
    d.ucet = "ucet_" + "dospely"
    d.zmen("person.vzor_jana", "home", user_id=d.ucet, device_trackers=["device_tracker.vzor_telefon_jana"])
    assert "Dobre" in d.povedz("RedimoDomovHlasNaDnesVypni", co="zhasinanie")
    noc = next(a for a in d.automatizacie if a["id"] == "redimo_domov_svetla_noc")
    po_cakani = next(i for i, k in enumerate(noc["actions"]) if "wait_template" in k and k["timeout"] == {"minutes": 15})
    assert not d.plati(noc["actions"][po_cakani + 2], {})
