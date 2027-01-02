"""Denná stráž počítača: `bin/domov over --straz`, každých päť minút ju spustí časovač.

Nočná kontrola (rd/kontrola.py) povie o probléme až po dvoch nociach. Stráž je ľahká: číta len to, čo počítač, Proxmox a disky
už vedia, nič neplatí a o domácnosti nič neposiela von. Celá kontrola beží raz za štvrťhodinu, medzi tým len skúška internetu.

  disky     počítač, úložiská strojov, disk záloh a disk Home Assistanta s jeho databázou, aj kedy sa pri dnešnom tempe zaplnia
  zdravie   chyby a teplota diskov podľa SMART (spiaci disk nezobudí) a teplota procesora
  pamäť     počítač, ktorému dochádza, a stroj, ktorý narazil na svoj strop
  stroje    stroj domácnosti, ktorý stojí alebo v Proxmoxe chýba
  adresy    zmenenú adresu stroja ha alebo mozog zapíše do profilu sám cestou kroku 06, inak povie, čo treba spraviť v routeri
  internet  výpadok dlhší ako desať minút povie po návrate jednou vetou; len so súhlasom SUHLAS, lebo sa pýta dvoch verejných
            stránok a tie uvidia internetovú adresu domácnosti

Časť, ktorú sa nepodarí skontrolovať, je tiež problém: stráž nikdy nepovie „v poriadku“ o tom, čo nevidela. O jednej príčine
povie jednu správu a po náprave druhú. V noci povie len to, čo ohrozuje dom: stojaci stroj a disk, ktorý sa zaplní do rána.
Počas aktualizácie, zálohy a práce na krokoch mlčí a zámky len vyskúša: človek, ktorý práve spúšťa krok, má prednosť. Uprace
len vlastné zvyšky staršie ako deň, každý podľa presného mena: dočasné súbory aktualizácie a zápisov stavu a dočasný priečinok
zálohy do skupiny. Zálohy strojov nemaže nikdy. Čo našla, vidí modul samokontrola (kardea_strazca.py straz) aj bin/domov over;
keď sa to do Home Assistanta nedostane, je to ďalší problém.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import time
from dataclasses import replace

from rd import aktualizacia as A
from rd import kroky as K
from rd import zaloha
from rd.kroky import Zistenie
from rd.kroky import k01_stroje as k01
from rd.kroky import k06_domacnost as k06
from rd.kroky.k08_hlas import STRAZCA
from rd.stroj import ChybaPrikazu

STAV_SUBOR = "/var/lib/redimo-domov/straz.json"
NADPIS = "Počítač domácnosti"
ID_UPOZORNENIA = "redimo_domov_straz_"
SUHLAS = "straz_internet"            # profil domácnosti, pole suhlasy; bez odpovede sa von nepýta nikoho
MINUTA, HODINA, DEN = 60, 3600, 86400
PLNA = 14 * MINUTA                   # celá kontrola raz za štvrťhodinu; časovač ide každých päť minút s malým rozptylom
NOC = (22, 7)                        # od desiatej večer do siedmej ráno povie len to, čo ohrozuje dom
POTVRDENE = 2                        # problém musí vidieť dve celé kontroly po sebe, chvíľkový výkyv človeka netrápi
PLNY_PERCENT, PLNY_BAJTY = 5, 2 * 1024 ** 3
RYCHLO = 2 * DEN                     # disk, ktorý sa pri dnešnom tempe zaplní skôr, sa plní rýchlo
TEMPO_OD, VZORKY = 3 * HODINA, 26 * HODINA      # z kratšieho úseku by sa tempo len hádalo; vzorka je jedna za hodinu
TEPLOTA_DISKU, TEPLOTA_PROCESORA = 65, 90
PAMAT_PERCENT, PLNY_STROJ = 5, 0.95
VYPADOK = 10 * MINUTA                # kratší výpadok internetu človek nespozná; skúška každých päť minút ho nepreskočí
INTERNET = ("https://deb.debian.org/", "https://www.home-assistant.io/")
UPRATAT_PO, OPRAVA_PO = HODINA, HODINA
STARSIE = 24 * 60                    # minúty, mladší zvyšok môže ešte niekto používať (ako zaloha.VEK_ROZPISANEJ)
STARA = 2 * HODINA                   # staršiemu výsledku stráže bin/domov over neverí
DOCASNE_DOMA = os.path.dirname(A.STAV_SUBOR)
# Dočasný priečinok aktualizácie (tempfile) a rozpísaný zápis stavu (rd/aktualizacia.py, rd/kroky/__init__.py, rd/stroj.py).
VZORY_DOMA = {"d": re.compile(r"\.vydanie-[a-z0-9_]{8}", re.ASCII),
              "f": re.compile(r"[\w.-]+\.docasny(?:-[0-9a-f]{1,12})?", re.ASCII)}
DOCASNE_MOZGU = "/var/tmp"            # na stroji mozog, dočasný priečinok zálohy do skupiny (zaloha.DOCASNY)
ARC = "/proc/spl/kstat/zfs/arcstats"
CHYBY = (ChybaPrikazu, OSError, ValueError, KeyError, TypeError, AttributeError)

RADA_MIESTO = "Povedzte agentovi, nech uvoľní miesto; čo zaberá najviac, ukáže Proxmox."
RADA_ZALOHY = "Povedzte agentovi, nech zníži počet uchovávaných záloh, alebo pripojte väčší disk."
RADA_HA = ("V Home Assistante skráťte, koľko dní si pamätá históriu (Nastavenia, Systém, Úložisko), alebo povedzte agentovi, nech "
           "pozrie databázu.")
RADA_VETRANIE = "Skontrolujte, či počítač nie je zakrytý, zaprášený alebo pri zdroji tepla, a povedzte to agentovi."
RADA_ROUTER = ("Dom ju skúša zapísať do profilu sám každú hodinu; keď čaká návrh profilu, najprv ho potvrďte príkazom "
               "bin/domov prijmi-profil. Aby sa adresa nemenila, rezervujte ju v routeri pre tento stroj; adresu aj MAC vypíše "
               "bin/domov over 01-stroje.")
RADA_PEVNA = "Skontrolujte sieť stroja v Proxmoxe (Network), má mať adresu z nastavenia inštalácie; povedzte to agentovi."
RADA_NEVIE = ("Povedzte to agentovi, nech spustí bin/domov over --straz; "
              + K.pozri_zaznam("hostitel", "redimo-domov-straz") + ".")
# Čo stráž našla, nevie povedať Home Assistantu. Po dvoch celých kontrolách to povie aspoň bin/domov over.
NEDORUCENE = {"co": "Home Assistant sa o stave počítača nedozvie, stráž mu ho nevie odovzdať.",
              "rada": "Skontrolujte, či beží stroj mozog a Home Assistant; " + K.pozri_zaznam("hostitel", "redimo-domov-straz")
              + "."}


# --- stav medzi behmi -----------------------------------------------------------------------------------

def _prazdny() -> dict:
    """problemy = kľúč príčiny -> {co, rada, ok, naliehave, od, videne, povedane, prec}; disky = kľúč -> [[čas, voľné], …];
    povedat = kľúč -> veta, ktorá čaká na deň; internet = zle, od, dnes a vypadok [od, do, koľký v ten deň], ktorý čaká na deň;
    plne, upratane a adresy = kedy naposledy bežala celá kontrola, upratovalo sa a opravovala adresa; nedorucene = koľko celých
    kontrol po sebe sa výsledok nedostal do Home Assistanta."""
    return {"cas": 0, "problemy": {}, "disky": {}, "internet": {"zle": 0, "od": 0, "dnes": [], "vypadok": None}, "povedat": {},
            "plne": 0, "upratane": 0, "adresy": 0, "nedorucene": 0}


def _cislo(hodnota) -> bool:
    return isinstance(hodnota, (int, float)) and not isinstance(hodnota, bool)


def _internet_zo_suboru(i: dict) -> dict:
    vypadok = i.get("vypadok")
    dnes = i.get("dnes")
    return {"zle": i["zle"] if type(i.get("zle")) is int else 0, "od": i["od"] if _cislo(i.get("od")) else 0,
            "dnes": [v for v in dnes if isinstance(v, list) and len(v) == 3] if isinstance(dnes, list) else [],
            "vypadok": vypadok if isinstance(vypadok, list) and len(vypadok) == 3 and all(map(_cislo, vypadok)) else None}


def nacitaj_stav() -> dict:
    """Pokazený súbor znamená len to, že sa počíta odznova. Človek tým nanajvýš dostane jednu správu druhýkrát."""
    stav = _prazdny()
    try:
        with open(STAV_SUBOR, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return stav
    for kluc, predvolene in list(stav.items()):
        hodnota = data.get(kluc) if isinstance(data, dict) else None
        cislo = isinstance(predvolene, int) and _cislo(hodnota)
        if cislo or not isinstance(predvolene, int) and isinstance(hodnota, type(predvolene)):
            stav[kluc] = hodnota
    stav["problemy"] = {k: p for k, p in stav["problemy"].items()
                        if isinstance(p, dict) and isinstance(p.get("co"), str) and type(p.get("videne", 0)) is int}
    stav["povedat"] = {k: v for k, v in stav["povedat"].items() if isinstance(v, str)}
    stav["internet"] = _internet_zo_suboru(stav["internet"])
    return stav


# --- čisté rozbory ----------------------------------------------------------------------------------------

def je_noc(c) -> bool:
    return c.tm_hour >= NOC[0] or c.tm_hour < NOC[1]


def do_rana(teraz: float, miestny=time.localtime) -> float:
    """Sekundy do najbližšej siedmej ráno."""
    c = miestny(teraz)
    return (NOC[1] * HODINA - (c.tm_hour * HODINA + c.tm_min * 60 + c.tm_sec)) % DEN or DEN


def _hodina(cas: float, miestny) -> str:
    c = miestny(cas)
    return f"{c.tm_hour}:{c.tm_min:02d}"


def _den(cas: float, miestny) -> tuple:
    return tuple(miestny(cas)[:3])


def kedy(cas: float, teraz: float, miestny=time.localtime) -> str:
    c = miestny(cas)
    if _den(cas, miestny) == _den(teraz, miestny):
        return f"ešte dnes okolo {c.tm_hour}:00"
    if _den(cas, miestny) == _den(teraz + DEN, miestny):
        return f"zajtra okolo {c.tm_hour}:00"
    return f"asi {c.tm_mday}. {c.tm_mon}."


def rozbor_df(text: str) -> tuple | None:
    """(celkom, voľné) v bajtoch z `df -P -k <cesta>`."""
    riadky = text.strip().splitlines()
    c = riadky[-1].split() if len(riadky) >= 2 else []
    if len(c) >= 4 and c[1].isdigit() and c[3].isdigit() and int(c[1]):
        return int(c[1]) * 1024, int(c[3]) * 1024
    return None


def rozbor_fsinfo(text: str) -> tuple | None:
    """(celkom, voľné) disku s údajmi Home Assistanta z `qm guest cmd <id> get-fsinfo`. Na ňom je aj jeho databáza."""
    try:
        disky = [d for d in json.loads(text) if int(d.get("total-bytes") or 0) > 0]
        d = (next((d for d in disky if d.get("mountpoint") == "/mnt/data"), None)
             or max(disky, key=lambda d: int(d["total-bytes"])))
        celkom = int(d["total-bytes"])
        return celkom, max(0, celkom - int(d.get("used-bytes") or 0))
    except (ValueError, TypeError, AttributeError, KeyError):           # max() z prázdneho zoznamu je tiež ValueError
        return None


def rozbor_pamate(meminfo: str, arc: str = "") -> tuple | None:
    """(celkom, dostupné) v bajtoch z /proc/meminfo. Vyrovnávaciu pamäť ZFS jadro uvoľní, keď ju niekto potrebuje, ráta sa preto
    ako dostupná."""
    hodnoty = {m[1]: int(m[2]) * 1024 for m in re.finditer(r"^(\w+):\s+(\d+) kB$", meminfo, re.M)}
    if not hodnoty.get("MemTotal") or "MemAvailable" not in hodnoty:
        return None
    zfs = {m[1]: int(m[2]) for m in re.finditer(r"^(size|c_min)\s+\d+\s+(\d+)$", arc, re.M)}
    navyse = max(0, zfs.get("size", 0) - zfs.get("c_min", 0))
    return hodnoty["MemTotal"], min(hodnoty["MemTotal"], hodnoty["MemAvailable"] + navyse)


def rozbor_zoznamu_diskov(text: str) -> list | None:
    """[(zariadenie, druh)] z `smartctl --scan -j`; čo nemá bežný tvar, sa nepoužije. None, keď výpis nie je zoznam diskov."""
    try:
        zariadenia = [(str(z["name"]), str(z.get("type") or "auto")) for z in json.loads(text)["devices"][:16]]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return [(meno, druh) for meno, druh in zariadenia
            if re.fullmatch(r"/dev/[\w/-]{1,40}", meno) and re.fullmatch(r"[\w,+-]{1,20}", druh)]


def rozbor_smart(text: str) -> dict | None:
    """{"zdravy", "teplota", "model"} z `smartctl -j`; None, keď disk nič nepovedal, napríklad spí."""
    try:
        d = json.loads(text)
        zdravy, teplota = (d.get("smart_status") or {}).get("passed"), (d.get("temperature") or {}).get("current")
        model = re.sub(r"[^\w .-]", "", str(d.get("model_name") or ""))[:60].strip()
    except (ValueError, AttributeError):
        return None
    zdravy = zdravy if isinstance(zdravy, bool) else None
    teplota = teplota if type(teplota) is int else None
    return None if zdravy is None and teplota is None else {"zdravy": zdravy, "teplota": teplota, "model": model}


def zaplni_sa_o(vzorky: list, teraz: float, volne: int) -> float | None:
    """Za koľko sekúnd sa disk pri tempe od najstaršej vzorky zaplní; None, keď sa neplní alebo je na odhad priskoro."""
    starsie = [v for v in vzorky if TEMPO_OD <= teraz - v[0] <= VZORKY]
    if not starsie:
        return None
    cas, predtym = min(starsie)[:2]
    tempo = (predtym - volne) / (teraz - cas)
    return volne / tempo if tempo > 0 else None


def pridaj_vzorku(vzorky: list, teraz: float, volne: int) -> list:
    vzorky = [v for v in vzorky if 0 <= teraz - v[0] <= VZORKY]
    if not vzorky or teraz - vzorky[-1][0] >= HODINA - 300:
        vzorky.append([teraz, volne])
    return vzorky


def problem_disku(kde: str, celkom: int, volne: int, o: float | None, rada: str, teraz: float,
                  miestny=time.localtime) -> dict | None:
    """Plný disk, alebo taký, ktorý sa pri dnešnom tempe zaplní do dvoch dní. Do rána je to naliehavé aj v noci."""
    plny = volne < max(celkom * PLNY_PERCENT / 100, PLNY_BAJTY)
    if not plny and (o is None or o >= RYCHLO):
        return None
    kde = kde[0].upper() + kde[1:]
    co = f"{kde} je voľných {'už len ' if plny else ''}{volne * 100 // celkom} % ({zaloha._miesto(volne)})."
    if o is not None and o < 30 * DEN:
        co += f" Pri dnešnom tempe sa zaplní {kedy(teraz + o, teraz, miestny)}."
    naliehave = o is not None and o <= do_rana(teraz, miestny) or volne * 100 < celkom
    return {"co": co, "rada": rada, "naliehave": naliehave, "ok": f"{kde} je už zasa dosť miesta."}


def internet_po_skuske(i: dict, ide: bool, teraz: float, miestny=time.localtime) -> list | None:
    """Zapíše výsledok skúšky internetu. Vráti [od, do, koľký v ten deň] pre výpadok, ktorý sa práve skončil, nešiel pri dvoch
    skúškach po sebe a trval aspoň VYPADOK, inak None. Vetu z neho zloží až veta_vypadku v čase, keď ju človek dostane."""
    if not ide:
        i.update(zle=i.get("zle", 0) + 1, od=i.get("od") or teraz)
        return None
    vypadok = None
    if i.get("zle", 0) >= 2 and teraz - i["od"] >= VYPADOK:
        den = time.strftime("%Y-%m-%d", miestny(teraz))
        i["dnes"] = [v for v in i.get("dnes", []) if v[0] == den] + [[den, i["od"], teraz]]
        vypadok = [i["od"], teraz, len(i["dnes"])]
    i.update(zle=0, od=0)
    return vypadok


def veta_vypadku(vypadok: list, teraz: float, miestny=time.localtime) -> str:
    """Veta o výpadku podľa toho, kedy ju človek počuje: ráno po noci je výpadok z večera „včera“, nie „dnes“."""
    od, do, n = vypadok
    cas = f"od {_hodina(od, miestny)} do {_hodina(do, miestny)}"
    if _den(do, miestny) == _den(teraz, miestny):
        return f"Internet nešiel {cas}" + (f", dnes už {n}. raz." if n > 1 else ".")
    c = miestny(do)
    den = "Včera" if _den(do, miestny) == _den(teraz - DEN, miestny) else f"{c.tm_mday}. {c.tm_mon}."
    return f"{den} internet nešiel {cas}" + (f", v ten deň už {n}. raz." if n > 1 else ".")


def zluc(stare: dict, nove: dict, teraz: float) -> dict:
    """Problémy po tejto kontrole. Trvajúci si nechá, odkedy je a či ho človek počul. Vyriešený, o ktorom človek vie, ostane so
    značkou prec, kým sa mu nepovie, že je po ňom."""
    vysledok = {}
    for kluc, p in nove.items():
        h = stare.get(kluc) or {}
        vysledok[kluc] = {**p, "od": h.get("od", teraz), "videne": int(h.get("videne", 0)) + 1, "povedane": h.get("povedane") is True,
                          "prec": False}
    for kluc, h in stare.items():
        if kluc not in nove and h.get("povedane") is True:
            vysledok[kluc] = {**h, "prec": True}
    return vysledok


def na_povedanie(problemy: dict, noc: bool) -> tuple[list, list]:
    """(nové príčiny, ktoré treba povedať; vyriešené, o ktorých treba povedať, že je po nich). V noci len to, čo ohrozuje dom."""
    nove = [k for k, p in problemy.items() if not p["prec"] and not p["povedane"] and p["videne"] >= POTVRDENE
            and (p.get("naliehave") or not noc)]
    return nove, [] if noc else [k for k, p in problemy.items() if p["prec"]]


def aktivne(problemy: dict) -> list:
    return [p for p in problemy.values() if not p.get("prec") and p.get("videne", 0) >= POTVRDENE]


def zle(stav: dict) -> list:
    """Čo práve treba pozrieť, aj to, že sa to Home Assistant nedozvie."""
    return aktivne(stav["problemy"]) + ([NEDORUCENE] if stav["nedorucene"] >= POTVRDENE else [])


# --- kedy mlčať ---------------------------------------------------------------------------------------------

def mlci(k, teraz: float) -> str:
    """Prečo má stráž teraz mlčať, inak prázdny text. Zámky len vyskúša a hneď pustí."""
    try:
        with A.jediny_beh():
            pass
    except A.PraveBezi:
        return "Práve beží aktualizácia"
    try:
        with K.jeden_krok():
            pass
    except K.KrokBezi:
        return "Práve beží krok inštalácie"
    with contextlib.suppress(*CHYBY):
        if float(k.stroje["mozog"].citaj(K.UDRZBA).decode("ascii")) > teraz:
            return "Na dome sa práve pracuje"
    with contextlib.suppress(ChybaPrikazu, OSError):
        if zaloha.bezi_zaloha(k.stroje["hostitel"]):
            return "Beží záloha strojov"
    return ""


# --- čo stráž zistí ---------------------------------------------------------------------------------------

def _nevie(problemy: dict, kluc: str, co: str) -> None:
    """Časť, ktorú stráž nevidela, nie je v poriadku, ale neznáma."""
    problemy[f"kontrola:{kluc}"] = {"co": f"Stráž nevie skontrolovať {co}.", "rada": RADA_NEVIE, "naliehave": False,
                                    "ok": f"Stráž už zasa vie skontrolovať {co}."}


def _text(s, cesta: str) -> str:
    try:
        return s.citaj(cesta).decode("utf-8", "replace")
    except (OSError, ChybaPrikazu):
        return ""


def _stroje(h) -> dict:
    """Naše stroje zo zoznamu Proxmoxu aj so stavom a pamäťou: kľúč -> záznam. Nečitateľný zoznam je chyba, nie „nič tam nie je“."""
    text = h.spusti(["pvesh", "get", "/cluster/resources", "--type", "vm", "--output-format", "json"], cita=True).text
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError("Proxmox nevrátil zoznam strojov")
    nase = {}
    for z in data:
        kluc = next((c for c, m in k01.MENA.items() if isinstance(z, dict) and m == z.get("name")), None)
        if kluc and k01.TAG in str(z.get("tags", "")).split(";"):
            nase[kluc] = z
    return nase


def _disky(k, h, problemy: dict, ha_bezi: bool) -> dict:
    """Kľúč -> (kde, celkom, voľné, rada) v bajtoch. Disk, ktorého miesto sa nedá zistiť, je problém."""
    disky = {}
    if d := rozbor_df(h.spusti(["df", "-P", "-k", "/"], over=False, cita=True).text):
        disky["pocitac"] = ("na disku počítača", *d, RADA_MIESTO)
    else:
        _nevie(problemy, "disk", "voľné miesto na disku počítača")
    uloziska = zaloha.rozbor_ulozisk(h.spusti(["pvesm", "status"], over=False, cita=True).text)
    if not uloziska:                             # aspoň jedno úložisko má každý Proxmox
        _nevie(problemy, "uloziska", "voľné miesto na úložiskách strojov")
    zalohy, strojov = (k.nastavenie.get("zalohy") or {}).get("ulozisko"), set()
    with contextlib.suppress(ChybaPrikazu):      # chýbajúci stroj povie časť o strojoch
        for kluc, id_ in zaloha.nase_stroje(h).items():
            strojov |= zaloha.uloziska_diskov(kluc, zaloha.nastavenie_stroja(h, kluc, id_))
    for meno in sorted(strojov | ({zalohy} - {None})):
        u = uloziska.get(meno)
        if u and u["aktivne"] and u["celkom"]:
            zal = meno == zalohy and meno not in strojov
            disky[f"ulozisko:{meno}"] = (f"na {'disku záloh' if zal else 'úložisku strojov'} {meno}", u["celkom"] * 1024,
                                         u["volne"] * 1024, RADA_ZALOHY if zal else RADA_MIESTO)
    if (ha := k.stroje.get("ha")) is not None:
        if d := rozbor_fsinfo(h.spusti(["qm", "guest", "cmd", str(ha.id), "get-fsinfo"], over=False, cita=True).text):
            disky["ha"] = ("na disku Home Assistanta, kde má aj databázu", *d, RADA_HA)
        elif ha_bezi:                            # stojaci stroj povie časť o strojoch
            _nevie(problemy, "disk_ha", "voľné miesto na disku Home Assistanta")
    return disky


def _miesto(k, h, stav, teraz, miestny, problemy, ha_bezi: bool) -> None:
    disky = {}
    for kluc, (kde, celkom, volne, rada) in _disky(k, h, problemy, ha_bezi).items():
        vzorky = stav["disky"].get(kluc) or []
        o = zaplni_sa_o(vzorky, teraz, volne)
        disky[kluc] = pridaj_vzorku(vzorky, teraz, volne)
        if p := problem_disku(kde, celkom, volne, o, rada, teraz, miestny):
            problemy["disk:" + kluc] = p
    stav["disky"] = disky


def teplota_procesora(h) -> int | None:
    teploty = []
    for i in range(16):
        try:
            teploty.append(int(h.citaj(f"/sys/class/thermal/thermal_zone{i}/temp").decode("ascii").strip()) // 1000)
        except FileNotFoundError:
            break
        except (OSError, ValueError, ChybaPrikazu):
            continue
    teploty = [t for t in teploty if 0 < t < 125]
    return max(teploty) if teploty else None


def _zdravie(h, problemy) -> None:
    vypis = h.spusti(["smartctl", "--scan", "-j"], over=False, cita=True)
    zoznam = rozbor_zoznamu_diskov(vypis.text) if vypis.kod == 0 else None
    if zoznam is None:
        _nevie(problemy, "smart", "zdravie a teplotu diskov")
    for meno, druh in zoznam or []:
        d = rozbor_smart(h.spusti(["smartctl", "-n", "standby", "-H", "-A", "-j", "-d", druh, meno], over=False, cita=True,
                                  cas=60).text)
        if d is None:
            continue
        disk = f"Disk {meno}" + (f" ({d['model']})" if d["model"] else "")
        if d["zdravy"] is False:
            problemy[f"smart:{meno}"] = {
                "co": f"{disk} sám hlási poruchu (SMART).", "naliehave": False, "ok": f"{disk} už poruchu nehlási.",
                "rada": "Skontrolujte, či je záloha čerstvá, a disk čoskoro vymeňte; povedzte to agentovi."}
        if d["teplota"] is not None and d["teplota"] > TEPLOTA_DISKU:
            problemy[f"teplota:{meno}"] = {"co": f"{disk} má {d['teplota']} °C.", "rada": RADA_VETRANIE, "naliehave": False,
                                           "ok": f"{disk} už nie je prehriaty."}
    if (t := teplota_procesora(h)) is not None and t > TEPLOTA_PROCESORA:
        problemy["teplota:procesor"] = {"co": f"Procesor počítača má {t} °C.", "rada": RADA_VETRANIE, "naliehave": False,
                                        "ok": "Procesor počítača už nie je prehriaty."}


def _stroje_a_pamat(h, problemy) -> None:
    stroje = _stroje(h)
    pamat = rozbor_pamate(_text(h, "/proc/meminfo"), _text(h, ARC))
    if pamat is None:
        _nevie(problemy, "pamat", "pamäť počítača")
    malo = pamat is not None and pamat[1] * 100 < pamat[0] * PAMAT_PERCENT
    if malo:
        problemy["pamat:pocitac"] = {
            "co": f"Počítaču dochádza pamäť, voľných je len {zaloha._miesto(pamat[1])}.", "naliehave": False,
            "ok": "Počítač má už zasa dosť pamäte.",
            "rada": "Povedzte agentovi, nech pozrie, čo ju zaberá; keď to trvá, pomôže menšia zostava strojov alebo viac pamäte."}
    for kluc in k01.PORADIE:
        meno = k01.MENA[kluc]
        if kluc not in stroje:
            problemy[f"stroj:{kluc}"] = {
                "co": f"Stroj {meno} v Proxmoxe chýba.", "naliehave": True, "ok": f"Stroj {meno} je už zasa v Proxmoxe.",
                "rada": f"Ak ste ho premenovali alebo mu zobrali značku {k01.TAG}, vráťte ich. Inak povedzte agentovi, nech "
                        "spustí bin/domov over 01-stroje; nový stroj ručne nevytvárajte."}
            continue
        z = stroje[kluc]
        if z.get("status") != "running":
            zamok = k01.rozbor_nastavenia(h.spusti([zaloha.NASTROJ[kluc], "config", str(z.get("vmid"))], over=False,
                                                   cita=True).text).get("lock")
            problemy[f"stroj:{kluc}"] = {
                "co": f"Stroj {meno} stojí, hoci má bežať.", "naliehave": True, "ok": f"Stroj {meno} už zasa beží.",
                "rada": k01.rada_zamknuty(kluc, z.get("vmid"), zamok) if zamok else
                "Zapnite ho v Proxmoxe (Start), alebo spustite bin/domov sprav 01-stroje. Ak ste ho vypli zámerne, nevadí."}
        elif kluc != "ha" and z.get("maxmem") and z.get("mem", 0) >= z["maxmem"] * PLNY_STROJ:
            # Stroj s Home Assistantom má pamäť pridelenú celú, jeho číslo o nedostatku nič nehovorí.
            problemy[f"pamat:{kluc}"] = {
                "co": f"Stroj {meno} narazil na strop pamäte" + (" a počítač nemá z čoho pridať." if malo else "."),
                "naliehave": False, "ok": f"Stroj {meno} má už zasa dosť pamäte.",
                "rada": "Povedzte agentovi, nech pozrie, čo ju v stroji zaberá; väčšiu pamäť mu dá väčšia zostava a krok 01-stroje."}


def _oprav_adresy(k, zmenene: list, hlasenia: list) -> tuple[bool, str]:
    """Zapíše skutočné adresy do profilu cestou kroku 06: návrh z platného profilu, jeho kontrola a prijatie so zálohou profilu.
    Návrh, ktorý rozpracoval človek, má prednosť; vtedy nerobí nič. Vráti (podarilo sa, čo ešte ostáva)."""
    kroky, s = K.nacitaj_kroky(), k.stroje["mozog"]
    krok, kontext = kroky["06-domacnost"], replace(k, zapis=hlasenia.append)
    try:
        with K.jeden_krok():
            if krok._rozrobeny(s):
                return False, ""
            adresy = krok._skutocne_adresy(k)
            s.spusti(["rm", "-rf", k06.NAVRH])
            s.spusti(["cp", "-a", k06.PROFIL, k06.NAVRH])
            s.zapis(f"{k06.NAVRH}/stroje.json", k06.doplnene_stroje(k06._citaj_alebo(s, f"{k06.NAVRH}/stroje.json"), adresy),
                    prava=0o644)
            s.zapis(f"{k06.NAVRH}/otazky.json", "[]\n", prava=0o644)
            if krok.prijmi(kontext):
                s.spusti(["rm", "-rf", k06.NAVRH], over=False)
                return False, ""
            zle_kroky = []
            if "mozog" in zmenene:               # jeho adresu má Home Assistant v nastavení hlasu a modulov
                for id_ in ("08-hlas", "09-moduly"):
                    try:
                        zle_kroky += [id_] if id_ in kroky and not all(z.ok for z in K.sprav(id_, kontext)) else []
                    except (ChybaPrikazu, K.NesplneneZavislosti, OSError):
                        zle_kroky.append(id_)
            return True, " ".join(f"bin/domov sprav {i}" for i in zle_kroky)
    except K.KrokBezi:
        return False, ""
    except (ChybaPrikazu, OSError) as e:
        hlasenia.append(f"Adresu sa nepodarilo zapísať do profilu: {e}")
        return False, ""


def _adresy(k, stav, teraz, problemy, spravy, hlasenia) -> None:
    s = k.stroje.get("mozog")
    if s is None or k.stroje.get("ha") is None:
        return
    su = k06.rozbor_adresy(k06._citaj_alebo(s, f"{k06.PROFIL}/stroje.json"))
    if not su:                               # profil ešte nie je, adresy doň zapíše krok 06
        return
    skutocne = k06.Domacnost._adresy_teraz(k)
    zmenene = [m for m in k06.STROJE if skutocne[m] and su.get(m) != skutocne[m]]
    if not zmenene:
        return
    pevna = (k.nastavenie.get("siet") or {}).get("rezim") == "pevna"
    if not pevna and teraz - stav["adresy"] >= OPRAVA_PO:
        stav["adresy"] = teraz
        ok, zvysok = _oprav_adresy(k, zmenene, hlasenia)
        if ok:
            for m in zmenene:
                spravy[f"adresa:{m}"] = (
                    f"{k06.STROJE[m][0].upper()}{k06.STROJE[m][1:]} dostal od routera inú adresu. Dom si ju zapísal sám."
                    + (f" Ešte treba obnoviť nastavenie Home Assistanta, povedzte agentovi, nech spustí {zvysok}." if zvysok
                       else " Nemusíte robiť nič.")
                    + " Aby sa to neopakovalo, rezervujte v routeri adresu pre tento stroj; adresu aj MAC vypíše "
                      "bin/domov over 01-stroje.")
            return
    for m in zmenene:
        problemy[f"adresa:{m}"] = {
            "co": f"{k06.STROJE[m][0].upper()}{k06.STROJE[m][1:]} má inú adresu, než pozná profil domácnosti.",
            "naliehave": False, "ok": f"Adresa stroja {m} už zasa sedí s profilom domácnosti.",
            "rada": (f"V Home Assistante nastavte pevnú adresu {k.nastavenie['siet']['adresy'][m]} (Nastavenia, Systém, Sieť)."
                     if pevna and m == "ha" and (k.nastavenie["siet"].get("adresy") or {}).get(m)
                     else RADA_PEVNA if pevna else RADA_ROUTER)}


def zisti(k, stav: dict, teraz: float, miestny, hlasenia: list) -> tuple[dict, dict]:
    """(príčiny, ktoré práve trvajú; vety, ktoré treba povedať raz). Časť, ktorá sa nedá skontrolovať, nezdrží ostatné, ale
    sama je príčinou."""
    h, problemy, spravy = k.stroje["hostitel"], {}, {}
    casti = (("stroje", "stav strojov a pamäť počítača", lambda: _stroje_a_pamat(h, problemy)),
             ("miesto", "miesto na diskoch", lambda: _miesto(k, h, stav, teraz, miestny, problemy, ha_bezi())),
             ("zdravie", "zdravie diskov", lambda: _zdravie(h, problemy)),
             ("adresy", "adresy strojov", lambda: _adresy(k, stav, teraz, problemy, spravy, hlasenia)))

    def ha_bezi() -> bool:
        return not {"stroj:ha", "kontrola:stroje"} & set(problemy)
    for kluc, co, cast in casti:
        try:
            cast()
        except CHYBY as e:
            _nevie(problemy, kluc, co)
            hlasenia.append(f"Časť stráže sa nedala skontrolovať: {e}")
    return problemy, spravy


# --- internet, len so súhlasom ------------------------------------------------------------------------------------

def smie_internet(k) -> bool:
    """Súhlas domácnosti v profile na stroji mozog. Keď sa profil nedá prečítať, platí nie."""
    s = k.stroje.get("mozog")
    try:
        return s is not None and k06.nacitaj_profil(s)["suhlasy"].get(SUHLAS) is True
    except (ChybaPrikazu, OSError):
        return False


def je_internet(h) -> bool:
    for adresa in INTERNET:
        out = h.spusti(["curl", "-sS", "-m", "10", "-o", "/dev/null", "-w", "%{http_code}", adresa], over=False, cita=True, cas=30)
        if out.kod == 0 and out.text.strip() not in ("", "000"):
            return True
    return False


def _internet(k, stav: dict, teraz: float, miestny, hlasenia: list) -> None:
    i = stav["internet"]
    if not smie_internet(k):
        i.update(zle=0, od=0, vypadok=None)     # bez súhlasu sa nepýta nikoho von a nič o tom nepovie
        return
    try:
        if vypadok := internet_po_skuske(i, je_internet(k.stroje["hostitel"]), teraz, miestny):
            i["vypadok"] = vypadok
    except CHYBY as e:
        hlasenia.append(f"Internet sa nedal vyskúšať: {e}")


# --- upratovanie ------------------------------------------------------------------------------------------------

def _zmaz_stare(s, priecinok: str, patri, hlasenia: list) -> None:
    """Zmaže v priečinku to, čo je staršie ako deň a čo `patri(druh, meno)` spozná ako vlastné. Odkaz nespozná nikdy."""
    vypis = s.spusti(["find", priecinok, "-mindepth", "1", "-maxdepth", "1", "-mmin", f"+{STARSIE}", "-printf", "%y %f\\0"],
                     over=False, cita=True).text
    zmazane = 0
    for zaznam in vypis.split("\0"):
        druh, _, meno = zaznam.partition(" ")
        if druh in ("f", "d") and "/" not in meno and patri(druh, meno):
            prikaz = ["rm", "-rf" if druh == "d" else "-f", "--one-file-system", "--", f"{priecinok}/{meno}"]
            zmazane += s.spusti(prikaz, over=False, cas=600).kod == 0
    if zmazane:
        hlasenia.append(f"Staré dočasné súbory, ktoré po sebe nechal dom, sú zmazané ({zmazane}, {priecinok}).")


def uprac(k, hlasenia: list) -> None:
    """Len vlastné zvyšky staršie ako deň, každý overený presným menom. Nič iné nemaže, ani keď sa podobá; rozpísané zálohy
    strojov nechá nočnej kontrole. Kým beží krok alebo aktualizácia, ktorej zvyšok môže patriť, nerobí nič."""
    try:
        with K.jeden_krok(), A.jediny_beh():
            _zmaz_stare(k.stroje["hostitel"], DOCASNE_DOMA, lambda druh, meno: bool(VZORY_DOMA[druh].fullmatch(meno)), hlasenia)
            if (s := k.stroje.get("mozog")) is not None:
                _zmaz_stare(s, DOCASNE_MOZGU, lambda druh, meno: druh == "d" and bool(
                    zaloha.DOCASNY.fullmatch(f"{DOCASNE_MOZGU}/{meno}")), hlasenia)
    except (K.KrokBezi, A.PraveBezi):
        pass
    except (ChybaPrikazu, OSError) as e:
        hlasenia.append(f"Upratať sa nepodarilo, stráž to skúsi o hodinu: {e}")


# --- správy človeku ----------------------------------------------------------------------------------------------

def _povedz(k, kluc: str, text: str) -> bool:
    """Každá príčina má vlastné označenie. Správa po náprave nahradí tú o probléme, nahromadiť sa nemôžu."""
    id_ = ID_UPOZORNENIA + hashlib.sha256(kluc.encode("utf-8")).hexdigest()[:8]
    out = A._program(k, A.UPOZORNENIE, "--nadpis", NADPIS, "--id", id_, vstup=text)
    return out is not None and out.kod == 0


def _rozpravaj(k, stav: dict, noc: bool, teraz: float, miestny) -> list:
    """Povie, čo treba, a zapíše, čo bolo doručené. Nedoručené skúsi ďalší beh. Vráti vety, ktoré odišli."""
    problemy, odislo = stav["problemy"], []
    nove, prec = na_povedanie(problemy, noc)
    for kluc in nove:
        text = f"{problemy[kluc]['co']} Čo s tým: {problemy[kluc]['rada']}"
        if _povedz(k, kluc, text):
            problemy[kluc]["povedane"] = True
            odislo.append(text)
    for kluc in prec:
        if _povedz(k, kluc, problemy[kluc].get("ok") or "Už je to v poriadku."):
            odislo.append(problemy.pop(kluc).get("ok", ""))
    if noc:
        return odislo
    for kluc, text in list(stav["povedat"].items()):
        if _povedz(k, kluc, text):
            del stav["povedat"][kluc]
            odislo.append(text)
    if vypadok := stav["internet"]["vypadok"]:
        text = veta_vypadku(vypadok, teraz, miestny)
        if _povedz(k, "internet", text):
            stav["internet"]["vypadok"] = None
            odislo.append(text)
    return odislo


def _do_domu(k, teraz: float, problemy: dict) -> bool:
    """Na otázku „čo je v neporiadku?“ dom povie aj toto. Vráti, či to strážca hlasu na stroji mozog prijal."""
    nalezy = [{"co": p["co"], "rada": p.get("rada", "")} for p in aktivne(problemy)]
    try:
        out = k.stroje["mozog"].spusti([STRAZCA, "straz"], vstup=json.dumps({"cas": int(teraz), "nalezy": nalezy},
                                                                            ensure_ascii=False), over=False)
    except CHYBY:
        return False
    return out.kod == 0


# --- jeden beh --------------------------------------------------------------------------------------------------

def _vysledok(stav: dict, hlasenia: list, odislo: list) -> A.Vysledok:
    problemy = zle(stav)
    vety = [p["co"] for p in problemy] or ["Disky, teplota, pamäť, stroje a adresy sú v poriadku."]
    if stav["internet"].get("zle"):
        vety.append("Internet práve nejde, dom ide ďalej bez neho.")
    return A.Vysledok(1 if problemy else 0, "\n".join(vety + hlasenia),
                      {"problemy": [{"co": p["co"], "rada": p.get("rada", "")} for p in problemy], "nove": odislo})


def beh(k, *, cas=time.time, miestny=time.localtime) -> A.Vysledok:
    """Jedna stráž. Celá kontrola raz za štvrťhodinu, inak len internet a správy. Kód 0 = všetko v poriadku, 1 = niečo treba
    pozrieť."""
    teraz, stav = cas(), nacitaj_stav()
    if preco := mlci(k, teraz):
        _do_domu(k, teraz, stav["problemy"])    # Home Assistant vie, že stráž žije, aj keď zámerne mlčí
        with contextlib.suppress(OSError):
            A._zapis_json(STAV_SUBOR, {**stav, "cas": teraz})       # mlčí zámerne, bin/domov over ju preto neohlási ako stojacu
        return A.Vysledok(0, f"{preco}, stráž počíta s tichom.", {"problemy": [], "nove": []})
    hlasenia = []
    plna = teraz - stav["plne"] >= PLNA
    if plna:
        stav["plne"] = teraz
        zistene, spravy = zisti(k, stav, teraz, miestny, hlasenia)
        stav["problemy"] = zluc(stav["problemy"], zistene, teraz)
        stav["povedat"].update(spravy)
        if teraz - stav["upratane"] >= UPRATAT_PO:
            stav["upratane"] = teraz
            uprac(k, hlasenia)
    _internet(k, stav, teraz, miestny, hlasenia)
    odislo = _rozpravaj(k, stav, je_noc(miestny(teraz)), teraz, miestny)
    if plna:
        stav["nedorucene"] = 0 if _do_domu(k, teraz, stav["problemy"]) else stav["nedorucene"] + 1
        if stav["nedorucene"]:
            hlasenia.append("Výsledok stráže sa nepodarilo odovzdať Home Assistantu.")
    A._zapis_json(STAV_SUBOR, {**stav, "cas": teraz})
    return _vysledok(stav, hlasenia, odislo)


def zistenia(teraz: float) -> list:
    """Čo stráž naposledy našla, pre bin/domov over. Kým nebežala ani raz, nehovorí nič: zapne ju až odovzdanie."""
    stav = nacitaj_stav()
    if not stav["cas"]:
        return []
    if not -300 <= teraz - stav["cas"] <= STARA:
        zaznam = K.pozri_zaznam("hostitel", "redimo-domov-straz")
        return [Zistenie(False, "Denná stráž počítača vyše dvoch hodín nebežala.",
                         f"Spustite krok 13-odovzdanie, zapne ju znova; ak nepomôže, {zaznam}.")]
    return [Zistenie(False, p["co"], p.get("rada", "")) for p in zle(stav)] or [
        Zistenie(True, "Denná stráž počítača nenašla nič zlé.")]
