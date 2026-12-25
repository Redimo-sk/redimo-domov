#!/usr/bin/env python3
"""Zapnutá vetva na stroji mozog: čo z nej platí, vyplnenie jej šablón a povely, ktoré idú len cez strážcu.

Vetva je vydanie cudzej skupiny domácností (docs/SIET.md, Vetvy a hlavná aktualizácia). Neprinesie žiadny program, len
predpisy, vety a zadanie rozhovoru. Hlavná verzia ostáva na mieste a vetva leží vedľa nej vo vlastnom priestore:

  /var/lib/redimo-vetva/zapnuta/    vetva.json, jej súbory (jadro/…) a hlavna.json: nastavenie, aké bolo pred ňou
  /var/lib/redimo-vetva/vratit.json nastavenie, ktoré ešte treba po návrate vrátiť
  /var/lib/redimo-vetva/odlozene/   priestor vetiev, ktoré už nebežia

Priestor zapisuje bin/domov vetva z počítača. Kto ho odloží, vetvu tým vypol. Program základu z neho len číta.

V rovnakom oddelenom procese ako vetva sa vypĺňajú aj úpravy modulov a doplnky od agenta. Aj tie mohol napísať niekto cudzí.
"""
from __future__ import annotations

import contextlib
import json
import re
import signal
import subprocess
import sys
import tempfile
import threading
import unicodedata
from pathlib import Path

import jinja2
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_ha_poistky  # noqa: F401 - pripraví cestu k triedeniu
from triedenie import REC_VETVY, ZAPINANIE, _hodnoty, povel_vetvy

PRIESTOR = Path("/var/lib/redimo-vetva")
CAS, NAJVIAC = 90, 1024 * 1024                # sekundy a bajty na jeden modul
# Šablóna z vetvy, úpravy alebo doplnku od agenta je cudzí kód. Beží ako dočasný používateľ bez siete, bez práv a bez výhľadu na
# trezor, databázu a profil.
# RestrictAddressFamilies je naschvál prázdne: cez systemd-run to znamená žiadnu zásuvku. Slovo none pozná len súbor jednotky,
# tu by ho systemd odmietol a šablóny by sa nevyplnili nikdy (overené na systemd 255, zdrojový kód 257 robí to isté).
ODDELENE = ["systemd-run", "--quiet", "--pipe", "--wait", "--collect", "--service-type=exec", *(f"--property={v}" for v in (
    "DynamicUser=yes", "User=redimo-vetva", "PrivateNetwork=yes", "NoNewPrivileges=yes", "CapabilityBoundingSet=",
    "ProtectSystem=strict", "ProtectHome=yes", "ProtectProc=invisible", "ProtectKernelTunables=yes", "ProtectKernelModules=yes",
    "ProtectControlGroups=yes", "RestrictNamespaces=yes", "RestrictSUIDSGID=yes", "LockPersonality=yes", "PrivateTmp=yes",
    "PrivateDevices=yes", "RestrictAddressFamilies=", "MemoryMax=256M", "MemorySwapMax=0", "TasksMax=8", "UMask=0077",
    f"RuntimeMaxSec={CAS - 30}", "LimitCORE=0",
    "InaccessiblePaths=-/etc/kardea -/etc/kardea-trezor -/run/kardea -/run/mysqld -/run/dbus -/var/lib/kardea -/var/lib/mysql "
    "-/opt/redimo-siet"))]


def cisty(text, najviac: int = 500) -> str:
    """Cudzí text pre obrazovku správcu: bez znakov, ktoré by jeho terminál vykonal, a s rozumnou dĺžkou."""
    return "".join(c if c.isprintable() else " " for c in str(text))[:najviac]


class ChybaVetvy(Exception):
    """Vetva sa nedá použiť; text je pre človeka."""

    def __init__(self, text: str):
        super().__init__(cisty(text))


