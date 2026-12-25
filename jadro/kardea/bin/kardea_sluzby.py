#!/usr/bin/env python3
"""Pripojené služby v domácej sieti (docs/SLUZBY.md): spojenie medzi nimi a Home Assistantom.

  kardea_sluzby.py sluzba      spúšťa redimo-domov-sluzby.service
  kardea_sluzby.py popis       na vstupe {"adresa"}; prečíta popis služby a odtlačok jej kľúča
  kardea_sluzby.py over        na vstupe {"adresa", "odtlacok", "kod"}; služba dokáže, že kód na jej obrazovke pozná
  kardea_sluzby.py ziadost     na vstupe {"meno", "veta"}; správca pripojenie potvrdí alebo zamietne v telefóne
  kardea_sluzby.py dokonci     na vstupe {"adresa", "odtlacok", "kod", "kluc"}; služba dostane svoj kľúč

Dom sa službe ozýva sám, ona sa k nemu nepripája. Hovorí sa len po domácej sieti a len s tým, kto sa preukáže kľúčom, ktorého
odtlačok si dom zapamätal pri pripojení. Skôr než sa preukáže, neodíde mu nič. Každá odpoveď má strop veľkosti aj času.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import itertools
import json
import os
import queue
import re
import secrets
import socket
import ssl
import struct
import sys
import threading
import time
from concurrent.futures import Future, TimeoutError as Cakanie
from pathlib import Path

STROM = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(STROM / "jadro" / "homeassistant" / "custom_components" / "redimo_domov"), str(STROM / "jadro" / "kardea" / "bin")]

import kardea_app_cert as cert  # noqa: E402
import kardea_app_mdns as mdns  # noqa: E402
import sluzba_popis as sp  # noqa: E402

STAV = Path("/var/lib/redimo-sluzby/stav.json")
PORT = 8443
POPIS, PAROVANIE, STAV_SLUZBY, POVEL = "/.well-known/redimo-sluzba.json", "/redimo/v1/parovanie", "/redimo/v1/stav", "/redimo/v1/povel"
HLAVICKA_NAJVIAC = 8 * 1024
CAS, CAS_POVELU, CAS_HLADANIA, CAS_KANDIDATA = 5, 8, 3, 2           # sekúnd na celú odpoveď, nie na jej časť
INTERVAL = 15                                   # ako často sa dom pýta na stav
VYPADOK = 3                                     # koľko neúspechov za sebou je výpadok
HLADAJ_ZNOVA = 60                               # sekúnd medzi hľadaním na inej adrese
OBNOVENE = 3600                                 # po hodine bez výpadku sa o ďalšom zase povie
POPIS_ZNOVA = 3600
POVEL_PLATI = 10                                # starší povel sa už nevykoná, človek naňho medzitým zabudol
UPOZORNENI_ZA_HODINU, FRONTA = 6, 20
NAJVIAC_KANDIDATOV = 16
TYP = "_redimo-sluzba._tcp.local"
SRV, PTR = 33, 12
KOD = re.compile(r"[A-HJ-NP-Z2-9]{12}")
HEX = re.compile(r"[0-9a-f]{64}")


class Chyba(Exception):
    """Text je pre človeka a neopakuje nič z toho, čo poslala druhá strana."""
    dovod = "neozyva_sa"


class Nedostupna(Chyba):
    """Služba neodpovedala včas alebo vôbec. Pri povele to neznamená, že ho nevykonala."""


class InyKluc(Chyba):
    dovod = "kluc"


class ZlaOdpoved(Chyba):
    dovod = "odpoved"


class NepoznaDom(ZlaOdpoved):
    """Služba odmietla kľúč domu, napríklad po obnovení zo starej zálohy."""
    dovod = "nepozna_dom"


# --- spojenie so službou ---------------------------------------------------------------------------------------------------


def domaca(adresa: str) -> tuple:
    """(IP, port) z „192.0.2.10“, „192.0.2.10:8443“ alebo „https://…“. Len číselná adresa z domácej siete."""
    m = re.fullmatch(r"(?:https://)?([0-9]{1,3}(?:\.[0-9]{1,3}){3})(?::([0-9]{1,5}))?/?", str(adresa).strip())
    try:
        ip, port = ipaddress.IPv4Address(m[1]), int(m[2] or PORT)
    except (TypeError, ValueError):
        raise Chyba("Adresu služby zadajte číslami, tak ako ju ukazuje jej obrazovka, napríklad 192.0.2.10:8443.") from None
    if not any(ip in siet for siet in cert.DOMACE) or not 0 < port < 65536:
        raise Chyba("Táto adresa nie je v domácej sieti. Pripojiť sa dá len služba, ktorá beží u vás doma.")
    return str(ip), port


