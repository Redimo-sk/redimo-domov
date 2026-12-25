#!/usr/bin/env python3
"""Inštalácia podpory Redimo Domov na vlastný stroj s čistým Debianom 13 (docs/PODPORA.md). V domácnosti sa nikdy nespúšťa.

Použitie, okrem príkazu novy-kluc vždy ako správca:
  instaluj.py nainstaluj        pripraví účty, sklad, kópiu a službu a spustí ju; dá sa zopakovať, čo je hotové, nemení
      --bez-kopie               druhý stroj zatiaľ nie je; zruší sa to samo, keď je disk pripojený
  instaluj.py over              len prečíta stav: 0 = v poriadku, 1 = treba opraviť, 3 = čaká sa už len na človeka alebo spojenie
  instaluj.py kluce             verejné časti kľúčov, ktoré na stroj priniesol správca
  instaluj.py novy-kluc <podpis alebo prihlasenie> | <príkaz trezora>
                                nový kľúč rovno do trezora, na obrazovku len jeho verejná časť; nikdy nie na stroji podpory
  instaluj.py odober            zastaví a odoberie službu; správy, účty a kópia ostanú

Kľúče drží trezor a do pamäte stroja ich po každom štarte prinesie správca (docs/PODPORA.md). Inštalácia ich len overí. Na disk
sa súkromný kľúč nedostane nikdy, prežil by reštart a odniesla by ho záloha.
Návratové kódy ostatných príkazov: 0 = hotovo, 1 = chyba, 2 = chybné použitie, 3 = ďalej musí niečo urobiť človek.
"""

from __future__ import annotations

import argparse
import contextlib
import http.client
import importlib
import json
import os
import pwd
import re
import stat
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "podpora"), str(REPO / "jadro" / "kardea" / "bin")]
import kardea_kanal_protokol as proto
import podpora as pp
from rd.kroky import CLOVEK, INTERNET, Zistenie
from rd.stroj import ChybaPrikazu, Lokalny

KDE = "/opt/redimo-podpora"
PROGRAM = f"{KDE}/podpora/podpora.py"
UCET, AGENT = "redimo-podpora", "agent-podpory"
SKLAD, KOPIA, ZNACKA = "/var/lib/redimo-podpora", "/mnt/redimo-podpora-kopia", "toto-je-kopia-podpory"
ETC, KLUCE, STAV, BEZ_KOPIE = "/etc/redimo-podpora", str(pp.KLUCE), str(pp.STAV), str(pp.BEZ_KOPIE)
JEDNOTKA = "redimo-podpora.service"
JEDNOTKA_NA_STROJI = f"/etc/systemd/system/{JEDNOTKA}"
SUDOERS, PRIKAZ = "/etc/sudoers.d/redimo-podpora", "/usr/local/sbin/redimo-podpora"
KLUCE_VYDANIA = REPO / "instalacia" / "kanal_kluce_redima.json"
BALIKY = ("python3-cryptography", "sudo", "nano")
AKO_SLUZBA = ["runuser", "-u", UCET, "--", "/usr/bin/python3", "-I", "-B", PROGRAM]
VEK_KOPIE_S = 2 * 3600             # služba ju robí každú hodinu
# meno súboru bez .pem -> (algoritmus, nový pár)
DRUHY = {"podpis": ("EdDSA", proto.novy_par_podpisovy), "prihlasenie": ("ES256", proto.novy_par_prihlasovaci)}
ZNOVA = "Spustite znova instaluj.py nainstaluj."
PRIPOJ = (f"Pripojte do {KOPIA} prázdny disk z iného stroja (tak, aby sa pripojil aj po reštarte) a spustite "
          "instaluj.py nainstaluj. Ak zatiaľ žiadny nie je, pridajte --bez-kopie.")
DO_VYDANIA = ("Výstup príkazu instaluj.py kluce pošlite tomu, kto robí vydanie. Kľúč podpis patrí na prvé miesto v "
              f"instalacia/{KLUCE_VYDANIA.name}.")
