#!/usr/bin/env python3
"""Ochrana brány modelov a pamäte v sieti: porty 4000 a 4010 sú len pre tento stroj a pre Home Assistant.

  kardea_brana_siet.py over    nič nemení; 0 = ochrana naozaj platí, 1 = neplatí
  kardea_brana_siet.py nastav  zapíše pravidlá, a keď neplatia, hneď ich načíta; dá sa opakovať

Pravidlá sú vo vlastnej tabuľke nftables, cudzie tabuľky a iné porty nemenia. Po štarte stroja ich pred bránou aj
pamäťou načíta jednotka redimo-domov-brana.service. Kým domácnosť nemá profil, dostane sa k nim len tento stroj.

Výstup je JSON zoznam {"id", "ok", "co", "rada"}. Kód 0 = v poriadku, 1 = ochrana neplatí, 3 = nedá sa použiť.
"""
from __future__ import annotations

import ipaddress
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kardea_domacnost

SUBOR = Path("/etc/redimo-domov/brana.nft")
NFT = "/usr/sbin/nft"
RODINA, TABULKA, RETAZ = "inet", "redimo_domov", "vstup"
PORTY = (4000, 4010)                            # brána modelov a pamäť (kardea_pamat.py)
RADA = "Spustite krok 05-ucty znova."


class ChybaSiete(Exception):
    """Ochrana sa nedá zistiť ani nastaviť: čo sa stalo a čo má človek urobiť."""

    def __init__(self, co: str, rada: str):
        super().__init__(co)
        self.rada = rada


def adresa_ha():
    """IP adresa stroja ha z profilu; None, kým profil nie je."""
    priecinok = Path(os.environ.get(kardea_domacnost.PREMENNA_CESTA) or kardea_domacnost.PREDVOLENA_CESTA)
    if not (priecinok / "domacnost.json").exists():
        return None
    try:
        profil = kardea_domacnost.nacitaj()
    except kardea_domacnost.ChybaProfilu:
        raise ChybaSiete("Profil domácnosti nie je platný.", "Spustite kontrolu kroku 06-domacnost.") from None
    try:
        return ipaddress.ip_address(profil.adresa("ha"))
    except ValueError:
        raise ChybaSiete("Stroj ha má v profile meno namiesto IP adresy, ochrana potrebuje IP adresu.",
                         "Doplňte IP adresu do stroje.json a zopakujte krok.") from None


def _zdroj(ha) -> str:
    return "ip saddr" if ha.version == 4 else "ip6 saddr"


def text_pravidiel(ha) -> str:
    """Súbor pre `nft -f`. Prvé dva príkazy zrušia vlastnú tabuľku, aj keď ešte nie je; všetko platí naraz."""
    riadky = [
        "# Redimo Domov: súbor zapisuje kardea_brana_siet.py, ručné zmeny sa prepíšu.",
        f"table {RODINA} {TABULKA}",
        f"delete table {RODINA} {TABULKA}",
        f"table {RODINA} {TABULKA} " + "{",
        f"  chain {RETAZ} " + "{",
        "    type filter hook input priority 0; policy accept;",
        *(r for port in PORTY for r in (
            f'    iifname "lo" tcp dport {port} accept',
            *([f"    {_zdroj(ha)} {ha} tcp dport {port} accept"] if ha else []),
            f"    tcp dport {port} drop")),
        "  }",
        "}",
    ]
    return "\n".join(riadky) + "\n"


def ocakavane(ha) -> list:
    """Tie isté pravidlá v tvare, v akom ich vráti `rozbor`."""
    vysledok = []
    for port in (("tcp dport", p) for p in PORTY):
        vynimka = [{(_zdroj(ha), str(ha)), port, "accept"}] if ha else []
        vysledok += [{("iifname", "lo"), port, "accept"}, *vynimka, {port, "drop"}]
    return vysledok


