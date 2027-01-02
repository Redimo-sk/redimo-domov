"""Doklad o odovzdaní domácnosti a návrh skúšky s človekom. Čisté funkcie: z faktov vznikne vždy ten istý text.

Doklad číta človek bez technických vedomostí. Smie v ňom byť len to, čo je v profile, v nastavení alebo v návode
modulu. Heslá, kľúče a adresy doň nepatria. Text je raz ako Markdown (aj pre Home Assistant) a raz ako HTML.
"""
from __future__ import annotations

import html as _html
import importlib.util
import re
import sys
from dataclasses import dataclass
from pathlib import Path

DOKLAD_HTML = "/etc/redimo-domov/odovzdanie.html"      # vznikne odovzdaním; podľa neho sa pozná dom, ktorý už človek má
ODOVZDANY = "Dom je odovzdaný: záverečná kontrola prešla a cudzí prístup k počítaču nenašla."
# Rovnakú vetu má docs/NAVOD-CLOVEK.md. Kto bol správcom, vie zmeniť aj kontrolu, viac sa preto sľúbiť nedá.
HRANICA = ("Kontrola nájde zabudnutý prístup, nie úmyselne skrytý; kto chce istotu, nainštaluje domácnosť s agentom, ktorému "
           "verí, a po odovzdaní zmení heslo správcu.")
ASISTENTKA_V_SABLONE = "{{ASISTENTKA}}"
MAX_VIET = 5
MAX_POVELOV = 6
S_PREPISOM = ("Mistral", "OpenAI", "Google")          # títo poskytovatelia prepisujú domácnosti aj reč na text

# Moduly, ktoré sa dajú zapnúť v profile, ale vydanie k nim ešte nemusí mať balík.
MENA_MODULOV = {"hudba": "hudba", "budik": "budík", "rano_vecer": "ráno a večer", "kurenie": "kúrenie",
                "portal": "portál", "pamat": "pamäť", "kamery": "kamery", "tv": "televízor", "zavlaha": "závlaha",
                "agenti": "agenti domácnosti", "odchod": "odchod a príchod", "dohlad": "dohľad", "siet": "sieť domácností",
                "samokontrola": "samokontrola", "nakup": "nákupný zoznam", "casovac": "minútky",
                "spotrebice": "spotrebiče a vysávač", "vzduch": "vzduch a vlhkosť", "otazky": "odpovede na otázky",
                "prosba": "prosba o pomoc", "odkazy": "odkazy pre členov domácnosti"}

# Druh citlivého zariadenia: čo treba potvrdiť, čo ide hneď a skúšobná veta.
CITLIVE = {
    "zamky": ("odomknúť zámok", "zamknúť", "Odomkni dvere."),
    "brany": ("otvoriť bránu, garáž alebo dvere na motor", "", "Otvor bránu."),
    "alarm": ("vypnúť alarm", "zapnúť alarm", "Vypni alarm."),
    "ventily": ("otvoriť vodu", "zatvoriť vodu alebo plyn", "Otvor vodu."),
    "ohrev": ("zapnúť bojler, kotol alebo saunu", "vypnúť bojler, kotol alebo saunu", "Zapni bojler."),
}

ODOBRATIE = (
    "Nechajte agenta dokončiť prácu a zatvorte okno, v ktorom pracoval.",
    "Otvorte Proxmox v prehliadači a prihláste sa menom `root` a heslom správcu. Keď to nejde, nič nemažte. Vľavo vyberte svoj "
    "počítač a potom Shell.",
    "Napíšte `nano /root/.ssh/authorized_keys` a stlačte Enter. Každý riadok je jeden kľúč od vášho počítača.",
    "Zmažte riadok agenta, na konci má `agent-redimo-domov`, a riadky, ktoré nepoznáte. Vlastný kľúč nechajte. Riadok s koncom "
    "`root@` a menom tohto počítača nechajte tiež, patrí Proxmoxu.",
    "Uložte to klávesmi Ctrl a O, potom Enter. Zatvorte to klávesmi Ctrl a X.",
    "Ak agent pozná aj heslo správcu, napíšte `passwd` a zvoľte nové.",
    "Napíšte `cd /opt/redimo-domov` a potom `bin/domov over 13-odovzdanie`. Chvíľu to potrvá a posledný riadok má povedať, že "
    "dom je odovzdaný. Ak na to zabudnete, dom sa skontroluje sám v noci a napíše vám to do Home Assistanta.",
)


