"""Testy pre krok 02-mozog: čisté rozbory, over() a opakovateľné sprav() cez falošný stroj."""
import hashlib
import json
import os

import pytest

from rd import kroky as K
from rd.kroky import k02_mozog as k02
from rd.kroky.k02_mozog import (
    KROK, PRIECINKY, chybajuce_baliky, je_debian_13, rozbor_ss_ltnh, rozbor_stat,
    schema_verzie, verejne_porty, volne_bajty, vypocet_buffer_pool_mb,
)
from rd.stroj import ChybaPrikazu, Stroj, Vystup

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEBIAN13 = 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nID=debian\nVERSION_ID="13"\n'
DEBIAN12 = 'PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\nID=debian\nVERSION_ID="12"\n'
SS_OK = (
    "LISTEN 0 80 127.0.0.1:3306 0.0.0.0:*\n"
    "LISTEN 0 511 127.0.0.1:6333 0.0.0.0:*\n"
    "LISTEN 0 511 [::1]:6333 [::]:*\n"
    "LISTEN 0 511 127.0.0.1:6334 0.0.0.0:*\n"
)
SS_VEREJNY = SS_OK + "LISTEN 0 80 0.0.0.0:3306 0.0.0.0:*\n"

ZAKLAD = [b["nazov"] for b in json.load(
    open(os.path.join(REPO, "instalacia", "baliky.json"), encoding="utf-8")
)["skupiny"]["zaklad"]["baliky"]]
QDRANT = json.load(open(os.path.join(REPO, "instalacia", "stiahnutia.json"),
                        encoding="utf-8"))["subory"]["qdrant"]


def _sablona(rel):
    with open(os.path.join(REPO, "instalacia", "mozog", rel), encoding="utf-8") as f:
        return f.read()


