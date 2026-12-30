#!/usr/bin/env python3
"""Služba siete domácností: každých desať minút si s ôsmimi susedmi a centrálou vymení, čo komu chýba (docs/SIET.md).

  sluzba_siet.py sluzba    beží stále; spúšťa ju redimo-domov-siet.service

Beží ako vlastný používateľ. Dostane len kľúče spojení, z databázy vidí len tabuľky `siet_*` a von smie len tam, kam
ju pustí redimo-domov-siet-ochrana.service. Keď sieť nejde, nič iné v domácnosti sa nezmení: služba skúša ďalej
a stav v zrozumiteľných slovách zapisuje do súboru, ktorý číta krok 14-siet.

Domáca skupina má vlastný kľúč spojenia a vlastný rozhovor. Obsah pozná len druhý proces (`most.py`).
Pri prechode zo staršej verzie ešte používajú oba protokoly tú istú adresu. Pri odchode sa toto spojenie
vždy zavrie. Adresa zostane len skupine a pri novom pripojení dostane sieť iný kľúč.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import os
import random
import secrets
import signal
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if __package__ in (None, ""):               # spustené ako súbor, balík je o priečinok vyššie
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from siet import dovera as do
from siet import most
from siet import pero as pe
from siet import podpisovac as po
from siet import preukaz as pr
from siet import sklad as sk
from siet import spojenie as sp
from siet import vymena as vy
from siet import zapis
from siet.schranka import Schranka
from siet.zapis import ChybaSiete, proto

VYDANIE = "/etc/redimo-domov/siet/vydanie.json"
NASTAVENIE = "/etc/redimo-domov/siet/nastavenie.json"
STAV = "/var/lib/redimo-siet/stav.json"
KONIEC = "/run/redimo-siet/koniec.json"     # v pamäti stroja: prežije reštart služby, nie obnovu počítača zo zálohy
PECAT = "/var/lib/redimo-siet/pecat.json"   # to isté pri riadnom vypnutí; služba ju pri štarte hneď zmaže, v zálohe preto nie je
PECAT_PLATI = timedelta(minutes=15)         # reštart počítača trvá menej, obnova zo zálohy vypnutého stroja býva neskôr
POUZIVATEL = "redimo-siet"
KREDENCIAL = "sietovy"
INTERVAL = 600
INTERVAL_BEZ_NIKOHO = 120       # keď sa kolo nepodarilo s nikým alebo vlastný zápis ešte nikto nemá: desať minút sa nečaká
INTERVAL_SKUPINY = 60
INTERVAL_PERA = 10              # ako rýchlo si služba všimne, že človek schválil zápis
NAJLEPSICH, NAHODNYCH = 4, 4
KANDIDATOV = 4                  # navyše pre dom, ktorý môže byť v rade: s nimi sa dohodne, keď centrála mlčí
RADA_PLATI = timedelta(hours=1)     # staršiu správu programu člena rady stav neuvedie
NARAZ = 4                       # rozhovorov súčasne, kvôli pamäti
REZIA_RELE = 25 * 1024 * 1024   # denne: jedno relé, na ktorom dom drží spojenie a každú minútu tromi pokusmi meria odozvu
SUBEH = ((1020,), (1205,), (1213,))     # MariaDB: riadok medzitým zmenil iný proces, čakalo sa na zámok; stačí ďalšie kolo
ODCHOD = "odchod"               # riadok schránky podľa sieťového kľúča, s ktorým dom zo siete odišiel; ten sa už nepoužije


def _teraz() -> datetime:
    return datetime.now(timezone.utc)


def par_zo_semienka(text: str):
    """Sieťový kľúč z trezora: 32 náhodných bajtov ako base64url."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    text = text.strip()
    if not zapis.KLUC(text):
        raise ChybaSiete("kluc", "Sieťový kľúč z trezora nemá správny tvar. Zopakujte krok 14-siet.")
    return proto.par(Ed25519PrivateKey.from_private_bytes(zapis.z_b64url(text)))


def nacitaj_kluc(prostredie=os.environ, meno=KREDENCIAL):
    """Kľúč podáva systemd (LoadCredential), nikdy nie je v prostredí ani v argumente."""
    priecinok = prostredie.get("CREDENTIALS_DIRECTORY")
    try:
        text = Path(priecinok or "/nikde", meno).read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError):
        raise ChybaSiete("kluc", "Služba nedostala sieťový kľúč. Zopakujte krok 14-siet.") from None
    return text.strip(), par_zo_semienka(text)


def _json_subor(cesta) -> dict:
    try:
        x = json.loads(Path(cesta).read_text(encoding="utf-8"))
        return x if isinstance(x, dict) else {}
    except (OSError, ValueError):
        return {}


