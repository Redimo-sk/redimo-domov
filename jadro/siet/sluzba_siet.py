#!/usr/bin/env python3
"""Služba siete domácností: každých desať minút si s ôsmimi susedmi a centrálou vymení, čo komu chýba (docs/SIET.md).

  sluzba_siet.py sluzba    beží stále; spúšťa ju redimo-domov-siet.service

Beží ako vlastný používateľ. Dostane len sieťový kľúč, z databázy vidí len tabuľky `siet_*` a von smie len tam, kam
ju pustí redimo-domov-siet-ochrana.service. Keď sieť nejde, nič iné v domácnosti sa nezmení: služba skúša ďalej
a stav v zrozumiteľných slovách zapisuje do súboru, ktorý číta krok 14-siet.

Domáca skupina má tým istým spojením vlastný rozhovor (`Sluzba.pripoj_skupinu`). Vedie ho iný proces, táto služba len podáva
zašifrované správy (`most.py`). Obsah nevidí a do stavu siete sa skupina nedostane. Sieťový kľúč však majú obe služby, bez neho
sa uzol nespojí: kto by túto službu celkom ovládol, vedel by sa v skupine vydávať za tento dom. Oddeliť aj to by vedel len
druhý kľúč domu zapísaný v jeho listinách.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if __package__ in (None, ""):               # spustené ako súbor, balík je o priečinok vyššie
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from siet import most
from siet import preukaz as pr
from siet import sklad as sk
from siet import spojenie as sp
from siet import vymena as vy
from siet import zapis
from siet.zapis import ChybaSiete, proto

VYDANIE = "/etc/redimo-domov/siet/vydanie.json"
NASTAVENIE = "/etc/redimo-domov/siet/nastavenie.json"
STAV = "/var/lib/redimo-siet/stav.json"
POUZIVATEL = "redimo-siet"
KREDENCIAL = "sietovy"
INTERVAL = 600
INTERVAL_SKUPINY = 60
NAJLEPSICH, NAHODNYCH = 4, 4
NARAZ = 4                       # rozhovorov súčasne, kvôli pamäti


def _teraz() -> datetime:
    return datetime.now(timezone.utc)


def par_zo_semienka(text: str):
    """Sieťový kľúč z trezora: 32 náhodných bajtov ako base64url."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    text = text.strip()
    if not zapis.KLUC(text):
        raise ChybaSiete("kluc", "Sieťový kľúč z trezora nemá správny tvar. Zopakujte krok 14-siet.")
    return proto.par(Ed25519PrivateKey.from_private_bytes(zapis.z_b64url(text)))


def nacitaj_kluc(prostredie=os.environ):
    """Kľúč podáva systemd (LoadCredential), nikdy nie je v prostredí ani v argumente."""
    priecinok = prostredie.get("CREDENTIALS_DIRECTORY")
    try:
        text = Path(priecinok or "/nikde", KREDENCIAL).read_text(encoding="ascii")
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
    if not any(p["uzol"] == preukaz["uzol"] and pr.podpisal(preukaz, p["pracovny"]) for p in poverenia):
        raise ChybaSiete("podpis", "Preukaz centrály vo vydaní nie je podpísaný jej kľúčom. Sieť sa nespojí.")
    return v


def velkost_siete(db) -> int:
    """Koľko bajtov zaberajú tabuľky siete."""
    r = db.jeden("SELECT SUM(data_length+index_length) AS n FROM information_schema.tables "
                 "WHERE table_schema=DATABASE() AND LEFT(table_name,5)='siet_'")
    return int(r["n"] or 0)


# --- stav pre človeka -----------------------------------------------------------------------------------------


def _pocet(n: int, jeden: str, dva: str, vela: str) -> str:
    return f"{n} {jeden if n == 1 else dva if 2 <= n <= 4 else vela}"


