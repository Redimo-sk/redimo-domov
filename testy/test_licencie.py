"""Súpis súčastí: čo sa šíri alebo sťahuje, musí byť v SUCASTI.json aj s licenciou. Očakávanie sa číta z kódu a zo zámkov."""

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from rd import licencie  # noqa: E402

SUCASTI = licencie.nacitaj(REPO)
PODLA_ID = {i: s for s in SUCASTI for i in s["id"]}
KOD = [p for d in ("rd", "jadro", "podpora") for p in sorted((REPO / d).rglob("*.py"))]
DOPLNOK = re.compile(r"(?:core|[0-9a-f]{8})_[a-z0-9_]+")
CUDZI_SUBOR = {".woff", ".woff2", ".ttf", ".otf", ".mp3", ".wav", ".ogg", ".flac", ".opus", ".onnx", ".tflite", ".bin", ".gguf",
               ".wasm", ".so", ".jar", ".apk", ".whl", ".gz", ".xz", ".zst", ".zip", ".deb"}
ARCHIV = re.compile(r"https://[^\s\"'<>]+\.(?:xz|gz|tgz|zst|zip|deb|whl|apk|qcow2|img|onnx|tflite|gguf|bin)\b")
SPDX = {"AFL-2.1", "AGPL-3.0", "Apache-2.0", "BSD-3-Clause", "CC-BY-4.0", "EPL-2.0", "GPL-2.0", "GPL-2.0-only", "GPL-2.0-or-later",
        "GPL-3.0", "GPL-3.0-or-later", "ISC", "LGPL-2.1-or-later", "MIT", "MPL-2.0", "OFL-1.1", "PSF-2.0", "SSH-OpenSSH", "curl"}


def _json(cesta):
    return json.loads((REPO / cesta).read_text(encoding="utf-8"))


def _pip() -> dict:
    return {f"pip:{m}": v for z in sorted((REPO / "instalacia").rglob("*.lock"))
            for m, v in re.findall(r"^([\w.-]+)==(\S+)", z.read_text(encoding="utf-8"), re.M)}


def _stiahnutia() -> dict:
    return {**{f"subor:{k}": v for k, v in _json("instalacia/stiahnutia.json")["subory"].items()},
            **{f"nastroj:{k}": v for k, v in _json("instalacia/agenti.json")["nastroje"].items()}}


def _apt() -> set:
    """Balíky zo zoznamu a mená, ktoré stoja priamo v príkaze apt-get install alebo v konštante, ktorú príkaz použije."""
    mena = {b["nazov"] for s in _json("instalacia/baliky.json")["skupiny"].values() for b in s["baliky"]}
    for p in KOD:
        strom = ast.parse(p.read_text(encoding="utf-8"))
        konstanty = {c.id: n.value for n in strom.body if isinstance(n, ast.Assign) for c in n.targets if isinstance(c, ast.Name)}
        for zoznam in (n for n in ast.walk(strom) if isinstance(n, ast.List)):
            prvky = [getattr(e, "value", None) for e in zoznam.elts]
            if "install" not in prvky or "-y" not in prvky:
                continue
            for e in zoznam.elts[prvky.index("-y") + 1:]:
                if isinstance(e, ast.Name):
                    e = konstanty[e.id]
                if isinstance(e, ast.Constant) and not e.value.startswith("-"):
                    mena.add(e.value)
        if p.parts[-2:] == ("podpora", "instaluj.py"):
            mena |= set(ast.literal_eval(konstanty["BALIKY"]))
    return {f"apt:{m}" for m in mena}


def _doplnky_a_modely() -> set:
    """Doplnok je meno v kóde, model je voľba doplnku: ("core_piper", "Piper", {"voice": …})."""
    von = set()
    for p in KOD:
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and DOPLNOK.fullmatch(n.value):
                von.add(f"doplnok:{n.value}")
            if isinstance(n, ast.Tuple) and n.elts and DOPLNOK.fullmatch(str(getattr(n.elts[0], "value", ""))):
                for volby in (ast.literal_eval(e) for e in n.elts if isinstance(e, ast.Dict)):
                    if "stt_library" in volby:
                        von.add(f"model:{volby['stt_library']}/{volby['model']}")
                    if "voice" in volby:
                        von.add(f"model:{volby['voice']}")
    return von


def _sablony() -> set:
    kod = (REPO / "rd/kroky/k01_stroje.py").read_text(encoding="utf-8")
    return {f"sablona:{m}" for m in re.findall(r'startswith\("([\w-]+)_"\)', kod)}


@pytest.mark.parametrize("zisti, priklad", [
    (_pip, "pip:litellm"), (_stiahnutia, "subor:haos"), (_apt, "apt:unattended-upgrades"), (_apt, "apt:python3-qrcode"),
    (_apt, "apt:nano"), (_doplnky_a_modely, "doplnok:core_mosquitto"), (_doplnky_a_modely, "model:sk_SK-lili-medium"),
    (_doplnky_a_modely, "model:sherpa/auto"), (_sablony, "sablona:debian-13-standard")])
