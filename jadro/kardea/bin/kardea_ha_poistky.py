#!/usr/bin/env python3
"""Poistky: citlivé zariadenia sú mimo dosahu hlasu a AI vždy, aj keď ich vlastník v profile povolil.

  kardea_ha_poistky.py over    nič nemení, vymenuje, čo je hlasu ešte ponúknuté a nemá byť, a či beží strážca
  kardea_ha_poistky.py nastav  stiahne to z ponuky a nahrá strážcu do Home Assistanta; dá sa opakovať
  kardea_ha_poistky.py nove    poistka k integrácii, ktorá nové zariadenia ponúka hneď: zobudí ju, citlivé stiahne z ponuky a čo
                               integrácia nevybavila, ponúkne sám; spúšťa ho časovač

Vrstvy sú dve. Strážca (integrácia redimo_domov) odpovedá Home Assistantu pri každom povele. Tento program mu stráži
ponuku zvonka, preto dom ostane chránený, aj keby strážca po aktualizácii Home Assistanta prestal platiť. Povolenie
v profile (citlive.zamky a ďalšie) znamená len to, že hlas smie o zariadenie požiadať a človek to potvrdí.

Program nikdy nič neodomyká, neotvára ani nevypína. Mení len to, čo Home Assistant ponúka hlasovým asistentom, a súbory
strážcu. Necitlivých zariadení sa `nastav` nedotkne. Keď si nie je istý, berie zariadenie ako citlivé a povie to.
Skript posudzuje podľa názvu aj podľa toho, čo naozaj robí.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = niečo chýba, 3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
from kardea_ha_povely import HLAS, PREPIS
from kardea_ha_priprava import ETC, ChybaHa, Ha, zistenie

# Triedenie je jedna kópia pre strážcu v Home Assistante aj pre tento program. Kroky 08 a 09 ju nahrajú vedľa programu,
# v repozitári je medzi súbormi integrácie.
_TU = Path(__file__).resolve()
INTEGRACIA = _TU.parents[1] / "homeassistant" / "custom_components" / "redimo_domov"
if not INTEGRACIA.is_dir():
    INTEGRACIA = _TU.parents[2] / "homeassistant" / "custom_components" / "redimo_domov"
if not (_TU.parent / "triedenie.py").is_file():
    sys.path.insert(1, str(INTEGRACIA))
from triedenie import ASISTENTI, BEZNE, DRUHY, JADRO, NEISTE, PODLA_NAZVU, Dom, _norm, podla_nazvu, povolene_skripty

PONUKA = Path("/var/lib/kardea/ponuka.json")
CAKAJU = Path("/var/lib/kardea/zariadenia-cakaju")   # nové zariadenia pre moduly, stráži ho redimo-domov-zariadenia.path
MODULY = Path("/var/lib/kardea/moduly.json")         # zapisuje ho kardea_moduly.py
SUBORY_INTEGRACIE = ("__init__.py", "aplikacia.py", "app_volby.py", "binary_sensor.py", "clenovia.py", "config_flow.py", "dennik.py", "dnes.py",
                     "filmy.py", "hlasenia.py", "llm.py", "manifest.json", "meno.py", "neskor.py", "nove.py", "okno.py", "pocuvanie.py", "pravda.py", "prehlady.py", "pritomnost.py", "prosby.py", "rozhodca.py", "rozhovor.py", "repairs.py", "sensor.py",
                     "services.yaml", "sluzba_popis.py", "sluzby.py", "straz.py", "svet.py", "sviatky.py", "triedenie.py",
                     "translations/en.json", "translations/sk.json", "tts.py", "ucenie.py", "vetva.py", "vybavenie.py", "ziadosti.py")
KAM = "custom_components/redimo_domov"
BALIK = "packages/redimo_domov_straz.yaml"
BALIK_SKRIPTOV = "packages/redimo_domov_straz_skripty.yaml"


# --- čítanie a zmena ponuky ---------------------------------------------------------------------------

async def _ponuka(ha) -> dict:
    return (await ha.zavolaj("homeassistant/expose_entity/list"))["exposed_entities"]


async def nacitaj_udaje(ha) -> list:
    """Všetko okrem obsahu skriptov, v poradí, v akom to berie Dom."""
    entity = await ha.zavolaj("config/entity_registry/list")
    # Ďalšie mená a typ, ktorý zvolil človek, sú len v podrobnostiach.
    treba = [e["entity_id"] for e in entity if e["entity_id"].split(".")[0] in {*PODLA_NAZVU, "climate"}]
    podrobnosti = await ha.zavolaj("config/entity_registry/get_entries", entity_ids=treba) if treba else {}
    zariadenia = await ha.zavolaj("config/device_registry/list")
    stavy = await ha.zavolaj("get_states")
    return [entity, podrobnosti, zariadenia, stavy, await _ponuka(ha)]


async def nacitaj_skripty(ha, dom: Dom) -> list:
    """Nastavenie skriptov (z predlohy už doplnené) a čo treba na rozlúštenie ich cieľov."""
    skripty = {}
    for eid in sorted(e for e in dom.druhy if e.startswith("script.")):
        try:
            skripty[eid] = (await ha.zavolaj("script/config", entity_id=eid) or {}).get("config")
        except ChybaHa:
            skripty[eid] = None                            # jeden nečitateľný skript nezastaví ostatné
    if not skripty:
        return []
    try:
        rozdelene = await ha.zavolaj("config/device_registry/list_composite_splits")
    except ChybaHa:
        rozdelene = {}                                     # bez zoznamu ostane staré označenie zariadenia nejasné
    return [skripty, await ha.zavolaj("config/area_registry/list"), rozdelene]


async def nove_zariadenia(ha, menit: bool) -> dict:
    """Home Assistant vie nové zariadenia ponúkať len všetky alebo žiadne.

    Doterajších sa to netýka: rozhodnutie o každom si pre rozhovor uloží hneď, ako ho prvý raz uvidí.
    """
    zapnute = []
    for asistent in ASISTENTI:
        if (await ha.zavolaj("homeassistant/expose_new_entities/get", assistant=asistent))["expose_new"]:
            if menit:
                await ha.zavolaj("homeassistant/expose_new_entities/set", assistant=asistent, expose_new=False)
            zapnute.append(asistent)
    ok = menit or not zapnute
    return zistenie("nove", ok, "Home Assistant nové zariadenia hlasu sám neponúka. Bezpečné ponúkne Redimo Domov, "
                    "o citlivých rozhodne správca domácnosti." if ok
                    else "Nové zariadenia sa hlasu ponúkajú samy, ponúkla by sa aj nová brána.",
                    "Spustite krok 08-hlas znova.")


async def stiahni(ha, zakazane, ponuka: dict) -> dict:
    """Stiahne z ponuky len to, čo v nej naozaj je, a vráti ponuku po zmene."""
    zmena = False
    for asistent in ASISTENTI:
        idcka = sorted(eid for eid in zakazane if ponuka.get(eid, {}).get(asistent))
        if idcka:
            await ha.zavolaj("homeassistant/expose_entity", assistants=[asistent], entity_ids=idcka, should_expose=False)
            zmena = True
    return await _ponuka(ha) if zmena else ponuka


def skripty_modulov() -> dict:
    """Skripty zapnutých modulov pre AI s odtlačkom, tie isté má strážca. Bez zoznamu sa posúdia ako cudzie."""
    try:
        return povolene_skripty(json.loads(MODULY.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


async def stiahni_citlive(ha, menit: bool, urcene: dict) -> tuple[Dom, dict, dict]:
    """Stiahne všetko citlivé a neisté z ponuky. Vráti dom, zakázané a ponuku po zmene.

    Zámky a brány idú preč hneď, skripty sa čítajú až potom: výpadok uprostred ich nenechá ponúknuté.
    """
    udaje, povolene = await nacitaj_udaje(ha), skripty_modulov()
    ponuka = udaje[-1]

    async def posud(skripty: list) -> tuple[Dom, dict, dict]:
        dom = Dom(*udaje, *skripty, urcene=urcene, povolene=povolene)
        zakazane = dom.zakazane(set())
        return dom, zakazane, await stiahni(ha, zakazane, ponuka) if menit else ponuka
    dom, zakazane, ponuka = await posud([])
    skripty = await nacitaj_skripty(ha, dom)
    return await posud(skripty) if skripty else (dom, zakazane, ponuka)


def _skripty(dom: Dom, zakazane: dict, skripty: list, ponuka: dict) -> list:
    """Každý skript, ktorý hlas nemá dostať, s krátkym dôvodom."""
    ponuknute = [eid for eid in skripty if any(ponuka.get(eid, {}).values())]
    vidno = [eid for eid in skripty if eid in ponuknute or dom.bezna(eid)]
    if not vidno:
        return []
    vymenuj = ", ".join(sorted({f"{dom.meno(eid)} ({dom.dovod(eid, zakazane[eid])})" for eid in vidno}, key=_norm))
    co = "Skripty a automatizácie" if any(eid.startswith("automation.") for eid in vidno) else "Skripty"
    return [zistenie("skripty", not ponuknute, f"{co}, ktoré hlas nemá ovládať: {vymenuj}."
                     + (" Pri nejasnom skripte pomôže, keď v ňom zariadenia vyberiete priamo."
                        if any(NEISTE in zakazane[eid] for eid in vidno) else ""),
                     "Spustite krok 08-hlas, z ponuky ich stiahne.")]


def zhrnutie(dom: Dom, zakazane: dict, ponuka: dict, povolene: set) -> list:
    z = []
    for druh, nazov in DRUHY.items():
        ponuknute = [eid for eid, druhy in zakazane.items() if druh in druhy and any(ponuka.get(eid, {}).values())]
        # Termostat s vysokým stropom človek čaká medzi kúrením, preto nech vie, že patrí sem.
        kurenie = [eid for eid in zakazane if druh == "ohrev" and eid.startswith("climate.") and dom.bezna(eid)]
        dobre = f"{nazov}: hlasu ani AI nie sú ponúknuté" + (f", patrí sem aj {dom.mena(kurenie)}." if kurenie else ".")
        if druh in povolene:
            dobre += (" Správca povolil o ne hlasom požiadať, urobí sa to po potvrdení človekom." if druh != "kamery"
                      else " Povolenie v profile na tom nič nemení, hlasové žiadosti pre kamery nie sú.")
        z.append(zistenie(druh, not ponuknute, dobre if not ponuknute
                          else f"{nazov}: hlasu alebo AI je ešte ponúknuté: {dom.mena(ponuknute)}.",
                          "Spustite krok 08-hlas, z ponuky ich stiahne. Ak má hlas o ne smieť požiadať, správca to "
                          f"povolí v profile domácnosti v poli citlive.{druh}."))
    skripty = [eid for eid, druhy in zakazane.items() if eid.startswith("script.") or NEISTE in druhy]
    z += _skripty(dom, zakazane, skripty, ponuka)
    neiste = [eid for eid, druhy in zakazane.items() if not any(druhy.values()) and dom.bezna(eid) and eid not in skripty]
    if neiste:
        z.append(zistenie("neiste", True, f"Neviem určite, či sú citlivé, preto ich hlasu neponúkam: {dom.mena(neiste)}. "
                          "Ak je niektoré roleta, zvoľte jej v Home Assistante typ v poli Zobraziť ako. Iné premenujte "
                          "aj s označením entity a potom ho hlasu povoľte."))
    return [*z, *_podla_profilu(dom, zakazane), *_nezname(dom, ponuka)]


def _podla_profilu(dom: Dom, zakazane: dict) -> list:
    """Keď profil hovorí niečo, čo neplatí, treba to povedať. Preklep v entite by inak nechal kotol bez ochrany."""
    z = []
    ostali = [eid for eid, druh in dom.urcene.items() if druh == BEZNE and eid in zakazane]
    if ostali:
        z.append(zistenie("bezne", True, "Profil ich označuje za bežné, ale podľa mena, typu alebo obsahu sú citlivé, preto ich "
                          f"hlas nedostane: {dom.mena(ostali)}. Ak je to omyl, premenujte ich v Home Assistante."))
    chyba = sorted(eid for eid in dom.urcene if eid not in dom.druhy)
    if chyba:
        z.append(zistenie("urcene", True, "Pozor, zariadenia z poľa citlive.zariadenia Home Assistant nepozná: "
                          f"{', '.join(chyba)}. Skontrolujte v profile ich označenie."))
    return z


# --- vypínače, o ktorých nič nevieme --------------------------------------------------------------------

def _neviem(dom: Dom, idcka: set) -> str:
    """Čo hlas nedostal. Bez výčitky: meno „Kanál 1“ dal vypínaču výrobca."""
    mena = sorted({dom.meno(eid) for eid in idcka}, key=_norm)
    zoznam = " a ".join(x for x in (", ".join(mena[:-1]), mena[-1]) if x)
    tlacidla = [eid for eid in idcka if eid.startswith(("button.", "input_button."))]
    if len(idcka) == 1:
        return (f"Neviem, čo ovláda {'tlačidlo' if tlacidla else 'vypínač'} {zoznam}, preto ho hlasu neponúkam. "
                "Povedzte agentovi, čo na ňom je.")
    co = "vypínače" if not tlacidla else "tlačidlá" if len(tlacidla) == len(idcka) else "vypínače a tlačidlá"
    return f"Neviem, čo ovládajú {co} {zoznam}, preto ich hlasu neponúkam. Povedzte agentovi, čo na nich je."


def _vety_o_neznamych(dom: Dom, idcka, ponuka: dict) -> str:
    ponuknute = {eid for eid in idcka if any(ponuka.get(eid, {}).values())}
    vety = [_neviem(dom, set(idcka) - ponuknute)] if set(idcka) - ponuknute else []
    if ponuknute:                                          # mohol ich ponúknuť človek, preto sa nesťahujú
        vety.append(f"Hlas už ovláda aj zariadenia, pri ktorých neviem, čo na nich je: {dom.mena(ponuknute)}. Nechávam to tak. "
                    "Ak niektoré otvára dom alebo zapína ohrev, povedzte to agentovi.")
    return " ".join(vety)


def _nezname(dom: Dom, ponuka: dict) -> list:
    nezname = dom.nezname()
    if not nezname:
        return []
    return [zistenie("nezname", True, f"{_vety_o_neznamych(dom, nezname, ponuka)} Do profilu domácnosti to patrí do poľa "
                     'citlive.zariadenia, napríklad {"switch.kanal_1": "ohrev", "switch.kanal_2": "bezne"}. '
                     f"Druhy sú {', '.join(DRUHY)} a {BEZNE}.")]


# --- nové zariadenia ------------------------------------------------------------------------------------

class ChybaPonuky(Exception):
    """Zoznam videných zariadení sa nedá prečítať alebo zapísať; text je pre človeka."""


def nacitaj_videne() -> tuple[set | None, set]:
    """Označenia všetkého, čo program už videl (None pri prvom behu), a neznámych vypínačov, o ktorých už povedal."""
    try:
        udaje = json.loads(PONUKA.read_text(encoding="utf-8"))
        zoznamy = [udaje["videne"], udaje.get("nezname", [])]          # starší súbor neznáme vypínače nemá
        if any(not isinstance(z, list) or not all(isinstance(v, str) for v in z) for z in zoznamy):
            raise ValueError("zoznam má iný tvar")
    except FileNotFoundError:
        return None, set()
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ChybaPonuky(f"Zoznam známych zariadení {PONUKA} sa nedá prečítať ({type(e).__name__}).") from None
    return set(zoznamy[0]), set(zoznamy[1])


def zapis_videne(videne: set, nezname: set) -> None:
    """Zapíše naraz: súbor je vždy celý starý alebo celý nový, číta ho len správca."""
    docasny = None
    try:
        fd, docasny = tempfile.mkstemp(prefix=PONUKA.name + ".", dir=PONUKA.parent)       # má práva 600
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"verzia": 1, "videne": sorted(videne), "nezname": sorted(nezname)}, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(docasny, PONUKA)
    except OSError as e:
        if docasny:
            Path(docasny).unlink(missing_ok=True)
        raise ChybaPonuky(f"Zoznam známych zariadení {PONUKA} sa nedá zapísať ({type(e).__name__}).") from None


async def _ponukni(ha, dom: Dom, bezpecne: list, zvysok: set) -> list:
    if not bezpecne:
        return []
    await ha.zavolaj("homeassistant/expose_entity", assistants=["conversation"], entity_ids=bezpecne, should_expose=True)
    ponuka = await _ponuka(ha)
    hotove = [eid for eid in bezpecne if ponuka.get(eid, {}).get("conversation")]
    zvysok.difference_update(hotove)
    z = [zistenie("ponuka", True, f"Hlas pozná nové zariadenia: {dom.mena(hotove)}.")] if hotove else []
    chyba = [eid for eid in bezpecne if eid not in hotove]
    if chyba:
        z.append(zistenie("ponuka", False, f"Home Assistant hlasu neponúkol: {dom.mena(chyba)}.",
                          "Ďalší beh to skúsi znova. Keď to nepomôže, povoľte ich v časti Nastavenia, Hlasoví asistenti."))
    return z


async def _upozorni(ha, dom: Dom, idcka: list, zvysok: set, zname: bool = False) -> list:
    """Každá skupina má vlastné upozornenie, aby nové neprepísalo to, ktoré človek ešte nečítal."""
    if not idcka:
        return []
    zaciatok = ("Hlas už neovláda tieto zariadenia, lebo sú alebo môžu byť citlivé" if zname
                else "Nové zariadenia, ktoré sú alebo môžu byť citlivé, hlasu neponúkam")
    veta = (f"{zaciatok}: {dom.mena(idcka)}; či smie hlas o ne požiadať, rozhodne správca v profile domácnosti a každú "
            "žiadosť potvrdí človek.")
    await _oznam(ha, "stiahnute" if zname else "ponuka", idcka, veta)
    zvysok.difference_update(idcka)
    return [zistenie("stiahnute" if zname else "citlive", True, veta)]


async def _oznam(ha, druh: str, idcka: list, veta: str) -> None:
    odtlacok = hashlib.sha256(" ".join(idcka).encode()).hexdigest()[:12]
    await ha.zavolaj("call_service", domain="persistent_notification", service="create", service_data={
        "notification_id": f"redimo_domov_{druh}_{odtlacok}", "title": "Citlivé zariadenia a hlas", "message": veta})


async def _povedz_nezname(ha, dom: Dom, ponuka: dict, povedane: set, znacky, okrem=frozenset()) -> list:
    """O každom vypínači, pri ktorom nevedno, čo ovláda, sa človek dozvie raz, všetky naraz jednou správou."""
    idcka = sorted(eid for eid in dom.nezname() if not znacky([eid]) & {*povedane, *okrem})
    if not idcka:
        return []
    veta = _vety_o_neznamych(dom, idcka, ponuka)
    await _oznam(ha, "nezname", idcka, veta)
    povedane.update(znacky(idcka))
    return [zistenie("nezname", True, veta)]


async def _od_integracie(ha) -> set:
    """Integrácia si nové zariadenia všíma sama, hneď ako pribudnú, a pýta sa pri nich aj na miestnosť. Tu sa zobudí pre istotu,
    keby udalosť zmeškala. Vráti čísla toho, čo vybavila. Staršia integrácia príkaz nepozná, vtedy všetko ponúkne program."""
    try:
        jej = await ha.zavolaj("redimo_domov/nove")
    except ChybaHa:
        return set()
    if jej["zaradit"] or jej.get("meno"):                  # spustí redimo-domov-zariadenia.path
        with contextlib.suppress(OSError):
            CAKAJU.write_text(f"{len(jej['zaradit'])}\n", encoding="ascii")
    return set(jej["vybavene"])


async def nove(ha, urcene: dict) -> list:
    """Nové bezpečné zariadenia, o ktoré sa nepostarala integrácia, ponúkne a o citlivých a neistých raz povie. Z toho, čo už
    pozná, mení len dve veci: citlivé stiahne, aj keď sa citlivým stalo až premenovaním alebo zmenou skriptu, a neznámy vypínač
    ponúkne, keď sa ukáže, že je bežný."""
    await nove_zariadenia(ha, True)
    jej = await _od_integracie(ha)
    videne, povedane = nacitaj_videne()
    register = {e["entity_id"]: e.get("id") for e in await ha.zavolaj("config/entity_registry/list")}
    stavy = {s["entity_id"] for s in await ha.zavolaj("get_states")}

    def znacky(idcka) -> set:                              # číslo z registra prežije premenovanie entity
        return {z for eid in idcka for z in (eid, register.get(eid)) if z}
    if videne is None:
        videne = znacky({*register, *stavy})
        zapis_videne(videne, povedane)                     # keby správa zlyhala, ďalší beh ju pošle
        udaje = await nacitaj_udaje(ha)
        z = await _povedz_nezname(ha, Dom(*udaje, urcene=urcene), udaje[-1], povedane, znacky)
        if z:
            zapis_videne(videne, povedane)
        return [zistenie("ponuka", True, "Dnešné zariadenia si pamätám a ich ponuku pre hlas nemením. Sledujem nové."), *z]
    # Entita bez stavu je vypnutá alebo sa ešte len pridáva; posúdi sa, keď o nej bude niečo známe.
    nezname = {eid for eid in stavy if not znacky([eid]) & (videne | jej)}
    vsetky = videne | znacky(stavy)
    pred = await _ponuka(ha)
    dom, zakazane, ponuka = await stiahni_citlive(ha, True, urcene)
    nejasne = dom.nezname()
    vyjasnene = {eid for eid in stavy - nejasne if znacky([eid]) & povedane}        # už vieme, čo na ňom je
    povedane -= znacky(vyjasnene)

    def ponuknuta(kde: dict, eid: str) -> bool:
        return any(kde.get(eid, {}).values())
    ostali = sorted(eid for eid in zakazane if ponuknuta(ponuka, eid))
    stiahnute = sorted(eid for eid in zakazane.keys() - nezname if ponuknuta(pred, eid) and not ponuknuta(ponuka, eid))
    # Čo patrí modulu, ponúka modul sám svojimi skriptmi, napríklad pripomienky.
    bezpecne = sorted(eid for eid in (nezname | vyjasnene) - nejasne
                      if not dom.druhy.get(eid) and not eid.partition(".")[2].startswith(JADRO)
                      and (dom.predvolena(eid) or urcene.get(eid) == BEZNE and dom.bezna(eid))
                      and not ponuka.get(eid, {}).get("conversation"))
    citlive = sorted(eid for eid in nezname if dom.druhy.get(eid) and dom.bezna(eid) and not ponuknuta(ponuka, eid))
    # Najprv zápis: keby sa nedal urobiť, každý beh by znova menil, čo si človek medzitým nastavil.
    if vsetky != videne or vyjasnene:
        zapis_videne(vsetky, povedane)
    zapisane = len(povedane)
    zvysok = {*nezname.intersection(ostali), *bezpecne, *citlive}
    z = [zistenie("citlive", False, f"Hlasu ostalo ponúknuté: {dom.mena(ostali)}.",
                  "Ďalší beh to skúsi znova. Keď to nepomôže, spustite krok 08-hlas.")] if ostali else []
    try:
        z += [*await _upozorni(ha, dom, stiahnute, zvysok, zname=True), *await _ponukni(ha, dom, bezpecne, zvysok),
              *await _upozorni(ha, dom, citlive, zvysok), *await _povedz_nezname(ha, dom, ponuka, povedane, znacky, jej)]
    finally:
        if zvysok or len(povedane) != zapisane:            # čo sa nestihlo, skúsi ďalší beh
            zapis_videne(vsetky - znacky(zvysok), povedane)
    return z or [zistenie("ponuka", True, "Medzi novými nie je nič, čo by sa hlasu ponúkalo." if nezname
                          else "Žiadne nové zariadenie nepribudlo.")]


# --- strážca v Home Assistante ----------------------------------------------------------------------------

def nastavenie_strazcu(profil) -> str:
    """Balík s nastavením integrácie. JSON je platný YAML, preto sa v ňom žiadne meno nedá pochopiť inak."""
    hovori = profil.modul("hlas")

    def osoba(o) -> dict:
        return {"id": o.id, "meno": o.meno, "entita": o.pritomnost or "", "vlastnik": o.rola == "vlastnik"}

    udaje = {
        "povolene": sorted(_povolene(profil)),
        "brany_s_ochranou": sorted(profil.brany_s_ochranou),
        "osoby": [osoba(o) for o in profil.potvrdzovatelia()],
        "ludia": [{**osoba(o), "host": o.rola == "host", **({"kalendar": o.kalendar} if o.kalendar else {})}
                  for o in profil.osoby],
        "tlacidla": list(profil.roly_zoznam("potvrdenie.tlacidlo")),
        "zariadenia": profil.urcene_zariadenia(),
        "zavlaha": list(profil.roly_zoznam("zavlaha.okruhy")),
        "miestnosti": {m.oblast_ha: {"id": m.id, "nazov": m.nazov, "satelit": m.satelit,
                                     "hovori": hovori and bool(m.satelit or m.reproduktor)}
                       for m in profil.miestnosti}}
    balik = {"redimo_domov": udaje}
    if hovori and profil.modul("samokontrola"):     # skúša ich každých päť minút a v aktivite domu by nebolo vidno nič iné
        balik["logbook"] = {"exclude": {"entities": [PREPIS[3], HLAS[3]]}}
    return ("# Strážca citlivých zariadení, vznikol z profilu domácnosti. Ručné zmeny sa prepíšu.\n"
            + json.dumps(balik, ensure_ascii=False, indent=2) + "\n")


def zoznam_skriptov(skripty: dict) -> str | None:
    """Balík so zoznamom skriptov pre AI. Je zvlášť, aby zmena modulov nežiadala reštart."""
    return ("# Skripty zapnutých modulov, ktoré smie spúšťať hlas a AI, s odtlačkom obsahu. Ručné zmeny sa prepíšu.\n"
            + json.dumps({"redimo_domov": {"skripty": skripty}}, indent=2, sort_keys=True) + "\n") if skripty else None


async def strazca(ha, menit: bool, profil, zapis) -> list:
    """Nahrá integráciu a jej nastavenie, potom sa jej opýta, či naozaj stráži."""
    kod = {f"{KAM}/{meno}": (INTEGRACIA / meno).read_text(encoding="utf-8") for meno in SUBORY_INTEGRACIE}
    balik = {BALIK: nastavenie_strazcu(profil)}
    if not menit:
        z = await zapis(ha, {**kod, **balik}, False)
    else:
        # Nastavenie pre integráciu, ktorú Home Assistant ešte nepozná, by kontrola odmietla. Preto až po reštarte.
        z = await zapis(ha, kod, True)
        if all(x["ok"] for x in z):
            z += await zapis(ha, balik, True)
    return [*z, *await stav_strazcu(ha, _povolene(profil))] if all(x["ok"] for x in z) else z


STAV_VETY = {
    "zle_tlacidla": "Pozor, týmto sa žiadosť potvrdiť nedá, lebo to nie je tlačidlo skutočného prístroja: {}. V profile zmeňte "
                    "rolu potvrdenie.tlacidlo a spustite krok 08-hlas.",
    "spustace": "Tieto prepínače spúšťajú otváranie, preto ich hlas nedostane: {}.",
    "spustace_neiste": "Pri týchto prepínačoch nevidím, čo všetko spustia, preto ich hlas nedostane: {}."}


def _clenovia(c: dict) -> list:
    """Len upozornenia: po reštarte sa mozog k Home Assistantu pripojí až o chvíľu a práva platia aj bez neho."""
    vety = []
    if c.get("zalozena") and not c["spojeny"]:
        vety.append("Pozor, Home Assistant teraz nie je spojený so službou členov, členov ani domácu skupinu preto zmeniť nejde. "
                    "Ak to trvá dlhšie, na stroji mozog pozrite journalctl -u redimo-domov-clenovia.service.")
    elif c.get("zalozena") and not c["ucet"]:
        vety.append("Pozor, neviem, ktorý účet v Home Assistante patrí zakladateľovi domácnosti, zmeny členov preto nemá kto "
                    "potvrdiť. V profile mu do poľa pritomnost zapíšte jeho osobu z Home Assistanta.")
    elif c.get("zalozena") and not c["potvrdi"]:
        vety.append("Pozor, zakladateľ domácnosti nemá čím potvrdzovať zmeny. Nech sa svojím účtom prihlási do aplikácie Home "
                    "Assistant v telefóne a povolí upozornenia.")
    if c.get("spravcovia_navyse"):
        vety.append(f"Pozor, správcom Home Assistanta je aj ten, kto nie je správcom domácnosti: "
                    f"{', '.join(c['spravcovia_navyse'])}. Obíde tým všetko, čo mu členstvo nedovoľuje.")
    return [zistenie("clenovia", True, " ".join(vety))] if vety else []


async def stav_strazcu(ha, povolene: set) -> list:
    try:
        s = await ha.zavolaj("redimo_domov/stav")
    except ChybaHa:
        return [zistenie("straz", False, "Strážca v Home Assistante nebeží. Citlivé zariadenia chráni len to, že nie sú "
                         "v ponuke pre hlas.", "Spustite krok 08-hlas. Keď to nepomôže, pozrite denník Home Assistanta.")]
    z = [zistenie("straz", s["straz"], "Strážca v Home Assistante overuje každý povel hlasu a AI." if s["straz"]
                  else "Strážca po zmene v Home Assistante neplatí. Citlivé zariadenia stiahol z ponuky pre hlas.",
                  "Aktualizujte Redimo Domov a spustite krok 08-hlas.")]
    if s.get("pocuvanie") is False:
        z.append(zistenie("pocuvanie", False, "Zákaz počúvania bez nového oslovenia sa v Home Assistante nenasadil.",
                          "Do opravy jednotku nenechávajte pri zapnutom televízore, prípadne vypnite jej mikrofón."))
    z += _clenovia(s.get("clenovia") or {})
    if not s["ziadosti"]:
        z.append(zistenie("ziadosti", False, "Žiadosti o potvrdenie človekom v Home Assistante nefungujú.",
                          "Spustite krok 08-hlas. Keď to nepomôže, pozrite denník Home Assistanta."))
    if s["obchadzky"] is None:
        z.append(zistenie("obchadzky", False, "Vlastné automatizácie s vetami sa nepodarilo skontrolovať.",
                          "Pozrite denník Home Assistanta a zopakujte kontrolu."))
    elif s["obchadzky"]:
        z.append(zistenie("obchadzky", True, "Pozor, tieto vlastné vety ovládajú alebo môžu ovládať citlivé zariadenie bez "
                          f"potvrdenia človekom: {', '.join(s['obchadzky'])}. Nič sa na nich nezmenilo, rozhodne správca."))
    for kluc, veta in STAV_VETY.items():
        if s.get(kluc):                                    # starší strážca ich ešte nehlási
            z.append(zistenie(kluc, True, veta.format(", ".join(s[kluc]))))
    if povolene and s["ziadosti"]:
        z.append(zistenie("potvrdenie", True, _kto_potvrdi(s)))
    return z


def _kto_potvrdi(s: dict) -> str:
    kto = [*s["potvrdia"], *(["tlačidlo vnútri"] if s["tlacidlo"] else [])]
    veta = (f"Žiadosti hlasu môže potvrdiť: {', '.join(kto)}." if kto
            else "Pozor, žiadosť hlasu nemá kto potvrdiť, preto sa žiadna neprijme.")
    return veta + (f" Bez prepojeného telefónu: {', '.join(s['nepotvrdia'])}. V Home Assistante treba osobe priradiť účet a "
                   "prihlásiť ním aplikáciu v telefóne." if s["nepotvrdia"] else "")


# --- spustenie ------------------------------------------------------------------------------------------

async def _spoj(profil, token: str, spojenie, praca) -> tuple[int, list]:
    """Spojí sa s bežiacim Home Assistantom, vykoná prácu a chyby povie vetou."""
    try:
        async with spojenie(profil.adresa("ha"), {"token": token}) as ha:
            if (await ha.zavolaj("get_config")).get("state", "RUNNING") != "RUNNING":
                return 3, [zistenie("spojenie", False, "Home Assistant ešte štartuje a nepozná všetky zariadenia.",
                                    "Počkajte niekoľko minút a zopakujte krok.")]
            z = await praca(ha)
    except ChybaPonuky as e:
        return 1, [zistenie("ponuka", False, str(e), "Skontrolujte miesto na disku. Ak je súbor poškodený, premenujte ho; "
                            "dnešné zariadenia sa potom budú brať ako známe.")]
    except ChybaHa as e:
        return 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Spustite kontrolu kroku 04-ha.")]
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        return 3, [zistenie("spojenie", False, f"Home Assistant neodpovedá ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží, a zopakujte krok.")]
    return (0 if all(x["ok"] for x in z) else 1), z


def _povolene(profil) -> set:
    return {d for d in DRUHY if profil.citlive_povolene(d)}


async def priprav(menit: bool, profil, token: str, spojenie=Ha, zapis=None) -> tuple[int, list]:
    zapis = zapis or importlib.import_module("kardea_ha_subory").nastav

    async def praca(ha) -> list:
        # Najprv nové zariadenia, aby medzi čítaním a zmenou žiadne nepribudlo.
        nove = await nove_zariadenia(ha, menit)
        dom, zakazane, ponuka = await stiahni_citlive(ha, menit, profil.urcene_zariadenia())
        return [*zhrnutie(dom, zakazane, ponuka, _povolene(profil)), nove, *await strazca(ha, menit, profil, zapis)]
    return await _spoj(profil, token, spojenie, praca)


async def ponukni_nove(profil, token: str, spojenie=Ha) -> tuple[int, list]:
    return await _spoj(profil, token, spojenie, lambda ha: nove(ha, profil.urcene_zariadenia()))


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("over", "nastav", "nove"):
        print("Použitie: kardea_ha_poistky.py over | nastav | nove", file=sys.stderr)
        return 2
    try:
        profil = kardea_domacnost.nacitaj()
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    except (kardea_domacnost.ChybaProfilu, OSError) as e:
        kod, z = 3, [zistenie("profil", False, f"Chýba profil domácnosti alebo token ({type(e).__name__}).",
                              "Najprv dokončite kroky 04-ha a 06-domacnost.")]
    else:
        kod, z = asyncio.run(ponukni_nove(profil, token) if argv[0] == "nove"
                             else priprav(argv[0] == "nastav", profil, token))
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
