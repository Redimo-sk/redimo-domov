"""Krok 14-siet: sieť domácností (docs/SIET.md).

Sieť je súčasť produktu a po inštalácii beží. Najprv však človek na jednej obrazovke vidí, čo odchádza a čo nikdy,
a potvrdí to (`bin/domov siet suhlasim`). Odmietne ju hneď alebo kedykoľvek neskôr jedným príkazom
`bin/domov modul vypni siet`: služba sa hneď zastaví, denník aj kľúč ostanú. Bez súhlasu sa nič nenainštaluje.

Služba beží ako vlastný používateľ, z trezora dostane len sieťový kľúč a po sieti smie len na relé, centrálu a preklad
mien. Kým vydanie nemá údaje centrály, krok nič nespustí a nič neodchádza.

S programami siete prídu aj programy domácej skupiny. Jej vlastnú službu krok zapne, len keď dom skupinu má (`rd/skupina.py`).
Počítač, ktorý sa obnovuje zo zálohy iného domu, dostane sieť skôr než profil (`nasad_na_obnovu`).
"""
from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timezone

from rd import skupina as S
from rd.kroky import Krok, Zistenie
from rd.kroky.k02_mozog import REPO, schema_verzie
from rd.kroky.k03_trezor import MAPA_NA_STROJI, MAPA_V_REPO, SPUSTAC, nahrad_subor
from rd.kroky.k06_domacnost import PROFIL
from rd.stroj import ChybaPrikazu, Nasucho

ZAKLAD = "/opt/redimo-siet"
VENV = f"{ZAKLAD}/venv"
OCHRANA = f"{ZAKLAD}/jadro/siet/ochrana_siet.py"
# Strom na stroji je rovnaký ako v repozitári, moduly si podľa neho nájdu kontrolu údajov.
PROGRAMY = tuple(f"jadro/siet/{m}" for m in (
    "zapis.py", "preukaz.py", "rada.py", "uzavierka.py", "hodnotenie.py", "lehoty.json", "sklad.py", "vymena.py",
    "spojenie.py", "sluzba_siet.py", "ochrana_siet.py")) + (
    "jadro/kardea/bin/kardea_kanal_protokol.py", "jadro/kardea/bin/kardea_kanal.py", "nastroje/kontrola_udajov.py")
PROGRAMY += S.PROGRAMY
ZAMOK_V_REPO = REPO / "instalacia" / "mozog" / "iroh.lock"
ZAMOK = f"{ZAKLAD}/iroh.lock"
VYDANIE_V_REPO = REPO / "instalacia" / "siet.json"
VERZIA_V_REPO = REPO / "VERZIA"
NASTAVENIA = "/etc/redimo-domov/siet"
VYDANIE = f"{NASTAVENIA}/vydanie.json"
NASTAVENIE = f"{NASTAVENIA}/nastavenie.json"
SUHLAS = f"{NASTAVENIA}/suhlas.json"
STAV = "/var/lib/redimo-siet/stav.json"
SCHEMA_SIETE = REPO / "schema" / "003_siet.sql"
SCHEMY = {3: SCHEMA_SIETE, S.SCHEMA_VERZIA: S.SCHEMA}
POUZIVATEL = "redimo-siet"
TREZOR_KLUC = "KARDEA_SIET_SIETOVY"
SLUZBA = "redimo-domov-siet.service"
SLUZBA_OCHRANY = "redimo-domov-siet-ochrana.service"
CASOVAC = "redimo-domov-siet-adresy.timer"
JEDNOTKY = (SLUZBA, SLUZBA_OCHRANY, "redimo-domov-siet-adresy.service", CASOVAC)
MAX_VEK_STAVU = 45 * 60
MAX_BEZ_VYMENY = 24 * 3600
MAX_CAKA_DNI = 7
POKUSY, PAUZA = 20, 3       # minútu na to, aby služby po štarte o sebe dali vedieť

