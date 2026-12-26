"""Kto sa k počítaču dostane ako jeho správca.

Agent, ktorý dom staval, má v počítači vlastný kľúč. Kým tam je, dom odovzdaný nie je. Kontrola hľadá zabudnutý prístup: účty,
ktoré správcom sú alebo sa ním vedia stať, ich kľúče a účty a tokeny Proxmoxu. Úmyselne skrytý nenájde, správca vie zmeniť aj
kontrolu, a človeku to povie doklad o odovzdaní. Cudzí prístup program nikdy neodoberie, len ho ukáže a povie, čo s ním.

Vlastný prístup potvrdí majiteľ vo svojom termináli (bin/domov pristup moj). Pri kľúči to platí na odtlačok celého kľúča, popis si
doň môže napísať ktokoľvek. Potvrdenie zanikne, keď prístup z počítača zmizne.
"""
from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import json
import posixpath
import re
import shlex
import time
from dataclasses import dataclass

from rd.kroky import CLOVEK, Zistenie, kod
from rd.odovzdanie import vymenuj
from rd.stroj import ChybaPrikazu

POTVRDENE = "/var/lib/redimo-domov/pristup.json"
HLAVNY_UCET = "root@pam"
SKUPINY_SPRAVCOV = ("sudo", "wheel")
NASTAVENIE_SSH = "/etc/ssh/sshd_config"
# Cez tieto voľby pustí SSH dnu aj toho, kto v súboroch s kľúčmi nie je. Koho, to kontrola nezistí, preto majú byť vypnuté.
INE_CESTY_SSH = {"authorizedkeyscommand": "none", "trustedusercakeys": "none", "authorizedprincipalscommand": "none",
                 "hostbasedauthentication": "no"}
DEN = 86400
KLUCE_POCITACA = ("id_rsa", "id_ed25519", "id_ecdsa")
AGENT = "agent-redimo-domov"         # tak si má kľúč pomenovať agent (docs/NAVOD-AGENT.md)
OVER = "cd /opt/redimo-domov && bin/domov over 13-odovzdanie"
POTVRD = "cd /opt/redimo-domov && bin/domov pristup moj"
# Kto sa vie prihlásiť heslom správcu, si zrušením kľúča ani účtu nezavrie cestu do vlastného počítača.
AKO_ROOT = "prihláste sa do Proxmoxu menom root (keď to nejde, nič nerušte)"
SHA = "SHA256:"
KRATKY = len(SHA) + 12             # toľko z odtlačku človek vidí a zadáva; dva kľúče s rovnakým začiatkom prakticky nie sú
MAX_MENO = 60
# Riadok sa číta ako v sshd. Pred kľúčom môžu byť voľby a medzera v úvodzovkách ich neukončí, inak by sa kľúč dal ukryť za iný,
# napísaný v príkaze.
V_UVODZOVKACH = r'"(?:\\"|\\(?!")|[^"\\])*"'
RIADOK_RE = re.compile(r'((?:\\"|\\(?!")|' + V_UVODZOVKACH + r'|[^ \t"\\])+[ \t]+)??'
                       r'(?:ssh|ecdsa|sk)-[\w@.-]+[ \t]+(AAAA[A-Za-z0-9+/]+=*)(?:[ \t]+(.*))?$')
STAVY = {"pocitac": "patrí tomuto počítaču", "moj": "potvrdili ste ho ako svoj", "cudzi": "cudzí"}
DRUHY = {"kluc": "kľúč", "system": "účet", "ucet": "účet", "token": "token"}      # „system“ je účet samotného počítača


@dataclass(frozen=True)
class Pristup:
    druh: str                      # z DRUHY
    id: str                        # celý odtlačok kľúča alebo meno účtu; prázdny pri riadku, ktorému nerozumieme
    meno: str                      # popis kľúča; bez neho koniec jeho riadka, aby ho človek v súbore našiel
    stav: str                      # zo STAVY
    ucet: str = "root"             # do ktorého účtu počítača kľúč púšťa a v ktorom súbore je
    subor: str = ""
    podpisuje: bool = False        # pustí každý kľúč, ktorý sa ním podpíše (cert-authority); potvrdiť sa preto nedá

    @property
    def skratka(self) -> str:
        return self.id[:KRATKY] if self.druh == "kluc" else self.id

    def __str__(self) -> str:
        odtlacok = f" ({self.skratka or 'nečitateľný riadok'}{', podpisuje ďalšie kľúče' * self.podpisuje})"
        odtlacok = odtlacok if self.druh == "kluc" else ""
        return f"{DRUHY[self.druh]} „{self.meno}“{odtlacok}{'' if self.ucet == 'root' else f' v účte {self.ucet}'}"


