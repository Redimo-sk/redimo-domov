#!/usr/bin/env python3
"""Kto je doma podľa domácej siete: telefóny členov, ktorí si to sami zapli (docs/MODULY.md, Kto je doma podľa domácej siete).

  kardea_pritomnost.py raz     jeden beh; každú minútu ho spustí redimo-domov-pritomnost.timer
  kardea_pritomnost.py stav    koľko telefónov sa sleduje a v akom sú stave; mená, adresy ani MAC nevypíše, nič nemení

Člen si telefón vyberie sám v nastaveniach integrácie Redimo Domov a sám to aj zruší. Dom si pritom zapamätá adresu, z ktorej
člen formulár otvoril. Program si od Home Assistanta vezme len tieto výbery a telefón overí cez ARP: pošle mu prázdny datagram,
jadro sa ho spýta na adresu MAC a odpoveď zapíše do tabuľky ARP. Iné zariadenia z tabuľky neukladá ani nevypisuje. Celú podsieť
prezrie len vtedy, keď sa známy telefón neozval na svojej adrese, a najviac raz za päť minút.

Doma je ten, koho vidí aspoň jeden zdroj. Z tohto programu je device_tracker s druhom router, ktorý Home Assistant pri osobe
uprednostní pred polohou z telefónu, keď hovorí „doma“. Preč (not_home) je až vtedy, keď telefón v sieti mlčí aspoň pätnásť minút,
lebo spiaci iPhone sieť na chvíľu opúšťa; potom rozhoduje poloha z telefónu ako doteraz. Keď neodpovedá router, keď zmiznú všetky
sledované telefóny naraz alebo keď je na adrese telefónu iné zariadenie (telefón si zmenil súkromnú adresu), program sebe neverí
a hlási unavailable. Osoba sa potom riadi len ostatnými zdrojmi a z domu ju nepošle.

Ukladá len posledný stav, v /var/lib/kardea/pritomnost.json. Vypnutý modul po sebe upratá stavy v Home Assistante, záznam pri
osobách aj tento súbor. Kód 0 = prebehlo, 1 = Home Assistant neodpovedá, 2 = chybné použitie, 3 = chýba profil alebo token.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost
from kardea_ha_priprava import ETC, ChybaHa, ChybaTokenu

MODUL = "pritomnost"
STAV = Path("/var/lib/kardea/pritomnost.json")
ARP, TRASY = Path("/proc/net/arp"), Path("/proc/net/route")
PRIKAZ = "redimo_domov/pritomnost"                  # v integrácii pritomnost.py
PREDPONA = "device_tracker.redimo_domov_pritomnost_"   # rovnakú má integrácia
RE_ENTITA = re.compile(re.escape(PREDPONA) + r"[a-z0-9_]{2,60}")
RE_MAC = re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}")
PRAZDNA_MAC, HOTOVY = ":".join(["00"] * 6), 0x2       # príznak ATF_COM: jadro dostalo odpoveď
DOMA, PREC, NEVIE = "home", "not_home", "unavailable"
TICHO = 15 * 60          # toľko smie telefón v sieti mlčať a člen je stále doma; spiaci iPhone sieť na chvíľu opúšťa
NARAZ = 5 * 60           # keď zmiznú všetci v tomto čase, je to reštart routera alebo výpadok Wi-Fi, nie odchod
PREHLADAJ = 5 * 60       # najviac tak často prezrie celú podsieť
UCENIE = 3600            # MAC sa naučí len od adresy z formulára a len hodinu po výbere; neskôr tam môže byť iné zariadenie
CAKAJ = 9                # sekúnd na odpovede: starý záznam ARP jadro overuje asi osem sekúnd
CAKAJ_HA = 30
PORT = 9                 # discard: datagram nikto nečíta, len prinúti jadro spýtať sa na MAC
NAJVIAC_CITAT = 1024 * 1024      # tabuľka ARP alebo trás väčšia než 1 MiB nie je domáca sieť
NAJVIAC_ADRIES = 1022            # podsieť väčšiu než /22 neprezerá celú, len /24 okolo poslednej adresy
NAJVIAC_SPRAVY = 1024 * 1024
NAJVIAC_LUDI = 64


class Ha:
    """WebSocket Home Assistanta, len pre príkazy tohto programu. Token sa nevypíše ani do chyby."""

    def __init__(self, adresa: str, token: str):
        self.adresa, self._token, self._ws, self._id = adresa, token, None, 0

    def __enter__(self):
        from websockets.sync.client import connect
        self._ws = connect(f"ws://{self.adresa}/api/websocket", max_size=NAJVIAC_SPRAVY, open_timeout=10, close_timeout=2)
        try:
            self._prijmi()
            self._ws.send(json.dumps({"type": "auth", "access_token": self._token}))
            if self._prijmi().get("type") != "auth_ok":
                raise ChybaTokenu("Home Assistant odmietol prihlásenie, token neplatí")
        except BaseException:
            self._ws.close()
            raise
        return self

    def __exit__(self, *chyba):
        self._ws.close()

    def _prijmi(self) -> dict:
        return json.loads(self._ws.recv(timeout=CAKAJ_HA))

    def zavolaj(self, typ: str, **polia):
        self._id += 1
        self._ws.send(json.dumps({"id": self._id, "type": typ, **polia}))
        while True:
            odpoved = self._prijmi()
            if odpoved.get("id") == self._id:
                if not odpoved.get("success"):
                    raise ChybaHa(str((odpoved.get("error") or {}).get("code") or "bez dôvodu")[:80])
                return odpoved.get("result")


# --- domáca sieť ---------------------------------------------------------------------------------------------------

def _ipv4(hexa: str) -> ipaddress.IPv4Address:
    """Adresa z /proc/net/route, kde je zapísaná šestnástkovo v poradí bajtov stroja."""
    return ipaddress.IPv4Address(int(hexa, 16).to_bytes(4, "little"))


def rozober_trasy(text: str) -> tuple:
    """Router z predvolenej trasy a miestne siete IPv4 z tabuľky trás jadra."""
    brana, siete = None, []
    for riadok in text.splitlines()[1:]:
        p = riadok.split()
        if len(p) < 8:
            continue
        try:
            ciel, cez, maska = _ipv4(p[1]), _ipv4(p[2]), _ipv4(p[7])
            siet = ipaddress.IPv4Network(f"{ciel}/{maska}", strict=False)
        except (ValueError, OverflowError):
            continue
        if siet.prefixlen == 0 and int(cez):
            brana = brana or str(cez)
        elif siet.prefixlen and not int(cez):
            siete.append(siet)
    return brana, siete


def rozober_arp(text: str, adresy: set, mac: set) -> dict:
    """{adresa: MAC} dokončených záznamov ARP, len pre hľadané adresy a MAC. Ostatné zariadenia odtiaľto nevyjdú."""
    von = {}
    for riadok in text.splitlines()[1:]:
        p = riadok.split()
        try:
            hotovy = len(p) >= 4 and int(p[2], 16) & HOTOVY
        except ValueError:
            continue
        m = p[3].lower() if hotovy else ""
        if RE_MAC.fullmatch(m) and m != PRAZDNA_MAC and (p[0] in adresy or m in mac):
            von[p[0]] = m
    return von


def domaca_adresa(text) -> str | None:
    """Adresa telefónu v domácej sieti: súkromná IPv4. Inú program nikdy nepýta."""
    try:
        ip = ipaddress.IPv4Address(text)
    except (ValueError, TypeError):
        return None
    return str(ip) if ip.is_private and not (ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast) else None


def na_prehladanie(adresa: str, siete: list) -> set:
    """Adresy podsiete, v ktorej telefón naposledy bol. Väčšiu než /22 neprezerá celú, len /24 okolo poslednej adresy."""
    ip = ipaddress.IPv4Address(adresa)
    siet = next((s for s in siete if ip in s), None)
    if siet is None or siet.num_addresses - 2 > NAJVIAC_ADRIES:
        siet = ipaddress.IPv4Network(f"{ip}/24", strict=False)
    return {str(a) for a in siet.hosts()}


class Siet:
    """Domáca sieť tohto stroja: len čítanie tabuliek jadra a prázdne datagramy, bez práv správcu."""

    @staticmethod
    def _citaj(cesta: Path) -> str:
        with open(cesta, "rb") as f:
            return f.read(NAJVIAC_CITAT).decode("ascii", "replace")

    def trasy(self) -> tuple:
        try:
            return rozober_trasy(self._citaj(TRASY))
        except OSError:
            return None, []

    def opytaj(self, adresy) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setblocking(False)
            for adresa in adresy:
                try:
                    s.sendto(b"", (adresa, PORT))
                except OSError:              # neznámy sused z minulého pokusu alebo plná fronta; odpoveď povie ARP
                    pass

    def cakaj(self) -> None:
        time.sleep(CAKAJ)

    def najdi(self, adresy: set, mac: set) -> dict:
        return rozober_arp(self._citaj(ARP), adresy, mac)


# --- kto je doma -------------------------------------------------------------------------------------------------------

def _novy() -> dict:
    """mac = telefón, ako ho dom poznal; adresa = kde bol naposledy; od = výber člena v Home Assistante; zaciatok = kedy ho dom
    začal sledovať; videny = kedy odpovedal naposledy; ina = na jeho adrese je teraz iné zariadenie; dovod = prečo stav nie je
    istý."""
    return {"mac": None, "adresa": "", "od": "", "zaciatok": 0.0, "videny": None, "stav": NEVIE, "dovod": "nevidel", "ina": False}


def _pozri(siet, opytat: set, adresy: set, mac: set) -> dict:
    siet.opytaj(sorted(opytat))
    siet.cakaj()
    return siet.najdi(adresy, mac)


def sleduj(vyber: list, stav: dict, siet, teraz: float) -> dict:
    """Jeden pohľad do siete pre telefóny, ktoré si členovia vybrali. Vráti osoba -> záznam s novým stavom. Do `stav` zapíše
    len čas, kedy prezrel podsieť."""
    ludia = {}
    for v in vyber[:NAJVIAC_LUDI]:
        adresa, osoba, od = domaca_adresa(v.get("adresa")), v.get("osoba"), v.get("od")
        if adresa is None or not isinstance(osoba, str) or not isinstance(od, str):
            continue
        pred = stav["ludia"].get(osoba)
        if pred is None or pred["od"] != od:          # nový výber: MAC sa naučí od adresy, z ktorej ho člen urobil
            pred = {**_novy(), "adresa": adresa, "od": od, "zaciatok": teraz}
        ludia[osoba] = dict(pred)
    if not ludia:
        return ludia
    brana, siete = siet.trasy()
    znami = {o["mac"] for o in ludia.values() if o["mac"]}
    # Podľa adresy sa hľadá router, telefón, ktorého MAC dom ešte nepozná, a kto je na poslednej adrese známeho telefónu.
    hladane = {o["adresa"] for o in ludia.values()} | ({brana} if brana else set())
    try:
        najdene = _pozri(siet, hladane, hladane, znami)
        chybaju = {o["mac"] for o in ludia.values() if o["mac"] and o["mac"] not in najdene.values()}
        if chybaju and teraz - stav.get("prehladane", 0) >= PREHLADAJ:
            stav["prehladane"] = teraz
            okolie = set().union(*(na_prehladanie(o["adresa"], siete) for o in ludia.values() if o["mac"] in chybaju))
            najdene |= _pozri(siet, okolie, set(), chybaju)
        router = brana is not None and brana in najdene      # bez predvolenej trasy nemá stroj sieť, ktorej by veril
    except OSError:                                    # bez tabuľky ARP o sieti nevie nič
        najdene, router = {}, False
    for o in ludia.values():
        if o["mac"] is None and o["adresa"] != brana and teraz - o["zaciatok"] < UCENIE and o["adresa"] in najdene:
            o["mac"] = najdene[o["adresa"]]
        kde = next((a for a, m in najdene.items() if o["mac"] and m == o["mac"]), None)
        if kde is not None:
            o["adresa"], o["videny"], o["ina"] = kde, teraz, False
        elif o["mac"] and najdene.get(o["adresa"]) not in (None, o["mac"]):
            o["ina"] = True
    rozhodni(ludia, router, teraz)
    return ludia


def rozhodni(ludia: dict, router: bool, teraz: float) -> None:
    """Doma je, koho sieť práve vidí alebo videla pred menej než pätnástimi minútami. Preč, až keď mlčí dlhšie a sieti sa dá
    veriť. Inak unavailable: osoba sa riadi ostatnými zdrojmi."""
    vidno = any(o["videny"] == teraz for o in ludia.values())
    casy = [o["videny"] for o in ludia.values() if o["mac"] and o["videny"] != teraz]
    naraz = not vidno and len(casy) >= 2 and max(casy) - min(casy) <= NARAZ
    for o in ludia.values():
        if o["videny"] == teraz:
            o["stav"], o["dovod"] = DOMA, ""
        elif o["mac"] is None or o["videny"] is None:
            o["stav"], o["dovod"] = NEVIE, "nevidel"
        elif teraz - o["videny"] < TICHO:
            o["stav"], o["dovod"] = DOMA, ""
        elif not router or naraz or o["ina"]:
            o["stav"], o["dovod"] = NEVIE, "router" if not router else "naraz" if naraz else "ina"
        else:
            o["stav"], o["dovod"] = PREC, ""


def k_osobam(ha, chcem: dict, predpona: str = PREDPONA) -> list:
    """Device_tracker tohto programu je pri osobe člena a nikde inde. `chcem` je účet -> entita. Vráti účty, ktorých osoba sa
    zmeniť nedá: je v configuration.yaml alebo ju účet nemá."""
    osoby = [p for p in (ha.zavolaj("person/list") or {}).get("storage") or [] if isinstance(p, dict)]
    for p in osoby:
        stopy = [t for t in p.get("device_trackers") or [] if isinstance(t, str)]
        # Oba zdroje patria k jednej osobe. Pri obnove ich nepresúvaj na koniec striedavo.
        jeho = chcem.get(p.get("user_id"))
        pozadovane = [jeho] if jeho else []
        if [t for t in stopy if t.startswith(predpona)] != pozadovane:
            nove = [t for t in stopy if not t.startswith(predpona)] + pozadovane
            ha.zavolaj("person/update", person_id=p["id"], device_trackers=nove)
    return sorted(set(chcem) - {p.get("user_id") for p in osoby})


# --- pamäť medzi behmi -----------------------------------------------------------------------------------------------

def zapnuty(profil) -> bool:
    """Modul aj súhlas zapne odpoveď áno na otázku o domácej sieti."""
    return profil.modul(MODUL) and profil.suhlas("pritomnost")


def nacitaj_stav() -> dict:
    """Pokazený súbor znamená len to, že sa začne odznova. Kým sa telefón znova neozve, rozhodujú o osobe ostatné zdroje."""
    try:
        d = json.loads(STAV.read_text(encoding="utf-8"))
        ludia = {str(k): {**_novy(), **v} for k, v in d["ludia"].items() if isinstance(v, dict)}
        return {"cas": float(d.get("cas") or 0), "prehladane": float(d.get("prehladane") or 0), "ludia": ludia}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"cas": 0.0, "prehladane": 0.0, "ludia": {}}


def zapis_stav(stav: dict) -> None:
    """Len posledný stav. Jednotka beží s maskou 0077, súbor prečíta len správca stroja."""
    STAV.parent.mkdir(parents=True, exist_ok=True)
    docasny = STAV.with_name(f"{STAV.name}.docasny-{os.getpid()}")
    docasny.write_text(json.dumps(stav, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(docasny, STAV)


def _iso(cas: float | None) -> str | None:
    return datetime.fromtimestamp(cas, timezone.utc).isoformat(timespec="seconds") if cas else None


def prehlad(profil, stav: dict) -> dict:
    """Pre človeka a skúšku: koľko telefónov sa sleduje a v akom sú stave. Mená, adresy ani MAC nevypíše."""
    pocty: dict = {}
    for o in stav["ludia"].values():
        pocty[o["stav"]] = pocty.get(o["stav"], 0) + 1
    return {"zapnuty": zapnuty(profil), "naposledy": _iso(stav["cas"]), "telefonov": len(stav["ludia"]), "stavy": pocty}


# --- jeden beh -------------------------------------------------------------------------------------------------------

def raz(profil, token: str, *, siet=None, spojenie=Ha, cas=time.time) -> str:
    """Výbery z Home Assistanta, pohľad do siete a stav späť. Kým sa sieť pýta, spojenie s Home Assistantom nedrží."""
    stav = nacitaj_stav()
    if not zapnuty(profil):
        if not STAV.exists():
            return "Modul pritomnost je vypnutý."
        with spojenie(profil.adresa("ha"), token) as ha:
            ha.zavolaj(PRIKAZ, stavy={}, zapnute=False)
            k_osobam(ha, {})
        STAV.unlink(missing_ok=True)
        return "Modul pritomnost je vypnutý. Stavy v Home Assistante aj záznam pri osobách som odstránila."
    with spojenie(profil.adresa("ha"), token) as ha:
        vyber = [v for v in (ha.zavolaj(PRIKAZ) or {}).get("vyber") or [] if isinstance(v, dict)]
    teraz = cas()
    ludia = sleduj(vyber, stav, siet or Siet(), teraz)
    chcem = {v["ucet"]: v["entita"] for v in vyber if v.get("osoba") in ludia and isinstance(v.get("ucet"), str)
             and RE_ENTITA.fullmatch(str(v.get("entita")))}
    with spojenie(profil.adresa("ha"), token) as ha:
        ha.zavolaj(PRIKAZ, stavy={osoba: {"stav": o["stav"], "dovod": o["dovod"], "videny": _iso(o["videny"])}
                                  for osoba, o in ludia.items()})
        bez_osoby = k_osobam(ha, chcem)
    zapis_stav({"cas": teraz, "prehladane": stav.get("prehladane", 0.0), "ludia": ludia})
    if not ludia:
        return "Žiadny člen si sledovanie telefónu v domácej sieti nezapol."
    pocet = {s: sum(o["stav"] == s for o in ludia.values()) for s in (DOMA, PREC, NEVIE)}
    veta = f"Telefóny v domácej sieti: doma {pocet[DOMA]}, preč {pocet[PREC]}, neisté {pocet[NEVIE]}."
    if bez_osoby:
        veta += (f" Účtov bez osoby, ku ktorej sa dá pridať: {len(bez_osoby)}. V Home Assistante im v časti Nastavenia, Ľudia "
                 "priraďte osobu; osobu z configuration.yaml program nemení.")
    return veta


def main(argv: list) -> int:
    if argv not in (["raz"], ["stav"]):
        print("Použitie: kardea_pritomnost.py raz | stav", file=sys.stderr)
        return 2
    try:
        profil = kardea_domacnost.nacitaj()
        if argv[0] == "stav":
            print(json.dumps(prehlad(profil, nacitaj_stav()), ensure_ascii=False, indent=1))
            return 0
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
    except (kardea_domacnost.ChybaProfilu, OSError) as e:
        print(f"Chýba profil domácnosti alebo token ({type(e).__name__}). Najprv dokončite kroky 04-ha a 06-domacnost.",
              file=sys.stderr)
        return 3
    try:
        print(raz(profil, token))
    except ChybaTokenu:
        print("Home Assistant odmietol prihlásenie, vložte nový token (krok 04-ha).", file=sys.stderr)
        return 1
    except Exception as e:                            # text chyby môže niesť adresu, do záznamu ide len druh
        print(f"Home Assistant teraz neodpovedá ({type(e).__name__}). Skúsim to o minútu, doterajší stav v ňom ostáva.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
