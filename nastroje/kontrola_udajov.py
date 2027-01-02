#!/usr/bin/env python3
"""Kontrola osobných údajov a tajomstiev v súboroch repozitára.

Použitie:
  python3 -I nastroje/kontrola_udajov.py [--repo CESTA]
      [--strom | --commity A..B | --subory CESTA...]
      [--zakazane SUBOR] [--vynimky SUBOR] [--json]

Návratový kód: 0 = čisté, 1 = nálezy, 2 = chybné použitie alebo chyba čítania.
Nález obsahuje len súbor, číslo riadka, druh a odporúčanie. Nájdenú hodnotu nikdy
nevypíše. Čo sa nedá prečítať, je chyba, nie čistý výsledok.
"""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass


class Chyba(Exception):
    """Chyba použitia alebo čítania; vedie k návratovému kódu 2."""


@dataclass(frozen=True)
class Nalez:
    subor: str
    riadok: int
    druh: str
    rada: str


RADA = {
    "adresa": "Nahraď sieťovú adresu dokumentačnou z 192.0.2.0/24 alebo ju čítaj z profilu domácnosti.",
    "mac": "Odstráň MAC adresu.",
    "email": "Použi dokumentačný e-mail (example.com) alebo povolenú adresu.",
    "telefon": "Odstráň telefónne číslo.",
    "tajomstvo": "Odstráň tajomstvo; patrí len do trezora domácnosti.",
    "poloha": "Odstráň presnú polohu.",
    "osobne_cislo": "Odstráň rodné číslo alebo IBAN.",
    "zariadenie": "Odstráň identifikátor zariadenia.",
    "subor": "Odstráň súbor, ktorý do repozitára nepatrí.",
    "binarny": "Binárny súbor nikto neschválil. Pozri ho, vyčisti metadáta a schváľ jeho odtlačok vo výnimkách.",
    "interny_odkaz": "Odstráň interný odkaz.",
    "zakazane": "Odstráň údaj skutočnej domácnosti.",
    "kodovanie": "Preveď súbor na UTF-8.",
}

# Názov poľa môže byť v JSON v úvodzovkách, preto po ňom smie nasledovať úvodzovka.
PRIRADENIE = r"[\"']?\s*[:=]\s*"


def _norm(text):
    """Malé písmená bez diakritiky, pre porovnávanie so zoznamom zakázaných."""
    nfd = unicodedata.normalize("NFD", text)
    return "".join(c for c in nfd if not unicodedata.combining(c)).lower()


# --- sieťové adresy -------------------------------------------------------

IP_RE = re.compile(r"(?<!\d)(?<!\d\.)(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(/\d{1,2})?(?!\d|\.\d)")
CAST_IP_RE = re.compile(r"(?<!\d)(?<!\d\.)" + r"192\." + r"168\.\d{1,3}(?!\d|\.\d)")
IP6_RE = re.compile(r"(?i)(?<![0-9a-f:])(?:fe80|fd[0-9a-f]{2})(?::[0-9a-f]{0,4}){2,7}(?!/(?:7|8|10)\b)")
# Zápisy celých súkromných rozsahov nie sú adresa nikoho.
CELE_ROZSAHY = {"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16"}
DOKUMENTACNE = ((192, 0, 2), (198, 51, 100), (203, 0, 113))  # RFC 5737


def _sukromna(o):
    return (o[0] == 10 or (o[0] == 172 and 16 <= o[1] <= 31) or (o[0] == 192 and o[1] == 168)
            or (o[0] == 100 and 64 <= o[1] <= 127) or (o[0] == 169 and o[1] == 254))


