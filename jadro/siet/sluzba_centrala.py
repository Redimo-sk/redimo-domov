#!/usr/bin/env python3
"""Služby centrály (docs/CENTRALA.md). Každá beží ako samostatný proces, v domácnosti nikdy žiadna.

  sluzba_centrala.py podpis            drží kľúče a nemá sieť; podpisuje len vedeniu cez miestnu zásuvku
  sluzba_centrala.py uzly              jediná je na internete: POST /siet/v1/vymena a rozhovory cez relé; pracovný kľúč nevidí
  sluzba_centrala.py portal            volania Redimo ID, len vnútorná adresa a certifikát portálu
  sluzba_centrala.py kolo              každých desať minút: uzávierka, tep, kontrola úsekov; potom skončí a uvoľní pamäť
  sluzba_centrala.py stav              prehľad pre človeka

Len na príkaz človeka v termináli:
  sluzba_centrala.py zaloz             prvá uzávierka novej siete
  sluzba_centrala.py prevezmi SUBOR    vedenie podľa poverenia od hlavného kľúča
  sluzba_centrala.py potvrd-stav       človek ručí, že databáza nie je zo zálohy; keď sa v malej sieti uzly nemajú ako ozvať
  sluzba_centrala.py vydaj-znova N     preukazy platné pri uzávierke N, keď pracovný kľúč niekto zneužil
  sluzba_centrala.py preukaz SUBOR     preukaz bez hlasu pre uzol záložnej centrály
  sluzba_centrala.py rele SUBOR CIEL   nový zoznam relé do siet.json ďalšieho vydania
  sluzba_centrala.py vydanie PRIECINOK oznámi sieti podpísané hlavné vydanie, domy ho odvtedy nasadzujú postupne
  sluzba_centrala.py zastav VERZIA DOVOD | pust VERZIA         zastaví nasadzovanie, alebo ho pustí ďalej

Nastavenie je v /etc/redimo-centrala/nastavenie.json. Návratový kód: 0 v poriadku, 1 chyba, 2 zlé použitie, 3 na niečo sa čaká.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import importlib.util
import ipaddress
import json
import os
import re
import ssl
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qsl

if __package__ in (None, ""):               # spustené ako súbor, balík je o priečinok vyššie
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from siet import centrala as ce
from siet import hodnotenie as ho
from siet import podpisovac as po
from siet import ponuka as pn
from siet import preukaz as pr
from siet import sklad as sk
from siet import sluzba_siet as sl
from siet import spojenie as sp
from siet import useky as us
from siet import vetva as ve
from siet import vymena as vy
from siet import zapis
from siet.zapis import ChybaSiete, proto

REPO = Path(__file__).resolve().parents[2]
NASTAVENIE = "/etc/redimo-centrala/nastavenie.json"
SOKET = "/run/redimo-centrala-podpis/soket"
HLAVNA = Path("/etc/redimo-centrala/hlavna.bundle")            # z posledného vydania, má ju rovnakú každý dom
STAV, STAV_UZLOV = Path("/var/lib/redimo-centrala"), "/var/lib/redimo-centrala-uzly/stav.json"
VEDENIE, UZLY = "redimo-centrala", "redimo-centrala-uzly"       # používatelia stroja aj databázy

MAX_HLAVICKY = 16 * 1024
CAS_VOLANIA = 30                # sekúnd na celé volanie vrátane čítania
MAX_PORTAL, MAX_ODPOVED = 64 * 1024, 4 * 1024 * 1024
ZA_MINUTU = 300                 # volaní z portálu
STRANA = 200                    # položiek v jednej odpovedi
MAX_ROZDIEL, MAX_ROZDIELOV = 64 * 1024, 1024 * 1024
PRENOS_DENNE, MIESTO = 20 * 1024 ** 3, 30 * 1024 ** 3
ODPOVEDI = 200                  # potvrdení po spustení, viac ich netreba; člena rady sa pýta vždy

# Čo je v cudzom texte neviditeľné alebo obracia smer písma, posudzovateľ uvidí ako kód znaku.
_SKRYTE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


def _chyba(dovod, text):
    raise ChybaSiete(dovod, text)


# --- HTTPS so stropmi ------------------------------------------------------------------------------------------------


class ZlaPoziadavka(Exception):
    def __init__(self, stav: int):
        self.stav = stav


async def precitaj(citac, najviac: int) -> tuple:
    """(metóda, cieľ, hlavičky, telo). Pozná len to, čo posielajú naši klienti: jednu požiadavku so známou dĺžkou tela."""
    prvy, *riadky = (await citac.readuntil(b"\r\n\r\n"))[:-4].decode("latin-1").split("\r\n")
    casti, hlavicky = prvy.split(" "), {}
    if len(casti) != 3 or casti[0] not in ("GET", "POST") or casti[2] not in ("HTTP/1.0", "HTTP/1.1"):
        raise ZlaPoziadavka(400)
    for r in riadky:
        meno, je, hodnota = r.partition(":")
        if not je or not re.fullmatch(r"[A-Za-z0-9-]+", meno) or meno.title() in hlavicky:
            raise ZlaPoziadavka(400)
        hlavicky[meno.title()] = hodnota.strip()
    dlzka = hlavicky.get("Content-Length", "0")
    if "Transfer-Encoding" in hlavicky or not re.fullmatch(r"[0-9]{1,9}", dlzka):
        raise ZlaPoziadavka(411)
    if int(dlzka) > najviac:
        raise ZlaPoziadavka(413)
    return casti[0], casti[1], hlavicky, await citac.readexactly(int(dlzka))


def _odpoved(stav: int, telo: bytes) -> bytes:
    return (f"HTTP/1.1 {stav} {'OK' if stav == 200 else 'Chyba'}\r\nContent-Type: application/json; charset=utf-8\r\n"
            f"Content-Length: {len(telo)}\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
            "Connection: close\r\n\r\n").encode("ascii") + telo


def _adresa(pisac):
    a = ipaddress.ip_address((pisac.get_extra_info("peername") or ("::",))[0].split("%")[0])
    return a if a.version == 4 else a.ipv4_mapped or a


def _odkial(a):
    """Kto sa pripojil, pri IPv6 celá jeho sieť /64: tá patrí jednej domácnosti."""
    return a if a.version == 4 else int(a) >> 64


class Server:
    """Jedno spojenie je jedna požiadavka. Strop má počet spojení spolu aj z jednej adresy, veľkosť aj celkový čas. Adresu
    volajúceho si pamätá, len kým spojenie trvá, a nikam ju nezapíše.

    `prostrednik` je adresa vstupného servera (docs/CENTRALA.md, Za prostredníkom). Všetky domy idú potom z nej, strop na jednu
    adresu drží on a adresu domu centrála vôbec nedostane. Kto príde odinakiaľ, nedostane ani bajt.

    `vybav(metóda, cieľ, hlavičky, telo, odtlačok certifikátu)` vráti (stav, telo)."""

    def __init__(self, vybav, *, najviac: int, cas: float = CAS_VOLANIA, naraz: int = 200, od_jedneho: int = 20,
                 prostrednik: str | None = None):
        self.vybav, self.najviac, self.cas, self.naraz, self.od_jedneho = vybav, najviac, cas, naraz, od_jedneho
        self.prostrednik = prostrednik and ipaddress.ip_address(prostrednik)
        self._bezia = Counter()

    async def obsluz(self, citac, pisac):
        od = _odkial(adresa := _adresa(pisac))
        strop = self.od_jedneho if self.prostrednik is None else self.naraz if adresa == self.prostrednik else 0
        if self._bezia.total() >= self.naraz or self._bezia[od] >= strop:
            return pisac.transport.abort()
        self._bezia[od] += 1
        try:
            async with asyncio.timeout(self.cas):
                pisac.write(_odpoved(*await self._vysledok(citac, pisac)))
                await pisac.drain()
        except (TimeoutError, OSError, EOFError, asyncio.LimitOverrunError):
            pass                                    # druhá strana skončila alebo bola pomalá
        finally:
            self._bezia[od] -= 1
            self._bezia += Counter()                # nulové sa zahodia aj s adresou
            pisac.close()

    async def _vysledok(self, citac, pisac) -> tuple:
        try:
            poziadavka = await precitaj(citac, self.najviac)
            cert = (o := pisac.get_extra_info("ssl_object")) and o.getpeercert(binary_form=True)
            return self.vybav(*poziadavka, cert and hashlib.sha256(cert).hexdigest())
        except ZlaPoziadavka as e:
            return e.stav, b""
        except (TimeoutError, OSError, EOFError, asyncio.LimitOverrunError):
            raise
        except Exception as e:                      # do záznamu len druh chyby, obsah je cudzí
            print(f"Volanie sa nepodarilo ({type(e).__name__}).", file=sys.stderr, flush=True)
            return 500, b""

    async def spusti(self, adresa: str | None, port: int, tls):
        """Bez adresy počúva na všetkých, IPv4 aj IPv6."""
        return await asyncio.start_server(self.obsluz, adresa, port, ssl=tls, limit=MAX_HLAVICKY, ssl_handshake_timeout=10)


def tls_server(cert, kluc, klient=None):
    """`klient` je súbor s certifikátom toho, kto smie volať, pri jeho výmene s oboma. Kto ho nemá, nedostane ani bajt."""
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_3 if klient else ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(cert, kluc)
    if klient:
        tls.load_verify_locations(cafile=klient)
        tls.verify_mode = ssl.CERT_REQUIRED
        tls.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN       # verí sa práve tomuto certifikátu, nie tomu, kto ho vydal
    return tls


def odtlacky(pem: str) -> list:
    """SHA-256 certifikátov zo súboru PEM."""
    return [hashlib.sha256(ssl.PEM_cert_to_DER_cert(k)).hexdigest()
            for k in re.findall("-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", pem, re.S)]


def over_vnutornu(adresa: str) -> str:
    a = ipaddress.ip_address(adresa)
    if a.is_unspecified or a.is_multicast or not (a.is_loopback or a.is_private):
        _chyba("adresa", "Volania portálu smú počúvať len na vnútornej adrese. Opravte ju v nastavení centrály.")
    return adresa


# --- volania pre portál ----------------------------------------------------------------------------------------------

_Z, _U = "([0-9a-f]{64})", f"({zapis.UZOL_RE.pattern})"
_DOVOD, _VYMAZ = zapis.TELA["rozhodnutie"]["dovod"], zapis.TELA["vymaz"]["dovod"]
KLUC_POZIADAVKY = proto._vzor(r"[A-Za-z0-9_-]{16,64}")
STAVY = {"certifikat": 403, "nenajdene": 404, "poziadavka": 409, "privela": 429, **dict.fromkeys(
    ("nedobehol", "odovzdanie", "nevedie", "dvojnik", "podpisovac"), 503)}


def _kto(*roly):
    """Rola a náhodné číslo človeka v portáli. Meno sem nikdy nepríde."""
    return {"rola": proto._jedno(*roly), "posudzovatel": proto._vzor(r"[A-Za-z0-9_-]{8,40}")}


_CLOVEK, _SCHVALUJE = _kto("posudzovatel", "schvalovatel"), _kto("schvalovatel")
_MAJITEL = _kto("majitel", "posudzovatel", "schvalovatel")
CITANIE = {"stav": "stav", "prispevky": "prispevky", f"prispevky/{_Z}": "prispevok", "uzly": "uzly", f"uzly/{_U}": "uzol",
           "namietky": "namietky", "nahlasenia": "nahlasenia", "vetvy": "vetvy", "rada/rozhodnutia": "rada"}
VOLBY = {"prispevky": {"stav", "od"}, "uzly": {"od"}, "rada": {"stav"}}
# cesta: jeden alebo dva tvary tela a čo sa s ním urobí: funkcia(centrála, časť cesty, telo)
ZMENY = {
    "rozhodnutia": [({"prispevok": zapis.ID, "vysledok": proto._jedno("prijat", "vratit"), "dovod": _DOVOD, **_CLOVEK},
                     lambda c, _, t: c.rozhodni(t["prispevok"], t["vysledok"], t["dovod"]))],
    "preukazy": [({"ziadost": lambda x: isinstance(x, dict), "vyzva": zapis.SOL, "hlas": proto._logicke},
                  lambda c, _, t: c.vydaj_preukaz(t["ziadost"], t["vyzva"], t["hlas"])),
                 ({"ziadost": lambda x: isinstance(x, dict), "vyzva": zapis.SOL, **_SCHVALUJE},       # vrátenie vylúčeného domu
                  lambda c, _, t: c.vydaj_preukaz(t["ziadost"], t["vyzva"], False, schvalil=True)),
                 ({"uzol": zapis.UZOL, "hlas": proto._logicke}, lambda c, _, t: c.obnov(t["uzol"], t["hlas"])),
                 ({"uzol": zapis.UZOL, "hlas": proto._logicke, **_SCHVALUJE},
                  lambda c, _, t: c.obnov(t["uzol"], t["hlas"], schvalil=True))],
    f"preukazy/{_U}/zrusenie": [({"dovod": zapis.TELA["zrusenie"]["dovod"], **_MAJITEL}, lambda c, u, t: c.zrus(u, t["dovod"]))],
    f"preukazy/{_U}/sposobilost": [({"uznat": proto._logicke, **_SCHVALUJE}, lambda c, u, t: c.sposobilost(u, t["uznat"]))],
    f"uzly/{_U}/odchod": [(_MAJITEL, lambda c, u, t: c.odchod(u))],
    f"namietky/{_Z}": [({"vysledok": proto._jedno("uznat", "zamietnut"), **_CLOVEK},
                        lambda c, i, t: c.vybav_namietku(i, t["vysledok"] == "uznat"))],
    f"nahlasenia/{_Z}": [({"nahlas": _VYMAZ}, lambda c, i, t: c.nahlas(i, t["nahlas"])),
                         ({"vysledok": proto._jedno("odstranit", "ponechat"), "dovod": proto._null(_VYMAZ), **_CLOVEK},
                          lambda c, i, t: c.vybav_nahlasenie(i, t["vysledok"] == "odstranit", t["dovod"]))],
    f"vetvy/{_Z}/skodliva": [({"vydanie": proto._null(zapis.ID), "vysledok": proto._jedno(*ve.STIAHNE, "obnovene"),
                               "dovod": _DOVOD, **_CLOVEK},
                              lambda c, i, t: c.oznac_vetvu(i, t["vydanie"], t["vysledok"], t["dovod"]))],
    f"zapisy/{_Z}/vymaz": [({"dovod": _VYMAZ, **_CLOVEK}, lambda c, i, t: c.vymaz(i, t["dovod"]))],
    "rada/rozhodnutia": [({"navrh": zapis.ID, "vysledok": proto._jedno("potvrdit", "zrusit"), "dovod": _DOVOD, **_SCHVALUJE},
                          lambda c, _, t: c.rozhodni_o_rade(t["navrh"], t["vysledok"] == "potvrdit", t["dovod"]))],
}


def viditelne(text: str) -> str:
    return _SKRYTE.sub(lambda m: f"\\u{ord(m[0]):04x}", text)


def _cudzie(t: dict) -> dict:
    """Telo zápisu bez soli. Čo napísal cudzí uzol, je v odpovedi len pod týmto menom: portál to zobrazí ako čistý text."""
    return {k: h for k, h in t.items() if k != "sol"}


class Portal:
    """Volania pre portál nad `Centrala`. Portál nikdy nedostane kľúč a centrála nikdy meno. `certifikaty` sú SHA-256 tých,
    ktorými sa smie preukázať, `karantena` sklad Gitu s rozbalenými balíkmi."""

    def __init__(self, c: ce.Centrala, certifikaty, karantena=None):
        self.c, self.certifikaty, self.karantena = c, frozenset(certifikaty), karantena
        self._okno = (None, 0)

    def vybav(self, metoda, ciel, hlavicky, telo, certifikat) -> tuple:
        try:
            if certifikat not in self.certifikaty:
                _chyba("certifikat", "Tento certifikát portálu nepatrí.")
            minuta = self.c.teraz().strftime("%H:%M")
            self._okno = (minuta, self._okno[1] + 1 if self._okno[0] == minuta else 1)
            if self._okno[1] > ZA_MINUTU:
                _chyba("privela", "Priveľa volaní za minútu. Skúste to o chvíľu.")
            cesta, _, otazka = ciel.partition("?")
            if not cesta.startswith("/v1/"):
                _chyba("nenajdene", "Také volanie centrála nepozná.")
            stav, von = 200, self._zmen(cesta[4:], hlavicky, telo) if metoda == "POST" else self._daj(cesta[4:], otazka)
        except ChybaSiete as e:
            stav, von = STAVY.get(e.dovod, 422), {"kod": e.dovod, "veta": str(e)}
        except (proto.ChybaProtokolu, ValueError) as e:
            kde = f": {e}" if isinstance(e, proto.ChybaPola) else ""
            stav, von = 422, {"kod": "tvar", "veta": f"Požiadavka nemá správny tvar{kde}."}
        bajty = json.dumps(von, ensure_ascii=False).encode("utf-8")
        if len(bajty) > MAX_ODPOVED:
            return 500, json.dumps({"kod": "velkost", "veta": "Odpoveď je priveľká."}, ensure_ascii=False).encode("utf-8")
        return stav, bajty

    @staticmethod
    def _najdi(volania, cesta) -> tuple:
        for vzor, co in volania.items():
            if m := re.fullmatch(vzor, cesta):
                return co, (*m.groups(), None)[0]
        return _chyba("nenajdene", "Také volanie centrála nepozná.")

    def _daj(self, cesta, otazka):
        meno, id = self._najdi(CITANIE, cesta)
        volby = dict(parse_qsl(otazka, strict_parsing=True, max_num_fields=3)) if otazka else {}
        if set(volby) - VOLBY.get(meno, set()):
            _chyba("tvar", "Také pole v adrese volanie nepozná.")
        return getattr(self, "_" + meno)(*([id] if id else []), **volby)

    def _zmen(self, cesta, hlavicky, telo):
        tvary, id = self._najdi(ZMENY, cesta)
        kluc, t = hlavicky.get("Redimo-Poziadavka"), proto.nacitaj_prisne(telo.decode("utf-8"))
        if not KLUC_POZIADAVKY(kluc):
            _chyba("tvar", "Zmena potrebuje v hlavičke Redimo-Poziadavka jedinečný kľúč.")
        polia, praca = next((x for x in tvary if isinstance(t, dict) and set(x[0]) == set(t)), tvary[0])
        proto._skontroluj(polia, t, "telo")
        kto = f"{t['rola']} {t['posudzovatel']}" if "rola" in t else "portál"
        return self.c.raz(kluc, [cesta, t], kto, lambda: praca(self.c, id, t))

    # --- čo portál vidí ---

    def _dennik(self) -> ho._Dennik:
        s = self.c.sklad
        return ho._Dennik(ve._zapisy(s, "rozhodnutie", "navrh", "preveruje", *ho.PRISPEVKY),
                          {t["cislo"]: t for t in s._tela_dozadu()}, s.centrala)

    def _den(self, h):
        return (self.c.sklad._uzavierka(h["uzavierka"][0]) or {"den": None})["den"]

    def _hodnotenie(self, uzol) -> dict:
        return self.c.udaje.daj("hodnotenie", uzol) or {"hodnotenie": 0, "uroven": "novy", "od": None}

    def _stav(self):
        c, u, d = self.c, self.c.sklad.posledna(), self._dennik()
        try:
            preco = c.over_vedenie() and None
        except ChybaSiete as e:
            preco = {"kod": e.dovod, "veta": str(e)}
        uzly, konci = c.sklad.uzly(), c._koniec_o(ce.OBNOVA_DNI)
        return {"uzavierka": {k: u[k] for k in ("cislo", "den", "vydal")}, "uzlov": len(uzly), "vedie": preco is None,
                "preco": preco, "kolo": c.udaje.daj("kolo"), "kontrola_usekov": c.udaje.daj("kontrola"),
                "vynechane_useky": us.delenie(u["telo"] and json.loads(u["telo"]))["vynechali"],
                "caka": {"prispevky": sum(i not in d.rozhodnute for x in ho.PRISPEVKY for i in d.podla_druhu[x]),
                         "namietky": len(self._namietky(d)["namietky"]), "nahlasenia": len(self._nahlasenia()["nahlasenia"]),
                         "rada": len(self._rada()["rozhodnutia"]),
                         "preukazy": sum(p["plati_do"] <= konci for p in uzly.values())}}

    def _posudky(self) -> dict:
        von = {}
        for h, t in ve._zapisy(self.c.sklad, "posudok"):
            von.setdefault(t["odtlacok"], []).append((h, t))
        return von

    def _kratko(self, i, h, t, posudky) -> dict:
        balik = self.c.udaje.daj("balik", i) if h["druh"] == "riesenie" else {"kod": None}
        kontrola = {"stav": "caka"} if balik is None else {"stav": "chyba" if balik["kod"] else "ciste"}
        if balik and balik["kod"]:
            kontrola |= {k: balik[k] for k in ("kod", "veta")}
        return {"id": i, "uzol": h["uzol"], "uroven": self._hodnotenie(h["uzol"])["uroven"], "druh": h["druh"],
                "den": self._den(h), "modul": t["modul"], "kontrola": kontrola,
                "posudkov": len(posudky.get(t.get("odtlacok", i), ())), "cudzie": {"nadpis": t.get("nazov") or t["nadpis"]}}

    def _prispevky(self, stav="caka", od=""):
        """Prvé idú tie s bezpečnostným nálezom, potom podľa úrovne a veku uzla. `od` je posledný, ktorý portál už má."""
        if stav not in ("caka", "rozhodnute"):
            _chyba("tvar", "Stav príspevkov je caka alebo rozhodnute.")
        d, posudky, von = self._dennik(), self._posudky(), []
        for i in (i for x in sorted(ho.PRISPEVKY) for i in d.podla_druhu[x]):
            if (i in d.rozhodnute) == (stav == "caka"):
                continue
            h, t = d.zapisy[i]
            x, u = self._kratko(i, h, t, posudky), self._hodnotenie(h["uzol"])
            nalezy = {n["kod"] for _, p in posudky.get(t.get("odtlacok", i), ()) for n in p["nalezy"]}
            von.append(((not nalezy & {"bezpecnost", "skodlivy_kod"}, -ho.UROVNE.index(u["uroven"]), u["od"] or "9999", i), x))
        von = [x for _, x in sorted(von, key=lambda y: y[0])]
        zac = next((n + 1 for n, x in enumerate(von) if x["id"] == od), 0)
        return {"prispevky": von[zac:zac + STRANA], "dalsie": len(von) > zac + STRANA}

    def _prispevok(self, id):
        r, t = self.c._s_textom(id, ho.PRISPEVKY)
        posudky, rozhodnute = self._posudky(), self._dennik().rozhodnute.get(id)
        return {**self._kratko(id, json.loads(r["hlavicka"]), t, posudky), "cudzie": _cudzie(t), "subory": self._subory(id),
                "posudky": [{"uzol": h["uzol"], "uroven": self._hodnotenie(h["uzol"])["uroven"],
                             **{k: p[k] for k in ("rodina", "vysledok", "nalezy")}}
                            for h, p in posudky.get(t.get("odtlacok", id), ())],
                "rozhodnutie": rozhodnute and dict(zip(("vysledok", "dovod", "zapis"), rozhodnute)),
                "skuska": None}                     # skúšobňa zatiaľ nemá, kam výsledok poslať

    def _subory(self, id) -> list:
        """Súbory balíka so zmenami z karantény. Je to cudzí text, neviditeľné znaky ukáže ako kód."""
        x, von, zostava = self.c.udaje.daj("balik", id), [], MAX_ROZDIELOV
        for druh, cesta in x["subory"] if x and not x["kod"] and self.karantena else ():
            rozdiel = pn.git(self.karantena, "diff", "--no-color", "--no-ext-diff", "--no-textconv", x["zaklad"], x["zapis"],
                             "--", f":(literal){cesta}")
            kus = rozdiel[:min(MAX_ROZDIEL, zostava)]
            zostava -= len(kus)
            von.append({"druh": druh, "cudzie": {"cesta": viditelne(cesta), "zmena": viditelne(kus.decode("utf-8", "replace"))},
                        "skratene": len(kus) < len(rozdiel)})
        return von

    def _uzol_kratko(self, uzol) -> dict:
        s, p, x = self.c.sklad, self.c._posledny_preukaz(uzol), self._hodnotenie(uzol)
        return {"uzol": uzol, "plati": s.preukaz(uzol) is not None, **{k: p[k] for k in ("plati_do", "hlas", "rada")},
                "vydala": s._preukazy(uzol)[-1]["vydal"], "prijatych": self.c.prijatych(uzol),
                **{k: x[k] for k in ("hodnotenie", "uroven", "od")}, "cudzie": {"prezyvka": p["prezyvka"]}}

    def _uzly(self, od=""):
        mena = [r["uzol"] for r in self.c.db.riadky("SELECT DISTINCT uzol FROM siet_preukazy WHERE uzol>%s ORDER BY uzol "
                                                    "LIMIT %s", od, STRANA + 1)]
        return {"uzly": [self._uzol_kratko(u) for u in mena[:STRANA]], "dalsie": len(mena) > STRANA}

    def _uzol(self, uzol):
        return {**self._uzol_kratko(uzol), **self._hodnotenie(uzol)}

    def _namietky(self, d=None):
        d, von = d or self._dennik(), []
        for i in d.podla_druhu["preveruje"]:
            h, t = d.zapisy[i]
            if t["zapis"] != ho.VEC_BEZ_HODNOTENIA and t["zapis"] not in d.namietky:
                den = self._den(h) or self.c.dnes
                von.append({"id": i, "uzol": h["uzol"], "bod": t["zapis"], "od": den,
                            "do": pr.posun_mesiace(den, ce.NAMIETKA_MESIACOV)})
        return {"namietky": sorted(von, key=lambda x: (x["do"], x["id"]))}

    def _nahlasenia(self):
        von = []
        for i, x in self.c.udaje.vsetky("nahlasenie").items():
            for h, t in self.c.sklad.daj([i]):
                von += [{"id": i, "uzol": h["uzol"], "druh": h["druh"], **x, "cudzie": _cudzie(t)}] if t else []
        return {"nahlasenia": von}

    def _vetvy(self):
        x = ve.prehlad(self.c.sklad)
        return {"stiahnute": x["stiahnute"], "vetvy": [
            {**{k: v[k] for k in ("id", "podpisov", "pokracuje")}, "stiahnuta": x["stiahnute"].get(v["id"]),
             "cudzie": {k: v[k] for k in ("nazov", "rozdiel", "vydavaju", "vydania")}} for v in x["vetvy"]]}

    def _rada(self, stav="na_potvrdenie"):
        if stav != "na_potvrdenie":
            _chyba("tvar", "Rozhodnutia rady sa dajú čítať len so stavom na_potvrdenie.")
        return {"rozhodnutia": self.c.rozhodnutia_rady()}


# --- uzly ------------------------------------------------------------------------------------------------------------


class StropCentraly(vy.Strop):
    """Centrála dáva všetkým, jednému uzlu však denne najviac toľko, koľko smie celý dom preniesť."""

    def smie(self, kto) -> bool:
        return self._dnes()["spolu"] < self.na_den and self._susedia.get(kto, 0) < vy.PRENOS_DENNE


class VymenaCentraly(vy.Vymena):
    """Výmena ako v každom uzle. Navyše sa toho, s kým práve hovorí, spýta na to, čo potrebuje len centrála: po spustení, kde
    podľa neho sieť a denník centrály sú, a raz denne kandidátov rady na ich ďalší týždenný kľúč. Odpovede nechá v schránke,
    posúdi ich vedenie."""

    def __init__(self, *a, **kw):
        super().__init__(*a, tabulky=True, **kw)
        self.schranka, self._pytani, self._hostia = ce.Zaznamy(self.sklad.db, "centrala_schranka"), {}, {}

    def _podla_kluca(self) -> dict:
        """Keď centrála prišla o databázu aj zálohu, neplatí v nej ešte žiadny preukaz a uzávierky vedia priniesť len domy.
        Dovtedy stačí, že preukaz vydala ona."""
        return super()._podla_kluca() if self.sklad.posledna()["cislo"] else {**super()._podla_kluca(), **self._hostia}

    def _predstavil_sa(self, kto, m) -> bool:
        p = m.get("preukaz") if m["t"] == "ahoj" else None
        with contextlib.suppress(ChybaSiete):
            pr.skontroluj(p)
            if p["sietovy"] == kto and self.sklad._kto_vydal(p)[0] == "centrala":
                self._hostia[kto] = p["uzol"]
        return super()._predstavil_sa(kto, m)

    def _bez_tabulky(self) -> list:
        """Po tichu aj tabuľka hodnotenia poslednej uzávierky rady: kto ju podpísal, ten ju má."""
        u = self.sklad.posledna()
        if self.sklad.deleny() or not u["cislo"]:
            return super()._bez_tabulky()
        treba = u["vydal"] == "rada" and self.sklad.zoznam(u["id"], "tabulka") is None
        return [(u["id"], u["cislo"], None)] if treba and not self._pamata(self._nema, ("", u["id"])) else []

    def _otazky(self, uzol) -> tuple:
        """(výzva, na ktorú uzol pri tejto uzávierke ešte neodpovedal, alebo None; má byť dnes opýtaný na kľúč do rady). Kandidát
        rady odpoveď podpíše až pri ďalšom behu svojho programu, dovtedy sa ho pýta znova."""
        p, vyzva = self.sklad.preukaz(uzol), self._raz("vyzva", lambda: self.schranka.daj("vyzva"))
        kandidat = bool(p and p["rada"])
        o = vyzva and self.schranka.daj("odpoved", uzol)
        if o and (o["vyzva"], o["pri"]) == (vyzva, self.sklad.posledna()["id"]) and (
                o["vrchol"] or not kandidat) or not kandidat and self._raz(
                "odpovedi", lambda: len(self.schranka.vsetky("odpoved"))) >= ODPOVEDI:
            vyzva = None
        return vyzva, kandidat and self._pytani.get(uzol) != self.teraz().date()

    def _chcem_od(self, kto, uzol) -> bool:
        return super()._chcem_od(kto, uzol) or any(self._otazky(uzol))

    def _tahaj(self, kto, p, odchod=True):
        a = yield from super()._tahaj(kto, p, odchod)
        uzol = self._podla_kluca().get(kto)
        vyzva, kandidat = self._otazky(uzol) if a is not None and uzol else (None, False)
        if vyzva or kandidat:
            r = (yield vy.sprava("rada", vyzva=vyzva)) or {"vrchol": None, "clenstvo": None}
            self._pytani[uzol] = self.teraz().date()
            if r["clenstvo"]:
                self.schranka.uloz("clenstvo", uzol, r["clenstvo"], uzol=uzol)
            if vyzva and (o := (yield vy.sprava("koniec", vyzva=vyzva))):
                self.schranka.uloz("odpoved", uzol, {
                    "vyzva": vyzva, "pri": self.sklad.posledna()["id"], "vrchol": r["vrchol"],
                    **{k: o[k] for k in ("potvrdenka", "hlavicka", "dokaz")}}, uzol=uzol)
        return a


class SluzbaUzlov(sl.Sluzba):
    """Služba siete ako v dome, ktorá navyše odpovedá cez HTTPS. `tls` je None len v skúške."""

    def __init__(self, sklad, semienko, par, vydanie, nastavenie, *, tls=None, **kw):
        super().__init__(sklad, semienko, par, vydanie, nastavenie, **kw)
        sklad.navyse, self.tls = sk.VSETKO, tls
        self.strop = StropCentraly(self.teraz, na_den=PRENOS_DENNE, miesto=self.strop.miesto, miesto_najviac=MIESTO,
                                   stav=self.strop.stav())
        self.vymena = VymenaCentraly(sklad, None, par, teraz=self.teraz, strop=self.strop)
        self.server = Server(self.vybav, najviac=vy.MAX_SPRAVA, prostrednik=nastavenie.get("uzly", {}).get("prostrednik"))

    def vybav(self, metoda, ciel, hlavicky, telo, certifikat=None) -> tuple:
        """Mlčanie je pre volajúceho vždy rovnaké, nech je dôvod akýkoľvek."""
        if (metoda, ciel) != ("POST", sp.HTTPS_CESTA):
            return 404, b""
        kto = sp.https_over(hlavicky, telo, self.par.jwk["x"], self.teraz())
        von = kto and self.vymena.odpovedz(kto, telo)
        return (200, von) if von else (403, b"")

    def _vedie(self) -> bool:
        return self.vymena.uzol is not None and self.sklad.centrala() == self.vymena.uzol

    def _z_usekov(self) -> list:
        """[(úsek, sieťový kľúč)] po dvoch náhodných domoch z každého úseku. V jedinom úseku volajú domy centrálu, sama
        nemusí nikoho."""
        b, podla = self.sklad.delenie()["dalsie"], {}
        for k, u in self.vymena._podla_kluca().items() if b else ():
            if u != self.vymena.uzol and not self.vymena.susedia.mlci(k) and (m := self.sklad.miesto(u)) is not None:
                podla.setdefault((us.usek(m, b), b), []).append(k)
        return [(u, k) for u, kluce in sorted(podla.items()) for k in self.nahoda.sample(sorted(kluce), min(2, len(kluce)))]

    def susedia(self) -> list:
        """Záložná centrála sa správa ako každý iný uzol."""
        return [k for _, k in self._z_usekov()] if self._vedie() else super().susedia()

    async def kolo(self) -> int:
        """Najprv súhrny úsekov: uzávierka stojí na nich a nesmie čakať, kým sa dosťahujú denníky."""
        self.zaklad()
        volaj = self._z_usekov() if self._vedie() else []
        for i in range(0, len(volaj), sl.NARAZ):
            await asyncio.gather(*(self.spojenia.rozhovor(
                k, sp.OZNACENIE_SIETE, functools.partial(self.vymena.zober_suhrny, k, [u])) for u, k in volaj[i:i + sl.NARAZ]))
        return await super().kolo()

    async def otvor_cesty(self) -> list:
        ulohy, n = await super().otvor_cesty(), self.nastavenie["uzly"]
        server = await self.server.spusti(None, n["port"], self.tls)
        return [*ulohy, asyncio.create_task(server.serve_forever())]


# --- podpisovač v inom procese ---------------------------------------------------------------------------------------


class Zasuvka:
    """Podpisovač v inom procese, navonok rovnaký ako `centrala.Podpisy`."""

    def __init__(self, cesta=SOKET):
        self._cesta = cesta

    def __getattr__(self, prikaz):
        if prikaz not in ce.Podpisy.PRIKAZY:
            raise AttributeError(prikaz)
        return lambda **polia: po.popros(self._cesta, prikaz, **polia)["von"]


class SluzbaPodpisu(po.Sluzba):
    """Kto sa pýta, povie jadro systému, nie správa. Podpis dostane len používateľ vedenia, služba pre uzly nikdy."""

    def __init__(self, podpisy, uid: int):
        super().__init__(None, None, uid)
        self._prikazy = {m: (uid, functools.partial(self._sprav, getattr(podpisy, m))) for m in ce.Podpisy.PRIKAZY}

    @staticmethod
    def _sprav(f, sprava) -> dict:
        try:
            return {"von": f(**{k: h for k, h in sprava.items() if k != "prikaz"})}
        except po.Odmietnute:
            raise
        except ChybaSiete as e:
            raise po.Odmietnute(e.dovod, str(e)) from None


# --- príkazy ---------------------------------------------------------------------------------------------------------


def _subor(cesta) -> dict:
    return sl._json_subor(cesta) or _chyba("subor", f"Súbor {cesta} chýba alebo sa nedá prečítať ako JSON. Pozrite "
                                           "docs/CENTRALA.md.")


def _kredencial(meno: str) -> Path:
    """Tajomstvá podáva systemd (LoadCredential), nikdy nie sú v prostredí ani v argumente."""
    cesta = Path(os.environ.get("CREDENTIALS_DIRECTORY") or "/nikde", meno)
    return cesta if cesta.is_file() else _chyba("kluc", f"Služba nedostala {meno}. Skontrolujte, či ho trezor pripravil v /run.")


def _kluc(meno: str):
    return sl.par_zo_semienka(_kredencial(meno).read_text(encoding="ascii"))


def _sklad(n: dict, pouzivatel: str) -> tuple:
    """(sklad, údaje siete). Záložná centrála má navyše vlastný preukaz, ktorý jej vydala hlavná."""
    vydanie = sl.over_vydanie(_subor(n["siet"]))
    sklad = sk.Sklad(sl.databaza(pouzivatel), vydanie["hlavny"])
    for p in vydanie["poverenia"]:
        sklad.pridaj_poverenie(p)
    for p in (vydanie["preukaz_centraly"], *([_subor(n["preukaz"])] if n.get("preukaz") else [])):
        sklad.pridaj_preukaz(p)
    return sklad, vydanie


def _vedenie(n: dict) -> ce.Centrala:
    sklad, podpisy = _sklad(n, VEDENIE)[0], Zasuvka()
    sklad.uzol = ce.kto_som(sklad, podpisy.stav()["podpisovy"]) or _chyba("preukaz", "Uzol centrály ešte nemá preukaz.")
    verzia = n.get("verzia") or (REPO / "VERZIA").read_text(encoding="utf-8").strip()
    return ce.Centrala(sklad, podpisy, teraz=sl._teraz, verzia=verzia, zalozne=n.get("zalozne", ()))


def _sprav_podpis(n):
    podpisy = ce.Podpisy(_kluc("pracovny"), _kluc("podpisovy"), _kluc("sietovy"), os.environ["STATE_DIRECTORY"],
                         teraz=sl._teraz)
    SluzbaPodpisu(podpisy, po._uid(VEDENIE)).bez(SOKET)


def _sprav_uzly(n):
    sklad, vydanie = _sklad(n, UZLY)
    semienko = _kredencial("sietovy").read_text(encoding="ascii").strip()
    tls = tls_server(_kredencial("tls.crt"), _kredencial("tls.key"))
    asyncio.run(SluzbaUzlov(sklad, semienko, sl.par_zo_semienka(semienko), vydanie, n, tls=tls, cesta_stavu=STAV_UZLOV).bez())


def _sprav_portal(n):
    c, p, klient = _vedenie(n), n["portal"], _kredencial("portal.crt")
    portal = Portal(c, odtlacky(klient.read_text(encoding="ascii")), STAV / "karantena.git")

    def vybav(*a):
        c.db.conn.ping(reconnect=True)              # databáza nečinné spojenie po hodinách zavrie
        return portal.vybav(*a)

    async def bez():
        server = Server(vybav, najviac=MAX_PORTAL, naraz=8, od_jedneho=8)
        tls = tls_server(_kredencial("tls.crt"), _kredencial("tls.key"), klient)
        await (await server.spusti(over_vnutornu(p["adresa"]), p["port"], tls)).serve_forever()
    asyncio.run(bez())


def _nastroj(meno: str):
    """Program z priečinka nastroje."""
    spec = importlib.util.spec_from_file_location(meno, REPO / "nastroje" / f"{meno}.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def over_baliky(c, vydana=HLAVNA, stav: Path = STAV) -> None:
    """Rozbalí nové balíky riešení. Ich základom je hlavná vetva z posledného vydania, súbor `vydana`."""
    if not vydana.is_file():
        _chyba("hlavna", f"Balíky riešení čakajú: chýba {vydana}, súbor hlavna.bundle z posledného vydania.")
    with vydana.open("rb") as f:
        zaklad = re.match(rb"# v2 git bundle\n([0-9a-f]{40}) ", f.read(100)) or _chyba(
            "hlavna", f"Súbor {vydana} nie je hlavna.bundle z vydania. Skopírujte ho znova.")
    k, hlavna, karantena = _nastroj("kontrola_udajov"), stav / "hlavna.git", stav / "karantena.git"
    pn.obnov_hlavnu(vydana, zaklad[1].decode("ascii"), hlavna)
    if not karantena.exists():                      # aj po obnove na novom stroji, vtedy sa rozbalia znova
        pn.zaloz_karantenu(hlavna, karantena)
        c.udaje.zmaz("balik")
    c.skontroluj_baliky(hlavna, karantena, lambda cesta, obsah: [x.druh for x in k.kontroluj_obsah(cesta, obsah, [], [])])


def _sprav_kolo(n) -> int:
    c = _vedenie(n)
    print("\n".join(c.kolo()) or "Všetko je hotové.", flush=True)
    over_baliky(c)
    return 0 if c.podpisy.stav()["posledna"] else 3


def _sprav_stav(n) -> int:
    x = Portal(_vedenie(n), ())._stav()
    u, k = x["uzavierka"], x["caka"]
    print(f"Posledná uzávierka: číslo {u['cislo']}, deň {u['den']}, vydala ju {'rada' if u['vydal'] == 'rada' else 'centrála'}.")
    print(f"Uzlov: {x['uzlov']}. {x['preco']['veta'] if x['preco'] else 'Centrála vedie sieť.'}")
    if x["kolo"]:
        print(f"Naposledy {x['kolo']['cas'][:16].replace('T', ' o ')} UTC: {' '.join(x['kolo']['vety']) or 'nič netreba.'}")
    print(f"Čaká: príspevky {k['prispevky']}, námietky {k['namietky']}, nahlásenia {k['nahlasenia']}, rozhodnutia rady "
          f"{k['rada']}, preukazy pred koncom platnosti {k['preukazy']}.")
    return 0 if x["vedie"] else 3


def _sprav_zaloz(n):
    print(f"Sieť je založená, prvá uzávierka je z {_vedenie(n).zaloz()['den']}.")


def _sprav_potvrd(n):
    _vedenie(n).dobehni(clovek=True)
    print("Stav databázy je potvrdený, centrála smie podpisovať.")


def _sprav_prevezmi(n, cesta):
    _vedenie(n).prevezmi(_subor(cesta).get("poverenie"))
    print("Poverenie je prijaté. Centrála sa teraz dohodne so sieťou a do hodiny nadviaže uzávierkou, vidno to v príkaze stav.")


def _sprav_znova(n, cislo):
    von, bokom = _vedenie(n).vydaj_znova(int(cislo))
    print(f"Znova vydaných preukazov: {len(von)}. Na posúdenie ostali: {', '.join(bokom) or 'žiadne'}.")


def _sprav_preukaz(n, cesta):
    x = _subor(cesta)
    print(json.dumps(_vedenie(n).vydaj_preukaz(x["ziadost"], x["vyzva"], False)["preukaz"], indent=2))


def nova_siet(c, siet: dict, novy: dict) -> dict:
    """Obsah siet.json ďalšieho vydania: nový zoznam relé a poverenia a preukaz centrály, ako ich pozná sieť."""
    ce.over_rele(siet["zoznam"], novy["rele"])
    return sl.over_vydanie({
        "hlavny": siet["hlavny"], "poverenia": sorted(c.sklad._poverenia(), key=lambda p: p["seria"]),
        "preukaz_centraly": c._posledny_preukaz(c.sklad.centrala()),
        "zoznam": c.podpisy.rele(seria=siet["zoznam"]["seria"] + 1, centrala=novy["centrala"], rele=novy["rele"])})


def _sprav_rele(n, zdroj, ciel):
    x = nova_siet(_vedenie(n), _subor(n["siet"]), _subor(zdroj))
    Path(ciel).write_text(json.dumps(x, indent=2) + "\n", encoding="utf-8")
    print(f"Zoznam relé číslo {x['zoznam']['seria']} je v {ciel}. Patrí do ďalšieho vydania ako instalacia/siet.json.")


def _sprav_vydanie(n, priecinok):
    vydaj = _nastroj("vydaj")
    try:
        supis, bajty = vydaj._hotove_vydanie(priecinok)
        zmeny = vydaj._vety_zmien(Path(priecinok, "ZMENY.md").read_text(encoding="utf-8"), supis["verzia"])
    except vydaj.Chyba as e:
        _chyba("vydanie", f"Vydanie sa neoznámilo: {e}.")
    _vedenie(n).oznam_vydanie(supis["verzia"], hashlib.sha256(bajty).hexdigest(), zmeny)
    print(f"Sieť vie o vydaní {supis['verzia']}. Domy ho nasadia postupne.")


def _sprav_zastav(n, verzia, dovod=None):
    _vedenie(n).rozhodni_o_vydani(verzia, dovod)
    print(f"Vydanie {verzia} {'je zastavené' if dovod else 'ide ďalej'}. Domy sa to dozvedia pri najbližšej výmene.")


PRIKAZY = {"podpis": (0, _sprav_podpis), "uzly": (0, _sprav_uzly), "portal": (0, _sprav_portal), "kolo": (0, _sprav_kolo),
           "stav": (0, _sprav_stav), "zaloz": (0, _sprav_zaloz), "potvrd-stav": (0, _sprav_potvrd),
           "prevezmi": (1, _sprav_prevezmi), "vydaj-znova": (1, _sprav_znova), "preukaz": (1, _sprav_preukaz),
           "rele": (2, _sprav_rele), "vydanie": (1, _sprav_vydanie), "zastav": (2, _sprav_zastav), "pust": (1, _sprav_zastav)}


def main(argv: list) -> int:
    pocet, praca = PRIKAZY.get(argv[0] if argv else "", (None, None))
    if pocet != len(argv) - 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        return praca(_subor(NASTAVENIE), *argv[1:]) or 0
    except ChybaSiete as e:
        print(str(e), file=sys.stderr)
        return 3 if e.dovod == "nedobehol" else 1
    except Exception as e:                          # systemd službu o chvíľu spustí znova; obsah do záznamu nepatrí
        print(f"Centrála: {argv[0]} sa prerušilo ({type(e).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
