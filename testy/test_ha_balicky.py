"""Balík s poistkami kúrenia: vyplnenie z profilu, šablóny poistky teploty a ochrana pred zamrznutím vo virtuálnom čase."""
import ast
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from jinja2.sandbox import ImmutableSandboxedEnvironment as Prostredie     # rovnaký druh ako v HA

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_domacnost  # noqa: E402
import kardea_moduly as b  # noqa: E402
import pomoc_moduly as pm  # noqa: E402
import triedenie  # noqa: E402

PROFIL = kardea_domacnost.nacitaj(KOREN / "domacnost-vzor")
TERAZ = datetime(2026, 1, 5, 10, 1, 20, tzinfo=timezone.utc)          # mimo opakovania raz za 5 minút


def automatizacia(hranice=None):
    profil = PROFIL if hranice is None else PROFIL.__class__(**{**PROFIL.__dict__, "teplota": hranice})
    return yaml.safe_load(b.poistky(profil))["automation"][0]


def termostat(meno, stav="heat", pred=2, **atributy):
    """Rozsah a jednotku má v Home Assistante každé kúrenie; predvolene je to izbové."""
    atributy = {"min_temp": 5, "max_temp": 30, "temperature_unit": "°C", **atributy}
    return SimpleNamespace(entity_id="climate." + meno, name=meno.title(), state=stav, attributes=atributy,
                           last_updated=TERAZ - timedelta(seconds=pred), object_id=meno)


def mimo(*termostaty, teraz=TERAZ, hranice=None, kotly=()):
    """Vyhodnotí premennú tak ako Home Assistant: text šablóny prečíta ako hodnotu."""
    a = automatizacia(hranice)
    premenne = a["variables"]
    prostredie = Prostredie()
    prostredie.filters.update(slugify=pm.slugify, regex_search=lambda x, v: bool(re.search(v, x)))
    text = prostredie.from_string(premenne["mimo"]).render(
        states=SimpleNamespace(climate=termostaty), now=lambda: teraz, kotly=list(kotly) or premenne["kotly"],
        ohrev=premenne["ohrev"], najmenej=premenne["najmenej"], najviac=premenne["najviac"])
    return ast.literal_eval(text.strip())


def test_balik_ma_hranice_z_profilu_a_sablony_home_assistanta_ostali():
    a = automatizacia((16, 23))
    assert (a["variables"]["najmenej"], a["variables"]["najviac"]) == (16, 23)
    vysoko, nizko, _ = a["actions"][1]["parallel"]
    assert vysoko["then"][0]["data"] == {"temperature": 23} and nizko["then"][0]["data"] == {"temperature": 16}
    assert vysoko["then"][0]["target"]["entity_id"] == "{{ mimo.vysoko }}"
    assert a["triggers"] == [{"trigger": "time_pattern", "seconds": "/5"}]          # do 10 sekúnd
    text = b.poistky(PROFIL)
    assert "[[" not in text and "[%" not in text and "7 až 26 °C" in text


def test_teplota_mimo_hranic_ide_na_najblizsiu():
    v = mimo(termostat("obyvacka", temperature=30), termostat("spalna", temperature=3.5),
             termostat("kuchyna", temperature=26), termostat("chodba", temperature=7), termostat("bez_ciela", temperature=None))
    assert v == {"nizko": ["climate.spalna"], "vysoko": ["climate.obyvacka"], "rozsah": [], "mena": ["Obyvacka", "Spalna"]}


def test_termostat_s_dvoma_teplotami():
    v = mimo(termostat("dva", "heat_cool", temperature=None, target_temp_low=20, target_temp_high=29),
             termostat("dobry", "heat_cool", temperature=None, target_temp_low=20, target_temp_high=25))
    assert v["rozsah"] == ["climate.dva"] and v["mena"] == ["Dva"]
    data = automatizacia()["actions"][1]["parallel"][2]["repeat"]["sequence"][0]["data"]

    def hodnota(kluc, teplota):
        return ast.literal_eval(Prostredie().from_string(data[kluc]).render(
            najmenej=5, najviac=26, repeat=SimpleNamespace(item="climate.dva"), state_attr=lambda e, k: teplota))
    assert hodnota("target_temp_low", 20) == 20 and hodnota("target_temp_high", 29) == 26
    assert hodnota("target_temp_low", 2) == 5


