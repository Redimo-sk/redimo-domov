"""Git domu z pohľadu človeka: bin/domov git pripoj, stav, odpoj, posli, stiahni, ponukni a prijmi (docs/SIET.md, Git domu).

Prácu robí kardea_git.py na stroji mozog pod vlastným používateľom, každý príkaz oddelene a len s tým, čo naozaj potrebuje: cudzí
balík nevidí sieť, Git domu ani mená domácnosti. Prístup k hostiteľovi zadá človek, ide rovno do trezora a agent ho nikdy nevidí.
"""
from __future__ import annotations

import base64
import contextlib
import json
import re
import secrets
from pathlib import Path

from rd import navrhy as N
from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import SPUSTAC, nasad_mapu
from rd.stroj import ChybaPrikazu, Nasucho

PROGRAM = f"{N.KAM}/kardea_git.py"
POUZIVATEL, KDE = "redimo-git", "/var/lib/redimo-git"
VYDANIE = "/opt/kardea/git"                                  # hlavná verzia z vydania, zapisuje ju len správca
BUNDLE, ZNACKA = f"{VYDANIE}/hlavna.bundle", f"{VYDANIE}/hlavna.zapis"
POLOZKA, V_PAMATI = "KARDEA_GIT_ZRKADLA", "/run/kardea/trezor/git_zrkadla"
PONUKY = "/var/lib/redimo-domov/ponuky"                      # na počítači domácnosti
STAV_SIETE = "/var/lib/redimo-siet/stav.json"
MAX_BALIK = 2 * 1024 * 1024
NEPRIPRAVENE = "Git domu ešte nie je pripravený. Spustite bin/domov sprav 16-git."
PRIPOJIT_SMIE = "Pripojiť hostiteľa smie len človek vo svojom termináli: bin/domov git pripoj {}"
POSLAT_SMIE = ("Samočinné posielanie nie je zapnuté pri žiadnom hostiteľovi, preto pošle zmeny len človek vo svojom termináli: "
               "bin/domov git posli")

# --- oddelený proces ------------------------------------------------------------------------------------------------------

_SPOLOCNE = (
    f"User={POUZIVATEL}", f"Group={POUZIVATEL}", "StateDirectory=redimo-git", "StateDirectoryMode=0700", "RuntimeDirectoryMode=0700",
    "NoNewPrivileges=yes", "CapabilityBoundingSet=", "ProtectSystem=strict", "ProtectHome=yes", "ProtectProc=invisible",
    "ProtectKernelTunables=yes", "ProtectKernelModules=yes", "ProtectControlGroups=yes", "RestrictNamespaces=yes",
    "RestrictSUIDSGID=yes", "LockPersonality=yes", "PrivateTmp=yes", "PrivateDevices=yes", "MemorySwapMax=0", "TasksMax=32",
    "UMask=0077", "LimitCORE=0")
_NEVIDI = ("-/etc/kardea-trezor -/run/kardea -/run/mysqld -/run/dbus -/var/lib/kardea -/var/lib/mysql -/var/lib/redimo-siet "
           "-/var/lib/redimo-navrhy -/opt/redimo-siet")
_BEZ_SIETE = ("PrivateNetwork=yes", "RestrictAddressFamilies=")         # prázdny zoznam nepovolí nijaké spojenie
_SIET = ("RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK",)
NA_SIETI = {"server", "skus", "posli", "stiahni"}
S_PRISTUPOM = {"posli", "stiahni"}
S_PROFILOM = {"ponukni", "skontroluj"}                       # kontrola na mená domácnosti
S_BALIKOM = {"prijmi", "skontroluj"}


def _vlastnosti(prikaz: str, pristup: bool) -> list:
    """Čo smie proces s jedným príkazom. Na sieť ide len ten, čo hovorí s hostiteľom, profil číta len ponuka."""
    v = [*_SPOLOCNE, f"RuntimeDirectory=redimo-git-{secrets.token_hex(6)}", *(_SIET if prikaz in NA_SIETI else _BEZ_SIETE)]
    nevidi = _NEVIDI if prikaz in S_PROFILOM else f"{_NEVIDI} -/etc/kardea"
    if prikaz in S_BALIKOM:
        nevidi += f" -/opt/kardea/doplnky -{KDE}/domov.git -{KDE}/zrkadla.git -{KDE}/stav.json"
    v += [*(["SupplementaryGroups=kardea"] if prikaz in S_PROFILOM else []), f"InaccessiblePaths={nevidi}"]
    if pristup:
        v += [f"LoadCredential=git_zrkadla:{V_PAMATI}"]
    return v + (["MemoryMax=1G", "RuntimeMaxSec=180"] if prikaz in S_BALIKOM else ["MemoryMax=1536M", "RuntimeMaxSec=3000"])


