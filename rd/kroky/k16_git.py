"""Krok 16-git: Git domu na stroji mozog (docs/SIET.md, Git domu a jeho ponuka).

Založí používateľa redimo-git a jeho sklad s vetvou hlavna z vydania a s vetvou domov, v ktorej sú doplnky domácnosti. Funguje bez
internetu a bez účtu. Kópiu u hostiteľa pripojí len človek príkazom `bin/domov git pripoj <adresa>`, dovtedy časovač nerobí nič.

Čo sa v Gite domu nepodarí, dom nezastaví ani nevráti aktualizáciu, len to pripomenie každá kontrola.
"""
from __future__ import annotations

import json

from rd import git as G
from rd import navrhy as N
from rd.kroky import Krok, Zistenie
from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import nahrad_subor
from rd.stroj import ChybaPrikazu, Nasucho

SLUZBA, CASOVAC = "redimo-domov-git.service", "redimo-domov-git.timer"
RADA = "Spustite krok 16-git."
POKUSOV = 6                          # výpadok hostiteľa, o ktorom sa oplatí hovoriť: šesť pokusov je asi osem hodín


class GitDomu(Krok):
    id = "16-git"
    nazov = "Git domu"
    zavisi = ("06-domacnost",)       # doplnky aj ponuka stoja na profile

    @staticmethod
    def _stav(s) -> dict | None:
        try:
            x = json.loads(s.citaj(f"{G.KDE}/stav.json"))
            return x if isinstance(x, dict) else None
        except (OSError, ChybaPrikazu, ValueError):
            return None

    @staticmethod
    def _otazka(s, otazka: str) -> str:
        return s.spusti(["systemctl", otazka, CASOVAC], over=False, cita=True).text.strip()

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        if not G._je(s, "id", G.POUZIVATEL) or not G._je(s, "test", "-f", G.PROGRAM):
            return [Zistenie(False, "Git domu ešte nie je pripravený.", RADA)]
        if self._otazka(s, "is-active") != "active":
            return [Zistenie(False, "Časovač Gitu domu nebeží.", RADA)]
        stav = self._stav(s)
        if stav is None:
            return [Zistenie(True, "Git domu sa nedá prečítať, dom funguje aj bez neho. Spustite bin/domov git stav.", priznaj=True)]
        return self._obsah(stav)

    @staticmethod
    def _obsah(stav: dict) -> list[Zistenie]:
        """Dom beží aj s týmto, preto je to v poriadku a len sa to pripomína."""
        _, vydanie = G.vydanie_doma()
        priznaj = []
        if vydanie and stav.get("hlavna") != vydanie:
            priznaj.append("V Gite domu ešte nie je hlavná verzia, ktorá v dome beží. Doplní ju bin/domov sprav 16-git."
                           + (f" Dôvod: {stav['porucha']}" if stav.get("porucha") else ""))
        if stav.get("bije"):
            priznaj.append("Nová hlavná verzia a zmena programu vo vetve domov sa bijú. Podrobnosti povie bin/domov git stav.")
        if stav.get("nespojene"):
            priznaj.append("Schválená zmena programu sa do Gitu domu nepremietla. Podrobnosti povie bin/domov git stav.")
        priznaj += [f"Doplnok {m} nie je v Gite domu v novej podobe. Dôvod povie bin/domov git stav."
                    for m, d in sorted(stav.get("doplnky", {}).items()) if d["dovod"]]
        priznaj += [f"Hostiteľ {z['meno']}: {G.chyba_slovom(z['chyba'])}" for z in stav.get("zrkadla", [])
                    if z["chyba"] and (z["chyba"] != "neozyva_sa" or z["pokusov"] >= POKUSOV)]
        pocet = len(stav.get("zrkadla", []))
        return [Zistenie(True, "Git domu je pripravený, " + (f"pripojených hostiteľov: {pocet}." if pocet else "kópia mimo domu pripojená nie "
                                                                                                           "je.")),
                *(Zistenie(True, p, priznaj=True) for p in priznaj)]

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        if not G._je(s, "id", G.POUZIVATEL):
            s.spusti(["useradd", "--system", "--user-group", "--home-dir", G.KDE, "--no-create-home", "--shell", "/usr/sbin/nologin",
                      G.POUZIVATEL])
        s.spusti(["install", "-d", "-m", "755", N.KAM, f"{N.KAM}/siet", G.VYDANIE])
        for meno, zdroj in N.subory_programu().items():
            nahrad_subor(s, zdroj, f"{N.KAM}/{meno}", 0o644)
        if any([nahrad_subor(s, REPO / "instalacia" / "mozog" / "systemd" / j, f"/etc/systemd/system/{j}", 0o644)
                for j in (SLUZBA, CASOVAC)]):
            s.spusti(["systemctl", "daemon-reload"])
        if self._otazka(s, "is-enabled") != "enabled":
            s.spusti(["systemctl", "enable", CASOVAC])
        if self._otazka(s, "is-active") != "active":
            s.spusti(["systemctl", "start", CASOVAC])
        kod, v = G.zosulad(k)
        if not isinstance(s, Nasucho):
            for veta in v["vety"] if kod or v["vety"] else ():
                k.zapis(veta)


KROK = GitDomu()