def test_vypnuty_nedostupny_a_neschopny_termostat_ostane():
    v = mimo(termostat("vypnuty", "off", temperature=30), termostat("mrtvy", "unavailable", temperature=30),
             termostat("kotol", temperature=45, min_temp=30, max_temp=60),
             termostat("klima", temperature=30, min_temp=28, max_temp=32),
             termostat("mraznicka", temperature=-18, min_temp=-24, max_temp=-15))
    assert v["mena"] == []
    assert mimo(termostat("bezny", temperature=28, min_temp=7, max_temp=30))["vysoko"] == ["climate.bezny"]


def test_strazi_len_izbove_kurenie():
    v = mimo(termostat("izba", temperature=29), termostat("kotol", temperature=60, min_temp=10, max_temp=65),
             termostat("chladnicka", temperature=4, min_temp=2, max_temp=8), termostat("sauna", temperature=85, max_temp=90),
             termostat("klima", "heat_cool", temperature=None, target_temp_low=3, target_temp_high=31, min_temp=16, max_temp=32),
             termostat("bojler", "heat_cool", temperature=None, target_temp_low=40, target_temp_high=55, max_temp=65),
             termostat("vypnuty", "off", temperature=30), termostat("mrtvy", "unavailable", temperature=30))
    assert v == {"nizko": [], "vysoko": ["climate.izba"], "rozsah": ["climate.klima"], "mena": ["Izba", "Klima"]}


@pytest.mark.parametrize("strop, jednotka, strazi", [
    (25, "°C", True), (30.5, "°C", True), (35, "°C", True), (24.9, "°C", False), (35.5, "°C", False), (None, "°C", False),
    ("30", "°C", False), (30, "°F", False), (30, None, False)])
def test_sablona_a_profil_maju_rovnaku_hranicu(strop, jednotka, strazi):
    t = termostat("vzor", temperature=2, max_temp=strop, temperature_unit=jednotka)
    assert (mimo(t)["nizko"] == ["climate.vzor"]) is strazi
    assert kardea_domacnost.izbove_kurenie(t.attributes) is strazi


def test_kurenie_bez_udajov_nie_je_izbove():
    t = SimpleNamespace(entity_id="climate.vzor", name="Vzor", state="heat", attributes={"temperature": 40}, last_updated=TERAZ)
    assert mimo(t)["mena"] == [] and kardea_domacnost.izbove_kurenie(t.attributes) is False


def test_neposlusny_termostat_dostava_povel_len_raz_za_pat_minut():
    stary = termostat("stary", pred=60, temperature=30)
    assert mimo(stary)["vysoko"] == []
    assert mimo(stary, teraz=TERAZ.replace(minute=5, second=0))["vysoko"] == ["climate.stary"]
    assert mimo(stary, teraz=TERAZ.replace(minute=5, second=5))["vysoko"] == []


def test_upozornenie_je_jedna_veta():
    akcia = automatizacia()["actions"][0]
    veta = Prostredie().from_string(akcia["data"]["message"]).render(
        mimo={"mena": ["Obývačka", "Spálňa"]}, najmenej=5, najviac=26)
    assert akcia["action"] == "persistent_notification.create"
    assert veta == ("Cieľová teplota (Obývačka, Spálňa) bola mimo hraníc 5 až 26 °C, "
                    "preto ju vraciam na najbližšiu z nich.")


@pytest.mark.parametrize("obsah, co", [
    ("a: [[ neznama ]]", "nedá pripraviť"), ("a: [", "nedá pripraviť"), ("a: [% if %]", "nedá pripraviť"),
    ("", "prázdny"), ("automation:", "prázdny"), (None, "nedá pripraviť")])
