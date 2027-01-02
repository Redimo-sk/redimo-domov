"""Domácnosť sa aktualizuje sama a vie sa vrátiť. Pravidlá sú v docs/VYDAVANIE.md.

Beží na počítači s Proxmoxom ako root, raz za hodinu ho spustí časovač. Pred každou zmenou je overený podpis, celé
nasadenie vyskúšané nasucho, snímka strojov a zápis v súbore stavu (`rozrobene`). Kto zápis po reštarte nájde, dokončí ho:
  faza "snimka"     na strojoch sa ešte nič nezmenilo, stačí upratať
  faza "nasadzuje"  treba vrátiť snímku a jednotky počítača
  faza "overene"    nová verzia je nasadená aj skontrolovaná, treba ju už len zapnúť
  faza "vratene"    snímka je vrátená, chýba len kontrola; druhý raz sa nevracia, zmazala by nové údaje
  faza "z-vetvy"    návrat z vetvy na hlavnú verziu, dokončí ho rd/vetva.py
Kroky novej verzie sa spúšťajú z jej priečinka a zapne sa až po poslednej kontrole. Dovtedy je zapnutá doterajšia, preto po
výpadku robí návrat program, ktorý v tomto dome už fungoval.

Zdroj je hlavná verzia, alebo jedna vetva, ktorú zapol majiteľ (rd/vetva.py). Kým je zapnutá, samo sa nenasadí nič.
Rovnakou cestou idú opravy modulov z iných domov skupiny (docs/SIET.md, Spoločný vývoj): verzia ostáva, vymení sa jeden doplnok.
"""
from __future__ import annotations

import contextlib
import copy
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
from urllib.parse import urlsplit

from rd import kroky as K
from rd import suhlasy, vydanie, zaloha
from rd.kontext import ChybaNastavenia
from rd.kroky.k02_mozog import CAKANIE_BALIKOV, rozrobene_baliky, schema_verzie, volne_bajty
from rd.kroky.k03_trezor import nahrad_subor
from rd.kroky.k06_domacnost import MENO_BIN, nacitaj_profil
from rd.kroky.k11_kanal import PROGRAM as KANAL
from rd.stroj import ChybaPrikazu
from rd.vydanie import ChybaPodpisu, ChybaVydania, StaryZoznam, cas_z_textu

KOREN = "/opt/redimo-domov"
KLUCE = str(Path(__file__).resolve().parent / "kluce")
NASTAVENIE_SUBOR = "/etc/redimo-domov/aktualizacie.json"
STAV_SUBOR = "/var/lib/redimo-domov/aktualizacie.json"
ZAMOK = "/run/redimo-domov-aktualizacia.lock"
POVEDANE = "/run/redimo-domov-aktualizacia.povedane"      # náhradná poznámka, keď sa stav nedá zapísať

DRUHY = {"bezpecnostne": "Bezpečnostné opravy", "funkcne": "Funkčné aktualizácie"}      # oprava ide vždy prvá
VOLBY = {"vsetky": "všetky", "bezpecnostne": "len bezpečnostné", "ziadne": "žiadne"}
ODPOVED = "bin/domov suhlas aktualizacie vsetky, bezpecnostne alebo ziadne"
PREDVOLENE = {"bezpecnostne": True, "funkcne": True, "adresa": "", "kanal": "stabilne",
              "okno": ["09:00", "20:00"], "odlozene_do": dict.fromkeys(DRUHY)}

HODINA, DEN = 3600, 86400
PREDSTIH = {"bezpecnostne": HODINA, "funkcne": DEN}       # koľko času má človek na odloženie
PORUCHA_PO, PORUCHA_ZNOVA = 3 * DEN, 7 * DEN              # krátky výpadok človeka netrápi
MAX_ZOZNAM, MAX_PODPIS, MAX_SUPIS = 1024 ** 2, 4096, 5 * 1024 ** 2
REZERVA = 200 * 1024 ** 2
POKUSY_KONTROLY, POKUSY_KROKU, PAUZA = 10, 3, 60          # služby po zmene nabiehajú niekoľko minút
POKUSY_NASUCHO = 3                                        # hodinových behov, skúšku mohol pokaziť aj krátky výpadok domu
KROK_CAKA = 3                                             # kód príkazu `domov sprav`: krok beží, ale čaká na človeka

RE_ADRESA = re.compile(vydanie.RE_WEB.pattern + r"|/(?:[^\0\n]*)")
PRESMEROVANIE, MAX_PRESMEROVANI = ("301", "302", "303", "307", "308"), 3
NEZACALI = ("Vydania Redima Domov ešte nezačali: domácnosť nemá verejné kľúče, ktorými by overila ich podpis. Nič sa nesťahuje "
            "a domácnosť ostáva na verzii {}. Ako na vydania prejsť, keď vyjdú, je v docs/VYDAVANIE.md.")
KROK_MODULOV, DOPLNKY = "09-moduly", "/opt/kardea/doplnky"
RE_MODUL = re.compile(r"[a-z0-9_]{2,40}")
RE_SUBOR = re.compile(r"[A-Za-z0-9_-]{1,60}(\.yaml)?\.(tpl|json|md|py)")

BIN_V_REPO = Path(__file__).resolve().parents[1] / "jadro" / "kardea" / "bin"
UPOZORNENIE, POKOJ = "kardea_ha_upozornenie.py", "kardea_ha_pokoj.py"
NA_STROJI = "/opt/kardea/bin/"
ID_UPOZORNENIA = "redimo_domov_aktualizacia"
JEDNOTKY, NASE_JEDNOTKY = "/etc/systemd/system", "redimo-domov-*"

NADPIS = "Aktualizácia domácnosti"
AKO_ODLOZIT = ("Nemusíte robiť nič. Ak sa vám to nehodí, povedzte agentovi, nech aktualizáciu odloží alebo vypne "
               "(bin/domov aktualizacie odlozit 7 {}).")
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
    "vetva": "Návrat z vetvy na hlavnú verziu ešte nie je dokončený; každú hodinu sa skúša znova, povedzte to prosím "
             "agentovi.",
    "ine": "Aktualizácia sa zatiaľ nedá nainštalovať; všetko funguje ďalej na doterajšej verzii, povedzte to "
           "prosím agentovi.",
}
PREKAZKY = {"alarm": "alarm je spustený alebo sa práve zapína", "rozhovor": "niekto sa práve rozpráva s asistentkou",
            "casovac": "beží časovač", "nezname": "Home Assistant neodpovedá, preto sa nedá overiť, či je doma pokoj"}


class ChybaAktualizacie(ChybaPrikazu):
    """Aktualizácia nemôže pokračovať; správa hovorí prečo. `kde` je krátky kód miesta, viac sa o chybe podpora nedozvie."""

    def __init__(self, text: str, kde: str = ""):
        super().__init__(text)
        self.kde = kde


def _pricina_aplikacie(out):
    """Z jediného pokusu, nikdy z textu chyby, otázky, mena alebo obsahu odpovede."""
    nezistena = {"stav": "nezistene"}

    def jedine(pary):
        if len(dict(pary)) != len(pary):
            raise ValueError
        return dict(pary)

    if out.kod != 2 or not isinstance(out.text, str) or len(out.text) > 16384:
        return nezistena
    try:
        data = json.loads(out.text, object_pairs_hook=jedine)
        if (type(data) is not dict or set(data) != {"id", "ok", "priciny"}
                or data["id"] != "15-aplikacia" or data["ok"] is not False):
            return nezistena
        priciny = data["priciny"]
        if type(priciny) is not list or not 1 <= len(priciny) <= 32:
            return nezistena
        zoznam = []
        for p in priciny:
            if type(p) is not dict or set(p) != {"krok", "poradie", "zdroj"}:
                return nezistena
            krok, cislo, zdroj = p["krok"], p["poradie"], p["zdroj"]
            if (krok not in ("08-hlas", "05-ucty", "06-domacnost", "04-ha", "03-trezor", "02-mozog", "01-stroje", "00-pripravenost")
                    or type(cislo) is not int or not 0 <= cislo <= 999
                    or not isinstance(zdroj, str) or zdroj not in K._ZDROJE):
                return nezistena
            zoznam.append({"krok": krok, "poradie": cislo, "zdroj": zdroj})
        return {"stav": "jedna" if len(zoznam) == 1 else "viac", "priciny": zoznam}
    except (ValueError, KeyError, TypeError, RecursionError):
        return nezistena


def _iba_rec(pokusy) -> bool:
    """Rovnaká jediná prekážka kroku 15 pri každom pokuse. Nie vek dohľadu ani textová otázka."""
    if type(pokusy) is not list or len(pokusy) != POKUSY_KROKU:
        return False
    poradie = None
    for p in pokusy:
        if type(p) is not dict or set(p) != {"stav", "priciny"} or p["stav"] != "jedna":
            return False
        chyby = p["priciny"]
        if type(chyby) is not list or len(chyby) != 1 or type(chyby[0]) is not dict:
            return False
        i = chyby[0].get("poradie")
        if type(i) is not int or not 1 <= i <= 999 or (poradie is not None and i != poradie):
            return False
        if chyby[0] != {"krok": "08-hlas", "poradie": i, "zdroj": "ziva_rec"}:
            return False
        poradie = i
    return True


def _po_navrate(stroj, koniec, teraz) -> bool:
    """Iba už hotový miestny výsledok strážcu. Nevyvolá meranie, rozhovor ani povel."""
    def jedine(pary):
        if len(dict(pary)) != len(pary):
            raise ValueError
        return dict(pary)

    if stroj is None or type(koniec) not in (int, float) or not 0 < koniec < teraz:
        return False
    try:
        udaje = stroj.citaj("/var/lib/kardea/strazca.json")
        if not isinstance(udaje, (str, bytes)) or len(udaje) > 65536:
            return False
        stav = json.loads(udaje, object_pairs_hook=jedine)
        cas, od = stav["cas"], stav["overene_od"]
        if (stav["vysledok"] != "overene" or "rozpracovane" in stav
                or type(cas) not in (int, float) or type(od) not in (int, float)
                or not (koniec < cas <= teraz and teraz - cas <= 600 and 0 < od <= cas)):
            return False
        for sluzba in ("ha", "povely", "hlas", "prepis"):
            bod = stav["sluzby"][sluzba]
            if bod["merane"] is not True or type(bod["zle"]) is not int or bod["zle"] != 0:
                return False
        return True
    except (OSError, ChybaPrikazu, TypeError, KeyError, ValueError, RecursionError):
        return False