def _tls() -> ssl.SSLContext:
    """Certifikát si služba vydala sama, preto o nej rozhoduje odtlačok kľúča, nie autorita."""
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.check_hostname, c.verify_mode, c.minimum_version = False, ssl.CERT_NONE, ssl.TLSVersion.TLSv1_2
    return c


def odtlacok_certifikatu(der: bytes) -> str:
    from cryptography import x509
    try:
        return cert.odtlacok(x509.load_der_x509_certificate(der).public_key())
    except Exception:                                   # knižnica má na chybný certifikát viac druhov výnimiek
        raise ZlaOdpoved("Certifikát služby sa nedá prečítať.") from None


def _telo(data: bytes, strop: int) -> bytes | None:
    """Telo úplnej odpovede, None, kým nie je celá. Presmerovanie ani iný kód než 200 dom nenasleduje."""
    hlavicka, je, telo = data.partition(b"\r\n\r\n")
    if len(hlavicka) > HLAVICKA_NAJVIAC:
        raise ZlaOdpoved("Služba poslala priveľkú hlavičku.")
    if not je:
        return None
    prvy, *riadky = hlavicka.split(b"\r\n")
    m = re.fullmatch(rb"HTTP/1\.[01] ([0-9]{3})(?: [ -~]*)?", prvy)
    if m and m[1] == b"401":
        raise NepoznaDom("Služba tento dom nepozná.")
    if not m or m[1] != b"200":
        raise ZlaOdpoved("Služba požiadavku odmietla." if m else "Na tejto adrese neodpovedá služba pre Redimo Domov.")
    dlzky = [r.partition(b":")[2].strip() for r in riadky if r.partition(b":")[0].strip().lower() == b"content-length"]
    if len(dlzky) != 1 or not re.fullmatch(rb"[0-9]{1,9}", dlzky[0]):
        raise ZlaOdpoved("Služba nepovedala, aká dlhá je jej odpoveď.")
    if int(dlzky[0]) > strop:
        raise ZlaOdpoved(f"Odpoveď služby je väčšia než {strop // 1024} KiB.")
    return telo[:int(dlzky[0])] if len(telo) >= int(dlzky[0]) else None


def poziadaj(adresa: str, cesta: str, udaje: dict | None = None, *, odtlacok: str | None = None, kluc: str | None = None,
             strop: int = sp.ODPOVED_NAJVIAC, cas: float = CAS) -> tuple:
    """(odpoveď, odtlačok kľúča). Kľúč domu a údaje odídu, až keď sa druhá strana preukázala známym kľúčom."""
    ip, port = domaca(adresa)
    koniec = time.monotonic() + cas

    def zostava() -> float:
        if (z := koniec - time.monotonic()) <= 0:
            raise TimeoutError
        return z
    telo = b"" if udaje is None else json.dumps(udaje, ensure_ascii=False).encode()
    hlavicky = [f"{'GET' if udaje is None else 'POST'} {cesta} HTTP/1.0", f"Host: {ip}:{port}", "Accept: application/json"]
    hlavicky += ["Content-Type: application/json", f"Content-Length: {len(telo)}"] if udaje is not None else []
    hlavicky += [f"Authorization: Redimo {kluc}"] if kluc else []
    try:
        with socket.create_connection((ip, port), timeout=zostava()) as s:
            s.settimeout(zostava())
            with _tls().wrap_socket(s) as t:
                je = odtlacok_certifikatu(t.getpeercert(binary_form=True) or b"")
                if odtlacok is not None and not hmac.compare_digest(je, odtlacok):
                    raise InyKluc("Na tejto adrese sa hlási zariadenie s iným kľúčom, nič som mu neposlala.")
                t.settimeout(zostava())
                t.sendall("\r\n".join(hlavicky).encode("ascii") + b"\r\n\r\n" + telo)
                data = b""
                while (von := _telo(data, strop)) is None:
                    t.settimeout(zostava())
                    if not (kus := t.recv(4096)):
                        raise ZlaOdpoved("Služba spojenie prerušila uprostred odpovede.")
                    data += kus
    except OSError:                                     # aj časový strop a chyba TLS
        raise Nedostupna("Služba neodpovedala. Skontrolujte, či je zapnutá a na tej istej sieti.") from None
    try:
        return sp.nacitaj(von, strop), je
    except sp.ZlyPopis as e:
        raise ZlaOdpoved(str(e)) from None


