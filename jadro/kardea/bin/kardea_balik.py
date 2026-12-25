#!/usr/bin/env python3
"""Balík z doplnku domácnosti a jeho ponuka pre Redimo (docs/KANAL.md, docs/MODULY.md časť Doplnky).

  kardea_balik.py <meno>                         skontroluje /opt/kardea/doplnky/<meno> a vyrobí archív
  kardea_balik.py <meno> --ponuknut [--podakovat ano|nie]
                                                 pripraví aj návrh ponuky, schváli ho človek

Kód doplnku sa nikdy nespustí ani nevyplní ako šablóna, súbory sa len čítajú. Osobný údaj alebo tajomstvo balík
zastaví a povie sa len súbor, riadok a druh. Rizikové príkazy balík nezastavia, vypíšu sa človeku. Rovnaké súbory dajú
vždy ten istý archív.

Výstup je JSON objekt, vety pre človeka sú v poli "vety". Kód 0 = v poriadku, 1 = nedá sa, 2 = chybné použitie.
"""
from __future__ import annotations

import argparse
import errno
import gzip
import hashlib
import importlib.util
import io
import json
import os
import re
import stat
import sys
import tarfile
import tempfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

_TU = Path(__file__).resolve()
sys.path.insert(0, str(_TU.parent))
import kardea_domacnost
import kardea_kanal
import kardea_kanal_protokol as proto
import kardea_moduly

BALIKY = Path("/var/lib/kardea/baliky")
NAJVIAC_ARCHIV = 2 * 1024 * 1024              # limity z docs/KANAL-PROTOKOL.md
NAJVIAC_SUBOROV = 200
NAJVIAC_ROZBALENE = 16 * 1024 * 1024
NAJVIAC_CESTA = 100                           # viac sa do hlavičky USTAR nezmestí
LICENCIA = "AGPL-3.0"
VYNECHAJ = {".git", "__pycache__", ".pytest_cache", kardea_moduly.kardea_doplnok.ZNACKA}
RE_MENO = re.compile(r"[a-z0-9_]{2,24}")
RE_CAST_CESTY = re.compile(r"[A-Za-z0-9._-]+")
RE_VERZIA = re.compile(r"[0-9]{1,4}(\.[0-9]{1,4}){2}")
POPIS_POLIA = ("nazov", "popis", "verzia", "modul", "pre_verziu", "licencia")
VSEOBECNE_NAZVY = ("domov", "doma", "domacnost", "nasa domacnost")      # názov domácnosti, ktorý nikoho neprezradí
RADA_STAVBA = "Opravte ho podľa docs/MODULY.md, časť Doplnky."

DRUHY = {
    "adresa": "sieťová adresa", "mac": "adresa zariadenia v sieti", "email": "e-mail", "telefon": "telefónne číslo",
    "tajomstvo": "tajomstvo", "poloha": "poloha", "osobne_cislo": "osobné číslo alebo účet",
    "zariadenie": "označenie zariadenia", "interny_odkaz": "interný odkaz", "subor": "súbor, ktorý do balíka nepatrí",
    "binarny": "súbor, ktorý nie je text", "kodovanie": "text nie je v UTF-8", "zakazane": "údaj domácnosti",
    "meno": "meno alebo zariadenie z profilu domácnosti", "sietove_meno": "meno počítača v domácej sieti",
}
SLUZBY = r"(?:turn_o\w+|toggle|set_\w+|select_\w+|open_\w+|close_\w+|stop\w*|play_\w+|media_\w+|volume_\w+|press|reload|py)\b"
RIZIKA = {
    "spúšťa programy": r"\b(?:subprocess|pty|shell_command|command_line)\b|\bos\.(?:system|popen|exec\w*|spawn\w*|fork)\b",
    "ide na sieť": r"\b(?:socket|urllib|requests|aiohttp|httpx|http\.client|curl|wget|rest_command|ssh|scp|nc)\b|https?://",
    "maže alebo prepisuje": r"\brm\s+-|\bdd\s+if=|\bmkfs|\b(?:shutil\.(?:rmtree|move)|os\.(?:remove|unlink|rmdir|rename|replace))\b"
                            r"|\.unlink\(|(?i:\b(?:drop|truncate)\s+(?:table|database)\b|\bdelete\s+from\b)",
    "spúšťa poskladaný kód": r"\b(?:eval|exec|compile|__import__)\s*\(|\b(?:importlib|pickle|marshal|ctypes)\b|\|\s*(?:ba)?sh\b",
    "má zakódovaný obsah": r"\b(?:base64|b64decode|fromhex|zlib|codecs)\b|[A-Za-z0-9+/]{120,}|(?:\\x[0-9a-fA-F]{2}){8,}",
    "siaha na systém": r"\b(?:sudo|chmod|chown|setuid|systemctl|crontab|environ)\b|/(?:etc|root|proc|run|var|home)/|\.ssh\b",
    "volá citlivé zariadenie": r"\b(?:lock|alarm_control_panel|siren|camera|valve|water_heater|cover)\.\w+",
    "má neviditeľné znaky": "[\x00-\x08\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]",
}
RIZIKA = {druh: re.compile(vzor) for druh, vzor in RIZIKA.items()}
KONKRETNA = re.compile(kardea_kanal.ENTITA_RE.pattern.replace(r"\.[a-z0-9_]+", r"\.(?!redimo_domov_)(?!" + SLUZBY + ")[a-z0-9_]+"))


