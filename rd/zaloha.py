"""Snímky všetkých troch strojov pre aktualizácie, stroje zamknuté po prerušenej zálohe a záloha domácnosti v domácej skupine.

Pracuje len so strojmi zo stroje.json, ktoré majú našu značku, a len so snímkami s naším popisom.
Pred každou zmenou sa najprv overia všetky tri stroje, aby domácnosť nezostala napoly vrátená.

  zdvihni(k)               odomkne a zapne stroje, ktoré výpadok prúdu nechal zamknuté uprostred zálohy
  uprac_rozpisane(k, cas)  zmaže súbory, ktoré výpadok prúdu nechal rozpísané v priečinku záloh
  pockaj_na_zalohu(k)      kým beží záloha, snímka ani reštart počítača nesmú začať
  zaloha_do_skupiny(k)     zašifrovaná databáza a profil pre dva iné domy skupiny, hneď skúšobne prečítaná
  zacni_obnovu(k, kod)     nový počítač po kroku 04-ha: zapne sieť, zadá kód a začne takú zálohu sťahovať
  obnov_zo_skupiny(k)      obnoví z nej domácnosť, bez centrály; existujúcu neprepíše
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import time

from rd import skupina as S
from rd.kroky import k01_stroje as k01
from rd.kroky import k14_siet as k14
from rd.kroky.k02_mozog import REPO, schema_verzie
from rd.kroky.k03_trezor import KLUC, rozbor_zoznam
from rd.kroky.k06_domacnost import PROFIL
from rd.stroj import ChybaPrikazu, Stroj, Vystup, zapni

STAV_SUBOR = "/var/lib/redimo-domov/zalohy.json"
POPIS_SNIMKY = "redimo-domov"                # podľa popisu spoznáme vlastnú snímku
MENO_SNIMKY = re.compile(r"rd-[a-z0-9-]{1,37}")          # Proxmox dovolí najviac 40 znakov
MIN_VOLNE_PERCENT = 15
NASTROJ = {"ha": "qm", "mozog": "pct", "agenti": "pct"}
CESTA_API = {"ha": "qemu", "mozog": "lxc", "agenti": "lxc"}
DISK_VM = re.compile(r"(?:scsi|sata|virtio|ide|efidisk|tpmstate)\d+")
DISK_CT = re.compile(r"rootfs|mp\d+")
CAS_SNIMKY = 1800
SNIMKA_PROXMOXU = "vzdump"                   # dočasná snímka nočnej zálohy, volá ju tak sám Proxmox
CAKANIE_ZALOHY, PAUZA_ZALOHY = 3600, 30     # sekundy: najviac hodinu, potom to treba povedať človeku
VEK_ROZPISANEJ = 24 * 3600                  # sekundy, mladší súbor môže ešte niekomu patriť
# Mená, ktoré dáva Proxmox zálohe, kým ju píše. Hotová sa volá .vma.zst alebo .tar.zst.
ROZPISANA = re.compile(r"vzdump-(qemu|lxc)-(\d+)-\d{4}_\d\d_\d\d-\d\d_\d\d_\d\d\.(vma\.dat|tar\.dat|tmp)", re.ASCII)
DRUH_ROZPISANEJ = {("qemu", "vma.dat"): "f", ("lxc", "tar.dat"): "f", ("qemu", "tmp"): "d", ("lxc", "tmp"): "d"}
CAKANIE_RESTARTU = 1500                     # po polhodine systém reštart vynúti (JobTimeoutSec v reboot.target)


class ChybaZalohy(ChybaPrikazu):
    """Záloha, snímka alebo obnova sa nedá dokončiť; správa hovorí prečo a čo ďalej."""


# --- čisté rozbory ----------------------------------------------------------

def rozbor_ulozisk(text: str) -> dict:
    """Úložiská z `pvesm status`: meno -> typ, aktivne, celkom a volne v KiB."""
    vysledok = {}
    for riadok in text.splitlines():
        c = riadok.split()
        if len(c) >= 6 and c[3].isdigit() and c[5].isdigit():
            vysledok[c[0]] = {"typ": c[1], "aktivne": c[2] == "active", "celkom": int(c[3]), "volne": int(c[5])}
    return vysledok


def uloziska_diskov(kluc: str, nastavenie: dict) -> set:
    """Mená úložísk, na ktorých má stroj disky; vložené CD a priečinky hostiteľa sa nepočítajú."""
    vzor = DISK_VM if kluc == "ha" else DISK_CT
    return {h.split(":", 1)[0] for pole, h in nastavenie.items()
            if vzor.fullmatch(pole) and ":" in h.split(",")[0] and not h.startswith("/")
            and "media=cdrom" not in h}


# --- spoločné čítanie --------------------------------------------------------

def pvesh(h: Stroj, cesta: str, *volby):
    """Odpoveď Proxmoxu ako údaje. Nečitateľná odpoveď je chyba, nikdy nie „nič tam nie je“."""
    text = h.spusti(["pvesh", "get", cesta, *volby, "--output-format", "json"], cita=True).text
    try:
        return json.loads(text)
    except ValueError:
        raise ChybaZalohy(f"Proxmox vrátil na {cesta} nečitateľnú odpoveď. Skúste to znova.") from None


def pvesh_zoznam(h: Stroj, cesta: str, *volby) -> list:
    data = pvesh(h, cesta, *volby)
    if not isinstance(data, list):
        raise ChybaZalohy(f"Proxmox nevrátil na {cesta} zoznam. Skúste to znova.")
    return data


def nase_stroje(h: Stroj) -> dict:
    """Čísla našich troch strojov. Musia sedieť meno, značka, druh aj zapísané číslo."""
    try:
        existujuce = k01.KROK._existujuce(h)
    except k01.ChybaStroje as e:
        raise ChybaZalohy(str(e)) from None
    cisla = {kluc: existujuce[meno]["vmid"] for kluc, meno in k01.MENA.items() if meno in existujuce}
    ocakavane = {kluc: {"id": id, "druh": k01.DRUHY[kluc]} for kluc, id in cisla.items()}
    if set(cisla) != set(k01.PORADIE) or k01.KROK._zapisane(h) != ocakavane:
        raise ChybaZalohy(
            f"Stroje domácnosti nie sú všetky tri alebo ich čísla nesedia s {k01.STROJE_SUBOR}. "
            f"Nič sa nezmenilo. Spustite krok 01-stroje a potom to zopakujte."
        )
    return {kluc: cisla[kluc] for kluc in k01.PORADIE}


def nastavenie_stroja(h: Stroj, kluc: str, id: int) -> dict:
    return k01.rozbor_nastavenia(h.spusti([NASTROJ[kluc], "config", str(id)], cita=True).text)


def nacitaj_stav(h: Stroj) -> dict:
    """Vlastné záznamy o zálohách. Poškodený súbor je chyba, lebo nesie číslo skúšobného stroja."""
    try:
        data = json.loads(h.citaj(STAV_SUBOR).decode("utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        raise ChybaZalohy(f"Súbor {STAV_SUBOR} sa nedá prečítať. Pozrite ho a poškodený premenujte.")
    return data


def zapis_stav(h: Stroj, **zmeny) -> None:
    """Zmení len uvedené záznamy; hodnota None záznam odstráni."""
    stav = {**nacitaj_stav(h), **zmeny}
    stav = {kluc: hodnota for kluc, hodnota in stav.items() if hodnota is not None}
    h.spusti(["mkdir", "-p", os.path.dirname(STAV_SUBOR)])
    h.zapis(STAV_SUBOR, json.dumps(stav, ensure_ascii=False, indent=2) + "\n")


# --- kontroly pred zmenou ----------------------------------------------------

def _priprav(k, meno: str) -> tuple:
    if not isinstance(meno, str) or not MENO_SNIMKY.fullmatch(meno):
        raise ChybaZalohy(f"Meno snímky {meno!r} nie je platné. Má tvar rd-text, v texte len malé písmená "
                          f"bez diakritiky, číslice a pomlčky, spolu najviac 40 znakov.")
    h = k.stroje["hostitel"]
    return h, nase_stroje(h)


def _snimky(h: Stroj, kluc: str, id: int) -> dict:
    zoznam = pvesh_zoznam(h, f"/nodes/localhost/{CESTA_API[kluc]}/{id}/snapshot")
    return {s["name"]: s for s in zoznam if s.get("name") not in (None, "current")}


def _je_nasa(snimka: dict) -> bool:
    return str(snimka.get("description", "")).strip() == POPIS_SNIMKY


def _over_vlastnictvo(snimky: dict, meno: str) -> None:
    cudzie = [k01.MENA[kluc] for kluc, s in snimky.items() if meno in s and not _je_nasa(s[meno])]
    if cudzie:
        raise ChybaZalohy(f"Snímku {meno} na stroji {', '.join(cudzie)} nevytvorilo Redimo Domov. Nič sa nezmenilo.")


def _bezi(h: Stroj, *volby: str) -> bool:
    return any(not u.get("endtime") for u in pvesh_zoznam(h, "/nodes/localhost/tasks", *volby, "--source", "active"))


def bezi_zaloha(h: Stroj) -> bool:
    return _bezi(h, "--typefilter", "vzdump")


def _bezi_uloha(h: Stroj, id: int) -> bool:
    """Jedna úloha zálohuje viac strojov, preto ju Proxmox pri čísle stroja neukáže a treba sa na ňu pýtať zvlášť."""
    return _bezi(h, "--vmid", str(id)) or bezi_zaloha(h)


def pockaj_na_zalohu(k, najviac: int | None = None) -> bool:
    """Kým beží záloha, stroje sú zamknuté a reštart by ich zamknuté nechal. False znamená, že beží aj po čakaní."""
    h, najviac = k.stroje["hostitel"], CAKANIE_ZALOHY if najviac is None else najviac
    koniec = time.monotonic() + najviac
    if not bezi_zaloha(h):
        return True
    k.zapis(f"Beží záloha strojov. Počkám, kým skončí, najviac {najviac // 60} minút.")
    while time.monotonic() < koniec:
        time.sleep(PAUZA_ZALOHY)
        if not bezi_zaloha(h):
            return True
    return False


def _pred_zmenou(k) -> None:
    if not pockaj_na_zalohu(k):
        raise ChybaZalohy("Záloha strojov beží už vyše hodiny, preto sa nič nezmenilo. Pozrite ju v Proxmoxe, a keď skončí, "
                          "zopakujte to.")


def _over_zamky(h: Stroj, stroje: dict, vratenie: str | None = None) -> list:
    """Vráti stroje, ktoré ostali zamknuté po našom prerušenom vrátení. Iný zámok je chyba."""
    nase = []
    for kluc, id in stroje.items():
        zamok = nastavenie_stroja(h, kluc, id).get("lock")
        if not zamok:
            continue
        if zamok == "rollback" and not _bezi_uloha(h, id) and vratenie and nacitaj_stav(h).get("vratenie") == vratenie:
            nase.append(kluc)
            continue
        raise ChybaZalohy(
            f"Stroj {k01.MENA[kluc]} je v Proxmoxe práve zamknutý ({zamok}), napríklad kvôli zálohe. Nič sa "
            f"nezmenilo. Počkajte, kým úloha v Proxmoxe skončí, a zopakujte to."
        )
    return nase


def _over_uloziska(h: Stroj, stroje: dict) -> None:
    for kluc, id in stroje.items():
        vie = pvesh(h, f"/nodes/localhost/{CESTA_API[kluc]}/{id}/feature", "--feature", "snapshot")
        if not isinstance(vie, dict) or str(vie.get("hasFeature") or "0") in ("0", "false"):
            raise ChybaZalohy(
                f"Úložisko stroja {k01.MENA[kluc]} nevie robiť snímky. Nič sa nezmenilo. Presuňte jeho disk "
                f"v Proxmoxe na úložisko typu LVM-Thin alebo ZFS."
            )
    stav = rozbor_ulozisk(h.spusti(["pvesm", "status"], cita=True).text)
    for ulozisko in sorted({u for kluc, id in stroje.items()
                            for u in uloziska_diskov(kluc, nastavenie_stroja(h, kluc, id))}):
        u = stav.get(ulozisko)
        if u is None or not u["aktivne"] or not u["celkom"]:
            raise ChybaZalohy(f"Úložisko {ulozisko}, na ktorom sú stroje, nie je dostupné. Nič sa nezmenilo.")
        if u["volne"] * 100 < u["celkom"] * MIN_VOLNE_PERCENT:
            raise ChybaZalohy(
                f"Na úložisku {ulozisko} je voľných len {u['volne'] * 100 // u['celkom']} % miesta, na snímku treba "
                f"aspoň {MIN_VOLNE_PERCENT} %. Nič sa nezmenilo. Uvoľnite miesto a zopakujte to."
            )


def _over_najnovsiu(h: Stroj, stroje: dict, snimky: dict, meno: str) -> None:
    """ZFS sa vie vrátiť len na najnovšiu snímku; zistiť to treba skôr, než sa vráti prvý stroj."""
    stav = rozbor_ulozisk(h.spusti(["pvesm", "status"], cita=True).text)
    for kluc, id in stroje.items():
        disky = uloziska_diskov(kluc, nastavenie_stroja(h, kluc, id))
        if not any(stav.get(u, {}).get("typ") == "zfspool" for u in disky):
            continue
        cas = int(snimky[kluc][meno].get("snaptime") or 0)
        novsie = sorted(n for n, s in snimky[kluc].items() if int(s.get("snaptime") or 0) > cas)
        if novsie:
            raise ChybaZalohy(
                f"Stroj {k01.MENA[kluc]} má novšie snímky ({', '.join(novsie)}) a ZFS sa cez ne nevie vrátiť. "
                f"Nič sa nezmenilo. Ak ich už netreba, zmažte ich v Proxmoxe a zopakujte to."
            )


# --- zmeny -------------------------------------------------------------------

def _odstran(h: Stroj, stroje: dict, meno: str) -> list:
    """Zmaže našu snímku z uvedených strojov; vráti mená strojov, na ktorých sa to nepodarilo."""
    zostalo = []
    for kluc, id in stroje.items():
        try:
            s = _snimky(h, kluc, id).get(meno)
            if s is not None and _je_nasa(s):
                # Nedokončená snímka nemusí byť na všetkých diskoch. Bez --force by sa záznam o nej zmazať nedal.
                nasilu = ["--force", "1"] if s.get("snapstate") else []
                h.spusti([NASTROJ[kluc], "delsnapshot", str(id), meno, *nasilu], cas=CAS_SNIMKY)
        except ChybaPrikazu:
            zostalo.append(k01.MENA[kluc])
    return zostalo


def _spusti_stroje(h: Stroj, stroje: dict) -> list:
    """Spustí, čo nebeží; vráti mená strojov, ktoré sa spustiť nepodarilo."""
    nebezia = []
    for kluc, id in stroje.items():
        try:
            if "running" not in h.spusti([NASTROJ[kluc], "status", str(id)], cita=True).text:
                zapni(h, NASTROJ[kluc], id)
        except ChybaPrikazu:
            nebezia.append(k01.MENA[kluc])
    return nebezia


def snimka(k, meno: str) -> None:
    """Vytvorí snímku všetkých troch strojov. Pri neúspechu nenechá žiadnu a vyhodí ChybaZalohy."""
    h, stroje = _priprav(k, meno)
    if any(meno in _snimky(h, kluc, id) for kluc, id in stroje.items()):
        raise ChybaZalohy(f"Snímka {meno} už existuje. Nič sa nezmenilo. Zvoľte iné meno, alebo ju najprv zmažte.")
    _pred_zmenou(k)
    _over_zamky(h, stroje)
    _over_uloziska(h, stroje)
    skusane = {}
    try:
        for kluc, id in stroje.items():
            skusane[kluc] = id
            h.spusti([NASTROJ[kluc], "snapshot", str(id), meno, "--description", POPIS_SNIMKY], cas=CAS_SNIMKY)
    except BaseException as e:
        zostalo = _odstran(h, skusane, meno)
        if not isinstance(e, ChybaPrikazu):
            raise
        raise ChybaZalohy(
            f"Snímka {meno} sa nepodarila: {e} " + (
                f"Zostala na stroji {', '.join(zostalo)}, zmažte ju v Proxmoxe v záložke Snapshots."
                if zostalo else "Rozrobené snímky sú zmazané, stroje bežia ďalej.")
        ) from None


def vrat_snimku(k, meno: str) -> None:
    """Vráti všetky tri stroje na snímku a spustí ich. Prerušené vrátenie sa dá zopakovať."""
    h, stroje = _priprav(k, meno)
    snimky = {kluc: _snimky(h, kluc, id) for kluc, id in stroje.items()}
    chyba = [k01.MENA[kluc] for kluc, s in snimky.items() if meno not in s or s[meno].get("snapstate")]
    if chyba:
        raise ChybaZalohy(f"Snímka {meno} na stroji {', '.join(chyba)} chýba alebo nie je celá. Nič sa nezmenilo.")
    _over_vlastnictvo(snimky, meno)
    _over_najnovsiu(h, stroje, snimky, meno)
    _pred_zmenou(k)
    zamknute = _over_zamky(h, stroje, vratenie=meno)
    zapis_stav(h, vratenie=meno)
    try:
        for kluc in zamknute:
            h.spusti([NASTROJ[kluc], "unlock", str(stroje[kluc])])
        for kluc, id in stroje.items():
            h.spusti([NASTROJ[kluc], "rollback", str(id), meno], cas=CAS_SNIMKY)
    except ChybaPrikazu as e:
        # Dom nesmie zostať vypnutý, kým niekto príde na príčinu. Snímky ostávajú, vrátenie sa dá zopakovať.
        _spusti_stroje(h, stroje)
        raise ChybaZalohy(f"Vrátenie na snímku {meno} sa nedokončilo: {e} Snímky zostali, vrátenie zopakujte.") from None
    nebezia = _spusti_stroje(h, stroje)
    if nebezia:
        raise ChybaZalohy(f"Stroje sú vrátené na snímku {meno}, ale nespustil sa {', '.join(nebezia)}. "
                          f"Vrátenie zopakujte alebo ho spustite v Proxmoxe.")
    zapis_stav(h, vratenie=None)


def _odomkni_prerusene(h: Stroj, stroje: dict, snimky: dict, meno: str) -> dict:
    """Výpadok prúdu uprostred snímky alebo jej mazania nechá stroj zamknutý a Proxmox ho po štarte počítača nezapne. Odomkne len
    stroj, na ktorom je rozrobená práve táto naša snímka a žiadna úloha nebeží. Vráti odomknuté stroje."""
    odomknute = {}
    for kluc, id in stroje.items():
        nasa, zamok = snimky[kluc].get(meno), nastavenie_stroja(h, kluc, id).get("lock")
        if nasa is None or not (zamok == "snapshot-delete" or zamok == "snapshot" and nasa.get("snapstate")):
            continue
        if not _bezi_uloha(h, id):
            h.spusti([NASTROJ[kluc], "unlock", str(id)])
            odomknute[kluc] = id
    return odomknute


def zmaz_snimku(k, meno: str) -> None:
    """Zmaže našu snímku zo všetkých troch strojov; kde už nie je, tam je hotovo. Stroj, ktorý výpadok prúdu nechal pri snímke
    zamknutý, odomkne a zapne."""
    h, stroje = _priprav(k, meno)
    snimky = {kluc: _snimky(h, kluc, id) for kluc, id in stroje.items()}
    _over_vlastnictvo(snimky, meno)
    odomknute = _odomkni_prerusene(h, stroje, snimky, meno)
    zostalo = _odstran(h, stroje, meno)
    if nebezia := _spusti_stroje(h, odomknute):
        raise ChybaZalohy(f"Po prerušenej snímke {meno} sa nespustil {', '.join(nebezia)}. Spustite ho v Proxmoxe.")
    if zostalo:
        raise ChybaZalohy(f"Snímku {meno} sa nepodarilo zmazať na stroji {', '.join(zostalo)}. Zopakujte to; ak to "
                          f"nepomôže, zmažte ju v Proxmoxe v záložke Snapshots.")


# --- stroje, ktoré výpadok prúdu nechal zamknuté ----------------------------------
# Keď sa počítač vypne uprostred zálohy, zámok na stroji ostane. Proxmox ho potom po štarte nezapne a nevezme ho ani ďalšia
# záloha, dom by teda stál, kým by niekto nevedel, čo zadať.

def _uvolni(h: Stroj, kluc: str, id: int) -> None:
    """Uvoľní zámok a zmaže dočasnú snímku Proxmoxu. Prerušená snímka nemusí byť na všetkých diskoch, vtedy sa zmaže aspoň záznam
    o nej. Keď nejde ani to, ostane: ďalšia záloha si ju odstráni sama a dom na ňu čakať nemá."""
    je = SNIMKA_PROXMOXU in _snimky(h, kluc, id)
    h.spusti([NASTROJ[kluc], "unlock", str(id)])
    for nasilu in ([], ["--force", "1"]) if je else ():
        if h.spusti([NASTROJ[kluc], "delsnapshot", str(id), SNIMKA_PROXMOXU, *nasilu], cas=CAS_SNIMKY, over=False).kod == 0:
            return
        h.spusti([NASTROJ[kluc], "unlock", str(id)], over=False)         # neúspešné mazanie stroj zamkne znova


def zdvihni(k) -> tuple[list, dict]:
    """Stroj zamknutý po prerušenej zálohe alebo snímke odomkne, a keď sa má zapínať s počítačom, zapne ho. Len keď na ňom nebeží
    žiadna práca. Našich snímok (tie uprace aktualizácia), vrátenia na snímku, presunu ani iných zámkov sa nedotkne.

    Vráti mená zdvihnutých strojov a {meno: prečo sa to nepodarilo}. Nočná kontrola to potom raz povie človeku."""
    h, hotove, zle = k.stroje["hostitel"], [], {}
    for kluc, id in nase_stroje(h).items():
        try:                                               # porucha jedného stroja nesmie nechať zamknuté ostatné
            nastavenie = nastavenie_stroja(h, kluc, id)
            # Poradie je dôležité: úloha je v zozname skôr, než stroj zamkne.
            if nastavenie.get("lock") not in k01.PRERUSENE_ZAMKY or _bezi_uloha(h, id):
                continue
            _uvolni(h, kluc, id)
            if nastavenie.get("onboot") == "1" and "running" not in h.spusti([NASTROJ[kluc], "status", str(id)], cita=True).text:
                zapni(h, NASTROJ[kluc], id)
            hotove.append(k01.MENA[kluc])
        except ChybaPrikazu as e:
            zle[k01.MENA[kluc]] = str(e)
    with contextlib.suppress(ChybaPrikazu, OSError):       # stroje bežia, aj keď sa to napríklad na plnom disku nedá zapísať
        if hotove:
            skor = (nacitaj_stav(h).get("zdvihnute") or {}).get("stroje", [])
            zapis_stav(h, zdvihnute={"cas": int(time.time()), "stroje": sorted({*skor, *hotove})})
    return hotove, zle


def opis_zdvihnutia(hotove: list, zle: dict) -> list:
    """Vety pre toho, kto príkaz spustil. Čo treba urobiť ručne, povie kontrola kroku 01-stroje."""
    vety = [f"Stroj {meno} ostal zamknutý po prerušenej zálohe. Je odomknutý." for meno in hotove]
    return vety + [f"Stroj {meno} sa po výpadku nepodarilo skontrolovať, odomknúť alebo zapnúť: {preco}" for meno, preco in zle.items()]


def zdvihni_potichu(k) -> None:
    """Pre hodinový beh a nočnú kontrolu. Po štarte to robí jednotka z kroku 12, no kým beží jeden z nich, čaká na ňu ona a dom,
    ktorý zálohu odložil, ju nemá vôbec."""
    with contextlib.suppress(ChybaPrikazu, OSError):
        for veta in opis_zdvihnutia(*zdvihni(k)):
            k.zapis(veta)


# --- súbory, ktoré výpadok prúdu nechal rozpísané ---------------------------------
# Proxmox ich nikdy nezmaže a ďalšia záloha má iné meno. Jeden má aj niekoľko GB, malý disk by časom zaplnili.

def rozpisane(vypis: str, stroje: dict, teraz: float) -> dict:
    """Z výpisu `druh čas meno`, oddeleného nulovým znakom, vyberie staré rozpísané zálohy našich strojov: meno -> druh, súbor `f`
    alebo priečinok `d`. Odkaz má druh iný, preto neprejde nikdy."""
    nase, najdene = {(CESTA_API[kluc], str(id)) for kluc, id in stroje.items()}, {}
    for zaznam in vypis.split("\0"):
        druh, _, zvysok = zaznam.partition(" ")
        cas, _, meno = zvysok.partition(" ")
        m = ROZPISANA.fullmatch(meno)
        if m and (m[1], m[2]) in nase and DRUH_ROZPISANEJ.get((m[1], m[3])) == druh and teraz - float(cas) > VEK_ROZPISANEJ:
            najdene[meno] = druh
    return najdene


def _priecinok_zaloh(h: Stroj, ulozisko: str) -> str | None:
    """Kam Proxmox na úložisku ukladá zálohy. None, keď nie je pripojené alebo priečinky nemá, napríklad Proxmox Backup Server."""
    stav = rozbor_ulozisk(h.spusti(["pvesm", "status"], over=False, cita=True).text)
    if not stav.get(ulozisko, {}).get("aktivne"):
        return None
    u = pvesh(h, f"/storage/{ulozisko}")
    if not str(u.get("path") or "").startswith("/"):
        return None
    ine = u.get("content-dirs") or {}                      # správca smie priečinok záloh premenovať
    if isinstance(ine, str):
        ine = dict(c.split("=", 1) for c in re.split(r"[,; ]+", ine) if "=" in c)
    return f"{u['path'].rstrip('/')}/{ine.get('backup', 'dump').strip('/')}"


def _zmaz_rozpisanu(h: Stroj, cesta: str, druh: str) -> int:
    """Vráti, koľko bajtov na disku zaberala."""
    bloky = h.spusti(["find", cesta, "-xdev", "-printf", "%b\\n"], cas=CAS_SNIMKY, over=False, cita=True).text.split()
    h.spusti(["rm", "-rf" if druh == "d" else "-f", "--one-file-system", "--", cesta], cas=CAS_SNIMKY)
    return 512 * sum(int(b) for b in bloky)


def _miesto(bajty: int) -> str:
    if bajty >= 1024 ** 3:
        return f"{bajty / 1024 ** 3:.1f} GB".replace(".", ",")
    return f"{bajty // 1024 ** 2} MB" if bajty >= 1024 ** 2 else "menej než 1 MB"


def _uprac_rozpisane(k, teraz: float) -> None:
    from rd.kroky.k12_zalohy import nasa_uloha              # krok 12 stojí na tomto súbore, hore by sa načítali do kruhu
    h = k.stroje["hostitel"]
    ulozisko = (nasa_uloha(h) or {}).get("storage")
    priecinok = _priecinok_zaloh(h, ulozisko) if ulozisko else None
    if priecinok is None:
        return
    stroje = nase_stroje(h)
    vypis = h.spusti(["find", priecinok, "-mindepth", "1", "-maxdepth", "1", "-name", "vzdump-*", "-printf", "%y %T@ %f\\0"],
                     over=False, cita=True).text             # priečinok vznikne až s prvou zálohou
    najdene = rozpisane(vypis, stroje, teraz)
    if not najdene or any(_bezi_uloha(h, id) for id in stroje.values()):
        return
    zmazane, uvolnene = 0, 0
    for meno, druh in sorted(najdene.items()):
        try:
            uvolnene += _zmaz_rozpisanu(h, f"{priecinok}/{meno}", druh)
            zmazane += 1
        except ChybaPrikazu as e:                           # jeden súbor, ktorý sa nedá zmazať, nezdrží ostatné
            k.zapis(f"Rozpísanú zálohu {meno} sa nepodarilo zmazať: {e}")
    if zmazane:
        k.zapis(f"Zvyšky záloh prerušených výpadkom sú zmazané ({zmazane}), na úložisku {ulozisko} sa uvoľnilo {_miesto(uvolnene)}.")


def uprac_rozpisane(k, teraz: float) -> None:
    """Pre nočnú kontrolu. Človeku nepíše a kontrola ide ďalej, nech sa tu stane čokoľvek."""
    try:
        _uprac_rozpisane(k, teraz)
    except Exception as e:
        k.zapis(f"Rozpísané zálohy sa nepodarilo upratať, ďalšia noc to skúsi znova: {e}")


def restartuje_sa(h: Stroj) -> bool:
    """Reštartuje sa práve celý počítač? Pri vypnutí nie: ten už môže bežať z batérie a hodinu čakať nesmie."""
    ulohy = h.spusti(["systemctl", "list-jobs", "--no-legend", "--no-pager"], over=False).text.split()
    return bool({"reboot.target", "kexec.target", "soft-reboot.target"} & set(ulohy))


# --- záloha domácnosti v domácej skupine ----------------------------------------
# Šifruje a posiela ju program skupiny na stroji mozog. Tu sa len pripraví obsah a po obnove vráti na miesto.

OBNOVA_ZACATA = "/var/lib/redimo-domov/obnova-zo-skupiny"
STARY_KOD = "KARDEA_STARY_OBNOVOVACI_KOD"        # papierový kód starého počítača, vloží ho človek v konzole stroja mozog
DOCASNY = re.compile(r"/var/tmp/redimo-zaloha\.[A-Za-z0-9]{10}")
# Heslá, prihlásenia a kľúče do zálohy nepatria ani zašifrované. Kópie iných domov a verejná sieť sa stiahnu znova.
BEZ_TABULIEK = ("trezor_domov", "trezor_domov_historia", "trezor_domov_audit", "portal_ucty", "portal_stare_tokeny",
                "portal_zariadenia", "hlasove_body", "skupina_nastavenie", "skupina_cudzie", "skupina_dorucene",
                "skupina_zalohy", "skupina_kusky", "skupina_ziadosti", "skupina_podpisy", "rd_schema", "aplikacia_zariadenia",
                "aplikacia_pozvanky", "aplikacia_priprava", "aplikacia_listiny", "aplikacia_ludia")
SAMA = "Domácnosť je sama, nie je v domácej skupine a nič navyše preto nebeží."
ZACINA = ("zaloz", "zadaj-kod", "obnov")             # po nich má služba skupiny čo robiť
CEZ_SIET = (*ZACINA, "pridaj", "odid", "odober", "vydaj-zalohu")
MENI = (*ZACINA, "pridaj", "odid", "zaloha-treba")   # po nich sa služba zapne alebo uprace; posledný spúšťa každá noc


def _mozog(k, treba_program: bool = True) -> Stroj:
    s = k.stroje.get("mozog")
    if s is None:
        raise ChybaZalohy("Stroj mozog nie je zapojený. Najprv dokončite krok 01-stroje.")
    if treba_program and s.spusti(["test", "-f", S.PROGRAM], over=False, cita=True).kod != 0:
        raise ChybaZalohy("Domáca skupina na stroji mozog ešte nie je nasadená. Najprv dokončite krok 14-siet.")
    return s


def program_skupiny(k, co: str, hodnota: str | None = None, *, vstup=None, cas=300) -> Vystup:
    """Spustí program skupiny na stroji mozog. Kód pozvánky ide len na vstupe, nikdy v príkaze."""
    try:
        s = _mozog(k)
    except ChybaZalohy:
        if co == "stav" and hodnota is None and k.stroje.get("mozog") is not None:
            return Vystup(0, f"{SAMA}\n", "")
        raise
    if co in CEZ_SIET:
        if s.spusti(["systemctl", "is-active", k14.SLUZBA], over=False, cita=True).text.strip() != "active":
            raise ChybaZalohy("Sieť domácností nebeží, domy by sa nemali ako spojiť. Pozrite bin/domov siet stav.")
    if co in ZACINA:
        S.priprav(s)
    pada = co == "stav" and S.pada(s)
    out = S.program(s, co, hodnota, vstup=vstup, cas=cas)
    if pada:
        return Vystup(out.kod, f"{out.text}{S.NEBEZI} {S.RADA}\n", out.chyba)
    if co in MENI:
        S.zosulad(s)
    return out


def _docasny_priecinok(s: Stroj) -> str:
    cesta = s.spusti(["mktemp", "-d", "/var/tmp/redimo-zaloha.XXXXXXXXXX"]).text.strip()      # vidí ho len správca stroja
    if not DOCASNY.fullmatch(cesta):
        raise ChybaZalohy("Na stroji mozog sa nepodarilo vytvoriť dočasný priečinok. Skontrolujte voľné miesto.")
    return cesta


def _tabulky_siete() -> list:
    """Čo sa zo siete stiahne znova. Vlastná skúsenosť s inými domami v nej nie je, preto ostáva v zálohe."""
    vsetky = re.findall(r"CREATE TABLE IF NOT EXISTS `(siet_\w+)`", (REPO / "schema" / "003_siet.sql").read_text(encoding="utf-8"))
    return [t for t in vsetky if t != "siet_skusenosti"]


def _priprav_tabulky(s: Stroj) -> None:
    """V zálohe sú aj tabuľky krokov, ktoré na novom počítači ešte neprebehli, napríklad podpory. Bez nich by sa vracanie databázy
    zastavilo v polovici."""
    verzie = schema_verzie(s.spusti(["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"], cita=True).text)
    for subor in sorted((REPO / "schema").glob("[0-9][0-9][0-9]_*.sql")):
        if int(subor.name[:3]) not in verzie:
            s.spusti(["mariadb", "kardea"], vstup=subor.read_text(encoding="utf-8"), cas=300)


def _vysledok(out) -> tuple:
    return out.kod, (out.text if out.kod in (0, 3) else out.chyba or out.text).strip()


def zaloha_do_skupiny(k) -> tuple:
    """Vráti (kód, veta). Nezašifrovaný obsah je na disku len počas behu a len pre správcu stroja."""
    s = _mozog(k)
    d = _docasny_priecinok(s)
    try:
        s.spusti(["mkdir", f"{d}/obsah"])
        s.spusti(["mariadb-dump", "--single-transaction", "--no-create-info", "--complete-insert", "--replace", "--skip-triggers",
                  f"--result-file={d}/obsah/databaza.sql",
                  *(f"--ignore-table=kardea.{t}" for t in (*BEZ_TABULIEK, *_tabulky_siete())), "kardea"], cas=CAS_SNIMKY)
        s.spusti(["cp", "-a", PROFIL, f"{d}/obsah/domacnost"])
        s.spusti(["tar", "-C", f"{d}/obsah", "-czf", f"{d}/zaloha.tgz", "databaza.sql", "domacnost"], cas=CAS_SNIMKY)
        return _vysledok(program_skupiny(k, "zaloha-uloz", f"{d}/zaloha.tgz", cas=CAS_SNIMKY))
    finally:
        s.spusti(["rm", "-rf", d], over=False)


def _over_prazdny(s: Stroj) -> None:
    """Obnova smie len na počítač bez domácnosti. Vlastnú prerušenú obnovu smie dokončiť."""
    if s.spusti(["test", "-f", OBNOVA_ZACATA], over=False, cita=True).kod == 0:
        return
    otazka = ["mariadb", "kardea", "-N", "-B", "-e", "SELECT COUNT(*) FROM skupina_listiny"]
    listin = s.spusti(otazka, over=False, cita=True).text.strip()           # pred nasadením siete tabuľka ešte nie je
    if listin not in ("", "0") or s.spusti(["test", "-e", f"{PROFIL}/domacnost.json"], over=False, cita=True).kod == 0:
        raise ChybaZalohy("Na tomto počítači už domácnosť je. Nič sa nezmenilo. Obnova zo skupiny je len pre nový počítač.")


def _over_pred_obnovou(k):
    s = _mozog(k, treba_program=False)
    if s.spusti(["test", "-f", KLUC], over=False, cita=True).kod != 0:
        raise ChybaZalohy("Počítač ešte nemá trezor. Najprv dokončite kroky 00 až 04, potom obnovu zopakujte.")
    obnoveny = s.spusti(["mariadb", "kardea", "-N", "-B", "-e", "SELECT COUNT(*) FROM skupina_nastavenie WHERE meno='obnovena'"],
                        over=False, cita=True).text.strip() == "1"
    if not obnoveny:                # obnovený počítač zadáva nový kód, keď ho správca nestihol do dňa potvrdiť
        _over_prazdny(s)
    return obnoveny


def zacni_obnovu(k, precitaj_kod, *, zamok=contextlib.nullcontext) -> tuple:
    """Kód platí len desať minút. Sieť pripravíme vopred a pri čakaní na kód necháme zámok voľný."""
    with zamok():
        obnoveny = _over_pred_obnovou(k)
        if treba_cloveka := k14.KROK.nasad_na_obnovu(k):
            return 3, treba_cloveka
    kod = precitaj_kod()
    with zamok():
        if _over_pred_obnovou(k) != obnoveny:
            return 3, "Stav obnovy sa zmenil. Skontrolujte bin/domov skupina stav a obnovu zopakujte."
        return _vysledok(program_skupiny(k, "obnov", vstup=kod))


def _odober_stary_kod(s: Stroj) -> None:
    """Papierový kód starého počítača už netreba, nový má vlastný."""
    if rozbor_zoznam(s.spusti([S.TREZOR, "zoznam"], cita=True).text).get(STARY_KOD):
        s.spusti([S.TREZOR, "odober", STARY_KOD])
        s.spusti([S.TREZOR, "napln"])


def obnov_zo_skupiny(k) -> tuple:
    """Vráti (kód, veta). Domácnosť potom platí, až keď správca v telefóne potvrdí nový počítač."""
    s = _mozog(k)
    _over_prazdny(s)
    s.spusti([S.TREZOR, "napln"])                    # papierový kód starého počítača, ak ho človek práve vložil
    d = _docasny_priecinok(s)
    try:
        kod, text = _vysledok(program_skupiny(k, "zaloha-rozbal", f"{d}/zaloha.tgz", cas=CAS_SNIMKY))
        dom = re.search(r"^dom (d_[a-z2-7]{20})$", text, re.M)
        if kod != 0 or dom is None:
            return kod or 1, text or "Zálohu sa nepodarilo otvoriť."
        s.spusti(["mkdir", "-p", f"{d}/obsah", os.path.dirname(OBNOVA_ZACATA), os.path.dirname(PROFIL)])
        s.spusti(["tar", "-C", f"{d}/obsah", "--no-same-owner", "-xzf", f"{d}/zaloha.tgz"], cas=CAS_SNIMKY)
        s.zapis(OBNOVA_ZACATA, "")
        _priprav_tabulky(s)
        s.spusti(["mariadb", "kardea", "-e", f"source {d}/obsah/databaza.sql"], cas=CAS_SNIMKY)
        s.spusti(["cp", "-aT", f"{d}/obsah/domacnost", PROFIL])
        s.spusti(["chown", "-R", "root:kardea", PROFIL])        # inak by ho služby domácnosti neprečítali
        kod, text = _vysledok(program_skupiny(k, "po-obnove", dom[1]))
        if kod == 3:
            s.spusti(["rm", "-f", OBNOVA_ZACATA])
            _odober_stary_kod(s)
            S.zosulad(s)
            text += ("\nHeslá a prístupy záloha neobsahuje, zadajte ich znova v krokoch, ktoré o ne požiadajú. "
                     "Ďalej pokračujte príkazom bin/domov dalsi.")
        return kod, text
    finally:
        s.spusti(["rm", "-rf", d], over=False)
