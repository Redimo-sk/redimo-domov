"""Triedenie zariadení: čo je citlivé a čo naozaj ovláda skript, scéna alebo skupina.

Čistá časť bez siete a bez Home Assistanta. Tú istú kópiu používa strážca v Home Assistante aj poistky na stroji mozog,
aby si dve vrstvy nikdy neprotirečili.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata

ASISTENTI = ("conversation", "cloud.alexa", "cloud.google_assistant")
DRUHY = {"zamky": "Zámky", "brany": "Brány a garáž", "alarm": "Alarm a siréna", "kamery": "Kamery",
         "ventily": "Uzávery vody a plynu", "ohrev": "Kotly, bojlery, sauny a iný ohrev"}
NEISTE = "neiste"                   # program nevie, čo skript urobí, preto ho hlas nedostane
BEZNE = "bezne"                     # vlastník v profile povedal, že zariadenie nie je citlivé (citlive.zariadenia)
DOMENY = {"lock": "zamky", "alarm_control_panel": "alarm", "siren": "alarm", "camera": "kamery", "valve": "ventily",
          "water_heater": "ohrev"}
BRANY = {"garage", "gate", "door"}
# Názov skriptu či scény hovorí, čo sa stane. „Svetlo pri garáži“ tu neplatí ako výhovorka.
CINNOSTI = {"script", "scene", "automation"}
TIENENIE = {"awning", "blind", "curtain", "damper", "shade", "shutter", "window"}
# Tu rozhoduje aj názov. Svetlo, kúrenie či snímač sa podľa názvu nikdy neskrýva.
PODLA_NAZVU = {"script", "scene", "automation", "switch", "button", "input_button", "input_boolean", "group", "cover"}
# Relé a pomocníci: „Kanál 1“ môže spínať lampu, bránu aj kotol a z mena sa to nedozvieme.
RELE = {"switch", "button", "input_button", "input_boolean"}

# Čo Home Assistant ponúka hlasu predvolene (homeassistant/exposed_entities.py, 2026.12).
PREDVOLENE = {"climate", "cover", "fan", "humidifier", "light", "media_player", "scene", "switch", "todo", "vacuum",
              "water_heater"}
OVLADA_HLAS = PODLA_NAZVU | PREDVOLENE | {"lawn_mower", "remote"}
PREDVOLENE_TRIEDY = {
    "binary_sensor": {"door", "garage_door", "lock", "motion", "opening", "presence", "window"},
    "sensor": {"aqi", "carbon_monoxide", "carbon_dioxide", "humidity", "pm10", "pm25", "temperature",
               "volatile_organic_compounds"}}
# Najvyššia teplota, akú dovolí izbový termostat. Rovnaké čísla má kardea_domacnost.IZBOVY_STROP, zhodu stráži test.
IZBOVY_STROP = (25, 35)

# Služby, ktoré vedia otvoriť, odomknúť alebo zohriať, a čo hrozí, keď zariadenie vyberie až šablóna.
SCHOPNE = {"cover": "brany", "climate": "ohrev",
           **dict.fromkeys(("homeassistant", "switch", "button", "input_button", "input_boolean", "scene", "script"), NEISTE)}
# Do týchto služieb program nevidí: príkaz, cudzia adresa, správa či program môžu urobiť čokoľvek.
NEVIDNO = {"shell_command", "rest_command", "python_script", "pyscript", "mqtt", "esphome"}
ZAPINANIE = {"turn_on", "turn_off", "toggle"}
CIELE = ("entity_id", "device_id", "area_id", "floor_id", "label_id")
VETVY = ("sequence", "then", "else", "default", "parallel", "choose", "repeat")      # kde má akcia ďalšie akcie

JADRO = "redimo_domov_"             # čím sa začína meno všetkého, čo vytvorili moduly
SKRIPT_JADRA = re.compile(r"\b(script\." + JADRO + r"[a-z0-9_]+)")

# Slová sú bez diakritiky a od začiatku slova, aby zachytili skloňovanie aj rozkaz: zámok, zámkom, odomkni.
BRANA = re.compile(r"\b(?:bran(?:a|e|i|u|y|ou|am|ami|ach|k\w*|ok|ick\w*)?\b|gate\b|vrat(?:a|am|ami|ach)\b|zavor)")
DVERE = re.compile(r"\b(?:dver|door(?!bell))")
GARAZ = re.compile(r"\b(?:garaz|garage)")
SLOVA = tuple((re.compile(r"\b(?:" + vzor + ")"), druh) for vzor, druh in (
    (r"odomk|odomyk|u?zamk|u?zamyk|zamok(?!r)|zamoc|unlock|lock(?:s|ed)?\b|bzuciak|vratnik", "zamky"),
    (r"alarm|siren|poplach|zabezpec|straz|(?:od|za)kodu|(?:od|za)kodov|disarm|security", "alarm"),
    (r"kamer|camera", "kamery"),
    (r"ventil(?!at|ac|uj|ovat)|uzaver|uzatvar|valve|privod|plyn(?:u|om)?\b|hlavn\w+ vod", "ventily"),
    (r"(?:zastav|pust|vypn|zapn|otvor|zavri|zatvor|spust)\w* (?:(?!tepl)\w+ )?vod[uy]\b", "ventily"),
))
OTVOR = re.compile(r"\b(?:otvor|otvar|open)")
# Kotol zohrieva vodu, kotolňa je miestnosť a svetlo v nej patrí hlasu.
OHREV = re.compile(r"\b(?:bojler|boiler|kotol(?!n)|kotl(?:a|u|e|y|om|ov\w*)\b|saun|ohr(?:ev|ievac)\w* vody)")
# „Svetlo pri bráne“ je vypínač svetla. V garáži môže byť aj obyčajná zásuvka alebo kúrenie.
SVETLO = re.compile(r"\b(?:svetl|svetiel|svietid|osvetl|lamp|light|led\b)")
SPOTREBIC = re.compile(r"\b(?:zasuvk|socket|plug|ventilator|nabija|charger|kuren|radiator|radio|hudb|kavovar|televiz|tv\b|prack|susick|umyvack"
                       r"|chladnick|mraznick|vysavac|pocitac|monitor\b|reproduktor|(?:od|z)vlhcovac|cistick\w* vzduch)")
ROLETA = re.compile(r"\b(?:rolet|zaluz|zaves|markiz|tienen|screen|okn|okien|window|blind|shutter|curtain|shade|awning)")

# Mená, ktoré kanálom viacnásobného vypínača dáva výrobca alebo integrácia: po slovensky, česky a anglicky. Čo kanál spína, z
# nich nevidno. Bez čísla sú všeobecné, len keď sú súčasťou názvu výrobku.
VSEOBECNE_SLOVA = {"switch", "socket", "outlet", "plug", "channel", "relay", "output", "out", "port", "gang", "button", "ch",
                   "kanal", "zasuvka", "vypinac", "spinac", "rele", "vystup", "okruh", "tlacidlo", "tlacitko", "no", "nr", "c"}
KANAL = re.compile(r"(?:ch|l|k|out|sw)?(\d{1,2})")             # 1, CH1, L1, K1: kanál s číslom
KOD = re.compile(r"(?=.*\d)(?=.*[a-z])[a-z0-9]{2,10}")         # označenie modelu: 4ch, s26, r3
NAJVIAC_MENA = 60                                               # meno vypínača, ktoré vytvorí dom
BEZ_MENA = "zariadenie bez mena"
SPOJOVNIK = "\u200d"


def izbove_kurenie(atributy: dict) -> bool:
    """Izbové kúrenie stráži poistka teploty; všetko ostatné, čo hreje, je citlivé."""
    strop = atributy.get("max_temp")
    return (type(strop) in (int, float) and IZBOVY_STROP[0] <= strop <= IZBOVY_STROP[1]
            and atributy.get("temperature_unit") == "°C")


SKRYT_UDALOST = r"(?i)(s[úu]kromn|private|(?:zme[šs]kan|odmietnut|neprijat)[ýyéeáa]? (?:hovor|volanie)|(?:missed|declined) call)"


def skryt_udalost(u):
    return str(u.get("visibility", "")).lower() == "private" or re.search(SKRYT_UDALOST, str(u.get("summary", "")))


def _norm(text) -> str:
    nfd = unicodedata.normalize("NFD", str(text).replace("_", " "))
    return "".join(c for c in nfd if not unicodedata.combining(c)).lower()


def podla_nazvu(domena: str, text: str) -> set:
    """Druhy, na ktoré ukazuje jeden názov zariadenia, skriptu alebo scény."""
    text = _norm(text)
    druhy = {druh for vzor, druh in SLOVA if vzor.search(text)}
    if domena in CINNOSTI or not SVETLO.search(text):
        if DVERE.search(text):
            druhy |= {"zamky", "brany"}
        if BRANA.search(text) or GARAZ.search(text) and (domena in CINNOSTI or not SPOTREBIC.search(text)):
            druhy.add("brany")
        if OHREV.search(text):
            druhy.add("ohrev")
    if OTVOR.search(text) and not druhy and not ROLETA.search(text):
        druhy |= {"zamky", "brany"}                  # „Otvor“ bez toho, čo: môže to byť aj dom
    return druhy


# --- mená vypínačov pre človeka ----------------------------------------------------------------------
# Len zobrazenie. Zaradenie, ponuka pre hlas aj práva sa počítajú vždy z pôvodného mena (Dom.meno), nie z tohto.

def ocisti_meno(meno) -> str:
    """Meno z cudzieho zariadenia je údaj: bez neviditeľných a riadiacich znakov. Inak sa nemení ani neskracuje. Spojovník ostáva,
    skladajú sa ním emoji."""
    text = "".join(" " if c.isspace() else "" if unicodedata.category(c)[0] == "C" and c != SPOJOVNIK else c
                   for c in str(meno or "")).strip()
    return text if text.strip(SPOJOVNIK + " ") else ""


def _rozbor_mena(meno, vyrobca=()) -> tuple[bool, int | None]:
    """(je meno všeobecné, číslo kanála v ňom). `vyrobca` sú výrobca a model zariadenia z registra."""
    znacka = {s for v in vyrobca if v for s in re.findall(r"[a-z0-9]+", _norm(v))}
    cisla, slovo, model = [], False, False
    for s in re.findall(r"[a-z0-9]+", _norm(meno)):
        kanal = KANAL.fullmatch(s)
        if kanal:
            cisla.append(int(kanal[1]))
            slovo = slovo or not s.isdecimal()
        elif s in VSEOBECNE_SLOVA:
            slovo = True
        elif s in znacka:
            model = True
        elif not (s.isdecimal() or KOD.fullmatch(s)):   # slovo, ktoré niečo hovorí: lampa, kotol, Janina
            return False, None
    return model or slovo and bool(cisla), cisla[-1] if cisla else None


def vseobecne_meno(meno, vyrobca=(), od_cloveka=None) -> bool:
    """„Switch 1“, „Kanál 2“, „Zásuvka 3“ alebo názov výrobcu či modelu s číslom alebo bez neho. Meno, ktoré dal človek
    (`name` v registri entít, meno zariadenia od človeka), všeobecné nie je nikdy. Ani meno, ktoré naznačuje citlivé zariadenie:
    to má človek vidieť."""
    if od_cloveka or podla_nazvu("switch", str(meno or "")):
        return False
    return _rozbor_mena(meno, vyrobca)[0]


def zobrazene_mena(kusy: list) -> dict:
    """{entita: meno pre človeka}. Kus je {"eid", "meno", "od_cloveka", "vyrobca", "izba", "zariadenie", "poradie"}; `poradie` je
    poradie kanála na zariadení, keď ho meno nepovie.

    Všeobecné meno nahradí „Kanál N – Miestnosť“, bez miestnosti „Kanál N“. Miestnosť je na konci zámerne: dlaždica vynecháva jej
    názov len zo začiatku, meno od domu preto ukáže celé a vždy jedinečné. Keď sa zíde rovnaké meno z viacerých zariadení, pribudne
    poradie vypínača, a čo by sa ešte zhodovalo, dostane poradie za menom. Meno od človeka sa nemení nikdy."""
    von, nahradit = {}, []
    for k in kusy:
        if vseobecne_meno(k["meno"], k.get("vyrobca") or (), k.get("od_cloveka")):
            nahradit.append(k)
        else:
            von[k["eid"]] = ocisti_meno(k["meno"]) or BEZ_MENA

    def izba(k) -> str:
        return " ".join(ocisti_meno(k.get("izba")).split())

    def meno(k, ktore: int | None = None) -> str:
        """Meno, ktoré vytvorí dom. Len to sa skracuje, a to na úkor miestnosti na konci."""
        if (kanal := _rozbor_mena(k["meno"], k.get("vyrobca") or ())[1]) is None:    # aj kanál 0 je číslo z mena
            kanal = k.get("poradie") or 1
        zaciatok = f"Kanál {kanal}" if ktore is None else f"Vypínač {ktore}, kanál {kanal}"
        return f"{zaciatok} – {izba(k)}"[:NAJVIAC_MENA].rstrip() if izba(k) else zaciatok

    def tvary(cele: str, kde: str) -> set:
        """Meno a to, čo z neho ostane na dlaždici: názov miestnosti na začiatku dlaždica vynechá."""
        cele = _norm(cele)
        return {cele, cele[len(kde):].lstrip(" -–—:,.")} - {""} if kde and cele.startswith(kde) else {cele}

    videne: dict = {}
    for k in kusy:
        if k["eid"] in von:
            kde = _norm(izba(k))
            videne.setdefault(kde, set()).update(tvary(von[k["eid"]], kde))
    v_izbe: dict = {}
    for k in nahradit:
        v_izbe.setdefault(_norm(izba(k)), []).append(k)
    for kde, ich in v_izbe.items():
        zariadenia = sorted({k.get("zariadenie") or k["eid"] for k in ich})
        zakladne = [_norm(meno(k)) for k in ich]
        for k, zaklad in zip(ich, zakladne):
            zhoda = len(zariadenia) > 1 and (zakladne.count(zaklad) > 1 or zaklad in videne.get(kde, ()))
            von[k["eid"]] = meno(k, zariadenia.index(k.get("zariadenie") or k["eid"]) + 1 if zhoda else None)
        for k in sorted(ich, key=lambda k: k["eid"]):
            zaklad, n = von[k["eid"]], 2
            while tvary(von[k["eid"]], kde) & videne.setdefault(kde, set()):
                pripona = f" ({n})"
                von[k["eid"]], n = zaklad[:NAJVIAC_MENA - len(pripona)].rstrip() + pripona, n + 1
            videne[kde] |= tvary(von[k["eid"]], kde)
    return von


def _sablona(hodnota) -> bool:
    return isinstance(hodnota, str) and any(z in hodnota for z in ("{{", "{%", "{#"))


def _hodnoty(hodnota) -> list:
    """Home Assistant prijme jednu hodnotu, zoznam aj text s čiarkami."""
    if isinstance(hodnota, (list, tuple)):
        return [h for cast in hodnota for h in _hodnoty(cast)]
    if hodnota is None:
        return []
    return [hodnota] if _sablona(hodnota) else [h.strip() for h in str(hodnota).split(",") if h.strip()]


def _akcie(kroky):
    """Akcie skriptu aj z vnorených vetiev. Podmienky a čakanie nič neovládajú, preto sa vynechajú."""
    if isinstance(kroky, list):
        for krok in kroky:
            yield from _akcie(krok)
    elif isinstance(kroky, dict) and "condition" not in kroky:
        yield kroky
        for vetva in VETVY:
            yield from _akcie(kroky.get(vetva))


def _texty(cast):
    if isinstance(cast, dict):
        cast = list(cast.values())
    if isinstance(cast, (list, tuple)):
        for x in cast:
            yield from _texty(x)
    elif isinstance(cast, str):
        yield cast


# --- skripty modulov, ktoré smie spúšťať AI -----------------------------------------------------------

def volane_skripty(skript: str, skripty: dict) -> dict:
    """Skript a všetky skripty modulov, ktoré spomína, aj cez ďalšie. Ktorý v dome nie je, má None."""
    najdene, nove = {}, {skript}
    while nove:
        eid = nove.pop()
        najdene[eid] = skripty.get(eid)
        nove |= {v for text in _texty(najdene[eid]) for v in SKRIPT_JADRA.findall(text)} - set(najdene)
    return najdene


def _prosty(x):
    """Rovnaký tvar z balíka, z pamäti Home Assistanta aj z odpovede, ktorá prešla cez JSON."""
    if isinstance(x, dict):
        return {k if isinstance(k, str) else json.dumps(k, default=str): _prosty(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_prosty(v) for v in x]
    return x if x is None or isinstance(x, (str, int, float)) else str(x)


def odtlacok(skript: str, skripty: dict) -> str:
    """Odtlačok obsahu skriptu aj všetkého, čo spúšťa. Zmena v ktoromkoľvek z nich ho zmení."""
    obsah = json.dumps(_prosty(volane_skripty(skript, skripty)), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(obsah.encode()).hexdigest()


def povolene_skripty(dane) -> dict:
    """Zoznam {skript: odtlačky} z nastavenia. Čo v ňom nie je jasné, to nič nepovolí."""
    skripty = dane.get("skripty") if isinstance(dane, dict) else None
    if not isinstance(skripty, dict):
        return {}
    return {eid: [o for o in odtlacky if isinstance(o, str)] for eid, odtlacky in skripty.items()
            if isinstance(eid, str) and SKRIPT_JADRA.fullmatch(eid) and isinstance(odtlacky, list)}


# --- povely automatizácií z vetvy ----------------------------------------------------------------------

# Vetva je vydanie cudzej skupiny (docs/SIET.md). Čo tu nie je, volať nesmie, preto nová služba Home Assistanta nič neotvorí.
SLUZBY_VETVY = {
    "light": ZAPINANIE, "switch": ZAPINANIE, "homeassistant": ZAPINANIE,
    "fan": ZAPINANIE | {"set_percentage", "increase_speed", "decrease_speed", "oscillate", "set_direction", "set_preset_mode"},
    "cover": {f"{co}_cover{cim}" for co in ("open", "close", "stop") for cim in ("", "_tilt")} | {
        "set_cover_position", "set_cover_tilt_position", "toggle", "toggle_cover_tilt"},
    "media_player": ZAPINANIE | {
        "media_play", "media_pause", "media_stop", "media_play_pause", "media_next_track", "media_previous_track", "play_media",
        "volume_set", "volume_up", "volume_down", "volume_mute", "select_source", "repeat_set", "shuffle_set"},
    "input_boolean": ZAPINANIE, "input_button": {"press"}, "input_datetime": {"set_datetime"}, "input_text": {"set_value"},
    "input_number": {"set_value", "increment", "decrement"},
    "input_select": {f"select_{co}" for co in ("option", "next", "previous", "first", "last")},
    "counter": {"increment", "decrement", "reset", "set_value"}, "timer": {"start", "pause", "cancel", "finish"},
    "weather": {"get_forecasts"}, "calendar": {"get_events"},
    "script": {"redimo_domov_povedz", "redimo_domov_napis", "redimo_domov_budik_vecer", "turn_on"}}
# Doplnok, ktorý navrhol agent domácnosti a schválil človek, ide tou istou cestou. Navyše smie izbové kúrenie, zvlhčovač, vysávač,
# kosačku a zoznamy úloh; kotol, bojler ani zoznam modulu jadra strážca hlasu neponúka, preto ich neovládne ani doplnok.
DOPLNOK = "doplnok_"
SLUZBY_DOPLNKU = {
    **SLUZBY_VETVY, "climate": {"set_temperature", "set_hvac_mode", "set_preset_mode", "set_fan_mode", "turn_on", "turn_off"},
    "humidifier": ZAPINANIE | {"set_humidity", "set_mode"}, "vacuum": {"start", "stop", "pause", "return_to_base"},
    "lawn_mower": {"start_mowing", "pause", "dock"},
    "todo": {"add_item", "get_items", "update_item", "remove_item", "remove_completed_items"}}
POMOCNICI_VETVY = {d for d in SLUZBY_VETVY if d.startswith("input_")} | {"counter", "timer"}
BEZ_PONUKY = POMOCNICI_VETVY | {"weather", "calendar", "script"}         # toto nie sú zariadenia, ponuka pre hlas o nich nehovorí
# Reč a správa členom domácnosti, robí ju základ. Budík na zajtra nič nemení, len vráti vetu. Polia sú vymenované: premenná, ktorú
# skript dostane, prebije jeho vlastnú rovnakého mena, a zoznam telefónov by potom mohol byť zoznam ľubovoľných služieb.
REC_VETVY = {"script.redimo_domov_povedz": {"text", "miestnost", "naliehave", "plati_kym", "plati_od"},
             "script.redimo_domov_napis": {"text"}, "script.redimo_domov_budik_vecer": {"posun"}}
NAJVIAC_TEXTU = 1500                        # ranný súhrn je dlhý, dlhšia reč by v rade zdržala poplach
SPOLOCNE_VETVE = {"input_boolean.redimo_domov_ticho"}     # jediný pomocník základu, ktorý smie vetva prepnúť
ENTITA = re.compile(r"[a-z_]+\.[a-z0-9_]+")
# Do adresy cudzieho servera by sa dalo zapísať, kto je doma. Prehrávač by ju otvoril a obrázok v správe by ju načítal sám.
ADRESA = re.compile(r"://|!\[|\]\(|<")
ZVUK_VETVY = re.compile(r"media-source://media_source/local/redimo_domov/[a-z0-9_-]+\.wav")
POLIA_PREHRATIA = {"media_content_id", "media_content_type", "announce", "enqueue"}


def vlastny_pomocnik(modul: str, eid: str) -> bool:
    meno = eid.partition(".")[2]
    return eid in SPOLOCNE_VETVE or meno == f"{JADRO}{modul}" or meno.startswith(f"{JADRO}{modul}_")


def _over_rec(modul: str, skript: str, udaje, sablony: bool) -> None:
    if sablony and _sablona(udaje):
        return
    polia = REC_VETVY[skript]
    if skript == "script.redimo_domov_povedz" and modul in ("budik", "rano_vecer"):
        polia = polia | {"bez_hlasenia"}
        if modul == "rano_vecer":
            polia |= {"sukromne", "suhrn"}
    if not isinstance(udaje, dict) or set(udaje) - polia:
        raise ValueError(f"{skript} smie od vetvy dostať len {', '.join(sorted(polia))}")
    if any(len(t) > NAJVIAC_TEXTU for t in _texty(udaje) if not (sablony and _sablona(t))):
        raise ValueError(f"správa vetvy smie mať najviac {NAJVIAC_TEXTU} znakov")


def neutiseny_poplach(atributy, teraz: float) -> bool:
    """Znie poplach (dym, plyn, voda), ktorý ešte nikto nevzal na vedomie? Atribúty sú zo senzora modulu dohlad."""
    a = atributy or {}
    viem = a.get("viem") or {}
    return any(viem.get(e) != p.get("od") and teraz - (p.get("od") or 0) < 3600 for e, p in (a.get("poplachy") or {}).items())


def povel_vetvy(modul: str, sluzba, ciel, udaje, *, sablony: bool = False) -> tuple:
    """(doména, služba, entity) povelu z automatizácie vetvy, alebo ValueError s dôvodom. Reč a správa entity nemá (None).

    So `sablony` preskočí hodnoty, ktoré vyplní až Home Assistant: tak kontroluje stroj mozog pri nasadení. Strážca to pri
    každom povele skontroluje znova už bez šablón a navyše pustí len zariadenie, ktoré je ponúknuté aj hlasu."""
    if sablony and _sablona(sluzba):
        return "", "", []
    domena, _, nazov = sluzba.partition(".") if isinstance(sluzba, str) else ("", "", "")
    if modul == "svetla" and sluzba == "redimo_domov.pozastav" and ciel == {} and isinstance(udaje, dict):
        if (set(udaje) == {"co", "dokedy"} and udaje["co"] == "svetla_pohyb"
                and (sablony and udaje["dokedy"] == "{{ dokedy }}" or udaje["dokedy"] in
                     ("obnov", "trvalo", "zajtra", "1", "4", "24", 1, 4, 24))):
            return domena, nazov, None
    if nazov not in (SLUZBY_DOPLNKU if str(modul).startswith(DOPLNOK) else SLUZBY_VETVY).get(domena, ()):
        raise ValueError(f"službu {sluzba} vetva volať nesmie")
    if not isinstance(udaje, dict) or not isinstance(ciel, dict) or set(udaje) & set(CIELE) or set(ciel) != (
            set() if sluzba in REC_VETVY else {"entity_id"}):
        raise ValueError(f"{sluzba}: zariadenia musia byť vymenované v target.entity_id")
    for text in _texty(udaje):
        zvuk = nazov == "play_media" and ZVUK_VETVY.fullmatch(text)
        if ADRESA.search(text) and not zvuk and not (sablony and _sablona(text)):
            raise ValueError(f"{sluzba}: vetva nesmie použiť adresu, odkaz ani obrázok")
    if sluzba in REC_VETVY:
        _over_rec(modul, sluzba, udaje, sablony)
        return domena, nazov, None
    entity = [e for e in _hodnoty(ciel["entity_id"]) if not (sablony and _sablona(e))]
    for eid in entity:
        druh = eid.partition(".")[0] if isinstance(eid, str) and ENTITA.fullmatch(eid) else ""
        if druh != domena and not (domena == "homeassistant" and SLUZBY_VETVY.get(druh, set()) >= ZAPINANIE):
            raise ValueError(f"{sluzba} vetva na {eid} použiť nesmie")
        if druh in POMOCNICI_VETVY and not vlastny_pomocnik(modul, eid) or druh == "script" and eid not in REC_VETVY:
            raise ValueError(f"{eid} smie meniť len jeho modul")
        if druh == "script":
            _over_rec(modul, eid, udaje.get("variables") or {}, sablony)
    if domena == "script" and set(udaje) - {"variables"}:
        raise ValueError("script.turn_on z vetvy smie mať len premenné skriptu")
    if nazov == "play_media":
        co = udaje.get("media_content_id")
        if set(udaje) - POLIA_PREHRATIA or not isinstance(co, str) or not (sablony and _sablona(co) or ZVUK_VETVY.fullmatch(co)):
            raise ValueError("play_media: vetva smie prehrať len zvuk modulu")
    return domena, nazov, entity


class Dom:
    """Zariadenia z Home Assistanta a ich zaradenie: druhy[entity_id] = {druh: je si program istý}.

    Kým `skripty` chýbajú, skript sa zaradí len podľa názvu. Skript s nastavením None sa nedal prečítať.
    """

    def __init__(self, entity: list, podrobnosti: dict, zariadenia: list, stavy: list, ponuka: dict,
                 skripty: dict | None = None, oblasti: list = (), rozdelene: dict | None = None,
                 urcene: dict | None = None, povolene: dict | None = None):
        self.urcene = urcene or {}                         # čo o zariadení povedal vlastník: {entita: druh alebo BEZNE}
        self.podrobnosti = {k: v for k, v in podrobnosti.items() if v}
        self.zariadenia = {z["id"]: z for z in zariadenia}
        self.entity = {e["entity_id"]: e for e in entity}
        self.atributy = {s["entity_id"]: s.get("attributes") or {} for s in stavy}
        self.oblasti = {o["area_id"]: o for o in oblasti}
        self.rozdelene = rozdelene or {}
        self.podla_id = {e["id"]: eid for eid, e in self.entity.items() if e.get("id")}
        self.spustace: dict = {}                           # dopĺňa strážca: čo spúšťa otváranie
        self.skript_podla_sluzby = {e.get("unique_id"): eid for eid, e in self.entity.items() if e.get("platform") == "script"}
        self.druhy = {eid: self._zarad(eid) for eid in {*self.entity, *self.atributy, *ponuka}}
        self.domeny = PODLA_NAZVU | set(DOMENY) | PREDVOLENE | {eid.partition(".")[0] for eid in self.druhy}
        self._podla_zariadenia()
        self.skripty = {eid: self._rozbor(config) for eid, config in (skripty or {}).items()}
        self.overene = self._over_povolene(skripty or {}, povolene or {})
        self.skripty.update({eid: self._kroky_overeneho(volane) for eid, volane in self.overene.items()})
        self._podla_obsahu()

    def meno(self, eid: str) -> str:
        e = self.entity.get(eid, {})
        z = self.zariadenia.get(e.get("device_id")) or {}
        return (self.atributy.get(eid, {}).get("friendly_name") or e.get("name") or e.get("original_name")
                or z.get("name_by_user") or z.get("name") or "zariadenie bez mena")

    def _zarad(self, eid: str) -> dict:
        domena = eid.partition(".")[0]
        if domena in DOMENY:
            return {DOMENY[domena]: True}
        # Slovo vlastníka citlivosť len pridáva. „Bežné“ povie, čo je na neznámom vypínači, bránu ani kotol neodkryje.
        druh = self.urcene.get(eid, BEZNE)
        return {**self._podla_mena(eid, domena), **({} if druh == BEZNE else {druh: True})}

    def _mena(self, eid: str) -> list:
        return [self.meno(eid), eid.partition(".")[2], *(a for a in self.podrobnosti.get(eid, {}).get("aliases") or [] if a)]

    def _podla_mena(self, eid: str, domena: str) -> dict:
        if domena not in PODLA_NAZVU and domena != "climate":
            return {}
        # Meno prepínača alebo tlačidla, ktoré vytvorili moduly, hovorí, o čom dom povie, nie čo ovláda. Čo naozaj spúšťa, sa pozná
        # z automatizácií, ktoré naň čakajú. Pri skripte rozhoduje aj meno: „pusti vodu“ len zapíše povel a vodu pustí iný program.
        if domena in ("input_boolean", "input_button") and eid.partition(".")[2].startswith(JADRO):
            return {}
        p, mena = self.podrobnosti.get(eid, {}), self._mena(eid)
        if domena == "climate":                            # aj kotol sa dá nastaviť najviac na 35 °C
            izba = izbove_kurenie(self.atributy.get(eid, {})) and not any(OHREV.search(_norm(meno)) for meno in mena)
            return {} if izba else {"ohrev": True}
        if domena == "cover":
            return self._zarad_kryt(eid, p, _norm(" | ".join(mena)))
        druhy = {druh: domena in CINNOSTI for meno in mena for druh in podla_nazvu(domena, meno)}
        # Hlas vie automatizáciu vypnúť, aj tú, čo stráži vodu alebo teplotu. Čo robí, odtiaľto nevidno.
        return {**druhy, NEISTE: False} if domena == "automation" else druhy

    def _trieda(self, eid: str) -> str | None:
        p = self.podrobnosti.get(eid, {})
        return p.get("device_class") or self.atributy.get(eid, {}).get("device_class") or p.get("original_device_class")

    def _zarad_kryt(self, eid: str, p: dict, mena: str) -> dict:
        """Brána alebo roleta. Typ, ktorý zvolil človek v Home Assistante, platí pred názvom."""
        trieda = self._trieda(eid)
        if trieda in BRANY:
            return {"brany": True}
        if p.get("device_class") in TIENENIE:
            return {}
        roleta = trieda in TIENENIE or ROLETA.search(mena) or self._obsah(eid)
        return {} if roleta and not (BRANA.search(mena) or GARAZ.search(mena)) else {"brany": False}

    def _podla_zariadenia(self) -> None:
        """Tlačidlo a vypínač na zariadení brány, zámku, alarmu, kotla alebo kamery ho môžu ovládať tiež. Kamere vypnú detekciu
        či nahrávanie, a to je to isté, ako keby ju niekto vypol."""
        na_zariadeni: dict = {}
        for eid, druhy in self.druhy.items():
            zar = self.entity.get(eid, {}).get("device_id")
            if zar and eid.startswith(("cover.", "lock.", "alarm_control_panel.", "siren.", "climate.", "water_heater.",
                                       "camera.")):
                for druh, iste in druhy.items():
                    ma = na_zariadeni.setdefault(zar, {})
                    ma[druh] = ma.get(druh, False) or (iste and druh == "brany")
        for eid in self.druhy:
            if not eid.startswith(("button.", "switch.")):
                continue
            zdedene = na_zariadeni.get(self.entity.get(eid, {}).get("device_id"), {})
            # Jediná výnimka: svetlo na prístroji brány, ktoré vlastník označil za bežné.
            if self.urcene.get(eid) == BEZNE and any(SVETLO.search(_norm(meno)) for meno in self._mena(eid)):
                zdedene = {druh: iste for druh, iste in zdedene.items() if druh != "brany"}
            self._pridaj(eid, zdedene)

    # --- čo robí skript ---------------------------------------------------------------------------

    def _rozbor(self, config) -> list:
        """Kroky skriptu: (druhy priamo zo služby, entity, ktoré ovláda, dôvod pre človeka)."""
        if not isinstance(config, dict) or not isinstance(config.get("sequence"), (list, dict)):
            return [({NEISTE: False}, set(), "nastavenie sa nedá prečítať")]
        return [krok for akcia in _akcie(config["sequence"]) if (krok := self._krok(akcia))]

    def _over_povolene(self, skripty: dict, povolene: dict) -> dict:
        """Skripty modulov, ktorých obsah je presne ten z vydania: {skript: všetko, čo spúšťa}.

        Služba script.<názov> patrí skriptu podľa pôvodného označenia. Keď niektorý z nich človek premenoval, pod jeho menom
        môže byť iný, preto sa skript posúdi ako každý cudzí.
        """
        overene = {}
        for eid, odtlacky in povolene.items():
            if eid in self.druhy and isinstance(skripty.get(eid), dict) and odtlacok(eid, skripty) in odtlacky:
                volane = set(volane_skripty(eid, skripty))
                if all(self.skript_podla_sluzby.get(v.partition(".")[2], v) == v for v in volane):
                    overene[eid] = volane
        return overene

    def _kroky_overeneho(self, volane: set) -> list:
        """Čo skript z vydania vyberá až pri spustení, overilo vydanie. Čo ovláda isto alebo menuje priamo, platí ďalej."""
        kroky = [krok for v in sorted(volane) for krok in self.skripty.get(v, ())]
        return [({d: True for d, iste in druhy.items() if iste}, ciele - volane, veta) for druhy, ciele, veta in kroky]

    def _krok(self, akcia: dict) -> tuple | None:
        sluzba = next((akcia[k] for k in ("action", "service", "service_template") if k in akcia), None)
        if sluzba is not None:
            return self._sluzba(sluzba, akcia)
        if "event" in akcia:
            return {NEISTE: False}, set(), "posiela udalosť, na ktorú môže reagovať čokoľvek"
        if "scene" in akcia:
            return self._sluzba("scene.turn_on", {"entity_id": akcia["scene"]})
        if "device_id" in akcia and "domain" in akcia:
            return self._akcia_zariadenia(akcia)
        return None

    def _sluzba(self, sluzba, akcia: dict) -> tuple | None:
        if _sablona(sluzba) or not isinstance(sluzba, str) or "." not in sluzba:
            return {NEISTE: False}, set(), "čo urobí, vyberá až pri spustení"
        domena, _, nazov = sluzba.strip().lower().partition(".")
        if domena in DOMENY:
            return self._citliva(domena)
        if domena in NEVIDNO or (domena, nazov) == ("automation", "trigger"):
            return {NEISTE: False}, set(), "spúšťa niečo, do čoho program nevidí"
        if domena == "script" and nazov not in {*ZAPINANIE, "reload"}:
            return self._iny_skript(nazov)
        if domena == "homeassistant" and nazov not in ZAPINANIE:
            return None                                    # napríklad obnovenie stavu nič neovláda
        ciele, nejasne = self._ciele(domena, akcia)
        return self._vysledok(ciele, SCHOPNE.get(domena) if nejasne else None)

    def _citliva(self, domena: str) -> tuple:
        druh = DOMENY[domena]
        return {druh: True}, set(), f"ovláda: {DRUHY[druh].lower()}"

    def _vysledok(self, ciele: set, hrozi: str | None) -> tuple:
        return {hrozi: False} if hrozi else {}, ciele, "zariadenie vyberá až pri spustení"

    def _iny_skript(self, nazov: str) -> tuple:
        """Služba script.<názov> nesie pôvodné označenie; entitu mohol človek medzitým premenovať."""
        eid = self.skript_podla_sluzby.get(nazov, "script." + nazov)
        if eid in self.druhy:
            return {}, {eid}, ""
        return {NEISTE: False}, set(), "spúšťa skript, ktorý sa nenašiel"

    def _akcia_zariadenia(self, akcia: dict) -> tuple:
        """Krok, ktorý človek vyberie v editore cez zariadenie; entita v ňom býva len číslo z registra."""
        domena = str(akcia["domain"])
        if domena in DOMENY:
            return self._citliva(domena)
        if akcia.get("entity_id"):
            ciele, nejasne = self._ciele(domena, {"entity_id": akcia["entity_id"]})
        else:
            ciele, nejasne = self._ciele("", {"device_id": akcia["device_id"]})
        bezpecna = domena in self.domeny and domena not in SCHOPNE
        return self._vysledok(ciele, SCHOPNE.get(domena, NEISTE) if nejasne and not bezpecna else None)

    def _ciele(self, domena: str, akcia: dict) -> tuple[set, bool]:
        """Entity, ktoré akcia ovláda, a či niektorý cieľ ostal nejasný."""
        ciele, nejasne = set(), False
        for cast in (akcia, akcia.get("target"), akcia.get("data"), akcia.get("data_template")):
            if not isinstance(cast, dict):
                nejasne = nejasne or _sablona(cast)
                continue
            hodnoty = [(kluc, h) for kluc in CIELE for h in _hodnoty(cast.get(kluc))]
            if domena == "scene":                          # scene.apply a scene.create majú entity v iných poliach
                for kluc in ("entities", "snapshot_entities"):
                    co = cast.get(kluc)
                    hodnoty += [("entity_id", h) for h in _hodnoty(list(co) if isinstance(co, dict) else co)]
            for kluc, hodnota in hodnoty:
                najdene = None if _sablona(hodnota) else self._najdi(kluc, hodnota, domena)
                nejasne = nejasne or najdene is None
                ciele |= najdene or set()
        return ciele, nejasne

    def _najdi(self, kluc: str, hodnota: str, domena: str) -> set | None:
        """Entity za jedným cieľom; None, keď sa nedá zistiť, čo to je."""
        if hodnota == "none":
            return set()
        if kluc == "entity_id" and hodnota != "all":
            eid = hodnota.lower() if "." in hodnota else self.podla_id.get(hodnota)
            return {eid} if eid else None
        if kluc == "entity_id":
            najdene = set(self.druhy)
        elif kluc == "device_id":
            casti = (self.rozdelene.get(hodnota) or {}).get("split_ids") or [hodnota]
            zariadenia = {z for z in casti if z in self.zariadenia}
            if not zariadenia:
                return None
            zariadenia |= {z["id"] for z in self.zariadenia.values() if z.get("parent_device_id") in zariadenia}
            najdene = {eid for eid, e in self.entity.items() if e.get("device_id") in zariadenia}
        else:
            najdene = {eid for eid in self.entity if hodnota in self._miesta(eid)[kluc]}
        # Služba svetiel v oblasti s bránou bránu neotvorí. Všeobecná služba siaha na všetko.
        return {eid for eid in najdene if eid.startswith(domena + ".")} if domena in self.domeny else najdene

    def _miesta(self, eid: str) -> dict:
        """Oblasť, poschodie a štítky entity; čo nemá sama, dedí zo zariadenia."""
        e = self.entity[eid]
        z = self.zariadenia.get(e.get("device_id")) or {}
        rodic = self.zariadenia.get(z.get("parent_device_id")) or {}
        oblast = e.get("area_id") or z.get("area_id") or rodic.get("area_id")
        o = self.oblasti.get(oblast) or {}
        return {"area_id": {oblast}, "floor_id": {o.get("floor_id")},
                "label_id": {s for kde in (e, z, rodic, o) for s in kde.get("labels") or ()}}

    # --- scény, skupiny a skripty podľa obsahu ------------------------------------------------------

    def _obsah(self, eid: str) -> list:
        """Čo ovláda scéna alebo skupina."""
        obsah = self.atributy.get(eid, {}).get("entity_id")
        return obsah if isinstance(obsah, (list, tuple)) else []

    def _clenovia(self, eid: str) -> set:
        return {*self._obsah(eid), *(clen for _, clenovia, _ in self.skripty.get(eid, ()) for clen in clenovia)}

    def _druhy(self, eid: str) -> dict:
        return self.druhy[eid] if eid in self.druhy else self._zarad(eid)

    def _podla_obsahu(self) -> None:
        """Citlivé je aj to, čo ovláda niečo citlivé. Opakuje sa, kým pribúda, preto nevadí vnorenie ani kruh. Vlastný skript, ktorý
        nič nevolá, len odpovedá, „čo je otvorené“ teda nič neotvára."""
        for eid, kroky in self.skripty.items():
            if not kroky and eid.partition(".")[2].startswith(JADRO) and self.urcene.get(eid, BEZNE) == BEZNE:
                self.druhy[eid] = {}
            for druhy, _, _ in kroky:
                self._pridaj(eid, druhy)
        obsah = {eid: self._clenovia(eid) for eid in self.druhy}
        zmena = True
        while zmena:
            zmena = any([self._pridaj(eid, self._od_clena(eid, clen)) for eid, clenovia in obsah.items() for clen in clenovia])

    def _od_clena(self, eid: str, clen: str) -> dict:
        """Pomocník modulu býva neistý, lebo spúšťa automatizácie modulu. Overený skript ho pozná, preto mu to neprekáža."""
        druhy = self._druhy(clen)
        if eid in self.overene and clen.partition(".")[2].startswith(JADRO):
            return {d: iste for d, iste in druhy.items() if d != NEISTE}
        return druhy

    def _pridaj(self, eid: str, druhy: dict) -> bool:
        ma = self.druhy[eid]
        nove = {d: iste for d, iste in druhy.items() if d not in ma or (iste and not ma[d])}
        ma.update(nove)
        return bool(nove)

    # --- otázky na zaradenie ------------------------------------------------------------------------

    def zakazane(self, povolene: set) -> dict:
        """Entity, ktoré hlas nesmie dostať, len s nepovolenými druhmi."""
        if povolene >= set(DRUHY):
            return {}
        vyber = {eid: {d: iste for d, iste in druhy.items() if d not in povolene} for eid, druhy in self.druhy.items()}
        return {eid: druhy for eid, druhy in vyber.items() if druhy}

    def co_ovladaju(self, kroky) -> dict:
        """Druhy, na ktoré siahajú cudzie kroky, napríklad akcie automatizácie alebo vlastnej vety."""
        druhy: dict = {}
        for priamo, ciele, _ in self._rozbor({"sequence": kroky}):
            for cast in (priamo, *(self._druhy(ciel) for ciel in ciele)):
                druhy.update({d: iste or druhy.get(d, False) for d, iste in cast.items()})
        return druhy

    def dovod(self, eid: str, zle: dict) -> str:
        """Prečo entitu hlas nedostane. Istý dôvod má prednosť, zariadenie je zrozumiteľnejšie než ďalší skript."""
        dovody = [(not druhy[d], False, veta) for druhy, _, veta in self.skripty.get(eid, ()) for d in druhy if d in zle]
        for clen in self._clenovia(eid) - {eid}:
            istoty = [iste for druh, iste in self._druhy(clen).items() if druh in zle]
            if istoty:
                skript = clen.startswith("script.")
                dovody.append((not any(istoty), skript, f"{'spúšťa' if skript else 'ovláda'}: {self.meno(clen)}"))
        if not dovody and eid.startswith("automation."):
            return "automatizáciu by hlas vedel aj vypnúť"
        return min(dovody)[2] if dovody else "podľa názvu"

    def mena(self, idcka) -> str:
        return ", ".join(sorted({self.meno(eid) for eid in idcka}, key=_norm))

    def nezname(self) -> set:
        """Vypínače a tlačidlá, o ktorých ani meno, ani zariadenie, ani profil nehovoria, čo ovládajú."""
        so_svetlom = {e["device_id"] for eid, e in self.entity.items() if eid.startswith("light.") and e.get("device_id")}
        return {eid for eid, druhy in self.druhy.items() if eid.partition(".")[0] in RELE and not druhy
                and eid not in self.urcene and self.bezna(eid) and not self._zname(eid, so_svetlom)}

    def _zname(self, eid: str, so_svetlom: set) -> bool:
        domena, _, oznacenie = eid.partition(".")
        if oznacenie.startswith("redimo_domov_") or domena == "switch" and (
                self.entity.get(eid, {}).get("device_id") in so_svetlom or self._trieda(eid) == "outlet"):
            return True                                # typ zásuvka hovorí to isté, čo meno Zásuvka
        mena = [_norm(m) for m in (self.meno(eid), *(self.podrobnosti.get(eid, {}).get("aliases") or [])) if m]
        return any(vzor.search(meno) for vzor in (SVETLO, SPOTREBIC, ROLETA) for meno in mena)

    def bezna(self, eid: str) -> bool:
        """Zariadenie, ktoré človek v Home Assistante vidí; pomocné ho nezaujímajú."""
        e = self.entity.get(eid, {})
        return eid in self.atributy and not (e.get("hidden_by") or e.get("disabled_by") or e.get("entity_category"))

    def predvolena(self, eid: str) -> bool:
        """Ponúkol by ju Home Assistant hlasu sám?"""
        domena = eid.partition(".")[0]
        trieda = self.atributy.get(eid, {}).get("device_class")
        return self.bezna(eid) and (domena in PREDVOLENE or trieda in PREDVOLENE_TRIEDY.get(domena, ()))


# Krátke vety pozná aj miestny zámer, keď sa obal rozhovoru nedal nasadiť.
TIESEN = ("pomoc", "pomôž", "pomôž mi", "pomôžte mi", "potrebujem pomoc", "horí", "nedýcha",
          "spadol som", "spadla som", "nemôžem dýchať", "dusím sa", "volaj záchranku")
NUDZA = "Volajte hneď stodvanásť, sama nikomu nevolám. Ak mi chcete niečo povedať, najprv ma oslovte."
_KRATKE = frozenset(_norm(v) for v in TIESEN)
_BLIZKY = (r"(?:babk[aeu]|dedk[oa]|dedovi|star[ay] (?:mama|otec)|mam[aeu]|otec|otcovi|ocko|syn(?:ovi)?|"
           r"dcer[aeu]|diet[aou]|manzel(?:ka|ovi|ke)?|brat(?:ovi)?|sestr[aeu]|niekto|clovek|mu|jej|mi)")
_OHROZENIE = re.compile(
    r"(?:(?:tu|doma|u nas) )?(?:hori(?! svetlo| sviecka)|poziar|citim plyn|unika nam plyn|nedycham|nedycha|"
    r"neviem dychat|nemozem dychat|dusim sa|krvacam|(?:spadol|spadla|odpadol|odpadla) som|"
    r"(?:za)?volaj(?:te)? (?:mi |nam )?(?:112|155|zachranku|hasicov|policiu)|"
    rf"{_BLIZKY} (?:je (?:velmi )?zle|(?:mi )?(?:nedycha|odpadol|odpadla|spadol|spadla|krvaca|sa dusi|nereaguje|je v bezvedomi))|"
    rf"(?:odpadol|odpadla|spadol|spadla|nedycha) (?:mi |nam )?{_BLIZKY}|je (?:mi|mu|jej) velmi zle)\b")


def vola_o_pomoc(text: str) -> bool:
    slova = " ".join(re.findall(r"\w+", _norm(text[:4096])))
    veta = re.sub(r"^(?:(?:prosim|rychlo|pomoc|halo)\s+)+", "", slova)
    if re.fullmatch(r"(?:pomoc|pomoz(?:te)?(?: mi)?|potrebujem pomoc) (?:prosim|rychlo)", slova):
        return True
    return (veta in _KRATKE or bool(_OHROZENIE.match(veta))
            or bool(re.match(r"^(?:pomoc|pomoz(?:te)? mi|potrebujem pomoc)\s*[,!.]", _norm(text).strip())))


DAR = r"\b(?:darcek|darcekov|daruj|prekvapen|darom|dar pre)"
OSOBNE = r"\b(?:ulo[hz]|plan(?:y|ov|ujem|om|och|ovane| na)|kalendar|termin|stretnut|pripomien|zdrav|diagnoz|lek[aá]r|lie[kc]|vysetren|operaci|nemocnic|recept|hesl|platba|ucet|pamatam|narodenin)"
