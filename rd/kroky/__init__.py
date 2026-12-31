"""Kroky inštalácie Redima Domov: objavovanie modulov, stav, spúšťanie a skúška nasucho."""
from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from rd.odovzdanie import DOKLAD_HTML
from rd.stroj import ZAMOK_KROKU_FD, ChybaPrikazu, LenCitanie, Nasucho

ZAMOK_KROKU = "/run/redimo-domov/krok.lock"
STAV_SUBOR = "/var/lib/redimo-domov/instalacia.json"
CLOVEK, INTERNET = "clovek", "internet"        # na čo zlé zistenie čaká; bez toho ho má opraviť krok alebo agent
UDRZBA = "/run/redimo-domov-udrzba"            # na stroji mozog: dokedy sa na dome pracuje, číta to kardea_strazca.py
PRACUJE, DOZNIEVA = 3 * 3600, 900              # sekundy: strop na krok a čas na nábeh služieb po ňom


@dataclass(frozen=True)
class Zistenie:
    ok: bool
    co: str                        # čo sa overilo, vetou pre človeka
    rada: str = ""                 # čo urobiť, keď ok je False
    caka: str = ""                 # CLOVEK alebo INTERNET, má zmysel, len keď ok je False
    priznaj: bool = False          # je to v poriadku, ale každá kontrola to má pripomenúť, napríklad odloženú zálohu
    strazi: bool = False           # píše o tom aj strážca hlasu; čo už povedal on, nočná kontrola nezopakuje


@dataclass
class Kontext:
    stroje: dict                   # "hostitel", "ha", "mozog", "agenti"
    nastavenie: dict               # voľby inštalácie (veľkosti, adresy, úložisko)
    profil: object | None          # profil domácnosti z rd/profil.py
    zapis: object                  # funkcia na priebežné hlásenie
    zistene: dict = field(default_factory=dict)    # krok -> čo o ňom tá istá kontrola už vie; odovzdanie to nezisťuje znova
    zdroje: dict = field(default_factory=dict)    # pevné označenia kontrol pre tú istú správu o závislostiach


def pozri_zaznam(stroj: str, *jednotky: str) -> str:
    """Rada, kde hľadať príčinu. Bez mena stroja by ju človek aj agent hľadali na počítači s Proxmoxom, kde nie je."""
    return f"na stroji {stroj} pozrite " + " a ".join(f"journalctl -u {j}" for j in jednotky)


class Krok:
    id: str = ""                   # "00-pripravenost"
    nazov: str = ""
    zavisi: tuple = ()
    posledny: bool = False         # ide až po všetkých ostatných, aj po tých s vyšším číslom
    clovek: str = ""               # prehľad, čo v kroku robí človek; či naňho naozaj čaká, hovorí Zistenie.caka

    def potrebuje(self, k: Kontext) -> tuple:
        """Na ktorých krokoch krok práve teraz stojí, pri spustení aj pri kontrole. Len číta; poradie určuje vždy `zavisi`."""
        return self.zavisi

    def over(self, k: Kontext) -> list[Zistenie]:
        """Len číta; krok je hotový, keď všetky zistenia sú ok."""
        raise NotImplementedError

    def sprav(self, k: Kontext) -> None:
        """Opakovateľná akcia kroku."""
        raise NotImplementedError


class ChybaKrokov(Exception):
    """Chybná definícia krokov: duplicitné id, neznáma závislosť alebo cyklus."""


class NesplneneZavislosti(Exception):
    """Pri čakaní oznám len zdroj a poradie neúspešnej kontroly. Text zo stroja nepatrí do logu."""


_ZDROJE = {
    "mozog": "chýba stroj mozog", "poistky": "poistky citlivých zariadení", "povely": "slovenské povely",
    "rozhovor": "nastavenie rozhovoru", "ponuka": "kontrola nových zariadení",
    # Len pre výslovný výsledok živej skúšky z overenej verzie. Samotný dohľad ho nevydáva.
    "ziva_rec": "živá skúška reči",
    "dohlad": "stav dohľadu nad hlasom", "casovac": "služba alebo časovač dohľadu",
    "clovek": "čaká sa na človeka", "internet": "chýba internet", "prazdne": "chýba výsledok kontroly",
    "kontrola": "neúspešná kontrola", "bez_odpovede": "prázdny alebo nečitateľný výsledok kontroly",
    "profil": "načítanie profilu", "spojenie": "spojenie s Home Assistantom",
    "asistent": "nastavenie hlasovej asistentky", "izby": "priradenie miestností",
    "textova_otazka": "odpoveď na slovenskú textovú otázku",
    "nerozpoznany": "kontrola bez známeho označenia",
}