def zapnuta() -> dict | None:
    """Zápis o zapnutej vetve, alebo None. Poškodený je chyba: dom by inak nevedel, čo v ňom platí."""
    if not (PRIESTOR / "zapnuta").is_dir():
        return None
    try:
        v = json.loads((PRIESTOR / "zapnuta" / "vetva.json").read_text(encoding="utf-8"))
        if isinstance(v["nazov"], str) and all(re.fullmatch(r"[a-z0-9_-]+", m) for m in v["moduly"]):
            return v
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise ChybaVetvy("Zápis o zapnutej vetve je poškodený. Vráťte sa na hlavnú verziu: bin/domov vetva hlavna.")


def subory() -> Path:
    return PRIESTOR / "zapnuta" / "jadro"


# --- šablóny ------------------------------------------------------------------------------------------------

def _oddelene(prikaz: list, vstup: bytes) -> tuple:
    """(kód, výstup, chyba). Výstup má strop, inak by cudzia šablóna vedela zaplniť pamäť procesu s právami správcu."""
    with tempfile.TemporaryFile() as f, tempfile.TemporaryFile() as chyby:
        f.write(vstup)
        f.seek(0)
        p = subprocess.Popen([*ODDELENE, *prikaz], stdin=f, stdout=subprocess.PIPE, stderr=chyby)
        stopky = threading.Timer(CAS, p.kill)
        stopky.start()
        try:
            von = p.stdout.read(NAJVIAC + 1)
            if len(von) > NAJVIAC:
                p.kill()
            kod = p.wait()
            chyby.seek(0)
            return kod, von, chyby.read(4096).decode("utf-8", "replace")
        finally:
            stopky.cancel()
            p.stdout.close()


def spusti(program: str, *co, vstup: bytes = b"") -> tuple:
    """(kód, výstup, chyba) programu v oddelenom procese."""
    return _oddelene(["/usr/bin/python3" if ODDELENE else sys.executable, "-I", program, *co], vstup)


def vypln(program: str, modul, profil, nasadene, hlas=None) -> dict:
    """Texty modulu z vetvy, z úpravy alebo od agenta. Vyplní ich `program` v oddelenom procese, späť príde len JSON a berie sa
    ako cudzí údaj."""
    priecinok = Path(profil.cesta)
    vstup = {"id": modul.id, "modul": str(modul.cesta), "programy": str(modul.programy), "nasadene": sorted(nasadene),
             "hlas": vars(hlas) if hlas else {},
             "profil": {c.relative_to(priecinok).as_posix(): c.read_text(encoding="utf-8")
                        for c in (*priecinok.glob("*.json"), *priecinok.glob("moduly/*.json"))}}
    try:
        kod, text, chyba = spusti(program, "sablony", vstup=json.dumps(vstup).encode())
        if len(text) > NAJVIAC:
            raise ChybaVetvy("šablóny vyrobili priveľa textu")
        if kod:
            riadky = chyba.strip().splitlines()
            raise ChybaVetvy(f"šablóny sa nepodarilo vyplniť ({riadky[-1] if riadky else 'bez výpisu'})")
        von = json.loads(text)
        if set(von) != {"balicek", "vety"} or not isinstance(von["balicek"], str) or not isinstance(von["vety"], str | None):
            raise ValueError
        return von
    except (OSError, ValueError, TypeError, RecursionError) as e:
        raise ChybaVetvy(f"šablóny sa nepodarilo vyplniť ({type(e).__name__})") from None


def bez_odkazov(text: str) -> str:
    """Odkaz v YAML (&, *) by sa pri spracovaní vedel rozrásť na gigabajty."""
    try:
        if any(isinstance(u, yaml.AliasEvent) for u in yaml.parse(text, Loader=yaml.SafeLoader)):
            raise ChybaVetvy("YAML nesmie mať odkazy (& a *)")
    except (yaml.YAMLError, RecursionError) as e:
        raise ChybaVetvy(f"YAML sa nedá prečítať ({type(e).__name__})") from None
    return text


# --- povely len cez strážcu -----------------------------------------------------------------------------------

