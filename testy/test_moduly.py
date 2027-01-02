"""Skúška všetkých modulov v jadro/moduly podľa docs/MODULY.md. Nový modul sa skúša sám, tento súbor sa nemení.

Vety sa skúšajú cez hassil, teda tým istým, čím im rozumie Home Assistant. Bez neho sa táto časť preskočí.
"""
import re

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import km

MODULY = km.nacitaj_moduly()
DOMACNOSTI = {"bohata": p.bohata(MODULY), "chudobna": p.chudobna(MODULY)}
KDE = [pytest.param(m, d, id=f"{m}-{d}") for m in MODULY for d in DOMACNOSTI]


def potrebne(id_) -> set:
    """Modul a všetko, na čom je postavený."""
    return {id_}.union(*(potrebne(z) for z in MODULY[id_].zavisi if z in MODULY))


def pyta_sa(id_) -> set:
    """Iné moduly, na ktorých pomocníkov modul siaha, len keď sú nasadené; v šablóne je to modul("…")."""
    return set(re.findall(r'\bmodul\("(\w+)"\)', (MODULY[id_].cesta / "balicek.yaml.tpl").read_text("utf-8"))) & set(MODULY)


def casti(x):
    """Každý slovník v balíku, aj vnorený."""
    if isinstance(x, dict):
        yield x
    for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
        yield from casti(v)


def texty(x):
    if isinstance(x, str):
        yield x
    for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
        yield from texty(v)


# --- balík -------------------------------------------------------------------------------------

@pytest.mark.parametrize("modul, domacnost", KDE)
def test_modul_sa_vyplni_aj_sam_aj_so_vsetkymi(modul, domacnost):
    profil = DOMACNOSTI[domacnost]
    assert not km.otazky(MODULY[modul], profil)
    for nasadene in (tuple(MODULY), tuple(potrebne(modul))):
        subory, mena = km.vypln_modul(MODULY[modul], profil, nasadene, p.HLAS)
        assert mena and not [c for c, t in subory.items() if t and ("[[" in t or "[%" in t)]
        # Pomocník alebo skript, na ktorý sa modul odvoláva, musí mať sám, modul, na ktorom je postavený, alebo nasadený
        # modul, na ktorý sa šablóna pýta.
        zdroje = potrebne(modul) | pyta_sa(modul) & set(nasadene)
        zname = mena.union(*(km.vypln_modul(MODULY[z], profil, nasadene, p.HLAS)[1] for z in zdroje))
        pouzite = set(re.findall(r"\b((?:script|counter|timer|input_[a-z]+)\.redimo_domov_\w+)", subory[km.cesty(modul)["balik"]]))
        nezname = {e for e in pouzite if e not in zname and not e.endswith("_")}
        assert not nezname


def test_moduly_sa_medzi_sebou_nebiju():
    for profil in DOMACNOSTI.values():
        profil = p.uprav(profil, suhlasy={m: True for m in ("ucenie", "prosba", "odkazy", "filmy")})
        plan = km.rozvrh(profil, MODULY)
        assert set(plan.nasadit) == set(MODULY)
        subory, mena = km.subory_domacnosti(profil, MODULY, plan, p.HLAS)
        assert mena and all(subory[km.cesty(m)["balik"]] for m in MODULY)


@pytest.mark.parametrize("modul, domacnost", KDE)
def test_sablony_home_assistanta_sa_daju_precitat(modul, domacnost):
    dom = p.Dom(DOMACNOSTI[domacnost], moduly=tuple(potrebne(modul)))
    makra = {m for m in vars(dom.env.get_template(km.MAKRA_SUBOR).module) if not m.startswith("_")}
    for text in texty(p.vypln(DOMACNOSTI[domacnost], modul)[0]):
        if "{" not in text:
            continue
        dom.env.from_string(text)
        for zoznam in re.findall(r"from 'redimo_domov\.jinja' import ([^%]+?)-?%}", text):
            assert {m.split(" as ")[0].strip() for m in zoznam.split(",")} <= makra, text


