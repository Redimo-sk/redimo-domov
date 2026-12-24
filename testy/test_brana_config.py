"""Nastavenie brány modelov podľa účtov v trezore."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "jadro", "kardea", "bin"))
import kardea_brana_config as b  # noqa: E402

MISTRAL, ANTHROPIC, OPENAI = b.POSKYTOVATELIA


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


def test_kontrola_pravdy_je_zapnuta_a_subor_existuje():
    modul, _, objekt = b.zostav({MISTRAL})["litellm_settings"]["callbacks"][0].partition(".")
    zdroj = os.path.join(os.path.dirname(os.path.dirname(b.__file__)), "litellm", modul + ".py")
    with open(zdroj, encoding="utf-8") as f:
        assert f"\n{objekt} = " in f.read()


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