# --- čítanie ----------------------------------------------------------------------

def odtlacok(kluc: str) -> str:
    """Rovnaký odtlačok, aký ukazuje ssh-keygen."""
    try:
        obsah = base64.b64decode(kluc, validate=True)
    except (binascii.Error, ValueError):
        return ""
    return SHA + base64.b64encode(hashlib.sha256(obsah).digest()).decode("ascii").rstrip("=")


def rozbor_klucov(text: str) -> list:
    """Riadky súboru s kľúčmi: (celý odtlačok, meno, či podpisuje ďalšie). Riadok, ktorému nerozumieme, ostáva v zozname bez
    odtlačku."""
    kluce = []
    for riadok in (r.strip() for r in text.split("\n")):
        if not riadok or riadok.startswith("#"):
            continue
        koniec = f"…{riadok[-12:]}"
        if not (m := RIADOK_RE.match(riadok)):
            kluce.append(("", koniec, False))
            continue
        volby = re.sub(V_UVODZOVKACH, "", m[1] or "").strip().lower().split(",")
        popis = "".join(c for c in m[3] or "" if c.isprintable()).strip()
        kluce.append((odtlacok(m[2]), popis[-MAX_MENO:] or koniec, "cert-authority" in volby))
    return kluce


def _text(h, cesta: str) -> str:
    """Obsah súboru; keď súbor nie je, prázdny text. Čo sa nedá prečítať, sa nesmie tváriť ako prázdne."""
    try:
        return h.citaj(cesta).decode("utf-8", "replace")
    except FileNotFoundError:
        # V Proxmoxe je to odkaz do /etc/pve. Keď nebeží pve-cluster, kľúče len nevidno, preč nie sú.
        if h.spusti(["test", "-L", cesta], over=False, cita=True).kod == 0:
            raise ChybaPrikazu(f"{cesta} vedie na súbor, ktorý práve chýba") from None
        return ""
    except OSError as e:
        raise ChybaPrikazu(f"{cesta} sa nedá prečítať ({e.strerror or type(e).__name__})") from None


def potvrdene(h) -> dict:
    """Čo majiteľ potvrdil: celý odtlačok -> {"meno", "cas"}. Poškodený zoznam nepotvrdzuje nič, majiteľ to zopakuje."""
    try:
        return dict(json.loads(_text(h, POTVRDENE) or '{"moje": {}}')["moje"])
    except (ValueError, KeyError, TypeError):
        return {}


def _ma_sudo(h, meno: str) -> bool:
    """Čo účet smie, vie presne len samotné sudo: pravidlo môže byť aj v /etc/sudoers.d, pre skupinu alebo pre všetkých."""
    v = h.spusti(["sudo", "-n", "-l", "-U", meno], over=False, cita=True)
    if v.kod == 127 or "not allowed to run sudo" in v.text + v.chyba:      # 127: sudo v počítači nie je
        return False
    if "may run the following commands" in v.text:
        return True
    raise ChybaPrikazu(f"práva účtu {meno} sa nedajú zistiť, spustite sudo -l -U {meno}")


