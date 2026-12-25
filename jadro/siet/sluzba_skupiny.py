#!/usr/bin/env python3
"""Služba domácej skupiny: raz za minútu zozbiera údaje domu, postráži ostatné domy a dá im, čo im chýba.

  sluzba_skupiny.py sluzba    spúšťa ju redimo-domov-skupina.service; skončí sama, keď už nemá čo robiť

Beží oddelene od služby siete a pod vlastným používateľom: z databázy smie meniť len tabuľky `skupina_*`, z trezora dostane
sieťový kľúč, kľúč uloženia a prístup do Home Assistanta. Do internetu nechodí, zašifrované správy odovzdá cez `most.py`.

Výmena a domáca polovica majú vlastné spojenie s databázou, aby pomalý Home Assistant nezdržal rozhovor s iným domom. Keď sa
spojenie s databázou preruší, služba skončí a systemd ju spustí znova.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
from pathlib import Path

if __package__ in (None, ""):               # spustené ako súbor, balík je o priečinok vyššie
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from siet import most
from siet import skupina as sk
from siet.sluzba_siet import databaza, zapis_naraz
from siet.zapis import ChybaSiete

POUZIVATEL = "redimo-skupina"
STAV = "/var/lib/redimo-skupina/stav.json"
PROFIL = "/etc/kardea/domacnost"
KREDENCIALY = ("sietovy", "ulozenie", "ha_token")
BEZ_TOKENU = "nema"                     # jednotka ho podá, keď prístup do Home Assistanta v trezore ešte nie je
MINUTA = 60
POVELY = 12                             # toľkokrát za minútu sa pozrie, či nečaká povel z iného domu


def kredencialy(prostredie=os.environ) -> dict:
    """Tajomstvá podáva systemd (LoadCredential), nikdy nie sú v prostredí ani v argumente."""
    priecinok = Path(prostredie.get("CREDENTIALS_DIRECTORY") or "/nikde")
    try:
        return {m: (priecinok / m).read_text(encoding="ascii").strip() for m in KREDENCIALY}
    except (OSError, UnicodeDecodeError):
        raise ChybaSiete("kluc", "Služba domácej skupiny nedostala kľúče z trezora. Zopakujte krok 14-siet.") from None


def ohlas_sa(prostredie=os.environ) -> None:
    """Zaseknutú službu systemd spustí znova (WatchdogSec)."""
    if kam := prostredie.get("NOTIFY_SOCKET"):
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as z:
            z.sendto(b"WATCHDOG=1", "\0" + kam[1:] if kam.startswith("@") else kam)


def stav(j: sk.Jadro, zber=None) -> dict:
    """Čo číta krok 14-siet a nočná kontrola: len časy, žiadne mená ani údaje domov."""
    s, ostatne = j.skupina(), j.ostatne()
    poplachy = [j.db.jeden("SELECT MIN(kedy) AS od FROM skupina_oznamy WHERE zdroj='' AND naliehave=1 AND stav='novy'")["od"]]
    if any(j._smie(j.ja, d, "poplachy", None) for d in ostatne):
        poplachy.append(j.db.jeden(
            "SELECT MIN(v.zmenene) AS od FROM skupina_vlastne v WHERE v.polozka='poplachy' AND v.telo IS NOT NULL AND NOT EXISTS "
            "(SELECT 1 FROM skupina_dorucene d WHERE d.polozka=v.polozka AND d.kluc=v.kluc AND d.cislo>=v.cislo)")["od"])
    zmena = (s.listiny[-1]["kedy"] if s.listiny else None) if s else None      # odkedy má kto držať zálohu
    return {"tep": j.cas, "zber": zber, "caka_na_spravcu": j.ja is not None and not j.domacnost().bezi_tu(),
            "poplach_od": min(filter(None, poplachy), default=None),
            "zaloha": sk.stav_zaloh(j)["skupina"]["kedy"], "zaloha_od": zmena if j.drzitelia() else None}


class Sluzba:
    """`vymena` a `dom` sú dve jadrá nad tou istou databázou, každé má vlastné spojenie."""

    def __init__(self, vymena: sk.Jadro, dom: sk.Jadro, token: str, *, cesta_stavu=STAV, profil=PROFIL, domaca=sk.domaca):
        self.vymena, self.dom, self.token = vymena, dom, token
        self.cesta_stavu, self.profil, self._domaca = cesta_stavu, Path(profil), domaca
        self._doma, self._podpis, self._chyby = None, None, {}

    def _podla_profilu(self):
        """Domáca polovica podľa dnešného profilu. Nemá ju počítač, ktorý sa ešte len obnovuje, čaká na potvrdenie správcu
        alebo sa z neho domácnosť odsťahovala. Výmena beží aj tak."""
        podpis = sorted((str(c), c.stat().st_mtime_ns) for c in self.profil.rglob("*.json"))
        if not podpis or self.dom.ja is None or self.token == BEZ_TOKENU or not self.dom.domacnost().bezi_tu():
            return None
        if podpis != self._podpis:
            try:
                nova = self._domaca(self.dom, self.token)
            except Exception:
                if self._doma is None:
                    raise
                return self._doma               # rozrobený profil poplachy nezastaví, platí doterajší
            if self._doma is None:
                self._doma = nova
            for pole in ("zdroje", "napis", "povedz", "vykonaj", "citliva", "citlive_z_domu"):    # stráž si pamätá, kto kedy mlčal
                setattr(self._doma, pole, getattr(nova, pole))
            self._podpis = podpis
        return self._doma

    def minuta(self) -> bool:
        """Zber, stráž a zápis stavu. Vráti, či má služba ešte čo robiť."""
        sk.urci_uzol(self.dom)
        chyby = {}
        try:
            if doma := self._podla_profilu():
                doma.tik()
                chyby = doma.chyby
        except Exception as e:              # neplatný profil; do záznamu len druh chyby
            chyby = {"profil domácnosti": type(e).__name__}
        for cast, chyba in chyby.items():
            if self._chyby.get(cast) != chyba:  # vypnutý Home Assistant nemá zaplniť záznam každú minútu
                print(f"Skupina, {cast}: {chyba}", file=sys.stderr, flush=True)
        self._chyby = chyby
        sk.pripomen_umiestnenie(self.dom)
        kedy = self._doma._zbierane.get("stav") if self._doma else None
        zapis_naraz(self.cesta_stavu, json.dumps(stav(self.dom, kedy and sk._cas(kedy))) + "\n")
        return sk.treba_sluzbu(self.dom)

    def povely(self) -> None:
        """Človek pri dverách iného domu nemá na každý krok čakať celú minútu, potvrdenie platí len dve."""
        try:
            if doma := self._podla_profilu():
                doma.povely()
        except Exception:                   # to isté o chvíľu spraví aj zahlási minuta()
            pass

    async def _pockaj(self) -> None:
        for _ in range(POVELY):
            await asyncio.sleep(MINUTA / POVELY)
            await asyncio.to_thread(self.povely)

    async def bez(self, pocuvaj=most.pocuvaj):
        server = await pocuvaj(sk.Rozhovor(self.vymena))
        try:
            while await asyncio.to_thread(self.minuta):
                sk.urci_uzol(self.vymena)
                ohlas_sa()
                await self._pockaj()
        finally:
            server.close()


def main(argv: list) -> int:
    if argv != ["sluzba"]:
        print("Použitie: sluzba_skupiny.py sluzba", file=sys.stderr)
        return 2
    sys.path.append(sk.PROGRAMY_DOMU)
    try:
        k = kredencialy()
        vymena, dom = (sk.otvor(databaza(POUZIVATEL), k["sietovy"], k["ulozenie"]) for _ in range(2))
        asyncio.run(Sluzba(vymena, dom, k["ha_token"]).bez())
    except ChybaSiete as e:
        print(str(e), file=sys.stderr)
        return 1
    except Exception as e:                  # systemd službu o chvíľu spustí znova
        print(f"Domáca skupina sa prerušila ({type(e).__name__}), skúsi sa znova.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
