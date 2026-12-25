"""Členstvo ľudí v domácnostiach a domáca skupina: podpísané listiny (docs/CLENOVIA.md).

Domácnosť je reťaz listín od zakladacej. Kto má jej kópiu, overí si práva sám, bez siete aj centrály.
Listiny podpisuje človek prístupovým kľúčom v zariadení (WebAuthn): výzva je odtlačok listiny. Kto prístupový
kľúč nemá, potvrdí ju v aplikácii Home Assistant a podpíše ju za neho kľúč domu, ktorý drží podpisovač uzla.
Bez potvrdenia človeka platí len obnovovací kód domácnosti. Čisté funkcie bez siete, databázy a hodín, čas
dostanú od volajúceho.

  dom.novy(druh, kedy, …), vyzva(zaznam, predosla)   čo má človek potvrdiť
  zloz(zaznam, predosla, odpoved)                    hotová listina z odpovede zariadenia
  verejny_domu(kluc), text_domu(vyzva)               kľúč domu a presné bajty, ktoré podpisuje
  Domacnost(listiny, uzol), dom.prijmi(l, teraz)     overená reťaz a jej ďalšia listina
  dom.rad(kto, kedy, (druh, polia), …)               viac listín jednej zmeny, preverených pred podpisom
  dom.smie(človek, čo, kde, kedy)                    právo, len na uzle, kde domácnosť beží
  Skupina(číslo, domy, listiny, suhlasy)             domáca skupina
  skupina.smie_vymenit(dom, dom, položka, človek, kedy)

Listiny sa nikdy nezverejňujú: do denníka siete nepatria a majú vlastnú predponu podpisu.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import re
import secrets
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Protocol

from . import preukaz as pr
from . import zapis
from .zapis import ChybaSiete, proto

# --- práva (spoločný tvar s portálom, názvy sa nemenia) ----------------------------------------------

ULOHY = ("vlastnik", "dospely", "dieta", "host", "technik")
PRAVA = ("ovladat", "vidiet", "kurenie", "kamery", "budik", "zariadenia", "plan", "rutiny", "clenovia",
         "dom", "citlive", "skupina", "vymaz")
PREDVOLENE = {
    "vlastnik": frozenset(PRAVA),
    "dospely": frozenset(("ovladat", "vidiet", "kurenie", "kamery", "budik", "citlive")),
    "dieta": frozenset(("ovladat", "vidiet", "budik")),
    "host": frozenset(("vidiet",)),
    "technik": frozenset(("vidiet", "zariadenia", "dom"))}
_LEN_VLASTNIK = frozenset(("clenovia", "skupina", "vymaz"))
# Čo sa danej úlohe nedá ani jednotlivo pridať.
NIKDY = {
    "vlastnik": frozenset(), "dospely": _LEN_VLASTNIK, "host": _LEN_VLASTNIK,
    "dieta": _LEN_VLASTNIK | {"kamery", "kurenie", "zariadenia", "dom", "citlive"},
    "technik": _LEN_VLASTNIK | {"kamery", "citlive"}}
IZBOVE = frozenset(("ovladat", "vidiet", "kurenie", "kamery", "citlive", "zariadenia"))
POTVRDIT = frozenset(("citlive",))      # vždy ešte potvrdiť na telefóne
# Osobitné `kde`; dvojbodka v id miestnosti byť nemôže.
LUDIA = "udaje:ludia"                   # vidiet: údaje o ľuďoch, hosť a technik nikdy
OPRAVY = "dom:opravy"                   # dom: jediná časť správy domu, ktorú má technik

# --- položky domácej skupiny ---------------------------------------------------------------------------

SPOLOCNE = frozenset((
    "stav", "poplachy", "pritomnost", "kamery_udalosti", "merania", "spotreba", "zariadenia", "poruchy",
    "verzie", "stav_zaloh", "zaloha", "rutiny", "automatizacie", "nastavenia", "vety", "pamat",
    "poucenia", "riesenia", "spolupraca"))
OSOBNE = frozenset(("o_cloveku", "oslovenie", "kalendar", "budiky"))
NEVYMIENA_SA = frozenset(("hesla", "kluce", "obraz"))

# --- lehoty ------------------------------------------------------------------------------------------------

ODCHYLKA = timedelta(minutes=10)        # o koľko sa smie čas novej listiny líšiť od hodín uzla
POZVANKA = timedelta(days=7)
STARA_ADRESA = timedelta(days=30)       # dokedy starý kľúč pridá nový na novej adrese
OSOBNE_PO_POZVANKE = timedelta(days=7)  # kľúč od správcu dovtedy neotvorí osobné veci
VYMAZ_PO_ODCHODE = timedelta(days=30)


def posun(cas: str, o: timedelta) -> str:
    return (datetime.fromisoformat(cas[:-1] + "+00:00") + o).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- čísla a tvary ---------------------------------------------------------------------------------------


def _cislo_z(predpona: str, odtlacok: bytes) -> str:
    return predpona + base64.b32encode(odtlacok).decode("ascii").lower()[:20]


def nahodne_cislo(predpona: str) -> str:
    """Číslo pozvaného človeka (`o_`), jeho zariadenie ešte kľúč nemá."""
    return _cislo_z(predpona, secrets.token_bytes(32))


def _b64(najviac):
    """base64url bez výplne, jediný platný zápis tých istých bajtov."""
    def tvar(x):
        try:
            return (isinstance(x, str) and 0 < len(x) <= najviac
                    and proto.b64url(zapis.z_b64url(x)) == x)
        except ValueError:
            return False
    return tvar


@functools.lru_cache(maxsize=1024)
def _verejny(spki: str):
    """Verejný kľúč: zariadenia P-256 (ES256) alebo RSA (RS256, staršie Windows Hello), domu Ed25519, inak None."""
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
    try:
        der = zapis.z_b64url(spki)
        k = s.load_der_public_key(der)
        rovnaky = k.public_bytes(s.Encoding.DER, s.PublicFormat.SubjectPublicKeyInfo) == der
    except (ValueError, UnsupportedAlgorithm):
        return None
    p256 = isinstance(k, ec.EllipticCurvePublicKey) and isinstance(k.curve, ec.SECP256R1)
    velky = isinstance(k, rsa.RSAPublicKey) and 2048 <= k.key_size <= 4096
    return k if rovnaky and (p256 or velky or isinstance(k, ed25519.Ed25519PublicKey)) else None


def verejny_domu(kluc) -> str:
    """Verejná časť kľúča domu (Ed25519) v tvare, v akom je v listine."""
    from cryptography.hazmat.primitives import serialization as s
    return proto.b64url(kluc.public_key().public_bytes(s.Encoding.DER, s.PublicFormat.SubjectPublicKeyInfo))


def text_domu(vyzva_: bytes) -> bytes:
    """Čo podpisuje kľúč domu. Predpona oddeľuje potvrdenia ľudí od všetkého ostatného, čo uzol podpisuje."""
    return b"redimo-domov-kluc-domu/v1\n" + vyzva_


_ADRESA_RE = re.compile(r"(?=[^:]{1,253}(?::|$))(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
                        r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?(?::([1-9][0-9]{0,4}))?")


def ADRESA(x) -> bool:
    """Meno a nepovinný port. Prístupový kľúč nefunguje s číselnou adresou; port 443 sa nepíše."""
    m = _ADRESA_RE.fullmatch(x) if isinstance(x, str) else None
    return m is not None and (m[1] is None or (int(m[1]) <= 65535 and m[1] != "443"))


_jedno, _null, _logicke = proto._jedno, proto._null, proto._logicke
DOMACNOST, OSOBA, SKUPINA = (proto._vzor(p + r"_[a-z2-7]{20}") for p in "dos")
MIESTNOST = proto._vzor(r"[a-z0-9_]{2,24}")
CAS = proto._cas
STAV = _jedno("plati", "zrusene")
KID = zapis.KLUC
_SPKI = _b64(800)
_DVOJICA = proto._objekt(verejny=lambda x: _SPKI(x) and _verejny(x) is not None, adresa=_null(ADRESA))


def KLUC_ZARIADENIA(x) -> bool:
    """`{verejny, adresa}`. Prístupový kľúč patrí k adrese, kľúč domu (Ed25519) žiadnu nemá."""
    from cryptography.hazmat.primitives.asymmetric import ed25519
    return _DVOJICA(x) and isinstance(_verejny(x["verejny"]), ed25519.Ed25519PublicKey) == (x["adresa"] is None)


def _prava(x) -> bool:
    return isinstance(x, dict) and all(k in PRAVA and _logicke(h) for k, h in x.items())


def _miestnosti(x) -> bool:
    return proto._zoznam(0, 200, MIESTNOST)(x) and len(set(x)) == len(x)


# Záznam členstva je presne spoločný tvar s portálom, preto ako jediný nemá pole `druh`.
_CLENSTVO = {
    "domacnost": DOMACNOST, "cislo": zapis.CISLO, "osoba": OSOBA, "uloha": _jedno(*ULOHY),
    "prava": _prava, "miestnosti": _null(_miestnosti), "od": _null(CAS), "do": _null(CAS),
    "stav": _jedno("plati", "zrusene", "pozastavene"), "kto": OSOBA, "kedy": CAS}
_OSTATNE = {
    "zalozenie": {"domacnost": _null(DOMACNOST), "cislo": zapis.OD_NULY, "osoba": OSOBA,
                  "kluc": KLUC_ZARIADENIA, "obnova": zapis.KLUC, "uzol": zapis.UZOL, "sol": zapis.SOL},
    "prijatie": {"domacnost": DOMACNOST, "osoba": OSOBA, "ponuka": zapis.ID, "obnova": _null(zapis.KLUC)},
    "zakladatel": {"domacnost": DOMACNOST, "osoba": OSOBA},
    "novy_kod": {"domacnost": DOMACNOST, "obnova": zapis.KLUC},
    "pozvanka": {"domacnost": DOMACNOST, "osoba": OSOBA, "kod": zapis.ID, "do": CAS},
    "kluc": {"domacnost": DOMACNOST, "osoba": OSOBA, "kluc": KLUC_ZARIADENIA, "kod": _null(zapis.SOL)},
    "kluc_koniec": {"domacnost": DOMACNOST, "osoba": OSOBA, "kluc": KID},
    "obnova": {"domacnost": DOMACNOST, "osoba": OSOBA, "kluc": KLUC_ZARIADENIA, "obnova": zapis.KLUC},
    "umiestnenie": {"domacnost": DOMACNOST, "cislo": zapis.CISLO, "uzol": zapis.UZOL,
                    "adresa": _null(ADRESA)},
    "skupina": {"domacnost": DOMACNOST, "skupina": lambda x: x in (None, "nova") or SKUPINA(x)},
    "polozka": {"domacnost": DOMACNOST, "polozka": _jedno(*sorted(SPOLOCNE | OSOBNE)),
                "zapnute": _logicke, "osoba": _null(OSOBA)},
    "dom_skupiny": {"skupina": SKUPINA, "domacnost": DOMACNOST, "suhlas": zapis.ID, "stav": STAV},
    "moj_dom": {"osoba": OSOBA, "z": DOMACNOST, "do": DOMACNOST, "cislo": zapis.CISLO, "stav": STAV}}
TVARY = {"clenstvo": _CLENSTVO,
         **{d: {"druh": _jedno(d), **polia, "kedy": CAS} for d, polia in _OSTATNE.items()}}
_TVAR_PODPISU = {
    "v": proto._cislo(1, 1), "predosla": _null(zapis.ID), "kluc": KID, "klient": _null(_b64(4096)),
    "overovac": _null(_b64(2048)), "sig": _b64(1024)}


def _druh(zaznam) -> str:
    return zaznam.get("druh", "clenstvo")


def _over_zaznam(z) -> None:
    druh = _druh(z) if isinstance(z, dict) else None
    if not isinstance(druh, str) or druh not in TVARY or (druh == "clenstvo" and "druh" in z):
        raise ChybaSiete("tvar", "Tento druh listiny program nepozná. Najprv ho aktualizujte.")
    pr._over_tvar(TVARY[druh], z, "listina")
    if druh == "clenstvo" and z["stav"] != "zrusene":
        _over_ulohu(z)


def _over_ulohu(z) -> None:
    uloha = z["uloha"]
    if uloha == "vlastnik" and (z["prava"] or any(z[k] is not None for k in ("miestnosti", "od", "do"))):
        raise ChybaSiete("vlastnik", "Správca má všetky práva, všetky miestnosti a žiadny koniec. Na "
                         "obmedzený prístup zvoľte inú úlohu.")
    if uloha in ("host", "technik") and z["do"] is None:
        raise ChybaSiete("platnost", "Hosť aj technik musia mať koniec platnosti. Doplňte ho.")
    if z["od"] and z["do"] and z["do"] <= z["od"]:
        raise ChybaSiete("platnost", "Koniec platnosti musí byť po začiatku. Opravte ho.")
    if any(ano and p in NIKDY[uloha] for p, ano in z["prava"].items()):
        raise ChybaSiete("pravo", "Toto právo sa pri tejto úlohe pridať nedá. Zvoľte inú úlohu.")


# --- listina a jej podpis -----------------------------------------------------------------------------------


def _vstup(zaznam: dict, predosla) -> bytes:
    return zapis.vstup("listina", {"v": 1, "predosla": predosla, "zaznam": zaznam})


def vyzva(zaznam: dict, predosla) -> bytes:
    """32 bajtov, ktoré dostane zariadenie ako `challenge`. Rovnaké bajty sú id listiny."""
    return hashlib.sha256(_vstup(zaznam, predosla)).digest()


def id_listiny(listina: dict) -> str:
    """Bez podpisu: ten istý obsah sa dá podpísať viackrát a je to stále tá istá listina."""
    zaznam, p = rozober(listina)
    return vyzva(zaznam, p["predosla"]).hex()


def zloz(zaznam: dict, predosla, odpoved: dict) -> dict:
    """`odpoved` zariadenia je `{kluc, klient, overovac, sig}`, všetko base64url."""
    return {**zaznam, "podpis": {"v": 1, "predosla": predosla, **odpoved}}


def podpis_kodom(zaznam: dict, predosla, par: proto.ParKlucov) -> dict:
    """Listina `obnova` podpísaná kľúčom z obnovovacieho kódu domácnosti."""
    sig = proto.b64url(base64.b64decode(zapis.podpis(par, _vstup(zaznam, predosla))))
    return zloz(zaznam, predosla, {"kluc": par.kid, "klient": None, "overovac": None, "sig": sig})


def rozober(listina) -> tuple:
    """(záznam, podpis) so skontrolovaným tvarom."""
    if not isinstance(listina, dict) or "podpis" not in listina:
        raise ChybaSiete("tvar", "Listina nemá podpis.")
    zaznam = {k: v for k, v in listina.items() if k != "podpis"}
    _over_zaznam(zaznam)
    pr._over_tvar(_TVAR_PODPISU, listina["podpis"], "podpis")
    return zaznam, listina["podpis"]


@functools.lru_cache(maxsize=1024)
def id_kluca(verejny: str) -> str:
    return proto.b64url(hashlib.sha256(zapis.z_b64url(verejny)).digest())


def cislo_osoby(verejny: str) -> str:
    """Číslo človeka, ktorý zakladá domácnosť a ešte žiadne nemá: z odtlačku jeho prvého kľúča."""
    return _cislo_z("o_", hashlib.sha256(zapis.z_b64url(verejny)).digest())


def _klient_sedi(klient: bytes, adresa: str, vyzva_: bytes) -> bool:
    try:
        k = proto.nacitaj_volne(klient.decode("utf-8"))
    except (proto.ChybaProtokolu, UnicodeDecodeError):
        return False
    return (isinstance(k, dict) and k.get("type") == "webauthn.get"
            and k.get("challenge") == proto.b64url(vyzva_) and k.get("origin") == f"https://{adresa}"
            and k.get("crossOrigin", False) is False)


def _podpis_domu_sedi(verejny: str, vyzva_: bytes, p: dict) -> bool:
    from cryptography.exceptions import InvalidSignature
    if p["klient"] is not None or p["overovac"] is not None:
        return False
    try:
        _verejny(verejny).verify(zapis.z_b64url(p["sig"]), text_domu(vyzva_))
        return True
    except InvalidSignature:
        return False


def over_potvrdenie(verejny: str, adresa, vyzva_: bytes, p: dict) -> bool:
    """Odpoveď WebAuthn patrí kľúču, adrese aj výzve a človek sa pri nej overil odtlačkom, tvárou alebo
    kódom zariadenia. Počítadlo sa neporovnáva: kľúč zálohovaný medzi telefónmi ho má nulové. Kľúč domu
    adresu nemá a podpíše len výzvu; že ju človek naozaj potvrdil, zaručuje počítač domu."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding
    if p["kluc"] != id_kluca(verejny):
        return False
    if adresa is None:
        return _podpis_domu_sedi(verejny, vyzva_, p)
    if p["klient"] is None or p["overovac"] is None:
        return False
    klient, overovac, sig = (zapis.z_b64url(p[k]) for k in ("klient", "overovac", "sig"))
    rp = hashlib.sha256(adresa.split(":")[0].encode("ascii")).digest()
    if len(overovac) < 37 or overovac[:32] != rp or overovac[32] & 5 != 5:      # prítomný a overený
        return False
    kluc, data = _verejny(verejny), overovac + hashlib.sha256(klient).digest()
    ako = ((ec.ECDSA(hashes.SHA256()),) if isinstance(kluc, ec.EllipticCurvePublicKey)
           else (padding.PKCS1v15(), hashes.SHA256()))
    try:
        kluc.verify(sig, data, *ako)
    except InvalidSignature:
        return False
    return _klient_sedi(klient, adresa, vyzva_)