def _je(s, *prikaz) -> bool:
    return s.spusti(list(prikaz), over=False, cita=True).kod == 0


def program(k, prikaz: str, vstup: dict | None = None) -> tuple[int, dict]:
    """(kód, odpoveď programu); vety pre človeka sú v poli `vety`."""
    s = k.stroje.get("mozog")
    if s is None or not _je(s, "test", "-f", PROGRAM) or not _je(s, "id", POUZIVATEL):
        return 1, {"vety": [NEPRIPRAVENE]}
    vlastnosti = _vlastnosti(prikaz, prikaz in S_PRISTUPOM and _je(s, "test", "-e", V_PAMATI))
    out = s.spusti(["systemd-run", "--quiet", "--pipe", "--wait", "--collect", "--service-type=exec",
                    *(f"--property={v}" for v in vlastnosti), "/usr/bin/python3", "-I", PROGRAM, prikaz],
                   vstup=json.dumps(vstup or {}, ensure_ascii=False), cas=3100, over=False)
    try:
        v = json.loads(out.text)
        return (out.kod, v) if isinstance(v, dict) else (1, {"vety": [NEPRIPRAVENE]})
    except ValueError:
        return out.kod or 1, {"vety": ["Git domu na stroji mozog neodpovedal, možno mu došla pamäť alebo čas. Skúste to znova a "
                                       "potom spustite bin/domov sprav 16-git."]}


# --- zosúladenie s domom --------------------------------------------------------------------------------------------------


def vydanie_doma() -> tuple:
    """(súbor, zápis) hlavnej verzie, ktorá patrí k zapnutému vydaniu. (None, "") vo vývojovej verzii bez nej."""
    try:
        verzia = (REPO / "VERZIA").read_text(encoding="utf-8").strip()
        cesta = REPO.parent / f".hlavna-{verzia}.bundle"
        with cesta.open("rb") as f:
            m = re.match(rb"# v2 git bundle\n([0-9a-f]{40}) refs/heads/main\n\n", f.read(200))
        return (cesta, m[1].decode("ascii")) if m else (None, "")
    except OSError:
        return None, ""


def prenes_vydanie(s) -> None:
    """Hlavná verzia na stroj mozog, po aktualizácii aj po návrate. Značka sa píše posledná, prerušený prenos sa zopakuje."""
    cesta, zapis = vydanie_doma()
    if cesta is None:
        return
    try:
        if s.citaj(ZNACKA).decode("ascii", "replace").strip() == zapis and _je(s, "test", "-f", BUNDLE):
            return
    except (OSError, ChybaPrikazu):
        pass
    s.spusti(["rm", "-f", ZNACKA])
    s.zapis(BUNDLE, cesta.read_bytes(), prava=0o644)
    s.zapis(ZNACKA, zapis + "\n", prava=0o644)


def od_hostitelov(k) -> list:
    """Návrhy, ktoré prišli od hostiteľa, a ako o nich človek rozhodol."""
    kod, v = N.program(k, "zoznam")
    return [{"cislo": n["cislo"], "stav": n["stav"], "zapis": n["hostitel"]["zapis"], "vetva": n["hostitel"]["vetva"]}
            for n in v.get("navrhy", []) if n.get("hostitel")] if kod == 0 else []


def zosulad(k) -> tuple[int, dict]:
    """Git domu podľa toho, čo v dome práve platí. Dá sa zopakovať kedykoľvek."""
    s = k.stroje.get("mozog")
    if s is None or not _je(s, "test", "-f", PROGRAM):
        return 1, {"vety": [NEPRIPRAVENE]}
    kod, v = N.program(k, "zaloz")                           # čo človek v doplnkoch zmenil sám, dostane zápis
    if kod and not isinstance(s, Nasucho):
        return kod, v
    prenes_vydanie(s)
    kod, v = program(k, "zosulad", {"navrhy": od_hostitelov(k)})
    if v.get("dovod") in ("git", "hlavna"):                  # možno je poškodený prenesený súbor, nabudúce sa prenesie znova
        s.spusti(["rm", "-f", ZNACKA])
    return kod, v


