#!/usr/bin/env python3
"""Strážca hlasu: rozumie dom práve teraz povelom a vie odpovedať? Čo sa zaseklo, opraví.

  kardea_strazca.py raz    jedna kontrola; každých päť minút ju spustí redimo-domov-strazca.timer
  kardea_strazca.py stav   kedy bežala naposledy a čo teraz nejde; nič nemení
  kardea_strazca.py kontrola    prijme výsledok nočnej kontroly domu, aby ho modul samokontrola vedel povedať
  kardea_strazca.py straz       prijme výsledok dennej stráže počítača (rd/straz.py), rovnako

Vyskúša Home Assistant, slovenské povely a bránu modelov a jednu krátku vetu naozaj povie a prepíše. Nič z toho neopustí dom
a nič nestojí. Po troch neúspechoch za sebou reštartuje len to, čo je v OPRAVY, najviac dvakrát za deň. Keď to nepomôže,
napíše jednu vetu, čo nejde a čo ide ďalej, a po oprave druhú. V noci počká do rána. Kým sa na dome pracuje, beží záloha alebo
nejde internet, nereštartuje nič: bez internetu by sa reštartovaný doplnok nemusel rozbehnúť.

Keď asistentka prepisuje reč cez účet AI a nejde internet, brána alebo sa minula mesačná suma, dá jej miestny prepis, aby
povely fungovali ďalej, a potom jej vráti pôvodný. Prenáša aj náklady na AI a ich strop (kardea_naklady.py).

Rozhovor s poskytovateľom AI stojí peniaze. Vyskúša ho najviac raz za hodinu a len vtedy, keď to človek na stránke Domov zapne.
Neplatný kľúč a minutý kredit pozná aj bez toho, z rozhovorov, ktoré sa nepodarili.

`raz` vypíše jednu vetu. `stav` vypíše JSON zoznam {"id", "ok", "co", "rada", "povedane"}. `kontrola` aj `straz` čítajú zo vstupu
{"cas", "nalezy": [{"co", "rada"}]}. Kód 0 = prebehlo, 1 = kontrola nebeží alebo sa výsledok nedá uložiť, 2 = chybné použitie,
3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
import contextlib
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
import kardea_limity
import kardea_naklady as naklady
from kardea_brana_config import CIEL, NEVIE_SA
from kardea_ha_pokoj import je_noc
from kardea_ha_povely import HLAS, HLAS_DOMU, PREPIS, _stroj, skuska
from kardea_ha_priprava import ETC, ChybaHa, ChybaTokenu, Ha, _doplnok_info
from kardea_ha_rozhovor import MODEL, MODEL_PREPIS, NAHRADA, _asistentka, _nastav_asistentku, ponuka
from kardea_ha_upozornenie import do_telefonu

MODUL = "samokontrola"
STAV = Path("/var/lib/kardea/strazca.json")
KONTROLA = Path("/var/lib/kardea/kontrola.json")
STRAZ_POCITACA = Path("/var/lib/kardea/straz-pocitaca.json")     # výsledok dennej stráže počítača, každú štvrťhodinu
SIET = Path("/var/lib/redimo-siet/stav.json")       # píše ho služba siete, ktorá hovorí s cudzími domami
VERZIA = Path("/opt/kardea/VERZIA")                # zapisuje ju krok 09-moduly
UDRZBA = Path("/run/redimo-domov-udrzba")         # dokedy sa na dome pracuje; píše ho rd/kroky/__init__.py
ZALOHA_OD = ETC / "zaloha_od"                      # kedy sa začína nočná záloha strojov; píše ho krok 12-zalohy
ZALOHA_TRVA = 2 * 3600
BRANA = "http://127.0.0.1:4000"
JEDNOTKA = "kardea-litellm.service"
INTERNET = ("https://www.home-assistant.io", "https://deb.debian.org")        # jedna stránka mimo prevádzky nie je výpadok

# Pevný zoznam opráv. Nič iné sa odtiaľto nikdy nereštartuje. Home Assistant stráži a reštartuje jeho vlastný Supervisor.
OPRAVY = {"brana": JEDNOTKA, "hlas": HLAS[0], "prepis": PREPIS[0]}
NEUSPECHOV, OPRAV_ZA_DEN = 3, 2
HODINA, DEN = 3600, 86400
MEDZI_OPRAVAMI = 900                               # po neúspešnej oprave dostane služba čas, kým sa skúsi druhá
NABEH, PAUZA = 120, 5                              # sekundy, za ktoré má reštartovaná služba odpovedať, a ako často sa pýtať
CERSTVE = 1800                                     # staršia kontrola znamená, že strážca nebeží
NADPIS, NADPIS_AI, ID = "Hlas domácnosti", "Náklady na AI", "redimo_domov_strazca"
NADPIS_LIMITY = "Limity služieb"
VOLBA, STROP_AI = "input_boolean.redimo_domov_samokontrola_", "input_number.redimo_domov_samokontrola_strop_ai"
VYBER_HLASU = "input_select.redimo_domov_hlas"
ZAPIS = "redimo_domov_samokontrola_zapis"          # udalosť, z ktorej si modul samokontrola pamätá stav
RADA = "Spustite krok 08-hlas."

MENA = {"ha": "Home Assistant", "povely": "slovenské povely", "hlas": "miestny hlas", "prepis": "miestny prepis reči",
        "brana": "voľný rozhovor", "ai": "voľný rozhovor", "ucet": "spojenie s poskytovateľom AI"}
TICHE = {"ha", "ucet"}                             # o prvom povie veta po návrate, druhé človek pozná ako výpadok internetu
POSKYTOVATELIA = {"mistral": "api.mistral.ai", "openai": "api.openai.com"}    # kam ide prepis reči cez účet domácnosti
AI_KODY = {401: "poskytovateľ AI odmieta kľúč domácnosti", 403: "poskytovateľ AI odmieta otázky domácnosti",
           402: "účet u poskytovateľa AI nemá kredit alebo sa minul jeho limit", 429: "účet u poskytovateľa AI dosiahol limit"}
ZVUK = {"preferred_format": "wav", "preferred_sample_rate": 16000, "preferred_sample_channels": 1, "preferred_sample_bytes": 2}
NAJVIAC_ZVUKU = 4 * 1024 * 1024
TICHO = bytes(32000)                               # sekunda ticha: keď hlas nejde, prepis sa skúsi aspoň ňou
VETA, SLOVA = "Skúška číslo {}.", ("skuska", "cislo")        # známa veta a slová, z ktorých prepis po poruche spozná aspoň jedno
NEODPOVEDA = (OSError, ValueError, KeyError, http.client.HTTPException)


def _http(adresa: str, data=None, hlavicky=None, cas=10) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(adresa, data, hlavicky or {}), timeout=cas) as odpoved:
        return odpoved.read(NAJVIAC_ZVUKU)


class HaHlas(Ha):
    """K WebSocketu pridá HTTP volania, ktorými sa dá miestny hlas a prepis naozaj použiť."""

    def _volaj(self, cesta: str, data=None, hlavicky=None, cas=30) -> bytes:
        return _http(f"http://{self.adresa}/{cesta.lstrip('/')}", data,
                     {"Authorization": "Bearer " + self._tajomstva["token"], **(hlavicky or {})}, cas)

    async def povedz(self, text: str) -> bytes:
        """Veta z miestneho hlasu ako zvuk, aký prijme prepis. Bez súboru na disku a na reproduktore nezaznie."""
        ziadost = {"engine_id": HLAS[3], "message": text, "language": "sk_SK", "cache": False, "options": ZVUK}
        odkaz = json.loads(await asyncio.to_thread(self._volaj, "api/tts_get_url", json.dumps(ziadost).encode(),
                                                   {"Content-Type": "application/json"}))["path"]
        zvuk = await asyncio.to_thread(self._volaj, odkaz)
        return zvuk.partition(b"data")[2][4:]                # samotné vzorky bez hlavičky WAV

    async def prepis(self, zvuk: bytes) -> tuple[bool, str]:
        obsah = "format=wav; codec=pcm; sample_rate=16000; bit_rate=16; channel=1; language=sk"
        o = json.loads(await asyncio.to_thread(self._volaj, f"api/stt/{PREPIS[3]}", zvuk, {"X-Speech-Content": obsah}, 60))
        return o.get("result") == "success", o.get("text") or ""


class Mozog:
    """Čo sa dá zistiť a opraviť na tomto stroji."""

    def modely(self) -> set:
        """Modely, za ktorými je účet domácnosti. Bez účtu AI nie je v bráne čo strážiť."""
        try:
            return ponuka(json.loads(Path(CIEL).read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError):
            return set()

    def ucet(self) -> bool:
        """Dá sa spojiť s poskytovateľom, ktorý prepisuje reč? Len nadviaže a zavrie spojenie, nič neposiela."""
        try:
            modely = json.loads(Path(CIEL).read_text(encoding="utf-8"))["model_list"]
            kto = {m["litellm_params"]["model"].partition("/")[0] for m in modely if m["model_name"].startswith(MODEL_PREPIS)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return True
        for adresa in filter(None, map(POSKYTOVATELIA.get, sorted(kto))):
            try:
                socket.create_connection((adresa, 443), timeout=5).close()
                return True
            except OSError:
                continue
        return not kto & set(POSKYTOVATELIA)

    def brana(self) -> bool:
        try:
            _http(BRANA + "/health/liveliness")
            return True
        except NEODPOVEDA:
            return False

    def ai(self) -> str | None:
        """Najkratšia možná otázka poskytovateľovi AI. Prázdny text = odpovedal, None = brána ju neposlala, inak dôvod.

        Náhradné účty skúša sama po jednom. Prechod v bráne by sa skončil vetou, že AI neodpovedá, a tá nie je odpoveď účtu."""
        dovody, koniec = [], time.monotonic() + 60
        for model in sorted(m for m in self.modely() if m.startswith(MODEL)) or [MODEL]:
            if dovody and time.monotonic() > koniec:
                break
            if not (dovod := self._ai(model)):
                return dovod
            dovody.append(dovod)
        return dovody[0]

    def _ai(self, model: str) -> str | None:
        try:
            kluc = (ETC / "litellm_key").read_text(encoding="utf-8").strip()
            otazka = {"model": model, "messages": [{"role": "user", "content": "Ahoj."}], "max_tokens": 5,
                      "disable_fallbacks": True, "metadata": {"redimo_domov": "skuska"}}         # v nákladoch má vlastný riadok
            _http(BRANA + "/v1/chat/completions", json.dumps(otazka).encode(),
                  {"Authorization": "Bearer " + kluc, "Content-Type": "application/json"}, 60)
            return ""
        except NEODPOVEDA as e:
            kod = getattr(e, "code", 0)
            if kod == NEVIE_SA:
                return None
            return AI_KODY.get(kod, AI_KODY[403] if 400 <= kod < 500 else "poskytovateľ AI neodpovedá")

    def internet(self) -> bool:
        for adresa in INTERNET:
            try:
                _http(adresa, cas=5)
                return True
            except NEODPOVEDA as e:
                if isinstance(e, urllib.error.HTTPError):      # odpovedal, hoci odmietavo
                    return True
        return False

    def restartuj(self, jednotka: str) -> bool:
        """Len službu, ktorá beží alebo spadla. Tú, ktorú niekto zastavil, nechá zastavenú."""
        stav = self._systemctl("is-active", jednotka)[1]
        return stav in ("active", "failed") and self._systemctl("restart", jednotka)[0] == 0

    def _systemctl(self, *co) -> tuple[int, str]:
        try:
            v = subprocess.run(["systemctl", *co], stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
            return v.returncode, v.stdout.decode("utf-8", "replace").strip()
        except (OSError, subprocess.TimeoutExpired):
            return 127, ""


# --- kedy sa do domu nemieša -------------------------------------------------------------------------

def udrzba(teraz: float) -> str:
    """Prečo sa teraz nekontroluje, inak prázdny text. Počas práce na dome a zálohy by zdravá služba vyzerala pokazená."""
    try:
        if float(UDRZBA.read_text(encoding="ascii")) > teraz:
            return "Na dome sa práve pracuje"
    except (OSError, ValueError):
        pass
    try:
        hodina, _, minuta = ZALOHA_OD.read_text(encoding="ascii").strip().partition(":")
        c = time.localtime(teraz)
        if (c.tm_hour * 3600 + c.tm_min * 60 + c.tm_sec - int(hodina) * 3600 - int(minuta) * 60) % DEN < ZALOHA_TRVA:
            return "Beží nočná záloha strojov"
    except (OSError, ValueError):
        pass
    return ""


def zalohuje_sa(stavy: dict) -> bool:
    """Zálohu, ktorú si robí sám Home Assistant, vidno na jeho senzore."""
    return any(e.startswith("sensor.backup") and s in ("create_backup", "restore_backup") for e, s in stavy.items())


# --- pamäť medzi behmi ---------------------------------------------------------------------------------

def nacitaj_stav() -> dict:
    """Pokazený súbor znamená len to, že sa počíta odznova."""
    try:
        dane = json.loads(STAV.read_text(encoding="utf-8"))
        return {**_prazdny(), **{k: h for k, h in dane.items() if h is not None}, "cas": float(dane["cas"]),
                "sluzby": {str(k): {**_nova(), **dict(s)} for k, s in dane["sluzby"].items()}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return _prazdny()


@contextlib.contextmanager
def _sam():
    """Vráti, či nebeží iná kontrola. Dve naraz by načítali rovnaký stav a reštartovali by častejšie, než dovoľuje denný strop."""
    try:
        import fcntl
    except ImportError:                                # Windows, len pri vývoji
        yield True
        return
    STAV.parent.mkdir(parents=True, exist_ok=True)
    with open(STAV.with_suffix(".zamok"), "w", encoding="ascii") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def _prazdny() -> dict:
    """nahrada = pôvodný prepis asistentky, kým má miestny; naklady = čo o nich človek vie; poslane = posledná správa modulu;
    verzia = [číslo, kedy ju dom dostal], bez času, kým ju strážca nevidel meniť; limity = o čom už správca dostal správu."""
    return {"cas": 0, "sluzby": {}, "ai": 0, "bol": None, "urobene": [], "poslane": [0, None], "nahrada": None, "verzia": ["", 0],
            "naklady": {"mesiac": "", "povedane": 0, "nepozna": [], "ulozene": 0},
            "limity": {"vycerpane": [], "bez_nahrady": []}}


def zapis_stav(stav: dict, subor: Path | None = None) -> None:
    subor = subor or STAV
    subor.parent.mkdir(parents=True, exist_ok=True)
    docasny = subor.with_name(f"{subor.name}.docasny-{os.getpid()}")
    docasny.write_text(json.dumps(stav, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(docasny, subor)


def prijmi_kontrolu(text: str, subor: Path | None = None) -> None:
    """Čo našla nočná kontrola domu (rd/kontrola.py), alebo so `subor` denná stráž počítača (rd/straz.py). Do Home Assistanta
    to odnesie najbližší beh, výpadok mu preto neprekáža."""
    d = json.loads(text)
    nalezy = [{pole: str(n[pole])[:250] for pole in ("co", "rada")} for n in d["nalezy"][:8]]
    zapis_stav({"cas": int(d["cas"]), "nalezy": nalezy}, subor or KONTROLA)


def nocna_kontrola(subor: Path | None = None) -> dict:
    try:
        return json.loads((subor or KONTROLA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def siet_domov(teraz: float) -> dict:
    """Komu dom v sieti verí najviac a prečo. Na stránku pustí len kód domu a vetu bez znakov, ktoré by Home Assistant vyhodnotil.
    Keď služba siete deň mlčí, dom v sieti nie je. Prázdny výsledok znamená, že v nej nikdy nebol."""
    try:
        x = json.loads(SIET.read_text(encoding="utf-8"))
        zapnuta = bool(x["kto_som"]) and teraz - datetime.fromisoformat(x["cas"]).timestamp() < DEN
        return {"zapnuta": zapnuta, "dovera": [
            {"uzol": d["uzol"], "veta": re.sub(r"[^\w .,:−-]", "", d["veta"])[:400]}
            for d in (x["dovera"][:3] if zapnuta else ()) if re.fullmatch(r"uzol-[a-z]{10}", d["uzol"])]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _pripojene() -> dict:
    """Služby, ktoré si domácnosť sama pripojila, podľa nastavenia brány (kardea_limity.py)."""
    return kardea_limity.pripojene(kardea_limity.nacitaj_nastavenie(Path(CIEL)))


def _nova() -> dict:
    """zle = neúspechov za sebou, od = odkedy, dobre = odkedy zasa ide, opravy = časy reštartov za posledný deň,
    povedane = "" | "nejde" | "vracia", ide = kedy človek dostal správu, že to zasa ide."""
    return {"zle": 0, "od": 0, "dobre": 0, "opravy": [], "povedane": "", "ide": 0, "dovod": ""}


# --- vety pre človeka ------------------------------------------------------------------------------------

def _zoznam(mena: list) -> str:
    text = ", ".join(mena[:-1]) + " a " + mena[-1] if mena[1:] else mena[0]
    return text[0].upper() + text[1:]


def _sloveso(mena: list, jeden: str, viac: str) -> str:
    return jeden if len(mena) == 1 and mena[0] != MENA["povely"] else viac


def veta_nejde(co: list, sluzby: dict, hlasovo: dict, tyka: bool) -> str:
    """Jedna veta: čo nejde, čo to znamená, čo ide ďalej a komu to povedať.

    hlasovo = {"prepis": …, "hlas": …}, čo má vybrané asistentka: "miestny", "brana" alebo "iny"."""
    mena = list(dict.fromkeys(MENA[c] for c in co))
    veta = f"{_zoznam(mena)} {_sloveso(mena, 'nejde', 'nejdú')}"
    if any(sluzby[c]["povedane"] == "vracia" for c in co):
        veta += " a dnes sa to vracia"
    elif all(sluzby[c]["opravy"] for c in co):
        veta += " ani po reštarte"
    nerozumie = "prepis" in co and hlasovo.get("prepis") == "miestny" or "brana" in co and hlasovo.get("prepis") == "brana"
    if "povely" in co:
        veta += ", dom nerozumie tomu, čo mu poviete" if not tyka else ", dom nerozumie tomu, čo mu povieš"
        dalej = f"zariadenia {'ovládaš' if tyka else 'ovládate'} v aplikácii, automatizácie bežia ďalej"
    elif nerozumie:
        veta += ", dom nerozumie hovorenému slovu"
        dalej = f"povely {'môžeš' if tyka else 'môžete'} písať v aplikácii, automatizácie bežia ďalej"
    else:
        if "hlas" in co:
            veta += ", dom neodpovie nahlas" if hlasovo.get("hlas") == "miestny" else ", bez internetu by dom neodpovedal nahlas"
        elif "prepis" in co:
            veta += ", bez internetu by dom nerozumel hovorenému slovu"
        elif "ai" in co:
            veta += f", {sluzby['ai']['dovod']}"
        dalej = "povely aj automatizácie fungujú ďalej"
    return f"{veta}; {dalej}, {'povedz' if tyka else 'povedzte'} to prosím agentovi."


def veta_ide(co: list) -> str:
    mena = list(dict.fromkeys(MENA[c] for c in co))
    return f"{_zoznam(mena)} už zasa {_sloveso(mena, 'ide', 'idú')}."


def _kedy(cas: float, teraz: float) -> str:
    c, dnes = time.localtime(cas), time.localtime(teraz)
    hodina = f"{c.tm_hour}:{c.tm_min:02d}"
    return hodina if c[:3] == dnes[:3] else f"{c.tm_mday}. {c.tm_mon}. o {hodina}"


def veta_bol(od: float, do: float, teraz: float) -> str:
    return (f"Home Assistant bol od {_kedy(od, teraz)} do {_kedy(do, teraz)} mimo prevádzky, povely ani automatizácie vtedy "
            "nešli; teraz už beží.")


# --- jedna kontrola ----------------------------------------------------------------------------------------

def vypadok(e: Exception) -> bool:
    """Spojenie sa nepodarilo alebo prerušilo. Iná chyba je v tomto programe a nesmie vyzerať ako výpadok domu."""
    return isinstance(e, (OSError, EOFError)) or type(e).__module__.partition(".")[0] == "websockets"


class Strazca:
    def __init__(self, profil, token: str, stav: dict, *, mozog=None, spojenie=HaHlas, cas=time.time, cakaj=asyncio.sleep):
        self.profil, self.token, self.stav, self.mozog = profil, token, stav, mozog or Mozog()
        self.spojenie, self.cas, self.cakaj = spojenie, cas, cakaj
        self.tyka = profil.asistentka.oslovovanie == "tykanie"
        self.rozhovor = False                         # niekto sa práve rozpráva, reštart by ho prerušil
        self.siet = None
        self.vysledok = "neoverene"
        self.napocitane, self.prehlad, self.strop = naklady.nacitaj(), None, 0.0

    def _s(self, co: str) -> dict:
        return self.stav["sluzby"].setdefault(co, _nova())

    def _zabudni(self, *sluzby) -> None:
        """Zabudne poruchy, nie dnešné reštarty: vypnutím a zapnutím stráženia by sa ich denný strop dal obísť."""
        for co in sluzby:
            self.stav["sluzby"][co] = {**_nova(), "opravy": self._s(co)["opravy"]}

    def _zisti(self, co: str, dovod: str) -> None:
        """Prázdny dôvod = ide."""
        s, teraz = self._s(co), self.cas()
        s["merane"] = True
        s["opravy"] = [o for o in s["opravy"] if teraz - o < DEN]
        if dovod:
            s.update(zle=s["zle"] + 1, od=s["od"] or teraz, dobre=0, dovod=dovod)
            return
        if co == "ha" and s["zle"] >= NEUSPECHOV:      # kým bol dole, správu nemal kto doručiť
            self.stav["bol"] = [s["od"], teraz]
        s.update(zle=0, od=0, dobre=s["dobre"] or teraz, dovod="")

    # --- skúšky ---

    async def _povely(self, ha) -> str:
        """Ladiaca otázka nič nevykoná a na rozdiel od rozhovoru nenechá stopu v aktivite domu."""
        try:
            o = await ha.zavolaj("conversation/agent/homeassistant/debug", sentences=["koľko je hodín"], language="sk")
            ok = bool((o["results"][0] or {}).get("match"))
        except ChybaHa:
            ok = (await skuska(ha))["ok"]
        return "" if ok else "slovenská otázka ostala bez odpovede"

    async def _hlas(self, ha) -> tuple[str, bytes]:
        try:                                           # každých päť minút iná veta, inak by ju vrátila pamäť Home Assistanta
            zvuk = await ha.povedz(VETA.format(int(self.cas() // 300) % 12 + 1))
        except NEODPOVEDA as e:
            return f"neodpovedá ({type(e).__name__})", b""
        return ("", zvuk) if len(zvuk) > 6400 else ("vrátil prázdny zvuk", b"")

    async def _prepis(self, ha, zvuk: bytes) -> str:
        """Poruchu zruší až slovo spoznané zo známej vety. Ticho bez chyby spracuje aj prepis, ktorý reči nerozumie."""
        try:
            ok, text = await ha.prepis((zvuk or TICHO) + TICHO)
        except NEODPOVEDA as e:
            return f"neodpovedá ({type(e).__name__})"
        if not ok:
            return "skončil chybou"
        if self._s("prepis")["zle"] >= NEUSPECHOV:
            text = kardea_domacnost.bez_diakritiky(text)
            return "" if any(slovo in text for slovo in SLOVA) else "známu vetu zatiaľ nerozpoznal"
        return "" if text.strip() or not zvuk else "vrátil prázdny text"

    async def _rec(self, ha) -> None:
        dovod, zvuk = await self._hlas(ha)
        self._zisti("hlas", dovod)
        self._zisti("prepis", await self._prepis(ha, zvuk))

    async def _rozhovor_ai(self, povolene: bool) -> None:
        """Platená skúška: najviac raz za hodinu, aj po neúspechu. Poskytovateľ mohol zaúčtovať aj otázku bez odpovede."""
        z = self.napocitane["zlyhania"] if self.napocitane else {"za_sebou": 0}
        t = self.cas()
        if (z["za_sebou"] == 0 and 0 < z.get("cas", 0) <= t < z.get("cas", 0) + HODINA
                and z["cas"] > self.stav["ai"]):
            # Skutočná odpoveď po poslednej skúške nahradí platenú otázku. Jej čas neposúva strop čerpania.
            self.stav.update(vysledok_ai="overene", odpoved_ai=z["cas"])
            self._zisti("ai", "")
            return
        if z["za_sebou"] >= NEUSPECHOV and z["kod"] in AI_KODY:       # ukázali to skutočné rozhovory, skúšať netreba
            self.stav["vysledok_ai"] = "porucha"
            s = self._s("ai")
            s.update(merane=True, zle=z["za_sebou"], od=s["od"] or z["cas"], dobre=0, dovod=AI_KODY[z["kod"]])
            return
        if not povolene:
            self.stav["vysledok_ai"] = "vypnute"
            if "ai" in self.stav["sluzby"]:
                self._zabudni("ai")
            return
        if self.stav.get("rozpocet") in ("vycerpany", "neuplny"):
            self.stav["vysledok_ai"] = "odlozene"
            return
        s = self._s("ai")
        if z["za_sebou"] and z.get("cas", 0) >= self.stav["ai"]:
            self.stav["vysledok_ai"] = "neoverene"
        if self.stav["sluzby"].get("brana", s)["zle"] or self.cas() - self.stav["ai"] < HODINA:
            return
        self.stav["ai"] = self.cas()
        self.stav.pop("odpoved_ai", None)
        self.stav["vysledok_ai"] = "neoverene"
        zapis_stav(self.stav)                          # vopred, prerušený beh by sa inak opýtal znova
        dovod = await asyncio.to_thread(self.mozog.ai)
        if dovod is None:                              # napríklad sa minula mesačná suma, o účte to nič nehovorí
            return
        if not dovod or await self._internet():        # bez internetu za to poskytovateľ nemôže a človek to vie
            self._zisti("ai", dovod)
            self.stav["vysledok_ai"] = "porucha" if dovod else "overene"

    # --- náklady na AI a miestny prepis ---

    async def _naklady(self, stavy: dict) -> None:
        """Strop zo stránky Domov ide bráne, jej súčty do databázy a späť do domu. Nedostupná databáza sa skúsi nabudúce."""
        try:
            self.strop = float(stavy.get(STROP_AI, "nie je"))
            naklady.zapis_strop(self.strop, stavy.get(VOLBA + "bez_stropu") == "on")
        except ValueError:                             # modul v dome ešte nie je alebo sa len načítava
            self.strop = naklady.doniesol_strop()
        self.stav["rozpocet"] = "neoverene"
        if self.napocitane is None:
            return
        self.prehlad = naklady.prehlad(self.napocitane["dni"], time.strftime("%Y-%m-%d", time.localtime(self.cas())),
                                       self.napocitane["modely"])
        pauzy = self.napocitane.get("vynechane")
        if isinstance(pauzy, dict):
            self.prehlad["vynechane"] = [meno for meno, do in pauzy.items()
                                          if meno in ("Mistral", "Google", "OpenAI", "Anthropic")
                                          and type(do) in (float, int) and self.cas() < do]
        if 0 < self.strop < float("inf") and 0 <= self.prehlad["mesiac"] < float("inf"):
            self.stav["rozpocet"] = ("vycerpany" if self._minuta() else
                                     "neuplny" if self.prehlad["bez_ceny"] else "pod_stropom")
        n = self.stav["naklady"]
        cas = naklady.NAPOCITANE.stat().st_mtime
        if cas != n["ulozene"]:
            try:
                await asyncio.to_thread(naklady.uloz, self.napocitane["dni"])
                n["ulozene"] = cas
            except Exception as e:                     # aj chýbajúca knižnica alebo tabuľka; do výpisu ide len druh chyby
                print(f"Náklady na AI sa do databázy uložia neskôr ({type(e).__name__}).")

    def _minuta(self) -> bool:
        return naklady.uroven(self.prehlad["mesiac"], self.strop) == 100 if self.prehlad else False

    async def _spravy_o_nakladoch(self, ha) -> None:
        if not self.prehlad or not self.strop:
            return
        n, mesiac = self.stav["naklady"], self.prehlad["den"][:7]
        if n["mesiac"] != mesiac:
            n.update(mesiac=mesiac, povedane=0)
        cast = naklady.uroven(self.prehlad["mesiac"], self.strop)
        if cast > n["povedane"]:
            await do_telefonu(ha, NADPIS_AI, naklady.veta_strop(cast, self.prehlad["mesiac"], self.strop, self.tyka), ID + "_ai")
        n["povedane"] = cast                           # kto sumu zvýšil, dostane správu znova, až keď sa bude míňať tá nová
        if nove := [m for m in self.prehlad["modely"] if m not in n["nepozna"]]:
            await do_telefonu(ha, NADPIS_AI, naklady.veta_bez_ceny(nove, self.tyka), ID + "_cena")
            n["nepozna"] += nove

    async def _spravy_o_limitoch(self, ha) -> None:
        """Raz, keď sa služba vyčerpá, a raz, keď práca nemá náhradu (kardea_limity.py). Nedoručené skúsi ďalšia kontrola."""
        pamat = json.loads(json.dumps(self.stav.get("limity") or {}))
        if vety := kardea_limity.oznamy(pamat, _pripojene(), teraz=self.cas()):
            await do_telefonu(ha, NADPIS_LIMITY, " ".join(vety), ID + "_limity")
        self.stav["limity"] = pamat

    def _preco_miestny(self) -> str:
        """Prečo má asistentka počúvať miestnym prepisom; prázdne, keď netreba. Späť sa ide, až keď spojenie chvíľu drží."""
        if self._minuta():
            return "strop"
        poradie = [s for s, info in _pripojene().items() if "prepis" in info["na_co"]]
        if poradie and kardea_limity.vyber("prepis", poradie, teraz=self.cas()) == kardea_limity.MIESTNA:
            return "limit"                             # všetky účty prepisu sú vyčerpané, po obnove sa vráti sám
        for co, preco in (("brana", "brana"), ("ucet", "internet")):
            s = self.stav["sluzby"].get(co)
            if s and (s["zle"] >= 2 or self.stav["nahrada"] and (s["zle"] or self.cas() - s["dobre"] < 1)):
                return preco
        return ""

    async def _pocuvaj(self, ha) -> None:
        """Do prepisu, ktorý si vybral človek, sa nemieša: vymieňa len ten cez bránu a vracia len to, čo sám vymenil."""
        je, miestny = await _asistentka(ha), PREPIS[3]
        if je is None:
            return
        stara, preco = self.stav["nahrada"], self._preco_miestny()
        if stara and (je["stt_engine"] != miestny or not preco):
            if je["stt_engine"] == miestny:
                await _nastav_asistentku(ha, True, je, {k: stara[k] for k in ("stt_engine", "stt_language")})
            NAHRADA.unlink(missing_ok=True)
            self.stav["nahrada"] = None
        elif preco and not stara and self._s("prepis")["dobre"] and await self._cez(ha, je["stt_engine"], miestny) == "brana":
            _, jazyk = await _stroj(ha, "stt", miestny)
            if jazyk:
                NAHRADA.touch()
                self.stav["nahrada"] = {"stt_engine": je["stt_engine"], "stt_language": je["stt_language"], "preco": preco}
                zapis_stav(self.stav)                  # skôr než zmena: po výpadku prúdu by nemal kto vrátiť pôvodný prepis
                await _nastav_asistentku(ha, True, je, {"stt_engine": miestny, "stt_language": jazyk})
        elif stara:
            stara["preco"] = preco
        elif not preco:
            NAHRADA.unlink(missing_ok=True)            # značka bez záznamu, napríklad po strate stavu

    async def _internet(self) -> bool:
        if self.siet is None:
            self.siet = await asyncio.to_thread(self.mozog.internet)
        return self.siet

    # --- oprava ---

    async def _stavy(self, ha) -> dict:
        stavy = {s["entity_id"]: s["state"] for s in await ha.zavolaj("get_states")}
        self.rozhovor = any(e.startswith("assist_satellite.") and s in ("listening", "processing", "responding")
                            for e, s in stavy.items())
        return stavy

    async def _smie_opravit(self, co: str, ha) -> bool:
        s = self._s(co)
        if (co not in OPRAVY or s["zle"] < NEUSPECHOV or len(s["opravy"]) >= OPRAV_ZA_DEN or self.rozhovor
                or s["opravy"] and self.cas() - s["opravy"][-1] < MEDZI_OPRAVAMI):
            return False
        # Oprava predošlej služby trvá aj minúty, preto sa tesne pred reštartom zisťuje znova, či sa do domu smie zasiahnuť.
        self.siet = None
        if udrzba(self.cas()) or not await self._internet():
            return False
        if ha is None:                                 # či dom nezálohuje, sa nedá zistiť, kým nie je isté, že je to výpadok
            return self._s("ha")["zle"] >= NEUSPECHOV
        return not zalohuje_sa(await self._stavy(ha)) and not self.rozhovor

    async def _oprav(self, co: str, znova, ha=None) -> None:
        """Reštartuje jednu službu z OPRAVY a počká, či sa ozve. Pokus sa zapíše vopred: aj prerušený sa ráta."""
        if not await self._smie_opravit(co, ha):
            return
        s, dovod = self._s(co), self._s(co)["dovod"]
        s["opravy"].append(self.cas())
        zapis_stav(self.stav)
        if udrzba(self.cas()) or not await (asyncio.to_thread(self.mozog.restartuj, OPRAVY[co]) if co == "brana"
                                             else self._doplnok(ha, OPRAVY[co])):
            s["opravy"].pop()                          # zastavil ju človek alebo tu nie je, nebolo čo reštartovať
            return
        koniec = self.cas() + NABEH
        while self.cas() < koniec:
            await self.cakaj(PAUZA)
            if not await znova():
                self._zisti(co, "")
                self.stav["urobene"].append({"cas": int(self.cas()), "co": co, "preco": dovod})
                return

    async def _doplnok(self, ha, slug: str) -> bool:
        info = await _doplnok_info(ha, slug)
        if not info or info.get("state") not in ("started", "startup", "error") or udrzba(self.cas()):
            return False
        with contextlib.suppress(ChybaHa, TimeoutError):       # či sa to podarilo, povie až ďalšia skúška
            await ha.supervisor(f"/addons/{slug}/restart", "post", cas=180)
        return True

    # --- správy ---

    async def _hlasovo(self, ha) -> dict:
        """Čím asistentka naozaj počuje a hovorí. Od toho závisí, čo výpadok pre ľudí znamená."""
        p = await _asistentka(ha) or {}
        return {"prepis": await self._cez(ha, p.get("stt_engine"), PREPIS[3]),
                "hlas": await self._cez(ha, p.get("tts_engine"), HLAS[3])}

    async def _cez(self, ha, entita: str | None, miestna: str) -> str:
        """"miestny", "brana" alebo "iny" podľa toho, čomu entita patrí."""
        if entita == miestna or entita == HLAS_DOMU and not await self._prirodzeny(ha):
            return "miestny"
        try:
            zaznam = await ha.zavolaj("config/entity_registry/get", entity_id=entita)
            return "brana" if zaznam["platform"] == "litellm" else "iny"
        except (ChybaHa, KeyError, TypeError):
            return "iny"

    async def _prirodzeny(self, ha) -> bool:
        """Hlas domu hovorí miestnym hlasom, kým si človek nevyberie prirodzený."""
        stav = next((s["state"] for s in await ha.zavolaj("get_states") if s["entity_id"] == VYBER_HLASU), "miestny")
        return stav not in ("miestny", "unavailable", "unknown")

    async def _spravy(self, ha) -> None:
        """O jednej veci najviac dve správy: nejde a zasa ide. Keď sa v ten istý deň vráti, ešte jedna, a potom ticho, kým
        nevydrží celý deň."""
        teraz, sluzby = self.cas(), self.stav["sluzby"]
        if bol := self.stav["bol"]:
            await do_telefonu(ha, NADPIS, veta_bol(*bol, teraz), ID + "_ha")
            self.stav["bol"] = None
        idu = [c for c, s in sluzby.items() if s["povedane"] and s["dobre"]
               and teraz - s["dobre"] >= (DEN if s["povedane"] == "vracia" else 1)]
        if idu:
            await do_telefonu(ha, NADPIS, veta_ide(idu), ID)
            for c in idu:
                sluzby[c].update(povedane="", ide=teraz)
        nejdu = [c for c, s in sluzby.items() if c not in TICHE and s["zle"] >= NEUSPECHOV and not s["povedane"]]
        if {"brana", "ai"} & set(nejdu) and not await self._internet():
            nejdu = [c for c in nejdu if c not in ("brana", "ai")]             # rozhovor bez internetu nejde tak či tak
        if nejdu:
            for c in nejdu:
                sluzby[c]["povedane"] = "vracia" if sluzby[c]["ide"] and teraz - sluzby[c]["ide"] < DEN else "nejde"
            try:
                await do_telefonu(ha, NADPIS, veta_nejde(nejdu, sluzby, await self._hlasovo(ha), self.tyka), ID)
            except BaseException:                      # čo sa nedoručilo, skúsi ďalšia kontrola
                for c in nejdu:
                    sluzby[c]["povedane"] = ""
                raise

    async def _daj_vediet(self, ha) -> None:
        """Modul samokontrola si z udalosti pamätá, čo nejde. Pošle sa len zmena, a raz za hodinu, že strážca žije."""
        teraz = self.cas()
        self.stav["urobene"] = [u for u in self.stav["urobene"] if teraz - u["cas"] < DEN]
        with contextlib.suppress(OSError):
            bola, je = self.stav["verzia"][0], VERZIA.read_text(encoding="utf-8").strip()
            if je != bola:
                self.stav["verzia"] = [je, int(teraz) if bola else 0]
        verzia, od = self.stav["verzia"]
        hlas = {"nejde": {c: {"co": MENA[c], "od": int(s["od"]), "dovod": s["dovod"]} for c, s in self.stav["sluzby"].items()
                          if s["zle"] >= NEUSPECHOV and c not in TICHE},
                "opravene": [{**u, "co": MENA[u["co"]]} for u in self.stav["urobene"]],
                "miestne": (self.stav["nahrada"] or {}).get("preco", ""),
                "aktualizacia": {"cas": od, "verzia": verzia} if teraz - od < DEN else {}}
        obsah = {"hlas": hlas, **({"naklady": {**self.prehlad, "strop": self.strop}} if self.prehlad else {}),
                 **({"kontrola": nocna} if (nocna := nocna_kontrola()) else {}),
                 **({"straz": straz} if (straz := nocna_kontrola(STRAZ_POCITACA)) else {}),
                 **({"siet": siet} if (siet := siet_domov(teraz)) else {})}
        kedy, naposledy = self.stav["poslane"]
        if obsah != naposledy or teraz - kedy >= HODINA:
            await ha.zavolaj("fire_event", event_type=ZAPIS, event_data={**obsah, "hlas": {**hlas, "cas": int(teraz)}})
            self.stav["poslane"] = [int(teraz), obsah]

    # --- celý beh ---

    async def _s_domom(self, ha) -> str:
        if (await ha.zavolaj("get_config")).get("state", "RUNNING") != "RUNNING":
            self._zisti("ha", "ešte štartuje")
            return ""
        stavy = await self._stavy(ha)
        self._zisti("ha", "")
        await self._naklady(stavy)
        if stavy.get(VOLBA + "hlas") == "off":
            self._zabudni(*self.stav["sluzby"])
            self.stav["bol"] = None
            await self._pocuvaj(ha)
            await self._zaver(ha, stavy)
            self.vysledok = "vypnute"
            return "Stráženie hlasu je vypnuté."
        if zalohuje_sa(stavy):
            self.vysledok = "odlozene"
            return "Home Assistant práve zálohuje, kontrola počká."
        self._zisti("povely", await self._povely(ha))
        skusame_rec = not self.rozhovor
        if skusame_rec:                               # kto sa práve rozpráva, vie sám, že to ide; skúška by ho spomalila
            await self._rec(ha)
        await self._rozhovor_ai(stavy.get(VOLBA + "ai") == "on" and MODEL in self.mozog.modely())
        await self._pocuvaj(ha)
        await self._oprav("brana", self._brana, ha)
        await self._oprav("hlas", lambda: self._len_hlas(ha), ha)
        await self._oprav("prepis", lambda: self._len_prepis(ha), ha)
        await self._zaver(ha, stavy)
        if not skusame_rec:
            self.vysledok = "odlozene"
        elif any(self._s(c)["zle"] for c in ("ha", "povely", "hlas", "prepis")):
            self.vysledok = "porucha"
        else:
            self.vysledok = "overene"
        return ""

    async def _zaver(self, ha, stavy: dict) -> None:
        if not je_noc(stavy):
            await self._spravy(ha)
            await self._spravy_o_nakladoch(ha)
            await self._spravy_o_limitoch(ha)
        with contextlib.suppress(ChybaHa):             # bez práva posielať udalosti sa stráži ďalej
            await self._daj_vediet(ha)

    async def _brana(self) -> str:
        return "" if await asyncio.to_thread(self.mozog.brana) else "neodpovedá"

    async def _ucet(self) -> str:
        return "" if await asyncio.to_thread(self.mozog.ucet) else "nedá sa nadviazať"

    async def _len_hlas(self, ha) -> str:
        return (await self._hlas(ha))[0]

    async def _len_prepis(self, ha) -> str:
        return await self._prepis(ha, (await self._hlas(ha))[1])

    async def raz(self) -> str:
        modely = self.mozog.modely()
        for co, ma, skus in (("brana", modely, self._brana), ("ucet", MODEL_PREPIS in modely, self._ucet)):
            if ma:
                self._zisti(co, await skus())
            else:
                self._zabudni(co)
        try:
            async with self.spojenie(self.profil.adresa("ha"), {"token": self.token}) as ha:
                if veta := await self._s_domom(ha):
                    return veta
        except ChybaTokenu:
            return "Home Assistant odmietol prihlásenie, vložte nový token (krok 04-ha)."
        except ChybaHa as e:                           # odpovedal, takže beží
            return f"Home Assistant príkaz neprijal: {e}."
        except Exception as e:
            if not vypadok(e):
                raise
            self.vysledok = "porucha"
            self._zisti("ha", f"neodpovedá ({type(e).__name__})")
            await self._oprav("brana", self._brana)
        zle = [c for c, s in self.stav["sluzby"].items() if s["zle"]]
        return "Nejde: " + ", ".join(f"{MENA[c]} ({self._s(c)['dovod']}, {self._s(c)['zle']}. raz)" for c in zle) + "." if zle \
            else "Hlas aj povely fungujú."


# --- spustenie ------------------------------------------------------------------------------------------------

MEDZERA = 10 * 60  # päťminútový časovač s rozptylom a časom na opravu


def _zaznamenaj(stav: dict, vysledok: str, teraz: float) -> None:
    """Eviduje iba výsledok a začiatok súvislého radu úspešných miestnych kontrol."""
    od = stav.get("overene_od")
    pokracuje = (stav.get("vysledok") == "overene" and type(od) in (float, int)
                 and 0 < od <= stav["cas"] and 0 < teraz - stav["cas"] <= MEDZERA)
    stav.update(cas=teraz, vysledok=vysledok)
    if vysledok in ("overene", "porucha"):
        _poruchy(stav, teraz)
    if vysledok == "overene":
        stav["overene_od"] = od if pokracuje else teraz
    else:
        stav.pop("overene_od", None)


def _poruchy(stav: dict, teraz: float) -> None:
    """Jediný miestny záznam na službu. Odloženie ani vypnutie nedokazuje zotavenie."""
    zaznamy = stav.setdefault("poruchy", {})
    for co, sluzba in stav["sluzby"].items():
        if co not in MENA or not sluzba.get("merane"):
            continue
        stary = zaznamy.get(co)
        if sluzba["zle"] >= NEUSPECHOV:
            if not stary or stary.get("obnovene"):
                stav["poradie"] = stav.get("poradie", 0) + 1
                zaznamy[co] = {"cislo": stav["poradie"], "od": int(sluzba["od"] or teraz), "obnovene": 0}
        elif stary and not stary["obnovene"] and stary["od"] <= sluzba["dobre"] <= teraz and sluzba["dobre"]:
            stary["obnovene"] = int(sluzba["dobre"])


def _odovzdanie(stav: dict, teraz: float, zistene: bool) -> list:
    """Časová hranica opravy vyplýva z pokusov. Oprávnenie na zásah posudzuje až samotný strážca."""
    von = []
    for co in sorted(MENA):
        p = stav.get("poruchy", {}).get(co)
        if not p:
            continue
        s = stav["sluzby"].get(co, _nova())
        trva = zistene and s.get("merane") and not p["obnovene"] and s["zle"] >= NEUSPECHOV
        stav_veci = "obnovene" if p["obnovene"] else "trva" if trva else "neoverene"
        pokusy = sorted(o for o in s["opravy"] if teraz - o < DEN)
        hranica = None
        if trva and co in OPRAVY and pokusy:
            hranica = pokusy[-1] + MEDZI_OPRAVAMI
            if len(pokusy) >= OPRAV_ZA_DEN:
                hranica = max(hranica, pokusy[-OPRAV_ZA_DEN] + DEN)
        von.append({"sluzba": co, "cislo": p["cislo"], "od": p["od"], "obnovene": p["obnovene"],
                    "stav": stav_veci, "pokusy_24h": len(pokusy), "najskor": hranica})
    return von


def _doklad(stav: dict, teraz: float) -> tuple[str, bool]:
    """Čerstvosť časovača a doklad o práci sú dve rôzne veci."""
    vysledok, od = stav.get("vysledok"), stav.get("overene_od")
    if stav.get("rozpracovane") or not 0 <= teraz - stav["cas"] <= MEDZERA:
        return "neoverene", False
    if vysledok in ("porucha", "vypnute", "odlozene"):
        return vysledok, False
    if vysledok != "overene" or type(od) not in (float, int) or not 0 < od <= stav["cas"]:
        return "neoverene", False
    return "overene", stav["cas"] - od >= DEN


def raz(profil, token: str, **svet) -> str:
    """Jedna kontrola aj so zápisom stavu. Čas poslednej kontroly dostane len tá, ktorá sa dokončila: strážca, ktorý padá,
    nestráži."""
    with _sam() as sam:
        if not sam:
            return "Iná kontrola hlasu ešte beží."
        stav, cas = nacitaj_stav(), svet.get("cas", time.time)
        if stav.get("rozpracovane"):
            stav.pop("overene_od", None)
            stav.pop("vysledok_ai", None)
        for sluzba in stav["sluzby"].values():
            sluzba.pop("merane", None)
        stav["rozpracovane"] = True
        stav["rozpocet"] = "neoverene"
        zapis_stav(stav)
        preco = udrzba(cas())
        try:
            if preco:
                veta, vysledok = f"{preco}, kontrola hlasu počká.", "odlozene"
            else:
                strazca = Strazca(profil, token, stav, **svet)
                veta = asyncio.run(strazca.raz())
                vysledok = strazca.vysledok
            _zaznamenaj(stav, vysledok, cas())
            stav.pop("rozpracovane", None)
            return veta
        finally:
            zapis_stav(stav)


def vypni(profil, token: str, **svet) -> None:
    """Vypnutý modul po sebe nenechá strop ani miestny prepis namiesto toho, ktorý asistentka mala."""
    naklady.zapis_strop(0, True)                       # modul vypol človek, bez neho by sa suma nemala kde zmeniť
    if not NAHRADA.exists():
        return
    with _sam() as sam:
        if not sam:                                    # bežiaca kontrola dobehne, prepis vráti najbližší beh
            return
        stav = nacitaj_stav()

        async def vrat():
            s = Strazca(profil, token, stav, **svet)
            s._zabudni(*stav["sluzby"])
            async with s.spojenie(profil.adresa("ha"), {"token": token}) as ha:
                await s._pocuvaj(ha)
        asyncio.run(vrat())
        zapis_stav(stav)


def _doklad_ai(stav: dict, teraz: float) -> str:
    """Výsledok rozhovoru alebo povolenej skúšky ostáva oddelený od miestnych povelov a dostupnosti časovača."""
    if stav.get("rozpracovane") or not 0 <= teraz - stav["cas"] <= MEDZERA:
        return "neoverene"
    if stav.get("vysledok") == "vypnute":
        return "vypnute"
    if stav.get("vysledok") not in ("overene", "porucha"):
        return "neoverene"
    if stav["sluzby"].get("brana", {}).get("zle"):
        return "neoverene"
    v = stav.get("vysledok_ai")
    if v == "porucha" and not stav["sluzby"].get("ai", {}).get("merane"):
        return "neoverene"
    if v in ("vypnute", "porucha", "odlozene"):
        return v
    cas = stav.get("odpoved_ai", stav["ai"])
    if v == "overene" and type(cas) in (int, float) and 0 < cas <= teraz < cas + HODINA:
        return v
    return "neoverene"


def prehlad(profil, teraz: float) -> list:
    """Pre kontrolu domácnosti. Čo práve nejde, krok nezastaví: aktualizácia by sa inak vrátila pre výpadok poskytovateľa AI."""
    if not profil.modul(MODUL):
        return [{"id": "strazca", "ok": True, "vysledok": "vypnute", "kontroly_24h": False, "ai": "vypnute",
                 "co": "Modul samokontrola je vypnutý, hlas nikto nestráži.", "rada": ""}]
    stav = nacitaj_stav()
    vek = int(teraz - stav["cas"])
    ok = -60 <= vek < CERSTVE
    vysledok, den = _doklad(stav, teraz)
    veta = {"neoverene": "Výsledok miestnej kontroly hlasu nie je potvrdený.",
            "odlozene": "Strážca beží, poslednú úplnú kontrolu hlasu odložil.",
            "vypnute": "Stráženie hlasu je vypnuté.",
            "porucha": "Posledná miestna kontrola hlasu odhalila poruchu.",
            "overene": "Posledná miestna kontrola povelov, hlasu a prepisu prešla."}[vysledok]
    z = [{"id": "strazca", "ok": ok, "vysledok": vysledok, "kontroly_24h": den, "ai": _doklad_ai(stav, teraz),
          "co": veta if ok else "Či hlas funguje, teraz nikto nestráži.", "rada": "" if ok else RADA}]
    zistene = vysledok in ("overene", "porucha")
    z[0]["poruchy"] = _odovzdanie(stav, teraz, zistene)
    limit = stav.get("rozpocet")
    z[0]["rozpocet"] = limit if zistene and limit in ("vycerpany", "neuplny", "pod_stropom") else "neoverene"
    return z + [{"id": c, "ok": True, "rada": "", "povedane": bool(s["povedane"]),
                 "co": f"{_zoznam([MENA[c]])} teraz {_sloveso([MENA[c]], 'nejde', 'nejdú')} ({s['dovod']})."}
                for c, s in stav["sluzby"].items() if ok and s["zle"] >= NEUSPECHOV and c != "ucet"]


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("raz", "stav", "kontrola", "straz"):
        print("Použitie: kardea_strazca.py raz | stav | kontrola | straz", file=sys.stderr)
        return 2
    if argv[0] in ("kontrola", "straz"):
        try:
            prijmi_kontrolu(sys.stdin.read(65536), None if argv[0] == "kontrola" else STRAZ_POCITACA)
            return 0
        except (OSError, ValueError, KeyError, TypeError) as e:
            co = "nočnej kontroly" if argv[0] == "kontrola" else "dennej stráže počítača"
            print(f"Výsledok {co} sa nedá uložiť ({type(e).__name__}).", file=sys.stderr)
            return 1
    try:
        profil = kardea_domacnost.nacitaj()
        if argv[0] == "stav":
            z = prehlad(profil, time.time())
            print(json.dumps(z, ensure_ascii=False, indent=1))
            return 0 if z[0]["ok"] else 1
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    except (kardea_domacnost.ChybaProfilu, OSError) as e:
        co = f"Chýba profil domácnosti alebo token ({type(e).__name__})."
        print(json.dumps([{"id": "strazca", "ok": False, "co": co, "rada": "Najprv dokončite kroky 04-ha a 06-domacnost."}],
                         ensure_ascii=False) if argv[0] == "stav" else co)
        return 3
    if profil.modul(MODUL):
        print(raz(profil, token))
    else:
        vypni(profil, token)
        print("Modul samokontrola je vypnutý.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
