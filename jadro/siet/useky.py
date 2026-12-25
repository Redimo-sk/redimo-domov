"""Úseky: ako sieť unesie milióny domov, hoci žiadny nedrží všetko (docs/SIET.md, Úseky).

Kým má sieť najviac 2 000 domov, je to jediný úsek a uzávierku robí centrála alebo rada ako doteraz. Pri väčšej drží
dom zápisy svojho úseku, denný súhrn celej siete a katalóg. Čisté funkcie bez siete, databázy a hodín.

  bity(domov, teraz), usek(miesto, b)        na koľko úsekov sa sieť delí a do ktorého patrí uzol
  delenie(telo), drzi(miesto, tela)          čo o delení hovorí uzávierka a čo z toho uzol drží
  kandidati, vybor, kontakty, na_kontrolu    výber podľa majáka: vyjde každému rovnako a nikto ho vopred nepozná
  susedia(…)                                 s kým si uzol vymieňa zápisy
  zarad_tela(…)                              denný strop úseku
  suhrn, podpis_suhrnu, over_suhrn           denný súhrn úseku a štyri podpisy zo siedmich
  sedi_zoznam                                či je to zoznam, z ktorého je súhrn spočítaný
  dvojite, posud_namietku                    dva rôzne súhrny a dôkaz, že súhrn klame
  koren_siete, cesta_useku, dokaz, over_dokaz   od jedného údaja až po uzávierku siete

`maják` je id uzávierky siete. Kým nevyjde, nikto nevie, čo z neho vypadne. `telo` je telo uzávierky.
"""

from __future__ import annotations

import hashlib
from itertools import groupby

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
JEDEN = {"bity": 0, "dalsie": 0, "vynechali": [], "zrusene": [], "vinnici": []}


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


def delenie(telo) -> dict:
    """Pole `useky` uzávierky: na koľko úsekov sa delia jej súhrny (`bity`) a súhrny ďalšej (`dalsie`), kto dnes súhrn nemá,
    ktoré včerajšie zrušila námietka a kto ich podpísal. Sieť s jediným úsekom pole nemá."""
    return (telo or {}).get("useky") or JEDEN


def stav_suhrnu(telo, dalsia, usek_: int) -> str:
    """Súhrn z uzávierky `telo` je predbežný, konečný je až ďalšou, ak ho nezruší. Ráta sa len s konečnými."""
    if usek_ in delenie(telo)["vynechali"]:
        return "vynechal"
    return "predbezny" if dalsia is None else "zruseny" if usek_ in delenie(dalsia)["zrusene"] else "konecny"


def nastupcovia(usek_: int, b: int, nove: int) -> range:
    """Úseky delenia `nove`, ktoré prevzali uzly tohto úseku."""
    return range(usek_ << nove - b, usek_ + 1 << nove - b) if nove >= b else range(usek_ >> b - nove, (usek_ >> b - nove) + 1)


def prienik(x: tuple, y: tuple):
    """Menší z dvoch úsekov (úsek, bity), keď leží v tom druhom, inak None."""
    (u, b), (w, c) = sorted((x, y), key=lambda z: z[1])
    return (w, c) if w >> c - b == u else None


def pokryva(useky, kde: tuple) -> bool:
    """Pokrývajú tie úseky spolu celý úsek `kde`? Napríklad po delení až obe jeho polovice."""
    if any(prienik(x, kde) == kde for x in useky):
        return True
    vnutri = [x for x in useky if prienik(x, kde)]
    return bool(vnutri) and all(pokryva(vnutri, (2 * kde[0] + i, kde[1] + 1)) for i in (0, 1))


def drzi(miesto_: int, tela) -> tuple:
    """(úsek, bity), ktorý uzol drží. `tela` sú uzávierky od poslednej dozadu. Po delení drží celý starý úsek, kým obe
    polovice nemajú DOBEH konečných súhrnov. Po spojení hneď celý nový, chýbajúcu polovicu si doplní."""
    b, konecnych, dalsia = MAX_BITOV, 0, None
    for t in tela:
        d = delenie(t)
        b = min(b, d["bity"], d["dalsie"] if dalsia is None else b)
        if dalsia is not None:
            moj = usek(miesto_, d["bity"])
            konecnych += all(stav_suhrnu(t, dalsia, u) == "konecny" for u in {moj, moj ^ 1})
        if b == 0 or konecnych >= DOBEH:
            break
        dalsia = t
    return usek(miesto_, b), b


# --- výbery ------------------------------------------------------------------------------------------------------


