"""Denná stráž počítača: o jednej príčine jedna správa a po náprave druhá, v noci len to, čo ohrozuje dom, a ticho, kým sa na
dome pracuje. Počítač, stroje aj Home Assistant sú napodobené, čas je virtuálny a v UTC."""
import calendar
import json
import time
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest

from rd import aktualizacia as A
from rd import kroky as K
from rd import straz as S
from rd import zaloha
from rd.kroky import Zistenie
from rd.kroky import k06_domacnost as k06
from rd.stroj import ChybaPrikazu, Stroj, Vystup, len_cita

REPO = Path(__file__).resolve().parents[1]
SIET = ".".join(["192", "0", "2"])                 # dokumentačné adresy (RFC 5737)
GB = 1024 ** 3
PAT, STVRTHODINA, HODINA = 300, 900, 3600


def cas(den, hodina, minuta=0):
    return calendar.timegm((2026, 1, den, hodina, minuta, 0))


class Pocitac(Stroj):
    """Počítač s Proxmoxom: disk, internet, stroje a úlohy. Čo nepozná, skončí chybou ako chýbajúci program."""
    meno = "hostitel"

    def __init__(self):
        self.celkom, self.volne, self.internet, self.ulohy, self.df_ide = 100 * GB, 50 * GB, True, [], True
        self.odpovede, self.volania, self.zmazane, self.find = {("smartctl", "--scan", "-j"): '{"devices": []}'}, [], [], ""
        self.subory = {"/proc/meminfo": b"MemTotal:       16000000 kB\nMemAvailable:    8000000 kB\n"}
        self.fsinfo = [{"mountpoint": "/mnt/data", "total-bytes": 32 * GB, "used-bytes": 8 * GB}]
        self.stroje = [{"name": "redimo-domov-ha", "type": "qemu", "vmid": 101, "status": "running", "tags": "redimo-domov",
                        "mem": 3 * GB, "maxmem": 3 * GB},
                       {"name": "redimo-domov-mozog", "type": "lxc", "vmid": 102, "status": "running", "tags": "redimo-domov",
                        "mem": GB, "maxmem": 4 * GB},
                       {"name": "redimo-domov-agenti", "type": "lxc", "vmid": 103, "status": "running", "tags": "redimo-domov",
                        "mem": GB, "maxmem": 2 * GB}]

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        prikaz = [str(c) for c in prikaz]
        assert not cita or len_cita(prikaz), prikaz          # stráž číta len príkazmi zo zoznamu čítacích
        self.volania.append(prikaz)
        vystup = self._odpoved(prikaz)
        if over and vystup.kod:
            raise ChybaPrikazu(f"{prikaz[0]} skončil kódom {vystup.kod}")
        return vystup

    def _odpoved(self, p):
        if p[:3] == ["df", "-P", "-k"]:
            return Vystup(0, "Filesystem 1024-blocks Used Available Capacity Mounted on\n"
                             f"/dev/x {self.celkom // 1024} 1 {self.volne // 1024} 9% /\n", "") if self.df_ide else Vystup(1, "", "")
        if p[:2] == ["pvesm", "status"]:
            return Vystup(0, "Name Type Status Total Used Available %\nlocal dir active 100000000 50000000 50000000 50.00%\n", "")
        if p[:2] == ["qm", "guest"] and p[-1] == "get-fsinfo":
            return Vystup(0, json.dumps(self.fsinfo), "")
        if p[0] == "curl":
            return Vystup(0, "200", "") if self.internet else Vystup(6, "000", "nedá sa spojiť")
        if p[:3] == ["pvesh", "get", "/cluster/resources"]:
            return Vystup(0, json.dumps(self.stroje), "")
        if p[:3] == ["pvesh", "get", "/nodes/localhost/tasks"]:
            return Vystup(0, json.dumps(self.ulohy), "")
        if p[:3] == ["pvesh", "get", "/cluster/backup"]:
            return Vystup(0, "[]", "")
        if p[0] == "find":
            return Vystup(0, self.find, "")
        if p[0] == "rm":
            self.zmazane.append(p[-1])
            return Vystup(0, "", "")
        if tuple(p) in self.odpovede:
            return Vystup(0, self.odpovede[tuple(p)], "")
        return Vystup(1, "", "neznámy príkaz")

    def citaj(self, cesta):
        if cesta in self.subory:
            return self.subory[cesta]
        raise FileNotFoundError(cesta)


