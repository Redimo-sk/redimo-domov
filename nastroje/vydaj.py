#!/usr/bin/env python3
"""Zostavenie a podpísanie vydania Redima Domov. Beží v Redime, nie v domácnosti.

Použitie:
  python3 -I nastroje/vydaj.py zostav --repo . --ref <commit> --vystup <priecinok>
      --zakazane <subor> --predosle <priecinok naposledy zverejneného vydania|nic>
      [--najstarsia VERZIA] [--zavaznost bezna|dolezita|bezpecnostna] [--skusobne]
  python3 -I nastroje/vydaj.py zostav … --vetva <id zakladajúceho zápisu alebo „domu“>
      --hlavna <verzia, z ktorej vetva vychádza>       (namiesto --predosle)
  python3 -I nastroje/vydaj.py podpis --vystup <priecinok> --kluc-fd <cislo> [--co vydanie|zoznam]
  python3 -I nastroje/vydaj.py zoznam --predosly <subor|nic> --vystup <priecinok> [--vydane CAS] [--prilohy URL]
      [--vydanie <priecinok>... --podiel 0-100 --kanal skusobne|stabilne]
  python3 -I nastroje/vydaj.py github --ref <commit> --zakazane <subor> --predosle <priecinok|nic>
      --predosly <vydania.json z vetvy vydania|nic> --podiel 0-100 --kanal skusobne|stabilne
      --kluc-fd <cislo> --vystup <priecinok> [--najstarsia VERZIA] [--zavaznost …] [--prilohy URL]

Príkaz `github` urobí zostav, podpis, zoznam a podpis zoznamu naraz. Vo výstupe je `prilohy/<verzia>/` na prílohy vydania
s tagom <verzia> a `vetva/` s vydania.json a vydania.sig do vetvy `vydania`. Celý priečinok pred koncom prečíta kód domácnosti.
`--prilohy` je adresa, pod ktorou ležia priečinky vydaní; zoznam ju nesie podpísanú.

Časť verzie v ZMENY.md má povinný riadok `Súhlas: žiadny`, alebo `Súhlas: vec: otázka?; vec: otázka?` so všetkými novými
tokmi údajov, poskytovateľmi AI a citlivými funkciami. `vec` je id nového modulu alebo vypínača `suhlas("vec")` v kóde.
Príkaz `zoznam` bez `--vydanie` len predĺži platnosť doterajšieho zoznamu. `--podiel 0` uvoľňovanie zastaví.

Hlavné vydanie nesie aj `hlavna.bundle`, vetvu `main` s jediným zápisom na vydanie nad zápisom predošlého. Poradie zápisov je
poradie zverejnenia, oprava staršieho radu ide preto za novšiu verziu. `--skusobne` zostaví vydanie so skúšobným kľúčom,
prijme ho len počítač označený za skúšobný.

Vydanie vetvy (docs/SIET.md) zostaví skupina domácností tým istým príkazom s `--vetva` a `--hlavna`. Podpisujú ho jej
zakladatelia zápismi v sieti, príkaz `podpis` ani zoznam vydaní sa preň nepoužíva.

Súkromný kľúč sa číta výhradne z otvoreného deskriptora a openssl ho dostane
cez /dev/fd/<cislo>; nikdy nejde do argumentu, výpisu ani súboru na disku.

Návratový kód: 0 úspech, 1 nález alebo chyba, 2 chybné použitie.
"""

import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

STROM = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if STROM not in sys.path:
    sys.path.insert(0, STROM)
from rd import suhlasy  # noqa: E402
from rd import vydanie as doma  # noqa: E402  vydanie sa tu overí tými istými pravidlami ako v domácnosti

KONTROLA = os.path.join(STROM, "nastroje", "kontrola_udajov.py")
# Verejné kľúče Redima ležia vedľa tohto nástroja, nie v balenom repozitári.
KLUCE_CESTA = os.path.join(STROM, "rd", "kluce")

# Prvé podpísané vydanie je 2026.12.1. Najstaršia podporovaná verzia môže byť aj „0.0.0“ (od ktorejkoľvek sa dá prejsť).
VERZIA_RE = re.compile(r"^\d{1,4}\.\d{1,2}\.\d+$")
VETVA_RE = re.compile(r"[0-9a-f]{64}|domu")
ZAVAZNOSTI = ("bezna", "dolezita", "bezpecnostna")
KANALY = ("skusobne", "stabilne")
PLATNOST_DNI = 30
TVAR_CASU = "%Y-%m-%dT%H:%M:%SZ"
PODPISY = {"vydanie": ("SUPIS.json", "SUPIS.sig"), "zoznam": ("vydania.json", "vydania.sig")}
SKUSOBNA_CENTRALA = "uzol-skbsnskbsn"       # kód uzla z jadro/siet/preukaz.py
# Licencia žiada, aby jej znenie, autor a dodatky išli s každou kópiou programu.
LICENCIA = ("LICENSE", "NOTICE", "ADDITIONAL-TERMS.md", "TRADEMARKS.md")
# Pôvod a kontakt na vývojára idú do súpisu vydania tak, ako sú v strome. Starší strom ho ešte nemá.
POVOD = "jadro/povod.json"
KTO = "Redimo Domov <noreply@redimo.sk>"
# Bez vplyvu nastavenia toho, kto vydáva: z toho istého commitu vyjde vždy ten istý archív aj balík.
GIT_VOLBY = [x for v in ("core.autocrlf=false", "pack.threads=1", "transfer.fsckObjects=true") for x in ("-c", v)]


