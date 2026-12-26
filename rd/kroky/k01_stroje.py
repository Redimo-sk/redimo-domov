"""Krok 01-stroje: vytvorí tri stroje (ha, mozog, agenti) na Proxmoxe.

Krok je opakovateľný: existujúci stroj s našou značkou sa nevytvára, nikdy
sa nič nemaže ani nezastavuje. Príkazy, ktoré len čítajú, idú s `cita=True`.
Rozbory výstupov sú čisté funkcie, aby sa dali testovať bez Proxmoxu.
"""
from __future__ import annotations

import json
import os
import re

from rd.kontext import HA_PORT, VirtualnyStroj, miesto_strojov_kib, rozbor_pvesm_aktivne, ulozisko_strojov, vyber_ulozisko
from rd.kroky import CLOVEK, INTERNET, Krok, Zistenie
from rd.stroj import ChybaPrikazu, Kontajner, Stroj, zapni

TAG = "redimo-domov"
MENA = {"ha": "redimo-domov-ha", "mozog": "redimo-domov-mozog", "agenti": "redimo-domov-agenti"}
PORADIE = ("ha", "mozog", "agenti")
DRUHY = {"ha": "vm", "mozog": "ct", "agenti": "ct"}
STROJE_SUBOR = "/var/lib/redimo-domov/stroje.json"
SKLAD_STIAHNUTI = "/var/lib/redimo-domov/stiahnutia"
STIAHNUTIA_SUBOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "instalacia", "stiahnutia.json",
)
# Kým sa Home Assistant sťahuje, na úvodnej adrese odpovedá uvítacia stránka. Tento súbor má až hotový.
HA_ZNAK = "/manifest.json"
# Zámky, ktoré nechá záloha alebo snímka, keď ju preruší výpadok prúdu. Uvoľní ich rd/zaloha.py, iných sa nedotkne.
PRERUSENE_ZAMKY = ("backup", "snapshot", "snapshot-delete")


class ChybaStroje(ChybaPrikazu):
    """Krok 01 nemôže pokračovať; doterajšie zmeny zostávajú, nové sa nerobia."""


# --- čisté rozbory ----------------------------------------------------------

def rozbor_zdrojov(text: str) -> list:
    """Zoznam strojov z `pvesh get /cluster/resources --type vm --output-format json`."""
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if not isinstance(data, list):
        # Prázdny zoznam by znamenal „nič neexistuje“ a stroje by sa vytvorili druhýkrát.
        raise ChybaStroje("Proxmox vrátil nečitateľný zoznam strojov. Skúste krok zopakovať.")
    vysledok = []
    for z in data:
        vysledok.append({
            "vmid": z.get("vmid"),
            "meno": z.get("name", ""),
            "stav": z.get("status", ""),
            "tagy": [t for t in str(z.get("tags", "")).split(";") if t],
            "druh": {"qemu": "vm", "lxc": "ct"}.get(z.get("type"), ""),
        })
    return vysledok


def rozbor_sablon(text: str) -> str | None:
    """Najnovšia `debian-13-standard_*_amd64.tar.zst` z `pveam available --section system`."""
    naj = None
    for riadok in text.splitlines():
        casti = riadok.split()
        if len(casti) < 2 or casti[0] != "system":
            continue
        meno = casti[1]
        if not meno.startswith("debian-13-standard_") or not meno.endswith("_amd64.tar.zst"):
            continue
        verzia = meno[len("debian-13-standard_"):-len("_amd64.tar.zst")]
        try:
            kluc = tuple(int(c.split("-")[0]) for c in verzia.split("."))
        except ValueError:
            continue
        if naj is None or kluc > naj[0]:
            naj = (kluc, meno)
    return naj[1] if naj else None


def rozbor_nextid(text: str) -> int | None:
    """Ďalšie voľné id z výstupu `pvesh get /cluster/nextid`."""
    try:
        return int(text.strip())
    except ValueError:
        return None


