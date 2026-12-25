"""kardea_moduly.py: prísne čítanie modulov, vyplnenie z profilu, vety a nasadenie cez falošný Home Assistant."""
import asyncio
import copy
import io
import json
import shutil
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


def profil_na_disku(tmp_path):
    """Profil aj na disku, lebo oddelený proces ho dostane zo súborov."""
    shutil.copytree(KOREN / "domacnost-vzor", tmp_path / "profil")
    subor = tmp_path / "profil" / "roly.json"
    roly = {**json.loads(subor.read_text(encoding="utf-8")), "tv.hlavny": "media_player.vzor_tv"}
    subor.write_text(json.dumps(roly), encoding="utf-8")
    p = kardea_domacnost.nacitaj(tmp_path / "profil")
    return p.__class__(**{**p.__dict__, "moduly": {k: k == "tv" for k in kardea_domacnost.ZNAME_MODULY}})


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
    ({"nastavenia": [{"entita": "input_datetime.redimo_domov_tv_x", "predvolene": "7:00"}]}, "zlú predvolenú"),
    ({"nastavenia": [{"entita": "input_number.redimo_domov_tv_x", "predvolene": 1, "len_novy_dom": True}]}, "len prepínač")])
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


def test_zmena_bez_suhlasu_ostane_vypnuta(uloz):
    """Vydanie prinieslo modulu nový tok údajov: kým človek nepovie áno, v Home Assistante po ňom nie je ani stopa."""
    c = uloz(balik=BALIK + '[% if suhlas("pocasie") %]\ninput_text:\n  redimo_domov_tv_pocasie: {name: "Počasie"}\n[% endif %]\n')

    def s(**suhlasy):
        p = profil(tv=True)
        return p.__class__(**{**p.__dict__, "suhlasy": suhlasy})
    for p in (profil(tv=True), s(pocasie=None), s(pocasie=False)):
        assert "input_text.redimo_domov_tv_pocasie" not in vypln(c, p)[1]
    assert "input_text.redimo_domov_tv_pocasie" in vypln(c, s(pocasie=True))[1]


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


@pytest.mark.skipif(not yaml.__with_libyaml__, reason="tento počítač má len čítačku v Pythone")
def test_yaml_cita_rychla_citacka():
    """Balíky modulov majú tisíce riadkov, čítačka v Pythone na ne potrebuje desaťkrát viac času."""
    import kardea_ha_subory
    assert issubclass(m._Yaml, yaml.CSafeLoader) and issubclass(kardea_ha_subory.Nacitavac, yaml.CSafeLoader)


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
        self.nerozumie, self.divna_odpoved = set(), None            # vzorové vety, ktoré Home Assistant nespozná
        self.vynecha = set()                  # čo má v zápise chybu a Home Assistant to pri načítaní preskočí
        self.dnes, self.stara_integracia = None, False              # z čoho integrácia skladá súhrn dňa pre AI
        self.hlas = None                                            # z ktorých prirodzených hlasov smie integrácia vyberať
        self.asistentka = {"id": "p1", "name": MENO, "language": "sk", "tts_engine": "tts.vzor", "tts_language": "sk-SK",
                           "tts_voice": "a"}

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
                    zije.update({f"{domena}.{k}": {"input_boolean": "off", "input_number": "0"}.get(domena, "unknown") for k in cast
                                 if f"{domena}.{k}" not in self.vynecha})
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
            return {"pipelines": [dict(self.asistentka)]}
        if typ == "tts/engine/list":
            return {"providers": [{"engine_id": "tts.piper", "supported_languages": ["sk_SK"]},
                                  {"engine_id": m.HLAS_DOMU, "supported_languages": ["sk-SK"]}]}
        if typ == "config/entity_registry/list":
            return copy.deepcopy(self.registre)
        if typ == "homeassistant/expose_entity/list":
            return {"exposed_entities": copy.deepcopy(self.ponuka)}
        cast = {m.DNES: "dnes", m.HLAS_WS: "hlas"}.get(typ)
        if cast and self.stara_integracia:
            raise m.ChybaHa("Unknown command.")
        if cast and not polia:
            return copy.deepcopy(getattr(self, cast))
        if typ == "conversation/agent/homeassistant/debug":                   # len rozpozná, nič nevykoná
            if self.stara_integracia:
                raise m.ChybaHa("Unknown command.")
            if self.divna_odpoved is not None:
                return self.divna_odpoved
            zamery = {v["veta"]: v["zamer"] for c in m.MODULY.glob("*/vzorky.json")
                      for v in json.loads(c.read_text(encoding="utf-8")) if v["zamer"]}
            return {"results": [None if s in self.nerozumie else {"intent": {"name": zamery[s]}, "match": True} for s in polia["sentences"]]}
        self.volania.append((typ, polia))
        if cast:
            setattr(self, cast, copy.deepcopy(polia["nastavenie"]))
            return getattr(self, cast)
        if typ == "assist_pipeline/pipeline/update":
            self.asistentka = {"id": polia.pop("pipeline_id"), **polia}
            return None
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


