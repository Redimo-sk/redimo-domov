"""Uzávierka: reťaz denných súhrnov, ich podpisy, rozdelenie siete a návrat centrály (docs/SIET.md).

Reťaz si overí ktokoľvek len z uzávierok a z hlavného kľúča centrály. Kto v rade sedel, z nej nezistí:
členovia podpisujú kľúčmi na jeden týždeň a väzba kľúča na uzol je predmet mimo reťaze, ktorý po 30 dňoch zmizne.

  vytvor(…), rozdiely(…)                 návrh uzávierky a porovnanie s tým, čo vyšlo mne
  over_prvu, over_dalsiu, over_retaz     pravidlá reťaze: číslo, epocha, podpisy, zmena rady
  dvojity_podpis, over_dvojity           dôkaz, že kľúč podpísal dve uzávierky s jedným číslom
  vyber(a, b, tep)                       ktorá vetva reťaze platí po spojení rozdelenej siete
  konecna(u, teraz)                      výsledok platí až po 24 hodinách
  rozhodnutie_rady(…)                    či rada vec naozaj a právom prijala
  odovzdavacia(…), stav_rozhodnuti(…)    čo z rozhodnutí rady centrála potvrdila a čo zrušila
  clenstvo, over_clenstvo                väzba týždenného kľúča na uzol
  ponuka, over_ponuku                    uzol sa ponúka viesť sieť po roku ticha centrály
  Podpisovac, PodpisovacCentraly         jedno číslo, jeden podpis, aj po reštarte
  over_kandidata(…)                      súhrn úseku pred zaradením: tvar, výbor a štyri podpisy
  over_balik(…)                          celý doklad k vydaniu rady, ako ho dostane domácnosť

`sedi(kľúč, podpis, bajty)` overuje podpis. Kto nemá knižnicu cryptography, dá vlastnú, napríklad cez openssl.
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import sqlite3
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone

from . import preukaz as pr
from . import rada as ra
from . import useky as us
from . import zapis
from .zapis import ChybaSiete, id_uzavierky, proto

NAVRHOVATEL_MA = timedelta(hours=2)
VAZBA_DNI = 30
NIC = {"za": 0, "proti": 0, "vaha_za": 0, "vaha_proti": 0}


def _chyba(dovod, text):
    raise ChybaSiete(dovod, text)


def _dni(od: str, po: str) -> int:
    return (date.fromisoformat(po) - date.fromisoformat(od)).days


# --- obsah a podpis -------------------------------------------------------------------------------------


def vytvor(p: Clanok | None, *, den, vydal, seria=0, stvorice=(), hodnotenie=None, verzia_hodnotenia, rada,
           hlasovania=(), odchody=(), sol=None, suhrny=None, zrusene=(), vinnici=(), hlasuje_sa=False,
           nastupca=None) -> dict:
    """Uzávierka po `p` bez podpisov. `rada` sú týždenné kľúče budúcej rady, zoradené, aby poradie nič neprezradilo.

    Keď má sieť viac úsekov, namiesto `stvorice` a `hodnotenie` sa zadajú `suhrny`, teda {úsek: súhrn}, ktoré prešli
    `over_kandidata`, a `zrusene`, úseky, ktorých súhrn v `p` zvrátila námietka; `vinnici` sú kľúče, ktoré ho podpísali.
    Kým sa hlasuje, delenie sa nemení."""
    listy = [zapis.list_stromu(*s) for s in stvorice]
    b, cislo = us.delenie(p.telo)["dalsie"] if p else 0, p.telo["cislo"] + 1 if p else 1
    koren, listov = (us.koren_siete(suhrny, b), us.odhad_domov(suhrny, b)) if b else (zapis.koren(listy), len(set(listy)))
    telo = zapis.nove_telo({
        "cislo": cislo, "epocha": _epocha(p, vydal, seria), "den": den,
        "predosla": p and p.id, "vydal": vydal, "koren": koren, "listov": listov,
        "hodnotenie": koren if b else hodnotenie, "verzia_hodnotenia": verzia_hodnotenia, "hlasovania": list(hlasovania),
        "rada": sorted(rada), "odchody": sorted(odchody), "podpisy": [], **({"nastupca": nastupca} if nastupca else {})})
    dalsie = b if vydal == "rada" or hlasuje_sa else us.bity(listov, b)
    if b or dalsie:
        vynechali = [u for u in range(1 << b) if u not in suhrny] if b else []
        return {**telo, "sol": us.sol_uzavierky(cislo, telo["predosla"], koren),
                "useky": {"bity": b, "dalsie": dalsie, "vynechali": vynechali, "zrusene": sorted(zrusene),
                          "vinnici": sorted({us.vinnik(zapis.kid(k), p.telo["predosla"]) for k in vinnici})}}
    return {**telo, "sol": sol} if sol else telo


def rozdiely(telo: dict, moje: dict) -> list:
    """Polia, v ktorých mi vyšlo iné. Člen podpíše len návrh bez rozdielov; soľ určuje navrhovateľ."""
    return sorted(k for k in telo.keys() | moje.keys() if k not in ("sol", "podpisy") and telo.get(k) != moje.get(k))


def _vstup(cislo: int, id: str) -> bytes:
    """Podpisuje sa číslo a odtlačok. Dôkaz o dvojitom podpise je preto krátky a obsah nenesie."""
    return b"redimo-domov-uzavierka/v1\n" + proto.canonical([cislo, id])


def podpis(telo: dict, par: proto.ParKlucov) -> dict:
    """Položka poľa `podpisy`. V prevádzke podpisuje len Podpisovac, ten si číslo najprv zapíše."""
    return {"kid": par.kid, "sig": zapis.podpis(par, _vstup(telo["cislo"], id_uzavierky(telo)))}


def pridaj_podpisy(telo: dict, podpisy) -> dict:
    """Podpisy pribúdajú bez zmeny id; od jedného kľúča ostane jeden."""
    vsetky = {x["kid"]: x for x in [*podpisy, *telo["podpisy"]]}
    return {**telo, "podpisy": [vsetky[k] for k in sorted(vsetky)]}


# --- reťaz ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Clanok:
    """Overená uzávierka a to, čo z reťaze treba na overenie ďalšej."""
    telo: dict
    id: str
    podpisali: frozenset        # platné kľúče, ktoré ju podpísali
    seria: int                  # poverenie centrály, ktorá ju vydala; 0 je rada
    rada_od: str                # deň zloženia v `rada`, najskôr deň poslednej uzávierky centrály
    prva_rady: str | None       # deň prvej uzávierky rady v tomto tichu, None keď centrála nemlčí
    clenov: int                 # veľkosť rady, ktorá ju smela podpísať
    zvoleni: tuple = ()         # vedenia, ktoré doteraz zvolila rada (preukaz.zvoleny)

    @property
    def cislo(self) -> int:
        return self.telo["cislo"]

    @property
    def vrchol(self) -> list:
        return [self.cislo, self.id]

    @property
    def ticho_dni(self) -> int:
        """Od dňa pred prvou uzávierkou rady. Skutočné ticho je aspoň také dlhé."""
        return _dni(self.prva_rady, self.telo["den"]) + 1 if self.prva_rady else 0


def _epocha(p, vydal, seria) -> int:
    """Zvýši sa vždy, keď sa zmení, kto uzávierky vydáva: prevzatie, návrat, záložná centrála, obnova."""
    if p is None:
        return 0
    return p.telo["epocha"] + ((p.telo["vydal"], p.seria) != (vydal, seria))


def over_poverenia(poverenia, hlavny: str, sedi=zapis.podpis_sedi) -> list:
    """Poverenia pracovných kľúčov podpísané hlavným kľúčom. Jediné neplatné zastaví všetko."""
    for p in poverenia:
        pr._over_tvar(pr._TVAR_POVERENIA, p, "poverenie")
        if not sedi(hlavny, p["sig"], zapis.vstup("poverenie", p)):
            _chyba("podpis", "Pracovný kľúč centrály nepodpísal jej hlavný kľúč. Neprijal sa.")
    if len({p["seria"] for p in poverenia}) != len(poverenia):
        _chyba("seria", "Dve poverenia centrály majú rovnakú sériu. Vyžiadajte ich znova.")
    return list(poverenia)


def _tvar(telo):
    try:
        zapis.skontroluj_telo("uzavierka", telo)
    except proto.ChybaProtokolu as e:
        _chyba("tvar", f"Uzávierka nemá správny tvar: {e}.")
    if telo["rada"] != sorted(telo["rada"]):
        _chyba("tvar", "Kľúče rady v uzávierke nie sú zoradené. Neprijala sa.")
    if "useky" in telo and telo["sol"] != us.sol_uzavierky(telo["cislo"], telo["predosla"], telo["koren"]):
        _chyba("useky", "Soľ uzávierky s úsekmi musí vyjsť z jej obsahu, nikto si ju nevolí. Neprijala sa.")


def _podpisali(telo, kluce, dvojite, sedi) -> frozenset:
    bajty = _vstup(telo["cislo"], id_uzavierky(telo))
    return frozenset(k for k in kluce if (telo["cislo"], k) not in dvojite and any(
        x["kid"] == zapis.kid(k) and sedi(k, x["sig"], bajty) for x in telo["podpisy"]))


def _podpis_centraly(telo, poverenia, dvojite, sedi):
    p = pr.pracovny(poverenia, telo["cislo"])
    podpisali = _podpisali(telo, [p["pracovny"]], dvojite, sedi) if p else frozenset()
    if not podpisali:
        _chyba("podpis", "Uzávierku nepodpísal platný pracovný kľúč centrály, alebo ním podpísala dve rôzne. "
               "Rozhodne hlavný kľúč centrály.")
    return p["seria"], podpisali


def over_prvu(telo, poverenia, *, dvojite=frozenset(), sedi=zapis.podpis_sedi) -> Clanok:
    """Začiatok reťaze je vždy uzávierka centrály."""
    _tvar(telo)
    if telo["vydal"] != "centrala":
        _chyba("retaz", "Reťaz uzávierok musí začínať uzávierkou centrály. Vyžiadajte si dlhšiu.")
    seria, podpisali = _podpis_centraly(telo, poverenia, dvojite, sedi)
    return Clanok(telo, id_uzavierky(telo), podpisali, seria, telo["den"], None, 0)


def over_dalsiu(p: Clanok, telo, poverenia, *, dvojite=frozenset(), sedi=zapis.podpis_sedi) -> Clanok:
    """Uzávierka, ktorá ide po `p`, alebo ChybaSiete. `dvojite` sú dvojice (číslo, kľúč) z dôkazov."""
    _tvar(telo)
    if (telo["cislo"], telo["predosla"]) != (p.cislo + 1, p.id) or telo["den"] < p.telo["den"]:
        _chyba("retaz", "Uzávierka nenadväzuje na predošlú. Neprijala sa.")
    _over_useky(p.telo, telo)
    if telo["vydal"] == "centrala":
        seria, podpisali = _podpis_centraly(telo, (*poverenia, *p.zvoleni), dvojite, sedi)
        clanok = Clanok(telo, id_uzavierky(telo), podpisali, seria, telo["den"], None, 0, p.zvoleni)
    else:
        podpisali = _podpisali(telo, p.telo["rada"], dvojite, sedi)
        _over_radu(p, telo, podpisali)
        zlozenie = p.rada_od if telo["rada"] == p.telo["rada"] else telo["den"]
        clanok = Clanok(telo, id_uzavierky(telo), podpisali, 0, zlozenie, p.prva_rady or telo["den"],
                        len(p.telo["rada"]), p.zvoleni)
        if "nastupca" in telo:
            if not ra.smie("centrala", clanok.ticho_dni):
                _chyba("ticho", f"Centrála mlčala {clanok.ticho_dni} dní, nástupcu smie rada zvoliť až po roku.")
            clanok = replace(clanok, zvoleni=(*p.zvoleni, pr.zvoleny(telo, (*poverenia, *p.zvoleni))))
    if telo["epocha"] != _epocha(p, telo["vydal"], clanok.seria):
        _chyba("epocha", "Uzávierka má nesprávnu epochu. Neprijala sa.")
    return clanok


def _over_useky(pred: dict, telo: dict) -> None:
    """Delenie ohlási vždy predošlá uzávierka, aby každý vopred vedel, pre ktorý úsek súhrn počíta. O krok sa zmení len
    podľa počtu domov a počas ticha centrály nikdy. Úsek, ktorému námietka zrušila súhrn, dnes nový nemá: staval by na zlom."""
    u, bolo = us.delenie(telo), us.delenie(pred)
    smie = {u["bity"]} | ({us.bity(telo["listov"], u["bity"])} if telo["vydal"] == "centrala" else set())
    if u["bity"] != bolo["dalsie"] or u["dalsie"] not in smie:
        _chyba("useky", "Sieť sa v uzávierke delí inak, než dovoľujú pravidlá. Neprijala sa.")
    for x in u["zrusene"]:
        stoja = us.nastupcovia(x, bolo["bity"], u["bity"])
        if x >> bolo["bity"] or not bolo["bity"] or x in bolo["vynechali"] or not set(stoja) <= set(u["vynechali"]):
            _chyba("useky", "Uzávierka ruší súhrn, ktorý nebol, alebo hneď prijíma nový. Neprijala sa.")


def _over_radu(p, telo, podpisali):
    if not ra.ma_vacsinu(len(podpisali), len(p.telo["rada"])):
        _chyba("vacsina", f"Uzávierku podpísalo {len(podpisali)} z {len(p.telo['rada'])} členov rady, to nie je viac "
               "než polovica. Neplatí, jej obsah ostáva ako vetva a hlasuje sa znova.")
    if telo["den"] <= p.telo["den"]:
        _chyba("retaz", "Rada smie vydať najviac jednu uzávierku denne a prvú až deň po centrále.")
    if telo["verzia_hodnotenia"] != p.telo["verzia_hodnotenia"]:
        _chyba("pravidla", "Pravidlá hodnotenia rada meniť nesmie. Uzávierka sa neprijala.")
    if telo["rada"] != p.telo["rada"]:
        if _dni(p.rada_od, telo["den"]) < ra.ZLOZENIE_DNI:
            _chyba("zlozenie", "Zloženie rady platí sedem dní, skôr sa nemení.")
        if len(telo["rada"]) < ra.NAJMENEJ or set(telo["rada"]) & set(p.telo["rada"]):
            _chyba("zlozenie", "Nová rada potrebuje aspoň troch členov a každý nový týždenný kľúč.")


def over_retaz(uzavierky, poverenia, *, dvojite=frozenset(), sedi=zapis.podpis_sedi) -> list:
    if not isinstance(uzavierky, (list, tuple)) or not uzavierky:
        _chyba("retaz", "Chýbajú uzávierky.")
    retaz = [over_prvu(uzavierky[0], poverenia, dvojite=dvojite, sedi=sedi)]
    for telo in uzavierky[1:]:
        retaz.append(over_dalsiu(retaz[-1], telo, poverenia, dvojite=dvojite, sedi=sedi))
    return retaz


def over_kandidata(p: dict, s: dict, podpisy, predosle, kluce: dict, *, zrusene=frozenset(), sedi=zapis.podpis_sedi) -> frozenset:
    """Smie súhrn úseku ísť do uzávierky po `p`? Zistí to aj ten, kto úsek nedrží. Vráti kľúče, ktoré ho podpísali.

    predosle   [(súhrn, kandidáti)]: všetky posledné konečné súhrny, ktoré úsek pokrývajú, teda jeho vlastný, po delení
               starý, po spojení oba. Pri prvom delení siete je súhrn None a kandidáti sú z jej poslednej tabuľky
    kluce      {uzol: podpisový kľúč} z platných preukazov
    zrusene    kľúče, ktoré podpísali dva rôzne súhrny (`us.dvojite`)"""
    b, majak = us.delenie(p)["dalsie"], zapis.id_uzavierky(p)
    us._over_tvar(s)
    if (s["bity"], s["uzavierka"], s["predosla"]) != (b, p["cislo"] + 1, majak):
        _chyba("useky", "Súhrn nepatrí do ďalšej uzávierky alebo delí sieť inak. Neprijal sa.")
    if not predosle or any(x and (s["usek"] not in us.nastupcovia(x["usek"], x["bity"], b)
                                  or x["vybor"] != us.odtlacok_zoznamu(k)) for x, k in predosle):
        _chyba("vybor", "Kandidáti výboru nesedia s posledným konečným súhrnom úseku. Vyžiadajte ich znova.")
    vybor = us.vybor([k for _, zoznam in predosle for k in zoznam], majak, s["usek"], b)
    return us.over_suhrn(s, podpisy, [kluce[u] for u in vybor if u in kluce], zrusene=zrusene, sedi=sedi)


def konecna(telo: dict, teraz: datetime) -> bool:
    """Uzávierka pozná len svoj deň, preto sa 24 hodín ráta od jeho konca. Za ten čas sa ukáže dvojitý podpis."""
    return teraz >= datetime.combine(date.fromisoformat(telo["den"]), datetime.min.time(), timezone.utc) + timedelta(days=2)


# --- kto navrhuje ---------------------------------------------------------------------------------------------


def navrhovatel(rada, cislo: int, trva: timedelta) -> str:
    """Kľúč člena, ktorý je na rade; `trva` je čas od chvíle, keď sa uzávierka mala navrhnúť."""
    rada = sorted(rada)
    return rada[(cislo + max(0, trva // NAVRHOVATEL_MA)) % len(rada)]


def pokracuj(navrhy):
    """Ďalší navrhovateľ nezačína odznova: ponesie návrh s najviac podpismi. Kto už podpísal, iný nepodpíše, preto by
    nový návrh hlasy len rozdelil. None znamená, že má navrhnúť vlastný."""
    return min(navrhy, key=lambda t: (-len({x["kid"] for x in t["podpisy"]}), id_uzavierky(t)), default=None)


# --- dvojitý podpis ---------------------------------------------------------------------------------------------

_POLOVICA = proto._objekt(id=zapis.ID, sig=zapis.PODPIS)
_TVAR_DVOJITEHO = {"v": proto._cislo(1, 1), "cislo": zapis.CISLO, "kluc": zapis.KLUC, "a": _POLOVICA, "b": _POLOVICA}


def dvojity_podpis(a: dict, b: dict, kluce, sedi=zapis.podpis_sedi) -> list:
    """Dôkazy o kľúčoch, ktoré podpísali obe uzávierky s rovnakým číslom. Neobsahujú kód uzla ani obsah."""
    if a["cislo"] != b["cislo"] or id_uzavierky(a) == id_uzavierky(b):
        return []
    dokazy = []
    for k in sorted(kluce):
        polovice = [{"id": id_uzavierky(t), "sig": x["sig"]} for t in sorted((a, b), key=id_uzavierky)
                    for x in t["podpisy"] if x["kid"] == zapis.kid(k)
                    and sedi(k, x["sig"], _vstup(t["cislo"], id_uzavierky(t)))]
        if len({p["id"] for p in polovice}) == 2:
            dokazy.append({"v": 1, "cislo": a["cislo"], "kluc": k, "a": polovice[0], "b": polovice[-1]})
    return dokazy


def over_dvojity(d, sedi=zapis.podpis_sedi) -> tuple:
    """(číslo, kľúč), ktorého podpisy sa pri tomto čísle nerátajú, alebo ChybaSiete."""
    pr._over_tvar(_TVAR_DVOJITEHO, d, "dvojity")
    if d["a"]["id"] == d["b"]["id"] or not all(sedi(d["kluc"], d[x]["sig"], _vstup(d["cislo"], d[x]["id"])) for x in "ab"):
        _chyba("podpis", "Dôkaz o dvojitom podpise nesedí. Neprijal sa.")
    return d["cislo"], d["kluc"]


# --- rozdelená sieť -------------------------------------------------------------------------------------------------


def vyvracia(vetva, tep) -> bool:
    """Tep centrály z času, keď mala podľa rady mlčať, a ktorý uzávierky rady nepozná. Uzol s takým tepom prevzatiu
    neverí, kým na vetvu nenadviaže sama centrála."""
    prva = next((i for i, c in enumerate(vetva) if c.telo["vydal"] == "rada"), None)
    if tep is None or prva is None or any(c.telo["vydal"] == "centrala" for c in vetva[prva:]):
        return False
    return (tep["cas"][:10] >= vetva[prva].prva_rady and tep["uzavierka"][0] >= vetva[prva].cislo - 1
            and tep["uzavierka"][1] not in {c.id for c in vetva[prva:]})


def _vedie_nastupca(c: Clanok) -> bool:
    """Podpísal uzávierku nástupca, ktorého rada zvolila v tejto reťazi? Poverenie hlavným kľúčom má inú sériu."""
    return any(z["seria"] == c.seria and z["pracovny"] in c.podpisali for z in c.zvoleni)


def vyber(a: list, b: list, tep=None) -> tuple:
    """(platná reťaz, zadržané vetvy). Obe sú overené a majú spoločný začiatok.

    Platí vyššia epocha, pri rovnakej centrála. Keď končia centrálou obe a práve jednu vedie nástupca zvolený radou, platí
    jeho, lebo druhá časť siete voľbu nevidela; predbehne ho len poverenie hlavným kľúčom s vyššou sériou. Rozhodujú len
    samotné reťaze, preto to vyjde na každom uzle rovnako, nech sa spojí hocikedy. Keď sa nedá rozhodnúť, platí len
    spoločná časť a obe vetvy sa zadržia mimo hlavnej vetvy. Obsah zadržaných sa nestráca, ostáva ako vetva."""
    k = next((i for i, (x, y) in enumerate(zip(a, b)) if x.id != y.id), min(len(a), len(b)))
    if k == 0:
        _chyba("retaz", "Reťaze uzávierok nemajú spoločný začiatok. Vyžiadajte si dlhšie.")
    vetvy = [r[k:] for r in (a, b)]
    if not all(vetvy):
        return max(a, b, key=len), ()
    dobre = [v for v in vetvy if not vyvracia(v, tep)]
    if len(dobre) == 2:
        nastupca = [_vedie_nastupca(v[-1]) for v in vetvy]

        def sila(v):
            c = v[-1]
            navyse = (c.seria, _vedie_nastupca(c)) if nastupca[0] != nastupca[1] else ()
            return (c.telo["epocha"], c.telo["vydal"] == "centrala", *navyse)
        dobre = [v for v in vetvy if sila(v) > min(map(sila, vetvy))]
    platna = dobre[0] if len(dobre) == 1 else []
    return a[:k] + platna, tuple(v for v in vetvy if v is not platna)


# --- rozhodnutia rady -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Rozhodnutie:
    navrh: dict             # telo návrhu
    uzavierka: int
    ticho_dni: int
    za: int
    clenov: int
    na_zaklad: bool         # viac než dve tretiny hlasov aj podpisov uzávierky


def rozhodnutie_rady(retaz, navrhy: dict, navrh: str, teraz: datetime) -> Rozhodnutie:
    """Overí, že rada návrh `navrh` právom prijala a výsledok už platí. `navrhy` je {id: (hlavička, telo)}
    návrhu a toho, ktorý hlasovanie otvoril; uzávierka uvádza ich id, preto ich netreba overovať podpisom."""
    kde = next(((c, h) for c in retaz if c.telo["vydal"] == "rada" for h in c.telo["hlasovania"]
                if (h["navrh"], h["vysledok"]) == (navrh, "prijate")), None)
    if kde is None:
        _chyba("neprijate", "Rada tento návrh neprijala.")
    c, h = kde
    for i in {navrh, h["hlasovanie"]}:
        hlavicka, telo = navrhy.get(i, (None, None))
        try:
            zapis.skontroluj_hlavicku(hlavicka)
            zapis.skontroluj_telo("navrh", telo)
        except proto.ChybaProtokolu:
            _chyba("tvar", "Návrh alebo otvorenie hlasovania chýba, alebo nemá správny tvar.")
        if hlavicka["druh"] != "navrh" or zapis.id_zapisu(hlavicka) != i or not zapis.telo_patri(hlavicka, telo):
            _chyba("navrh", "Priložený návrh nie je ten, o ktorom rada hlasovala.")
    t = navrhy[navrh][1]
    if t["hlasovanie"] != (None if navrh == h["hlasovanie"] else h["hlasovanie"]):
        _chyba("navrh", "Návrh nepatrí do tohto hlasovania.")
    otvorena = next((x for x in retaz if x.vrchol == navrhy[h["hlasovanie"]][0]["uzavierka"]), None)
    if otvorena is None or otvorena.cislo >= c.cislo:
        _chyba("retaz", "V reťazi chýba uzávierka, pri ktorej sa hlasovanie otvorilo. Vyžiadajte si dlhšiu.")
    if not ra.skoncilo(otvorena.telo["den"], c.telo["den"], t["bezpecnostny"]):
        _chyba("lehota", "Hlasovanie sa skončilo skôr, než mohli hlasovať všetci. Neplatí.")
    clenov = len(otvorena.telo["rada"])
    if not (ra.ma_vacsinu(h["za"], clenov) and h["za"] + h["proti"] <= clenov and h["vaha_za"] > h["vaha_proti"]):
        _chyba("vacsina", f"Za hlasovalo {h['za']} z {clenov} členov rady, to na hlavnú vetvu nestačí.")
    if not ra.smie(t["vec"], c.ticho_dni, bezpecnostny=t["bezpecnostny"]):
        _chyba("ticho", f"Centrála vtedy mlčala {c.ticho_dni} dní, na také rozhodnutie je to málo.")
    if stav_rozhodnuti(retaz)[navrh] == "vetva":
        _chyba("zrusene", "Redimo toto rozhodnutie rady zrušilo. Ostáva dostupné ako vetva.")
    if not konecna(c.telo, teraz):
        _chyba("skoro", "Od uzávierky s týmto rozhodnutím neprešlo 24 hodín. Skúste neskôr.")
    return Rozhodnutie(t, c.cislo, c.ticho_dni, h["za"], clenov, ra.ma_vacsinu(h["za"], clenov, True)
                       and ra.ma_vacsinu(len(c.podpisali), c.clenov, True))


def stav_rozhodnuti(retaz) -> dict:
    """{návrh prijatý radou: plati, potvrdene, vetva}. Kým sa centrála nevyjadrí, rozhodnutie platí."""
    stav = {}
    for c in retaz:
        for h in c.telo["hlasovania"]:
            if c.telo["vydal"] == "rada" and h["vysledok"] == "prijate":
                stav[h["navrh"]] = "plati"
            elif c.telo["vydal"] == "centrala" and h["navrh"] in stav and h["vysledok"] in ("prijate", "zrusene"):
                stav[h["navrh"]] = "potvrdene" if h["vysledok"] == "prijate" else "vetva"
    return stav


def odovzdavacia(retaz, *, potvrdene=(), zrusene=(), vlastne=()) -> list:
    """Pole `hlasovania` pre uzávierku, ktorou sa centrála vracia. Súhlas rady nepotrebuje.

    potvrdene, zrusene   id návrhov, ktoré prijala rada; o zvyšku sa centrála vyjadrí do 14 dní
    vlastne              id rozhodnutí, ktoré centrála spravila sama v oddelenej časti siete
    """
    otvorili = {h["navrh"]: h["hlasovanie"] for c in retaz for h in c.telo["hlasovania"] if h["navrh"]}
    if (set(potvrdene) | set(zrusene)) - set(stav_rozhodnuti(retaz)) or set(potvrdene) & set(zrusene):
        _chyba("neprijate", "Potvrdiť alebo zrušiť sa dá len to, čo rada prijala, a každé len raz.")
    return ([{"hlasovanie": otvorili[n], "navrh": n, "vysledok": v, **NIC}
             for v, zoznam in (("prijate", potvrdene), ("zrusene", zrusene)) for n in sorted(zoznam)]
            + [{"hlasovanie": i, "navrh": None, "vysledok": "prijate", **NIC} for i in sorted(vlastne)])


# --- väzba týždenného kľúča na uzol ------------------------------------------------------------------------------------

_TVAR_CLENSTVA = {"v": proto._cislo(1, 1), "uzol": zapis.UZOL, "kid": zapis.KLUC, "tyzdenny": zapis.KLUC,
                  "uzavierka": zapis._uzavierka, "sol": zapis.SOL, "sig": zapis.PODPIS, "sig_tyzdenny": zapis.PODPIS}
_BEZ = ("sig", "sig_tyzdenny")


def clenstvo(uzol: str, podpisovy: proto.ParKlucov, tyzdenny: proto.ParKlucov, uzavierka) -> dict:
    """Podpisujú oba kľúče: uzol svoj týždenný kľúč uznáva a cudzí si nikto neprivlastní."""
    c = {"v": 1, "uzol": uzol, "kid": podpisovy.kid, "tyzdenny": tyzdenny.jwk["x"], "uzavierka": list(uzavierka),
         "sol": proto.b64url(secrets.token_bytes(16))}
    bajty = zapis.vstup("clenstvo", c)
    return {**c, "sig": zapis.podpis(podpisovy, bajty), "sig_tyzdenny": zapis.podpis(tyzdenny, bajty)}


def over_clenstvo(c, podpisovy: str, uzavierka) -> bool:
    try:
        proto._skontroluj(_TVAR_CLENSTVA, c, "clenstvo")
    except proto.ChybaProtokolu:
        return False
    bajty = zapis.vstup("clenstvo", c, _BEZ)
    return (c["uzavierka"] == list(uzavierka) and c["kid"] == zapis.kid(podpisovy)
            and zapis.podpis_sedi(podpisovy, c["sig"], bajty) and zapis.podpis_sedi(c["tyzdenny"], c["sig_tyzdenny"], bajty))


def vazba_uplynula(den_vazby: str, den: str) -> bool:
    return _dni(den_vazby, den) >= VAZBA_DNI


# --- nástupca centrály ---------------------------------------------------------------------------------------------------

TVAR_PONUKY = {"v": proto._cislo(1, 1), "uzol": zapis.UZOL, "kid": zapis.KLUC, "pracovny": zapis.KLUC, "sig": zapis.PODPIS,
               "sig_pracovny": zapis.PODPIS}


def ponuka(uzol: str, podpisovy: proto.ParKlucov, pracovny: proto.ParKlucov) -> dict:
    """Uzol sa ponúka viesť sieť. Odtlačok ponuky je `odtlacok` v návrhu s vecou `centrala`."""
    x = {"v": 1, "uzol": uzol, "kid": podpisovy.kid, "pracovny": pracovny.jwk["x"]}
    bajty = zapis.vstup("nastupca", x)
    return {**x, "sig": zapis.podpis(podpisovy, bajty), "sig_pracovny": zapis.podpis(pracovny, bajty)}


def over_ponuku(x: dict, podpisovy: str) -> bool:
    bajty = zapis.vstup("nastupca", x, ("sig", "sig_pracovny"))
    return (x["kid"] == zapis.kid(podpisovy) and zapis.podpis_sedi(podpisovy, x["sig"], bajty)
            and zapis.podpis_sedi(x["pracovny"], x["sig_pracovny"], bajty))


# --- podpisovanie --------------------------------------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS kluce (verejny TEXT PRIMARY KEY, sukromny BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS podpisane (cislo INTEGER PRIMARY KEY, id TEXT NOT NULL, telo TEXT NOT NULL);
"""