def test_chybna_sablona_je_zrozumitelna_chyba(tmp_path, obsah, co):
    if obsah is not None:
        (tmp_path / "redimo_domov_poistky.yaml.tpl").write_text(obsah, encoding="utf-8")
    with pytest.raises(b.ChybaModulu, match=co):
        b.poistky(PROFIL, tmp_path)


@pytest.mark.parametrize("meno, vynechany", [
    ("Kotol", True), ("Termostat kotla", True), ("Bojler", True), ("Sauna", True), ("Ohrev vody", True),
    ("Kotolňa", False), ("Termostat v kotolni", False), ("Obývačka", False)])
def test_poistka_teploty_vynecha_kotol_podla_mena_rovnako_ako_triedenie(meno, vynechany):
    t = termostat("vzor", temperature=33, max_temp=35)
    t.name = meno
    assert (mimo(t)["mena"] == []) is vynechany
    assert bool(triedenie.OHREV.search(triedenie._norm(meno))) is vynechany


def test_poistka_teploty_vynecha_kotol_z_roly():
    t = termostat("spolocny", temperature=33, max_temp=35)
    assert mimo(t)["vysoko"] == ["climate.spolocny"]
    assert mimo(t, kotly=["climate.spolocny"])["mena"] == []
    profil = pm.uprav(PROFIL, roly={**PROFIL.roly, "kurenie.kotol": "climate.spolocny"})
    assert all(a["variables"]["kotly"] == ["climate.spolocny"] for a in yaml.safe_load(b.poistky(profil))["automation"])


# --- ochrana pred zamrznutím --------------------------------------------------------------------

MRAZ_TERAZ = datetime(2026, 1, 14, 18, 0, tzinfo=timezone.utc)
IZBY = {"spalna": "Spálňa", "obyvacka": "Obývačka", "kotolna": "Kotolňa"}


@pytest.fixture(autouse=True)
def ohlasene(monkeypatch):
    """Pomocník nepozná last_reported; kým ho test neurčí, zariadenie sa ohlásilo práve teraz."""
    povodny = pm.Stavy._stav

    def stav(self, entity_id):
        s = povodny(self, entity_id)
        if s:
            s.last_reported = self._dom.stavy[entity_id].get("ohlasene") or self._dom.teraz
        return s
    monkeypatch.setattr(pm.Stavy, "_stav", stav)


def hlavica(stav="off", teplota=5, izba="spalna", *, pred=None, **atributy):
    atributy = {"min_temp": 5, "max_temp": 30, "temperature_unit": "°C", "hvac_modes": ["off", "heat"],
                "temperature": 21, "current_temperature": teplota, **atributy}
    s = {"stav": stav, "atributy": {k: v for k, v in atributy.items() if v != "chyba"}, "oblast": izba}
    return s if pred is None else {**s, "ohlasene": MRAZ_TERAZ - pred}


class Mraz(pm.Dom):
    """Dom len s ochranou pred zamrznutím. Mlčiacemu termostatu povel nikdy neskončí."""

    def __init__(self, stavy, profil=PROFIL, *, nemy=(), napis=True):
        self.nemy = set(nemy)
        stavy = {f"climate.{k}": v for k, v in stavy.items()}
        super().__init__(profil, {**stavy, "sensor.redimo_domov_mraz": "unknown"}, MRAZ_TERAZ, oblasti=IZBY, sluzby={
            "climate.set_hvac_mode": lambda dom, e, d: dom._zmen(e, d["hvac_mode"]),
            "climate.set_temperature": lambda dom, e, d: dom._zmen(e, dom.states(e), dict(d))})
        balik = yaml.safe_load(b.poistky(profil))
        self.baliky.append(balik)
        self.automatizacie = [a for a in balik["automation"] if a["id"] == "redimo_domov_poistka_mrazu"]
        if napis:
            self.skripty["redimo_domov_napis"] = {"mode": "parallel", "sequence": [
                {"action": "test.napis", "data": {"text": "{{ text }}"}}]}
            self.stavy["script.redimo_domov_napis"] = self._stav("off")

    def _akcia(self, k, p):
        if k["action"].startswith("climate.") and self.sablona(k["target"], p)["entity_id"] in self.nemy:
            self.volania.append(((self.teraz - self.zaciatok).total_seconds(), "mlci", {}))
            yield (lambda: False), self.teraz + timedelta(days=30)
        else:
            yield from super()._akcia(k, p)

    def kontrola(self, **posun):
        if posun:
            self.teraz += timedelta(**posun)
        self.cakaj(300)
        return self

    def povely(self):
        return [(s.partition(".")[2], d["entity_id"][0].partition(".")[2], d.get("hvac_mode", d.get("temperature")))
                for s, d in self.sluzby_volane("climate.set_hvac_mode", "climate.set_temperature")]

    def spravy(self):
        return [d["text"] for _, d in self.sluzby_volane("test.napis")]


