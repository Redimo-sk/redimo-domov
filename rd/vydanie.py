"""Overenie zoznamu vydaní a overenie, rozbalenie a prepnutie podpísaného vydania. Beží v domácnosti.

Súpis aj podpis sa prečítajú raz a overujú sa presne tie bajty, z ktorých sa potom číta.
Bez platného podpisu sa obsah súpisu nepoužije. Každá chyba je ChybaVydania s vetou pre človeka.

Vydanie platí s podpisom Redima (`over`). Keď centrála siete domácností dlho mlčí, môže platiť aj s rozhodnutím
rady (`over_radou`), ale vždy len po potvrdení majiteľom. Sú to dve oddelené cesty: jedna druhú nenahrádza.
"""
from __future__ import annotations

import base64
import calendar
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone


class ChybaVydania(Exception):
    """Vydanie sa neoverilo alebo sa nedá bezpečne rozbaliť."""


class ChybaPodpisu(ChybaVydania):
    """Podpis nesedí s obsahom. Pri zozname vydaní to môže byť aj výmena súboru počas sťahovania."""


class StaryZoznam(ChybaVydania):
    """Zoznam vydaní je pravý, ale už neplatí alebo je starší než ten, ktorý domácnosť videla."""


@dataclass(frozen=True)
class Vydanie:
    verzia: str
    commit: str
    najstarsia: str
    zavaznost: str
    moduly: tuple
    odtlacok_archivu: str
    subory: dict          # cesta -> {"sha256": str, "velkost": int, "prava": int}
    priecinok: str
    suhlas: tuple = ()    # nové toky údajov, poskytovatelia AI a citlivé funkcie; ostávajú vypnuté
    od_rady: bool = False # človek pri ňom vidí OZNACENIE_RADY


ZAVAZNOSTI = ("bezna", "dolezita", "bezpecnostna")
KANALY = ("skusobne", "stabilne")
MAX_VELKOST = 500 * 1024 ** 2


@dataclass(frozen=True)
class Polozka:
    """Jedno vydanie v zozname vydaní."""
    verzia: str
    zavaznost: str
    najstarsia: str
    kanal: str
    podiel: int
    zmeny: tuple
    cesta: str
    velkost: int
    odtlacok_supisu: str


@dataclass(frozen=True)
class Zoznam:
    poradie: int
    vydane: float         # sekundy od roku 1970, UTC
    plati_do: float
    vydania: tuple


def _cisla(verzia):
    if not isinstance(verzia, str) or not re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,2}\.[0-9]{1,5}", verzia):
        raise ChybaVydania("Neplatná verzia '%s' (očakáva sa RRRR.M.P)." % verzia)
    return tuple(int(c) for c in verzia.split("."))


def _openssl(argumenty):
    return subprocess.run(["openssl", *argumenty], capture_output=True, stdin=subprocess.DEVNULL)


def _precitaj(priecinok, meno):
    try:
        with open(os.path.join(priecinok, meno), "rb") as f:
            return f.read()
    except OSError:
        raise ChybaVydania("V priečinku vydania chýba súbor '%s'." % meno) from None


def _over_podpis(supis: bytes, podpis: bytes, kluce, co="súpisu") -> None:
    """Overí podpis nad presne týmito bajtmi niektorým verejným kľúčom Redima."""
    cesty = sorted(glob.glob(os.path.join(kluce, "*.pub")))
    if not cesty:
        raise ChybaVydania(
            "V priečinku kľúčov '%s' nie je žiadny verejný kľúč (*.pub). "
            "Bez kľúča sa vydanie nedá overiť a odmieta sa." % kluce)
    with tempfile.TemporaryDirectory() as sukromny:      # openssl číta zo súboru, nikto iný sem nevidí
        subory = [os.path.join(sukromny, meno) for meno in ("supis", "podpis")]
        for cesta, obsah in zip(subory, (supis, podpis)):
            with open(cesta, "wb") as f:
                f.write(obsah)
        for pub in cesty:
            if _openssl(["pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", pub,
                         "-sigfile", subory[1], "-in", subory[0]]).returncode == 0:
                return
    raise ChybaPodpisu(
        "Podpis %s sa neoveril žiadnym známym verejným kľúčom. "
        "Vydanie môže byť pozmenené alebo pochádza od cudzieho zdroja; odmieta sa." % co)


