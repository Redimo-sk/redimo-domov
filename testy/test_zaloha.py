"""Testy snímok všetkých troch strojov (rd/zaloha.py) cez falošný Proxmox so stavom v pamäti."""
import json

import pytest

from rd import kroky as K
from rd import zaloha as Z
from rd.kroky import k01_stroje as k01
from rd.stroj import ChybaPrikazu, Stroj, Vystup, len_cita

GB = 1024 ** 3
CISLA = {"ha": 101, "mozog": 102, "agenti": 103}
TERAZ = 1_800_000_000


def stroj(kluc, id):
    disk = {"scsi0": f"data:vm-{id}-disk-1,size=32G", "efidisk0": f"data:vm-{id}-disk-0,size=4M",
            "ide2": "local:iso/x.iso,media=cdrom"} if kluc == "ha" else {
        "rootfs": f"data:vm-{id}-disk-0,size=40G", "unprivileged": "1", "protection": "1",
        "net0": "name=eth0,bridge=vmbr0,hwaddr=00:00:5E:00:53:02,ip=dhcp,type=veth"}
    return {"druh": "vm" if kluc == "ha" else "ct", "stav": "running", "snimky": [],
            "conf": {"hostname": k01.MENA[kluc], "tags": "redimo-domov", **disk}}


