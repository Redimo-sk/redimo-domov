"""Modul kamery v tejto verzii: o ľuďoch nič nezaznamená, neoznámi, neodfotí ani nezodpovie, nikomu, ani správcovi. Ostáva len
správa, že kamera nedáva obraz, bez jej mena, a prepis snímok, ktoré na disku ostali z predošlej verzie."""
import asyncio
import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import km
from triedenie import Dom as Triedenie

PASMO = ZoneInfo("Europe/Bratislava")
NOC, DEN = datetime(2026, 1, 14, 23, 30, tzinfo=PASMO), datetime(2026, 1, 14, 14, 0, tzinfo=PASMO)
DVOR, BRANA, DVERE = "binary_sensor.vzor_dvor_osoba", "binary_sensor.vzor_brana_osoba", "binary_sensor.vzor_vchod"
KAM_DVOR, KAM_BRANA = "camera.vzor_dvor", "camera.vzor_brana"
JANA, PETER, EMA = (f"device_tracker.vzor_{x}" for x in ("jana", "peter", "ema"))
T_JANA, T_PETER, T_EMA, T_HOST = "notify.vzor_jana", "notify.mobile_app_telefon_peter", "notify.vzor_ema", "notify.vzor_host"
PAMAT, STARA = "sensor.redimo_domov_kamery_vypadok", "sensor.redimo_domov_kamery"
NAHLAS = "input_boolean.redimo_domov_kamery_nahlas_noc"          # voľba z predošlej verzie, v profile domu ostáva
PRIECINOK, PRAZDNY = "/media/redimo_domov/kamery/", "znak Home Assistanta"
VYPNUTE = "Upozornenia a snímky z kamier sú v tejto verzii vypnuté."
JEDNA = "Jedna z kamier vyše hodiny nedáva obraz. Ktorá to je, uvidí správca v Home Assistante."
NIEKTORE = "Niektoré kamery vyše hodiny nedávajú obraz. Ktoré to sú, uvidí správca v Home Assistante."
SUBORY = {PRIECINOK + f"vzor_{k}_{d}.jpg" for k in ("dvor", "brana") for d in ("osoba", "ziadost")}


def profil(roly=None, telefony=(T_JANA, T_PETER, T_EMA), osoby=()):
    """Vzorová domácnosť s dvorom, dvomi kamerami, snímačmi osôb, dverami a telefónom každého člena, tak ako v predošlej verzii."""
    d = p.vzor()
    dvor = p.uprav(d.miestnosti[2], id="dvor", nazov="Dvor", kde="na dvore", kam="do dvora", oblast_ha="vzor_dvor")
    ludia = tuple(p.uprav(o, pritomnost=t) for o, t in zip(d.osoby, (JANA, PETER, EMA))) + tuple(osoby)
    zaklad = {"kamery.zoznam": (KAM_DVOR, KAM_BRANA), "kamery.osoba_dvor": (DVOR,), "kamery.osoby": (BRANA,),
              "dvere.vchod": (DVERE,), "oznamenia.telefony": telefony}
    zaklad.update(roly or {})
    return p.uprav(d, miestnosti=(*d.miestnosti, dvor), osoby=ludia, roly={k: v for k, v in zaklad.items() if v},
                   moduly={**d.moduly, "kamery": True})


def s_hostom():
    """Profil aj s hosťom, ktorý má telefón v oznámeniach, a stavy jeho telefónu."""
    host = p.uprav(p.vzor().osoby[1], id="hosto", rola="host", pritomnost="device_tracker.vzor_host")
    d = profil(telefony=(T_JANA, T_PETER, T_EMA, T_HOST), osoby=(host,))
    return d, {"notify__vzor_host": vec("unknown", zariadenie="Telefón hosťa"),
               "device_tracker__vzor_host": vec("home", zariadenie="Telefón hosťa"),
               "person__vzor_host": vec("home", user_id="ucet-host", device_trackers=["device_tracker.vzor_host"])}


def vec(stav, meno=None, zariadenie=None, oblast=None, **atributy):
    atributy.update({"friendly_name": meno} if meno else {})
    return {"stav": stav, "zariadenie": zariadenie, "oblast": oblast, "atributy": atributy}