def _over_podpis(kluc: "Kluc", zaznam, p) -> None:
    if not over_potvrdenie(kluc.verejny, kluc.adresa, vyzva(zaznam, p["predosla"]), p):
        raise ChybaSiete("podpis", "Podpis k tejto listine nepatrí, preto sa neprijala. Potvrďte ju znova.")


# --- stav domácnosti -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Clen:
    zaznam: dict
    vstup: str              # odkedy je členom bez zrušenia
    prijal: bool = False    # správu prijal; dovtedy má práva dospelého


@dataclass(frozen=True)
class Kluc:
    osoba: str
    verejny: str
    adresa: str | None      # None je kľúč domu
    od: str
    od_spravcu: bool = False    # vznikol pozvánkou alebo kódom, hoci človek už kľúč mal


@dataclass(frozen=True)
class Stav:
    """Čo platí po poslednej listine. Zmena je vždy nový objekt."""
    domacnost: str
    zakladatel: str
    obnova: str
    uzol: str
    adresa: str | None                              # None: dom nemá vlastnú internetovú adresu
    kedy: str
    cislo: int                                      # posledné číslo členstva
    umiestnenie: int = 1
    presun: str = ""                                # kedy sa naposledy zmenila adresa
    clenovia: dict = field(default_factory=dict)    # osoba -> Clen
    kluce: dict = field(default_factory=dict)       # kid -> Kluc
    pouzite: frozenset = frozenset()                # každý kľúč, ktorý tu kedy bol
    mali_kluc: frozenset = frozenset()              # osoby, ktoré tu už kľúč mali
    s_pristupovym: frozenset = frozenset()          # osoby, ktorým kľúč domu vráti už len obnovovací kód
    pozvanky: dict = field(default_factory=dict)    # osoba -> (odtlačok kódu, do)
    ponuky: dict = field(default_factory=dict)      # osoba -> id listiny, ktorou má prijať správu
    ponuka_zakladatela: tuple | None = None         # (osoba, id listiny)
    skupina: tuple | None = None                    # (číslo skupiny, id súhlasu domu)
    skupina_kedy: str = ""
    vypnute: frozenset = frozenset()                # položky, ktoré dom so skupinou nevymieňa
    bez_pritomnosti: frozenset = frozenset()        # kto nezdieľa, či je doma
    treba_novy_kod: bool = False                    # odišiel správca, ktorý mohol kód poznať

    def uloha(self, osoba: str, kedy: str):
        """Úloha, ktorá v danej chvíli platí, alebo None."""
        c = self.clenovia.get(osoba)
        if c is None or c.zaznam["stav"] != "plati" or (c.zaznam["od"] or "") > kedy or (c.zaznam["do"] or "9") <= kedy:
            return None
        return "dospely" if c.zaznam["uloha"] == "vlastnik" and not c.prijal else c.zaznam["uloha"]

    def spravcovia(self) -> set:
        """Kto správu prijal a nie je pozastavený."""
        return {o for o, c in self.clenovia.items() if c.prijal and c.zaznam["stav"] == "plati"}