ZAPNI = [("set_hvac_mode", "a", "heat"), ("set_temperature", "a", 7)]


def test_vypnute_kurenie_v_mraze_zapne_a_povie_to():
    dom = Mraz({"a": hlavica()}).kontrola()
    assert dom.povely() == ZAPNI and not dom.chyby
    assert dom.spravy() == ["Spálňa: nameraných 5 °C. Posielam kúreniu povel kúriť na 7 °C. "
                            "Ochrana sa vypína v profile domácnosti (citlive.teplota.mraz)."]


@pytest.mark.parametrize("zariadenie", [
    hlavica(teplota=12), hlavica(teplota=7), hlavica("heat", 7),
    hlavica(teplota="chyba"), hlavica(teplota=None), hlavica(teplota=-31), hlavica(teplota=61),
    hlavica("unavailable"), hlavica("unknown"), hlavica(max_temp=65), hlavica(temperature_unit="°F")])
def test_co_ochranu_nespusti(zariadenie):
    dom = Mraz({"a": zariadenie}).kontrola()
    assert dom.povely() == [] and dom.spravy() == [] and not dom.chyby


@pytest.mark.parametrize("zariadenie, povely", [
    (hlavica("heat", temperature=5), [("set_temperature", "a", 7)]),                 # kúri, ale cieľ je pod hranicou
    (hlavica("off", temperature=5), ZAPNI),                                          # „off“, hoci drží najnižšiu teplotu
    (hlavica("off", temperature=None), ZAPNI),
    (hlavica("fan_only", hvac_modes=["fan_only", "auto"]), [("set_hvac_mode", "a", "auto"), ("set_temperature", "a", 7)]),
    (hlavica("cool", hvac_modes=["cool", "auto", "heat"], min_temp=16),              # 7 nevie, dostane svoje najnižšie
     [("set_hvac_mode", "a", "heat"), ("set_temperature", "a", 16)]),
    (hlavica(temperature="chyba"), [("set_hvac_mode", "a", "heat")])])               # zariadenie bez cieľovej teploty
def test_ako_zapne_kurenie(zariadenie, povely):
    dom = Mraz({"a": zariadenie}).kontrola()
    assert dom.povely() == povely and len(dom.spravy()) == 1 and not dom.chyby


@pytest.mark.parametrize("atributy, hore", [
    ({"target_temp_high": None, "target_temp_low": None}, 26),
    ({"temperature": None, "target_temp_high": 24, "target_temp_low": 5}, 24),
    ({"stav": "heat_cool", "temperature": 20, "target_temp_high": 24, "target_temp_low": 5}, 24),      # rozhoduje dolná
    ({"stav": "auto", "temperature": 20, "target_temp_high": 24, "target_temp_low": 5}, 24)])
def test_kurenie_s_dvoma_teplotami(atributy, hore):
    dom = Mraz({"a": hlavica(hvac_modes=["off", "heat_cool"], **atributy)}).kontrola()
    assert dom.sluzby_volane("climate.set_temperature") == [
        ("climate.set_temperature", {"target_temp_low": 7, "target_temp_high": hore, "entity_id": ["climate.a"]})]


