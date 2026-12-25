"""Testy kroku 12-zalohy: denná úloha, kontrola a skúška obnovy cez falošný Proxmox."""
import json
import re

import pytest

from rd import kroky as K
from rd import zaloha as Z
from rd.kroky import k12_zalohy as k12
from rd.stroj import ChybaPrikazu
from testy.test_kroky import _spustac
from testy.test_zaloha import CISLA, TERAZ, FalosnyProxmox, kontext

ZAL = {"ulozisko": "zalohy", "cas": "03:30", "drz": {"denne": 7, "tyzdenne": 4, "mesacne": 3}}
HODINA, DEN = 3600, 86400


def zaloha(id, vek=5 * HODINA, **ine):
    druh = "qemu" if id == 101 else "lxc"
    return {"volid": f"zalohy:backup/vzdump-{druh}-{id}-{vek}.zst", "vmid": id, "ctime": TERAZ - vek, **ine}


@pytest.fixture
def h(tmp_path, monkeypatch):
    monkeypatch.setattr(k12, "ZAMOK", str(tmp_path / "zamok"))
    return FalosnyProxmox()


@pytest.fixture
def krok():
    return k12.Zalohy(cas=lambda: TERAZ, cakaj=lambda s: None)


@pytest.fixture
def hotovy(h, krok):
    """Nastavená úloha, čerstvé zálohy a úspešná skúška obnovy."""
    k = kontext(h, zalohy=ZAL)
    krok.sprav(k)
    h.zalohy = [zaloha(i) for i in CISLA.values()]
    assert krok.skus_obnovu(k) == 0
    h.volania.clear()
    return k


def zle(krok, k):
    return [z for z in K.over_krok(krok, k) if not z.ok]


# --- úloha dennej zálohy -------------------------------------------------------

def test_bez_nastavenia_nic_nespusti_a_povie_co_vybrat(h, krok):
    k = kontext(h, zalohy=None)
    krok.sprav(k)
    assert krok.skus_obnovu(k) == 3
    z = krok.over(k)
    assert h.volania == [] and len(z) == 1 and not z[0].ok and K.kod(z) == 3 and "zalohy odlozit" in z[0].rada
    for text in (*k.hlasenia, z[0].rada, krok.clovek):
        assert "iný disk" in text and "sieťový disk" in text and "USB disk" in text and "Nikdy nie na disk" in text


def test_zalohu_smie_clovek_odlozit_a_rovnako_lahko_sa_k_nej_vratit(h, krok):
    k = kontext(h, zalohy=None)
    assert krok.odloz(k) == 0 and "nezálohuje" in k.hlasenia[-1] and "zalohy pokracovat" in k.hlasenia[-1]
    z = K.over_krok(krok, k)
    assert K.kod(z) == 0 and z[0].priznaj                                       # krok nezdrží, ale prizná sa k tomu
    assert f"Zálohu ste {k12.datum(TERAZ)} odložili. Domácnosť sa nezálohuje." in z[0].co and "heslá" in z[0].co
    krok.cas = lambda: TERAZ + DEN
    assert krok.odloz(k) == 0 and stav(h)["odlozena"] == TERAZ                  # druhý raz dátum neposunie
    assert krok.pokracuj(k) == 0 and "odlozena" not in stav(h) and "Vyberte, kam" in k.hlasenia[-1]
    assert K.kod(K.over_krok(krok, k)) == 3


def test_prikaz_zalohy(h, krok, monkeypatch, capsys):
    domov, k = _spustac(), kontext(h, zalohy=None)
    k.zapis = print
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: k)
    monkeypatch.setattr(domov.K, "nacitaj_kroky", lambda *a: {"12-zalohy": krok})
    assert domov.main(["over", "12-zalohy"]) == 3 and domov.main(["zalohy", "odlozit"]) == 0
    assert "Záloha je odložená." in capsys.readouterr().out
    assert domov.main(["over", "12-zalohy"]) == 0 and "nezálohuje" in capsys.readouterr().out
    assert domov.main(["zalohy", "pokracovat", "--json"]) == 0
    assert "zrušené" in json.loads(capsys.readouterr().out)["hlasenia"][0] and domov.main(["over", "12-zalohy"]) == 3
    with pytest.raises(SystemExit):
        domov.main(["zalohy", "zmazat"])


