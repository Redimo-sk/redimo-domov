"""Krok 12-zalohy: denná záloha troch strojov na iný disk a skúška, či sa z nej dá obnoviť.

Krok vytvorí v Proxmoxe jednu úlohu so svojím komentárom a ďalej sa stará len o ňu. Na počítač pridá jednotku, ktorá po štarte
zdvihne stroje zamknuté po prerušenej zálohe a pred reštartom počítača nechá bežiacu zálohu dobehnúť. Skúška obnovy
rozbalí zálohu stroja mozog nabok ako nový stroj bez siete, overí databázu a trezor a stroj zmaže.
Zmaže len stroj, ktorého číslo má zapísané a ktorý nesie značku skúšky.
"""
from __future__ import annotations

import contextlib
import json
import re
import time

from rd.kroky import CLOVEK, Krok, Zistenie
from rd.kroky import k01_stroje as k01
from rd.kroky.k02_mozog import REPO, _citaj_alebo, schema_verzie, volne_bajty
from rd.kroky.k03_trezor import (JEDNOTKA_MENO, KLUC, MAPA_NA_STROJI, RUN_ADRESAR, nahrad_subor, povinne_subory,
                                 rozbor_modov)
from rd.stroj import ChybaPrikazu, Kontajner
from rd.zaloha import (CESTA_API, MIN_VOLNE_PERCENT, ChybaZalohy, nacitaj_stav, nase_stroje, nastavenie_stroja,
                       pvesh, pvesh_zoznam, rozbor_ulozisk, uloziska_diskov, zapis_stav)

KOMENTAR = "redimo-domov-zaloha"             # podľa komentára spoznáme vlastnú úlohu
ZALOHA_OD = "/etc/kardea/zaloha_od"          # na stroji mozog, strážca hlasu počas zálohy nič nereštartuje
SKUSKA = "redimo-domov-skuska"               # meno aj značka dočasného stroja skúšky
ZAMOK = "/run/redimo-domov-obnova.lock"
JEDNOTKA = "redimo-domov-zamky.service"      # na počítači, spúšťa bin/domov zalohy zdvihni
JEDNOTKA_V_REPO, JEDNOTKA_CESTA = REPO / "instalacia" / "hostitel" / "systemd" / JEDNOTKA, f"/etc/systemd/system/{JEDNOTKA}"
MAX_VEK_ZALOHY = 26 * 3600
MAX_VEK_SKUSKY = 90 * 86400
PAMAT_SKUSKY_MB = 3072
REZERVA_PAMATE_MB = 1024
POKUSY, PAUZA = 60, 5                        # na nábeh obnoveného stroja je päť minút

VYBER = ("Vyberte, kam sa bude domácnosť zálohovať: na iný disk v počítači, na sieťový disk alebo na USB disk. "
         "Nikdy nie na disk, na ktorom stroje bežia, lebo pri jeho poruche by ste prišli o oboje.")
RADA_VYBER = ("Miesto pridajte v Proxmoxe (Datacenter, Storage, Add, obsah Backup) a jeho názov zapíšte do "
              "/etc/redimo-domov/instalacia.json: \"zalohy\": {\"ulozisko\": \"NÁZOV\"}. Postup je v docs/ZALOHY.md.")
RADA_ODLOZ = ("Keď zatiaľ nemáte kam zálohovať, smiete zálohu odložiť: bin/domov zalohy odlozit. Inštalácia bude pokračovať, "
              "domácnosť však bude bez zálohy.")
BEZ_ZALOHY = ("Domácnosť sa nezálohuje. Keby sa pokazil disk alebo počítač, prídete o jej nastavenie, pamäť aj heslá v trezore "
              "a domácnosť by ste stavali odznova.")
RADA_POKRACUJ = "Keď budete mať kam zálohovať: bin/domov zalohy pokracovat."
RADA_KROK = "Spustite krok 12-zalohy."
RADA_SKUSKA = "Spustite bin/domov skus-obnovu. Trvá niekoľko minút a domácnosť počas nej beží ďalej."
KTO_MA_ZALOHU = ("Kľúč trezora je súčasťou zálohy: kto má zálohu, má aj heslá domácnosti. "
                 "Miesto so zálohami preto chráňte ako kľúč od domu.")


