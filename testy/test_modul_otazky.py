"""Modul otazky: čo dom vie povedať sám, čo prizná, že nevie, a že na jednu vetu odpovedá len jeden modul."""
import functools
import json
import re
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p

km, vetva = p.km, p.km.kardea_vetva
PASMO = ZoneInfo("Europe/Bratislava")
STREDA = datetime(2026, 1, 14, 15, 10, tzinfo=PASMO)
SOBOTA = datetime(2026, 1, 17, 9, 0, tzinfo=PASMO)
BEZ_AI = replace(p.HLAS, rozhovor=False)
SAM = ("hlas", "otazky")
POCASIE, RODINA, OSOBNY = "weather.vzor_domov", "calendar.vzor_rodina", "calendar.vzor_osobny"
JANA, PETER = "device_tracker.vzor_telefon_jana", "device_tracker.vzor_telefon_peter"


def profil(tykanie=False, **roly):
    d = p.vzor()
    d = p.uprav(d, roly={"pocasie.domov": POCASIE, "kalendar.rodina": (RODINA,), **roly})
    return p.uprav(d, asistentka=p.uprav(d.asistentka, oslovovanie="tykanie")) if tykanie else d


def snimac(stav, druh, izba=None, meno=None, pred=0, **k):
    """Snímač, ktorý sa ozval pred toľkými hodinami."""
    return {"stav": str(stav), "oblast": izba and f"vzor_{izba}", "zmenene": STREDA - timedelta(hours=pred),
            "atributy": {"device_class": druh, **({"friendly_name": meno} if meno else {})}, **k}


def dom(stavy=None, d=None, teraz=STREDA, moduly=SAM, hlas=BEZ_AI, predpoved=(), udalosti=None):
    h = p.Dom(d or profil(), stavy or {}, teraz, moduly=moduly, hlas=hlas)
    h.env.globals["as_local"] = lambda x: x.astimezone(PASMO)
    h.odpovede["weather.get_forecasts"] = lambda dom, e, data: {"forecast": list(predpoved)}
    h.odpovede["calendar.get_events"] = lambda dom, e, data: {"events": [
        u for u in (udalosti or {}).get(e, []) if u["start"][:10] <= data["end_date_time"][:10]]}
    return h


def odpoved(h, zamer, **sloty):
    """Odpoveď sa číta nahlas: najviac dve vety, bez číslic a bez otázky, po ktorej by jednotka počúvala ďalej."""
    text = h.povedz("RedimoDomovOtazky" + zamer, **sloty)
    assert not re.search(r"[0-9?%°{}\[]|None|  ", text), text
    assert len(re.findall(r"[.!](?= |$)", text)) <= 2 and text[:1].isupper() and not h.chyby, text
    return text


# --- teplota a vlhkosť ----------------------------------------------------------------------------

@pytest.mark.parametrize("stupne, veta", [
    (1, "V spálni je jeden stupeň."), (2, "V spálni sú dva stupne."), (5, "V spálni je päť stupňov."),
    (21.4, "V spálni je dvadsaťjeden a pol stupňa."), (-3, "V spálni sú mínus tri stupne.")])
def test_teplota_v_izbe_ma_spravny_tvar(stupne, veta):
    assert odpoved(dom({"sensor.vzor_t": snimac(stupne, "temperature", "spalna")}), "Teplota", kde="spalna") == veta


def test_z_viacerych_teplomerov_plati_prostredny_a_cudzie_sa_nerataju():
    h = dom({"sensor.vzor_a": snimac(20, "temperature", "kuchyna"), "sensor.vzor_b": snimac(21, "temperature", "kuchyna"),
             "sensor.vzor_okno": snimac(29, "temperature", "kuchyna"),
             "sensor.vzor_mraz": snimac(-18, "temperature", "kuchyna"),
             "sensor.vzor_bojler_teplota": snimac(55, "temperature", "kuchyna"),
             "sensor.vzor_x": snimac(70, "temperature", "kuchyna", "Procesor počítača"),
             "sensor.vzor_z": snimac(45, "temperature", "kuchyna", zariadenie="z1"),
             "switch.vzor_z": {"stav": "on", "zariadenie": "z1"},
             "sensor.vzor_skryty": snimac(90, "temperature", "kuchyna", skryte=True)},
            profil(**{"chladenie.mraznicka": ("sensor.vzor_mraz",)}))
    assert odpoved(h, "Teplota", kde="kuchyna") == "V kuchyni je dvadsaťjeden stupňov."
    assert odpoved(h, "Teplota", kde="mraznicka") == "V mrazničke je mínus osemnásť stupňov."
    assert odpoved(h, "Teplota", kde="chladnicka") == "Neviem, v chladničke nemám teplomer."
    assert odpoved(h, "Teplota", kde="spalna") == "Neviem, v spálni nemám čím merať teplotu."


def test_mlciaci_teplomer_povie_odkedy_a_nic_netvrdi():
    h = dom({"sensor.vzor_t": snimac(20, "temperature", "spalna", pred=5),
             "sensor.vzor_k": snimac("unavailable", "temperature", "kuchyna", pred=72)})
    assert odpoved(h, "Teplota", kde="spalna") == (
        "Neviem, teplomer v spálni sa neozýva od desiatej desať dopoludnia. Naposledy ukazoval dvadsať stupňov.")
    assert odpoved(h, "Teplota", kde="kuchyna") == "Neviem, teplomer v kuchyni sa neozýva už tri dni."
    assert odpoved(h, "Teplota") == "Neviem, v izbách nemám čím merať teplotu, alebo sa to neozýva."


