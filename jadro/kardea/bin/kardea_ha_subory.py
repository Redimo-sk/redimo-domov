"""Bezpečný zápis súborov Redimo Domov do Home Assistanta.

  await nastav(ha, {"packages/redimo_domov_budik.yaml": "text", "custom_templates/redimo_domov.jinja": None}, menit)

None znamená odstrániť, zvuk /media/redimo_domov/<meno>.wav sú bajty. Vráti zoznam zistení {"id", "ok", "co", "rada"}.

Všetko nové sa najprv pripraví v /config/.redimo_domov_zalohy/<čas>/ a odložia sa tam doterajšie verzie. Až potom sa
súbory po jednom premenujú na miesto. Súbor `rozrobene` hovorí, v akom stave je zmena:
  zapis      súbory sa menia alebo ešte neprešli kontrolou; ďalší beh ich vráti
  nacitanie  súbory prešli kontrolou, Home Assistant ich ešte nemá načítané; ďalší beh to dokončí
Obsah ide na Home Assistant vždy cez štandardný vstup. Cudzie súbory sa nemenia, v configuration.yaml pribudne najviac
načítanie balíkov.
"""
from __future__ import annotations

import ast
import asyncio
import contextlib
import hashlib
import io
import json
import posixpath
import re
import shlex
import subprocess
import sys
import tarfile
import time
import wave
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import jinja2
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kardea_ha_priprava import ETC, ChybaHa, zistenie

KONFIG = "/config"
ZALOHY = ".redimo_domov_zalohy"
ROZROBENE, ODTLACKY = f"{ZALOHY}/rozrobene", f"{ZALOHY}/odtlacky"
KONFIGURACIA = "configuration.yaml"
RIADOK = "packages: !include_dir_named packages"
POVOLENE = re.compile(r"(?:packages/redimo_domov_[A-Za-z0-9_-]+\.yaml|custom_sentences/sk/redimo_domov_[A-Za-z0-9_-]+\.yaml"
                      r"|custom_templates/redimo_domov[A-Za-z0-9_-]*\.jinja"
                      r"|custom_components/redimo_domov/(?:[a-z_]+\.py|manifest\.json|services\.yaml|translations/[a-z]{2}\.json))")
ZVUKY, ZVUK_NAJVIAC = "/media/redimo_domov/", 1_000_000           # bajty; jediné súbory mimo priečinka s nastavením
MENO_ZVUKU = re.compile(r"[a-z0-9_-]+\.wav")
PREHRAJ = "media-source://media_source/local/redimo_domov/"      # tak zvuk číta Home Assistant
CITATELNE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]*")          # súbor, na ktorý ukazuje !include v nastavení
NASE = re.compile(r"packages/redimo_domov_|package '?redimo_domov_")
OBNOVA = {"homeassistant": "reload_core_config", "notify": ""}  # ostatné majú reload; notify sa obnoviť nedá
NAKONIEC = ("script", "automation")                             # používajú pomocníkov, preto idú po nich
# Zoznam skriptov pre AI načíta strážca na povel redimo_domov/skripty, reštart kvôli nemu netreba.
SKRIPTY_AI = "packages/redimo_domov_straz_skripty.yaml"
PAUZA, ZACIATOK, NABEH = 5, 120, 900                            # sekundy: medzi otázkami, kým starý skončí, spolu
# Home Assistant už po reštarte beží, no Supervisor ten reštart ešte uzatvára a ďalší odmietne. Po zapnutí počítača odmieta všetko,
# na pomalom aj deväť minút.
ESTE_PRACUJE, NA_PRACU = re.compile(r"another job|not ready|not running", re.I), 600
RADA = "Zopakujte krok. Rozrobenú zmenu dokončí alebo vráti."
ODMIETOL = "vrátil sa doterajší stav"                          # podľa tejto vety spozná odmietnutie aj kardea_moduly.py


class Chyba(Exception):
    """Nedá sa pokračovať; text je pre človeka."""

    def __init__(self, co: str, rada: str = RADA):
        super().__init__(co)
        self.rada = rada


class Neskor(Exception):
    """Súbory sú v poriadku, len ich Home Assistant teraz nemôže načítať."""


class Zlyhalo(Exception):
    """Home Assistant nové súbory odmietol, treba vrátiť doterajšie."""


# --- príkazy na Home Assistante; len to, čo vie aj busybox ------------------------------------

SPOLOCNE = f"""
set -u
Z={ZALOHY}
cd "$1" || exit 41
shift
""" + r"""
odtlacok() { if [ -f "$1" ]; then h=$(sha256sum < "$1"); echo "${h%% *}"; else echo -; fi; }
rodic() { case $1 in */*) r=${1%/*}; r=${r:-.};; *) r=.;; esac; }
bezpecne() {
  c=$1
  if [ -L "$c" ] || { [ -e "$c" ] && [ ! -f "$c" ]; }; then return 1; fi
  rodic "$c"
  while [ "$r" != . ]; do
    if [ -L "$r" ] || { [ -e "$r" ] && [ ! -d "$r" ]; }; then return 1; fi
    rodic "$r"
  done
  return 0
}
dennik() {
  if [ "$1" = - ]; then rm -f "$Z/rozrobene"; return; fi
  cat > "$Z/.rozrobene" && [ "$(odtlacok "$Z/.rozrobene")" = "$1" ] && mv -f "$Z/.rozrobene" "$Z/rozrobene" && sync
}
docasny() { t="${1%/*}/.redimo_domov_${1##*/}"; }
# /media je iný disk než /config a presun medzi nimi by sa dal prerušiť v polovici. Zvuk sa preto najprv celý skopíruje
# vedľa cieľa, overí a až potom premenuje.
vloz() {
  rodic "$2"
  mkdir -p "$r" || return 1
  case $2 in
    /*) docasny "$2"
      rm -f "$t" && cp -p "$1" "$t" && sync && [ "$(odtlacok "$t")" = "$3" ] && mv -f "$t" "$2" && rm -f "$1";;
    *) mv -f "$1" "$2";;
  esac
}
bezpecne "$Z/x" || exit 42
"""

