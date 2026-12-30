"""Návrh profilu domácnosti z Home Assistanta.

Prečíta oblasti, zariadenia a entity z Home Assistanta cez WebSocket (len čítanie)
a pripraví návrh profilu, ktorý človek len potvrdí a opraví. Token číta zo súboru
/etc/kardea/ha_token – nikdy z argumentu a nikdy ho nevypíše.

Použitie: python3 -I kardea_navrh_profilu.py navrh --vystup <priečinok>
          [--existujuci <priečinok>] [--ha http://<adresa>]
Návratový kód: 0 = návrh zapísaný, 1 = chyba, 2 = chybné použitie.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kardea_domacnost import PREDVOLENE_MENO, izbove_kurenie, meno_asistentky, spoj_roly

CESTA_TOKEN = Path("/etc/kardea/ha_token")
TVARY = Path(__file__).resolve().parents[1] / "data" / "miestnosti_tvary.json"
MAX_OTAZOK = 12
MAX_SPRAVA = 64 * 1024 * 1024      # stavy stoviek zariadení majú aj viac než 1 MB
CAS_ODPOVEDE_S = 30
SLOVO_Z_VYROBY = "Okay Nabu"       # na čo počúva jednotka, ktorá o sebe nič nepovedala
SLOVO_BEZ_JEDNOTKY = "hej kardea"  # v profile, kým v dome nie je jednotka a nikto žiadne nevybral

ZNAME_MODULY = (
    "hlas", "svetla", "hudba", "budik", "rano_vecer", "kurenie", "portal",
    "pamat", "kamery", "tv", "zavlaha", "agenti", "kanal", "odchod", "dohlad", "siet", "samokontrola",
    "nakup", "casovac", "spotrebice", "vzduch", "otazky",
)

# Citlivé zariadenia pre otázku človeku: (doména, trieda) -> ako ich pomenovať a ktorým zámenom.
CITLIVE = {
    ("lock", None): ("zámok", "ho"),
    ("cover", "garage"): ("garážovú bránu", "ju"),
    ("cover", "gate"): ("vjazdovú bránu", "ju"),
    ("cover", "door"): ("dvere na motor", "ich"),
    ("alarm_control_panel", None): ("alarm", "ho"),
    ("siren", None): ("sirénu", "ju"),
    ("camera", None): ("kameru", "ju"),
    ("valve", None): ("uzáver vody alebo plynu", "ho"),
    ("water_heater", None): ("kotol alebo iný ohrev", "ho"),
}

# Čo robí nový dom sám od prvého dňa, aj keď preň ešte nič nemá. Ostatné moduly zapne, keď nájde ich zariadenia, a závlahu
# s kamerami len ponúkne otázkou: ide o vodu a súkromie.
OD_PRVEHO_DNA = {"hlas", "dohlad", "rano_vecer", "odchod", "pamat", "siet", "samokontrola", "nakup", "casovac", "vzduch",
                 "otazky"}
# V dome, ktorý už beží, sa modul, ktorý jeho profil nepozná, sám nezapne. Tieto štyri mal vždy.
AJ_V_STAROM = {"hlas", "svetla", "kurenie", "siet"}

# Podľa mena izby bez diakritiky: kde sa spí, kadiaľ sa len prechádza a kade sa vchádza.
SPALNA = re.compile(r"(?!.*(?:obyv|denn|hern|prac|jedal|kupel|\bwc\b)).*(?:spaln|loznic|detsk|\bizba\b)")
PRECHOD = re.compile(r"chodb|predsien|zadver|vchod|schod|satnik|komor|spajz|sklad|pivnic|povala|technick|upratov|kotoln")
VSTUP = (re.compile(r"predsien|zadver|vchod"), re.compile(r"chodb"))
# Zariadenia, ktoré sa podľa druhu nespoznajú, len podľa mena bez diakritiky.
MRAZNICKA = re.compile(r"mrazni|mrazak|mraziar|freezer")
CHLADNICKA = re.compile(r"chladni|fridge|refrigerator")
NIE_CHLAD = re.compile(r"ciel|nastaven|pozadovan|target|setpoint|set point|okol|ambient|kompresor")
DAZD = re.compile(r"\b(?:dazd|rain|prsi)")
POLIEVA = re.compile(r"zavlah|zavlaz|polieva|polev|postrek|irrigat|sprinkler")
ZAHRADA = re.compile(r"zahrad|dvor|sklenik|travnik|zahon|garden|lawn")
POHYB = ("motion", "occupancy", "presence")
# Meno prístroja alebo zásuvky, do ktorej je zapojený.
SPOTREBICE = {"pracka": re.compile(r"\bprack|\bwash(?!basin)"), "susicka": re.compile(r"\bsusick|\bdryer|\btumble"),
              "umyvacka": re.compile(r"\bumyvack|\bmyck|\bdish ?wash")}
NIE_SPOTREBIC = re.compile(r"vlas|\bruk|\bovoc|\bhair|\bhand|\bfruit")
STAV_PROGRAMU = re.compile(r"(?:operation|machine|appliance|current|washer|dryer|dishwasher)_(?:state|status)$")
# V kúpeľni odsáva každý ventilátor, vypínač len vtedy, keď to má v mene.
MOKRO = re.compile(r"kupel|\bwc\b|zachod|toalet|sprch|bathroom")
ODSAVA = re.compile(r"ventilat|vetrak|odsav|odvetr|exhaust|extractor|\bfan\b")
CISTI = re.compile(r"cistic|purif|air clean")
VZDUCH = ("humidity", "carbon_dioxide", "pm25")
PLNY_KOS = re.compile(r"(?=.*(?:\bkos|zasobnik|nadob|\bbin\b|dust))(?=.*(?:\bpln|\bfull))")

NAZVY_NOVINIEK = {"svetla": "svetlá", "kurenie": "kúrenie", "tv": "televízor", "budik": "budík", "hudba": "hudba",
                  "nakup": "nákupný zoznam", "casovac": "minútky", "spotrebice": "spotrebiče a vysávač",
                  "vzduch": "vlhkosť a vzduch", "otazky": "odpovede na bežné otázky"}
# Rola, ktorú nájde návrh sám: modul, ktorému patrí, a čo s ňou dom robí. Bežiacemu domu sa len ponúkne, jednou otázkou.
NAJDENE = {
    "oznamenia.telefony": ("hlas", "správy do telefónov"),
    "svetla.pohyb_": ("svetla", "svetlo podľa pohybu na chodbe"),
    "svetla.jas_": ("svetla", ""),
    "svetla.prichod": ("odchod", "svetlo pri príchode domov"),
    "chladenie.mraznicka": ("dohlad", "stráženie mrazničky"),
    "chladenie.chladnicka": ("dohlad", "stráženie chladničky"),
    "pocasie.dazd": ("dohlad", "dažďový snímač"),
    "pocasie.domov": ("rano_vecer", "počasie v rannom prehľade"),
    "budik.reproduktor": ("budik", "reproduktor na budenie"),
    "budik.svetlo": ("budik", "pomalé svitanie pred budíkom"),
    "spotrebice.": ("spotrebice", "spotrebiče a vysávač"),
    "vzduch.ventilator_": ("vzduch", "odsávanie vlhkosti"),
    "vzduch.cisticky": ("vzduch", "tichú čističku v noci"),
}

MAX_ID = 20                        # profil povoľuje 24 znakov, zvyšok je pre poradové číslo
RE_ID_OSOBY = re.compile(r"^[a-z0-9_]{2,24}$")


class ChybaNavrhu(Exception):
    """Chyba návrhu s hláškou pre človeka; nikdy neobsahuje token."""


class HaSpojenie:
    """Jediné spojenie s Home Assistantom cez WebSocket; test ho nahradí."""

    def __init__(self, adresa: str, token: str) -> None:
        self._adresa = adresa
        self._token = token
        self._ws = None
        self._id = 0

    async def _prijmi(self) -> dict:
        return json.loads(await asyncio.wait_for(self._ws.recv(), CAS_ODPOVEDE_S))

    async def __aenter__(self) -> "HaSpojenie":
        import websockets

        self._ws = await websockets.connect(self._adresa, max_size=MAX_SPRAVA)
        prva = await self._prijmi()
        if prva.get("type") != "auth_required":
            raise ChybaNavrhu("Home Assistant neočakával prihlásenie; skontrolujte adresu.")
        await self._ws.send(json.dumps({"type": "auth", "access_token": self._token}))
        odpoved = await self._prijmi()
        if odpoved.get("type") != "auth_ok":
            raise ChybaNavrhu(
                "Home Assistant odmietol prihlásenie. Skontrolujte, či token v súbore "
                f"{CESTA_TOKEN} je platný dlhodobý prístupový token."
            )
        return self

    async def __aexit__(self, *exc) -> bool:
        if self._ws is not None:
            await self._ws.close()
        return False

    async def _zavolaj(self, typ: str, **polia):
        self._id += 1
        await self._ws.send(json.dumps({"id": self._id, "type": typ, **polia}))
        while True:
            msg = await self._prijmi()
            if msg.get("id") == self._id:
                if not msg.get("success"):
                    raise ChybaNavrhu(f"Home Assistant odmietol príkaz '{typ}'.")
                return msg.get("result")

    async def nacitaj_vsetko(self) -> tuple:
        """Len číta: oblasti, zariadenia, entity a stavy z Home Assistanta."""
        oblasti = await self._zavolaj("config/area_registry/list")
        zariadenia = await self._zavolaj("config/device_registry/list")
        entity = await self._zavolaj("config/entity_registry/list")
        stavy = await self._zavolaj("get_states")
        return oblasti, zariadenia, entity, stavy

    async def budiace_slova(self, entity: list) -> dict:
        """Hlasová jednotka -> (na čo počúva, čo ponúka). Jednotka, ktorá práve neodpovie, návrh nezdrží."""
        von = {}
        for eid in sorted(e["entity_id"] for e in entity if _je_jednotka(e)):
            try:
                k = await self._zavolaj("assist_satellite/get_configuration", entity_id=eid) or {}
            except (ChybaNavrhu, TimeoutError):
                k = {}
            ponuka = {w["id"]: w["wake_word"] for w in k.get("available_wake_words") or []}
            von[eid] = ([ponuka.get(i, i) for i in k.get("active_wake_words") or []], list(ponuka.values()))
        return von


def nacitaj_token(cesta=CESTA_TOKEN) -> str:
    try:
        token = Path(cesta).read_text(encoding="utf-8").strip()
    except OSError:
        raise ChybaNavrhu(
            f"Chýba súbor s tokenom {cesta}. Vytvorte ho (práva 600, vlastník root) "
            "a vložte doň dlhodobý prístupový token z Home Assistanta."
        )
    if not token:
        raise ChybaNavrhu(
            f"Súbor {cesta} je prázdny. Vložte doň dlhodobý prístupový token "
            "z Home Assistanta."
        )
    return token


def _ws_adresa(ha_url: str) -> str:
    casti = urlsplit(ha_url if "://" in ha_url else "http://" + ha_url)
    schema = "wss" if casti.scheme == "https" else "ws"
    cesta = casti.path.rstrip("/") + "/api/websocket"
    return urlunsplit((schema, casti.netloc, cesta, "", ""))


def _ha_adresa(args, existujuci: Path | None) -> str:
    if args.ha:
        return args.ha
    if existujuci is not None:
        try:
            stroje = json.loads((existujuci / "stroje.json").read_text(encoding="utf-8"))
            ha = stroje["ha"]
            return f"http://{ha['adresa']}:{ha['port']}"
        except (OSError, ValueError, KeyError, TypeError):
            pass
    raise ChybaNavrhu(
        "Neviem adresu Home Assistanta. Použite --ha http://<adresa> "
        "alebo --existujuci s vyplneným stroje.json."
    )


def _norm(text) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(text)).strip().lower())


def _bez_diakritiky(text) -> str:
    nfd = unicodedata.normalize("NFD", str(text))
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn").lower()


def _slova(text) -> str:
    """„Okay, Nabu!“ aj „okay nabu“ je to isté slovo."""
    return re.sub(r"[^a-z0-9]+", " ", _bez_diakritiky(text)).strip()


def _id_z_nazvu(nazov: str) -> str:
    id_ = re.sub(r"[^a-z0-9]+", "_", _bez_diakritiky(nazov)).strip("_")
    return id_[:MAX_ID].strip("_") if len(id_) >= 2 else "miestnost"


def _nacitaj_tvary() -> dict:
    try:
        data = json.loads(TVARY.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ChybaNavrhu(f"Súbor s tvarmi miestností {TVARY} je chybný: {e}.")
    return {_norm(kluc): v for kluc, v in data.items()}


def _viditelna(e: dict) -> bool:
    return not e.get("hidden_by") and not e.get("disabled_by") and not e.get("entity_category")


def _je_jednotka(e: dict) -> bool:
    return e["entity_id"].startswith("assist_satellite.") and _viditelna(e)


def _oblast_entity(e: dict, zariadenia: dict) -> str | None:
    if e.get("area_id"):
        return e["area_id"]
    z = zariadenia.get(e.get("device_id") or "")
    return z.get("area_id") if z else None


def _device_class(e: dict, stavy: dict) -> str | None:
    dc = e.get("device_class")
    if dc:
        return dc
    stav = stavy.get(e.get("entity_id")) or {}
    return (stav.get("attributes") or {}).get("device_class")


def _nazov_entity(e: dict, stavy: dict) -> str:
    stav = stavy.get(e.get("entity_id")) or {}
    return (stav.get("attributes") or {}).get("friendly_name") or e.get("entity_id", "")


def _citlive_navrh() -> dict:
    """Bez súhlasu vlastníka hlas neovláda nič citlivé."""
    return {"zamky": False, "brany": False, "alarm": False, "kamery": False, "ventily": False,
            "ohrev": False, "teplota": {"najmenej": 7, "najviac": 26}}


def _otazka_citlive(entity_list: list, stavy: dict, meno: str) -> str | None:
    """Jedna otázka na všetko citlivé, čo v domácnosti je; None, keď tam nič také nie je."""
    su = set()
    for e in filter(_viditelna, entity_list):
        domena = e["entity_id"].split(".", 1)[0]
        if domena == "climate" and not izbove_kurenie((stavy.get(e["entity_id"]) or {}).get("attributes") or {}):
            domena = "water_heater"                # kotol a sauna sa často hlásia ako kúrenie
        su.add((domena, _device_class(e, stavy) if domena == "cover" else None))
    nasiel = [v for k, v in CITLIVE.items() if k in su]
    if not nasiel:
        return None
    mena = [n for n, _ in nasiel]
    zoznam = " a ".join([", ".join(mena[:-1]), mena[-1]] if mena[1:] else mena)
    zameno = "ich" if mena[1:] else nasiel[0][1]
    return f"Našiel som {zoznam}. Smie {zameno} {meno} ovládať hlasom? Navrhujem nie."


def _unikatne_id(zaklad: str, pouzite: set) -> str:
    id_ = zaklad
    i = 2
    while id_ in pouzite:
        id_ = f"{zaklad}_{i}"
        i += 1
    pouzite.add(id_)
    return id_


def _hodnota(data, cesta: list) -> str:
    """Miesto v návrhu, na ktoré sa otázka pýta, ako text. Kým je rovnaké ako pri otázke, človek ešte nič nezmenil."""
    for kluc in cesta:
        if isinstance(data, list):              # miestnosť podľa id
            data = next((m for m in data if m.get("id") == kluc), None)
        else:
            data = data.get(kluc) if isinstance(data, dict) else None
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def _jednotky_izby(ents: list, stavy: dict) -> dict:
    """Hlasové jednotky a reproduktory miestnosti, zoradené podľa abecedy."""
    return {"satelit": sorted(e["entity_id"] for e in ents if e["entity_id"].startswith("assist_satellite.")),
            "reproduktor": sorted(e["entity_id"] for e in ents if e["entity_id"].startswith("media_player.")
                                  and _device_class(e, stavy) == "speaker")}


def _opytaj_sa_na_jednotky(mid: str, nazov: str, najdene: dict, otazka) -> None:
    for kluc, text in (("satelit", "Ktorý satelit v miestnosti „{}“ má počúvať?"),
                       ("reproduktor", "Ktorý reproduktor v miestnosti „{}“ má hlásiť?")):
        if len(najdene.get(kluc) or []) > 1:
            otazka(f"{kluc}-{mid}", text.format(nazov), najdene[kluc][0], f"miestnosti.json [{mid}].{kluc}",
                   "miestnosti", mid, kluc)


def _otazka_mena(jednotky: dict) -> str:
    """Meno a budiace slovo sú dve veci: jednotka počúva len na slovo, pre ktoré má model."""
    zapnute = list(dict.fromkeys(s for j in jednotky.values() for s in j[0]))
    teraz = f"Teraz počúva na „{'“, „'.join(zapnute)}“." if zapnute else "Na meno ešte nepočúva."
    return ("Ako sa má volať vaša asistentka? Meno napíšte, alebo napíšte: nech si vyberie sama. Hlasovú jednotku budete "
            f"ďalej oslovovať jej budiacim slovom. {teraz}")


def _budiace_slovo(jednotky: dict, otazka) -> str:
    """Navrhne to, na čo jednotka naozaj počúva. Program ho na nej nemení, iné si na nej zapne človek."""
    zapnute, ponuka = (list(dict.fromkeys(s for j in jednotky.values() for s in j[i])) for i in (0, 1))
    navrh = (zapnute or [SLOVO_Z_VYROBY])[0]
    teraz = f"Teraz je na nej zapnuté „{'“, „'.join(zapnute)}“." if zapnute else "Aké je na nej zapnuté, sa nedá zistiť."
    if ponuka:
        teraz += f" Ponúka: „{'“, „'.join(ponuka)}“."
    otazka("budiace-slovo", f"Na aké slovo má počúvať hlasová jednotka? {teraz} Iné zapnete v Home Assistante na stránke "
                            "zariadenia.", navrh, "domacnost.json asistentka.budiace_slovo",
           "domacnost", "asistentka", "budiace_slovo")
    return navrh


class _Najdene:
    """Nájde v Home Assistante, čo dom potrebuje, aby sa ozval od prvého dňa: rola -> zariadenia. Čo nevie určite, na to sa pýta.

    `chce(rola)` povie, či rolu ešte treba, `nova(miestnosť)`, či izba ešte nie je v profile."""

    def __init__(self, miestnosti: list, entity: list, zariadenia: dict, stavy: dict, otazka, chce, nova) -> None:
        self.miestnosti, self.zariadenia, self.stavy = miestnosti, zariadenia, stavy
        self.otazka, self.chce, self.nova = otazka, chce, nova
        self.entity = sorted(filter(_viditelna, entity), key=lambda e: e["entity_id"])

    def _su(self, domena: str, *druhy, v: str | None = None) -> list:
        return [e for e in self.entity if e["entity_id"].startswith(domena + ".")
                and (not druhy or _device_class(e, self.stavy) in druhy)
                and (v is None or _oblast_entity(e, self.zariadenia) == v)]

    def _meno(self, e: dict) -> str:
        """Názov entity, jej označenie a meno prístroja, bez diakritiky a po slovách."""
        z = self.zariadenia.get(e.get("device_id") or "") or {}
        pristroj = z.get("name_by_user") or z.get("name") or ""
        return _slova(f"{_nazov_entity(e, self.stavy)} {e['entity_id'].partition('.')[2]} {pristroj}")

    def _atribut(self, e: dict, meno: str):
        return ((self.stavy.get(e["entity_id"]) or {}).get("attributes") or {}).get(meno)

    def _izba(self, e: dict) -> str:
        oblast = _oblast_entity(e, self.zariadenia)
        return next((_slova(m["nazov"]) for m in self.miestnosti if m["oblast_ha"] == oblast), "")

    def telefony(self) -> dict:
        """Aplikácia v telefónoch, podľa ktorých Home Assistant pozná polohu ľudí. Keď sa k ľuďom priradiť nedajú, všetky."""
        app = [e for e in self._su("notify") if e.get("platform") == "mobile_app"]
        sleduje = {t for e in self._su("person") for t in self._atribut(e, "device_trackers") or []}
        ich = {e.get("device_id") for e in self.entity if e["entity_id"] in sleduje} - {None}
        return {"oznamenia.telefony": [e["entity_id"] for e in app if e.get("device_id") in ich] or [e["entity_id"] for e in app]}

    def chladenie(self) -> dict:
        """Teplomery v mrazničke a chladničke. Názov entity má prednosť, „chladnička s mrazničkou“ ako prístroj je oboje."""
        von: dict = {"chladenie.mraznicka": [], "chladenie.chladnicka": []}
        for e in self._su("sensor", "temperature"):
            for meno in (_slova(e.get("name") or e.get("original_name") or ""), self._meno(e)):
                je = [rola for rola, vzor in zip(von, (MRAZNICKA, CHLADNICKA)) if vzor.search(meno)]
                if je:
                    if len(je) == 1 and not NIE_CHLAD.search(meno):
                        von[je[0]].append(e["entity_id"])
                    break
        return von

    def pohyb(self) -> dict:
        """Svetlo na pohyb len tam, kadiaľ sa prechádza. Kto v izbe sedí bez pohnutia, toho snímač nevidí a ostal by potme."""
        von, sedi = {}, []
        for m in self.miestnosti:
            snimace = [e["entity_id"] for e in self._su("binary_sensor", *POHYB, v=m["oblast_ha"])]
            if not snimace or not self._su("light", v=m["oblast_ha"]):
                continue
            if PRECHOD.search(_slova(m["nazov"])):
                von[f"svetla.pohyb_{m['id']}"] = snimace
                jas = self._su("sensor", "illuminance", v=m["oblast_ha"])
                von[f"svetla.jas_{m['id']}"] = jas[0]["entity_id"] if jas else None
            elif self.nova(m) and self.chce(f"svetla.pohyb_{m['id']}"):
                sedi.append(m)
        if sedi:
            rola = f"svetla.pohyb_{sedi[0]['id']}"
            self.otazka("svetla-pohyb", f"Snímač pohybu má aj: {', '.join(m['nazov'] for m in sedi)}. Má sa tam svetlo samo "
                        "rozsvecovať a po troch minútach bez pohybu zhasnúť? Kto sedí alebo leží, toho snímač nevidí, preto "
                        "navrhujem nie.", "nie", f"roly.json {rola}, zoznam snímačov pohybu tej izby", "roly", rola)
        return von

    def prichod(self) -> dict:
        svetla = [[e["entity_id"] for e in self._su("light", v=m["oblast_ha"])]
                  for vzor in VSTUP for m in self.miestnosti if vzor.search(_slova(m["nazov"]))]
        return {"svetla.prichod": next(filter(None, svetla), [])}

    def budik(self) -> dict:
        """Budí reproduktor v každej izbe, kde sa spí, spálňa je prvá. Keď tam žiadny nie je, jeden z ostatných."""
        maju = sorted((m for m in self.miestnosti if m.get("reproduktor")), key=lambda m: not m.get("hlasenia"))
        spi = sorted((m for m in maju if SPALNA.match(_slova(m["nazov"]))), key=lambda m: "spaln" not in _slova(m["nazov"]))
        if not spi and maju[1:] and self.chce("budik.reproduktor"):
            self.otazka("budik", f"Ktorý reproduktor má budiť? V spálni žiadny nie je, navrhujem ten, čo je {maju[0]['kde']}.",
                        maju[0]["reproduktor"], "roly.json budik.reproduktor", "roly", "budik.reproduktor")
        # Svetlo, ktoré sa nedá stmievať, by sa rozsvietilo naraz a prudko.
        svetla = [e["entity_id"] for m in spi for e in self._su("light", v=m["oblast_ha"])
                  if set(self._atribut(e, "supported_color_modes") or ()) - {"onoff", "unknown"}]
        return {"budik.reproduktor": list(dict.fromkeys(m["reproduktor"] for m in spi or maju[:1])), "budik.svetlo": svetla}

    def pocasie(self) -> dict:
        predpovede = [e["entity_id"] for e in self._su("weather")]
        if predpovede[1:] and self.chce("pocasie.domov"):
            self.otazka("pocasie", "Ktorá predpoveď počasia platí pre váš dom?", predpovede[0], "roly.json pocasie.domov",
                        "roly", "pocasie.domov")
        # Dažďový snímač je pre Home Assistant často „vlhkosť“. Bez roly by ho dohľad aj v noci hlásil ako vodu na zemi.
        dazd = [e["entity_id"] for e in self._su("binary_sensor", "moisture", None) if DAZD.search(self._meno(e))]
        return {"pocasie.domov": next(iter(predpovede), None), "pocasie.dazd": dazd}

    def spotrebice(self) -> dict:
        """Práčka, sušička a umývačka podľa mena. Vlastný stav má prednosť pred odberom zásuvky, koniec programu v ňom vidno hneď.
        Vysávač je prvý podľa abecedy."""
        von, vzory = {}, list(SPOTREBICE.values())
        stav = [e for e in self._su("sensor") if STAV_PROGRAMU.search(e.get("translation_key") or e["entity_id"])
                or e.get("translation_key") in ("state", "status") and _device_class(e, self.stavy) == "enum"]
        odber = [e for e in self._su("sensor", "power") if self._atribut(e, "unit_of_measurement") in ("W", "kW")]
        for i, (id_, vzor) in enumerate(SPOTREBICE.items()):
            def je(e, vzor=vzor, predosle=vzory[:i]):               # práčka so sušičkou je jeden prístroj
                meno = self._meno(e)
                return vzor.search(meno) and not any(v.search(meno) for v in (*predosle, NIE_SPOTREBIC))
            if e := next(filter(je, (*stav, *odber)), None):
                von[f"spotrebice.{id_}"] = e["entity_id"]
                von.update({f"spotrebice.{id_}_dvere": d["entity_id"] for d in self._su("binary_sensor", "door", "opening")[::-1]
                            if je(d) or d.get("device_id") and d["device_id"] == e.get("device_id")})
        for v in self._su("vacuum")[:1]:
            von["spotrebice.vysavac"] = v["entity_id"]
            von.update({"spotrebice.vysavac_kos": k["entity_id"] for k in self._su("binary_sensor")
                        if v.get("device_id") and k.get("device_id") == v["device_id"] and PLNY_KOS.search(self._meno(k))})
        return von

    def vzduch(self) -> dict:
        """Vlhkomery a snímače vzduchu si modul nájde sám podľa miestnosti, tu sú len zariadenia, ktoré má ovládať."""
        meria_prach = {e.get("device_id") for e in self._su("sensor", "pm25")} - {None}
        cisticky = [e for e in self._su("fan") if CISTI.search(self._meno(e)) or e.get("device_id") in meria_prach]
        von = {"vzduch.cisticky": [e["entity_id"] for e in cisticky]}
        for m in self.miestnosti:
            if MOKRO.search(_slova(m["nazov"])):
                fuka = [e for e in (*self._su("fan", v=m["oblast_ha"]), *self._su("switch", v=m["oblast_ha"]))
                        if e not in cisticky and (e["entity_id"].startswith("fan.") or ODSAVA.search(self._meno(e)))]
                von[f"vzduch.ventilator_{m['id']}"] = fuka[0]["entity_id"] if fuka else None
        return von

    def meria_vzduch(self) -> bool:
        return bool(self._su("sensor", *VZDUCH))

    def roly(self) -> dict:
        vsetky = {**self.telefony(), **self.pohyb(), **self.prichod(), **self.chladenie(), **self.pocasie(), **self.budik(),
                  **self.spotrebice(), **self.vzduch()}
        von = {rola: v for rola, v in vsetky.items() if v and self.chce(rola)}
        dvierka = [v for rola, v in von.items() if rola.startswith("spotrebice.") and rola.endswith("_dvere")]
        if dvierka and self.chce("dom.nehlasit"):
            von["dom.nehlasit"] = dvierka               # práčka má byť po praní otvorená, pred spaním o nej netreba hovoriť
        return von

    def ponuky(self) -> dict:
        """Kamery a závlaha: zariadenia zapíše do rolí a raz sa opýta. Rola v profile znamená, že sa už pýtal."""
        von: dict = {}
        kamery = sorted({e.get("device_id") or e["entity_id"]: e["entity_id"] for e in reversed(self._su("camera"))}.values())
        if kamery and self.chce("kamery.zoznam"):            # prístroj s viacerými prúdmi obrazu je jedna kamera
            von["kamery.zoznam"] = kamery
            kolko = "kameru" if len(kamery) == 1 else f"kamery, spolu {len(kamery)}"
            self.otazka("kamery", f"Našiel som {kolko}. Má dom napísať do telefónov, keď niektorá kamera vyše hodiny nedáva "
                        "obraz? Upozornenia a snímky o ľuďoch sú v tejto verzii vypnuté. Bez vášho áno sa kamery "
                        "nepoužijú.", "nie", "domacnost.json moduly.kamery, pri áno true",
                        "domacnost", "moduly", "kamery")
        voda = [e for e in (*self._su("valve"), *self._su("switch"))
                if _device_class(e, self.stavy) != "gas" and "hlavn" not in self._meno(e)
                and (POLIEVA.search(self._meno(e))
                     or e["entity_id"].startswith("valve.") and ZAHRADA.search(f"{self._izba(e)} {self._meno(e)}"))]
        if voda and self.chce("zavlaha.okruhy"):
            von["zavlaha.okruhy"] = [e["entity_id"] for e in voda]
            von.update({"zavlaha.pocasie": e["entity_id"] for e in self._su("weather")[:1]})
            mena = ", ".join(_nazov_entity(e, self.stavy) for e in voda[:3]) + (" a ďalšie" if voda[3:] else "")
            self.otazka("zavlaha", f"Toto vyzerá ako závlaha: {mena}. Má dom sám polievať podľa dní a počasia? Bez vášho áno "
                        "voda nepotečie a okruhy sa potom zapínajú po jednom.", "nie",
                        "domacnost.json moduly.zavlaha, pri áno true", "domacnost", "moduly", "zavlaha")
        return von

    def kalendare(self) -> None:
        """Udalosti sa čítajú nahlas a počuje ich každý, preto spoločný kalendár vyberie človek."""
        su = [_nazov_entity(e, self.stavy) for e in self._su("calendar") if e.get("platform") != "holiday"]
        if su and self.chce("kalendar.rodina"):
            self.otazka("kalendar", f"Našiel som kalendáre: {', '.join(su[:4])}{' a ďalšie' if su[4:] else ''}. Ktorý má "
                        "domácnosť spoločný? Jeho udalosti dom ráno a večer povie nahlas. Bez odpovede nečíta žiadny.",
                        "žiadny", "roly.json kalendar.rodina", "roly", "kalendar.rodina")


def _dopln_jednotky(miestnost: dict, najdene: dict, obsadene: set, otazka) -> dict:
    """Potvrdenej miestnosti doplní len to, čo v nej chýba; jednotku pridanú neskôr by inak profil nepoznal."""
    nove = {k: [e for e in v if e not in obsadene] for k, v in najdene.items() if miestnost.get(k) is None}
    _opytaj_sa_na_jednotky(miestnost.get("id"), miestnost.get("nazov"), nove, otazka)
    return {**miestnost, **{k: v[0] for k, v in nove.items() if v}}


def navrh_z_udajov(oblasti, zariadenia_list, entity_list, stavy_list,
                   existujuci: Path | None = None, ha_adresa: str = "", slova: dict | None = None) -> dict:
    """Z údajov Home Assistanta pripraví návrh profilu (čistá funkcia). `slova` vracia HaSpojenie.budiace_slova."""
    tvary = _nacitaj_tvary()
    zariadenia = {z.get("id"): z for z in zariadenia_list}
    stavy = {s.get("entity_id"): s for s in stavy_list}
    oblasti_po_id = {o.get("area_id"): o for o in oblasti}

    podla_oblasti: dict[str, list] = {}
    for e in entity_list:
        if not _viditelna(e):
            continue
        obl = _oblast_entity(e, zariadenia)
        if obl:
            podla_oblasti.setdefault(obl, []).append(e)

    otazky: list[dict] = []

    def otazka(id_: str, otazka_text: str, navrh: str, kam: str, *cesta: str) -> None:
        otazky.append({"id": id_, "otazka": otazka_text, "navrh": navrh, "kam": kam, "cesta": list(cesta)})

    # --- existujúci profil: potvrdené sa nemení, doplní sa len nové ---
    ex_dom = ex_stroje = ex_miestnosti = ex_roly = None
    ex_otazky, pytane, prijaty = [], set(), False
    if existujuci is not None:
        def _citaj(nazov):
            try:
                return json.loads((existujuci / nazov).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
        ex_dom = _citaj("domacnost.json")
        ex_stroje = _citaj("stroje.json")
        ex_miestnosti = _citaj("miestnosti.json")
        ex_roly = _citaj("roly.json")
        ex_otazky = _citaj("otazky.json") or []     # má ich len rozrobený návrh, prijatý profil nie
        pytane = {o.get("id") for o in ex_otazky}
        prijaty = ex_dom is not None and not (existujuci / "otazky.json").is_file()
        # Čo človek ešte nezmenil, na to sa opakovaný beh nesmie prestať pýtať. Domácnosť by ostala bez mena.
        ex = {"domacnost": ex_dom, "miestnosti": ex_miestnosti, "roly": json.loads(json.dumps(ex_roly))}
        ex_otazky = [o for o in ex_otazky if not o.get("cesta") or o.get("hodnota") == _hodnota(ex, o["cesta"])]
        if ex_roly:
            spoj_roly(ex_roly)

    # --- miestnosti z oblastí ---
    id_oblasti = {m.get("oblast_ha"): m.get("id") for m in ex_miestnosti or []}
    pouzite_id: set = set(id_oblasti.values())
    miestnosti: list[dict] = []
    svetla_vsade: list[str] = []
    klimy_vsade: list[str] = []
    for oblast in sorted(oblasti, key=lambda o: _norm(o.get("name") or "")):
        oblast_id = oblast.get("area_id")
        nazov = oblast.get("name") or oblast_id
        ents = podla_oblasti.get(oblast_id, [])
        nova = oblast_id not in id_oblasti          # na potvrdenú miestnosť sa už nepýta
        mid = _unikatne_id(_id_z_nazvu(nazov), pouzite_id) if nova else id_oblasti[oblast_id]
        tvar = tvary.get(_norm(nazov))
        if tvar:
            kde, kam, vnutorna = tvar["kde"], tvar["kam"], bool(tvar.get("vnutorna", True))
        else:
            kde = f"v miestnosti {nazov}"
            kam = f"do miestnosti {nazov}"
            vnutorna = True
            if nova:
                otazka(f"miestnost-{mid}",
                       f"Ako sa má volať miestnosť „{nazov}“ v príkazoch? "
                       f"Navrhujem „{kde}“ a „{kam}“.",
                       kde, f"miestnosti.json [{mid}].kde", "miestnosti", mid, "kde")
        najdene = _jednotky_izby(ents, stavy)
        satelit, reproduktor = (next(iter(najdene[k]), None) for k in ("satelit", "reproduktor"))
        if nova:
            _opytaj_sa_na_jednotky(mid, nazov, najdene, otazka)
        miestnosti.append({
            "id": mid, "nazov": nazov, "kde": kde, "kam": kam,
            "oblast_ha": oblast_id, "satelit": satelit,
            "reproduktor": reproduktor,
            "hlasenia": bool(reproduktor and vnutorna),
        })
        svetla_vsade += sorted(e["entity_id"] for e in ents
                               if e["entity_id"].startswith("light."))
        klimy_vsade += sorted(e["entity_id"] for e in ents
                             if e["entity_id"].startswith("climate."))

    # --- roly ---
    roly: dict = {}
    for m in miestnosti:
        ents = podla_oblasti.get(m["oblast_ha"], [])
        svetla = sorted(e["entity_id"] for e in ents
                        if e["entity_id"].startswith("light."))
        if svetla:
            roly[f"svetla.{m['id']}"] = svetla
        klimy = sorted(e["entity_id"] for e in ents
                       if e["entity_id"].startswith("climate."))
        if klimy:
            roly[f"termostat.{m['id']}"] = klimy[0]
            if len(klimy) > 1 and f"termostat.{m['id']}" not in (ex_roly or {}):
                otazka(f"termostat-{m['id']}",
                       f"Ktorý termostat v miestnosti „{m['nazov']}“ je hlavný?",
                       klimy[0], f"roly.json termostat.{m['id']}", "roly", f"termostat.{m['id']}")
    if len(klimy_vsade) == 1:
        roly["termostat.hlavny"] = klimy_vsade[0]

    dvere = []
    for e in entity_list:
        if not _viditelna(e) or not e["entity_id"].startswith("binary_sensor."):
            continue
        if _device_class(e, stavy) != "door":
            continue
        obl = _oblast_entity(e, zariadenia)
        nazov_oblasti = _norm((oblasti_po_id.get(obl) or {}).get("name") or "")
        nazov_e = _bez_diakritiky(_nazov_entity(e, stavy) + " " + e["entity_id"])
        if nazov_oblasti in ("predsieň", "chodba") or "vchod" in nazov_e:
            dvere.append(e["entity_id"])
    if dvere:
        roly["dvere.vchod"] = sorted(dvere)

    # Ten istý televízor sa cez viac integrácií hlási viackrát, preto z izby len jeden. Dvakrát zapísaný by sa dvakrát stišoval.
    televizory: dict = {}
    for eid, e in sorted((e["entity_id"], e) for e in entity_list if e["entity_id"].startswith("media_player.")
                         and _viditelna(e) and _device_class(e, stavy) == "tv"):
        televizory.setdefault(_oblast_entity(e, zariadenia) or eid, []).append(eid)
    if televizory:
        roly["tv.televizory"] = sorted(v[0] for v in televizory.values())
        if sum(map(len, televizory.values())) > 1 and "tv.televizory" not in (ex_roly or {}):
            otazka("televizory", "Našiel som viac televízorov. Ktorý je hlavný? Platí preň povel z izby, kde televízor nie je. "
                                 "Každý má byť v zozname raz, aj keď sa hlási viackrát.",
                   roly["tv.televizory"][0], "roly.json tv.televizory, hlavný na prvom mieste", "roly", "tv.televizory")

    # --- osoby z person.* ---
    osoby: list[dict] = []
    videne_osoby: set = set()
    for e in sorted(entity_list, key=lambda x: x.get("entity_id", "")):
        eid = e.get("entity_id", "")
        if not _viditelna(e) or not eid.startswith("person."):
            continue
        cast = eid.split(".", 1)[1]
        oid = _id_z_nazvu(cast)
        if not RE_ID_OSOBY.fullmatch(oid) or oid in videne_osoby:
            continue
        videne_osoby.add(oid)
        meno = _nazov_entity(e, stavy) if eid in stavy else cast
        osoby.append({"id": oid, "meno": meno, "oslovenie": meno.split()[0] if meno.split() else meno,
                      "rola": "dospely", "pritomnost": eid})

    # Hlas je základ všetkých ostatných, povely sa dajú písať aj hovoriť v aplikácii. Sieť je súčasť produktu, spustí sa až po
    # súhlase v kroku 14-siet.
    maju_reproduktor = any(m["reproduktor"] for m in miestnosti)
    moduly = {meno: meno in OD_PRVEHO_DNA for meno in ZNAME_MODULY}
    moduly.update(svetla=bool(svetla_vsade), kurenie=bool(klimy_vsade), budik=maju_reproduktor, hudba=maju_reproduktor,
                  tv=bool(televizory))

    if ex_dom is not None:
        domacnost = dict(ex_dom)
        ex_osoby = list(ex_dom.get("osoby") or [])
        ex_pritomnosti = {o.get("pritomnost") for o in ex_osoby}
        ex_id = {o.get("id") for o in ex_osoby}
        osoby = ex_osoby + [o for o in osoby
                           if o["pritomnost"] not in ex_pritomnosti and o["id"] not in ex_id]
        ex_moduly = dict(ex_dom.get("moduly") or {})
        for meno in ZNAME_MODULY:
            ex_moduly.setdefault(meno, moduly[meno] and meno in AJ_V_STAROM)
        domacnost["osoby"] = osoby
        domacnost["moduly"] = ex_moduly
    else:
        domacnost = {
            "verzia": 1,
            "id": "nova-domacnost",
            "nazov": "Nová domácnosť",
            "jazyk": "sk",
            "casove_pasmo": "Europe/Bratislava",
            "asistent": {"meno": PREDVOLENE_MENO, "vybrala_sama": False},
            "asistentka": {"budiace_slovo": SLOVO_BEZ_JEDNOTKY, "oslovovanie": "vykanie"},
            "osoby": osoby,
            "moduly": moduly,
        }
        otazka("nazov-domacnosti",
               "Ako sa volá táto domácnosť a aké má id?",
               "Nová domácnosť / nova-domacnost",
               "domacnost.json nazov, id", "domacnost", "nazov")

    jednotky = {e["entity_id"]: (slova or {}).get(e["entity_id"], ([], [])) for e in entity_list if _je_jednotka(e)}
    if ex_dom is None:                              # dom, ktorý už beží, sa na meno sám nepýta
        otazka("meno-asistentky", _otazka_mena(jednotky), PREDVOLENE_MENO, "domacnost.json asistent.meno",
               "domacnost", "asistent", "meno")
    asistentka = domacnost.get("asistentka") or {}
    nevybrane = _slova(asistentka.get("budiace_slovo") or SLOVO_BEZ_JEDNOTKY) == SLOVO_BEZ_JEDNOTKY
    prva = not any(m.get("satelit") for m in ex_miestnosti or [])
    if jednotky and prva and nevybrane and "budiace-slovo" not in pytane:
        domacnost["asistentka"] = {**asistentka, "budiace_slovo": _budiace_slovo(jednotky, otazka)}

    if "citlive" not in domacnost:                  # rozhodnutie vlastníka sa už nemení
        domacnost["citlive"] = _citlive_navrh()
        text = _otazka_citlive(entity_list, stavy, meno_asistentky(domacnost, ex_miestnosti or miestnosti, ex_roly))
        if text:
            otazka("citlive", text, "nie", "domacnost.json citlive (true len to, čo správca povolí)", "domacnost", "citlive")

    ex_oblasti = {m.get("oblast_ha") for m in ex_miestnosti or []}
    if ex_miestnosti is not None:
        obsadene = {m.get(k) for m in ex_miestnosti for k in ("satelit", "reproduktor")}
        doplnene = [_dopln_jednotky(m, _jednotky_izby(podla_oblasti.get(m.get("oblast_ha"), []), stavy), obsadene, otazka)
                    for m in ex_miestnosti]
        miestnosti = doplnene + [m for m in miestnosti
                                             if m["oblast_ha"] not in ex_oblasti]

    # --- čo dom potrebuje, aby sa ozval od prvého dňa ---
    zapnute, novinky = domacnost["moduly"], []

    def patri(rola: str) -> tuple:
        return next((v for zaciatok, v in NAJDENE.items() if rola.startswith(zaciatok)), ("hlas", ""))

    def chce(rola: str) -> bool:
        """Rola, ktorú profil ešte nemá. Bežiacemu domu sa ponúkne, len keď ju potrebuje modul, ktorý má zapnutý."""
        return rola not in (ex_roly or {}) and (not prijaty or bool(zapnute.get(patri(rola)[0])))

    najdene = _Najdene(miestnosti, entity_list, zariadenia, stavy, otazka, chce, lambda m: m["oblast_ha"] not in ex_oblasti)
    moduly.update(spotrebice=bool(najdene.spotrebice()))        # v novom dome je to ten istý slovník ako `zapnute`
    if ex_dom is not None:
        mal = {"svetla": any(r.startswith("svetla.") for r in ex_roly or ()), "tv": "tv.televizory" in (ex_roly or {}),
               "kurenie": any(r.startswith("termostat.") for r in ex_roly or ()),
               **dict.fromkeys(("budik", "hudba"), any(m.get("reproduktor") for m in ex_miestnosti or [])),
               "spotrebice": any(r.startswith("spotrebice.") for r in ex_roly or ()),
               # Zariadenie nepotrebujú, prišli s novou verziou. Ponúknu sa raz, kým o nich profil nevie.
               **{m: m in (ex_dom.get("moduly") or {}) for m in ("nakup", "casovac", "otazky")},
               "vzduch": "vzduch" in (ex_dom.get("moduly") or {}) or not najdene.meria_vzduch()}
        # Modul, pre ktorý dom doteraz nič nemal, sa s prvým zariadením ponúkne. Čo človek vypol, ostáva vypnuté.
        novinky = [m for m, maval in mal.items() if moduly[m] and not zapnute[m] and not maval]
        zapnute.update(dict.fromkeys(novinky, True))

    nove_roly = najdene.roly()
    if prijaty and (novinky or nove_roly):
        co = [NAZVY_NOVINIEK[m] for m in novinky] + [patri(r)[1] for r in nove_roly]
        otazka("novinky", f"Dom by po novom vedel aj toto: {', '.join(dict.fromkeys(filter(None, co)))}. Súhlasíte? Čo nechcete, "
               "v návrhu vypnite alebo vymažte.", "áno", "domacnost.json moduly, roly.json",
               *(("domacnost", "moduly", novinky[0]) if novinky else ("roly", next(iter(nove_roly)))))
    if not prijaty:
        najdene.kalendare()
    roly = {**roly, **nove_roly, **najdene.ponuky(), **(ex_roly or {})}

    if ex_stroje is not None:
        stroje = ex_stroje
    else:
        casti = urlsplit(ha_adresa if "://" in ha_adresa else "http://" + ha_adresa)
        # Vzorové adresy; skutočné doplní krok 06, človeka sa na ne nepýta.
        stroje = {
            "ha": {"adresa": casti.hostname or "192.0.2.10",
                   "port": casti.port or (443 if casti.scheme == "https" else 80)},
            "mozog": {"adresa": "192.0.2.20", "port": 8080},
            "agenti": {"adresa": "192.0.2.30", "port": 8000},
        }

    if osoby and not any(o.get("rola") == "vlastnik" for o in osoby):
        otazka("vlastnik", "Kto z osôb je správca domácnosti?",
               osoby[0]["meno"], "domacnost.json osoby[].rola = \"vlastnik\"")
    vysledok = {"domacnost": domacnost, "stroje": stroje, "miestnosti": miestnosti, "roly": roly}
    otazky = [{**o, "hodnota": _hodnota(vysledok, o["cesta"])} for o in otazky]
    nove = {o["id"] for o in otazky} | {"vlastnik"}                # či je správca určený, vidno z návrhu
    otazky += [o for o in ex_otazky if o.get("id") not in nove]
    # vlastník najdôležitejší, potom identita, citlivé zariadenia, súkromie a voda, potom ostatné v poradí vzniku
    poradie = ["vlastnik", "nazov-domacnosti", "meno-asistentky", "citlive", "novinky", "kamery", "zavlaha", "kalendar"]
    otazky.sort(key=lambda o: poradie.index(o["id"]) if o["id"] in poradie else len(poradie))
    return {**vysledok, "otazky": otazky[:MAX_OTAZOK], "nepolozene": len(otazky[MAX_OTAZOK:])}


def zapis_navrh(vystup: Path, navrh: dict) -> None:
    """Zapíše návrh do nového, prázdneho alebo vlastného priečinka. Vlastný sa pozná podľa otázok, hotový profil ich nemá."""
    subory = ("otazky.json", "domacnost.json", "stroje.json", "miestnosti.json", "roly.json")
    if vystup.exists() and any(vystup.iterdir()) and not (vystup / subory[0]).is_file():
        raise ChybaNavrhu(f"V priečinku {vystup} už sú iné súbory, možno hotový profil. Návrh zapíšte do iného priečinka.")
    vystup.mkdir(parents=True, exist_ok=True)
    for nazov in subory:
        kluc = nazov[:-len(".json")]
        (vystup / nazov).write_text(
            json.dumps(navrh[kluc], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")


async def _beh(ha_url: str, token: str, vystup: Path, existujuci: Path | None) -> dict:
    async with HaSpojenie(_ws_adresa(ha_url), token) as sp:
        udaje = await sp.nacitaj_vsetko()
        slova = await sp.budiace_slova(udaje[2])
    navrh = navrh_z_udajov(*udaje, existujuci=existujuci, ha_adresa=ha_url, slova=slova)
    zapis_navrh(vystup, navrh)
    return navrh


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="kardea_navrh_profilu.py",
        description="Pripraví návrh profilu domácnosti z Home Assistanta.")
    pod = parser.add_subparsers(dest="prikaz", required=True)
    navrh = pod.add_parser("navrh", help="vytvorí návrh profilu")
    navrh.add_argument("--vystup", required=True, help="priečinok, kam návrh zapísať")
    navrh.add_argument("--existujuci", default=None,
                       help="priečinok s existujúcim profilom; potvrdené údaje zachová")
    navrh.add_argument("--ha", default=None,
                       help="adresa Home Assistanta, napr. http://192.0.2.10")
    args = parser.parse_args(argv)

    if args.prikaz == "navrh":
        existujuci = Path(args.existujuci) if args.existujuci else None
        ha_url = ""
        try:
            ha_url = _ha_adresa(args, existujuci)
            token = nacitaj_token()
            navrh = asyncio.run(_beh(ha_url, token, Path(args.vystup), existujuci))
        except ChybaNavrhu as e:
            print(f"Chyba: {e}", file=sys.stderr)
            return 1
        except Exception as e:             # sieť, výpadok spojenia alebo nečakaná odpoveď; token v nich nie je
            print(f"Chyba: Home Assistant na {ha_url} neodpovedá správne ({type(e).__name__}). "
                  "Skontrolujte adresu parametrom --ha a či Home Assistant beží.", file=sys.stderr)
            return 1
        print(f"Návrh profilu zapísaný do {args.vystup}: "
              f"{len(navrh['miestnosti'])} miestností, {len(navrh['roly'])} rolí, "
              f"{len(navrh['otazky'])} otázok pre človeka.")
        if navrh["nepolozene"]:
            print(f"Ďalších {navrh['nepolozene']} drobností má navrhnutú hodnotu, skontrolujte ich v súboroch návrhu.")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
