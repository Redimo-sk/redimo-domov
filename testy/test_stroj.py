"""Testy pre rd/stroj.py: Lokalny, Kontajner, Vzdialeny, Nasucho."""
import os
import shlex

import pytest

from rd import stroj as modul_stroj
from rd.stroj import ChybaPrikazu, Kontajner, Lokalny, Nasucho, Stroj, Vystup, Vzdialeny, zapni


class Zaznamovy(Stroj):
    """Falošný stroj: pamätá si prijaté príkazy a vracia pripravené výstupy."""

    def __init__(self, odpovede=None, meno="zaznamovy"):
        self.meno = meno
        self.odpovede = odpovede or {}
        self.prijate = []

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.prijate.append({"prikaz": list(prikaz), "vstup": vstup})
        kod, text, chyba = self.odpovede.get(prikaz[0], (0, "", ""))
        if over and kod != 0:
            raise ChybaPrikazu(f"Stroj {self.meno}: chyba")
        return Vystup(kod, text, chyba)

    def citaj(self, cesta):
        self.prijate.append({"citaj": cesta})
        return self.odpovede.get(("citaj", cesta), b"")

    def zapis(self, cesta, obsah, *, prava=0o644, vlastnik="root:root"):
        self.prijate.append({"zapis": cesta, "obsah": obsah})


def test_lokalny_uspech():
    v = Lokalny().spusti(["python3", "-c", "print('ahoj')"])
    assert v.kod == 0
    assert "ahoj" in v.text


def test_lokalny_chyba_s_menom_a_poslednym_riadkom_bez_vstupu():
    tajny = "tajny-vstup-7f3a9c"
    with pytest.raises(ChybaPrikazu) as info:
        Lokalny("testhost").spusti(
            ["python3", "-c",
             "import sys; sys.stdin.read(); "
             "sys.stderr.write('prva chyba\\nposledna chyba\\n'); sys.exit(7)"],
            vstup=tajny,
        )
    msg = str(info.value)
    assert "testhost" in msg
    assert "python3" in msg
    assert "posledna chyba" in msg
    assert tajny not in msg


def test_lokalny_over_false_nevyhodi():
    v = Lokalny().spusti(
        ["python3", "-c", "import sys; sys.exit(7)"], over=False)
    assert v.kod == 7


def test_lokalny_casovy_strop():
    with pytest.raises(ChybaPrikazu) as info:
        Lokalny().spusti(["python3", "-c", "import time; time.sleep(10)"], cas=1)
    assert "čas" in str(info.value)


def test_kontajner_spusti_cez_pct_exec():
    host = Zaznamovy()
    k = Kontajner(host, 101)
    k.spusti(["ls", "/"])
    prijaty = host.prijate[0]["prikaz"]
    assert prijaty[:4] == ["pct", "exec", "101", "--"]
    assert prijaty[4:] == ["ls", "/"]


def test_kontajner_zapis_posiela_obsah_cez_stdin_a_premenuje():
    host = Zaznamovy()
    k = Kontajner(host, 101)
    k.zapis("/etc/kardea/x.conf", "tajny obsah 123", prava=0o600, vlastnik="root:kardea")
    vytvor, premenuj = [p["prikaz"][4:] for p in host.prijate]
    docasny = vytvor[-1]
    assert vytvor == ["install", "-m", "0600", "-o", "root", "-g", "kardea", "/dev/stdin", docasny]
    assert docasny.startswith("/etc/kardea/")      # dočasný súbor v tom istom priečinku
    assert premenuj == ["mv", "-fT", docasny, "/etc/kardea/x.conf"]
    assert host.prijate[0]["vstup"] == b"tajny obsah 123"
    assert all("tajny obsah 123" not in slovo for p in host.prijate for slovo in p["prikaz"])


