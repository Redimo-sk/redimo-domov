"""Skúšobňa cudzích riešení z pohľadu počítača domácnosti: príprava v kroku 10-agenti, bin/domov skusobna a beh z časovača.

Cudzí kód pustí jedine kardea_skusobna.py na stroji agenti, oddelený od všetkého a len keď smie. Čo sa doma deje, ten stroj
nevie a vedieť nemá, povie mu to tento počítač: kým je doma pokoj, stále mu obnovuje krátke povolenie, a keď sa pokoj skončí,
zmaže ho. Keby tento počítač spadol, povolenie vyprší a skúška sa zastaví sama.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import threading

from rd import aktualizacia as A
from rd.kroky import Zistenie
from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import nahrad_subor
from rd.stroj import ChybaPrikazu

# --- stroj agenti
KAM, PRIECINOK = "/opt/redimo-skusobna", "/var/lib/kardea-skusobna"          # oboje vidí len správca stroja
PROGRAMY = tuple(f"jadro/{p}" for p in ("kardea/bin/kardea_skusobna.py", "kardea/bin/kardea_skusobna_vnutri.py",
                                        "kardea/bin/kardea_kanal_protokol.py", "siet/ponuka.py", "siet/zapis.py"))
PROGRAM = ["python3", "-I", f"{KAM}/{PROGRAMY[0]}"]
ZNACKA = f"{KAM}/vydanie.sha256"                                             # píše sa posledná, prerušená príprava sa zopakuje
ZAPNUTA, POVOLENIE, KARANTENA = (f"{PRIECINOK}/{x}" for x in ("zapnuta", "povolenie", "karantena.git"))
KNIZNICE = "/usr/local/lib/redimo-skusobna"                                  # z disku stroja vidí skúška len /usr
ZAMOK, ZAMOK_V_REPO = f"{KNIZNICE}/skusobna.lock", REPO / "instalacia" / "agenti" / "skusobna.lock"
# --- počítač domácnosti
SLUZBA, CASOVAC = "redimo-domov-skusobna.service", "redimo-domov-skusobna.timer"
JEDNOTKY = {f"/etc/systemd/system/{j}": REPO / "instalacia" / "hostitel" / "systemd" / j for j in (SLUZBA, CASOVAC)}

STRAZ = 20                      # sekúnd stráži pokoj jeden beh programu; povolenie platí trikrát dlhšie
PREKAZKY = {**A.PREKAZKY, "noc": "doma má byť ticho", "budik": "zvoní budík", "aktualizacia": "beží aktualizácia"}
RADA = "Spustite krok 10-agenti."
AKO_ZAPNUT = "Zapnúť ju smie len človek vo svojom termináli: bin/domov skusobna zapni"
NEPRIPRAVENA = ("Skúšobňa je na stroji agenti a jeho pracovisko ešte nie je pripravené. Zapnite ho: bin/domov modul zapni "
                "agenti, potom bin/domov sprav 09-moduly a bin/domov sprav 10-agenti.")


def text(minut: int) -> str:
    """Čo si človek prečíta skôr, než ju zapne."""
    kwh = 20 * minut * 30 / 60 / 1000            # odhad: jedno zaťažené jadro pridá k spotrebe počítača asi 20 W
    mesacne = f"{kwh:.1f} kWh za mesiac".replace(".", ",")
    return f"""Skúšobňa cudzích riešení

Čo robí
- Domácnosti si medzi sebou ponúkajú riešenia. Skôr než sa niektoré dostane k ostatným, musí ho niekto vyskúšať.
- Keď taká skúška pripadne vášmu domu, skúšobňa pustí testy cudzieho riešenia a odpovie len číslami, koľko ich prešlo a koľko nie.
- Do vášho domu sa tým nič nenainštaluje a nič sa v ňom nezmení. Kým na skúšku nič nepríde, nerobí nič.

