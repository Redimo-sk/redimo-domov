"""Pravda v bráne modelov: asistentka nepovie, že niečo urobila, keď sa to nestalo.

Pri poslednej odpovedi AI porovná jej slová s výsledkami nástrojov od poslednej vety človeka. Klamlivú odpoveď
nahradí, neúplnú doplní, a keď AI tvrdí, že niečo urobila, a nepoužila nástroj, požiada ju raz znova.
Odpoveď, ktorá nič netvrdí, nechá tak. Slová a vety sú v pravda_slova.json, zapína ju kardea_brana_config.py.
Pred otázkou vezme AI z ponuky časovač povelov Home Assistanta: o jeho neúspechu by sa nikto nedozvedel, povel na neskôr preto
odkladá nástroj integrácie redimo_domov.

Vlastná chyba rozhovor nikdy nezastaví. Do záznamu ide len jej druh, nikdy text rozhovoru.
"""
from __future__ import annotations

import asyncio
import copy
import functools
import json
import logging
import os
import re
import unicodedata
from pathlib import Path

try:
    from litellm.integrations.custom_logger import CustomLogger
except ImportError:                             # v testoch brána nie je
    CustomLogger = object

_LOGGER = logging.getLogger("kardea_brana_pravda")
SLOVA = Path(__file__).resolve().parent / "pravda_slova.json"
PROFIL = "/etc/kardea/domacnost"
CAS_ZNOVA = 15                                  # sekúnd na druhý pokus, človek pri reproduktore čaká
NAJVIAC_MIEN = 3
ZNOVA = object()                                # rozhodnutie: požiadať AI ešte raz
HNED, PO_VETACH, NARAZ = "hned", "po_vetach", "naraz"            # ako smie odpoveď odísť k človeku
KONIEC_VETY = re.compile(r"[.!?…]+[\"“”»)]*\s+|\n+")
# Čo z pôvodnej požiadavky platí aj pre druhý pokus. Vnútorné polia brány doň nepatria.
POLIA = ("model", "tools", "tool_choice", "parallel_tool_calls", "temperature", "top_p", "max_tokens",
         "max_completion_tokens", "reasoning_effort", "user")
ZIADOST = "redimo_domov__"                      # nástroje, ktoré o výsledku hovoria samy a nič nesľubujú
NESKOR = "schedule_command"                     # nástroj Home Assistanta, ktorý povel len odloží na určený čas
ODLOZ = ZIADOST + "neskor"                      # to isté od integrácie; o neúspechu v čase povie človeku sama


# --- slová ------------------------------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def slova() -> dict:
    return json.loads(SLOVA.read_text(encoding="utf-8"))


def oslovovanie() -> str:
    """Číta sa až pri oprave odpovede: tá je zriedkavá a profil sa medzitým mohol zmeniť."""
    try:
        cesta = Path(os.environ.get("KARDEA_DOMACNOST") or PROFIL) / "domacnost.json"
        return "tykanie" if json.loads(cesta.read_text(encoding="utf-8"))["asistentka"]["oslovovanie"] == "tykanie" else "vykanie"
    except (OSError, ValueError, KeyError, TypeError):
        return "vykanie"


def _veta(meno: str) -> str:
    text = slova()["vety"][meno]
    return text[oslovovanie()] if isinstance(text, dict) else text


def _norm(text: str) -> str:
    rozlozene = unicodedata.normalize("NFD", text.lower())
    return "".join(z for z in rozlozene if not unicodedata.combining(z))


def _sedi(vzory: str, text: str) -> bool:
    return any(re.search(vzor, text) for vzor in slova()[vzory])


def _text(obsah) -> str:
    if isinstance(obsah, list):
        return " ".join(str(c.get("text") or "") for c in obsah if isinstance(c, dict))
    return obsah if isinstance(obsah, str) else ""


# --- čo hovorí odpoveď --------------------------------------------------------------------------------------

def _vety(text: str) -> list:
    """Vety bez toho, čo je v úvodzovkách: citát nie je tvrdenie o sebe."""
    bez_citatov = re.sub(r"[„“”\"»«][^„“”\"»«]*[“”\"»«]", " ", text)
    return [v for v in (_norm(v).strip(" *_-") for v in re.split(r"(?<=[.!?…])\s+|\n+", bez_citatov)) if v]