class Mozog(Stroj):
    meno = "mozog"

    def __init__(self):
        self.ip, self.subory, self.zapisane, self.volania, self.find, self.stoji = f"{SIET}.11", {}, {}, [], "", False

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        prikaz = [str(c) for c in prikaz]
        assert not cita or len_cita(prikaz), prikaz
        if self.stoji:
            raise ChybaPrikazu("pct exec skončil kódom 255")
        self.volania.append((prikaz, vstup))
        if prikaz == k06.IP_PRICA:
            return Vystup(0, f"2: eth0    inet {self.ip}/24 brd x scope global eth0\n", "")
        return Vystup(0, self.find if prikaz[0] == "find" else "", "")

    def citaj(self, cesta):
        if cesta in self.subory and not self.stoji:
            return self.subory[cesta]
        raise ChybaPrikazu(f"cat {cesta} skončil kódom 1")

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.zapisane[cesta] = obsah

    def straz(self):
        """Čo naposledy dostal modul samokontrola."""
        return [json.loads(v) for p, v in self.volania if p[-1:] == ["straz"]][-1]

    def suhlas(self, ano):
        """Odpoveď domácnosti na otázku o internete v profile."""
        self.subory[f"{k06.PROFIL}/domacnost.json"] = json.dumps({"moduly": {}, "suhlasy": {S.SUHLAS: ano}}).encode("utf-8")


class Ha:
    meno, id = "ha", 101

    def __init__(self):
        self.ip = f"{SIET}.10"

    def adresa(self):
        return self.ip


class Dom:
    def __init__(self):
        self.h, self.mozog, self.ha = Pocitac(), Mozog(), Ha()
        self.k = K.Kontext({"hostitel": self.h, "ha": self.ha, "mozog": self.mozog, "agenti": None}, {}, None, print)
        self.t, self.spravy, self.doruci = cas(14, 10), [], True

    def program(self, k, meno, *volby, vstup=None):
        assert meno == A.UPOZORNENIE and volby[:2] == ("--nadpis", S.NADPIS) and volby[3].startswith(S.ID_UPOZORNENIA)
        if not self.doruci:
            return None                              # Home Assistant neodpovedá
        self.spravy.append(vstup)
        return Vystup(0, "", "")

    def beh(self, po=STVRTHODINA):
        self.t += po
        return S.beh(self.k, cas=lambda: self.t, miestny=time.gmtime)

    def curl(self):
        return [p for p in self.h.volania if p[0] == "curl"]


@pytest.fixture
def dom(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "STAV_SUBOR", str(tmp_path / "straz.json"))
    monkeypatch.setattr(A, "ZAMOK", str(tmp_path / "aktualizacia.lock"))
    monkeypatch.setattr(K, "ZAMOK_KROKU", str(tmp_path / "krok.lock"))
    d = Dom()
    monkeypatch.setattr(A, "_program", d.program)
    return d


def vety(dom):
    return sorted(z.co for z in S.zistenia(dom.t))


# --- čítacie príkazy a rozbory ---------------------------------------------------------------------------------

