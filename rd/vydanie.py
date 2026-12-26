"""Overenie zoznamu vydaní a overenie, rozbalenie a prepnutie podpísaného vydania. Beží v domácnosti.

Súpis aj podpis sa prečítajú raz a overujú sa presne tie bajty, z ktorých sa potom číta.
Bez platného podpisu sa obsah súpisu nepoužije. Každá chyba je ChybaVydania s vetou pre človeka.

Vydanie platí s podpisom Redima (`over`). Keď centrála siete domácností dlho mlčí, môže platiť aj s rozhodnutím
rady (`over_radou`), ale vždy len po potvrdení majiteľom. Vydanie vetvy (`over_vetvu`) hlavnú verziu nikdy nenahradí, z neho
sa berú len súbory, ktoré vetva meniť smie. Sú to oddelené cesty: jedna druhú nenahrádza.

S hlavným vydaním ide `hlavna.bundle`: vetva `main`, v ktorej má každé vydanie jeden zápis Gitu. Je to spoločný základ, nad
ktorým si domácnosti ponúkajú zmeny, preto musí mať zápis presne tie súbory, ktoré sa nainštalujú. Overí sa to výpočtom,
program git na počítači s Proxmoxom nie je.
"""
from __future__ import annotations

import base64
import calendar
import glob
import gzip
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
    zapis: str = ""       # zápis vetvy `main` v HLAVNA; vydanie vetvy ho nemá


ZAVAZNOSTI = ("bezna", "dolezita", "bezpecnostna")
KANALY = ("skusobne", "stabilne")
VYVOJ = "-vyvoj"        # koniec čísla verzie z repozitára, ktorá nemá podpis vydania
MAX_VELKOST = 500 * 1024 ** 2
HLAVNA, MAX_HLAVNA = "hlavna.bundle", 64 * 1024 ** 2
# Skúšobný kľúč spoznáme podľa mena. Platí len na počítači, ktorý správca označil textom „ano“ v tomto súbore.
SKUSOBNY, SKUSOBNY_POCITAC = "skusobny", "/etc/redimo-domov/skusobny"
# Vydania Redima sú vo verejnom repozitári na GitHube: zoznam vo vetve `vydania`, balíky ako prílohy vydaní (Releases) s menom
# podľa verzie. Predvolené adresy sú len tu. Dôvera stojí na podpise, nie na adrese.
GITHUB = "Redimo-sk/redimo-domov"
ADRESA_ZOZNAMU = f"https://raw.githubusercontent.com/{GITHUB}/vydania/"
ADRESA_PRILOH = f"https://github.com/{GITHUB}/releases/download/"
# Prílohu GitHub vydáva presmerovaním na svoj server súborov. Na iný server sa presmerovanie nenasleduje.
HOSTITELIA_GITHUBU = frozenset(("github.com", "raw.githubusercontent.com", "objects.githubusercontent.com",
                                "release-assets.githubusercontent.com"))
RE_WEB = re.compile(r"https://[^\s/@?#]+/(?:[^\s?#]*/)?")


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
    prilohy: str = ""     # adresa, pod ktorou je `cesta`; prázdna znamená vedľa zoznamu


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


def cisla_domu(verzia):
    """Čísla verzie, ktorá v domácnosti už je, na porovnanie s vydaním. Smie byť aj vývojová, vydanie nikdy: 2027.2.0-vyvoj je
    tesne pred vydaním 2027.2.0."""
    if isinstance(verzia, str) and verzia.endswith(VYVOJ):
        rok, mesiac, poradie = _cisla(verzia.removesuffix(VYVOJ))
        return rok, mesiac, poradie - 0.5
    return _cisla(verzia)


def _openssl(argumenty):
    return subprocess.run(["openssl", *argumenty], capture_output=True, stdin=subprocess.DEVNULL)


def _precitaj(priecinok, meno):
    try:
        with open(os.path.join(priecinok, meno), "rb") as f:
            return f.read()
    except OSError:
        raise ChybaVydania("V priečinku vydania chýba súbor '%s'." % meno) from None