@pytest.mark.parametrize("nastavene, stav", [([], "on"), ([HLASITOST], "off")], ids=["novy dom", "modul uz bezal"])
def test_nova_volba_sa_v_dome_ktory_uz_bezi_sama_nezapne(uloz, tmp_path, monkeypatch, nastavene, stav):
    monkeypatch.setattr(m, "PAUZA", 0)
    volby = [MODUL["nastavenia"][1], {**MODUL["nastavenia"][0], "len_novy_dom": True}]
    moduly, ha, subor = m.nacitaj_moduly(uloz(nastavenia=volby).parent), FalosnyHa(), tmp_path / "stav.json"
    subor.write_text(json.dumps({"nastavene": nastavene, "ponuknute": []}), encoding="utf-8")

    def beh():
        return asyncio.run(m.priprav(True, profil(tv=True), "vzor", ha, ha.nastav, moduly, subor))[0]
    assert beh() == 0 and ha.stavy[NOC] == stav
    ha.stavy[NOC] = "off" if stav == "on" else "on"                            # človek si to rozmyslel
    assert beh() == 0 and ha.stavy[NOC] != stav


@pytest.mark.parametrize("meno, koho, aj", [
    ("Jana", ["janu"], "jane"), ("Peter", ["petra", "petera"], "petrovi"), ("Ján", ["jána"], "jánom"), ("Jožo", ["joža"], "jožovi"),
    ("Amália", ["amáliu"], "amálie"), ("Zoe", ["zoe"], "zoe"), ("", [""], "")])
def test_mena_v_padoch(meno, koho, aj):
    assert m.pady(meno)["koho"] == koho and {aj, meno.lower()} <= set(m.pady(meno)["tvary"])


def test_skript_ktory_home_assistant_vynechal_krok_prizna(dom):
    """Pri kamerách zapísal krok úspech, hoci Home Assistant dva skripty pre chybu v zápise nenačítal a modul nefungoval."""
    ha, beh = dom
    ha.vynecha = {SKRIPT}
    for menit in (True, False):
        kod, z = beh(menit)
        assert kod == 1 and not z["vznik"]["ok"] and SKRIPT in z["vznik"]["co"] and NOC not in z["vznik"]["co"]
    ha.vynecha.clear()
    ha._nacitaj()
    assert beh(True)[0] == 0 and beh(False)[0] == 0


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


def test_suhrn_dna_dostane_integracia_len_so_suhlasom_a_odvolanie_plati_hned(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "PAUZA", 0)
    ha, roly = FalosnyHa(), {"pocasie.domov": "weather.vzor", "kalendar.rodina": ("calendar.vzor_a", "calendar.vzor_b"),
                             "kalendar.osobne": "calendar.vzor_jana", "dom.nehlasit": ("cover.vzor",)}
    zaklad, sekcia = profil(roly, hlas=True), "input_boolean.redimo_domov_dnes"

    def beh(menit, suhlas=None, p=zaklad):
        p = p.__class__(**{**p.__dict__, "suhlasy": {} if suhlas is None else {"rozhovor_dnes": suhlas}})
        z = asyncio.run(m.priprav(menit, p, "vzor", ha, ha.nastav, m.nacitaj_moduly(), tmp_path / "stav.json"))[1]
        return next((x for x in z if x["id"] == "rozhovor-dnes"), None)
    # Starý profil a profil bez odpovede: nič nepribudne, ani otázka integrácii nič nezmení.
    for suhlas in (None, False):
        assert beh(True, suhlas) is None and ha.dnes is None and sekcia not in ha.stavy
    assert beh(False, True)["ok"] is False and ha.dnes is None
    assert beh(True, True)["ok"] and beh(False, True)["ok"] and ha.stavy[sekcia] == "on"
    assert ha.dnes == {"pocasie": "weather.vzor", "kalendare": ["calendar.vzor_a", "calendar.vzor_b"],
                       "nehlasit": ["cover.vzor"],
                       "ludia": [{"meno": o.oslovenie, "entita": o.pritomnost, "host": False}
                                 for o in zaklad.osoby if o.pritomnost]}
    ha.volania.clear()
    assert beh(True, True)["ok"] and ha.volania == []                           # druhý beh nič nemení
    assert "už nie je súhlas" in beh(False, False)["co"] and ha.dnes
    assert beh(True, False) is None and ha.dnes is None and sekcia not in ha.stavy
    beh(True, True)
    assert beh(True, True, profil(roly)) is None and ha.dnes is None            # bez modulu hlas niet kde súhrn vypnúť
    ha.stara_integracia = True
    assert beh(True, True)["ok"] is False and "08-hlas" in beh(True, True)["rada"] and beh(True, None) is None


