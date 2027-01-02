"""Krok 08-hlas: Home Assistant rozumie slovenským povelom a s účtom AI sa dá s asistentkou aj rozprávať.

Najprv poistky: zámky, brány, alarm, kamery, uzávery a ohrev sa hlasu nikdy neponúkajú a do Home Assistanta sa nahrá
strážca, ktorý to overuje pri každom povele. Čo vlastník v profile povolí, o to smie hlas požiadať a potvrdí to človek.
Nové zariadenia ponúka hlasu integrácia hneď, ako pribudnú, časovač ju len poistí. Do modulov ich zaradí jednotka SPUSTAC.
Keď má domácnosť zapnutý modul hlas, pribudne miestny prepis reči a slovenský hlas. Povely fungujú bez
internetu a bez účtu AI. S účtom idú vety, ktorým Home Assistant nerozumie, na bránu modelov domácnosti.
Strážca hlasu (kardea_strazca.py) potom každých päť minút skúša, či to všetko naozaj funguje, a zapisuje, koľko stojí AI.
Hlasové jednotky v izbách nastavuje krok 09-moduly.
"""
from __future__ import annotations

from rd.kroky import Krok, Zistenie
from rd.kroky.k02_mozog import REPO, schema_verzie
from rd.kroky.k03_trezor import nahrad_subor
from rd.kroky.k04_ha import nastav, over_nastavenie, rozbor_zisteni
from rd.kroky.k05_ucty import SIET

POISTKY = "/opt/kardea/bin/kardea_ha_poistky.py"
PROGRAM = "/opt/kardea/bin/kardea_ha_povely.py"
ROZHOVOR = "/opt/kardea/bin/kardea_ha_rozhovor.py"
STRAZCA = "/opt/kardea/bin/kardea_strazca.py"
INTEGRACIA = "/opt/kardea/homeassistant/custom_components/redimo_domov"
PROGRAMY = ("kardea_ha_poistky.py", "kardea_ha_subory.py", "kardea_ha_povely.py", "kardea_ha_rozhovor.py",
            "kardea_ha_priprava.py", "kardea_brana_siet.py", "kardea_brana_config.py", "kardea_domacnost.py", "kardea_vetva.py",
            "kardea_zariadenia.py", "kardea_meno.py", "kardea_strazca.py", "kardea_naklady.py", "kardea_ha_pokoj.py", "kardea_ha_upozornenie.py",
            "kardea_limity.py")
# Tie isté kópie pre Home Assistant aj pre programy domu, ktoré ich hľadajú vedľa seba: meno na stroji -> súbor vo vydaní.
SPOLOCNE = {m: REPO / "jadro" / "homeassistant" / "custom_components" / "redimo_domov" / m
            for m in ("sviatky.py", "triedenie.py")}
SCHEMA, SCHEMA_VERZIA = REPO / "schema" / "008_naklady.sql", 8
ZADANIE = "zadanie_rozhovor.txt.tpl"
CASOVAC, SPUSTAC = "redimo-domov-ponuka.timer", "redimo-domov-zariadenia.path"
SKUSKA, STRAZ = "redimo-domov-strazca.service", "redimo-domov-strazca.timer"
PONUKA, STRAZENIE = ("redimo-domov-ponuka.service", CASOVAC, "redimo-domov-zariadenia.service", SPUSTAC), (SKUSKA, STRAZ)
JEDNOTKY = PONUKA + STRAZENIE
RADA = "Spustite krok 08-hlas."


def subory_strazcu(zdroj) -> list:
    return [c for c in sorted(zdroj.rglob("*")) if c.suffix in (".py", ".json", ".yaml")]


def _zdroj(program, ident):
    # Von smú iba miestne pevné kódy. Otázka cez conversation/process neskúša zvuk ani prepis.
    if ident is None:
        return "bez_odpovede"
    if ident in ("profil", "spojenie"):
        return ident
    if program == "dohlad" and ident == "ziva_rec":
        return "ziva_rec"
    if program == "povely":
        return {"skuska": "textova_otazka", "izby": "izby", "asistent": "asistent"}.get(ident, "nerozpoznany")
    return program


