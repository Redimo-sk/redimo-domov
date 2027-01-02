"""Náklady na AI v bráne modelov: koľko čo stálo a mesačný strop, ktorý určil človek.

Po každej odpovedi poskytovateľa pripočíta k dnešku jej cenu tak, ako ju pozná LiteLLM. Zapisuje len deň, druh práce, počet
a sumu v dolároch, nikdy text ani to, kto sa pýtal.

So stropom si pred každou platenou otázkou odloží jej hornú cenu a po odpovedi ju vyúčtuje. Čo sa do sumy nezmestí, to
poskytovateľovi nepošle: rozhovor odpovie jednou vetou, prepis reči, prirodzený hlas a pamäť dostanú odmietnutie. Na miestny
prepis dom prepne strážca hlasu (kardea_strazca.py). Ten aj prenáša strop zo stránky Domov a súčty ukladá do databázy, preto na
nej rozhovor nestojí.

Keď neodpovie žiadny účet, poslednou zálohou rozhovoru je pevná veta brány. Nič nestojí a za odpoveď účtu sa neráta. Dôvod sa do nej
doplní len vtedy, keď je účet jediný a dôvod istý.

Keď sa strop alebo doterajšie náklady nedajú zistiť, platené volania stoja. Bez stropu je len dom, ktorý to má zapísané: nulou
v súbore stropu, alebo v súbore nákladov, keď strop ešte nikdy nemal. Tam vlastná chyba rozhovor nikdy nezastaví.

Limity účtov zapisuje do kardea_limity.py: okná z hlavičiek odpovedí, ktoré dom aj tak dostal, a odmietnutie pre limit alebo
kredit. Vyčerpaný účet rozhovoru sa preskočí hneď, prepis, pamäť a hlas k inému poskytovateľovi neprejdú a dostanú odmietnutie.
Mesačný strop platí aj potom.

Vlastný strop má aj LiteLLM, ten však bez jeho databázy zabudne sumu pri každom reštarte a namiesto vety vráti chybu.
Zapína ho kardea_brana_config.py, odtiaľ sú aj horné ceny.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import time
import uuid
from pathlib import Path
from time import monotonic

try:
    from litellm.integrations.custom_logger import CustomLogger
except ImportError:                             # v testoch brána nie je
    CustomLogger = object
try:
    import kardea_limity                        # limity účtov; prenáša ho sem krok 05-ucty
except ImportError:                             # nasadenie bez neho: limity sa nemerajú a nič sa nepreskakuje
    kardea_limity = None
try:
    from fastapi import HTTPException
except ImportError:
    class HTTPException(Exception):
        def __init__(self, status_code: int, detail: str):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail

_LOGGER = logging.getLogger("kardea_brana_strop")
SUBOR = Path("/var/lib/kardea-brana/naklady.json")          # priečinok zakladá kardea-litellm.service
STROP = Path("/var/lib/kardea/strop_ai.json")               # zapisuje ho strážca hlasu
NASTAVENIE = Path(__file__).with_name("config.yaml")        # je to JSON, píše ho kardea_brana_config.py
DRUHY = {"kardea-auto": "rozhovor", "kardea-hlbka": "rozhovor", "kardea-stt": "prepis", "kardea-embed": "pamat"}
# Prirodzený hlas ide bránou naprieč a LiteLLM jeho cenu nepozná. Dolárov za znak podľa cenníkov od januára 2027; Google účtuje
# sekundy zvuku, znakov je v nej asi štrnásť. Modely sú v HLASY v kardea_brana_config.py.
CENA_ZNAKU = {"gemini-3.8-flash-lite-tts": 22e-6, "voxtral-mini-tts-3-0": 13e-6}
HLAS_UCTU = {"gemini-3.8-flash-lite-tts": "gemini", "voxtral-mini-tts-3-0": "mistral"}     # služba v kardea_limity.py
LIMIT = ("Služba umelej inteligencie domácnosti dosiahla svoj limit a náhradu nemá. Dom použije vlastný hlas a prepis, "
         "povely v dome fungujú ďalej.")
ZNACKA = "redimo_domov"                         # v metadata požiadavky: "strop" odpovedala brána sama, "skuska" pýtal sa strážca
REZERVA = "redimo_domov_rezerva"                # v metadata požiadavky: pod čím je odložená jej cena
MINUTE = ("Mesačná suma na rozhovory s umelou inteligenciou sa minula, zasa pôjdu od prvého v mesiaci. "
          "Povely v dome fungujú ďalej.")
STRATENE = ("Neviem zistiť, koľko umelá inteligencia tento mesiac stála, preto rátam celú sumu ako minutú. Rozhovory zasa pôjdu "
            "od prvého v mesiaci alebo po zvýšení mesačnej sumy. Povely v dome fungujú ďalej.")
NEVIEM = ("Mesačnú sumu na umelú inteligenciu teraz neviem ustrážiť, preto nič platené neposielam. Keď to potrvá, treba ju na "
          "stránke Domov určiť znova. Povely v dome fungujú ďalej.")
# Prečo neodpovedal jediný účet. Bez istého dôvodu platí všeobecná veta z nastavenia (kardea_brana_config.py).
KREDIT = "Umelá inteligencia neodpovedá, lebo jej účet nemá kredit alebo dosiahol svoj limit. Povely v dome fungujú ďalej."
DOVODY = {401: "Umelá inteligencia neodpovedá, lebo poskytovateľ neprijal kľúč domácnosti. Povely v dome fungujú ďalej.",
          402: KREDIT, 429: KREDIT, 503: "Poskytovateľ umelej inteligencie práve neodpovedá. Povely v dome fungujú ďalej."}
VETA = "-veta"                                  # koniec mena modelu, za ktorým je len veta
NEVIE_SA = 423                                  # skúšku účtu brána neposlala, o účte to nič nehovorí
# Kód poskytovateľa nestačí: Google minutý limit hlási ako 403 a neplatný kľúč ako 400.
BEZ_KREDITU = re.compile(r"spend(ing)? (cap|limit)|credit balance|insufficient[_ ](quota|balance|funds|credit)|"
                         r"(requires?|enable) billing|billing (hard limit|to be enabled)", re.I)
ZLY_KLUC = re.compile(r"api[_ ]key[_ ](not[_ ]valid|invalid|expired)|(invalid|incorrect|expired)[_ ](x-)?api[-_ ]key|"
                      r"api key was reported as leaked", re.I)
STRATA, NEDOKONCENE = "stratený záznam", "bez odpovede"      # vlastné riadky v prehľade, na stránke Domov ich vidno
ODHAD = (0.4, 100_000, 8192)                    # model, ktorý nastavenie nepozná: dolárov, za koľko znakov, najdlhšia odpoveď
ZVUK = 1_920_000                                # bajtov, keď sa dĺžka nahrávky nedá zistiť: minúta reči
VYPRSI = 12                                     # sekúnd najmenej čaká brána na účet, ULOHY v kardea_brana_config.py
BEZI, HODINA = 180, 3600                        # sekundy: dlhšie odpoveď nečaká nikto; dokedy sa čaká na vyúčtovanie
POKUS = "redimo_domov_pokus"
PAUZA = 1.5
DNI = 62                                        # tento a minulý mesiac, staršie sú v databáze
NOVY = {"pocet": 0, "zlyhalo": 0, "bez_ceny": 0, "cena": 0.0}


def _znakov(vstup) -> int:
    """Koľko textu sa má povedať. Každý poskytovateľ ho má v požiadavke inak hlboko."""
    if isinstance(vstup, dict):
        return sum(_znakov(vstup.get(k)) for k in ("text", "content"))
    return len(vstup) if isinstance(vstup, str) else sum(map(_znakov, vstup)) if isinstance(vstup, list) else 0


def _velkost(data: dict) -> int:
    """Od čoho rastie cena otázky: bajty nahrávky, inak znaky textu aj s nástrojmi. Vložený obrázok sa za znaky neplatí."""
    if (zvuk := data.get("file")) is not None:
        zvuk = zvuk[1] if isinstance(zvuk, tuple) else zvuk
        return len(zvuk) if isinstance(zvuk, bytes) else zvuk.getbuffer().nbytes if hasattr(zvuk, "getbuffer") else ZVUK
    text = json.dumps([data.get(k) for k in ("messages", "tools", "input")], ensure_ascii=False, default=str)
    return len(re.sub(r'data:[^"]{100,}', "", text))


def _druh(model: str) -> str:
    """Náhradný účet robí tú istú prácu ako hlavný."""
    return DRUHY.get(re.sub(r"-(zaloha\d+|veta)$", "", model), "ine")


def _vyprsalo(chyba) -> bool:
    """Na odpoveď sa už nečakalo, poskytovateľ ju však mohol zaúčtovať."""
    return getattr(chyba, "status_code", 0) in (408, 504) or "Timeout" in type(chyba).__name__


def _povodna(chyba):
    """Chybu uprostred prúdu LiteLLM zabalí do vlastnej."""
    return getattr(chyba, "original_exception", None) or chyba


def _hlavicky(obj) -> dict:
    """Hlavičky poskytovateľa pri odpovedi alebo chybe, ak ich LiteLLM podá. Do limitov z nich ide len to, čo poznajú."""
    skryte = getattr(obj, "_hidden_params", None)
    hlavicky = (skryte.get("additional_headers") if isinstance(skryte, dict) else None) \
        or getattr(obj, "litellm_response_headers", None) or getattr(getattr(obj, "response", None), "headers", None)
    try:
        return dict(hlavicky.items()) if hlavicky is not None and hasattr(hlavicky, "items") else {}
    except Exception:                           # cudzí objekt; o limite potom nevieme nič
        return {}


def _kod(chyba) -> int:
    """Prečo účet neodpovedal: 401 kľúč, 402 kredit, 429 limit, 503 nedostupný, 0 nevie sa, inak kód poskytovateľa."""
    text, kod = str(chyba), getattr(chyba, "status_code", 0)
    kod = int(kod) if str(kod).isdigit() else 0
    if "no deployments available" in text.lower():
        return 0                                # brána účet po chybe na pár sekúnd vynechala, dôvod bol v predošlej
    if kod in (401, 402, 429):
        return kod
    if _vyprsalo(chyba) or kod >= 500:
        return 503
    return 402 if BEZ_KREDITU.search(text) else 401 if ZLY_KLUC.search(text) else kod


# Druh chyby LiteLLM -> kód, keď je po ruke len jej meno.
KODY_CHYB = {"AuthenticationError": 401, "RateLimitError": 429, "Timeout": 408, "APIConnectionError": 503, "BadGatewayError": 502,
             "InternalServerError": 500, "ServiceUnavailableError": 503, "PermissionDeniedError": 403, "BadRequestError": 400}


def _zapisana(kwargs: dict):
    """Chyba predošlého pokusu tej istej otázky, ak ju LiteLLM zapísal medzi náklady."""
    return (getattr(kwargs.get("litellm_logging_obj"), "model_call_details", None) or {}).get("exception")


def _je_skuska(meta: dict | None) -> bool:
    """Pýta sa strážca alebo inštalácia, či účet odpovedá. Musia dostať pravdu, nie vetu pre človeka."""
    meta = meta or {}
    return "skuska" in (meta.get(ZNACKA), (meta.get("requester_metadata") or {}).get(ZNACKA))


def _zaznie(kus) -> bool:
    delta = kus.choices[0].delta if getattr(kus, "choices", None) else None
    return any(getattr(delta, pole, None) for pole in ("content", "tool_calls", "function_call"))


def _prud(model: str, veta: str) -> list:
    """Veta ako odpoveď po častiach."""
    from litellm.types.utils import Delta, ModelResponseStream, StreamingChoices
    return [ModelResponseStream(model=model, choices=[StreamingChoices(delta=Delta(role="assistant", content=veta))]),
            ModelResponseStream(model=model, choices=[StreamingChoices(finish_reason="stop", delta=Delta())])]


class Strop(CustomLogger):
    """Háčiky LiteLLM. Mená aj parametre určuje LiteLLM."""

    def __init__(self):
        super().__init__()
        self.dni: dict | None = None            # deň -> druh práce -> počet, zlyhalo, bez_ceny, cena
        self.zlyhania = {"za_sebou": 0, "kod": 0, "cas": 0}          # rozhovory bez jedinej odpovede od poslednej dobrej
        self.modely: list = []                  # ktorých cenu LiteLLM nepozná
        self.rezervy: dict = {}                 # odložené ceny: den, cas, suma, visi = pokus vypršal, možno sa zaplatil
        self.znamy: float | None = None         # posledný platný strop, None = nevie sa
        self.strata = False                     # doterajšie súčty sa stratili a ešte nie sú nahradené celou sumou
        self.ucty = {}
        self.sluzby: dict = {}                  # model -> služba v kardea_limity.py
        self.vynechane = {}
        self.pokusy = {}
        self._ceny: dict = {}
        self._vety: dict = {}                   # model, za ktorým je len veta -> (veta, či smie povedať dôvod)

    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        model = data.get("model")
        if model in ("kardea-auto", "kardea-hlbka") and not (
                data.get("disable_fallbacks") or _je_skuska(data.get("metadata"))):
            self._poradie(data, model)
        elif model in ("kardea-stt", "kardea-embed") and not _je_skuska(data.get("metadata")):
            if preco := self._nahrada(model):
                raise HTTPException(429, preco)
        if preco := self._preco_nie(data):
            if _je_skuska(data.get("metadata")):
                raise HTTPException(NEVIE_SA, preco)
            if _druh(str(data.get("model"))) != "rozhovor":
                raise HTTPException(429, preco)
            data["mock_response"] = preco
            data["metadata"] = {**(data.get("metadata") or {}), ZNACKA: "strop"}
        meta = data.get("metadata") or {}
        if pokus := self.pokusy.get(meta.get(POKUS)):
            pokus["rezerva"] = meta.get(REZERVA)
            pokus["rezervy"] = {pokus["model"]: pokus["rezerva"]}
        return data

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        self._skus(self._po, kwargs, True)
        self._skus(self._zmeraj, kwargs, response_obj)

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        self._skus(self._po, kwargs, False)

    async def async_post_call_failure_hook(self, request_data, original_exception, user_api_key_dict, traceback_str=None):
        self._skus(self._bez_odpovede, request_data, original_exception)
        if _je_skuska(request_data.get("metadata")):            # kód poskytovateľa nestačí, dôvod z neho pozná len _kod
            return HTTPException(_kod(_povodna(original_exception)) or NEVIE_SA, "Účet AI na skúšku neodpovedal.")
        return None

    async def async_pre_call_deployment_hook(self, kwargs, call_type):
        meta = kwargs.get("metadata") or {}
        model = meta.get("model_group") or meta.get("deployment_model_name")
        pokus = self.pokusy.get(meta.get(POKUS))
        if meta.get(POKUS) and not pokus and model in self.ucty:
            raise TimeoutError
        if pokus and model in self.ucty and not kwargs.get("mock_response"):
            if model != pokus["model"]:
                kod = self._preco_padol(kwargs, meta)
                self._vyrad(pokus["model"], kod)
                if veta := await self._dalsi(pokus, kwargs, model, kod):
                    return {**kwargs, "mock_response": veta}
            zvysok = pokus["koniec"] - monotonic()
            if zvysok <= 0:
                return {**kwargs, "mock_response": self._povedz(pokus["uloha"] + VETA, 503)}
            kwargs["timeout"] = min(6, zvysok) if pokus["uloha"] == "kardea-auto" else zvysok
            kwargs["stream_timeout"] = kwargs["timeout"]
        return self._skus(self._s_dovodom, kwargs) or kwargs

    def _vyrad(self, model, kod):
        if (ucet := self.ucty.get(model)) and kod in (401, 402, 429):
            self.vynechane[ucet] = time.time() + (60 if kod == 429 else 900)
        self._skus(self._odmietnuty, model, kod)

    # --- limity účtov (kardea_limity.py) ---

    def _limity(self) -> Path:
        return SUBOR.with_name(kardea_limity.SUBOR.name)    # vedľa nákladov, v priečinku brány

    def _odmietnuty(self, model, kod, chyba=None) -> None:
        """Odmietnutie pre limit alebo kredit si zapamätajú limity. Neplatný kľúč limit nie je."""
        self._cennik()
        if kardea_limity and kod in (402, 429) and (sluzba := self.sluzby.get(str(model))):
            kardea_limity.odmietnutie(sluzba, _hlavicky(chyba), teraz=time.time(), cesta=self._limity())

    def _zmeraj(self, udaje: dict, odpoved) -> None:
        """Okná z hlavičiek odpovede, ktorú dom aj tak dostal. Veta brány o účte nič nehovorí."""
        meta = (udaje.get("litellm_params") or {}).get("metadata") or {}
        if kardea_limity is None or meta.get(ZNACKA) == "strop" or udaje.get("mock_response"):
            return
        self._cennik()
        if sluzba := self.sluzby.get(str(meta.get("model_group") or "")):
            kardea_limity.zmeraj(sluzba, _hlavicky(odpoved), teraz=time.time(), cesta=self._limity())

    def _volne(self, mena: list) -> list:
        """Modely, ktorých služba nie je vyčerpaná. Chybný údaj jednej služby ju nezastaví, ostatné vôbec."""
        if kardea_limity is None:
            return mena
        udaje = self._skus(kardea_limity.nacitaj, self._limity()) or {}
        volne = set(kardea_limity.volne({self.sluzby.get(m) for m in mena} - {None}, udaje, teraz=time.time()))
        return [m for m in mena if self.sluzby.get(m) is None or self.sluzby[m] in volne]

    def _nahrada(self, uloha: str) -> str:
        """Prepis a pamäť majú súhlas s jedným poskytovateľom (kardea_limity.VIAZANE). Pri jeho vyčerpanom účte sa nič
        neposiela inému, odmietnutie prepne dom na vlastný prepis. Veta, keď účet nejde, inak prázdny text."""
        self._cennik()
        return LIMIT if uloha in self._ceny and not self._volne([uloha]) else ""

    def _poradie(self, data, uloha):
        """Poradie pochádza výhradne z nastavenia trezora. Po prestávke účet skúsi jediná otázka. Vyčerpaný účet sa preskočí."""
        self._cennik()
        if uloha not in self.ucty:
            return
        teraz = time.time()
        mena = self._volne([m for m, ucet in self.ucty.items() if m.startswith(uloha) and self.vynechane.get(ucet, 0) <= teraz])[:3]
        if not mena:
            data.update(model=uloha + VETA, mock_response=self._povedz(uloha + VETA, 0))
            return
        prvy = mena[0]
        if self.ucty[prvy] in self.vynechane:
            self.vynechane[self.ucty[prvy]] = teraz + VYPRSI
        data.update(model=prvy, fallbacks=[{prvy: [*mena[1:], uloha + VETA]}])
        id_ = uuid.uuid4().hex
        data["metadata"] = {**(data.get("metadata") or {}), POKUS: id_}
        cas = monotonic()
        self.pokusy = {k: v for k, v in self.pokusy.items() if v["koniec"] > cas}
        if len(self.pokusy) >= 512:
            data.update(model=uloha + VETA, mock_response=self._povedz(uloha + VETA, 503))
            return
        self.pokusy[id_] = {"uloha": uloha, "model": prvy, "zostava": mena[1:],
                            "koniec": cas + (VYPRSI if uloha == "kardea-auto" else 60), "zaciatok": cas}

    async def _dalsi(self, pokus, data, model, kod):
        """Odmietnutie nič nestálo. Pri neistej chybe musí byť miesto aj na predošlú odpoveď."""
        veta = self._povedz(pokus["uloha"] + VETA, kod)
        if model not in pokus["zostava"] or monotonic() + PAUZA >= pokus["koniec"]:
            return veta
        pokus["zostava"] = pokus["zostava"][pokus["zostava"].index(model) + 1:]
        await asyncio.sleep(PAUZA)
        if self.vynechane.get(self.ucty[model], 0) > time.time() or monotonic() >= pokus["koniec"]:
            return veta
        meta = data.get("metadata") or {}
        meta = {**meta, REZERVA: pokus.get("rezerva")}
        data["metadata"] = meta
        stare = self.rezervy.get(meta[REZERVA])
        if stare and kod in (400, 401, 402, 403, 429) and not stare["visi"]:
            self._bez_odpovede(data, None)
        elif stare:
            stare["visi"] = True
        nova = {**data, "model": model, "metadata": {k: v for k, v in meta.items() if k != REZERVA},
                "litellm_call_id": uuid.uuid4().hex}
        if preco := self._preco_nie(nova):
            return preco
        data["metadata"] = nova["metadata"]
        for k in ("max_tokens", "max_completion_tokens"):
            if k in nova:
                data[k] = nova[k]
        pokus.update(model=model, zaciatok=monotonic(), rezerva=nova["metadata"].get(REZERVA))
        pokus["rezervy"][model] = pokus["rezerva"]
        return ""

    async def log_success_fallback_event(self, original_model_group, kwargs, original_exception):
        self._skus(self._po_zalohe, original_model_group, kwargs, _povodna(original_exception))

    async def async_post_call_streaming_iterator_hook(self, user_api_key_dict, response, request_data):
        """Prázdny skončený prúd je platný. Po prvom slove alebo nástroji už inú odpoveď nezačneme."""
        data = dict(request_data or {})
        pokus = self.pokusy.get((data.get("metadata") or {}).get(POKUS))
        if not pokus or data.get("mock_response") or _je_skuska(data.get("metadata")):
            async for kus in response:
                yield kus
            return
        data["metadata"] = {**data["metadata"], REZERVA: pokus.get("rezerva")}
        zaznelo = False
        for poradie in range(3):
            try:
                koniec = pokus["koniec"]
                prve = min(koniec, pokus["zaciatok"] + 6) if pokus["uloha"] == "kardea-auto" else koniec
                if poradie:
                    from litellm.proxy.proxy_server import llm_router
                    from kardea_brana_pravda import POLIA
                    volby = {k: data[k] for k in (*POLIA, "messages", "metadata") if k in data}
                    async with asyncio.timeout_at(prve):
                        response = await llm_router.acompletion(**volby, stream=True, disable_fallbacks=True)
                prud = aiter(response)
                while True:
                    async with asyncio.timeout_at(koniec if zaznelo else prve):
                        kus = await anext(prud, None)
                    if kus is None:
                        return
                    zaznelo = zaznelo or _zaznie(kus)
                    yield kus
            except Exception as e:
                if zaznelo:
                    raise
                chyba = _povodna(e)
                kod = _kod(chyba)
                self._vyrad(pokus["model"], kod)
                if not pokus["zostava"]:
                    self._skus(self._bez_odpovede, data, chyba)
                    veta = self._povedz(pokus["uloha"] + VETA, kod)
                else:
                    data["model"] = pokus["zostava"][0]
                    veta = await self._dalsi(pokus, data, data["model"], kod)
                if veta:
                    for kus in _prud(pokus["uloha"], veta):
                        yield kus
                    return

    def _skus(self, praca, *udaje):
        try:
            return praca(*udaje)
        except Exception as e:                  # do záznamu ide len druh chyby
            _LOGGER.warning("Náklady na AI sa nepodarilo spočítať (%s)", type(e).__name__)

    # --- keď účet neodpovie ---

    def _povedz(self, model: str, kod: int) -> str:
        """Veta za model rozhovoru, prázdna, keď ju nastavenie nemá."""
        self._cennik()
        veta, s_dovodom = self._vety.get(model, ("", False))
        return DOVODY.get(kod or self.zlyhania["kod"], veta) if s_dovodom else veta

    def _s_dovodom(self, kwargs: dict) -> dict | None:
        meta = kwargs.get("metadata") or {}
        model = str(meta.get("deployment_model_name"))
        if not model.endswith(VETA) or not (veta := self._povedz(model, self._preco_padol(kwargs, meta))):
            return None
        return {**kwargs, "mock_response": veta}

    def _preco_padol(self, kwargs: dict, meta: dict) -> int:
        """Pri prúde od Googlu LiteLLM chybu nezapíše, jej text je potom len medzi predošlými pokusmi tej istej otázky."""
        if chyba := _zapisana(kwargs):
            return _kod(_povodna(chyba))
        for pokus in reversed(meta.get("previous_models") or []):
            if pokus.get("litellm_call_id") == kwargs.get("litellm_call_id"):
                chyba = Exception(str(pokus.get("exception_string")))
                chyba.status_code = KODY_CHYB.get(pokus.get("exception_type"), 0)
                return _kod(chyba)
        return 0

    def _po_zalohe(self, model: str, kwargs: dict, chyba) -> None:
        """Hlavný účet neodpovedal a záloha áno. Neúspech, ktorý LiteLLM nezapísal, sa doráta. Keď odpovedala len veta, uvoľní sa
        aj odložená cena: na odmietnutej otázke poskytovateľ nič nezarobil."""
        self._vyrad(model, _kod(chyba))
        if _zapisana(kwargs) is None:
            meta = {**(kwargs.get("metadata") or {}), "model_group": model}
            # Smerovač môže poslať metadata náhradného účtu aj pri dodatočnej chybe pôvodného.
            if pokus := self.pokusy.get(meta.get(POKUS)):
                meta[REZERVA] = pokus["rezervy"].get(model)
            self._po({"litellm_params": {"metadata": meta}, "litellm_call_id": kwargs.get("litellm_call_id"), "exception": chyba},
                     False)
        if not str(kwargs.get("model")).endswith(VETA):
            return
        # Prečo neodpovedal náhradný účet, LiteLLM nepovie. Odmietnutie však príde hneď, vypršanie až po čase z nastavenia.
        r = self.rezervy.get((kwargs.get("metadata") or {}).get(REZERVA))
        if r and time.time() - r["cas"] < VYPRSI:
            self._bez_odpovede(kwargs, chyba)

    # --- pred otázkou ---

    def _preco_nie(self, data: dict) -> str:
        """Veta, prečo sa otázka nepošle, inak prázdny text. Vlastná chyba zastaví platené volanie, len keď strop môže platiť."""
        strop = None
        try:
            model = str(data.get("model"))
            if self._cennik().get(model, ODHAD) is None:
                return ""                       # bez účtu odpovedá brána pevnou vetou, nič to nestojí
            strop = self._strop()
            if strop is None:
                return NEVIEM
            if model in CENA_ZNAKU:
                return self._limit_hlasu(model) or self._hlas(data, model, strop)
            return self._odloz(data, model, strop) if strop else ""
        except Exception as e:
            _LOGGER.warning("Mesačný strop sa nepodarilo overiť (%s)", type(e).__name__)
            return "" if strop == 0 else NEVIEM

    def _odloz(self, data: dict, model: str, strop: float) -> str:
        """Cena je známa až po odpovedi. Horná sa preto odloží vopred a do súboru, aby o nej brána vedela aj po reštarte."""
        druh, vystup, suma = _druh(model), self._cennik().get(model, ODHAD)[2], self._odhad(model, data)
        if preco := self._nezmesti(druh, suma, strop):
            return preco
        if druh == "rozhovor":                  # bez hranice by odpoveď mohla stáť viac, než sa odložilo
            for k in [k for k in ("max_tokens", "max_completion_tokens") if data.get(k)] or ["max_tokens"]:
                data[k] = min(int(data.get(k) or vystup), vystup)
        id_ = str(data.get("litellm_call_id") or "")
        if not id_ or id_ in self.rezervy:
            id_ = uuid.uuid4().hex
        self.rezervy[id_] = {"den": time.strftime("%Y-%m-%d"), "cas": time.time(), "suma": suma, "visi": False}
        try:
            self._uloz()
        except Exception:
            del self.rezervy[id_]
            raise
        if druh != "ine":                       # požiadavku mimo našich modelov brána posiela tak, ako prišla
            data["metadata"] = {**(data.get("metadata") or {}), REZERVA: id_}
        return ""

    def _limit_hlasu(self, model: str) -> str:
        """Hlas ide len cez účet z nastavenia domu. Keď je vyčerpaný, odmietnutie prepne dom na jeho vlastný hlas."""
        if kardea_limity is None:
            return ""
        udaje = self._skus(kardea_limity.nacitaj, self._limity()) or {}
        return LIMIT if kardea_limity.stav(HLAS_UCTU[model], udaje, time.time())["stav"] == kardea_limity.VYCERPANE else ""

    def _hlas(self, data: dict, model: str, strop: float) -> str:
        """Hlas sa zaplatí za znaky, preto sa počíta hneď a nie až po odpovedi."""
        suma = _znakov(data.get("input")) * CENA_ZNAKU[model]
        if strop and (preco := self._nezmesti("hlas", suma, strop)):
            return preco
        d = self._riadok(time.strftime("%Y-%m-%d"), "hlas")
        d["pocet"] += 1
        d["cena"] = round(d["cena"] + suma, 8)
        self._uloz()
        return ""

    def _nezmesti(self, druh: str, suma: float, strop: float) -> str:
        """Veta, prečo sa cena novej otázky do sumy nezmestí, inak prázdny text."""
        self._zarataj_nedokoncene(HODINA)
        if round(self.mesiac() + self._odlozene() + suma, 8) <= strop:
            return ""
        # Zvyšok sumy smie minúť prepis reči, vždy len jeden naraz. Strážca hlasu prepne na miestny, až keď je minutá celá, a dom
        # by dovtedy nerozumel ani povelom.
        if druh == "prepis":
            self._zarataj_nedokoncene(BEZI)
            if not self._odlozene() and self.mesiac() < strop:
                return ""
        tento = time.strftime("%Y-%m")
        return STRATENE if any(STRATA in druhy for den, druhy in self._nacitaj().items() if den.startswith(tento)) else MINUTE

    def _odhad(self, model: str, data: dict) -> float:
        """Horná cena jednej odpovede podľa nastavenia, pri dlhej otázke jej násobok."""
        dolarov, za, _ = self._cennik().get(model) or ODHAD
        return round(dolarov * max(1, math.ceil(_velkost(data) / za)), 8)

    def _odlozene(self) -> float:
        return sum(r["suma"] for r in self.rezervy.values() if r["den"].startswith(time.strftime("%Y-%m")))

    def _zarataj_nedokoncene(self, vek: int) -> None:
        """Na čo odpoveď neprišla, to mohol poskytovateľ zaúčtovať. Ráta sa to ako minuté."""
        stare = [id_ for id_, r in self.rezervy.items() if not 0 <= time.time() - r["cas"] < vek]
        for id_ in stare:
            r = self.rezervy.pop(id_)
            d = self._riadok(r["den"], NEDOKONCENE)
            d["pocet"] += 1
            d["cena"] = round(d["cena"] + r["suma"], 8)
        if stare:
            self._uloz()

    def _cennik(self) -> dict:
        """Model -> dolárov, za koľko znakov alebo bajtov, najdlhšia odpoveď. None je model, ktorý nič nestojí."""
        if not self._ceny:
            try:
                for m in json.loads(NASTAVENIE.read_text(encoding="utf-8"))["model_list"]:
                    i = m.get("model_info") or {}
                    if i.get("ucet") and _druh(m["model_name"]) == "rozhovor":
                        self.ucty[m["model_name"]] = i["ucet"]
                    if kardea_limity and (sluzba := kardea_limity.sluzba_modelu(m)):
                        self.sluzby[m["model_name"]] = sluzba
                    if m["model_name"].endswith(VETA):
                        self._vety[m["model_name"]] = (str(m["litellm_params"]["mock_response"]), bool(i.get("jediny_ucet")))
                    self._ceny[m["model_name"]] = None if m["litellm_params"].get("mock_response") else (
                        float(i.get("strop_dolarov", ODHAD[0])), int(i.get("strop_za", ODHAD[1])), int(i.get("strop_vystup", ODHAD[2])))
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                self.ucty, self.sluzby, self._ceny = {}, {}, {}      # platí ODHAD
                _LOGGER.warning("Horné ceny modelov sa nedajú prečítať (%s)", type(e).__name__)
        return self._ceny

    def _strop(self) -> float | None:
        """Nula je výslovne bez stropu. None znamená, že sa to nedá zistiť, a platené volania vtedy stoja."""
        try:
            strop = float(json.loads(STROP.read_text(encoding="utf-8"))["strop"])
            if not 0 <= strop < math.inf:
                raise ValueError
        except FileNotFoundError:               # v poriadku len tam, kde strop nikdy nebol
            self._nacitaj()
            return 0.0 if self.znamy == 0 else None
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as e:
            _LOGGER.warning("Mesačný strop sa nedá prečítať (%s)", type(e).__name__)
            return None
        if strop:
            self._zapamataj(strop)
        else:
            self._skus(self._zapamataj, strop)  # bez stropu na súbore nákladov nič nestojí
        return strop

    def _zapamataj(self, strop: float) -> None:
        self._nacitaj()
        if strop == self.znamy and not self.strata:
            return
        if self.strata and strop:               # koľko sa minulo, sa už nezistí, ráta sa teda celá suma
            self._riadok(time.strftime("%Y-%m-%d"), STRATA).update(pocet=1, cena=strop)
        self.znamy, self.strata = strop, False
        self._uloz()

    def mesiac(self) -> float:
        """Koľko stál tento mesiac podľa miestneho času. V novom mesiaci je to samo nula."""
        return sum(d["cena"] for den, druhy in self._nacitaj().items() if den.startswith(time.strftime("%Y-%m"))
                   for d in druhy.values())

    # --- po odpovedi ---

    def _po(self, udaje: dict, ok: bool) -> None:
        parametre = udaje.get("litellm_params") or {}
        meta = parametre.get("metadata") or {}
        if meta.get(ZNACKA) == "strop" or udaje.get("mock_response") or parametre.get("mock_response"):
            return                              # odpovedala brána sama, nič to nestálo
        if str(udaje.get("model")) in CENA_ZNAKU:
            return                              # hlas je už zarátaný
        model = str(meta.get("model_group") or "")
        if self._cennik().get(model, ODHAD) is None:
            return                              # veta brány: nestála nič a o účte nič nehovorí
        self._nacitaj()
        druh = "skuska" if _je_skuska(meta) else _druh(model)
        id_ = meta.get(REZERVA, udaje.get("litellm_call_id"))
        r = self.rezervy.get(id_)
        d = self._riadok(r["den"] if r else time.strftime("%Y-%m-%d"), druh)
        if ok:
            self._cena(d, udaje, r["suma"] if r else self._odhad(model, {}) if self.znamy != 0 else 0)
            if r and not r["visi"]:
                del self.rezervy[id_]
        else:                                   # odložené ostáva: tú istú otázku ešte môže dostať náhradný účet
            d["zlyhalo"] += 1
            if r and _vyprsalo(udaje.get("exception")):
                r["visi"] = True
            if druh != "rozhovor":              # rozhovoru to zapíše _vyrad nižšie
                chyba = _povodna(udaje.get("exception"))
                self._skus(self._odmietnuty, model, _kod(chyba), chyba)
        if druh == "rozhovor":
            kod = 0 if ok else _kod(_povodna(udaje.get("exception"))) or self.zlyhania["kod"]
            if ok:
                self.vynechane.pop(self.ucty.get(model), None)
            else:
                self._vyrad(model, _kod(_povodna(udaje.get("exception"))))
            self.zlyhania = {"za_sebou": 0 if ok else self.zlyhania["za_sebou"] + 1, "kod": kod, "cas": int(time.time())}
        self._uloz()

    def _bez_odpovede(self, data: dict, chyba) -> None:
        """Neodpovedal ani náhradný účet. Odmietnutá otázka nič nestála, vypršaná možno áno, tá ostáva odložená."""
        id_ = (data.get("metadata") or {}).get(REZERVA)
        if (r := self.rezervy.get(id_)) and not r["visi"] and not _vyprsalo(chyba):
            del self.rezervy[id_]
            self._uloz()

    def _cena(self, d: dict, udaje: dict, horna: float) -> None:
        """Bez známej ceny sa so stropom ráta horná a `bez_ceny` povie, že súčet je len odhad."""
        cena, model = udaje.get("response_cost"), str(udaje.get("model") or "neznámy")
        d["pocet"] += 1
        if isinstance(cena, (int, float)) and cena > 0:
            d["cena"] = round(d["cena"] + float(cena), 8)
            return
        d["cena"] = round(d["cena"] + horna, 8)
        d["bez_ceny"] += 1
        self.modely = [*(m for m in self.modely if m != model), model][-5:]

    # --- súbor ---

    def _riadok(self, den: str, druh: str) -> dict:
        return self._nacitaj().setdefault(den, {}).setdefault(druh, dict(NOVY))

    def _nacitaj(self) -> dict:
        """Súbor, ktorý sa len práve nedá otvoriť, vyhodí chybu a nič ho neprepíše. Poškodený sa odloží nabok."""
        if self.dni is not None:
            return self.dni
        try:
            dane = json.loads(SUBOR.read_text(encoding="utf-8"))
            dni = {str(den): {str(k): {p: type(NOVY[p])(d[p]) for p in NOVY} for k, d in druhy.items()}
                   for den, druhy in dane["dni"].items()}
            rezervy = {str(k): {"den": str(r["den"]), "cas": float(r["cas"]), "suma": float(r["suma"]), "visi": bool(r["visi"])}
                       for k, r in dane.get("rezervy", {}).items()}
            modely, zlyhania = list(dane["modely"]), {k: int(dane["zlyhania"][k]) for k in self.zlyhania}
            znamy = dane.get("strop", 0.0)      # staršie vydanie strop nezapisovalo, bez jeho súboru vtedy žiadny nebol
            self.znamy, self.strata = None if znamy is None else float(znamy), bool(dane.get("strata"))
            self.modely, self.zlyhania, self.rezervy, self.dni = modely, zlyhania, rezervy, dni
        except FileNotFoundError:               # nový dom nemá ani strop; kde strop je, tam sa súčty stratili
            self.strata = STROP.exists()
            self.znamy, self.dni = None if self.strata else 0.0, {}
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as e:
            _LOGGER.warning("Doterajšie náklady na AI sú poškodené, odkladám ich nabok (%s)", type(e).__name__)
            os.replace(SUBOR, SUBOR.with_name(f"{SUBOR.name}.poskodeny-{time.strftime('%Y%m%d-%H%M%S')}"))
            self.znamy, self.strata, self.dni = None, True, {}
            self._uloz()                        # hneď, inak by dom po reštarte vyzeral ako nový
        return self.dni

    def zaloz(self) -> None:
        """Pri štarte zapíše, že nový dom je bez stropu. Neskôr by sa to nedalo odlíšiť od strateného súboru."""
        self._nacitaj()
        if not SUBOR.exists():
            self._uloz()

    def _uloz(self) -> None:
        """Naraz, aby ho strážca nikdy nevidel rozpísaný."""
        self.dni = dict(sorted(self._nacitaj().items())[-DNI:])
        docasny = SUBOR.with_name(f".{SUBOR.name}.{os.getpid()}")
        docasny.write_text(json.dumps({**({"vynechane": self.vynechane} if self.vynechane else {}),
                                       "dni": self.dni, "modely": self.modely, "zlyhania": self.zlyhania, "rezervy": self.rezervy,
                                       "strop": self.znamy, "strata": self.strata}, ensure_ascii=False), encoding="utf-8")
        os.replace(docasny, SUBOR)


strop = Strop()
if CustomLogger is not object:                  # len v bráne, v testoch nie
    strop._skus(strop.zaloz)
