"""Preukaz uzla: žiadosť, vydanie, nadväznosť sérií, zrušenie a odchod (docs/SIET.md).

Čisté funkcie bez siete, databázy a hodín. Platnosť sa počíta vždy k uzávierke zápisu, nie k dnešku,
preto vyjde na každom uzle rovnako aj po rokoch.

  ziadost(kluce, …), over_ziadost(z, vyzva)     dôkaz, že uzol má všetky tri kľúče
  vydaj(ziadost, …), podpis(p, par)             preukaz a podpisy vydavateľa alebo starého kľúča
  podpisal, podpisala_vacsina                   kto preukaz podpísal
  nadvazuje(predosly, p)                        výmena kľúčov starým alebo obnovovacím kľúčom
  platny(preukazy, zrusenia, …)                 preukaz, ktorý platil pri danej uzávierke
  poverenie(…), pracovny(poverenia, n)          hlavný a pracovný kľúč centrály
  zrusenie(…), odchod(…), over_pokyn(…)         pokyny obnovovacím kľúčom alebo centrálou
"""

from __future__ import annotations

import calendar
import hashlib
import secrets
from datetime import date

from . import zapis
from .zapis import ChybaSiete, proto

PREDLZENIE_MESIACOV = 12        # koľko preukaz platí po plati_do, kým centrála mlčí
TRI_KLUCE = ("podpisovy", "sietovy", "obnovovaci")
# Kód uzla skúšobnej centrály. Je v poverení, ktoré podpísal jej hlavný kľúč, preto sa nedá odstrániť. Ostré vydanie ho odmietne.
SKUSOBNY_UZOL = "uzol-skbsnskbsn"


def posun_mesiace(den: str, mesiace: int) -> str:
    """Deň o daný počet mesiacov ďalej alebo skôr; keď v mesiaci chýba, platí jeho posledný deň."""
    d = date.fromisoformat(den)
    rok, mesiac = divmod(d.year * 12 + d.month - 1 + mesiace, 12)
    return date(rok, mesiac + 1, min(d.day, calendar.monthrange(rok, mesiac + 1)[1])).isoformat()


def novy_kod_uzla() -> str:
    """Náhodný kód, z ničoho neodvodený."""
    return "uzol-" + "".join(secrets.choice("bcdfghjklmnpqrstvwxz") for _ in range(10))


def _over_tvar(polia, x, nazov):
    try:
        proto._skontroluj(polia, x, nazov)
    except proto.ChybaPola as e:
        raise ChybaSiete("tvar", f"Nesprávny tvar ({nazov}): {e}.") from None


# --- žiadosť -------------------------------------------------------------------------------------

_TVAR_ZIADOSTI = {
    "v": proto._cislo(1, 1), "uzol": proto._null(zapis.UZOL), "podpisovy": zapis.KLUC,
    "sietovy": zapis.KLUC, "obnovovaci": zapis.KLUC, "prezyvka": zapis.TVAR_PREUKAZU["prezyvka"],
    "uschova": proto._logicke, "vyzva": zapis.SOL,
    "podpisy": proto._objekt(**{k: zapis.PODPIS for k in TRI_KLUCE})}


def ziadost(kluce: dict, vyzva: str, *, prezyvka=None, uschova=False, uzol=None) -> dict:
    """`kluce` sú tri páry podľa mena, `vyzva` je náhodná hodnota od vydavateľa. `uzol` je kód pri
    obnove alebo výmene kľúčov, nový uzol ho ešte nemá."""
    z = {"v": 1, "uzol": uzol, "prezyvka": prezyvka, "uschova": uschova, "vyzva": vyzva,
         **{k: kluce[k].jwk["x"] for k in TRI_KLUCE}}
    bajty = zapis.vstup("ziadost", z, ("podpisy",))
    return {**z, "podpisy": {k: zapis.podpis(kluce[k], bajty) for k in TRI_KLUCE}}


def _over_rozne_kluce(x):
    if len({x[k] for k in TRI_KLUCE}) != 3:
        raise ChybaSiete("kluce", "Podpisový, sieťový a obnovovací kľúč musia byť tri rôzne kľúče. "
                         "Vytvorte ich znova.")


def over_ziadost(z, vyzva: str) -> None:
    _over_tvar(_TVAR_ZIADOSTI, z, "ziadost")
    _over_rozne_kluce(z)
    if z["vyzva"] != vyzva:
        raise ChybaSiete("vyzva", "Žiadosť nepatrí k tejto výzve. Vyžiadajte si novú.")
    bajty = zapis.vstup("ziadost", z, ("podpisy",))
    for k in TRI_KLUCE:
        if not zapis.podpis_sedi(z[k], z["podpisy"][k], bajty):
            raise ChybaSiete("podpis", f"Žiadosť nie je podpísaná kľúčom {k}. Podpíšte ju všetkými tromi.")