class Hlas(Krok):
    id = "08-hlas"
    nazov = "Slovenské povely a rozhovor"
    zavisi = ("05-ucty", "06-domacnost")
    clovek = "V aplikácii Home Assistant otvorte Assist a napíšte alebo povedzte: zapni svetlo v obývačke."

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        mena = []
        getattr(k, "zdroje", {})[self.id] = mena
        if s is None:
            mena.append("mozog")
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        z = []
        for program, zdroj, co in ((POISTKY, "poistky", "Poistky citlivých zariadení ešte nie sú nastavené."),
                                  (PROGRAM, "povely", "Slovenské povely ešte nie sú nastavené."),
                                  (ROZHOVOR, "rozhovor", "Rozhovor s asistentkou ešte nie je nastavený.")):
            vystup = s.spusti([program, "over"], cas=300, over=False, cita=True)
            z.extend(rozbor_zisteni(vystup.text, co, RADA, oznac=lambda ident, zdroj=zdroj: mena.append(_zdroj(zdroj, ident))))
        mena.append("ponuka")
        caka = self._cakaju(s, PONUKA)
        z.append(Zistenie(caka, "Nové zariadenia sa ponúkajú samy a čo hlas ovláda, sa kontroluje aspoň každých 5 minút." if caka
                          else "Čo hlas ovláda, sa samo nekontroluje. Nepoznal by nové svetlo ani neprišiel o premenovanú bránu.",
                          RADA))
        nestrazi = "Či hlas funguje, teraz nikto nestráži."
        if self._cakaju(s, STRAZENIE):
            vystup = s.spusti([STRAZCA, "stav"], over=False, cita=True)
            return z + rozbor_zisteni(vystup.text, nestrazi, RADA, oznac=lambda ident: mena.append(_zdroj("dohlad", ident)))
        mena.append("casovac")
        return z + [Zistenie(False, nestrazi, RADA)]

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        self._prenes_strazcu(s)                 # najprv triedenie, časovač medzitým spúšťa poistky, ktoré ho potrebujú
        for meno in PROGRAMY:
            nahrad_subor(s, REPO / "jadro" / "kardea" / "bin" / meno, f"/opt/kardea/bin/{meno}", 0o755)
        nahrad_subor(s, REPO / "jadro" / "kardea" / "data" / ZADANIE, f"/opt/kardea/data/{ZADANIE}", 0o644)
        # Poradie je dôležité: hlas sa nezapne skôr, než sú citlivé zariadenia mimo jeho dosahu.
        k.zapis("Zámky, brány a alarm dávam mimo dosahu hlasu.")
        self._nastav(s, POISTKY, 2700)          # pri prvom nasadení a po zmene strážcu sa Home Assistant reštartuje
        self._zapni_jednotky(s, PONUKA)
        k.zapis("Nastavujem slovenské povely; prvé sťahovanie prepisu a hlasu trvá niekoľko minút.")
        self._nastav(s, PROGRAM, 5400)
        # Krok 05 bežal skôr, než mala domácnosť profil. Adresu Home Assistanta brána pustí až teraz.
        k.zapis("Nastavujem rozhovor s asistentkou.")
        self._nastav(s, SIET, 120)
        self._nastav(s, ROZHOVOR, 900)
        verzie = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"], over=False, cita=True).text
        if SCHEMA_VERZIA not in schema_verzie(verzie):
            s.spusti(["mariadb", "kardea"], vstup=SCHEMA.read_text(encoding="utf-8"), cas=300)
        self._zapni_jednotky(s, STRAZENIE)
        s.spusti(["systemctl", "start", SKUSKA], cas=1000, over=False)         # prvá skúška hneď, výsledok povie kontrola

    def _prenes_strazcu(self, s) -> None:
        zdroj = REPO / "jadro" / "homeassistant" / "custom_components" / "redimo_domov"
        s.spusti(["install", "-d", "-m", "755", INTEGRACIA, f"{INTEGRACIA}/translations"])
        for cesta in subory_strazcu(zdroj):
            nahrad_subor(s, cesta, f"{INTEGRACIA}/{cesta.relative_to(zdroj).as_posix()}", 0o644)
        for meno, cesta in SPOLOCNE.items():
            nahrad_subor(s, cesta, f"/opt/kardea/bin/{meno}", 0o644)

    def _stav(self, s, otazka: str, jednotka: str) -> str:
        return s.spusti(["systemctl", otazka, jednotka], over=False, cita=True).text.strip()

    def _cakaju(self, s, jednotky: tuple) -> bool:
        """Službu spúšťa časovač alebo zmena súboru, preto stačí, že čakajú tie."""
        return all(self._stav(s, "is-active", j) == "active" and self._stav(s, "is-enabled", j) == "enabled"
                   for j in jednotky if not j.endswith(".service"))

    def _zapni_jednotky(self, s, jednotky: tuple) -> None:
        zmena = [nahrad_subor(s, REPO / "instalacia" / "mozog" / "systemd" / meno, f"/etc/systemd/system/{meno}", 0o644)
                 for meno in jednotky]
        if any(zmena):
            s.spusti(["systemctl", "daemon-reload"])
        for jednotka in (j for j in jednotky if not j.endswith(".service")):
            if self._stav(s, "is-enabled", jednotka) != "enabled":
                s.spusti(["systemctl", "enable", jednotka])
            if any(zmena) or self._stav(s, "is-active", jednotka) != "active":
                s.spusti(["systemctl", "restart", jednotka])

    def _nastav(self, s, program: str, cas: int) -> None:
        over_nastavenie(nastav(s, [program, "nastav"], cas, f"Program {program} nedokončil nastavenie.", RADA))


KROK = Hlas()
