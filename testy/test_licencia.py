"""Licencia, autor a upozornenie, ktoré musí vidieť každý, kto si repozitár otvorí."""

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
# Úplné znenie GNU AGPL v3 z gnu.org, bez jedinej zmeny.
AGPL = "0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0"


def _text(cesta):
    return (REPO / cesta).read_text(encoding="utf-8")


def test_licencia_je_uplna_a_nezmenena():
    assert hashlib.sha256((REPO / "LICENSE").read_bytes().replace(b"\r\n", b"\n")).hexdigest() == AGPL


def test_program_povie_autora_licenciu_a_zaruku():
    """Oddiel 0 a 7 licencie: k autorovi a záruke sa človek dostane priamo z programu."""
    out = subprocess.run([sys.executable, str(REPO / "bin/domov"), "licencia"], capture_output=True, timeout=60)
    text = out.stdout.decode("utf-8").replace("\r\n", "\n")
    assert out.returncode == 0 and text.startswith(_text("NOTICE") + "\n")
    autor = next(r[2:] for r in _text("ADDITIONAL-TERMS.md").splitlines() if r.startswith("> Powered by"))
    assert "ZXing core, Apache-2.0. Autori ZXing" in text
    assert autor in text and "AGPL-3.0-only" in text and "bez akejkoľvek záruky" in text


@pytest.mark.parametrize("cesta", ["README.md", "PROMPT.md", "docs/NAVOD-CLOVEK.md", "docs/NAVOD-AGENT.md"])
def test_vyvojova_verzia_upozorni_skor_nez_navod_zacne(cesta):
    """Inštalácia sa začína vymazaním disku. Kým dom nie je vyskúšaný v skutočnej domácnosti, povie to každý návod hneď hore,
    aj pri podpísanom vydaní."""
    zaciatok = " ".join(_text(cesta).split("\n## ")[0].split())
    assert "ývojová verzia" in zaciatok
    if cesta == "PROMPT.md":
        assert "Bez môjho jasného „áno“ nepokračuj." in " ".join(_text(cesta).split())
