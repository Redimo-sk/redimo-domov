"""Krok 17-sluzby: rozhranie pre služby v domácej sieti (docs/SLUZBY.md).

Na stroj mozog nahrá program a založí mu používateľa. Žiadnu službu nepripája a nič nespúšťa: to urobí až človek príkazom
`bin/domov sluzba pridaj <adresa>` a správca to potvrdí v telefóne. Výpadok pripojenej služby dom nezastaví, kontrola ho len pripomenie.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from rd import sluzby as S
from rd.kroky import Krok, Zistenie, pozri_zaznam
from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import nahrad_subor
from rd.stroj import ChybaPrikazu

INTEGRACIA = "jadro/homeassistant/custom_components/redimo_domov"
# Strom na stroji je rovnaký ako v repozitári, programy sa podľa neho nájdu navzájom.
PROGRAMY = (*(f"jadro/kardea/bin/kardea_{m}.py" for m in ("sluzby", "app_cert", "app_ha", "app_mdns", "domacnost")),
            f"{INTEGRACIA}/sluzba_popis.py", f"{INTEGRACIA}/triedenie.py")
MAX_VEK_STAVU = 5 * 60
RADA = "Spustite krok 17-sluzby."


def _vek(stav: dict) -> float:
    try:
        return time.time() - datetime.strptime(stav["tep"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (KeyError, TypeError, ValueError):
        return float("inf")


class PripojeneSluzby(Krok):
    id = "17-sluzby"
    nazov = "Rozhranie pre služby v domácej sieti"
    zavisi = ("08-hlas",)                       # entity a povely služieb sú v integrácii, ktorú nasadil on

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        if not S.je(s, "test", "-f", S.PROGRAM) or not S.je(s, "id", S.POUZIVATEL):
            return [Zistenie(False, "Rozhranie pre pripojené služby ešte nie je pripravené.", RADA)]
        try:
            sluzby = S.zoznam(s)
        except ChybaPrikazu as e:
            return [Zistenie(False, "Zoznam pripojených služieb sa nedá prečítať.", str(e))]
        if not sluzby:
            return [Zistenie(True, "Rozhranie pre služby je pripravené, žiadna služba pripojená nie je.")]
        if s.spusti(["systemctl", "is-active", S.SLUZBA], over=False, cita=True).text.strip() != "active":
            return [Zistenie(False, "Spojenie s pripojenými službami nebeží.", f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', S.SLUZBA)}.")]
        stav = S._stav(s)
        if _vek(stav) > MAX_VEK_STAVU:
            return [Zistenie(False, "Spojenie s pripojenými službami dlho o sebe nedalo vedieť.",
                             f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', S.SLUZBA)}.")]
        if stav.get("ha") is not True:
            return [Zistenie(False, "Pripojené služby nemajú spojenie s Home Assistantom.",
                             "Skontrolujte, či stroj ha beží, a spustite kroky 08-hlas a 17-sluzby.")]
        return [Zistenie(True, f"Rozhranie pre služby beží, pripojených služieb: {len(sluzby)}."), *self._vypadky(sluzby, stav)]

    @staticmethod
    def _vypadky(sluzby: list, stav: dict) -> list[Zistenie]:
        """Dom beží aj bez služby, preto je to v poriadku a len sa to pripomína."""
        zive, von = stav.get("sluzby") or {}, []
        for z in sluzby:
            x = zive.get(z["meno"]) or {}
            if not x.get("spojena"):
                dovod = S.DOVODY.get(x.get("dovod"), "ešte sa neozvala")
                von.append(Zistenie(True, f"Služba {z['popis']['nazov']}: {dovod}.", priznaj=True))
        return von

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        if not S.je(s, "id", S.POUZIVATEL):             # skupina kardea číta profil domácnosti
            s.spusti(["useradd", "--system", "--user-group", "--no-create-home", "--shell", "/usr/sbin/nologin", "--groups", "kardea",
                      S.POUZIVATEL])
        s.spusti(["install", "-d", "-m", "755", S.ZAKLAD, *sorted({f"{S.ZAKLAD}/{p}".rpartition("/")[0] for p in PROGRAMY})])
        zmena = any([nahrad_subor(s, REPO / p, f"{S.ZAKLAD}/{p}", 0o644) for p in PROGRAMY])
        if nahrad_subor(s, REPO / "instalacia" / "mozog" / "systemd" / S.SLUZBA, f"/etc/systemd/system/{S.SLUZBA}", 0o644):
            s.spusti(["systemctl", "daemon-reload"])
            zmena = True
        if not S.zoznam(s):
            return
        if s.spusti(["systemctl", "is-enabled", S.SLUZBA], over=False, cita=True).text.strip() != "enabled":
            s.spusti(["systemctl", "enable", S.SLUZBA])
        # Token Home Assistanta číta služba len pri štarte. Keď spojenie nemá, môže mať starý.
        bezi = s.spusti(["systemctl", "is-active", S.SLUZBA], over=False, cita=True).text.strip() == "active"
        if zmena or not bezi or S._stav(s).get("ha") is not True:
            s.spusti(["systemctl", "restart", S.SLUZBA])


KROK = PripojeneSluzby()
