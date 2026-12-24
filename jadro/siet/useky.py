"""Úseky: ako sieť unesie milióny domov, hoci žiadny nedrží všetko (docs/SIET.md, Úseky).

Kým má sieť najviac 2 000 domov, je to jediný úsek a uzávierku robí centrála alebo rada ako doteraz. Pri väčšej drží
dom zápisy svojho úseku, denný súhrn celej siete a katalóg. Čisté funkcie bez siete, databázy a hodín.

  bity(domov, teraz), usek(miesto, b)        na koľko úsekov sa sieť delí a do ktorého patrí uzol
  drzi(…)                                    čo uzol drží, kým sa úseky delia alebo spájajú
  vybor, kontakty, na_kontrolu               výber podľa majáka: vyjde každému rovnako a nikto ho vopred nepozná
  susedia(…)                                 s kým si uzol vymieňa zápisy
  zarad_tela(…)                              denný strop úseku
  suhrn, podpis_suhrnu, over_suhrn           denný súhrn úseku a štyri podpisy zo siedmich
  dvojite, posud_namietku                    dva rôzne súhrny a dôkaz, že súhrn klame
  koren_siete, dokaz_siete, over_dokaz_siete od jedného zápisu až po uzávierku siete

`maják` je id uzávierky siete. Kým nevyjde, nikto nevie, čo z neho vypadne.
"""

from __future__ import annotations

import hashlib

from . import zapis
from .zapis import ChybaSiete, proto

NAJVIAC = 2000                  # domov v úseku v priemere, potom sa úseky rozdelia
NAJMENEJ = 400                  # pod týmto priemerom sa spoja; medzi tým sa nič nemení
MAX_BITOV = 16
VYBOR, PODPISOV = 7, 4          # dve štvorice zo siedmich majú vždy spoločného člena
KONTAKTOV = 8                   # pri 40 % vypnutých domov by traja nestačili
DRZITELOV = 12                  # pre `sklad.drzitelia`, keď je úsekov viac
KONTROLOVANYCH = 5
DOBEH = 7                       # konečných súhrnov, kým uzol po delení zahodí druhú polovicu
STROP_TIEL = 5 * 1024 * 1024    # za deň na celý úsek
NAJLEPSICH, NAHODNYCH, INYCH = 4, 4, 3


def cislo_losu(majak: str, ucel: str, x) -> bytes:
    return hashlib.sha256(b"redimo-domov-los/v1\n" + proto.canonical([majak, ucel, x])).digest()


def los(majak: str, ucel: str, kandidati) -> list:
    """Kandidáti v náhodnom poradí, ktoré určuje maják. Poradie na vstupe naň nemá vplyv."""
    return sorted(kandidati, key=lambda x: cislo_losu(majak, ucel, x))


# --- koľko úsekov a kto kam patrí -----------------------------------------------------------------------------


def bity(domov: int, teraz: int = 0) -> int:
    """Úsekov je 2**b. Mení sa najviac o jeden krok: každý sa rozdelí na dva, alebo sa dvojice spoja."""
    if domov > NAJVIAC << teraz and teraz < MAX_BITOV:
        return teraz + 1
    return teraz - 1 if teraz and domov < NAJMENEJ << teraz else teraz


def miesto(uzol: str, majak: str) -> int:
    """Šestnásť bitov, z ktorých sa berie úsek. `majak` je prvá uzávierka po vydaní prvého preukazu uzla, preto si
    úsek nevyberie uzol, centrála ani rada."""
    return int.from_bytes(hashlib.sha256(b"redimo-domov-usek/v1\n" + proto.canonical([uzol, majak])).digest()[:2], "big")


def usek(miesto_: int, b: int) -> int:
    return miesto_ >> MAX_BITOV - b


def usek_balika(odtlacok: str, b: int) -> int:
    return int(odtlacok[:4], 16) >> MAX_BITOV - b


