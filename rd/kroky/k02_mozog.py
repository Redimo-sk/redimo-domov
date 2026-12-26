"""Krok 02-mozog: základ stroja "mozog" (systém, databáza, pamäť, brána modelov).

Cieľový stroj je k.stroje["mozog"] (čistý Debian 13 v kontajneri, systemd beží).
Príkazy na čítanie bežia s cita=True. sprav() je opakovateľné: cudzie súbory
a dáta neprepíše, nainštalované balíky znova neinštaluje, službu nerestartuje,
keď sa jej nastavenie nezmenilo, a bránu modelov preinštaluje len pri zmene
zámku. Obsah nastavení držíme v súboroch v instalacia/mozog/, nie v kóde.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from rd.kroky import Krok, Zistenie, pozri_zaznam
from rd.kroky.k00_pripravenost import rozbor_meminfo
from rd.stroj import ChybaPrikazu, Nasucho

REPO = Path(__file__).resolve().parents[2]
ZAMOK_CESTA = REPO / "instalacia" / "mozog" / "litellm.lock"

SKUPINA_ZAKLAD = "zaklad"
MIN_VOLNE_BAJTY = 5 * 1024 ** 3              # 5 GB
MIN_BUFFER_POOL_MB = 256
MAX_BUFFER_POOL_MB = 1024
SLUZBY_PORTY = (3306, 6333, 6334)            # MariaDB, Qdrant REST, Qdrant gRPC
LOOPBACK = {"127.0.0.1", "::1"}
PREDLADANE_PASMO = "Europe/Bratislava"
SCHEMA_VERZIA = 1

LOCALE_GEN = "/etc/locale.gen"
MARIADB_CNF = "/etc/mysql/mariadb.conf.d/60-redimo-domov.cnf"
QDRANT_CONFIG = "/etc/qdrant/config.yaml"
QDRANT_UNIT = "/etc/systemd/system/qdrant.service"
APT_BEZPECNOST = "/etc/apt/apt.conf.d/52-redimo-domov"
LITELLM_VENV = "/opt/litellm-kardea"
LITELLM_PIP = f"{LITELLM_VENV}/bin/pip"
LITELLM_BIN = f"{LITELLM_VENV}/bin/litellm"
LITELLM_LOCK_NA_STROJI = f"{LITELLM_VENV}/litellm.lock"
LITELLM_ZAMOK = f"{LITELLM_VENV}/.zamok"
ZNACKA = "/etc/redimo-domov/mozog"           # stroj spravuje náš inštalátor
CUDZIE_BALIKY = ("mariadb-server", "mysql-server", "qdrant")
CUDZIE_CESTY = ("/var/lib/mysql", "/etc/qdrant", LITELLM_VENV, "/opt/kardea", "/etc/kardea")

# Priečinky: cesta -> (vlastník, skupina, práva)
PRIECINKY = {
    "/opt/kardea": ("root", "root", "755"),
    "/opt/kardea/bin": ("root", "root", "755"),
    "/opt/kardea/litellm": ("root", "root", "755"),
    "/opt/kardea/mix": ("root", "root", "755"),
    "/opt/kardea/doplnky": ("root", "root", "755"),
    "/opt/kardea/trezor/sablony": ("root", "root", "755"),
    "/etc/kardea": ("root", "root", "755"),
    "/etc/kardea/domacnost": ("root", "kardea", "750"),
    "/var/lib/kardea": ("root", "root", "755"),
    "/var/log/kardea": ("root", "kardea", "770"),
}


# --- čisté rozbory (testovateľné bez stroja) --------------------------------

def vypocet_buffer_pool_mb(pamat_kb: int) -> int:
    """20 % pamäte stroja v MB, najmenej 256 MB a najviac 1 GB."""
    mb = max(pamat_kb, 0) // 1024
    return max(MIN_BUFFER_POOL_MB, min(MAX_BUFFER_POOL_MB, mb // 5))


def rozbor_ss_ltnh(text: str) -> dict[int, set[str]]:
    """Z výstupu `ss -ltnH` vráti port -> množina lokálnych adries."""
    vysledok: dict[int, set[str]] = {}
    for riadok in text.splitlines():
        casti = riadok.split()
        if len(casti) < 4:
            continue
        adresa, _, port = casti[3].rpartition(":")
        if not port.isdigit():
            continue
        vysledok.setdefault(int(port), set()).add(adresa.strip("[]"))
    return vysledok


def verejne_porty(rozbor: dict[int, set[str]]) -> list[int]:
    """Porty služieb, ktoré počúvajú na inej než loopback adrese."""
    return [p for p in SLUZBY_PORTY
            if any(a not in LOOPBACK for a in rozbor.get(p, set()))]


def chybajuce_baliky(text: str, baliky: list[str]) -> list[str]:
    """Balíky zo zoznamu, ktoré nie sú nainštalované.

    dpkg vypíše aj balík, ktorý len pozná; rozhoduje preto jeho stav, nie meno.
    """
    pritomne = {r.split()[1] for r in text.splitlines() if r.split()[:1] == ["installed"] and len(r.split()) == 2}
    return [b for b in baliky if b not in pritomne]


STAV_BALIKOV = ["dpkg-query", "-W", "-f=${db:Status-Status} ${Package}\\n"]
BEZ_OTAZOK = ["env", "DEBIAN_FRONTEND=noninteractive"]
DPKG = [*BEZ_OTAZOK, "dpkg", "--force-confold"]
CAKANIE_BALIKOV = 600
ZAMKY_BALIKOV = {"/var/lib/dpkg/lock", "/var/lib/dpkg/lock-frontend"}


def rozrobene_baliky(s, do=None) -> bool | None:
    """None znamená, že stav ešte nie je konečný. Existencia súboru zámku sama o sebe nič nehovorí."""
    def cas():
        zvysok = 120 if do is None else do - time.monotonic()
        if zvysok <= 0:
            raise ChybaPrikazu("Inštalácia balíkov beží aj po desiatich minútach. Počkajte, kým skončí, a krok zopakujte.")
        return min(120, zvysok)

    audit = s.spusti(["dpkg", "--audit"], cita=True, over=False, cas=cas())
    sprava = (audit.text + audit.chyba).lower()
    if "locked the database" in sprava or "lock was locked by another process" in sprava:
        return None
    zamky = s.spusti(["lslocks", "-rn", "-o", "PATH"], cita=True, cas=cas())
    if ZAMKY_BALIKOV.intersection(zamky.text.splitlines()):
        return None
    return bool(audit.text.strip())


def over_baliky(s, meno: str, krok: str) -> Zistenie | None:
    stav = rozrobene_baliky(s)
    if stav is None:
        return Zistenie(True, f"Na stroji {meno} práve beží inštalácia balíkov.")
    if stav:
        return Zistenie(False, f"Na stroji {meno} ostali rozrobené balíky.",
                        f"Spustite bin/domov sprav {krok}, dokončí prerušenú inštaláciu balíkov.")
    return None


def dokonci_baliky(s) -> None:
    """Po výpadku treba najprv dokončiť aj balíky, ktoré rozbalili nočné opravy."""
    do = time.monotonic() + CAKANIE_BALIKOV
    while (stav := rozrobene_baliky(s, do)) is None:
        if isinstance(s, Nasucho):
            return
        time.sleep(max(0, min(5, do - time.monotonic())))
    if stav:
        s.spusti([*DPKG, "--configure", "-a"], cas=900)


def instaluj_baliky(s, baliky: list[str], cas=900) -> None:
    dokonci_baliky(s)
    stav = s.spusti([*STAV_BALIKOV, *baliky], over=False, cita=True)
    if chybaju := chybajuce_baliky(stav.text, baliky):
        s.spusti([*BEZ_OTAZOK, "apt-get", "update"], cas=300)
        s.spusti([*BEZ_OTAZOK, "apt-get", "install", "-y", "--no-install-recommends", *chybaju], cas=cas)


def rozbor_os_release(text: str) -> dict[str, str]:
    """Kľúč = hodnota z /etc/os-release (riadky bez úvodzoviek)."""
    vysledok = {}
    for riadok in text.splitlines():
        kluc, _, hodnota = riadok.partition("=")
        if kluc and _:
            vysledok[kluc] = hodnota.strip('"')
    return vysledok


def je_debian_13(text: str) -> bool:
    d = rozbor_os_release(text)
    return d.get("ID") == "debian" and d.get("VERSION_ID") == "13"


def schema_verzie(text: str) -> set[int]:
    """Verzie z výstupu SELECT verzia FROM rd_schema."""
    return {int(r.strip()) for r in text.splitlines() if r.strip().isdigit()}


def rozbor_stat(text: str) -> dict[str, tuple[str, str, str]]:
    """Z výstupu `stat -c '%U %G %a %n'` vráti cesta -> (vlastník, skupina, práva)."""
    vysledok = {}
    for riadok in text.splitlines():
        casti = riadok.split()
        if len(casti) == 4:
            vysledok[casti[3]] = (casti[0], casti[1], casti[2])
    return vysledok


def volne_bajty(text: str) -> int:
    """Voľné bajty z výstupu `df -B1 --output=avail /` (0, ak sa nedá zistiť)."""
    for riadok in reversed(text.splitlines()):
        casti = riadok.split()
        if casti and casti[-1].isdigit():
            return int(casti[-1])
    return 0


def _nacitaj_json(cesta: Path):
    with open(cesta, encoding="utf-8") as f:
        return json.load(f)


def _baliky_zaklad() -> list[str]:
    data = _nacitaj_json(REPO / "instalacia" / "baliky.json")
    return [b["nazov"] for b in data["skupiny"][SKUPINA_ZAKLAD]["baliky"]]


def _citaj_alebo(s, cesta: str, predvolene: str = "") -> str:
    try:
        return s.citaj(cesta).decode("utf-8", "surrogateescape")
    except (OSError, ChybaPrikazu):      # v kontajneri zlyhá `cat`, lokálne open()
        return predvolene


class Mozog(Krok):
    id = "02-mozog"
    nazov = "Základ stroja mozog"
    zavisi = ("01-stroje",)
    clovek = ""

    # --- kontrola (len číta) -------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(
                False,
                "Stroj mozog nie je zapojený.",
                "Pripojte kontajner mozog do k.stroje['mozog'].",
            )]
        z: list[Zistenie] = []

        os_release = _citaj_alebo(s, "/etc/os-release")
        d = rozbor_os_release(os_release)
        ok = je_debian_13(os_release)
        z.append(Zistenie(
            ok,
            f"Operačný systém: {d.get('PRETTY_NAME') or 'neznámy'}." if ok
            else f"Stroj nie je čistý Debian 13 (ID={d.get('ID')}, VERSION_ID={d.get('VERSION_ID')}).",
            "Použite čistý Debian 13 v kontajneri so spusteným systemd.",
        ))

        if chyba := over_baliky(s, "mozog", self.id):
            z.append(chyba)
        zaklad = _baliky_zaklad()
        out = s.spusti([*STAV_BALIKOV, *zaklad],
                       over=False, cita=True)
        chybaju = chybajuce_baliky(out.text, zaklad)
        z.append(Zistenie(
            not chybaju,
            f"Všetkých {len(zaklad)} balíkov skupiny základ je nainštalovaných."
            if not chybaju else f"Chýbajú balíky skupiny základ: {', '.join(chybaju)}.",
            "Spustite krok 02-mozog, chýbajúce balíky nainštaluje.",
        ))

        mariadb_aktivna = s.spusti(["systemctl", "is-active", "mariadb"],
                                   over=False, cita=True).text.strip() == "active"
        z.append(Zistenie(
            mariadb_aktivna,
            "MariaDB je aktívna." if mariadb_aktivna else "MariaDB nie je aktívna.",
            f"Spustite krok 02-mozog, službu zapne; ak nepomôže, {pozri_zaznam('mozog', 'mariadb')}.",
        ))

        out = s.spusti(["mariadb", "kardea", "-N", "-B", "-e",
                        "SELECT verzia FROM rd_schema"], over=False, cita=True)
        ma_verziu = SCHEMA_VERZIA in schema_verzie(out.text)
        z.append(Zistenie(
            ma_verziu,
            f"Schéma databázy kardea má verziu {SCHEMA_VERZIA}."
            if ma_verziu else "Schéma databázy kardea nemá verziu 1 (tabuľka rd_schema chýba alebo je prázdna).",
            "Spustite krok 02-mozog, schému nahrá zo schema/001_zaklad.sql.",
        ))

        qdrant_aktivny = s.spusti(["systemctl", "is-active", "qdrant"],
                                  over=False, cita=True).text.strip() == "active"
        z.append(Zistenie(
            qdrant_aktivny,
            "Qdrant je aktívny." if qdrant_aktivny else "Qdrant nie je aktívny.",
            "Spustite krok 02-mozog, balík nainštaluje a službu zapne.",
        ))

        out = s.spusti(["curl", "-sS", "-m", "5", "-o", "/dev/null", "-w", "%{http_code}",
                        "http://127.0.0.1:6333/"], over=False, cita=True)
        qdrant_ok = out.kod == 0 and out.text.strip() == "200"
        z.append(Zistenie(
            qdrant_ok,
            "Qdrant odpovedá na http://127.0.0.1:6333/." if qdrant_ok
            else f"Qdrant na 127.0.0.1:6333 neodpovedá (HTTP {out.text.strip() or 'žiadne'}).",
            "Skontrolujte službu qdrant a nastavenie v /etc/qdrant/config.yaml.",
        ))

        rozbor = rozbor_ss_ltnh(s.spusti(["ss", "-ltnH"], cita=True).text)
        verejne = verejne_porty(rozbor)
        z.append(Zistenie(
            not verejne,
            "MariaDB a Qdrant počúvajú len na 127.0.0.1." if not verejne
            else f"Služby počúvajú na verejnej adrese: porty {', '.join(map(str, verejne))}.",
            "Skontrolujte výstup ss -ltnH a bind-address v nastaveniach služieb.",
        ))

        # `litellm --version` by načítal celý program, to sú sekundy a stovky MB pri každej kontrole domácnosti. Či brána naozaj
        # odpovedá, zistí krok 05-ucty.
        out = s.spusti([LITELLM_PIP, "show", "litellm", "litellm-enterprise"], over=False, cita=True)
        baliky = dict(re.findall(r"^Name: (\S+)\nVersion: (\S+)$", out.text, re.M))
        z.append(Zistenie(
            "litellm" in baliky,
            f"Brána modelov je nainštalovaná, LiteLLM {baliky['litellm']}." if "litellm" in baliky
            else "Brána modelov nie je nainštalovaná.",
            "Spustite krok 02-mozog, virtuálne prostredie vytvorí.",
        ))
        z.append(Zistenie(
            "litellm-enterprise" not in baliky,
            "Balík litellm-enterprise nie je nainštalovaný." if "litellm-enterprise" not in baliky
            else "Balík litellm-enterprise je nainštalovaný, čo nesmie byť.",
            "Odstráňte litellm-enterprise z /opt/litellm-kardea a spustite krok 02-mozog.",
        ))

        zamok = ZAMOK_CESTA.read_bytes()
        zamok_ok = (_citaj_alebo(s, LITELLM_LOCK_NA_STROJI).encode("utf-8", "surrogateescape") == zamok
                    and _citaj_alebo(s, LITELLM_ZAMOK).strip() == hashlib.sha256(zamok).hexdigest())
        z.append(Zistenie(
            zamok_ok,
            "Brána modelov má presne balíky z tohto vydania." if zamok_ok
            else "Brána modelov nemá balíky podľa zámku litellm.lock z tohto vydania.",
            "Spustite krok 02-mozog, balíky doinštaluje podľa zámku.",
        ))

        out = s.spusti(["stat", "-c", "%U %G %a %n", *PRIECINKY], over=False, cita=True)
        staty = rozbor_stat(out.text)
        nespravne = [c for c, ocakavane in PRIECINKY.items()
                     if staty.get(c) != ocakavane]
        z.append(Zistenie(
            not nespravne and len(staty) == len(PRIECINKY),
            "Všetky priečinky majú správneho vlastníka a práva." if not nespravne
            else f"Nesprávny vlastník alebo práva: {', '.join(nespravne)}.",
            "Spustite krok 02-mozog, priečinky vytvorí so správnymi právami.",
        ))

        volne = volne_bajty(s.spusti(["df", "-B1", "--output=avail", "/"], cita=True).text)
        ok = volne >= MIN_VOLNE_BAJTY
        z.append(Zistenie(
            ok,
            f"Voľné miesto na /: {volne / 1024**3:.1f} GB." if ok
            else f"Voľné miesto na / je len {volne / 1024**3:.1f} GB.",
            f"Uvoľnite aspoň {MIN_VOLNE_BAJTY // 1024**3} GB na úložisku stroja mozog.",
        ))

        return z

    # --- vykonanie (opakovateľné) --------------------------------------------

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        self._prevezmi_stroj(s)
        self._instaluj_baliky(s)
        self._nastav_jazyk_a_cas(s, k)
        self._vytvor_ucet_a_priecinky(s)
        self._nastav_mariadb(s)
        self._nastav_qdrant(s)
        self._nastav_litellm(s)
        self._nastav_bezpecnostne_opravy(s)

    def _prevezmi_stroj(self, s) -> None:
        """Prvý raz prijme len čistý Debian 13 a označí si ho. Cudzie služby a dáta nikdy nemení."""
        if s.spusti(["test", "-f", ZNACKA], over=False, cita=True).kod == 0:
            return
        if not je_debian_13(_citaj_alebo(s, "/etc/os-release")):
            raise ChybaPrikazu("Stroj mozog nie je Debian 13. Nič sa nezmenilo.")
        out = s.spusti([*STAV_BALIKOV, *CUDZIE_BALIKY], over=False, cita=True)
        cudzie = sorted(set(CUDZIE_BALIKY) - set(chybajuce_baliky(out.text, list(CUDZIE_BALIKY))))
        cudzie += [c for c in CUDZIE_CESTY if s.spusti(["test", "-e", c], over=False, cita=True).kod == 0]
        if cudzie:
            raise ChybaPrikazu(
                f"Na stroji mozog už je {', '.join(cudzie)} a nevytvoril to tento inštalátor. Nič sa "
                f"nezmenilo. Použite čistý stroj, ktorý vytvorí krok 01-stroje."
            )
        s.spusti(["install", "-d", "-m", "755", "/etc/redimo-domov"])
        s.zapis(ZNACKA, "Tento stroj spravuje inštalátor Redimo Domov.\n", prava=0o644)

    def _instaluj_baliky(self, s) -> None:
        instaluj_baliky(s, _baliky_zaklad())

    def _nastav_jazyk_a_cas(self, s, k) -> None:
        pasmo = getattr(k.profil, "casove_pasmo", None) or PREDLADANE_PASMO
        if "sk_sk.utf8" not in s.spusti(["locale", "-a"], cita=True).text.lower():
            # Debian číta zoznam jazykov zo súboru, príkaz sám ho nedopĺňa.
            gen = _citaj_alebo(s, LOCALE_GEN)
            if not any(r.split() == ["sk_SK.UTF-8", "UTF-8"] for r in gen.splitlines()):
                s.zapis(LOCALE_GEN, gen.rstrip("\n") + "\nsk_SK.UTF-8 UTF-8\n")
            s.spusti(["locale-gen"], cas=300)
        if "LANG=sk_SK.UTF-8" not in _citaj_alebo(s, "/etc/default/locale"):
            s.spusti(["update-locale", "LANG=sk_SK.UTF-8"])
        if s.spusti(["timedatectl", "show", "-p", "Timezone", "--value"],
                    cita=True).text.strip() != pasmo:
            s.spusti(["timedatectl", "set-timezone", pasmo])

    def _vytvor_ucet_a_priecinky(self, s) -> None:
        if s.spusti(["id", "kardea"], over=False, cita=True).kod != 0:
            s.spusti(["useradd", "--system", "--no-create-home",
                      "--shell", "/usr/sbin/nologin", "kardea"])
        for cesta, (vlastnik, skupina, prava) in PRIECINKY.items():
            s.spusti(["install", "-d", "-m", prava, "-o", vlastnik, "-g", skupina, cesta])

    def _nastav_mariadb(self, s) -> None:
        pamat_kb = rozbor_meminfo(_citaj_alebo(s, "/proc/meminfo"))
        sablona = (REPO / "instalacia" / "mozog" / "mariadb" /
                   "60-redimo-domov.cnf").read_text(encoding="utf-8")
        obsah = sablona.replace("{buffer_pool_mb}", str(vypocet_buffer_pool_mb(pamat_kb)))
        zmeneny = _citaj_alebo(s, MARIADB_CNF) != obsah
        if zmeneny:
            s.zapis(MARIADB_CNF, obsah, prava=0o644, vlastnik="root:root")
        aktivna = s.spusti(["systemctl", "is-active", "mariadb"],
                           over=False, cita=True).text.strip() == "active"
        if not aktivna:
            s.spusti(["systemctl", "enable", "--now", "mariadb"])
        elif zmeneny:
            s.spusti(["systemctl", "restart", "mariadb"])
        out = s.spusti(["mariadb", "-N", "-B", "-e", "SHOW DATABASES LIKE 'kardea'"],
                       over=False, cita=True)
        if "kardea" not in out.text:
            s.spusti(["mariadb", "-e",
                      "CREATE DATABASE IF NOT EXISTS kardea "
                      "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"])
        out = s.spusti(["mariadb", "kardea", "-N", "-B", "-e",
                        "SELECT verzia FROM rd_schema"], over=False, cita=True)
        if SCHEMA_VERZIA not in schema_verzie(out.text):
            schema = (REPO / "schema" / "001_zaklad.sql").read_text(encoding="utf-8")
            s.spusti(["mariadb", "kardea"], vstup=schema, cas=300)

    def _nastav_qdrant(self, s) -> None:
        q = _nacitaj_json(REPO / "instalacia" / "stiahnutia.json")["subory"]["qdrant"]
        if s.spusti(["id", "qdrant"], over=False, cita=True).kod != 0:
            s.spusti(["useradd", "--system", "--no-create-home",
                      "--shell", "/usr/sbin/nologin", "qdrant"])
        # Nastavenie aj jednotka musia byť na mieste skôr než program: keby ho balík hneď
        # spustil, počúva len na tomto stroji.
        zmena = False
        for zdroj, ciel in ((REPO / "instalacia" / "mozog" / "qdrant" / "config.yaml", QDRANT_CONFIG),
                            (REPO / "instalacia" / "mozog" / "systemd" / "qdrant.service", QDRANT_UNIT)):
            obsah = zdroj.read_text(encoding="utf-8")
            if _citaj_alebo(s, ciel) != obsah:
                s.spusti(["install", "-d", "-m", "755", ciel.rpartition("/")[0]])
                s.zapis(ciel, obsah, prava=0o644, vlastnik="root:root")
                zmena = True
        if zmena:
            s.spusti(["systemctl", "daemon-reload"])
        out = s.spusti(["dpkg-query", "-W", "-f=${Version}", "qdrant"], over=False, cita=True)
        # Verzia balíka má za verziou programu ešte poradie zostavenia, napríklad 1.21.0-1.
        if out.kod != 0 or out.text.strip().split("-")[0] != q["verzia"]:
            deb = f"/tmp/qdrant_{q['verzia']}_amd64.deb"
            s.spusti(["curl", "-fsSL", "--retry", "2", "-o", deb, q["url"]], cas=600)
            overeny = s.spusti(["sha256sum", "--check", "--strict", "--status"],
                               vstup=f"{q['sha256']}  {deb}\n", over=False)
            if overeny.kod != 0:
                s.spusti(["rm", "-f", deb])
                raise ChybaPrikazu(
                    "Odtlačok stiahnutého balíka Qdrant nesedí, balík sa nenainštaloval. "
                    "Zopakujte krok; ak sa to stane znova, neinštalujte ho a napíšte podpore."
                )
            # Naše nastavenie platí, balík sa naň nemá pýtať.
            dokonci_baliky(s)
            s.spusti([*DPKG, "-i", deb], cas=300)
            s.spusti(["rm", "-f", deb])
            zmena = True
        aktivny = s.spusti(["systemctl", "is-active", "qdrant"],
                           over=False, cita=True).text.strip() == "active"
        if not aktivny:
            s.spusti(["systemctl", "enable", "--now", "qdrant"])
        elif zmena:
            s.spusti(["systemctl", "restart", "qdrant"])

    def _nastav_litellm(self, s) -> None:
        lock = ZAMOK_CESTA.read_bytes()
        odtlacok = hashlib.sha256(lock).hexdigest()
        if s.spusti(["test", "-x", LITELLM_PIP], over=False, cita=True).kod != 0:
            s.spusti(["python3", "-m", "venv", LITELLM_VENV], cas=300)
        try:
            ulozeny = s.citaj(LITELLM_LOCK_NA_STROJI)
        except (OSError, ChybaPrikazu):
            ulozeny = None
        if ulozeny != lock:
            s.zapis(LITELLM_LOCK_NA_STROJI, lock, prava=0o644, vlastnik="root:root")
        if _citaj_alebo(s, LITELLM_ZAMOK).strip() != odtlacok:
            s.spusti([LITELLM_PIP, "install", "--no-deps", "--require-hashes",
                      "-r", LITELLM_LOCK_NA_STROJI], cas=900)
            s.spusti([LITELLM_BIN, "--version"], cas=300)       # čo sa nainštalovalo, sa musí dať spustiť
            s.spusti(["sync"])                                  # značka nesmie prežiť výpadok prúdu, ktorý knižnice neprežili
            s.zapis(LITELLM_ZAMOK, odtlacok, prava=0o644, vlastnik="root:root")
        # Službu brány modelov v tomto kroku nespúšťame.

    def _nastav_bezpecnostne_opravy(self, s) -> None:
        dokonci_baliky(s)
        out = s.spusti([*STAV_BALIKOV, "unattended-upgrades"], over=False, cita=True)
        if chybajuce_baliky(out.text, ["unattended-upgrades"]):
            s.spusti([*BEZ_OTAZOK, "apt-get", "install",
                      "-y", "--no-install-recommends", "unattended-upgrades"], cas=600)
        sablona = (REPO / "instalacia" / "mozog" / "apt" / "52-redimo-domov").read_text(
            encoding="utf-8")
        if _citaj_alebo(s, APT_BEZPECNOST) != sablona:
            s.zapis(APT_BEZPECNOST, sablona, prava=0o644, vlastnik="root:root")


KROK = Mozog()