class ChybaBaliku(Exception):
    """Balík nevznikne. `vety` povedia človeku, čo je zle; hodnota údaja v nich nikdy nie je."""

    def __init__(self, *vety: str):
        self.vety = list(vety)
        super().__init__(" ".join(vety))


@dataclass
class Balik:
    meno: str
    popis: dict
    subory: dict                              # cesta v doplnku -> bajty, v abecednom poradí
    archiv: bytes
    rizika: list = field(default_factory=list)

    @property
    def odtlacok(self) -> str:
        return hashlib.sha256(self.archiv).hexdigest()


# --- čítanie ------------------------------------------------------------------------------------

def _cisty(text: str, najviac: int = 120) -> str:
    """Text zo súboru na výpis do terminálu: bez riadiacich a neviditeľných znakov."""
    text = " ".join("".join(" " if unicodedata.category(z)[0] == "C" else z for z in text).split())
    return text if len(text) <= najviac else text[:najviac] + "…"


def _odkaz(cesta: str) -> ChybaBaliku:
    return ChybaBaliku(f"{_cisty(cesta)} je odkaz alebo zvláštny súbor. V balíku smú byť len obyčajné súbory.")


def _precitaj(meno: str, priecinok: int, cesta: str) -> bytes:
    """Obyčajný súbor. Medzi zoznamom a čítaním ho nikto nevymení za odkaz ani zariadenie."""
    try:
        f = os.open(meno, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=priecinok)
    except OSError as e:
        if e.errno == errno.ELOOP:
            raise _odkaz(cesta) from None
        raise ChybaBaliku(f"{_cisty(cesta)} sa nedá prečítať ({type(e).__name__}).") from None
    with os.fdopen(f, "rb") as subor:
        s = os.fstat(subor.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
            raise _odkaz(cesta)
        return subor.read(NAJVIAC_ROZBALENE + 1)


def nacitaj_subory(koren: Path) -> dict:
    """Všetky súbory doplnku okrem Gitu a dočasných. Odkaz, zlé meno alebo priveľa súborov balík zastaví."""
    if koren.is_symlink() or not koren.is_dir():
        raise ChybaBaliku(f"Doplnok {koren.name} nie je v priečinku {koren.parent}. Skontrolujte jeho meno.")

    def necitatelny(e):
        raise ChybaBaliku(f"Priečinok doplnku sa nedá prečítať ({type(e).__name__}).")

    subory, spolu, mena = {}, 0, set()
    for kde, priecinky, nazvy, fd in os.fwalk(koren, onerror=necitatelny, follow_symlinks=False):
        vnutri = Path(kde).relative_to(koren)
        odkaz = next((p for p in priecinky if stat.S_ISLNK(os.stat(p, dir_fd=fd, follow_symlinks=False).st_mode)), None)
        if odkaz is not None:
            raise _odkaz((vnutri / odkaz).as_posix())
        priecinky[:] = sorted(p for p in priecinky if p not in VYNECHAJ)
        for nazov in sorted(n for n in nazvy if n not in VYNECHAJ and not n.endswith(".pyc")):
            cesta = (vnutri / nazov).as_posix()
            if not all(RE_CAST_CESTY.fullmatch(c) for c in cesta.split("/")) or len(f"{koren.name}/{cesta}") > NAJVIAC_CESTA:
                raise ChybaBaliku(f"{_cisty(cesta)} má zlé meno. Povolené sú písmená bez diakritiky, číslice, bodka, _ a -, "
                                  f"spolu do {NAJVIAC_CESTA} znakov.")
            if cesta.lower() in mena:
                raise ChybaBaliku(f"{cesta} sa od iného súboru líši len veľkosťou písmen. Premenujte ho.")
            if len(subory) == NAJVIAC_SUBOROV:
                raise ChybaBaliku(f"Doplnok má viac než {NAJVIAC_SUBOROV} súborov. Nechajte v ňom len to, čo potrebuje.")
            mena.add(cesta.lower())
            subory[cesta] = _precitaj(nazov, fd, cesta)
            spolu += len(subory[cesta])
            if spolu > NAJVIAC_ROZBALENE:
                raise ChybaBaliku("Súbory doplnku majú spolu viac než 16 MiB. Nechajte v ňom len to, čo potrebuje.")
    return dict(sorted(subory.items()))


# --- stavba -------------------------------------------------------------------------------------

def _popis(meno: str, data: bytes | None) -> dict:
    if data is None:
        raise ChybaBaliku(f"Chýba súbor doplnok.json. {RADA_STAVBA}")
    try:
        popis = json.loads(data.decode("utf-8"), object_pairs_hook=kardea_domacnost._bez_opakovania)
    except (ValueError, RecursionError):
        raise ChybaBaliku(f"Súbor doplnok.json nie je platný JSON. {RADA_STAVBA}") from None
    if isinstance(popis, dict) and "zaklad" in popis:
        raise ChybaBaliku(f"{meno} je úprava modulu jadra, nie vlastný doplnok (docs/MODULY.md). Do balíka ani do návrhu "
                          "nepatrí, iným domom skupiny ju ponúkne bin/domov skupina hotovo.")
    if not isinstance(popis, dict) or set(popis) != set(POPIS_POLIA) or not all(
            isinstance(h, str) and h.strip() and h == _cisty(h, 500) for h in popis.values()):
        raise ChybaBaliku(f"Súbor doplnok.json má mať presne polia {', '.join(POPIS_POLIA)}, každé s textom na jeden "
                          f"riadok. {RADA_STAVBA}")
    zle = [veta for ok, veta in (
        (len(popis["nazov"]) <= 120, "nazov má najviac 120 znakov"),
        (RE_VERZIA.fullmatch(popis["verzia"]), "verzia má tvar 1.0.0"),
        (proto.VERZIA(popis["pre_verziu"]), "pre_verziu je vydanie Redimo Domov, napríklad 2027.1.0"),
        (popis["licencia"] == LICENCIA, f"licencia je {LICENCIA}"),
        (popis["modul"] in (*kardea_domacnost.ZNAME_MODULY, kardea_moduly.DOPLNOK + meno),
         f"modul je {kardea_moduly.DOPLNOK}{meno}, alebo modul jadra, ku ktorému doplnok patrí")) if not ok]
    if zle:
        raise ChybaBaliku(f"Súbor doplnok.json: {'; '.join(zle)}. {RADA_STAVBA}")
    return popis


def _over_modul(meno: str, subory: dict) -> None:
    """Modul sa skontroluje rovnako prísne ako pri nasadení, na kópii tých bajtov, ktoré idú do archívu."""
    if meno in kardea_domacnost.ZNAME_MODULY:
        raise ChybaBaliku(f"Meno {meno} má modul jadra. Premenujte doplnok.")
    if "balicek.yaml.tpl" not in subory:
        raise ChybaBaliku(f"Chýba súbor balicek.yaml.tpl. {RADA_STAVBA}")
    if "vety.yaml.tpl" in subory:
        try:
            vzorky = json.loads(subory.get("vzorky.json", b""))
        except (ValueError, RecursionError):
            vzorky = None
        if not isinstance(vzorky, list) or not vzorky:
            raise ChybaBaliku(f"Doplnok má vety, preto potrebuje vzorky.json so zoznamom viet na skúšku. {RADA_STAVBA}")
    with tempfile.TemporaryDirectory() as docasny:
        kopia = Path(docasny) / meno
        kopia.mkdir()
        for cesta, data in subory.items():
            if "/" not in cesta:
                (kopia / cesta).write_bytes(data)
        try:
            kardea_moduly.nacitaj_modul(kopia, id_=kardea_moduly.DOPLNOK + meno)
        except kardea_moduly.ChybaModulu as e:
            raise ChybaBaliku(_cisty(str(kardea_moduly.ChybaDoplnku(meno, str(e))), 400)) from None
        except Exception as e:                # pole zlého druhu hlboko v súbore
            raise ChybaBaliku(f"Súbor modul.json má zlý tvar ({type(e).__name__}). {RADA_STAVBA}") from None


def over_stavbu(meno: str, subory: dict) -> dict:
    popis = _popis(meno, subory.get("doplnok.json"))
    if not subory.get("NAVOD.md", b"").strip():
        raise ChybaBaliku(f"Chýba NAVOD.md, jedna strana pre človeka. {RADA_STAVBA}")
    if not any(re.fullmatch(r"testy/(?:.+/)?test_[^/]+\.py", c) for c in subory):
        raise ChybaBaliku(f"Chýbajú testy, aspoň jeden súbor testy/test_….py. {RADA_STAVBA}")
    if "modul.json" in subory:
        _over_modul(meno, subory)
    elif popis["modul"].startswith(kardea_moduly.DOPLNOK):
        raise ChybaBaliku(f"Doplnok je podľa doplnok.json modul, ale chýba mu modul.json. {RADA_STAVBA}")
    return popis


# --- osobné údaje, tajomstvá a rizikové príkazy ---------------------------------------------------

def _kontrola():
    """Kontrola údajov z vydania; na stroji mozog leží vedľa programu."""
    cesta = _TU.parent / "kontrola_udajov.py"
    if not cesta.is_file():
        cesta = _TU.parents[3] / "nastroje" / "kontrola_udajov.py"
    spec = importlib.util.spec_from_file_location("kardea_balik_kontrola", cesta)
    modul = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modul            # dataclass hľadá svoj modul medzi načítanými
    spec.loader.exec_module(modul)
    return modul


def _vzory_domacnosti(profil) -> list:
    """Mená ľudí, izieb, strojov a zariadení z profilu a podľa čoho sa domácnosť volá."""
    nazvy = [n for n in (profil.id, profil.nazov) if kardea_kanal._bez_diakritiky(n).strip() not in VSEOBECNE_NAZVY]
    vlastne = "|".join(kardea_kanal._tvary(n) for n in nazvy)
    vzory = [kardea_kanal._mena_z_profilu(profil), re.compile(rf"(?<!\w)(?:{vlastne})(?!\w)") if vlastne else None]
    return [v for v in vzory if v is not None]


def _ma_meno(text: str, vzory: list) -> bool:
    """Aj meno schované v identifikátore: lampa_jana, LampaJana."""
    rozdelene = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text).replace("_", " ")
    return any(v.search(kardea_kanal._bez_diakritiky(t)) for t in (text, text.replace("_", " "), rozdelene) for v in vzory)