def skusobny_pocitac() -> bool:
    """Počítač na skúšanie. V domácnosti ten súbor nie je, preto skúšobné kľúče odmietne."""
    return (_text_suboru(SKUSOBNY_POCITAC) or "").strip() == "ano"


def platne_kluce(kluce) -> list:
    """Cesty k verejným kľúčom, ktorým táto domácnosť verí."""
    skusobny = skusobny_pocitac()
    return [c for c in sorted(glob.glob(os.path.join(kluce, "*.pub")))
            if skusobny or not os.path.basename(c).startswith(SKUSOBNY)]


def _je_kluc(cesta: str) -> bool:
    """Načíta domácnosť po zapnutí vydania z tejto cesty kľúč? Musí hovoriť to isté čo `platne_kluce`: starý kľúč schovaný pod iným
    menom by inak vyzeral ako zachovaný a dom by po zapnutí veril už len novému."""
    meno = re.fullmatch(r"rd/kluce/([^/]+\.pub)", cesta)
    return bool(meno) and not meno[1].startswith(".") and (skusobny_pocitac() or not meno[1].startswith(SKUSOBNY))


def _over_podpis(supis: bytes, podpis: bytes, kluce, co="súpisu") -> None:
    """Overí podpis nad presne týmito bajtmi niektorým verejným kľúčom Redima."""
    cesty = platne_kluce(kluce)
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
    prilohy = data.get("prilohy", "")
    if not isinstance(prilohy, str) or prilohy and not RE_WEB.fullmatch(prilohy):
        raise ChybaVydania("V zozname vydaní je neplatná adresa príloh (očakáva sa https://…/ s lomkou na konci).")
    vydania = tuple(replace(_polozka(z), prilohy=prilohy) for z in data["vydania"])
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
    except (ValueError, RecursionError) as e:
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
    v = _over_obsah(priecinok, supis, teraz)
    # Nový kľúč prinesie vydanie podpísané starým a jeden doterajší v ňom vždy ostane. Inak by ďalšie nebolo čím overiť.
    nase = {_odtlacok_suboru(c) for c in platne_kluce(kluce)}
    if not nase & {z["sha256"] for c, z in v.subory.items() if _je_kluc(c)}:
        raise ChybaVydania("Vydanie %s neobsahuje žiadny z kľúčov, ktoré domácnosť pozná, ďalšie by už nevedela overiť. "
                           "Odmieta sa." % v.verzia)
    return v


def _over_obsah(priecinok, supis: bytes, teraz) -> Vydanie:
    """Odtlačok archívu a okno verzie hlavnej vetvy. Volá sa až po overení, že súpis je pravý."""
    data, subory, moduly = _rozbor_supisu(supis)
    if "vetva" in data:
        raise ChybaVydania("Toto je vydanie vetvy, nie hlavnej verzie. Odmieta sa.")
    verzia = data["verzia"]
    _over_archiv(priecinok, data)

    nv, nt, nn = _cisla(verzia), cisla_domu(teraz), _cisla(data["najstarsia"])
    if not nn <= nt < nv:
        if nt >= nv:
            raise ChybaVydania(
                "Vydanie %s nie je novšie než nainštalovaná verzia %s; "
                "návrat na staršiu alebo rovnakú verziu nie je povolený." % (verzia, teraz))
        raise ChybaVydania(
            "Nainštalovaná verzia %s je staršia než najnižšia podporovaná %s; "
            "na vydanie %s sa nedá prejsť priamo." % (teraz, data["najstarsia"], verzia))
    v = _vydanie(priecinok, data, subory, moduly)
    return replace(v, zapis=over_hlavnu(v, data.get("hlavna_vetva")))


# --- hlavná vetva vo vydaní -----------------------------------------------------------------------


def _odtlacok_gitu(druh: bytes, data: bytes) -> bytes:
    return hashlib.sha1(b"%s %d\0" % (druh, len(data)) + data).digest()


