"""kardea_moduly.py: prísne čítanie modulov, vyplnenie z profilu, vety a nasadenie cez falošný Home Assistant."""
import asyncio
import copy
import io
import json
import sys
import wave
from pathlib import Path

import pytest
import yaml

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_domacnost  # noqa: E402
import kardea_ha_poistky  # noqa: E402
import kardea_moduly as m  # noqa: E402
from kardea_ha_povely import MENO  # noqa: E402

PROFIL = kardea_domacnost.nacitaj(KOREN / "domacnost-vzor")
MODUL = {"id": "tv", "nazov": "Televízor", "popis": "Vzor.", "zavisi": [], "pre_ai": ["script.redimo_domov_tv_zapni"],
         "roly": [{"rola": "tv.hlavny", "domena": "media_player", "povinna": True, "viac": False, "otazka": "Ktorý televízor?"}],
         "nastavenia": [{"entita": "input_boolean.redimo_domov_tv_noc", "predvolene": True},
                        {"entita": "input_number.redimo_domov_tv_hlasitost", "predvolene": 20}]}
BALIK = """
input_boolean:
  redimo_domov_tv_noc:
    name: "Vzor"
input_number:
  redimo_domov_tv_hlasitost: {name: "Hlasitosť", min: 0, max: 100}
script:
  redimo_domov_tv_zapni:
    alias: "Zapni televízor"
    description: "Zapne ho."
    sequence:
      - action: media_player.turn_on
        target: {entity_id: [[ rola("tv.hlavny") ]]}
        data: {volume: "{{ states('input_number.redimo_domov_tv_hlasitost') }}"}
"""

# Skript pre AI, ktorý robotu nechá na pomocný skript.
POMOCNY = BALIK.replace("media_player.turn_on", "script.turn_on").replace(
    "[[ rola(\"tv.hlavny\") ]]", "script.redimo_domov_tv_pomocny") + """  redimo_domov_tv_pomocny:
    alias: "Pomocný"
    sequence: [{action: SLUZBA, target: {entity_id: "[[ rola('tv.hlavny') ]]"}}]
"""


def profil(roly=None, **moduly):
    return PROFIL.__class__(**{**PROFIL.__dict__, "roly": {"tv.hlavny": "media_player.vzor_tv"} if roly is None else roly,
                               "moduly": {k: moduly.get(k, False) for k in kardea_domacnost.ZNAME_MODULY}})


@pytest.fixture
def uloz(tmp_path):
    """Zapíše vzorový modul s úpravami a vráti jeho priečinok."""
    def zapis(id_="tv", balik=BALIK, vety=None, **zmeny):
        c = tmp_path / "moduly" / id_
        c.mkdir(parents=True, exist_ok=True)
        text = json.dumps({**MODUL, "id": id_, **zmeny}).replace("redimo_domov_tv", f"redimo_domov_{id_}")
        (c / "modul.json").write_text(text, encoding="utf-8")
        (c / "balicek.yaml.tpl").write_text(balik.replace("redimo_domov_tv", f"redimo_domov_{id_}"), encoding="utf-8")
        if vety:
            (c / "vety.yaml.tpl").write_text(vety, encoding="utf-8")
        return c
    return zapis


PROGRAM = """
import sys, wave
with wave.open(sys.argv[1], "wb") as w:
    w.setparams((1, 1, 8000, 0, "NONE", ""))
    w.writeframes(bytes(range(200)))
"""
TV_ZVUK = [{"subor": "tv.wav", "program": "zvuk.py"}]


def vypln(cesta, p=None, nasadene=("tv",)):
    return m.vypln_modul(m.nacitaj_modul(cesta), p or profil(tv=True), nasadene)


# --- modul.json --------------------------------------------------------------------------------

ROLA = MODUL["roly"][0]


