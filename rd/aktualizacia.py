"""Domácnosť sa aktualizuje sama a vie sa vrátiť. Pravidlá sú v docs/VYDAVANIE.md.

Beží na počítači s Proxmoxom ako root, raz za hodinu ho spustí časovač. Pred každou zmenou je overený podpis,
snímka strojov a zápis v súbore stavu (`rozrobene`). Kto zápis po reštarte nájde, dokončí návrat:
  faza "snimka"     na strojoch sa ešte nič nezmenilo, stačí upratať
  faza "nasadzuje"  treba zapnúť predošlú verziu a vrátiť snímku
  faza "vratene"    snímka je vrátená, chýba len kontrola; druhý raz sa nevracia, zmazala by nové údaje
"""
from __future__ import annotations

import contextlib
import glob
import hashlib
import json
import os
import random
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from rd import kroky as K
from rd import vydanie, zaloha
from rd.kontext import ChybaNastavenia
from rd.kroky.k02_mozog import volne_bajty
from rd.kroky.k03_trezor import nahrad_subor
from rd.stroj import ChybaPrikazu
from rd.vydanie import ChybaPodpisu, ChybaVydania, StaryZoznam, cas_z_textu

KOREN = "/opt/redimo-domov"
KLUCE = str(Path(__file__).resolve().parent / "kluce")
NASTAVENIE_SUBOR = "/etc/redimo-domov/aktualizacie.json"
STAV_SUBOR = "/var/lib/redimo-domov/aktualizacie.json"
ZAMOK = "/run/redimo-domov-aktualizacia.lock"
POVEDANE = "/run/redimo-domov-aktualizacia.povedane"      # náhradná poznámka, keď sa stav nedá zapísať

PREDVOLENE = {"bezpecnostne": True, "funkcne": True, "adresa": "", "kanal": "stabilne",
              "okno": ["09:00", "20:00"], "odlozene_do": None}
DRUHY = {"bezpecnostne": "Bezpečnostné opravy", "funkcne": "Funkčné aktualizácie"}

HODINA, DEN = 3600, 86400
PREDSTIH = {"bezpecnostne": HODINA, "funkcne": DEN}       # koľko času má človek na odloženie
PORUCHA_PO, PORUCHA_ZNOVA = 3 * DEN, 7 * DEN              # krátky výpadok človeka netrápi
MAX_ZOZNAM, MAX_PODPIS, MAX_SUPIS = 1024 ** 2, 4096, 5 * 1024 ** 2
REZERVA = 200 * 1024 ** 2
POKUSY_KONTROLY, POKUSY_KROKU, PAUZA = 10, 3, 60          # služby po zmene nabiehajú niekoľko minút

BIN_V_REPO = Path(__file__).resolve().parents[1] / "jadro" / "kardea" / "bin"
UPOZORNENIE, POKOJ = "kardea_ha_upozornenie.py", "kardea_ha_pokoj.py"
NA_STROJI = "/opt/kardea/bin/"
ID_UPOZORNENIA = "redimo_domov_aktualizacia"

NADPIS = "Aktualizácia domácnosti"
AKO_ODLOZIT = ("Nemusíte robiť nič. Ak sa vám to nehodí, povedzte agentovi, nech aktualizáciu odloží alebo vypne "
               "(bin/domov aktualizacie odlozit 7).")
VETY = {
    "siet": "Domácnosť sa teraz nevie dostať k aktualizáciám; všetko ostatné funguje ďalej, skontrolujte prosím "
            "internet.",
    "stary": "Domácnosť sa teraz nevie dostať k aktuálnemu zoznamu aktualizácií; všetko funguje ďalej a skúša to "
             "znova sama.",
    "overenie": "Aktualizáciu sa nepodarilo overiť, preto sa nenainštalovala; všetko funguje ďalej na doterajšej verzii.",
    "miesto": "Na počítači nie je dosť miesta na aktualizáciu; všetko funguje ďalej, povedzte prosím agentovi, nech "
              "miesto uvoľní.",
    "zaloha": "Pred aktualizáciou sa nedala urobiť záloha, preto sa nenainštalovala; povedzte prosím agentovi, nech "
              "pozrie zálohy.",
    "nastavenie": "V nastavení aktualizácií je chyba, preto sa neinštalujú; povedzte prosím agentovi, nech ho opraví.",
    "pokoj": "Aktualizácia čaká na chvíľu, keď doma nič nebeží; ak ju chcete hneď, povedzte agentovi, nech ju spustí.",
    "navrat": "Aktualizácia sa nepodarila a návrat na predošlú verziu ešte nie je dokončený; každú hodinu sa skúša "
              "znova, povedzte to prosím agentovi.",
    "ine": "Aktualizácia sa zatiaľ nedá nainštalovať; všetko funguje ďalej na doterajšej verzii, povedzte to "
           "prosím agentovi.",
}
PREKAZKY = {"alarm": "alarm je spustený alebo sa práve zapína", "rozhovor": "niekto sa práve rozpráva s Kardeou",
            "casovac": "beží časovač", "nezname": "Home Assistant neodpovedá, preto sa nedá overiť, či je doma pokoj"}


class ChybaAktualizacie(ChybaPrikazu):
    """Aktualizácia nemôže pokračovať; správa hovorí prečo."""


class MaloMiesta(ChybaAktualizacie):
    pass


class NovaVerziaNejde(ChybaAktualizacie):
    """Nová verzia sa na tomto počítači ani nespustí. Na strojoch sa nič nezmenilo."""


class PraveBezi(ChybaAktualizacie):
    pass


CHYBY = (ChybaPrikazu, ChybaVydania, ChybaNastavenia, OSError)


@dataclass(frozen=True)
class Vysledok:
    kod: int
    text: str
    udaje: dict = field(default_factory=dict)


# --- súbory nastavenia a stavu ------------------------------------------------