def test_bez_izby_plati_izba_kde_clovek_hovori_inak_cely_dom():
    h = dom({"sensor.vzor_s": snimac(18, "temperature", "spalna"), "sensor.vzor_o": snimac(23, "temperature", "obyvacka")})
    assert odpoved(h, "Teplota", preferred_area_id="vzor_spalna") == "V spálni je osemnásť stupňov."
    assert odpoved(h, "Teplota", preferred_area_id="vzor_kuchyna") == odpoved(h, "Teplota", kde="dom") == (
        "Najteplejšie je v obývačke, dvadsaťtri stupňov. Najchladnejšie je v spálni, osemnásť stupňov.")
    assert odpoved(h, "Teplota", kde="spalna", pocit="zima") == "Áno, v spálni je osemnásť stupňov."
    assert odpoved(h, "Teplota", kde="obyvacka", pocit="zima") == "Skôr nie, v obývačke je dvadsaťtri stupňov."


def test_termostat_a_vonkajsia_teplota():
    stavy = {"climate.vzor_h": {"stav": "heat", "oblast": "vzor_detska", "atributy": {"current_temperature": 22}},
             POCASIE: {"stav": "cloudy", "atributy": {"temperature": 4, "humidity": 80}}}
    assert odpoved(dom(stavy), "Teplota", kde="detska") == "V detskej izbe je dvadsaťdva stupňov."
    assert odpoved(dom(stavy), "Teplota", kde="vonku") == "Vonku sú štyri stupne podľa predpovede."
    von = profil(**{"pocasie.teplota": ("sensor.vzor_von",)})
    assert odpoved(dom({**stavy, "sensor.vzor_von": snimac(6, "temperature")}, von), "Teplota", kde="vonku") == "Vonku je šesť stupňov."
    assert odpoved(dom({**stavy, "sensor.vzor_von": snimac(6, "temperature", pred=30)}, von), "Teplota", kde="vonku").endswith("predpovede.")
    assert odpoved(dom({POCASIE: snimac("unavailable", None, pred=30)}), "Teplota", kde="vonku") == (
        "Neviem, predpoveď sa neozýva od včera.")


def test_vlhkost():
    h = dom({"sensor.vzor_v": snimac(61, "humidity", "kupelna"), POCASIE: {"stav": "cloudy", "atributy": {"humidity": 82}}})
    assert odpoved(h, "Vlhkost", kde="kupelna") == "V kúpeľni je vlhkosť šesťdesiatjeden percent."
    assert odpoved(h, "Vlhkost", kde="vonku") == "Vonku je vlhkosť osemdesiatdva percent podľa predpovede."
    assert odpoved(h, "Vlhkost", kde="spalna") == "Neviem, v spálni nemám čím merať vlhkosť."


def test_kurenie_bez_termostatu_v_izbe_sa_opyta_teplomera():
    stavy = {"sensor.vzor_t": snimac(19, "temperature", "kuchyna"), "input_datetime.redimo_domov_noc_od": "22:00:00"}
    h = dom(stavy, moduly=("hlas", "kurenie", "otazky"))
    assert h.povedz("RedimoDomovKurenieStupne", izba="kuchyna") == "V kuchyni je devätnásť stupňov."
    assert h.povedz("RedimoDomovKurenieStupne", izba="spalna") == "Neviem, v spálni nemám čím merať teplotu."


# --- okná, dvere, brány a zámky -------------------------------------------------------------------

OKNA = {"binary_sensor.vzor_okno_s": snimac("off", "window", "spalna"), "binary_sensor.vzor_okno_k": snimac("off", "window", "kuchyna"),
        "binary_sensor.vzor_vchod": snimac("off", "door"), "binary_sensor.vzor_pracka": snimac("on", "door", "kupelna", "Práčka dvierka"),
        "binary_sensor.vzor_skrina": snimac("on", "door", "spalna")}
DVERE = {"dvere.vchod": ("binary_sensor.vzor_vchod",), "dom.nehlasit": ("binary_sensor.vzor_skrina",)}


def okna(d=None, **zmeny):
    nazvy = {"spalna": "vzor_okno_s", "kuchyna": "vzor_okno_k", "vchod": "vzor_vchod"}
    return dom({**OKNA, **{f"binary_sensor.{nazvy[k]}": {**OKNA[f"binary_sensor.{nazvy[k]}"], "stav": v} for k, v in zmeny.items()},
                **(d or {})}, profil(**DVERE, **{"dvere.garaz": ("cover.vzor_garaz",)}))


def test_zatvorene_okna_a_dvere():
    h = okna()
    assert odpoved(h, "Otvorene", co="okno", kde="spalna") == "Okno v spálni je zatvorené."
    assert odpoved(h, "Otvorene", co="okno") == "Všetky okná, na ktorých mám snímač, sú zatvorené."
    assert odpoved(h, "Otvorene", co="vchod") == "Vchodové dvere sú zatvorené."
    assert odpoved(h, "Otvorene", co="dvere") == "Všetky dvere, na ktorých mám snímač, sú zatvorené."      # práčka ani skriňa
    assert odpoved(h, "Otvorene", co="vsetko") == "Všetko, na čom mám snímač, je zatvorené."
    assert odpoved(h, "Otvorene", co="okno", kde="detska") == "Neviem, na okne v detskej izbe nemám snímač."
    assert odpoved(dom(), "Otvorene", co="vsetko") == "Neviem, na oknách ani dverách nemám snímač."


def test_otvorene_okna_a_dvere():
    h = okna(spalna="on")
    assert odpoved(h, "Otvorene", co="okno") == odpoved(h, "Otvorene", co="okno", kde="spalna") == "V spálni je otvorené okno."
    assert odpoved(h, "Otvorene", co="okno", kde="kuchyna") == "Okno v kuchyni je zatvorené."
    h = okna(spalna="on", vchod="on")
    assert odpoved(h, "Otvorene", co="vsetko") == "Otvorené: okno v spálni a vchodové dvere."