@pytest.mark.parametrize("modul, domacnost", KDE)
def test_modul_neotvara_nehovori_inak_a_neckaka_bez_konca(modul, domacnost):
    balik, _ = p.vypln(DOMACNOSTI[domacnost], modul)
    akcie = [str(c.get("action") or c.get("service") or "") for c in casti(balik)]
    citlive = r"(lock|alarm_control_panel)\.|valve\.(open|toggle|set)|camera\.turn_off"
    # Závlaha bez otvorenia ventilu nepolieva. Smie otvoriť len okruh zo svojej roly a len týmto presným krokom. Hlavný ventil,
    # iný ventil, oblasť ani šablóna namiesto entity neprejdú a iný modul nemá výnimku žiadnu.
    okruhy = DOMACNOSTI[domacnost].roly_zoznam("zavlaha.okruhy") if modul == "zavlaha" else ()
    povolene = [{"action": "valve.open_valve", "continue_on_error": True, "target": {"entity_id": e}} for e in okruhy]
    assert not [c for c in casti(balik) if re.match(citlive, str(c.get("action") or c.get("service") or "")) and c not in povolene]
    if modul != km.ZAKLAD:
        hlas = r"(tts|notify|assist_satellite|persistent_notification)\."
        assert not [a for a in akcie if re.match(hlas, a)], "hovorí a píše len modul hlas"
    for c in casti(balik):
        if "wait_template" in c or "wait_for_trigger" in c:
            assert "timeout" in c, f"čakanie nemá strop: {c}"


@pytest.mark.parametrize("modul", MODULY)
def test_v_sablone_nie_je_konkretna_entita(modul):
    for cesta in MODULY[modul].cesta.glob("*.tpl"):
        entity = re.findall(r"['\"]((?:light|switch|climate|sensor|binary_sensor|media_player|person|device_tracker|cover|"
                            r"assist_satellite|weather|lock|camera|valve)\.(?!redimo_domov_)[a-z0-9_]+)['\"]", cesta.read_text("utf-8"))
        assert not [e for e in entity if not re.search(r"\.(turn_|toggle|set_|media_|play_|get_|volume_)", e)], cesta.name


@pytest.mark.parametrize("modul", MODULY)
def test_navod_je_pre_cloveka(modul):
    navod = (MODULY[modul].cesta / "NAVOD.md").read_text("utf-8")
    assert navod.startswith("# ") and len(navod.splitlines()) <= 80
    assert f"bin/domov modul vypni {modul}" in navod


# --- vety --------------------------------------------------------------------------------------

def vzorky(modul):
    cesta = MODULY[modul].cesta / "vzorky.json"
    return p.json.loads(cesta.read_text("utf-8")) if cesta.exists() else []


SKUSKY = [pytest.param(m, v, id=v["veta"]) for m in MODULY for v in vzorky(m)]


@pytest.mark.parametrize("modul", MODULY)
def test_modul_ma_dost_vzoriek(modul):
    if not (MODULY[modul].cesta / "vety.yaml.tpl").exists():
        return
    assert all(set(v) <= {"veta", "zamer", "hodnoty"} and {"veta", "zamer"} <= set(v) for v in vzorky(modul))
    assert sum(v["zamer"] is not None for v in vzorky(modul)) >= 10
    assert sum(v["zamer"] is None for v in vzorky(modul)) >= 3


@pytest.fixture(scope="module")
def reci():
    """Vety všetkých modulov bohatej domácnosti: len naše a naše spolu so vstavanými."""
    pytest.importorskip("hassil")
    vstavane = pytest.importorskip("home_assistant_intents").get_intents("sk")
    from hassil.intents import Intents, TextSlotList
    from hassil.util import merge_dict
    import kardea_ha_povely
    profil = DOMACNOSTI["bohata"]
    nase = {"language": "sk", "intents": {}}
    for m in MODULY:
        vety = p.vypln(profil, m)[1]
        for zamer in (vety or {"intents": {}})["intents"].values():
            for d in zamer["data"]:
                d["metadata"] = {"hass_custom_sentence": True}
        merge_dict(nase, vety or {})
        merge_dict(vstavane, vety or {})
    izby = [(tvar, m.oblast_ha, {}) for m in profil.miestnosti for tvar in (m.nazov, *kardea_ha_povely.tvary(m))]
    skripty = [(s["alias"], s["alias"], {"domain": "script"}) for m in MODULY for s in p.vypln(profil, m)[0].get("script", {}).values()
               if s.get("description")]
    zoznamy = {"area": izby, "floor": [("Prízemie", "prizemie", {}), ("Poschodie", "poschodie", {})],
               "name": [("Lampa", "Lampa", {"domain": "light"}), ("Hlavné svetlo", "Hlavné svetlo", {"domain": "light"}),
                        ("Televízor", "Televízor", {"domain": "media_player"}), *skripty]}
    zoznamy = {k: TextSlotList.from_tuples(v, allow_template=False) for k, v in zoznamy.items()}
    return Intents.from_dict(nase), Intents.from_dict(vstavane), zoznamy


