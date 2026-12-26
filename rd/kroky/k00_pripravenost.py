"""Krok 00-pripravenost: overí, či je hostiteľ pripravený na inštaláciu.

Len číta stav hostiteľa; rozbory výstupov sú čisté funkcie, aby sa dali
testovať bez Proxmoxu.
"""
from rd.kontext import STROJE, ZOSTAVY, miesto_strojov_kib, rozbor_pvesm_aktivne, ulozisko_strojov
from rd.kroky import CLOVEK, INTERNET, Krok, Zistenie
from rd.stroj import ChybaPrikazu

MIN_VLAKIEN = 4
MIN_PAMAT_KB = 15_000_000          # 15 GB v kB
VAROVANIE_PAMAT_KB = 30_000_000    # pod 30 GB upozorniť
MIN_PVE_MAZOR = 8
INTERNET_ADRESY = ("https://www.home-assistant.io", "https://deb.debian.org")     # jedna stránka mimo prevádzky nie je výpadok
REZERVA_KB = 10 * 1024 * 1024       # keď stroje už stoja, inštaláciu ani opravy nesmie zastaviť miesto, ktoré samy zabrali


def rozbor_cpuinfo(text: str):
    """Vráti (ma_virtualizaciu, pocet_vlakien) z obsahu /proc/cpuinfo."""
    virtualizacia = False
    vlakna = 0
    for riadok in text.splitlines():
        if riadok.startswith("processor"):
            vlakna += 1
        if riadok.startswith("flags"):
            obalene = f" {riadok} "
            if " vmx " in obalene or " svm " in obalene:
                virtualizacia = True
    return virtualizacia, vlakna


def rozbor_meminfo(text: str) -> int:
    """Vráti MemTotal v kB z obsahu /proc/meminfo (0, ak chýba)."""
    for riadok in text.splitlines():
        if riadok.startswith("MemTotal:"):
            try:
                return int(riadok.split()[1])
            except (IndexError, ValueError):
                return 0
    return 0


def rozbor_pveversion(text: str):
    """Vráti hlavnú verziu Proxmox VE z výstupu pveversion (None, ak sa nedá zistiť)."""
    for cast in text.replace("/", " ").split():
        hlavna = cast.split(".")[0]
        if hlavna.isdigit():
            return int(hlavna)
    return None


def rozbor_pvesm(text: str) -> int:
    """Súčet voľných KiB na aktívnych úložiskách z výstupu `pvesm status`."""
    return sum(rozbor_pvesm_aktivne(text).values())


def rozbor_most(text: str) -> bool:
    """True, ak výstup `ip addr show vmbr0` obsahuje adresu IPv4."""
    return any(riadok.split()[:1] == ["inet"] for riadok in text.splitlines())


def http_je_ok(text: str) -> bool:
    """True, ak curl vrátil HTTP kód 200."""
    return text.strip() == "200"


def ntp_je_ok(text: str) -> bool:
    """True, ak timedatectl hlási NTPSynchronized yes."""
    return text.strip().lower() == "yes"