def po_rozhodnuti(k, cislo: int) -> None:
    """Po schválení alebo návrate zmeny od hostiteľa. Dom už beží správne, preto chyba tu nič nezastaví, dobehne sa to neskôr."""
    try:
        if any(n["cislo"] == cislo for n in od_hostitelov(k)):
            kod, v = zosulad(k)
            if kod:
                k.zapis("Git domu sa zosúladí neskôr: " + " ".join(v["vety"]))
    except (ChybaPrikazu, OSError) as e:
        k.zapis(f"Git domu sa zosúladí neskôr: {e}")


# --- pripojenie hostiteľa ---------------------------------------------------------------------------------------------------


def text_pripojenia(a: dict) -> str:
    """Čo si človek prečíta skôr, než niečo odíde z domu."""
    return f"""Kópia Gitu domu na {a['host']}

Načo to je
- Máte kópiu mimo domu a môžete na nej pracovať so svojím agentom alebo s priateľmi. Povinné to nie je, dom funguje rovnako aj bez nej.

Čo tam odíde
- Vetva hlavna: program Redimo Domov z vydania, je verejný a u všetkých rovnaký.
- Vetva domov: doplnky, ktoré máte v dome. Bývajú v nich názvy vašich izieb a zariadení, mená, ktoré ste
  do nich napísali, zvyky domácnosti a časy zmien.
- Heslá, kľúče, adresy v domácej sieti ani profil domácnosti neodídu. Keď ich program v doplnku nájde, ten ostane doma.

Kto to uvidí
- Firma alebo človek, ktorý server {a['host']} prevádzkuje, a každý, komu k skladu dáte prístup. Vo verejnom sklade každý na svete.
- Preto si tam založte súkromný (private) a prázdny sklad.
- Keď tam niečo zapíšete sami, bude pri tom vaše meno a e-mail. Po schválení odíde ten zápis aj na ostatných pripojených hostiteľov.

Čo príde späť, je len návrh. V dome sa nič nezmení, kým ho neschválite."""


def _pristupy(s) -> dict:
    if not _je(s, "test", "-e", V_PAMATI):
        return {}
    try:
        return dict(json.loads(s.citaj(V_PAMATI)))
    except (OSError, ChybaPrikazu, ValueError, TypeError):
        raise ChybaPrikazu("Prístupy k hostiteľom sa z trezora nedajú prečítať. Spustite bin/domov over 03-trezor.") from None


def _uloz_pristupy(s, pristupy: dict) -> None:
    """Hodnota ide do trezora vstupom príkazu, nikdy argumentom."""
    nasad_mapu(s)
    if pristupy:
        s.spusti([SPUSTAC, "vloz", POLOZKA], vstup=json.dumps(pristupy, sort_keys=True))
    else:
        s.spusti([SPUSTAC, "odober", POLOZKA], over=False)   # druhý raz už nie je čo odobrať
    s.spusti([SPUSTAC, "napln"])


