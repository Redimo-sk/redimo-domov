"""Správanie modulu dohlad vo virtuálnom čase: poplach, uzáver, dôležité veci, údržba, stav domu a „viem o tom“."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import TERAZ, Dom, km, uprav, vzor

PAMAT = "sensor.redimo_domov_dohlad"
SATELITY = [f"assist_satellite.vzor_{x}" for x in ("obyvacka", "kuchyna", "detska")]
TELEFONY = [f"device_tracker.vzor_telefon_{x}" for x in ("jana", "peter")]
EMA = "person.vzor_ema"
VODA, DYM, PLYN, CO = (f"binary_sensor.vzor_{x}" for x in ("voda", "dym", "plyn", "co"))
UZAVER, MRAZAK, CHLAD = "valve.vzor_voda", "sensor.vzor_mrazak", "sensor.vzor_chladnicka"
VCHOD, GARAZ, OKNO = "binary_sensor.vzor_vchod", "cover.vzor_garaz", "binary_sensor.vzor_okno"
DAZD, VONKU, POCASIE = "binary_sensor.vzor_dazd", "sensor.vzor_vonku", "weather.vzor_domov"
STAV, VIEM = "RedimoDomovDohladStav", "RedimoDomovDohladViem"
NEOZVAL_SA = ("Pozor, dlho sa neozval snímač vody, dymu alebo plynu: {}. Nemusí vás varovať. Skontrolujte ho čo najskôr.")


def vec(stav="off", druh=None, izba="kuchyna", meno=None, pred=None, zariadenie=None, teraz=TERAZ, **atributy):
    """Stav jednej entity. pred = pred koľkými hodinami sa naposledy ozvala."""
    s = {"stav": stav, "atributy": dict(atributy)}
    if druh:
        s["atributy"]["device_class"] = druh
    if meno:
        s["atributy"]["friendly_name"] = meno
    if izba:
        s["oblast"] = "vzor_" + izba
    if pred is not None:
        s["zmenene"] = teraz - timedelta(hours=pred)
    if zariadenie:
        s["zariadenie"] = zariadenie
    return s


def teplomer(stav, **k):
    return vec(stav, "temperature", unit_of_measurement="°C", **k)


def bateria(stav, meno="Okno batéria", **k):
    return vec(stav, "battery", meno=meno, unit_of_measurement="%", **k)


def zatvor(dom, entita, data):
    dom._zmen(entita, "closed")


def ohlas(dom, entita, data):
    dom._zmen(entita, "responding")
    dom.naplanuj(3, lambda: dom._zmen(entita, "idle"))


def dom_s_dohladom(stavy=None, teraz=TERAZ, *, roly=None, ventily=False, mraz=True, sluzby=None, profil=None, pamat=True,
                   dalsie=()):
    """Vzorová domácnosť, v ktorej má každý svoju prítomnosť. Správy modulu sa zapisujú do dom.spravy."""
    profil = profil or vzor()
    osoby = tuple(uprav(o, pritomnost=o.pritomnost or EMA) for o in profil.osoby)
    profil = uprav(profil, roly=roly or {}, osoby=osoby, citlive={"ventily": ventily}, mraz=mraz)
    zaklad = {**dict.fromkeys(SATELITY, "idle"), **dict.fromkeys(TELEFONY + [EMA], "home")}
    if pamat:
        zaklad[PAMAT] = "unknown"                       # spúšťaný senzor existuje od načítania, ešte bez hodnoty
    dom = Dom(profil, {**zaklad, **(stavy or {})}, teraz, moduly=("hlas", "dohlad", *dalsie),
              sluzby={"assist_satellite.announce": ohlas, "valve.close_valve": zatvor, **(sluzby or {})})
    dom.spravy, povodny = [], dom._skript

    def zapisuj(entita, data):
        meno = entita.partition(".")[2]
        if meno in ("redimo_domov_povedz", "redimo_domov_napis"):
            dom.spravy.append(((dom.teraz - dom.zaciatok).total_seconds(), meno.rsplit("_", 1)[1], dict(data)))
        return povodny(entita, data)
    dom._skript = zapisuj
    return dom


def povedane(dom):
    return [d["text"] for _, kto, d in dom.spravy if kto == "povedz"]


def napisane(dom):
    return [d["text"] for _, kto, d in dom.spravy if kto == "napis"]


def casy(dom):
    return [s for s, kto, _ in dom.spravy if kto == "povedz"]


def zabudni(dom):
    dom.spravy.clear()


def restart(dom):
    """Pamäť ostane, zariadeniam sa stratí čas poslednej zmeny."""
    for e, s in dom.stavy.items():
        if e != PAMAT and not e.startswith("input_"):
            s["zmenene"] = dom.teraz
    dom._behy, dom._drzi = [], {}
    dom.start()


def o(hodina, minuta=0, den=14):
    return TERAZ.replace(day=den, hour=hodina, minute=minuta)


# --- nebezpečenstvo ----------------------------------------------------------------------------

@pytest.mark.parametrize("entita, druh, slova", [
    (VODA, "moisture", ["voda na zemi v kuchyni", "Zatvorte hlavný uzáver vody ručne."]),
    (DYM, "smoke", ["dym v kuchyni", "Choďte všetci von a zavolajte stodvanásť."]),
    (PLYN, "gas", ["uniká plyn v kuchyni", "Nič nezapínajte ani nevypínajte.", "von a zvonku zavolajte stodvanásť"]),
    (CO, "carbon_monoxide", ["oxid uhoľnatý v kuchyni", "Choďte všetci von a zavolajte stodvanásť."])])
def test_nebezpecenstvo_povie_vsade_aj_v_noci_a_napise(entita, druh, slova):
    dom = dom_s_dohladom({entita: vec(druh=druh)}, o(23, 30))
    dom.zmen(entita, "on")
    (sprava,), (telefon,) = povedane(dom), napisane(dom)
    assert all(s in sprava for s in slova) and sprava.endswith("Keď o tom viete, povedzte: viem o tom.")
    assert telefon == sprava.replace("stodvanásť", "112")
    assert dom.spravy[-1][2] == {"text": sprava, "miestnost": "dom", "naliehave": True, "vsade": True}
    dom.cakaj(30)
    hlasy = dom.sluzby_volane("assist_satellite.announce")
    assert sorted(d["entity_id"][0] for _, d in hlasy) == sorted(SATELITY)          # všade, aj keď je noc
    assert unquote(hlasy[0][1]["media_id"]).count(sprava) == 1


@pytest.mark.parametrize("entita, druh", [(VODA, "moisture"), (DYM, "smoke"), (PLYN, "gas"), (CO, "carbon_monoxide")])
def test_poplach_zaznie_aj_v_izbe_bez_hlaseni_v_noci_v_tichu_a_cez_dovolenku(entita, druh):
    profil = vzor()
    profil = uprav(profil, miestnosti=tuple(uprav(m, hlasenia=m.id == "kuchyna") for m in profil.miestnosti))
    dom = dom_s_dohladom({entita: vec(druh=druh), VCHOD: vec(druh="door"), "input_boolean.redimo_domov_ticho": "on",
                          "input_boolean.redimo_domov_dovolenka": "on", **dict.fromkeys(TELEFONY + [EMA], "not_home")},
                         o(23, 30), profil=profil, roly={"dvere.vchod": (VCHOD,)})
    dom.zmen(entita, "on")
    dom.cakaj(30)
    assert sorted(d["entity_id"][0] for _, d in dom.sluzby_volane("assist_satellite.announce")) == sorted(SATELITY)
    # Ostatné hlásenia dohľadu ostávajú len v izbách, ktoré ich majú zapnuté.
    dom = dom_s_dohladom({VCHOD: vec(druh="door")}, o(12), profil=profil, roly={"dvere.vchod": (VCHOD,)})
    dom.zmen(VCHOD, "on")
    dom.cakaj(1000)
    assert {d["entity_id"][0] for _, d in dom.sluzby_volane("assist_satellite.announce")} == {"assist_satellite.vzor_kuchyna"}


def test_dom_len_s_vypnutymi_hlaseniami_poplach_povie_aj_napise():
    profil = vzor()
    profil = uprav(profil, miestnosti=tuple(uprav(m, hlasenia=False) for m in profil.miestnosti))
    dom = dom_s_dohladom({DYM: vec(druh="smoke")}, profil=profil)
    dom.zmen(DYM, "on")
    dom.cakaj(30)
    assert len(napisane(dom)) == 1 and len(dom.sluzby_volane("assist_satellite.announce")) == len(SATELITY)


def test_opakuje_po_piatich_minutach_najviac_hodinu():
    dom = dom_s_dohladom({VODA: vec(druh="moisture")})
    dom.zmen(VODA, "on")
    dom.cakaj(3 * 3600)
    assert casy(dom) == [300 * i for i in range(12)] and len(napisane(dom)) == 12


def test_dva_snimace_su_jedna_sprava_a_novy_zaznie_hned():
    dom = dom_s_dohladom({VODA: vec(druh="moisture"), DYM: vec(druh="smoke", izba=None, meno="Chodba")})
    dom.zmen(VODA, "on")
    dom.cakaj(90)
    dom.zmen(DYM, "on")
    assert casy(dom) == [0, 90]
    assert "dym, hlási snímač Chodba." in povedane(dom)[-1] and "voda na zemi v kuchyni" in povedane(dom)[-1]


def test_ked_stav_pominie_prestane_a_kratke_preblesnutie_nie_je_novy_poplach():
    dom = dom_s_dohladom({VODA: vec(druh="moisture")})
    dom.zmen(VODA, "on")
    dom.cakaj(20)
    dom.zmen(VODA, "off")
    dom.cakaj(20)
    dom.zmen(VODA, "on")
    assert casy(dom) == [0]                                  # tá istá udalosť
    dom.cakaj(60)
    dom.zmen(VODA, "off")
    zabudni(dom)
    dom.cakaj(1800)
    assert dom.spravy == [] and VODA not in dom.stavy[PAMAT]["atributy"]["poplachy"]
    dom.zmen(VODA, "on")
    assert len(povedane(dom)) == 1                            # nová udalosť zaznie hneď


def test_viem_o_tom_stisi_len_to_co_prave_hlasi():
    dom = dom_s_dohladom({VODA: vec(druh="moisture"), DYM: vec(druh="smoke")})
    assert dom.povedz(VIEM) == "Teraz nič nehlásim."
    dom.zmen(VODA, "on")
    odpoved = dom.povedz(VIEM)
    assert odpoved == "Dobre, už to neopakujem: vodu v kuchyni. Nebezpečenstvo tým nepominulo."
    zabudni(dom)
    dom.cakaj(1200)
    assert dom.spravy == []
    dom.zmen(DYM, "on")
    assert "dym" in povedane(dom)[0] and "voda" not in povedane(dom)[0]      # stíšená voda sa nevráti
    dom.povedz(VIEM)
    dom.zmen(DYM, "off")
    dom.cakaj(180)
    assert set(dom.stavy[PAMAT]["atributy"]["viem"]) == {VODA}                # pominulo, nemá čo pamätať
    zabudni(dom)
    dom.zmen(DYM, "on")
    assert len(povedane(dom)) == 1                            # nový dym po stíšenom starom zaznie


def test_po_hodine_viem_o_tom_prizna_ze_stav_trva():
    dom = dom_s_dohladom({VODA: vec(druh="moisture")})
    dom.zmen(VODA, "on")
    dom.cakaj(3700)
    assert dom.povedz(VIEM) == "Teraz nič neopakujem, ale snímače stále hlásia vodu v kuchyni."


def test_snimac_ktory_pocas_poplachu_stichne_ho_nezrusi():
    dom = dom_s_dohladom({DYM: vec(druh="smoke")})
    dom.zmen(DYM, "on")
    dom.zmen(DYM, "unavailable")
    dom.cakaj(600)
    assert casy(dom) == [0, 300, 600] and "dym v kuchyni" in povedane(dom)[-1]


def test_po_dlhom_tichu_je_navrat_mokreho_snimaca_novy_poplach():
    dom = dom_s_dohladom({VODA: vec(druh="moisture")})
    dom.zmen(VODA, "on")
    dom.zmen(VODA, "unavailable")
    dom.cakaj(2 * 3600)
    zabudni(dom)
    dom.zmen(VODA, "on")
    assert len(povedane(dom)) == 1


def test_zaseknuty_snimac_po_restarte_nekrici_znova():
    dom = dom_s_dohladom({VODA: vec(druh="moisture")})
    dom.zmen(VODA, "on")
    dom.cakaj(2 * 3600)
    zabudni(dom)
    dom.zmen(VODA, "unavailable")                             # Home Assistant nabieha
    restart(dom)
    dom.cakaj(60)
    dom.zmen(VODA, "on")
    dom.cakaj(600)
    assert dom.spravy == []


def test_restart_pokracuje_a_neopakuje_skor():
    dom = dom_s_dohladom({VODA: vec(druh="moisture")})
    dom.zmen(VODA, "on")
    dom.cakaj(120)
    restart(dom)
    dom.cakaj(3600)
    assert casy(dom) == [0] + [300 * i for i in range(1, 12)]


def test_po_starte_ohlasi_aj_snimac_ktory_uz_bol_mokry():
    dom = dom_s_dohladom({VODA: vec("on", "moisture")})
    dom.start()
    assert len(povedane(dom)) == 1


def test_bez_pamati_opakuje_po_piatich_minutach_nie_kazdu():
    dom = dom_s_dohladom({VODA: vec(druh="moisture")}, pamat=False)
    dom._udalost = lambda meno, data: None                    # senzor niekto premenoval, zápis sa nikam nedostane
    dom.zmen(VODA, "on")
    dom.cakaj(840)
    assert casy(dom) == [0, 300, 600]


def test_dazdovy_a_vynechany_snimac_poplach_nerobia():
    jazierko = "binary_sensor.vzor_jazierko"
    dom = dom_s_dohladom({DAZD: vec(druh="moisture"), jazierko: vec(druh="moisture")},
                         roly={"pocasie.dazd": DAZD, "dom.nehlasit": (jazierko,)})
    dom.zmen(DAZD, "on")
    dom.zmen(jazierko, "on")
    dom.cakaj(600)
    assert dom.spravy == []


def test_bez_cim_hovorit_pride_jedna_pisomna_sprava():
    profil = vzor()
    profil = uprav(profil, miestnosti=tuple(uprav(m, satelit=None, reproduktor=None) for m in profil.miestnosti))
    dom = dom_s_dohladom({VODA: vec(druh="moisture")}, profil=profil)
    dom.zmen(VODA, "on")
    assert len(povedane(dom)) == 1 and len(dom.sluzby_volane("persistent_notification.create")) == 1


def test_tykanie():
    profil = vzor()
    profil = uprav(profil, asistentka=uprav(profil.asistentka, oslovovanie="tykanie"))
    dom = dom_s_dohladom({PLYN: vec(druh="gas")}, profil=profil)
    dom.zmen(PLYN, "on")
    assert "Nič nezapínaj ani nevypínaj. Choď von a vezmi všetkých a zvonku zavolaj stodvanásť." in povedane(dom)[0]
    assert povedane(dom)[0].endswith("Keď o tom vieš, povedz: viem o tom.")


# --- uzáver ------------------------------------------------------------------------------------

def dom_s_uzaverom(stav="open", ventily=True, **k):
    return dom_s_dohladom({VODA: vec(druh="moisture"), PLYN: vec(druh="gas"), UZAVER: stav, **k.pop("stavy", {})},
                          roly={"voda.uzaver": UZAVER}, ventily=ventily, **k)


def zatvorenia(dom):
    return dom.sluzby_volane("valve.close_valve")


def test_uzaver_zatvori_raz_a_po_cloveku_uz_nie():
    dom = dom_s_uzaverom()
    dom.zmen(VODA, "on")
    assert zatvorenia(dom) == [("valve.close_valve", {"entity_id": [UZAVER]})]
    assert "Uzáver vody je zatvorený." in povedane(dom)[0]
    dom.zmen(UZAVER, "open")                                  # človek ho otvoril
    dom.cakaj(900)
    assert len(zatvorenia(dom)) == 1 and "Uzáver vody je otvorený, zatvorte ho ručne." in povedane(dom)[-1]


@pytest.mark.parametrize("stav, veta", [("open", "Uzáver vody je otvorený, zatvorte ho ručne."),
                                        ("closed", "Uzáver vody je zatvorený.")])
def test_bez_povolenia_ventil_neovlada(stav, veta):
    dom = dom_s_uzaverom(stav, ventily=False)
    dom.zmen(VODA, "on")
    dom.cakaj(600)
    assert zatvorenia(dom) == [] and veta in povedane(dom)[0]


def test_uzaver_ktory_neposluchol_prizna():
    dom = dom_s_uzaverom(sluzby={"valve.close_valve": lambda *a: None})
    dom.zmen(VODA, "on")
    assert dom.spravy == []                                   # najprv počká, či sa zatvorí
    dom.cakaj(20)
    assert casy(dom) == [15] and "Uzáver vody je otvorený, zatvorte ho ručne." in povedane(dom)[0]


def test_nedostupny_uzaver_povie():
    dom = dom_s_uzaverom("unavailable")
    dom.zmen(VODA, "on")
    assert zatvorenia(dom) == [] and "Uzáver vody neodpovedá, zatvorte ho ručne." in povedane(dom)[0]


def test_pri_plyne_s_hlasenim_na_uzaver_neceka():
    dom = dom_s_uzaverom(sluzby={"valve.close_valve": lambda *a: None}, stavy={PLYN: vec("on", "gas")})
    dom.zmen(VODA, "on")
    assert casy(dom) == [0] and len(zatvorenia(dom)) == 1 and "uzáver" not in povedane(dom)[0].lower()


def test_snimac_mokry_uz_hodiny_nebrani_zatvorit_pri_novom_uniku():
    druhy = "binary_sensor.vzor_voda2"
    dom = dom_s_uzaverom(stavy={druhy: vec(druh="moisture")})
    dom.zmen(VODA, "on")
    dom.cakaj(2 * 3600)
    dom.zmen(UZAVER, "open")
    dom.zmen(druhy, "on")
    dom.cakaj(60)                                             # druhý snímač toho istého druhu zachytí minútová kontrola
    assert len(zatvorenia(dom)) == 2


def test_dym_vodu_nezatvara():
    dom = dom_s_uzaverom()
    dom.zmen(PLYN, "on")
    assert zatvorenia(dom) == []


# --- dôležité ----------------------------------------------------------------------------------

def dom_s_mrazakom(teraz=TERAZ, je="-18", **stavy):
    return dom_s_dohladom({MRAZAK: teplomer(je, meno="Mraznička"), CHLAD: teplomer("4", izba=None, meno="Chladnička hore"),
                           **stavy}, teraz, roly={"chladenie.mraznicka": (MRAZAK,), "chladenie.chladnicka": (CHLAD,)})


def test_tepla_mraznicka_az_po_pol_hodine_a_raz():
    dom = dom_s_mrazakom(o(12))
    dom.zmen(MRAZAK, "-5")
    dom.cakaj(1740)
    assert dom.spravy == []
    dom.cakaj(120)
    text = "Mraznička v kuchyni je už vyše pol hodiny príliš teplá, ukazuje mínus päť stupňov."
    assert napisane(dom) == [text] and povedane(dom) == [text]
    assert not dom.spravy[-1][2].get("naliehave")
    dom.zmen(MRAZAK, "unavailable")
    dom.cakaj(600)
    dom.zmen(MRAZAK, "-4")
    dom.cakaj(7200)
    assert len(dom.spravy) == 2                               # výpadok snímača z toho nerobí novú vec
    dom.zmen(MRAZAK, "-19")
    dom.cakaj(120)
    dom.zmen(MRAZAK, "-3")
    dom.cakaj(1900)
    assert len(dom.spravy) == 4


def test_chladnicka_a_hranica_z_nastavenia():
    dom = dom_s_mrazakom(o(12))
    dom.zmen("input_number.redimo_domov_dohlad_chladnicka", "10")
    dom.zmen(CHLAD, "9")
    dom.cakaj(2400)
    assert dom.spravy == []
    dom.zmen(CHLAD, "11")
    dom.cakaj(1900)
    assert povedane(dom) == ["Chladnička, snímač Chladnička hore, je už vyše pol hodiny príliš teplá, ukazuje jedenásť stupňov."]


def test_v_noci_napise_hned_a_povie_az_rano():
    dom = dom_s_mrazakom(o(23, 50), je="-5")
    dom.cakaj(3600)
    assert len(napisane(dom)) == 1 and povedane(dom) == []
    dom.cakaj(6 * 3600)
    assert len(napisane(dom)) == 1 and len(povedane(dom)) == 1 and casy(dom)[0] == 6 * 3600 + 600


def test_do_prazdneho_domu_nehovori():
    dom = dom_s_mrazakom(o(12), je="-5", **dict.fromkeys(TELEFONY + [EMA], "not_home"))
    dom.cakaj(3600)
    assert len(napisane(dom)) == 1 and povedane(dom) == []
    dom.zmen(EMA, "home")
    dom.cakaj(60)
    assert len(povedane(dom)) == 1


def test_viem_o_tom_zrusi_aj_to_co_sa_este_len_malo_povedat():
    dom = dom_s_mrazakom(o(23, 50), je="-5")
    dom.cakaj(3600)
    assert dom.povedz(VIEM) == "Dobre."
    dom.cakaj(7 * 3600)
    assert povedane(dom) == []


def test_restart_cas_oteplenia_nezabudne():
    dom = dom_s_mrazakom(o(12), je="-5")
    dom.cakaj(1200)
    restart(dom)
    dom.cakaj(660)
    assert len(napisane(dom)) == 1
    restart(dom)
    dom.cakaj(3600)
    assert len(napisane(dom)) == 1


@pytest.mark.parametrize("entita, stavy, roly, veta", [
    (VCHOD, {VCHOD: vec(druh="door")}, {"dvere.vchod": (VCHOD,)}, "Vchodové dvere sú otvorené vyše štvrťhodiny v kuchyni."),
    (GARAZ, {GARAZ: vec("closed", "garage")}, {}, "Garáž je otvorená vyše štvrťhodiny."),
    ("binary_sensor.vzor_brana", {"binary_sensor.vzor_brana": vec(druh="garage_door")}, {},
     "Garáž je otvorená vyše štvrťhodiny.")])
def test_otvorena_garaz_a_vchod(entita, stavy, roly, veta):
    dom = dom_s_dohladom(stavy, o(12), roly=roly)
    zavrete, otvorene = dom.states(entita), "open" if entita == GARAZ else "on"
    dom.zmen(entita, otvorene)
    dom.cakaj(840)
    dom.zmen(entita, zavrete)
    dom.cakaj(600)
    assert dom.spravy == []
    dom.zmen(entita, otvorene)
    dom.cakaj(3600)
    assert napisane(dom) == [veta] and povedane(dom) == [veta]


def test_okno_pri_odchode_v_dazdi_a_v_mraze():
    spalna = "binary_sensor.vzor_okno_s"
    stavy = {OKNO: vec(druh="window"), spalna: vec(druh="window", izba="spalna"), DAZD: vec(druh="moisture"),
             VONKU: teplomer("5")}
    roly = {"pocasie.dazd": DAZD, "pocasie.teplota": VONKU}
    dom = dom_s_dohladom(stavy, o(12), roly=roly)
    dom.zmen(OKNO, "on")
    dom.cakaj(3600)
    assert dom.spravy == []                                   # doma, sucho a teplo: vetrať sa smie
    dom.zmen(DAZD, "on")
    dom.cakaj(60)
    assert povedane(dom) == ["Prší a je otvorené okno v kuchyni."]
    zabudni(dom)
    dom.zmen(spalna, "on")
    for e in TELEFONY + [EMA]:
        dom.zmen(e, "not_home")
    dom.cakaj(360)
    assert napisane(dom)[-1].endswith("Nikto nie je doma a ostalo otvorené okno v kuchyni a v spálni.")
    assert povedane(dom) == []                                # do prázdneho domu nehovorí
    dom.cakaj(3600)
    assert len(napisane(dom)) == 2                            # raz za dážď v spálni, raz za odchod


@pytest.mark.parametrize("vonku, po, veta", [
    ({POCASIE: vec("rainy", izba=None, temperature=8)}, 300, "Prší a je otvorené okno v kuchyni."),
    ({POCASIE: vec("cloudy", izba=None, temperature=-3)}, 900, "Vonku mrzne a je otvorené okno v kuchyni."),
    ({POCASIE: vec("unavailable", izba=None)}, None, None),
    ({}, None, None)])
def test_bez_roly_pocasia_posluzi_predpoved(vonku, po, veta):
    dom = dom_s_dohladom({OKNO: vec(druh="window"), **vonku}, o(12))
    dom.zmen(OKNO, "on")
    dom.cakaj(1800)
    assert povedane(dom) == ([veta] if veta else [])
    assert casy(dom) == ([po] if po else [])


def termostat():
    return vec("heat", izba="kuchyna", hvac_modes=["heat", "off"], min_temp=5, max_temp=30, temperature=21,
               temperature_unit="°C", target_temp_step=0.5, current_temperature=20)


@pytest.mark.parametrize("dalsie, izba, kto", [
    (("kurenie",), "kuchyna", "kurenie"), (("kurenie",), "detska", "dohlad"), ((), "kuchyna", "dohlad")],
    ids=["v_izbe_je_termostat", "izba_bez_termostatu", "kurenie_vypnute"])
def test_o_okne_v_mraze_pise_len_jeden(dalsie, izba, kto):
    dom = dom_s_dohladom({"climate.vzor_hlavica": termostat(), OKNO: vec(druh="window", izba=izba), VONKU: teplomer("-4")},
                         o(12), roly={"pocasie.teplota": VONKU}, dalsie=dalsie, sluzby={
                             "climate.set_temperature": lambda d, e, data: d._zmen(e, d.states(e), {"temperature": data["temperature"]})})
    dom.cakaj(120)
    dom.zmen(OKNO, "on")
    dom.cakaj(2 * 3600)
    (sprava,) = {*napisane(dom), *povedane(dom)}
    assert "otvorené okno" in sprava and sprava.startswith("Vonku mrzne") is (kto == "dohlad")


def test_v_dazdi_pise_o_okne_dohlad_aj_so_zapnutym_kurenim():
    dom = dom_s_dohladom({"climate.vzor_hlavica": termostat(), OKNO: vec(druh="window"), DAZD: vec("on", "moisture"),
                          VONKU: teplomer("8")}, o(12), roly={"pocasie.dazd": DAZD, "pocasie.teplota": VONKU}, dalsie=("kurenie",))
    dom.zmen(OKNO, "on")
    dom.cakaj(600)
    assert napisane(dom) == ["Prší a je otvorené okno v kuchyni."]


def garaz_a_odchod(**stavy):
    dom = dom_s_dohladom({GARAZ: vec("closed", "garage", meno="Garáž"), **stavy}, o(12), dalsie=("odchod",))
    dom.cakaj(60)
    return dom


def o_garazi(dom):
    return [(round(s / 60), d["text"]) for s, kto, d in dom.spravy if kto == "napis" and "Garáž" in d["text"]]


def test_o_garazi_pri_odchode_pise_odchod_a_dohlad_az_po_hodine():
    dom = garaz_a_odchod()
    dom.zmen(GARAZ, "open")
    dom.cakaj(120)
    dom.povedz("RedimoDomovOdchodOdchadzame")
    for e in TELEFONY + [EMA]:
        dom.zmen(e, "not_home")
    dom.cakaj(3 * 3600)
    (prva, od), (druha, dohlad) = o_garazi(dom)
    assert od == "Pri odchode: Otvorené ostalo: Garáž." and dohlad == "Garáž je otvorená vyše hodiny."
    assert 60 <= druha - prva <= 62


def test_o_garazi_pri_samocinnom_odchode_piseme_raz_a_potom_po_hodine():
    dom = garaz_a_odchod()
    dom.zmen(GARAZ, "open")
    for e in TELEFONY + [EMA]:
        dom.zmen(e, "not_home")
    dom.cakaj(3 * 3600)
    (prva, od), (druha, dohlad) = o_garazi(dom)
    assert od.startswith("Dom je prázdny. Otvorené ostalo: Garáž.") and dohlad == "Garáž je otvorená vyše hodiny."
    assert 60 <= druha - prva <= 62


def test_garaz_otvorenu_doma_alebo_az_po_odchode_hlasi_po_stvrthodine():
    dom = garaz_a_odchod()
    dom.zmen(GARAZ, "open")
    dom.cakaj(3600)
    assert [s for _, s in o_garazi(dom)] == ["Garáž je otvorená vyše štvrťhodiny."]
    dom = garaz_a_odchod()
    dom.povedz("RedimoDomovOdchodOdchadzame")
    for e in TELEFONY + [EMA]:
        dom.zmen(e, "not_home")
    dom.cakaj(1800)
    dom.zmen(GARAZ, "open")
    dom.cakaj(1200)
    assert [s for _, s in o_garazi(dom)] == ["Garáž je otvorená vyše štvrťhodiny."]


# --- údržba ------------------------------------------------------------------------------------

def dom_s_udrzbou(stavy, teraz=None, **k):
    return dom_s_dohladom(stavy, teraz or o(16, 50), **k)


def test_jedna_sprava_v_nastavenom_case_o_tom_co_je_nove():
    teraz = o(16, 50)
    dom = dom_s_udrzbou({
        "sensor.vzor_b1": bateria("12", zariadenie="z1", teraz=teraz),
        "sensor.vzor_b2": bateria("80", "Dvere batéria"),
        "sensor.vzor_mobil": bateria("3", "Telefón", zariadenie="tel"),
        "device_tracker.vzor_mobil": vec("home", zariadenie="tel"),
        VODA: vec("off", "moisture", meno="Pivnica", pred=50, teraz=teraz, zariadenie="z2"),
        "sensor.vzor_b3": bateria("80", "Pivnica batéria", pred=50, teraz=teraz, zariadenie="z2"),
        DYM: vec("unavailable", "smoke", meno="Hlásič", pred=30, teraz=teraz),
        "sensor.vzor_t": teplomer("21.5", meno="Spálňa teplota", pred=8 * 24, teraz=teraz)})
    dom.cakaj(540)
    assert dom.spravy == []
    dom.cakaj(60)
    (sprava,) = napisane(dom)
    assert sprava == ("Pozor, dlho sa neozvali snímače vody, dymu alebo plynu: Hlásič, Pivnica. Nemusia vás varovať. "
                      "Skontrolujte ich čo najskôr. Údržba domu. Slabá batéria: Okno (12 %). "
                      "Týždeň bez zmeny, údaj môže byť starý: Spálňa teplota.")
    assert povedane(dom) == []                                # údržba sa len píše
    dom.cakaj(23 * 3600)
    assert len(napisane(dom)) == 1
    dom.cakaj(3600)
    assert napisane(dom)[1] == "Údržba domu. Vyše dňa bez nového údaja: Okno, Dvere."


def test_bez_noveho_nalezu_dalsi_den_mlci_a_vyrieseny_sa_vie_vratit():
    dom = dom_s_udrzbou({"sensor.vzor_b1": bateria("12")}, o(17))
    dom.cakaj(900)
    assert len(napisane(dom)) == 1
    for stav in ("16", "14", "unavailable", "14"):            # kolísanie ani výpadok nie sú nový nález
        dom.zmen("sensor.vzor_b1", stav)
        dom.cakaj(1800)
    dom.teraz = o(16, 59, 15)
    dom.cakaj(120)
    assert len(napisane(dom)) == 1
    dom.zmen("sensor.vzor_b1", "100")
    dom.cakaj(1800)
    dom.zmen("sensor.vzor_b1", "9")
    dom.teraz = o(16, 59, 16)
    dom.cakaj(120)
    assert napisane(dom)[1] == "Údržba domu. Slabá batéria: Okno (9 %)."


def test_zmeskanu_spravu_dobehne_a_nulu_na_chvilu_neveri():
    teraz = o(19)
    dom = dom_s_udrzbou({"sensor.vzor_b1": bateria("0", pred=0, teraz=teraz), "sensor.vzor_b2": bateria("1", "Pivnica", pred=2,
                         teraz=teraz), "binary_sensor.vzor_b3": vec("on", "battery", meno="Zvonček battery")}, teraz)
    dom.cakaj(900)
    assert napisane(dom) == ["Údržba domu. Slabá batéria: Pivnica (1 %), Zvonček."]


def test_ozvat_sa_moze_hociktora_cast_zariadenia():
    teraz = o(17)
    stavy = {VODA: vec("off", "moisture", meno="Pivnica", pred=200, teraz=teraz, zariadenie="z1"),
             "sensor.vzor_signal": vec("90", pred=1, teraz=teraz, zariadenie="z1")}
    dom = dom_s_udrzbou(stavy, teraz)
    dom.cakaj(900)
    assert dom.spravy == []


def test_zariadenie_bez_baterie_smie_dni_mlcat_ale_vypadok_ohlasi():
    """Snímač zo siete hlási len zmenu: suchá pivnica sa mesiac nezmení a nič jej nie je."""
    dom = dom_s_udrzbou({VODA: vec("off", "moisture", meno="Pivnica", pred=700, teraz=o(16), zariadenie="z1")}, o(16))
    dom.cakaj(2 * 3600)
    assert dom.spravy == [] and "Nevidím" not in dom.povedz(STAV)
    dom.zmen(VODA, "unavailable")
    dom.cakaj(48 * 3600)
    assert napisane(dom) == [NEOZVAL_SA.format("Pivnica")]


def test_zaciatok_vypadku_prezije_restart():
    dom = dom_s_udrzbou({VODA: vec("unavailable", "moisture", meno="Pivnica", pred=0, teraz=o(10), zariadenie="z1")}, o(10))
    dom.cakaj(900)
    dom.teraz = o(20)
    dom.stavy[PAMAT]["atributy"]["udrzba_den"] = "2026-01-14"
    restart(dom)                                              # čas zmeny je po reštarte čerstvý
    dom.teraz = o(16, 59, 15)
    dom.cakaj(120)
    assert napisane(dom) == [NEOZVAL_SA.format("Pivnica")]


@pytest.mark.parametrize("druh, izba_s, hranica, veta", [
    ("window", {}, 7 * 24, "Údržba domu. Vyše týždňa bez nového údaja: Vec."),
    ("door", {}, 7 * 24, "Údržba domu. Vyše týždňa bez nového údaja: Vec."),
    ("motion", {}, 7 * 24, "Údržba domu. Vyše týždňa bez nového údaja: Vec."),
    ("window", {"teplota": True}, 24, "Údržba domu. Vyše dňa bez nového údaja: Vec."),
    ("window", {"posiela": True}, 24, "Údržba domu. Vyše dňa bez nového údaja: Vec."),
    ("moisture", {}, 48, None), ("smoke", {"posiela": True}, 48, None), ("gas", {"teplota": True}, 48, None)],
    ids=["okno", "dvere", "pohyb", "okno_s_teplotou", "okno_posiela_bateriu", "voda", "dym", "plyn"])
def test_hranica_ticha_podla_druhu_snimaca(druh, izba_s, hranica, veta):
    def snimac(pred):
        """Všetko na zariadení naposledy ozvané pred toľkými hodinami; kto batériu posiela, poslal ju aj po zmene okna."""
        cas = o(17) - timedelta(hours=pred)
        s = {OKNO: {**vec("off", druh, meno="Vec", zariadenie="z"), "zmenene": cas},
             "sensor.vzor_b": {**bateria("80", "Vec batéria", zariadenie="z"), "zmenene": cas}}
        if izba_s.get("posiela"):
            s[OKNO]["zmenene"] = s["sensor.vzor_b"]["zmenene"] = cas - timedelta(days=20)
            s["sensor.vzor_b"]["ohlasene"] = cas
        if izba_s.get("teplota"):
            s["sensor.vzor_t"] = {**teplomer("20", meno="Vec teplota", zariadenie="z"), "zmenene": cas}
        roly = {} if druh in ("window", "moisture", "smoke", "gas") else {"dvere.vchod": (OKNO,)}
        dom = dom_s_udrzbou(s, o(17), roly=roly)
        dom.cakaj(900)
        return napisane(dom), dom.povedz(STAV)
    assert snimac(hranica - 1)[0] == [] and "Nevidím na" not in snimac(hranica - 1)[1]
    sprava, stav = snimac(hranica + 1)
    assert sprava == [veta or NEOZVAL_SA.format("Vec")] and "Nevidím na: Vec." in stav


def test_naliehava_veta_po_tykani():
    profil = vzor()
    profil = uprav(profil, asistentka=uprav(profil.asistentka, oslovovanie="tykanie"))
    dom = dom_s_udrzbou({VODA: vec("unavailable", "moisture", meno="Pivnica", pred=30, teraz=o(17))}, o(17), profil=profil)
    dom.cakaj(900)
    assert napisane(dom)[0].endswith("Pivnica. Nemusí ťa varovať. Skontroluj ho čo najskôr.")


# Tristo zariadení, každé s batériou a snímačom alebo teplomerom, tak ako v najväčšej domácnosti.
def velky_dom(ako, teraz):
    druhy = ["temperature", "window", "motion", "moisture", "smoke", "door"]
    pred, stav = {"zdrave": (1, None), "nedostupne": (400, "unavailable"), "mlcia": (400, None)}[ako]
    stavy = {}
    for i in range(300):
        druh, spolu = druhy[i % 6], {"zariadenie": f"zariadenie_{i}", "pred": pred, "teraz": teraz, "izba": "obyvacka"}
        e = f"{'sensor' if druh == 'temperature' else 'binary_sensor'}.vzor_snimac_s_dlhym_menom_{i}"
        stavy[e] = vec(stav or ("21" if druh == "temperature" else "off"), druh, meno=f"Snímač číslo {i}", **spolu)
        stavy[f"sensor.vzor_snimac_s_dlhym_menom_{i}_bateria"] = bateria(stav or "80", f"Snímač číslo {i} batéria", **spolu)
    return stavy


@pytest.mark.parametrize("ako", ["zdrave", "nedostupne", "mlcia"])
def test_pamat_ostane_mala_aj_pri_tristo_zariadeniach(ako):
    teraz = o(16, 45)
    stavy = velky_dom(ako, teraz)
    dom = dom_s_udrzbou(stavy, teraz)
    # Staršie vydanie si pamätalo každé zariadenie. Čo je v poriadku, sa má zabudnúť.
    stara = {e: [int(teraz.timestamp()) - 3600, True] for e in stavy}
    dom.stavy[PAMAT] = {"stav": "x", "zmenene": teraz, "atributy": {"videne": stara if ako == "zdrave" else {}}}
    dom.cakaj(1800)
    pamat = dom.stavy[PAMAT]["atributy"]
    assert len(json.dumps(pamat, ensure_ascii=False).encode()) < 8000
    if ako == "zdrave":
        assert not pamat["videne"] and not pamat["hodnoty"] and napisane(dom) == []
        return
    (sprava,) = napisane(dom)
    assert sprava.startswith("Pozor, dlho sa neozvali snímače vody, dymu alebo plynu: ") and "a ďalšie, spolu 100." in sprava
    assert len(sprava) < 1500
    dom.teraz = o(16, 59, 15)                                 # na druhý deň o tom istom mlčí
    dom.cakaj(120)
    assert len(napisane(dom)) == 1


@pytest.mark.parametrize("mraz, ticho", [(True, False), (False, True)])
def test_hlavicu_nehlasi_druhykrat_ale_jej_bateriu_ano(mraz, ticho):
    teraz = o(17)
    stavy = {"climate.vzor_h": vec("unavailable", zariadenie="h"),
             "sensor.vzor_hb": bateria("unavailable", "Hlavica batéria", zariadenie="h", pred=30, teraz=teraz),
             "sensor.vzor_ht": teplomer("20", meno="Hlavica teplota", zariadenie="h", pred=200, teraz=teraz),
             "sensor.vzor_ob": bateria("5", "Kúrenie batéria", zariadenie="h2"),
             "climate.vzor_h2": vec("heat", zariadenie="h2")}
    dom = dom_s_udrzbou(stavy, teraz, mraz=mraz)
    dom.stavy[PAMAT]["atributy"]["videne"] = {"sensor.vzor_hb": [int(teraz.timestamp()) - 100000, True]}
    dom.cakaj(900)
    (sprava,) = napisane(dom)
    assert "Kúrenie (5 %)" in sprava and ("Vyše dňa bez nového údaja: Hlavica." in sprava) is ticho
    assert "Hlavica teplota" not in sprava                    # že mlčí celá hlavica, stačí povedať raz


def test_dlhy_zoznam_dopovie_na_druhy_den():
    dom = dom_s_udrzbou({f"sensor.vzor_b{i:02}": bateria("5", f"Snímač {i:02}") for i in range(10)}, o(17))
    dom.cakaj(900)
    assert napisane(dom)[0].count("(5 %)") == 8 and "a ďalšie" in napisane(dom)[0]
    dom.teraz = o(16, 59, 15)
    for i in range(10):                                        # medzitým sa všetky ozvali
        dom.stavy[f"sensor.vzor_b{i:02}"]["zmenene"] = dom.teraz
    dom.cakaj(120)
    assert napisane(dom)[1] == "Údržba domu. Slabá batéria: Snímač 08 (5 %), Snímač 09 (5 %)."


def test_zmena_casu_posle_udrzbu_o_miestnom_case():
    zona = ZoneInfo("Europe/Bratislava")
    for den in ("2026-10-25", "2027-03-28"):
        teraz = datetime.fromisoformat(f"{den} 16:50").replace(tzinfo=zona)
        dom = dom_s_udrzbou({"sensor.vzor_b1": bateria("5")}, teraz)
        dom.cakaj(540)
        assert dom.spravy == []
        dom.cakaj(120)
        assert len(napisane(dom)) == 1


def test_poplach_cez_polnoc():
    dom = dom_s_dohladom({VODA: vec(druh="moisture")}, datetime(2026, 1, 14, 23, 50, tzinfo=timezone.utc))
    dom.zmen(VODA, "on")
    dom.cakaj(2 * 3600)
    assert casy(dom) == [300 * i for i in range(12)]


# --- stav domu ---------------------------------------------------------------------------------

def vsetky_snimace():
    return {VODA: vec(druh="moisture", meno="Voda"), DYM: vec(druh="smoke", meno="Dym"), PLYN: vec(druh="gas", meno="Plyn"),
            CO: vec(druh="carbon_monoxide", meno="Uhlík"), MRAZAK: teplomer("-18", meno="Mraznička")}


def stav_domu(stavy, **roly):
    dom = dom_s_dohladom(stavy, o(12), roly={"chladenie.mraznicka": (MRAZAK,), **roly})
    return dom, dom.povedz(STAV)


def test_v_poriadku_len_ked_vidi_na_vsetko():
    dom, veta = stav_domu(vsetky_snimace())
    assert veta == "V tom, čo strážim, je všetko v poriadku."
    assert dom.spusti("redimo_domov_dohlad_stav") == {"ok": True, "veta": veta}
    assert dom.spravy == []


@pytest.mark.parametrize("zle", [None, vec("unavailable", "smoke", meno="Dym"), vec("unknown", "smoke", meno="Dym"),
                                 vec("off", "smoke", meno="Dym", pred=50, teraz=o(12), zariadenie="z1")])
def test_na_co_nevidi_prizna(zle):
    stavy = vsetky_snimace()
    stavy[DYM] = zle or stavy[DYM]
    stavy["sensor.vzor_db"] = bateria("80", "Dym batéria", pred=50, teraz=o(12), zariadenie="z1")
    roly = {} if zle else {"dvere.vchod": ("binary_sensor.vzor_zmizol",)}
    dom, veta = stav_domu(stavy, **roly)
    meno = "Dym" if zle else "binary_sensor.vzor_zmizol"
    assert veta.startswith(f"Neviem to povedať o všetkom. Nevidím na: {meno}.") and "v poriadku" not in veta
    assert dom.spusti("redimo_domov_dohlad_stav")["ok"] is False


def test_co_nestrazi_povie_a_bez_snimacov_netvrdi_nic():
    dom = dom_s_dohladom({VODA: vec(druh="moisture")}, o(12))
    assert dom.povedz(STAV) == ("V tom, čo strážim, je všetko v poriadku. "
                                "Nemám snímač na dym, plyn, oxid uhoľnatý a mrazničku, to nestrážim.")
    assert dom_s_dohladom(teraz=o(12)).povedz(STAV).startswith("Neviem to povedať, nemám tu žiadny snímač")


def test_co_je_zle_vymenuje():
    stavy = {**vsetky_snimace(), VODA: vec("on", "moisture"), MRAZAK: teplomer("-2", meno="Mraznička"),
             OKNO: vec("on", "window"), GARAZ: vec("open", "garage"), "sensor.vzor_b": bateria("7", "Zvonček batéria")}
    dom, veta = stav_domu(stavy)
    assert veta == ("Pozor, voda na zemi v kuchyni. Mraznička je príliš teplá, ukazuje mínus dva stupne. Garáž je otvorená. "
                    "Otvorené okno: v kuchyni. Slabú batériu má: Zvonček.")


def test_stojaci_teplomer_nie_je_v_poriadku():
    dom = dom_s_dohladom({**vsetky_snimace(), "sensor.vzor_t": teplomer("21", meno="Izba", pred=200, teraz=o(12))}, o(12),
                         roly={"chladenie.mraznicka": (MRAZAK,)})
    dom.cakaj(900)
    assert "Nevidím na: Izba (údaj sa týždeň nezmenil)." in dom.povedz(STAV)


# --- modul -------------------------------------------------------------------------------------

def test_stisit_poplach_smie_len_clovek():
    modul = p.nacitane()["dohlad"]
    assert modul.pre_ai == ("script.redimo_domov_dohlad_stav",)


def test_navod_ma_vetu_od_pravnika():
    navod = (km.MODULY / "dohlad" / "NAVOD.md").read_text("utf-8")
    assert ("Modul dohľadu je len doplnkové upozornenie. Nie je to certifikovaný hlásič dymu, plynu ani oxidu uhoľnatého a "
            "nenahrádza ho. Môže zlyhať, napríklad pri výpadku elektriny, siete alebo snímača. Samostatné hlásiče majte "
            "nainštalované a funkčné vždy.") in navod.split("## ")[0]
