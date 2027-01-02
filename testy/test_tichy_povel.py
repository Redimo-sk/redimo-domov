"""Povel z aplikácie nič nepovie nahlas: hlásenie modulu hlas a rutiny modulov, ktoré hovoria. Poplach nestíchne nikdy.

Pôvod povelu dáva integrácia redimo_domov (aplikacia.py, POVOD) kontextu Home Assistanta; rutina ho dostane aj ako voľbu
bez_hlasenia a odovzdá ju rutine, ktorú volá. Ako aplikácia povel posiela, skúša test_ha_aplikacia.py.
"""
import functools
import json
import re
from types import SimpleNamespace as N

import pytest

from testy import pomoc_moduly as p
from testy.test_modul_rano_vecer import RANO, plny_den, vety
from testy.test_moduly_hlas_svetla import NOC, hlasny, napisane, zaznelo

APLIKACIA = p.KOREN / "jadro" / "homeassistant" / "custom_components" / "redimo_domov" / "aplikacia.py"
POVOD = re.search(r'^POVOD = "(\w+)"', APLIKACIA.read_text(encoding="utf-8"), re.M)[1]
POVEDZ = "redimo_domov_povedz"
# Moduly, ktoré hlásenie volajú. Nový taký modul sem patrí tiež, stráži to prvá skúška.
HOVORIA = ("budik", "casovac", "dohlad", "hlas", "hudba", "kurenie", "odchod", "pamat", "prosba", "rano_vecer",
           "spotrebice", "tv", "vzduch", "zavlaha")


def z_aplikacie(ucet="u-vzor"):
    """Kontext povelu z aplikácie; bez účtu je to spoločný tablet."""
    return N(user_id=ucet, parent_id=POVOD, id="k-vzor")


def nic_nevyslo(dom):
    """Nič nezaznelo, nepípalo ani neodišlo do telefónov."""
    von = ("tts.", "assist_satellite.", "media_player.play_media", "notify.", "persistent_notification.")
    return [s for _, s, _ in dom.volania if s.startswith(von)] == []


# --- hlásenie ------------------------------------------------------------------------------------

def test_povod_aplikacie_pozna_integracia_aj_makro_domu():
    makra = (p.KOREN / "jadro" / "homeassistant" / "sablony" / "redimo_domov.jinja").read_text(encoding="utf-8")
    assert f"'{POVOD}'" in makra
    sablona = "{% from 'redimo_domov.jinja' import z_aplikacie %}{{ z_aplikacie(context) }}"
    assert p.vyhodnot(sablona, context=z_aplikacie()) == "true"
    for iny in (N(user_id="u-vzor", parent_id=None, id="k"), N(user_id=None, parent_id="01JINYKONTEXT0000000000000", id="k")):
        assert p.vyhodnot(sablona, context=iny) == ""                   # hlas, automatizácia, iný človek v Home Assistante
    assert p.vyhodnot("{% from 'redimo_domov.jinja' import z_aplikacie %}{{ z_aplikacie(nic) }}", nic=None) == ""


@pytest.mark.parametrize("povod", [{"context": z_aplikacie()}, {"context": z_aplikacie(None)}, {"bez_hlasenia": True}],
                         ids=["telefon", "tablet", "volba"])
def test_tichy_povel_pri_spiacom_dome(povod):
    """V noci by dom vetu napísal do telefónov a tie by zabzučali. Z aplikácie nejde nikam, odpoveď je v aplikácii."""
    dom = hlasny(teraz=NOC)
    assert dom.spusti(POVEDZ, text="Svetlo v obývačke svieti.", **povod) == {
        "povedane": False, "napisane": False, "aplikacia": True}
    assert nic_nevyslo(dom)
    cez_den = hlasny()                                                  # ani cez deň nič nezaznie, ani pípnutie
    assert cez_den.spusti(POVEDZ, text="Hotovo.", miestnost="kuchyna", **povod)["aplikacia"] and nic_nevyslo(cez_den)
    # Hlas, automatizácia a povel s iným pôvodom ostávajú, ako boli.
    for iny in ({}, {"context": N(user_id=None, parent_id="01JINYKONTEXT0000000000000", id="k")}, {"bez_hlasenia": False}):
        dom = hlasny(teraz=NOC)
        assert dom.spusti(POVEDZ, text="Práčka je hotová.", **iny) == {"povedane": False, "napisane": True}
        assert napisane(dom) == ["Práčka je hotová."]


@pytest.mark.parametrize("teraz", [NOC, p.TERAZ], ids=["noc", "den"])
def test_poplach_pocas_ticheho_povelu(teraz):
    dom = hlasny(teraz=teraz)
    dom._skript("script." + POVEDZ, {"text": "Rolety sú zatvorené.", "miestnost": "kuchyna", "context": z_aplikacie()})
    odpoved = dom.spusti(POVEDZ, text="Uniká voda.", miestnost="kuchyna", naliehave=True)
    assert odpoved["povedane"] and "assist_satellite.vzor_kuchyna" in zaznelo(dom)
    assert "Rolety" not in json.dumps(dom.volania, ensure_ascii=False, default=str) and napisane(dom) == []
    # Ani poplach, ktorý by spustil sám povel z aplikácie, nestíchne.
    dom = hlasny(teraz=teraz)
    assert dom.spusti(POVEDZ, text="Uniká voda.", miestnost="kuchyna", naliehave=True, context=z_aplikacie(),
                      bez_hlasenia=True)["povedane"]
    assert "assist_satellite.vzor_kuchyna" in zaznelo(dom)


