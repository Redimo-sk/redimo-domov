"""Zápis denníka siete domácností: tvar, podpis, odtlačok, strom uzávierky (docs/SIET.md).

Čisté funkcie bez siete a databázy. Kanonický JSON, odtlačky a kontrola tvaru sú tie isté ako
v kanáli (kardea_kanal_protokol). Chyba pomenuje pole, nikdy nie jeho hodnotu.

  nove_telo(polia), skontroluj_telo(druh, telo)      telo so soľou a jeho presný tvar
  hlavicka(...), podpis_zapis(h, kluc), over_zapis   hlavička, jej podpis a kontrola
  skontroluj_udaje(telo)                             osobné údaje a tajomstvá ako pri odoslaní
  tep, potvrdenka, namietka, over_spravu(...)        správy sieťovým kľúčom mimo denníka
  list_stromu, koren, dokaz, over_dokaz              strom odtlačkov uzávierky
"""

from __future__ import annotations

import base64
import functools
import hashlib
import re
import secrets
import sys
import unicodedata
from datetime import date
from pathlib import Path
from types import SimpleNamespace

_KARDEA = str(Path(__file__).resolve().parents[1] / "kardea" / "bin")
if _KARDEA not in sys.path:
    sys.path.append(_KARDEA)
import kardea_kanal_protokol as proto

VERZIA = 1
MAX_TELO = 32768
MAX_HLAVICKA = 1024
MAX_BALIK = 2097152
MAX_RADA = 33

UZOL_RE = re.compile(r"uzol-[b-df-hj-np-tv-xz]{10}")


class ChybaSiete(Exception):
    """Chyba pre človeka: čo sa stalo a čo má urobiť. `dovod` je krátky kód pre program."""

    def __init__(self, dovod: str, text: str):
        self.dovod = dovod
        super().__init__(text)


# --- tvary polí ----------------------------------------------------------------------------

_cislo, _jedno, _null, _objekt, _zoznam = (
    proto._cislo, proto._jedno, proto._null, proto._objekt, proto._zoznam)
_logicke = proto._logicke
UZOL = proto._vzor(UZOL_RE.pattern)
ID = proto.ODTLACOK
# Neviditeľné riadiace znaky a znaky, ktoré obracajú smer písma: človek by schválil iné, než vidí.
_ZAKAZANE_ZNAKY = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def _zakodovane(bajtov, dekoduj, koduj):
    """Presne jeden zápis tých istých bajtov. Bez toho by cudzí človek zmenil posledný znak podpisu,
    dostal iné id s platným podpisom a vyrobil dôkaz o rozdvojení, ktoré nenastalo."""
    def tvar(x):
        try:
            b = dekoduj(x) if isinstance(x, str) else b""
            return len(b) == bajtov and koduj(b) == x
        except ValueError:
            return False
    return tvar


def z_b64url(x: str) -> bytes:
    return base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))


KLUC = _zakodovane(32, z_b64url, proto.b64url)      # verejný kľúč Ed25519 aj kid
SOL = _zakodovane(16, z_b64url, proto.b64url)
PODPIS = _zakodovane(64, lambda x: base64.b64decode(x, validate=True),
                     lambda b: base64.b64encode(b).decode("ascii"))


def _text(najviac):
    return lambda x: (isinstance(x, str) and len(x) <= najviac and bool(x.strip())
                      and not _ZAKAZANE_ZNAKY.search(x))


def _riadok(najviac):
    text = _text(najviac)
    return lambda x: text(x) and "\n" not in x and "\t" not in x


def DEN(x) -> bool:
    try:
        return isinstance(x, str) and date.fromisoformat(x).isoformat() == x
    except ValueError:
        return False


def CAS(x) -> bool:
    return proto._cas(x) and x[13:] == ":00:00Z"


def _uzavierka(x) -> bool:
    return (isinstance(x, list) and len(x) == 2 and _cislo(0, proto.MAX_CISLO)(x[0])
            and (x[1] is None if x[0] == 0 else ID(x[1])))


CISLO = _cislo(1, proto.MAX_CISLO)
OD_NULY = _cislo(0, proto.MAX_CISLO)
SERIA = _cislo(1, 1000000)
PODPISY = _zoznam(0, MAX_RADA + 2, _objekt(kid=KLUC, sig=PODPIS))

