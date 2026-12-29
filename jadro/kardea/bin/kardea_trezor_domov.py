#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Trezor domácnosti Redimo Domov.

Všetky tajomstvá domácnosti sú zašifrované v jej vlastnej databáze, za behu len v pamäti.
Nikdy ich nevidí agent, ktorý inštaluje, ani výpis príkazu. Bez akejkoľvek väzby na iný server.

Úložisko:
  kľúč /etc/kardea-trezor/kluc (32 bajtov, root:root 0400, adresár root:root 0700, bez odkazov),
  tabuľky trezor_domov, trezor_domov_historia, trezor_domov_audit v databáze kardea (modul si ich
  vytvorí sám), hodnota AES-256-GCM, nonce 12 bajtov pred šifrou, meno ako pridružené údaje.

Použitie (len root):
  kardea_trezor_domov.py zaloz                          vytvorí kľúč a tabuľky (opakovateľné)
  kardea_trezor_domov.py obnovovaci-kluc                len na terminál človeka, inak kód 3
  kardea_trezor_domov.py obnov                          obnoví kľúč z kódu na novom stroji (getpass)
  kardea_trezor_domov.py vloz <meno>                    terminál: dvakrát getpass, inak stdin
  kardea_trezor_domov.py generuj <meno> [--dlzka 32]    náhodná hodnota, ak meno ešte nie je
  kardea_trezor_domov.py zoznam                         mená, čas, aktívnosť
  kardea_trezor_domov.py odober <meno>                  označí neaktívnu, nemaže
  kardea_trezor_domov.py pokrytie [--mapa S] [--json]   položky mapy s hodnotou / chýbajúce
  kardea_trezor_domov.py napln [--mapa S] [--sablony A]