@pytest.mark.parametrize("prikaz, cita", [
    (["smartctl", "--scan", "-j"], True),
    (["smartctl", "-n", "standby", "-H", "-A", "-j", "-d", "sat", "/dev/sda"], True),
    (["smartctl", "-n", "standby", "-H", "-A", "-j", "-d", "nvme", "/dev/nvme0"], True),
    (["smartctl", "-H", "-A", "-j", "-d", "sat", "/dev/sda"], False),             # bez -n standby by zobudil spiaci disk
    (["smartctl", "-s", "on", "/dev/sda"], False),
    (["smartctl", "-n", "standby", "-H", "-A", "-j", "-d", "sat", "/dev/../etc/x"], False),
    (["qm", "guest", "cmd", "101", "get-fsinfo"], True),
    (["qm", "guest", "cmd", "101", "network-get-interfaces"], True),
    (["qm", "guest", "exec", "101", "--", "df"], False),
    (["curl", "-sS", "-m", "10", "-o", "/dev/null", "-w", "%{http_code}", S.INTERNET[0]], True),
])
def test_straz_cita_len_znamymi_prikazmi(prikaz, cita):
    assert len_cita(prikaz) is cita


def test_rozbory():
    data = [{"mountpoint": "/", "total-bytes": 10 * GB, "used-bytes": GB},
            {"mountpoint": "/mnt/data", "total-bytes": 32 * GB, "used-bytes": 30 * GB}]
    assert S.rozbor_fsinfo(json.dumps(data)) == (32 * GB, 2 * GB)                  # údaje Home Assistanta aj s databázou
    assert [S.rozbor_fsinfo(t) for t in ("{", "[]", '{"error": "agent nebeží"}')] == [None, None, None]
    meminfo = "MemTotal:       16000000 kB\nMemFree:  1 kB\nMemAvailable:     400000 kB\n"
    arc = "size                            4    2000000000\nc_min                           4    500000000\n"
    assert S.rozbor_pamate(meminfo) == (16000000 * 1024, 400000 * 1024)
    assert S.rozbor_pamate(meminfo, arc) == (16000000 * 1024, 400000 * 1024 + 1500000000)   # ZFS pamäť vráti, keď treba
    assert S.rozbor_smart('{"smartctl": {"exit_status": 2}}') is None                   # spí, nezobudil sa
    assert S.rozbor_smart('{"smart_status": {"passed": false}, "temperature": {"current": 70}, "model_name": "Vzor <SSD>"}') == {
        "zdravy": False, "teplota": 70, "model": "Vzor SSD"}
    assert S.rozbor_zoznamu_diskov('{"devices": [{"name": "/dev/sda", "type": "sat"}, {"name": "/dev/x;y", "type": "sat"}]}') == [
        ("/dev/sda", "sat")]
    assert S.rozbor_zoznamu_diskov('{"devices": []}') == [] and S.rozbor_zoznamu_diskov("") is None    # žiadny disk nie je chyba
    assert S.rozbor_df("Filesystem 1024-blocks Used Available\n/dev/x 1000 1 250 /\n") == (1000 * 1024, 250 * 1024)
    assert S.zaplni_sa_o([[0, 100]], HODINA, 90) is None                            # z hodiny sa tempo len háda
    assert S.zaplni_sa_o([[0, 100]], 4 * HODINA, 60) == pytest.approx(6 * HODINA)
    assert S.zaplni_sa_o([[0, 100]], 4 * HODINA, 120) is None                       # neplní sa


# --- jedna správa na príčinu ---------------------------------------------------------------------------------------

def test_plny_disk_povie_raz_a_po_naprave_druhy_raz(dom):
    dom.h.volne = 3 * GB
    assert dom.beh(0).kod == 0 and dom.spravy == []                                 # chvíľkový výkyv nikoho netrápi
    dom.doruci = False
    assert dom.beh().kod == 1 and dom.spravy == []                                  # Home Assistant práve neodpovedá
    dom.doruci = True
    dom.beh()
    assert dom.spravy == [f"Na disku počítača je voľných už len 3 % (3,0 GB). Čo s tým: {S.RADA_MIESTO}"]
    dom.beh(), dom.beh()
    assert len(dom.spravy) == 1
    assert dom.mozog.straz()["nalezy"] == [{"co": "Na disku počítača je voľných už len 3 % (3,0 GB).", "rada": S.RADA_MIESTO}]
    dom.h.volne = 40 * GB
    dom.beh(), dom.beh()
    assert dom.spravy[1:] == ["Na disku počítača je už zasa dosť miesta."] and dom.mozog.straz()["nalezy"] == []


