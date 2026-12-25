"""Testy pre jadro/kardea/bin/kardea_pohodlie.py: čo dom ľuďom robí zle. Dom, vety aj časy sú vymyslené, dni sú pevné."""

import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from test_siet_zapis import hexa, kod

from siet import ciele as ci
from siet import zapis

STROM = Path(__file__).resolve().parents[1]
sys.path.append(str(STROM / "jadro/kardea/bin"))
import kardea_domacnost as kd  # noqa: E402
import kardea_pohodlie as kp  # noqa: E402
import kardea_udaje as ku  # noqa: E402

DEN = date(2027, 3, 1)
DNES = DEN + timedelta(days=10)
CAS = datetime(2027, 3, 1, 12).timestamp()
U = kp.Udalost


def zmeraj(*udalosti) -> Counter:
    pocty = Counter()
    m = kp.Meranie(lambda druh, modul, cas: pocty.update([(druh, modul)]))
    for u in udalosti:
        m.prijmi(u)
    return pocty


def povel(cas, co="zapni", vec="lampa"):
    return U(CAS + cas, "povel", "svetla", vec, co, clovek=True)


def zasah(cas, z, na, clovek=False):
    return U(CAS + cas, "zmena", "svetla", "lampa", na, z, clovek=clovek)


# --- osem druhov ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("udalosti, kolko", (
    ([povel(0), povel(60)], 1), ([povel(0), povel(61)], 0), ([povel(0), povel(5, "vypni")], 0),
    ([povel(0), povel(5, vec="iná")], 0), ([povel(0), povel(20), povel(40), povel(70)], 1),
    ([povel(0), povel(20), povel(200), povel(220)], 2)))
def test_povel_sa_do_minuty_opakoval(udalosti, kolko):
    assert zmeraj(*udalosti)["opakovany_povel", "svetla"] == kolko


@pytest.mark.parametrize("udalosti, kolko", (
    ([zasah(0, "off", "on"), zasah(600, "on", "off", True)], 1),
    ([zasah(0, "off", "on"), zasah(601, "on", "off", True)], 0),
    ([zasah(0, "off", "on"), zasah(1, "on", "off", True)], 0),                          # ozvena zariadenia
    ([zasah(0, "off", "on", True), zasah(60, "on", "off", True)], 0),                   # obe urobil človek
    ([zasah(0, 20, 22), zasah(60, 22, 21, True)], 0),                                   # nevrátil, len doladil
    ([zasah(0, "off", "on"), zasah(5, "on", "on", True), zasah(60, "on", "off", True)], 1),
    ([zasah(0, "off", "on"), zasah(60, "on", "off", True), zasah(90, "on", "off", True)], 1)))
def test_clovek_vratil_co_dom_sam_urobil(udalosti, kolko):
    assert zmeraj(*udalosti)["vratene_clovekom", "svetla"] == kolko


def test_ostatne_druhy():
    assert zmeraj(U(CAS, "nerozumie", "hlas"), U(CAS, "neuspech", "hlas"), U(CAS, "odpoved", "hlas", hodnota=8.0),
                  U(CAS, "odpoved", "hlas", hodnota=8.1), U(CAS, "pouzitie", clovek=True)) == {
        ("nerozumie", "hlas"): 1, ("priznany_neuspech", "hlas"): 1, ("dlha_odpoved", "hlas"): 1}
    # Hneď zavreté, zavreté neskoro, zavrel ho dom sám, zavreté to, ktoré sme nevideli.
    assert zmeraj(U(CAS, "upozornenie", vec="1"), U(CAS + 10, "zavrete", vec="1", clovek=True),
                  U(CAS, "upozornenie", vec="2"), U(CAS + 11, "zavrete", vec="2", clovek=True),
                  U(CAS, "upozornenie", vec="3"), U(CAS + 1, "zavrete", vec="3"), U(CAS, "zavrete", vec="4", clovek=True)) == {
        ("otravne_upozornenie", "dom"): 1}
    assert zmeraj(*(U(CAS + i, "upozornenie", vec=str(i)) for i in range(12)))["otravne_upozornenie", "dom"] == 2
    assert zmeraj(*(U(CAS + i, "neozyva", "tv", "a") for i in range(4)), *(U(CAS, "neozyva", "tv", x) for x in "bcd")) == {
        ("neozyva_sa", "tv"): 2}
    with pytest.raises(ValueError):
        zmeraj(U(CAS, "vymyslene"))