Návratové kódy: 0 = v poriadku, 1 = operácia zlyhala, 2 = chybné použitie, 3 = treba človeka na termináli.
Hodnota ani jej dĺžka sa nikdy neobjaví vo výpise, výnimke, zázname ani v argumente príkazu.
"""
import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import secrets
import stat
import sys
import tempfile
from pathlib import Path

ADRESAR = Path("/etc/kardea-trezor")
CESTA_KLUCA = ADRESAR / "kluc"
CESTA_POTVRDENIA = Path("/var/lib/kardea/trezor_potvrdeny.json")
MAPA_DEFAULT = "/etc/kardea/trezor_mapa.json"
SABLONY_DEFAULT = "/opt/kardea/trezor/sablony"
CIEL_DEFAULT = Path("/run/kardea/trezor")
ETC_DEFAULT = Path("/etc/kardea")

KLUC_RE = re.compile(r"[A-Za-z0-9_./:-]{1,190}")          # meno položky z príkazu (vždy fullmatch)
BEZPECNY_KLUC = re.compile(r"[A-Za-z0-9_./-]{1,190}")      # meno kľúča v mape / šablóne
ZNACKA = re.compile(r"@vault:([A-Za-z0-9_./-]+)")
# Hodnota do súboru .env: jeden token bez medzier, úvodzoviek, spätných lomítok, $, # a nových riadkov.
BEZPECNA_ENV_HODNOTA = re.compile(r"[A-Za-z0-9._~+/=:@,-]{1,4096}")
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"           # base32 podľa Crockforda (bez I L O U)

DDL = """CREATE TABLE IF NOT EXISTS trezor_domov (
 meno VARBINARY(190) PRIMARY KEY, bal MEDIUMBLOB NOT NULL,
 aktivny BOOLEAN NOT NULL,
 ulozene TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB"""

HISTORIA = """CREATE TABLE IF NOT EXISTS trezor_domov_historia (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, meno VARBINARY(190) NOT NULL,
 bal MEDIUMBLOB NOT NULL, ulozene TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB"""

AUDIT = """CREATE TABLE IF NOT EXISTS trezor_domov_audit (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, meno VARBINARY(190) NOT NULL,
 akcia VARCHAR(32) NOT NULL, cas TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB"""


class ChybaTrezora(Exception):
    """Chyba s vetou pre človeka; nikdy neobsahuje hodnotu ani jej dĺžku."""


# --- Prístupové kontroly (v teste sa dajú nahradiť) -------------------------------------

def kontrola_root() -> None:
    if os.geteuid() != 0:
        raise ChybaTrezora("príkazy trezoru domácnosti smie spúšťať len root")


def je_terminal() -> bool:
    """Iba interaktívny terminál človeka smie vidieť obnovovací kód."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def nastav_adresar(adresar: Path) -> None:
    adresar.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(adresar, 0o700)
    os.chown(adresar, 0, 0)


def over_adresar(adresar: Path) -> None:
    """Adresár kľúča: root:root, 0700. V teste sa dá nahradiť."""
    s = adresar.lstat()
    if s.st_uid or s.st_gid or stat.S_IMODE(s.st_mode) != 0o700:
        raise PermissionError("adresár trezoru nemá vlastníka root:root a práva 0700")


def over_kluc(cesta: Path) -> None:
    """Súbor kľúča: root:root, 0400, jeden odkaz, bežný súbor. V teste sa dá nahradiť."""
    s = cesta.lstat()
    if (not stat.S_ISREG(s.st_mode) or s.st_uid or s.st_gid or s.st_nlink != 1
            or stat.S_IMODE(s.st_mode) != 0o400):
        raise PermissionError("súbor kľúča trezoru nemá vlastníka root:root a práva 0400")


def _input(prompt: str = "") -> str:
    return input(prompt)


def _getpass(prompt: str = "") -> str:
    import getpass
    return getpass.getpass(prompt)


# --- Kľúč a šifrovanie --------------------------------------------------------------------

def nacitaj_kluc(cesta=None) -> bytes:
    cesta = Path(cesta) if cesta else CESTA_KLUCA
    over_adresar(cesta.parent)
    over_kluc(cesta)
    fd = os.open(cesta, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if os.fstat(fd).st_nlink != 1:
            raise PermissionError("súbor kľúča trezoru zmenil vlastnosti počas čítania")
        data = os.read(fd, 33)
    finally:
        os.close(fd)
    if len(data) != 32:
        raise ChybaTrezora("kľúč trezoru nemá presne 32 bajtov")
    return data


def uprac_nedokoncene(cesta: Path) -> None:
    """Po páde uprostred ukladania ostane dočasné meno; kým existuje, kľúč neprejde kontrolou."""
    for zvysok in cesta.parent.glob(cesta.name + ".novy-*"):
        zvysok.unlink()


def uloz_kluc(kluc: bytes, cesta=None) -> None:
    if len(kluc) != 32:
        raise ChybaTrezora("kľúč trezoru musí mať presne 32 bajtov")
    cesta = Path(cesta) if cesta else CESTA_KLUCA
    nastav_adresar(cesta.parent)
    # Kľúč sa objaví naraz a celý; existujúci sa nikdy neprepíše (link zlyhá).
    docasny = cesta.with_name("%s.novy-%d" % (cesta.name, os.getpid()))
    fd = os.open(docasny, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(kluc)
            f.flush()
            os.fsync(f.fileno())
        os.link(docasny, cesta)
    finally:
        os.unlink(docasny)
        fd = os.open(cesta.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def sifra(kluc: bytes):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(kluc)


def zabal(aes, meno: str, data: bytes) -> bytes:
    if not data:
        raise ChybaTrezora("prázdna hodnota sa neukladá")
    nonce = os.urandom(12)
    return nonce + aes.encrypt(nonce, data, meno.encode("ascii"))


def rozbal(aes, meno: str, bal: bytes) -> bytes:
    from cryptography.exceptions import InvalidTag
    try:
        return aes.decrypt(bal[:12], bal[12:], meno.encode("ascii"))
    except InvalidTag:
        raise ChybaTrezora("hodnota nejde rozbaliť (zmenený kľúč alebo meno položky)") from None


# --- Obnovovací kód (Crockford base32 po štyroch znakoch + kontrolný súčet) ----------------

def _crockford_enkoduj(data: bytes, dlzka: int) -> str:
    n = int.from_bytes(data, "big")
    out = []
    while n:
        n, r = divmod(n, 32)
        out.append(CROCKFORD[r])
    return "".join(reversed(out)).rjust(dlzka, "0")


def obnovovaci_kod(kluc: bytes) -> str:
    """56 znakov v skupinách po štyroch; posledné 4 znaky sú kontrolný súčet kľúča."""
    kod = _crockford_enkoduj(kluc, 52)
    kod += _crockford_enkoduj(hashlib.sha256(kluc).digest()[:2], 4)
    return " ".join(kod[i:i + 4] for i in range(0, len(kod), 4))


def dekoduj_obnovovaci_kod(text: str) -> bytes:
    """Vráti 32-bajtový kľúč; pri akejkoľvek nezrovnalosti ValueError. Kód nikdy nevypíše."""
    cisty = text.upper().replace(" ", "").replace("-", "")
    cisty = "".join({"I": "1", "L": "1", "O": "0"}.get(c, c) for c in cisty)
    if len(cisty) != 56 or any(c not in CROCKFORD for c in cisty):
        raise ValueError("neplatný obnovovací kód")
    n = 0
    for c in cisty[:52]:
        n = n * 32 + CROCKFORD.index(c)
    kluc = n.to_bytes(33, "big")[-32:]
    if _crockford_enkoduj(hashlib.sha256(kluc).digest()[:2], 4) != cisty[52:]:
        raise ValueError("kontrolný súčet obnovovacieho kódu nesedí")
    return kluc


# --- Databáza (jediné spojenie; test ho nahradí) --------------------------------------------

@contextlib.contextmanager
def db():
    import pymysql
    conn = pymysql.connect(unix_socket="/run/mysqld/mysqld.sock", user="root", database="kardea",
                           connect_timeout=4, read_timeout=8, write_timeout=8, binary_prefix=True)
    try:
        with conn.cursor() as c:
            yield c
        conn.commit()
    finally:
        conn.close()


def vytvor_tabulky(c) -> None:
    c.execute(DDL)
    c.execute(HISTORIA)
    c.execute(AUDIT)


def audit(c, meno_b: bytes, akcia: str) -> None:
    """Záznam: meno, akcia, čas (čas doplní databáza). Nikdy hodnota."""
    c.execute("INSERT INTO trezor_domov_audit (meno, akcia) VALUES (%s,%s)", (meno_b, akcia))


def meno_over(k: str) -> bytes:
    if not KLUC_RE.fullmatch(k):
        raise ChybaTrezora("neplatné meno položky trezoru")
    return k.encode("ascii")


def patri_k_databaze(c, kluc: bytes) -> bool:
    """False, keď sú v databáze tajomstvá zašifrované iným kľúčom."""
    c.execute("SELECT meno, bal FROM trezor_domov LIMIT 1")
    for raw, bal in c.fetchall():
        try:
            rozbal(sifra(kluc), raw.decode("ascii"), bal)
        except ChybaTrezora:
            return False
    return True


def nacitaj_aktivne(c, aes) -> dict:
    """{meno: hodnota ako text} pre všetky aktívne položky; chyba integrity = ChybaTrezora."""
    c.execute("SELECT meno, bal FROM trezor_domov WHERE aktivny=1")
    vysledok = {}
    for raw, bal in c.fetchall():
        k = raw.decode("ascii")
        data = rozbal(aes, k, bal)
        try:
            vysledok[k] = data.decode("utf-8")
        except UnicodeDecodeError:
            raise ChybaTrezora("položka %s nie je platný UTF-8 text" % k) from None
    return vysledok


def uloz_hodnotu(c, aes, meno: str, data: bytes, akcia: str) -> None:
    meno_b = meno_over(meno)
    c.execute("SELECT bal FROM trezor_domov WHERE meno=%s", (meno_b,))      # aj odobratú verziu treba odložiť
    row = c.fetchone()
    if row:
        c.execute("INSERT INTO trezor_domov_historia (meno, bal) VALUES (%s,%s)", (meno_b, row[0]))
    c.execute("""INSERT INTO trezor_domov (meno, bal, aktivny) VALUES (%s,%s,1)
                 ON DUPLICATE KEY UPDATE bal=VALUES(bal), aktivny=1""",
              (meno_b, zabal(aes, meno, data)))
    audit(c, meno_b, akcia)


def obnov_ulozenie_skupiny(odomkne) -> None:
    """Starší dom mohol položku odobrať aj opakovane nahradiť. Vrátime len hodnotu overenú na kľúči skupiny."""
    meno = "KARDEA_SKUPINA_ULOZENIE"
    meno_b, aes = meno_over(meno), sifra(nacitaj_kluc())
    with db() as c:
        c.execute("SELECT bal, aktivny FROM trezor_domov WHERE meno=%s FOR UPDATE", (meno_b,))
        terajsia = c.fetchone()
        if terajsia:
            data = rozbal(aes, meno, terajsia[0])
            if odomkne(data):
                if not terajsia[1]:
                    c.execute("UPDATE trezor_domov SET aktivny=1 WHERE meno=%s", (meno_b,))
                    audit(c, meno_b, "obnov")
                return
        c.execute("SELECT bal FROM trezor_domov_historia WHERE meno=%s AND OCTET_LENGTH(bal)<=2048 "
                  "ORDER BY id DESC LIMIT 64", (meno_b,))
        for (bal,) in c.fetchall():
            data = rozbal(aes, meno, bal)
            if odomkne(data):
                uloz_hodnotu(c, aes, meno, data, "obnov")
                return
    raise ChybaTrezora("Kľúč skupiny sa neodomkol ani z histórie trezora. Skontrolujte zálohu domácnosti.")


# --- Mapa a šablóny ------------------------------------------------------------------------

def nacitaj_mapu(cesta) -> dict:
    try:
        with open(cesta, encoding="utf-8") as f:
            mapa = json.load(f)["subory"]
    except (OSError, ValueError, KeyError, TypeError):
        raise ChybaTrezora("mapa trezoru %s je nečitateľná alebo neplatná" % cesta) from None
    if not isinstance(mapa, dict):
        raise ChybaTrezora("mapa trezoru nemá platnú sekciu subory")
    for meno, polozka in mapa.items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}", meno):
            raise ChybaTrezora("mapa smie obsahovať len jednoduché mená súborov bez cesty")
        if not isinstance(polozka, dict) or ("kluc" in polozka) == ("sablona" in polozka):
            raise ChybaTrezora("položka mapy %s musí mať buď kluc alebo sablonu" % meno)
    return mapa


def nacitaj_sablonu(sablony: str, meno: str) -> str:
    """Prečíta šablónu priamo z adresára šablón; odkaz inam ani iný druh súboru neprijme."""
    if os.path.basename(meno) != meno or meno in ("", ".", ".."):
        raise ChybaTrezora("šablóna v mape smie byť len meno súboru bez cesty")
    try:
        adresar = os.open(sablony, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = os.open(meno, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=adresar)
        finally:
            os.close(adresar)
        with os.fdopen(fd, encoding="utf-8") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise ChybaTrezora("šablóna %s nie je obyčajný súbor" % meno)
            return f.read()
    except (OSError, UnicodeDecodeError):
        raise ChybaTrezora("šablóna %s chýba alebo sa nedá prečítať" % meno) from None


def kluce_polozky(polozka: dict, sablony: str) -> list:
    if "kluc" in polozka:
        k = polozka["kluc"]
        if not BEZPECNY_KLUC.fullmatch(k):
            raise ChybaTrezora("nebezpečný názov kľúča v mape: %s" % k)
        return [k]
    kluce = ZNACKA.findall(nacitaj_sablonu(sablony, polozka["sablona"]))
    for k in kluce:
        if not BEZPECNY_KLUC.fullmatch(k):
            raise ChybaTrezora("nebezpečný názov kľúča v šablóne %s" % polozka["sablona"])
    return kluce


def obsah(meno_suboru: str, polozka: dict, hodnoty: dict, sablony: str):
    """Bajty súboru podľa mapy, alebo None, keď niektorý kľúč chýba. Nikdy hodnota v chybe."""
    kluce = kluce_polozky(polozka, sablony)
    if any(k not in hodnoty for k in kluce):
        return None
    if "kluc" in polozka:
        data = hodnoty[polozka["kluc"]].encode("utf-8")
        if polozka.get("novy_riadok", True):
            data += b"\n"
        return data
    text = nacitaj_sablonu(sablony, polozka["sablona"])
    if meno_suboru.endswith(".env"):
        zle = sorted({k for k in kluce if not BEZPECNA_ENV_HODNOTA.fullmatch(hodnoty[k])})
        if zle:
            print("trezor: %s – hodnota kľúča %s nemá bezpečný tvar pre .env, súbor sa nezapíše"
                  % (meno_suboru, ", ".join(zle)), file=sys.stderr)
            return None
    if meno_suboru.endswith(".json"):
        # v šablóne JSON stojí hodnota v úvodzovkách: vložiť escapovanú
        return ZNACKA.sub(lambda m: json.dumps(hodnoty[m.group(1)])[1:-1], text).encode("utf-8")
    return ZNACKA.sub(lambda m: hodnoty[m.group(1)], text).encode("utf-8")


def zapis_atomic(cesta: Path, data: bytes) -> bool:
    """Atomický zápis cez dočasný súbor v tom istom adresári, práva 0600. True, keď sa zmenilo."""
    try:
        s = cesta.lstat()
        spravny = stat.S_ISREG(s.st_mode) and stat.S_IMODE(s.st_mode) == 0o600 and s.st_nlink == 1 and s.st_uid == os.geteuid()
        if spravny and cesta.read_bytes() == data:
            return False
    except OSError:
        pass
    fd, docasny = tempfile.mkstemp(dir=str(cesta.parent), prefix=cesta.name + ".")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(docasny, 0o600)
        os.replace(docasny, cesta)
    except BaseException:
        try:
            os.unlink(docasny)
        except OSError:
            pass
        raise
    return True


# --- Príkazy --------------------------------------------------------------------------------

def prikaz_zaloz(cesta=None) -> int:
    cesta = Path(cesta) if cesta else CESTA_KLUCA
    uprac_nedokoncene(cesta)
    if os.path.lexists(cesta):
        kluc = nacitaj_kluc(cesta)
        with db() as c:
            vytvor_tabulky(c)
            if not patri_k_databaze(c, kluc):
                raise ChybaTrezora("kľúč na tomto stroji nepatrí k tajomstvám v databáze")
        print("Trezor už existuje a kľúč k nemu patrí, nič nemením.")
        return 0
    kluc = secrets.token_bytes(32)
    with db() as c:
        vytvor_tabulky(c)
        if not patri_k_databaze(c, kluc):
            raise ChybaTrezora("v databáze už sú tajomstvá zašifrované iným kľúčom; "
                               "obnovte ho príkazom obnov a obnovovacím kódom")
    uloz_kluc(kluc, cesta)
    print("Trezor založený: kľúč a tabuľky sú pripravené. Kľúč sa nikde nevypisuje.")
    return 0


def prikaz_obnovovaci_kluc(cesta_kluca=None, cesta_potvrdenia=None) -> int:
    kluc = nacitaj_kluc(cesta_kluca)
    if not je_terminal():
        print("Obnovovací kód sa vypisuje len na interaktívny terminál človeka; "
              "cez rúru alebo skript ho nedostanete (návratový kód 3).", file=sys.stderr)
        return 3
    kod = obnovovaci_kod(kluc)
    print("Obnovovací kód trezora – uložte si ho mimo tento počítač; tento nástroj ho nikam neukladá:")
    print()
    print(kod)
    print()
    posledna = kod.split(" ")[-1]
    odpoved = _input("Pre potvrdenie prepíšte poslednú skupinu znakov kódu: ").replace(" ", "").upper()
    if odpoved != posledna:
        print("Posledná skupina nesedí; potvrdenie nezapíšem.", file=sys.stderr)
        return 1
    cesta = Path(cesta_potvrdenia) if cesta_potvrdenia else CESTA_POTVRDENIA
    data = json.dumps({"potvrdeny": datetime.now(timezone.utc).isoformat()},
                      ensure_ascii=False).encode("utf-8")
    cesta.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    zapis_atomic(cesta, data)
    print("\033[2J\033[3J\033[HObnovovací kód je potvrdený a zmazaný z obrazovky.")
    return 0


def prikaz_obnov(cesta=None) -> int:
    cesta = Path(cesta) if cesta else CESTA_KLUCA
    uprac_nedokoncene(cesta)
    kod = _getpass("Obnovovací kód: ")
    try:
        kluc = dekoduj_obnovovaci_kod(kod)
    except ValueError:
        print("Obnovovací kód je neplatný (zlé znaky alebo kontrolný súčet); kľúč nezmením.",
              file=sys.stderr)
        return 1
    if os.path.lexists(cesta):
        try:
            existujuci = nacitaj_kluc(cesta)
        except (PermissionError, ChybaTrezora, OSError):
            print("Kľúč už existuje, ale nejde overiť; odmietam ho prepísať.", file=sys.stderr)
            return 1
        if existujuci != kluc:
            print("Kľúč už existuje a nezhoduje sa s obnovovacím kódom; odmietam.", file=sys.stderr)
            return 1
        with db() as c:
            vytvor_tabulky(c)
        print("Kľúč už existuje a sedí; tabuľky sú pripravené.")
        return 0
    with db() as c:
        vytvor_tabulky(c)
        if not patri_k_databaze(c, kluc):
            print("Kód je platný, ale nepatrí k tajomstvám v tejto databáze; kľúč nezmením.", file=sys.stderr)
            return 1
    uloz_kluc(kluc, cesta)
    print("Kľúč obnovený z obnovovacieho kódu; tabuľky sú pripravené.")
    return 0


def prikaz_vloz(meno: str, stdin=None) -> int:
    meno_over(meno)
    if stdin is None and sys.stdin.isatty():
        h1 = _getpass("Hodnota (nezobrazuje sa): ")
        h2 = _getpass("Hodnota znova: ")
        if h1 != h2:
            print("Hodnoty sa nezhodujú; nič neuložím.", file=sys.stderr)
            return 1
        data = h1.encode("utf-8")
    else:
        data = (stdin if stdin is not None else sys.stdin.buffer).read()
        if data.endswith(b"\n"):
            data = data[:-1]
        if data.endswith(b"\r"):
            data = data[:-1]
    if not data.strip():
        print("Prázdna hodnota sa neuloží.", file=sys.stderr)
        return 1
    aes = sifra(nacitaj_kluc())
    with db() as c:
        vytvor_tabulky(c)
        uloz_hodnotu(c, aes, meno, data, "vloz")
    print("Položka uložená: %s" % meno)
    return 0


def priprav_spojenie_skupiny() -> int:
    """Existujúce listiny viažu dom na pôvodný kľúč. Pripni ho pred prvou výmenou kľúčov siete.
    Nový dom dostane vlastný kľúč skupiny ešte pred vytvorením sieťového kľúča.
    """
    meno = "KARDEA_SKUPINA_SPOJENIE"
    stare = "KARDEA_SIET_SIETOVY"
    aes = sifra(nacitaj_kluc())
    with db() as c:
        vytvor_tabulky(c)
        c.execute("SELECT bal FROM trezor_domov WHERE meno=%s AND aktivny=1 FOR UPDATE", (meno_over(meno),))
        if c.fetchone():
            return 0
        c.execute("SELECT bal FROM trezor_domov WHERE meno=%s AND aktivny=1 FOR UPDATE", (meno_over(stare),))
        povodny = c.fetchone()
        data = rozbal(aes, stare, povodny[0]) if povodny else secrets.token_urlsafe(32).encode("ascii")
        uloz_hodnotu(c, aes, meno, data, "generuj")
    return 0


def prikaz_generuj(meno: str, dlzka: int = 32) -> int:
    meno_over(meno)
    if not 1 <= dlzka <= 1024:
        raise ChybaTrezora("neplatná dĺžka generovanej hodnoty")
    aes = sifra(nacitaj_kluc())
    with db() as c:
        vytvor_tabulky(c)
        c.execute("SELECT 1 FROM trezor_domov WHERE meno=%s AND aktivny=1", (meno_over(meno),))
        if c.fetchone():
            print("Položka už existuje, nič nezmením: %s" % meno)
            return 0
        uloz_hodnotu(c, aes, meno, secrets.token_urlsafe(dlzka).encode("ascii"), "generuj")
    print("Položka vygenerovaná: %s" % meno)
    return 0


def prikaz_zoznam() -> int:
    with db() as c:
        vytvor_tabulky(c)
        c.execute("SELECT meno, ulozene, aktivny FROM trezor_domov ORDER BY meno")
        for meno, ulozene, aktivny in c.fetchall():
            print("%s  %s  %s" % (meno.decode("ascii"), ulozene,
                                  "aktívny" if aktivny else "neaktívny"))
    return 0


def prikaz_odober(meno: str) -> int:
    meno_b = meno_over(meno)
    with db() as c:
        vytvor_tabulky(c)
        c.execute("UPDATE trezor_domov SET aktivny=0 WHERE meno=%s AND aktivny=1", (meno_b,))
        if c.rowcount != 1:
            print("Položka nie je aktívna alebo neexistuje: %s" % meno, file=sys.stderr)
            return 1
        audit(c, meno_b, "odober")
    print("Položka označená ako neaktívna (nezmazaná): %s" % meno)
    return 0


def prikaz_pokrytie(mapa_cesta=None, sablony=None, json_vystup=False) -> int:
    mapa = nacitaj_mapu(mapa_cesta or MAPA_DEFAULT)
    sablony = sablony or SABLONY_DEFAULT
    aes = sifra(nacitaj_kluc())
    with db() as c:
        hodnoty = nacitaj_aktivne(c, aes)
    polozky = {}
    for meno_suboru, polozka in sorted(mapa.items()):
        kluce = kluce_polozky(polozka, sablony)
        if all(k in hodnoty and hodnoty[k].strip() for k in kluce):
            stav = "ok"
        elif polozka.get("volitelny") is True:
            stav = "volitelne-chyba"
        else:
            stav = "chyba"
        polozky[meno_suboru] = stav
    chyba = sorted(m for m, s in polozky.items() if s == "chyba")
    if json_vystup:
        print(json.dumps({"ok": not chyba, "povinne_chybaju": chyba, "polozky": polozky},
                         ensure_ascii=False, indent=2))
    else:
        popis = {"ok": "OK", "chyba": "CHÝBA", "volitelne-chyba": "VOLITEĽNÉ – CHÝBA"}
        for m, s in polozky.items():
            print("%-36s %s" % (m, popis[s]))
        if chyba:
            print("Chýbajú povinné položky: %s" % ", ".join(chyba), file=sys.stderr)
    return 1 if chyba else 0


def prikaz_napln(mapa_cesta=None, sablony=None, ciel=None, etc=None) -> int:
    mapa = nacitaj_mapu(mapa_cesta or MAPA_DEFAULT)
    sablony = sablony or SABLONY_DEFAULT
    ciel = Path(ciel) if ciel else CIEL_DEFAULT
    etc = Path(etc) if etc else ETC_DEFAULT
    aes = sifra(nacitaj_kluc())
    with db() as c:
        hodnoty = nacitaj_aktivne(c, aes)
    # Najprv všetko pripraviť v pamäti; pri chýbajúcej povinnej položke nezmeniť ani jeden súbor.
    pripravene = {}
    chybajuce = []
    for meno_suboru, polozka in sorted(mapa.items()):
        data = obsah(meno_suboru, polozka, hodnoty, sablony)
        if data is None:
            if polozka.get("volitelny") is not True:
                chybajuce.append(meno_suboru)
            continue
        pripravene[meno_suboru] = data
    if chybajuce:
        print("Chýbajú povinné položky: %s; nezmením ani jeden súbor." % ", ".join(sorted(chybajuce)),
              file=sys.stderr)
        return 1
    ciel.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(ciel, 0o700)
    etc.mkdir(mode=0o755, parents=True, exist_ok=True)
    zmenene, preskocene = [], []
    for meno_suboru, data in sorted(pripravene.items()):
        if zapis_atomic(ciel / meno_suboru, data):
            zmenene.append(meno_suboru)
        odkaz = etc / meno_suboru
        if os.path.islink(odkaz) and os.readlink(odkaz) == str(ciel / meno_suboru):
            continue
        if os.path.lexists(odkaz):
            preskocene.append(meno_suboru)
            continue
        os.symlink(str(ciel / meno_suboru), odkaz)
    # Odobratá položka nesmie ostať čitateľná do reštartu.
    for stary in ciel.iterdir():
        if stary.name not in pripravene and stary.is_file():
            stary.unlink()
            zmenene.append(stary.name + " (odobratý)")
    if preskocene:
        print("Existujúci súbor alebo cudzí odkaz v %s neprepíšem: %s" % (etc, ", ".join(preskocene)),
              file=sys.stderr)
    print("trezor: %d súborov pripravených, zmenené %s, existujúci súbor neprepísaný %s"
          % (len(pripravene), ", ".join(zmenene) or "žiadny", ", ".join(preskocene) or "žiadny"))
    return 1 if any(mapa[m].get("volitelny") is not True for m in preskocene) else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="kardea_trezor_domov.py",
                                     description="Trezor domácnosti Redimo Domov (len root).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("zaloz", help="vytvorí kľúč a tabuľky; ak existujú, nič nezmení")
    sub.add_parser("obnovovaci-kluc", help="vypíše obnovovací kód len na terminál človeka")
    sub.add_parser("obnov", help="obnoví kľúč z obnovovacieho kódu (getpass)")
    p = sub.add_parser("vloz", help="uloží hodnotu pod menom")
    p.add_argument("meno")
    sub.add_parser("spojenie-skupiny", help="pripraví stály kľúč domácej skupiny pred zmenou siete")
    p = sub.add_parser("generuj", help="vygeneruje náhodnú hodnotu, ak meno ešte nie je")
    p.add_argument("meno")
    p.add_argument("--dlzka", type=int, default=32)
    sub.add_parser("zoznam", help="mená, čas a aktívnosť hodnôt")
    p = sub.add_parser("odober", help="označí položku ako neaktívnu, nezmaže ju")
    p.add_argument("meno")
    p = sub.add_parser("pokrytie", help="ktoré položky mapy majú hodnotu")
    p.add_argument("--mapa")
    p.add_argument("--sablony")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("napln", help="vytvorí súbory podľa mapy do cieľového adresára")
    p.add_argument("--mapa")
    p.add_argument("--sablony")
    a = parser.parse_args(argv)
    try:
        kontrola_root()
        if a.cmd == "zaloz":
            return prikaz_zaloz()
        if a.cmd == "obnovovaci-kluc":
            return prikaz_obnovovaci_kluc()
        if a.cmd == "obnov":
            return prikaz_obnov()
        if a.cmd == "vloz":
            return prikaz_vloz(a.meno)
        if a.cmd == "spojenie-skupiny":
            return priprav_spojenie_skupiny()
        if a.cmd == "generuj":
            return prikaz_generuj(a.meno, a.dlzka)
        if a.cmd == "zoznam":
            return prikaz_zoznam()
        if a.cmd == "odober":
            return prikaz_odober(a.meno)
        if a.cmd == "pokrytie":
            return prikaz_pokrytie(a.mapa, a.sablony, a.json)
        if a.cmd == "napln":
            return prikaz_napln(a.mapa, a.sablony)       # cieľ je pevný, z príkazu sa meniť nedá
    except ChybaTrezora as e:
        print("trezor: %s" % e, file=sys.stderr)
        return 1
    except PermissionError:
        print("trezor: nedostatočné práva (očakáva sa root a kľúč 0400 root:root).", file=sys.stderr)
        return 1
    except OSError as e:
        print("trezor: chyba súborového systému (%s)." % e.__class__.__name__, file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
