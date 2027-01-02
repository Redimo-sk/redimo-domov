"""Príkaz bin/domov udaje vyber: všetko, čo dom o domácnosti vie, v jednom zašifrovanom súbore (docs/UDAJE.md).

V dome sa nič nemení a nič z neho neodchádza. Údaje zozbiera aj archív zašifruje kardea_udaje.py na stroji mozog: token
Home Assistanta a kľúč trezora ten stroj neopustia a šifrovať vie len on. Tu pribudne, čo vie samotný počítač, všetko
prejde kontrolou tajomstiev a zloží sa v pamäti. Na disk ide až hotový súbor.
"""
from __future__ import annotations

import io
import itertools
import json
import os
import re
import secrets
import sys
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path

from nastroje import kontrola_udajov
from rd import aktualizacia as A
from rd import kontext, kontrola, odovzdanie, pristup, vydanie, zaloha
from rd import kroky as K
from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import nahrad_subor
from rd.kroky.k13_odovzdanie import VYSLEDKY
from rd.navrhy import STAV_SLOVOM
from rd.stroj import ChybaPrikazu

KDE = "/var/lib/redimo-domov/udaje"
ZAZNAM = "/var/lib/redimo-domov/vypisy.jsonl"
KAM = "/opt/kardea/udaje"
PROGRAM = f"{KAM}/kardea_udaje.py"
PROGRAMY = ("kardea_ucenie_udaje.py", "kardea_udaje.py", "kardea_domacnost.py", "kardea_kanal.py", "kardea_kanal_protokol.py", "kardea_trezor_domov.py",
            "kardea_ha_priprava.py")
POZNAMKY = "/home/agent/domov/POZNAMKY.md"
CASOVAC = "redimo-domov-kontrola.timer"
TERMINAL = "/dev/tty"
HODINA, DRZI = 3600, 7 * 86400
ROZROBENY = ".rozrobeny-"
RIADOK_DAT = 65536                            # base64, preto násobok štyroch
ZNAKY = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"    # bez I, L, O a U, ktoré sa pri prepisovaní pletú
ZNACKA = "[vynechané: tajomstvo]"
# Nástroje AI to nastavujú svojim príkazom. Terminál vie agent predstierať, toto po ňom ostane.
AGENTI = ("CLAUDECODE", "CODEX_SANDBOX", "CODEX_THREAD_ID", "GEMINI_CLI", "AI_AGENT")

# Súbor výpisu: ako sa volá a čo v ňom je.
CASTI = {
    "ludia": ("Ľudia", "Kto v domácnosti býva, ako ho dom oslovuje a podľa čoho zistí, či je doma."),
    "clenovia": ("Členovia a ich práva", "Kto má v dome účet, čo smie a odkedy dokedy."),
    "miestnosti": ("Miestnosti", "Izby a miesta tak, ako ich dom pozná."),
    "moduly": ("Moduly a zariadenia", "Čo je zapnuté, ako je to nastavené a ktoré zariadenie čo robí."),
    "nastavenia": ("Nastavenia", "Domácnosť, asistentka, citlivé zariadenia, adresy strojov a ako dopadli kontroly."),
    "pamat": ("Pamäť a pripomienky", "Čo si dom na požiadanie zapamätal, pripomienky a želania pre agenta."),
    "skupina": ("Domáca skupina", "Čo váš dom dáva vedieť ostatným domom skupiny."),
    "siet": ("Sieť domácností", "Čo vaša domácnosť napísala do spoločnej siete."),
    "podpora": ("Správy s podporou", "Čo ste poslali Redimu a čo vám odpovedalo."),
    "navrhy": ("Návrhy agenta", "Čo agent domácnosti navrhol, ako ste rozhodli, a jeho poznámky."),
    "aktualizacie": ("Aktualizácie", "Ktorá verzia beží, kedy prišla a ako dopadla posledná zmena. Zoznam všetkých starších "
                                     "aktualizácií dom nevedie."),
    "dennik": ("Denník domu", "Čo dom oznámil, udalosti a poruchy."),
    "tajomstva": ("Heslá a kľúče", "Len ich mená, hodnoty vo výpise nie sú."),
}
PRIECINKY = {"vlastne-moduly": "Súbory vašich vlastných modulov", "navrhy": "Súbory z návrhov agenta"}
# Čo vie samotný počítač: časť výpisu, kľúč v JSON, ako to volá človek a súbor.
SUBORY = (
    ("nastavenia", "instalacia", "Nastavenie inštalácie", kontext.NASTAVENIE_SUBOR),
    ("nastavenia", "stroje_proxmox", "Stroje v Proxmoxe", kontext.STROJE_SUBOR),
    ("nastavenia", "kroky", "Kroky inštalácie", K.STAV_SUBOR),
    ("nastavenia", "zalohy", "Skúška obnovy zo zálohy", zaloha.STAV_SUBOR),
    ("nastavenia", "odovzdanie", "Čo ste pri odovzdaní vyskúšali", VYSLEDKY),
    ("nastavenia", "pristup", "Prístupy k počítaču, ktoré ste potvrdili ako svoje", pristup.POTVRDENE),
    ("nastavenia", "kontrola", "Čo našla nočná kontrola", kontrola.STAV_SUBOR),
    ("aktualizacie", "nastavenie", "Nastavenie aktualizácií", A.NASTAVENIE_SUBOR),
    ("aktualizacie", "stav", "Posledná aktualizácia", A.STAV_SUBOR),
)
PRECO = {"osobne": "Zvyšok sú osobné veci členov, dostane ich každý vo svojom výpise.",
         "ini": "Zvyšok hovorí aj o niekom inom.", "strop": "Je ich priveľa, vo výpise sú prvé."}
