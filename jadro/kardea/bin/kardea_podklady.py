"""Podklady pre agenta domácnosti: čo o dome vie, keď pripravuje zmenu.

Čo agent prečíta, odíde do účtu AI, v ktorom beží. Preto sa sem dostane len to, čo je tu vymenované, a čo filter nepozná, sa
vynechá. Nikdy tu nie sú tajomstvá, adresy, mená a prítomnosť ľudí z profilu, rozhovory, zvuk ani obraz. Jedinou výnimkou sú
samotné vety, ktorým dom nerozumel, keď to človek dovolil. Meno tu môže byť, len keď ho človek sám napísal do želania alebo do
vlastného doplnku.

  zariadenia.json   entita, názov, miestnosť, druh a deň poslednej zmeny; stav nie
  profil/           profil domácnosti v rovnakom tvare, ľudia sú osoba_1, osoba_2 a adresy sú dokumentačné
  chyby.json        chyby zariadení a služieb za tri dni
  zelania.json      čo ľudia od agenta chcú
  nerozumene.json   vety, ktorým dom nerozumel, bez izby a času; len so zapnutým modulom ucenie a súhlasom ucenie_agent
  navrhy.json       ako dopadli jeho návrhy
  limity.json       stav limitov služieb, ktoré si domácnosť pripojila, bez kľúčov a účtov (kardea_limity.py)
  Git doplnkov      `git bundle` vetvy domov

Doplnok beží v dome a vidí, kto je doma. Preto sa odtiaľto nevracia nič, čo by vedel sám napísať: jeho entity, ani záznamy
automatizácií, skriptov, šablón a pomocníkov, v ktorých chyba vypíše aj hodnotu.

`zostav(navrhy)` volá služba kardea_navrhy.py na stroji mozog.
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
import subprocess
import time
from pathlib import Path

import kardea_doplnok
import kardea_limity
from kardea_pamat import zakazane
import kardea_moduly as km
import kardea_ucenie
from kardea_doplnok import SUKROMNE, ma_meno
from kardea_ha_priprava import ETC, Ha
from kardea_navrhy import _cas, _kontrola, _text, cisty, pre_agenta, udaje
from siet import git_domu as gd
from siet.ponuka import git
from siet.zapis import ChybaSiete

DEN = 86400
ZELANIA = "todo.redimo_domov_agenti_zelania"
NAJVIAC_GIT = 20 * 1024 * 1024
NAJVIAC_ZAZNAMOV = 200
SLUZBY = ("kardea-*", "redimo-domov-*", "trezor-kardea*", "mariadb*", "qdrant*")
# Len tieto druhy. Osoby, telefóny, kamery, kalendáre, správy a rozhovory v nich nie sú a nový druh sa sám nepridá.
DOMENY = {"alarm_control_panel", "automation", "binary_sensor", "button", "climate", "counter", "cover", "event", "fan",
          "humidifier", "input_boolean", "input_button", "input_datetime", "input_number", "input_select", "input_text",
          "lawn_mower", "light", "lock", "media_player", "number", "remote", "scene", "schedule", "script", "select", "sensor",
          "siren", "sun", "switch", "timer", "vacuum", "valve", "water_heater", "weather"}
OSOBNE_PLATFORMY = {"mobile_app", "person", "device_tracker", "google_travel_time", "waze_travel_time"}      # aj z telefónov
Z_DOPLNKU = km.PREDPONA + km.DOPLNOK          # začiatok označenia všetkého, čo vytvoril doplnok
LOGIKA = DOMENY | {"template", "intent_script", "homeassistant", "redimo_domov"}         # do ich záznamov píše aj doplnok
# Záznamy z týchto častí môžu niesť, čo kto povedal, kde je alebo čo vidí kamera.
SUKROMNE_ZAZNAMY = re.compile(r"conversation|(?<!home)assist|intent|stt|tts|wyoming|whisper|piper|person|device_tracker|"
                              r"mobile_app|camera|stream|ffmpeg|frigate|onvif|calendar|mail|imap|telegram|signal|notify|voip|"
                              r"openai|anthropic|google|mistral|ollama")
ODKAZ_ALEBO_KLUC = re.compile(r"://|www\.|@|[A-Za-z0-9+/=]{32,}")
S_MENOM = ("Zariadenia, izby a roly, ktoré majú v označení meno človeka, neposielam. Keď niektoré z nich potrebujete, nech ich "
           "človek premenuje.")


# --- filter ----------------------------------------------------------------------------------------

def nazov(text, mena=None) -> str | None:
    """Názov, ako si ho domácnosť dala. S menom človeka, adresou, telefónom alebo kľúčom sa vynechá."""
    text = cisty(text or "", 120)
    zly = not text or ODKAZ_ALEBO_KLUC.search(text) or ma_meno(text, mena) or udaje("nazov", text.encode("utf-8"))
    return None if zly else text


def technicky(text, mena) -> str | None:
    """Text chyby, v ktorom filter nespoznal nič o ľuďoch. Slovenské písmeno znamená, že ho mohol napísať alebo povedať človek."""
    text = cisty(text or "", 300)
    if (not text or not text.isascii() or SUKROMNE.search(text) or ODKAZ_ALEBO_KLUC.search(text) or ma_meno(text, mena)
            or udaje("zaznam", text.encode("utf-8"))):
        return None
    return text


# --- zariadenia a chyby ----------------------------------------------------------------------------

def zariadenia(stavy: list, entity: list, pristroje: list, oblasti: list, mena) -> tuple[list, bool]:
    """(zariadenia, či niektoré chýba pre meno človeka v označení)"""
    register = {e["entity_id"]: e for e in entity}
    kde, izby = {p["id"]: p for p in pristroje}, {o["area_id"]: o.get("name") for o in oblasti}
    osobne = {e.get("device_id") for e in entity if e.get("platform") in OSOBNE_PLATFORMY} - {None}
    von, s_menom = [], False
    for s in stavy:
        eid = str(s.get("entity_id"))
        (domena, _, oznacenie), e = eid.partition("."), register.get(eid, {})
        if (domena not in DOMENY or not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", eid) or e.get("platform") in OSOBNE_PLATFORMY
                or e.get("device_id") in osobne or udaje("entita", eid.encode())):
            continue
        if any(str(x).startswith(Z_DOPLNKU) for x in (oznacenie, e.get("unique_id"))):       # agent ich má v Gite doplnkov
            continue
        if ma_meno(eid, mena):
            s_menom = True
            continue
        a, oblast = s.get("attributes") or {}, e.get("area_id") or (kde.get(e.get("device_id")) or {}).get("area_id")
        trieda = a.get("device_class")
        den = re.match(r"\d{4}-\d\d-\d\d", str(s.get("last_changed")))        # hodina by už povedala, kedy je kto doma
        zaznam = {"entita": eid, "nazov": nazov(a.get("friendly_name"), mena), "miestnost": nazov(izby.get(oblast), mena),
                  "druh": f"{domena}, {trieda}" if isinstance(trieda, str) and re.fullmatch(r"[a-z0-9_]+", trieda) else domena,
                  "posledna_zmena": den and den[0]}
        von.append({**zaznam, **({"nedostupne": True} if s.get("state") == "unavailable" else {})})
    return sorted(von, key=lambda x: x["entita"]), s_menom


def _z_logiky(zapisovac: str) -> bool:
    """Píše sem Home Assistant o automatizácii, skripte, šablóne, pomocníkovi alebo povele, teda aj o doplnku?"""
    koren, _, zvysok = zapisovac.partition(".")
    if koren == "homeassistant" and not zvysok.startswith("components."):
        return True
    return koren in ("homeassistant", "custom_components") and zvysok.removeprefix("components.").partition(".")[0] in LOGIKA


def chyby(z_ha: list, zo_sluzieb: list, mena, teraz: float) -> dict:
    """Záznam bez textu znamená, že filter mu nerozumel. Ostane aspoň miesto a počet."""
    von = []
    for z in z_ha:
        meno = str(z.get("name"))
        if (z.get("level") not in ("ERROR", "CRITICAL", "WARNING") or teraz - float(z.get("timestamp") or 0) > 3 * DEN
                or _z_logiky(meno) or SUKROMNE_ZAZNAMY.search(meno.lower())
                or not technicky(re.sub(r"[._]", " ", meno), mena)):
            continue
        spravy = z.get("message") if isinstance(z.get("message"), list) else [z.get("message")]
        von.append({"kde": f"Home Assistant: {cisty(meno, 120)}", "uroven": z["level"], "pocet": int(z.get("count") or 1),
                    "naposledy": _cas(int(z["timestamp"])), "text": technicky(spravy[-1] if spravy else "", mena)})
    podla = {}
    for z in zo_sluzieb:
        text = technicky(z["text"], mena)
        novy = {"kde": f"mozog: {z['sluzba']}", "uroven": "ERROR", "pocet": 0, "naposledy": "", "text": text}
        x = podla.setdefault((z["sluzba"], text), novy)
        x.update(pocet=x["pocet"] + 1, naposledy=max(x["naposledy"], _cas(int(z["cas"]))))
    von = sorted([*von, *podla.values()], key=lambda x: x["naposledy"], reverse=True)
    return {"za_dni": 3, "zaznamy": von[:NAJVIAC_ZAZNAMOV],
            "chyba_tu": "Záznamy automatizácií, skriptov, šablón, hlasu, kamier a správ. Prečíta vám ich človek: Nastavenia, "
                        "Systém, Záznamy."}


def zaznamy_sluzieb() -> list:
    """Chyby služieb domácnosti z denníka systému."""
    jednotky = [x for s in SLUZBY for x in ("-u", s)]
    r = subprocess.run(["journalctl", "--no-pager", "-q", "-o", "json", "--output-fields=_SYSTEMD_UNIT,UNIT,MESSAGE", "-p", "err",
                        "--since", "-3days", "-n", "2000", *jednotky], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    von = []
    for riadok in r.stdout.splitlines():
        try:
            z = json.loads(riadok)
            von.append({"sluzba": cisty(z.get("UNIT") or z["_SYSTEMD_UNIT"], 80),
                        "cas": int(z["__REALTIME_TIMESTAMP"]) // 1_000_000,
                        "text": z["MESSAGE"] if isinstance(z["MESSAGE"], str) else ""})
        except (ValueError, KeyError, TypeError):
            continue
    return von


def zelania(polozky: list) -> list:
    """Čo človek napísal pre agenta. Mená v ňom byť smú, heslo ani telefónne číslo nie."""
    von = []
    for p in polozky:
        if isinstance(p, dict) and p.get("status") == "needs_action":
            text = cisty(p.get("summary") or "", 801)
            cisto = len(text) <= 800 and not zakazane(text) and not udaje("zelanie", text.encode("utf-8"))
            von.append({"zelanie": text if cisto else None, "zapisane": nazov(p.get("description")),
                        **({} if cisto else {"vynechane": "Je v ňom osobný údaj alebo heslo, spýtajte sa človeka."})})
    return von


def nerozumene(profil, mena, ulozisko, teraz=time.time) -> tuple[dict | None, list]:
    """(vety, ktorým dom nerozumel, vety o tom, čo chýba). Rozhovor je súkromný, preto len so súhlasom ucenie_agent; veta
    s osobným údajom, heslom alebo menom človeka sa vynechá."""
    if not profil.modul(kardea_ucenie.MODUL) or not profil.suhlas("ucenie_agent"):
        return None, []

    def zle(text: str) -> bool:
        return bool(udaje("veta", text.encode("utf-8"))) or ma_meno(text, mena)
    try:
        return kardea_ucenie.pre_agenta(ulozisko.cerstve(teraz()), zle), []
    except kardea_ucenie.ChybaUcenia:
        return None, ["Vety, ktorým dom nerozumel, sa nepodarilo prečítať. Spýtajte sa človeka."]


# --- profil ----------------------------------------------------------------------------------------

def profil_pre_agenta(profil, mena) -> tuple[dict, list]:
    """Súbory profilu, na ktorých sa dajú skúšať šablóny, a vety o tom, čo v nich chýba."""
    subory, cesta, vynechane = kardea_doplnok.bez_ludi(profil), Path(profil.cesta), []
    for modul in sorted((cesta / "moduly").glob("*.json")) if (cesta / "moduly").is_dir() else ():
        text = modul.read_text(encoding="utf-8")
        if udaje(modul.name, text.encode("utf-8")) or SUKROMNE.search(text) or ma_meno(text, mena):
            vynechane.append(f"Údaje modulu {modul.stem} neposielam, je v nich niečo osobné.")
        else:
            subory[f"moduly/{modul.name}"] = json.loads(text)
    return {f"profil/{m}": _text(d) for m, d in subory.items()}, vynechane


# --- Git doplnkov ----------------------------------------------------------------------------------

def git_doplnkov(navrhy) -> tuple[str | None, list]:
    """Vetva domov ako git bundle. Keď v nej človek nechal tajomstvo, neodíde nič, ani jej história."""
    navrhy.zaloz()
    hlava, overene = gd.hlava(navrhy.sklad, gd.DOMOV), navrhy.kde / "overene"
    posledna = overene.read_text(encoding="ascii").strip() if overene.is_file() else None
    if posledna and not gd._predok(navrhy.sklad, posledna, hlava):
        posledna = None
    try:
        gd._over_historiu(navrhy.sklad, hlava, (posledna,), udaje)
    except ChybaSiete as e:
        return None, [f"Git doplnkov neposielam. {str(e).replace('Neposlalo sa nič', 'Nech ho človek odstráni')}",
                      "Keď v súbore už nie je, ostalo v histórii. Nech človek na stroji mozog zmaže priečinok "
                      f"{navrhy.sklad.as_posix()}/.git. Súbory ostanú a história začne odznova."]
    overene.write_text(hlava, encoding="ascii")
    data = git(navrhy.sklad, "bundle", "create", "--version=2", "-q", "-", f"refs/heads/{gd.DOMOV}")
    if len(data) > NAJVIAC_GIT:
        return None, ["Git doplnkov neposielam, má viac než 20 MiB. Nech z neho človek odstráni veľké súbory."]
    return base64.b64encode(data).decode("ascii"), []


# --- spolu -----------------------------------------------------------------------------------------

async def _z_ha(adresa: str, token: str, spojenie) -> dict:
    async def alebo(typ, **polia):
        try:
            return await ha.zavolaj(typ, **polia)
        except Exception:                     # jedna časť, ktorú Home Assistant nemá, nesmie zdržať ostatné
            return None
    async with spojenie(adresa, {"token": token}) as ha:
        ulohy = await alebo("todo/item/list", entity_id=ZELANIA)
        return {"stavy": await ha.zavolaj("get_states"), "entity": await ha.zavolaj("config/entity_registry/list"),
                "pristroje": await ha.zavolaj("config/device_registry/list"),
                "oblasti": await ha.zavolaj("config/area_registry/list"),
                "zaznamy": await alebo("system_log/list"), "zelania": None if ulohy is None else ulohy.get("items", [])}


def limity() -> dict:
    """Tie isté vymenované polia, aké vidí správca: služba, na čo je, stav, okná, čas a zdroj merania. `stav` je súbor limitov
    po filtri polí, z neho si kardea_limity.stav prečíta aj spúšťač agenta na stroji agenti."""
    udaje = kardea_limity.nacitaj()
    return {"sluzby": kardea_limity.prehlad(kardea_limity.pripojene(), udaje), "stav": udaje}


def zostav(navrhy, spojenie=Ha, sluzby=zaznamy_sluzieb, teraz=time.time, ucenie=None) -> dict:
    """Všetko naraz ako texty súborov. Čo sa nepodarilo zistiť, povie veta v poli "vynechane"."""
    _kontrola()                               # bez kontroly údajov neodíde nič
    profil = navrhy._profil()
    mena = kardea_doplnok.mena_ludi(profil)
    subory, vynechane = profil_pre_agenta(profil, mena)
    try:
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
        h = asyncio.run(asyncio.wait_for(_z_ha(profil.adresa("ha"), token, spojenie), 120))
        zoznam, s_menom = zariadenia(h["stavy"], h["entity"], h["pristroje"], h["oblasti"], mena)
        subory["zariadenia.json"] = _text(zoznam)
        if s_menom or ma_meno((Path(profil.cesta) / "miestnosti.json").read_text(encoding="utf-8"), mena):
            vynechane.append(S_MENOM)
    except Exception as e:
        h = {"zaznamy": None, "zelania": None}
        vynechane.append(f"Zoznam zariadení nemám, Home Assistant neodpovedá ({type(e).__name__}).")
    if h["zelania"] is None:
        vynechane.append("Zoznam želaní sa nepodarilo prečítať, spýtajte sa človeka.")
    else:
        subory["zelania.json"] = _text(zelania(h["zelania"]))
    try:
        zo_sluzieb = sluzby()
    except (OSError, subprocess.SubprocessError):
        zo_sluzieb = []
        vynechane.append("Chyby služieb sa nepodarilo prečítať.")
    subory["chyby.json"] = _text(chyby(h["zaznamy"] or [], zo_sluzieb, mena, teraz()))
    vety, preco = nerozumene(profil, mena, ucenie or kardea_ucenie.Ulozisko(), teraz)
    if vety is not None:
        subory["nerozumene.json"] = _text(vety)
    vynechane += preco
    subory["navrhy.json"] = _text(pre_agenta(navrhy))
    subory["limity.json"] = _text(limity())
    doplnky, preco = git_doplnkov(navrhy)
    return {"vytvorene": _cas(int(teraz())), "subory": subory, "doplnky": doplnky, "vynechane": [*vynechane, *preco]}