def _smie_znova(s, v, povod, n, mozog, teraz) -> bool:
    chyba = s.get("posledna_chyba_aplikacie")
    pouzite = s.get("opakovane_aplikacie", {})
    return (type(chyba) is dict and chyba.get("automaticke") is True
            and chyba.get("kontroly_navratu") is True and chyba.get("len_rec") is True
            and chyba.get("povod") == povod and chyba.get("ciel") == v.verzia
            and chyba.get("kanal_vydania") == v.kanal
            and chyba.get("kanal") == n["kanal"] and chyba.get("supis") == v.odtlacok_supisu
            and isinstance(v.odtlacok_supisu, str) and bool(re.fullmatch("[0-9a-f]{64}", v.odtlacok_supisu))
            and type(pouzite) is dict and v.verzia not in pouzite
            and s.get("suhlas_aktualizacie") is True and n[druh(v)] is True
            and not any(s.get(k) for k in ("vetva", "rozrobene", "prerusene", "nasucho"))
            and type(s.get("zlyhane")) is list and s["zlyhane"].count(v.verzia) == 1
            and _iba_rec(chyba.get("pokusy")) and _po_navrate(mozog, chyba.get("ukoncene"), teraz))


def _vysvetli_pokusy(pokusy):
    def veta(p):
        if "priciny" not in p:
            return "príčina nezistená"
        prva = p["priciny"][0]
        dalsie = " a ďalšie príčiny" if len(p["priciny"]) > 1 else ""
        return f"{prva['krok']} – {K._ZDROJE[prva['zdroj']]}{dalsie}"
    return " / ".join(f"{i}. {veta(p)}" for i, p in enumerate(pokusy, 1))


class MaloMiesta(ChybaAktualizacie):
    pass


class NovaVerziaNejde(ChybaAktualizacie):
    """Skúška nasucho neprešla: verzia sa tu nespustí alebo niektorý krok nevie, čo by zmenil. Nič sa nezmenilo."""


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
    if not isinstance(n["adresa"], str) or (n["adresa"] and not RE_ADRESA.fullmatch(n["adresa"])):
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
    odlozene = n["odlozene_do"] or {}
    if not isinstance(odlozene, dict) or set(odlozene) - set(DRUHY):
        raise zle(f"'odlozene_do' má pre každý druh vlastný čas alebo null, druhy sú {list(DRUHY)}.")
    n["odlozene_do"] = {d: odlozene.get(d) for d in DRUHY}
    try:
        for cas in filter(None, n["odlozene_do"].values()):
            cas_z_textu(cas)
    except ChybaVydania as e:
        raise zle(f"'odlozene_do': {e}") from None
    return n


def suhlas(vec: str) -> bool | None:
    """Odpoveď na počítači. Staršia verzia pri návrate v nastavení aktualizácií nepoznané polia odmieta."""
    odpoved = nacitaj_stav().get("suhlas_" + vec)
    return odpoved if isinstance(odpoved, bool) else None


def otazka_aktualizacii() -> str:
    return f"{suhlasy.otazky()['aktualizacie']} Kým neodpoviete, nič sa nesťahuje. Odpoveď zapíšte príkazom {ODPOVED}."


def nastav_aktualizacie(volba: str) -> Vysledok:
    if volba not in VOLBY:
        return Vysledok(2, otazka_aktualizacii())
    n = nacitaj_nastavenie()
    ano = volba != "ziadne"
    n.update(bezpecnostne=ano, funkcne=volba == "vsetky")
    if n["adresa"] in ("", vydanie.ADRESA_ZOZNAMU):
        n["adresa"] = vydanie.ADRESA_ZOZNAMU if ano else ""
    _zapis_json(NASTAVENIE_SUBOR, n)
    zapis_stav(suhlas_aktualizacie=ano)
    return Vysledok(0, f"Voľba aktualizácií je zapísaná ({VOLBY[volba]}).", {"volba": volba})


def nastav_druh(druh: str, zapnut: bool) -> Vysledok:
    n = nacitaj_nastavenie()
    if zapnut and suhlas("aktualizacie") is False:
        n["adresa"] = n["adresa"] or vydanie.ADRESA_ZOZNAMU
        zapis_stav(suhlas_aktualizacie=True)
    _zapis_json(NASTAVENIE_SUBOR, {**n, druh: zapnut})
    text = f"{DRUHY[druh]} sú {'zapnuté' if zapnut else 'vypnuté'}."
    if zapnut and suhlas("aktualizacie") is None:
        text += " " + otazka_aktualizacii()
    if not zapnut:
        text += (" Bezpečnostné opravy to nemení." if druh == "funkcne" else "") + " Zapnúť ich môžete kedykoľvek."
    return Vysledok(0, text, {druh: zapnut})


def smie_presmerovat(adresa: str) -> bool:
    """Presmerovanie sa nasleduje len cez HTTPS na servery GitHubu, ktoré vydávajú prílohy. Overí sa aj tak podpis."""
    try:
        a = urlsplit(adresa)
        port = a.port
    except ValueError:
        return False
    return (a.scheme == "https" and a.hostname in vydanie.HOSTITELIA_GITHUBU and port in (None, 443)
            and a.username is None and a.password is None and not re.search(r"\s", adresa))


def odloz(dni: int, teraz: float, co: str = "funkcne") -> Vysledok:
    """Odloží len jeden druh. Kto odloží nové funkcie, opravu bezpečnostnej chyby dostane ďalej načas."""
    if not 1 <= dni <= 14:
        raise ChybaNastavenia("Odložiť sa dá o 1 až 14 dní.")
    do = time.gmtime(teraz + dni * DEN)
    kolko = "1 deň" if dni == 1 else f"{dni} dni" if dni < 5 else f"{dni} dní"
    n = nacitaj_nastavenie()
    n["odlozene_do"][co] = time.strftime("%Y-%m-%dT%H:%M:%SZ", do)
    _zapis_json(NASTAVENIE_SUBOR, n)
    return Vysledok(0, f"{DRUHY[co]} sú odložené o {kolko}, do {do.tm_mday}. {do.tm_mon}. {do.tm_year}. Potom sa nainštalujú "
                       f"samy.{' Bezpečnostné opravy to nemení.' if co == 'funkcne' else ''}", {"odlozene_do": n["odlozene_do"]})


# --- výber vydania ------------------------------------------------------------

def druh(v) -> str:
    return "bezpecnostne" if v.zavaznost == "bezpecnostna" else "funkcne"


def _novsia(a: str, b: str) -> bool:
    return vydanie.cisla_domu(a) > vydanie.cisla_domu(b)


def ponuka(zoznam, verzia: str, kanal: str) -> list:
    """Vydania novšie než `verzia` z kanálov, ktoré domácnosť berie, od najstaršieho."""
    kanaly = ("stabilne",) if kanal == "stabilne" else vydanie.KANALY
    nase = [v for v in zoznam.vydania if v.kanal in kanaly and _novsia(v.verzia, verzia)]
    return sorted(nase, key=lambda v: vydanie._cisla(v.verzia))


def dosiahnutelne(vydania: list, verzia: str) -> list:
    return [v for v in vydania if not _novsia(v.najstarsia, verzia)]


def samostatne(vydania: list, n: dict, zlyhane: list) -> list:
    """Čo sa smie nasadiť samo: len zapnuté druhy a nič, čo tu už neprešlo. Po neúspechu sa čaká na novšie."""
    return [v for v in vydania if n[druh(v)] and v.verzia not in zlyhane
            and (druh(v) == "bezpecnostne" or not any(_novsia(z, v.verzia) for z in zlyhane))]


def vyber(vydania: list) -> list:
    """Najnovšie z každého druhu. Bezpečnostná oprava je prvá, nesmie čakať na upozornenie deň vopred."""
    return [[v for v in vydania if druh(v) == d][-1] for d in DRUHY if any(druh(v) == d for v in vydania)]


def odlozene_do(n: dict, co: str) -> float:
    return cas_z_textu(n["odlozene_do"][co]) if n["odlozene_do"][co] else 0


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


def _ochran_vypis(s):
    verzie = schema_verzie(s.spusti(["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"],
                                    cita=True).text)
    if 15 in verzie and 23 not in verzie:
        schema = BIN_V_REPO.parents[2] / "schema/023_navrat_programov.sql"
        s.spusti(["mariadb", "kardea"], vstup=schema.read_text(encoding="utf-8"), cas=300)


