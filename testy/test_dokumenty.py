"""Návody posielajú človeka aj agenta len tam, kde niečo naozaj je: na súbor, príkaz, krok a modul, ktorý existuje."""

import re
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest

from testy.test_kroky import zamok_kroku  # noqa: F401

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO), str(REPO / "jadro" / "kardea" / "bin")]

import kardea_domacnost  # noqa: E402
from rd import kroky, navody  # noqa: E402

DOKUMENTY = [*REPO.glob("*.md"), *REPO.glob("docs/*.md"), *REPO.glob("docs/integracie/*.md"), *REPO.glob("jadro/moduly/*/NAVOD.md"),
             REPO / "instalacia/agenti/AGENTS.md"]
KROKY, MODULY = set(kroky.nacitaj_kroky()), set(kardea_domacnost.ZNAME_MODULY)
AGENT = (REPO / "docs/NAVOD-AGENT.md").read_text(encoding="utf-8")
DOM = (REPO / "docs/POSTAVTE-SI-DOM.md").read_text(encoding="utf-8")
ZASTUPNE = {"<krok>": "00-pripravenost", "<číslo>": "3", "<modul>": "svetla", "<id>": "svetla"}


def test_zdroje_androidu_a_ponuka_suhlasov():
    assert "(jadro/android/README.md)" in (REPO / "README.md").read_text(encoding="utf-8")
    for navod in ("NAVOD-CLOVEK", "NAVOD-AGENT", "VYDAVANIE", "UDAJE"):
        assert "bin/domov suhlasy" in (REPO / "docs" / (navod + ".md")).read_text(encoding="utf-8")


def prikazy(text):
    """Príkazy bin/domov ako zoznamy argumentov. Nepovinné časti a presmerovaný vstup vynechá, zástupné slová vyplní."""
    for kod in re.findall(r"(?<![\w/])bin/domov ([a-z][^`\n;&'\"]*)", text):
        for p in re.sub(r"\[[^]]*\]| < .*", "", kod).split(" | "):
            casti = re.sub(r"<[^<>]+>", lambda m: ZASTUPNE.get(m[0], "x"), p).split()
            for i in range(max(c.count("|") for c in casti) + 1):     # a|b sú dva príkazy
                yield [c.split("|")[min(i, c.count("|"))] for c in casti]


@pytest.mark.parametrize("cesta", DOKUMENTY, ids=lambda c: c.relative_to(REPO).as_posix())
def test_odkazy_prikazy_a_kroky_v_dokumente_existuju(cesta, monkeypatch, zamok_kroku):
    text = cesta.read_text(encoding="utf-8")
    odkazy = [o.split("#")[0] for o in re.findall(r"\]\(([^)\s]+)\)", text) if not re.match(r"https?:|mailto:|#", o)]
    assert [o for o in odkazy if not (cesta.parent / o).exists()] == []
    assert set(re.findall(r"`(\d\d-[a-z]+)`", text)) <= KROKY

    domov = module_from_spec(spec_from_loader("domov_navod", SourceFileLoader("domov_navod", str(REPO / "bin/domov"))))
    domov.__loader__.exec_module(domov)
    for meno in [m for m in vars(domov) if m.startswith("prikaz_")]:
        monkeypatch.setattr(domov, meno, lambda args: 0)          # príkaz sa len prečíta, nevykoná
    for p in prikazy(text):
        try:
            assert domov.main(p if p[1:] else [*p, "--help"]) == 0
        except SystemExit as e:
            assert e.code == 0, f"bin/domov {' '.join(p)}"
        assert p[0] not in ("over", "sprav") or not p[1:] or {p[1]} <= KROKY | {"--samo"}, p
        assert p[0] != "modul" or not p[1:] or p[2] in MODULY or p[2].startswith("doplnok_"), p