def najdi_udaje(subory: dict, profil) -> list:
    """Nálezy ako (súbor, riadok, druh), nikdy nie hodnota. Meno súboru, ktoré samo nesie údaj, nahradí odtlačok."""
    kontrola, vzory, nalezy = _kontrola(), _vzory_domacnosti(profil), []
    for cesta, data in subory.items():
        zle_meno = _ma_meno(cesta, vzory)
        popis = kontrola.oznacenie(cesta, [("meno", "")] if zle_meno else kontrola.kontroluj_cestu(cesta))
        nalezy += [(popis, n.riadok, n.druh) for n in kontrola.kontroluj_obsah(cesta, data, [], ())]
        nalezy += [(popis, 0, "meno")] if zle_meno else []
        for cislo, riadok in enumerate(data.decode("utf-8", "replace").splitlines(), start=1):
            if _ma_meno(riadok, vzory):
                nalezy.append((popis, cislo, "meno"))
            if not cesta.endswith(".py") and kardea_kanal.SIETOVE_MENO_RE.search(riadok):      # v programe je to self.home
                nalezy.append((popis, cislo, "sietove_meno"))
    return sorted(set(nalezy))


def najdi_rizika(subory: dict) -> list:
    """Riadky, ktoré si má človek pozrieť: (súbor, riadok, druh, text). Balík nezastavia."""
    rizika = []
    for cesta, data in subory.items():
        for cislo, riadok in enumerate(data.decode("utf-8", "replace").splitlines(), start=1):
            druhy = [d for d, vzor in RIZIKA.items() if vzor.search(riadok)]
            if not druhy and not cesta.endswith((".py", ".md")) and KONKRETNA.search(riadok):
                druhy = ["pozná konkrétne zariadenie"]
            rizika += [(cesta, cislo, d, _cisty(riadok)) for d in druhy]
    return rizika


