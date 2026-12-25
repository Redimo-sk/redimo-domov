"""Testy pre krok 01-stroje cez falošného hostiteľa Proxmoxu.

Falošný hostiteľ si drží zoznam strojov, úložiská, sťahovania v „sklade"
a odpovedá na použité príkazy; každý volaný príkaz si zaznamená.
"""
import copy
import hashlib
import json

import pytest

from rd import kontext as KC
from rd import kroky as K
from rd.kroky import k01_stroje as k01
from rd.stroj import ChybaPrikazu, Stroj, Vystup

FAKE_XZ = b"fiktivny-xz-obsah"
FAKE_QCOW2 = b"fiktivny-qcow2-obsah"

PVESM_OBOJE = (
    "Name        Type     Status        Total      Used   Available  Use%\n"
    "local       dir      active     100000000   1000000    99000000   1.00%\n"
    "data        lvmthin  active     500000000   1000000   499000000   0.20%\n"
    "zaloha      nfs      inactive    50000000   1000000    49000000   2.00%\n"
)
PVESM_LEN_IMAGES = (
    "Name        Type     Status        Total      Used   Available  Use%\n"
    "local       dir      active     100000000   1000000    99000000   1.00%\n"
    "data        lvmthin  active     500000000   1000000   499000000   0.20%\n"
)
PVESM_LEN_ROOTDIR = (
    "Name        Type     Status        Total      Used   Available  Use%\n"
    "data        lvmthin  active     500000000   1000000   499000000   0.20%\n"
)
PVEAM_DOSTUPNE = (
    "system          debian-12-standard_12.7-1_amd64.tar.zst\n"
    "system          debian-13-standard_13.1-1_amd64.tar.zst\n"
    "system          debian-13-standard_13.10-2_amd64.tar.zst\n"
    "system          debian-13-standard_13.2-1_amd64.tar.zst\n"
    "turnkeylinux    debian-12-turnkey-core_12.1-1_amd64.tar.gz\n"
)


