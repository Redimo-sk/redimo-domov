"""Jediné miesto, kde sa spúšťajú príkazy: lokálne, v kontajneri, cez ssh alebo nasucho."""
from __future__ import annotations

import os
import re
import secrets
import shlex
import shutil
import subprocess
import time
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class Vystup:
    kod: int
    text: str
    chyba: str


# Príkazy, ktoré určite nič nemenia, aj s presným tvarom argumentov. Označenie `cita=True`
# nestačí a neznámy tvar sa berie ako zmena.
_OTAZKA = re.compile(r"SELECT (?:COUNT\(\*\)|\w+(?:, ?\w+)*) FROM \w+(?: WHERE \w+ ?= ?(?:\d+|'[\w.-]*'))?"
                     r"|SHOW DATABASES LIKE '\w+'")
_IP = re.compile(r"-[46oj]|addr|link|route|show|dev|scope|global|default|[a-z]+\d+")
_UCET = r"[A-Za-z0-9_][\w.-]*\$?"
_KOD_ODPOVEDE = re.compile(r"-sS -m \d+ -o /dev/null -w %\{http_code\} https?://[\w.:/-]+")


def _otazka(a) -> bool:
    """Len jednoduchá otázka na jednu tabuľku; `INTO`, funkcie ani ďalšie voľby neprejdú."""
    if "-e" not in a[:-1]:
        return False
    i = a.index("-e")
    ostatne = a[:i] + a[i + 2:]
    return bool(_OTAZKA.fullmatch(a[i + 1])) and all(c in ("-N", "-B") or re.fullmatch(r"\w+", c) for c in ostatne)