def cas_z_textu(text) -> float:
    """Čas v tvare 2027-02-05T18:00:00Z ako sekundy od roku 1970."""
    try:
        return calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        raise ChybaVydania("Neplatný čas %r (očakáva sa RRRR-MM-DDTHH:MM:SSZ)." % (text,)) from None


def _cele(hodnota, od, po) -> bool:
    return isinstance(hodnota, int) and not isinstance(hodnota, bool) and od <= hodnota <= po


def _polozka(z) -> Polozka:
    if not isinstance(z, dict) or not {"verzia", "zavaznost", "najstarsia", "kanal", "podiel", "zmeny", "cesta",
                                       "velkost", "odtlacok_supisu"} <= set(z):
        raise ChybaVydania("V zozname vydaní je neúplný záznam.")
    _cisla(z["verzia"])
    _cisla(z["najstarsia"])
    zmeny = z["zmeny"]
    if (z["zavaznost"] not in ZAVAZNOSTI or z["kanal"] not in KANALY or not _cele(z["podiel"], 0, 100)
            or not _cele(z["velkost"], 1, MAX_VELKOST) or not _je_hex(z["odtlacok_supisu"], 64)
            or not isinstance(zmeny, list) or not zmeny or not all(isinstance(v, str) and v.strip() for v in zmeny)):
        raise ChybaVydania("V zozname vydaní je neplatný záznam vydania %s." % z["verzia"])
    # Cesta sa pripája k adrese z nastavenia, preto nesmie viesť inam ani späť.
    if not isinstance(z["cesta"], str) or not re.fullmatch(r"(?:[A-Za-z0-9][A-Za-z0-9._-]*/)+", z["cesta"]):
        raise ChybaVydania("V zozname vydaní je neplatná cesta vydania %s." % z["verzia"])
    podiel = 100 if z["zavaznost"] == "bezpecnostna" else z["podiel"]
    return Polozka(z["verzia"], z["zavaznost"], z["najstarsia"], z["kanal"], podiel, tuple(zmeny), z["cesta"],
                   z["velkost"], z["odtlacok_supisu"])


def over_zoznam(json_bajty: bytes, podpis_bajty: bytes, kluce, teraz, posledne_poradie) -> Zoznam:
    """Overí podpis zoznamu vydaní, jeho platnosť v čase `teraz` a že nie je starší než už videný."""
    _over_podpis(json_bajty, podpis_bajty, kluce, "zoznamu vydaní")
    try:
        data = json.loads(json_bajty.decode("utf-8"))
    except ValueError as e:
        raise ChybaVydania("Zoznam vydaní sa nedá prečítať: %s" % e) from None
    if not isinstance(data, dict) or data.get("format") != 1:
        raise ChybaVydania("Zoznam vydaní má tvar, ktorému táto verzia nerozumie.")
    if not _cele(data.get("poradie"), 1, 10 ** 9) or not isinstance(data.get("vydania"), list):
        raise ChybaVydania("V zozname vydaní chýba poradie alebo vydania.")
    vydane, plati_do = cas_z_textu(data.get("vydane")), cas_z_textu(data.get("plati_do"))
    vydania = tuple(_polozka(z) for z in data["vydania"])
    if len({v.verzia for v in vydania}) != len(vydania):
        raise ChybaVydania("V zozname vydaní je tá istá verzia dvakrát.")
    if data["poradie"] < (posledne_poradie or 0):
        raise StaryZoznam("Zoznam vydaní je starší než ten, ktorý domácnosť už videla; odmieta sa.")
    if teraz >= plati_do:
        raise StaryZoznam("Zoznam vydaní už neplatí, k aktuálnemu sa domácnosť nevie dostať.")
    return Zoznam(data["poradie"], vydane, plati_do, vydania)