class FalosnyProxmox(Stroj):
    """Hostiteľ s tromi strojmi, úložiskami, zálohami a úlohami. Čítací príkaz musí poznať len_cita."""

    meno = "proxmox"

    def __init__(self):
        self.stroje = {id: stroj(kluc, id) for kluc, id in CISLA.items()}
        self.volania, self.zlyhaj, self.po = [], {}, {}
        self.subory = {k01.STROJE_SUBOR: json.dumps(
            {c: {"id": i, "druh": k01.DRUHY[c]} for c, i in CISLA.items()}).encode(),
            "/proc/meminfo": b"MemTotal: 32000000 kB\nMemAvailable: 16000000 kB\n"}
        self.sklady = {"local": ["dir", "active", 100, 90], "data": ["lvmthin", "active", 400, 300],
                       "zalohy": ["dir", "active", 900, 800]}
        self.typy = {"local": {"path": "/var/lib/vz"}, "data": {"vgname": "pve", "thinpool": "data"},
                     "zalohy": {"path": "/mnt/zalohy"}}
        self.pripojenia = {"/mnt/zalohy": {"source": "/dev/sdb1", "fstype": "ext4", "uuid": "u-sdb1"},
                           "/var/lib/vz": {"source": "/dev/mapper/pve-root", "fstype": "ext4", "uuid": "u-root"}}
        self.strom = [
            {"name": "sda", "path": "/dev/sda", "type": "disk", "children": [
                {"name": "sda3", "path": "/dev/sda3", "type": "part", "fstype": "LVM2_member", "children": [
                    {"name": "pve-root", "path": "/dev/mapper/pve-root", "type": "lvm", "uuid": "u-root"},
                    {"name": "pve-data", "path": "/dev/mapper/pve-data", "type": "lvm"}]}]},
            {"name": "sdb", "path": "/dev/sdb", "type": "disk", "children": [
                {"name": "sdb1", "path": "/dev/sdb1", "type": "part", "fstype": "ext4", "uuid": "u-sdb1"}]}]
        self.ulohy, self.zalohy, self.procesy = [], [], []
        self.jednotky, self.systemd_robi = {}, ""                 # (otázka, jednotka) -> stav; bežiace úlohy systemd
        self.vie_snimky = True
        self.obnova = {"mariadb": "active", "trezor": "active", "verzia": "1\n", "kluc": True, "subory": ["a"]}
        self.nextid = 104

    # --- rozhranie stroja ---
    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        cmd = [str(c) for c in prikaz]
        assert len_cita(cmd) or not cita, cmd
        self.volania.append(cmd)
        kod, text, chyba = self._vysledok(cmd)
        if over and kod:
            raise ChybaPrikazu(f"'{cmd[0]}' skončil kódom {kod}: {chyba}")
        return Vystup(kod, text, chyba)

    def _vysledok(self, cmd):
        riadok = " ".join(cmd)
        for zaciatok, vynimka in list(self.zlyhaj.items()):
            if riadok.startswith(zaciatok):
                if isinstance(vynimka, BaseException):
                    raise vynimka
                return 1, "", vynimka
        v = getattr(self, "_" + cmd[0].replace("-", "_"))(cmd)
        for zaciatok, akcia in self.po.items():
            if riadok.startswith(zaciatok):
                akcia()
        return v

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise FileNotFoundError(cesta)
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.volania.append(["zapis", cesta])
        self.subory[cesta] = obsah if isinstance(obsah, bytes) else obsah.encode()

    # --- príkazy ---
    def _mkdir(self, cmd):
        return 0, "", ""

    def _test(self, cmd):
        return (0 if cmd[2] in self.subory else 1), "", ""

    def _systemctl(self, cmd):
        co, meno = cmd[1], cmd[-1]
        if co == "list-jobs":
            return 0, self.systemd_robi, ""
        if co in ("enable", "restart"):
            assert f"/etc/systemd/system/{meno}" in self.subory
            self.jednotky["is-enabled" if co == "enable" else "is-active", meno] = "enabled" if co == "enable" else "active"
        return 0, self.jednotky.get((co, meno), "inactive") + "\n", ""

    def _lsblk(self, cmd):
        return 0, json.dumps({"blockdevices": self.strom}), ""

    def _findmnt(self, cmd):
        return 0, json.dumps({"filesystems": [self.pripojenia[cmd[3]]]}), ""

    def _pvesm(self, cmd):
        return 0, "Name Type Status Total Used Available %\n" + "".join(
            f"{m} {t} {s} {c * 1024 ** 2} {(c - v) * 1024 ** 2} {v * 1024 ** 2} 1.00%\n"
            for m, (t, s, c, v) in self.sklady.items()), ""

    def _pvesh(self, cmd):
        co, cesta, volby = cmd[1], cmd[2], cmd[3:]
        if co != "get":
            uloha = {volby[i][2:]: volby[i + 1] for i in range(0, len(volby), 2)}
            if co == "create":
                self.ulohy.append({"id": f"backup-{len(self.ulohy)}", **uloha})
            else:
                u = next(u for u in self.ulohy if u["id"] == cesta.rsplit("/", 1)[1])
                for pole in uloha.pop("delete", "").split(","):
                    u.pop(pole, None)
                u.update(uloha)
            return 0, "", ""
        casti = cesta.strip("/").split("/")
        if cesta == "/cluster/resources":
            data = [{"vmid": i, "name": s["conf"]["hostname"], "status": s["stav"], "tags": s["conf"].get("tags", ""),
                     "type": "qemu" if s["druh"] == "vm" else "lxc"} for i, s in self.stroje.items()]
        elif cesta == "/cluster/nextid":
            data = self.nextid
        elif cesta == "/cluster/backup":
            data = self.ulohy
        elif casti[0] == "storage":
            data = {"storage": casti[1], **self.typy[casti[1]]}
        elif casti[-1] == "content":
            data = self.zalohy
        elif casti[-1] == "tasks":
            # Úloha pre viac strojov číslo stroja nemá, pri otázke na jeden stroj ju Proxmox nevypíše.
            volba = dict(zip(volby[::2], volby[1::2]))
            data = [u for u in self.procesy if (u.get("type") == volba["--typefilter"] if "--typefilter" in volba
                                                else str(u.get("id", volba["--vmid"])) == volba["--vmid"])]
        elif casti[-1] == "feature":
            data = {"hasFeature": 1 if self.vie_snimky else 0}
        elif casti[-1] == "snapshot":
            data = [*self.stroje[int(casti[3])]["snimky"], {"name": "current"}]
        return 0, json.dumps(data), ""

    def _qm(self, cmd):
        return self._stroj(cmd)

    def _pct(self, cmd):
        id = int(cmd[2])
        if cmd[1] == "exec":
            return self._vnutri(id, cmd[4:])
        if cmd[1] == "restore":
            povodny = self.stroje[102]["conf"]
            volby = {cmd[i][2:]: cmd[i + 1] for i in range(4, len(cmd), 2)}
            self.stroje[id] = {"druh": "ct", "stav": "stopped", "snimky": [], "conf": {**povodny, **volby}}
            return 0, "", ""
        return self._stroj(cmd)

    def _stroj(self, cmd):
        co, id = cmd[1], int(cmd[2])
        s = self.stroje.get(id)
        if s is None or (cmd[0] == "qm") != (s["druh"] == "vm"):
            return 2, "", f"Configuration file 'nodes/x/{id}.conf' does not exist"
        if co == "config":
            return 0, "".join(f"{p}: {h}\n" for p, h in s["conf"].items()), ""
        if co == "status":
            return 0, f"status: {s['stav']}\n", ""
        if co == "unlock":
            s["conf"].pop("lock")
        elif s["conf"].get("lock"):
            return 1, "", f"CT is locked ({s['conf']['lock']})"
        elif co == "start":
            s["stav"] = "running"
        elif co == "stop":
            s["stav"] = "stopped"
        elif co == "snapshot":
            s["snimky"].append({"name": cmd[3], "description": cmd[5] + "\n", "snaptime": TERAZ})
        elif co == "delsnapshot":
            s["snimky"] = [x for x in s["snimky"] if x["name"] != cmd[3]]
        elif co == "rollback":
            s["stav"], s["vratene"] = "stopped", cmd[3]
        elif co == "set":
            s["conf"].update({cmd[i][2:]: cmd[i + 1] for i in range(3, len(cmd), 2)})
        elif co == "destroy":
            if s["conf"].get("protection") == "1" or s["stav"] == "running":
                return 1, "", "protection mode enabled alebo stroj beží"
            del self.stroje[id]
        return 0, "", ""

    def _vnutri(self, id, cmd):
        o = self.obnova
        if self.stroje[id]["stav"] != "running":
            return 1, "", "not running"
        if cmd[0] == "df":
            return 0, f"Used\n{10 * GB}\n", ""
        if cmd[0] == "systemctl":
            return 0, o["mariadb" if cmd[2] == "mariadb" else "trezor"] + "\n", ""
        if cmd[0] == "mariadb":
            return 0, o["verzia"], ""
        if cmd[0] == "test":
            return (0 if o["kluc"] else 1), "", ""
        if cmd[0] == "cat":
            return 0, json.dumps({"subory": {"a": {}, "b": {"volitelny": True}}}), ""
        if cmd[0] == "find":
            return 0, "".join(f"600 /run/kardea/trezor/{m}\n" for m in o["subory"]), ""
        raise AssertionError(cmd)

    def zmeny(self):
        return [v for v in self.volania if v[0] != "zapis" and not len_cita(v)]