@pytest.mark.parametrize("najmenej, ciel", [(5, 7), (18, 18)])
def test_ciel_je_vyssia_z_hranice_mrazu_a_profilu(najmenej, ciel):
    dom = Mraz({"a": hlavica()}, pm.uprav(PROFIL, teplota=(najmenej, 26))).kontrola()
    assert dom.povely()[-1] == ("set_temperature", "a", ciel) and f"kúriť na {ciel} °C" in dom.spravy()[0]


def test_klimatizacia_bez_kurenia_len_upozorni():
    dom = Mraz({"a": hlavica("cool", 4.5, hvac_modes=["off", "cool"], min_temp=16)}).kontrola()
    assert dom.povely() == []
    assert dom.spravy()[0].startswith("Spálňa: nameraných 4,5 °C a nemám tu kúrenie, ktoré by sa dalo zapnúť.")


def test_klimatizacia_v_izbe_s_hlavicou_neplasi():
    klima = hlavica("off", 5, hvac_modes=["off", "cool"])
    dom = Mraz({"a": hlavica("heat", 6), "klima": klima}).kontrola()
    assert dom.povely() == [] and "nemám" not in dom.spravy()[0]
    dom = Mraz({"a": hlavica(), "klima": klima}).kontrola()                          # hlavicu zapína, jedna správa
    assert dom.povely() == ZAPNI and len(dom.spravy()) == 1 and "nemám" not in dom.spravy()[0]


def test_bojler_a_kotol_ochrana_necha_tak_ale_kotolna_je_izba():
    profil = pm.uprav(PROFIL, roly={**PROFIL.roly, "kurenie.kotol": "climate.spolocny"})
    dom = Mraz({"bojler": hlavica(), "spolocny": hlavica(temperature=33, max_temp=35),
                "termostat_kotla": hlavica("heat", temperature=33, max_temp=35), "sauna": hlavica(),
                "kotolna": hlavica(izba="kotolna")}, profil).kontrola()
    assert {e for _, e, _ in dom.povely()} == {"kotolna"} and dom.spravy()[0].startswith("Kotolňa: ")


def test_stara_teplota_je_neznama_a_povie_to_raz_za_tyzden():
    dom = Mraz({"a": hlavica(pred=timedelta(days=2))}).kontrola()
    assert dom.povely() == []
    assert dom.spravy()[0].startswith("Spálňa: hlavica „a“ sa vyše dňa neozvala, preto cez ňu ochrana "
                                      "pred zamrznutím nefunguje.")
    assert len(dom.kontrola().kontrola(days=6, hours=23).spravy()) == 1
    assert len(dom.kontrola(hours=1).spravy()) == 2 and dom.povely() == []


@pytest.mark.parametrize("zariadenie, neozyva", [
    (hlavica("unavailable", pred=timedelta(days=2)), True), (hlavica(pred=timedelta(hours=25)), True),
    (hlavica(pred=timedelta(hours=23)), False),
    (hlavica("off", 12, hvac_modes=["off", "cool"], pred=timedelta(days=2)), False)])    # nikdy nechránila
def test_hranica_neznamej_teploty(zariadenie, neozyva):
    dom = Mraz({"a": zariadenie}).kontrola()
    assert any("neozvala" in s for s in dom.spravy()) is neozyva


def test_kurenie_ktore_nevykuri_povie_o_kotle_raz_za_den():
    dom = Mraz({"a": hlavica("heat", 5.5)}).kontrola()
    assert dom.povely() == [] and dom.spravy()[0].startswith(
        "Spálňa: nameraných 5,5 °C, hoci kúrenie je zapnuté. Treba skontrolovať kotol a hlavicu.")
    assert len(dom.kontrola(hours=23).spravy()) == 1 and len(dom.kontrola(hours=1).spravy()) == 2 and not dom.chyby


def test_hlavica_ktora_tyzden_hlasi_to_iste_ma_podozrivy_udaj_ale_chrani_dalej(monkeypatch):
    povodny = pm.Stavy._stav

    def stav(self, entity_id):
        s = povodny(self, entity_id)
        if s:
            s.last_updated = MRAZ_TERAZ - timedelta(days=8)
        return s
    monkeypatch.setattr(pm.Stavy, "_stav", stav)
    dom = Mraz({"a": hlavica("heat", 21), "b": hlavica(izba="obyvacka")}).kontrola()
    assert "Spálňa: hlavica „a“ už týždeň hlási tú istú teplotu" in dom.spravy()[0]
    assert {e for _, e, _ in dom.povely()} == {"b"} and not dom.chyby


