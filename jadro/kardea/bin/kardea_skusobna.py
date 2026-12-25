#!/usr/bin/env python3
"""Skúšobňa cudzích zmien na stroji `agenti` (docs/SIET.md, Od vetiev k verzii).

Zmenu z iného domu treba pred použitím naozaj pustiť, hoci môže byť zlomyseľná. Beží preto bez siete, bez práv, s prázdnym
koreňom namiesto disku tohto stroja a so stropom pamäte, procesov, zápisu a času. Von sa dostane len niekoľko čísel.

  vyskusaj(karanténa, sha256, …)   výsledok ako pevné polia: `vysledok` je presla, nepresla, na_cloveka alebo nebezalo
  pripustna, testy_suboru          čo sa smie skúsiť samo a ktorými testami; neurčuje to ponuka
  prikaz, rozbor, posud            oddelený beh, prísne čítanie toho, čo vrátil, a čo z toho vyplýva
  spusti, prekazka                 vyskúša ponuku, len keď sa smie

Čo znamená `presla`: testy hlavnej verzie, ktoré k zmeneným súborom patria, prechádzajú aj s ponukou. Nepokazila teda známe
správanie. Zlý úmysel to nevylučuje. Každý súbor testov má síce vlastnú jednotku, takže cudzí kód neprepíše výsledok iného testu,
a kanárik (skúška, ktorá má vždy zlyhať) prezradí, kto výsledky mení plošne. V procese testu však beží aj cudzí kód a ten vie
oklamať samotný pytest. O úmysle preto rozhoduje posudok a zhoda viacerých nezávislých skúšobní (jadro/siet/lievik.py), nikdy nie
jediný výsledok. Hovorí to aj pole `vyznam`.

Predvolene je vypnutá. Skúša sa, len keď ju človek zapol, počítač domácnosti pred chvíľou potvrdil, že je doma pokoj (súbor
`povolenie`, obnovuje ho rd/skusobna.py), iná skúška nebeží a dnešný čas sa neminul. Keď to počas skúšky prestane platiť, hneď sa
zabije, nič po nej neostane a o ponuke to nehovorí nič.

  kardea_skusobna.py spusti <karanténa> <sha256>       jedna ponuka, aj na príkaz siete
  kardea_skusobna.py zapni | vypni | stav

Smie to len správca stroja, zapína človek cez `bin/domov skusobna zapni`. Na časovač čakajú ponuky, ktoré sú v karanténe
/var/lib/kardea-skusobna/karantena.git ako refs/ponuky/<sha256>. Výsledky vracia `stav` v poli `ponuky`, platia, keď už ponuka
nie je v poli `caka`.
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from contextlib import contextmanager
from fnmatch import fnmatchcase
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))
from siet.ponuka import ChybaSiete, git, over_zmeny, riadok  # noqa: E402

PRIECINOK = Path("/var/lib/kardea-skusobna")       # vidí ho len správca stroja, vypínač aj povolenie sú súbory v ňom
VNUTRI = Path(__file__).with_name("kardea_skusobna_vnutri.py")
VSETKY = "kardea-skusobna-*"                       # jednotky systemd, v ktorých beží cudzí kód
CAS, PAMAT, PROCESOV, MIESTO = 600, "1G", 96, "256M"
MAX_VYSTUP = 64 * 1024
MAX_TESTOV = 40                 # súborov s testami pre jednu ponuku
DENNE = 60 * 60                 # sekúnd skúšania za deň; začne sa len to, čo sa doň určite zmestí celé
PLATNOST = 60                   # sekúnd platí potvrdenie, že je doma pokoj
POKUSOV = 3                     # potom sa ponuka nechá iným domom

VYZNAM = {
    "presla": "Nepokazila známe správanie. Zlý úmysel to nevylučuje, o tom rozhoduje posudok a viac nezávislých skúšobní.",
    "nepresla": "Pokazila niečo, čo predtým fungovalo, alebo neprešli jej vlastné testy.",
    "na_cloveka": "Skúšobňa o nej rozhodnúť nevie, musí ju vidieť človek.",
    "nebezalo": "Skúška neprebehla, o ponuke to nehovorí nič.",
}

# Cudzí kód nesmie meniť to, čo ho kontroluje. Taká ponuka ide na človeka, nie do koša.
NA_CLOVEKA = ("conftest.py", "*/conftest.py", "pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg", "setup.py", "*.pth",
              "*sitecustomize.py", "*usercustomize.py", "nastroje/kontrola*", "nastroje/pre-receive", "*skusobna*")

_ODDELENIE = (
    "DynamicUser=yes", "PrivateNetwork=yes", "PrivateDevices=yes", "PrivateIPC=yes", "ProtectSystem=strict", "ProtectHome=yes",
    "ProtectProc=invisible", "ProcSubset=pid", "ProtectKernelTunables=yes", "ProtectKernelModules=yes", "ProtectKernelLogs=yes",
    "ProtectControlGroups=yes", "ProtectClock=yes", "ProtectHostname=yes", "NoNewPrivileges=yes", "CapabilityBoundingSet=",
    "RestrictNamespaces=yes", "RestrictAddressFamilies=AF_UNIX", "RestrictSUIDSGID=yes", "RestrictRealtime=yes", "LockPersonality=yes",
    "SystemCallArchitectures=native", "SystemCallFilter=@system-service", "SystemCallErrorNumber=EPERM", "KeyringMode=private", "UMask=0077",
    "MountAPIVFS=yes", "MemorySwapMax=0", "OOMPolicy=kill", "CPUQuota=100%", "CPUWeight=10", "IOWeight=10", "LimitCORE=0", "LimitNOFILE=1024",
    "WorkingDirectory=/vstup/strom", "InaccessiblePaths=/tmp /var/tmp")


def pripustna(zmeny) -> str:
    """Prázdny text, alebo dôvod, prečo ponuku najprv musí vidieť človek. `zmeny` sú ((A, M alebo D; cesta), …)."""
    for druh, cesta in zmeny:
        if any(fnmatchcase(cesta, v) for v in NA_CLOVEKA):
            return "meni_kontrolu"
        if druh != "A" and re.fullmatch(r"testy/.*", cesta):
            return "meni_testy"
        if "/" not in cesta and cesta.endswith(".py"):
            return "meni_kontrolu"              # súbor v koreni by mohol zatieniť knižnicu
    return ""


def testy_suboru(druh: str, cesta: str, testy) -> list:
    """Testy hlavnej verzie, ktoré patria k zmenenému súboru, podľa jeho mena. `testy` sú mená súborov v `testy/`. Nový súbor taký
    test mať nemôže. Len moduly a dokumenty majú spoločné, tie skúšajú všetko, čo v priečinku nájdu."""
    casti = cesta.split("/")
    if casti[:2] == ["jadro", "moduly"]:
        slova = {"moduly", *casti[2:-1]}
    elif cesta.endswith(".md"):
        slova = {"dokumenty"}
    else:
        slova = {re.sub(r"^(kardea_|k\d\d_)", "", casti[-1].split(".")[0])} if druh != "A" else set()
    return sorted(t for t in testy if re.fullmatch(r"test_\w+\.py", t)
                  and any(len(s) > 2 and re.search(rf"_{re.escape(s)}(_|$)", t[:-3]) for s in slova))


def prikaz(jednotka: str, koren: Path, vstup: Path, test: str, cas: int = CAS, pamat: str = PAMAT) -> list:
    """Beh jedného súboru testov s vlastným koreňom: z disku tohto stroja vidí len /usr na čítanie a vstup. Zapísať smie do /praca
    a /run, oboje je len jeho pamäť a zanikne s ním. Samotné `TemporaryFileSystem=/` nestačí, systemd ho potichu nepoužije
    (overené 24. 12. 2026)."""
    volby = (*_ODDELENIE, f"RootDirectory={koren.as_posix()}",
             f"BindReadOnlyPaths=/usr /etc/ld.so.cache {vstup.as_posix()}:/vstup",
             f"TemporaryFileSystem=/praca:size={MIESTO},nr_inodes=20000,mode=1777,nodev,nosuid /dev/shm:size=16M,mode=1777,nodev,nosuid",
             f"MemoryMax={pamat}", f"TasksMax={PROCESOV}", f"LimitFSIZE={MIESTO}", f"RuntimeMaxSec={cas}", "TimeoutStopSec=5")
    return ["systemd-run", "--quiet", "--pipe", "--wait", "--collect", f"--unit={jednotka}", "--setenv=HOME=/praca", "--setenv=TMPDIR=/praca",
            "--setenv=PYTHONDONTWRITEBYTECODE=1", *(x for v in volby for x in ("-p", v)),
            "/usr/bin/python3", "-I", "/vstup/vnutri.py", test]


def rozbor(vystup: bytes) -> tuple | None:
    """(prešlo, zlyhalo, preskočené, 1 keď kanárik zlyhal), alebo None. Verí sa len presnému tvaru."""
    try:
        h = json.loads(vystup.decode("ascii"))
    except (ValueError, UnicodeDecodeError, RecursionError):        # tisíce vnorených zátvoriek by inak zhodili tento program
        return None
    dobry = isinstance(h, list) and len(h) == 4 and all(type(x) is int and 0 <= x <= 100000 for x in h) and h[3] < 2
    return tuple(h) if dobry else None


def posud(zaklad: dict, ponuka: dict, vlastne, podla_suboru) -> tuple:
    """(výsledok, dôvod). `zaklad` a `ponuka` sú {súbor testov: výsledok z `rozbor`}, `podla_suboru` testy ku každému zmenenému.

    Čo prešlo na hlavnej verzii, musí prejsť aj s ponukou. Čo tu neprešlo ani predtým, sa neráta. Každý zmenený súbor potrebuje
    test hlavnej verzie, ktorý tu naozaj prešiel: vlastné testy ponuky nestačia, píše ich ten, koho skúšame."""
    if not all(h and h[3] for h in zaklad.values()):
        return "nebezalo", "zaklad"             # chyba je u nás, nie v ponuke
    if any(h and not h[3] for h in ponuka.values()):
        return "na_cloveka", "podozriva"        # prešiel aj kanárik, ktorý má zlyhať, ostatným sa teda veriť nedá
    for test, (preslo, *_) in zaklad.items():
        if preslo and not ponuka[test]:
            return "nepresla", "spadla"
        if preslo > (ponuka[test] or (0,))[0]:
            return "nepresla", "testy"
    if any(not ponuka[test] or ponuka[test][1] or not ponuka[test][0] for test in vlastne):
        return "nepresla", "vlastne_testy"
    if not podla_suboru or not all(any(zaklad[test][0] for test in testy) for testy in podla_suboru):
        return "na_cloveka", "bez_testov"
    return "presla", ""


# --- skutočný beh ---------------------------------------------------------------------------------------------------


def zapis(sha256: str, vysledok: str, dovod: str, testov: int = 0, trvanie_s: int = 0) -> dict:
    return {"v": 1, "ponuka": sha256, "vysledok": vysledok, "dovod": dovod, "vyznam": VYZNAM[vysledok], "testov": testov,
            "trvanie_s": trvanie_s}


def nebezalo(sha256: str, dovod: str) -> dict:
    return zapis(sha256, "nebezalo", dovod)


def _prerusena() -> ChybaSiete:
    return ChybaSiete("prerusena", "Skúška sa zastavila skôr, než dobehla. O ponuke to nehovorí nič.")


def _systemctl(*prikaz) -> str | None:
    """Výstup, alebo None, keď systém neodpovedal. Vtedy sa nesmie tvrdiť, že nič nebeží."""
    try:
        r = subprocess.run(["systemctl", *prikaz], capture_output=True, timeout=30, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return None
    return None if r.returncode else r.stdout


def _zabi(jednotky: str) -> None:
    _systemctl("kill", "--signal=KILL", jednotky)


def _straz(p, jednotka: str, nesmie, zastavena) -> None:
    """Zabije skúšku, ktorá už bežať nesmie. Aj opakovane, pri prvom pokuse sa jednotka mohla ešte len zakladať."""
    while p.poll() is None:
        if zastavena.is_set() or nesmie():
            zastavena.set()
            _zabi(jednotka)
        time.sleep(1)


def _strom(d: Path, meno: str, archivy: list) -> tuple:
    """(koreň, vstup). Strom sa rozbalí tu a dnu ide len na čítanie, aby kód pri skúške neprepísal testy, ktoré ešte len prídu."""
    koren, vstup, kanarik = d / f"{meno}-koren", d / f"{meno}-vstup", f"test_{secrets.token_hex(8)}"
    for x in ("usr", "etc", "tmp", "vstup", "praca", "proc", "sys", "dev", "run", "var/tmp"):
        (koren / x).mkdir(parents=True)
    for x in ("bin", "sbin", "lib", "lib64"):
        (koren / x).symlink_to(f"usr/{x}")
    for x in ("strom", "kanarik"):
        (vstup / x).mkdir(parents=True)
    for data in archivy:
        with tarfile.open(fileobj=io.BytesIO(data)) as a:
            a.extractall(vstup / "strom", filter="data")
    (vstup / "kanarik" / f"{kanarik}.py").write_text(f"def {kanarik}():\n    assert False\n", encoding="ascii")
    (vstup / "vnutri.py").write_bytes(VNUTRI.read_bytes())
    for x in (d, koren, vstup, vstup / "strom", vstup / "kanarik"):
        x.chmod(0o755)
    return koren, vstup


def _jednotka(meno: str, koren: Path, vstup: Path, test: str, cas: int, pamat: str, nesmie) -> tuple | None:
    """Výsledok jedného súboru testov, alebo None, keď skúška nedobehla. Keď sa vráti, z jednotky už nič nežije."""
    if nesmie():
        raise _prerusena()
    jednotka, zastavena = f"kardea-skusobna-{meno}-{time.time_ns()}", threading.Event()
    p = subprocess.Popen(prikaz(jednotka, koren, vstup, test, cas, pamat), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL)
    threading.Thread(target=_straz, args=(p, jednotka, nesmie, zastavena), daemon=True).start()
    vystup = p.stdout.read(MAX_VYSTUP + 1)
    if len(vystup) > MAX_VYSTUP:                # vypisuje priveľa: nečakáme, čo tým sleduje
        _zabi(jednotka)
        vystup = b""
    p.stdout.close()
    kod = p.wait(cas + 60)
    if zastavena.is_set() or nesmie():          # zabitý beh by inak vyzeral ako chyba ponuky
        raise _prerusena()
    return rozbor(vystup) if kod == 0 else None


def _beh(d: Path, meno: str, archivy: list, testy: list, cas: int, pamat: str, nesmie) -> dict:
    """{súbor testov: výsledok}. Každý má vlastnú jednotku, aby cudzí kód z jedného neprepísal výsledok druhého. Spolu majú `cas`
    sekúnd."""
    koren, vstup = _strom(d, meno, archivy)
    von, koniec = {}, time.monotonic() + cas
    for test in testy:
        ostava = math.ceil(koniec - time.monotonic())
        von[test] = _jednotka(meno, koren, vstup, test, ostava, pamat, nesmie) if ostava > 0 else None
    return von


def vyskusaj(karantena, sha256: str, *, kde: Path, cas: int = CAS, pamat: str = PAMAT, nesmie=lambda: "") -> dict:
    """Pevné polia na zápis do denníka siete. Voľný text z ponuky v nich nikdy nie je. `nesmie` sa pýta aj počas behu.
    Cudzie objekty číta Git ešte mimo oddelenia, preto má vlastný strop pamäte a času."""
    zaciatok = time.monotonic()
    zap = riadok(karantena, "rev-parse", "--verify", f"refs/ponuky/{sha256}^{{commit}}", strop=True)
    zmeny = over_zmeny(karantena, f"{zap}^", zap, lambda c, o: [], strop=True)
    if dovod := pripustna(zmeny):
        return zapis(sha256, "na_cloveka", dovod)
    hlavne = [c[6:] for c in riadok(karantena, "ls-tree", "--name-only", f"{zap}^", "testy/", strop=True).splitlines()]
    podla_suboru = [testy_suboru(druh, c, hlavne) for druh, c in zmeny if not c.startswith("testy/")]
    testy = sorted({test for x in podla_suboru for test in x})
    vlastne = [c[6:] for druh, c in zmeny if druh == "A" and re.fullmatch(r"testy/test_[a-z0-9_]{1,80}\.py", c)]
    if not podla_suboru or not all(podla_suboru):
        return zapis(sha256, "na_cloveka", "bez_testov")        # vlastné testy by nestačili, cudzí kód sa preto ani nespustí
    if len(testy) + len(vlastne) > MAX_TESTOV:
        return zapis(sha256, "na_cloveka", "vela_testov")
    stary, novy, hlavne_testy = (git(karantena, "archive", "--format=tar", *x, strop=True)
                                 for x in ((f"{zap}^",), (zap,), (f"{zap}^", "testy")))
    kde.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="beh-", dir=kde) as t:
        # Hlavná verzia má len polovicu času. Ponuka tak neprepadne iba preto, že počítač mal práve viac práce.
        zaklad, ponuka = _beh(Path(t), "zaklad", [stary], testy, cas // 2, pamat, nesmie), {}
        vysledok, dovod = posud(zaklad, zaklad, (), podla_suboru)       # nie je s čím porovnať? cudzí kód sa ani nespustí
        if vysledok == "presla":
            ponuka = _beh(Path(t), "ponuka", [novy, hlavne_testy], testy + vlastne, cas, pamat, nesmie)
            vysledok, dovod = posud(zaklad, ponuka, vlastne, podla_suboru)
    return zapis(sha256, vysledok, dovod, sum(sum(h[:2]) for h in ponuka.values() if h), round(time.monotonic() - zaciatok))


# --- kedy sa smie ---------------------------------------------------------------------------------------------------


def prekazka() -> str:
    """Prečo sa teraz skúšať nesmie, prázdny text, keď sa smie. Pýta sa na to aj každú sekundu počas skúšky."""
    if not (PRIECINOK / "zapnuta").is_file():
        return "vypnuta"
    try:
        vek = time.time_ns() - (PRIECINOK / "povolenie").stat().st_mtime_ns     # zaokrúhlený by práve vydanému vyšiel záporný
    except OSError:
        return "nie_je_pokoj"
    return "" if 0 <= vek < PLATNOST * 10**9 else "nie_je_pokoj"


@contextmanager
def _sam(cakaj: int = 0):
    """Najviac jedna skúška naraz, aj s upratovaním po nej. Po páde programu zámok pustí systém."""
    import fcntl
    koniec = time.monotonic() + cakaj
    with open(PRIECINOK / "zamok", "w", encoding="ascii") as f:
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= koniec:
                    raise ChybaSiete("bezi_ina", "Práve beží iná skúška.") from None
                time.sleep(0.2)
        yield


def _uprac() -> None:
    """Zvyšky behu, ktorý niekto zabil aj s týmto programom. Volá sa len pod zámkom, vtedy žiadna skúška nebeží."""
    koniec = time.monotonic() + 10
    while (bezi := _systemctl("list-units", "--no-legend", "--plain", VSETKY)) is None or bezi.strip():
        if time.monotonic() > koniec:
            raise ChybaSiete("bezi_ina", "Skúška sa nedá zastaviť. Reštartujte stroj agenti.")
        _zabi(VSETKY)
        time.sleep(0.2)
    for x in PRIECINOK.glob("beh-*"):
        shutil.rmtree(x)


def nacitaj_stav() -> dict:
    """{den, sekund, ponuky: {sha256: {pokusov, vysledok}}}. Nový deň má celý čas, poškodený súbor ho má minutý."""
    dnes = time.strftime("%Y-%m-%d")
    try:
        s = json.loads((PRIECINOK / "stav.json").read_text(encoding="utf-8"))
        return {"den": dnes, "sekund": int(s["sekund"]) if s["den"] == dnes else 0, "ponuky": dict(s["ponuky"])}
    except FileNotFoundError:
        return {"den": dnes, "sekund": 0, "ponuky": {}}
    except (ValueError, KeyError, TypeError):
        return {"den": dnes, "sekund": DENNE, "ponuky": {}}


def _ma_cas(s: dict) -> bool:
    """Ostáva dnes na celú skúšku? Skrátená by o ponuke mohla povedať nepravdu."""
    return s["sekund"] + 2 * CAS <= DENNE


def _uloz(s: dict) -> None:
    docasny = PRIECINOK / "stav.json.docasny"
    docasny.write_text(json.dumps({**s, "ponuky": dict(list(s["ponuky"].items())[-1000:])}), encoding="utf-8")
    docasny.replace(PRIECINOK / "stav.json")


def spusti(karantena, sha256: str) -> dict:
    """Vyskúša ponuku, len keď sa smie. Rozhoduje sa tu, nie u volajúceho: volá to aj príkaz siete a ten o dome nič nevie."""
    if dovod := prekazka():
        return nebezalo(sha256, dovod)
    with _sam():
        _uprac()
        s = nacitaj_stav()
        if not _ma_cas(s):
            _uloz(s)                            # poškodený súbor sa tým opraví a zajtra sa skúša ďalej
            return nebezalo(sha256, "denny_strop")
        zaznam = {"pokusov": s["ponuky"].get(sha256, {"pokusov": 0})["pokusov"] + 1, "vysledok": nebezalo(sha256, "prerusena")}
        s["ponuky"][sha256] = zaznam
        _uloz({**s, "sekund": s["sekund"] + 2 * CAS})           # vopred, aby sa čas nestratil, keby program niekto zabil
        zaciatok = time.monotonic()
        try:
            zaznam["vysledok"] = vyskusaj(karantena, sha256, kde=PRIECINOK, nesmie=prekazka)
        except ChybaSiete as e:
            zaznam["vysledok"] = nebezalo(sha256, e.dovod)
        _uloz({**s, "sekund": s["sekund"] + math.ceil(time.monotonic() - zaciatok)})
        return zaznam["vysledok"]


def caka(s: dict) -> list:
    """Ponuky z karantény, ktoré ešte nemajú výsledok. Najmenej skúšané prvé, aby jedna pokazená nezdržala ostatné."""
    if not (PRIECINOK / "karantena.git").is_dir():
        return []
    refy = riadok(PRIECINOK / "karantena.git", "for-each-ref", "--format=%(refname:lstrip=2)", "refs/ponuky").split()
    zname = {x: s["ponuky"].get(x, {"pokusov": 0, "vysledok": {"vysledok": "nebezalo"}}) for x in refy}
    return sorted((x for x, z in zname.items() if z["vysledok"]["vysledok"] == "nebezalo" and z["pokusov"] < POKUSOV),
                  key=lambda x: (zname[x]["pokusov"], x))


def zapni() -> None:
    (PRIECINOK / "zapnuta").write_text(time.strftime("%Y-%m-%dT%H:%M:%S%z\n"), encoding="ascii")


def vypni() -> None:
    """Platí hneď. Skončí, až keď po bežiacej skúške nič neostalo. Zmaže aj ponuky, ktoré ešte len čakali."""
    for meno in ("zapnuta", "povolenie"):
        (PRIECINOK / meno).unlink(missing_ok=True)
    _zabi(VSETKY)
    with _sam(cakaj=60):
        _uprac()
        if (PRIECINOK / "karantena.git").exists():
            shutil.rmtree(PRIECINOK / "karantena.git")


def stav() -> dict:
    s, bezi = nacitaj_stav(), False
    try:
        with _sam():
            _uprac()                            # po výpadku prúdu tu ostal rozbalený cudzí strom
    except ChybaSiete:
        bezi = True
    return {"zapnuta": (PRIECINOK / "zapnuta").is_file(), "bezi": bezi, "caka": caka(s), "ma_cas": _ma_cas(s),
            "dnes": s["sekund"], "strop": DENNE, "ponuky": s["ponuky"]}


PRIKAZY = {"zapni": zapni, "vypni": vypni, "stav": lambda: None}


def main(argv: list) -> int:
    if os.geteuid():
        print("Skúšobňu ovláda len správca stroja.", file=sys.stderr)
        return 2
    if len(argv) == 1 and argv[0] in PRIKAZY:
        try:
            PRIKAZY[argv[0]]()
            print(json.dumps(stav()))
        except ChybaSiete as e:
            print(e, file=sys.stderr)
            return 1
        return 0
    if len(argv) != 3 or argv[0] != "spusti" or not re.fullmatch(r"[0-9a-f]{64}", argv[2]):
        print("Použitie: kardea_skusobna.py spusti <karanténa> <sha256> | zapni | vypni | stav", file=sys.stderr)
        return 2
    try:
        v = spusti(argv[1], argv[2])
    except ChybaSiete as e:
        v = nebezalo(argv[2], e.dovod)
    print(json.dumps(v))
    return {"presla": 0, "nepresla": 1}.get(v["vysledok"], 3)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