Prečo je to bezpečné
- Cudzí program beží zatvorený na stroji agenti. Nevidí internet, domácu sieť, váš dom, súbory ani heslá a nemá žiadne práva.
- Má strop pamäte, miesta aj času. Po skúške nič z neho nebeží a čo si vytvoril, sa hneď zmaže.
- Úplnú istotu nedá žiadna ochrana. Preto je skúšobňa vypnutá, kým ju sami nezapnete.

Čo to stojí
- Výkon: najviac {minut} minút denne jedno jadro procesora a 1 GB pamäte stroja agenti.
- Elektrina: aj keby skúšala celý ten čas, odhadom okolo {mesacne}. Pri 20 centoch za kWh je to asi {kwh * 20:.0f} centov.
- Neskúša v noci ani v tichom režime, keď zvoní budík, keď sa niekto rozpráva s hlasovou jednotkou, ani počas aktualizácie.

Vypnete ju kedykoľvek príkazom bin/domov skusobna vypni. Platí to hneď, aj uprostred skúšky."""


def _je(s, cesta: str) -> bool:
    return s.spusti(["test", "-e", cesta], over=False, cita=True).kod == 0


def _program(a, *prikaz, cas: int = 180) -> dict:
    out = a.spusti([*PROGRAM, *prikaz], cas=cas, over=False)
    try:
        return json.loads(out.text)
    except ValueError:
        raise ChybaPrikazu(f"Skúšobňa na stroji agenti neodpovedala. {out.chyba.strip()[-300:]} Spustite bin/domov over "
                           "10-agenti.") from None


def _casovac_bezi(h) -> bool:
    return all(h.spusti(["systemctl", f"is-{x}", CASOVAC], over=False, cita=True).text.strip() == x
               for x in ("enabled", "active"))


def _sedi(s, cesta: str, obsah: bytes) -> bool:
    try:
        return s is not None and s.citaj(cesta) == obsah
    except (OSError, ChybaPrikazu):              # v kontajneri zlyhá `cat`, lokálne otvorenie súboru
        return False


def _odtlacok() -> bytes:
    return hashlib.sha256(b"".join(c.read_bytes() for c in (*(REPO / p for p in PROGRAMY), ZAMOK_V_REPO))).hexdigest().encode()


def pripravena(h, a) -> bool:
    return all(_sedi(h, j, zdroj.read_bytes()) for j, zdroj in JEDNOTKY.items()) and _sedi(a, ZNACKA, _odtlacok())


# --- krok 10-agenti -------------------------------------------------------------------------------------------------


def nainstaluj(h, a) -> None:
    """Programy, knižnice a časovač. Prvý raz je skúšobňa vždy vypnutá, čo si potom človek zvolí, to pri opakovaní ostane."""
    a.spusti(["install", "-d", "-m", "700", KAM, PRIECINOK])
    a.spusti(["install", "-d", "-m", "755", *sorted({f"{KAM}/{p}".rpartition("/")[0] for p in PROGRAMY})])
    for p in PROGRAMY:
        nahrad_subor(a, REPO / p, f"{KAM}/{p}", 0o644)
    if not all(_je(h, j) for j in JEDNOTKY) and _je(a, ZAPNUTA):
        a.spusti([*PROGRAM, "vypni"], cas=180)                   # zapnutá zo zálohy alebo spred vypnutia modulu
    zmena = [nahrad_subor(h, zdroj, j, 0o644) for j, zdroj in JEDNOTKY.items()]
    if any(zmena):
        h.spusti(["systemctl", "daemon-reload"])
    if _je(a, ZAPNUTA):
        if any(zmena) or not _casovac_bezi(h):
            h.spusti(["systemctl", "enable", CASOVAC])
            h.spusti(["systemctl", "restart", CASOVAC])
    elif _casovac_bezi(h):
        h.spusti(["systemctl", "disable", "--now", CASOVAC])
    _kniznice(a)
    if not _sedi(a, ZNACKA, _odtlacok()):
        a.zapis(ZNACKA, _odtlacok())


def _kniznice(a) -> None:
    """Čo Debian nemá, v presných verziách: v dome s inými by tá istá skúška mohla dopadnúť inak."""
    novy = ZAMOK_V_REPO.read_bytes()
    if _sedi(a, ZAMOK, novy):
        return
    a.spusti(["python3", "-m", "venv", "--clear", "--system-site-packages", KNIZNICE], cas=300)
    a.zapis(f"{ZAMOK}.novy", novy, prava=0o644)
    a.spusti([f"{KNIZNICE}/bin/pip", "install", "--no-deps", "--require-hashes", "-r", f"{ZAMOK}.novy"], cas=900)
    a.spusti(["chmod", "-R", "go+rX", KNIZNICE])                 # číta ich skúška, používateľ bez práv
    a.spusti(["sync"])                                           # značka nesmie prežiť výpadok prúdu, ktorý knižnice neprežili
    a.spusti(["mv", f"{ZAMOK}.novy", ZAMOK])                     # až po úspechu, inak by sa inštalácia nezopakovala


def ostala(h) -> bool:
    return any(_je(h, j) for j in JEDNOTKY)


def odstran(h, a) -> str:
    """Bez modulu agenti nemá čo bežať ani čo zapínať. Kde skúšobňa nebola, sa nemení nič. Vráti, čo sa nedá overiť."""
    if not ostala(h):
        return ""
    chyba = _zastav(h, a)
    h.spusti(["rm", "-f", *JEDNOTKY])
    h.spusti(["systemctl", "daemon-reload"])
    return chyba


def zistenia(h, a, chybaju_baliky: list) -> list[Zistenie]:
    if chybaju_baliky or not pripravena(h, a):
        return [Zistenie(False, "Skúšobňa cudzích riešení ešte nie je pripravená.", RADA)]
    zapnuta, bezi = _je(a, ZAPNUTA), _casovac_bezi(h)
    veta = f"Skúšobňa cudzích riešení je {'zapnutá' if zapnuta else 'vypnutá'}"
    if zapnuta is not bezi:
        return [Zistenie(False, f"{veta}, ale jej časovač {'beží' if bezi else 'nebeží'}.", RADA)]
    return [Zistenie(True, f"{veta}.")]


# --- bin/domov skusobna ---------------------------------------------------------------------------------------------


def zapni(k, potvrd, *, zamok=contextlib.nullcontext) -> tuple[int, list]:
    """`potvrd(text)` ukáže človeku, čo zapína, a vráti, či s tým súhlasí."""
    h, a = k.stroje["hostitel"], k.stroje.get("agenti")
    if not pripravena(h, a):
        return 1, [NEPRIPRAVENA]
    s = _program(a, "stav")
    if not s["zapnuta"] and not potvrd(text(s["strop"] // 60)):
        return 1, ["Nič sa nezmenilo, skúšobňa ostáva vypnutá."]
    with zamok():
        if not pripravena(h, a):
            return 1, [NEPRIPRAVENA]
        teraz = _program(a, "stav")
        if any(teraz[x] != s[x] for x in ("zapnuta", "strop")):
            return 3, ["Nastavenie skúšobne sa zmenilo. Pozrite bin/domov skusobna stav a skúste to znova."]
        _program(a, "zapni")
        h.spusti(["systemctl", "enable", "--now", CASOVAC])
    return 0, ["Skúšobňa je zapnutá. Keď na skúšku niečo príde, vyskúša to sama.",
               "Čo robí, ukáže bin/domov skusobna stav. Vypnete ju príkazom bin/domov skusobna vypni."]


def _zastav(h, a) -> str:
    """Vráti, čo sa nedá overiť. Aj bez stroja agenti platí, že novú skúšku nikto nespustí a starej povolenie vyprší."""
    chyba = "" if a is not None else "Stroj agenti nie je zapojený."
    try:
        if a is not None:
            a.spusti([*PROGRAM, "vypni"], cas=180)
    except ChybaPrikazu as e:
        chyba = str(e)
    for prikaz in (["disable", "--now", CASOVAC], ["stop", SLUZBA]):
        h.spusti(["systemctl", *prikaz], over=False)
    return chyba and f"Nová skúška sa už nespustí. Či stojí aj tá, ktorá bežala, sa nedá overiť. {chyba}"


def vypni(k) -> tuple[int, list]:
    h, a = k.stroje["hostitel"], k.stroje.get("agenti")
    if ostala(h) and (chyba := _zastav(h, a)):
        return 1, [chyba, "Keď bude stroj agenti v poriadku, zopakujte bin/domov skusobna vypni."]
    return 0, ["Skúšobňa je vypnutá. Nič cudzie nebeží a nič po skúškach neostalo."]


def stav(k) -> tuple[int, list]:
    h, a = k.stroje["hostitel"], k.stroje.get("agenti")
    if not pripravena(h, a):
        return 0, ["Skúšobňa cudzích riešení nič neskúša.", NEPRIPRAVENA]
    s = _program(a, "stav")
    if not s["zapnuta"]:
        return 0, [f"Skúšobňa cudzích riešení je vypnutá. {AKO_ZAPNUT}"]
    return 0, [f"Skúšobňa cudzích riešení je zapnutá. Dnes skúšala {-(-s['dnes'] // 60)} z najviac {s['strop'] // 60} minút.",
               f"{'Práve skúša. ' if s['bezi'] else ''}Na skúšku čaká: {len(s['caka'])}.",
               "Vypnete ju príkazom bin/domov skusobna vypni."]


# --- beh z časovača -------------------------------------------------------------------------------------------------


def _preco_nie(k, kym: int = 0) -> set:
    """Čo skúške bráni, prázdna množina nič. S `kym` toľko sekúnd čaká a ozve sa hneď, ako sa pokoj naruší."""
    try:
        with A.jediny_beh():
            pass
    except A.PraveBezi:
        return {"aktualizacia"}
    out = A._program(k, A.POKOJ, "--prisne", "--kym", str(kym))
    try:
        dovody = set(json.loads(out.text)["dovody"])
        return dovody if out.kod == (1 if dovody else 0) else {"nezname"}
    except (AttributeError, ValueError, KeyError, TypeError):
        return {"nezname"}


def _straz(k, a, koniec) -> None:
    """Kým je pokoj, obnovuje povolenie. Keby spadla, povolenie vyprší, takže skúška bez nej nepokračuje."""
    while not _preco_nie(k, STRAZ) and not koniec.is_set():
        a.spusti(["touch", POVOLENIE])
    a.spusti(["rm", "-f", POVOLENIE])


def samo(k) -> tuple[int, list]:
    """Najviac jedna ponuka za beh, a len kým je doma pokoj."""
    h, a = k.stroje["hostitel"], k.stroje.get("agenti")
    if not pripravena(h, a):
        return 0, [NEPRIPRAVENA]
    s = _program(a, "stav")
    for stoji, veta in ((not s["zapnuta"], "Skúšobňa je vypnutá."), (s["bezi"], "Skúška už beží."),
                        (not s["caka"], "Na skúšku nič nečaká."), (not s["ma_cas"], "Dnešný čas na skúšanie sa minul.")):
        if stoji:
            return 0, [veta]
    if preco := _preco_nie(k):
        return 0, [f"Skúška počká: {', '.join(PREKAZKY.get(p, p) for p in sorted(preco))}."]
    a.spusti(["touch", POVOLENIE])
    koniec = threading.Event()
    straz = threading.Thread(target=_straz, args=(k, a, koniec))
    straz.start()
    try:
        v = _program(a, "spusti", KARANTENA, s["caka"][0], cas=3000)
    finally:
        koniec.set()
        straz.join()
    return 0, [f"Ponuka {v['ponuka'][:12]}: {v['vysledok']} {v['dovod']}".rstrip() + f", testov {v['testov']}."]
