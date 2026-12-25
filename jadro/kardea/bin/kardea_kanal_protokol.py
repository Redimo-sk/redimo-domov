#!/usr/bin/env python3
"""Protokol kanála medzi domácnosťou a Redimo ID, verzia 1.4 (docs/KANAL-PROTOKOL.md).

Čisté funkcie bez siete a databázy, rovnaké pre obe strany. Kryptografia sa importuje
až pri použití. Chyba pomenuje pole, nikdy nie jeho hodnotu.

  canonical(x), odtlacok(x)              kanonický JSON a jeho SHA-256
  nacitaj_volne(text), nacitaj_prisne(text)  JSON; prísny odmietne všetko, čo canonical nepozná
  skontroluj_telo(typ, telo)             telo správy vrátane polí akcie
  skontroluj_params(akcia, params), skontroluj_vysledok(akcia, result)
  vlakno(akcia, uuid4)                   (slug, predmet, druh) vlákna
  tvrdenie(client_id, kluc, teraz)       JWT ES256 na prihlásenie
  zabal(polia, kluc), over(obalka, …)    podpis a overenie prijatej obálky
  odtlacok_obsahu(obalka)                podľa čoho sa pozná správa, ktorá prišla znova
  stavy_klucov(odpoved, kluce)           ktoré kľúče z vydania sú v GET /peers zneplatnené
  dovod_z_me(odpoved, …), veta_dovodu(kod)  prečo kanál stojí podľa GET /me a čo to povie človeku
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

VERZIA_OBALKY = 3
PREFIX_PODPISU = b"redimo-agent-link/v3\n"
MAX_CISLO = 2**53 - 1
MAX_TEXT_BAJTOV = 32768
AUD_PRIHLASENIA = "https://id.redimo.sk/auth/realms/redimo-agents"
DRUHA_STRANA = "redimo-podpora"
MAX_NAPRED = timedelta(minutes=10)
MAX_DOZADU = timedelta(days=30)

POLIA_OBALKY = frozenset((
    "v", "id", "ts", "from", "kid", "agent", "human", "to", "project", "thread", "type",
    "priority", "reply_to", "seq", "body_sha256", "body", "sig"))
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
UUID4_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
DOMACNOST_RE = re.compile(r"dom-[b-df-hj-np-tv-xz]{10}")


class ChybaProtokolu(ValueError):
    """Neplatný JSON alebo hodnota; správa pre človeka bez obsahu."""


class ChybaPola(ChybaProtokolu):
    """Pole tela nesedí; `pole` je jeho meno z dokumentu."""

    def __init__(self, pole: str):
        self.pole = pole
        super().__init__(f"pole {pole} nemá predpísaný tvar")


# --- JSON ------------------------------------------------------------------------------


def _skontroluj_hodnotu(x) -> None:
    """Povolené sú len objekty, polia, reťazce, celé čísla do 2^53-1, áno/nie a null."""
    if x is None or isinstance(x, bool):
        return
    if isinstance(x, int):
        if abs(x) > MAX_CISLO:
            raise ChybaProtokolu("celé číslo mimo rozsahu 2^53 - 1")
    elif isinstance(x, str):
        if any(0xD800 <= ord(z) <= 0xDFFF for z in x):
            raise ChybaProtokolu("osamotený surrogate znak")
    elif isinstance(x, list):
        for h in x:
            _skontroluj_hodnotu(h)
    elif isinstance(x, dict):
        for k, h in x.items():
            if not isinstance(k, str):
                raise ChybaProtokolu("kľúč objektu nie je reťazec")
            _skontroluj_hodnotu(k)
            _skontroluj_hodnotu(h)
    else:
        raise ChybaProtokolu("desatinné číslo, duplicitný kľúč alebo iná nepovolená hodnota")


def canonical(x) -> bytes:
    """JSON s kľúčmi v abecednom poradí, oddeľovačmi ',' a ':', bez únikov diakritiky."""
    try:
        _skontroluj_hodnotu(x)
        return json.dumps(x, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
    except RecursionError:
        raise ChybaProtokolu("príliš hlboko vnorený JSON") from None


def odtlacok(x) -> str:
    return hashlib.sha256(canonical(x)).hexdigest()


def _cislo_z_textu(text):
    return float("nan") if text == "-0" or len(text) > 17 else int(text)


def _objekt_z_parov(pary):
    objekt = dict(pary)
    if len(objekt) != len(pary):
        objekt[pary[0][0]] = float("nan")
    return objekt


def nacitaj_volne(text: str):
    """JSON, v ktorom nepovolená hodnota (duplicitný kľúč, -0, privysoké číslo) ostane ako
    NaN. Neskôr ju odmietne canonical(), takže chybná správa nezastaví celú dávku."""
    try:
        return json.loads(text, object_pairs_hook=_objekt_z_parov, parse_int=_cislo_z_textu)
    except (ValueError, RecursionError):
        raise ChybaProtokolu("odpoveď nie je platný JSON") from None


def nacitaj_prisne(text: str):
    x = nacitaj_volne(text)
    canonical(x)
    return x


# --- tvary polí a akcie ------------------------------------------------------------------


def _vzor(vyraz):
    r = re.compile(vyraz)
    return lambda x: isinstance(x, str) and r.fullmatch(x) is not None


def _cislo(od, do):
    return lambda x: type(x) is int and od <= x <= do  # True a False nie sú celé čísla


def _text(najviac):
    return lambda x: isinstance(x, str) and 1 <= len(x) <= najviac


def _jedno(*hodnoty):
    return lambda x: isinstance(x, str) and x in hodnoty


def _null(tvar):
    return lambda x: x is None or tvar(x)


def _zoznam(od, do, polozka):
    return lambda x: isinstance(x, list) and od <= len(x) <= do and all(map(polozka, x))


def _objekt(**polia):
    return lambda x: (isinstance(x, dict) and set(x) == set(polia)
                      and all(tvar(x[k]) for k, tvar in polia.items()))


def _logicke(x):
    return isinstance(x, bool)


def _retazec(x):
    return isinstance(x, str)


def _cas(x):
    if not isinstance(x, str) or len(x) != 20 or x[-1] != "Z":
        return False
    return je_ts(x[:-1] + "+00:00")


def je_ts(x) -> bool:
    """Presne RRRR-MM-DDThh:mm:ss+00:00 a existujúci čas."""
    try:
        return (isinstance(x, str) and len(x) == 25 and x.endswith("+00:00")
                and datetime.fromisoformat(x).isoformat() == x)
    except ValueError:
        return False


VERZIA = _vzor(r"20[0-9]{2}\.(1[0-2]|[1-9])\.[0-9]{1,4}")
KOD = _vzor(r"[a-z0-9._-]{1,64}")
MODUL = _vzor(r"[a-z0-9-]{1,40}")
ODTLACOK = _vzor(r"[0-9a-f]{64}")

PARAMS = {
    "podpora.otazka": {
        "verzia": VERZIA, "modul": MODUL, "krok": _null(MODUL), "kod": _null(KOD),
        "zavaznost": _jedno("nefunguje", "obmedzene", "otazka"),
        "skusane": _zoznam(0, 10, _text(200)),
        "zaznam": _zoznam(0, 50, _objekt(cas=_cas, modul=MODUL, kod=KOD))},
    "vydanie.oznam": {
        "verzia": VERZIA, "zavaznost": _jedno("bezna", "dolezita", "bezpecnostna"),
        "najstarsia": VERZIA, "odtlacok_supisu": ODTLACOK, "zmeny": _zoznam(1, 10, _text(300))},
    "vydanie.vysledok": {
        "verzia": VERZIA, "z_verzie": VERZIA,
        "vysledok": _jedno("nasadena", "vratena", "odmietnuta"),
        "kod": _null(KOD), "trvanie_s": _cislo(0, 86400)},
    "stav.technicky": {
        "verzia": VERZIA, "zostava": MODUL, "moduly": _zoznam(0, 40, MODUL),
        "kontroly": _zoznam(0, 60, _objekt(krok=MODUL, ok=_logicke, kod=_null(KOD))),
        "miestnosti": _cislo(0, 200), "zariadenia": _cislo(0, 5000)},
    "poznatok.ponuka": {
        "nazov": _text(120), "modul": MODUL, "verzia": VERZIA,
        "druh": _jedno("navod", "skusenost")},
    "navrh.novy": {"nazov": _text(120), "modul": MODUL, "komu_pomoze": _text(300)},
    "balik.ponuka": {
        "nazov": _text(120), "modul": MODUL, "verzia": _vzor(r"[0-9]{1,4}(\.[0-9]{1,4}){2}"),
        "pre_verziu": VERZIA, "odtlacok": ODTLACOK, "velkost": _cislo(1, 2097152),
        "suhlas": _vzor(r"[0-9]{1,3}(\.[0-9]{1,3})?"), "uviest_meno": _logicke},
    "balik.stav": {
        "odtlacok": ODTLACOK, "stav": _jedno("karantena", "posudenie", "vrateny", "zaradeny"),
        "kod": _null(KOD), "vo_verzii": _null(VERZIA)},
    "ping": {},
}
VYSLEDKY = {
    "podpora.odpoved": {
        "stav": _jedno("vyriesene", "treba_viac", "prevzal_clovek"),
        "navod": _null(_vzor(r"[A-Z0-9-]{1,60}\.md")), "verzia": _null(VERZIA)},
    "ping": {"pong": lambda x: x is True, "last_seq": _cislo(0, MAX_CISLO)},
}
OD_REDIMA = frozenset(("vydanie.oznam", "poznatok.ponuka", "balik.stav", "ping"))
OD_DOMACNOSTI = frozenset(PARAMS) - {"vydanie.oznam", "balik.stav"}

_SPOLOCNE = {"subject": _text(200), "text": _null(
    lambda x: isinstance(x, str) and len(x.encode("utf-8", "surrogatepass")) <= MAX_TEXT_BAJTOV)}
TELA = {
    "request": {**_SPOLOCNE, "action": lambda x: isinstance(x, str) and x in PARAMS,
                "needs_approval": lambda x: x is False, "params": lambda x: isinstance(x, dict)},
    "response": {**_SPOLOCNE, "status": _jedno("ok", "error", "denied"),
                 "result": lambda x: isinstance(x, dict)},
}


def _skontroluj(polia, x, obal: str) -> None:
    if polia is None:
        raise ChybaPola("action")
    if not isinstance(x, dict):
        raise ChybaPola(obal)
    for pole in [*polia, *x]:
        if pole not in polia:  # meno neznámeho poľa môže samo niesť údaj
            raise ChybaPola(pole if re.fullmatch(r"[a-z_]{1,40}", str(pole)) else "neznáme")
        if pole not in x or not polia[pole](x[pole]):
            raise ChybaPola(pole)


def skontroluj_params(akcia: str, params) -> None:
    _skontroluj(PARAMS.get(akcia), params, "params")


def skontroluj_vysledok(akcia: str, result) -> None:
    _skontroluj(VYSLEDKY.get(akcia), result, "result")


def akcia_tela(telo: dict) -> str:
    """Odpoveď nemá pole action, jej druh určuje tvar poľa result."""
    if "action" in telo:
        return telo["action"]
    return "ping" if "pong" in telo["result"] else "podpora.odpoved"


def skontroluj_telo(typ: str, telo) -> None:
    _skontroluj(TELA.get(typ), telo, "body")
    if typ == "request":
        skontroluj_params(telo["action"], telo["params"])
    else:
        skontroluj_vysledok(akcia_tela(telo), telo["result"])


VLAKNA = {
    "podpora": ("Podpora", "incident"), "vydanie": ("Vydania", "discussion"),
    "stav": ("Technický stav", "discussion"), "ping": ("Technický stav", "discussion"),
    "navrh": ("Návrh", "discussion"), "poznatok": ("Poznatok", "discussion"),
    "balik": ("Balík", "discussion"),
}
STALE_SLUGY = {"vydanie": "vydania", "stav": "stav", "ping": "stav"}


def vlakno(akcia: str, uuid4: str) -> tuple:
    """(slug, predmet, druh) vlákna pre akciu. Predmet je vždy pevný text."""
    skupina = akcia.split(".")[0]
    predmet, druh = VLAKNA[skupina]
    return STALE_SLUGY.get(skupina) or f"{skupina}-{uuid4}", predmet, druh


# --- kľúče a prihlásenie -------------------------------------------------------------------


def b64url(bajty: bytes) -> str:
    return base64.urlsafe_b64encode(bajty).rstrip(b"=").decode("ascii")


def kid(jwk: dict) -> str:
    """Odtlačok podľa RFC 7638 z povinných polí verejného kľúča."""
    polia = {"EC": ("crv", "kty", "x", "y"), "OKP": ("crv", "kty", "x")}.get(jwk.get("kty"))
    if polia is None or not all(p in jwk for p in polia):
        raise ChybaProtokolu("neznámy alebo neúplný verejný kľúč")
    return b64url(hashlib.sha256(canonical({p: jwk[p] for p in polia})).digest())


@dataclass(frozen=True)
class ParKlucov:
    """Pár kľúčov domácnosti; privatny neopúšťa jej trezor."""
    privatny: object
    jwk: dict
    kid: str


def par(privatny) -> ParKlucov:
    """Doplní k súkromnému kľúču (Ed25519 alebo P-256) verejnú časť a jej kid."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    verejny = privatny.public_key()
    if isinstance(privatny, ec.EllipticCurvePrivateKey):
        n = verejny.public_numbers()
        jwk = {"kty": "EC", "crv": "P-256", "x": b64url(n.x.to_bytes(32, "big")),
               "y": b64url(n.y.to_bytes(32, "big"))}
    else:
        jwk = {"kty": "OKP", "crv": "Ed25519",
               "x": b64url(verejny.public_bytes(Encoding.Raw, PublicFormat.Raw))}
    return ParKlucov(privatny, jwk, kid(jwk))


