"""Ponuka zmeny: z Gitu domu jediný čistý zápis bez mena, času a histórie, a jeho bezpečné prijatie (docs/SIET.md, Git domu).

Dom môže mať svoj Git na GitHube, GitLabe, vlastnom serveri alebo len doma. Do siete však nikdy nejde jeho história,
lebo každý zápis v Gite nesie meno, e-mail a čas autora. Ide balík s jediným zápisom nad poslednou hlavnou verziou.

  vytvor(sklad, zaklad, hlava, uzol, sprava, cas, kontrola)          balík pre sieť
  obnov_hlavnu(zdroj, zaklad, hlavna)                                sklad, v ktorom je len hlavná verzia, z `hlavna.bundle`
  zaloz_karantenu(hlavna, karantena)                                 sklad na cudzie ponuky
  prijmi(hlavna, karantena, balik, sha256, zaklad, uzol, kontrola)   cudzí balík, uloží ho len do karantény

Cudzia ponuka sa nikdy nedotkne skladu domu. Karanténa si požičiava objekty len z `hlavna`, preto sa odkazom na objekt,
ktorý v balíku chýba, nedá vyskúšať, či ho dom má vo svojej súkromnej vetve.

`kontrola(cesta, obsah)` vráti zoznam nálezov (osobné údaje, tajomstvá). Cudzí kód sa tu nikdy nespustí: Git nemá háky,
filtre, siete ani nastavenie používateľa a na prijatie má strop pamäte, času a veľkosti.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import zapis
from .zapis import ChybaSiete

MAX_BALIK = zapis.MAX_BALIK             # 2 MiB
MAX_OBJEKTOV = 5000
MAX_SUBOROV = 200                       # zmenených v jednej ponuke
MAX_ROZBALENE = 16 * 1024 * 1024
MAX_STROM = 20_000                      # priečinkov a súborov v celom strome, hlavná verzia ich má asi päťsto
MAX_HLBKA = 40
MAX_ZOZNAMOV = 4 * 1024 * 1024          # bajtov zoznamov všetkých rôznych priečinkov
MAX_HLAVICKA = 64 * 1024                # zápis Gitu aj s opisom
MAX_PAMAT = 1024 * 1024 * 1024
MAX_CAS = 60
ZAPIS = re.compile(r"[0-9a-f]{40}")
PREZRADI = re.compile(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
ZAKAZANE = {".git", ".gitmodules", ".gitattributes"}
REZIMY = {"100644", "100755"}           # odkaz ani cudzí sklad v ponuke nesmie byť


@dataclass(frozen=True)
class Ponuka:
    balik: bytes
    sha256: str
    zapis: str              # zápis Gitu, pre rovnaký vstup vždy rovnaký
    subory: tuple           # (A, M alebo D; cesta)


@dataclass(frozen=True)
class Prijata:
    zapis: str
    subory: tuple
    odtlacok_zmeny: str     # rovnaký pre rovnakú zmenu bez ohľadu na autora, čas a posun riadkov
    ref: str                # kde v karanténe leží
    uzol: str = ""          # kto je pod ňou uvedený


def _chyba(dovod, text):
    return ChybaSiete(dovod, text)


# --- Git bez všetkého, čo by mohlo niečo spustiť -------------------------------------------------------------------


_NASTAVENIE = ("core.hooksPath=/nikde", "core.fsmonitor=false", "protocol.allow=never", "protocol.file.allow=never",
               "transfer.fsckObjects=true", "gc.auto=0", "pack.threads=1", "core.bigFileThreshold=1m",
               "core.attributesFile=/nikde", "commit.gpgSign=false", "core.autocrlf=false", "core.quotePath=false")


_STROP = ("prlimit", f"--as={MAX_PAMAT}", f"--cpu={MAX_CAS}", f"--fsize={4 * MAX_ROZBALENE}", "--core=0") if os.name == "posix" else ()


def git(sklad, *prikaz, vstup=None, prostredie=None, nastavenie=(), over=True, strop=False, cas=MAX_CAS):
    """Výstup príkazu, s `over=False` celý výsledok. Nevidí nastavenie používateľa ani cudzích skladov a nič nespustí."""
    sklad = str(Path(sklad).resolve())
    volby = [x for n in (*_NASTAVENIE, f"safe.directory={Path(sklad).as_posix()}", *nastavenie) for x in ("-c", n)]
    cisto = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR")}
    cisto |= {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_ATTR_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
              "HOME": os.devnull, "LC_ALL": "C", "GIT_NO_REPLACE_OBJECTS": "1", **(prostredie or {})}
    try:
        r = subprocess.run([*(_STROP if strop else ()), "git", "-C", sklad, *volby, *prikaz], capture_output=True, env=cisto,
                           timeout=cas, **({"stdin": subprocess.DEVNULL} if vstup is None else {"input": vstup}))
    except subprocess.TimeoutExpired:
        raise _chyba("cas", "Spracovanie ponuky trvalo pridlho, ponuka sa neprijme.") from None
    if over and r.returncode:
        raise _chyba("git", f"Git ponuku nespracoval ({prikaz[0]}).")
    return r.stdout if over else r


def riadok(sklad, *prikaz, **kw) -> str:
    return git(sklad, *prikaz, **kw).decode("utf-8").strip()


def mail(uzol: str) -> str:
    return f"{uzol}@uzol.invalid"       # doména, ktorá podľa RFC 2606 nikdy neexistuje


# --- čo sa zmenilo a či to smie byť v ponuke -------------------------------------------------------------------------------


def _velkosti(sklad, objekty, druh: str, **kw) -> int:
    """Koľko majú objekty spolu bajtov, bez toho, aby sa rozbalili do pamäte."""
    spolu = 0
    for r in git(sklad, "cat-file", "--batch-check", vstup="".join(f"{o}\n" for o in objekty).encode("ascii"), **kw).splitlines():
        casti = r.split(b" ")
        if len(casti) != 3 or casti[1] != druh.encode("ascii"):
            raise _chyba("objekty", "Balík ponuky je poškodený alebo obsahuje nedovolené objekty.")
        spolu += int(casti[2])
    return spolu


def _polozky(sklad, priecinky: list, **kw) -> dict:
    """Priečinok -> [(je to priečinok, objekt)], len jeho vlastný zoznam."""
    data, od, von = git(sklad, "cat-file", "--batch", vstup="".join(f"{o}\n" for o in priecinky).encode("ascii"), **kw), 0, {}
    for objekt in priecinky:
        koniec = data.index(b"\n", od)
        i, od = koniec + 1, koniec + 2 + int(data[od:koniec].split(b" ")[2])
        polozky = von[objekt] = []
        while i < od - 1:
            nazov = data.index(b"\0", i)
            polozky.append((data[i:nazov].split(b" ", 1)[0] == b"40000", data[nazov + 1:nazov + 1 + len(objekt) // 2].hex()))
            i = nazov + 1 + len(objekt) // 2
    return von


def over_strom(sklad, hlava: str, **kw) -> None:
    """Rozmer stromu skôr, než ho Git vypíše celý.

    Ten istý priečinok môže byť v strome vnorený miliónkrát. Z pár kilobajtov by tak vznikol zoznam miliárd súborov a zahltil by
    počítač. Preto sa každý rôzny priečinok prečíta raz a rozmer celku sa spočíta."""
    koren = riadok(sklad, "rev-parse", "--verify", f"{hlava}^{{tree}}", **kw)
    velky = _chyba("velkost", "Strom súborov v ponuke je priveľký. Rozdeľte ju.")
    deti, nove, bajtov = {}, [koren], 0
    for _ in range(MAX_HLBKA + 1):
        if not nove:
            break
        bajtov += _velkosti(sklad, nove, "tree", **kw)
        if bajtov > MAX_ZOZNAMOV:
            raise velky
        deti |= _polozky(sklad, nove, **kw)
        if sum(map(len, deti.values())) > MAX_STROM:
            raise velky
        nove = sorted({d for o in nove for priecinok, d in deti[o] if priecinok} - deti.keys())
    else:
        raise velky
    rozmer, hlbka, cesta = {}, {}, [koren]
    while cesta:
        o = cesta.pop()
        if caka := {d for priecinok, d in deti[o] if priecinok} - rozmer.keys():
            cesta += [o, *caka]
            continue
        rozmer[o] = 1 + sum(rozmer[d] if priecinok else 1 for priecinok, d in deti[o])
        hlbka[o] = 1 + max((hlbka[d] for priecinok, d in deti[o] if priecinok), default=0)
        if rozmer[o] > MAX_STROM or hlbka[o] > MAX_HLBKA:
            raise velky


def over_hlavicku(sklad, zap: str, **kw) -> None:
    """Opis zmeny sa dá zbaliť tisícnásobne, preto sa najprv pozrie len na jeho veľkosť."""
    if _velkosti(sklad, [zap], "commit", **kw) > MAX_HLAVICKA:
        raise _chyba("sprava", "Opis zmeny je pridlhý.")


def _zmeny(sklad, zaklad: str, hlava: str, **kw) -> list:
    """[(druh, cesta, režim, odtlačok objektu)] bez hádania premenovaní."""
    over_strom(sklad, hlava, **kw)
    von, kusy = [], git(sklad, "diff-tree", "-r", "-z", "--no-renames", "--raw", "--no-abbrev", zaklad, hlava, **kw).split(b"\0")
    for hlavicka, cesta in zip(kusy[::2], kusy[1::2]):
        _, rezim, _, objekt, druh = hlavicka.decode("ascii").lstrip(":").split(" ")
        try:
            von.append((druh[0], cesta.decode("utf-8"), rezim, objekt))
        except UnicodeDecodeError:
            raise _chyba("cesta", "Názov súboru v ponuke nie je čitateľný text.") from None
    return von


def _over_cestu(cesta: str) -> None:
    casti = cesta.split("/")
    if (PREZRADI.search(cesta) or "\\" in cesta or ":" in cesta or len(cesta) > 200 or unicodedata.normalize("NFC", cesta) != cesta
            or any(c in ("", ".", "..") or c.lower() in ZAKAZANE or c.endswith((".", " ")) for c in casti)):
        raise _chyba("cesta", "V ponuke je súbor s nedovoleným názvom.")


def over_zmeny(sklad, zaklad: str, hlava: str, kontrola, **kw) -> tuple:
    """((druh, cesta), …), keď sú všetky zmeny dovolené. `kw` ide príkazom Gitu."""
    zmeny = _zmeny(sklad, zaklad, hlava, **kw)
    if not zmeny:
        raise _chyba("prazdna", "Ponuka nič nemení.")
    if len(zmeny) > MAX_SUBOROV:
        raise _chyba("velkost", f"Ponuka mení viac než {MAX_SUBOROV} súborov. Rozdeľte ju.")
    spolu, vsetky = 0, {}
    for c in git(sklad, "ls-tree", "-r", "-z", "--name-only", hlava, **kw).decode("utf-8", "replace").split("\0"):
        if vsetky.setdefault(c.casefold(), c) != c:
            raise _chyba("cesta", "Dva súbory v ponuke sa líšia len veľkosťou písmen.")
    for druh, cesta, rezim, objekt in zmeny:
        _over_cestu(cesta)
        if druh == "D":
            continue
        if druh not in "AM" or rezim not in REZIMY:
            raise _chyba("druh", "V ponuke je odkaz alebo cudzí sklad. Dovolené sú len obyčajné súbory.")
        spolu += int(riadok(sklad, "cat-file", "-s", objekt, **kw))
        if spolu > MAX_ROZBALENE:
            raise _chyba("velkost", "Zmenené súbory sú spolu priveľké. Rozdeľte ponuku.")
        if nalezy := kontrola(cesta, git(sklad, "cat-file", "blob", objekt, **kw)):
            raise _chyba("udaje", f"V súbore {cesta} je údaj, ktorý do siete nesmie: {', '.join(sorted(set(map(str, nalezy))))}.")
    return tuple((d, c) for d, c, _, _ in zmeny)


def _over_spravu(sprava: str, kontrola) -> None:
    if (not sprava.strip() or len(sprava) > 2000 or PREZRADI.search(sprava.replace("\n", "")) or len(sprava.split("\n", 1)[0]) > 100):
        raise _chyba("sprava", "Opis zmeny musí mať v prvom riadku najviac 100 znakov a spolu najviac 2 000.")
    if kontrola("opis zmeny", sprava.encode("utf-8")):
        raise _chyba("udaje", "V opise zmeny je údaj, ktorý do siete nesmie. Preformulujte ho bez mien a adries.")


# --- von z domu --------------------------------------------------------------------------------------------------------------


def vytvor(sklad, zaklad: str, hlava: str, uzol: str, sprava: str, cas: datetime, kontrola) -> Ponuka:
    """Strom z vetvy domu ako jediný zápis nad hlavnou verziou `zaklad`. Autorom je kód uzla, čas je celá hodina."""
    zaklad, hlava = (riadok(sklad, "rev-parse", "--verify", "--end-of-options", f"{x}^{{commit}}") for x in (zaklad, hlava))
    if git(sklad, "merge-base", "--is-ancestor", zaklad, hlava, over=False).returncode:
        raise _chyba("zaklad", "Vetva domu nevychádza z poslednej hlavnej verzie. Najprv ich spojte, inak by ponuka zrušila novšie zmeny.")
    sprava = "\n".join(r.rstrip() for r in unicodedata.normalize("NFC", sprava).strip().split("\n"))
    _over_spravu(sprava, kontrola)
    subory = over_zmeny(sklad, zaklad, hlava, kontrola)
    kedy = f"{int(cas.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0).timestamp())} +0000"
    kto = {f"GIT_{k}_{p}": h for k in ("AUTHOR", "COMMITTER") for p, h in (("NAME", uzol), ("EMAIL", mail(uzol)), ("DATE", kedy))}
    zap = riadok(sklad, "commit-tree", f"{hlava}^{{tree}}", "-p", zaklad, vstup=(sprava + "\n").encode("utf-8"), prostredie=kto)
    ref = f"refs/ponuky-moje/{zap}"
    git(sklad, "update-ref", ref, zap)
    try:
        balik = git(sklad, "bundle", "create", "--version=2", "-q", "-", ref, f"^{zaklad}")
    finally:
        git(sklad, "update-ref", "-d", ref)
    if len(balik) > MAX_BALIK:
        raise _chyba("velkost", "Ponuka má viac než 2 MiB. Veľké súbory do nej nepatria.")
    return Ponuka(balik, hashlib.sha256(balik).hexdigest(), zap, subory)


def obnov_hlavnu(zdroj, zaklad: str, hlavna) -> None:
    """Prenesie hlavnú verziu `zaklad` do osobitného skladu bez vetvy domu. Volá sa po každej aktualizácii. `zdroj` je
    `hlavna.bundle` z overeného vydania, alebo sklad, ktorý ju už má."""
    hlavna, zdroj = Path(hlavna), Path(zdroj).resolve()
    hlavna.mkdir(exist_ok=True)
    git(hlavna, "init", "-q", "--bare", "--template=")
    if zdroj.is_file():
        with zdroj.open("rb") as f:
            if f.read(200).split(b"\n\n")[0] != _HLAVICKA + f"{zaklad} refs/heads/main".encode():
                raise _chyba("hlavna", "Súbor s hlavnou verziou nepatrí k vydaniu, ktoré tu beží. Nič sa nezmenilo.")
        git(hlavna, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(zdroj), "+refs/heads/main:refs/heads/main",
            nastavenie=("protocol.file.allow=always",))
    else:
        git(zdroj, "push", "-q", str(hlavna.resolve()), f"+{zaklad}:refs/heads/main", nastavenie=("protocol.file.allow=always",))


def zaloz_karantenu(hlavna, karantena) -> None:
    """Holý sklad, ktorý objekty hlavnej verzie vidí, ale nemení."""
    if riadok(hlavna, "for-each-ref", "--format=%(refname)") != "refs/heads/main":
        raise _chyba("hlavna", "Karanténa smie vidieť len sklad, v ktorom je iba hlavná verzia.")
    karantena = Path(karantena)
    karantena.mkdir(exist_ok=True)
    git(karantena, "init", "-q", "--bare", "--template=")
    (karantena / "objects" / "info").mkdir(exist_ok=True)
    objekty = (Path(hlavna).resolve() / "objects").as_posix()
    (karantena / "objects" / "info" / "alternates").write_bytes(objekty.encode("utf-8") + b"\n")


# --- z cudzieho domu -----------------------------------------------------------------------------------------------------------


_HLAVICKA = b"# v2 git bundle\n"


def _rozober(balik: bytes, zaklad: str) -> tuple:
    """(zápis, údaje Gitu). Hlavičku čítame sami, aby sa ku Gitu dostalo len to, čo má presne čakaný tvar."""
    if not balik.startswith(_HLAVICKA) or b"\n\n" not in balik[:4096]:
        raise _chyba("tvar", "Balík ponuky nemá správny tvar.")
    hlava, data = balik[len(_HLAVICKA):].split(b"\n\n", 1)
    potrebuje = [r[1:41] for r in hlava.split(b"\n") if r[:1] == b"-"]
    refy = [r for r in hlava.split(b"\n") if r[:1] != b"-"]
    if potrebuje != [zaklad.encode()] or len(refy) != 1 or not ZAPIS.fullmatch(refy[0][:40].decode("ascii", "replace")):
        raise _chyba("zaklad", "Ponuka nie je nad hlavnou verziou, ktorú uvádza.")
    if data[:4] != b"PACK" or not 0 < int.from_bytes(data[8:12], "big") <= MAX_OBJEKTOV:
        raise _chyba("velkost", "Balík ponuky je poškodený alebo má priveľa objektov.")
    return refy[0][:40].decode("ascii"), data


def zaklad_balika(balik: bytes) -> str:
    """Hlavná verzia, nad ktorou ponuka podľa vlastných slov je. Overí to až `prijmi`."""
    m = re.match(rb"# v2 git bundle\n-([0-9a-f]{40})[ \n]", balik[:200])
    if not m:
        raise _chyba("tvar", "Balík ponuky nemá správny tvar.")
    return m[1].decode("ascii")


def _over_zapis(sklad, zap: str, zaklad: str, uzol, kontrola) -> str:
    """Jediný zápis nad hlavnou verziou, od uzla, ktorý ponuku podpísal, a bez čohokoľvek navyše. Vráti kód toho uzla."""
    over_hlavicku(sklad, zap)
    surovy = git(sklad, "cat-file", "commit", zap)
    hlava, _, sprava = surovy.partition(b"\n\n")
    riadky = hlava.decode("utf-8", "replace").split("\n")
    if uzol is None:
        m = re.match(rf"author ({zapis.UZOL_RE.pattern}) <", "".join(riadky[2:3]))
        if not m:
            raise _chyba("zapis", "Pod ponukou nie je kód uzla. Ponuky vyrába bin/domov git ponukni alebo uzol vývojára.")
        uzol = m[1]
    osoba = re.compile(rf"(?:author|committer) {re.escape(uzol)} <{re.escape(mail(uzol))}> (\d{{1,12}}) \+0000")
    casy = {m[1] for r in riadky[2:] if (m := osoba.fullmatch(r))}
    if (len(riadky) != 4 or not riadky[0].startswith("tree ") or riadky[1] != f"parent {zaklad}" or not riadky[2].startswith("author ")
            or not riadky[3].startswith("committer ") or len(casy) != 1 or int(casy.pop()) % 3600):
        raise _chyba("zapis", "Ponuka musí byť jediný čistý zápis nad hlavnou verziou od uzla, ktorý ju poslal.")
    try:
        _over_spravu(sprava.decode("utf-8").rstrip("\n"), kontrola)
    except UnicodeDecodeError:
        raise _chyba("sprava", "Opis zmeny nie je čitateľný text.") from None
    return uzol


def _odtlacok_zmeny(sklad, zaklad: str, zap: str) -> str:
    rozdiel = git(sklad, "diff-tree", "-p", "--no-renames", "--no-ext-diff", "--no-textconv", "--full-index", "--binary", zaklad, zap)
    r = git(sklad, "patch-id", "--stable", vstup=rozdiel).split(b" ")[0]
    return hashlib.sha256(b"redimo-domov-zmena/v1\n" + r).hexdigest()


def prijmi(hlavna, karantena, balik: bytes, sha256: str, zaklad: str, uzol, kontrola) -> Prijata:
    """Overí cudzí balík v dočasnom sklade a až dobrý presunie do karantény. `uzol` None má balík, ktorý priniesol človek ako súbor:
    kód uzla v ňom musí byť, ale kto ho naozaj poslal, nepotvrdzuje nijaký podpis."""
    if len(balik) > MAX_BALIK or hashlib.sha256(balik).hexdigest() != sha256:
        raise _chyba("odtlacok", "Balík ponuky nesedí s oznamom, ktorý autor podpísal.")
    zap, data = _rozober(balik, zaklad)
    if git(hlavna, "merge-base", "--is-ancestor", zaklad, "refs/heads/main", over=False).returncode:
        raise _chyba("zaklad", "Ponuka vychádza z verzie, ktorú tento dom nemá.")
    docasny = Path(tempfile.mkdtemp(prefix="ponuka-", dir=Path(karantena).parent))
    try:
        zaloz_karantenu(hlavna, docasny)
        if git(docasny, "index-pack", "--stdin", "--fix-thin", "--strict", f"--max-input-size={MAX_BALIK}", vstup=data, over=False,
                strop=True).returncode:
            raise _chyba("objekty", "Balík ponuky je poškodený alebo obsahuje nedovolené objekty.")
        if riadok(docasny, "cat-file", "-t", zap) != "commit":
            raise _chyba("zapis", "Ponuka neukazuje na zápis.")
        uzol = _over_zapis(docasny, zap, zaklad, uzol, kontrola)
        subory = over_zmeny(docasny, zaklad, zap, kontrola)
        odtlacok, ref = _odtlacok_zmeny(docasny, zaklad, zap), f"refs/ponuky/{sha256}"
        git(docasny, "update-ref", "refs/heads/ponuka", zap)
        git(karantena, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(docasny), f"+refs/heads/ponuka:{ref}",
             nastavenie=("protocol.file.allow=always",))
        return Prijata(zap, subory, odtlacok, ref, uzol)
    finally:
        shutil.rmtree(docasny, onerror=_odomkni)


def _odomkni(funkcia, cesta, _):
    """Súbory balíkov sú v Gite len na čítanie, Windows by ich nezmazal."""
    os.chmod(cesta, 0o700)
    funkcia(cesta)