def kontext(h, **nastavenie):
    k = K.Kontext(stroje={"hostitel": h}, nastavenie=nastavenie, profil=None, zapis=None)
    k.hlasenia = []
    k.zapis = k.hlasenia.append
    return k


@pytest.fixture
def h():
    return FalosnyProxmox()


def mena(h, id):
    return [s["name"] for s in h.stroje[id]["snimky"]]


def test_snimka_vratenie_a_zmazanie_vsetkych_troch(h):
    k = kontext(h)
    Z.snimka(k, "rd-pred-1-2")
    assert [v[:4] for v in h.zmeny()] == [["qm", "snapshot", "101", "rd-pred-1-2"],
                                          ["pct", "snapshot", "102", "rd-pred-1-2"],
                                          ["pct", "snapshot", "103", "rd-pred-1-2"]]
    Z.vrat_snimku(k, "rd-pred-1-2")
    assert all(s["vratene"] == "rd-pred-1-2" and s["stav"] == "running" for s in h.stroje.values())
    assert Z.nacitaj_stav(h) == {}
    Z.zmaz_snimku(k, "rd-pred-1-2")
    assert all(mena(h, i) == [] for i in h.stroje)
    Z.zmaz_snimku(k, "rd-pred-1-2")                           # druhý raz už nie je čo mazať