def test_s_vybranym_miestom_niet_co_odkladat_a_odlozenie_zanikne(h, krok):
    assert krok.odloz(kontext(h, zalohy=None)) == 0
    k = kontext(h, zalohy=ZAL)
    assert krok.odloz(k) == 1 and "Nie je čo odkladať" in k.hlasenia[-1]
    assert not any("odložili" in z.co for z in K.over_krok(krok, k))
    krok.sprav(k)
    assert "odlozena" not in stav(h)


def test_kym_nie_je_prva_zaloha_caka_sa_len_na_cloveka(h, krok):
    k = kontext(h, zalohy=ZAL)
    assert K.kod(K.over_krok(krok, k)) == 1                                     # úlohu ešte nenastavil krok
    krok.sprav(k)
    z = zle(krok, k)
    assert K.kod(z) == 3 and "Run now" in z[0].rada and "Najprv musí vzniknúť prvá záloha" in z[-1].rada
    h.zalohy = [zaloha(i) for i in CISLA.values()]
    assert [x.co for x in zle(krok, k)] == ["Obnova zo zálohy ešte nebola vyskúšaná."] and K.kod(zle(krok, k)) == 1


def test_uloha_vznikne_raz_a_cudzia_ostane(h, krok):
    cudzia = {"id": "moja", "comment": "fotky", "vmid": "101", "storage": "zalohy"}
    h.ulohy = [dict(cudzia)]
    k = kontext(h, zalohy=ZAL)
    krok.sprav(k)
    krok.sprav(k)
    assert h.ulohy[0] == cudzia and len(h.ulohy) == 2
    u = h.ulohy[1]
    assert (u["vmid"], u["mode"], u["compress"], u["schedule"], u["storage"], u["enabled"]) == (
        "101,102,103", "snapshot", "zstd", "03:30", "zalohy", "1")
    assert u["prune-backups"] == "keep-daily=7,keep-weekly=4,keep-monthly=3"
    assert any("kto má zálohu, má aj heslá" in m for m in k.hlasenia)


def test_vypnuta_a_zmenena_uloha_sa_zosuladi(h, krok, hotovy):
    h.ulohy[0].update({"enabled": 0, "node": "iny", "vmid": "103,102", "prune-backups": {"keep-daily": "7"}})
    co = zle(krok, hotovy)[0].co
    assert all(p in co for p in ("enabled", "node", "vmid", "prune-backups"))
    krok.sprav(hotovy)
    assert zle(krok, hotovy) == [] and len(h.ulohy) == 1 and "node" not in h.ulohy[0]


def test_strazca_hlasu_sa_dozvie_kedy_je_zaloha(h, krok):
    """Zastavený stroj počas zálohy nie je porucha. Čas dostane, len keď sa zmenil."""
    zapisy = []

    class Mozog:
        def citaj(self, cesta):
            if not zapisy:
                raise ChybaPrikazu(cesta)
            return zapisy[-1][1].encode()

        def zapis(self, cesta, text, prava=0o600):
            zapisy.append((cesta, text, prava))
    k = kontext(h, zalohy=ZAL)
    k.stroje["mozog"] = Mozog()
    for cas in ("03:30", "03:30", "02:15"):
        k.nastavenie["zalohy"] = {**ZAL, "cas": cas}
        krok.sprav(k)
    assert zapisy == [("/etc/kardea/zaloha_od", "03:30\n", 0o644), ("/etc/kardea/zaloha_od", "02:15\n", 0o644)]


def test_tvary_ktore_vracia_proxmox_nie_su_rozdiel():
    zelana = k12.zelana_uloha({**ZAL, "drz": {"denne": 7, "tyzdenne": 0, "mesacne": 3}}, CISLA)
    uloha = {**zelana, "vmid": "103,101,102", "prune-backups": {"keep-monthly": 3, "keep-daily": "7"}}
    del uloha["enabled"]                                      # chýbajúce znamená zapnuté
    assert zelana["prune-backups"] == "keep-daily=7,keep-monthly=3" and k12.rozdiely_ulohy(uloha, zelana) == []