PRINES = (f"Správca ich má z trezora zapísať do {KLUCE} ako podpis.pem a prihlasenie.pem, vlastník {UCET}, práva 600. Služba si "
          "ich všimne sama.")

TEXT_SUDOERS = f"""# Spravuje podpora/instaluj.py. Agent smie len vziať otázku a vrátiť návrh, schváliť ani odoslať nevie nič.
{AGENT} ALL=({UCET}) NOPASSWD: /usr/bin/python3 -I {PROGRAM} dalsia, /usr/bin/python3 -I {PROGRAM} navrh
"""
TEXT_PRIKAZU = f"""#!/bin/sh
# Spravuje podpora/instaluj.py. Príkazy človeka bežia pod účtom služby, inak by jej súbory patrili správcovi.
exec {' '.join(AKO_SLUZBA)} "$@"
"""


class Chyba(Exception):
    """Inštalácia nemôže pokračovať; správa hovorí, čo sa stalo a čo urobiť."""


def verejny(par, alg) -> dict:
    return {**par.jwk, "kid": par.kid, "use": "sig", "alg": alg}


def _pem(par) -> bytes:
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
    return par.privatny.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())


def novy_kluc(meno) -> int:
    """Súkromná časť ide jedine rúrou do príkazu trezora. Súbor by ostal na disku a obrazovka v histórii terminálu."""
    if not stat.S_ISFIFO(os.fstat(1).st_mode):
        raise Chyba("Súkromný kľúč nepatrí na disk ani na obrazovku. Pošlite ho rovno do trezora: "
                    f"instaluj.py novy-kluc {meno} | <príkaz, ktorý ho doň vloží>")
    alg, novy = DRUHY[meno]
    par = novy()
    try:
        os.write(1, _pem(par))
    except BrokenPipeError:
        raise Chyba("Príkaz trezora kľúč neprijal. Skúste to znova, vznikne nový.") from None
    print(json.dumps({meno: verejny(par, alg)}, indent=2), file=sys.stderr)
    print("Súkromná časť odišla do príkazu za zvislou čiarou. Overte, že je v trezore, inam ju neukladajte.", file=sys.stderr)
    return 0


