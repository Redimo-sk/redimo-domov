"""Odloženie pri návrate samotných programov. Beží na stroji mozog pod ochranou snímky.

Profil ani súbory Home Assistanta sa neprenášajú na hostiteľa. Kým nie je hotový celý
prechod, obnovu po prerušení robí ten istý denník a snímka ako pri ostatných krokoch.
"""
import asyncio
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

ULOZISKO = Path("/var/lib/kardea/odlozene-programy")
KARDEA = Path("/opt/kardea")
JEDNOTKY = Path("/etc/systemd/system")
PROFILY = (Path("/etc/kardea/domacnost"), Path("/etc/kardea/domacnost-navrh"))


def _json(cesta):
    if cesta.is_symlink() or cesta.stat().st_size > 2 ** 20:
        raise ValueError
    return json.loads(cesta.read_bytes())


def _zapis(cesta, data, povodna):
    with tempfile.NamedTemporaryFile(dir=cesta.parent, delete=False) as f:
        f.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
        stav = povodna.stat()
        os.fchown(f.fileno(), stav.st_uid, stav.st_gid)
        os.fchmod(f.fileno(), stav.st_mode & 0o777)
    os.replace(f.name, cesta)


def _presun(cesta, ciel):
    if cesta.is_symlink() or ciel.is_symlink() or ciel.exists():
        raise ValueError
    ciel.parent.mkdir(parents=True, exist_ok=True)
    cesta.rename(ciel)


