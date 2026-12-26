"""Pripojené služby z pohľadu človeka: bin/domov sluzba pridaj, stav a odober (docs/SLUZBY.md).

Prácu robí kardea_sluzby.py na stroji mozog pod vlastným používateľom. Pripojiť službu smie len človek: prečíta si, čo služba vie a čo
chce vedieť, opíše kód z jej obrazovky a správca to potvrdí v telefóne. Až potom vznikne jej kľúč, ide rovno do trezora a do služby.
"""
from __future__ import annotations

import contextlib
import json
import secrets

from rd.kroky.k03_trezor import SPUSTAC, nasad_mapu
from rd.stroj import ChybaPrikazu

ZAKLAD = "/opt/redimo-sluzby"
PROGRAM = f"{ZAKLAD}/jadro/kardea/bin/kardea_sluzby.py"
POUZIVATEL, SLUZBA = "redimo-sluzby", "redimo-domov-sluzby.service"
ZOZNAM, STAV = "/etc/kardea/sluzby.json", "/var/lib/redimo-sluzby/stav.json"
POLOZKA, V_PAMATI = "KARDEA_SLUZBY_KLUCE", "/run/kardea/trezor/sluzby_kluce"
NAJVIAC = 16
ZAMOK = "/run/redimo-domov-sluzby.zamok"
NEPRIPRAVENE = "Rozhranie pre pripojené služby ešte nie je pripravené. Spustite bin/domov sprav 17-sluzby."
PRIDAT_SMIE = "Pripojiť službu smie len človek vo svojom termináli: bin/domov sluzba pridaj <adresa>"
DOVODY = {"neozyva_sa": "neozýva sa, dom ju hľadá sám", "kluc": "na jej adrese sa hlási zariadenie s iným kľúčom, nič mu neposielam",
          "odpoved": "odpovedá inak, než sa dohodlo; povedzte to jej autorovi",
          "nepozna_dom": "tento dom už nepozná, pripojte ju znova", "trezor": "jej kľúč v trezore chýba, odoberte ju a pripojte znova"}

# Aj jednorazový príkaz beží oddelene: číta cudzí text zo siete a potrebuje len domácu sieť.
_VLASTNOSTI = (
    f"User={POUZIVATEL}", f"Group={POUZIVATEL}", "NoNewPrivileges=yes", "CapabilityBoundingSet=", "ProtectSystem=strict", "ProtectHome=yes",
    "ProtectProc=invisible", "ProtectKernelTunables=yes", "ProtectKernelModules=yes", "ProtectControlGroups=yes", "RestrictNamespaces=yes",
    "RestrictSUIDSGID=yes", "LockPersonality=yes", "PrivateTmp=yes", "PrivateDevices=yes", "MemoryMax=128M", "MemorySwapMax=0", "TasksMax=16",
    "UMask=0077", "LimitCORE=0", "RuntimeMaxSec=400", "RestrictAddressFamilies=AF_UNIX AF_INET", "IPAddressDeny=any",
    "IPAddressAllow=localhost 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16")
_NEVIDI = "-/etc/kardea-trezor -/run/kardea -/run/mysqld -/var/lib/kardea -/var/lib/redimo-sluzby -/var/lib/redimo-siet"
# Len žiadosť správcovi ide do Home Assistanta. Potrebuje jeho adresu z profilu a token.
_ZIADOST = ("SupplementaryGroups=kardea", "LoadCredential=ha_token:/run/kardea/trezor/ha_token", f"InaccessiblePaths={_NEVIDI}")


def je(s, *prikaz) -> bool:
    return s.spusti(list(prikaz), over=False, cita=True).kod == 0


def _pripravene(s) -> bool:
    return s is not None and je(s, "test", "-f", PROGRAM) and je(s, "id", POUZIVATEL)


def program(k, prikaz: str, vstup: dict) -> tuple[int, dict]:
    """(kód, odpoveď programu); vety pre človeka sú v poli `vety`. Kód aj kľúč idú vstupom, nikdy argumentom."""
    s = k.stroje.get("mozog")
    if not _pripravene(s):
        return 1, {"vety": [NEPRIPRAVENE]}
    vlastnosti = (*_VLASTNOSTI, *(_ZIADOST if prikaz == "ziadost" else (f"InaccessiblePaths={_NEVIDI} -/etc/kardea",)))
    out = s.spusti(["systemd-run", "--quiet", "--pipe", "--wait", "--collect", "--service-type=exec",
                    *(f"--property={v}" for v in vlastnosti), "/usr/bin/python3", "-I", PROGRAM, prikaz],
                   vstup=json.dumps(vstup, ensure_ascii=False), cas=420, over=False)
    try:
        v = json.loads(out.text)
        return (out.kod, v) if isinstance(v, dict) and isinstance(v.get("vety"), list) else (1, {"vety": [NEPRIPRAVENE]})
    except ValueError:
        return out.kod or 1, {"vety": ["Program na stroji mozog neodpovedal. Skúste to znova a potom spustite bin/domov sprav "
                                       "17-sluzby."]}