class Chyba(Exception):
    """Chyba zostavenia alebo podpisu; vedie k návratovému kódu 1."""


def _git(repo, argumenty, vstup=None, kody=(0,)):
    try:
        vysledok = subprocess.run(["git", "-C", repo, *GIT_VOLBY, *argumenty], capture_output=True,
                                  **({"stdin": subprocess.DEVNULL} if vstup is None else {"input": vstup}))
    except OSError:
        raise Chyba("program git sa nedá spustiť") from None
    if vysledok.returncode not in kody:
        raise Chyba("git %s zlyhal: %s" % (
            argumenty[0], vysledok.stderr.decode("utf-8", "replace").strip()[:200]))
    return vysledok.stdout


def _cisla_verzie(verzia):
    if not VERZIA_RE.match(verzia):
        raise Chyba("neplatný tvar verzie '%s' (očakáva sa RRRR.M.P)" % verzia)
    return tuple(int(cast) for cast in verzia.split("."))


def _verzia_a_commit(repo, ref):
    try:
        commit = _git(repo, ["rev-parse", "%s^{commit}" % ref]).decode("ascii").strip()
    except Chyba:
        raise Chyba("ref '%s' nie je commit v repozitári %s" % (ref, repo)) from None
    try:
        verzia = _git(repo, ["show", "%s:VERZIA" % commit]).decode("utf-8").strip()
    except Chyba:
        raise Chyba("commit %s neobsahuje súbor VERZIA" % commit[:12]) from None
    if verzia.endswith("-vyvoj") or not VERZIA_RE.match(verzia):
        raise Chyba("verzia '%s' je vývojová alebo neplatná; vývojové zostavy do domácností nejdú"
                    % verzia)
    return verzia, commit


def _povod(repo, commit):
    """Obsah jadro/povod.json v zostavovanom commite, None keď tam nie je. Iný tvar než objekt je chyba vydania."""
    if not _git(repo, ["ls-tree", "-r", "--name-only", commit, "--", POVOD]).strip():
        return None
    try:
        data = json.loads(_git(repo, ["show", "%s:%s" % (commit, POVOD)]).decode("utf-8"))
    except ValueError:
        data = None
    if not isinstance(data, dict) or not data:
        raise Chyba("%s v commite %s nemá tvar JSON objektu; pôvod programu patrí do vydania celý" % (POVOD, commit[:12]))
    return data


def _skontroluj_udaje(repo, commit, zakazane):
    """Spustí kontrolu údajov na celej histórii; nález alebo chyba = koniec."""
    # Dvakrát ten istý ref: kontrolný nástroj pri jednom ref bez ".." kontroluje
    # len jeden commit, my chceme celú históriu dosiahnuteľnú z commitu.
    prikaz = [sys.executable, "-I", KONTROLA, "--repo", repo,
              "--commity", "%s %s" % (commit, commit), "--zakazane", zakazane]
    vysledok = subprocess.run(prikaz, capture_output=True, stdin=subprocess.DEVNULL)
    if vysledok.returncode == 0:
        return
    text = vysledok.stderr.decode("utf-8", "replace").strip()
    if not text:
        text = vysledok.stdout.decode("utf-8", "replace").strip()
    raise Chyba("kontrola údajov našla problém alebo zlyhala (kód %d):\n%s"
                % (vysledok.returncode, text))


def _cast_zmien(obsah, verzia):
    """Riadky časti ZMENY.md s nadpisom danej verzie."""
    riadky, v_sekcii, naslo = [], False, False
    for riadok in obsah.splitlines():
        if riadok.startswith("#"):
            if v_sekcii:
                break
            hlavicka = riadok.lstrip("#").strip()
            v_sekcii = bool(hlavicka) and hlavicka.split()[0] == verzia
            naslo = naslo or v_sekcii
        elif v_sekcii:
            riadky.append(riadok)
    if not naslo:
        raise Chyba("ZMENY.md v commite neobsahuje nadpis '## %s'; zmeny pre túto verziu chýbajú"
                    % verzia)
    return riadky


def _spracuj_zmeny(obsah, verzia):
    """Vráti moduly a {vec: otázka}, na ktorú treba súhlas, z časti ZMENY.md danej verzie."""
    moduly, riadky_suhlasu = [], []
    for riadok in _cast_zmien(obsah, verzia):
        if riadok.lower().startswith("moduly:"):
            moduly = [m.strip() for m in riadok.split(":", 1)[1].split(",") if m.strip()]
        elif riadok.lower().startswith("súhlas:"):
            riadky_suhlasu.append(riadok.split(":", 1)[1])
    try:
        suhlasy.zo_zmien(obsah)                 # domácnosť číta otázky všetkých verzií, aj staršia musí mať správny tvar
        (riadok,) = riadky_suhlasu
        return moduly, suhlasy.rozbor(riadok)
    except ValueError:
        raise Chyba("ZMENY.md potrebuje pre verziu %s práve jeden riadok 'Súhlas: žiadny', alebo 'Súhlas: vec: otázka?' so "
                    "všetkými novými tokmi údajov, poskytovateľmi AI a citlivými funkciami, oddelené bodkočiarkou. Na každú "
                    "otázku sa musí dať odpovedať áno alebo nie" % verzia) from None