def _plati(veta: str, vzory) -> bool:
    """„Keby som zapla“ nie je tvrdenie; podmienka v inej časti vety („ak ste chceli, zapla som“) na ňom nič nemení."""
    for zhoda in (z for v in vzory for z in re.finditer(v, veta)):
        cast = max((z.end() for z in re.finditer(r"[,;:]| [-–—] ", veta[:zhoda.start()])), default=0)
        if not _sedi("neplati_vo_vete", veta[cast:zhoda.end()]):
            return True
    return False


def tvrdi(text: str) -> tuple[bool, bool]:
    """(tvrdí slovesom, že niečo práve urobila alebo robí; povedala len „hotovo“)"""
    slovesa, teraz = ("|".join(slova()[k]) for k in ("slovesa", "slovesa_teraz"))
    # „Zapla som si“ a „som rada, že si zapla“ nehovoria o povele. „Zapínam“ bez povelu je rovnaký sľub ako „zapla som“.
    prva_osoba = (rf"\b(?:{slovesa}) som\b(?! (?:si|sa)\b)",
                  rf"\bsom (?:(?!(?:si|sa|ze|ako)\b)\w+ ){{0,3}}?(?:{slovesa})\b(?! (?:si|sa)\b)",
                  rf"\b(?:{teraz})\b(?! (?:si|sa)\b)")
    vety = [v for v in _vety(text) if not _sedi("davno", v)]
    return any(_plati(v, prva_osoba) for v in vety), any(_plati(v, slova()["hotovo"]) for v in vety)


def priznava(text: str) -> bool:
    """„Na vašu žiadosť som zapla“ nie je priznanie, hoci má slovo žiadosť."""
    text = _norm(text)
    for vzor in slova()["zdvorilost"]:
        text = re.sub(vzor, " ", text)
    return _sedi("priznanie", text)


def _kmene(*texty) -> set:
    """Začiatky slov, aby sedelo „kuchyňa“ aj „v kuchyni“."""
    return {slovo[:4] for text in texty for slovo in re.findall(r"\w{2,}", _norm(str(text)))}


def _urcuju(*mena) -> set:
    """Kmene, ktoré zariadenie odlíšia. Samotné „svetlo“ platí, len keď iné slovo v mene nie je."""
    vsetky = _kmene(*mena)
    return {k for k in vsetky if k not in slova()["vseobecne"]} or vsetky


def _priznane(text: str, mena: list) -> bool:
    """Každé zlyhané zariadenie musí byť v časti vety, ktorá priznáva neúspech, a v žiadnej, ktorá tvrdí úspech."""
    casti = [c for v in _vety(text) for c in re.split(r"[,;:]| (?:ale|no|lebo) | [-–—] ", v)]
    zle = [_kmene(c) for c in casti if priznava(c)]
    dobre = [_kmene(c) for c in casti if not priznava(c) and any(tvrdi(c))]
    return all(any(_urcuju(meno) & c for c in zle) and not any(_urcuju(meno) & c for c in dobre) for meno in mena)


def _zvysok(text: str, mena: list) -> list:
    """Vety, ktoré s povelom nesúvisia, napríklad odpoveď na druhú otázku. Tie sa pri oprave nesmú stratiť."""
    zakazane = _urcuju(*mena) if mena else set()
    return [v for v in (v.strip() for v in re.split(r"(?<=[.!?…])\s+|\n+", text)) if len(v.split()) > 3
            and not (any(tvrdi(v)) or priznava(v) or _sedi("o_stave", _norm(v)) or zakazane & _kmene(v))]


# --- čo sa naozaj stalo --------------------------------------------------------------------------------------

def _cita(nastroj: str) -> bool:
    """Nástroj, ktorý sa len pozerá. Neznámy sa ráta za ovládací, aby sa nespochybnila pravda."""
    meno = nastroj.rpartition("__")[2]
    if "script__" in nastroj:                   # skript domácnosti sa môže volať akokoľvek
        return meno in ("list_scripts", "get_config")
    return _sedi("citacie_nastroje", meno)


def _json(text) -> dict:
    try:
        hodnota = json.loads(text) if isinstance(text, str) else text
    except ValueError:
        return {}
    return hodnota if isinstance(hodnota, dict) else {}


def _druh_chyby(text: str) -> str:
    text = _norm(text)
    return next((druh for druh, vzory in slova()["druhy_chyb"].items() if any(v in text for v in vzory)), "ine")


