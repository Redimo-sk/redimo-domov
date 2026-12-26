"""Krok 10-agenti: pracovisko agenta domácnosti na stroji agenti a jediná cesta, ktorou odovzdá zmenu.

Modul agenti je predvolene vypnutý, vtedy je krok hotový a nič nerobí. So zapnutým modulom krok pripraví na stroji agenti
používateľa bez práv správcu, súbory vydania na čítanie, klon doplnkov domácnosti a pravidlá pre agenta. Na stroji mozog založí
používateľa odovzdavka. Kľúč agenta na ňom vie spustiť len kardea_odovzdavka.py a jeho súkromná časť stroj agenti neopustí.

Nástroj (Claude Code, Codex) nainštaluje `bin/domov agent <meno>`, prihlási sa v ňom človek vlastným účtom a krok prihlásenie
nikdy nečíta. Agenta spúšťa len človek. Vypnutie modulu mu cestu na stroj mozog hneď zavrie, práca aj návrhy ostanú.

Na tom istom stroji krok pripraví aj skúšobňu cudzích riešení (rd/skusobna.py), vypnutú. Agent ju spustiť ani zapnúť nevie.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import tarfile

from rd import navrhy as N
from rd import skusobna
from rd.kroky import Krok, Zistenie, pozri_zaznam
from rd.kroky.k02_mozog import REPO, STAV_BALIKOV, chybajuce_baliky, instaluj_baliky, over_baliky
from rd.kroky.k03_trezor import nahrad_subor
from rd.kroky.k04_ha import rozbor_zisteni
from rd.kroky.k06_domacnost import IP_PRICA, PROFIL, rozbor_ip_adres
from rd.stroj import ChybaPrikazu, Nasucho

# --- stroj agenti
AGENT, DOM = "agent", "/home/agent"
PRACA = f"{DOM}/domov"
KLUC = f"{DOM}/.ssh/odovzdavka"
SPRAVCA = "/opt/redimo-agent"                              # len správca; agent do svojho priečinka nesmie podstrčiť cieľ zápisu
ZNACKA = f"{SPRAVCA}/vydanie.sha256"
ETC = "/etc/redimo-domov"
SSH_NASTAVENIE, ZNAME = f"{ETC}/odovzdavka_ssh", f"{ETC}/odovzdavka_known_hosts"
NASTROJ = f"{ETC}/agent.json"                              # ktorý nástroj spustí domov-agent
POMOCNIK = "/usr/local/bin/domov-agent"
AKO_AGENT = ["runuser", "-u", AGENT, "--"]
OTAZKA_STAVU = [*AKO_AGENT, "ssh", "-F", SSH_NASTAVENIE, "mozog", "stav"]
SPRAVCOVSKE = {"root", "sudo", "adm", "wheel", "docker", "lxd"}
# --- stroj mozog
ODOVZDAVKA, DOM_ODOVZDAVKY = "odovzdavka", "/var/lib/redimo-odovzdavka"
AUTORIZOVANE = f"{DOM_ODOVZDAVKY}/.ssh/authorized_keys"
VYNUTENE = f'restrict,command="/usr/bin/python3 -I {N.KAM}/kardea_odovzdavka.py"'
KLUC_SERVERA = "/etc/ssh/ssh_host_ed25519_key.pub"
STROP_SSH = "/etc/systemd/system/ssh.service.d/redimo-domov.conf"
STROP_RELACIE = "/etc/systemd/system/user-{}.slice.d/redimo-domov.conf"          # {} je číslo používateľa odovzdavka
ZASUVKA, SLUZBA = "redimo-domov-navrhy.socket", "redimo-domov-navrhy@.service"
ZOZNAMY = "/opt/kardea/bin/kardea_ha_pripomienky.py"

AGENTI_V_REPO = REPO / "instalacia" / "agenti.json"
PRE_AGENTA = REPO / "instalacia" / "agenti"
PRAVIDLA = ("AGENTS.md", "CLAUDE.md")                      # tie isté pravidlá, Claude Code číta druhé meno
# Čo agent dostane na čítanie. Pokyny pre vývojárov vydania a pre inštaláciu (AGENTS.md, PROMPT.md) by ho zmiatli.
VYDANIE = ("VERZIA", "README.md", "SUCASTI.json", "bin", "docs", "domacnost-vzor", "instalacia", "jadro", "nastroje", "rd",
           "schema", "skusky", "testy")
RE_KLUC = re.compile(r"(ssh-ed25519 [A-Za-z0-9+/]{40,120}={0,2})(?: [\w.@-]*)?\s*")
VYPNUTY = "Agenti domácnosti sú vypnutí. Domácnosť funguje rovnako aj bez nich."
RADA = "Spustite krok 10-agenti."
VYBER = "Vyberte si ho: bin/domov agent claude alebo bin/domov agent codex."
PRIHLASENIE = ("V Proxmoxe otvorte stroj redimo-domov-agenti, záložku Console, a napíšte domov-agent. Prihláste sa vlastným "
               "účtom. Heslo ani kód nikomu inému nedávajte, ani agentovi, ktorý robí inštaláciu.")


def nastroje() -> dict:
    return json.loads(AGENTI_V_REPO.read_text(encoding="utf-8"))["nastroje"]


def baliky(skupina: str) -> list:
    data = json.loads((REPO / "instalacia" / "baliky.json").read_text(encoding="utf-8"))
    return [b["nazov"] for b in data["skupiny"][skupina]["baliky"]]


def subory_vydania() -> dict:
    """Cesta vo vydaní -> obsah."""
    subory = [c for v in VYDANIE for c in ([REPO / v] if (REPO / v).is_file() else sorted((REPO / v).rglob("*")))]
    return {c.relative_to(REPO).as_posix(): c.read_bytes() for c in subory
            if c.is_file() and not c.is_symlink() and c.suffix != ".pyc"}


def odtlacok(subory: dict) -> str:
    h = hashlib.sha256()
    for cesta, data in subory.items():
        h.update(f"{cesta}\0{hashlib.sha256(data).hexdigest()}\n".encode())
    return h.hexdigest()


def archiv(subory: dict) -> bytes:
    von = io.BytesIO()
    with tarfile.open(fileobj=von, mode="w:gz") as tar:
        for cesta, data in subory.items():
            polozka = tarfile.TarInfo(cesta)
            polozka.size, polozka.mode = len(data), 0o644
            tar.addfile(polozka, io.BytesIO(data))
    return von.getvalue()


def nastavenie_ssh(adresa: str) -> str:
    return f"""# Spravuje Redimo Domov. Jediná cesta na stroj mozog, spustiť sa na nej dajú len podklady, návrh a stav.
