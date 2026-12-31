"""Krok 11-kanal: pripojenie domácnosti ku kanálu medzi ňou a Redimo ID (docs/KANAL.md).

Kanál je dobrovoľný a predvolene vypnutý. So zapnutým modulom `kanal` krok pripraví na stroji mozog program, schému,
kľúče v trezore a službu. Službu spustí až s kódom domácnosti, ktorý pridelí Redimo (`bin/domov kanal-kod`).
Von idú len verejné časti kľúčov. Vypnutie modulu službu zastaví, kľúče ani správy nemaže.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone

from rd.kroky import CLOVEK, Krok, Zistenie, pozri_zaznam
from rd.kroky.k02_mozog import REPO, schema_verzie
from rd.kroky.k03_trezor import SPUSTAC, nahrad_subor, rozbor_zoznam
from rd.kroky.k06_domacnost import PROFIL
from rd.stroj import ChybaPrikazu, Nasucho

PROGRAMY = ("kardea_kanal_protokol.py", "kardea_domacnost.py", "kardea_kanal.py")
PROGRAM = "/opt/kardea/bin/kardea_kanal.py"
KONTROLA = "/opt/kardea/nastroje/kontrola_udajov.py"
KLUCE_REDIMA_V_REPO = REPO / "instalacia" / "kanal_kluce_redima.json"
KLUCE_REDIMA = "/etc/kardea/kanal_kluce_redima.json"
NASTAVENIE = "/etc/kardea/kanal.json"
REGISTRACIA = "/etc/kardea/kanal_registracia.json"     # len verejné časti kľúčov
STOP = "/etc/kardea/kanal_STOP"
SCHEMY = {2: REPO / "schema" / "002_kanal.sql", 5: REPO / "schema" / "005_balik.sql"}
JEDNOTKA = "kardea-kanal.service"
JEDNOTKA_V_REPO = REPO / "instalacia" / "mozog" / "systemd" / JEDNOTKA
JEDNOTKA_NA_STROJI = f"/etc/systemd/system/{JEDNOTKA}"
TREZOR_MENA = ("KARDEA_KANAL_PODPIS", "KARDEA_KANAL_PRIHLASENIE")
MAX_VEK_SPOJENIA = 15 * 60
OTAZKA_SPOJENIA = "SELECT cas FROM kanal_pokusy WHERE druh='spojenie'"
OTAZKA_DOVODU = "SELECT text FROM kanal_upozornenia WHERE kluc='dovod'"   # zapisuje program kanála
SAMO = "vydanie.vysledok"                              # len pevné polia; čo ďalšie smie ísť samo, stráži program kanála
# meno v registrácii -> (algoritmus kľúča, polia, ktoré smú von)
VEREJNE = {
    "auth_jwk": ("ES256", ("kty", "crv", "x", "y", "kid", "use", "alg")),
    "sign_jwk": ("EdDSA", ("kty", "crv", "x", "kid", "use", "alg")),
}

VYPNUTY = "Kanál je vypnutý, domácnosť funguje rovnako aj bez neho."
BEZ_KLUCA = "Toto vydanie ešte nemá kľúč Redima, kanál sa nedá pripojiť."
RADA = "Spustite krok 11-kanal."
NAJPRV_KROK = "Kanál na stroji mozog ešte nie je pripravený. Spustite bin/domov sprav 11-kanal."
REGISTRUJ = ("Pošlite Redimu výstup príkazu bin/domov kanal-registracia, sú v ňom len verejné kľúče. Kód, ktorý "
             "dostanete, zadajte príkazom bin/domov kanal-kod dom-… a potom kanál zapnite v portáli Redimo.")


def _protokol():
    """Protokol kanála z jadra: jediné miesto, kde sú tvary kódu domácnosti, id správy a odtlačku kľúča."""
    spec = importlib.util.spec_from_file_location("rd_kanal_protokol",
                                                  REPO / "jadro" / "kardea" / "bin" / "kardea_kanal_protokol.py")
    modul = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modul            # dataclass hľadá svoj modul medzi načítanými
    spec.loader.exec_module(modul)
    return modul


def je_kod_domacnosti(kod) -> bool:
    return isinstance(kod, str) and bool(_protokol().DOMACNOST_RE.fullmatch(kod))


def je_id_spravy(id_) -> bool:
    return isinstance(id_, str) and bool(_protokol().UUID_RE.fullmatch(id_))


def kluce_redima() -> dict:
    """Verejné kľúče Redima z vydania (zoznam JWK) v tvare, aký číta program kanála: kid -> kľúč."""
    zle = f"Súbor instalacia/{KLUCE_REDIMA_V_REPO.name} nemá správny tvar. Stiahnite vydanie Redimo Domov znova."
    try:
        zoznam = json.loads(KLUCE_REDIMA_V_REPO.read_text(encoding="utf-8"))
        if not isinstance(zoznam, list):
            raise ValueError
        kluce = [{p: j[p] for p in ("kty", "crv", "x")} for j in zoznam]
        if any((j["kty"], j["crv"]) != ("OKP", "Ed25519") or not isinstance(j["x"], str) for j in kluce):
            raise ValueError
        return {_protokol().kid(j): j for j in kluce}
    except (OSError, ValueError, KeyError, TypeError):
        raise ChybaPrikazu(zle) from None


def len_verejne(kluce: dict) -> dict:
    """Z každého kľúča prepustí len vymenované verejné polia; čokoľvek navyše sa zahodí."""
    vysledok = {}
    for meno, (alg, polia) in VEREJNE.items():
        jwk = {p: kluce[meno][p] for p in polia}
        if jwk["alg"] != alg or not all(isinstance(h, str) and h for h in jwk.values()):
            raise ValueError(meno)
        vysledok[meno] = jwk
    return vysledok


def rozbor_klucov(text: str) -> dict:
    """Z výstupu `kardea_kanal.py kluce` verejné kľúče. Chyba nikdy neobsahuje text výstupu."""
    try:
        podla_alg = {j["alg"]: j for j in json.loads(text)["keys"]}
        return len_verejne({meno: podla_alg[alg] for meno, (alg, _) in VEREJNE.items()})
    except (ValueError, KeyError, TypeError):
        raise ChybaPrikazu("Program kanála nevrátil verejné kľúče. Zopakujte krok 11-kanal.") from None


def posledne_spojenie(text: str) -> float | None:
    """Najnovší čas (UTC) z výstupu databázy ako sekundy od epochy."""
    casy = []
    for riadok in text.splitlines():
        try:
            cas = datetime.strptime(riadok.strip(), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        casy.append(cas.replace(tzinfo=timezone.utc).timestamp())
    return max(casy, default=None)


def _json_zo_stroja(s, cesta: str):
    try:
        return json.loads(s.citaj(cesta))
    except (OSError, ChybaPrikazu, ValueError):
        return None


class Kanal(Krok):
    id = "11-kanal"
    nazov = "Kanál do Redimo ID"
    zavisi = ("03-trezor", "06-domacnost")
    clovek = "Rozhodnite, či chcete kanál (bin/domov suhlas kanal ano alebo nie). Ak áno: " + REGISTRUJ

    def potrebuje(self, k) -> tuple:
        """Kanál bez súhlasu sa musí dať zastaviť aj v dome s nehotovým trezorom alebo profilom."""
        s = k.stroje.get("mozog")
        try:
            if s is not None and not self._zapnuty(s):
                return ()
        except ChybaPrikazu:                    # bez čitateľného profilu nevieme, či súhlas chýba
            pass
        return self.zavisi

    # --- čítanie stavu ---------------------------------------------------------

    def _zapnuty(self, s) -> bool:
        try:
            profil = json.loads(s.citaj(f"{PROFIL}/domacnost.json"))
            return profil["moduly"].get("kanal") is True and profil.get("suhlasy", {}).get("kanal") is True
        except (OSError, ChybaPrikazu, ValueError, KeyError, TypeError, AttributeError):
            raise ChybaPrikazu("Profil domácnosti chýba alebo sa nedá prečítať. Spustite krok 06-domacnost.") from None

    def _sluzba(self, s, otazka: str) -> str:
        return s.spusti(["systemctl", otazka, JEDNOTKA], over=False, cita=True).text.strip()

    def _chybajuce_schemy(self, s) -> list:
        out = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"], over=False, cita=True)
        return [subor for verzia, subor in SCHEMY.items() if verzia not in schema_verzie(out.text)]

    def _registracia(self, s) -> dict | None:
        data = _json_zo_stroja(s, REGISTRACIA)
        try:
            return {**len_verejne(data), "created_at": str(data["created_at"])}
        except (ValueError, KeyError, TypeError):
            return None

    def _nastavenie(self, s) -> dict:
        data = _json_zo_stroja(s, NASTAVENIE)
        return data if isinstance(data, dict) else {}

    def _pripraveny(self, s, kluce: dict) -> bool:
        trezor = rozbor_zoznam(s.spusti([SPUSTAC, "zoznam"], over=False, cita=True).text)
        return (all(trezor.get(m) for m in TREZOR_MENA)
                and self._registracia(s) is not None
                and not self._chybajuce_schemy(s)
                and s.spusti(["test", "-f", JEDNOTKA_NA_STROJI], over=False, cita=True).kod == 0
                and _json_zo_stroja(s, KLUCE_REDIMA) == kluce)

    # --- kontrola (len číta) -------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        try:
            return self._over_zapnuty(s) if self._zapnuty(s) else self._over_vypnuty(s)
        except ChybaPrikazu as e:
            return [Zistenie(False, str(e), "Opravte príčinu a spustite kontrolu znova.")]

    def _over_vypnuty(self, s) -> list[Zistenie]:
        z = [Zistenie(True, VYPNUTY)]
        if self._sluzba(s, "is-active") in ("active", "activating") or self._sluzba(s, "is-enabled") == "enabled":
            z.append(Zistenie(False, "Služba kanála je ešte zapnutá, hoci nie je zapnutý modul alebo chýba súhlas.", RADA))
        return z

    def _over_zapnuty(self, s) -> list[Zistenie]:
        kluce = kluce_redima()
        if not kluce:
            return [Zistenie(False, BEZ_KLUCA, "Počkajte na ďalšie vydanie a po aktualizácii spustite krok 11-kanal.")]
        if not self._pripraveny(s, kluce):
            return [Zistenie(False, "Kanál na stroji mozog ešte nie je pripravený.", RADA)]
        if not je_kod_domacnosti(self._nastavenie(s).get("domacnost")):
            return [Zistenie(False, "Kanál čaká na registráciu domácnosti.", REGISTRUJ, CLOVEK)]
        if s.spusti(["test", "-e", STOP], over=False, cita=True).kod == 0:
            return [Zistenie(False, "Kanál je zastavený vypínačom, nič neodchádza ani neprichádza.",
                             f"Ak ho chcete znova pustiť, zmažte na stroji mozog súbor {STOP}.", CLOVEK)]
        if self._sluzba(s, "is-active") != "active":
            return [Zistenie(False, f"Služba {JEDNOTKA} nebeží.",
                             f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', JEDNOTKA)}.")]
        return [self._dovod(s) or self._spojenie(s)]

    def _dovod(self, s) -> Zistenie | None:
        """Prečo kanál stojí, ak to program kanála zistil z Redima; spojenie vtedy môže fungovať."""
        out = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", OTAZKA_DOVODU], over=False, cita=True)
        slova = out.text.split() if out.kod == 0 else []
        dovod = _protokol().DOVODY.get(slova[0]) if slova else None
        return Zistenie(False, *dovod, CLOVEK) if dovod else None

    def _spojenie(self, s) -> Zistenie:
        out = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", OTAZKA_SPOJENIA], over=False, cita=True)
        kedy = posledne_spojenie(out.text) if out.kod == 0 else None
        teraz = s.spusti(["date", "+%s"], cita=True).text.strip()
        vek = int(teraz) - kedy if kedy is not None and teraz.isdigit() else None
        if vek is not None and -60 <= vek <= MAX_VEK_SPOJENIA:
            return Zistenie(True, "Kanál je pripojený, domácnosť sa za posledných 15 minút spojila s Redimom.")
        return Zistenie(
            False, "Kanál čaká na zapnutie v portáli Redimo: domácnosť sa za posledných 15 minút s Redimom nespojila.",
            f"Zapnite kanál v portáli Redimo. Ak je zapnutý, skontrolujte internet a {pozri_zaznam('mozog', JEDNOTKA)}.",
            CLOVEK if kedy is None else "")

    # --- vykonanie (opakovateľné) --------------------------------------------

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        if not self._zapnuty(s):
            self._zastav(s)
            k.zapis(VYPNUTY)
            return
        kluce = kluce_redima()                 # chybné vydanie sa ukáže skôr, než sa niečo zmení
        zmena = self._programy(s, kluce)
        for schema in self._chybajuce_schemy(s):
            s.spusti(["mariadb", "kardea"], vstup=schema.read_text(encoding="utf-8"), cas=300)
        self._kluce_domacnosti(s)
        if nahrad_subor(s, JEDNOTKA_V_REPO, JEDNOTKA_NA_STROJI, 0o644):
            s.spusti(["systemctl", "daemon-reload"])
            zmena = True
        if not kluce:
            self._zastav(s)
            k.zapis(BEZ_KLUCA)
        elif not je_kod_domacnosti(self._nastavenie(s).get("domacnost")):
            self._zastav(s)
            k.zapis("Kanál ešte nemá kód domácnosti. " + REGISTRUJ)
        else:
            self._spusti(s, zmena)

    def _programy(self, s, kluce: dict) -> bool:
        s.spusti(["install", "-d", "-m", "755", PROGRAM.rpartition("/")[0], KONTROLA.rpartition("/")[0]])
        zmena = False
        for meno in PROGRAMY:
            zmena |= nahrad_subor(s, REPO / "jadro" / "kardea" / "bin" / meno, f"/opt/kardea/bin/{meno}", 0o755)
        zmena |= nahrad_subor(s, REPO / "nastroje" / "kontrola_udajov.py", KONTROLA, 0o644)
        if _json_zo_stroja(s, KLUCE_REDIMA) != kluce:
            s.zapis(KLUCE_REDIMA, json.dumps(kluce, indent=2) + "\n", prava=0o644)
            zmena = True
        return zmena

    def _kluce_domacnosti(self, s) -> None:
        """Chýbajúce kľúče vytvorí program v trezore; bokom sa zapíšu len ich verejné časti."""
        text = s.spusti([PROGRAM, "kluce"]).text
        if not text.strip():                   # skúška nasucho program nespustí
            return
        verejne = rozbor_klucov(text)
        stare = self._registracia(s)
        if stare and all(stare[meno] == verejne[meno] for meno in VEREJNE):
            return
        teraz = s.spusti(["date", "+%s"], cita=True).text.strip()
        if not teraz.isdigit():
            raise ChybaPrikazu(f"Stroj {s.meno} nepovedal čas. Zopakujte krok 11-kanal.")
        vznik = datetime.fromtimestamp(int(teraz), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        s.zapis(REGISTRACIA, json.dumps({**verejne, "created_at": vznik}, indent=2) + "\n", prava=0o644)

    def _spusti(self, s, zmena: bool) -> None:
        if self._sluzba(s, "is-enabled") != "enabled":
            s.spusti(["systemctl", "enable", JEDNOTKA])
        if self._sluzba(s, "is-active") != "active":
            s.spusti(["systemctl", "start", JEDNOTKA])
        elif zmena:
            s.spusti(["systemctl", "restart", JEDNOTKA])

    def _zastav(self, s) -> None:
        """Služba bez súhlasu nesmie bežať. Čo sa nedá zistiť ani zastaviť, je chyba; skúška nasucho to len vynechá."""
        nasucho = isinstance(s, Nasucho)
        subor = s.spusti(["test", "-f", JEDNOTKA_NA_STROJI], over=False, cita=True).kod
        if subor == 1 or subor and nasucho:     # služba na stroji nie je, nie je čo zastaviť
            return
        if subor:
            raise ChybaPrikazu(f"Na stroji mozog sa nedá zistiť, či je tam služba {JEDNOTKA}. Zopakujte krok 11-kanal.")
        otazky = (("is-active", ("active", "activating"), "stop"),       # activating = čaká na reštart
                  ("is-enabled", ("enabled",), "disable"))
        for otazka, zapnuta, prikaz in otazky:
            stav = self._sluzba(s, otazka)
            if not stav and nasucho:
                continue
            if not stav:
                raise ChybaPrikazu(f"Stroj mozog nepovedal, či služba {JEDNOTKA} beží, preto nevieme, či je zastavená. "
                                   f"Zopakujte krok 11-kanal. Ak nepomôže, {pozri_zaznam('mozog', JEDNOTKA)}.")
            if stav in zapnuta and s.spusti(["systemctl", prikaz, JEDNOTKA], over=False).kod:
                raise ChybaPrikazu(f"Službu {JEDNOTKA} sa nepodarilo zastaviť (systemctl {prikaz}). Zopakujte krok "
                                   f"11-kanal. Ak nepomôže, {pozri_zaznam('mozog', JEDNOTKA)}.")

    # --- príkazy bin/domov ----------------------------------------------------

    def _mozog_so_zapnutym(self, k):
        """Stroj mozog, keď je modul zapnutý; inak povie, čo treba, a vráti None."""
        s = k.stroje.get("mozog")
        if s is None:
            k.zapis("Stroj mozog nie je zapojený. Najprv dokončite krok 01-stroje.")
        elif not self._zapnuty(s):
            k.zapis(f"{VYPNUTY} Ak ho chcete: bin/domov suhlas kanal ano.")
        else:
            return s
        return None

    def registracia(self, k) -> dict | None:
        """Údaje na registráciu: verejné kľúče a ich odtlačky (RFC 7638) na porovnanie."""
        s = self._mozog_so_zapnutym(k)
        if s is None:
            return None
        data = self._registracia(s)
        if data is None:
            k.zapis(NAJPRV_KROK)
            return None
        return {**data, "odtlacky": {meno: data[meno]["kid"] for meno in VEREJNE}}

    def zadaj_kod(self, k, kod: str) -> int:
        """Zapíše kód domácnosti a spustí službu. Vráti 0, 1 keď sa to nedá, 2 pri zlom tvare kódu."""
        if not je_kod_domacnosti(kod):
            k.zapis("Kód domácnosti má tvar dom- a 10 malých písmen bez samohlások a bez y. Opíšte ho presne.")
            return 2
        s = self._mozog_so_zapnutym(k)
        if s is None:
            return 1
        kluce = kluce_redima()
        if not self._pripraveny(s, kluce):
            k.zapis(NAJPRV_KROK)
            return 1
        stare = self._nastavenie(s)
        if je_kod_domacnosti(stare.get("domacnost")) and stare["domacnost"] != kod:
            k.zapis(f"Domácnosť už má kód {stare['domacnost']}, nič som nezmenil. Ak bol zadaný zle, zmažte na "
                    f"stroji mozog súbor {NASTAVENIE} a zadajte kód znova.")
            return 1
        nove = {**stare, "domacnost": kod, "cesta_kontroly": KONTROLA}
        if nove != stare:
            s.zapis(NASTAVENIE, json.dumps(nove, indent=2) + "\n", prava=0o600)
        if not kluce:
            k.zapis(f"Kód je uložený. {BEZ_KLUCA} Po aktualizácii spustite bin/domov sprav 11-kanal.")
            return 1
        self._spusti(s, nove != stare)
        k.zapis("Kód domácnosti je uložený a služba kanála beží. Teraz kanál zapnite v portáli Redimo.")
        return 0

    def samo(self, k, zapnut: bool) -> int:
        """Starú predvoľbu možno odstrániť, nie obnoviť."""
        if zapnut:
            k.zapis("Každú správu podpore schvaľujete osobitne. Návrhy ukáže bin/domov kanal navrhy.")
            return 1
        s = self._mozog_so_zapnutym(k)
        if s is None:
            return 1
        stare = self._nastavenie(s)
        if not je_kod_domacnosti(stare.get("domacnost")):
            k.zapis("Kanál ešte nemá kód domácnosti. " + REGISTRUJ)
            return 1
        ine = [a for a in stare.get("auto_schvalenie", []) if a != SAMO]
        nove = {**stare, "auto_schvalenie": ine}
        if nove != stare:
            s.zapis(NASTAVENIE, json.dumps(nove, indent=2) + "\n", prava=0o600)
        k.zapis("Výsledok aktualizácie počká na vaše schválenie (bin/domov kanal navrhy).")
        return 0

    def program(self, k, co: str, id_: str | None = None) -> tuple:
        """Spustí program kanála na stroji mozog, vráti (kód, výpis). Schválenie beží v termináli človeka."""
        s = k.stroje.get("mozog")
        if s is None or s.spusti(["test", "-f", PROGRAM], over=False, cita=True).kod != 0:
            k.zapis(NAJPRV_KROK)
            return 1, ""
        prikaz = [PROGRAM, co, *([id_] if id_ else [])]
        if co == "schval":
            return s.terminal(prikaz), ""
        out = s.spusti(prikaz, over=False, cita=True)
        if out.chyba.strip():
            k.zapis(out.chyba.strip())
        return out.kod, out.text


KROK = Kanal()