TVAR_PREUKAZU = {
    "v": _cislo(1, 1), "uzol": UZOL, "podpisovy": KLUC, "sietovy": KLUC, "obnovovaci": KLUC,
    "hlas": _logicke, "rada": _logicke, "uschova": _logicke, "prezyvka": _null(_riadok(24)),
    "sol": SOL, "seria": SERIA, "od_uzavierky": OD_NULY, "plati_do": DEN,
    "vydavatel": lambda x: PODPISY(x) and len(x) >= 1}
TVAR_ZRUSENIA = {
    "v": _cislo(1, 1), "pokyn": _jedno("zrusenie"), "uzol": UZOL, "seria": SERIA,
    "od_uzavierky": OD_NULY, "podpisal": _jedno("obnovovaci", "centrala"), "sig": PODPIS}
TVAR_ODCHODU = {
    "v": _cislo(1, 1), "pokyn": _jedno("odchod"), "znacka": ID, "uzavierka": OD_NULY,
    "podpisal": _jedno("obnovovaci", "centrala"), "sig": PODPIS}

# --- telá podľa druhu ------------------------------------------------------------------------

_NALEZ = _objekt(
    kod=_jedno("osobny_udaj", "tajomstvo", "skodlivy_kod", "bezpecnost", "pevny_zaklad",
               "nepravdivy_popis", "vazna_chyba", "mensia_chyba", "licencia"),
    subor=_null(proto._vzor(r"[A-Za-z0-9._/-]{1,200}")), riadok=_null(_cislo(1, 1000000)))
_POZNATOK = {"nadpis": _riadok(120), "modul": proto.MODUL, "text": _text(MAX_TELO),
             "komu_pomoze": _riadok(300)}
# Čo ľudí trápi (docs/SIET.md, Čo zlepšiť ako prvé). Zoznam je pevný, vlastnými slovami sa doň nič napísať nedá.
TRAPENIA = ("opakovany_povel", "vratene_clovekom", "nerozumie", "nesplnene_zelanie", "dlha_odpoved", "otravne_upozornenie",
            "priznany_neuspech", "neozyva_sa")
PASMO = _cislo(1, 4)
MAX_TRAPENI, MAX_CIELOV = 8, 5
_TRAPENIE = {"druh": _jedno(*TRAPENIA), "modul": proto.MODUL}
_VYSLEDOK_HLASOVANIA = _objekt(
    hlasovanie=ID, navrh=_null(ID), vysledok=_jedno("prijate", "odporucane", "neprijate", "zrusene"),
    za=_cislo(0, MAX_RADA), proti=_cislo(0, MAX_RADA), vaha_za=OD_NULY, vaha_proti=OD_NULY)