def over_vydanie(v: dict) -> dict:
    """Hlavný kľúč, poverenia, preukaz a zoznam relé centrály z vydania. Neúplné vydanie sieť nespustí."""
    try:
        hlavny, poverenia, preukaz, zoznam = (v[k] for k in ("hlavny", "poverenia", "preukaz_centraly", "zoznam"))
    except KeyError:
        raise ChybaSiete("vydanie", "Súbor siete z vydania nie je úplný. Zopakujte krok 14-siet.") from None
    if not zapis.KLUC(hlavny) or not poverenia or not preukaz or not zoznam:
        raise ChybaSiete("vydanie", "Toto vydanie ešte nemá údaje centrály, sieť sa zatiaľ nespája.")
    sp.over_zoznam(zoznam, poverenia, hlavny)
    pr.skontroluj(preukaz)
    if proto.VERZIA(v.get("verzia")) and v.get("skusobny") is not True and any(p["uzol"] == pr.SKUSOBNY_UZOL for p in poverenia):
        raise ChybaSiete("skusobna", "Vydanie nesie kľúče skúšobnej centrály, patria len do laboratória. Sieť sa nespojí.")
    if not any(p["uzol"] == preukaz["uzol"] and pr.podpisal(preukaz, p["pracovny"]) for p in poverenia):
        raise ChybaSiete("podpis", "Preukaz centrály vo vydaní nie je podpísaný jej kľúčom. Sieť sa nespojí.")
    return v


def velkost_siete(db) -> int:
    """Koľko bajtov zaberajú tabuľky siete."""
    r = db.jeden("SELECT SUM(data_length+index_length) AS n FROM information_schema.tables "
                 "WHERE table_schema=DATABASE() AND LEFT(table_name,5)='siet_'")
    return int(r["n"] or 0)


# --- stav pre človeka -----------------------------------------------------------------------------------------


RADA = {
    "clen": "Váš dom je v rade siete: keď centrála mlčí, sám pomáha uzatvárať deň, vy nemusíte robiť nič, a keď to nechcete, vypne "
            "to bin/domov siet rada vypnut.",
    "vybor": "Váš dom je vo výbore svojej časti siete: raz denne sám overí jej súhrn, vy nemusíte robiť nič, a keď to nechcete, "
             "vypne to bin/domov siet rada vypnut.",
    "kandidat": "Váš dom v rade siete teraz nie je, ale môže sa do nej dostať, robiť s tým nemusíte nič.",
    "odmietol": "Pomoc v rade siete ste vypli, na domácnosť to nemá vplyv a znova ju zapne bin/domov siet rada zapnut.",
    None: "Váš dom nie je v rade siete ani vo výbore, nič sa od neho nečaká.",
}


def _pocet(n: int, jeden: str, dva: str, vela: str) -> str:
    return f"{n} {jeden if n == 1 else dva if 2 <= n <= 4 else vela}"


def veta_o_odchode(den: str) -> str:
    """`den` je deň, keď sa to dom dozvedel. Kedy ho majiteľ odhlásil, pokyn nenesie: dom mohol byť vtedy vypnutý."""
    d = datetime.strptime(den, "%Y-%m-%d")
    return (f"Dom sa {d.day}. {d.month}. {d.year} dozvedel, že zo siete odišiel, doma ide všetko ďalej, rozpísané zápisy ostali "
            "u vás a znova sa pripojí príkazom bin/domov siet pripoj.")


def vety(s: dict) -> list:
    """Stav zrozumiteľnými slovami. O domácej skupine tu nesmie byť ani slovo. Dom, ktorý zo siete odišiel, nemá poruchu: povie
    sa to jedinou vetou."""
    if s.get("odisiel"):
        return [veta_o_odchode(s["odisiel"]["den"])]
    v = [f"Som {s['kto_som']}." if s["kto_som"] else
         "Ešte nemám preukaz siete, preto zatiaľ nič neposielam ani neprijímam. Požiada oň človek: bin/domov siet preukaz."]
    v.append(f"Poznám {_pocet(s['uzlov'], 'uzol', 'uzly', 'uzlov')}.")
    v.append(f"Naposledy som si vymenil zápisy {s['posledna_vymena'][:16].replace('T', ' o ')} UTC."
             if s["posledna_vymena"] else "Zápisy som si ešte s nikým nevymenil.")
    c, n = s["caka"], s["navrhy"] or {"pocet": 0, "na_cloveka": 0}
    if c["pocet"]:
        v.append(f"Iné uzly ešte nepotvrdili {_pocet(c['pocet'], 'môj zápis', 'moje zápisy', 'mojich zápisov')}, "
                 f"najstarší je z {c['od']}.")
    if n["pocet"]:
        v.append(f"Ešte neodišlo: {_pocet(n['pocet'], 'schválený zápis', 'schválené zápisy', 'schválených zápisov')}. "
                 f"{n['preco']}".strip())
    if n["na_cloveka"]:
        v.append(f"Na vás čaká {_pocet(n['na_cloveka'], 'zápis', 'zápisy', 'zápisov')}: bin/domov siet odide.")
    if not c["pocet"] and not n["pocet"] and not n["na_cloveka"]:
        v.append("Na odoslanie nič nečaká.")
    if s["ina_uzavierka"]:
        v.append(f"Niektorý sused má od čísla {s['ina_uzavierka']} iné uzávierky. Nič som nezmazal, rozhodnú pravidlá siete.")
    r = s.get("rada")
    if r:
        v.append(RADA[r["rola"]] + (f" Práve čaká: {r['caka']}" if r["caka"] and r["rola"] in ("clen", "vybor") else ""))
    if s.get("dovera"):
        v.append("Komu váš dom verí najviac: " + " ".join(f"{x['uzol']}. {x['veta']}" for x in s["dovera"]))
    if s["umlcanych"]:
        v.append(f"Dočasne neodpovedám {_pocet(s['umlcanych'], 'susedovi', 'susedom', 'susedom')}, poslali nezmysel.")
    return v + ([s["prekazka"]] if s["prekazka"] else [])


