"""Krok 09-moduly: hlásenia, svetlá a ďalšie moduly podľa docs/MODULY.md v Home Assistante.

Krok prenesie programy a moduly na stroj mozog a spustí kardea_moduly.py. Ten z profilu vyplní zapnuté moduly, vypnuté
odstráni a poistku teploty nasadí vždy. Po moduloch nastaví hlasové jednotky v izbách
(kardea_ha_satelity.py). Čo je zapnuté, mení `bin/domov modul zapni|vypni <id>`: zmení len profil a nový
profil najprv skontroluje. V Home Assistante sa zmena prejaví až týmto krokom.
"""
from __future__ import annotations

import json

from rd.kroky import Krok, Zistenie
from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import nahrad_subor
from rd.kroky.k04_ha import rozbor_zisteni
from rd.kroky.k06_domacnost import KARDEA_BIN, NAVRH, PROFIL, ZALOHY
from rd.stroj import ChybaPrikazu

KARDEA = "/opt/kardea"
PROGRAM = f"{KARDEA}/bin/kardea_moduly.py"
SATELITY = f"{KARDEA}/bin/kardea_ha_satelity.py"
PROGRAMY = ("kardea_moduly.py", "kardea_ha_subory.py", "kardea_ha_poistky.py", "kardea_ha_povely.py",
            "kardea_ha_priprava.py", "kardea_domacnost.py", "kardea_ha_satelity.py")
PRIECINKY = ("moduly", "homeassistant")       # v repozitári pod jadro/, na stroji pod /opt/kardea/
SKUSKA = "/etc/kardea/domacnost-skuska"       # kópia profilu, na ktorej sa zmena najprv skontroluje
RADA = "Spustite krok 09-moduly."
# Moduly mimo Home Assistanta a krok, ktorý ich obsluhuje.
KROKY = {"kanal": "11-kanal", "agenti": "10-agenti", "siet": "14-siet"}


def subory_vydania() -> dict:
    """Súbory modulov a makier: cesta na stroji -> súbor v repozitári."""
    jadro = REPO / "jadro"
    return {f"{KARDEA}/{c.relative_to(jadro).as_posix()}": c for p in PRIECINKY for c in sorted((jadro / p).rglob("*"))
            if c.is_file() and c.suffix != ".pyc"}


def zavislosti(id_: str) -> tuple:
    """Moduly, ktoré modul potrebuje, a moduly, ktoré potrebujú jeho."""
    zavisi = {c.parent.name: json.loads(c.read_text(encoding="utf-8"))["zavisi"]
              for c in sorted((REPO / "jadro" / "moduly").glob("*/modul.json"))}
    return zavisi.get(id_, []), [m for m, z in zavisi.items() if id_ in z]