def test_dve_vlastne_ulohy_nechavame_cloveku(h, krok, hotovy):
    h.ulohy.append(dict(h.ulohy[0], id="druha"))
    assert "dvakrát" in zle(krok, hotovy)[0].co
    with pytest.raises(Z.ChybaZalohy, match="dvakrát"):
        krok.sprav(hotovy)
    assert h.zmeny() == []


def test_stare_nechranene_zalohy_zastavia_nastavenie(h, krok):
    h.zalohy = [zaloha(102, 900 * DEN), {**zaloha(103), "volid": "zalohy:backup/vzdump-qemu-103-1.vma"}]
    k = kontext(h, zalohy=ZAL)
    with pytest.raises(Z.ChybaZalohy, match=r"\(1, .*vzdump-lxc-102.*Change Protection"):
        krok.sprav(k)
    assert h.zmeny() == [] and h.ulohy == []
    h.zalohy[0]["protected"] = 1
    krok.sprav(k)
    h.zalohy.append(zaloha(102))                              # naša vlastná záloha už krok nezastaví
    krok.sprav(k)
    assert len(h.ulohy) == 1


# --- miesto zálohy --------------------------------------------------------------

def _rovnaky_disk(h):
    h.typy["zalohy"] = {"path": "/var/lib/vz"}


def _odpojene_usb(h):
    h.pripojenia["/mnt/zalohy"] = h.pripojenia["/var/lib/vz"]


def _localhost(h):
    h.typy["zalohy"] = {"server": "localhost", "path": "/mnt/pve/zalohy"}


def _neaktivne(h):
    h.sklady["zalohy"][1] = "inactive"


def _neznamy_disk(h):
    h.typy["zalohy"] = {"type": "zvlastny"}


@pytest.mark.parametrize("pokaz, veta", [
    (_rovnaky_disk, "na tom istom mieste ako stroje \\(sda\\)"), (_odpojene_usb, "na tom istom mieste"),
    (_localhost, "na tom istom mieste"), (_neaktivne, "nie je dostupné"), (_neznamy_disk, "Nedá sa zistiť")])
def test_zle_miesto_zalohy_sa_nenastavi(h, krok, pokaz, veta):
    pokaz(h)
    k = kontext(h, zalohy=ZAL)
    with pytest.raises(Z.ChybaZalohy, match=veta):
        krok.sprav(k)
    assert h.zmeny() == []
    assert any(re.search(veta, z.co) for z in zle(krok, k))


def test_sietovy_disk_je_ine_miesto(h, krok):
    h.typy["zalohy"] = {"server": "192.0.2.60", "path": "/mnt/pve/zalohy"}
    krok.sprav(kontext(h, zalohy=ZAL))
    assert len(h.ulohy) == 1


def test_disky_podla_lvm_zfs_a_pripojenia():
    strom = [{"name": "sda", "children": [{"name": "sda1", "path": "/dev/sda1", "fstype": "zfs_member", "label": "rpool"}]},
             {"name": "sdb", "children": [{"name": "sdb1", "fstype": "zfs_member", "label": "rpool"}]},
             {"name": "sdc", "children": [{"name": "moja--vg-data", "type": "lvm"}]},
             {"name": "sdd", "children": [{"name": "moja-data", "type": "lvm"}, {"name": "moja--vg--b-x", "type": "lvm"}]},
             {"name": "sde", "uuid": "bt"}, {"name": "sdf", "uuid": "bt"}]
    assert k12.disky_zfs(strom, "rpool/data") == {"sda", "sdb"}
    assert k12.disky_skupiny(strom, "moja-vg") == {"sdc"} and k12.disky_skupiny(strom, "moja") == {"sdd"}
    kde = lambda s, t, u=None: k12.disky_pripojenia(strom, {"source": s, "fstype": t, "uuid": u})  # noqa: E731
    assert kde("rpool/ROOT/pve-1", "zfs") == {"sda", "sdb"}
    assert kde("/dev/sde[/zalohy]", "btrfs", "bt") == {"sde", "sdf"}
    assert kde("/dev/sda1", "ext4") == {"sda"} and kde("tmpfs", "tmpfs") == set()
    assert kde("192.0.2.60:/data", "nfs4") == kde("//192.0.2.60/data", "cifs") == {"server 192.0.2.60"}


