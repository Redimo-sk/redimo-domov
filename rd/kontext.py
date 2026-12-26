"""Načítanie kontextu inštalácie: nastavenie, zostava a už pripojené stroje.

`nacitaj` prečíta voliteľné súbory instalacia.json a stroje.json, doplní
predvolené hodnoty, overí ich a vráti hotový Kontext pre kroky inštalácie.
"""
from __future__ import annotations

import json
import re

from rd.kroky import Kontext
from rd.stroj import ChybaPrikazu, Kontajner, Lokalny, Stroj

NASTAVENIE_SUBOR = "/etc/redimo-domov/instalacia.json"
STROJE_SUBOR = "/var/lib/redimo-domov/stroje.json"

# Zostavy: pamäť MB, jadrá, disk GB pre každý stroj.
ZOSTAVY = {
    "najmensia": {
        "ha": {"pamat": 4096, "jadra": 2, "disk": 32},
        "mozog": {"pamat": 5120, "jadra": 4, "disk": 40},
        "agenti": {"pamat": 4096, "jadra": 4, "disk": 40},
    },
    "odporucana": {
        "ha": {"pamat": 6144, "jadra": 4, "disk": 64},
        "mozog": {"pamat": 8192, "jadra": 4, "disk": 100},
        "agenti": {"pamat": 8192, "jadra": 4, "disk": 100},
    },
}
ZOSTAVY_MENA = ("najmensia", "odporucana")
STROJE = ("ha", "mozog", "agenti")
PRIPUSTNE_DRUHY = {"ha": "vm", "mozog": "ct", "agenti": "ct"}
HA_PORT = 80                        # Home Assistant OS; na 8123 je do úvodného nastavenia len presmerovanie
PAMAT_HRANICA_GB = 30               # pod touto hranicou sa zvolí najmenšia zostava
DOVOLENE_KLUCE = {"zostava", "ulozisko", "most", "siet", "stroje", "zalohy"}
DOVOLENE_KLUCE_STROJA = {"pamat", "jadra", "disk"}
DOVOLENE_KLUCE_SIETE = {"rezim", "brana", "dns", "maska", "adresy"}
CAS_ZALOHY = "03:30"
DRZ_ZALOHY = {"denne": 7, "tyzdenne": 4, "mesacne": 3}


class ChybaNastavenia(Exception):
    """Neplatné nastavenie inštalácie; správa hovorí, čo opraviť."""