def _over_vypinace(repo, commit, suhlas, predosle):
    """Na čo sa vydanie pýta, to musí prísť vypnuté: je to nový modul, alebo to v kóde drží vypínač."""
    boli = {z["cesta"] for z in predosle["subory"]} if predosle else set()
    for vec in suhlas:
        modul = "jadro/moduly/%s/modul.json" % vec
        if modul not in boli and _git(repo, ["ls-tree", "--name-only", commit, "--", modul]).strip():
            continue
        if not _git(repo, ["grep", "-lIF", 'suhlas("%s")' % vec, commit, "--", "jadro", "rd"], kody=(0, 1)):
            raise Chyba("vec '%s' v riadku Súhlas nemá vypínač suhlas(\"%s\") ani to nie je nový modul; v domácnosti by sa zapla "
                        "sama" % (vec, vec))


def _vety_zmien(obsah, verzia):
    """Položky zmien pre ľudí: odrážky z časti danej verzie, 1 až 10 po najviac 300 znakov."""
    vety, otvorena = [], False
    for riadok in _cast_zmien(obsah, verzia):
        if riadok.startswith(("- ", "* ")):
            vety.append(riadok[2:].strip())
            otvorena = True
        elif otvorena and riadok.startswith(" ") and riadok.strip():
            vety[-1] += " " + riadok.strip()
        else:
            otvorena = False
    if not 1 <= len(vety) <= 10 or not all(1 <= len(v) <= 300 for v in vety):
        raise Chyba("ZMENY.md potrebuje pre verziu %s 1 až 10 odrážok, každú najviac 300 znakov" % verzia)
    return vety


def _zoznam_suborov(cesta_archivu):
    """Súpis členov archívu: cesta, veľkosť, práva a SHA-256 obsahu."""
    zoznam = []
    with tarfile.open(cesta_archivu, "r:gz") as tar:
        for clen in tar.getmembers():
            if clen.isdir():
                continue
            if not clen.isreg():
                raise Chyba("vydanie smie mať len obyčajné súbory, '%s' je odkaz alebo iný druh" % clen.name)
            data = tar.extractfile(clen).read()
            prava = clen.mode & 0o7777
            zoznam.append({
                "cesta": clen.name,
                "velkost": len(data),
                "prava": "%04o" % prava,
                "sha256": hashlib.sha256(data).hexdigest(),
            })
    zoznam.sort(key=lambda z: z["cesta"])
    return zoznam


def _over_centralu(repo, commit):
    """Kľúče skúšobnej centrály patria len do laboratória."""
    cesta = "instalacia/siet.json"
    if _git(repo, ["ls-tree", "--name-only", commit, cesta]) and SKUSOBNA_CENTRALA in _git(
            repo, ["show", "%s:%s" % (commit, cesta)]).decode("utf-8", "replace"):
        raise Chyba("%s nesie kľúče skúšobnej centrály; patria len do skúšobného vydania (--skusobne)" % cesta)


def _priprav_priecinok(vystup):
    if os.path.isdir(vystup) and os.listdir(vystup):
        raise Chyba("priečinok '%s' už obsahuje súbory; do hotového vydania sa nezapisuje druhýkrát"
                    % vystup)
    os.makedirs(vystup, exist_ok=True)


# --- kľúče vo vydaní ----------------------------------------------------------


def _kluce_vo_vydani(subory):
    """{cesta: odtlačok} verejných kľúčov, podľa mena: prvý je používaný, druhý záložný."""
    return {z["cesta"]: z["sha256"] for z in sorted(subory, key=lambda z: z["cesta"])
            if re.fullmatch(r"rd/kluce/[^/]+\.pub", z["cesta"])}


def _over_kluce(subory, predosle, skusobne):
    """Vydanie nesie dva kľúče a z predošlého v ňom ostane aspoň jeden, inak by domácnosti ďalšie vydanie nemali čím overiť.
    Vráti odtlačky kľúčov, ktoré domácnosti s predošlým vydaním poznajú: niektorým z nich sa musí podpísať."""
    nove = _kluce_vo_vydani(subory)
    if skusobne:
        if not any(os.path.basename(c).startswith(doma.SKUSOBNY) for c in nove):
            raise Chyba("skúšobné vydanie potrebuje v rd/kluce skúšobný kľúč, súbor s menom %s….pub" % doma.SKUSOBNY)
        return sorted(nove.values())
    if (pocet := len(set(nove.values()))) != 2:
        raise Chyba("vydanie musí mať v rd/kluce dva rôzne verejné kľúče, používaný a záložný; má ich %d" % pocet)
    doteraz = _kluce_vo_vydani(predosle["subory"]) if predosle else nove
    if not set(doteraz.values()) & set(nove.values()):
        raise Chyba("vydanie nemá ani jeden kľúč z predošlého; meň ich po jednom, záložný sa stane používaným")
    return sorted(doteraz.values())


# --- hlavná vetva -------------------------------------------------------------


def _hotove_vydanie(priecinok, kluce=None):
    """(súpis, jeho bajty) podpísaného vydania, v ktorom sedí archív aj hlavná vetva."""
    cesta, sig = (os.path.join(priecinok, meno) for meno in PODPISY["vydanie"])
    bajty = _bajty(cesta)
    if not os.path.isfile(sig) or _kluc_podpisu(cesta, sig, kluce) is None:
        raise Chyba("vydanie v '%s' nemá platný podpis; použiť sa dá len podpísané" % priecinok)
    return _over_vydanie(priecinok, bajty), bajty


def _over_vydanie(priecinok, bajty):
    """Archív aj hlavná vetva musia patriť k súpisu. Rovnako to overí každá domácnosť."""
    try:
        data, subory, moduly = doma._rozbor_supisu(bajty)
        doma._over_archiv(priecinok, data)
        if "vetva" not in data:
            doma.over_hlavnu(doma._vydanie(priecinok, data, subory, moduly), data.get("hlavna_vetva"))
    except doma.ChybaVydania as e:
        raise Chyba("vydanie v '%s' nesedí: %s" % (priecinok, e)) from None
    return data