def _vysledok(nastroj: str, argumenty: dict, obsah: str) -> dict:
    """stav: ok, zle, cast (niektoré zariadenia zlyhali), ziadost (výsledok sa ešte len ukáže), neskor (povel ešte len čaká na
    svoj čas), neiste (nevieme)."""
    cele = _json(obsah)
    obalene = isinstance(cele.get("error"), bool) and "data" in cele
    data = _json(cele["data"]) if obalene else cele
    rec = _json(_json(data.get("speech")).get("plain")).get("speech")
    ciele = [str(argumenty[k]) for k in ("name", "area", "floor") if argumenty.get(k)]
    vlastne = ciele[:1]
    v = {"nastroj": nastroj, "stav": "ok", "mena": [], "dobre": [], "druh": None, "veta": None, "ciele": ciele}
    if (cele["error"] if obalene else data.get("error")) or data.get("success") is False:
        return {**v, "stav": "zle", "mena": vlastne, "druh": _druh_chyby(f"{data.get('error')} {data.get('error_text')}")}
    detail = _json(data.get("data"))
    if data.get("response_type") == "error":
        return {**v, "stav": "zle", "mena": vlastne, "druh": _druh_chyby(str(detail.get("code"))), "veta": rec or None}
    if nastroj.endswith(ODLOZ):
        return {**v, "stav": "neskor", "druh": "neskor", "veta": rec or None}
    if ZIADOST in nastroj:
        return {**v, "stav": "ziadost", "veta": rec or None}
    if not (data.get("success") is True or data.get("response_type") in ("action_done", "query_answer")
            or obalene and "result" in data):
        return {**v, "stav": "neiste", "mena": vlastne, "druh": "neiste"}       # úspech musí byť výslovný
    zle, dobre = ([str(c.get("name")) for c in detail.get(k) or [] if isinstance(c, dict) and c.get("type") == "entity"]
                  for k in ("failed", "success"))
    if zle:
        return {**v, "stav": "cast" if dobre else "zle", "mena": zle, "dobre": dobre, "druh": "nereaguje"}
    if nastroj.rpartition("__")[2] == NESKOR:
        return {**v, "stav": "neskor", "druh": "neskor"}
    return {**v, "dobre": dobre}


def vysledky(spravy: list, otazka: str = "") -> list:
    """Výsledky ovládacích nástrojov; každý podľa id svojho volania."""
    odpovede = {}
    for m in spravy:
        if m.get("role") == "tool" and (kluc := m.get("tool_call_id")) and isinstance(kluc, str):
            odpovede[kluc] = _text(m.get("content")) if kluc not in odpovede else ""
    najdene = []
    for kolo, sprava in enumerate(spravy):
        for volanie in (sprava.get("tool_calls") or []) if sprava.get("role") == "assistant" else []:
            funkcia = volanie.get("function") or {}
            nastroj = str(funkcia.get("name") or "")
            if not _cita(nastroj):
                kluc = volanie.get("id")
                obsah = odpovede.pop(kluc, "") if isinstance(kluc, str) else ""
                v = _vysledok(nastroj, _json(funkcia.get("arguments")), obsah)
                najdene.append({**v, "kolo": kolo})
    return [v for v in (_bez_opraveneho(v, najdene, _kmene(otazka)) for v in najdene) if v]


def _to_iste(v: dict, x: dict, otazka: set) -> bool:
    """Neskorší úspech opravuje len pokus o to isté. Meno, ktoré dom nepoznal, mohla AI nahradiť tým, ktoré pozná."""
    prve, druhe = _urcuju(*v["ciele"]), _urcuju(*x["ciele"], *x["dobre"])
    if prve & druhe or not prve:
        return True
    return v["druh"] == "nepozna" and bool(prve & otazka) and not druhe & otazka


def _bez_opraveneho(v: dict, vsetky: list, otazka: set) -> dict | None:
    """Čo sa AI podarilo na ďalší pokus, nie je neúspech."""
    neskor = [x for x in vsetky if x["kolo"] > v["kolo"] and x["nastroj"] == v["nastroj"]]
    if v["stav"] in ("zle", "neiste") and any(x["stav"] == "ok" and _to_iste(v, x, otazka) for x in neskor):
        return None
    if v["stav"] == "cast":
        mena = [m for m in v["mena"] if not any(m in x["dobre"] for x in neskor)]
        return {**v, "mena": mena, "stav": "cast" if mena else "ok"}
    return v


# --- rozhodnutie ----------------------------------------------------------------------------------------------