def test_mlciaci_snimac_okna_nie_je_zatvorene_okno():
    h = okna(spalna="unavailable")
    assert odpoved(h, "Otvorene", co="okno") == "Okno v spálni sa neozýva od tretej desať popoludní, neviem, či je zatvorené."
    stare = snimac("off", "window", "spalna", pred=24 * 20, zariadenie="z1")
    bateria = snimac(50, "battery", "spalna", pred=24 * 20, zariadenie="z1")
    h = okna({"binary_sensor.vzor_okno_s": stare, "sensor.vzor_b": bateria})
    assert odpoved(h, "Otvorene", co="okno", kde="spalna") == "Okno v spálni sa neozýva už dva týždne, neviem, či je zatvorené."


@pytest.mark.parametrize("stav, veta", [
    ("closed", "Garáž je zatvorená."), ("open", "Garáž je otvorená."), ("opening", "Garáž sa práve otvára."),
    ("closing", "Garáž sa práve zatvára."), ("unavailable", "Garáž sa neozýva od tretej desať popoludní, neviem, či je zatvorená.")])
def test_garaz_len_precita(stav, veta):
    h = okna({"cover.vzor_garaz": snimac(stav, "garage")})
    assert odpoved(h, "Otvorene", co="garaz") == odpoved(h, "Otvorene", co="brana") == veta      # bez brány je to garáž
    assert h.volania == []


@pytest.mark.parametrize("stavy, veta", [
    (["locked"], "Je zamknuté."), (["unlocked"], "Je odomknuté."), (["locked", "locked"], "Všetky zámky sú zamknuté."),
    (["locked", "unlocked"], "Odomknuté: Zámok B."), (["jammed"], "Pozor, Zámok A sa zasekol. Neviem, či je zamknuté."),
    (["unavailable"], "Zámok A sa neozýva od tretej desať popoludní, neviem, či je zamknuté."),
    ([], "Neviem, nemám pripojený zámok, ktorý by to povedal.")])
def test_zamok_len_precita(stavy, veta):
    h = dom({f"lock.vzor_{i}": snimac(s, None, None, f"Zámok {'AB'[i]}") for i, s in enumerate(stavy)})
    assert odpoved(h, "Otvorene", co="zamok") == veta and h.volania == []


# --- počasie ---------------------------------------------------------------------------------------

def den(o, ako="cloudy", hore=5, dole=-1, od=STREDA, **k):
    return {"datetime": (od.replace(hour=11) + timedelta(days=o)).isoformat(), "condition": ako, "temperature": hore, "templow": dole, **k}


VONKU = {POCASIE: {"stav": "partlycloudy", "atributy": {"temperature": 4}}}


def test_pocasie_teraz_dnes_a_zajtra():
    h = dom(VONKU, predpoved=[den(0), den(1, "rainy", 7, 2)])
    assert odpoved(h, "Pocasie", den="teraz") == (
        "Vonku je polooblačno, teplota je štyri stupne. Dnes má byť oblačno, najviac päť stupňov, najmenej mínus jeden stupeň.")
    assert odpoved(h, "Pocasie", den="zajtra") == "Zajtra má pršať, najviac sedem stupňov, najmenej dva stupne."
    assert odpoved(h, "Pocasie", den="piatok") == "Neviem, predpoveď na tento deň nemám."
    h = dom(VONKU, predpoved=[{"condition": "sunny"}, {**den(0), "datetime": "nezmysel"}, den(1, "rainy", 7, 2)])
    assert odpoved(h, "Pocasie", den="zajtra") == "Zajtra má pršať, najviac sedem stupňov, najmenej dva stupne."


def test_pocasie_cez_vikend():
    assert odpoved(dom(VONKU, predpoved=[den(3, "sunny"), den(4, "snowy", 1)]), "Pocasie", den="vikend") == (
        "V sobotu má byť slnečno, najviac päť stupňov. V nedeľu má snežiť, najviac jeden stupeň.")
    h = dom(VONKU, teraz=SOBOTA, predpoved=[den(0, "sunny", od=SOBOTA), den(1, "fog", 1, od=SOBOTA)])
    assert odpoved(h, "Pocasie", den="vikend") == "Dnes má byť slnečno, najviac päť stupňov. Zajtra má byť hmla, najviac jeden stupeň."


@pytest.mark.parametrize("f, dazd, dazdnik", [
    (dict(ako="rainy"), "Zajtra má pršať.", "Áno, dáždnik sa zíde, zajtra má pršať."),
    (dict(precipitation_probability=80), "Zajtra má pršať.", "Áno, dáždnik sa zíde, zajtra má pršať."),
    (dict(precipitation_probability=30), "Zajtra môže pršať, pravdepodobnosť je tridsať percent.", "Radšej áno, zajtra môže pršať."),
    (dict(precipitation_probability=5), "Zajtra pršať nemá.", "Dáždnik netreba, zajtra pršať nemá."),
    (dict(precipitation=4), "Zajtra má pršať.", "Áno, dáždnik sa zíde, zajtra má pršať."),
    (dict(ako="snowy"), "Zajtra má snežiť.", "Zajtra má snežiť, dáždnik sa môže zísť.")])
def test_dazd_a_dazdnik(f, dazd, dazdnik):
    h = dom(VONKU, predpoved=[den(1, **f)])
    assert odpoved(h, "Pocasie", co="dazd", den="zajtra") == dazd
    assert odpoved(h, "Pocasie", co="dazdnik", den="zajtra") == dazdnik


def test_ked_prave_prsi_povie_to():
    assert odpoved(dom({POCASIE: "pouring"}, predpoved=[den(0)]), "Pocasie", co="dazd", den="teraz") == "Áno, práve silno prší."
    h = dom({**VONKU, "binary_sensor.vzor_dazd": "on"}, profil(**{"pocasie.dazd": ("binary_sensor.vzor_dazd",)}), predpoved=[den(0)])
    assert odpoved(h, "Pocasie", co="dazdnik", den="dnes") == "Áno, práve prší."
    assert odpoved(dom(VONKU, predpoved=[den(0)]), "Pocasie", co="dazd", den="teraz") == "Teraz neprší. Dnes pršať nemá."