def _bez(slovnik: dict, *kluce) -> dict:
    return {k: v for k, v in slovnik.items() if k not in kluce}


def _len_vlastnik(s: Stav, kto: str, kedy: str) -> None:
    if s.uloha(kto, kedy) != "vlastnik":
        raise ChybaSiete("pravo", "Toto smie len správca domácnosti. Požiadajte ho.")


# --- čo ktorá listina zmení ------------------------------------------------------------------------------------
# Každá funkcia dostane stav, záznam, číslo človeka, ktorý podpísal, a id listiny. Podpis je už overený.


def _odoberie_spravu(s: Stav, z: dict) -> bool:
    """Skontroluje, či sa správa smie odobrať alebo pozastaviť; vráti, či to listina naozaj robí."""
    if z["osoba"] not in s.spravcovia() or (z["stav"] == "plati" and z["uloha"] == "vlastnik"):
        return False
    if s.spravcovia() == {z["osoba"]}:
        raise ChybaSiete("posledny", "Toto je posledný správca. Najprv pridajte ďalšieho a odovzdajte mu "
                         "zakladateľstvo.")
    if z["osoba"] == s.zakladatel:
        raise ChybaSiete("zakladatel", "Zakladateľa nemôže nikto odobrať, pozastaviť ani mu znížiť úlohu. Najprv musí "
                         "zakladateľstvo sám odovzdať a nový ho prijať.")
    return True