@pytest.mark.parametrize("meno", ["", "rd-", "pred", "rd-Veľká", "rd-a b", "rd-a;b", "rd-a\n", "--force", "rd-" + "a" * 38, None])
def test_neplatne_meno_nic_nespusti(h, meno):
    for funkcia in (Z.snimka, Z.vrat_snimku, Z.zmaz_snimku):
        with pytest.raises(Z.ChybaZalohy, match="nie je platné"):
            funkcia(kontext(h), meno)
    assert h.volania == []


def test_neuspech_nenecha_ziadnu_snimku_a_cudziu_necha(h):
    h.stroje[101]["snimky"].append({"name": "moja", "description": "", "snaptime": 1})
    h.zlyhaj["pct snapshot 103"] = "disk plny"
    with pytest.raises(Z.ChybaZalohy, match="disk plny.*sú zmazané"):
        Z.snimka(kontext(h), "rd-x")
    assert mena(h, 101) == ["moja"] and mena(h, 102) == [] and mena(h, 103) == []


def test_neuspech_ktory_sa_neda_upratat_povie_kde_zostala(h):
    h.zlyhaj = {"pct snapshot 103": "plno", "pct delsnapshot 102": "nejde"}
    with pytest.raises(Z.ChybaZalohy, match="Zostala na stroji redimo-domov-mozog,"):
        Z.snimka(kontext(h), "rd-x")
    assert mena(h, 101) == []