class FalosnyProxmox(Stroj):
    """Hostiteľ Proxmoxu s stavom v pamäti; odpovedá na príkazy kroku 01."""

    def __init__(self, stiahnutia, ha_spojenie="200", zly_odtlacok=False):
        self.meno = "proxmox"
        self.volania = []
        self.stroje = {}            # id -> meno, tagy, stav, druh, disk_gb, adresa
        self.dalsie_id = 101
        self.sklad = {}             # cesta -> bytes (stiahnutia, stroje.json)
        self.sablony = set()
        self.stiahnutia = stiahnutia
        self.stiahnutia_cesta = ""
        self.ha_spojenie = ha_spojenie
        self.zly_odtlacok = zly_odtlacok
        self.zlyhat = {}            # meno -> True: vytvorenie raz zlyhá

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        cmd = list(prikaz)
        self.volania.append(cmd)
        self.vstup = vstup
        kod, text, chyba = self._spusti(cmd)
        if over and kod != 0:
            raise ChybaPrikazu(f"'{cmd[0]}' skončil kódom {kod}: {chyba.strip()}")
        return Vystup(kod, text, chyba)

    def _spusti(self, cmd):
        a = cmd[0]
        if a == "pvesh":
            if cmd[1:3] == ["get", "/cluster/resources"]:
                data = [
                    {"vmid": i, "name": s["meno"], "status": s["stav"],
                     "type": "qemu" if s["druh"] == "vm" else "lxc", "tags": ";".join(s["tagy"])}
                    for i, s in self.stroje.items()
                ]
                return (0, json.dumps(data), "")
            if cmd[1:3] == ["get", "/cluster/nextid"]:
                return (0, f"{self.dalsie_id}\n", "")
        if a == "pvesm":
            if "--content" in cmd:
                obsah = cmd[cmd.index("--content") + 1]
                if obsah == "images":
                    return (0, PVESM_LEN_IMAGES, "")
                if obsah == "rootdir":
                    return (0, PVESM_LEN_ROOTDIR, "")
                if obsah == "vztmpl":        # ako predvolený Proxmox: šablóny vie len local
                    return (0, "\n".join(PVESM_OBOJE.splitlines()[:2]), "")
            return (0, PVESM_OBOJE, "")
        if a == "pveam":
            if cmd[1] == "update":
                return (0, "", "")
            if cmd[1] == "available":
                return (0, PVEAM_DOSTUPNE, "")
            if cmd[1] == "list":
                return (0, "".join(f"{m}\n" for m in sorted(self.sablony)), "")
            if cmd[1] == "download":
                self.sablony.add(cmd[3])
                return (0, "", "")
        if a == "curl":
            if "-w" in cmd:                     # HTTP kontrola (vráti kód)
                return (0, self.ha_spojenie, "")
            if "-o" in cmd:                     # sťahovanie súboru
                cesta = cmd[cmd.index("-o") + 1]
                self.sklad[cesta] = b"zly-obsah" if self.zly_odtlacok else FAKE_XZ
                return (0, "", "")
            return (0, "", "")
        if a == "sha256sum":
            assert "--check" in cmd
            digest, cesta = self.vstup.split()
            return (0 if hashlib.sha256(self.sklad[cesta]).hexdigest() == digest else 1, "", "")
        if a == "sh":                           # rozbalenie obrazu
            assert self.sklad[cmd[4]] == FAKE_XZ
            self.sklad[cmd[5]] = FAKE_QCOW2
            return (0, "", "")
        if a == "mv":
            self.sklad[cmd[-1]] = self.sklad.pop(cmd[-2])
            return (0, "", "")
        if a == "rm":
            self.sklad.pop(cmd[-1], None)
            return (0, "", "")
        if a in ("mkdir", "test"):
            if a == "test" and cmd[1] == "-f":
                return (0 if cmd[2] in self.sklad else 1, "", "")
            return (0, "", "")
        if a == "qm":
            return self._qm(cmd)
        if a == "pct":
            return self._pct(cmd)
        return (0, "", "")

    def _qm(self, cmd):
        pod = cmd[1]
        if pod == "create":
            id = int(cmd[2])
            meno = cmd[cmd.index("--name") + 1]
            tagy = cmd[cmd.index("--tags") + 1].split(",")
            self.stroje[id] = {"meno": meno, "tagy": tagy, "stav": "stopped",
                               "druh": "vm", "disk_gb": 2, "adresa": "192.0.2.10",
                               "siet": "virtio=00:00:5E:00:53:01,bridge=vmbr0"}
            self._zdroje(id, cmd)
            self.stroje[id]["bezi_s"] = self.stroje[id]["zdroje"]
            self.dalsie_id = max(self.dalsie_id, id + 1)
            return (0, "", "")
        if pod == "config":
            s = self.stroje.get(int(cmd[2]))
            if not s:
                return (1, "", "no such vm")
            return (0, self._nastavenie(int(cmd[2]), "bezi_s" if "--current" in cmd else "zdroje", "scsi0"), "")
        if pod == "set":                        # prejaví sa až po vypnutí a zapnutí
            self._zdroje(int(cmd[2]), cmd)
            return (0, "", "")
        if pod == "resize":
            self.stroje[int(cmd[2])]["disk_gb"] = int(cmd[4].rstrip("G"))
            return (0, "", "")
        if pod == "start":
            self.stroje[int(cmd[2])]["stav"] = "running"
            return (0, "", "")
        if pod == "status":
            s = self.stroje.get(int(cmd[2]))
            return (0, f"status: {s['stav']}\n" if s else "status: stopped\n", "")
        if pod == "guest":
            s = self.stroje.get(int(cmd[3]), {})
            if cmd[4] == "network-get-interfaces":
                data = [{"name": "eth0", "ip-addresses": [
                    {"ip-address": "127.0.0.1", "ip-address-type": "ipv4", "prefix": 8},
                    {"ip-address": s.get("adresa", "192.0.2.10"),
                     "ip-address-type": "ipv4", "prefix": 24},
                ]}]
                return (0, json.dumps(data), "")
            return (0, "", "")
        return (0, "", "")

    def _zdroje(self, id, cmd):
        self.stroje[id]["zdroje"] = (cmd[cmd.index("--cores") + 1], cmd[cmd.index("--memory") + 1])

    def _nastavenie(self, id, ktore, disk):
        s = self.stroje[id]
        dns = f"nameserver: {s['dns']}\n" if s.get("dns") else ""
        zamok = f"lock: {s['zamok']}\n" if s.get("zamok") else ""
        return (f"cores: {s[ktore][0]}\n{zamok}memory: {s[ktore][1]}\nnet0: {s['siet']}\n{dns}"
                f"{disk}: data:vm-{id}-disk-0,size={s['disk_gb']}G\n")

    def _pct(self, cmd):
        pod = cmd[1]
        if pod == "config":
            if int(cmd[2]) not in self.stroje:
                return (2, "", "Configuration file does not exist")
            return (0, self._nastavenie(int(cmd[2]), "zdroje", "rootfs"), "")
        if pod == "set":
            self._zdroje(int(cmd[2]), cmd)
            return (0, "", "")
        if pod == "resize":
            self.stroje[int(cmd[2])]["disk_gb"] = int(cmd[4].rstrip("G"))
            return (0, "", "")
        if pod == "create":
            id = int(cmd[2])
            meno = cmd[cmd.index("--hostname") + 1]
            if self.zlyhat.get(meno):
                self.zlyhat[meno] = False
                return (1, "", "simulovana chyba vytvorenia")
            self.stroje[id] = {"meno": meno, "tagy": cmd[cmd.index("--tags") + 1].split(","),
                               "stav": "stopped", "druh": "ct", "adresa": "192.0.2.20",
                               "disk_gb": int(cmd[cmd.index("--rootfs") + 1].split(":")[1]),
                               "siet": cmd[cmd.index("--net0") + 1] + ",hwaddr=00:00:5E:00:53:02,type=veth",
                               "dns": cmd[cmd.index("--nameserver") + 1] if "--nameserver" in cmd else None}
            self._zdroje(id, cmd)
            self.dalsie_id = max(self.dalsie_id, id + 1)
            return (0, "", "")
        if pod == "start":
            self.stroje[int(cmd[2])]["stav"] = "running"
            return (0, "", "")
        if pod == "exec":
            s = self.stroje.get(int(cmd[2]))
            bezi = bool(s and s["stav"] == "running")
            rest = cmd[4:]
            if rest[0] == "getent":
                return (0, "192.0.2.53 deb.debian.org\n", "") if bezi else (1, "", "")
            if rest[0] == "ip":
                return (0, f"2: eth0    inet {s['adresa']}/24 scope global eth0\n", "") \
                    if bezi else (1, "", "")
            return (0, "", "")
        return (0, "", "")

    def citaj(self, cesta):
        self.volania.append(["citaj", cesta])
        if cesta == self.stiahnutia_cesta:
            return json.dumps(self.stiahnutia).encode()
        if cesta in self.sklad:
            return self.sklad[cesta]
        raise OSError(cesta)

    def zapis(self, cesta, obsah, *, prava=0o644, vlastnik="root:root"):
        self.volania.append(["zapis", cesta])
        self.sklad[cesta] = obsah.encode() if isinstance(obsah, str) else obsah


