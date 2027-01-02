"""Pôvod a kontakt na vývojára: jediný zdroj jadro/povod.json a každé miesto, ktoré ho ukazuje.

Meno autora tu nie je napísané, skúšky ho berú z jadro/povod.json a z právnych súborov v koreni.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from rd import licencie
from rd.kroky import k09_moduly as k09
from rd.kroky import k15_aplikacia as k15

REPO = Path(__file__).resolve().parents[1]
POVOD = json.loads((REPO / "jadro" / "povod.json").read_text(encoding="utf-8"))
VERZIA = (REPO / "VERZIA").read_text(encoding="utf-8").strip()
PRAVNE = ("NOTICE", "ADDITIONAL-TERMS.md", "TRADEMARKS.md")           # tam je autor ručne, licencia to žiada
PRODUKT = ("bin", "rd", "jadro", "nastroje", "docs", "instalacia", "domacnost-vzor", "schema", "skusky", "podpora", "testy")
p = licencie.povod()


def test_jediny_zdroj_ma_presne_udaje():
    assert tuple(POVOD) == p.POLIA and p.udaje() == POVOD
    assert (POVOD["nazov"], POVOD["web"], POVOD["kontakt"]) == ("Redimo Domov", "https://redimo.sk", "https://redimo.sk/kontakt/")
    assert POVOD["licencia"] == "AGPL-3.0" and POVOD["dodatky"] == "ADDITIONAL-TERMS.md" and (REPO / POVOD["dodatky"]).is_file()
    assert POVOD["podpis"] == "Redimo Domov – Redimo.sk"
    # Vývojár je v presnom tvare, v akom ho uvádzajú právne súbory.
    autor = next(r for r in (REPO / "ADDITIONAL-TERMS.md").read_text(encoding="utf-8").splitlines() if r.startswith("> Powered by"))
    assert f" – {POVOD['vyvojar']} – " in autor and POVOD["vyvojar"].endswith(" – REDIMO")
    assert f"Copyright (C) 2026 {POVOD['vyvojar']}" in (REPO / "NOTICE").read_text(encoding="utf-8")
    text = json.dumps(POVOD, ensure_ascii=False)                       # e-mail, telefón ani adresa sa neuvádzajú
    assert "@" not in text and not re.search(r"\d{4,}", text)


def test_nikde_inde_sa_udaje_neopisuju():
    """Okrem jadro/povod.json a právnych súborov v koreni meno vývojára v produkte nie je. Ostatné miesta ho berú z modulu."""
    nasiel = []
    for cesta in [*(REPO / d for d in PRODUKT), *REPO.glob("*.md")]:
        for subor in [cesta] if cesta.is_file() else cesta.rglob("*"):
            if subor.is_file() and "__pycache__" not in subor.parts and subor.name not in PRAVNE and subor != REPO / "jadro/povod.json":
                if POVOD["vyvojar"].encode() in subor.read_bytes():
                    nasiel.append(subor.relative_to(REPO).as_posix())
    assert nasiel == []


def test_prikaz_o_programe_a_jeho_json():
    def domov(*volby):
        return subprocess.run([sys.executable, str(REPO / "bin/domov"), "o-programe", *volby], capture_output=True, timeout=60)
    out = domov()
    text = out.stdout.decode("utf-8").replace("\r\n", "\n")
    assert out.returncode == 0 and text == p.text()
    for pole in ("nazov", "vyvojar", "web", "kontakt", "licencia", "dodatky"):
        assert POVOD[pole] in text, pole
    assert f"verzia {VERZIA}" in text
    out = domov("--json")
    assert out.returncode == 0 and json.loads(out.stdout) == {"id": "o-programe", **POVOD, "verzia": VERZIA}


def test_pokyny_pre_agenta_na_prikaz_len_odkazu():
    agents = (REPO / "AGENTS.md").read_text(encoding="utf-8")
    assert "bin/domov o-programe" in agents and "jadro/povod.json" in agents and POVOD["vyvojar"] not in agents
    assert "domov o-programe" in (REPO / "bin/domov").read_text(encoding="utf-8").split('"""')[1]