# --- hľadanie na inej adrese (mDNS, RFC 6762 a 6763) ---------------------------------------------------------------------------


def otazka_mdns() -> bytes:
    return struct.pack("!6H", 0, 0, 1, 0, 0, 0) + mdns.zakoduj(TYP) + struct.pack("!2H", PTR, mdns.IN)


def porty_z_odpovede(sprava: bytes) -> list:
    """Porty, na ktorých odosielateľ ponúka službu pre Redimo Domov."""
    _, priznaky, otazok, *zaznamov = struct.unpack_from("!6H", sprava)
    if not priznaky & 0x8000 or otazok + sum(zaznamov) > 64:
        return []
    i, porty = 12, []
    for _ in range(otazok):
        _, i = mdns._meno(sprava, i)
        i += 4
    for _ in range(sum(zaznamov)):
        meno, i = mdns._meno(sprava, i)
        typ, _, _, dlzka = struct.unpack_from("!2HIH", sprava, i)
        i += 10
        if typ == SRV and dlzka >= 7 and meno.endswith("." + TYP):
            porty.append(struct.unpack_from("!H", sprava, i + 4)[0])
        i += dlzka
    return porty


def najdi(cas: float = CAS_HLADANIA) -> list:
    """Adresy služieb, ktoré sa v sieti práve ozvali. Je to len nápoveda, o tom, ktorá je naša, rozhodne odtlačok kľúča."""
    von, koniec = [], time.monotonic() + cas
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            s.sendto(otazka_mdns(), (str(mdns.SKUPINA), mdns.PORT))
            while (zostava := koniec - time.monotonic()) > 0 and len(von) < NAJVIAC_KANDIDATOV:
                s.settimeout(zostava)
                sprava, (ip, *_) = s.recvfrom(9000)
                try:
                    von += [a for port in porty_z_odpovede(sprava) if (a := f"{ip}:{port}") not in von and domaca(a)]
                except (struct.error, IndexError, ValueError, Chyba):
                    continue                            # správa, ktorá nie je mDNS, alebo cudzia sieť
    except OSError:                                     # ticho alebo sieť práve nejde
        pass
    return von[:NAJVIAC_KANDIDATOV]


# --- pripojenie kódom z obrazovky ------------------------------------------------------------------------------------------------


def uprav_kod(text) -> str:
    kod = re.sub(r"[\s-]", "", str(text)).upper()
    if not KOD.fullmatch(kod):
        raise Chyba("Kód má 12 znakov, písmená a číslice bez O, I, nuly a jednotky. Opíšte ho znova z obrazovky služby.")
    return kod


def dokaz(kod: str, kto: str, odtlacok: str, nahoda_domu: str, nahoda_sluzby: str, kluc: str = "") -> str:
    """Kto pozná kód, dokáže to bez toho, aby ho povedal. Odtlačok kľúča je súčasťou dôkazu, preto sa medzi dom a službu nikto
    nevloží: na jeho certifikát by dôkaz nesedel."""
    casti = ["redimo-sluzba/v1", kto, odtlacok, nahoda_domu, nahoda_sluzby, hashlib.sha256(kluc.encode()).hexdigest() if kluc else ""]
    return hmac.new(kod.encode(), "\n".join(casti).encode(), hashlib.sha256).hexdigest()