def detekuj_adresa(riadok):
    for m in IP_RE.finditer(riadok):
        o = tuple(int(m.group(i)) for i in range(1, 5))
        if max(o) > 255 or o[0] == 127 or o[:3] in DOKUMENTACNE or m.group(0) in CELE_ROZSAHY:
            continue
        if o in ((0, 0, 0, 0), (255, 255, 255, 255)):
            continue
        if not _sukromna(o) and re.search(r"(?i)(?:[=><~]=|\b(?:verzia|version|ver)\W{0,3})\s*$", riadok[: m.start()]):
            continue  # štvorčíselná verzia programu
        return RADA["adresa"]
    if CAST_IP_RE.search(riadok) or IP6_RE.search(riadok):
        return RADA["adresa"]
    return None


MAC_RE = re.compile(r"(?<![0-9A-Fa-f:-])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:-])")


def detekuj_mac(riadok):
    for m in MAC_RE.finditer(riadok):
        if not m.group(0).upper().replace("-", ":").startswith("00:00:5E:00:53:"):  # RFC 7042
            return RADA["mac"]
    return None


# --- kontakty -------------------------------------------------------------

EMAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]++@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,}")
DOVOLENE_EMAIL = {"noreply@redimo.sk", "noreply@anthropic.com"}
DOVOLENE_DOMENY = {"example.com", "example.org", "example.net"}


def detekuj_email(riadok):
    for m in EMAIL_RE.finditer(riadok):
        adresa = m.group(0).lower()
        if adresa not in DOVOLENE_EMAIL and adresa.split("@", 1)[1] not in DOVOLENE_DOMENY:
            return RADA["email"]
    return None


# Číslice vnútri odtlačku (hex) nie sú telefón.
TEL_RE = re.compile(r"(?<![0-9a-fA-F])(?<!\d\.)(?:(?:\+|00)42[01](?:[\s./-]?\d){9}|09\d{2}[\s./-]?\d{3}[\s./-]?\d{3})(?![0-9a-fA-F])")


def detekuj_telefon(riadok):
    return RADA["telefon"] if TEL_RE.search(riadok) else None


# --- tajomstvá ------------------------------------------------------------

TAJOMSTVO_RE = [
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"\bsk-(?!SK\b)[0-9A-Za-z_\-]{16,}"),  # sk-SK je kód jazyka
    re.compile(r"\bxai-[0-9A-Za-z_\-]{16,}"),
    re.compile(r"\bgh[pousr]_[0-9A-Za-z]{20,}"),
    re.compile(r"\bgithub_pat_[0-9A-Za-z_]{22,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[a-z]-[0-9A-Za-z-]{10,}"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY"),
    re.compile(r"\beyJ[0-9A-Za-z_\-]{8,}\.[0-9A-Za-z_\-]{8,}\.[0-9A-Za-z_\-]{5,}"),
    re.compile(r"(?<![a-zA-Z0-9+.-])[0-9+.-]*+[a-zA-Z][a-zA-Z0-9+.-]*+://[^\s/:@{}<>%$]++:[^\s/@{}<>%$]++@"),
    re.compile(r"(?i)\b(?:authorization|bearer)" + PRIRADENIE + r"[\"']?(?:bearer\s+)?[A-Za-z0-9._~+/-]{20,}"),
]
# Vzory čítajú aj cudzie texty zo siete, preto každý prejde text raz: slovo aj hodnotu berie celé a bez vracania (`++`).
# Inak by jedno dlhé slovo zastavilo uzol na desiatky sekúnd.
_SLOVO = r"(?<![A-Za-z0-9_-])(?=[A-Za-z0-9_-]*?(?:%s))[A-Za-z0-9_-]++"
_HESLO = _SLOVO % "password|passwd|heslo|local_?key|psk"
_KLUC = _SLOVO % "api_?key|secret|token|private_?key"
HESLO_RE = re.compile(r"(?i)" + _HESLO + PRIRADENIE + r"[\"']([^\"'\s]{8,}+)[\"']")
# V nastaveniach a textoch je hodnota aj bez úvodzoviek; v programe je na tom mieste výraz.
# Druhá skupina: za hodnotou pokračuje ďalší text, teda to nie je priradenie.
HOLE_HESLO_RE = re.compile(r"(?i)" + _HESLO + r"\s*+[:=]\s*+([^\s\"'#;,{}<>()\[\]]{8,}+)\s*+(?:$|[#;,}]|(.))")
KOD = (".py", ".js", ".mjs", ".ts", ".tsx", ".jsx")
KLUC_RE = re.compile(r"(?i)" + _KLUC + PRIRADENIE + r"[\"']([^\"'\s]{16,}+)[\"']")
BEZ_UVODZOVIEK_RE = re.compile(r"(?i)" + _SLOVO % "password|passwd|heslo|local_?key|psk|api_?key|secret|token|private_?key"
                               + r"\s*+[:=]\s*+([A-Za-z0-9+/_=~!@#%^&*-]{16,}+)\s*+(?:$|[;,}]|(.))")