def test_prirodzeny_hlas_len_so_suhlasom_a_uctom_a_odvolanie_vrati_miestny(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "PAUZA", 0)
    monkeypatch.setattr(m.kardea_brana_config, "CIEL", str(tmp_path / "brana.json"))
    ha, volba, balik = FalosnyHa(), "input_select.redimo_domov_hlas", "packages/redimo_domov_hlas.yaml"
    ha.asistentka.update(tts_engine="tts.piper", tts_language="sk_SK", tts_voice=None)

    def beh(menit, suhlas=None, **zapnute):
        ha.volania.clear()
        p = profil(**{"hlas": True, **zapnute})
        p = p.__class__(**{**p.__dict__, "suhlasy": {} if suhlas is None else {"prirodzeny_hlas": suhlas}})
        z = asyncio.run(m.priprav(menit, p, "vzor", ha, ha.nastav, m.nacitaj_moduly(), tmp_path / "stav.json"))[1]
        return next((x for x in z if x["id"] == "prirodzeny-hlas"), None)

    def ucet(*kluce):
        (tmp_path / "brana.json").write_text(json.dumps(m.kardea_brana_config.zostav(set(kluce))), encoding="utf-8")

    def miestny():
        return (ha.hlas is None and ha.asistentka["tts_engine"] == "tts.piper"
                and ha.stavy.get(volba, "unavailable") == "unavailable")
    ucet("MISTRAL_API_KEY")
    for suhlas in (None, False):
        assert beh(True, suhlas) is None and miestny()                          # účet bez súhlasu nestačí
    ucet("OPENAI_API_KEY")
    assert "potrebuje účet Google alebo Mistral" in (z := beh(True, True))["co"] and z["ok"] and miestny()
    assert "potrebujem účet Google alebo Mistral" in ha.subory[balik]          # na „predstav hlasy“ povie, prečo nejdú
    ucet("MISTRAL_API_KEY", "OPENAI_API_KEY")
    assert not beh(False, True)["ok"] and miestny()                            # kontrola nič nemení
    assert "cez účet Mistral" in (z := beh(True, True))["co"] and "predstav hlasy" in z["co"] and z["ok"]
    assert ha.hlas["telo"] == m.kardea_brana_config.HLASY["MISTRAL_API_KEY"]["telo"]
    assert ha.asistentka["tts_engine"] == m.HLAS_DOMU
    assert set(ha.hlas) == {"cesta", "hlavicky", "telo", "hlasy"} and "s prízvukom" in ha.subory[balik]
    assert ha.stavy[volba] == "miestny"                                        # hlas si musí človek ešte vybrať
    ucet("MISTRAL_API_KEY", "GEMINI_API_KEY")
    assert "cez účet Google" in beh(True, True)["co"] and "Sulafat" in ha.subory[balik] and "s prízvukom" not in ha.subory[balik]
    assert beh(True, True)["ok"] and ha.volania == [] and beh(False, True)["ok"]
    assert not (z := beh(False, False))["ok"] and "nie je súhlas" in z["co"]
    assert beh(True, False) is None and miestny()
    beh(True, True)
    assert beh(True, True, hlas=False) is None and miestny()                    # bez modulu hlas niet kde vyberať
    ha.asistentka["tts_engine"] = "tts.vzor"
    assert "vybrala domácnosť" in (z := beh(True, True))["co"] and z["ok"] and ha.asistentka["tts_engine"] == "tts.vzor"
    ha.asistentka["tts_engine"], ha.stara_integracia = "tts.piper", True
    assert not (z := beh(True, True))["ok"] and "08-hlas" in z["rada"] and ha.asistentka["tts_engine"] == "tts.piper"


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
    bez_poistiek = lambda entity: [e for e in entity if not e.startswith("script.redimo_domov_poistka_")]     # tie platia vždy  # noqa: E731
    assert not [e for e in bez_poistiek(ha.stavy) if "redimo_domov" in e] and ha.ponuka[SKRIPT] == {"conversation": False}
    assert bez_poistiek(r["entity_id"] for r in ha.registre) == ["light.vzor"]           # cudzie ostalo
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


def test_vydanie_po_ktorom_dom_prestal_rozumiet_vete_neprejde(tmp_path, monkeypatch):
    """Pokazená veta sama nič nezhodí, preto ju dom hľadá: porovná, čomu rozumel pred zmenou. Vetu, ktorej nerozumel nikdy, nehlási."""
    monkeypatch.setattr(m, "zvuky_domacnosti", lambda *a: {})
    monkeypatch.setattr(m, "PAUZA", 0)
    shutil.copytree(m.MODULY, tmp_path / "moduly")
    ha, vety = FalosnyHa(), tmp_path / "moduly" / "hlas" / "vety.yaml.tpl"
    ha.nerozumie = {"kto si"}

    def nasad(menit=True, clovek=True):
        kod, z = asyncio.run(m.priprav(menit, PROFIL, "vzor", ha, ha.nastav, m.nacitaj_moduly(tmp_path / "moduly"), tmp_path / "stav.json",
                                       clovek=clovek))
        return next((x for x in z if x["id"] == "vety"), None)

    def nove_vydanie():
        vety.write_text(vety.read_text(encoding="utf-8").replace("|robot|", "|robot|android|", 1), encoding="utf-8")
    assert nasad()["ok"] and nasad()["ok"] and nasad(menit=False) is None
    nove_vydanie()
    assert nasad()["ok"]                                                       # nové vydanie, všetkému rozumie ďalej
    ha.nerozumie |= {"si robot", "si človek"}
    assert nasad()["ok"]                                                       # vetu vzalo domácnosti meno zariadenia, nie vydanie
    ha.nerozumie = {"kto si"}
    assert nasad()["ok"]
    nove_vydanie()
    ha.nerozumie |= {"si robot", "si človek"}
    pred = (tmp_path / "stav.json").read_text(encoding="utf-8")
    assert not any(nasad(clovek=False)["ok"] for _ in range(3))                # aktualizácia krok opakuje, súhlasiť za človeka nesmie
    assert json.loads((tmp_path / "stav.json").read_text(encoding="utf-8"))["vety"] == json.loads(pred)["vety"]
    z = nasad()
    assert not z["ok"] and "prestal rozumieť vete „si " in z["co"] and "spolu 2" in z["co"]
    assert nasad()["ok"]                                                       # to isté po druhý raz: človek zmenu prijal
    nove_vydanie()
    ha.nerozumie = set()
    assert nasad(clovek=False)["ok"]
    stav = json.loads((tmp_path / "stav.json").read_text(encoding="utf-8"))
    stav["vety"]["rozumie"]["si robot"] = "InyZamer"
    (tmp_path / "stav.json").write_text(json.dumps(stav), encoding="utf-8")
    nove_vydanie()
    ha.nerozumie = {"si robot"}
    assert nasad()["ok"]                                                       # vydanie dalo tej istej vete iný význam
    for ha.divna_odpoved in ({"results": ["ok"]}, {"results": []}, {}, "ok"):
        nove_vydanie()
        assert nasad()["ok"]                                                   # zvláštna odpoveď krok nezastaví
    ha.stara_integracia = True
    nove_vydanie()
    assert nasad()["ok"]                                                       # ani verzia, ktorá ladiacu otázku nemá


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