def _novy_pristup(k, a: dict, clovek) -> tuple:
    """(prístup, riadky servera, "") po skúške u hostiteľa, alebo (None, "", prečo nie)."""
    server = ""
    if a["druh"] == "ssh":
        kod, v = program(k, "server", {"adresa": a["text"]})
        if kod:
            return None, "", v["vety"][0]
        # Uloží sa len kľúč, ktorý človek porovnal. K pravým by niekto na ceste mohol pridať svoj a dom by mu potom veril.
        druh, odtlacok, server = v["kluce"][0]
        if not clovek.potvrd(f"Server {a['host']} sa preukázal týmto odtlačkom:\n  {druh}  {odtlacok}\nPorovnajte ho s tým, ktorý "
                             "hostiteľ zverejňuje na svojej stránke.", "Je rovnaký? Napíšte áno: "):
            return None, "", "Odtlačok ste nepotvrdili, nič sa nepripojilo."
        kod, v = program(k, "novy-kluc")
        if kod:
            return None, "", v["vety"][0]
        tajne = v["sukromny"]
        clovek.povedz(f"Tento kľúč pridajte u hostiteľa len k tomuto skladu, ako kľúč na nasadenie (deploy key) s právom zapisovať:\n\n"
                      f"{v['verejny']}\n")
    else:
        clovek.povedz("Vytvorte u hostiteľa token len pre tento sklad, s právom čítať a zapisovať jeho obsah, a s dátumom, dokedy platí.")
    for _ in range(3):
        if a["druh"] == "ssh":
            clovek.opytaj("Keď je kľúč u hostiteľa, stlačte Enter: ")
        else:
            tajne = clovek.tajne("Token, pri písaní sa nezobrazuje: ").strip()
            if not tajne:
                return None, "", "Bez tokenu sa nič nepripojilo."
        kod, v = program(k, "skus", {"meno": a["meno"], "adresa": a["text"], "server": server, "tajne": tajne})
        if not kod:
            return tajne, server, ""
        clovek.povedz("\n".join(v["vety"]))
        if v.get("dovod") not in ("pristup", "nie_je"):
            break
    return None, "", "Nič sa nepripojilo. Keď to opravíte, spustite príkaz znova."


def pripoj(k, adresa: str, clovek, *, zamok=contextlib.nullcontext) -> tuple[int, list]:
    """`clovek` je terminál človeka: povedz, potvrd, opytaj a tajne. Kým hostiteľ prístup neprijme, nič sa neuloží."""
    with zamok():
        kod, v = zosulad(k)
        if kod:
            return 1, v["vety"]
        kod, a = program(k, "adresa", {"adresa": adresa})
        if kod:
            return 1, a["vety"]
    novy = not a["pripojene"] or clovek.potvrd(f"Tento sklad je už pripojený ako {a['meno']}.", "Zadať k nemu nový prístup? Napíšte áno: ")
    if not a["pripojene"] and not clovek.potvrd(text_pripojenia(a), "Pripojiť? Napíšte áno: "):
        return 1, ["Nič sa nezmenilo, z domu nič neodišlo."]
    zaznam = {"meno": a["meno"], "adresa": a["text"], "server": "", "samo": False}
    if novy:
        tajne, zaznam["server"], preco = _novy_pristup(k, a, clovek)
        if preco:
            return 1, [preco]
    zaznam["samo"] = clovek.potvrd("Dom môže každú zmenu doplnkov poslať sám, do štvrťhodiny. Inak pošle len vtedy, keď spustíte bin/domov "
                                   "git posli.", "Posielať samo? Napíšte áno: ")
    with zamok():
        if program(k, "adresa", {"adresa": adresa}) != (0, a):
            return 3, ["Pripojenie sa medzitým zmenilo. Skontrolujte bin/domov git stav a príkaz zopakujte."]
        if novy:
            s = k.stroje["mozog"]
            _uloz_pristupy(s, {**_pristupy(s), a["meno"]: tajne})
        kod, v = program(k, "pridaj", zaznam)
        if kod:
            return 1, v["vety"]
        kod, v = program(k, "posli", {"meno": a["meno"]})
        return kod, [f"Hostiteľ {a['host']} je pripojený ako {a['meno']}, zmeny sa posielajú {'samy' if zaznam['samo'] else 'na váš pokyn'}.",
                     *v["vety"], f"Odpojíte ho príkazom bin/domov git odpoj {a['meno']}."]


def odpoj(k, meno: str | None) -> tuple[int, list]:
    """Odpojiť smie aj agent, z domu tým nič neodíde."""
    if meno is None:
        kod, v = program(k, "stav")
        if kod:
            return 1, v["vety"]
        mena = [z["meno"] for z in v["zrkadla"]]
        if len(mena) != 1:
            return (2, [f"Povedzte ktorý: bin/domov git odpoj {' | '.join(mena)}"]) if mena else (0, ["Žiadny hostiteľ nie je pripojený."])
        meno = mena[0]
    kod, v = program(k, "odpoj", {"meno": meno})
    if kod:
        return 1, v["vety"]
    s = k.stroje["mozog"]
    pristupy = _pristupy(s)
    if pristupy.pop(v["meno"], None) is not None:
        _uloz_pristupy(s, pristupy)
    return 0, [f"Hostiteľ {v['meno']} je odpojený, dom mu už nič nepošle a jeho kľúč zabudol.",
               f"Čo už odišlo, ostáva na {v['adresa']}. Sklad aj kľúč či token tam zmažte sami."]


