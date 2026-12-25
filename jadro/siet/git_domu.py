"""Git domu a jeho zrkadlá na GitHube, GitLabe, Codebergu alebo vlastnom serveri (docs/SIET.md, Git domu a jeho ponuka).

Dom má vlastný sklad na stroji mozog a funguje s ním aj bez internetu a bez účtu. Zrkadlo je dobrovoľná kópia, môže ich byť
viac a výpadok jedného nič nezdrží. Čo príde od hostiteľa, je len návrh: leží v karanténe, kým ho neschváli človek. Kto
ovládne účet na GitHube, do domu sa tým nedostane.

  zaloz, nastav_hlavnu, spoj      vetva `hlavna` z vydaní a vetva `domov` s doplnkami domácnosti v priečinku `doplnky/`
  zapis_doplnky                   čo v dome beží, to je aj vo vetve `domov`
  rozober_adresu, kluce_servera   pripojenie hostiteľa; v adrese nikdy nie je heslo a odtlačok servera potvrdí človek
  novy_kluc                       SSH kľúč len pre jeden sklad
  posli, stiahni, prijmi_navrh    von, do karantény a po súhlase do vetvy `domov`
  odober_navrh, ponechaj_dom      návrat prijatého návrhu a rozhodnutie, že platí stav domu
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

HLAVNA, DOMOV, DOPLNKY = "hlavna", "domov", "doplnky"
ZAKLAD = "refs/redimo/zaklad"           # hlavná verzia, z ktorej je program vo vetve `domov`; po návrate to z histórie nevidno
VETVA = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}(?:/[a-z0-9][a-z0-9_-]{0,40}){0,2}")
PRENOS_CAS = 900
ZNOVA_PO, ZNOVA_NAJVIAC = 15 * 60, 24 * 3600
MAX_HISTORIA = 2000                     # nových zápisov naraz z jednej vetvy u hostiteľa
SPRAVA = "správa zápisu"                # takto sa kontrole volá text zápisu, súbory majú svoju cestu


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


def _ref(sklad, ref: str, **kw):
    return git(sklad, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}", over=False, **kw).stdout.decode().strip() or None


def zaklad(domov):
    """Hlavná verzia, z ktorej vychádza program vo vetve domácnosti. None, kým dom žiadnu nemal."""
    if z := _ref(domov, ZAKLAD):
        return z
    d, h = hlava(domov, DOMOV), hlava(domov, HLAVNA)
    return git(domov, "merge-base", d, h, over=False).stdout.decode().strip() or None if d and h else None


def posun_hlavnu(domov, zapis: str) -> None:
    """Nová hlavná verzia z overeného vydania, jej objekty už v sklade sú. Vetvu domácnosti nemení."""
    stara = hlava(domov, HLAVNA)
    if stara and not _predok(domov, stara, zapis):
        raise _chyba("hlavna", "Nová hlavná verzia nenadväzuje na tú, ktorú dom má. Nič sa nezmenilo.")
    _posun(domov, HLAVNA, zapis, stara)
    if not hlava(domov, DOMOV):
        _posun(domov, DOMOV, zapis, None)
        git(domov, "update-ref", ZAKLAD, zapis)


def nastav_hlavnu(domov, zapis: str) -> None:
    """Hlavná verzia, ktorá v dome naozaj beží. Aktualizácia sa vie aj vrátiť, preto smie ísť na predošlú. Na cudziu nikdy."""
    stara = hlava(domov, HLAVNA)
    if stara and stara != zapis and _predok(domov, zapis, stara):
        _posun(domov, HLAVNA, zapis, stara)
    else:
        posun_hlavnu(domov, zapis)


def strom_s(sklad, strom, meno: str, obsah, **kw) -> str:
    """Strom, v ktorom je položka `meno` priečinok `obsah`. None ju vynechá, `strom` None začne prázdnym."""
    polozky = [p for p in git(sklad, "ls-tree", "-z", strom, **kw).split(b"\0")
               if p and p.split(b"\t", 1)[1] != meno.encode("utf-8")] if strom else []
    if obsah:
        polozky.append(f"040000 tree {obsah}\t{meno}".encode("utf-8"))
    return riadok(sklad, "mktree", "-z", vstup=b"".join(p + b"\0" for p in polozky), **kw)


def podstrom(sklad, zapis: str, meno: str = DOPLNKY, **kw):
    return git(sklad, "rev-parse", "-q", "--verify", f"{zapis}:{meno}", over=False, **kw).stdout.decode().strip() or None


def spoj_stromy(sklad, moj: str, ich: str, od=None, **kw) -> tuple:
    """(výsledný strom, súbory, ktoré sa bijú). `od` je základ, keď ho Git z histórie nespozná správne."""
    r = git(sklad, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", *([f"--merge-base={od}"] if od else []), moj, ich,
            over=False, nastavenie=("merge.renames=false",), **kw)
    casti = r.stdout.decode("utf-8", "replace").split("\0")
    if r.returncode not in (0, 1) or not po.ZAPIS.fullmatch(casti[0]):              # pri spore vypíše aj strom, pri chybe nič
        raise _chyba("spojenie", "Vetvy sa nedajú spojiť. Vetva domácnosti ostala, ako bola.")
    return casti[0], sorted({c for c in casti[1:] if c}) if r.returncode else []


def ocakavany(sklad, moja: str, nova: str, hlavna, **kw) -> str:
    """S čím sa zmena od hostiteľa porovnáva. Keď v nej niekto spojil novú hlavnú verziu s vetvou domácnosti, súbory z vydania nie
    sú jeho zmena. Vráti zápis alebo strom."""
    if not hlavna or not _predok(sklad, hlavna, nova, **kw) or _predok(sklad, hlavna, moja, **kw):
        return moja
    return spoj_stromy(sklad, moja, hlavna, **kw)[0]


def _zapis_strom(domov, strom: str, rodicia: list, sprava: str, teraz: int) -> str:
    """Nový zápis domu na konci vetvy `domov`, prvý z rodičov je jej doterajší koniec."""
    novy = riadok(domov, "commit-tree", strom, *(x for r in rodicia if r for x in ("-p", r)), vstup=(sprava + "\n").encode("utf-8"),
                  prostredie=_podpis_domu(teraz))
    _posun(domov, DOMOV, novy, rodicia[0])
    return novy


def _pripoj(domov, zapis: str, sprava: str, teraz: int) -> list:
    """Spojí `zapis` do vetvy domácnosti. Vráti súbory, ktoré sa bijú; vtedy sa nič nezmení."""
    d = hlava(domov, DOMOV)
    if _predok(domov, zapis, d):
        return []
    if _predok(domov, d, zapis):
        _posun(domov, DOMOV, zapis, d)
        return []
    strom, bije = spoj_stromy(domov, d, zapis)
    if not bije:
        _zapis_strom(domov, strom, [d, zapis], sprava, teraz)
    return bije


def _podpis_domu(teraz: int) -> dict:
    return {f"GIT_{k}_{p}": h for k in ("AUTHOR", "COMMITTER")
            for p, h in (("NAME", "Redimo Domov"), ("EMAIL", po.mail("domov")), ("DATE", f"{teraz} +0000"))}


def spoj(domov, teraz: int) -> list:
    """Po aktualizácii aj po návrate dá do vetvy domácnosti hlavnú verziu, ktorá beží. Zmeny domácnosti ostanú. Čo sa bije, vráti
    a nezmení nič; vyrieši to agent a schváli človek."""
    nova, d, od = hlava(domov, HLAVNA), hlava(domov, DOMOV), zaklad(domov)
    if od == nova:
        return []
    if od is None:                      # doplnky tu boli skôr než prvé vydanie
        strom, bije = strom_s(domov, nova, DOPLNKY, podstrom(domov, d)), []
    else:
        strom, bije = spoj_stromy(domov, d, nova, od)
    if bije:
        return bije
    if _predok(domov, d, nova):
        _posun(domov, DOMOV, nova, d)
    else:
        _zapis_strom(domov, strom, [d, None if _predok(domov, nova, d) else nova], "Spojenie s hlavnou verziou, ktorá v dome beží", teraz)
    git(domov, "update-ref", ZAKLAD, nova)
    return []


def zapis_doplnky(domov, doplnky, teraz: int) -> bool:
    """Priečinok `doplnky/` vo vetve domácnosti bude presne strom `doplnky` (None žiadny). Vráti, či sa niečo zmenilo."""
    d = hlava(domov, DOMOV)
    if doplnky == (podstrom(domov, d) if d else None):
        return False
    _zapis_strom(domov, strom_s(domov, d, DOPLNKY, doplnky), [d], "Doplnky domácnosti", teraz)
    return True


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


@contextlib.contextmanager
def _bez_ponuky():
    """Časový strop Gitu hovorí o ponuke, tu však mlčí hostiteľ."""
    try:
        yield
    except ChybaSiete as e:
        raise (_chyba("neozyva_sa", "Hostiteľ neodpovedal včas, skúsi sa neskôr.") if e.dovod == "cas" else e) from None


def _spojenie(sklad, z: Zrkadlo, tajne, docasne, *prikaz, strop=False):
    """Jeden príkaz Gitu s hostiteľom. Jeho vlastné hlásenie sa ďalej nepúšťa, mohlo by niesť čokoľvek."""
    a = rozober_adresu(z.adresa)
    with _priecinok(docasne) as d, _bez_ponuky():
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


def _over_historiu(sklad, nova: str, zname, tajomstva, **kw) -> None:
    """Tajomstvo zastaví aj vtedy, keď ho novší zápis už zmazal: v histórii u hostiteľa by ostalo. Históriu mohol napísať aj niekto
    cudzí, preto sa najprv spočíta a do pamäte ide po kúskoch."""
    vynechaj = [x for x in (*zname, hlava(sklad, HLAVNA, **kw)) if x]
    if int(riadok(sklad, "rev-list", "--count", nova, "--not", *vynechaj, **kw)) > MAX_HISTORIA:
        raise _chyba("velkost", f"Vo vetve je naraz viac než {MAX_HISTORIA} nových zápisov. Neposlalo sa nič.")
    for z in riadok(sklad, "rev-list", nova, "--not", *vynechaj, **kw).split():
        po.over_hlavicku(sklad, z, **kw)
        if tajomstva(SPRAVA, git(sklad, "log", "-1", "--format=%B", z, **kw)):
            raise _chyba("tajomstvo", f"V správe zápisu {z[:10]} je tajomstvo. Neposlalo sa nič.")
    for davka in _davky(sklad, nova, vynechaj, **kw):
        data, od = git(sklad, "cat-file", "--batch", vstup="".join(o + "\n" for o, _ in davka).encode(), **kw), 0
        for _, cesta in davka:
            koniec = data.index(b"\n", od)
            velkost = int(data[od:koniec].split(b" ")[2])
            obsah, od = data[koniec + 1:koniec + 1 + velkost], koniec + 2 + velkost
            if tajomstva(cesta, obsah):
                raise _chyba("tajomstvo", f"V súbore {po.PREZRADI.sub('?', cesta)} je alebo bolo tajomstvo. Neposlalo sa nič, "
                                          "patrí do trezora.")


def _davky(sklad, nova: str, vynechaj: list, **kw):
    """Súbory z nových zápisov [(objekt, cesta)] po dávkach, ktoré sa zmestia do pamäte."""
    vypis = git(sklad, "rev-list", "--objects", nova, "--not", *vynechaj, **kw).decode("utf-8", "replace")
    objekty = [r.split(" ", 1) for r in vypis.split("\n") if " " in r]
    popis = git(sklad, "cat-file", "--batch-check", vstup="".join(o + "\n" for o, _ in objekty).encode(), **kw).split(b"\n")
    davka, spolu = [], 0
    for (objekt, cesta), r in zip(objekty, popis):
        _, druh, velkost = r.split(b" ")
        if druh != b"blob":
            continue
        if int(velkost) > po.MAX_ROZBALENE:
            raise _chyba("velkost", f"Súbor {po.PREZRADI.sub('?', cesta)} má v histórii viac než 16 MiB. Neposlalo sa nič.")
        if davka and (len(davka) == 500 or spolu + int(velkost) > po.MAX_ROZBALENE):
            yield davka
            davka, spolu = [], 0
        davka.append((objekt, cesta))
        spolu += int(velkost)
    if davka:
        yield davka


def posli(domov, z: Zrkadlo, tajne, tajomstva, docasne, *, znova: bool = False) -> Zrkadlo:
    """Pošle vetvy `hlavna` a `domov`. Nikdy nič neprepíše. `tajomstva(cesta, obsah)` vráti nálezy. Pri `znova` sa spýta hostiteľa,
    aj keď má podľa domu všetko: sklad tam mohol niekto zmazať a založiť nanovo."""
    vetvy = {v: h for v in (HLAVNA, DOMOV) if (h := hlava(domov, v)) and (znova or z.poslane.get(v) != h)}
    if not vetvy:
        return replace(z, pokusov=0, dalsi=0, chyba="")
    if DOMOV in vetvy:
        _over_historiu(domov, vetvy[DOMOV], (z.poslane.get(DOMOV),), tajomstva)
    von = _spojenie(domov, z, tajne, docasne, "push", "--porcelain", None, *(f"{h}:refs/heads/{v}" for v, h in vetvy.items()))
    odmietol = {v: m[1] for v in vetvy if (m := re.search(rf"^!\t[^\t]*refs/heads/{v}\t\[(remote )?", von, re.M))}
    if zakazal := [v for v, sam in odmietol.items() if sam]:
        chyba = _chyba("odmietol", f"Hostiteľ nedovolil zmeniť vetvu {', '.join(zakazal)}. Skontrolujte, či ju nemá zamknutú a či "
                                   "prístup smie zapisovať.")
        chyba.zrkadlo = replace(z, poslane={**z.poslane, **{v: h for v, h in vetvy.items() if v not in odmietol}})
        raise chyba
    # Kópia hlavnej verzie je u hostiteľa po návrate na staršiu novšia než v dome. Nechá sa tak, ďalšie vydanie ju posunie.
    z = replace(z, poslane={**z.poslane, **{v: h for v, h in vetvy.items() if v == HLAVNA or v not in odmietol}})
    if DOMOV in odmietol:
        raise Rozislo(z, [DOMOV])
    return replace(z, pokusov=0, dalsi=0, chyba="")


class Rozislo(ChybaSiete):
    """Hostiteľ má vo vetve niečo, čo dom nemá. `zrkadlo` nesie, čo sa napriek tomu poslalo."""

    def __init__(self, zrkadlo: Zrkadlo, vetvy: list):
        super().__init__("rozislo", f"U hostiteľa je vo vetve {', '.join(vetvy)} zmena, ktorú dom nemá. Najprv ju stiahnite.")
        self.zrkadlo = zrkadlo


def vidi_dom(domov) -> dict:
    """Prostredie Gitu, v ktorom karanténa na porovnanie vidí aj objekty domu. Zapisuje sa vždy len do nej."""
    return {"GIT_ALTERNATE_OBJECT_DIRECTORIES": (Path(domov).resolve() / "objects").as_posix()}


def stiahni(domov, karantena, z: Zrkadlo, tajne, kontrola, docasne, *, vetva: str = DOMOV, tajomstva=None):
    """Návrh z toho, čo u hostiteľa pribudlo, alebo None. Do domu sa nedostane nič, kým človek nepovie áno. `kontrola` platí pre
    výsledok, `tajomstva` pre celú históriu, tá po súhlase odíde aj na ostatné zrkadlá. Návrh bez súborov má nové zápisy, ktoré
    spolu nič nemenia."""
    if not VETVA.fullmatch(vetva) or not VETVA.fullmatch(z.meno):
        raise _chyba("vetva", "Názov vetvy smie mať malé písmená bez diakritiky, číslice, pomlčku a podčiarkovník.")
    ref = f"refs/heads/{z.meno}/{vetva}"
    _spojenie(karantena, z, tajne, docasne, "fetch", "-q", "--no-tags", "--no-write-fetch-head", None,
              f"+refs/heads/{vetva}:{ref}", strop=True)
    nova, moja = hlava(karantena, f"{z.meno}/{vetva}"), hlava(domov, DOMOV)
    vidi = vidi_dom(domov)
    if (poslana := z.poslane.get(vetva)) and not _predok(karantena, poslana, nova, prostredie=vidi):
        raise _chyba("prepisana", "História vetvy u hostiteľa bola prepísaná. Neprijalo sa nič, zistite, kto to spravil.")
    od = git(karantena, "merge-base", moja, nova, over=False, prostredie=vidi).stdout.decode().strip()
    if not od:
        raise _chyba("cudzia", "Vetva u hostiteľa nemá s vaším domom spoločný začiatok.")
    if od == nova:
        return None
    try:
        voci = ocakavany(karantena, od, nova, hlava(domov, HLAVNA), prostredie=vidi, strop=True)
        subory = po.over_zmeny(karantena, voci, nova, kontrola, prostredie=vidi, strop=True)
    except ChybaSiete as e:
        if e.dovod != "prazdna":
            raise
        subory = ()
    _over_historiu(karantena, nova, (moja, hlava(domov, HLAVNA)), tajomstva or kontrola, prostredie=vidi, strop=True)
    return Navrh(z.meno, vetva, od, nova, subory)


def _prenes(domov, karantena, zapis: str) -> None:
    """Presne tento zápis z karantény, aj keby hostiteľ medzitým ukazoval iný."""
    ref = f"refs/navrhy/{zapis}"
    if git(karantena, "cat-file", "-e", f"{zapis}^{{commit}}", over=False).returncode:
        raise _chyba("nemam", "Schválený zápis už v karanténe nie je. Stiahnite vetvu od hostiteľa znova.")
    git(karantena, "update-ref", ref, zapis)
    git(domov, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(Path(karantena).resolve()), f"+{ref}:{ref}",
        nastavenie=("protocol.file.allow=always",))


def prijmi_navrh(domov, karantena, n: Navrh, teraz: int) -> list:
    """Po súhlase človeka. Prijme presne schválený zápis. Vráti, čo sa bije."""
    _prenes(domov, karantena, n.hlava)
    return _pripoj(domov, n.hlava, f"Prijatý návrh z vetvy {n.vetva}", teraz)


def prijmi_do_domu(domov, karantena, zapis: str, vetva: str, doplnky, teraz: int) -> list:
    """Ako `prijmi_navrh`, ale `doplnky/` budú presne to, čo po schválení v dome beží. Vždy vznikne vlastný zápis, aby sa dal odobrať."""
    d = hlava(domov, DOMOV)
    if _predok(domov, zapis, d):
        return []
    _prenes(domov, karantena, zapis)
    strom, bije = spoj_stromy(domov, d, zapis)
    if bije := [b for b in bije if not b.startswith(DOPLNKY + "/")]:
        return bije
    _zapis_strom(domov, strom_s(domov, strom, DOPLNKY, doplnky), [d, zapis], f"Prijatý návrh z vetvy {vetva}", teraz)
    nova = hlava(domov, HLAVNA)
    if nova and _predok(domov, nova, zapis) and not _predok(domov, nova, d):        # hlavnú verziu s vetvou domu spojil autor návrhu
        git(domov, "update-ref", ZAKLAD, nova)
    return []


def odober_navrh(domov, zapis: str, teraz: int) -> list:
    """Vráti program vo vetve domácnosti pred prijatý návrh, históriu nemaže. O doplnky sa stará dom. Vráti, čo sa bije."""
    znacka = f"refs/redimo/vratene/{zapis}"
    if _ref(domov, znacka):
        return []
    zapisy = [r.split() for r in riadok(domov, "rev-list", "--first-parent", "--parents", f"refs/heads/{DOMOV}").split("\n")]
    spojenie = next((r for r in zapisy if zapis in r[2:]), None)
    if spojenie is None:
        return []
    d = hlava(domov, DOMOV)
    strom, bije = spoj_stromy(domov, d, spojenie[1], spojenie[0])
    if bije := [b for b in bije if not b.startswith(DOPLNKY + "/")]:
        return bije
    strom = strom_s(domov, strom, DOPLNKY, podstrom(domov, d))
    if strom != riadok(domov, "rev-parse", f"{d}^{{tree}}"):
        _zapis_strom(domov, strom, [d], "Návrat prijatého návrhu", teraz)
    git(domov, "update-ref", znacka, zapis)
    return []


def ponechaj_dom(domov, karantena, zapis: str, teraz: int) -> None:
    """Človek rozhodol, že platí stav domu. Zmena od hostiteľa ostane v histórii, obsah vetvy sa nezmení a dá sa znova posielať."""
    d = hlava(domov, DOMOV)
    if not _predok(domov, zapis, d):
        _prenes(domov, karantena, zapis)
        _zapis_strom(domov, f"{d}^{{tree}}", [d, zapis], "Platí stav domu", teraz)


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