def test_mlciaci_termostat_nezdrzi_ostatne():
    dom = Mraz({"a": hlavica(), "b": hlavica(izba="obyvacka")}, nemy={"climate.a"}).kontrola()
    assert [p for p in dom.povely() if p[1] == "b"] == [("set_hvac_mode", "b", "heat"), ("set_temperature", "b", 7)]
    assert len(dom.spravy()) == 1 and "Spálňa" in dom.spravy()[0] and "Obývačka" in dom.spravy()[0]
    assert {t for t, s, _ in dom.volania if s in ("climate.set_temperature", "test.napis", "mlci")} == {300}


def test_povel_sa_opakuje_az_po_pol_hodine_a_sprava_az_na_druhy_den():
    dom = Mraz({"a": hlavica()})
    dom.sluzby.update({"climate.set_hvac_mode": lambda *a: None, "climate.set_temperature": lambda *a: None})
    dom.kontrola()
    assert dom.povely() == ZAPNI
    for _ in range(5):                                       # o 5 až 25 minút nič
        dom.kontrola()
    assert dom.povely() == ZAPNI
    assert dom.kontrola().povely() == ZAPNI * 2 and len(dom.spravy()) == 1
    assert len(dom.kontrola(hours=23).spravy()) == 1
    assert len(dom.kontrola(hours=1).spravy()) == 2


def test_rozsah_s_bezpecnou_dolnou_teplotou_sa_neznizi():
    dom = Mraz({"a": hlavica("heat_cool", hvac_modes=["off", "heat_cool"], temperature=5, target_temp_low=18, target_temp_high=24)}).kontrola()
    assert dom.povely() == [] and "hoci kúrenie je zapnuté" in dom.spravy()[0]


@pytest.mark.parametrize("stav", [None, "unavailable"])
def test_bez_pamate_chrani_dalej_a_nezahlti(stav):
    dom = Mraz({"a": hlavica()})
    for _ in range(12):                                                     # hodina po piatich minútach
        dom.stavy.pop("sensor.redimo_domov_mraz", None)
        if stav:
            dom.stavy["sensor.redimo_domov_mraz"] = dom._stav(stav)
        dom._zmen("climate.a", "off")
        dom.kontrola()
    assert len([p_ for p_ in dom.povely() if p_[0] == "set_hvac_mode"]) == 2 and len(dom.spravy()) <= 1
    assert {d["notification_id"] for _, d in dom.sluzby_volane("persistent_notification.create")} == {"redimo_domov_mraz_pamat"}


def test_bez_skriptu_na_spravy_ostane_upozornenie_v_aplikacii():
    dom = Mraz({"a": hlavica()}, napis=False).kontrola()
    (_, data), = dom.sluzby_volane("persistent_notification.create")
    assert data["title"] == "Ochrana pred zamrznutím" and data["message"].startswith("Spálňa: nameraných 5 °C.")
    assert data["notification_id"] == "redimo_domov_mraz_spalna" and dom.povely() == ZAPNI


def test_ochranu_vypne_len_profil():
    zapnuta = yaml.safe_load(b.poistky(PROFIL))
    assert [a["id"] for a in zapnuta["automation"]] == ["redimo_domov_poistka_teploty", "redimo_domov_poistka_mrazu"]
    assert zapnuta["automation"][1]["initial_state"] is True
    assert zapnuta["automation"][1]["alias"] == "Redimo Domov: ochrana pred zamrznutím"
    vypnuta = yaml.safe_load(b.poistky(pm.uprav(PROFIL, mraz=False)))
    assert [a["id"] for a in vypnuta["automation"]] == ["redimo_domov_poistka_teploty"] and "template" not in vypnuta
