"""Verejné otázky. Do dopytu sa nikdy nekopíruje text rozhovoru, ani jeho jednotlivé slová."""
import asyncio
import json
import re
from datetime import date

from .triedenie import _norm

SUHLAS = "hladanie_vo_svete"
VYPNUTE = "Vyhľadávanie na internete je vypnuté. Zapnúť ho môžete v súhlasoch domácnosti."
NEVIEM = "Teraz sa mi odpoveď nepodarilo overiť. Skúste to, prosím, neskôr."
MENY = {"dolara": "USD", "americkeho dolara": "USD", "dolaru": "USD", "usd": "USD", "ceskej koruny": "CZK",
        "libry": "GBP", "britskej libry": "GBP", "forintu": "HUF", "franku": "CHF", "zloteho": "PLN", "jenu": "JPY"}
KRAJINY = {"slovensko": ("Q214", "Slovensko"), "cesko": ("Q213", "Česko"), "rakusko": ("Q40", "Rakúsko"),
           "polsko": ("Q36", "Poľsko"), "madarsko": ("Q28", "Maďarsko"), "nemecko": ("Q183", "Nemecko"),
           "francuzsko": ("Q142", "Francúzsko"), "taliansko": ("Q38", "Taliansko"), "svet": ("Q2", "Svet")}
STRANY = {"Q821929": "Smer", "Q48844389": "Progresívne Slovensko", "Q96754424": "Hlas",
          "Q904070": "Kresťanskodemokratické hnutie", "Q220847": "Sloboda a Solidarita", "Q221480": "Slovenská národná strana"}
# Najprv posledné voľby, až potom výsledky. Ak chýbajú, staršie voľby ich nesmú nahradiť.
VOLBY = """SELECT ?datum ?strana ?kresla WHERE {
  { SELECT ?volby ?datum WHERE {
    ?volby wdt:P31 wd:Q4345493; wdt:P585 ?datum. FILTER(?datum <= NOW())
  } ORDER BY DESC(?datum) LIMIT 1 }
  ?volby p:P991 ?v. ?v ps:P991 ?strana; pq:P1410 ?kresla.
} ORDER BY DESC(?kresla) LIMIT 2"""


def tema(text):
    if len(text) > 160:
        return None
    veta = " ".join(_norm(text).strip(" .?!").split())
    veta = re.sub(r"^(?:(?:vyhladaj|najdi|zisti|povedz)(?:te)?(?: mi)?(?: na internete)?,? )", "", veta)
    if m := re.fullmatch(r"(?:(?:aky je|kolko je) )?(?:dnes )?(?:aktualny )?kurz (.+?)(?: dnes| v eurach)?", veta):
        if mena := MENY.get(m[1]):
            return "kurz", mena
    if re.fullmatch(r"kto vyhral (?:posledne )?(?:parlamentne )?volby(?: na slovensku)?", veta):
        return "volby", None
    if m := re.fullmatch(r"kolko (?:obyvatelov|ludi) ma (.+)", veta):
        if krajina := KRAJINY.get(m[1]):
            return "ludia", krajina
    return None


async def stiahni(hass, url, polia):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession
    async with async_get_clientsession(hass).get(
            url, params=polia, allow_redirects=False, auto_decompress=False,
            headers={"Accept-Encoding": "identity", "User-Agent": "RedimoDomov/1.0"}) as odpoved:
        if odpoved.status != 200 or odpoved.headers.get("Content-Encoding", "identity") != "identity":
            raise ValueError
        telo = bytearray()
        async for kus in odpoved.content.iter_chunked(4096):
            telo.extend(kus)
            if len(telo) > 32768:
                raise ValueError
        return json.loads(telo)


async def zdroj(hass, otazka, druhy):
    druh, co = otazka
    if druh == "kurz":
        if druhy:
            d = await stiahni(hass, "https://api.frankfurter.dev/v2/rate/EUR/" + co, {})
            if d["quote"] != co:
                raise ValueError
            hodnota = d["rate"]
        else:
            d = await stiahni(hass, "https://api.frankfurter.dev/v1/latest", {"base": "EUR", "symbols": co})
            hodnota = d["rates"][co]
        if d["base"] != "EUR" or type(hodnota) not in (int, float) or not 0 < hodnota < 100000:
            raise ValueError
        kurz = str(round(hodnota, 6)).replace(".", ",")
        return f"Podľa služby Frankfurter ku dňu {date.fromisoformat(d['date'])} je jedno euro {kurz} {co}."
    dopyt = VOLBY if druh == "volby" else (
        "SELECT ?pocet ?datum WHERE { wd:" + co[0] + " p:P1082 ?z. ?z ps:P1082 ?pocet; pq:P585 ?datum. "
        "FILTER(?datum <= NOW()) } ORDER BY DESC(?datum) LIMIT 1")
    d = await stiahni(hass, "https://query.wikidata.org/sparql", {"query": dopyt, "format": "json"})
    riadky = d["results"]["bindings"]
    riadok = riadky[0]
    datum = date.fromisoformat(riadok["datum"]["value"].split("T")[0])
    if druh == "volby":
        prvy, druhy = riadky
        if not 150 >= int(prvy["kresla"]["value"]) > int(druhy["kresla"]["value"]) > 0:
            raise ValueError
        vitaz = STRANY[prvy["strana"]["value"].removeprefix("http://www.wikidata.org/entity/")]
        return f"Podľa Wikidát v slovenských parlamentných voľbách z {datum} získala najviac kresiel strana {vitaz}."
    pocet = riadok["pocet"]["value"]
    if not re.fullmatch(r"[1-9][0-9]{0,10}", pocet):
        raise ValueError
    return f"Podľa Wikidát má {co[1]} k dátumu {datum} počet obyvateľov {pocet}."


async def odpoved(r, otazka, izba):
    for druhy, limit in ((False, 2), (True, 25)):
        if r.nastavenie(SUHLAS) is not True:
            return VYPNUTE
        async with r.zamok:
            dnes = str(r.teraz().date())
            zaznam = r.data.get("svet", {})
            pocet = zaznam.get("pocet", 0) if zaznam.get("den") == dnes else 0
            if pocet >= 40:
                return "Dnešný limit vyhľadávania sa minul. Skúste to zajtra."
            await r.zapis(svet={"den": dnes, "pocet": pocet + 1})
        try:
            async with asyncio.timeout(limit):
                if druhy and izba:
                    await r.dom.vybavenie.povedz(izba, "Moment, pozriem sa na to.", len_nahlas=True)
                if r.nastavenie(SUHLAS) is not True:
                    return VYPNUTE
                return await zdroj(r.hass, otazka, druhy)
        except Exception:
            # Chybu ani obsah cudzej stránky nečítame nahlas.
            continue
    return NEVIEM
