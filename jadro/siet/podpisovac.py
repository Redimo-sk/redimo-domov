#!/usr/bin/env python3
"""Podpisovač uzla: jediné miesto, ktoré pozná podpisový kľúč (docs/SIET.md).

Podpíše len zápis, ktorého presné znenie schválil človek. Uzávierky podpisuje bez schválenia každej
zvlášť, ale len do čísla, po ktoré to človek dovolil. Rovnako súhrny úseku, keď uzol vyjde do výboru. Na jedno číslo
zápisu, jedno hlasovanie a jedno číslo uzávierky podpíše jediné znenie: najprv si ho trvalo zapíše, až potom podpíše.
Že je jeho záznam zo staršej zálohy, sám nespozná. Služba siete ho preto po štarte počítača aj po obnove databázy požiada
o podpis, až keď sa o konci denníka dohodne s inými uzlami (`sluzba_siet.py`, `_zisti_koniec`).

Beží ako vlastný používateľ. Cez miestny soket s ním hovoria dvaja rôzni používatelia a rozozná ich
jadro systému, nie správa: služba siete smie len žiadať o podpis, schvaľovať smie len aplikácia
domácnosti. Kto ovládne službu siete, tak v mene domácnosti nič nezverejní.

Drží aj kľúče domu: človek bez prístupového kľúča potvrdí zmenu v aplikácii Home Assistant a kľúč domu za
neho podpíše práve tú výzvu (docs/CLENOVIA.md). Smie ich použiť len aplikácia domácnosti, nikdy služba siete.

  podpisovac.py --soket CESTA --uid-schvalenie KTO [--uid-siet KTO --stav CESTA --kluc CESTA] [--kluce-domu CESTA]

KTO je meno alebo číslo používateľa. Kľúč je 32 bajtov z trezora ako base64url alebo súbor PEM a tajomstvo kľúčov domu text
z trezora. Podáva ich systém (LoadCredential), nikdy nie sú v argumente. Bez podpisového kľúča uzla podpisuje len kľúčmi domu.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import json
import os
import socket
import sqlite3
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from siet import clenstvo, useky, zapis
from siet import preukaz as pr
from siet.zapis import ChybaSiete, proto

MAX_SPRAVA = 262144
CAS_SPOJENIA = 5

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schvalenia (
  druh TEXT NOT NULL, telo_sha256 TEXT NOT NULL, schvalene TEXT NOT NULL, pouzite TEXT,
  PRIMARY KEY (druh, telo_sha256));
CREATE TABLE IF NOT EXISTS uzavierky (jeden INTEGER PRIMARY KEY CHECK (jeden = 1), do_cisla INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS podpisane (kluc TEXT PRIMARY KEY, odtlacok TEXT NOT NULL, hlavicka TEXT NOT NULL);
"""


class Odmietnute(ChybaSiete):
    """Podpis sa nevydal. `podpisana` je zápis, ktorý je na tomto čísle už podpísaný."""

    def __init__(self, dovod, text, podpisana=None):
        super().__init__(dovod, text)
        self.podpisana = podpisana