def sparuj(adresa: str, odtlacok: str, kod: str, kluc: str | None = None) -> None:
    """Služba najprv dokáže, že kód je na jej obrazovke. Až potom dostane dôkaz domu a kľúč; bez `kluc` sa len overí."""
    kod, nahoda = uprav_kod(kod), secrets.token_hex(32)
    try:
        x, _ = poziadaj(adresa, PAROVANIE, {"krok": "zaciatok", "nahoda_domu": nahoda}, odtlacok=odtlacok)
    except ZlaOdpoved:
        raise Chyba("Služba teraz párovanie neprijíma. Zobrazte na nej nový kód a skúste to znova.") from None
    jej, jej_dokaz = x.get("nahoda_sluzby"), x.get("dokaz")
    if set(x) != {"nahoda_sluzby", "dokaz"} or not all(isinstance(h, str) and HEX.fullmatch(h) for h in (jej, jej_dokaz)):
        raise Chyba("Služba na párovanie odpovedala inak, než sa dohodlo. Povedzte to jej autorovi.")
    if not hmac.compare_digest(jej_dokaz, dokaz(kod, "sluzba", odtlacok, nahoda, jej)):
        raise Chyba("Kód nesedí. Opíšte ho znova z obrazovky služby, ktorú pripájate.")
    if kluc is None:
        return
    try:
        x, _ = poziadaj(adresa, PAROVANIE, {"krok": "koniec", "nahoda_sluzby": jej, "kluc": kluc,
                                            "dokaz": dokaz(kod, "dom", odtlacok, nahoda, jej, kluc)}, odtlacok=odtlacok)
    except ZlaOdpoved:
        x = {}
    if x != {"ok": True}:
        raise Chyba("Služba kľúč od domu neprijala, možno kód medzitým vypršal. Zobrazte na nej nový a skúste to znova.")


def precitaj_popis(adresa: str, odtlacok: str | None = None) -> tuple:
    """(overený popis, odtlačok kľúča)"""
    x, je = poziadaj(adresa, POPIS, odtlacok=odtlacok, strop=sp.POPIS_NAJVIAC)
    return sp.over_popis(x), je


# --- jedna pripojená služba -------------------------------------------------------------------------------------------------------