@pytest.fixture
def prostredie(tmp_path, monkeypatch):
    """Falošný Proxmox + Kontext s najmenšou zostavou; cesty sú v tmp_path."""
    stiahnutia = {"subory": {"haos": {
        "url": "https://example.invalid/haos_ova-18.4.qcow2.xz",
        "sha256": hashlib.sha256(FAKE_XZ).hexdigest(),
        "velkost": len(FAKE_XZ),
    }}}
    cesta_stiahnuti = tmp_path / "stiahnutia.json"
    cesta_stiahnuti.write_text(json.dumps(stiahnutia), encoding="utf-8")
    stroje_subor = tmp_path / "stroje.json"
    monkeypatch.setattr(k01, "STIAHNUTIA_SUBOR", str(cesta_stiahnuti))
    monkeypatch.setattr(k01, "STROJE_SUBOR", str(stroje_subor))
    monkeypatch.setattr(k01, "SKLAD_STIAHNUTI", str(tmp_path / "sklad"))
    fake = FalosnyProxmox(stiahnutia)
    fake.stiahnutia_cesta = str(cesta_stiahnuti)
    kontext = K.Kontext(
        stroje={"hostitel": fake, "ha": None, "mozog": None, "agenti": None},
        nastavenie={"zostava": "najmensia", "ulozisko": None, "most": "vmbr0",
                    "siet": {"rezim": "dhcp"},
                    "stroje": copy.deepcopy(KC.ZOSTAVY["najmensia"])},
        profil=None, zapis=lambda m: None,
    )
    return fake, kontext, stroje_subor