class Dom(p.Dom):
    """Dopĺňa súbory so snímkami, odpoveď Home Assistanta na vlastnej adrese a telefóny: čo naozaj dostanú."""

    def __init__(self, teraz=NOC, *, d=None, ucet=None, **stavy):
        self.subory, self.adresa, self.telefony = {}, 200, []
        zaklad = {
            **{t: vec("home", zariadenie=z) for t, z in ((JANA, "Telefón Jana"), (PETER, "Telefón Peter"), (EMA, "Telefón Ema"))},
            T_JANA: vec("unknown", zariadenie="Telefón Jana"), T_EMA: vec("unknown", zariadenie="Telefón Ema"),
            **{f"person.vzor_{m}": vec("home", user_id=f"ucet-{m}", device_trackers=[t])
               for m, t in (("jana", JANA), ("peter", PETER), ("ema", EMA))},
            KAM_DVOR: vec("idle", "Dvor", "Kamera na dvore"), KAM_BRANA: vec("streaming", "Kamera Brána", "Kamera pri bráne"),
            DVOR: vec("off", "Dvor osoba", "Kamera na dvore"), BRANA: vec("off", "Brána osoba", "Kamera pri bráne"),
            "image.redimo_domov_kamery_prazdny_obrazok": "2026-01-14T00:00:00", DVERE: "off",
            "assist_satellite.vzor_obyvacka": "idle",
            "input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00"}
        zaklad.update({k.replace("__", "."): v for k, v in stavy.items()})
        sluzby = {"image.snapshot": lambda dom, e, data: self.subory.update({data["filename"]: PRAZDNY}),
                  "camera.snapshot": lambda dom, e, data: self.subory.update({data["filename"]: (e, self.teraz)})}
        super().__init__(d or profil(), zaklad, teraz, moduly=("hlas", "kamery"), sluzby=sluzby)
        self.ucet = ucet

    def _akcia(self, k, premenne):
        if k["action"] == "rest_command.redimo_domov_kamery_dostupnost":
            premenne[k["response_variable"]] = {"status": self.adresa}
            return
        yield from super()._akcia(k, premenne)

    def _sluzba(self, sluzba, entity, data):
        super()._sluzba(sluzba, entity, data)
        if sluzba.startswith(("notify.", "persistent_notification.")):
            for kam in entity or [sluzba]:
                self.telefony.append((kam, data["message"], data.get("data", {}).get("image", "")))

    def restart(self, sekund=60):
        """Home Assistant chvíľu nebeží: behy zmiznú, pamäť ostane a všetky zmeny stavov sú čerstvé."""
        self._behy, self._planovane, self._drzi = [], [], {}
        self.teraz += timedelta(seconds=sekund)
        for s in self.stavy.values():
            s["zmenene"] = self.teraz
        self.start()

    def nasadenie(self):
        """Aktualizácia práve načítala nové automatizácie."""
        self._udalost("automation_reloaded", {})
        self.cakaj(1)

    def spravy(self):
        return [t for _, t, _ in self.telefony]


def balik(d=None):
    return p.vypln(d or profil(), "kamery")[0]


# --- súpis ciest --------------------------------------------------------------------------------

# Všetko, čo modul zavolá, pošle, zapíše do pamäte alebo povie: (kde, čo) → čo to nesie; kto to môže dostať. O ľuďoch nič.
SUPIS = {
    ("automatizácia redimo_domov_kamery_vypadok", "script.redimo_domov_napis"):
        "jedna alebo niektoré kamery nedávajú obraz, bez mena a miesta; všetky telefóny, bez nich aplikácia",
    ("automatizácia redimo_domov_kamery_vypadok", "event redimo_domov_kamery_zapis"): "odkedy kamera nedáva obraz; pamäť výpadku",
    ("automatizácia redimo_domov_kamery_upratanie", "script.redimo_domov_kamery_prepis"): "meno starého súboru; skript prepisu",
    ("skript redimo_domov_kamery_prepis", "rest_command.redimo_domov_kamery_dostupnost"): "nič, číta vlastnú adresu; nikto",
    ("skript redimo_domov_kamery_prepis", "image.snapshot"): "prázdny obrázok do starého súboru; nikto, len súbor",
    ("skript redimo_domov_kamery_prepis", "event redimo_domov_kamery_zapis"): "ktorý súbor je prepísaný; pamäť výpadku",
    ("pamäť sensor.redimo_domov_kamery_vypadok", "vypadok"): "kamera, odkedy nedáva obraz a kedy sa písalo; Home Assistant",
    ("pamäť sensor.redimo_domov_kamery_vypadok", "prepisane"): "súbor a kedy ho prepísal prázdny obrázok; Home Assistant",
    ("šablóna image redimo_domov_kamery_prazdny_obrazok", "obrázok"): "znak Home Assistanta; Home Assistant",
    ("rest_command redimo_domov_kamery_dostupnost", "služba"): "nič; skript prepisu",
    ("zámer RedimoDomovKameryKto", "odpoveď"): "pevná veta, že je to vypnuté; ten, kto sa pýta",
    ("zámer RedimoDomovKameryPosli", "odpoveď"): "pevná veta, že je to vypnuté; ten, kto sa pýta",
}