# --- preukaz --------------------------------------------------------------------------------------


def vydaj(z: dict, *, uzol, seria, od_uzavierky, plati_do, hlas=False, rada=False, sol=None) -> dict:
    """Preukaz z overenej žiadosti, ešte bez podpisov. Podpisy pridá `podpis`."""
    if z["uzol"] not in (None, uzol) or (z["uzol"] is None) != (seria == 1):
        raise ChybaSiete("uzol", "Žiadosť je pre iný uzol alebo inú sériu. Vyžiadajte si novú.")
    return {"v": 1, "uzol": uzol, **{k: z[k] for k in TRI_KLUCE}, "hlas": hlas, "rada": rada,
            "uschova": z["uschova"], "prezyvka": z["prezyvka"],
            "sol": sol or proto.b64url(secrets.token_bytes(16)), "seria": seria,
            "od_uzavierky": od_uzavierky, "plati_do": plati_do, "vydavatel": []}


def _vstup(p):
    return zapis.vstup("preukaz", p, ("vydavatel",))


def podpis(p: dict, par: proto.ParKlucov) -> dict:
    return {**p, "vydavatel": p["vydavatel"] + [{"kid": par.kid, "sig": zapis.podpis(par, _vstup(p))}]}


def id_preukazu(p: dict) -> str:
    """Bez podpisov, tie môžu pribúdať."""
    return proto.odtlacok({k: v for k, v in p.items() if k != "vydavatel"})


def skontroluj(p) -> None:
    _over_tvar(zapis.TVAR_PREUKAZU, p, "preukaz")
    _over_rozne_kluce(p)


def podpisal(p: dict, verejny: str) -> bool:
    return any(x["kid"] == zapis.kid(verejny) and zapis.podpis_sedi(verejny, x["sig"], _vstup(p))
               for x in p["vydavatel"])


def podpisala_vacsina(p: dict, rada) -> bool:
    """Viac než polovica rady. Rada s menej než tromi domácnosťami nerozhoduje."""
    rada = set(rada)
    return len(rada) >= 3 and 2 * sum(podpisal(p, k) for k in rada) > len(rada)


def znacka(uzol: str, obnovovaci: str) -> str:
    """Jediné, čo po odchode uzla ostane. Bez jeho starého preukazu sa z nej nedá zistiť nič, s ním
    podľa nej každý spozná, že sa už neprijme."""
    return hashlib.sha256(b"redimo-domov-znacka/v1\n"
                          + proto.canonical([uzol, obnovovaci])).hexdigest()


def nadvazuje(predosly: dict, p: dict) -> None:
    """Výmena kľúča potrebuje súhlas starého podpisového alebo obnovovacieho kľúča. Uzol tak nevie
    prevziať ani ten, kto ovládne centrálu."""
    if (p["uzol"], p["obnovovaci"], p["seria"]) != (
            predosly["uzol"], predosly["obnovovaci"], predosly["seria"] + 1):
        raise ChybaSiete("seria", "Nový preukaz nenadväzuje na predošlý. Vyžiadajte si ďalšiu sériu.")
    if p["od_uzavierky"] < predosly["od_uzavierky"]:
        raise ChybaSiete("seria", "Nový preukaz nesmie platiť od staršej uzávierky než predošlý.")
    vymena = any(p[k] != predosly[k] for k in ("podpisovy", "sietovy"))
    if vymena and not (podpisal(p, predosly["podpisovy"]) or podpisal(p, predosly["obnovovaci"])):
        raise ChybaSiete("vymena", "Výmenu kľúčov musí podpísať starý alebo obnovovací kľúč uzla.")


def platny(preukazy, zrusenia, uzavierka: int, den, ticho: bool):
    """Preukaz jedného uzla, ktorý platil pri uzávierke, alebo None. `den` je deň tej uzávierky (None
    pred prvou), `ticho` znamená, že ju bez centrály podpísala rada."""
    p = max((p for p in preukazy if p["od_uzavierky"] <= uzavierka),
            key=lambda p: p["seria"], default=None)
    if p is None or any(z["seria"] >= p["seria"] and z["od_uzavierky"] <= uzavierka
                        for z in zrusenia):
        return None
    koniec = posun_mesiace(p["plati_do"], PREDLZENIE_MESIACOV) if ticho else p["plati_do"]
    return p if den is None or den <= koniec else None