def prikazy(fake, meno):
    return [v for v in fake.volania if v and v[0] == meno]


# --- čisté rozbory -----------------------------------------------------------

def test_rozbor_zdrojov():
    text = json.dumps([
        {"vmid": 101, "name": "redimo-domov-ha", "status": "running", "tags": "redimo-domov", "type": "qemu"},
        {"vmid": 102, "name": "iny", "status": "stopped", "tags": ""},
    ])
    z = k01.rozbor_zdrojov(text)
    assert z[0] == {"vmid": 101, "meno": "redimo-domov-ha", "stav": "running",
                    "tagy": ["redimo-domov"], "druh": "vm"}
    assert z[1]["tagy"] == []
    for zle in ("zly json", "{}", ""):          # nečitateľný zoznam nesmie znamenať „nič neexistuje“
        with pytest.raises(k01.ChybaStroje):
            k01.rozbor_zdrojov(zle)


def test_vyber_ulozisko_najvacsie_spolocne_aktivne():
    images = k01.rozbor_pvesm_aktivne(PVESM_LEN_IMAGES)
    rootdir = k01.rozbor_pvesm_aktivne(PVESM_LEN_ROOTDIR)
    assert k01.vyber_ulozisko(images, rootdir) == "data"
    assert k01.vyber_ulozisko({"a": 1}, {"b": 2}) is None
    assert "zaloha" not in k01.rozbor_pvesm_aktivne(PVESM_OBOJE)   # neaktívne sa neberú


def test_rozbor_sablon_najnovsia_debian13():
    assert k01.rozbor_sablon(PVEAM_DOSTUPNE) == \
        "debian-13-standard_13.10-2_amd64.tar.zst"
    assert k01.rozbor_sablon("system debian-12-standard_12.7-1_amd64.tar.zst\n") is None


def test_rozbory_male():
    assert k01.rozbor_nextid("105\n") == 105
    assert k01.rozbor_nextid("xyz") is None
    assert k01.velkost_gb("data:vm-101-disk-0,size=32G") == 32
    assert k01.velkost_gb("data:vm-101-disk-0,iothread=1,size=512M") == 0.5
    assert k01.velkost_gb("data:vm-101-disk-0,size=1T") == 1024
    assert k01.velkost_gb("") == 0
    assert k01.rozbor_nastavenia("cores: 4\nnet0: name=eth0,ip=dhcp\n") == {"cores": "4", "net0": "name=eth0,ip=dhcp"}


# --- sprav() -----------------------------------------------------------------

def test_sprav_vytvori_tri_stroje_a_zapise_id(prostredie):
    fake, k, stroje_subor = prostredie
    k01.KROK.sprav(k)
    mena = {s["meno"]: s for s in fake.stroje.values()}
    assert set(mena) == {"redimo-domov-ha", "redimo-domov-mozog", "redimo-domov-agenti"}
    assert all("redimo-domov" in s["tagy"] for s in fake.stroje.values())
    assert all(s["stav"] == "running" for s in fake.stroje.values())
    # ids hneď uložené do stroje.json
    data = json.loads(fake.sklad[str(stroje_subor)].decode("utf-8"))
    assert data["ha"]["druh"] == "vm" and data["mozog"]["druh"] == "ct"
    assert sorted(z["id"] for z in data.values()) == [101, 102, 103]
    # ha: vytvorený, zväčšený (cieľ 32 G > 2 G), spustený; úložisko „data“ (jediné spoločné)
    create = next(v for v in fake.volania if v[:2] == ["qm", "create"])
    assert "--name" in create and "redimo-domov-ha" in create
    assert any("data:0,import-from=" in c for c in create)
    assert any(v[:2] == ["qm", "resize"] and v[-1] == "32G" for v in fake.volania)
    assert any(v[:2] == ["qm", "start"] for v in fake.volania)
    # kontajnery: pct create so šablónou a pct start
    pct_create = [v for v in fake.volania if v[:2] == ["pct", "create"]]
    assert len(pct_create) == 2
    assert all("local:vztmpl/debian-13-standard_13.10-2_amd64.tar.zst" in v for v in pct_create)
    assert any("ip=dhcp" in c for v in pct_create for c in v)
    assert len(prikazy(fake, "pct")) >= 4
    # obraz: stiahnutý, odtlačok overený PRED rozbalením
    idx_sha = next(i for i, v in enumerate(fake.volania) if v[0] == "sha256sum")
    idx_xz = next(i for i, v in enumerate(fake.volania) if v[0] == "sh")
    assert idx_sha < idx_xz
    assert any(v[0] == "curl" and "--proto" in v and "=https" in v for v in fake.volania)