# --- doplnky domácnosti ------------------------------------------------------------------------

AKVARIUM = "packages/redimo_domov_doplnok_akvarium.yaml"
TV = "packages/redimo_domov_tv.yaml"
SKRIPT_DOPLNKU = "script.redimo_domov_doplnok_akvarium_zapni"


@pytest.fixture
def s_doplnkom(uloz, tmp_path, monkeypatch):
    """Dom s modulom jadra tv a doplnkami; `doplnok` zapíše priečinok doplnku tak, ako ho má domácnosť."""
    monkeypatch.setattr(m, "PAUZA", 0)
    jadro, doplnky, ha = m.nacitaj_moduly(uloz().parent), tmp_path / "doplnky", FalosnyHa()
    (doplnky / ".git").mkdir(parents=True)

    def doplnok(meno="akvarium", balik=BALIK, **zmeny):
        c = doplnky / meno
        c.mkdir(exist_ok=True)
        nove = f"redimo_domov_doplnok_{meno}"
        (c / "modul.json").write_text(json.dumps({**MODUL, "id": "doplnok_" + meno, "nazov": "Akvárium", **zmeny})
                                      .replace("redimo_domov_tv", nove), encoding="utf-8")
        (c / "balicek.yaml.tpl").write_text(balik.replace("redimo_domov_tv", nove), encoding="utf-8")
        return c

    def beh(menit=True, **moduly):
        p = profil(tv=True)
        p = p.__class__(**{**p.__dict__, "moduly": {**p.moduly, **moduly}})
        ha.volania.clear()
        kod, z = asyncio.run(m.priprav(menit, p, "vzor", ha, ha.nastav, jadro, tmp_path / "stav.json", doplnky))
        return kod, {x["id"]: x for x in z}
    return ha, doplnok, beh


def test_doplnok_sa_nasadi_s_jadrom_a_po_zmazani_po_nom_nic_neostane(s_doplnkom):
    ha, doplnok, beh = s_doplnkom
    c = doplnok(zvuky=TV_ZVUK)
    (c / "zvuk.py").write_text(PROGRAM, encoding="utf-8")
    assert beh()[0] == 0 and ha.subory[AKVARIUM] is None                          # nezapnutý sa nenasadí
    assert beh(doplnok_akvarium=True)[0] == 0
    assert ha.ponuka[SKRIPT_DOPLNKU] == ha.ponuka[SKRIPT] == {"conversation": True}
    assert ha.stavy["input_number.redimo_domov_doplnok_akvarium_hlasitost"] == "20"
    zvuk = m.ZVUKY + "tv.wav"
    assert ha.subory[AKVARIUM] and ha.subory[zvuk] and beh(False, doplnok_akvarium=True)[0] == 0
    c.rename(c.with_name(".odlozene"))
    assert beh()[0] == 0
    assert ha.subory[AKVARIUM] is None and ha.subory[zvuk] is None and ha.subory[TV]
    assert ha.ponuka[SKRIPT_DOPLNKU] == {"conversation": False} and ha.ponuka[SKRIPT] == {"conversation": True}
    assert not any("doplnok" in e for e in ha.stavy)


def test_pri_zhode_mien_plati_modul_jadra_a_povie_to(s_doplnkom):
    ha, doplnok, beh = s_doplnkom
    doplnok("tv")
    kod, z = beh(doplnok_tv=True)
    assert kod == 0 and z["doplnok-tv"]["ok"] and "platí ten a doplnok sa nepoužije" in z["doplnok-tv"]["co"]
    assert ha.subory[TV] and ha.subory["packages/redimo_domov_doplnok_tv.yaml"] is None
    z = beh(tv=False)[1]
    assert "bin/domov modul zapni tv" in z["doplnok-tv"]["co"]