PRECO_SUBOR = {"velky": "je priveľký", "netext": "nie je to text, nedá sa v ňom hľadať heslo",
               "odkaz": "je to odkaz na iné miesto", "meno": "má neprípustné meno"}
CHYBY = {
    "zber": "Údaje sa na stroji mozog nepodarilo zozbierať. Spustite bin/domov over, opravte, čo nájde, a výpis zopakujte.",
    "mozog": "Stroj mozog neodpovedá a skoro všetky údaje sú v ňom. Spustite ho v Proxmoxe a výpis zopakujte.",
    "nevie_kto": "Profil alebo zoznam členov sa nedá prečítať, preto sa nedá bezpečne povedať, čo komu patrí. Spustite "
                 "bin/domov over 06-domacnost. Spoločný výpis bez --osoba urobíte aj teraz.",
}


# --- kto smie ----------------------------------------------------------------------------------

def preco_nie(terminal: bool) -> str:
    """Prázdny text, keď príkaz zadáva správca počítača vo svojom termináli. Agent, hlas ani časovač to nie je."""
    if not terminal or any(p in os.environ for p in AGENTI):
        return "Údaje domácnosti smie vybrať len človek."
    if getattr(os, "geteuid", lambda: 0)() != 0:
        return "Údaje domácnosti smie vybrať len správca počítača."
    try:
        open(TERMINAL, "w").close()
    except OSError:
        return "Údaje domácnosti smie vybrať len človek."
    return ""


def _zmazanie(k, teraz: float) -> str:
    """Zmazanie sa smie sľúbiť, len keď ho má kto urobiť."""
    if k.stroje["hostitel"].spusti(["systemctl", "is-active", CASOVAC], over=False, cita=True).kod == 0:
        return f"Po {_den(teraz + DRZI)} ho tento počítač sám zmaže. Kópie, ktoré si spravíte, nezmaže nikto."
    return (f"Sám sa zatiaľ nezmaže, lebo nočná kontrola ešte nebeží (zapne ju krok 13-odovzdanie). Zmažte ho preto do týždňa "
            f"sami, je v {KDE}.")


def uvod(k, osoba: str | None, sifrovat: bool, teraz: float) -> str:
    """Čo vo výpise bude, kam ho odložiť a kedy sa zmaže. Človek to číta skôr, než výpis vznikne."""
    if osoba:
        co = (f"Vo výpise bude len to, čo dom vie o človeku „{osoba}“, aj veci, ktoré v dome vidí len on. Patrí jemu: sami ho "
              "neotvárajte a heslo nech si z obrazovky odpíše on.")
    else:
        mena = [nazov[:1].lower() + nazov[1:] for cast, (nazov, _) in CASTI.items() if cast != "tajomstva"]
        co = (f"Vo výpise bude: {odovzdanie.vymenuj([*mena, 'súbory vlastných modulov'])}. Osobné veci členov v ňom nebudú, "
              "každý ich dostane vo svojom výpise: bin/domov udaje vyber --osoba <id>.")
    zamok = ("Súbor bude zašifrovaný. Heslo vymyslí program a ukáže ho raz, tu na obrazovke. Držte ho inde ako súbor."
             if sifrovat else
             "POZOR, súbor nebude zašifrovaný. Kto ho dostane do ruky, prečíta si celý život vašej domácnosti.")
    return "\n".join((
        "Výpis údajov domácnosti", co, "Heslá a kľúče v ňom nebudú, len ich mená. Údaje iných domov tiež nie.", zamok,
        "Program nič neposiela. Súbor ostane na tomto počítači a prečíta ho len jeho správca. Odložte si ho na USB disk, ktorý "
        "zamknete, alebo na počítač so zašifrovaným diskom. E-mail, cudzí cloud ani rozhovor s AI naň nie sú dobré miesto.",
        _zmazanie(k, teraz)))


# --- heslo -------------------------------------------------------------------------------------

