"""Hlas asistentky: so súhlasom prirodzený, cez účet domácnosti. Keď sa do dvoch sekúnd neozve, tú istú vetu povie miestny.

Bez súhlasu `prirodzeny_hlas` sem stroj mozog nepošle nastavenie a z domu neodíde ani slovo. Hlas si z troch vyberie človek,
dovtedy hovorí miestny. Nebezpečenstvo hlási miestny hlas priamo, to rozhoduje modul hlas.

Ktorý poskytovateľ hovorí, tu nie je: z nastavenia príde cesta v bráne modelov, hotová požiadavka s miestom pre vetu a mená
hlasov. Posiela sa po vetách a zvuk sa púšťa hneď, ako prichádza. Kľúč brány ide odtiaľto len do hlavičky požiadavky. Do denníka
sa píše druh chyby, nikdy veta ani odpoveď, v ktorej by sa kľúč mohol zopakovať.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import struct
from array import array
from contextlib import aclosing

from homeassistant.components import tts
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)
DOMENA = "redimo_domov"
ENTITA, JAZYK = "tts.redimo_domov_hlas", "sk-SK"
VOLBA, MIESTNY = "input_select.redimo_domov_hlas", "miestny"    # modul hlas; ostatné možnosti sú mená hlasov z nastavenia
STROJ, JAZYK_STROJA = "tts.piper", "sk_SK"                      # miestny hlas
ZACNI, NAJVIAC_CAKAJ, MIESTNE = 2, 8, 20                        # sekundy: prvý zvuk, ďalší zvuk, miestny hlas
REZERVA = 0.7                                                   # čas pre miestny hlas, keď ďalšia veta nepríde
POKOJ = 300                                                     # po neúspechu sa päť minút neskúša a nečaká
KRATKA, DLHA = 25, 120                                          # znakov: za kratšou vetou by bola medzera, dlhšia príde neskoro
ZA_DEN = 30000                                                  # znakov, asi 500 viet: strop toho, čo môže deň stáť
NAJVIAC_ZVUKU = 40                                              # sekúnd na jednu vetu, potom sa model utne
NAJVIAC_BAJTOV = 8 << 20                                        # najviac údajov z brány na jednu vetu
# Jeden tvar pre všetky vety odpovede, nech ich povie ktokoľvek: 24 kHz, mono, 16 bitov. Dĺžka v hlavičke je neznáma, zvuk vzniká.
ZA_SEKUNDU = 48000
HLAVICKA = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 0xFFFFFFFF, b"WAVE", b"fmt ", 16, 1, 1, 24000, ZA_SEKUNDU, 2, 16, b"data",
                       0xFFFFFFFF)
TVAR = {"preferred_format": "wav", "preferred_sample_rate": 24000, "preferred_sample_channels": 1, "preferred_sample_bytes": 2}
CELE, DESATINNE = (1, 1, 24000, 16), (3, 1, 24000, 32)          # druh, kanály, rýchlosť, bity
VETA, MENO = "{veta}", "{hlas}"                                 # miesta v požiadavke
PORADIE = (MIESTNY, "prvý", "druhý", "tretí")
UKAZKA = re.compile(rf"({'|'.join(PORADIE)}) hlas: ", re.I)     # „Druhý hlas: …“ zaznie druhým, nech je vybraný ktorýkoľvek
KONIEC_VETY = re.compile(r"(?<=[^\s.]{3}[.!?…])\s+(?=\S)")      # nie za „25.“
ZNACKY = re.compile(r"[<>\[\]]")                                # model by ich zahral, namiesto toho, aby ich prečítal
RE_CESTA = re.compile(r"/[a-z0-9_/-]{1,80}")


class ChybaHlasu(Exception):
    """Text je náš, preto smie do denníka celý."""


def nacitaj_nastavenie(dane) -> dict | None:
    if dane is None:
        return None
    if not isinstance(dane, dict) or set(dane) != {"cesta", "hlavicky", "telo", "hlasy"}:
        raise ValueError("nastavenie prirodzeného hlasu má iné polia, než poznám")
    telo, hlasy, hlavicky = json.dumps(dane["telo"]), dane["hlasy"], dane["hlavicky"]
    if (not RE_CESTA.fullmatch(str(dane["cesta"])) or json.dumps(VETA) not in telo or json.dumps(MENO) not in telo
            or not isinstance(hlasy, dict) or not isinstance(hlavicky, dict) or not 1 <= len(hlasy) < len(PORADIE)
            or MIESTNY in hlasy or not all(isinstance(x, str) and x for d in (hlasy, hlavicky) for x in (*d, *d.values()))):
        raise ValueError("nastavenie prirodzeného hlasu sa nedá použiť")
    return dane


# --- text ------------------------------------------------------------------------------------------------------

def _casti(veta: str):
    while len(veta) > DLHA:
        kde = (max((m.end() for m in re.finditer(r"[,;:–] ", veta[:DLHA]) if m.end() > 30), default=0)
               or veta.rfind(" ", 30, DLHA) + 1 or DLHA)
        yield veta[:kde].rstrip()
        veta = veta[kde:].lstrip()
    if veta:
        yield veta


async def vety(prud):
    """Text, ako prichádza, po jednej vete. Krátke „Áno.“ ostane pri ďalšej, dlhá veta sa rozdelí tam, kde sa aj tak dýcha."""
    text = ""
    async for kus in prud:
        text += kus
        while m := next((m for m in KONIEC_VETY.finditer(text, KRATKA) if not text[m.end()].islower()), None):
            for cast in _casti(text[:m.start()].strip()):
                yield cast
            text = text[m.end():]
    for cast in _casti(text.strip()):
        yield cast


def _vypln(co, veta: str, hlas: str):
    """Požiadavka s vetou a hlasom na ich miestach."""
    if isinstance(co, dict):
        return {k: _vypln(v, veta, hlas) for k, v in co.items()}
    if isinstance(co, list):
        return [_vypln(x, veta, hlas) for x in co]
    return {VETA: veta, MENO: hlas}.get(co, co) if isinstance(co, str) else co


# --- zvuk ------------------------------------------------------------------------------------------------------

def _hlavicka(data: bytes) -> tuple | None:
    """(tvar, kde sa začína zvuk), alebo None, kým nie je celá. Čo nie je WAV, sú už samotné vzorky."""
    if len(data) < 4:
        return None
    if data[:4] != b"RIFF":
        return CELE, 0
    tvar, kde = None, 12
    while len(data) >= kde + 8:
        druh, dlzka = data[kde:kde + 4], int.from_bytes(data[kde + 4:kde + 8], "little")
        if druh == b"data":
            if tvar not in (CELE, DESATINNE):
                raise ChybaHlasu("zvuk má iný tvar, než poznám")
            return tvar, kde + 8
        if druh == b"fmt ":
            if len(data) < kde + 24:
                return None
            druh_vzoriek, kanaly, rychlost, _, _, bity = struct.unpack_from("<HHIIHH", data, kde + 8)
            tvar = druh_vzoriek, kanaly, rychlost, bity
        kde += 8 + dlzka + dlzka % 2
    if len(data) > 4096:
        raise ChybaHlasu("zvuk má iný tvar, než poznám")
    return None


async def vzorky(kusy):
    """Zvuk ako holé vzorky v našom tvare, tak ako prichádza."""
    zvysok, tvar = b"", None
    async with aclosing(kusy):
        async for kus in kusy:
            zvysok += kus
            if tvar is None:
                if (h := _hlavicka(zvysok)) is None:
                    continue
                tvar, zvysok = h[0], zvysok[h[1]:]
            if tvar == DESATINNE:
                cele, zvysok = zvysok[:len(zvysok) // 4 * 4], zvysok[len(zvysok) // 4 * 4:]
                von = array("h", (int(max(-1.0, min(1.0, x)) * 32767) for x in array("f", cele))).tobytes()
            else:
                von, zvysok = zvysok, b""
            if von:
                yield von


def _z_udalosti(riadok: bytes) -> bytes:
    """Zvuk z jedného riadku prúdu udalostí. Poskytovatelia ho volajú inak, vždy je však v base64."""
    if not riadok.startswith(b"data:") or not (telo := riadok[5:].strip()).startswith(b"{"):
        return b""
    udalost = json.loads(telo)
    d = next((x for x in (udalost.get("delta"), udalost.get("data")) if isinstance(x, dict)), udalost)
    return base64.b64decode(d.get("audio_data") or (d.get("data") if d.get("type") == "audio" else None) or "")


class Hlas:
    def __init__(self, hass):
        self.hass, self.nastavenie = hass, None
        self._sklad = Store(hass, 1, "redimo_domov_hlas")
        self._pokoj_do, self._den, self._znakov, self._maze = 0.0, None, 0, False

    async def spusti(self) -> None:
        try:
            self.nastavenie = nacitaj_nastavenie(await self._sklad.async_load())
        except (ValueError, KeyError, TypeError, AttributeError):
            _LOGGER.warning("Nastavenie prirodzeného hlasu je z inej verzie, nové pošle krok 09-moduly")

    @callback
    def nastav(self, dane) -> None:
        """Posiela ho stroj mozog. None: súhlas nie je alebo ho domácnosť odvolala. Platí to hneď, aj uprostred odpovede."""
        self.nastavenie, self._pokoj_do = nacitaj_nastavenie(dane), 0.0
        self._sklad.async_delay_save(lambda: self.nastavenie, 0)

    def vybrany(self) -> str:
        """Čím dom hovorí práve teraz. Hotový zvuk si Home Assistant ukladá pod týmto menom, preto sa pýta vždy znova."""
        volba = self.hass.states.get(VOLBA)
        ide = self.nastavenie and self.hass.loop.time() >= self._pokoj_do and self._dnes() < ZA_DEN
        return volba.state if ide and volba and volba.state in self.nastavenie["hlasy"] else MIESTNY

    def _dnes(self) -> int:
        den = dt_util.utcnow().astimezone(dt_util.get_default_time_zone()).date()
        if den != self._den:
            self._den, self._znakov = den, 0
        return self._znakov

    # --- odpoveď --------------------------------------------------------------------------------------------------

    async def zvuk(self, prud, vybrany: str):
        """Celá odpoveď ako jeden WAV. Hlavička ide až s prvým zvukom: keď nikto nič nepovie, má to byť chyba, nie ticho."""
        zaciatok = HLAVICKA
        async with aclosing(self._odpoved(prud, vybrany)) as kusy:
            async for kus in kusy:
                yield zaciatok + kus
                zaciatok = b""

    async def _odpoved(self, prud, vybrany: str):
        hra, nahradene = [0.0], False                       # hra[0]: dokedy hrá, čo už odišlo
        try:
            async for veta in vety(prud):
                hlas, ukazka = self._ktory(veta, vybrany)
                smie = self.nastavenie is not None and hlas in self.nastavenie["hlasy"]
                if smie and (ukazka or self.hass.loop.time() >= self._pokoj_do):
                    try:
                        async for kus in self._hraj(hra, self._z_internetu(hlas, veta)):
                            yield kus
                        self._pokoj_do = 0.0
                        continue
                    except Exception as e:
                        self._pokoj_do = self.hass.loop.time() + POKOJ
                        _LOGGER.warning("Prirodzený hlas sa neozval (%s), päť minút hovorí miestny",
                                        e if isinstance(e, ChybaHlasu) else type(e).__name__)
                nahradene, zaznelo = nahradene or hlas != MIESTNY, False
                try:
                    miestna = f"{ukazka} hlas teraz nejde." if ukazka and hlas != MIESTNY else veta
                    async for kus in self._hraj(hra, self._miestny(miestna), MIESTNE):
                        zaznelo = True
                        yield kus
                except Exception:                           # keď nejde ani miestny, je lepší pomalý hlas než žiadny
                    if zaznelo or not smie:
                        raise
                    async for kus in self._hraj(hra, self._z_internetu(hlas, veta), NAJVIAC_CAKAJ):
                        yield kus
        finally:
            if nahradene:
                self._zabudni()

    def _ktory(self, veta: str, vybrany: str) -> tuple:
        m = UKAZKA.match(veta)
        if m is None:
            return vybrany, None
        mena = (MIESTNY, *(self.nastavenie["hlasy"] if self.nastavenie else ()))
        ktory = PORADIE.index(m[1].lower())
        return (mena[ktory] if ktory < len(mena) else MIESTNY), m[1]

    async def _hraj(self, hra: list, zdroj, cas: float | None = None):
        """Zvuk jednej vety. Prvý musí prísť do dvoch sekúnd, ďalší skôr, než dohrá, čo už odišlo. Veta bez zvuku je chyba."""
        hodiny, spolu = self.hass.loop.time, 0
        async with aclosing(vzorky(zdroj)) as kusy:
            while spolu < NAJVIAC_ZVUKU * ZA_SEKUNDU:
                async with asyncio.timeout(cas or min(max(ZACNI, hra[0] - hodiny() - REZERVA), NAJVIAC_CAKAJ)):
                    kus = await anext(kusy, None)
                if kus is None:
                    break
                spolu += len(kus)
                hra[0] = max(hra[0], hodiny()) + len(kus) / ZA_SEKUNDU
                yield kus
        if not spolu:
            raise ChybaHlasu("prázdny zvuk")

    async def _miestny(self, veta: str):
        prud = tts.async_create_stream(self.hass, STROJ, JAZYK_STROJA, TVAR)
        prud.async_set_message(veta)
        async for kus in prud.async_stream_result():
            yield kus

    async def _z_internetu(self, hlas: str, veta: str):
        n, brana = self.nastavenie, self._brana()
        if self._dnes() + len(veta) > ZA_DEN:
            raise ChybaHlasu("dnes už odišlo najviac, koľko smie")
        self._znakov += len(veta)
        kluc, prislo, riadok = brana["api_key"], 0, b""
        # Každého poskytovateľa pustí brána cez inú hlavičku, kľúč je však vždy len jej. Ku poskytovateľovi nejde.
        # K adrese brány si Home Assistant dopisuje /v1, cesty k poskytovateľom sú však vedľa neho.
        async with async_get_clientsession(self.hass).post(
                brana["url"].rstrip("/").removesuffix("/v1") + n["cesta"],
                json=_vypln(n["telo"], ZNACKY.sub(" ", veta), n["hlasy"][hlas]), allow_redirects=False,
                headers={**n["hlavicky"], "Authorization": f"Bearer {kluc}", "x-goog-api-key": kluc}) as odpoved:
            if odpoved.status != 200:
                raise ChybaHlasu(f"brána modelov vrátila kód {odpoved.status}")
            async for kus in odpoved.content.iter_any():
                prislo += len(kus)
                if prislo > NAJVIAC_BAJTOV:
                    raise ChybaHlasu("odpoveď je priveľká")
                *riadky, riadok = (riadok + kus).split(b"\n")
                for r in riadky:
                    if zvuk := _z_udalosti(r):
                        yield zvuk

    def _brana(self) -> dict:
        """Spojenie s bránou modelov, ktoré má rozhovor. Domácnosť môže mať aj vlastné, to naše modely nepozná."""
        for zaznam in self.hass.config_entries.async_entries("litellm"):
            if any(str(p.data.get("model")).startswith("kardea-") for p in zaznam.subentries.values()):
                return zaznam.data
        raise ChybaHlasu("Home Assistant nie je spojený s bránou modelov")

    @callback
    def _zabudni(self) -> None:
        """Čo povedal miestny hlas namiesto vybraného, si Home Assistant uložil pod menom vybraného a prehral by to znova."""
        if not self._maze:
            self._maze = True
            async_call_later(self.hass, 15, self._zmaz)

    @callback
    def _zmaz(self, _cas) -> None:
        self._maze = False
        self.hass.async_create_task(self.hass.services.async_call("tts", "clear_cache", {}))


class HlasDomu(tts.TextToSpeechEntity):
    """Toto má asistentka nastavené ako svoj hlas, keď na to dala domácnosť súhlas."""
    _attr_name = "Redimo Domov: hlas"
    _attr_unique_id = "redimo_domov_hlas"
    _attr_default_language = JAZYK
    _attr_supported_languages = [JAZYK]
    _attr_supported_options = ["voice"]

    def __init__(self, hlas: Hlas):
        self._hlas, self.entity_id = hlas, ENTITA

    @property
    def default_options(self) -> dict:
        return {"voice": self._hlas.vybrany()}

    async def async_stream_tts_audio(self, request):
        return tts.TTSAudioResponse("wav", self._hlas.zvuk(request.message_gen, request.options.get("voice", MIESTNY)))


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([HlasDomu(hass.data[DOMENA].hlas)])
