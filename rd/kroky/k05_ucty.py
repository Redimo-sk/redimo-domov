"""Krok 05-ucty: účty AI domácnosti a brána modelov na stroji mozog.

Účty patria domácnosti. Krok pozná len ich mená, hodnotu vloží človek v konzole stroja mozog.
Bez účtu krok tiež prejde: rozhovor je vypnutý, zariadenia sa ovládajú miestnymi povelmi.
Zo siete sa k bráne dostane len Home Assistant. Kým profil domácnosti nie je, len stroj mozog sám.
"""
from __future__ import annotations

import json

from rd.kroky import Krok, Zistenie, pozri_zaznam
from rd.kroky.k02_mozog import LOOPBACK, REPO, rozbor_ss_ltnh
from rd.kroky.k03_trezor import SPUSTAC, nahrad_subor
from rd.kroky.k04_ha import rozbor_zisteni
from rd.stroj import ChybaPrikazu

PROGRAMY = ("kardea_brana_config.py", "kardea_brana_siet.py", "kardea_domacnost.py")
DOPLNKY = ("kardea_brana_pravda.py", "pravda_slova.json",          # asistentka netvrdí, čo neurobila
           "kardea_brana_strop.py",                                # koľko AI stojí a mesačný strop
           "kardea_brana_google.py",                               # prepis reči cez účet Google
           "kardea_limity.py")                                     # limity účtov, zdroj je medzi programami (Z_PROGRAMOV)
Z_PROGRAMOV = ("kardea_limity.py",)
BRANA = "/opt/kardea/bin/kardea_brana_config.py"
SIET = "/opt/kardea/bin/kardea_brana_siet.py"
JEDNOTKA = "kardea-litellm.service"
# Ochrana portu je prvá, brána modelov ju vyžaduje.
JEDNOTKY = ("redimo-domov-brana.service", JEDNOTKA)
PORT = 4000
ZDRAVIE = f"http://127.0.0.1:{PORT}/health/liveliness"
CLOVEK_TEXT = (
    "Ak chcete rozhovor s asistentkou, otvorte v Proxmoxe stroj redimo-domov-mozog, záložku Console, a zadajte "
    "domov-trezor vloz MISTRAL_API_KEY (alebo GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY). Potom spustite tento krok "
    "znova."
)


def novsie_tajomstvo(s, jednotka: str, subor: str) -> bool:
    """Služba číta tajomstvá len pri štarte. Súbor novší než jej štart znamená, že beží so starým.

    Čas je na mikrosekundy: po reštarte stroja trezor súbory naplní a služba naštartuje v tej istej sekunde."""
    return novsi_subor(s, jednotka, "/run/kardea/trezor", "-name", subor)


def novsi_subor(s, jednotka: str, *kde) -> bool:
    """Je niečo z `kde` (cesty a podmienky pre find) novšie než štart služby? Krok prerušený až po výmene programu pri opakovaní
    už nič nevymení a bez tejto otázky by službu nechal bežať so starým."""
    od = s.spusti(["systemctl", "show", "--timestamp=us+utc", "-p", "ActiveEnterTimestamp", "--value", jednotka],
                  over=False, cita=True).text.strip()
    return bool(od) and bool(s.spusti(["find", *kde, "-newermt", od], over=False, cita=True).text.strip())


def stav_uctov(text: str) -> list[dict]:
    """Čo o účtoch ukázala ich posledná skúška: {"co", "rada", "priznaj"}. Je to druhý riadok `kardea_brana_config.py over`,
    staršie vydanie ho nemá."""
    try:
        ucty = json.loads(text.strip().partition("\n")[2])
        return [{"co": str(u["co"]), "rada": str(u["rada"]), "priznaj": bool(u["priznaj"])} for u in ucty]
    except (ValueError, KeyError, TypeError):
        return []