class FalsosnyMozog(Stroj):
    """Stroj mozog s pripravenými odpoveďami; meničské príkazy menia jeho stav."""

    def __init__(self, hotovy=False, meminfo_kb=8 * 1024 * 1024, os_release=DEBIAN13,
                 ss=SS_OK, deb_odtlacok_zly=False, qdrant_http="200"):
        self.meno = "falsosny-mozog"
        self.volania = []            # (prikaz, vstup)
        self.zapisy = {}             # cesta -> (obsah, prava, vlastnik)
        self.subory = {
            "/proc/meminfo": f"MemTotal:       {meminfo_kb} kB\n".encode(),
            "/etc/os-release": os_release.encode(),
        }
        self.nainstalovane = set()
        self.qdrant_verzia = ""
        self.aktivne = set()
        self.jednotky = set()
        self.schema_verzie = set()
        self.ma_db = False
        self.ucety = set()
        self.ma_venv = False
        self.baliky_brany = ("litellm",)
        self.ma_lokal = False
        self.cas = "Europe/Bratislava"
        self.ss = ss
        self.deb_odtlacok_zly = deb_odtlacok_zly
        self.qdrant_http = qdrant_http
        self.volne = 100 * 1024**3
        self.restarty = []
        if hotovy:
            self.nainstalovane = set(ZAKLAD) | {"unattended-upgrades", "qdrant"}
            self.qdrant_verzia = QDRANT["verzia"] + "-1"
            self.aktivne = {"mariadb", "qdrant"}
            self.jednotky = {"qdrant.service"}
            self.schema_verzie = {1}
            self.ma_db = True
            self.ucety = {"kardea", "qdrant"}
            self.ma_venv = True
            self.ma_lokal = True
            self.subory[k02.MARIADB_CNF] = _sablona("mariadb/60-redimo-domov.cnf").replace(
                "{buffer_pool_mb}", str(vypocet_buffer_pool_mb(meminfo_kb))).encode()
            self.subory[k02.QDRANT_CONFIG] = _sablona("qdrant/config.yaml").encode()
            self.subory[k02.APT_BEZPECNOST] = _sablona("apt/52-redimo-domov").encode()
            self.subory["/etc/default/locale"] = b"LANG=sk_SK.UTF-8\n"
            self.subory[k02.QDRANT_UNIT] = _sablona("systemd/qdrant.service").encode()
            self.subory[k02.ZNACKA] = b"nas\n"
            lock = k02.ZAMOK_CESTA.read_bytes()
            self.subory[k02.LITELLM_LOCK_NA_STROJI] = lock
            self.subory[k02.LITELLM_ZAMOK] = hashlib.sha256(lock).hexdigest().encode()

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append((tuple(prikaz), vstup))
        p0 = prikaz[0]
        if p0 == "env" and "dpkg" in prikaz:
            # Balík smie službu hneď spustiť, naše nastavenie preto musí existovať skôr.
            assert b"host: 127.0.0.1" in self.subory[k02.QDRANT_CONFIG] and k02.QDRANT_UNIT in self.subory
            self.nainstalovane.add("qdrant")
            self.qdrant_verzia = QDRANT["verzia"] + "-1"
            return Vystup(0, "", "")
        if p0 == "env":  # apt-get update / install
            if "install" in prikaz:
                for a in prikaz:
                    if not a.startswith("-") and a not in (
                            "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y",
                            "--no-install-recommends"):
                        self.nainstalovane.add(a)
            return Vystup(0, "", "")
        if p0 == "dpkg-query":
            ziadane = prikaz[3:]
            if any("${Version}" in a for a in prikaz):
                if "qdrant" in ziadane and "qdrant" in self.nainstalovane:
                    return Vystup(0, self.qdrant_verzia + "\n", "")
                return Vystup(1, "", "no packages found")
            # Ako skutočný dpkg: locales pozná, aj keď nie je nainštalovaný.
            riadky = ["installed " + n for n in ziadane if n in self.nainstalovane]
            riadky += ["not-installed " + n for n in ziadane if n == "locales" and n not in self.nainstalovane]
            kod = 0 if len(riadky) == len(ziadane) and ziadane else 1
            return Vystup(kod, "\n".join(riadky) + ("\n" if riadky else ""), "")
        if p0 == "systemctl":
            if "is-active" in prikaz:
                return Vystup(0, "active\n", "") if prikaz[-1] in self.aktivne \
                    else Vystup(3, "", "inactive")
            if "list-unit-files" in prikaz:
                return Vystup(0, "qdrant.service enabled enabled\n"
                                 if "qdrant.service" in self.jednotky else "", "")
            if "restart" in prikaz:
                self.restarty.append(prikaz[-1])
                return Vystup(0, "", "")
            if "enable" in prikaz:
                self.aktivne.add(prikaz[-1])
                return Vystup(0, "", "")
            return Vystup(0, "", "")
        if p0 == "mariadb":
            if vstup is not None:
                self.schema_verzie = {1}
                return Vystup(0, "", "")
            sql = " ".join(prikaz[1:])
            if "SHOW DATABASES" in sql:
                return Vystup(0, "Database\nkardea\n" if self.ma_db else "Database\n", "")
            if "CREATE DATABASE" in sql:
                self.ma_db = True
                return Vystup(0, "", "")
            if "SELECT verzia" in sql:
                if 1 in self.schema_verzie:
                    return Vystup(0, "1\n", "")
                return Vystup(1, "", "Table 'kardea.rd_schema' doesn't exist")
            return Vystup(0, "", "")
        if p0 == "curl":
            if any("127.0.0.1:6333" in a for a in prikaz):
                return Vystup(0, self.qdrant_http, "")
            return Vystup(0, "", "")
        if p0 == "sha256sum":
            assert "--check" in prikaz and vstup.startswith(QDRANT["sha256"])
            return Vystup(1 if self.deb_odtlacok_zly else 0, "", "")
        if p0 == "df":
            return Vystup(0, f"Avail\n{self.volne}\n", "")
        if p0 == "stat":
            riadky = []
            for cesta in prikaz[prikaz.index("-c") + 2:]:
                u, g, a = PRIECINKY.get(cesta, ("root", "root", "755"))
                riadky.append(f"{u} {g} {a} {cesta}")
            return Vystup(0, "\n".join(riadky) + "\n", "")
        if p0 == "ss":
            return Vystup(0, self.ss, "")
        if p0 == "locale":
            return Vystup(0, "C\nen_US.utf8\n" + ("sk_SK.utf8\n" if self.ma_lokal else ""), "")
        if p0 == "locale-gen":
            self.ma_lokal = True
            return Vystup(0, "", "")
        if p0 == "update-locale":
            self.subory["/etc/default/locale"] = b"LANG=sk_SK.UTF-8\n"
            return Vystup(0, "", "")
        if p0 == "timedatectl":
            if "show" in prikaz:
                return Vystup(0, self.cas + "\n", "")
            self.cas = prikaz[-1]
            return Vystup(0, "", "")
        if p0 == "id":
            return Vystup(0, "", "") if prikaz[-1] in self.ucety else Vystup(1, "", "")
        if p0 == "useradd":
            self.ucety.add(prikaz[-1])
            return Vystup(0, "", "")
        if p0 == "install":
            return Vystup(0, "", "")
        if p0 == "test":
            je = self.ma_venv if prikaz[1] == "-x" else prikaz[2] in self.subory
            return Vystup(0 if je else 1, "", "")
        if p0 == "python3" and "venv" in prikaz:
            self.ma_venv = True
            return Vystup(0, "", "")
        if p0 == k02.LITELLM_PIP:
            if "show" in prikaz:
                su = [b for b in prikaz[2:] if self.ma_venv and b in self.baliky_brany]
                chybaju = set(prikaz[2:]) - set(su)
                return Vystup(0 if su else 1, "---\n".join(f"Name: {b}\nVersion: 1.0.0\nSummary: x\n" for b in su),
                              f"WARNING: Package(s) not found: {', '.join(sorted(chybaju))}\n" if chybaju else "")
            return Vystup(0, "", "")
        if p0 == k02.LITELLM_BIN:
            assert not cita, "kontrola nesmie spúšťať celú bránu modelov, trvá to sekundy a berie stovky MB"
            return Vystup(0, "LiteLLM: Current Version = 1.0.0\n", "")
        return Vystup(0, "", "")

    def citaj(self, cesta):
        if cesta in self.subory:
            return self.subory[cesta]
        raise ChybaPrikazu("Stroj mozog: príkaz 'pct' skončil kódom 1: " + cesta)   # ako skutočný kontajner

    def zapis(self, cesta, obsah, *, prava=0o644, vlastnik="root:root"):
        data = obsah.encode("utf-8") if isinstance(obsah, str) else obsah
        self.zapisy[cesta] = (obsah, prava, vlastnik)
        self.subory[cesta] = data
        if cesta == k02.QDRANT_UNIT:
            self.jednotky.add("qdrant.service")