def meno_asistentky(profil: dict, miestnosti=(), roly=None) -> str:
    """Pravidlo má program profilu, rovnaké platí pre všetko, čo dom povie."""
    cesta = Path(__file__).resolve().parents[1] / "jadro" / "kardea" / "bin" / "kardea_domacnost.py"
    spec = importlib.util.spec_from_file_location("rd_kardea_domacnost", cesta)
    modul = sys.modules.get(spec.name)
    if modul is None:
        modul = sys.modules[spec.name] = importlib.util.module_from_spec(spec)      # dataclass hľadá svoj modul medzi načítanými
        spec.loader.exec_module(modul)
    return modul.meno_asistentky(profil, miestnosti, roly)


@dataclass(frozen=True)
class Fakty:
    verzia: str
    profil: dict                     # domacnost.json
    roly: dict                       # roly.json
    miestnosti: list                 # miestnosti.json
    moduly: list                     # výstup `kardea_moduly.py zoznam`
    navody: dict                     # id modulu -> text NAVOD.md z vydania
    ucty: tuple                      # poskytovatelia AI, prvý je hlavný
    zalohy: dict | None              # {"ulozisko", "cas", "bezi"}
    skuska: dict | None              # {"datum", "ok"}
    aktualizacie: dict               # {"nastavene", "bezpecnostne", "funkcne"}
    kanal: str                       # "zapnuty", "vypnuty" alebo "nepripraveny"
    kroky: tuple = ()                # moduly, ktoré obsluhuje vlastný krok inštalácie
    slova: tuple = ()                # na čo hlasové jednotky naozaj počúvajú
    odlozena: str = ""               # dátum, keď človek zálohu výslovne odložil
    ucty_stav: tuple = ()            # vety o účtoch AI, ktoré pri skúške neodpovedali


# --- pomocné ------------------------------------------------------------------------------

def cisty(text) -> str:
    """Meno z profilu bez znakov, ktoré by HTML, Markdown alebo šablóna Home Assistanta vykonali."""
    return " ".join(re.sub(r"[{}<>`*_\[\]|\\#\x00-\x1f]", " ", str(text)).split())


def vymenuj(veci) -> str:
    veci = list(veci)
    return " a ".join([", ".join(veci[:-1]), veci[-1]] if len(veci) > 1 else veci)


def _cast(navod: str, nadpis: str) -> str:
    m = re.search(rf"^## {re.escape(nadpis)}\s*\n(.*?)(?=^## |\Z)", navod, re.M | re.S)
    return m[1].strip() if m else ""


def _odseky(text: str) -> list:
    """Odseky a odrážky bez zalomení riadkov a bez značiek Markdownu."""
    kusy = re.split(r"\n\s*\n|\n(?=- )", text)
    return [" ".join(re.sub(r"^- ", "", k.strip()).replace("`", "").replace("**", "").split()) for k in kusy if k.strip()]


def vety_modulu(navod: str) -> list:
    """Najviac päť viet z časti „Čo to robí“."""
    vety = [v for o in _odseky(_cast(navod, "Čo to robí"))
            for v in re.split(r"(?<=[.!?])\s+(?=[A-ZÁČĎÉÍĽŇÓŠŤÚÝŽ])", o)]
    return vety[:MAX_VIET]