@pytest.mark.parametrize("zmena, co", [
    ({"navyse": 1}, "neznáme pole navyse"), ({"popis": 3}, "zlú hodnotu poľa popis"), ({"nazov": ""}, "nazov"),
    ({"zavisi": ["neviem"]}, "neznámeho modulu"), ({"zavisi": ["tv"]}, "neznámeho modulu"),
    ({"pre_ai": ["script.cudzi"]}, "nie je skript modulu"), ({"pre_ai": ["light.redimo_domov_tv"]}, "nie je skript modulu"),
    ({"roly": [{**ROLA, "ine": 1}]}, "rola má neznáme pole ine"), ({"roly": [{**ROLA, "domena": []}]}, "zlú doménu"),
    ({"roly": [{**ROLA, "rola": "Zle"}]}, "zlé meno"), ({"roly": [ROLA, ROLA]}, "dvakrát"),
    ({"roly": [{**ROLA, "rola": "tv.{miestnost}"}]}, "nemôže byť povinná"),
    ({"nastavenia": [{"entita": "light.redimo_domov_tv", "predvolene": True}]}, "nie je pomocník"),
    ({"nastavenia": [{"entita": "input_boolean.cudzi", "predvolene": True}]}, "nepatrí modulu"),
    ({"nastavenia": [{"entita": "input_boolean.redimo_domov_tv_x", "predvolene": "on"}]}, "zlú predvolenú"),
    ({"nastavenia": [{"entita": "input_number.redimo_domov_tv_x", "predvolene": True}]}, "zlú predvolenú"),
    ({"nastavenia": [{"entita": "input_datetime.redimo_domov_tv_x", "predvolene": "7:00"}]}, "zlú predvolenú")])
def test_modul_json_je_prisny(uloz, zmena, co):
    with pytest.raises(m.ChybaModulu, match=co):
        m.nacitaj_modul(uloz(**zmena))


def test_modul_json_chyba_opakuje_sa_alebo_ma_ine_id(uloz):
    c = uloz()
    dane = json.loads((c / "modul.json").read_text("utf-8"))
    dane.pop("popis")
    for text, co in ((json.dumps(dane), "povinné pole popis"), ("{", "nedá prečítať"), ('{"id": "tv", "id": "tv"}', "nedá prečítať"),
                     (json.dumps({**MODUL, "id": "hudba"}), "nesedí s priečinkom")):
        (c / "modul.json").write_text(text, encoding="utf-8")
        with pytest.raises(m.ChybaModulu, match=co):
            m.nacitaj_modul(c)
    (c / "modul.json").unlink()
    with pytest.raises(m.ChybaModulu, match="nedá prečítať"):
        m.nacitaj_modul(c)


@pytest.mark.parametrize("zvuk, co", [
    ({"subor": "tv.wav"}, "povinné pole program"), ({**TV_ZVUK[0], "x": 1}, "neznáme pole x"),
    ({**TV_ZVUK[0], "subor": "Tv.wav"}, "zlé meno"), ({**TV_ZVUK[0], "subor": "../tv.wav"}, "zlé meno"),
    ({**TV_ZVUK[0], "subor": "tv.mp3"}, "zlé meno"), ({**TV_ZVUK[0], "subor": "tv.wav\n"}, "zlé meno"),
    ({**TV_ZVUK[0], "program": "../zvuk.py"}, "nie je v priečinku"), ({**TV_ZVUK[0], "program": "nie.py"}, "nie je v priečinku"),
    ({**TV_ZVUK[0], "program": "odkaz.py"}, "nie je v priečinku")])
def test_zvuk_v_modul_json_je_prisny(uloz, zvuk, co):
    c = uloz(zvuky=[zvuk])
    for cesta in (c / "zvuk.py", c.parent / "zvuk.py"):
        cesta.write_text(PROGRAM, encoding="utf-8")
    (c / "odkaz.py").symlink_to(c.parent / "zvuk.py")
    with pytest.raises(m.ChybaModulu, match=co):
        m.nacitaj_modul(c)


def test_jeden_zvuk_nemaju_dva_moduly_ani_jeden_dvakrat(uloz):
    for id_ in ("tv", "hudba"):
        (uloz(id_, zvuky=TV_ZVUK) / "zvuk.py").write_text(PROGRAM, encoding="utf-8")
    with pytest.raises(m.ChybaModulu, match="tv.wav má viac modulov"):
        m.nacitaj_moduly(uloz(zvuky=TV_ZVUK).parent)
    with pytest.raises(m.ChybaModulu, match="dvakrát"):
        m.nacitaj_modul(uloz(zvuky=TV_ZVUK * 2))


# --- roly a závislosti -------------------------------------------------------------------------