def _priciny(kroky, zistenia, zdroje, chyba):
    """Príčiny na konci každej nedokončenej vetvy. Použi len výsledky z tohto volania _staci."""
    videne = set()

    def prejdi(kluc):
        if kluc in videne:
            return
        videne.add(kluc)
        vysledky = zistenia.get(kluc, [])
        if not vysledky:
            blok = [k for k in kroky[kluc].zavisi if k in zistenia
                    and not (_vsetky_ok(zistenia[k]) or len_internet(zistenia[k]))]
            if blok:
                for k in blok:
                    yield from prejdi(k)
            else:
                yield kluc, 0, "prazdne"
            return
        mena = zdroje.get(kluc, ())
        for i, z in enumerate(vysledky, 1):
            if z.ok:
                continue
            zdroj = mena[i - 1] if len(mena) == len(vysledky) else "kontrola"
            if z.caka in (CLOVEK, INTERNET):
                zdroj = z.caka
            yield kluc, i, zdroj if isinstance(zdroj, str) and zdroj in _ZDROJE else "kontrola"

    return list(prejdi(chyba))


def _prekazka(krok_id, zav, priciny):
    vety = [f"{krok} č. {i} – {_ZDROJE[kod]}" if i else f"{krok} – {_ZDROJE[kod]}" for krok, i, kod in priciny]
    chyba = NesplneneZavislosti(f"Krok '{krok_id}' čaká na krok '{zav}'. " + ". ".join(vety) + ".")
    chyba.priciny = priciny
    return chyba


class KrokBezi(Exception):
    """Práve beží iný príkaz, ktorý mení dom."""


@contextlib.contextmanager
def jeden_krok(*, samo=False, minuty=20):
    """Aj pri návrate na inú verziu musí mať krok zámok. Samotné --tento-strom na to nestačí."""
    import fcntl
    try:
        os.makedirs(os.path.dirname(ZAMOK_KROKU), exist_ok=True)
        subor = open(ZAMOK_KROKU, "a", encoding="utf-8")
    except PermissionError:
        if os.geteuid() == 0:
            raise
        # Bez správcu sa Proxmox neinštaluje. Aj pri miestnej skúške sa navzájom vylúčia behy z toho istého stromu.
        subor = open(ZAMOK_KROKU if os.path.exists(ZAMOK_KROKU) else __file__, "rb")
    with subor:
        fd = subor.fileno()
        zdedeny = os.environ.get("REDIMO_DOMOV_ZAMOK_FD")
        if zdedeny:
            with contextlib.suppress(ValueError, OverflowError, OSError):
                if os.path.sameopenfile(fd, int(zdedeny)):
                    fd = int(zdedeny)
        do = time.monotonic() + minuty * 60
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not samo:
                    raise KrokBezi("Krok práve beží, počkajte na riadok Kód v jeho výpise a príkaz potom zopakujte.") from None
                zvysok = do - time.monotonic()
                if zvysok <= 0:
                    raise KrokBezi(f"Aj po {minuty} minútach beží iný krok. Skontrolujte jeho výpis a príkaz zopakujte.") from None
                time.sleep(min(1, zvysok))
        predosly = ZAMOK_KROKU_FD.set(fd)
        try:
            yield
        finally:
            ZAMOK_KROKU_FD.reset(predosly)


def _nacitaj_modul(cesta: Path):
    meno = f"rd_krok_{cesta.stem}_{abs(hash(str(cesta))) & 0xFFFFFF:x}"
    spec = importlib.util.spec_from_file_location(meno, cesta)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _skontroluj_cykly(kroky: dict) -> None:
    rozostup = {}

    def navstiv(kluc: str, retazec: list) -> None:
        rozostup[kluc] = "vo výpočte"
        for zav in kroky[kluc].zavisi:
            if rozostup.get(zav) == "vo výpočte":
                cyklus = " -> ".join(retazec + [kluc, zav])
                raise ChybaKrokov(f"Cyklus v závislostiach krokov: {cyklus}.")
            if rozostup.get(zav) is None:
                navstiv(zav, retazec + [kluc])
        rozostup[kluc] = "hotovo"

    for kluc in kroky:
        if rozostup.get(kluc) is None:
            navstiv(kluc, [])