def test_bez_predpovede_povie_co_pripojit_a_vypadok_prizna():
    bez = p.uprav(profil(), roly={})
    assert odpoved(dom({}, bez), "Pocasie", den="zajtra") == "Neviem, v dome treba najprv pridať predpoveď počasia a určiť ju v profile."
    h = dom({POCASIE: snimac("unavailable", None, pred=2)})
    assert odpoved(h, "Pocasie", den="zajtra") == "Neviem, predpoveď počasia sa neozýva od jednej desať popoludní."


# --- kalendár --------------------------------------------------------------------------------------

def udalost(nazov, zaciatok):
    return {"summary": nazov, "start": zaciatok, "end": zaciatok}


ZIVE = {RODINA: "off", OSOBNY: "off"}


def test_kalendar_dnes_a_zajtra():
    h = dom(ZIVE, udalosti={RODINA: [udalost("Zubár.", "2026-01-14T16:30:00+01:00"), udalost("Prázdniny", "2026-01-14")]})
    assert odpoved(h, "Kalendar", den="dnes") == "Dnes máte v kalendári: celý deň Prázdniny a o pol piatej Zubár."
    assert odpoved(dom(ZIVE), "Kalendar", den="zajtra") == "Zajtra v spoločnom kalendári nič nie je."
    h = dom(ZIVE, profil(tykanie=True), udalosti={RODINA: [udalost(f"Vec {x}", "2026-01-14") for x in "abcde"]})
    assert odpoved(h, "Kalendar", den="dnes") == (
        "Dnes máš v kalendári: celý deň Vec a, celý deň Vec b, celý deň Vec c a ešte dve ďalšie udalosti.")


def test_najblizsia_udalost():
    h = dom(ZIVE, udalosti={RODINA: [udalost("Teraz", "2026-01-14T15:00:00+01:00"), udalost("Divadlo", "2026-01-16T19:00:00+01:00"),
                                     udalost("Výlet", "2026-02-20")]})
    assert odpoved(h, "Kalendar", den="najblizsie") == "Najbližšie je v kalendári Divadlo, pozajtra o siedmej."
    assert odpoved(dom(ZIVE), "Kalendar", den="najblizsie") == "Najbližšie dva mesiace v spoločnom kalendári nič nie je."


def test_osobny_kalendar_sa_neprezradi():
    d = profil(**{"kalendar.osobne": (OSOBNY,)})
    d = p.uprav(d, roly={**d.roly, "kalendar.rodina": (RODINA, OSOBNY)})
    h = dom(ZIVE, d, udalosti={OSOBNY: [udalost("Tajné", "2026-01-14")]})
    assert odpoved(h, "Kalendar", den="dnes") == "Dnes v spoločnom kalendári nič nie je."
    assert OSOBNY not in json.dumps(p.vypln(d, "otazky", SAM)[0])


def test_kalendar_ktory_sa_neda_precitat_alebo_nie_je():
    assert odpoved(dom({RODINA: "unavailable"}), "Kalendar", den="dnes") == "Neviem, kalendár sa mi nepodarilo prečítať."
    assert odpoved(dom({}, p.uprav(profil(), roly={})), "Kalendar", den="dnes") == "Neviem, v profile domu nie je určený spoločný kalendár."


# --- deň -------------------------------------------------------------------------------------------

def test_meniny():
    h = dom()
    assert odpoved(h, "Meniny", den="dnes") == "Dnes má meniny Radovan."
    assert odpoved(h, "Meniny", den="zajtra") == "Zajtra má meniny Dobroslav."
    assert odpoved(h, "Meniny", den_mesiaca=2, mesiac=1) == "Druhého januára majú meniny Alexandra a Karina."
    assert odpoved(h, "Meniny", den_mesiaca=1, mesiac=1) == "Prvého januára nemá meniny nikto."
    assert odpoved(h, "Meniny", den_mesiaca=30, mesiac=2) == "Tridsiateho februára nemá meniny nikto."
    assert odpoved(h, "Meniny", meno="ema") == "Ema má meniny tridsiateho januára."
    assert odpoved(h, "Meniny", meno="radovan") == "Radovan má meniny dnes, štrnásteho januára."
    assert odpoved(h, "Meniny", meno="vymyslenka") == "Neviem, meno Vymyslenka v kalendári menín nemám."


def test_vychod_a_zapad_slnka():
    slnko = {"sun.sun": {"stav": "above_horizon", "atributy": {"next_rising": "2026-01-15T06:30:00+00:00",
                                                               "next_setting": "2026-01-14T15:20:00+00:00"}}}
    h = dom(slnko)
    assert odpoved(h, "Slnko", co="zapad") == "Slnko dnes zapadne o štvrtej dvadsať."
    assert odpoved(h, "Slnko", co="vychod") == "Slnko dnes už vyšlo. Zajtra vyjde o pol ôsmej."
    assert odpoved(h, "Slnko", co="vychod", den="zajtra") == "Zajtra slnko vyjde o pol ôsmej."
    assert odpoved(h, "Slnko", co="zapad", den="zajtra") == "Zajtra slnko zapadne približne o štvrtej dvadsať."
    assert odpoved(h, "Slnko", co="vychod", den="pozajtra") == "Pozajtra slnko vyjde približne o pol ôsmej."
    assert odpoved(dom(), "Slnko", co="zapad") == "Neviem, čas západu slnka mi dom nedal."