def vety(s: dict) -> list:
    """Stav zrozumiteľnými slovami. O domácej skupine tu nesmie byť ani slovo."""
    v = [f"Som {s['kto_som']}." if s["kto_som"] else
         "Ešte nemám preukaz siete, preto zatiaľ nič neposielam ani neprijímam."]
    v.append(f"Poznám {_pocet(s['uzlov'], 'uzol', 'uzly', 'uzlov')}.")
    v.append(f"Naposledy som si vymenil zápisy {s['posledna_vymena'][:16].replace('T', ' o ')} UTC."
             if s["posledna_vymena"] else "Zápisy som si ešte s nikým nevymenil.")
    c = s["caka"]
    v.append(f"Tri iné uzly ešte nepotvrdili {_pocet(c['pocet'], 'môj zápis', 'moje zápisy', 'mojich zápisov')}, "
             f"najstarší je z {c['od']}." if c["pocet"] else "Na odoslanie nič nečaká.")
    if s["ina_uzavierka"]:
        v.append(f"Niektorý sused má od čísla {s['ina_uzavierka']} iné uzávierky. Nič som nezmazal, rozhodnú pravidlá siete.")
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
                 nahoda=None, miesto=None, kniznica=None, cesty=None):
        self.sklad, self.semienko, self.par, self.vydanie, self.nastavenie = sklad, semienko, par, vydanie, nastavenie
        self.teraz, self.cesta_stavu, self.nahoda = teraz, cesta_stavu, nahoda or random.SystemRandom()
        stary = _json_subor(cesta_stavu)
        self.posledna = stary.get("posledna_vymena")
        self.strop = vy.Strop(teraz, miesto=miesto or (lambda: velkost_siete(sklad.db)), stav=stary.get("prenos"))
        self.vymena = vy.Vymena(sklad, None, par, teraz=teraz, strop=self.strop)
        self.kniznica, self.skupina, self.prekazka = kniznica, None, ""
        self.spojenia = sp.Spojenia(cesty or [], teraz=teraz)
        self._poplach = asyncio.Event()
        self._zalozeny = False

    # --- kto som ---

    def zaklad(self):
        """Kľúče centrály z vydania do skladu a vlastný kód podľa sieťového kľúča. Preukaz môže prísť aj neskôr."""
        if not self._zalozeny:
            for p in self.vydanie["poverenia"]:
                self.sklad.pridaj_poverenie(p)
            self.sklad.pridaj_preukaz(self.vydanie["preukaz_centraly"])
            self._zalozeny = True
        moj = self.par.jwk["x"]
        for r in self.sklad.db.riadky("SELECT uzol, preukaz FROM siet_preukazy ORDER BY seria DESC"):
            if json.loads(r["preukaz"])["sietovy"] == moj:
                self.vymena.uzol = r["uzol"]
                return
        self.vymena.uzol = None

    def kluc_centraly(self) -> str:
        p = self.sklad.preukaz(self.sklad.centrala()) if self.sklad.centrala() else None
        return (p or self.vydanie["preukaz_centraly"])["sietovy"]

    # --- s kým sa rozprávam ---

    def susedia(self) -> list:
        """Centrála, štyria najlepší a štyria náhodní. Tabuľku hodnotenia služba ešte nemá, preto je zatiaľ najlepší ten,
        kto má hlas a je v sieti najdlhšie."""
        centrala = self.kluc_centraly()
        ostatni = [p for u, p in self.sklad.uzly().items()
                   if u != self.vymena.uzol and p["sietovy"] != centrala and not self.vymena.susedia.mlci(p["sietovy"])]
        ostatni.sort(key=lambda p: (not p["hlas"], self.sklad._preukazy(p["uzol"])[0]["od_uzavierky"], p["uzol"]))
        zvysok = ostatni[NAJLEPSICH:]
        nahodni = self.nahoda.sample(zvysok, min(NAHODNYCH, len(zvysok)))
        return [centrala] + [p["sietovy"] for p in ostatni[:NAJLEPSICH] + nahodni]

    async def kolo(self) -> int:
        """Jedna výmena so všetkými susedmi. Vráti, s koľkými sa podarila. Nedostupný sused nikoho nezdrží."""
        self.zaklad()
        if self.vymena.uzol is None:
            self.zapis_stav()
            return 0
        self._tep()
        naraz = asyncio.Semaphore(NARAZ)

        async def jeden(kto):
            async with naraz:
                return await self.spojenia.rozhovor(kto, sp.OZNACENIE_SIETE, lambda: self.vymena.rozhovor(kto))
        vysledky = await asyncio.gather(*map(jeden, self.susedia()), return_exceptions=True)
        chyby = [v for v in vysledky if isinstance(v, BaseException)]
        dobre = sum(1 for v in vysledky if isinstance(v, vy.Priebeh) and not v.dovod)
        if dobre:
            self.posledna = self.teraz().strftime("%Y-%m-%dT%H:%M:%SZ")
        self.zapis_stav()
        if chyby:                       # databáza: o tom, že nejde sieť, hovorí Priebeh
            raise chyby[0]
        return dobre

    def _tep(self):
        """Raz denne povie „žijem“ uzol, ktorý môže byť v rade. Centrála ho posiela vlastným programom."""
        p = self.sklad.preukaz(self.vymena.uzol)
        verzia = self.vydanie.get("verzia")
        if (not p or not p["rada"] or p["uzol"] == self.sklad.centrala() or not self.vymena.dobehol
                or not proto.VERZIA(verzia)):       # vývojová verzia číslo vydania nemá
            return
        cas, stary, u = self.teraz().strftime("%Y-%m-%dT%H:00:00Z"), self.sklad.tep(p["uzol"]), self.sklad.posledna()
        if stary is None or stary["cas"][:10] < cas[:10]:
            self.sklad.vloz_tep(zapis.tep(self.par, uzol=p["uzol"], verzia=verzia,
                                          uzavierka=(u["cislo"], u["id"]), cas=cas), self.teraz())
            self.vymena.zmena()

    # --- domáca skupina ---

    def pripoj_skupinu(self, skupina: sp.Skupina):
        """Druhý, oddelený rozhovor tým istým spojením. Obsah a kľúč dodá skupina."""
        self.skupina = skupina

    def poplach(self):
        """Skupina má poplach: výmena s jej domami začne hneď."""
        self._poplach.set()

    def _odpovedz_skupine(self, kto, bajty):
        """Uzol bez skupiny odpovie rovnako ako uzol, ktorý volajúceho v skupine nemá: vôbec."""
        return self.skupina.odpovedz(kto, bajty) if self.skupina else None

    async def kolo_skupiny(self):
        if self.skupina is None:
            return
        moj = self.par.jwk["x"]
        await asyncio.gather(*(self.spojenia.rozhovor(d, sp.OZNACENIE_SKUPINY, lambda d=d: self.skupina.rozhovor(d))
                               for d in sorted(self.skupina.clenovia()) if d != moj), return_exceptions=True)

    # --- stav ---

    def stav(self) -> dict:
        s = {"cas": self.teraz().strftime("%Y-%m-%dT%H:%M:%SZ"), "kto_som": self.vymena.uzol,
             "uzlov": len(set(self.sklad.uzly()) - {self.vymena.uzol}), "posledna_vymena": self.posledna,
             "caka": self.vymena.caka() if self.vymena.uzol else {"pocet": 0, "od": None},
             "ina_uzavierka": self.vymena.ina_uzavierka, "umlcanych": self.vymena.susedia.umlcanych(),
             "prenos": self.strop.stav(), "prekazka": self.prekazka}
        return {**s, "vety": vety(s)}

    def zapis_stav(self):
        zapis_naraz(self.cesta_stavu, json.dumps(self.stav(), ensure_ascii=False, indent=1) + "\n")

    # --- beh ---

    async def otvor_cesty(self) -> list:
        """HTTPS centrály a relé z podpísaného zoznamu. Keď iroh nejde, ostane centrála a stav povie prečo."""
        z, n = self.vydanie["zoznam"], self.nastavenie
        if z["centrala"]:
            self.spojenia.cesty.append(sp.CestaHttps(z["centrala"], self.par, self.kluc_centraly(), teraz=self.teraz))
        obsluhy = {sp.OZNACENIE_SIETE: self.vymena.odpovedz, sp.OZNACENIE_SKUPINY: self._odpovedz_skupine}
        try:
            c = sp.CestaIroh(zapis.z_b64url(self.semienko), sp.vyber_rele(z, n.get("dobrovolnicke_rele") is True),
                             priame=n.get("priame_spojenie") is True, kniznica=self.kniznica)
            await c.spusti(obsluhy)
        except ChybaSiete as e:
            self.prekazka = str(e)
            return []
        except Exception as e:          # chyba knižnice pri štarte nesmie zobrať aj cestu cez centrálu
            self.prekazka = f"Spojenie cez relé sa nepodarilo otvoriť ({type(e).__name__}). Skúsi sa po reštarte služby."
            return []
        self.spojenia.cesty.append(c)
        return [asyncio.create_task(c.prijimaj(obsluhy))]

    async def _slucka(self, praca, interval, budik=None):
        """Chyba jedného kola nezastaví ďalšie. Do záznamu ide len jej druh, nikdy obsah."""
        while True:
            try:
                await praca()
            except Exception as e:
                print(f"Kolo sa nepodarilo ({type(e).__name__}), skúsi sa znova.", file=sys.stderr, flush=True)
                if type(e).__name__ in ("OperationalError", "InterfaceError"):
                    raise                   # spojenie s databázou sa samo neobnoví, systemd službu spustí znova
            cakaj = interval * self.nahoda.uniform(0.9, 1.1)
            if budik is None:
                await asyncio.sleep(cakaj)
            else:
                try:
                    await asyncio.wait_for(budik.wait(), cakaj)
                except asyncio.TimeoutError:
                    pass
                budik.clear()

    async def bez(self):
        self.zaklad()
        ulohy = await self.otvor_cesty()
        ulohy += [asyncio.create_task(self._slucka(self.kolo, INTERVAL)),
                  asyncio.create_task(self._slucka(self.kolo_skupiny, INTERVAL_SKUPINY, self._poplach))]
        if self.skupina is not None:
            ulohy.append(asyncio.create_task(most.sleduj_prednost(self.skupina, self.poplach)))
        try:
            await asyncio.gather(*ulohy)
        finally:
            await self.spojenia.zavri()


def databaza(pouzivatel: str = POUZIVATEL):
    """Vlastný používateľ databázy cez unix_socket, vidí len svoje tabuľky."""
    import kardea_kanal as kanal
    import pymysql
    return kanal.Ulozisko(pymysql.connect(
        unix_socket="/run/mysqld/mysqld.sock", user=pouzivatel, database="kardea", autocommit=True, connect_timeout=4,
        read_timeout=30, write_timeout=30, charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor))


def main(argv: list) -> int:
    if argv != ["sluzba"]:
        print("Použitie: sluzba_siet.py sluzba", file=sys.stderr)
        return 2
    try:
        vydanie = over_vydanie(_json_subor(VYDANIE))
        semienko, par = nacitaj_kluc()
        sluzba = Sluzba(sk.Sklad(databaza(), vydanie["hlavny"]), semienko, par, vydanie, _json_subor(NASTAVENIE))
        sluzba.pripoj_skupinu(most.Most())      # kým dom skupinu nemá, most mlčí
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