def ukaz_heslo(citaj) -> str | None:
    """Vymyslí heslo, ukáže ho raz a počká, kým človek prepíše jeho koniec. Bez odpísaného hesla by výpis nikto neotvoril.

    Píše rovno na terminál: štandardný aj chybový výstup sa dajú presmerovať do súboru."""
    heslo = "-".join("".join(secrets.choice(ZNAKY) for _ in range(4)) for _ in range(5))

    def povedz(text: str) -> None:
        with open(TERMINAL, "w", encoding="utf-8") as t:
            t.write(text)
    povedz(f"\nVýpis otvorí len toto heslo. Odpíšte si ho, nikde sa neukladá a znova sa neukáže:\n\n    {heslo}\n\n")
    try:
        for _ in range(3):
            koniec = citaj("Pre potvrdenie prepíšte poslednú skupinu znakov hesla: ")
            if re.sub(r"[\s-]", "", koniec).upper() == heslo[-4:]:
                return heslo.replace("-", "")
            povedz("Posledná skupina nesedí.\n")
        return None
    finally:                                  # aj po Ctrl+C: na obrazovke heslo ostať nesmie
        povedz("\033[2J\033[3J\033[HHeslo je zmazané z obrazovky.\n")


# --- zber --------------------------------------------------------------------------------------

def _zozbieraj(s, osoba: str | None) -> tuple[int, dict]:
    try:
        s.spusti(["install", "-d", "-m", "755", KAM])
        for meno in PROGRAMY:
            nahrad_subor(s, REPO / "jadro" / "kardea" / "bin" / meno, f"{KAM}/{meno}", 0o644)
    except (ChybaPrikazu, OSError):
        return 1, {"chyba": "mozog"}
    out = s.spusti(["python3", "-I", PROGRAM, *(("osoba", osoba) if osoba else ("spolu",))], cas=900, over=False)
    try:
        v = json.loads(out.text)
        return (out.kod, v) if "chyba" in v or "casti" in v else (1, {"chyba": "zber"})
    except (ValueError, TypeError):           # čo program napísal, sa neukáže, mohli by v tom byť údaje
        return 1, {"chyba": "zber"}


def _kolko(x) -> int:
    return len(x) if isinstance(x, (list, dict)) else int(x not in (None, ""))


def _iso(cas: float) -> str:
    return datetime.fromtimestamp(cas).astimezone().isoformat(timespec="seconds")


def _verzie() -> list:
    """Vydania, ktoré sú na počítači; staršie sa po aktualizácii mažú."""
    zapnuta = vydanie.aktualna(A.KOREN)
    znacky = sorted((c.stat().st_mtime, c.name.removeprefix(".overene-")) for c in Path(A.KOREN).glob(".overene-*"))
    return [{"verzia": v, "stiahnuta": _iso(cas), "bezi": v == zapnuta} for cas, v in znacky]


def _poznamky(s) -> str | None:
    """Poznámky si agent píše len niekde. Kód 1 znamená, že súbor nie je, iný, že stroj nejde."""
    kod = s.spusti(["test", "-f", POZNAMKY], over=False, cita=True).kod
    if kod > 1:
        raise ChybaPrikazu("stroj agenti neodpovedá")
    return None if kod else s.citaj(POZNAMKY).decode("utf-8", "replace")


def _z_pocitaca(k, v: dict) -> None:
    """Čo o domácnosti vie samotný počítač a poznámky agenta zo stroja agenti."""
    zdroje = [(cast, co, nazov, lambda cesta=cesta: json.loads(k.stroje["hostitel"].citaj(cesta)))
              for cast, co, nazov, cesta in SUBORY]
    zdroje += [("aktualizacie", "verzie", "Vydania na počítači", _verzie),
               ("nastavenia", "vypisy", "Predošlé výpisy údajov", lambda: [
                   json.loads(r) for r in k.stroje["hostitel"].citaj(ZAZNAM).splitlines()])]
    if k.stroje.get("agenti"):
        zdroje.append(("navrhy", "poznamky_agenta", "Poznámky agenta", lambda: _poznamky(k.stroje["agenti"])))
    for cast, co, nazov, praca in zdroje:
        try:
            udaje = praca()
        except FileNotFoundError:             # ešte nevzniklo
            continue
        except (ChybaPrikazu, OSError, ValueError) as e:
            v["chyby"].append({"cast": cast, "nazov": nazov, "druh": type(e).__name__})
            continue
        if udaje:
            v["casti"].setdefault(cast, []).append(
                {"co": co, "nazov": nazov, "udaje": udaje, "zdroj": _kolko(udaje), "preco": []})


# --- tajomstvá ---------------------------------------------------------------------------------

_TAJNE_POLE = re.compile(r"(?i)hesl|passw|passphrase|psk|token|secret|tajomstv|api_?key|private_?key|credential"
                         r"|(?:^|_)(?:pin|puk)(?:$|_)")
_MOZNO_TAJNE_POLE = re.compile(r"(?i)(?:^|_)(?:kluc|key|kod|code)(?:$|_)")
_TAJNA_VETA = re.compile(r"(?i)\b(?:hesl\w*|passw\w*)\b.{0,40}?\b(?=\w*\d)\w{4,}"
                         r"|\b(?:pin\w{0,3}|puk\w{0,2}|k[oó]d\w*|kombin\w*)\b.{0,40}?\d{4}")
_SUKROMNY_KLUC = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)", re.S)