# --- čisté rozbory ----------------------------------------------------------

def drzanie(hodnota) -> dict:
    """Pravidlá držania z textu `keep-daily=7,...` alebo z objektu na rovnaký tvar."""
    if isinstance(hodnota, str):
        hodnota = dict(c.split("=", 1) for c in hodnota.split(",") if "=" in c)
    return {k: str(v) for k, v in (hodnota or {}).items() if str(v) != "0"}


def zelana_uloha(zal: dict, stroje: dict) -> dict:
    drz = zip(("keep-daily", "keep-weekly", "keep-monthly"), (zal["drz"][k] for k in ("denne", "tyzdenne", "mesacne")))
    return {
        "schedule": zal["cas"], "storage": zal["ulozisko"], "vmid": ",".join(str(i) for i in stroje.values()),
        "mode": "snapshot", "compress": "zstd", "prune-backups": ",".join(f"{k}={n}" for k, n in drz if n),
        "enabled": "1", "notes-template": "{{guestname}}", "comment": KOMENTAR,
    }


def rozdiely_ulohy(uloha: dict, zelana: dict) -> list:
    """Polia, v ktorých sa naša úloha líši od nastavenia."""
    ine = []
    for pole, ma_byt in zelana.items():
        je = uloha.get(pole, "1" if pole == "enabled" else "")
        if pole == "prune-backups":
            rovnake = drzanie(je) == drzanie(ma_byt)
        elif pole == "vmid":
            rovnake = set(str(je).split(",")) == set(ma_byt.split(","))
        else:
            rovnake = str(je).strip() == ma_byt
        if not rovnake:
            ine.append(pole)
    return ine + _nadbytocne(uloha)


def _nadbytocne(uloha: dict) -> list:
    """Obmedzenia, pre ktoré by úloha nebežala na tomto počítači alebo by zo zálohy niečo vynechala."""
    return [pole for pole in ("node", "exclude-path") if uloha.get(pole)]


def druh_zalohy(volid: str) -> str:
    """'lxc' alebo 'qemu' podľa mena zálohy na disku aj na Proxmox Backup Serveri."""
    m = re.search(r"vzdump-(lxc|qemu)-|backup/(ct|vm)/", volid)
    return (m[1] or {"ct": "lxc", "vm": "qemu"}[m[2]]) if m else ""


def zalohy_stroja(zoznam: list, kluc: str, id: int) -> list:
    """Zálohy jedného stroja od najnovšej; cudzí stroj iného druhu s tým istým číslom sa neráta."""
    nase = [z for z in zoznam if str(z.get("vmid")) == str(id) and druh_zalohy(z.get("volid", "")) == CESTA_API[kluc]]
    return sorted(nase, key=lambda z: int(z.get("ctime") or 0), reverse=True)


def _uzly(uzly: list, koren: str = ""):
    """Prejde strom z `lsblk` a ku každej časti pridá meno disku, na ktorom leží."""
    for u in uzly:
        disk = koren or u.get("name", "")
        yield disk, u
        yield from _uzly(u.get("children") or [], disk)


def disky_skupiny(strom: list, vg: str) -> set:
    zaciatok = vg.replace("-", "--") + "-"          # LVM pomlčku v mene zdvojuje
    return {d for d, u in _uzly(strom) if u.get("type") == "lvm"
            and re.match(re.escape(zaciatok) + r"(?!-)", u.get("name", ""))}


def disky_zfs(strom: list, pool: str) -> set:
    return {d for d, u in _uzly(strom) if u.get("fstype") == "zfs_member" and u.get("label") == pool.split("/")[0]}


def disky_pripojenia(strom: list, pripojenie: dict) -> set:
    """Kde leží priečinok podľa `findmnt`: disky, alebo server pri sieťovom disku."""
    zdroj, typ, uuid = (pripojenie.get(p) or "" for p in ("source", "fstype", "uuid"))
    if typ == "zfs":
        return disky_zfs(strom, zdroj)
    if typ.startswith(("nfs", "cifs", "smb", "fuse.sshfs")):
        return {"server " + (zdroj[2:].split("/")[0] if zdroj.startswith("//") else zdroj.rsplit(":/", 1)[0]).lower()}
    cesta = zdroj.split("[")[0]
    return {d for d, u in _uzly(strom) if (uuid and u.get("uuid") == uuid) or (cesta and u.get("path") == cesta)}