def _rozbor_supisu(supis: bytes):
    """Overí tvar súpisu. Volá sa až po úspešnom overení podpisu tých istých bajtov."""
    try:
        data = json.loads(supis.decode("utf-8"))
    except ValueError as e:
        raise ChybaVydania("Súpis SUPIS.json sa nedá prečítať: %s" % e) from None
    if not isinstance(data, dict):
        raise ChybaVydania("Súpis SUPIS.json nie je objekt.")
    for pole in ("verzia", "commit", "najstarsia", "zavaznost", "odtlacok_archivu", "subory"):
        if pole not in data:
            raise ChybaVydania("V súpise chýba pole '%s'." % pole)
    try:
        _cisla(data["verzia"])
        _cisla(data["najstarsia"])
    except ChybaVydania as e:
        raise ChybaVydania("V súpise je neplatná verzia: %s" % e) from None
    if not _je_hex(data["commit"], 40) or not _je_hex(data["odtlacok_archivu"], 64):
        raise ChybaVydania("V súpise je neplatný odtlačok (očakáva sa SHA-1 commitu a SHA-256 archívu).")
    subory = {}
    if not isinstance(data["subory"], list):
        raise ChybaVydania("Pole 'subory' v súpise nie je zoznam.")
    for z in data["subory"]:
        if not isinstance(z, dict) or not all(k in z for k in ("cesta", "velkost", "prava", "sha256")):
            raise ChybaVydania("V súpise je neúplný záznam súboru.")
        if not _je_hex(z["sha256"], 64):
            raise ChybaVydania("V súpise je neplatný odtlačok súboru '%s'." % z["cesta"])
        try:
            prava = int(str(z["prava"]), 8)
        except ValueError:
            raise ChybaVydania("V súpise sú neplatné práva súboru '%s'." % z["cesta"]) from None
        subory[z["cesta"]] = {"sha256": z["sha256"], "velkost": int(z["velkost"]), "prava": prava}
    suhlas = data.setdefault("suhlas", [])
    if not isinstance(suhlas, list) or not all(isinstance(s, str) and s.strip() for s in suhlas):
        raise ChybaVydania("Pole 'suhlas' v súpise nie je zoznam viet.")
    moduly = data.get("moduly", [])
    return data, subory, tuple(moduly)


def _je_hex(hodnota, dlzka):
    return (isinstance(hodnota, str) and len(hodnota) == dlzka
            and all(c in "0123456789abcdef" for c in hodnota))


def over(priecinok, kluce, teraz) -> Vydanie:
    """Overí podpis, odtlačok archívu a časové okno verzie; vráti Vydanie.

    `teraz` je verzia aktuálne nainštalovaná v domácnosti. Platí
    najstarsia <= teraz < verzia; starší alebo rovnaký balík sa odmietne.
    """
    supis = _precitaj(priecinok, "SUPIS.json")
    _over_podpis(supis, _precitaj(priecinok, "SUPIS.sig"), kluce)
    return _over_obsah(priecinok, supis, teraz)


def _over_obsah(priecinok, supis: bytes, teraz) -> Vydanie:
    """Odtlačok archívu a okno verzie. Volá sa až po overení, že súpis je pravý."""
    data, subory, moduly = _rozbor_supisu(supis)

    verzia = data["verzia"]
    archiv = os.path.join(priecinok, "redimo-domov-%s.tar.gz" % verzia)
    if not os.path.isfile(archiv):
        raise ChybaVydania("V priečinku vydania chýba archív '%s'." % os.path.basename(archiv))
    h = hashlib.sha256()
    with open(archiv, "rb") as f:
        for kus in iter(lambda: f.read(1 << 20), b""):
            h.update(kus)
    if h.hexdigest() != data["odtlacok_archivu"]:
        raise ChybaVydania(
            "Odtlačok archívu nesedí so súpisom; archív je pozmenený alebo poškodený. "
            "Vydanie sa odmieta a nič sa nemení.")

    nv, nt, nn = _cisla(verzia), _cisla(teraz), _cisla(data["najstarsia"])
    if not nn <= nt < nv:
        if nt >= nv:
            raise ChybaVydania(
                "Vydanie %s nie je novšie než nainštalovaná verzia %s; "
                "návrat na staršiu alebo rovnakú verziu nie je povolený." % (verzia, teraz))
        raise ChybaVydania(
            "Nainštalovaná verzia %s je staršia než najnižšia podporovaná %s; "
            "na vydanie %s sa nedá prejsť priamo." % (teraz, data["najstarsia"], verzia))

    return Vydanie(
        verzia=verzia,
        commit=data["commit"],
        najstarsia=data["najstarsia"],
        zavaznost=str(data["zavaznost"]),
        moduly=moduly,
        odtlacok_archivu=data["odtlacok_archivu"],
        subory=subory,
        priecinok=priecinok,
        suhlas=tuple(data["suhlas"]),
    )


# --- vydanie, ktoré schválila rada domácností -----------------------------------------------------

