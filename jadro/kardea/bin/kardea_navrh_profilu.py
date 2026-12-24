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
from kardea_domacnost import izbove_kurenie

CESTA_TOKEN = Path("/etc/kardea/ha_token")
TVARY = Path(__file__).resolve().parents[1] / "data" / "miestnosti_tvary.json"
MAX_OTAZOK = 12
MAX_SPRAVA = 64 * 1024 * 1024      # stavy stoviek zariadení majú aj viac než 1 MB
CAS_ODPOVEDE_S = 30

ZNAME_MODULY = (
    "hlas", "svetla", "hudba", "budik", "rano_vecer", "kurenie", "portal",
    "pamat", "kamery", "tv", "zavlaha", "agenti", "kanal", "odchod", "dohlad", "siet",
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

    async def _zavolaj(self, typ: str):
        self._id += 1
        await self._ws.send(json.dumps({"id": self._id, "type": typ}))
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


def _jednotky_izby(ents: list, stavy: dict) -> dict:
    """Hlasové jednotky a reproduktory miestnosti, zoradené podľa abecedy."""
    return {"satelit": sorted(e["entity_id"] for e in ents if e["entity_id"].startswith("assist_satellite.")),
            "reproduktor": sorted(e["entity_id"] for e in ents if e["entity_id"].startswith("media_player.")
                                  and _device_class(e, stavy) == "speaker")}


def _opytaj_sa_na_jednotky(mid: str, nazov: str, najdene: dict, otazka) -> None:
    for kluc, text in (("satelit", "Ktorý satelit v miestnosti „{}“ má počúvať?"),
                       ("reproduktor", "Ktorý reproduktor v miestnosti „{}“ má hlásiť?")):
        if len(najdene.get(kluc) or []) > 1:
            otazka(f"{kluc}-{mid}", text.format(nazov), najdene[kluc][0], f"miestnosti.json [{mid}].{kluc}")


def _dopln_jednotky(miestnost: dict, najdene: dict, obsadene: set, otazka) -> dict:
    """Potvrdenej miestnosti doplní len to, čo v nej chýba; jednotku pridanú neskôr by inak profil nepoznal."""
    nove = {k: [e for e in v if e not in obsadene] for k, v in najdene.items() if miestnost.get(k) is None}
    _opytaj_sa_na_jednotky(miestnost.get("id"), miestnost.get("nazov"), nove, otazka)
    return {**miestnost, **{k: v[0] for k, v in nove.items() if v}}


def navrh_z_udajov(oblasti, zariadenia_list, entity_list, stavy_list,
                   existujuci: Path | None = None, ha_adresa: str = "") -> dict:
    """Z údajov Home Assistanta pripraví návrh profilu (čistá funkcia)."""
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

    def otazka(id_: str, otazka_text: str, navrh: str, kam: str) -> None:
        otazky.append({"id": id_, "otazka": otazka_text, "navrh": navrh, "kam": kam})

    # --- existujúci profil: potvrdené sa nemení, doplní sa len nové ---
    ex_dom = ex_stroje = ex_miestnosti = ex_roly = None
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
                       kde, f"miestnosti.json [{mid}].kde")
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
                       klimy[0], f"roly.json termostat.{m['id']}")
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

    pocasie = sorted(e["entity_id"] for e in entity_list
                     if _viditelna(e) and e["entity_id"].startswith("weather."))
    if len(pocasie) == 1:
        roly["pocasie.hlavne"] = pocasie[0]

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

    moduly = {meno: False for meno in ZNAME_MODULY}
    moduly["hlas"] = any(m["satelit"] for m in miestnosti)
    moduly["svetla"] = bool(svetla_vsade)
    moduly["kurenie"] = bool(klimy_vsade)
    moduly["kamery"] = False
    moduly["siet"] = True               # súčasť produktu; spustí sa až po súhlase v kroku 14-siet

    if ex_dom is not None:
        domacnost = dict(ex_dom)
        ex_osoby = list(ex_dom.get("osoby") or [])
        ex_pritomnosti = {o.get("pritomnost") for o in ex_osoby}
        ex_id = {o.get("id") for o in ex_osoby}
        osoby = ex_osoby + [o for o in osoby
                           if o["pritomnost"] not in ex_pritomnosti and o["id"] not in ex_id]
        ex_moduly = dict(ex_dom.get("moduly") or {})
        for meno in ZNAME_MODULY:
            if meno not in ex_moduly:
                ex_moduly[meno] = moduly[meno]
        domacnost["osoby"] = osoby
        domacnost["moduly"] = ex_moduly
    else:
        domacnost = {
            "verzia": 1,
            "id": "nova-domacnost",
            "nazov": "Nová domácnosť",
            "jazyk": "sk",
            "casove_pasmo": "Europe/Bratislava",
            "asistentka": {"meno": "Kardea", "budiace_slovo": "hej kardea",
                           "oslovovanie": "vykanie"},
            "osoby": osoby,
            "moduly": moduly,
        }
        otazka("nazov-domacnosti",
               "Ako sa volá táto domácnosť a aké má id?",
               "Nová domácnosť / nova-domacnost",
               "domacnost.json nazov, id")

    if "citlive" not in domacnost:                  # rozhodnutie vlastníka sa už nemení
        domacnost["citlive"] = _citlive_navrh()
        meno = (domacnost.get("asistentka") or {}).get("meno") or "Kardea"
        text = _otazka_citlive(entity_list, stavy, meno)
        if text:
            otazka("citlive", text, "nie", "domacnost.json citlive (true len to, čo vlastník povolí)")

    if ex_miestnosti is not None:
        ex_oblasti = {m.get("oblast_ha") for m in ex_miestnosti}
        obsadene = {m.get(k) for m in ex_miestnosti for k in ("satelit", "reproduktor")}
        doplnene = [_dopln_jednotky(m, _jednotky_izby(podla_oblasti.get(m.get("oblast_ha"), []), stavy), obsadene, otazka)
                    for m in ex_miestnosti]
        miestnosti = doplnene + [m for m in miestnosti
                                             if m["oblast_ha"] not in ex_oblasti]
    if ex_roly is not None:
        roly = {**roly, **ex_roly}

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
        otazka("vlastnik", "Kto z osôb je vlastník domácnosti?",
               osoby[0]["meno"], "domacnost.json osoby[].rola = \"vlastnik\"")
    # vlastník najdôležitejší, potom identita a citlivé zariadenia, potom ostatné v poradí vzniku
    poradie = {"vlastnik": 0, "nazov-domacnosti": 1, "citlive": 2}
    otazky.sort(key=lambda o: poradie.get(o["id"], 3))
    return {"domacnost": domacnost, "stroje": stroje, "miestnosti": miestnosti,
            "roly": roly, "otazky": otazky[:MAX_OTAZOK], "nepolozene": len(otazky[MAX_OTAZOK:])}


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
    navrh = navrh_z_udajov(*udaje, existujuci=existujuci, ha_adresa=ha_url)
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
