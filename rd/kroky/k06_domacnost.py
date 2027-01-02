"""Krok 06-domacnost: profil domácnosti podľa docs/PROFIL.md na stroji mozog a jej členovia (docs/CLENOVIA.md).

Krok pripraví návrh profilu z Home Assistanta do /etc/kardea/domacnost-navrh.
Do hotového profilu /etc/kardea/domacnost nič nezapisuje – návrh najprv
skontroluje a potvrdí človek príkazom `bin/domov prijmi-profil` (metóda
prijmi). Kým návrh nie je prijatý, sprav() ho len dopĺňa a úpravy človeka v ňom ostanú.
Po prijatí návrh zanikne a ďalšie behy kroku platný profil nechajú tak. Nový návrh, napríklad
po pridaní izby, pripraví `bin/domov navrh-profilu`, návrh na úpravu platného profilu
`bin/domov navrh-profilu --uprav`. Adresy sa čítajú zo skutočných strojov.

Keď profil platí, krok nasadí programy členov (`rd/clenovia.py`). Zakladaciu listinu potom vytvorí človek v konzole stroja
mozog, lebo len jemu sa ukáže obnovovací kód domácnosti.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from rd import clenovia as C
from rd import suhlasy
from rd.kontext import HA_PORT
from rd.kroky import CLOVEK, Krok, Zistenie
from rd.kroky.k03_trezor import nahrad_subor
from rd.stroj import ChybaPrikazu, Nasucho

REPO = Path(__file__).resolve().parents[2]
DOMACNOST_V_REPO = REPO / "jadro" / "kardea" / "bin" / "kardea_domacnost.py"
NAVRH_V_REPO = REPO / "jadro" / "kardea" / "bin" / "kardea_navrh_profilu.py"
MENO_V_REPO = REPO / "jadro" / "kardea" / "bin" / "kardea_meno.py"
TVARY_V_REPO = REPO / "jadro" / "kardea" / "data" / "miestnosti_tvary.json"

KARDEA_BIN = "/opt/kardea/bin/kardea_domacnost.py"
NAVRH_BIN = "/opt/kardea/bin/kardea_navrh_profilu.py"
MENO_BIN = "/opt/kardea/bin/kardea_meno.py"
TVARY_NA_STROJI = "/opt/kardea/data/miestnosti_tvary.json"
MODULY = "/opt/kardea/moduly"

PROFIL = "/etc/kardea/domacnost"
NAVRH = "/etc/kardea/domacnost-navrh"
ZALOHY = "/etc/kardea/domacnost-zalohy"
SKUSKA = "/etc/kardea/domacnost-skuska"       # kópia profilu, na ktorej sa zmena najprv skontroluje
SUBORY_PROFILU = ("domacnost.json", "stroje.json", "miestnosti.json", "roly.json")
PORTY = {"ha": HA_PORT, "mozog": 8080, "agenti": 8000}
MAX_OTAZOK = 12
IP_PRICA = ["ip", "-4", "-o", "addr", "show", "scope", "global"]
STROJE = {"ha": "Home Assistant", "mozog": "stroj mozog"}      # koho adresu z profilu domácnosť používa
UPRAVA = [{"id": "uprava", "otazka": "Čo chcete v profile domácnosti zmeniť?", "navrh": "", "kam": ""}]

NA_MENO_NEPOCUVA = ("Hlasová jednotka na meno zatiaľ nepočúva, model má len pre svoje budiace slovo. Ktoré to je, povie "
                    "bin/domov over 09-moduly alebo asistentka na otázku „ako sa voláš?“.")

CLOVEK_TEXT = (
    "Skontrolujte s agentom návrh v /etc/kardea/domacnost-navrh: kto je správca, "
    "ako sa volá asistentka, ako sa volajú miestnosti a ktorý reproduktor kde hovorí. "
    "Keď súhlasíte, povedzte to agentovi, ten spustí bin/domov prijmi-profil. "
    f"{C.ZALOZTE}"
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


def rozbor_adresy(text: str) -> dict:
    """Adresy strojov, ktoré domácnosť používa, zo stroje.json. Home Assistant aj s portom; pri chybe prázdny slovník."""
    try:
        data = json.loads(text)
        return {"ha": f"{data['ha']['adresa']}:{data['ha']['port']}", "mozog": data["mozog"]["adresa"]}
    except (ValueError, KeyError, TypeError):
        return {}


def rozbor_otazky(text: str) -> list[str]:
    """Z otazky.json návrhu zoznam otázok pre človeka: otázka, navrhovaná hodnota a kam v návrhu odpoveď patrí."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    vysledok = []
    for o in data:
        if isinstance(o, dict) and o.get("otazka"):
            navrh, (subor, _, pole) = o.get("navrh"), str(o.get("kam") or "").partition(" ")
            vysledok.append(f"{o['otazka']}" + (f" Návrh: {navrh}." if navrh else "")
                            + (f" Odpoveď patrí do súboru {subor}" + (f", pole {pole}." if pole else ".") if subor else ""))
    return vysledok