OZNACENIE_RADY = "Schválila rada domácností, Redimo ho neposúdilo."
VZDY_SA_MENI = frozenset(("VERZIA", "ZMENY.md"))
# Čo rada nesmie zmeniť nikdy, ani dvoma tretinami: kľúče Redima a pravidlá, podľa ktorých sama rozhoduje.
RADA_NESMIE = ("rd/kluce/", "rd/vydanie.py", "jadro/siet/")
# Údaje modulu. Čokoľvek iné, aj program v priečinku modulu, patrí do pevného základu.
_SUBOR_MODULU = re.compile(r"jadro/moduly/([a-z0-9_-]+)/[A-Za-z0-9_-]+(?:\.[a-z]+)?\.(?:json|md|tpl)")


def _siet():
    """Pravidlá siete sú na jednom mieste v jadre. Načítajú sa, len keď ide o vydanie rady."""
    jadro = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "jadro")
    if jadro not in sys.path:
        sys.path.append(jadro)
    from siet import uzavierka
    return uzavierka


def _podpis_sedi(verejny, sig, bajty: bytes) -> bool:
    """Ed25519 cez openssl. Kľúč aj podpis musia mať jediný platný zápis, ako v sieti."""
    zapis = _siet().zapis
    if not zapis.KLUC(verejny) or not zapis.PODPIS(sig):
        return False
    der = bytes.fromhex("302a300506032b6570032100") + zapis.z_b64url(verejny)
    pem = b"-----BEGIN PUBLIC KEY-----\n" + base64.b64encode(der) + b"\n-----END PUBLIC KEY-----\n"
    with tempfile.TemporaryDirectory() as sukromny:
        cesty = [os.path.join(sukromny, meno) for meno in ("kluc", "podpis", "vstup")]
        for cesta, obsah in zip(cesty, (pem, base64.b64decode(sig), bajty)):
            with open(cesta, "wb") as f:
                f.write(obsah)
        return _openssl(["pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", cesty[0],
                         "-sigfile", cesty[1], "-in", cesty[2]]).returncode == 0


def _over_doklad(priecinok, odtlacok, hlavny, stav_siete, cas):
    """Rozhodnutie rady o presne tomto súpise."""
    siet = _siet()
    try:
        balik = siet.proto.nacitaj_prisne(_precitaj(priecinok, "RADA.json").decode("utf-8"))
        r = siet.over_balik(balik, hlavny, stav_siete, datetime.fromtimestamp(cas, timezone.utc), _podpis_sedi)
    except (siet.ChybaSiete, ValueError) as e:
        raise ChybaVydania("Rozhodnutie rady sa neoverilo: %s Vydanie sa odmieta." % e) from None
    if (r.navrh["vec"], r.navrh["odtlacok"]) != ("vydanie", odtlacok):
        raise ChybaVydania("Rada rozhodla o inom vydaní, než je toto. Odmieta sa.")
    return r


def _strom(koren) -> dict:
    """{cesta: (odtlačok, práva)} nainštalovaného stromu."""
    subory = {}
    for priecinok, podpriecinky, mena in os.walk(koren):
        podpriecinky[:] = [p for p in podpriecinky if p != "__pycache__"]
        for meno in mena:
            cesta = os.path.join(priecinok, meno)
            with open(cesta, "rb") as f:
                subory[os.path.relpath(cesta, koren).replace(os.sep, "/")] = (
                    hashlib.sha256(f.read()).hexdigest(), os.stat(cesta).st_mode & 0o7777)
    return subory