def povely_modulu(navod: str) -> list:
    """Vety z prvého odseku časti „Čo povedať“. Ďalšie odseky majú podmienky, tie by doklad sľúbil naprázdno."""
    odseky = _odseky(_cast(navod, "Čo povedať"))
    return re.findall(r"„[^“]+“", odseky[0])[:MAX_POVELOV] if odseky else []


def _povolene(f: Fakty) -> list:
    citlive = f.profil.get("citlive") or {}
    return [d for d in CITLIVE if citlive.get(d) is True]


def potvrdzuju(f: Fakty) -> tuple:
    """Mená ľudí, ktorí môžu potvrdiť v telefóne, a tých, ktorým na to v profile chýba telefón."""
    dalsi = set((f.profil.get("citlive") or {}).get("potvrdzuju") or ())
    ludia = [o for o in f.profil["osoby"] if o["rola"] == "vlastnik" or o["id"] in dalsi]
    return ([cisty(o["meno"]) for o in ludia if o.get("pritomnost")],
            [cisty(o["meno"]) for o in ludia if not o.get("pritomnost")])


def _tlacidlo(f: Fakty) -> bool:
    return bool(f.roly.get("potvrdenie.tlacidlo"))


def _zapnute(f: Fakty) -> dict:
    return {m["id"]: m for m in f.moduly if m["zapnuty"]}


# --- časti dokladu ------------------------------------------------------------------------

def _uvod(f: Fakty) -> list:
    meno = cisty(meno_asistentky(f.profil, f.miestnosti, f.roly))
    if f.ucty:
        rozhovor = (f"Voľný rozhovor ide cez internet na účet vašej domácnosti u poskytovateľa umelej inteligencie: "
                    f"{f.ucty[0]}.")
        if len(f.ucty) > 1:
            rozhovor += f" Keď neodpovie, skúsi sa {vymenuj(f.ucty[1:])}."
        if set(f.ucty) & set(S_PREPISOM):
            rozhovor += (" Na ten istý účet môže ísť aj vaša reč, aby sa prepísala na text. "
                         "Jednoduchý povel, ktorý napíšete, ostane doma.")
        rozhovor += "".join(f" {veta}" for veta in f.ucty_stav)
    else:
        rozhovor = "Voľný rozhovor je vypnutý, domácnosť nemá účet u žiadneho poskytovateľa umelej inteligencie."
    return [("h2", "Najprv to dôležité"), ("ul", (
        f"{meno} je umelá inteligencia. Môže sa mýliť, dôležité veci si preto overte.",
        f"Jednoduché povely, napríklad „zapni svetlo“, spracuje dom sám. {rozhovor}",
        "Modul dohľadu nenahrádza hlásič dymu, plynu ani oxidu uhoľnatého. Tie majte doma zvlášť."))]


def _moduly(f: Fakty) -> list:
    b = [("h2", "Čo dom vie")]
    zapnute = _zapnute(f)
    if "hlas" in zapnute:
        text = "Povely povedzte alebo napíšte v aplikácii Home Assistant. Otvorte v nej Assist."
        if any(m.get("satelit") for m in f.miestnosti):
            slova = " alebo ".join(f"„{cisty(s)}“" for s in f.slova)
            text += " Hlasovú jednotku v izbe najprv oslovte" + (
                f": {slova}. Iné oslovenie zapnete v Home Assistante na stránke jednotky." if slova else
                f". V nastavení domácnosti je zapísané oslovenie „{cisty(f.profil['asistentka']['budiace_slovo'])}“.")
        b.append(("p", text))
    for m in zapnute.values():
        navod = f.navody.get(m["id"], "")
        b += [("h3", cisty(m["nazov"])), ("p", " ".join(vety_modulu(navod) or [cisty(m["popis"])]))]
        if povely_modulu(navod):
            b.append(("p", "Skúste povedať: " + " ".join(povely_modulu(navod))))
    if not zapnute:
        b.append(("p", "Zatiaľ nie je zapnutý žiadny modul. Zariadenia ovládate v aplikácii Home Assistant."))
    chybaju = [MENA_MODULOV.get(i, i) for i, ano in f.profil["moduly"].items()
               if ano and i != "kanal" and i not in f.kroky and i not in {m["id"] for m in f.moduly}]
    if chybaju:
        b.append(("p", f"V nastavení máte zapnuté aj toto: {vymenuj(chybaju)}. Táto verzia to ešte nemá."))
    return b