def nase_zamery(veta, reci):
    """Všetko, čo z vety pochopia moduly: zámer a hodnoty."""
    from hassil.recognize import recognize_all
    return {(r.intent.name, tuple(sorted((k, str(e.value)) for k, e in r.entities.items())))
            for r in recognize_all(veta, reci[0], slot_lists=reci[2], language="sk")}


def vybrany(veta, reci):
    """Zámer, ktorý by Home Assistant naozaj spustil."""
    from hassil.recognize import recognize_ranked
    r = next(iter(recognize_ranked(veta, reci[1], slot_lists=reci[2], language="sk",
                                   best_metadata_key="hass_custom_sentence", best_slot_name="name")), None)
    return r and r.intent.name


@pytest.mark.parametrize("modul, vzorka", SKUSKY)
def test_veta_ma_jeden_zamer(modul, vzorka, reci):
    for veta in (vzorka["veta"], km.bez_diakritiky(vzorka["veta"])):
        nase = nase_zamery(veta, reci)
        if vzorka["zamer"] is None:
            predpona = km._zamery(modul)
            assert not [z for z, _ in nase if predpona.fullmatch(z)], f"modul nemá rozumieť vete {veta}"
            continue
        assert {z for z, _ in nase} == {vzorka["zamer"]}, veta
        assert vybrany(veta, reci) == vzorka["zamer"], veta
        chcem = {k: km.bez_diakritiky(str(v)) for k, v in vzorka.get("hodnoty", {}).items()}       # voľný text ostane, ako ho prepis dal
        assert any(chcem.items() <= {k: km.bez_diakritiky(v) for k, v in h}.items() for _, h in nase), f"{veta}: {nase}"


@pytest.mark.parametrize("modul, domacnost", KDE)
def test_home_assistant_z_balika_nic_nevynecha(modul, domacnost):
    """V dome bez reproduktora bola premenná so zoznamom izieb prázdna, Home Assistant ju vynechal a hlásenie skončilo chybou."""
    subory, _ = km.vypln_modul(MODULY[modul], DOMACNOSTI[domacnost], tuple(MODULY), p.HLAS)
    balik = p._yaml(subory[km.cesty(modul)["balik"]], modul)
    assert p.ako_ha(balik) == balik


def test_hlasenie_sa_v_dome_bez_reproduktora_aspon_napise():
    d = p.Dom(p.chudobna(), moduly=("hlas",))
    odpoved = d.spusti("redimo_domov_povedz", text="Hlavný ventil sa nezatvoril.", naliehave=True)
    assert odpoved["napisane"] and not odpoved["povedane"]


def test_dohlad_stisenu_bateriu_neodovzda_prosbe_a_stanicu_hlasi_raz():
    stanica, ticha, ina = "sensor.vzor_stanica", "sensor.vzor_ticha", "sensor.vzor_ina"
    profil = p.uprav(p.vzor(), roly={"pocasie.bateria": stanica}, suhlasy={"prosba": True})
    balik = p.vypln(profil, "dohlad", ("hlas", "prosba", "dohlad", "pocasie"))[0]
    kontrola = next(a for a in balik["automation"] if a["id"] == "redimo_domov_dohlad_udrzba")
    sablona = next(a["variables"]["p"] for a in kontrola["actions"] if "p" in a.get("variables", {}))
    stavy = {e: {"stav": "10", "atributy": {"device_class": "battery"}} for e in (stanica, ticha, ina)}
    stavy["sensor.redimo_domov_dohlad"] = {"stav": "on", "atributy": {"tiche": ["bateria " + ticha]}}
    vysledok = p.vyhodnot(sablona, stavy, profil=profil, baterie=[stanica, ticha, ina], strazene=[], merace=[],
                          nestrazit=[], snimace={}, udrzba_prosieb={})
    assert [z["vec"] for z in vysledok["prosby"]] == ["dohlad bateria " + ina]
    assert vysledok["sprava"].count("batériu meteostanice") == 1
    assert {z[0] for z in vysledok["udrzba"]} == {"bateria " + ticha, "bateria " + ina, "obsluha " + stanica}