def strom_gitu(subory) -> str:
    """Odtlačok stromu, aký by pre tieto súbory [(cesta, obsah, práva)] mal Git."""
    koren: dict = {}
    for cesta, data, prava in subory:
        *priecinky, meno = cesta.split("/")
        kde = koren
        for p in priecinky:
            kde = kde.setdefault(p, {})
        kde[meno] = (b"100755" if prava & 0o100 else b"100644", _odtlacok_gitu(b"blob", data))

    def odtlacok(priecinok: dict) -> bytes:
        polozky = []
        for meno, x in priecinok.items():       # Git radí priečinok, akoby sa jeho meno končilo lomkou
            meno = meno.encode("utf-8")
            polozky.append((meno + b"/", b"40000 " + meno, odtlacok(x)) if isinstance(x, dict)
                           else (meno, x[0] + b" " + meno, x[1]))
        return _odtlacok_gitu(b"tree", b"".join(zaciatok + b"\0" + o for _, zaciatok, o in sorted(polozky)))
    return odtlacok(koren).hex()


def over_hlavnu(v: Vydanie, h) -> str:
    """Overí `hlavna_vetva` zo súpisu a vráti zápis. Reťaz je: odtlačok balíka, jeho jediná vetva `main`, jej zápis, strom zápisu
    a súbory archívu. Obsah balíka skontroluje Git, až keď ho domácnosť prevezme do svojho skladu."""
    if not (isinstance(h, dict) and _je_hex(h.get("zapis"), 40) and _je_hex(h.get("odtlacok"), 64)
            and isinstance(h.get("objekt"), str)):
        raise ChybaVydania("V súpise chýba hlavná vetva, spoločný základ na výmenu zmien medzi domácnosťami. Odmieta sa.")
    balik, objekt = _precitaj(v.priecinok, HLAVNA), h["objekt"].encode("utf-8", "surrogatepass")
    if hashlib.sha256(balik).hexdigest() != h["odtlacok"]:
        raise ChybaVydania("Odtlačok súboru %s nesedí so súpisom; je pozmenený alebo poškodený. Odmieta sa." % HLAVNA)
    if (not balik.startswith(b"# v2 git bundle\n%s refs/heads/main\n\nPACK" % h["zapis"].encode())
            or _odtlacok_gitu(b"commit", objekt).hex() != h["zapis"]):
        raise ChybaVydania("Súbor %s nie je vetva main so zápisom, ktorý uvádza súpis. Odmieta sa." % HLAVNA)
    if objekt.split(b"\n", 1)[0] != b"tree " + strom_gitu(_cleny(v, _archiv(v))).encode():
        raise ChybaVydania("Zápis hlavnej vetvy nemá presne tie súbory, ktoré sú v archíve vydania %s. Odmieta sa." % v.verzia)
    return h["zapis"]


