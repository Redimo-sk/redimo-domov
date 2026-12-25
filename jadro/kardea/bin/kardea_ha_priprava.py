#!/usr/bin/env python3
"""Príprava Home Assistanta: základné nastavenie, doplnky Mosquitto a SSH, integrácia MQTT.

  kardea_ha_priprava.py over --ha <adresa>                      nič nemení
  kardea_ha_priprava.py priprav --ha <adresa> [--pasmo PASMO]   doplní, čo chýba; dá sa opakovať

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = všetko v poriadku, 1 = niečo chýba,
3 = Home Assistant sa nedá použiť. Token ani heslo sa nikdy nevypíše.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ETC = Path("/etc/kardea")
MQTT_UCET = "kardea"
NAVOD_TOKEN = (
    "V prehliadači otvorte Home Assistant, vytvorte si účet správcu a v jeho profile (Zabezpečenie) dlhodobý "
    "prístupový token. V konzole stroja mozog zadajte domov-trezor vloz HA_TOKEN a vložte ho."
)


class ChybaHa(Exception):
    """Home Assistant príkaz odmietol alebo neodpovedal; text neobsahuje tajomstvo."""


class ChybaTokenu(ChybaHa):
    """Prihlásiť sa nedá, nový token vie vytvoriť len človek."""


class Ha:
    """Spojenie s Home Assistantom. Príkazy idú cez WebSocket, potvrdenie integrácie cez HTTP.

    Nový Home Assistant OS počúva na porte 80. Starý port 8123 len presmeruje do úvodného nastavenia.
    """

    def __init__(self, adresa: str, tajomstva: dict):
        self.adresa, self._tajomstva, self._ws, self._id = adresa, tajomstva, None, 0

    def bez_tajomstiev(self, text) -> str:
        text = str(text)
        for hodnota in self._tajomstva.values():
            text = text.replace(hodnota, "…")
        return text[:300]

    async def __aenter__(self):
        import websockets
        self._ws = await websockets.connect(f"ws://{self.adresa}/api/websocket", max_size=64 * 1024 * 1024)
        await self._prijmi(30)
        await self._ws.send(json.dumps({"type": "auth", "access_token": self._tajomstva["token"]}))
        if (await self._prijmi(30)).get("type") != "auth_ok":
            raise ChybaTokenu("Home Assistant odmietol prihlásenie, token neplatí")
        return self

    async def __aexit__(self, *chyba):
        await self._ws.close()

    async def _prijmi(self, cas):
        return json.loads(await asyncio.wait_for(self._ws.recv(), cas))

    async def zavolaj(self, typ: str, cas: int = 30, **polia):
        self._id += 1
        await self._ws.send(json.dumps({"id": self._id, "type": typ, **polia}))
        while True:
            odpoved = await self._prijmi(cas)
            if odpoved.get("id") == self._id:
                if not odpoved.get("success"):
                    raise ChybaHa(self.bez_tajomstiev((odpoved.get("error") or {}).get("message") or "bez dôvodu"))
                return odpoved.get("result")

    async def supervisor(self, cesta: str, metoda: str = "get", data: dict | None = None, cas: int = 60):
        """Volanie Supervisora; vráti priamo jeho údaje."""
        polia = {"data": data} if data is not None else {}
        return await self.zavolaj("supervisor/api", cas=cas + 30, endpoint=cesta, method=metoda, timeout=cas, **polia)

    def _posli(self, cesta: str, cas: int, data: dict | None = None) -> dict:
        ziadost = urllib.request.Request(
            f"http://{self.adresa}/api/config/{cesta}", json.dumps(data or {}).encode(),
            {"Authorization": "Bearer " + self._tajomstva["token"], "Content-Type": "application/json"})
        with urllib.request.urlopen(ziadost, timeout=cas) as odpoved:
            return json.load(odpoved)

    async def potvrd_integraciu(self, tok: str) -> bool:
        return (await asyncio.to_thread(self._posli, f"config_entries/flow/{tok}", 900)).get("type") == "create_entry"

    async def kontrola_nastavenia(self) -> dict:
        """{"result": "valid"|"invalid", "errors", "warnings"}. Chybu v balíku hlási Home Assistant len ako upozornenie
        a tie cez WebSocket nepovie."""
        return await asyncio.to_thread(self._posli, "core/check_config", 300)


CLOVEK = "clovek"


def zistenie(id_, ok, co, rada="", caka="") -> dict:
    """`caka=CLOVEK`: ďalej sa dá, až keď niečo urobí alebo povie človek. Krok inštalácie vtedy vráti kód 3, inak 1."""
    z = {"id": id_, "ok": bool(ok), "co": co, "rada": "" if ok else rada}
    return {**z, "caka": caka} if caka and not ok else z


# --- čo má doplnok mať nastavené; cudzie účty, kľúče a voľby ostávajú -----------------------

def volby_mosquitto(volby: dict, heslo: str) -> dict:
    ostatni = [u for u in volby.get("logins", []) if u.get("username") != MQTT_UCET]
    nas = {**next((u for u in volby.get("logins", []) if u.get("username") == MQTT_UCET), {}),
           "username": MQTT_UCET, "password": heslo}
    return {**volby, "logins": ostatni + [nas]}


def volby_ssh(volby: dict, kluc: str) -> dict:
    kluce = volby.get("authorized_keys", [])
    return {**volby, "authorized_keys": kluce if kluc in kluce else [*kluce, kluc]}


# --- jednotlivé časti ------------------------------------------------------------------------

async def nastavenie(ha: Ha, menit: bool, chcem: dict) -> dict:
    async def rozdiely():
        c = await ha.zavolaj("get_config")
        je = {**c, "unit_system": "metric" if (c.get("unit_system") or {}).get("temperature") == "°C" else "iné"}
        return {k: v for k, v in chcem.items() if je.get(k) != v}
    ine = await rozdiely()
    if ine and menit:
        await ha.zavolaj("config/core/update", **ine)
        ine = await rozdiely()
    return zistenie("nastavenie", not ine,
                    f"Home Assistant má jazyk, krajinu, menu, metrické jednotky a pásmo {chcem['time_zone']}." if not ine
                    else "V Home Assistante treba upraviť: " + ", ".join(sorted(ine)) + ".",
                    "Spustite krok 04-ha znova, hodnoty doplní.")


async def _doplnok_info(ha: Ha, slug: str) -> dict | None:
    try:
        info = await ha.supervisor(f"/addons/{slug}/info")
    except ChybaHa:
        return None
    return info if info and info.get("version") else None      # bez verzie je len v ponuke


PAUZY, STARTUJE = (15, 45), 600
ZATIAL_NIE = re.compile(r"another job|not ready", re.I)       # Supervisor má prácu alebo sa ešte len spúšťa


async def _viackrat(praca):
    """Sťahovanie a prvý štart doplnku občas skončia chybou, ktorá o chvíľu pominie. Človeka ani agenta s ňou netrápime.
    Po zapnutí počítača Supervisor ešte niekoľko minút odmieta všetko („is not ready“), naň sa počká dlhšie."""
    pauzy, odkedy = list(PAUZY), time.monotonic()
    while True:
        try:
            return await praca()
        except ChybaHa as e:
            if ZATIAL_NIE.search(str(e)) and time.monotonic() - odkedy < STARTUJE:
                await asyncio.sleep(PAUZY[0])
            elif pauzy:
                await asyncio.sleep(pauzy.pop(0))
            else:
                raise


async def doplnok(ha: Ha, menit: bool, slug: str, meno: str, volby, porty: dict) -> dict:
    async def nainstaluj():
        if (info := await _doplnok_info(ha, slug)) is None:     # po chybe už môže byť na mieste
            await ha.supervisor(f"/store/addons/{slug}/install", "post", cas=1800)
            info = await _doplnok_info(ha, slug)
        return info
    info = await _doplnok_info(ha, slug)
    if info is None and menit:
        info = await _viackrat(nainstaluj)
    if info is None:
        return zistenie(slug, False, f"Doplnok {meno} nie je nainštalovaný.",
                        "Zopakujte krok; keď to nepomôže, pozrite Nastavenia, Doplnky v Home Assistante.")

    def rozdiel(info):
        ma = {"options": volby(info.get("options") or {}), "network": {**(info.get("network") or {}), **porty},
              "boot": "auto"}
        return {k: v for k, v in ma.items() if (info.get(k) or {}) != v}
    zmena = rozdiel(info)
    if menit and zmena:
        await _viackrat(lambda: ha.supervisor(f"/addons/{slug}/options", "post", zmena))
    if menit and (zmena or info.get("state") != "started"):
        ako = "restart" if info.get("state") == "started" else "start"
        await _viackrat(lambda: ha.supervisor(f"/addons/{slug}/{ako}", "post", cas=300))
        for _ in range(30):
            info = await _doplnok_info(ha, slug) or info
            if info.get("state") == "started":
                break
            await asyncio.sleep(2)
        zmena = rozdiel(info)
    ok = not zmena and info.get("state") == "started"
    return zistenie(slug, ok, f"Doplnok {meno} beží a je nastavený." if ok
                    else f"Doplnok {meno} nie je pripravený (stav {info.get('state')}"
                         + (f", treba upraviť: {', '.join(sorted(zmena))}" if zmena else "") + ").",
                    f"Zopakujte krok; keď to nepomôže, pozrite záznam doplnku {meno} v Home Assistante.")


async def integracia(ha: Ha, menit: bool, domena: str, meno: str, hotovo) -> dict:
    """Potvrdí integrácie, ktoré Home Assistantu ponúkli naše doplnky. `hotovo` zistí, či je zapnutá práve tá naša."""
    ok = await hotovo()
    for _ in range(60 if menit and not ok else 0):             # ponuku vytvorí doplnok chvíľu po štarte
        for tok in await ha.zavolaj("config_entries/flow/progress"):
            if tok.get("handler") == domena and (tok.get("context") or {}).get("source") == "hassio":
                await ha.potvrd_integraciu(tok["flow_id"])
        ok = await hotovo()
        if ok:
            break
        await asyncio.sleep(2)
    return zistenie(domena, ok, f"Integrácia {meno} je zapnutá." if ok else f"Integrácia {meno} nie je zapnutá.",
                    "Zopakujte krok; alebo ju potvrďte v Home Assistante: Nastavenia, Zariadenia a služby.")


async def mqtt(ha: Ha, menit: bool, heslo: str) -> list:
    """Broker a integrácia MQTT. Home Assistant dovolí len jednu (single_config_entry). Tú, ktorú si domácnosť pridala
    sama, krok nechá a druhý broker k nej neinštaluje."""
    async def zaznamy():
        return await ha.zavolaj("config_entries/get", domain="mqtt")

    async def hotovo():
        return any(z.get("state") == "loaded" for z in await zaznamy())
    if any(z.get("source") != "hassio" for z in await zaznamy()):
        ok = await hotovo()
        return [zistenie("mqtt", ok, "MQTT je zapnuté s vlastným brokerom domácnosti, nechávam ho." if ok
                         else "Vlastný MQTT broker domácnosti nie je pripojený.",
                         "Skontrolujte ho v Home Assistante: Nastavenia, Zariadenia a služby, MQTT.")]
    return [await doplnok(ha, menit, "core_mosquitto", "Mosquitto broker", lambda v: volby_mosquitto(v, heslo), {}),
            await integracia(ha, menit, "mqtt", "MQTT", hotovo)]


def spusti(*prikaz, cas=60):
    try:
        v = subprocess.run(prikaz, stdin=subprocess.DEVNULL, capture_output=True, timeout=cas)
        return v.returncode, v.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""


def verejny_kluc() -> str:
    return spusti("ssh-keygen", "-y", "-f", str(ETC / "ha_ssh"))[1].strip()


def ssh(adresa: str, menit: bool) -> dict:
    """Odtlačok servera sa uloží pri prvej inštalácii v domácej sieti, potom musí sedieť."""
    zname = ETC / "ha_known_hosts"
    for _ in range(40 if menit and not zname.exists() else 0):      # doplnok beží, ale server v ňom ešte štartuje
        odtlacok = spusti("ssh-keyscan", "-T", "10", "-t", "ed25519", adresa)[1]
        if odtlacok.strip():
            zname.write_text(odtlacok, encoding="utf-8")
            break
        time.sleep(3)
    kod, _ = spusti("ssh", "-i", str(ETC / "ha_ssh"), "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                    "-o", "ConnectTimeout=15", "-o", f"UserKnownHostsFile={zname}", f"root@{adresa}", "ha core info")
    return zistenie("ssh", kod == 0, "Mozog spravuje Home Assistant cez SSH." if kod == 0
                    else f"Mozog sa cez SSH na Home Assistant nedostane (kód {kod}).",
                    f"Spustite krok 04-ha znova. Ak ste Home Assistant preinštalovali, zmažte {zname} a zopakujte krok.")


async def priprava(adresa: str, menit: bool, chcem: dict, spojenie=Ha) -> tuple[int, list]:
    tajomstva = {}
    for meno, subor in (("token", "ha_token"), ("mqtt", "mqtt_pass")):
        try:
            tajomstva[meno] = (ETC / subor).read_text(encoding="utf-8").strip()
        except OSError:
            tajomstva[meno] = ""
        if not tajomstva[meno]:
            token = meno == "token"
            return 3, [zistenie(meno, False, f"V trezore chýba {'HA_TOKEN' if token else 'heslo pre MQTT'}.",
                                NAVOD_TOKEN if token else "Spustite krok 03-trezor.", CLOVEK if token else "")]
    kluc = verejny_kluc()
    if not kluc:
        return 1, [zistenie("ssh", False, "Mozog nemá SSH kľúč pre Home Assistant.", "Spustite krok 04-ha.")]
    try:
        async with spojenie(adresa, tajomstva) as ha:
            if not (await ha.zavolaj("auth/current_user") or {}).get("is_admin"):
                return 3, [zistenie("ucet", False, "Token nepatrí správcovi Home Assistanta.", NAVOD_TOKEN, CLOVEK)]
            z = [await nastavenie(ha, menit, chcem),
                 *await mqtt(ha, menit, tajomstva["mqtt"]),
                 await doplnok(ha, menit, "core_ssh", "Terminal & SSH", lambda v: volby_ssh(v, kluc), {"22/tcp": 22})]
    except ChybaTokenu as e:
        return 3, [zistenie("spojenie", False, f"{e}.", NAVOD_TOKEN, CLOVEK)]
    except ChybaHa as e:
        return 3, [zistenie("spojenie", False, f"Home Assistant príkaz neprijal: {e}.", "Zopakujte krok 04-ha.")]
    except Exception as e:                    # sieť alebo výpadok; do výpisu ide len druh chyby
        return 3, [zistenie("spojenie", False, f"Home Assistant na {adresa} neodpovedá ({type(e).__name__}).",
                            "Skontrolujte, či stroj ha beží. Prvý štart trvá aj desať minút.")]
    z.append(await asyncio.to_thread(ssh, adresa, menit))
    return (0 if all(x["ok"] for x in z) else 1), z


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="kardea_ha_priprava.py", description="Príprava Home Assistanta.")
    p.add_argument("prikaz", choices=("over", "priprav"))
    p.add_argument("--ha", required=True, help="adresa Home Assistanta")
    p.add_argument("--pasmo", default="Europe/Bratislava")
    a = p.parse_args(argv)
    chcem = {"language": "sk", "country": "SK", "currency": "EUR", "unit_system": "metric", "time_zone": a.pasmo}
    kod, zistenia = asyncio.run(priprava(a.ha, a.prikaz == "priprav", chcem))
    print(json.dumps(zistenia, ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main())