class Pripojena:
    """`zaznam` je to, čo schválil správca. `ulozene` prežije reštart: posledná adresa a čo už dom o službe povedal."""

    def __init__(self, zaznam: dict, kluc: str | None, ulozene: dict | None = None, hodiny=time.monotonic, hladaj=najdi):
        self.z, self._kluc, self._hodiny, self._hladaj = zaznam, kluc, hodiny, hladaj
        self.popis, u = zaznam["popis"], ulozene if (ulozene or {}).get("odtlacok") == zaznam["odtlacok"] else {}
        self.adresa = u.get("adresa") or zaznam["adresa"]
        self.posledne, self.povedane, self.zmena = u.get("posledne"), list(u.get("povedane") or ()), u.get("zmena")
        self.fronta = [tuple(o) for o in u.get("fronta") or ()][:FRONTA]
        self.spojena, self.dovod, self.verzia, self.zdravie, self.stavy = False, None, None, None, {}
        self.povely: set = set()
        self._zlyhani, self._hladaj_o, self._popis_o, self._dobre_od, self._upozornenia = 0, 0.0, 0.0, None, []

    def ulozene(self) -> dict:
        return {"odtlacok": self.z["odtlacok"], "adresa": self.adresa, "posledne": self.posledne, "povedane": self.povedane,
                "zmena": self.zmena, "fronta": self.fronta}

    def snimka(self) -> dict:
        """Čo o službe vie Home Assistant."""
        return {"spojena": self.spojena, "dovod": self.dovod, "verzia": self.verzia, "povely": sorted(self.povely),
                "zdravie": self.zdravie if self.spojena else None, "stavy": self.stavy if self.spojena else {}}

    def _volaj(self, cesta: str, udaje: dict, cas: float = CAS) -> dict:
        return poziadaj(self.adresa, cesta, udaje, odtlacok=self.z["odtlacok"], kluc=self._kluc, cas=cas)[0]

    def obehni(self, signaly: dict) -> None:
        """Jedna otázka na stav. Službe sa povie len to, čo jej správca dovolil, a len keď to dom práve vie."""
        if not self._kluc:
            self.spojena, self.dovod = False, "trezor"
            return
        dom = {s: signaly[s] for s in self.z["signaly"] if s in signaly}
        for _ in range(2):                              # druhý raz len vtedy, keď sa práve našla na inej adrese
            try:
                if self._hodiny() >= self._popis_o:
                    self._over_popis()
                stav = sp.over_stav(self.popis, self._volaj(STAV_SLUZBY, {"dom": dom}))
            except (Chyba, sp.ZlyPopis) as e:
                if not self._zlyhala(getattr(e, "dovod", "odpoved")):
                    return
            else:
                self._ozvala_sa(stav)
                return

    def _over_popis(self) -> None:
        """Služba sa mohla aktualizovať. Platí ďalej len to, čo správca schválil a čo sa v nej nezmenilo."""
        zivy, _ = precitaj_popis(self.adresa, self.z["odtlacok"])
        if zivy["meno"] != self.popis["meno"]:
            raise ZlaOdpoved("Služba si zmenila meno.")
        self._popis_o, self.verzia, self.povely = self._hodiny() + POPIS_ZNOVA, zivy["verzia"], sp.spolocne(self.popis, zivy)
        if sp.rovnaky(self.popis, zivy):
            self.zmena = None
            return
        znak = hashlib.sha256(json.dumps({**zivy, "verzia": ""}, sort_keys=True).encode()).hexdigest()
        if znak != self.zmena:
            self.zmena = znak
            self._povedz("zmena")

    def _zlyhala(self, dovod: str) -> bool:
        """True, keď sa práve našla inde a oplatí sa skúsiť to hneď znova."""
        self._zlyhani, self._dobre_od, self._popis_o = self._zlyhani + 1, None, 0.0
        if (dovod == "kluc" or dovod == "neozyva_sa" and self._zlyhani > 1) and self._hodiny() >= self._hladaj_o:
            self._hladaj_o = self._hodiny() + HLADAJ_ZNOVA
            if self._nasla_sa():
                return True
        if dovod == "kluc" or self._zlyhani >= VYPADOK:
            self.spojena, self.dovod = False, dovod
            druh = "kluc" if dovod == "kluc" else "vypadok"
            if druh not in self.povedane:
                self.povedane.append(druh)
                self._povedz(druh)
        return False

    def _nasla_sa(self) -> bool:
        for adresa in self._hladaj():
            if adresa == self.adresa:
                continue
            try:
                poziadaj(adresa, POPIS, odtlacok=self.z["odtlacok"], strop=sp.POPIS_NAJVIAC, cas=CAS_KANDIDATA)
            except Chyba:
                continue
            self.adresa = adresa
            return True
        return False

    def _ozvala_sa(self, stav: dict) -> None:
        teraz = self._hodiny()
        self._zlyhani, self.spojena, self.dovod = 0, True, None
        self.zdravie, self.stavy = stav["zdravie"], stav["stavy"]
        self._dobre_od = teraz if self._dobre_od is None else self._dobre_od
        if self.povedane and teraz - self._dobre_od >= OBNOVENE:
            self.povedane = []
        cisla = [u["cislo"] for u in stav["upozornenia"]]
        if self.posledne is None:                       # čo sa stalo pred pripojením, domácnosť nezaujíma
            self.posledne = max(cisla, default=0)
        for u in stav["upozornenia"]:
            if u["cislo"] <= self.posledne:
                continue
            self.posledne = u["cislo"]
            self._upozornenia = [t for t in self._upozornenia if teraz - t < 3600]
            if len(self._upozornenia) < UPOZORNENI_ZA_HODINU:
                self._upozornenia.append(teraz)
                self._povedz("upozornenie", u["veta"])

    def _povedz(self, co: str, veta: str | None = None) -> None:
        self.fronta = [*self.fronta, (co, veta)][-FRONTA:]

    def povel(self, meno: str, polia: dict) -> dict:
        """Povel sa nikdy neopakuje: po časovom strope sa nevie, či ho služba nevykonala."""
        if not self.spojena:
            return {"ok": False, "dovod": "neozyva_sa"}
        p = sp.povel(self.popis, meno)
        try:
            if p is None or meno not in self.povely:
                raise sp.ZlaHodnota
            polia = sp.over_hodnoty(p, polia)
        except sp.ZlaHodnota:
            return {"ok": False, "dovod": "povel"}
        try:
            o = sp.over_odpoved(self.popis, self._volaj(POVEL, {"povel": meno, "polia": polia}, CAS_POVELU))
        except InyKluc:
            return {"ok": False, "dovod": "neozyva_sa"}
        except (Chyba, sp.ZlyPopis) as e:
            return {"ok": False, "dovod": "nestihla" if isinstance(e, Nedostupna) else getattr(e, "dovod", "odpoved")}
        return {"ok": o["ok"], "dovod": None if o["ok"] else "odmietla", **({"veta": o["veta"]} if o["veta"] else {})}


