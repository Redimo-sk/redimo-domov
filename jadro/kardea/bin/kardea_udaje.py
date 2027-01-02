#!/usr/bin/env python3
"""Údaje domácnosti zo stroja mozog pre bin/domov udaje vyber (docs/UDAJE.md).

  kardea_udaje.py spolu          celá domácnosť; osobné veci členov len spočíta
  kardea_udaje.py osoba <id>     len to, čo sa týka jedného človeka
  kardea_udaje.py zasifruj       prvý riadok vstupu je heslo, zvyšok hotový archív

V dome nič nemení, len číta, na disk nič nezapíše a nič neposiela. TABULKY a MIMO spolu poznajú každú tabuľku databázy:
novú, ktorá v nich nie je, zastaví testy/test_udaje.py a v dome ju výpis prizná. Pri každej veci je aj počet záznamov tam,
odkiaľ pochádza. Čo sa nedá prečítať, sa prizná a ostatné sa vyberie ďalej. Text chyby do výstupu nejde, len jej druh:
mohol by v ňom byť údaj alebo heslo.

Výstup je JSON. Kód 0 = hotovo, aj keď niečo chýba, 1 = nedá sa, 2 = chybné použitie alebo neznámy človek.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
import kardea_ucenie_udaje
import kardea_trezor_domov as trezor
from kardea_ha_priprava import Ha
from kardea_kanal import _bez_diakritiky

KOREN = Path("/")                             # skúška si ho nahradí vymysleným strojom
PROFIL = "/etc/kardea/domacnost"
NAVRHY = "/var/lib/redimo-navrhy"
DOPLNKY = "/opt/kardea/doplnky"
UZOL = "/var/lib/redimo-siet/stav.json"
PRITOMNOST = "/var/lib/redimo-app/pritomnost.json"     # príchod a odchod z telefónu, zapisuje ho server aplikácie
NAJVIAC_RIADKOV = 100_000                     # z jednej tabuľky
NAJVIAC_SUBOR, NAJVIAC_SPOLU = 2 * 1024 ** 2, 64 * 1024 ** 2          # vlastné moduly a návrhy
NAJVIAC_PAMAT = 1536 * 1024 ** 2              # radšej nech vo výpise časť chýba, než aby vzal pamäť službám domu
CAS_HA = 120
KOL = 600_000                                 # PBKDF2; pomalý výpočet kľúča sťaží hádanie hesla
ZNACKA = "[vynechané: tajomstvo]"
INY = "iný člen domácnosti"
# To isté čo clenstvo.OSOBNE: vidí to len ten, koho sa to týka, ani správca nie (docs/CLENOVIA.md).
OSOBNE = frozenset(("o_cloveku", "oslovenie", "kalendar", "budiky"))


# --- súpis tabuliek ----------------------------------------------------------------------------

@dataclass(frozen=True)
class T:
    nazov: str                                # ako to volá človek
    cast: str                                 # súbor výpisu
    osoba: str = ""                           # ako sa pozná, čo je čie: "id" podľa poľa osoba, "text" podľa mena vo vete,
    #                                           "oboje" podľa poľa osoba, a vo vete nesmie byť nikto iný
    bez: tuple = ()                           # polia, ktoré nejdú von v nijakej hĺbke: heslá, odtlačky, čísla pre stroj
    dotaz: str = ""                           # keď do výpisu nepatria všetky riadky


_PODPISY = ("podpis", "kluc", "kod", "obnova", "sol", "ponuka", "suhlas")          # v listinách kľúče a odtlačky
_HLAVICKA = ("v", "uzol", "kid", "sig", "predosly", "uzavierka", "telo_sha256", "telo_bajtov")

TABULKY = {
    "znalosti_clenov": T("Osobné vety", "pamat", "znalosti", ("kluc", "vektor", "vektor_kedy")),
    "znalosti": T("Zapamätané vety", "pamat", "znalosti", ("kluc", "vektor", "vektor_kedy")),
    "poznatky": T("Čo dom vie o ľuďoch", "pamat", "oboje"),
    "pamat_vektory": T("Podklady na hľadanie v pamäti", "pamat", "text", ("vektor",)),
    "pamat_vektory_mistral": T("Ďalšie podklady na hľadanie", "pamat", "text", ("vektor", "odtlacok")),
    "pamatove_mapy": T("Pamäťové mapy", "pamat", "text", ("vektor", "vektor_mistral")),
    "vizualne_spomienky": T("Popisy fotografií", "pamat", "text", ("vektor", "vektor_mistral", "cesta_hash")),
    "osoby": T("Ľudia v databáze", "ludia", "text"),
    "miestnosti": T("Miestnosti v databáze", "miestnosti"),
    "zariadenia": T("Zariadenia v databáze", "miestnosti"),
    "portal_podorys": T("Pôdorys", "miestnosti"),
    "domov_verzie": T("Staršie verzie nastavenia", "nastavenia"),
    "owner_shared_profiles": T("Spoločné nastavenie majiteľov", "nastavenia"),
    "kardea_direktiva": T("Pravidlá asistentky", "nastavenia", bez=("odtlacok",)),
    "rutiny": T("Rutiny", "nastavenia"),
    "budiky": T("Budíky", "nastavenia"),
    "ulohy": T("Úlohy", "nastavenia"),
    "ocakavane_nedostupne": T("Čo smie byť nedostupné", "nastavenia"),
    "hlasove_body": T("Hlasové jednotky", "nastavenia", bez=("tajomstvo", "rtsp_user", "rtsp_url", "rtsp_cesta")),
    "clenovia_ucty": T("Účty členov", "clenovia", "id"),
    "skupina_listiny": T("Členstvá a práva", "clenovia", "id", _PODPISY,
                         "SELECT listina FROM skupina_listiny WHERE retaz=%(dom)s ORDER BY poradie"),
    "skupina_suhlasy": T("Súhlasy „pozná ma aj iný dom“", "clenovia", "id", _PODPISY,
                         "SELECT listina FROM skupina_suhlasy"),
    "aplikacia_merace": T("Merače", "moduly", dotaz="SELECT id,druh,cislo,jednotka,zaciatok,predchodca "
                           "FROM aplikacia_merace WHERE dom=%(dom)s ORDER BY zaciatok,id"),
    "aplikacia_ciselniky": T("Číselníky", "moduly", dotaz="SELECT id,merac,kod,smer,miesta,nasobitel "
                              "FROM aplikacia_ciselniky WHERE dom=%(dom)s ORDER BY merac,kod"),
    "aplikacia_odpocty": T("Odpočty a ich opravy", "moduly", "id",
                            dotaz="SELECT id,ciselnik,merane,hodnota,zapisane,opravuje "
                            "FROM aplikacia_odpocty WHERE dom=%(dom)s"),
    "aplikacia_zariadenia": T("Telefóny a tablety v aplikácii", "clenovia", "id",
                              ("kluc", "zamok", "pin", "pin_komu", "pin_oznam", "pin_pokusy", "pozval", "prijali", "oznamit",
                               "pozadie")),
    "portal_ucty": T("Účty portálu", "clenovia", "text", ("sol", "odtlacok", "totp", "krok", "pozvanka")),
    "portal_zariadenia": T("Zariadenia prihlásené v portáli", "clenovia", bez=("id", "dovera", "relacia")),
    "skupina_nastavenie": T("Nastavenie skupiny", "skupina",
                            dotaz="SELECT meno, hodnota FROM skupina_nastavenie WHERE meno IN "
                                  "('dom','nazov','udrzba_do','vypnuta_od','prispevky')"),
    "skupina_vlastne": T("Čo dáva váš dom vedieť ostatným", "skupina", "oboje",
                         dotaz="SELECT polozka, kluc AS zaznam, osoba, kedy, telo FROM skupina_vlastne WHERE telo IS NOT NULL"),
    "skupina_oznamy": T("Správy ľuďom", "skupina", "oboje",
                        dotaz="SELECT osoby, text, naliehave, kedy, stav FROM skupina_oznamy WHERE zdroj=''"),
    "skupina_povely": T("Povely do iného domu", "skupina", "oboje", ("ciel", "udaje"),
                        "SELECT povel, kedy, stav FROM skupina_povely WHERE smer='von'"),
    "siet_zapisy": T("Príspevky do siete domácností", "siet", bez=_HLAVICKA,
                     dotaz="SELECT z.id, z.druh, z.stav, z.hlavicka, t.telo FROM siet_zapisy z "
                           "LEFT JOIN siet_tela t ON t.id=z.id WHERE z.uzol=%(uzol)s ORDER BY z.cislo"),
    "siet_navrhy": T("Čo do siete čaká na vaše rozhodnutie alebo na odoslanie", "siet",
                     dotaz="SELECT n.cislo, n.druh, n.stav, n.kedy, n.prekazka, o.telo FROM siet_navrhy n "
                           "JOIN siet_navrhy_obsah o ON o.cislo=n.cislo ORDER BY n.cislo"),
    "siet_skusenosti": T("Ako vám poslúžili veci od iných domov siete", "siet"),
    "kanal_vlakna": T("Rozhovory s podporou", "podpora"),
    "kanal_odchadzajuce": T("Správy pre Redimo", "podpora",
                            bez=("obalka", "telo_sha256", "schvalene_sha256", "vlakno_vymenene", "caka_od")),
    "kanal_prijate": T("Správy od Redima", "podpora", bez=("obsah_sha256",)),
    "kanal_upozornenia": T("Upozornenia o spojení", "podpora", bez=("kluc",)),
    "kanal_baliky": T("Ponúknuté moduly", "podpora", bez=("odtlacok", "podmienky_sha256")),
    "hlasenia": T("Čo dom oznámil", "dennik"),
    "udalosti": T("Udalosti", "dennik"),
    "incidents": T("Poruchy", "dennik", bez=("dedup_key",)),
    "konverzacie": T("Rozhovory s asistentkou", "dennik"),
    "historia_interakcii": T("Prepisy rozhovorov", "dennik"),
    "historia_suhrny": T("Zhrnutia rozhovorov", "dennik", bez=("podpis",)),
    "hlasove_udalosti": T("Čo hlasové jednotky počuli", "dennik"),
    "poznatky_pouzitie": T("Kedy dom použil, čo vie o ľuďoch", "dennik"),
    "stav_historia": T("Stavy zariadení", "dennik"),
    "dostupnost_denna": T("Dostupnosť zariadení", "dennik"),
    "dozor_epizody": T("Zásahy dozoru", "dennik"),
    "udrzba_log": T("Údržba", "dennik"),
    "autonomia_dennik": T("Čo dom opravil sám", "dennik"),
    "autonomia_suhrn": T("Zhrnutie vlastných opráv", "dennik"),
    "bezpecny_web_log": T("Navštívené stránky", "dennik", bez=("sha256_obsahu",)),
    "dlp_audit_log": T("Zadržané osobné údaje", "dennik", bez=("odtlacok",)),
    "llm_model_log": T("Ktorý model odpovedal", "dennik"),
    "spotreba_sluzieb": T("Spotreba účtov AI", "dennik"),
    "naklady_ai": T("Odhad nákladov na AI", "dennik"),
    "dom_dennik": T("Čo dom urobil a prečo", "dennik", bez=("beh",)),
    "aplikacia_kalendar": T("Súhlasy s osobným kalendárom", "clenovia", "id"),
    "portal_zmeny": T("Zmeny cez portál", "dennik"),
    "kardea_zamery": T("Zámery na zlepšenie", "dennik", bez=("hash_zamery",)),
    "kardea_novinky": T("Sledované novinky", "dennik", bez=("hash_novinky",)),
    "ziva_skuska_log": T("Skúšky naživo", "dennik"),
    "iso_kpi_snapshots": T("Ukazovatele kvality", "dennik"),
    "iso_nezhody": T("Nezhody", "dennik"),
    "ucenie_denna_uspesnost": T("Úspešnosť odpovedí", "dennik"),
    "ucenie_hodnotenie": T("Hodnotenie odpovedí", "dennik"),
    "ucenie_hodnotenie_llm": T("Posudky odpovedí", "dennik"),
    "ucenie_naprava": T("Opravy odpovedí", "dennik", bez=("podpis",)),
}

_VEREJNE = "verejný záznam siete, má ho každý uzol"
_INE_DOMY = "údaj iného domu skupiny, vo výpise je len počet domov"
_TEXTY = "všeobecné texty na rozhovor, nie údaj domácnosti"
_SPOJENIE = "počítadlá a kľúče spojenia s podporou"
MIMO = {
    "rd_schema": "číslo verzie databázy",
    "ha_file_locks": "technický zámok na niekoľko minút",
    "portal_stare_tokeny": "odtlačky starých prihlásení",
    "aplikacia_odbery": "odtlačky kľúčov telefónov a počítadlá správ",
    "aplikacia_spravy": "dočasný rad osobných správ do telefónov",
    **dict.fromkeys(("aplikacia_poloha", "aplikacia_divaci", "aplikacia_trasa"), "osobné zdieľanie polohy v aplikácii"),
    "aplikacia_priebeh": "dočasný priebeh domu s vetami viacerých ľudí, prístupný v aplikácii",
    "aplikacia_tiche": "dočasné stíšenia hlásení dohľadu",
    "aplikacia_pozvanky": "odtlačky pozvánok do aplikácie, ktoré platia najviac štvrť hodiny",
    "aplikacia_priprava": "odtlačky kódov na prípravu tabletu, ktoré platia najviac dve hodiny",
    **dict.fromkeys(("filo_osobnost", "filo_dielo", "filo_mapa", "filo_myslienka", "filo_vyrok"), _TEXTY),
    **dict.fromkeys(("kanal_prud", "kanal_pokusy", "kanal_zneplatnene_kluce"), _SPOJENIE),
    "siet_tela": "vlastné sú pri siet_zapisy, cudzie nie sú údaj domácnosti",
    **dict.fromkeys(("siet_uzavierky", "siet_poverenia", "siet_preukazy", "siet_zrusenia", "siet_odkazy", "siet_baliky",
                     "siet_listy", "siet_znacky", "siet_tepy", "siet_potvrdenky", "siet_suhrny", "siet_zoznamy", "siet_vahy",
                     "siet_katalogy", "siet_katalog"), _VEREJNE),
    "siet_navrhy_obsah": "znenie je vo výpise pri siet_navrhy, balík riešenia je v súbore, z ktorého vznikol",
    "siet_rada": "schránka rady siete: podpisy a týždenné kľúče, ktoré po čase samy zmiznú",
    **dict.fromkeys(("skupina_domy", "skupina_cudzie", "skupina_dorucene"), _INE_DOMY),
    "skupina_ziadosti": "zmena, ktorá čaká na potvrdenie najviac niekoľko dní",
    "skupina_podpisy": "podpis povelu do iného domu, najviac deň po tom, čo ho dom dostane",
    **dict.fromkeys(("skupina_zalohy", "skupina_kusky"), "zašifrované zálohy, prečíta ich len dom, ktorému patria"),
    "trezor_domov": "len mená položiek v súbore tajomstva",
    **dict.fromkeys(("trezor_domov_historia", "trezor_domov_audit"), "staršie hodnoty tajomstiev a kedy sa menili"),
}

_ZVYSOK = ("osoby", "moduly", "miesta")


def _osoby(d: dict) -> list:
    potvrdzuju = (d.get("citlive") or {}).get("potvrdzuju") or ()
    return [{**o, "potvrdzuje_citlive": o["rola"] == "vlastnik" or o["id"] in potvrdzuju} for o in d["osoby"]]


# Súbor, jeho časť do výpisu, kam patrí a ako to volá človek. Profil dom vždy má, ostatné vznikne, až keď sa začne používať.
SUBORY = (
    (f"{PROFIL}/domacnost.json", _osoby, "ludia", "ludia", "Ľudia"),
    (f"{PROFIL}/domacnost.json", lambda d: d["moduly"], "moduly", "zapnute", "Zapnuté moduly"),
    (f"{PROFIL}/domacnost.json", lambda d: d.get("miesta"), "miestnosti", "miesta", "Miesta"),
    (f"{PROFIL}/domacnost.json", lambda d: {k: h for k, h in d.items() if k not in _ZVYSOK}, "nastavenia", "domacnost",
     "Domácnosť, asistentka a citlivé zariadenia"),
    (f"{PROFIL}/miestnosti.json", None, "miestnosti", "izby", "Miestnosti"),
    (f"{PROFIL}/roly.json", None, "moduly", "roly", "Ktoré zariadenie čo robí"),
    (f"{PROFIL}/stroje.json", None, "nastavenia", "stroje", "Adresy strojov"),
    ("/etc/kardea/kanal.json", None, "podpora", "kanal", "Spojenie s podporou"),
    ("/etc/redimo-domov/siet/suhlas.json", None, "siet", "suhlas", "Súhlas so sieťou"),
    ("/etc/redimo-domov/siet/nastavenie.json", None, "siet", "nastavenie", "Nastavenie siete"),
    (UZOL, lambda d: {"uzol": d["kto_som"]} if d["kto_som"] else None, "siet", "uzol", "Kód vášho uzla"),
    ("/var/lib/kardea/pohodlie.json", lambda d: {k: d[k] for k in ("zapnute", "dni", "znacky")}, "nastavenia", "pohodlie",
     "Čo vám dom robí zle"),
    ("/var/lib/kardea/ucenie.json", lambda d: {k: d[k] for k in ("vety", "pre_siet")}, "nastavenia", "ucenie",
     "Vety, ktorým dom nerozumel"),
    ("/var/lib/redimo-vetva/zapnuta/vetva.json", None, "nastavenia", "vetva", "Zapnutá vetva"),
)


# --- čítanie -----------------------------------------------------------------------------------

def _cesta(cesta: str) -> Path:
    return KOREN / cesta.lstrip("/")


def _json(cesta: str):
    if cesta == str(kardea_ucenie_udaje.SUBOR) and _cesta(cesta).is_file():
        return kardea_ucenie_udaje.Ulozisko(_cesta(cesta)).cerstve(time.time())
    return json.loads(_cesta(cesta).read_text(encoding="utf-8"))


def pripoj():
    """Správca stroja, len na čítanie. Všetky tabuľky vidí v tom istom okamihu."""
    import pymysql.cursors
    return pymysql.connect(unix_socket="/run/mysqld/mysqld.sock", user="root", database="kardea", charset="utf8mb4",
                           connect_timeout=4, read_timeout=120, init_command="SET SESSION TRANSACTION READ ONLY",
                           cursorclass=pymysql.cursors.DictCursor)


def cisto(x, bez: tuple = ()):
    """Hodnota pre výpis: JSON uložený ako text sa rozbalí, polia z `bez` a binárne údaje sa vynechajú."""
    if isinstance(x, dict):
        return {str(k): cisto(h, bez) for k, h in x.items() if k not in bez and not isinstance(h, (bytes, bytearray))}
    if isinstance(x, list):
        return [cisto(h, bez) for h in x]
    if isinstance(x, str) and x[:1] in ("{", "[", '"'):
        with contextlib.suppress(ValueError, RecursionError):
            return cisto(json.loads(x), bez)
    return x if x is None or isinstance(x, (bool, int, float, str)) else str(x)          # dátum z databázy


# --- o kom je riadok ---------------------------------------------------------------------------

def _texty(x):
    """Všetky texty vrátane mien polí: domácnosť môže mať nastavenie zapísané podľa ľudí."""
    if isinstance(x, dict):
        for k, h in x.items():
            yield str(k)
            yield from _texty(h)
    elif isinstance(x, list):
        for h in x:
            yield from _texty(h)
    elif isinstance(x, str):
        yield x


def _komu_patri(x):
    """Čísla ľudí v poliach osoba a osoby. Kto zmenu len potvrdil, tomu riadok nepatrí."""
    if isinstance(x, dict):
        for k, h in x.items():
            if k in ("osoba", "osoby"):
                yield from (o for o in (h if isinstance(h, list) else [h]) if isinstance(o, str))
            else:
                yield from _komu_patri(h)
    elif isinstance(x, list):
        for h in x:
            yield from _komu_patri(h)


def spoj_ludi(osoby: list, ucty: list) -> list:
    """Každý človek raz, aj ten, kto v profile už nie je."""
    ludia = []
    for o in osoby:
        jeho = [u for u in ucty if u["profil"] == o["id"]]
        ludia.append({"id": o["id"], "meno": o["meno"], "mena": {o["meno"], o.get("oslovenie"), *(u["meno"] for u in jeho)},
                      "clenovia": {u["osoba"] for u in jeho},
                      "cisla": {o["id"], o.get("pritomnost"), *(h for u in jeho for h in (u["osoba"], u["ucet"]))}})
    zname = {o["id"] for o in osoby}
    return ludia + [{"id": u["profil"] or u["osoba"], "meno": u["meno"], "mena": {u["meno"]},
                     "clenovia": {u["osoba"]}, "cisla": {u["osoba"], u["profil"], u["ucet"]}} for u in ucty if u["profil"] not in zname]


def _vzor(ludia: list) -> re.Pattern:
    """Mená aj v iných pádoch a označenia. Meno z viacerých slov sa hľadá po slovách: radšej o jedného človeka viac."""
    slova = {s for c in ludia for m in c["mena"] - {None} for s in re.findall(r"\w{2,}", m)}
    vzory = [*map(kardea_domacnost.tvary_mena, sorted(slova)), *(re.escape(_bez_diakritiky(o)) for c in ludia for o in c["cisla"] - {None, ""})]
    return re.compile(rf"(?<![^\W_])(?:{'|'.join(vzory)})(?![^\W_])" if vzory else r"(?!)")


class Clovek:
    """Jeden člen domácnosti. Čo hovorí aj o niekom inom, do jeho výpisu nejde."""

    def __init__(self, ja: dict, ostatni: list):
        self.clenovia = ja["clenovia"] - {None, ""}  # iba čísla členov, nie mená profilov či účty
        self.id, self.cisla = ja["id"], ja["cisla"] - {None, ""}
        self.cudzie = {o for c in ostatni for o in c["cisla"]} - {None, ""} - self.cisla
        self._ja, self._ini = _vzor([ja]), _vzor(ostatni)

    def _zakry(self, x):
        """Kto iný zmenu potvrdil alebo dostal tú istú správu, je tiež údaj o inom človeku."""
        if isinstance(x, dict):
            return {k: self._zakry(h) for k, h in x.items()}
        if isinstance(x, list):
            return [self._zakry(h) for h in x]
        return INY if isinstance(x, str) and x in self.cudzie else x

    def riadok(self, r, podla: str):
        """Riadok do jeho výpisu; None, keď s ním nesúvisí, False, keď hovorí aj o niekom inom."""
        def hovori_o(vzor):
            return vzor.search(_bez_diakritiky("\n".join(_texty(list(r.values())))))
        if podla == "znalosti":
            if r.get("osoba") is not None:
                if r["osoba"] not in self.clenovia:
                    return None
                return self._zakry(r) if not hovori_o(self._ini) else False
            podla = "text"
        if not (hovori_o(self._ja) if podla == "text" else not self.cisla.isdisjoint(_komu_patri(r))):
            return None
        r = self._zakry(r)
        return r if podla == "id" or not hovori_o(self._ini) else False


# --- zber --------------------------------------------------------------------------------------

def _kolko(x) -> int:
    return len(x) if isinstance(x, (list, dict)) else int(x not in (None, ""))


class Vypis:
    """Zbiera časti výpisu. Každú číta zvlášť, aby jedna pokazená nezobrala ostatné."""

    def __init__(self, spojenie=Ha):
        self.casti, self.subory, self.suborov, self.chyby, self.vynechane, self.mimo = {}, {}, {}, [], [], {}
        self.clovek, self.osoby, self._spojenie, self._spolu = None, None, spojenie, 0

    def skus(self, cast: str, nazov: str, praca, povinne: bool = True):
        """Výsledok práce, None, keď sa nepodarila. Nepovinný súbor, ktorý ešte nie je, nie je chyba."""
        try:
            return praca()
        except Exception as e:
            if povinne or not isinstance(e, FileNotFoundError):
                self.chyby.append({"cast": cast, "nazov": nazov, "druh": type(e).__name__})
            return None

    def pridaj(self, cast: str, co: str, nazov: str, udaje, zdroj: int | None = None, preco=()) -> None:
        """`zdroj` je počet záznamov tam, odkiaľ sú, `preco` dôvody, pre ktoré ich vo výpise môže byť menej."""
        if zdroj := _kolko(udaje) if zdroj is None else zdroj:
            self.casti.setdefault(cast, []).append(
                {"co": co, "nazov": nazov, "udaje": udaje, "zdroj": zdroj, "preco": list(preco)})

    def riadky(self, cast: str, co: str, nazov: str, riadky: list, podla: str = "", osobny=lambda r: False, zdroj=None) -> None:
        """Riadky, ktoré do tohto výpisu patria. Čo do neho nepatrí, len spočíta."""
        zdroj = len(riadky) if zdroj is None else zdroj
        preco = ["strop"] if zdroj > len(riadky) else []
        if self.clovek:
            vsetky = [self.clovek.riadok(r, podla) for r in riadky]
            von, ini = [r for r in vsetky if r], sum(r is False for r in vsetky)
            return self.pridaj(cast, co, nazov, von, len(von) + ini, preco + ["ini"] * bool(ini))
        von = [r for r in riadky if not osobny(r)]
        self.pridaj(cast, co, nazov, von, zdroj, preco + ["osobne"] * (len(von) < len(riadky)))

    # --- jednotlivé zdroje ---

    def zo_suborov(self) -> None:
        for cesta, vyber, cast, co, nazov in SUBORY:
            if self.clovek and co != "ludia":
                continue
            udaje = self.skus(cast, nazov, lambda: vyber(_json(cesta)) if vyber else _json(cesta), cesta.startswith(PROFIL))
            if self.clovek and udaje:
                udaje = [o for o in udaje if o["id"] == self.clovek.id]
            self.pridaj(cast, co, nazov, udaje)
        if self.clovek is None:
            self.pridaj("moduly", "nastavenia", "Nastavenia modulov", {
                c.stem: self.skus("moduly", f"Nastavenie modulu {c.stem}", lambda: json.loads(c.read_text(encoding="utf-8")))
                for c in sorted(_cesta(f"{PROFIL}/moduly").glob("*.json"))})
            self.mimo["starsich_nastaveni"] = sum(1 for _ in _cesta(f"{PROFIL}-zalohy").glob("*"))

    def _osobny(self, tabulka: str, r: dict) -> bool:
        return (tabulka in ("znalosti_clenov", "aplikacia_kalendar") or tabulka == "znalosti" and r.get("osoba") is not None
                or tabulka == "skupina_suhlasy" or tabulka == "skupina_vlastne" and r["polozka"] in OSOBNE
                or tabulka == "poznatky" and (self.osoby is None or r["osoba"] in self.osoby))

    def z_databazy(self, db) -> None:
        def sql(dotaz, hodnoty=None):
            with db.cursor() as c:
                c.execute(dotaz, hodnoty)
                return c.fetchall()

        def tabulka(meno, t):
            dotaz = t.dotaz or f"SELECT * FROM {meno}"
            hodnoty = ja if "%(" in dotaz else None
            if meno == "znalosti_clenov":
                if self.clovek is None:
                    # Do spoločného výpisu nečítame ani text, ani identifikátory členov.
                    pocet = sql("SELECT COUNT(*) AS n FROM znalosti_clenov")[0]["n"]
                    self.pridaj(t.cast, meno, t.nazov, [], pocet, ["osobne"])
                    return
                hodnoty = {f"clen{i}": cislo for i, cislo in enumerate(sorted(self.clovek.clenovia))}
                if not hodnoty:
                    return
                vyber = ",".join(f"%({k})s" for k in hodnoty)
                dotaz = ("SELECT id,hodnota,kategoria,zdroj,dolezitost,platne_od,platne_do,updated_at,osoba "
                         f"FROM znalosti_clenov WHERE osoba IN ({vyber}) ORDER BY id")
            if meno == "aplikacia_odpocty":
                if self.clovek:
                    # Autor je číslo člena. Vybrať jeho riadky ešte pred limitom a použiť bežný filter osoby.
                    osoby = {f"autor{i}": cislo for i, cislo in enumerate(sorted(self.clovek.clenovia))}
                    if not osoby:
                        return
                    hodnoty = {**ja, **osoby}
                    vyber = ",".join(f"%({k})s" for k in osoby)
                    dotaz = ("SELECT id,ciselnik,merane,hodnota,zapisane,opravuje,autor AS osoba "
                             f"FROM aplikacia_odpocty WHERE dom=%(dom)s AND autor IN ({vyber})")
                dotaz += " ORDER BY poradie"
            zdroj = sql(f"SELECT COUNT(*) AS n FROM ({dotaz}) x", hodnoty)[0]["n"]
            riadky = [cisto(r, t.bez) for r in sql(f"{dotaz} LIMIT {NAJVIAC_RIADKOV}", hodnoty)]
            self.riadky(t.cast, meno, t.nazov, riadky, t.osoba, lambda r: self._osobny(meno, r), zdroj)
        su = {r["meno"] for r in sql("SELECT TABLE_NAME AS meno FROM information_schema.TABLES "
                                     "WHERE TABLE_SCHEMA='kardea' AND TABLE_TYPE='BASE TABLE'")}
        ja = {"dom": None, "uzol": None}
        if "skupina_nastavenie" in su:
            for r in sql("SELECT hodnota FROM skupina_nastavenie WHERE meno='dom'"):
                ja["dom"] = json.loads(r["hodnota"])
        with contextlib.suppress(Exception):                      # priznané je už medzi súbormi
            ja["uzol"] = _json(UZOL)["kto_som"]
        for meno, t in TABULKY.items():
            if meno in su and (t.osoba or not self.clovek):
                self.skus(t.cast, t.nazov, lambda: tabulka(meno, t))
        self.chyby += [{"cast": "dennik", "nazov": f"Tabuľka {m}", "druh": "neznama"} for m in sorted(su - {*TABULKY, *MIMO})]
        if self.clovek is None:
            for co, meno, kto in (("inych_domov", "skupina_domy", "dom"), ("inych_uzlov", "siet_preukazy", "uzol")):
                if meno in su:
                    self.mimo[co] = len({r[kto] for r in sql(f"SELECT DISTINCT {kto} FROM {meno}")} - {ja[kto]})

    def _subor(self, cesta: str, obsah: bytes | None) -> None:
        """Súbor do výpisu; None, keď sa prečítať nedal. Počíta sa každý, ktorý v dome je."""
        cast, preco = cesta.split("/")[0], None
        self.suborov[cast] = self.suborov.get(cast, 0) + 1
        if obsah is None:
            return
        if len(obsah) > NAJVIAC_SUBOR or self._spolu + len(obsah) > NAJVIAC_SPOLU:
            preco = "velky"
        else:
            try:
                self.subory[cesta] = obsah.decode("utf-8")
                self._spolu += len(obsah)
            except UnicodeDecodeError:        # v tom, čo nie je text, sa heslo nenájde
                preco = "netext"
        if preco:
            self.vynechane.append({"cesta": cesta, "preco": preco})

    def pritomnost_z_telefonu(self) -> None:
        """Kedy človek naposledy prišiel a odišiel podľa telefónu, len keď si to zapol. Patrí len jemu, spoločný výpis to spočíta.
        Verejný hlásiaci kľúč a poradie hlásení nie sú údaj o človeku."""
        ludia = self.skus("clenovia", "Príchod a odchod z telefónu", lambda: _json(PRITOMNOST), povinne=False) or {}
        riadky = [{"osoba": o, **cisto(z, ("kluc", "poradie"))} for o, z in ludia.items() if isinstance(z, dict)]
        self.riadky("clenovia", "pritomnost_telefon", "Príchod a odchod z telefónu", riadky, "id", lambda r: True)

    def vlastne_moduly(self) -> None:
        """Súbory modulov, ktoré si domácnosť pridala. Odkaz sa nečíta, viedol by hocikam, aj k trezoru."""
        koren, cast = _cesta(DOPLNKY), "vlastne-moduly"

        def zle(e):
            self.chyby.append({"cast": cast, "nazov": "Priečinok vlastných modulov", "druh": type(e).__name__})
        for priecinok, dalsie, mena in os.walk(koren, onerror=zle) if koren.is_dir() else ():
            dalsie[:] = sorted(d for d in dalsie if d not in (".git", "__pycache__"))
            odkazy = [d for d in dalsie if Path(priecinok, d).is_symlink()]              # do nich os.walk nevojde
            for cesta in (Path(priecinok, m) for m in sorted([*mena, *odkazy])):
                meno = f"{cast}/{cesta.relative_to(koren).as_posix()}"
                if cesta.is_symlink() or not cesta.is_file():
                    self._subor(meno, None)
                    self.vynechane.append({"cesta": meno, "preco": "odkaz"})
                else:
                    self._subor(meno, self.skus(cast, meno, cesta.read_bytes))

    def navrhy_agenta(self) -> None:
        navrhy = self.skus("navrhy", "Návrhy agenta", lambda: _json(f"{NAVRHY}/stav.json")["navrhy"], povinne=False) or []
        self.pridaj("navrhy", "navrhy", "Návrhy agenta", cisto(navrhy, ("odtlacok",)))
        for cislo in (n["cislo"] for n in navrhy):
            obsah = self.skus("navrhy", f"Súbory návrhu č. {cislo}", lambda: {
                c: base64.b64decode(o) for c, o in _json(f"{NAVRHY}/navrh-{cislo}.json")["subory"].items() if o})
            for cesta, data in (obsah or {}).items():
                self._subor(f"navrhy/{cislo}/{cesta}", data)

    async def _z_ha(self) -> None:
        """Stavy, obsah zoznamov a súkromné odkazy príjemcu."""
        token = _cesta("/etc/kardea/ha_token").read_text(encoding="utf-8").strip()
        async with self._spojenie(_json(f"{PROFIL}/stroje.json")["ha"]["adresa"], {"token": token}) as ha:
            stavy = [s for s in await ha.zavolaj("get_states") if ".redimo_domov_" in s["entity_id"]]
            if self.clovek and any(s["entity_id"] == "sensor.redimo_domov_odkazy" for s in stavy):
                odkazy = []
                for osoba in self.clovek.clenovia:
                    odkazy.extend(await ha.zavolaj("redimo_domov/odkazy", osoba=osoba))
                self.pridaj("pamat", "odkazy", "Neodovzdané odkazy", odkazy)
            for s in (s for s in stavy if s["entity_id"].startswith("todo.")):
                nazov = (s.get("attributes") or {}).get("friendly_name") or s["entity_id"]
                try:
                    polozky = (await ha.zavolaj("todo/item/list", entity_id=s["entity_id"]))["items"]
                    self.riadky("pamat", s["entity_id"], nazov, cisto(polozky, ("uid",)), "text")
                except Exception as e:
                    self.chyby.append({"cast": "pamat", "nazov": nazov, "druh": type(e).__name__})
            if self.clovek is None:
                self.pridaj("moduly", "pomocnici", "Nastavenia modulov v Home Assistante", {
                    s["entity_id"]: ZNACKA if (s.get("attributes") or {}).get("mode") == "password" else s["state"]
                    for s in stavy if s["entity_id"].startswith("input_")})

    def z_ha(self) -> None:
        asyncio.run(asyncio.wait_for(self._z_ha(), CAS_HA))

    def tajomstva(self) -> list:
        """Do výpisu ich mená. Hodnoty, aj vymenené, vráti len na to, aby sa vo výpise našli a vynechali."""
        with trezor.db() as c:
            c.execute("SELECT meno, aktivny, ulozene FROM trezor_domov ORDER BY meno")
            mena = [{"meno": m.decode("ascii"), "pouziva_sa": bool(a), "ulozene": str(u)} for m, a, u in c.fetchall()]
            if self.clovek is None:
                self.pridaj("tajomstva", "tajomstva", "Mená uložených hesiel a kľúčov", mena)
            aes = trezor.sifra(trezor.nacitaj_kluc())
            c.execute("SELECT meno, bal FROM trezor_domov UNION ALL SELECT meno, bal FROM trezor_domov_historia")
            hodnoty = [trezor.rozbal(aes, m.decode("ascii"), b).decode("utf-8", "replace") for m, b in c.fetchall()]
        # Dlhý kľúč má viac riadkov a do súboru sa mohol dostať aj len jeden. Krátke číslo by sa našlo aj v dátume.
        riadky = {r.strip() for h in hodnoty for r in (h, *h.splitlines())}
        return sorted((r for r in riadky if len(r) >= 6), key=len, reverse=True)


# --- spolu -------------------------------------------------------------------------------------

def bez_hodnot(x, vzor: re.Pattern | None):
    """Hodnota z trezora sa nahradí značkou všade, aj v mene poľa a súboru."""
    if vzor is None:
        return x
    if isinstance(x, dict):
        return {vzor.sub(ZNACKA, k): bez_hodnot(h, vzor) for k, h in x.items()}
    if isinstance(x, list):
        return [bez_hodnot(h, vzor) for h in x]
    return vzor.sub(ZNACKA, x) if isinstance(x, str) else x


def _ludia(v: Vypis, db) -> list:
    osoby = _json(f"{PROFIL}/domacnost.json")["osoby"]
    v.osoby = {o["id"] for o in osoby}
    with db.cursor() as c:
        c.execute("SELECT COUNT(*) AS n FROM information_schema.TABLES WHERE TABLE_SCHEMA='kardea' "
                  "AND TABLE_NAME='clenovia_ucty'")
        if not c.fetchall()[0]["n"]:                  # členovia ešte nie sú založení
            return spoj_ludi(osoby, [])
        c.execute("SELECT osoba, profil, meno, ucet FROM clenovia_ucty")
        return spoj_ludi(osoby, c.fetchall())


def vyber(osoba: str | None = None, spojenie=Ha) -> tuple[int, dict]:
    v, meno = Vypis(spojenie), None
    db = v.skus("", "Databáza domácnosti", pripoj)
    try:
        ludia = None
        if db is not None:                            # čo sa tu nepodarí, prizná sa pri tej istej tabuľke a súbore nižšie
            with contextlib.suppress(Exception):
                ludia = _ludia(v, db)
        if osoba is not None:
            if ludia is None:                         # bez profilu a členov sa nedá povedať, čo komu patrí
                return 1, {"chyba": "nevie_kto"}
            ja = next((c for c in ludia if osoba == c["id"] or osoba in c["cisla"]), None)
            if ja is None:
                return 2, {"chyba": "neznamy", "ludia": {c["id"]: c["meno"] for c in ludia}}
            v.clovek, meno = Clovek(ja, [c for c in ludia if c is not ja]), ja["meno"]
        v.skus("", "Nastavenie domácnosti", v.zo_suborov)
        if db is not None:
            v.skus("", "Databáza domácnosti", lambda: v.z_databazy(db))
        v.skus("clenovia", "Príchod a odchod z telefónu", v.pritomnost_z_telefonu)
    finally:
        if db is not None:
            db.close()
    v.skus("pamat", "Zoznamy v Home Assistante", v.z_ha)
    if osoba is None:
        v.skus("navrhy", "Návrhy agenta", v.navrhy_agenta)
        v.skus("vlastne-moduly", "Vlastné moduly", v.vlastne_moduly)
    hodnoty = v.skus("tajomstva", "Porovnanie výpisu s heslami v trezore", v.tajomstva)
    vzor = re.compile("|".join(map(re.escape, hodnoty))) if hodnoty else None
    return 0, bez_hodnot({"meno": meno, "casti": v.casti, "subory": v.subory, "suborov": v.suborov, "chyby": v.chyby,
                          "vynechane": v.vynechane, "mimo": v.mimo}, vzor)


def zasifruj(vstup: bytes) -> dict:
    """AES-256-GCM s kľúčom z hesla. Presne toto vie každý prehliadač sám, bez programu a bez internetu (rd/vypis.html)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    heslo, _, obsah = vstup.partition(b"\n")
    sol, iv = os.urandom(16), os.urandom(12)
    sifra = AESGCM(hashlib.pbkdf2_hmac("sha256", heslo, sol, KOL, 32)).encrypt(iv, obsah, None)
    return {"kol": KOL, **{k: base64.b64encode(h).decode("ascii") for k, h in (("sol", sol), ("iv", iv), ("data", sifra))}}


def main(argv: list) -> int:
    with contextlib.suppress(ImportError):
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (NAJVIAC_PAMAT, NAJVIAC_PAMAT))
    if argv == ["zasifruj"]:
        kod, von = 0, zasifruj(sys.stdin.buffer.read())
    elif argv == ["spolu"] or len(argv) == 2 and argv[0] == "osoba":
        kod, von = vyber(*argv[1:])
    else:
        print("Použitie: kardea_udaje.py spolu | osoba <id> | zasifruj", file=sys.stderr)
        return 2
    print(json.dumps(von))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