PREHLAD = r"""
s=
for p in "$@"; do
  if bezpecne "$p"; then echo "dobre $p"; else echo "zle $p"; fi
  if [ -f "$p" ]; then s="$s $p"; fi
done
find packages ! -type d -name "*.yaml" ! -name "redimo_domov_*" 2>/dev/null | sed "s/^/cudzi /"
echo
[ -z "$s" ] || tar -chf - $s
"""

# Živé súbory sa tu len čítajú. Priečinok dostane konečné meno, až keď je v ňom všetko a sedia odtlačky.
PRIPRAV = r"""
umask 077
mkdir -p "$Z" || exit 44
for x in "$Z"/*.priprava; do
  case ${x##*/} in [0-9]*-[0-9]*-[0-9]*.priprava) [ -L "$x" ] || rm -rf "$x";; esac
done
d="$Z/$1.priprava"
mkdir "$d" && tar -xf - -C "$d" && : > "$d/.priecinky" || exit 44
while read -r stare nove p; do
  bezpecne "$p" || exit 42
  [ "$(odtlacok "$p")" = "$stare" ] || exit 43
  if [ "$stare" != - ]; then
    rodic "$p"
    mkdir -p "$d/$r" && cp -p "$p" "$d/$p" && [ "$(odtlacok "$d/$p")" = "$stare" ] || exit 44
  fi
  [ "$nove" != - ] || continue
  case $p in /*) [ -d "${p%/*/*}" ] || exit 45;; esac
  n="$d/.nove/$p"
  if [ "$stare" != - ]; then
    cp -p "$p" "$d/.prava" && cat "$n" > "$d/.prava" && mv -f "$d/.prava" "$n" || exit 44
  fi
  [ "$(odtlacok "$n")" = "$nove" ] || exit 44
  rodic "$p"
  while [ "$r" != . ]; do
    [ -d "$r" ] || echo "$r" >> "$d/.priecinky"
    rodic "$r"
  done
done < "$d/.plan"
sync
mv "$d" "$Z/$1" || exit 44
"""

ZAPIS = r"""
d="$Z/$1"
[ -f "$d/.plan" ] || exit 48
while read -r stare nove p; do
  bezpecne "$p" || exit 42
  [ "$(odtlacok "$p")" = "$stare" ] || exit 43
done < "$d/.plan"
dennik "$2" || exit 44
umask 022
while read -r stare nove p; do
  if [ "$nove" = - ]; then rm -f "$p" || exit 46
  else vloz "$d/.nove/$p" "$p" "$nove" || exit 46; fi
done < "$d/.plan"
sync
"""

# Vráti len súbor, ktorý je presne taký, ako ho zapísal ZAPIS. Čo medzitým zmenil človek, ostane.
VRAT = r"""
d="$Z/$1"
[ -f "$d/.plan" ] || exit 48
ine=
while read -r stare nove p; do
  case $p in /*) if bezpecne "$p"; then docasny "$p"; rm -f "$t"; fi;; esac
  teraz=$(odtlacok "$p")
  [ "$teraz" != "$stare" ] || continue
  if ! bezpecne "$p" || [ "$teraz" != "$nove" ]; then ine=1; continue; fi
  if [ "$stare" = - ]; then rm -f "$p" || exit 47
  else cp -p "$d/$p" "$d/.spat" && vloz "$d/.spat" "$p" "$stare" || exit 47; fi
done < "$d/.plan"
while read -r c; do rmdir "$c" 2>/dev/null; done < "$d/.priecinky"
sync
dennik "$2" || exit 44
[ -n "$ine" ] || rm -rf "$d"
"""

DENNIK = 'dennik "$1" || exit 44\n'

UZAVRI = r"""
dennik - || exit 44
ls -1 "$Z" | grep "^[0-9]\{8\}-[0-9]\{6\}-[0-9]\{6\}$" | sort -r | tail -n +11 | while read -r x; do
  [ "$x" = "$1" ] || [ -L "$Z/$x" ] || rm -rf "$Z/$x"
done
"""

# Pri návrate z vetvy, keď jej šablóna Home Assistant zahltila. Súbory sa odložia bez neho a naštartuje sa bez nich.
ODSTAV = r"""
umask 077
n=
for p in "$@"; do
  [ -f "$p" ] || continue
  bezpecne "$p" || exit 42
  rodic "$p"
  mkdir -p "$Z/odstavene/$r" && mv -f "$p" "$Z/odstavene/$p" || exit 44
  n=1
done
[ -n "$n" ] || exit 0
sync
nohup ha core restart < /dev/null > /dev/null 2>&1 &
echo odstavene
"""

KODY = {
    41: ("Na Home Assistante chýba priečinok s nastavením.", "Spustite kontrolu kroku 04-ha."),
    42: ("Na ceste k súborom Redimo Domov je v nastavení Home Assistanta odkaz alebo niečo iné než súbor.",
         f"Odkazy v {KONFIG}/packages, custom_sentences, custom_templates, custom_components, {ZALOHY} a "
         f"{ZVUKY.rstrip('/')} nahraďte priečinkami a zopakujte krok."),
    43: ("Súbor v Home Assistante sa práve menil, preto sa nezapisovalo.", RADA),
    44: ("Na Home Assistant sa nepodarilo pripraviť súbory.", "Skontrolujte, či má voľné miesto na disku, a zopakujte krok."),
    45: ("Mozog nevidí v Home Assistante priečinok /media, kam patria zvuky. Nič sa nezapísalo.",
         "Skontrolujte, či v Home Assistante beží doplnok Terminal & SSH, a spustite krok 04-ha."),
    48: ("V Home Assistante chýba záloha rozrobenej zmeny, preto sa nič nemení.",
         f"Skontrolujte súbory redimo_domov v {KONFIG}, potom odstráňte {KONFIG}/{ROZROBENE} a zopakujte krok."),
}


def _spusti(prikaz: list, vstup: bytes, cas: int = 120) -> tuple[int, bytes]:
    try:
        v = subprocess.run(prikaz, input=vstup, capture_output=True, timeout=cas)
        return v.returncode, v.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 255, b""


def _odtlacok(obsah: bytes | None) -> str:
    return "-" if obsah is None else hashlib.sha256(obsah).hexdigest()


