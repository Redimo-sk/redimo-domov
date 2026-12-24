"""Testy pre krok 00-pripravenost: čisté rozbory a over() cez falošný stroj."""
from rd import kroky as K
from rd.kroky.k00_pripravenost import (
    KROK, http_je_ok, ntp_je_ok, rozbor_cpuinfo, rozbor_meminfo, rozbor_most,
    rozbor_pvesm, rozbor_pveversion,
)
from rd.stroj import ChybaPrikazu, Stroj, Vystup

CPUINFO_4_VMX = (
    "processor\t: 0\nflags\t\t: fpu vmx\nprocessor\t: 1\nflags\t\t: fpu vmx\n"
    "processor\t: 2\nflags\t\t: fpu vmx\nprocessor\t: 3\nflags\t\t: fpu vmx\n"
)
CPUINFO_2_SVM = "processor\t: 0\nflags\t\t: fpu svm\nprocessor\t: 1\nflags\t\t: fpu svm\n"
CPUINFO_BEZ_VIRT = "processor\t: 0\nflags\t\t: fpu\nprocessor\t: 1\nprocessor\t: 2\nprocessor\t: 3\n"

PVESSM_OK = (
    "Name        Type     Status        Total      Used   Available  Use%\n"
    "local       dir      active     98542112   10000000    88542112   10.14%\n"
    "local-lvm   lvmthin  active    200000000   10000000   190000000    5.00%\n"
    "zaloha      nfs      inactive   50000000    1000000    49000000    2.00%\n"
)
PVESSM_MALO = (
    "Name        Type     Status        Total      Used   Available  Use%\n"
    "local       dir      active     98542112   98000000      542112   99.14%\n"
)


class Pripraveny(Stroj):
    """Falošný hostiteľ s pripravenými výstupmi; pamätá si volania."""

    def __init__(self, cpuinfo=CPUINFO_4_VMX, meminfo_kb=16000000,
                 pve="pve-manager/8.3.1 (running kernel: 6.8.12-1-pve)\n",
                 pvesm=PVESSM_OK, most="3: vmbr0: UP\n    inet 192.0.2.1/24 scope global vmbr0\n",
                 http="200", ntp="yes\n", pve_chyba=False):
        self.meno = "pripraveny"
        self.cpuinfo = cpuinfo
        self.meminfo_kb = meminfo_kb
        self.pve = pve
        self.pvesm = pvesm
        self.most = most
        self.http = http
        self.ntp = ntp
        self.pve_chyba = pve_chyba
        self.volania = []

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(list(prikaz))
        kluc = prikaz[0]
        if kluc == "pveversion" and self.pve_chyba:
            if over:
                raise ChybaPrikazu("pveversion: command not found")
            return Vystup(1, "", "command not found")
        odp = {"pveversion": (0, self.pve, ""), "pvesm": (0, self.pvesm, ""),
               "ip": (0, self.most, ""), "curl": (0, self.http, ""),
               "timedatectl": (0, self.ntp, "")}
        return Vystup(*odp.get(kluc, (0, "", "")))

    def citaj(self, cesta):
        self.volania.append(["citaj", cesta])
        if cesta == "/proc/cpuinfo":
            return self.cpuinfo.encode()
        if cesta == "/proc/meminfo":
            return f"MemTotal:       {self.meminfo_kb} kB\n".encode()
        raise OSError(cesta)

    def zapis(self, cesta, obsah, *, prava=0o644, vlastnik="root:root"):
        self.volania.append(["zapis", cesta])


def kontext(stroj):
    return K.Kontext(stroje={"hostitel": stroj}, nastavenie={}, profil=None,
                      zapis=lambda m: None)


# --- čisté rozbory ----------------------------------------------------------

def test_rozbor_cpuinfo_vmx_styri_vlakna():
    assert rozbor_cpuinfo(CPUINFO_4_VMX) == (True, 4)


def test_rozbor_cpuinfo_svm_dve_vlakna():
    assert rozbor_cpuinfo(CPUINFO_2_SVM) == (True, 2)


def test_rozbor_cpuinfo_bez_virtualizacie():
    assert rozbor_cpuinfo(CPUINFO_BEZ_VIRT) == (False, 4)


def test_rozbor_meminfo():
    assert rozbor_meminfo("MemTotal:       16000000 kB\nMemFree: 1 kB\n") == 16000000
    assert rozbor_meminfo("žiadne\n") == 0


def test_rozbor_pveversion():
    assert rozbor_pveversion("pve-manager/8.3.1 (running kernel: 6.8.12-1-pve)\n") == 8
    assert rozbor_pveversion("pve-manager/7.4-3\n") == 7
    assert rozbor_pveversion("žiadna verzia\n") is None


def test_rozbor_pvesm_sucet_aktivnych_bez_inaktivnych():
    assert rozbor_pvesm(PVESSM_OK) == 88542112 + 190000000
    assert rozbor_pvesm(PVESSM_MALO) == 542112


def test_rozbor_most():
    assert rozbor_most("3: vmbr0: UP\n    inet 192.0.2.1/24 scope global vmbr0\n") is True
    assert rozbor_most("3: vmbr0: <BROADCAST> mtu 1500\n") is False


def test_http_a_ntp():
    assert http_je_ok("200") is True
    assert http_je_ok("200\n") is True
    assert http_je_ok("404") is False
    assert http_je_ok("000") is False
    assert ntp_je_ok("yes\n") is True
    assert ntp_je_ok("no") is False


# --- over() cez falošný stroj ------------------------------------------------

def test_over_vsetko_ok():
    z = KROK.over(kontext(Pripraveny()))
    assert len(z) == 7
    assert all(z.ok for z in z)


def test_over_malo_vlakien_nehotovy():
    z = KROK.over(kontext(Pripraveny(cpuinfo=CPUINFO_2_SVM)))
    cpu = z[0]
    assert cpu.ok is False
    assert "4 vláknami" in cpu.co or "2 vláknami" in cpu.co
    assert cpu.rada


def test_over_pod_30_gb_ma_upozornenie():
    z = KROK.over(kontext(Pripraveny(meminfo_kb=20000000)))
    pamat = z[1]
    assert pamat.ok is True
    assert "kamery" in pamat.co


def test_over_malo_pamete_nehotovy():
    z = KROK.over(kontext(Pripraveny(meminfo_kb=8000000)))
    assert z[1].ok is False
    assert z[1].rada


def test_over_stara_pve_nehotovy():
    z = KROK.over(kontext(Pripraveny(pve="pve-manager/7.4-3\n")))
    assert z[2].ok is False
    z2 = KROK.over(kontext(Pripraveny(pve_chyba=True)))
    assert z2[2].ok is False
    assert "Proxmox" in z2[2].co


def test_over_malo_miesta_nehotovy():
    z = KROK.over(kontext(Pripraveny(pvesm=PVESSM_MALO)))
    assert z[3].ok is False


def test_over_chybajuci_most_nehotovy():
    z = KROK.over(kontext(Pripraveny(most="Device \"vmbr0\" does not exist.\n")))
    # falošný stroj vracia kód 0 s prázdnym výstupom, rozbor najde žiadnu adresu
    assert z[4].ok is False
    assert z[4].rada


def test_over_bez_internetu_a_ntp_nehotovy():
    z = KROK.over(kontext(Pripraveny(http="000", ntp="no\n")))
    assert z[5].ok is False
    assert z[6].ok is False


def test_sprav_nic_nerobi():
    s = Pripraveny()
    KROK.sprav(kontext(s))
    assert s.volania == []