TELA = {
    "poznatok": _POZNATOK,
    "odporucanie": _POZNATOK,
    "sprava": {"tema": _null(ID), "odpoved_na": _null(ID), "text": _text(MAX_TELO)},
    "riesenie": {
        "nazov": _riadok(120), "popis": _text(4000), "modul": proto.MODUL,
        "verzia": proto._vzor(r"[0-9]{1,4}(\.[0-9]{1,4}){2}"), "odtlacok": ID,
        "velkost": _cislo(1, MAX_BALIK), "licencia": proto._vzor(r"[A-Za-z0-9.+-]{1,40}"),
        "suhlas": proto._vzor(r"[0-9]{1,3}(\.[0-9]{1,3})?")},
    "hodnotenie": {
        "odtlacok": ID, "dni": lambda x: type(x) is int and x in (30, 90), "znamka": _cislo(1, 5),
        "dovod": _jedno("pomaha", "spolahlive", "jednoduche", "zlozite", "nespolahlive",
                        "nepotrebne", "ine")},
    "posudok": {
        "odtlacok": ID, "vysledok": _jedno("prijat", "vratit"), "nalezy": _zoznam(0, 50, _NALEZ),
        "rodina": proto.MODUL},
    "navrh": {
        "hlasovanie": _null(ID), "odtlacok": ID, "bezpecnostny": _logicke,
        "vec": _jedno("poznatok", "riesenie", "vetva", "vydanie", "rele", "preukaz", "pozastavenie",
                      "prevzatie", "centrala", "ciele", "ucinok")},
    "hlas": {
        "hlasovanie": ID, "navrh": ID, "uzavierka": ID, "hlas": _jedno("ano", "nie"),
        "dovod": _null(_jedno("bezpecnost", "sukromie", "chyba", "zhorsenie", "licencia",
                              "duplicita", "nejasne"))},
    "vetva": {
        "nazov": _riadok(60), "zakladatelia": _zoznam(3, MAX_RADA, UZOL),
        "podpisov": _cislo(2, MAX_RADA), "kluc": KLUC, "rozdiel": _text(4000)},
    "vymaz": {
        "zapis": ID, "dovod": _jedno("autor", "ziadost_osoby", "osobny_udaj", "tajomstvo",
                                     "nevhodny_obsah", "skodlivy_kod", "pravo")},
    "preveruje": {"zapis": ID},
    "vydanie": {
        "vetva": _null(ID), "verzia": proto.VERZIA, "odtlacok": ID,
        "zmeny": _zoznam(1, 10, _riadok(300)), "podpisy": PODPISY},
    "nasadenie": {"odtlacok": ID, "podarilo": _logicke, "kod": _null(proto.KOD)},
    "rozhodnutie": {
        "vec": ID, "uzol": _null(UZOL), "hlasy": _zoznam(0, MAX_RADA, ID),
        "vysledok": _jedno("prijate", "vratene", "skryte", "obnovene", "zrusene", "uznane",
                           "zamietnute", "pozastavene", "vylucene"),
        "dovod": _null(_jedno("bezpecnost", "osobny_udaj", "tajomstvo", "skodlivy_kod", "chyba",
                              "licencia", "nepravdivy_popis", "zneuzitie", "omyl", "pomohlo"))},
    "trapenie": {"verzia": proto.VERZIA, "polozky": _zoznam(0, MAX_TRAPENI, _objekt(**_TRAPENIE, pasmo=PASMO))},
    "ciele": {
        "meralo": CISLO,
        "ciele": _zoznam(1, MAX_CIELOV, _objekt(**_TRAPENIE, podiel=_cislo(1, 10000), pasmo=PASMO, splnene=_cislo(0, 9999),
                                                dolezity=_logicke))},
    "praca": {**_TRAPENIE, "stav": _jedno("beriem", "pustam", "hotovo"), "odtlacok": _null(ID)},
    # Ako sa domu osvedčil iný dom (dovera.py). Bez textu; null predošlé hodnotenie odvolá.
    "dovera": {"uzol": UZOL, "uroven": _null(_jedno("skodi", "sklamal", "pomohol", "osvedceny"))},
    "preukaz": {"preukaz": _objekt(**TVAR_PREUKAZU)},
    "zrusenie": {
        "pokyn": _objekt(**TVAR_ZRUSENIA),
        "dovod": _jedno("ukradnuty_kluc", "strateny_kluc", "zneuzitie", "ziadost")},
    "uzavierka": {
        "cislo": CISLO, "epocha": OD_NULY, "den": DEN, "predosla": _null(ID),
        "vydal": _jedno("centrala", "rada"), "koren": ID, "listov": OD_NULY,
        "hodnotenie": ID, "verzia_hodnotenia": _cislo(1, 1000),
        "hlasovania": _zoznam(0, 50, _VYSLEDOK_HLASOVANIA), "rada": _zoznam(0, MAX_RADA, KLUC),
        "odchody": _zoznam(0, 200, ID), "podpisy": PODPISY},
}
DRUHY = tuple(TELA)
# Sieť s jediným úsekom toto pole v uzávierke nemá, preto je na bajt rovnaká ako pred delením siete.
_CISLA_USEKOV = _zoznam(0, 4096, _cislo(0, 65535))
_USEKY = _objekt(bity=_cislo(0, 16), dalsie=_cislo(0, 16), vynechali=_CISLA_USEKOV, zrusene=_CISLA_USEKOV,
                 vinnici=_zoznam(0, 200, ID))
# Nesie ho len uzávierka rady, v ktorej si po roku ticha zvolila, kto povedie sieť.
_NASTUPCA = _objekt(navrh=ID, uzol=UZOL, pracovny=KLUC)


