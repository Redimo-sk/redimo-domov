#!/usr/bin/env python3
"""Kľúče centrály siete domácností (docs/CENTRALA.md). V domácnosti sa nikdy nepoužijú.

Na počítači, ktorý nikdy nebude v sieti (stačí Python a openssl):
  centrala_kluce.py hlavny SUBOR                      nový hlavný kľúč zašifrovaný heslom, vypíše jeho verejnú časť
  centrala_kluce.py poverenie SUBOR ZIADOST ODTLACOK VYSTUP --seria N --od N [--uzol KOD] [--zneuzity]
                                                      poverí pracovný kľúč zo žiadosti od uzávierky N
  S pomlčkou namiesto SUBOR ide hlavný kľúč rúrou, rovno do trezora alebo z neho: hlavny - … | trezor, trezor | poverenie - …
  --heslo KDE       heslo na prvom riadku súboru alebo rúry, napríklad /dev/fd/3; bez voľby si ho openssl vypýta v termináli
  --bez-hesla       len pri rúre, keď kľúč chráni jedine trezor

Obnovovací kľúč centrály na uloženie, zo vstupu na výstup:
  centrala_kluce.py zasifruj --heslo KDE   a   centrala_kluce.py odsifruj --heslo KDE

Na stroji centrály:
  centrala_kluce.py ziadost PRIECINOK [--uzol KOD]    nové kľúče do PRIECINOK a ziadost.json bez tajomstiev, vypíše jej odtlačok;
                                                      s --uzol len nový pracovný kľúč uzla, ktorý už preukaz má
  centrala_kluce.py siet PRIECINOK POVERENIE HLAVNY RELE VYSTUP
                                                      instalacia/siet.json prvého vydania; HLAVNY je verejná časť hlavného kľúča,
                                                      opísaná z obrazovky, ktorá ju vypísala, poverenie od iného sa odmietne
  centrala_kluce.py over PRIECINOK NASTAVENIA         sú všetky kľúče celé a patria k certifikátom a sieti v NASTAVENIA?
  centrala_kluce.py pockaj PRIECINOK NASTAVENIA       počká, kým budú; volá ho redimo-centrala-kluce.service
  centrala_kluce.py skusobne PRIECINOK RELE           všetko naraz do laboratória, ostré vydanie tieto kľúče odmietne

RELE je súbor {"centrala": "https://…", "rele": [{"adresa": "https://…", "prevadzkuje": "redimo" alebo "zmluva"}, …]}.
Hlavný kľúč číta len openssl a heslo si vypýta sám. Program žiadny súkromný kľúč nevypíše do terminálu, bez hesla ho nezapíše do
súboru a žiadny súbor neprepíše. Čo má ísť rúrou, presmerované do súboru odmietne.

Návratový kód: 0 úspech, 1 chyba, 2 chybné použitie.
"""

import argparse
import contextlib
import json
import os
import secrets
import socket
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jadro"))
from siet import preukaz as pr
from siet import zapis
from siet.zapis import ChybaSiete, proto

KLUCE = ("pracovny", *pr.TRI_KLUCE)
NA_STROJI = ("pracovny", "podpisovy", "sietovy")            # kľúče, ktoré centrála potrebuje pri každom štarte
CERTIFIKATY = {"uzly.key": "uzly.crt", "vnutorny.key": "vnutorny.crt"}
NAJKRATSIE_HESLO, OPAKOVANI = 12, 1_000_000
_SEMIENKO = bytes.fromhex("302e020100300506032b657004220420")           # hlavička PKCS#8 pred 32 bajtmi kľúča Ed25519