# --- čo je schválené --------------------------------------------------------------------------------------------------------


def zoznam(s) -> list:
    """Schválené služby. Nečitateľný zoznam je chyba, inak by ho ďalšie pripojenie potichu prepísalo."""
    if not je(s, "test", "-e", ZOZNAM):
        return []
    try:
        return list(json.loads(s.citaj(ZOZNAM))["sluzby"])
    except (OSError, ChybaPrikazu, ValueError, KeyError, TypeError):
        raise ChybaPrikazu(f"Zoznam pripojených služieb {ZOZNAM} na stroji mozog sa nedá prečítať. Obnovte ho zo zálohy.") from None


def _kluce(s) -> dict:
    if not je(s, "test", "-e", V_PAMATI):
        return {}
    try:
        return dict(json.loads(s.citaj(V_PAMATI)))
    except (OSError, ChybaPrikazu, ValueError, TypeError):
        raise ChybaPrikazu("Kľúče služieb sa z trezora nedajú prečítať. Spustite bin/domov over 03-trezor.") from None


def _uloz_kluce(s, kluce: dict) -> None:
    """Hodnota ide do trezora vstupom príkazu, nikdy argumentom. Prázdny zoznam v ňom ostáva, služba ho pri štarte číta."""
    nasad_mapu(s)
    s.spusti([SPUSTAC, "vloz", POLOZKA], vstup=json.dumps(kluce, sort_keys=True))
    s.spusti([SPUSTAC, "napln"])


def _uloz_zoznam(s, sluzby: list) -> None:
    s.zapis(ZOZNAM, json.dumps({"sluzby": sorted(sluzby, key=lambda z: z["meno"])}, ensure_ascii=False, indent=1) + "\n", prava=0o600)
    if s.spusti(["systemctl", "is-enabled", SLUZBA], over=False, cita=True).text.strip() != "enabled":
        s.spusti(["systemctl", "enable", SLUZBA])
    s.spusti(["systemctl", "restart", SLUZBA])


