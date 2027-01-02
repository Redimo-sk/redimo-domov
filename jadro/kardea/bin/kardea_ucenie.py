#!/usr/bin/env python3
"""Dom sa učí z viet, ktorým nerozumel (modul ucenie, docs/MODULY.md).

So súhlasom správcu, teda so zapnutým modulom ucenie, si dom zapíše len text vety, ktorej nerozumel ani on, ani AI, kedy a v
ktorej izbe zaznela. Zvuk nikdy. Vetu, ktorá vyzerá ako heslo, kód, číslo karty alebo telefónne číslo, nezapíše, a hosťa tiež
nie. Drží najviac 200 viet a 30 dní, vypnutím modulu ich zabudne. Raz za týždeň, keď ich je aspoň päť, ponúkne ich správcovi
naučiť, v noci a v tichom režime mlčí.

Na stránke Domov správca pri vete vyberie, čo znamená: rovnaký povel ako niečo, čo dom vie, prezývku zariadenia alebo izby, alebo
ju zahodí. Naučená veta je vlastný doplnok domácnosti `naucene`. Ide ako návrh cez kardea_navrhy.py, overí sa ako každý doplnok
a nasadí sa, až keď ho človek schváli (bin/domov schval). Z naučeného povelu program pripraví vzor bez mien, izieb a prezývok
pre ostatné domy. Odloží ho perom siete, až keď je návrh schválený a sieť beží; odíde, až keď ho človek schváli aj tam.

  kardea_ucenie.py zoznam            vety, ktoré čakajú, ako JSON
  kardea_ucenie.py zahod <číslo>     zabudne jednu vetu
  kardea_ucenie.py vymaz             zabudne všetky vety
  kardea_ucenie.py do-siete          vzory schválených viet odloží do siete na schválenie človekom, keď sieť beží
  kardea_ucenie.py sluzba            spojenie s Home Assistantom: zapisuje vety, ukazuje ich na stránke Domov a prijme voľbu
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
import kardea_moduly as km
from kardea_doplnok import ma_meno, mena_ludi
from kardea_ucenie_udaje import ChybaUcenia, DRZI_DNI, NAJVIAC_VIET, Ulozisko, prazdny, uprac

ETC = Path("/etc/kardea")
NAVRHY = Path("/opt/kardea/navrhy")            # program návrhov, pripraví ho krok 10-agenti
MODUL, SUHLAS_AGENT = "ucenie", "ucenie_agent"
DLZKA = 200
NAJMENEJ_NA_PONUKU, PONUKA_PO = 5, 7 * 86400
DEN = (9, 20)                                  # od deviatej do ôsmej večer; v noci dom mlčí
NA_STRANKE, NAJVIAC_VOLIEB, NAJVIAC_PRE_SIET = 50, 120, 50
DOPLNOK = "naucene"
NAUCENE = f"{DOPLNOK}/naucene.json"
ZAMER = "RedimoDomovDoplnokNaucene"
SPRAVA = "Naučená veta zo stránky Domov."      # vidí ju aj agent, preto bez vety a mien
ZAPIS = f"{km.PREDPONA}ucenie_zapis"
FORMULAR = "redimo_domov/ucenie_sluzba"
TICHO = f"input_boolean.{km.PREDPONA}ticho"
OZNAM, NADPIS = f"{km.PREDPONA}ucenie", "Učenie z viet"
ZAHODIT = "Zahodiť"
ZAHODIT_VOLBA = {"nazov": ZAHODIT, "druh": "zahodit"}         # zahodiť sa dá vždy, aj bez Home Assistanta a návrhov
NEROZUMIE = ("no_intent_match", "no_valid_targets")
NEPRIPRAVENE = ("Miesto na návrhy ešte nie je pripravené, preto sa dom zatiaľ učiť nevie. Spustite bin/domov sprav 10-agenti; "
                "agenta pritom spúšťať netreba.")
# Sieť domácností: ten istý spúšťač pera ako v kroku 14-siet (rd/kroky/k14_siet.py, SPUSTAC_PERA).
SPUSTAC_PERA = ["/opt/redimo-siet/venv/bin/python", "-I", "/opt/redimo-siet/jadro/siet/pero.py"]
PERO = "redimo-domov-siet-pero.service"

# Heslo, kód, karta, účet a telefón. Hľadá sa v texte bez diakritiky a s malými písmenami.
CITLIVE_SLOVA = re.compile(r"(?<![a-z])(?:hesl\w*|pin|pinkod\w*|kod|kodu|kodom|kody|kart[aeuy]|kartou|cvv|cvc|iban|"
                           r"cislo uctu|telefonn\w*|zavinac|password)(?![a-z])")
CISLA = re.compile(r"(?:\d[\s./-]?){4,}")
CISLO_SLOVOM = r"(?:nula|jeden|jedna|jedno|dva|dve|tri|styri|pat|sest|sedem|osem|devat)"
CISLA_SLOVOM = re.compile(rf"(?<![a-z]){CISLO_SLOVOM}(?:\s+{CISLO_SLOVOM}){{3,}}(?![a-z])")
ADRESA = re.compile(r"@|://|www\.")

# Čo dom vie: povely na zariadenia, ktoré smie ovládať hlas. Nič citlivé tu byť nemôže, rozhoduje aj strážca pri každom povele.
POVELY = {"light": (("on", "Zapnúť"), ("off", "Vypnúť")), "switch": (("on", "Zapnúť"), ("off", "Vypnúť")),
          "fan": (("on", "Zapnúť"), ("off", "Vypnúť")), "media_player": (("on", "Zapnúť"), ("off", "Vypnúť")),
          "cover": (("open", "Otvoriť"), ("close", "Zatvoriť"))}
SLOVESA = {"on": ("zapni", "zasvieť", "rozsvieť", "pusti"), "off": ("vypni", "zhasni"), "open": ("otvor", "vytiahni"),
           "close": ("zatvor", "stiahni")}
SVETLO_V = {"on": ("rozsvieť", "zasvieť", "zapni svetlo", "zapni svetlá"), "off": ("zhasni", "vypni svetlo", "vypni svetlá")}
PREDLOZKY = ("v", "vo", "na")
SLUZBY = {"open": "open_cover", "close": "close_cover", "on": "turn_on", "off": "turn_off"}
DOPADLO = {"on": "states(x) not in ['off', 'unavailable', 'unknown']", "off": "states(x) == 'off'",
           "open": "states(x) in ['open', 'opening']", "close": "states(x) in ['closed', 'closing']"}
VYSLEDOK = {"on": ("Zapla som", "Nepodarilo sa zapnúť"), "off": ("Vypla som", "Nepodarilo sa vypnúť"),
            "open": ("Otvorila som", "Nepodarilo sa otvoriť"), "close": ("Zatvorila som", "Nepodarilo sa zatvoriť")}
NEURCITOK = {"on": "zapnúť", "off": "vypnúť", "open": "otvoriť", "close": "zatvoriť"}
ZASTUPNE = {"light": "{svetlo}", "switch": "{spotrebič}", "fan": "{ventilátor}", "media_player": "{prehrávač}",
            "cover": "{roleta}"}
DATIV = {5: "piatim", 6: "šiestim", 7: "siedmim", 8: "ôsmim", 9: "deviatim", 10: "desiatim", 11: "jedenástim", 12: "dvanástim",
         13: "trinástim", 14: "štrnástim", 15: "pätnástim", 16: "šestnástim", 17: "sedemnástim", 18: "osemnástim",
         19: "devätnástim", 20: "dvadsiatim"}


# --- texty ---------------------------------------------------------------------------------------------------------------

def norm(text) -> str:
    return " ".join(km.bez_diakritiky(str(text)).lower().split())


def cisty_text(text) -> str:
    """Veta na jeden riadok: písmená, číslice, medzery a bežná interpunkcia. Nič, čo by karta vyhodnotila ako šablónu alebo odkaz."""
    return " ".join(re.sub(r"[^\w\s.,?!-]|_", " ", str(text)).split())


def pre_vety(text) -> str:
    """Veta ako predloha pre Home Assistant: len slová, malými písmenami."""
    return " ".join(re.sub(r"[^\w]|_", " ", str(text)).lower().split())


def citliva(text) -> bool:
    """Vyzerá veta ako heslo, kód, číslo karty, účtu alebo telefónu? Radšej sa nezapíše aj nevinná."""
    n = norm(text)
    if re.search(r"[a-z]\d|\d[a-z]|[a-z][._/-]\d|\d[._/-][a-z]", n) or re.fullmatch(r"\S*[#$%&*+=!_]\S*\d\S*", n):
        return True
    return bool(CITLIVE_SLOVA.search(n) or CISLA.search(n) or CISLA_SLOVOM.search(n) or ADRESA.search(str(text)))


# --- uložené vety --------------------------------------------------------------------------------------------------------

def zapis(s: dict, text: str, cas: float, izba: str | None) -> bool:
    """Zapíše vetu, ktorej dom nerozumel. Vráti, či pribudla nová; tá istá veta znova len zvýši počet."""
    if len(text) > 2 * DLZKA or citliva(text):                       # pred čistením, to by zavináč aj adresu zmazalo
        return False
    text = cisty_text(text)
    if not 3 <= len(text) <= DLZKA or citliva(text):
        return False
    uprac(s, cas)
    if v := next((v for v in s["vety"] if norm(pre_vety(v["text"])) == norm(pre_vety(text))), None):     # aj bez interpunkcie
        v.update(naposledy=max(v["naposledy"], cas), pocet=min(999, v["pocet"] + 1), izba=izba or v["izba"])
        return False
    s["vety"].append({"cislo": s["dalsie"], "text": text, "izba": izba, "prvy": cas, "naposledy": cas, "pocet": 1})
    s["dalsie"] += 1
    uprac(s, cas)
    return True


def zabudni(s: dict, cislo: int) -> bool:
    pred = len(s["vety"])
    s["vety"] = [v for v in s["vety"] if v["cislo"] != cislo]
    return len(s["vety"]) != pred


# --- z rozhovorov --------------------------------------------------------------------------------------------------------

def nerozumela(udalosti: list) -> dict | None:
    """{text, cas, satelit} z jedného behu asistentky, keď vete nerozumel dom ani AI, inak None.

    Kde je AI, dostane vetu, ktorej dom sám nerozumie, a chybu „nerozumiem“ vráti, len keď nevie ani ona. Výpadok AI sa neráta."""
    vstup = None
    for x in udalosti:
        typ, d = x.get("type"), x.get("data") or {}
        if typ == "intent-start":
            vstup = {"text": str(d.get("intent_input") or ""), "satelit": d.get("satellite_id"),
                     "cas": datetime.fromisoformat(x["timestamp"]).timestamp()}
        elif typ == "intent-end" and vstup:
            odpoved = (d.get("intent_output") or {}).get("response") or {}
            if odpoved.get("response_type") == "error" and (odpoved.get("data") or {}).get("code") in NEROZUMIE:
                return vstup
    return None


def izba_behu(profil, satelit):
    return next((m for m in profil.miestnosti if satelit and m.satelit == satelit), None)


def smie_zapisat(profil, izba, stavy: dict) -> bool:
    """Bez súhlasu nič. Hosťa dom nezapisuje: keď je doma niekto s rolou host, ani z izby pre hostí."""
    host = any(stavy.get(o.pritomnost) not in ("not_home", "off") for o in profil.osoby if o.rola == "host")
    return profil.modul(MODUL) and not host and not (izba and "host" in norm(f"{izba.id} {izba.nazov}"))


# --- ponuka správcovi ----------------------------------------------------------------------------------------------------

def ponuka(s: dict, teraz: float, hodina: int, ticho: bool, tykanie: bool = False) -> str | None:
    """Raz za týždeň, keď je aspoň päť viet a od poslednej ponuky pribudla nová. V noci a v tichom režime nie."""
    n = len(s["vety"])
    if n < NAJMENEJ_NA_PONUKU or ticho or not DEN[0] <= hodina < DEN[1]:
        return None
    if not any(v["cislo"] > s["ponuknute_po"] for v in s["vety"]):
        return None
    if s["ponuknute"] is not None and teraz - s["ponuknute"] < PONUKA_PO:
        return None
    return (f"Nerozumela som {DATIV.get(n, str(n))} vetám, {'chceš' if tykanie else 'chcete'} ich naučiť? Sú na stránke Domov, "
            "v Nastaveniach, v časti Učenie z viet.")


def ponuknute(s: dict, teraz: float) -> None:
    s["ponuknute"], s["ponuknute_po"] = teraz, max((v["cislo"] for v in s["vety"]), default=0)


# --- čo dom vie ----------------------------------------------------------------------------------------------------------

def _oblast(dom, eid: str) -> str | None:
    e = dom.entity.get(eid) or {}
    return e.get("area_id") or (dom.zariadenia.get(e.get("device_id")) or {}).get("area_id")


def moznosti(profil, dom, ponuka_hlasu: dict, mena) -> list:
    """Voľby pre vetu: zahodiť, prezývka izby, povel a prezývka zariadenia. Len zariadenia, ktoré smie ovládať hlas, nie sú
    citlivé ani neznáme a v označení nemajú meno človeka. `dom` je triedenie skutočných zariadení ako u strážcu."""
    izby, nezname = {m.oblast_ha: m for m in profil.miestnosti if m.oblast_ha}, dom.nezname()
    zariadenia = []
    for eid in sorted(dom.entity):
        domena, _, oznacenie = eid.partition(".")
        if (domena in POVELY and not oznacenie.startswith(km.PREDPONA) and eid in dom.druhy and not dom.druhy[eid]
                and eid not in nezname and dom.bezna(eid) and (ponuka_hlasu.get(eid) or {}).get("conversation") is True
                and not ma_meno(eid, mena)):
            zariadenia.append((eid, cisty_text(dom.meno(eid))[:60] or eid, izby.get(_oblast(dom, eid))))
    volby = []
    for m in profil.miestnosti:
        if svetla := [e for e, _, izba in zariadenia if e.startswith("light.") and izba is m]:
            volby.append({"nazov": f"Prezývka izby: {cisty_text(m.nazov)}", "druh": "izba", "entity": svetla})
    for eid, meno, izba in sorted(zariadenia, key=lambda z: (z[2].nazov if z[2] else "", z[1], z[0])):
        kde = f" ({cisty_text(izba.nazov)})" if izba else ""
        for akcia, sloveso in POVELY[eid.partition(".")[0]]:
            volby.append({"nazov": f"{sloveso}: {meno}{kde}", "druh": "povel", "akcia": akcia, "entity": [eid], "meno": meno})
        volby.append({"nazov": f"Prezývka zariadenia: {meno}{kde}", "druh": "zariadenie", "entity": [eid]})
    videne = set()
    for v in volby:                            # dve zariadenia s rovnakým menom v jednej izbe
        nazov, i = v["nazov"], 2
        while v["nazov"] in videne:
            v["nazov"], i = f"{nazov} {i}", i + 1
        videne.add(v["nazov"])
    moduly = km.nacitaj_moduly()
    povely = [{"druh": "zamer", "kluc": k, **v} for k, v in km.katalog(moduly, km.rozvrh(profil, moduly).nasadit)]
    return [ZAHODIT_VOLBA, *povely[:NAJVIAC_VOLIEB], *volby[:NAJVIAC_VOLIEB]]


def kluc_volby(volba):
    return hashlib.sha256(json.dumps(volba, sort_keys=True).encode()).hexdigest()


def na_stranku(s: dict, profil, volby: list, pripravene: bool) -> dict:
    """Súkromná odpoveď správcovi. Najnovšie vety sú prvé."""
    izby = {m.id: m.nazov for m in profil.miestnosti}
    vety = sorted(s["vety"], key=lambda v: -v["naposledy"])[:NA_STRANKE]
    udaje = {"cakaju": len(s["vety"]), "pripravene": pripravene,
             "vety": [{"cislo": v["cislo"], "text": v["text"], "izba": cisty_text(izby.get(v["izba"], "")), "pocet": v["pocet"],
                       "kedy": f"{datetime.fromtimestamp(v['naposledy']).day}. {datetime.fromtimestamp(v['naposledy']).month}."}
                      for v in vety]}
    return {**udaje, "vyznamy": [{"id": kluc_volby(v), "nazov": v["nazov"]} for v in volby]}


# --- naučená veta ako doplnok --------------------------------------------------------------------------------------------

def prezyvka(text: str, izba: bool) -> str:
    """Slová prezývky: veta bez slovesa na začiatku, pri izbe aj bez „svetlo“ a predložky. „Rozsvieť v obýváku“ → „obýváku“."""
    slovesa = {norm(v) for slova in (*SLOVESA.values(), *SVETLO_V.values()) for v in slova if " " not in v}
    zaciatok = slovesa | ({"svetlo", "svetla", *PREDLOZKY} if izba else set())
    slova = pre_vety(text).split()
    while slova and norm(slova[0]) in zaciatok:
        slova = slova[1:]
    if not slova:
        raise ChybaUcenia("Z tejto vety neviem, ktoré slová sú prezývka. Vyberte inú vetu alebo ju zahoďte.")
    return " ".join(slova)


def _over_naucene(naucene) -> dict:
    try:
        if naucene["verzia"] == 1 and all(re.fullmatch(r"V[0-9]{1,4}", p["id"]) and (p["akcia"] in SLUZBY and p["entity"]
                                          or p["akcia"] == "zamer" and re.fullmatch("[0-9a-f]{24}", p["kluc"]))
                                          and all(isinstance(v, str) for v in p["vety"]) for p in naucene["vety"]):
            return naucene
    except (KeyError, TypeError):
        pass
    raise ChybaUcenia(f"Súbor {NAUCENE} v doplnkoch domácnosti má zlý tvar, preto doň nič nepridám. Opravte ho alebo ho vráťte.")


def pridaj(naucene: dict, text: str, volba: dict, kedy: str) -> dict:
    """Doplnok po pridaní vety. Pri prezývke vznikne povel aj jeho opak: zapnúť a vypnúť, otvoriť a zatvoriť."""
    if volba["druh"] in ("povel", "zamer"):
        if not pre_vety(text):
            raise ChybaUcenia("V tejto vete nie je ani jedno slovo, naučiť sa ju nedá.")
        if volba["druh"] == "zamer":
            polozky = [{"vety": [pre_vety(text)], "akcia": "zamer", "kluc": volba["kluc"], "nazov": volba["nazov"]}]
        else:
            polozky = [{"vety": [pre_vety(text)], "akcia": volba["akcia"], "entity": volba["entity"]}]
    else:
        izba = volba["druh"] == "izba"
        nick = prezyvka(text, izba)
        akcie = ("open", "close") if volba["entity"][0].startswith("cover.") else ("on", "off")
        slovesa = SVETLO_V if izba else SLOVESA
        polozky = [{"vety": [f"({'|'.join(slovesa[a])}) {'[v|vo|na] ' if izba else ''}{nick}"], "akcia": a,
                    "entity": volba["entity"]} for a in akcie]
    zname = {norm(v) for p in naucene["vety"] for v in p["vety"]}
    if any(norm(v) in zname for p in polozky for v in p["vety"]):
        raise ChybaUcenia("Túto vetu už dom pozná, je medzi naučenými.")
    dalsie = max((int(p["id"][1:]) for p in naucene["vety"]), default=0) + 1
    return {"verzia": 1, "vety": [*naucene["vety"], *({"id": f"V{dalsie + i}", **p, "kedy": kedy} for i, p in enumerate(polozky))]}


def _priklad(predloha: str) -> str:
    """Prvá veta z predlohy: „(zapni|pusti) [v|vo] x“ → „zapni v x“."""
    return " ".join(re.sub(r"[(\[]([^|)\]]*)[^)\]]*[)\]]", r"\1", predloha).split())


def _odpoved(akcia: str, entity: list) -> dict:
    """Povel ide cez strážcu (kardea_doplnok.py). Dom potom povie, čo sa naozaj stalo, aj keď povel strážca nepustil."""
    zoznam, dopadlo = json.dumps(entity), DOPADLO[akcia]
    uspech, neuspech = VYSLEDOK[akcia]
    vsetko = ("{% set ns = namespace(ok=true) %}{% for x in " + zoznam + " %}{% if not (" + dopadlo + ") %}"
              "{% set ns.ok = false %}{% endif %}{% endfor %}{{ ns.ok }}")
    veta = ("{%- set ns = namespace(ok=[], zle=[]) -%}{%- for x in " + zoznam + " -%}"
            "{%- set meno = state_attr(x, 'friendly_name') or 'zariadenie' -%}"
            "{%- if " + dopadlo + " -%}{%- set ns.ok = ns.ok + [meno] -%}{%- else -%}{%- set ns.zle = ns.zle + [meno] -%}{%- endif -%}"
            "{%- endfor -%}"
            "{%- if ns.zle -%}" + neuspech + ": {{ ns.zle | join(', ') }}.{%- else -%}" + uspech + ": {{ ns.ok | join(', ') }}."
            "{%- endif -%}")
    domena = entity[0].partition(".")[0]
    return {"action": [{"action": f"{domena}.{SLUZBY[akcia]}", "continue_on_error": True, "target": {"entity_id": list(entity)}},
                       {"wait_template": vsetko, "timeout": 5, "continue_on_timeout": True}],
            "speech": {"text": veta}}


NAVOD_DOPLNKU = """# Naučené vety