def nacitaj_kroky(extra_cesta=None) -> dict:
    """Načíta všetky moduly k??_*.py z tohto balíka (a voliteľne z extra adresára).

    Vráti slovník id -> Krok. Duplicitné id, neznáma závislosť alebo cyklus
    sú chyba (ChybaKrokov).
    """
    adresare = [Path(__file__).parent]
    if extra_cesta:
        adresare.append(Path(extra_cesta))
    kroky: dict = {}
    for adresar in adresare:
        for subor in sorted(adresar.glob("k??_*.py")):
            krok = _nacitaj_modul(subor).KROK
            if krok.id in kroky:
                raise ChybaKrokov(
                    f"Id kroku '{krok.id}' je použité dvakrát (naposledy v {subor.name})."
                )
            kroky[krok.id] = krok
    for krok in kroky.values():
        for zav in krok.zavisi:
            if zav not in kroky:
                raise ChybaKrokov(
                    f"Krok '{krok.id}' závisí od neznámeho kroku '{zav}'."
                )
    _skontroluj_cykly(kroky)
    return kroky


def poradie(kroky: dict) -> list:
    """Id krokov tak, aby každý išiel až po tom, od čoho závisí, a odovzdanie celkom posledné. Inak podľa čísla; samotné číslo
    nestačí, aktualizácia môže priniesť krok 15, na ktorom začne stáť krok 08."""
    hotove: list = []

    def pridaj(id_):
        for z in sorted(kroky[id_].zavisi):
            pridaj(z)
        if id_ not in hotove:
            hotove.append(id_)
    for id_ in sorted(kroky, key=lambda i: (kroky[i].posledny, i)):
        pridaj(id_)
    return hotove


def _vsetky_ok(zistenia: list) -> bool:
    """Bez jediného zistenia nie je dôkaz, a teda ani hotový krok."""
    return bool(zistenia) and all(z.ok for z in zistenia)


def len_internet(zistenia: list) -> bool:
    """Chýba len internet. Dom bez neho funguje, preto pre jeho výpadok nesmie stáť nič ďalšie."""
    zle = [z for z in zistenia if not z.ok]
    return bool(zle) and all(z.caka == INTERNET for z in zle)


def kod(zistenia: list) -> int:
    """Návratový kód: 0 v poriadku, 3 čaká sa už len na človeka, 1 treba niečo opraviť."""
    if _vsetky_ok(zistenia):
        return 0
    return 3 if zistenia and all(z.ok or z.caka == CLOVEK for z in zistenia) else 1


def _obal(kontext: Kontext, trieda) -> Kontext:
    stroje = {m: (trieda(s) if s is not None else None) for m, s in kontext.stroje.items()}
    return replace(kontext, stroje=stroje)


def over_krok(krok: Krok, kontext: Kontext) -> list:
    """Kontrola kroku na strojoch, na ktorých sa nedá nič zmeniť."""
    return krok.over(_obal(kontext, LenCitanie))


def _staci(kroky: dict, kontext: Kontext) -> tuple:
    """(funkcia kluc -> True, keď na kroku a na všetkom pod ním môže stáť ďalší; zistenia krokov, na ktoré sa už spýtala)"""
    zistenia: dict = {}
    kontext = replace(kontext, zistene=zistenia)

    def staci(kluc: str) -> bool:
        if kluc not in zistenia:
            zistenia[kluc] = over_krok(kroky[kluc], kontext) if all([staci(z) for z in kroky[kluc].potrebuje(kontext)]) else []
        return _vsetky_ok(zistenia[kluc]) or len_internet(zistenia[kluc])

    return staci, zistenia


def prehlad(kontext: Kontext, extra_cesta=None) -> tuple:
    """(stav každého kroku: 'hotovy', 'nehotovy' alebo 'caka', keď čaká na iný krok; zistenia každého kroku)"""
    kroky = nacitaj_kroky(extra_cesta)
    staci, zistenia = _staci(kroky, kontext)
    vysledok = {}
    for kluc in poradie(kroky):
        staci(kluc)
        if _vsetky_ok(zistenia[kluc]):
            vysledok[kluc] = "hotovy"
        else:
            vysledok[kluc] = "nehotovy" if all(staci(z) for z in kroky[kluc].potrebuje(kontext)) else "caka"
    return vysledok, zistenia