def _over_rozsah(v: Vydanie, r, strom, teraz, zapnute_moduly) -> None:
    """Rada smie vydať len bezpečnostnú opravu toho, čo už je, alebo nové moduly, ktoré ostanú vypnuté.
    Porovnáva sa so stromom v domácnosti, nie s tým, čo o sebe tvrdí vydanie."""
    if (_text_suboru(os.path.join(strom, "VERZIA")) or "").strip() != teraz:
        raise ChybaVydania("Nedá sa zistiť, čo vydanie rady mení, lebo chýba strom verzie %s. Odmieta sa." % teraz)
    doteraz = _strom(strom)
    nove = sorted(set(v.subory) - set(doteraz))
    zmenene = sorted(c for c, z in v.subory.items() if c in doteraz and doteraz[c] != (z["sha256"], z["prava"])
                     and c not in VZDY_SA_MENI)
    if odobrate := sorted(set(doteraz) - set(v.subory)):
        raise ChybaVydania("Vydanie rady odoberá súbor '%s'. To smie len Redimo; odmieta sa." % odobrate[0])
    if zakazane := [c for c in nove + zmenene if c.startswith(RADA_NESMIE)]:
        raise ChybaVydania("Vydanie rady mení '%s'. Kľúče a pravidlá siete smie meniť len Redimo; odmieta sa."
                           % zakazane[0])
    if r.navrh["bezpecnostny"]:
        if v.zavaznost != "bezpecnostna" or v.suhlas or nove:
            raise ChybaVydania("Bezpečnostná oprava od rady smie len opraviť, čo už v domácnosti je. Toto vydanie "
                               "pridáva niečo nové; odmieta sa.")
        if not r.na_zaklad and not all(_SUBOR_MODULU.fullmatch(c) for c in zmenene):
            raise ChybaVydania("Vydanie rady mení pevný základ, ale súhlasilo menej než dve tretiny rady; odmieta sa.")
        return
    moduly = {c.split("/")[2] for c in doteraz if c.startswith("jadro/moduly/")}
    pridane = [m and m[1] for m in map(_SUBOR_MODULU.fullmatch, nove)]
    if v.zavaznost == "bezpecnostna" or zmenene or not pridane or None in pridane or set(pridane) & moduly:
        raise ChybaVydania("Rada smie okrem bezpečnostných opráv pridať len nové vypnuté moduly. Toto vydanie mení "
                           "aj niečo iné; odmieta sa.")
    if zapnute := sorted(set(pridane) & set(zapnute_moduly)):
        raise ChybaVydania("Modul '%s' je v profile zapnutý, spustil by sa hneď. Najprv ho vypnite príkazom "
                           "bin/domov modul vypni %s." % (zapnute[0], zapnute[0]))


def over_radou(priecinok, hlavny, teraz, *, strom, zapnute_moduly, stav_siete, potvrdeny_supis, cas) -> Vydanie:
    """Overí vydanie, ktoré namiesto podpisu Redima nesie rozhodnutie rady (súbor RADA.json).

    hlavny            verejný hlavný kľúč centrály z nainštalovaného vydania
    teraz, strom      nainštalovaná verzia a priečinok, v ktorom je rozbalená
    zapnute_moduly    moduly zapnuté v profile domácnosti
    stav_siete        čo o sieti vie vlastný uzol, pozri siet.uzavierka.over_balik
    potvrdeny_supis   odtlačok súpisu, ktorý potvrdil majiteľ, keď videl OZNACENIE_RADY
    cas               teraz v sekundách od roku 1970
    """
    supis = _precitaj(priecinok, "SUPIS.json")
    odtlacok = hashlib.sha256(supis).hexdigest()
    if potvrdeny_supis != odtlacok:
        raise ChybaVydania("Vydanie, ktoré schválila rada domácností, musí najprv potvrdiť majiteľ. Nič sa nezmenilo.")
    r = _over_doklad(priecinok, odtlacok, hlavny, stav_siete, cas)
    v = _over_obsah(priecinok, supis, teraz)
    _over_rozsah(v, r, strom, teraz, zapnute_moduly)
    return replace(v, od_rady=True)


# --- rozbalenie a prepnutie ------------------------------------------------------------------------


def _bezpecna_cesta(meno):
    """Cesta člena archívu musí byť jednoduchá a viesť dovnútra vydania."""
    if not meno or "\x00" in meno or any(c in ("", ".", "..") for c in meno.split("/")):
        raise ChybaVydania("Archív obsahuje cestu mimo stromu ('%s'); odmieta sa." % meno)
    return os.path.join(*meno.split("/"))