def test_pamat_nerastie_bez_hranic():
    m = kp.Meranie(lambda *x: None)
    for i in range(2000):
        for u in (povel(i, vec=str(i)), U(CAS, "zmena", "dom", str(i), 1, 0), U(CAS, "upozornenie", vec=str(i)),
                  U(CAS, "neozyva", vec=str(i))):
            m.prijmi(u)
    assert max(len(x) for x in (m._povely, m._dom, m._upozornenia, m._denne)) == kp.MAX_PAMAT


# --- súbor a človek -------------------------------------------------------------------------------------------------------


@pytest.fixture
def uloz(tmp_path):
    return kp.Ulozisko(tmp_path / "pohodlie.json")


def napln(uloz, dni=5, verzia="2027.1.3", od=DEN, pouzite=True, **pocty):
    """`svetla=4` je štyrikrát za deň zopakovaný povel pri svetlách, každý deň."""
    druhy = {"svetla": "opakovany_povel", "hlas": "nerozumie", "tv": "neozyva_sa"}
    for i in range(dni):
        d = od + timedelta(days=i)
        uloz.pripocitaj({(d, druhy[m], m): k for m, k in pocty.items()}, [d] if pouzite else [], verzia)


def test_zoznam_pre_cloveka_a_jeho_znacky(uloz, capsys):
    def prikaz(*argv):
        kod_ = kp.main(list(argv), uloz, DNES)
        von = capsys.readouterr()
        return kod_, von.out + von.err
    assert "aspoň 3 dni. Zatiaľ mám 0" in prikaz()[1]
    napln(uloz, svetla=4, hlas=1, tv=12)
    uloz.pripocitaj({(DEN, "dlha_odpoved", "hlas"): 50}, [], "2027.1.3")            # jediný zlý deň v zozname nie je
    riadky = prikaz("zoznam")[1].splitlines()
    assert riadky[0] == "Čo vám dom robí zle" and len(riadky) == 5
    assert riadky[1].startswith("1. Televízor: zariadenie sa opakovane neozýva, veľmi často") and "Svetlá: povel" in riadky[2]
    assert prikaz("hneva", "3") == (0, "Označené, že vás to hnevá. Hlas: dom nerozumel, čo sa mu hovorí, raz či dva razy za deň.\n")
    assert prikaz("nevadi", "2")[0] == 0                                            # po označení je na druhom mieste televízor
    assert [z for *_, z in kp.zoznam(uloz.citaj(), DNES)] == ["hneva", None, "nevadi"]
    for zle, navrat in ((("hneva", "4"), 1), (("hneva", "x"), 1), (("hneva",), 2), (("nic",), 2), (("zoznam", "1"), 2)):
        assert prikaz(*zle)[0] == navrat
    assert "zmazané" in prikaz("vypni")[1] and uloz.citaj()["dni"] == {} and "vypnuté" in prikaz()[1]
    napln(uloz, svetla=4)
    assert uloz.citaj()["dni"] == {} and uloz.zelania(["1"], DEN) == 0              # vypnuté naozaj nič neukladá
    assert prikaz("zapni")[0] == 0 and uloz.citaj()["znacky"] == {"nerozumie|hlas": "hneva", "neozyva_sa|tv": "nevadi"}


def test_subor_ma_strop_a_ziadne_podrobnosti(uloz):
    napln(uloz, dni=40, svetla=2)
    assert len(uloz.citaj()["dni"]) == kp.DRZI_DNI and min(uloz.citaj()["dni"]) == str(DEN + timedelta(days=10))
    d = DEN + timedelta(days=39)
    uloz.pripocitaj({(d, "nerozumie", "hlas"): 5000}, [d], "2027.1.3")
    assert uloz.citaj()["dni"][str(d)]["pocty"]["nerozumie|hlas"] == kp.MAX_POCET
    uloz.zelania(["Tajné želanie"], DEN)
    text = uloz.cesta.read_text(encoding="utf-8")
    assert "Tajné" not in text and uloz.cesta.stat().st_mode & 0o777 == 0o600 and len(text) < 20_000


def test_poskodeny_subor_sa_neprepise(uloz, capsys):
    for zle in ("{", '{"v": 2}', "[]", "7"):
        uloz.cesta.write_text(zle, encoding="utf-8")
        assert kp.main(["vypni"], uloz, DNES) == 1 and uloz.cesta.read_text(encoding="utf-8") == zle
        assert "je poškodený" in capsys.readouterr().err