def _text_bez_tajomstiev(text: str, program: bool = False) -> str:
    """Riadok, ktorý vyzerá ako heslo alebo kľúč, nahradí značka. Radšej o riadok navyše. V programe veta o hesle heslo nie je."""
    def tajny(riadok):
        return kontrola_udajov.detekuj_tajomstvo(riadok, program) or not program and _TAJNA_VETA.search(riadok)
    return "\n".join(ZNACKA if tajny(r) else r for r in _SUKROMNY_KLUC.sub(ZNACKA, text).split("\n"))


def bez_tajomstiev(x, pole: str = ""):
    """Posledná kontrola pred archívom. Hodnoty z trezora vynechal už stroj mozog, tu sa hľadá, čo v trezore nikdy nebolo."""
    if isinstance(x, dict):
        return {k: bez_tajomstiev(h, f"{pole}_{k}") for k, h in x.items()}
    if isinstance(x, list):
        return [bez_tajomstiev(h, pole) for h in x]
    if x is None or isinstance(x, bool) or x == "":
        return x
    if _TAJNE_POLE.search(pole) or _MOZNO_TAJNE_POLE.search(pole) and kontrola_udajov._nahodna(str(x)):
        return ZNACKA
    return _text_bez_tajomstiev(x) if isinstance(x, str) else x


# --- čitateľný text ----------------------------------------------------------------------------

# Polia, ktoré by človek bez vysvetlenia čítal zle. Ostatné sa vypíšu pod svojím menom.
SLOVA = {"nazov": "názov", "cas": "čas", "uloha": "úloha", "prava": "práva", "ucet": "účet v Home Assistante", "udaje": "údaje",
         "telefony": "telefóny", "pritomnost": "je doma podľa", "potvrdzuje_citlive": "potvrdzuje zámky a alarm",
         "updated_at": "zmenené", "vytvorene": "vytvorené", "zmenene": "zmenené", "odoslane": "odoslané", "prijate": "prijaté",
         "schvalene": "schválené", "schvalil": "schválil", "vlakno": "rozhovor", "akcia": "druh", "telo": "obsah",
         "zapnute": "zapnuté", "stiahnuta": "stiahnutá", "bezi": "beží", "naliehave": "naliehavé", "dovod": "dôvod",
         "z_verzie": "z verzie", "zavaznost": "závažnosť", "casove_pasmo": "časové pásmo", "citlive": "citlivé zariadenia",
         "zamky": "zámky", "brany": "brány", "polozka": "čo", "zaznam": "záznam", "oblast_ha": "oblasť v Home Assistante",
         "hlasenia": "hlásenia", "satelit": "hlasová jednotka"}
ULOHY = {"vlastnik": "správca", "dospely": "dospelý", "dieta": "dieťa", "host": "hosť", "technik": "technik"}
STAVY_CLENSTVA = {"plati": "", "zrusene": "členstvo zrušené", "pozastavene": "členstvo pozastavené"}
LISTINY = {"zalozenie": "založenie domácnosti", "prijatie": "prijatá správa domácnosti", "zakladatel": "ponuka zakladateľstva",
           "novy_kod": "nový obnovovací kód", "pozvanka": "pozvánka", "kluc": "pridané zariadenie", "obnova": "obnovený prístup",
           "kluc_koniec": "odhlásené zariadenie", "umiestnenie": "umiestnenie domácnosti", "skupina": "domáca skupina",
           "polozka": "čo sa zdieľa s inými domami", "moj_dom": "súhlas, že tohto človeka pozná aj iný dom"}


def _den(cas: float) -> str:
    d = time.localtime(cas)
    return f"{d.tm_mday}. {d.tm_mon}. {d.tm_year}"


def _slovom(x) -> str:
    """Hodnota, ako by ju napísal človek: áno a nie, dátum po slovensky, zoznam za sebou."""
    if isinstance(x, dict):
        return f"({_veta(x)})" if x else ""
    if isinstance(x, list):
        return ", ".join(filter(None, map(_slovom, x)))
    if isinstance(x, bool):
        return "áno" if x else "nie"
    text = "" if x is None else str(x)
    if m := re.fullmatch(r"\d{4}-\d\d-\d\d([T ]\d\d:\d\d\S*)?", text):
        try:
            d = datetime.fromisoformat(text)
        except ValueError:
            return text
        d = d.astimezone() if d.tzinfo else d
        return f"{d.day}. {d.month}. {d.year}" + (f" {d:%H:%M}" if m[1] else "")
    return text


def _veta(x: dict) -> str:
    return ", ".join(f"{SLOVA.get(k, k.replace('_', ' '))}: {t}" for k, h in x.items() if (t := _slovom(h)))


def _spolu(*casti) -> str:
    return ", ".join(filter(None, casti))


def _clovek(r: dict) -> str:
    return _spolu(f"{r['meno']} (id {r['id']})", ULOHY.get(r["rola"], r["rola"]), f"dom ho volá {r['oslovenie']}",
                  r.get("pritomnost") and f"či je doma, zistí podľa {r['pritomnost']}",
                  r["potvrdzuje_citlive"] and "potvrdzuje zámky, brány a alarm")


