#!/usr/bin/env python3
"""HTTPS v domácej sieti: vlastná autorita domácnosti a certifikát servera aplikácie (docs/ROZHRANIE-APP.yaml, jadro/aplikacia).

  kardea_app_cert.py obnov     spúšťa redimo-domov-aplikacia-cert.timer

Oba kľúče sú odvodené z tajomstiev v trezore, preto sú po obnove certifikátu aj po výmene disku rovnaké a telefóny si nemusia
nič nastavovať znova. Tajomstvo autority dostane len tento program, nie služba, ktorá hovorí so sieťou. Von neodchádza nič.

Každý dom má dve mená: spoločné domov.local a vlastné, odvodené z čísla domácnosti. Číslo je v listinách v databáze.
"""
from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

MENO = "domov.local"
ZNAKY = "abcdefghjkmnpqrstuvwxyz23456789"                # bez znakov, ktoré si človek pri opisovaní pletie
PRIECINOK = Path("/var/lib/redimo-app-cert")
RETAZ, AUTORITA = "server.pem", "autorita.pem"
PROC_NET, BEZ_CESTY = Path("/proc/net"), "stroj nemá cestu do domácej siete"
PLATI, OBNOV_PRED, AUTORITA_PLATI = timedelta(days=397), timedelta(days=30), timedelta(days=20 * 365)
DOMACE = tuple(ipaddress.ip_network(s) for s in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def vlastne_meno(cislo: str) -> str:
    """Meno, ktoré má v sieti len tento dom. Z toho istého čísla domácnosti vyjde vždy rovnaké, aj po obnove zo zálohy."""
    odtlacok_cisla = hashlib.sha256(f"redimo-domov-meno/v1\n{cislo}".encode()).digest()
    return "domov-" + "".join(ZNAKY[b % len(ZNAKY)] for b in odtlacok_cisla[:4]) + ".local"


def kluc(tajomstvo: bytes, ucel: str):
    """Kľúč P-256 odvodený z tajomstva. Rovnaké tajomstvo dá vždy ten istý."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    if len(tajomstvo) < 32:
        raise ValueError("tajomstvo je krátke")
    rad = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551          # koľko kľúčov krivka P-256 má
    n = int.from_bytes(HKDF(hashes.SHA256(), 48, None, f"redimo-domov-aplikacia/{ucel}/v1".encode()).derive(tajomstvo), "big")
    return ec.derive_private_key(n % (rad - 1) + 1, ec.SECP256R1())


def odtlacok(verejny) -> str:
    """SHA-256 z verejného kľúča (SPKI) v base64url. Telefón podľa neho spozná svoj dom, aj keď sa certifikát obnoví."""
    import base64

    from cryptography.hazmat.primitives import serialization as s
    spki = verejny.public_bytes(s.Encoding.DER, s.PublicFormat.SubjectPublicKeyInfo)
    return base64.urlsafe_b64encode(hashlib.sha256(spki).digest()).rstrip(b"=").decode()


def moja_adresa(ha: str) -> str:
    """Adresa stroja v domácej sieti, cez ktorú vidí Home Assistant, zo smerovania v jadre. Soket na to netreba, tento program so
    sieťou nehovorí. Keď je Home Assistant v profile zapísaný menom, rozhodne predvolená cesta, na preklad mena sa nepýta."""
    try:
        ciel = ipaddress.IPv4Address(ha)
    except ValueError:
        ciel = DOMACE[0][1]
    cesty = [_cesta(r.split()) for r in (PROC_NET / "route").read_text(encoding="ascii").splitlines()[1:]]
    cesty = sorted((c for c in cesty if c), key=lambda c: (-c[1].prefixlen, c[3]))
    karta, siet, brana, _ = _najdi(cesty, ciel)
    if brana:                                           # na smerovač vidí stroj priamo, jeho adresa je z tej istej siete
        siet = _najdi([c for c in cesty if c[0] == karta and not c[2]], brana)[1]
    for a in re.findall(r"\|-- (\S+)\n\s+/32 host LOCAL", (PROC_NET / "fib_trie").read_text(encoding="ascii")):
        if ipaddress.IPv4Address(a) in siet:
            return a
    raise OSError(BEZ_CESTY)


def _cesta(r: list) -> tuple | None:
    """(karta, sieť, brána alebo None, poradie) z riadku /proc/net/route. Adresy sú v ňom tak, ako ich drží pamäť stroja."""
    kam, cez, maska = (ipaddress.IPv4Address(int(r[i], 16).to_bytes(4, sys.byteorder)) for i in (1, 2, 7))
    ide, cez_branu = int(r[3], 16) & 1, int(r[3], 16) & 2
    return (r[0], ipaddress.ip_network(f"{kam}/{maska}"), cez if cez_branu else None, int(r[6])) if ide else None


def _najdi(cesty: list, ciel) -> tuple:
    najdena = next((c for c in cesty if ciel in c[1]), None)
    if najdena is None:
        raise OSError(BEZ_CESTY)
    return najdena


def _meno(text: str):
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])


def _autorita(k, mena: list, teraz: datetime):
    """Podpíše len tento dom: keby sa jej kľúč stratil, cudziu stránku ním nikto nenapodobní."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    meno = _meno("Redimo Domov, autorita domácnosti")
    return (x509.CertificateBuilder().subject_name(meno).issuer_name(meno).public_key(k.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(teraz - timedelta(days=1))
            .not_valid_after(teraz + AUTORITA_PLATI)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(_ucely(podpisuje=True), critical=True)
            .add_extension(x509.NameConstraints([*map(x509.DNSName, mena), *(x509.IPAddress(s) for s in DOMACE)], None),
                           critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False)
            .sign(k, hashes.SHA256()))


def _ucely(podpisuje: bool):
    from cryptography import x509
    return x509.KeyUsage(digital_signature=not podpisuje, key_cert_sign=podpisuje, crl_sign=podpisuje, content_commitment=False,
                         key_encipherment=False, data_encipherment=False, key_agreement=False, encipher_only=False,
                         decipher_only=False)


def _server(k, ca, ca_kluc, mena: list, adresa: str, teraz: datetime):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.x509.oid import ExtendedKeyUsageOID
    return (x509.CertificateBuilder().subject_name(_meno(MENO)).issuer_name(ca.subject).public_key(k.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(teraz - timedelta(days=1))
            .not_valid_after(teraz + PLATI - timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(_ucely(podpisuje=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectAlternativeName([*map(x509.DNSName, mena), x509.IPAddress(ipaddress.ip_address(adresa))]),
                           critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_kluc.public_key()), critical=False)
            .sign(ca_kluc, hashes.SHA256()))


def _nacitaj(cesta: Path):
    from cryptography import x509
    try:
        return x509.load_pem_x509_certificate(cesta.read_bytes())
    except (OSError, ValueError):
        return None


def koniec(cert) -> datetime:
    """Staršia knižnica vracia čas bez pásma, vždy je to UTC."""
    return getattr(cert, "not_valid_after_utc", None) or cert.not_valid_after.replace(tzinfo=timezone.utc)


def _mena_servera(cert) -> list:
    """Mená, na ktoré certifikát servera platí."""
    from cryptography import x509
    try:
        return cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    except (AttributeError, ValueError, x509.ExtensionNotFound):       # certifikát ešte nie je alebo je pokazený
        return []


def _smie_podpisat(ca) -> list:
    """Mená, na ktoré autorita smie vydať certifikát."""
    from cryptography import x509
    try:
        dovolene = ca.extensions.get_extension_for_class(x509.NameConstraints).value.permitted_subtrees or []
    except (ValueError, x509.ExtensionNotFound):
        return []
    return [x.value for x in dovolene if isinstance(x, x509.DNSName)]


def _staci(cert, k, vydal, mena: list, adresa: str, teraz: datetime) -> bool:
    """Netreba nový: je od našej autority, na tento kľúč, tieto mená a túto adresu a ešte dosť dlho platí."""
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature
    if cert is None or cert.public_key() != k.public_key() or koniec(cert) - teraz < OBNOV_PRED:
        return False
    try:
        cert.verify_directly_issued_by(vydal)
        plati_na = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except (ValueError, TypeError, InvalidSignature, x509.ExtensionNotFound):
        return False
    return _mena_servera(cert) == mena and adresa in [str(a) for a in plati_na.get_values_for_type(x509.IPAddress)]


def _zapis(cesta: Path, obsah: bytes) -> None:
    novy = cesta.with_name(cesta.name + ".novy")
    novy.write_bytes(obsah)
    os.chmod(novy, 0o644)                               # certifikáty sú verejné, číta ich služba aplikácie
    os.replace(novy, cesta)


def obnov(priecinok: Path, tajne_autority: bytes, tajne_servera: bytes, adresa: str, teraz: datetime,
          vlastne: str | None = None) -> bool:
    """True, keď vznikol nový certifikát. Kľúče ostávajú vždy tie isté. `vlastne` je vlastné meno domu; None znamená, že sa teraz
    nevie, a certifikát si vtedy nechá to, ktoré už má."""
    from cryptography.hazmat.primitives import serialization as s
    if not any(ipaddress.ip_address(adresa) in siet for siet in DOMACE):
        raise ValueError("adresa nie je z domácej siete")
    ca_kluc, k = kluc(tajne_autority, "autorita"), kluc(tajne_servera, "server")
    stary = _nacitaj(priecinok / RETAZ)
    mena = [MENO, *([vlastne] if vlastne else [m for m in _mena_servera(stary) if m != MENO])]
    ca = _nacitaj(priecinok / AUTORITA)
    if (ca is None or ca.public_key() != ca_kluc.public_key() or koniec(ca) - teraz < PLATI
            or not set(mena) <= set(_smie_podpisat(ca))):
        ca = _autorita(ca_kluc, mena, teraz)
        _zapis(priecinok / AUTORITA, ca.public_bytes(s.Encoding.PEM))
    if _staci(stary, k, ca, mena, adresa, teraz):
        return False
    cert = _server(k, ca, ca_kluc, mena, adresa, teraz)
    _zapis(priecinok / RETAZ, cert.public_bytes(s.Encoding.PEM) + ca.public_bytes(s.Encoding.PEM))
    return True


def poverenie(meno: str) -> bytes:
    """Tajomstvo, ktoré podal systemd (LoadCredential)."""
    return (Path(os.environ["CREDENTIALS_DIRECTORY"]) / meno).read_bytes().strip()


def _meno_z_databazy() -> str | None:
    """Vlastné meno domu, alebo None, keď domácnosť ešte nie je založená alebo databáza nejde. Certifikát sa obnoví aj tak."""
    try:
        import kardea_app
        cislo = kardea_app.cislo_domu(kardea_app.databaza())
    except Exception as e:
        print(f"Číslo domácnosti sa teraz nedá prečítať ({type(e).__name__}), mená v certifikáte ostávajú.", file=sys.stderr)
        return None
    return vlastne_meno(cislo) if cislo else None


def main(argv: list) -> int:
    if argv != ["obnov"]:
        print("Použitie: kardea_app_cert.py obnov", file=sys.stderr)
        return 2
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import kardea_domacnost
    try:
        adresa = moja_adresa(kardea_domacnost.nacitaj().adresa("ha"))
        novy = obnov(PRIECINOK, poverenie("autorita"), poverenie("kluc"), adresa, datetime.now(timezone.utc),
                     _meno_z_databazy())
    except Exception as e:                              # text chyby by mohol obsahovať cestu k tajomstvu, stačí druh
        print(f"Certifikát domácnosti sa nepodarilo obnoviť ({type(e).__name__}).", file=sys.stderr)
        return 1
    print("Certifikát domácnosti je nový." if novy else "Certifikát domácnosti platí.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