def test_zelanie_ktore_caka_viac_ako_tri_dni(uloz):
    assert uloz.zelania(["a", "b"], DEN) == 0 and uloz.zelania(["a", "b"], DEN + timedelta(days=3)) == 0
    assert uloz.zelania(["a", "c"], DEN + timedelta(days=4)) == 1                   # b je splnené, c je nové


# --- hlásenie do siete --------------------------------------------------------------------------------------------------------


def test_hlasenie_ma_len_pevne_polia_a_prejde_sietou(uloz):
    napln(uloz, svetla=4, hlas=2, tv=11)
    s = kp.sprava(uloz.citaj(), DNES, True)
    assert s == {"verzia": "2027.1.3", "polozky": [
        {"druh": "neozyva_sa", "modul": "tv", "pasmo": 4}, {"druh": "nerozumie", "modul": "hlas", "pasmo": 1},
        {"druh": "opakovany_povel", "modul": "svetla", "pasmo": 2}]}
    zapis.skontroluj_telo("trapenie", zapis.nove_telo(s))
    zapis.skontroluj_udaje(s)
    assert tuple(kp.DRUHY) == zapis.TRAPENIA and {m.replace("_", "-") for m in kd.ZNAME_MODULY} | {"dom"} == set(kp.MODULY)
    assert (kp.modul("rano_vecer"), kp.modul("doplnok_akvarium")) == ("rano-vecer", "dom")      # vlastný doplnok sa neprezradí


@pytest.mark.parametrize("kolko, vyjde", ((1, 1), (2, 1), (3, 2), (5, 2), (6, 3), (10, 3), (11, 4), (kp.MAX_POCET, 4)))
def test_pasma(kolko, vyjde):
    assert kp.pasmo(kolko) == vyjde


def test_bez_suhlasu_a_troch_dni_neodide_nic(uloz, tmp_path, capsys):
    napln(uloz, dni=2, svetla=4)
    assert kp.sprava(uloz.citaj(), DNES, True) is None
    napln(uloz, dni=1, od=DNES, svetla=4)
    assert kp.sprava(uloz.citaj(), DNES, True) is None                              # dnešok ešte neskončil
    napln(uloz, dni=1, od=DEN + timedelta(days=2))
    s = uloz.citaj()
    assert kp.sprava(s, DNES, True)["polozky"] == [] and kp.sprava(s, DNES, False) is None      # aj prázdne hlásenie je hlásenie
    assert kp.sprava({**s, "zapnute": False}, DNES, True) is None and kp.sprava(kp.prazdny(), DNES, True) is None
    subor = tmp_path / "suhlas.json"
    assert not kp.suhlasi(subor)
    for text, ano in (("{", False), ("[]", False), ('{"verzia": 2}', False), ('{"verzia": true}', False), ('{"verzia": 3}', True)):
        subor.write_text(text, encoding="utf-8")
        assert kp.suhlasi(subor) == ano
    from rd.kroky import k14_siet
    assert k14_siet.OBRAZOVKA_VERZIA < kp.SUHLAS_VERZIA                             # dnešná obrazovka o trápeniach nehovorí
    assert kp.main(["sprava"], uloz, DNES) == 0 and "neodišlo nič" in capsys.readouterr().out


def test_dovolenka_v_hlaseni_nie_je_vidno(uloz):
    napln(uloz, dni=4, svetla=4)
    pred = kp.sprava(uloz.citaj(), DNES, True)
    napln(uloz, dni=9, od=DEN + timedelta(days=4), pouzite=False, tv=9)             # nikto doma, televízor vypadáva
    assert kp.sprava(uloz.citaj(), DEN + timedelta(days=20), True) == pred


def test_hlasenie_je_o_jednej_verzii(uloz):
    napln(uloz, dni=5, svetla=4)
    napln(uloz, dni=2, od=DEN + timedelta(days=5), verzia="2027.2.0", hlas=1)
    assert kp.sprava(uloz.citaj(), DNES, True) is None
    napln(uloz, dni=1, od=DEN + timedelta(days=7), verzia="2027.2.0", hlas=1)
    assert kp.sprava(uloz.citaj(), DNES, True) == {
        "verzia": "2027.2.0", "polozky": [{"druh": "nerozumie", "modul": "hlas", "pasmo": 1}]}
    napln(uloz, dni=3, od=DEN + timedelta(days=7), verzia="vývoj", hlas=1)
    assert kp.sprava(uloz.citaj(), DNES, True) is None


