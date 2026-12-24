#!/usr/bin/env python3
"""Zostavenie a podpísanie vydania Redima Domov. Beží v Redime, nie v domácnosti.

Použitie:
  python3 -I nastroje/vydaj.py zostav --repo . --ref <commit> --vystup <priecinok>
      --zakazane <subor> [--najstarsia VERZIA] [--zavaznost bezna|dolezita|bezpecnostna]
  python3 -I nastroje/vydaj.py podpis --vystup <priecinok> --kluc-fd <cislo> [--co vydanie|zoznam]
  python3 -I nastroje/vydaj.py zoznam --predosly <subor|nic> --vystup <priecinok> [--vydane CAS]
      [--vydanie <priecinok>... --podiel 0-100 --kanal skusobne|stabilne]

Časť verzie v ZMENY.md má povinný riadok `Súhlas: žiadny`, alebo `Súhlas: prvá vec; druhá vec` so všetkými
novými tokmi údajov, poskytovateľmi AI a citlivými funkciami.
Príkaz `zoznam` bez `--vydanie` len predĺži platnosť doterajšieho zoznamu. `--podiel 0` uvoľňovanie zastaví.

Súkromný kľúč sa číta výhradne z otvoreného deskriptora a openssl ho dostane
cez /dev/fd/<cislo>; nikdy nejde do argumentu, výpisu ani súboru na disku.

Návratový kód: 0 úspech, 1 nález alebo chyba, 2 chybné použitie.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile

KONTROLA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kontrola_udajov.py")
# Verejné kľúče Redima ležia vedľa tohto nástroja, nie v balenom repozitári.
KLUCE_CESTA = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), os.pardir, "rd", "kluce"))

VERZIA_RE = re.compile(r"^\d{4}\.\d{1,2}\.\d+$")
# Najstaršia podporovaná verzia môže byť aj „0.0.0“ (od ktorejkoľvek sa dá prejsť).
NAJSTARSIA_RE = re.compile(r"^\d{1,4}\.\d{1,2}\.\d+$")
ZAVAZNOSTI = ("bezna", "dolezita", "bezpecnostna")
KANALY = ("skusobne", "stabilne")
PLATNOST_DNI = 30
TVAR_CASU = "%Y-%m-%dT%H:%M:%SZ"
# Skúška inštalácie na čistom počítači vie počítač reštartovať, do domácnosti nepatrí.
MIMO_VYDANIA = ("nastroje/skuska_pocitac.py", "nastroje/skuska_pocitac_odpovede.json", "testy/test_skuska_pocitac.py")
PODPISY = {"vydanie": ("SUPIS.json", "SUPIS.sig"), "zoznam": ("vydania.json", "vydania.sig")}


class Chyba(Exception):
    """Chyba zostavenia alebo podpisu; vedie k návratovému kódu 1."""


def _git(repo, argumenty):
    try:
        vysledok = subprocess.run(["git", "-C", repo, *argumenty],
                                 capture_output=True, stdin=subprocess.DEVNULL)
    except OSError:
        raise Chyba("program git sa nedá spustiť") from None
    if vysledok.returncode != 0:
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
    """Vráti moduly a veci, na ktoré treba súhlas, z časti ZMENY.md danej verzie."""
    moduly, suhlasy = [], []
    for riadok in _cast_zmien(obsah, verzia):
        if riadok.lower().startswith("moduly:"):
            moduly = [m.strip() for m in riadok.split(":", 1)[1].split(",") if m.strip()]
        elif riadok.lower().startswith("súhlas:"):
            suhlasy.append(riadok.split(":", 1)[1].strip())
    if len(suhlasy) != 1 or not suhlasy[0]:
        raise Chyba("ZMENY.md potrebuje pre verziu %s práve jeden riadok 'Súhlas: žiadny' alebo zoznam nových tokov "
                    "údajov, poskytovateľov AI a citlivých funkcií oddelený bodkočiarkou" % verzia)
    if suhlasy[0].rstrip(".").lower() == "žiadny":
        return moduly, []
    suhlas = [s.strip() for s in suhlasy[0].split(";") if s.strip()]
    if not suhlas or any(s.lower().startswith("žiad") for s in suhlas):
        raise Chyba("riadok 'Súhlas:' verzie %s je nejasný; napíš presne 'žiadny' alebo vymenuj veci" % verzia)
    return moduly, suhlas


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


def _priprav_priecinok(vystup):
    if os.path.isdir(vystup) and os.listdir(vystup):
        raise Chyba("priečinok '%s' už obsahuje súbory; do hotového vydania sa nezapisuje druhýkrát"
                    % vystup)
    os.makedirs(vystup, exist_ok=True)


def zostav(args):
    args.vystup = os.path.abspath(args.vystup)      # git sa spúšťa v priečinku repozitára
    verzia, commit = _verzia_a_commit(args.repo, args.ref)
    if not NAJSTARSIA_RE.match(args.najstarsia):
        raise Chyba("neplatný tvar najstaršej verzie '%s' (očakáva sa RRRR.M.P)" % args.najstarsia)
    _skontroluj_udaje(args.repo, commit, args.zakazane)
    zmeny = _git(args.repo, ["show", "%s:ZMENY.md" % commit]).decode("utf-8")
    moduly, suhlas = _spracuj_zmeny(zmeny, verzia)
    if suhlas and args.zavaznost == "bezpecnostna":
        raise Chyba("bezpečnostné vydanie nesmie priniesť nič, na čo treba súhlas; vydaj to zvlášť ako funkčné")

    _priprav_priecinok(args.vystup)
    archiv = os.path.join(args.vystup, "redimo-domov-%s.tar.gz" % verzia)
    # git archive kladie každému členu čas commitu, preto je výstup
    # pre ten istý commit vždy bajt po bajte rovnaký.
    _git(args.repo, ["archive", "--format=tar.gz", "--output=%s" % archiv, commit, "--", ".",
                     *(":(exclude)" + cesta for cesta in MIMO_VYDANIA)])
    with open(archiv, "rb") as f:
        odtlacok = hashlib.sha256(f.read()).hexdigest()

    supis = {
        "verzia": verzia,
        "commit": commit,
        "najstarsia": args.najstarsia,
        "zavaznost": args.zavaznost,
        "moduly": moduly,
        "suhlas": suhlas,
        "archiv": os.path.basename(archiv),
        "odtlacok_archivu": odtlacok,
        "subory": _zoznam_suborov(archiv),
    }
    with open(os.path.join(args.vystup, "SUPIS.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(supis, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    with open(os.path.join(args.vystup, "ZMENY.md"), "w", encoding="utf-8") as f:
        f.write(zmeny)
    print("vydanie %s (commit %s) je zostavené v %s" % (verzia, commit[:12], args.vystup))


def _openssl(argumenty, pass_fds=()):
    return subprocess.run(["openssl", *argumenty], capture_output=True,
                          stdin=subprocess.DEVNULL, pass_fds=tuple(pass_fds))


def _zahod(sig):
    """Neoverený podpis nesmie ostať vedľa vydania."""
    if os.path.lexists(sig):
        os.unlink(sig)


def _kluc_podpisu(subor, sig):
    """Meno verejného kľúča Redima, ktorým podpis súboru sedí, alebo None."""
    pubs = sorted(f for f in os.listdir(KLUCE_CESTA) if f.endswith(".pub")) \
        if os.path.isdir(KLUCE_CESTA) else []
    if not pubs:
        raise Chyba("v %s nie je žiadny verejný kľúč (*.pub); podpis sa nedá overiť" % KLUCE_CESTA)
    for pub in pubs:
        if _openssl(["pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", os.path.join(KLUCE_CESTA, pub),
                     "-sigfile", sig, "-in", subor]).returncode == 0:
            return pub
    return None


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
    print("%s je podpísaný a overený kľúčom %s" % (os.path.basename(subor), pub))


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
    cesta, sig = (os.path.join(priecinok, meno) for meno in PODPISY["vydanie"])
    bajty = _bajty(cesta)
    if not os.path.isfile(sig) or _kluc_podpisu(cesta, sig) is None:
        raise Chyba("vydanie v '%s' nemá platný podpis; do zoznamu ide len podpísané" % priecinok)
    supis = json.loads(bajty.decode("utf-8"))
    archiv = _bajty(os.path.join(priecinok, supis["archiv"]))
    if hashlib.sha256(archiv).hexdigest() != supis["odtlacok_archivu"]:
        raise Chyba("archív v '%s' nesedí so súpisom" % priecinok)
    verzia = supis["verzia"]
    zmeny = _bajty(os.path.join(priecinok, "ZMENY.md")).decode("utf-8")
    return {
        "verzia": verzia, "zavaznost": supis["zavaznost"], "najstarsia": supis["najstarsia"], "kanal": kanal,
        "podiel": 100 if supis["zavaznost"] == "bezpecnostna" else podiel,
        "zmeny": _vety_zmien(zmeny, verzia), "cesta": verzia + "/", "velkost": len(archiv),
        "odtlacok_supisu": hashlib.sha256(bajty).hexdigest(),
    }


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


def zoznam(args):
    if args.vydanie and (args.podiel is None or args.kanal is None):
        raise Chyba("k vydaniu treba --podiel aj --kanal")
    if args.podiel is not None and not 0 <= args.podiel <= 100:
        raise Chyba("podiel je percento domácností, 0 až 100")
    predosly = _predosly_zoznam(args.predosly)
    vydane = _cas(args.vydane) if args.vydane else datetime.datetime.now(datetime.timezone.utc)
    if "vydane" in predosly and vydane.replace(tzinfo=None) < _cas(predosly["vydane"]):
        raise Chyba("nový zoznam by mal starší čas než predošlý (%s)" % predosly["vydane"])
    vydania = {v["verzia"]: v for v in predosly["vydania"]}
    for priecinok in args.vydanie:
        nova = _polozka_zoznamu(priecinok, args.kanal, args.podiel)
        stara = vydania.get(nova["verzia"], nova)
        if stara["odtlacok_supisu"] != nova["odtlacok_supisu"]:
            raise Chyba("verzia %s už vyšla s iným obsahom; vydaj ju pod novým číslom" % nova["verzia"])
        vydania[nova["verzia"]] = nova
    data = {
        "format": 1, "poradie": predosly["poradie"] + 1, "vydane": vydane.strftime(TVAR_CASU),
        "plati_do": (vydane + datetime.timedelta(days=PLATNOST_DNI)).strftime(TVAR_CASU),
        "vydania": sorted(vydania.values(), key=lambda v: _cisla_verzie(v["verzia"])),
    }
    ciel, sig = (os.path.join(args.vystup, meno) for meno in PODPISY["zoznam"])
    if os.path.lexists(ciel) or os.path.lexists(sig):
        raise Chyba("v priečinku '%s' už zoznam vydaní je; zvoľ iný priečinok" % args.vystup)
    os.makedirs(args.vystup, exist_ok=True)
    with open(ciel, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print("zoznam vydaní číslo %d má %d vydaní a platí do %s" % (data["poradie"], len(vydania), data["plati_do"]))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="vydaj.py",
        description="Zostavenie a podpis vydania. Návratový kód: 0 úspech, 1 chyba, 2 zlé použitie.")
    pod = parser.add_subparsers(dest="prikaz", required=True)

    p_zostav = pod.add_parser("zostav", help="zostaví adresár vydania z commitu")
    p_zostav.add_argument("--repo", default=".", help="koreň repozitára")
    p_zostav.add_argument("--ref", required=True, help="commit vydania")
    p_zostav.add_argument("--vystup", required=True, help="prázdny priečinok pre výstup")
    p_zostav.add_argument("--zakazane", required=True, help="zoznam zakázaných výrazov")
    p_zostav.add_argument("--najstarsia", default="0.0.0",
                          help="najstaršia verzia, z ktorej sa dá prejsť (predvolené 0.0.0)")
    p_zostav.add_argument("--zavaznost", default="bezna", choices=ZAVAZNOSTI)
    p_zostav.set_defaults(funkcia=zostav)

    p_zoznam = pod.add_parser("zoznam", help="vyrobí vydania.json, ktorý číta domácnosť")
    p_zoznam.add_argument("--predosly", required=True, help="doterajší vydania.json alebo 'nic'")
    p_zoznam.add_argument("--vystup", required=True, help="priečinok pre nový vydania.json")
    p_zoznam.add_argument("--vydanie", nargs="+", default=[], help="priečinky podpísaných vydaní")
    p_zoznam.add_argument("--podiel", type=int, help="percento domácností, bezpečnostné vydanie má vždy 100")
    p_zoznam.add_argument("--kanal", choices=KANALY)
    p_zoznam.add_argument("--vydane", help="čas vydania zoznamu v UTC, predvolene teraz")
    p_zoznam.set_defaults(funkcia=zoznam)

    p_podpis = pod.add_parser("podpis", help="podpíše SUPIS.json alebo vydania.json kľúčom z deskriptora")
    p_podpis.add_argument("--vystup", required=True, help="priečinok so zostaveným vydaním alebo zoznamom")
    p_podpis.add_argument("--co", default="vydanie", choices=sorted(PODPISY))
    p_podpis.add_argument("--kluc-fd", required=True, type=int,
                          help="otvorený deskriptor so súkromným kľúčom")
    p_podpis.set_defaults(funkcia=podpis)

    args = parser.parse_args(argv)
    try:
        args.funkcia(args)
    except Chyba as e:
        print("chyba: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