def test_kontajner_citaj_cez_cat():
    host = Zaznamovy({"pct": (0, "obsah\n", "")})
    k = Kontajner(host, 101)
    assert k.citaj("/etc/x") == b"obsah\n"
    assert host.prijate[0]["prikaz"][4:] == ["cat", "/etc/x"]


def test_vzdialeny_ssh_argumenty_bezpečne_zlozene():
    v = Vzdialeny("192.0.2.10", ucet="root")
    v._lokal = Zaznamovy()
    v.spusti(["echo", "a b", "x'y"])
    cmd = v._lokal.prijate[0]["prikaz"]
    assert cmd[0] == "ssh"
    assert "BatchMode=yes" in cmd
    assert "StrictHostKeyChecking=yes" in cmd                 # neznámy server sa odmietne
    assert "root@192.0.2.10" in cmd
    assert cmd[-1] == shlex.join(["echo", "a b", "x'y"])


def test_nasucho_nespusta_nic_a_nezaznamena_obsah():
    skutocny = Zaznamovy()
    n = Nasucho(skutocny)
    v = n.spusti(["rm", "-rf", "/nieco"], vstup="tajomstvo-hodnota")
    assert v.kod == 0
    assert skutocny.prijate == []                      # nič nevykonal
    assert n.zaznam[0]["prikaz"] == ["rm", "-rf", "/nieco"]
    n.zapis("/etc/tajomstvo", "tajomstvo-hodnota", prava=0o600)
    assert skutocny.prijate == []
    z = n.zaznam[-1]
    assert z["zapis"] == "/etc/tajomstvo"
    assert z["velkost"] == len("tajomstvo-hodnota")
    assert z["prava"] == 0o600
    assert "tajomstvo-hodnota" not in str(n.zaznam)


def test_nasucho_citanie_prepusta_na_skutocny_stroj():
    skutocny = Zaznamovy({("citaj", "/proc/cpuinfo"): b"cpuinfo"})
    n = Nasucho(skutocny)
    assert n.citaj("/proc/cpuinfo") == b"cpuinfo"


def test_nasucho_prikaz_na_citanie_naozaj_spusti():
    skutocny = Zaznamovy({"pvesh": (0, "105", "")})
    n = Nasucho(skutocny)
    assert n.spusti(["pvesh", "get", "/cluster/nextid"], cita=True).text == "105"
    assert n.zaznam == []


@pytest.mark.skipif(os.name != "posix", reason="práva súborov sú len na Linuxe")
def test_lokalny_zapis_nikdy_nie_je_citatelny_pre_inych(tmp_path, monkeypatch):
    videne = []
    povodne = os.replace
    monkeypatch.setattr(os, "chmod", lambda *a, **k: videne.append(os.stat(a[0]).st_mode & 0o777))
    monkeypatch.setattr(os, "replace", povodne)
    ciel = tmp_path / "tajne"
    Lokalny().zapis(str(ciel), "hodnota", prava=0o600)
    assert videne == [0o600] and ciel.read_text() == "hodnota"
    assert list(tmp_path.iterdir()) == [ciel]


def test_lokalny_neexistujuci_prikaz_a_prazdny_vstup():
    assert Lokalny().spusti(["neexistuje-xyz"], over=False).kod == 127
    with pytest.raises(ChybaPrikazu, match="nedá spustiť"):
        Lokalny().spusti(["neexistuje-xyz"])
    assert Lokalny().spusti(["cat"], cas=5).text == ""      # nečaká na klávesnicu


KOD = ["curl", "-sS", "-m", "5", "-o", "/dev/null", "-w", "%{http_code}", "http://127.0.0.1:6333/"]


