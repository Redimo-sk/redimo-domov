"""Návody integrácií a inštalácia bez agenta.

Každá integrácia zo zoznamu má úplný návod, každý modul je niekde uvedený, návod bez agenta ide presne po krokoch inštalácie a
bin/domov navod ich vypíše aj bez strojov domácnosti. Odkazy, príkazy a kroky v týchto dokumentoch stráži test_dokumenty.py.
"""
import json
import re
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO), str(REPO / "jadro" / "kardea" / "bin")]

import kardea_domacnost  # noqa: E402
from rd import kroky, navody, suhlasy  # noqa: E402

ZOZNAM = navody.zoznam()
KLUCE = [p["kluc"] for p in ZOZNAM]
KROKY = kroky.nacitaj_kroky()
SAM = (REPO / "docs" / "NAVOD-SAM.md").read_text(encoding="utf-8")
ZNACKY = ("**Čo urobíte:**", "**Príkaz alebo obrazovka:**", "**Čo máte vidieť:**", "**Keď to nevidíte:**", "**Ako sa vrátiť:**")
DATUM = re.compile(r"\b\d{1,2}\. \d{1,2}\. 20\d\d\b")


def test_zoznam_ma_pevny_tvar_a_pozna_len_skutocne_veci():
    assert len(KLUCE) == len(set(KLUCE)) and KLUCE
    moduly, suhlas = set(kardea_domacnost.ZNAME_MODULY), set(suhlasy.otazky()) | {suhlasy.SIET}
    for p in ZOZNAM:
        assert set(p) == set(navody.POLIA), p["kluc"]
        assert re.fullmatch(r"[a-z][a-z0-9_]*", p["kluc"]) and p["navod"] == p["kluc"] + ".md"
        assert all(isinstance(p[k], str) and p[k].strip() for k in ("nazov", "na_co", "obrazovka", "udaje")), p["kluc"]
        assert p["ucet"] is None or isinstance(p["ucet"], str) and p["ucet"].strip()
        assert p["internet"] in ("nie", "instalacia", "volitelne", "ano") and p["platba"] in ("nie", "podla_vyrobcu", "ano")
        assert set(p["moduly"]) <= moduly and set(p["kroky"]) <= set(KROKY) and set(p["suhlas"]) <= suhlas, p["kluc"]
        assert p["moduly"] or p["kroky"], p["kluc"]                  # každá integrácia má v dome miesto


def test_kazdy_modul_jadra_je_v_zozname():
    uvedene = {m for p in ZOZNAM for m in p["moduly"]}
    jadro = {c.parent.name for c in (REPO / "jadro" / "moduly").glob("*/modul.json")}
    assert jadro and jadro - uvedene == set()


@pytest.mark.parametrize("kluc", KLUCE)
def test_navod_ma_vsetky_casti_neprazdne(kluc):
    p = navody.polozka(kluc)
    text = navody.navod(p)
    casti = navody.casti(text)
    assert text.startswith("# ") and list(casti) == list(navody.CASTI)
    assert [c for c, telo in casti.items() if not telo] == []
    overene = " ".join(casti["Overené"].split())                     # riadky v Markdowne sa zalamujú
    assert navody.NEOVERENE in overene.lower() or DATUM.search(overene)


def test_priecinok_nema_navod_mimo_zoznamu_a_prehlad_ma_kazdy():
    subory = {c.name for c in navody.PRIECINOK.glob("*.md")} - {"README.md"}
    assert subory == {p["navod"] for p in ZOZNAM}
    prehlad = (navody.PRIECINOK / "README.md").read_text(encoding="utf-8")
    assert [k for k in KLUCE if f"[{k}]({k}.md)" not in prehlad] == []


# Hlas, zvuk, obraz a televízor: súhlasy, bez ktorých časť nebeží, a návody, kde agent siahne na citlivé zariadenie.
MEDIA = {"esphome_hlas": {"prepis_uctom", "pocuvanie_po_odpovedi", "mlcanie"}, "wyoming": set(),
         "google_cloud": {"prepis_uctom", "prirodzeny_hlas"}, "google_cast": set(), "music_assistant": set(), "dlna": set(),
         "android_tv_remote": {"tv_pozeranie"}, "tcl": {"tv_pozeranie"}, "smartthings": {"tv_pozeranie"},
         "jellyfin": {"filmy", "filmy_historia", "filmy_ai"}, "go2rtc": {"obraz_kamery", "osoba_pri_dverach"},
         "kamera_rtsp_onvif": {"obraz_kamery", "osoba_pri_dverach"}, "frigate": {"obraz_kamery", "osoba_pri_dverach"}}