class Aktualizacia:
    def __init__(self, k, *, extra=None, cas=time.time, miestny=time.localtime, nahoda=random.randrange,
                 cakaj=time.sleep):
        self.k, self.h, self.extra = k, k.stroje["hostitel"], extra
        self.cas, self.miestny, self.nahoda, self.cakaj = cas, miestny, nahoda, cakaj

    @property
    def vetvy(self):
        from rd.vetva import Vetvy              # pracuje s touto triedou, preto sa načíta až tu
        return Vetvy(self)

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

    def _nenastavene(self, n: dict, verzia: str | None = None, *, rucne: bool = False) -> str:
        """Prečo sa dom neaktualizuje. Z vývojovej verzie smie prejsť na vydanie len na výslovný príkaz."""
        povolene = suhlas("aktualizacie")
        if povolene is None:
            return otazka_aktualizacii()
        if not povolene or (not rucne and not any(n[d] for d in DRUHY)):
            return "Aktualizácie sú vypnuté. Voľbu zmeníte príkazom " + ODPOVED + "."
        verzia = verzia or self.verzia()
        vyvoj = verzia.endswith(vydanie.VYVOJ)
        adresa = n["adresa"]
        if not adresa:
            return f"Aktualizácie nie sú nastavené: v {NASTAVENIE_SUBOR} chýba adresa."
        if adresa == vydanie.ADRESA_ZOZNAMU and not vydanie.platne_kluce(KLUCE):
            return NEZACALI.format(verzia)
        try:
            vydanie.cisla_domu(verzia)
        except ChybaVydania:
            return f"Verzia {verzia} nie je hotové vydanie, sama sa neaktualizuje."
        if vyvoj and not rucne:
            return (f"Verzia {verzia} nie je hotové vydanie, sama sa neaktualizuje. Na vydanie prejde až na váš príkaz "
                    f"bin/domov aktualizuj.")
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

    def _na_rade(self, zoznam, verzia: str, n: dict) -> list:
        """Novšie vydania, ktoré tento dom už smie nasadiť. So sieťou domácností rozhodujú výsledky ostatných, bez nej `podiel`
        zo zoznamu. Nulou v ňom Redimo vydanie zastaví vždy."""
        def smie(v) -> bool:
            if not v.podiel:
                return False
            odpoved = self.vetvy.podla_ostatnych(v.odtlacok_supisu, druh(v) == "bezpecnostne")
            return self._cislo() < v.podiel if odpoved is None else odpoved
        return [v for v in ponuka(zoznam, verzia, n["kanal"]) if smie(v)]

    # --- sťahovanie ---------------------------------------------------------------

    def _subor(self, adresa: str, cesta: str, ciel: str, strop: int, cas: int) -> None:
        """Jeden súbor z webu alebo z miestneho priečinka. Strop veľkosti drží systém, nie údaj zdroja."""
        obmedz = ["prlimit", f"--fsize={strop + 1}"]      # cp skúša písať aj za koniec súboru, ktorý má presne strop
        if adresa.startswith("/"):
            self.h.spusti([*obmedz, "cp", "--", os.path.join(adresa, cesta), ciel], cas=cas)
            if os.path.getsize(ciel) > strop:
                raise ChybaAktualizacie(f"Súbor {cesta} je väčší, než má byť.")
            return
        # Bez --location curl presmerovanie nenasleduje, len povie kam. Ďalej sa ide len na servery GitHubu (smie_presmerovat).
        # -q vynechá cudzie nastavenie programu curl.
        url = adresa + cesta
        for _ in range(MAX_PRESMEROVANI + 1):
            out = self.h.spusti([*obmedz, "curl", "-q", "--fail", "--silent", "--show-error",
                                 "--globoff", "--proto", "=https", "--max-filesize", str(strop), "--max-time", str(cas),
                                 "--output", ciel, "--write-out", "%{http_code} %{redirect_url}", url], cas=cas + 30)
            kod, _, dalej = out.text.strip().partition(" ")
            if kod == "200":
                return
            if kod not in PRESMEROVANIE or not dalej:
                break
            if not smie_presmerovat(dalej):
                raise ChybaAktualizacie(f"Server vydaní posiela {cesta} inam než na GitHub cez HTTPS "
                                        f"({dalej.split('?')[0][:120]}), tam sa nesťahuje.")
            url = dalej
        else:
            raise ChybaAktualizacie(f"Server vydaní presmeroval {cesta} viac než {MAX_PRESMEROVANI}-krát, nesťahuje sa.")
        raise ChybaAktualizacie(f"Server vydaní vrátil na {cesta} odpoveď {kod or 'bez kódu'}.")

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
        """Stiahne vydanie a overí ho. Súpis musí byť presne ten, ktorý uvádza podpísaný zoznam. Z webu ho berie z príloh, ktoré
        uvádza zoznam, z miestneho priečinka vždy spoza zoznamu."""
        adresa = v.prilohy if v.prilohy and not adresa.startswith("/") else adresa
        archiv = f"redimo-domov-{v.verzia}.tar.gz"
        for meno, strop, cas in (("SUPIS.json", MAX_SUPIS, 120), ("SUPIS.sig", MAX_PODPIS, 60), (archiv, v.velkost, 3600),
                                 (vydanie.HLAVNA, vydanie.MAX_HLAVNA, 3600)):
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

    def _strom(self, verzia: str) -> str:
        """Priečinok, v ktorom je hlavná verzia rozbalená."""
        strom = os.path.join(KOREN, verzia)
        return KOREN if verzia == self._zakladna() and not os.path.isdir(strom) else strom

    def _domov(self, verzia: str, *volby):
        """Príkaz `domov` zo stromu danej verzie, aj keď je zapnutá iná."""
        return self.h.spusti(["python3", "-I", "-B", os.path.join(self._strom(verzia), "bin", "domov"), *volby, "--json",
                              "--tento-strom"], cas=4 * HODINA, over=False)

    def _stavy(self, verzia: str) -> dict:
        """Stav krokov podľa stromu danej verzie v poradí, v akom idú; prázdny, keď sa nedá spustiť alebo prečítať."""
        try:
            return {z["id"]: z["stav"] for z in json.loads(self._domov(verzia, "kroky").text)["kroky"]}
        except (ValueError, KeyError, TypeError, ChybaPrikazu):
            return {}

    def _rozbal(self, v) -> None:
        ciel = os.path.join(KOREN, v.verzia)
        ma = os.path.lexists(ciel)              # rovnaké vydanie môže byť rozbalené a overené z minula
        if not ma or (vydanie._text_suboru(vydanie._znacka(KOREN, v.verzia)) or "").strip() != v.commit:
            if ma:
                os.rename(ciel, os.path.join(KOREN, f".odlozene-{v.verzia}-{int(self.cas())}"))
            vydanie.rozbal(v, KOREN)
        vydanie.uloz_hlavnu(v, KOREN)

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

    def _plan(self, verzia: str, hotove: list, stavy: dict, skusi=()) -> list:
        """Celé nasadenie nasucho zo stromu danej verzie. Čo a v akom poradí pôjde, povie ona sama: pozná nové kroky aj to, čo
        na nich začalo stáť. Krok, ktorý nevie povedať, čo by zmenil, nasadenie zastaví skôr, než sa niečo zmení. Kroky zo
        `skusi` sa len skúsia."""
        # Pri návrate iba programov môže plán pripravovať staršia verzia, ktorá doklad ešte vynechá.
        pokazene = K.s_dokladom(self.k, hotove, sorted({*self._pokazene(hotove), *skusi}), stavy)
        out = self._domov(verzia, "plan", "--hotove", ",".join(hotove), "--zname", ",".join(stavy),
                          "--pokazene", ",".join(pokazene))
        try:
            data = json.loads(out.text)
            chyby = {k["id"]: k["chyba"] for k in data["kroky"] if k["chyba"] and (k["musi"] or k["novy"])}
            plan = [{p: k[p] for p in ("id", "nazov", "musi", "novy")} for k in data["kroky"]]
        except (ValueError, KeyError, TypeError):
            raise NovaVerziaNejde(f"Verzia {verzia} sa na tomto počítači nedá spustiť.", "nasucho") from None
        if chyby or out.kod or not any(k["musi"] for k in plan):
            raise NovaVerziaNejde(f"Skúška verzie {verzia} nasucho neprešla. {' '.join(chyby.values())}".strip(),
                                  ".".join(["nasucho", *list(chyby)[:1]]))
        return plan

    def _pokazene(self, hotove: list) -> list:
        """Kroky, ktoré tu už raz boli v poriadku a teraz nie sú. Aktualizácia ich skúsi tiež, inak by po nej ostali v staršej
        verzii a nikto by o tom nevedel. Pre poruchu, ktorá tu bola už pred ňou, sa však nevráti."""
        try:
            with open(self.k.nastavenie.get("stav_subor", K.STAV_SUBOR), encoding="utf-8") as f:
                return sorted(i for i, z in json.load(f).items() if z["ok"] is True and i not in hotove)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return []

    def _sprav_kroky(self, verzia: str, plan: list) -> dict:
        """Spustí kroky v danom poradí. Vráti, čo sa nedokončilo a zdržať to nesmie: {"cakaju": nové kroky, ktoré čakajú na
        človeka, "pokazene": kroky, ktoré nefungovali ani predtým}."""
        ostalo = {"cakaju": [], "pokazene": []}
        ine_zlyhanie = False
        for k in plan:
            self.k.zapis(f"Verzia {verzia}: krok {k['id']}.")
            smie_zlyhat = not k["musi"] and not k["novy"]
            pokusy = []
            for pokus in range(1 if smie_zlyhat else POKUSY_KROKU):
                if pokus:
                    self.cakaj(PAUZA)
                out = self._domov(verzia, "sprav", k["id"])
                if k["id"] == "15-aplikacia" and out.kod:
                    pokusy.append(_pricina_aplikacie(out))
                elif out.kod:
                    ine_zlyhanie = True
                if out.kod == 0 or out.kod == KROK_CAKA and not k["musi"]:
                    break
            if out.kod and not smie_zlyhat and (k["musi"] or out.kod != KROK_CAKA):
                if pokusy:
                    chyba = ChybaAktualizacie(
                        f"Krok 15-aplikacia sa vo verzii {verzia} nedokončil. {_vysvetli_pokusy(pokusy)}",
                        "krok.15-aplikacia")
                    chyba.pokusy_aplikacie = pokusy
                    chyba.len_rec = not ine_zlyhanie and _iba_rec(pokusy)
                    raise chyba
                raise ChybaAktualizacie(f"Krok {k['id']} sa vo verzii {verzia} nedokončil: {(out.chyba or out.text)[-500:]}",
                                        f"krok.{k['id']}")
            if out.kod and k["id"] == K.ODOVZDANIE and smie_zlyhat:
                # Nevraciame verziu pre už nehotové odovzdanie. Výsledok sprav ostáva aj po prerušení.
                ostalo["kod_odovzdania"] = KROK_CAKA if out.kod == KROK_CAKA else 1
            elif out.kod:
                ostalo["pokazene" if smie_zlyhat else "cakaju"].append(k.get("nazov") or k["id"])
        return ostalo

    def _pockaj_na_baliky(self) -> None:
        do = time.monotonic() + CAKANIE_BALIKOV
        for meno in ("mozog", "agenti"):
            stroj = self.k.stroje.get(meno)
            if stroj is None:
                continue
            # Aj pri nedostupnom stroji alebo po vypršaní času rozhodne kontrola krokov.
            with contextlib.suppress(ChybaPrikazu, OSError):
                while time.monotonic() < do and rozrobene_baliky(stroj, do) is None:
                    self.cakaj(max(0, min(5, do - time.monotonic())))

    def _zle_kroky(self, verzia: str, kroky: list) -> list:
        """Kroky, ktoré boli hotové a už nie sú. Krok, ktorý táto verzia nemá, sa neposudzuje."""
        self._pockaj_na_baliky()
        for pokus in range(POKUSY_KONTROLY):
            if pokus:
                self.cakaj(PAUZA)
            zname = self._stavy(verzia)
            zle = [k for k in kroky if zname.get(k, "hotovy") != "hotovy"]
            if set(kroky) & set(zname) and not zle:
                return []
        return zle or list(kroky)

    # --- časovače a služby počítača ---------------------------------------------------
    # Snímka vráti tri stroje, počítač pod nimi nie. Jednotku, ktorú naň pridal nový krok, doterajšia verzia nepozná.

    def _jednotky(self) -> dict:
        cesty = self.h.spusti(["find", JEDNOTKY, "-maxdepth", "1", "-type", "f", "-name", NASE_JEDNOTKY], cita=True).text
        return {c: self.h.citaj(c).decode("utf-8", "replace") for c in cesty.splitlines()}

    def _vrat_jednotky(self, boli: dict) -> None:
        su = self._jednotky()
        for cesta in sorted(set(su) - set(boli)):
            self.h.spusti(["systemctl", "disable", "--now", os.path.basename(cesta)], over=False)
            self.h.spusti(["rm", "-f", cesta])
        for cesta, obsah in boli.items():
            if su.get(cesta) != obsah:
                self.h.zapis(cesta, obsah, prava=0o644)
        if su != boli:
            self.h.spusti(["systemctl", "daemon-reload"])

    # --- zmena verzie s návratom ----------------------------------------------------

    def _uprac(self) -> None:
        """Zvyšky po prerušenom behu a snímky, ktorým už prešiel deň."""
        for zvysok in glob.glob(os.path.join(KOREN, ".rozbal-*")) + glob.glob(
                os.path.join(os.path.dirname(STAV_SUBOR), ".vydanie-*")):
            shutil.rmtree(zvysok, ignore_errors=True)
        for balik in glob.glob(os.path.join(KOREN, ".hlavna-*.bundle")):
            if os.path.basename(balik)[len(".hlavna-"):-len(".bundle")] not in (self.verzia(), self._predosla()):
                os.unlink(balik)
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

    def _priprav(self, verzia: str, kroky: list, **navyse) -> dict:
        """Snímka strojov a zápis, podľa ktorého sa prerušené nasadenie vráti. Od neho sa smie meniť."""
        teraz = self.cas()
        r = {"verzia": verzia, "z_verzie": self.verzia(), "kroky": kroky, "cas": teraz, "faza": "snimka",
             "snimka": f"rd-{verzia.replace('.', '-')}-{int(teraz)}", "jednotky": self._jednotky(), **navyse}
        zapis_stav(rozrobene=r)
        try:
            self.k.zapis("Robím snímku strojov.")
            zaloha.snimka(self.k, r["snimka"])
            r["faza"] = "nasadzuje"
            zapis_stav(rozrobene=r)
        except Exception:
            self._zrus(r)
            raise
        return r

    def _odloz_jednotky(self, r, navyse, jednotky):
        """Snímka neobsahuje hostiteľa. Pred zastavením zapamätáme aj práva a stav jeho časovačov."""
        su = r["jednotky"]
        stav = {}
        for meno in navyse:
            cesta = f"{JEDNOTKY}/{meno}"
            if cesta in su:
                prava = self.h.spusti(["stat", "-c", "%a", cesta], cita=True).text.strip()
                stav[meno] = {"prava": int(prava, 8), **{
                    prikaz: self.h.spusti(["systemctl", prikaz, meno], over=False, cita=True).text.strip()
                    for prikaz in ("is-enabled", "is-active")}}
        if stav:
            r["odlozene_jednotky"] = stav
            zapis_stav(rozrobene=r)
            self.h.spusti(["systemctl", "disable", "--now", *stav])
        return {c: obsah for c, obsah in {**su, **(jednotky or {})}.items() if os.path.basename(c) not in navyse}

    def _obnov_jednotky(self, stav):
        for meno, z in stav.items():
            self.h.spusti(["chmod", format(z["prava"], "o"), f"{JEDNOTKY}/{meno}"])
            if z["is-enabled"] == "enabled":
                self.h.spusti(["systemctl", "enable", meno])
            if z["is-active"] == "active":
                self.h.spusti(["systemctl", "start", meno])

    def _odloz_programy(self, r, plan, jednotky):
        """Porovná vydania ešte pred prvým ostrým krokom staršej verzie."""
        from jadro.kardea.bin.kardea_domacnost import ZNAME_MODULY
        from rd import odlozene

        strom = Path(self._strom(r["verzia"]))
        zdroj = strom / "jadro/kardea/bin/kardea_domacnost.py"
        if not zdroj.is_file() and not any(k["id"] in ("06-domacnost", KROK_MODULOV) for k in plan):
            return jednotky
        repo = BIN_V_REPO.parents[2]

        def roly(koren):
            return {r["rola"] for p in (koren / "jadro/moduly").glob("*/modul.json")
                    for r in json.loads(p.read_bytes()).get("roly", [])}

        def navyse(stroj):
            adresar = Path("instalacia") / stroj / "systemd"
            return sorted((p.name for p in (repo / adresar).glob(NASE_JEDNOTKY)
                           if not (strom / adresar / p.name).exists()), key=lambda m: (m.endswith(".service"), m))

        zname = set(suhlasy.zo_zmien((strom / "ZMENY.md").read_text(encoding="utf-8")))
        if (strom / "rd/suhlasy.py").is_file():
            prikaz = ("import sys, json; sys.path.insert(0, sys.argv[1]); from rd import suhlasy; "
                      "print(json.dumps(sorted(getattr(suhlasy, 'otazky', dict)())))")
            zname.update(json.loads(self.h.spusti(["python3", "-I", "-B", "-c", prikaz, str(strom)]).text))
        priprava = dict(zdroj=zdroj.read_text(encoding="utf-8"), moduly=list(ZNAME_MODULY),
                        suhlasy=sorted(suhlasy.otazky().keys() - set(zname)), roly=sorted(roly(repo) - roly(strom)))
        s = self.k.stroje["mozog"]
        if (strom / "jadro/kardea/bin/kardea_udaje.py").is_file() and not (strom / "schema/015_aplikacia_zamok_pin.sql").exists():
            _ochran_vypis(s)
        # Služba s otvorenou zásuvkou môže počúvať aj po jej zastavení. Novú verziu
        # aplikácie zastavíme ešte pred odložením súhlasov, spustí ju až cieľový krok.
        from rd.kroky import k15_aplikacia as app
        navyse_mozog = [m for m in navyse("mozog")
                        if s.spusti(["test", "-f", f"{JEDNOTKY}/{m}"], cita=True, over=False).kod == 0]
        if navyse_mozog:
            s.spusti(["systemctl", "disable", "--now", *navyse_mozog])
        if s.spusti(["test", "-f", app.PROGRAM], cita=True, over=False).kod == 0:
            krok = next((k for k in plan if k["id"] == app.KROK.id), None)
            if krok is None:
                raise ChybaAktualizacie("Aplikácia chýba v pláne návratu. Skontrolujte krok 15-aplikacia.")
            krok["musi"] = True
            s.spusti(["systemctl", "stop", app.SLUZBA])
        moduly = next((k for k in plan if k["id"] == KROK_MODULOV), None)
        if moduly is not None:
            moduly["musi"] = True
        elif s.spusti(["test", "-f", NA_STROJI + "kardea_moduly.py"], cita=True, over=False).kod == 0:
            raise ChybaAktualizacie("Moduly chýbajú v pláne návratu. Skontrolujte krok 09-moduly.")
        odlozene.spusti(s, dict(priprava, jednotky=navyse_mozog))
        if navyse_mozog:
            s.spusti(["systemctl", "daemon-reload"])
        # Aj bez záznamu poslednej aktualizácie poznáme vlastné jednotky z oboch stromov.
        return self._odloz_jednotky(r, navyse("hostitel"), jednotky)

    def _vymen(self, r: dict, plan: list, jednotky: dict | None = None) -> Vysledok:
        """Spustí kroky verzie z jej priečinka, overí ich a až potom ju zapne. Pri akejkoľvek chybe vráti všetko späť.
        `jednotky` má návrat na staršiu verziu: aké boli na počítači, kým bežala."""
        verzia = r["verzia"]
        try:
            if r.get("len_programy") and self.k.stroje.get("mozog") is not None and _novsia(verzia, "2026.12.7"):
                jednotky = self._odloz_programy(r, plan, jednotky)
            if jednotky is not None:
                self._vrat_jednotky(jednotky)
            # Až po snímke v _priprav. Aj prerušený prevod oboch profilov vráti _navrat z tej istej snímky.
            if r.get("len_programy") and not _novsia(verzia, "2026.12.7") and "mozog" in self.k.stroje:
                self.k.stroje["mozog"].spusti(["python3", "-I", MENO_BIN, "vrat-meno"])
            ostalo = self._sprav_kroky(verzia, plan)
            zle = self._zle_kroky(verzia, [k["id"] for k in plan if k["musi"]])
            if zle:
                raise ChybaAktualizacie(f"Vo verzii {verzia} neprešli kontrolou kroky {', '.join(zle)}.", f"kontrola.{zle[0]}")
            r = {**r, "faza": "overene", "ostalo": ostalo}
            zapis_stav(rozrobene=r)
        except Exception as e:                  # aj nečakaná chyba sa musí skončiť návratom
            self.k.zapis(f"{e} Vraciam verziu {r['z_verzie']}.")
            with contextlib.suppress(ChybaPrikazu, OSError):
                if isinstance(e, ChybaAktualizacie) and getattr(e, "pokusy_aplikacie", None):
                    r = {**r, "pokusy_aplikacie": e.pokusy_aplikacie, "len_rec": getattr(e, "len_rec", False)}
                zapis_stav(rozrobene={**r, "neuspech": getattr(e, "kde", "") or type(e).__name__.lower()})
            return self._navrat()
        return self._dokonci(r)

    def _dokonci(self, r: dict) -> Vysledok:
        """Zapne overenú verziu. Úspech zapíše naraz so zrušením zápisu o rozrobenom."""
        verzia, s = r["verzia"], nacitaj_stav()
        spat = _novsia(r["z_verzie"], verzia)
        self._zapni(verzia)
        zapis_stav(
            rozrobene=None, prerusene=None, nasucho=None, poruchy=None,
            posledna_chyba_aplikacie=None,
            posledna={p: r[p] for p in ("verzia", "z_verzie", "kroky", "snimka", "cas", "jednotky")},
            snimky=[*s.get("snimky", []), {"meno": r["snimka"], "zmazat_po": self.cas() + DEN}],
            zlyhane=[z for z in s.get("zlyhane", []) if _novsia(z, verzia)] + ([r["z_verzie"]] if spat else []),
            oznamene={v: o for v, o in s.get("oznamene", {}).items() if _novsia(v, verzia)})
        if spat:
            text = f"Domácnosť je späť na verzii {verzia}, údaje ostali. Verzia {r['z_verzie']} sa už sama nenainštaluje."
            if r.get("len_programy"):
                text += " Nové funkcie a ich nastavenia sú odložené a po opätovnej aktualizácii sa vrátia."
            self._povedz_podpore(r["z_verzie"], verzia, "vratena", "clovek", r["cas"])
        else:
            text = self._novinky(r)
            self._povedz_podpore(verzia, r["z_verzie"], "nasadena", None, r["cas"])
        kod = r["ostalo"].get("kod_odovzdania", 0)
        text += self._stav_odovzdania(kod)
        upozorni(self.k, NADPIS, text)
        return Vysledok(kod, text, {"verzia": verzia})

    def _povedz_podpore(self, verzia: str, z_verzie: str, vysledok: str, kod: str | None, od: float) -> None:
        """Len pevné polia a len so zapnutým kanálom podpory. Odoslanie vyžaduje schválenie každého návrhu."""
        s = self.k.stroje.get("mozog")
        udaje = {"verzia": verzia, "z_verzie": z_verzie, "vysledok": vysledok, "kod": kod,
                 "trvanie_s": int(min(max(self.cas() - od, 0), DEN))}
        with contextlib.suppress(ChybaPrikazu, OSError):
            if s is None:
                return
            profil = nacitaj_profil(s)
            if profil["moduly"].get("kanal") is True and profil["suhlasy"].get("kanal") is True:
                s.spusti([KANAL, "vysledok"], vstup=json.dumps(udaje), cas=60, over=False)

    def _kanal_pozastaveny(self) -> bool:
        """Kanál, ktorý domácnosť používala, čaká na súhlas. Keď sa to nedá zistiť, nie je pozastavený."""
        with contextlib.suppress(ChybaPrikazu, OSError):
            mozog = self.k.stroje.get("mozog")
            return bool(mozog) and suhlasy.pozastavuje_kanal(nacitaj_profil(mozog))
        return False

    def _novinky(self, r: dict) -> str:
        vety, ostalo = [f"Domácnosť má novú verziu {r['verzia']}.", tri_vety(r["zmeny"])], r["ostalo"]
        # Pri prvom prechode pozná starší aktualizátor iba prvé tri vety zo zmien.
        katalog = "jadro/kardea/bin/kardea_suhlasy.py"
        if ("z_verzie" in r and "bin/domov suhlasy" not in vety[1]
                and (Path(self._strom(r["verzia"])) / katalog).is_file()
                and not (Path(self._strom(r["z_verzie"])) / katalog).is_file()):
            vety.append("Pribudli možnosti pre telefón, hlas a domácnosť, ktoré sú predvolene vypnuté a nájdete ich v bin/domov suhlasy.")
        otazka = self._otazka(r["verzia"])
        if not otazka and self._kanal_pozastaveny():
            vety.append(suhlasy.POZASTAVENY_KANAL)
        if otazka:                              # jedna naraz, ďalšiu ukáže príkaz po odpovedi na prvú
            vety.append(f"Jedna otázka: {otazka} Kým neodpoviete, ostáva to vypnuté. Odpoveď povedzte agentovi (bin/domov "
                        "suhlas).")
        if ostalo["pokazene"]:
            vety.append(f"Toto nefungovalo už predtým a ostalo, ako bolo: {', '.join(ostalo['pokazene'])}. Povedzte to prosím "
                        "agentovi.")
        if ostalo["cakaju"]:
            vety.append(f"Pribudlo: {', '.join(ostalo['cakaju'])}. Čaká to na vás, prejdite to s agentom (bin/domov dalsi).")
        return " ".join(vety if otazka or suhlasy.POZASTAVENY_KANAL in vety or any(ostalo.values()) else [*vety, "Nemusíte robiť nič."])

    @staticmethod
    def _stav_odovzdania(kod: int) -> str:
        if kod == KROK_CAKA:
            return " Odovzdanie domácnosti čaká na vás. Pozrite si bin/domov over 13-odovzdanie."
        if kod:
            return " Kontrola odovzdania neprešla. Pozrite si bin/domov over 13-odovzdanie."
        return ""

    def _otazka(self, verzia: str) -> str:
        """Prvá vec, na ktorú domácnosť ešte neodpovedala. Povie ju nová verzia: pozná aj otázky vydaní, ktoré dom preskočil."""
        try:
            return next(iter(json.loads(self._domov(verzia, "suhlas").text)["cakaju"].values()), "")
        except (ValueError, KeyError, TypeError, AttributeError, ChybaPrikazu):
            return ""                           # odpoveď sa nestratí, ukáže ju aj bin/domov aktualizacia

    def _navrat(self) -> Vysledok:
        """Dokončí, čo hovorí zápis `rozrobene`: overenú verziu zapne, inak vráti stav pred ňou. Dá sa zopakovať po ďalšom
        prerušení."""
        s = nacitaj_stav()
        r = s["rozrobene"]
        if r["faza"] == "z-vetvy":
            return self.vetvy.dokonci()
        if r["faza"] == "overene":
            return self._dokonci(r)
        if r["faza"] == "snimka":
            self._zrus(r)
            return Vysledok(1, "Prerušená príprava aktualizácie je uprataná, nič sa nezmenilo.")
        verzia, spat = r["verzia"], r["z_verzie"]
        if r["faza"] != "vratene":
            try:
                self._zapni(spat)
                self._vrat_jednotky(r["jednotky"])
                zaloha.vrat_snimku(self.k, r["snimka"])
                self._obnov_jednotky(r.get("odlozene_jednotky", {}))
            except CHYBY as e:
                return self._porucha("navrat", "navrat", e, hned=True)
            r = {**r, "faza": "vratene"}
            zapis_stav(rozrobene=r, doplnky=self._doplnky_pred(r["cas"]))
        zle = self._zle_kroky(spat, r["kroky"])
        if zle:                                 # nastavenie samotného Proxmoxu snímka strojov nevráti
            with contextlib.suppress(ChybaPrikazu):
                self._sprav_kroky(spat, [{"id": k, "musi": True, "novy": False} for k in self._stavy(spat) if k in r["kroky"]])
            zle = self._zle_kroky(spat, r["kroky"])
        if r.get("doplnok"):
            return self._vratena_oprava(r, s, zle)
        # Snímka strojov nevracia doklad na hostiteľovi. Povinný krok už pokrýva kontrola a oprava vyššie.
        odovzdanie = 0
        if not r.get("vetva") and K.ODOVZDANIE not in r["kroky"]:
            try:
                if K.ma_doklad(self.k):
                    odovzdanie = self._domov(spat, "sprav", K.ODOVZDANIE).kod
            except (ChybaPrikazu, OSError):
                odovzdanie = 1
            if odovzdanie not in (0, KROK_CAKA):
                zle.append(K.ODOVZDANIE)
        # Samo prerušenie ešte nehovorí nič o vydaní, dostane druhý pokus. Tretí už nie.
        vetva = r.get("vetva")                  # zlyhala vetva, o hlavnej verzii to nehovorí nič
        znova = not vetva and not r.get("opakovanie") and not r.get("neuspech") and s.get("prerusene") != verzia
        poruchy = {p: h for p, h in s.get("poruchy", {}).items() if p != "navrat"}
        # Ďalší návrat nesmie znovu použiť príčinu staršieho neúspechu.
        diagnostika = {"posledna_chyba_aplikacie": None}
        if r.get("neuspech") == "krok.15-aplikacia" and r.get("pokusy_aplikacie"):
            diagnostika["posledna_chyba_aplikacie"] = {
                "povod": spat, "ciel": verzia, "supis": r.get("supis_aplikacie"),
                "automaticke": r.get("automaticke") is True and not vetva and not r.get("rucne"),
                "kanal": r.get("kanal_pokusu"), "kanal_vydania": r.get("kanal_vydania"),
                "len_rec": (r.get("len_rec") is True and not r.get("opakovanie")
                            and s.get("prerusene") != verzia and verzia not in s.get("zlyhane", [])),
                "pokusy": r["pokusy_aplikacie"], "ukoncene": self.cas(),
                "kontroly_navratu": not zle and odovzdanie == 0}
        zapis_stav(
            **diagnostika,
            rozrobene=None, prerusene=verzia if znova else None, poruchy=poruchy,
            zlyhane=s.get("zlyhane", []) + ([] if vetva or znova or verzia in s.get("zlyhane", []) else [verzia]),
            snimky=[x for x in s.get("snimky", []) if x["meno"] != r["snimka"]]
            + [{"meno": r["snimka"], "zmazat_po": self.cas() + DEN if zle else 0}])
        self._uprac()
        kedy = self._kedy(r["cas"])
        if vetva:
            ostava = "ostáva jej doterajšie vydanie" if s.get("vetva") else "beží ďalej hlavná verzia"
            text = f"Vetvu {vetva['nazov']} sa nepodarilo zapnúť, preto {ostava}. Domácnosť je v stave z {kedy}."
        elif r.get("rucne"):
            text = (f"Domácnosť je späť na verzii {spat}. Údaje a nastavenia sú z {kedy}, novšie zmeny treba zopakovať. "
                    f"Verzia {verzia} sa už sama nenainštaluje.")
        elif znova:
            text = (f"Aktualizácia sa prerušila, napríklad reštartom počítača. Domácnosť je späť na verzii {spat} "
                    f"v stave z {kedy} a aktualizácia sa skúsi ešte raz.")
        elif _novsia(spat, verzia):
            text = f"Návrat na verziu {verzia} sa nepodaril, preto ostáva verzia {spat}. Domácnosť je v stave z {kedy}."
        else:
            text = (f"Verzia {verzia} u vás neprešla kontrolou, preto ostáva verzia {spat}. Domácnosť je v stave z "
                    f"{kedy}.")
            chyba = diagnostika["posledna_chyba_aplikacie"]
            if chyba and chyba["len_rec"] and chyba["automaticke"] and chyba["kontroly_navratu"]:
                text += " Po úspešnej kontrole reči sa táto verzia môže skúsiť ešte raz."
            else:
                text += " Znova sa to skúsi až s ďalším vydaním."
        text += (" Niektoré časti ešte nefungujú ako predtým, povedzte prosím agentovi, nech ich pozrie." if zle
                 else "" if r.get("rucne") or odovzdanie else " Nemusíte robiť nič.")
        text += self._stav_odovzdania(odovzdanie)
        if not vetva and not znova and _novsia(verzia, spat):
            self._povedz_podpore(verzia, spat, "vratena", r.get("neuspech") or "prerusene", r["cas"])
        upozorni(self.k, NADPIS, text)
        self._ohlas_doplnky()
        kod = odovzdanie if r.get("rucne") and not zle else 1
        return Vysledok(kod, text, {"verzia": spat, "kroky_na_pozretie": zle})

    def _hotove_kroky(self, stavy: dict | None = None) -> list:
        kroky = [i for i, stav in (stavy or K.stav(self.k, self.extra)).items() if stav == "hotovy"]
        if not kroky:
            raise ChybaAktualizacie("Žiadny krok inštalácie ešte nie je hotový, nie je čo aktualizovať.")
        return kroky

    def _nasad(self, v, n: dict, *, samo=False) -> Vysledok:
        """Stiahne a overí jedno vydanie, vyskúša ho nasucho, odfotí stroje, nasadí ho a skontroluje."""
        # V zámku automatickej aktualizácie. Zápis na hostiteľovi prežije návrat snímok strojov.
        stav = nacitaj_stav()
        opakovanie = samo and v.verzia in stav.get("zlyhane", [])
        if opakovanie:
            if (nacitaj_nastavenie() != n or not _smie_znova(
                    stav, v, self.verzia(), n, self.k.stroje.get("mozog"), self.cas())):
                return Vysledok(1, "Pre ďalší pokus už neplatí potvrdenie o obnove reči.")
            pouzite = {**stav.get("opakovane_aplikacie", {}), v.verzia: v.odtlacok_supisu}
            zapis_stav(opakovane_aplikacie=pouzite)
            if nacitaj_stav().get("opakovane_aplikacie") != pouzite:
                return Vysledok(1, "Zápis o ďalšom pokuse sa nepotvrdil.")
        stavy = K.stav(self.k, self.extra)
        kroky = self._hotove_kroky(stavy)
        self._over_miesto(4 * v.velkost + vydanie.MAX_HLAVNA + REZERVA)
        with self._docasny() as p:
            overene = self._stiahni(v, n["adresa"], p)
            self._rozbal(overene)
        try:
            plan = self._plan(v.verzia, kroky, stavy)
        except NovaVerziaNejde as e:
            if opakovanie:
                return Vysledok(1, "Jediný ďalší pokus neprešiel prípravou. Verzia ostáva medzi zlyhanými.")
            return self._nejde(v.verzia, e)
        if samo:                                # snímka uprostred nočných opráv by zachytila rozrobené balíky
            for meno, krok in (("mozog", "02-mozog"), ("agenti", "10-agenti")):
                stroj = self.k.stroje.get(meno)
                if stroj is not None and krok in kroky and rozrobene_baliky(stroj) is None:
                    return Vysledok(0, f"Na stroji {meno} práve beží inštalácia balíkov. Aktualizáciu skúsim znova o hodinu.")
        if opakovanie:
            # Sťahovanie a príprava mohli prežiť platnosť pôvodného merania.
            teraz = self.cas()
            aktualny = nacitaj_stav()
            if (aktualny.get("opakovane_aplikacie") != pouzite
                    or aktualny.get("posledna_chyba_aplikacie") != stav["posledna_chyba_aplikacie"]
                    or aktualny.get("suhlas_aktualizacie") is not True or nacitaj_nastavenie() != n
                    or self.verzia() != stav["posledna_chyba_aplikacie"]["povod"]
                    or not v_okne(self.miestny(teraz), n["okno"])
                    or not _po_navrate(self.k.stroje.get("mozog"), stav["posledna_chyba_aplikacie"]["ukoncene"], teraz)):
                return Vysledok(1, "Podmienky ďalšieho pokusu už neplatia. Verzia ostáva medzi zlyhanými.")
        return self._vymen(self._priprav(v.verzia, kroky, zmeny=list(v.zmeny),
                                         automaticke=samo, kanal_pokusu=n["kanal"], kanal_vydania=v.kanal,
                                         opakovanie=opakovanie,
                                         supis_aplikacie=v.odtlacok_supisu), plan)

    def _nejde(self, verzia: str, e: NovaVerziaNejde) -> Vysledok:
        """Skúška nasucho neprešla, na strojoch sa nič nezmenilo. Pokaziť ju mohol aj krátky výpadok domu, preto má tri pokusy."""
        self.k.zapis(str(e))
        s = nacitaj_stav()
        pokusov = s.get("nasucho", {}).get(verzia, 0) + 1
        if pokusov < POKUSY_NASUCHO:
            zapis_stav(nasucho={verzia: pokusov})
            return Vysledok(1, f"{e} Nič sa nezmenilo, skúsi sa to znova.")
        zapis_stav(nasucho=None, zlyhane=[*s.get("zlyhane", []), verzia])
        text = (f"Verzia {verzia} sa na vašom počítači nedá nasadiť, preto sa nenainštalovala. Nič sa nezmenilo a nemusíte "
                f"robiť nič.")
        self._povedz_podpore(verzia, self.verzia(), "odmietnuta", e.kde, self.cas())
        upozorni(self.k, NADPIS, text)
        return Vysledok(1, f"{text} {e}")

    # --- opravy modulov z iných domov skupiny -------------------------------------------
    # Čo má dom prevziať, povie program skupiny na stroji mozog. Tu je len snímka, nasadenie, kontrola a návrat.

    def _cas_text(self, t: float | None = None) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.cas() if t is None else t))

    def _doplnky(self, doplnok: dict, stav: str, popis: str | None = None) -> dict:
        """Výsledky opráv si pamätá hostiteľ, lebo návrat na snímku vráti aj databázu skupiny."""
        return {**nacitaj_stav().get("doplnky", {}), doplnok["odtlacok"]: {"stav": stav, "od": self._cas_text(), "popis": popis}}

    def _doplnky_pred(self, od: float) -> dict | None:
        """Čo sa nasadilo až po snímke z času `od`, návratom na ňu zmizlo."""
        return {o: z for o, z in nacitaj_stav().get("doplnky", {}).items()
                if z["stav"] != "nasadeny" or z["od"] < self._cas_text(od)} or None

    def _program_oprav(self, stavy: dict | None = None) -> dict:
        vstup = json.dumps({**nacitaj_stav().get("doplnky", {}), **(stavy or {})})
        out = zaloha.program_skupiny(self.k, "opravy", vstup=vstup)
        if out.kod != 0:
            raise ChybaAktualizacie(f"Opravy z iných domov sa nedajú prečítať: {out.chyba.strip()[-300:]}")
        try:
            plan = json.loads(out.text)
            return {"sleduj": list(plan.get("sleduj") or []), "nasad": plan.get("nasad")}
        except (ValueError, AttributeError, TypeError):
            raise ChybaAktualizacie("Program skupiny vrátil nečitateľnú odpoveď. Zopakujte krok 14-siet.") from None

    def _ohlas_doplnky(self) -> None:
        """Ostatné domy majú výsledok vedieť hneď. Keď to teraz nejde, povie ho najbližší hodinový beh."""
        with contextlib.suppress(*CHYBY):
            if nacitaj_stav().get("doplnky"):
                self._program_oprav()

    def _zapis_doplnok(self, o: dict) -> None:
        """Nahradí úpravu modulu. Vlastnú úpravu domu sem program skupiny nepustí a snímka je už hotová. Značka hovorí, že ju
        správca nepotvrdil: kardea_moduly.py z nej potom nasadí len iné vety, časy a jas svetla."""
        s, ciel = self.k.stroje["mozog"], f"{DOPLNKY}/{o['modul']}"
        znacka = f"{DOPLNKY}/.{o['modul']}.z-domu"
        s.spusti(["rm", "-rf", "--", ciel, znacka])
        if o.get("potvrdene") is not True:
            s.zapis(znacka, o["odtlacok"].encode("ascii"), prava=0o644)
        s.spusti(["install", "-d", "-m", "755", ciel])
        for meno, text in sorted(o["subory"].items()):
            s.zapis(f"{ciel}/{meno}", text.encode("utf-8"), prava=0o644)

    def _opravy(self) -> Vysledok | None:
        """Najviac jedna oprava za beh. None, keď dom nie je v skupine alebo nie je čo robiť."""
        s = self.k.stroje.get("mozog")
        if s is None or not zaloha.S.nasadena(s):
            return None
        plan = self._program_oprav()
        if plan["sleduj"]:                      # oprava z tohto domu: ostatné ju dostanú, až keď tu deň vydrží
            if nacitaj_stav().get("vetva"):     # vetva ju môže prekrývať, jej deň sa začne až po návrate
                stav = {"stav": "nasadeny", "popis": "Čaká na návrat z vetvy."}
            elif self._zle_kroky(self.verzia(), [KROK_MODULOV]):
                stav = {"stav": "zlyhal", "popis": "Kontrola modulov počas prvého dňa neprešla."}
            else:
                stav = {"stav": "overeny", "overene": self._cas_text()}
            plan = self._program_oprav(dict.fromkeys(plan["sleduj"], stav))
        o = plan["nasad"]
        if o is None or not self._smiem_opravu():
            return None
        if not RE_MODUL.fullmatch(o["modul"]) or not all(map(RE_SUBOR.fullmatch, o["subory"])):
            raise ChybaAktualizacie("Oprava z iného domu má nedovolené meno súboru, preto sa nenasadila.")
        return self._nasad_opravu(o)

    def _smiem_opravu(self) -> bool:
        """Platí to isté čo pri funkčných vydaniach: súhlas človeka, vypnutie, odloženie, okno, pokoj v dome a zapnutá vetva."""
        n, teraz = nacitaj_nastavenie(), self.cas()
        return (suhlas("aktualizacie") is True and n["funkcne"] and not nacitaj_stav().get("vetva") and teraz >= odlozene_do(n, "funkcne")
                and v_okne(self.miestny(teraz), n["okno"]) and not self._prekazky())

    def _nasad_opravu(self, o: dict) -> Vysledok | None:
        kroky = self._hotove_kroky()
        if KROK_MODULOV not in kroky:           # čo nefungovalo už predtým, by sa pripísalo oprave
            return None
        doplnok = {p: o[p] for p in ("odtlacok", "modul", "nazov", "dom")}
        r = self._priprav(self.verzia(), kroky, doplnok=doplnok, snimka=f"rd-doplnok-{o['odtlacok'][:8]}-{int(self.cas())}")
        try:
            self._zapis_doplnok(o)
            self._sprav_kroky(r["verzia"], [{"id": KROK_MODULOV, "musi": True, "novy": False}])
            if zle := self._zle_kroky(r["verzia"], kroky):
                raise ChybaAktualizacie(f"Po zapnutí opravy neprešli kroky {', '.join(zle)}.")
            s = nacitaj_stav()
            zapis_stav(rozrobene=None, doplnky=self._doplnky(doplnok, "nasadeny"),
                       prerusene=None if s.get("prerusene") == doplnok["odtlacok"] else s.get("prerusene"),
                       snimky=[*s.get("snimky", []), {"meno": r["snimka"], "zmazat_po": 0}])
        except Exception as e:                  # aj nečakaná chyba sa musí skončiť návratom
            self.k.zapis(f"{e} Vraciam stav pred opravou.")
            with contextlib.suppress(ChybaPrikazu, OSError):
                zapis_stav(rozrobene={**r, "neuspech": True})
            return self._navrat()
        self._uprac()
        self._ohlas_doplnky()
        text = f"Domácnosť prevzala opravu modulu {o['modul']} z domu {o['dom']}: {o['nazov']}. Nemusíte robiť nič."
        upozorni(self.k, NADPIS, text)
        return Vysledok(0, text, {"doplnok": o["odtlacok"]})

    def _vratena_oprava(self, r: dict, s: dict, zle: list) -> Vysledok:
        """Domácnosť je v stave pred opravou, o hlavnej verzii to nehovorí nič. Prerušená oprava dostane druhý pokus."""
        doplnok = r["doplnok"]
        znova = not r.get("neuspech") and s.get("prerusene") != doplnok["odtlacok"]
        if not znova:
            zapis_stav(doplnky=self._doplnky(doplnok, "zlyhal", "Kontrola po nasadení neprešla."))
        zapis_stav(
            rozrobene=None, prerusene=doplnok["odtlacok"] if znova else None,
            poruchy={p: h for p, h in s.get("poruchy", {}).items() if p != "navrat"},
            snimky=[*s.get("snimky", []), {"meno": r["snimka"], "zmazat_po": self.cas() + DEN if zle else 0}])
        self._uprac()
        kedy = self._kedy(r["cas"])
        text = f"Oprava modulu {doplnok['modul']} z domu {doplnok['dom']} " + (
            f"sa prerušila, domácnosť je späť v stave z {kedy} a skúsi sa ešte raz." if znova else
            f"u vás neprešla kontrolou, preto je domácnosť späť v stave z {kedy}. Skúsi sa až jej nová verzia.")
        text += (" Niektoré časti ešte nefungujú ako predtým, povedzte prosím agentovi, nech ich pozrie." if zle
                 else " Nemusíte robiť nič.")
        upozorni(self.k, NADPIS, text)
        self._ohlas_doplnky()
        return Vysledok(1, text, {"verzia": r["z_verzie"], "kroky_na_pozretie": zle})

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
                zaloha.zdvihni_potichu(self.k)
                try:
                    vysledok = self._samo()
                except Exception as e:          # aj nečakaná chyba: beží to samo, inak by sa o nej nikto nedozvedel
                    vysledok = self._porucha("nasadenie", None, e)
                vysledok = self._opravy_po(vysledok)
                with contextlib.suppress(ChybaPrikazu, OSError):
                    zapis_stav(posledny_beh={"cas": self.cas(), "kod": vysledok.kod, "text": vysledok.text})
                return vysledok
        except PraveBezi as e:
            return Vysledok(0, str(e))

    def _opravy_po(self, vysledok: Vysledok) -> Vysledok:
        """Jedna zmena za hodinu: keď sa práve menila verzia alebo treba dokončiť návrat, opravy počkajú."""
        try:
            if "verzia" in vysledok.udaje or nacitaj_stav().get("rozrobene"):
                return vysledok
            oprava = self._opravy()
            self._bez_poruchy("opravy")
            return oprava or vysledok
        except Exception as e:                  # skupina nesmie zastaviť aktualizácie
            return self._porucha("opravy", None, e) if vysledok.kod == 0 else vysledok

    def _samo(self) -> Vysledok:
        if nacitaj_stav().get("rozrobene"):
            return self._navrat()
        self._uprac()
        if nacitaj_stav().get("cakajuce"):
            upozorni(self.k, NADPIS, "")
        na_vetve = bool(nacitaj_stav().get("vetva"))
        try:
            n = nacitaj_nastavenie()
            if dovod := self._nenastavene(n):
                if (suhlas("aktualizacie") is None and not nacitaj_stav().get("otazka_aktualizacii")
                        and K.zaznam(self.k, "13-odovzdanie") and _posli(self.k, NADPIS, dovod)):
                    zapis_stav(otazka_aktualizacii=True)
                return self.vetvy.strazca([]) if na_vetve else Vysledok(0, dovod)
            zoznam = self._zoznam(n)
        except CHYBY as e:
            if na_vetve:                        # že je vetva škodlivá, sa povie, aj keď sa zoznam vydaní nedá stiahnuť
                self.vetvy.strazca(None)
            return self._porucha("zoznam", None, e)
        self._bez_poruchy("zoznam")

        verzia, teraz, s = self.verzia(), self.cas(), nacitaj_stav()
        vsetky = self._na_rade(zoznam, verzia, n)
        if na_vetve:                            # hlavná verzia by zmenila základ, nad ktorým vetva stojí
            return self.vetvy.strazca([v for v in vsetky if druh(v) == "bezpecnostne"])
        dostupne = dosiahnutelne(vsetky, verzia)
        zlyhane = s.get("zlyhane", [])
        mozne = samostatne(dostupne, n, zlyhane)
        # Zlyhanie zostáva zapísané a naďalej blokuje aj staršie funkčné vydania.
        if not mozne:
            mozne = [v for v in dostupne if v.verzia in zlyhane
                     and samostatne([v], n, [z for z in zlyhane if z != v.verzia])
                     and _smie_znova(s, v, verzia, n, self.k.stroje.get("mozog"), teraz)]
        # Každý druh má vlastný odklad. Pred jeho koncom dostane človek upozornenie znova, preto sa staré zabudne.
        neodlozene = [v for v in mozne if teraz >= odlozene_do(n, druh(v)) - PREDSTIH[druh(v)]]
        oznamene = {v.verzia: s["oznamene"][v.verzia] for v in neodlozene if v.verzia in s.get("oznamene", {})}
        if not neodlozene:
            self._bez_poruchy("nasadenie")
            if s.get("oznamene"):
                zapis_stav(oznamene=None)
            return self._nic_na_nasadenie(vsetky, verzia, n, vyber(mozne))

        v = vyber(neodlozene)[0]
        predstih, odlozene = PREDSTIH[druh(v)], odlozene_do(n, druh(v))
        o = oznamene.get(v.verzia) or {"zverejnene": min(zoznam.vydane, teraz), "kedy": None}
        if o["kedy"] is None:
            najskor = self._v_okne_od(max(teraz + predstih, odlozene), n["okno"])
            if _posli(self.k, NADPIS, f"Verzia {v.verzia} sa sama nainštaluje najskôr {self._kedy(najskor)}. "
                                      f"{tri_vety(v.zmeny)} {AKO_ODLOZIT.format(druh(v))}"):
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
        return self._nasad(v, n, samo=True)

    def _nic_na_nasadenie(self, vsetky: list, verzia: str, n: dict, odlozene: list) -> Vysledok:
        """Keď oprava existuje, ale na dnešnú verziu sa nedá nasadiť, človek to vie a nič sa nevnucuje."""
        dostupne = {v.verzia for v in dosiahnutelne(vsetky, verzia)}
        chyba = [v for v in vsetky if v.verzia not in dostupne and n[druh(v)]]
        opravy = [v for v in chyba if druh(v) == "bezpecnostne"]
        if odlozene and not opravy:
            return Vysledok(0, " ".join(f"Verzia {v.verzia} je odložená do {self._kedy(odlozene_do(n, druh(v)))}."
                                        for v in odlozene))
        if not chyba:
            return Vysledok(0, f"Verzia {verzia} je najnovšia, ktorú si domácnosť môže sama nainštalovať.")
        v = (opravy or chyba)[-1]
        co = "Bezpečnostná oprava" if opravy else "Nová verzia"
        text = f"{co} {v.verzia} sa na vašu verziu {verzia} nedá nainštalovať. "
        text += (f"Dostali by ste ju spolu s funkčnými aktualizáciami, ktoré máte {'odložené' if n['funkcne'] else 'vypnuté'}; "
                 "ako to bude ďalej, je na vás."
                 if odlozene or not n["funkcne"] else "Všetko funguje ďalej, nemusíte robiť nič.")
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
            if self._nenastavene(n, rucne=True):
                return Vysledok(3, self._nenastavene(n, rucne=True))
            if nacitaj_stav().get("vetva"):
                return Vysledok(1, f"{self.vetvy.stav_vetou()} Hlavnú verziu aktualizujte až po návrate, vetva stojí presne na "
                                   f"tej dnešnej.")
            self._uprac()
            zoznam, teraz = self._zoznam(n), self.verzia()
            mozne = dosiahnutelne(self._na_rade(zoznam, teraz, n), teraz)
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

    def _potvrd_snimku(self, zaznam, potvrd, *, rozrobene=False):
        kedy = self._kedy(zaznam["cas"])
        text = f"Všetky tri stroje sa vrátia do stavu z {kedy}. Čo pribudlo odvtedy, sa stratí vrátane nových hesiel."
        if not rozrobene:
            text += " Ak chcete zachovať údaje a vrátiť len programy, použite bin/domov vrat --len-programy."
        if potvrd is None:
            return Vysledok(3, f"{text} Návrat musí potvrdiť človek vo svojom termináli príkazom bin/domov vrat.")
        if not potvrd(text):
            return Vysledok(3, "Návrat ste nepotvrdili, nič sa nezmenilo.")
        return None

    def _ciel_navratu(self):
        """Aj pri rovnakom čase môže ísť o inú snímku. Porovnávame celý záznam aj cieľovú verziu."""
        s = nacitaj_stav()
        if r := s.get("rozrobene"):
            return "rozrobene", None, None, r
        if vetva := s.get("vetva"):
            return "vetva", None, None, vetva
        teraz, spat = self.verzia(), self._predosla()
        p = s.get("posledna") or {}
        snimka = spat and p.get("verzia") == teraz and any(x["meno"] == p["snimka"] for x in s.get("snimky", []))
        return "snimka" if snimka else "programy", teraz, spat, p

    def vrat(self, *, potvrd=None, len_programy=False, zacni=lambda: None, zamok=contextlib.nullcontext) -> Vysledok:
        """Po súhlase znova overí cieľ pod oboma zámkami. Bez snímky vráti len programy."""
        ciel = copy.deepcopy(self._ciel_navratu())
        druh, teraz, spat, p = ciel
        prerusene = druh == "rozrobene" and p["faza"] == "nasadzuje"
        if prerusene and len_programy:
            return Vysledok(3, "Najprv treba dokončiť prerušený návrat. Spustite bin/domov vrat v termináli.")
        if prerusene or druh == "snimka" and not len_programy:
            if stop := self._potvrd_snimku(p, potvrd, rozrobene=prerusene):
                return stop
        with zamok(), jediny_beh():
            if self._ciel_navratu() != ciel:
                return Vysledok(3, "Cieľ návratu sa medzitým zmenil. Nič sa nezmenilo, spustite bin/domov vrat znova.")
            if druh == "rozrobene":
                zacni()
                return self._navrat()
            if druh == "vetva":
                zacni()
                return self.vetvy._hlavna()
            if spat is None:
                return Vysledok(1, f"Pred verziou {teraz} nie je zapísaná žiadna, na ktorú by sa dalo vrátiť.")
            if druh == "snimka" and not len_programy:
                zacni()
                self.k.zapis(f"Vraciam verziu {spat} aj stroje do stavu z {self._kedy(p['cas'])}.")
                zapis_stav(rozrobene={**p, "z_verzie": spat, "faza": "nasadzuje", "neuspech": "clovek", "rucne": True})
                return self._navrat()
            zacni()
            stavy = K.stav(self.k, self.extra)
            kroky = self._hotove_kroky(stavy)
            # Kanál bez súhlasu je tu hotový aj bez krokov, na ktorých v staršej verzii stojí. Tie ani chýbajúce spojenie nesmú
            # návrat zrušiť, preto sa krok len skúsi.
            skusi = [K.KANAL] if K.KANAL in kroky and not K.nacitaj_kroky(self.extra)[K.KANAL].potrebuje(self.k) else []
            plan = self._plan(spat, [i for i in kroky if i not in skusi], stavy, skusi)
            self.k.zapis("Pri návrate samotných programov zostanú osobné vety uložené oddelene. "
                         "Verzia bez osobnej pamäte ich neprečíta. Nové vety v nej budú spoločné.")
            return self._vymen(self._priprav(spat, kroky, len_programy=True), plan, p["jednotky"] if p.get("verzia") == teraz else None)

    def prehlad(self) -> Vysledok:
        """Stav a čo príde. Na strojoch nič nemení."""
        n, verzia = nacitaj_nastavenie(), self.verzia()
        vety = [f"Nainštalovaná verzia je {verzia}."]
        if nacitaj_stav().get("vetva"):
            vety.append(self.vetvy.stav_vetou())
        udaje = {"verzia": verzia, "nastavenie": n, "vydanie": None}
        for d, nazov in DRUHY.items() if suhlas("aktualizacie") is not None else ():
            odklad = f", odložené do {self._kedy(odlozene_do(n, d))}" if n[d] and odlozene_do(n, d) > self.cas() else ""
            vety.append(f"{nazov} sú {'zapnuté' if n[d] else 'vypnuté'}{odklad}.")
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
        try:
            udaje["suhlas"] = suhlasy.cakaju(self.k)
        except CHYBY:                           # stroj mozog neodpovedá, prehľad vydaní to nezdrží
            udaje["suhlas"] = {}
        udaje["posledny_beh"] = nacitaj_stav().get("posledny_beh")
        if udaje["suhlas"]:
            vety.append(f"Na vašu odpoveď čaká: {' '.join(udaje['suhlas'].values())} Zapíše ju bin/domov suhlas.")
        return Vysledok(kod, "\n".join(vety), udaje)

    def _co_pride(self, n: dict, verzia: str, udaje: dict) -> list:
        s = nacitaj_stav()
        if s.get("rozrobene"):
            return ["Posledná aktualizácia sa prerušila. Najbližší beh vráti predošlú verziu, najneskôr do hodiny a štvrť."]
        if s.get("vetva"):
            return ["Kým je zapnutá vetva, hlavné aktualizácie sa samy neinštalujú."]
        vsetky = self._na_rade(self._zoznam(n), verzia, n)
        mozne = dosiahnutelne(vsetky, verzia)
        samy = vyber(samostatne(mozne, n, s.get("zlyhane", [])))
        if not samy:
            if not mozne:
                return ["Nič novšie pre vás teraz nie je." if not vsetky
                        else f"Verzia {vsetky[-1].verzia} vyšla, ale z vašej sa na ňu nedá prejsť."]
            v = mozne[-1]
            udaje["vydanie"] = {"verzia": v.verzia, "druh": druh(v), "samo": False}
            preco = "sama sa už nenainštaluje, tu ste ju vrátili alebo neprešla kontrolou" if n[druh(v)] \
                else f"{DRUHY[druh(v)].lower()} máte vypnuté"
            return [f"Vyšla verzia {v.verzia}, {preco}. Spustíte ju príkazom bin/domov aktualizuj {v.verzia}."]
        teraz, vety = self.cas(), []
        for v in reversed(samy):                # v údajoch ostane to, čo príde prvé
            kedy = (s.get("oznamene", {}).get(v.verzia) or {}).get("kedy")
            najskor = self._v_okne_od(max((teraz if kedy is None else kedy) + PREDSTIH[druh(v)], odlozene_do(n, druh(v)), teraz),
                                      n["okno"])
            udaje["vydanie"] = {"verzia": v.verzia, "druh": druh(v), "samo": True, "zmeny": list(v.zmeny),
                                "najskor": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(najskor))}
            vety.insert(0, f"Verzia {v.verzia} sa sama nainštaluje najskôr {self._kedy(najskor)}. {tri_vety(v.zmeny)}")
        return vety


def _vymenuj(prekazky: set) -> str:
    return ", ".join(PREKAZKY.get(p, p) for p in sorted(prekazky))