class Ucty(Krok):
    id = "05-ucty"
    nazov = "Účty AI a brána modelov"
    zavisi = ("03-trezor",)
    clovek = CLOVEK_TEXT

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        z = []
        out = s.spusti([BRANA, "over"], over=False, cita=True)
        ucty = out.text.strip().partition("\n")[0]
        z.append(Zistenie(
            out.kod == 0,
            f"Nastavenie brány modelov zodpovedá trezoru. {ucty}." if out.kod == 0
            else "Nastavenie brány modelov chýba alebo nezodpovedá účtom v trezore.",
            "Spustite krok 05-ucty, nastavenie zapíše znova.",
        ))
        if out.kod == 0 and ucty.startswith("Účty AI: žiadny"):
            z.append(Zistenie(True, "Rozhovor je vypnutý, zariadenia sa ovládajú miestnymi povelmi. " + CLOVEK_TEXT))
        if out.kod == 0:                        # odmietnutý účet inštaláciu nezastaví, povely fungujú aj bez neho
            z += [Zistenie(True, f"{u['co']} {u['rada']}".strip(), priznaj=u["priznaj"]) for u in stav_uctov(out.text)]
        aktivna = s.spusti(["systemctl", "is-active", JEDNOTKA], over=False, cita=True).text.strip() == "active"
        z.append(Zistenie(
            aktivna, f"Služba {JEDNOTKA} beží." if aktivna else f"Služba {JEDNOTKA} nebeží.",
            f"Spustite krok 05-ucty; ak nepomôže, {pozri_zaznam('mozog', JEDNOTKA)}.", strazi=True,
        ))
        if aktivna and novsie_tajomstvo(s, JEDNOTKA, "*.env"):
            z.append(Zistenie(False, "Kľúče v trezore sú novšie než bežiaca brána modelov.", "Spustite krok 05-ucty."))
        out = s.spusti(["curl", "-sS", "-m", "5", "-o", "/dev/null", "-w", "%{http_code}", ZDRAVIE], over=False, cita=True)
        kod, odpoveda = out.text.strip(), out.kod == 0 and out.text.strip() == "200"
        z.append(Zistenie(
            odpoveda, "Brána modelov odpovedá." if odpoveda else f"Brána modelov neodpovedá (kód {kod or 'žiadny'}).",
            f"Prvý štart trvá asi pol minúty. Potom {pozri_zaznam('mozog', JEDNOTKA)}.", strazi=True,
        ))
        adresy = rozbor_ss_ltnh(s.spusti(["ss", "-ltnH"], cita=True).text).get(PORT, set())
        z.append(self._dostupnost(s, adresy))
        return z

    def _dostupnost(self, s, adresy: set) -> Zistenie:
        """Na sieťovej adrese smie brána počúvať, len keď ochrana portu naozaj platí."""
        if adresy and adresy <= LOOPBACK:
            return Zistenie(True, "Brána modelov je dostupná len z tohto stroja.")
        if adresy and s.spusti([SIET, "over"], over=False, cita=True).kod == 0:
            return Zistenie(True, "Zo siete sa k bráne modelov dostane najviac Home Assistant.")
        return Zistenie(
            False,
            f"Brána modelov počúva na adresách: {', '.join(sorted(adresy))} a ochrana portu neplatí." if adresy
            else "Brána modelov nepočúva na žiadnej adrese.",
            f"Spustite krok 05-ucty; ak nepomôže, {pozri_zaznam('mozog', JEDNOTKY[0])}.",
        )

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        for meno in PROGRAMY:
            nahrad_subor(s, REPO / "jadro" / "kardea" / "bin" / meno, f"/opt/kardea/bin/{meno}", 0o755)
        # Najprv ochrana portu, až potom služba, ktorá počúva aj v domácej sieti.
        out = s.spusti([SIET, "nastav"], over=False)
        if out.kod != 0:
            raise ChybaPrikazu(" ".join(f"{z.co} {z.rada}" for z in rozbor_zisteni(
                out.text, "Ochrana portu brány modelov sa nenastavila.", "Zopakujte krok 05-ucty.") if not z.ok))
        zmena = False
        for meno in JEDNOTKY:
            zmena |= nahrad_subor(s, REPO / "instalacia" / "mozog" / "systemd" / meno, f"/etc/systemd/system/{meno}", 0o644)
        if zmena:
            s.spusti(["systemctl", "daemon-reload"])
        # Skôr než nastavenie: brána by bez súboru, na ktorý ukazuje, nenabehla.
        for meno in DOPLNKY:
            zdroj = REPO / "jadro" / "kardea" / ("bin" if meno in Z_PROGRAMOV else "litellm") / meno
            zmena |= nahrad_subor(s, zdroj, f"/opt/kardea/litellm/{meno}", 0o644)
        # Účty pridané po poslednom behu sa dostanú do súborov, z ktorých číta služba.
        s.spusti([SPUSTAC, "napln"])
        # Pri skúške nasucho program mlčí. Vtedy sa ráta s reštartom, lebo zmenu vylúčiť nevie.
        zmena = s.spusti([BRANA, "zapis"]).text.strip() != "nezmenené" or zmena
        if s.spusti(["systemctl", "is-enabled", JEDNOTKA], over=False, cita=True).text.strip() != "enabled":
            s.spusti(["systemctl", "enable", JEDNOTKA])
        aktivna = s.spusti(["systemctl", "is-active", JEDNOTKA], over=False, cita=True).text.strip() == "active"
        if zmena or not aktivna or novsie_tajomstvo(s, JEDNOTKA, "*.env"):
            s.spusti(["systemctl", "restart", JEDNOTKA])
            # Počká, kým brána odpovie, aby ďalší krok nenarazil na štartujúcu službu.
            s.spusti(["curl", "-sS", "-o", "/dev/null", "--retry", "60", "--retry-delay", "2",
                      "--retry-connrefused", "--max-time", "5", ZDRAVIE], cas=180)
        # Že brána beží, ešte neznamená, že účet odpovie. Nový kľúč sa preto raz naozaj vyskúša, výsledok povie kontrola.
        s.spusti([BRANA, "skuska"], over=False, cas=600)


KROK = Ucty()
