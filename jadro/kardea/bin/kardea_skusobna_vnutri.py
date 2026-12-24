"""Beží vnútri skúšobne (kardea_skusobna.py), už bez siete, práv a disku domu. Pustí testy a vypíše len počty."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def spocitaj(cesta: Path) -> list:
    """[prešlo, zlyhalo, preskočené]. Bez celej správy, napríklad keď testy ukončil kód alebo plný disk, je to jedno zlyhanie."""
    if not cesta.is_file() or cesta.stat().st_size > 5_000_000:
        return [0, 1, 0]
    try:
        pripady = list(ET.parse(cesta).iter("testcase"))
    except ET.ParseError:
        return [0, 1, 0]
    n = [0, 0, 0]
    for t in pripady:
        druhy = {x.tag for x in t}
        n[1 if druhy & {"failure", "error"} else 2 if "skipped" in druhy else 0] += 1
    return n


def main() -> int:
    von = {}
    for i, test in enumerate(json.loads(Path("/vstup/testy.json").read_text(encoding="ascii"))):
        sprava = Path(f"/praca/{i}.xml")
        subprocess.run([sys.executable, "-P", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-W", "ignore", f"--junitxml={sprava}",
                        "--basetemp=/praca/testy", f"testy/{test}"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        von[test] = spocitaj(sprava)
    print("\n" + json.dumps(von))
    return 0


if __name__ == "__main__":
    sys.exit(main())