def _citaj_alebo(s, cesta: str) -> str:
    try:
        return s.citaj(cesta).decode("utf-8", "surrogateescape")
    except (OSError, ChybaPrikazu):      # v kontajneri zlyhá `cat`, lokálne open()
        return ""


def nacitaj_profil(s) -> dict:
    try:
        dane = json.loads(s.citaj(f"{PROFIL}/domacnost.json"))
        if isinstance(dane["moduly"], dict) and isinstance(dane.setdefault("suhlasy", {}), dict):
            return dane
    except (OSError, ChybaPrikazu, ValueError, KeyError, TypeError, AttributeError):
        pass
    raise ChybaPrikazu("Profil domácnosti chýba alebo sa nedá prečítať. Spustite krok 06-domacnost.")


def zaznamenaj(k, s, pred, profil, prijatie=False):
    """Iba identifikátory volieb a ich zapnutie. Obsah profilu sa do denníka nedostane."""
    riadky = [("prijatie", "profil", "")] if prijatie else []
    for pole in ("moduly", "suhlasy"):
        stare, nove = pred.get(pole, {}), profil.get(pole, {})
        for kluc in sorted(stare.keys() | nove.keys()):
            if stare.get(kluc) != nove.get(kluc) and re.fullmatch("[a-z][a-z0-9_]{0,63}", kluc):
                riadky.append((pole, kluc, {True: "áno", False: "nie"}.get(nove.get(kluc), "bez voľby")))
    if riadky:
        hodnoty = ",".join(f"('spravca','{typ}','profil','{ciel}','{stav}')" for typ, ciel, stav in riadky)
        sql = "INSERT INTO portal_zmeny (kto,typ,ruka,ciel,polia) VALUES " + hodnoty
        if s.spusti(["mariadb", "kardea"], vstup=sql, over=False).kod:
            k.zapis("Profil sa uložil, zápis do prehľadu zlyhal. Skontrolujte databázu domácnosti.")