def test_prerusenie_clovekom_tiez_uprace(h):
    h.zlyhaj["pct snapshot 103"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        Z.snimka(kontext(h), "rd-x")
    assert mena(h, 101) == mena(h, 102) == []


def _bez_snimok(h):
    h.vie_snimky = False


def _malo_miesta(h):
    h.sklady["data"][3] = 59                                  # 14,75 %


def _nedostupne(h):
    h.sklady["data"][1] = "inactive"


def _zamknuty(h):
    h.stroje[103]["conf"]["lock"] = "backup"


def _uz_existuje(h):
    h.stroje[103]["snimky"].append({"name": "rd-x", "description": "", "snaptime": 1})


def _bez_znacky(h):
    h.stroje[103]["conf"]["tags"] = "ine"


def _ine_cislo(h):
    h.stroje[109] = h.stroje.pop(103)


def _chyba_stroj(h):
    del h.stroje[103]


@pytest.mark.parametrize("pokaz, veta", [
    (_bez_snimok, "nevie robiť snímky"), (_malo_miesta, "len 14 % miesta"), (_nedostupne, "nie je dostupné"),
    (_zamknuty, "zamknutý \\(backup\\)"), (_uz_existuje, "už existuje"), (_bez_znacky, "bez značky"),
    (_ine_cislo, "nesedia"), (_chyba_stroj, "nie sú všetky tri")])
def test_snimka_sa_radsej_nezacne(h, pokaz, veta):
    pokaz(h)
    with pytest.raises(Z.ChybaZalohy, match=veta):
        Z.snimka(kontext(h), "rd-x")
    assert h.zmeny() == []


def test_patnast_percent_miesta_staci(h):
    h.sklady["data"][3] = 60
    Z.snimka(kontext(h), "rd-x")


def test_cudzia_snimka_s_rovnakym_menom_sa_nevrati_ani_nezmaze(h):
    k = kontext(h)
    Z.snimka(k, "rd-x")
    h.stroje[102]["snimky"][0]["description"] = "moja vlastna"
    h.volania.clear()
    for funkcia in (Z.vrat_snimku, Z.zmaz_snimku):
        with pytest.raises(Z.ChybaZalohy, match="nevytvorilo Redimo Domov"):
            funkcia(k, "rd-x")
    assert h.zmeny() == [] and mena(h, 101) == ["rd-x"]


@pytest.mark.parametrize("pokaz", [lambda s: s["snimky"].clear(), lambda s: s["snimky"][0].update(snapstate="prepare")])
def test_vratenie_sa_nezacne_ked_na_jednom_stroji_nie_je_cela_snimka(h, pokaz):
    k = kontext(h)
    Z.snimka(k, "rd-x")
    pokaz(h.stroje[103])
    h.volania.clear()
    with pytest.raises(Z.ChybaZalohy, match="redimo-domov-agenti chýba alebo nie je celá"):
        Z.vrat_snimku(k, "rd-x")
    assert h.zmeny() == []


def test_zlyhane_vratenie_necha_dom_bezat_a_da_sa_zopakovat(h):
    k = kontext(h)
    Z.snimka(k, "rd-x")
    h.zlyhaj["pct rollback 102"] = "chyba disku"
    with pytest.raises(Z.ChybaZalohy, match="zopakujte"):
        Z.vrat_snimku(k, "rd-x")
    assert all(s["stav"] == "running" for s in h.stroje.values())
    h.zlyhaj.clear()
    Z.vrat_snimku(k, "rd-x")
    assert all(s["vratene"] == "rd-x" and s["stav"] == "running" for s in h.stroje.values())


def test_vratenie_po_vypadku_odomkne_len_vlastny_zamok(h):
    k = kontext(h)
    Z.snimka(k, "rd-x")
    h.stroje[102]["conf"]["lock"] = "rollback"
    with pytest.raises(Z.ChybaZalohy, match="zamknutý"):      # vrátenie nezačalo Redimo Domov
        Z.vrat_snimku(k, "rd-x")
    Z.zapis_stav(h, vratenie="rd-x")
    h.procesy = [{"upid": "bezi"}]
    with pytest.raises(Z.ChybaZalohy, match="zamknutý"):      # úloha ešte beží
        Z.vrat_snimku(k, "rd-x")
    h.procesy = [{"upid": "hotova", "endtime": 1}]
    Z.vrat_snimku(k, "rd-x")
    assert ["pct", "unlock", "102"] in h.volania and h.stroje[102]["vratene"] == "rd-x"


@pytest.mark.parametrize("zamok, stav, nasilu", [("snapshot", "prepare", ["--force", "1"]), ("snapshot-delete", None, [])])
def test_po_vypadku_pocas_snimky_sa_stroj_odomkne_a_zapne(h, zamok, stav, nasilu):
    """Zamknutý stroj Proxmox po štarte počítača nezapne, dom by ostal bez Home Assistanta."""
    k = kontext(h)
    Z.snimka(k, "rd-x")
    s = h.stroje[101]
    s["conf"]["lock"], s["stav"] = zamok, "stopped"
    s["snimky"][0].update({"snapstate": stav} if stav else {})
    h.procesy = [{"upid": "bezi"}]
    with pytest.raises(Z.ChybaZalohy, match="nepodarilo zmazať na stroji redimo-domov-ha"):      # úloha ešte beží
        Z.zmaz_snimku(k, "rd-x")
    assert s["conf"]["lock"] == zamok
    h.procesy = [{"upid": "hotova", "endtime": 1}]
    Z.zmaz_snimku(k, "rd-x")
    assert ["qm", "delsnapshot", "101", "rd-x", *nasilu] in h.volania
    assert s["stav"] == "running" and "lock" not in s["conf"] and all(mena(h, i) == [] for i in h.stroje)


@pytest.mark.parametrize("zamok, snimka", [("backup", {"snapstate": "prepare"}), ("snapshot", {}), ("snapshot-delete", None)])
def test_cudzi_zamok_sa_pri_mazani_neodomkne(h, zamok, snimka):
    k = kontext(h)
    Z.snimka(k, "rd-x")
    s = h.stroje[101]
    s["conf"]["lock"] = zamok
    if snimka is None:
        s["snimky"].clear()
    else:
        s["snimky"][0].update(snimka)
    if snimka is None:
        Z.zmaz_snimku(k, "rd-x")
    else:
        with pytest.raises(Z.ChybaZalohy):
            Z.zmaz_snimku(k, "rd-x")
    assert s["conf"]["lock"] == zamok and ["qm", "unlock", "101"] not in h.volania


def test_ked_sa_odomknuty_stroj_nespusti_povie_to(h):
    k = kontext(h)
    Z.snimka(k, "rd-x")
    h.stroje[101]["conf"]["lock"], h.stroje[101]["stav"] = "snapshot-delete", "stopped"
    h.zlyhaj["qm start 101"] = "nejde"
    with pytest.raises(Z.ChybaZalohy, match="nespustil redimo-domov-ha"):
        Z.zmaz_snimku(k, "rd-x")


# --- výpadok prúdu alebo reštart uprostred zálohy ----------------------------------------------
# Zistené na skutočnom počítači: stroj ostal zamknutý, Proxmox ho po štarte nezapol a nevzala ho už ani ďalšia záloha.

VZDUMP = {"upid": "UPID:pve:1:2:3:vzdump::root@pam:", "type": "vzdump", "id": ""}


def _vypadok(h, id, zamok="snapshot-delete", snimka=True, **conf):
    s = h.stroje[id]
    s["conf"].update({"lock": zamok, "onboot": "1", **conf})
    s["stav"] = "stopped"
    if snimka:
        s["snimky"].append({"name": "vzdump", "description": "vzdump backup snapshot", "snaptime": TERAZ})
    return s


@pytest.mark.parametrize("id", CISLA.values())
@pytest.mark.parametrize("zamok, snimka", [("backup", True), ("backup", False), ("snapshot", True), ("snapshot-delete", True)])
def test_dom_sa_po_vypadku_uprostred_zalohy_zdvihne_sam(h, id, zamok, snimka):
    s, meno = _vypadok(h, id, zamok, snimka), h.stroje[id]["conf"]["hostname"]
    assert Z.zdvihni(kontext(h)) == ([meno], {})
    assert s["stav"] == "running" and "lock" not in s["conf"] and mena(h, id) == []
    assert Z.nacitaj_stav(h)["zdvihnute"]["stroje"] == [meno]
    h.volania.clear()
    assert Z.zdvihni(kontext(h)) == ([], {}) and h.zmeny() == []           # druhý raz už nie je čo


def test_kym_zaloha_alebo_ina_uloha_bezi_stroj_ostane_zamknuty(h):
    s = _vypadok(h, 102, "backup")
    for uloha in (VZDUMP, {"upid": "x", "type": "vzsnapshot", "id": "102"}):
        h.procesy = [uloha]
        assert Z.zdvihni(kontext(h)) == ([], {}) and h.zmeny() == [] and s["conf"]["lock"] == "backup"
        h.procesy = [{**uloha, "endtime": 1}]
    assert Z.zdvihni(kontext(h)) == (["redimo-domov-mozog"], {})


def test_snimka_sa_nemaze_kym_na_stroji_pracuje_zaloha_viacerych_strojov(h):
    """Takú úlohu Proxmox pri čísle stroja neukáže. Predtým by sa stroj odomkol pod bežiacou zálohou."""
    k = kontext(h)
    Z.snimka(k, "rd-x")
    h.stroje[102]["conf"]["lock"], h.procesy = "snapshot-delete", [VZDUMP]
    with pytest.raises(Z.ChybaZalohy, match="nepodarilo zmazať na stroji redimo-domov-mozog"):
        Z.zmaz_snimku(k, "rd-x")
    assert h.stroje[102]["conf"]["lock"] == "snapshot-delete" and ["pct", "unlock", "102"] not in h.volania


@pytest.mark.parametrize("zamok", ["rollback", "migrate", "create", "clone", "disk", "suspended", "mounted", None])
def test_inych_zamkov_sa_nedotkne(h, zamok):
    s = _vypadok(h, 102, zamok)
    if zamok is None:
        del s["conf"]["lock"]
    assert Z.zdvihni(kontext(h)) == ([], {}) and h.zmeny() == [] and mena(h, 102) == ["vzdump"]


def test_zmaze_len_snimku_proxmoxu_a_cudzi_stroj_necha(h):
    h.stroje[900] = {**stroj("mozog", 900), "conf": {"hostname": "moj", "lock": "backup", "onboot": "1"}, "stav": "stopped"}
    s = _vypadok(h, 102)
    s["snimky"] += [{"name": "rd-x", "description": "redimo-domov\n"}, {"name": "moja", "description": ""}]
    Z.zdvihni(kontext(h))
    assert mena(h, 102) == ["rd-x", "moja"] and h.stroje[900]["conf"]["lock"] == "backup" and h.stroje[900]["stav"] == "stopped"


def _mazanie_nejde(h, id, aj_nasilu):
    """Neúspešné mazanie snímky nechá stroj znova zamknutý, tak ako skutočný Proxmox."""
    povodne = h._vysledok

    def vysledok(cmd):
        if cmd[1:4] == ["delsnapshot", str(id), "vzdump"] and (aj_nasilu or "--force" not in cmd):
            h.stroje[id]["conf"]["lock"] = "snapshot-delete"
            return 1, "", "lvremove: contains a filesystem in use"
        return povodne(cmd)
    h._vysledok = vysledok


@pytest.mark.parametrize("aj_nasilu", [False, True])
def test_snimka_ktora_sa_neda_zmazat_dom_nezastavi(h, aj_nasilu):
    s = _vypadok(h, 102)
    _mazanie_nejde(h, 102, aj_nasilu)
    assert Z.zdvihni(kontext(h)) == (["redimo-domov-mozog"], {})
    assert s["stav"] == "running" and "lock" not in s["conf"] and mena(h, 102) == ["vzdump"] * aj_nasilu


def test_stroj_ktory_sa_s_pocitacom_nezapina_len_odomkne(h):
    s = _vypadok(h, 103, onboot="0")
    Z.zdvihni(kontext(h))
    assert s["stav"] == "stopped" and "lock" not in s["conf"]


def test_co_sa_nepodari_povie_a_ostatne_zdvihne(h):
    for id in (102, 103):
        _vypadok(h, id)
    h.zlyhaj["pct start 102"] = "nejde"
    k = kontext(h)
    Z.zdvihni_potichu(k)                                  # hodinový beh a nočná kontrola to len zapíšu a idú ďalej
    assert any("redimo-domov-mozog" in v and "nejde" in v for v in k.hlasenia)
    for id in (102, 103):
        _vypadok(h, id)
    hotove, zle = Z.zdvihni(kontext(h))
    assert hotove == ["redimo-domov-agenti"] and "nejde" in zle["redimo-domov-mozog"]
    vety = Z.opis_zdvihnutia(hotove, zle)
    assert "redimo-domov-agenti" in vety[0] and "nepodarilo" in vety[1] and "nejde" in vety[1]


def test_stroj_ktory_sa_neda_precitat_ostatne_nezdrzi(h, monkeypatch):
    s, povodne = _vypadok(h, 103), Z.nastavenie_stroja

    def nastavenie(hostitel, kluc, id):
        if id == 102:
            raise Z.ChybaPrikazu("Proxmox neodpovedal")
        return povodne(hostitel, kluc, id)
    monkeypatch.setattr(Z, "nastavenie_stroja", nastavenie)
    assert Z.zdvihni(kontext(h)) == (["redimo-domov-agenti"], {"redimo-domov-mozog": "Proxmox neodpovedal"})
    assert s["stav"] == "running"


def test_plny_disk_zdvihnutie_nezastavi(h, monkeypatch):
    s = _vypadok(h, 102)
    monkeypatch.setattr(h, "zapis", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "plno")))
    assert Z.zdvihni(kontext(h)) == (["redimo-domov-mozog"], {}) and s["stav"] == "running"


