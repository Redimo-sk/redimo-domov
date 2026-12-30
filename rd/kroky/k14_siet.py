"""Krok 14-siet: sieť domácností (docs/SIET.md).

Sieť je súčasť produktu a po inštalácii beží. Najprv však človek na jednej obrazovke vidí, čo odchádza a čo nikdy,
a potvrdí to (`bin/domov siet suhlasim`). Odmietne ju hneď alebo kedykoľvek neskôr jedným príkazom
`bin/domov modul vypni siet`: služba sa hneď zastaví, denník aj kľúč ostanú. Bez súhlasu sa nič nenainštaluje.

Služba beží ako vlastný používateľ, z trezora dostane len sieťový kľúč a po sieti smie len na relé, centrálu a preklad
mien. Podpisový kľúč majú len dva podpisovače bez siete aj databázy: prvý podpíše zápis, ktorý schválil človek
(`bin/domov siet posli`), druhý patrí členovi rady a výboru úseku. Ten je oddelený, výpočet beží raz za desať minút bez internetu
a kľúč nevidí. Pomoc v rade vypne `bin/domov siet rada vypnut`, sieť pritom ide ďalej.

Kým vydanie nemá údaje centrály, krok sa nič nepýta, nič nespustí a nič neodchádza. Dom, ktorý už človek prevzal, sa na sieť
spýta pri aktualizácii, ktorá ju prinesie (`rd/suhlasy.py`). Kým sa do siete dá vstúpiť len na pozvánku (`LEN_POZVANI`), krok sa sám
nepýta nikoho a pozvaný začne príkazom `bin/domov siet suhlasim`.

S programami siete prídu aj programy domácej skupiny. Jej vlastnú službu krok zapne, len keď dom skupinu má (`rd/skupina.py`).
Počítač, ktorý sa obnovuje zo zálohy iného domu, dostane sieť skôr než profil (`nasad_na_obnovu`).
"""
from __future__ import annotations

import base64
import json
import re
import secrets
import time
import unicodedata
from datetime import date, datetime, timezone

from rd import git as git_domu
from rd import skupina as S
from rd.kroky import CLOVEK, Krok, Zistenie, pozri_zaznam
from rd.kroky.k02_mozog import REPO, schema_verzie
from rd.kroky.k03_trezor import SPUSTAC, nahrad_subor, nasad_mapu, rozbor_zoznam
from rd.kroky.k05_ucty import novsi_subor
from rd.kroky.k06_domacnost import PROFIL
from rd.odovzdanie import DOKLAD_HTML
from rd.stroj import ChybaPrikazu, Nasucho
from rd.vydanie import skusobny_pocitac

