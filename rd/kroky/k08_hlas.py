"""Krok 08-hlas: Home Assistant rozumie slovenským povelom a s účtom AI sa dá s Kardeou aj rozprávať.

Najprv poistky: zámky, brány, alarm, kamery, uzávery a ohrev sa hlasu nikdy neponúkajú a do Home Assistanta sa nahrá
strážca, ktorý to overuje pri každom povele. Čo vlastník v profile povolí, o to smie hlas požiadať a potvrdí to človek.
Bezpečné nové zariadenia potom hlasu ponúka časovač.
Keď má domácnosť zapnutý modul hlas, pribudne miestny prepis reči a slovenský hlas. Povely fungujú bez
internetu a bez účtu AI. S účtom idú vety, ktorým Home Assistant nerozumie, na bránu modelov domácnosti.
Hlasové jednotky v izbách nastavuje krok 09-moduly.
"""
from __future__ import annotations

from rd.kroky import Krok, Zistenie
from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import nahrad_subor
from rd.kroky.k04_ha import rozbor_zisteni
from rd.kroky.k05_ucty import SIET
from rd.stroj import ChybaPrikazu

POISTKY = "/opt/kardea/bin/kardea_ha_poistky.py"
PROGRAM = "/opt/kardea/bin/kardea_ha_povely.py"
ROZHOVOR = "/opt/kardea/bin/kardea_ha_rozhovor.py"
INTEGRACIA = "/opt/kardea/homeassistant/custom_components/redimo_domov"
TRIEDENIE = "triedenie.py"                      # tá istá kópia pre strážcu v Home Assistante aj pre poistky
PROGRAMY = ("kardea_ha_poistky.py", "kardea_ha_subory.py", "kardea_ha_povely.py", "kardea_ha_rozhovor.py",
            "kardea_ha_priprava.py", "kardea_brana_siet.py", "kardea_brana_config.py", "kardea_domacnost.py")
ZADANIE = "zadanie_rozhovor.txt.tpl"
CASOVAC = "redimo-domov-ponuka.timer"
JEDNOTKY = ("redimo-domov-ponuka.service", CASOVAC)
RADA = "Spustite krok 08-hlas."


def subory_strazcu(zdroj) -> list:
    return [c for c in sorted(zdroj.rglob("*")) if c.suffix in (".py", ".json")]


class Hlas(Krok):
    id = "08-hlas"
    nazov = "Slovenské povely a rozhovor"
    zavisi = ("05-ucty", "06-domacnost")
    clovek = "V aplikácii Home Assistant otvorte Assist a napíšte alebo povedzte: zapni svetlo v obývačke."

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        z = [z for program, co in ((POISTKY, "Poistky citlivých zariadení ešte nie sú nastavené."),
                                   (PROGRAM, "Slovenské povely ešte nie sú nastavené."),
                                   (ROZHOVOR, "Rozhovor s Kardeou ešte nie je nastavený."))
             for z in rozbor_zisteni(s.spusti([program, "over"], cas=300, over=False, cita=True).text, co, RADA)]
        caka = self._stav(s, "is-active") == "active" and self._stav(s, "is-enabled") == "enabled"
        z.append(Zistenie(caka, "Čo hlas ovláda, sa kontroluje aspoň každých 10 minút." if caka
                          else "Čo hlas ovláda, sa samo nekontroluje. Nepoznal by nové svetlo ani neprišiel o premenovanú bránu.", RADA))
        return z

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        self._prenes_strazcu(s)                 # najprv triedenie, časovač medzitým spúšťa poistky, ktoré ho potrebujú
        for meno in PROGRAMY:
            nahrad_subor(s, REPO / "jadro" / "kardea" / "bin" / meno, f"/opt/kardea/bin/{meno}", 0o755)
        nahrad_subor(s, REPO / "jadro" / "kardea" / "data" / ZADANIE, f"/opt/kardea/data/{ZADANIE}", 0o644)
        # Poradie je dôležité: hlas sa nezapne skôr, než sú citlivé zariadenia mimo jeho dosahu.
        k.zapis("Zámky, brány a alarm dávam mimo dosahu hlasu.")
        self._nastav(s, POISTKY, 2700)          # pri prvom nasadení a po zmene strážcu sa Home Assistant reštartuje
        self._zapni_casovac(s)
        k.zapis("Nastavujem slovenské povely; prvé sťahovanie prepisu a hlasu trvá niekoľko minút.")
        self._nastav(s, PROGRAM, 5400)
        # Krok 05 bežal skôr, než mala domácnosť profil. Adresu Home Assistanta brána pustí až teraz.
        k.zapis("Nastavujem rozhovor s Kardeou.")
        self._nastav(s, SIET, 120)
        self._nastav(s, ROZHOVOR, 900)

    def _prenes_strazcu(self, s) -> None:
        zdroj = REPO / "jadro" / "homeassistant" / "custom_components" / "redimo_domov"
        s.spusti(["install", "-d", "-m", "755", INTEGRACIA, f"{INTEGRACIA}/translations"])
        for cesta in subory_strazcu(zdroj):
            nahrad_subor(s, cesta, f"{INTEGRACIA}/{cesta.relative_to(zdroj).as_posix()}", 0o644)
        nahrad_subor(s, zdroj / TRIEDENIE, f"/opt/kardea/bin/{TRIEDENIE}", 0o644)

    def _stav(self, s, otazka: str) -> str:
        return s.spusti(["systemctl", otazka, CASOVAC], over=False, cita=True).text.strip()

    def _zapni_casovac(self, s) -> None:
        zmena = [nahrad_subor(s, REPO / "instalacia" / "mozog" / "systemd" / meno, f"/etc/systemd/system/{meno}", 0o644)
                 for meno in JEDNOTKY]
        if any(zmena):
            s.spusti(["systemctl", "daemon-reload"])
        if self._stav(s, "is-enabled") != "enabled":
            s.spusti(["systemctl", "enable", CASOVAC])
        if any(zmena) or self._stav(s, "is-active") != "active":
            s.spusti(["systemctl", "restart", CASOVAC])

    def _nastav(self, s, program: str, cas: int) -> None:
        zle = [z for z in rozbor_zisteni(s.spusti([program, "nastav"], cas=cas, over=False).text,
                                         f"Program {program} nedokončil nastavenie.", RADA) if not z.ok]
        if zle:
            raise ChybaPrikazu(" ".join(f"{z.co} {z.rada}" for z in zle))


KROK = Hlas()