def _clenstvo(s: Stav, z: dict, kto: str, id: str) -> Stav:
    _len_vlastnik(s, kto, z["kedy"])
    if z["kto"] != kto:
        raise ChybaSiete("kto", "Listina uvádza iného správcu, než ktorý ju podpísal.")
    if z["cislo"] != s.cislo + 1:
        raise ChybaSiete("cislo", "Medzitým pribudla iná zmena členov. Potvrďte túto znova.")
    osoba, stary = z["osoba"], s.clenovia.get(z["osoba"])
    odchadza = _odoberie_spravu(s, z)
    s = replace(s, cislo=z["cislo"], ponuky=_bez(s.ponuky, osoba),
                treba_novy_kod=s.treba_novy_kod or odchadza)
    if odchadza and s.ponuka_zakladatela and s.ponuka_zakladatela[0] == osoba:
        s = replace(s, ponuka_zakladatela=None)
    if z["stav"] == "zrusene":
        return replace(s, clenovia=_bez(s.clenovia, osoba), pozvanky=_bez(s.pozvanky, osoba),
                       kluce={i: k for i, k in s.kluce.items() if k.osoba != osoba},
                       bez_pritomnosti=s.bez_pritomnosti - {osoba})
    vlastnik = z["uloha"] == "vlastnik"
    novy = Clen(z, stary.vstup if stary else z["kedy"], vlastnik and bool(stary and stary.prijal))
    if vlastnik and not novy.prijal and z["stav"] == "plati":
        s = replace(s, ponuky={**s.ponuky, osoba: id})
    return replace(s, clenovia={**s.clenovia, osoba: novy})


def _prijatie(s: Stav, z: dict, kto: str, id: str) -> Stav:
    if z["osoba"] == kto and z["obnova"] is None and s.ponuky.get(kto) == z["ponuka"]:
        return replace(s, ponuky=_bez(s.ponuky, kto),
                       clenovia={**s.clenovia, kto: replace(s.clenovia[kto], prijal=True)})
    if z["osoba"] == kto and s.ponuka_zakladatela == (kto, z["ponuka"]):
        if z["obnova"] in (None, s.obnova):
            raise ChybaSiete("kod", "Nový zakladateľ si musí vytvoriť nový obnovovací kód domácnosti.")
        return replace(s, zakladatel=kto, obnova=z["obnova"], ponuka_zakladatela=None, treba_novy_kod=False)
    raise ChybaSiete("ponuka", "Táto ponuka už neplatí. Požiadajte správcu o novú.")


def _zakladatel(s: Stav, z: dict, kto: str, id: str) -> Stav:
    if kto != s.zakladatel:
        raise ChybaSiete("zakladatel", "Zakladateľstvo smie odovzdať len zakladateľ.")
    if z["osoba"] == kto or z["osoba"] not in s.spravcovia():
        raise ChybaSiete("zakladatel", "Zakladateľom sa môže stať len iný správca, ktorý už správu prijal.")
    return replace(s, ponuka_zakladatela=(z["osoba"], id))


def _novy_kod(s: Stav, z: dict, kto: str, id: str) -> Stav:
    if kto != s.zakladatel:
        raise ChybaSiete("zakladatel", "Obnovovací kód mení len zakladateľ, lebo kód otvorí aj jeho prístup.")
    if z["obnova"] == s.obnova:
        raise ChybaSiete("kod", "Toto je doterajší kód. Vytvorte nový.")
    return replace(s, obnova=z["obnova"], treba_novy_kod=False)


def _len_svoje_zakladatel(s: Stav, osoba: str, kto: str) -> None:
    if osoba == s.zakladatel and kto != osoba:
        raise ChybaSiete("zakladatel", "Prístup zakladateľa mení len on sám alebo obnovovací kód.")


def _pozvanka(s: Stav, z: dict, kto: str, id: str) -> Stav:
    _len_vlastnik(s, kto, z["kedy"])
    _len_svoje_zakladatel(s, z["osoba"], kto)
    if z["osoba"] not in s.clenovia:
        raise ChybaSiete("clen", "Pozvať sa dá len člen domácnosti. Najprv ho pridajte.")
    if not z["kedy"] < z["do"] <= posun(z["kedy"], POZVANKA):
        raise ChybaSiete("platnost", "Pozvánka platí najviac 7 dní. Skráťte ju.")
    return replace(s, pozvanky={**s.pozvanky, z["osoba"]: (z["kod"], z["do"])})


def _pridaj_kluc(s: Stav, z: dict, od_spravcu: bool) -> Stav:
    verejny, osoba = z["kluc"]["verejny"], z["osoba"]
    if id_kluca(verejny) in s.pouzite:
        raise ChybaSiete("kluc", "Tento prístup tu už raz bol. Vytvorte na zariadení nový.")
    k = Kluc(osoba, verejny, z["kluc"]["adresa"], z["kedy"], od_spravcu and osoba in s.mali_kluc)
    if k.adresa is not None:            # prístupový kľúč nahradí kľúč domu, inak by zaň ďalej konal počítač domu
        s = replace(s, s_pristupovym=s.s_pristupovym | {osoba},
                    kluce={i: x for i, x in s.kluce.items() if x.osoba != osoba or x.adresa is not None})
    return replace(s, kluce={**s.kluce, id_kluca(verejny): k}, pouzite=s.pouzite | {id_kluca(verejny)},
                   mali_kluc=s.mali_kluc | {osoba})


def _kluc_domu(s: Stav, z: dict, kto: str) -> Stav:
    """Kľúč domu zapíše správca spolu s členstvom, podpisovať ním však smie len potvrdenie samého človeka."""
    _len_vlastnik(s, kto, z["kedy"])
    _len_svoje_zakladatel(s, z["osoba"], kto)
    if z["osoba"] not in s.clenovia or z["kod"] is not None:
        raise ChybaSiete("clen", "Kľúč domu dostane len člen domácnosti a bez pozvánky. Najprv ho pridajte.")
    if z["osoba"] in s.s_pristupovym:
        raise ChybaSiete("kluc", "Tento človek má vlastný prístupový kľúč. Kľúč domu mu vráti len obnovovací kód.")
    if any(k.osoba == z["osoba"] for k in s.kluce.values()):
        raise ChybaSiete("kluc", "Tento človek kľúč domu už má.")
    return _pridaj_kluc(s, z, True)


def odtlacok_kodu(kod: str) -> str:
    """Listina `pozvanka` nesie len odtlačok, samotný kód je iba v odkaze pre pozvaného."""
    return hashlib.sha256(b"redimo-domov-pozvanka/v1\n" + kod.encode("ascii")).hexdigest()