def novy_par_podpisovy() -> ParKlucov:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return par(Ed25519PrivateKey.generate())


def novy_par_prihlasovaci() -> ParKlucov:
    from cryptography.hazmat.primitives.asymmetric import ec
    return par(ec.generate_private_key(ec.SECP256R1()))


def tvrdenie(client_id: str, kluc: ParKlucov, teraz: datetime, jti: str | None = None) -> str:
    """JWT ES256 pre private_key_jwt s platnosťou 60 s; podpis je r‖s (64 bajtov)."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    iat = int(teraz.timestamp())
    casti = ({"alg": "ES256", "typ": "JWT", "kid": kluc.kid},
             {"iss": client_id, "sub": client_id, "aud": AUD_PRIHLASENIA,
              "jti": jti or secrets.token_hex(16), "iat": iat, "exp": iat + 60})
    vstup = ".".join(b64url(canonical(c)) for c in casti)
    r, s = decode_dss_signature(
        kluc.privatny.sign(vstup.encode("ascii"), ec.ECDSA(hashes.SHA256())))
    return vstup + "." + b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


# --- obálka --------------------------------------------------------------------------------


def _podpisany_vstup(obalka: dict) -> bytes:
    return PREFIX_PODPISU + canonical({k: v for k, v in obalka.items() if k not in ("sig", "body")})


def zabal(polia: dict, kluc: ParKlucov) -> dict:
    """Doplní v, human, kid, body_sha256 a sig; vráti obálku s presnými poľami."""
    obalka = {**polia, "v": VERZIA_OBALKY, "human": None, "kid": kluc.kid,
              "body_sha256": odtlacok(polia.get("body"))}
    obalka["sig"] = base64.b64encode(kluc.privatny.sign(_podpisany_vstup(obalka))).decode("ascii")
    if set(obalka) != POLIA_OBALKY:
        raise ChybaProtokolu("obálka nemá presne predpísané polia")
    return obalka


def odtlacok_obsahu(obalka: dict) -> str:
    """Odtlačok toho, čo sa pri opätovnom poslaní nesmie zmeniť. Nové ts, thread, seq, kid
    a podpis sú po obnove zo zálohy v poriadku."""
    return odtlacok([obalka[p] for p in ("from", "to", "type", "reply_to", "body_sha256")])


def stavy_klucov(odpoved, kluce) -> dict:
    """{kid: je zneplatnený} pre kľúče z vydania, ktoré odpoveď na GET /peers pri bráne podpory
    uvádza. Cudzie kľúče vynechá, preto sa z odpovede žiadny nedá pridať. Prázdny výsledok
    znamená, že odpoveď o našich kľúčoch nič nehovorí."""
    def zoznam(x, pole):
        hodnota = x.get(pole)
        return [z for z in hodnota if isinstance(z, dict)] if isinstance(hodnota, list) else []

    def nase(polozky):
        return {k["kid"] for k in polozky if isinstance(k.get("kid"), str) and k["kid"] in kluce}

    if not isinstance(odpoved, dict) or not isinstance(odpoved.get("revoked"), list):
        return {}  # bez zoznamu zneplatnených sa nedá povedať, že kľúč platí
    platne = nase(k for b in zoznam(odpoved, "peers") if b.get("gateway") == DRUHA_STRANA
                  for k in zoznam(b, "keys"))
    zle = nase(k for k in zoznam(odpoved, "revoked") if k.get("gateway") == DRUHA_STRANA)
    return {k: k in zle for k in platne | zle}


# Prečo kanál stojí: kód -> (čo sa stalo, čo má človek spraviť).
DOVODY = {
    "suhlas_chyba": ("Súhlas domácnosti s kanálom bol odvolaný alebo ešte nebol udelený.",
                     "Ak chcete kanál používať, udeľte súhlas v portáli Redimo."),
    "suhlas_caka": ("Súhlas domácnosti čaká na potvrdenie.", "Potvrďte ho v portáli Redimo."),
    "suhlas_pozastaveny": ("Súhlas domácnosti je pozastavený.",
                           "Ak chcete kanál používať, obnovte ho v portáli Redimo."),
    "suhlas_podpory": ("Chýba alebo je pozastavený súhlas pre podporu Redimo.",
                       "Skontrolujte ho v portáli Redimo."),
    "kanal_vypnuty": ("Kanál je v portáli Redimo vypnutý.", "Ak ho chcete používať, zapnite ho tam."),
    "brana_pozastavena": ("Celá brána domácnosti je pozastavená.", "Pozrite v portáli Redimo, ako ju obnoviť."),
}


def veta_dovodu(kod: str) -> str:
    co, rada = DOVODY[kod]
    return f"{co} {rada} Správy počkajú a potom odídu samy, ostatné v domácnosti beží ďalej."


def dovod_z_me(odpoved, domacnost: str, prazdne_peers: bool) -> str | None:
    """Prečo kanál stojí podľa GET /me: kód z DOVODY, "" keď mu nič nebráni, None keď odpovedi
    nerozumieme. `prazdne_peers`: GET /peers vrátil oba zoznamy prázdne."""
    projekty = odpoved.get("projects") if isinstance(odpoved, dict) else None
    if not isinstance(projekty, list):
        return None
    if not projekty:
        return "suhlas_chyba"
    nase = [p for p in projekty if isinstance(p, dict) and domacnost in p.values()]
    suhlasy = nase[0].get("grants") if len(nase) == 1 else None
    if not isinstance(suhlasy, list) or not suhlasy:
        return None
    stavy = [s.get("status") if isinstance(s, dict) else None for s in suhlasy]
    if any(s not in ("pending", "suspended", "active") for s in stavy):
        return None
    if "suspended" in stavy:
        return "suhlas_pozastaveny"
    if "pending" in stavy:
        return "suhlas_caka"
    otvoreny = nase[0].get("channel_open")
    if otvoreny is False:
        return "kanal_vypnuty"
    if otvoreny is not True:
        return None
    return "suhlas_podpory" if prazdne_peers else ""


@dataclass(frozen=True)
class Overenie:
    """stav: nova (nadväzuje), medzera, zname (správa s týmto id a obsahom už prišla),
    odmietnuta, nepotvrdena (kľúč nie je z vydania, neodpovedá sa nič).
    `spotrebuje` = odmietnutá správa aj tak minula svoje číslo."""
    stav: str
    dovod: str | None = None
    spotrebuje: bool = False


_TVAR_OBALKY = {
    "v": _cislo(VERZIA_OBALKY, VERZIA_OBALKY), "id": _vzor(UUID4_RE.pattern), "ts": je_ts,
    "from": _retazec, "kid": _retazec, "agent": _null(_retazec), "human": lambda x: x is None,
    "to": _retazec, "project": _retazec, "thread": _vzor(UUID_RE.pattern),
    "type": _jedno("request", "response"), "priority": _retazec,
    "reply_to": _null(_vzor(UUID_RE.pattern)), "seq": _cislo(1, MAX_CISLO),
    "body_sha256": _retazec, "body": lambda x: True, "sig": _retazec,
}


def _podpis_sedi(obalka: dict, jwk: dict) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        x = base64.urlsafe_b64decode(jwk["x"] + "=" * (-len(jwk["x"]) % 4))
        Ed25519PublicKey.from_public_bytes(x).verify(
            base64.b64decode(obalka["sig"], validate=True), _podpisany_vstup(obalka))
        return True
    except (InvalidSignature, ValueError):
        return False


def over(obalka, kluce: dict, teraz: datetime, domacnost: str, *, ocakavane_seq: int = 1,
         videne=lambda id: None, prijate_seq=lambda seq: False,
         zneplatnene=frozenset(), agent_podpory: str | None = None) -> Overenie:
    """Overí prijatú správu v poradí z kapitoly Prijatie správy, prvý neúspech končí.
    kluce sú platné kľúče odosielateľa, videne(id) vráti odtlačok obsahu už uloženej správy, prijate_seq(seq)
    či číslo už prišlo, zneplatnene sú kid, ktoré príjemca natrvalo prestal prijímať. Predvolene prijíma
    domácnosť od podpory; s `agent_podpory` prijíma podpora Redimo od domácnosti."""
    od, prijemcovia, akcie, odpovede = (
        (DRUHA_STRANA, ("side:client", f"agent:{domacnost}-agent"), OD_REDIMA, VYSLEDKY) if agent_podpory is None
        else (domacnost, ("side:redimo", f"agent:{agent_podpory}"), OD_DOMACNOSTI, ("ping",)))

    def odmietni(dovod, spotrebuje=False):
        return Overenie("odmietnuta", dovod, spotrebuje)

    try:
        _skontroluj(_TVAR_OBALKY, obalka, "envelope")
        canonical(obalka)
    except ChybaProtokolu:
        return odmietni("schema")
    if obalka["from"] != od:
        return odmietni("unknown_sender")
    if obalka["kid"] in zneplatnene:
        return odmietni("unknown_key")
    if obalka["kid"] not in kluce:
        return Overenie("nepotvrdena", "unknown_key")
    if obalka["project"] != domacnost or obalka["to"] not in prijemcovia:
        return odmietni("unknown_recipient")
    if obalka["body_sha256"] != odtlacok(obalka["body"]):
        return odmietni("body_hash")
    if not _podpis_sedi(obalka, kluce[obalka["kid"]]):
        return odmietni("signature")
    znamy = videne(obalka["id"])
    if znamy is not None:
        return Overenie("zname") if znamy == odtlacok_obsahu(obalka) else odmietni("replay")
    ts = datetime.fromisoformat(obalka["ts"])
    if not teraz.astimezone(timezone.utc) - MAX_DOZADU <= ts <= teraz + MAX_NAPRED:
        return odmietni("too_old")
    if obalka["seq"] < ocakavane_seq or prijate_seq(obalka["seq"]):
        return odmietni("replay")
    try:
        skontroluj_telo(obalka["type"], obalka["body"])
    except ChybaProtokolu:
        return odmietni("schema", True)
    akcia = akcia_tela(obalka["body"])
    if (obalka["reply_to"] is None or akcia not in odpovede) if obalka["type"] == "response" else akcia not in akcie:
        return odmietni("schema", True)
    return Overenie("nova" if obalka["seq"] == ocakavane_seq else "medzera")