class Podpisovac:
    """Týždenné kľúče člena rady a záznam, čo už podpísal. Beží v podpisovači uzla.

    Súbor stavu sa nesmie zálohovať: starý záznam by dovolil podpísať to isté číslo druhý raz. Po obnove počítača
    preto člen nemá ani týždenný kľúč a podpisuje znova od ďalšieho zloženia rady."""

    def __init__(self, cesta):
        os.close(os.open(cesta, os.O_CREAT | os.O_RDWR, 0o600))
        self._db = sqlite3.connect(cesta, isolation_level=None)
        self._db.execute("PRAGMA synchronous=EXTRA")    # zápis prežije aj výpadok prúdu
        self._db.execute("PRAGMA secure_delete=ON")
        self._db.executescript(_SCHEMA)

    @contextlib.contextmanager
    def _transakcia(self):
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise

    def novy_kluc(self) -> str:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        k = Ed25519PrivateKey.generate()
        verejny = proto.par(k).jwk["x"]
        self._db.execute("INSERT INTO kluce VALUES (?,?)", (verejny, k.private_bytes_raw()))
        return verejny

    def zabudni_kluce(self, okrem=()) -> None:
        """Po výmene rady sa staré kľúče zmažú, aby nimi nikto nepodpísal starý týždeň."""
        for (k,) in self._db.execute("SELECT verejny FROM kluce").fetchall():
            if k not in okrem:
                self._db.execute("DELETE FROM kluce WHERE verejny=?", (k,))

    def par(self, verejny: str) -> proto.ParKlucov:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        r = self._db.execute("SELECT sukromny FROM kluce WHERE verejny=?", (verejny,)).fetchone()
        if r is None:
            _chyba("kluc", "Týždenný kľúč tu nie je. Počkajte na ďalšie zloženie rady.")
        return proto.par(Ed25519PrivateKey.from_private_bytes(r[0]))

    def podpisana(self, cislo: int):
        """Uzávierka, ktorá je na tomto čísle podpísaná, alebo None. Keď počítač spadol skôr, než ju odoslal, pošle ju."""
        r = self._db.execute("SELECT telo FROM podpisane WHERE cislo=?", (cislo,)).fetchone()
        return r and json.loads(r[0])

    def _zapis_cislo(self, telo: dict) -> None:
        cislo, id = telo["cislo"], id_uzavierky(telo)
        with self._transakcia():
            r = self._db.execute("SELECT id FROM podpisane WHERE cislo=?", (cislo,)).fetchone()
            najvyssie = self._db.execute("SELECT MAX(cislo) FROM podpisane").fetchone()[0] or 0
            if (r is None and cislo < najvyssie) or (r is not None and r[0] != id):
                _chyba("cislo", "Uzávierka s týmto alebo vyšším číslom je už podpísaná. Použite ju, druhá sa nepodpíše.")
            self._db.execute("INSERT OR IGNORE INTO podpisane VALUES (?,?,?)",
                             (cislo, id, json.dumps({**telo, "podpisy": []})))

    def podpis(self, telo: dict, kluc: str) -> dict:
        """Najprv trvalý zápis čísla, až potom podpis. Tú istú uzávierku podpíše aj po reštarte."""
        _tvar(telo)
        par = self.par(kluc)
        if telo["vydal"] != "rada":
            _chyba("vydal", "Člen rady podpisuje len uzávierku rady.")
        self._zapis_cislo(telo)
        return podpis(telo, par)

    def vrchol(self, kluc: str, uzavierka, vyzva: str) -> dict:
        """Odpoveď centrále, ktorá sa po obnove pýta, kde sieť je."""
        return vrchol(self.par(kluc), uzavierka, vyzva)