def stav(kontext: Kontext, extra_cesta=None) -> dict:
    return prehlad(kontext, extra_cesta)[0]


def zaznam(kontext: Kontext, krok_id: str) -> dict:
    """Ako krok dopadol, keď naposledy bežal, {"ok": …, "cas": …}. Prázdny, keď na tomto počítači ešte nebežal."""
    try:
        with open(kontext.nastavenie.get("stav_subor", STAV_SUBOR), encoding="utf-8") as f:
            return dict(json.load(f).get(krok_id) or {})
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def zapis_stav(cesta: str, krok_id: str, zistenia: list) -> None:
    """Zapíše výsledok kontroly do stavového súboru atomicky (dočasný súbor + premenovanie)."""
    cesta = os.path.abspath(cesta)
    os.makedirs(os.path.dirname(cesta), exist_ok=True)
    data = {}
    if os.path.exists(cesta):
        with open(cesta, encoding="utf-8") as f:
            data = json.load(f)
    data[krok_id] = {
        "ok": _vsetky_ok(zistenia),
        "zistenia": [asdict(z) for z in zistenia],
        "cas": time.time(),
    }
    docasny = f"{cesta}.docasny-{os.getpid()}"
    with open(docasny, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(docasny, cesta)


def nasucho(kontext: Kontext) -> Kontext:
    """Kontext, v ktorom sa zmeny len zaznamenajú."""
    return _obal(kontext, Nasucho)


ODOVZDANIE = "13-odovzdanie"
KANAL = "11-kanal"


def ma_doklad(kontext: Kontext) -> bool:
    """Rovnaká značka ako pri pripájaní domu k sieti. Samotné čakanie nie je dôvod začať novú inštaláciu."""
    h = kontext.stroje["hostitel"]
    if zaznam(kontext, ODOVZDANIE):
        return True
    kod = h.spusti(["test", "-f", DOKLAD_HTML], over=False, cita=True).kod
    if kod not in (0, 1):
        raise ChybaPrikazu("Nedá sa zistiť, či má domácnosť doklad o odovzdaní.")
    return kod == 0


def s_dokladom(kontext, hotove, pokazene, zname):
    """Doklad používaného domu patrí do plánu aj bez posledného úspechu. Krok sa tým nestáva hotovým."""
    if ODOVZDANIE in zname and ODOVZDANIE not in hotove and ODOVZDANIE not in pokazene and ma_doklad(kontext):
        return [*pokazene, ODOVZDANIE]
    return pokazene


def _na_beh(kroky: dict, hotove: set, pokazene: set, zname: set, sam=frozenset()) -> list:
    """[(id, musí po nasadení fungovať, je nový)] v poradí. Ide každý hotový krok aj všetko, od čoho závisí, a nový krok, ktorý
    má na čom stáť. Krok, ktorý domácnosť používa, ale teraz nefunguje, sa tiež skúsi, zdržať však nesmie. Krok zo `sam` musí
    prejsť, jeho závislosti však nie."""
    musia = {i for i in hotove if i in kroky}
    for id_ in reversed(poradie(kroky)):
        if id_ in musia:
            musia |= set(kroky[id_].zavisi)
    musia |= {i for i in sam if i in kroky}
    pojdu: dict = {}
    for id_ in poradie(kroky):
        novy = id_ not in zname
        if id_ in musia | pokazene or novy and set(kroky[id_].zavisi) <= set(pojdu):
            pojdu[id_] = (id_, id_ in musia, novy)
    return list(pojdu.values())


def plan(kontext: Kontext, extra_cesta=None, hotove=None, pokazene=(), zname=None) -> list:
    """Celé nasadenie nasucho: ktoré kroky pôjdu, v akom poradí a čo by každý zmenil. Na strojoch sa nezmení nič.

    hotove    kroky, ktoré fungujú; bez neho tie, ktoré sú hotové práve teraz
    pokazene  kroky, ktoré domácnosť používa, ale teraz nefungujú
    zname     kroky, ktoré poznala doterajšia verzia; ostatné sú nové

    Krok, ktorý svoje zmeny povedať nevie, má v poli `chyba` prečo. Nevynechá sa: s takým vydaním sa nezačne.
    Kanál bez súhlasu sa musí zastaviť, aj keď ešte nikdy nebol hotový; na svojich závislostiach vtedy nestojí.
    """
    kroky = nacitaj_kroky(extra_cesta)
    if hotove is None:
        hotove = [i for i, s in stav(kontext, extra_cesta).items() if s == "hotovy"]
    if zname is not None and ODOVZDANIE in kroky:     # aj keď aktualizáciu vedie staršie vydanie
        pokazene = s_dokladom(kontext, hotove, pokazene, zname)
    sam = set()
    if (KANAL in kroky and kontext.stroje.get("mozog") is not None
            and (KANAL in hotove or zname is not None and KANAL in zname)):
        if not kroky[KANAL].potrebuje(kontext):
            sam, hotove = {KANAL}, [i for i in hotove if i != KANAL]
        elif KANAL not in hotove:               # so súhlasom dostane nový program, ale aktualizáciu nezdrží
            pokazene = [*pokazene, KANAL]
    skuska, vysledok = replace(nasucho(kontext), zapis=lambda veta: None), []
    stroje = {m: s for m, s in skuska.stroje.items() if s is not None}
    for id_, musi, novy in _na_beh(kroky, set(hotove), set(pokazene), set(kroky if zname is None else zname), sam):
        doteraz, chyba = {m: len(s.zaznam) for m, s in stroje.items()}, None
        try:
            kroky[id_].sprav(skuska)
        except Exception as e:                  # aj nečakaná chyba znamená, že krok svoje zmeny nepozná
            chyba = f"Krok {id_} nevie povedať, čo by zmenil: {e}"
        vysledok.append({"id": id_, "nazov": kroky[id_].nazov, "musi": musi, "novy": novy, "clovek": kroky[id_].clovek,
                         "chyba": chyba, "zmeny": [{"stroj": m, **z} for m, s in stroje.items() for z in s.zaznam[doteraz[m]:]]})
    return vysledok


def _pracuje_sa(kontext: Kontext, sekund: int) -> None:
    """Strážca hlasu dovtedy nič nereštartuje a nikomu nepíše. Súbor je v pamäti stroja, po reštarte zmizne sám."""
    with contextlib.suppress(ChybaPrikazu, OSError):               # stroj ešte nemusí byť alebo práve nebeží
        if (mozog := kontext.stroje.get("mozog")) is not None:
            mozog.zapis(UDRZBA, str(int(time.time()) + sekund), prava=0o644)


def sprav(krok_id: str, kontext: Kontext, extra_cesta=None, nanecisto=False) -> list:
    """Vykoná krok, znova ho overí a výsledok zapíše do stavového súboru.

    Krok s nesplnenou závislosťou odmietne (NesplneneZavislosti). S `nanecisto` nič
    nezmení, neoveruje ani nezapisuje a vráti zoznam zamýšľaných zmien.
    """
    kroky = nacitaj_kroky(extra_cesta)
    if krok_id not in kroky:
        raise ChybaKrokov(f"Neznámy krok '{krok_id}'. Známe: {', '.join(sorted(kroky))}.")
    krok = kroky[krok_id]
    zdroje = {}
    staci, zistenia = _staci(kroky, replace(kontext, zdroje=zdroje))
    # Zachovať prvú prekážku, nevyvolávať ďalšie kontroly. Nie je to dôkaz jediného dôvodu na opakovanie.
    for zav in krok.potrebuje(kontext):
        if not staci(zav):
            raise _prekazka(krok_id, zav, _priciny(kroky, zistenia, zdroje, zav))
    if nanecisto:
        skuska = nasucho(kontext)
        krok.sprav(skuska)
        return [{"stroj": m, **z} for m, s in skuska.stroje.items() if s is not None for z in s.zaznam]
    _pracuje_sa(kontext, PRACUJE)
    try:
        krok.sprav(kontext)
        zistenia = over_krok(krok, kontext)
    finally:
        _pracuje_sa(kontext, DOZNIEVA)
    zapis_stav(kontext.nastavenie.get("stav_subor", STAV_SUBOR), krok_id, zistenia)
    return zistenia