def test_sviatok():
    h = dom()
    assert odpoved(h, "Sviatok", den="dnes") == "Dnes nie je sviatok, v ktorý sa nepracuje."
    assert odpoved(h, "Sviatok", den="najblizsie") == "Najbližší sviatok je tretieho apríla, Veľký piatok."
    assert odpoved(h, "Sviatok", den_mesiaca=6, mesiac=1) == "Šiesteho januára je sviatok, Traja králi."
    h = dom(teraz=datetime(2026, 12, 23, 9, 0, tzinfo=PASMO))
    assert odpoved(h, "Sviatok", den="zajtra") == "Zajtra je sviatok, Štedrý deň."


# --- otázky na deň, ktoré zachytí voľný text pamäte -------------------------------------------------

UDALOST = {RODINA: [udalost("Divadlo", "2026-01-16T19:00:00+01:00")]}


def s_pamatou(moduly=("hlas", "pamat", "otazky")):
    h = dom({**ZIVE, "todo.redimo_domov_pripomienky": "0", "sun.sun": {
        "stav": "above_horizon", "atributy": {"next_setting": "2026-01-14T15:20:00+00:00"}}}, moduly=moduly, udalosti=UDALOST)
    h.odpovede["todo.get_items"] = lambda dom, e, data: {"items": []}
    return h


def test_na_co_sa_pyta_pamat_to_dom_vie():
    h = s_pamatou()
    assert h.povedz("RedimoDomovPamatTermin", co="kto", den="dnes", pripona="má meniny", opak="m12||") == "Dnes má meniny Radovan."
    assert h.povedz("RedimoDomovPamatTermin", co="kto", den_mesiaca=30, mesiac=1, pripona="má meniny", opak="m12||") == (
        "Tridsiateho januára má meniny Ema.")
    for sloty, veta in [({"co": "Ema", "druh": "meniny"}, "Ema má meniny tridsiateho januára."),
                        ({"co": "západ slnka"}, "Slnko dnes zapadne o štvrtej dvadsať."),
                        ({"co": "západ slnka pozajtra"}, "Pozajtra slnko zapadne približne o štvrtej dvadsať."),
                        ({"co": "udalosť"}, "Najbližšie je v kalendári Divadlo, pozajtra o siedmej."),
                        ({"co": "najbližšiu udalosť"}, "Najbližšie je v kalendári Divadlo, pozajtra o siedmej."),
                        ({"co": "štátny sviatok"}, "Najbližší sviatok je tretieho apríla, Veľký piatok."),
                        ({"co": "vývoz plastu"}, "O tom nič zapísané nemám."),
                        ({"co": "mama", "druh": "meniny"}, "O tom nič zapísané nemám.")]:
        assert h.povedz("RedimoDomovPamatKedy", uvod="kedy je", **sloty) == veta
    assert h.poslane == [] or not [s for s, _ in h.poslane if s.startswith("todo.add")]
    assert not h.chyby


def test_pamat_bez_modulu_otazky_odpovie_ako_doteraz():
    h = s_pamatou(("hlas", "pamat"))
    assert h.povedz("RedimoDomovPamatKedy", uvod="kedy je", co="západ slnka") == "O tom nič zapísané nemám."
    assert h.povedz("RedimoDomovPamatTermin", co="kto", den="dnes", pripona="má meniny", opak="m12||") == "O tom nič zapísané nemám."


# --- ľudia -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("jana, peter, veta", [
    ("home", "home", "Doma je Jana a Peter."), ("home", "not_home", "Doma je Jana."), ("not_home", "not_home", "Nikto nie je doma."),
    ("not_home", "unavailable", "O nikom neviem, že by bol doma. Či je doma aj Peter, neviem."),
    ("unknown", "unavailable", "Neviem, kto je doma, nič mi to nehlási.")])
def test_kto_je_doma(jana, peter, veta):
    d = p.uprav(profil(), osoby=p.vzor().osoby[:2])
    assert odpoved(dom({JANA: jana, PETER: peter}, d), "Doma") == veta


def test_je_doma_jeden_clovek():
    h = dom({JANA: "home", PETER: snimac("unavailable", None, pred=30)})
    assert odpoved(h, "Doma") == "Doma je Jana. Či sú doma aj Peter a Ema, neviem."
    assert odpoved(h, "Doma", kto="jana") == "Áno, Jana je doma."
    assert odpoved(h, "Doma", kto="peter") == "Neviem, či je Peter doma, telefón sa neozýva od včera."
    assert odpoved(h, "Doma", kto="ema") == "Neviem, či je Ema doma, nič mi to nehlási."
    assert odpoved(dom({JANA: "not_home"}), "Doma", kto="jana") == "Nie, Jana nie je doma."


def test_host_sa_spomenie_len_ked_je_doma():
    jana, peter = p.vzor().osoby[:2]
    d = p.uprav(profil(), osoby=(jana, p.uprav(peter, rola="host")))
    assert odpoved(dom({JANA: "home", PETER: "unknown"}, d), "Doma") == "Doma je Jana."
    assert odpoved(dom({JANA: "home", PETER: "home"}, d), "Doma") == "Doma je Jana a Peter."


# --- batérie, voda, dym a všetko naraz -------------------------------------------------------------

def test_baterie():
    h = dom({"sensor.vzor_b1": snimac(8, "battery", "spalna", "Snímač okna batéria"),
             "sensor.vzor_b2": snimac(80, "battery", "kuchyna", "Teplomer battery"),
             "binary_sensor.vzor_b3": snimac("on", "battery", None, "Hlásič"),
             "sensor.vzor_b4": snimac(3, "battery", None, "Telefón", zariadenie="t"), "device_tracker.vzor_t": {"stav": "home", "zariadenie": "t"},
             "sensor.vzor_b5": snimac("unavailable", "battery", None, "Ovládač")})
    assert odpoved(h, "Baterie") == "Slabú batériu má: Snímač okna a Hlásič. Neozýva sa: Ovládač."
    assert odpoved(h, "Baterie", meno="v spálni") == "Snímač okna: osem percent."
    assert odpoved(h, "Baterie", meno="teplomera") == "Teplomer: osemdesiat percent."
    assert odpoved(h, "Baterie", meno="telefónu") == "Telefón: tri percentá."
    assert odpoved(h, "Baterie", meno="hlásiča") == "Hlásič percentá nehlási, batéria je slabá."
    assert odpoved(h, "Baterie", meno="ovládača") == "Neviem, Ovládač sa neozýva od tretej desať popoludní."
    assert odpoved(h, "Baterie", meno="bicykla") == "Neviem, takú batériu medzi zariadeniami nemám."
    assert odpoved(dom(), "Baterie") == "Neviem, stav batérií mi nič nehlási."
    assert odpoved(dom({"sensor.vzor_b": snimac(80, "battery")}), "Baterie") == "Slabú batériu mi teraz nič nehlási."


