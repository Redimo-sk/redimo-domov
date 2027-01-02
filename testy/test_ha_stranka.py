"""Stránka Domov (kardea_ha_stranka.py): karty z profilu a modulov, veta o dome, úpravy človeka a druhý beh."""
import asyncio
import copy
import dataclasses
import functools
import json
import re
import shutil
from datetime import datetime

import pytest
import yaml
from pomoc_moduly import TERAZ, Dom, bohata, chudobna, nacitane, uprav, vzor

import kardea_domacnost
import kardea_ha_pomoc as pomoc
import kardea_ha_stranka as s
import kardea_ha_subory as subory
from kardea_ha_priprava import ChybaHa
from rd import odovzdanie


class FalosnyHa:
    """Home Assistant v pamäti: len volania, ktoré program smie použiť."""

    def __init__(self, stavy, oblasti=None, temy=None):
        self.stavy, self.oblasti = dict(stavy), dict(oblasti or {})
        self.stranky, self.obsah, self.zmeny, self.data = [], {}, [], {"system": {}, "user": {}}
        self.temy, self.pokazene = temy or {"default_theme": "default", "default_dark_theme": None}, {}

    def __call__(self, adresa, tajomstva):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *chyba):
        return None

    async def zavolaj(self, typ, **p):
        if typ in self.pokazene:
            raise ChybaHa(self.pokazene[typ])
        if typ == "config/auth/list":
            return getattr(self, "ucty", [])
        if typ == "get_states":
            return [{"entity_id": e, "state": "on", "attributes": a} for e, a in self.stavy.items()]
        if typ == "config/entity_registry/list":
            return [{"entity_id": e, "area_id": o} for e, o in self.oblasti.items()]
        if typ == "config/device_registry/list":
            return []
        if typ == "lovelace/dashboards/list":
            return copy.deepcopy(self.stranky)
        if typ == "lovelace/config":
            if p["url_path"] not in self.obsah:
                raise ChybaHa("No config found.")
            return copy.deepcopy(self.obsah[p["url_path"]])
        if typ == "frontend/get_themes":
            return self.temy
        if typ in ("frontend/get_system_data", "frontend/get_user_data"):
            return {"value": self.data[typ.split("_")[1]]}
        self.zmeny.append((typ, p.get("url_path")))
        if typ == "lovelace/dashboards/create":
            assert "-" in p["url_path"]                       # Home Assistant inú adresu odmietne
            self.stranky.append({"url_path": p["url_path"], "title": p["title"], "mode": "storage"})
        elif typ == "lovelace/config/save":
            self.obsah[p["url_path"]] = copy.deepcopy(p["config"])
        elif typ == "frontend/set_system_data":
            self.data["system"] = p["value"]
        else:
            raise AssertionError(typ)


def atributy(**a):
    return a


def domacnost():
    """Vzorová domácnosť: kúpeľňa a spálňa nemajú nič, čo by sa dalo ukázať."""
    stavy = {e: atributy(friendly_name=e) for m in nacitane().values() for e in [*(n for n, _ in m.nastavenia), *m.pre_ai]}
    oblasti = {}

    def pridaj(e, izba, **a):
        stavy[e], oblasti[e] = a, izba
    pridaj("light.vzor_svetla_obyvacka", "vzor_obyvacka")
    pridaj("climate.vzor_obyvacka", "vzor_obyvacka", current_temperature=21)
    pridaj("media_player.vzor_reproduktor_obyvacka", "vzor_obyvacka")
    pridaj("media_player.vzor_jednotka", "vzor_obyvacka")                  # druhý prehrávač jednotky sa neukáže
    pridaj("light.vzor_linka", "vzor_kuchyna")
    pridaj("light.vzor_strop", "vzor_kuchyna")
    pridaj("sensor.vzor_teplota_kuchyna", "vzor_kuchyna", device_class="temperature")
    pridaj("media_player.vzor_reproduktor_kuchyna", "vzor_kuchyna")
    pridaj("light.vzor_skryte", "vzor_kupelna")
    stavy[s.NAKUP], stavy[s.MINUTKY] = atributy(friendly_name="Nákup domácnosti"), atributy(device_class="timestamp")
    return stavy, oblasti


def falosny(**k):
    stavy, oblasti = domacnost()
    stavy.pop("light.vzor_skryte"), oblasti.pop("light.vzor_skryte")
    return FalosnyHa(stavy, oblasti, **k)


async def zapis_ok(ha, co, menit):
    return [{"id": "subory", "ok": True, "co": "", "rada": ""}]


def beh(ha, tmp_path, profil=None, menit=True, doklad="", zapis=zapis_ok):
    return asyncio.run(s.priprav(menit, profil or vzor(), "vymysleny", doklad, spojenie=ha, zapis=zapis,
                                 cesta=tmp_path / "stranka.json"))


def pohlad(ha, cesta, stranka=s.STRANKA):
    return next(v for v in ha.obsah[stranka]["views"] if v["path"] == cesta)


def oddiely(ha, cesta):
    return {o["cards"][0]["heading"]: o["cards"][1:] for o in pohlad(ha, cesta)["sections"]}


def entity(karty):
    return [(k["entity"], k.get("name")) for k in karty]


# --- vzorová a chudobná domácnosť --------------------------------------------------------------