def test_co_nevadi_nejde_a_ciele_maju_prednost(uloz):
    pocty = {(DEN + timedelta(days=i), "neozyva_sa", m): 20 - j for i in range(3) for j, m in enumerate(sorted(kp.MODULY)[:12])}
    uloz.pripocitaj(pocty, {d for d, *_ in pocty}, "2027.1.3")
    moduly = sorted(kp.MODULY)[:12]
    uloz.oznac(f"neozyva_sa|{moduly[0]}", "nevadi")
    uloz.oznac(f"neozyva_sa|{moduly[11]}", "hneva")
    ide = [x["modul"] for x in kp.sprava(uloz.citaj(), DNES, True, [("neozyva_sa", moduly[10])])["polozky"]]
    assert ide == sorted([moduly[10], moduly[11], *moduly[1:7]]) and len(ide) == kp.MAX_POLOZIEK == zapis.MAX_TRAPENI


def test_posiela_sa_raz_za_tyzden_kazdy_dom_v_iny_den():
    domy, poslane = [kod(f"d{i}") for i in range(1000)], Counter()
    for u in domy:
        naposledy, kedy = None, []
        for n in range(1, 30):
            if n % 5 and kp.na_rade(u, n, naposledy):               # každý piaty deň bol dom vypnutý
                naposledy = n
                kedy.append(n)
        assert 3 <= len(kedy) <= 4 and all(b - a >= 7 for a, b in zip(kedy, kedy[1:]))
        poslane[kedy[0] % 7] += 1
    assert len(poslane) == 7 and max(poslane.values()) < 400
    assert kp.POSIELA_SA_PO + kp.DNI_NAJVIAC <= ci.PLATI            # medzi dvoma hláseniami vždy jedno platí


def test_od_domov_po_ciel():
    """Tisíc domov si meria, tretina má rovnakú chybu. Z ich hlásení vyjde sieti práve ona."""
    stav, zly = kp.prazdny(), kp.prazdny()
    for i in range(3):
        d = {"pouzite": True, "verzia": "2027.1.3", "pocty": {}}
        stav["dni"][str(DEN + timedelta(days=i))] = d
        zly["dni"][str(DEN + timedelta(days=i))] = {**d, "pocty": {"vratene_clovekom|kurenie": 4}}
    domy = [kod(f"t{i}") for i in range(1000)]
    zapisy = [({"uzol": u, "cislo": 1, "druh": "trapenie", "uzavierka": [500, hexa("u")]},
               kp.sprava(zly if i % 3 == 0 else stav, DNES, True)) for i, u in enumerate(domy)]
    uzly = {u: {"vaha": 100, "od": "2027-01-01", "zlozky": [500, 500, 0, 0]} for u in domy}
    c = ci.navrh(ci.zloz([ci.riadky(zapisy, uzly, "2028-06-01", 500, 17)]))
    assert [(x["druh"], x["modul"], x["podiel"], x["pasmo"]) for x in c["ciele"]] == [("vratene_clovekom", "kurenie", 3340, 2)]


# --- Home Assistant --------------------------------------------------------------------------------------------------------------


def zmena(eid, z, na, kontext="k", rodic=None, **attributes):
    return {"event_type": "state_changed", "data": {
        "entity_id": eid, "old_state": {"state": z, "attributes": attributes},
        "new_state": {"state": na, "attributes": attributes, "context": {"id": kontext, "parent_id": rodic, "user_id": None}}}}


def sluzba(domena, meno, uzivatel="clovek", rodic=None, **udaje):
    return {"event_type": "call_service", "data": {"domain": domena, "service": meno, "service_data": udaje},
            "context": {"id": "s", "user_id": uzivatel, "parent_id": rodic}}


def test_zasah_automatizacie_a_rucny_navrat():
    p, pocty = kp.Prekladac(), Counter()
    m = kp.Meranie(lambda druh, modul, cas: pocty.update([(druh, modul)]))
    for cas, x in ((0, {"event_type": "automation_triggered", "data": {}, "context": {"id": "auto"}}),
                   (1, zmena("light.a", "off", "on", "auto")), (1, zmena("fan.b", "off", "on", "ine", "auto")),
                   (90, zmena("light.a", "on", "off")), (90, zmena("fan.b", "on", "off")), (95, zmena("sensor.c", "1", "2"))):
        for u in p.udalost(x, CAS + cas):
            m.prijmi(u)
    assert pocty == {("vratene_clovekom", "svetla"): 1, ("vratene_clovekom", "dom"): 1}


