"""Návody posielajú človeka aj agenta len tam, kde niečo naozaj je: na súbor, príkaz, krok a modul, ktorý existuje."""

import re
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO), str(REPO / "jadro" / "kardea" / "bin")]

import kardea_domacnost  # noqa: E402
from rd import kroky  # noqa: E402

DOKUMENTY = [*REPO.glob("*.md"), *REPO.glob("docs/*.md"), *REPO.glob("jadro/moduly/*/NAVOD.md"),
             REPO / "instalacia/agenti/AGENTS.md"]
KROKY, MODULY = set(kroky.nacitaj_kroky()), set(kardea_domacnost.ZNAME_MODULY)
AGENT = (REPO / "docs/NAVOD-AGENT.md").read_text(encoding="utf-8")
ZASTUPNE = {"<krok>": "00-pripravenost", "<číslo>": "3", "<modul>": "svetla", "<id>": "svetla"}


def prikazy(text):
    """Príkazy bin/domov ako zoznamy argumentov. Nepovinné časti a presmerovaný vstup vynechá, zástupné slová vyplní."""
    for kod in re.findall(r"(?<![\w/])bin/domov ([a-z][^`\n;&'\"]*)", text):
        for p in re.sub(r"\[[^]]*\]| < .*", "", kod).split(" | "):
            casti = re.sub(r"<[^<>]+>", lambda m: ZASTUPNE.get(m[0], "x"), p).split()
            for i in range(max(c.count("|") for c in casti) + 1):     # a|b sú dva príkazy
                yield [c.split("|")[min(i, c.count("|"))] for c in casti]


@pytest.mark.parametrize("cesta", DOKUMENTY, ids=lambda c: c.relative_to(REPO).as_posix())
def test_odkazy_prikazy_a_kroky_v_dokumente_existuju(cesta, monkeypatch):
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
