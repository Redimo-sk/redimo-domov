"""Krok 03-trezor: trezor domácnosti na stroji mozog.

Cieľový stroj je k.stroje["mozog"]. Všetky čítacie príkazy bežia s cita=True;
chýbajúci súbor v kontajneri hlási ChybaPrikazu (cez citaj), nie OSError.
Hodnotu tajomstva krok nikdy nečíta, nevypisuje ani nezapisuje – tajomstvá
vygeneruje a spravuje si ich samotný trezor (domov-trezor) priamo na stroji.

sprav() je opakovateľné: súbory zapisuje len pri zmene obsahu, existujúce
tajomstvá nemení (generuj), jednotku nerestartuje, keď sa mapa ani šablóny
nezmenili. Obsah nastavení držíme v súboroch v jadro/kardea a instalacia/mozog.
"""
from __future__ import annotations

import json
from pathlib import Path

from rd.kroky import CLOVEK, Krok, Zistenie, pozri_zaznam
from rd.stroj import ChybaPrikazu

REPO = Path(__file__).resolve().parents[2]
TREZOR_V_REPO = REPO / "jadro" / "kardea" / "bin" / "kardea_trezor_domov.py"
MAPA_V_REPO = REPO / "jadro" / "kardea" / "etc-kardea" / "trezor_mapa.json"
SABLONY_V_REPO = REPO / "jadro" / "kardea" / "data" / "trezor" / "sablony"
SPUSTAC_V_REPO = REPO / "instalacia" / "mozog" / "trezor" / "domov-trezor"
JEDNOTKA_V_REPO = REPO / "instalacia" / "mozog" / "systemd" / "trezor-kardea.service"

TREZOR_BIN = "/opt/kardea/bin/kardea_trezor_domov.py"
SPUSTAC = "/usr/local/sbin/domov-trezor"
MAPA_NA_STROJI = "/etc/kardea/trezor_mapa.json"
SABLONY_NA_STROJI = "/opt/kardea/trezor/sablony"
JEDNOTKA_NA_STROJI = "/etc/systemd/system/trezor-kardea.service"
JEDNOTKA_MENO = "trezor-kardea.service"
KLUC = "/etc/kardea-trezor/kluc"
POTVRDENIE = "/var/lib/kardea/trezor_potvrdeny.json"
RUN_ADRESAR = "/run/kardea/trezor"
ETC_ADRESAR = "/etc/kardea"

# Vnútorné tajomstvá, ktoré krok vygeneruje; existujúce sa nemenia.
VNUTORNE_KLUCE = (
    "KARDEA_LITELLM_KEY",
    "KARDEA_MOZOG_KLUC",
    "KARDEA_QDRANT_KLUC",
    "KARDEA_PORTAL_UCTY_KEY",
    "KARDEA_HA_FILES_TOKEN",
    "KARDEA_ROLLBACK_TOKEN",
    "KARDEA_MQTT_PASS",
)

CLOVEK_TEXT = (
    "Otvorte v Proxmoxe stroj redimo-domov-mozog, záložku Console, a zadajte: "
    "domov-trezor obnovovaci-kluc. Kód si vytlačte alebo odpíšte a odložte mimo počítača."
)


# --- čisté rozbory (testovateľné bez stroja) --------------------------------

def nacitaj_mapu_repo() -> dict:
    with open(MAPA_V_REPO, encoding="utf-8") as f:
        return json.load(f)


def povinne_subory(mapa: dict) -> list[str]:
    """Mená súborov z mapy, ktoré musia byť naplnené (nie voliteľné)."""
    return sorted(m for m, p in mapa["subory"].items() if p.get("volitelny") is not True)


def rozbor_zoznam(text: str) -> dict[str, bool]:
    """Z výstupu `domov-trezor zoznam` vráti meno položky -> je aktívna."""
    vysledok: dict[str, bool] = {}
    for riadok in text.splitlines():
        casti = riadok.split()
        if len(casti) >= 2 and casti[-1] in ("aktívny", "neaktívny"):
            vysledok[casti[0]] = casti[-1] == "aktívny"
    return vysledok


