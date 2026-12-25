"""Prepis reči cez účet Google: vlastná cesta v bráne modelov preloží nahrávku do jeho tvaru a nič z nej neprezradí."""
import asyncio
import base64
import json
import sys
from pathlib import Path

import pytest

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "litellm"))
import kardea_brana_google as g  # noqa: E402

NAHRAVKA, KLUC = b"RIFF" + b"vzorova nahravka", "vzorovy-kluc-uctu"


class Subor:
    def __init__(self, data=NAHRAVKA):
        self.data = data

    async def read(self, najviac):
        return self.data[:najviac]


def odpoved(text):
    return json.dumps({"id": "x", "status": "completed", "steps": [{"type": "model_output", "content": [
        {"type": "text", "text": text[:4]}, {"type": "text", "text": text[4:]}]}]}).encode()


@pytest.fixture
def prepis(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", KLUC)
    poslane = []

    def skus(kod=200, telo=odpoved("zapni svetlo"), subor=None):
        async def posli(ziadost):
            poslane.append(ziadost)
            if isinstance(telo, Exception):
                raise telo
            return kod, telo
        monkeypatch.setattr(g, "posli", posli)
        return asyncio.run(g.prepis(subor or Subor(), "gemini-transcribe-1"))
    skus.poslane = poslane
    return skus


def test_nahravka_sa_prelozi_a_google_si_ju_neulozi(prepis):
    assert prepis() == {"text": "zapni svetlo"}
    (z,) = prepis.poslane
    assert z["model"] == "gemini-transcribe-1" and z["store"] is False
    assert base64.b64decode(z["input"][0]["data"]) == NAHRAVKA and "sk-SK" in json.dumps(z)
    assert prepis(telo=b'{"steps": []}') == {"text": ""}                         # ticho nie je chyba


@pytest.mark.parametrize("kod, telo, chcem", [
    (401, b'{"error": "' + KLUC.encode() + b'"}', 401), (500, b"", 500), (200, b"<html>", 502), (302, b"", 502),
    (200, ConnectionError("https://vzor.invalid/?key=" + KLUC), 502)])
def test_chyba_vrati_len_cislo(prepis, kod, telo, chcem):
    with pytest.raises(g.HTTPException) as e:
        prepis(kod, telo)
    assert e.value.status_code == chcem and KLUC not in e.value.detail and KLUC not in repr(e.value.__cause__)


def test_nahravka_ma_strop_a_nic_neodide(prepis, monkeypatch):
    monkeypatch.setattr(g, "NAHRAVKA", 10)
    with pytest.raises(g.HTTPException) as e:
        prepis()
    assert e.value.status_code == 413 and prepis.poslane == []