def rozbor_nastavenia(text: str) -> dict:
    """Riadky `kľúč: hodnota` z `pct config` alebo `qm config`."""
    vysledok = {}
    for riadok in text.splitlines():
        kluc, oddelovac, hodnota = riadok.partition(": ")
        if oddelovac:
            vysledok[kluc.strip()] = hodnota.strip()
    return vysledok


def velkost_gb(disk: str) -> float:
    """Veľkosť disku v GB z údaja ako `sklad:vm-101-disk-0,size=32G`; 0, keď tam nie je."""
    m = re.search(r"(?:^|,)size=(\d+(?:\.\d+)?)([KMGT])", disk)
    return float(m[1]) * {"K": 1 / 1024 ** 2, "M": 1 / 1024, "G": 1, "T": 1024}[m[2]] if m else 0


def rozbor_ip(text: str) -> str | None:
    """Prvá adresa z výstupu `ip -4 -o addr show scope global`."""
    m = re.search(r"\binet (\d+\.\d+\.\d+\.\d+)/", text)
    return m[1] if m else None


def mac(nastavenie: dict) -> str:
    """MAC adresa sieťovej karty z `pct config` (hwaddr=) alebo `qm config` (virtio=)."""
    m = re.search(r"(?:hwaddr|virtio)=((?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2})", nastavenie.get("net0", ""))
    return m[1] if m else "neznáma"


def siet_kontajnera(kluc: str, most: str, siet: dict) -> str:
    """Nastavenie sieťovej karty kontajnera pre `pct create`."""
    if siet.get("rezim") == "pevna":
        return f"name=eth0,bridge={most},ip={siet['adresy'][kluc]}/{siet['maska']},gw={siet['brana']}"
    return f"name=eth0,bridge={most},ip=dhcp"


def rozdiely(kluc: str, nastavenie: dict, cfg: dict, most: str, siet: dict) -> list:
    """Vetami vymenuje, čím sa skutočný stroj líši od zvolenej zostavy."""
    ine = []
    for pole, co, jednotka in (("cores", "jadrá", ""), ("memory", "pamäť", " MB")):
        ma_byt = cfg["jadra" if pole == "cores" else "pamat"]
        if nastavenie.get(pole) != str(ma_byt):
            ine.append(f"{co} {nastavenie.get(pole, 'neznáme')} namiesto {ma_byt}{jednotka}")
    disk = velkost_gb(nastavenie.get("scsi0" if kluc == "ha" else "rootfs", ""))
    if disk < cfg["disk"]:                 # väčší disk nevadí, zmenšovať sa nikdy nebude
        ine.append(f"disk {disk:g} GB namiesto {cfg['disk']} GB")
    ma_byt = {f"bridge={most}"} if kluc == "ha" else set(siet_kontajnera(kluc, most, siet).split(","))
    # S adresou zo smerovača nemá kontajner vlastný DNS server; starý by po zmene siete ostal potichu platiť.
    dns = str(siet.get("dns", "")) if kluc != "ha" and siet.get("rezim") == "pevna" else ""
    if not ma_byt <= set(nastavenie.get("net0", "").split(",")) or nastavenie.get("nameserver", "") != dns:
        ine.append("iné nastavenie siete")
    return ine


def rada_zamknuty(kluc: str, id: int, zamok: str) -> str:
    """Čo so strojom, ktorý stojí, lebo ostal v Proxmoxe zamknutý."""
    nastroj = "qm" if kluc == "ha" else "pct"
    rucne = f"v Proxmoxe otvorte Shell počítača a zadajte {nastroj} unlock {id} a potom {nastroj} start {id}."
    if zamok in PRERUSENE_ZAMKY:
        return ("Zamkol ho Proxmox kvôli zálohe alebo snímke, ktorú prerušil výpadok prúdu alebo reštart. Spustite bin/domov "
                f"zalohy zdvihni. Keď to nepomôže, {rucne}")
    return f"Pozrite v Proxmoxe, či na ňom nebeží nejaká úloha. Keď nie, {rucne}"