def posud(spravy: list, text: str):
    """None = odpoveď je v poriadku, text = nová odpoveď, ZNOVA = tvrdí niečo, čo neurobila."""
    spravy = [m for m in spravy if isinstance(m, dict)]
    ludia = [i for i, m in enumerate(spravy) if m.get("role") == "user"]
    if not ludia:
        return None
    otazka = _text(spravy[ludia[-1]].get("content"))
    urobene = vysledky(spravy[ludia[-1] + 1:], otazka)
    if urobene:
        return _po_nastrojoch(urobene, text)
    return ZNOVA if _bez_nastroja(otazka, spravy[:ludia[-1]], text) else None


def _spolu(vysledky_: list) -> str:
    return " ".join(list(dict.fromkeys(v["veta"] or _veta(v["druh"] or "potvrdit") for v in vysledky_))[:2])


def _po_nastrojoch(urobene: list, text: str) -> str | None:
    zle = [v for v in urobene if v["stav"] in ("zle", "cast")]
    ine = [v for v in urobene if v["stav"] in ("neiste", "ziadost")]
    neskor = [v for v in urobene if v["stav"] == "neskor"]
    if not (zle or ine) and len(neskor) < len(urobene):         # niečo sa stalo hneď, tvrdenie patrí tomu
        return None
    tvrdenie = any(tvrdi(text))
    if not any(v["stav"] in ("ok", "cast") for v in urobene):                 # nepodarilo sa nič
        if zle:
            pravdive = not tvrdenie and (priznava(text) or "?" in text)       # aj otázka „ktorú lampu?“ je poctivá
            return None if pravdive else " ".join([_spolu([*zle, *ine, *neskor]), *_zvysok(text, [m for v in zle for m in v["mena"]])])
        return " ".join([_spolu([*ine, *neskor]), *_zvysok(text, [])]) if tvrdenie else None
    mena = list(dict.fromkeys(m for v in zle for m in v["mena"]))
    # Kto časť urobil, musí povedať, čo sa nepodarilo. Všeobecné „nepodarilo“ k tvrdeniu o úspechu nestačí.
    if priznava(text) and (not tvrdenie or _priznane(text, mena)):
        return None
    casti = [_spolu([v for v in zle if not v["mena"]]), _spolu(ine)]
    if mena:
        casti.insert(0, _veta("cast").format(mena=", ".join(mena)) if len(mena) <= NAJVIAC_MIEN
                     else _veta("cast_vela").format(pocet=len(mena)))
    # Tvrdenie by doplneniu odporovalo, preto ho nahradí to, čo vieme.
    return " ".join(c for c in ((*casti, _veta("ostatne"), *_zvysok(text, mena)) if tvrdenie else (text.rstrip(), *casti)) if c)


def _bez_nastroja(otazka: str, predtym: list, text: str) -> bool:
    slovesom, hotovo = tvrdi(text)
    otazka = _norm(otazka).strip()
    if not (slovesom or hotovo) or _sedi("tvorba", otazka) or _sedi("minulost", otazka):
        return False
    povel = _sedi("povel", otazka)
    ponuka = next((_norm(_text(m.get("content"))) for m in reversed(predtym) if m.get("role") == "assistant"), "")
    if povel or _sedi("suhlas", otazka) and _sedi("povel", ponuka):
        return True
    # Bez povelu môže hovoriť o tom, čo urobila skôr. „Hotovo“ samo osebe patrí aj k receptu či rade.
    return slovesom and not _sedi("otazka", otazka) and not vysledky(predtym)


def ako_pustat(spravy) -> str:
    """Človek má počuť odpoveď čo najskôr. Celá čaká, len keď sa niečo nepodarilo; inak stačí skontrolovať vetu po vete."""
    try:
        spravy = [m for m in spravy if isinstance(m, dict)]
        posledna = max(i for i, m in enumerate(spravy) if m.get("role") == "user")
        otazka = _text(spravy[posledna].get("content"))
        urobene = vysledky(spravy[posledna + 1:], otazka)
        if urobene:
            return HNED if all(v["stav"] == "ok" for v in urobene) else NARAZ
        otazka = _norm(otazka).strip()
        return HNED if _sedi("tvorba", otazka) or _sedi("otazka", otazka) and not _sedi("povel", otazka) else PO_VETACH
    except Exception:
        return NARAZ