def _predosle_vydanie(priecinok):
    """Naposledy zverejnené vydanie. Podpísať ho mohol kľúč, ktorý už vedľa nástroja nie je, preto platia jeho vlastné."""
    with tempfile.TemporaryDirectory() as kluce:
        for archiv in glob.glob(os.path.join(glob.escape(priecinok), "*.tar.gz")):
            with tarfile.open(archiv, "r:gz") as tar:
                for clen in tar:
                    if clen.isreg() and re.fullmatch(r"rd/kluce/[^/]+\.pub", clen.name):
                        with open(os.path.join(kluce, os.path.basename(clen.name)), "wb") as f:
                            f.write(tar.extractfile(clen).read())
        return _hotove_vydanie(priecinok, kluce)[0]


def _zapis_vydania(archiv, sprava, kedy, rodic):
    """Vstup pre git fast-import: jediný zápis so súbormi archívu. Autor je Redimo Domov, vývojová história v ňom nie je."""
    sprava = sprava.encode("utf-8")
    casti = [b"commit refs/heads/main\ncommitter %s %d +0000\ndata %d\n%s\n" % (KTO.encode(), kedy, len(sprava), sprava),
             b"from %s\n" % rodic.encode() if rodic else b"", b"deleteall\n"]
    with tarfile.open(archiv, "r:gz") as tar:
        for clen in tar:
            if clen.isreg():
                data = tar.extractfile(clen).read()
                rezim = b"100755" if clen.mode & 0o100 else b"100644"
                casti += [b"M %s inline %s\ndata %d\n" % (rezim, clen.name.encode("utf-8"), len(data)), data, b"\n"]
    return b"".join(casti)