def _json(udaje) -> bytes:
    return json.dumps(udaje, ensure_ascii=False, sort_keys=True).encode()


@dataclass
class Prehlad:
    """Čo je teraz v Home Assistante: obsah súborov, cesty, na ktorých je niečo iné, a cudzie balíky."""
    obsah: dict
    zle: list
    cudzie: list

    def udaje(self, cesta: str) -> dict:
        try:
            udaje = json.loads(self.obsah.get(cesta, b"{}"))
            if isinstance(udaje, dict):
                return udaje
        except ValueError:
            pass
        raise Chyba(f"Záznam {KONFIG}/{cesta} je poškodený, preto sa nič nemení.",
                    f"Predošlé verzie súborov sú v {KONFIG}/{ZALOHY}. Skontrolujte ich a poškodený záznam odstráňte.")


class Miesto:
    """Priečinok s nastavením Home Assistanta cez SSH."""

    def __init__(self, adresa: str):
        self.ssh = ["ssh", "-i", str(ETC / "ha_ssh"), "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                    "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3",
                    "-o", f"UserKnownHostsFile={ETC / 'ha_known_hosts'}", f"root@{adresa}"]

    async def _posli(self, skript: str, *hodnoty, vstup: bytes = b"") -> bytes:
        prikaz = shlex.join(["sh", "-c", SPOLOCNE + skript, "sh", KONFIG, *hodnoty])
        kod, vystup = await asyncio.to_thread(_spusti, [*self.ssh, prikaz], vstup)
        if kod:
            raise Chyba(*KODY.get(kod, (f"Príkaz na Home Assistante cez SSH zlyhal (kód {kod}).",)))
        return vystup

    async def prehlad(self, cesty) -> Prehlad:
        vystup = await self._posli(PREHLAD, KONFIGURACIA, ROZROBENE, ODTLACKY, *cesty)
        hlavicka, _, balik = vystup.partition(b"\n\n")
        riadky = [r.partition(" ") for r in hlavicka.decode("utf-8", "replace").splitlines()]
        obsah = {}
        if balik:
            mena = {c.lstrip("/"): c for c in cesty}             # tar ukladá cestu bez prvej lomky
            with tarfile.open(fileobj=io.BytesIO(balik)) as t:
                obsah = {mena.get(x.name, x.name): t.extractfile(x).read() for x in t if x.isfile() or x.islnk()}
        return Prehlad(obsah, [c for druh, _, c in riadky if druh == "zle"], [c for druh, _, c in riadky if druh == "cudzi"])

    async def priprav(self, cas: str, plan: dict) -> None:
        """plan: {cesta: (doterajší obsah, nový obsah)}, None = súbor nie je."""
        balik = io.BytesIO()
        with tarfile.open(fileobj=balik, mode="w") as t:
            def pridaj(meno, obsah):
                x = tarfile.TarInfo(meno)
                x.size, x.mode = len(obsah), 0o644
                t.addfile(x, io.BytesIO(obsah))
            pridaj(".plan", "".join(f"{_odtlacok(s)} {_odtlacok(n)} {c}\n" for c, (s, n) in plan.items()).encode())
            for cesta, (_, nove) in plan.items():
                if nove is not None:
                    pridaj(f".nove/{cesta}", nove)
        await self._posli(PRIPRAV, cas, vstup=balik.getvalue())

    async def _s_dennikom(self, skript: str, dennik: dict | None, *hodnoty) -> None:
        obsah = _json(dennik) if dennik else None
        await self._posli(skript, *hodnoty, _odtlacok(obsah), vstup=obsah or b"")

    async def zapis(self, cas: str, dennik: dict) -> None:
        await self._s_dennikom(ZAPIS, dennik, cas)

    async def vrat(self, cas: str, potom: dict | None) -> None:
        await self._s_dennikom(VRAT, potom, cas)

    async def dennik(self, dennik: dict) -> None:
        await self._s_dennikom(DENNIK, dennik)

    async def uzavri(self, cas: str | None) -> None:
        await self._posli(UZAVRI, cas or "-")

    async def odstav(self, cesty) -> bool:
        """Presunie súbory medzi zálohy a Home Assistant reštartuje, aj keď sám neodpovedá. False: žiadny z nich tam nie je."""
        return bool((await self._posli(ODSTAV, *cesty)).strip())


# --- YAML so značkami Home Assistanta ---------------------------------------------------------

@dataclass(frozen=True)
class Znacka:
    """!include, !secret a podobne; nič sa nenačíta, len sa porovnáva."""
    meno: str
    hodnota: object