_CITACIE = {
    "cat": None, "stat": None, "test": None, "id": None, "df": None, "getent": None,
    "lslocks": lambda a: a == ["-rn", "-o", "PATH"],
    "dpkg": lambda a: a == ["--audit"],
    "dpkg-query": None, "pveversion": None, "readlink": None, "ls": None,
    "date": lambda a: len(a) == 1 and a[0].startswith("+"),
    "ss": lambda a: a == ["-ltnH"],
    # Verejná časť súkromného kľúča, platné nastavenie SSH pre účet a čo účtu dovolí sudo. Všetky len vypíšu.
    "ssh-keygen": lambda a: len(a) == 5 and a[:4] == ["-y", "-P", "", "-f"]
    and re.fullmatch(r"/[\w./-]*/\.ssh/id_\w+", a[4]) is not None,
    "sshd": lambda a: len(a) == 3 and a[:2] == ["-T", "-C"] and re.fullmatch("user=" + _UCET, a[2]) is not None,
    "sudo": lambda a: len(a) == 4 and a[:3] == ["-n", "-l", "-U"] and re.fullmatch(_UCET, a[3]) is not None,
    "ip": lambda a: "show" in a and all(_IP.fullmatch(c) for c in a),
    "locale": lambda a: a == ["-a"],
    "find": lambda a: not any(c.startswith(("-exec", "-ok", "-delete", "-fprint", "-fls")) for c in a),
    "systemctl": lambda a: a[:1] in (["is-active"], ["is-enabled"], ["show"], ["list-unit-files"], ["status"]),
    "timedatectl": lambda a: a[:1] == ["show"],
    "pvesh": lambda a: a[:1] == ["get"],
    "pvesm": lambda a: a[:1] == ["status"],
    "lsblk": lambda a: a == ["-J", "-o", "NAME,PATH,TYPE,FSTYPE,LABEL,UUID"],
    "findmnt": lambda a: len(a) == 5 and a[:2] == ["-J", "-T"] and a[2].startswith("/")
    and a[3:] == ["-o", "SOURCE,FSTYPE,UUID"],
    "pveam": lambda a: a[:1] in (["available"], ["list"]),
    "qm": lambda a: a[:1] in (["config"], ["status"]) or (
        a[:2] == ["guest", "cmd"] and a[3:] in (["network-get-interfaces"], ["get-fsinfo"])),
    # Zdravie a teplota disku. Spiaci disk smartctl s `-n standby` nezobudí.
    "smartctl": lambda a: a == ["--scan", "-j"] or (
        len(a) == 8 and a[:6] == ["-n", "standby", "-H", "-A", "-j", "-d"] and re.fullmatch(r"[\w,+-]{1,20}", a[6]) is not None
        and re.fullmatch(r"/dev/[\w/-]{1,40}", a[7]) is not None),
    "pct": lambda a: a[:1] in (["config"], ["status"], ["list"]) or (
        a[:1] == ["exec"] and a[2:3] == ["--"] and len_cita(a[3:])),
    "curl": lambda a: bool(_KOD_ODPOVEDE.fullmatch(" ".join(a))),
    "mariadb": _otazka,
    "/opt/litellm-kardea/bin/pip": lambda a: a[:1] == ["show"],
    "/usr/local/sbin/domov-trezor": lambda a: a == ["zoznam"],
    "/opt/kardea/bin/kardea_brana_config.py": lambda a: a == ["over"],
    "/opt/kardea/bin/kardea_brana_siet.py": lambda a: a == ["over"],
    "/opt/redimo-siet/jadro/siet/ochrana_siet.py": lambda a: a == ["over"],
    "/opt/kardea/bin/kardea_ha_poistky.py": lambda a: a == ["over"],
    "/opt/kardea/bin/kardea_ha_povely.py": lambda a: a == ["over"],
    "/opt/kardea/bin/kardea_ha_rozhovor.py": lambda a: a == ["over"],
    "/opt/kardea/bin/kardea_ha_satelity.py": lambda a: a == ["over"],
    "/opt/kardea/bin/kardea_strazca.py": lambda a: a == ["stav"],
    "/opt/kardea/bin/kardea_limity.py": lambda a: a == ["prehlad"],
    # `schval`, `kluce`, `raz` a ďalšie menia, preto tu nie sú.
    "/opt/kardea/bin/kardea_kanal.py": lambda a: a in (["stav"], ["navrhy"]) or (
        len(a) == 2 and a[0] == "ukaz" and re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", a[1]) is not None),
    "/opt/kardea/bin/kardea_moduly.py": lambda a: a in (["over"], ["zoznam"]),
    "/opt/kardea/bin/kardea_ha_pomoc.py": lambda a: a == ["over"],
    "/opt/kardea/bin/kardea_ha_pripomienky.py": lambda a: a in (["over"], ["over", "zelania"], ["over", "nakup"]),
    # Agentov kľúč na stroji mozog spustí len odovzdávku a `stav` v nej len číta.
    "runuser": lambda a: a == ["-u", "agent", "--", "ssh", "-F", "/etc/redimo-domov/odovzdavka_ssh", "mozog", "stav"],
    "/opt/kardea/bin/kardea_ha_priprava.py": lambda a: a[:2] == ["over", "--ha"] and len(a) == 3
    and re.fullmatch(r"[A-Za-z0-9][\w.-]*", a[2]) is not None,
    "python3": lambda a: len(a) == 4 and a[:3] == ["-I", "/opt/kardea/bin/kardea_domacnost.py", "over"]
    and re.fullmatch(r"/etc/kardea/[\w-]+", a[3]) is not None,
}


def len_cita(prikaz) -> bool:
    """True, keď príkaz určite nič nemení. Neznámy príkaz sa berie ako zmena."""
    prikaz = [str(c) for c in prikaz]
    pravidlo = _CITACIE.get(prikaz[0], False) if prikaz else False
    return pravidlo is None or bool(pravidlo and pravidlo(prikaz[1:]))


class ChybaPrikazu(Exception):
    """Príkaz skončil nenulovým kódom alebo prekročil časový strop."""


ZNAME_SERVERY = "/etc/redimo-domov/known_hosts"
CAKAJ_ZAPNUTIE_S = 5            # po reštarte počítača zapína stroje aj sám Proxmox


def _vstup_bytes(vstup) -> bytes | None:
    if vstup is None:
        return None
    if isinstance(vstup, bytes):
        return vstup
    return vstup.encode("utf-8")


class Stroj:
    """Základ pre všetky druhy strojov. Príkaz je vždy zoznam, nikdy reťazec.

    `cita=True` označuje príkaz, ktorý nič nemení. Skúška nasucho a kontrola kroku spustia
    len príkazy, ktoré pozná `len_cita`.
    """

    meno: str = "stroj"

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False) -> Vystup:
        raise NotImplementedError

    def citaj(self, cesta) -> bytes:
        raise NotImplementedError

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root") -> None:
        raise NotImplementedError

    def terminal(self, prikaz) -> int:
        """Spustí príkaz v termináli človeka (vstup aj výstup sú jeho), vráti návratový kód."""
        raise ChybaPrikazu(f"Stroj {self.meno}: príkaz '{prikaz[0]}' sa nedá spustiť v termináli.")