STRAZCA = "redimo_domov.vetva"
# Časti balíka a ich polia. Čo tu nie je, vetva použiť nesmie: iná časť vie siahnuť na zariadenie alebo na sieť bez strážcu.
POLIA = {
    "script": {"alias", "description", "icon", "mode", "max", "max_exceeded", "fields", "variables", "sequence"},
    "automation": {"id", "alias", "description", "mode", "max", "max_exceeded", "triggers", "conditions", "actions", "variables",
                   "trigger_variables", "initial_state"},
    "intent_script": {"description", "mode", "speech", "reprompt", "action", "async_action"},
    "template": {"triggers", "conditions", "variables", "sensor", "binary_sensor"}}
# Podľa druhu snímača si moduly domu samy vyberajú, čomu veria: voda, dym, okno, pohyb, batéria, teplota. Vymyslený snímač by spustil
# poplach, zatvoril vodu alebo zamlčal otvorené okno. Vlastný snímač preto smie mať len druh, podľa ktorého sa dom nerozhoduje.
DRUHY_SNIMACA = {"date", "duration", "energy", "monetary", "power", "timestamp"}
SNIMAC = {"name", "unique_id", "default_entity_id", "icon", "state", "attributes", "availability", "device_class",
          "unit_of_measurement", "state_class", "delay_on", "delay_off", "auto_off"}
POMOCNICI = {"input_boolean", "input_button", "input_datetime", "input_number", "input_select", "input_text", "counter", "timer",
             "schedule"}
SPUSTACE = {"state", "numeric_state", "time", "time_pattern", "sun", "template", "event", "homeassistant", "calendar", "zone"}
# Udalosť s volaním služby nesie aj kód od alarmu, preto vetva počúva len udalosti modulov.
UDALOSTI = re.compile(r"redimo_domov_[a-z0-9_]+|automation_reloaded|timer\.(?:started|finished|cancelled)")
# Krok a polia, ktoré smie mať navyše. Krok má práve jeden druh, inak by Home Assistant mohol vykonať iný, než sa skontroloval.
SPOLOCNE = {"alias", "enabled", "continue_on_error"}
KROKY = {
    "action": {"target", "data", "response_variable", "metadata"}, "event": {"event_data"}, "delay": set(), "variables": set(),
    "wait_template": {"timeout", "continue_on_timeout"}, "wait_for_trigger": {"timeout", "continue_on_timeout"},
    "stop": {"error", "response_variable"}, "if": {"then", "else"}, "choose": {"default"}, "repeat": set(), "parallel": set(),
    "sequence": set(), "condition": None, "and": set(), "or": set(), "not": set()}
OPAKOVANIE = {"count", "while", "until", "for_each", "sequence"}
INY_POVEL = {"service", "service_template", "scene", "device_id", "device"}     # starší zápis povelu a krok z editora zariadení


def _chyba(co: str):
    raise ChybaVetvy(co)


def _polia(x, dovolene: set, kde: str) -> dict:
    if not isinstance(x, dict):
        _chyba(f"{kde} má zlý tvar")
    if navyse := sorted(set(map(str, x)) - dovolene):
        _chyba(f"{kde}: pole {navyse[0]} vetva použiť nesmie")
    return x