class Instalacia:
    """`koren` je pred každou cestou, na stroji prázdny. Príkazy idú cez `s`, súbory cez Python."""

    def __init__(self, s=None, koren="", hlas=print):
        self.s, self.koren, self.hlas = s or Lokalny("podpora"), str(koren), hlas

    def c(self, cesta) -> Path:
        return Path(self.koren + str(cesta))

    def _text(self, cesta):
        try:
            return self.c(cesta).read_text(encoding="utf-8")
        except OSError:
            return None

    def _ide(self, *prikaz) -> bool:
        return self.s.spusti(list(prikaz), over=False).kod == 0

    # --- príprava ---

    def over_stroj(self):
        """Čo musí platiť skôr, než sa niečo zmení."""
        udaje = dict(re.findall(r'(?m)^(ID|VERSION_ID)="?([\w.]+)"?$', self._text("/etc/os-release") or ""))
        if udaje != {"ID": "debian", "VERSION_ID": "13"}:
            raise Chyba("Podpora patrí na vlastný stroj s Debianom 13, toto je iný systém. Nič sa nezmenilo.")
        if self._text("/etc/kardea/kanal.json") is not None:
            raise Chyba("Toto je stroj domácnosti, podpora patrí na vlastný. Nič sa nezmenilo.")
        zle = self.cudzie_subory()
        if zle:
            raise Chyba(f"{zle} Nič sa nezmenilo.")

    def na_stroji_podpory(self) -> bool:
        return self.uid(UCET) is not None or REPO == self.c(KDE).resolve()

    def cudzie_subory(self) -> str:
        """Program beží s kľúčmi podpory, meniť ho preto smie len správca. Vráti, čo je zle, alebo nič."""
        koren = self.c(KDE)
        if koren.resolve() != REPO:
            return f"Repozitár má byť v {KDE} a inštaláciu treba spustiť odtiaľ."
        for cesta in (koren.resolve(), *koren.resolve().rglob("*")):
            st = cesta.lstat()
            if st.st_uid != self.uid("root") or not cesta.is_symlink() and st.st_mode & 0o022:
                return (f"Súbory v {KDE} smie meniť aj niekto iný než správca. Spustite chown -R root:root {KDE} a "
                        f"chmod -R go-w {KDE}.")
        return ""

    def uid(self, meno):
        try:
            return pwd.getpwnam(meno).pw_uid
        except KeyError:
            return None

    def _baliky(self):
        chybaju = [b for b in BALIKY if not self._balik(b)]
        if chybaju:
            apt = ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get"]
            self.s.spusti([*apt, "update"], cas=300)
            self.s.spusti([*apt, "install", "-y", "--no-install-recommends", *chybaju], cas=900)
            importlib.invalidate_caches()  # cryptography pribudla až teraz, kľúče ju potrebujú

    def _balik(self, meno) -> bool:
        return self.s.spusti(["dpkg-query", "-W", "-f", "${Status}", meno], over=False).text == "install ok installed"

    def _ucty(self):
        """Služba sa nedá prihlásiť a nič nevlastní okrem skladu. Agent má vlastný účet bez hesla."""
        if self.uid(UCET) is None:
            self.s.spusti(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", "/nonexistent",
                           "--shell", "/usr/sbin/nologin", UCET])
        if self.uid(AGENT) is None:
            self.s.spusti(["useradd", "--create-home", "--user-group", "--shell", "/bin/bash", AGENT])

    def _priecinky(self):
        for cesta, kto, prava in ((ETC, "root", "755"), (SKLAD, UCET, "700")):
            self.s.spusti(["install", "-d", "-o", kto, "-g", kto, "-m", prava, str(self.c(cesta))])

    def kluce(self) -> dict:
        """{meno: verejný JWK} kľúčov, ktoré sem priniesol správca. Chyba nikdy nenesie obsah súboru."""
        try:
            pary = pp.nacitaj_kluce(self.c(KLUCE))
        except pp.kk.ChybaKanala as e:
            raise Chyba(e.rada) from None
        return {meno: verejny(par, alg) for (meno, (alg, _)), par in zip(DRUHY.items(), pary)}

    def _sklad(self):
        """Databázu založí samotný program pod účtom služby, aby jej súbory patrili."""
        if not self.c(f"{SKLAD}/brana.db").exists():
            self.s.spusti([*AKO_SLUZBA, "stav"], over=False)  # kód hovorí o spojení, to ešte nie je
            if not self.c(f"{SKLAD}/brana.db").exists():
                raise Chyba(f"Sklad v {SKLAD} sa nepodarilo založiť. Pozrite, či je na disku miesto a či súbory v {KDE} smie "
                            "čítať každý (chmod -R a+rX), a skúste to znova.")

    # --- kópia na druhom stroji ---

    def _pripojena(self) -> bool:
        return os.path.ismount(self.c(KOPIA))

    def _disk_kopie(self, bez_kopie=False) -> bool:
        """Označí prázdny pripojený disk. Kým pripojený nie je alebo je na ňom niečo cudzie, nič doň nezapíše. Vráti, či sa
        služba smie spustiť: s kópiou, alebo keď správca povedal, že zatiaľ bude bez nej."""
        kopia = self.c(KOPIA)
        if not self._pripojena():          # aj prázdny priečinok patrí službe, inak by nevidela, že v ňom disk nie je
            self.s.spusti(["install", "-d", "-o", UCET, "-g", UCET, "-m", "700", str(kopia)])
            if bez_kopie:
                self.c(BEZ_KOPIE).touch()
            return self.c(BEZ_KOPIE).exists()
        if not (kopia / ZNACKA).is_file():
            if [p.name for p in kopia.iterdir() if p.name != "lost+found"]:
                raise Chyba(f"Na disku v {KOPIA} už niečo je a nie je to kópia podpory. Pripojte prázdny disk.")
            (kopia / ZNACKA).touch()
        if not self._vlastni(KOPIA, UCET, 0o700):  # sieťový disk to správcovi nemusí dovoliť, vtedy ho pripraví jeho stroj
            self.s.spusti(["chown", f"{UCET}:{UCET}", str(kopia)])
            self.s.spusti(["chmod", "700", str(kopia)])
        self.c(BEZ_KOPIE).unlink(missing_ok=True)
        return True

    # --- služba ---

    def _subory(self) -> dict:
        """cesta -> (obsah, práva)"""
        return {JEDNOTKA_NA_STROJI: ((REPO / "podpora" / JEDNOTKA).read_text(encoding="utf-8"), 0o644),
                PRIKAZ: (TEXT_PRIKAZU, 0o755), SUDOERS: (TEXT_SUDOERS, 0o440)}

    def _zapis(self, cesta) -> bool:
        obsah, prava = self._subory()[cesta]
        if self._text(cesta) == obsah and self.c(cesta).stat().st_mode & 0o7777 == prava:
            return False
        if cesta == SUDOERS and self.s.spusti(["visudo", "-cf", "-"], vstup=obsah, over=False).kod:
            raise Chyba("Pravidlo pre sudo tento systém neprijal, nezapísalo sa. Nahláste to správcovi repozitára.")
        self.s.zapis(str(self.c(cesta)), obsah, prava=prava)
        return True

    def nainstaluj(self, bez_kopie=False) -> int:
        self.over_stroj()
        self._baliky()
        self._ucty()
        self._priecinky()
        self._sklad()
        self._zapis(PRIKAZ)
        self._zapis(SUDOERS)
        if self._zapis(JEDNOTKA_NA_STROJI):
            self.s.spusti(["systemctl", "daemon-reload"])
        if self._disk_kopie(bez_kopie):
            self.s.spusti(["systemctl", "enable", JEDNOTKA])
            self.s.spusti(["systemctl", "restart", JEDNOTKA])  # vždy, program mohol prísť v novej verzii
            for _ in range(45):  # prvú kópiu spraví služba hneď, účet pri kľúčoch opraví správca do minúty
                if self.c(STAV).exists() and all(x.ok for x in (*self._over_kopiu(), *self._over_kluce())):
                    break
                time.sleep(2)
        return self.povedz(self.over())

    def odober(self) -> int:
        """Údaje nemaže, o nich rozhodne človek."""
        if self.c(JEDNOTKA_NA_STROJI).exists():
            self.s.spusti(["systemctl", "disable", "--now", JEDNOTKA])
        for cesta in self._subory():
            self.c(cesta).unlink(missing_ok=True)
        self.s.spusti(["systemctl", "daemon-reload"])
        self.hlas("Služba je zastavená a odobraná, agent sa k otázkam už nedostane.\n"
                  f"Ostali správy domácností ({SKLAD}), ich kópia ({KOPIA}) a účty {UCET} a {AGENT}.\n"
                  f"Správca má prestať nosiť kľúče do {KLUCE}. Ak podporu už nikdy nebude treba, dajte ich zneplatniť v "
                  "Redimo ID a zvyšok zmažte ručne.")
        return 0

    # --- kontrola ---

    def _vlastni(self, cesta, kto, prava) -> bool:
        try:
            st = self.c(cesta).lstat()
        except OSError:
            return False
        return st.st_uid == self.uid(kto) and st.st_mode & 0o7777 == prava

    def over(self) -> list:
        """Len číta. Prvá časť je inštalácia, ktorú opraví jej zopakovanie, ostatné čaká na človeka alebo na Redimo ID."""
        zle = self.cudzie_subory()
        z = [Zistenie(not zle, "Program smie meniť len správca." if not zle else "Program nie je chránený.", zle)]
        chybaju = [b for b in BALIKY if not self._balik(b)]
        z.append(Zistenie(not chybaju, "Balíky sú nainštalované." if not chybaju else
                          f"Chýbajú balíky: {', '.join(chybaju)}.", ZNOVA))
        if chybaju:
            return z                       # kľúče sa bez nich prečítať nedajú
        prava = self._vlastni(ETC, "root", 0o755) and self._vlastni(SKLAD, UCET, 0o700)
        z.append(Zistenie(prava, "Správy domácností vidí len služba." if prava else
                          f"Účty alebo práva k {ETC} a {SKLAD} nesedia.", ZNOVA))
        ine = [c for c, (obsah, _) in self._subory().items() if self._text(c) != obsah]
        z.append(Zistenie(not ine, "Služba a príkazy sú z tejto verzie." if not ine else f"Líšia sa: {', '.join(ine)}.", ZNOVA))
        kluce, kopia = self._over_kluce(), self._over_kopiu()
        if kopia[0].caka:                  # bez rozhodnutia o kópii sa služba nespúšťa
            return z + kluce + kopia
        return z + kluce + kopia + self._over_sluzbu(all(x.ok for x in kluce))

    def _over_kluce(self) -> list:
        """Bez nich služba beží a čaká. Doplniť ich vie len správca, inštalácia sa ich nedotkne."""
        try:
            kid = self.kluce()["podpis"]["kid"]
        except Chyba as e:
            return [Zistenie(False, str(e), PRINES, CLOVEK)]
        subory = [(f"{KLUCE}/{meno}.pem", UCET, 0o600) for meno in DRUHY]
        if not all(self._vlastni(*x) for x in ((KLUCE, UCET, 0o700), *subory)):
            return [Zistenie(False, "Kľúče nepatria účtu služby alebo ich vidí aj niekto iný.", PRINES, CLOVEK)]
        vydane = pp.vo_vydani(kid, KLUCE_VYDANIA)
        return [Zistenie(vydane, "Kľúče sú na mieste a podpisový je vo vydaní." if vydane else
                         "Vydanie podpisový kľúč podpory nepozná, domácnosti by odpovedi neverili.", DO_VYDANIA, CLOVEK)]

    def _over_kopiu(self) -> list:
        kopia = self.c(KOPIA)
        if self._pripojena() and not (kopia / ZNACKA).is_file():
            return [Zistenie(False, "Disk pre kópiu je pripojený, ale ešte sa nepoužíva.", ZNOVA)]
        if not self._pripojena():
            if self.c(BEZ_KOPIE).exists():
                return [Zistenie(True, "Kópia na druhom stroji nie je, tak to rozhodol správca. Keď sa stroj stratí, vráti sa "
                                       "len to, čo je v jeho zálohe.", priznaj=True)]
            return [Zistenie(False, "Disk s kópiou nie je pripojený, bez neho služba nič neprijme.", PRIPOJ, CLOVEK)]
        stare = []
        for db in (self.c(f"{SKLAD}/brana.db"), *self.c(f"{SKLAD}/domy").glob("dom-*.db")):
            tam, vek = kopia / db.relative_to(self.c(SKLAD)), None
            with contextlib.suppress(OSError):
                vek = time.time() - tam.stat().st_mtime
            stare += [db.name] if vek is None or vek > VEK_KOPIE_S else []
        return [Zistenie(not stare, "Kópia na druhom stroji je čerstvá." if not stare else
                         f"Kópia chýba alebo je staršia než dve hodiny: {', '.join(sorted(stare))}.",
                         f"Služba ju robí každú hodinu, prvú do minúty po spustení. Pozrite journalctl -u {JEDNOTKA}.")]

    def _over_sluzbu(self, s_klucmi) -> list:
        ide = self._ide("systemctl", "is-active", JEDNOTKA) and self._ide("systemctl", "is-enabled", JEDNOTKA)
        if not ide:
            return [Zistenie(False, "Služba nebeží.", f"{ZNOVA} Ak to nepomôže, pozrite journalctl -u {JEDNOTKA}.")]
        if not s_klucmi:                   # čo jej chýba, povedalo už zistenie o kľúčoch
            return [Zistenie(True, "Služba beží.")]
        v = self.s.spusti([*AKO_SLUZBA, "stav"], over=False)
        if v.kod in (0, 3):
            return [Zistenie(True, "Služba beží a s Redimo ID sa spája.")]
        pozor = [r.removeprefix("POZOR ") for r in v.text.splitlines() if r.startswith("POZOR ")]
        spojenie = bool(pozor) and all(re.search("Redimo ID|výmazov", r) for r in pozor)
        if spojenie and (preco := self._nedostupne()):
            return [Zistenie(False, f"Služba beží, ale Redimo ID sa z tohto stroja nedá dosiahnuť: {preco}.",
                             "Stroj musí smieť von na DNS a na HTTPS adresy id.redimo.sk. Keď sa spojenie vráti, služba "
                             "pokračuje sama.", INTERNET)]
        return [Zistenie(False, f"Služba beží, ale hlási: {' '.join(pozor) or 'stav sa nedal prečítať.'}",
                         "Kým správca Redimo ID kľúče nezaregistruje, služba sa neprihlási; potom to do 5 minút skúsi sama. "
                         "Verejné časti vypíše instaluj.py kluce. Neskôr pozrite jeho portál." if spojenie else
                         f"Podrobnosti ukáže sudo redimo-podpora stav a journalctl -u {JEDNOTKA}.",
                         CLOVEK if spojenie else "")]

    def _nedostupne(self) -> str:
        """Prečo sa Redimo ID nedá dosiahnuť, alebo nič. Prihlásenie na to netreba, sieť a kľúče sa tak dajú rozlíšiť."""
        try:
            with urllib.request.urlopen(pp.kk.ADRESA_API + "/health", timeout=pp.kk.CAS_SPOJENIA):
                return ""
        except (OSError, http.client.HTTPException) as e:
            return str(getattr(e, "reason", None) or type(e).__name__)

    def povedz(self, zistenia) -> int:
        for x in zistenia:
            self.hlas(f"{'OK   ' if x.ok else 'ČAKÁ ' if x.caka else 'CHYBA'} {x.co}" + ("" if x.ok else f"\n      {x.rada}"))
        zle = [x for x in zistenia if not x.ok]
        return 0 if not zle else 3 if all(x.caka for x in zle) else 1