def zapni(hostitel: Stroj, nastroj: str, id: int, *, cas: int = 300) -> None:
    """Zapne virtuálny stroj (`qm`) alebo kontajner (`pct`).

    Po reštarte počítača zapína stroje aj sám Proxmox. Keď nás predbehne, `start` skončí chybou, hoci stroj beží alebo práve
    nabieha. Preto rozhoduje stav stroja, nie kód príkazu.
    """
    v = hostitel.spusti([nastroj, "start", str(id)], cas=cas, over=False)
    if v.kod == 0:
        return
    subeh = any(s in v.chyba for s in ("already running", "lock"))
    for pokus in range(12 if subeh else 1):
        if pokus:
            time.sleep(CAKAJ_ZAPNUTIE_S)
        stav = hostitel.spusti([nastroj, "status", str(id)], over=False, cita=True)
        if stav.kod == 0 and stav.text.strip() == "status: running":
            return
    riadky = [r for r in v.chyba.strip().splitlines() if r.strip()]
    raise ChybaPrikazu(f"Stroj {hostitel.meno}: stroj {id} sa nezapol, '{nastroj}' skončil kódom {v.kod}: "
                       f"{riadky[-1] if riadky else 'bez výpisu chyby'}")


def bez_pct(prikaz: list) -> list | None:
    """`pct exec` je len obal: pol sekundy až sekundu sa spúšťa a potom zavolá tento príkaz. Kontrola domácnosti ho volá dvesto
    razy, preto ide do kontajnera rovno. None, keď o kontajner nejde."""
    if prikaz[:2] == ["pct", "exec"] and prikaz[3:4] == ["--"]:
        return ["lxc-attach", "-n", prikaz[2], "--keep-env", "--", *prikaz[4:]]
    return None


ZAMOK_KROKU_FD = ContextVar("zamok_kroku", default=None)