def test_snimka_aj_navrat_najprv_pockaju_na_zalohu(h, monkeypatch):
    k, pauzy = kontext(h), []

    def spi(s):
        pauzy.append(s)
        assert not any(v[1] in ("snapshot", "rollback") for v in h.zmeny()[zmien:])
        if len(pauzy) % 3 == 0:
            h.procesy = [{**VZDUMP, "endtime": 1}]
    monkeypatch.setattr(Z.time, "sleep", spi)
    for praca in (Z.snimka, Z.vrat_snimku):
        h.procesy, zmien = [VZDUMP], len(h.zmeny())
        praca(k, "rd-x")
    assert len(pauzy) == 6 and "Počkám" in k.hlasenia[0] and all(s["vratene"] == "rd-x" for s in h.stroje.values())


def test_po_hodine_cakania_to_povie_a_nic_nezmeni(h, monkeypatch):
    monkeypatch.setattr(Z, "CAKANIE_ZALOHY", 0)
    h.procesy = [VZDUMP]
    with pytest.raises(Z.ChybaZalohy, match="beží už vyše hodiny"):
        Z.snimka(kontext(h), "rd-x")
    assert h.zmeny() == []


def test_vratenie_povie_ze_sa_stroj_nespustil(h):
    k = kontext(h)
    Z.snimka(k, "rd-x")
    h.zlyhaj["qm start 101"] = "nejde"
    with pytest.raises(Z.ChybaZalohy, match="nespustil sa redimo-domov-ha"):
        Z.vrat_snimku(k, "rd-x")
    assert h.stroje[103]["stav"] == "running"