def test_co_sa_stahuje_je_v_supise(zisti, priklad):
    """Príklad stráži, že hľadanie naozaj niečo našlo. Prázdny výsledok by inak prešiel vždy."""
    treba = set(zisti())
    assert priklad in treba
    assert not treba - set(PODLA_ID), "Doplňte do SUCASTI.json, licenciu prečítajte pri zdroji, inak napíšte overiť."


def test_v_supise_nie_je_co_uz_dom_nestahuje():
    treba = {*_pip(), *_stiahnutia(), *_apt(), *_doplnky_a_modely(), *_sablony(), "subor:pismo", "android:zxing"}
    assert set(PODLA_ID) == treba and len(PODLA_ID) == sum(len(s["id"]) for s in SUCASTI)


def test_verzia_a_licencia_sedia_so_stahovanim():
    """Nová verzia môže mať inú licenciu, preto sa pri nej súpis musí otvoriť znova."""
    assert {i: PODLA_ID[i]["verzia"] for i in _pip()} == _pip()
    for i, v in _stiahnutia().items():
        s = PODLA_ID[i]
        assert v.get("verzia", s["verzia"]) == s["verzia"], i
        assert s["licencia"] in (v["licencia"], "LicenseRef-" + v["licencia"].replace(" ", "-")), i


def test_kazda_adresa_suboru_v_kode_je_v_zozname_stiahnuti():
    zname = {v["url"] for v in _stiahnutia().values()} | {"https://domov.local/app/redimo-domov.apk"}     # vlastná aplikácia
    subory = [p for d in ("rd", "jadro", "podpora", "instalacia", "bin") for p in (REPO / d).rglob("*")
              if p.is_file() and p.suffix not in {*CUDZI_SUBOR, ".pyc", ".png"}]
    najdene = {a for p in subory for a in ARCHIV.findall(p.read_text(encoding="utf-8"))}
    assert _json("instalacia/stiahnutia.json")["subory"]["qdrant"]["url"] in najdene and najdene <= zname


def test_cudzi_subor_v_strome_je_v_supise():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, check=True, timeout=60)
    v_strome = {c for c in out.stdout.decode("utf-8").split("\0") if Path(c).suffix.lower() in CUDZI_SUBOR}
    assert v_strome == {s["kde"] for s in SUCASTI if s["sirime"] and "android:zxing" not in s["id"]}


def test_zxing_je_v_aplikacii_a_v_strome_je_len_zdroj():
    s = PODLA_ID["android:zxing"]
    zostav = (REPO / s["kde"]).read_text(encoding="utf-8")
    assert s["sirime"] and s["licencia"] == "Apache-2.0" and s["autor"] == "Autori ZXing"
    assert s["zdroj"] == "https://github.com/zxing/zxing"
    assert f'zxing-core-{s["verzia"]}.jar' in zostav and Path(s["text"]).name in zostav
    assert not list((REPO / "jadro/android").rglob("*.apk"))


def test_kazda_polozka_je_uplna_a_licencia_ma_skratku():
    for s in SUCASTI:
        assert all(s[k] for k in ("nazov", "verzia", "licencia", "sposob")) and isinstance(s["sirime"], bool), s["nazov"]
        assert s["zdroj"].startswith("https://") and (not s["kde"] or (REPO / s["kde"]).is_file()), s["nazov"]
        if s["licencia"] == licencie.OVERIT:
            assert "zaklad" not in s, s["nazov"]
        else:
            casti = re.split(r" (?:AND|OR) ", s["licencia"])
            assert s["zaklad"] and all(c in SPDX or c.startswith("LicenseRef-") for c in casti), s["nazov"]


def test_autora_a_text_licencie_ukaze_program():
    kratko, cele = (subprocess.run([sys.executable, str(REPO / "bin/domov"), "licencia", *v], capture_output=True, check=True,
                                   timeout=60).stdout.decode("utf-8").replace("\r\n", "\n") for v in ([], ["--vsetko"]))
    ziada = [s for s in SUCASTI if s["sirime"] or "CC-BY" in s["licencia"]]
    assert {"Instrument Sans"} < {s["nazov"] for s in ziada}
    for s in ziada:
        assert s["autor"] in kratko and s["autor"] in cele and s["licencia"] in kratko
        if s["sirime"]:
            text = (REPO / s["text"]).read_text(encoding="utf-8").strip()
            assert s["autor"] in text and text in cele
    assert all(s["nazov"] in cele for s in SUCASTI)


def test_subor_licencie_je_z_dnesneho_supisu():
    assert (REPO / "LICENCIE").read_text(encoding="utf-8") == licencie.supis(REPO), "Spustite python3 -m rd.licencie > LICENCIE"