def kandidati(hodnotenia: dict, miesta: dict) -> list:
    """[uzol, miesto] lepšej polovice uzlov s hlasom. Ich odtlačok nesie súhrn, preto si výbor na ďalší deň vie určiť aj
    centrála, ktorá úsek nedrží. Bez toho by mohol súhrn podpísať ktokoľvek a úsek by dookola stál."""
    lepsi = sorted(hodnotenia, key=lambda u: (-hodnotenia[u], u))[:max(VYBOR, (len(hodnotenia) + 1) // 2)]
    return sorted([u, miesta[u]] for u in lepsi)


def vybor(kandidati_, majak: str, usek_: int, b: int) -> list:
    """Sedem náhodných z kandidátov posledného konečného súhrnu, po delení starého úseku, po spojení oboch. Neurčuje ich,
    kto je práve pripojený: obe strany rozdelenej siete by inak mali vlastný výbor a dva platné súhrny."""
    return los(majak, f"vybor {usek_}", {u for u, m in kandidati_ if usek(m, b) == usek_})[:VYBOR]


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
    uzavierka=zapis.CISLO,                  # do ktorej uzávierky siete ide
    predosla=zapis.ID,                      # maják, z ktorého je výbor
    zapisy=zapis.ID, zapisov=zapis.OD_NULY,         # konce denníkov
    bez_textu=zapis.ID,                     # zápisy po tých koncoch, ktorých text výbor ešte nemal
    cudzie=zapis.ID,                        # zápisy z iných úsekov, ktoré pribudli od posledného súhrnu
    hodnotenia=zapis.ID, uzlov=zapis.OD_NULY,       # hodnotenie každého uzla
    tabulka=zapis.ID,                       # z čoho sa hodnotenie počíta ďalší deň
    vybor=zapis.ID,                         # kandidáti ďalšieho výboru
    hlasy=zapis.ID, katalog=zapis.ID,
    trapenia=zapis.ID)                      # čo domy úseku trápi, sčítané

UROVEN = zapis._jedno("novy", "overeny", "spolahlivy", "oporny")
_UDAJ_HODNOTENIA = (zapis.SOL, zapis.UZOL, zapis._cislo(0, 1000), UROVEN, zapis._cislo(0, 5000), zapis.OD_NULY,
                    zapis._null(zapis.DEN))


def UDAJ_HODNOTENIA(x) -> bool:
    """[sol, uzol, hodnotenie, úroveň, váha, činných mesiacov, od] – z čoho sa počíta list. Soľ je z preukazu: po odchode
    uzla zmizne a z listu sa už nedá zistiť, čí bol."""
    return isinstance(x, list) and len(x) == len(_UDAJ_HODNOTENIA) and all(tvar(h) for tvar, h in zip(_UDAJ_HODNOTENIA, x))


def list_hodnotenia(sol, uzol, hodnotenie, uroven, vaha, cinnych, od) -> str:
    return hashlib.sha256(b"redimo-domov-strom-hodnotenie/v1\n"
                          + proto.canonical([sol, uzol, hodnotenie, uroven, vaha, cinnych, od])).hexdigest()


def list_hlasu(id, uzol, hlasovanie, navrh, uzavierka, hlas) -> str:
    """Celý hlas okrem dôvodu. Keby v ňom nebol návrh, jeden dôkaz by platil pre všetky, čo sa vylučujú."""
    return hashlib.sha256(b"redimo-domov-strom-hlas/v1\n"
                          + proto.canonical([id, uzol, hlasovanie, navrh, uzavierka, hlas])).hexdigest()


def _polozka(*tvary):
    return lambda x: isinstance(x, list) and len(x) == len(tvary) and all(tvar(h) for tvar, h in zip(tvary, x))


STROMY = {"zapisy": zapis.list_stromu, "hodnotenia": list_hodnotenia, "hlasy": list_hlasu}
_VAHY = zapis._zoznam(4, 4, zapis.OD_NULY)
_MIESTO = zapis._cislo(0, (1 << MAX_BITOV) - 1)
ZOZNAMY = {                                 # z čoho je súhrn spočítaný, položka po položke
    "zapisy": zapis.STVORICA, "hodnotenia": UDAJ_HODNOTENIA,
    "hlasy": _polozka(zapis.ID, zapis.UZOL, zapis.ID, zapis.ID, zapis.ID, zapis._jedno("ano", "nie")),
    "bez_textu": _polozka(zapis.ID),
    # Zápis z iného úseku a uzávierka, z ktorej je váha jeho autora, inak 0. Aj riešenie z katalógu, ktoré náš uzol hodnotil.
    "cudzie": _polozka(zapis.ID, zapis.OD_NULY),
    "vybor": _polozka(zapis.UZOL, _MIESTO),
    "katalog": _polozka(zapis.ID, _MIESTO, zapis._jedno("prijate", "odporucane"), zapis.ID),      # id zápisu, …, značka autora
    # Druh, modul, počet domov a váhy starších a mladých domov podľa pásma, pozri `ciele.riadky`.
    "trapenia": _polozka(zapis._jedno(*zapis.TRAPENIA, "spolu"), proto.MODUL, zapis.CISLO, _VAHY, _VAHY)}
OBSAH = (*ZOZNAMY, "tabulka")               # čo z obsahu súhrnu sa dá namietať


def listy(strom: str, zoznam) -> list:
    """Listy stromu zo zoznamu. Po odídenom uzle je v ňom namiesto údaja už len odtlačok listu."""
    return [x if isinstance(x, str) else STROMY[strom](*x) for x in zoznam]


def sedi_zoznam(s: dict, strom: str, zoznam) -> bool:
    """Je toto presne ten zoznam, z ktorého je súhrn spočítaný?"""
    if strom == "tabulka":
        return isinstance(zoznam, dict) and odtlacok_tabulky(zoznam) == s[strom]
    tvar = ZOZNAMY[strom]
    if not isinstance(zoznam, list) or not all(tvar(x) or strom in STROMY and zapis.ID(x) for x in zoznam):
        return False
    return (zapis.koren(listy(strom, zoznam)) if strom in STROMY else odtlacok_zoznamu(zoznam)) == s[strom]


def suhrn(usek_: int, b: int, *, uzavierka: int, predosla: str, tabulka: dict, zapisy, hodnotenia, bez_textu=(), hlasy=(),
          cudzie=(), vybor=(), katalog=(), trapenia=()) -> dict:
    """Zoznamy sú podľa ZOZNAMY, `tabulka` je celá tabuľka hodnotenia úseku."""
    s = {"v": 1, "usek": usek_, "bity": b, "uzavierka": uzavierka, "predosla": predosla,
         "zapisy": zapis.koren(listy("zapisy", zapisy)), "zapisov": len(zapisy), "bez_textu": odtlacok_zoznamu(bez_textu),
         "cudzie": odtlacok_zoznamu(cudzie),
         "hodnotenia": zapis.koren(listy("hodnotenia", hodnotenia)), "uzlov": len(hodnotenia),
         "tabulka": odtlacok_tabulky(tabulka), "vybor": odtlacok_zoznamu(vybor), "hlasy": zapis.koren(listy("hlasy", hlasy)),
         "katalog": odtlacok_zoznamu(katalog), "trapenia": odtlacok_zoznamu(trapenia)}
    _over_tvar(s)
    return s


def odtlacok_zoznamu(polozky) -> str:
    """Každá položka raz a v jedinom poradí."""
    return proto.odtlacok([x for x, _ in groupby(sorted(polozky))])


def _riadok(cast: str, kluc: str, hodnota) -> str:
    return hashlib.sha256(b"redimo-domov-riadok/v1\n" + proto.canonical([cast, kluc, hodnota])).hexdigest()


def odtlacok_tabulky(t: dict) -> str:
    """Z odtlačkov riadkov. Po odídenom uzle ostane z jeho riadka len odtlačok (`zmazane`), preto tabuľka sedí ďalej a dostane ju
    aj ten, kto si ju vypýta neskôr. Bez nej by výbor na ďalší deň nemal z čoho počítať."""
    riadky = [_riadok(k, kk, h) for k, x in t.items() if k != "zmazane"
              for kk, h in (x.items() if isinstance(x, dict) else (("", x),))]
    return odtlacok_zoznamu([*riadky, *t.get("zmazane", ())])


def tabulka_bez(t: dict, uzol: str) -> dict:
    """Tabuľka po odchode uzla."""
    jeho = {k: t[k][uzol] for k in ("cudzi", "uzly") if uzol in t.get(k, ())}
    von = {**t, **{k: {u: x for u, x in t[k].items() if u != uzol} for k in jeho}}
    return {**von, "zmazane": {**t.get("zmazane", {}), **{_riadok(k, uzol, h): 1 for k, h in jeho.items()}}} if jeho else t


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


def posud_namietku(n: dict, s: dict, podpisy, kluce, spravne, sedi=zapis.podpis_sedi) -> frozenset:
    """Vinníci, teda všetci, čo klamlivý súhrn podpísali. Stačí jeden poctivý člen, dôkaz si overí každý sám.

    `n` je {strom: pole súhrnu, list: odtlačok zo stromu, dokaz: jeho dôkaz, udaj: z čoho je list}. Keď sú posledné tri null,
    nesedí celé pole. Tak sa namieta aj údaj, ktorý vinníci neukážu: falošné hodnotenie by si inak nechali pre seba, kým
    nebude súhrn konečný.
    `spravne(strom, udaj)` povie list, aký tam mal byť, alebo None, keď tam údaj nepatrí. S údajom None povie celé pole, alebo
    None, keď sa zo zoznamov, ktoré výbor k súhrnu vydal, spočítať nedá. Vynechaný zápis námietka nie je: doplní ho ďalší
    súhrn, lebo že ho výbor včas mal, sa dokázať nedá."""
    if not isinstance(n, dict) or set(n) != {"strom", "list", "dokaz", "udaj"} or n["strom"] not in OBSAH:
        raise ChybaSiete("tvar", "Námietka nemá správny tvar.")
    if n["list"] is None and n["dokaz"] is None and n["udaj"] is None:
        ocakavane, je = spravne(n["strom"], None), s[n["strom"]]
    else:
        if n["strom"] not in STROMY or not zapis.over_dokaz(s[n["strom"]], n["list"], n["dokaz"]):
            raise ChybaSiete("strom", "Namietaný údaj v súhrne nie je, námietka neplatí.")
        if n["list"] != _list(n["strom"], n["udaj"]):
            raise ChybaSiete("udaj", "Údaj v námietke nepatrí k tomu, čo súhrn obsahuje.")
        ocakavane, je = spravne(n["strom"], n["udaj"]), n["list"]
    if ocakavane == je:
        raise ChybaSiete("neopravnena", "Súhrn má pravdu, námietka neplatí.")
    return podpisali(s, podpisy, kluce, sedi)


def vinnik(kid: str, predosla: str) -> str:
    """Pod čím je v uzávierke ten, kto podpísal zrušený súhrn. `predosla` je maják toho súhrnu. Kto uzol pozná, nájde ho,
    po jeho odchode sa z odtlačku nedá zistiť nič."""
    return hashlib.sha256(b"redimo-domov-vinnik/v1\n" + proto.canonical([kid, predosla])).hexdigest()


def _list(strom, udaj):
    try:
        return STROMY[strom](*udaj)
    except (TypeError, proto.ChybaProtokolu):       # nesprávny počet alebo druh hodnôt od cudzieho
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


def cesta_useku(suhrny: dict, b: int, usek_: int) -> dict:
    """Dôkaz, že súhrn úseku je v uzávierke. Spraví ho, kto uzávierku skladal, a dostane ho každý úsek."""
    h = _listy(suhrny, b)
    return {"poradie": usek_, "listov": len(h), "cesta": zapis._cesta(h, usek_)}


def odhad_domov(suhrny: dict, b: int) -> int:
    """Koľko denníkov má celá sieť. Úsek, ktorý deň vynechal, sa ráta priemerom ostatných, inak by sa kvôli výpadku spájali."""
    return sum(s["zapisov"] for s in suhrny.values()) * (1 << b) // max(1, len(suhrny))


def sol_uzavierky(cislo: int, predosla, koren_: str) -> str:
    """Soľ uzávierky s úsekmi si navrhovateľ nevolí. Skúšaním solí by si inak vybral maják, a tým výbory na ďalší deň."""
    vstup = b"redimo-domov-sol-uzavierky/v1\n" + proto.canonical([cislo, predosla, koren_])
    return proto.b64url(hashlib.sha256(vstup).digest()[:16])


def je_v_uzavierke(telo: dict, s, cesta) -> bool:
    """Je súhrn `s` naozaj v uzávierke `telo` na mieste svojho úseku?"""
    b = delenie(telo)["bity"]
    return (b > 0 and TVAR_SUHRNU(s) and zapis.TVAR_DOKAZU(cesta) and s["usek"] < 1 << b
            and (s["bity"], s["uzavierka"], s["predosla"]) == (b, telo["cislo"], telo["predosla"])
            and (cesta["poradie"], cesta["listov"]) == (s["usek"], 1 << b)
            and zapis.over_dokaz(telo["koren"], _list_useku(s), cesta))


def dokaz(s: dict, cesta: dict, strom: str, zoznam, udaj) -> dict:
    """Dôkaz pre kohokoľvek, kto pozná len uzávierky siete. `zoznam` je celý zoznam, z ktorého je strom súhrnu."""
    return {"suhrn": s, "v_useku": zapis.dokaz(listy(strom, zoznam), STROMY[strom](*udaj)), "v_sieti": cesta}


def over_dokaz(telo, dalsia, strom: str, list_: str, d) -> bool:
    """`strom` je "zapisy", "hodnotenia" alebo "hlasy". Bez uzávierky `dalsia`, ktorou je súhrn konečný, neplatí nič."""
    return (strom in STROMY and TVAR_DOKAZU(d) and je_v_uzavierke(telo, d["suhrn"], d["v_sieti"])
            and stav_suhrnu(telo, dalsia, d["suhrn"]["usek"]) == "konecny"
            and zapis.over_dokaz(d["suhrn"][strom], list_, d["v_useku"]))