def test_voda_a_dym():
    h = dom({"binary_sensor.vzor_v": snimac("off", "moisture", "kuchyna"), "binary_sensor.vzor_d": snimac("off", "smoke", "spalna")})
    assert odpoved(h, "Nebezpecenstvo", co="voda") == "Vodu mi žiadny snímač nehlási."
    assert odpoved(h, "Nebezpecenstvo", co="voda", kde="kuchyna") == "Vodu mi v kuchyni žiadny snímač nehlási."
    assert odpoved(h, "Nebezpecenstvo", co="voda", kde="kupelna") == "Neviem, v kúpeľni nemám snímač vody."
    assert odpoved(h, "Nebezpecenstvo", co="dym") == "Dym mi žiadny snímač nehlási. Keď ho cítite, choďte von a volajte stodvanásť."
    h.zmen("binary_sensor.vzor_v", "on")
    assert odpoved(h, "Nebezpecenstvo", co="voda") == "Pozor, voda na podlahe: v kuchyni."
    h.zmen("binary_sensor.vzor_v", "unavailable")
    assert odpoved(h, "Nebezpecenstvo", co="voda") == "Neviem, snímač vody sa neozýva od tretej desať popoludní."
    tyka = dom({"binary_sensor.vzor_d": snimac("on", "smoke", "spalna")}, profil(tykanie=True))
    assert odpoved(tyka, "Nebezpecenstvo", co="dym") == "Pozor, dym: v spálni. Choď von a volaj stodvanásť."


def test_je_vsetko_v_poriadku_bez_dohladu():
    zdrave = {**OKNA, "binary_sensor.vzor_v": snimac("off", "moisture", "kuchyna"), "sensor.vzor_b": snimac(80, "battery", "kuchyna")}
    assert odpoved(dom(zdrave), "Poriadok") == "Áno, voda, dym, okná aj dvere sú podľa snímačov v poriadku."
    zle = {**zdrave, "binary_sensor.vzor_v": snimac("on", "moisture", "kuchyna"), "sensor.vzor_b": snimac(5, "battery", None, "Hlásič")}
    assert odpoved(dom(zle), "Poriadok") == "Pozor, voda na podlahe: v kuchyni. Slabú batériu má: Hlásič."
    assert odpoved(dom(), "Poriadok").startswith("Neviem")
    assert odpoved(dom(OKNA), "Poriadok") == "O ničom zlom neviem. Neviem, nemám snímač vody ani dymu."


# --- kto som a čo viem -----------------------------------------------------------------------------

def test_hodiny_den_a_datum_po_slovensky():
    h = dom(teraz=STREDA.replace(year=2026, month=12, day=25, hour=12, minute=13))
    assert odpoved(h, "Cas") == "Je dvanásť hodín a trinásť minút."
    assert odpoved(h, "Datum", den="dnes") == "Dnes je piatok dvadsiateho piateho decembra, prvý sviatok vianočný."
    assert odpoved(h, "Datum", den="zajtra") == "Zajtra bude sobota dvadsiateho šiesteho decembra, druhý sviatok vianočný."
    h = dom(teraz=STREDA.replace(year=2026, month=12, day=31, hour=14, minute=30))
    assert odpoved(h, "Cas") == "Je pol tretej."
    assert odpoved(h, "Datum", den="zajtra") == "Zajtra bude piatok prvého januára, Deň vzniku Slovenskej republiky."


def test_kto_si_a_co_vies():
    h = dom()
    assert odpoved(h, "KtoSi") == "Som Kardea, umelá inteligencia, ktorá pomáha v tomto dome. Človek nie som."
    assert odpoved(h, "CoVies").startswith("Skúste napríklad: „aké bude zajtra počasie“, ")
    assert odpoved(dom(d=profil(tykanie=True)), "CoVies").startswith("Skús napríklad: ")
    assert "stodvanásť" in odpoved(h, "Nudza") and "napríklad" not in odpoved(h, "Nudza")
    assert odpoved(h, "Dakujem") == "Rado sa stalo." and odpoved(h, "Pozdrav", pozdrav="Ahoj") == "Ahoj."


@pytest.mark.parametrize("moduly", [SAM, ("hlas", "svetla", "casovac", "nakup", "budik", "hudba", "otazky"), tuple(p.nacitane())])
@pytest.mark.parametrize("d", [p.bohata(), p.chudobna()], ids=["bohata", "chudobna"])
def test_co_poradi_tomu_dom_naozaj_rozumie(moduly, d):
    balik = p.vypln(d, "otazky", moduly, BEZ_AI)[0]["intent_script"]["RedimoDomovOtazkyCoVies"]["speech"]["text"]
    priklady = re.findall(r"„([^“]+)“", balik)
    assert 3 <= len(priklady) <= 4
    for veta in [*priklady, "čo vieš"]:
        assert kto(veta, zostava(d is not DOMY[1], moduly, False)), veta


# --- vety ------------------------------------------------------------------------------------------

DOMY = (p.bohata(), p.chudobna())


vyraz = functools.lru_cache(maxsize=None)(re.compile)