def _odtlacok_suboru(cesta) -> str:
    with open(cesta, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _over_archiv(priecinok, data) -> None:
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


def _vydanie(priecinok, data, subory, moduly) -> Vydanie:
    return Vydanie(
        verzia=data["verzia"],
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
# Údaje modulu. Čokoľvek iné, aj program v priečinku modulu, patrí do pevného základu. Patria doň aj celé moduly, ktoré
# strážia dom, tie určuje oblasti.json.
_SUBOR_MODULU = re.compile(r"jadro/moduly/([a-z0-9_-]+)/[A-Za-z0-9_-]+(?:\.[a-z]+)?\.(?:json|md|tpl)")


def _siet():
    """Pravidlá siete sú na jednom mieste v jadre. Načítajú sa, len keď ide o vydanie rady alebo vetvy."""
    jadro = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "jadro")
    if jadro not in sys.path:
        sys.path.append(jadro)
    from siet import uzavierka
    return uzavierka


def _oblasti():
    """Čo je pevný základ, hovoria oblasti programu, ktorý práve beží, teda hlavnej verzie. Nikdy nie posudzované vydanie."""
    _siet()
    from siet.lievik import Oblasti
    return Oblasti.zo_stromu()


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
        if not r.na_zaklad and (_oblasti().zaklad(zmenene) or not all(_SUBOR_MODULU.fullmatch(c) for c in zmenene)):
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


# --- vydanie vetvy ----------------------------------------------------------------------------------

OZNACENIE_VETVY = "Neoverené Redimom."
MAX_VETVA = 64 * 1024 ** 2              # rozbalený strom; hlavná verzia má niekoľko MB
MAX_ZMENENYCH, MAX_SUBOR = 200, 2 * 1024 ** 2
# Čo v priečinku prvej inštalácie leží vedľa hlavnej verzie, a súbory repozitára, ktoré do vydania nejdú.
VEDLA_STROMU = re.compile(
    r"aktualna|\.git|\.aktualna\.docasny\.\d+|\.predosla.*|\.(?:overene|odlozene|rozbal|hlavna)-.*|\d{1,4}\.\d+\.\d+")
SPUSTITELNE = 0o7111                    # právo na spustenie, setuid, setgid a sticky
# Skúška inštalácie na čistom počítači vie počítač reštartovať, podpora a centrála siete bežia mimo domácností. V repozitári sú
# preto, aby ich mohol prevziať nástupca.
MIMO_VYDANIA = frozenset((
    "nastroje/skuska_pocitac.py", "nastroje/skuska_pocitac_odpovede.json", "nastroje/skuska_pocitac_dom.yaml",
    "testy/test_skuska_pocitac.py",
    "podpora/podpora.py", "podpora/pravidla.json", "podpora/redimo-podpora.service", "podpora/schema.sql",
    "podpora/instaluj.py", "docs/PODPORA.md", "testy/test_podpora.py", "testy/test_podpora_cesta.py",
    "testy/test_podpora_instaluj.py",
    "jadro/siet/centrala.py", "jadro/siet/sluzba_centrala.py", "nastroje/centrala_kluce.py", "docs/CENTRALA.md",
    "testy/test_siet_centrala.py", "instalacia/centrala/databaza.sql", "instalacia/centrala/redimo-centrala-kolo.service",
    "instalacia/centrala/redimo-centrala-kolo.timer", "instalacia/centrala/redimo-centrala-kluce.service",
    "instalacia/centrala/redimo-centrala-podpis.service",
    "instalacia/centrala/redimo-centrala-portal.service", "instalacia/centrala/redimo-centrala-uzly.service",
    "instalacia/centrala/redimo-rele.service", "instalacia/centrala/rele.toml", "instalacia/centrala/vstup-nginx.conf"))


@dataclass(frozen=True)
class VydanieVetvy:
    vydanie: Vydanie
    vetva: object                       # siet.vetva.Vetva
    odtlacok: str                       # súpis; toto potvrdzuje majiteľ
    zmeny: tuple                        # čo o vydaní napísali jej zakladatelia
    podpisali: tuple
    zmenene: tuple                      # cesty, ktoré sú iné alebo nové
    vynechane: tuple

    @property
    def moduly(self) -> tuple:
        """Moduly, ktoré vetva mení, pridáva alebo vynecháva."""
        return tuple(sorted({c.split("/")[2] for c in self.zmenene + self.vynechane if c.startswith("jadro/moduly/")}))


def _hlavny_strom(strom) -> dict:
    return {c: h for c, h in _strom(strom).items() if c not in MIMO_VYDANIA and not VEDLA_STROMU.fullmatch(c.split("/")[0])}


def _over_zaklad(subory: dict, strom, teraz) -> tuple:
    """Pevný základ vetvy musí byť do bajtu hlavná verzia, ktorá v domácnosti beží. Porovnáva sa so stromom na disku a podľa
    jeho zoznamu, nie podľa toho, čo o sebe tvrdí vydanie. Vráti (zmenené a nové, vynechané) súbory."""
    if (_text_suboru(os.path.join(strom, "VERZIA")) or "").strip() != teraz:
        raise ChybaVydania("Nedá sa zistiť, čo vetva mení, lebo chýba strom hlavnej verzie %s. Odmieta sa." % teraz)
    oblasti, doteraz = _oblasti(), _hlavny_strom(strom)
    zmenene = []
    for cesta, z in sorted(subory.items()):
        if cesta in VZDY_SA_MENI:
            continue
        stary = doteraz.get(cesta)
        rovnake = stary is not None and stary[0] == z["sha256"]
        if z["prava"] & 0o002 or z["prava"] & SPUSTITELNE != (stary[1] & SPUSTITELNE if rovnake else 0):
            raise ChybaVydania("Vetva mení práva súboru '%s'. To smie len hlavná verzia; odmieta sa." % cesta)
        if rovnake:
            continue
        if not oblasti.smie_vetva(cesta):
            raise ChybaVydania("Vetva %s '%s', ktorý patrí do pevného základu. Ten smie meniť len hlavná verzia; odmieta sa."
                               % ("pridáva súbor" if stary is None else "mení súbor", cesta))
        if z["velkost"] > MAX_SUBOR:
            raise ChybaVydania("Súbor '%s' z vetvy je priveľký; odmieta sa." % cesta)
        zmenene.append(cesta)
    vynechane = sorted(set(doteraz) - set(subory) - VZDY_SA_MENI)
    if zle := [c for c in vynechane if not oblasti.smie_vetva(c)]:
        raise ChybaVydania("Vo vetve chýba súbor '%s' z pevného základu; odmieta sa." % zle[0])
    if len(zmenene) + len(vynechane) > MAX_ZMENENYCH:
        raise ChybaVydania("Vetva mení viac než %d súborov; odmieta sa." % MAX_ZMENENYCH)
    return tuple(zmenene), tuple(vynechane)


def over_vetvu(priecinok, hlavny, teraz, *, strom, doklad, stav_siete, cas) -> VydanieVetvy:
    """Overí vydanie vetvy. Zapnúť sa dá až potom, keď presne tento súpis potvrdí majiteľ (`rozbal_vetvu`).

    hlavny            verejný hlavný kľúč centrály z nainštalovaného vydania
    teraz, strom      nainštalovaná hlavná verzia a priečinok, v ktorom je rozbalená
    doklad            podpísané zápisy zo siete, pozri siet.vetva.doklad; odkiaľ sú, nerozhoduje. None je vetva domu, tú
                      podpíše až súhlas majiteľa
    stav_siete        čo o vetve vie vlastný uzol, môže len sprísniť
    """
    siet = _siet()
    from siet import vetva
    v, x, supis = vetva.vetva_domu(), None, _precitaj(priecinok, "SUPIS.json")
    odtlacok = hashlib.sha256(supis).hexdigest()
    if doklad is not None:
        try:
            v, x = vetva.over_doklad(doklad, hlavny, stav_siete, datetime.fromtimestamp(cas, timezone.utc), _podpis_sedi)
        except (siet.ChybaSiete, ValueError) as e:
            raise ChybaVydania("%s" % e) from None
        if odtlacok != x.odtlacok:
            raise ChybaVydania("Stiahnuté vydanie nie je to, ktoré podpísali zakladatelia vetvy %s. Odmieta sa." % v.nazov)
    try:
        data, subory, moduly = _rozbor_supisu(supis)
    except (TypeError, OverflowError):
        raise ChybaVydania("Súpis vydania vetvy nemá správny tvar; odmieta sa.") from None
    if data.get("vetva") != v.id or x is not None and data["verzia"] != x.verzia:
        raise ChybaVydania("Súpis nepatrí tomuto vydaniu vetvy %s. Odmieta sa." % v.nazov)
    if data.get("hlavna") != teraz:
        raise ChybaVydania("Toto vydanie vetvy vychádza z hlavnej verzie %s, u vás beží %s. Najprv treba mať rovnakú hlavnú "
                           "verziu (bin/domov aktualizuj, zo zapnutej vetvy sa predtým vráťte: bin/domov vetva hlavna), alebo "
                           "počkať na ďalšie vydanie vetvy." % (data.get("hlavna"), teraz))
    if any(not isinstance(c, str) or z["velkost"] < 0 for c, z in subory.items()) or sum(
            z["velkost"] for z in subory.values()) > MAX_VETVA:
        raise ChybaVydania("Vydanie vetvy je priveľké alebo má chybný súpis; odmieta sa.")
    _over_archiv(priecinok, data)
    zmenene, vynechane = _over_zaklad(subory, strom, teraz)
    if not zmenene and not vynechane:
        raise ChybaVydania("Vetva %s sa od hlavnej verzie nelíši ničím." % v.nazov)
    return VydanieVetvy(_vydanie(priecinok, data, subory, moduly), v, odtlacok, x.zmeny if x else (),
                        x.podpisali if x else v.spravcovia, zmenene, vynechane)


def _obsah_vetvy(v: Vydanie) -> str:
    """Archív cudzej skupiny sa najprv rozbalí so stropom do dočasného súboru, aby malý balík nezaplnil pamäť ani disk."""
    strop = MAX_VETVA + 4096 * (len(v.subory) + 1000)
    fd, cesta = tempfile.mkstemp(prefix=".vetva-", dir=v.priecinok)
    with os.fdopen(fd, "wb") as von, gzip.open(_archiv(v), "rb") as gz:
        spolu = 0
        try:
            while kus := gz.read(1 << 20):
                spolu += len(kus)
                if spolu > strop:
                    raise ChybaVydania("Archív vetvy je po rozbalení priveľký; odmieta sa.")
                von.write(kus)
        except (OSError, EOFError) as e:
            raise ChybaVydania("Archív vetvy sa nedá rozbaliť (%s); odmieta sa." % type(e).__name__) from None
    return cesta


def rozbal_vetvu(v: VydanieVetvy, ciel, potvrdeny_supis) -> str:
    """Do priečinka `ciel` zapíše len to, čo vetva meniť smie: každý modul, ktorého sa dotkla, celý bez programov, a rozhovor.
    Pevný základ sa z jej archívu nikdy nepoužije, ani keď je rovnaký."""
    if potvrdeny_supis != v.odtlacok:
        raise ChybaVydania("Vetvu smie zapnúť len majiteľ a musí potvrdiť presne toto vydanie. Nič sa nezmenilo.")
    if os.path.lexists(ciel):
        raise ChybaVydania("Priečinok '%s' už existuje; neprepíše sa." % ciel)
    os.makedirs(os.path.dirname(ciel), mode=0o755, exist_ok=True)
    docasny, oblasti = tempfile.mkdtemp(prefix=".rozbal-", dir=os.path.dirname(ciel)), _oblasti()
    try:
        for cesta, data, _ in _cleny(v.vydanie, _obsah_vetvy(v.vydanie), "r:"):
            if oblasti.smie_vetva(cesta) and (cesta in v.zmenene or cesta.split("/")[2] in v.moduly):
                _zapis_novy(os.path.join(docasny, _bezpecna_cesta(cesta)), data, 0o644)
        os.chmod(docasny, 0o755)
        _na_disk()
        os.rename(docasny, ciel)
    except BaseException:
        shutil.rmtree(docasny, ignore_errors=True)
        raise
    return ciel


# --- rozbalenie a prepnutie ------------------------------------------------------------------------


def _bezpecna_cesta(meno):
    """Cesta člena archívu musí byť jednoduchá a viesť dovnútra vydania."""
    if not meno or "\x00" in meno or any(c in ("", ".", "..") for c in meno.split("/")):
        raise ChybaVydania("Archív obsahuje cestu mimo stromu ('%s'); odmieta sa." % meno)
    return os.path.join(*meno.split("/"))


def _archiv(v: Vydanie) -> str:
    return os.path.join(v.priecinok, "redimo-domov-%s.tar.gz" % v.verzia)


def _cleny(vydanie: Vydanie, archiv, rezim="r:gz"):
    """(cesta, obsah, práva) každého súboru archívu. Smie mať len obyčajné súbory a priečinky, žiadne odkazy, a každý súbor
    musí byť v podpísanom súpise s rovnakým obsahom a naopak."""
    viden = set()
    with tarfile.open(archiv, rezim) as tar:
        for clen in tar:
            _bezpecna_cesta(clen.name)
            if clen.isdir():
                continue
            if not clen.isreg():
                raise ChybaVydania(
                    "Archív obsahuje zakázaný člen '%s' (odkaz, zariadenie alebo rúra); odmieta sa." % clen.name)
            zaznam = vydanie.subory.get(clen.name)
            if zaznam is None:
                raise ChybaVydania(
                    "Archív obsahuje súbor '%s', ktorý nie je v podpísanom súpise." % clen.name)
            data = tar.extractfile(clen).read() if clen.size == zaznam["velkost"] else b""
            if (hashlib.sha256(data).hexdigest(), len(data), clen.mode & 0o7777) != (
                    zaznam["sha256"], zaznam["velkost"], zaznam["prava"]) or clen.name in viden:
                raise ChybaVydania(
                    "Súbor '%s' v archíve nesedí s podpísaným súpisom "
                    "(odtlačok, veľkosť alebo práva)." % clen.name)
            viden.add(clen.name)
            yield clen.name, data, zaznam["prava"]
    chybajuce = sorted(set(vydanie.subory) - viden)
    if chybajuce:
        raise ChybaVydania("V archíve chýbajú súbory zo súpisu: %s." % ", ".join(chybajuce[:5]))


def _zapis_novy(cesta, data: bytes, prava: int) -> None:
    os.makedirs(os.path.dirname(cesta), exist_ok=True)
    fd = os.open(cesta, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(cesta, prava)


def _na_disk() -> None:
    """Mená nových súborov sú na disku hneď, obsah až o pol minúty. Po výpadku prúdu by z overeného vydania ostali prázdne súbory
    a príkaz domov by mlčal, akoby uspel. Preto sa obsah uloží skôr, než vydanie dostane svoje meno."""
    getattr(os, "sync", lambda: None)()


def rozbal(vydanie: Vydanie, koren="/opt/redimo-domov") -> str:
    """Rozbalí overený archív do dočasného priečinka a premenuje ho na koren/<verzia>.

    Existujúci priečinok sa neprepíše.
    """
    os.makedirs(koren, exist_ok=True)
    _cisla(vydanie.verzia)
    ciel = os.path.join(koren, vydanie.verzia)
    if os.path.lexists(ciel):
        raise ChybaVydania("Priečinok '%s' už existuje; existujúce vydanie sa neprepíše." % ciel)
    docasny = tempfile.mkdtemp(prefix=".rozbal-", dir=koren)
    try:
        for meno, data, prava in _cleny(vydanie, _archiv(vydanie)):
            _zapis_novy(os.path.join(docasny, _bezpecna_cesta(meno)), data, prava)
        os.chmod(docasny, 0o755)
        _na_disk()
        os.rename(docasny, ciel)
    except BaseException:
        shutil.rmtree(docasny, ignore_errors=True)
        raise
    # Až táto značka dovolí verziu zapnúť; priečinok, ktorý neprešiel overením, ju nemá.
    _zapis_text(_znacka(koren, vydanie.verzia), vydanie.commit + "\n")
    return ciel


def uloz_hlavnu(vydanie: Vydanie, koren) -> str:
    """Hlavná vetva ostane vedľa rozbaleného vydania, odtiaľ si ju prevezme Git domácnosti. Nesie aj všetky predošlé vydania."""
    ciel = os.path.join(koren, ".hlavna-%s.bundle" % vydanie.verzia)
    shutil.copyfile(os.path.join(vydanie.priecinok, HLAVNA), ciel + ".docasny")
    _na_disk()
    os.replace(ciel + ".docasny", ciel)
    return ciel


def _znacka(koren, verzia):
    return os.path.join(koren, ".overene-" + verzia)


def _zapis_text(cesta, text):
    with open(cesta + ".docasny", "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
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
