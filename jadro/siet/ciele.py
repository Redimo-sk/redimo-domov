"""Čo zlepšiť ako prvé: z toho, čo domy trápi, vyjde najviac päť cieľov, práca na nich a dôkaz, že riešenie pomohlo
(docs/SIET.md, Čo zlepšiť ako prvé).

Dom posiela zápis `trapenie` len s pevnými poľami. Úsek z nich spočíta riadky do svojho denného súhrnu, súčet všetkých úsekov
je stav siete. Počíta sa v celých číslach, aby každému vyšlo to isté. Prvá časť sú čisté funkcie, druhá číta sklad uzla.

  riadky, zloz                      čo trápi domy úseku a spolu celú sieť
  navrh, sedi, splnene              ciele obdobia, ich kontrola vlastnými údajmi a čo je už hotové
  drzia, vyber                      kto na čom pracuje a čo si má uzol vziať
  porovnaj                          pomohlo riešenie, alebo uškodilo? Vždy oproti domom, ktoré ho neskúšali
  stav, platne, praca, moj_ciel     to isté zo skladu
  ucinok, uskodilo_vydanie          meranie jedného riešenia a novej hlavnej verzie

Cieľ hovorí len to, na čom sa oplatí pracovať. Nikde nespustí kód a nič neprijme, preto najhoršie, čo falošné uzly
dosiahnu, je zbytočná práca.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from statistics import median_low

from . import hodnotenie as ho
from . import lievik as li
from . import useky as us
from . import zapis
from .zapis import ChybaSiete

PLATI = 14                          # uzávierok platí posledné hlásenie domu
OBDOBIE = 28                        # uzávierok, potom sa ciele určia znova
MESIACOV_NA_PLNO = 12               # kým dom nie je v sieti rok, váži menej
MLADY_MESIACOV = 3
MLADI_DELITEL = 4                   # mladé domy spolu najviac štvrtina váhy starších
MLADI_NAJMENEJ = ho.ZACIATOK_D      # alebo jeden bežný dom
DOMOV_NAJMENEJ = 5                  # čo hlási menej domov, sa nezverejní ani nestane cieľom
PODIEL_NAJMENEJ = 200               # 2 % v desaťtisícinách
DOLEZITY_OD = 1000                  # 10 % domov
PRACA_TRVA = 14                     # uzávierok, potom sa cieľ sám uvoľní
PRACA_PAUZA = 14                    # a ten istý uzol si ho smie vziať až po ďalších
MIEST, MIEST_DOLEZITY = 1, 3
SKUSALO_NAJMENEJ = 20               # menej domov nič nedokáže
STUPLO_NAVYSE = 150                 # o toľko viac domov, než je bežné, sa už nedá vysvetliť náhodou
SPOLU = ("spolu", "dom")            # riadok so všetkými domami, ktoré merajú


# --- váha a súčty -------------------------------------------------------------------------------------------------


def vaha(riadok: dict, den: str, vek_siete: int) -> tuple:
    """(váha domu, či je mladý) z riadka tabuľky hodnotenia: dôveryhodnosť krát čas v sieti. Prispievať netreba, bežný dom
    ničím iným nežije. Bez hlasu je váha nula. Kto nechce byť hodnotený, váži ako úplne nový."""
    if not riadok["vaha"] or not riadok["od"]:
        return 0, False
    if not any(riadok["zlozky"]):
        return ho.ZACIATOK_D * ho.NAJMENEJ_PROMILE // 1000, True
    m = ho.mesiacov(riadok["od"], den)
    promile = max(ho.NAJMENEJ_PROMILE, 1000 * min(m, MESIACOV_NA_PLNO) // MESIACOV_NA_PLNO)
    return riadok["zlozky"][0] * promile // 1000, m < min(MLADY_MESIACOV, vek_siete)


def posledne(zapisy, n: int) -> dict:
    """{uzol: telo} posledných platných hlásení pri uzávierke `n`. Uzol s dvoma zápismi pod jedným číslom sa neráta."""
    moje = [(h, t) for h, t in zapisy if h["druh"] == "trapenie" and t is not None and n - PLATI < h["uzavierka"][0] <= n]
    kolko = Counter((h["uzol"], h["cislo"]) for h, _ in moje)
    zle = {uzol for (uzol, _), k in kolko.items() if k > 1}
    return {h["uzol"]: t for h, t in sorted(moje, key=lambda z: z[0]["cislo"]) if h["uzol"] not in zle}


def _polozky(telo: dict) -> dict:
    return {(x["druh"], x["modul"]): x["pasmo"] for x in telo["polozky"]}


def riadky(zapisy, uzly: dict, den: str, n: int, vek_siete: int) -> list:
    """Zoznam `trapenia` do súhrnu úseku: [druh, modul, domov, váhy starších podľa pásma, váhy mladých podľa pásma]. `uzly`
    sú riadky tabuľky hodnotenia. Vec, ktorú hlási menej než päť domov, v ňom nie je."""
    sucty = defaultdict(lambda: [0, [0] * 4, [0] * 4])
    for uzol, telo in posledne(zapisy, n).items():
        v, mlady = vaha(uzly[uzol], den, vek_siete) if uzol in uzly else (0, False)
        for vec, pasmo in {SPOLU: 1, **_polozky(telo)}.items() if v else ():
            sucty[vec][0] += 1
            sucty[vec][1 + mlady][pasmo - 1] += v
    return sorted([*vec, *x] for vec, x in sucty.items() if x[0] >= DOMOV_NAJMENEJ)


@dataclass(frozen=True)
class Vec:
    druh: str
    modul: str
    domov: int
    podiel: int             # domov, ktoré trápi, v desaťtisícinách váhy všetkých, čo merajú
    pasmo: int              # ako často, prostredný z nich


@dataclass(frozen=True)
class Stav:
    domov: int              # koľko domov meria
    veci: tuple             # od najhoršej


def _s_mladymi(starsi, mladi) -> list:
    """Váhy podľa pásma, mladé domy spolu najviac so štvrtinou váhy starších. Sto domov založených včera nepreváži nič."""
    spolu, strop = sum(mladi), max(sum(starsi) // MLADI_DELITEL, MLADI_NAJMENEJ)
    return [a + (b * strop // spolu if spolu > strop else b) for a, b in zip(starsi, mladi)]


def zloz(zoznamy) -> Stav:
    """Stav siete zo zoznamov `trapenia` jej úsekov. Úsek je náhodná vzorka domov, preto aj niekoľko z nich povie pravdu."""
    sucty = defaultdict(lambda: [0, [0] * 4, [0] * 4])
    for druh, modul, domov, starsi, mladi in (r for zoznam in zoznamy for r in zoznam):
        x = sucty[druh, modul]
        x[:] = x[0] + domov, [a + b for a, b in zip(x[1], starsi)], [a + b for a, b in zip(x[2], mladi)]
    domov, *vahy = sucty.pop(SPOLU, (0, [0], [0]))
    vsetkych, veci = sum(_s_mladymi(*vahy)), []
    for (druh, modul), (kolko, *vahy) in sucty.items():
        pasma = _s_mladymi(*vahy)
        if vsetkych and sum(pasma):
            # Prostredné pásmo: kto si počet nafúkne na najvyšší, posunie ho len o svoju váhu.
            pasmo = next(i for i in range(1, 5) if 2 * sum(pasma[:i]) >= sum(pasma))
            veci.append(Vec(druh, modul, kolko, min(li.CELOK, li.CELOK * sum(pasma) // vsetkych), pasmo))
    return Stav(domov, tuple(sorted(veci, key=lambda v: (-v.podiel * v.pasmo, v.druh, v.modul))))


# --- ciele -----------------------------------------------------------------------------------------------------------


def navrh(s: Stav):
    """Polia zápisu `ciele`, alebo None, keď nie je z čoho. Prvé je to, čo trápi najviac domov najčastejšie. Cieľ je splnený,
    keď trápi už len polovicu toho, čo dnes."""
    vybrane = [v for v in s.veci if v.domov >= DOMOV_NAJMENEJ and v.podiel >= PODIEL_NAJMENEJ][:zapis.MAX_CIELOV]
    if not vybrane or s.domov < DOMOV_NAJMENEJ:
        return None
    return {"meralo": s.domov, "ciele": [
        {"druh": v.druh, "modul": v.modul, "podiel": v.podiel, "pasmo": v.pasmo, "splnene": v.podiel // 2,
         "dolezity": v.podiel >= DOLEZITY_OD} for v in vybrane]}


def _vec(c: dict) -> tuple:
    return c["druh"], c["modul"]


def sedi(telo: dict, s: Stav) -> bool:
    """Súhlasí cudzí návrh s tým, čo vidím sám? Člen rady, ktorý drží len svoj úsek, má vzorku, preto stačí polovica až
    dvojnásobok. Moja prvá vec v návrhu nesmie chýbať. Splnený smie byť cieľ až pri polovici toho, čo som nameral ja: nafúknutý
    návrh by inak označil za hotové to, čo domy ešte trápi."""
    moj, podiely = navrh(s), {(v.druh, v.modul): v.podiel for v in s.veci}
    return (moj is not None and _vec(moj["ciele"][0]) in map(_vec, telo["ciele"])
            and all(x["podiel"] <= 2 * podiely.get(_vec(x), 0) <= 4 * x["podiel"]
                    and x["splnene"] <= min(x["podiel"], podiely[_vec(x)]) // 2
                    and x["dolezity"] == (x["podiel"] >= DOLEZITY_OD) for x in telo["ciele"]))


def splnene(telo: dict, s: Stav) -> set:
    """Ktoré ciele sú splnené. Keď meria menej než polovica pôvodných domov, nedá sa povedať nič: ticho nie je zlepšenie."""
    podiely = {(v.druh, v.modul): v.podiel for v in s.veci}
    return {_vec(c) for c in telo["ciele"] if 2 * s.domov >= telo["meralo"] and podiely.get(_vec(c), 0) <= c["splnene"]}


# --- kto na čom pracuje -------------------------------------------------------------------------------------------------


def _zaciatok(zapisy, vec, n: int, koniec) -> int | None:
    """Uzávierka, od ktorej uzol na veci pracuje, alebo None. Predĺžiť si prácu novým zápisom nejde: ten istý cieľ sa dá vziať
    znova až po prestávke, aby ho nikto nedržal navždy."""
    od = None
    for h, t in zapisy:
        u = h["uzavierka"][0]
        if t["stav"] == "beriem" and _vec(t) == vec and u <= n and (od is None or u - od >= PRACA_TRVA + PRACA_PAUZA):
            od = u
    h, t = zapisy[-1]                       # naraz len jeden cieľ, platí posledný zápis
    return od if od is not None and t["stav"] == "beriem" and _vec(t) == vec and n < koniec(od) else None


def drzia(ciele, zapisy, n: int, majak: str, *, mladi=frozenset(), miest=None, koniec=lambda od: od + PRACA_TRVA) -> dict:
    """{(druh, modul): uzly, ktoré na cieli pracujú} pri uzávierke `n`. Na dôležitom najviac tri, inak jeden. Prednosť má, kto
    prišiel skôr, v ten istý deň rozhodne los. Mladý uzol dostane len miesto, o ktoré nestojí nikto starší.

    zapisy  (hlavička, telo) zápisov `praca`; miest a koniec len pre sieť s viacerými úsekmi, pozri `praca`"""
    podla, von = defaultdict(list), {}
    for h, t in sorted(zapisy, key=lambda z: z[0]["cislo"]):
        podla[h["uzol"]].append((h, t))
    for c in ciele:
        vec = _vec(c)
        kto = {u: od for u, z in podla.items() if (od := _zaciatok(z, vec, n, koniec)) is not None}
        poradie = sorted(kto, key=lambda u: (u in mladi, kto[u], us.cislo_losu(majak, "praca " + " ".join(vec), u)))
        von[vec] = tuple(poradie[:miest(c) if miest else MIEST_DOLEZITY if c["dolezity"] else MIEST])
    return von


def vyber(uzol: str, ciele, drzi: dict, hotove=frozenset(), *, miest=None):
    """Cieľ, ktorý si má uzol vziať, alebo None. Najprv dôležité; medzi rovnakými vyberá los, aby všetci nezačali prvým."""
    if any(uzol in kto for kto in drzi.values()):
        return None
    volne = [c for c in ciele if _vec(c) not in hotove and len(drzi.get(_vec(c), ())) < (
        miest(c) if miest else MIEST_DOLEZITY if c["dolezity"] else MIEST)]
    return min(volne, key=lambda c: (not c["dolezity"], us.cislo_losu(uzol, "ciel", list(_vec(c)))), default=None)


# --- pomohlo to? ------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Ucinok:
    vysledok: str           # pomohlo, nepomohlo, uskodilo, caka
    skusalo: int            # domov, ktoré vec trápila a riešenie skúšali
    ohlasy: tuple = ()      # pre `lievik.skore`, keď tú istú vec rieši viac riešení


def _viac(skusali, ostatni, navyse: int = 0) -> bool:
    """Je podiel u tých, čo skúšali, preukázateľne väčší než u ostatných? Porovnáva sa najmenší možný s najväčším možným."""
    return bool(ostatni) and li._podiel(skusali) > li.CELOK - li._podiel((v, not ano) for v, ano in ostatni) + navyse


def _strana(domy: list, vahy: dict) -> dict:
    """{uzol: váha} jednej strany porovnania. Mladé domy v nej spolu nevážia viac než v stave siete."""
    starsi, mladi = ([vahy[u][0] if vahy[u][1] == mlady else 0 for u in domy] for mlady in (False, True))
    return dict(zip(domy, _s_mladymi(starsi, mladi)))


def _malo(strany) -> bool:
    """Treba dosť domov aj dosť váhy: dvadsať bežných domov stačí, dvadsať včera založených nie."""
    return any(len(x) < SKUSALO_NAJMENEJ or sum(x.values()) < SKUSALO_NAJMENEJ * ho.ZACIATOK_D for x in strany)


def porovnaj(pred: dict, po: dict, skusali, vahy: dict, ciel=None) -> Ucinok:
    """`pred` a `po` sú {uzol: {(druh, modul): pásmo}}, `vahy` {uzol: (váha, či je mladý)}. Trápenie časom klesá aj samo, preto
    sa porovnáva s domami, ktoré trápilo tiež a riešenie neskúšali. Bez `ciel` sa len zisťuje, či niečo nestúplo."""
    domy = sorted(u for u in pred.keys() & po.keys() if u in vahy and vahy[u][0])
    skupiny = [_strana([u for u in domy if (u in skusali) == ano], vahy) for ano in (True, False)]
    if _malo(skupiny):
        return Ucinok("caka", len(skupiny[0]))

    def horsie(u, vec):
        return po[u].get(vec, 0) > pred[u].get(vec, 0)

    def podiely(co, kde=skupiny):
        return [[(v, co(u)) for u, v in x.items()] for x in kde]
    zhorsilo, veci = {u: any(horsie(u, vec) for vec in po[u]) for u in domy}, {vec for u in skupiny[0] for vec in po[u]}
    if _viac(*podiely(zhorsilo.get), STUPLO_NAVYSE) or any(
            _viac(*podiely(lambda u, vec=vec: horsie(u, vec)), STUPLO_NAVYSE) for vec in veci):
        return Ucinok("uskodilo", len(skupiny[0]))
    if ciel is None:
        return Ucinok("nepomohlo", len(skupiny[0]))
    trpeli = [_strana([u for u in x if ciel in pred[u]], vahy) for x in skupiny]
    if _malo(trpeli):
        return Ucinok("caka", len(trpeli[0]))
    kleslo = {u: po[u].get(ciel, 0) < pred[u][ciel] for x in trpeli for u in x}
    ohlasy = tuple(li.Ohlas(u, v, kleslo[u] and not zhorsilo[u], li.PRAX_DNI) for u, v in trpeli[0].items())
    return Ucinok("pomohlo" if _viac(*podiely(kleslo.get, trpeli)) else "nepomohlo", len(trpeli[0]), ohlasy)


# --- zo skladu ----------------------------------------------------------------------------------------------------------------


def _zapisy(sklad, od: int, *druhy) -> list:
    """[(hlavička, telo)] vlastného úseku od uzávierky `od`."""
    znaky = ",".join(["%s"] * len(druhy))
    return [(json.loads(r["hlavicka"]), json.loads(r["telo"])) for r in sklad.db.riadky(
        f"SELECT z.hlavicka, t.telo FROM siet_zapisy z JOIN siet_tela t ON t.id=z.id WHERE z.druh IN ({znaky}) "
        "AND z.stav='platny' AND z.uzavierka>=%s ORDER BY z.uzavierka, z.uzol, z.cislo, z.id", *druhy, od)]


def _uzly(sklad) -> dict:
    """Riadky tabuľky hodnotenia. Kto ju nemá, pozná o domoch aspoň to, odkedy v sieti sú."""
    uzly = {}
    for c, usek in sklad.predosle((0, 0)) if sklad.deleny() else [(sklad.posledna()["cislo"], None)]:
        uzly.update((sklad.zoznam(sklad._id_zoznamov(c, usek) or "", "tabulka") or {}).get("uzly", {}))
    for uzol in sklad.uzly():
        if uzol not in uzly and uzol != sklad.centrala():
            prvy = min((p for r in sklad._preukazy(uzol) if (p := json.loads(r["preukaz"]))["hlas"]),
                       key=lambda p: p["seria"], default=None)
            od = prvy and sklad._uzavierka(max(1, prvy["od_uzavierky"]))
            uzly[uzol] = {"vaha": int(prvy is not None), "od": od and od["den"], "zlozky": [ho.ZACIATOK_D, 1, 0, 0]}
    return uzly


def _vahy(sklad) -> dict:
    """{uzol: (váha, či je mladý)} pri poslednej uzávierke."""
    den, prva = sklad.posledna()["den"], sklad._uzavierka(1)
    return {u: vaha(r, den, ho.mesiacov(prva["den"], den)) for u, r in _uzly(sklad).items()} if prva else {}


def stav(sklad) -> Stav:
    """Čo dnes domy trápi. V sieti s viacerými úsekmi sa spočítajú podpísané zoznamy tých, ktoré tu sú: centrála má všetky,
    člen rady svoj a tie, ktoré kontroluje."""
    p = sklad.posledna()
    if not p["cislo"]:
        return zloz([])
    if not sklad.delenie()["bity"]:
        vek = ho.mesiacov(sklad._uzavierka(1)["den"], p["den"])
        return zloz([riadky(_zapisy(sklad, p["cislo"] - PLATI + 1, "trapenie"), _uzly(sklad), p["den"], p["cislo"], vek)])
    ids = [sklad._id_zoznamov(*x) for x in sklad.predosle((0, 0))]
    return zloz(z for i in ids if i and (z := sklad.zoznam(i, "trapenia")))


def platne(sklad):
    """(uzávierka, od ktorej platia, telo) cieľov, na ktorých sa pracuje, alebo None. Určí ich zápis centrály, v jej tichu
    zápis ktoréhokoľvek uzla, ktorý prijala rada. Platia, kým nevyjdú ďalšie, najviac dve obdobia."""
    od = max(1, sklad.posledna()["cislo"] - 2 * OBDOBIE)
    ciele, navrhy, plati = {}, {}, {}
    for h, t in _zapisy(sklad, od, "ciele", "navrh"):
        if h["druh"] == "ciele":
            ciele[zapis.id_zapisu(h)] = t
            if h["uzol"] == sklad.centrala(h["uzavierka"][0]):
                plati[zapis.id_zapisu(h)] = h["uzavierka"][0]
        elif t["vec"] == "ciele":
            navrhy[zapis.id_zapisu(h)] = t["odtlacok"]
    vysledky = {}
    for t in sklad._tela_dozadu():
        if t["cislo"] < od:
            break
        for x in t["hlasovania"]:
            vysledky.setdefault(x["navrh"], (x["vysledok"], t["cislo"]))        # neskoršie rozhodnutie centrály má prednosť
    for i, vec in navrhy.items():
        if vysledky.get(i, ("",))[0] == "prijate":
            plati[vec] = max(plati.get(vec, 0), vysledky[i][1])
    if not (mozne := plati.keys() & ciele.keys()):
        return None
    posledny = max(mozne, key=lambda i: (plati[i], i))
    return plati[posledny], ciele[posledny]


def _miesta(sklad, od: int):
    """(koľko miest na cieli má môj úsek, dokedy práca trvá). Jediný úsek má všetky. Keď ich je viac, zápisy z iných nevidno,
    preto každé miesto patrí na štrnásť uzávierok jednému vylosovanému úseku a potom ďalšiemu."""
    b = sklad.delenie()["bity"]
    if not b:
        return None, lambda u: u + PRACA_TRVA
    kolo = (sklad.posledna()["cislo"] - od) // PRACA_TRVA
    majak, moje = sklad._uzavierka(od + kolo * PRACA_TRVA)["id"], {x for kde in sklad.drzane() for x in us.nastupcovia(*kde, b)}

    def miest(c):
        return sum(us.los(majak, f"praca {c['druh']} {c['modul']} {k}", range(1 << b))[0] in moje
                   for k in range(MIEST_DOLEZITY if c["dolezity"] else MIEST))
    return miest, lambda u: od + ((u - od) // PRACA_TRVA + 1) * PRACA_TRVA


def praca(sklad) -> dict:
    """{(druh, modul): uzly, ktoré na cieli pracujú}. Je to oznam, nie zámok: riešenie smie poslať ktokoľvek."""
    if (p := platne(sklad)) is None:
        return {}
    n, (miest, koniec) = sklad.posledna(), _miesta(sklad, p[0])
    return drzia(p[1]["ciele"], _zapisy(sklad, n["cislo"] - 2 * (PRACA_TRVA + PRACA_PAUZA), "praca"), n["cislo"], n["id"],
                 mladi={u for u, (_, mlady) in _vahy(sklad).items() if mlady}, miest=miest, koniec=koniec)


def moj_ciel(sklad, uzol: str):
    """Čo si má uzol vziať, alebo None: už pracuje, všetko je obsadené, alebo splnené."""
    if (p := platne(sklad)) is None:
        return None
    return vyber(uzol, p[1]["ciele"], praca(sklad), splnene(p[1], stav(sklad)), miest=_miesta(sklad, p[0])[0])


def _hlasenia(sklad, od: int) -> dict:
    """{uzol: [(uzávierka, verzia, {vec: pásmo})]} od najstaršieho."""
    von = defaultdict(list)
    for h, t in _zapisy(sklad, od, "trapenie"):
        von[h["uzol"]].append((h["uzavierka"][0], t["verzia"], _polozky(t)))
    return von


def _posledne_kde(hlasenia, podmienka):
    return next((x for n, verzia, x in reversed(hlasenia) if podmienka(n, verzia)), None)


def _hotove(sklad) -> dict:
    """{(uzol, odtlačok balíka): (hlavička, vec)} zo zápisov `hotovo`. Platí prvý, neskorší s inou vecou sa odmietne: kto už
    vidí výsledky, vybral by si to, čo kleslo samo. Čo uzol zapísal po zmazanej práci, neplatí tiež, prvý mohol byť v nej."""
    zmazane = {r["uzol"]: r["n"] for r in sklad.db.riadky(
        "SELECT uzol, MIN(cislo) AS n FROM siet_zapisy WHERE druh='praca' AND stav='platny' AND telo_stav='zmazane' GROUP BY uzol")}
    von = {}
    for h, t in _zapisy(sklad, 0, "praca"):
        if t["stav"] == "hotovo" and h["cislo"] <= zmazane.get(h["uzol"], h["cislo"]):
            von.setdefault((h["uzol"], t["odtlacok"]), (h, _vec(t)))
    return von


def rieseny_ciel(sklad, riesenie: str) -> tuple:
    """(hlavička, telo, vec) riešenia. Vec povie autorov prvý zápis `praca` so stavom `hotovo`; bez neho sa nevie, čo merať."""
    z = next(iter(sklad.daj([riesenie])), None)
    if z is None or z[1] is None or z[0]["druh"] != "riesenie":
        raise ChybaSiete("nenajdene", "Také riešenie v sieti nie je, alebo jeho text už niekto zmazal.")
    return *z, _hotove(sklad).get((z[0]["uzol"], z[1]["odtlacok"]), (None, None))[1]


def ucinok(sklad, riesenie: str) -> Ucinok:
    """Pomohlo riešenie v domoch, ktorým ho na skúšku pridelil los? Dom sa porovnáva sám so sebou: posledné hlásenie pred
    nasadením a najnovšie, ktoré je celé po ňom. Kto po skúške stíchol, ráta sa ako ten, komu nepomohlo."""
    h, t, vec = rieseny_ciel(sklad, riesenie)
    if vec is None:
        raise ChybaSiete("ciel", "Autor neuviedol, ktorý cieľ riešenie plní. Nech pošle zápis práca so stavom hotovo.")
    n, skusane = sklad.posledna()["cislo"], {}
    for (_, odtlacok), (hp, ina) in _hotove(sklad).items():
        if ina == vec:
            skusane.setdefault(odtlacok, hp["uzavierka"][1] or "")
    nasadili = {}
    for hn, tn in _zapisy(sklad, 0, "nasadenie"):
        if tn["odtlacok"] == t["odtlacok"] and hn["uzol"] != h["uzol"] and li.pridel(hn["uzol"], skusane) == t["odtlacok"]:
            nasadili.setdefault(hn["uzol"], hn["uzavierka"][0])
    if not nasadili:
        return Ucinok("caka", 0)
    bezne, pred, po = median_low(nasadili.values()), {}, {}
    for uzol, x in _hlasenia(sklad, min(nasadili.values()) - PLATI).items():
        k = nasadili.get(uzol, bezne)
        a = _posledne_kde(x, lambda i, _: k - PLATI < i <= k)
        b = _posledne_kde(x, lambda i, _: i >= k + li.PRAX_DNI)
        if b is None and uzol in nasadili and n >= k + li.PRAX_DNI + PLATI:
            b = a
        if a is not None and b is not None and uzol != h["uzol"]:
            pred[uzol], po[uzol] = a, b
    return porovnaj(pred, po, nasadili, _vahy(sklad), vec)


def uskodilo_vydanie(sklad, vydane, domy) -> bool:
    """Stúplo trápenie v domoch, ktoré už novú hlavnú verziu majú, oproti ostatným? `vydane` je (hlavička, telo) vydania.
    Stav pred je posledné hlásenie, kým dom novú verziu prvý raz ohlásil. Čo hlási po prechode na ďalšiu, skorší stav nie je."""
    (h, t), k = vydane, vydane[0]["uzavierka"][0]
    maju = {hn["uzol"] for hn, tn in _zapisy(sklad, k, "nasadenie") if tn["odtlacok"] == t["odtlacok"] and tn["podarilo"]}
    pred, po = {}, {}
    for uzol, x in _hlasenia(sklad, k - PLATI).items():
        nova = uzol in maju
        prve = next((i for i, verzia, _ in x if verzia == t["verzia"]), 0)
        a = _posledne_kde(x, lambda i, verzia: i < prve if nova else verzia != t["verzia"] and i <= k)
        b = _posledne_kde(x, lambda i, verzia: (verzia == t["verzia"]) == nova and i > k)
        if uzol in domy and a is not None and b is not None:
            pred[uzol], po[uzol] = a, b
    return porovnaj(pred, po, maju, _vahy(sklad)).vysledok == "uskodilo"