def _zapis_json(cesta: str, data: dict) -> None:
    """Zápis prežije aj výpadok prúdu hneď po ňom, inak by sa prerušená aktualizácia nespoznala."""
    priecinok = os.path.dirname(cesta)
    os.makedirs(priecinok, exist_ok=True)
    docasny = f"{cesta}.docasny"
    with open(docasny, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(docasny, cesta)
    fd = os.open(priecinok, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def nacitaj_stav() -> dict:
    """Poškodený stav je chyba: môže v ňom byť zápis o prerušenej aktualizácii."""
    try:
        with open(STAV_SUBOR, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ChybaAktualizacie(f"Súbor {STAV_SUBOR} sa nedá prečítať. Pozrite ho a poškodený premenujte.")
    return data


def zapis_stav(**zmeny) -> None:
    """Naraz zmení uvedené záznamy; hodnota None záznam odstráni."""
    _zapis_json(STAV_SUBOR, {k: v for k, v in {**nacitaj_stav(), **zmeny}.items() if v is not None})


def _minuty(text) -> int:
    m = re.fullmatch(r"([01][0-9]|2[0-3]):([0-5][0-9])", text) if isinstance(text, str) else None
    if not m:
        raise ValueError(text)
    return int(m[1]) * 60 + int(m[2])


def nacitaj_nastavenie() -> dict:
    """Nastavenie aktualizácií doplnené o predvolené hodnoty. Preklep je chyba, nie tiché zapnutie."""
    try:
        with open(NASTAVENIE_SUBOR, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    except ValueError as e:
        raise ChybaNastavenia(f"Súbor {NASTAVENIE_SUBOR} nie je čitateľný JSON ({e}). Opravte ho.") from None

    def zle(co):
        return ChybaNastavenia(f"V {NASTAVENIE_SUBOR}: {co}")
    if not isinstance(data, dict) or set(data) - set(PREDVOLENE):
        raise zle(f"povolené sú len kľúče {sorted(PREDVOLENE)}.")
    n = {**PREDVOLENE, **data}
    if not all(isinstance(n[d], bool) for d in DRUHY):
        raise zle("'bezpecnostne' a 'funkcne' musia byť true alebo false.")
    if not isinstance(n["adresa"], str) or (n["adresa"] and not re.fullmatch(
            r"https://[^\s/@?#]+/(?:[^\s?#]*/)?|/(?:[^\0\n]*)", n["adresa"])):
        raise zle("'adresa' musí byť https://…/ s lomkou na konci, alebo celá cesta k miestnemu priečinku.")
    if n["kanal"] not in vydanie.KANALY:
        raise zle(f"'kanal' musí byť jeden z {list(vydanie.KANALY)}.")
    try:
        od, do = (_minuty(t) for t in n["okno"])
        # Časovač beží raz za hodinu s posunom, do užšieho okna by nemusel trafiť.
        if not 120 <= (do - od) % 1440:
            raise ValueError
    except (TypeError, ValueError):
        raise zle("'okno' musí byť [\"HH:MM\", \"HH:MM\"] dlhé aspoň dve hodiny.") from None
    if n["odlozene_do"] is not None:
        try:
            cas_z_textu(n["odlozene_do"])
        except ChybaVydania as e:
            raise zle(f"'odlozene_do': {e}") from None
    return n


def nastav_druh(druh: str, zapnut: bool) -> Vysledok:
    _zapis_json(NASTAVENIE_SUBOR, {**nacitaj_nastavenie(), druh: zapnut})
    text = f"{DRUHY[druh]} sú {'zapnuté' if zapnut else 'vypnuté'}."
    if not zapnut:
        text += (" Bezpečnostné opravy to nemení." if druh == "funkcne" else "") + " Zapnúť ich môžete kedykoľvek."
    return Vysledok(0, text, {druh: zapnut})


def odloz(dni: int, teraz: float) -> Vysledok:
    if not 1 <= dni <= 14:
        raise ChybaNastavenia("Odložiť sa dá o 1 až 14 dní.")
    do = time.gmtime(teraz + dni * DEN)
    kolko = "1 deň" if dni == 1 else f"{dni} dni" if dni < 5 else f"{dni} dní"
    n = {**nacitaj_nastavenie(), "odlozene_do": time.strftime("%Y-%m-%dT%H:%M:%SZ", do)}
    _zapis_json(NASTAVENIE_SUBOR, n)
    return Vysledok(0, f"Aktualizácie sú odložené o {kolko}, do {do.tm_mday}. {do.tm_mon}. {do.tm_year}. Potom sa "
                       f"nainštalujú samy.", {"odlozene_do": n["odlozene_do"]})


# --- výber vydania ------------------------------------------------------------

def druh(v) -> str:
    return "bezpecnostne" if v.zavaznost == "bezpecnostna" else "funkcne"


def _novsia(a: str, b: str) -> bool:
    return vydanie._cisla(a) > vydanie._cisla(b)


def ponuka(zoznam, verzia: str, kanal: str, cislo: int) -> list:
    """Vydania novšie než `verzia`, ktoré už naša domácnosť smie nasadiť, od najstaršieho."""
    kanaly = ("stabilne",) if kanal == "stabilne" else vydanie.KANALY
    nase = [v for v in zoznam.vydania if v.kanal in kanaly and cislo < v.podiel and _novsia(v.verzia, verzia)]
    return sorted(nase, key=lambda v: vydanie._cisla(v.verzia))


def dosiahnutelne(vydania: list, verzia: str) -> list:
    return [v for v in vydania if not _novsia(v.najstarsia, verzia)]


def samostatne(vydania: list, n: dict, zlyhane: list) -> list:
    """Čo sa smie nasadiť samo: len zapnuté druhy a nič, čo tu už neprešlo. Po neúspechu sa čaká na novšie."""
    return [v for v in vydania if n[druh(v)] and v.verzia not in zlyhane
            and (druh(v) == "bezpecnostne" or not any(_novsia(z, v.verzia) for z in zlyhane))]


def vyber(vydania: list):
    """Najnovšie z dosiahnuteľných. Bezpečnostná oprava má prednosť, nesmie čakať na upozornenie deň vopred."""
    opravy = [v for v in vydania if druh(v) == "bezpecnostne"]
    return (opravy or vydania or [None])[-1]


def v_okne(cas, okno) -> bool:
    od, do = (_minuty(t) for t in okno)
    teraz = cas.tm_hour * 60 + cas.tm_min
    return od <= teraz < do if od < do else teraz >= od or teraz < do


def tri_vety(zmeny) -> str:
    vety = [v for z in zmeny for v in re.split(r"(?<=[.!?])\s+(?=[A-ZÁČĎÉÍĽŇÓŠŤÚÝŽ„])", z.strip())]
    return " ".join(v if v.endswith((".", "!", "?")) else v + "." for v in vety[:3])


# --- upozornenia človeku --------------------------------------------------------

def _program(k, meno: str, *volby, vstup=None):
    """Spustí na stroji mozog náš program pre Home Assistant. None, keď sa to nedá."""
    try:
        s, ha = k.stroje.get("mozog"), k.stroje.get("ha")
        adresa = ha.adresa() if s is not None and ha is not None else None
        if not adresa:
            return None
        nahrad_subor(s, BIN_V_REPO / meno, NA_STROJI + meno, 0o755)
        return s.spusti([NA_STROJI + meno, "--ha", adresa, *volby], vstup=vstup, cas=180, over=False)
    except (ChybaPrikazu, OSError):
        return None


def _posli(k, nadpis: str, text: str) -> bool:
    out = _program(k, UPOZORNENIE, "--nadpis", nadpis, "--id", ID_UPOZORNENIA, vstup=text)
    return out is not None and out.kod == 0


def upozorni(k, nadpis: str, text: str) -> bool:
    """Trvalé upozornenie v Home Assistante. Keď neodpovie, text počká v stave na ďalší beh."""
    try:
        cakajuce = nacitaj_stav().get("cakajuce", [])
    except (ChybaPrikazu, OSError):
        cakajuce = []
    if text and text not in cakajuce:
        cakajuce = [*cakajuce, text][-5:]
    poslane = _posli(k, nadpis, "\n\n".join(cakajuce))
    with contextlib.suppress(ChybaPrikazu, OSError):        # na plnom disku ostane aspoň odoslané upozornenie
        zapis_stav(cakajuce=None if poslane else cakajuce)
    return poslane


@contextlib.contextmanager
def jediny_beh():
    import fcntl
    with open(ZAMOK, "w", encoding="utf-8") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PraveBezi("Aktualizácia práve beží. Počkajte, kým skončí.") from None
        yield


class Aktualizacia:
    def __init__(self, k, *, extra=None, cas=time.time, miestny=time.localtime, nahoda=random.randrange,
                 cakaj=time.sleep):
        self.k, self.h, self.extra = k, k.stroje["hostitel"], extra
        self.cas, self.miestny, self.nahoda, self.cakaj = cas, miestny, nahoda, cakaj

    # --- čo máme a čo príde -----------------------------------------------------

    def _zakladna(self) -> str | None:
        """Verzia stromu, ktorý do KOREN skopírovala prvá inštalácia, ešte bez odkazu `aktualna`."""
        return (vydanie._text_suboru(os.path.join(KOREN, "VERZIA")) or "").strip() or None

    def verzia(self) -> str:
        return vydanie.aktualna(KOREN) or self._zakladna() or "neznáma"

    def _predosla(self) -> str | None:
        """Verzia, ktorá bežala tesne pred touto, alebo None, keď sa nie je kam vrátiť."""
        teraz = vydanie.aktualna(KOREN)
        if teraz is None:
            return None
        zapisana = (vydanie._text_suboru(os.path.join(KOREN, ".predosla")) or "").strip()
        return (zapisana or self._zakladna()) if zapisana != teraz else None

    def _nenastavene(self, n: dict) -> str:
        if not n["adresa"]:
            return f"Aktualizácie nie sú nastavené: v {NASTAVENIE_SUBOR} chýba adresa."
        try:
            vydanie._cisla(self.verzia())
        except ChybaVydania:
            return f"Verzia {self.verzia()} nie je hotové vydanie, sama sa neaktualizuje."
        return ""

    def _kedy(self, t: float) -> str:
        c = self.miestny(t)
        return f"{c.tm_mday}. {c.tm_mon}. o {c.tm_hour}:{c.tm_min:02d}"

    def _v_okne_od(self, t: float, okno) -> float:
        while not v_okne(self.miestny(t), okno):
            t += 900 - t % 900
        return t

    def _cislo(self) -> int:
        """Náhodné číslo podielu. Vyberie sa raz, ostáva doma a nikam sa neposiela."""
        cislo = nacitaj_stav().get("cislo_podielu")
        if cislo is None:
            cislo = self.nahoda(100)
            zapis_stav(cislo_podielu=cislo)
        return cislo

    # --- sťahovanie ---------------------------------------------------------------

    def _subor(self, adresa: str, cesta: str, ciel: str, strop: int, cas: int) -> None:
        """Jeden súbor z webu alebo z miestneho priečinka. Strop veľkosti drží systém, nie údaj zdroja."""
        obmedz = ["prlimit", f"--fsize={strop + 1}"]      # cp skúša písať aj za koniec súboru, ktorý má presne strop
        if adresa.startswith("/"):
            self.h.spusti([*obmedz, "cp", "--", os.path.join(adresa, cesta), ciel], cas=cas)
            if os.path.getsize(ciel) > strop:
                raise ChybaAktualizacie(f"Súbor {cesta} je väčší, než má byť.")
            return
        # Bez --location sa presmerovanie nenasleduje, -q vynechá cudzie nastavenie programu curl.
        out = self.h.spusti([*obmedz, "curl", "-q", "--fail", "--silent", "--show-error",
                             "--globoff", "--proto", "=https", "--max-filesize", str(strop), "--max-time", str(cas),
                             "--output", ciel, "--write-out", "%{http_code}", adresa + cesta], cas=cas + 30)
        if out.text.strip() != "200":
            raise ChybaAktualizacie(f"Server vydaní vrátil na {cesta} odpoveď {out.text.strip() or 'bez kódu'}.")

    def _docasny(self):
        os.makedirs(os.path.dirname(STAV_SUBOR), exist_ok=True)
        return tempfile.TemporaryDirectory(prefix=".vydanie-", dir=os.path.dirname(STAV_SUBOR))

    def _zoznam(self, n: dict):
        """Overený zoznam vydaní. Medzi dvoma stiahnutiami sa mohol vymeniť, preto má podpis druhý pokus."""
        os.makedirs(os.path.dirname(STAV_SUBOR), exist_ok=True)
        self._over_miesto(10 * MAX_ZOZNAM)
        for pokus in (1, 2):
            with self._docasny() as p:
                obsah = []
                for meno, strop in (("vydania.json", MAX_ZOZNAM), ("vydania.sig", MAX_PODPIS)):
                    ciel = os.path.join(p, meno)
                    self._subor(n["adresa"], meno, ciel, strop, 60)
                    obsah.append(Path(ciel).read_bytes())
            poradie = nacitaj_stav().get("poradie", 0)
            try:
                zoznam = vydanie.over_zoznam(*obsah, KLUCE, self.cas(), poradie)
            except ChybaPodpisu:
                if pokus == 2:
                    raise
                continue
            if zoznam.poradie != poradie:
                zapis_stav(poradie=zoznam.poradie)
            return zoznam

    def _stiahni(self, v, adresa: str, p: str):
        """Stiahne vydanie a overí ho. Súpis musí byť presne ten, ktorý uvádza podpísaný zoznam."""
        archiv = f"redimo-domov-{v.verzia}.tar.gz"
        for meno, strop, cas in (("SUPIS.json", MAX_SUPIS, 120), ("SUPIS.sig", MAX_PODPIS, 60), (archiv, v.velkost, 3600)):
            self._subor(adresa, v.cesta + meno, os.path.join(p, meno), strop, cas)
        if hashlib.sha256(Path(p, "SUPIS.json").read_bytes()).hexdigest() != v.odtlacok_supisu:
            raise ChybaVydania(f"Súpis vydania {v.verzia} nie je ten, ktorý uvádza zoznam vydaní.")
        hotove = vydanie.over(p, KLUCE, self.verzia())
        if (hotove.verzia, hotove.zavaznost) != (v.verzia, v.zavaznost):
            raise ChybaVydania(f"Súpis vydania {v.verzia} nesedí so zoznamom vydaní.")
        return hotove

    def _over_miesto(self, treba: int) -> None:
        for cesta in (KOREN, os.path.dirname(STAV_SUBOR)):
            volne = volne_bajty(self.h.spusti(["df", "-B1", "--output=avail", cesta], cita=True).text)
            if volne < treba:
                raise MaloMiesta(f"V {cesta} je voľných {volne // 1024 ** 2} MB, treba aspoň {treba // 1024 ** 2} MB.")

    # --- stromy verzií ------------------------------------------------------------

    def _domov(self, verzia: str, *volby):
        """Príkaz `domov` zo stromu danej verzie."""
        strom = KOREN if verzia == self._zakladna() and not os.path.isdir(os.path.join(KOREN, verzia)) \
            else os.path.join(KOREN, verzia)
        return self.h.spusti(["python3", "-I", "-B", os.path.join(strom, "bin", "domov"), *volby, "--json"],
                             cas=4 * HODINA, over=False)

    def _stavy(self, verzia: str) -> dict:
        """Stav krokov podľa stromu danej verzie; prázdny, keď sa nedá spustiť alebo prečítať."""
        try:
            return {z["id"]: z["stav"] for z in json.loads(self._domov(verzia, "kroky").text)["kroky"]}
        except (ValueError, KeyError, TypeError, ChybaPrikazu):
            return {}

    def _rozbal(self, v) -> None:
        ciel = os.path.join(KOREN, v.verzia)
        if os.path.lexists(ciel):
            if (vydanie._text_suboru(vydanie._znacka(KOREN, v.verzia)) or "").strip() == v.commit:
                return                          # rovnaké vydanie je rozbalené a overené z minula
            os.rename(ciel, os.path.join(KOREN, f".odlozene-{v.verzia}-{int(self.cas())}"))
        vydanie.rozbal(v, KOREN)

    def _zapni(self, verzia: str) -> None:
        """Zapne novú alebo tesne predošlú verziu. Dá sa zopakovať."""
        teraz = vydanie.aktualna(KOREN)
        if verzia == (teraz or self._zakladna()):
            return
        if _novsia(verzia, self.verzia()):
            vydanie.prepni(KOREN, verzia)
        elif self._predosla() != verzia:
            raise ChybaAktualizacie(f"Verzia {verzia} nebežala tesne pred verziou {teraz}, vrátiť sa na ňu nedá.")
        elif vydanie._text_suboru(os.path.join(KOREN, ".predosla")):
            vydanie.vrat(KOREN)
        else:                                   # pred prvou aktualizáciou bežal strom priamo v KOREN
            os.unlink(os.path.join(KOREN, "aktualna"))

    def _sprav_kroky(self, verzia: str, kroky: list) -> None:
        zname = self._stavy(verzia)
        for krok in sorted(set(kroky) & set(zname)):
            self.k.zapis(f"Verzia {verzia}: krok {krok}.")
            for pokus in range(POKUSY_KROKU):
                if pokus:
                    self.cakaj(PAUZA)
                out = self._domov(verzia, "sprav", krok)
                if out.kod == 0:
                    break
            else:
                raise ChybaAktualizacie(f"Krok {krok} sa vo verzii {verzia} nedokončil: {(out.chyba or out.text)[-500:]}")

    def _zle_kroky(self, verzia: str, kroky: list) -> list:
        """Kroky, ktoré boli hotové a už nie sú. Krok, ktorý táto verzia nemá, sa neposudzuje."""
        for pokus in range(POKUSY_KONTROLY):
            if pokus:
                self.cakaj(PAUZA)
            zname = self._stavy(verzia)
            zle = [k for k in kroky if zname.get(k, "hotovy") != "hotovy"]
            if set(kroky) & set(zname) and not zle:
                return []
        return zle or list(kroky)

    # --- zmena verzie s návratom ----------------------------------------------------

    def _uprac(self) -> None:
        """Zvyšky po prerušenom behu a snímky, ktorým už prešiel deň."""
        for zvysok in glob.glob(os.path.join(KOREN, ".rozbal-*")) + glob.glob(
                os.path.join(os.path.dirname(STAV_SUBOR), ".vydanie-*")):
            shutil.rmtree(zvysok, ignore_errors=True)
        snimky = nacitaj_stav().get("snimky", [])
        ostavaju = []
        for s in snimky:
            if s["zmazat_po"] <= self.cas():
                try:
                    zaloha.zmaz_snimku(self.k, s["meno"])
                    continue
                except (ChybaPrikazu, OSError) as e:
                    self.k.zapis(f"Stará snímka sa zatiaľ nezmazala: {e}")
            ostavaju.append(s)
        if ostavaju != snimky:
            zapis_stav(snimky=ostavaju or None)

    def _zrus(self, r: dict) -> None:
        """Príprava sa nedokončila, na strojoch sa nič nezmenilo. Ostala najviac snímka."""
        zapis_stav(rozrobene=None, snimky=[*nacitaj_stav().get("snimky", []), {"meno": r["snimka"], "zmazat_po": 0}])
        self._uprac()

    def _priprav(self, verzia: str, kroky: list, rozbal=lambda: None) -> dict:
        teraz = self.cas()
        r = {"verzia": verzia, "z_verzie": self.verzia(), "kroky": kroky, "cas": teraz, "faza": "snimka",
             "snimka": f"rd-{verzia.replace('.', '-')}-{int(teraz)}"}
        zapis_stav(rozrobene=r)
        try:
            self.k.zapis("Robím snímku strojov.")
            zaloha.snimka(self.k, r["snimka"])
            rozbal()
            # Skúška bez zmeny: nová verzia sa musí na tomto počítači spustiť a prečítať stav domácnosti. Jej
            # bin/domov načíta aj tento modul, po výpadku prúdu teda vie dokončiť návrat.
            if not (self._stavy(verzia) or self._stavy(verzia)):
                raise NovaVerziaNejde(f"Verzia {verzia} sa na tomto počítači nedá spustiť.")
            zapis_stav(rozrobene={**r, "faza": "nasadzuje"})
        except Exception:
            self._zrus(r)
            raise
        return {**r, "faza": "nasadzuje"}

    def _vymen(self, r: dict, suhlas=()) -> bool:
        """Zapne verziu, zopakuje jej kroky a overí ich. Úspech zapíše naraz so zrušením zápisu o rozrobenom."""
        verzia, teraz = r["verzia"], self.cas()
        try:
            self._zapni(verzia)
            self._sprav_kroky(verzia, r["kroky"])
            zle = self._zle_kroky(verzia, r["kroky"])
            if zle:
                raise ChybaAktualizacie(f"Po zapnutí verzie {verzia} neprešli kroky {', '.join(zle)}.")
            s = nacitaj_stav()
            navrat = _novsia(r["z_verzie"], verzia)
            zapis_stav(
                rozrobene=None, prerusene=None,
                posledna={p: r[p] for p in ("verzia", "z_verzie", "kroky", "snimka", "cas")},
                snimky=[*s.get("snimky", []), {"meno": r["snimka"], "zmazat_po": teraz + DEN}],
                zlyhane=[z for z in s.get("zlyhane", []) if _novsia(z, verzia)] + ([r["z_verzie"]] if navrat else []),
                oznamene={v: o for v, o in s.get("oznamene", {}).items() if _novsia(v, verzia)},
                suhlas=[x for x in s.get("suhlas", []) if not _novsia(x["verzia"], verzia)]
                + [{"verzia": verzia, "co": co} for co in suhlas],
                poruchy=None)
            return True
        except Exception as e:                  # aj nečakaná chyba sa musí skončiť návratom
            self.k.zapis(f"{e} Vraciam verziu {r['z_verzie']}.")
            with contextlib.suppress(ChybaPrikazu, OSError):
                zapis_stav(rozrobene={**r, "neuspech": True})
            return False

    def _navrat(self) -> Vysledok:
        """Dokončí návrat podľa zápisu `rozrobene`. Dá sa zopakovať po ďalšom prerušení."""
        s = nacitaj_stav()
        r = s["rozrobene"]
        if r["faza"] == "snimka":
            self._zrus(r)
            return Vysledok(1, "Prerušená príprava aktualizácie je uprataná, nič sa nezmenilo.")
        verzia, spat = r["verzia"], r["z_verzie"]
        if r["faza"] != "vratene":
            try:
                self._zapni(spat)
                zaloha.vrat_snimku(self.k, r["snimka"])
            except CHYBY as e:
                return self._porucha("navrat", "navrat", e, hned=True)
            r = {**r, "faza": "vratene"}
            zapis_stav(rozrobene=r)
        zle = self._zle_kroky(spat, r["kroky"])
        if zle:                                 # nastavenie samotného Proxmoxu snímka strojov nevráti
            with contextlib.suppress(ChybaPrikazu):
                self._sprav_kroky(spat, r["kroky"])
            zle = self._zle_kroky(spat, r["kroky"])
        # Samo prerušenie ešte nehovorí nič o vydaní, dostane druhý pokus. Tretí už nie.
        znova = not r.get("neuspech") and s.get("prerusene") != verzia
        poruchy = {p: h for p, h in s.get("poruchy", {}).items() if p != "navrat"}
        zapis_stav(
            rozrobene=None, prerusene=verzia if znova else None, poruchy=poruchy,
            zlyhane=s.get("zlyhane", []) + ([] if znova or verzia in s.get("zlyhane", []) else [verzia]),
            suhlas=[x for x in s.get("suhlas", []) if not _novsia(x["verzia"], spat)],
            snimky=[x for x in s.get("snimky", []) if x["meno"] != r["snimka"]]
            + [{"meno": r["snimka"], "zmazat_po": self.cas() + DEN if zle else 0}])
        self._uprac()
        kedy = self._kedy(r["cas"])
        if r.get("rucne"):
            text = (f"Domácnosť je späť na verzii {spat}. Údaje a nastavenia sú z {kedy}, novšie zmeny treba zopakovať. "
                    f"Verzia {verzia} sa už sama nenainštaluje.")
        elif znova:
            text = (f"Aktualizácia sa prerušila, napríklad reštartom počítača. Domácnosť je späť na verzii {spat} "
                    f"v stave z {kedy} a aktualizácia sa skúsi ešte raz.")
        elif _novsia(spat, verzia):
            text = f"Návrat na verziu {verzia} sa nepodaril, preto ostáva verzia {spat}. Domácnosť je v stave z {kedy}."
        else:
            text = (f"Verzia {verzia} u vás neprešla kontrolou, preto ostáva verzia {spat}. Domácnosť je v stave z "
                    f"{kedy}. Znova sa to skúsi až s ďalším vydaním.")
        text += (" Niektoré časti ešte nefungujú ako predtým, povedzte prosím agentovi, nech ich pozrie." if zle
                 else "" if r.get("rucne") else " Nemusíte robiť nič.")
        upozorni(self.k, NADPIS, text)
        return Vysledok(0 if r.get("rucne") and not zle else 1, text, {"verzia": spat, "kroky_na_pozretie": zle})

    def _hotove_kroky(self) -> list:
        kroky = [i for i, stav in K.stav(self.k, self.extra).items() if stav == "hotovy"]
        if not kroky:
            raise ChybaAktualizacie("Žiadny krok inštalácie ešte nie je hotový, nie je čo aktualizovať.")
        return kroky

    def _nasad(self, v, n: dict) -> Vysledok:
        """Stiahne, overí, odfotí, nasadí a skontroluje jedno vydanie."""
        kroky = self._hotove_kroky()
        self._over_miesto(4 * v.velkost + REZERVA)
        try:
            with self._docasny() as p:
                overene = self._stiahni(v, n["adresa"], p)
                r = self._priprav(v.verzia, kroky, lambda: self._rozbal(overene))
        except NovaVerziaNejde as e:
            self.k.zapis(str(e))
            zapis_stav(zlyhane=[*nacitaj_stav().get("zlyhane", []), v.verzia])
            text = (f"Verzia {v.verzia} sa na vašom počítači nedá spustiť, preto sa nenainštalovala. Nič sa nezmenilo "
                    f"a nemusíte robiť nič.")
            upozorni(self.k, NADPIS, text)
            return Vysledok(1, text)
        if not self._vymen(r, overene.suhlas):
            return self._navrat()
        text = f"Domácnosť má novú verziu {v.verzia}. {tri_vety(v.zmeny)}"
        if overene.suhlas:
            text += f" Zapnúť si môžete: {', '.join(s.rstrip('.') for s in overene.suhlas)}; dovtedy to ostáva vypnuté."
        text += " Nemusíte robiť nič."
        upozorni(self.k, NADPIS, text)
        return Vysledok(0, text, {"verzia": v.verzia, "suhlas": list(overene.suhlas)})

    # --- poruchy ----------------------------------------------------------------------

    def _porucha(self, kde: str, co: str | None, chyba, *, hned=False, kod=1) -> Vysledok:
        """Nič sa nezmenilo. Človek sa to dozvie jednou vetou po troch dňoch a potom najviac raz za týždeň."""
        teraz = self.cas()
        co = co or next((nazov for trieda, nazov in (
            (MaloMiesta, "miesto"), (zaloha.ChybaZalohy, "zaloha"), (StaryZoznam, "stary"), (ChybaVydania, "overenie"),
            (ChybaNastavenia, "nastavenie")) if isinstance(chyba, trieda)), "siet" if kde == "zoznam" else "ine")
        if isinstance(chyba, OSError) and chyba.errno == 28:
            co = "miesto"
        try:
            poruchy = nacitaj_stav().get("poruchy", {})
            p = poruchy.get(kde) or {"od": teraz, "povedane": None}
            treba = (hned or teraz - p["od"] >= PORUCHA_PO) and (
                p["povedane"] is None or teraz - p["povedane"] >= PORUCHA_ZNOVA)
            zapis_stav(poruchy={**poruchy, kde: {**p, "povedane": teraz} if treba else p})
        except (ChybaPrikazu, OSError):
            treba = self._povedat_bez_stavu(teraz)
        if treba:
            upozorni(self.k, NADPIS, VETY[co])
        return Vysledok(kod, str(chyba), {"porucha": co})

    def _povedat_bez_stavu(self, teraz: float) -> bool:
        """Stav sa nedá zapísať (plný disk). Aby sa správa neopakovala, čas je v pamäti počítača."""
        try:
            if teraz - float(vydanie._text_suboru(POVEDANE) or 0) < PORUCHA_ZNOVA:
                return False
        except ValueError:
            pass
        try:
            Path(POVEDANE).write_text(str(teraz), encoding="utf-8")
        except OSError:
            return False                        # bez poznámky by človek dostal správu každú hodinu
        return True

    def _bez_poruchy(self, *kde) -> None:
        poruchy = nacitaj_stav().get("poruchy", {})
        if set(kde) & set(poruchy):
            zapis_stav(poruchy={p: h for p, h in poruchy.items() if p not in kde})

    # --- beh z časovača ------------------------------------------------------------------

    def samo(self) -> Vysledok:
        """Jeden hodinový beh: dokončí prerušené, pozrie zoznam a keď prišiel čas, nasadí."""
        try:
            with jediny_beh():
                try:
                    vysledok = self._samo()
                except Exception as e:          # aj nečakaná chyba: beží to samo, inak by sa o nej nikto nedozvedel
                    vysledok = self._porucha("nasadenie", None, e)
                with contextlib.suppress(ChybaPrikazu, OSError):
                    zapis_stav(posledny_beh={"cas": self.cas(), "kod": vysledok.kod, "text": vysledok.text})
                return vysledok
        except PraveBezi as e:
            return Vysledok(0, str(e))

    def _samo(self) -> Vysledok:
        if nacitaj_stav().get("rozrobene"):
            return self._navrat()
        self._uprac()
        if nacitaj_stav().get("cakajuce"):
            upozorni(self.k, NADPIS, "")
        try:
            n = nacitaj_nastavenie()
            if self._nenastavene(n):
                return Vysledok(0, self._nenastavene(n))
            zoznam = self._zoznam(n)
        except CHYBY as e:
            return self._porucha("zoznam", None, e)
        self._bez_poruchy("zoznam")

        verzia, teraz, s = self.verzia(), self.cas(), nacitaj_stav()
        vsetky = ponuka(zoznam, verzia, n["kanal"], self._cislo())
        mozne = samostatne(dosiahnutelne(vsetky, verzia), n, s.get("zlyhane", []))
        v = vyber(mozne)
        if v is None:
            self._bez_poruchy("nasadenie")
            return self._nic_na_nasadenie(vsetky, verzia, n)
        odlozene = cas_z_textu(n["odlozene_do"]) if n["odlozene_do"] else 0
        predstih = PREDSTIH[druh(v)]
        if teraz < odlozene - predstih:         # pred koncom odkladu dostane človek upozornenie znova
            zapis_stav(oznamene=None)
            return Vysledok(0, f"Aktualizácie sú odložené do {self._kedy(odlozene)}.")

        oznamene = {x: o for x, o in s.get("oznamene", {}).items() if x in {m.verzia for m in mozne}}
        o = oznamene.get(v.verzia) or {"zverejnene": min(zoznam.vydane, teraz), "kedy": None}
        if o["kedy"] is None:
            najskor = self._v_okne_od(max(teraz + predstih, odlozene), n["okno"])
            if _posli(self.k, NADPIS, f"Verzia {v.verzia} sa sama nainštaluje najskôr {self._kedy(najskor)}. "
                                      f"{tri_vety(v.zmeny)} {AKO_ODLOZIT}"):
                o = {**o, "kedy": teraz}
        zapis_stav(oznamene={**oznamene, v.verzia: o})
        # Bezpečnostná oprava má byť nasadená do dňa od zverejnenia, neodpovedajúci Home Assistant ju nezdrží.
        po_termine = druh(v) == "bezpecnostne" and teraz >= o["zverejnene"] + DEN
        if o["kedy"] is None and not po_termine:
            return Vysledok(0, f"Verzia {v.verzia} čaká, upozornenie sa zatiaľ nedá doručiť.")
        najskor = max(o["kedy"] + predstih if o["kedy"] is not None else 0, odlozene)
        if teraz < najskor or not v_okne(self.miestny(teraz), n["okno"]):
            return Vysledok(0, f"Verzia {v.verzia} sa nainštaluje najskôr "
                               f"{self._kedy(self._v_okne_od(max(najskor, teraz), n['okno']))}.")
        prekazky = self._prekazky() - ({"casovac", "nezname"} if po_termine else set())
        if prekazky:
            return self._porucha("nasadenie", "pokoj", f"Verzia {v.verzia} čaká: {_vymenuj(prekazky)}.", kod=0)
        return self._nasad(v, n)

    def _nic_na_nasadenie(self, vsetky: list, verzia: str, n: dict) -> Vysledok:
        """Keď oprava existuje, ale na dnešnú verziu sa nedá nasadiť, človek to vie a nič sa nevnucuje."""
        dostupne = {v.verzia for v in dosiahnutelne(vsetky, verzia)}
        chyba = [v for v in vsetky if v.verzia not in dostupne and n[druh(v)]]
        opravy = [v for v in chyba if druh(v) == "bezpecnostne"]
        if not chyba:
            return Vysledok(0, f"Verzia {verzia} je najnovšia, ktorú si domácnosť môže sama nainštalovať.")
        v = (opravy or chyba)[-1]
        co = "Bezpečnostná oprava" if opravy else "Nová verzia"
        text = f"{co} {v.verzia} sa na vašu verziu {verzia} nedá nainštalovať. "
        text += ("Dostali by ste ju spolu s funkčnými aktualizáciami, ktoré máte vypnuté; či ich zapnete, je na vás."
                 if not n["funkcne"] else "Všetko funguje ďalej, nemusíte robiť nič.")
        if nacitaj_stav().get("nedostupna") != v.verzia:
            zapis_stav(nedostupna=v.verzia)
            upozorni(self.k, NADPIS, text)
        return Vysledok(0, text)

    def _prekazky(self) -> set:
        """Prečo dom nie je v pokoji; prázdna množina znamená pokoj."""
        out = _program(self.k, POKOJ)
        try:
            data = json.loads(out.text)
            if out.kod in (0, 1) and data["pokoj"] is (out.kod == 0):
                return set(data["dovody"])
        except (AttributeError, ValueError, KeyError, TypeError):
            pass
        return {"nezname"}

    # --- príkazy človeka ---------------------------------------------------------------------

    def aktualizuj(self, verzia: str | None = None) -> Vysledok:
        """Hneď a mimo okna, aj keď je druh vypnutý alebo odložený: rozhodol človek. Overenie ostáva celé."""
        with jediny_beh():
            if nacitaj_stav().get("rozrobene"):
                return self._navrat()
            n = nacitaj_nastavenie()
            if self._nenastavene(n):
                return Vysledok(3, self._nenastavene(n))
            self._uprac()
            zoznam, teraz = self._zoznam(n), self.verzia()
            mozne = dosiahnutelne(ponuka(zoznam, teraz, n["kanal"], self._cislo()), teraz)
            if verzia is None:
                v = ([None] + [m for m in mozne if n[druh(m)]])[-1]
                if v is None:
                    return Vysledok(0, f"Pre verziu {teraz} teraz nie je nič novšie na nainštalovanie.")
            else:
                v = next((m for m in mozne if m.verzia == verzia), None)
                if v is None:
                    return Vysledok(1, f"Na verziu {verzia} sa teraz prejsť nedá. Možné sú: "
                                       f"{', '.join(m.verzia for m in mozne) or 'žiadne'}. Nové vydanie sa uvoľňuje "
                                       f"postupne, možno na vašu domácnosť ešte neprišlo.")
            prekazky = self._prekazky()
            if prekazky - {"nezname"}:
                return Vysledok(1, f"Teraz to nejde, {_vymenuj(prekazky)}. Skúste to o chvíľu.")
            if prekazky:
                self.k.zapis(f"Pozor, {_vymenuj(prekazky)}. Pokračujem, lebo ste o to požiadali.")
            return self._nasad(v, n)

    def vrat(self) -> Vysledok:
        """Späť na verziu, ktorá bežala tesne predtým. Prvý deň aj so snímkou, potom len programy s novou snímkou."""
        with jediny_beh():
            s = nacitaj_stav()
            if s.get("rozrobene"):
                return self._navrat()
            teraz, spat = self.verzia(), self._predosla()
            if spat is None:
                return Vysledok(1, f"Pred verziou {teraz} nie je zapísaná žiadna, na ktorú by sa dalo vrátiť.")
            p = s.get("posledna") or {}
            if p.get("verzia") == teraz and p["snimka"] in {x["meno"] for x in s.get("snimky", [])}:
                self.k.zapis(f"Vraciam verziu {spat} aj stroje do stavu z {self._kedy(p['cas'])}.")
                zapis_stav(rozrobene={**p, "z_verzie": spat, "faza": "nasadzuje", "neuspech": True, "rucne": True})
                return self._navrat()
            if not self._vymen(self._priprav(spat, self._hotove_kroky())):
                return self._navrat()
            text = f"Domácnosť je späť na verzii {spat}, údaje ostali. Verzia {teraz} sa už sama nenainštaluje."
            upozorni(self.k, NADPIS, text)
            return Vysledok(0, text, {"verzia": spat})

    def prehlad(self) -> Vysledok:
        """Stav a čo príde. Na strojoch nič nemení."""
        n, verzia = nacitaj_nastavenie(), self.verzia()
        vety = [f"Nainštalovaná verzia je {verzia}."]
        udaje = {"verzia": verzia, "nastavenie": n, "vydanie": None}
        vety += [f"{nazov} sú {'zapnuté' if n[d] else 'vypnuté'}." for d, nazov in DRUHY.items()]
        kod = 3 if self._nenastavene(n) else 0
        if kod:
            vety.append(self._nenastavene(n))
        else:
            try:
                with jediny_beh():
                    vety += self._co_pride(n, verzia, udaje)
            except PraveBezi as e:
                vety.append(str(e))
            except CHYBY as e:
                kod = 1
                vety.append(f"Zoznam vydaní sa teraz nedá použiť: {e}")
        s = nacitaj_stav()
        udaje.update(posledny_beh=s.get("posledny_beh"), suhlas=[x["co"] for x in s.get("suhlas", [])])
        if udaje["suhlas"]:
            vety.append(f"Vypnuté, zapnúť si môžete: {', '.join(udaje['suhlas'])}.")
        return Vysledok(kod, "\n".join(vety), udaje)

    def _co_pride(self, n: dict, verzia: str, udaje: dict) -> list:
        s = nacitaj_stav()
        if s.get("rozrobene"):
            return ["Posledná aktualizácia sa prerušila. Najbližší beh vráti predošlú verziu, najneskôr do hodiny a štvrť."]
        vsetky = ponuka(self._zoznam(n), verzia, n["kanal"], self._cislo())
        mozne = dosiahnutelne(vsetky, verzia)
        v = vyber(samostatne(mozne, n, s.get("zlyhane", [])))
        if v is None:
            if not mozne:
                return ["Nič novšie pre vás teraz nie je." if not vsetky
                        else f"Verzia {vsetky[-1].verzia} vyšla, ale z vašej sa na ňu nedá prejsť."]
            v = mozne[-1]
            udaje["vydanie"] = {"verzia": v.verzia, "druh": druh(v), "samo": False}
            preco = "sama sa už nenainštaluje, tu ste ju vrátili alebo neprešla kontrolou" if n[druh(v)] \
                else f"{DRUHY[druh(v)].lower()} máte vypnuté"
            return [f"Vyšla verzia {v.verzia}, {preco}. Spustíte ju príkazom bin/domov aktualizuj {v.verzia}."]
        kedy = (s.get("oznamene", {}).get(v.verzia) or {}).get("kedy")
        odlozene = cas_z_textu(n["odlozene_do"]) if n["odlozene_do"] else 0
        teraz = self.cas()
        najskor = self._v_okne_od(max((teraz if kedy is None else kedy) + PREDSTIH[druh(v)], odlozene, teraz), n["okno"])
        udaje["vydanie"] = {"verzia": v.verzia, "druh": druh(v), "samo": True, "zmeny": list(v.zmeny),
                            "najskor": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(najskor))}
        return [f"Verzia {v.verzia} sa sama nainštaluje najskôr {self._kedy(najskor)}. {tri_vety(v.zmeny)}"]


def _vymenuj(prekazky: set) -> str:
    return ", ".join(PREKAZKY.get(p, p) for p in sorted(prekazky))