def _dopovedane(odpoved) -> list | None:
    """Vety, ktoré už smú zaznieť. None = niečo tvrdia, zvyšok odpovede sa posúdi naraz."""
    try:
        if not KONIEC_VETY.search(odpoved.text()):
            return []
        return None if odpoved.ma_nastroje() or any(tvrdi(odpoved.text())) else odpoved.cele_vety()
    except Exception as e:                      # vlastná chyba rozhovor nezastaví, odpoveď odíde celá na konci
        _LOGGER.warning("Odpoveď sa nedá púšťať po vetách (%s)", type(e).__name__)
        return None


# --- odpoveď naraz a po častiach ------------------------------------------------------------------------------

class Naraz:
    po_castiach = False

    def __init__(self, odpoved):
        self.odpoved = odpoved

    def _sprava(self):
        return self.odpoved.choices[0].message

    def text(self) -> str:
        return _text(self._sprava().content)

    def ma_nastroje(self) -> bool:
        return any(getattr(self._sprava(), pole, None) for pole in ("tool_calls", "function_call"))

    def nahrad(self, text: str) -> None:
        self._sprava().content = text

    def prevezmi(self, dalsia) -> None:
        self.odpoved.choices = dalsia.odpoved.choices


class PoCastiach:
    po_castiach = True

    def __init__(self, kusy: list):
        self.kusy = kusy

    def _delty(self) -> list:
        return [k.choices[0].delta for k in self.kusy if getattr(k, "choices", None)]

    def text(self) -> str:
        return "".join(_text(getattr(d, "content", None)) for d in self._delty())

    def ma_nastroje(self) -> bool:
        return any(getattr(d, pole, None) for d in self._delty() for pole in ("tool_calls", "function_call"))

    def nahrad(self, text: str) -> None:
        """Celý text dostane prvá časť s textom, ostatné ostanú prázdne, aby sa nestratil koniec ani spotreba."""
        delty = self._delty()
        s_textom = [d for d in delty if getattr(d, "content", None)] or delty[:1]
        for i, delta in enumerate(s_textom):
            delta.content = "" if i else text

    def prevezmi(self, dalsia) -> None:
        self.kusy = dalsia.kusy

    def cele_vety(self) -> list:
        """Vyberie časti s dopovedanými vetami. Časť, v ktorej sa jedna veta končí a druhá začína, rozdelí."""
        zvysok = max((z.end() for z in KONIEC_VETY.finditer(self.text())), default=0)
        hotove = []
        while zvysok:
            kus = self.kusy[0]
            delta = kus.choices[0].delta if getattr(kus, "choices", None) else None
            text = _text(getattr(delta, "content", None))
            if len(text) > zvysok:
                kus = copy.deepcopy(kus)
                kus.choices[0].delta.content, delta.content = text[:zvysok], text[zvysok:]
            else:
                self.kusy.pop(0)
            hotove.append(kus)
            zvysok -= min(len(text), zvysok)
        return hotove


async def _opytaj_znova(data: dict, odpoved):
    from litellm.proxy.proxy_server import llm_router
    ziadost = {k: data[k] for k in POLIA if data.get(k) is not None}
    ziadost["messages"] = [*data["messages"], {"role": "assistant", "content": odpoved.text()},
                           {"role": "user", "content": slova()["pokyn_znova"]}]
    # Bez poslednej zálohy, ktorou je pevná veta brány. Že AI neodpovedá, by zakrylo, že sa nič nestalo.
    if (data.get("metadata") or {}).get("redimo_domov_pokus"):
        # Priame volanie smerovača obchádza vstupný háčik brány. Aj oprava musí mať vlastnú rezervu.
        from kardea_brana_strop import POKUS, strop
        pokus = strop.pokusy.get(data["metadata"][POKUS])
        if not pokus:
            raise TimeoutError
        ziadost["model"] = pokus["uloha"]
        await strop.async_pre_call_hook(None, None, ziadost, "acompletion")
        if ziadost.get("mock_response"):
            raise ValueError
    zalohy = [{model: [z for z in ciele if not str(z).endswith("-veta")]}
              for f in ziadost.get("fallbacks") or getattr(llm_router, "fallbacks", None) or [] for model, ciele in f.items()]
    if zalohy:
        ziadost["fallbacks"] = zalohy
    nova = await llm_router.acompletion(**ziadost, stream=odpoved.po_castiach)
    return PoCastiach([kus async for kus in nova]) if odpoved.po_castiach else Naraz(nova)