def test_miestnost_ukaze_aj_televizor_z_profilu(tmp_path):
    stavy, oblasti = domacnost()
    stavy["media_player.vzor_tv"], oblasti["media_player.vzor_tv"] = atributy(friendly_name="Televízor"), "vzor_obyvacka"
    ha = FalosnyHa(stavy, oblasti)
    beh(ha, tmp_path, uprav(vzor(), roly={**vzor().roly, "tv.televizory": ("media_player.vzor_tv",)}))
    assert [e for e, _ in entity(oddiely(ha, "domov")["Obývačka"]) if e.startswith("media_player.")] == [
        "media_player.vzor_reproduktor_obyvacka", "media_player.vzor_tv"]


def test_vzorova_domacnost(tmp_path):
    ha = falosny()
    kod, z = beh(ha, tmp_path)
    assert kod == 0, z
    assert ha.stranky == [{"url_path": "redimo-domov", "title": "Domov", "mode": "storage"}]
    assert [v["title"] for v in ha.obsah[s.STRANKA]["views"]] == ["Domov", "Nastavenia", "Pomoc"]
    domov = oddiely(ha, "domov")
    # Izby sú v poradí profilu, bez prázdnych.
    assert list(domov) == ["Ako je doma", "Rozsvecovanie pri pohybe", "Minútky", "Obývačka", "Kuchyňa", "Nákup",
                           "Jedným ťuknutím"]
    assert [k["tap_action"]["data"]["dokedy"] for k in domov["Rozsvecovanie pri pohybe"]] == ["1", "zajtra", "trvalo", "obnov"]
    assert entity(domov["Obývačka"]) == [("light.vzor_svetla_obyvacka", "Svetlo"), ("climate.vzor_obyvacka", "Teplota"),
                                         ("media_player.vzor_reproduktor_obyvacka", "Hrá")]
    assert entity(domov["Kuchyňa"]) == [("light.vzor_linka", None), ("light.vzor_strop", None),
                                        ("sensor.vzor_teplota_kuchyna", "Teplota"),
                                        ("media_player.vzor_reproduktor_kuchyna", "Hrá")]
    assert [(t["name"], t["tap_action"]["perform_action"]) for t in domov["Jedným ťuknutím"]] == [
        ("Dobrú noc", "script.redimo_domov_rano_vecer_noc"), ("Odchádzame", "script.redimo_domov_odchod_odchadzame"),
        ("Prišli sme", "script.redimo_domov_odchod_prisli"), ("Povysávať", "script.redimo_domov_spotrebice_vysavac")]
    assert all(v["theme"] == "redimo_domov" for v in ha.obsah[s.STRANKA]["views"])
    typy = {k["type"] for v in ha.obsah[s.STRANKA]["views"] for o in v["sections"] for k in o["cards"]}
    assert typy <= {"heading", "tile", "button", "markdown", "todo-list"}
    assert ha.data["system"] == {"default_panel": "redimo-domov"}


def test_nakup_a_minutky_len_ked_ich_dom_ma(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)
    domov = oddiely(ha, "domov")
    assert [(k["type"], k["entity"]) for k in domov["Nákup"]] == [("todo-list", s.NAKUP)]
    minutky = next(o for o in pohlad(ha, "domov")["sections"] if o["cards"][0]["heading"] == "Minútky")
    assert minutky["visibility"] == [{"condition": "state", "entity": s.MINUTKY, "state_not": ["unknown", "unavailable"]}]
    text, zrus = minutky["cards"][1:]
    assert zrus["tap_action"] == {"action": "perform-action", "perform_action": "script.redimo_domov_casovac_zrus",
                                  "data": {"vsetky": True}}
    bezia = [{"nazov": "cestoviny", "osoba": "", "kedy": TERAZ.timestamp() + 480},
             {"nazov": "darček", "osoba": "jana", "kedy": TERAZ.timestamp() + 3600}]        # názov z telefónu nie je pre všetkých
    dom = Dom(None, {s.MINUTKY: {"stav": "x", "atributy": {"bezia": bezia}}}, TERAZ)
    dom.env.filters["capitalize"] = str.capitalize
    assert dom.sablona(text["content"], {}) == "- **Cestoviny** skončí o 18:08:00\n- **Minútka** skončí o 19:00:00"
    for modul, nadpis in (("nakup", "Nákup"), ("casovac", "Minútky")):
        ha = falosny()
        beh(ha, tmp_path / modul, uprav(vzor(), moduly={**vzor().moduly, modul: False}))
        assert nadpis not in oddiely(ha, "domov")


def test_nastavenia_v_poradi_modulu_a_pomoc(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)
    nastavenia = oddiely(ha, "nastavenia")
    zapnute = [m for i, m in nacitane().items() if vzor().modul(i)]
    skupiny = [n for n, _ in s.SKUPINY]
    assert list(nastavenia)[:len(skupiny)] == skupiny                # najprv podľa toho, čo človek chce
    assert set(nastavenia) == {m.nazov for m in zapnute} | set(skupiny)
    svetla = nacitane()["svetla"]
    popis, *karty = nastavenia["Svetlá"]
    assert popis["content"] == f"{svetla.popis}\n\nPri pohybe nerozsvecujem, nemám na to určený snímač."
    farba = ["input_number.redimo_domov_svetla_vecer", "input_number.redimo_domov_svetla_den",
             "input_boolean.redimo_domov_svetla_podla_dna"]
    assert [k["entity"] for k in karty] == farba
    svietenie = [k["entity"] for k in nastavenia["Svietenie"] if k["type"] == "tile"]
    assert svietenie == [e for e, _ in svetla.nastavenia if e not in [*farba, "input_boolean.redimo_domov_svetla_prazdny_dom"]]
    assert not any("name" in k for k in nastavenia["Svietenie"] if k["type"] == "tile")    # názov je z Home Assistanta
    pomocnik = oddiely(ha, "pomoc")
    povely = [k["content"] for k in pomocnik["Čo môžete povedať"]]
    assert povely and all(1 <= p.count("\n- ") <= 5 for p in povely)
    text = "\n".join(povely)
    assert "„zobuď ma o pol siedmej“" in text and "odomkni" not in text and "na prízemí" not in text
    assert "zálohuje, odtiaľto zatiaľ neviem" in pomocnik["Zálohy a verzia"][0]["content"]
    assert f"verzia {(s.Path(__file__).parents[1] / 'VERZIA').read_text().strip()}." in pomocnik["Zálohy a verzia"][0]["content"]
    programe = pomocnik["O programe"][0]["content"]             # licencia žiada autora, zdrojový kód a záruku na dosah z každej stránky
    assert all(v in programe for v in ("Powered by Redimo Domov", "https://github.com/", "AGPL-3.0-only", "bez akejkoľvek záruky"))
    assert "This program" not in programe