# --- rutiny modulov ------------------------------------------------------------------------------

@functools.lru_cache(maxsize=None)
def baliky() -> dict:
    profil = p.bohata()
    return {m: p.vypln(profil, m)[0] for m in p.nacitane() if not m.startswith(p.km.DOPLNOK)}       # doplnky iných skúšok nie


def kroky(x):
    """Každý krok s akciou, aj vnorený v if, choose, repeat a parallel."""
    if isinstance(x, dict):
        if "action" in x:
            yield x
        for v in x.values():
            yield from kroky(v)
    elif isinstance(x, list):
        for v in x:
            yield from kroky(v)


def ciele(krok) -> list:
    """(skript, údaje) z kroku: priame volanie aj script.turn_on. Skript, ktorého meno je šablóna, sa preskočí."""
    akcia = str(krok["action"])
    if akcia == "script.turn_on":
        entity = (krok.get("target") or {}).get("entity_id")
        udaje = (krok.get("data") or {}).get("variables") or {}
        return [(e.partition(".")[2], udaje) for e in ([entity] if isinstance(entity, str) else entity or [])
                if re.fullmatch(r"script\.redimo_domov_\w+", e)]
    meno = akcia.partition(".")[2]
    return [(meno, krok.get("data") or {})] if re.fullmatch(r"script\.redimo_domov_\w+", akcia) else []


def nalieha(udaje) -> bool:
    return udaje.get("naliehave") is True


@functools.lru_cache(maxsize=None)
def hovoriace() -> frozenset:
    """Skripty, ktoré bežným hlásením hovoria samy alebo cez skript, ktorý volajú."""
    skripty = {m: s for b in baliky().values() for m, s in b.get("script", {}).items() if m != POVEDZ}
    hovoria = {POVEDZ}
    while nove := {m for m, s in skripty.items() if m not in hovoria and any(
            c in hovoria and not nalieha(u) for k in kroky(s.get("sequence")) for c, u in ciele(k))}:
        hovoria |= nove
    return frozenset(hovoria)


def test_zoznam_modulov_ktore_hovoria_je_uplny():
    assert {m for m, b in baliky().items() if POVEDZ in json.dumps(b, default=str)} == set(HOVORIA)


@pytest.mark.parametrize("modul", HOVORIA)
def test_rutina_odovzda_bez_hlasenia_a_automatizacia_hovori_ako_doteraz(modul):
    balik, hovoria = baliky()[modul], hovoriace()
    zle = [f"{meno} → {c}" for meno, s in balik.get("script", {}).items() if meno != POVEDZ
           for k in kroky(s.get("sequence")) for c, u in ciele(k)
           if c in hovoria and not nalieha(u) and u.get("bez_hlasenia") != "{{ bez_hlasenia | default(false) }}"]
    assert not zle, "rutina neodovzdá voľbu bez hlásenia"
    automaticky = [a.get("id") for a in balik.get("automation", []) for k in kroky(a.get("actions"))
                   for c, u in ciele(k) if c == POVEDZ and "bez_hlasenia" in u]
    assert not automaticky, "automatizácia hovorí ako doteraz"


def test_volba_ide_celou_cestou_az_po_hlasenie():
    """Voľba ide po celej ceste: zrušenie, zastavenie, koniec zvonenia a hlásenie v ňom."""
    hovoria = hovoriace()
    assert {"redimo_domov_budik_ukonci", "redimo_domov_budik_zastav", "redimo_domov_budik_zrus", "redimo_domov_budik_nastav",
            "redimo_domov_hudba_hraj", "redimo_domov_hudba_pusti", "redimo_domov_rano_vecer_rano"} <= hovoria
    assert "redimo_domov_budik_hovor" not in hovoria                   # budík budí naliehavo, aj keď ho nastavila aplikácia


@pytest.mark.parametrize("povod", [{"bez_hlasenia": True}, {"context": z_aplikacie()}], ids=["volba", "kontext"])
def test_prehlad_z_aplikacie_sa_nerata_za_vypocuty(povod):
    d = plny_den()
    odpoved = d.spusti("redimo_domov_rano_vecer_rano", **povod)
    assert odpoved["ok"] and len(vety(odpoved["veta"])) > 3 and "Dobroslav" in odpoved["veta"]
    assert d.states(RANO) == "unknown" and not d.povedal and not d.napisal
    assert not [u for _, s, u in d.volania if s == "event.redimo_domov_rano_vecer_terminy"]
    cele = d.rano()                                                     # „dobré ráno“ nahlas ho ešte povie celý
    assert len(vety(cele)) > 3 and d.states(RANO) == "2026-01-15 07:00:00"


def test_udalost_nezrusi_medzitym_posunutu_minutku():
    from testy.test_modul_casovac import Dom, SNIMAC

    dom = Dom()
    dom.nastav("čaj", minuty=120)
    c = dom.states[SNIMAC].attributes["bezia"][0]
    dom._udalost("redimo_domov_casovac", {"zrus": {**c, "kedy": c["kedy"] - 1}})
    assert dom.bezia == [("čaj", "kuchyna")]
    dom._udalost("redimo_domov_casovac", {"zrus": c})
    assert not dom.bezia
