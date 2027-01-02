"""Súčasti iných autorov: čo Redimo Domov šíri alebo sťahuje, pod akou licenciou a kto je autor.

Údaje sú v SUCASTI.json, súbor LICENCIE je z nich vygenerovaný. Po zmene súpisu ho obnovte z koreňa stromu:
  python3 -m rd.licencie > LICENCIE

Pôvod Redimo Domov a kontakt na vývojára sú v jadro/povod.json, číta ich povod().
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

OVERIT = "overiť"
CELY = "Celý súpis aj s textami licencií: bin/domov licencia --vsetko\n"
UVOD = """Súčasti iných autorov v Redimo Domov

Pri „overiť“ licenciu zatiaľ nikto nepotvrdil pri zdroji. Čo je v zátvorke, uvádza starší údaj, nie overenie.
"""
SKUPINY = (("Šírime spolu s programom", lambda s: s["sirime"]),
           ("Knižnice Pythonu, sťahujú sa z PyPI", lambda s: _druh(s) == "pip"),
           ("Balíky Debianu", lambda s: _druh(s) == "apt"),
           ("Ostatné programy, doplnky a modely", lambda s: True))


def nacitaj(strom) -> list:
    return json.loads((Path(strom) / "SUCASTI.json").read_text(encoding="utf-8"))["sucasti"]


def _druh(s) -> str:
    return (s["id"] or [""])[0].partition(":")[0]


def _riadok(s) -> str:
    udavana = f" (uvádza sa {s['udavana']})" if s.get("udavana") else ""
    casti = [f"- {s['nazov']}, {s['verzia']}: {s['licencia']}{udavana}", s.get("autor"), s["zdroj"], s.get("pozor")]
    return "\n  ".join(c for c in casti if c)


def autori(strom) -> str:
    """Súčasti, ktorých licencia žiada uviesť autora: to, čo šírime, a diela pod Creative Commons BY."""
    riadky = []
    for s in nacitaj(strom):
        if s.get("autor"):
            text = f" Text licencie: {s['text']}" if s.get("text") else ""
            riadky.append(f"- {s['nazov']}, {s['licencia']}. {s['autor']}.{text}")
    return "Súčasti, pri ktorých licencia žiada uviesť autora:\n" + "\n".join(riadky) + "\n"


def povod():
    """Modul s pôvodom programu (jadro/kardea/bin/kardea_povod.py). Ten istý číta aj stroj mozog, údaje sú len v jadro/povod.json."""
    cesta = Path(__file__).resolve().parents[1] / "jadro" / "kardea" / "bin" / "kardea_povod.py"
    spec = importlib.util.spec_from_file_location("rd_kardea_povod", cesta)
    modul = sys.modules.get(spec.name)
    if modul is None:
        modul = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
    return modul


def supis(strom) -> str:
    """Všetky súčasti po skupinách a za nimi úplné texty licencií toho, čo šírime."""
    zvysok, casti = nacitaj(strom), [UVOD]
    for nadpis, patri in SKUPINY:
        tieto = [s for s in zvysok if patri(s)]
        zvysok = [s for s in zvysok if not patri(s)]
        casti.append(f"{nadpis}\n\n" + "\n".join(map(_riadok, tieto)) + "\n")
    for cesta in dict.fromkeys(s["text"] for s in nacitaj(strom) if s.get("text")):
        casti.append(f"Text licencie {cesta}\n\n" + (Path(strom) / cesta).read_text(encoding="utf-8").strip() + "\n")
    return "\n".join(casti)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stdout.write(supis(Path(__file__).resolve().parent.parent))
