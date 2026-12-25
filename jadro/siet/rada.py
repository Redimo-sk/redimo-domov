"""Rada najlepšie hodnotených uzlov: zloženie, prevzatie, hlasovanie a čo smie, kým centrála mlčí (docs/SIET.md).

Čisté funkcie bez siete, databázy a hodín. Centrála radu nepotrebuje, výsledok je pre ňu odporúčanie.

  zloz(…)                              kto je v rade nasledujúcich sedem dní
  ma_vacsinu, treba, treba_odporucanie potrebné počty
  vyhodnot(…)                          výsledok jedného hlasovania, aj s návrhmi, ktoré sa vylučujú
  hlasy_useku, hlasy_z_dokazov         hlasy v sieti s viacerými úsekmi: čo dosvedčí úsek a čo sa z neho ráta
  smie(vec, dni, …)                    čo rada smie podľa dĺžky ticha
  prevzatie, over_prevzatie            podpísané potvrdenie, že centrála mlčí
  centrala_zije(prevzatie, tep)        tep, ktorý prevzatie vyvracia alebo ukončuje
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from . import useky as us
from . import zapis
from .hodnotenie import poradie
from .zapis import ChybaSiete, proto

CLENOV = zapis.MAX_RADA
NAJMENEJ = 3                        # menej domácností nerozhoduje o ničom
ZLOZENIE_DNI = 7
DOSTUPNYCH_DNI = 6
ROK = 12
TICHO = timedelta(hours=24)
HLASUJE_SA_DNI = {False: 3, True: 1}        # bežná vec, bezpečnostná oprava
HLASY_UZAVIEROK = 7                 # tak dlho je hlas v súhrne úseku, aby sa stihol zarátať aj po vynechanom dni


# --- potrebné počty ------------------------------------------------------------------------------------


def ma_vacsinu(pocet: int, clenov: int, zaklad: bool = False) -> bool:
    """Viac než polovica, pri zmene pevného základu viac než dve tretiny. Mlčiaci člen počet neznižuje."""
    return clenov >= NAJMENEJ and (3 * pocet > 2 * clenov if zaklad else 2 * pocet > clenov)


def treba(clenov: int, zaklad: bool = False):
    """Najmenší počet, ktorý je väčšinou, alebo None, keď rada takto rozhodnúť nevie."""
    return next((k for k in range(clenov + 1) if ma_vacsinu(k, clenov, zaklad)), None)


def treba_odporucanie(clenov: int):
    """13 z 33 v rovnakom pomere, nahor, najmenej tri."""
    return max(NAJMENEJ, -(-13 * clenov // 33)) if clenov >= NAJMENEJ else None


# --- zloženie --------------------------------------------------------------------------------------------


def dostupny(tepy, den: str, uzavierka) -> bool:
    """Tep v šiestich zo siedmich dní a posledný s aktuálnou uzávierkou."""
    od = (date.fromisoformat(den) - timedelta(days=ZLOZENIE_DNI - 1)).isoformat()
    v_obdobi = [t for t in tepy if od <= t["cas"][:10] <= den]
    return (len({t["cas"][:10] for t in v_obdobi}) >= DOSTUPNYCH_DNI
            and list(max(v_obdobi, key=lambda t: t["cas"])["uzavierka"]) == list(uzavierka))


def zloz(uzly, preukazy: dict, tepy: dict, *, den: str, uzavierka, vek_siete: int, centrala=None) -> list:
    """Kódy členov od najlepšieho.

    uzly        hodnotenie uzlov (hodnotenie.Uzol)
    preukazy    {uzol: platný preukaz}; pozastavený alebo zrušený uzol tu nie je
    tepy        {uzol: jeho tepy za sedem dní}, spolu od všetkých, ktorí zloženie overujú
    vek_siete   celé mesiace od prvej uzávierky; mladšia sieť žiada toľko činnosti, koľko má sama
    """
    def sposobily(u):
        p = preukazy.get(u.kod)
        return (p is not None and p["rada"] and p["hlas"] and u.kod != centrala and not u.bez_hodnotenia
                and u.hodnotenie > 0 and dostupny(tepy.get(u.kod, ()), den, uzavierka))
    kandidati = [u for u in poradie(uzly) if sposobily(u)]
    mlady = {u.kod: u.cinnych < min(ROK, vek_siete) for u in kandidati}
    mladych = sum(mlady.values())
    starsich = len(kandidati) - mladych
    clenov = min(CLENOV, starsich + min(mladych, starsich // 2))
    rada, volnych = [], clenov // 3
    for u in kandidati:
        if len(rada) < clenov and (not mlady[u.kod] or volnych):
            volnych -= mlady[u.kod]
            rada.append(u.kod)
    return rada


# --- čo smie rada --------------------------------------------------------------------------------------------

_OD_DNA = {"poznatok": 1, "rele": 1, "ciele": 1, "pozastavenie": 14, "riesenie": 30, "vetva": 30, "vydanie": 30,
           "preukaz": 30, "ucinok": 30, "centrala": 365}
_OPRAVA_OD_DNA = 14


def smie(vec: str, dni: int, *, bezpecnostny: bool = False, zaklad: bool = False) -> bool:
    """`dni` je dĺžka ticha centrály, 0 keď nemlčí. Čo v tabuľke nie je, rada nesmie nikdy."""
    if zaklad and not (bezpecnostny and vec in ("riesenie", "vydanie")):
        return False
    if bezpecnostny and vec in ("riesenie", "vydanie"):
        return dni >= _OPRAVA_OD_DNA
    return vec in _OD_DNA and dni >= _OD_DNA[vec]


# --- hlasovanie ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Navrh:
    """Ako dopadol jeden návrh. `za` a `proti` sú id hlasov, aby si výsledok overil každý."""
    navrh: str
    vysledok: str           # prijate, odporucane, neprijate
    za: tuple
    proti: tuple
    vaha_za: int
    vaha_proti: int

    def polozka(self, hlasovanie: str) -> dict:
        """Položka `hlasovania` v uzávierke."""
        return {"hlasovanie": hlasovanie, "navrh": self.navrh, "vysledok": self.vysledok, "za": len(self.za),
                "proti": len(self.proti), "vaha_za": self.vaha_za, "vaha_proti": self.vaha_proti}


def skoncilo(otvorene: str, den: str, bezpecnostny: bool) -> bool:
    """Lehota sa ráta medzi dňami uzávierok, nie podľa času, ktorý si uzol napísal."""
    dni = (date.fromisoformat(den) - date.fromisoformat(otvorene)).days
    return dni >= HLASUJE_SA_DNI[bezpecnostny]


def _platne_hlasy(hlasovanie, navrhy, hlasy, clenovia, uzavierka) -> dict:
    """{uzol: (id, telo)}. Kto pošle dva rôzne hlasy, príde o oba; ten istý dvakrát je jeden."""
    podla_uzla = defaultdict(dict)
    for i, uzol, t in hlasy:
        if uzol in clenovia and (t["hlasovanie"], t["uzavierka"]) == (hlasovanie, uzavierka) and t["navrh"] in navrhy:
            obsah = (t["navrh"], t["hlas"], t["dovod"])
            podla_uzla[uzol][obsah] = min((i, t), podla_uzla[uzol].get(obsah, (i, t)), key=lambda x: x[0])
    return {uzol: next(iter(h.values())) for uzol, h in podla_uzla.items() if len(h) == 1}


def vyhodnot(hlasovanie: str, navrhy: dict, hlasy, *, clenovia: dict, uzavierka: str, ticho_dni: int,
             zaklad=frozenset()) -> list:
    """Výsledok každého návrhu v hlasovaní.

    navrhy      {id: (uzol, telo)}; návrhy, ktoré sa vylučujú, majú v `hlasovanie` id prvého
    hlasy       (id, uzol, telo) z uzávierok od otvorenia po koniec lehoty
    clenovia    {uzol: váha} rady pri otvorení
    uzavierka   id uzávierky, pri ktorej sa hlasovanie otvorilo
    ticho_dni   dĺžka ticha pri vyhodnotení; keď sa centrála medzitým vrátila, 0 a výsledok je odporúčanie
    zaklad      id návrhov, ktoré menia pevný základ
    """
    navrhy = {i: t for i, (uzol, t) in navrhy.items()
              if uzol in clenovia and (i == hlasovanie or t["hlasovanie"] == hlasovanie)}
    if hlasovanie not in navrhy or navrhy[hlasovanie]["hlasovanie"] is not None:
        return []
    platne = _platne_hlasy(hlasovanie, navrhy, hlasy, clenovia, uzavierka)
    vysledky = []
    for i, t in sorted(navrhy.items()):
        strany = {s: sorted((h[0], uzol) for uzol, h in platne.items() if (h[1]["navrh"], h[1]["hlas"]) == (i, s))
                  for s in ("ano", "nie")}
        za, proti = strany["ano"], strany["nie"]
        vaha_za, vaha_proti = (sum(clenovia[u] for _, u in s) for s in (za, proti))
        vysledok, n = "neprijate", len(clenovia)
        if vaha_za > vaha_proti and n >= NAJMENEJ:
            smie_ = smie(t["vec"], ticho_dni, bezpecnostny=t["bezpecnostny"], zaklad=i in zaklad)
            if smie_ and ma_vacsinu(len(za), n, i in zaklad):
                vysledok = "prijate"
            elif len(za) >= treba_odporucanie(n):
                vysledok = "odporucane"
        vysledky.append(Navrh(i, vysledok, tuple(h for h, _ in za), tuple(h for h, _ in proti), vaha_za, vaha_proti))
    return vysledky


def hlasy_useku(hlasy) -> list:
    """Platné hlasy uzlov úseku pre jeho denný súhrn, zo (id, uzol, telo). Uzol má v jednom hlasovaní najviac jeden: keby
    úsek dosvedčil oba rôzne, ukázal by neskôr len ten, ktorý sa mu hodí."""
    podla = defaultdict(dict)
    for i, uzol, t in hlasy:
        obsah = (t["navrh"], t["uzavierka"], t["hlas"], t["dovod"])
        podla[uzol, t["hlasovanie"]][obsah] = min(i, podla[uzol, t["hlasovanie"]].get(obsah, i))
    return sorted([i, uzol, hlasovanie, navrh, uzavierka, hlas] for (uzol, hlasovanie), x in podla.items() if len(x) == 1
                  for (navrh, uzavierka, hlas, _), i in x.items())


def hlasy_z_dokazov(telo: dict, dalsia: dict, hlasy) -> list:
    """Hlasy pre `vyhodnot` z [(údaj, dôkaz)] podľa uzávierky `telo`, v ktorej sa hlasovanie skončilo; `dalsia` je tá, ktorou
    sú jej súhrny konečné. Starší dôkaz neplatí: člen mohol medzitým hlasovať druhý raz a o hlas prísť."""
    return [(x[0], x[1], {"hlasovanie": x[2], "navrh": x[3], "uzavierka": x[4], "hlas": x[5], "dovod": None})
            for x, d in hlasy if us.ZOZNAMY["hlasy"](x) and us.over_dokaz(telo, dalsia, "hlasy", us.list_hlasu(*x), d)]


def jedna_rodina(za, clenovia, rodiny: dict) -> bool:
    """Upozornenie, nie prekážka: rada má viac modelových rodín, ale za hlasovala len jedna."""
    return (len({rodiny[u] for u in clenovia if u in rodiny}) > 1
            and len({rodiny[u] for u in za if u in rodiny}) == 1)


# --- prevzatie ----------------------------------------------------------------------------------------------------

_TVAR_PREVZATIA = {"v": proto._cislo(1, 1), "uzavierka": zapis._uzavierka, "epocha": zapis.CISLO,
                   "tep": proto._null(zapis.CAS), "podpisy": zapis.PODPISY}


def prevzatie(uzavierka, epocha: int, tep_centraly) -> dict:
    """`uzavierka` je posledná známa [číslo, id], `epocha` tá, ktorá sa ňou začne, `tep_centraly` posledný,
    ktorý niektorý člen má. Každý podpísaný tým hovorí: centrálu som nezastihol a novší tep nemám."""
    return {"v": 1, "uzavierka": list(uzavierka), "epocha": epocha,
            "tep": tep_centraly and tep_centraly["cas"], "podpisy": []}


def _cas(text) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def smie_podpisat_prevzatie(p: dict, *, moj_tep, cesty: dict, posledny_den: str, teraz: datetime) -> None:
    """Pravidlá jedného člena. `cesty` je {cesta: či ňou centrálu zastihol}; bez pokusu nevie nič."""
    if centrala_zije(p, moj_tep):
        raise ChybaSiete("novsi_tep", "Máte novší tep centrály, než uvádza prevzatie. Zverejnite ho, nepodpisujte.")
    if not cesty or any(cesty.values()):
        raise ChybaSiete("cesty", "Centrála odpovedá, alebo ste ju ešte neskúsili zastihnúť. Prevzatie nepodpisujte.")
    od = _cas(p["tep"]) if p["tep"] else _cas(posledny_den + "T00:00:00Z") + TICHO
    if teraz - od < TICHO:
        raise ChybaSiete("skoro", "Od posledného tepu centrály neprešlo 24 hodín. Počkajte.")


def podpis_prevzatia(p: dict, par: proto.ParKlucov) -> dict:
    """Podpisuje sa týždenným kľúčom, teda tým, ktorý je v uzávierke."""
    return {**p, "podpisy": p["podpisy"] + [
        {"kid": par.kid, "sig": zapis.podpis(par, zapis.vstup("prevzatie", p, ("podpisy",)))}]}


def over_prevzatie(p, uzavierka, epocha: int, rada, sedi=zapis.podpis_sedi) -> bool:
    """Podpísala ho nadpolovičná väčšina rady `rada` (týždenné kľúče) z poslednej uzávierky?"""
    try:
        proto._skontroluj(_TVAR_PREVZATIA, p, "prevzatie")
    except proto.ChybaProtokolu:
        return False
    if (p["uzavierka"], p["epocha"]) != (list(uzavierka), epocha + 1):
        return False
    bajty, rada = zapis.vstup("prevzatie", p, ("podpisy",)), set(rada)
    podpisali = sum(any(x["kid"] == zapis.kid(k) and sedi(k, x["sig"], bajty) for x in p["podpisy"]) for k in rada)
    return ma_vacsinu(podpisali, len(rada))


def centrala_zije(p: dict, tep) -> bool:
    """Novší tep než ten v prevzatí. Rada potom hlavnú vetvu nemení. Tep, ktorý sa odvoláva na staršiu
    uzávierku, je z centrály obnovenej zo zálohy a neráta sa."""
    return (tep is not None and tep["uzavierka"][0] >= p["uzavierka"][0]
            and (p["tep"] is None or tep["cas"] > p["tep"]))