def test_pri_module_je_napisane_co_bez_zariadenia_nerobi():
    """Dom nesmie sľubovať, čo nemá čím splniť, a keď zariadenie má, nesmie tvrdiť opak."""
    moduly = nacitane()
    plna, prazdna = bohata(), chudobna()
    assert [i for i, m in moduly.items() if s.nema(m, plna)] == []
    assert {i for i, m in moduly.items() if s.nema(m, prazdna)} == {*s.NEMA, "odchod"}
    assert s.nema(moduly["rano_vecer"], prazdna).count("\n\n") == 2
    okno, pohyb = ({"x": ({"attributes": {"device_class": druh}}, None)} for druh in ("window", "motion"))
    assert s.BEZ_DVERI in s.nema(moduly["dohlad"], plna, pohyb)                      # druh sa pozná až v Home Assistante
    assert s.nema(moduly["dohlad"], plna, okno) == s.nema(moduly["dohlad"], plna, {"lock.x": ({}, None)}) == ""
    roly = {r for v in s.NEMA.values() for r, _ in v}
    zname = [meno for m in moduly.values() for _, meno in s.km.roly_modulu(m, plna)]
    assert not [r for r in roly if not any(z.startswith(r) for z in zname)]       # rola so starým menom by sa tvárila, že chýba


def test_povoleny_prirodzeny_hlas_bez_uctu_stranka_prizna(monkeypatch):
    hlasenia, so_suhlasom = nacitane()["hlas"], uprav(bohata(), suhlasy={"prirodzeny_hlas": True})
    for ucet, povie in ((None, True), ({"hlasy": {}}, False)):
        monkeypatch.setattr(s.km, "ucet_hlasu", lambda ucet=ucet: ucet)
        assert (s.BEZ_UCTU_HLASU in s.nema(hlasenia, so_suhlasom)) is povie and s.nema(hlasenia, bohata()) == ""


def test_chudobna_domacnost(tmp_path):
    p = chudobna()
    p = uprav(p, moduly={m: m in ("hlas", "svetla") for m in p.moduly})
    ha = FalosnyHa({"light.vzor_jedine": {}, "input_boolean.redimo_domov_ticho": {}},
                   {"light.vzor_jedine": "vzor_spalna"})
    kod, z = beh(ha, tmp_path, p)
    assert kod == 0, z
    assert list(oddiely(ha, "domov")) == ["Ako je doma", "Spálňa"]                           # bez tlačidiel
    nastavenia = oddiely(ha, "nastavenia")
    assert list(nastavenia) == ["Hlas", "Hlásenia", "Svetlá"]
    assert [k.get("entity") for k in nastavenia["Hlas"]] == ["input_boolean.redimo_domov_ticho", None]    # voľba a veta o nej
    assert len(nastavenia["Hlásenia"]) == len(nastavenia["Svetlá"]) == 1                     # len popis
    vsetko = json.dumps(ha.obsah, ensure_ascii=False)
    assert "Budík" not in vsetko and "media_player" not in vsetko


def test_bez_vety_o_miestnosti_ktoru_dom_nema():
    p = vzor()
    bez = uprav(p, miestnosti=tuple(m for m in p.miestnosti if m.id != "spalna"))
    plan = s.km.rozvrh(bez, nacitane())
    assert not [v for v in s.vety(nacitane()["kurenie"], bez, plan) if "spálni" in v]
    assert [v for v in s.vety(nacitane()["kurenie"], p, s.km.rozvrh(p, nacitane())) if "spálni" in v]


def test_modul_ktory_caka_na_doplnenie(tmp_path):
    p = uprav(vzor(), roly={})                          # budík nemá povinný reproduktor
    moduly, plan = nacitane(), s.km.rozvrh(p, nacitane())
    assert "budik" in plan.caka
    assert "budik" not in [m.id for m in s.zobrazene(moduly, plan, {})]
    bezi = {"input_number.redimo_domov_budik_hlasitost": ({}, None)}
    assert "budik" in [m.id for m in s.zobrazene(moduly, plan, bezi)]
    assert s.vety(moduly["budik"], p, plan) == []


@pytest.mark.parametrize("subor, text", [("balicek.yaml.tpl", "a: [[ chyba ]]"), ("doplnok.json", "{"),
                                         pytest.param("vzorky.json", "[" * 100000, id="vzorky")])