ZAKLAD = "/opt/redimo-siet"
VENV = f"{ZAKLAD}/venv"
OCHRANA = f"{ZAKLAD}/jadro/siet/ochrana_siet.py"
# Strom na stroji je rovnaký ako v repozitári, moduly si podľa neho nájdu kontrolu údajov.
PROGRAMY = tuple(f"jadro/siet/{m}" for m in (
    "zapis.py", "preukaz.py", "rada.py", "useky.py", "uzavierka.py", "hodnotenie.py", "ciele.py", "katalog.py", "lehoty.json",
    "sklad.py", "vymena.py", "spojenie.py", "sluzba_siet.py", "suhrny.py", "schranka.py", "podpisovac.py", "pero.py",
    "clen_rady.py", "sluzba_rady.py", "ochrana_siet.py", "lievik.py", "vetva.py", "vydanie.py", "dovera.py")) + (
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
ROTACIA = f"{NASTAVENIA}/pripojenie.json"
SCHEMA_SIETE, SCHEMA_PERA = REPO / "schema" / "003_siet.sql", REPO / "schema" / "009_siet_navrhy.sql"
# Členov nasadil krok 06; na obnovovanom počítači ešte nebežal a záloha zo skupiny ich tabuľku už potrebuje.
SCHEMY = {3: SCHEMA_SIETE, S.SCHEMA_VERZIA: S.SCHEMA, 6: REPO / "schema" / "006_clenovia.sql", 9: SCHEMA_PERA,
          14: REPO / "schema" / "014_dovera.sql"}
POUZIVATEL, POUZIVATEL_PERA = "redimo-siet", "redimo-siet-pero"
POUZIVATEL_RADY, POUZIVATEL_PODPISU = "redimo-siet-rada", "redimo-siet-podpis"
TREZOR_KLUC, TREZOR_PODPIS = "KARDEA_SIET_SIETOVY", "KARDEA_SIET_PODPISOVY"
SPUSTAC_PERA = [f"{VENV}/bin/python", "-I", f"{ZAKLAD}/jadro/siet/pero.py"]
# Znenie, o ktorom rozhoduje človek, služba siete nezmení. Kto by ju ovládol, nepodstrčí mu iné.
# Rovnako vlastnú skúsenosť s inými domami: služba ju len číta a po odchode domu zmaže.
PRAVA = {"siet_navrhy": "SELECT, UPDATE (stav, zapis, prekazka)", "siet_navrhy_obsah": "SELECT, DELETE",
         "siet_skusenosti": "SELECT, DELETE"}
SLUZBA, PERO = "redimo-domov-siet.service", "redimo-domov-siet-pero.service"
SLUZBA_OCHRANY = "redimo-domov-siet-ochrana.service"
CASOVAC = "redimo-domov-siet-adresy.timer"
SLUZBA_PODPISU, CASOVAC_RADY = "redimo-domov-siet-podpis.service", "redimo-domov-siet-kolo.timer"
CASOVAC_DOVERY = "redimo-domov-siet-dovera.timer"
JEDNOTKY = (SLUZBA, PERO, SLUZBA_OCHRANY, "redimo-domov-siet-adresy.service", CASOVAC, SLUZBA_PODPISU,
            "redimo-domov-siet-kolo.service", CASOVAC_RADY, "redimo-domov-siet-dovera.service", CASOVAC_DOVERY)
BEZIA = (CASOVAC, SLUZBA_PODPISU, PERO, SLUZBA, CASOVAC_RADY, CASOVAC_DOVERY)       # v tomto poradí sa zapínajú
MAX_VEK_STAVU = 45 * 60
MAX_BEZ_VYMENY = 24 * 3600
MAX_CAKA_DNI = 7
POKUSY, PAUZA = 20, 3       # minútu na to, aby služby po štarte o sebe dali vedieť

# Zvýši sa, keď začne odchádzať niečo nové, a súhlas sa potom pýta znova. Znenie 2 hovorí o textoch, ktoré človek sám schváli:
# keby mali odchádzať po čase bez neho, treba nové číslo.
# Hodnotenia iných domov majú v súhlase vlastné pole. Kto súhlasil pred nimi, tomu sieť ide ďalej a hodnotenia ostanú doma.
OBRAZOVKA_VERZIA = 2
CO_ODCHADZA = """Čo odchádza
- Texty, len keď ich schválite: otázka, odpoveď, skúsenosť, riešenie, hodnotenie a posudok. Najprv vo svojom termináli uvidíte
  presné znenie a odíde, až keď napíšete áno.
- Samo a bez vášho textu: kód vášho domu s jeho preukazom do siete a potvrdenie, čo už má od ostatných. Ich správy u vás
  ležia ako kópia a váš dom ich posúva ďalej. Najviac 2 GB miesta a 200 MB prenosu denne.
- Samo aj to, ako sa vášmu domu osvedčil iný dom: jeho kód a jedno zo slov škodí, sklamal, pomohol, osvedčil sa. Bez textu
  a bez toho, čo ste skúšali. Ostatné domy sa tak dozvedia, že ste od neho niečo použili.
- Keď Redimo uzná váš dom za vhodný do rady siete, aj správa „žijem“, podpis denného súhrnu a hlas podľa pravidiel. Vypnúť sa
  to dá zvlášť.

Čo dom nikdy nepošle sám
- Mená, adresu, telefón, e-mail, polohu, zvuk, obraz, rozhovory, kto je doma, stavy a názvy zariadení, heslá a kľúče.
- Text, ktorý schvaľujete, si preto prečítajte. Program ho zastaví, keď v ňom spozná meno z vášho domu, telefón, e-mail alebo
  súradnice. Prezývku, ulicu, cudzie meno, heslo v bežnej vete ani to, že ste odcestovali, spoznať nemusí.

Kto čo vidí
- Čo schválite, dostanú všetky domy v sieti aj Redimo a ostane im kópia. Späť sa to spoľahlivo vziať nedá.
- Pod textom je len kód vášho domu. Komu patrí, vie len Redimo. Vašu internetovú adresu ostatné domy nevidia, kým si sami
  nezapnete priame spojenie.
- Servery, cez ktoré sa dom pripája, vidia jeho internetovú adresu aj to, s ktorými domami sa spája. Dnes ich prevádzkuje len
  Redimo. Pri bežnom pripojení adresu neukladajú. Keď sa spojenie nepodarí alebo ho ochrana odmietne, môže sa adresa s časom
  zapísať do bezpečnostného záznamu najviac na tri týždne a v zašifrovaných zálohách ostať najviac 85 dní. Správy medzi domami
  cez ne idú zašifrované."""
OBRAZOVKA = f"""Sieť domácností Redimo Domov
Vaša domácnosť si bude s ostatnými vymieňať skúsenosti a riešenia. Vystupuje v nej len pod kódom, nie pod menom.
Sieť je nová a má zatiaľ jediný prepojovací server. Keď nejde, domy sa navzájom nenájdu a schválené texty počkajú u vás.

{CO_ODCHADZA}

Súhlasím: bin/domov siet suhlasim
Nechcem: bin/domov modul vypni siet
Vypnúť sa dá kedykoľvek tým istým príkazom, hneď. Dom funguje ďalej, zastaví sa len domáca skupina, ak ju máte. Čo už odišlo,
ostatným ostane."""

BEZ_HODNOTENI = ("Hodnotenia iných domov ostávajú u vás, lebo ste s ich zdieľaním ešte nesúhlasili. Ak chcete pomôcť aj ostatným, "
                 "zadajte vo svojom termináli bin/domov siet suhlasim.")
HODNOTENIA_CLOVEK = ("Hodnotenia iných domov ostávajú u vás. Ich zdieľanie zapne len človek vo svojom termináli príkazom "
                     "bin/domov siet suhlasim, keď si prečíta nové znenie a napíše áno.")
VYPNUTA = "Sieť domácností je vypnutá, nič neodchádza. Domácnosť funguje rovnako aj bez nej."
BEZ_VYDANIA = ("Sieť domácností príde s neskorším vydaním. Zatiaľ sa nespája, nič neodchádza a netreba nič robiť. Keď príde, "
               "zapne sa len s vaším súhlasom.")
# Preukaz do siete sa dnes vydá len pozvanej domácnosti. Ostatní by súhlasili s niečím, čo nemajú ako dokončiť.
LEN_POZVANI = True
NA_POZVANKU = ("Sieť domácností je pripravená, pripojiť sa k nej však zatiaľ dá len na pozvánku od Redima. Nič neodchádza a netreba "
               "nič robiť. Kto pozvánku má, začne príkazom bin/domov siet suhlasim.")
BEZ_SUHLASU = "Sieť domácností čaká na vaše rozhodnutie, zatiaľ nič neodchádza."
PRVA_OTAZKA = ("Pribudla sieť domácností. Čo by z vášho domu odchádzalo a čo nikdy, ukáže bin/domov siet stav. Súhlasíte so "
               "zapojením?")
NOVA_OTAZKA = ("Sieť domácností chce s novou verziou posielať viac než doteraz, preto zatiaľ stojí. Čo presne, ukáže "
               "bin/domov siet stav. Súhlasíte s tým?")
RADA = "Spustite krok 14-siet."
PRED_OBNOVOU = "Súhlas je zapísaný. Sieť sa zapne pri obnove (bin/domov skupina obnov), inak krokom 14-siet."
CO_SA_STALO = {"A": "nový", "M": "zmenený", "D": "zmazaný"}
VOLBY = {
    "priame": ("priame_spojenie", "Domácnosti, s ktorými sa spojíte priamo, uvidia vašu internetovú adresu."),
    "dobrovolnicke": ("dobrovolnicke_rele", "Vašu internetovú adresu uvidí aj dobrovoľník, ktorý server prevádzkuje."),
    "rada": ("rada", "Keď centrála mlčí a váš dom je v rade, pomôže sieti uzatvárať deň."),
}


def udaje_vydania() -> dict:
    """Údaje centrály z vydania aj s číslom vydania. Podpisy overí služba, tu na to nie je knižnica."""
    try:
        v = json.loads(VYDANIE_V_REPO.read_text(encoding="utf-8"))
        if not isinstance(v, dict) or set(v) != {"hlavny", "poverenia", "preukaz_centraly", "zoznam"}:
            raise ValueError
        return {**v, "verzia": VERZIA_V_REPO.read_text(encoding="utf-8").strip(),
                **({"skusobny": True} if skusobny_pocitac() else {})}       # inde sa skúšobná centrála odmietne
    except (OSError, ValueError):
        raise ChybaPrikazu("Súbor instalacia/siet.json nemá správny tvar. Stiahnite vydanie Redimo Domov znova.") from None


def vydanie_uplne(v: dict) -> bool:
    return all(v[k] for k in ("hlavny", "poverenia", "preukaz_centraly", "zoznam"))


def tabulky_schemy(schema) -> list:
    return re.findall(r"CREATE TABLE IF NOT EXISTS `(\w+)`", schema.read_text(encoding="utf-8"))


def prikazy_databazy(pouzivatel: str = POUZIVATEL) -> list:
    """Používateľ databázy smie len do tabuliek siete a prihlási sa len ako ten istý používateľ stroja."""
    schemy = (SCHEMA_SIETE, SCHEMA_PERA) if pouzivatel == POUZIVATEL else (SCHEMA_SIETE,)      # program rady zápisy domu nečíta
    tabulky = [t for schema in schemy for t in tabulky_schemy(schema)]
    kto = f"'{pouzivatel}'@'localhost'"
    return [f"CREATE USER IF NOT EXISTS {kto} IDENTIFIED VIA unix_socket;",
            f"REVOKE ALL PRIVILEGES, GRANT OPTION FROM {kto};",         # čo dostal od staršieho vydania navyše
            *(f"GRANT {PRAVA.get(t, 'SELECT, INSERT, UPDATE, DELETE')} ON kardea.{t} TO {kto};" for t in tabulky)]


def _viditelne(text: str) -> str:
    """Riadiaci alebo obracajúci znak by v termináli vedel prepísať to, čo človek práve schvaľuje."""
    return "".join(z if z in "\n\t" or unicodedata.category(z)[0] != "C" else f"\\u{ord(z):04x}" for z in text)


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
                         f"Zvyšok domácnosti funguje ďalej. Príčinu ukáže záznam: {pozri_zaznam('mozog', SLUZBA)}.")]
    vety = " ".join(v for v in stav.get("vety", ()) if isinstance(v, str))
    if not stav.get("kto_som"):
        return [Zistenie(True, vety)]
    z, posledna = [Zistenie(True, vety)], _sekundy(stav.get("posledna_vymena"))
    if posledna is None or teraz - posledna > MAX_BEZ_VYMENY:
        od = (f"od {stav['posledna_vymena'][:16].replace('T', ' o ')} UTC" if posledna is not None else
              "ani raz, odkedy má preukaz")
        z.append(Zistenie(False, f"Dom si s nikým v sieti nevymenil zápisy {od}. Inak funguje ďalej, zastavila sa len sieť.",
                          "Skontrolujte internet. Keď ide, počkajte, služba to skúša ďalej sama."))
    dni = max(_caka_dni(stav.get(co), teraz) for co in ("caka", "navrhy"))
    if dni > MAX_CAKA_DNI:
        z.append(Zistenie(False, f"Váš zápis čaká na uloženie v sieti už {dni} dní.",
                          "Doma sa nestratil. Skontrolujte internet, ostatné domácnosti ho musia potvrdiť."))
    return z