# --- von a späť -----------------------------------------------------------------------------------------------------------


def stav(k) -> tuple[int, list]:
    kod, v = program(k, "stav")
    if kod:
        return 1, v["vety"]
    vety = ["Git domu je na stroji mozog a funguje aj bez internetu." + ("" if v["hlavna"] else
            " Hlavná verzia doň príde s najbližšou aktualizáciou."),
            f"Doplnky vo vetve domov: {', '.join(v['doplnky']) or 'zatiaľ žiadne'}."]
    for z in v["zrkadla"]:
        ako = "posiela sa samo" if z["samo"] else "posiela sa na pokyn"
        vety.append(f"Hostiteľ {z['meno']} ({z['adresa']}), {ako}: " + (
            chyba_slovom(z["chyba"]) if z["chyba"] else "má všetko, čo dom." if z["aktualne"] else "ešte nemá posledné zmeny."))
    return 0, vety + ([] if v["zrkadla"] else ["Kópia u hostiteľa nie je pripojená a netreba ju. Pridáte ju: bin/domov git pripoj "
                                               "<adresa>."]) + v["vety"]


SLOVOM = {"neozyva_sa": "neozýva sa, skúsi sa to znova samo.", "pristup": "odmieta prístup. Zadajte nový: bin/domov git pripoj <adresa>.",
          "rozislo": "má vo vetve domov zmenu, ktorú dom nemá. Stiahnite ju: bin/domov git stiahni.",
          "tajomstvo": "nič nedostal, lebo v zmenách je tajomstvo. Podrobnosti povie bin/domov git posli.",
          "server": "preukázal sa iným kľúčom, než ste potvrdili. Overte si to u neho a pripojte ho znova.",
          "nie_je": "sklad už nemá alebo k nemu kľúč nemá prístup.", "odmietol": "nedovolil zmeniť vetvu, možno ju má zamknutú."}


def chyba_slovom(dovod: str) -> str:
    return SLOVOM.get(dovod, "posledné posielanie sa nepodarilo. Podrobnosti povie bin/domov git posli.")


def posli(k, meno: str | None, clovek) -> tuple[int, list]:
    kod, v = zosulad(k)
    if kod:
        return 1, v["vety"]
    if clovek is None and v["zrkadla"] and not any(z["samo"] and meno in (None, z["meno"]) for z in v["zrkadla"]):
        return 3, [POSLAT_SMIE]
    kod, v = program(k, "posli", {"meno": meno, "len_samo": clovek is None})
    return kod, v["vety"]


def stiahni(k, vetva: str | None, meno: str | None, clovek, *, zamok=contextlib.nullcontext) -> tuple[int, list]:
    """Z hostiteľa len návrhy. O každom rozhodne človek príkazom schval, rovnako ako o návrhu agenta."""
    with zamok():
        kod, v = zosulad(k)
        if kod:
            return 1, v["vety"]
        zamietnute = [n["zapis"] for n in od_hostitelov(k) if n["stav"] == "zamietnuty"]
        kod, v = program(k, "stiahni", {"vetva": vetva, "meno": meno, "zamietnute": zamietnute})
        vety = v["vety"]
        for n in v.get("navrhy", []):
            zle, odpoved = N.program(k, "od-hostitela", vstup=json.dumps(n, ensure_ascii=False))
            kod = kod or zle
            vety = vety + odpoved["vety"]
    for p in v.get("ponechaj", []):
        zle, dalsie = _ponechaj(k, p, clovek, zamok=zamok)
        kod, vety = kod or zle, vety + dalsie
    return kod, vety


def _ponechaj(k, p: dict, clovek, *, zamok=contextlib.nullcontext) -> tuple[int, list]:
    if p["vetva"] != "domov":
        return 1, [p["dovod"], "Návrh z toho nebude. Nech autor svoju vetvu spojí s vetvou domov a skúste to znova."]
    otazka = "Má platiť stav domu? Zmena ostane len v histórii. Napíšte áno: "
    if clovek is None or not clovek.potvrd(p["dovod"], otazka):
        return (3 if clovek is None else 1), [p["dovod"], "Nič sa nezmenilo. Buď zmenu u hostiteľa opravte, alebo nech človek vo svojom "
                                                          "termináli spustí bin/domov git stiahni a potvrdí, že platí stav domu."]
    with zamok():
        kod, v = program(k, "ponechaj", {x: p[x] for x in ("zrkadlo", "vetva", "zapis")})
    return kod, v["vety"]


