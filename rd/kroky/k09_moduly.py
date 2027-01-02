"""Krok 09-moduly: hlásenia, svetlá a ďalšie moduly podľa docs/MODULY.md v Home Assistante.

Krok prenesie programy a moduly na stroj mozog a spustí kardea_moduly.py. Ten z profilu vyplní zapnuté moduly, vypnuté
odstráni a poistku teploty nasadí vždy. Pred modulmi založí zoznam úloh, s ktorým niektorý pracuje
(kardea_ha_pripomienky.py), po nich pripraví stránku Domov (kardea_ha_stranka.py) a nastaví hlasové jednotky v izbách
(kardea_ha_satelity.py). Čo je zapnuté, mení `bin/domov modul zapni|vypni <id>`: zmení len profil a nový
profil najprv skontroluje. V Home Assistante sa zmena prejaví až týmto krokom.

Modul pritomnost nie je v Home Assistante, ale program s časovačom na stroji mozog (kardea_pritomnost.py). Časovač beží vždy:
pri vypnutom module program len upratá, čo po ňom ostalo, a zapnutie či vypnutie sa preto prejaví do minúty.
"""
from __future__ import annotations

import json

from rd.kroky import Krok, Zistenie
from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import nahrad_subor
from rd.kroky.k04_ha import nastav, over_nastavenie, rozbor_zisteni
from rd.kroky.k06_domacnost import NAVRH, nacitaj_profil, zapis_profil
from rd.kroky.k08_hlas import KROK as HLAS, SPOLOCNE
from rd.stroj import ChybaPrikazu
from rd.suhlasy import VLASTNY_SUHLAS

KARDEA = "/opt/kardea"
PROGRAM = f"{KARDEA}/bin/kardea_moduly.py"
SATELITY = f"{KARDEA}/bin/kardea_ha_satelity.py"
SLOVA = "/var/lib/kardea/satelity.json"          # program si sem zapíše, na čo hlasové jednotky počúvajú
STRANKA = f"{KARDEA}/bin/kardea_ha_stranka.py"
ZOZNAMY = f"{KARDEA}/bin/kardea_ha_pripomienky.py"
SO_ZOZNAMOM = ("nakup",)                          # moduly, ktorým zoznam zakladá tento krok; pamat a agenti majú vlastné kroky
PROGRAMY = ("kardea_ucenie_udaje.py", "kardea_moduly.py", "kardea_pamat.py", "kardea_ha_subory.py", "kardea_ha_poistky.py", "kardea_ha_povely.py",
            "kardea_ha_priprava.py", "kardea_domacnost.py", "kardea_ha_satelity.py", "kardea_ha_pomoc.py",
            "kardea_ha_stranka.py", "kardea_suhlasy.py", "kardea_vetva.py", "kardea_doplnok.py", "kardea_ha_pripomienky.py",
            "kardea_brana_config.py", "kardea_pritomnost.py", "kardea_ucenie.py")
POVOD = ("povod.json", "kardea/bin/kardea_povod.py")    # v repozitári pod jadro/, na stroji pod /opt/kardea/
UCENIE = "redimo-domov-ucenie.service"
PRITOMNOST = ("redimo-domov-pritomnost.service", "redimo-domov-pritomnost.timer")
PRIECINKY = ("moduly", "homeassistant")       # v repozitári pod jadro/, na stroji pod /opt/kardea/
RADA = "Spustite krok 09-moduly."
# Moduly mimo Home Assistanta a krok, ktorý ich obsluhuje.
KROKY = {"kanal": "11-kanal", "agenti": "10-agenti", "siet": "14-siet"}


def subory_vydania() -> dict:
    """Súbory modulov a makier: cesta na stroji -> súbor v repozitári."""
    jadro = REPO / "jadro"
    return {f"{KARDEA}/{c.relative_to(jadro).as_posix()}": c for p in PRIECINKY for c in sorted((jadro / p).rglob("*"))
            if c.is_file() and c.suffix != ".pyc"}


def zavislosti(id_: str) -> tuple:
    """Moduly, ktoré modul potrebuje, a moduly, ktoré potrebujú jeho."""
    zavisi = {c.parent.name: json.loads(c.read_text(encoding="utf-8"))["zavisi"]
              for c in sorted((REPO / "jadro" / "moduly").glob("*/modul.json"))}
    return zavisi.get(id_, []), [m for m, z in zavisi.items() if id_ in z]