Host mozog
    HostName {adresa}
    HostKeyAlias mozog
    User {ODOVZDAVKA}
    IdentityFile {KLUC}
    IdentitiesOnly yes
    BatchMode yes
    StrictHostKeyChecking yes
    UserKnownHostsFile {ZNAME}
    GlobalKnownHostsFile /dev/null
    ClearAllForwardings yes
    ConnectTimeout 15
    ServerAliveInterval 30
"""


def _text(s, cesta: str) -> str | None:
    try:
        return s.citaj(cesta).decode("utf-8", "replace")
    except (OSError, ChybaPrikazu):
        return None


class Agenti(Krok):
    id = "10-agenti"
    nazov = "Pracovisko agenta domácnosti"
    zavisi = ("09-moduly",)
    clovek = ("Rozhodnite, či chcete agenta, ktorý domácnosť zlepšuje: bin/domov modul zapni alebo vypni agenti. "
              f"Keď áno, po tomto kroku si ho vyberte. {VYBER} {PRIHLASENIE}")

    # --- čítanie stavu ---------------------------------------------------------

    def _zapnuty(self, s) -> bool:
        try:
            return json.loads(s.citaj(f"{PROFIL}/domacnost.json"))["moduly"].get("agenti") is True
        except (OSError, ChybaPrikazu, ValueError, KeyError, TypeError, AttributeError):
            raise ChybaPrikazu("Profil domácnosti chýba alebo sa nedá prečítať. Spustite krok 06-domacnost.") from None

    @staticmethod
    def _je(s, *prikaz) -> bool:
        return s.spusti(list(prikaz), over=False, cita=True).kod == 0

    @staticmethod
    def _chybaju(s, skupina: str) -> list:
        treba = baliky(skupina)
        return chybajuce_baliky(s.spusti([*STAV_BALIKOV, *treba], over=False, cita=True).text, treba)

    @staticmethod
    def _verejny_kluc(a) -> str | None:
        """Súbor si vie agent prepísať. Do prístupu na stroj mozog preto prejde len jeden kľúč presného tvaru."""
        m = RE_KLUC.fullmatch(_text(a, f"{KLUC}.pub") or "")
        return m[1] if m else None

    @staticmethod
    def _adresa(s) -> str:
        adresa = rozbor_ip_adres(s.spusti(IP_PRICA, cita=True).text)
        if not adresa:
            raise ChybaPrikazu("Stroj mozog nemá adresu v domácej sieti. Skontrolujte jeho sieť krokom 01-stroje.")
        return adresa

    # --- kontrola (len číta) -------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        s, a = k.stroje.get("mozog"), k.stroje.get("agenti")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        try:
            if not self._zapnuty(s):
                return self._over_vypnuty(s, k.stroje["hostitel"])
            if a is None:
                return [Zistenie(False, "Stroj agenti nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
            if not self._je(a, "test", "-d", "/etc"):
                return [Zistenie(False, "Stroj agenti nebeží alebo neodpovedá.", "Spustite krok 01-stroje, stroj zapne.")]
            chyby = [z for z in (over_baliky(a, "agenti", self.id), over_baliky(s, "mozog", "02-mozog")) if z]
            if any(not z.ok for z in chyby):
                return chyby
            if chyba := self._chyba_pracoviska(a):
                return [*chyby, Zistenie(False, chyba, RADA)]
            zoznam = s.spusti([ZOZNAMY, "over", "zelania"], cas=120, over=False, cita=True).text
            return [*chyby, Zistenie(True, "Pracovisko agenta je pripravené a agent v ňom nemá práva správcu."),
                    *self._over_odovzdavku(a, s),
                    *rozbor_zisteni(zoznam, "Zoznam želaní pre agenta sa nedá skontrolovať.", RADA),
                    *skusobna.zistenia(k.stroje["hostitel"], a, self._chybaju(a, "skusobna")), self._over_nastroj(a)]
        except ChybaPrikazu as e:
            return [Zistenie(False, str(e), "Opravte príčinu a spustite kontrolu znova.")]

    def _over_vypnuty(self, s, h) -> list[Zistenie]:
        z = [Zistenie(True, VYPNUTY)]
        if self._je(s, "test", "-e", AUTORIZOVANE):
            z.append(Zistenie(False, "Agent má ešte prístup na odovzdanie zmeny, hoci modul agenti je vypnutý.", RADA))
        if skusobna.ostala(h):
            z.append(Zistenie(False, "Skúšobňa cudzích riešení sa dá ešte spustiť, hoci modul agenti je vypnutý.", RADA))
        return z

    def _chyba_pracoviska(self, a) -> str:
        skupiny = a.spusti(["id", "-nG", AGENT], over=False, cita=True)
        if skupiny.kod:
            return "Pracovisko agenta na stroji agenti ešte nie je."
        if spravca := SPRAVCOVSKE & set(skupiny.text.split()):
            return f"Používateľ agent má na stroji agenti práva navyše ({', '.join(sorted(spravca))}). Odoberte mu ich."
        if chybaju := self._chybaju(a, "agenti"):
            return f"Na stroji agenti chýbajú balíky: {', '.join(chybaju)}."
        if (_text(a, ZNACKA) or "").strip() != self._odtlacok():
            return "Agent má pravidlá a súbory zo staršej verzie Redimo Domov."
        if not self._cele_vydanie(a):
            return "Agentovi chýbajú pravidlá alebo súbory vydania."
        if not self._je(a, "test", "-d", f"{PRACA}/doplnky/.git"):
            return "Agent ešte nemá doplnky domácnosti."
        return ""

    @staticmethod
    def _cele_vydanie(a) -> bool:
        """Obsah patrí správcovi, priečinok okolo neho agentovi, vie ho teda zmazať, presunúť aj nahradiť svojím."""
        out = a.spusti(["stat", "-c", "%U", *(f"{PRACA}/{m}" for m in ("vydanie", *PRAVIDLA))], over=False, cita=True)
        return out.kod == 0 and set(out.text.split()) == {"root"}

    @staticmethod
    def _odtlacok() -> str:
        return odtlacok({**subory_vydania(), **{f"/{m}": (PRE_AGENTA / m).read_bytes() for m in ("AGENTS.md", "domov-agent")}})

    def _over_odovzdavku(self, a, s) -> list[Zistenie]:
        kluc = self._verejny_kluc(a)
        if kluc is None or _text(s, AUTORIZOVANE) != self._pristup(kluc):
            return [Zistenie(False, "Kľúč na odovzdanie zmeny chýba alebo nesedí.", RADA)]
        if _text(a, SSH_NASTAVENIE) != nastavenie_ssh(self._adresa(s)):
            return [Zistenie(False, "Stroj mozog má inú adresu, než pozná agent.", RADA)]
        out = a.spusti(OTAZKA_STAVU, cas=60, over=False, cita=True)
        try:
            navrhy = json.loads(out.text)["navrhy"]
            stavy = [(int(n["cislo"]), str(n["stav"])) for n in navrhy]
        except (ValueError, KeyError, TypeError):
            return [Zistenie(False, "Agent zmenu odovzdať nevie, stroj mozog mu neodpovedá.",
                             f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', 'ssh', ZASUVKA)}.")]
        z = [Zistenie(True, "Agent vie odovzdať zmenu a nič iné na stroji mozog spustiť nemôže.")]
        z += [Zistenie(False, N.NEDOKONCENE.format(c), f"Spustite bin/domov vrat {c}.") for c, stav in stavy
              if stav == "nasadzuje"]
        if caka := [str(c) for c, stav in stavy if stav == "caka"]:
            z.append(Zistenie(True, f"Na vaše rozhodnutie čakajú návrhy: {', '.join(caka)}. Pozrite si ich: bin/domov navrhy."))
        return z

    def _over_nastroj(self, a) -> Zistenie:
        """Bez agenta je domácnosť v poriadku, chýbajúci nástroj ani prihlásenie preto nie sú porucha a krok nezdržia."""
        try:
            n = json.loads(_text(a, NASTROJ) or "")
            nazov, program, prihlaseny = str(n["nazov"]), f"{DOM}/.local/bin/{n['program']}", f"{DOM}/{n['prihlaseny']}"
        except (ValueError, KeyError, TypeError):
            return Zistenie(True, f"Agent ešte nie je nainštalovaný. {VYBER}")
        if not self._je(a, "test", "-e", program):
            return Zistenie(True, f"{nazov} na stroji agenti chýba. {VYBER}")
        if not self._je(a, "test", "-s", prihlaseny):
            return Zistenie(True, f"{nazov} čaká na vaše prihlásenie. {PRIHLASENIE}")
        return Zistenie(True, f"{nazov} je pripravený. Spustíte ho v konzole stroja redimo-domov-agenti príkazom domov-agent.")

    # --- vykonanie (opakovateľné) --------------------------------------------

    def sprav(self, k) -> None:
        s, a = k.stroje["mozog"], k.stroje.get("agenti")
        if not self._zapnuty(s):
            self._zavri(s)
            zle = skusobna.odstran(k.stroje["hostitel"], a)
            k.zapis(f"{VYPNUTY} {zle}".rstrip())
            return
        if a is None:
            raise ChybaPrikazu("Stroj agenti nie je zapojený. Najprv dokončite krok 01-stroje.")
        k.zapis("Pripravujem pracovisko agenta. Trvá to niekoľko minút.")
        self._instaluj(a, "agenti")
        self._pracovisko(a)
        self._instaluj(s, "odovzdavka")
        self._odovzdavka(s)
        self._otvor(a, s)
        zle = [z for z in rozbor_zisteni(s.spusti([ZOZNAMY, "nastav", "zelania"], cas=2100, over=False).text,
                                         "Zoznam želaní pre agenta sa nepodarilo založiť.", RADA) if not z.ok]
        out = a.spusti([*AKO_AGENT, POMOCNIK, "podklady"], cas=900, over=False)
        if out.kod:
            zle.append(Zistenie(False, f"Agent nedostal podklady: {(out.chyba or out.text).strip()[-300:]}", RADA))
        if zle and not isinstance(s, Nasucho):
            raise ChybaPrikazu(" ".join(f"{z.co} {z.rada}" for z in zle))
        self._instaluj(a, "skusobna")                      # až nakoniec, agent sa zaobíde aj bez nej
        skusobna.nainstaluj(k.stroje["hostitel"], a)
        k.zapis(self._over_nastroj(a).co)

    def _instaluj(self, s, skupina: str) -> None:
        instaluj_baliky(s, baliky(skupina))

    def _pracovisko(self, a) -> None:
        if not self._je(a, "id", AGENT):
            a.spusti(["useradd", "--create-home", "--user-group", "--shell", "/bin/bash", AGENT])
        # V domove agenta píše on sám. Správca by tam mohol naraziť na podstrčený odkaz.
        a.spusti([*AKO_AGENT, "mkdir", "-p", PRACA])
        a.spusti([*AKO_AGENT, "install", "-d", "-m", "700", f"{DOM}/.ssh"])
        a.spusti(["install", "-d", "-m", "755", SPRAVCA, ETC])
        znacka = self._odtlacok()
        if (_text(a, ZNACKA) or "").strip() != znacka or not self._cele_vydanie(a):
            nove = f"{SPRAVCA}/vydanie"
            a.spusti(["rm", "-rf", nove])
            a.spusti(["install", "-d", "-m", "755", nove])
            a.spusti(["tar", "-xzf", "-", "--no-same-owner", "-C", nove], vstup=archiv(subory_vydania()), cas=300)
            a.spusti(["rm", "-rf", f"{PRACA}/vydanie"])
            a.spusti(["mv", "-T", nove, f"{PRACA}/vydanie"])
            a.zapis(POMOCNIK, (PRE_AGENTA / "domov-agent").read_bytes(), prava=0o755)
            for meno in PRAVIDLA:
                a.zapis(f"{PRACA}/{meno}", (PRE_AGENTA / "AGENTS.md").read_bytes(), prava=0o644)
            a.zapis(ZNACKA, znacka + "\n", prava=0o644)    # posledná, prerušené kopírovanie sa zopakuje

    def _odovzdavka(self, s) -> None:
        if not self._je(s, "id", ODOVZDAVKA):
            # Hviezdička je neplatné heslo: prihlásiť sa dá len kľúčom.
            s.spusti(["useradd", "--system", "--user-group", "--home-dir", DOM_ODOVZDAVKY, "--no-create-home",
                      "--shell", "/bin/sh", "--password", "*", ODOVZDAVKA])
        s.spusti(["install", "-d", "-m", "755", DOM_ODOVZDAVKY, f"{DOM_ODOVZDAVKY}/.ssh", N.KAM, f"{N.KAM}/siet"])
        stropy = self._stropy(s)
        for meno, zdroj in N.subory_programu().items():
            nahrad_subor(s, zdroj, f"{N.KAM}/{meno}", 0o644)
        nahrad_subor(s, REPO / "jadro" / "kardea" / "bin" / "kardea_ha_pripomienky.py", ZOZNAMY, 0o755)
        s.spusti(["python3", "-I", N.PROGRAM, "zaloz"], cas=120)
        jednotky = REPO / "instalacia" / "mozog" / "systemd"
        zmena = [nahrad_subor(s, jednotky / j, f"/etc/systemd/system/{j}", 0o644) for j in (ZASUVKA, SLUZBA)]
        if any(zmena) or stropy:
            s.spusti(["systemctl", "daemon-reload"])
        if stropy:
            s.spusti(["systemctl", "try-restart", "ssh.service"])
        if not self._jednotka(s, "is-enabled", ZASUVKA):
            s.spusti(["systemctl", "enable", ZASUVKA])
        if zmena[0] or not self._jednotka(s, "is-active", ZASUVKA):
            s.spusti(["systemctl", "restart", ZASUVKA])
        if not self._je(s, "test", "-f", KLUC_SERVERA):
            s.spusti(["ssh-keygen", "-A"])
        if not self._jednotka(s, "is-active", "ssh.service") and not self._jednotka(s, "is-active", "ssh.socket"):
            s.spusti(["systemctl", "enable", "--now", "ssh.service"])

    @staticmethod
    def _stropy(s) -> bool:
        """Koľko procesov smie agent naraz otvoriť cez SSH. Vráti, či sa niečo zmenilo."""
        cislo = s.spusti(["id", "-u", ODOVZDAVKA], over=False, cita=True).text.strip()
        ciele = {"ssh-strop.conf": STROP_SSH}
        if cislo.isdecimal():                    # nasucho používateľ ešte nie je
            ciele["odovzdavka-strop.conf"] = STROP_RELACIE.format(cislo)
        s.spusti(["install", "-d", "-m", "755", *(c.rpartition("/")[0] for c in ciele.values())])
        return any([nahrad_subor(s, REPO / "instalacia" / "mozog" / meno, ciel, 0o644) for meno, ciel in ciele.items()])

    @staticmethod
    def _jednotka(s, otazka: str, jednotka: str) -> bool:
        return s.spusti(["systemctl", otazka, jednotka], over=False, cita=True).text.strip() in ("active", "enabled")

    @staticmethod
    def _pristup(kluc: str) -> str:
        return f"{VYNUTENE} {kluc} redimo-domov-agenti\n"

    def _otvor(self, a, s) -> None:
        """Kľúč vznikne u agenta, na stroj mozog ide len jeho verejná časť s vynúteným príkazom. Odtlačok servera ide opačne,
        obe cez počítač s Proxmoxom, nie cez sieť."""
        if not self._je(a, "test", "-f", KLUC) or self._verejny_kluc(a) is None:
            # Keď polovica chýba alebo je pokazená, vznikne nový pár. Prázdne heslo kľúča ide cez sh, aby prázdny parameter
            # nestratil žiadny z programov po ceste.
            a.spusti([*AKO_AGENT, "sh", "-c", f"rm -f {KLUC} {KLUC}.pub; "
                                              f"ssh-keygen -q -t ed25519 -N '' -C redimo-domov-agenti -f {KLUC}"])
        kluc, server = self._verejny_kluc(a), RE_KLUC.fullmatch(_text(s, KLUC_SERVERA) or "")
        if kluc is None or server is None:
            if isinstance(a, Nasucho):                     # kľúč pri skúške nasucho nevznikol
                return
            raise ChybaPrikazu("Kľúč na odovzdanie zmeny sa nepodarilo pripraviť. Zopakujte krok 10-agenti.")
        for stroj, cesta, text in ((a, ZNAME, f"mozog {server[1]}\n"), (a, SSH_NASTAVENIE, nastavenie_ssh(self._adresa(s))),
                                   (s, AUTORIZOVANE, self._pristup(kluc))):
            if _text(stroj, cesta) != text:
                stroj.zapis(cesta, text, prava=0o644)

    def _zavri(self, s) -> None:
        """Bez kľúča sa agent na stroj mozog nedostane. Kde krok nikdy nebežal, sa nemení nič."""
        if self._je(s, "test", "-e", AUTORIZOVANE):
            s.spusti(["rm", "-f", AUTORIZOVANE])
            # Zmazaný kľúč nepustí nové spojenie, to už otvorené by však ostalo. Kód 1 znamená, že žiadne nebolo.
            s.spusti(["pkill", "-KILL", "-u", ODOVZDAVKA], over=False)
        if self._jednotka(s, "is-active", ZASUVKA) or self._jednotka(s, "is-enabled", ZASUVKA):
            s.spusti(["systemctl", "disable", "--now", ZASUVKA])

    # --- príkaz bin/domov agent -----------------------------------------------

    def nainstaluj(self, k, meno: str) -> int:
        """Nástroj od výrobcu do domova používateľa agent. Vráti 0, 1 keď sa to nedá, 3 keď sa má človek prihlásiť."""
        n, s, a = nastroje()[meno], k.stroje.get("mozog"), k.stroje.get("agenti")
        if n.get("overit"):
            k.zapis(f"{n['nazov']} zatiaľ nainštalovať neviem: {n['preco']}. {VYBER}")
            return 1
        if s is None or a is None or not self._zapnuty(s) or not self._je(a, "test", "-d", PRACA):
            k.zapis(N.NEPRIPRAVENE)
            return 1
        subor = f"{DOM}/{n['subor']}"
        if not self._je(a, "test", "-x", subor):
            k.zapis(f"Sťahujem {n['nazov']} {n['verzia']} od výrobcu, je to {n['velkost'] // 1_000_000} MB.")
            self._stiahni(a, n, subor)
        a.spusti([*AKO_AGENT, "mkdir", "-p", f"{DOM}/.local/bin"])
        a.spusti([*AKO_AGENT, "ln", "-sfn", subor, f"{DOM}/.local/bin/{n['program']}"])
        a.spusti([*AKO_AGENT, "env", f"HOME={DOM}", f"{DOM}/.local/bin/{n['program']}", "--version"], cas=120)
        a.zapis(NASTROJ, json.dumps({p: n[p] for p in ("nazov", "verzia", "program", "prihlasenie", "prihlaseny")},
                                    ensure_ascii=False, indent=2) + "\n", prava=0o644)
        k.zapis(self._over_nastroj(a).co)
        return 0 if self._je(a, "test", "-s", f"{DOM}/{n['prihlaseny']}") else 3

    @staticmethod
    def _stiahni(a, n: dict, subor: str) -> None:
        d = f"{SPRAVCA}/stiahnute"                         # sem agent nezapíše, súbor preto nevymení za iný
        a.spusti(["rm", "-rf", d])
        a.spusti(["install", "-d", "-m", "755", d])
        try:
            a.spusti(["curl", "--fail", "--location", "--proto", "=https", "--retry", "3", "--silent", "--show-error",
                      "-o", f"{d}/subor", n["url"]], cas=3600)
            overeny = a.spusti(["sha256sum", "--check", "--strict", "--status"], vstup=f"{n['sha256']}  {d}/subor\n", cas=300,
                               over=False)
            if overeny.kod != 0:
                raise ChybaPrikazu(f"Odtlačok stiahnutého súboru nesedí, {n['nazov']} sa nenainštaloval. Skúste to znova; ak sa "
                                   "to zopakuje, neinštalujte ho a napíšte podpore.")
            zdroj = f"{d}/subor"
            if n.get("v_archive"):
                a.spusti(["tar", "-xzf", zdroj, "--no-same-owner", "-C", d, n["v_archive"]], cas=300)
                zdroj = f"{d}/{n['v_archive']}"
            a.spusti(["chmod", "755", zdroj])
            a.spusti([*AKO_AGENT, "install", "-D", "-m", "755", zdroj, subor], cas=300)
        finally:
            a.spusti(["rm", "-rf", d], over=False)


KROK = Agenti()