@functools.lru_cache(maxsize=None)
def zostava(bohata, moduly, rozhovor, len_modul=None):
    """Vety zapnutých modulov, alebo jedného z nich, ako výrazy, ktorými ich posudzuje aj strážca vetvy."""
    von = []
    for m in moduly if len_modul is None else (len_modul,):
        vety = p.vypln(DOMY[0 if bohata else 1], m, moduly, replace(p.HLAS, rozhovor=rozhovor))[1]
        for zamer, z in (vety or {"intents": {}})["intents"].items():
            von += [(zamer, vyraz(vetva._vzor(s, vety.get("expansion_rules") or {}, vety.get("lists") or {})))
                    for d in z["data"] for s in d["sentences"]]
    return von


def kto(veta, vyrazy):
    return {zamer.removeprefix("RedimoDomov") for zamer, r in vyrazy if r.fullmatch(vetva._holy(veta))}


VSETKY = tuple(p.nacitane())
# Veta, zámer v dome, kde je len tento modul, a zámer v dome, ktorý má zapnuté všetko.
VETY = {
    "Teplota": """aká je teplota v obývačke>KurenieStupne|koľko je stupňov v spálni>KurenieStupne|koľko je v kuchyni stupňov>KurenieStupne
        |je v detskej zima|aká je teplota v detskej|ako je v kúpeľni teplo|koľko je stupňov|aká je teplota|aká je teplota doma
        |aká je vonku teplota|koľko je vonku|koľko je vonku stupňov|je vonku zima|aká je vonkajšia teplota|je vonku teplo
        |aká je teplota v mrazničke|koľko stupňov je v mrazničke|akú teplotu má chladnička|koľko je v chladničke|teplota v mrazničke""",
    "Vlhkost": """aká je vlhkosť v spálni>VzduchStav|aká je vlhkosť>VzduchStav|je v kúpeľni vlhko>VzduchStav|aká je vlhkosť v detskej
        |koľko percent vlhkosti je v kúpeľni|aká je vonku vlhkosť|aká je vlhkosť vzduchu vonku""",
    "Otvorene": """je zatvorené okno v spálni|je niekde otvorené okno|sú všetky okná zatvorené|ktoré okná sú otvorené|sú okná v spálni zavreté
        |je v kúpeľni otvorené okno|sú zatvorené dvere|sú vchodové dvere zatvorené|máme zatvorené okná|čo je otvorené|čo ostalo otvorené
        |je všetko zatvorené|je niečo otvorené|je zamknuté|sú zamknuté dvere|je zamknutý dom|sú dvere odomknuté|zamkli sme
        |je zavretá garáž|je garáž otvorená|je zatvorená garáž|je zatvorená brána|zavreli sme garáž""",
    "Pocasie": """aké je počasie|aké je dnes počasie|aké je vonku počasie|aké bude dnes počasie|aké bude zajtra počasie|aké bude počasie zajtra
        |aké bude cez víkend počasie|aké bude počasie v sobotu|ako bude zajtra|aká je predpoveď na zajtra|bude dnes pršať|bude zajtra pršať
        |bude pršať|prší vonku|má zajtra snežiť|mám si vziať dáždnik|mám si zajtra zobrať dáždnik|potrebujem dáždnik|treba dnes dáždnik""",
    "Kalendar": """čo mám dnes v kalendári|čo máme zajtra v kalendári|čo máme dnes naplánované|čo mám zajtra naplánované|aký mám dnes program
        |máme dnes niečo v kalendári|kedy mám najbližšiu udalosť|aká je najbližšia udalosť|kedy máme najbližšiu udalosť>PamatKedy""",
    "Meniny": """kto má dnes meniny>PamatTermin|kto má zajtra meniny>PamatTermin|kto má meniny piateho júna>PamatTermin|kto má meniny
        |kto oslavuje dnes meniny|aké sú zajtra meniny|kto oslavuje meniny 5. júna|kedy má Peter meniny>PamatKedy|kedy oslavuje meniny Jana""",
    "Slnko": """kedy vychádza slnko|kedy pozajtra zapadá slnko|kedy zapadá slnko|kedy dnes zapadne slnko|o koľkej zajtra vyjde slnko|o koľkej je východ slnka
        |kedy je západ slnka>PamatKedy""",
    "Sviatok": """je dnes sviatok|je zajtra štátny sviatok|aký je dnes sviatok|aký je najbližší sviatok|je v piatok sviatok
        |kedy je najbližší sviatok>PamatKedy""",
    "Doma": "kto je doma|kto všetko je doma|je niekto doma|je doma Jana|je Jana doma|sú všetci doma",
    "Baterie": """ktoré batérie sú slabé|je niekde slabá batéria|treba vymeniť batérie|sú batérie v poriadku|čo má slabú batériu
        |koľko percent má batéria v spálni|koľko percent má batéria snímača na okne""",
    "Nebezpecenstvo": """uniká niekde voda|je v kuchyni voda na podlahe|tečie niekde voda|je v kúpeľni voda|je niekde vytopené
        |je niekde dym|uniká plyn""",
    "Poriadok": "je všetko v poriadku>DohladStav|je doma všetko v poriadku>DohladStav|skontroluj dom>DohladStav",
    "Cas": "koľko je hodín|koľko je teraz hodín|koľko máme hodín|aký je čas",
    "Datum": "aký je dnes deň|aký je deň|ktorý deň je dnes|koľkého je dnes|koľkého je|aký je dnes dátum|aký dátum máme|aký bude zajtra deň|koľkého bude zajtra",
    "KtoSi": "kto to hovorí|predstav sa",
    "Nudza": "pomoc|pomôž mi|potrebujem pomoc|horí|spadla som",
    "CoVies": "čo vieš|čo všetko dokážeš|nápoveda|ako ťa mám používať|čo ti môžem povedať|s čím mi vieš pomôcť",
    "Dakujem": "ďakujem|ďakujem pekne|ďakujem ti|ďakujeme|vďaka",
    "Pozdrav": "ahoj>|dobrý deň>|dobrý večer>|čau>|dobré ráno>RanoVecerRano",
}