def spravcovia(h) -> dict:
    """Účty počítača, ktoré správcom sú alebo sa ním vedia stať: meno -> (uid, domov). Vypnutý účet, ani taký, do ktorého sa nikto
    neprihlási, k nim nepatrí."""
    def zaznamy(poli: int, *co) -> list:
        riadky = h.spusti(["getent", *co], over=False, cita=True).text.splitlines()
        return [z for z in (r.split(":") for r in riadky) if len(z) == poli]
    skupiny = zaznamy(4, "group", *SKUPINY_SPRAVCOV)
    clenovia, cisla = {m for s in skupiny for m in s[3].split(",")}, {s[2] for s in skupiny}
    vypnute = {u[0] for u in zaznamy(9, "shadow") if u[7].isdigit() and int(u[7]) <= time.time() // DEN}
    vysledok = {}
    for meno, _, uid, gid, _, domov, shell in zaznamy(7, "passwd"):
        if meno == "root" or meno not in vypnute and (uid == "0" or not shell.endswith(("/nologin", "/false")) and (
                meno in clenovia or gid in cisla or _ma_sudo(h, meno))):
            vysledok[meno] = uid, domov
    if "root" not in vysledok:
        raise ChybaPrikazu("zoznam účtov počítača sa nedá prečítať")
    return vysledok


def _over_vynimky_ssh(h) -> None:
    """Čo platí len pre spojenia z niektorej adresy, server SSH nepovie. Taký riadok nastavenia je preto neprečítaný stav."""
    cakaju, precitane = [NASTAVENIE_SSH], set()
    while cakaju:
        subor = cakaju.pop()
        if subor in precitane:
            continue
        precitane.add(subor)
        for riadok in _text(h, subor).split("\n"):
            m = re.match(r"\s*(include|match)[\s=]+([^#]*)", riadok, re.I)
            slova = m[2].replace("=", " ").replace('"', "").split() if m else []
            if m and m[1].lower() == "include":
                cakaju += [c for vzor in slova for c in _podla_vzoru(h, posixpath.join(posixpath.dirname(NASTAVENIE_SSH), vzor))]
            elif not {s.lower() for s in slova[::2]} <= {"all", "user", "group"}:
                raise ChybaPrikazu(f"v {subor} je riadok „{riadok.strip()}“, ktorý platí len pre niektoré spojenia, a koho "
                                   "pustí, sa zistiť nedá")


def _podla_vzoru(h, vzor: str) -> list:
    priecinok, meno = posixpath.split(vzor)
    if re.search(r"[*?[]", priecinok):
        raise ChybaPrikazu(f"v nastavení servera SSH je „Include {vzor}“, ktoré súbory to sú, sa zistiť nedá")
    return h.spusti(["find", priecinok, "-maxdepth", "1", "-name", meno], over=False, cita=True).text.splitlines()


def subory_klucov(h, meno: str, uid: str, domov: str) -> list:
    """Súbory, v ktorých server SSH naozaj hľadá kľúče účtu."""
    v = h.spusti(["sshd", "-T", "-C", f"user={meno}"], over=False, cita=True)
    if v.kod == 127:                                               # bez servera SSH platia predvolené miesta
        return [f"{domov}/.ssh/authorized_keys", f"{domov}/.ssh/authorized_keys2"]
    miesta = " ".join(re.findall(r"^authorizedkeysfile (.+)$", v.text, re.M)).split()
    if v.kod or not miesta:
        raise ChybaPrikazu(f"nastavenie servera SSH sa nedá prečítať ({(v.chyba.strip() or 'bez dôvodu').splitlines()[-1]})")
    for volba, hodnota in re.findall(r"^(\w+) (.+)$", v.text, re.M):
        if INE_CESTY_SSH.get(volba, hodnota) != hodnota:
            raise ChybaPrikazu(f"v nastavení servera SSH ({NASTAVENIE_SSH} a súbory, ktoré vkladá) je „{volba} {hodnota}“ a koho "
                               "to pustí, sa zistiť nedá")
    znacky = {"%h": domov, "%u": meno, "%U": uid, "%%": "%"}
    return [posixpath.join(domov, re.sub("%[huU%]", lambda z: znacky[z[0]], c)) for c in miesta if c != "none"]


def _kluce_pocitaca(h, domov: str) -> set:
    """Odtlačky vlastných kľúčov počítača; Proxmox si taký pridáva sám. Vychádzajú zo súkromnej časti: do súboru .pub si vie kľúč
    zapísať ktokoľvek."""
    odtlacky = set()
    for meno in KLUCE_POCITACA:
        v = h.spusti(["ssh-keygen", "-y", "-P", "", "-f", f"{domov}/.ssh/{meno}"], over=False, cita=True)
        odtlacky |= {o for o, *_ in rozbor_klucov(v.text) if o} if v.kod == 0 else set()
    return odtlacky


def kluce(h) -> list:
    """Všetky kľúče, ktorými sa dá prihlásiť do účtov, ktoré správcom sú alebo sa ním vedia stať."""
    _over_vynimky_ssh(h)
    ucty_, moje = spravcovia(h), potvrdene(h)
    pocitac = _kluce_pocitaca(h, ucty_["root"][1])
    vysledok = []
    for ucet, (uid, domov) in ucty_.items():
        for cesta in subory_klucov(h, ucet, uid, domov):
            for o, meno, podpisuje in rozbor_klucov(_text(h, cesta)):
                stav = "cudzi" if podpisuje else "pocitac" if o in pocitac else "moj" if o in moje else "cudzi"
                vysledok.append(Pristup("kluc", o, meno, stav, ucet, cesta, podpisuje))
    return vysledok


def ucty_pocitaca(h) -> list:
    """Ďalšie účty s právami správcu. Agent si taký mohol vytvoriť len pre pohodlie a zabudnúť naň."""
    moje = potvrdene(h)
    return [Pristup("system", m, m, "moj" if m in moje else "cudzi") for m in spravcovia(h) if m != "root"]


def ucty(h) -> list:
    """Zapnuté účty Proxmoxu okrem hlavného a ich tokeny. Práva sa neposudzujú, na čistom počítači nie je ani jeden."""
    v = h.spusti(["pvesh", "get", "/access/users", "--full", "1", "--output-format", "json"], cita=True)
    moje = potvrdene(h)
    try:
        zapnute = [u for u in json.loads(v.text) if u.get("enable", 1) not in (0, "0")]
        mena = [("ucet", u["userid"]) for u in zapnute if u["userid"] != HLAVNY_UCET]
        mena += [("token", f"{u['userid']}!{t['tokenid']}") for u in zapnute for t in u.get("tokens") or ()]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ChybaPrikazu("zoznam účtov Proxmoxu sa nedá prečítať") from None
    return [Pristup(druh, meno, meno, "moj" if meno in moje else "cudzi") for druh, meno in mena]


def vsetky(h) -> list:
    return kluce(h) + ucty_pocitaca(h) + ucty(h)


# --- posúdenie --------------------------------------------------------------------

def _mena(pristupy: list) -> str:
    return vymenuj(dict.fromkeys(map(str, pristupy)))


def _ktory(cudzie: list) -> str:
    return " alebo ".join(dict.fromkeys(shlex.quote(p.skratka) for p in cudzie))


def _najprv_svoje(cudzie: list) -> str:
    """Vlastný prístup sa potvrdzuje skôr, než sa ide niečo rušiť. Inak by majiteľ podľa rady prišiel o ten svoj."""
    return f"Čo je vaše, nechajte a najprv potvrďte: {POTVRD} {_ktory(cudzie)}. " if cudzie else ""


def _rada_kluce(cudzie: list) -> str:
    """Posledná vec, ktorú agent človeku povie. Potom už k počítaču nemá prístup, preto v nej musí byť celý postup."""
    mozno_vase = [p for p in cudzie if p.meno != AGENT]                    # menom sa radí mazať len riadok agenta
    co = [f"riadok s koncom „{AGENT}“"] * (len(mozno_vase) < len(cudzie)) + ["riadky, ktoré nepoznáte"] * bool(mozno_vase)
    otvor = " a potom ".join(f"nano {s}" for s in dict.fromkeys(p.subor for p in cudzie))
    podpis = "Riadok, ktorý podpisuje ďalšie kľúče, sa potvrdiť nedá, nahraďte ho kľúčom, ktorý používate. "
    svoje = _najprv_svoje([p for p in mozno_vase if p.id and not p.podpisuje])
    return (f"{podpis * any(p.podpisuje for p in cudzie)}{svoje}Keď agent skončí, {AKO_ROOT}, vyberte svoj počítač, potom Shell, "
            f"napíšte {otvor}, zmažte {vymenuj(co)} a uložte to klávesmi Ctrl+O, Enter a Ctrl+X. Overíte to príkazom {OVER}")


def _rada_ucty_pocitaca(cudzie: list) -> str:
    """Účet sa nemaže, len vypne: vrátiť sa to dá a jeho súbory ostanú."""
    return (f"{_najprv_svoje(cudzie)}Čo nepoznáte, keď agent skončí, vypnite: {AKO_ROOT}, vyberte svoj počítač, potom Shell, a "
            f"napíšte usermod --lock --expiredate 1 {_ktory(cudzie)}")


def _rada_ucty(cudzie: list) -> str:
    return (f"{_najprv_svoje(cudzie)}Čo nepoznáte, zmažte: {AKO_ROOT} a otvorte Datacenter, Permissions, Users a API Tokens")


def posud(pristupy: list, ziadny: str, rada) -> list:
    """Cudzí prístup nie je chyba, ktorú by mal niekto opraviť. Čaká sa na človeka, kým ho odoberie."""
    moje, cudzie = ([p for p in pristupy if p.stav == stav] for stav in ("moj", "cudzi"))
    z = [Zistenie(True, f"K počítaču máte vlastný prístup, ktorý ste potvrdili: {_mena(moje)}.", priznaj=True)] if moje else []
    if cudzie:
        return z + [Zistenie(False, f"K počítaču má prístup niekto cudzí: {_mena(cudzie)}.", rada(cudzie), CLOVEK)]
    return z + [Zistenie(True, ziadny)]


POSUDKY = ((kluce, "Cudzí kľúč správcu počítača kontrola nenašla.", _rada_kluce),
           (ucty_pocitaca, "Ďalší účet s právami správcu počítača kontrola nenašla.", _rada_ucty_pocitaca),
           (ucty, "Cudzí účet ani token v Proxmoxe kontrola nenašla.", _rada_ucty))


def zistenia(h) -> list:
    z = []
    for precitaj, ziadny, rada in POSUDKY:
        try:
            z += posud(precitaj(h), ziadny, rada)
        except (ChybaPrikazu, OSError) as e:
            z.append(Zistenie(False, f"Nedá sa overiť, kto sa môže do počítača prihlásiť: {e}.",
                              "Nájdite príčinu, opravte ju a kontrolu zopakujte. Kým sa to nedá zistiť, dom odovzdaný nie je."))
    return list(dict.fromkeys(z))                                  # účty počítača potrebujú dva posudky, dôvod stačí raz


# --- príkaz bin/domov pristup --------------------------------------------------------

def _zapis(h, moje: dict) -> None:
    h.spusti(["mkdir", "-p", posixpath.dirname(POTVRDENE)])
    h.zapis(POTVRDENE, json.dumps({"moje": moje}, ensure_ascii=False, indent=2) + "\n")


def uprac(h) -> None:
    """Zabudne potvrdenia toho, čo v počítači už nie je. Keby sa taký kľúč vrátil, majiteľ ho potvrdzuje znova. Čo sa práve nedá
    prečítať, povie samotná kontrola."""
    with contextlib.suppress(ChybaPrikazu, OSError):
        if moje := potvrdene(h):
            su = {p.id for p in vsetky(h)}
            if set(moje) - su:
                _zapis(h, {o: m for o, m in moje.items() if o in su})


def prehlad(h) -> tuple:
    """Kód, zoznam prístupov a vety pre človeka."""
    uprac(h)
    pristupy, z = [], []
    for precitaj, ziadny, rada in POSUDKY:
        su = precitaj(h)
        pristupy += su
        z += posud(su, ziadny, rada)
    return kod(z), pristupy, ["K počítaču má prístup:", *(f"- {p}, {STAVY[p.stav]}" for p in pristupy),
                              "- každý, kto pozná heslo správcu", *(x.rada for x in z if not x.ok)]


def _je_to(p: Pristup, zadane: str) -> bool:
    """Kľúč sa zadáva začiatkom odtlačku, ako ho program vypisuje, účet a token celým menom."""
    zadane = zadane.rstrip(".")                                  # bodka na konci vety sa pri kopírovaní ľahko pridá
    if p.druh != "kluc":
        return p.id == zadane
    zaciatok = zadane.removeprefix(SHA)
    return len(zaciatok) >= KRATKY - len(SHA) and p.id.removeprefix(SHA).startswith(zaciatok)


def potvrd(h, zadane: str, suhlasi, *, zamok=contextlib.nullcontext) -> tuple:
    """Zapíše prístup ako majiteľov. `suhlasi(otázka)` sa spýta človeka. Vráti kód a vetu."""
    # Ten istý kľúč môže byť v počítači dvakrát. Potvrdiť sa dá len ako obyčajný, nie ako podpisujúci.
    def zhody():
        return {p.id: p for p in sorted(vsetky(h), key=lambda p: not p.podpisuje) if _je_to(p, zadane)}

    zhodne = zhody()
    if len(zhodne) != 1:
        return 2, ("Rovnako sa začína viac odtlačkov, zadajte ho celý." if zhodne else
                   f"Prístup {zadane} v počítači nie je. Všetky vypíše bin/domov pristup.")
    p, = zhodne.values()
    if p.podpisuje:
        return 2, f"Potvrdiť sa to nedá, {p} pustí aj každého, koho podpíše. Nahraďte jeho riadok kľúčom, ktorý používate."
    if p.stav == "pocitac":
        return 0, f"Potvrdzovať to netreba, {p} patrí tomuto počítaču."
    if p.stav == "cudzi":
        if not suhlasi(f"Kto má {p}, dostane sa k celému počítaču. Je váš a nemá ho nikto iný, ani agent? Napíšte áno: "):
            return 3, f"Nič sa nezmenilo, {p} ostáva cudzí."
        with zamok():
            if zhody() != zhodne:
                return 3, "Prístup sa medzitým zmenil. Skontrolujte ho príkazom bin/domov pristup."
            uprac(h)
            _zapis(h, {**potvrdene(h), p.id: {"meno": p.meno, "cas": int(time.time())}})
    return 0, f"Zapísané, {p} je váš. Kontrola ho bude ďalej pripomínať. Keď ho z počítača odstránite, potvrdenie zanikne."