def test_chybna_uprava_modulu_stranku_nezastavi(tmp_path, monkeypatch, subor, text):
    monkeypatch.setattr(s.km.kardea_vetva, "ODDELENE", [])
    p = uprav(vzor(), moduly={m: m in ("hlas", "svetla") for m in vzor().moduly})
    for m in ("hlas", "svetla"):
        shutil.copytree(s.km.MODULY / m, tmp_path / "moduly" / m)
    (s.km.zaloz_upravu("svetla", tmp_path) / subor).write_text(text, encoding="utf-8")
    monkeypatch.setattr(s.km, "nacitaj_moduly", functools.partial(s.km.nacitaj_moduly, tmp_path / "moduly"))
    ha = falosny()
    kod, z = beh(ha, tmp_path, p)
    assert kod == 0 and list(oddiely(ha, "nastavenia"))[-2:] == ["Hlásenia", "Svetlá"], z


def test_text_modulu_z_vetvy_sa_na_stranke_nevyhodnoti(tmp_path, monkeypatch):
    """Karta je šablóna aj Markdown: obrázok s adresou by stav domu poslal von z každého prehliadača."""
    pasca = "pasca ![a](https://vzor.invalid/{{ states('person.vzor') }}{% set x = 1 %}{# x #}) <img src=x> www.vzor.invalid a@example.com"
    monkeypatch.setattr(s.km.kardea_vetva, "ODDELENE", [])
    p = uprav(vzor(), moduly={m: m in ("hlas", "svetla") for m in vzor().moduly})
    for m in ("hlas", "svetla"):
        shutil.copytree(s.km.MODULY / m, tmp_path / "moduly" / m)
    modul = tmp_path / "moduly" / "svetla"
    opis = json.loads((modul / "modul.json").read_text(encoding="utf-8"))
    # Malá vetva s vlastnou vetou, aby sa jej pomoc naozaj zobrazila aj po kontrole strážcom.
    zamer = "RedimoDomovSvetlaSkuska"
    veta = "ukáž skúšobné svietenie"
    vzorky = [{"zamer": zamer, "veta": f"{veta} {pasca}\n\n# Pozor, v dome horí"}]
    (modul / "vety.yaml.tpl").write_text(json.dumps({
        "language": "sk", "intents": {zamer: {"data": [{"sentences": [veta]}]}}}), encoding="utf-8")
    (modul / "balicek.yaml.tpl").write_text(json.dumps({
        "intent_script": {zamer: {"speech": {"text": "Hotovo."}}}}), encoding="utf-8")
    (modul / "modul.json").write_text(json.dumps({**opis, "nazov": f"Svetlá {pasca}", "popis": pasca}), encoding="utf-8")
    (modul / "vzorky.json").write_text(json.dumps(vzorky), encoding="utf-8")
    nacitaj = functools.partial(s.km.nacitaj_moduly, tmp_path / "moduly")
    vydanie = {"programy": s.km.MODULY / "svetla"}                   # modul z vetvy má programy vždy z hlavnej verzie
    monkeypatch.setattr(s.km, "nacitaj_moduly", lambda: {i: dataclasses.replace(m, **(vydanie if i == "svetla" else {}))
                                                         for i, m in nacitaj().items()})
    ha = falosny()
    kod, z = beh(ha, tmp_path, p)
    assert kod == 0, z
    karty = [k["content"] for v in ha.obsah[s.STRANKA]["views"] for o in v["sections"] for k in o["cards"]
             if "pasca" in k.get("content", "")]
    assert len(karty) == 2 and f"{veta} pasca" in karty[1]
    assert not [k for k in karty if set(k) & set("{}[]<>#") or "://" in k or "vzor.invalid" in k or "@" in k]
    assert not any(r.startswith("Pozor") for k in karty for r in k.splitlines())
    assert karty[0].startswith("Z vetvy, ktorú ste si zapli, text nepísalo Redimo: pasca")


def test_skryte_a_servisne_entity_sa_neukazu():
    stavy = [{"entity_id": e} for e in ("light.a", "light.b", "sensor.c", "light.d")]
    register = [{"entity_id": "light.a", "device_id": "x"}, {"entity_id": "light.b", "hidden_by": "user"},
                {"entity_id": "sensor.c", "entity_category": "diagnostic"}, {"entity_id": "light.d", "disabled_by": "user"}]
    assert {e: o for e, (_, o) in s.viditelne(stavy, register, [{"id": "x", "area_id": "izba"}]).items()} == {"light.a": "izba"}


def test_citlivy_vypinac_v_roli_svetla_sa_neprepina():
    p = vzor()
    p = uprav(p, roly={"svetla.obyvacka": ("switch.vzor_bojler",)}, zariadenia={"switch.vzor_bojler": "ohrev"})
    karty = s.miestnost(p.miestnosti[0], p, {"switch.vzor_bojler": ({}, "vzor_obyvacka")})
    assert karty == []


# --- veta o dome -------------------------------------------------------------------------------

def veta(stavy, dohlad=True, roly=None):
    p = vzor()
    p = uprav(p, roly={**p.roly, **(roly or {})})
    return Dom(p, stavy, TERAZ).env.from_string(s.veta_o_dome(p, dohlad)).render().strip()


def snimac(stav, druh, oblast="vzor_kuchyna", **a):
    return {"stav": stav, "oblast": oblast, "atributy": {"device_class": druh, **a}}


VCHOD = {"binary_sensor.vzor_dvere_vchod": "off", "binary_sensor.vzor_dvere_chodba": "off"}


def test_veta_vsetko_v_poriadku_a_bez_snimacov():
    assert veta({**VCHOD, "binary_sensor.voda": snimac("off", "moisture")}) == "V tom, čo strážim, je všetko v poriadku."
    assert "nemám tu žiadny snímač" in veta({}, dohlad=False)


