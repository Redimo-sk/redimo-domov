"""Krok 04-ha: nastavenie Home Assistanta, doplnky Mosquitto a SSH, integrácia MQTT.

Pracuje program na stroji mozog, lebo tam je v trezore token človeka. Token ani SSH kľúč
neopustia stroj mozog a krok ich nikdy nečíta.
"""
from __future__ import annotations

import json

from rd.kroky import Krok, Zistenie
from rd.kroky.k02_mozog import PREDLADANE_PASMO, REPO
from rd.kroky.k03_trezor import MAPA_NA_STROJI, MAPA_V_REPO, SPUSTAC, nahrad_subor, rozbor_zoznam
from rd.stroj import ChybaPrikazu

PROGRAM_V_REPO = REPO / "jadro" / "kardea" / "bin" / "kardea_ha_priprava.py"
PROGRAM = "/opt/kardea/bin/kardea_ha_priprava.py"
KLUC = "KARDEA_HA_SSH"
# Kľúč vznikne v pamäti stroja, uloží sa do trezora a dočasná kópia hneď zmizne.
NOVY_KLUC = ('d=$(mktemp -d /run/kardea/ha-ssh.XXXXXX) && trap \'rm -rf "$d"\' EXIT && '
             'ssh-keygen -q -t ed25519 -N "" -C kardea-mozog -f "$d/kluc" && '
             f'{SPUSTAC} vloz {KLUC} < "$d/kluc"')
CLOVEK_TEXT = (
    "Otvorte v prehliadači Home Assistant, vytvorte si účet správcu a v jeho profile (Zabezpečenie) dlhodobý "
    "prístupový token. V konzole stroja redimo-domov-mozog zadajte domov-trezor vloz HA_TOKEN a vložte ho."
)


def rozbor_zisteni(text: str, co="Príprava Home Assistanta ešte neprebehla.", rada="Spustite krok 04-ha.") -> list[Zistenie]:
    """Zistenia z výstupu programu; nečitateľný výstup je neúspech, nie prázdny zoznam."""
    try:
        zistenia = [Zistenie(z["ok"] is True, z["co"], z["rada"]) for z in json.loads(text)]
    except (ValueError, KeyError, TypeError):
        zistenia = []
    return zistenia or [Zistenie(False, co, rada)]


class HomeAssistant(Krok):
    id = "04-ha"
    nazov = "Nastavenie Home Assistanta"
    zavisi = ("03-trezor",)
    clovek = CLOVEK_TEXT

    def _adresa(self, k) -> str:
        ha = k.stroje.get("ha")
        adresa = ha.adresa() if ha is not None else None
        if not adresa:
            raise ChybaPrikazu("Stroj ha nemá adresu. Najprv dokončite krok 01-stroje.")
        return adresa

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        try:
            adresa = self._adresa(k)
        except ChybaPrikazu as e:
            return [Zistenie(False, str(e), "Spustite krok 01-stroje.")]
        return rozbor_zisteni(s.spusti([PROGRAM, "over", "--ha", adresa], cas=300, over=False, cita=True).text)

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        adresa = self._adresa(k)
        zoznam = rozbor_zoznam(s.spusti([SPUSTAC, "zoznam"], cita=True).text)
        if not zoznam.get("HA_TOKEN"):
            raise ChybaPrikazu("V trezore ešte nie je token Home Assistanta. " + CLOVEK_TEXT)
        nahrad_subor(s, PROGRAM_V_REPO, PROGRAM, 0o755)
        nahrad_subor(s, MAPA_V_REPO, MAPA_NA_STROJI, 0o644)
        if not zoznam.get(KLUC):
            s.spusti(["sh", "-c", NOVY_KLUC])
        s.spusti([SPUSTAC, "napln"])
        pasmo = getattr(k.profil, "casove_pasmo", None) or PREDLADANE_PASMO
        k.zapis("Pripravujem Home Assistant, sťahovanie doplnkov trvá niekoľko minút.")
        out = s.spusti([PROGRAM, "priprav", "--ha", adresa, "--pasmo", pasmo], cas=5400, over=False)
        zle = [z for z in rozbor_zisteni(out.text) if not z.ok]
        if zle:
            raise ChybaPrikazu(" ".join(f"{z.co} {z.rada}" for z in zle))


KROK = HomeAssistant()