class Pripravenost(Krok):
    id = "00-pripravenost"
    nazov = "Pripravenosť hostiteľa"
    zavisi = ()
    clovek = ""

    def over(self, k) -> list:
        s = k.stroje["hostitel"]
        z: list = []

        try:
            cpuinfo = s.citaj("/proc/cpuinfo").decode("utf-8", "surrogateescape")
        except OSError:
            cpuinfo = ""
        virtualizacia, vlakna = rozbor_cpuinfo(cpuinfo)
        ok = virtualizacia and vlakna >= MIN_VLAKIEN
        z.append(Zistenie(
            ok,
            f"Procesor x86_64 s virtualizáciou a {vlakna} vláknami.",
            "Použite počítač s procesorom x86_64, zapnutou virtualizáciou (vmx/svm) "
            f"a aspoň {MIN_VLAKIEN} vláknami.",
            CLOVEK,
        ))

        try:
            meminfo = s.citaj("/proc/meminfo").decode("utf-8", "surrogateescape")
        except OSError:
            meminfo = ""
        pamat = rozbor_meminfo(meminfo)
        ok = pamat >= MIN_PAMAT_KB
        co = f"Operačná pamäť: {pamat / 1024 / 1024:.1f} GB."
        if ok and pamat < VAROVANIE_PAMAT_KB:
            co += (" Pod 30 GB odporúčame vynechať kamery a miestny presnejší prepis.")
        z.append(Zistenie(
            ok,
            co,
            "Ak už máte 16 GB, v nastavení počítača (BIOS alebo UEFI) znížte pamäť pre grafiku "
            "(UMA Frame Buffer alebo iGPU Memory) a kontrolu zopakujte. Inak doplňte pamäť aspoň na 16 GB.",
            CLOVEK,
        ))

        try:
            ver = rozbor_pveversion(s.spusti(["pveversion"], cita=True).text)
            ok = ver is not None and ver >= MIN_PVE_MAZOR
            co = f"Proxmox VE verzia {ver}." if ver is not None else \
                "Verziu Proxmox VE sa nepodarilo zistiť."
        except ChybaPrikazu:
            ok, co = False, "Proxmox VE nie je nainštalovaný."
        z.append(Zistenie(
            ok,
            co,
            f"Nainštalujte Proxmox VE {MIN_PVE_MAZOR} alebo novší.",
            CLOVEK,
        ))

        try:
            meno, volne = ulozisko_strojov(s, k.nastavenie.get("ulozisko"))
            chybaju = [m for m in STROJE if k.stroje.get(m) is None]
            stroje = k.nastavenie.get("stroje") or ZOSTAVY["najmensia"]
            treba = miesto_strojov_kib(stroje, chybaju) if chybaju else REZERVA_KB
            if volne is None:
                co = f"Úložisko {meno} nie je vhodné pre stroje." if meno else "Chýba úložisko pre stroje."
                rada = "V Proxmoxe aktivujte úložisko pre obrazy (images) aj koreňové adresáre (rootdir)."
            else:
                co = f"Voľné miesto na úložisku {meno} pre stroje domácnosti: {volne // 1024**2} GiB."
                rada = f"Uvoľnite miesto na úložisku {meno}, treba aspoň {treba // 1024**2} GiB."
            z.append(Zistenie(volne is not None and volne >= treba, co, rada, CLOVEK))
            if mensia := k.nastavenie.get("mensia_zostava"):
                z.append(Zistenie(True, mensia))
        except ChybaPrikazu:
            z.append(Zistenie(
                False,
                "Úložiská sa nepodarilo prečítať.",
                "Skontrolujte úložiská príkazom pvesm status.",
            ))

        most = s.spusti(["ip", "addr", "show", "vmbr0"], over=False, cita=True)
        ok = most.kod == 0 and rozbor_most(most.text)
        z.append(Zistenie(
            ok,
            "Sieťový most vmbr0 existuje a má adresu." if ok
            else "Sieťový most vmbr0 chýba alebo nemá adresu.",
            "Vytvorte most vmbr0 s adresou v sieti domácnosti.",
            CLOVEK,
        ))

        internet = any(self._odpoveda(s, adresa) for adresa in INTERNET_ADRESY)
        z.append(Zistenie(
            internet,
            "Počítač má internet." if internet else "Internet práve nejde.",
            "Skontrolujte router a kábel k počítaču. Keď sa internet vráti, kontrolu zopakujte.",
            INTERNET,
        ))

        try:
            ntp = s.spusti(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], cita=True).text
            ok = ntp_je_ok(ntp)
            z.append(Zistenie(
                ok,
                "Hodiny sú synchronizované." if ok else "Hodiny nie sú synchronizované.",
                "Zapnite synchronizáciu času cez NTP (timedatectl set-ntp true)." if internet
                else "Čas sa zosúladí sám, keď sa vráti internet.",
                "" if internet else INTERNET,
            ))
        except ChybaPrikazu:
            z.append(Zistenie(
                False,
                "Stav synchronizácie času sa nepodarilo zistiť.",
                "Skontrolujte službu času príkazom timedatectl.",
            ))

        return z

    @staticmethod
    def _odpoveda(s, adresa: str) -> bool:
        out = s.spusti(["curl", "-sS", "-m", "10", "-o", "/dev/null", "-w", "%{http_code}", adresa], over=False, cita=True)
        return out.kod == 0 and http_je_ok(out.text)

    def sprav(self, k) -> None:
        pass


KROK = Pripravenost()
