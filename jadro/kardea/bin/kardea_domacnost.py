"""Profil domácnosti Redimo Domov.

Jediné miesto, odkiaľ programy čítajú, čím sa jednotlivé domácnosti líšia.
Profil je priečinok so štyrmi JSON súbormi: domacnost.json, stroje.json,
miestnosti.json a roly.json. Modul smie mať navyše vlastné údaje v
moduly/<id modulu>.json. Prednastavená cesta je /etc/kardea/domacnost/,
premenná prostredia KARDEA_DOMACNOST ju prepíše. Žiadne sieťové volania.

Použitie: python3 -I kardea_domacnost.py over [cesta]
Návratový kód: 0 = profil v poriadku, 1 = chyby vypísané po riadkoch.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

PREDVOLENA_CESTA = Path("/etc/kardea/domacnost")
PREMENNA_CESTA = "KARDEA_DOMACNOST"

ZNAME_MODULY = (
    "hlas", "svetla", "hudba", "budik", "rano_vecer", "kurenie", "portal",
    "pamat", "kamery", "tv", "zavlaha", "agenti", "kanal", "odchod", "dohlad", "siet", "samokontrola",
    "nakup", "casovac", "spotrebice", "vzduch", "otazky",
)
ZNAME_ROLY_OSOB = ("vlastnik", "dospely", "dieta", "host")
ZNAME_OSLOVENIA = ("vykanie", "tykanie")
# Hlas o ne smie požiadať, až keď to vlastník výslovne povolí. Vykoná sa to po potvrdení človekom.
ZNAME_CITLIVE = ("zamky", "brany", "alarm", "kamery", "ventily", "ohrev")
BEZNE = "bezne"                     # zariadenie, o ktorom vlastník povedal, že citlivé nie je
# Čo je citlivé vždy, to profil inak zaradiť nevie. Rovnaké má triedenie.DOMENY, zhodu stráži test.
VZDY_CITLIVE = ("lock", "alarm_control_panel", "siren", "camera", "valve", "water_heater")
TEPLOTA_PREDVOLENA = {"najmenej": 7, "najviac": 26}
TEPLOTA_MRAZU = 7                  # pod touto nameranou teplotou dom zapne kúrenie, aby nezamrzla voda
TEPLOTA_ROZSAH = (5, 30)
# Najvyššia teplota, akú dovolí izbový termostat alebo klimatizácia. Kotol, bojler a sauna majú viac, chladnička menej.
IZBOVY_STROP = (25, 35)

RE_ID_DOMACNOSTI = re.compile(r"^[a-z0-9][a-z0-9-]{2,31}$")
RE_ID = re.compile(r"^[a-z0-9_]{2,24}$")
RE_DOPLNOK = re.compile(r"doplnok_[a-z0-9_]{2,24}")       # vlastný modul domácnosti z /opt/kardea/doplnky
RE_SUHLAS = re.compile(r"[a-z][a-z0-9_]{1,39}")
RE_ENTITY = re.compile(r"^[a-z][a-z0-9_]*\.[a-z0-9_]+$")
RE_KLUC_ROLY = re.compile(r"^[a-z_]+(\.[a-z0-9_]+)+$")
# Rola a jej názvy v starších profiloch, keď ju mal každý modul zvlášť.
STARE_ROLY = {"dom.nehlasit": ("dohlad.nestrazit", "odchod.nehlasit", "rano_vecer.nevsimat"),
              "tv.televizory": ("tv.televizor",)}
RE_CASOVE_PASMO = re.compile(r"^[A-Za-z_]+(/[A-Za-z_+0-9-]+)+$")
RE_HOSTNAM = re.compile(
    r"^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    r"(\.[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$"
)


class ChybaProfilu(ValueError):
    """Chyba v profile domácnosti: súbor, pole, čo je zle a čo s tým."""


def izbove_kurenie(atributy: dict) -> bool:
    """Stráži toto `climate` poistka teploty? Rovnakú podmienku má šablóna redimo_domov_poistky.yaml.tpl."""
    strop = atributy.get("max_temp")
    return (type(strop) in (int, float) and IZBOVY_STROP[0] <= strop <= IZBOVY_STROP[1]
            and atributy.get("temperature_unit") == "°C")


@dataclass(frozen=True)
class Asistentka:
    meno: str
    budiace_slovo: str
    oslovovanie: str


@dataclass(frozen=True)
class Osoba:
    id: str
    meno: str
    oslovenie: str
    rola: str
    pritomnost: str | None


@dataclass(frozen=True)
class Miestnost:
    id: str
    nazov: str
    kde: str
    kam: str
    oblast_ha: str
    satelit: str | None
    reproduktor: str | None
    hlasenia: bool


@dataclass(frozen=True)
class Miesto:
    """Domov, chata alebo iné miesto, o ktorom sa v domácnosti hovorí."""
    id: str
    nazov: str
    kde: str
    opis: str | None


@dataclass(frozen=True)
class Stroj:
    meno: str
    adresa: str
    port: int


@dataclass(frozen=True)
class Domacnost:
    cesta: str
    id: str
    nazov: str
    jazyk: str
    casove_pasmo: str
    asistentka: Asistentka
    osoby: tuple
    moduly: MappingProxyType
    stroje: MappingProxyType
    miestnosti: tuple
    roly: MappingProxyType
    citlive: MappingProxyType
    teplota: tuple
    miesta: tuple = ()
    brany_s_ochranou: tuple = ()       # brány, ktoré sa pred prekážkou samy zastavia; len tie smie hlas zatvoriť
    potvrdzuju: tuple = ()             # id osôb, ktoré okrem vlastníkov potvrdzujú žiadosti
    udaje_modulov: MappingProxyType = MappingProxyType({})
    zariadenia: MappingProxyType = MappingProxyType({})     # entita → druh z ZNAME_CITLIVE alebo BEZNE
    mraz: bool = True                  # ochrana pred zamrznutím; vypne ju len človek v profile
    suhlasy: MappingProxyType = MappingProxyType({})        # odpovede na otázky, ktoré prišli s novou verziou

    def urcene_zariadenia(self) -> dict:
        """Čo o zariadeniach povedal vlastník. Termostat z roly kurenie.kotol spúšťa kotol, preto je vždy ohrev. Vypínač v role
        závlahy púšťa vodu, preto je vždy ventil, aj keď to z mena nevidno. Snímač osôb z rolí kamier prezradí, kto je vonku,
        preto ho hlas ani AI nedostanú."""
        voda = [e for rola in ("zavlaha.okruhy", "zavlaha.hlavny") for e in self.roly_zoznam(rola) if e.startswith("switch.")]
        osoby = [e for rola in self.roly if rola == "kamery.osoby" or rola.startswith("kamery.osoba_")
                 for e in self.roly_zoznam(rola)]
        return {**self.zariadenia, **dict.fromkeys(self.roly_zoznam("kurenie.kotol"), "ohrev"), **dict.fromkeys(voda, "ventily"),
                **dict.fromkeys(osoby, "kamery")}

    def osoba(self, id_osoby: str) -> Osoba | None:
        for o in self.osoby:
            if o.id == id_osoby:
                return o
        return None

    def vlastnici(self) -> tuple:
        return tuple(o for o in self.osoby if o.rola == "vlastnik")

    def miestnost(self, id_miestnosti: str) -> Miestnost | None:
        for m in self.miestnosti:
            if m.id == id_miestnosti:
                return m
        return None

    def miestnost_podla_oblasti(self, oblast_ha: str) -> Miestnost | None:
        for m in self.miestnosti:
            if m.oblast_ha == oblast_ha:
                return m
        return None

    def rola(self, kluc: str, predvolene=None):
        hodnota = self.roly.get(kluc, predvolene)
        if isinstance(hodnota, tuple):
            return hodnota[0]
        return hodnota

    def roly_zoznam(self, kluc: str) -> tuple:
        hodnota = self.roly.get(kluc)
        if hodnota is None:
            return ()
        return hodnota if isinstance(hodnota, tuple) else (hodnota,)

    def modul(self, meno: str) -> bool:
        return bool(self.moduly.get(_znamy_modul(meno), False))

    def suhlas(self, id_: str) -> bool:
        """Dovolil človek nový tok údajov, poskytovateľa AI alebo citlivú funkciu? Bez odpovede nie."""
        return self.suhlasy.get(id_) is True

    def udaje(self, meno: str):
        """Vlastné údaje modulu z moduly/<id>.json, len na čítanie. Prázdne, keď ich domácnosť nemá.
        Že je to platný JSON objekt, overil profil, význam polí si overí modul."""
        return self.udaje_modulov.get(_znamy_modul(meno), MappingProxyType({}))

    def miesto(self, id_miesta: str) -> Miesto | None:
        return next((m for m in self.miesta if m.id == id_miesta), None)

    def potvrdzovatelia(self) -> tuple:
        """Osoby, ktoré smú v telefóne potvrdiť odomknutie, otvorenie brány, vypnutie alarmu a zapnutie ohrevu."""
        return tuple(o for o in self.osoby if o.rola == "vlastnik" or o.id in self.potvrdzuju)

    def citlive_povolene(self, druh: str) -> bool:
        """Smie hlas a AI o tento druh citlivých zariadení požiadať človeka? Priamo ich neovládajú nikdy."""
        if druh not in ZNAME_CITLIVE:
            raise ChybaProfilu(
                f"Neznámy druh citlivých zariadení '{druh}'. Známe druhy: {', '.join(ZNAME_CITLIVE)}."
            )
        return self.citlive.get(druh, False)

    def teplota_hranice(self) -> tuple:
        """Najnižšia a najvyššia povolená cieľová teplota v °C."""
        return self.teplota

    def adresa(self, meno: str, predvolene=None):
        stroj = self.stroje.get(meno)
        return stroj.adresa if stroj is not None else predvolene

    def url(self, meno: str, cesta: str = "", schema: str = "http") -> str:
        stroj = self.stroje.get(meno)
        if stroj is None:
            raise ChybaProfilu(
                f"Stroj '{meno}' nie je v stroje.json. "
                f"Doplňte ho tam s adresou a portom."
            )
        hostitel = f"[{stroj.adresa}]" if ":" in stroj.adresa else stroj.adresa
        zaklad = f"{schema}://{hostitel}:{stroj.port}"
        return zaklad + "/" + cesta.lstrip("/") if cesta else zaklad


def je_modul(meno: str) -> bool:
    """Modul jadra alebo doplnok domácnosti. Či doplnok naozaj existuje, vie až stroj, na ktorom leží."""
    return meno in ZNAME_MODULY or RE_DOPLNOK.fullmatch(meno) is not None


def _znamy_modul(meno: str) -> str:
    if not je_modul(meno):
        raise ChybaProfilu(f"Neznámy modul '{meno}'. Známe moduly: {', '.join(ZNAME_MODULY)}.")
    return meno


def _zmraz(x):
    if isinstance(x, dict):
        return MappingProxyType({k: _zmraz(v) for k, v in x.items()})
    return tuple(_zmraz(v) for v in x) if isinstance(x, list) else x


class _Hlasenia:
    """Zbiera všetky chyby profilu, aby sa dali vypísať naraz."""

    def __init__(self) -> None:
        self.zoznam: list[str] = []

    def chyba(self, subor: str, pole: str, co: str, rada: str) -> None:
        self.zoznam.append(f"{subor}: pole '{pole}': {co} {rada}")

    @property
    def ok(self) -> bool:
        return not self.zoznam


def _bez_opakovania(pary):
    objekt = dict(pary)
    if len(objekt) != len(pary):
        opakovane = sorted({k for k, _ in pary if sum(k == x for x, _ in pary) > 1})
        raise ValueError(f"opakované pole {', '.join(opakovane)}")
    return objekt


def _nacitaj_json(cesta: Path, h: _Hlasenia):
    if not cesta.is_file():
        h.chyba(cesta.name, "súbor", f"chýba súbor {cesta}",
                f"Vytvorte súbor {cesta.name} v priečinku profilu.")
        return None
    try:
        return json.loads(cesta.read_text(encoding="utf-8"), object_pairs_hook=_bez_opakovania)
    except (OSError, ValueError) as e:
        h.chyba(cesta.name, "súbor", f"nie je čitateľný JSON ({e})",
                "Opravte JSON súbor alebo ho vytvorte nanovo zo vzoru.")
        return None


def _je_objekt(hodnota, h: _Hlasenia, subor: str, pole: str) -> bool:
    if not isinstance(hodnota, dict):
        h.chyba(subor, pole, f"má byť objekt, je {type(hodnota).__name__}",
                "Doplňte objekt s povinnými poliami.")
        return False
    return True


def _skontroluj_pola(objekt: dict, povinne: set, h: _Hlasenia, subor: str,
                    pole: str, nepovinne=()) -> None:
    for kluc in objekt:
        if kluc not in povinne and kluc not in nepovinne:
            h.chyba(subor, f"{pole}.{kluc}", "neznáme pole",
                    f"Odstráňte pole '{kluc}' alebo ho premenujte podľa dokumentácie.")
    for kluc in povinne:
        if kluc not in objekt:
            h.chyba(subor, f"{pole}.{kluc}", "chýba povinné pole",
                    f"Doplňte pole '{kluc}'.")


def _retazec(hodnota, h: _Hlasenia, subor: str, pole: str) -> str | None:
    if not isinstance(hodnota, str) or not hodnota:
        h.chyba(subor, pole, "má byť neprázdny reťazec",
                "Doplňte textové pole.")
        return None
    return hodnota


def _entity(hodnota, h: _Hlasenia, subor: str, pole: str) -> str | None:
    if hodnota is None:
        return None
    if isinstance(hodnota, str) and RE_ENTITY.fullmatch(hodnota):
        return hodnota
    h.chyba(subor, pole,
            f"'{hodnota}' nie je platné entity_id (vzor {RE_ENTITY.pattern})",
            "Použite formát napríklad 'light.vzor_svetla' – malé písmená, bodka, bez medzier.")
    return None


def _over_teplotu(dane, h: _Hlasenia) -> tuple:
    subor, pole = "domacnost.json", "citlive.teplota"
    if not _je_objekt(dane, h, subor, pole):
        return (), True
    _skontroluj_pola(dane, set(), h, subor, pole, (*TEPLOTA_PREDVOLENA, "mraz"))
    mraz = dane.get("mraz", True)
    if not isinstance(mraz, bool):
        h.chyba(subor, f"{pole}.mraz", f"má byť true alebo false, je {mraz!r}",
                "Použite true (dom chráni pred zamrznutím) alebo false (len dom s vypustenou vodou).")
    od, do = TEPLOTA_ROZSAH
    hranice = {k: dane.get(k, v) for k, v in TEPLOTA_PREDVOLENA.items()}
    zle = [k for k, v in hranice.items() if type(v) is not int or not od <= v <= do]
    for kluc in zle:
        h.chyba(subor, f"{pole}.{kluc}", f"má byť celé číslo {od} až {do}, je {hranice[kluc]!r}",
                "Napíšte teplotu v stupňoch Celzia bez desatinných miest.")
    if not zle and hranice["najmenej"] >= hranice["najviac"]:
        h.chyba(subor, pole, f"najmenej ({hranice['najmenej']}) má byť nižšie než najviac ({hranice['najviac']})",
                "Opravte hranice teploty.")
    return (hranice["najmenej"], hranice["najviac"]), mraz


def _over_citlive(dane, h: _Hlasenia) -> tuple:
    """Povolené druhy a hranice teploty; čo chýba, má bezpečnú predvolenú hodnotu."""
    subor = "domacnost.json"
    if not _je_objekt(dane, h, subor, "citlive"):
        return MappingProxyType({}), (), (), (), MappingProxyType({}), True
    _skontroluj_pola(dane, set(), h, subor, "citlive", (*ZNAME_CITLIVE, "teplota", "brany_s_ochranou", "potvrdzuju",
                                                         "zariadenia"))
    povolene = {druh: dane.get(druh, False) for druh in ZNAME_CITLIVE}
    for druh, hodnota in povolene.items():
        if not isinstance(hodnota, bool):
            h.chyba(subor, f"citlive.{druh}", f"má byť true alebo false, je {hodnota!r}",
                    "Použite true (hlas smie požiadať, potvrdí to človek) alebo false (nesmie).")
    brany = [_entity(e, h, subor, f"citlive.brany_s_ochranou[{i}]")
             for i, e in enumerate(_zoznam_bez_opakovania(dane, "brany_s_ochranou", h))]
    if any(b and not b.startswith("cover.") for b in brany):
        h.chyba(subor, "citlive.brany_s_ochranou", "patria sem len motorové brány a garáže, ktoré sa dajú zatvoriť",
                "Použite entity z Home Assistanta, ktoré sa začínajú „cover.“.")
    teplota, mraz = _over_teplotu(dane.get("teplota", {}), h)
    return (MappingProxyType(povolene), teplota, tuple(brany), tuple(_zoznam_bez_opakovania(dane, "potvrdzuju", h)),
            _over_zariadenia(dane.get("zariadenia", {}), h), mraz)


def _over_zariadenia(dane, h: _Hlasenia) -> MappingProxyType:
    """Čo ovládajú vypínače, z ktorých mena to nevidno."""
    subor, pole = "domacnost.json", "citlive.zariadenia"
    if not _je_objekt(dane, h, subor, pole):
        return MappingProxyType({})
    for eid, druh in dane.items():
        _entity(eid, h, subor, pole)
        if druh not in (*ZNAME_CITLIVE, BEZNE):
            h.chyba(subor, f"{pole}.{eid}", f"má byť druh zariadenia, je {druh!r}",
                    f"Použite {', '.join(ZNAME_CITLIVE)} alebo {BEZNE}.")
        if eid.partition(".")[0] in VZDY_CITLIVE:
            h.chyba(subor, f"{pole}.{eid}", "toto zariadenie je citlivé vždy a zmeniť sa to nedá",
                    "Odstráňte ho z poľa zariadenia.")
    return MappingProxyType(dict(dane))


def _zoznam_bez_opakovania(dane: dict, kluc: str, h: _Hlasenia) -> list:
    zoznam = dane.get(kluc, [])
    if isinstance(zoznam, list) and all(isinstance(x, str) for x in zoznam) and len(set(zoznam)) == len(zoznam):
        return zoznam
    h.chyba("domacnost.json", f"citlive.{kluc}", "má byť zoznam textov, v ktorom sa nič neopakuje",
            "Použite [] alebo zoznam podľa docs/PROFIL.md.")
    return []


def _over_potvrdzujucich(potvrdzuju: tuple, osoby: list, h: _Hlasenia) -> None:
    """Preklep v mene by znamenal, že žiadosť nemá kto potvrdiť."""
    for id_ in potvrdzuju:
        if id_ not in {o.id for o in osoby}:
            h.chyba("domacnost.json", "citlive.potvrdzuju", f"osoba '{id_}' nie je medzi osobami domácnosti",
                    "Použite id osoby zo zoznamu osoby.")


def _over_miesta(dane, h: _Hlasenia) -> tuple:
    subor, miesta = "domacnost.json", []
    if not isinstance(dane, list):
        h.chyba(subor, "miesta", "má byť zoznam", "Použite [] alebo zoznam miest podľa dokumentácie.")
        return ()
    for i, m in enumerate(dane):
        pole = f"miesta[{i}]"
        if not _je_objekt(m, h, subor, pole):
            continue
        _skontroluj_pola(m, {"id", "nazov", "kde", "opis"}, h, subor, pole)
        mid, opis = m.get("id"), m.get("opis")
        if not isinstance(mid, str) or not RE_ID.fullmatch(mid) or mid in {x.id for x in miesta}:
            h.chyba(subor, f"{pole}.id", f"'{mid}' nezodpovedá vzoru {RE_ID.pattern} alebo sa opakuje",
                    "Každé miesto má vlastné id: malé písmená, čísla a podčiarkovník.")
            continue
        nazov, kde = (_retazec(m.get(k), h, subor, f"{pole}.{k}") for k in ("nazov", "kde"))
        if opis is not None:
            opis = _retazec(opis, h, subor, f"{pole}.opis")
        if nazov and kde:
            miesta.append(Miesto(mid, nazov, kde, opis))
    return tuple(miesta)


def _nacitaj_udaje_modulov(priecinok: Path, h: _Hlasenia) -> MappingProxyType:
    """Súbor moduly/<id>.json je nepovinný. Neznáme meno je chyba, aby sa preklep neprehliadol."""
    udaje = {}
    for cesta in sorted(priecinok.iterdir()) if priecinok.is_dir() else ():
        subor = f"moduly/{cesta.name}"
        if cesta.suffix != ".json" or not je_modul(cesta.stem):
            h.chyba(subor, "súbor", "nepatrí žiadnemu známemu modulu",
                    f"Odstráňte ho alebo premenujte na <id>.json. Známe moduly: {', '.join(ZNAME_MODULY)}.")
            continue
        dane = _nacitaj_json(cesta, h)
        if dane is not None and _je_objekt(dane, h, subor, subor):
            udaje[cesta.stem] = _zmraz(dane)
    return MappingProxyType(udaje)


def _over_domacnost(dane, h: _Hlasenia) -> tuple | None:
    if not _je_objekt(dane, h, "domacnost.json", "domacnost.json"):
        return None
    povinne = {"verzia", "id", "nazov", "jazyk", "casove_pasmo", "asistentka",
               "osoby", "moduly"}
    _skontroluj_pola(dane, povinne, h, "domacnost.json", "domacnost.json", ("citlive", "miesta", "suhlasy"))
    citlive, teplota, brany, potvrdzuju, zariadenia, mraz = _over_citlive(dane.get("citlive", {}), h)
    miesta = _over_miesta(dane.get("miesta", []), h)

    verzia = dane.get("verzia")
    if not isinstance(verzia, int) or isinstance(verzia, bool) or verzia != 1:
        h.chyba("domacnost.json", "verzia", f"má byť 1, je {verzia!r}",
                "Nastavte \"verzia\": 1.")

    dom_id = dane.get("id")
    if not isinstance(dom_id, str) or not RE_ID_DOMACNOSTI.fullmatch(dom_id):
        h.chyba("domacnost.json", "id",
                f"'{dom_id}' nezodpovedá vzoru {RE_ID_DOMACNOSTI.pattern}",
                "Použite 3–32 znakov: malé písmená, čísla a pomlčky, začína písmenom alebo číslom.")

    nazov = _retazec(dane.get("nazov"), h, "domacnost.json", "nazov")
    jazyk = dane.get("jazyk")
    if jazyk != "sk":
        h.chyba("domacnost.json", "jazyk", f"má byť \"sk\", je {jazyk!r}",
                "Momentálne podporujeme len \"sk\".")
    pasmo = dane.get("casove_pasmo")
    if not isinstance(pasmo, str) or not RE_CASOVE_PASMO.fullmatch(pasmo):
        h.chyba("domacnost.json", "casove_pasmo",
                f"'{pasmo}' nezodpovedá vzoru {RE_CASOVE_PASMO.pattern}",
                "Použite napríklad 'Europe/Bratislava'.")

    asist = dane.get("asistentka")
    asistentka = None
    if _je_objekt(asist, h, "domacnost.json", "asistentka"):
        _skontroluj_pola(asist, {"meno", "budiace_slovo", "oslovovanie"},
                         h, "domacnost.json", "asistentka")
        meno = _retazec(asist.get("meno"), h, "domacnost.json", "asistentka.meno")
        slovo = _retazec(asist.get("budiace_slovo"), h, "domacnost.json",
                         "asistentka.budiace_slovo")
        oslov = asist.get("oslovovanie")
        if oslov not in ZNAME_OSLOVENIA:
            h.chyba("domacnost.json", "asistentka.oslovovanie",
                    f"má byť jedno z {ZNAME_OSLOVENIA}, je {oslov!r}",
                    "Použite \"vykanie\" alebo \"tykanie\".")
        if meno and slovo and oslov in ZNAME_OSLOVENIA:
            asistentka = Asistentka(meno, slovo, oslov)

    osoby_dane = dane.get("osoby")
    osoby: list[Osoba] = []
    if not isinstance(osoby_dane, list) or not osoby_dane:
        h.chyba("domacnost.json", "osoby", "má byť neprázdny zoznam osôb",
                "Pridajte aspoň jednu osobu; jedna musí mať rolu \"vlastnik\".")
    else:
        videne: set[str] = set()
        for i, o in enumerate(osoby_dane):
            pole = f"osoby[{i}]"
            if not _je_objekt(o, h, "domacnost.json", pole):
                continue
            _skontroluj_pola(o, {"id", "meno", "oslovenie", "rola", "pritomnost"},
                             h, "domacnost.json", pole)
            oid = o.get("id")
            if not isinstance(oid, str) or not RE_ID.fullmatch(oid):
                h.chyba("domacnost.json", f"{pole}.id",
                        f"'{oid}' nezodpovedá vzoru {RE_ID.pattern}",
                        "Použite 2–24 znakov: malé písmená, čísla a podčiarkovník.")
            elif oid in videne:
                h.chyba("domacnost.json", f"{pole}.id",
                        f"duplicitné id '{oid}'", "Každá osoba musí mať vlastné id.")
            else:
                videne.add(oid)
            rola = o.get("rola")
            if rola not in ZNAME_ROLY_OSOB:
                h.chyba("domacnost.json", f"{pole}.rola",
                        f"má byť jedno z {ZNAME_ROLY_OSOB}, je {rola!r}",
                        "Použite \"vlastnik\", \"dospely\", \"dieta\" alebo \"host\".")
            meno = _retazec(o.get("meno"), h, "domacnost.json", f"{pole}.meno")
            oslovenie = _retazec(o.get("oslovenie"), h, "domacnost.json",
                                 f"{pole}.oslovenie")
            pritomnost = _entity(o.get("pritomnost"), h, "domacnost.json",
                                 f"{pole}.pritomnost")
            if isinstance(oid, str) and RE_ID.fullmatch(oid) and rola in ZNAME_ROLY_OSOB \
                    and meno and oslovenie:
                osoby.append(Osoba(oid, meno, oslovenie, rola, pritomnost))
        if not any(o.rola == "vlastnik" for o in osoby):
            h.chyba("domacnost.json", "osoby",
                    "žiadna osoba nemá rolu \"vlastnik\"",
                    "Aspoň jedna osoba musí byť správca domácnosti.")

    _over_potvrdzujucich(potvrdzuju, osoby, h)

    moduly_dane = dane.get("moduly")
    moduly: dict[str, bool] = {}
    if not _je_objekt(moduly_dane, h, "domacnost.json", "moduly"):
        pass
    else:
        for meno, zapnute in moduly_dane.items():
            if not je_modul(meno):
                h.chyba("domacnost.json", f"moduly.{meno}",
                        f"neznámy modul '{meno}'",
                        f"Známe moduly: {', '.join(ZNAME_MODULY)}.")
            elif not isinstance(zapnute, bool):
                h.chyba("domacnost.json", f"moduly.{meno}",
                        f"má byť true alebo false, je {zapnute!r}",
                        "Použite true (zapnuté) alebo false (vypnuté).")
            else:
                moduly[meno] = zapnute

    suhlasy = dane.get("suhlasy", {})
    if _je_objekt(suhlasy, h, "domacnost.json", "suhlasy"):
        for id_, ano in suhlasy.items():
            if not RE_SUHLAS.fullmatch(id_) or not isinstance(ano, bool | None):
                h.chyba("domacnost.json", f"suhlasy.{id_}", "nie je odpoveď áno alebo nie",
                        "Použite true, false alebo null (ešte bez odpovede). Odpoveď zapíše aj bin/domov suhlas.")

    if not h.ok:
        return None
    return (dom_id, nazov, jazyk, pasmo, asistentka, tuple(osoby), MappingProxyType(moduly), citlive, teplota, miesta, brany,
            potvrdzuju, zariadenia, mraz, MappingProxyType(dict(suhlasy)))


def _over_stroje(dane, h: _Hlasenia) -> MappingProxyType | None:
    if not _je_objekt(dane, h, "stroje.json", "stroje.json"):
        return None
    for meno in ("ha", "mozog", "agenti"):
        if meno not in dane:
            h.chyba("stroje.json", meno, "chýba povinný stroj",
                    f"Doplňte stroj '{meno}' s adresou a portom.")
    stroje: dict[str, Stroj] = {}
    for meno, s in dane.items():
        pole = f"stroje.{meno}"
        if not _je_objekt(s, h, "stroje.json", pole):
            continue
        _skontroluj_pola(s, {"adresa", "port"}, h, "stroje.json", pole)
        adresa = s.get("adresa")
        adresa_ok = False
        if isinstance(adresa, str):
            try:
                ipaddress.ip_address(adresa)
                adresa_ok = True
            except ValueError:
                if RE_HOSTNAM.fullmatch(adresa):
                    adresa_ok = True
                else:
                    h.chyba("stroje.json", f"{pole}.adresa",
                            f"'{adresa}' nie je IPv4, IPv6 ani meno hostiteľa",
                            "Použite IP adresu alebo názov stroja v sieti.")
        else:
            h.chyba("stroje.json", f"{pole}.adresa",
                    "má byť reťazec s adresou",
                    "Použite IP adresu alebo názov hostiteľa.")
        port = s.get("port")
        if type(port) is not int or not 1 <= port <= 65535:
            h.chyba("stroje.json", f"{pole}.port",
                    f"má byť číslo portu 1–65535, je {port!r}",
                    "Nastavte platný port.")
        if adresa_ok and type(port) is int and 1 <= port <= 65535:
            stroje[meno] = Stroj(meno, adresa, port)
    if not h.ok:
        return None
    return MappingProxyType(stroje)


def _over_miestnosti(dane, h: _Hlasenia) -> tuple | None:
    if not isinstance(dane, list) or not dane:
        h.chyba("miestnosti.json", "miestnosti",
                "má byť neprázdny zoznam miestností",
                "Pridajte aspoň jednu miestnosť.")
        return None
    povinne = {"id", "nazov", "kde", "kam", "oblast_ha", "satelit",
               "reproduktor", "hlasenia"}
    miestnosti: list[Miestnost] = []
    videne: set[str] = set()
    oblasti: set[str] = set()
    for i, m in enumerate(dane):
        pole = f"miestnosti[{i}]"
        if not _je_objekt(m, h, "miestnosti.json", pole):
            continue
        _skontroluj_pola(m, povinne, h, "miestnosti.json", pole)
        mid = m.get("id")
        if not isinstance(mid, str) or not RE_ID.fullmatch(mid):
            h.chyba("miestnosti.json", f"{pole}.id",
                    f"'{mid}' nezodpovedá vzoru {RE_ID.pattern}",
                    "Použite 2–24 znakov: malé písmená, čísla a podčiarkovník.")
        elif mid in videne:
            h.chyba("miestnosti.json", f"{pole}.id",
                    f"duplicitné id '{mid}'", "Každá miestnosť musí mať vlastné id.")
        else:
            videne.add(mid)
        oblast = m.get("oblast_ha")
        if not isinstance(oblast, str) or not oblast:
            h.chyba("miestnosti.json", f"{pole}.oblast_ha",
                    "má byť neprázdny reťazec", "Doplňte názov oblasti z Home Assistant.")
        elif oblast in oblasti:
            h.chyba("miestnosti.json", f"{pole}.oblast_ha",
                    f"duplicitná oblasť '{oblast}'",
                    "Každá miestnosť musí mať vlastnú oblast_ha.")
        else:
            oblasti.add(oblast)
        nazov = _retazec(m.get("nazov"), h, "miestnosti.json", f"{pole}.nazov")
        kde = _retazec(m.get("kde"), h, "miestnosti.json", f"{pole}.kde")
        kam = _retazec(m.get("kam"), h, "miestnosti.json", f"{pole}.kam")
        satelit = _entity(m.get("satelit"), h, "miestnosti.json", f"{pole}.satelit")
        reproduktor = _entity(m.get("reproduktor"), h, "miestnosti.json",
                              f"{pole}.reproduktor")
        hlasenia = m.get("hlasenia")
        if not isinstance(hlasenia, bool):
            h.chyba("miestnosti.json", f"{pole}.hlasenia",
                    f"má byť true alebo false, je {hlasenia!r}",
                    "Použite true alebo false.")
        if isinstance(mid, str) and RE_ID.fullmatch(mid) and isinstance(oblast, str) \
                and oblast and nazov and kde and kam and isinstance(hlasenia, bool):
            miestnosti.append(Miestnost(mid, nazov, kde, kam, oblast, satelit,
                                         reproduktor, hlasenia))
    if not h.ok:
        return None
    return tuple(miestnosti)


def spoj_roly(roly: dict) -> None:
    """Roly so starším názvom prevedie na dnešné. Čo domácnosť už raz vyplnila, platí ďalej."""
    for rola, nazvy in STARE_ROLY.items():
        stare = [k for k in nazvy if k in roly]
        if stare:
            hodnoty = [(h,) if isinstance(h, str) else h for h in (roly.get(rola, ()), *(roly.pop(k) for k in stare))]
            roly[rola] = tuple(dict.fromkeys(e for h in hodnoty for e in h))


def _over_roly(dane, h: _Hlasenia) -> MappingProxyType | None:
    if not _je_objekt(dane, h, "roly.json", "roly.json"):
        return None
    roly: dict[str, object] = {}
    for kluc, hodnota in dane.items():
        pole = f"roly.{kluc}"
        if not RE_KLUC_ROLY.fullmatch(kluc):
            h.chyba("roly.json", pole,
                    f"kľúč '{kluc}' nezodpovedá vzoru {RE_KLUC_ROLY.pattern}",
                    "Použite formát 'oblast.meno', napríklad 'termostat.hlavny'.")
            continue
        if isinstance(hodnota, list):
            if not hodnota:
                h.chyba("roly.json", pole, "prázdny zoznam",
                        "Doplňte aspoň jedno entity_id alebo hodnotu ako reťazec.")
                continue
            zoznam = []
            for j, e in enumerate(hodnota):
                ent = _entity(e, h, "roly.json", f"{pole}[{j}]")
                if ent:
                    zoznam.append(ent)
            if zoznam:
                roly[kluc] = tuple(zoznam)
        else:
            ent = _entity(hodnota, h, "roly.json", pole)
            if ent:
                roly[kluc] = ent
    if not h.ok:
        return None
    spoj_roly(roly)
    return MappingProxyType(roly)


def nacitaj(cesta=None) -> Domacnost:
    """Načíta a overí celý profil domácnosti; vypíše všetky chyby naraz."""
    if cesta is None:
        cesta = os.environ.get(PREMENNA_CESTA) or str(PREDVOLENA_CESTA)
    priecinok = Path(cesta)
    h = _Hlasenia()

    domacnost = _nacitaj_json(priecinok / "domacnost.json", h)
    stroje = _nacitaj_json(priecinok / "stroje.json", h)
    miestnosti = _nacitaj_json(priecinok / "miestnosti.json", h)
    roly = _nacitaj_json(priecinok / "roly.json", h)

    cast_domacnost = _over_domacnost(domacnost, h) if domacnost is not None else None
    cast_stroje = _over_stroje(stroje, h) if stroje is not None else None
    cast_miestnosti = _over_miestnosti(miestnosti, h) if miestnosti is not None else None
    cast_roly = _over_roly(roly, h) if roly is not None else None
    udaje = _nacitaj_udaje_modulov(priecinok / "moduly", h)

    if not h.ok:
        raise ChybaProfilu("\n".join(h.zoznam))
    (dom_id, nazov, jazyk, pasmo, asistentka, osoby, moduly, citlive, teplota, miesta, brany, potvrdzuju,
     zariadenia, mraz, suhlasy) = cast_domacnost
    return Domacnost(str(priecinok), dom_id, nazov, jazyk, pasmo, asistentka,
                     osoby, moduly, cast_stroje, cast_miestnosti, cast_roly, citlive, teplota, miesta,
                     brany, potvrdzuju, udaje, zariadenia, mraz, suhlasy)


# --- modul z vydania a jeho úprava v domácnosti ---------------------------------

POPIS_DOPLNKU = "doplnok.json"


def zaklad_upravy(cesta: Path) -> str | None:
    """Odtlačok modulu, z ktorého úprava v tomto priečinku vznikla. None znamená, že úprava to nie je: vlastný modul
    domácnosti pole `zaklad` v doplnok.json nemá. Prázdny text znamená, že sa súbor nedá prečítať."""
    try:
        zaklad = json.loads((cesta / POPIS_DOPLNKU).read_text(encoding="utf-8")).get("zaklad")
        return zaklad if zaklad is None else str(zaklad)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError, RecursionError):
        return ""


def subory_modulu(cesta: Path) -> dict:
    """Obsah súborov modulu alebo doplnku podľa mena, bez zvyškov po spustení."""
    return {c.name: c.read_bytes() for c in sorted(cesta.iterdir())
            if c.is_file() and not c.is_symlink() and c.suffix != ".pyc"}


def odtlacok_modulu(subory: dict) -> str:
    """Rovnaký v každej domácnosti s tými istými súbormi. Podľa neho sa pozná presná verzia."""
    mena = {meno: hashlib.sha256(obsah).hexdigest() for meno, obsah in subory.items()}
    return hashlib.sha256(json.dumps(mena, sort_keys=True).encode("utf-8")).hexdigest()


# --- mená ľudí v texte, ktorý má odísť z domu ------------------------------------------------------------------------------

TITULY = {"bc", "ing", "mgr", "mudr", "mvdr", "judr", "phdr", "rndr", "paeddr", "phd", "csc", "st", "ml"}


def bez_diakritiky(text: str) -> str:
    return "".join(z for z in unicodedata.normalize("NFD", text) if not unicodedata.combining(z)).lower()


def tvary_mena(slovo: str) -> str:
    """Vzor pre jedno slovo mena bez diakritiky vo všetkých pádoch aj privlastnené: Jana, Janou, Janin; Peter, Petra; Pavol, Pavlovi;
    Vlčok, Vlčkom; Novotná, Novotnej; Jiří, Jiřího; René, Reného. Radšej o slovo viac, prísnosť tu nikomu neublíži."""
    s = bez_diakritiky(slovo)
    kmen = re.sub(r"[aeiouy]$", "", s)
    if len(kmen) < 2 or not s.isalpha():
        return re.escape(s)
    # Samotný kmeň sa neberie, z mien Tino a Eva by zostali bežné kúsky slov „tin“ a „ev“.
    if s.endswith("a"):
        pripony = "[aeiouy]|ou|om|ej|a[mc]h?|ami|ych|ymi|in[a-z]{0,3}|ov[a-z]{0,3}"
    elif s.endswith("o"):
        pripony = "[aeou]|om|och|ov[a-z]{0,3}"
    elif s[-1] in "eiy":
        pripony = "[aeiuy]|[ei]ho|[ei]mu|om|ou|ej|[eiy]m|[iy]mi|[iy]ch|ov[a-z]{0,3}"
    else:
        kmen = "|".join(sorted({kmen, re.sub(r"[eo]([rlkc])$", r"\1", kmen)}))
        pripony = "[aeiouy]|om|ou|och|mi|ami|ho|mu|m|eho|emu|[eiy]m|ej|in[a-z]{0,3}|ov[a-z]{0,3}"
    return f"(?:{s}|(?:{kmen})(?:{pripony}))"


def slova_mien(profil) -> set:
    """Každé slovo z mien ľudí zvlášť, aby text prezradil ani samotné priezvisko."""
    return {s for o in profil.osoby for text in (o.meno, o.oslovenie)
            for s in re.findall(r"[a-z]{2,}", bez_diakritiky(text or "")) if s not in TITULY}


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="kardea_domacnost.py",
        description="Overí profil domácnosti Redimo Domov.")
    pod = parser.add_subparsers(dest="prikaz", required=True)
    over = pod.add_parser("over", help="overí všetky súbory profilu")
    over.add_argument("cesta", nargs="?", default=None,
                      help="priečinok profilu (inak KARDEA_DOMACNOST alebo "
                           "/etc/kardea/domacnost)")
    args = parser.parse_args(argv)

    if args.prikaz == "over":
        try:
            d = nacitaj(args.cesta)
        except ChybaProfilu as e:
            for riadok in str(e).splitlines():
                print(riadok)
            return 1
        print(f"Profil domácnosti '{d.nazov}' (id '{d.id}') je v poriadku.")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
