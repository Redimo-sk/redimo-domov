"""Krok 06-domacnost: profil domácnosti podľa docs/PROFIL.md na stroji mozog.

Krok pripraví návrh profilu z Home Assistanta do /etc/kardea/domacnost-navrh.
Do hotového profilu /etc/kardea/domacnost nič nezapisuje – návrh najprv
skontroluje a potvrdí človek príkazom `bin/domov prijmi-profil` (metóda
prijmi). Kým návrh nie je prijatý, sprav() ho len dopĺňa a úpravy človeka v ňom ostanú.
Po prijatí návrh zanikne a ďalšie behy kroku platný profil nechajú tak. Nový návrh, napríklad
po pridaní izby, pripraví `bin/domov navrh-profilu`. Adresy sa čítajú zo skutočných strojov.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from rd.kontext import HA_PORT
from rd.kroky import Krok, Zistenie
from rd.kroky.k03_trezor import nahrad_subor
from rd.stroj import ChybaPrikazu

REPO = Path(__file__).resolve().parents[2]
DOMACNOST_V_REPO = REPO / "jadro" / "kardea" / "bin" / "kardea_domacnost.py"
NAVRH_V_REPO = REPO / "jadro" / "kardea" / "bin" / "kardea_navrh_profilu.py"
TVARY_V_REPO = REPO / "jadro" / "kardea" / "data" / "miestnosti_tvary.json"

KARDEA_BIN = "/opt/kardea/bin/kardea_domacnost.py"
NAVRH_BIN = "/opt/kardea/bin/kardea_navrh_profilu.py"
TVARY_NA_STROJI = "/opt/kardea/data/miestnosti_tvary.json"

PROFIL = "/etc/kardea/domacnost"
NAVRH = "/etc/kardea/domacnost-navrh"
ZALOHY = "/etc/kardea/domacnost-zalohy"
SUBORY_PROFILU = ("domacnost.json", "stroje.json", "miestnosti.json", "roly.json")
PORTY = {"ha": HA_PORT, "mozog": 8080, "agenti": 8000}
MAX_OTAZOK = 12
IP_PRICA = ["ip", "-4", "-o", "addr", "show", "scope", "global"]

CLOVEK_TEXT = (
    "Skontrolujte s agentom návrh v /etc/kardea/domacnost-navrh: kto je vlastník, "
    "ako sa volajú miestnosti a ktorý reproduktor kde hovorí. "
    "Keď súhlasíte, povedzte to agentovi, ten spustí bin/domov prijmi-profil."
)


# --- čisté rozbory (testovateľné bez stroja) --------------------------------

def rozbor_ip_adres(text: str) -> str | None:
    """Prvá globálna IPv4 adresa z výstupu `ip -4 -o addr show scope global`, inak None."""
    for riadok in text.splitlines():
        m = re.search(r"\binet\s+(\d+\.\d+\.\d+\.\d+)/", riadok)
        if m and not m[1].startswith("127."):
            return m[1]
    return None


def doplnene_stroje(text: str, adresy: dict) -> str:
    """stroje.json so skutočnými adresami; ostatné porty a ďalšie stroje domácnosti ostanú."""
    try:
        data = json.loads(text)
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    for meno, adresa in adresy.items():
        data[meno] = {"port": PORTY[meno], **data.get(meno, {}), "adresa": adresa}
        if meno == "ha":                 # Home Assistant OS počúva vždy na tom istom porte
            data[meno]["port"] = HA_PORT
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def rozbor_stroje_ha(text: str) -> str | None:
    """Adresa a port stroja ha zo stroje.json ako adresa:port, alebo None pri chybe."""
    try:
        ha = json.loads(text)["ha"]
        return f"{ha['adresa']}:{ha['port']}"
    except (ValueError, KeyError, TypeError):
        return None


def rozbor_otazky(text: str) -> list[str]:
    """Z otazky.json návrhu zoznam otázok pre človeka (otázka + navrhovaná hodnota)."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    vysledok = []
    for o in data:
        if isinstance(o, dict) and o.get("otazka"):
            navrh = o.get("navrh")
            vysledok.append(f"{o['otazka']} Návrh: {navrh}." if navrh else str(o["otazka"]))
    return vysledok


def _citaj_alebo(s, cesta: str) -> str:
    try:
        return s.citaj(cesta).decode("utf-8", "surrogateescape")
    except (OSError, ChybaPrikazu):      # v kontajneri zlyhá `cat`, lokálne open()
        return ""