def test_v_noci_povie_len_co_ohrozuje_dom_ostatne_rano(dom):
    dom.t, dom.h.volne = cas(14, 22, 30), 3 * GB
    dom.h.stroje[2]["status"] = "stopped"
    dom.beh(0), dom.beh()
    assert dom.spravy == ["Stroj redimo-domov-agenti stojí, hoci má bežať. Čo s tým: Zapnite ho v Proxmoxe (Start), alebo "
                          "spustite bin/domov sprav 01-stroje. Ak ste ho vypli zámerne, nevadí."]
    dom.h.stroje[2]["status"] = "running"
    dom.beh()
    assert len(dom.spravy) == 1                                                       # aj správa po náprave počká do rána
    dom.t = cas(15, 7, 15)
    dom.beh(0)
    assert dom.spravy[1:] == [f"Na disku počítača je voľných už len 3 % (3,0 GB). Čo s tým: {S.RADA_MIESTO}",
                              "Stroj redimo-domov-agenti už zasa beží."]


def test_disk_ktory_sa_zaplni_do_rana_povie_aj_v_noci(dom):
    dom.t, dom.h.celkom, dom.h.volne = cas(14, 18), 1000 * GB, 100 * GB
    dom.beh(0)
    for _ in range(4):                                                                # do desiatej večer, 10 GB za hodinu
        dom.h.volne -= 10 * GB
        dom.beh(HODINA)
    assert len(dom.spravy) == 1 and dom.spravy[0].startswith("Na disku počítača je voľných 6 % (60,0 GB). Pri dnešnom tempe "
                                                             "sa zaplní zajtra okolo ")


def test_celu_kontrolu_robi_raz_za_stvrthodinu(dom):
    dom.beh(0)
    dom.beh(PAT), dom.beh(PAT)
    assert len([p for p in dom.h.volania if p[0] == "df"]) == 1                      # medzi tým len internet a správy
    dom.beh(PAT)
    assert len([p for p in dom.h.volania if p[0] == "df"]) == 2


# --- internet ------------------------------------------------------------------------------------------------------

def test_bez_suhlasu_sa_na_internet_nepyta_a_ostatne_straz_ide(dom):
    dom.h.internet, dom.h.volne = False, 3 * GB
    for _ in range(4):
        vysledok = dom.beh(PAT)
    assert dom.curl() == [] and "Internet" not in vysledok.text and vysledok.kod == 1      # disk stráži ďalej
    dom.mozog.suhlas(False)
    dom.beh(PAT)
    assert dom.curl() == []
    dom.mozog.suhlas(True)
    assert "Internet práve nejde" in dom.beh(PAT).text and len(dom.curl()) == 2
    dom.mozog.suhlas(False)                                                           # rozmyslel sa počas výpadku
    dom.beh(PAT), dom.beh(PAT)
    dom.h.internet = True
    dom.mozog.suhlas(True)
    dom.beh(PAT)
    assert not [s for s in dom.spravy if "Internet" in s]


def test_vypadok_internetu_povie_po_navrate_jednou_vetou(dom):
    dom.mozog.suhlas(True)
    dom.beh(0)
    dom.h.internet = False
    assert "Internet práve nejde" in dom.beh(PAT).text
    dom.beh(PAT)
    dom.h.internet = True
    dom.beh(PAT)
    assert dom.spravy == ["Internet nešiel od 10:05 do 10:15."]
    dom.h.internet = False
    dom.beh(PAT)
    dom.h.internet = True
    dom.beh(PAT)                                                                      # päťminútový výpadok nikto nespozná
    assert len(dom.spravy) == 1