def _rozne(zoznam) -> bool:
    return len(set(zoznam)) == len(zoznam)


def _useky_sedia(t) -> bool:
    if "useky" not in t:
        return True
    u = t["useky"]
    return (0 < u["bity"] + u["dalsie"] and abs(u["bity"] - u["dalsie"]) <= 1
            and all(x == sorted(set(x)) for x in (u["vynechali"], u["zrusene"], u["vinnici"]))
            and (u["zrusene"] or not u["vinnici"])
            and all(x < 1 << u["bity"] for x in u["vynechali"])
            and (t["hodnotenie"] == t["koren"] if u["bity"] else not u["vynechali"]))


def _veci(polozky) -> list:
    return [(x["druh"], x["modul"]) for x in polozky]


# Čo sa nedá povedať o jednom poli: (druh, pole, na ktoré ukáže chyba, podmienka).
_SUVISLOSTI = (
    ("sprava", "odpoved_na", lambda t: t["odpoved_na"] is None or t["tema"] is not None),
    ("hlas", "dovod", lambda t: (t["dovod"] is None) == (t["hlas"] == "ano")),
    ("vetva", "zakladatelia", lambda t: _rozne(t["zakladatelia"])),
    ("vetva", "podpisov", lambda t: t["podpisov"] <= len(t["zakladatelia"])),
    ("vetva", "nazov", lambda t: "redimo domov" not in " ".join(t["nazov"].lower().split())),
    ("rozhodnutie", "dovod", lambda t: t["dovod"] != "pomohlo" or t["vysledok"] == "prijate"),
    # Jediné poradie: z poradia položiek by sa inak dalo čítať, čo dom hnevá najviac.
    ("trapenie", "polozky", lambda t: _veci(t["polozky"]) == sorted(set(_veci(t["polozky"])))),
    ("ciele", "ciele", lambda t: _rozne(_veci(t["ciele"])) and all(x["splnene"] < x["podiel"] for x in t["ciele"])),
    ("praca", "odtlacok", lambda t: (t["odtlacok"] is not None) == (t["stav"] == "hotovo")),
    ("uzavierka", "predosla", lambda t: (t["predosla"] is None) == (t["cislo"] == 1)),
    ("uzavierka", "rada", lambda t: _rozne(t["rada"])),
    ("uzavierka", "odchody", lambda t: _rozne(t["odchody"])),
    ("uzavierka", "useky", _useky_sedia),
    ("uzavierka", "nastupca", lambda t: "nastupca" not in t or t["vydal"] == "rada" and any(
        (h["navrh"], h["vysledok"]) == (t["nastupca"]["navrh"], "prijate") for h in t["hlasovania"])),
)


def nove_telo(polia: dict) -> dict:
    """Doplní náhodnú soľ, aby sa zmazaný text nedal uhádnuť z odtlačku."""
    return {**polia, "sol": proto.b64url(secrets.token_bytes(16))}


def skontroluj_telo(druh: str, telo) -> None:
    if not isinstance(druh, str) or druh not in TELA:
        raise proto.ChybaPola("druh")
    navyse = {k: v for k, v in (("useky", _USEKY), ("nastupca", _NASTUPCA))
              if druh == "uzavierka" and isinstance(telo, dict) and k in telo}
    proto._skontroluj({"sol": SOL, **TELA[druh], **navyse}, telo, "telo")
    for d, pole, plati in _SUVISLOSTI:
        if d == druh and not plati(telo):
            raise proto.ChybaPola(pole)
    if len(proto.canonical(telo)) > MAX_TELO:
        raise proto.ChybaPola("telo")


def id_uzavierky(telo: dict) -> str:
    """Odtlačok obsahu bez podpisov: podpisy pribúdajú, uzávierka je stále tá istá."""
    return proto.odtlacok({k: v for k, v in telo.items() if k != "podpisy"})


# --- podpis -----------------------------------------------------------------------------------


def vstup(nazov: str, x: dict, bez=("sig",)) -> bytes:
    """Podpisované bajty. Predpona nesie druh a verziu, preto podpis jednej veci neplatí pre inú."""
    return (f"redimo-domov-{nazov}/v{x['v']}\n".encode("ascii")
            + proto.canonical({k: v for k, v in x.items() if k not in bez}))