def test_chybajuca_povinna_rola_je_otazka_a_modul_ostane_ako_bol(uloz):
    uloz()
    moduly = m.nacitaj_moduly(uloz("hudba", zavisi=["tv"]).parent)
    p = profil({}, tv=True, hudba=True)
    plan = m.rozvrh(p, moduly)
    assert plan.nasadit == () and set(plan.caka) == {"tv", "hudba"}
    z = {x["id"]: x for x in m.zistenia_planu(plan, p, moduly)}
    assert not z["modul-tv"]["ok"] and "Ktorý televízor? (roly.json, tv.hlavny)" in z["modul-tv"]["rada"]
    subory, _ = m.subory_domacnosti(p, moduly, plan)
    assert not [c for c in subory if "_tv" in c or "_hudba" in c]          # ani zapísať, ani zmazať


def test_zla_rola_a_vypnuta_zavislost(uloz):
    moduly = m.nacitaj_moduly(uloz(zavisi=["hudba"]).parent)
    assert "má byť media_player" in m.otazky(moduly["tv"], profil({"tv.hlavny": "light.vzor"}))[0]
    assert "len jedno" in m.otazky(moduly["tv"], profil({"tv.hlavny": ("media_player.a", "media_player.b")}))[0]
    p = profil(tv=True)
    plan = m.rozvrh(p, moduly)
    (z, *_) = m.zistenia_planu(plan, p, moduly)
    assert not z["ok"] and "zapni hudba" in z["rada"]
    assert m.subory_domacnosti(p, moduly, plan)[0]["packages/redimo_domov_tv.yaml"] is None


def test_poistky_su_vzdy_a_vypnuty_modul_sa_odstrani():
    moduly = m.nacitaj_moduly()
    p = profil()
    subory, mena = m.subory_domacnosti(p, moduly, m.rozvrh(p, moduly))
    assert mena == set() and {c for c, t in subory.items() if t} == {"packages/redimo_domov_poistky.yaml"}
    assert "custom_templates/redimo_domov.jinja" in subory and "custom_sentences/sk/redimo_domov_svetla.yaml" in subory


# --- šablóny -----------------------------------------------------------------------------------

def test_text_z_profilu_neutecie_z_yaml_ani_do_sablony(uloz):
    zly = 'Izba" x: {{ states("a") }}\n- {% if %}'
    izba = PROFIL.miestnosti[0].__class__(**{**PROFIL.miestnosti[0].__dict__, "nazov": zly})
    p = profil(tv=True)
    p = p.__class__(**{**p.__dict__, "miestnosti": (izba,)})
    balik = BALIK.replace('name: "Vzor"', "name: [[ profil.miestnosti[0].nazov | y ]]")
    subory, _ = vypln(uloz(balik=balik), p)
    nazov = yaml.safe_load(subory["packages/redimo_domov_tv.yaml"])["input_boolean"]["redimo_domov_tv_noc"]["name"]
    assert nazov.startswith('Izba" x:') and "{" not in nazov and "\n" not in nazov
    with pytest.raises(m.ChybaModulu, match="cez filter y"):
        vypln(uloz(balik=balik.replace(" | y", "")), p)