def _vypnute(f: Fakty) -> list:
    vypnute = [m for m in f.moduly if not m["zapnuty"]]
    if not vypnute:
        return [("h2", "Čo je vypnuté"), ("p", "Všetky moduly, ktoré táto verzia má, sú zapnuté. Každý sa dá vypnúť, "
                                               "povedzte to agentovi.")]
    return [("h2", "Čo je vypnuté a ako to zapnúť"),
            ("ul", tuple(f"{cisty(m['nazov'])}: {cisty(m['popis'])} Zapne to `bin/domov modul zapni {m['id']}` a potom "
                         f"`bin/domov sprav 09-moduly`{' a `bin/domov sprav 10-agenti`' if m['id'] == 'agenti' else ''}."
                         for m in vypnute)),
            ("p", "Stačí to povedať agentovi, príkazy napíše za vás.")]


def _ziadosti(f: Fakty) -> list:
    b, povolene = [("h2", "O čo smie hlas len požiadať")], _povolene(f)
    if povolene:
        b += [("p", "Toto dom na povel nikdy neurobí hneď. Pošle žiadosť a minútu čaká, či ju človek potvrdí:"),
              ("ul", tuple(CITLIVE[d][0] for d in povolene))]
        mozu, bez_telefonu = potvrdzuju(f)
        if mozu:
            b.append(("p", f"Potvrdiť to môže v telefóne: {vymenuj(mozu)}. Treba na to vlastný účet v Home Assistante a "
                           f"jeho aplikáciu v telefóne."))
        if _tlacidlo(f):
            b.append(("p", "Potvrdiť sa dá aj tlačidlom vnútri domu."))
        if not mozu and not _tlacidlo(f):
            b.append(("p", "Zatiaľ to nemá kto potvrdiť, preto dom žiadosť neprijme. Povedzte agentovi, kto to má byť."))
        if bez_telefonu:
            b.append(("p", f"V nastavení nemá telefón: {vymenuj(bez_telefonu)}. V telefóne preto potvrdiť nemôže."))
        hned = [CITLIVE[d][1] for d in povolene if CITLIVE[d][1]]
        if "brany" in povolene and f.profil["citlive"].get("brany_s_ochranou"):
            hned.append("zatvoriť bránu, ktorá sa pred prekážkou sama zastaví")
        if hned:
            b.append(("p", f"Bez potvrdenia ide {vymenuj(hned)}."))
    zakazane = [CITLIVE[d][0] for d in CITLIVE if d not in povolene]
    if zakazane:
        b += [("p", "O toto hlas požiadať nesmie, lebo to nie je povolené:"), ("ul", tuple(zakazane)),
              ("p", "Povoliť to môže správca domácnosti. Povie to agentovi.")]
    return b + [("p", "Plyn sa hlasom otvoriť nedá nikdy. Dvere musia ísť zvnútra otvoriť rukou, aj bez telefónu a "
                      "elektriny.")]