# --- archív -------------------------------------------------------------------------------------

def vyrob_archiv(meno: str, subory: dict) -> bytes:
    """Z rovnakých súborov vždy rovnaké bajty: pevné poradie, čas, vlastník aj práva."""
    tar_data = io.BytesIO()
    with tarfile.open(fileobj=tar_data, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for cesta, data in sorted(subory.items()):
            polozka = tarfile.TarInfo(f"{meno}/{cesta}")
            polozka.size, polozka.mode, polozka.mtime = len(data), 0o644, 0
            tar.addfile(polozka, io.BytesIO(data))
    vystup = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=vystup, compresslevel=9, mtime=0) as gz:
        gz.write(tar_data.getvalue())
    return vystup.getvalue()


def priprav(meno: str, profil, doplnky: Path) -> Balik:
    """Celá kontrola a archív v pamäti. Na disku sa nič nezmení a z doplnku sa nič nespustí."""
    if not RE_MENO.fullmatch(meno):
        raise ChybaBaliku("Meno doplnku má 2 až 24 znakov: malé písmená bez diakritiky, číslice a _.")
    subory = nacitaj_subory(doplnky / meno)
    nalezy = najdi_udaje(subory, profil)
    if nalezy:                                # najprv údaje, aby ich ďalšie vety nemohli zopakovať
        raise ChybaBaliku("Balík nevznikol, našli sa v ňom údaje, ktoré nesmú z domácnosti odísť:",
                          *(f"  {subor}{f', riadok {r}' if r else ''}: {DRUHY.get(druh, druh)}" for subor, r, druh in nalezy),
                          "Odstráňte ich z doplnku a zopakujte príkaz.")
    popis = over_stavbu(meno, subory)
    archiv = vyrob_archiv(meno, subory)
    if len(archiv) > NAJVIAC_ARCHIV:
        raise ChybaBaliku("Archív má viac než 2 MiB. Nechajte v doplnku len to, čo potrebuje.")
    return Balik(meno, popis, subory, archiv, najdi_rizika(subory))