def siet_bez_spojenia(net: str) -> str:
    """Sieťová karta skúšobného stroja: odpojená, bez adresy a bez MAC pôvodného stroja."""
    casti = dict(c.split("=", 1) for c in net.split(",") if "=" in c)
    most = f",bridge={casti['bridge']}" if casti.get("bridge") else ""
    return f"name={casti.get('name', 'eth0')}{most},ip=manual,link_down=1"


def je_skusobny(nastavenie: dict) -> bool:
    return nastavenie.get("hostname") == SKUSKA and SKUSKA in re.split(r"[;, ]+", nastavenie.get("tags", ""))


# --- čítanie z hostiteľa ------------------------------------------------------

def datum(cas: float, miestny=time.localtime) -> str:
    c = miestny(cas)
    return f"{c.tm_mday}. {c.tm_mon}. {c.tm_year}"


def odlozena(k) -> int | None:
    """Kedy človek zálohu odložil. S vybraným miestom už odložená nie je."""
    return None if k.nastavenie.get("zalohy") else nacitaj_stav(k.stroje["hostitel"]).get("odlozena")


def nasa_uloha(h) -> dict | None:
    nase = [u for u in pvesh_zoznam(h, "/cluster/backup") if str(u.get("comment", "")).strip() == KOMENTAR]
    if len(nase) > 1:
        raise ChybaZalohy(f"Úloha zálohy s komentárom {KOMENTAR} je v Proxmoxe dvakrát. Nič sa nezmenilo. "
                          f"Nadbytočnú zmažte: Datacenter, Backup.")
    return nase[0] if nase else None


def _zoznam_zaloh(h, ulozisko: str) -> list:
    return pvesh_zoznam(h, f"/nodes/localhost/storage/{ulozisko}/content", "--content", "backup")


def _miesta(h, ulozisko: str, strom: list) -> set:
    """Fyzické disky alebo server, na ktorých úložisko leží. Keď sa to nedá zistiť, je to chyba."""
    u = pvesh(h, f"/storage/{ulozisko}")
    server = u.get("server") or u.get("portal") or u.get("monhost")
    if server:
        miesta = {"server " + str(server).lower()}
    elif u.get("vgname"):
        miesta = disky_skupiny(strom, u["vgname"])
    elif u.get("pool"):
        miesta = disky_zfs(strom, u["pool"])
    elif u.get("path"):
        text = h.spusti(["findmnt", "-J", "-T", u["path"], "-o", "SOURCE,FSTYPE,UUID"], cita=True).text
        miesta = disky_pripojenia(strom, _json(text, "filesystems")[0])
    else:
        miesta = set()
    if not miesta:
        raise ChybaZalohy(f"Nedá sa zistiť, na akom disku je úložisko {ulozisko}.")
    return miesta


def _json(text: str, pole: str) -> list:
    try:
        data = json.loads(text)[pole]
    except (ValueError, KeyError, TypeError):
        data = None
    if not isinstance(data, list) or not data:
        raise ChybaZalohy("Zoznam diskov počítača sa nedá prečítať.")
    return data


@contextlib.contextmanager
def _jedina_skuska():
    """Druhá súbežná skúška by prvej zmazala stroj pod rukami."""
    import fcntl                                    # len na Linuxe, kroky sa načítavajú aj inde
    with open(ZAMOK, "w", encoding="utf-8") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ChybaZalohy("Skúška obnovy už beží. Počkajte, kým skončí.") from None
        yield