def rozbor_modov(text: str) -> dict[str, str]:
    """Z výstupu `find ... -printf '%m %p\\n'` vráti cesta -> práva (text)."""
    vysledok: dict[str, str] = {}
    for riadok in text.splitlines():
        casti = riadok.split(None, 1)
        if len(casti) == 2:
            vysledok[casti[1].strip()] = casti[0]
    return vysledok


def rozbor_stat_kluca(text: str) -> tuple[str, str, str] | None:
    """Z výstupu `stat -c '%U %G %a %n'` na kľúči vráti (vlastník, skupina, práva)."""
    casti = text.split()
    if len(casti) == 4:
        return casti[0], casti[1], casti[2]
    return None


def _citaj_alebo(s, cesta: str) -> bytes | None:
    try:
        return s.citaj(cesta)
    except (OSError, ChybaPrikazu):      # v kontajneri zlyhá `cat`, lokálne open()
        return None


def nahrad_subor(s, zdroj: Path, ciel: str, prava: int) -> bool:
    """Z repozitára na stroj zapíše len pri zmene obsahu; vráti, či sa zmenilo."""
    obsah = zdroj.read_bytes()
    if _citaj_alebo(s, ciel) == obsah:
        return False
    s.zapis(ciel, obsah, prava=prava, vlastnik="root:root")
    return True


def nasad_mapu(s) -> bool:
    """Šablóny a až potom mapa tajomstiev z tohto vydania. Volá to každý krok, ktorý pridáva svoje tajomstvo. Mapa so šablónou, ktorú
    stroj nemá, by po reštarte nechala bez tajomstiev celý dom."""
    zmena = False
    for tpl in sorted(SABLONY_V_REPO.glob("*.tpl")):
        zmena |= nahrad_subor(s, tpl, f"{SABLONY_NA_STROJI}/{tpl.name}", 0o644)
    return nahrad_subor(s, MAPA_V_REPO, MAPA_NA_STROJI, 0o644) or zmena