def test_druhy_beh_nic_nevytvori(prostredie):
    fake, k, _ = prostredie
    k01.KROK.sprav(k)
    fake.volania.clear()
    k01.KROK.sprav(k)
    assert not any(v[:2] in (["qm", "create"], ["pct", "create"]) for v in fake.volania)
    assert not any(v[0] == "curl" and "-o" in v for v in fake.volania)
    assert not any("start" in v or v[0] == "zapis" for v in fake.volania)


def test_cudzi_stroj_s_rovnakym_menom_je_chyba_bez_zmeny(prostredie):
    fake, k, _ = prostredie
    fake.stroje[100] = {"meno": "redimo-domov-ha", "tagy": ["cudzi"], "stav": "running",
                         "druh": "vm", "disk_gb": 8, "adresa": "192.0.2.99"}
    with pytest.raises(k01.ChybaStroje) as e:
        k01.KROK.sprav(k)
    assert "cudzí stroj" in str(e.value) or "bez značky" in str(e.value)
    assert not any(v[:2] in (["qm", "create"], ["pct", "create"]) for v in fake.volania)
    assert len(fake.stroje) == 1


def test_zly_odtlacok_zastavi_pred_rozbalenim(tmp_path, monkeypatch):
    # vlastné prostredie so zlým odtlačkom stiahnutého súboru
    stiahnutia = {"subory": {"haos": {
        "url": "https://example.invalid/haos.qcow2.xz",
        "sha256": hashlib.sha256(b"spravny").hexdigest(), "velkost": 7}}}
    cesta = tmp_path / "stiahnutia.json"
    cesta.write_text(json.dumps(stiahnutia), encoding="utf-8")
    monkeypatch.setattr(k01, "STIAHNUTIA_SUBOR", str(cesta))
    monkeypatch.setattr(k01, "STROJE_SUBOR", str(tmp_path / "stroje.json"))
    monkeypatch.setattr(k01, "SKLAD_STIAHNUTI", str(tmp_path / "sklad"))
    fake = FalosnyProxmox(stiahnutia, zly_odtlacok=True)
    fake.stiahnutia_cesta = str(cesta)
    k = K.Kontext(stroje={"hostitel": fake, "ha": None, "mozog": None, "agenti": None},
                  nastavenie={"zostava": "najmensia", "ulozisko": None, "most": "vmbr0",
                              "siet": {"rezim": "dhcp"},
                              "stroje": copy.deepcopy(KC.ZOSTAVY["najmensia"])},
                  profil=None, zapis=lambda m: None)
    with pytest.raises(k01.ChybaStroje) as e:
        k01.KROK.sprav(k)
    assert "Odtlačok" in str(e.value)
    assert not any(v[0] == "sh" for v in fake.volania)          # nerozbalilo sa
    assert not any(v[:2] == ["qm", "create"] for v in fake.volania)
    zle = [c for c in fake.sklad if c.endswith(".zly")]
    assert len(zle) == 1                                         # premenované na .zly


def test_stary_dns_po_prechode_na_adresu_zo_smerovaca():
    cfg = KC.ZOSTAVY["najmensia"]["mozog"]
    dnes = {"cores": str(cfg["jadra"]), "memory": str(cfg["pamat"]), "rootfs": f"local:{cfg['disk']}G,size={cfg['disk']}G",
            "net0": "name=eth0,bridge=vmbr0,ip=dhcp"}
    assert k01.rozdiely("mozog", dnes, cfg, "vmbr0", {"rezim": "dhcp"}) == []
    assert k01.rozdiely("mozog", {**dnes, "nameserver": "192.0.2.1"}, cfg, "vmbr0", {"rezim": "dhcp"}) == ["iné nastavenie siete"]