@pytest.mark.parametrize("balik, co", [
    ("a: [[ neznama ]]", "nedá pripraviť"), ('a: [[ rola("tv.ine") ]]', "nie je v modul.json"),
    ('a: [[ modul("neviem") ]]', "neznámy modul"), ("a: [[ profil.miestnosti | y ]]", "druhu"), ("a: [", "nedá pripraviť"),
    ("", "prázdny"), ("script:", "prázdny"), ("shell_command: {redimo_domov_tv: x}", "shell_command"),
    ("script: {cudzi: {alias: X, sequence: []}}", "cudzi nepatrí"), ("script: {redimo_domov_tv: {sequence: []}}", "nemá názov"),
    ("script: {redimo_domov_tv: {alias: A}, redimo_domov_tv: {alias: B}}", "opakovaný kľúč"),
    ("automation: [{alias: Bez id}]", "nepatrí modulu"), ("intent_script: {HassTurnOn: {speech: x}}", "HassTurnOn"),
    ("template: [{unique_id: redimo_domov_tv, sensor: []}]", "unique_id"),
    ("template: [{sensor: [{name: A, unique_id: cudzi}]}]", "cudzi nepatrí"),
    ("intent_script: {RedimoDomovTvZapni: {speech: x}}", "rovnaké zámery"),
    (BALIK.replace("    description: \"Zapne ho.\"\n", ""), "nemá popis"),
    (BALIK.replace("Zapni televízor", "Odomkni dvere"), "citlivé zariadenie"),
    (BALIK.replace("media_player.turn_on", "lock.unlock"), "volá lock.unlock"),
    (BALIK.replace("media_player.turn_on", "cover.open_cover"), "volá cover.open_cover"),
    (BALIK.replace("media_player.turn_on", "rest_command.x"), "volá rest_command.x"),
    (BALIK.replace("media_player.turn_on", "'{{ a }}.{{ b }}'"), "nedá overiť"),
    (BALIK.replace("media_player.turn_on", "'{{ sluzba }}'").replace("volume:", "sluzba: valve.open_valve, volume:"), "valve.open_valve"),
    (POMOCNY.replace("SLUZBA", "lock.unlock"), "volá lock.unlock"), (POMOCNY.replace("SLUZBA", "siren.turn_on"), "volá siren.turn_on")])
def test_chybny_balik_je_zrozumitelna_chyba(uloz, balik, co):
    with pytest.raises(m.ChybaModulu, match=co):
        vypln(uloz(balik=balik))


def test_iny_modul_a_hlas_v_sablone(uloz):
    c = uloz(balik=BALIK + '[% if modul("hudba") %]\ncounter: {redimo_domov_tv_x: {name: X}}\n[% endif %]\n# [[ hlas.miestny ]]\n')
    assert "counter.redimo_domov_tv_x" in vypln(c, nasadene=("tv", "hudba"))[1]
    subory, mena = vypln(c)
    assert "counter.redimo_domov_tv_x" not in mena and "# tts.piper" in subory["packages/redimo_domov_tv.yaml"]


# --- vety --------------------------------------------------------------------------------------

VETY = """
language: sk
intents:
  RedimoDomovTvZapni:
    data:
      - sentences: ["(zapni|pusti) [ešte] <redimo_domov_tv_co> {redimo_domov_tv_izba:izba}", "zapni {area}"]
expansion_rules:
  redimo_domov_tv_co: "(televízor|telku)"
lists:
  redimo_domov_tv_izba:
    values: [{in: "v spálni", out: spalna}, {in: dole, out: dole}]
"""


def test_vety_dostanu_variant_bez_diakritiky():
    v = m.dopln_vety("tv", yaml.safe_load(VETY))
    assert v["intents"]["RedimoDomovTvZapni"]["data"][0]["sentences"] == [
        "(zapni|pusti) [ešte] <redimo_domov_tv_co> {redimo_domov_tv_izba:izba}",
        "(zapni|pusti) [este] <redimo_domov_tv_co_bez> {redimo_domov_tv_izba:izba}", "zapni {area}"]
    assert v["expansion_rules"]["redimo_domov_tv_co_bez"] == "(televizor|telku)"
    assert v["lists"]["redimo_domov_tv_izba"]["values"] == [
        {"in": "v spálni", "out": "spalna"}, {"in": "v spalni", "out": "spalna"}, {"in": "dole", "out": "dole"}]


@pytest.mark.parametrize("co, za, chyba", [
    ("language: sk", "language: en", "language"), ("expansion_rules", "skip_words", "language"),
    ("<redimo_domov_tv_co>", "<cudzie>", "cudzie"), ("{area}", "{brightness}", "brightness"),
    ("redimo_domov_tv_co: ", "ine: ", "ine nepatrí"), ("sentences: [", "response: x, sentences: [", "")])
def test_vety_odmietnu_cudzie(co, za, chyba):
    with pytest.raises((m.ChybaModulu, yaml.YAMLError), match=chyba):
        m.dopln_vety("tv", yaml.safe_load(VETY.replace(co, za, 1)))


def test_filter_slova_necha_len_text():
    assert m.slova('v "izbe" (hore) {x}|<y> [z]') == "v izbe hore x y z"


# --- nasadenie ---------------------------------------------------------------------------------