_TVAR_VRCHOLU = {"v": proto._cislo(1, 1), "kid": zapis.KLUC, "uzavierka": zapis._uzavierka, "vyzva": zapis.SOL,
                 "sig": zapis.PODPIS}


def vrchol(par: proto.ParKlucov, uzavierka, vyzva: str) -> dict:
    v = {"v": 1, "kid": par.kid, "uzavierka": list(uzavierka), "vyzva": vyzva}
    return {**v, "sig": zapis.podpis(par, zapis.vstup("vrchol", v))}


class PodpisovacCentraly(Podpisovac):
    """Centrála po každom spustení najprv dobehne najvyššiu uzávierku. O tom, že je obnovená zo starej zálohy, sama
    nevie, a druhou uzávierkou s tým istým číslom by rozdvojila celú sieť."""

    def __init__(self, cesta, par: proto.ParKlucov):
        super().__init__(cesta)
        self._par, self._posledna = par, None

    def dobehni(self, c: Clanok, vyzva: str, potvrdenia) -> None:
        """`c` je koniec overenej reťaze stiahnutej od uzlov, `potvrdenia` sú odpovede členov jeho rady (vrchol) na
        výzvu `vyzva`. Kým sieť radu nemá, chráni centrálu len overený koniec jej denníka."""
        rada, suhlasia = {zapis.kid(k): k for k in c.telo["rada"]}, set()
        for v in potvrdenia:
            try:
                proto._skontroluj(_TVAR_VRCHOLU, v, "vrchol")
            except proto.ChybaProtokolu:
                continue
            k = rada.get(v["kid"])
            if k is None or v["vyzva"] != vyzva or not zapis.podpis_sedi(k, v["sig"], zapis.vstup("vrchol", v)):
                continue
            if v["uzavierka"][0] > c.cislo:
                _chyba("stara", f"Sieť je už pri uzávierke {v['uzavierka'][0]}, tu je {c.cislo}. Najprv ju dobehnite.")
            if v["uzavierka"] == c.vrchol:
                suhlasia.add(k)
        if rada and 2 * len(suhlasia) <= len(rada):
            _chyba("vacsina", f"Poslednú uzávierku potvrdilo {len(suhlasia)} z {len(rada)} členov rady, treba viac než "
                   "polovicu. Centrála dovtedy nič nepodpíše.")
        self._posledna = c.id

    def podpis(self, telo: dict, kluc=None) -> dict:
        _tvar(telo)
        id = id_uzavierky(telo)
        if telo["cislo"] > 1 and self._posledna is None:
            _chyba("stara", "Centrála sa po spustení ešte neopýtala siete na poslednú uzávierku. Najprv ju dobehnite.")
        if telo["vydal"] != "centrala" or (telo["cislo"] > 1 and self._posledna not in (telo["predosla"], id)):
            _chyba("retaz", "Uzávierka nenadväzuje na poslednú, ktorú sieť potvrdila. Nepodpísala sa.")
        self._zapis_cislo(telo)
        self._posledna = id
        return podpis(telo, self._par)


