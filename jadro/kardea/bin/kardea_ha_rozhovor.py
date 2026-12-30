#!/usr/bin/env python3
"""Rozhovor s asistentkou a prepis reči v Home Assistante cez bránu modelov domácnosti.

  kardea_ha_rozhovor.py over    nič nenastaví; formulár integrácie si len prečíta a hneď zavrie
  kardea_ha_rozhovor.py nastav  doplní, čo chýba; dá sa opakovať

Jednoduché povely ďalej spracuje priamo Home Assistant. Na bránu idú len vety, ktorým nerozumie. Bez účtu AI
sa rozhovor nepridá. Iný rozhovor, iný prepis ani zadanie, ktoré si upravila domácnosť, program neprepíše.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = niečo chýba, 3 = nedá sa použiť.
Token ani kľúč brány sa nikdy nevypíše.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import string
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_brana_config
import kardea_domacnost
import kardea_vetva
from kardea_ha_povely import PREPIS, RADA, ROZHOVOR, _stroj, mena, nasa, uprav_asistentku
from kardea_ha_priprava import CLOVEK, ETC, ChybaHa, Ha, zistenie

DOMENA, PORT = "litellm", 4000
MODEL, MODEL_PREPIS = "kardea-auto", "kardea-stt"
# Súbor je tu, kým asistentka počúva miestnym prepisom, lebo účet AI práve nejde. Prepína ju strážca hlasu.
NAHRADA = Path("/var/lib/kardea/prepis_miestny")
SABLONA = Path(__file__).resolve().parents[1] / "data" / "zadanie_rozhovor.txt.tpl"
POKUSY, PAUZA = 30, 2                                      # integrácia sa po každej zmene načíta znova
OVLADANIE = 1                                              # ConversationEntityFeature.CONTROL
ROZHRANIE = "assist"                                       # jediné, ktoré sa drží ponuky pre hlas
RADA_BRANA = "Spustite krok 05-ucty a potom krok 08-hlas."
DOVODY = {
    "invalid_auth": "Home Assistant má starý kľúč brány modelov.",
    "cannot_connect": "Home Assistant sa k bráne modelov nedostane.",
    "entry_not_loaded": "Spojenie Home Assistanta s bránou modelov nefunguje.",
}
OSLOVOVANIE = {"vykanie": "Ľuďom vykaj.", "tykanie": "Ľuďom tykaj."}


class HaNastavenia(Ha):
    """K WebSocketu pridá HTTP volania, ktorými Home Assistant pridáva integrácie."""

    async def http(self, cesta: str, data: dict | None = None, metoda: str = "POST") -> dict:
        def posli():
            ziadost = urllib.request.Request(
                f"http://{self.adresa}/api/config/config_entries/{cesta}",
                json.dumps(data or {}).encode() if metoda == "POST" else None,
                {"Authorization": "Bearer " + self._tajomstva["token"], "Content-Type": "application/json"}, method=metoda)
            try:
                with urllib.request.urlopen(ziadost, timeout=90) as odpoved:
                    return json.load(odpoved)
            except urllib.error.HTTPError as e:
                # Odpoveď môže zopakovať, čo sme poslali, preto ide cez čistenie tajomstiev celá.
                text = self.bez_tajomstiev(e.read().decode("utf-8", "replace"))
                raise ChybaHa(f"HTTP {e.code} {text}") from None
        return await asyncio.to_thread(posli)


# --- zadanie pre model -------------------------------------------------------------------------

def _cisty(text: str) -> str:
    """Home Assistant číta zadanie ako šablónu, zátvorky z mena by ju pokazili."""
    return " ".join(re.sub(r"[{}]", " ", text).split())


def _odtlacok(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def zadanie(profil, sablona: str) -> str:
    """Prvý riadok je poznámka s odtlačkom zvyšku: podľa nej sa pozná zadanie, ktoré človek nemenil."""
    meno = profil.asistentka.meno
    if kardea_domacnost.chyba_mena_v_dome(profil, meno):
        meno = kardea_domacnost.PREDVOLENE_MENO
    text = string.Template(sablona).substitute(
        meno=meno, domacnost=_cisty(profil.nazov),
        oslovovanie=OSLOVOVANIE[profil.asistentka.oslovovanie],
        ludia=", ".join(_cisty(o.oslovenie) for o in profil.osoby)).strip()
    return "{# redimo-domov " + _odtlacok(text) + " #}\n" + text


def nemenene(text: str | None) -> bool:
    m = re.fullmatch(r"\{# redimo-domov ([0-9a-f]{16}) #\}\n(.*)", text or "", re.S)
    return bool(m) and _odtlacok(m[2]) == m[1]


def ponuka(nastavenie: dict) -> set:
    """Modely, za ktorými je účet domácnosti; pevná odpoveď bez účtu sa neráta."""
    return {m["model_name"] for m in nastavenie["model_list"] if "mock_response" not in m["litellm_params"]}


# --- formuláre integrácie ------------------------------------------------------------------------

async def _zaznamy(ha) -> list:
    return await ha.zavolaj("config_entries/get", domain=DOMENA)


async def _otvor(ha, zaznam: str, druh: str, polozka: str | None = None, pokusy: int = POKUSY) -> dict:
    """Otvorí formulár podpoložky. Po zmene sa integrácia chvíľu načítava, vtedy to skúsi znova."""
    data = {"handler": [zaznam, druh], **({"subentry_id": polozka} if polozka else {})}
    for i in range(pokusy):
        if i:
            await asyncio.sleep(PAUZA)
        odpoved = await ha.http("subentries/flow", data)
        if odpoved.get("reason") != "entry_not_loaded":
            break
    return odpoved


async def _otvor_formular(ha, *co) -> dict:
    odpoved = await _otvor(ha, *co)
    if odpoved["type"] != "form":
        raise ChybaHa(DOVODY.get(odpoved.get("reason"), "nastavenie rozhovoru sa nedá otvoriť").rstrip("."))
    return odpoved


async def _zavri(ha, cesta: str, formular: dict) -> None:
    await ha.http(f"{cesta}/{formular['flow_id']}", metoda="DELETE")


async def _hodnoty(ha, zaznam: str, druh: str, polozka: str, pokusy: int = POKUSY) -> dict:
    """Dnešné voľby podpoložky. Home Assistant ich ukáže len vo formulári na úpravu."""
    formular = await _otvor_formular(ha, zaznam, druh, polozka, pokusy)
    await _zavri(ha, "subentries/flow", formular)
    volby = {p["name"]: p.get("default", (p.get("description") or {}).get("suggested_value"))
             for p in formular["data_schema"]}
    return {k: v for k, v in volby.items() if v is not None}


async def _odosli(ha, formular: dict, volby: dict, cakam: str) -> None:
    odpoved = await ha.http(f"subentries/flow/{formular['flow_id']}", volby)
    if cakam not in (odpoved["type"], odpoved.get("reason")):
        raise ChybaHa("Home Assistant nastavenie rozhovoru neprijal")


# --- spojenie s bránou ---------------------------------------------------------------------------

async def _skus(ha, zaznam: str, pokusy: int = 1) -> str | None:
    """None, keď sa Home Assistant na bránu dostane a kľúč platí, inak dôvod."""
    odpoved = await _otvor(ha, zaznam, "conversation", pokusy=pokusy)
    if odpoved["type"] != "form":
        return odpoved.get("reason") or "unknown"
    await _zavri(ha, "subentries/flow", odpoved)
    return None


async def _pridaj(ha, adresa: str, kluc: str) -> tuple[str | None, str | None]:
    formular = await ha.http("flow", {"handler": DOMENA})
    odpoved = await ha.http(f"flow/{formular['flow_id']}", {"url": f"http://{adresa}:{PORT}", "api_key": kluc})
    if odpoved["type"] == "create_entry":
        return odpoved["result"]["entry_id"], None
    if odpoved["type"] == "form":
        await _zavri(ha, "flow", odpoved)
        return None, (odpoved.get("errors") or {}).get("base") or "unknown"
    return None, odpoved.get("reason") or "unknown"


async def _oprav(ha, zaznam: str, kluc: str) -> None:
    """Načíta integráciu znova. Keď kľúč neplatí, Home Assistant si vypýta nový a dostane ten z trezora."""
    async def ziadost():
        return next((f["flow_id"] for f in await ha.zavolaj("config_entries/flow/progress")
                     if f["handler"] == DOMENA and f["context"].get("source") == "reauth"
                     and f["context"].get("entry_id") == zaznam), None)

    async def stav():
        return next((z["state"] for z in await _zaznamy(ha) if z["entry_id"] == zaznam), None)
    tok = await ziadost()
    if tok is None:
        await ha.http(f"entry/{zaznam}/reload")
        for _ in range(POKUSY):
            tok = await ziadost()
            if tok or await stav() != "setup_error":           # pri neplatnom kľúči príde žiadosť o chvíľu
                break
            await asyncio.sleep(PAUZA)
    if tok is None:
        return
    odpoved = await ha.http(f"flow/{tok}", {"api_key": kluc})
    if odpoved.get("reason") != "reauth_successful":           # formulár ostane otvorený, žiadosť trvá
        raise ChybaHa("brána modelov neprijala kľúč z trezora")


def _bez_spojenia(co: str, dovod: str) -> dict:
    return zistenie(co, False, DOVODY.get(dovod, "Spojenie s bránou modelov sa nepodarilo."), RADA_BRANA)


async def spojenie_s_branou(ha, menit: bool, adresa: str, kluc: str) -> tuple[str | None, dict]:
    """Integrácia LiteLLM s adresou brány. Home Assistant ju pomenuje podľa adresy, inde adresu neukáže."""
    zaznam = next((z["entry_id"] for z in await _zaznamy(ha) if z["title"].lower() == adresa.lower()), None)
    if zaznam is None and not menit:
        return None, zistenie("brana", False, "Home Assistant ešte nie je spojený s bránou modelov.", RADA)
    if zaznam is None:
        zaznam, dovod = await _pridaj(ha, adresa, kluc)
    else:
        dovod = await _skus(ha, zaznam)
        if dovod and menit:
            await _oprav(ha, zaznam, kluc)
            dovod = await _skus(ha, zaznam, POKUSY)
    if dovod == "already_configured":
        return None, zistenie("brana", False, "Spojenie s bránou modelov má v Home Assistante zmenený názov.",
                              f"V Nastavenia, Zariadenia a služby, LiteLLM mu vráťte názov {adresa} a zopakujte krok.", CLOVEK)
    if dovod:
        return None, _bez_spojenia("brana", dovod)
    return zaznam, zistenie("brana", True, "Home Assistant je spojený s bránou modelov.")


# --- podpoložky: rozhovor a prepis -----------------------------------------------------------------

async def _polozky(ha, zaznam: str, druh: str) -> list:
    return [p for p in await ha.zavolaj("config_entries/subentries/list", entry_id=zaznam) if p["subentry_type"] == druh]


async def _entity(ha) -> dict:
    """Podpoložka -> entita, ktorú z nej urobil Home Assistant."""
    return {e["config_subentry_id"]: e["entity_id"] for e in await ha.zavolaj("config/entity_registry/list")
            if e["platform"] == DOMENA and e.get("config_subentry_id")}


async def _cakaj_na_entitu(ha, polozka: str) -> str | None:
    for i in range(POKUSY):
        if i:
            await asyncio.sleep(PAUZA)
        entita = (await _entity(ha)).get(polozka)
        if entita:
            return entita
    return None


async def _premenuj(ha, zaznam: str, polozka: str, meno: str) -> None:
    """Formulár pomenuje rozhovor podľa modelu, človek má vidieť meno asistentky."""
    await ha.zavolaj("config_entries/subentries/update", entry_id=zaznam, subentry_id=polozka, title=meno)


async def _nas_rozhovor(ha, zaznam: str) -> tuple[dict | None, dict]:
    """Naša podpoložka rozhovoru a jej voľby. S názvom modelu je naša, len keď má naše zadanie:
    taká ostane po prerušenom nastavení."""
    nase = [*mena(), MODEL]
    polozky = [p for p in await _polozky(ha, zaznam, "conversation") if p["title"] in nase]
    for polozka in sorted(polozky, key=lambda p: nase.index(p["title"])):
        volby = await _hodnoty(ha, zaznam, "conversation", polozka["subentry_id"])
        if polozka["title"] != MODEL or nemenene(volby.get("prompt")):
            return polozka, volby
    return None, {}


async def _uprav_zadanie(ha, zaznam: str, polozka: str, volby: dict, text: str, meno: str) -> None:
    """Zmení len zadanie. Formulár vždy ponúka ovládanie, aj keď ho človek vypol, skutočnosť ukáže entita."""
    entita = await _cakaj_na_entitu(ha, polozka)
    stav = next((s for s in await ha.zavolaj("get_states") if s["entity_id"] == entita), None)
    if stav is None:
        raise ChybaHa("rozhovor s asistentkou sa ešte nenačítal")
    ovlada = stav["attributes"].get("supported_features", 0) & OVLADANIE
    formular = await _otvor_formular(ha, zaznam, "conversation", polozka)
    await _odosli(ha, formular, {**volby, "prompt": text, "llm_hass_api": volby.get("llm_hass_api", []) if ovlada else []},
                  "reconfigure_successful")
    await _premenuj(ha, zaznam, polozka, meno)


async def rozhovor(ha, menit: bool, zaznam: str, text: str, meno: str) -> tuple[str | None, dict]:
    polozka, volby = await _nas_rozhovor(ha, zaznam)
    if polozka is None and menit:
        formular = await _otvor_formular(ha, zaznam, "conversation")
        await _odosli(ha, formular, {"model": MODEL, "prompt": text, "llm_hass_api": ["assist"]}, "create_entry")
        polozka, volby = await _nas_rozhovor(ha, zaznam)
    if polozka is None:
        return None, zistenie("rozhovor", False, "Rozhovor s asistentkou ešte nie je pridaný.", RADA)
    dnes = volby.get("prompt")
    vlastne = not nemenene(dnes)
    hotovo = polozka["title"] == meno and (vlastne or dnes == text)
    if not hotovo and menit:
        if not vlastne and dnes != text:
            await _uprav_zadanie(ha, zaznam, polozka["subentry_id"], volby, text, meno)
        else:
            await _premenuj(ha, zaznam, polozka["subentry_id"], meno)
        hotovo = True
    entita = await _cakaj_na_entitu(ha, polozka["subentry_id"]) if menit else (await _entity(ha)).get(polozka["subentry_id"])
    if not hotovo or not entita:
        return entita, zistenie("rozhovor", False, "Rozhovor s asistentkou nie je celý nastavený.", RADA)
    return entita, zistenie("rozhovor", True, "Rozhovor s asistentkou je pridaný"
                            + (", jeho zadanie si upravila domácnosť." if vlastne else "."))


async def rozhranie(ha, menit: bool, entita: str) -> dict:
    """Rozhranie `homeassistant` dá modelu všetky služby aj zariadenia, ktoré hlas nemá v ponuke.

    Program ho len ohlási, rozhodnutie je na človeku. Do rozhovoru inej integrácie nevidí a povie to.
    """
    e = next((e for e in await ha.zavolaj("config/entity_registry/list") if e["entity_id"] == entita), {})
    volby = None
    if e.get("platform") == DOMENA and e.get("config_subentry_id"):
        try:
            volby = await _hodnoty(ha, e["config_entry_id"], "conversation", e["config_subentry_id"], POKUSY if menit else 1)
        except ChybaHa:
            pass                                               # brána, ktorú si vybrala domácnosť, práve nejde
    if volby is None:
        return zistenie("rozhranie", True, "Či rozhovor ovláda len zariadenia ponúknuté hlasu, sa odtiaľto nedá overiť. "
                        "V jeho nastavení má byť na ovládanie vybraný len Assist.")
    ok = set(volby.get("llm_hass_api", [])) <= {ROZHRANIE}
    return zistenie("rozhranie", ok, "Rozhovor ovláda najviac to, čo je ponúknuté hlasu." if ok
                    else "Rozhovor má povolené aj iné rozhranie než Assist, a tak môže ovládať aj zariadenia, "
                         "ktoré hlasu ponúknuté nie sú, napríklad zámok.",
                    "V Home Assistante otvorte Nastavenia, Zariadenia a služby, LiteLLM. V nastavení rozhovoru nechajte na "
                    "ovládanie Home Assistanta vybraný len Assist. Program to sám nemení, rozhodnutie je na vás.", CLOVEK)


async def prepis(ha, menit: bool, zaznam: str) -> tuple[str | None, dict]:
    async def nasa():
        return next((p["subentry_id"] for p in await _polozky(ha, zaznam, "stt") if p["title"] == MODEL_PREPIS), None)
    polozka = await nasa()
    if polozka is None and menit:
        formular = await _otvor_formular(ha, zaznam, "stt")
        await _odosli(ha, formular, {"model": MODEL_PREPIS, "custom_prompt_keywords": False}, "create_entry")
        polozka = await nasa()
    entita = None
    if polozka:
        entita = await _cakaj_na_entitu(ha, polozka) if menit else (await _entity(ha)).get(polozka)
    return entita, zistenie("prepis", entita, "Prepis reči cez účet domácnosti je pridaný." if entita
                            else "Prepis reči cez účet domácnosti ešte nie je pridaný.", RADA)


# --- asistentka ------------------------------------------------------------------------------------

async def _asistentka(ha) -> dict | None:
    return nasa((await ha.zavolaj("assist_pipeline/pipeline/list"))["pipelines"])


async def _nase_entity(ha, adresa: str) -> set:
    """Rozhovor a prepis, ktoré pridal tento program, aj spred zmeny adresy brány.

    Spojenie s inou adresou, ktoré funguje, patrí domácnosti.
    """
    entity, nase = await _entity(ha), set()
    for zaznam in await _zaznamy(ha):
        if zaznam["title"].lower() != adresa.lower() and zaznam["state"] == "loaded":
            continue
        for druh, nazvy in (("conversation", mena()), ("stt", [MODEL_PREPIS])):
            nase |= {entity.get(p["subentry_id"]) for p in await _polozky(ha, zaznam["entry_id"], druh) if p["title"] in nazvy}
    return nase - {None}


async def _jazyk_prepisu(ha, menit: bool, entita: str) -> str | None:
    for i in range(POKUSY if menit else 1):
        if i:
            await asyncio.sleep(PAUZA)
        _, jazyk = await _stroj(ha, "stt", entita)
        if jazyk:
            return jazyk
    return None


async def _nastav_asistentku(ha, menit: bool, je: dict, chcem: dict) -> dict:
    zmena = {k: v for k, v in chcem.items() if je.get(k) != v}
    if zmena and menit:
        await uprav_asistentku(ha, je, **zmena)
        je = await _asistentka(ha) or {}
        zmena = {k: v for k, v in chcem.items() if je.get(k) != v}
    return zistenie("asistentka", not zmena, "Asistentka má správny rozhovor aj prepis." if not zmena
                    else "Asistentka ešte nemá nastavený správny rozhovor alebo prepis.", RADA)


async def nastavenie(ha, menit: bool, adresa: str, kluc: str, text: str, modely: set, meno: str) -> list:
    """`modely` sú tie, ktoré smie domácnosť použiť; bez účtu AI je množina prázdna."""
    je = await _asistentka(ha)
    if je is None:
        return [zistenie("asistentka", False, "V Home Assistante chýba slovenská asistentka.", RADA)]
    nase = await _nase_entity(ha, adresa)
    nas_rozhovor, nas_prepis = je["conversation_engine"] in nase, je["stt_engine"] in nase
    vlastny_rozhovor = not nas_rozhovor and je["conversation_engine"] != ROZHOVOR
    vlastny_prepis = not nas_prepis and je["stt_engine"] not in (None, PREPIS[3])
    chce_rozhovor = MODEL in modely and not vlastny_rozhovor
    chce_prepis = MODEL_PREPIS in modely and not vlastny_prepis and not NAHRADA.exists()
    z, chcem, zaznam = [], {}, None
    if MODEL not in modely:
        z.append(zistenie("rozhovor", True, "Rozhovor je vypnutý, domácnosť nemá účet AI. Povely fungujú aj bez neho."))
    if vlastny_rozhovor:
        z.append(zistenie("rozhovor", True, "Asistentka používa rozhovor, ktorý si vybrala domácnosť."))
    if vlastny_prepis:
        z.append(zistenie("prepis", True, "Asistentka používa prepis reči, ktorý si vybrala domácnosť."))
    if chce_rozhovor or chce_prepis:
        zaznam, stav = await spojenie_s_branou(ha, menit, adresa, kluc)
        z.append(stav)
        if zaznam is None:
            return z                                  # asistentka ostáva, ako je, povely fungujú ďalej
    if chce_rozhovor:
        entita, stav = await rozhovor(ha, menit, zaznam, text, meno)
        z.append(stav)
        if entita:
            chcem.update(conversation_engine=entita, prefer_local_intents=True)
    elif nas_rozhovor:
        chcem["conversation_engine"] = ROZHOVOR
    if chce_prepis:
        entita, stav = await prepis(ha, menit, zaznam)
        jazyk = await _jazyk_prepisu(ha, menit, entita) if entita else None
        if entita and not jazyk:
            stav = zistenie("prepis", False, "Prepis reči cez účet domácnosti ešte nie je pripravený.", RADA)
        z.append(stav)
        if jazyk:
            chcem.update(stt_engine=entita, stt_language=jazyk)
    elif nas_prepis:
        miestny, jazyk = await _stroj(ha, "stt", PREPIS[3])
        chcem.update(stt_engine=miestny, stt_language=jazyk)
    vybrany = chcem.get("conversation_engine", je["conversation_engine"])
    if vybrany != ROZHOVOR:
        z.append(await rozhranie(ha, menit, vybrany))
    z.append(await _nastav_asistentku(ha, menit, je, chcem))
    # Po zmene sa integrácia načítava znova. Kontrola, ktorá príde hneď po nastavení, ju má nájsť hotovú.
    dovod = await _skus(ha, zaznam, POKUSY) if menit and zaznam else None
    return [*z, _bez_spojenia("po-zmene", dovod)] if dovod else z


async def priprav(menit: bool, profil, token: str, kluc: str, modely: set, text: str, spojenie=HaNastavenia) -> tuple[int, list]:
    tajomstva = {m: h for m, h in (("token", token), ("brana", kluc)) if h}
    # Zvuk povelov odíde z domu, len keď to človek povolil. Bez odpovede prepisuje dom sám, aj po aktualizácii.
    doma = MODEL_PREPIS in modely and profil.modul("hlas") and not profil.suhlas("prepis_uctom")
    if doma or not profil.modul("hlas"):
        modely = modely - {MODEL_PREPIS}
    try:
        async with spojenie(profil.adresa("ha"), tajomstva) as ha:
            z = await nastavenie(ha, menit, profil.adresa("mozog"), kluc, text, modely, profil.asistentka.meno)
        if doma and not any(x["id"] == "prepis" for x in z):
            z.append(zistenie("prepis", True, "Reč prepisuje dom sám, zvuk povelov ostáva doma. Účet AI rozumie spoľahlivejšie, "
                              "povolíte ho príkazom bin/domov suhlas prepis_uctom ano."))
    except ChybaHa as e:
        return 3, [zistenie("spojenie", False, f"Rozhovor sa nedá nastaviť: {e}.", RADA_BRANA)]
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        return 3, [zistenie("spojenie", False, f"Home Assistant neodpovedá ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží, a zopakujte krok.")]
    return (0 if all(x["ok"] for x in z) else 1), z


def _podklady() -> tuple:
    """Profil, token, kľúč brány, modely a zadanie; čo chýba, povie zistenie."""
    try:
        profil = kardea_domacnost.nacitaj()
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
        if not token:
            raise ValueError("prázdny token")
    except (OSError, ValueError) as e:                      # ChybaProfilu je tiež ValueError
        return None, zistenie("profil", False, f"Chýba profil domácnosti alebo token ({type(e).__name__}).",
                              "Najprv dokončite kroky 04-ha a 06-domacnost.")
    try:
        modely = ponuka(json.loads(Path(kardea_brana_config.CIEL).read_text(encoding="utf-8")))
        kluc = (ETC / "litellm_key").read_text(encoding="utf-8").strip() if modely else ""
        if modely and not kluc:
            raise ValueError("prázdny kľúč")
    except (OSError, ValueError, KeyError, TypeError) as e:
        return None, zistenie("brana", False, f"Chýba nastavenie alebo kľúč brány modelov ({type(e).__name__}).",
                              "Najprv dokončite krok 05-ucty.")
    try:
        text = zadanie(profil, kardea_vetva.zadanie(SABLONA.read_text(encoding="utf-8")))
    except kardea_vetva.ChybaVetvy as e:
        return None, zistenie("zadanie", False, str(e), "Vráťte sa na hlavnú verziu: bin/domov vetva hlavna.")
    except (OSError, ValueError, KeyError) as e:
        return None, zistenie("zadanie", False, f"Zadanie pre asistentku sa nedá prečítať ({type(e).__name__}).", RADA)
    return (profil, token, kluc, modely, text), None


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("over", "nastav"):
        print("Použitie: kardea_ha_rozhovor.py over | nastav", file=sys.stderr)
        return 2
    podklady, chyba = _podklady()
    kod, z = (3, [chyba]) if chyba else asyncio.run(priprav(argv[0] == "nastav", *podklady))
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