class Domacnost(Krok):
    id = "06-domacnost"
    nazov = "Profil domácnosti z Home Assistanta"
    zavisi = ("04-ha",)
    clovek = CLOVEK_TEXT

    # --- pomocné časti --------------------------------------------------------

    def _skutocne_adresy(self, k) -> dict:
        """Skutočné IPv4 adresy strojov ha, mozog a agenti; chyba, keď niektorá chýba."""
        ha = k.stroje.get("ha")
        agenti = k.stroje.get("agenti")
        ha_adresa = ha.adresa() if ha is not None else None
        if not ha_adresa:
            raise ChybaPrikazu(
                "Stroj ha nemá IPv4 adresu. Najprv dokončite krok 01-stroje; "
                "adresy sa človeka nepýtame, čítajú sa zo skutočných strojov."
            )
        adresy = {"ha": ha_adresa}
        for meno, stroj in (("mozog", k.stroje.get("mozog")), ("agenti", agenti)):
            if stroj is None:
                raise ChybaPrikazu(f"Stroj {meno} nie je zapojený. Najprv dokončite krok 01-stroje.")
            adresa = rozbor_ip_adres(stroj.spusti(IP_PRICA, cita=True).text)
            if not adresa:
                raise ChybaPrikazu(f"Stroj {meno} nemá globálnu IPv4 adresu. Skontrolujte jeho sieť.")
            adresy[meno] = adresa
        return adresy

    # --- kontrola (len číta) -------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        z: list[Zistenie] = []

        out = s.spusti(["python3", "-I", KARDEA_BIN, "over", PROFIL], over=False, cita=True)
        platny = out.kod == 0
        prvy = out.text.strip().splitlines()[0] if out.text.strip() else ""
        z.append(Zistenie(
            platny,
            f"Profil domácnosti v {PROFIL} je platný. {prvy}" if platny
            else f"Profil domácnosti v {PROFIL} chýba alebo nie je platný.",
            "Spustite krok 06-domacnost a potvrďte návrh príkazom bin/domov prijmi-profil.",
        ))

        ha = k.stroje.get("ha")
        try:
            skutocna = f"{ha.adresa()}:{HA_PORT}" if ha is not None and ha.adresa() else None
        except ChybaPrikazu:
            skutocna = None
        v_profile = rozbor_stroje_ha(_citaj_alebo(s, f"{PROFIL}/stroje.json"))
        adresa_ok = bool(skutocna) and v_profile == skutocna
        z.append(Zistenie(
            adresa_ok,
            f"Adresa Home Assistanta v profile ({v_profile}) sedí so skutočnou ({skutocna})."
            if adresa_ok else
            f"Adresa Home Assistanta v profile je {v_profile or 'žiadna'}, "
            f"skutočná je {skutocna or 'žiadna'}.",
            "Spustite krok 06-domacnost znova; adresu zapíše do návrhu zo skutočného stroja.",
        ))

        if self._rozrobeny(s):
            otazky = rozbor_otazky(_citaj_alebo(s, f"{NAVRH}/otazky.json"))
            rada = "\n".join(f"{i}. {t}" for i, t in enumerate(otazky[:MAX_OTAZOK], 1))
            if len(otazky) > MAX_OTAZOK:
                rada += f"\n… a ďalších {len(otazky) - MAX_OTAZOK}."
            rada += f"\nSkontrolujte návrh v {NAVRH} a potvrďte ho: bin/domov prijmi-profil"
            z.append(Zistenie(
                False,
                f"Návrh profilu v {NAVRH} má {len(otazky)} otázok pre človeka." if otazky
                else f"Návrh profilu v {NAVRH} čaká na potvrdenie človekom.",
                rada.strip(),
            ))
        else:
            z.append(Zistenie(True, "Žiadny návrh profilu nečaká na potvrdenie."))
        return z

    def _rozrobeny(self, s) -> bool:
        return s.spusti(["test", "-f", f"{NAVRH}/domacnost.json"], over=False, cita=True).kod == 0

    # --- vykonanie (opakovateľné) --------------------------------------------

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        self._programy(s)
        adresy = self._skutocne_adresy(k)
        plati = s.spusti(["python3", "-I", KARDEA_BIN, "over", PROFIL], over=False, cita=True).kod == 0
        if plati and not self._rozrobeny(s) and (
                rozbor_stroje_ha(_citaj_alebo(s, f"{PROFIL}/stroje.json")) == f"{adresy['ha']}:{HA_PORT}"):
            k.zapis("Profil domácnosti platí, nechávam ho. Keď pribudne izba alebo zariadenie: bin/domov navrh-profilu.")
            return
        self._pripravit_navrh(k, s, adresy)

    def navrhni(self, k) -> None:
        """Nový návrh z dnešného Home Assistanta na požiadanie človeka."""
        s = k.stroje["mozog"]
        self._programy(s)
        self._pripravit_navrh(k, s, self._skutocne_adresy(k))

    def _programy(self, s) -> None:
        s.spusti(["install", "-d", "-m", "755", "/opt/kardea/bin", "/opt/kardea/data"])
        nahrad_subor(s, DOMACNOST_V_REPO, KARDEA_BIN, 0o755)
        nahrad_subor(s, NAVRH_V_REPO, NAVRH_BIN, 0o755)
        nahrad_subor(s, TVARY_V_REPO, TVARY_NA_STROJI, 0o644)

    def _pripravit_navrh(self, k, s, adresy: dict) -> None:
        s.spusti(["install", "-d", "-m", "750", "-o", "root", "-g", "kardea", NAVRH])
        # Rozrobený návrh má prednosť, sú v ňom úpravy, ktoré človek ešte neprijal.
        s.spusti(["python3", "-I", NAVRH_BIN, "navrh", "--existujuci", NAVRH if self._rozrobeny(s) else PROFIL,
                  "--ha", f"http://{adresy['ha']}:{PORTY['ha']}", "--vystup", NAVRH], cas=300)
        s.zapis(f"{NAVRH}/stroje.json", doplnene_stroje(_citaj_alebo(s, f"{NAVRH}/stroje.json"), adresy), prava=0o644)
        if self._bez_zmeny(s):
            s.spusti(["rm", "-rf", NAVRH])
            k.zapis("V Home Assistante nie je nič nové, profil domácnosti ostáva.")
            return
        k.zapis(f"Návrh profilu pripravený v {NAVRH}; na prijatie do {PROFIL} ho človek potvrdí "
                "príkazom bin/domov prijmi-profil.")

    def _bez_zmeny(self, s) -> bool:
        """Návrh bez otázok, ktorý hovorí to isté čo hotový profil, netreba nikomu predkladať."""
        if rozbor_otazky(_citaj_alebo(s, f"{NAVRH}/otazky.json")):
            return False
        try:
            return all(json.loads(_citaj_alebo(s, f"{NAVRH}/{n}")) == json.loads(_citaj_alebo(s, f"{PROFIL}/{n}"))
                       for n in SUBORY_PROFILU)
        except ValueError:
            return False

    # --- potvrdenie návrhu človekom ------------------------------------------

    def prijmi(self, k) -> int:
        """Overí návrh na stroji a až potom ho prevezme do hotového profilu. Vráti 0/1."""
        s = k.stroje["mozog"]
        try:
            s.citaj(f"{NAVRH}/otazky.json")
        except (OSError, ChybaPrikazu):
            k.zapis(f"Návrh profilu v {NAVRH} neexistuje; najprv spustite krok 06-domacnost.")
            return 1
        out = s.spusti(["python3", "-I", KARDEA_BIN, "over", NAVRH], over=False)
        if out.kod != 0:
            k.zapis(f"Návrh v {NAVRH} nie je platný, do {PROFIL} sa nič nezapíše:\n{out.text.strip()}")
            return 1
        if s.spusti(["test", "-f", f"{PROFIL}/domacnost.json"], over=False, cita=True).kod == 0:
            cas = s.spusti(["date", "+%Y%m%d-%H%M%S"], cita=True).text.strip()
            if not cas:
                raise ChybaPrikazu(
                    f"Stroj {s.meno}: príkaz 'date' nevrátil čas; záloha nevznikla, "
                    "profil sa neprevezme."
                )
            s.spusti(["mkdir", "-p", ZALOHY])
            s.spusti(["cp", "-a", PROFIL, f"{ZALOHY}/{cas}"])
            k.zapis(f"Predošlý profil odložený do {ZALOHY}/{cas}.")
        s.spusti(["install", "-d", "-m", "750", "-o", "root", "-g", "kardea", PROFIL])
        for nazov in SUBORY_PROFILU:
            obsah = s.citaj(f"{NAVRH}/{nazov}")
            s.zapis(f"{PROFIL}/{nazov}", obsah, prava=0o640, vlastnik="root:kardea")
        # Prijatý návrh zaniká, inak by nabudúce prekryl neskoršie úpravy profilu.
        s.spusti(["rm", "-rf", NAVRH])
        k.zapis(f"Profil domácnosti prijatý z {NAVRH} do {PROFIL}.")
        return 0


KROK = Domacnost()