# --- kontrola -------------------------------------------------------------------

def test_over_je_v_poriadku_a_len_cita(h, krok, hotovy):
    z = K.over_krok(krok, hotovy)
    assert len(z) == 9 and all(x.ok for x in z), [x.co for x in z if not x.ok]
    assert h.zmeny() == []


def test_jednotka_na_zamknute_stroje_je_na_pocitaci_zapnuta_a_spustena(h, krok, hotovy):
    """Bez nej by stroj po výpadku uprostred zálohy ostal zamknutý. Nespustená by pred reštartom počítača na zálohu nečakala."""
    text = h.subory[k12.JEDNOTKA_CESTA].decode()
    assert "zalohy zdvihni --samo" in text and "zalohy pockaj --samo" in text and "RemainAfterExit=yes" in text
    assert re.search(r"^After=.*pve-guests\.service.*pvescheduler\.service", text, re.M)
    krok.sprav(hotovy)
    assert h.zmeny() == []                                                      # druhý raz nemení nič
    for co in ("is-enabled", "is-active"):
        del h.jednotky[co, k12.JEDNOTKA]
        assert ["zamknuté" in z.co and "12-zalohy" in z.rada for z in zle(krok, hotovy)] == [True]
        krok.sprav(hotovy)
        assert zle(krok, hotovy) == []
    h.subory[k12.JEDNOTKA_CESTA] = b"stara"
    h.volania.clear()
    krok.sprav(hotovy)
    assert h.zmeny() == [["systemctl", "daemon-reload"], ["systemctl", "restart", k12.JEDNOTKA]] and zle(krok, hotovy) == []


@pytest.fixture
def prikaz(h, krok, monkeypatch, tmp_path):
    """bin/domov nad falošným počítačom; vráti funkciu, ktorá ho spustí."""
    domov, k = _spustac(), kontext(h, zalohy=ZAL)
    k.zapis = print
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: k)
    monkeypatch.setattr(domov.A, "ZAMOK", str(tmp_path / "aktualizacia"))
    monkeypatch.setattr(domov, "ZDVIHNI_PAUZA", 0)
    return domov


def _zamkni(h, id=102, zamok="snapshot-delete"):
    s = h.stroje[id]
    s["conf"].update(lock=zamok, onboot="1")
    s["stav"] = "stopped"
    s["snimky"].append({"name": "vzdump", "description": "vzdump backup snapshot"})
    return s


def test_prikaz_zdvihni_odomkne_stroj_a_co_nejde_povie(h, prikaz, capsys):
    assert prikaz.main(["zalohy", "zdvihni"]) == 0 and "Žiadny stroj neostal zamknutý" in capsys.readouterr().out
    s = _zamkni(h)
    assert prikaz.main(["zalohy", "zdvihni"]) == 0 and s["stav"] == "running"
    assert "redimo-domov-mozog ostal zamknutý" in capsys.readouterr().out
    _zamkni(h)
    h.zlyhaj["pct unlock 102"] = "nejde"
    assert prikaz.main(["zalohy", "zdvihni"]) == 1
    von = capsys.readouterr().err
    assert "redimo-domov-mozog sa po výpadku nepodarilo" in von and "bin/domov over 01-stroje" in von


def test_po_starte_pocitaca_to_skusa_znova_kym_proxmox_nabehne(h, prikaz):
    s, povodne, pokusy = _zamkni(h), h._vysledok, []

    def nabieha(cmd):
        pokusy.append(cmd)
        return (1, "", "connection refused") if cmd[0] == "pvesh" and len(pokusy) < 5 else povodne(cmd)
    h._vysledok = nabieha
    assert prikaz.main(["zalohy", "zdvihni"]) == 1 and s["stav"] == "stopped"
    assert prikaz.main(["zalohy", "zdvihni", "--samo"]) == 0 and s["stav"] == "running"


