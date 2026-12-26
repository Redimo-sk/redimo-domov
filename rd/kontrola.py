"""Nočná samokontrola: `bin/domov over --samo`, raz za noc ju spustí časovač.

Človeka netrápi krátkym výpadkom. Povie len problém, ktorý našla dve noci po sebe, a každý povie raz. Keď problém
zmizne a neskôr sa vráti, je to nový problém. Agent, ktorý dom staval, končí tým, že mu človek odoberie prístup. Že je dom
odovzdaný, preto zistí a povie táto kontrola. Pred ňou dom uprace po výpadku prúdu: odomkne stroje a zmaže rozpísané zálohy.
Pred kontrolou odovzdania obnoví aj premenlivé údaje v doklade. Samotné overenie len číta.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import re
import time

from rd import aktualizacia as A
from rd import kroky as K
from rd import pristup, zaloha
from rd.kroky.k08_hlas import STRAZCA
from rd.odovzdanie import ODOVZDANY
from rd.stroj import ChybaPrikazu

STAV_SUBOR = "/var/lib/redimo-domov/kontrola.json"
DVE_NOCI = 20 * 3600             # časovač má náhodný posun, medzi dvoma nocami preto nie je presne deň
NAJVIAC = 3                      # viac viet naraz by nikto nečítal
NADPIS, NADPIS_ODOVZDANY = "Domácnosť potrebuje pozornosť", "Dom je váš"
NADPIS_ZDVIHNUTY = "Dom sa po výpadku rozbehol sám"
ID_UPOZORNENIA = "redimo_domov_kontrola_"


def nacitaj_stav() -> dict:
    """Problémy z minula: kľúč -> {"krok", "od", "povedane"}. Pokazený súbor znamená len to, že sa počíta odznova."""
    try:
        with open(STAV_SUBOR, encoding="utf-8") as f:
            data = json.load(f)["problemy"]
        return {str(p): {"krok": str(h["krok"]), "od": float(h["od"]), "povedane": h["povedane"] is True}
                for p, h in data.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def kluc_problemu(krok: str, co: str) -> str:
    """Ten istý problém má každý deň iné čísla, napríklad vek zálohy. Preto sa do kľúča nerátajú."""
    return f"{krok}: {re.sub(r'[0-9]+', '#', co)}"


def problemy(k, kroky: dict) -> tuple:
    """Čo dnes nie je v poriadku: kľúč -> (krok, zistenie), kroky, ktoré sa nedali posúdiť, a vety, ktoré treba pripomenúť, hoci
    porucha to nie je, napríklad odloženú zálohu.

    Krok, ktorý stojí na pokazenom kroku, sa neposudzuje. Človek má dostať príčinu, nie desať jej následkov.
    """
    najdene, zle, preskocene, priznane = {}, set(), set(), []
    for id_ in K.poradie(kroky):
        krok = kroky[id_]
        if set(krok.zavisi) & (zle | preskocene):
            preskocene.add(id_)
            continue
        try:
            if hasattr(krok, "obnov_doklad"):
                krok.obnov_doklad(k)
            zistenia = K.over_krok(_BezOpakovania(krok) if hasattr(krok, "vlastne") else krok, k)
        except Exception as e:       # beží to samo, o nečakanej chybe by sa inak nikto nedozvedel
            zistenia = [K.Zistenie(False, f"Krok {id_} sa nedá skontrolovať: {e}", f"Spustite bin/domov over {id_}.")]
        k.zistene[id_] = zistenia
        for z in zistenia:
            if not z.ok:
                zle.add(id_)
                najdene[kluc_problemu(id_, z.co)] = (id_, z)
            elif z.priznaj:
                priznane.append(z.co)
    return najdene, preskocene, priznane


class _BezOpakovania:
    """Záverečný krok kontroluje aj všetky ostatné. Tu už skontrolované sú, stačí jeho vlastná časť."""

    def __init__(self, krok):
        self.over = krok.vlastne


def _odovzdanie(kroky: dict, dnes: dict, preskocene: set):
    """Záverečný krok, keď mu už nič nebráni, inak None."""
    zaver = next((krok for krok in kroky.values() if krok.posledny), None)
    if zaver is None or zaver.id in preskocene or any(zaver.zdrzi(id_) for id_, _ in dnes.values()):
        return None
    return zaver


def _povedal_strazca(k) -> bool:
    """Strážca hlasu píše do telefónu už po štvrťhodine. O tej istej poruche brány modelov by človek dostal dve správy."""
    try:
        text = k.stroje["mozog"].spusti([STRAZCA, "stav"], over=False, cita=True).text
        return any(z["id"] == "brana" and z["povedane"] for z in json.loads(text)[1:])
    except (ChybaPrikazu, OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def _do_domu(k, teraz: float, dnes: dict, priznane: list) -> None:
    """Na otázku „čo je v neporiadku?“ dom povie aj to, čo kontrola našla po prvý raz. O bráne modelov hovorí strážca sám."""
    nalezy = [{"co": z.co, "rada": z.rada or ""} for _, z in dnes.values() if not z.strazi]
    vysledok = {"cas": int(teraz), "nalezy": nalezy + [{"co": co, "rada": ""} for co in priznane]}
    with contextlib.suppress(ChybaPrikazu, OSError, KeyError):
        k.stroje["mozog"].spusti([STRAZCA, "kontrola"], vstup=json.dumps(vysledok, ensure_ascii=False), over=False)


def text_upozornenia(nove: list) -> str:
    casti = [f"{z.co} Čo s tým: {z.rada or 'povedzte to agentovi.'}" for z in nove[:NAJVIAC]]
    if len(nove) > NAJVIAC:
        casti.append(f"Ostatné ({len(nove) - NAJVIAC}) vypíše príkaz bin/domov over.")
    return "\n\n".join(casti)


def _zdvihnute(k) -> None:
    """Jedna veta o tom, že stroj po prerušenej zálohe zdvihol dom sám. Keď sa nedoručí, počká na ďalšiu noc."""
    h = k.stroje["hostitel"]
    with contextlib.suppress(ChybaPrikazu, OSError, KeyError, TypeError):
        z = zaloha.nacitaj_stav(h).get("zdvihnute")
        if not z:
            return
        c, stroje = time.localtime(z["cas"]), z["stroje"]
        co, ho = (f"stroj {stroje[0]} ostal zamknutý", "ho") if len(stroje) == 1 else (
            f"stroje {' a '.join(stroje)} ostali zamknuté", "ich")
        text = (f"Počítač sa vypol uprostred zálohy a {co}, {c.tm_mday}. {c.tm_mon}. o {c.tm_hour}:{c.tm_min:02d} {ho} dom sám "
                "odomkol a zapol, nemusíte robiť nič.")
        if _povedz(k, NADPIS_ZDVIHNUTY, ["zdvihnute", str(z["cas"])], text):
            zaloha.zapis_stav(h, zdvihnute=None)


def nocna(k, kroky: dict, *, cas=time.time) -> A.Vysledok:
    """Jedna nočná kontrola. Kód 0 = všetko v poriadku, 1 = niečo treba pozrieť."""
    try:
        with A.jediny_beh():                    # počas aktualizácie by sa dom zdal pokazený
            pristup.uprac(k.stroje["hostitel"])      # na kľúč, ktorý zmizol a vráti sa, sa treba pýtať znova
            zaloha.zdvihni_potichu(k)
            zaloha.uprac_rozpisane(k, cas())
            _zdvihnute(k)
            return _nocna(k, kroky, cas())
    except A.PraveBezi:
        return A.Vysledok(0, "Práve beží aktualizácia, kontrola bude zajtra v noci.", {"nove": []})


def _nocna(k, kroky: dict, teraz: float) -> A.Vysledok:
    stare = nacitaj_stav()
    dnes, preskocene, priznane = problemy(k, kroky)
    stav = {p: h for p, h in stare.items() if h["krok"] in preskocene}
    stav.update({p: stare.get(p) or {"krok": id_, "od": teraz, "povedane": False} for p, (id_, _) in dnes.items()})
    nove = [p for p in dnes if not stav[p]["povedane"] and teraz - stav[p]["od"] >= DVE_NOCI]
    if any(dnes[p][1].strazi for p in nove) and _povedal_strazca(k):
        nove = [p for p in nove if not dnes[p][1].strazi]
    if nove and _povedz(k, NADPIS, nove, text_upozornenia([dnes[p][1] for p in nove])):
        stav.update({p: {**stav[p], "povedane": True} for p in nove})
    A._zapis_json(STAV_SUBOR, {"cas": teraz, "problemy": stav})
    _do_domu(k, teraz, dnes, priznane)
    # Raz: naposledy krok spúšťal agent, vtedy hotový nebol. Od tohto zápisu už hotový je, aj pre aktualizácie.
    zaver = _odovzdanie(kroky, dnes, preskocene)
    if zaver and not K.zaznam(k, zaver.id).get("ok") and _povedz(k, NADPIS_ODOVZDANY, [zaver.id], ODOVZDANY):
        K.zapis_stav(k.nastavenie.get("stav_subor", K.STAV_SUBOR), zaver.id, k.zistene[zaver.id])
    vety = [z.co for _, z in dnes.values()] or ["Všetko ostatné je v poriadku." if priznane else "Všetko je v poriadku."]
    return A.Vysledok(1 if dnes else 0, "\n".join(vety + priznane), {"nove": [dnes[p][1].co for p in nove]})


def _povedz(k, nadpis: str, kluce: list, text: str) -> bool:
    """Každá správa má vlastné označenie, aby neprepísala staršiu, ktorú človek ešte nečítal."""
    id_ = ID_UPOZORNENIA + hashlib.sha256("\n".join(kluce).encode("utf-8")).hexdigest()[:8]
    out = A._program(k, A.UPOZORNENIE, "--nadpis", nadpis, "--id", id_, vstup=text)
    return out is not None and out.kod == 0