def test_vypadok_medzi_stvrthodinovymi_kontrolami_nepreskoci(dom):
    """Výpadok od 10:31 do 10:55 by štvrťhodinová skúška videla raz a zahodila. Skúša sa preto každých päť minút."""
    casovac = (REPO / "instalacia/hostitel/systemd/redimo-domov-straz.timer").read_text(encoding="utf-8")
    assert "OnUnitActiveSec=5min\n" in casovac and 2 * PAT <= S.VYPADOK
    dom.mozog.suhlas(True)
    dom.t = cas(14, 10, 30)
    dom.beh(0)
    dom.h.internet = False
    for _ in range(5):                                                                # 10:35 až 10:55
        dom.beh(PAT)
    dom.h.internet = True
    dom.beh(PAT)
    assert dom.spravy == ["Internet nešiel od 10:35 do 11:00."]


def test_vypadok_z_noci_povie_rano_ako_vcerajsi(dom):
    dom.mozog.suhlas(True)
    for hodina in (9, 11):                                                            # dva výpadky cez deň
        dom.t = cas(14, hodina)
        dom.h.internet = False
        dom.beh(0), dom.beh(PAT), dom.beh(PAT)
        dom.h.internet = True
        dom.beh(PAT)
    assert dom.spravy[1] == "Internet nešiel od 11:00 do 11:15, dnes už 2. raz."
    dom.t = cas(14, 23)
    dom.h.internet = False
    dom.beh(0), dom.beh(PAT), dom.beh(PAT)
    dom.h.internet = True
    dom.beh(PAT)
    assert len(dom.spravy) == 2                                                       # v noci mlčí, výpadok počká do rána
    dom.t = cas(15, 7)
    dom.beh(0)
    assert dom.spravy[2:] == ["Včera internet nešiel od 23:00 do 23:15, v ten deň už 3. raz."]
    assert S.veta_vypadku([cas(12, 9), cas(12, 9, 20), 1], cas(15, 8), time.gmtime) == "12. 1. internet nešiel od 9:00 do 9:20."


# --- ticho a to, čo stráž nevidí ----------------------------------------------------------------------------------

def test_pocas_aktualizacie_zalohy_a_krokov_mlci(dom):
    dom.h.volne = GB
    with A.jediny_beh():
        assert "aktualizácia" in dom.beh(0).text
    with K.jeden_krok():
        assert "krok" in dom.beh().text
    dom.mozog.subory[K.UDRZBA] = str(int(dom.t) + HODINA).encode("ascii")
    assert "pracuje" in dom.beh().text
    del dom.mozog.subory[K.UDRZBA]
    dom.h.ulohy = [{"upid": "UPID:vzdump"}]
    assert "záloha" in dom.beh().text
    assert not [p for p in dom.h.volania if p[0] in ("df", "curl", "rm")] and dom.spravy == []
    assert S.zistenia(dom.t) == [Zistenie(True, "Denná stráž počítača nenašla nič zlé.")]      # mlčí zámerne, nestojí
    assert dom.mozog.straz()["cas"] == int(dom.t)                                    # Home Assistant vie, že stráž žije


def test_cast_ktoru_nevie_skontrolovat_je_problem(dom):
    dom.h.df_ide = False
    dom.h.stroje = "Proxmox práve štartuje"
    del dom.h.odpovede[("smartctl", "--scan", "-j")]
    dom.beh(0)
    assert dom.beh().kod == 1
    assert vety(dom) == sorted(["Stráž nevie skontrolovať voľné miesto na disku počítača.",
                                "Stráž nevie skontrolovať stav strojov a pamäť počítača.",
                                "Stráž nevie skontrolovať zdravie a teplotu diskov."])
    assert all(z.rada == S.RADA_NEVIE for z in S.zistenia(dom.t))
    dom.h.__init__()
    dom.beh(), dom.beh()
    assert vety(dom) == ["Denná stráž počítača nenašla nič zlé."]
    assert "Stráž už zasa vie skontrolovať voľné miesto na disku počítača." in dom.spravy


