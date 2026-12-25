"""Denný súhrn úseku zo skladu: výpočet, podpis člena výboru, námietka a jej posúdenie (docs/SIET.md, Úseky).

Pravidlá sú v useky.py a hodnotenie.py, údaje v sklade. Tu sa len spoja. Výpočet číta celý úsek, preto ho nerobí služba
siete, ale program, ktorý má na to pamäť. Tabuľku hodnotenia posledného súhrnu si drží sklad (`zoznam(id, "tabulka")`).

  spocitaj(sklad, kde)              súhrn úseku do ďalšej uzávierky aj so zoznamami, z ktorých je
  zopakuj(sklad, s)                 to isté z koncov denníkov, ktoré uvádza cudzí súhrn
  clen(sklad, usek, podpisuj)       čo má dnes urobiť člen výboru: navrhnúť, podpísať, alebo nič
  na_uzavierku(sklad)               súhrny, ktoré môžu ísť do ďalšej uzávierky siete
  mala_siet, hlasovania, odchody    zvyšok uzávierky zo skladu; počíta ho centrála a v jej tichu každý člen rady
  namietka(sklad, s)                dôkaz, že súhrn v uzávierke klame, alebo None
  posud(sklad, s, podpisy, n)       vinníci, keď má námietka pravdu
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from . import ciele as ci
from . import hodnotenie as ho
from . import katalog as ka
from . import preukaz as pr
from . import rada as ra
from . import useky as us
from . import uzavierka as uz
from . import zapis
from .zapis import ChybaSiete, proto


@dataclass(frozen=True)
class Spocitany:
    suhrn: dict
    zoznamy: dict               # podľa useky.ZOZNAMY a "tabulka"


def _chyba(co):
    raise ChybaSiete("chyba", f"Na prepočítanie úseku chýba {co}. Počkajte na výmenu so susedmi.")


def _tabulky(sklad, kde, n) -> list:
    """Z čoho sa počíta ďalej: vlastná tabuľka hodnotenia, po delení starého úseku, po spojení oboch."""
    tabulky = [sklad.zoznam(sklad._id_zoznamov(*x) or "", "tabulka") for x in sklad.predosle(kde, n, aj_predbezne=True)]
    if None in tabulky:
        _chyba("tabuľka hodnotenia posledného súhrnu")
    return tabulky


def _aspon_predosle(sklad, kde, n, konce, bez, necinne) -> tuple:
    """(konce, bez textu) opravené tak, aby nechýbalo nič, čo už predošlý súhrn rátal. Vynechať sa smie len to, čo pribudlo:
    známka, ktorá raz zmizne a zas sa vráti, by sa rátala dvakrát a zlé rozhodnutie by sa dalo na deň schovať."""
    konce, bez, centraly = {x[1]: x for x in konce}, {i for i, in bez}, sklad.centraly(n)
    for c, usek in sklad.predosle(kde, n, aj_predbezne=True):
        bolo, vtedy = sklad.konce_vtedy(c, usek)
        if bolo is None or usek is not None and vtedy is None:
            _chyba("zoznam zápisov posledného súhrnu")
        bolo = {x[1]: x for x in bolo if isinstance(x, list) and sklad._preukazy(x[1]) and sklad.v_useku(x[1], (kde,))}
        for uzol, x in bolo.items():
            moj = konce.get(uzol, x)
            if uzol in konce and moj[2] >= x[2]:
                continue
            r = sklad._zapis(x[3])
            if r and r["stav"] == "platny":
                if r["uzavierka"] > necinne or uzol in centraly:
                    konce[uzol] = [moj[0], *x[1:]]
            elif not sklad._zrusenia(uzol):         # zápisy ukradnutým kľúčom zmizli každému
                _chyba("zápis, ktorý už v súhrne bol")
        if vtedy is not None:
            bez -= {i for i in bez if [i] not in vtedy and (r := sklad._zapis(i)) and r["uzol"] in bolo
                    and r["cislo"] <= bolo[r["uzol"]][2]}
    return sorted(konce.values(), key=lambda x: x[1]), sorted([i] for i in bez)


def _dennik_useku(sklad, konce, bez, uplynule) -> list:
    """Zápisy úseku po konce, ktoré súhrn uvádza. Čo je v sklade navyše, sa nepoužije, ani text, ktorý výbor ešte nemal, ani
    zápis, ktorý ďalšia uzávierka zmaže."""
    zapisy, bez = [], {i for i, in bez}
    chybaju = {r["id"] for r in sklad.db.riadky("SELECT id FROM siet_zapisy WHERE stav='platny' AND telo_stav='chyba'")} - bez
    for _, uzol, cislo, id in konce:
        r = sklad._zapis(id)
        if r is None or (r["uzol"], r["cislo"], r["stav"]) != (uzol, cislo, "platny"):
            _chyba("zápis, ktorým končí niektorý denník")
        for h, t in sklad.dennik(uzol):
            uplynul = h["uzavierka"][0] <= uplynule.get(h["druh"], -1)
            if h["cislo"] > cislo or uplynul and h["cislo"] < cislo:
                continue
            i = zapis.id_zapisu(h)
            if i in chybaju and not uplynul:
                _chyba("text niektorého zápisu")
            zapisy.append((h, None if uplynul or i in bez else t))
    return zapisy


def _vahy(sklad, tabulka, zaklad, clenovia, vsetky, nove) -> dict:
    """{uzol: [uzávierka, váha, úroveň]} hodnotiteľov z iných úsekov. Po delení ich pozná stará tabuľka, inak dôkaz."""
    vahy = {**tabulka["cudzi"], **{u: [zaklad, r["vaha"], r["uroven"]] for u, r in tabulka["uzly"].items() if u not in clenovia}}
    for id, k in nove:
        uzol = vsetky[id]["uzol"]
        if k > vahy.get(uzol, [0])[0]:
            udaj = sklad.vaha_pri(uzol, k) or _chyba("dôkaz váhy hodnotiteľa")
            vahy[uzol] = [k, udaj[4], udaj[3]]
    return vahy


def spocitaj(sklad, kde, *, n=None, konce=None, bez=None, cudzie=None) -> Spocitany:
    """Súhrn úseku `kde` do uzávierky po `n`, predvolene do ďalšej. `konce`, `bez` (textu) a `cudzie` sú zoznamy iného člena
    výboru: bez nich sa vezme všetko, čo v sklade je. Z rovnakých zoznamov vyjde každému to isté."""
    p = sklad.posledna() if n is None else sklad._uzavierka(n)
    n, uzavierky = p["cislo"], {t["cislo"]: t for t in sklad._tela_dozadu(p["cislo"])}
    zaklad, tabulka = max(c for c, _ in sklad.predosle(kde, n, aj_predbezne=True)), ho.spoj_tabulky(_tabulky(sklad, kde, n))
    (uplynule, necinne), centraly = sklad.uplynie(p["den"]), sklad.centraly(n)
    if konce is None:
        konce = [x for x in sklad.stvorice(kde) if sklad._zapis(x[3])["uzavierka"] > necinne or x[1] in centraly]
    konce, bez = _aspon_predosle(sklad, kde, n, konce, sklad.bez_textu(kde) if bez is None else bez, necinne)
    naposledy = {uzol: sklad._zapis(id)["uzavierka"] for _, uzol, _, id in konce if sklad._zapis(id)}
    clenovia = {u: q for u in sklad.uzly_useku(kde) if (od := sklad._preukazy(u)[0]["od_uzavierky"]) < n
                and (naposledy.get(u, od) > necinne or u in centraly) and (q := sklad.preukaz(u, n))}
    zapisy = _dennik_useku(sklad, konce, bez, uplynule)
    vsetky = {r["id"]: r for r in sklad.cudzie(kde) if r["uzavierka"] > uplynule.get(r["druh"], -1)}
    zaradene = {i for i, r in vsetky.items() if 0 < r["zaradeny"] <= zaklad}
    ohodnotene, riesenia = {t["odtlacok"] for h, t in zapisy if h["druh"] == "hodnotenie" and t}, sklad.cudzie_riesenia(kde)
    if cudzie is None:
        # Známka bez dôkazu váhy počká, kým dôkaz nepríde.
        cudzie = [[i, r["vaha"]] for i, r in vsetky.items() if i not in zaradene and (r["vaha"] or r["druh"] != "hodnotenie")]
        cudzie += [[i, 0] for i, (b, _) in riesenia.items() if b in ohodnotene and b not in tabulka["baliky"]]
    nove = [x for x in sorted(cudzie) if x[0] in vsetky]
    autori = {**tabulka["baliky"], **dict(riesenia[i] for i, _ in cudzie if i in riesenia and i not in vsetky)}
    if any(i not in vsetky and i not in riesenia for i, _ in cudzie):
        _chyba("zápis z iného úseku")
    hodnoteni = [u for u in clenovia if u != sklad.centrala(n)]
    cudzi = {u: x for u, x in _vahy(sklad, tabulka, zaklad, clenovia, vsetky, nove).items() if u not in clenovia}
    znacky = {r[0]["znacka"]: u for u in cudzi if (r := sklad._preukazy(u))}
    v = ho.vypocitaj(
        zapisy + sklad.daj(sorted(zaradene | {i for i, _ in nove})), den=p["den"], uzavierky=uzavierky, centrala=sklad.centrala,
        preukazy={u: [q for r in sklad._preukazy(u) if (q := json.loads(r["preukaz"]))["od_uzavierky"] <= n] for u in hodnoteni},
        predosla=tabulka, cudzi=cudzi, cudzie_baliky={b: znacky[z] for b, z in autori.items() if z in znacky})
    # Autor je tu len značkou: tá po jeho odchode smie ostať, kód nie.
    v.tabulka["baliky"] = {b: z for b, z in autori.items() if b in ohodnotene}
    od = n + 1 - ra.HLASY_UZAVIEROK
    zoznamy = {
        "zapisy": konce, "bez_textu": bez, "cudzie": sorted(cudzie), "tabulka": v.tabulka,
        "katalog": polozky_katalogu(sklad, v, p["den"], kde[1]),
        "hodnotenia": [ho.udaj(u, clenovia[u.kod]["sol"]) for _, u in sorted(v.uzly.items())],
        "trapenia": ci.riadky(zapisy, v.tabulka["uzly"], p["den"], n, ho.mesiacov(uzavierky[1]["den"], p["den"])),
        "hlasy": ra.hlasy_useku((zapis.id_zapisu(h), h["uzol"], t) for h, t in zapisy
                                if h["druh"] == "hlas" and t is not None and h["uzavierka"][0] >= od),
        # Kto má nulu, podpísal falošný súhrn alebo škodil. Vo výbore nebude, ani keď je úsek malý.
        "vybor": us.kandidati({u.kod: u.hodnotenie for u in v.uzly.values() if u.vaha and u.hodnotenie},
                              {u: sklad.miesto(u) for u in hodnoteni})}
    return Spocitany(us.suhrn(*kde, uzavierka=n + 1, predosla=p["id"], **zoznamy), zoznamy)


def polozky_katalogu(sklad, v: ho.Vysledok, den: str, b: int = 0) -> list:
    """Čo z úseku patrí do katalógu, zoznam pre jeho súhrn. V sieti s jediným úsekom ide rovno do `Sklad.vlastny_katalog`."""
    kandidati = []
    for id, stav, naposledy in v.katalog:
        (h, _), = sklad.daj([id])
        kandidati.append((id, sklad.miesto(h["uzol"]) or 0, stav, sklad._preukazy(h["uzol"])[0]["znacka"], naposledy,
                          len(proto.canonical(h)) + h["telo_bajtov"]))
    return ka.vyber(kandidati, sklad._hranica(pr.posun_mesiace(den, -ka.BEZ_POUZITIA_MESIACOV)), b)


def zopakuj(sklad, s) -> Spocitany:
    """Prepočíta úsek z tých istých koncov denníkov a cudzích zápisov, aké uvádza súhrn `s`. Dôvod chyby: `chyba` niečo ešte
    nedorazilo, `neiste` niekto medzitým odišiel alebo mazal a presne to už nevyjde nikomu."""
    id, kde = us.id_suhrnu(s), (s["usek"], s["bity"])
    konce, bez, cudzie = (sklad.zoznam(id, strom) for strom in ("zapisy", "bez_textu", "cudzie"))
    if None in (konce, bez, cudzie):
        _chyba("zoznam, z ktorého je súhrn spočítaný")
    if any(isinstance(x, str) for x in konce) or _mazalo_sa(sklad, kde, konce, {i for i, in bez}, {i for i, _ in cudzie}):
        raise ChybaSiete("neiste", "Od súhrnu niekto odišiel alebo mazal, presne sa už prepočítať nedá.")
    return spocitaj(sklad, kde, n=s["uzavierka"] - 1, konce=konce, bez=bez, cudzie=cudzie)


def _mazalo_sa(sklad, kde, konce, bez, cudzie) -> bool:
    """Je tu výmaz, o ktorom výbor ešte nevedel? Zmazaný text už nemá nikto a hodnotenie bez neho vyjde inak."""
    po = {uzol: cislo for _, uzol, cislo, _ in konce}
    vlastne = sklad.db.riadky("SELECT id, uzol, cislo FROM siet_zapisy WHERE druh='vymaz' AND stav='platny' AND uzavierka>=%s",
                              sklad.posledna()["cislo"] - us.DOBEH)
    return (any(r["cislo"] > po.get(r["uzol"], 0) or r["id"] in bez for r in vlastne if sklad.v_useku(r["uzol"], (kde,)))
            or any(r["druh"] == "vymaz" and r["id"] not in cudzie and not r["zaradeny"] for r in sklad.cudzie(kde)))


def clen(sklad, usek: int, podpisuj, *, navrhuje: bool = True):
    """Denná práca člena výboru: podpíše návrh s najviac podpismi, ktorý vyšiel aj jemu, a keď taký nie je, navrhne vlastný.
    Chybný návrh iného člena preto deň nezastaví. Vráti súhrn, ktorý podpísal, alebo None. `podpisuj(s)` vráti podpis, alebo
    None, keď na toto číslo už podpísal iný; `navrhuje` je False, kým je na rade iný člen (`uzavierka.navrhovatel`).
    ChybaSiete povie, čo na vlastný návrh ešte chýba."""
    n = sklad.posledna()["cislo"] + 1
    if sklad.uzol not in (sklad.vybor(usek) or ()):
        return None
    for r in sklad.navrhy(n, usek):
        s = json.loads(r["suhrn"])
        try:
            moj = zopakuj(sklad, s)
        except ChybaSiete:                  # zoznam alebo zápis ešte nedorazil, skúsi sa o chvíľu
            continue
        if moj.suhrn == s:
            return _podpis(sklad, moj, podpisuj)
    return _podpis(sklad, spocitaj(sklad, (usek, sklad.delenie()["dalsie"])), podpisuj) if navrhuje else None


def _podpis(sklad, x: Spocitany, podpisuj):
    podpis = podpisuj(x.suhrn)
    if podpis is None:
        return None
    sklad.pridaj_suhrn(x.suhrn, [podpis])
    for strom, zoznam in x.zoznamy.items():
        sklad.pridaj_zoznam(us.id_suhrnu(x.suhrn), strom, zoznam)
    return x.suhrn


def na_uzavierku(sklad) -> dict:
    """{úsek: súhrn} pre `uzavierka.vytvor`, z návrhov v sklade. Kto podpísal dva rôzne, nemá ani jeden podpis; úsek, ktorému tak
    štyri podpisy nezostanú, deň vynechá. Stačí poznať kandidátov výboru, úsek držať netreba."""
    p, von = json.loads(sklad.posledna()["telo"]), {}
    b, n = us.delenie(p)["dalsie"], p["cislo"] + 1
    for usek in range(1 << b) if b else ():
        navrhy = [(json.loads(r["suhrn"]), json.loads(r["podpisy"])) for r in sklad.navrhy(n, usek)]
        predosle = []
        for c, x in sklad.predosle((usek, b)):
            r = x is not None and sklad.zaradeny_suhrn(c, x)
            predosle.append((r and json.loads(r["suhrn"]), sklad.zoznam(sklad._id_zoznamov(c, x) or "", "vybor")))
        if not navrhy or any(k is None or s is None for s, k in predosle):
            continue
        predosle = [(s or None, k) for s, k in predosle]
        kluce = {u: q["podpisovy"] for u in sklad.vybor(usek) if (q := sklad.preukaz(u))}
        dvojite = frozenset().union(*(us.dvojite(x, y, kluce.values()) for i, x in enumerate(navrhy) for y in navrhy[:i]))
        for s, podpisy in navrhy:
            try:
                uz.over_kandidata(p, s, podpisy, predosle, kluce, zrusene=dvojite)
            except ChybaSiete:
                continue
            von[usek] = s
            break
    return von


def mala_siet(sklad, den: str, predosla, konce=None) -> tuple:
    """(ho.Vysledok, konce denníkov) siete s jediným úsekom do uzávierky z dňa `den`, `predosla` je tabuľka poslednej. Denník sa
    ráta len po zápis, ktorého text ešte neprišiel: z koncov, ktoré uzávierka uvedie, potom vyjde každému to isté. `konce` sú id
    koncov z návrhu iného člena rady, vtedy sa ráta presne po ne, alebo je to ChybaSiete."""
    caka = {r["uzol"]: r["n"] for r in sklad.db.riadky(
        "SELECT uzol, MIN(cislo) AS n FROM siet_zapisy WHERE stav='platny' AND telo_stav='chyba' GROUP BY uzol")}
    stvorice = sklad.stvorice() if konce is None else sklad.stvorice_koncov(konce)
    if stvorice is None or konce is not None and any(caka.get(uzol, cislo + 1) <= cislo for _, uzol, cislo, _ in stvorice):
        _chyba("zápis alebo text, ktorý návrh uvádza")
    if konce is not None:
        caka = {uzol: cislo + 1 for _, uzol, cislo, _ in stvorice}
    konce, zapisy = [], []
    for sol, uzol, cislo, _ in stvorice:
        dennik = [(h, t) for h, t in sklad.dennik(uzol) if h["cislo"] < caka.get(uzol, cislo + 1)]
        if dennik:
            po = dennik[-1][0]["cislo"]             # rozdvojený denník má na konci dva zápisy, platí menšie id ako v sklade
            konce.append([sol, uzol, po, min(zapis.id_zapisu(h) for h, _ in dennik if h["cislo"] == po)])
            zapisy += dennik
    centrala = sklad.centrala()
    return ho.vypocitaj(
        zapisy, den=den, centrala=sklad.centrala, predosla=predosla, uzavierky={t["cislo"]: t for t in sklad._tela_dozadu()},
        preukazy={u: [json.loads(r["preukaz"]) for r in sklad._preukazy(u)] for u in sklad.uzly() if u != centrala}), konce


def hlasovania(sklad, den: str, clenovia, ticho_dni: int = 0, konce=None) -> tuple:
    """(výsledky hlasovaní, ktorým do dňa `den` uplynula lehota, či sa o niečom ešte hlasuje). `clenovia(n)` je {uzol: váha} rady
    pri uzávierke `n`. Raz vyhodnotené hlasovanie sa neopakuje. `konce` sú štvorice stromu uzávierky: čo je za nimi, sa neráta."""
    po = None if konce is None else {uzol: cislo for _, uzol, cislo, _ in konce}
    tela = {t["cislo"]: t for t in sklad._tela_dozadu()}
    hotove, navrhy, hlasy = {h["hlasovanie"] for t in tela.values() for h in t["hlasovania"]}, {}, []
    for r in sklad.db.riadky("SELECT z.id, z.uzol, z.cislo, z.druh, z.uzavierka, t.telo FROM siet_zapisy z JOIN siet_tela t "
                             "ON t.id=z.id WHERE z.druh IN ('navrh','hlas') AND z.stav<>'caka' ORDER BY z.id"):
        if po is not None and r["cislo"] > po.get(r["uzol"], 0):
            continue
        if r["druh"] == "navrh":
            navrhy[r["id"]] = r["uzol"], json.loads(r["telo"]), r["uzavierka"]
        else:
            hlasy.append((r["id"], r["uzol"], json.loads(r["telo"])))
    von, caka = [], False
    for i, (uzol, t, n) in navrhy.items():
        if t["hlasovanie"] is not None or i in hotove or n not in tela or uzol not in (clenov := clenovia(n)):
            continue
        if not ra.skoncilo(tela[n]["den"], den, t["bezpecnostny"]):
            caka = True
            continue
        von += [v.polozka(i) for v in ra.vyhodnot(i, {j: x[:2] for j, x in navrhy.items()}, hlasy, clenovia=clenov,
                                                  uzavierka=zapis.id_uzavierky(tela[n]), ticho_dni=ticho_dni)]
    return von, caka


def odchody(sklad) -> list:
    """Pokyny na odchod, ktoré ešte neuviedla žiadna uzávierka, od najstaršieho."""
    uvedene = {z for t in sklad._tela_dozadu() for z in t["odchody"]}
    return [json.loads(r["pokyn"]) for r in sklad.db.riadky(
        "SELECT znacka, pokyn FROM siet_znacky WHERE pokyn IS NOT NULL ORDER BY uzavierka, znacka") if r["znacka"] not in uvedene]


# --- námietka ------------------------------------------------------------------------------------------------------------


def namietka(sklad, s, *, naposledy: bool = False):
    """Námietka proti súhrnu z poslednej uzávierky, alebo None. Najprv údaj, ktorý sa dá ukázať, inak celé pole. Kto nemá
    všetky zápisy, nenamieta: možno ich má výbor a on ešte nie. Až `naposledy`, pred ďalšou uzávierkou, povie, že mu ich
    nedal nikto. Inak by stačilo počítať so zápisom, ktorý výbor zatají."""
    cele = {"list": None, "dokaz": None, "udaj": None}
    try:
        moj = zopakuj(sklad, s)
    except ChybaSiete as e:
        return {"strom": "zapisy", **cele} if naposledy and e.dovod == "chyba" else None
    id = us.id_suhrnu(s)
    for strom in us.STROMY:
        if moj.suhrn[strom] == s[strom]:
            continue
        zoznam, moje = sklad.zoznam(id, strom) or [], set(us.listy(strom, moj.zoznamy[strom]))
        for udaj, list_ in zip(zoznam, us.listy(strom, zoznam)):
            if list_ not in moje and isinstance(udaj, list):
                return {"strom": strom, "list": list_, "dokaz": zapis.dokaz(us.listy(strom, zoznam), list_), "udaj": udaj}
    zle = next((k for k in us.OBSAH if moj.suhrn[k] != s[k]), None)
    return zle and {"strom": zle, **cele}


def posud(sklad, s, podpisy, n, *, kto=None, naposledy: bool = False) -> frozenset:
    """Kľúče členov výboru, ktorí falošný súhrn podpísali. Súhrn sa vtedy v ďalšej uzávierke zruší. Prázdna množina ho zruší bez
    viny: medzitým sa mazalo, alebo nikto nevydal, z čoho sa počítalo, a pravda sa zistiť nedá. ChybaSiete znamená, že námietka
    `n` neplatí, s dôvodom `chyba`, že sa ešte posúdiť nedá.

    kto         kód uzla, ktorý námietku podal. Bez viny smie súhrn zrušiť raz, kým sa naň nezabudne (`sklad.DRZI_SUHRNY`):
                inak by jediný uzol mazaním vlastných zápisov zastavil celý úsek
    naposledy   práve sa skladá uzávierka, čakať sa už nedá

    Posúdi ju každý, kto úsek drží, a centrála alebo rada, keď si ho vezme na kontrolu (`Sklad.navyse`). Úsek musí mať celý, teda
    po výmene, v ktorej sa so susedmi už nelíši."""
    try:
        moj = zopakuj(sklad, s)
    except ChybaSiete as e:
        if e.dovod == "chyba" and not naposledy:
            raise
        us.posud_namietku(n, s, podpisy, (), lambda strom, udaj: None)
        if kto and _uz_rusil(sklad, s, kto):
            raise ChybaSiete("opakovana", "Námietka toho istého uzla už nedávno zrušila súhrn, v ktorom sa pravda nedala zistiť.")
        return frozenset()

    def spravne(strom, udaj):
        if udaj is None:
            return moj.suhrn[strom]
        zoznam = moj.zoznamy[strom]
        return next((x for x, y in zip(us.listy(strom, zoznam), zoznam) if y[1] == udaj[1]), None)
    vinni = us.posud_namietku(n, s, podpisy, sklad.kluce_vyboru(s["usek"], s["uzavierka"] - 1) or (), spravne)
    # Tabuľku s riadkami po odídených mohol dať klamár, ktorý v nej skryl aj iné. Na vinu to nestačí.
    return frozenset() if any("zmazane" in t for t in _tabulky(sklad, (s["usek"], s["bity"]), s["uzavierka"] - 1)) else vinni


def _uz_rusil(sklad, s, kto) -> bool:
    """Namietal ten uzol nedávno proti inému súhrnu, ktorý sa potom zrušil bez vinníka?"""
    for r in sklad.db.riadky("SELECT s.suhrn, s.podpisy, z.zoznam FROM siet_suhrny s JOIN siet_zoznamy z ON z.id=s.id "
                             "WHERE z.strom='namietky' AND s.cesta IS NOT NULL AND s.uzavierka<%s", s["uzavierka"]):
        x, dalsia = json.loads(r["suhrn"]), sklad._uzavierka(json.loads(r["suhrn"])["uzavierka"] + 1)
        d = us.delenie(dalsia and json.loads(dalsia["telo"]))
        if (x["usek"] in d["zrusene"] and any(y["uzol"] == kto for y in json.loads(r["zoznam"]))
                and not {us.vinnik(p["kid"], x["predosla"]) for p in json.loads(r["podpisy"])} & set(d["vinnici"])):
            return True
    return False