def kontext(stroj, profil=None, zapisy=None):
    return K.Kontext(stroje={"hostitel": None, "ha": None, "mozog": stroj, "agenti": None},
                     nastavenie={}, profil=profil,
                     zapis=(zapisy.append if zapisy is not None else (lambda m: None)))


@pytest.fixture
def zamok(tmp_path, monkeypatch):
    """Dočasný existujúci litellm.lock namiesto chýbajúceho zámku."""
    cesta = tmp_path / "litellm.lock"
    lock = b"litellm==1.0.0 --hash=sha256:" + b"a" * 64 + b"\n"
    cesta.write_bytes(lock)
    monkeypatch.setattr(k02, "ZAMOK_CESTA", cesta)
    return lock


# --- čisté rozbory ----------------------------------------------------------

def test_vypocet_buffer_pool_mb():
    assert vypocet_buffer_pool_mb(2 * 1024 * 1024) == 409       # 2 GB -> 20 % = 409 MB
    assert vypocet_buffer_pool_mb(5 * 1024 * 1024) == 1024      # 5 GB -> 1024 MB
    assert vypocet_buffer_pool_mb(16 * 1024 * 1024) == 1024     # 16 GB -> strop 1 GB
    assert vypocet_buffer_pool_mb(1024 * 1024) == 256           # 1 GB -> minimum 256 MB


def test_rozbor_ss_a_verejne_porty():
    rozbor = rozbor_ss_ltnh(SS_OK)
    assert rozbor[3306] == {"127.0.0.1"}
    assert rozbor[6333] == {"127.0.0.1", "::1"}
    assert verejne_porty(rozbor) == []
    assert verejne_porty(rozbor_ss_ltnh(SS_VEREJNY)) == [3306]


def test_rozbory_male():
    assert je_debian_13(DEBIAN13) is True
    assert je_debian_13(DEBIAN12) is False
    assert chybajuce_baliky("installed curl\ninstalled git\nnot-installed locales\n",
                            ["curl", "git", "locales", "ffmpeg"]) == ["locales", "ffmpeg"]
    assert schema_verzie("1\n") == {1}
    assert schema_verzie("") == set()
    assert rozbor_stat("root kardea 750 /etc/kardea/domacnost\n")["/etc/kardea/domacnost"] \
        == ("root", "kardea", "750")
    assert volne_bajty("Avail\n5368709120\n") == 5368709120
    assert volne_bajty("") == 0