def _kluc(s: Stav, z: dict, kto: str, id: str) -> Stav:
    if z["kluc"]["adresa"] is None:
        return _kluc_domu(s, z, kto)
    if z["kluc"]["adresa"] != s.adresa:
        raise ChybaSiete("adresa", "Prístup patrí k inej adrese, než má domácnosť. Otvorte jej novú adresu.")
    if z["kod"] is None:
        if z["osoba"] != kto:
            raise ChybaSiete("pravo", "Zariadenie si pridáva každý sám. Inému pošlite pozvánku.")
        return _pridaj_kluc(s, z, False)
    kod, do = s.pozvanky.get(z["osoba"], (None, ""))
    if kod != odtlacok_kodu(z["kod"]) or z["kedy"] >= do:
        raise ChybaSiete("pozvanka", "Pozvánka neplatí alebo sa už použila. Požiadajte správcu o novú.")
    return replace(_pridaj_kluc(s, z, True), pozvanky=_bez(s.pozvanky, z["osoba"]))


def _kluc_koniec(s: Stav, z: dict, kto: str, id: str) -> Stav:
    osoba = z["osoba"]
    if z["kluc"] not in s.kluce or s.kluce[z["kluc"]].osoba != osoba:
        raise ChybaSiete("kluc", "Taký prístup tento človek nemá. Obnovte zoznam zariadení.")
    if kto != osoba:
        _len_vlastnik(s, kto, z["kedy"])
    _len_svoje_zakladatel(s, osoba, kto)
    kluce = _bez(s.kluce, z["kluc"])
    if osoba == s.zakladatel and all(k.osoba != osoba for k in kluce.values()):
        raise ChybaSiete("posledny", "Toto je posledné zariadenie zakladateľa. Najprv pridajte ďalšie.")
    return replace(s, kluce=kluce)


def _obnova(s: Stav, z: dict, kto: str, id: str) -> Stav:
    """Kód vráti prístup správcovi: staré zariadenia skončia a kód sa hneď vymení."""
    if z["osoba"] not in s.spravcovia():
        raise ChybaSiete("clen", "Obnovovací kód vráti prístup len správcovi. Ostatným pošle pozvánku on.")
    if z["obnova"] == s.obnova:
        raise ChybaSiete("kod", "Použitý kód sa musí vymeniť. Vytvorte nový.")
    s = replace(s, kluce={i: k for i, k in s.kluce.items() if k.osoba != z["osoba"]},
                pozvanky=_bez(s.pozvanky, z["osoba"]), obnova=z["obnova"], treba_novy_kod=False,
                s_pristupovym=s.s_pristupovym - {z["osoba"]})
    return _pridaj_kluc(s, z, True)


def _umiestnenie(s: Stav, z: dict, kto: str, id: str) -> Stav:
    _len_vlastnik(s, kto, z["kedy"])
    if z["cislo"] != s.umiestnenie + 1:
        raise ChybaSiete("cislo", "Medzitým sa domácnosť presťahovala inak. Načítajte stav a potvrďte znova.")
    presun = z["kedy"] if z["adresa"] != s.adresa else s.presun
    return replace(s, umiestnenie=z["cislo"], uzol=z["uzol"], adresa=z["adresa"], presun=presun)


def _skupina(s: Stav, z: dict, kto: str, id: str) -> Stav:
    _len_vlastnik(s, kto, z["kedy"])
    if (z["skupina"] is None) == (s.skupina is None):
        raise ChybaSiete("skupina", "Dom je najviac v jednej skupine. Najprv z nej odíďte." if s.skupina
                         else "Dom v žiadnej skupine nie je.")
    cislo = _cislo_z("s_", bytes.fromhex(id)) if z["skupina"] == "nova" else z["skupina"]
    return replace(s, skupina=cislo and (cislo, id), skupina_kedy=z["kedy"])


def _polozka(s: Stav, z: dict, kto: str, id: str) -> Stav:
    if z["osoba"] is None:
        _len_vlastnik(s, kto, z["kedy"])
        return replace(s, vypnute=s.vypnute - {z["polozka"]} if z["zapnute"] else s.vypnute | {z["polozka"]})
    if (z["polozka"], z["osoba"]) != ("pritomnost", kto) or s.uloha(kto, z["kedy"]) not in ("vlastnik", "dospely"):
        raise ChybaSiete("pravo", "Dospelý vypína len zdieľanie vlastnej prítomnosti, ostatné správca.")
    return replace(s, bez_pritomnosti=s.bez_pritomnosti - {kto} if z["zapnute"] else s.bez_pritomnosti | {kto})


_ZMENY = {"clenstvo": _clenstvo, "prijatie": _prijatie, "zakladatel": _zakladatel, "novy_kod": _novy_kod,
          "pozvanka": _pozvanka, "kluc": _kluc, "kluc_koniec": _kluc_koniec, "obnova": _obnova,
          "umiestnenie": _umiestnenie, "skupina": _skupina, "polozka": _polozka}


def _zalozenie(zaznam, p) -> Stav:
    if _druh(zaznam) != "zalozenie" or p["predosla"] is not None:
        raise ChybaSiete("retaz", "Prvá musí byť zakladacia listina domácnosti.")
    osoba, kedy, adresa = zaznam["osoba"], zaznam["kedy"], zaznam["kluc"]["adresa"]
    kluc = Kluc(osoba, zaznam["kluc"]["verejny"], adresa, kedy)
    _over_podpis(kluc, zaznam, p)
    cislo = zaznam["domacnost"] or _cislo_z("d_", vyzva(zaznam, None))
    clen = {"domacnost": cislo, "cislo": zaznam["cislo"], "osoba": osoba, "uloha": "vlastnik", "prava": {},
            "miestnosti": None, "od": None, "do": None, "stav": "plati", "kto": osoba, "kedy": kedy}
    s = Stav(cislo, osoba, zaznam["obnova"], zaznam["uzol"], adresa, kedy, zaznam["cislo"], presun=kedy,
             clenovia={osoba: Clen(clen, kedy, True)})
    return _pridaj_kluc(s, zaznam, False)


def _kto_podpisal(s: Stav, z: dict, p: dict):
    """Platný kľúč, ktorým je listina podpísaná; pri obnove kódom None."""
    druh = _druh(z)
    if druh == "obnova":
        sig = base64.b64encode(zapis.z_b64url(p["sig"])).decode("ascii")
        if not zapis.podpis_sedi(s.obnova, sig, _vstup(z, p["predosla"])):
            raise ChybaSiete("podpis", "Obnovovací kód nesedí. Skontrolujte ho a skúste znova.")
        return None
    if druh == "kluc" and z["kod"] is not None:     # pozvaný sa podpisuje kľúčom, ktorý práve pridáva,
        kluc, kedy = Kluc(z["osoba"], **z["kluc"], od=z["kedy"]), max(z["kedy"], _zaciatok(s, z["osoba"]))
    else:                                           # a smie to aj skôr, než mu členstvo začne
        kluc, kedy = s.kluce.get(p["kluc"]), z["kedy"]
    if kluc is None or s.uloha(kluc.osoba, kedy) is None:
        raise ChybaSiete("kluc", "Podpísalo ju zariadenie, ktoré v domácnosti prístup nemá.")
    if not _adresa_dovoli(s, z, druh, kluc.adresa):
        raise ChybaSiete("adresa", "Domácnosť má novú adresu. Otvorte ju a potvrďte zmenu tam.")
    _over_podpis(kluc, z, p)
    return kluc