def test_pred_restartom_pocitaca_sa_pocka_na_zalohu_pri_vypnuti_nie(h, prikaz, monkeypatch, capsys):
    monkeypatch.setattr(Z, "CAKANIE_ZALOHY", 0)
    monkeypatch.setattr(Z, "CAKANIE_RESTARTU", 0)
    h.procesy = [{"upid": "x", "type": "vzdump", "id": ""}]
    assert prikaz.main(["zalohy", "pockaj"]) == 1 and "až keď skončí" in capsys.readouterr().err
    for robi, veta in (("", ""), ("12 poweroff.target start waiting\n", ""),
                       ("12 reboot.target start waiting\n", "reštartuje aj tak")):
        h.systemd_robi = robi
        assert prikaz.main(["zalohy", "pockaj", "--samo"]) == bool(veta)
        von = capsys.readouterr()
        assert veta in von.err and bool(von.out + von.err) is bool(veta)
    h.procesy = []
    assert prikaz.main(["zalohy", "pockaj", "--samo"]) == 0


def test_jednotka_caka_kratsie_nez_system_restart_vynuti():
    """reboot.target v systemd má JobTimeoutSec=30min a potom počítač reštartuje bez ohľadu na čokoľvek."""
    stoj = int(re.search(r"^TimeoutStopSec=(\d+)min$", k12.JEDNOTKA_V_REPO.read_text(encoding="utf-8"), re.M)[1]) * 60
    assert Z.CAKANIE_RESTARTU + 2 * Z.PAUZA_ZALOHY < stoj < 30 * 60


def test_kontrola_povie_ktory_stroj_stoji_aj_ked_sa_ostatne_kroky_nedaju_posudit(h, krok, prikaz, monkeypatch, capsys):
    """Predtým skončila na prvom príkaze do stojaceho stroja a zahodila aj to, čo už vedela."""
    class NaMozgu(K.Krok):
        id, nazov, zavisi = "02-mozog", "Mozog", ()

        def over(self, k):
            k.stroje["hostitel"].spusti(["pct", "exec", "102", "--", "df", "-B1"], cita=True)

    class Prvy(K.Krok):
        id, nazov = "01-stroje", "Stroje"

        def over(self, k):
            return [K.Zistenie(False, "Stroj stojí.", "Zapnite ho.")]
    _zamkni(h)
    monkeypatch.setattr(prikaz.K, "nacitaj_kroky", lambda *a: {"01-stroje": Prvy(), "02-mozog": NaMozgu()})
    assert prikaz.main(["over"]) == 1
    von = capsys.readouterr().out
    assert "Stroj stojí." in von and "Krok 02-mozog sa nedá skontrolovať" in von and "not running" in von


@pytest.mark.parametrize("vek, ok", [(26 * HODINA, True), (26 * HODINA + 1, False), (-2 * HODINA, False), (None, False)])
def test_vek_poslednej_zalohy_kazdeho_stroja(h, krok, hotovy, vek, ok):
    h.zalohy = [zaloha(101), zaloha(103), zaloha(102, 50 * DEN)] + ([zaloha(102, vek)] if vek is not None else [])
    if vek is None:
        h.zalohy.pop()
    chyby = zle(krok, hotovy)
    assert (chyby == []) is ok and all("redimo-domov-mozog" in z.co for z in chyby)


def test_zaloha_cudzieho_stroja_s_rovnakym_cislom_sa_nerata(h, krok, hotovy):
    h.zalohy[1]["volid"] = "zalohy:backup/vzdump-qemu-102-x.vma.zst"
    assert [z.co for z in zle(krok, hotovy)] == ["Stroj redimo-domov-mozog ešte nemá zálohu."]
    h.zalohy[1]["volid"] = "zalohy:backup/ct/102/2027-01-01T03:30:00Z"      # Proxmox Backup Server
    assert zle(krok, hotovy) == []