def _openssl(*argumenty, vstup: bytes | None = None, heslo: bytes | None = None, volba: str = "-passin", mlcky=False) -> bytes:
    """Bez `heslo` sa naň openssl pýta priamo v termináli, preto sa zachytí len výstup. Inak ho dostane rúrou, v argumentoch by ho
    videl každý proces stroja."""
    zavri, rury = contextlib.ExitStack(), {}
    with zavri:
        if heslo is not None:
            r, w = os.pipe()
            zavri.callback(os.close, r)
            os.write(w, heslo + b"\n")
            os.close(w)
            argumenty, rury = (*argumenty, volba, f"fd:{r}"), {"pass_fds": (r,)}
        try:
            v = subprocess.run(["openssl", *map(str, argumenty)], stdout=subprocess.PIPE, input=vstup,
                               stderr=subprocess.DEVNULL if mlcky else None, **rury)
        except OSError:
            raise ChybaSiete("openssl", "Program openssl sa nedá spustiť.") from None
    if v.returncode:
        raise ChybaSiete("openssl", f"Príkaz openssl {argumenty[0]} zlyhal. Skontrolujte súbor a heslo.")
    return v.stdout


def precitaj_heslo(kde) -> bytes | None:
    """Prvý riadok súboru alebo rúry, bez značky UTF-8 z Windows. Prázdne príde, keď človek okienko na heslo zavrel."""
    if kde is None:
        return None
    try:
        with open(kde, "rb") as f:
            heslo = f.read(1000).removeprefix(b"\xef\xbb\xbf").split(b"\n")[0].rstrip(b"\r")
    except OSError:
        raise ChybaSiete("heslo", "Heslo sa nedá prečítať.") from None
    if len(heslo.decode("utf-8", "replace")) < NAJKRATSIE_HESLO:
        raise ChybaSiete("heslo", f"Heslo má mať aspoň {NAJKRATSIE_HESLO} znakov.")
    return heslo


class HlavnyKluc:
    """Kľúč v súbore, alebo jeho PEM len v pamäti. Podpisuje ním openssl. Tvar je ako proto.ParKlucov."""

    def __init__(self, cesta, pem: bytes | None = None, heslo: bytes | None = None):
        self._cesta, self._pem, self._heslo, self.privatny = "/dev/stdin" if pem else cesta, pem, heslo, self
        verejny = _openssl("pkey", "-in", self._cesta, "-pubout", "-outform", "DER", vstup=pem, heslo=heslo)[-32:]
        self.jwk = {"kty": "OKP", "crv": "Ed25519", "x": proto.b64url(verejny)}
        self.kid = proto.kid(self.jwk)

    def sign(self, bajty: bytes) -> bytes:
        with tempfile.TemporaryDirectory() as p:
            sprava = Path(p, "sprava")
            sprava.write_bytes(bajty)
            return _openssl("pkeyutl", "-sign", "-rawin", "-inkey", self._cesta, "-in", sprava, vstup=self._pem,
                            heslo=self._heslo)


def ma_siet() -> bool:
    """Vie sa počítač dostať mimo seba? Spojenie UDP nič neodošle, len sa systému opýta na cestu."""
    for rodina, adresa in ((socket.AF_INET, "192.0.2.1"), (socket.AF_INET6, "2001:db8::1")):
        with contextlib.suppress(OSError), socket.socket(rodina, socket.SOCK_DGRAM) as s:
            s.connect((adresa, 9))
            return True
    return False


def _bez_siete():
    if ma_siet():
        raise ChybaSiete("siet", "Počítač je pripojený do siete. Hlavný kľúč smie byť len na počítači, ktorý v nej nikdy nebude.")