class Lokalny(Stroj):
    CISTA_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

    def __init__(self, meno: str = "lokalny"):
        self.meno = meno

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False) -> Vystup:
        prikaz, obsah = list(prikaz), _vstup_bytes(vstup)
        vystup = self._beh(priamo, obsah, cas, False) if (priamo := bez_pct(prikaz)) else None
        if vystup is None or vystup.kod and vystup.chyba.startswith("lxc-attach:"):     # dôvod povie pct zrozumiteľnejšie
            vystup = self._beh(prikaz, obsah, cas, over)
        if over and vystup.kod != 0:
            riadky = [r for r in vystup.chyba.strip().splitlines() if r.strip()]
            posledny = riadky[-1] if riadky else "bez výpisu chyby"
            raise ChybaPrikazu(
                f"Stroj {self.meno}: príkaz '{prikaz[0]}' skončil kódom "
                f"{vystup.kod}: {posledny}"
            )
        return vystup

    def _beh(self, prikaz: list, obsah: bytes | None, cas, over: bool) -> Vystup:
        prostredie = {"LANG": "C.UTF-8", "PATH": self.CISTA_PATH}
        zdedene = ()
        # Aktualizácia volá krok z iného vydania. Len jemu odovzdá otvorený zámok aj na prípad, že sama skončí skôr.
        fd = ZAMOK_KROKU_FD.get()
        if (fd is not None and prikaz[:3] == ["python3", "-I", "-B"] and prikaz[4:5] == ["sprav"]
                and prikaz[3].endswith("/bin/domov") and "--tento-strom" in prikaz):
            prostredie["REDIMO_DOMOV_ZAMOK_FD"] = str(fd)
            zdedene = (fd,)
        try:
            hotovo = subprocess.run(
                prikaz,
                **({"stdin": subprocess.DEVNULL} if obsah is None else {"input": obsah}),
                capture_output=True,
                timeout=cas,
                env=prostredie, pass_fds=zdedene,
            )
        except subprocess.TimeoutExpired as e:
            raise ChybaPrikazu(
                f"Stroj {self.meno}: príkaz '{prikaz[0]}' prekročil čas {cas} s."
            ) from None
        except OSError as e:
            if not over:
                return Vystup(127, "", f"{prikaz[0]}: {e.strerror}")
            raise ChybaPrikazu(
                f"Stroj {self.meno}: príkaz '{prikaz[0]}' sa nedá spustiť ({e.strerror})."
            ) from None
        return Vystup(
            kod=hotovo.returncode,
            text=hotovo.stdout.decode("utf-8", "surrogateescape"),
            chyba=hotovo.stderr.decode("utf-8", "surrogateescape"),
        )

    def terminal(self, prikaz) -> int:
        env = {"LANG": "C.UTF-8", "PATH": self.CISTA_PATH, "TERM": os.environ.get("TERM", "dumb")}
        try:
            return subprocess.run(list(prikaz), env=env).returncode
        except OSError as e:
            raise ChybaPrikazu(f"Stroj {self.meno}: príkaz '{prikaz[0]}' sa nedá spustiť ({e.strerror}).") from None

    def citaj(self, cesta) -> bytes:
        with open(cesta, "rb") as f:
            return f.read()

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root") -> None:
        # Obsah môže byť tajomstvo, súbor preto od začiatku číta len vlastník.
        docasny = f"{cesta}.docasny-{secrets.token_hex(6)}"
        fd = os.open(docasny, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(_vstup_bytes(obsah) or b"")
                f.flush()
                os.fsync(f.fileno())
            if os.geteuid() == 0:
                shutil.chown(docasny, *vlastnik.split(":"))
            os.chmod(docasny, prava)
            os.replace(docasny, cesta)
        except BaseException:
            os.unlink(docasny)
            raise
        # Zápis prežije aj výpadok prúdu hneď po ňom. Podľa stavu na disku sa po ňom odomyká a zapína zastavený stroj.
        if os.name == "posix":                   # vývojár na Windows priečinok otvoriť nevie
            priecinok = os.open(os.path.dirname(os.path.abspath(cesta)), os.O_RDONLY)
            try:
                os.fsync(priecinok)
            finally:
                os.close(priecinok)


ZAPIS_SUBORU = 'umask 077; set -C; cat > "$1" && chown "$2" "$1" && chmod "$3" "$1"'


class _CezPrikazy(Stroj):
    """Spoločné čítanie a zápis pre stroje dostupné len cez príkazy."""

    def citaj(self, cesta) -> bytes:
        return self.spusti(["cat", cesta], cita=True).text.encode("utf-8", "surrogateescape")

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root") -> None:
        # Obsah môže byť tajomstvo, súbor preto od začiatku číta len vlastník. Vstup sa číta cez `cat`, nie z /dev/stdin: ten sa
        # v kontajneri otvára nanovo a rúru, ktorú vlastní správca počítača, správca kontajnera otvoriť nesmie.
        docasny = f"{cesta}.docasny-{secrets.token_hex(6)}"
        ucet, _, skupina = vlastnik.partition(":")
        try:
            self.spusti(["sh", "-c", ZAPIS_SUBORU, "zapis", docasny, f"{ucet}:{skupina or ucet}", f"{prava:04o}"],
                        vstup=_vstup_bytes(obsah) or b"")
            self.spusti(["mv", "-fT", docasny, cesta])
        except ChybaPrikazu:
            self.spusti(["rm", "-f", docasny], over=False)
            raise


class Kontajner(_CezPrikazy):
    """Kontajner na hostiteľovi Proxmoxu, ovládaný cez `pct exec`."""

    def __init__(self, hostitel: Stroj, id):
        self.hostitel = hostitel
        self.id = id
        self.meno = f"kontajner:{id}"

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False) -> Vystup:
        return self.hostitel.spusti(
            ["pct", "exec", str(self.id), "--", *prikaz],
            vstup=vstup, cas=cas, over=over, cita=cita,
        )

    def terminal(self, prikaz) -> int:
        return self.hostitel.terminal(["pct", "exec", str(self.id), "--", *prikaz])