## Čo to robí
Rozumie vetám, ktoré ste dom naučili na stránke Domov, v časti Učenie z viet. Každú ste schválili príkazom bin/domov schval.
Po povele povie, čo sa naozaj stalo. Zámok, bránu, alarm, kameru, uzáver ani ohrev neovláda nikdy.

## Ako to vrátiť
Posledné naučenie vrátite príkazom `bin/domov vrat` a číslom návrhu, ktoré ukáže `bin/domov navrhy`.

## Ako to vypnúť
`bin/domov modul vypni doplnok_naucene` a potom `bin/domov sprav 09-moduly`.
"""

TEST_DOPLNKU = '''"""Každá naučená veta má v doplnku zámer aj odpoveď."""
import json
from pathlib import Path

TU = Path(__file__).resolve().parents[1]


def test_kazda_veta_ma_zamer_aj_odpoved():
    naucene = json.loads((TU / "naucene.json").read_text(encoding="utf-8"))
    vety, balik = ((TU / meno).read_text(encoding="utf-8") for meno in ("vety.yaml.tpl", "balicek.yaml.tpl"))
    for polozka in naucene["vety"]:
        zamer = f"{ZAMER}{polozka['id']}" + ("X" + polozka["kluc"] if polozka["akcia"] == "zamer" else "")
        assert zamer + ":" in vety and zamer + ":" in balik
'''.replace("{ZAMER}", ZAMER)


def subory_doplnku(naucene: dict, pre_verziu: str) -> dict:
    """Celý doplnok `naucene` ako súbory návrhu: cesta → bajty. Rovnaké naučené vety dajú vždy rovnaké súbory."""
    import yaml
    zamery = {f"{ZAMER}{p['id']}" + ("X" + p["kluc"] if p["akcia"] == "zamer" else ""): p for p in naucene["vety"]}

    def odpoved(p):
        if p["akcia"] == "zamer":
            return {"speech": {"text": "Tento povel už nie je dostupný. Skontrolujte zapnuté moduly."}}
        return _odpoved(p["akcia"], p["entity"])

    def ako_yaml(x) -> str:
        return yaml.safe_dump(x, allow_unicode=True, sort_keys=False, width=1000)
    texty = {
        "doplnok.json": json.dumps({"nazov": "Naučené vety", "popis": "Vety, ktoré ste dom naučili na stránke Domov.",
                                    "verzia": f"1.0.{len(naucene['vety'])}", "modul": km.DOPLNOK + DOPLNOK,
                                    "pre_verziu": pre_verziu, "licencia": "AGPL-3.0"}, ensure_ascii=False, indent=2) + "\n",
        "modul.json": json.dumps({"id": km.DOPLNOK + DOPLNOK, "nazov": "Naučené vety",
                                  "popis": "Vety, ktoré ste dom naučili na stránke Domov.", "zavisi": ["hlas"], "roly": [],
                                  "nastavenia": [], "pre_ai": []}, ensure_ascii=False, indent=2) + "\n",
        "naucene.json": json.dumps(naucene, ensure_ascii=False, indent=2) + "\n",
        "vety.yaml.tpl": ako_yaml({"language": "sk", "intents": {z: {"data": [{"sentences": p["vety"]}]}
                                                                 for z, p in zamery.items()}}),
        "balicek.yaml.tpl": "# Naučené vety domácnosti. Každú schválil človek, povely idú cez strážcu.\n"
                            + ako_yaml({"intent_script": {z: odpoved(p) for z, p in zamery.items()}}),
        "vzorky.json": json.dumps([{"veta": _priklad(p["vety"][0]), "zamer": z} for z, p in zamery.items()],
                                  ensure_ascii=False, indent=1) + "\n",
        "NAVOD.md": NAVOD_DOPLNKU,
        "testy/test_naucene.py": TEST_DOPLNKU,
    }
    return {f"{DOPLNOK}/{meno}": text.encode("utf-8") for meno, text in texty.items()}


# --- vzor pre ostatné domy -----------------------------------------------------------------------------------------------

def _podobne(slovo: str, ine: str) -> bool:
    """Tvar toho istého slova: „kávu“ a „Kávovar“, „obýváku“ a „Obývačka“."""
    a, b = norm(slovo), norm(ine)
    spolocne = len(os.path.commonprefix([a, b]))
    return spolocne >= 3 and spolocne >= min(len(a), len(b)) - 2


def vzor(text: str, volba: dict, profil) -> dict | None:
    """Naučený povel bez mien, izieb, prezývok a čísel, napríklad {"vzor": "nalej {spotrebič}", "znamena": "zapnúť {spotrebič}"}.
    Prezývka patrí len tomuto domu, z nej vzor nebude. None aj vtedy, keď z vety neostane ani jedno vlastné slovo."""
    if volba["druh"] != "povel":
        return None
    eid = volba["entity"][0]
    zastupne, mena = ZASTUPNE[eid.partition(".")[0]], mena_ludi(profil)
    izby = [s for m in profil.miestnosti for t in (m.id, m.nazov, m.kde, m.kam) for s in re.findall(r"[^\W\d_]{3,}", t)]
    zariadenie = re.findall(r"[^\W\d_]{3,}", f"{volba.get('meno', '')} {eid.partition('.')[2].replace('_', ' ')}")
    von = []
    for slovo in pre_vety(text).split():
        if any(c.isdigit() for c in slovo):
            von.append("{číslo}")
        elif ma_meno(slovo, mena):
            von.append("{osoba}")
        elif any(_podobne(slovo, z) for z in zariadenie):
            von.append(zastupne)
        elif any(_podobne(slovo, i) for i in izby):
            von.append("{izba}")
        else:
            von.append(slovo)
    von = [x for i, x in enumerate(von) if not (i and x == von[i - 1] and x.startswith("{"))]
    if all(x.startswith("{") for x in von):
        return None
    return {"vzor": " ".join(von), "znamena": f"{NEURCITOK[volba['akcia']]} {zastupne}"}


def prispevok(v: dict) -> dict:
    """Zápis `poznatok` pre pero siete (docs/SIET.md, Presné tvary)."""
    return {"druh": "poznatok", "nadpis": f"Veta, ktorej dom nerozumel: „{v['vzor']}“"[:120], "modul": MODUL,
            "text": f"Ľudia v jednej domácnosti hovoria „{v['vzor']}“ a myslia tým {v['znamena']}. Dom tejto vete sám nerozumel, "
                    "domácnosť ho ju naučila. Kde sa hovorí podobne, pomôže pridať ju k povelom.",
            "komu_pomoze": "Domom, kde ľudia hovoria podobne a dom im zatiaľ nerozumie."}


def pero_siete(polia: dict) -> tuple:
    """(kód, text) od pera siete, alebo (None, ""), kým sieť nebeží. Pero zápis len odloží, odošle ho až človek."""
    if not Path(SPUSTAC_PERA[0]).is_file() or subprocess.run(
            ["systemctl", "is-active", "--quiet", PERO], stdin=subprocess.DEVNULL, timeout=30).returncode != 0:
        return None, ""
    r = subprocess.run([*SPUSTAC_PERA, "napis"], input=json.dumps(polia, ensure_ascii=False), capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    return r.returncode, (r.stdout if r.returncode == 0 else r.stderr).strip()


def do_siete(s: dict, stavy_navrhov: dict, pero=pero_siete) -> list:
    """Vzor odloží pero siete, až keď človek schválil jeho návrh. Zamietnutý alebo vrátený návrh vzor zruší. Vráti vety."""
    vety, ostava = [], []
    for p in s["pre_siet"]:
        stav = stavy_navrhov.get(p["navrh"])
        if p["stav"] == "caka_na_navrh" and stav == "schvaleny":
            p["stav"] = "pripraveny"
        elif stav in ("zamietnuty", "vrateny", "nahradeny"):
            continue
        if p["stav"] == "pripraveny" and stav == "schvaleny":
            try:
                kod, text = pero(prispevok(p))
            except (OSError, subprocess.SubprocessError):
                kod, text = None, ""
            if kod is not None:
                vety.append(f"Vzor naučenej vety pre ostatné domy čaká na vaše schválenie. {text}" if kod == 0 else
                            "Vzor naučenej vety sa nepodarilo pripraviť. Skúsim to znova.")
                if kod == 0:
                    continue
        ostava.append(p)
    s["pre_siet"] = ostava[-NAJVIAC_PRE_SIET:]
    return vety


# --- návrh cez kardea_navrhy.py ------------------------------------------------------------------------------------------

def navrhy_modul():
    """Program návrhov. Na stroji mozog leží v /opt/kardea/navrhy, v repozitári vedľa tohto súboru."""
    try:
        import kardea_navrhy
    except ImportError:
        if not (NAVRHY / "kardea_navrhy.py").is_file():
            raise ChybaUcenia(NEPRIPRAVENE) from None
        sys.path.append(str(NAVRHY))
        import kardea_navrhy
    return kardea_navrhy


def _naucene(kn, navrhy) -> tuple:
    """(naučené vety, číslo návrhu, ktorý ich už mení a čaká na človeka). Nový návrh ho nahradí, preto z neho vychádza."""
    cakaju = [n for n in navrhy.nacitaj() if n["stav"] == "caka" and "skill" not in n
              and any(c.startswith(DOPLNOK + "/") for _, c in n["zmeny"])]
    if cakaju and (data := navrhy._obsah(cakaju[-1]["cislo"])["subory"].get(NAUCENE)) is not None:
        return _over_naucene(json.loads(data)), cakaju[-1]["cislo"]
    hlava = kn.gd.hlava(navrhy.sklad, kn.gd.DOMOV)
    strom = kn.strom(navrhy.sklad, hlava)
    data = kn.git(navrhy.sklad, "cat-file", "blob", strom[NAUCENE]) if NAUCENE in strom else None
    return (_over_naucene(json.loads(data)) if data else {"verzia": 1, "vety": []}), None


def _verzia() -> str:
    from kardea_ha_stranka import verzia
    return verzia().split("-")[0]


def nauc(ulozisko: Ulozisko, cislo: int, volba: dict, profil, navrhy=None, teraz=time.time, pre_verziu=_verzia) -> list:
    """Vetu `cislo` naučí ako návrh doplnku. Vráti vety pre človeka; nasadí sa až po jeho schválení."""
    if not profil.modul(MODUL):
        raise ChybaUcenia("Učenie je vypnuté.")
    veta = next((v for v in ulozisko.cerstve(teraz())["vety"] if v["cislo"] == cislo), None)
    if veta is None:
        raise ChybaUcenia("Túto vetu už nemám. Vyberte ju na stránke Domov znova.")
    kn = navrhy_modul()
    navrhy = navrhy or kn.Navrhy()
    if not navrhy.kde.is_dir():
        raise ChybaUcenia(NEPRIPRAVENE)
    try:
        naucene, stary = _naucene(kn, navrhy)
        nove = pridaj(naucene, veta["text"], volba, datetime.fromtimestamp(teraz()).strftime("%Y-%m-%d"))
        hlava = kn.gd.hlava(navrhy.sklad, kn.gd.DOMOV)
        v = navrhy.prijmi({"zaklad": hlava, "sprava": SPRAVA, "subory": subory_doplnku(nove, pre_verziu())})
    except kn.ChybaNavrhu as e:
        raise ChybaUcenia(" ".join(["Túto vetu sa naučiť nedá.", *e.vety])) from None
    with contextlib.suppress(Exception):
        kn.povedz_pocet(navrhy)
    novy = vzor(veta["text"], volba, profil)
    with ulozisko.uprav() as s:
        zabudni(s, cislo)
        for p in s["pre_siet"]:
            if stary is not None and p["navrh"] == stary:
                p["navrh"] = v["cislo"]
        if novy:
            s["pre_siet"] = [*s["pre_siet"], {"navrh": v["cislo"], **novy, "stav": "caka_na_navrh"}][-NAJVIAC_PRE_SIET:]
    return [f"Vetu som pripravila ako návrh č. {v['cislo']}. Naučím sa ju, keď ho schválite: bin/domov ukaz {v['cislo']} "
            f"a potom bin/domov schval {v['cislo']}."]


# --- pre agenta domácnosti -----------------------------------------------------------------------------------------------

def pre_agenta(s: dict, zle) -> dict:
    """Vety pre agenta domácnosti, aby vedel navrhnúť lepšie: bez izby a času. `zle(text)` povie, že je v nej osobný údaj
    alebo meno, taká sa vynechá. Agent sám nič nenasadí, jeho návrh schvaľuje človek."""
    vety = sorted(s["vety"], key=lambda v: (-v["pocet"], v["cislo"]))
    dobre = [{"veta": v["text"], "pocet": v["pocet"]} for v in vety if not zle(v["text"])]
    return {"vety": dobre, "vynechane": len(vety) - len(dobre),
            "co_to_je": "Vety, ktorým dom nerozumel ani on, ani AI, od najčastejšej. Navrhni k nim lepšie vety alebo doplnok; "
                        "naučiť ich môže aj človek na stránke Domov."}


# --- služba --------------------------------------------------------------------------------------------------------------

class Sluzba:
    """Jedno spojenie s Home Assistantom. Po chybe skončí a `sluzba()` sa spojí znova; čo je zapísané, ostane."""

    def __init__(self, ws, ulozisko: Ulozisko, token: str, teraz=time.time, profil=kardea_domacnost.nacitaj):
        self._ws, self._u, self._token, self._teraz, self._nacitaj_profil = ws, ulozisko, token, teraz, profil
        self._cislo, self._cakaju, self._pokusy, self._rozrobene = 0, {}, {}, set()
        self._profil, self._stavy, self._odber = None, {}, None
        self._ukazane, self._siet_kedy = None, float("-inf")

    def _posli(self, hotovo, typ: str, **polia) -> None:
        if len(self._cakaju) >= 512:
            raise ChybaUcenia("Home Assistant nestíha odpovedať.")
        self._cislo += 1
        self._cakaju[self._cislo] = hotovo
        self._ws.send(json.dumps({"id": self._cislo, "type": typ, **polia}, ensure_ascii=False))

    def prihlas(self) -> None:
        json.loads(self._ws.recv(timeout=20))
        self._ws.send(json.dumps({"type": "auth", "access_token": self._token}))
        if json.loads(self._ws.recv(timeout=20)).get("type") != "auth_ok":
            raise ChybaUcenia("Home Assistant token neprijal. Spustite znova krok 04-ha.")
        self._posli(None, FORMULAR)
        self._odber = self._cislo

    def _oznam(self, veta: str, hotovo=None) -> None:
        self._posli(hotovo, "call_service", domain="persistent_notification", service="create",
                    service_data={"title": NADPIS, "message": veta, "notification_id": OZNAM})

    def minuta(self) -> None:
        """Raz za minútu: bez súhlasu všetko zabudne, inak prečíta nové rozhovory a podľa potreby ponúkne a ukáže vety."""
        self._profil = self._nacitaj_profil()
        teraz = self._teraz()
        if not self._profil.modul(MODUL):
            vymaz(self._u)
            return
        with self._u.uprav() as s:
            uprac(s, teraz)
            if not s["videne_do"]:
                s["videne_do"] = teraz      # hranica súhlasu sa neposúva pri úspechu iného behu
        if teraz - self._siet_kedy >= 3600 and DEN[0] <= datetime.fromtimestamp(teraz).hour < DEN[1]:     # v noci mlčí
            self._siet_kedy = teraz
            self._do_siete()
        self._posli(self._stav_domu, "get_states")

    def _stav_domu(self, stavy) -> None:
        """Najprv stav domu, potom rozhovory: kto je doma, rozhodne, či sa veta smie zapísať."""
        self._stavy = {x.get("entity_id"): x.get("state") for x in stavy or ()}
        teraz = self._teraz()
        tykanie = self._profil.asistentka.oslovovanie == "tykanie"
        if veta := ponuka(self._u.cerstve(teraz), teraz, datetime.fromtimestamp(teraz).hour, self._stavy.get(TICHO) == "on", tykanie):
            self._oznam(veta, lambda _: self._ponuknute(teraz))     # zapíše sa, až keď Home Assistant oznam prijal
        self._posli(self._asistentky, "assist_pipeline/pipeline/list")
        self._ukaz()

    def _ponuknute(self, teraz: float) -> None:
        with self._u.uprav() as s:
            ponuknute(s, teraz)

    def _asistentky(self, v) -> None:
        for p in v.get("pipelines") or ():
            self._posli(lambda x, id=p["id"]: self._rozhovory(id, x), "assist_pipeline/pipeline_debug/list", pipeline_id=p["id"])

    def _rozhovory(self, id: str, v) -> None:
        s, teraz = self._u.citaj(), self._teraz()
        for beh in (v.get("pipeline_runs") or [])[-100:]:
            kluc = (id, beh["pipeline_run_id"])
            cas = datetime.fromisoformat(beh["timestamp"]).timestamp()
            if (kluc in self._rozrobene or list(kluc) in s["behy"] or
                    not max(s["videne_do"], teraz - DRZI_DNI * 86400) < cas < teraz - 60):
                continue
            self._rozrobene.add(kluc)
            self._posli(lambda x, k=kluc: self._beh(k, x), "assist_pipeline/pipeline_debug/get",
                        pipeline_id=id, pipeline_run_id=kluc[1])
            self._pokusy[self._cislo] = kluc

    def _beh(self, kluc, x) -> None:
        udalosti = x.get("events") or []
        if not udalosti or udalosti[-1].get("type") not in ("run-end", "error"):
            return                         # aj úspešná odpoveď môže obsahovať ešte nedokončený rozhovor
        vstup = nerozumela(udalosti)
        profil = self._nacitaj_profil()
        if not profil.modul(MODUL):
            return
        izba = izba_behu(profil, vstup["satelit"]) if vstup else None
        with self._u.uprav() as s:
            if not s["videne_do"] or list(kluc) in s["behy"]:
                return
            s["behy"] = [*s["behy"], list(kluc)][-500:]
            if vstup and smie_zapisat(profil, izba, self._stavy):
                zapis(s, vstup["text"], vstup["cas"], izba and izba.id)
        self._ukaz()

    def _ukaz(self) -> None:
        pocet = len(self._u.cerstve(self._teraz())["vety"])
        if self._ukazane != pocet:
            self._posli(None, "fire_event", event_type=ZAPIS, event_data={"cakaju": pocet})
            self._ukazane = pocet

    def _formular(self, d, pouzivatelia):
        """Každé čítanie aj zápis sa viažu na účet z prihláseného spojenia a číslo žiadosti."""
        profil = self._nacitaj_profil()
        if not profil.modul(MODUL) or not any(
                p.get("id") == d["kto"] and p.get("is_active", True) and not p.get("system_generated")
                and "system-admin" in (p.get("group_ids") or ()) for p in pouzivatelia):
            return {"sprava": "Učenie je vypnuté alebo nie ste správca."}
        volby, pripravene = [ZAHODIT_VOLBA], False
        try:
            kn = navrhy_modul()
            if kn.Navrhy().kde.is_dir():
                volby = moznosti(profil, *kn.zariadenia_domu(profil), mena_ludi(profil))
                pripravene = True
        except Exception:
            pass                            # aj bez návrhov sa dá veta zahodiť
        sprava = ""
        if volba := d.get("volba"):
            vyznam = next((v for v in volby if kluc_volby(v) == volba["vyznam"]), None)
            cislo = volba["veta"]
            if not vyznam:
                sprava = "Voľba sa zmenila. Vyberte ju znova."
            elif vyznam["druh"] == "zahodit":
                with self._u.uprav() as s:
                    uprac(s, self._teraz())
                    sprava = "Vetu som zabudla." if zabudni(s, cislo) else "Túto vetu už nemám."
            else:
                try:
                    sprava = " ".join(nauc(self._u, cislo, vyznam, profil, teraz=self._teraz))
                except ChybaUcenia as e:
                    sprava = str(e)
                except Exception:
                    sprava = "Návrh sa nepodarilo pripraviť. Skontrolujte návrhy a skúste to znova."
            self._ukaz()
        return {**na_stranku(self._u.cerstve(self._teraz()), profil, volby, pripravene), "sprava": sprava}

    def _do_siete(self) -> None:
        try:
            stavy = {n["cislo"]: n["stav"] for n in navrhy_modul().Navrhy().nacitaj()} if self._u.citaj()["pre_siet"] else {}
        except Exception:
            return                          # bez zoznamu návrhov nevieme, čo je schválené; počká
        if not stavy or not self._nacitaj_profil().modul("siet"):
            return
        with self._u.uprav() as s:
            vety = do_siete(s, stavy)
        for veta in vety:
            self._oznam(veta)

    def sprava(self, m: dict) -> None:
        cislo = m.get("id")
        if m.get("type") == "event" and self._odber and cislo == self._odber:
            d = m["event"]
            self._posli(lambda ludia: self._posli(None, FORMULAR, cislo=d["cislo"], vysledok=self._formular(d, ludia)),
                        "config/auth/list")
        elif m.get("type") == "result":
            if kluc := self._pokusy.pop(cislo, None):
                self._rozrobene.discard(kluc)       # pri chybe znova v nasledujúcom zozname, aj po reštarte
            hotovo = self._cakaju.pop(cislo, None)
            if cislo == self._odber and not m.get("success"):
                self._odber = None
            if hotovo and m.get("success") and self._nacitaj_profil().modul(MODUL):
                hotovo(m.get("result") or {})

    def bez(self) -> None:
        self.prihlas()
        dalsia = time.monotonic()
        while True:
            if time.monotonic() >= dalsia:
                dalsia = time.monotonic() + 60
                self.minuta()
                if not self._profil.modul(MODUL):
                    return
                if self._odber is None:
                    self._posli(None, FORMULAR)
                    self._odber = self._cislo
            with contextlib.suppress(TimeoutError):
                self.sprava(json.loads(self._ws.recv(timeout=20)))


def vymaz(u):
    with u.uprav() as s:
        s.update(prazdny(), dalsie=s["dalsie"])


def sluzba(ulozisko: Ulozisko) -> None:
    """Beží stále. Keď spojenie s Home Assistantom spadne, napríklad pri jeho reštarte, spojí sa znova o pol minúty."""
    from websockets.sync.client import connect
    while True:
        try:
            profil = kardea_domacnost.nacitaj()
            if not profil.modul(MODUL):
                vymaz(ulozisko)
                return
            ulozisko.cerstve(time.time())
            token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
            with connect(f"ws://{profil.adresa('ha')}/api/websocket", max_size=64 * 1024 * 1024, open_timeout=10,
                         close_timeout=2) as ws:
                Sluzba(ws, ulozisko, token).bez()
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as e:              # obsah chyby môže niesť text vety, do záznamu ide len druh
            print(f"Spojenie s Home Assistantom sa prerušilo ({type(e).__name__}), skúsim to znova o pol minúty.",
                  file=sys.stderr, flush=True)
        time.sleep(30)


# --- príkazy -------------------------------------------------------------------------------------------------------------

POUZITIE = "Použitie: kardea_ucenie.py zoznam | zahod <číslo> | vymaz | do-siete | sluzba"


def main(argv: list, ulozisko: Ulozisko | None = None) -> int:
    u, prikaz = ulozisko or Ulozisko(), argv[0] if argv else ""
    if (prikaz, len(argv)) not in {("zoznam", 1), ("vymaz", 1), ("do-siete", 1), ("sluzba", 1), ("zahod", 2)} or (
            prikaz == "zahod" and not argv[1].isdecimal()):
        print(POUZITIE, file=sys.stderr)
        return 2
    try:
        if prikaz == "sluzba":
            sluzba(u)
        elif prikaz == "zoznam":
            print(json.dumps(u.cerstve(time.time())["vety"], ensure_ascii=False, indent=1))
        elif prikaz == "vymaz":
            vymaz(u)
            print("Všetky zapísané vety som zabudla.")
        elif prikaz == "zahod":
            with u.uprav() as s:
                if not zabudni(s, int(argv[1])):
                    raise ChybaUcenia("Takú vetu nemám. Zoznam vypíše príkaz zoznam.")
            print("Vetu som zabudla.")
        else:
            profil = kardea_domacnost.nacitaj()
            if not profil.modul(MODUL) or not profil.modul("siet"):
                raise ChybaUcenia("Učenie alebo sieť domácností je vypnutá.")
            stavy = {n["cislo"]: n["stav"] for n in navrhy_modul().Navrhy().nacitaj()}
            with u.uprav() as s:
                vety = do_siete(s, stavy)
            print("\n".join(vety) or "Do siete teraz nič nečaká, alebo sieť nebeží.")
    except ChybaUcenia as e:
        print(str(e), file=sys.stderr)
        return 1
    except Exception as e:                  # obsah chyby do výpisu nepatrí, mohol by niesť vetu
        print(f"Nepodarilo sa to ({type(e).__name__}). Skúste to znova; keď to nepomôže, povedzte to správcovi domácnosti.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
