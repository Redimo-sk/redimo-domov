"""Beží vnútri skúšobne (kardea_skusobna.py), už bez siete, práv a disku domu. Pustí jeden súbor testov a vypíše len počty.

Test beží vo vlastnom procese spolu s cudzím kódom. Tento program mu do rúk nedá svoju pamäť ani výstup a výsledok číta, až keď
z testu nežije žiadny proces. Čo sa deje v samotnom procese testu, sa odtiaľto spoľahlivo zistiť nedá. Preto k testom patrí
kanárik, skúška, ktorá má vždy zlyhať: kto výsledky mení plošne, zmení aj ju.
"""

import ctypes
import json
import os
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

VSTUP, PRACA = Path("/vstup"), Path("/praca")
# Knižnice, ktoré Debian nemá, v rovnakých verziách pre všetky domy. Pripraví ich krok 10-agenti.
KNIZNICE = Path("/usr/local/lib/redimo-skusobna/bin/python3")
# Strom ide na koniec cesty. Vpredu by cudzí priečinok zatienil knižnicu, bez neho by testy nenašli moduly stromu.
PUSTI = "import sys, pytest; sys.path.append(sys.argv[1]); sys.exit(pytest.main(sys.argv[2:]))"
NEDA_SA_CITAT, ZDEDI_SIROTY = (4, 0), (36, 1)      # prctl: PR_SET_DUMPABLE, PR_SET_CHILD_SUBREAPER
AJ_NEZVYCAJNE = 0x40000000                         # waitpid: __WALL, aj procesy založené inak než cez fork


def ochran_sa() -> None:
    """Cudzí proces má to isté číslo používateľa a cez /proc by sa dostal k pamäti aj výstupu tohto programu. A čo po teste
    osirie, pripadne tomuto programu, aby to vedel ukončiť."""
    jadro = ctypes.CDLL(None, use_errno=True)
    for volba in (NEDA_SA_CITAT, ZDEDI_SIROTY):
        if jadro.prctl(*volba, 0, 0, 0):
            raise OSError(ctypes.get_errno(), "prctl")


def ukonci_zvysok(cas: float = 10) -> bool:
    """Zabije všetko, čo test spustil. Áno až vtedy, keď systém potvrdí, že odtiaľto nežije nič."""
    deti, koniec = Path(f"/proc/self/task/{os.getpid()}/children"), time.monotonic() + cas
    while time.monotonic() < koniec:
        for pid in deti.read_text().split():
            os.kill(int(pid), signal.SIGKILL)       # jeho deti pripadnú sem a prídu na rad v ďalšom kole
        try:
            while os.waitpid(-1, os.WNOHANG | AJ_NEZVYCAJNE)[0]:
                pass
        except ChildProcessError:
            return True
        time.sleep(0.01)
    return False


def spocitaj(cesta: Path, kanarik: str) -> list | None:
    """[prešlo, zlyhalo, preskočené, 1 keď kanárik zlyhal]. None bez celej správy, napríklad keď beh ukončil sám kód."""
    try:
        if cesta.stat().st_size > 5_000_000:
            return None
        pripady = [(t.get("name"), {x.tag for x in t}) for t in ET.parse(cesta).iter("testcase")]
    except (OSError, ET.ParseError):
        return None
    n = [0, 0, 0]
    for meno, druhy in pripady:
        if meno != kanarik:
            n[1 if druhy & {"failure", "error"} else 2 if "skipped" in druhy else 0] += 1
    return [*n, int(["failure" in druhy for meno, druhy in pripady if meno == kanarik] == [True])]


def main(argv: list) -> int:
    ochran_sa()
    kanarik, sprava = next((VSTUP / "kanarik").glob("test_*.py")), PRACA / "sprava.xml"
    subprocess.run([str(KNIZNICE) if KNIZNICE.exists() else sys.executable, "-P", "-c", PUSTI, str(VSTUP / "strom"), "-q",
                    "-p", "no:cacheprovider", "-W", "ignore", "--continue-on-collection-errors", f"--rootdir={VSTUP / 'strom'}",
                    f"--junitxml={sprava}", f"--basetemp={PRACA / 'testy'}", f"testy/{argv[0]}", str(kanarik)],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not ukonci_zvysok():
        return 1                                    # niečo ešte žije, výsledok by sa mohol meniť pod rukami
    if not (pocty := spocitaj(sprava, kanarik.stem)):
        return 1
    print(json.dumps(pocty))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