@pytest.mark.parametrize("nadpis, ma_byt", [("Tabuľka krokov", KROKY), ("Moduly", MODULY)])
def test_tabulky_v_navode_pre_agenta_su_uplne(nadpis, ma_byt):
    cast = AGENT.split(f"\n## {nadpis}\n")[1].split("\n## ")[0]
    riadky = re.findall(r"(?m)^\| `([\w-]+)` \|", cast)
    assert sorted(riadky) == sorted(ma_byt)
    if ma_byt is KROKY:                                        # agent ich má čítať v poradí, v akom ich dostane
        assert riadky == kroky.poradie(kroky.nacitaj_kroky())


@pytest.mark.parametrize("nadpis, stlpcov", [("Moduly", 6), ("Integrácie", 5)])
def test_postavte_si_dom_ma_v_tabulke_kazdy_modul_a_integraciu(nadpis, stlpcov):
    cast = DOM.split(f"\n## {nadpis}\n")[1].split("\n## ")[0]
    riadky = re.findall(r"(?m)^\| `([\w-]+)` \|(.*)\|$", cast)
    if nadpis == "Moduly":
        navod = {m: f"(../jadro/moduly/{m}/NAVOD.md)" for m in MODULY if (REPO / "jadro/moduly" / m / "NAVOD.md").is_file()}
        ma_byt = MODULY
    else:
        navod = {p["kluc"]: f"(integracie/{p['navod']})" for p in navody.zoznam()}
        ma_byt = set(navod)
    assert sorted(k for k, _ in riadky) == sorted(ma_byt)
    for kluc, zvysok in riadky:
        bunky = [b.strip() for b in zvysok.split("|")]
        assert len(bunky) == stlpcov - 1 and all(bunky), kluc      # funkcia, čo potrebuje, návod, ako sa zapne, ako sa overí
        assert kluc not in navod or navod[kluc] in zvysok, kluc


def test_postavte_si_dom_ide_od_pocitaca_po_dalsi_dom():
    casti = re.findall(r"(?m)^### (\d+)\. (.+)\n((?:(?!###).*\n)*)", DOM.split("\n## Poradie prác\n")[1].split("\n## ")[0])
    assert [c[1] for c in casti] == ["Počítač", "Základ", "Izby a ľudia", "Zariadenia", "Hlas", "Kúrenie a svetlá", "Kamery",
                                     "Aplikácia a tablet", "Členovia a súhlasy", "Zálohy a obnova",
                                     "Voliteľné časti a odovzdanie", "Ďalší dom"]
    assert [int(c[0]) for c in casti] == list(range(1, len(casti) + 1))
    for _, nazov, telo in casti:
        assert [z for z in ("**Návod:**", "**Čas:**", "**Vynechať:**", "**Hotové, keď:**") if z not in telo] == [], nazov
        assert re.search(r"\]\([^)\s]+\)", telo.split("**Čas:**")[0]), nazov     # pri každej časti odkaz na návod
    # Každý krok inštalácie patrí do niektorej časti.
    assert set(re.findall(r"`(\d\d-[a-z]+)`", DOM.split("\n## Moduly\n")[0])) == KROKY


@pytest.mark.parametrize("cesta", ["README.md", "docs/NAVOD-CLOVEK.md", "docs/POSTAVTE-SI-DOM.md"])
def test_zaciatok_navodu_ponukne_obe_cesty_a_poradie_prac(cesta):
    zaciatok = " ".join((REPO / cesta).read_text(encoding="utf-8").split("\n## Poradie prác\n")[0].split("\n## 1.")[0]
                        .split("\n## Čo má vedieť\n")[0].split())
    assert "rovnocenn" in zaciatok and "NAVOD-SAM.md" in zaciatok
    assert "POSTAVTE-SI-DOM.md" in zaciatok or cesta.endswith("POSTAVTE-SI-DOM.md")
    assert "PROMPT.md" in zaciatok or "NAVOD-CLOVEK" in cesta          # NAVOD-CLOVEK je sám cesta s agentom