class Podpisovac:
    def __init__(self, par: proto.ParKlucov, cesta_stavu):
        self._par = par
        os.close(os.open(cesta_stavu, os.O_CREAT | os.O_RDWR, 0o600))
        self._db = sqlite3.connect(cesta_stavu, isolation_level=None)
        self._db.execute("PRAGMA synchronous=EXTRA")  # záznam o podpise prežije aj výpadok prúdu
        self._db.executescript(_SCHEMA)

    @property
    def verejny(self) -> str:
        return self._par.jwk["x"]

    @contextlib.contextmanager
    def _transakcia(self):
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise

    def _jeden(self, sql, *args):
        return self._db.execute(sql, args).fetchone()

    # --- čo smie človek ---

    def schval(self, druh: str, telo) -> str:
        """Schválenie presného znenia na jeden zápis. Vráti odtlačok, ktorý sa smie podpísať."""
        self._over_telo(druh, telo)
        if druh == "uzavierka":
            raise Odmietnute("druh", "Uzávierky sa povoľujú číslom, po ktoré platí súhlas.")
        odtlacok = proto.odtlacok(telo)
        cas = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self._db.execute("INSERT OR IGNORE INTO schvalenia (druh, telo_sha256, schvalene) "
                         "VALUES (?,?,?)", (druh, odtlacok, cas))
        return odtlacok

    def dovol_uzavierky(self, do_cisla: int) -> None:
        """Súhlas s podpisovaním uzávierok po dané číslo, 0 ho odvolá."""
        if not zapis.OD_NULY(do_cisla):
            raise Odmietnute("tvar", "Uveďte číslo uzávierky, po ktoré súhlas platí.")
        self._db.execute("REPLACE INTO uzavierky (jeden, do_cisla) VALUES (1,?)", (do_cisla,))

    def podpis_ziadosti(self, ziadost) -> dict:
        """Dôkaz, že uzol tento kľúč má. Podpíše sa len žiadosť o preukaz, nie ľubovoľné bajty."""
        z = {**ziadost, "podpisovy": self.verejny} if isinstance(ziadost, dict) else None
        try:
            proto._skontroluj({k: t for k, t in pr._TVAR_ZIADOSTI.items() if k != "podpisy"}, z, "ziadost")
        except proto.ChybaProtokolu as e:
            raise Odmietnute("tvar", f"Žiadosť o preukaz nemá správny tvar: {e}.") from None
        return {"podpisovy": self.verejny, "sig": zapis.podpis(self._par, zapis.vstup("ziadost", z, ("podpisy",)))}

    # --- čo smie služba siete ---

    def podpis(self, hlavicka, telo) -> dict:
        """Vráti hlavičku aj s podpisom, alebo Odmietnute. Tú istú hlavičku podpíše aj znova."""
        self._over(hlavicka, telo)
        odtlacok = hashlib.sha256(zapis.vstup("siet", hlavicka)).hexdigest()
        with self._transakcia():
            for kluc in self._cisla(hlavicka, telo):
                r = self._jeden("SELECT odtlacok, hlavicka FROM podpisane WHERE kluc=?", kluc)
                if r is not None and r[0] != odtlacok:
                    raise Odmietnute("cislo", "Na tomto mieste je už podpísané iné znenie. Použite to, "
                                     "druhé sa nepodpíše.", self._podpisana(r[1]))
            self._over_schvalenie(hlavicka, odtlacok, telo)
            for kluc in self._cisla(hlavicka, telo):
                self._db.execute("INSERT OR IGNORE INTO podpisane (kluc, odtlacok, hlavicka) "
                                 "VALUES (?,?,?)", (kluc, odtlacok, json.dumps(hlavicka)))
        return zapis.podpis_zapis(hlavicka, self._par)

    def podpis_suhrnu(self, suhrn) -> dict:
        """Podpis člena výboru pod denný súhrn úseku. Kto by na jedno číslo podpísal dva rôzne, prišiel by o oba."""
        try:
            id = useky.id_suhrnu(suhrn) if useky.TVAR_SUHRNU(suhrn) else None
        except proto.ChybaProtokolu:
            id = None
        if id is None:
            raise Odmietnute("tvar", "Súhrn úseku nemá správny tvar.")
        with self._transakcia():
            self._over_cislo(suhrn["uzavierka"])
            kluc = f"suhrn/{self._par.kid}/{suhrn['uzavierka']}"
            r = self._jeden("SELECT odtlacok FROM podpisane WHERE kluc=?", kluc)
            if r is not None and r[0] != id:
                raise Odmietnute("cislo", "Do tejto uzávierky je už podpísaný iný súhrn úseku. Druhý sa nepodpíše.")
            self._db.execute("INSERT OR IGNORE INTO podpisane (kluc, odtlacok, hlavicka) VALUES (?,?,?)",
                             (kluc, id, json.dumps(suhrn)))
        return useky.podpis_suhrnu(suhrn, self._par)

    def _over_cislo(self, cislo):
        r = self._jeden("SELECT do_cisla FROM uzavierky")
        if r is None or cislo > r[0]:
            raise Odmietnute("schvalenie", "Podpisovanie uzávierok po toto číslo človek nedovolil.")

    def _podpisana(self, text):
        return zapis.podpis_zapis(json.loads(text), self._par)

    @staticmethod
    def _over_telo(druh, telo):
        try:
            zapis.skontroluj_telo(druh, telo)
        except proto.ChybaProtokolu as e:
            raise Odmietnute("tvar", f"Zápis nemá správny tvar: {e}.") from None

    def _over(self, h, telo):
        if not isinstance(h, dict) or "sig" in h:
            raise Odmietnute("tvar", "Na podpis patrí hlavička bez podpisu.")
        try:
            zapis.skontroluj_hlavicku({**h, "sig": base64.b64encode(bytes(64)).decode("ascii")})
        except proto.ChybaProtokolu as e:
            raise Odmietnute("tvar", f"Hlavička nemá správny tvar: {e}.") from None
        if not zapis.znama(h):
            raise Odmietnute("verzia", "Túto verziu zápisu podpisovač nepozná. Najprv ho aktualizujte.")
        if h["kid"] != self._par.kid:
            raise Odmietnute("kluc", "Hlavička uvádza iný kľúč, než má podpisovač.")
        if not zapis.telo_patri(h, telo):
            raise Odmietnute("telo", "Telo nepatrí k hlavičke.")
        self._over_telo(h["druh"], telo)

    def _cisla(self, h, telo):
        yield f"zapis/{h['kid']}/{h['cislo']}"
        if h["druh"] == "hlas":     # návrhy, ktoré sa vylučujú, sú jedno hlasovanie
            yield f"hlas/{telo['hlasovanie']}"
            if telo["navrh"] != telo["hlasovanie"]:
                yield f"hlas/{telo['navrh']}"
        if h["druh"] == "uzavierka":
            yield f"uzavierka/{telo['cislo']}"

    def _over_schvalenie(self, h, odtlacok, telo):
        if h["druh"] == "uzavierka":
            return self._over_cislo(telo["cislo"])
        r = self._jeden("SELECT pouzite FROM schvalenia WHERE druh=? AND telo_sha256=?",
                        h["druh"], h["telo_sha256"])
        if r is None:
            raise Odmietnute("schvalenie", "Toto znenie človek neschválil. Dajte mu ho na schválenie.")
        if r[0] not in (None, odtlacok):
            raise Odmietnute("schvalenie", "Schválenie platí na jeden zápis a už sa použilo.")
        self._db.execute("UPDATE schvalenia SET pouzite=? WHERE druh=? AND telo_sha256=?",
                         (odtlacok, h["druh"], h["telo_sha256"]))