def _zded(s: Stav, z: dict, podpisal: Kluc) -> Stav:
    """Kľúč, ktorý ešte neotvorí osobné veci, to neobíde pridaním ďalšieho: nový čaká rovnako dlho."""
    if z["kod"] is not None or podpisal.osoba != z["osoba"] or _vlastny(podpisal, z["kedy"]):
        return s
    kid = id_kluca(z["kluc"]["verejny"])
    return replace(s, kluce={**s.kluce, kid: replace(s.kluce[kid], od_spravcu=True, od=podpisal.od)})


def _zaciatok(s: Stav, osoba: str) -> str:
    c = s.clenovia.get(osoba)
    return c and c.zaznam["od"] or ""


def _adresa_dovoli(s: Stav, z: dict, druh: str, adresa: str) -> bool:
    """Kľúč starej adresy už len pridá nový, kľúč novej adresy na ňu smie domácnosť presťahovať. Kľúč domu od
    adresy nezávisí."""
    return (adresa in (None, s.adresa) or (druh == "umiestnenie" and adresa == z["adresa"])
            or (druh == "kluc" and z["kedy"] <= posun(s.presun, STARA_ADRESA)))


def _over_cas(z: dict, predosly: str, teraz) -> None:
    if z["kedy"] < predosly:
        raise ChybaSiete("cas", "Listina je staršia než posledná zmena. Potvrďte ju znova.")
    if teraz and not posun(teraz, -ODCHYLKA) <= z["kedy"] <= posun(teraz, ODCHYLKA):
        raise ChybaSiete("cas", "Čas listiny nesedí s hodinami domácnosti. Skontrolujte ich a potvrďte znova.")


# --- reťaz domácnosti --------------------------------------------------------------------------------------------


class Domacnost:
    """Overená reťaz listín. Nemení sa, `prijmi` vráti novú. `uzol` je uzol, na ktorom program beží (None
    pri kópii, z ktorej sa len číta). `zaklad` je id zakladacej listiny, ak ho už poznáme: číslo z portálu
    je náhodné, preto ho iná domácnosť môže napísať tiež."""

    def __init__(self, listiny, uzol=None, zaklad=None):
        listiny = list(listiny)
        if not listiny:
            raise ChybaSiete("retaz", "Domácnosť nemá zakladaciu listinu.")
        zaznam, p = rozober(listiny[0])
        self.uzol, self.vytlacena = uzol, None
        self._zapisy = ((vyzva(zaznam, None).hex(), listiny[0], _zalozenie(zaznam, p)),)
        if zaklad not in (None, self.zaklad):
            raise ChybaSiete("retaz", "Je to iná domácnosť, než ktorú poznáme. Nič sa nezmenilo.")
        for l in listiny[1:]:
            self._zapisy = self.prijmi(l)._zapisy

    @property
    def zaklad(self) -> str:
        return self._zapisy[0][0]

    @property
    def hlava(self) -> str:
        return self._zapisy[-1][0]

    @property
    def stav(self) -> Stav:
        return self._zapisy[-1][2]

    @property
    def cislo(self) -> str:
        return self.stav.domacnost

    @property
    def listiny(self) -> list:
        return [l for _, l, _ in self._zapisy]

    def v_case(self, kedy: str):
        """Stav, ktorý platil v danej chvíli, None pred založením."""
        return next((s for _, _, s in reversed(self._zapisy) if s.kedy <= kedy), None)

    def _s(self, zapisy, vytlacena=None) -> "Domacnost":
        d = object.__new__(Domacnost)
        d.uzol, d._zapisy, d.vytlacena = self.uzol, zapisy, vytlacena
        return d

    def novy(self, druh: str, kedy: str, **polia) -> dict:
        """Záznam na podpis: doplní číslo domácnosti, poradie a pri členstve prázdne obmedzenia."""
        z = {"domacnost": self.cislo, **polia, "kedy": kedy}
        if druh == "clenstvo":
            z = {"cislo": self.stav.cislo + 1, "prava": {}, "miestnosti": None, "od": None, "do": None,
                 "stav": "plati", **z}
        else:
            z["druh"] = druh
        if druh == "umiestnenie":
            z["cislo"] = self.stav.umiestnenie + 1
        _over_zaznam(z)
        return z

    def rad(self, kto: str, kedy: str, *zmeny) -> list:
        """Listiny jednej zmeny na podpis, [(záznam, predošlá)], z dvojíc (druh, polia). Každá nadväzuje na predošlú a
        pravidlá ju posúdia už teraz, aby človek nepotvrdzoval niečo, čo sa potom neprijme."""
        d, von = self, []
        for druh, polia in zmeny:
            z, predosla = d.novy(druh, kedy, **polia), d.hlava
            if d.stav.uloha(kto, kedy) is None:
                raise ChybaSiete("pravo", "Toto smie len člen domácnosti s platným prístupom.")
            _over_cas(z, d.stav.kedy, None)
            id = vyzva(z, predosla).hex()
            d = d._s(d._zapisy + ((id, None, replace(_ZMENY[druh](d.stav, z, kto, id), kedy=kedy)),))
            von.append((z, predosla))
        return von

    def prijmi(self, listina: dict, teraz: str | None = None) -> "Domacnost":
        """Domácnosť s ďalšou listinou, alebo ChybaSiete. Známa listina nič nezmení. `teraz` uvedie uzol
        pri novej listine, pri čítaní uloženej reťaze sa vynechá. Keď zrušenie vytlačilo súbežné
        udelenie, je v `vytlacena`, aby ho aplikácia vedela ponúknuť správcovi znova."""
        zaznam, p = rozober(listina)
        id = vyzva(zaznam, p["predosla"]).hex()
        if any(id == i for i, _, _ in self._zapisy):
            return self._s(self._zapisy)
        zapisy, vytlacena = self._zapisy, None
        if p["predosla"] != self.hlava:
            zapisy, vytlacena = self._pred_subehom(zaznam, p), self._zapisy[-1][1]
        return self._s(zapisy + ((id, listina, self._dalsi(zapisy[-1][2], zaznam, p, id, teraz)),), vytlacena)

    @staticmethod
    def _dalsi(s: Stav, zaznam, p, id, teraz) -> Stav:
        druh = _druh(zaznam)
        if druh not in _ZMENY or zaznam["domacnost"] != s.domacnost:
            raise ChybaSiete("domacnost", "Listina do tejto domácnosti nepatrí.")
        _over_cas(zaznam, s.kedy, teraz)
        kluc = _kto_podpisal(s, zaznam, p)
        s = _ZMENY[druh](s, zaznam, kluc and kluc.osoba, id)
        return replace(_zded(s, zaznam, kluc) if druh == "kluc" else s, kedy=zaznam["kedy"])

    def _pred_subehom(self, zaznam, p) -> tuple:
        """Reťaz bez posledného udelenia, keď ho smie nahradiť súbežné zrušenie. Nahradiť ho nesmie ten, kto
        ním o správu prišiel, a zmena iného člena sa nestratí: zrušenie sa len potvrdí znova."""
        if p["predosla"] not in {i for i, _, _ in self._zapisy}:
            raise ChybaSiete("vetva", "Listina nadväzuje na zmenu, ktorú tu nemáme. Najprv ju načítajte.")
        znova = ChybaSiete("cislo", "Medzitým pribudla iná zmena. Potvrďte túto znova.")
        if len(self._zapisy) < 2 or p["predosla"] != self._zapisy[-2][0]:
            raise znova
        pred, posledna = self._zapisy[-2][2], rozober(self._zapisy[-1][1])[0]
        if (_druh(zaznam), _druh(posledna)) != ("clenstvo", "clenstvo") or zaznam["stav"] != "zrusene":
            raise znova
        if posledna["stav"] != "plati" or (posledna["osoba"] != zaznam["osoba"]
                                           and posledna["osoba"] in pred.clenovia):
            raise znova
        k = self.stav.kluce.get(p["kluc"])
        if k is None or self.stav.uloha(k.osoba, zaznam["kedy"]) != "vlastnik":
            raise znova
        return self._zapisy[:-1]

    def dobehni(self, listiny, teraz: str | None = None) -> "Domacnost":
        """Doplní listiny z novšej kópie. Kópia, ktorá sa rozišla inak než súbežným zrušením, je chyba."""
        d = self
        for l in listiny:
            d = d.prijmi(l, teraz)
        return d

    # --- práva ---

    def bezi_tu(self) -> bool:
        return self.uzol is not None and self.uzol == self.stav.uzol

    def smie(self, osoba: str, co: str, kde, kedy: str) -> bool:
        """`kde` je id miestnosti, LUDIA, OPRAVY alebo None pre celý dom. Platí vždy posledný stav, `kedy`
        rozhoduje len o začiatku a konci platnosti: zrušenie tak neodloží ani oneskorené hodiny."""
        if co not in PRAVA:
            raise ChybaSiete("pravo", "Také právo neexistuje. Opravte volanie.")
        uloha = self.stav.uloha(osoba, kedy) if self.bezi_tu() else None
        if uloha in (None, "vlastnik"):
            return uloha is not None
        z = self.stav.clenovia[osoba].zaznam
        if not z["prava"].get(co, co in PREDVOLENE[uloha]):
            return False
        if uloha in ("host", "technik") and kde == LUDIA or uloha == "technik" and co == "dom" and kde != OPRAVY:
            return False
        miestnosti = z["miestnosti"] or [] if uloha == "dieta" else z["miestnosti"]
        return co not in IZBOVE or miestnosti is None or kde in miestnosti

    def kto_je(self, kid: str, kedy: str):
        """Komu patrí kľúč, ktorým sa zariadenie prihlásilo, alebo None."""
        k = self.stav.kluce.get(kid) if self.bezi_tu() else None
        return k.osoba if k and k.adresa in (None, self.stav.adresa) and self.stav.uloha(k.osoba, kedy) else None

    def vidi_osobne(self, kid: str, osoba: str, kedy: str) -> bool:
        """Osobné veci vidí len človek sám, správca nie. Prístup, ktorý mu nanovo vydal správca alebo kód,
        ich otvorí až po siedmich dňoch, aby sa zaň nemohol nikto potichu vydávať."""
        return self.kto_je(kid, kedy) == osoba and _vlastny(self.stav.kluce[kid], kedy)


