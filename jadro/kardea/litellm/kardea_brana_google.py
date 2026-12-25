"""Prepis reči cez účet Google. LiteLLM 1.99 ho pre Google nevie, hoci rozhovor áno.

Model `kardea-stt` ukazuje späť na bránu, na cestu, ktorú tento súbor pridá, keď ho brána načíta (kardea_brana_config.py). Cesta
prijme nahrávku tak, ako ju posielajú ostatným poskytovateľom, a otázku preloží. Dostane sa na ňu len ten, kto má kľúč brány.

Nahrávka ani prepis sa nikam nezapisuje a Google dostane pokyn, aby si ich neuložil. Chyba sem vráti len číslo, nikdy odpoveď
poskytovateľa.
"""
from __future__ import annotations

import base64
import json
import os

try:
    import httpx
    from fastapi import Depends, File, Form, HTTPException, UploadFile
    from litellm.integrations.custom_logger import CustomLogger
    from litellm.proxy.auth.user_api_key_auth import user_api_key_auth
    from litellm.proxy.proxy_server import app
except ImportError:                             # v testoch brána nie je
    app, CustomLogger = None, object

    class HTTPException(Exception):
        def __init__(self, status_code: int, detail: str):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail

CESTA = "/kardea/google/audio/transcriptions"
GOOGLE = "https://generativelanguage.googleapis.com"         # inú adresu berie brána z toho istého miesta
VERZIA = "2026-05-20"                           # tvar odpovede, ktorý čítame
NAHRAVKA, ODPOVED, CAS = 10 << 20, 1 << 20, 12  # najviac bajtov a sekúnd; brána čaká pätnásť


def ziadost(model: str, nahravka: bytes) -> dict:
    return {"model": model, "store": False,
            "input": [{"type": "audio", "mime_type": "audio/wav", "data": base64.b64encode(nahravka).decode()}],
            "generation_config": {"transcription_config": {"language_codes": ["sk-SK"], "mode": {"type": "verbatim"}}}}


def text(odpoved: dict) -> str:
    casti = [c for krok in odpoved.get("steps") or () for c in krok.get("content") or ()]
    return "".join(c.get("text") or "" for c in casti if c.get("type") == "text").strip()


async def posli(telo: dict) -> tuple[int, bytes]:
    adresa = (os.environ.get("GEMINI_API_BASE") or GOOGLE) + "/v1beta/interactions"
    hlavicky = {"x-goog-api-key": os.environ["GEMINI_API_KEY"], "Api-Revision": VERZIA}
    async with httpx.AsyncClient(timeout=CAS) as klient, klient.stream("POST", adresa, json=telo, headers=hlavicky) as o:
        data = b""
        async for kus in o.aiter_bytes():
            data += kus
            if len(data) > ODPOVED:
                raise ValueError("odpoveď je priveľká")
        return o.status_code, data


async def prepis(subor, model: str) -> dict:
    nahravka = await subor.read(NAHRAVKA + 1)
    if len(nahravka) > NAHRAVKA:
        raise HTTPException(413, "Nahrávka je priveľká.")
    try:
        kod, data = await posli(ziadost(model, nahravka))
        if kod == 200:
            return {"text": text(json.loads(data))}
    except Exception as e:                      # adresa ani telo požiadavky do záznamu nepatria
        raise HTTPException(502, f"Prepis cez Google sa nepodaril ({type(e).__name__}).") from None
    raise HTTPException(kod if 400 <= kod < 600 else 502, "Google nahrávku neprepísal.")


class Google(CustomLogger):
    """Háčik bez práce. LiteLLM načíta súbor len vtedy, keď je v ňom niečo, čo má volať."""


google = Google()

if app is not None:
    @app.post(CESTA, dependencies=[Depends(user_api_key_auth)], include_in_schema=False)
    async def cesta_prepisu(file: UploadFile = File(...), model: str = Form(...)):
        return await prepis(file, model)