def test_veta_vymenuje_co_treba_riesit():
    roly = {"chladenie.mraznicka": ("sensor.mraz",), "dvere.garaz": ("cover.garaz",)}
    text = veta({**VCHOD, "binary_sensor.voda": snimac("on", "moisture"), "sensor.mraz": "-2",
                 "input_number.redimo_domov_dohlad_mraznicka": "-15", "cover.garaz": "open",
                 "binary_sensor.vzor_dvere_vchod": "on", "binary_sensor.okno": snimac("on", "window", "vzor_spalna"),
                 "sensor.tlacidlo": snimac("5", "battery", friendly_name="Tlačidlo")}, roly=roly)
    assert text.startswith("**Niečo treba riešiť.**")
    assert text.split("\n")[2:] == ["- Voda na zemi: Kuchyňa", "- Mraznička je príliš teplá", "- Otvorená garáž",
                                    "- Otvorené vchodové dvere", "- Otvorené okno: Spálňa", "- Slabá batéria: Tlačidlo"]


def test_veta_netvrdi_poriadok_ked_nevidi():
    text = veta({**VCHOD, "binary_sensor.dym": snimac("unavailable", "smoke", friendly_name="Dym v chodbe")})
    assert text == "Neviem to povedať o všetkom. Nevidím na: Dym v chodbe."
    nebezpecie = veta({**VCHOD, "binary_sensor.dym": snimac("unavailable", "smoke", friendly_name="Dym v chodbe"),
                       "binary_sensor.plyn": snimac("on", "gas")})
    assert "Uniká plyn: Kuchyňa" in nebezpecie and "Nevidím na: Dym v chodbe." in nebezpecie


def test_veta_vynecha_co_domacnost_nechce_a_bez_dohladu_len_nebezpecenstvo():
    stavy = {**VCHOD, "binary_sensor.dazd": snimac("on", "moisture"), "binary_sensor.okno": snimac("on", "window")}
    roly = {"pocasie.dazd": ("binary_sensor.dazd",), "dom.nehlasit": ("binary_sensor.okno",)}
    assert veta(stavy, roly=roly) == "V tom, čo strážim, je všetko v poriadku."
    bez = veta({"binary_sensor.okno": snimac("on", "window"), "binary_sensor.voda": snimac("off", "moisture")}, dohlad=False)
    assert bez == "V tom, čo strážim, je všetko v poriadku."


def test_veta_nerata_bateriu_telefonu():
    telefon = {**snimac("3", "battery", friendly_name="Telefón"), "zariadenie": "mobil"}
    stavy = {**VCHOD, "sensor.mobil": telefon, "device_tracker.mobil": {"stav": "home", "zariadenie": "mobil"}}
    assert veta(stavy) == "V tom, čo strážim, je všetko v poriadku."


# --- úpravy človeka a druhý beh ----------------------------------------------------------------

def test_druhy_beh_nic_nezmeni(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)
    ha.zmeny.clear()
    kod, z = beh(ha, tmp_path)
    assert kod == 0 and ha.zmeny == [] and z[0]["co"] == "Stránka Domov je aktuálna."


def test_kontrola_nic_nepise(tmp_path):
    ha, videne = falosny(), []

    async def zapis(ha_, co, menit):
        videne.append(menit)
        return []
    kod, z = beh(ha, tmp_path, menit=False, zapis=zapis)
    assert kod == 1 and ha.zmeny == [] and videne == [False] and not (tmp_path / "stranka.json").exists()
    assert "chýba" in z[0]["co"]


def test_nova_verzia_nahradi_neupravenu_stranku_a_necha_doklad(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)
    pomoc.vloz(pomoc.cast_pomoc(ha.obsah[s.STRANKA]), "Doklad")                # krok 13 ho vloží do časti Pomoc
    ha.zmeny.clear()
    assert beh(ha, tmp_path)[0] == 0 and ha.zmeny == []                        # doklad nie je úprava človeka
    ha.stavy["light.vzor_nove"], ha.oblasti["light.vzor_nove"] = {}, "vzor_spalna"
    kod, _ = beh(ha, tmp_path)
    assert kod == 0 and ha.zmeny == [("lovelace/config/save", s.STRANKA)]
    assert "Spálňa" in oddiely_bez_dokladu(ha)
    assert pomoc.nasa_karta(pomoc.cast_pomoc(ha.obsah[s.STRANKA]))["content"] == pomoc.ZNACKA + "Doklad"


def oddiely_bez_dokladu(ha):
    return [o["cards"][0].get("heading") for o in pohlad(ha, "domov")["sections"]]


def test_upravenu_stranku_neprepise_a_ponukne_druhu(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)
    ha.obsah[s.STRANKA]["views"][0]["title"] = "Náš dom"
    moja = copy.deepcopy(ha.obsah[s.STRANKA])
    ha.zmeny.clear()
    kod, z = beh(ha, tmp_path)
    assert kod == 0 and ha.zmeny == [] and "upravili" in z[0]["co"]              # nová verzia nie je, niet čo ponúkať
    ha.stavy["light.vzor_nove"], ha.oblasti["light.vzor_nove"] = {}, "vzor_spalna"
    kod, z = beh(ha, tmp_path, menit=False)
    assert kod == 1 and ha.zmeny == [] and "ešte nie je ponúknutá" in z[0]["co"]
    kod, z = beh(ha, tmp_path)
    assert kod == 0 and ha.obsah[s.STRANKA] == moja and "nová verzia" in z[0]["co"]
    assert ha.zmeny == [("lovelace/dashboards/create", s.NOVA), ("lovelace/config/save", s.NOVA)]
    ha.zmeny.clear()
    assert "Nová verzia je na stránke" in beh(ha, tmp_path)[1][0]["co"] and ha.zmeny == []