class FalosnyHa:
    """Stav domu prežije spojenie. Súbory, ktoré dostane zápis, vytvoria pomocníkov tak ako skutočný Home Assistant."""

    def __init__(self):
        self.stavy = {"media_player.vzor_tv": "off", "light.vzor": "unavailable"}
        self.ponuka = {"light.vzor": {"conversation": True}}
        self.registre = [{"entity_id": "light.vzor", "unique_id": "redimo_domov_cudzie", "platform": "hue"}]
        self.volania, self.subory, self.zapis_ok = [], {}, True

    def __call__(self, adresa, tajomstva):
        assert adresa == PROFIL.adresa("ha")
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *chyba):
        return False

    async def nastav(self, ha, subory, menit):
        assert ha is self
        rozdiel = [c for c, t in subory.items() if self.subory.get(c) != t]
        if menit and self.zapis_ok:
            self.subory.update(subory)
            self._nacitaj()
            rozdiel = []
        return [m.zistenie("subory", not rozdiel, "Súbory.", "Zopakujte.")]

    def _nacitaj(self):
        zije = {}
        for c, t in self.subory.items():
            for domena, cast in (yaml.safe_load(t) if t and c.startswith("packages/") else {}).items():
                if domena in m.KLUCOVE:
                    zije.update({f"{domena}.{k}": {"input_boolean": "off", "input_number": "0"}.get(domena, "unknown") for k in cast})
        for e in [e for e in self.stavy if ".redimo_domov_" in e and e not in zije]:
            self.stavy[e] = "unavailable"
        for e, s in zije.items():
            if self.stavy.get(e, "unavailable") == "unavailable":
                self.stavy[e] = s
            if e not in {r["entity_id"] for r in self.registre}:
                self.registre.append({"entity_id": e, "unique_id": e.split(".")[1], "platform": e.split(".")[0]})

    async def zavolaj(self, typ, cas=30, **polia):
        if typ == "get_states":
            return [{"entity_id": e, "state": s, "attributes": {"min": 0} if e.startswith("input_number") else {}}
                    for e, s in self.stavy.items()]
        if typ == "get_services":
            return {"notify": {"mobil": {}}}
        if typ == "assist_pipeline/pipeline/list":
            return {"pipelines": [{"name": MENO, "language": "sk", "tts_engine": "tts.vzor", "tts_language": "sk-SK", "tts_voice": "a"}]}
        if typ == "tts/engine/list":
            return {"providers": [{"engine_id": "tts.piper", "supported_languages": ["sk_SK"]}]}
        if typ == "config/entity_registry/list":
            return copy.deepcopy(self.registre)
        if typ == "homeassistant/expose_entity/list":
            return {"exposed_entities": copy.deepcopy(self.ponuka)}
        self.volania.append((typ, polia))
        if typ == "homeassistant/expose_entity":
            for e in polia["entity_ids"]:
                self.ponuka[e] = {"conversation": polia["should_expose"]}
        elif typ == "config/entity_registry/remove":
            self.registre = [r for r in self.registre if r["entity_id"] != polia["entity_id"]]
            self.stavy.pop(polia["entity_id"], None)
        elif typ == "call_service":
            data = polia["service_data"]
            self.stavy[polia["target"]["entity_id"]] = {"turn_on": "on", "turn_off": "off"}.get(polia["service"]) or str(
                next(iter(data.values())))
        else:
            raise AssertionError(typ)


@pytest.fixture
def dom(uloz, tmp_path, monkeypatch):
    monkeypatch.setattr(m, "PAUZA", 0)
    moduly = m.nacitaj_moduly(uloz().parent)
    ha = FalosnyHa()

    def beh(menit, p=None):
        ha.volania.clear()
        kod, z = asyncio.run(m.priprav(menit, p or profil(tv=True), "vzor", ha, ha.nastav, moduly, tmp_path / "stav.json"))
        return kod, {x["id"]: x for x in z}
    return ha, beh


SKRIPT, NOC, HLASITOST = "script.redimo_domov_tv_zapni", "input_boolean.redimo_domov_tv_noc", "input_number.redimo_domov_tv_hlasitost"