def kroky(x):
    """Povely a udalosti v krokoch, aj vnorené."""
    if isinstance(x, dict):
        yield from [x] if "action" in x or "event" in x else []
    for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
        yield from kroky(v)


def cesty(balik, pre_ai):
    """Strojový súpis: každý povel a udalosť, každý atribút pamäte, každá entita a pomocník balíka, odpoveď zámeru a skript pre AI."""
    najdene = {("AI", s) for s in pre_ai}
    casti = [(f"automatizácia {a['id']}", a["actions"]) for a in balik.get("automation", [])]
    casti += [(f"skript {m}", s["sequence"]) for m, s in balik.get("script", {}).items()]
    casti += [(f"zámer {m}", z.get("action", [])) for m, z in balik.get("intent_script", {}).items()]
    for kde, telo in casti:
        for k in kroky(telo):
            volanie = "event " + str(k["event"]) if "event" in k else k["action"]
            if volanie == "script.turn_on":
                volanie = k["target"]["entity_id"]
            najdene.add((kde, str(volanie)))
    najdene |= {(f"zámer {m}", "odpoveď") for m, z in balik.get("intent_script", {}).items() if "speech" in z}
    for blok in balik.get("template", []):
        for druh, entity in blok.items():
            if druh in ("triggers", "conditions", "actions", "variables"):
                continue
            for e in entity:
                if druh in ("sensor", "binary_sensor"):
                    najdene |= {(f"pamäť {druh}.{p.slugify(e['name'])}", a) for a in e.get("attributes") or {"stav": 1}}
                else:
                    najdene.add((f"šablóna {druh} {e['unique_id']}", "obrázok" if druh == "image" else druh))
    for domena, cast in balik.items():
        if domena not in ("automation", "script", "intent_script", "template"):
            najdene |= {(f"{domena} {m}", "služba" if domena == "rest_command" else "pomocník") for m in cast}
    return najdene


def test_balik_so_snimacmi_osob_v_rolach_nema_cestu_o_ludoch():
    """Nová cesta, ktorou z modulu niečo odíde, zaznie alebo sa zapíše, musí prísť do súpisu. Snímače osôb a dvere sú v rolách."""
    d = profil()
    b = balik(d)
    najdene = cesty(b, p.nacitane()["kamery"].pre_ai)
    assert najdene == set(SUPIS), sorted(najdene ^ set(SUPIS))
    text = json.dumps(b, ensure_ascii=False)
    # Snímač osoby, dvere, ľudia, telefóny, prihlásený účet ani fotenie kamery v balíku nie sú.
    for e in (DVOR, BRANA, DVERE, *(o.pritomnost for o in d.osoby)):
        assert e not in text, e
    assert not re.search(r"binary_sensor\.|person\.|device_tracker\.|notify\.|camera\.snapshot|user_id|context|osoby|sukromne"
                         r"|redimo_domov_povedz|len_nahlas|nahlas_noc", text)
    napis = [k for k in kroky(b["automation"]) if (k.get("target") or {}).get("entity_id") == "script.redimo_domov_napis"]
    assert [set(k["data"]["variables"]) for k in napis] == [{"text"}]
    assert not [k for k in kroky(b) if "obrazok" in str(k.get("data"))]


def test_ai_od_kamier_nedostane_nic_a_strazca_skryva_snimace():
    modul = p.nacitane()["kamery"]
    assert modul.pre_ai == () and modul.nastavenia == ()
    urcene = profil().urcene_zariadenia()
    assert urcene[DVOR] == urcene[BRANA] == "kamery"                  # roly ostali v profile, strážca ich drží ďalej
    assert not km.otazky(modul, profil())                             # starý profil sa nasadí bez zásahu