def test_upravenu_druhu_stranku_neprepise_a_zmazanu_nevrati(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)
    ha.obsah[s.STRANKA]["views"][0]["title"] = "Náš dom"
    ha.stavy["light.vzor_nove"], ha.oblasti["light.vzor_nove"] = {}, "vzor_spalna"
    beh(ha, tmp_path)
    ha.obsah[s.NOVA]["views"][0]["title"] = "Aj toto je moje"
    ha.stavy["light.vzor_dalsie"], ha.oblasti["light.vzor_dalsie"] = {}, "vzor_kupelna"
    ha.zmeny.clear()
    assert "Aj druhú" in beh(ha, tmp_path)[1][0]["co"] and ha.zmeny == []
    ha.stranky = [x for x in ha.stranky if x["url_path"] != s.NOVA]
    del ha.obsah[s.NOVA]
    assert beh(ha, tmp_path)[0] == 0 and ha.zmeny[-1] == ("lovelace/config/save", s.NOVA)   # je tu ešte novšia verzia
    ha.stranky = [x for x in ha.stranky if x["url_path"] != s.NOVA]
    del ha.obsah[s.NOVA]
    ha.zmeny.clear()
    assert "odstránili" in beh(ha, tmp_path)[1][0]["co"] and ha.zmeny == []


def test_zmazanu_hlavnu_stranku_nevrati(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)
    ha.stranky, ha.obsah = [], {}
    ha.zmeny.clear()
    kod, z = beh(ha, tmp_path)
    assert kod == 0 and ha.zmeny == [] and "odstránil" in z[0]["co"]


@pytest.mark.parametrize("rezim", ["storage", "yaml"])
def test_cudziu_stranku_s_rovnakou_adresou_ani_inu_nemeni(tmp_path, rezim):
    ha = falosny()
    cudzie = {"redimo-domov": {"views": [{"title": "Moje"}]}, "moja-chata": {"views": []}}
    ha.stranky = [{"url_path": u, "mode": rezim} for u in cudzie]
    ha.obsah = copy.deepcopy(cudzie)
    kod, _ = beh(ha, tmp_path)
    assert kod == 0 and {u: ha.obsah[u] for u in cudzie} == cudzie
    assert {u for _, u in ha.zmeny} == {s.NOVA} and ha.data["system"] == {}


def test_prerusene_prve_vytvorenie_dokonci(tmp_path):
    ha = falosny()
    ha.pokazene["lovelace/config/save"] = "disk je plný"
    assert beh(ha, tmp_path)[0] == 3
    ha.pokazene.clear()
    ha.zmeny.clear()
    assert beh(ha, tmp_path)[0] == 0
    assert ha.zmeny == [("lovelace/config/save", s.STRANKA), ("frontend/set_system_data", None)]


def test_necitatelnu_stranku_neprepise(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)
    ha.pokazene["lovelace/config"] = "Unauthorized"
    ha.zmeny.clear()
    kod, z = beh(ha, tmp_path)
    assert kod == 3 and ha.zmeny == [] and "Unauthorized" in z[0]["co"]


@pytest.mark.parametrize("kde", ["system", "user"])
def test_vlastnu_uvodnu_stranku_necha(tmp_path, kde):
    ha = falosny()
    ha.data[kde] = {"default_panel": "moja-chata"}
    kod, z = beh(ha, tmp_path)
    assert kod == 0 and "nechávam" in z[0]["co"]
    assert not [x for x in ha.zmeny if x[0] == "frontend/set_system_data"]


def test_starsi_home_assistant_bez_uvodnej_stranky(tmp_path):
    ha = falosny()
    ha.pokazene["frontend/get_system_data"] = "Unknown command."
    kod, z = beh(ha, tmp_path)
    assert kod == 0 and "vo svojom profile" in z[0]["co"]


def test_vlastnu_temu_domacnosti_nemeni(tmp_path):
    ha = falosny(temy={"default_theme": "nasa", "default_dark_theme": None})
    beh(ha, tmp_path)
    assert not any("theme" in v for v in ha.obsah[s.STRANKA]["views"])
    assert not [x for x in ha.zmeny if "theme" in x[0]]


def test_neuspech_temy_sa_povie_a_stranka_aj_tak_vznikne(tmp_path):
    ha = falosny()

    async def zapis(ha_, co, menit):
        assert list(co) == [s.TEMA_SUBOR]
        return [{"id": "subory", "ok": False, "co": "Nezapísané.", "rada": "Zopakujte."}]
    kod, z = beh(ha, tmp_path, zapis=zapis)
    assert kod == 1 and z[0]["co"] == "Nezapísané." and s.STRANKA in ha.obsah


def test_pokazeny_zaznam_neprepise_stranku(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)
    ha.obsah[s.STRANKA]["views"][0]["title"] = "Náš dom"
    (tmp_path / "stranka.json").write_text("{", encoding="utf-8")
    moja = copy.deepcopy(ha.obsah[s.STRANKA])
    assert beh(ha, tmp_path)[0] == 0 and ha.obsah[s.STRANKA] == moja


# --- téma, doklad, príkaz ----------------------------------------------------------------------

