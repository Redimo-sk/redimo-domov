"""Krok 04-ha: nastavenie Home Assistanta, doplnky Mosquitto a SSH, integrácia MQTT.

Pracuje program na stroji mozog, lebo tam je v trezore token človeka. Token ani SSH kľúč
neopustia stroj mozog a krok ich nikdy nečíta.
"""
from __future__ import annotations

import json

from rd.kroky import CLOVEK, Krok, Zistenie, kod
from rd.kroky.k02_mozog import PREDLADANE_PASMO, REPO
from rd.kroky.k03_trezor import SPUSTAC, nahrad_subor, nasad_mapu, rozbor_zoznam
from rd.stroj import ChybaPrikazu, Nasucho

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


def rozbor_zisteni(text: str, co="Príprava Home Assistanta ešte neprebehla.", rada="Spustite krok 04-ha.", *,
                   oznac=None) -> list[Zistenie]:
    """Zistenia z výstupu programu; nečitateľný výstup je neúspech, nie prázdny zoznam."""
    try:
        polia = json.loads(text)
        zistenia = [Zistenie(z["ok"] is True, z["co"], z["rada"], z.get("caka") or "") for z in polia]
    except (ValueError, KeyError, TypeError):
        zistenia = []
    if oznac is not None:
        # Presne jedno označenie ku každému výsledku. Pri chybe ani časť pôvodného zoznamu.
        if zistenia:
            for z in polia:
                oznac(z.get("id") if isinstance(z.get("id"), str) else "")
        else:
            oznac(None)
    return zistenia or [Zistenie(False, co, rada)]


def nastav(s, prikaz: list, cas: int, co: str, rada: str) -> list[Zistenie]:
    """Spustí program, ktorý niečo nastaví, a vráti, čo sa nepodarilo. Pri skúške nasucho sa program len zaznamená a mlčí."""
    text = s.spusti(prikaz, cas=cas, over=False).text
    return [] if isinstance(s, Nasucho) else [z for z in rozbor_zisteni(text, co, rada) if not z.ok]


def over_nastavenie(zle: list) -> None:
    """Neúspech programu je chyba kroku. Keď program čaká už len na človeka, chyba to nie je, povie to kontrola po kroku."""
    if zle and kod(zle) != 3:
        chyba = ChybaPrikazu(" ".join(f"{z.co} {z.rada}" for z in zle))
        chyba.zistenia = zle                      # rd/navrhy.py z nich vyberie, čo spôsobil návrh agenta
        raise chyba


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
        out = s.spusti([SPUSTAC, "zoznam"], over=False, cita=True)
        if out.kod == 0 and not rozbor_zoznam(out.text).get("HA_TOKEN"):
            return [Zistenie(False, "V trezore ešte nie je token Home Assistanta.",
                             f"{CLOVEK_TEXT} Home Assistant je na http://{adresa}.", CLOVEK)]
        return rozbor_zisteni(s.spusti([PROGRAM, "over", "--ha", adresa], cas=300, over=False, cita=True).text)

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        adresa = self._adresa(k)
        zoznam = rozbor_zoznam(s.spusti([SPUSTAC, "zoznam"], cita=True).text)
        if not zoznam.get("HA_TOKEN"):
            return                                  # čo má urobiť človek, povie kontrola hneď po kroku
        nahrad_subor(s, PROGRAM_V_REPO, PROGRAM, 0o755)
        nasad_mapu(s)
        if not zoznam.get(KLUC):
            s.spusti(["sh", "-c", NOVY_KLUC])
        s.spusti([SPUSTAC, "napln"])
        pasmo = getattr(k.profil, "casove_pasmo", None) or PREDLADANE_PASMO
        k.zapis("Pripravujem Home Assistant, sťahovanie doplnkov trvá niekoľko minút.")
        over_nastavenie(nastav(s, [PROGRAM, "priprav", "--ha", adresa, "--pasmo", pasmo], 5400,
                               "Príprava Home Assistanta sa nedokončila.", "Zopakujte krok 04-ha."))


KROK = HomeAssistant()