# --- doklad k vydaniu ------------------------------------------------------------------------------------------------------

_TVAR_BALIKA = proto._objekt(
    v=proto._cislo(1, 1), poverenia=proto._zoznam(1, 100, lambda x: isinstance(x, dict)),
    uzavierky=proto._zoznam(2, 1000, lambda x: isinstance(x, dict)), navrh=zapis.ID,
    navrhy=proto._zoznam(1, 2, proto._objekt(hlavicka=lambda x: isinstance(x, dict), telo=lambda x: isinstance(x, dict))))
_TVAR_STAVU = proto._objekt(uzavierka=lambda x: zapis._uzavierka(x) and x[0] > 0, dvojite=lambda x: isinstance(x, list),
                            tep=proto._null(proto._objekt(**zapis.TVAR_TEPU)))


def over_balik(balik, hlavny: str, stav, teraz: datetime, sedi=zapis.podpis_sedi) -> Rozhodnutie:
    """Doklad, že vydanie schválila rada, overený len z hlavného kľúča centrály a z toho, čo vie sama domácnosť.

    `stav` je z uzla domácnosti: `uzavierka` posledná, ktorú pozná, `tep` posledný tep centrály alebo None, `dvojite`
    dôkazy o dvojitých podpisoch. Reťaz musí jej uzávierku obsahovať, inak by stačili staré ukradnuté kľúče."""
    if not _TVAR_BALIKA(balik):
        _chyba("tvar", "Doklad o rozhodnutí rady nemá správny tvar.")
    if not _TVAR_STAVU(stav):
        _chyba("stav", "Domácnosť nevie, pri ktorej uzávierke sieť je. Bez toho sa vydanie rady nedá overiť.")
    dvojite = frozenset(over_dvojity(d, sedi) for d in stav["dvojite"])
    poverenia = over_poverenia(balik["poverenia"], hlavny, sedi)
    retaz = over_retaz(balik["uzavierky"], poverenia, dvojite=dvojite, sedi=sedi)
    if stav["uzavierka"] not in [c.vrchol for c in retaz]:
        _chyba("retaz", "Uzávierky v doklade nenadväzujú na tie, ktoré domácnosť pozná.")
    if retaz[-1].telo["den"] > (teraz + timedelta(days=1)).date().isoformat():
        _chyba("hodiny", "Uzávierka je z budúcnosti. Skontrolujte dátum a čas počítača.")
    if vyvracia(retaz, stav["tep"]):
        _chyba("ticho", "Domácnosť má správu, že centrála v tom čase žila. Rada nemala právo rozhodnúť.")
    try:
        navrhy = {zapis.id_zapisu(n["hlavicka"]): (n["hlavicka"], n["telo"]) for n in balik["navrhy"]}
    except proto.ChybaProtokolu:
        _chyba("tvar", "Návrh v doklade nemá správny tvar.")
    r = rozhodnutie_rady(retaz, navrhy, balik["navrh"], teraz)
    c = next(c for c in retaz if c.cislo == r.uzavierka)
    if stav["tep"] and c.prva_rady <= stav["tep"]["cas"][:10] <= c.telo["den"]:
        _chyba("ticho", "Centrála sa ozvala skôr, než rada rozhodla. O tejto veci už rozhoduje centrála.")
    return r