def _vlastny(k: Kluc, kedy: str) -> bool:
    return not k.od_spravcu or kedy >= posun(k.od, OSOBNE_PO_POZVANKE)


# --- domáca skupina -------------------------------------------------------------------------------------------------


class Skupina:
    """Domáca skupina: domy, ktoré si navzájom vymieňajú údaje. `domy` sú overené domácnosti, ktorých
    reťaze tento dom má. Dom je dnu, len keď to hovorí jeho vlastná reťaz aj listina skupiny, preto je
    najviac v jednej a odíde z nej aj sám. Skupinu spravujú správcovia domu, ktorý je v nej najdlhšie."""

    def __init__(self, cislo: str, domy, listiny=(), suhlasy=()):
        self.cislo, self.domy = cislo, {d.cislo: d for d in domy}
        zaklad = next(((d.cislo, i, z["kedy"]) for d in self.domy.values() for i, l, _ in d._zapisy
                       for z in [rozober(l)[0]] if _druh(z) == "skupina" and z["skupina"] == "nova"
                       and _cislo_z("s_", bytes.fromhex(i)) == cislo), None)
        if zaklad is None:
            raise ChybaSiete("skupina", "Chýba listina, ktorou skupina vznikla. Načítajte ju z iného domu.")
        dom, id, kedy = zaklad
        self._zapisy = ((id, None, dom, id, True, kedy),)      # id, listina, dom, súhlas, platí, kedy
        self.suhlasy = ()
        for l in listiny:
            self._zapisy = self.prijmi(l)._zapisy
        for l in suhlasy:
            self.suhlasy = self.s_suhlasom(l).suhlasy

    @property
    def hlava(self) -> str:
        return self._zapisy[-1][0]

    @property
    def listiny(self) -> list:
        return [z[1] for z in self._zapisy[1:]]

    def _s(self, zapisy, suhlasy) -> "Skupina":
        s = object.__new__(Skupina)
        s.cislo, s.domy, s._zapisy, s.suhlasy = self.cislo, self.domy, zapisy, suhlasy
        return s

    def _zlozenie(self, stav_domu) -> list:
        """Domy v skupine od najdlhšie zapojeného; `stav_domu` vráti stav domu podľa jeho čísla."""
        dnu = {}
        for _, _, dom, suhlas, plati, _ in self._zapisy:
            dnu.pop(dom, None)
            if plati:
                dnu[dom] = suhlas
        stavy = {d: stav_domu(self.domy[d]) for d in dnu if d in self.domy}
        return [d for d, s in stavy.items() if s and s.skupina == (self.cislo, dnu[d])]

    def zlozenie(self) -> list:
        return self._zlozenie(lambda d: d.stav)

    def novy(self, domacnost: str, kedy: str, stav: str = "plati") -> dict:
        """Záznam o pridaní domu, ktorý už so vstupom súhlasil, alebo o jeho odobratí."""
        dom = self.domy.get(domacnost)
        if dom is None or not dom.stav.skupina or dom.stav.skupina[0] != self.cislo:
            raise ChybaSiete("suhlas", "Správca tohto domu vstup do skupiny ešte nepotvrdil. Požiadajte ho.")
        return {"druh": "dom_skupiny", "skupina": self.cislo, "domacnost": domacnost,
                "suhlas": dom.stav.skupina[1], "stav": stav, "kedy": kedy}

    def prijmi(self, listina: dict, teraz: str | None = None) -> "Skupina":
        z, p = rozober(listina)
        id = vyzva(z, p["predosla"]).hex()
        if any(id == x[0] for x in self._zapisy):
            return self
        if _druh(z) != "dom_skupiny" or z["skupina"] != self.cislo:
            raise ChybaSiete("skupina", "Listina do tejto skupiny nepatrí.")
        if p["predosla"] != self.hlava:
            raise ChybaSiete("cislo", "Medzitým sa skupina zmenila. Potvrďte túto zmenu znova.")
        _over_cas(z, self._zapisy[-1][5], teraz)
        for stav_domu in _pohlady(z["kedy"], teraz):
            self._over_spravcu(z, p, stav_domu)
        plati = z["stav"] == "plati"
        return self._s(self._zapisy + ((id, listina, z["domacnost"], z["suhlas"], plati, z["kedy"]),),
                       self.suhlasy)

    def _over_spravcu(self, z, p, stav_domu) -> None:
        """Podpísal ju správca najdlhšie zapojeného domu; o odobratí domu rozhodujú ostatné domy."""
        ostatne = [d for d in self._zlozenie(stav_domu) if d != z["domacnost"]]
        s = stav_domu(self.domy[ostatne[0]]) if ostatne else None
        k = s and s.kluce.get(p["kluc"])
        if not k or k.adresa not in (None, s.adresa) or s.uloha(k.osoba, z["kedy"]) != "vlastnik":
            raise ChybaSiete("pravo", "Domy pridáva a odoberá správca domu, ktorý je v skupine najdlhšie. "
                             "Vlastný dom z nej odhlási jeho správca.")
        _over_podpis(k, z, p)

    # --- kľúč skupiny ---

    def znacka_kluca(self) -> str:
        """Ktorý kľúč skupiny práve platí. Zmení sa pri každom vstupe aj odchode a nikdy sa nezopakuje.
        Kľúč s inou značkou sa nepoužije. Samotný kľúč v listinách nie je."""
        obsah = [self.cislo, [x[0] for x in self._zapisy], sorted(self.zlozenie())]
        return hashlib.sha256(b"redimo-domov-kluc-skupiny/v1\n" + proto.canonical(obsah)).hexdigest()

    def vyraba_kluc(self, zije):
        """Dom, ktorý nový kľúč vyrobí a pošle ostatným zo `zlozenie()`: prvý z tých, čo žijú."""
        return next((d for d in self.zlozenie() if d in zije), None)

    def zmazat_do(self) -> dict:
        """Domy, ktoré odišli, a dokedy ostatné zmažú ich údaje. Spoločné riešenia a listiny ostávajú."""
        dnu, posledne = self.zlozenie(), {x[2]: x for x in self._zapisy}
        von = {}
        for d, x in posledne.items():
            if d not in dnu and d in self.domy:
                kedy = max(self.domy[d].stav.skupina_kedy, x[5]) if x[4] else x[5]
                von[d] = posun(kedy, VYMAZ_PO_ODCHODE)
        return von

    # --- osobné veci ---

    def s_suhlasom(self, listina: dict, teraz: str | None = None) -> "Skupina":
        """Súhlas človeka „pozná ma aj tamten dom“. Platí vyššie číslo, pri rovnakom zrušenie. Nie je v
        reťazi domácnosti, lebo zoznam domácností človeka nevidí ani správca."""
        z, p = rozober(listina)
        dom = self.domy.get(z.get("z"))
        if _druh(z) != "moj_dom" or p["predosla"] is not None or dom is None:
            raise ChybaSiete("suhlas", "Súhlas do tejto skupiny nepatrí.")
        for stav_domu in _pohlady(z["kedy"], teraz):
            s = stav_domu(dom)
            k = s and s.kluce.get(p["kluc"])
            if not k or k.osoba != z["osoba"] or not s.uloha(k.osoba, z["kedy"]) or not _vlastny(k, z["kedy"]):
                raise ChybaSiete("kluc", "Súhlas dáva človek sám, vlastným zariadením.")
        _over_podpis(k, z, p)
        if teraz:
            _over_cas(z, "", teraz)
        return self._s(self._zapisy, self.suhlasy + (() if listina in self.suhlasy else (listina,)))

    def _suhlasi(self, osoba: str, z_domu: str, do_domu: str) -> bool:
        listiny = [l for l in self.suhlasy if (l["osoba"], l["z"], l["do"]) == (osoba, z_domu, do_domu)]
        l = max(listiny, key=lambda l: (l["cislo"], l["stav"] == "zrusene"), default=None)
        clen = self.domy[z_domu].stav.clenovia[osoba]
        return l is not None and l["stav"] == "plati" and l["kedy"] >= clen.vstup

    # --- výmena ---

    def smie_vymenit(self, z_domu: str, do_domu: str, polozka: str, osoba, kedy: str) -> bool:
        """Smie dom poslať inému domu položku? `osoba` je človek, o ktorom údaj je, inak None.
        Aspoň jeden z nich musí bežať na tomto uzle: kópia reťaze domu, ktorý sa odsťahoval, nič nepovolí."""
        if polozka in NEVYMIENA_SA:
            return False
        if polozka not in SPOLOCNE | OSOBNE:
            raise ChybaSiete("polozka", "Taká položka výmeny neexistuje. Opravte volanie.")
        dnu = self.zlozenie()
        if z_domu == do_domu or z_domu not in dnu or do_domu not in dnu:
            return False
        if not any(self.domy[d].bezi_tu() for d in (z_domu, do_domu)):
            return False
        stavy = [self.domy[d].stav for d in (z_domu, do_domu)]
        if any(polozka in s.vypnute for s in stavy):
            return False
        if polozka == "pritomnost":
            return osoba is not None and all(osoba not in s.bez_pritomnosti for s in stavy)
        if polozka in OSOBNE:
            return (osoba is not None and all(s.uloha(osoba, kedy) for s in stavy)
                    and self._suhlasi(osoba, z_domu, do_domu) and self._suhlasi(osoba, do_domu, z_domu))
        return True