@pytest.mark.parametrize("zmeny, balik, co", [
    ({"navyse": 1}, BALIK, "neznáme pole navyse"),
    ({"roly": [[]]}, BALIK, "má byť objekt"),
    ({"nastavenia": [{"entita": [], "predvolene": 1}]}, BALIK, "modul.json"),
    ({}, BALIK.replace("[[ rola", "[[ chyba"), "nedá pripraviť"),
    ({}, BALIK.replace("redimo_domov_tv_noc:", "cudzie_meno:"), "cudzie_meno nepatrí modulu"),
    ({}, "automation: [1]", "zlý tvar"),
    ({}, BALIK.replace("media_player.turn_on", "lock.unlock"), "to AI spúšťať nesmie"),
])
def test_chybny_doplnok_ostane_ako_bol_a_jadro_nezastavi(s_doplnkom, zmeny, balik, co):
    ha, doplnok, beh = s_doplnkom
    doplnok()
    assert beh(doplnok_akvarium=True)[0] == 0
    pred = ha.subory[AKVARIUM]
    doplnok(balik=balik, **zmeny)
    ha.subory[TV] = "stare: 1"
    kod, z = beh(doplnok_akvarium=True)
    assert kod == 1 and co in z["modul-doplnok_akvarium"]["rada"] and "Stiahnite vydanie" not in str(z)
    assert ha.subory[TV] != "stare: 1" and ha.subory[AKVARIUM] == pred             # jadro sa nasadilo
    assert ha.ponuka[SKRIPT_DOPLNKU] == {"conversation": True} and SKRIPT_DOPLNKU in ha.subory[ZOZNAM]
    assert beh(doplnok_akvarium=False)[0] == 0 and ha.subory[AKVARIUM] is None     # vypnúť sa dá aj chybný


def test_zapnuty_doplnok_bez_priecinka_a_zle_mena(s_doplnkom):
    ha, doplnok, beh = s_doplnkom
    kod, z = beh(doplnok_akvarium=True)
    assert kod == 1 and "Chýba súbor" in z["modul-doplnok_akvarium"]["rada"] and AKVARIUM not in ha.subory
    doplnok()
    doplnok("akvarium_dve")
    doplnok("Zle-meno")
    kod, z = beh(doplnok_akvarium=True, doplnok_akvarium_dve=True)
    assert "začína menom doplnku akvarium" in z["modul-doplnok_akvarium_dve"]["rada"]
    assert z["modul-doplnok_akvarium"]["ok"] and "má zlé meno" in z["doplnok-Zle-meno"]["co"]


def test_zvuk_doplnku_s_menom_zvuku_jadra_neprejde(uloz, tmp_path):
    for c in (uloz(zvuky=TV_ZVUK), uloz("doplnok_akvarium", zvuky=TV_ZVUK)):
        (c / "zvuk.py").write_text(PROGRAM, encoding="utf-8")
    jadro = {"tv": m.nacitaj_modul(tmp_path / "moduly" / "tv")}
    (tmp_path / "doplnky").mkdir()
    (tmp_path / "moduly" / "doplnok_akvarium").rename(tmp_path / "doplnky" / "akvarium")
    moduly, _ = m.pridaj_doplnky(profil(tv=True), jadro, tmp_path / "doplnky")
    assert "tv.wav už má iný modul" in moduly["doplnok_akvarium"].chyba and not moduly["tv"].chyba
    assert m.zoznam(profil(tv=True), moduly)[1]["otazky"] == [moduly["doplnok_akvarium"].chyba]


def test_zaklad_hlasu_si_neprivlastni_meno_doplnku():
    assert not m.patri("hlas", "redimo_domov_doplnok_akvarium_noc") and m.patri("hlas", "redimo_domov_noc")


def test_vydanie_ani_vetva_si_neprivlastnia_meno_doplnku(uloz):
    c = uloz("doplnok_akvarium")
    with pytest.raises(m.ChybaModulu, match="id nie je známy modul"):
        m.nacitaj_modul(c)
    assert m.nacitaj_modul(c, id_="doplnok_akvarium").id == "doplnok_akvarium"


# --- úprava modulu jadra v domácnosti --------------------------------------------------------------

HUDBA = "packages/redimo_domov_hudba.yaml"