# --- kľúče domu ----------------------------------------------------------------------------------


class KluceDomu:
    """Kľúče ľudí, ktorí nemajú vlastný prístupový kľúč. Všetky sa odvodia z jedného tajomstva trezora, preto sa
    nikde neukladajú. `cislo` je poradie kľúča; komu ktorý patrí, hovoria len listiny."""

    def __init__(self, tajne: bytes):
        if len(tajne) < 32:
            raise ChybaSiete("kluc", "Tajomstvo kľúčov domu je prikrátke. Zopakujte krok 06-domacnost.")
        self._tajne = tajne

    def _kluc(self, cislo: int):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        if not zapis.OD_NULY(cislo):
            raise Odmietnute("tvar", "Číslo kľúča domu nie je platné.")
        return Ed25519PrivateKey.from_private_bytes(
            HKDF(hashes.SHA256(), 32, None, f"redimo-domov-kluc-domu/v1\n{cislo}".encode("ascii")).derive(self._tajne))

    def verejny(self, cislo: int) -> str:
        return clenstvo.verejny_domu(self._kluc(cislo))

    def podpis(self, cislo: int, vyzva: str) -> str:
        """`vyzva` je 32 bajtov v base64url, odtlačok listiny alebo povelu, ktorý človek práve potvrdil."""
        if not zapis.KLUC(vyzva):
            raise Odmietnute("tvar", "Výzva na podpis nemá správny tvar.")
        return proto.b64url(self._kluc(cislo).sign(clenstvo.text_domu(zapis.z_b64url(vyzva))))