def test_nasucho_vypise_plan_a_nic_nezmeni(prostredie):
    fake, k, _ = prostredie
    skuska = K.nasucho(k)
    k01.KROK.sprav(skuska)
    plan = skuska.stroje["hostitel"].zaznam
    assert any(z.get("prikaz", [])[:2] == ["qm", "create"] for z in plan)
    assert any(z.get("prikaz", [])[:2] == ["pct", "create"] for z in plan)
    assert fake.stroje == {} and fake.sklad == {}                # nič skutočne nezmenené


def test_prerusenie_dokonci_len_treti(prostredie):
    fake, k, stroje_subor = prostredie
    fake.zlyhat["redimo-domov-agenti"] = True
    with pytest.raises(ChybaPrikazu):
        k01.KROK.sprav(k)
    assert len(fake.stroje) == 2                                  # ha a mozog hotové
    next(s for s in fake.stroje.values() if s["meno"].endswith("mozog"))["stav"] = "stopped"
    fake.sklad.pop(str(stroje_subor))                             # výpadok pred zápisom čísla stroja
    fake.volania.clear()
    k01.KROK.sprav(k)
    vytvorenia = [v for v in fake.volania if v[:2] in (["qm", "create"], ["pct", "create"])]
    assert len(vytvorenia) == 1 and vytvorenia[0][0] == "pct"
    assert "redimo-domov-agenti" in vytvorenia[0]
    data = json.loads(fake.sklad[str(stroje_subor)].decode("utf-8"))
    assert set(data) == {"ha", "mozog", "agenti"}
    assert all(s["stav"] == "running" for s in fake.stroje.values())


@pytest.mark.parametrize("meno, zamok, rada", [
    ("mozog", "snapshot-delete", ["zalohy zdvihni", "pct unlock 102", "pct start 102"]),
    ("ha", "backup", ["zalohy zdvihni", "qm unlock 101", "qm start 101"]), ("agenti", "rollback", ["pct unlock 103"])])
def test_o_zamknutom_stroji_povie_preco_stoji_a_co_s_tym(prostredie, meno, zamok, rada):
    fake, k, _ = prostredie
    k01.KROK.sprav(k)
    s = next(s for s in fake.stroje.values() if s["meno"].endswith(meno))
    s["stav"], s["zamok"] = "stopped", zamok
    z = next(z for z in K.over_krok(k01.KROK, k) if not z.ok)
    assert f"redimo-domov-{meno} stojí" in z.co and zamok in z.co and all(r in z.rada for r in rada)
    assert ("zalohy zdvihni" in z.rada) is (zamok != "rollback")


def test_ziadny_prikaz_nezmaze_ani_nezastavi(prostredie):
    fake, k, _ = prostredie
    k01.KROK.sprav(k)
    skuska = K.nasucho(k)
    k01.KROK.sprav(skuska)
    plan = [z["prikaz"] for z in skuska.stroje["hostitel"].zaznam if "prikaz" in z]
    for cmd in fake.volania + plan:
        if not cmd or cmd[0] in ("citaj", "zapis"):
            continue
        for token in cmd:
            assert token not in ("destroy", "stop", "shutdown"), cmd


# --- over() ------------------------------------------------------------------

def test_over_vsetko_ok(prostredie):
    fake, k, _ = prostredie
    k01.KROK.sprav(k)
    z = k01.KROK.over(k)
    assert len(z) == 11
    assert all(z.ok for z in z), [z.co for z in z if not z.ok]
    rada = next(x.co for x in z if "V routeri rezervujte" in x.co)
    assert "ha 192.0.2.10 (MAC 00:00:5E:00:53:01)" in rada and "mozog 192.0.2.20 (MAC 00:00:5E:00:53:02)" in rada