# --- ponuka ako súbor -------------------------------------------------------------------------------------------------------


def _uzol(s) -> str:
    try:
        return json.loads(s.citaj(STAV_SIETE)).get("kto_som") or ""
    except (OSError, ChybaPrikazu, ValueError, AttributeError):
        return ""


def ponukni(k, co: list, opis: str | None, clovek, *, zamok=contextlib.nullcontext) -> tuple[int, list]:
    """Balík pre ostatné domácnosti ako súbor na tomto počítači. Nikam sa neposiela."""
    if co and not opis:
        if clovek is None:
            return 2, ["Povedzte jednou vetou, čo zmena robí: bin/domov git ponukni <doplnok> --opis \"…\""]
        opis = clovek.opytaj("Čo zmena robí a prečo, bez mien a adries: ").strip()
    with zamok():
        kod, v = zosulad(k)
        if kod:
            return 1, v["vety"]
        kod, v = program(k, "ponukni", {"doplnky": [c for c in co if c != "program"], "program": "program" in co, "opis": opis or "",
                                        "uzol": _uzol(k.stroje["mozog"])})
        if kod:
            return 1, v["vety"]
        if "mozne" in v:
            mozne = [*v["mozne"]["doplnky"], *(["program"] if v["mozne"]["program"] else [])]
            return 0, [f"Ponúknuť sa dá: {', '.join(mozne)}. Vyberte si, napríklad bin/domov git ponukni {mozne[0]}." if mozne else
                       "Zatiaľ nie je čo ponúknuť, dom nemá vlastný doplnok ani zmenu programu."]
        h, cesta = k.stroje["hostitel"], f"{PONUKY}/ponuka-{v['sha256'][:12]}.bundle"
        h.spusti(["install", "-d", "-m", "700", PONUKY])
        h.zapis(cesta, base64.b64decode(v["balik"]))
        return 0, [f"Ponuka je pripravená v súbore {cesta}.", f"Odtlačok: {v['sha256']}",
                   "Je v nej len toto:", *(f"  {c}" for _, c in v["subory"]),
                   "Nie je v nej vaše meno, e-mail, presný čas ani história. Nikam sa neposlala, dajte ju, komu chcete."]


def prijmi(k, balik: bytes) -> tuple[int, list]:
    """Cudzia ponuka ako súbor. Skontroluje sa a odloží, v dome sa nič nespustí ani nezmení."""
    if len(balik) > MAX_BALIK:
        return 1, ["Balík ponuky má viac než 2 MiB, taký sa neprijíma."]
    kod, v = program(k, "prijmi", {"balik": base64.b64encode(balik).decode("ascii")})
    if kod:
        return 1, v["vety"]
    slovom = {"A": "pribudne", "M": "zmení sa", "D": "zmizne"}
    vety = [f"Ponuka je skontrolovaná a odložená. Uvádza sa pod ňou {v['uzol']}, kto ju naozaj poslal, však nepotvrdzuje podpis.",
            f"Odtlačok: {v['sha256']}", f"Autor píše: {v['opis']}", "Čo by sa zmenilo:", *(f"  {slovom[d]} {c}" for d, c in v["subory"])]
    if v["pozor"]:
        vety += ["Na toto si dajte pozor:", *(f"  {p}" for p in v["pozor"])]
        vety += [f"  … a ďalších {v['pozor_spolu'] - len(v['pozor'])}."] if v["pozor_spolu"] > len(v["pozor"]) else []
    return 0, [*vety, "V dome sa nič nespustilo ani nezmenilo."]


def nacitaj_balik(cesta: str) -> bytes:
    """Najviac o bajt viac, než je dovolené, aby veľký súbor nezaplnil pamäť."""
    if not Path(cesta).is_file():
        raise OSError(f"Súbor {cesta} tu nie je.")
    with open(cesta, "rb") as f:
        return f.read(MAX_BALIK + 1)