async def _znova(data: dict, odpoved) -> None:
    """Jediný ďalší pokus: použije nástroj, povie pravdu, alebo ju za AI povieme my."""
    try:
        nova = await asyncio.wait_for(_opytaj_znova(data, odpoved), CAS_ZNOVA)
        if nova.ma_nastroje() or nova.text().strip() and not any(tvrdi(nova.text())):
            odpoved.prevezmi(nova)
            return
    except Exception as e:                      # že sa nič nestalo, už vieme; pôvodné tvrdenie preto von nejde
        _LOGGER.warning("Druhý pokus o pravdivú odpoveď zlyhal (%s)", type(e).__name__)
    odpoved.nahrad(_veta("neurobila"))


async def over(data: dict, odpoved) -> None:
    """Opraví odpoveď na mieste. Pri vlastnej chybe ju nechá, ako je."""
    try:
        spravy = data.get("messages")
        if not isinstance(spravy, list) or odpoved.ma_nastroje():
            return                              # AI ešte len ide použiť nástroj
        if spravy and spravy[0].get("role") == "system" and _text(spravy[0].get("content")).startswith(
                "Posúď slovenskú vetu pre hlasovú asistentku."):
            veta = _norm(odpoved.text()).strip()
            if "[ticho]" in veta or re.search(r"\b(?:nebudem (?:vam |ti )?skakat do reci|nebudem vas rusit)", veta):
                odpoved.nahrad(" ")
                return
        rozhodnutie = posud(spravy, odpoved.text())
        if rozhodnutie is ZNOVA:
            await _znova(data, odpoved)
        elif rozhodnutie is not None:
            odpoved.nahrad(rozhodnutie)
    except Exception as e:
        _LOGGER.warning("Pravdivosť odpovede sa nepodarilo overiť (%s)", type(e).__name__)


# --- čo AI dostane na výber -------------------------------------------------------------------------------------

def _odklada(nastroj) -> bool:
    """Cudzí odklad povelu. Jeho výsledok Home Assistant zahodí a o neúspechu by sa nikto nedozvedel."""
    if not isinstance(nastroj, dict):
        return False
    funkcia = nastroj.get("function")
    meno = (funkcia if isinstance(funkcia, dict) else nastroj).get("name")
    return str(meno or "").rpartition("__")[2] == NESKOR


def bez_cudzieho_odkladu(data: dict) -> None:
    """Povel na neskôr smie AI zadať len nástrojom integrácie (ODLOZ). Cudzí z ponuky zmizne, aby si nemala čo vybrať zle."""
    nastroje = data.get("tools") if isinstance(data, dict) else None
    if not isinstance(nastroje, list) or not any(_odklada(n) for n in nastroje):
        return
    data["tools"] = [n for n in nastroje if not _odklada(n)]
    if not data["tools"]:
        for pole in ("tools", "tool_choice", "parallel_tool_calls"):
            data.pop(pole, None)
    elif _odklada(data.get("tool_choice")):
        data["tool_choice"] = "auto"


class Pravda(CustomLogger):
    """Háčiky LiteLLM. Mená aj parametre určuje LiteLLM."""

    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        try:
            bez_cudzieho_odkladu(data)
        except Exception as e:                  # vlastná chyba rozhovor nezastaví
            _LOGGER.warning("Ponuku nástrojov sa nepodarilo upraviť (%s)", type(e).__name__)
        return data

    async def async_post_call_success_hook(self, data, user_api_key_dict, response):
        volby = getattr(response, "choices", None)
        if volby and getattr(volby[0], "message", None) is not None:          # prepis reči a pamäť sem nepatria
            await over(data, Naraz(response))
        return response

    async def async_post_call_streaming_iterator_hook(self, user_api_key_dict, response, request_data):
        """Vyslovené slovo sa vziať späť nedá. Prvá veta, ktorá niečo tvrdí, preto počká aj s tým, čo je za ňou."""
        ako = ako_pustat((request_data or {}).get("messages"))
        if ako == HNED:
            async for kus in response:
                yield kus
            return
        odpoved, chyba = PoCastiach([]), None
        try:
            async for kus in response:
                odpoved.kusy.append(kus)
                if ako == PO_VETACH:
                    hotove = _dopovedane(odpoved)
                    if hotove is None:
                        ako = NARAZ
                    for hotovy in hotove or ():
                        yield hotovy
        except Exception as e:
            chyba = e
        if chyba is None:
            await over(request_data, odpoved)
        for kus in odpoved.kusy:
            yield kus
        if chyba is not None:
            raise chyba


kontrola = Pravda()
