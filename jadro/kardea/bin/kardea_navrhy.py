#!/usr/bin/env python3
"""Návrhy agenta domácnosti a zmeny z Gitu u hostiteľa na stroji mozog: posúdenie, schválenie človekom a návrat.

Agent pracuje na stroji agenti a k domu sa nedostane. Zmenu odovzdá cez kardea_odovzdavka.py, tu sa posúdi a čaká. Z návrhu
sa nikdy nič nespustí: súbory sa čítajú a šablóny vyplní oddelený proces bez siete a bez práv. Rozhoduje človek príkazmi
bin/domov navrhy, ukaz, schval, zamietni a vrat.

  kardea_navrhy.py zaloz                      Git domácnosti v /opt/kardea/doplnky a miesto na návrhy
  kardea_navrhy.py zoznam | ukaz <číslo>      nič nemení
  kardea_navrhy.py pripoj <číslo> <odtlačok>  po súhlase: zlúči návrh do Gitu domácnosti a zmení profil; nasadí ho krok 09
  kardea_navrhy.py potvrd <číslo>             nasadenie prešlo
  kardea_navrhy.py zamietni | vrat <číslo>    dôvod ide na vstup; vrat obnoví súbory aj profil spred návrhu
  kardea_navrhy.py od-hostitela               na vstupe zmena z vetvy u hostiteľa (kardea_git.py); čaká na človeka ako každý návrh
  kardea_navrhy.py sluzba                     jedna otázka od kardea_odovzdavka.py cez zásuvku, spúšťa ju systemd

Výstup je JSON, vety pre človeka sú v poli "vety". Kód 0 = v poriadku, 1 = nedá sa, 2 = chybné použitie.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import difflib
import functools
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

_TU = Path(__file__).resolve()
sys.path.insert(0, str(_TU.parent))
# Na stroji mozog leží `siet` vedľa programu, v repozitári v jadre.
sys.path.append(str(next((p for p in (_TU.parent, _TU.parents[2]) if (p / "siet").is_dir()), _TU.parent)))
import kardea_balik
import kardea_domacnost
import kardea_doplnok
import kardea_moduly as km
import kardea_vetva
from kardea_doplnok import TEXT_ZNACKY, ZNACKA
from kardea_ha_poistky import Dom, nacitaj_udaje
from kardea_ha_priprava import ETC, Ha
from siet import git_domu as gd
from siet.ponuka import git, riadok
from siet.zapis import ChybaSiete

KDE = Path("/var/lib/redimo-navrhy")
PROFIL_SUBOR = "profil.json"                 # návrh zmeny profilu, v Gite domácnosti po schválení neostáva
NAJVIAC_CAKA = 20
NAJVIAC_NAHRADENYCH = 20                     # toľko posledných ostane v zozname, obsah sa im zmaže hneď
NAJVIAC_VSTUP = 24 * 1024 * 1024             # 16 MiB súborov zapísaných v base64
NAJVIAC_RIZIK = 40
POCET = "input_number.redimo_domov_agenti_navrhy"      # z neho modul agenti odpovie, či niečo čaká
# Čo posiela údaje von, mení práva agenta, stráži dom alebo ovláda ohrev, vodu a kamery.
MODULY_CLOVEKA = ("kanal", "siet", "agenti", "dohlad", "kurenie", "zavlaha", "kamery")
# Kto potvrdzuje odomknutie, komu dom píše, čí kalendár číta nahlas, čo je kotol, uzáver, ventil a kamera, podľa čoho dom pozná
# otvorené dvere a o čom má mlčať.
ROLY_CLOVEKA = ("potvrdenie.", "oznamenia.", "kalendar.", "kurenie.", "voda.", "zavlaha.", "kamery.", "dvere.", "odchod.",
                "dom.nehlasit")
STAVY = {"caka": "čaká na človeka", "nahradeny": "nahradil ho novší", "zamietnuty": "zamietnutý",
         "nasadzuje": "nasadenie sa nedokončilo", "schvaleny": "schválený a nasadený",
         "neuspesny": "nasadenie neprešlo, vrátil sa sám", "vrateny": "vrátený"}


class ChybaNavrhu(Exception):
    """Návrh sa nedá použiť. `vety` povedia, čo opraviť; hodnota osobného údaja ani tajomstva v nich nikdy nie je."""

    def __init__(self, *vety: str):
        self.vety = list(vety)
        super().__init__(" ".join(vety))


# --- texty -----------------------------------------------------------------------------------------

def cisty(text, najviac: int = 300) -> str:
    return kardea_balik._cisty(str(text), najviac)


def _riadok_rozdielu(text: str) -> str:
    """Riadok pre terminál človeka. Riadiaci znak by v ňom vedel prepísať to, čo človek schvaľuje."""
    return "".join(z if z == "\t" or unicodedata.category(z)[0] != "C" else "\ufffd" for z in text)


_kontrola = functools.lru_cache(maxsize=None)(kardea_balik._kontrola)


def udaje(cesta: str, obsah: bytes) -> list:
    """Druhy osobných údajov a tajomstiev v súbore, slovami. Mená izieb a zariadení domu v návrhu byť smú."""
    return [f"{kardea_balik.DRUHY.get(n.druh, n.druh)}{f' (riadok {n.riadok})' if n.riadok else ''}"
            for n in _kontrola().kontroluj_obsah(cesta, obsah, [], ()) if n.druh != "interny_odkaz"]      # to je pravidlo Redima


# --- Git domácnosti --------------------------------------------------------------------------------

def strom(sklad, zapis: str) -> dict:
    """Cesta -> objekt Gitu."""
    von = {}
    for polozka in git(sklad, "ls-tree", "-r", "-z", zapis).split(b"\0"):
        if polozka:
            hlavicka, _, cesta = polozka.partition(b"\t")
            von[cesta.decode("utf-8", "replace")] = hlavicka.split()[2].decode("ascii")
    return von


def zapis_rucne(sklad, teraz: int) -> None:
    """Čo človek zmenil v priečinku sám, dostane vlastný zápis, aby sa schválením návrhu nestratilo."""
    # Bez zámku len číta. Inak by prepísal svoj index, aj keď sa nič nezmenilo.
    if gd.hlava(sklad, gd.DOMOV) and not git(sklad, "status", "--porcelain", "-z", prostredie={"GIT_OPTIONAL_LOCKS": "0"}):
        return
    git(sklad, "add", "-A")
    git(sklad, "commit", "-q", "--allow-empty", "-m", "Stav doplnkov domácnosti", prostredie=gd._podpis_domu(teraz))


def zaloz_git(sklad, teraz: int) -> None:
    """Priečinok doplnkov je Git domácnosti s vetvou domov. Čo v ňom už je, ostane; iná vetva človeka sa nemení."""
    sklad = Path(sklad)
    sklad.mkdir(parents=True, exist_ok=True)
    if not (sklad / ".git").is_dir():
        git(sklad, "init", "-q", "--template=", "-b", gd.DOMOV)
    vynechaj = sklad / ".git" / "info" / "exclude"
    if not vynechaj.exists():
        vynechaj.parent.mkdir(exist_ok=True)
        vynechaj.write_text("__pycache__/\n*.pyc\n.pytest_cache/\n", encoding="utf-8")
    if not gd.hlava(sklad, gd.DOMOV):
        if stara := git(sklad, "rev-parse", "-q", "--verify", "HEAD^{commit}", over=False).stdout.decode().strip():
            gd._posun(sklad, gd.DOMOV, stara, None)
        git(sklad, "symbolic-ref", "HEAD", f"refs/heads/{gd.DOMOV}")
    zapis_rucne(sklad, teraz)


def _zapis_subory(sklad, subory: dict, sprava: str, teraz: int) -> str:
    """Nový zápis nad vetvou domov a zhodný priečinok. Meno, e-mail ani čas z agentovho Gitu sa doň nedostanú."""
    hlava = gd.hlava(sklad, gd.DOMOV)
    with tempfile.TemporaryDirectory() as d:
        kde = {"GIT_INDEX_FILE": str(Path(d) / "index")}
        git(sklad, "read-tree", hlava, prostredie=kde)
        for cesta, data in subory.items():
            if data is None:
                git(sklad, "update-index", "--force-remove", "--", cesta, prostredie=kde)
            else:
                objekt = riadok(sklad, "hash-object", "-w", "--stdin", vstup=data)
                git(sklad, "update-index", "--add", "--cacheinfo", f"100644,{objekt},{cesta}", prostredie=kde)
        novy_strom = riadok(sklad, "write-tree", prostredie=kde)
    novy = riadok(sklad, "commit-tree", novy_strom, "-p", hlava, vstup=(sprava + "\n").encode("utf-8"),
                  prostredie=gd._podpis_domu(teraz))
    gd._posun(sklad, gd.DOMOV, novy, hlava)
    git(sklad, "reset", "-q", "--hard", novy)
    return novy


# --- tvar návrhu -----------------------------------------------------------------------------------

def nacitaj_navrh(data) -> dict:
    """{"zaklad", "sprava", "subory": {cesta: bajty alebo None}}. Prišlo to od agenta, preto sa neverí ničomu."""
    try:
        subory = {c: None if o is None else base64.b64decode(o, validate=True) for c, o in data["subory"].items()}
        navrh = {"zaklad": data["zaklad"], "sprava": data["sprava"], "subory": dict(sorted(subory.items()))}
        if not re.fullmatch(r"[0-9a-f]{40}", navrh["zaklad"]) or not isinstance(navrh["sprava"], str) or set(data) != set(navrh):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError, binascii.Error):
        raise ChybaNavrhu("Návrh nemá správny tvar. Odovzdajte ho príkazom domov-agent odovzdaj.") from None
    return navrh


def ako_json(navrh: dict) -> dict:
    subory = {c: None if o is None else base64.b64encode(o).decode("ascii") for c, o in navrh["subory"].items()}
    return {**navrh, "subory": subory}


def odtlacok(navrh: dict) -> str:
    return hashlib.sha256(json.dumps(ako_json(navrh), sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _dobra_cast(cast: str) -> bool:
    return bool(kardea_balik.RE_CAST_CESTY.fullmatch(cast)) and cast not in (".", "..") and not cast.lower().startswith(".git")


def over_cesty(cesty) -> None:
    """Návrh smie meniť len priečinky doplnkov a profil.json."""
    for cesta in cesty:
        casti = cesta.split("/")
        if cesta == PROFIL_SUBOR:
            continue
        if len(casti) < 2 or not kardea_balik.RE_MENO.fullmatch(casti[0]) or not all(map(_dobra_cast, casti)):
            raise ChybaNavrhu(f"{cisty(cesta)} návrh meniť nesmie. Povolené sú len súbory doplnkov, teda <meno doplnku>/…, "
                              f"a {PROFIL_SUBOR}. Meno doplnku má 2 až 24 znakov a-z, 0-9 a _.")
        if len(cesta) > kardea_balik.NAJVIAC_CESTA:
            raise ChybaNavrhu(f"{cisty(cesta)} má pridlhú cestu, povolených je {kardea_balik.NAJVIAC_CESTA} znakov.")


def nacitaj_hostitela(data) -> dict:
    """Odkiaľ zmena z Gitu prišla: {"zrkadlo", "vetva", "zapis", "program": [[A, M alebo D; cesta]], "rozdiel": text}. `program` sú
    súbory mimo doplnkov, v dome sa z nich nič nespustí."""
    tvar = {"zrkadlo": gd.VETVA.pattern, "vetva": gd.VETVA.pattern, "zapis": r"[0-9a-f]{40}"}
    try:
        if (set(data) == {*tvar, "program", "rozdiel"} and all(re.fullmatch(v, data[p]) for p, v in tvar.items())
                and isinstance(data["rozdiel"], str) and all(d in ("A", "M", "D") and isinstance(c, str) for d, c in data["program"])):
            return data
    except (TypeError, ValueError):
        pass
    raise ChybaNavrhu("Zmena od hostiteľa nemá správny tvar. Zopakujte bin/domov git stiahni.")


def _over_obsah(navrh: dict) -> None:
    subory = navrh["subory"]
    if not subory:
        raise ChybaNavrhu("Návrh nič nemení.")
    if len(subory) > kardea_balik.NAJVIAC_SUBOROV or sum(len(o or b"") for o in subory.values()) > kardea_balik.NAJVIAC_ROZBALENE:
        raise ChybaNavrhu("Návrh je priveľký: smie zmeniť najviac 200 súborov a 16 MiB. Rozdeľte ho.")
    over_cesty(subory)
    if not navrh["sprava"].strip() or len(navrh["sprava"]) > 2000:
        raise ChybaNavrhu("Napíšte, čo sa zmení a prečo, najviac 2 000 znakov.")
    nalezy = [(c, n) for c, o in (("opis zmeny", navrh["sprava"].encode("utf-8")), *subory.items()) if o for n in udaje(c, o)]
    if nalezy:
        raise ChybaNavrhu("V návrhu je osobný údaj alebo tajomstvo, preto sa neprijal:",
                          *(f"  {cisty(c)}: {n}" for c, n in nalezy[:20]),
                          "Odstráňte ich. Heslá a kľúče patria len do trezora, zadáva ich človek.")


# --- zmena profilu ---------------------------------------------------------------------------------

def nacitaj_zmenu_profilu(data: bytes | None) -> dict:
    """{"moduly": {id: áno/nie}, "roly": {rola: entita, zoznam alebo null}, "udaje": {id: objekt}}; všetky tri sú nepovinné."""
    zmena = {"moduly": {}, "roly": {}, "udaje": {}}
    if data is None:
        return zmena
    try:
        dane = json.loads(data.decode("utf-8"), object_pairs_hook=kardea_domacnost._bez_opakovania)
        if not isinstance(dane, dict) or set(dane) - set(zmena) or not all(isinstance(c, dict) for c in dane.values()):
            raise ValueError
    except (ValueError, RecursionError):
        raise ChybaNavrhu(f"{PROFIL_SUBOR} má byť JSON s poľami moduly, roly a udaje, každé je objekt.") from None
    zmena.update(dane)
    for id_, zapnut in zmena["moduly"].items():
        if not kardea_domacnost.je_modul(id_) or not isinstance(zapnut, bool):
            raise ChybaNavrhu(f"{PROFIL_SUBOR}: modul {cisty(id_)} nepoznám alebo nemá hodnotu true či false.")
        if id_ in MODULY_CLOVEKA:
            raise ChybaNavrhu(f"{PROFIL_SUBOR}: modul {id_} zapína a vypína len človek.")
    for rola in zmena["roly"]:
        if rola.startswith(ROLY_CLOVEKA):
            raise ChybaNavrhu(f"{PROFIL_SUBOR}: rolu {cisty(rola)} mení len človek, rozhoduje o bezpečnosti domu.")
    if zle := [i for i, o in zmena["udaje"].items() if not kardea_domacnost.je_modul(i) or not isinstance(o, dict)]:
        raise ChybaNavrhu(f"{PROFIL_SUBOR}: údaje {cisty(zle[0])} nepatria známemu modulu alebo nie sú objekt.")
    return zmena


def _nacitaj_json(cesta: Path):
    return json.loads(cesta.read_text(encoding="utf-8")) if cesta.is_file() else None


def _text(dane) -> str:
    return json.dumps(dane, ensure_ascii=False, indent=2) + "\n"


def _uprav(dane: dict, zmena: dict) -> dict:
    """Zmena s None pole odstráni."""
    return {k: v for k, v in {**dane, **zmena}.items() if v is not None}


def subory_profilu(cesta: Path, zmena: dict) -> tuple[dict, dict]:
    """(súbory profilu po zmene: meno -> text alebo None, čo platilo doteraz v rovnakom tvare ako zmena)."""
    subory, pred = {}, {"moduly": {}, "roly": {}, "udaje": {}}
    if zmena["moduly"]:
        dane = _nacitaj_json(cesta / "domacnost.json")
        pred["moduly"] = {k: dane["moduly"].get(k) for k in zmena["moduly"]}
        subory["domacnost.json"] = _text({**dane, "moduly": _uprav(dane["moduly"], zmena["moduly"])})
    if zmena["roly"]:
        dane = _nacitaj_json(cesta / "roly.json")
        pred["roly"] = {k: dane.get(k) for k in zmena["roly"]}
        subory["roly.json"] = _text(_uprav(dane, zmena["roly"]))
    for id_, dane in zmena["udaje"].items():
        pred["udaje"][id_] = _nacitaj_json(cesta / "moduly" / f"{id_}.json")
        subory[f"moduly/{id_}.json"] = None if dane is None else _text(dane)
    return subory, pred


def _profil_po(profil, zmena: dict, kam: Path):
    """Profil po zmene v dočasnom priečinku, celý skontrolovaný."""
    shutil.copytree(profil.cesta, kam)
    for meno, text in subory_profilu(Path(profil.cesta), zmena)[0].items():
        (kam / meno).parent.mkdir(exist_ok=True)
        if text is None:
            (kam / meno).unlink(missing_ok=True)
        else:
            (kam / meno).write_text(text, encoding="utf-8")
    try:
        return kardea_domacnost.nacitaj(kam)
    except kardea_domacnost.ChybaProfilu as e:
        raise ChybaNavrhu(f"Profil by po zmene z {PROFIL_SUBOR} nebol platný:",
                          *(f"  {cisty(r)}" for r in str(e).splitlines())) from None


def _hodnota(h) -> str:
    return "nič" if h is None else cisty(", ".join(h) if isinstance(h, (list, tuple)) else h if isinstance(h, str)
                                         else json.dumps(h, ensure_ascii=False))


def _popis_profilu(zmena: dict, pred: dict) -> list:
    vety = []
    for i, zapnut in zmena["moduly"].items():
        if zapnut is not None and bool(pred["moduly"][i]) != zapnut:
            co = f"doplnok {i[len(km.DOPLNOK):]}" if i.startswith(km.DOPLNOK) else f"modul {i}"
            vety.append(f"{'Zapne' if zapnut else 'Vypne'} sa {co}.")
    vety += [f"Rola {cisty(r)} bude: {_hodnota(h)}. Doteraz: {_hodnota(pred['roly'][r])}."
             for r, h in zmena["roly"].items() if h != pred["roly"][r]]
    return vety + [f"Údaje modulu {i} budú: {_hodnota(h)}." for i, h in zmena["udaje"].items() if h != pred["udaje"][i]]


# --- zariadenia ------------------------------------------------------------------------------------

async def _nacitaj_dom(adresa: str, token: str, urcene: dict, spojenie) -> tuple:
    async with spojenie(adresa, {"token": token}) as ha:
        udaje = await nacitaj_udaje(ha)
    return Dom(*udaje, urcene=urcene), udaje[-1]


def zariadenia_domu(profil, spojenie=Ha) -> tuple:
    """(triedenie skutočných zariadení, čo smie hlas). Či je termostat kotol, čo spína vypínač a čo je v skupine, vie len Home
    Assistant. Keď neodpovedá, návrh sa neprijme ani neschváli."""
    try:
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
        return asyncio.run(asyncio.wait_for(_nacitaj_dom(profil.adresa("ha"), token, profil.urcene_zariadenia(), spojenie), 60))
    except Exception as e:
        raise ChybaNavrhu(f"Home Assistant teraz neodpovedá ({type(e).__name__}) a bez neho sa zariadenia z návrhu nedajú "
                          "posúdiť. Skúste to o chvíľu znova.") from None


def _entity(hodnota) -> set:
    return set([hodnota] if isinstance(hodnota, str) else hodnota or ())


def _over_roly(roly: dict, pred: dict, urcene: dict, v_dome) -> None:
    """Zariadenie z roly ovládajú moduly jadra bez strážcu. Citlivé by sa tadiaľ dalo zapnúť rovnako ako vlastným povelom."""
    nove = {e for rola, h in roly.items() for e in _entity(h) - _entity(pred[rola])
            if e.partition(".")[0] not in kardea_doplnok.LEN_CITA}
    zle = [f"{e} je citlivé alebo doň nevidno, do roly ho dá len človek." for e in sorted(nove)
           if kardea_doplnok.je_citlive(e, urcene)]
    if not zle and v_dome:
        zle = kardea_doplnok.nesmie(nove, v_dome[0], {})
    if zle:
        raise ChybaNavrhu(f"Zariadenie do roly z {PROFIL_SUBOR} použiť nemôžem:", *(f"  {z}" for z in zle))


# --- doplnok v návrhu ------------------------------------------------------------------------------

def _over_modul(meno: str, subory: dict, profil, kde: Path, v_dome) -> list:
    """Vyplní doplnok nasucho, skontroluje ho a povie, čo v Home Assistante pribudne. Chybu číta agent, preto aj otázky na
    chýbajúce zariadenia vznikajú z profilu bez ľudí."""
    id_, priecinok = km.DOPLNOK + meno, kde / "doplnky" / meno
    priecinok.mkdir(parents=True)
    for cesta, data in subory.items():
        if "/" not in cesta:
            (priecinok / cesta).write_bytes(data)
    for c in (priecinok.parent, priecinok, *priecinok.iterdir()):      # číta ich aj oddelený proces bez práv
        c.chmod(0o755 if c.is_dir() else 0o644)
    try:
        modul = km.nacitaj_modul(priecinok, id_=id_)
        if modul.zvuky:
            raise ChybaNavrhu(f"Doplnok {meno} má vlastný program na zvuk. Ten by na stroji mozog bežal s právami správcu, od "
                              "agenta sa preto neprijíma. Použite zvuky modulov, ktoré dom už má.")
        if vypnute := [z for z in modul.zavisi if not profil.modul(z)]:
            raise ChybaNavrhu(f"Doplnok {meno} potrebuje modul {', '.join(vypnute)}, ten je v dome vypnutý. Zapnite ho v "
                              f"{PROFIL_SUBOR}, alebo závislosť zrušte.")
        if otazky := km.otazky(modul, kardea_doplnok.profil_doplnku(profil, id_, kde / id_)):
            raise ChybaNavrhu(f"Doplnku {meno} niečo chýba, doplňte to do {PROFIL_SUBOR}:", *(f"  {cisty(o)}" for o in otazky))
        _, balik, vety, ovlada = km.vypln_od_agenta(modul, profil, [m for m in profil.moduly if profil.modul(m)])
        if v_dome and (zle := kardea_doplnok.nesmie({e for entity in ovlada.values() for e in entity}, *v_dome)):
            raise ChybaNavrhu(f"Doplnok {meno} sa v tomto dome použiť nedá:", *(f"  {z}" for z in zle))
        zamery = set()
        if vety is not None:
            zamery = set(km.dopln_vety(id_, vety)["intents"])
        if zamery != set(balik.get("intent_script", {})):
            raise km.ChybaModulu("vety a odpovede v intent_script nemajú rovnaké zámery")
    except km.ChybaModulu as e:
        raise ChybaNavrhu(f"Doplnok {meno}: {cisty(km.ChybaDoplnku(id_, str(e)), 400)}") from None
    except kardea_vetva.ChybaVetvy as e:
        text = kardea_doplnok.bez_vetvy(str(e).replace(km.RADA_VYDANIE, ""))
        raise ChybaNavrhu(f"Doplnok {meno}: {text.strip(' .')}.") from None
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError) as e:
        raise ChybaNavrhu(f"Doplnok {meno}: balík alebo vety majú zlý tvar ({type(e).__name__}).") from None
    return _popis_balika(balik, vety, ovlada, v_dome[0].meno if v_dome else None)


def _popis_balika(balik: dict, vety: dict | None, ovlada: dict, nazov) -> list:
    def mena(nazvy) -> str:
        return ", ".join(f"„{cisty(n, 80)}“" for n in nazvy)
    popis = []
    if balik.get("automation"):
        popis.append(f"  Automatizácie: {mena(a['alias'] for a in balik['automation'])}.")
    if balik.get("script"):
        popis.append(f"  Skripty: {mena(s['alias'] for s in balik['script'].values())}.")
    if ine := [n for cast, x in balik.items() if cast not in ("automation", "script", "intent_script")
               for _, n in km._polozky(cast, x)]:
        popis.append(f"  Snímače a pomocníci: {mena(ine)}.")
    if vety:
        prve = [z["data"][0]["sentences"][0] for z in vety["intents"].values()]
        if any(z.startswith("RedimoDomovDoplnokNaucene") and "X" in z for z in vety["intents"]):
            moduly = km.nacitaj_moduly()
            vyznamy = dict(km.katalog(moduly, moduly))
            for z, data in vety["intents"].items():
                if z.startswith("RedimoDomovDoplnokNaucene") and "X" in z:
                    vyznam = vyznamy.get(z.partition("X")[2])
                    if not vyznam:
                        raise ChybaNavrhu("Tento význam už dom nepozná. Vyberte iný povel.")
                    popis.append(f"  „{cisty(data['data'][0]['sentences'][0], 200)}“ znamená „{vyznam['nazov']}“.")
        popis.append(f"  Bude rozumieť vetám: {', '.join(f'„{cisty(v, 80)}“' for v in prve[:8])}.")
    podla = {}
    for sluzba, entity in sorted(ovlada.items()):
        for entita in entity:
            podla.setdefault(entita, []).append(sluzba)
    for entita, sluzby in sorted(podla.items()):
        meno = f"„{cisty(nazov(entita), 80)}“, " if nazov and not entita.partition(".")[2].startswith(km.PREDPONA) else ""
        popis.append(f"  Bude ovládať {meno}{entita} ({', '.join(sluzby)}).")
    if bez_ciela := [sluzba for sluzba, entity in sorted(ovlada.items()) if not entity]:
        popis.append(f"  Použije aj {', '.join(bez_ciela)}.")
    return popis or ["  V Home Assistante nič neovláda."]


def _verzia(data: bytes | None) -> str:
    """Verzia z doterajšieho doplnok.json. Ten, čo si človek napísal sám, ju mať nemusí."""
    try:
        return cisty(json.loads(data)["verzia"], 20)
    except (ValueError, KeyError, TypeError):
        return "bez čísla"


def _over_doplnok(meno: str, stara: str | None, subory: dict, profil, kde: Path, v_dome) -> list:
    """Čo sa s jedným doplnkom stane, slovami. `stara` je jeho doterajšia verzia, None pri novom."""
    if not subory:
        return [f"Zmizne doplnok {meno}."]
    try:
        popis = kardea_balik.over_stavbu(meno, subory)
    except kardea_balik.ChybaBaliku as e:
        raise ChybaNavrhu(*(f"Doplnok {meno}: {v}" for v in e.vety)) from None
    kto = f"{cisty(popis['nazov'], 120)} ({meno})"
    if stara is None:
        vety = [f"Pribudne doplnok {kto}, verzia {popis['verzia']}: {cisty(popis['popis'])}"]
    else:
        verzia = f"verzia ostáva {stara}" if stara == popis["verzia"] else f"verzia {stara} → {popis['verzia']}"
        vety = [f"Zmení sa doplnok {kto}, {verzia}."]
    if "modul.json" not in subory:
        return vety + [f"  Patrí k modulu {popis['modul']}, v Home Assistante sám nič nemení."]
    return vety + _over_modul(meno, subory, profil, kde, v_dome)


# --- posúdenie -------------------------------------------------------------------------------------

def _docasne() -> str | None:
    """Oddelený proces na vyplnenie šablón nevidí /tmp tohto programu, /run áno."""
    return "/run" if os.name == "posix" and os.access("/run", os.W_OK) else None


def posud(navrh: dict, profil, sklad, hlava: str, v_dome=None) -> dict:
    """Celá kontrola návrhu voči doplnkom v zápise `hlava` a profilu. Nič nemení, rovnako ju spúšťa agent u seba, len bez
    `v_dome`, teda bez triedenia skutočných zariadení z Home Assistanta. `popis` je pre človeka, agentovi sa nevracia."""
    _over_obsah(navrh)
    if not gd._predok(sklad, navrh["zaklad"], hlava):
        raise ChybaNavrhu("Návrh vychádza zo stavu, ktorý dom nemá. Spustite domov-agent podklady a odovzdajte ho znova.")
    stary, dnes = strom(sklad, navrh["zaklad"]), strom(sklad, hlava)
    # Značku doplnku od agenta dáva a berie dom, v návrhu sa neráta.
    subory = {c: o for c, o in navrh["subory"].items() if c != PROFIL_SUBOR and not c.endswith("/" + ZNACKA)}
    if bije := [c for c in subory if stary.get(c) != dnes.get(c)]:
        raise ChybaNavrhu(f"Od začiatku práce sa v dome zmenilo aj: {cisty(', '.join(bije))}. Spustite domov-agent podklady, "
                          "spojte zmeny a odovzdajte ich znova.")

    def obsah(cesta):
        return git(sklad, "cat-file", "blob", dnes[cesta]) if cesta in dnes else None
    zmeny = [("D" if o is None else "M" if c in dnes else "A", c) for c, o in subory.items() if o != obsah(c)]
    zmena = nacitaj_zmenu_profilu(navrh["subory"].get(PROFIL_SUBOR))
    mena = sorted({c.partition("/")[0] for _, c in zmeny})
    po = {m: {} for m in mena}
    for cesta in {*dnes, *subory}:
        meno, _, vnutri = cesta.partition("/")
        data = subory[cesta] if cesta in subory else obsah(cesta) if meno in po else None
        if meno in po and data is not None and vnutri != ZNACKA:
            po[meno][vnutri] = data
    nove = {m for m in mena if not any(c.startswith(m + "/") for c in dnes)}
    for m in mena:                                       # nový doplnok sa schválením zapne, zmazaný vypne
        id_ = km.DOPLNOK + m
        if not po[m]:
            zmena["moduly"].update({id_: None} if id_ in profil.moduly else {})
        elif "modul.json" in po[m] and m in nove:
            zmena["moduly"].setdefault(id_, True)
    with tempfile.TemporaryDirectory(prefix="redimo-navrh-", dir=_docasne()) as d:
        kde = Path(d)
        kde.chmod(0o755)
        novy, popis = _profil_po(profil, zmena, kde / "profil"), []
        (kde / "profil").chmod(0o700)
        pred = subory_profilu(Path(profil.cesta), zmena)[1]
        _over_roly(zmena["roly"], pred["roly"], novy.urcene_zariadenia(), v_dome)
        for m in mena:
            stara = None if m in nove else _verzia(obsah(f"{m}/doplnok.json"))
            popis += _over_doplnok(m, stara, dict(sorted(po[m].items())), novy, kde, v_dome)
    popis += _popis_profilu(zmena, pred)
    if not popis:
        raise ChybaNavrhu("Návrh nič nemení, dom to už takto má.")
    zmeny += [("A" if po[m] else "D", c) for m in mena if bool(po[m]) != ((c := f"{m}/{ZNACKA}") in dnes)]
    return {"popis": popis, "zmeny": zmeny, "profil": zmena,
            "pozor": _pozor({c: subory[c] for z, c in zmeny if z != "D" and c in subory})}


def posud_celok(navrh: dict, profil, sklad, hlava: str) -> dict:
    """Ako `posud`, aj so zmenou programu od hostiteľa. Tá sa dostane len do Gitu domu, preto na ňu Home Assistant netreba."""
    program = navrh.get("hostitel", {}).get("program", [])
    if navrh["subory"] or not program:
        v = posud(navrh, profil, sklad, hlava, zariadenia_domu(profil))
    else:
        v = {"popis": [], "zmeny": [], "profil": {"moduly": {}, "roly": {}, "udaje": {}}, "pozor": []}
    if program:
        cesty = ", ".join(cisty(c, 120) for _, c in program[:20]) + (f" a ďalšie, spolu {len(program)}" if len(program) > 20 else "")
        v["popis"] += [f"Zmena programu Redimo Domov: {cesty}.",
                       "  V dome sa tým nič nespustí ani nezmení, program mení len vydanie. Ostane v Gite domu a dá sa ponúknuť ostatným."]
    return v


def _pozor(subory: dict) -> list:
    """Riadky, pri ktorých sa má človek zastaviť. Testy sa na stroji mozog nespúšťajú, konkrétne zariadenia povie popis."""
    rizika = [r for r in kardea_balik.najdi_rizika({c: o for c, o in subory.items() if c.split("/")[1] != "testy"})
              if r[2] != "pozná konkrétne zariadenie"]
    vety = [f"{c}, riadok {r}, {druh}: {text}" for c, r, druh, text in rizika[:NAJVIAC_RIZIK]]
    return vety + ([f"… a ďalších {len(rizika) - NAJVIAC_RIZIK}."] if len(rizika) > NAJVIAC_RIZIK else [])


# --- uložené návrhy --------------------------------------------------------------------------------

@contextlib.contextmanager
def _zamok(kde: Path):
    try:
        import fcntl
    except ImportError:                      # Windows, len pri vývoji
        yield
        return
    with open(kde / ".zamok", "w", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _cas(teraz: int) -> str:
    return datetime.fromtimestamp(teraz, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _coho_sa_tyka(n: dict) -> set:
    h = n.get("hostitel")
    return {c.partition("/")[0] for _, c in n["zmeny"]} | ({f"{h['zrkadlo']} {h['vetva']}"} if h else set()) or {PROFIL_SUBOR}


class Navrhy:
    """Zoznam návrhov v stav.json a ich obsah v navrh-<číslo>.json. Vidí ich len správca stroja."""

    def __init__(self, kde: Path = KDE, sklad: Path = km.DOPLNKY, profil=None, teraz=time.time):
        self.kde, self.sklad = Path(kde), Path(sklad)
        self.cesta_profilu = Path(profil or os.environ.get(kardea_domacnost.PREMENNA_CESTA) or kardea_domacnost.PREDVOLENA_CESTA)
        self._teraz = lambda: int(teraz())

    def zaloz(self) -> None:
        self.kde.mkdir(mode=0o700, parents=True, exist_ok=True)
        with _zamok(self.kde):
            zaloz_git(self.sklad, self._teraz())

    def nacitaj(self) -> list:
        """Poškodený zoznam je chyba: stratil by sa v ňom návrh, ktorého nasadenie sa nedokončilo."""
        try:
            navrhy = json.loads((self.kde / "stav.json").read_text(encoding="utf-8"))["navrhy"]
            if all(n["stav"] in STAVY and isinstance(n["cislo"], int) for n in navrhy):
                return navrhy
        except FileNotFoundError:
            return []
        except (ValueError, KeyError, TypeError):
            pass
        raise ChybaNavrhu(f"Zoznam návrhov v {self.kde / 'stav.json'} je poškodený. Obnovte ho zo zálohy stroja mozog.")

    def _uloz(self, navrhy: list) -> None:
        kardea_balik.uloz(self.kde / "stav.json", _text({"navrhy": navrhy}).encode("utf-8"))

    def _najdi(self, navrhy: list, cislo: int, *stavy: str) -> dict:
        n = next((n for n in navrhy if n["cislo"] == cislo), None)
        if n is None:
            raise ChybaNavrhu(f"Návrh č. {cislo} nie je. Zoznam vypíše bin/domov navrhy.")
        if stavy and n["stav"] not in stavy:
            raise ChybaNavrhu(f"Návrh č. {cislo}: {STAVY[n['stav']]}. Tento príkaz sa naň už nedá použiť.")
        return n

    def _obsah(self, cislo: int) -> dict:
        data = json.loads((self.kde / f"navrh-{cislo}.json").read_text(encoding="utf-8"))
        hostitel = data.pop("hostitel", None)
        return {**nacitaj_navrh(data), **({"hostitel": nacitaj_hostitela(hostitel)} if hostitel else {})}

    def _profil(self):
        return kardea_domacnost.nacitaj(self.cesta_profilu)

    def caka(self) -> int:
        return sum(n["stav"] == "caka" for n in self.nacitaj())

    # --- od agenta ---

    def prijmi(self, navrh: dict) -> dict:
        """Posúdi a uloží. Novší návrh pre tie isté doplnky nahradí starší, o ktorom človek ešte nerozhodol. Odpoveď číta agent,
        preto v nej popis nie je: hovorí aj o tom, čo mal profil doteraz."""
        with _zamok(self.kde):
            zapis_rucne(self.sklad, self._teraz())
            profil, navrhy, hostitel = self._profil(), self.nacitaj(), navrh.get("hostitel")
            if hostitel and (uz := [n["cislo"] for n in navrhy if n["stav"] in ("caka", "nasadzuje", "schvaleny")
                                    and n.get("hostitel", {}).get("zapis") == hostitel["zapis"]]):
                return {"cislo": uz[-1], "vety": [f"Tento zápis je už v dome ako návrh č. {uz[-1]}: bin/domov ukaz {uz[-1]}."]}
            v = posud_celok(navrh, profil, self.sklad, gd.hlava(self.sklad, gd.DOMOV))
            if hostitel:
                v["hostitel"] = {p: hostitel[p] for p in ("zrkadlo", "vetva", "zapis", "program")}
            for n in navrhy:
                if n["stav"] == "caka" and _coho_sa_tyka(v) & _coho_sa_tyka(n):
                    n["stav"] = "nahradeny"
            if sum(n["stav"] == "caka" for n in navrhy) >= NAJVIAC_CAKA:
                raise ChybaNavrhu(f"Na človeka čaká už {NAJVIAC_CAKA} návrhov. Najprv nech o nich rozhodne: bin/domov navrhy.")
            cislo = max((n["cislo"] for n in navrhy), default=0) + 1
            kardea_balik.uloz(self.kde / f"navrh-{cislo}.json", json.dumps(ako_json(navrh), ensure_ascii=False).encode("utf-8"))
            navrhy.append({"cislo": cislo, "stav": "caka", "cas": _cas(self._teraz()), "sprava": cisty(navrh["sprava"], 2000),
                           "odtlacok": odtlacok(navrh), **v, "dovod": ""})
            # Agent vie odovzdávať donekonečna a návrh má na disku až 24 MiB. Čo nahradil novší, už nikto neschváli.
            nahradene = [n["cislo"] for n in navrhy if n["stav"] == "nahradeny"]
            self._uloz([n for n in navrhy if n["cislo"] not in nahradene[:-NAJVIAC_NAHRADENYCH]])
            for stary in nahradene:
                (self.kde / f"navrh-{stary}.json").unlink(missing_ok=True)
        veta = f"Návrh č. {cislo} je prijatý a čaká na človeka. Pozrie si ho príkazom bin/domov ukaz {cislo}."
        return {"cislo": cislo, "vety": [veta]}

    # --- pre človeka ---

    def ukaz(self, cislo: int) -> dict:
        n = self._najdi(self.nacitaj(), cislo)
        if n["stav"] == "nahradeny":
            raise ChybaNavrhu(f"Návrh č. {cislo} nahradil novší, jeho obsah sa už neuchováva. Zoznam vypíše bin/domov navrhy.")
        navrh = self._obsah(cislo)
        if odtlacok(navrh) != n["odtlacok"]:
            raise ChybaNavrhu(f"Obsah návrhu č. {cislo} sa na disku zmenil, preto sa nedá schváliť. Nech ho agent odovzdá znova.")
        return {**n, "rozdiel": self._rozdiel(navrh, n)}

    def _rozdiel(self, navrh: dict, n: dict) -> str:
        """Rozdiel súborov voči tomu, z čoho agent vychádzal."""
        zaklad, von = strom(self.sklad, navrh["zaklad"]), []
        for druh, cesta in n["zmeny"]:
            if cesta not in navrh["subory"]:
                continue
            stare = git(self.sklad, "cat-file", "blob", zaklad[cesta]) if cesta in zaklad else b""
            riadky = [(o or b"").decode("utf-8", "replace").splitlines() for o in (stare, navrh["subory"][cesta])]
            co = {"A": "nový súbor", "M": "zmena", "D": "zmaže sa"}[druh]
            zmena = list(difflib.unified_diff(*riadky, lineterm="", n=3))[2:]
            von += [f"=== {cesta} ({co})", *map(_riadok_rozdielu, zmena)]
        if PROFIL_SUBOR in navrh["subory"]:
            text = (navrh["subory"][PROFIL_SUBOR] or b"").decode("utf-8", "replace")
            von += [f"=== {PROFIL_SUBOR} (zmena profilu)", *(_riadok_rozdielu(r) for r in text.splitlines())]
        if navrh.get("hostitel", {}).get("rozdiel"):
            von += ["=== Program Redimo Domov, v dome sa nespustí", *map(_riadok_rozdielu, navrh["hostitel"]["rozdiel"].split("\n"))]
        return "\n".join(von) + "\n"

    def pripoj(self, cislo: int, videny: str) -> dict:
        """Človek súhlasil s návrhom, ktorý má odtlačok `videny`. Doterajší stav ostáva v Gite a v záložnej kópii profilu."""
        with _zamok(self.kde):
            navrhy = self.nacitaj()
            n, navrh = self._najdi(navrhy, cislo, "caka"), self._obsah(cislo)
            if ine := next((x["cislo"] for x in navrhy if x["stav"] == "nasadzuje"), None):
                raise ChybaNavrhu(f"Nasadenie návrhu č. {ine} sa nedokončilo. Najprv ho vráťte: bin/domov vrat {ine}.")
            if odtlacok(navrh) != videny:
                raise ChybaNavrhu("Návrh sa medzitým zmenil. Pozrite si ho znova: bin/domov ukaz " + str(cislo) + ".")
            zapis_rucne(self.sklad, self._teraz())
            hlava, profil = gd.hlava(self.sklad, gd.DOMOV), self.cesta_profilu
            dnes = self._profil()
            v = posud_celok(navrh, dnes, self.sklad, hlava)                           # dom sa od odovzdania mohol zmeniť
            nove, pred = subory_profilu(profil, v["profil"])
            if nove and (profil.with_name(profil.name + "-navrh") / "domacnost.json").is_file():
                raise ChybaNavrhu("Čaká nový návrh profilu domácnosti, ktorý by zmenu prepísal. Najprv ho potvrďte: bin/domov "
                                  "prijmi-profil.")
            if nove:
                kam = time.strftime("%Y%m%d-%H%M%S", time.localtime(self._teraz()))
                shutil.copytree(profil, profil.with_name(profil.name + "-zalohy") / kam, dirs_exist_ok=True)
            n.update(stav="nasadzuje", pred=hlava, zmeny=v["zmeny"], profil=v["profil"], profil_pred=pred,
                     rozhodnute=_cas(self._teraz()))
            self._uloz(navrhy)                                   # odtiaľto vie prerušené nasadenie vrátiť bin/domov vrat
            if v["zmeny"]:
                znacka = TEXT_ZNACKY.encode("utf-8")
                subory = {c: None if z == "D" else navrh["subory"].get(c, znacka) for z, c in v["zmeny"]}
                od = f"z vetvy {n['hostitel']['vetva']} u hostiteľa" if "hostitel" in n else "od agenta"
                _zapis_subory(self.sklad, subory, f"{n['sprava'][:100]}\n\nNávrh č. {cislo} {od}, schválil ho človek.", self._teraz())
            n["po"] = gd.hlava(self.sklad, gd.DOMOV)
            self._zapis_profil(profil, nove)
            self._uloz(navrhy)
        return {"vety": [f"Návrh č. {cislo} je v Gite domácnosti, nasadzujem ho."]}

    @staticmethod
    def _zapis_profil(cesta: Path, subory: dict) -> None:
        for meno, text in subory.items():
            ciel = cesta / meno
            if text is None:
                ciel.unlink(missing_ok=True)
                continue
            if not ciel.parent.is_dir():
                ciel.parent.mkdir(mode=0o750)
                _pre_kardeu(ciel.parent, 0o750)
            docasny = ciel.with_name(f".{ciel.name}.docasny-{os.getpid()}")
            docasny.write_text(text, encoding="utf-8")
            _pre_kardeu(docasny, 0o640)
            os.replace(docasny, ciel)

    def potvrd(self, cislo: int) -> dict:
        with _zamok(self.kde):
            navrhy = self.nacitaj()
            self._najdi(navrhy, cislo, "nasadzuje")["stav"] = "schvaleny"
            self._uloz(navrhy)
        return {"vety": [f"Návrh č. {cislo} je schválený a nasadený. Vrátite ho príkazom bin/domov vrat {cislo}."]}

    def zamietni(self, cislo: int, dovod: str) -> dict:
        with _zamok(self.kde):
            navrhy = self.nacitaj()
            n = self._najdi(navrhy, cislo, "caka")
            n.update(stav="zamietnuty", dovod=cisty(dovod, 500), rozhodnute=_cas(self._teraz()))
            self._uloz(navrhy)
        if "hostitel" in n:
            return {"vety": [f"Návrh č. {cislo} je zamietnutý, v dome sa nič nezmenilo. U hostiteľa zmena ostala. Keď má aj tam platiť "
                             "stav domu, spustite vo svojom termináli bin/domov git stiahni."]}
        return {"vety": [f"Návrh č. {cislo} je zamietnutý, v dome sa nič nezmenilo. Agent uvidí dôvod, ak ste ho napísali."]}

    def vrat(self, cislo: int, dovod: str = "") -> dict:
        """Súbory a profil, aké boli pred návrhom. S dôvodom ide o neúspešné nasadenie. Čo medzitým zmenil niekto iný, ostane."""
        with _zamok(self.kde):
            navrhy = self.nacitaj()
            n = self._najdi(navrhy, cislo, "nasadzuje", "schvaleny")
            zapis_rucne(self.sklad, self._teraz())
            cesty, vety = [c for _, c in n["zmeny"]], []
            pred, dnes = strom(self.sklad, n["pred"]), strom(self.sklad, gd.hlava(self.sklad, gd.DOMOV))
            if n["stav"] == "schvaleny" and (po := strom(self.sklad, n["po"])) and any(po.get(c) != dnes.get(c) for c in cesty):
                novsie = [str(x["cislo"]) for x in navrhy if x["stav"] == "schvaleny" and x["cislo"] != cislo
                          and x["rozhodnute"] >= n["rozhodnute"] and {c for _, c in x["zmeny"]} & set(cesty)]
                rada = f"Najprv vráťte novší: bin/domov vrat {novsie[-1]}." if novsie else \
                    "Povedzte agentovi, nech pripraví nový návrh."
                raise ChybaNavrhu(f"Súbory z návrhu č. {cislo} sa odvtedy zmenili, preto sa nevrátil. {rada}")
            subory = {c: git(self.sklad, "cat-file", "blob", pred[c]) if c in pred else None
                      for c in cesty if pred.get(c) != dnes.get(c)}
            if subory:
                _zapis_subory(self.sklad, subory, f"Návrat návrhu č. {cislo}", self._teraz())
            profil = self.cesta_profilu
            zmena = {cast: {k: h for k, h in n["profil_pred"][cast].items() if self._plati(profil, cast, k, n, vety)}
                     for cast in ("moduly", "roly", "udaje")}
            self._zapis_profil(profil, subory_profilu(profil, zmena)[0])
            n.update(stav="neuspesny" if dovod else "vrateny", dovod=cisty(dovod, 1000), vratene=_cas(self._teraz()))
            self._uloz(navrhy)
        return {"vety": [f"Návrh č. {cislo} je vrátený, doplnky aj profil sú ako pred ním.", *vety]}

    def _plati(self, profil: Path, cast: str, kluc: str, n: dict, vety: list) -> bool:
        """Vráti sa len to, čo má v profile ešte hodnotu z návrhu."""
        dnes = subory_profilu(profil, {**dict.fromkeys(("moduly", "roly", "udaje"), {}), cast: {kluc: None}})[1][cast][kluc]
        if n["stav"] == "nasadzuje" or dnes in (n["profil"][cast][kluc], n["profil_pred"][cast][kluc]):
            return True
        vety.append(f"{cisty(kluc)} v profile ste odvtedy zmenili, nechávam to tak.")
        return False


def _pre_kardeu(cesta: Path, prava: int) -> None:
    os.chmod(cesta, prava)
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        shutil.chown(cesta, "root", "kardea")


# --- Home Assistant vie, koľko návrhov čaká --------------------------------------------------------

def vysledok_zelania(navrhy, cislo):
    n = next((n for n in navrhy.nacitaj() if n["cislo"] == cislo), None)
    if n and n["stav"] in ("schvaleny", "zamietnuty"):
        kluce = re.findall(r"\bZ-([0-9a-f]{20})\b", n["sprava"])
        if len(kluce) == 1:
            return {"cislo": cislo, "kluc": kluce[0], "stav": n["stav"]}


async def _nastav_pocet(adresa: str, token: str, pocet: int, spojenie, vysledok=None) -> None:
    async with spojenie(adresa, {"token": token}) as ha:
        if vysledok:
            with contextlib.suppress(Exception):
                await ha.zavolaj("redimo_domov/zelanie", **vysledok)
        await ha.zavolaj("call_service", domain="input_number", service="set_value", service_data={"value": pocet},
                         target={"entity_id": POCET})


def povedz_pocet(navrhy: Navrhy, spojenie=Ha, *, cislo=None) -> None:
    """Len aby dom vedel odpovedať na „čakajú nejaké návrhy“. Bez Home Assistanta sa nič nestane, doplní sa nabudúce."""
    with contextlib.suppress(Exception):
        token = (ETC / "ha_token").read_text(encoding="utf-8").strip()
        vysledok = vysledok_zelania(navrhy, cislo) if cislo else None
        asyncio.run(asyncio.wait_for(_nastav_pocet(navrhy._profil().adresa("ha"), token, navrhy.caka(), spojenie, vysledok), 15))


# --- služba pre odovzdávku a príkazy ---------------------------------------------------------------

def pre_agenta(navrhy: Navrhy) -> list:
    """Čo smie o návrhoch vedieť agent. Dôvod píše človek alebo kontrola domu, osobný údaj ani meno z neho von nejde."""
    von, mena = [], None
    for n in navrhy.nacitaj()[-50:]:
        mena = mena or n["dovod"] and kardea_doplnok.mena_ludi(navrhy._profil())
        osobny = udaje("dôvod", n["dovod"].encode("utf-8")) or kardea_doplnok.ma_meno(n["dovod"], mena or None)
        von.append({**{p: n[p] for p in ("cislo", "stav", "cas", "sprava")}, "slovom": STAVY[n["stav"]],
                    "dovod": "Dôvod obsahuje osobný údaj, spýtajte sa človeka." if osobny else n["dovod"]})
    return von


def obsluz(vstup, navrhy: Navrhy, podklady) -> dict:
    """Jedna otázka od kardea_odovzdavka.py. Beží s právami správcu, preto prijme len tri veci a z údajov len návrh."""
    try:
        otazka = json.loads(vstup.read(NAJVIAC_VSTUP + 1))
        prikaz = otazka["prikaz"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return {"ok": False, "vety": ["Otázka nemá správny tvar."]}
    if prikaz == "stav":
        return {"ok": True, "navrhy": pre_agenta(navrhy)}
    if prikaz == "podklady":
        return {"ok": True, **podklady(navrhy)}
    if prikaz == "navrh":
        v = navrhy.prijmi(nacitaj_navrh(otazka.get("navrh")))
        povedz_pocet(navrhy)
        return {"ok": True, **v}
    return {"ok": False, "vety": ["Poznám len podklady, navrh a stav."]}


def od_hostitela(vstup, navrhy: Navrhy) -> dict:
    """Zmena, ktorú stiahol kardea_git.py. Volá ho len správca stroja, agent túto cestu nemá."""
    try:
        data = json.loads(vstup.read(NAJVIAC_VSTUP + 1))
        navrh, hostitel = data["navrh"], data["hostitel"]
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ChybaNavrhu("Zmena od hostiteľa nemá správny tvar. Zopakujte bin/domov git stiahni.") from None
    v = navrhy.prijmi({**nacitaj_navrh(navrh), "hostitel": nacitaj_hostitela(hostitel)})
    povedz_pocet(navrhy)
    return v


def _podklady(navrhy: Navrhy) -> dict:
    import kardea_podklady
    return kardea_podklady.zostav(navrhy)


def _bezpecne(praca) -> dict:
    """Odpoveď aj pri chybe. Hlásenie knižnice môže niesť obsah súboru, preto z nej ide len druh."""
    try:
        return praca()
    except ChybaNavrhu as e:
        return {"ok": False, "vety": e.vety}
    except ChybaSiete as e:
        return {"ok": False, "vety": [f"Git domácnosti to nespracoval: {e}"]}
    except kardea_domacnost.ChybaProfilu:
        return {"ok": False, "vety": ["Profil domácnosti chýba alebo nie je platný. Nech človek spustí krok 06-domacnost."]}
    except Exception as e:
        return {"ok": False, "vety": [f"Nepodarilo sa to ({type(e).__name__}). Skontrolujte miesto na disku stroja mozog a "
                                      "skúste to znova."]}


def main(argv: list, navrhy: Navrhy | None = None, vstup=None) -> int:
    navrhy, vstup = navrhy or Navrhy(), vstup or sys.stdin
    cislo = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 0
    prikazy = {
        ("zaloz", 1): lambda: navrhy.zaloz() or {"vety": ["Git domácnosti je pripravený."]},
        ("zoznam", 1): lambda: {"navrhy": [{**n, "slovom": STAVY[n["stav"]]} for n in navrhy.nacitaj()]},
        ("sluzba", 1): lambda: obsluz(vstup.buffer, navrhy, _podklady), ("od-hostitela", 1): lambda: od_hostitela(vstup, navrhy),
        ("ukaz", 2): lambda: navrhy.ukaz(cislo), ("potvrd", 2): lambda: navrhy.potvrd(cislo),
        ("zamietni", 2): lambda: navrhy.zamietni(cislo, vstup.read(4096)),
        ("vrat", 2): lambda: navrhy.vrat(cislo, vstup.read(4096)),
        ("pripoj", 3): lambda: navrhy.pripoj(cislo, argv[2])}
    praca = prikazy.get((argv[0] if argv else "", len(argv)))
    if praca is None or len(argv) > 1 and not cislo:
        print("Použitie: kardea_navrhy.py zaloz | zoznam | ukaz <číslo> | pripoj <číslo> <odtlačok> | potvrd | zamietni | vrat "
              "<číslo>", file=sys.stderr)
        return 2
    v = {"ok": True, **_bezpecne(praca)}
    if argv[0] in ("zaloz", "potvrd", "zamietni", "vrat"):
        povedz_pocet(navrhy, cislo=cislo if v["ok"] and argv[0] in ("potvrd", "zamietni") else None)
    print(json.dumps(v, ensure_ascii=False))
    return 0 if v["ok"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")      # druhá strana číta JSON v UTF-8, nech má stroj akýkoľvek jazyk
    os.umask(0o022)                               # doplnky číta aj odovzdávka a oddelený proces na šablóny
    sys.exit(main(sys.argv[1:]))