class Stroje(Krok):
    id = "01-stroje"
    nazov = "Vytvorenie troch strojov na Proxmoxe"
    zavisi = ("00-pripravenost",)
    clovek = ""

    # --- pomocné časti sprav() ---------------------------------------------

    def _existujuce(self, hostitel: Stroj) -> dict:
        vystup = hostitel.spusti(
            ["pvesh", "get", "/cluster/resources", "--type", "vm", "--output-format", "json"],
            cita=True,
        )
        nase = {}
        for z in rozbor_zdrojov(vystup.text):
            if z["meno"] not in MENA.values():
                continue
            if TAG not in z["tagy"]:
                raise ChybaStroje(
                    f"Na hostiteli už existuje stroj '{z['meno']}' bez značky '{TAG}'. Nič sa "
                    f"nezmenilo. Premenujte ho, alebo mu pridajte značku '{TAG}', ak naozaj "
                    f"patrí tejto domácnosti."
                )
            if z["meno"] in nase:
                raise ChybaStroje(f"Stroj '{z['meno']}' existuje dvakrát. Nadbytočný premenujte.")
            kluc = next(c for c, meno in MENA.items() if meno == z["meno"])
            if z["druh"] != DRUHY[kluc]:
                raise ChybaStroje(
                    f"Stroj '{z['meno']}' je iného druhu, než potrebuje Redimo Domov "
                    f"({'virtuálny stroj' if DRUHY[kluc] == 'vm' else 'kontajner'}). Nič sa nezmenilo."
                )
            nase[z["meno"]] = z
        return nase

    def _ulozisko(self, k, hostitel: Stroj, chybaju, povodne) -> str | None:
        """Pred prvou zmenou overí aj miesto na zväčšenie existujúcich diskov tam, kde naozaj sú."""
        cfg = k.nastavenie["stroje"]
        meno, treba, volne = None, {}, {}
        if chybaju:
            meno, miesto = ulozisko_strojov(hostitel, k.nastavenie.get("ulozisko"))
            if miesto is None:
                raise ChybaStroje("Úložisko pre stroje nie je dostupné. Skontrolujte krok 00-pripravenost.")
            treba[meno], volne[meno] = miesto_strojov_kib(cfg, chybaju), miesto
        for kluc, nastavenie in povodne.items():
            disk = nastavenie.get("scsi0" if kluc == "ha" else "rootfs", "")
            navyse = cfg[kluc]["disk"] - velkost_gb(disk)
            if navyse > 0:
                sklad, oddelovac, _ = disk.partition(":")
                if not sklad or not oddelovac:
                    raise ChybaStroje(f"Úložisko disku stroja {kluc} sa nedá zistiť. Skontrolujte jeho disk v Proxmoxe.")
                treba[sklad] = treba.get(sklad, 0) + navyse * 1024**2
        if treba.keys() - volne.keys():
            stav = rozbor_pvesm_aktivne(hostitel.spusti(["pvesm", "status"], cita=True).text)
            volne.update({m: stav.get(m, 0) for m in treba if m not in volne})
        for sklad, velkost in treba.items():
            if volne[sklad] < velkost:
                raise ChybaStroje(f"Na úložisku {sklad} nie je dosť miesta. Uvoľnite miesto alebo zvoľte menšiu zostavu.")
        return meno

    def _ha_obraz(self, hostitel: Stroj) -> str:
        """Stiahne a overí obraz Home Assistant OS; vráti cestu k rozbalenému .qcow2.

        Rozbalený obraz z minulosti sa nepoužije, vzniká vždy z práve overeného archívu.
        """
        ham = json.loads(hostitel.citaj(STIAHNUTIA_SUBOR).decode("utf-8"))
        subor = ham["subory"]["haos"]
        hostitel.spusti(["mkdir", "-p", SKLAD_STIAHNUTI])
        xz = os.path.join(SKLAD_STIAHNUTI, os.path.basename(subor["url"]))
        qcow2 = xz[:-3] if xz.endswith(".xz") else xz + ".qcow2"
        if hostitel.spusti(["test", "-f", xz], over=False, cita=True).kod != 0:
            hostitel.spusti([
                "curl", "--fail", "--location", "--proto", "=https", "--retry", "3",
                "--silent", "--show-error", "-o", xz + ".cast", subor["url"],
            ], cas=7200)
            hostitel.spusti(["mv", "-fT", xz + ".cast", xz])
        overeny = hostitel.spusti(["sha256sum", "--check", "--strict", "--status"],
                                  vstup=f"{subor['sha256']}  {xz}\n", cas=600, over=False)
        if overeny.kod != 0:
            hostitel.spusti(["mv", "-fT", xz, xz + ".zly"])
            raise ChybaStroje(
                f"Odtlačok stiahnutého obrazu Home Assistant OS nesedí, obraz sa nepoužil. "
                f"Súbor je odložený ako {xz}.zly; spustite krok znova, aby sa stiahol znovu."
            )
        # Rozbalený obraz dostane svoje meno až celý, prerušenie nenechá polovičný.
        hostitel.spusti(["sh", "-c", 'xz -dc "$1" > "$2.cast" && mv -fT "$2.cast" "$2"',
                         "sh", xz, qcow2], cas=1800)
        return qcow2

    def _sablona(self, hostitel: Stroj) -> str:
        """Pripraví šablónu Debianu 13 a vráti jej plné meno aj s úložiskom."""
        sklady = rozbor_pvesm_aktivne(
            hostitel.spusti(["pvesm", "status", "--content", "vztmpl"], cita=True).text)
        if not sklady:
            raise ChybaStroje(
                "Žiadne aktívne úložisko nemá povolené šablóny kontajnerov (vztmpl). "
                "Povoľte ich v Proxmoxe: Datacenter, Storage, local, Content."
            )
        sklad = max(sklady, key=sklady.get)
        hostitel.spusti(["pveam", "update"], cas=300)
        dostupne = hostitel.spusti(["pveam", "available", "--section", "system"], cita=True).text
        meno = rozbor_sablon(dostupne)
        if meno is None:
            raise ChybaStroje(
                "Proxmox neponúka šablónu debian-13-standard. Skontrolujte internet a "
                "zopakujte krok."
            )
        if meno not in hostitel.spusti(["pveam", "list", sklad], cita=True).text:
            hostitel.spusti(["pveam", "download", sklad, meno], cas=3600)
        return f"{sklad}:vztmpl/{meno}"

    def _dalsie_id(self, hostitel: Stroj) -> int:
        vystup = hostitel.spusti(["pvesh", "get", "/cluster/nextid"], cita=True).text
        id = rozbor_nextid(vystup)
        if id is None:
            raise ChybaStroje(
                f"Z `pvesh get /cluster/nextid` nešlo prečítať ďalšie id ({vystup.strip()!r})."
            )
        return id

    def _zapisane(self, hostitel: Stroj, *, aj_zostava=False) -> dict:
        try:
            data = json.loads(hostitel.citaj(STROJE_SUBOR).decode("utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        if not aj_zostava and isinstance(data.get("ha"), dict):
            data["ha"].pop("mensia_zostava", None)     # pri kontrole čísel a pred zálohou rozhoduje len totožnosť
        return data

    def _zapis_cisla(self, hostitel: Stroj, cisla: dict, mensia: bool) -> None:
        """Zapíše presne tieto stroje, aby v súbore neostalo číslo stroja, ktorý už nie je."""
        data = {kluc: {"id": id, "druh": DRUHY[kluc]} for kluc, id in cisla.items()}
        if mensia:
            data["ha"]["mensia_zostava"] = True
        if self._zapisane(hostitel, aj_zostava=True) == data:
            return
        hostitel.spusti(["mkdir", "-p", os.path.dirname(STROJE_SUBOR)])
        hostitel.zapis(STROJE_SUBOR, json.dumps(data, ensure_ascii=False, indent=2) + "\n")

    def _vytvor_vm(self, hostitel: Stroj, id: int, meno: str, cfg: dict,
                   ulozisko: str, most: str, obraz: str) -> None:
        hostitel.spusti([
            "qm", "create", str(id), "--name", meno, "--tags", TAG,
            "--ostype", "l26", "--machine", "q35", "--bios", "ovmf", "--cpu", "host",
            "--cores", str(cfg["jadra"]), "--memory", str(cfg["pamat"]), "--balloon", "0",
            "--net0", f"virtio,bridge={most}", "--scsihw", "virtio-scsi-pci",
            "--agent", "enabled=1", "--onboot", "1", "--startup", "order=2,up=60",
            "--efidisk0", f"{ulozisko}:0,efitype=4m,pre-enrolled-keys=0",
            "--scsi0", f"{ulozisko}:0,import-from={obraz},discard=on,ssd=1",
            "--boot", "order=scsi0",
        ], cas=3600)

    def _nastavenie(self, hostitel: Stroj, kluc: str, id: int, *, ucinne=False, over=True) -> dict:
        """Nastavenie stroja; `ucinne` vráti hodnoty, s ktorými virtuálny stroj práve beží."""
        prikaz = ["qm", "config", str(id), *(["--current", "1"] if ucinne else [])] if kluc == "ha" \
            else ["pct", "config", str(id)]
        return rozbor_nastavenia(hostitel.spusti(prikaz, over=over, cita=True).text)

    def _dokonci(self, hostitel: Stroj, kluc: str, id: int, bezi: bool, cfg: dict, nastavenie: dict | None) -> None:
        """Dokončí prerušený stroj a zosúladí jadrá, pamäť a disk so zostavou. Disk len zväčšuje."""
        nastroj, disk = ("qm", "scsi0") if kluc == "ha" else ("pct", "rootfs")
        # Pri skúške nasucho nový stroj ešte neexistuje, jeho nastavenie sa preto nedá prečítať.
        novy = nastavenie is None
        if novy:
            nastavenie = self._nastavenie(hostitel, kluc, id, over=False)
        if not novy and (nastavenie.get("cores"), nastavenie.get("memory")) != (str(cfg["jadra"]), str(cfg["pamat"])):
            hostitel.spusti([nastroj, "set", str(id), "--cores", str(cfg["jadra"]),
                             "--memory", str(cfg["pamat"])])
        if (kluc == "ha" or not novy) and velkost_gb(nastavenie.get(disk, "")) < cfg["disk"]:
            hostitel.spusti([nastroj, "resize", str(id), disk, f"{cfg['disk']}G"], cas=600)
        if not bezi:
            zapni(hostitel, nastroj, id)

    def _vytvor_ct(self, hostitel: Stroj, id: int, meno: str, cfg: dict, ulozisko: str,
                   most: str, siet: dict, sablona: str, kluc: str) -> None:
        dalsie = ["--nameserver", str(siet["dns"])] if siet.get("rezim") == "pevna" else []
        hostitel.spusti([
            "pct", "create", str(id), sablona,
            "--hostname", meno, "--tags", TAG, "--unprivileged", "1",
            "--features", "nesting=1", "--cores", str(cfg["jadra"]),
            "--memory", str(cfg["pamat"]), "--swap", "1024",
            "--rootfs", f"{ulozisko}:{cfg['disk']}",
            "--net0", siet_kontajnera(kluc, most, siet), *dalsie, "--onboot", "1", "--startup", "order=1,up=20",
            "--timezone", "host",
            # Konzola v Proxmoxe otvorí rovno príkazový riadok, heslo stroja sa nenastavuje.
            "--cmode", "shell",
        ], cas=1800)

    # --- krok ----------------------------------------------------------------

    def sprav(self, k) -> None:
        hostitel = k.stroje["hostitel"]
        existujuce = self._existujuce(hostitel)
        cfg = k.nastavenie["stroje"]
        most = k.nastavenie.get("most", "vmbr0")
        siet = k.nastavenie.get("siet", {"rezim": "dhcp"})
        chybaju = [kluc for kluc in PORADIE if MENA[kluc] not in existujuce]
        cisla = {kluc: existujuce[MENA[kluc]]["vmid"] for kluc in PORADIE if kluc not in chybaju}
        povodne = {kluc: self._nastavenie(hostitel, kluc, id) for kluc, id in cisla.items()}
        ulozisko = self._ulozisko(k, hostitel, chybaju, povodne)
        mensia = k.nastavenie.get("mensia_zostava")
        if mensia and chybaju:
            k.zapis(mensia)
        obraz = self._ha_obraz(hostitel) if "ha" in chybaju else None
        sablona = self._sablona(hostitel) if set(chybaju) - {"ha"} else None
        for kluc in PORADIE:
            meno = MENA[kluc]
            if kluc in chybaju:
                id = self._dalsie_id(hostitel)
                if kluc == "ha":
                    self._vytvor_vm(hostitel, id, meno, cfg["ha"], ulozisko, most, obraz)
                    hostitel.spusti(["rm", "-f", obraz])        # overený archív zostáva
                else:
                    self._vytvor_ct(hostitel, id, meno, cfg[kluc], ulozisko, most, siet, sablona, kluc)
                k.zapis(f"Stroj {meno} vytvorený s id {id}.")
                bezi = False
            else:
                id, bezi = existujuce[meno]["vmid"], existujuce[meno]["stav"] == "running"
            cisla[kluc] = id
            self._zapis_cisla(hostitel, cisla, bool(mensia))
            self._dokonci(hostitel, kluc, id, bezi, cfg[kluc], povodne.get(kluc))

    def over(self, k) -> list:
        hostitel = k.stroje["hostitel"]
        z: list = []
        try:
            existujuce = self._existujuce(hostitel)
        except ChybaPrikazu as e:
            return [Zistenie(
                False, f"Zoznam strojov sa nepodarilo prečítať: {e}",
                "Skontrolujte `pvesh get /cluster/resources` na hostiteli.",
            )]
        ids, adresy = {}, {}
        adresa_ha = None
        for kluc in PORADIE:
            meno = MENA[kluc]
            entry = existujuce.get(meno)
            ok = entry is not None and entry["stav"] == "running"
            adresa, rada = None, "Spustite krok 01-stroje; prvý štart môže trvať niekoľko minút."
            if ok:
                ids[kluc] = entry["vmid"]
                try:
                    if kluc == "ha":
                        adresa = VirtualnyStroj(hostitel, entry["vmid"]).adresa()
                        adresa_ha = adresa
                    else:
                        v = Kontajner(hostitel, entry["vmid"]).spusti(
                            ["ip", "-4", "-o", "addr", "show", "scope", "global"],
                            over=False, cita=True,
                        )
                        adresa = rozbor_ip(v.text) if v.kod == 0 else None
                    ok = adresa is not None
                    if ok:
                        adresy[kluc] = adresa
                except ChybaPrikazu:
                    ok = False
            if ok:
                co = f"Stroj {meno} (id {entry['vmid']}) beží na adrese {adresa}."
            elif entry is None:
                co = f"Stroj {meno} ešte neexistuje."
            elif entry["stav"] != "running":
                co = f"Stroj {meno} existuje, ale nebeží (stav {entry['stav']})."
                # Zamknutý stroj Proxmox nezapne a krok 01 tiež nie, treba k nemu inú radu.
                if zamok := self._nastavenie(hostitel, kluc, entry["vmid"], over=False).get("lock"):
                    co = f"Stroj {meno} stojí, v Proxmoxe ostal zamknutý ({zamok})."
                    rada = rada_zamknuty(kluc, entry["vmid"], zamok)
            else:
                co = f"Stroj {meno} beží, ale nemá IPv4 adresu."
            z.append(Zistenie(ok, co, rada))

        siet = k.nastavenie.get("siet", {"rezim": "dhcp"})
        rezervacia = []
        for kluc in PORADIE:
            entry = existujuce.get(MENA[kluc])
            if entry is None:
                continue
            nastavenie = self._nastavenie(hostitel, kluc, entry["vmid"], ucinne=True)
            rezervacia.append(f"{kluc} {adresy.get(kluc, 'bez adresy')} (MAC {mac(nastavenie)})")
            ine = rozdiely(kluc, nastavenie, k.nastavenie["stroje"][kluc], k.nastavenie.get("most", "vmbr0"), siet)
            z.append(Zistenie(
                not ine,
                f"Stroj {MENA[kluc]} má jadrá, pamäť, disk aj sieť podľa zostavy." if not ine
                else f"Stroj {MENA[kluc]} nezodpovedá zostave: {', '.join(ine)}.",
                "Spustite krok 01-stroje; zmena jadier a pamäte stroja s Home Assistantom sa prejaví, až keď "
                "ho v Proxmoxe vypnete a zapnete. Sieť krok nemení, upravte ju v Proxmoxe.",
            ))
        if siet.get("rezim") != "pevna" and rezervacia:         # MAC je známa hneď, adresa až po štarte
            z.append(Zistenie(True, "V routeri rezervujte tieto adresy: " + "; ".join(rezervacia) + "."))
        zapisane = self._zapisane(hostitel)
        ocakavane = {c: {"id": existujuce[m]["vmid"], "druh": DRUHY[c]} for c, m in MENA.items() if m in existujuce}
        z.append(Zistenie(
            bool(ocakavane) and zapisane == ocakavane,
            "Čísla strojov sú zapísané správne." if zapisane == ocakavane and ocakavane
            else f"Čísla strojov v {STROJE_SUBOR} chýbajú alebo nesedia.",
            "Spustite krok 01-stroje, čísla zapíše znova.",
        ))
        if siet.get("rezim") == "pevna" and adresa_ha:
            z.append(Zistenie(
                adresa_ha == siet["adresy"]["ha"],
                f"Home Assistant má adresu {adresa_ha}.",
                f"V Home Assistante otvorte Nastavenia, Systém, Sieť a nastavte pevnú adresu "
                f"{siet['adresy']['ha']}.",
                CLOVEK,
            ))
        if "ha" in ids and adresa_ha:
            v = hostitel.spusti([
                "curl", "-sS", "-m", "10", "-o", "/dev/null", "-w", "%{http_code}",
                f"http://{adresa_ha}:{HA_PORT}{HA_ZNAK}",
            ], over=False, cita=True)
            kod = v.text.strip()
            bezi = v.kod == 0 and kod == "200"          # prerušený prenos vie nechať vo výpise 200
            z.append(Zistenie(
                bezi,
                f"Home Assistant beží na http://{adresa_ha}." if bezi
                else f"Home Assistant na http://{adresa_ha} sa ešte pripravuje (kód {kod or 'žiadny'}).",
                "Prvý štart sťahuje asi 1 GB a môže trvať aj 20 minút; počkajte a overte znova.",
            ))
        else:
            z.append(Zistenie(
                False, "Home Assistant zatiaľ nemá IPv4 adresu.",
                "Počkajte na prvý štart a spustite krok 01-stroje.",
            ))

        for kluc in ("mozog", "agenti"):
            meno = MENA[kluc]
            rada, caka = "Skontrolujte sieťové pripojenie kontajnera (most, DHCP alebo pevnú adresu).", ""
            if kluc in ids:
                ok = self._pozna_internet(Kontajner(hostitel, ids[kluc]))
                co = (f"Stroj {meno} má internet (deb.debian.org sa rozlíšil)." if ok
                      else f"Stroj {meno} nemá prístup na internet.")
                if not ok and not self._pozna_internet(hostitel):
                    rada, caka = "Internet práve nejde ani samotnému počítaču. Keď sa vráti, kontrolu zopakujte.", INTERNET
            else:
                ok = False
                co = f"Stroj {meno} ešte neexistuje."
            z.append(Zistenie(ok, co, rada, caka))
        return z

    @staticmethod
    def _pozna_internet(s) -> bool:
        return s.spusti(["getent", "hosts", "deb.debian.org"], over=False, cita=True).kod == 0


KROK = Stroje()