def rozbal(vydanie: Vydanie, koren="/opt/redimo-domov") -> str:
    """Rozbalí overený archív do dočasného priečinka a premenuje ho na koren/<verzia>.

    Archív smie mať len obyčajné súbory a priečinky, žiadne odkazy. Každý súbor musí byť
    v podpísanom súpise s rovnakým obsahom a naopak. Existujúci priečinok sa neprepíše.
    """
    os.makedirs(koren, exist_ok=True)
    _cisla(vydanie.verzia)
    ciel = os.path.join(koren, vydanie.verzia)
    if os.path.lexists(ciel):
        raise ChybaVydania("Priečinok '%s' už existuje; existujúce vydanie sa neprepíše." % ciel)
    archiv = os.path.join(vydanie.priecinok, "redimo-domov-%s.tar.gz" % vydanie.verzia)
    docasny = tempfile.mkdtemp(prefix=".rozbal-", dir=koren)
    try:
        viden = set()
        with tarfile.open(archiv, "r:gz") as tar:
            for clen in tar.getmembers():
                cesta = os.path.join(docasny, _bezpecna_cesta(clen.name))
                if clen.isdir():
                    os.makedirs(cesta, exist_ok=True)
                    continue
                if not clen.isreg():
                    raise ChybaVydania(
                        "Archív obsahuje zakázaný člen '%s' (odkaz, zariadenie alebo rúra); odmieta sa." % clen.name)
                zaznam = vydanie.subory.get(clen.name)
                if zaznam is None:
                    raise ChybaVydania(
                        "Archív obsahuje súbor '%s', ktorý nie je v podpísanom súpise." % clen.name)
                data = tar.extractfile(clen).read()
                if (hashlib.sha256(data).hexdigest(), len(data), clen.mode & 0o7777) != (
                        zaznam["sha256"], zaznam["velkost"], zaznam["prava"]) or clen.name in viden:
                    raise ChybaVydania(
                        "Súbor '%s' v archíve nesedí s podpísaným súpisom "
                        "(odtlačok, veľkosť alebo práva)." % clen.name)
                viden.add(clen.name)
                os.makedirs(os.path.dirname(cesta), exist_ok=True)
                fd = os.open(cesta, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                os.chmod(cesta, zaznam["prava"])
        chybajuce = sorted(set(vydanie.subory) - viden)
        if chybajuce:
            raise ChybaVydania("V archíve chýbajú súbory zo súpisu: %s." % ", ".join(chybajuce[:5]))
        os.chmod(docasny, 0o755)
        os.rename(docasny, ciel)
    except BaseException:
        shutil.rmtree(docasny, ignore_errors=True)
        raise
    # Až táto značka dovolí verziu zapnúť; priečinok, ktorý neprešiel overením, ju nemá.
    _zapis_text(_znacka(koren, vydanie.verzia), vydanie.commit + "\n")
    return ciel


def _znacka(koren, verzia):
    return os.path.join(koren, ".overene-" + verzia)


def _zapis_text(cesta, text):
    with open(cesta + ".docasny", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(cesta + ".docasny", cesta)


def _text_suboru(cesta) -> str | None:
    try:
        with open(cesta, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def aktualna(koren) -> str | None:
    """Verzia, na ktorú ukazuje odkaz `aktualna`, alebo None."""
    odkaz = os.path.join(koren, "aktualna")
    return os.path.basename(os.readlink(odkaz)) if os.path.islink(odkaz) else None


def _over_ciel(koren, verzia):
    _cisla(verzia)                      # len meno verzie, nikdy cesta
    ciel = os.path.join(koren, verzia)
    if os.path.islink(ciel) or not os.path.isdir(ciel) or not os.path.isfile(_znacka(koren, verzia)):
        raise ChybaVydania("Verzia '%s' v %s nie je overená a rozbalená; zapnúť sa nedá." % (verzia, koren))


def _prehod(koren, verzia):
    docasny = os.path.join(koren, ".aktualna.docasny.%d" % os.getpid())
    if os.path.lexists(docasny):
        os.unlink(docasny)
    os.symlink(verzia, docasny)
    os.replace(docasny, os.path.join(koren, "aktualna"))


def prepni(koren, verzia) -> str | None:
    """Zapne novšiu overenú verziu a vráti predošlú (alebo None)."""
    predosla = aktualna(koren)
    if predosla is not None and _cisla(verzia) <= _cisla(predosla):
        raise ChybaVydania("Verzia %s nie je novšia než zapnutá %s; na návrat slúži `vrat`." % (verzia, predosla))
    _over_ciel(koren, verzia)           # skôr, než sa zmení zápis, na čo sa dá vrátiť
    zapis = os.path.join(koren, ".predosla")
    povodny = _text_suboru(zapis)
    if predosla is not None:
        _zapis_text(zapis, predosla + "\n")
    try:
        _prehod(koren, verzia)
    except OSError:
        if povodny is not None:
            _zapis_text(zapis, povodny)
        elif predosla is not None:
            os.unlink(zapis)
        raise
    return predosla


def vrat(koren) -> str:
    """Po neúspešnej skúške zapne verziu, ktorá bežala pred poslednou aktualizáciou."""
    predosla = (_text_suboru(os.path.join(koren, ".predosla")) or "").strip()
    if not predosla:
        raise ChybaVydania("Nie je zapísaná predošlá verzia, na ktorú by sa dalo vrátiť.")
    _over_ciel(koren, predosla)
    _prehod(koren, predosla)
    return predosla
