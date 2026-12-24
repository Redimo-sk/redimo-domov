"""Git domu a jeho zrkadlá na GitHube, GitLabe, Codebergu alebo vlastnom serveri (docs/SIET.md, Git domu a jeho ponuka).

Dom má vlastný sklad na stroji mozog a funguje s ním aj bez internetu a bez účtu. Zrkadlo je dobrovoľná kópia, môže ich byť
viac a výpadok jedného nič nezdrží. Čo príde od hostiteľa, je len návrh: leží v karanténe, kým ho neschváli človek. Kto
ovládne účet na GitHube, do domu sa tým nedostane.

  zaloz, posun_hlavnu, spoj       vetva `hlavna` z vydaní a vetva `domov` s doplnkami domácnosti
  rozober_adresu, kluce_servera   pripojenie hostiteľa; v adrese nikdy nie je heslo a odtlačok servera potvrdí človek
  novy_kluc                       SSH kľúč len pre jeden sklad
  posli, stiahni, prijmi_navrh    von, do karantény a po súhlase do vetvy `domov`
  dobehni                         čo sa nepodarilo poslať, skúsi sa znova neskôr

`tajne(meno)` vydá token alebo súkromný kľúč z trezora. Do príkazu, prostredia, adresy ani hlásenia sa nedostane, len do súboru
v priečinku `docasne`. Ten je v dome vždy v /run, teda v pamäti, preto nemá predvolenú hodnotu.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import os
import re
import shlex
import subprocess
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import ponuka as po
from .ponuka import git, riadok
from .zapis import ChybaSiete

HLAVNA, DOMOV = "hlavna", "domov"
VETVA = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}(?:/[a-z0-9][a-z0-9_-]{0,40}){0,2}")
PRENOS_CAS = 900
ZNOVA_PO, ZNOVA_NAJVIAC = 15 * 60, 24 * 3600


@dataclass(frozen=True)
class Adresa:
    druh: str               # https alebo ssh
    text: str
    host: str
    port: int


@dataclass(frozen=True)
class Zrkadlo:
    meno: str
    adresa: str
    server: str = ""        # riadky known_hosts, ktoré potvrdil človek; len pre ssh
    samo: bool = False      # posielať po každej zmene
    poslane: dict = field(default_factory=dict)         # vetva: zápis, ktorý hostiteľ naposledy prijal
    pokusov: int = 0
    dalsi: int = 0          # sekundy, kedy skúsiť znova
    chyba: str = ""


@dataclass(frozen=True)
class Navrh:
    zrkadlo: str
    vetva: str
    zaklad: str
    hlava: str              # človek schvaľuje presne tento zápis
    subory: tuple


def _chyba(dovod, text):
    return ChybaSiete(dovod, text)


# --- domáci sklad ----------------------------------------------------------------------------------------------------


def zaloz(cesta) -> None:
    Path(cesta).mkdir(parents=True, exist_ok=True)
    git(cesta, "init", "-q", "--bare", "--template=")


def hlava(sklad, vetva: str, **kw):
    return git(sklad, "rev-parse", "-q", "--verify", f"refs/heads/{vetva}^{{commit}}", over=False, **kw).stdout.decode().strip() or None


def _predok(sklad, starsi: str, novsi: str, **kw) -> bool:
    return git(sklad, "merge-base", "--is-ancestor", starsi, novsi, over=False, **kw).returncode == 0


def _posun(sklad, vetva: str, novy: str, stary) -> None:
    git(sklad, "update-ref", f"refs/heads/{vetva}", novy, stary or "0" * 40)       # keď ju medzitým posunul iný, zlyhá


def posun_hlavnu(domov, zapis: str) -> None:
    """Nová hlavná verzia z overeného vydania, jej objekty už v sklade sú. Vetvu domácnosti nemení."""
    stara = hlava(domov, HLAVNA)
    if stara and not _predok(domov, stara, zapis):
        raise _chyba("hlavna", "Nová hlavná verzia nenadväzuje na tú, ktorú dom má. Nič sa nezmenilo.")
    _posun(domov, HLAVNA, zapis, stara)
    if not hlava(domov, DOMOV):
        _posun(domov, DOMOV, zapis, None)


def _pripoj(domov, zapis: str, sprava: str, kto: dict) -> list:
    """Spojí `zapis` do vetvy domácnosti. Vráti súbory, ktoré sa bijú; vtedy sa nič nezmení."""
    d = hlava(domov, DOMOV)
    if _predok(domov, zapis, d):
        return []
    if _predok(domov, d, zapis):
        _posun(domov, DOMOV, zapis, d)
        return []
    r = git(domov, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", d, zapis, over=False)
    casti = r.stdout.decode("utf-8", "replace").split("\0")
    if r.returncode == 1:
        return sorted({c for c in casti[1:] if c})
    if r.returncode:
        raise _chyba("spojenie", "Vetvy sa nedajú spojiť. Vetva domácnosti ostala, ako bola.")
    _posun(domov, DOMOV, riadok(domov, "commit-tree", casti[0], "-p", d, "-p", zapis, vstup=(sprava + "\n").encode(), prostredie=kto), d)
    return []


def _podpis_domu(teraz: int) -> dict:
    return {f"GIT_{k}_{p}": h for k in ("AUTHOR", "COMMITTER")
            for p, h in (("NAME", "Redimo Domov"), ("EMAIL", po.mail("domov")), ("DATE", f"{teraz} +0000"))}


def spoj(domov, teraz: int) -> list:
    """Po aktualizácii pridá hlavnú verziu do vetvy domácnosti. Čo sa bije, vyrieši agent a schváli človek."""
    return _pripoj(domov, hlava(domov, HLAVNA), "Spojenie s novou hlavnou verziou", _podpis_domu(teraz))


# --- hostiteľ -----------------------------------------------------------------------------------------------------------


_MENO, _HOST = r"(?P<meno>[A-Za-z0-9][A-Za-z0-9._-]{0,63})", r"(?P<host>[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?)"
_PORT, _CESTA = r"(?::(?P<port>[0-9]{1,5}))?", r"(?P<cesta>[A-Za-z0-9_~][A-Za-z0-9._~/-]{0,250})"
_HTTPS = re.compile(rf"https://(?:{_MENO}@)?{_HOST}{_PORT}/{_CESTA}")
_SSH = re.compile(rf"ssh://{_MENO}@{_HOST}{_PORT}/{_CESTA}")
_SCP = re.compile(rf"{_MENO}@{_HOST}:{_CESTA}")


def rozober_adresu(text: str) -> Adresa:
    text = text.strip()
    pred = re.match(r"(?:[a-z+]+://)?([^/@]*)@", text)
    if pred and (":" in pred[1] or len(pred[1]) > 39 or re.match(r"gh[a-z]_|github_pat_|gl[a-z]+-", pred[1])):
        raise _chyba("heslo", "V adrese je heslo alebo token. Vložte ju bez neho, prístup sa zadá osobitne a uloží do trezora.")
    if s := _SCP.fullmatch(text):
        text = f"ssh://{s['meno']}@{s['host']}/{s['cesta']}"
    m = _HTTPS.fullmatch(text) or _SSH.fullmatch(text)
    if not m or ".." in text or "//" in m["cesta"] or int(m["port"] or 1) > 65535:
        raise _chyba("adresa", "Adresa musí začínať https:// alebo ssh:// a ukazovať na jeden sklad, "
                               "napríklad https://github.com/meno/domov.git.")
    druh = text.split(":")[0]
    return Adresa(druh, text, m["host"].lower(), int(m["port"] or (443 if druh == "https" else 22)))


def kluce_servera(a: Adresa) -> list:
    """[(druh, odtlačok, riadok pre known_hosts)]. Odtlačok porovná človek s tým, ktorý hostiteľ zverejňuje."""
    r = subprocess.run(["ssh-keyscan", "-T", "15", "-p", str(a.port), a.host], capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    return odtlacky(r.stdout.decode("ascii", "replace"))


def odtlacky(text: str) -> list:
    von = []
    for r in text.splitlines():
        if (m := re.fullmatch(r"(\S+) ((?:ssh|ecdsa)-[a-z0-9-]+) ([A-Za-z0-9+/]+={0,2})", r.strip())) and not r.startswith("#"):
            odtlacok = base64.b64encode(hashlib.sha256(base64.b64decode(m[3])).digest()).decode().rstrip("=")
            von.append((m[2], f"SHA256:{odtlacok}", r.strip()))
    if not von:
        raise _chyba("server", "Server sa neozval, jeho odtlačok sa nedá zistiť. Skontrolujte adresu a skúste znova.")
    return sorted(von, key=lambda x: x[0] != "ssh-ed25519")


def novy_kluc(docasne) -> tuple:
    """(súkromný do trezora, verejný pre hostiteľa). Na disku neostane nič."""
    with _priecinok(docasne) as d:
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "redimo-domov", "-f", str(d / "k")], check=True,
                       capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        return (d / "k").read_bytes(), (d / "k.pub").read_text(encoding="ascii").strip()


@contextlib.contextmanager
def _priecinok(kde):
    """Priečinok len pre toto jedno spojenie."""
    with tempfile.TemporaryDirectory(prefix="zrkadlo-", dir=kde) as d:
        yield Path(d)


def _tajny_subor(cesta: Path, obsah, prava=0o600) -> None:
    fd = os.open(cesta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, prava)
    with os.fdopen(fd, "wb") as f:
        f.write(obsah if isinstance(obsah, bytes) else obsah.encode("utf-8"))


_ASKPASS = '#!/bin/sh\ncase "$1" in Username*) echo git ;; *) cat "${0%/*}/tajne" ;; esac\n'


def _pristup(d: Path, a: Adresa, z: Zrkadlo, tajne) -> dict:
    if a.druh == "https":
        _tajny_subor(d / "tajne", tajne(z.meno))
        _tajny_subor(d / "askpass", _ASKPASS, 0o700)
        return {"GIT_ASKPASS": str(d / "askpass")}
    if a.druh != "ssh":
        return {}
    if not z.server:
        raise _chyba("server", "Odtlačok servera ešte nikto nepotvrdil.")
    _tajny_subor(d / "tajne", tajne(z.meno))
    _tajny_subor(d / "server", z.server + "\n")
    volby = ("IdentitiesOnly=yes", "BatchMode=yes", "StrictHostKeyChecking=yes", f"UserKnownHostsFile={d / 'server'}",
             "GlobalKnownHostsFile=/dev/null", "ClearAllForwardings=yes", "ForwardAgent=no", "ConnectTimeout=20", "ServerAliveInterval=20")
    return {"GIT_SSH_COMMAND": shlex.join(["ssh", "-F", "none", "-i", str(d / "tajne"), *(x for v in volby for x in ("-o", v))]),
            "GIT_SSH_VARIANT": "ssh"}


_HLASENIA = (
    (r"authentication failed|permission denied|could not read (username|password)|access denied|\b40[13]\b", "pristup",
     "Hostiteľ odmietol prístup. Skontrolujte, či kľúč alebo token platí a smie zapisovať."),
    (r"host key verification failed|identification has changed", "server",
     "Server sa preukázal iným kľúčom, než ste potvrdili. Nič sa neposlalo, overte to u hostiteľa."),
    (r"not found|does not exist|does not appear to be a git repository", "nie_je",
     "Taký sklad u hostiteľa nie je, alebo k nemu kľúč nemá prístup."),
    (r"couldn't find remote ref", "vetva", "Taká vetva u hostiteľa nie je."),
    (r"certificate", "certifikat", "Hostiteľ sa nepreukázal platným certifikátom. Nič sa neposlalo."),
    (r"redirect|returned error: 30[1278]", "presmerovanie", "Hostiteľ odkazuje na inú adresu. Pripojte sklad znova s novou."),
    (r"fsck|unpack|index-pack|bad object|file size limit", "objekty",
     "Hostiteľ poslal poškodené alebo priveľké údaje, neprijalo sa nič."))


def _spojenie(sklad, z: Zrkadlo, tajne, docasne, *prikaz, strop=False):
    """Jeden príkaz Gitu s hostiteľom. Jeho vlastné hlásenie sa ďalej nepúšťa, mohlo by niesť čokoľvek."""
    a = rozober_adresu(z.adresa)
    with _priecinok(docasne) as d:
        r = git(sklad, *(a.text if x is None else x for x in prikaz), prostredie=_pristup(d, a, z, tajne), over=False, strop=strop,
                cas=PRENOS_CAS, nastavenie=(
                    f"protocol.{a.druh}.allow=always", "credential.helper=", "http.followRedirects=false", "http.sslVerify=true",
                    "http.lowSpeedLimit=500", "http.lowSpeedTime=60", "fetch.recurseSubmodules=no", "push.recurseSubmodules=no"))
    if r.returncode and not (prikaz[0] == "push" and b"\n!" in b"\n" + r.stdout):
        text = r.stderr.decode("utf-8", "replace").lower()
        dovod, veta = next(((d, v) for vzor, d, v in _HLASENIA if re.search(vzor, text)),
                           ("neozyva_sa", "Hostiteľ sa neozýva, skúsi sa neskôr."))
        raise _chyba(dovod, veta)
    return r.stdout.decode("utf-8", "replace")


# --- von a späť ------------------------------------------------------------------------------------------------------------


def _over_historiu(domov, nova: str, zname, tajomstva) -> None:
    """Tajomstvo zastaví aj vtedy, keď ho novší zápis už zmazal: v histórii u hostiteľa by ostalo."""
    vynechaj = [x for x in (*zname, hlava(domov, HLAVNA)) if x]
    zapisy = riadok(domov, "rev-list", nova, "--not", *vynechaj).split()
    for z in zapisy:
        if tajomstva("správa zápisu", git(domov, "log", "-1", "--format=%B", z)):
            raise _chyba("tajomstvo", f"V správe zápisu {z[:10]} je tajomstvo. Neposlalo sa nič.")
    objekty = [r.split(" ", 1) for r in riadok(domov, "rev-list", "--objects", nova, "--not", *vynechaj).splitlines() if " " in r]
    for i in range(0, len(objekty), 500):
        davka, data = objekty[i:i + 500], b""
        data = git(domov, "cat-file", "--batch", vstup="".join(o + "\n" for o, _ in davka).encode())
        od = 0
        for objekt, cesta in davka:
            koniec = data.index(b"\n", od)
            _, druh, velkost = data[od:koniec].split(b" ")
            obsah, od = data[koniec + 1:koniec + 1 + int(velkost)], koniec + 2 + int(velkost)
            if druh == b"blob" and tajomstva(cesta, obsah):
                raise _chyba("tajomstvo", f"V súbore {cesta} je alebo bolo tajomstvo. Neposlalo sa nič, patrí do trezora.")


def posli(domov, z: Zrkadlo, tajne, tajomstva, docasne) -> Zrkadlo:
    """Pošle vetvy `hlavna` a `domov`. Nikdy nič neprepíše. `tajomstva(cesta, obsah)` vráti nálezy."""
    vetvy = {v: h for v in (HLAVNA, DOMOV) if (h := hlava(domov, v)) and z.poslane.get(v) != h}
    if not vetvy:
        return replace(z, pokusov=0, dalsi=0, chyba="")
    if DOMOV in vetvy:
        _over_historiu(domov, vetvy[DOMOV], (z.poslane.get(DOMOV),), tajomstva)
    von = _spojenie(domov, z, tajne, docasne, "push", "--porcelain", None, *(f"{h}:refs/heads/{v}" for v, h in vetvy.items()))
    odmietol = [v for v in vetvy if re.search(rf"^!\t[^\t]*refs/heads/{v}\t", von, re.M)]
    z = replace(z, poslane={**z.poslane, **{v: h for v, h in vetvy.items() if v not in odmietol}})
    if odmietol:
        raise Rozislo(z, odmietol)
    return replace(z, pokusov=0, dalsi=0, chyba="")


class Rozislo(ChybaSiete):
    """Hostiteľ má vo vetve niečo, čo dom nemá. `zrkadlo` nesie, čo sa napriek tomu poslalo."""

    def __init__(self, zrkadlo: Zrkadlo, vetvy: list):
        super().__init__("rozislo", f"U hostiteľa je vo vetve {', '.join(vetvy)} zmena, ktorú dom nemá. Najprv ju stiahnite.")
        self.zrkadlo = zrkadlo


def stiahni(domov, karantena, z: Zrkadlo, tajne, kontrola, docasne, *, vetva: str = DOMOV):
    """Návrh z toho, čo u hostiteľa pribudlo, alebo None. Do domu sa nedostane nič, kým človek nepovie áno."""
    if not VETVA.fullmatch(vetva) or not VETVA.fullmatch(z.meno):
        raise _chyba("vetva", "Názov vetvy smie mať malé písmená bez diakritiky, číslice, pomlčku a podčiarkovník.")
    ref = f"refs/heads/{z.meno}/{vetva}"
    _spojenie(karantena, z, tajne, docasne, "fetch", "-q", "--no-tags", "--no-write-fetch-head", None,
               f"+refs/heads/{vetva}:{ref}", strop=True)
    nova, moja = hlava(karantena, f"{z.meno}/{vetva}"), hlava(domov, DOMOV)
    vidi = {"GIT_ALTERNATE_OBJECT_DIRECTORIES": (Path(domov).resolve() / "objects").as_posix()}        # len na porovnanie
    if (poslana := z.poslane.get(vetva)) and not _predok(karantena, poslana, nova, prostredie=vidi):
        raise _chyba("prepisana", "História vetvy u hostiteľa bola prepísaná. Neprijalo sa nič, zistite, kto to spravil.")
    zaklad = git(karantena, "merge-base", moja, nova, over=False, prostredie=vidi).stdout.decode().strip()
    if not zaklad:
        raise _chyba("cudzia", "Vetva u hostiteľa nemá s vaším domom spoločný začiatok.")
    if zaklad == nova:
        return None
    return Navrh(z.meno, vetva, zaklad, nova, po.over_zmeny(karantena, zaklad, nova, kontrola, prostredie=vidi))


def prijmi_navrh(domov, karantena, n: Navrh, teraz: int) -> list:
    """Po súhlase človeka. Prijme presne schválený zápis, aj keby hostiteľ medzitým ukazoval iný. Vráti, čo sa bije."""
    ref = f"refs/navrhy/{n.hlava}"
    git(karantena, "update-ref", ref, n.hlava)
    git(domov, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(Path(karantena).resolve()), f"+{ref}:{ref}",
        nastavenie=("protocol.file.allow=always",))
    return _pripoj(domov, n.hlava, f"Prijatý návrh z vetvy {n.vetva}", _podpis_domu(teraz))


def dobehni(domov, zrkadla: list, tajne, tajomstva, teraz: int, docasne) -> tuple:
    """(zrkadlá, vety pre človeka). Každé zrkadlo je samo za seba. Hostiteľa, ktorý nejde, skúša čoraz zriedkavejšie."""
    von, vety = [], []
    for z in zrkadla:
        if z.samo and z.dalsi <= teraz:
            try:
                z = posli(domov, z, tajne, tajomstva, docasne)
            except ChybaSiete as e:
                z = getattr(e, "zrkadlo", z)
                if z.chyba != e.dovod:                  # rovnakú poruchu nehlási dookola
                    vety.append(f"Zrkadlo {z.meno}: {e}")
                z = replace(z, pokusov=z.pokusov + 1, dalsi=teraz + min(ZNOVA_NAJVIAC, ZNOVA_PO << min(z.pokusov, 10)), chyba=e.dovod)
        von.append(z)
    return von, vety