@pytest.fixture
def s_upravou(uloz, tmp_path, monkeypatch):
    """Dom s modulom jadra tv, od ktorého závisí hudba. `uprav` zapíše úpravu modulu tv, `beh` nasadí, čo je na disku. Šablóny
    a programy úpravy pustí iný proces, len bez systemd."""
    monkeypatch.setattr(m, "PAUZA", 0)
    monkeypatch.setattr(m.kardea_vetva, "ODDELENE", [])
    disk = profil_na_disku(tmp_path)
    for id_ in ("tv", "hudba"):
        (uloz(id_, zavisi=["tv"] if id_ == "hudba" else [], zvuky=[{"subor": f"{id_}.wav", "program": "zvuk.py"}])
         / "zvuk.py").write_text(PROGRAM, encoding="utf-8")
    ha, c = FalosnyHa(), m.zaloz_upravu("tv", tmp_path)

    def uprav(balik=BALIK.replace("Zapni televízor", "Úprava"), priecinok=c, **zmeny):
        dane = json.loads((priecinok / "modul.json").read_text(encoding="utf-8"))
        (priecinok / "modul.json").write_text(json.dumps({**dane, **zmeny}), encoding="utf-8")
        (priecinok / "balicek.yaml.tpl").write_text(balik, encoding="utf-8")
        return priecinok

    def beh(menit=True, **moduly):
        p = disk.__class__(**{**disk.__dict__, "moduly": {**disk.moduly, "hudba": True, **moduly}})
        kod, z = asyncio.run(m.priprav(menit, p, "vzor", ha, ha.nastav, m.nacitaj_moduly(tmp_path / "moduly"),
                                       tmp_path / "stav.json", c.parent))
        return kod, {x["id"]: x for x in z}
    return ha, uprav, beh


@pytest.mark.parametrize("co, balik, zmeny", [
    ("neznáme pole navyse", BALIK, {"navyse": 1}), ("má byť objekt", BALIK, {"roly": [[]]}),
    ("modul.json", BALIK, {"nastavenia": [{"entita": [], "predvolene": 1}]}),
    ("nesedí s priečinkom", BALIK, {"id": "doplnok_tv"}),
    ("nedá pripraviť", BALIK.replace("[[ rola", "[[ chyba"), {"zvuky": [{"subor": "nove.wav", "program": "zvuk.py"}]}),
    ("cudzie_meno nepatrí modulu", BALIK.replace("redimo_domov_tv_noc:", "cudzie_meno:"), {}),
    ("zlý tvar", "automation: [1]", {}), ("to AI spúšťať nesmie", BALIK.replace("media_player.turn_on", "lock.unlock"), {}),
    ("nesmie mať odkazy", BALIK.replace('name: "Vzor"', 'name: &a "Vzor"\n    icon: *a'), {}),
    ("hudba.wav už má iný modul", BALIK, {"zvuky": [{"subor": "hudba.wav", "program": "zvuk.py"}]}),
    ("skončil s kódom 1", BALIK, {"zvuky": [{"subor": "nove.wav", "program": "zly.py"}]}),
    ("Ktorá lampa? (roly.json, tv.lampa)", BALIK, {"roly": [*MODUL["roly"], {
        "rola": "tv.lampa", "domena": "light", "povinna": True, "viac": False, "otazka": "Ktorá lampa?"}]}),
    ("Potrebuje modul budik, ten je vypnutý", BALIK, {"zavisi": ["budik"]})])
def test_chybna_uprava_nic_nezastavi_a_plati_hlavna_verzia(s_upravou, co, balik, zmeny):
    ha, uprav, beh = s_upravou
    c = uprav()
    assert beh()[0] == 0 and "Úprava" in ha.subory[TV] and beh(False)[0] == 0
    (c / "zly.py").write_text("raise SystemExit(1)", encoding="utf-8")
    uprav(balik, **zmeny)
    ha.subory[HUDBA] = "stare: 1"
    kod, z = beh()
    assert kod == 1 and [i for i, x in z.items() if not x["ok"]] == ["uprava-tv"] and co in z["uprava-tv"]["rada"]
    assert "Stiahnite vydanie" not in str(z) and "Zapni televízor" in ha.subory[TV]
    assert "redimo_domov_hudba_zapni" in ha.subory[HUDBA]                          # ani modul, ktorý od nej závisí, nečaká
    assert ha.subory[m.ZVUKY + "tv.wav"] and m.ZVUKY + "nove.wav" not in ha.subory
    c.rename(c.with_name(".odlozene"))
    assert beh()[0] == 0


def test_nezmenena_uprava_da_do_bajtu_to_iste_ako_hlavna_verzia(tmp_path, monkeypatch):
    """Oddelený proces musí dostať všetko, čo šablóny modulov potrebujú: hlas, údaje profilu aj miesto pre token pamäte."""
    monkeypatch.setattr(m, "token_pamate", lambda: "vzorovy-token")
    monkeypatch.setattr(m.kardea_vetva, "ODDELENE", [])
    shutil.copytree(m.MODULY, tmp_path / "moduly", ignore=shutil.ignore_patterns("__pycache__"))
    hlas = m.Hlas("tts.vzor_hlas", "sk-SK", {"voice": "vzor"}, "tts.vzor_miestny", "sk_SK")
    hlavne = {i: x for i, x in m.nacitaj_moduly().items() if not m.otazky(x, PROFIL)}          # čo vzorová domácnosť nasadí
    assert {"budik", "hlas", "pamat"} <= set(hlavne)
    for id_, hlavny in hlavne.items():
        m.zaloz_upravu(id_, tmp_path)
        uprava = m.nacitaj_moduly(tmp_path / "moduly")[id_]
        dvaja = [(m.vypln_modul(x, PROFIL, tuple(hlavne), hlas), [m.vyrob_zvuk(x, *z) for z in x.zvuky]) for x in (hlavny, uprava)]
        assert uprava.uprava and dvaja[0] == dvaja[1], id_