class Moduly(Krok):
    id = "09-moduly"
    nazov = "Moduly domácnosti"
    zavisi = ("08-hlas",)
    clovek = ("Povedzte agentovi, ktoré moduly chcete: bin/domov modul zapni alebo vypni a meno modulu. "
              "Čo sa modul pýta, doplní agent do profilu.")

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        return [z for program, co in ((PROGRAM, "Moduly ešte nie sú nasadené."),
                                      (SATELITY, "Hlasové jednotky ešte nie sú skontrolované."))
                for z in rozbor_zisteni(s.spusti([program, "over"], cas=300, over=False, cita=True).text, co, RADA)]

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        nahrad_subor(s, REPO / "jadro" / "homeassistant" / "custom_components" / "redimo_domov" / "triedenie.py",
                     f"{KARDEA}/bin/triedenie.py", 0o644)
        for meno in PROGRAMY:
            nahrad_subor(s, REPO / "jadro" / "kardea" / "bin" / meno, f"{KARDEA}/bin/{meno}", 0o755)
        self._prenes(s)
        k.zapis("Nasadzujem moduly do Home Assistanta. Ak ich neprijme, ostanú doterajšie.")
        zle = [z for program, cas in ((PROGRAM, 900), (SATELITY, 600))
               for z in rozbor_zisteni(s.spusti([program, "nastav"], cas=cas, over=False).text,
                                       f"Program {program} nedokončil nasadenie.", RADA) if not z.ok]
        if zle:
            raise ChybaPrikazu(" ".join(f"{z.co} {z.rada}" for z in zle))

    def _prenes(self, s) -> None:
        """Prenesie moduly a zmaže len to, čo z modulu tohto vydania vypadlo. Cudzie priečinky nechá tak."""
        subory = subory_vydania()
        priecinky = sorted({c.rpartition("/")[0] for c in subory})
        s.spusti(["install", "-d", "-m", "755", *priecinky])
        for ciel, zdroj in subory.items():
            nahrad_subor(s, zdroj, ciel, 0o644)
        moduly = [p for p in priecinky if p.startswith(f"{KARDEA}/moduly/")]
        su = s.spusti(["find", *moduly, "-type", "f"], cita=True).text.splitlines() if moduly else []
        stare = [c for c in su if c not in subory]
        if stare:
            s.spusti(["rm", "-f", "--", *stare])

    # --- zapnutie a vypnutie modulu -------------------------------------------

    def prepni(self, k, id_: str, zapnut: bool) -> int:
        """Zmení modul v profile. Vráti 0, 1 keď sa to nedá, 2 keď taký modul nie je."""
        s = k.stroje["mozog"]
        if s.spusti(["test", "-f", f"{NAVRH}/domacnost.json"], over=False, cita=True).kod == 0:
            k.zapis("Čaká návrh profilu, ktorý by zmenu prepísal. Najprv ho potvrďte: bin/domov prijmi-profil. "
                    "Modul môžete zmeniť aj priamo v návrhu.")
            return 1
        try:
            dane = json.loads(s.citaj(f"{PROFIL}/domacnost.json"))
            doteraz = dane["moduly"].get(id_)
        except (OSError, ChybaPrikazu, ValueError, KeyError, AttributeError, TypeError):
            k.zapis("Profil domácnosti chýba alebo sa nedá prečítať. Spustite krok 06-domacnost.")
            return 1
        if doteraz is not zapnut:
            dane["moduly"][id_] = zapnut
            kod = self._zapis_profil(k, s, json.dumps(dane, ensure_ascii=False, indent=2) + "\n")
            if kod:
                return kod
        if id_ not in KROKY:
            kedy = "V Home Assistante sa to prejaví po príkaze bin/domov sprav 09-moduly."
        else:                                 # vypnutie urobí bin/domov hneď
            kedy = f"Dokončite to príkazom bin/domov sprav {KROKY[id_]}." if zapnut else ""
        k.zapis(f"Modul {id_} je v profile {'zapnutý' if zapnut else 'vypnutý'}. "
                f"{self._suvisi(id_, zapnut, dane['moduly'])}{kedy}".rstrip())
        return 0

    def _suvisi(self, id_: str, zapnut: bool, moduly: dict) -> str:
        """Čo ďalšie treba zapnúť alebo čo prestane fungovať."""
        potrebuje, potrebuju = zavislosti(id_)
        if zapnut:
            chyba = [m for m in potrebuje if not moduly.get(m)]
            return f"Potrebuje aj {', '.join(chyba)}, zapnite ho tiež. " if chyba else ""
        prestanu = [m for m in potrebuju if moduly.get(m)]
        return f"Bez neho nebude fungovať {', '.join(prestanu)}. " if prestanu else ""

    def _zapis_profil(self, k, s, obsah: str) -> int:
        """Zmena sa skontroluje na kópii, doterajší profil sa odloží a až potom sa zapíše."""
        s.spusti(["rm", "-rf", SKUSKA])
        try:
            s.spusti(["cp", "-a", PROFIL, SKUSKA])
            s.zapis(f"{SKUSKA}/domacnost.json", obsah, prava=0o640, vlastnik="root:kardea")
            out = s.spusti(["python3", "-I", KARDEA_BIN, "over", SKUSKA], over=False, cita=True)
        finally:
            s.spusti(["rm", "-rf", SKUSKA], over=False)
        if out.kod:
            k.zapis(f"Profil by po zmene nebol platný, ostáva, ako bol:\n{out.text.strip()}")
            return 2 if "neznámy modul" in out.text else 1
        cas = s.spusti(["date", "+%Y%m%d-%H%M%S"], cita=True).text.strip()
        if not cas:
            raise ChybaPrikazu(f"Stroj {s.meno} nepovedal čas, záloha profilu nevznikla a profil sa nezmenil. Zopakujte to.")
        s.spusti(["mkdir", "-p", ZALOHY])
        s.spusti(["cp", "-a", PROFIL, f"{ZALOHY}/{cas}"])
        s.zapis(f"{PROFIL}/domacnost.json", obsah, prava=0o640, vlastnik="root:kardea")
        return 0


KROK = Moduly()