def test_nasadi_nastavi_a_ponukne_raz(dom):
    ha, beh = dom
    kod, z = beh(False)
    assert kod == 1 and ha.volania == [] and ha.subory == {} and not z["predvolby"]["ok"] and not z["ponuka"]["ok"]
    assert beh(True)[0] == 0
    assert (ha.stavy[NOC], ha.stavy[HLASITOST]) == ("on", "20") and ha.ponuka[SKRIPT] == {"conversation": True}
    assert beh(False)[0] == 0 and beh(True)[0] == 0 and ha.volania == []


def test_zvuk_sa_vyrobi_a_vypnutemu_modulu_odstrani(uloz, tmp_path, monkeypatch):
    monkeypatch.setattr(m, "PAUZA", 0)
    c = uloz(zvuky=TV_ZVUK)
    (c / "zvuk.py").write_text(PROGRAM, encoding="utf-8")
    ha, moduly, kam = FalosnyHa(), m.nacitaj_moduly(c.parent), "/media/redimo_domov/tv.wav"

    def beh(p):
        return asyncio.run(m.priprav(True, p, "vzor", ha, ha.nastav, moduly, tmp_path / "stav.json"))[0]
    assert beh(profil(tv=True)) == 0
    prvy = ha.subory[kam]
    with wave.open(io.BytesIO(prvy)) as w:
        assert w.readframes(w.getnframes()) == bytes(range(200))
    (c / "zvuk.py").write_text("raise SystemExit(1)", encoding="utf-8")
    assert beh(profil({}, tv=True)) == 1 and ha.subory[kam] == prvy              # čaká na človeka, ostane, ako bol
    assert beh(profil()) == 0 and ha.subory[kam] is None                         # vypnutému sa zvuk nevyrába


@pytest.mark.parametrize("program, co", [
    ("raise SystemExit(3)", "skončil s kódom 3"), ("pass", "nevyrobil, FileNotFoundError"),
    ("import time; time.sleep(60)", "nevyrobil, TimeoutExpired"),
    ("import sys; open(sys.argv[1], 'w').write('text')", "nie je to celý WAV"),
    (PROGRAM.replace("range(200)", "1_000_001"), "viac než 1 MB")])
def test_chybny_program_zvuku_nic_nezmeni(uloz, tmp_path, monkeypatch, program, co):
    c = uloz(zvuky=TV_ZVUK)
    (c / "zvuk.py").write_text(program, encoding="utf-8")
    if "sleep" in program:
        monkeypatch.setattr(m, "VYROBA", 0.2)
    ha = FalosnyHa()
    kod, z = asyncio.run(m.priprav(True, profil(tv=True), "vzor", ha, ha.nastav, m.nacitaj_moduly(c.parent), tmp_path / "stav"))
    assert kod == 3 and "Modul tv: zvuk tv.wav" in z[0]["co"] and co in z[0]["co"]
    assert ha.subory == {} and ha.volania == []


ZOZNAM = "packages/redimo_domov_straz_skripty.yaml"


def test_strazca_aj_mozog_dostanu_skripty_zapnutych_modulov_s_odtlackom(dom, tmp_path, monkeypatch):
    ha, beh = dom
    beh(False)
    assert not (tmp_path / "stav.json").exists()                                 # kontrola nič nezapíše
    beh(True)
    (od,) = (skripty := yaml.safe_load(ha.subory[ZOZNAM])["redimo_domov"]["skripty"])[SKRIPT]
    obsah = yaml.safe_load(ha.subory["packages/redimo_domov_tv.yaml"])["script"]
    assert set(skripty) == {SKRIPT} and od == m.odtlacok(SKRIPT, {SKRIPT: obsah["redimo_domov_tv_zapni"]})
    monkeypatch.setattr(kardea_ha_poistky, "MODULY", tmp_path / "stav.json")
    assert kardea_ha_poistky.skripty_modulov() == skripty
    beh(True, profil(tv=False))
    assert ha.subory[ZOZNAM] is None and kardea_ha_poistky.skripty_modulov() == {}
    (tmp_path / "stav.json").write_text("{", encoding="utf-8")
    assert kardea_ha_poistky.skripty_modulov() == {}