class Moduly(Krok):
    id = "09-moduly"
    nazov = "Moduly domácnosti"
    zavisi = ("08-hlas",)
    clovek = ("Povedzte agentovi, ktoré moduly chcete: bin/domov modul zapni alebo vypni a meno modulu. "
              "Čo sa modul pýta, doplní agent do profilu.")

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        return self._over_ucenie(s) + [z for prikaz, co in (
            *(([ZOZNAMY, "over", m], "Zoznam úloh pre modul ešte nie je skontrolovaný.") for m in self._so_zoznamom(s)),
            ([PROGRAM, "over"], "Moduly ešte nie sú nasadené."),
            ([SATELITY, "over"], "Hlasové jednotky ešte nie sú skontrolované."))
                for z in rozbor_zisteni(s.spusti(prikaz, cas=300, over=False, cita=True).text, co, RADA)]

    def _ucenie(self, s):
        try:
            p = nacitaj_profil(s)
        except ChybaPrikazu:
            return None
        return p["moduly"].get("ucenie") is True and p["suhlasy"].get("ucenie") is True

    def _over_ucenie(self, s):
        zapnut = self._ucenie(s)
        if zapnut is None:
            return []
        bezi = HLAS._stav(s, "is-active", UCENIE) == "active"
        zapnute = HLAS._stav(s, "is-enabled", UCENIE) == "enabled"
        ok = bezi == zapnute == zapnut
        return [Zistenie(ok, "Učenie z viet zodpovedá súhlasu." if ok else "Služba učenia nezodpovedá súhlasu.", RADA)]

    def _nastav_ucenie(self, s, zmena):
        zapnut = self._ucenie(s)
        if zapnut is None:
            return
        if not zapnut:
            if HLAS._stav(s, "is-enabled", UCENIE) == "enabled" or HLAS._stav(s, "is-active", UCENIE) == "active":
                s.spusti(["systemctl", "disable", "--now", UCENIE])
            if s.spusti(["test", "-f", "/var/lib/kardea/ucenie.json"], cita=True, over=False).kod == 0:
                s.spusti([f"{KARDEA}/bin/kardea_ucenie.py", "vymaz"])
            return
        if nahrad_subor(s, REPO / "instalacia" / "mozog" / "systemd" / UCENIE, f"/etc/systemd/system/{UCENIE}", 0o644):
            s.spusti(["systemctl", "daemon-reload"])
            zmena = True
        if HLAS._stav(s, "is-enabled", UCENIE) != "enabled":
            s.spusti(["systemctl", "enable", UCENIE])
        if zmena or HLAS._stav(s, "is-active", UCENIE) != "active":
            s.spusti(["systemctl", "restart", UCENIE])

    def _so_zoznamom(self, s) -> list:
        try:
            moduly = nacitaj_profil(s)["moduly"]
        except ChybaPrikazu:                      # o chybnom profile povie svoje kardea_moduly.py
            return []
        return [m for m in SO_ZOZNAMOM if moduly.get(m) is True]

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        for meno, cesta in SPOLOCNE.items():
            nahrad_subor(s, cesta, f"{KARDEA}/bin/{meno}", 0o644)
        zmena = False
        for meno in PROGRAMY:
            zmena |= nahrad_subor(s, REPO / "jadro" / "kardea" / "bin" / meno, f"{KARDEA}/bin/{meno}", 0o755)
        for meno in ("VERZIA", "NOTICE"):          # verziu, autora a licenciu ukazuje stránka Domov
            nahrad_subor(s, REPO / meno, f"{KARDEA}/{meno}", 0o644)
        for cesta in POVOD:                        # pôvod a kontakt na vývojára pre hlas, nie program na spúšťanie
            nahrad_subor(s, REPO / "jadro" / cesta, f"{KARDEA}/{cesta.removeprefix('kardea/')}", 0o644)
        self._prenes(s)
        HLAS._zapni_jednotky(s, PRITOMNOST)
        self._nastav_ucenie(s, zmena)
        k.zapis("Nasadzujem moduly do Home Assistanta. Ak ich neprijme, ostanú doterajšie.")
        sam = ("aktualizacia",) if k.nastavenie.get("aktualizacia") else ()        # vtedy krok neopakuje človek
        over_nastavenie([z for (program, *co), cas in (*(((ZOZNAMY, m), 2100) for m in self._so_zoznamom(s)),
                                                       ((PROGRAM, *sam), 2100), ((STRANKA,), 2100), ((SATELITY,), 600))
                         for z in nastav(s, [program, "nastav", *co], cas, f"Program {program} nedokončil nasadenie.", RADA)])

    def _prenes(self, s) -> None:
        """Prenesie moduly a zmaže len to, čo z modulu tohto vydania vypadlo. Cudzie priečinky nechá tak."""
        subory = subory_vydania()
        priecinky = sorted({c.rpartition("/")[0] for c in subory})
        s.spusti(["install", "-d", "-m", "755", *priecinky])
        for ciel, zdroj in subory.items():
            nahrad_subor(s, zdroj, ciel, 0o644)
        moduly = tuple(f"{p}/" for p in priecinky if p.startswith(f"{KARDEA}/moduly/"))
        # Priečinok nového modulu pri skúške nasucho ešte nie je, preto sa hľadá od spoločného.
        su = s.spusti(["find", f"{KARDEA}/moduly", "-type", "f"], cita=True).text.splitlines() if moduly else []
        stare = [c for c in su if c.startswith(moduly) and c not in subory]
        if stare:
            s.spusti(["rm", "-f", "--", *stare])

    # --- zapnutie a vypnutie modulu -------------------------------------------

    def prepni(self, k, id_: str, zapnut: bool) -> int:
        """Zmení modul v profile. Vráti 0, 1 keď sa to nedá, 2 keď taký modul nie je."""
        s = k.stroje["mozog"]
        if s.spusti(["test", "-f", f"{NAVRH}/domacnost.json"], over=False, cita=True).kod == 0:
            k.zapis("Čaká návrh profilu, ktorý by zmenu prepísal. Najprv ho potvrďte: bin/domov prijmi-profil. "
                    "Modul môžete zmeniť aj priamo v návrhu.")
            return 1
        try:
            dane = nacitaj_profil(s)
        except ChybaPrikazu as e:
            k.zapis(str(e))
            return 1
        if id_ in VLASTNY_SUHLAS and zapnut and dane["suhlasy"].get(id_) is not True:
            k.zapis(VLASTNY_SUHLAS[id_] + " potrebuje vlastný súhlas. Pozrite bin/domov suhlas a bin/domov suhlasy.")
            return 1
        doteraz = (dane["moduly"].get(id_), dane["suhlasy"].get(id_, zapnut))
        if doteraz != (zapnut, zapnut):
            dane["moduly"][id_] = zapnut
            if id_ in dane["suhlasy"]:        # aj toto je odpoveď človeka na modul, ktorý na ňu čakal
                dane["suhlasy"][id_] = zapnut
            if kod := zapis_profil(k, s, dane):
                return kod
        if id_ == "pamat":                    # okrem viet má aj službu na stroji mozog a tá musí byť prvá
            kedy = "Dokončite to príkazmi bin/domov sprav 07-pamat a potom bin/domov sprav 09-moduly."
        elif id_ == "agenti":                 # vety sú v Home Assistante, pracovisko agenta na vlastnom stroji
            kedy = ("Dokončite to príkazmi bin/domov sprav 09-moduly a potom bin/domov sprav 10-agenti." if zapnut
                    else "Vety pre agenta zmiznú po príkaze bin/domov sprav 09-moduly.")
        elif id_ not in KROKY:
            kedy = "V Home Assistante sa to prejaví po príkaze bin/domov sprav 09-moduly."
        else:                                 # vypnutie urobí bin/domov hneď
            kedy = f"Dokončite to príkazom bin/domov sprav {KROKY[id_]}." if zapnut else ""
        k.zapis(f"Modul {id_} je v profile {'zapnutý' if zapnut else 'vypnutý'}. "
                f"{self._suvisi(id_, zapnut, dane['moduly'])}{kedy}".rstrip())
        return 0

    def _suvisi(self, id_: str, zapnut: bool, moduly: dict) -> str:
        """Čo ďalšie treba zapnúť alebo čo prestane fungovať."""
        potrebuje, potrebuju = zavislosti(id_)
        if zapnut:
            chyba = [m for m in potrebuje if not moduly.get(m)]
            return f"Potrebuje aj {', '.join(chyba)}, zapnite ho tiež. " if chyba else ""
        prestanu = [m for m in potrebuju if moduly.get(m)]
        return f"Bez neho nebude fungovať {', '.join(prestanu)}. " if prestanu else ""


KROK = Moduly()