OBRAZOVKA_VERZIA = 1        # zvýši sa, keď začne odchádzať niečo nové; súhlas sa potom pýta znova
OBRAZOVKA = """Sieť domácností Redimo Domov
Vaša domácnosť bude spolupracovať s ostatnými. Vystupuje v nej len pod kódom, nie pod menom.

Čo odchádza
- Samo: to, čo má len pevné polia. Hodnotenie riešenia od 1 do 5, hlas podľa pravidiel, správa „žijem“ a potvrdenie,
  že máme zápis iných.
- Po 24 hodinách v prehľade Čo odíde: poznatky, otázky, odpovede a riešenia napísané textom. V prehľade ich zastavíte
  alebo pošlete hneď.
- Zápisy ostatných domácností, ktoré u vás ležia ako kópia. Najviac 2 GB miesta a 200 MB prenosu denne.

Čo neodchádza nikdy
- Mená, adresa, telefón, e-mail, poloha, zvuk, obraz, rozhovory, kto je doma, stavy a názvy zariadení, heslá a kľúče.

Kto čo vidí
- Ostatné domácnosti vidia kód vašej domácnosti a to, čo odošlete. Vašu internetovú adresu nevidia.
- Vidí ju server, ktorý spojenia prenáša (Redimo a prevádzkovatelia so zmluvou v EÚ), neukladá ju a obsah nepozná.

Súhlasím: bin/domov siet suhlasim
Nechcem: bin/domov modul vypni siet
Vypnúť sa dá kedykoľvek tým istým príkazom, hneď a bez vplyvu na zvyšok domácnosti."""

VYPNUTA = "Sieť domácností je vypnutá, nič neodchádza. Domácnosť funguje rovnako aj bez nej."
BEZ_VYDANIA = ("Toto vydanie ešte nemá údaje centrály, sieť domácností sa preto nespája a nič neodchádza. Zapne sa "
               "s vydaním, ktoré ich prinesie, a len s vaším súhlasom.")
BEZ_SUHLASU = "Sieť domácností čaká na vaše rozhodnutie, zatiaľ nič neodchádza."
RADA = "Spustite krok 14-siet."
PRED_OBNOVOU = "Súhlas je zapísaný. Sieť sa zapne pri obnove (bin/domov skupina obnov), inak krokom 14-siet."
VOLBY = {
    "priame": ("priame_spojenie", "Domácnosti, s ktorými sa spojíte priamo, uvidia vašu internetovú adresu."),
    "dobrovolnicke": ("dobrovolnicke_rele", "Vašu internetovú adresu uvidí aj dobrovoľník, ktorý server prevádzkuje."),
}


def udaje_vydania() -> dict:
    """Údaje centrály z vydania aj s číslom vydania. Podpisy overí služba, tu na to nie je knižnica."""
    try:
        v = json.loads(VYDANIE_V_REPO.read_text(encoding="utf-8"))
        if not isinstance(v, dict) or set(v) != {"hlavny", "poverenia", "preukaz_centraly", "zoznam"}:
            raise ValueError
        return {**v, "verzia": VERZIA_V_REPO.read_text(encoding="utf-8").strip()}
    except (OSError, ValueError):
        raise ChybaPrikazu("Súbor instalacia/siet.json nemá správny tvar. Stiahnite vydanie Redimo Domov znova.") from None


def vydanie_uplne(v: dict) -> bool:
    return all(v[k] for k in ("hlavny", "poverenia", "preukaz_centraly", "zoznam"))


def prikazy_databazy() -> list:
    """Používateľ databázy smie len do tabuliek siete a prihlási sa len ako ten istý používateľ stroja."""
    tabulky = re.findall(r"CREATE TABLE IF NOT EXISTS `(siet_\w+)`", SCHEMA_SIETE.read_text(encoding="utf-8"))
    kto = f"'{POUZIVATEL}'@'localhost'"
    return [f"CREATE USER IF NOT EXISTS {kto} IDENTIFIED VIA unix_socket;",
            *(f"GRANT SELECT, INSERT, UPDATE, DELETE ON kardea.{t} TO {kto};" for t in tabulky)]


