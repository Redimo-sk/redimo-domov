"""Krok 15-aplikacia: server aplikácie pre telefóny a tablet na stene (docs/ROZHRANIE-APP.yaml, jadro/aplikacia/README.md).

Na stroji mozog nasadí službu, ktorá s aplikáciou hovorí cez HTTPS len v domácej sieti, na adrese https://domov.local a na
vlastnom mene domu odvodenom z čísla domácnosti. Certifikát jej podpíše vlastná autorita domácnosti, jej tajomstvo vytvorí trezor
a krok ho nevidí. Zariadenia pridáva správca príkazom `bin/domov aplikacia pozvi`, ďalšie aj člen pozvánkou z aplikácie. Nový
tablet v továrenskom stave pripraví kód z `bin/domov aplikacia priprav-tablet`.

Súbory samotnej aplikácie prináša vydanie v priečinku jadro/aplikacia. Kým tam nie sú, server beží a čaká na ne.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone

from rd.kroky import Krok, Zistenie, pozri_zaznam
from rd.kroky.k02_mozog import REPO, instaluj_baliky, over_baliky, schema_verzie
from rd.kroky.k03_trezor import SPUSTAC, nahrad_subor, nasad_mapu
from rd.stroj import ChybaPrikazu, Nasucho

ZAKLAD = "/opt/redimo-app"
INTEGRACIA = "jadro/homeassistant/custom_components/redimo_domov"
# Strom na stroji je rovnaký ako v repozitári, programy sa podľa neho nájdu navzájom.
PROGRAMY = (*(f"jadro/kardea/bin/kardea_{m}.py" for m in (
    "app", "merace", "app_cert", "app_dom", "app_ha", "app_pozadie", "app_mdns", "domacnost", "pritomnost",
    "ha_priprava", "kanal", "kanal_protokol", "povod", "limity", "brana_config", "naklady")),
    *(f"jadro/siet/{m}.py" for m in ("clenstvo", "preukaz", "zapis")), "nastroje/kontrola_udajov.py",
    f"{INTEGRACIA}/app_volby.py", f"{INTEGRACIA}/ziadosti.py", f"{INTEGRACIA}/triedenie.py", "jadro/moduly/rano_vecer/meniny.tpl",
    "jadro/android/podpis.sha256",                          # odtlačok podpisu vydania do kódu na prípravu tabletu
    "jadro/povod.json", "VERZIA")                           # časť O Redimo Domov a riadok na prihlasovacej obrazovke
PROGRAM = f"{ZAKLAD}/jadro/kardea/bin/kardea_app.py"
APLIKACIA, POPIS = "jadro/aplikacia", "README.md"
MERACE = REPO / "schema" / "010_merace.sql"
SCHEMA, SCHEMA_VERZIA = REPO / "schema" / "007_aplikacia.sql", 7
ZAMOK_PIN, ZAMOK_PIN_VERZIA = REPO / "schema" / "015_aplikacia_zamok_pin.sql", 15    # mení tabuľku zo 7, služba ju číta
TELEFON, TELEFON_VERZIA = REPO / "schema" / "016_aplikacia_telefon.sql", 16
SCHEMY = {7: SCHEMA, 10: MERACE, 15: ZAMOK_PIN, 16: TELEFON,
          17: REPO / "schema" / "017_aplikacia_pozvanky.sql", 18: REPO / "schema" / "018_aplikacia_oznamy.sql",
          19: REPO / "schema" / "019_aplikacia_tiche.sql", 20: REPO / "schema" / "020_aplikacia_priebeh.sql",
          21: REPO / "schema" / "021_aplikacia_pozadie.sql", 22: REPO / "schema" / "022_dennik.sql",
          24: REPO / "schema" / "024_aplikacia_pozadie_kluc.sql", 25: REPO / "schema" / "025_aplikacia_poloha_obdobie.sql",
          26: REPO / "schema" / "026_aplikacia_tablet.sql"}
_PRED_DNOM = "DATE_FORMAT(UTC_TIMESTAMP() - INTERVAL 1 DAY, '%Y-%m-%dT%H:%i:%SZ')"
UPRAC_POZVANKY = ("DELETE FROM kardea.aplikacia_pozvanky "
                  f"WHERE `do` < {_PRED_DNOM} AND COALESCE(`vydana`, `do`) < {_PRED_DNOM};")
POUZIVATEL, POUZIVATEL_CERT = "redimo-app", "redimo-app-cert"
TREZOR = {"KARDEA_APP_AUTORITA": "app_autorita", "KARDEA_APP_KLUC": "app_kluc"}         # položka trezora → súbor v pamäti stroja
SLUZBA, CERT = "redimo-domov-aplikacia.service", "redimo-domov-aplikacia-cert.service"
CASOVAC = "redimo-domov-aplikacia-cert.timer"
JEDNOTKY = (CERT, CASOVAC, SLUZBA, "redimo-domov-pozadie.socket")
STAV_PRIECINOK = "/var/lib/redimo-app"
STAV, ZNACKA = f"{STAV_PRIECINOK}/stav.json", f"{STAV_PRIECINOK}/aktualizacie-stoja.json"
BALIK = "python3-qrcode"
MAX_VEK_STAVU = 5 * 60
POKUSY, PAUZA = 20, 3                   # minútu na to, aby sa služba po štarte spojila s Home Assistantom
RADA = "Spustite krok 15-aplikacia."
BEZ_SUBOROV = "Súbory aplikácie do telefónu prídu s ďalším vydaním."
NENASADENA = "Aplikácia ešte nie je nasadená. Spustite bin/domov sprav 15-aplikacia."
TERMINAL = ("pozvi", "priprav-tablet")     # kód platí raz a smie ho vidieť len človek vo svojom termináli


def subory_aplikacie() -> list:
    """Cesty v repozitári, ktoré priniesli vydania aplikácie. Popis priečinka medzi ne nepatrí."""
    return sorted(p.relative_to(REPO).as_posix() for p in (REPO / APLIKACIA).rglob("*")
                  if p.is_file() and p.relative_to(REPO / APLIKACIA).as_posix() != POPIS)


def prikazy_databazy() -> list:
    """Služba zariadenia zapisuje, pozvánku vydá alebo zruší, členov len číta. Prihlási sa ako ten istý používateľ stroja.
    Program certifikátu číta len listiny, z čísla domácnosti v nich vyjde vlastné meno domu."""
    kto, certifikat = f"'{POUZIVATEL}'@'localhost'", f"'{POUZIVATEL_CERT}'@'localhost'"
    return [*(f"CREATE USER IF NOT EXISTS {u} IDENTIFIED VIA unix_socket;" for u in (kto, certifikat)),
            f"GRANT SELECT ON kardea.aplikacia_listiny TO {certifikat};",
            *(f"GRANT SELECT, INSERT, UPDATE, DELETE ON kardea.{t} TO {kto};"
              for t in ("dom_dennik", "aplikacia_kalendar")),
            f"GRANT SELECT, INSERT, UPDATE ON kardea.aplikacia_zariadenia TO {kto};",
            f"GRANT SELECT ON kardea.aplikacia_pozvanky TO {kto};",
            f"REVOKE ALL PRIVILEGES ON kardea.aplikacia_pozvanky FROM {kto};",
            f"GRANT SELECT, INSERT, UPDATE (`pouzita`, `zrusena`, `do`) ON kardea.aplikacia_pozvanky TO {kto};",
            f"GRANT SELECT, UPDATE (`pouzita`) ON kardea.aplikacia_priprava TO {kto};",    # kód vydáva správca v termináli
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON kardea.aplikacia_tiche TO {kto};",
            f"GRANT SELECT, INSERT, DELETE ON kardea.aplikacia_priebeh TO {kto};",
            f"GRANT SELECT ON kardea.aplikacia_priebeh_dospeli TO {kto};",
            *(f"GRANT SELECT, INSERT, UPDATE, DELETE ON kardea.aplikacia_{t} TO {kto};"
              for t in ("odbery", "spravy", "poloha")),
            *(f"GRANT SELECT, INSERT, DELETE ON kardea.aplikacia_{t} TO {kto};" for t in ("divaci", "trasa")),
            *(f"GRANT SELECT, INSERT ON kardea.aplikacia_{t} TO {kto};"
              for t in ("merace", "ciselniky", "odpocty")),
            *(f"GRANT SELECT ON kardea.{pohlad} TO {kto};" for pohlad in ("aplikacia_listiny", "aplikacia_ludia"))]


class Aplikacia(Krok):
    id = "15-aplikacia"
    nazov = "Server aplikácie pre telefóny a tablet"
    zavisi = ("08-hlas",)                       # povely idú cez integráciu, ktorú nasadil on

    # --- čítanie stavu ---------------------------------------------------------------

    @staticmethod
    def _je(s, *prikaz) -> bool:
        return s.spusti(list(prikaz), over=False, cita=True).kod == 0

    @staticmethod
    def _otazka(s, otazka: str, jednotka: str) -> str:
        return s.spusti(["systemctl", otazka, jednotka], over=False, cita=True).text.strip()

    @staticmethod
    def _stav(s) -> dict:
        try:
            x = json.loads(s.citaj(STAV))
            return x if isinstance(x, dict) else {}
        except (OSError, ChybaPrikazu, ValueError):
            return {}

    @staticmethod
    def _vek(stav: dict) -> float:
        try:
            tep = datetime.strptime(stav["tep"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            return time.time() - tep.timestamp()
        except (KeyError, TypeError, ValueError):
            return float("inf")

    # --- kontrola (len číta) -----------------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        baliky = over_baliky(s, "mozog", "02-mozog")
        if baliky and not baliky.ok:
            return [baliky]
        z = self._over_server(s)
        return [baliky, *z] if baliky else z

    def _over_server(self, s) -> list[Zistenie]:
        if not self._je(s, "test", "-f", PROGRAM):
            return [Zistenie(False, "Aplikácia do telefónu ešte nie je pripravená.", RADA)]
        stoja = [j for j in (SLUZBA, CASOVAC) if self._otazka(s, "is-active", j) != "active"]
        if stoja:
            return [Zistenie(False, "Server aplikácie na stroji mozog nebeží.",
                             f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', stoja[0])}.")]
        stav = self._stav(s)
        vek = self._vek(stav)
        if vek < 0:
            return [Zistenie(False, "Čas hlásenia aplikácie je v budúcnosti.", "Skontrolujte hodiny oboch strojov.")]
        if vek > MAX_VEK_STAVU:
            return [Zistenie(False, "Server aplikácie beží, ale dlho o sebe nedal vedieť.",
                             f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', SLUZBA)}.")]
        adresa = f"https://{stav.get('meno') or 'domov.local'}"      # vlastné meno má dom, len čo má členov
        z = [Zistenie(True, f"Server aplikácie beží a dom vidí na adrese {adresa}.") if stav.get("ha") is True else
             Zistenie(False, "Server aplikácie sa nevie spojiť s Home Assistantom, telefóny ukazujú, že dom neodpovedá.",
                      f"Skontrolujte, či stroj ha beží, a spustite kroky 08-hlas a 15-aplikacia. Dôvod: {stav.get('dovod')}.")]
        if stav.get("databaza") is not True:
            z.append(Zistenie(False, "Server aplikácie sa nedostane k databáze, nikto sa neprihlási.",
                              f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', SLUZBA, 'mariadb')}."))
        if stav.get("meno_obsadene") is True:
            z.append(Zistenie(True, "Meno domov.local v sieti používa iné zariadenie alebo iný dom. Aplikácia sa pripojí "
                                    "vlastným menom tohto domu alebo číselnou adresou z pozvánky."))
        if stav.get("subory") is not True:
            z.append(Zistenie(True, BEZ_SUBOROV))
        z.extend(Zistenie(True, veta) for veta in self._vysledky(stav))
        return z

    @staticmethod
    def _vysledky(stav: dict) -> list[str]:
        """Informácia pre správcu. Chýbajúci telefón ani nevydarený povel nezastavia opravu servera."""
        vety = []
        a = stav.get("vydanie_aplikacie")
        if isinstance(a, dict) and type(a.get("balik")) is int and 0 < a["balik"] <= 10 ** 9 and all(
                type(a.get(k)) is int and 0 <= a[k] <= 60 for k in ("zhoda", "ine", "necerstve")) and all(
                type(a.get(k)) is bool for k in ("overene", "vybrane", "vydane")):
            stav_balika = ("osvedčené" if a["overene"] else "výdaj začal, čaká sa na potvrdenie" if a["vydane"]
                           else "vybrané prvé zariadenie" if a["vybrane"] else "zatiaľ neoverené")
            vety.append(f"Android {a['balik']} ({stav_balika}). Čerstvé hlásenia rovnakej verzie {a['zhoda']}, "
                        f"inej verzie {a['ine']}, bez čerstvého hlásenia {a['necerstve']}.")
        elif a is not None:
            vety.append("Stav vydania aplikácie sa nedá overiť.")
        posledne = stav.get("posledne")
        if isinstance(posledne, dict):
            for druh, meno in (("povel", "Povel"), ("rozhovor", "Rozhovor")):
                if druh in posledne:
                    v = posledne[druh]
                    text = ("služba potvrdila úspech" if v == "potvrdene" else
                            "služba hlásila neúspech" if v == "neuspesne" else "výsledok neznámy")
                    vety.append(f"{meno} v aplikácii – {text}.")
        return vety

    # --- vykonanie (opakovateľné) ---------------------------------------------------------

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        self._balik(s)
        self._databaza(s)                           # najprv tabuľky: nový program nad starou schémou by po reštarte nešiel
        zmena = any([self._programy(s), self._aplikacia(s)])
        from rd.skupina import povol_kalendar
        povol_kalendar(s)
        zmena |= self._tajomstva(s)
        zmena |= self._jednotky(s)
        self._spusti(s, zmena)
        if not self._je(s, "test", "-f", ZNACKA):   # odklad z času, keď aplikácia ešte nasadená nebola
            self.znacka(k)
        if not subory_aplikacie():
            k.zapis(BEZ_SUBOROV)

    def _balik(self, s) -> None:
        instaluj_baliky(s, [BALIK], cas=600)

    def _programy(self, s) -> bool:
        for kto in (POUZIVATEL, POUZIVATEL_CERT):
            if not self._je(s, "id", kto):          # skupina kardea číta profil domácnosti
                s.spusti(["useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", "--groups", "kardea", kto])
        priecinky = sorted({f"{ZAKLAD}/{p}".rpartition("/")[0] for p in PROGRAMY})
        s.spusti(["install", "-d", "-m", "755", ZAKLAD, *priecinky, f"{ZAKLAD}/{APLIKACIA}"])
        return any([nahrad_subor(s, REPO / p, f"{ZAKLAD}/{p}", 0o644) for p in PROGRAMY])

    def _aplikacia(self, s) -> bool:
        """Súbory aplikácie presne podľa vydania: čo v ňom už nie je, to sa zo stroja odstráni."""
        chcem = subory_aplikacie()
        ma = s.spusti(["find", f"{ZAKLAD}/{APLIKACIA}", "-type", "f"], over=False, cita=True).text.split("\n")
        navyse = sorted(set(filter(None, ma)) - {f"{ZAKLAD}/{p}" for p in chcem})
        if navyse:
            s.spusti(["rm", "-f", *navyse])
        if chcem:
            s.spusti(["install", "-d", "-m", "755", *sorted({f"{ZAKLAD}/{p}".rpartition("/")[0] for p in chcem})])
        return any([bool(navyse), *(nahrad_subor(s, REPO / p, f"{ZAKLAD}/{p}", 0o644) for p in chcem)])

    def _databaza(self, s) -> None:
        verzie = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"], over=False, cita=True).text
        hotove = schema_verzie(verzie)
        for verzia, schema in SCHEMY.items():
            if verzia not in hotove:
                s.spusti(["mariadb", "kardea"], vstup=schema.read_text(encoding="utf-8"), cas=300)
        s.spusti(["mariadb"], vstup="\n".join([*prikazy_databazy(), UPRAC_POZVANKY]) + "\n", cas=60)

    def _tajomstva(self, s) -> bool:
        """Hodnoty vytvorí trezor sám, krok ich nevidí. Existujúce nemení, inak by telefóny svoj dom nespoznali."""
        if all(self._je(s, "test", "-f", f"/run/kardea/trezor/{subor}") for subor in TREZOR.values()):
            return False
        for polozka in TREZOR:
            s.spusti([SPUSTAC, "generuj", polozka])
        nasad_mapu(s)
        s.spusti([SPUSTAC, "napln"])
        return True

    def _jednotky(self, s) -> bool:
        zmena = any([nahrad_subor(s, REPO / "instalacia" / "mozog" / "systemd" / j, f"/etc/systemd/system/{j}", 0o644)
                     for j in JEDNOTKY])
        if zmena:
            s.spusti(["systemctl", "daemon-reload"])
        return zmena

    def _spusti(self, s, zmena: bool) -> None:
        s.spusti(["systemctl", "start", CERT])      # bez certifikátu by sa služba nemala čím ohlásiť
        for j in (CASOVAC, SLUZBA):
            if self._otazka(s, "is-enabled", j) != "enabled":
                s.spusti(["systemctl", "enable", j])
        if self._otazka(s, "is-active", CASOVAC) != "active":
            s.spusti(["systemctl", "start", CASOVAC])
        # Služba číta token Home Assistanta len pri štarte. Keď spojenie nemá, môže mať starý.
        if zmena or self._otazka(s, "is-active", SLUZBA) != "active" or self._stav(s).get("ha") is not True:
            s.spusti(["rm", "-f", STAV])
            s.spusti(["systemctl", "restart", SLUZBA])
            if not isinstance(s, Nasucho):
                self._pockaj(s)

    def _pockaj(self, s) -> None:
        for _ in range(POKUSY):
            if self._stav(s).get("ha") is True:
                return
            time.sleep(PAUZA)

    # --- aktualizácie aplikácie --------------------------------------------------------------

    def znacka(self, k) -> None:
        """Telefóny si nové vydanie aplikácie berú z domu. Keď domácnosť funkčné aktualizácie odloží alebo vypne, čakajú aj ony.

        Zastaví sa len vydanie, ktoré tu už je. Kým odklad platí, nasadí sa jedine bezpečnostná oprava, a čo príde s ňou, to
        zariadenia dostanú hneď."""
        from rd.aktualizacia import nacitaj_nastavenie
        s = k.stroje.get("mozog")
        if s is None or not self._je(s, "test", "-d", STAV_PRIECINOK):
            return
        n = nacitaj_nastavenie()
        do = n["odlozene_do"]["funkcne"]
        if not n["funkcne"] or do:
            s.zapis(ZNACKA, json.dumps({"cislo": self._vydanie(s), "do": do if n["funkcne"] else None}) + "\n", prava=0o644)
        elif self._je(s, "test", "-f", ZNACKA):
            s.spusti(["rm", "-f", ZNACKA])

    @staticmethod
    def _vydanie(s) -> int:
        """Číslo vydania aplikácie, ktoré dom ponúka teraz; 0, keď žiadne."""
        try:
            return int(s.citaj(f"{ZAKLAD}/{APLIKACIA}/obal/vydanie.txt").split()[0])
        except (OSError, ChybaPrikazu, ValueError, IndexError):
            return 0

    # --- príkaz bin/domov aplikacia --------------------------------------------------------------

    def program(self, k, co: str, cislo: str | None = None) -> tuple:
        """(kód, text). Pozvánka a kód na prípravu tabletu idú rovno do terminálu človeka, cez tento program neprejdú."""
        s = k.stroje.get("mozog")
        if s is None or not self._je(s, "test", "-f", PROGRAM):
            return 1, NENASADENA
        prikaz = ["python3", "-I", PROGRAM, co, *([cislo] if cislo else [])]
        if co in TERMINAL:
            if co == "pozvi":                       # domácnosť mohla vzniknúť práve teraz, jej meno má byť v certifikáte hneď
                s.spusti(["systemctl", "start", CERT], over=False)
            return s.terminal(prikaz), ""
        out = s.spusti(prikaz, over=False, cas=60)
        return out.kod, (out.text or out.chyba).strip()


def je_cislo_zariadenia(text: str) -> bool:
    return re.fullmatch(r"[a-z0-9]{1,10}", text) is not None


KROK = Aplikacia()