def _listina(r: dict) -> str:
    """Zmena v členstve. Listina o úlohe človeka druh nemá, ostatné áno."""
    x = r["listina"]
    if "druh" in x:
        return f"{_slovom(x['kedy'])}: {_spolu(LISTINY[x['druh']], x.get('osoba'))}"
    izby = "všetky miestnosti" if x.get("miestnosti") is None else f"miestnosti: {_slovom(x['miestnosti']) or 'žiadne'}"
    return f"{_slovom(x['kedy'])}: " + _spolu(
        x["osoba"], ULOHY[x["uloha"]], izby, x.get("prava") and f"výnimky: {_veta(x['prava'])}",
        x.get("od") and f"od {_slovom(x['od'])}", x.get("do") and f"do {_slovom(x['do'])}", STAVY_CLENSTVA[x["stav"]])


def _sprava(r: dict) -> str:
    kedy = r.get("odoslane") or r.get("prijate") or r["vytvorene"]
    return f"{_slovom(kedy)}, {r['stav']}: {r['telo']['subject']}\n  " + (r["telo"].get("text") or "").replace("\n", "\n  ")


# Čo ľudia čítajú najčastejšie, má vlastnú vetu. Ostatné sa vypíše pole po poli.
VETY = {
    "ludia": _clovek,
    "skupina_listiny": _listina,
    "skupina_suhlasy": _listina,
    "clenovia_ucty": lambda r: _spolu(r["meno"], r["ucet"] and f"účet v Home Assistante {r['ucet']}",
                                      f"zapamätaných telefónov: {len(r['telefony'])}"),
    "aplikacia_zariadenia": lambda r: _spolu(
        r["nazov"], r["osoba"] or "spoločný tablet", f"pridané {_slovom(r['pridane'])}", f"naposledy {_slovom(r['naposledy'])}",
        r["odhlasene"] and f"odhlásené {_slovom(r['odhlasene'])}"),
    "pritomnost_telefon": lambda r: _spolu(
        f"hlási telefón {r['zariadenie']} od {_slovom(r['zapnute'])}", r["prisiel"] and f"naposledy prišiel {_slovom(r['prisiel'])}",
        r["odisiel"] and f"naposledy odišiel {_slovom(r['odisiel'])}"),
    "znalosti": lambda r: f"{r['hodnota']} ({_slovom(r['updated_at'][:10])})",
    "poznatky": lambda r: _spolu(r["potreba"], r["sprav"], r["nerob"] and f"nerobiť: {r['nerob']}"),
    "tajomstva": lambda r: r["meno"] + ("" if r["pouziva_sa"] else " (už sa nepoužíva)"),
    "kanal_odchadzajuce": _sprava,
    "kanal_prijate": _sprava,
    "siet_zapisy": lambda r: f"{_slovom(r['hlavicka']['cas'])}, {r['druh']}: {_veta(r['telo'])}",
    "navrhy": lambda r: f"č. {r['cislo']}, {_slovom(r['cas'])}, {STAV_SLOVOM.get(r['stav'], r['stav'])}: {r['sprava']}",
    "todo": lambda r: _spolu(r["summary"], r.get("due") and f"do {_slovom(r['due'])}", r.get("description"),
                             r.get("status") == "completed" and "hotové"),
}


def _riadok(co: str, r) -> str:
    try:
        return VETY[co.split(".")[0]](r)
    except (KeyError, TypeError, AttributeError):
        return (_veta(r) if isinstance(r, dict) else _slovom(r)).replace("\n", "\n  ")


def _text(cast: str, sekcie: list, mena: dict, teraz: float) -> str:
    """Tá istá časť na čítanie: nadpis, veci pod sebou a mená ľudí namiesto ich čísel."""
    kusy = [f"{CASTI[cast][0].upper()}\n{CASTI[cast][1]} Vybrané {_den(teraz)}."]
    for s in sekcie:
        u, nazvy = s["udaje"], odovzdanie.MENA_MODULOV if s["co"] == "zapnute" else SLOVA
        riadky = ([f"- {nazvy.get(k, k)}: {_slovom(h)}" for k, h in u.items()] if isinstance(u, dict) else
                  [f"- {_riadok(s['co'], r)}" for r in u] if isinstance(u, list) else [str(u).strip()])
        kusy.append("\n".join([_pocet(s), *riadky]))
    text = "\n\n".join(kusy) + "\n"
    for cislo, meno in mena.items():
        text = text.replace(cislo, meno)
    return text


# --- prehľad -----------------------------------------------------------------------------------

def _cisty(text: str) -> str:
    """Názvy pochádzajú aj z Home Assistanta a z mien súborov. Terminál správcu by riadiace znaky v nich vykonal."""
    return "".join(z if z.isprintable() else " " for z in text)