def test_povely_cloveka_a_krokove_sluzby():
    p = kp.Prekladac()
    a, b = (p.udalost(sluzba("light", "turn_on", entity_id="light.a", brightness=j), CAS)[0] for j in (10, 20))
    assert a.clovek and a.modul == "svetla" and a.hodnota != b.hodnota and a.vec == b.vec
    for x in (sluzba("media_player", "volume_up"), sluzba("light", "toggle"), sluzba("light", "turn_on", brightness_step=5)):
        assert [u.co for u in p.udalost(x, CAS)] == ["pouzitie"]
    for x in (sluzba("light", "turn_on", uzivatel=None), sluzba("light", "turn_on", rodic="auto"), sluzba("weather", "get_forecasts"),
              sluzba("media_player", "get_queue"), {"event_type": "neznama"}, {}):
        assert p.udalost(x, CAS) == []
    (zavrel,) = p.udalost(sluzba("persistent_notification", "dismiss", notification_id="n1"), CAS + 5)
    (prislo,) = p.upozornenia({"type": "added", "notifications": {"n1": {"message": "tajné"}}}, CAS)
    assert zmeraj(prislo, zavrel) == {("otravne_upozornenie", "dom"): 1} and "tajné" not in repr(prislo)
    assert p.upozornenia({"type": "current", "notifications": {"n1": {}}}, CAS) == []


def test_stavy_zariadeni():
    p = kp.Prekladac(CAS)
    assert p.udalost(zmena("light.a", "on", "unavailable"), CAS - 1) == []          # po spustení sa zariadenia len ohlasujú
    assert [u.co for u in p.udalost(zmena("light.a", "on", "unavailable"), CAS)] == ["neozyva"]
    assert p.udalost(zmena("light.a", "unknown", "unavailable"), CAS) == p.udalost(zmena("light.a", "unavailable", "on"), CAS) == []
    p.udalost({"event_type": "homeassistant_stop"}, CAS)
    assert p.udalost(zmena("light.a", "on", "unavailable"), CAS + kp.PO_STARTE - 1) == []
    x = zmena("climate.a", "heat", "heat")
    x["data"]["old_state"]["attributes"], x["data"]["new_state"]["attributes"] = {"temperature": 20}, {"temperature": 22}
    (u,) = p.udalost(x, CAS)
    assert (u.modul, u.bolo, u.hodnota) == ("kurenie", 20, 22)
    assert p.udalost(zmena("media_player.a", "off", "on", device_class="tv"), CAS)[0].modul == "tv"


def test_stav_sa_zmeni_aj_bez_cloveka_a_den_sa_nerata(uloz):
    z = kp.Zberac(uloz, "2027.1.3")
    z.prijmi(kp.Prekladac().udalost(zmena("climate.a", "heat", "off"), CAS))
    z.uloz()
    assert uloz.citaj()["dni"] == {}
    z.prijmi([U(CAS, "nerozumie", "doplnok_x"), povel(1)])
    z.uloz()
    z.uloz()                                # druhé uloženie nič nepridá
    assert uloz.citaj()["dni"] == {str(DEN): {"pouzite": True, "verzia": "2027.1.3", "pocty": {"nerozumie|dom": 1}}}


def beh(*udalosti):
    return [{"type": t, "timestamp": (datetime(2027, 3, 1, 12) + timedelta(seconds=s)).isoformat() + "+00:00", "data": d}
            for t, s, d in udalosti]


@pytest.mark.parametrize("udalosti, vyjde", (
    ([("stt-end", 0, {}), ("intent-start", 0, {"intent_input": "Zhasni"}), ("intent-end", 2, {}), ("tts-end", 9, {})], {"dlha_odpoved"}),
    ([("intent-start", 0, {"intent_input": "Zhasni"}), ("intent-end", 8, {})], set()),
    ([("intent-start", 0, {}), ("intent-end", 1, {"intent_output": {"response": {
        "response_type": "error", "data": {"code": "no_intent_match"}}}})], {"nerozumie"}),
    ([("intent-start", 0, {}), ("intent-end", 1, {"intent_output": {"response": {
        "response_type": "error", "data": {"code": "failed_to_handle"}}}})], {"priznany_neuspech"}),
    ([("error", 1, {"code": "stt-no-text-recognized"})], {"nerozumie"}), ([("error", 1, {"code": "tts-failed"})], {"priznany_neuspech"}),
    ([], set())))
