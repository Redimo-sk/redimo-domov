#!/usr/bin/env python3
"""Stránka Domov v Home Assistante: z profilu a zapnutých modulov, len zo vstavaných kariet.

  kardea_ha_stranka.py over    nič nemení
  kardea_ha_stranka.py nastav  vytvorí alebo obnoví stránku a ponúkne tému redimo_domov; dá sa opakovať

Stránka má adresu `redimo-domov` (Home Assistant chce v adrese pomlčku a časť Pomoc v nej dopĺňa krok 13). Program si
pamätá odtlačok toho, čo do nej naposledy uložil. Keď sa stránka líši, upravil ju človek: ostane a nová verzia sa
ponúkne ako druhá stránka. Cudzie stránky sa nemenia. Kartu s dokladom (kardea_ha_pomoc.py) do odtlačku neráta.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = niečo chýba, 3 = nedá sa použiť.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
import kardea_ha_pomoc as pomoc
import kardea_ha_subory
import kardea_moduly as km
import kardea_suhlasy as suhlasy
from kardea_ha_priprava import ETC, ChybaHa, Ha, zistenie

STRANKA, NOVA = pomoc.STRANKA, pomoc.STRANKA + "-nova"
NAZVY = {STRANKA: "Domov", NOVA: "Domov (nová verzia)"}
STAV = Path("/var/lib/kardea/stranka.json")
TEMA = "redimo_domov"
TEMA_SUBOR = "packages/redimo_domov_vzhlad.yaml"
RADA = "Spustite krok 09-moduly."
NAJVIAC_VIET = 5
# Tému načíta služba frontend.reload_themes; bez tohto by zápis témy reštartoval celý Home Assistant.
kardea_ha_subory.OBNOVA.setdefault("frontend", "reload_themes")

# Tlačidlá: modul, jeho skript pre hlas, nápis a ikona.
TLACIDLA = (("rano_vecer", "noc", "Dobrú noc", "mdi:weather-night"),
            ("odchod", "odchadzame", "Odchádzame", "mdi:home-export-outline"),
            ("odchod", "prisli", "Prišli sme", "mdi:home-import-outline"),
            ("spotrebice", "vysavac", "Povysávať", "mdi:robot-vacuum"))

# Čo modul v tomto dome nerobí, lebo na to nemá zariadenie: začiatok roly a veta. Stránka tak nesľubuje viac, než dom vie.
NEMA = {
    "hlas": (("oznamenia.telefony", "Do telefónu zatiaľ nepíšem, nemám kam. Správy ukazujem len tu, v Home Assistante."),),
    "svetla": (("svetla.pohyb_", "Pri pohybe nerozsvecujem, nemám na to určený snímač."),),
    "dohlad": (("chladenie.mraznicka", "Mrazničku nestrážim, nemám v nej teplomer."),),
    "budik": (("budik.svetlo", "Pred budením nerozsvecujem, nemám na to určené svetlo."),
              ("kalendar.rodina", "Sviatky poznám, voľno nie, nemám určený spoločný kalendár.")),
    "rano_vecer": (("pocasie.domov", "Počasie nepoviem, nemám určenú predpoveď."),
                   ("kalendar.rodina", "Udalosti nepoviem, nemám určený spoločný kalendár.")),
    "spotrebice": (("spotrebice.vysavac", "Vysávač neovládam, nemám ho určený."),),
    "vzduch": (("vzduch.ventilator_", "Vlhkosť neodsávam, nemám určený ventilátor."),),
    "casovac": (("oznamenia.telefony", "Minútka spustená v telefóne sa ozve len tu, nemám telefón, do ktorého smiem písať."),),
}
# Nastavenia podľa toho, čo človek chce, nie podľa modulov: nadpis a pri každej voľbe veta, čo dom spraví. Predvolenú hodnotu
# berie stránka z modul.json. Voľba, ktorá v žiadnej skupine nie je, ostane pri svojom module.
P = "input_boolean.redimo_domov_", "input_number.redimo_domov_", "input_datetime.redimo_domov_", "input_select.redimo_domov_"
SKUPINY = (
    ("Ráno", {
        P[0] + "rano_vecer_bez_budika": "Keď nie je nastavený budík, poviem ranný prehľad o desiatej.",
        P[0] + "rano_vecer_volno": "Cez víkend, sviatok a voľno poviem ráno len to najdôležitejšie.",
        P[3] + "budik_sviatky": "Či budík na pracovné dni zvoní aj cez sviatky a voľno.",
        P[1] + "budik_hlasitost": "Ako nahlas budík zvoní.",
        P[1] + "budik_trvanie": "Najdlhšie takto dlho budík zvoní, potom stíchne sám.",
        P[1] + "budik_svitanie": "Takto dlho pred budíkom začnem pomaly rozsvecovať.",
        P[0] + "budik_radio": "Budím rádiom namiesto melódie.",
        "input_text.redimo_domov_budik_stanica": "Adresa rádia, ktorým budím."}),
    ("Večer", {
        P[0] + "rano_vecer_pripomienka": "Večer pripomeniem zajtrajší program, počasie a budík. Keď na zajtra nič nie je, mlčím.",
        P[2] + "rano_vecer_pripomienka_cas": "V tento čas pripomeniem zajtrajšok.",
        P[0] + "rano_vecer_suhrn": "Večer zhrniem deň bez čítania súkromných údajov.",
        P[2] + "rano_vecer_suhrn_cas": "V tento čas poviem zhrnutie.",
        P[0] + "rano_vecer_kratko": "Poviem najviac dve časti.",
        P[0] + "rano_vecer_dom": "Zhrniem stav domu a čo dnes robil.",
        P[0] + "rano_vecer_ulohy": "Pripomeniem, že čakajú úlohy.",
        P[0] + "rano_vecer_pocasie": "Pridám predpoveď na zajtra.",
        P[0] + "budik_otazka": "Večer sa opýtam, keď na zajtra nie je nastavený budík.",
        P[2] + "pamat_vecer": "V tento čas pripomeniem domáce termíny na zajtra.",
        P[0] + "dohlad_noc": "Keď sa dom ukladá spať, napíšem, čo ostalo otvorené alebo odomknuté.",
        P[2] + "dohlad_noc_cas": "Čo ostalo otvorené, píšem najskôr v tento čas."}),
    ("Keď odídem", {
        P[0] + "odchod_niekto_doma": "Zapnite, keď je doma niekto bez telefónu. Dom sa potom nespráva ako prázdny.",
        P[0] + "svetla_prazdny_dom": "Keď nikto nie je doma, zhasnem, čo svietilo pri odchode.",
        P[0] + "tv_vypni_prazdnu": "Vypnem televízor v izbe, kde nikto nie je.",
        P[0] + "dovolenka": "Počas dovolenky nezvonia opakované budíky. Po návrate pripomeniem, aby ste ju vypli."}),
    ("Svietenie", {
        P[0] + "svetla_pohyb": "Pri pohybe v tme rozsvietim a keď sa nikto nehýbe, zhasnem.",
        P[1] + "svetla_pohyb_minuty": "Po toľkých minútach bez pohybu zhasnem, čo rozsvietil pohyb. Čo zapol človek, svieti dvakrát tak dlho.",
        P[1] + "svetla_jas": "Pri pohybe rozsvecujem, len keď je v izbe tmavšie.",
        P[0] + "svetla_noc": "Keď už všetci spia, zhasnem zabudnuté svetlá.",
        P[2] + "svetla_noc_cas": "Zabudnuté svetlá zhasínam najskôr v tento čas.",
        "input_text.redimo_domov_svetla_ozdobne_od": "Od tohto dátumu rozsvecujem ozdobné svetlá.",
        "input_text.redimo_domov_svetla_ozdobne_do": "Do tohto dátumu rozsvecujem ozdobné svetlá.",
        P[2] + "svetla_ozdobne_vecer_do": "Večer nechám ozdobné svetlá svietiť aspoň do tohto času.",
        P[2] + "svetla_ozdobne_rano_od": "Ráno rozsvietim ozdobné svetlá najskôr v tento čas.",
        P[0] + "svetla_ozdobne_prazdny": "Keď doma nikto nie je, zhasnem ozdobné svetlá."}),
    ("Teplo", {
        **{P[2] + f"kurenie_{v}{cast}": f"{kedy} od tohto času kúrim ako {ako}."
           for v, kedy in (("", "V pracovný deň"), ("vikend_", "Cez víkend"))
           for cast, ako in (("rano", "ráno"), ("den", "cez deň"), ("vecer", "večer"), ("noc", "v noci"))},
        P[1] + "kurenie_predstih": "Takto skoro pred budíkom začnem kúriť."}),
    ("Stráženie", {
        P[1] + "dohlad_mraznicka": "Keď je mraznička teplejšia, napíšem a poviem to.",
        P[1] + "dohlad_chladnicka": "Keď je chladnička teplejšia, napíšem a poviem to.",
        P[2] + "dohlad_udrzba": "V tento čas napíšem o slabých batériách a zariadeniach, ktoré sa neozývajú.",
        P[0] + "kamery_nahlas_noc": "Aj v noci poviem nahlas, keď kamera uvidí vonku osobu."}),
    ("Hlas", {
        P[0] + "ticho": "Správy len píšem, nahlas hovorím iba pri nebezpečenstve.",
        P[2] + "noc_od": "Od tohto času je noc: nahlas hovorím len pri nebezpečenstve, ostatné napíšem.",
        P[2] + "noc_do": "Do tohto času je noc.",
        P[0] + "prosba_deti": "O drobnú pomoc môžem poprosiť aj dieťa.",
        P[3] + "hlas": "Ktorým hlasom hovorím.",
        P[0] + "dnes": "Do rozhovoru s umelou inteligenciou pošlem súhrn dňa."}),
)
PREDVOLENE = f"script.{km.PREDPONA}predvolene"
DVERE = {"door", "window", "garage_door", "opening", "garage", "gate"}
BEZ_DVERI = "Čo ostalo na noc otvorené, nenapíšem, na dverách ani oknách nemám snímač."
BEZ_POLOHY = "Že ste odišli, sám nespoznám, nikto z domu nemá telefón s polohou. Povedzte „Odchádzame“."
NAKUP, MINUTKY = "todo.redimo_domov_nakup_zoznam", "sensor.redimo_domov_casovac"
# Oddiel vidno, len kým nejaká minútka beží. Názvy sú z reči, modul v nich nechá len písmená a číslice. Názov minútky z telefónu
# patrí len tomu, kto ju spustil, a stránku vidia všetci.
MINUTKY_TEXT = ("{% for c in state_attr('" + MINUTKY + "', 'bezia') or [] %}"
                "- **{{ ('' if c.osoba else c.nazov | string) | capitalize or 'Minútka' }}** skončí o {{ c.kedy | timestamp_custom('%H:%M:%S') }}\n"
                "{% endfor %}")

# Odhad nákladov na AI, ktorý sem posiela strážca hlasu. Text rozhovorov v ňom nie je.
NAKLADY = r"""
{%- set n = state_attr('sensor.redimo_domov_samokontrola', 'naklady') or {} -%}
{%- if n.get('den', '')[:7] != now().strftime('%Y-%m') -%}
  Umelá inteligencia tento mesiac podľa domu ešte nič nestála.
{%- else -%}
  {%- set dnes = n.dnes if n.den == now().strftime('%Y-%m-%d') else 0 -%}
  {{- '**Umelá inteligencia, odhad v dolároch:** dnes ' ~ ('%.2f' % dnes) | replace('.', ',') ~ ', tento mesiac '
      ~ ('%.2f' % n.mesiac) | replace('.', ',') ~ (' z ' ~ n.strop | int if n.strop else '') ~ '.\n' -}}
  {%- for d in n.druhy -%}
    {{- '\n- ' ~ d.co ~ ': ' ~ ('%.2f' % d.cena) | replace('.', ',') ~ ' (' ~ d.pocet ~ '×)' -}}
  {%- endfor -%}
  {%- if n.bez_ceny -%}
    {{- '\n\nCenu modelu ' ~ n.modely | join(', ') ~ ' dom nepozná, skutočná suma je vyššia.' -}}
  {%- endif -%}
  {%- if n.get('vynechane') -%}
    {{- '\n\nDočasne vynechané účty AI: ' ~ n.vynechane | join(', ') ~ '. Skontrolujte kredit a platnosť kľúča.' -}}
  {%- endif -%}
  {{- '\n\nPresnú sumu ukáže účet u poskytovateľa.' -}}
{%- endif -%}
"""
BEZ_UCTU_HLASU = "Prirodzeným hlasom nehovorím, potrebujem naň účet Google alebo Mistral. Používam miestny hlas."

# Čo dom dnes urobil sám, od najnovšieho, a čo našla nočná kontrola. Posiela ich denník integrácie a strážca hlasu.
DENNIK = r"""
{%- set dom = state_attr('sensor.redimo_domov_samokontrola', 'dom') or {} -%}
{%- set dnes = (dom.get('riadky') or []) | selectattr('den', 'eq', now().strftime('%Y-%m-%d'))
    | sort(attribute='cas', reverse=true) -%}
{{- '**Čo dom dnes urobil sám:** ' ~ ('' if dnes else 'zatiaľ nič.' if dom else 'nevie sa, denník domu sa nespustil.') -}}
{%- for r in dnes[:15] -%}
  {%- set ns = namespace(kde=[]) -%}
  {%- for e in r.kde -%}{%- set ns.kde = ns.kde + [state_attr(e, 'friendly_name') or e.split('.')[1]] -%}{%- endfor -%}
  {{- '\n- ' ~ r.cas | timestamp_custom('%H:%M') ~ ' ' ~ r.meno ~ (' (' ~ r.behov ~ '×)' if r.behov > 1 else '') ~ ': '
      ~ ns.kde | join(', ') -}}
{%- endfor -%}
"""
KONTROLA = r"""
{%- set k = state_attr('sensor.redimo_domov_samokontrola', 'kontrola') or {} -%}
{{- '**Nočná kontrola domu' ~ (' ' ~ k.cas | timestamp_custom('%d. %m. o %H:%M') if k else '') ~ ':** '
    ~ ('ešte nebežala.' if not k else '' if k.nalezy else 'nič nenašla.') -}}
{%- for n in k.get('nalezy') or [] -%}{{- '\n- ' ~ (n.co ~ ' ' ~ n.rada) | trim -}}{%- endfor -%}
"""

# Komu dom v sieti domácností verí najviac a prečo. Rozhoduje sa podľa toho sám, spoločné číslo siete je len informácia.
DOVERA = r"""
{%- set siet = state_attr('sensor.redimo_domov_samokontrola', 'siet') or {} -%}
{{- '**Komu dom v sieti domácností verí najviac:** ' ~ ('' if siet.get('dovera') else 'zatiaľ nikomu, s nikým nemá dosť skúseností.'
    if siet.get('zapnuta') else 'dom v sieti nie je.') -}}
{%- for d in siet.get('dovera') or [] -%}{{- '\n- ' ~ d.uzol ~ '. ' ~ d.veta -}}{%- endfor -%}
"""

# Jedna veta o dome. Druhy snímačov sa hľadajú až v Home Assistante, nový snímač sa tak ráta hneď.
VETA = r"""
{%- set nevsimat = NEVSIMAT -%}
{%- set ns = namespace(zle=[], slepe=[], strazim=0) -%}
{%- set druhy = {'moisture': 'Voda na zemi', 'smoke': 'Dym', 'gas': 'Uniká plyn', 'carbon_monoxide': 'Oxid uhoľnatý'} -%}
{%- for s in states.binary_sensor if s.attributes.get('device_class') in druhy and s.entity_id not in VYNECHAT -%}
  {%- set ns.strazim = ns.strazim + 1 -%}
  {%- if s.state == 'on' -%}
    {%- set ns.zle = ns.zle + [druhy[s.attributes.get('device_class')] ~ ': ' ~ (area_name(s.entity_id) or s.name)] -%}
  {%- elif s.state != 'off' -%}{%- set ns.slepe = ns.slepe + [s.name] -%}{%- endif -%}
{%- endfor -%}
{%- if DOHLAD -%}
  {%- for co, teplomery, prah, nahrada in CHLADENIE -%}
    {%- for e in teplomery -%}
      {%- set ns.strazim = ns.strazim + 1 -%}
      {%- set t = states(e) | float(none) -%}
      {%- if t is none -%}{%- set ns.slepe = ns.slepe + [co] -%}
      {%- elif t > states(prah) | float(nahrada) -%}{%- set ns.zle = ns.zle + [co ~ ' je príliš teplá'] -%}{%- endif -%}
    {%- endfor -%}
  {%- endfor -%}
  {%- set garaze = namespace(z=GARAZE) -%}
  {%- for s in states.binary_sensor if s.attributes.get('device_class') == 'garage_door' -%}
    {%- set garaze.z = garaze.z + [s.entity_id] -%}
  {%- endfor -%}
  {%- for s in states.cover if s.attributes.get('device_class') == 'garage' -%}
    {%- set garaze.z = garaze.z + [s.entity_id] -%}
  {%- endfor -%}
  {%- for co, zoznam in [('Otvorená garáž', garaze.z | unique | reject('in', nevsimat) | list), ('Otvorené vchodové dvere', VCHODY)] -%}
    {%- for e in zoznam -%}
      {%- set ns.strazim = ns.strazim + 1 -%}
      {%- if states(e) in ['on', 'open', 'opening'] -%}{%- set ns.zle = ns.zle + [co] -%}
      {%- elif states(e) in ['unknown', 'unavailable'] -%}{%- set ns.slepe = ns.slepe + [states[e].name if states[e] else co] -%}{%- endif -%}
    {%- endfor -%}
  {%- endfor -%}
  {%- for s in states.binary_sensor if s.attributes.get('device_class') == 'window' and s.entity_id not in nevsimat -%}
    {%- set ns.strazim = ns.strazim + 1 -%}
    {%- if s.state == 'on' -%}{%- set ns.zle = ns.zle + ['Otvorené okno: ' ~ (area_name(s.entity_id) or s.name)] -%}
    {%- elif s.state != 'off' -%}{%- set ns.slepe = ns.slepe + [s.name] -%}{%- endif -%}
  {%- endfor -%}
  {%- for s in states.sensor | list + states.binary_sensor | list
      if s.attributes.get('device_class') == 'battery' and s.entity_id not in nevsimat -%}
    {%- set z = device_id(s.entity_id) -%}
    {%- if not (z and device_entities(z) | select('match', '(device_tracker|vacuum|lawn_mower)[.]') | list)
        and (s.state == 'on' if s.domain == 'binary_sensor' else s.state | float(100) < 15) -%}
      {%- set ns.zle = ns.zle + ['Slabá batéria: ' ~ s.name] -%}
    {%- endif -%}
  {%- endfor -%}
{%- endif -%}
{%- set nevidim = 'Nevidím na: ' ~ ns.slepe | unique | list | join(', ') ~ '.' if ns.slepe else '' -%}
{%- if ns.zle -%}
  {{- '**Niečo treba riešiť.**\n\n- ' ~ ns.zle | unique | list | join('\n- ') ~ ('\n\n' ~ nevidim if nevidim else '') -}}
{%- elif ns.slepe -%}
  {{- 'Neviem to povedať o všetkom. ' ~ nevidim -}}
{%- elif ns.strazim -%}
  V tom, čo strážim, je všetko v poriadku.
{%- else -%}
  Neviem, či je všetko v poriadku, nemám tu žiadny snímač na stráženie.
{%- endif -%}
"""


# --- čo domácnosť má ---------------------------------------------------------------------------

def viditelne(stavy: list, register: list, zariadenia: list) -> dict:
    """{entita: (stav, oblasť)} toho, čo sa smie ukázať; skryté, vypnuté a servisné sa vynechajú."""
    oblasti = {z["id"]: z.get("area_id") for z in zariadenia}
    zaznamy = {z["entity_id"]: z for z in register}
    vysledok = {}
    for s in stavy:
        z = zaznamy.get(s["entity_id"]) or {}
        if not (z.get("hidden_by") or z.get("disabled_by") or z.get("entity_category")):
            vysledok[s["entity_id"]] = (s, z.get("area_id") or oblasti.get(z.get("device_id")))
    return vysledok


def zobrazene(moduly: dict, plan, entity: dict) -> list:
    """Zapnuté moduly, ktoré v dome naozaj sú. Modul, čo čaká na doplnenie, len keď z neho niečo beží."""
    def bezi(m):
        return any(e in entity for e in [*(e for e, _ in m.nastavenia), *m.pre_ai])
    return [moduly[i] for i in kardea_domacnost.ZNAME_MODULY
            if i in moduly and (i in plan.nasadit or i in plan.caka and bezi(moduly[i]))]


# --- karty -------------------------------------------------------------------------------------

def dlazdica(entita: str, meno: str | None = None, **dalsie) -> dict:
    """Dlaždica cez celú šírku; svetlo a prepínač sa prepnú ťuknutím kamkoľvek."""
    karta = {"type": "tile", "entity": entita, "grid_options": {"columns": "full"}, **dalsie}
    domena = entita.partition(".")[0]
    if meno:
        karta["name"] = meno
    if domena in ("light", "switch", "input_boolean"):
        karta["tap_action"] = karta["icon_tap_action"] = {"action": "toggle"}
    elif domena == "input_number":
        karta["features"] = [{"type": "numeric-input", "style": "buttons"}]
    elif domena == "input_select":
        karta["features"] = [{"type": "select-options"}]
    return karta


def text_karta(text: str) -> dict:
    return {"type": "markdown", "content": text, "grid_options": {"columns": "full"}}


def karta_modulu(text: str) -> dict:
    """Text z modulu, aj z vetvy a doplnku. Kartu Home Assistant vyhodnotí ako šablónu aj ako Markdown, preto bez znakov,
    ktorými by prečítala stav domu alebo načítala obrázok z cudzej adresy."""
    return text_karta(re.sub(r"[{}<>\[\]]", " ", text))


def cudzi_text(text: str, najviac: int = 300) -> str:
    """Text, ktorý nenapísalo Redimo, na jednom riadku: bez nadpisov, zvýraznenia a adries, z ktorých by karta spravila odkaz."""
    return " ".join(re.sub(r"\S*(?:://|www\.|@)\S*|[^\w\s.,:;?!%°/()„“”‚‘'\"+–—-]", " ", text).split())[:najviac]


def nazov(modul) -> str:
    return cudzi_text(modul.nazov, 40) if modul.mimo_vydania else modul.nazov


def opis(modul) -> str:
    """Čo modul robí. Pri module z vetvy je jasné, že to nehovorí dom ani Redimo."""
    if not modul.mimo_vydania:
        return modul.popis
    return ("Z vetvy, ktorú ste si zapli, text nepísalo Redimo: " if modul.z_vetvy else "") + cudzi_text(modul.popis)


def nema(modul, profil, entity: dict | None = None) -> str:
    """Čo modul v tejto domácnosti nerobí, lebo na to nemá zariadenie."""
    vety = [veta for rola, veta in NEMA.get(modul.id, ()) if not any(r.startswith(rola) for r in profil.roly)]
    if modul.id == "dohlad" and entity is not None and not any(
            e.startswith("lock.") or (s.get("attributes") or {}).get("device_class") in DVERE for e, (s, _) in entity.items()):
        vety.append(BEZ_DVERI)
    if modul.id == "odchod" and not any(o.pritomnost for o in profil.osoby if o.rola != "host"):
        vety.append(BEZ_POLOHY)
    if modul.id == km.ZAKLAD and profil.suhlas("prirodzeny_hlas") and not km.ucet_hlasu():
        vety.append(BEZ_UCTU_HLASU)
    return "".join(f"\n\n{veta}" for veta in vety)


def tlacidlo(napis: str, ikona: str, skript: str, **udaje) -> dict:
    return {"type": "button", "name": napis, "icon": ikona, "show_state": False, "grid_options": {"columns": "full", "rows": 2},
            "tap_action": {"action": "perform-action", "perform_action": skript, **({"data": udaje} if udaje else {})}}


def oddiel(nadpis: str, karty: list) -> dict:
    return {"type": "grid", "cards": [{"type": "heading", "heading": nadpis}, *karty]}


def slovom(hodnota, stav: dict) -> str:
    """Predvolená hodnota z modul.json tak, ako ju povie človek."""
    if hodnota is None:
        return "nenastavené"
    if isinstance(hodnota, bool):
        return "zapnuté" if hodnota else "vypnuté"
    if isinstance(hodnota, str):
        return hodnota[:5] if km.RE_CAS.fullmatch(hodnota) else hodnota
    jednotka = (stav.get("attributes") or {}).get("unit_of_measurement")
    return f"{hodnota}".replace(".", ",") + (f" {jednotka}" if jednotka else "")


def skupiny(ukazat: list, entity: dict) -> tuple[list, set]:
    """Oddiely nastavení podľa toho, čo človek chce, a voľby, ktoré v nich sú. Tlačidlo vráti predvolené hodnoty celej skupiny,
    až keď to človek potvrdí."""
    predvolene = {e: h for m in ukazat for e, h in m.nastavenia}
    oddiely, v_skupine = [], set()
    for nadpis, volby in SKUPINY:
        tu = [(e, veta) for e, veta in volby.items() if e in predvolene and e in entity]
        if not tu:
            continue
        karty = [k for e, veta in tu
                 for k in (dlazdica(e), karta_modulu(f"{veta} Predvolene: {slovom(predvolene[e], entity[e][0])}."))]
        vratit = {e: predvolene[e] for e, _ in tu if predvolene[e] is not None}
        if vratit and PREDVOLENE in entity:
            karta = tlacidlo("Vrátiť predvolené", "mdi:restore", PREDVOLENE, nastavenia=vratit)
            karta["tap_action"]["confirmation"] = {
                "text": f"Vrátiť všetky nastavenia v časti {nadpis} na predvolené? Čo ste v nej zmenili, sa stratí."}
            karty.append(karta)
        oddiely.append(oddiel(nadpis, karty))
        v_skupine.update(e for e, _ in tu)
    return oddiely, v_skupine


def miestnost(m, profil, entity: dict) -> list:
    """Svetlo, teplota a čo hrá. Prázdny zoznam, keď miestnosť nič z toho nemá."""
    tu = sorted(e for e, (_, oblast) in entity.items() if m.oblast_ha and oblast == m.oblast_ha)

    def druh(e, domena):
        return e.partition(".")[0] == domena

    def atribut(e, meno):
        return (entity[e][0].get("attributes") or {}).get(meno)
    svetla = [e for e in profil.roly_zoznam(f"svetla.{m.id}")
              if e in entity and profil.zariadenia.get(e, "bezne") == "bezne"] or [e for e in tu if druh(e, "light")]
    mimo = {e for rola in ("chladenie.mraznicka", "chladenie.chladnicka", "pocasie.teplota", "kurenie.kotol")
            for e in profil.roly_zoznam(rola)}
    kurenie = [e for e in tu if druh(e, "climate") and e not in mimo and atribut(e, "current_temperature") is not None]
    teplomery = [e for e in tu if druh(e, "sensor") and e not in mimo and atribut(e, "device_class") == "temperature"]
    hraju = [e for e in tu if druh(e, "media_player")]
    if m.reproduktor in entity:
        hraju = [m.reproduktor, *(e for e in hraju if e in profil.roly_zoznam("tv.televizory") and e != m.reproduktor)]
    karty = [dlazdica(e, "Svetlo" if len(svetla) == 1 else None) for e in svetla]
    if kurenie:
        karty.append(dlazdica(kurenie[0], "Teplota", state_content=["current_temperature", "state"]))
    elif teplomery:
        karty.append(dlazdica(teplomery[0], "Teplota"))
    return karty + [dlazdica(e, "Hrá" if len(hraju) == 1 else None, state_content=["state", "media_title"]) for e in hraju]


def veta_o_dome(profil, dohlad: bool) -> str:
    def roly(meno):
        return list(profil.roly_zoznam(meno))
    prah = f"input_number.{km.PREDPONA}dohlad_"
    hodnoty = {
        "NEVSIMAT": roly("dom.nehlasit"), "VYNECHAT": roly("dom.nehlasit") + roly("pocasie.dazd"),
        "CHLADENIE": [["Mraznička", roly("chladenie.mraznicka"), prah + "mraznicka", -10],
                      ["Chladnička", roly("chladenie.chladnicka"), prah + "chladnicka", 8]],
        "GARAZE": roly("dvere.garaz"), "VCHODY": roly("dvere.vchod")}
    text = VETA.replace("DOHLAD", "true" if dohlad else "false")
    for meno, hodnota in hodnoty.items():
        text = text.replace(meno, json.dumps(hodnota, ensure_ascii=False))
    return text.strip()


def vety(modul, profil, plan, moduly=()) -> list:
    """Najviac päť viet zo vzorky.json, každá na inú vec, a len také, ktorým táto domácnosť rozumie."""
    if modul.id == "doplnok_naucene" or modul.id not in plan.nasadit or not (modul.cesta / "vety.yaml.tpl").exists():
        return []
    subory, _ = km.vypln_modul(modul, profil, plan.nasadit, moduly=moduly)
    zamery = set(yaml.safe_load(subory[km.cesty(modul.id)["vety"]])["intents"]) - km.Z_INTEGRACIE.get(modul.id, set())
    izby = {m.id for m in profil.miestnosti}
    vybrane = {}
    try:
        for v in json.loads((modul.cesta / "vzorky.json").read_text(encoding="utf-8")):
            hodnoty = v.get("hodnoty") or {}
            if v["zamer"] in zamery and "poschodie" not in hodnoty and hodnoty.get("izba", next(iter(izby), None)) in izby:
                vybrane.setdefault(v["zamer"], cudzi_text(v["veta"], 90) if modul.mimo_vydania else v["veta"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return []                             # úprava modulu v domácnosti vzorky mať nemusí, stránku to nezastaví
    return list(vybrane.values())[:NAJVIAC_VIET]


def o_zalohach(doklad: str) -> str:
    """Stav záloh zo dokladu o odovzdaní; mozog sám na zálohy nevidí."""
    odsek = doklad.partition("## Zálohy\n\n")[2].partition("\n\n")[0]
    if odsek.startswith("Domácnosť sa zálohuje"):
        return "Podľa dokladu o odovzdaní: " + odsek.partition(". ")[0].rstrip(".") + "."
    if odsek.startswith("Domácnosť sa zatiaľ nezálohuje"):
        return "Podľa dokladu o odovzdaní sa domácnosť zatiaľ nezálohuje."
    if odsek.startswith("Zálohu ste "):
        return "Podľa dokladu o odovzdaní ste zálohu odložili, domácnosť sa nezálohuje."
    if odsek.startswith("Miesto zálohy je vybrané"):
        return "Podľa dokladu o odovzdaní denná záloha ešte nie je zapnutá."
    return "Či sa domácnosť zálohuje, odtiaľto zatiaľ neviem."


def _z_korena(meno: str) -> str:
    """V repozitári je súbor v koreni, na stroji mozog v /opt/kardea."""
    for p in Path(__file__).resolve().parents[1:4]:
        if (p / meno).is_file():
            return (p / meno).read_text(encoding="utf-8").strip()
    return ""


def verzia() -> str:
    return _z_korena("VERZIA")


def o_programe() -> str:
    """Autor, licencia a záruka po slovensky. Licencia žiada, aby sa k nim človek dostal z každej stránky programu."""
    odseky = _z_korena("NOTICE").partition("\n\nThis program is free software")[0].split("\n\n")
    return "\n\n".join((o.replace("\n", "\n\n") if i < 2 else o.replace("\n", " ")) for i, o in enumerate(odseky))


def stranka(profil, moduly: dict, plan, entity: dict, doklad: str, s_temou: bool, spravcovia: tuple = ()) -> dict:
    """`spravcovia` sú účty, ktoré vidia vety, ktorým dom nerozumel. Bez nich ich nevidí nikto."""
    ukazat = zobrazene(moduly, plan, entity)
    mena = {m.id for m in ukazat}
    domov = [{**oddiel("Ako je doma", [text_karta(veta_o_dome(profil, "dohlad" in mena))]), "column_span": 3}]
    if "svetla" in mena and moduly["svetla"].pozastavit and "input_boolean.redimo_domov_svetla_pohyb" in entity:
        domov.append(oddiel("Rozsvecovanie pri pohybe", [
            tlacidlo(text, "mdi:motion-sensor", "redimo_domov.pozastav", co="svetla_pohyb", dokedy=volba)
            for volba, text in (("1", "Pozastaviť na hodinu"), ("zajtra", "Do zajtra do 6.00"),
                                ("trvalo", "Kým nezapnem"), ("obnov", "Obnoviť"))]))
    if "casovac" in mena and MINUTKY in entity:
        domov.append({**oddiel("Minútky", [text_karta(MINUTKY_TEXT), tlacidlo(
            "Zrušiť všetky", "mdi:timer-off-outline", f"script.{km.PREDPONA}casovac_zrus", vsetky=True)]),
            "visibility": [{"condition": "state", "entity": MINUTKY, "state_not": ["unknown", "unavailable"]}]})
    for m in profil.miestnosti:
        if karty := miestnost(m, profil, entity):
            domov.append(oddiel(m.nazov, karty))
    if "nakup" in mena and NAKUP in entity:
        domov.append(oddiel("Nákup", [{"type": "todo-list", "entity": NAKUP, "grid_options": {"columns": "full"}}]))
    tlacidla = []
    for id_, co, napis, ikona in TLACIDLA:
        skript = f"script.{km.PREDPONA}{id_}_{co}"
        if id_ in mena and skript in moduly[id_].pre_ai and skript in entity:
            tlacidla.append(tlacidlo(napis, ikona, skript))
    if tlacidla:
        domov.append(oddiel("Jedným ťuknutím", tlacidla))
    podla_cloveka, v_skupine = skupiny(ukazat, entity)
    o_moduloch = [oddiel(nazov(m), [karta_modulu(opis(m) + nema(m, profil, entity)),
                                   *(dlazdica(e) for e, _ in m.nastavenia if e in entity and e not in v_skupine)]) for m in ukazat]
    for o in (o for o, m in zip(o_moduloch, ukazat) if m.id == "samokontrola"):
        o["cards"] += [text_karta(t.strip()) for t in (KONTROLA, DENNIK, DOVERA, NAKLADY)]
    for o in (o for o, m in zip(o_moduloch, ukazat) if m.id == "ucenie"):
        o["cards"].append({"type": "custom:redimo-ucenie"})
        o["visibility"] = [{"condition": "user", "users": list(spravcovia)}]          # čo kto povedal, nie je pre hostí a deti
    for o in (o for o, m in zip(o_moduloch, ukazat) if m.id == "hlas"):
        for m in profil.miestnosti:
            prepinac = f"input_boolean.redimo_domov_okno_{m.id}"
            verzia_jednotky = f"input_text.redimo_domov_overena_{m.id}"
            if m.satelit and prepinac in entity and verzia_jednotky in entity:
                o["cards"].extend([dlazdica(verzia_jednotky), dlazdica(prepinac)])
    nastavenia = podla_cloveka + o_moduloch
    if spravcovia:
        karty = []
        for nazov_temy, moznosti in suhlasy.TEMY.values():
            riadky = [f"**{nazov_temy}**", ""]
            for vec, moznost in moznosti.items():
                stav = "zapnuté" if suhlasy.zapnute(profil.suhlasy, vec) else "vypnuté"
                riadky.append(f"- {moznost.nazov} – {stav}")
            karty.append(text_karta("\n".join(riadky)))
        nastavenia.append({**oddiel("Súhlasy", karty),
                           "visibility": [{"condition": "user", "users": list(spravcovia)}]})
    povely = [karta_modulu(f"**{nazov(m)}**\n\n" + "\n".join(f"- „{v}“" for v in vs))
              for m in ukazat if (vs := vety(m, profil, plan, moduly))]
    o_dome = o_zalohach(doklad) + (f"\n\nRedimo Domov, verzia {verzia()}." if verzia() else "")
    casti = [oddiel("Čo môžete povedať", povely)] if povely else []
    casti.append(oddiel("Zálohy a verzia", [text_karta(o_dome)]))
    if text := o_programe():
        casti.append(oddiel("O programe", [text_karta(text)]))
    pohlady = [{"type": "sections", "title": titul, "path": cesta, "max_columns": 3, "sections": sekcie}
               for titul, cesta, sekcie in (("Domov", "domov", domov), ("Nastavenia", "nastavenia", nastavenia),
                                            ("Pomoc", pomoc.CAST, casti))]
    if s_temou:
        for p in pohlady:
            p["theme"] = TEMA
    return {"views": pohlady}


def tema() -> str:
    """Farby Redimo ako akcent. Text aspoň 16 bodov, prvky na ovládanie aspoň 44 bodov."""
    pismo = {f"ha-font-size-{v}": "16px" for v in ("3xs", "2xs", "xs", "s", "m")}
    rozmery = {**pismo, "ha-font-size-l": "18px", "ha-tile-info-primary-font-size": "16px",
               "ha-tile-info-secondary-font-size": "16px", "feature-height": "44px"}

    def farby(pozadie, karta, text, druhy, hlavna, na_hlavnej, akcent, na_akcente):
        return {"primary-background-color": pozadie, "card-background-color": karta, "ha-card-background": karta,
                "primary-text-color": text, "secondary-text-color": druhy, "primary-color": hlavna,
                "text-primary-color": na_hlavnej, "accent-color": akcent, "text-accent-color": na_akcente,
                "app-header-background-color": karta, "app-header-text-color": text}
    rezimy = {"light": farby("#f4f6f8", "#ffffff", "#141414", "#4a4a4a", "#0d6ba0", "#ffffff", "#12b0c4", "#111111"),
              "dark": farby("#111111", "#1c1c1c", "#f0f0f0", "#b8b8b8", "#12b0c4", "#111111", "#0d6ba0", "#ffffff")}
    return ("# Téma Redimo Domov. Ručné zmeny sa prepíšu; vlastnú tému si vyberiete vo svojom profile.\n"
            + yaml.safe_dump({"frontend": {"themes": {TEMA: {**rozmery, "modes": rezimy}}}}, sort_keys=False))


# --- uloženie ----------------------------------------------------------------------------------

def bez_dokladu(nastavenie: dict) -> dict:
    """Kópia bez karty s dokladom, ktorú do časti Pomoc vkladá iný program; úpravou človeka nie je."""
    def doklad(k):
        return k.get("type") == "markdown" and str(k.get("content", "")).startswith(pomoc.ZNACKA)
    kopia = copy.deepcopy(nastavenie)
    for pohlad in kopia.get("views") or []:
        oddiely = []
        for o in pohlad.get("sections") or []:
            karty = o.get("cards") or []
            zvysok = [k for k in karty if not doklad(k)]
            if zvysok or not karty:
                oddiely.append({**o, "cards": zvysok})
        if "sections" in pohlad:
            pohlad["sections"] = oddiely
        if "cards" in pohlad:
            pohlad["cards"] = [k for k in pohlad["cards"] if not doklad(k)]
    return kopia


def odtlacok(nastavenie: dict) -> str:
    text = json.dumps(bez_dokladu(nastavenie), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def nacitaj_stav(cesta: Path) -> dict:
    try:
        return {str(k): str(v) for k, v in json.loads(cesta.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        return {}                             # bez záznamu sa odlišná stránka berie ako upravená a neprepíše sa


async def _obsah(ha, adresa: str) -> dict | None:
    try:
        return await ha.zavolaj("lovelace/config", url_path=adresa)
    except ChybaHa as e:
        if "No config found" in str(e):       # iná chyba nesmie vyzerať ako prázdna stránka, prepísali by sme ju
            return None
        raise


async def uloz(ha, menit: bool, adresa: str, nove: dict, stranky: dict, cesta: Path) -> str:
    """aktualna, zapisana, treba (len pri kontrole), upravena alebo odstranena."""
    stav, cakam = nacitaj_stav(cesta), odtlacok(nove)
    zapisany, stara = stav.get(adresa), None
    if adresa not in stranky:
        # Zmazanú hlavnú stránku nevraciame; druhú len vtedy, keď je čo nové ponúknuť.
        if zapisany and (adresa == STRANKA or zapisany == cakam):
            return "odstranena"
    elif stranky[adresa].get("mode") != "storage":
        return "upravena"
    else:
        stara = await _obsah(ha, adresa)
    if stara is not None and odtlacok(stara) == cakam:
        vysledok = "aktualna"
    elif stara is not None and odtlacok(stara) != zapisany:
        return "upravena"
    elif not menit:
        return "treba"
    else:
        if adresa not in stranky:
            await ha.zavolaj("lovelace/dashboards/create", url_path=adresa, title=NAZVY[adresa], icon="mdi:home-heart",
                             show_in_sidebar=True, require_admin=False)
        obsah = copy.deepcopy(nove)
        if karta := pomoc.nasa_karta(pomoc.cast_pomoc(stara) or {}):
            pomoc.vloz(pomoc.cast_pomoc(obsah), karta["content"][len(pomoc.ZNACKA):])
        await ha.zavolaj("lovelace/config/save", url_path=adresa, config=obsah)
        vysledok = "zapisana"
    if menit and zapisany != cakam:
        cesta.parent.mkdir(parents=True, exist_ok=True)
        km.zapis_stav(cesta, {**stav, adresa: cakam})
    return vysledok


async def predvolena(ha) -> str:
    """Úvodnú stránku nastaví, len keď si ju domácnosť nevybrala."""
    try:
        dom = (await ha.zavolaj("frontend/get_system_data", key="core") or {}).get("value") or {}
        ja = (await ha.zavolaj("frontend/get_user_data", key="core") or {}).get("value") or {}
        if dom.get("default_panel") or ja.get("default_panel"):
            return "Vašu úvodnú stránku nechávam."
        await ha.zavolaj("frontend/set_system_data", key="core", value={**dom, "default_panel": STRANKA})
    except ChybaHa:
        return "Úvodnú stránku si môžete vybrať vo svojom profile."
    return "Otvorí sa ako úvodná."


async def stranky_domu(ha, menit: bool, nove: dict, cesta: Path) -> dict:
    stranky = {s.get("url_path"): s for s in await ha.zavolaj("lovelace/dashboards/list")}
    prvy_raz = STRANKA not in nacitaj_stav(cesta)
    hlavna = await uloz(ha, menit, STRANKA, nove, stranky, cesta)
    if hlavna == "zapisana":
        uvod = await predvolena(ha) if prvy_raz else ""
        return zistenie("stranka", True, f"Stránka Domov je pripravená. {uvod}".strip())
    if hlavna == "aktualna":
        return zistenie("stranka", True, "Stránka Domov je aktuálna.")
    if hlavna == "treba":
        return zistenie("stranka", False, "Stránka Domov chýba alebo je stará.", RADA)
    if hlavna == "odstranena":
        return zistenie("stranka", True, "Stránku Domov niekto odstránil, preto ju nevraciam.")
    if nacitaj_stav(cesta).get(STRANKA) == odtlacok(nove):
        return zistenie("stranka", True, "Stránku Domov ste si upravili, nechávam ju.")
    druha = await uloz(ha, menit, NOVA, nove, stranky, cesta)
    if druha == "treba":
        return zistenie("stranka", False, "Nová verzia stránky Domov ešte nie je ponúknutá.", RADA)
    co = {"zapisana": "Novú verziu nájdete na stránke Domov (nová verzia).",
          "aktualna": "Nová verzia je na stránke Domov (nová verzia).",
          "upravena": "Aj druhú stránku ste si upravili, nič nemením.",
          "odstranena": "Novú verziu ste odstránili, nevraciam ju."}[druha]
    return zistenie("stranka", True, f"Stránku Domov ste si upravili, nechávam ju. {co}")


async def _spravcovia(ha) -> tuple:
    """Účty správcov Home Assistanta. Keď sa nedajú zistiť, nikto."""
    try:
        return tuple(sorted(u["id"] for u in await ha.zavolaj("config/auth/list") or ()
                            if "system-admin" in (u.get("group_ids") or ()) and not u.get("system_generated")))
    except ChybaHa:
        return ()


async def _ma_vlastnu_temu(ha) -> bool:
    temy = await ha.zavolaj("frontend/get_themes") or {}
    return any(temy.get(k) not in (None, "default", TEMA) for k in ("default_theme", "default_dark_theme"))


async def priprav(menit: bool, profil, token: str, doklad: str = "", spojenie=Ha, zapis=None, moduly=None,
                  cesta: Path = STAV) -> tuple[int, list]:
    try:
        zapis = zapis or kardea_ha_subory.nastav
        moduly = km.nacitaj_moduly() if moduly is None else moduly
        async with spojenie(profil.adresa("ha"), {"token": token}) as ha:
            zle = [x for x in await zapis(ha, {TEMA_SUBOR: tema()}, menit) if not x["ok"]]
            entity = viditelne(await ha.zavolaj("get_states"), await ha.zavolaj("config/entity_registry/list"),
                               await ha.zavolaj("config/device_registry/list"))
            # Keď si domácnosť vybrala vlastnú tému, stránka ju nechá; našu si môže zvoliť.
            s_temou = not await _ma_vlastnu_temu(ha)
            spravcovia = await _spravcovia(ha)
            *_, nove = km.bez_chybnych(profil, moduly,
                                       lambda m, plan: stranka(profil, m, plan, entity, doklad, s_temou, spravcovia))
            z = [*zle, await stranky_domu(ha, menit, nove, cesta)]
    except km.ChybaModulu as e:
        return 3, [zistenie("stranka", False, str(e), km.RADA_VYDANIE)]
    except ChybaHa as e:
        return 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Spustite kontrolu kroku 04-ha.")]
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        return 3, [zistenie("spojenie", False, f"Stránka Domov sa nedá pripraviť ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží, a zopakujte krok.")]
    return (0 if all(x["ok"] for x in z) else 1), z


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("over", "nastav"):
        print("Použitie: kardea_ha_stranka.py over | nastav", file=sys.stderr)
        return 2
    try:
        profil = kardea_domacnost.nacitaj()
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    except (kardea_domacnost.ChybaProfilu, OSError) as e:
        kod, z = 3, [zistenie("profil", False, f"Chýba profil domácnosti alebo token ({type(e).__name__}).",
                              "Najprv dokončite kroky 04-ha a 06-domacnost.")]
    else:
        try:
            doklad = (ETC / pomoc.DOKLAD).read_text(encoding="utf-8")
        except OSError:
            doklad = ""                       # doklad vzniká až v kroku 13
        kod, z = asyncio.run(priprav(argv[0] == "nastav", profil, token, doklad))
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
