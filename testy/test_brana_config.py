"""Nastavenie brány modelov podľa účtov v trezore."""
import json
from pathlib import Path
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "jadro", "kardea", "bin"))
import kardea_brana_config as b  # noqa: E402

from rd.kroky import k05_ucty as k05  # noqa: E402

MISTRAL, ANTHROPIC, OPENAI, GOOGLE = b.POSKYTOVATELIA


def modely(nastavenie):
    return {z["model_name"]: z["litellm_params"]["model"] for z in nastavenie["model_list"]}


def test_bez_uctu_kardea_odpovie_pevnou_vetou():
    n = b.zostav(set())
    assert set(modely(n)) == {"kardea-auto", "kardea-hlbka"}
    assert all(z["litellm_params"]["mock_response"] == b.BEZ_UCTU for z in n["model_list"])
    assert n["litellm_settings"]["fallbacks"] == []


def test_hlavny_ucet_a_zaloha():
    n = b.zostav({MISTRAL, ANTHROPIC, "HA_TOKEN"})
    m = modely(n)
    assert m["kardea-auto"].startswith("mistral/") and m["kardea-auto-zaloha1"].startswith("anthropic/")
    assert {"kardea-auto": ["kardea-auto-zaloha1"]} in n["litellm_settings"]["fallbacks"]
    zname = {ciel for zaloha in n["litellm_settings"]["fallbacks"] for ciele in zaloha.values() for ciel in ciele}
    assert zname <= set(m)                                     # záloha vždy ukazuje na existujúci model
    assert n["general_settings"]["master_key"] == "os.environ/LITELLM_MASTER_KEY"
    kluce = {z["litellm_params"]["api_key"] for z in n["model_list"]}
    assert kluce == {f"os.environ/{MISTRAL}", f"os.environ/{ANTHROPIC}"}


def test_pamat_nema_zalohu_a_drzi_svoj_model():
    prvy = b.zostav({OPENAI})
    potom = b.zostav({MISTRAL, OPENAI}, prvy)
    assert modely(prvy)[b.PAMAT] == modely(potom)[b.PAMAT] == b.POSKYTOVATELIA[OPENAI][1][b.PAMAT]
    assert not any(m.startswith(b.PAMAT + "-") for m in modely(potom))
    assert modely(potom)["kardea-auto"].startswith("mistral/")
    # Ani keď účet zanikne, neprejde sa potichu na iný model: čísla v pamäti by prestali sedieť.
    bez = b.zostav({MISTRAL}, potom)
    assert modely(bez)[b.PAMAT].startswith("openai/") and modely(b.zostav({MISTRAL}, bez))[b.PAMAT].startswith("openai/")
    assert b.PAMAT not in modely(b.zostav({ANTHROPIC}))


def test_ucet_google_ma_rozhovor_aj_prepis_a_doterajsi_hlavny_ucet_nezmeni():
    sam, spolu = b.zostav({GOOGLE}), b.zostav({GOOGLE, MISTRAL, OPENAI})
    assert modely(sam)["kardea-auto"].startswith("gemini/") and "mock_response" not in json.dumps(sam)
    for uloha in ("kardea-auto", "kardea-hlbka", "kardea-stt"):
        assert modely(spolu)[uloha].startswith("mistral/")                     # nový účet je na konci poradia
    # Prepis ide späť na bránu, kde ho pre Google preloží vlastná cesta. Kľúč Googlu tam pozná len ona.
    prepis = next(z["litellm_params"] for z in sam["model_list"] if z["model_name"] == "kardea-stt")
    zdroj = Path(b.__file__).parents[1] / "litellm" / "kardea_brana_google.py"
    assert prepis["api_key"] == "os.environ/LITELLM_MASTER_KEY" and prepis["model"].startswith("openai/")
    assert f'"{prepis["api_base"].partition(":4000")[2]}/audio/transcriptions"' in zdroj.read_text(encoding="utf-8")
    assert b.GOOGLE in sam["litellm_settings"]["callbacks"]
    assert b.GOOGLE not in b.zostav({MISTRAL, OPENAI})["litellm_settings"]["callbacks"]          # iný dom ho nemusí načítať