def _citatel(zdroj):
    cesta = ULOZISKO / "citatel.py"
    cesta.write_text(zdroj, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("citatel", cesta)
    modul = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modul
    spec.loader.exec_module(modul)
    return modul


def _profil(citatel, profil, nove, suhlasy, roly):
    """Prípustné polia vrátane vnorených určuje kontrola cieľového vydania."""
    def pola(objekt, povinne, h, subor, pole, nepovinne=()):
        for kluc in objekt.keys() - povinne - set(nepovinne):
            del objekt[kluc]

    adresar = ULOZISKO / profil.name
    for meno in nove:
        cesta = profil / "moduly" / (meno + ".json")
        if cesta.exists():
            _presun(cesta, adresar / "moduly" / cesta.name)
    subory = {p.stem: _json(p) for p in (profil / (m + ".json") for m in
              ("domacnost", "roly", "miestnosti", "stroje")) if p.exists()}
    dom = subory.get("domacnost", {})
    for meno in nove:
        dom.get("moduly", {}).pop(meno, None)
    for meno in suhlasy:
        dom.get("suhlasy", {}).pop(meno, None)
    role = subory.get("roly", {})
    for kluc in list(role):
        if kluc in roly or kluc.partition(".")[0] in nove:
            del role[kluc]
    osobne = {o["kalendar"] for o in dom.get("osoby", []) if o.get("kalendar")}
    kontrola = citatel._skontroluj_pola
    try:
        citatel._skontroluj_pola = pola
        for meno in ("domacnost", "miestnosti", "stroje"):
            if meno in subory:
                getattr(citatel, "_over_" + meno)(subory[meno], citatel._Hlasenia())
    finally:
        citatel._skontroluj_pola = kontrola
    # Staršie vydanie by osobný kalendár zaradený aj medzi rodinné prečítalo nahlas.
    if osobne and not any(o.get("kalendar") for o in dom["osoby"]):
        rodina = role.get("kalendar.rodina", [])
        if isinstance(rodina, list):
            rodina = [e for e in rodina if e not in osobne]
        elif rodina in osobne:
            rodina = None
        if rodina:
            role["kalendar.rodina"] = rodina
        else:
            role.pop("kalendar.rodina", None)
    for meno, data in subory.items():
        cesta = profil / (meno + ".json")
        if data != _json(cesta):
            adresar.mkdir(exist_ok=True)
            povodna = adresar / cesta.name
            os.link(cesta, povodna)
            _zapis(cesta, data, povodna)
            (adresar / (meno + ".zaklad")).write_text(json.dumps(data), encoding="utf-8")


async def _ha(nove):
    sys.path.insert(0, str(KARDEA / "bin"))
    import kardea_moduly as m
    import kardea_ha_subory as ha

    profil = m.kardea_domacnost.nacitaj()
    adresa = profil.adresa("ha")
    cesty = {c: None for meno in nove for c in m.cesty(meno).values()}
    stav = await ha.Miesto(adresa).prehlad(cesty)
    odtlacky = stav.udaje(ha.ODTLACKY)
    for cesta in cesty.keys() & stav.obsah.keys():
        if odtlacky.get(cesta) != ha._odtlacok(stav.obsah[cesta]):
            raise ValueError
        ciel = ULOZISKO / "ha" / cesta
        ciel.parent.mkdir(parents=True, exist_ok=True)
        ciel.write_bytes(stav.obsah[cesta])
    async with m.Ha(adresa, {"token": (m.ETC / "ha_token").read_text().strip()}) as spojenie:
        z = await ha.nastav(spojenie, cesty, True)
        if not z or not all(x["ok"] for x in z):
            raise ValueError


def odloz(zdroj, moduly, suhlasy, roly, jednotky):
    ULOZISKO.mkdir(mode=0o700)
    citatel = _citatel(zdroj)
    nove = set(moduly) - set(citatel.ZNAME_MODULY)
    if nove and (KARDEA / "bin/kardea_moduly.py").is_file():
        asyncio.run(_ha(nove))
    for meno in nove:
        cesta = KARDEA / "moduly" / meno
        if cesta.exists():
            _presun(cesta, ULOZISKO / "moduly" / meno)
    for meno in jednotky:
        _presun(JEDNOTKY / meno, ULOZISKO / "jednotky" / meno)
    for profil in PROFILY:
        if profil.is_dir():
            _profil(citatel, profil, nove, set(suhlasy) | nove, roly)
    if (PROFILY[0] / "domacnost.json").exists():
        citatel.nacitaj(PROFILY[0])
    os.sync()


def _spoj(povodne, zaklad, teraz):
    """Čo človek medzitým zmenil v staršom vydaní, má prednosť. Osoby spájame iba podľa id."""
    if teraz == zaklad:
        return povodne
    if isinstance(zaklad, dict) and isinstance(teraz, dict) and isinstance(povodne, dict):
        vysledok = {k: povodne[k] for k in povodne.keys() - zaklad.keys()}
        for k, v in teraz.items():
            vysledok[k] = _spoj(povodne[k], zaklad[k], v) if k in zaklad and k in povodne else v
        return vysledok
    if all(isinstance(z, list) and all(isinstance(x, dict) and "id" in x for x in z)
           for z in (povodne, zaklad, teraz)):
        p, z = ({x["id"]: x for x in zoznam} for zoznam in (povodne, zaklad))
        return [_spoj(p[x["id"]], z[x["id"]], x) if x["id"] in p and x["id"] in z else x for x in teraz]
    return teraz


def obnov():
    if not ULOZISKO.exists():
        return
    if ULOZISKO.is_symlink() or ULOZISKO.stat().st_uid != os.geteuid() or ULOZISKO.stat().st_mode & 0o077:
        raise ValueError
    for profil in PROFILY:
        adresar = ULOZISKO / profil.name
        if not profil.is_dir():
            continue
        for cesta in adresar.glob("*.json"):
            ciel = profil / cesta.name
            zaklad, teraz = _json(cesta.with_suffix(".zaklad")), _json(ciel)
            if teraz == zaklad:
                os.replace(cesta, ciel)
            else:
                _zapis(ciel, _spoj(_json(cesta), zaklad, teraz), cesta)
        for cesta in (adresar / "moduly").glob("*.json"):
            _presun(cesta, profil / "moduly" / cesta.name)
    for zdroj, ciel in (("moduly", KARDEA / "moduly"), ("jednotky", JEDNOTKY)):
        for cesta in (ULOZISKO / zdroj).glob("*"):
            _presun(cesta, ciel / cesta.name)
    # Balíky vytvorí krok 09 z aktuálneho profilu a súhlasov. Odložené kópie neaktivujeme naslepo.
    historia = Path(tempfile.mkdtemp(dir=ULOZISKO.parent, prefix="vratene-programy-"))
    ULOZISKO.rename(historia / "povodne")
    os.sync()
    print("obnovene")


def spusti(stroj, priprava=None):
    """Prenesie program a verejné údaje vydania cez vstup. Chyby profilu nepatria do výpisu."""
    from rd.stroj import ChybaPrikazu

    program = Path(__file__).read_text(encoding="utf-8")
    volanie = "obnov()" if priprava is None else f"odloz(**{priprava!r})"
    vysledok = stroj.spusti(["prlimit", "--as=536870912", "--cpu=120", "--", "python3", "-I", "-B", "-"],
                            vstup=program + "\n" + volanie + "\n", cas=2100, over=False)
    if vysledok.kod:
        raise ChybaPrikazu("Nastavenia modulov sa nepodarilo bezpečne preniesť. Skontrolujte profil a Home Assistant.")
    if priprava is None and vysledok.text.strip() == "obnovene":
        stroj.spusti(["systemctl", "daemon-reload"])