def test_chybajuci_stroj_povie_aj_v_noci(dom):
    dom.t = cas(14, 23)
    dom.h.stroje = dom.h.stroje[:2]
    dom.beh(0), dom.beh()
    assert dom.spravy == ["Stroj redimo-domov-agenti v Proxmoxe chýba. Čo s tým: Ak ste ho premenovali alebo mu zobrali značku "
                          "redimo-domov, vráťte ich. Inak povedzte agentovi, nech spustí bin/domov over 01-stroje; nový stroj "
                          "ručne nevytvárajte."]


def test_ked_stoji_mozog_povie_to_aspon_bin_domov_over(dom):
    dom.h.stroje[1]["status"], dom.mozog.stoji = "stopped", True
    dom.beh(0)
    vysledok = dom.beh()
    assert "Výsledok stráže sa nepodarilo odovzdať Home Assistantu." in vysledok.text
    assert vety(dom) == sorted([S.NEDORUCENE["co"], "Stroj redimo-domov-mozog stojí, hoci má bežať."])
    dom.h.stroje[1]["status"], dom.mozog.stoji = "running", False
    dom.beh()
    assert vety(dom) == ["Denná stráž počítača nenašla nič zlé."]


def test_zdravie_teplota_a_pamat(dom):
    dom.h.odpovede[("smartctl", "--scan", "-j")] = '{"devices": [{"name": "/dev/sda", "type": "sat"}]}'
    dom.h.odpovede[("smartctl", "-n", "standby", "-H", "-A", "-j", "-d", "sat", "/dev/sda")] = json.dumps(
        {"smart_status": {"passed": False}, "temperature": {"current": 70}, "model_name": "Vzor SSD"})
    dom.h.subory["/sys/class/thermal/thermal_zone0/temp"] = b"95000\n"
    dom.h.subory["/proc/meminfo"] = b"MemTotal:       16000000 kB\nMemAvailable:     300000 kB\n"
    dom.h.stroje[1]["mem"] = 4 * GB
    dom.beh(0), dom.beh()
    spravy = [s.split(" Čo s tým:")[0] for s in dom.spravy]
    assert sorted(spravy) == sorted(["Disk /dev/sda (Vzor SSD) sám hlási poruchu (SMART).", "Disk /dev/sda (Vzor SSD) má 70 °C.",
                                     "Procesor počítača má 95 °C.", "Počítaču dochádza pamäť, voľných je len 292 MB.",
                                     "Stroj redimo-domov-mozog narazil na strop pamäte a počítač nemá z čoho pridať."])
    assert all(" Čo s tým: " in s for s in dom.spravy)


# --- adresy ------------------------------------------------------------------------------------------------------

class Krok06:
    def __init__(self, dom):
        self.dom, self.rozrobeny, self.prijate = dom, False, []

    def _rozrobeny(self, s):
        return self.rozrobeny

    def _skutocne_adresy(self, k):
        return {"ha": self.dom.ha.ip, "mozog": self.dom.mozog.ip, "agenti": f"{SIET}.12"}

    def prijmi(self, k):
        self.prijate.append(dict(self.dom.mozog.zapisane))
        return 0


@pytest.fixture
def adresy(dom, monkeypatch):
    dom.mozog.subory[f"{k06.PROFIL}/stroje.json"] = json.dumps(
        {"ha": {"adresa": f"{SIET}.10", "port": 80}, "mozog": {"adresa": f"{SIET}.11", "port": 8080}}).encode("utf-8")
    krok, spustene = Krok06(dom), []
    monkeypatch.setattr(K, "nacitaj_kroky", lambda extra=None: {"06-domacnost": krok, "08-hlas": None, "09-moduly": None})

    def sprav(id_, k, extra=None, nanecisto=False):
        spustene.append(id_)
        return [Zistenie(id_ != "09-moduly", "x")]
    monkeypatch.setattr(K, "sprav", sprav)
    return krok, spustene