def drzi(miesto_: int, stare: int, nove: int, konecnych: int) -> tuple:
    """(úsek, bity), ktorý uzol drží. Po delení ešte celý starý, kým nový nemá DOBEH konečných súhrnov. Po spojení
    hneď celý nový, chýbajúcu polovicu si doplní."""
    b = stare if nove > stare and konecnych < DOBEH else nove
    return usek(miesto_, b), b


# --- výbery ------------------------------------------------------------------------------------------------------


def vybor(hodnotenia: dict, majak: str, usek_: int) -> list:
    """Sedem náhodných z lepšej polovice uzlov s hlasom. Neurčuje ich, kto je práve pripojený: obe strany rozdelenej
    siete by inak mali vlastný výbor a dva platné súhrny."""
    lepsi = sorted(hodnotenia, key=lambda u: (-hodnotenia[u], u))[:max(VYBOR, (len(hodnotenia) + 1) // 2)]
    return los(majak, f"vybor {usek_}", lepsi)[:VYBOR]


def kontakty(dostupne, majak: str, usek_: int) -> list:
    """Kto cudzím uzlom povie, cez ktoré relé je člen úseku. Menia sa raz týždenne."""
    return los(majak, f"kontakt {usek_}", dostupne)[:KONTAKTOV]


def na_kontrolu(b: int, majak: str) -> list:
    """Úseky, ktoré centrála alebo rada v ten deň celé prepočíta."""
    return sorted(los(majak, "kontrola", range(1 << b))[:KONTROLOVANYCH])


def susedia(moj: str, hodnotenia: dict, ine, nahoda) -> list:
    """Štyria z najlepšej štvrtiny úseku, štyria z celého a traja z iných úsekov. Keby všetci volali štyroch
    najlepších, mal by každý z nich tisíce spojení."""
    clenovia = sorted((u for u in hodnotenia if u != moj), key=lambda u: (-hodnotenia[u], u))
    stvrtina = clenovia[:max(NAJLEPSICH, len(clenovia) // 4)]
    dobri = nahoda.sample(stvrtina, min(NAJLEPSICH, len(stvrtina)))
    zvysok = [u for u in clenovia if u not in dobri]
    cudzi = sorted(set(ine) - set(clenovia) - {moj})
    return dobri + nahoda.sample(zvysok, min(NAHODNYCH, len(zvysok))) + nahoda.sample(cudzi, min(INYCH, len(cudzi)))


def zarad_tela(cakaju, majak: str, strop: int = STROP_TIEL) -> tuple:
    """(dnes, zajtra) z [(id, autor, bajtov, hodnotenie autora)]. Najprv po jednom od každého, lepšie hodnotení skôr,
    aby úsek nezahltil jeden autor ani veľa nových."""
    od_autora, poradie = {}, []
    for id, autor, bajtov, hodnotenie in sorted(cakaju, key=lambda z: cislo_losu(majak, "tela", z[0])):
        od_autora[autor] = od_autora.get(autor, 0) + 1
        poradie.append((od_autora[autor], -hodnotenie, cislo_losu(majak, "tela", id), id, bajtov))
    dnes, zajtra, spolu = [], [], 0
    for *_, id, bajtov in sorted(poradie):
        if spolu + bajtov <= strop:
            dnes.append(id)
            spolu += bajtov
        else:
            zajtra.append(id)
    return dnes, zajtra


# --- súhrn úseku ---------------------------------------------------------------------------------------------------


TVAR_SUHRNU = zapis._objekt(
    v=zapis._cislo(1, 1), usek=zapis._cislo(0, (1 << MAX_BITOV) - 1), bity=zapis._cislo(0, MAX_BITOV),
    uzavierka=zapis.CISLO,              # do ktorej uzávierky siete ide
    predosla=zapis.ID,                  # maják, z ktorého je výbor
    zapisy=zapis.ID, zapisov=zapis.OD_NULY, hodnotenia=zapis.ID, uzlov=zapis.OD_NULY, hlasy=zapis.ID)


def list_hodnotenia(uzol: str, hodnotenie: int, uroven: str) -> str:
    return hashlib.sha256(b"redimo-domov-strom-hodnotenie/v1\n" + proto.canonical([uzol, hodnotenie, uroven])).hexdigest()


def list_hlasu(hlasovanie: str, uzol: str, hlas: str, vaha: int) -> str:
    return hashlib.sha256(b"redimo-domov-strom-hlas/v1\n" + proto.canonical([hlasovanie, uzol, hlas, vaha])).hexdigest()


def suhrn(usek_: int, b: int, *, uzavierka: int, predosla: str, zapisy, hodnotenia, hlasy=()) -> dict:
    """`zapisy`, `hodnotenia` a `hlasy` sú listy stromov (`zapis.list_stromu`, `list_hodnotenia`, `list_hlasu`)."""
    s = {"v": 1, "usek": usek_, "bity": b, "uzavierka": uzavierka, "predosla": predosla,
         "zapisy": zapis.koren(zapisy), "zapisov": len(set(zapisy)),
         "hodnotenia": zapis.koren(hodnotenia), "uzlov": len(set(hodnotenia)), "hlasy": zapis.koren(hlasy)}
    _over_tvar(s)
    return s


def _over_tvar(s) -> None:
    if not TVAR_SUHRNU(s) or s["usek"] >> s["bity"]:
        raise ChybaSiete("tvar", "Súhrn úseku nemá správny tvar.")


def id_suhrnu(s: dict) -> str:
    return hashlib.sha256(zapis.vstup("usek-suhrn", s, bez=())).hexdigest()


def podpis_suhrnu(s: dict, par: proto.ParKlucov) -> dict:
    return {"kid": par.kid, "sig": zapis.podpis(par, zapis.vstup("usek-suhrn", s, bez=()))}


def podpisali(s: dict, podpisy, kluce, sedi=zapis.podpis_sedi) -> frozenset:
    """Ktoré z verejných kľúčov výboru súhrn naozaj podpísali. Cudzí a opakovaný podpis sa neráta."""
    bajty, podla_kid = zapis.vstup("usek-suhrn", s, bez=()), {zapis.kid(k): k for k in kluce}
    return frozenset(podla_kid[p["kid"]] for p in podpisy
                     if p["kid"] in podla_kid and sedi(podla_kid[p["kid"]], p["sig"], bajty))


def over_suhrn(s: dict, podpisy, kluce, *, zrusene=frozenset(), sedi=zapis.podpis_sedi) -> frozenset:
    """Platí so štyrmi podpismi výboru, ktorý určil maják `predosla`. `zrusene` sú kľúče z `dvojite`."""
    _over_tvar(s)
    kto = podpisali(s, podpisy, kluce, sedi) - zrusene
    if len(kto) < PODPISOV:
        raise ChybaSiete("podpisy", "Súhrn úseku nemá štyri podpisy svojho výboru. Úsek deň vynechá, zápisy počkajú.")
    return kto


def dvojite(a, b, kluce, sedi=zapis.podpis_sedi) -> frozenset:
    """Kľúče, ktoré podpísali dva rôzne súhrny toho istého úseku a uzávierky. `a`, `b` sú (súhrn, podpisy)."""
    (sa, pa), (sb, pb) = a, b
    if sa == sb or any(sa[k] != sb[k] for k in ("usek", "bity", "uzavierka", "predosla")):
        return frozenset()
    return podpisali(sa, pa, kluce, sedi) & podpisali(sb, pb, kluce, sedi)


def stav_suhrnu(zaradeny: int, posledna: int, namietnuty: bool) -> str:
    """Do uzávierky siete ide ako predbežný, konečný je až ďalšou. Ráta sa len s konečnými."""
    return "zruseny" if namietnuty else "konecny" if posledna > zaradeny else "predbezny"


def posud_namietku(n: dict, s: dict, podpisy, kluce, spravne, sedi=zapis.podpis_sedi) -> frozenset:
    """Vinníci, teda všetci, čo klamlivý súhrn podpísali. Stačí jeden poctivý člen, dôkaz si overí každý sám.

    `n` je {strom: "hodnotenia" alebo "zapisy", list: odtlačok zo súhrnu, dokaz: jeho dôkaz, udaj: z čoho je list}.
    `spravne(strom, udaj)` povie list, aký tam mal byť, alebo None, keď tam údaj vôbec nepatrí. Vynechaný zápis námietka
    nie je: doplní ho ďalší súhrn, lebo že ho výbor včas mal, sa dokázať nedá."""
    if not isinstance(n, dict) or set(n) != {"strom", "list", "dokaz", "udaj"} or n["strom"] not in ("hodnotenia", "zapisy"):
        raise ChybaSiete("tvar", "Námietka nemá správny tvar.")
    if not zapis.over_dokaz(s[n["strom"]], n["list"], n["dokaz"]):
        raise ChybaSiete("strom", "Namietaný údaj v súhrne nie je, námietka neplatí.")
    if n["list"] != _list(n["strom"], n["udaj"]):
        raise ChybaSiete("udaj", "Údaj v námietke nepatrí k tomu, čo súhrn obsahuje.")
    if spravne(n["strom"], n["udaj"]) == n["list"]:
        raise ChybaSiete("neopravnena", "Súhrn má pravdu, námietka neplatí.")
    return podpisali(s, podpisy, kluce, sedi)


def _list(strom, udaj):
    try:
        return list_hodnotenia(*udaj) if strom == "hodnotenia" else zapis.list_stromu(*udaj)
    except TypeError:
        return None


# --- uzávierka siete ------------------------------------------------------------------------------------------------


_PRAZDNY_USEK = hashlib.sha256(b"redimo-domov-strom-usek/v1\nprazdny").hexdigest()
TVAR_DOKAZU = zapis._objekt(suhrn=TVAR_SUHRNU, v_useku=zapis.TVAR_DOKAZU, v_sieti=zapis.TVAR_DOKAZU)


def _list_useku(s: dict) -> str:
    return hashlib.sha256(b"redimo-domov-strom-usek/v1\n" + bytes.fromhex(id_suhrnu(s))).hexdigest()


def _listy(suhrny: dict, b: int) -> list:
    """Každý úsek má v strome pevné miesto, preto v ňom nemôže byť dvakrát. Kto vynechal, má prázdny list."""
    if any(s["usek"] != u or s["bity"] != b for u, s in suhrny.items()):
        raise ChybaSiete("usek", "Súhrn patrí inému úseku.")
    return [_list_useku(suhrny[u]) if u in suhrny else _PRAZDNY_USEK for u in range(1 << b)]


def koren_siete(suhrny: dict, b: int) -> str:
    """Koreň, ktorý nesie uzávierka siete. `suhrny` sú {úsek: súhrn}."""
    return zapis._koren(_listy(suhrny, b))


def dokaz_siete(suhrny: dict, b: int, usek_: int, listy, list_: str) -> dict:
    """Dôkaz pre kohokoľvek, kto pozná len uzávierku siete. `listy` sú listy toho stromu súhrnu, v ktorom `list_` je."""
    h = _listy(suhrny, b)
    return {"suhrn": suhrny[usek_], "v_useku": zapis.dokaz(listy, list_),
            "v_sieti": {"poradie": usek_, "listov": len(h), "cesta": zapis._cesta(h, usek_)}}


def over_dokaz_siete(koren_: str, b: int, strom: str, list_: str, d) -> bool:
    """`strom` je "zapisy", "hodnotenia" alebo "hlasy"."""
    if not TVAR_DOKAZU(d) or strom not in ("zapisy", "hodnotenia", "hlasy"):
        return False
    s = d["suhrn"]
    return (s["bity"] == b and d["v_sieti"]["poradie"] == s["usek"] and d["v_sieti"]["listov"] == 1 << b
            and zapis.over_dokaz(s[strom], list_, d["v_useku"])
            and zapis.over_dokaz(koren_, _list_useku(s), d["v_sieti"]))