def _pohlady(kedy: str, teraz):
    """Listina sa overuje k chvíli, keď vznikla. Nová musí sedieť aj s posledným stavom, inak by ju
    odvolaný správca napísal so starším časom."""
    yield lambda dom: dom.v_case(kedy)
    if teraz:
        yield lambda dom: dom.stav


# --- uloženie (len rozhranie) -----------------------------------------------------------------------------------------


class UlozisteListin(Protocol):
    """Doplní ho sklad. Každá domácnosť má listiny oddelené, mimo tabuliek verejnej siete."""

    def listiny(self, domacnost: str) -> list:
        """Listiny domácnosti v poradí od zakladacej."""

    def zapis(self, domacnost: str, poradie: int, listina: dict, predosla) -> None:
        """V jednej transakcii zahodí listiny od `poradie` a uloží túto. Keď pred ňou nie je listina s id
        `predosla`, medzitým zapísal niekto iný a nič sa nezmení (ChybaSiete `cislo`)."""


def prijmi_a_uloz(ulozisko: UlozisteListin, dom: Domacnost, listina: dict, teraz: str) -> Domacnost:
    """Nový stav platí, až keď je listina uložená. Uzol, z ktorého sa domácnosť odsťahovala, nové listiny
    neprijíma, inak by reťaz pokračovala na dvoch miestach. Obnova kódom môže byť prvý krok sťahovania."""
    novy = dom.prijmi(listina, teraz)
    if not (dom.bezi_tu() or novy.bezi_tu() or listina.get("druh") == "obnova"):
        raise ChybaSiete("uzol", "Domácnosť beží na inom uzle. Otvorte jej novú adresu.")
    if novy.hlava != dom.hlava:
        ulozisko.zapis(novy.cislo, len(novy.listiny) - 1, listina, listina["podpis"]["predosla"])
    return novy