CITLIVE = {"esphome_hlas", "smartthings", "go2rtc", "kamera_rtsp_onvif", "frigate"}


@pytest.mark.parametrize("kluc", MEDIA)
def test_navod_hlasu_a_obrazu_vysvetli_kazdy_suhlas_a_bezpecnost(kluc):
    p = navody.polozka(kluc)
    assert p is not None and MEDIA[kluc] <= set(p["suhlas"])
    casti = navody.casti(navody.navod(p))
    assert [s for s in p["suhlas"] if f"`{s}`" not in casti["Súkromie a čo odchádza von"]] == []
    assert kluc not in CITLIVE or "[README.md](README.md)" in casti["Postup pre agenta"]


# Zariadenia a domáca sieť: súhlasy, bez ktorých časť nebeží, a návody pre zariadenia, ktoré môžu ublížiť (kúrenie, plyn, voda,
# zámky, brána, 230 V). Tie musia povedať hranice, prácu odborníka a že agent na citlivé zariadenie nesiahne.
ZARIADENIA = {"tuya": set(), "localtuya": set(), "sonoff_ewelink": set(), "broadlink": set(), "xiaomi": set(), "lg_thinq": set(),
              "roomba": set(), "zigbee": set(), "mqtt": set(), "meteostanica": set(), "kurenie_izby": {"mraz_cykly"},
              "victron": set(), "tlaciaren_ipp": set(), "adguard": set(), "ping_smerovac": {"pritomnost"},
              "merace_energii": set(), "sprava_budovy": set()}
NEBEZPECNE = {"tuya", "localtuya", "sonoff_ewelink", "broadlink", "zigbee", "mqtt", "kurenie_izby", "victron", "merace_energii",
              "sprava_budovy"}


@pytest.mark.parametrize("kluc", ZARIADENIA)
def test_navod_zariadenia_a_siete_vysvetli_suhlas_a_bezpecne_hranice(kluc):
    p = navody.polozka(kluc)
    assert p is not None and ZARIADENIA[kluc] <= set(p["suhlas"])
    text = navody.navod(p)
    casti = navody.casti(text)
    assert [s for s in p["suhlas"] if f"`{s}`" not in casti["Súkromie a čo odchádza von"]] == []
    if kluc in NEBEZPECNE:
        assert "**Bezpečnostné hranice:**" in text and "**Odborník:**" in text
        assert "[README.md](README.md)" in casti["Postup pre agenta"]


# Účty a služby: kde si človek vytvorí vlastný prístup, najmenšie oprávnenia, že kľúč zadáva sám a patrí do trezoru, cena a
# odvolanie. Hlasoví asistenti v cloude navyše nesmú dostať citlivé zariadenia.
UCTY = {"google_kalendar": {"osobny_kalendar"}, "google_disk": set(), "google_fotky": set(), "google_pocasie": {"ovzdusie"},
        "cas_cesty": set(), "google_asistent": set(), "alexa": set(), "youtube": set(), "miestne_zoznamy": set(),
        "ucty_ai": {"prepis_uctom", "prirodzeny_hlas", "pamat_vyznam"}, "ha_aplikacia": {"pritomnost_aplikacia", "poloha"},
        "aplikacia_redimo": {"tablet_pin", "tablet_zobudenie", "pozadie_spravy"}}
PRISTUP = ("**Kde si vytvoríte prístup:**", "**Najmenšie oprávnenia:**", "**Kľúč zadávate sami:**", "**Cena:**")
ASISTENTI_V_CLOUDE = {"google_asistent", "alexa"}