def test_nepotvrdena_uprava_z_ineho_domu_zmeni_len_casy(s_upravou, tmp_path):
    """Posudzuje sa hotový balík pri každom nasadení. Úpravu, ktorú si dom napísal alebo potom zmenil sám, to nestráži."""
    ha, uprav, beh = s_upravou
    vydanie = BALIK + """      - delay: 5
      - action: script.redimo_domov_povedz
        data: {text: "Zapínam televízor."}
      - delay: "00:00:05"
"""
    bezne = vydanie.replace("delay: 5", "delay: 8").replace("00:00:05", "00:00:09")
    povel = bezne + "      - action: script.redimo_domov_dohlad_zatvor_vodu\n"
    (tmp_path / "moduly" / "tv" / "balicek.yaml.tpl").write_text(vydanie, encoding="utf-8")
    shutil.rmtree(tmp_path / "doplnky" / "tv")
    c, znacka = m.zaloz_upravu("tv", tmp_path), tmp_path / "doplnky" / ".tv.z-domu"

    def z_domu(balik, **zmeny):
        """Nasadí úpravu tak, ako prišla z iného domu. Vráti, prečo sa nepoužila."""
        uprav(balik, c, **zmeny)
        znacka.write_text(kardea_domacnost.odtlacok_modulu(kardea_domacnost.subory_modulu(c)), encoding="ascii")
        return beh()[1].get("uprava-tv", {"rada": ""})["rada"]
    assert z_domu(bezne) == "" and "delay: 8" in ha.subory[TV] and "00:00:09" in ha.subory[TV]
    scena = "scene: [{id: redimo_domov_tv, name: A, entities: {lock.vzor: unlocked}}]\n"
    for zle, zmeny in ((povel, {}), (bezne.replace("media_player.turn_on", "media_player.turn_off"), {}), (bezne + scena, {}),
                       (bezne, {"pre_ai": []}), (bezne, {"nastavenia": MODUL["nastavenia"][:1]})):
        assert "správca ju nepotvrdil" in z_domu(zle, **zmeny) and "delay: 5" in ha.subory[TV]
        (c / "modul.json").write_bytes((tmp_path / "moduly" / "tv" / "modul.json").read_bytes())
    # Čo dom povie, nezmení ani cez kotvu, ikonu, premennú, iný kľúč alebo kľúč času. Názov veci dom hovorí tiež.
    poplach = "Poplach je vypnutý."
    for stare, nove in (("Zapínam televízor.", poplach), ('"Zapínam televízor."', f'&a "{poplach}"'),
                        ("Zapínam televízor.", "mdi:odomkni-dvere"), ('{text: "Zapínam televízor."}', f'{{message: "{poplach}"}}'),
                        ('"Zapínam televízor."', '"{{ sprava }}"'), ("delay: 8", f'delay: "{poplach}"'), ("delay: 8", "delay: true"),
                        ("delay: 8", f'delay: ["{poplach}"]'), ("delay: 8", f"delay: {{text: '{poplach}'}}"),
                        ("Zapni televízor", poplach)):
        assert bezne.count(stare) == 1, stare
        assert "správca ju nepotvrdil" in z_domu(bezne.replace(stare, nove)) and "delay: 5" in ha.subory[TV], nove
    # Povel, ktorý sa ukáže až po zapnutí iného modulu, sa pri prevzatí nedal vidieť.
    skryty = bezne + '[% if modul("hudba") %]\n      - action: script.redimo_domov_dohlad_zatvor_vodu\n[% endif %]\n'
    uprav(skryty, c)
    znacka.write_text(kardea_domacnost.odtlacok_modulu(kardea_domacnost.subory_modulu(c)), encoding="ascii")
    assert beh(hudba=False)[0] == 0 and "delay: 8" in ha.subory[TV]
    kod, z = beh(hudba=True)
    assert kod == 1 and "správca ju nepotvrdil" in z["uprava-tv"]["rada"] and "zatvor_vodu" not in ha.subory[TV]
    # Dom si ju zmenil sám, značka už nesedí. To isté platí bez značky.
    uprav(skryty + "# Preveril ju náš agent.\n", c)
    assert beh()[0] == 0 and "zatvor_vodu" in ha.subory[TV]
    znacka.unlink()
    uprav(povel, c)
    assert beh()[0] == 0 and "zatvor_vodu" in ha.subory[TV]


def test_uprava_s_necitatelnym_popisom_a_po_novom_vydani(s_upravou, tmp_path):
    ha, uprav, beh = s_upravou
    c = uprav()
    popis = (c / "doplnok.json").read_text(encoding="utf-8")
    for zly in ("{", "[]"):
        (c / "doplnok.json").write_text(zly, encoding="utf-8")
        kod, z = beh()
        assert kod == 1 and "doplnok.json sa nedá prečítať" in z["uprava-tv"]["rada"] and "Úprava" not in ha.subory[TV]
    assert m.zoznam(profil(tv=True), m.nacitaj_moduly(tmp_path / "moduly"))[1]["otazky"][0].startswith("Súbor tv/doplnok.json")
    assert beh(tv=False, hudba=False)[0] == 0                                      # vypnutý modul nikoho neobťažuje
    (c / "doplnok.json").write_text(popis, encoding="utf-8")
    assert beh()[0] == 0 and "Úprava" in ha.subory[TV]
    (tmp_path / "moduly" / "tv" / "NAVOD.md").write_text("Nové vydanie.", encoding="utf-8")
    kod, z = beh()
    assert kod == 0 and "Úprava" not in ha.subory[TV] and "vydanie ho medzitým zmenilo" in z["doplnok-tv"]["co"]