# --- miestny soket ------------------------------------------------------------------------------


def _precitaj(spojenie) -> bytes:
    data = b""
    while not data.endswith(b"\n"):
        kus = spojenie.recv(65536)
        if not kus or len(data) + len(kus) > MAX_SPRAVA:
            raise Odmietnute("tvar", "Správa je neúplná alebo príliš dlhá.")
        data += kus
    return data


class Sluzba:
    """Jedna požiadavka na spojenie: riadok JSON tam, riadok JSON späť."""

    def __init__(self, podpisovac: Podpisovac | None, uid_siet: int | None, uid_schvalenie: int,
                 kluce: KluceDomu | None = None):
        if uid_siet == uid_schvalenie:
            raise ChybaSiete("uid", "Služba siete a schvaľovanie musia mať rôznych používateľov, inak "
                             "by si služba schválila zápis sama.")
        self._prikazy = {}
        if podpisovac is not None:
            self._prikazy |= {
                "podpis": (uid_siet, lambda s: {"hlavicka": podpisovac.podpis(s["hlavicka"], s["telo"])}),
                "verejny": (uid_siet, lambda s: {"podpisovy": podpisovac.verejny}),
                "suhrn": (uid_siet, lambda s: {"podpis": podpisovac.podpis_suhrnu(s["suhrn"])}),
                "schval": (uid_schvalenie, lambda s: {"telo_sha256": podpisovac.schval(s["druh"], s["telo"])}),
                "ziadost": (uid_schvalenie, lambda s: podpisovac.podpis_ziadosti(s["ziadost"])),
                "dovol_uzavierky": (uid_schvalenie,
                                    lambda s: podpisovac.dovol_uzavierky(s["do_cisla"]) or {})}
        if kluce is not None:
            self._prikazy |= {
                "kluc_domu": (uid_schvalenie, lambda s: {"verejny": kluce.verejny(s["cislo"])}),
                "podpis_domu": (uid_schvalenie, lambda s: {"sig": kluce.podpis(s["cislo"], s["vyzva"])})}

    def _vybav(self, spojenie) -> dict:
        uid = struct.unpack("3i", spojenie.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]
        # Spojenia sa vybavujú po jednom. Kto tu nemá čo robiť, nesmie pomalou správou zdržať ostatných.
        if uid not in {smie for smie, _ in self._prikazy.values()}:
            raise Odmietnute("prikaz", "Tento používateľ s podpisovačom hovoriť nesmie.")
        sprava = proto.nacitaj_prisne(_precitaj(spojenie).decode("utf-8"))
        prikaz = sprava.get("prikaz") if isinstance(sprava, dict) else None
        if not isinstance(prikaz, str) or self._prikazy.get(prikaz, (None,))[0] != uid:
            raise Odmietnute("prikaz", "Tento príkaz neexistuje alebo naň tento používateľ nemá právo.")
        return self._prikazy[prikaz][1](sprava)

    def obsluz(self, spojenie) -> None:
        spojenie.settimeout(CAS_SPOJENIA)
        try:
            odpoved = {"ok": True, **self._vybav(spojenie)}
        except Odmietnute as e:
            odpoved = {"ok": False, "dovod": e.dovod, "text": str(e), "podpisana": e.podpisana}
        except (proto.ChybaProtokolu, UnicodeDecodeError, KeyError, TypeError):
            odpoved = {"ok": False, "dovod": "tvar", "text": "Požiadavka nemá správny tvar.",
                       "podpisana": None}
        spojenie.sendall(proto.canonical(odpoved) + b"\n")

    def bez(self, cesta) -> None:
        cesta = Path(cesta)
        if cesta.is_socket():
            cesta.unlink()
        with socket.socket(socket.AF_UNIX) as s:
            s.bind(str(cesta))
            os.chmod(cesta, 0o666)      # právo určuje používateľ na druhej strane, nie prístup k súboru
            s.listen(8)
            ohlas_pripravene()
            while True:
                spojenie, _ = s.accept()
                with spojenie, contextlib.suppress(OSError):
                    self.obsluz(spojenie)