def test_kameru_modul_neovlada_ani_nefoti():
    b, vety = p.vypln(profil(), "kamery")
    sluzby = [(a["action"], a.get("target") or {}, a.get("data") or {}) for a in kroky(b) if "action" in a]
    ovlada = {s for s, _, _ in sluzby if s.partition(".")[0] in ("camera", "switch", "homeassistant", "image")}
    assert ovlada == {"image.snapshot"}
    assert [(t, u) for s, t, u in sluzby if s == "image.snapshot"] == [
        ({"entity_id": "image.redimo_domov_kamery_prazdny_obrazok"}, {"filename": PRIECINOK + "{{ subor }}"})]
    assert not [s for z in vety["intents"].values() for x in z["data"] for s in x["sentences"] if "vypni" in s or "zapni" in s]
    # Tak to vidí strážca: kamera aj skript modulu sú citlivé, hlas ich nedostane.
    skripty = {f"script.{k}": v for m in ("hlas", "kamery") for k, v in p.vypln(profil(), m)[0]["script"].items()}
    stavy = [{"entity_id": e, "attributes": {"friendly_name": (skripty.get(e) or {}).get("alias", "Dvor")}}
             for e in (KAM_DVOR, *skripty)]
    dom = Triedenie([], {}, [], stavy, {}, skripty)
    assert dom.druhy[KAM_DVOR] == {"kamery": True}
    assert all(dom.druhy[s].get("kamery") for s in skripty if s.startswith("script.redimo_domov_kamery_"))
    assert all("action" not in z for z in b["intent_script"].values())


# --- osoba na snímači ---------------------------------------------------------------------------

@pytest.mark.parametrize("nahlas", ["off", "on"], ids=["volba-vypnuta", "stara-volba-zapnuta"])
def test_osoba_v_noci_nic_nespusti_ani_so_starou_volbou(nahlas):
    """Dom s osobou na oboch snímačoch a otvorenými dverami robí to isté ako dom bez nej: nič neodíde a nič nezaznie."""
    def dej(s_osobou):
        d, stavy = s_hostom()
        h = Dom(NOC, d=d, **stavy, **{NAHLAS.replace(".", "__"): nahlas})
        h.start()
        if s_osobou:
            h.zmen(DVERE, "on")
            h.zmen(DVERE, "off")
            for s in (DVOR, BRANA):
                h.zmen(s, "on")
        h.cakaj(20 * 60)
        if s_osobou:
            for s in (DVOR, BRANA):
                h.zmen(s, "off")
            h.zmen(DVOR, "on")
        h.cakaj(20 * 60)
        return h
    s, bez = dej(True), dej(False)
    # Čo robí pri štarte modul hlas, robí v oboch domoch rovnako. Osoba k tomu nepridá ani jeden povel, správu či hlásenie.
    assert s.volania == bez.volania and s.poslane == bez.poslane and s.telefony == bez.telefony and s.chyby == bez.chyby
    assert not s.telefony and not s.sluzby_volane("camera.snapshot")
    assert all(set(d) == {"prepisane"} for _, e, d in s.volania if e == "event.redimo_domov_kamery_zapis")
    assert set(s.stavy[PAMAT]["atributy"]) == {"vypadok", "prepisane"} and STARA not in s.stavy
    assert "binary_sensor" not in str(s.stavy[PAMAT]["atributy"])


# --- vety ---------------------------------------------------------------------------------------

def vzorky():
    return [v for v in json.loads((p.nacitane()["kamery"].cesta / "vzorky.json").read_text("utf-8")) if v["zamer"]]


@pytest.mark.parametrize("osoba", ["off", "on"], ids=["nikto-vonku", "niekto-vonku"])
def test_kazda_veta_da_kazdemu_tu_istu_odpoved(osoba):
    """Správca, dospelý, dieťa, hosť, cudzí účet aj hlasová jednotka počujú to isté a nič sa pritom nestane."""
    d, stavy = s_hostom()
    h = Dom(DEN, d=d, **stavy, **{DVOR.replace(".", "__"): osoba})
    pred = len(h.volania), len(h.poslane)
    odpovede = set()
    for ucet in ("ucet-jana", "ucet-peter", "ucet-ema", "ucet-host", "ucet-cudzi", None):
        h.ucet = ucet
        odpovede |= {(v["veta"], h.povedz(v["zamer"], **v.get("hodnoty", {}))) for v in vzorky()}
    assert {o for _, o in odpovede} == {VYPNUTE} and len(odpovede) == len(vzorky())
    assert (len(h.volania), len(h.poslane)) == pred and not h.telefony


# --- výpadok kamery -----------------------------------------------------------------------------