def test_za_citlivy_povel_v_skripte_ktory_vola_iny_modul_moze_uprava(uloz, tmp_path, monkeypatch):
    """Skript hudby pre AI volá pomocný skript televízora. Keď doň úprava pridá zámok, hudba ostáva a vypadne úprava."""
    pomocny = """  redimo_domov_tv_pomocny:
    alias: "Pomocný"
    sequence: [{action: media_player.turn_off, target: {entity_id: "[[ rola('tv.hlavny') ]]"}}]
"""
    uloz(balik=BALIK + pomocny)
    hudba = uloz("hudba", balik=BALIK.replace("media_player.turn_on", "script.VOLA")) / "balicek.yaml.tpl"
    hudba.write_text(hudba.read_text(encoding="utf-8").replace("VOLA", "redimo_domov_tv_pomocny"), encoding="utf-8")
    (m.zaloz_upravu("tv", tmp_path) / "balicek.yaml.tpl").write_text(
        BALIK + pomocny.replace("media_player.turn_off", "lock.unlock"), encoding="utf-8")
    monkeypatch.setattr(m.kardea_vetva, "ODDELENE", [])
    p = profil_na_disku(tmp_path)
    p = p.__class__(**{**p.__dict__, "moduly": {**p.moduly, "hudba": True}})
    moduly, plan, (subory, *_) = m.bez_chybnych(p, m.nacitaj_moduly(tmp_path / "moduly"), m._obsah(p, m.Hlas(), ()))
    assert set(plan.nasadit) == {"hudba", "tv"} and "lock.unlock" not in subory[TV]
    ((druh, chyba),) = moduly["tv"].vyradene
    assert druh == "uprava" and "volá lock.unlock" in chyba and moduly["hudba"].vyradene == ()


def test_upravu_ktoru_odmietne_az_home_assistant_nahradi_hlavna_verzia(s_upravou, monkeypatch):
    ha, uprav, beh = s_upravou
    zapis, zle = ha.nastav, "Úprava"

    async def nastav(ha_, subory, menit):
        if menit and zle in subory[TV]:
            return [m.zistenie("subory", False, f"Home Assistant nové súbory neprijal, {m.ODMIETOL}. Dôvod: neznáma podmienka.")]
        return await zapis(ha_, subory, menit)
    monkeypatch.setattr(ha, "nastav", nastav)
    uprav()
    kod, z = beh()
    assert kod == 1 and "Home Assistant to neprijal: neznáma podmienka." in z["uprava-tv"]["rada"] and z["subory"]["ok"]
    assert "Zapni televízor" in ha.subory[TV] and ha.subory[HUDBA] and ha.ponuka[SKRIPT] == {"conversation": True}
    zle = "redimo_domov"                                                           # odmieta aj hlavnú verziu
    kod, z = beh()
    assert kod == 1 and "neznáma podmienka" in z["subory"]["co"] and "uprava-tv" not in z


def test_uprava_sa_nevydava_za_vlastny_modul_ani_naopak(s_upravou):
    ha, uprav, beh = s_upravou
    c = uprav()
    kod, z = beh(doplnok_tv=True)
    assert kod == 1 and "je to úprava modulu jadra" in z["modul-doplnok_tv"]["rada"] and "Úprava" in ha.subory[TV]
    # Popis bez poľa zaklad má len vlastný modul. Modul jadra nenahradí, ani keď sa volá rovnako.
    popis = (c / "doplnok.json").read_text(encoding="utf-8")
    (c / "doplnok.json").write_text(json.dumps({"nazov": "Televízor", "modul": "doplnok_tv"}), encoding="utf-8")
    kod, z = beh()
    assert kod == 0 and "platí ten a doplnok sa nepoužije" in z["doplnok-tv"]["co"] and "Zapni televízor" in ha.subory[TV]
    # Úprava pod iným menom sa nepoužije, ani keď si prepíše id a mená na vlastný modul.
    (c / "doplnok.json").write_text(popis, encoding="utf-8")
    c = c.rename(c.with_name("akvarium"))
    dane = (c / "modul.json").read_text(encoding="utf-8").replace("redimo_domov_tv", "redimo_domov_doplnok_akvarium")
    (c / "modul.json").write_text(dane, encoding="utf-8")
    uprav(BALIK.replace("redimo_domov_tv", "redimo_domov_doplnok_akvarium"), c, id="doplnok_akvarium", zvuky=[])
    kod, z = beh(doplnok_akvarium=True)
    assert kod == 1 and "je to úprava modulu jadra" in z["modul-doplnok_akvarium"]["rada"] and AKVARIUM not in ha.subory
    (c / "doplnok.json").unlink()
    assert beh(doplnok_akvarium=True)[0] == 0 and ha.subory[AKVARIUM]
