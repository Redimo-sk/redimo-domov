#!/usr/bin/env python3
"""HTTPS v domácej sieti: vlastná autorita domácnosti a certifikát servera aplikácie (docs/ROZHRANIE-APP.yaml, jadro/aplikacia).

  kardea_app_cert.py obnov     spúšťa redimo-domov-aplikacia-cert.timer

Oba kľúče sú odvodené z tajomstiev v trezore, preto sú po obnove certifikátu aj po výmene disku rovnaké a telefóny si nemusia
nič nastavovať znova. Tajomstvo autority dostane len tento program, nie služba, ktorá hovorí so sieťou. Von neodchádza nič.
"""
from __future__ import annotations

import ipaddress
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

MENO = "domov.local"
PRIECINOK = Path("/var/lib/redimo-app-cert")
RETAZ, AUTORITA = "server.pem", "autorita.pem"
PROC_NET, BEZ_CESTY = Path("/proc/net"), "stroj nemá cestu do domácej siete"
PLATI, OBNOV_PRED, AUTORITA_PLATI = timedelta(days=397), timedelta(days=30), timedelta(days=20 * 365)
DOMACE = tuple(ipaddress.ip_network(s) for s in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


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
    import hashlib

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


def _autorita(k, teraz: datetime):
    """Podpíše len tento dom: keby sa jej kľúč stratil, cudziu stránku ním nikto nenapodobní."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    meno = _meno("Redimo Domov, autorita domácnosti")
    return (x509.CertificateBuilder().subject_name(meno).issuer_name(meno).public_key(k.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(teraz - timedelta(days=1))
            .not_valid_after(teraz + AUTORITA_PLATI)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(_ucely(podpisuje=True), critical=True)
            .add_extension(x509.NameConstraints([x509.DNSName(MENO), *(x509.IPAddress(s) for s in DOMACE)], None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False)
            .sign(k, hashes.SHA256()))


def _ucely(podpisuje: bool):
    from cryptography import x509
    return x509.KeyUsage(digital_signature=not podpisuje, key_cert_sign=podpisuje, crl_sign=podpisuje, content_commitment=False,
                         key_encipherment=False, data_encipherment=False, key_agreement=False, encipher_only=False,
                         decipher_only=False)


def _server(k, ca, ca_kluc, adresa: str, teraz: datetime):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.x509.oid import ExtendedKeyUsageOID
    return (x509.CertificateBuilder().subject_name(_meno(MENO)).issuer_name(ca.subject).public_key(k.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(teraz - timedelta(days=1))
            .not_valid_after(teraz + PLATI - timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(_ucely(podpisuje=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(MENO), x509.IPAddress(ipaddress.ip_address(adresa))]),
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


def _staci(cert, k, vydal, adresa: str, teraz: datetime) -> bool:
    """Netreba nový: je od našej autority, na tento kľúč a túto adresu a ešte dosť dlho platí."""
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature
    if cert is None or cert.public_key() != k.public_key() or koniec(cert) - teraz < OBNOV_PRED:
        return False
    try:
        cert.verify_directly_issued_by(vydal)
        mena = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except (ValueError, TypeError, InvalidSignature, x509.ExtensionNotFound):
        return False
    return adresa in [str(a) for a in mena.get_values_for_type(x509.IPAddress)]


def _zapis(cesta: Path, obsah: bytes) -> None:
    novy = cesta.with_name(cesta.name + ".novy")
    novy.write_bytes(obsah)
    os.chmod(novy, 0o644)                               # certifikáty sú verejné, číta ich služba aplikácie
    os.replace(novy, cesta)


def obnov(priecinok: Path, tajne_autority: bytes, tajne_servera: bytes, adresa: str, teraz: datetime) -> bool:
    """True, keď vznikol nový certifikát. Kľúče ostávajú vždy tie isté."""
    from cryptography.hazmat.primitives import serialization as s
    if not any(ipaddress.ip_address(adresa) in siet for siet in DOMACE):
        raise ValueError("adresa nie je z domácej siete")
    ca_kluc, k = kluc(tajne_autority, "autorita"), kluc(tajne_servera, "server")
    ca = _nacitaj(priecinok / AUTORITA)
    if ca is None or ca.public_key() != ca_kluc.public_key() or koniec(ca) - teraz < PLATI:
        ca = _autorita(ca_kluc, teraz)
        _zapis(priecinok / AUTORITA, ca.public_bytes(s.Encoding.PEM))
    if _staci(_nacitaj(priecinok / RETAZ), k, ca, adresa, teraz):
        return False
    cert = _server(k, ca, ca_kluc, adresa, teraz)
    _zapis(priecinok / RETAZ, cert.public_bytes(s.Encoding.PEM) + ca.public_bytes(s.Encoding.PEM))
    return True


def poverenie(meno: str) -> bytes:
    """Tajomstvo, ktoré podal systemd (LoadCredential)."""
    return (Path(os.environ["CREDENTIALS_DIRECTORY"]) / meno).read_bytes().strip()


def main(argv: list) -> int:
    if argv != ["obnov"]:
        print("Použitie: kardea_app_cert.py obnov", file=sys.stderr)
        return 2
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import kardea_domacnost
    try:
        adresa = moja_adresa(kardea_domacnost.nacitaj().adresa("ha"))
        novy = obnov(PRIECINOK, poverenie("autorita"), poverenie("kluc"), adresa, datetime.now(timezone.utc))
    except Exception as e:                              # text chyby by mohol obsahovať cestu k tajomstvu, stačí druh
        print(f"Certifikát domácnosti sa nepodarilo obnoviť ({type(e).__name__}).", file=sys.stderr)
        return 1
    print("Certifikát domácnosti je nový." if novy else "Certifikát domácnosti platí.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