def test_baliky_json_struktura():
    data = json.load(open(os.path.join(REPO, "instalacia", "baliky.json"), encoding="utf-8"))
    skupiny = data["skupiny"]
    assert set(skupiny) == {"zaklad", "hudba", "portal", "kamery", "agenti", "skusobna", "odovzdavka"}
    zaklad = {b["nazov"] for b in skupiny["zaklad"]["baliky"]}
    assert {"mariadb-server", "python3-venv", "ffmpeg", "mosquitto-clients", "nftables"} <= zaklad
    assert len(zaklad) == 18
    for skupina in skupiny.values():
        for balik in skupina["baliky"]:
            assert balik["dovod"], balik["nazov"]


# --- over() -----------------------------------------------------------------

def test_over_vsetko_ok(zamok):
    z = KROK.over(kontext(FalsosnyMozog(hotovy=True)))
    assert len(z) == 12
    assert all(z.ok for z in z), [x.co for x in z if not x.ok]


def test_over_sluzba_na_0_0_0_0_je_nesplnene(zamok):
    z = KROK.over(kontext(FalsosnyMozog(hotovy=True, ss=SS_VEREJNY)))
    porty = next(x for x in z if "počúvajú" in x.co or "verejnej" in x.co)
    assert porty.ok is False
    assert "3306" in porty.co
    assert porty.rada


def test_over_stary_zamok_brany_modelov_je_nesplneny(zamok):
    for cesta in (k02.LITELLM_ZAMOK, k02.LITELLM_LOCK_NA_STROJI):
        s = FalsosnyMozog(hotovy=True)
        s.subory[cesta] = b"zo stareho vydania"
        z = [x for x in KROK.over(kontext(s)) if not x.ok]
        assert len(z) == 1 and "litellm.lock" in z[0].co


def test_over_brana_modelov_bez_programu_alebo_s_platenou_castou(zamok):
    s = FalsosnyMozog(hotovy=True)
    s.baliky_brany = ("litellm", "litellm-enterprise")
    z = [x.co for x in KROK.over(kontext(s)) if not x.ok]
    assert z == ["Balík litellm-enterprise je nainštalovaný, čo nesmie byť."]
    s.baliky_brany = ()
    assert [x.co for x in KROK.over(kontext(s)) if not x.ok] == ["Brána modelov nie je nainštalovaná."]


def test_over_stary_debian_a_chybajuce_baliky(zamok):
    s = FalsosnyMozog(hotovy=True, os_release=DEBIAN12)
    s.nainstalovane.discard("ffmpeg")
    z = KROK.over(kontext(s))
    assert z[0].ok is False and z[1].ok is False and "ffmpeg" in z[1].co


# --- sprav() ----------------------------------------------------------------

def test_sprav_prvy_beh_vsetko_nastavi(zamok):
    s = FalsosnyMozog()
    KROK.sprav(kontext(s))
    prikazy = [v[0] for v in s.volania]
    assert any(p[0] == "env" and "install" in p for p in prikazy)          # apt-get install
    assert any("dpkg" in p and "--force-confold" in p for p in prikazy)                # qdrant .deb
    assert any(p[0] == "mariadb" and v is not None for p, v in s.volania)   # schéma
    assert k02.MARIADB_CNF in s.zapisy and k02.QDRANT_CONFIG in s.zapisy
    assert any(p[0] == k02.LITELLM_PIP and "install" in p for p in prikazy)   # brána modelov
    assert "--require-hashes" in next(p for p in prikazy if p[0] == k02.LITELLM_PIP)
    assert prikazy.count((k02.LITELLM_BIN, "--version")) == 1                 # nainštalované sa dá aj spustiť
    assert prikazy[prikazy.index((k02.LITELLM_BIN, "--version")) + 1] == ("sync",)      # značku smie dostať, až keď je na disku
    assert s.ma_db and s.schema_verzie == {1} and s.aktivne == {"mariadb", "qdrant"}