def _nesedi(s: dict) -> bool:
    """Vo výpise je iný počet záznamov než tam, odkiaľ sú, a program nevie prečo."""
    return s["vypis"] != s["zdroj"] and not s["preco"]


def _pocet(s: dict) -> str:
    preco = ["Prečo nie sú všetky, program nevie. Povedzte to podpore."] if _nesedi(s) else [PRECO[p] for p in s["preco"]]
    return " ".join([f"{_cisty(s['nazov'])}: {s['vypis']} z {s['zdroj']}{'.' if preco else ''}", *preco])


def _casti(v: dict, subory: dict) -> list:
    b = [("h2", "Čo je v ktorom súbore"),
         ("p", "Súbory `.txt` sú na čítanie, `.json` na prenesenie do iného programu. Pri každej veci je, koľko záznamov má "
               "výpis a koľko ich je v dome.")]
    for cast, (nazov, popis) in CASTI.items():
        if sekcie := v["casti"].get(cast):
            b += [("h3", nazov), ("p", f"{popis} `{cast}.txt`, `{cast}.json`"), ("ul", tuple(map(_pocet, sekcie)))]
    for priecinok, nazov in PRIECINKY.items():
        if priecinok in v["suborov"]:
            je, bez = ([x for x in veci if cesta(x).startswith(priecinok + "/")]
                       for veci, cesta in ((subory, str), (v["vynechane"], lambda x: x["cesta"])))
            b += [("h3", nazov), ("p", f"Priečinok `{priecinok}`: {len(je)} z {v['suborov'][priecinok]}.")]
            if bez:
                b += [("p", "Vo výpise nie sú, nájdete ich na stroji mozog:"),
                      ("ul", tuple(f"`{x['cesta']}`: {PRECO_SUBOR[x['preco']]}" for x in bez))]
    zle = {c["cast"] for c in v["chyby"]}                     # prázdny názov časti je celá databáza
    prazdne = [nazov for cast, (nazov, _) in CASTI.items() if cast not in v["casti"] and cast not in zle]
    if prazdne and "" not in zle and not v["meno"]:
        b.append(("p", f"Dom zatiaľ nemá nič v častiach: {odovzdanie.vymenuj(prazdne)}."))
    return b


def _inde(v: dict) -> list:
    """Čo vo výpise nie je a kde to majiteľ nájde."""
    m = v["mimo"]
    veci = [
        "História zariadení: v Home Assistante, časť História. Zvyčajne drží desať dní, merania v časti Energia dlhšie.",
        "Snímky a záznamy z kamier: v Home Assistante, časť Médiá. Ak používate Frigate, má ich aj on.",
        "Kto a kedy potvrdil zámok, bránu alebo alarm: v Home Assistante, časť Aktivita (predtým Denník). Posledných 200 "
        "žiadostí si pamätá aj integrácia Redimo Domov."]
    if v["meno"]:
        veci += [
            "Kde práve ste: pozná to Home Assistant z vášho telefónu, časť Ľudia. Polohu vypnete v jeho aplikácii v telefóne.",
            "Čo dom oznámil, udalosti a správy s podporou: nie je pri nich zapísané, komu patria. Sú len v spoločnom výpise."]
    else:
        veci += [
            "Hodnoty hesiel a kľúčov: sú zašifrované v trezore na stroji `redimo-domov-mozog`, mená tam ukáže "
            "`domov-trezor zoznam`. Bežiacim službám ich trezor vydáva do `/run/kardea/trezor`, čítať ich tam smie len správca "
            "toho stroja. Kľúč k účtu AI si radšej vytvorte nový u poskytovateľa.",
            "Automatizácie, obrazovky a zariadenia, ktoré ste si v Home Assistante pridali sami: v jeho zálohe, Nastavenia, "
            "Systém, Zálohy.",
            "Zálohy celých strojov: v Proxmoxe. Sú v nich aj heslá.",
            "Osobné veci členov: každý ich dostane vo svojom výpise, `bin/domov udaje vyber --osoba <id>`."]
        if m.get("starsich_nastaveni"):
            veci.append(f"Staršie kópie nastavenia domácnosti ({m['starsich_nastaveni']}): na stroji mozog v "
                        "`/etc/kardea/domacnost-zalohy`. História vlastných modulov je v Gite v `/opt/kardea/doplnky`.")
        if m.get("inych_domov"):
            veci.append(f"Ostatné domy skupiny: je ich {m['inych_domov']}. Ich údaje nie sú vaše, má ich každý dom sám.")
        if m.get("inych_uzlov"):
            veci.append(f"Iné uzly siete domácností: váš dom ich pozná {m['inych_uzlov']}. Ich príspevky sú verejné v sieti.")
    veci.append("Rozhovory s asistentkou a s agentom: idú cez účet AI domácnosti. Čo si o nich pamätá poskytovateľ, nájdete v "
                "nastaveniach toho účtu.")
    return [("h2", "Čo vo výpise nie je a kde to nájdete"), ("ul", tuple(veci))]