def test_pocas_vymeny_obsahu_plati_stary_aj_novy_odtlacok(dom, tmp_path, monkeypatch):
    """Poistky bežia každých desať minút. Keby v tej chvíli skript nepoznali, z ponuky by ho stiahli natrvalo."""
    ha, beh = dom
    beh(True)
    zapis, stav = ha.nastav, tmp_path / "stav.json"
    (stary,), pocas = json.loads(stav.read_text())["skripty"][SKRIPT], []

    async def nastav(*a):
        pocas.append(json.loads(stav.read_text())["skripty"][SKRIPT])
        return await zapis(*a)
    monkeypatch.setattr(ha, "nastav", nastav)
    beh(True, profil({"tv.hlavny": "media_player.vzor_ina"}, tv=True))
    (novy,) = json.loads(stav.read_text())["skripty"][SKRIPT]
    assert novy != stary and pocas == [sorted([stary, novy])]


def test_cakajucemu_modulu_ostane_doterajsi_odtlacok(dom):
    ha, beh = dom
    beh(True)
    pred = ha.subory[ZOZNAM]
    beh(True, profil({}, tv=True))
    assert ha.subory[ZOZNAM] == pred


@pytest.mark.parametrize("pomocny, znova", [(True, True), (False, False)], ids=["stiahol_strazca", "stiahol_clovek"])
def test_po_aktualizacii_sa_ponukne_len_co_z_ponuky_stiahol_strazca(uloz, tmp_path, monkeypatch, pomocny, znova):
    """Staršie vydanie skripty, ktoré volajú ďalšie, sťahovalo samo. Rozhodnutie človeka platí ďalej."""
    monkeypatch.setattr(m, "PAUZA", 0)
    moduly = m.nacitaj_moduly(uloz(balik=POMOCNY.replace("SLUZBA", "'{{ sluzba }}'") if pomocny else BALIK).parent)
    ha, stav = FalosnyHa(), tmp_path / "stav.json"
    stav.write_text(json.dumps({"nastavene": [NOC, HLASITOST], "ponuknute": [SKRIPT]}), encoding="utf-8")
    ha.ponuka[SKRIPT] = {"conversation": False}

    def beh():
        return asyncio.run(m.priprav(True, profil(tv=True), "vzor", ha, ha.nastav, moduly, stav))[0]
    assert beh() == 0 and ha.ponuka[SKRIPT] == {"conversation": znova}
    ha.ponuka[SKRIPT] = {"conversation": False}                                 # odteraz je to vždy človek
    assert beh() == 0 and ha.ponuka[SKRIPT] == {"conversation": False}


def test_co_zmenil_clovek_sa_nevrati(dom):
    ha, beh = dom
    beh(True)
    ha.stavy[NOC], ha.ponuka[SKRIPT] = "off", {"conversation": False}
    assert beh(True)[0] == 0 and beh(False)[0] == 0
    assert ha.stavy[NOC] == "off" and ha.ponuka[SKRIPT] == {"conversation": False}


def test_pomocnik_nastaveny_pred_prvym_nasadenim_ostane(dom):
    ha, beh = dom
    ha.stavy[HLASITOST] = "45"
    assert beh(True)[0] == 0
    assert ha.stavy[HLASITOST] == "45" and ha.stavy[NOC] == "on"


def test_vypnuty_modul_nic_nenecha_a_znova_zapnuty_zacne_odznova(dom):
    ha, beh = dom
    beh(True)
    ha.stavy[NOC] = "off"
    vypnuty = profil()
    assert beh(False, vypnuty)[0] == 1
    assert beh(True, vypnuty)[0] == 0 and beh(False, vypnuty)[0] == 0
    assert not [e for e in ha.stavy if "redimo_domov" in e] and ha.ponuka[SKRIPT] == {"conversation": False}
    assert [r["entity_id"] for r in ha.registre] == ["light.vzor"]                       # cudzie ostalo
    assert beh(True)[0] == 0
    assert ha.stavy[NOC] == "on" and ha.ponuka[SKRIPT] == {"conversation": True}


def test_modulu_ktory_caka_na_odpoved_sa_nic_nevezme(dom):
    ha, beh = dom
    beh(True)
    ha.stavy[NOC] = "off"
    kod, z = beh(True, profil({}, tv=True))
    assert kod == 1 and "Ktorý televízor?" in z["modul-tv"]["rada"]
    assert ha.volania == [] and ha.stavy[NOC] == "off" and ha.ponuka[SKRIPT] == {"conversation": True}