class Trezor(Krok):
    id = "03-trezor"
    nazov = "Trezor domácnosti na stroji mozog"
    zavisi = ("02-mozog",)
    clovek = CLOVEK_TEXT

    # --- kontrola (len číta) -------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(
                False,
                "Stroj mozog nie je zapojený.",
                "Pripojte kontajner mozog do k.stroje['mozog'].",
            )]
        z: list[Zistenie] = []

        # Kľúč trezora: vlastník root:root, práva 0400; obsah sa nikdy nečíta.
        out = s.spusti(["stat", "-c", "%U %G %a %n", KLUC], over=False, cita=True)
        stat_kluca = rozbor_stat_kluca(out.text) if out.kod == 0 else None
        kluc_ok = stat_kluca == ("root", "root", "400")
        z.append(Zistenie(
            kluc_ok,
            "Kľúč trezora existuje s vlastníkom root:root a právami 0400."
            if kluc_ok else
            "Kľúč trezora /etc/kardea-trezor/kluc chýba alebo nemá vlastníka root:root a práva 0400.",
            "Spustite krok 03-trezor, trezor založí (domov-trezor zaloz).",
        ))

        zoznam = rozbor_zoznam(
            s.spusti([SPUSTAC, "zoznam"], over=False, cita=True).text)
        chybaju = [m for m in VNUTORNE_KLUCE if not zoznam.get(m)]
        z.append(Zistenie(
            not chybaju,
            f"Všetkých {len(VNUTORNE_KLUCE)} vnútorných tajomstiev je v trezore aktívnych."
            if not chybaju else
            f"V trezore chýbajú alebo nie sú aktívne: {', '.join(chybaju)}.",
            "Spustite krok 03-trezor, chýbajúce tajomstvá vygeneruje (domov-trezor generuj).",
        ))

        jednotka_aktivna = s.spusti(
            ["systemctl", "is-active", JEDNOTKA_MENO], over=False, cita=True
        ).text.strip() == "active"
        z.append(Zistenie(
            jednotka_aktivna,
            f"Jednotka {JEDNOTKA_MENO} je aktívna."
            if jednotka_aktivna else
            f"Jednotka {JEDNOTKA_MENO} nie je aktívna.",
            f"Spustite krok 03-trezor, jednotku zapne a spustí; ak nepomôže, {pozri_zaznam('mozog', JEDNOTKA_MENO)}.",
        ))

        out = s.spusti(
            ["find", RUN_ADRESAR, "-maxdepth", "1", "-type", "f", "-printf", "%m %p\n"],
            over=False, cita=True)
        mody = rozbor_modov(out.text)
        mapa = nacitaj_mapu_repo()
        nedostupne = [m for m in povinne_subory(mapa) if f"{RUN_ADRESAR}/{m}" not in mody]
        zle_mody = sorted(c for c, m in mody.items() if m != "600")
        z.append(Zistenie(
            not nedostupne and not zle_mody,
            f"Všetky súbory v {RUN_ADRESAR} existujú a číta ich len správca."
            if not nedostupne and not zle_mody else
            f"Súbory z trezora chýbajú alebo majú iné práva než 0600: {', '.join(nedostupne + zle_mody)}.",
            "Spustite krok 03-trezor; ak nepomôže, spustite domov-trezor napln.",
        ))

        odkazy: dict[str, str | None] = {}
        for meno in povinne_subory(mapa):
            out = s.spusti(["readlink", f"{ETC_ADRESAR}/{meno}"], over=False, cita=True)
            odkazy[meno] = out.text.strip() if out.kod == 0 else None
        zle_odkazy = sorted(m for m, c in odkazy.items() if c != f"{RUN_ADRESAR}/{m}")
        z.append(Zistenie(
            not zle_odkazy,
            f"Odkazy v {ETC_ADRESAR} ukazujú do {RUN_ADRESAR}."
            if not zle_odkazy else
            f"Odkazy v {ETC_ADRESAR} neukazujú do {RUN_ADRESAR}: {', '.join(zle_odkazy)}.",
            "Spustite krok 03-trezor a potom domov-trezor napln, odkazy vytvorí.",
        ))

        potvrdene = s.spusti(
            ["test", "-f", POTVRDENIE], over=False, cita=True).kod == 0
        z.append(Zistenie(
            potvrdene,
            "Obnovovací kód trezora je potvrdený."
            if potvrdene else
            "Obnovovací kód trezora ešte nie je potvrdený.",
            CLOVEK_TEXT,
            CLOVEK,
        ))

        return z

    # --- vykonanie (opakovateľné) --------------------------------------------

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        zmena = nahrad_subor(s, TREZOR_V_REPO, TREZOR_BIN, 0o755)
        zmena |= nahrad_subor(s, SPUSTAC_V_REPO, SPUSTAC, 0o755)
        s.spusti([SPUSTAC, "zaloz"])
        for meno in VNUTORNE_KLUCE:
            s.spusti([SPUSTAC, "generuj", meno])
        zmena |= nasad_mapu(s)
        if nahrad_subor(s, JEDNOTKA_V_REPO, JEDNOTKA_NA_STROJI, 0o644):
            s.spusti(["systemctl", "daemon-reload"])
            zmena = True
        if s.spusti(["systemctl", "is-enabled", JEDNOTKA_MENO],
                    over=False, cita=True).text.strip() != "enabled":
            s.spusti(["systemctl", "enable", JEDNOTKA_MENO])
        aktivna = s.spusti(["systemctl", "is-active", JEDNOTKA_MENO],
                           over=False, cita=True).text.strip() == "active"
        if not aktivna:
            s.spusti(["systemctl", "start", JEDNOTKA_MENO])
        elif zmena:
            s.spusti(["systemctl", "restart", JEDNOTKA_MENO])
        else:
            # Hodnota v trezore sa mohla zmeniť alebo súbor zmiznúť. Prepíše sa len to, čo sa líši.
            s.spusti([SPUSTAC, "napln"])

KROK = Trezor()