class _Modul:
    def __init__(self, id: str, balik: dict):
        self.id, self.skripty = id, {f"script.{m}" for m in balik.get("script", {})}

    def casti(self, balik: dict) -> dict:
        von = {}
        for cast, obsah in balik.items():
            if cast in POMOCNICI:
                von[cast] = obsah
            elif cast == "script":
                von[cast] = {meno: self._s_krokmi(_polia(x, POLIA[cast], f"skript {meno}"), "sequence")
                             for meno, x in obsah.items()}
            elif cast == "intent_script":
                von[cast] = {meno: self._odpoved(_polia(x, POLIA[cast], f"{cast} {meno}")) for meno, x in obsah.items()}
            elif cast == "automation":
                von[cast] = [self._automatizacia(_polia(x, POLIA[cast], "automation")) for x in obsah]
            elif cast == "template":
                von[cast] = [self._template(_polia(x, POLIA[cast], "template"))
                             for x in (obsah if isinstance(obsah, list) else [obsah])]
            else:
                _chyba(f"časť {cast} vetva použiť nesmie")
        return von

    def _s_krokmi(self, x: dict, pole: str) -> dict:
        return {**x, **({pole: self.kroky(x[pole])} if pole in x else {})}

    def _odpoved(self, x: dict) -> dict:
        for pole in ("speech", "reprompt"):
            if pole in x:
                x = {**x, pole: {**_polia(x[pole], {"type", "text"}, pole), "text": bez_adresy(x[pole]["text"])}}
        return self._s_krokmi(x, "action")

    def _automatizacia(self, x: dict) -> dict:
        self._spustace(x.get("triggers"))
        return self._s_krokmi(x, "actions")

    def _template(self, x: dict) -> dict:
        self._spustace(x.get("triggers", []))
        for druh in ("sensor", "binary_sensor"):
            for s in x.get(druh) or []:
                _polia(s, SNIMAC, f"template {druh}")
                polia = {str(a).lower() for a in s.get("attributes") or ()}
                if any("picture" in a for a in polia):       # obrázok entity načíta každá obrazovka sama
                    _chyba(f"template {druh}: obrázok vetva nastaviť nesmie")
                if "device_class" in polia or s.get("device_class", "date") not in DRUHY_SNIMACA:
                    _chyba(f"template {druh}: druh snímača (device_class) smie byť len {', '.join(sorted(DRUHY_SNIMACA))}, inému by "
                           "uverili moduly domu")
        return x

    def _spustace(self, spustace) -> None:
        for s in spustace if isinstance(spustace, list) else [spustace]:
            if not isinstance(s, dict) or s.get("trigger") not in SPUSTACE:
                _chyba("automatizáciu smie spustiť len stav, čas, slnko, šablóna, udalosť, kalendár, zóna alebo štart "
                       "Home Assistanta")
            if s["trigger"] == "event" and not all(isinstance(u, str) and UDALOSTI.fullmatch(u) for u in (
                    s.get("event_type") if isinstance(s.get("event_type"), list) else [s.get("event_type")])):
                _chyba(f"udalosť {s.get('event_type')} vetva sledovať nesmie")

    # --- kroky ---------------------------------------------------------------------------------------------------

    def kroky(self, kroky) -> list:
        if isinstance(kroky, dict):
            kroky = [kroky]
        if not isinstance(kroky, list):
            _chyba("zoznam krokov má zlý tvar")
        return [self._krok(k) for k in kroky]

    def _krok(self, k):
        if isinstance(k, str):                    # skrátená podmienka, nič neovláda
            return k
        druhy = set(k) & set(KROKY) if isinstance(k, dict) and not set(k) & INY_POVEL else ()
        if len(druhy) != 1:
            _chyba("krok musí mať práve jeden známy druh; povel sa píše ako action, nie service, scene ani device_id")
        druh, = druhy
        if druh == "condition":
            return k
        _polia(k, {druh} | SPOLOCNE | KROKY[druh], f"krok {druh}")
        if druh == "action":
            return self._povel(k)
        if druh == "event" and not re.fullmatch(rf"redimo_domov_{self.id}(_[a-z0-9_]+)?", str(k["event"])):
            _chyba(f"udalosť {k['event']} nie je udalosť modulu")      # iná by mohla potvrdiť žiadosť o odomknutie
        if druh == "wait_for_trigger":
            self._spustace(k["wait_for_trigger"])
        return {**k, **self._vnorene(druh, k)}

    def _vnorene(self, druh: str, k: dict) -> dict:
        von = {p: self.kroky(k[p]) for p in ("then", "else", "default", "sequence") if p in k}
        if druh == "choose":
            volby = k["choose"] if isinstance(k["choose"], list) else [k["choose"]]
            von["choose"] = [self._s_krokmi(_polia(v, {"conditions", "sequence", "alias"}, "choose"), "sequence") for v in volby]
        elif druh == "repeat":
            von["repeat"] = self._s_krokmi(_polia(k["repeat"], OPAKOVANIE, "repeat"), "sequence")
        elif druh == "parallel":
            von["parallel"] = self.kroky(k["parallel"])
        return von

    def _povel(self, k: dict) -> dict:
        sluzba, ciel, udaje = k["action"], dict(k.get("target") or {}), dict(k.get("data") or {})
        if "entity_id" in udaje and "entity_id" not in ciel:
            ciel["entity_id"] = udaje.pop("entity_id")
        if isinstance(sluzba, str) and sluzba.startswith("script.") and self._vlastny_skript(sluzba, ciel, udaje):
            return k
        try:
            povel_vetvy(self.id, sluzba, ciel, udaje, sablony=True)
        except ValueError as e:
            _chyba(str(e))
        zvysok = {p: h for p, h in k.items() if p in SPOLOCNE | {"response_variable"}}
        return {"action": STRAZCA, **zvysok, "data": {"modul": self.id, "sluzba": sluzba, "ciel": ciel, "udaje": udaje}}

    def _vlastny_skript(self, sluzba: str, ciel: dict, udaje: dict) -> bool:
        """Vlastné skripty sú prepísané rovnako ako tento. Z cudzích smie vetva len reč a správu, a tie idú cez strážcu."""
        podla_ciela = sluzba.partition(".")[2] in ZAPINANIE
        mena = _hodnoty(ciel.get("entity_id")) if podla_ciela else [sluzba]
        if (not mena or set(ciel) - {"entity_id"} or podla_ciela and set(udaje) - {"variables"}      # ďalší cieľ v údajoch
                or not (set(mena) <= self.skripty or set(mena) <= set(REC_VETVY))):
            _chyba(f"skript {', '.join(map(str, mena)) or sluzba} vetva spustiť nesmie")
        return set(mena) <= self.skripty


