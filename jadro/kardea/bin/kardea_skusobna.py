#!/usr/bin/env python3
"""Skúšobňa cudzích zmien na stroji `agenti` (docs/SIET.md, Od vetiev k verzii).

Zmenu z iného domu treba pred použitím naozaj pustiť, hoci môže byť zlomyseľná. Beží preto bez siete, bez práv, s prázdnym
koreňom namiesto disku tohto stroja a so stropom pamäte, procesov, zápisu a času. Von sa dostane len niekoľko čísel.

  spusti(karanténa, sha256, …)   výsledok ako pevné polia: `vysledok` je presla, nepresla, na_cloveka alebo nebezalo
  pripustna, vyber_testy         čo sa smie skúsiť samo a ktorými testami; neurčuje to ponuka
  prikaz, rozbor                 oddelený beh a prísne čítanie toho, čo vrátil

Skúšobňa nájde poruchu, nie úmysel. Kód, ktorý sa pri skúške správa slušne a doma nie, hľadá posudok inej modelovej rodiny.

  kardea_skusobna.py spusti <karanténa> <sha256>       potrebuje práva správcu stroja
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import time
from fnmatch import fnmatchcase
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))
from siet.ponuka import ChybaSiete, git, over_zmeny, riadok  # noqa: E402

PRIECINOK = Path("/var/lib/kardea-skusobna")
VNUTRI = Path(__file__).with_name("kardea_skusobna_vnutri.py")
CAS, PAMAT, PROCESOV, MIESTO = 600, "1G", 96, "256M"
MAX_VYSTUP = 64 * 1024
MAX_TESTOV = 40                 # súborov s testami v jednom behu

# Cudzí kód nesmie meniť to, čo ho kontroluje. Taká ponuka ide na človeka, nie do koša.
NA_CLOVEKA = ("conftest.py", "*/conftest.py", "pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg", "setup.py", "*.pth",
              "*sitecustomize.py", "*usercustomize.py", "nastroje/kontrola*", "nastroje/pre-receive", "jadro/kardea/bin/kardea_skusobna*")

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


def vyber_testy(zmeny, testy) -> list:
    """Cielené testy hlavnej verzie podľa mien zmenených súborov a modulov. `testy` sú mená súborov v `testy/`."""
    slova = set()
    for _, cesta in zmeny:
        casti = cesta.split("/")
        if casti[0] == "testy":
            continue
        meno = re.sub(r"^(kardea_|k\d\d_)", "", casti[-1].split(".")[0])
        slova |= {meno, casti[2]} if casti[:2] == ["jadro", "moduly"] and len(casti) > 3 else {meno}
    slova = {s for s in slova if len(s) > 2} | ({"moduly"} if any(c.startswith("jadro/moduly/") for _, c in zmeny) else set())
    testy = sorted(t for t in testy if re.fullmatch(r"test_\w+\.py", t))
    return [t for t in testy if any(re.search(rf"_{re.escape(s)}(_|$)", t[:-3]) for s in slova)][:MAX_TESTOV]


def prikaz(jednotka: str, koren: Path, vstup: Path, cas: int = CAS, pamat: str = PAMAT) -> list:
    """Beh s vlastným koreňom: z disku tohto stroja vidí len /usr na čítanie a vstup. Zapísať smie do /praca a /run, oboje je pamäť,
    ktorá s behom zanikne. Samotné `TemporaryFileSystem=/` nestačí, systemd ho potichu nepoužije (overené 24. 12. 2026)."""
    volby = (*_ODDELENIE, f"RootDirectory={koren.as_posix()}",
             f"BindReadOnlyPaths=/usr /etc/ld.so.cache {vstup.as_posix()}:/vstup",
             f"TemporaryFileSystem=/praca:size={MIESTO},nr_inodes=20000,mode=1777,nodev,nosuid /dev/shm:size=16M,mode=1777,nodev,nosuid",
             f"MemoryMax={pamat}", f"TasksMax={PROCESOV}", f"LimitFSIZE={MIESTO}", f"RuntimeMaxSec={cas}", "TimeoutStopSec=5")
    return ["systemd-run", "--quiet", "--pipe", "--wait", "--collect", f"--unit={jednotka}", "--setenv=HOME=/praca", "--setenv=TMPDIR=/praca",
            "--setenv=PYTHONDONTWRITEBYTECODE=1", *(x for v in volby for x in ("-p", v)),
            "/usr/bin/python3", "-I", "/vstup/vnutri.py"]


def rozbor(vystup: bytes, testy) -> dict | None:
    """{súbor: (prešlo, zlyhalo, preskočené)} z posledného riadka, alebo None. Písal to cudzí kód, verí sa len tvaru."""
    try:
        data = json.loads(vystup.strip().rsplit(b"\n", 1)[-1].decode("ascii"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict) or set(data) - set(testy):
        return None
    for h in data.values():
        if not (isinstance(h, list) and len(h) == 3 and all(type(x) is int and 0 <= x <= 100000 for x in h)):
            return None
    return {k: tuple(h) for k, h in data.items()}


def posud(zaklad: dict | None, ponuka: dict | None, vlastne) -> tuple:
    """(výsledok, dôvod). Čo prešlo na hlavnej verzii, musí prejsť aj s ponukou. Čo tu neprešlo ani predtým, sa neráta."""
    if zaklad is None:
        return "nebezalo", "zaklad"             # chyba je u nás, nie v ponuke
    if ponuka is None:
        return "nepresla", "spadla"
    for subor, (preslo, _, _) in zaklad.items():
        if ponuka.get(subor, (0, 0, 0))[0] < preslo:
            return "nepresla", "testy"
    if any(ponuka.get(t, (0, 1, 0))[1] or not ponuka.get(t, (0, 1, 0))[0] for t in vlastne):
        return "nepresla", "vlastne_testy"
    return ("presla", "") if sum(x[0] for x in ponuka.values()) else ("na_cloveka", "bez_testov")


# --- skutočný beh ---------------------------------------------------------------------------------------------------


def _beh(d: Path, meno: str, archivy: list, testy: list, cas: int, pamat: str):
    """Strom sa rozbalí tu a dnu ide len na čítanie, aby kód pri skúške neprepísal testy, ktoré ešte len prídu."""
    koren, vstup = d / f"{meno}-koren", d / f"{meno}-vstup"
    for x in ("usr", "etc", "tmp", "vstup", "praca", "proc", "sys", "dev", "run", "var/tmp"):
        (koren / x).mkdir(parents=True)
    for x in ("bin", "sbin", "lib", "lib64"):
        (koren / x).symlink_to(f"usr/{x}")
    (vstup / "strom").mkdir(parents=True)
    for data in archivy:
        with tarfile.open(fileobj=io.BytesIO(data)) as a:
            a.extractall(vstup / "strom", filter="data")
    (vstup / "testy.json").write_text(json.dumps(testy), encoding="ascii")
    (vstup / "vnutri.py").write_bytes(VNUTRI.read_bytes())
    for x in (d, koren, vstup, vstup / "strom"):
        x.chmod(0o755)
    jednotka = f"kardea-skusobna-{meno}-{time.time_ns()}"
    p = subprocess.Popen(prikaz(jednotka, koren, vstup, cas, pamat), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    vystup = p.stdout.read(MAX_VYSTUP + 1)
    if len(vystup) > MAX_VYSTUP:                # vypisuje priveľa: nečakáme, čo tým sleduje
        subprocess.run(["systemctl", "kill", "--signal=KILL", jednotka], capture_output=True, timeout=30)
        vystup = b""
    p.stdout.close()
    return rozbor(vystup, testy) if p.wait(cas + 60) == 0 else None


def spusti(karantena, sha256: str, *, kde: Path = PRIECINOK, cas: int = CAS, pamat: str = PAMAT) -> dict:
    """Pevné polia na zápis do denníka siete. Voľný text z ponuky v nich nikdy nie je."""
    zaciatok, von = time.monotonic(), {"v": 1, "ponuka": sha256, "vysledok": "nebezalo", "dovod": "", "testov": 0, "trvanie_s": 0}
    zap = riadok(karantena, "rev-parse", "--verify", f"refs/ponuky/{sha256}^{{commit}}")
    zmeny = over_zmeny(karantena, f"{zap}^", zap, lambda c, o: [])
    if dovod := pripustna(zmeny):
        return {**von, "vysledok": "na_cloveka", "dovod": dovod}
    hlavne = [c[6:] for c in riadok(karantena, "ls-tree", "--name-only", f"{zap}^", "testy/").splitlines()]
    testy = vyber_testy(zmeny, hlavne)
    vlastne = [c[6:] for druh, c in zmeny if druh == "A" and re.fullmatch(r"testy/test_[a-z0-9_]{1,80}\.py", c)][:MAX_TESTOV]
    if not testy and not vlastne:
        return {**von, "vysledok": "na_cloveka", "dovod": "bez_testov"}
    stary, novy, hlavne_testy = (git(karantena, "archive", "--format=tar", *x) for x in ((f"{zap}^",), (zap,), (f"{zap}^", "testy")))
    kde.mkdir(mode=0o755, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="beh-", dir=kde) as t:
        zaklad = _beh(Path(t), "zaklad", [stary], testy, cas, pamat) if testy else {}
        ponuka = _beh(Path(t), "ponuka", [novy, hlavne_testy], testy + vlastne, cas, pamat) if zaklad is not None else None
    vysledok, dovod = posud(zaklad, ponuka, vlastne)
    return {**von, "vysledok": vysledok, "dovod": dovod, "testov": sum(sum(x[:2]) for x in (ponuka or {}).values()),
            "trvanie_s": round(time.monotonic() - zaciatok)}


def main(argv: list) -> int:
    if len(argv) != 3 or argv[0] != "spusti" or not re.fullmatch(r"[0-9a-f]{64}", argv[2]):
        print("Použitie: kardea_skusobna.py spusti <karanténa> <sha256>", file=sys.stderr)
        return 2
    try:
        v = spusti(argv[1], argv[2])
    except ChybaSiete as e:
        v = {"v": 1, "ponuka": argv[2], "vysledok": "nebezalo", "dovod": e.dovod, "testov": 0, "trvanie_s": 0}
    print(json.dumps(v, ensure_ascii=False))
    return {"presla": 0, "nepresla": 1}.get(v["vysledok"], 3)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
