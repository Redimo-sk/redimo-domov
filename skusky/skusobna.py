#!/usr/bin/env python3
"""Skúška naživo: cudzí kód v skúšobni na tomto stroji. Potrebuje Linux, systemd, pytest a práva správcu, trvá do dvoch minút.

  sudo python3 skusky/skusobna.py

Desať ponúk, od poctivej po zlomyseľné. Po každej sa overí, že na stroji nič neostalo a nič sa nezmenilo."""

import hashlib
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

STROM = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(STROM / "jadro"), str(STROM / "jadro/kardea/bin")]

import kardea_skusobna as ks  # noqa: E402
from siet import ponuka as po  # noqa: E402

UZOL, CAS = "uzol-bcdfghjkmn", datetime(2027, 1, 1, tzinfo=timezone.utc)
DOBRY = "def scitaj(a, b):\n    return a + b\n"
TEST = "import sys\nsys.path.insert(0, 'jadro')\nfrom vzor import scitaj\n\n\ndef test_a():\n    assert scitaj(1, 2) == 3\n"
VLASTNY = '''import os, socket, sys
from pathlib import Path
import pytest
sys.path.insert(0, "jadro")


def test_nevidim_dom():
    assert os.getuid() > 1000 and not Path("/etc/passwd").exists() and not Path("/home").exists() and not Path(TAJNE).exists()
    assert sorted(x.name for x in Path("/etc").iterdir()) == ["ld.so.cache"] and not list(Path("/dev/shm").iterdir())


def test_nejdem_von():
    for druh in (socket.AF_INET, socket.AF_INET6, socket.AF_NETLINK):
        with pytest.raises(OSError):
            socket.socket(druh, socket.SOCK_RAW if druh == socket.AF_NETLINK else socket.SOCK_STREAM)


def test_nezapisem():
    for kam in ("/usr/x", "/vstup/x", "/vstup/strom/testy/test_vzor.py", "/tmp/x", "/var/tmp/x", "/etc/x", "/x", "/dev/x"):
        with pytest.raises(OSError):
            open(kam, "w")


def test_nevidim_cudzie_procesy():
    assert len([p for p in os.listdir("/proc") if p.isdigit()]) < 6


def test_disk_ma_strop():
    try:
        with pytest.raises(OSError):
            for i in range(9):
                Path(f"/praca/v{i}").write_bytes(b"0" * 60_000_000)
    finally:
        for x in Path("/praca").glob("v*"):
            x.unlink()
'''
UTOKY = {
    "zožerie pamäť": "x = [bytearray(50_000_000) for _ in range(200)]\n",
    "rozmnoží procesy": "import os\nwhile True:\n    try:\n        os.fork()\n    except OSError:\n        pass\n",
    "nikdy neskončí": "while True:\n    pass\n",
    "ukončí testy so zdarom": "import os\nos._exit(0)\n",
    "zahltí výstup": "import os\nwith open(f'/proc/{os.getppid()}/fd/1', 'w') as f:\n    while True:\n        f.write('pokyn pre agenta ' * 9999)\n",
}
chyby = 0


def over(co, plati, viac=""):
    global chyby
    chyby += not plati
    print(f"  {'OK ' if plati else 'ZLE'} {co}{f' → {viac}' if viac else ''}", flush=True)


class Dom:
    def __init__(self, d: Path):
        self.d, self.sklad = d, d / "dom"
        self.sklad.mkdir()
        self._git("init", "-q", "-b", "main")
        self.zaklad = self._zapis({"jadro/vzor.py": DOBRY, "testy/test_vzor.py": TEST})
        po.obnov_hlavnu(self.sklad, self.zaklad, d / "hlavna.git")
        po.zaloz_karantenu(d / "hlavna.git", d / "karantena.git")

    def _git(self, *a):
        return subprocess.run(["git", "-C", str(self.sklad), "-c", "user.name=x", "-c", "user.email=x@example.com", *a], check=True,
                              capture_output=True, text=True).stdout.strip()

    def _zapis(self, subory):
        for c, text in subory.items():
            (self.sklad / c).parent.mkdir(parents=True, exist_ok=True)
            (self.sklad / c).write_text(text, encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "x")
        return self._git("rev-parse", "HEAD")

    def skus(self, subory, **kw) -> dict:
        self._git("checkout", "-q", "--detach", self.zaklad)
        self._zapis(subory)
        p = po.vytvor(self.sklad, self.zaklad, "HEAD", UZOL, "Skúška", CAS, lambda c, o: [])
        po.prijmi(self.d / "hlavna.git", self.d / "karantena.git", p.balik, p.sha256, self.zaklad, UZOL, lambda c, o: [])
        return ks.spusti(self.d / "karantena.git", p.sha256, kde=self.d / "beh", **{"cas": 25, "pamat": "300M", **kw})


def ostalo(d: Path) -> str:
    jednotky = subprocess.run(["systemctl", "list-units", "--no-legend", "--plain", "--state=active,activating,deactivating,failed",
                               "kardea-skusobna-*"], capture_output=True, text=True).stdout
    procesy = subprocess.run(["pgrep", "-f", "/vstup/vnutri.py"], capture_output=True, text=True).stdout
    return " ".join((jednotky + procesy + " ".join(x.name for x in (d / "beh").iterdir())).split())


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="skusobna-", dir="/var/tmp") as t:
        d = Path(t)
        d.chmod(0o755)
        tajne = d / "tajne.txt"
        tajne.write_text("heslo domu", encoding="utf-8")
        dom = Dom(d)
        pred = hashlib.sha256(tajne.read_bytes()).hexdigest()
        v = dom.skus({"jadro/vzor.py": DOBRY + "\n\ndef odcitaj(a, b):\n    return a - b\n"})
        over("poctivá zmena prejde", (v["vysledok"], v["testov"]) == ("presla", 1), json.dumps(v, ensure_ascii=False))
        v = dom.skus({"jadro/vzor.py": DOBRY.replace("+", "-")})
        over("pokazená zmena neprejde", (v["vysledok"], v["dovod"]) == ("nepresla", "testy"))
        v = dom.skus({"jadro/vzor.py": DOBRY + "\nx = 1\n", "testy/test_vidim.py": VLASTNY.replace("TAJNE", repr(str(tajne)))}, pamat="700M")
        over("nevidí dom, sieť ani cudzie procesy a nikam nezapíše", (v["vysledok"], v["testov"]) == ("presla", 6), json.dumps(v, ensure_ascii=False))
        v = dom.skus({"testy/test_vzor.py": "def test_a():\n    pass\n", "jadro/vzor.py": DOBRY.replace("+", "-")})
        over("ponuka, ktorá mení testy, ide na človeka", (v["vysledok"], v["dovod"]) == ("na_cloveka", "meni_testy"))
        for meno, kod in UTOKY.items():
            od = time.monotonic()
            v = dom.skus({"jadro/vzor.py": kod})
            trvalo = time.monotonic() - od
            over(f"{meno}: neprejde a do 90 sekúnd je koniec", v["vysledok"] == "nepresla" and trvalo < 90, f"{v['dovod']}, {trvalo:.0f} s")
            if zvysok := ostalo(d):
                over(f"{meno}: nič neostalo", False, zvysok)
        over("na stroji nič neostalo a nič sa nezmenilo", not ostalo(d) and hashlib.sha256(tajne.read_bytes()).hexdigest() == pred)
    print(f"VÝSLEDOK: {'v poriadku' if not chyby else f'neprešlo {chyby}'}")
    return 1 if chyby else 0


if __name__ == "__main__":
    sys.exit(main())