def test_rozhovor_s_asistentkou(udalosti, vyjde):
    assert set(zmeraj(*kp.Prekladac.beh(beh(*udalosti)))) == {(d, "hlas") for d in vyjde}


def test_zopakovana_veta():
    prva, druha = (kp.Prekladac.beh(beh(("intent-start", s, {"intent_input": v})))
                   for s, v in ((0, "Zhasni  v kuchyni"), (30, "zhasni v kuchyni")))
    assert zmeraj(*prva, *druha) == {("opakovany_povel", "hlas"): 1}


class Zasuvka:
    """Home Assistant, ktorý na každý príkaz odpovie, čo má pripravené."""

    def __init__(self, token="t"):
        self.token, self.caka, self.prislo = token, [{"type": "auth_required"}], []
        self.odpovede = {
            "assist_pipeline/pipeline/list": {"pipelines": [{"id": "p"}]},
            "assist_pipeline/pipeline_debug/list": {"pipeline_runs": [{"pipeline_run_id": "b", "timestamp": "2020-01-01T00:00:00+00:00"}]},
            "assist_pipeline/pipeline_debug/get": {"events": beh(("error", 0, {"code": "stt-no-text-recognized"}))},
            "todo/item/list": {"items": [{"uid": "z", "status": "needs_action"}, {"uid": "y", "status": "completed"}]}}

    def send(self, text):
        m = json.loads(text)
        self.prislo.append(m["type"])
        self.caka.append({"type": "auth_ok" if m["access_token"] == self.token else "auth_invalid"} if m["type"] == "auth" else
                         {"id": m["id"], "type": "result", "success": True, "result": self.odpovede.get(m["type"])})

    def recv(self, timeout):
        return json.dumps(self.caka.pop(0))


def test_sluzba_sa_prihlasi_a_kazdy_rozhovor_precita_raz(uloz):
    ws, z = Zasuvka(), kp.Zberac(uloz, "2027.1.3")
    s = kp.Sluzba(ws, z, uloz, "t")
    s.prihlas()
    for _ in range(2):
        s.minuta()
        while ws.caka:
            s.sprava(json.loads(ws.recv(1)))
    assert Counter(ws.prislo) == {
        "auth": 1, "subscribe_events": len(kp.SLEDUJE), "persistent_notification/subscribe": 1, "assist_pipeline/pipeline/list": 2,
        "assist_pipeline/pipeline_debug/list": 2, "assist_pipeline/pipeline_debug/get": 1, "todo/item/list": 1}
    s.sprava({"type": "event", "event": sluzba("light", "turn_on", entity_id="light.a")})
    s.sprava({"type": "event", "event": {"type": "added", "notifications": {"1": {}}}})
    s.sprava({"id": 999, "type": "result", "success": False})
    z.uloz()
    assert {k: n for d in uloz.citaj()["dni"].values() for k, n in d["pocty"].items()} == {"nerozumie|hlas": 1}
    with pytest.raises(kp.ChybaPohodlia):
        kp.Sluzba(Zasuvka("iný"), z, uloz, "t").prihlas()


def test_sluzba_pri_vypnutom_merani_nic_nesleduje(uloz, monkeypatch, capsys):
    uloz.prepni(False)
    monkeypatch.setattr(kp, "Ulozisko", lambda: uloz)
    assert kp.main(["sluzba"]) == 0 and "vypnuté" in capsys.readouterr().out
    uloz.prepni(True)
    monkeypatch.setattr(kp, "ETC", uloz.cesta.parent / "nie-je")
    assert kp.main(["sluzba"]) == 1 and "FileNotFoundError" in capsys.readouterr().err


def test_dom_si_svoje_pocty_vie_vybrat(uloz):
    napln(uloz, svetla=1)
    uloz.zelania(["z"], DEN)
    (cast,) = [x for x in ku.SUBORY if x[0] == str(kp.SUBOR)]
    vypis = cast[1](uloz.citaj())
    assert set(vypis) == {"zapnute", "dni", "znacky"} and len(vypis["dni"]) == 5
    assert f"`{kp.SUBOR}`" in (STROM / "docs" / "UDAJE.md").read_text(encoding="utf-8")