def test_prirodzeny_hlas_len_cez_ucet_ktory_ho_vie():
    """Hlas je v ponuke, len keď jeho účet naozaj používa brána. Z troch mien si potom vyberá človek."""
    for kluce in (set(), {ANTHROPIC}, {OPENAI}):
        assert b.hlas(b.zostav(kluce)) is None
    h, g = b.hlas(b.zostav({OPENAI, MISTRAL})), b.hlas(b.zostav({MISTRAL, GOOGLE}))
    assert (h["ucet"], h["prizvuk"], g["ucet"], g["prizvuk"]) == ("Mistral", True, "Google", False) and b.hlas({}) is None
    for x in (h, g):
        assert len(x["hlasy"]) == len(set(x["hlasy"].values())) == 3 and "miestny" not in x["hlasy"]
        assert x["telo"]["stream"] is True and '"{veta}"' in json.dumps(x["telo"]) and '"{hlas}"' in json.dumps(x["telo"])
    assert g["telo"]["store"] is False                                         # inak si Google každú vetu uloží


def test_strop_nakladov_aj_kontrola_pravdy_su_zapnute_a_subory_existuju():
    doplnky = b.zostav({MISTRAL})["litellm_settings"]["callbacks"]
    assert doplnky == [b.STROP, b.PRAVDA] == b.zostav(set())["litellm_settings"]["callbacks"]
    for doplnok in doplnky:
        modul, _, objekt = doplnok.partition(".")
        zdroj = os.path.join(os.path.dirname(os.path.dirname(b.__file__)), "litellm", modul + ".py")
        with open(zdroj, encoding="utf-8") as f:
            assert f"\n{objekt} = " in f.read()
        assert modul + ".py" in k05.DOPLNKY                    # bez súboru vedľa nastavenia by brána nenabehla


def test_kazdy_plateny_model_ma_hornu_cenu_a_bez_uctu_nic_nestoji():
    """Mesačný strop si ju odkladá pred otázkou. Model bez nej by sa rátal hrubým odhadom."""
    for z in b.zostav(set(b.POSKYTOVATELIA))["model_list"]:
        i, uloha = z["model_info"], z["model_name"].partition("-zaloha")[0]
        assert (i["strop_dolarov"], i["strop_za"], i["strop_vystup"]) == b.HORNA_CENA[uloha] and i["strop_dolarov"] > 0
        assert i.get("mode") == b.ULOHY[uloha][1]
    assert not any("model_info" in z for z in b.zostav(set())["model_list"])


def test_prikazy_zapis_over(tmp_path, monkeypatch, capsys):
    ciel = tmp_path / "config.yaml"
    kluce = set()
    monkeypatch.setattr(b, "CIEL", str(ciel))
    monkeypatch.setattr(b, "aktivne_kluce", lambda: set(kluce))
    assert b.main(["over"]) == 1                               # nastavenie ešte nie je
    assert b.main(["zapis"]) == 0 and b.main(["zapis"]) == 0
    assert capsys.readouterr().out.split()[-2:] == ["zmenené", "nezmenené"]
    assert b.main(["over"]) == 0 and "žiadny" in capsys.readouterr().out
    kluce.add(MISTRAL)
    assert b.main(["over"]) == 1                               # pribudol účet, nastavenie ho ešte nepozná
    b.main(["zapis"])
    assert b.main(["over"]) == 0 and "Mistral" in capsys.readouterr().out
    assert json.loads(ciel.read_text(encoding="utf-8")) == b.zostav({MISTRAL})
    assert os.listdir(tmp_path) == ["config.yaml"]             # žiadny dočasný súbor
    kluce.clear()
    kluce.add(OPENAI)
    b.main(["zapis"])
    capsys.readouterr()
    assert b.main(["over"]) == 0 and "Pamäť čaká na účet Mistral" in capsys.readouterr().out


def test_necitatelny_trezor_nastavenie_nezmeni(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(b, "CIEL", str(tmp_path / "config.yaml"))
    monkeypatch.setattr(b, "TREZOR", str(tmp_path / "nie-je"))
    assert b.main(["zapis"]) == 3 and os.listdir(tmp_path) == []
    assert "nepodarilo" in capsys.readouterr().err
    assert b.main([]) == 2


@pytest.mark.parametrize("riadok, je", [("MISTRAL_API_KEY aktívny", True), ("MISTRAL_API_KEY neaktívny", False)])
def test_len_aktivne_polozky(monkeypatch, riadok, je):
    monkeypatch.setattr(b.subprocess, "run", lambda *a, **k: b.subprocess.CompletedProcess(a, 0, riadok + "\n", ""))
    assert (MISTRAL in b.aktivne_kluce()) is je