def test_ked_ha_subory_neprijme_nic_dalsie_sa_nemeni(dom):
    ha, beh = dom
    ha.zapis_ok = False
    kod, z = beh(True)
    assert kod == 1 and not z["subory"]["ok"] and ha.volania == [] and "predvolby" not in z


def test_nenajdeny_zvuk_nezastavi_ostatne_nastavenie(dom, monkeypatch):
    ha, beh = dom
    zapis = ha.nastav

    async def nastav(*a):
        return [*await zapis(*a), m.zistenie("zvuk-tv", False, "Zvuk nenájde.", "Zopakujte.")]
    monkeypatch.setattr(ha, "nastav", nastav)
    kod, z = beh(True)
    assert kod == 1 and not z["zvuk-tv"]["ok"] and z["predvolby"]["ok"] and ha.stavy[NOC] == "on"


def test_pomocnik_ktory_sa_neobjavil_sa_skusi_nabuduce(dom, monkeypatch):
    ha, beh = dom
    monkeypatch.setattr(m, "CAKANIE", 2)
    nacitaj = ha._nacitaj
    ha._nacitaj = lambda: None
    kod, z = beh(True)
    assert kod == 1 and NOC in z["predvolby"]["co"]
    ha._nacitaj = nacitaj
    assert beh(True)[0] == 0 and ha.stavy[NOC] == "on"


def test_zariadenie_z_profilu_ktore_ha_nema(dom):
    ha, beh = dom
    kod, z = beh(False, profil({"tv.hlavny": "media_player.nie"}, tv=True))
    assert kod == 1 and "media_player.nie (tv.hlavny)" in z["zariadenia"]["co"]


def test_nedostupny_home_assistant_a_chybny_modul(dom, uloz):
    ha, beh = dom

    class Mrtvy(FalosnyHa):
        async def __aenter__(self):
            raise ConnectionRefusedError("vzor-token")
    kod, z = asyncio.run(m.priprav(True, profil(tv=True), "vzor-token", Mrtvy(), ha.nastav, {}))
    assert kod == 3 and "ConnectionRefusedError" in z[0]["co"] and "vzor-token" not in json.dumps(z)
    chybny = m.nacitaj_moduly(uloz(balik="a: [").parent)
    kod, z = asyncio.run(m.priprav(True, profil(tv=True), "vzor", ha, ha.nastav, chybny))
    assert kod == 3 and "nedá pripraviť" in z[0]["co"] and z[0]["rada"]


def test_skutocne_moduly_dostanu_hlas_asistentky(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "PAUZA", 0)
    ha = FalosnyHa()
    hlas = asyncio.run(m.hlas_asistentky(ha))
    assert hlas == m.Hlas("tts.vzor", "sk-SK", {"voice": "a"}, "tts.piper", "sk_SK")
    kod, z = asyncio.run(m.priprav(True, PROFIL, "vzor", ha, ha.nastav, cesta=tmp_path / "stav.json"))
    # Vymyslená domácnosť má v profile zariadenia, ktoré falošný Home Assistant nemá; všetko ostatné prejde.
    assert kod == 1 and [x["id"] for x in z if not x["ok"]] == ["zariadenia"]
    assert "entity_id: tts.vzor" in ha.subory["packages/redimo_domov_hlas.yaml"]
    assert ha.stavy["input_datetime.redimo_domov_noc_od"] == "22:00:00"
    assert ha.ponuka["script.redimo_domov_povedz"] == {"conversation": True}


def test_prikazovy_riadok(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("KARDEA_DOMACNOST", str(KOREN / "domacnost-vzor"))
    assert m.main(["zoznam"]) == 0
    z = {x["id"]: x for x in json.loads(capsys.readouterr().out)}
    assert z["svetla"]["zapnuty"] and z["svetla"]["zavisi"] == ["hlas"] and z["svetla"]["otazky"] == []
    assert m.main([]) == 2 and m.main(["ine"]) == 2
    capsys.readouterr()
    monkeypatch.setattr(m, "ETC", tmp_path)                                # token ešte nie je
    assert m.main(["over"]) == 3
    assert "04-ha" in json.loads(capsys.readouterr().out)[0]["rada"]