def test_zmenenu_adresu_zapise_do_profilu_cestou_kroku_06(dom, adresy):
    krok, spustene = adresy
    dom.beh(0)
    assert krok.prijate == [] and dom.spravy == []                                   # adresa sedí, nie je čo opravovať
    dom.ha.ip = f"{SIET}.20"
    dom.beh(2 * HODINA)
    assert spustene == [] and len(krok.prijate) == 1                                 # adresa Home Assistanta, nastavenie netreba
    assert json.loads(krok.prijate[0][f"{k06.NAVRH}/stroje.json"])["ha"]["adresa"] == f"{SIET}.20"
    prikazy = [p for p, _ in dom.mozog.volania]
    assert prikazy.index(["rm", "-rf", k06.NAVRH]) < prikazy.index(["cp", "-a", k06.PROFIL, k06.NAVRH])
    assert dom.spravy == ["Home Assistant dostal od routera inú adresu. Dom si ju zapísal sám. Nemusíte robiť nič. Aby sa to "
                          "neopakovalo, rezervujte v routeri adresu pre tento stroj; adresu aj MAC vypíše bin/domov over 01-stroje."]


def test_zmenena_adresa_mozgu_obnovi_aj_nastavenie_domu(dom, adresy):
    krok, spustene = adresy
    dom.mozog.ip = f"{SIET}.21"
    dom.beh(0)
    assert len(krok.prijate) == 1 and spustene == ["08-hlas", "09-moduly"]
    assert json.loads(krok.prijate[0][f"{k06.NAVRH}/stroje.json"])["mozog"]["adresa"] == dom.mozog.ip
    assert krok.prijate[0][f"{k06.NAVRH}/otazky.json"] == "[]\n"
    assert dom.spravy == ["Stroj mozog dostal od routera inú adresu. Dom si ju zapísal sám. Ešte treba obnoviť nastavenie Home "
                          "Assistanta, povedzte agentovi, nech spustí bin/domov sprav 09-moduly. Aby sa to neopakovalo, "
                          "rezervujte v routeri adresu pre tento stroj; adresu aj MAC vypíše bin/domov over 01-stroje."]


def test_navrh_cloveka_ma_prednost_a_pevnu_adresu_povie(dom, adresy):
    krok, _ = adresy
    krok.rozrobeny, dom.ha.ip = True, f"{SIET}.20"
    dom.beh(0), dom.beh()
    assert krok.prijate == [] and dom.spravy == [
        f"Home Assistant má inú adresu, než pozná profil domácnosti. Čo s tým: {S.RADA_ROUTER}"]
    assert SIET not in dom.mozog.straz()["nalezy"][0]["co"]                            # adresu hlasová jednotka nepovie
    dom.k.nastavenie["siet"] = {"rezim": "pevna", "adresy": {"ha": f"{SIET}.10"}}
    dom.spravy.clear()
    dom.beh()
    assert dom.spravy == []                                                          # tá istá príčina, druhá správa nepríde
    assert S.nacitaj_stav()["problemy"]["adresa:ha"]["rada"].startswith(f"V Home Assistante nastavte pevnú adresu {SIET}.10")


# --- upratovanie ---------------------------------------------------------------------------------------------------