def _citaj_json(cesta: str):
    """Prečíta JSON súbor; chýbajúci súbor znamená prázdny slovník."""
    try:
        with open(cesta, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise ChybaNastavenia(
            f"Súbor {cesta} nie je čitateľný JSON ({e}). Opravte ho alebo odstráňte."
        ) from None


def pamat_hostitela_gb(stroj: Stroj) -> float:
    """Operačná pamäť hostiteľa v GB z /proc/meminfo (0, ak sa nedá zistiť)."""
    try:
        text = stroj.citaj("/proc/meminfo").decode("utf-8", "surrogateescape")
    except OSError:
        return 0.0
    for riadok in text.splitlines():
        if riadok.startswith("MemTotal:"):
            try:
                return int(riadok.split()[1]) / 1024 / 1024
            except (IndexError, ValueError):
                return 0.0
    return 0.0


def rozbor_pvesm_aktivne(text: str) -> dict:
    """Slovník názov úložiska -> voľné KiB pre aktívne riadky `pvesm status`."""
    vysledok = {}
    for riadok in text.splitlines():
        casti = riadok.split()
        if len(casti) >= 6 and casti[0] != "Name" and casti[2] == "active":
            try:
                vysledok[casti[0]] = int(casti[5])
            except ValueError:
                continue
    return vysledok


def vyber_ulozisko(zoznam_images: dict, zoznam_rootdir: dict) -> str | None:
    """Úložisko aktívne v oboch zoznamoch s najväčším voľným miestom, alebo None."""
    spolocne = set(zoznam_images) & set(zoznam_rootdir)
    if not spolocne:
        return None
    return max(spolocne, key=lambda meno: (min(zoznam_images[meno], zoznam_rootdir[meno]), meno))


def ulozisko_strojov(hostitel: Stroj, nastavene: str | None) -> tuple[str | None, int | None]:
    """Aj ručne zvolené úložisko musí byť aktívne a prijímať oba druhy diskov."""
    def aktivne(obsah):
        return rozbor_pvesm_aktivne(hostitel.spusti(["pvesm", "status", "--content", obsah], cita=True).text)

    images, rootdir = aktivne("images"), aktivne("rootdir")
    meno = nastavene or vyber_ulozisko(images, rootdir)
    return meno, min(images[meno], rootdir[meno]) if meno in images and meno in rootdir else None


def miesto_strojov_kib(stroje: dict, mena) -> int:
    return sum(stroje[meno]["disk"] for meno in mena) * 1024 ** 2


def _mensia_zostava(hostitel, ulozisko, stroje, pripojene, zostava) -> str:
    """Po prvom zápise čísla sa voľba už nemení ani pri pokračovaní po výpadku."""
    ha = pripojene.get("ha")
    if isinstance(ha, dict) and ha.get("mensia_zostava") is True:
        return "Pri inštalácii sa pre miesto na disku zvolila najmenšia zostava."
    chybaju = [m for m in STROJE if pripojene.get(m) is None]
    if zostava != "odporucana" or not chybaju:
        return ""
    try:
        meno, volne = ulozisko_strojov(hostitel, ulozisko)
    except ChybaPrikazu:
        return ""                            # nedostupné úložisko zastaví krok 00
    treba = miesto_strojov_kib(stroje, chybaju)
    if volne is None or volne >= treba:
        return ""
    return (f"Zvolila sa najmenšia zostava. Odporúčaná potrebuje na úložisku {meno} ešte {treba // 1024**2} GiB, "
            f"voľných je {volne // 1024**2} GiB.")


def rozbor_adresy_siete(text: str) -> str | None:
    """Prvá IPv4 adresa mimo 127/172.30/172.17 z výstupu `qm guest cmd <id> network-get-interfaces`."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    for rozhranie in data:
        if not isinstance(rozhranie, dict):
            continue
        for ip in rozhranie.get("ip-addresses", []):
            if not isinstance(ip, dict):
                continue
            adresa = ip.get("ip-address", "")
            if ip.get("ip-address-type", "ipv4") != "ipv4":
                continue
            if adresa.startswith(("127.", "169.254.", "172.30.", "172.17.")):
                continue
            return adresa
    return None


def rozbor_stav_qm(text: str) -> bool:
    """True, ak výstup `qm status <id>` hlási status: running."""
    for riadok in text.splitlines():
        casti = riadok.split(":", 1)
        if len(casti) == 2 and casti[0].strip() == "status":
            return casti[1].strip() == "running"
    return False


class VirtualnyStroj(Stroj):
    """Stroj s Home Assistant OS. Príkazy v ňom sa nespúšťajú, ovláda sa cez svoje rozhranie."""

    def __init__(self, hostitel: Stroj, id: int):
        self.hostitel = hostitel
        self.id = int(id)
        self.meno = f"vm:{self.id}"

    def adresa(self) -> str | None:
        """Prvá IPv4 adresa stroja mimo slučky a interných rozsahov, alebo None."""
        vystup = self.hostitel.spusti(
            ["qm", "guest", "cmd", str(self.id), "network-get-interfaces"], cita=True
        )
        return rozbor_adresy_siete(vystup.text)

    def bezi(self) -> bool:
        """True, ak virtuálny stroj beží."""
        vystup = self.hostitel.spusti(["qm", "status", str(self.id)], cita=True)
        return rozbor_stav_qm(vystup.text)


def _over_siet(siet, cesta: str) -> dict:
    if not isinstance(siet, dict):
        raise ChybaNastavenia(f"V {cesta}: 'siet' musí byť objekt, nie {siet!r}.")
    neznama = set(siet) - DOVOLENE_KLUCE_SIETE
    if neznama:
        raise ChybaNastavenia(
            f"V {cesta}: v 'siet' sú neznáme kľúče {sorted(neznama)}. "
            f"Povolené: {sorted(DOVOLENE_KLUCE_SIETE)}."
        )
    rezim = siet.get("rezim")
    if rezim == "dhcp":
        return {"rezim": "dhcp"}
    if rezim != "pevna":
        raise ChybaNastavenia(
            f"V {cesta}: neznámy režim siete {rezim!r}. Možnosti: 'dhcp' alebo 'pevna'."
        )
    vysledok = {"rezim": "pevna"}
    for kluc in ("brana", "dns"):
        hodnota = siet.get(kluc)
        if not isinstance(hodnota, str) or not hodnota.strip():
            raise ChybaNastavenia(
                f"V {cesta}: sieť 'pevna' potrebuje '{kluc}' ako neprázdny reťazec."
            )
        vysledok[kluc] = hodnota
    maska = siet.get("maska")
    try:
        maska_cislo = int(maska)
    except (TypeError, ValueError):
        maska_cislo = -1
    if not 1 <= maska_cislo <= 32:
        raise ChybaNastavenia(
            f"V {cesta}: 'maska' musí byť číslo 1 až 32, nie {maska!r}."
        )
    vysledok["maska"] = maska_cislo
    adresy = siet.get("adresy")
    if not isinstance(adresy, dict) or set(adresy) != set(STROJE):
        raise ChybaNastavenia(
            f"V {cesta}: sieť 'pevna' potrebuje 'adresy' práve pre {list(STROJE)}."
        )
    for meno in STROJE:
        if not isinstance(adresy[meno], str) or not adresy[meno].strip():
            raise ChybaNastavenia(
                f"V {cesta}: adresa stroja '{meno}' musí byť neprázdny reťazec."
            )
    vysledok["adresy"] = {meno: adresy[meno] for meno in STROJE}
    return vysledok


def _over_stroje_prepisi(prepisi, zostava_meno: str, cesta: str) -> dict:
    """Zmeny oproti zostave pre každý stroj spojí so zostavou a overí."""
    if not isinstance(prepisi, dict):
        raise ChybaNastavenia(f"V {cesta}: 'stroje' musí byť objekt, nie {prepisi!r}.")
    neznama = set(prepisi) - set(STROJE)
    if neznama:
        raise ChybaNastavenia(
            f"V {cesta}: v 'stroje' sú neznáme stroje {sorted(neznama)}. "
            f"Povolené: {list(STROJE)}."
        )
    vysledok = {}
    for meno in STROJE:
        vysledok[meno] = dict(ZOSTAVY[zostava_meno][meno])
        zmeny = prepisi.get(meno, {})
        if not isinstance(zmeny, dict):
            raise ChybaNastavenia(
                f"V {cesta}: zmeny stroja '{meno}' musia byť objekt, nie {zmeny!r}."
            )
        neznama = set(zmeny) - DOVOLENE_KLUCE_STROJA
        if neznama:
            raise ChybaNastavenia(
                f"V {cesta}: stroj '{meno}' má neznáme kľúče {sorted(neznama)}. "
                f"Povolené: {sorted(DOVOLENE_KLUCE_STROJA)}."
            )
        for kluc in DOVOLENE_KLUCE_STROJA:
            if kluc not in zmeny:
                continue
            hodnota = zmeny[kluc]
            if not isinstance(hodnota, int) or isinstance(hodnota, bool) or hodnota <= 0:
                raise ChybaNastavenia(
                    f"V {cesta}: '{kluc}' stroja '{meno}' musí byť kladné celé číslo, "
                    f"nie {hodnota!r}."
                )
            vysledok[meno][kluc] = hodnota
    return vysledok


def _over_zalohy(zalohy, cesta: str) -> dict | None:
    """Kam, kedy a ako dlho sa zálohuje. Bez nastavenia None, miesto vyberá človek."""
    if zalohy is None:
        return None
    if not isinstance(zalohy, dict):
        raise ChybaNastavenia(f"V {cesta}: 'zalohy' musí byť objekt, nie {zalohy!r}.")
    neznama = set(zalohy) - {"ulozisko", "cas", "drz"}
    if neznama:
        raise ChybaNastavenia(
            f"V {cesta}: v 'zalohy' sú neznáme kľúče {sorted(neznama)}. Povolené: ['cas', 'drz', 'ulozisko'].")
    ulozisko = zalohy.get("ulozisko")
    if not isinstance(ulozisko, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]*", ulozisko):
        raise ChybaNastavenia(
            f"V {cesta}: 'zalohy' potrebuje 'ulozisko', názov úložiska v Proxmoxe, nie {ulozisko!r}.")
    cas = zalohy.get("cas", CAS_ZALOHY)
    if not isinstance(cas, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", cas):
        raise ChybaNastavenia(f"V {cesta}: 'cas' zálohy musí byť v tvare HH:MM, napríklad '03:30', nie {cas!r}.")
    drz = zalohy.get("drz", {})
    if not isinstance(drz, dict) or set(drz) - set(DRZ_ZALOHY):
        raise ChybaNastavenia(f"V {cesta}: 'drz' smie mať len počty {list(DRZ_ZALOHY)}, nie {drz!r}.")
    drz = {**DRZ_ZALOHY, **drz}
    for kluc, pocet in drz.items():
        if not isinstance(pocet, int) or isinstance(pocet, bool) or pocet < (1 if kluc == "denne" else 0):
            raise ChybaNastavenia(
                f"V {cesta}: '{kluc}' v 'drz' musí byť celé číslo, denných záloh aspoň 1, nie {pocet!r}.")
    return {"ulozisko": ulozisko, "cas": cas, "drz": drz}


def nacitaj(nastavenie: str = NASTAVENIE_SUBOR, stroje: str = STROJE_SUBOR) -> Kontext:
    """Načíta nastavenie a pripojené stroje; chýbajúce súbory znamenajú predvolené hodnoty.

    Neznámy kľúč alebo nezmyselná hodnota v nastavení je ChybaNastavenia
    s vetou, čo opraviť.
    """
    hostitel = Lokalny("hostitel")
    ham = _citaj_json(nastavenie)
    if not isinstance(ham, dict):
        raise ChybaNastavenia(f"Súbor {nastavenie} musí obsahovať objekt, nie {ham!r}.")
    neznama = set(ham) - DOVOLENE_KLUCE
    if neznama:
        raise ChybaNastavenia(
            f"V {nastavenie} sú neznáme kľúče {sorted(neznama)}. "
            f"Povolené: {sorted(DOVOLENE_KLUCE)}."
        )

    zostava = ham.get("zostava", "auto")
    if zostava == "auto":
        zostava = ("najmensia" if pamat_hostitela_gb(hostitel) < PAMAT_HRANICA_GB
                   else "odporucana")
    elif zostava not in ZOSTAVY_MENA:
        raise ChybaNastavenia(
            f"V {nastavenie}: neznáma zostava {zostava!r}. "
            f"Možnosti: 'auto', {', '.join(repr(m) for m in ZOSTAVY_MENA)}."
        )

    ulozisko = ham.get("ulozisko")
    if ulozisko is not None and (not isinstance(ulozisko, str) or not ulozisko.strip()):
        raise ChybaNastavenia(
            f"V {nastavenie}: 'ulozisko' musí byť názov úložiska alebo null, nie {ulozisko!r}."
        )

    most = ham.get("most", "vmbr0")
    if not isinstance(most, str) or not most.strip():
        raise ChybaNastavenia(
            f"V {nastavenie}: 'most' musí byť neprázdny názov mostu, nie {most!r}."
        )

    siet = _over_siet(ham.get("siet", {"rezim": "dhcp"}), nastavenie)
    stroje_cfg = _over_stroje_prepisi(ham.get("stroje", {}), zostava, nastavenie)

    zalohy = _over_zalohy(ham.get("zalohy"), nastavenie)

    pripojene = _citaj_json(stroje)
    if not isinstance(pripojene, dict):
        raise ChybaNastavenia(f"Súbor {stroje} musí obsahovať objekt, nie {pripojene!r}.")
    neznama = set(pripojene) - set(STROJE)
    if neznama:
        raise ChybaNastavenia(
            f"V {stroje} sú neznáme stroje {sorted(neznama)}. Povolené: {list(STROJE)}."
        )
    mensia = ""
    if ham.get("zostava", "auto") == "auto":
        mensia = _mensia_zostava(hostitel, ulozisko, stroje_cfg, pripojene, zostava)
        if mensia and zostava != "najmensia":
            zostava = "najmensia"
            stroje_cfg = _over_stroje_prepisi(ham.get("stroje", {}), zostava, nastavenie)
    stroje_dict = {"hostitel": hostitel, "ha": None, "mozog": None, "agenti": None}
    for meno in STROJE:
        zaznam = pripojene.get(meno)
        if zaznam is None:
            continue
        if not isinstance(zaznam, dict):
            raise ChybaNastavenia(
                f"V {stroje}: stroj '{meno}' musí byť objekt, nie {zaznam!r}."
            )
        id = zaznam.get("id")
        druh = zaznam.get("druh")
        if not isinstance(id, int) or isinstance(id, bool) or id <= 0:
            raise ChybaNastavenia(
                f"V {stroje}: stroj '{meno}' potrebuje kladné celé 'id', nie {id!r}."
            )
        if druh != PRIPUSTNE_DRUHY[meno]:
            raise ChybaNastavenia(
                f"V {stroje}: stroj '{meno}' musí mať druh {PRIPUSTNE_DRUHY[meno]!r}, "
                f"nie {druh!r}."
            )
        stroje_cfg[meno]["id"] = id
        stroje_cfg[meno]["druh"] = druh
        if meno == "ha":
            stroje_dict[meno] = VirtualnyStroj(hostitel, id)
        else:
            stroje_dict[meno] = Kontajner(hostitel, id)

    return Kontext(
        stroje=stroje_dict,
        nastavenie={
            "zostava": zostava,
            **({"mensia_zostava": mensia} if mensia else {}),
            "ulozisko": ulozisko,
            "most": most,
            "siet": siet,
            "stroje": stroje_cfg,
            "zalohy": zalohy,
        },
        profil=None,
        zapis=lambda m: print(m),
    )