class Obsluha(threading.Thread):
    """Každá služba má vlastné vlákno, preto pomalá služba nezdrží ostatné ani dom."""

    def __init__(self, sluzba: Pripojena, dom, interval: float = INTERVAL):
        super().__init__(name=sluzba.z["meno"], daemon=True)
        self.s, self._dom, self._interval, self._rad = sluzba, dom, interval, queue.Queue(maxsize=8)

    def hned(self) -> None:
        """Zmenilo sa niečo, čo sa služba smie dozvedieť."""
        if self._rad.empty():                           # inak sa opýta hneď po povele, ktorý už čaká
            self._pridaj(None)

    def povel(self, cislo: int, meno: str, polia: dict) -> None:
        if not self._pridaj((time.monotonic(), cislo, meno, polia)):
            self._dom.posli("sluzby_odpoved", cislo=cislo, ok=False, dovod="neskoro")

    def _pridaj(self, praca) -> bool:
        try:
            self._rad.put_nowait(praca)
            return True
        except queue.Full:
            return False

    def run(self) -> None:
        while True:
            try:
                self._raz()
            except Exception as e:                      # chyba pri jednej službe nezastaví ani ju, ani ostatné
                print(f"Služby: obsluha zlyhala ({type(e).__name__}).", file=sys.stderr, flush=True)
                time.sleep(self._interval)

    def _raz(self) -> None:
        self.s.obehni(self._dom.signaly)
        self.ohlas()
        try:
            praca = self._rad.get(timeout=self._interval)
        except queue.Empty:
            return
        if praca:
            self.vykonaj(*praca)

    def vykonaj(self, kedy: float, cislo: int, meno: str, polia: dict) -> None:
        stary = time.monotonic() - kedy > POVEL_PLATI
        self._dom.posli("sluzby_odpoved", cislo=cislo, **({"ok": False, "dovod": "neskoro"} if stary else self.s.povel(meno, polia)))

    def ohlas(self) -> None:
        self._dom.stav(self.s)
        while self.s.fronta:
            co, veta = self.s.fronta[0]
            if not self._dom.posli("sluzby_oznam", caka=True, sluzba=self.s.z["meno"], co=co, **({"veta": veta} if veta else {})):
                return                                  # Home Assistant práve nejde, povie sa to neskôr
            self.s.fronta = self.s.fronta[1:]
            self._dom.stav(self.s)


# --- spojenie s Home Assistantom ------------------------------------------------------------------------------------------------------


TIK, PAUZA, STAV_ZNOVA = 20, 5, 60


def prihlas(ws, token: str) -> None:
    json.loads(ws.recv(timeout=TIK))                    # auth_required
    ws.send(json.dumps({"type": "auth", "access_token": token}))
    if json.loads(ws.recv(timeout=TIK)).get("type") != "auth_ok":
        raise Chyba("Home Assistant token domu neprijal. Spustite krok 04-ha.")