def test_opis_uzla_a_odpoved_hlasu_nesu_len_povod():
    assert p.opis_uzla() == {"produkt": POVOD["nazov"], "povod": POVOD["web"]}
    odpovede = p.odpovede()
    assert set(odpovede) == {"sk", "cs", "en"} and len(set(odpovede.values())) == 3
    for veta in odpovede.values():
        assert all(POVOD[k] in veta for k in ("nazov", "vyvojar", "web", "kontakt"))
    balik = (REPO / "jadro/moduly/hlas/balicek.yaml.tpl").read_text(encoding="utf-8")
    assert all(f"povod.{j} | y" in balik for j in odpovede) and "RedimoDomovHlasPovod:" in balik


def _strom(koren, kam_povod, kam_verzia):
    program = koren / "bin" / "kardea_povod.py" if kam_povod == "vedla_bin" else koren / "jadro/kardea/bin/kardea_povod.py"
    program.parent.mkdir(parents=True)
    shutil.copy(REPO / "jadro/kardea/bin/kardea_povod.py", program)
    if kam_povod:
        povod = koren / "povod.json" if kam_povod == "vedla_bin" else koren / "jadro/povod.json"
        povod.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / "jadro/povod.json", povod)
    (koren / kam_verzia).write_text(VERZIA + "\n", encoding="utf-8")
    return program


def _precitaj(program):
    kod = "import json, sys; sys.path.insert(0, sys.argv[1]); import kardea_povod as p; print(json.dumps(p.pre_aplikaciu()))"
    return subprocess.run([sys.executable, "-I", "-c", kod, str(program.parent)], capture_output=True, text=True, encoding="utf-8",
                          timeout=60)


@pytest.mark.parametrize("rozlozenie", ["mozog", "aplikacia"])
def test_na_stroji_najde_povod_a_bez_neho_zlyha(tmp_path, rozlozenie):
    """Rozloženie, aké urobia kroky 09-moduly (/opt/kardea) a 15-aplikacia (/opt/redimo-app)."""
    kam_povod, kam_verzia = ("vedla_bin", "VERZIA") if rozlozenie == "mozog" else ("jadro", "VERZIA")
    r = _precitaj(_strom(tmp_path / "s", kam_povod, kam_verzia))
    assert r.returncode == 0 and json.loads(r.stdout) == {**POVOD, "verzia": VERZIA}, r.stderr
    r = _precitaj(_strom(tmp_path / "bez", None, kam_verzia))
    assert r.returncode == 1 and "ChybaPovodu" in r.stderr


def test_kroky_prenesu_povod_na_stroje():
    assert set(k09.POVOD) == {"povod.json", "kardea/bin/kardea_povod.py"}
    assert {"jadro/povod.json", "jadro/kardea/bin/kardea_povod.py", "VERZIA"} <= set(k15.PROGRAMY)
    vydaj = (REPO / "nastroje/vydaj.py").read_text(encoding="utf-8")
    assert 'POVOD = "jadro/povod.json"' in vydaj and 'supis["povod"]' in vydaj


def test_zly_tvar_povodu_je_chyba(tmp_path):
    program = _strom(tmp_path / "s", "jadro", "VERZIA")
    povod = tmp_path / "s/jadro/povod.json"
    for zle in ({**POVOD, "email": "x"}, {k: v for k, v in POVOD.items() if k != "kontakt"}, {**POVOD, "web": "http://redimo.sk"},
                {**POVOD, "vyvojar": " "}, []):
        povod.write_text(json.dumps(zle, ensure_ascii=False), encoding="utf-8")
        r = _precitaj(program)
        assert r.returncode == 1 and "ChybaPovodu" in r.stderr, zle