def main(argv=None, instalacia=None) -> int:
    parser = argparse.ArgumentParser(prog="instaluj.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    pod = parser.add_subparsers(dest="prikaz", required=True, metavar="prikaz")
    pod.add_parser("nainstaluj").add_argument("--bez-kopie", action="store_true")
    for meno in ("over", "kluce", "odober"):
        pod.add_parser(meno)
    pod.add_parser("novy-kluc").add_argument("meno", choices=DRUHY)
    args = parser.parse_args(argv)
    i = instalacia or Instalacia()
    if instalacia is None and args.prikaz != "novy-kluc" and os.geteuid() != 0:
        print("chyba: spustite to ako správca, napríklad cez sudo.", file=sys.stderr)
        return 2
    try:
        if args.prikaz == "over":
            return i.povedz(i.over())
        if args.prikaz == "novy-kluc":
            if i.na_stroji_podpory():
                raise Chyba("Na stroji podpory kľúč vzniknúť nesmie. Vytvorte ho na inom počítači rovno do trezora.")
            return novy_kluc(args.meno)
        if args.prikaz == "kluce":
            print(json.dumps(i.kluce(), indent=2))
            return 0
        return i.nainstaluj(args.bez_kopie) if args.prikaz == "nainstaluj" else i.odober()
    except (Chyba, ChybaPrikazu, OSError) as e:
        print(f"chyba: {e if not isinstance(e, OSError) else f'{e.strerror}: {e.filename}'}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