def uloz(cesta: Path, data: bytes) -> None:
    """Celý súbor naraz, čitateľný len pre správcu."""
    cesta.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, docasny = tempfile.mkstemp(dir=cesta.parent, prefix=".docasny-")
    try:
        with os.fdopen(fd, "wb") as f:        # mkstemp dáva práva 0600
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(docasny, cesta)
    except BaseException:
        os.unlink(docasny)
        raise


# --- ponuka -------------------------------------------------------------------------------------

def precitaj_podmienky(data: bytes) -> tuple[str, bool]:
    """(verzia, či platia) z docs/PRISPIEVANIE.md. Čo nie je výslovne platné, je návrh."""
    text = data.decode("utf-8")
    verzia = re.findall(r"^Verzia: ([0-9]{1,3}(?:\.[0-9]{1,3})?)$", text, re.M)
    stav = re.findall(r"^Stav: (.+)$", text, re.M)
    if len(verzia) != 1 or len(stav) != 1:
        raise ChybaBaliku("Podmienky pre prispievateľov nemajú verziu alebo stav. Stiahnite vydanie Redimo Domov znova.")
    return verzia[0], stav[0].strip() == "platí"


def _podmienky() -> bytes:
    for cesta in (_TU.parent / "PRISPIEVANIE.md", _TU.parents[3] / "docs" / "PRISPIEVANIE.md"):
        if cesta.is_file():
            return cesta.read_bytes()
    raise ChybaBaliku("Podmienky pre prispievateľov chýbajú. Stiahnite vydanie Redimo Domov znova.")