# --- kľúče centrály ---------------------------------------------------------------------------------

_TVAR_POVERENIA = {
    "v": proto._cislo(1, 1), "uzol": zapis.UZOL, "pracovny": zapis.KLUC, "seria": zapis.SERIA,
    "od_uzavierky": zapis.OD_NULY, "stare_plati": proto._logicke, "sig": zapis.PODPIS}


def poverenie(hlavny: proto.ParKlucov, *, uzol, pracovny, seria, od_uzavierky, stare_plati=True):
    """Hlavný kľúč určí pracovný kľúč a uzol centrály. `stare_plati` je False, keď bol predošlý
    pracovný kľúč zneužitý: čo ním bolo vydané, od tejto uzávierky neplatí a vydá sa znova."""
    p = {"v": 1, "uzol": uzol, "pracovny": pracovny, "seria": seria, "od_uzavierky": od_uzavierky,
         "stare_plati": stare_plati}
    return {**p, "sig": zapis.podpis(hlavny, zapis.vstup("poverenie", p))}


def over_poverenie(p, hlavny: str) -> None:
    _over_tvar(_TVAR_POVERENIA, p, "poverenie")
    if not zapis.podpis_sedi(hlavny, p["sig"], zapis.vstup("poverenie", p)):
        raise ChybaSiete("podpis", "Pracovný kľúč centrály nepodpísal jej hlavný kľúč. Neprijal sa.")


def pracovny(poverenia, uzavierka: int):
    """Poverenie, ktoré platilo pri uzávierke, alebo None. Zvolený nástupca má prednosť pred centrálou, ktorá zmĺkla, nové
    poverenie podpísané hlavným kľúčom má prednosť pred ním."""
    return max((p for p in poverenia if p["od_uzavierky"] <= uzavierka),
               key=lambda p: (p["seria"], "z_retaze" in p, p["od_uzavierky"]), default=None)


def zvoleny(telo: dict, poverenia) -> dict:
    """Vedenie, ktoré vyplýva z uzávierky rady s poľom `nastupca`. Platí od ďalšej uzávierky a hlavný kľúč ho nepodpísal, preto
    sa nikdy neposiela ani neukladá medzi poverenia: každý si ho odvodí z overenej reťaze."""
    p, n = pracovny(poverenia, telo["cislo"]), telo["nastupca"]
    return {"v": 1, "uzol": n["uzol"], "pracovny": n["pracovny"], "seria": p["seria"] if p else 0,
            "od_uzavierky": telo["cislo"] + 1, "stare_plati": True, "z_retaze": True}


def vydavatel(poverenia, od_uzavierky: int, uzavierka: int):
    """Pracovný kľúč, ktorý smel vydať vec platnú od `od_uzavierky`, ak jej pri `uzavierka` ešte
    možno veriť; inak None."""
    p = pracovny(poverenia, od_uzavierky)
    if p is None or any(not n["stare_plati"] and n["seria"] > p["seria"]
                        and n["od_uzavierky"] <= uzavierka for n in poverenia):
        return None
    return p["pracovny"]


# --- zrušenie a odchod ---------------------------------------------------------------------------------


def _pokyn(polia, par, podpisal_):
    p = {"v": 1, **polia, "podpisal": podpisal_}
    return {**p, "sig": zapis.podpis(par, zapis.vstup("pokyn", p))}


def zrusenie(par, *, uzol, seria, od_uzavierky, podpisal="obnovovaci") -> dict:
    """Od uvedenej uzávierky neplatí preukaz tejto ani nižšej série."""
    return _pokyn({"pokyn": "zrusenie", "uzol": uzol, "seria": seria,
                   "od_uzavierky": od_uzavierky}, par, podpisal)


def odchod(par, *, uzol, obnovovaci, uzavierka, podpisal="obnovovaci") -> dict:
    """Pokyn nesie len značku. Kto uzol pozná, nájde ho podľa nej, a doklad pritom neprezradí kód."""
    return _pokyn({"pokyn": "odchod", "znacka": znacka(uzol, obnovovaci), "uzavierka": uzavierka},
                  par, podpisal)


def skontroluj_pokyn(p) -> None:
    druh = p.get("pokyn") if isinstance(p, dict) else None
    _over_tvar(zapis.TVAR_ODCHODU if druh == "odchod" else zapis.TVAR_ZRUSENIA, p, "pokyn")


def over_pokyn(p: dict, verejny: str) -> bool:
    return zapis.podpis_sedi(verejny, p["sig"], zapis.vstup("pokyn", p))