def _zalohy(f: Fakty) -> list:
    b = [("h2", "Zálohy")]
    if not f.zalohy and f.odlozena:
        return b + [("p", f"Zálohu ste {f.odlozena} odložili, domácnosť sa preto nezálohuje. Keby sa pokazil disk alebo počítač, "
                          "prídete o jej nastavenie, pamäť aj heslá v trezore a domácnosť by ste stavali odznova."),
                    ("p", "Keď budete mať iný disk, sieťový disk alebo USB disk, povedzte agentovi, kam má zálohy ukladať. "
                          "Začne príkazom `bin/domov zalohy pokracovat`.")]
    if not f.zalohy:
        return b + [("p", "Domácnosť sa zatiaľ nezálohuje. Povedzte agentovi, kam má zálohy ukladať: na iný disk, na "
                          "sieťový disk alebo na USB disk.")]
    kde = cisty(f.zalohy["ulozisko"])
    b.append(("p", f"Domácnosť sa zálohuje každý deň o {f.zalohy['cas']}. Zálohy nájdete v Proxmoxe v úložisku „{kde}“."
              if f.zalohy["bezi"] else
              f"Miesto zálohy je vybrané, úložisko „{kde}“. Denná záloha ešte nie je zapnutá, povedzte to agentovi."))
    if not f.skuska:
        b.append(("p", "Obnova zo zálohy ešte nebola vyskúšaná. Agent ju vyskúša príkazom `bin/domov skus-obnovu`."))
    elif f.skuska["ok"]:
        b.append(("p", f"Obnova bola naposledy vyskúšaná {f.skuska['datum']} a prešla. Skúšala sa časť s údajmi a heslami "
                       f"domácnosti, nie Home Assistant. Skúšku zopakujte aspoň raz za 90 dní."))
    else:
        b.append(("p", f"Posledná skúška obnovy {f.skuska['datum']} neprešla. Povedzte agentovi, nech nájde príčinu a "
                       f"skúšku zopakuje."))
    return b + [("p", "Kto má zálohu, dostane sa aj k heslám domácnosti. Chráňte ju ako kľúč od domu.")]


def _mimo_pocitaca(f: Fakty) -> list:
    veci = ["obnovovací kód trezora a obnovovací kód domácnosti, najlepšie vytlačené", "heslo správcu Proxmoxu"]
    if f.zalohy:
        veci.append("prihlásenie k miestu, kde sú zálohy")
    veci += ["kópiu súboru `/etc/redimo-domov/instalacia.json`, ak ho váš počítač má", "tento doklad"]
    return [("h2", "Čo mať uložené mimo počítača"), ("ul", tuple(veci)),
            ("p", "Obnovovacie kódy nemá nikto okrem vás, ani Redimo. Do tohto dokladu ich nepíšte.")]


def _aktualizacie(f: Fakty) -> list:
    a, b = f.aktualizacie, [("h2", "Aktualizácie")]
    if not a["nastavene"]:
        b.append(("p", "Domácnosť sa zatiaľ sama neaktualizuje, aktualizácie ešte nie sú nastavené. Keď budú, platí toto:"))
    else:
        stav = [f"{co} sa inštalujú samy." if a[druh] else f"{co} sú vypnuté."
                for druh, co in (("bezpecnostne", "Bezpečnostné opravy"), ("funkcne", "Bežné aktualizácie"))]
        b.append(("p", " ".join(stav) + (" O chystanej inštalácii vám dom vopred napíše, ak Home Assistant odpovedá."
                                         if a["bezpecnostne"] or a["funkcne"] else "")))
    return b + [("ul", (
        "Odložiť bežné aktualizácie o týždeň: `bin/domov aktualizacie odlozit 7`",
        "Odložiť bezpečnostné opravy o týždeň: `bin/domov aktualizacie odlozit 7 bezpecnostne`",
        "Vypnúť bežné aktualizácie: `bin/domov aktualizacie funkcne vypnut`",
        "Vypnúť bezpečnostné opravy: `bin/domov aktualizacie bezpecnostne vypnut`",
        "Vrátiť sa na predošlú verziu: `bin/domov vrat`")),
        ("p", "Dôvod nikomu hovoriť nemusíte. Zapnete ich rovnako, len namiesto „vypnut“ napíšte „zapnut“.")]