def test_skuska_obnovy_starsia_nez_90_dni(h, krok, hotovy):
    Z.zapis_stav(h, skuska={"cas": TERAZ - 90 * DEN, "ok": True})
    assert zle(krok, hotovy) == []
    Z.zapis_stav(h, skuska={"cas": TERAZ - 90 * DEN - 1, "ok": True})
    assert "90 dní" in zle(krok, hotovy)[0].co
    Z.zapis_stav(h, skuska=None)
    assert "ešte nebola" in zle(krok, hotovy)[0].co


def test_over_bez_strojov_povie_co_najprv(h, krok):
    del h.stroje[103]
    z = krok.over(kontext(h, zalohy=ZAL))
    assert len(z) == 1 and "01-stroje" in z[0].rada


# --- skúška obnovy ----------------------------------------------------------------

@pytest.fixture
def so_zalohou(h):
    h.zalohy = [zaloha(102, 30 * HODINA), zaloha(102), zaloha(101, 0)]
    return kontext(h, zalohy=ZAL)


def stav(h):
    return json.loads(h.subory[Z.STAV_SUBOR])


def test_skuska_obnovi_najnovsiu_zalohu_bez_siete_a_uprace(h, krok, so_zalohou):
    pri_starte = {}
    h.po["pct start 104"] = lambda: pri_starte.update(h.stroje[104]["conf"], zapisane=stav(h)["docasny"])
    assert krok.skus_obnovu(so_zalohou) == 0
    assert pri_starte["net0"] == "name=eth0,bridge=vmbr0,ip=manual,link_down=1" and pri_starte["zapisane"] == 104
    assert pri_starte["onboot"] == "0" and pri_starte["unprivileged"] == "1"
    obnova = next(v for v in h.volania if v[:2] == ["pct", "restore"])
    assert obnova[2:4] == ["104", zaloha(102)["volid"]] and obnova[obnova.index("--storage") + 1] == "data"
    assert set(h.stroje) == set(CISLA.values()) and all(s["stav"] == "running" for s in h.stroje.values())
    assert stav(h) == {"skuska": {"cas": TERAZ, "ok": True, "zaloha": zaloha(102)["volid"], "preco": ""}}
    assert not any(v[2] in ("101", "102", "103") for v in h.zmeny() if v[0] in ("pct", "qm"))


@pytest.mark.parametrize("zmena, veta", [
    ({"verzia": ""}, "Databáza"), ({"kluc": False}, "nie je kľúč trezora"), ({"trezor": "activating"}, "nenaplnil"),
    ({"subory": []}, "nenaplnil")])
def test_neuspesna_skuska_sa_zapise_a_uprace(h, krok, so_zalohou, zmena, veta):
    h.obnova.update(zmena)
    assert krok.skus_obnovu(so_zalohou) == 1
    assert 104 not in h.stroje and stav(h)["skuska"]["ok"] is False and "docasny" not in stav(h)
    assert any("neprešla" in z.co and veta in z.co for z in zle(krok, so_zalohou))


def test_na_nabeh_obnoveneho_stroja_sa_caka(h, so_zalohou):
    h.obnova["mariadb"] = "activating"
    spanky = []

    def cakaj(s):
        spanky.append(s)
        if len(spanky) == 3:
            h.obnova["mariadb"] = "active"
    assert k12.Zalohy(cas=lambda: TERAZ, cakaj=cakaj).skus_obnovu(so_zalohou) == 0
    assert len(spanky) == 3


def test_stroj_so_zivou_sietou_sa_nespusti(h, krok, so_zalohou):
    h.po["pct set 104"] = lambda: h.stroje[104]["conf"].update(net1="name=eth1,bridge=vmbr0,ip=dhcp")
    assert krok.skus_obnovu(so_zalohou) == 1
    assert not any(v[:2] == ["pct", "start"] for v in h.volania) and 104 not in h.stroje
    assert "odpojenú sieť" in stav(h)["skuska"]["preco"]