class Nacitavac(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    """Rovnaká čítačka, akú má Home Assistant."""


def _znacka(nacitavac, pripona, uzol):
    if isinstance(uzol, yaml.ScalarNode):
        hodnota = uzol.value
    elif isinstance(uzol, yaml.SequenceNode):
        hodnota = nacitavac.construct_sequence(uzol, deep=True)
    else:
        hodnota = nacitavac.construct_mapping(uzol, deep=True)
    return Znacka("!" + pripona, hodnota)


Nacitavac.add_multi_constructor("!", _znacka)


def _yaml(obsah):
    return yaml.load(obsah, Loader=Nacitavac)       # potomok SafeLoader, objekty nevytvára


def _slovnik(obsah: bytes | None) -> dict | None:
    """Obsah balíka; None, keď sa nedá prečítať. Chýbajúci súbor je prázdny balík."""
    if obsah is None:
        return {}
    try:
        udaje = _yaml(obsah)
    except (yaml.YAMLError, ValueError, TypeError):
        return None
    return udaje if isinstance(udaje, dict) else None


def _je_zvuk(cesta: str) -> bool:
    return cesta.startswith(ZVUKY) and bool(MENO_ZVUKU.fullmatch(cesta[len(ZVUKY):]))


def chyba_zvuku(obsah) -> str:
    """Prečo sa obsah nedá použiť ako zvuk; prázdne, keď je to celý WAV."""
    if not isinstance(obsah, bytes):
        return "nie je to zvuk"
    if len(obsah) > ZVUK_NAJVIAC:
        return "má viac než 1 MB"
    try:
        with wave.open(io.BytesIO(obsah)) as w:
            n = w.getnframes()
            cely = n > 0 and len(w.readframes(n)) == n * w.getnchannels() * w.getsampwidth()
    except (wave.Error, EOFError):
        cely = False
    return "" if cely else "nie je to celý WAV"


def _vstup(subory: dict) -> dict:
    """Overí cesty a obsah ešte pred prvým spojením."""
    vysledok = {}
    for cesta, text in subory.items():
        if not isinstance(cesta, str) or not (POVOLENE.fullmatch(cesta) or _je_zvuk(cesta)):
            raise Chyba(f"Súbor {cesta!r} nepatrí medzi súbory Redimo Domov, preto sa nič nezapísalo.",
                        "Ide o chybu modulu. Stiahnite vydanie Redimo Domov znova.")
        obsah = text.encode() if isinstance(text, str) else text
        chyba = ""
        if text is not None and _je_zvuk(cesta):
            chyba = chyba_zvuku(text)
        elif text is not None and not isinstance(text, str):
            chyba = "nie je to text"
        elif text is not None and cesta.endswith(".jinja"):
            # Pokazenú šablónu by Home Assistant ohlásil, až keď ju niečo použije.
            try:
                jinja2.Environment(extensions=["jinja2.ext.loopcontrols", "jinja2.ext.do"]).parse(text)
            except jinja2.TemplateSyntaxError as e:
                chyba = f"riadok {e.lineno}"
        elif text is not None and cesta.startswith("custom_components/") and not cesta.endswith(".yaml"):
            try:                                # pokazená integrácia by zastavila strážcu
                ast.parse(text) if cesta.endswith(".py") else json.loads(text)
            except (json.JSONDecodeError, SyntaxError) as e:
                chyba = f"riadok {e.lineno}"
        elif text is not None and _slovnik(obsah) is None:
            chyba = "nie je to platný YAML"
        if chyba:
            raise Chyba(f"Súbor {cesta} je chybný ({chyba}), preto sa nič nezapísalo.",
                        "Ide o chybu modulu. Stiahnite vydanie Redimo Domov znova.")
        vysledok[cesta] = obsah
    return vysledok


# --- načítanie balíkov v configuration.yaml ---------------------------------------------------

def _cesta_z(subor: str, odkaz: str) -> str:
    """Kam ukazuje !include napísaný v danom súbore; cesta je od priečinka s nastavením."""
    if odkaz.startswith(KONFIG + "/"):
        return posixpath.normpath(odkaz[len(KONFIG) + 1:])
    return posixpath.normpath(posixpath.join(posixpath.dirname(subor), odkaz))


async def _rozbal(uzol, subor: str, precitaj):
    """Uzol nastavenia a súbor, v ktorom naozaj je. Ide za !include, najviac tri kroky."""
    for _ in range(3):
        if uzol.tag != "!include" or not isinstance(uzol, yaml.ScalarNode):
            break
        subor = _cesta_z(subor, uzol.value)
        obsah = await precitaj(subor) if CITATELNE.fullmatch(subor) else None
        if obsah is None:
            raise Chyba(f"Nastavenie Home Assistanta odkazuje na súbor {subor}, ktorý sa nedá prečítať.",
                        "Opravte odkaz v Home Assistante a zopakujte krok.")
        uzol = yaml.compose(obsah.decode(), Loader=Nacitavac) or yaml.ScalarNode("tag:yaml.org,2002:null", "")
    return uzol, subor


def _podla_kluca(uzol, kluc: str) -> list:
    return [(k, v) for k, v in uzol.value if k.value == kluc] if isinstance(uzol, yaml.MappingNode) else []


def _over_balicky(uzol, subor: str, treba: list) -> None:
    """Časť packages, ktorú si napísal človek: buď načíta naše súbory, alebo mu treba povedať, čo zmeniť."""
    if uzol.tag == "!include_dir_named" and _cesta_z(subor, uzol.value) == "packages":
        return
    if isinstance(uzol, yaml.MappingNode) and not uzol.tag.startswith("!"):
        ma = {_cesta_z(subor, v.value) for _, v in uzol.value if v.tag == "!include"}
        chyba = [c for c in treba if c not in ma]
        if not chyba:
            return
        zaklad = posixpath.dirname(subor) or "."
        riadky = "\n".join(f"  {posixpath.basename(c)[:-5]}: !include {posixpath.relpath(c, zaklad)}" for c in chyba)
        raise Chyba(f"V súbore {KONFIG}/{subor} sú balíky vymenované po jednom a naše medzi nimi nie sú.",
                    f"Do časti packages pridajte riadky:\n{riadky}\nPotom zopakujte krok.")
    popis = f" ({uzol.tag} {uzol.value})" if isinstance(uzol, yaml.ScalarNode) and uzol.tag.startswith("!") else ""
    raise Chyba(f"V súbore {KONFIG}/{subor} je časť packages nastavená inak{popis}.",
                f"Doterajšie balíky presuňte do {KONFIG}/packages, každý ako samostatný súbor, a riadok zmeňte na:\n"
                f"  packages: !include_dir_named {_priecinok_z(subor)}\nPotom zopakujte krok.")


def _priecinok_z(subor: str) -> str:
    return posixpath.relpath("packages", posixpath.dirname(subor) or ".")


async def konfiguracia(obsah: bytes | None, treba: list, precitaj) -> bytes | None:
    """Nový obsah configuration.yaml, alebo None, keď balíky už načítava. Inak Chyba s presnou radou pre človeka."""
    rucne = Chyba(f"Súbor {KONFIG}/{KONFIGURACIA} má iné usporiadanie, preto ho program nemení.",
                  f"Do časti homeassistant v ňom pridajte riadok:\n  {RIADOK}\n"
                  "Ak v ňom časť homeassistant nie je, pridajte na koniec:\n"
                  f"homeassistant:\n  {RIADOK}\nPotom zopakujte krok.")
    if obsah is None:
        raise rucne
    try:
        text = obsah.decode()
        koren = yaml.compose(text, Loader=Nacitavac)
        nasli = _podla_kluca(koren, "homeassistant")
        if len(nasli) > 1:
            raise rucne
        if nasli:
            uzol, subor = await _rozbal(nasli[0][1], KONFIGURACIA, precitaj)
            balicky = _podla_kluca(uzol, "packages")
            if balicky:
                _over_balicky(*await _rozbal(balicky[0][1], subor, precitaj), treba)
                return None
            if subor != KONFIGURACIA:
                raise Chyba(f"Časť homeassistant je v súbore {KONFIG}/{subor}, ten program nemení.",
                            f"Pridajte doň riadok:\npackages: !include_dir_named {_priecinok_z(subor)}\nPotom zopakujte krok.")
        nove = _s_balickami(text, nasli[0] if nasli else None)
        # Skúška správnosti: pribudlo práve načítanie balíkov a všetko ostatné znamená to isté.
        stare = _yaml(text) or {}
        cakam = {**stare, "homeassistant": {**(stare.get("homeassistant") or {}),
                                            "packages": Znacka("!include_dir_named", "packages")}}
        if _yaml(nove) != cakam:
            raise rucne
    except (yaml.YAMLError, ValueError, TypeError):
        raise rucne from None
    return nove.encode()


def _s_balickami(text: str, homeassistant) -> str:
    """Vloží riadok za `homeassistant:` alebo pridá celú časť na koniec. Ostatné znaky ostanú."""
    koniec = "\r\n" if "\r\n" in text else "\n"
    if text and not text.endswith("\n") and (homeassistant is None or "\n" not in text[homeassistant[0].end_mark.index:]):
        text += koniec
    if homeassistant is None:
        return text + (koniec if text else "") + f"homeassistant:{koniec}  {RIADOK}{koniec}"
    kluc, hodnota = homeassistant
    odsadenie = hodnota.start_mark.column if isinstance(hodnota, yaml.MappingNode) else 2
    miesto = text.index("\n", kluc.end_mark.index) + 1
    return text[:miesto] + " " * odsadenie + RIADOK + koniec + text[miesto:]


# --- kontrola a načítanie v Home Assistante ----------------------------------------------------

def _veta(ha, text) -> str:
    """Prvý riadok dôvodu bez tajomstiev."""
    return ha.bez_tajomstiev(" ".join(str(text).strip().split("\n")[0].split()))[:220].rstrip(".")


def _domena(kluc) -> str:
    return str(kluc).split(" ")[0]              # Home Assistant dovolí aj „automation kuchyňa:“


def _na_overenie(balik: dict):
    """Automatizácie a skripty balíka v tvare pre validate_config."""
    for kluc, hodnota in balik.items():
        if _domena(kluc) == "automation":
            for a in hodnota if isinstance(hodnota, list) else [hodnota]:
                if isinstance(a, dict) and "use_blueprint" not in a:
                    casti = {nove: a.get(nove, a.get(stare)) for nove, stare in
                             (("triggers", "trigger"), ("conditions", "condition"), ("actions", "action"))}
                    yield a.get("alias") or a.get("id"), {k: v for k, v in casti.items() if v is not None}
        elif _domena(kluc) == "script" and isinstance(hodnota, dict):
            for meno, s in hodnota.items():
                if isinstance(s, dict) and "sequence" in s:
                    yield s.get("alias") or meno, {"actions": s["sequence"]}


async def _kontrola(ha, zmeny: dict) -> str:
    """Prečo Home Assistant nové súbory odmieta; prázdne, keď sú v poriadku."""
    v = await ha.kontrola_nastavenia()
    if v.get("result") != "valid":
        return _veta(ha, v.get("errors") or "nastavenie nie je platné")
    # Chyba v balíku je pre Home Assistant len upozornenie; balík by potichu vynechal.
    for riadok in (v.get("warnings") or "").splitlines():
        if NASE.search(riadok):
            return _veta(ha, riadok)
    # Chybnú automatizáciu kontrola nastavenia nehlási vôbec, Home Assistant ju pri načítaní len vypne.
    for cesta, obsah in zmeny.items():
        for meno, casti in _na_overenie(_slovnik(obsah) or {}) if cesta.startswith("packages/") else ():
            try:
                json.dumps(casti)
            except TypeError:
                continue                        # !secret a podobné hodnoty pozná len Home Assistant
            for cast in (await ha.zavolaj("validate_config", **casti)).values():
                if not cast["valid"]:
                    return _veta(ha, f"{meno}: {cast['error']}")
    return ""


def _dlh(stav: Prehlad, zmeny: dict, stary: dict) -> dict:
    """Čo treba v Home Assistante načítať, aj s tým, čo ostalo z minula."""
    domeny = set(stary.get("domeny", ()))
    # Program integrácie načíta Home Assistant len pri štarte.
    restart = (stary.get("restart", False) or KONFIGURACIA in zmeny
               or any(c.startswith("custom_components/") for c in zmeny))
    for cesta, obsah in zmeny.items():
        if cesta.startswith("packages/"):
            stare, nove = _slovnik(stav.obsah.get(cesta)), _slovnik(obsah)
            restart = restart or stare is None       # nečitateľný súbor: nevedno, čo z neho beží
            stare = stare or {}
            if cesta != SKRIPTY_AI:
                domeny |= {_domena(k) for k in {*stare, *nove} if stare.get(k) != nove.get(k)}
    return {"domeny": sorted(domeny), "restart": restart, "skripty_ai": stary.get("skripty_ai", False) or SKRIPTY_AI in zmeny,
            "vety": stary.get("vety", False) or any(c.startswith("custom_sentences/") for c in zmeny),
            "sablony": stary.get("sablony", False) or any(c.startswith("custom_templates/") for c in zmeny)}


async def _casy(ha) -> list:
    return [datetime.fromisoformat(s["last_updated"]) for s in await ha.zavolaj("get_states")]


async def _teraz(ha) -> str:
    """Posledná zmena stavu podľa hodín Home Assistanta."""
    return max(await _casy(ha), default=datetime.min.replace(tzinfo=timezone.utc)).isoformat()


async def _spusteny_po(ha, pred: str) -> bool:
    """Po štarte vzniknú všetky stavy nanovo. Ak je aj najstarší novší, Home Assistant sa odvtedy reštartoval."""
    casy = await _casy(ha)
    return bool(casy) and min(casy) > datetime.fromisoformat(pred)


def zaneprazdneny(stavy: list) -> str:
    """Čo by reštart prerušil, aj s názvom zariadenia, aby ho človek nemusel hľadať; prázdne, keď nič."""
    for s in stavy:
        domena, _, meno = s["entity_id"].partition(".")
        stav, atributy, co = s["state"], s.get("attributes") or {}, ""
        if stav in ("unavailable", "unknown"):
            continue
        if domena == "timer" and stav == "active" or domena == "timer_list" and stav not in ("0", "idle", "off"):
            co = "beží časovač"
        if domena == "alarm_control_panel" and stav in ("triggered", "pending", "arming") or domena == "siren" and stav == "on":
            co = "je spustený alarm"
        zdroj = str(atributy.get("media_content_id") or "")
        if (domena == "assist_satellite" and stav != "idle"
                or domena == "script" and meno.startswith("redimo_domov_") and stav == "on"
                or domena == "media_player" and stav in ("playing", "buffering")
                and ("tts_proxy" in zdroj or zdroj.startswith("media-source://tts"))):
            co = "prebieha hlásenie"
        if co:
            return f"{co} ({atributy.get('friendly_name') or s['entity_id']})"
    return ""


async def _restartuj(ha, pred: str) -> None:
    """Jeden reštart. Skončí, až keď beží nový Home Assistant, nie ten starý."""
    odkedy, caka = time.monotonic(), False
    while True:
        try:
            co = zaneprazdneny(await ha.zavolaj("get_states"))
        except Exception:
            if not caka:
                raise
            break                               # kým sme čakali, reštartoval sa sám, stačí počkať, kým nabehne
        if co:
            raise Neskor(f"Potrebuje na to reštart, ale práve {co}")
        try:
            await ha.zavolaj("call_service", cas=60, domain="homeassistant", service="restart", service_data={})
        except ChybaHa as e:
            if ESTE_PRACUJE.search(str(e)) and time.monotonic() - odkedy < NA_PRACU:
                caka = True
                await asyncio.sleep(PAUZA)
                continue
            raise Neskor(f"Reštart odmietol: {_veta(ha, e)}") from None
        except Exception:                       # vypína sa, spojenie padlo skôr než prišla odpoveď
            pass
        break
    zaciatok = time.monotonic()
    while time.monotonic() - zaciatok < NABEH:
        await asyncio.sleep(PAUZA)
        stary = False
        try:
            c = await ha.zavolaj("get_config")
            if c.get("state") == "RUNNING":
                if await _spusteny_po(ha, pred):
                    break
                stary = True
        except Exception:
            with contextlib.suppress(Exception):
                await ha.__aexit__(None, None, None)
            with contextlib.suppress(Exception):
                await ha.__aenter__()
        if stary and time.monotonic() - zaciatok > ZACIATOK:    # príkaz sa cestou stratil
            raise Neskor("Reštart sa nezačal")
    else:
        raise Neskor(f"Po reštarte do {NABEH // 60} minút nenabehol")
    if c.get("recovery_mode"):
        raise Zlyhalo("po reštarte nabehol len v núdzovom režime")


async def _nacitaj(ha, dennik: dict) -> None:
    """Najmenší zásah, po ktorom Home Assistant používa nové súbory."""
    dlh = dennik["dlh"]

    async def obnov(domena, sluzba="reload"):
        try:
            await ha.zavolaj("call_service", cas=120, domain=domena, service=sluzba, service_data={})
        except ChybaHa as e:
            raise Zlyhalo(f"časť {domena} sa nedá načítať ({_veta(ha, e)})") from None
    if not await _spusteny_po(ha, dennik["pred"]):          # reštart, hoci aj od človeka, už načítal všetko
        sluzby = await ha.zavolaj("get_services")
        if dlh["restart"] or any(OBNOVA.get(d, "reload") not in sluzby.get(d, {}) for d in dlh["domeny"]):
            await _restartuj(ha, dennik["pred"])
        else:
            if dlh["sablony"]:
                await obnov("homeassistant", "reload_custom_templates")
            for d in sorted(dlh["domeny"], key=lambda d: (d in NAKONIEC and 1 + NAKONIEC.index(d), d)):
                await obnov(d, OBNOVA.get(d, "reload"))
            if dlh["vety"]:
                await obnov("conversation")
            if dlh.get("skripty_ai"):               # až po skriptoch, odtlačok sa porovnáva s ich novým obsahom
                try:
                    await ha.zavolaj("redimo_domov/skripty")
                except ChybaHa:                     # starší strážca tento povel nepozná
                    await _restartuj(ha, dennik["pred"])
    if dlh["vety"]:
        try:                                    # chybná veta by vypla celú slovenčinu, nielen náš modul
            await ha.zavolaj("conversation/prepare", cas=120, language="sk")
        except ChybaHa as e:
            raise Zlyhalo(f"slovenské vety sa nedajú načítať ({_veta(ha, e)})") from None


# --- celý postup --------------------------------------------------------------------------------

@contextlib.contextmanager
def _zamok():
    """Dva zápisy naraz by si navzájom vracali súbory."""
    import fcntl                                # len tu, aby sa moduly dali vyvíjať a skúšať aj vo Windows
    try:
        subor = open(ETC / "ha_ssh", "rb")
    except OSError:
        raise Chyba("Mozog nemá SSH kľúč pre Home Assistant.", "Spustite krok 04-ha.") from None
    with subor:
        try:
            fcntl.flock(subor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Chyba("Súbory do Home Assistanta práve zapisuje iný beh.", "Počkajte, kým skončí, a zopakujte krok.") from None
        yield


async def _zapis(ha, m: Miesto, stav: Prehlad, zmeny: dict, stary: dict | None) -> tuple[dict, list]:
    """Odloží, zapíše a dá skontrolovať. Pri akejkoľvek chybe vráti doterajší stav. Výsledok: denník a zistenia."""
    cas = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    zaznam = stav.udaje(ODTLACKY)
    upravene = [c for c in zmeny if c != KONFIGURACIA and c in stav.obsah and zaznam.get(c) != _odtlacok(stav.obsah[c])]
    nase = {c: o for c, o in zmeny.items() if c != KONFIGURACIA}
    zaznam = {**{c: o for c, o in zaznam.items() if c not in nase}, **{c: _odtlacok(o) for c, o in nase.items() if o is not None}}
    plan = {c: (stav.obsah.get(c), o) for c, o in {**zmeny, ODTLACKY: _json(zaznam)}.items() if stav.obsah.get(c) != o}
    dlh = _dlh(stav, zmeny, (stary or {}).get("dlh", {}))
    await m.priprav(cas, plan)
    try:
        await m.zapis(cas, {"faza": "zapis", "cas": cas, "potom": stary})
        dovod = await _kontrola(ha, zmeny)
        if dovod:
            raise Zlyhalo(dovod)
        dennik = {"faza": "nacitanie", "cas": cas, "dlh": dlh, "pred": await _teraz(ha)}
        await m.dennik(dennik)
    except Exception:
        await m.vrat(cas, stary)
        raise
    kde = f"{KONFIG}/{ZALOHY}/{cas}"
    z = [zistenie("subory", True, f"Súbory Redimo Domov v Home Assistante sú zapísané a skontrolované ({len(zmeny)}). "
                  f"Doterajší stav je odložený v {kde}.")]
    if upravene:
        z.append(zistenie("upravene", True, "Tieto súbory neboli také, ako ich Redimo Domov naposledy uložil, a nahradili sa: "
                          f"{', '.join(upravene)}. Predošlé verzie sú v {kde}."))
    return dennik, z


async def _spat(ha, m: Miesto, dennik: dict, dovod: str) -> dict:
    """Home Assistant zmenu nenačítal: vráti súbory a dá mu načítať tie doterajšie."""
    if not dennik["cas"]:
        return zistenie("nacitanie", False, f"Home Assistant doterajšie súbory nenačítal: {dovod}.", RADA)
    potom = {"faza": "nacitanie", "cas": None, "dlh": dennik["dlh"], "pred": await _teraz(ha)}
    await m.dennik({"faza": "zapis", "cas": dennik["cas"], "potom": potom})
    await m.vrat(dennik["cas"], potom)
    try:
        await _nacitaj(ha, potom)
        await m.uzavri(None)
    except Exception:
        return zistenie("nacitanie", False, f"Doterajšie súbory sú späť, lebo Home Assistant nové nenačítal: {dovod}. "
                        "Ešte musí načítať tie doterajšie.", RADA)
    return zistenie("nacitanie", False, f"Home Assistant nové súbory nenačítal, {ODMIETOL}: {dovod}.",
                    "Platí doterajšie nastavenie. Stiahnite opravené vydanie Redimo Domov a zopakujte krok.")


def _bez_cudzich_zvukov(stav: Prehlad, chcene: dict) -> dict:
    """V /media má súbory aj človek. Zvuk, ktorý nezapísal Redimo Domov, sa nezmaže ani neprepíše."""
    ine = [c for c in chcene if c.startswith(ZVUKY) and (c in stav.zle or stav.obsah.get(c) not in (None, chcene[c]))]
    cudzie = [c for c in ine if c in stav.zle or c not in stav.udaje(ODTLACKY)]
    prekaza = [c for c in cudzie if chcene[c] is not None and c not in stav.zle]
    if prekaza:
        raise Chyba(f"Zvuk {', '.join(prekaza)} nezapísal Redimo Domov, preto ho neprepíše. Nič sa nezapísalo.",
                    "Premenujte ho alebo presuňte inam a zopakujte krok.")
    return {c: o for c, o in chcene.items() if o is not None or c not in cudzie}


async def _plan(m: Miesto, stav: Prehlad, chcene: dict) -> dict:
    """Čo sa má zmeniť, configuration.yaml ako posledný."""
    chcene = _bez_cudzich_zvukov(stav, chcene)
    if zle := [c for c in stav.zle if c in chcene or c in (ROZROBENE, ODTLACKY)]:
        raise Chyba(f"V Home Assistante je odkaz alebo priečinok tam, kde má byť súbor: {', '.join(zle)}. Nič sa nezapísalo.",
                    "Presuňte ho inam a zopakujte krok.")
    zmeny = {c: o for c, o in chcene.items() if stav.obsah.get(c) != o}
    balicky = [c for c, o in chcene.items() if c.startswith("packages/") and o is not None]
    if not balicky:
        return zmeny

    async def precitaj(cesta):
        return (await m.prehlad([cesta])).obsah.get(cesta)
    nove = await konfiguracia(stav.obsah.get(KONFIGURACIA), balicky, precitaj)
    if nove is None:
        return zmeny
    if KONFIGURACIA in stav.zle:
        raise Chyba(f"{KONFIG}/{KONFIGURACIA} je odkaz na iný súbor, preto ho program nemení.",
                    f"Pridajte do časti homeassistant riadok:\n  {RIADOK}\nPotom zopakujte krok.")
    spiace = [c for c in stav.cudzie if posixpath.basename(c) != "secrets.yaml" and "/." not in c]
    if spiace:                                  # zapnutie balíkov by spustilo aj to, čo človek nepoužíva
        raise Chyba(f"V priečinku {KONFIG}/packages sú súbory, ktoré Home Assistant zatiaľ nepoužíva: {', '.join(spiace)}. "
                    "Zapnutím balíkov by začali platiť.",
                    f"Presuňte ich inam. Ak platiť majú, pridajte do časti homeassistant v {KONFIGURACIA} riadok:\n  {RIADOK}\n"
                    "Potom zopakujte krok.")
    return {**zmeny, KONFIGURACIA: nove}


def _over_zvuk(stav: Prehlad, cesta: str, obsah: bytes | None) -> dict:
    meno = posixpath.basename(cesta)
    if obsah is None:
        co, rada = f"V Home Assistante ostal zvuk {meno} z vypnutého modulu.", "Zopakujte krok, odstráni ho."
    elif cesta not in stav.obsah:
        co, rada = f"V Home Assistante chýba zvuk {meno}.", "Zopakujte krok, doplní ho."
    else:
        co, rada = f"Zvuk {meno} v Home Assistante je iný, než má byť.", "Zopakujte krok, nahradí ho správnym."
    return zistenie("zvuk-" + meno.removesuffix(".wav"), False, co, rada)


def _over(stav: Prehlad, zmeny: dict, dennik: dict) -> list:
    z = [_over_zvuk(stav, c, o) for c, o in zmeny.items() if c.startswith(ZVUKY)]
    ine = [c for c in zmeny if not c.startswith(ZVUKY)]
    if ine:
        z.append(zistenie("subory", False, f"V Home Assistante treba zmeniť: {', '.join(ine)}.", "Zopakujte krok, zapíše ich."))
    if z:
        return z
    if dennik:
        return [zistenie("nacitanie", False, "Súbory sú zapísané, Home Assistant ich ešte nenačítal.", RADA)]
    return [zistenie("subory", True, "Súbory Redimo Domov v Home Assistante sú aktuálne.")]


async def _najde_zvuky(ha, chcene: dict) -> list:
    """Obsah súborov už sedí. Tu Home Assistant povie, či ich vie dať reproduktoru; pozná len priečinky z media_dirs."""
    z = []
    for meno in [posixpath.basename(c) for c, o in chcene.items() if _je_zvuk(c) and o is not None]:
        dovod = ""
        try:
            await ha.zavolaj("media_source/resolve_media", media_content_id=PREHRAJ + meno)
        except ChybaHa as e:
            dovod = _veta(ha, e)
        z.append(zistenie("zvuk-" + meno.removesuffix(".wav"), not dovod,
                          f"Zvuk {meno} je uložený a Home Assistant ho nájde." if not dovod
                          else f"Zvuk {meno} je uložený, ale Home Assistant ho nenájde: {dovod}.",
                          f"Keď má {KONFIG}/{KONFIGURACIA} v časti homeassistant položku media_dirs, musí v nej byť riadok "
                          "„local: /media“. Doplňte ho, Home Assistant reštartujte a zopakujte krok."))
    return z


async def _beh(ha, chcene: dict, menit: bool) -> list:
    m = Miesto(ha.adresa)
    stav = await m.prehlad(chcene)
    dennik = stav.udaje(ROZROBENE)
    if menit and dennik.get("faza") == "zapis":
        await m.vrat(dennik["cas"], dennik["potom"])
        stav = await m.prehlad(chcene)
        dennik = stav.udaje(ROZROBENE)
    if dennik.get("faza") == "zapis":           # len pri kontrole; nastavenie ju vyššie už vrátilo
        return [zistenie("subory", False, "Posledná zmena súborov v Home Assistante sa prerušila.", RADA)]
    zmeny = await _plan(m, stav, chcene)
    if not menit or not zmeny and not dennik:
        return _over(stav, zmeny, dennik)
    c = await ha.zavolaj("get_config")
    if c.get("state", "RUNNING") != "RUNNING":
        return [zistenie("nacitanie", False, "Home Assistant ešte štartuje, preto sa nič nezapisuje.",
                         "Počkajte niekoľko minút a zopakujte krok.")]
    if c.get("recovery_mode"):
        if dennik.get("cas"):
            return [await _spat(ha, m, dennik, "po reštarte nabehol len v núdzovom režime")]
        return [zistenie("nacitanie", False, "Home Assistant beží v núdzovom režime, preto sa nič nezapisuje.",
                         "Opravte chybu, ktorú ukazuje v Nastavenia, Systém, Opravy, a zopakujte krok.")]
    z = []
    if any(c.startswith("custom_sentences/") for c in zmeny):
        # Vety číta Home Assistant až pri prvom povele. Keby sa reštart odložil a on prvý raz čítal už nové, poznal by
        # vetu bez odpovede a povel by skončil chybou. Preto si najprv načíta doterajšie.
        with contextlib.suppress(ChybaHa):
            await ha.zavolaj("conversation/prepare", cas=120, language="sk")
    if zmeny:
        try:
            dennik, z = await _zapis(ha, m, stav, zmeny, dennik or None)
        except Zlyhalo as e:
            nasa = NASE.search(str(e)) or ".yaml" not in str(e)
            return [zistenie("subory", False, f"Home Assistant nové súbory neprijal, {ODMIETOL}. Dôvod: {e}.",
                             "Stiahnite opravené vydanie Redimo Domov a zopakujte krok." if nasa
                             else "Opravte uvedené miesto v nastavení Home Assistanta a zopakujte krok.")]
    try:
        await _nacitaj(ha, dennik)
        await m.uzavri(dennik["cas"])
    except Neskor as e:
        z.append(zistenie("nacitanie", False, f"Home Assistant nové súbory ešte nenačítal. {e}.",
                          "Zopakujte krok neskôr, zmenu dokončí. Dovtedy platí doterajšie nastavenie."))
    except Zlyhalo as e:
        return [await _spat(ha, m, dennik, str(e))]
    except Exception as e:
        co = str(e) if isinstance(e, Chyba) else f"Spojenie s Home Assistantom sa prerušilo ({type(e).__name__})."
        z.append(zistenie("nacitanie", False, f"Súbory sú zapísané, načítanie sa nedokončilo. {co}", RADA))
    else:
        z.append(zistenie("nacitanie", True, "Home Assistant používa nové súbory."))
    return z


async def nastav(ha, subory: dict, menit: bool) -> list:
    """Uvedie súbory Redimo Domov v Home Assistante do žiadaného stavu. S menit=False len povie, čo by sa zmenilo."""
    try:
        chcene = _vstup(subory)
        with _zamok() if menit else contextlib.nullcontext():
            z = await _beh(ha, chcene, menit)
            return z + (await _najde_zvuky(ha, chcene) if all(x["ok"] for x in z) else [])
    except Chyba as e:
        return [zistenie("subory", False, str(e), e.rada)]
    except ChybaHa as e:
        return [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {_veta(ha, e)}.", RADA)]
    except Exception as e:                      # sieť alebo výpadok; do výpisu ide len druh chyby
        return [zistenie("spojenie", False, f"Spojenie s Home Assistantom sa prerušilo ({type(e).__name__}).", RADA)]