def test_zmena_zostavy_upravi_aj_existujuce_stroje(prostredie):
    fake, k, _ = prostredie
    k01.KROK.sprav(k)
    k.nastavenie["stroje"] = copy.deepcopy(KC.ZOSTAVY["odporucana"])
    ine = [x.co for x in k01.KROK.over(k) if not x.ok]
    assert len(ine) == 3 and "pamäť 5120 namiesto 8192 MB" in ine[1] and "disk 40 GB namiesto 100 GB" in ine[1]
    k01.KROK.sprav(k)
    assert {s["disk_gb"] for s in fake.stroje.values()} == {64, 100}
    ine = [x for x in k01.KROK.over(k) if not x.ok]          # pamäť bežiaceho HA platí až po zapnutí
    assert len(ine) == 1 and "redimo-domov-ha" in ine[0].co and "vypnete a zapnete" in ine[0].rada
    fake.stroje[101]["bezi_s"] = fake.stroje[101]["zdroje"]
    assert all(x.ok for x in k01.KROK.over(k))
    fake.volania.clear()
    k.nastavenie["stroje"] = copy.deepcopy(KC.ZOSTAVY["najmensia"])
    k01.KROK.sprav(k)
    assert not any("resize" in v for v in fake.volania)      # disk sa nikdy nezmenšuje


def test_over_ina_siet_druh_a_zle_cisla(prostredie):
    fake, k, stroje_subor = prostredie
    k01.KROK.sprav(k)
    fake.stroje[102]["siet"] = fake.stroje[102]["siet"].replace("vmbr0", "vmbr1")
    fake.sklad[str(stroje_subor)] = b'{"ha": {"id": 999, "druh": "vm"}}'
    ine = [x.co for x in k01.KROK.over(k) if not x.ok]
    assert len(ine) == 2 and "siete" in ine[0] and "nesedia" in ine[1]
    fake.stroje[102]["druh"] = "vm"
    with pytest.raises(k01.ChybaStroje, match="iného druhu"):
        k01.KROK.sprav(k)


def test_pevna_siet_aj_dns_a_cislo_zaniknuteho_stroja(prostredie):
    fake, k, stroje_subor = prostredie
    k.nastavenie["siet"] = {"rezim": "pevna", "brana": "192.0.2.1", "dns": "192.0.2.1", "maska": 24,
                            "adresy": {"ha": "192.0.2.10", "mozog": "192.0.2.20", "agenti": "192.0.2.20"}}
    k01.KROK.sprav(k)
    assert all(x.ok for x in k01.KROK.over(k)), [x.co for x in k01.KROK.over(k) if not x.ok]
    fake.stroje[102]["dns"] = "192.0.2.99"
    assert [x.co for x in k01.KROK.over(k) if not x.ok] == [
        "Stroj redimo-domov-mozog nezodpovedá zostave: iné nastavenie siete."]
    fake.stroje[102]["dns"] = "192.0.2.1"
    fake.sklad[str(stroje_subor)] = json.dumps(
        {**json.loads(fake.sklad[str(stroje_subor)]), "stary": {"id": 7, "druh": "ct"}}).encode()
    assert not all(x.ok for x in k01.KROK.over(k))
    k01.KROK.sprav(k)
    assert all(x.ok for x in k01.KROK.over(k)) and b"stary" not in fake.sklad[str(stroje_subor)]


def test_stary_rozbaleny_obraz_sa_nepouzije(prostredie):
    fake, k, _ = prostredie
    stary = k01.os.path.join(k01.SKLAD_STIAHNUTI, "haos_ova-18.4.qcow2")
    fake.sklad[stary] = b"podstrceny obraz"
    k01.KROK.sprav(k)
    assert any(v[0] == "sh" for v in fake.volania)           # rozbalil sa overený archív
    assert stary not in fake.sklad and stary + ".xz" in fake.sklad


def test_over_uvitacia_stranka_este_nie_je_home_assistant(prostredie):
    fake, k, _ = prostredie
    k01.KROK.sprav(k)
    for kod in ("000", "302", "401", "404"):
        fake.ha_spojenie = kod
        ha = next(z for z in k01.KROK.over(k) if "http://" in z.co)
        assert ha.ok is False and "pripravuje" in ha.co and "20 minút" in ha.rada
    assert any(v[0] == "curl" and v[-1].endswith("/manifest.json") for v in fake.volania)


def test_over_bez_strojov_nehotovy(prostredie):
    fake, k, _ = prostredie
    z = k01.KROK.over(k)
    assert not all(z.ok for z in z)
    assert "redimo-domov-ha" in z[0].co