class Dom:
    """`pripoj()` vráti otvorený WebSocket so `send`, `recv(timeout)` a `close`."""

    def __init__(self, zoznam: list, kluce: dict, pripoj, token: str, cesta: Path = STAV):
        self._pripoj, self._token, self._cesta = pripoj, token, cesta
        ulozene = self._nacitaj()
        self.signaly, self.ha, self._ws, self._cakaju = {}, False, None, {}
        self._cisla, self._zamok, self._na_disk = itertools.count(1), threading.Lock(), threading.Lock()
        self._poslane, self._zapisane = {}, (None, 0.0)
        self.obsluhy = {z["meno"]: Obsluha(Pripojena(z, kluce.get(z["meno"]), ulozene.get(z["meno"])), self) for z in zoznam}

    def _nacitaj(self) -> dict:
        try:
            x = json.loads(self._cesta.read_text(encoding="utf-8"))["ulozene"]
            return {m: u for m, u in x.items() if isinstance(u, dict)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}

    def zapis(self) -> None:
        """Stav pre kontrolu a na čom sa má po reštarte pokračovať. Plný disk služby nezastaví."""
        with self._na_disk:
            o = {m: b.s for m, b in self.obsluhy.items()}
            x = {"ha": self.ha, "sluzby": {m: {**s.snimka(), "adresa": s.adresa, "zmena": bool(s.zmena)} for m, s in o.items()},
                 "ulozene": {m: s.ulozene() for m, s in o.items()}}
            if x == self._zapisane[0] and time.monotonic() - self._zapisane[1] < STAV_ZNOVA:
                return
            self._zapisane = x, time.monotonic()
            novy = self._cesta.with_name(self._cesta.name + ".novy")
            try:
                novy.write_text(json.dumps({"tep": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **x}, ensure_ascii=False) + "\n",
                                encoding="utf-8")
                os.replace(novy, self._cesta)
            except OSError as e:
                print(f"Služby: stav sa nedá zapísať ({type(e).__name__}).", file=sys.stderr, flush=True)

    def stav(self, s: Pripojena) -> None:
        meno, snimka = s.z["meno"], s.snimka()
        poslane, kedy = self._poslane.get(meno, (None, 0.0))
        if (snimka != poslane or time.monotonic() - kedy >= STAV_ZNOVA) and self.posli("sluzby_stav", sluzba=meno, stav=snimka):
            self._poslane[meno] = snimka, time.monotonic()
        self.zapis()

    def posli(self, typ: str, caka: bool = False, **polia) -> bool:
        """True, keď správa odišla, a s `caka`, až keď ju Home Assistant prijal."""
        odpoved = Future()
        with self._zamok:                               # čísla príkazov musia na spojení rásť
            if self._ws is None or not self.ha:
                return False
            id = next(self._cisla)
            self._cakaju[id] = odpoved
            try:
                self._ws.send(json.dumps({"id": id, "type": f"redimo_domov/{typ}", **polia}, ensure_ascii=False))
            except Exception:                           # spojenie práve padlo, čítacie vlákno sa pripojí znova
                self._cakaju.pop(id, None)
                return False
        try:
            return not caka or odpoved.result(10).get("success") is True
        except Cakanie:
            return False

    def _prijmi(self, m: dict) -> None:
        if m.get("type") != "event":
            if hotovo := self._cakaju.pop(m.get("id"), None):
                hotovo.set_result(m)
            return
        u = m["event"]
        if u.get("co") == "signaly":
            self.signaly = {s: h for s, h in u["signaly"].items() if s in sp.SIGNALY and type(h) is bool}
            for b in self.obsluhy.values():
                b.hned()
        elif u.get("co") == "povel" and u.get("sluzba") in self.obsluhy:
            self.obsluhy[u["sluzba"]].povel(u["cislo"], u["povel"], u["polia"])

    def drz_spojenie(self) -> None:
        """Jedno spojenie, kým trvá. Skončí hneď po ohlásení, keď žiadna služba pripojená nie je."""
        ws = self._pripoj()
        try:
            prihlas(ws, self._token)
            self._cisla, self._cakaju, self._poslane = itertools.count(2), {}, {}
            ws.send(json.dumps({"id": 1, "type": "redimo_domov/sluzby", "sluzby": [
                {"popis": b.s.popis, "signaly": b.s.z["signaly"]} for b in self.obsluhy.values()]}, ensure_ascii=False))
            ticho = False
            while True:
                try:
                    m = json.loads(ws.recv(timeout=TIK))
                    ticho = False
                except TimeoutError:
                    if ticho:
                        return
                    ticho = True
                    with self._zamok:
                        ws.send(json.dumps({"id": next(self._cisla), "type": "ping"}))
                    continue
                if m.get("id") == 1 and m.get("type") == "result":
                    if not m.get("success"):
                        raise Chyba("Integrácia Redimo Domov v Home Assistante služby nepozná. Spustite krok 08-hlas.")
                    if not self.obsluhy:
                        return
                    self._ws, self.ha = ws, True
                    for b in self.obsluhy.values():     # nech Home Assistant nečaká na stav do ďalšej otázky
                        b.hned()
                else:
                    self._prijmi(m)
        finally:
            self.ha, self._ws, self.signaly = False, None, {}       # o dome teraz nevieme nič, služba sa nedozvie nič
            ws.close()

    def bez(self) -> None:
        for b in self.obsluhy.values():
            b.start()
        povedane = None
        while True:
            dovod = "spojenie skončilo"
            try:
                self.drz_spojenie()
            except Exception as e:                      # Home Assistant sa reštartuje, aktualizuje alebo odmietol token
                dovod = str(e) if isinstance(e, Chyba) else type(e).__name__
            else:
                if not self.obsluhy:
                    self.zapis()
                    return
            self.zapis()
            if dovod != povedane:
                povedane = dovod
                print(f"Služby: nie som spojený s Home Assistantom ({dovod}), skúšam to ďalej.", file=sys.stderr, flush=True)
            time.sleep(PAUZA)