def test_sprav_druhy_beh_nic_nereinstaluje_ani_nerestartuje(zamok):
    s = FalsosnyMozog()
    KROK.sprav(kontext(s))
    s.volania.clear()
    s.restarty.clear()
    KROK.sprav(kontext(s))
    prikazy = [v[0] for v in s.volania]
    assert not any(p[0] == "env" for p in prikazy)                 # žiadny apt-get
    assert not any("dpkg" in p and p != ("dpkg", "--audit") for p in prikazy)                 # žiadny dpkg -i
    assert not any(p[0] == "curl" and "-o" in p for p in prikazy)   # žiadne sťahovanie
    assert not any(p[0] in (k02.LITELLM_PIP, k02.LITELLM_BIN) for p in prikazy)        # žiadny pip install
    assert s.restarty == []                                         # žiadny restart
    assert not any("restart" in p for p in prikazy)


def test_sprav_zly_odtlacok_zastavi_pred_dpkg(zamok):
    s = FalsosnyMozog(hotovy=True, deb_odtlacok_zly=True)
    s.qdrant_verzia = "0.1.0-1"      # stará verzia -> krok stiahne nový balík
    with pytest.raises(ChybaPrikazu) as e:
        KROK.sprav(kontext(s))
    assert "odtlačok" in str(e.value).lower() or "SHA-256" in str(e.value)
    assert not any("dpkg" in p and p != ("dpkg", "--audit") for p, _ in s.volania)


def test_sprav_cudziu_sluzbu_ani_data_nezmeni(zamok):
    for priprav in (lambda s: s.nainstalovane.add("qdrant"), lambda s: s.subory.update({"/var/lib/mysql": b""})):
        s = FalsosnyMozog()
        priprav(s)
        with pytest.raises(ChybaPrikazu, match="Nič sa nezmenilo"):
            KROK.sprav(kontext(s))
        assert s.zapisy == {} and all(p[0] in ("test", "dpkg-query") for p, _ in s.volania)


def test_sprav_prerusena_instalacia_pokracuje(zamok):
    s = FalsosnyMozog()
    s.subory[k02.ZNACKA] = b"nas\n"            # značka vznikne pred prvou zmenou
    s.nainstalovane.add("mariadb-server")
    KROK.sprav(kontext(s))
    assert all(x.ok for x in KROK.over(kontext(s)))


def test_sprav_buffer_pool_v_mariadb_cnf(zamok):
    s = FalsosnyMozog(meminfo_kb=2 * 1024 * 1024)
    KROK.sprav(kontext(s))
    obsah = s.zapisy[k02.MARIADB_CNF][0]
    assert "innodb_buffer_pool_size = 409M" in obsah
    assert "bind-address = 127.0.0.1" in obsah


def test_sprav_casove_pasmo_z_profilu(zamok):
    class Profil:
        casove_pasmo = "Europe/Prague"
    s = FalsosnyMozog()
    KROK.sprav(kontext(s, profil=Profil()))
    assert ("timedatectl", "set-timezone", "Europe/Prague") in [v[0] for v in s.volania]
    assert s.cas == "Europe/Prague"


def test_sprav_bez_profilu_predladane_pasmo(zamok):
    s = FalsosnyMozog()
    s.cas = "UTC"
    KROK.sprav(kontext(s, profil=None))
    assert ("timedatectl", "set-timezone", "Europe/Bratislava") in [v[0] for v in s.volania]


def test_sprav_nikde_nevytvori_heslo_ani_kluc(zamok):
    zakazane = ["password", "passwd", "heslo", "identified by", "secret"]
    s = FalsosnyMozog()
    KROK.sprav(kontext(s))
    # V schéme môže názov stĺpca obsahovať slovo "tajomstvo"/"{heslo}" ako šablónu;
    # test preto kontroluje, že sa nevytvára žiadne heslo (príkaz na vytvorenie).
    vytvaranie = ["password", "passwd", "identified by", "create user", "set password"]
    for prikaz, vstup in s.volania:
        text = " ".join(prikaz).lower()
        assert not any(z in text for z in zakazane), prikaz
        if vstup is not None:
            assert not any(z in vstup.lower() for z in vytvaranie)
    for cesta, (obsah, _, _) in s.zapisy.items():
        text = (obsah.decode("utf-8", "ignore") if isinstance(obsah, bytes)
                else obsah).lower()
        assert not any(z in text for z in zakazane), cesta