def test_uprace_len_vlastne_zvysky_starsie_ako_den_a_zalohy_necha(dom, monkeypatch):
    def nie(*a, **k):
        raise AssertionError("rozpísané zálohy strojov stráž nemaže, nevie, či sú domu")
    monkeypatch.setattr(zaloha, "uprac_rozpisane", nie)
    monkeypatch.setattr(zaloha, "_uprac_rozpisane", nie)
    dom.h.find = "\0".join(["d .vydanie-abcd_123", "f instalacia.json.docasny-1234", "f kontrola.json", "l .vydanie-zzzzzzzz",
                            "d .vydanie-kratky", "f aktualizacie.json.docasny", ""])
    dom.mozog.find = "\0".join(["d redimo-zaloha.AbCdEfGhIj", "d redimo-zaloha.kratke", "f redimo-zaloha.AbCdEfGhIk", "d ine", ""])
    vysledok = dom.beh(0)
    assert dom.h.zmazane == [f"{S.DOCASNE_DOMA}/.vydanie-abcd_123", f"{S.DOCASNE_DOMA}/instalacia.json.docasny-1234",
                             f"{S.DOCASNE_DOMA}/aktualizacie.json.docasny"]
    assert [p[-1] for p, _ in dom.mozog.volania if p[0] == "rm"] == ["/var/tmp/redimo-zaloha.AbCdEfGhIj"]
    assert all("+1440" in p for p in dom.h.volania if p[0] == "find")
    assert not [p for p in dom.h.volania if "vzdump-*" in p or p[:3] == ["pvesh", "get", "/cluster/backup"]]
    assert "Staré dočasné súbory" in vysledok.text
    dom.beh()
    assert len([p for p in dom.h.volania if p[0] == "find"]) == 1                    # raz za hodinu stačí


def test_upratovanie_caka_na_bezici_krok(dom, monkeypatch):
    dom.h.find = "d .vydanie-abcd_123\0"
    monkeypatch.setattr(S, "mlci", lambda k, teraz: "")                              # krok sa rozbehol až po skúške zámku
    with K.jeden_krok():
        dom.beh(0)
    assert dom.h.zmazane == []


# --- bin/domov over -------------------------------------------------------------------------------------------------

def test_over_ukaze_posledny_vysledok_a_stojacu_straz(dom):
    assert S.zistenia(dom.t) == []                                                   # pred odovzdaním stráž nebeží
    dom.h.volne = GB
    dom.beh(0), dom.beh()
    z = S.zistenia(dom.t)
    assert [x.ok for x in z] == [False] and z[0].co.startswith("Na disku počítača je voľných už len 1 %")
    assert S.zistenia(dom.t + 3 * HODINA)[0].co == "Denná stráž počítača vyše dvoch hodín nebežala."


def test_pokazeny_subor_stavu_znamena_pocitat_odznova(dom):
    Path(S.STAV_SUBOR).write_text(json.dumps({"cas": "x", "internet": {"zle": "x", "dnes": 3, "vypadok": [1, "y", 2]},
                                              "problemy": {"a": {"co": 1}}, "nedorucene": True}), encoding="utf-8")
    stav = S.nacitaj_stav()
    assert stav["internet"] == {"zle": 0, "od": 0, "dnes": [], "vypadok": None} and stav["problemy"] == {}
    assert stav["cas"] == 0 and stav["nedorucene"] == 0
    assert dom.beh(0).kod == 0


def test_bin_domov_spusti_straz_z_casovaca(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(K, "ZAMOK_KROKU", str(tmp_path / "krok.lock"))
    domov = module_from_spec(spec_from_loader("domov_straz", SourceFileLoader("domov_straz", str(REPO / "bin/domov"))))
    domov.__loader__.exec_module(domov)
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: "kontext")
    monkeypatch.setattr(S, "beh", lambda k: A.Vysledok(1, "Disk je plný.", {"problemy": []}) if k == "kontext" else None)
    assert domov.main(["over", "--straz"]) == 1 and "Disk je plný." in capsys.readouterr().out
    assert domov.main(["over", "--straz", "01-stroje"]) == 2
    assert domov.main(["over", "--straz", "--samo"]) == 2
    jednotky = REPO / "instalacia/hostitel/systemd"
    sluzba = (jednotky / "redimo-domov-straz.service").read_text(encoding="utf-8")
    assert "ExecStart=/usr/bin/python3 -I -B /opt/redimo-domov/bin/domov over --straz\n" in sluzba
    assert {"MemoryMax=512M", "TimeoutStartSec=45min", "SuccessExitStatus=1"} <= set(sluzba.splitlines())    # pevný strop
