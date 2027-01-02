"""Spoločné úložisko učenia pre službu, podklady a výpis údajov."""
import contextlib
import json
import os
from pathlib import Path

SUBOR = Path("/var/lib/kardea/ucenie.json")
NAJVIAC_VIET, DRZI_DNI = 200, 30


class ChybaUcenia(Exception):
    """Veta pre človeka: čo sa stalo a čo má urobiť. Obsah vety, ktorej dom nerozumel, v nej nie je."""


def prazdny() -> dict:
    return {"v": 1, "vety": [], "dalsie": 1, "videne_do": 0, "behy": [], "ponuknute": None, "ponuknute_po": 0, "pre_siet": []}


class Ulozisko:
    """Jediný súbor. Píše doň služba aj príkaz človeka, preto sa každá zmena robí pod zámkom nad čerstvým obsahom."""

    def __init__(self, cesta: Path = SUBOR):
        self.cesta = Path(cesta)

    def citaj(self) -> dict:
        try:
            with self.cesta.open("rb") as f:
                obsah = f.read(1024 * 1024 + 1)
                if len(obsah) > 1024 * 1024:
                    raise ValueError
                s = json.loads(obsah)
            if isinstance(s, dict):
                s.setdefault("behy", [])
            if isinstance(s, dict) and set(s) == set(prazdny()) and s["v"] == 1:
                return s
        except FileNotFoundError:
            return prazdny()
        except (ValueError, TypeError):
            pass
        raise ChybaUcenia(f"Súbor {self.cesta} je poškodený, nič som v ňom nezmenila. Premenujte ho a dom začne odznova.")

    def cerstve(self, teraz):
        with self.uprav() as s:
            uprac(s, teraz)
            return s

    @contextlib.contextmanager
    def uprav(self):
        import fcntl
        self.cesta.parent.mkdir(parents=True, exist_ok=True)
        with open(self.cesta.with_suffix(".zamok"), "a", encoding="utf-8") as zamok:
            fcntl.flock(zamok, fcntl.LOCK_EX)
            s = self.citaj()
            pred = json.dumps(s)
            yield s
            if json.dumps(s) == pred:
                return
            novy = self.cesta.with_suffix(".novy")
            with open(os.open(novy, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump(s, f, ensure_ascii=False, sort_keys=True)
            os.replace(novy, self.cesta)


def uprac(s: dict, teraz: float) -> None:
    """Najviac 200 viet a 30 dní od posledného razu, keď zazneli."""
    cerstve = [v for v in s["vety"] if teraz - v["naposledy"] < DRZI_DNI * 86400]
    nechaj = {v["cislo"] for v in sorted(cerstve, key=lambda v: v["naposledy"])[-NAJVIAC_VIET:]}
    s["vety"] = [v for v in s["vety"] if v["cislo"] in nechaj]