def prehlad(v: dict, subory: dict, teraz: float) -> list:
    """Bloky pre odovzdanie.html(). Čo sa nepodarilo prečítať, je hneď na začiatku."""
    meno, sekcie = v["meno"], [s for c in v["casti"].values() for s in c]
    b = [("h1", f"Čo dom vie o človeku {_cisty(meno)}" if meno else "Údaje vašej domácnosti"),
         ("p", f"Vybrané {_den(teraz)} z počítača domácnosti, Redimo Domov {_verzia()}. Záznamov vo výpise: "
               f"{sum(s['vypis'] for s in sekcie)} z {sum(s['zdroj'] for s in sekcie)}."),
         ("p", "Tieto súbory už zašifrované nie sú a je v nich vaše súkromie. Odložte ich na USB disk, ktorý zamknete, alebo na "
               "počítač so zašifrovaným diskom. Keď ich nebudete potrebovať, zmažte ich aj z koša.")]
    if v["chyby"]:
        b += [("h2", "Čo sa nepodarilo prečítať"),
              ("p", "Toto vo výpise chýba alebo nie je celé. Spustite `bin/domov over`, opravte, čo nájde, a výpis zopakujte. "
                    "Druh chyby v zátvorke pomôže podpore."),
              ("ul", tuple(f"{_cisty(c['nazov'])} ({c['druh']})" for c in v["chyby"]))]
    znaciek = sum(t.count(ZNACKA) for c, t in subory.items() if "/" in c or c.endswith(".json"))     # .txt hovorí to isté
    if znaciek:
        b.append(("p", f"Kde bolo v texte heslo alebo kľúč, je namiesto neho „{ZNACKA}“. Vo výpise je to {znaciek}-krát."))
    if meno:
        b.append(("p", "Čo hovorí aj o niekom inom, vo výpise nie je, len sa spočítalo."))
    b += [*_casti(v, subory), *_inde(v)]
    return b + [("h2", "Čo už z domu odišlo"),
                ("p", "Správy podpore, ktoré ste schválili, má aj Redimo. Príspevky do siete domácností majú aj ostatné uzly a "
                      "údaje pre domácu skupinu jej domy. Zmazaním výpisu ani tohto počítača odtiaľ nezmiznú. O ich zmazanie "
                      "preto požiadajte skôr, než dom vypnete.")]


# --- archív ------------------------------------------------------------------------------------

def _verzia() -> str:
    try:
        return (REPO / "VERZIA").read_text(encoding="utf-8").strip()
    except OSError:
        return "neznáma verzia"


def _bezpecna(cesta: str) -> bool:
    """Mená súborov prišli aj z návrhov agenta. Žiadne nesmie viesť mimo priečinka, do ktorého človek archív rozbalí."""
    return all(re.fullmatch(r'[^\\:*?"<>|\x00-\x1f]{1,200}', c) and c.strip(". ") for c in cesta.split("/"))


def zloz(v: dict, teraz: float) -> tuple[dict, int]:
    """Súbory archívu a počet záznamov. Počíta sa z hotového JSON, nie z toho, čo do neho malo ísť."""
    ucty = [r for s in v["casti"].get("clenovia", ()) if s["co"] == "clenovia_ucty" for r in s["udaje"]]
    mena = {r["osoba"]: r["meno"] for r in ucty if r.get("osoba") and r.get("meno")}
    subory = {}
    for cast in CASTI:
        if not (sekcie := v["casti"].get(cast)):
            continue
        for s in sekcie:
            s["udaje"] = bez_tajomstiev(s["udaje"])
        subory[f"{cast}.json"] = json.dumps({s["co"]: s["udaje"] for s in sekcie}, ensure_ascii=False, indent=2) + "\n"
        hotove = json.loads(subory[f"{cast}.json"])
        for s in sekcie:
            s["vypis"] = _kolko(hotove.get(s["co"]))
            if _nesedi(s) or "strop" in s["preco"]:
                druh = "počet záznamov nesedí" if _nesedi(s) else "záznamov je priveľa"
                v["chyby"].append({"cast": cast, "nazov": s["nazov"], "druh": druh})
        subory[f"{cast}.txt"] = _text(cast, sekcie, mena, teraz)
    for cesta, text in v["subory"].items():
        if _bezpecna(cesta):
            subory[cesta] = _text_bez_tajomstiev(text, cesta.endswith(kontrola_udajov.KOD))
        else:
            v["vynechane"].append({"cesta": cesta, "preco": "meno"})
    return ({"PRECITAJTE.html": odovzdanie.html(prehlad(v, subory, teraz)), **subory},
            sum(s["vypis"] for c in v["casti"].values() for s in c))


def _zip(subory: dict) -> bytes:
    pamat = io.BytesIO()
    with zipfile.ZipFile(pamat, "w", zipfile.ZIP_DEFLATED) as z:
        for cesta, text in subory.items():
            z.writestr(cesta, text)
    return pamat.getvalue()