# Odkaz na premennú, cestu, šablónu alebo názov kľúča v trezore nie je tajomstvo.
ODKAZ_RE = re.compile(r"^(?:\$\{?\w+|\.{0,2}/[\w.-]+/|~/|\{|<|%[(sd]|@vault:|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$)")
VYRAZ_RE = re.compile(r"^(?:os|self|[a-z_]\w*)[.(\[]")
VYPLN_RE = re.compile(r"(?i)^(?:test|dummy|fake|example|sample|placeholder|priklad|vzor|xxx|\*\*\*|zmen)|^(.)\1+$"
                      r"|^(?:current-|new-)?password$")


def _nahodna(hodnota):
    """Vyzerá hodnota ako vygenerované tajomstvo, nie ako názov alebo veta?"""
    if ODKAZ_RE.match(hodnota) or VYPLN_RE.match(hodnota):
        return False
    if re.fullmatch(r"[0-9a-fA-F]{32,}", hodnota):
        return True
    cislo, male, velke = (re.search(v, hodnota) for v in (r"\d", r"[a-z]", r"[A-Z]"))
    ine = re.search(r"[^A-Za-z0-9_./-]", hodnota)
    neporiadok = -sum(p * math.log2(p) for p in (hodnota.count(c) / len(hodnota) for c in set(hodnota)))
    return bool(cislo and ((male and velke) or ((male or velke) and (ine or (len(hodnota) >= 16 and neporiadok > 3.6)))))


def _je_heslo(hodnota):
    """Heslo môže byť aj obyčajné slovo, preto rozhoduje len to, či ide o odkaz alebo výplň."""
    return not (ODKAZ_RE.match(hodnota) or VYPLN_RE.match(hodnota))


def _hodnoty(vzor, riadok):
    od = 0
    while m := vzor.search(riadok, od):
        od = m.end()
        if m[2] is None:
            yield m[1]
            continue
        if "#" in m[1][16:]:                            # poznámka hneď za hodnotou
            yield m[1][:m[1].rindex("#")]
        if m[2] in ":=":                                # hodnota je sama názvom ďalšieho priradenia
            od = m.start(1) + len(re.sub(r"[A-Za-z0-9_-]++$", "", m[1]))


def detekuj_tajomstvo(riadok, kod=False):
    if any(rx.search(riadok) for rx in TAJOMSTVO_RE):
        return RADA["tajomstvo"]
    if any(_je_heslo(m.group(1)) for m in HESLO_RE.finditer(riadok)):
        return RADA["tajomstvo"]
    if not kod and any(_je_heslo(h) for h in _hodnoty(HOLE_HESLO_RE, riadok)):
        return RADA["tajomstvo"]
    if any(_nahodna(m.group(1)) for m in KLUC_RE.finditer(riadok)):
        return RADA["tajomstvo"]
    if any(_nahodna(h) and not VYRAZ_RE.match(h) for h in _hodnoty(BEZ_UVODZOVIEK_RE, riadok)):
        return RADA["tajomstvo"]
    return None


# --- poloha a osobné čísla ------------------------------------------------