class Zalohy(Krok):
    id = "12-zalohy"
    nazov = "Denná záloha a skúška obnovy"
    zavisi = ("08-hlas",)
    clovek = VYBER + (" Prvú zálohu spustite hneď: v Proxmoxe Datacenter, Backup, Run now. Keď skončí, nechajte spustiť skúšku "
                      "obnovy: bin/domov skus-obnovu. Až potom kontrola prejde.")

    def __init__(self, cas=time.time, cakaj=time.sleep):
        self.cas = cas
        self.cakaj = cakaj

    # --- kontrola (len číta) -------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        zal, h = k.nastavenie.get("zalohy"), k.stroje["hostitel"]
        if not zal:
            return self._over_bez_miesta(k)
        try:
            stroje = nase_stroje(h)
        except ChybaPrikazu as e:
            return [Zistenie(False, str(e), "Najprv dokončite krok 01-stroje.")]
        z = []
        for cast in (self._over_ulohu, self._over_jednotku, self._over_ulozisko, self._over_disk, self._over_vek,
                     self._over_skusku):
            try:
                z += cast(h, zal, stroje)
            except ChybaPrikazu as e:
                z.append(Zistenie(False, str(e), "Opravte príčinu a spustite kontrolu znova."))
        return z

    def _over_bez_miesta(self, k) -> list:
        try:
            kedy = odlozena(k)
        except ChybaPrikazu as e:
            return [Zistenie(False, str(e), "Opravte príčinu a spustite kontrolu znova.")]
        if kedy:
            return [Zistenie(True, f"Zálohu ste {datum(kedy)} odložili. {BEZ_ZALOHY} {RADA_POKRACUJ}", priznaj=True)]
        return [Zistenie(False, "Miesto zálohy ešte nie je vybrané, domácnosť sa nezálohuje.",
                         f"{VYBER} {RADA_VYBER} {RADA_ODLOZ}", CLOVEK)]

    def _over_ulohu(self, h, zal, stroje) -> list:
        uloha = nasa_uloha(h)
        if uloha is None:
            return [Zistenie(False, "Denná záloha ešte nie je nastavená.", RADA_KROK)]
        ine = rozdiely_ulohy(uloha, zelana_uloha(zal, stroje))
        if ine:
            return [Zistenie(False, f"Úloha dennej zálohy je vypnutá alebo iná než nastavenie ({', '.join(ine)}).",
                             RADA_KROK)]
        return [Zistenie(True, f"Denná záloha všetkých troch strojov je zapnutá, každý deň o {zal['cas']}.")]

    def _over_jednotku(self, h, zal, stroje) -> list:
        ok = _citaj_alebo(h, JEDNOTKA_CESTA) == JEDNOTKA_V_REPO.read_text(encoding="utf-8") and all(
            h.spusti(["systemctl", f"is-{co}", JEDNOTKA], over=False, cita=True).text.strip() == co
            for co in ("enabled", "active"))
        return [Zistenie(
            ok, "Keby prúd vypadol uprostred zálohy, stroje sa po štarte počítača odomknú a zapnú samy." if ok
            else "Keby prúd vypadol uprostred zálohy, stroje by po štarte počítača ostali zamknuté a vypnuté.", RADA_KROK)]

    def _over_ulozisko(self, h, zal, stroje) -> list:
        stav = rozbor_ulozisk(h.spusti(["pvesm", "status", "--content", "backup"], over=False, cita=True).text)
        ok = stav.get(zal["ulozisko"], {}).get("aktivne", False)
        return [Zistenie(
            ok, f"Miesto zálohy {zal['ulozisko']} je dostupné." if ok
            else f"Miesto zálohy {zal['ulozisko']} nie je dostupné alebo nemá povolené zálohy.",
            "Skontrolujte, či je disk pripojený a zapnutý a či má v Proxmoxe (Datacenter, Storage) obsah Backup.", CLOVEK)]

    def _over_disk(self, h, zal, stroje) -> list:
        strom = _json(h.spusti(["lsblk", "-J", "-o", "NAME,PATH,TYPE,FSTYPE,LABEL,UUID"], cita=True).text, "blockdevices")
        ciel = _miesta(h, zal["ulozisko"], strom)
        pouzite = {u for kluc, id in stroje.items() for u in uloziska_diskov(kluc, nastavenie_stroja(h, kluc, id))}
        spolocne = ciel & {m for u in pouzite for m in _miesta(h, u, strom)}
        spolocne |= ciel & {"server localhost", "server 127.0.0.1", "server ::1"}
        return [Zistenie(
            not spolocne,
            "Zálohy sú na inom mieste než disky strojov." if not spolocne
            else f"Zálohy by boli na tom istom mieste ako stroje ({', '.join(sorted(spolocne))}). "
                 f"Pri jeho poruche by ste prišli o oboje.",
            "Ak má byť záloha na USB disku, skontrolujte, či je pripojený. Inak vyberte iný disk alebo sieťový disk "
            "a jeho názov zapíšte do instalacia.json.", CLOVEK)]

    def _over_vek(self, h, zal, stroje) -> list:
        zoznam, teraz, z = _zoznam_zaloh(h, zal["ulozisko"]), self.cas(), []
        for kluc, id in stroje.items():
            zalohy = zalohy_stroja(zoznam, kluc, id)
            vek = teraz - int(zalohy[0]["ctime"]) if zalohy else None
            # Čas z budúcnosti znamená zlé hodiny, taká záloha by vyzerala čerstvá navždy.
            ok = vek is not None and -3600 <= vek <= MAX_VEK_ZALOHY
            co = f"Stroj {k01.MENA[kluc]} "
            if vek is None:
                co += "ešte nemá zálohu."
            elif vek < -3600:
                co += "má zálohu s časom v budúcnosti."
            else:
                co += f"má zálohu starú {vek / 3600:.0f} h" + ("." if ok else ", má byť najviac 26 h.")
            z.append(Zistenie(ok, co, f"Záloha sa robí sama každý deň o {zal['cas']}. Hneď ju spustíte v Proxmoxe: "
                                      f"Datacenter, Backup, označte úlohu, Run now. Ak chýba opakovane, pozrite tam "
                                      f"jej posledný výpis a hodiny počítača.", CLOVEK if vek is None else ""))
        return z

    def _over_skusku(self, h, zal, stroje) -> list:
        s = nacitaj_stav(h).get("skuska")
        if not s:
            je = zalohy_stroja(_zoznam_zaloh(h, zal["ulozisko"]), "mozog", stroje["mozog"])
            return [Zistenie(False, "Obnova zo zálohy ešte nebola vyskúšaná.",
                             RADA_SKUSKA if je else f"Najprv musí vzniknúť prvá záloha. Potom: {RADA_SKUSKA}",
                             "" if je else CLOVEK)]
        if not s["ok"]:
            return [Zistenie(False, f"Posledná skúška obnovy neprešla: {s['preco']}", RADA_SKUSKA)]
        if self.cas() - s["cas"] > MAX_VEK_SKUSKY:
            return [Zistenie(False, "Skúška obnovy je staršia než 90 dní.", RADA_SKUSKA)]
        return [Zistenie(True, "Obnova zo zálohy je vyskúšaná za posledných 90 dní, databáza aj trezor fungovali."),
                Zistenie(True, KTO_MA_ZALOHU)]

    # --- vykonanie (opakovateľné) --------------------------------------------

    def sprav(self, k) -> None:
        zal, h = k.nastavenie.get("zalohy"), k.stroje["hostitel"]
        if not zal:
            return                                  # čo treba vybrať alebo že je záloha odložená, povie kontrola po kroku
        stroje = nase_stroje(h)
        for z in self._over_ulozisko(h, zal, stroje) + self._over_disk(h, zal, stroje):
            if not z.ok:
                raise ChybaZalohy(f"{z.co} Nič sa nezmenilo. {z.rada}")
        uloha, zelana = nasa_uloha(h), zelana_uloha(zal, stroje)
        self._prevezmi_ulozisko(h, zal, stroje)
        self._nasad_jednotku(h)                     # skôr než úloha, aby žiadna záloha nebežala bez nej
        volby = [c for pole, hodnota in zelana.items() for c in (f"--{pole}", hodnota)]
        if uloha is None:
            h.spusti(["pvesh", "create", "/cluster/backup", *volby])
            k.zapis(f"Denná záloha je nastavená na {zal['cas']} do úložiska {zal['ulozisko']}.")
        elif rozdiely_ulohy(uloha, zelana):
            nadbytocne = _nadbytocne(uloha)
            h.spusti(["pvesh", "set", f"/cluster/backup/{uloha['id']}", *volby,
                      *(["--delete", ",".join(nadbytocne)] if nadbytocne else [])])
            k.zapis("Úloha dennej zálohy je zosúladená s nastavením.")
        if nacitaj_stav(h).get("odlozena"):
            zapis_stav(h, odlozena=None)
        mozog, cas = k.stroje.get("mozog"), f"{zal['cas']}\n"
        if mozog is not None and _citaj_alebo(mozog, ZALOHA_OD) != cas:
            mozog.zapis(ZALOHA_OD, cas, prava=0o644)
        k.zapis(KTO_MA_ZALOHU)

    @staticmethod
    def _nasad_jednotku(h) -> None:
        zmena = nahrad_subor(h, JEDNOTKA_V_REPO, JEDNOTKA_CESTA, 0o644)
        if zmena:
            h.spusti(["systemctl", "daemon-reload"])
        if h.spusti(["systemctl", "is-enabled", JEDNOTKA], over=False, cita=True).text.strip() != "enabled":
            h.spusti(["systemctl", "enable", JEDNOTKA])
        # Kým nie je spustená, systém jej pred reštartom počítača nedá čakať na zálohu.
        if zmena or h.spusti(["systemctl", "is-active", JEDNOTKA], over=False, cita=True).text.strip() != "active":
            h.spusti(["systemctl", "restart", JEDNOTKA], cas=900)

    # --- odloženie ------------------------------------------------------------

    def odloz(self, k) -> int:
        """Človek zatiaľ nemá kam zálohovať a vie, čo mu hrozí. Vráti 0, alebo 1, keď je miesto vybrané."""
        if zal := k.nastavenie.get("zalohy"):
            k.zapis(f"Miesto zálohy je vybrané, úložisko {zal['ulozisko']}. Nie je čo odkladať. {RADA_KROK}")
            return 1
        if not odlozena(k):
            zapis_stav(k.stroje["hostitel"], odlozena=int(self.cas()))
        k.zapis(f"Záloha je odložená. {BEZ_ZALOHY} {RADA_POKRACUJ}")
        return 0

    def pokracuj(self, k) -> int:
        """Zruší odloženie. Ak miesto zálohy ešte nie je vybrané, povie, ako ho vybrať."""
        zapis_stav(k.stroje["hostitel"], odlozena=None)
        k.zapis("Odloženie zálohy je zrušené. " + (RADA_KROK if k.nastavenie.get("zalohy") else f"{VYBER} {RADA_VYBER}"))
        return 0

    def _prevezmi_ulozisko(self, h, zal, stroje) -> None:
        """Držanie maže staré zálohy podľa čísla stroja. Zálohy spred nás by zmazalo tiež, preto rozhodne človek."""
        nase = {"ulozisko": zal["ulozisko"], "cisla": list(stroje.values())}
        if nacitaj_stav(h).get("uloha") == nase:
            return
        zoznam = _zoznam_zaloh(h, zal["ulozisko"])
        stare = [z["volid"] for kluc, id in stroje.items() for z in zalohy_stroja(zoznam, kluc, id)
                 if str(z.get("protected") or "0") in ("0", "false")]
        if stare:
            raise ChybaZalohy(
                f"Na úložisku {zal['ulozisko']} už sú staršie zálohy strojov s rovnakými číslami ({len(stare)}, "
                f"napríklad {stare[0]}). Denná záloha by ich časom zmazala, preto sa nič nenastavilo. V Proxmoxe "
                f"ich otvorte v záložke Backups toho úložiska a zapnite im Change Protection, alebo zmažte tie, "
                f"ktoré už nechcete. Potom krok zopakujte."
            )
        zapis_stav(h, uloha=nase)

    # --- skúška obnovy -------------------------------------------------------

    def skus_obnovu(self, k) -> int:
        """Obnoví zálohu stroja mozog nabok a overí ju. Vráti 0 = prešla, 1 = neprešla, 3 = treba človeka."""
        zal = k.nastavenie.get("zalohy")
        if not zal:
            k.zapis(f"{VYBER} {RADA_VYBER}")
            return 3
        with _jedina_skuska():
            return self._skus_obnovu(k, k.stroje["hostitel"], zal)

    def _skus_obnovu(self, k, h, zal) -> int:
        if not self._uprac(k, h):
            return 1
        stroje = nase_stroje(h)
        zalohy = zalohy_stroja(_zoznam_zaloh(h, zal["ulozisko"]), "mozog", stroje["mozog"])
        if not zalohy:
            raise ChybaZalohy(f"Stroj {k01.MENA['mozog']} ešte nemá zálohu. Počkajte na prvú nočnú zálohu alebo ju "
                              f"spustite v Proxmoxe: Datacenter, Backup, Run now.")
        volid = zalohy[0]["volid"]
        povodny = nastavenie_stroja(h, "mozog", stroje["mozog"])
        ulozisko = povodny.get("rootfs", "").split(":")[0]
        self._over_kapacitu(h, stroje["mozog"], ulozisko)
        id = k01.KROK._dalsie_id(h)
        zapis_stav(h, docasny=id)            # číslo skôr než stroj, aby ho našiel aj beh po výpadku
        upratane = False
        k.zapis(f"Obnovujem zálohu {volid} ako dočasný stroj {id} bez siete. Trvá to niekoľko minút.")
        try:
            self._obnov(h, id, volid, ulozisko, povodny)
            zle = self._over_obnoveny(Kontajner(h, id))
        except ChybaPrikazu as e:
            zle = [str(e)]
        finally:
            upratane = self._uprac(k, h)
        zapis_stav(h, skuska={"cas": int(self.cas()), "ok": not zle, "zaloha": volid, "preco": " ".join(zle)})
        k.zapis(f"Skúška obnovy neprešla: {' '.join(zle)}" if zle
                else f"Skúška obnovy prešla: databáza beží a trezor sa naplnil. {KTO_MA_ZALOHU}")
        return 0 if not zle and upratane else 1

    def _over_kapacitu(self, h, id_mozog: int, ulozisko: str) -> None:
        """Skúška nesmie bežiacej domácnosti zobrať miesto na disku ani pamäť."""
        pouzite = volne_bajty(Kontajner(h, id_mozog).spusti(["df", "-B1", "--output=used", "/"], cita=True).text)
        u = rozbor_ulozisk(h.spusti(["pvesm", "status"], cita=True).text).get(ulozisko)
        if not pouzite or not u or not u["aktivne"]:
            raise ChybaZalohy("Nedá sa zistiť, či je na skúšku obnovy dosť miesta. Nič sa nespustilo.")
        if (u["volne"] - pouzite // 1024) * 100 < u["celkom"] * MIN_VOLNE_PERCENT:
            raise ChybaZalohy(f"Na úložisku {ulozisko} nie je na skúšku obnovy dosť miesta, treba asi "
                              f"{pouzite / 1024 ** 3:.0f} GB a k tomu rezervu. Nič sa nespustilo.")
        m = re.search(r"^MemAvailable:\s+(\d+)", h.citaj("/proc/meminfo").decode("utf-8", "replace"), re.M)
        if not m or int(m[1]) // 1024 < PAMAT_SKUSKY_MB + REZERVA_PAMATE_MB:
            raise ChybaZalohy(f"Počítač nemá na skúšku obnovy voľné {(PAMAT_SKUSKY_MB + REZERVA_PAMATE_MB) // 1024} GB "
                              f"pamäte. Nič sa nespustilo. Skúste to, keď bude menej vyťažený.")

    def _obnov(self, h, id: int, volid: str, ulozisko: str, povodny: dict) -> None:
        h.spusti(["pct", "restore", str(id), volid, "--storage", ulozisko, "--hostname", SKUSKA, "--tags", SKUSKA,
                  "--unprivileged", povodny.get("unprivileged", "0"), "--onboot", "0", "--protection", "0",
                  "--cores", "2", "--memory", str(PAMAT_SKUSKY_MB), "--swap", "512"], cas=4 * 3600)
        prikaz = ["pct", "config", str(id)]
        karty = {p: c for p, c in k01.rozbor_nastavenia(h.spusti(prikaz, cita=True).text).items()
                 if re.fullmatch(r"net\d+", p)}
        if karty:
            h.spusti(["pct", "set", str(id), *(c for p, net in karty.items() for c in (f"--{p}", siet_bez_spojenia(net)))])
        # Druhá asistentka v sieti by ovládala dom. Bez dôkazu, že je odpojená, sa stroj nespustí.
        n = k01.rozbor_nastavenia(h.spusti(prikaz, cita=True).text)
        if not je_skusobny(n) or any("link_down=1" not in c.split(",") for p, c in n.items() if re.fullmatch(r"net\d+", p)):
            raise ChybaZalohy(f"Dočasný stroj {id} nemá značku skúšky alebo odpojenú sieť, preto sa nespustil.")
        h.spusti(["pct", "start", str(id)], cas=300)

    def _over_obnoveny(self, s) -> list:
        def aktivna(sluzba):
            return s.spusti(["systemctl", "is-active", sluzba], over=False, cita=True).text.strip() == "active"
        for pokus in range(POKUSY):
            if aktivna("mariadb") and aktivna(JEDNOTKA_MENO):
                break
            if pokus < POKUSY - 1:
                self.cakaj(PAUZA)
        zle = []
        out = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"], over=False, cita=True)
        if out.kod != 0 or not schema_verzie(out.text):
            zle.append("Databáza v obnovenom stroji nebeží alebo je prázdna.")
        if s.spusti(["test", "-f", KLUC], over=False, cita=True).kod != 0:
            zle.append("V zálohe nie je kľúč trezora, heslá by sa dali obnoviť len obnovovacím kódom.")
        elif not aktivna(JEDNOTKA_MENO) or self._chybajuce_tajomstva(s):
            zle.append("Trezor v obnovenom stroji sa nenaplnil.")
        return zle

    def _chybajuce_tajomstva(self, s) -> list:
        """Mapa je zo zálohy, lebo po aktualizácii môže byť v repozitári novšia."""
        try:
            mapa = json.loads(s.citaj(MAPA_NA_STROJI))
        except ValueError:
            return [MAPA_NA_STROJI]
        subory = rozbor_modov(s.spusti(["find", RUN_ADRESAR, "-maxdepth", "1", "-type", "f", "-printf", "%m %p\n"],
                                       over=False, cita=True).text)
        return [m for m in povinne_subory(mapa) if f"{RUN_ADRESAR}/{m}" not in subory]

    def _uprac(self, k, h) -> bool:
        """Zmaže dočasný stroj skúšky, keď sedí zapísané číslo aj značka. Vráti, či je upratané."""
        id = nacitaj_stav(h).get("docasny")
        if id is None:
            return True
        v = h.spusti(["pct", "config", str(id)], over=False, cita=True)
        if v.kod != 0 and "does not exist" not in v.chyba:
            k.zapis(f"Nedá sa zistiť, či dočasný stroj {id} ešte existuje: {v.chyba.strip()} Skúste to znova.")
            return False
        nastavenie = k01.rozbor_nastavenia(v.text) if v.kod == 0 else {}
        if "lock" in nastavenie:
            k.zapis(f"Stroj {id} zo skúšky obnovy je v Proxmoxe zamknutý ({nastavenie['lock']}). Ak na ňom už nebeží "
                    f"žiadna úloha, zmažte ho tam a skúšku zopakujte.")
            return False
        if v.kod == 0 and je_skusobny(nastavenie):
            try:
                if "running" in h.spusti(["pct", "status", str(id)], cita=True).text:
                    h.spusti(["pct", "stop", str(id)], cas=300)
                h.spusti(["pct", "destroy", str(id), "--destroy-unreferenced-disks", "0"], cas=600)
            except ChybaPrikazu as e:
                k.zapis(f"Dočasný stroj {id} sa nepodarilo zmazať: {e} Ďalšia skúška to zopakuje.")
                return False
        elif v.kod == 0:
            k.zapis(f"Stroj {id} nemá značku skúšky obnovy, preto sa nezmazal. Ak je to jej zvyšok, zmažte ho v Proxmoxe.")
        zapis_stav(h, docasny=None)
        return True


KROK = Zalohy()