def test_zfs_s_novsou_snimkou_sa_nevracia_napoly(h):
    k = kontext(h)
    Z.snimka(k, "rd-x")
    h.stroje[103]["snimky"].append({"name": "moja", "description": "", "snaptime": TERAZ + 5})
    h.sklady["data"][0] = "zfspool"
    h.volania.clear()
    with pytest.raises(Z.ChybaZalohy, match="novšie snímky \\(moja\\)"):
        Z.vrat_snimku(k, "rd-x")
    assert h.zmeny() == []
    h.sklady["data"][0] = "lvmthin"                           # LVM-Thin sa vráti aj cez novšiu
    Z.vrat_snimku(k, "rd-x")


def test_zmazanie_skusi_vsetky_stroje_a_povie_kde_zostala(h):
    k = kontext(h)
    Z.snimka(k, "rd-x")
    h.zlyhaj["qm delsnapshot"] = "nejde"
    with pytest.raises(Z.ChybaZalohy, match="nepodarilo zmazať na stroji redimo-domov-ha"):
        Z.zmaz_snimku(k, "rd-x")
    assert mena(h, 101) == ["rd-x"] and mena(h, 102) == mena(h, 103) == []


def test_poskodene_udaje_nie_su_prazdne_udaje(h):
    h.subory[Z.STAV_SUBOR] = b"{"
    with pytest.raises(Z.ChybaZalohy, match="nedá prečítať"):
        Z.zapis_stav(h, x=1)
    assert h.subory[Z.STAV_SUBOR] == b"{"
    h._pvesh = lambda cmd: (0, "nie json", "")
    with pytest.raises(Z.ChybaZalohy, match="nečitateľnú"):
        Z.pvesh(h, "/cluster/backup")
    h._pvesh = lambda cmd: (0, "{}", "")
    with pytest.raises(Z.ChybaZalohy, match="nevrátil"):
        Z.pvesh_zoznam(h, "/cluster/backup")