def _caka_dni(caka, teraz: int) -> int:
    try:
        od = date.fromisoformat(caka["od"]) if caka["pocet"] else None
        return (datetime.fromtimestamp(teraz, timezone.utc).date() - od).days if od else 0
    except (KeyError, TypeError, ValueError):
        return 0


class Siet(Krok):
    id = "14-siet"
    nazov = "Sieť domácností"
    zavisi = ("03-trezor", "06-domacnost")
    clovek = "Rozhodnite, či chcete sieť domácností. Čo z domu odchádza a čo nikdy, ukáže bin/domov siet stav."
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

    def _zdiela_hodnotenia(self, s) -> bool:
        return self._json(s, SUHLAS).get("hodnotenia") is True

    def _bez_pozvanky(self, s) -> bool:
        """Kto už raz súhlasil, pozvánku mal."""
        return LEN_POZVANI and not self._json(s, SUHLAS)

    def _otazka_verzie(self, k, s) -> str:
        """Na čo sa pýta až nová verzia. Dom, ktorý už človek prevzal alebo v sieti bol, pre ňu nesmie vyzerať pokazený, inak
        by sa aktualizácia vrátila. Pri prvej inštalácii prázdny text, tam sa bez odpovede ďalej nejde."""
        if self._json(s, SUHLAS):
            return NOVA_OTAZKA
        h = k.stroje.get("hostitel")
        prevzaty = h is not None and h.spusti(["test", "-f", DOKLAD_HTML], over=False, cita=True).kod == 0
        return PRVA_OTAZKA if prevzaty else ""

    def caka_na_suhlas(self, k, s) -> str:
        """Otázka pre domov suhlas, alebo prázdny text, keď sa sieť nemá na čo pýtať."""
        caka = self._zapnuta(s) and vydanie_uplne(udaje_vydania()) and not self._suhlasi(s) and not self._bez_pozvanky(s)
        return self._otazka_verzie(k, s) if caka else ""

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
        """Schéma, ktorú databáza nepozná, alebo do ktorej odvtedy pribudla tabuľka. Každá sa dá pustiť opakovane."""
        def riadky(databaza, otazka):
            return s.spusti(["mariadb", databaza, "-N", "-B", "-e", otazka], over=False, cita=True).text
        verzie = schema_verzie(riadky("kardea", "SELECT verzia FROM rd_schema"))
        tabulky = set(riadky("information_schema", "SELECT table_name FROM tables WHERE table_schema='kardea'").split())
        return [subor for verzia, subor in SCHEMY.items() if verzia not in verzie or not set(tabulky_schemy(subor)) <= tabulky]

    def _databaza_je(self, s) -> bool:
        return all(S.prava_su(s, p, prikazy_databazy(p)) for p in (POUZIVATEL, POUZIVATEL_RADY))

    def _pripravena(self, s, vydanie: dict) -> bool:
        return (self._json(s, VYDANIE) == vydanie and not self._chybajuce_schemy(s) and self._databaza_je(s)
                and all(s.spusti(["test", "-f", c], over=False, cita=True).kod == 0
                        for c in (OCHRANA, *(f"/etc/systemd/system/{j}" for j in (SLUZBA, PERO, SLUZBA_PODPISU, CASOVAC_RADY, CASOVAC_DOVERY)),
                                  "/run/kardea/trezor/skupina_spojenie",
                                  "/run/kardea/trezor/siet_sietovy", "/run/kardea/trezor/siet_podpisovy")))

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
            if self._bez_pozvanky(s):
                return self._over_stoji(s, NA_POZVANKU)
            if not self._suhlasi(s):
                ok = bool(self._otazka_verzie(k, s))
                return [Zistenie(ok, BEZ_SUHLASU, OBRAZOVKA, CLOVEK, priznaj=ok), *self._over_stoji(s, BEZ_SUHLASU)[1:]]
            return self._over_bezi(s, vydanie)
        except ChybaPrikazu as e:
            return [Zistenie(False, str(e), "Opravte príčinu a spustite kontrolu znova.")]

    def _over_stoji(self, s, veta: str) -> list[Zistenie]:
        z = [Zistenie(True, veta)]
        if any(self._otazka(s, "is-active", j) == "active" or self._otazka(s, "is-enabled", j) == "enabled"
               for j in (SLUZBA, SLUZBA_PODPISU, CASOVAC_RADY, CASOVAC_DOVERY)):
            z.append(Zistenie(False, "Služba siete je ešte zapnutá, hoci bežať nemá.", RADA))
        if S.bezi_navyse(s):
            z.append(Zistenie(False, "Služba domácej skupiny je ešte zapnutá, hoci bez siete bežať nemá.", RADA))
        return z

    def _over_bezi(self, s, vydanie: dict) -> list[Zistenie]:
        if self._json(s, ROTACIA):
            return [Zistenie(False, "Pripojenie siete ešte neskončilo.", "Zopakujte bin/domov siet pripoj.")]
        if not self._pripravena(s, vydanie):
            return [Zistenie(False, "Sieť domácností na stroji mozog ešte nie je pripravená.", RADA)]
        if s.spusti([OCHRANA, "over"], over=False, cita=True).kod != 0:
            return [Zistenie(False, "Ochrana siete neplatí, služba by sa dostala aj inam, než má.", RADA)]
        if stoja := [j for j in (SLUZBA, PERO) if self._otazka(s, "is-active", j) != "active"]:
            return [Zistenie(False, f"Služba {stoja[0]} nebeží. Zvyšok domácnosti funguje ďalej.",
                             f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', stoja[0])}.")]
        teraz = self._teraz(s)
        stoji = [j for j in (SLUZBA_PODPISU, CASOVAC_RADY, CASOVAC_DOVERY) if self._otazka(s, "is-active", j) != "active"]
        rada = [Zistenie(False, f"Program člena rady siete stojí ({', '.join(stoji)}). Zvyšok siete aj domácnosti funguje ďalej.",
                         f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', stoji[0])}.")] if stoji else []
        return zistenia_stavu(self._json(s, STAV), teraz) + rada + S.zistenia(s, teraz)

    # --- vykonanie (opakovateľné) --------------------------------------------

    def sprav(self, k) -> None:
        s, vydanie = k.stroje["mozog"], udaje_vydania()
        for stoji, veta in ((not self._zapnuta(s), VYPNUTA), (not vydanie_uplne(vydanie), BEZ_VYDANIA),
                            (self._bez_pozvanky(s), NA_POZVANKU),
                            (not self._suhlasi(s), f"{BEZ_SUHLASU} Čo by odchádzalo a čo nikdy, ukáže bin/domov siet stav.")):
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

    def _nasad(self, k, s, vydanie: dict, *, po_rotacii=False) -> bool:
        if not po_rotacii and self._json(s, ROTACIA):
            raise ChybaPrikazu("Pripojenie ešte neskončilo. Zopakujte bin/domov siet pripoj.")
        zmena = self._pouzivatel_a_programy(s, vydanie)
        for schema in self._chybajuce_schemy(s):
            s.spusti(["mariadb", "kardea"], vstup=schema.read_text(encoding="utf-8"), cas=300)
        if not self._databaza_je(s) or zmena:
            s.spusti(["mariadb"], vstup="\n".join([*prikazy_databazy(), *prikazy_databazy(POUZIVATEL_RADY)]) + "\n", cas=60)
        if not po_rotacii:
            self._kluc(s)
        zmena |= self._kniznica(s, k)
        zmena |= self._jednotky(s)
        self._spusti(s, zmena)
        return zmena

    def _pouzivatel_a_programy(self, s, vydanie: dict) -> bool:
        for kto in (POUZIVATEL, POUZIVATEL_PERA, POUZIVATEL_RADY, POUZIVATEL_PODPISU):
            if s.spusti(["id", kto], over=False, cita=True).kod != 0:
                s.spusti(["useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", kto])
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
        """Sieťový a podpisový kľúč vytvorí trezor sám, krok ich hodnotu nevidí. Existujúce sa nemenia."""
        s.spusti([SPUSTAC, "spojenie-skupiny"])
        for kluc in (TREZOR_KLUC, TREZOR_PODPIS):
            s.spusti([SPUSTAC, "generuj", kluc])
        nasad_mapu(s)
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
        s.spusti(["sync"])                          # značka nesmie prežiť výpadok prúdu, ktorý knižnica neprežila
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
        for j in BEZIA:
            if self._otazka(s, "is-enabled", j) != "enabled":
                s.spusti(["systemctl", "enable", j])
            if self._otazka(s, "is-active", j) != "active":
                s.spusti(["systemctl", "start", j])
            elif zmena or novsi_subor(s, j, f"{ZAKLAD}/jadro", f"{ZAKLAD}/nastroje", VYDANIE, f"/etc/systemd/system/{j}",
                                      "-type", "f", "!", "-name", "*.pyc"):
                s.spusti(["systemctl", "restart", j])

    def _zastav(self, s) -> None:
        """Denník, kľúč aj nastavenie ostanú, aby sa sieť dala znova zapnúť bez straty."""
        for j in reversed(BEZIA):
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

    def suhlas(self, k, potvrdi=None) -> int:
        """Zaznamená súhlas človeka s obrazovkou a sieť hneď zapne, ak na to vydanie má všetko. Zdieľanie hodnotení, s ktorým
        starší súhlas nepočítal, zapne len `potvrdi(znenie)`: človek vo svojom termináli uvidí nové znenie a napíše áno."""
        s = k.stroje.get("mozog")
        pred_obnovou = s is not None and not self._ma_profil(s)
        s = s if pred_obnovou else self._mozog_so_zapnutou(k)
        if s is None:
            return 1
        # Verzia obrazovky nerozhoduje o prítomnosti starého súhlasu.
        def stav_suhlasu():
            udaje = self._json(s, SUHLAS)
            kod = 0 if udaje else s.spusti(["test", "-f", SUHLAS], over=False, cita=True).kod
            return kod, udaje

        kod, povodny = stav_suhlasu()
        treba = kod == 0 and povodny.get("hodnotenia") is not True
        if kod not in (0, 1) or (treba and not (potvrdi and potvrdi(CO_ODCHADZA))):
            k.zapis(HODNOTENIA_CLOVEK)
            return 3
        if stav_suhlasu() != (kod, povodny):
            k.zapis(HODNOTENIA_CLOVEK)
            return 3
        verzia = povodny.get("verzia")
        if type(verzia) is not int or verzia < OBRAZOVKA_VERZIA or treba:
            kedy = datetime.fromtimestamp(self._teraz(s), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            s.spusti(["install", "-d", "-m", "755", NASTAVENIA])
            s.zapis(SUHLAS, json.dumps({"verzia": OBRAZOVKA_VERZIA, "hodnotenia": True, "kedy": kedy}) + "\n", prava=0o644)
        if pred_obnovou:
            k.zapis(PRED_OBNOVOU)
        else:
            self.sprav(k)
        return 0

    def pero(self, k, co: str, *hodnoty: str, vstup: str | None = None, balik: bytes | None = None) -> tuple:
        """Žiadosť o preukaz a čo dom povie sieti. (kód, text); pri žiadosti je text už v termináli človeka."""
        s = self._mozog_so_zapnutou(k)
        if s is None:
            return 1, ""
        if self._otazka(s, "is-active", PERO) != "active":
            return 1, "Sieť domácností ešte nebeží. Čo jej chýba, ukáže bin/domov siet stav."
        if balik is not None:
            kod, x = git_domu.program(k, "skontroluj", {"balik": base64.b64encode(balik).decode("ascii")})
            if kod:
                return kod, "\n".join(x["vety"])
            hodnoty = (f"/run/redimo-siet-balik-{secrets.token_hex(6)}",)
            s.zapis(hodnoty[0], balik)
        try:
            prikaz = [*SPUSTAC_PERA, co, *hodnoty]
            if co == "ziadost":
                return s.terminal(prikaz), ""
            out = s.spusti(prikaz, vstup=vstup, over=False)
        finally:
            if balik is not None:
                s.spusti(["rm", "-f", hodnoty[0]], over=False)
        return out.kod, (out.chyba if out.kod else out.text).strip()

    def znenie(self, k, cislo: str) -> tuple:
        """(kód, presne to, čo by odišlo, odtlačok na schválenie). Z balíka riešenia aj súbory a zmeny, inak by človek schvaľoval
        len číslo."""
        kod, text = self.pero(k, "znenie", cislo)
        if kod:
            return kod, text, None
        x = json.loads(text)
        von = json.dumps({"druh": x["druh"], **(x["telo"] or {"text": None})}, ensure_ascii=False, indent=2)
        if x["balik"]:
            kod, b = git_domu.program(k, "skontroluj", {"balik": x["balik"]})
            if kod:
                return kod, "\n".join(b["vety"]), None
            subory = "\n".join(f"  {CO_SA_STALO[druh]}: {cesta}" for druh, cesta in b["subory"])
            von += f"\n\nBalík: {b['opis']}\n\nSúbory:\n{subory}\n\n{b['rozdiel']}"
        return 0, _viditelne(von), x["odtlacok"]

    def volba(self, k, co: str, zapnut: bool) -> int:
        """Priame spojenie a relé dobrovoľníkov sú vypnuté, kým ich majiteľ sám nezapne. Pomoc v rade je zapnutá, kým ju nevypne:
        podpisovač sa to dozvie hneď, služba po reštarte."""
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
        k.zapis(f"Zapnuté. {dosledok} Vypne to bin/domov siet {co} vypnut." if zapnut else
                "Vypnuté. Na domácnosť to nemá vplyv a sieť ide ďalej." if co == "rada" else "Vypnuté.")
        return 0

    def samostatny_uzol(self, k) -> tuple[int, str]:
        """Miestny odpočet bez zmeny stavu a bez výpisu identity či obsahu denníka."""
        s = k.stroje.get("mozog")
        if s is None:
            return 1, "Najprv pripojte stroj mozog."
        try:
            vydanie = udaje_vydania()
            if vydanie.get("skusobny") or not vydanie_uplne(vydanie):
                return 1, "Toto vydanie alebo skúšobný stroj nepotvrdí pripojenie do ostrej siete."
            if not self._zapnuta(s):
                return 3, "Sieť je v profile vypnutá. Domácnosť pracuje miestne."
            if not self._suhlasi(s):
                return 3, "Chýba súhlas domácnosti. Podmienky vstupu ukáže bin/domov siet stav."
            if not self._pripravena(s, vydanie) or s.spusti([OCHRANA, "over"], over=False, cita=True).kod:
                return 1, "Príprava alebo ochrana siete nie je potvrdená. Skontrolujte krok 14-siet."
            skupina = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", S.OTAZKA_CLENA], over=False, cita=True)
            # Dom, ktorý v skupine nikdy nebol alebo z nej odišiel, súbor jej služby nemá: „not-found“.
            if (skupina.kod or skupina.text.strip() != "0" or self._otazka(s, "is-active", S.SLUZBA) != "inactive"
                    or self._otazka(s, "is-enabled", S.SLUZBA) not in ("not-found", "disabled", "masked")):
                return 1, "Neviem potvrdiť samostatnú domácnosť mimo domácej skupiny. Členstvo sa nezmenilo."
            for jednotka in BEZIA:
                if (self._otazka(s, "is-active", jednotka) != "active"
                        or self._otazka(s, "is-enabled", jednotka) != "enabled"):
                    return 1, f"Jednotka {jednotka} nebeží alebo sa po reštarte nezapne."
            stav = self._json(s, STAV)
            teraz = self._teraz(s)
            zapis = _sekundy(stav.get("cas"))
            if zapis is None or not 0 <= teraz - zapis <= MAX_VEK_STAVU:
                return 1, "Chýba čerstvý stav siete. Skontrolujte službu a čas stroja."
            uzol = stav.get("kto_som")
            if uzol is None:
                return 3, "Preukaz uzla zatiaľ nie je potvrdený. Ak už žiadosť odišla, neposielajte ju znova."
            if not isinstance(uzol, str) or not re.fullmatch(r"uzol-[b-df-hj-np-tv-xz]{10}", uzol):
                return 1, "Stav nemá platný tvar označenia uzla."
            if stav.get("preukaz_plati") is not True:
                return 1, "Stav nepotvrdil platný preukaz pre tento uzol. Skontrolujte vydanie a stav siete."
            vymena = _sekundy(stav.get("posledna_vymena"))
            if (stav.get("spojeny") is not True or vymena is None or vymena > zapis
                    or teraz - vymena > MAX_VEK_STAVU):
                return 1, "Preukaz je uložený. Čerstvá výmena ešte nie je potvrdená, služba pokračuje sama."
            if stav.get("prekazka") or stav.get("ina_uzavierka") or not all(z.ok for z in zistenia_stavu(stav, teraz)):
                return 1, "Sieť hlási prekážku alebo čakajúce zápisy. Podrobnosti ukáže bin/domov siet stav."
        except (ChybaPrikazu, OSError, TypeError, ValueError, OverflowError, AttributeError):
            return 1, "Stav uzla sa nepodarilo overiť. Skontrolujte krok 14-siet."
        return 0, "Samostatný uzol má preukaz, čerstvú výmenu a služby zapnuté aj po reštarte."

    def pripoj(self, k) -> int:
        """Dom, ktorý zo siete odišiel, dostane nový sieťový aj podpisový kľúč. Ak starú adresu používa aj skupina,
        ostane len jej. Ďalej je to ako pri prvom pripojení: preukaz s novým obnovovacím kódom vypýta bin/domov siet preukaz."""
        s = self._mozog_so_zapnutou(k)
        if s is None:
            return 1
        faza = self._json(s, ROTACIA).get("faza")
        if faza not in ("odober", "vytvor", "spusti") and not self._json(s, STAV).get("odisiel"):
            k.zapis("Dom zo siete neodišiel, nové kľúče nepotrebuje. Stav ukáže bin/domov siet stav.")
            return 1
        if not self._suhlasi(s) or not vydanie_uplne(udaje_vydania()):
            k.zapis(f"{BEZ_SUHLASU} Čo by odchádzalo a čo nikdy, ukáže bin/domov siet stav.")
            return 1
        self._zastav(s)                 # starý kľúč nesmie ísť von ani na chvíľu
        if faza not in ("vytvor", "spusti"):
            s.spusti([SPUSTAC, "spojenie-skupiny"])
            self._faza(s, "odober")
            for kluc in (TREZOR_KLUC, TREZOR_PODPIS):
                s.spusti([SPUSTAC, "odober", kluc], over=False)
            if self._kluce_v_trezore(s) != {TREZOR_KLUC: False, TREZOR_PODPIS: False}:
                k.zapis("Staré kľúče siete sa nepodarilo odobrať. Sieť ostáva vypnutá. Zopakujte bin/domov siet pripoj.")
                return 1
            self._faza(s, "vytvor")
        if faza != "spusti":
            self._kluc(s)     # generuj ponechá aj prvú polovicu páru po prerušení
        if self._kluce_v_trezore(s) != {TREZOR_KLUC: True, TREZOR_PODPIS: True}:
            k.zapis("Nové kľúče siete nie sú potvrdené. Zopakujte bin/domov siet pripoj.")
            return 1
        self._faza(s, "spusti")
        if self._json(s, STAV).get("odisiel"):
            s.spusti(["rm", "-f", STAV])
        self._nasad(k, s, udaje_vydania(), po_rotacii=True)
        s.spusti(["rm", "-f", ROTACIA])
        k.zapis("Dom má nové kľúče do siete. V portáli si vypýtajte výzvu a zadajte bin/domov siet preukaz <výzva>, ukáže aj nový "
                "obnovovací kód.")
        return 0

    def _faza(self, s, faza):
        # Mimo stavu služby, ktorú po štarte prepíše samotná služba.
        doc = {"faza": faza}
        s.zapis(ROTACIA + ".nova", json.dumps(doc) + "\n")
        s.spusti(["mv", ROTACIA + ".nova", ROTACIA])
        if self._json(s, ROTACIA) != doc:
            raise ChybaPrikazu("Neviem potvrdiť krok pripojenia. Zopakujte bin/domov siet pripoj.")

    def _kluce_v_trezore(self, s) -> dict:
        """{položka: je aktívna} pre oba kľúče siete, prázdne, keď trezor neodpovedal."""
        v = s.spusti([SPUSTAC, "zoznam"], over=False, cita=True)
        zoznam = rozbor_zoznam(v.text) if v.kod == 0 else {}
        return {m: zoznam[m] for m in (TREZOR_KLUC, TREZOR_PODPIS) if m in zoznam}

    def stav(self, k) -> int:
        """Čo odchádza a čo nikdy, vždy, aj po súhlase. Otázka len vtedy, keď je čo rozhodnúť. Potom stav vetami."""
        s = k.stroje.get("mozog")
        zistenia = self.over(k)
        # Počítač, ktorý sa bude obnovovať zo zálohy iného domu, ešte nemá profil, a sieť na to potrebuje.
        pyta_sa = any(z.co == BEZ_SUHLASU for z in zistenia) or (
            s is not None and not self._ma_profil(s) and vydanie_uplne(udaje_vydania()) and not self._suhlasi(s))
        k.zapis(OBRAZOVKA if pyta_sa else CO_ODCHADZA)
        for z in zistenia:
            k.zapis(z.co if z.ok or z.co == BEZ_SUHLASU else f"{z.co}\n{z.rada}")
        if s is not None and self._json(s, STAV).get("kto_som") and self._suhlasi(s) and not self._zdiela_hodnotenia(s):
            k.zapis(BEZ_HODNOTENI)
        return 0 if all(z.ok for z in zistenia) else 1


KROK = Siet()