def zapis_profil(k, s, profil: dict) -> int:
    """Zmena domacnost.json sa skontroluje na kópii, doterajší profil sa odloží a až potom sa zapíše. Vráti 0, 1, alebo 2 pri
    neznámom module."""
    obsah = json.dumps(profil, ensure_ascii=False, indent=2) + "\n"
    s.spusti(["rm", "-rf", SKUSKA])
    try:
        s.spusti(["cp", "-a", PROFIL, SKUSKA])
        s.zapis(f"{SKUSKA}/domacnost.json", obsah, prava=0o640, vlastnik="root:kardea")
        out = s.spusti(["python3", "-I", KARDEA_BIN, "over", SKUSKA], over=False, cita=True)
    finally:
        s.spusti(["rm", "-rf", SKUSKA], over=False)
    if out.kod and not isinstance(s, Nasucho):          # nasucho kópia nevznikla, nie je čo skontrolovať
        k.zapis(f"Profil by po zmene nebol platný, ostáva, ako bol:\n{out.text.strip()}")
        return 2 if "neznámy modul" in out.text else 1
    cas = s.spusti(["date", "+%Y%m%d-%H%M%S"], cita=True).text.strip()
    if not cas:
        raise ChybaPrikazu(f"Stroj {s.meno} nepovedal čas, záloha profilu nevznikla a profil sa nezmenil. Zopakujte to.")
    s.spusti(["mkdir", "-p", ZALOHY])
    s.spusti(["cp", "-a", PROFIL, f"{ZALOHY}/{cas}"])
    pred = nacitaj_profil(s)
    s.zapis(f"{PROFIL}/domacnost.json", obsah, prava=0o640, vlastnik="root:kardea")
    zaznamenaj(k, s, pred, profil)
    return 0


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

    @staticmethod
    def _adresy_teraz(k) -> dict:
        """Aké adresy majú byť v profile. Čo sa práve nedá zistiť, je None."""
        ha = k.stroje.get("ha")
        try:
            adresa = ha.adresa() if ha is not None else None
        except ChybaPrikazu:
            adresa = None
        return {"ha": f"{adresa}:{HA_PORT}" if adresa else None,
                "mozog": rozbor_ip_adres(k.stroje["mozog"].spusti(IP_PRICA, over=False, cita=True).text)}

    # --- kontrola (len číta) -------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        z: list[Zistenie] = []
        rozrobeny = self._rozrobeny(s)

        out = s.spusti(["python3", "-I", KARDEA_BIN, "over", PROFIL], over=False, cita=True)
        platny = out.kod == 0
        prvy = out.text.strip().splitlines()[0] if out.text.strip() else ""
        z.append(Zistenie(
            platny,
            f"Profil domácnosti v {PROFIL} je platný. {prvy}" if platny
            else f"Profil domácnosti v {PROFIL} chýba alebo nie je platný.",
            "Platiť začne, keď človek potvrdí návrh." if rozrobeny
            else "Spustite krok 06-domacnost a potvrďte návrh príkazom bin/domov prijmi-profil.",
            CLOVEK if rozrobeny else "",
        ))

        # Kým návrh čaká, rozhodujú jeho adresy: prijatím sa dostanú do profilu.
        kde, cesta = ("návrhu profilu", NAVRH) if rozrobeny else ("profile", PROFIL)
        su, maju_byt = rozbor_adresy(_citaj_alebo(s, f"{cesta}/stroje.json")), self._adresy_teraz(k)
        ine = [f"{meno} má v {kde} adresu {su.get(stroj) or 'žiadnu'}, skutočná je {maju_byt[stroj] or 'neznáma'}"
               for stroj, meno in STROJE.items() if not maju_byt[stroj] or su.get(stroj) != maju_byt[stroj]]
        z.append(Zistenie(
            not ine,
            f"Adresy strojov v {kde} sedia so skutočnými." if not ine else f"{'; '.join(ine)}.",
            "Spustite krok 06-domacnost znova; adresu zapíše do návrhu zo skutočného stroja.",
        ))

        if rozrobeny:
            otazky = rozbor_otazky(_citaj_alebo(s, f"{NAVRH}/otazky.json"))
            rada = "\n".join(f"{i}. {t}" for i, t in enumerate(otazky[:MAX_OTAZOK], 1))
            if len(otazky) > MAX_OTAZOK:
                rada += f"\n… a ďalších {len(otazky) - MAX_OTAZOK}."
            rada += f"\nSúbory sú na stroji mozog v {NAVRH}. Keď návrh sedí, potvrďte ho: bin/domov prijmi-profil"
            z.append(Zistenie(
                False,
                f"Návrh profilu v {NAVRH} čaká na odpovede človeka, otázok je {len(otazky)}." if otazky
                else f"Návrh profilu v {NAVRH} čaká na potvrdenie človekom.",
                rada.strip(),
                CLOVEK,
            ))
        else:
            z.append(Zistenie(True, "Žiadny návrh profilu nečaká na potvrdenie."))
        return z + (C.zistenia(s) if platny else [])

    def _rozrobeny(self, s) -> bool:
        return s.spusti(["test", "-f", f"{NAVRH}/domacnost.json"], over=False, cita=True).kod == 0

    # --- vykonanie (opakovateľné) --------------------------------------------

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        self._programy(s)
        if k.nastavenie.get("aktualizacia") and not isinstance(s, Nasucho):
            # Aktualizáciu vedie ešte staré vydanie. Prvýkrát už máme čítač nového profilu.
            from rd import odlozene
            odlozene.spusti(s)
        adresy = self._skutocne_adresy(k)
        plati = s.spusti(["python3", "-I", KARDEA_BIN, "over", PROFIL], over=False, cita=True).kod == 0
        if plati:
            self._podrz_nove(k, s)
            C.nasad(s)
        if plati and not self._rozrobeny(s) and (rozbor_adresy(_citaj_alebo(s, f"{PROFIL}/stroje.json"))
                                                 == {"ha": f"{adresy['ha']}:{HA_PORT}", "mozog": adresy["mozog"]}):
            k.zapis("Profil domácnosti platí, nechávam ho. Keď pribudne izba alebo zariadenie: bin/domov navrh-profilu. "
                    "Keď v ňom chcete niečo zmeniť: bin/domov navrh-profilu --uprav.")
            return
        self._pripravit_navrh(k, s, adresy)

    def _podrz_nove(self, k, s) -> None:
        """Nový modul, na ktorý sa vydanie pýta, je vypnutý, kým človek neodpovie, aj keď ho mal profil zapnutý vopred. Pri prvej
        inštalácii na stroji ešte žiadny modul nie je a v profile je to, čo si človek práve vybral."""
        su = s.spusti(["find", MODULY, "-type", "f"], over=False, cita=True).text.splitlines()
        nove = [m for m in suhlasy.otazky() if su and suhlasy.je_modul(m) and f"{MODULY}/{m}/modul.json" not in su]
        profil = nacitaj_profil(s) if nove else {}
        nove = [m for m in nove if profil["moduly"].get(m) is True and m not in profil["suhlasy"]]
        if nove:
            profil["moduly"].update(dict.fromkeys(nove, False))
            profil["suhlasy"].update(dict.fromkeys(nove))
            if zapis_profil(k, s, profil):
                raise ChybaPrikazu(f"Nový modul {', '.join(nove)} sa nepodarilo podržať vypnutý, nič sa nenasadilo.")

    def navrhni(self, k) -> None:
        """Nový návrh z dnešného Home Assistanta na požiadanie človeka."""
        s = k.stroje["mozog"]
        self._programy(s)
        self._pripravit_navrh(k, s, self._skutocne_adresy(k))

    def uprav(self, k) -> int:
        """Návrh z platného profilu, v ktorom si človek zmení, čo chce. Vráti 0, alebo 1, keď nie je čo upravovať."""
        s = k.stroje["mozog"]
        if self._rozrobeny(s):
            k.zapis(f"Návrh profilu už čaká v {NAVRH} na stroji mozog. Zmeny zapíšte priamo doň a potvrďte ich: "
                    "bin/domov prijmi-profil.")
            return 0
        if s.spusti(["python3", "-I", KARDEA_BIN, "over", PROFIL], over=False, cita=True).kod:
            k.zapis("Profil domácnosti ešte neplatí, nie je čo upravovať. Spustite krok 06-domacnost.")
            return 1
        adresy = self._skutocne_adresy(k)
        s.spusti(["rm", "-rf", NAVRH])
        s.spusti(["cp", "-a", PROFIL, NAVRH])
        s.zapis(f"{NAVRH}/stroje.json", doplnene_stroje(_citaj_alebo(s, f"{NAVRH}/stroje.json"), adresy), prava=0o644)
        s.zapis(f"{NAVRH}/otazky.json", json.dumps(UPRAVA, ensure_ascii=False, indent=2) + "\n", prava=0o644)
        k.zapis(f"Návrh na úpravu je v {NAVRH} na stroji mozog, doterajší profil zatiaľ platí ďalej. Zmeny zapíšte doň, "
                "človeku ich ukážte a potvrďte: bin/domov prijmi-profil. Potom zopakujte krok 08-hlas a krok 09-moduly.")
        return 0

    def _programy(self, s) -> None:
        s.spusti(["install", "-d", "-m", "755", "/opt/kardea/bin", "/opt/kardea/data"])
        nahrad_subor(s, DOMACNOST_V_REPO, KARDEA_BIN, 0o755)
        nahrad_subor(s, NAVRH_V_REPO, NAVRH_BIN, 0o755)
        nahrad_subor(s, MENO_V_REPO, MENO_BIN, 0o755)
        nahrad_subor(s, TVARY_V_REPO, TVARY_NA_STROJI, 0o644)

    def _pripravit_navrh(self, k, s, adresy: dict) -> None:
        s.spusti(["install", "-d", "-m", "750", "-o", "root", "-g", "kardea", NAVRH])
        # Rozrobený návrh má prednosť, sú v ňom úpravy, ktoré človek ešte neprijal.
        vypis = s.spusti(["python3", "-I", NAVRH_BIN, "navrh", "--existujuci", NAVRH if self._rozrobeny(s) else PROFIL,
                          "--ha", f"http://{adresy['ha']}:{PORTY['ha']}", "--vystup", NAVRH], cas=300).text
        s.zapis(f"{NAVRH}/stroje.json", doplnene_stroje(_citaj_alebo(s, f"{NAVRH}/stroje.json"), adresy), prava=0o644)
        if self._bez_zmeny(s):
            s.spusti(["rm", "-rf", NAVRH])
            k.zapis("V Home Assistante nie je nič nové, profil domácnosti ostáva.")
            return
        k.zapis(f"Návrh profilu pripravený v {NAVRH}; na prijatie do {PROFIL} ho človek potvrdí "
                "príkazom bin/domov prijmi-profil.")
        for veta in vypis.splitlines():         # čo sa už medzi otázky nezmestilo, sa človek inak nedozvie
            if veta.startswith("Ďalších "):
                k.zapis(veta)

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

    def _vyber_meno(self, k, s) -> bool:
        """„Nech si vyberie sama“: bez účtu AI si asistentka meno vyberie, s ním navrhne tri. Vráti False, kým má vybrať správca."""
        out = s.spusti(["python3", "-I", MENO_BIN, "vyber", NAVRH], cas=120, over=False)
        try:
            vybrane = json.loads(out.text)
            meno, navrhy = str(vybrane["meno"]), [str(m) for m in vybrane["navrhy"]]
        except (ValueError, KeyError, TypeError):      # čo je v návrhu zle, povie jeho kontrola
            return True
        if meno:
            k.zapis(f"Asistentka si vybrala meno {meno}. {NA_MENO_NEPOCUVA}")
        if navrhy:
            k.zapis(f"Asistentka navrhuje tieto mená: {', '.join(navrhy)}. Jedno potvrdí správca domácnosti. Zapíšte ho do "
                    f"{NAVRH}/domacnost.json, pole asistent.meno, vybrala_sama má byť true, a zopakujte bin/domov prijmi-profil. "
                    f"{NA_MENO_NEPOCUVA}")
        return not navrhy

    def prijmi(self, k) -> int:
        """Overí návrh na stroji a až potom ho prevezme do hotového profilu. Vráti 0/1."""
        s = k.stroje["mozog"]
        try:
            s.citaj(f"{NAVRH}/otazky.json")
        except (OSError, ChybaPrikazu):
            k.zapis(f"Návrh profilu v {NAVRH} neexistuje; najprv spustite krok 06-domacnost.")
            return 1
        if not self._vyber_meno(k, s):
            return 1
        out = s.spusti(["python3", "-I", KARDEA_BIN, "over", NAVRH], over=False)
        if out.kod != 0:
            k.zapis(f"Návrh v {NAVRH} nie je platný, do {PROFIL} sa nič nezapíše:\n{out.text.strip()}")
            return 1
        # Starší návrh profilu nesmie obnoviť odvolaný súhlas ani ho udeliť prvýkrát.
        pozastaveny = False
        odpoved = None
        if s.spusti(["test", "-f", f"{PROFIL}/domacnost.json"], over=False, cita=True).kod == 0:
            povodny = nacitaj_profil(s)
            pozastaveny = suhlasy.pozastavuje_kanal(povodny)
            odpoved = povodny["suhlasy"].get("kanal")
            cas = s.spusti(["date", "+%Y%m%d-%H%M%S"], cita=True).text.strip()
            if not cas:
                raise ChybaPrikazu(
                    f"Stroj {s.meno}: príkaz 'date' nevrátil čas; záloha nevznikla, "
                    "profil sa neprevezme."
                )
            s.spusti(["mkdir", "-p", ZALOHY])
            s.spusti(["cp", "-a", PROFIL, f"{ZALOHY}/{cas}"])
            k.zapis(f"Predošlý profil odložený do {ZALOHY}/{cas}.")
        try:
            pred = nacitaj_profil(s)
        except ChybaPrikazu:
            pred = {}
        s.spusti(["install", "-d", "-m", "750", "-o", "root", "-g", "kardea", PROFIL])
        for nazov in SUBORY_PROFILU:
            obsah = s.citaj(f"{NAVRH}/{nazov}")
            if nazov == "domacnost.json":
                navrh = json.loads(obsah)
                volby = navrh.setdefault("suhlasy", {})
                if type(odpoved) is bool:
                    volby["kanal"] = odpoved and navrh["moduly"].get("kanal") is True
                else:
                    volby.pop("kanal", None)
                if volby.get("kanal") is not True and "kanal" in navrh["moduly"]:
                    navrh["moduly"]["kanal"] = False
                if not volby:
                    navrh.pop("suhlasy", None)
                obsah = json.dumps(navrh, ensure_ascii=False, indent=2) + "\n"
            s.zapis(f"{PROFIL}/{nazov}", obsah, prava=0o640, vlastnik="root:kardea")
            if nazov == "domacnost.json" and pozastaveny:
                k.zapis(suhlasy.POZASTAVENY_KANAL)
        if s.spusti(["test", "-d", f"{NAVRH}/moduly"], over=False, cita=True).kod == 0:       # údaje modulov má len --uprav
            s.spusti(["rm", "-rf", f"{PROFIL}/moduly"])
            s.spusti(["cp", "-a", f"{NAVRH}/moduly", f"{PROFIL}/moduly"])
            s.spusti(["chown", "-R", "root:kardea", f"{PROFIL}/moduly"])
            s.spusti(["chmod", "-R", "u=rwX,g=rX,o=", f"{PROFIL}/moduly"])
        # Prijatý návrh zaniká, inak by nabudúce prekryl neskoršie úpravy profilu.
        s.spusti(["rm", "-rf", NAVRH])
        zaznamenaj(k, s, pred, nacitaj_profil(s), True)
        k.zapis(f"Profil domácnosti prijatý z {NAVRH} do {PROFIL}.")
        if type(odpoved) is not bool:
            k.zapis(suhlasy.otazky()["kanal"] + " Bez odpovede zostane vypnutý. "
                    "Odpoveď aj zmenu zapíšte príkazom bin/domov suhlas kanal ano alebo bin/domov suhlas kanal nie.")
        C.nasad(s)
        if not C.zalozena(s):
            k.zapis(C.ZALOZTE)
        return 0


KROK = Domacnost()