def test_len_cita_neznamy_prikaz_je_zmena():
    from rd.stroj import len_cita
    for ano in (["cat", "/x"], ["pct", "exec", "101", "--", "cat", "/x"], KOD, ["ss", "-ltnH"],
                ["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"],
                ["qm", "guest", "cmd", "1", "network-get-interfaces"], ["ip", "-4", "-o", "addr", "show", "scope", "global"],
                ["/opt/litellm-kardea/bin/pip", "show", "y"], ["/opt/kardea/bin/kardea_ha_poistky.py", "over"],
                ["python3", "-I", "/opt/kardea/bin/kardea_domacnost.py", "over", "/etc/kardea/domacnost"]):
        assert len_cita(ano), ano
    for nie in ([], ["rm", "x"], ["pct", "exec", "101", "--", "rm", "x"], ["pct", "stop", "101"],
                ["mariadb", "-e", "DROP TABLE x"], ["mariadb", "-e", "SELECT a FROM b; DROP TABLE x"], ["qm", "start", "1"],
                ["mariadb", "-e", "SELECT 1 INTO OUTFILE '/tmp/x'"], ["mariadb", "--tee=/tmp/x", "-e", "SELECT a FROM b"],
                ["mariadb", "-e", "SELECT a INTO b FROM c"], ["mariadb", "-e"], ["ss", "-K"],
                ["ip", "addr", "add", "x"], ["ip", "a", "a", "x", "dev", "eth0"], ["ip", "-batch", "x", "show"],
                [*KOD, "-o", "/etc/x"], ["curl", "-o", "/dev/null", "http://127.0.0.1"], ["sh", "-c", "cat /x"],
                ["find", "/x", "-delete"], ["find", "/x", "-exec", "rm", "{}", ";"], ["/tmp/x", "--version"], ["/tmp/x", "zoznam"],
                ["/opt/kardea/bin/kardea_ha_poistky.py", "nastav"], ["/opt/kardea/bin/kardea_ha_poistky.py"],
                ["/opt/kardea/bin/kardea_ha_poistky.py", "over", "nastav"],
                ["python3", "-c", "pass"], ["python3", "-I", "/opt/kardea/bin/kardea_domacnost.py", "navrh"],
                ["python3", "-I", "/opt/kardea/bin/kardea_navrh_profilu.py", "navrh", "--vystup", "/tmp/x"],
                ["python3", "-I", "/opt/kardea/bin/kardea_domacnost.py", "over", "/etc/x; rm -rf /"],
                ["python3", "-I", "/opt/kardea/bin/kardea_domacnost.py", "over", "../etc"],
                ["python3", "-I", "/ine/subor.py", "over", "/etc/kardea/domacnost"]):
        assert not len_cita(nie), nie


@pytest.mark.parametrize("program", ["kardea_brana_siet.py", "kardea_ha_rozhovor.py", "kardea_moduly.py",
                                     "kardea_ha_pomoc.py"])
def test_len_cita_pozna_kontrolu_brany_a_rozhovoru(program):
    from rd.stroj import len_cita
    cesta = f"/opt/kardea/bin/{program}"
    assert len_cita([cesta, "over"])
    for nie in ([cesta], [cesta, "nastav"], [cesta, "over", "nastav"], [f"/tmp/{program}", "over"]):
        assert not len_cita(nie), nie


def test_len_cita_pozna_zoznam_diskov_a_pripojeni():
    from rd.stroj import len_cita
    disky = ["lsblk", "-J", "-o", "NAME,PATH,TYPE,FSTYPE,LABEL,UUID"]
    pripojenie = ["findmnt", "-J", "-T", "/mnt/zalohy", "-o", "SOURCE,FSTYPE,UUID"]
    assert len_cita(disky) and len_cita(pripojenie)
    for nie in (["lsblk"], [*disky, "-x"], ["findmnt"], [*pripojenie, "--poll"],
                ["findmnt", "-J", "-T", "--poll", "-o", "SOURCE,FSTYPE,UUID"],
                ["pvesh", "create", "/cluster/backup"], ["pvesh", "set", "/cluster/backup/x"],
                ["pct", "restore", "104", "x"], ["pct", "destroy", "104"], ["qm", "snapshot", "101", "rd-x"]):
        assert not len_cita(nie), nie