def _pomoc(f: Fakty) -> list:
    podpora = {
        "zapnuty": "Máte zapnuté spojenie s podporou Redima. Agent pripraví otázku a odíde, až keď ju schválite.",
        "vypnuty": "Spojenie s podporou Redima je vypnuté. Zapne ho `bin/domov suhlas kanal ano`. Domácnosť funguje rovnako aj bez neho.",
        "nepripraveny": "Spojenie s podporou Redima táto verzia ešte nemá.",
    }[f.kanal]
    return [("h2", "Keď niečo nejde"), ("ul", (
        "Povedzte agentovi, čo sa stalo. Kontrolu celej domácnosti spustí príkaz `bin/domov over`, ku každému problému "
        "napíše aj radu.",
        "Príkazy sa píšu v Proxmoxe: vľavo vyberte svoj počítač, potom Shell, a najprv napíšte `cd /opt/redimo-domov`.",
        "Domácnosť sa skontroluje aj sama, raz za noc. Keď niečo nejde dva dni po sebe, napíše vám to do Home Assistanta. "
        "Keď nejde celý počítač alebo Home Assistant, napísať to nemôže.",
        podpora))]


def doklad(f: Fakty) -> list:
    """Bloky dokladu: (druh, text) alebo (druh, položky)."""
    return [("h1", "Vaša domácnosť: čo vie a ako s ňou žiť"),
            ("p", f"{cisty(f.profil['nazov'])}. Verzia Redimo Domov {cisty(f.verzia)}."),
            *_uvod(f), *_moduly(f), *_vypnute(f), *_ziadosti(f), *_zalohy(f), *_mimo_pocitaca(f), *_aktualizacie(f),
            ("h2", "Keď agent skončí, odoberte mu prístup"),
            ("p", "Agent, ktorý domácnosť inštaloval, má od vášho počítača kľúč. Kým ho má, dom nie je odovzdaný. Zoberte mu "
                  "ho:"),
            ("ol", ODOBRATIE),
            ("p", "Ak sa na počítač prihlasujete vlastným kľúčom, jeho riadok nechajte. `bin/domov pristup` ukáže, kto má "
                  "prístup, a `bin/domov pristup moj` s odtlačkom kľúča potvrdí, že je váš."),
            ("p", "Kontrola pozná kľúče, účty s právami správcu a tokeny Proxmoxu. Nevidí, kto pozná heslo správcu, ani program "
                  "na ovládanie počítača na diaľku. Ak ste taký program pri inštalácii dovolili alebo ste v routeri otvorili "
                  f"port k počítaču, zrušte to sami. {HRANICA}"), *_pomoc(f)]


# --- výstup -------------------------------------------------------------------------------

def markdown(bloky: list) -> str:
    kusy = []
    for druh, obsah in bloky:
        if druh in ("ul", "ol"):
            kusy.append("\n".join(f"{'-' if druh == 'ul' else f'{i}.'} {x}" for i, x in enumerate(obsah, 1)))
        else:
            kusy.append({"h1": "# ", "h2": "## ", "h3": "### ", "p": ""}[druh] + obsah)
    return "\n\n".join(kusy) + "\n"


STYL = """
:root { color-scheme: light; }
body { margin: 0; background: #fff; color: #1b2a33; font: 1.0625rem/1.6 system-ui, sans-serif; }
main { max-width: 42rem; margin: 0 auto; padding: 1.5rem 1.25rem 3rem; }
h1, h2, h3 { color: #0d6ba0; line-height: 1.25; break-after: avoid; }
h1 { font-size: 1.75rem; border-left: .5rem solid #12b0c4; padding-left: .75rem; }
h2 { font-size: 1.35rem; margin-top: 2.25rem; border-bottom: .1875rem solid #12b0c4; padding-bottom: .25rem; }
h3 { font-size: 1.1rem; margin-bottom: 0; }
h3 + p { margin-top: .25rem; }
li { margin: .4rem 0; break-inside: avoid; }
code { background: #eef7fa; color: #1b2a33; padding: .1rem .3rem; border-radius: .25rem; overflow-wrap: anywhere; }
@media print { body { font-size: 11pt; } main { max-width: none; padding: 0; } @page { margin: 18mm; } }
"""