def test_zlyhana_obnova_nezmaze_stroj_ktory_medzitym_vytvoril_niekto_iny(h, krok, so_zalohou):
    h.zlyhaj["pct restore"] = "CT 104 already exists"
    h.stroje[104] = {"druh": "ct", "stav": "running", "snimky": [], "conf": {"hostname": "cudzi", "tags": k12.SKUSKA}}
    assert krok.skus_obnovu(so_zalohou) == 1
    assert h.stroje[104]["stav"] == "running" and any("preto sa nezmazal" in m for m in so_zalohou.hlasenia)


def test_zvysok_po_vypadku_sa_uprace_pred_novou_skuskou(h, krok, so_zalohou):
    h.po["pct start 104"] = lambda: (_ for _ in ()).throw(KeyboardInterrupt())
    h.zlyhaj["pct stop 104"] = "nejde"
    with pytest.raises(KeyboardInterrupt):
        krok.skus_obnovu(so_zalohou)
    assert stav(h)["docasny"] == 104 and 104 in h.stroje
    h.po.clear()
    h.zlyhaj.clear()
    h.nextid = 105
    assert krok.skus_obnovu(so_zalohou) == 0
    assert set(h.stroje) == set(CISLA.values()) and "docasny" not in stav(h)


def test_neupratany_stroj_je_neuspech_a_cislo_ostane(h, krok, so_zalohou):
    h.zlyhaj["pct destroy"] = "nejde"
    assert krok.skus_obnovu(so_zalohou) == 1
    assert stav(h)["docasny"] == 104 and stav(h)["skuska"]["ok"] is True
    h.volania.clear()
    assert krok.skus_obnovu(so_zalohou) == 1                  # kým zvyšok ostáva, ďalší stroj nevznikne
    assert not any(v[:2] == ["pct", "restore"] for v in h.volania)


@pytest.mark.parametrize("pokaz", [
    lambda h: h.stroje.update({104: {"druh": "ct", "stav": "stopped", "snimky": [], "conf": {"lock": "create"}}}),
    lambda h: h.zlyhaj.update({"pct config 104": "ipcc_send_rec failed"})])
def test_zamknuty_alebo_neznamy_zvysok_sa_nemaze_ani_nezabudne(h, krok, so_zalohou, pokaz):
    Z.zapis_stav(h, docasny=104)
    pokaz(h)
    h.volania.clear()
    assert krok.skus_obnovu(so_zalohou) == 1
    assert h.zmeny() == [] and stav(h)["docasny"] == 104


def _bez_zalohy(h):
    h.zalohy = [zaloha(101)]


def _plny_disk(h):
    h.sklady["data"][3] = 69                                  # po obnove 10 GB by ostalo menej než 15 %


def _malo_pamate(h):
    h.subory["/proc/meminfo"] = b"MemAvailable: 4000000 kB\n"


def _nezname_miesto(h):
    h.sklady["data"][1] = "inactive"


@pytest.mark.parametrize("pokaz, veta", [(_bez_zalohy, "ešte nemá zálohu"), (_plny_disk, "nie je na skúšku obnovy dosť"),
                                         (_malo_pamate, "pamäte"), (_nezname_miesto, "Nedá sa zistiť")])
def test_skuska_sa_nezacne_na_ukor_domacnosti(h, krok, so_zalohou, pokaz, veta):
    pokaz(h)
    with pytest.raises(Z.ChybaZalohy, match=veta):
        krok.skus_obnovu(so_zalohou)
    assert h.zmeny() == [] and Z.STAV_SUBOR not in h.subory


def test_dve_skusky_naraz_nebezia(h, krok, so_zalohou):
    pytest.importorskip("fcntl")
    with k12._jedina_skuska():
        with pytest.raises(Z.ChybaZalohy, match="už beží"):
            krok.skus_obnovu(so_zalohou)
    assert h.volania == []


def test_krok_je_v_zozname_a_zavisi_od_hlasu():
    assert K.nacitaj_kroky()["12-zalohy"].zavisi == ("08-hlas",)