def test_vypadnuta_kamera_sa_ohlasi_raz_a_vynechana_nikdy():
    h = Dom(DEN, d=profil({"kamery.nehlasit": (KAM_BRANA,)}))
    h.zmen(KAM_DVOR, "unavailable")
    h.zmen(KAM_BRANA, "unavailable")
    h.cakaj(59 * 60)
    assert not h.telefony
    h.restart()                                                          # po reštarte sa hodina neráta odznova
    h.cakaj(15 * 60)
    assert h.spravy() == [JEDNA] * 3
    h.cakaj(48 * 3600)
    assert len(h.spravy()) == 3
    h.zmen(KAM_DVOR, "idle")
    h.cakaj(20 * 60)
    h.zmen(KAM_DVOR, "unavailable")
    h.cakaj(80 * 60)
    assert len(h.spravy()) == 6


def test_dve_kamery_naraz_su_jedna_sprava_a_preblikavajuca_najviac_raz_za_den():
    h = Dom(DEN)
    h.zmen(KAM_DVOR, "unavailable")
    h.zmen(KAM_BRANA, "unavailable")
    for _ in range(6):
        h.cakaj(80 * 60)
        h.zmen(KAM_DVOR, "idle")
        h.cakaj(15 * 60)
        h.zmen(KAM_DVOR, "unavailable")
    assert h.spravy() == [NIEKTORE] * 3


def test_vypadok_dostane_kazdy_aj_host_a_bez_mena_kamery():
    d, stavy = s_hostom()
    h = Dom(DEN, d=d, **stavy)
    h.zmen(KAM_BRANA, "unavailable")
    h.cakaj(70 * 60)
    assert {k for k, *_ in h.telefony} == {T_JANA, T_PETER, T_EMA, T_HOST} and h.spravy() == [JEDNA] * 4
    assert not [o for _, _, o in h.telefony if o] and not re.search(r"Brán|Dvor|camera\.|brana|dvor", " ".join(h.spravy()))


def test_vypadok_ktory_neodisiel_sa_skusi_znova_a_pride_raz():
    h = Dom(DEN)
    h.spadne = frozenset({("script.redimo_domov_napis", None)})
    h.zmen(KAM_DVOR, "unavailable")
    h.cakaj(80 * 60)
    assert not h.telefony
    h.spadne = frozenset()
    h.cakaj(11 * 60)
    assert h.spravy() == [JEDNA] * 3
    h.cakaj(30 * 60)
    assert len(h.telefony) == 3


# --- staré snímky -------------------------------------------------------------------------------

def so_starymi_snimkami(**k):
    """Dom po aktualizácii zo staršej verzie: snímky na disku, aj jedna len hodinu stará."""
    h = Dom(DEN, **k)
    for s in SUBORY:
        h.subory[s] = (KAM_DVOR if "dvor" in s else KAM_BRANA, DEN - timedelta(days=3))
    h.subory[PRIECINOK + "vzor_dvor_osoba.jpg"] = (KAM_DVOR, DEN - timedelta(hours=1))
    return h


def test_stare_snimky_sa_po_aktualizacii_hned_prepisu_a_potom_uz_nie():
    h = so_starymi_snimkami()
    h.nasadenie()
    assert h.subory == dict.fromkeys(SUBORY, PRAZDNY) and len(h.sluzby_volane("image.snapshot")) == 4
    assert set(h.stavy[PAMAT]["atributy"]["prepisane"]) == {s.rpartition("/")[2] for s in SUBORY}
    h.cakaj(24 * 3600)
    h.restart(3600)
    h.cakaj(60)
    assert len(h.sluzby_volane("image.snapshot")) == 4                   # prázdny súbor sa neprepisuje stále dokola
    assert not h.sluzby_volane("camera.snapshot") and not h.telefony


def test_neprepisana_snimka_sa_neoznaci_a_skusi_sa_znova():
    h = so_starymi_snimkami()
    h.adresa = 502
    h.nasadenie()
    assert PRAZDNY not in h.subory.values() and not h.stavy.get(PAMAT, {"atributy": {}})["atributy"].get("prepisane")
    h.adresa = 200
    h.cakaj(30 * 60)
    assert set(h.subory.values()) == {PRAZDNY}


def test_jeden_subor_ktory_sa_neda_prepisat_nenecha_ostatne_snimky():
    def prepis(h, e, data):
        if data["filename"].endswith("vzor_dvor_osoba.jpg"):            # prvý v zozname
            raise p.ChybaSkriptu("súbor sa nedá zapísať")
        h.subory[data["filename"]] = PRAZDNY
    h = so_starymi_snimkami()
    h.sluzby["image.snapshot"] = prepis
    h.nasadenie()
    assert {s.rpartition("/")[2] for s, o in h.subory.items() if o != PRAZDNY} == {"vzor_dvor_osoba.jpg"}
    h.cakaj(30 * 60)
    assert len(h.sluzby_volane("image.snapshot")) == 5                   # skúša znova len ten jeden