def jas(farba):
    zlozky = [int(farba[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in zlozky)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kontrast(a, b):
    x, y = sorted((jas(a), jas(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def test_tema_ma_kontrast_velke_pismo_a_prejde_zapisom():
    text = s.tema()
    t = yaml.safe_load(text)["frontend"]["themes"]["redimo_domov"]
    assert all(int(v[:-2]) >= 16 for k, v in t.items() if "font-size" in k) and t["feature-height"] == "44px"
    assert {t["modes"]["light"]["primary-color"], t["modes"]["light"]["accent-color"]} == {"#0d6ba0", "#12b0c4"}
    for f in t["modes"].values():
        for pismo in ("primary-text-color", "secondary-text-color", "primary-color"):
            for podklad in ("card-background-color", "primary-background-color"):
                assert kontrast(f[pismo], f[podklad]) >= 4.5, (pismo, podklad, f[pismo])
        assert kontrast(f["text-primary-color"], f["primary-color"]) >= 4.5
        assert kontrast(f["text-accent-color"], f["accent-color"]) >= 4.5
    assert subory._vstup({s.TEMA_SUBOR: text})


def test_tema_sa_nacita_bez_restartu():
    volania = []

    class Ha:
        async def zavolaj(self, typ, **p):
            if typ == "get_states":
                return [{"last_updated": "2026-01-01T00:00:00+00:00"}]
            if typ == "get_services":
                return {"frontend": {"reload_themes": {}}}
            volania.append((p["domain"], p["service"]))
    dlh = subory._dlh(subory.Prehlad({}, [], []), {s.TEMA_SUBOR: s.tema().encode()}, {})
    asyncio.run(subory._nacitaj(Ha(), {"dlh": dlh, "pred": "2026-01-02T00:00:00+00:00"}))
    assert volania == [("frontend", "reload_themes")]


@pytest.mark.parametrize("zalohy,odlozena,cakam", [
    ({"ulozisko": "disk", "cas": "02:30", "bezi": True}, "", "Domácnosť sa zálohuje každý deň o 02:30."),
    ({"ulozisko": "disk", "cas": "02:30", "bezi": False}, "", "denná záloha ešte nie je zapnutá"),
    (None, "", "sa domácnosť zatiaľ nezálohuje"), (None, "5. 2. 2027", "ste zálohu odložili, domácnosť sa nezálohuje")])
def test_zalohy_z_dokladu(zalohy, odlozena, cakam):
    fakty = type("Fakty", (), {"zalohy": zalohy, "skuska": None, "odlozena": odlozena})()
    doklad = odovzdanie.markdown(odovzdanie._zalohy(fakty))
    assert cakam in s.o_zalohach(doklad) and "Proxmox" not in s.o_zalohach(doklad)


def test_texty_bez_nazvov_entit(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)

    def texty(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("title", "heading", "name") or k == "content" and "{%" not in v:
                    yield v
                yield from texty(v)
        elif isinstance(x, list):
            for v in x:
                yield from texty(v)
    # Adresa zdrojového kódu v časti O programe názov entity nie je.
    bez_adries = (re.sub(r"https://\S+", "", t) for t in texty(ha.obsah[s.STRANKA]))
    assert not [t for t in bez_adries if re.search(r"[a-z]+\.[a-z_]{3,}|redimo_", t)]


def test_prikaz(tmp_path, monkeypatch, capsys):
    assert s.main([]) == 2
    monkeypatch.setenv("KARDEA_DOMACNOST", str(tmp_path / "nie"))
    assert s.main(["over"]) == 3 and "profil" in capsys.readouterr().out
    profil = vzor()
    monkeypatch.setattr(kardea_domacnost, "nacitaj", lambda: profil)
    monkeypatch.setattr(s, "ETC", tmp_path)
    (tmp_path / "ha_token").write_text("vymysleny\n", encoding="utf-8")
    videne = []

    async def priprav(menit, profil, token, doklad):
        videne.append((menit, token, doklad))
        return 0, []
    monkeypatch.setattr(s, "priprav", priprav)
    assert s.main(["over"]) == 0
    (tmp_path / pomoc.DOKLAD).write_text("## Zálohy\n", encoding="utf-8")
    assert s.main(["nastav"]) == 0
    assert videne == [(False, "vymysleny", ""), (True, "vymysleny", "## Zálohy\n")]


# --- náklady na AI ------------------------------------------------------------------------------

@pytest.mark.parametrize("naklady, obsah", [
    (None, "Umelá inteligencia tento mesiac podľa domu ešte nič nestála."),
    ({"den": "2025-12-31", "mesiac": 9}, "Umelá inteligencia tento mesiac podľa domu ešte nič nestála."),
    ({"den": "2026-01-14", "dnes": 0.125, "mesiac": 3.4, "strop": 10.0, "bez_ceny": 0, "modely": [],
      "druhy": [{"co": "rozhovor", "pocet": 41, "cena": 3.1}, {"co": "prepis reči", "pocet": 90, "cena": 0.3}]},
     "**Umelá inteligencia, odhad v dolároch:** dnes 0,12, tento mesiac 3,40 z 10.\n\n- rozhovor: 3,10 (41×)\n"
     "- prepis reči: 0,30 (90×)\n\nPresnú sumu ukáže účet u poskytovateľa."),
    ({"den": "2026-01-13", "dnes": 0.5, "mesiac": 0.5, "strop": 0, "bez_ceny": 4, "modely": ["vzor-1"], "druhy": []},
     "**Umelá inteligencia, odhad v dolároch:** dnes 0,00, tento mesiac 0,50.\n\n\nCenu modelu vzor-1 dom nepozná, skutočná suma "
     "je vyššia.\n\nPresnú sumu ukáže účet u poskytovateľa.")])
def test_karta_nakladov(naklady, obsah):
    stavy = {"sensor.redimo_domov_samokontrola": {"stav": "x", "atributy": {"naklady": naklady}}} if naklady else {}
    assert Dom(stavy=stavy).sablona(s.NAKLADY.strip(), {}) == obsah


def test_naklady_su_v_nastaveniach_samokontroly(tmp_path):
    ha = falosny()
    beh(ha, tmp_path)
    karty = oddiely(ha, "nastavenia")["Samokontrola"]
    assert [e.partition("samokontrola_")[2] for e, _ in entity(karty[1:-4])] == ["hlas", "ai", "strop_ai"]
    assert [k["content"] for k in karty[-4:]] == [t.strip() for t in (s.KONTROLA, s.DENNIK, s.DOVERA, s.NAKLADY)]


def samokontrola(text, **atributy):
    dom = Dom(stavy={"light.a": {"stav": "off", "atributy": {"friendly_name": "Lampa"}}, "light.b": "off",
                     "sensor.redimo_domov_samokontrola": {"stav": "x", "atributy": atributy}})
    return dom.sablona(text.strip(), {})


def test_karta_komu_dom_v_sieti_veri():
    zaciatok = "**Komu dom v sieti domácností verí najviac:** "
    assert samokontrola(s.DOVERA) == zaciatok + "dom v sieti nie je."
    assert samokontrola(s.DOVERA, siet={"zapnuta": False, "dovera": []}) == zaciatok + "dom v sieti nie je."
    assert samokontrola(s.DOVERA, siet={"zapnuta": True, "dovera": []}).startswith(zaciatok + "zatiaľ nikomu")
    kod, veta = "uzol-" + "b" * 10, "Vaše hodnotenie 428 z 1000: 1 riešenie sa u vás osvedčilo."
    assert samokontrola(s.DOVERA, siet={"zapnuta": True, "dovera": [{"uzol": kod, "veta": veta}]}) == f"{zaciatok}\n- {kod}. {veta}"


def test_karta_dennika_a_nocnej_kontroly():
    assert samokontrola(s.DENNIK) == "**Čo dom dnes urobil sám:** nevie sa, denník domu sa nespustil."
    assert samokontrola(s.DENNIK, dom={"od": 1, "riadky": []}) == "**Čo dom dnes urobil sám:** zatiaľ nič."
    riadok = {"den": "2026-01-14", "meno": "Svetlá: noc", "cas": int(TERAZ.timestamp()) - 3600, "behov": 1, "kde": ["light.a"]}
    druhy = {**riadok, "cas": riadok["cas"] + 60, "behov": 3, "kde": ["light.a", "light.b"]}
    hodina = [datetime.fromtimestamp(r["cas"], TERAZ.tzinfo).strftime("%H:%M") for r in (druhy, riadok)]
    assert samokontrola(s.DENNIK, dom={"od": 1, "riadky": [riadok, druhy, {**riadok, "den": "2026-01-13"}]}) == (
        f"**Čo dom dnes urobil sám:** \n- {hodina[0]} Svetlá: noc (3×): Lampa, b\n- {hodina[1]} Svetlá: noc: Lampa")
    assert samokontrola(s.KONTROLA) == "**Nočná kontrola domu:** ešte nebežala."
    cas = int(TERAZ.replace(hour=3, minute=40).timestamp())
    assert samokontrola(s.KONTROLA, kontrola={"cas": cas, "nalezy": []}).endswith(". 01. o 03:40:** nič nenašla.")
    nalezy = [{"co": "Disk je plný.", "rada": "Uvoľnite miesto."}, {"co": "Zálohu ste odložili.", "rada": ""}]
    assert samokontrola(s.KONTROLA, kontrola={"cas": cas, "nalezy": nalezy}).endswith(
        "\n- Disk je plný. Uvoľnite miesto.\n- Zálohu ste odložili.")


def test_prestavka_uctu_na_stranke():
    n = {"den": "2026-01-14", "dnes": 0, "mesiac": 0, "strop": 1, "bez_ceny": 0, "druhy": [], "vynechane": ["Google"]}
    stav = {"sensor.redimo_domov_samokontrola": {"stav": "x", "atributy": {"naklady": n}}}
    assert "Dočasne vynechané účty AI: Google" in Dom(stavy=stav).sablona(s.NAKLADY, {})

def test_suhlasy_len_pre_spravcov(tmp_path):
    from rd.kroky import k09_moduly
    assert "kardea_suhlasy.py" in k09_moduly.PROGRAMY
    ha = falosny()
    ha.ucty = [{"id": "spravca", "group_ids": ["system-admin"]}, {"id": "host", "group_ids": []}]
    assert beh(ha, tmp_path, uprav(vzor(), suhlasy={"obraz_kamery": True}))[0] == 0
    sekcia, = [o for o in pohlad(ha, "nastavenia")["sections"] if o["cards"][0]["heading"] == "Súhlasy"]
    assert sekcia["visibility"] == [{"condition": "user", "users": ["spravca"]}]
    assert len(sekcia["cards"]) == 9
    text = str(sekcia)
    assert "Snímky kamier – zapnuté" in text and "Niekto pri dverách – vypnuté" in text
    ha.pokazene["config/auth/list"] = "Bez spojenia"
    assert beh(ha, tmp_path)[0] == 0 and "Súhlasy" not in oddiely(ha, "nastavenia")