def podpis(par: proto.ParKlucov, bajty: bytes) -> str:
    return base64.b64encode(par.privatny.sign(bajty)).decode("ascii")


def podpis_sedi(verejny: str, sig: str, bajty: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if not KLUC(verejny) or not PODPIS(sig):
        return False
    try:
        Ed25519PublicKey.from_public_bytes(z_b64url(verejny)).verify(base64.b64decode(sig), bajty)
        return True
    except (InvalidSignature, ValueError):
        return False


@functools.lru_cache(maxsize=4096)
def kid(verejny: str) -> str:
    return proto.kid({"kty": "OKP", "crv": "Ed25519", "x": verejny})


# --- hlavička ---------------------------------------------------------------------------------

TVAR_HLAVICKY = {
    "v": _cislo(1, 1000), "uzol": UZOL, "kid": KLUC, "cislo": CISLO, "predosly": _null(ID),
    "uzavierka": _uzavierka, "cas": CAS, "druh": proto._vzor(r"[a-z_]{1,20}"), "telo_sha256": ID,
    "telo_bajtov": _cislo(2, MAX_TELO), "sig": PODPIS}


def hlavicka(druh: str, telo: dict, *, uzol, kid, cislo, predosly, uzavierka, cas) -> dict:
    """Hlavička bez podpisu. Podpisuje ju len podpisovač."""
    return {"v": 2 if druh == "dovera" else VERZIA, "uzol": uzol, "kid": kid, "cislo": cislo, "predosly": predosly,
            "uzavierka": list(uzavierka), "cas": cas, "druh": druh,
            "telo_sha256": proto.odtlacok(telo), "telo_bajtov": len(proto.canonical(telo))}


def znama(h: dict) -> bool:
    """Novšiu verziu uzol uloží a pošle ďalej, ale nevyhodnotí."""
    # Verzia 2 je rozšírením iba pre tento druh. Ostatné v2 sa ďalej prenášajú ako neznáme.
    return h["v"] <= VERZIA or (h["v"] == 2 and h.get("druh") == "dovera")


def skontroluj_hlavicku(h) -> None:
    """Presné polia. Novšia verzia smie polia pridať, význam ani podpis týchto nemení."""
    if not isinstance(h, dict):
        raise proto.ChybaPola("hlavicka")
    novsia = TVAR_HLAVICKY["v"](h.get("v")) and not znama(h)
    proto._skontroluj(TVAR_HLAVICKY, {k: v for k, v in h.items() if k in TVAR_HLAVICKY} if novsia
                      else h, "hlavicka")
    if h["druh"] == "dovera" and h["v"] == 1:
        raise proto.ChybaPola("v")
    if not novsia and h["druh"] not in TELA:
        raise proto.ChybaPola("druh")
    if (h["predosly"] is None) != (h["cislo"] == 1):
        raise proto.ChybaPola("predosly")
    if len(proto.canonical(h)) > MAX_HLAVICKA:
        raise proto.ChybaPola("hlavicka")


def podpis_zapis(h: dict, par: proto.ParKlucov) -> dict:
    return {**h, "sig": podpis(par, vstup("siet", h))}


def over_zapis(h: dict, verejny: str) -> bool:
    """Podpis patrí kľúču, ktorý hlavička uvádza."""
    return kid(verejny) == h["kid"] and podpis_sedi(verejny, h["sig"], vstup("siet", h))


def id_zapisu(h: dict) -> str:
    return proto.odtlacok(h)


def telo_patri(h: dict, telo) -> bool:
    try:
        bajty = proto.canonical(telo)
    except proto.ChybaProtokolu:
        return False
    return len(bajty) == h["telo_bajtov"] and hashlib.sha256(bajty).hexdigest() == h["telo_sha256"]


def spomenute(telo) -> set:
    """Kódy uzlov kdekoľvek v tele, aj v texte a v novšej verzii: podľa nich telo zmizne s uzlom."""
    return set(UZOL_RE.findall(proto.canonical(telo).decode("utf-8").lower()))


# --- osobné údaje a tajomstvá -------------------------------------------------------------------

TEXTOVE_POLIA = frozenset(("nadpis", "text", "komu_pomoze", "nazov", "popis", "rozdiel", "zmeny",
                           "prezyvka", "subor"))


def _na_kontrolu(x, pole=""):
    """(pole, text) okrem kľúčov, podpisov a odtlačkov: náhodné znaky v nich vyzerajú ako telefón."""
    if isinstance(x, str):
        if pole in TEXTOVE_POLIA or not any(tvar(x) for tvar in (ID, KLUC, SOL, PODPIS)):
            yield pole, x
    elif isinstance(x, (list, dict)):
        for k, h in x.items() if isinstance(x, dict) else ((pole, h) for h in x):
            yield from _na_kontrolu(h, k)


@functools.lru_cache(maxsize=2)
def _kontrola_kanala(mena=None):
    """Tá istá kontrola, akou prejde každá správa kanála. `mena` je vzor mien z profilu domácnosti, ktorá zápis píše; pri cudzom
    zápise ho niet."""
    import kardea_kanal as kanal

    class Kontrola(kanal.Kanal):
        def __init__(self):
            self._mena, self._modul_kontroly = mena, None
            self.nastavenie = SimpleNamespace(cesta_kontroly=kanal.Nastavenie.cesta_kontroly)
    return Kontrola(), kanal.ChybaKanala


def skontroluj_udaje(telo, mena=None) -> None:
    """Nález pomenuje pole, nie hodnotu. Nedostupná kontrola nie je čistý výsledok."""
    kontrola, chyba = _kontrola_kanala(mena)
    for pole, text in _na_kontrolu(telo):
        try:
            kontrola.skontroluj_udaje({pole: unicodedata.normalize("NFC", text)})
        except chyba as e:
            if e.druh == "nastavenie":
                raise
            raise ChybaSiete("udaje", f"V poli {pole} je osobný údaj alebo tajomstvo ({e.druh}). "
                             "Odstráňte ho a zápis pripravte znova.") from None


# --- správy sieťovým kľúčom ---------------------------------------------------------------------

_SPOLOCNE = {"v": _cislo(1, 1), "uzol": UZOL, "kid": KLUC, "uzavierka": _uzavierka, "sig": PODPIS}
TVAR_TEPU = {**_SPOLOCNE, "verzia": proto.VERZIA, "cas": CAS}
TVAR_POTVRDENKY = {**_SPOLOCNE, "predmet": lambda x: UZOL(x) or ID(x), "cislo": OD_NULY,
                   "id": _null(ID), "vyzva": _null(SOL)}
TVAR_NAMIETKY = {"v": _cislo(1, 1), "uzol": UZOL, "kid": KLUC, "suhrn": ID,
                 "namietka": lambda x: isinstance(x, dict), "sig": PODPIS}


def _podpisana(nazov, sprava, par):
    sprava = {"v": 1, **sprava, "kid": par.kid}
    return {**sprava, "sig": podpis(par, vstup(nazov, sprava))}


def tep(par, *, uzol, verzia, uzavierka, cas) -> dict:
    return _podpisana("tep", {"uzol": uzol, "verzia": verzia, "uzavierka": list(uzavierka),
                              "cas": cas}, par)


def potvrdenka(par, *, uzol, predmet, uzavierka, cislo=0, id=None, vyzva=None) -> dict:
    """„Mám“: celý denník uzla `predmet` po `cislo`, alebo balík s odtlačkom `predmet`."""
    return _podpisana("potvrdenka", {"uzol": uzol, "predmet": predmet, "cislo": cislo, "id": id,
                                     "uzavierka": list(uzavierka), "vyzva": vyzva}, par)


def namietka(par, *, uzol, suhrn, namietka) -> dict:
    """Člen úseku namieta súhrn s odtlačkom `suhrn`; obsah pozri useky.posud_namietku."""
    return _podpisana("namietka", {"uzol": uzol, "suhrn": suhrn, "namietka": namietka}, par)


def skontroluj_potvrdenku(p) -> None:
    proto._skontroluj(TVAR_POTVRDENKY, p, "potvrdenka")
    if (p["id"] is None) != (p["cislo"] == 0) or (p["cislo"] and not UZOL(p["predmet"])):
        raise proto.ChybaPola("cislo")


def over_spravu(nazov: str, sprava: dict, sietovy: str) -> bool:
    return kid(sietovy) == sprava["kid"] and podpis_sedi(sietovy, sprava["sig"], vstup(nazov, sprava))


# --- strom odtlačkov uzávierky --------------------------------------------------------------------
# Listy sú zoradené podľa svojho odtlačku, nie podľa kódu uzla. Po odchode uzla ostane z listu len
# odtlačok, a poradie aj koreň sa preto dajú spočítať ďalej. List a uzol stromu majú inú predponu.

_LIST = b"redimo-domov-strom-list/v1\n"
_VNUTRO = b"redimo-domov-strom-uzol/v1\n"
_PRAZDNY = hashlib.sha256(b"redimo-domov-strom-prazdny/v1\n").hexdigest()


def list_stromu(sol: str, uzol: str, cislo: int, id: str) -> str:
    return hashlib.sha256(_LIST + proto.canonical([sol, uzol, cislo, id])).hexdigest()


def _spoj(lavy: str, pravy: str) -> str:
    return hashlib.sha256(_VNUTRO + bytes.fromhex(lavy) + bytes.fromhex(pravy)).hexdigest()


def _delenie(n: int) -> int:
    """Najväčšia mocnina dvoch menšia než n, ako v RFC 6962."""
    return 1 << ((n - 1).bit_length() - 1)


def _koren(h):
    if len(h) == 1:
        return h[0]
    k = _delenie(len(h))
    return _spoj(_koren(h[:k]), _koren(h[k:]))


def koren(listy) -> str:
    h = sorted(set(listy))
    return _koren(h) if h else _PRAZDNY


def _cesta(h, i):
    if len(h) == 1:
        return []
    k = _delenie(len(h))
    return _cesta(h[:k], i) + [_koren(h[k:])] if i < k else _cesta(h[k:], i - k) + [_koren(h[:k])]


def dokaz(listy, list_: str) -> dict:
    """Dôkaz, že list do stromu patrí; `cesta` ide od listu ku koreňu."""
    h = sorted(set(listy))
    if list_ not in h:
        raise ChybaSiete("strom", "Tento zápis v uzávierke nie je. Skúste novšiu uzávierku.")
    i = h.index(list_)
    return {"poradie": i, "listov": len(h), "cesta": _cesta(h, i)}


TVAR_DOKAZU = _objekt(poradie=OD_NULY, listov=_cislo(1, 1 << 32), cesta=_zoznam(0, 33, ID))


def STVORICA(x) -> bool:
    """[sol, uzol, číslo, id] – z čoho sa počíta list."""
    return (isinstance(x, list) and len(x) == 4
            and all(tvar(h) for tvar, h in zip((SOL, UZOL, CISLO, ID), x)))


TVAR_DOKAZU_KONCA = _objekt(uzavierka=CISLO, list=STVORICA, dokaz=TVAR_DOKAZU)


def _mapa(hodnota):
    return lambda x: isinstance(x, dict) and all(UZOL(k) and hodnota(h) for k, h in x.items())


TVAR_SUHRNU = _objekt(
    uzavierka=_uzavierka, poverenia=ID, preukazy=_mapa(ID), odchody=ID, odtlacok=ID,
    denniky=_mapa(lambda x: isinstance(x, list) and len(x) == 2 and CISLO(x[0]) and ID(x[1])))


def _z_cesty(h, i, n, cesta):
    if n == 1 or not cesta:
        return h if n == 1 and not cesta else None
    k, brat = _delenie(n), cesta[-1]
    vnutri = _z_cesty(h, i, k, cesta[:-1]) if i < k else _z_cesty(h, i - k, n - k, cesta[:-1])
    if vnutri is None:
        return None
    return _spoj(vnutri, brat) if i < k else _spoj(brat, vnutri)


def over_dokaz(koren_: str, list_: str, d) -> bool:
    return (TVAR_DOKAZU(d) and ID(list_) and d["poradie"] < d["listov"]
            and _z_cesty(list_, d["poradie"], d["listov"], d["cesta"]) == koren_)