def ohlas_pripravene() -> None:
    """Povie systemd (Type=notify), že zásuvka už počúva. Kto podpisovač potrebuje pri štarte, by ju inak nenašiel a spadol."""
    if cesta := os.environ.get("NOTIFY_SOCKET"):
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect("\0" + cesta[1:] if cesta.startswith("@") else cesta)
            s.sendall(b"READY=1")


def popros(cesta, prikaz: str, **polia) -> dict:
    """Klient pre službu siete a schvaľovanie. Odmietnutie je výnimka Odmietnute."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(2 * CAS_SPOJENIA)
        try:
            s.connect(str(cesta))
            s.sendall(proto.canonical({"prikaz": prikaz, **polia}) + b"\n")
            odpoved = proto.nacitaj_prisne(_precitaj(s).decode("utf-8"))
        except OSError:
            raise ChybaSiete("podpisovac", "Podpisovač neodpovedá, nič sa nezverejnilo. Skontrolujte, "
                             "či beží jeho služba.") from None
    if not odpoved.pop("ok"):
        raise Odmietnute(odpoved["dovod"], odpoved["text"], odpoved["podpisana"])
    return odpoved


def _uid(kto: str) -> int:
    if kto.isdigit():
        return int(kto)
    import pwd
    return pwd.getpwnam(kto).pw_uid


def _par_zo_suboru(cesta) -> proto.ParKlucov:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    b = Path(cesta).read_bytes().strip()
    if b.startswith(b"-----"):
        return proto.par(load_pem_private_key(b, password=None))
    text = b.decode("ascii")
    if not zapis.KLUC(text):
        raise ValueError("kľúč")
    return proto.par(Ed25519PrivateKey.from_private_bytes(zapis.z_b64url(text)))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Podpisovač uzla siete domácností.")
    p.add_argument("--soket", required=True, metavar="CESTA")
    for meno in ("--stav", "--kluc", "--kluce-domu"):
        p.add_argument(meno, metavar="CESTA")
    p.add_argument("--uid-siet", metavar="KTO")
    p.add_argument("--uid-schvalenie", required=True, metavar="KTO")
    a = p.parse_args(argv)
    if len({bool(a.stav), bool(a.kluc), bool(a.uid_siet)}) != 1 or not (a.kluc or a.kluce_domu):
        p.error("zadajte --uid-siet, --stav a --kluc spolu, --kluce-domu, alebo všetko")
    try:
        podpisovac = a.kluc and Podpisovac(_par_zo_suboru(a.kluc), a.stav)
        kluce = a.kluce_domu and KluceDomu(Path(a.kluce_domu).read_bytes().strip())
        sluzba = Sluzba(podpisovac or None, a.uid_siet and _uid(a.uid_siet), _uid(a.uid_schvalenie), kluce or None)
    except (OSError, ValueError, KeyError, sqlite3.Error) as e:
        print(f"chyba: podpisovač sa nespustil ({type(e).__name__}). Skontrolujte súbor s kľúčom "
              "a priečinok na jeho záznamy.", file=sys.stderr)
        return 1
    except ChybaSiete as e:
        print(f"chyba: {e}", file=sys.stderr)
        return 2
    sluzba.bez(a.soket)
    return 0


if __name__ == "__main__":
    sys.exit(main())