class Vzdialeny(_CezPrikazy):
    """Vzdialený stroj cez ssh; argumenty sa zložia bezpečne cez shlex.join."""

    def __init__(self, adresa, ucet: str = "root"):
        self.adresa = adresa
        self.ucet = ucet
        self.meno = f"vzdialeny:{ucet}@{adresa}"
        self._lokal = Lokalny(self.meno)

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False) -> Vystup:
        cmd = [
            "ssh",
            "-o", "BatchMode=yes",
            # Odtlačok servera musí byť vopred overený človekom, neznámy server sa odmietne.
            "-o", "StrictHostKeyChecking=yes",
            "-o", f"UserKnownHostsFile={ZNAME_SERVERY}",
            f"{self.ucet}@{self.adresa}",
            shlex.join(prikaz),
        ]
        return self._lokal.spusti(cmd, vstup=vstup, cas=cas, over=over)


class LenCitanie(Stroj):
    """Obal pre kontroly krokov: zmenu odmietne, aj keby ju krok omylom skúsil."""

    def __init__(self, stroj: Stroj):
        self.__stroj = stroj
        self.meno = stroj.meno

    def __getattr__(self, meno):
        # Len to, čo číta. Vnorený stroj dostane rovnaký obal, inak by sa zákaz dal obísť.
        if meno == "hostitel":
            return LenCitanie(self.__stroj.hostitel)
        if meno in ("id", "adresa", "bezi"):
            return getattr(self.__stroj, meno)
        raise AttributeError(f"Kontrola nemá prístup k '{meno}' stroja {self.meno}.")

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False) -> Vystup:
        if vstup is not None or not len_cita(prikaz):
            raise ChybaPrikazu(f"Stroj {self.meno}: kontrola smie len čítať, príkaz '{prikaz[0]}' sa nespustil.")
        return self.__stroj.spusti(prikaz, cas=cas, over=over, cita=True)

    def citaj(self, cesta) -> bytes:
        return self.__stroj.citaj(cesta)

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root") -> None:
        raise ChybaPrikazu(f"Stroj {self.meno}: kontrola smie len čítať, {cesta} sa nezapísal.")

    def terminal(self, prikaz) -> int:
        raise ChybaPrikazu(f"Stroj {self.meno}: kontrola smie len čítať, príkaz '{prikaz[0]}' sa nespustil.")


class Nasucho(Stroj):
    """Nič nezmení: čítanie prepustí na skutočný stroj, zmeny len zaznamená. Čo by už bolo zapísané, prečíta späť, aby sa tá istá
    zmena neukázala dvakrát a ďalší krok mal na čom stáť."""

    def __init__(self, stroj: Stroj):
        self.__stroj, self.__zapisane = stroj, {}
        self.meno = f"nasucho:{stroj.meno}"
        self.zaznam: list = []

    def __getattr__(self, meno):
        if meno in ("id", "adresa", "bezi"):            # stroj s Home Assistantom sa pýta len na ne, nič nemenia
            return getattr(self.__stroj, meno)
        raise AttributeError(f"Skúška nasucho nemá prístup k '{meno}' stroja {self.meno}.")

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False) -> Vystup:
        if cita:
            return LenCitanie(self.__stroj).spusti(prikaz, vstup=vstup, cas=cas, over=over)
        self.zaznam.append({"prikaz": list(prikaz)})
        return Vystup(0, "", "")

    def citaj(self, cesta) -> bytes:
        return self.__zapisane[str(cesta)] if str(cesta) in self.__zapisane else self.__stroj.citaj(cesta)

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root") -> None:
        self.__zapisane[str(cesta)] = data = _vstup_bytes(obsah) or b""
        self.zaznam.append({
            "zapis": cesta,
            "velkost": len(data),
            "prava": prava,
            "vlastnik": vlastnik,
        })