POLOHA_RE = re.compile(r"(?i)(?:latitude|longitude|\blat|\blon|\blng|\bgps)\w{0,30}" + r"[\"']?\s*[:=]?\s*[\"']?(-?\d{1,3}\.\d{3,})")
SURADNICE_RE = re.compile(r"(?<![\d.])(?:4[7-9]|5[01])\.\d{4,}\s*[,;]\s*(?:1[2-9]|2[0-3])\.\d{4,}(?!\d)")


def detekuj_poloha(riadok):
    return RADA["poloha"] if POLOHA_RE.search(riadok) or SURADNICE_RE.search(riadok) else None


RC_RE = re.compile(r"(?<!\d)(\d{6})/(\d{3,4})(?!\d)")
IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,3})?\b")


def _platne_rodne(rc):
    rr, mm, dd = int(rc[0:2]), int(rc[2:4]) % 50, int(rc[4:6])
    mesiac = mm - 20 if mm > 20 else mm
    if not 1 <= mesiac <= 12:
        return False
    dni = [31, 29 if rr % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return 1 <= dd <= dni[mesiac - 1]


def _platny_iban(iban):
    s = re.sub(r"\s", "", iban)
    if not 15 <= len(s) <= 34:
        return False
    return int("".join(str(int(znak, 36)) for znak in s[4:] + s[:4])) % 97 == 1


def detekuj_osobne_cislo(riadok):
    if any(_platne_rodne(m.group(1)) for m in RC_RE.finditer(riadok)):
        return RADA["osobne_cislo"]
    if any(_platny_iban(m.group(0)) for m in IBAN_RE.finditer(riadok)):
        return RADA["osobne_cislo"]
    return None


ZARIADENIE_RE = re.compile(
    r"(?i)(?:device_id|entry_id|config_entry|unique_id|user_id)" + PRIRADENIE + r"\[?\s*[\"']?[0-9a-f]{32}\b")


def detekuj_zariadenie(riadok):
    return RADA["zariadenie"] if ZARIADENIE_RE.search(riadok) else None


# --- interné odkazy -------------------------------------------------------
# Slová sa skladajú za behu, aby kontrola nenašla samu seba.

INTERNY_ODKAZ_RE = [
    re.compile(r"(?i)\b" + "open" + "claw"),
    re.compile(r"(?i)\bx-?" + "hub" + r"\b"),
    re.compile(r"(?i)\bqms\s+\d+"),
    re.compile(r"(?i)\bmemory" + "_entries" + r"\b"),
    re.compile(r"\bme\s+\d{6}\b"),
    re.compile(r"\bC" + r"EO\b"),
    re.compile(r"\bR" + r"7\b"),
]


def detekuj_interny_odkaz(riadok):
    return RADA["interny_odkaz"] if any(rx.search(riadok) for rx in INTERNY_ODKAZ_RE) else None


# --- zakázané výrazy ------------------------------------------------------


def nacitaj_zakazane(cesta):
    """Načíta zoznam zakázaných výrazov; neznámy tvar riadka je chyba."""
    try:
        with open(cesta, encoding="utf-8") as f:
            riadky = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        raise Chyba(f"zoznam zakázaných sa nedá čítať ({cesta})") from None
    pravidla, entity = [], set()
    for cislo, riadok in enumerate(riadky, start=1):
        if not riadok.strip() or riadok.lstrip().startswith("#"):
            continue
        typ, oddelovac, hodnota = riadok.partition(":")
        if not oddelovac or typ not in ("slovo", "presne", "re", "entita") or not hodnota.strip():
            raise Chyba(f"zoznam zakázaných, riadok {cislo}: očakáva sa slovo:, presne:, re: alebo entita: s hodnotou")
        if typ == "entita":
            entity.add(hodnota.strip())
        elif typ == "re":
            try:
                pravidla.append((typ, re.compile(hodnota)))
            except re.error:
                raise Chyba(f"zoznam zakázaných, riadok {cislo}: neplatný regulárny výraz") from None
        else:
            pravidla.append((typ, _norm(hodnota) if typ == "slovo" else hodnota))
    if entity:
        pravidla.append(("entita", frozenset(entity)))
    if not pravidla:
        raise Chyba(f"zoznam zakázaných je prázdny ({cesta})")
    return pravidla


ENTITA_RE = re.compile(r"\b[a-z_]+\.[a-z0-9_]+\b")


def detekuj_zakazane(riadok, pravidla):
    normovany = _norm(riadok) if pravidla else ""
    for typ, hodnota in pravidla:
        if typ == "slovo":
            poz = normovany.find(hodnota)
            while poz != -1:
                if poz == 0 or not normovany[poz - 1].isalnum():
                    return RADA["zakazane"]
                poz = normovany.find(hodnota, poz + 1)
        elif typ == "presne":
            if hodnota in riadok:
                return RADA["zakazane"]
        elif typ == "entita":
            if any(m.group(0) in hodnota for m in ENTITA_RE.finditer(riadok)):
                return RADA["zakazane"]
        elif hodnota.search(riadok):
            return RADA["zakazane"]
    return None


# --- riadok, súbor, výnimky -----------------------------------------------

DETEKTORY = [
    ("adresa", detekuj_adresa),
    ("mac", detekuj_mac),
    ("email", detekuj_email),
    ("telefon", detekuj_telefon),
    ("poloha", detekuj_poloha),
    ("osobne_cislo", detekuj_osobne_cislo),
    ("zariadenie", detekuj_zariadenie),
    ("interny_odkaz", detekuj_interny_odkaz),
]


def detektory_na_riadok(riadok, pravidla_zakazane, kod=False):
    vysledok = [(druh, rada) for druh, detektor in DETEKTORY if (rada := detektor(riadok))]
    if rada := detekuj_tajomstvo(riadok, kod):
        vysledok.append(("tajomstvo", rada))
    rada = detekuj_zakazane(riadok, pravidla_zakazane)
    return vysledok + ([("zakazane", rada)] if rada else [])


def kontroluj_cestu(cesta, pravidla=()):
    """Kontroluje názov súboru; vráti zoznam (druh, rada). Aj názov môže niesť údaj."""
    casti = [c for c in cesta.replace("\\", "/").split("/") if c]
    nazov = (casti[-1] if casti else cesta).lower()
    zly = (
        nazov in (".env", "secrets.yaml")
        or nazov.endswith((".pem", ".key", ".p12", ".pfx", ".db", ".mp4", ".mkv", ".heic"))
        or nazov.startswith(("id_rsa", "id_ed25519", "id_ecdsa"))
        or ".sqlite" in nazov
        or ".storage" in casti
        or (nazov.endswith((".jpg", ".jpeg", ".wav", ".mp3")) and not {"static", "zvuky"} & set(casti))
    )
    return ([("subor", RADA["subor"])] if zly else []) + detektory_na_riadok(cesta, pravidla)


def oznacenie(cesta, nalezy_nazvu):
    """Názov na výpis; keď sám nesie údaj, nahradí ho odtlačok."""
    if any(druh != "subor" for druh, _ in nalezy_nazvu):
        return "súbor s údajom v názve (odtlačok %s)" % hashlib.sha256(cesta.encode("utf-8", "surrogateescape")).hexdigest()[:12]
    return cesta


def nacitaj_vynimky(cesta):
    """Načíta výnimky; výnimka pre tajomstvo alebo zakázaný údaj je chyba.

    `verejny_zoznam` je jeden z dvoch prípadov, keď sa zakázané slovo smie objaviť: všeobecne známy zoznam, ktorý ho obsahuje
    pre každého (kalendár menín). Platí len pre presný odtlačok celého súboru, zmena jediného znaku ju zruší.

    `verejny_text` je druhý: jeden presný verejný text v jednom presnom súbore, napríklad meno autora v pôvode programu. Text
    je v poli `casti` rozdelený tak, aby ho nenašla ani kontrola samotného zoznamu výnimiek. Iný text na tom istom riadku,
    iný tvar toho istého textu alebo iný súbor výnimka nepustí."""
    try:
        with open(cesta, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        raise Chyba(f"zoznam výnimiek sa nedá čítať ({cesta})") from None
    if not isinstance(data, list):
        raise Chyba("zoznam výnimiek musí byť JSON zoznam")
    vysledok = set()
    for zaznam in data:
        if isinstance(zaznam, dict) and zaznam.get("druh") == "verejny_text":
            casti = zaznam.get("casti")
            if (not all(isinstance(zaznam.get(k), str) and zaznam[k] for k in ("subor", "dovod")) or not isinstance(casti, list)
                    or not casti or not all(isinstance(c, str) and c for c in casti) or len("".join(casti).strip()) < 8):
                raise Chyba("výnimka verejny_text musí mať neprázdne polia subor, dovod a casti (zoznam kúskov textu, spolu "
                            "aspoň 8 znakov)")
            vysledok.add((zaznam["subor"], "verejny_text", "".join(casti)))
            continue
        cely = isinstance(zaznam, dict) and zaznam.get("druh") in ("binarny", "verejny_zoznam")
        odtlacok = "sha256" if cely else "riadok_sha256"
        if not isinstance(zaznam, dict) or not all(zaznam.get(k) for k in ("subor", "druh", odtlacok, "dovod")):
            raise Chyba("každá výnimka musí mať neprázdne polia subor, druh, dovod a riadok_sha256 "
                        "(pri binárnom súbore a verejnom zozname sha256 celého súboru)")
        if zaznam["druh"] in ("tajomstvo", "zakazane", "subor"):
            raise Chyba("výnimka pre tajomstvo, zakázaný údaj ani zakázaný súbor nie je povolená")
        vysledok.add((zaznam["subor"], zaznam["druh"], zaznam[odtlacok]))
    return vysledok


def _bez_textov(riadok, texty):
    """Riadok bez presných verejných textov. Zvyšok riadka kontrola zakázaných posúdi ako inokedy."""
    for t in texty:
        riadok = riadok.replace(t, " ")
    return riadok


def vynimka_plati(vynimky, subor, druh, riadok):
    return bool(vynimky) and (subor, druh, hashlib.sha256(riadok.strip().encode("utf-8")).hexdigest()) in set(vynimky)


# Druhý tvar pridáva písmená s diakritikou; prvý ostáva, lebo smeti pred slovom vyzerajú ako písmeno.
TEXT_V_BINARNOM_RE = (re.compile(r"[\x20-\x7e]{8,}"), re.compile(r"[\x20-\x7e\u00a0-\u024f]{8,}"))


def _kontroluj_binarny(subor, obsah, pravidla, vynimky):
    # Čo je na obrázku alebo v nahrávke, program nerozozná. Rozhoduje človek pre presný súbor.
    if (subor, "binarny", hashlib.sha256(obsah).hexdigest()) not in set(vynimky or ()):
        yield "binarny"
    # Aj v schválenom binárnom súbore môže byť čitateľný text, bežný alebo v UTF-16 oboch poradí.
    texty = [obsah.decode("utf-8", "replace")]
    texty += [obsah[posun:].decode(kodovanie, "replace") for kodovanie in ("utf-16-le", "utf-16-be") for posun in (0, 1)]
    for text in (kus for cely in texty for tvar in TEXT_V_BINARNOM_RE for kus in tvar.findall(cely)):
        if detekuj_tajomstvo(text):
            yield "tajomstvo"
        if detekuj_zakazane(text, [p for p in pravidla if p[0] != "re"]):
            yield "zakazane"


def kontroluj_obsah(subor, obsah, pravidla_zakazane, vynimky):
    """Vráti zoznam nálezov pre jeden súbor podľa jeho názvu a obsahu."""
    nazov = kontroluj_cestu(subor, pravidla_zakazane)
    popis = oznacenie(subor, nazov)
    nalezy = [Nalez(popis, 0, druh, rada) for druh, rada in nazov]
    if b"\x00" in obsah:
        druhy = sorted(set(_kontroluj_binarny(subor, obsah, pravidla_zakazane, vynimky)))
        return nalezy + [Nalez(popis, 0, d, RADA[d]) for d in druhy]
    try:
        text = obsah.decode("utf-8")
    except UnicodeDecodeError:
        return nalezy + [Nalez(popis, 0, "kodovanie", RADA["kodovanie"])]
    verejny = (subor, "verejny_zoznam", hashlib.sha256(obsah).hexdigest()) in set(vynimky or ())
    texty = [t for s, d, t in (vynimky or ()) if s == subor and d == "verejny_text"]
    for cislo, riadok in enumerate(text.splitlines(), start=1):
        for druh, rada in detektory_na_riadok(riadok, pravidla_zakazane, subor.endswith(KOD)):
            if verejny and druh == "zakazane":              # len zakázané slová; tajomstvo či adresa neprejde ani tu
                continue
            if druh == "zakazane" and texty and not detekuj_zakazane(_bez_textov(riadok, texty), pravidla_zakazane):
                continue                                    # zakázané bolo len v presnom verejnom texte
            if not vynimka_plati(vynimky, subor, druh, riadok):
                nalezy.append(Nalez(popis, cislo, druh, rada))
    return nalezy


# --- odkiaľ sa číta -------------------------------------------------------


def _git(repo, argumenty):
    try:
        vysledok = subprocess.run(["git", "-C", repo, *argumenty], capture_output=True, stdin=subprocess.DEVNULL)
    except OSError:
        raise Chyba("program git sa nedá spustiť") from None
    if vysledok.returncode != 0:
        raise Chyba(f"git {argumenty[0]} zlyhal: {vysledok.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return vysledok.stdout


def _precitaj(cesta):
    try:
        if os.path.islink(cesta):
            return os.readlink(cesta).encode("utf-8", "surrogateescape")
        with open(cesta, "rb") as f:
            return f.read()
    except OSError as e:
        raise Chyba(f"súbor sa nedá čítať ({cesta}): {e.strerror or e}") from None


def zozbier_strom(repo, pravidla, vynimky):
    if os.path.exists(os.path.join(repo, ".git")):
        cesty = [p for p in _git(repo, ["ls-files", "-z"]).decode("utf-8", "surrogateescape").split("\0") if p]
    else:
        def necitatelny(e):
            raise Chyba(f"priečinok sa nedá čítať ({e.filename}): {e.strerror}")

        cesty = []
        for koren, priecinky, subory in os.walk(repo, onerror=necitatelny):
            priecinky[:] = [p for p in priecinky if p != ".git"]
            cesty += [os.path.relpath(os.path.join(koren, n), repo) for n in subory]
    nalezy = []
    for p in cesty:
        nalezy.extend(kontroluj_obsah(p, _precitaj(os.path.join(repo, p)), pravidla, vynimky))
    return nalezy


class _Objekty:
    """Číta objekty Gitu cez jeden proces; chýbajúci objekt je chyba."""

    def __init__(self, repo):
        self.proces = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def daj(self, sha):
        self.proces.stdin.write(sha.encode("ascii") + b"\n")
        self.proces.stdin.flush()
        hlavicka = self.proces.stdout.readline().split()
        if len(hlavicka) != 3 or not hlavicka[2].isdigit():
            raise Chyba(f"objekt Gitu {sha[:12]} sa nedá prečítať")
        velkost = int(hlavicka[2])
        obsah = self.proces.stdout.read(velkost)
        if len(obsah) != velkost or self.proces.stdout.read(1) != b"\n":
            raise Chyba(f"objekt Gitu {sha[:12]} je neúplný")
        return hlavicka[1].decode("ascii"), obsah

    def zavri(self):
        self.proces.stdin.close()
        self.proces.stdout.close()
        self.proces.wait()


def zozbier_commity(repo, spec, pravidla, vynimky):
    rozsah = spec.split()
    if not rozsah:
        raise Chyba("prázdny rozsah commitov")
    if len(rozsah) == 1 and ".." not in rozsah[0]:
        rozsah = [rozsah[0], f"^{rozsah[0]}^@"]  # jeden commit bez jeho predkov
    commity = _git(repo, ["rev-list", *rozsah, "--"]).decode("ascii").split()
    nalezy = []
    mena = {}
    for sha in commity:
        # -m ukáže aj zmeny ukryté v zlúčení vetiev, -z nemení názvy s diakritikou.
        out = _git(repo, ["diff-tree", "-r", "-m", "--root", "--no-commit-id", "--name-only", "-z",
                          "--diff-filter=ACMRT", sha]).decode("utf-8", "surrogateescape")
        mena.update(dict.fromkeys(p for p in out.split("\0") if p))
    for cesta in mena:
        nazov = kontroluj_cestu(cesta, pravidla)
        nalezy.extend(Nalez(oznacenie(cesta, nazov), 0, druh, rada) for druh, rada in nazov)
    objekty = _Objekty(repo)
    try:
        for riadok in _git(repo, ["rev-list", "--objects", *rozsah, "--"]).splitlines():
            sha, _, cesta = riadok.decode("utf-8", "surrogateescape").partition(" ")
            druh_objektu, obsah = objekty.daj(sha)
            if druh_objektu == "commit":  # autor, zapisovateľ aj správa
                nalezy.extend(kontroluj_obsah(f"commit {sha[:12]}", obsah, pravidla, ()))
            elif druh_objektu == "blob":
                nalezy.extend(kontroluj_obsah(cesta, obsah, pravidla, vynimky))
    finally:
        objekty.zavri()
    return list(dict.fromkeys(nalezy))


# --- hlavný program -------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="kontrola_udajov.py",
        description="Kontrola osobných údajov a tajomstiev. Návratový kód: 0 čisté, 1 nálezy, 2 chyba.")
    parser.add_argument("--repo", default=".", help="koreň repozitára (predvolené: aktuálny priečinok)")
    grupa = parser.add_mutually_exclusive_group()
    grupa.add_argument("--strom", action="store_true", help="pracovný strom (predvolené)")
    grupa.add_argument("--commity", metavar="A..B", help="jediný commit alebo rozsah commitov")
    grupa.add_argument("--subory", nargs="+", metavar="CESTA", help="konkrétne súbory")
    parser.add_argument("--zakazane", metavar="SUBOR", help="zoznam zakázaných výrazov")
    parser.add_argument("--vynimky", metavar="SUBOR", help="zoznam výnimiek (JSON)")
    parser.add_argument("--json", action="store_true", help="výstup v JSON")
    args = parser.parse_args(argv)

    try:
        pravidla = nacitaj_zakazane(args.zakazane) if args.zakazane else []
        predvolene = os.path.join(args.repo, "nastroje", "kontrola_vynimky.json")
        cesta_vynimiek = args.vynimky or (predvolene if os.path.isfile(predvolene) else None)
        vynimky = nacitaj_vynimky(cesta_vynimiek) if cesta_vynimiek else set()
        if args.commity is not None:
            nalezy = zozbier_commity(args.repo, args.commity, pravidla, vynimky)
        elif args.subory:
            nalezy = [n for c in args.subory for n in kontroluj_obsah(c, _precitaj(c), pravidla, vynimky)]
        else:
            nalezy = zozbier_strom(args.repo, pravidla, vynimky)
    except Chyba as e:
        print("chyba: %s" % e, file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps([n.__dict__ for n in nalezy], ensure_ascii=False, indent=2))
    else:
        for n in nalezy:
            print("%s:%d: %s: %s" % (n.subor.encode("utf-8", "replace").decode("utf-8"), n.riadok, n.druh, n.rada))
    return 1 if nalezy else 0


if __name__ == "__main__":
    sys.exit(main())