def ponukni(balik: Balik, podmienky: bytes, podakovat: bool, zostav) -> tuple[str, list]:
    """Archív a znenie podmienok odloží pre službu kanála a pripraví návrh. Vráti (id návrhu, vety)."""
    verzia, platia = precitaj_podmienky(podmienky)
    if not platia:
        raise ChybaBaliku("Podmienky pre prispievateľov sú zatiaľ len návrh, preto sa nič neponúklo a nič neodíde. "
                          "Balík ostáva v domácnosti, ponúknite ho po vydaní, ktoré prinesie platné podmienky.")
    kanal = zostav()
    odtlacok, znenie = balik.odtlacok, hashlib.sha256(podmienky).hexdigest()
    uloz(kanal.ponuky / f"{odtlacok}.tar.gz", balik.archiv)
    uloz(kanal.ponuky / f"podmienky-{znenie}.md", podmienky)
    params = {k: balik.popis[k] for k in ("nazov", "verzia", "pre_verziu")}
    params.update(modul=balik.popis["modul"].replace("_", "-"), odtlacok=odtlacok, velkost=len(balik.archiv),
                  suhlas=verzia, uviest_meno=podakovat)
    id_, stav = kanal.ponukni_balik(balik.meno, params, znenie)
    if stav == "nahrany":
        return id_, ["Tento balík už Redimo má, znova sa neposiela."]
    if stav != "navrh":
        return id_, ["Tento balík je už schválený na odoslanie, druhá ponuka nevznikla."]
    return id_, [f"Ponuka čaká na schválenie. Pozrite si ju a schváľte vo svojom termináli: bin/domov kanal schval {id_}"]


def _zostav_kanal(profil):
    if not profil.modul("kanal"):
        raise ChybaBaliku("Kanál do Redima je vypnutý, ponuka nevznikla. Zapnete ho: bin/domov modul zapni kanal a "
                          "bin/domov sprav 11-kanal.")
    return kardea_kanal._zostav_kanal()


# --- výpis a príkaz -----------------------------------------------------------------------------

def _vety(balik: Balik, kam: Path) -> list:
    vety = [f"Balík {balik.meno} {balik.popis['verzia']} je hotový: {len(balik.subory)} súborov, {len(balik.archiv)} bajtov.",
            f"Archív: {kam}", f"Odtlačok: {balik.odtlacok}"]
    if balik.rizika:
        vety += ["Tieto riadky si pred odoslaním pozrite:",
                 *(f"  {subor}, riadok {r}, {druh}: {text}" for subor, r, druh, text in balik.rizika)]
    return vety + ["Osobné údaje ani tajomstvá kontrola nenašla. Nevie však všetko, súbory si pozrite aj sami."]


def main(argv=None, zostav=_zostav_kanal) -> int:
    p = argparse.ArgumentParser(prog="kardea_balik.py")
    p.add_argument("meno")
    p.add_argument("--ponuknut", action="store_true")
    p.add_argument("--podakovat", choices=("ano", "nie"), default="nie")
    args = p.parse_args(argv)
    vysledok: dict = {"vety": []}
    kod = 1
    try:
        profil = kardea_domacnost.nacitaj()
        balik = priprav(args.meno, profil, kardea_moduly.DOPLNKY)
        kam = BALIKY / f"{args.meno}.tar.gz"
        uloz(kam, balik.archiv)
        vysledok.update(archiv=str(kam), odtlacok=balik.odtlacok, velkost=len(balik.archiv), subory=list(balik.subory),
                        vety=_vety(balik, kam))
        if args.ponuknut:
            vysledok["ponuka"], vety = ponukni(balik, _podmienky(), args.podakovat == "ano", lambda: zostav(profil))
            vysledok["vety"] += vety
        kod = 0
    except ChybaBaliku as e:
        vysledok["vety"] += e.vety
    except kardea_domacnost.ChybaProfilu:
        vysledok["vety"] += ["Profil domácnosti chýba alebo nie je platný. Bez neho sa mená domácnosti nedajú strážiť, "
                             "preto balík nevznikol. Spustite krok 06-domacnost."]
    except kardea_kanal.ChybaKanala as e:
        vysledok["vety"].append(e.rada or f"Ponuka nevznikla: {e}.")
    except Exception as e:                    # hlásenie knižnice môže niesť obsah súboru, preto len jej druh
        vysledok["vety"].append(f"Balík sa nepodarilo dokončiť ({type(e).__name__}). Skontrolujte miesto na disku a "
                                "databázu a zopakujte príkaz.")
    print(json.dumps(vysledok, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main())