def _pravidlo(vyrazy: list) -> set:
    vysledok = set()
    for vyraz in vyrazy:
        (druh, udaj), = vyraz.items()
        if druh != "match":
            vysledok.add(druh)
            continue
        lavy = udaj["left"]
        meno = lavy["meta"]["key"] if "meta" in lavy else f"{lavy['payload']['protocol']} {lavy['payload']['field']}"
        hodnota = udaj["right"] if isinstance(udaj["right"], (str, int)) else json.dumps(udaj["right"])
        vysledok.add((meno if udaj["op"] == "==" else f"{meno} {udaj['op']}", hodnota))
    # nft môže vypísať aj to, čo z podmienky vyplýva: port tcp znamená tcp, adresa ip znamená IPv4.
    vysledok.discard(("l4proto", "tcp"))
    mena = {p[0] for p in vysledok if isinstance(p, tuple)}
    for zdroj, rodina in (("ip saddr", "ipv4"), ("ip6 saddr", "ipv6")):
        if zdroj in mena:
            vysledok.discard(("nfproto", rodina))
    return vysledok


def rozbor(text: str) -> list | None:
    """Pravidlá z `nft -j list table`; None, keď tabuľka nechráni alebo jej výpis nepoznáme."""
    try:
        polozky = json.loads(text)["nftables"]
        tabulky = [p["table"] for p in polozky if "table" in p]
        retaze = [p["chain"] for p in polozky if "chain" in p]
        if len(tabulky) != 1 or tabulky[0].get("flags"):         # uspatá tabuľka nič nechráni
            return None
        if [(r["name"], r.get("type"), r.get("hook")) for r in retaze] != [(RETAZ, "filter", "input")]:
            return None
        return [_pravidlo(p["rule"]["expr"]) for p in polozky if "rule" in p]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def nft(*argumenty):
    try:
        return subprocess.run([NFT, *argumenty], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ChybaSiete(f"Program nft sa nedá spustiť ({type(e).__name__}).",
                         "Spustite krok 02-mozog, doinštaluje balík nftables.") from None


def platne() -> list | None:
    """Pravidlá, ktoré teraz naozaj platia v jadre systému."""
    hotovo = nft("-j", "list", "table", RODINA, TABULKA)
    return rozbor(hotovo.stdout) if hotovo.returncode == 0 else None


def ulozene() -> str:
    try:
        return SUBOR.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def zapis(text: str) -> None:
    """Zapíše súbor naraz, aby ho štartujúci stroj nikdy nenačítal rozpísaný."""
    SUBOR.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    fd, docasny = tempfile.mkstemp(dir=SUBOR.parent, prefix=".brana.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(docasny, 0o644)
        os.replace(docasny, SUBOR)
    except BaseException:
        os.unlink(docasny)
        raise


def nastav(ha) -> None:
    if ulozene() != text_pravidiel(ha):
        zapis(text_pravidiel(ha))
    if platne() != ocakavane(ha):
        hotovo = nft("-f", str(SUBOR))
        if hotovo.returncode != 0:
            raise ChybaSiete(f"Pravidlá ochrany sa nepodarilo načítať: {hotovo.stderr.strip()[:200]}",
                             "Skontrolujte, či jadro počítača podporuje nftables, a zopakujte krok.")


def zisti(ha) -> dict:
    """Bez Home Assistanta je brána tiež chránená, len sa na ňu ešte nedostane; prístup mu pridá krok 08."""
    plati = platne()
    s_ha = ha is not None and plati == ocakavane(ha)
    ok = (s_ha or plati == ocakavane(None)) and ulozene() in (text_pravidiel(None), text_pravidiel(ha))
    if ok:
        co = "Na bránu modelov a do pamäte domácnosti sa dostane len tento stroj" + (" a Home Assistant." if s_ha else ".")
    elif plati is None:
        co = "Ochrana brány modelov a pamäte nie je zapnutá."
    else:
        co = "Ochrana brány modelov a pamäte nezodpovedá profilu domácnosti."
    return {"id": "ochrana", "ok": ok, "co": co, "rada": "" if ok else RADA}


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("over", "nastav"):
        print("Použitie: kardea_brana_siet.py over | nastav", file=sys.stderr)
        return 2
    try:
        ha = adresa_ha()
        if argv[0] == "nastav":
            nastav(ha)
        z = zisti(ha)
        kod = 0 if z["ok"] else 1
    except ChybaSiete as e:
        kod, z = 3, {"id": "ochrana", "ok": False, "co": str(e), "rada": e.rada}
    except OSError as e:
        kod, z = 3, {"id": "ochrana", "ok": False, "co": f"Súbor {SUBOR} sa nedá zapísať ({e.strerror}).",
                     "rada": "Skontrolujte voľné miesto a práva priečinka a zopakujte krok."}
    print(json.dumps([z], ensure_ascii=False, indent=1))
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