@pytest.mark.parametrize("kluc", UCTY)
def test_navod_uctu_povie_pristup_opravnenia_kluc_cenu_a_odvolanie(kluc):
    p = navody.polozka(kluc)
    assert p is not None and UCTY[kluc] <= set(p["suhlas"])
    casti = navody.casti(navody.navod(p))
    assert [z for z in PRISTUP if z not in casti["Čo potrebujete"]] == []
    assert "trezor" in casti["Čo potrebujete"].split("**Kľúč zadávate sami:**")[1].split("\n- ")[0]
    assert "**Odvolanie prístupu:**" in casti["Ako to odpojiť a vymazať"]
    assert [s for s in p["suhlas"] if f"`{s}`" not in casti["Súkromie a čo odchádza von"]] == []
    if kluc in ASISTENTI_V_CLOUDE:
        assert p["kroky"] == ["08-hlas"] and "[README.md](README.md)" in casti["Postup pre agenta"]
        assert "nikdy" in casti["Na čo to je"] and "potvrdenie príde do telefónu" in casti["Nastavenie v Redimo Domov"]


def test_poistky_hlasu_poznaju_asistentov_v_cloude_z_navodov():
    """Google Asistent a Alexa sú v návodoch chránené len preto, že poistky a strážca ich poznajú."""
    import kardea_ha_poistky
    assert {"cloud.google_assistant", "cloud.alexa"} <= set(kardea_ha_poistky.ASISTENTI)


def test_navod_uctov_ai_pozna_presne_poskytovatelov_brany():
    import kardea_brana_config as brana
    text = navody.navod(navody.polozka("ucty_ai"))
    assert set(re.findall(r"\b[A-Z]+_API_KEY\b", text)) == set(brana.POSKYTOVATELIA)
    assert [meno for meno, _ in brana.POSKYTOVATELIA.values() if meno not in text] == []
    # Miestny jazykový model brána nepozná, návod to preto musí povedať.
    assert not any(m.startswith(("ollama", "ollama_chat")) for _, modely in brana.POSKYTOVATELIA.values() for m in modely.values())
    assert "miestny jazykový model táto verzia nepodporuje" in " ".join(text.split()).lower()


def test_prehlad_zavazuje_odbornika_pri_nebezpecnych_zariadeniach():
    bezpecnost = (navody.PRIECINOK / "README.md").read_text(encoding="utf-8").split("## Bezpečnosť vo všetkých integráciách\n")[1]
    bezpecnost = bezpecnost.split("\n## ")[0]
    assert "odborník" in bezpecnost and "Bezpečnostné hranice" in bezpecnost and "Odborník" in bezpecnost


def test_navod_bez_agenta_ide_po_krokoch_instalacie():
    assert re.findall(r"(?m)^### Krok `(\d\d-[a-z]+)`", SAM) == kroky.poradie(KROKY)
    casti = re.split(r"(?m)^### ", SAM)
    for cast in [c for c in casti if c.startswith("Krok `")]:
        assert [z for z in ZNACKY if z not in cast] == [], cast.splitlines()[0]
    assert "ývojová verzia" in SAM.split("\n## ")[0]                  # vymazanie disku sa povie skôr, než návod začne
    for navod in ("NAVOD-CLOVEK.md", "integracie/README.md"):
        assert "NAVOD-SAM.md" in (REPO / "docs" / navod).read_text(encoding="utf-8")


def _domov():
    domov = module_from_spec(spec_from_loader("domov_navody", SourceFileLoader("domov_navody", str(REPO / "bin" / "domov"))))
    domov.__loader__.exec_module(domov)
    return domov


def test_prikaz_navod_ide_bez_strojov_domacnosti(monkeypatch, capsys):
    domov = _domov()
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: pytest.fail("návod nepotrebuje stroje domácnosti"))
    assert domov.main(["navod"]) == 0
    von = capsys.readouterr().out
    assert [k for k in KLUCE if f"\n{k} " not in "\n" + von] == [] and "bin/domov navod <kľúč>" in von

    assert domov.main(["navod", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "navod", "integracie": ZOZNAM}

    p = navody.polozka("ucty_ai")
    assert domov.main(["navod", "ucty_ai"]) == 0 and capsys.readouterr().out == navody.navod(p)
    assert domov.main(["navod", "ucty_ai", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "navod", **p, "text": navody.navod(p)}


@pytest.mark.parametrize("kluc", ["nieco", "../ZMENY", "README", "zoznam"])
def test_neznamy_kluc_je_chybne_pouzitie_a_subor_mimo_zoznamu_sa_necita(kluc, capsys):
    assert _domov().main(["navod", kluc]) == 2
    von = capsys.readouterr()
    assert von.out == "" and "Neznáma integrácia" in von.err and "home_assistant" in von.err