def zapis_naraz(cesta, obsah: str):
    cesta = Path(cesta)
    docasny = cesta.with_name(cesta.name + ".novy")
    docasny.write_text(obsah, encoding="utf-8")
    os.replace(docasny, cesta)


# --- služba -------------------------------------------------------------------------------------------------------


class Sluzba:
    """`sklad` je otvorený sklad, `vydanie` overené `over_vydanie`. Cesty sa dajú podstrčiť v skúške."""

    def __init__(self, sklad, semienko: str, par, vydanie: dict, nastavenie: dict, *, cesta_stavu=STAV, teraz=_teraz,
                 nahoda=None, miesto=None, kniznica=None, cesty=None, podpisovac=None, cesta_konca=KONIEC,
                 cesta_pecate=PECAT, skupinovy=None):
        self.sklad, self.semienko, self.par, self.vydanie, self.nastavenie = sklad, semienko, par, vydanie, nastavenie
        self.teraz, self.cesta_stavu, self.nahoda = teraz, cesta_stavu, nahoda or random.SystemRandom()
        stary = _json_subor(cesta_stavu)
        # Výmena iného uzla ani neplatný dátum nie sú dôkazom spojenia po obnove.
        self._spojeny = False  # po štarte musí prísť skutočná výmena tohto uzla
        self._uzol_stavu = stary.get("kto_som")
        self.posledna = None
        try:
            kedy = datetime.strptime(stary["posledna_vymena"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if self._uzol_stavu and kedy <= teraz():
                self.posledna = stary["posledna_vymena"]
        except (KeyError, TypeError, ValueError):
            pass
        self.strop = vy.Strop(teraz, miesto=miesto or (lambda: velkost_siete(sklad.db)), stav=stary.get("prenos"))
        self.vymena, self.schranka = vy.Vymena(sklad, None, par, teraz=teraz, strop=self.strop), Schranka(sklad)
        self.vymena.pri_odchode = self._uloz_odchod
        self.kniznica, self.skupina, self.prekazka = kniznica, None, ""
        self.spojenia = sp.Spojenia(cesty or [], teraz=teraz)
        self.spojenia_skupiny = sp.Spojenia([], teraz=teraz)
        self._sem_sk, par_sk = skupinovy or (semienko, par)
        self._adresa_sk = par_sk.jwk["x"]
        self._prijem_sk = None
        self.pero, self.podpisovac = pe.Pero(sklad, teraz=teraz), podpisovac
        self.cesta_konca, self.cesta_pecate, self._pecat = cesta_konca, cesta_pecate, None
        self._poplach, self._schvalene = asyncio.Event(), asyncio.Event()
        self._zalozeny = False
        self._prijem_siete = None

    # --- kto som ---

    def zaklad(self):
        """Kľúče centrály z vydania do skladu. Dom s platným preukazom pokračuje aj bez centrály."""
        if not self._zalozeny:
            for p in self.vydanie["poverenia"]:
                if self.sklad.pridaj_poverenie(p).dovod == "seria":     # pod tým číslom má dom poverenie od iného hlavného kľúča
                    raise ChybaSiete("ina_siet", "Vydanie patrí inej sieti, než v akej je tento dom, napríklad skúšobnej. Dom sa "
                                     "nespojí, kým sa jeho denník z pôvodnej siete nevymaže.")
            self.sklad.pridaj_preukaz(self.vydanie["preukaz_centraly"])
            self._zalozeny = True
        moj = self.par.jwk["x"]
        if self.odisiel():
            self.vymena.uzol = None
            return
        for r in self.sklad.db.riadky("SELECT uzol, preukaz FROM siet_preukazy ORDER BY seria DESC"):
            preukaz = json.loads(r["preukaz"])
            if preukaz["sietovy"] == moj:
                platny = self.sklad.preukaz(r["uzol"])
                # Prvý už overený preukaz môže predbehnúť prvú uzávierku.
                # Uzol sa musí predstaviť, aby ju získal. Stav ho ešte neoznačí za pripojený.
                zacina = (preukaz["seria"] == 1 and self.sklad.posledna()["cislo"] == 0
                          and not self.sklad._zrusenia(r["uzol"]))
                if not zacina and (not platny or platny["sietovy"] != moj):
                    continue
                if self._uzol_stavu != r["uzol"]:
                    self._spojeny = False
                    self.posledna = None
                self._uzol_stavu = self.vymena.uzol = r["uzol"]
                self._zapoj_radu()
                return
        self._spojeny = False
        self._uzol_stavu = self.vymena.uzol = self.posledna = None

    def _zapoj_radu(self):
        """Programu člena rady povie, ktorý uzol som. Schránku rady dostane výmena, len keď dom v rade byť môže a človek to
        nevypol."""
        uzol = self.vymena.uzol
        if self.schranka.daj("ja") != uzol:
            self.schranka.uloz("ja", "", uzol)
        smie = self.nastavenie.get("rada") is not False and self.schranka.kandidat(uzol) is not None
        self.vymena.rada, self.vymena.clen = (self.schranka, self.schranka.pre_centralu) if smie else (None, None)
        # V malej sieti hodnotenie počíta každý, vo veľkej len výbor úseku.
        self.vymena.tabulky = not self.sklad.deleny() or any(uzol in (self.sklad.vybor(u) or ()) for u, _ in self.sklad.drzane())

    def odisiel(self) -> dict | None:
        """{"den"}, keď dom s týmto sieťovým kľúčom zo siete odišiel. S novými kľúčmi sa pripája ako nový dom."""
        return self.schranka.daj(ODCHOD, self.par.jwk["x"])

    def _uloz_odchod(self):
        """Výmena ju volá v tej istej transakcii, v ktorej sklad zmazal všetko o tomto dome. Ostane len deň, keď sa to dom dozvedel,
        a že sa tento kľúč viac neozve. Čo človek schválil a nikto iný ešte neprevzal, sa mu vráti na rozhodnutie."""
        self.schranka.uloz(ODCHOD, self.par.jwk["x"], {"den": self.teraz().strftime("%Y-%m-%d")})
        self.schranka.zmaz("ja")
        self.pero.po_odchode()

    def _odisiel(self):
        """Odchod je už zapísaný, služba len zabudne, kým bola."""
        self.vymena.odisiel = self.vymena.uzol = self.vymena.rada = self.vymena.clen = self.sklad._pise = None

    def _bez_spojeni(self) -> bool:
        return bool(self.odisiel())

    async def _zavri_siet(self):
        if self._prijem_siete:
            self._prijem_siete.cancel()
            await asyncio.gather(self._prijem_siete, return_exceptions=True)
            self._prijem_siete = None
        await self.spojenia.zavri()
        self.spojenia.cesty.clear()
        self._poplach.set()       # stará spoločná adresa môže ďalej slúžiť iba skupine

    def _odpovedz_sieti(self, kto, bajty):
        if self.odisiel() or self.vymena.odisiel:
            return None
        return self.vymena.odpovedz(kto, bajty)

    def kluc_centraly(self) -> str:
        centrala = self.sklad.centrala(self.sklad.posledna()["cislo"] + 1)      # aj tá, ktorá len preberá vedenie
        p = self.sklad.preukaz(centrala) if centrala else None
        return (p or self.vydanie["preukaz_centraly"])["sietovy"]

    # --- s kým sa rozprávam ---

    def susedia(self) -> list:
        """Centrála, štyria, ktorým dom najviac verí, a štyria náhodní. O kom dom nič nevie, toho predíde ten, kto má hlas a je
        v sieti najdlhšie. Komu dom neverí, medzi najlepších sa nedostane. Keď má sieť viac úsekov, vyberá výmena a centrála je len
        pre toho, kto nemá nikoho: milión domov by nezvládla."""
        centrala = self.kluc_centraly()
        if self.sklad.deleny() and (vybrani := self.vymena.koho_volat(self.nahoda)):
            return vybrani
        ostatni = [p for u, p in self.sklad.uzly().items()
                   if u != self.vymena.uzol and p["sietovy"] != centrala and not self.vymena.susedia.mlci(p["sietovy"])]
        dovera = self.vymena.dovera()
        poradie = {u: i for i, u in enumerate(dovera.susedia([p["uzol"] for p in ostatni]))}
        ostatni.sort(key=lambda p: (*(-x for x in dovera.poradie(p["uzol"])), not p["hlas"], poradie[p["uzol"]]))
        najlepsi = [p for p in ostatni if dovera.daj(p["uzol"]).ponuknut][:NAJLEPSICH]
        zvysok = [p for p in ostatni if p not in najlepsi]
        nahodni = self.nahoda.sample(zvysok, min(NAHODNYCH, len(zvysok)))
        vybrani = najlepsi + nahodni
        kandidati = [p for p in ostatni if p["rada"] and p not in vybrani] if self.vymena.rada else []
        vybrani += self.nahoda.sample(kandidati, min(KANDIDATOV, len(kandidati)))
        return [centrala] + [p["sietovy"] for p in vybrani]

    async def kolo(self) -> int | None:
        """Jedna výmena so všetkými susedmi. Vráti, s koľkými sa podarila, a nulu, keď sa má zopakovať skôr. Nedostupný sused nikoho
        nezdrží. Dom, ktorý zo siete odišiel, nevolá nikoho, len zapíše stav, a vráti None."""
        self.zaklad()
        if self.odisiel():
            self._odisiel()
            if self.spojenia.cesty or self._prijem_siete:
                await self._zavri_siet()
            self.zapis_stav()
            return None
        if self.vymena.uzol is None:
            await self._stiahni_preukaz()
            if self.odisiel():
                self._odisiel()
                await self._zavri_siet()
                self.zapis_stav()
                return None
        if self.vymena.uzol is None:
            self.zapis_stav()
            return 0
        self._tep()
        await self._napis()
        self.zapis_stav()               # výmena smie trvať dlho, o vlastnom zápise má stav hovoriť pravdu hneď
        naraz = asyncio.Semaphore(NARAZ)

        async def jeden(kto):
            async with naraz:
                return await self.spojenia.rozhovor(kto, sp.OZNACENIE_SIETE, lambda: self.vymena.rozhovor(kto))
        susedia = self.susedia()
        vysledky = await asyncio.gather(*map(jeden, susedia), return_exceptions=True)
        chyby = [v for v in vysledky if isinstance(v, BaseException)]
        dobre = sum(1 for v in vysledky if isinstance(v, vy.Priebeh) and not v.dovod)
        if dobre:
            self.posledna = self.teraz().strftime("%Y-%m-%dT%H:%M:%SZ")
        self._spojeny = dobre > 0 and not chyby
        self._kontakt(dict(zip(susedia, vysledky)))
        if self.vymena.odisiel:
            self._odisiel()
            self.zapis_stav()
            await self._zavri_siet()
            return None
        if self.podpisovac is not None:
            self.pero.prevzate(self.vymena.uzol)
        self.zapis_stav()
        if chyby:                       # databáza: o tom, že nejde sieť, hovorí Priebeh
            raise chyby[0]
        return 0 if dobre < len(susedia) and self._nikto_nema_moje() else dobre

    def _nikto_nema_moje(self) -> bool:
        """Posledný vlastný zápis ešte nemá nijaký iný dom, napríklad po výpadku linky. Na také kolo sa desať minút nečaká."""
        ja, cislo = self.vymena.uzol, self._moj_koniec()["cislo"]
        return cislo > 0 and not set(self.sklad.potvrdili(ja, ja, cislo)) - {self.sklad.centrala()}

    async def _stiahni_preukaz(self):
        """Preukaz vydaný na tento sieťový kľúč má centrála, človek ho nemusí prenášať. Kým ho nevydala, odpovie „neznamy“."""
        centrala = self.kluc_centraly()
        await self.spojenia.rozhovor(centrala, sp.OZNACENIE_SIETE, lambda: self.vymena.stiahni(centrala))
        self.zaklad()

    # --- vlastné zápisy ---

    async def _napis(self):
        """Čo človek schválil, dostane podpis a ide do denníka. Najprv však treba vedieť, kde denník končí. Zisťuje sa to hneď po
        štarte, aj keď nič nečaká: neskôr už iné uzly nemusia byť dostupné."""
        if self.podpisovac is None:
            return
        try:
            if self.sklad._pise != self.vymena.uzol or self._moj_koniec() != _json_subor(self.cesta_konca):
                await self._zisti_koniec()          # aj keď sa zo zálohy vrátila databáza a služba pritom bežala
            if self.pero.odosli(self.vymena.uzol, self.podpisovac):
                self.vymena.zmena()
                self._zapis_koniec()
        except ChybaSiete as e:
            self.pero.prekazka(str(e))

    def _moj_koniec(self) -> dict:
        k = self.sklad._koniec(self.vymena.uzol)
        return {"uzol": self.vymena.uzol, "cislo": k["cislo"] if k else 0, "id": k and k["id"]}

    def _zapis_koniec(self):
        zapis_naraz(self.cesta_konca, json.dumps(self._moj_koniec()) + "\n")

    async def _zisti_koniec(self):
        """Po reštarte služby stačí vlastný záznam v pamäti stroja, po riadnom reštarte počítača pečať. Inak sa treba opýtať iných
        uzlov: keby bol počítač obnovený zo zálohy, denník by sa rozdvojil. Kým sa to nezistí, dom nepíše ani nepečatí."""
        self.sklad._pise, pecat, self._pecat = None, self._pecat, None
        if self._moj_koniec() in (_json_subor(self.cesta_konca), pecat):
            self.sklad._pise = self.vymena.uzol
            self._zapis_koniec()
            return
        vyzva, odpovede = proto.b64url(secrets.token_bytes(16)), []
        for kto in self.susedia():
            o = await self.spojenia.rozhovor(kto, sp.OZNACENIE_SIETE, lambda kto=kto: self.vymena.zisti_koniec(kto, vyzva))
            if isinstance(o, tuple):
                odpovede.append(o)
        chyba = None
        for dokaz in (*(d for *_, d in odpovede if d), None):       # zlý dôkaz jedného suseda nesmie zastaviť písanie
            try:
                self.sklad.obnov_koniec(self.vymena.uzol, vyzva, [(p, h) for p, h, _ in odpovede], dokaz)
                self._zapis_koniec()
                return
            except ChybaSiete as e:
                chyba = chyba or e
        raise chyba

    def prevezmi_pecat(self):
        """Pečať platí na jediný štart a chvíľu po riadnom vypnutí."""
        p = _json_subor(self.cesta_pecate)
        Path(self.cesta_pecate).unlink(missing_ok=True)
        kedy = datetime.strptime(p["cas"], "%Y-%m-%dT%H:%M:%S%z") if p else None
        if kedy and timedelta() <= self.teraz() - kedy <= PECAT_PLATI:
            self._pecat = p["koniec"]

    def zapecat(self):
        """Pri riadnom vypnutí, ako posledná vec. Len keď sa v tomto behu koniec denníka overil."""
        if self.vymena.uzol is not None and self.sklad._pise == self.vymena.uzol:
            zapis_naraz(self.cesta_pecate, json.dumps({"koniec": self._moj_koniec(),
                                                       "cas": self.teraz().strftime("%Y-%m-%dT%H:%M:%S%z")}) + "\n")

    async def _sleduj_pero(self):
        if self.podpisovac is not None and self.vymena.uzol is not None and self.pero.ma_co_poslat():
            self._schvalene.set()
    def _kontakt(self, vysledky):
        """Komu sa dom dovolal. Podľa toho člen rady posúdi, či centrála naozaj mlčí, alebo je bez spojenia len tento dom.
        Za živú sa berie každá odpoveď, aj odmietnutie."""
        centrala, teraz = self.kluc_centraly(), self.teraz().strftime("%Y-%m-%dT%H:%M:%SZ")
        zastihol = {k for k, v in vysledky.items() if isinstance(v, vy.Priebeh) and v.dovod not in ("nedostupny", "prerusene")}
        k = self.schranka.daj("kontakt") or {"skusane": None, "centrala": None, "iny": None}
        for co, plati in (("skusane", centrala in vysledky), ("centrala", centrala in zastihol), ("iny", bool(zastihol - {centrala}))):
            if plati:
                k[co] = teraz
        self.schranka.uloz("kontakt", "", k)

    def _tep(self):
        """Raz denne povie „žijem“ uzol, ktorý môže byť v rade. Centrála ho posiela vlastným programom."""
        p = self.sklad.preukaz(self.vymena.uzol)
        verzia = self.vydanie.get("verzia")
        if (not p or not p["rada"] or self.nastavenie.get("rada") is False or p["uzol"] == self.sklad.centrala() or not self.vymena.dobehol
                or not proto.VERZIA(verzia)):       # vývojová verzia číslo vydania nemá
            return
        cas, stary, u = self.teraz().strftime("%Y-%m-%dT%H:00:00Z"), self.sklad.tep(p["uzol"]), self.sklad.posledna()
        # Po novej uzávierke znova: do rady ide len ten, koho posledný tep pozná tú aktuálnu, a prvé kolo po polnoci ju ešte nemá.
        if stary is None or stary["cas"][:10] < cas[:10] or stary["uzavierka"][0] < u["cislo"]:
            self.sklad.vloz_tep(zapis.tep(self.par, uzol=p["uzol"], verzia=verzia,
                                          uzavierka=(u["cislo"], u["id"]), cas=cas), self.teraz())
            self.vymena.zmena()

    # --- domáca skupina ---

    def pripoj_skupinu(self, skupina: sp.Skupina):
        """Obsah a šifrovanie rozhovoru dodá skupina."""
        self.skupina = skupina

    def poplach(self):
        """Skupina má poplach: výmena s jej domami začne hneď."""
        self._poplach.set()

    def _odpovedz_skupine(self, kto, bajty):
        """Uzol bez skupiny odpovie rovnako ako uzol, ktorý volajúceho v skupine nemá: vôbec."""
        return self.skupina.odpovedz(kto, bajty) if self.skupina else None

    async def _zavri_skupinu(self):
        if self._prijem_sk:
            self._prijem_sk.cancel()
            await asyncio.gather(self._prijem_sk, return_exceptions=True)
            self._prijem_sk = None
        await self.spojenia_skupiny.zavri()
        self.spojenia_skupiny.cesty.clear()

    async def kolo_skupiny(self):
        if self.skupina is None:
            return
        clenovia = self.skupina.clenovia()
        if not clenovia and not getattr(self.skupina, "pritomna", False):
            if self._prijem_sk:
                await self._zavri_skupinu()
            return
        cesty = self.spojenia_skupiny
        if self._adresa_sk == self.par.jwk["x"] and not self._bez_spojeni():
            cesty = self.spojenia      # pôvodná adresa pred prvým odchodom
        elif not cesty.cesty:
            if self._bez_spojeni() and (self.spojenia.cesty or self._prijem_siete):
                return                # kolo siete ešte zatvára pôvodné spojenie
            ulohy = await self._rele(cesty, self._sem_sk, {sp.OZNACENIE_SKUPINY: self._odpovedz_skupine})
            if not ulohy:
                return
            self._prijem_sk = ulohy[0]
        await asyncio.gather(*(cesty.rozhovor(d, sp.OZNACENIE_SKUPINY, lambda d=d: self.skupina.rozhovor(d))
                               for d in sorted(clenovia) if d != self._adresa_sk), return_exceptions=True)

    # --- stav ---

    def stav(self) -> dict:
        uzly = self.sklad.uzly()
        preukaz = uzly.get(self.vymena.uzol)
        plati = preukaz is not None and preukaz["sietovy"] == self.par.jwk["x"]
        s = {"cas": self.teraz().strftime("%Y-%m-%dT%H:%M:%SZ"), "kto_som": self.vymena.uzol,
             "preukaz_plati": plati, "spojeny": plati and self._spojeny,
             "uzlov": len(set(uzly) - {self.vymena.uzol}), "posledna_vymena": self.posledna,
             "caka": self.vymena.caka() if self.vymena.uzol else {"pocet": 0, "od": None},
             "navrhy": self.pero.cakaju() if self.podpisovac else None,         # centrála zápisy takto nepíše
             "ina_uzavierka": self.vymena.ina_uzavierka, "umlcanych": self.vymena.susedia.umlcanych(),
             "prenos": self.strop.stav(), "prekazka": self.prekazka, "rada": self._stav_rady(), "odisiel": self.odisiel(),
             "dovera": do.prehlad(self.vymena.dovera())}
        return {**s, "vety": vety(s)}

    def _stav_rady(self):
        """{"rola", "caka"} z posledného behu programu člena rady, alebo None, keď hodinu nebežal."""
        s = self.schranka.daj("stav")
        if not s or s["cas"] < (self.teraz() - RADA_PLATI).strftime("%Y-%m-%dT%H:%M:%SZ"):
            return None
        return {"rola": s["rola"], "caka": s["caka"]}

    def zapis_stav(self):
        zapis_naraz(self.cesta_stavu, json.dumps(self.stav(), ensure_ascii=False, indent=1) + "\n")

    # --- beh ---

    async def otvor_cesty(self) -> list:
        """HTTPS centrály a relé z podpísaného zoznamu. Keď iroh nejde, ostane centrála a stav povie prečo."""
        if self._bez_spojeni():
            return []
        z = self.vydanie["zoznam"]
        if z["centrala"]:
            self.spojenia.cesty.append(sp.CestaHttps(z["centrala"], self.par, self.kluc_centraly(), teraz=self.teraz))
        obsluhy = {sp.OZNACENIE_SIETE: self._odpovedz_sieti}
        if self._adresa_sk == self.par.jwk["x"]:
            obsluhy[sp.OZNACENIE_SKUPINY] = self._odpovedz_skupine
        ulohy = await self._rele(self.spojenia, self.semienko, obsluhy)
        self._prijem_siete = ulohy[0] if ulohy else None
        return ulohy

    async def _rele(self, cesty, semienko, obsluhy):
        z = self.vydanie["zoznam"]
        # Aj pri dočasnej chybe má relé jedinú prijímaciu úlohu. Centrála
        # a bežné kolá medzitým pokračujú. Podpísaný zoznam a voľby sa nemenia.
        n = self.nastavenie
        try:
            cesta = sp.CestaIroh(zapis.z_b64url(semienko), sp.vyber_rele(z, n.get("dobrovolnicke_rele") is True),
                                 priame=n.get("priame_spojenie") is True, kniznica=self.kniznica)
        except ChybaSiete as e:
            self.prekazka = str(e)
            return []
        except Exception as e:
            self.prekazka = f"Príprava relé zlyhala ({type(e).__name__}). Skontrolujte knižnicu a vydanie."
            return []
        # Réžiu odlož ešte pred prvým kolom cez centrálu. Pri obnove ju neodrátaj znova.
        self.strop.na_den -= REZIA_RELE * len(cesta.rele)
        otvorena = await self._otvor_rele(cesty, cesta, obsluhy)
        if otvorena is None:
            return []
        return [asyncio.create_task(self._prijem_rele(cesty, cesta, obsluhy, otvorena))]

    async def _otvor_rele(self, cesty, cesta, obsluhy) -> bool | None:
        """Pri chybe ochrany sa o ďalšie otvorenie nepokúšame."""
        try:
            await asyncio.wait_for(cesta.spusti(obsluhy), timeout=sp.CAS_SPOJENIA)
        except ChybaSiete as e:
            self.prekazka = str(e)
            return None
        except Exception as e:
            self.prekazka = f"Relé sa nepodarilo otvoriť ({type(e).__name__}). Spojenie obnovím automaticky."
            return False
        cesty.cesty.append(cesta)
        self.prekazka = ""
        return True

    async def _prijem_rele(self, cesty, cesta, obsluhy, otvorena):
        """Opakujeme iba otvorenie po dočasnej chybe, nikdy odoslanie zápisu."""
        pauza = INTERVAL_BEZ_NIKOHO
        while otvorena is False:
            await asyncio.sleep(pauza * self.nahoda.uniform(0.9, 1.1))
            pauza = min(INTERVAL, 2 * pauza)
            otvorena = await self._otvor_rele(cesty, cesta, obsluhy)
        if otvorena:
            await cesta.prijimaj(obsluhy)

    async def _slucka(self, praca, interval, budik=None):
        """Chyba jedného kola nezastaví ďalšie. Do záznamu ide len jej druh, nikdy obsah."""
        while True:
            cakaj = interval
            try:
                if await praca() == 0:
                    cakaj = min(interval, INTERVAL_BEZ_NIKOHO)
            except Exception as e:
                print(f"Kolo sa nepodarilo ({type(e).__name__}), skúsi sa znova.", file=sys.stderr, flush=True)
                if type(e).__name__ in ("OperationalError", "InterfaceError") and e.args[:1] not in SUBEH:
                    raise                   # spojenie s databázou sa samo neobnoví, systemd službu spustí znova
            cakaj *= self.nahoda.uniform(0.9, 1.1)
            if budik is None:
                await asyncio.sleep(cakaj)
            else:
                try:
                    await asyncio.wait_for(budik.wait(), cakaj)
                except asyncio.TimeoutError:
                    pass
                budik.clear()

    async def bez(self):
        if self.podpisovac is not None:
            self.prevezmi_pecat()
            asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, asyncio.current_task().cancel)    # systemd zastavuje
        self.zaklad()
        async def dohliadni(prijem):
            try:
                await prijem
            except asyncio.CancelledError:
                if not self._bez_spojeni():
                    raise

        ulohy = [asyncio.create_task(dohliadni(u)) for u in await self.otvor_cesty()]
        ulohy += [asyncio.create_task(self._slucka(self.kolo, INTERVAL, self._schvalene)),
                  asyncio.create_task(self._slucka(self._sleduj_pero, INTERVAL_PERA)),
                  asyncio.create_task(self._slucka(self.kolo_skupiny, INTERVAL_SKUPINY, self._poplach))]
        if self.skupina is not None:
            ulohy.append(asyncio.create_task(most.sleduj_prednost(self.skupina, self.poplach)))
        try:
            await asyncio.gather(*ulohy)
        finally:
            # Pred uzavretím ciest ukonči aj čakajúcu obnovu relé.
            for uloha in ulohy:
                uloha.cancel()
            await asyncio.gather(*ulohy, return_exceptions=True)
            if self.podpisovac is not None:
                self.zapecat()
            await asyncio.gather(self._zavri_siet(), self._zavri_skupinu())


def databaza(pouzivatel: str = POUZIVATEL):
    """Vlastný používateľ databázy cez unix_socket, vidí len svoje tabuľky."""
    import kardea_kanal as kanal
    import pymysql
    return kanal.Ulozisko(pymysql.connect(
        unix_socket="/run/mysqld/mysqld.sock", user=pouzivatel, database="kardea", autocommit=True, connect_timeout=4,
        read_timeout=30, write_timeout=30, charset="utf8mb4", init_command=kanal.STROP_SPOJENIA,
        cursorclass=pymysql.cursors.DictCursor), zamok="redimo-siet")


def main(argv: list) -> int:
    if argv != ["sluzba"]:
        print("Použitie: sluzba_siet.py sluzba", file=sys.stderr)
        return 2
    try:
        vydanie = over_vydanie(_json_subor(VYDANIE))
        semienko, par = nacitaj_kluc()
        sluzba = Sluzba(sk.Sklad(databaza(), vydanie["hlavny"]), semienko, par, vydanie, _json_subor(NASTAVENIE),
                        podpisovac=functools.partial(po.popros, pe.SOKET), skupinovy=nacitaj_kluc(meno="skupina"))
        sluzba.pripoj_skupinu(most.Most())      # kým dom skupinu nemá, most mlčí
        with contextlib.suppress(asyncio.CancelledError):       # riadne zastavenie
            asyncio.run(sluzba.bez())
    except ChybaSiete as e:
        print(str(e), file=sys.stderr)
        return 1
    except Exception as e:              # systemd službu o chvíľu spustí znova
        print(f"Sieť sa nedala spustiť ({type(e).__name__}), skúsi sa znova.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