def _sekundy(cas) -> float | None:
    try:
        return datetime.strptime(cas, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def zistenia_stavu(stav: dict, teraz: int) -> list[Zistenie]:
    """Zo stavu, ktorý píše služba: či si naozaj vymieňa zápisy a či niečo nečaká pridlho."""
    kedy = _sekundy(stav.get("cas"))
    if kedy is None or not -300 <= teraz - kedy <= MAX_VEK_STAVU:
        return [Zistenie(False, "Služba siete beží, ale dlho o sebe nedala vedieť.",
                         f"Pozrite journalctl -u {SLUZBA}. Zvyšok domácnosti funguje ďalej.")]
    vety = " ".join(v for v in stav.get("vety", ()) if isinstance(v, str))
    if not stav.get("kto_som"):
        return [Zistenie(True, vety)]
    z, posledna = [Zistenie(True, vety)], _sekundy(stav.get("posledna_vymena"))
    if posledna is None or teraz - posledna > MAX_BEZ_VYMENY:
        z.append(Zistenie(False, "Domácnosť si viac než deň s nikým v sieti nevymenila zápisy.",
                          "Skontrolujte internet. Keď ide, počkajte, služba to skúša ďalej sama."))
    caka = stav.get("caka") or {}
    try:
        dni = (datetime.fromtimestamp(teraz, timezone.utc).date() - date.fromisoformat(caka["od"])).days
    except (KeyError, TypeError, ValueError):
        dni = 0
    if caka.get("pocet") and dni > MAX_CAKA_DNI:
        z.append(Zistenie(False, f"Váš zápis čaká na uloženie v sieti už {dni} dní.",
                          "Doma sa nestratil. Skontrolujte internet, ostatné domácnosti ho musia potvrdiť."))
    return z


class Siet(Krok):
    id = "14-siet"
    nazov = "Sieť domácností"
    zavisi = ("03-trezor", "06-domacnost")
    clovek = OBRAZOVKA
    cakaj = staticmethod(time.sleep)

    # --- čítanie stavu ---------------------------------------------------------

    def _zapnuta(self, s) -> bool:
        """Domácnosť z času pred sieťou modul v profile nemá. Berie sa ako zapnutý, rozhodne až súhlas."""
        try:
            return json.loads(s.citaj(f"{PROFIL}/domacnost.json"))["moduly"].get("siet", True) is True
        except (OSError, ChybaPrikazu, ValueError, KeyError, TypeError, AttributeError):
            raise ChybaPrikazu("Profil domácnosti chýba alebo sa nedá prečítať. Spustite krok 06-domacnost.") from None

    def _json(self, s, cesta: str) -> dict:
        try:
            x = json.loads(s.citaj(cesta))
            return x if isinstance(x, dict) else {}
        except (OSError, ChybaPrikazu, ValueError):
            return {}

    def _suhlasi(self, s) -> bool:
        verzia = self._json(s, SUHLAS).get("verzia")
        return type(verzia) is int and verzia >= OBRAZOVKA_VERZIA

    def _otazka(self, s, otazka: str, jednotka: str) -> str:
        return s.spusti(["systemctl", otazka, jednotka], over=False, cita=True).text.strip()

    def _teraz(self, s) -> int:
        teraz = s.spusti(["date", "+%s"], cita=True).text.strip()
        if not teraz.isdigit():
            raise ChybaPrikazu(f"Stroj {s.meno} nepovedal čas. Zopakujte krok 14-siet.")
        return int(teraz)

    def _ma_profil(self, s) -> bool:
        return s.spusti(["test", "-e", f"{PROFIL}/domacnost.json"], over=False, cita=True).kod == 0

    def _chybajuce_schemy(self, s) -> list:
        out = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"], over=False, cita=True)
        return [subor for verzia, subor in SCHEMY.items() if verzia not in schema_verzie(out.text)]

    def _databaza_je(self, s) -> bool:
        return S.prava_su(s, POUZIVATEL, prikazy_databazy())

    def _pripravena(self, s, vydanie: dict) -> bool:
        return (self._json(s, VYDANIE) == vydanie and not self._chybajuce_schemy(s) and self._databaza_je(s)
                and all(s.spusti(["test", "-f", c], over=False, cita=True).kod == 0
                        for c in (OCHRANA, f"/etc/systemd/system/{SLUZBA}", "/run/kardea/trezor/siet_sietovy")))

    # --- kontrola (len číta) -------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        try:
            vydanie = udaje_vydania()
            if not self._zapnuta(s):
                return self._over_stoji(s, VYPNUTA)
            if not vydanie_uplne(vydanie):
                return self._over_stoji(s, BEZ_VYDANIA)
            if not self._suhlasi(s):
                return [*self._over_stoji(s, BEZ_SUHLASU)[1:], Zistenie(False, BEZ_SUHLASU, OBRAZOVKA)]
            return self._over_bezi(s, vydanie)
        except ChybaPrikazu as e:
            return [Zistenie(False, str(e), "Opravte príčinu a spustite kontrolu znova.")]

    def _over_stoji(self, s, veta: str) -> list[Zistenie]:
        z = [Zistenie(True, veta)]
        if self._otazka(s, "is-active", SLUZBA) == "active" or self._otazka(s, "is-enabled", SLUZBA) == "enabled":
            z.append(Zistenie(False, "Služba siete je ešte zapnutá, hoci bežať nemá.", RADA))
        if S.bezi_navyse(s):
            z.append(Zistenie(False, "Služba domácej skupiny je ešte zapnutá, hoci bez siete bežať nemá.", RADA))
        return z

    def _over_bezi(self, s, vydanie: dict) -> list[Zistenie]:
        if not self._pripravena(s, vydanie):
            return [Zistenie(False, "Sieť domácností na stroji mozog ešte nie je pripravená.", RADA)]
        if s.spusti([OCHRANA, "over"], over=False, cita=True).kod != 0:
            return [Zistenie(False, "Ochrana siete neplatí, služba by sa dostala aj inam, než má.", RADA)]
        if self._otazka(s, "is-active", SLUZBA) != "active":
            return [Zistenie(False, f"Služba {SLUZBA} nebeží. Zvyšok domácnosti funguje ďalej.",
                             f"{RADA} Ak nepomôže, pozrite journalctl -u {SLUZBA}.")]
        teraz = self._teraz(s)
        return zistenia_stavu(self._json(s, STAV), teraz) + S.zistenia(s, teraz)

    # --- vykonanie (opakovateľné) --------------------------------------------

    def sprav(self, k) -> None:
        s, vydanie = k.stroje["mozog"], udaje_vydania()
        for stoji, veta in ((not self._zapnuta(s), VYPNUTA), (not vydanie_uplne(vydanie), BEZ_VYDANIA),
                            (not self._suhlasi(s), OBRAZOVKA)):
            if stoji:
                self._zastav(s)
                ostava = S.vypni(s)
                k.zapis(f"{veta} {S.OSTAVA}" if ostava else veta)
                return
        S.zosulad(s, "zapnuta", self._nasad(k, s, vydanie))
        k.zapis("Sieť domácností beží. Jej stav ukáže bin/domov siet stav." if self._pockaj(s) else
                "Sieť domácností je nasadená, ale ešte nenabehla. Domácnosť funguje ďalej, stav a radu ukáže bin/domov siet stav.")

    def _pockaj(self, s) -> bool:
        """Bez čakania by kontrola hneď po kroku vyhlásila práve spustené služby za mlčiace a krok by na prvý raz neprešiel."""
        if isinstance(s, Nasucho):
            return True
        for _ in range(POKUSY):
            if all(z.ok for z in zistenia_stavu(self._json(s, STAV), self._teraz(s))) and not S.nabieha(s):
                return True
            self.cakaj(PAUZA)
        return False

    def nasad_na_obnovu(self, k) -> str:
        """Nový počítač potrebuje sieť, aby zálohu od iného domu vôbec dostal, a profil príde až s ňou. Vydanie ani súhlas to
        neobíde. Vráti, čo má urobiť človek, prázdny text, keď je sieť pripravená."""
        s, vydanie = k.stroje["mozog"], udaje_vydania()
        if not vydanie_uplne(vydanie):
            raise ChybaPrikazu(f"{BEZ_VYDANIA} Obnoviť sa zatiaľ dá len zo zálohy na disku, postup je v docs/ZALOHY.md.")
        if not self._suhlasi(s):
            return (f"{OBRAZOVKA}\n\nObnova potrebuje sieť. Keď človek súhlasí, spustite bin/domov siet suhlasim a potom znova "
                    "bin/domov skupina obnov.")
        self._nasad(k, s, vydanie)
        return ""

    def _nasad(self, k, s, vydanie: dict) -> bool:
        zmena = self._pouzivatel_a_programy(s, vydanie)
        for schema in self._chybajuce_schemy(s):
            s.spusti(["mariadb", "kardea"], vstup=schema.read_text(encoding="utf-8"), cas=300)
        if not self._databaza_je(s) or zmena:
            s.spusti(["mariadb"], vstup="\n".join(prikazy_databazy()) + "\n", cas=60)
        self._kluc(s)
        zmena |= self._kniznica(s, k)
        zmena |= self._jednotky(s)
        self._spusti(s, zmena)
        return zmena

    def _pouzivatel_a_programy(self, s, vydanie: dict) -> bool:
        if s.spusti(["id", POUZIVATEL], over=False, cita=True).kod != 0:
            s.spusti(["useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", POUZIVATEL])
        priecinky = sorted({f"{ZAKLAD}/{p}".rpartition("/")[0] for p in PROGRAMY})
        s.spusti(["install", "-d", "-m", "755", ZAKLAD, *priecinky, NASTAVENIA])
        zmena = False
        for p in PROGRAMY:
            zmena |= nahrad_subor(s, REPO / p, f"{ZAKLAD}/{p}", 0o755 if p.endswith("ochrana_siet.py") else 0o644)
        if self._json(s, VYDANIE) != vydanie:
            s.zapis(VYDANIE, json.dumps(vydanie, ensure_ascii=False, indent=2) + "\n", prava=0o644)
            zmena = True
        return zmena

    def _kluc(self, s) -> None:
        """Sieťový kľúč vytvorí trezor sám, krok jeho hodnotu nevidí. Existujúci sa nemení."""
        s.spusti([SPUSTAC, "generuj", TREZOR_KLUC])
        nahrad_subor(s, MAPA_V_REPO, MAPA_NA_STROJI, 0o644)
        s.spusti([SPUSTAC, "napln"])

    def _kniznica(self, s, k) -> bool:
        """Knižnica iroh len s odtlačkami vo vydaní. Kým ich nemá, sieť ide cez centrálu."""
        if s.spusti(["test", "-x", f"{VENV}/bin/python"], over=False, cita=True).kod != 0:
            s.spusti(["python3", "-m", "venv", "--system-site-packages", VENV], cas=300)
        if not ZAMOK_V_REPO.exists():
            k.zapis("Vydanie ešte nemá knižnicu na priame spojenie domácností, sieť zatiaľ pôjde len cez centrálu.")
            return False
        try:
            if s.citaj(ZAMOK) == ZAMOK_V_REPO.read_bytes():
                return False
        except (OSError, ChybaPrikazu):
            pass
        docasny = f"{ZAMOK}.novy"
        s.zapis(docasny, ZAMOK_V_REPO.read_bytes(), prava=0o644)
        s.spusti([f"{VENV}/bin/pip", "install", "--no-deps", "--require-hashes", "-r", docasny], cas=900)
        s.spusti(["mv", docasny, ZAMOK])            # až po úspechu, inak by sa inštalácia nezopakovala
        return True

    def _jednotky(self, s) -> bool:
        zmena = False
        for j in JEDNOTKY:
            zmena |= nahrad_subor(s, REPO / "instalacia" / "mozog" / "systemd" / j, f"/etc/systemd/system/{j}", 0o644)
        if zmena:
            s.spusti(["systemctl", "daemon-reload"])
        return zmena

    def _spusti(self, s, zmena: bool) -> None:
        """Najprv ochrana, až potom služba. Pravidlá sa načítajú aj pri opakovaní, adresy sa mohli zmeniť."""
        s.spusti(["systemctl", "restart" if zmena else "start", SLUZBA_OCHRANY])
        s.spusti([OCHRANA, "nastav"])
        for j in (CASOVAC, SLUZBA):
            if self._otazka(s, "is-enabled", j) != "enabled":
                s.spusti(["systemctl", "enable", j])
            if self._otazka(s, "is-active", j) != "active":
                s.spusti(["systemctl", "start", j])
            elif zmena:
                s.spusti(["systemctl", "restart", j])

    def _zastav(self, s) -> None:
        """Denník, kľúč aj nastavenie ostanú, aby sa sieť dala znova zapnúť bez straty."""
        for j in (SLUZBA, CASOVAC):
            if self._otazka(s, "is-active", j) in ("active", "activating"):
                s.spusti(["systemctl", "stop", j])
            if self._otazka(s, "is-enabled", j) == "enabled":
                s.spusti(["systemctl", "disable", j])

    # --- príkaz bin/domov siet --------------------------------------------------

    def _mozog_so_zapnutou(self, k):
        s = k.stroje.get("mozog")
        if s is None:
            k.zapis("Stroj mozog nie je zapojený. Najprv dokončite krok 01-stroje.")
        elif not self._zapnuta(s):
            k.zapis(f"{VYPNUTA} Ak ju chcete: bin/domov modul zapni siet.")
        else:
            return s
        return None

    def suhlas(self, k) -> int:
        """Zaznamená súhlas človeka s obrazovkou a sieť hneď zapne, ak na to vydanie má všetko."""
        s = k.stroje.get("mozog")
        pred_obnovou = s is not None and not self._ma_profil(s)
        s = s if pred_obnovou else self._mozog_so_zapnutou(k)
        if s is None:
            return 1
        if not self._suhlasi(s):
            kedy = datetime.fromtimestamp(self._teraz(s), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            s.spusti(["install", "-d", "-m", "755", NASTAVENIA])
            s.zapis(SUHLAS, json.dumps({"verzia": OBRAZOVKA_VERZIA, "kedy": kedy}) + "\n", prava=0o644)
        if pred_obnovou:
            k.zapis(PRED_OBNOVOU)
        else:
            self.sprav(k)
        return 0

    def volba(self, k, co: str, zapnut: bool) -> int:
        """Priame spojenie a relé dobrovoľníkov sú vypnuté, kým ich majiteľ sám nezapne."""
        s = self._mozog_so_zapnutou(k)
        if s is None:
            return 1
        pole, dosledok = VOLBY[co]
        stare = self._json(s, NASTAVENIE)
        nove = {**stare, pole: zapnut}
        if nove != stare:
            s.spusti(["install", "-d", "-m", "755", NASTAVENIA])
            s.zapis(NASTAVENIE, json.dumps(nove, indent=2) + "\n", prava=0o644)
            if self._otazka(s, "is-active", SLUZBA) == "active":
                s.spusti([OCHRANA, "nastav"])
                s.spusti(["systemctl", "restart", SLUZBA])
        k.zapis(f"Zapnuté. {dosledok} Vypne to bin/domov siet {co} vypnut." if zapnut else "Vypnuté.")
        return 0

    def stav(self, k) -> int:
        """Obrazovka pred súhlasom, potom stav služby vetami."""
        s = k.stroje.get("mozog")
        zistenia = self.over(k)
        if s is not None and not self._suhlasi(s):
            if not self._ma_profil(s) or (all(z.ok for z in zistenia) and self._zapnuta(s)):
                k.zapis(OBRAZOVKA)
        for z in zistenia:
            k.zapis(z.co if z.ok else f"{z.co}\n{z.rada}")
        return 0 if all(z.ok for z in zistenia) else 1


KROK = Siet()