@contextlib.contextmanager
def _sam():
    """Dva príkazy naraz by si prepísali zoznam aj kľúče: pripojená služba by zmizla, odobratá by sa potichu vrátila."""
    try:
        import fcntl
    except ImportError:                                         # vývojár na Windows, hostiteľ je vždy Linux
        yield
        return
    with open(ZAMOK, "w", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


# --- príkazy -------------------------------------------------------------------------------------------------------------------


def pridaj(k, adresa: str, clovek, *, zamok=contextlib.nullcontext) -> tuple[int, list]:
    """`clovek` je terminál človeka: povedz, potvrd a opytaj. Kým správca nepotvrdí, nič sa neuloží a služba o dome nevie nič."""
    kod, v = program(k, "popis", {"adresa": adresa})
    if kod:
        return 1, v["vety"]
    s, popis, nazov = k.stroje["mozog"], v["popis"], v["popis"]["nazov"]
    pred = zoznam(s)
    ostatne = [z for z in pred if z["meno"] != popis["meno"]]
    doteraz = next((z for z in pred if z["meno"] == popis["meno"]), None)
    if len(ostatne) >= NAJVIAC:
        return 1, [f"Pripojených služieb je už {NAJVIAC}, viac ich dom neobslúži. Niektorú najprv odoberte."]
    text = [*v["vety"], "", f"Odtlačok jej kľúča: {v['odtlacok']}", "Názvy a vety napísal autor služby, dom ich len zobrazuje."]
    if doteraz:
        text += ["", "Služba s týmto menom je už pripojená" + (". Toto pripojenie nahradí doterajšie." if doteraz["odtlacok"] == v["odtlacok"]
                 else ", ale s iným kľúčom. Pokračujte, len ak ste ju sami vymenili alebo preinštalovali.")]
    if not clovek.potvrd("\n".join(text), "Pripojiť túto službu? Napíšte áno: "):
        return 1, ["Nič sa nezmenilo."]
    signaly = [c for c in v["chce"] if clovek.potvrd(f"{nazov} chce vedieť, {c['co']}. Dozvie sa len áno alebo nie, nie kde a kto.",
                                                     "Dovoliť? Napíšte áno: ")]
    spojenie = {"adresa": v["adresa"], "odtlacok": v["odtlacok"]}
    if (kod_sluzby := _kod(k, spojenie, clovek)) is None:
        return 1, ["Nič sa nepripojilo. Zobrazte na službe nový kód a spustite príkaz znova."]
    clovek.povedz("Kód sedí. Správcovi prišla žiadosť do telefónu, nech ju do piatich minút potvrdí.")
    vie = "O dome sa dozvie len to, " + " a ".join(c["co"] for c in signaly) if signaly else "O dome sa nedozvie nič"
    kod, o = program(k, "ziadost", {"meno": popis["meno"], "veta": f"Pripojiť službu {nazov}. {vie}."})
    if kod:
        return 1, [*o["vety"], "Nič sa nepripojilo."]
    with zamok(), _sam():
        teraz = zoznam(s)                                       # kým správca potvrdzoval, mohol sa zoznam zmeniť
        if next((z for z in teraz if z["meno"] == popis["meno"]), None) != doteraz:
            return 3, ["Túto službu medzitým niekto zmenil. Skontrolujte bin/domov sluzba stav a pripojenie zopakujte."]
        platne = {z["meno"] for z in teraz}                     # kľúč z prerušeného pripojenia sa tu zahodí
        if len(platne - {popis["meno"]}) >= NAJVIAC:
            return 1, [f"Pripojených služieb je už {NAJVIAC}, viac ich dom neobslúži. Niektorú najprv odoberte."]
        kluce, kluc = {m: h for m, h in _kluce(s).items() if m in platne}, secrets.token_urlsafe(32)
        _uloz_kluce(s, {**kluce, popis["meno"]: kluc})
        kod, o = program(k, "dokonci", {**spojenie, "kod": kod_sluzby, "kluc": kluc})
        if kod:
            _uloz_kluce(s, kluce)
            return 1, [*o["vety"], "Nič sa nepripojilo."]
        zaznam = {"meno": popis["meno"], **spojenie, "popis": popis, "signaly": [c["meno"] for c in signaly]}
        _uloz_zoznam(s, [*(z for z in teraz if z["meno"] != popis["meno"]), zaznam])
    return 0, [f"Služba {nazov} je pripojená. V Home Assistante sa objaví do minúty.",
               f"Odoberiete ju príkazom bin/domov sluzba odober {popis['meno']}."]


def _kod(k, spojenie: dict, clovek) -> str | None:
    for _ in range(3):
        kod_sluzby = clovek.opytaj("Kód z obrazovky služby: ").strip()
        if not kod_sluzby:
            return None
        kod, v = program(k, "over", {**spojenie, "kod": kod_sluzby})
        if not kod:
            return kod_sluzby
        clovek.povedz("\n".join(v["vety"]))
    return None


def _stav(s) -> dict:
    try:
        x = json.loads(s.citaj(STAV))
        return x if isinstance(x, dict) else {}
    except (OSError, ChybaPrikazu, ValueError):
        return {}


def stav(k) -> tuple[int, list]:
    s = k.stroje.get("mozog")
    if not _pripravene(s):
        return 1, [NEPRIPRAVENE]
    sluzby, zive = zoznam(s), _stav(s).get("sluzby") or {}
    vety = []
    for z in sluzby:
        x, popis = zive.get(z["meno"]) or {}, z["popis"]
        ako = "je spojená" if x.get("spojena") else DOVODY.get(x.get("dovod"), "ešte sa neozvala")
        vety += [f"{popis['nazov']} ({z['meno']}) na {x.get('adresa') or z['adresa']}: {ako}.",
                 f"  Povelov {len(popis['povely'])}, o dome smie vedieť: {', '.join(z['signaly']) or 'nič'}. Odtlačok kľúča: {z['odtlacok']}"]
        if x.get("zmena"):
            vety.append("  Služba sa zmenila. Nové povely jej povolíte, keď ju pripojíte znova.")
    return 0, vety or ["Žiadna služba nie je pripojená. Pripojíte ju: bin/domov sluzba pridaj <adresa>."]


def odober(k, meno: str) -> tuple[int, list]:
    """Odobrať smie aj agent: dom tým len menej vie a menej posiela."""
    s = k.stroje.get("mozog")
    if not _pripravene(s):
        return 1, [NEPRIPRAVENE]
    with _sam():
        sluzby = zoznam(s)
        z = next((z for z in sluzby if z["meno"] == meno), None)
        if z is None:
            return 1, ["Taká služba pripojená nie je. Mená vypíše bin/domov sluzba stav."]
        _uloz_kluce(s, {m: h for m, h in _kluce(s).items() if m != meno})
        _uloz_zoznam(s, [x for x in sluzby if x["meno"] != meno])
    return 0, [f"Služba {z['popis']['nazov']} je odobratá, jej kľúč dom zabudol. Z Home Assistanta zmizne do minúty.",
               "Automatizácie, ktoré ju používali, upravte sami."]