def _zamkni(s, archiv: bytes, heslo: str, meno: str) -> bytes:
    """Stránka, ktorá sa otvorí v prehliadači a archív vydá, až keď dostane heslo."""
    out = s.spusti(["python3", "-I", PROGRAM, "zasifruj"], vstup=heslo.encode() + b"\n" + archiv, cas=300)
    h = json.loads(out.text)
    data = h.pop("data")
    h |= {"bajtov": len(archiv) + 16, "meno": f"{meno}.zip"}          # overovací kód na konci má 16 bajtov
    return (REPO / "rd" / "vypis.html").read_text(encoding="utf-8").replace("@@HLAVICKA@@", json.dumps(h)).replace(
        "@@DATA@@", "\n".join(data[i:i + RIADOK_DAT] for i in range(0, len(data), RIADOK_DAT))).encode()


def _uloz(obsah: bytes, meno: str, pripona: str) -> str:
    """Číta ho len správca. Skorší výpis z toho istého dňa sa neprepíše a prerušený sa nikdy netvári ako hotový."""
    os.makedirs(KDE, 0o700, exist_ok=True)
    os.chmod(KDE, 0o700)
    fd, docasny = tempfile.mkstemp(prefix=ROZROBENY, dir=KDE)         # práva 0600 od začiatku
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(obsah)
        for i in itertools.count(1):
            ciel = os.path.join(KDE, f"{meno}{f'-{i}' if i > 1 else ''}{pripona}")
            try:
                os.link(docasny, ciel)
                return ciel
            except FileExistsError:
                continue
    finally:
        os.unlink(docasny)


def _zaznamenaj(teraz: float, osoba: str | None, zaznamov: int) -> None:
    """Kedy údaje z domu vyšli, celé alebo o jednom človeku a koľko ich bolo. O kom to bolo, tu byť nesmie."""
    riadok = {"kedy": _iso(teraz), "rozsah": "jedna osoba" if osoba else "celá domácnosť", "zaznamov": zaznamov}
    with os.fdopen(os.open(ZAZNAM, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a", encoding="utf-8") as f:
        f.write(json.dumps(riadok, ensure_ascii=False) + "\n")


def uprac(teraz: float) -> None:
    """Zmaže výpisy po siedmich dňoch a zvyšky prerušených. Volá to aj nočná kontrola, preto ju chyba nesmie zhodiť."""
    try:
        for c in Path(KDE).iterdir():
            vek = teraz - c.stat().st_mtime
            if c.name.startswith("udaje-") and vek >= DRZI or c.name.startswith(ROZROBENY) and vek >= HODINA:
                c.unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        print(f"Starý výpis údajov sa nepodarilo zmazať ({e.strerror}). Zmažte ho sami, je v {KDE}.", file=sys.stderr)


def vyrob(k, osoba: str | None, heslo: str | None, teraz: float) -> tuple[int, dict]:
    """(kód, {"vety", "subor", "zaznamov", "neprecitane"}). Bez hesla ostane archív nezašifrovaný, to si človek vybral sám."""
    s = k.stroje.get("mozog")
    kod, v = _zozbieraj(s, osoba) if s else (1, {"chyba": "mozog"})
    if "chyba" in v:
        ludia = ", ".join(f"{i} ({_cisty(meno)})" for i, meno in v.get("ludia", {}).items())
        return kod or 1, {"vety": [CHYBY.get(v["chyba"]) or f"Takého človeka dom nepozná. Pozná: {ludia}."]}
    if osoba is None:
        _z_pocitaca(k, v)
    subory, zaznamov = zloz(v, teraz)
    meno = f"udaje-{'osoba-' if osoba else ''}{time.strftime('%Y-%m-%d-%H%M%S', time.localtime(teraz))}"
    archiv = _zip(subory)
    cesta = _uloz(_zamkni(s, archiv, heslo, meno), meno, ".html") if heslo else _uloz(archiv, meno, ".zip")
    neprecitane = [_cisty(c["nazov"]) for c in v["chyby"]]
    vety = [f"Výpis je hotový, záznamov je v ňom {zaznamov}: {cesta}"]
    try:
        _zaznamenaj(teraz, osoba, zaznamov)
    except OSError as e:                      # výpis už je na disku, človek sa musí dozvedieť kde
        vety.append(f"Záznam o tom, že výpis vznikol, sa nepodarilo zapísať ({e.strerror}).")
    if neprecitane:
        vety.append(f"Nie je úplný. Nepodarilo sa prečítať: {odovzdanie.vymenuj(neprecitane)}. Viac je v PRECITAJTE.html.")
    vety += ["Do svojho počítača ho skopírujete, keď v ňom spustíte príkaz (ADRESA je tá, na ktorej otvárate Proxmox):",
             f"  scp root@ADRESA:{cesta} .",
             "Tam ho otvorte v prehliadači a zadajte heslo. Internet na to netreba." if heslo else
             "Tam ho rozbaľte a otvorte PRECITAJTE.html. Súbor nie je zašifrovaný.",
             _zmazanie(k, teraz)]
    return int(bool(neprecitane)), {"vety": vety, "subor": cesta, "zaznamov": zaznamov, "neprecitane": neprecitane}