def test_len_cita_pozna_prehlady_kanala():
    from rd.stroj import len_cita
    program, id_ = "/opt/kardea/bin/kardea_kanal.py", "1" * 8 + "-2222-4333-8444-" + "5" * 12
    for ano in ([program, "stav"], [program, "navrhy"], [program, "ukaz", id_]):
        assert len_cita(ano), ano
    for nie in ([program], [program, "kluce"], [program, "schval", id_], [program, "raz"], [program, "sluzba"],
                [program, "pokracuj"], [program, "preskoc"], [program, "ukaz"], [program, "ukaz", "x"],
                [program, "stav", "raz"], ["/tmp/kardea_kanal.py", "stav"]):
        assert not len_cita(nie), nie


def test_terminal_ide_cez_kontajner_a_kontrola_ho_nesmie():
    from rd.stroj import LenCitanie

    class Hostitel(Zaznamovy):
        def terminal(self, prikaz):
            self.spustene = prikaz
            return 7
    h = Hostitel()
    assert Kontajner(h, 102).terminal(["x", "y"]) == 7 and h.spustene == ["pct", "exec", "102", "--", "x", "y"]
    assert Lokalny().terminal(["python3", "-c", "raise SystemExit(3)"]) == 3
    with pytest.raises(ChybaPrikazu, match="nedá spustiť"):
        Lokalny().terminal(["neexistuje-xyz"])
    for stroj in (LenCitanie(Kontajner(h, 102)), Nasucho(h)):
        with pytest.raises(ChybaPrikazu):
            stroj.terminal(["x"])


def test_kontrola_sa_nedostane_k_neobalenemu_stroju():
    class Ha(Zaznamovy):
        hostitel = Zaznamovy()
        id = 101

        def adresa(self):
            return "192.0.2.10"
    from rd.stroj import LenCitanie
    ha = LenCitanie(Ha())
    assert ha.adresa() == "192.0.2.10" and ha.id == 101
    with pytest.raises(ChybaPrikazu, match="smie len čítať"):
        ha.hostitel.spusti(["qm", "stop", "101"])
    with pytest.raises(AttributeError):
        ha.nieco_ine


class _Proxmox(Stroj):
    """Falošný počítač, na ktorom `start` zlyhá a stav sa mení podľa zoznamu."""

    def __init__(self, chyba, stavy):
        self.meno, self.chyba, self.stavy, self.prikazy = "hostitel", chyba, list(stavy), []

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.prikazy.append(prikaz[1])
        if prikaz[1] == "start":
            return Vystup(255, "", self.chyba)
        return Vystup(0, f"status: {self.stavy.pop(0) if len(self.stavy) > 1 else self.stavy[0]}\n", "")


@pytest.mark.parametrize("chyba, stavy", [
    ("VM 100 already running\n", ["running"]),
    ("can't lock file '/run/lock/qemu-server/lock-100.conf' - got timeout\n", ["stopped", "stopped", "running"]),
])
def test_zapni_uzna_stroj_ktory_medzitym_zapol_proxmox(monkeypatch, chyba, stavy):
    monkeypatch.setattr(modul_stroj, "CAKAJ_ZAPNUTIE_S", 0)
    h = _Proxmox(chyba, stavy)
    zapni(h, "qm", 100)
    assert h.prikazy.count("start") == 1


def test_zapni_povie_preco_sa_stroj_nezapol(monkeypatch):
    monkeypatch.setattr(modul_stroj, "CAKAJ_ZAPNUTIE_S", 0)
    h = _Proxmox("KVM virtualisation configured, but not available.\n", ["stopped"])
    with pytest.raises(ChybaPrikazu, match="stroj 100 sa nezapol.*KVM virtualisation"):
        zapni(h, "qm", 100)
    assert h.prikazy == ["start", "status"]
