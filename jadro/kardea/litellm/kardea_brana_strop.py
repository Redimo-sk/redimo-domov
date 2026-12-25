"""Náklady na AI v bráne modelov: koľko čo stálo a mesačný strop, ktorý určil človek.

Po každej odpovedi poskytovateľa pripočíta k dnešku jej cenu tak, ako ju pozná LiteLLM. Zapisuje len deň, druh práce, počet
a sumu v dolároch, nikdy text ani to, kto sa pýtal.

So stropom si pred každou platenou otázkou odloží jej hornú cenu a po odpovedi ju vyúčtuje. Čo sa do sumy nezmestí, to
poskytovateľovi nepošle: rozhovor odpovie jednou vetou, prepis reči, prirodzený hlas a pamäť dostanú odmietnutie. Na miestny
prepis dom prepne strážca hlasu (kardea_strazca.py). Ten aj prenáša strop zo stránky Domov a súčty ukladá do databázy, preto na
nej rozhovor nestojí.

Keď sa strop alebo doterajšie náklady nedajú zistiť, platené volania stoja. Bez stropu je len dom, ktorý to má zapísané: nulou
v súbore stropu, alebo v súbore nákladov, keď strop ešte nikdy nemal. Tam vlastná chyba rozhovor nikdy nezastaví.

Vlastný strop má aj LiteLLM, ten však bez jeho databázy zabudne sumu pri každom reštarte a namiesto vety vráti chybu.
Zapína ho kardea_brana_config.py, odtiaľ sú aj horné ceny.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import time
import uuid
from pathlib import Path

try:
    from litellm.integrations.custom_logger import CustomLogger
except ImportError:                             # v testoch brána nie je
    CustomLogger = object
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
ZNACKA = "redimo_domov"                         # v metadata požiadavky: "strop" odpovedala brána sama, "skuska" pýtal sa strážca
REZERVA = "redimo_domov_rezerva"                # v metadata požiadavky: pod čím je odložená jej cena
MINUTE = ("Mesačná suma na rozhovory s umelou inteligenciou sa minula, zasa pôjdu od prvého v mesiaci. "
          "Povely v dome fungujú ďalej.")
STRATENE = ("Neviem zistiť, koľko umelá inteligencia tento mesiac stála, preto rátam celú sumu ako minutú. Rozhovory zasa pôjdu "
            "od prvého v mesiaci alebo po zvýšení mesačnej sumy. Povely v dome fungujú ďalej.")
NEVIEM = ("Mesačnú sumu na umelú inteligenciu teraz neviem ustrážiť, preto nič platené neposielam. Keď to potrvá, treba ju na "
          "stránke Domov určiť znova. Povely v dome fungujú ďalej.")
STRATA, NEDOKONCENE = "stratený záznam", "bez odpovede"      # vlastné riadky v prehľade, na stránke Domov ich vidno
ODHAD = (0.4, 100_000, 8192)                    # model, ktorý nastavenie nepozná: dolárov, za koľko znakov, najdlhšia odpoveď
ZVUK = 1_920_000                                # bajtov, keď sa dĺžka nahrávky nedá zistiť: minúta reči
BEZI, HODINA = 180, 3600                        # sekundy: dlhšie odpoveď nečaká nikto; dokedy sa čaká na vyúčtovanie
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
    return DRUHY.get(re.sub(r"-zaloha\d+$", "", model), "ine")


def _vyprsalo(chyba) -> bool:
    """Na odpoveď sa už nečakalo, poskytovateľ ju však mohol zaúčtovať."""
    return getattr(chyba, "status_code", 0) in (408, 504) or "Timeout" in type(chyba).__name__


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
        self._ceny: dict = {}

    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        if preco := self._preco_nie(data):
            if _druh(str(data.get("model"))) != "rozhovor":
                raise HTTPException(429, preco)
            data["mock_response"] = preco
            data["metadata"] = {**(data.get("metadata") or {}), ZNACKA: "strop"}
        return data

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        self._skus(self._po, kwargs, True)

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        self._skus(self._po, kwargs, False)

    async def async_post_call_failure_hook(self, request_data, original_exception, user_api_key_dict, traceback_str=None):
        self._skus(self._bez_odpovede, request_data, original_exception)

    def _skus(self, praca, *udaje):
        try:
            return praca(*udaje)
        except Exception as e:                  # do záznamu ide len druh chyby
            _LOGGER.warning("Náklady na AI sa nepodarilo spočítať (%s)", type(e).__name__)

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
                return self._hlas(data, model, strop)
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
                    self._ceny[m["model_name"]] = None if m["litellm_params"].get("mock_response") else (
                        float(i.get("strop_dolarov", ODHAD[0])), int(i.get("strop_za", ODHAD[1])), int(i.get("strop_vystup", ODHAD[2])))
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                self._ceny = {}                 # platí ODHAD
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
        self._nacitaj()
        model = str(meta.get("model_group") or "")
        druh = _druh(model)
        if "skuska" in (meta.get(ZNACKA), (meta.get("requester_metadata") or {}).get(ZNACKA)):
            druh = "skuska"
        id_ = next((i for i in (meta.get(REZERVA), udaje.get("litellm_call_id")) if i in self.rezervy), None)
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
        if druh == "rozhovor":
            kod = getattr(udaje.get("exception"), "status_code", 0) or 0
            self.zlyhania = {"za_sebou": 0 if ok else self.zlyhania["za_sebou"] + 1, "kod": 0 if ok else int(kod),
                             "cas": int(time.time())}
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
        docasny.write_text(json.dumps({"dni": self.dni, "modely": self.modely, "zlyhania": self.zlyhania, "rezervy": self.rezervy,
                                       "strop": self.znamy, "strata": self.strata}, ensure_ascii=False), encoding="utf-8")
        os.replace(docasny, SUBOR)


strop = Strop()
if CustomLogger is not object:                  # len v bráne, v testoch nie
    strop._skus(strop.zaloz)
