"""Členovia domácnosti na stroji mozog: programy, podpisovač, služba a príkaz do konzoly (docs/CLENOVIA.md).

Práva ľudí platia v každom dome, aj v tom, ktorý sieť domácností nechce. Preto ich nasadí krok 06-domacnost a nie krok siete.

  nasad(s)       opakovateľné, volá sa, keď platí profil domácnosti
  zistenia(s)    čo o členoch vie krok 06-domacnost, len číta
"""
from __future__ import annotations

import json
import re

from rd.kroky import CLOVEK, Zistenie, pozri_zaznam
from rd.kroky.k02_mozog import REPO, schema_verzie
from rd.kroky.k03_trezor import SABLONY_V_REPO, nahrad_subor, nasad_mapu
from rd.kroky.k03_trezor import SPUSTAC as TREZOR
from rd.stroj import ChybaPrikazu, Nasucho

ZAKLAD = "/opt/redimo-clenovia"
SLUZBA, PODPISOVAC = "redimo-domov-clenovia.service", "redimo-domov-podpisovac.service"
ZAPINAC, ZAPNI = "redimo-domov-skupina-zapni.path", "redimo-domov-skupina-zapni.service"
JEDNOTKY = (PODPISOVAC, SLUZBA, ZAPNI, ZAPINAC)
JEDNOTKY_V_REPO = REPO / "instalacia" / "mozog" / "systemd"
KONZOLA_V_REPO, KONZOLA = REPO / "instalacia" / "mozog" / "clenovia" / "domov-clenovia", "/usr/local/sbin/domov-clenovia"
POUZIVATEL, POUZIVATEL_PODPISOVACA = "redimo-clenovia", "redimo-podpisovac"
TREZOR_KLUC, TREZOR_SUBOR = "KARDEA_KLUCE_DOMU", "/run/kardea/trezor/kluce_domu"
SCHEMY = {3: "003_siet.sql", 4: "004_skupina.sql", 6: "006_clenovia.sql"}
# Domácu skupinu začne človek aj vo formulári. Jej službu potom zapne správca stroja tým istým programom ako krok 14-siet.
PRE_SKUPINU = ("rd/__init__.py", "rd/stroj.py", "rd/skupina.py", "rd/kontext.py", "rd/odovzdanie.py",
               "rd/kroky/__init__.py",
               "rd/kroky/k00_pripravenost.py", "rd/kroky/k02_mozog.py", "rd/kroky/k03_trezor.py",
               "instalacia/mozog/systemd/redimo-domov-skupina.service", "schema/004_skupina.sql", "jadro/kardea/etc-kardea/trezor_mapa.json")
STAV = "/var/lib/redimo-clenovia/stav.json"
PONUKA = "/var/lib/kardea/ponuka.json"           # má ho dom, v ktorom už prebehol krok 08-hlas
OTAZKA_ZALOZENIA = "SELECT COUNT(*) FROM skupina_nastavenie WHERE meno='dom'"
RADA = "Spustite krok 06-domacnost."
ZALOZTE = ("Otvorte v Proxmoxe stroj redimo-domov-mozog, záložku Console, a zadajte: domov-clenovia zaloz. Zapíše správcu "
           "a ďalších ľudí z profilu a ukáže obnovovací kód domácnosti. Odpíšte si ho a odložte mimo počítača, je to iný kód "
           "než kód trezora.")
OBNOVTE = ("Otvorte v Proxmoxe stroj redimo-domov-mozog, záložku Console, a zadajte: domov-clenovia obnov. Prepíšte papierový "
           "obnovovací kód domácnosti a odpíšte si nový. Potom vám do telefónu príde žiadosť potvrdiť tento počítač.")


def programy() -> tuple:
    """Program členov používa časti siete, preto berie jej celý zoznam. Má vlastnú kópiu: krok 14-siet podľa zmeny svojej
    spozná, že má reštartovať svoje služby."""
    from rd.kroky import k14_siet
    sablony = (p.relative_to(REPO).as_posix() for p in sorted(SABLONY_V_REPO.glob("*.tpl")))        # patria k mape tajomstiev
    return tuple(dict.fromkeys((*k14_siet.PROGRAMY, "jadro/siet/clenovia.py", "jadro/siet/podpisovac.py", *PRE_SKUPINU,
                                *sablony)))


def prikazy_databazy() -> list:
    """Používateľ mení len listiny, tabuľky skupiny a prepojenie s účtami. Prihlási sa len ako ten istý používateľ stroja."""
    text = "".join((REPO / "schema" / SCHEMY[v]).read_text(encoding="utf-8") for v in (4, 6))
    kto = f"'{POUZIVATEL}'@'localhost'"
    return [f"CREATE USER IF NOT EXISTS {kto} IDENTIFIED VIA unix_socket;",
            *(f"GRANT SELECT, INSERT, UPDATE, DELETE ON kardea.{t} TO {kto};"
              for t in re.findall(r"CREATE TABLE IF NOT EXISTS `(\w+)`", text)),
            f"GRANT SELECT ON kardea.siet_preukazy TO {kto};"]