def _zapis(cesta, text: str, prava=0o600):
    try:
        fd = os.open(cesta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, prava)
    except FileExistsError:
        raise ChybaSiete("subor", f"Súbor {cesta} už existuje, neprepíše sa.") from None
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _json(cesta):
    try:
        return json.loads(Path(cesta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ChybaSiete("subor", f"Súbor {cesta} sa nedá prečítať ako JSON.") from None


def _len_do_rury(von, skuska=False):
    """Presmerované do súboru by tajomstvo ostalo na disku, v termináli na obrazovke. Pri `skuska` smie aj do /dev/null."""
    s = os.fstat(von.fileno())
    if not (stat.S_ISFIFO(s.st_mode) or stat.S_ISSOCK(s.st_mode) or skuska and os.path.samestat(s, os.stat(os.devnull))):
        raise ChybaSiete("vystup", "Kľúč ide len rúrou rovno do trezora, nikdy do súboru ani na obrazovku.")


def _uloz_json(cesta, x):
    _zapis(cesta, json.dumps(x, indent=2, ensure_ascii=False) + "\n", 0o644)


def odtlacok(ziadost: dict) -> str:
    """Čo človek prečíta na jednom počítači a opíše na druhom."""
    return " ".join(proto.odtlacok(ziadost)[i:i + 4] for i in range(0, 24, 4))


# --- počítač bez siete -----------------------------------------------------------------------------------------------


def novy_hlavny(heslo: bytes | None, chraneny: bool = True) -> tuple:
    """(PEM, verejná časť). Bez hesla je kľúč len v pamäti tohto programu a openssl."""
    _bez_siete()
    pem = _openssl("genpkey", "-algorithm", "ed25519")
    x = HlavnyKluc(None, pem).jwk["x"]
    if chraneny:            # openssl by pri genpkey heslo spracoval len dvetisíckrát, slabšie by sa dalo uhádnuť
        pem = _openssl("pkcs8", "-topk8", "-v2", "aes-256-cbc", "-v2prf", "hmacWithSHA256", "-iter", OPAKOVANI, vstup=pem,
                       heslo=heslo, volba="-passout")
    return pem, x


def hlavny(cesta, heslo=None) -> str:
    if Path(cesta).exists():
        raise ChybaSiete("subor", f"Súbor {cesta} už existuje, neprepíše sa.")
    pem, x = novy_hlavny(heslo)
    _zapis(cesta, pem.decode("ascii"))
    return x


def hlavny_do_rury(von, heslo=None, chraneny=True) -> str:
    """Pre trezor."""
    _len_do_rury(von)
    pem, x = novy_hlavny(heslo, chraneny)
    von.buffer.write(pem)
    von.buffer.flush()
    return x


def kluc_z_rury(dnu, chraneny=True) -> bytes:
    pem = b"" if dnu.isatty() else dnu.buffer.read(10_000)
    if not pem.startswith(b"-----BEGIN " + b"ENCRYPTED " * chraneny + b"PRIVATE" + b" KEY-----"):
        raise ChybaSiete("vstup", f"Na vstupe má byť hlavný kľúč {'chránený heslom' if chraneny else 'bez hesla'}, rúrou priamo "
                         "z trezora.")
    return pem


def zasifruj(kluc: bytes, heslo: bytes, naspat=False) -> bytes:
    """Obnovovací kľúč centrály na uloženie. Zlé heslo openssl väčšinou spozná sám, tvar kľúča to potvrdí."""
    if not naspat and not zapis.KLUC(kluc.decode("ascii", "replace").strip()):
        raise ChybaSiete("vstup", "Na vstupe nie je kľúč centrály.")
    von = _openssl("enc", *(["-d"] if naspat else []), "-aes-256-cbc", "-pbkdf2", "-iter", OPAKOVANI, "-salt", "-a", vstup=kluc,
                   heslo=heslo, volba="-pass", mlcky=naspat)
    if naspat and not zapis.KLUC(von.decode("ascii", "replace").strip()):
        raise ChybaSiete("heslo", "Heslo nesedí, alebo to nie je uložený kľúč centrály.")
    return von


def verejny_zo_semienka(kluc: bytes) -> str:
    """Podľa neho človek spozná, že uložený kľúč je naozaj ten zo žiadosti. Stačí na to openssl."""
    der = _SEMIENKO + zapis.z_b64url(kluc.decode("ascii").strip())
    return proto.b64url(_openssl("pkey", "-inform", "DER", "-pubout", "-outform", "DER", vstup=der)[-32:])


def poverenie(cesta, ziadost, opisany, seria, od, uzol=None, zneuzity=False, pem=None, heslo=None) -> dict:
    """{hlavny, poverenie}. Žiadosť prišla na prenosnom disku, preto človek opíše jej odtlačok z obrazovky centrály."""
    _bez_siete()
    x = _json(ziadost)
    if odtlacok(x).replace(" ", "") != opisany.replace(" ", "").lower():
        raise ChybaSiete("odtlacok", f"Odtlačok tejto žiadosti je {odtlacok(x)}. Ak centrála ukázala iný, niekto ju cestou "
                         "zmenil.")
    kluc = HlavnyKluc(cesta, pem, heslo)
    p = pr.poverenie(kluc, uzol=uzol or x["uzol"], pracovny=x["pracovny"], seria=seria, od_uzavierky=od,
                     stare_plati=not zneuzity)
    pr._over_tvar(pr._TVAR_POVERENIA, p, "poverenie")
    return {"hlavny": kluc.jwk["x"], "poverenie": p}


# --- stroj centrály --------------------------------------------------------------------------------------------------


def _par(priecinok, meno):
    from siet import sluzba_siet as sl
    try:
        return sl.par_zo_semienka(Path(priecinok, meno).read_text(encoding="ascii"))
    except OSError:
        raise ChybaSiete("subor", f"V priečinku {priecinok} chýba kľúč {meno}.") from None


def ziadost(priecinok, uzol=None) -> dict:
    """Služby čakajú kľúče v tomto tvare. Obnovovací nepotrebuje žiadna z nich, patrí k hlavnému mimo stroja."""
    Path(priecinok).mkdir(mode=0o700, parents=True, exist_ok=True)
    for meno in ("pracovny",) if uzol else KLUCE:
        _zapis(Path(priecinok, meno), proto.b64url(secrets.token_bytes(32)) + "\n")
    x = {"uzol": uzol or pr.novy_kod_uzla(), "pracovny": _par(priecinok, "pracovny").jwk["x"]}
    if not uzol:
        x["vyzva"] = proto.b64url(secrets.token_bytes(16))
        x["ziadost"] = pr.ziadost({k: _par(priecinok, k) for k in pr.TRI_KLUCE}, x["vyzva"])
    _uloz_json(Path(priecinok, "ziadost.json"), x)
    return x


def co_chyba(priecinok, nastavenia) -> list:
    """Vety o kľúčoch, ktoré ešte nie sú celé alebo nepatria k tomu, čo je v nastaveniach."""
    von, p, n, verejne = [], Path(priecinok), Path(nastavenia), {}
    for meno in NA_STROJI:
        try:
            verejne[meno] = verejny_zo_semienka((p / meno).read_bytes()) if zapis.KLUC(_text(p / meno)) else None
        except ChybaSiete:
            verejne[meno] = None
        if verejne[meno] is None:
            von.append(f"{meno}: chýba alebo nie je celý")
    if not von and (n / "siet.json").is_file():
        try:
            x = _json(n / "siet.json")
            patri = {"pracovny": x["poverenia"][-1]["pracovny"],
                     **{k: x["preukaz_centraly"][k] for k in ("podpisovy", "sietovy")}}
        except (ChybaSiete, KeyError, IndexError, TypeError):
            von.append("siet.json: nedá sa prečítať")
        else:
            von += [f"{meno}: patrí inej sieti, než je v siet.json" for meno in NA_STROJI if verejne[meno] != patri[meno]]
    for kluc, certifikat in CERTIFIKATY.items():
        try:
            dvojica = (_openssl("pkey", "-in", p / kluc, "-pubout", mlcky=True, vstup=b""),
                       _openssl("x509", "-in", n / certifikat, "-noout", "-pubkey", mlcky=True, vstup=b""))
        except ChybaSiete:
            von.append(f"{kluc}: chýba, nie je celý, alebo k nemu nie je {certifikat}")
        else:
            von += [f"{kluc}: nepatrí k {certifikat}"] * (dvojica[0] != dvojica[1])
    return von


def _text(cesta) -> str:
    try:
        return Path(cesta).read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def pockaj(priecinok, nastavenia, spi=time.sleep) -> None:
    """Kľúče prinesie trezor, keď bude môcť. Centrála bez nich nezačne a nikdy to nevzdá."""
    videne = None
    while (chyba := co_chyba(priecinok, nastavenia)):
        if chyba != videne:
            print("Centrála čaká na kľúče:", "; ".join(chyba), flush=True)
            videne = chyba
        spi(2)


def siet(priecinok, poverene: dict, hlavny: str, rele: dict) -> dict:
    """Obsah instalacia/siet.json: verejné kľúče centrály, jej preukaz a podpísaný zoznam relé. Poverenie prišlo v súbore, preto
    človek opíše `hlavny` z obrazovky, na ktorej kľúč vznikol. Domy by inak za centrálu prijali toho, kto súbor cestou vymenil."""
    from siet import centrala as ce
    from siet import sluzba_siet as sl
    from siet import spojenie as sp
    if poverene["hlavny"] != hlavny:
        raise ChybaSiete("hlavny", "Poverenie podpísal iný hlavný kľúč, než ste opísali. Nepoužije sa: je z iného pokusu, "
                         "alebo ho niekto cestou vymenil.")
    pr.over_poverenie(poverene["poverenie"], hlavny)
    ce.over_rele(None, rele["rele"])
    x, p, pracovny = _json(Path(priecinok, "ziadost.json")), poverene["poverenie"], _par(priecinok, "pracovny")
    dnes = datetime.now(timezone.utc).date().isoformat()
    preukaz = pr.podpis(pr.vydaj(x["ziadost"], uzol=p["uzol"], seria=1, od_uzavierky=p["od_uzavierky"],
                                 plati_do=pr.posun_mesiace(dnes, ce.PLATNOST_MESIACOV)), pracovny)
    return sl.over_vydanie({"hlavny": hlavny, "poverenia": [p], "preukaz_centraly": preukaz,
                            "zoznam": sp.zoznam_rele(pracovny, seria=1, centrala=rele["centrala"], rele=rele["rele"])})


def skusobne(priecinok, rele: dict) -> dict:
    """Skúšobná centrála: jej kód je v poverení, ktoré podpísal hlavný kľúč, preto sa z nej ostrá urobiť nedá."""
    x = ziadost(priecinok)
    _zapis(Path(priecinok, "hlavny"), proto.b64url(secrets.token_bytes(32)) + "\n")
    kluc = _par(priecinok, "hlavny")
    p = pr.poverenie(kluc, uzol=pr.SKUSOBNY_UZOL, pracovny=x["pracovny"], seria=1, od_uzavierky=0)
    return siet(priecinok, {"hlavny": kluc.jwk["x"], "poverenie": p}, kluc.jwk["x"], rele)


# --- príkazy ---------------------------------------------------------------------------------------------------------


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="centrala_kluce.py", description="Kľúče centrály siete domácností.")
    prikazy = p.add_subparsers(dest="prikaz", required=True, metavar="PRIKAZ")
    for meno, polohove in (("hlavny", "SUBOR"), ("poverenie", "SUBOR ZIADOST ODTLACOK VYSTUP"), ("ziadost", "PRIECINOK"),
                           ("siet", "PRIECINOK POVERENIE HLAVNY RELE VYSTUP"), ("skusobne", "PRIECINOK RELE"), ("zasifruj", ""),
                           ("odsifruj", ""), ("over", "PRIECINOK NASTAVENIA"), ("pockaj", "PRIECINOK NASTAVENIA")):
        q = prikazy.add_parser(meno)
        for x in polohove.split():
            q.add_argument(x.lower(), metavar=x)
        if meno in ("poverenie", "ziadost"):
            q.add_argument("--uzol", metavar="KOD")
        if meno in ("hlavny", "poverenie", "zasifruj", "odsifruj"):
            q.add_argument("--heslo", metavar="KDE", required=meno.endswith("sifruj"))
        if meno in ("hlavny", "poverenie"):
            q.add_argument("--bez-hesla", action="store_true")
        if meno == "poverenie":
            q.add_argument("--seria", type=int, required=True)
            q.add_argument("--od", type=int, required=True)
            q.add_argument("--zneuzity", action="store_true")
    a = p.parse_args(argv)
    if getattr(a, "uzol", None) and not zapis.UZOL(a.uzol):
        p.error("kód uzla nemá správny tvar")
    if a.prikaz == "siet" and not zapis.KLUC(a.hlavny):
        p.error("HLAVNY je verejný hlavný kľúč, 43 znakov, ktoré vypísal príkaz hlavny")
    rurou, bez_hesla = getattr(a, "subor", "") == "-", getattr(a, "bez_hesla", False)
    if rurou and bez_hesla == bool(a.heslo) or bez_hesla and not rurou:
        p.error("rúrou ide kľúč buď s --heslo KDE, alebo výslovne s --bez-hesla; do súboru bez hesla nikdy")
    try:
        heslo = precitaj_heslo(getattr(a, "heslo", None))
        if a.prikaz == "hlavny":
            x = hlavny_do_rury(sys.stdout, heslo, not bez_hesla) if rurou else hlavny(a.subor, heslo)
            print(f"Verejný hlavný kľúč: {x}", file=sys.stderr if rurou else sys.stdout)
        elif a.prikaz == "poverenie":
            pem = kluc_z_rury(sys.stdin, not bez_hesla) if rurou else None
            x = poverenie(a.subor, a.ziadost, a.odtlacok, a.seria, a.od, a.uzol, a.zneuzity, pem, heslo)
            _uloz_json(a.vystup, x)
            print(f"Poverenie je v {a.vystup}. Prineste ho na stroj centrály a z tejto obrazovky k nemu opíšte verejný hlavný "
                  f"kľúč:\n{x['hlavny']}")
        elif a.prikaz == "ziadost":
            print(f"Žiadosť je v {Path(a.priecinok, 'ziadost.json')}. Jej odtlačok: {odtlacok(ziadost(a.priecinok, a.uzol))}")
        elif a.prikaz in ("zasifruj", "odsifruj"):
            if a.prikaz == "odsifruj":
                _len_do_rury(sys.stdout, skuska=True)
            dnu = sys.stdin.buffer.read(10_000)
            von = zasifruj(dnu, heslo, a.prikaz == "odsifruj")
            sys.stdout.buffer.write(von)
            sys.stdout.buffer.flush()
            print(f"Verejná časť: {verejny_zo_semienka(dnu if a.prikaz == 'zasifruj' else von)}", file=sys.stderr)
        elif a.prikaz == "over":
            chyba = co_chyba(a.priecinok, a.nastavenia)
            print("\n".join(chyba) or "Všetkých päť kľúčov je celých.", file=sys.stderr if chyba else sys.stdout)
            return int(bool(chyba))
        elif a.prikaz == "pockaj":
            pockaj(a.priecinok, a.nastavenia)
        elif a.prikaz == "siet":
            _uloz_json(a.vystup, siet(a.priecinok, _json(a.poverenie), a.hlavny, _json(a.rele)))
            print(f"Údaje siete sú v {a.vystup}. Patria do vydania ako instalacia/siet.json a na stroj centrály.")
        else:
            _uloz_json(Path(a.priecinok, "siet.json"), skusobne(a.priecinok, _json(a.rele)))
            print(f"Skúšobná centrála je v {a.priecinok}. Patrí len do laboratória.")
    except (ChybaSiete, OSError, KeyError, TypeError) as e:
        text = e if isinstance(e, ChybaSiete) else f"vstupný súbor alebo priečinok nie je v poriadku ({type(e).__name__})"
        print(f"chyba: {text}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
