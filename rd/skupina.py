"""Domáca skupina na stroji mozog: kedy jej služba beží, jej nasadenie, upratanie a kontrola (docs/SIET.md, Domáca skupina).

Dom, ktorý je sám, má len programy a prázdne tabuľky. Používateľ, tajomstvo v trezore a služba pribudnú, až keď dom skupinu
zakladá, vstupuje do nej alebo sa obnovuje zo zálohy iného domu. Pri vypnutí siete si člen skupiny ponechá tajomstvo.

  zosulad(s, siet)    zapne alebo uprace službu podľa toho, čo povie program skupiny
  priprav(s)          všetko okrem spustenia, pred príkazom, ktorý skupinu začína
  vypni(s)            sieť domácností je vypnutá, skupina nemá ako hovoriť
  vybav_ziadost(s)    skupinu začal alebo ukončil človek vo formulári Home Assistanta; beží priamo na stroji mozog
  zistenia(s, teraz)  čo o skupine vie krok 14-siet a nočná kontrola
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from rd.kroky import CLOVEK, Zistenie, pozri_zaznam
from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import nahrad_subor, nasad_mapu, rozbor_zoznam
from rd.kroky.k03_trezor import SPUSTAC as TREZOR
from rd.stroj import ChybaPrikazu, Vystup

# Most potrebuje aj služba siete, preto idú na stroj vždy spolu s ňou.
PROGRAMY = tuple(f"jadro/siet/{m}" for m in ("most.py", "clenstvo.py", "spolupraca.py", "skupina.py",
                                             "sluzba_skupiny.py"))
PROGRAM = "/opt/redimo-siet/jadro/siet/skupina.py"
SPUSTAC = ["/opt/redimo-siet/venv/bin/python", "-I", PROGRAM]
SLUZBA = "redimo-domov-skupina.service"
JEDNOTKA_V_REPO = REPO / "instalacia" / "mozog" / "systemd" / SLUZBA
# Jednotka vzniká prvá a mizne posledná. Podľa nej sa prerušené nasadenie aj upratanie dokončí.
JEDNOTKA = f"/etc/systemd/system/{SLUZBA}"
POUZIVATEL = "redimo-skupina"
STAVOVY = "/var/lib/redimo-skupina"
STAV = f"{STAVOVY}/stav.json"
SCHEMA = REPO / "schema" / "004_skupina.sql"
SCHEMA_VERZIA = 4
TREZOR_KLUC = "KARDEA_SKUPINA_ULOZENIE"
TREZOR_SUBOR = "/run/kardea/trezor/skupina_ulozenie"
CLENOVIA = "redimo-domov-clenovia.service"      # tajomstvo skupiny načíta len pri štarte
ZIADOST = "/run/redimo-clenovia/skupina"
CITA = ("siet_preukazy", "znalosti", "poznatky", "incidents", "udalosti")      # zdroje údajov, nemení ich
OTAZKA_CLENA = "SELECT COUNT(*) FROM skupina_nastavenie WHERE meno='kluc'"      # kľúč má len dom, ktorý v skupine je
MAX_TICHO = 5 * 60
MAX_BEZ_ZBERU = 15 * 60
MAX_VEK_ZALOHY = 2 * 24 * 3600
RADA = "Spustite krok 14-siet."
NEBEZI = "Služba domácej skupiny nebeží, s inými domami sa nič nevymieňa."
OSTAVA = ("Dom je stále v domácej skupine. Kým je sieť vypnutá, ostatné domy hlásia, že mlčí, a ich údaje sa tu o mesiac zmažú. "
          "Natrvalo z nej odíde príkazom bin/domov skupina odid, sieť pritom musí byť zapnutá.")


def program(s, co: str, hodnota: str | None = None, *, vstup=None, cas=300) -> Vystup:
    """Kód pozvánky ani odpoveď telefónu nejdú v príkaze, len na vstupe."""
    return s.spusti([*SPUSTAC, co, *([hodnota] if hodnota is not None else [])], vstup=vstup, cas=cas, over=False)


def prikazy_databazy() -> list:
    """Používateľ mení len tabuľky skupiny, zdroje údajov číta. Prihlási sa len ako ten istý používateľ stroja."""
    tabulky = re.findall(r"CREATE TABLE IF NOT EXISTS `(skupina_\w+)`", SCHEMA.read_text(encoding="utf-8"))
    kto = f"'{POUZIVATEL}'@'localhost'"
    return [f"CREATE USER IF NOT EXISTS {kto} IDENTIFIED VIA unix_socket;",
            *(f"GRANT SELECT, INSERT, UPDATE, DELETE ON kardea.{t} TO {kto};" for t in tabulky),
            *(f"GRANT SELECT ON kardea.{t} TO {kto};" for t in CITA)]


# --- čítanie ------------------------------------------------------------------

def _je(s, *prikaz) -> bool:
    return s.spusti(list(prikaz), over=False, cita=True).kod == 0


def _otazka(s, otazka: str) -> str:
    return s.spusti(["systemctl", otazka, SLUZBA], over=False, cita=True).text.strip()


def prava_su(s, pouzivatel: str, prikazy: list) -> bool:
    """Má používateľ databázy aspoň toľko práv, koľko mu dávajú príkazy? Neúplné ostanú po prerušení."""
    otazka = f"SELECT COUNT(*) FROM tables_priv WHERE User='{pouzivatel}'"
    pocet = s.spusti(["mariadb", "mysql", "-N", "-B", "-e", otazka], over=False, cita=True).text.strip()
    return pocet.isdigit() and int(pocet) >= sum(p.startswith("GRANT") for p in prikazy)


def nasadena(s) -> bool:
    return _je(s, "test", "-f", JEDNOTKA)


def bezi_navyse(s) -> bool:
    """Beží alebo je zapnutá služba, hoci sieť domácností je vypnutá?"""
    return _otazka(s, "is-active") == "active" or _otazka(s, "is-enabled") == "enabled"


# --- nasadenie a upratanie (opakovateľné) -------------------------------------

def zosulad(s, siet: str | None = None, zmena: bool = False):
    """Služba beží práve vtedy, keď má čo robiť. Vráti, či beží, None, keď sa to nedá zistiť; vtedy sa nič nemení."""
    out = program(s, "zosulad", siet)
    stav = out.text.strip() if out.kod == 0 else ""
    if stav == "obnovene":
        _napln(s)
        zmena = True
    potrebna = {"treba": True, "obnovene": True, "netreba": False}.get(stav)
    if potrebna:
        zapni(s, zmena)
    elif potrebna is False:
        uprac(s)
    return potrebna


def vybav_ziadost(s) -> None:
    """Spustí ju redimo-domov-skupina-zapni.path. Zo súboru sa číta len to, či pripraviť tajomstvo skôr, než dom zadá kód;
    či má služba bežať, hovorí databáza."""
    try:
        co = s.citaj(ZIADOST).strip()
    except (OSError, ChybaPrikazu):                     # zmizol s reštartom služby členov, nič nežiada
        return
    if co == b"priprav":
        priprav(s)
        s.spusti(["systemctl", "try-restart", CLENOVIA], over=False)        # pýtala si ho, lebo tajomstvo ešte nemá
    else:
        zosulad(s)


def _napln(s) -> None:
    nasad_mapu(s)
    s.spusti([TREZOR, "napln"])
    s.spusti(["systemctl", "try-restart", CLENOVIA], over=False)


def povol_kalendar(s):
    if _je(s, "id", POUZIVATEL):
        verzie = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"], cita=True).text
        if "22" in verzie.split():
            s.spusti(["mariadb"], vstup=f"GRANT SELECT ON kardea.skupina_kalendar TO '{POUZIVATEL}'@'localhost';")


def priprav(s, zmena: bool = False) -> bool:
    """Kľúč uloženia musí byť na mieste skôr, než program zamkne prvé tajomstvo skupiny. Vráti, či sa niečo zmenilo."""
    if nahrad_subor(s, JEDNOTKA_V_REPO, JEDNOTKA, 0o644):
        s.spusti(["systemctl", "daemon-reload"])
        zmena = True
    if not _je(s, "id", POUZIVATEL):
        s.spusti(["useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", POUZIVATEL])
    if zmena or not prava_su(s, POUZIVATEL, prikazy_databazy()):      # nové vydanie mohlo pridať tabuľku
        s.spusti(["mariadb"], vstup="\n".join(prikazy_databazy()) + "\n", cas=60)
    povol_kalendar(s)
    if not _je(s, "test", "-f", TREZOR_SUBOR):
        s.spusti([TREZOR, "generuj", TREZOR_KLUC])      # hodnotu vytvorí trezor, tu ju nikto nevidí
        _napln(s)
        zmena = True
    return zmena


def zapni(s, zmena: bool = False) -> None:
    zmena = priprav(s, zmena)
    if _otazka(s, "is-enabled") != "enabled":
        s.spusti(["systemctl", "enable", SLUZBA])
    if _otazka(s, "is-active") != "active":
        s.spusti(["systemctl", "start", SLUZBA])
    elif zmena or zaseknuta(s):
        s.spusti(["systemctl", "restart", SLUZBA])


def uprac(s) -> None:
    """Listiny, spoločné riešenia a kópie so svojou lehotou ostanú v databáze, stráži ich program skupiny."""
    if not nasadena(s):
        return
    if _otazka(s, "is-active") in ("active", "activating"):
        s.spusti(["systemctl", "stop", SLUZBA])
    if _otazka(s, "is-enabled") == "enabled":
        s.spusti(["systemctl", "disable", SLUZBA])
    s.spusti(["mariadb"], vstup=f"DROP USER IF EXISTS '{POUZIVATEL}'@'localhost';\n", cas=60)
    if not v_skupine(s) and rozbor_zoznam(s.spusti([TREZOR, "zoznam"], cita=True).text).get(TREZOR_KLUC):
        s.spusti([TREZOR, "odober", TREZOR_KLUC])
        _napln(s)
    if _je(s, "id", POUZIVATEL):
        s.spusti(["userdel", POUZIVATEL])
    s.spusti(["rm", "-rf", STAVOVY])
    s.spusti(["rm", "-f", JEDNOTKA])
    s.spusti(["systemctl", "daemon-reload"])


def vypni(s) -> bool:
    """Program si zapamätá, odkedy je sieť vypnutá: o iných domoch sa už nič nedozvie, ich údaje preto o mesiac zmaže. Vráti,
    či dom v skupine ostáva."""
    ostava = nasadena(s) and v_skupine(s)
    if _je(s, "test", "-f", PROGRAM):
        program(s, "zosulad", "vypnuta")
    uprac(s)
    return ostava


# --- kontrola (len číta) ------------------------------------------------------

def v_skupine(s) -> bool:
    out = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", OTAZKA_CLENA], over=False, cita=True)
    return out.kod == 0 and out.text.strip() not in ("", "0")


def _stav(s) -> dict:
    try:
        x = json.loads(s.citaj(STAV))
        return x if isinstance(x, dict) else {}
    except (OSError, ChybaPrikazu, ValueError):
        return {}


def zaseknuta(s) -> bool:
    """Reštart pomôže, keď sa služba neozýva alebo nečíta Home Assistant: vymenený prístupový token načíta až pri štarte."""
    teraz, stav = s.spusti(["date", "+%s"], cita=True).text.strip(), _stav(s)
    stropy = {"tep": MAX_TICHO} if stav.get("caka_na_spravcu") else {"tep": MAX_TICHO, "zber": MAX_BEZ_ZBERU}
    return teraz.isdigit() and any(vek is None or vek > strop for vek, strop in (
        (_vek(stav.get(pole), int(teraz)), strop) for pole, strop in stropy.items()))


def nabieha(s) -> bool:
    return _otazka(s, "is-active") == "active" and zaseknuta(s)


def pada(s) -> bool:
    """Služba, ktorá skončila sama, lebo už nemá čo robiť, je len `inactive`."""
    return _otazka(s, "is-active") in ("failed", "activating")


def zistenia(s, teraz: int) -> list:
    """Dom, ktorý je sám, tu nemá čo hlásiť."""
    clen = v_skupine(s)
    if pada(s) or (clen and _otazka(s, "is-active") != "active"):
        return [Zistenie(False, NEBEZI, f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', SLUZBA)}.")]
    if not clen:
        return []
    return _podla_stavu(_stav(s), teraz) or [Zistenie(True, "Služba domácej skupiny beží a ostatné domy majú, čo majú mať.")]


def _podla_stavu(stav: dict, teraz: int) -> list:
    """Len problémy. Zápis stavu píše služba raz za minútu, sú v ňom iba časy."""
    vek = {pole: _vek(stav.get(pole), teraz) for pole in ("tep", "zber", "poplach_od", "zaloha", "zaloha_od")}
    if vek["tep"] is None or vek["tep"] > MAX_TICHO:
        return [Zistenie(False, "Služba domácej skupiny sa už vyše päť minút neozvala, ostatné domy nevedia, čo sa tu deje.",
                         f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', SLUZBA)}.")]
    if stav.get("caka_na_spravcu"):
        return [Zistenie(False, "Ostatné domy skupiny tento počítač ešte neuznali, čaká sa na správcu.",
                         "Nech ho potvrdí v telefóne. Čo presne chýba, ukáže bin/domov skupina stav.", CLOVEK)]
    z = []
    if vek["zber"] is None or vek["zber"] > MAX_BEZ_ZBERU:
        z.append(Zistenie(False, "Služba domácej skupiny neprečítala Home Assistant, iné domy odtiaľto nedostanú ani poplach.",
                          f"Skontrolujte, či Home Assistant beží. Keď ste vymenili jeho prístupový token: {RADA}"))
    if vek["poplach_od"] is not None and vek["poplach_od"] > MAX_TICHO:
        z.append(Zistenie(False, f"Poplach už {vek['poplach_od'] // 60} minút čaká na odoslanie z tohto domu.",
                          "Skontrolujte tu internet a potom bin/domov skupina stav."))
    if vek["zaloha_od"] is not None and all(v is None or v > MAX_VEK_ZALOHY for v in (vek["zaloha_od"], vek["zaloha"])):
        z.append(Zistenie(False, "Záloha tohto domu u iných domov skupiny je staršia než dva dni alebo ju ešte nikto nemá.",
                          "Spustite bin/domov skupina zaloha a o hodinu pozrite bin/domov skupina stav."))
    return z


def _vek(cas, teraz: int):
    """Koľko sekúnd ubehlo, None, keď čas nie je alebo je z budúcnosti."""
    try:
        vek = teraz - int(datetime.strptime(cas, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
    except (TypeError, ValueError):
        return None
    return vek if vek >= -300 else None