def _hlavna_vetva(vystup, archiv, sprava, kedy, predosle, priecinok):
    """Vyrobí hlavna.bundle a vráti jej záznam do súpisu."""
    balik = os.path.join(vystup, doma.HLAVNA)
    with tempfile.TemporaryDirectory() as sklad:
        _git(sklad, ["init", "-q", "--bare", "--template="])
        rodic = predosle and predosle["hlavna_vetva"]["zapis"]
        if rodic:
            _prevezmi_hlavnu(sklad, priecinok)
        _git(sklad, ["fast-import", "--quiet"], _zapis_vydania(archiv, sprava, kedy, rodic))
        zapis = _git(sklad, ["rev-parse", "refs/heads/main"]).decode("ascii").strip()
        objekt = _git(sklad, ["cat-file", "commit", zapis]).decode("utf-8")
        _git(sklad, ["bundle", "create", "--version=2", "-q", balik, "refs/heads/main"])
    if os.path.getsize(balik) > doma.MAX_HLAVNA:
        raise Chyba("hlavná vetva má viac než %d MB, domácnosti by ju neprijali" % (doma.MAX_HLAVNA // 1024 ** 2))
    return {"zapis": zapis, "objekt": objekt, "odtlacok": hashlib.sha256(_bajty(balik)).hexdigest()}


def _prevezmi_hlavnu(sklad, priecinok):
    _git(sklad, ["fetch", "-q", os.path.abspath(os.path.join(priecinok, doma.HLAVNA)), "refs/heads/main:refs/heads/main"])


def _zapisy_hlavnej(priecinok):
    """Zápisy všetkých vydaní, ktoré sú v hlavnej vetve tohto vydania."""
    with tempfile.TemporaryDirectory() as sklad:
        _git(sklad, ["init", "-q", "--bare", "--template="])
        _prevezmi_hlavnu(sklad, priecinok)
        return set(_git(sklad, ["rev-list", "refs/heads/main"]).decode("ascii").split())


def zostav(args):
    args.vystup = os.path.abspath(args.vystup)      # git sa spúšťa v priečinku repozitára
    verzia, commit = _verzia_a_commit(args.repo, args.ref)
    if not VERZIA_RE.match(args.najstarsia):
        raise Chyba("neplatný tvar najstaršej verzie '%s' (očakáva sa RRRR.M.P)" % args.najstarsia)
    if (args.vetva is None) != (args.hlavna is None) or args.vetva and not VETVA_RE.fullmatch(args.vetva):
        raise Chyba("vydanie vetvy potrebuje --vetva (id zakladajúceho zápisu alebo domu) aj --hlavna")
    if (args.vetva is None) == (args.predosle is None):
        raise Chyba("hlavné vydanie potrebuje --predosle: priečinok naposledy zverejneného vydania, pri úplne prvom slovo nic; "
                    "vydanie vetvy ho nemá")
    if args.zavaznost == "bezpecnostna" and not args.vetva and args.najstarsia == "0.0.0":
        raise Chyba("bezpečnostné vydanie potrebuje --najstarsia: verziu, ktorú opravuje a od ktorej nemá nič nové")
    if not args.skusobne:
        _over_centralu(args.repo, commit)
    korenove = _git(args.repo, ["ls-tree", "--name-only", commit]).decode("utf-8").splitlines()
    if chyba := sorted(set(LICENCIA) - set(korenove)):
        raise Chyba("vo vydaní chýba %s; licencia a autor patria do každého vydania" % ", ".join(chyba))
    predosle = _predosle_vydanie(args.predosle) if args.predosle not in (None, "nic") else None
    if predosle and (predosle.get("skusobne") is True) != args.skusobne:
        raise Chyba("skúšobné vydanie nadväzuje len na skúšobné a ostré len na ostré")
    _skontroluj_udaje(args.repo, commit, args.zakazane)
    zmeny = _git(args.repo, ["show", "%s:ZMENY.md" % commit]).decode("utf-8")
    moduly, suhlas = _spracuj_zmeny(zmeny, verzia)
    _over_vypinace(args.repo, commit, suhlas, predosle)
    if suhlas and args.zavaznost == "bezpecnostna":
        raise Chyba("bezpečnostné vydanie nesmie priniesť nič, na čo treba súhlas; vydaj to zvlášť ako funkčné")

    _priprav_priecinok(args.vystup)
    try:
        _zostav_do(args, verzia, commit, zmeny, moduly, suhlas, predosle)
    except BaseException:                           # nedokončené vydanie nesmie vyzerať ako hotové
        for meno in os.listdir(args.vystup):
            os.unlink(os.path.join(args.vystup, meno))
        raise
    print("vydanie %s (commit %s) je zostavené v %s" % (verzia, commit[:12], args.vystup))


def _zostav_do(args, verzia, commit, zmeny, moduly, suhlas, predosle):
    archiv = os.path.join(args.vystup, "redimo-domov-%s.tar.gz" % verzia)
    # git archive kladie každému členu čas commitu, preto je výstup
    # pre ten istý commit vždy bajt po bajte rovnaký.
    mimo = sorted(doma.MIMO_VYDANIA) + ([] if args.skusobne else ["rd/kluce/%s*" % doma.SKUSOBNY])
    _git(args.repo, ["archive", "--format=tar.gz", "--output=%s" % archiv, commit, "--", ".",
                     *(":(exclude)" + cesta for cesta in mimo)])
    odtlacok = hashlib.sha256(_bajty(archiv)).hexdigest()
    subory = _zoznam_suborov(archiv)
    supis = {
        "verzia": verzia,
        "commit": commit,
        "najstarsia": args.najstarsia,
        "zavaznost": args.zavaznost,
        "moduly": moduly,
        "suhlas": ["%s: %s" % x for x in suhlas.items()],
        "archiv": os.path.basename(archiv),
        "odtlacok_archivu": odtlacok,
        "subory": subory,
    }
    if (povod := _povod(args.repo, commit)) is not None:
        supis["povod"] = povod
    if args.vetva:
        supis.update(vetva=args.vetva, hlavna=".".join(map(str, _cisla_verzie(args.hlavna))))
    else:
        sprava = "Redimo Domov %s\n\n%s\n" % (verzia, "\n".join("- " + v for v in _vety_zmien(zmeny, verzia)))
        kedy = int(_git(args.repo, ["show", "-s", "--format=%ct", commit]))
        supis["poznaju_kluce"] = _over_kluce(subory, predosle, args.skusobne)
        supis["hlavna_vetva"] = _hlavna_vetva(args.vystup, archiv, sprava, kedy, predosle, args.predosle)
    if args.skusobne:
        supis["skusobne"] = True
    bajty = (json.dumps(supis, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    _over_vydanie(args.vystup, bajty)
    with open(os.path.join(args.vystup, "SUPIS.json"), "wb") as f:
        f.write(bajty)
    with open(os.path.join(args.vystup, "ZMENY.md"), "w", encoding="utf-8") as f:
        f.write(zmeny)


def _openssl(argumenty, pass_fds=()):
    return subprocess.run(["openssl", *argumenty], capture_output=True,
                          stdin=subprocess.DEVNULL, pass_fds=tuple(pass_fds))


def _zahod(sig):
    """Neoverený podpis nesmie ostať vedľa vydania."""
    if os.path.lexists(sig):
        os.unlink(sig)


def _kluc_podpisu(subor, sig, kluce=None):
    """Meno verejného kľúča Redima, ktorým podpis súboru sedí, alebo None."""
    kluce = kluce or KLUCE_CESTA
    pubs = sorted(f for f in os.listdir(kluce) if f.endswith(".pub")) \
        if os.path.isdir(kluce) else []
    if not pubs:
        raise Chyba("v %s nie je žiadny verejný kľúč (*.pub); podpis sa nedá overiť" % kluce)
    for pub in pubs:
        if _openssl(["pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", os.path.join(kluce, pub),
                     "-sigfile", sig, "-in", subor]).returncode == 0:
            return pub
    return None


def _over_kluc_podpisu(pub, data):
    """Skúšobný kľúč nikdy nepodpíše ostré vydanie ani naopak a hlavné vydanie len kľúč, ktorý domácnosti už poznajú."""
    if pub.startswith(doma.SKUSOBNY) != (data.get("skusobne") is True):
        raise Chyba("kľúč %s sa sem nehodí: skúšobným kľúčom sa podpisuje len to, čo je zostavené ako skúšobné" % pub)
    odtlacok = hashlib.sha256(_bajty(os.path.join(KLUCE_CESTA, pub))).hexdigest()
    if odtlacok not in data.get("poznaju_kluce", [odtlacok]):
        raise Chyba("kľúč %s domácnosti s predošlým vydaním ešte nepoznajú; podpíš ho doterajším" % pub)
    return odtlacok


def podpis(args):
    vystup = args.vystup
    subor, sig = (os.path.join(vystup, meno) for meno in PODPISY[args.co])
    if not os.path.isfile(subor):
        raise Chyba("v priečinku '%s' chýba %s; najprv spusti %s"
                    % (vystup, os.path.basename(subor), "zostav" if args.co == "vydanie" else "zoznam"))
    if os.path.exists(sig):
        raise Chyba("v priečinku '%s' už podpis existuje; do hotového vydania sa nezapisuje druhýkrát"
                    % vystup)
    if args.kluc_fd < 0:
        raise Chyba("deskriptor kľúča musí byť nezáporné číslo")
    data = _over_vydanie(vystup, _bajty(subor)) if args.co == "vydanie" else json.loads(_bajty(subor))
    if "vetva" in data:
        raise Chyba("vydanie vetvy podpisujú jej zakladatelia zápismi v sieti, nie Redimo")

    # Súkromný kľúč číta až openssl z /dev/fd; tento proces ho nikdy nečíta ani nevypíše.
    vysledok = _openssl(["pkeyutl", "-sign", "-rawin", "-inkey", "/dev/fd/%d" % args.kluc_fd,
                        "-in", subor, "-out", sig], pass_fds=(args.kluc_fd,))
    if vysledok.returncode != 0:
        _zahod(sig)
        raise Chyba("podpis zlyhal: %s" % vysledok.stderr.decode("utf-8", "replace").strip()[:200])
    try:
        pub = _kluc_podpisu(subor, sig)
    except Chyba:
        _zahod(sig)
        raise
    if pub is None:
        _zahod(sig)
        raise Chyba("podpis sa neoveril žiadnym verejným kľúčom z %s" % KLUCE_CESTA)
    try:
        odtlacok = _over_kluc_podpisu(pub, data)
    except Chyba:
        _zahod(sig)
        raise
    print("%s je podpísaný a overený kľúčom %s" % (os.path.basename(subor), pub))
    if args.co == "zoznam" and (cudzie := [v["verzia"] for v in data["vydania"] if odtlacok not in v.get("kluce", [odtlacok])]):
        print("POZOR: domácnosti s verziou %s tento kľúč nepoznajú a zoznam neoveria" % ", ".join(cudzie))


# --- zoznam vydaní ----------------------------------------------------------

def _bajty(cesta):
    try:
        with open(cesta, "rb") as f:
            return f.read()
    except OSError:
        raise Chyba("súbor '%s' sa nedá prečítať" % cesta) from None


def _cas(text):
    try:
        return datetime.datetime.strptime(text, TVAR_CASU)
    except (TypeError, ValueError):
        raise Chyba("neplatný čas %r (očakáva sa RRRR-MM-DDTHH:MM:SSZ)" % (text,)) from None


def _polozka_zoznamu(priecinok, kanal, podiel):
    """Záznam o hotovom vydaní. Všetko okrem kanála a podielu je z jeho podpísaného súpisu."""
    supis, bajty = _hotove_vydanie(priecinok)
    if "vetva" in supis:
        raise Chyba("v '%s' je vydanie vetvy, do zoznamu hlavných vydaní nepatrí" % priecinok)
    verzia = supis["verzia"]
    zmeny = _bajty(os.path.join(priecinok, "ZMENY.md")).decode("utf-8")
    return {
        "verzia": verzia, "zavaznost": supis["zavaznost"], "najstarsia": supis["najstarsia"], "kanal": kanal,
        "podiel": 100 if supis["zavaznost"] == "bezpecnostna" else podiel,
        "zmeny": _vety_zmien(zmeny, verzia), "cesta": verzia + "/",
        "velkost": os.path.getsize(os.path.join(priecinok, supis["archiv"])),
        "odtlacok_supisu": hashlib.sha256(bajty).hexdigest(),
        "zapis": supis["hlavna_vetva"]["zapis"], "kluce": sorted(_kluce_vo_vydani(supis["subory"]).values()),
        **({"skusobne": True} if supis.get("skusobne") else {}),
    }


def _over_nove(nova, vydania, priecinok):
    """Hlavná vetva je u všetkých jedna a oprava neprinesie funkcie tomu, kto ich nechce."""
    zapisy = _zapisy_hlavnej(priecinok)
    for v in vydania.values():
        if v.get("zapis", nova["zapis"]) not in zapisy:
            raise Chyba("verzia %s nenadväzuje na zverejnenú %s; zostav ju znova s --predosle na posledné zverejnené vydanie"
                        % (nova["verzia"], v["verzia"]))
        if bool(v.get("skusobne")) != bool(nova.get("skusobne")):
            raise Chyba("skúšobné a ostré vydania nesmú byť v jednom zozname")
        if nova["zavaznost"] == "bezpecnostna" != v["zavaznost"] and (
                doma._cisla(nova["najstarsia"]) < doma._cisla(v["verzia"]) < doma._cisla(nova["verzia"])):
            raise Chyba("oprava %s by domácnostiam na verzii %s priniesla aj funkcie z %s; zostav ju s --najstarsia %s a pre "
                        "staršie verzie vydaj vlastnú opravu" % (nova["verzia"], nova["najstarsia"], v["verzia"], v["verzia"]))


def _predosly_zoznam(cesta):
    if cesta == "nic":
        return {"poradie": 0, "vydania": []}
    try:
        data = json.loads(_bajty(cesta).decode("utf-8"))
        if data["format"] == 1 and isinstance(data["poradie"], int) and isinstance(data["vydania"], list):
            return data
    except (ValueError, KeyError, TypeError):
        pass
    raise Chyba("'%s' nie je zoznam vydaní" % cesta)


def _bez_opravy(opravy, vydania):
    """Verzie, na ktorých domácnosť s vypnutými alebo odloženými funkciami túto opravu nedostane."""
    if not opravy:
        return []
    cisla, posledna = doma._cisla, max(doma._cisla(o["verzia"]) for o in opravy)
    return [v["verzia"] for v in vydania if cisla(v["verzia"]) < posledna and not any(
        cisla(o["najstarsia"]) <= cisla(v["verzia"]) <= cisla(o["verzia"]) for o in opravy)]


def zoznam(args):
    if args.vydanie and (args.podiel is None or args.kanal is None):
        raise Chyba("k vydaniu treba --podiel aj --kanal")
    if args.podiel is not None and not 0 <= args.podiel <= 100:
        raise Chyba("podiel je percento domácností, 0 až 100")
    predosly = _predosly_zoznam(args.predosly)
    prilohy = args.prilohy or predosly.get("prilohy")
    if prilohy is not None and not (isinstance(prilohy, str) and doma.RE_WEB.fullmatch(prilohy)):
        raise Chyba("adresa príloh musí byť https://…/ s lomkou na konci, nie %r" % (prilohy,))
    vydane = _cas(args.vydane) if args.vydane else datetime.datetime.now(datetime.timezone.utc)
    if "vydane" in predosly and vydane.replace(tzinfo=None) < _cas(predosly["vydane"]):
        raise Chyba("nový zoznam by mal starší čas než predošlý (%s)" % predosly["vydane"])
    vydania, nove = {v["verzia"]: v for v in predosly["vydania"]}, []
    for priecinok in args.vydanie:
        nova = _polozka_zoznamu(priecinok, args.kanal, args.podiel)
        if nova["verzia"] not in vydania:
            _over_nove(nova, vydania, priecinok)
            nove.append(nova)
        elif vydania[nova["verzia"]]["odtlacok_supisu"] != nova["odtlacok_supisu"]:
            raise Chyba("verzia %s už vyšla s iným obsahom; vydaj ju pod novým číslom" % nova["verzia"])
        vydania[nova["verzia"]] = nova
    data = {
        "format": 1, "poradie": predosly["poradie"] + 1, "vydane": vydane.strftime(TVAR_CASU),
        "plati_do": (vydane + datetime.timedelta(days=PLATNOST_DNI)).strftime(TVAR_CASU),
        "vydania": sorted(vydania.values(), key=lambda v: _cisla_verzie(v["verzia"])),
        **({"skusobne": True} if any(v.get("skusobne") for v in vydania.values()) else {}),
        **({"prilohy": prilohy} if prilohy else {}),
    }
    ciel, sig = (os.path.join(args.vystup, meno) for meno in PODPISY["zoznam"])
    if os.path.lexists(ciel) or os.path.lexists(sig):
        raise Chyba("v priečinku '%s' už zoznam vydaní je; zvoľ iný priečinok" % args.vystup)
    os.makedirs(args.vystup, exist_ok=True)
    with open(ciel, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print("zoznam vydaní číslo %d má %d vydaní a platí do %s" % (data["poradie"], len(vydania), data["plati_do"]))
    if bez := _bez_opravy([v for v in nove if v["zavaznost"] == "bezpecnostna"], data["vydania"]):
        print("POZOR: na verziách %s túto opravu nedostane, kto má funkčné vydania vypnuté alebo odložené. Ak sa ich chyba týka, "
              "vydaj ju aj pre ne." % ", ".join(bez))


# --- všetko na nahratie na GitHub ----------------------------------------------

def github(args):
    """Zostaví a podpíše vydanie aj nový zoznam do jedného priečinka a skontroluje ho kódom domácnosti. Nič nenahráva."""
    if not doma.RE_WEB.fullmatch(args.prilohy):
        raise Chyba("adresa príloh musí byť https://…/ s lomkou na konci")
    try:
        subor = stat.S_ISREG(os.fstat(args.kluc_fd).st_mode)
    except OSError:
        subor = False
    if not subor:                                   # openssl ho číta dvakrát, z rúry by druhýkrát nedostal nič
        raise Chyba("kľúč podpíše vydanie aj zoznam, --kluc-fd preto musí byť otvorený súbor, nie rúra")
    verzia, _ = _verzia_a_commit(args.repo, args.ref)
    vystup = os.path.abspath(args.vystup)
    _priprav_priecinok(vystup)
    prilohy, vetva = os.path.join(vystup, "prilohy", verzia), os.path.join(vystup, "vetva")
    try:
        zostav(argparse.Namespace(repo=args.repo, ref=args.ref, vystup=prilohy, zakazane=args.zakazane,
                                  najstarsia=args.najstarsia, zavaznost=args.zavaznost, predosle=args.predosle,
                                  skusobne=False, vetva=None, hlavna=None))
        podpis(argparse.Namespace(vystup=prilohy, co="vydanie", kluc_fd=args.kluc_fd))
        zoznam(argparse.Namespace(predosly=args.predosly, vystup=vetva, vydanie=[prilohy], podiel=args.podiel,
                                  kanal=args.kanal, vydane=args.vydane, prilohy=args.prilohy))
        podpis(argparse.Namespace(vystup=vetva, co="zoznam", kluc_fd=args.kluc_fd))
        _skontroluj_nahratie(vystup, verzia)
    except BaseException:                           # polovičný priečinok sa nesmie nahrať
        shutil.rmtree(vystup, ignore_errors=True)
        raise
    print("Priečinok %s prešiel kontrolou domácnosti. Na GitHube: vydanie s tagom %s a prílohami zo %s, potom súbory zo %s "
          "do koreňa vetvy vydania. Až po prílohách, inak by domácnosti videli vydanie, ktoré sa nedá stiahnuť."
          % (vystup, verzia, prilohy, vetva))


def _skontroluj_nahratie(vystup, verzia):
    """Priečinok prečíta ten istý kód ako domácnosť: zoznam s podpisom, súpis podľa zoznamu a vydanie s podpisom, archívom,
    hlavnou vetvou a kľúčmi. Cesta k vydaniu musí sedieť s tagom, pod ktorým ležia prílohy."""
    vetva, priecinok = os.path.join(vystup, "vetva"), os.path.join(vystup, "prilohy", verzia)
    teraz = datetime.datetime.now(datetime.timezone.utc).timestamp()
    try:
        z = doma.over_zoznam(*(_bajty(os.path.join(vetva, meno)) for meno in PODPISY["zoznam"]), KLUCE_CESTA, teraz, 0)
        v = next((p for p in z.vydania if p.verzia == verzia), None)
        if v is None or v.cesta != verzia + "/" or not v.prilohy:
            raise Chyba("zoznam vydaní neuvádza vydanie %s s prílohami pod tagom %s" % (verzia, verzia))
        archiv = os.path.join(priecinok, "redimo-domov-%s.tar.gz" % verzia)
        if hashlib.sha256(_bajty(os.path.join(priecinok, "SUPIS.json"))).hexdigest() != v.odtlacok_supisu \
                or not os.path.isfile(archiv) or os.path.getsize(archiv) != v.velkost:
            raise Chyba("súpis alebo archív vydania %s nesedí so zoznamom vydaní" % verzia)
        hotove = doma.over(priecinok, KLUCE_CESTA, v.najstarsia)
        if (hotove.verzia, hotove.zavaznost) != (v.verzia, v.zavaznost):
            raise Chyba("súpis vydania %s nesedí so zoznamom vydaní" % verzia)
    except doma.ChybaVydania as e:
        raise Chyba("domácnosť by priečinok neprijala: %s" % e) from None


def _volby_zostavenia(p):
    p.add_argument("--repo", default=".", help="koreň repozitára")
    p.add_argument("--ref", required=True, help="commit vydania")
    p.add_argument("--zakazane", required=True, help="zoznam zakázaných výrazov")
    p.add_argument("--najstarsia", default="0.0.0", help="najstaršia verzia, z ktorej sa dá prejsť (predvolené 0.0.0)")
    p.add_argument("--zavaznost", default="bezna", choices=ZAVAZNOSTI)
    p.add_argument("--predosle", help="priečinok naposledy zverejneného vydania, pri úplne prvom slovo nic")


def _volby_zoznamu(p, povinne, prilohy=None):
    p.add_argument("--predosly", required=True, help="doterajší vydania.json alebo 'nic'")
    p.add_argument("--podiel", type=int, required=povinne, help="percento domácností, bezpečnostné vydanie má vždy 100")
    p.add_argument("--kanal", choices=KANALY, required=povinne)
    p.add_argument("--vydane", help="čas vydania zoznamu v UTC, predvolene teraz")
    p.add_argument("--prilohy", default=prilohy,
                   help="adresa, pod ktorou ležia priečinky vydaní (prílohy vydaní na GitHube); bez nej z predošlého zoznamu")


def _volba_kluca(p):
    p.add_argument("--kluc-fd", required=True, type=int, help="otvorený deskriptor so súkromným kľúčom")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="vydaj.py",
        description="Zostavenie a podpis vydania. Návratový kód: 0 úspech, 1 chyba, 2 zlé použitie.")
    pod = parser.add_subparsers(dest="prikaz", required=True)

    p_zostav = pod.add_parser("zostav", help="zostaví adresár vydania z commitu")
    _volby_zostavenia(p_zostav)
    p_zostav.add_argument("--vystup", required=True, help="prázdny priečinok pre výstup")
    p_zostav.add_argument("--skusobne", action="store_true", help="vydanie so skúšobným kľúčom, len pre skúšobný počítač")
    p_zostav.add_argument("--vetva", help="keď ide o vydanie vetvy: id zakladajúceho zápisu, alebo „domu“")
    p_zostav.add_argument("--hlavna", help="hlavná verzia, z ktorej vetva vychádza")
    p_zostav.set_defaults(funkcia=zostav)

    p_zoznam = pod.add_parser("zoznam", help="vyrobí vydania.json, ktorý číta domácnosť")
    _volby_zoznamu(p_zoznam, False)
    p_zoznam.add_argument("--vystup", required=True, help="priečinok pre nový vydania.json")
    p_zoznam.add_argument("--vydanie", nargs="+", default=[], help="priečinky podpísaných vydaní")
    p_zoznam.set_defaults(funkcia=zoznam)

    p_podpis = pod.add_parser("podpis", help="podpíše SUPIS.json alebo vydania.json kľúčom z deskriptora")
    p_podpis.add_argument("--vystup", required=True, help="priečinok so zostaveným vydaním alebo zoznamom")
    p_podpis.add_argument("--co", default="vydanie", choices=sorted(PODPISY))
    _volba_kluca(p_podpis)
    p_podpis.set_defaults(funkcia=podpis)

    p_github = pod.add_parser("github", help="zostaví a podpíše vydanie aj zoznam do jedného priečinka na nahratie a "
                                             "skontroluje ho kódom domácnosti")
    _volby_zostavenia(p_github)
    _volby_zoznamu(p_github, True, doma.ADRESA_PRILOH)
    p_github.add_argument("--vystup", required=True, help="prázdny priečinok; prilohy/<verzia> patria k vydaniu na GitHube, "
                                                          "vetva/ do vetvy vydania")
    _volba_kluca(p_github)
    p_github.set_defaults(funkcia=github)

    args = parser.parse_args(argv)
    try:
        args.funkcia(args)
    except Chyba as e:
        print("chyba: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