def _znacky(text: str) -> str:
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", _html.escape(text, quote=False))


def html(bloky: list) -> str:
    telo = []
    for druh, obsah in bloky:
        if druh in ("ul", "ol"):
            obsah = "\n" + "".join(f"<li>{_znacky(x)}</li>\n" for x in obsah)
        else:
            obsah = _znacky(obsah)
        telo.append(f"<{druh}>{obsah}</{druh}>")
    titulok = _html.escape(next(o for d, o in bloky if d == "h1"))
    return ('<!doctype html>\n<html lang="sk">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{titulok}</title>\n<style>{STYL}</style>\n</head>\n<body>\n<main>\n"
            + "\n".join(telo) + "\n</main>\n</body>\n</html>\n")


def karticka(sablona: str, f: Fakty) -> str:
    """Kartička pre hostí s menom, ktoré si domácnosť zvolila."""
    return sablona.replace(ASISTENTKA_V_SABLONE, _html.escape(cisty(meno_asistentky(f.profil, f.miestnosti, f.roly))))


# --- skúška s človekom ----------------------------------------------------------------------

TREBA_ANO = 3


def _veta_svetlo(f: Fakty) -> str:
    """Skúšobná veta s izbou, v ktorej má domácnosť svetlo. Bez nej si izbu doplní človek."""
    for m in f.miestnosti:
        if f.roly.get(f"svetla.{m['id']}"):
            return f"„Zapni svetlo {cisty(m['kde'])}.“"
    return "„Zapni svetlo“ a pridajte izbu, v ktorej ho máte."


def navrhy(f: Fakty) -> dict:
    """Veci na vyskúšanie podľa zapnutých modulov, najdôležitejšie prvé: id -> čo urobiť a čo sa má stať."""
    zapnute, v = _zapnute(f), {}
    if "hlas" in zapnute:
        veta = _veta_svetlo(f)
        v["povel"] = (f"V aplikácii Home Assistant otvorte Assist a povedzte alebo napíšte: {veta} "
                      f"Svetlo sa má rozsvietiť.")
        # Reč môže prepisovať poskytovateľ cez internet, preto sa tu povel píše.
        v["bez-internetu"] = ("Odpojte z routera kábel, ktorým prichádza internet. Telefón nechajte na domácej Wi-Fi. "
                              f"V Assist napíšte: {veta} Svetlo sa má rozsvietiť aj teraz. Potom kábel zapojte späť.")
    if "budik" in zapnute:
        v["budik"] = "Nastavte budík o päť minút a počkajte. Má zazvoniť."
    if "hlas" in zapnute and _povolene(f) and potvrdzuju(f)[0]:
        v["potvrdenie"] = (f"Povedzte alebo napíšte: „{CITLIVE[_povolene(f)[0]][2]}“ Do telefónu má prísť žiadosť. "
                           f"Ťuknite na Zamietnuť. Nič sa nemá zmeniť.")
    if "svetla" in zapnute:
        v["zhasni"] = "Rozsvieťte dve svetlá a povedzte alebo napíšte: „Zhasni všetky svetlá.“ Majú zhasnúť."
    if "hlas" in zapnute:
        v["ticho"] = ("Povedzte alebo napíšte: „Zapni tichý režim.“ Dom má odpovedať, že ho zapol. Potom ho vypnite: "
                      "„Už hovor zase nahlas.“")
    v["aplikacia"] = "V aplikácii Home Assistant zapnite a vypnite jedno zariadenie. Má poslúchnuť."
    v["aplikacia-bez-internetu"] = ("Odpojte z routera kábel, ktorým prichádza internet. Telefón nechajte na domácej Wi-Fi a v "
                                    "aplikácii zapnite jedno zariadenie. Má poslúchnuť. Potom kábel zapojte späť.")
    v["doklad"] = "Prečítajte si doklad o odovzdaní. Má sedieť s vaším domom a máte mu rozumieť."
    return v