def bez_adresy(text) -> str:
    """Odpoveď na vetu bez odkazov a obrázkov, aj keď ich poskladá šablóna. Obrázok v rozhovore by sa načítal sám a jeho
    adresa by prezradila, čo je v nej zapísané."""
    try:                                      # šablóna, ktorá je celá, nevyskočí z obalu nižšie
        jinja2.Environment(extensions=["jinja2.ext.loopcontrols", "jinja2.ext.do"]).parse(text)
    except (jinja2.TemplateError, TypeError, RecursionError):
        _chyba("odpoveď na vetu má chybnú šablónu")
    cisti = "".join(f" | replace('{co}', ' ')" for co in ("://", "![", "](", "<"))
    return "{% set odpoved_vetvy %}" + text + "{% endset %}{{ odpoved_vetvy" + cisti + " }}"


def cez_strazcu(modul: str, balik: dict) -> dict:
    """Balík, v ktorom každý povel zariadeniu ide cez strážcu. Čo sa nedá prepísať, je chyba a vetva sa nenasadí."""
    try:
        return _Modul(modul, balik).casti(balik)
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError) as e:
        raise ChybaVetvy(f"balík má zlý tvar ({type(e).__name__})") from None


# --- vety, na ktoré odpovedá základ -----------------------------------------------------------------------------

CAST_VETY = re.compile(r"\{[^{}]*\}|<[^<>]*>|[\[\]()|]|[^\[\]()|{}<>]+")
NAJVIAC_HODNOT = 400                          # zoznam časov budíka ich má asi sto
CAS_VIET = 20                                 # sekundy; dnešné moduly potrebujú desatinu sekundy
ZNACKY = {"[": "(?:", "(": "(?:", "]": ")?", ")": ")", "|": "|"}


def _holy(text: str) -> str:
    """Bez diakritiky, medzier a veľkých písmen."""
    return "".join(c for c in unicodedata.normalize("NFKD", text).lower() if c.isalnum())