@pytest.mark.parametrize("zamer", VETY)
def test_na_vetu_odpovie_prave_jeden_modul(zamer):
    """Sám, bez účtu AI, odpovie tento modul. Čo vie iný zapnutý modul, na to odpovie on, a nikdy nie obaja."""
    for riadok in VETY[zamer].split("|"):
        veta, sipka, iny = riadok.strip().partition(">")
        for tvar in (veta, km.bez_diakritiky(veta)):
            assert kto(tvar, zostava(False, SAM, False)) == {"Otazky" + zamer}, tvar
            assert kto(tvar, zostava(True, VSETKY, True)) == ({iny} - {""} if sipka else {"Otazky" + zamer}), tvar


def test_kedy_ma_meniny_peter():
    """Strážca vetvy číta vety bez medzier, preto v nej vidí aj „kedy máme“. Home Assistant medzery rozlišuje."""
    veta = "kedy má meniny Peter"
    assert kto(veta, zostava(False, SAM, False)) == {"OtazkyMeniny"}
    iny = kto(veta, zostava(True, VSETKY, True)) - {"OtazkyMeniny"}
    assert iny <= {"PamatKedy"} and vetva._holy(veta).startswith(vetva._holy("kedy máme")) and not veta.startswith("kedy máme")


@pytest.mark.parametrize("vypnuty", ["kurenie", "vzduch", "dohlad", "pamat"])
def test_vzorky_ostatnych_modulov_im_ostanu_aj_bez_jedneho(vypnuty):
    moduly = tuple(m for m in VSETKY if m != vypnuty)
    nase = zostava(True, moduly, False, "otazky")
    for m in moduly:
        cesta = km.MODULY / m / "vzorky.json"
        for v in json.loads(cesta.read_text("utf-8")) if cesta.exists() and m != "otazky" else ():
            assert v["zamer"] is None or not kto(v["veta"], nase), v["veta"]


def test_povel_modul_neberie():
    nase = zostava(False, SAM, False, "otazky")
    for veta in ("zatvor okno v spálni", "odomkni dvere", "otvor garáž", "je mi zima",
                 "ďakujem to je všetko", "nie ďakujem", "si človek", "zapni svetlo v kuchyni", "sme doma", "zajtra ideme preč"):
        assert not kto(veta, nase), veta


def test_ked_nerozumie_povie_priklad_ktoremu_rozumie():
    for d, skuste in ((profil(), "Skúste"), (profil(tykanie=True), "Skús")):
        chyby = p.vypln(d, "otazky", SAM)[1]["responses"]["errors"]
        assert {"no_intent", "no_entity", "no_entity_in_area", "no_device_class_in_area", "no_domain_exposed"} <= set(chyby)
        assert all(v.endswith(f"{skuste} napríklad: čo vieš.") and len(v) < 90 for v in chyby.values())


@pytest.mark.parametrize("modul, odpovede", [
    ("tv", {"errors": {"no_intent": "Nerozumiem."}}), ("otazky", {"errors": {"no_intent": "{{ states('sensor.vzor') }}"}}),
    ("otazky", {"intents": {}}), ("otazky", {"errors": {}}), ("otazky", {"errors": {"no_intent": 5}})])
def test_chybovu_vetu_smie_zmenit_len_tento_modul_a_len_textom(modul, odpovede):
    vety = {"language": "sk", "intents": {"X": {"data": [{"sentences": ["skúška"]}]}}}
    with pytest.raises(km.ChybaModulu, match="responses"):
        km.dopln_vety(modul, {**vety, "responses": odpovede})


# --- hranice modulu --------------------------------------------------------------------------------

@pytest.mark.parametrize("d", DOMY, ids=["bohata", "chudobna"])
def test_modul_len_cita_a_ai_ho_nedostane(d):
    balik = p.vypln(d, "otazky", SAM, BEZ_AI)[0]
    akcie = set(re.findall(r'"action": "([^"]+)"', json.dumps(balik)))
    assert {a for a in akcie if not a.startswith("script.redimo_domov_otazky_")} <= {"weather.get_forecasts", "calendar.get_events"}
    assert set(balik) == {"script", "intent_script"} and not p.nacitane()["otazky"].pre_ai
    assert all(z["platforms"] == ["redimo_domov"] for z in balik["intent_script"].values())


def test_kalendar_menin_je_v_repozitari_raz():
    assert [c.parent.name for c in km.MODULY.glob("*/meniny.tpl")] == ["rano_vecer"]
    with pytest.raises(km.ChybaModulu):                                    # iný cudzí súbor modul neprečíta
        km.vypln_text("hlas/balicek.yaml.tpl", {}, km.MODULY / "otazky")


@pytest.mark.parametrize("nastavenie, ma", [
    ({"model_list": [{"model_name": "kardea-auto", "litellm_params": {"model": "openai/bez-uctu", "mock_response": "x"}}]}, False),
    ({"model_list": [{"model_name": "kardea-auto", "litellm_params": {"model": "mistral/vzor"}}]}, True), ({}, True), (None, True)])
def test_pozdrav_patri_rozhovoru_len_ked_ho_dom_ma(tmp_path, monkeypatch, nastavenie, ma):
    cesta = tmp_path / "config.json"
    if nastavenie is not None:
        cesta.write_text(json.dumps(nastavenie), encoding="utf-8")
    monkeypatch.setattr(km.kardea_brana_config, "CIEL", str(cesta))
    assert km.ma_rozhovor() is ma
    zamery = p.vypln(profil(), "otazky", SAM, replace(p.HLAS, rozhovor=km.ma_rozhovor()))[1]["intents"]
    assert ("RedimoDomovOtazkyPozdrav" in zamery) is not ma