# --- starý pomocný snímač -----------------------------------------------------------------------

def test_stare_casy_osob_neostanu_ani_po_obnove_stavu():
    """Home Assistant obnoví starý snímač aj so záznamom a stará udalosť prinesie časy osôb. Nová pamäť z nich nič nevezme."""
    stary = vec("2026-01-14T13:00:00", "Redimo Domov kamery", sleduje=1, dvere=2, navstevy={DVOR: [[3, 4]]}, hlasene={"dvor": 5},
                snimky={"vzor_dvor_osoba.jpg": 6}, hotove={"vzor_dvor_osoba.jpg": 6})
    h = so_starymi_snimkami(**{STARA.replace(".", "__"): stary})
    h._udalost("redimo_domov_kamery_zapis", {k: stary["atributy"][k] for k in ("sleduje", "dvere", "navstevy", "hlasene", "snimky")})
    h.nasadenie()
    h.zmen(KAM_DVOR, "unavailable")
    h.cakaj(70 * 60)
    assert set(h.stavy[PAMAT]["atributy"]) == {"vypadok", "prepisane"} and h.spravy() == [JEDNA] * 3
    assert "binary_sensor" not in str(h.stavy[PAMAT]["atributy"]) and set(h.subory.values()) == {PRAZDNY}
    b = balik()
    assert not re.search(r"sensor\.redimo_domov_kamery(?!_)", json.dumps(b))
    assert "redimo_domov_kamery" not in {e.get("unique_id") for t in b["template"] for e in t.get("sensor", [])}


class Register:
    """Register entít Home Assistanta: čo nasadenie modulov po zmene nájde a čo z neho odstráni."""

    def __init__(self, zaznamy, stavy):
        self.zaznamy = [{"entity_id": e, "platform": pl, "unique_id": u} for e, (pl, u) in zaznamy.items()]
        self.stavy = stavy

    async def zavolaj(self, typ, **polia):
        if typ == "get_states":
            return [{"entity_id": e, "state": s} for e, s in self.stavy.items()]
        if typ == "config/entity_registry/list":
            return [dict(z) for z in self.zaznamy]
        assert typ == "config/entity_registry/remove", typ
        self.zaznamy = [z for z in self.zaznamy if z["entity_id"] != polia["entity_id"]]


def test_stary_pomocny_snimac_zmizne_z_registra_po_aktualizacii():
    """Po aktualizácii ho Home Assistant už nevytvára a nasadenie modulov ho odstráni z registra, skryť ho nestačí."""
    stare = {STARA: ("template", "redimo_domov_kamery"), NAHLAS: ("input_boolean", "redimo_domov_kamery_nahlas_noc"),
             "script.redimo_domov_vonku_kto": ("script", "redimo_domov_vonku_kto"),
             "script.redimo_domov_kamery_snimka": ("script", "redimo_domov_kamery_snimka"),
             **{f"automation.kamery_{x}": ("automation", f"redimo_domov_kamery_{x}") for x in ("zaznam", "osoba", "ziadost")}}
    zive = {PAMAT: ("template", "redimo_domov_kamery_vypadok"),
            "image.redimo_domov_kamery_prazdny_obrazok": ("template", "redimo_domov_kamery_prazdny_obrazok"),
            "script.redimo_domov_kamery_prepis": ("script", "redimo_domov_kamery_prepis"),
            "automation.kamery_vypadok": ("automation", "redimo_domov_kamery_vypadok"),
            "automation.kamery_upratanie": ("automation", "redimo_domov_kamery_upratanie"), KAM_DVOR: ("generic", "dvor")}
    # Starý snímač Home Assistant po štarte obnoví ako nedostupný, aj so starými atribútmi.
    stavy = {STARA: "unavailable", "automation.kamery_zaznam": "unavailable", **{e: "on" for e in zive}}
    mena = km.skontroluj_balik(p.nacitane()["kamery"], balik())
    ha = Register({**stare, **zive}, stavy)
    z = asyncio.run(km.uprac(ha, True, mena, {}))
    assert z["ok"] and {x["entity_id"] for x in ha.zaznamy} == set(zive)
    assert asyncio.run(km.uprac(ha, False, mena, {}))["ok"]