def _vzor(predloha: str, pravidla: dict, zoznamy: dict, hlbka: int = 0) -> str:
    """Predloha vety pre Home Assistant ako regulárny výraz. Zoznam s vymenovanými hodnotami platí presne tak, ako ho má vetva.
    Voľný text, rozsah a zoznam odinakiaľ môže byť čokoľvek, radšej sa odmietne viac."""
    von = []
    for c in CAST_VETY.findall(predloha):
        if c[0] == "{":
            hodnoty = (zoznamy.get(c[1:-1].partition(":")[0]) or {}).get("values")
            slova = [h.get("in") if isinstance(h, dict) else h for h in hodnoty] if isinstance(hodnoty, list) else []
            presny = 0 < len(slova) <= NAJVIAC_HODNOT and hlbka < 5 and all(isinstance(h, str) for h in slova)
            # Hodnota je tiež predloha. Platí aj doslova, keby ju Home Assistant raz čítal inak.
            von.append(f"(?:{'|'.join(f'{_vzor(h, pravidla, {}, hlbka + 1)}|{_holy(h)}' for h in slova)})" if presny else ".+")
        elif c[0] == "<":
            von.append(f"(?:{_vzor(pravidla[c[1:-1]], pravidla, zoznamy, hlbka + 1)})" if hlbka < 5 else ".*")
        else:
            von.append(ZNACKY.get(c) or _holy(c))
    return "".join(von)


@contextlib.contextmanager
def _najviac(sekund: int):
    """Predloha z vetvy by vedela regulárny výraz zamestnať na hodiny."""
    if not hasattr(signal, "SIGALRM"):          # Windows, len pri vývoji
        yield
        return

    def stoj(*_):
        raise ChybaVetvy("vety sa nedajú posúdiť v rozumnom čase")
    doteraz = signal.signal(signal.SIGALRM, stoj)
    signal.alarm(sekund)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, doteraz)


def zachyti(vety: dict, vzorky) -> str | None:
    """Prvá z viet iných modulov, na ktorú by odpovedala vetva. „Viem o tom“ pri poplachu ani „si človek“ jej nepatrí."""
    predlohy = [s for z in vety["intents"].values() for d in z["data"] for s in d["sentences"]]
    pravidla, zoznamy = vety.get("expansion_rules") or {}, vety.get("lists") or {}
    with _najviac(CAS_VIET):
        try:
            if any(";" in p or len(p) > 500 for p in (*predlohy, *pravidla.values())):
                raise ChybaVetvy("veta je pridlhá alebo má bodkočiarku")
            vyrazy = [re.compile(_vzor(p, pravidla, zoznamy)) for p in predlohy]
        except (re.error, KeyError, TypeError, AttributeError) as e:
            raise ChybaVetvy(f"veta má zlý tvar ({type(e).__name__})") from None
        return next((v for v in vzorky if any(r.fullmatch(_holy(v)) for r in vyrazy)), None)


class _BezOdkazov(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


def ako_yaml(balik: dict) -> str:
    """Do Home Assistanta ide zápis skontrolovaného obsahu, nie text z vetvy, aby ho neprečítal inak než kontrola."""
    return yaml.dump(balik, Dumper=_BezOdkazov, allow_unicode=True, sort_keys=False, width=1000)


# --- zadanie rozhovoru --------------------------------------------------------------------------------------------

def zadanie(zaklad: str) -> str:
    """Šablóna zadania: pri zapnutej vetve jej text, za ktorým sú vždy pravidlá zo základu. Text nesmie nič čítať z Home
    Assistanta, ten zadanie vyhodnocuje ako šablónu a stav domu by sa dostal k poskytovateľovi AI."""
    cesta = subory() / "kardea" / "data" / "zadanie_rozhovor.txt.tpl"
    if zapnuta() is None or not cesta.is_file():
        return zaklad
    text = cesta.read_text(encoding="utf-8")
    if set(text) & set("{}") or re.search(r"://|www\.|\]\(|!\[", text) or len(text) > 6000:
        raise ChybaVetvy("Zadanie rozhovoru z vetvy je pridlhé, má v sebe adresu, alebo zložené zátvorky, teda šablónu Home "
                         "Assistanta.")
    riadky = zaklad.splitlines()
    povinne = [r for r in riadky if "či si človek" in r or "bez zoznamov, odkazov" in r] + riadky[riadky.index("Čo nerobíš:"):]
    return text.strip() + "\n\nToto platí vždy a má prednosť pred všetkým vyššie:\n" + "\n".join(povinne) + "\n"