# --- príkazy -----------------------------------------------------------------------------------------------------------------------------


def _pripoj_ha():
    import kardea_domacnost
    from kardea_app_ha import webova_zasuvka
    adresa = kardea_domacnost.nacitaj().adresa("ha")
    return lambda: webova_zasuvka(adresa)


def sluzba() -> int:
    try:
        zoznam = json.loads(cert.poverenie("sluzby"))["sluzby"]
        for z in zoznam:
            z["popis"] = sp.over_popis(z["popis"])
        dom = Dom(zoznam, json.loads(cert.poverenie("kluce")), _pripoj_ha(), cert.poverenie("ha_token").decode("ascii"))
    except Exception as e:                              # text chyby by mohol obsahovať cestu k tajomstvu
        print(f"Pripojené služby sa nespustili ({type(e).__name__}). Spustite krok 17-sluzby.", file=sys.stderr)
        return 1
    dom.bez()
    return 0


def _popis(v: dict) -> dict:
    popis, odtlacok = precitaj_popis(v["adresa"])
    ip, port = domaca(v["adresa"])
    return {"adresa": f"{ip}:{port}", "popis": popis, "odtlacok": odtlacok, "vety": sp.zhrnutie(popis),
            "chce": [{"meno": s, "co": sp.SIGNALY[s]} for s in popis["chce"]]}


def _over(v: dict) -> dict:
    sparuj(v["adresa"], v["odtlacok"], v["kod"])
    return {"vety": []}


def _dokonci(v: dict) -> dict:
    sparuj(v["adresa"], v["odtlacok"], v["kod"], v["kluc"])
    return {"vety": []}


def _ziadost(v: dict, pripoj=None, token: str | None = None) -> dict:
    ws = (pripoj or _pripoj_ha())()
    try:
        prihlas(ws, token or cert.poverenie("ha_token").decode("ascii"))
        ws.send(json.dumps({"id": 1, "type": "redimo_domov/sluzby_ziadost", "meno": v["meno"], "veta": v["veta"]}, ensure_ascii=False))
        koniec = time.monotonic() + 330                 # žiadosť v telefóne platí päť minút
        while True:
            m = json.loads(ws.recv(timeout=max(1, koniec - time.monotonic())))
            if m.get("id") == 1:
                break
    finally:
        ws.close()
    if not m.get("success"):
        raise Chyba("Integrácia Redimo Domov v Home Assistante služby nepozná. Spustite krok 08-hlas.")
    if m["result"].get("ok") is not True:
        raise Chyba(m["result"].get("veta") or "Správca pripojenie nepotvrdil.")
    return {"vety": []}


PRIKAZY = {"popis": _popis, "over": _over, "ziadost": _ziadost, "dokonci": _dokonci}


def main(argv: list) -> int:
    if argv == ["sluzba"]:
        return sluzba()
    if len(argv) != 1 or argv[0] not in PRIKAZY:
        print("Použitie: kardea_sluzby.py sluzba | popis | over | ziadost | dokonci", file=sys.stderr)
        return 2
    kod = 0
    try:
        von = PRIKAZY[argv[0]](json.load(sys.stdin))
    except (Chyba, sp.ZlyPopis) as e:
        kod, von = 1, {"vety": [str(e)]}
    except Exception as e:                              # text chyby by mohol niesť údaj, preto len jej druh
        kod, von = 1, {"vety": [f"Nepodarilo sa to dokončiť ({type(e).__name__}). Skúste to o chvíľu znova."]}
    print(json.dumps(von, ensure_ascii=False))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