def _je(s, *prikaz) -> bool:
    return s.spusti(list(prikaz), over=False, cita=True).kod == 0


def _stav(s, otazka: str, jednotka: str) -> str:
    return s.spusti(["systemctl", otazka, jednotka], over=False, cita=True).text.strip()


def _chybajuce_schemy(s) -> list:
    out = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"], over=False, cita=True)
    return [subor for verzia, subor in SCHEMY.items() if verzia not in schema_verzie(out.text)]


def nasad(s) -> None:
    zmena = False
    for subor in _chybajuce_schemy(s):
        s.spusti(["mariadb", "kardea"], vstup=(REPO / "schema" / subor).read_text(encoding="utf-8"), cas=300)
    for kto, skupiny in ((POUZIVATEL_PODPISOVACA, []), (POUZIVATEL, ["--groups", "kardea"])):     # kardea číta profil
        if not _je(s, "id", kto):
            s.spusti(["useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", *skupiny, kto])
    s.spusti(["mariadb"], vstup="\n".join(prikazy_databazy()) + "\n", cas=60)
    # Pri prechode z .5 sa členovia spúšťajú skôr než krok 14. Systemd
    # načíta súbor iba pri štarte, preto ho pripravíme už pred výmenou jednotky.
    spojenie = "/run/kardea/trezor/skupina_spojenie"
    prechod = _je(s, "test", "-f", "/run/kardea/trezor/siet_sietovy") and not _je(s, "test", "-f", spojenie)
    if prechod:
        s.spusti([TREZOR, "spojenie-skupiny"])
    chyba_kluc = not _je(s, "test", "-f", TREZOR_SUBOR)
    if chyba_kluc:
        s.spusti([TREZOR, "generuj", TREZOR_KLUC])          # hodnotu vytvorí trezor, tu ju nikto nevidí
    if chyba_kluc or prechod:
        nasad_mapu(s)
        s.spusti([TREZOR, "napln"])
        if prechod and not isinstance(s, Nasucho) and not _je(s, "test", "-f", spojenie):
            raise ChybaPrikazu("Kľúč skupiny sa nepripravil. Služba členov ostala bez zmeny.")
        zmena = True
    zmena |= _programy(s)
    if any([nahrad_subor(s, JEDNOTKY_V_REPO / j, f"/etc/systemd/system/{j}", 0o644) for j in JEDNOTKY]):
        s.spusti(["systemctl", "daemon-reload"])
        zmena = True
    for j in (PODPISOVAC, SLUZBA, ZAPINAC):
        if _stav(s, "is-enabled", j) != "enabled":
            s.spusti(["systemctl", "enable", j])
        if zmena or _stav(s, "is-active", j) != "active":
            s.spusti(["systemctl", "restart", j])


def _programy(s) -> bool:
    priecinky = sorted({f"{ZAKLAD}/{p}".rpartition("/")[0] for p in programy()})
    s.spusti(["install", "-d", "-m", "755", ZAKLAD, *priecinky])
    return any([*(nahrad_subor(s, REPO / p, f"{ZAKLAD}/{p}", 0o644) for p in programy()),
                nahrad_subor(s, KONZOLA_V_REPO, KONZOLA, 0o755)])


def zalozena(s) -> bool:
    out = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", OTAZKA_ZALOZENIA], over=False, cita=True)
    return out.kod == 0 and out.text.strip() not in ("", "0")


def _json(s, cesta: str) -> dict:
    try:
        x = json.loads(s.citaj(cesta))
        return x if isinstance(x, dict) else {}
    except (OSError, ChybaPrikazu, ValueError):
        return {}


def zistenia(s) -> list:
    stoja = [j for j in (PODPISOVAC, SLUZBA) if _stav(s, "is-active", j) != "active"]
    if stoja or not _je(s, "test", "-f", KONZOLA):
        return [Zistenie(False, "Programy členov domácnosti nebežia, práva ľudí sa nedajú meniť. Doterajšie platia ďalej.",
                         f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', (stoja or [SLUZBA])[0])}.")]
    if not zalozena(s):
        veta = "Domácnosť ešte nemá zakladaciu listinu, nikto v nej preto nemá podpísané práva."
        # Dom z času pred členmi ide ďalej ako doteraz. Inak by sa každá jeho aktualizácia vrátila, lebo čaká na človeka.
        return [Zistenie(True, f"Pozor: {veta} {ZALOZTE}") if _je(s, "test", "-f", PONUKA)
                else Zistenie(False, veta, ZALOZTE, CLOVEK)]
    if _json(s, STAV).get("kluce") is False:
        return [Zistenie(False, "Kľúče ľudí ostali v trezore starého počítača, tento zatiaľ nič nepodpíše a ostatné domy ho "
                         "neuznajú.", OBNOVTE, CLOVEK)]
    return [Zistenie(True, "Domácnosť je založená a jej členovia majú podpísané práva.")]
