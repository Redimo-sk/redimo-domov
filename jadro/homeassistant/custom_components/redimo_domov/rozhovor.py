"""Miestne odpovede pred rozhovorom s modelom. Súkromný obsah patrí iba prihlásenému príjemcovi."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import timedelta

from . import svet
from .triedenie import NUDZA, _norm, vola_o_pomoc

ODKAZY = "sensor.redimo_domov_odkazy"
NASTAVENIE = "sensor.redimo_domov_rozhovor"
DENNIK = "sensor.redimo_domov_samokontrola"
STROJE = "sensor.redimo_domov_spotrebice"
NEVIEM = "Teraz to neviem spoľahlivo overiť. Skúste to, prosím, neskôr."
TELEFON = "Obsah je súkromný. Vo svojom telefóne napíšte prehraj odkaz."
CITAJ = {"prehraj odkaz", "precitaj odkaz", "prehraj mi odkaz", "mam odkaz", "precitaj mi odkaz"}
VOLBY = {"zapni upozornenie na odkazy": True, "vypni upozornenie na odkazy": False}
SLOVA = set("zapni vypni zhasni rozsviet zasviet svetlo svetla kurenie budik hudbu pocasie cas teplota otvor zatvor rolety".split())
TEMY = {"svetl": "svetlá", "kureni": "kúrenie", "pocasi": "počasie", "budik": "budík", "prack": "práčka",
        "hudb": "hudba", "kalendar": "kalendár", "teplot": "teplota", "rolet": "rolety"}
MINULOST = re.compile(r"(kolkokrat|kedy|preco) (?:sa )?(?:(dnes|vcera|predvcerom|vcera vecer|naposledy) )?"
                      r"(?:sa )?(pralo|kurilo|susilo|umyval riad|vysavalo)(?: (dnes|vcera|predvcerom|vcera vecer|naposledy))?")
_LOGGER = logging.getLogger(__name__)


def slova(text):
    return " ".join(re.findall(r"\w+", _norm(text)))


def vybavi_doma(text):
    """Odkaz, jeho prečítanie, upozornenie na odkazy a želanie pre agenta vybavia miestne odpovede. K modelu nejdú ani na posúdenie."""
    veta = slova(text[:4096])
    return bool(re.match(r"^odkaz(?:te)?\b", veta) or veta in CITAJ or veta in VOLBY or re.search(r"\bagent(?:ovi|a)\b", veta))


def den(teraz):
    return (teraz - timedelta(hours=4)).date()


def odpoved(zhoda, casy, teraz, podrobne):
    co, pred, vec, za = zhoda.groups()
    kedy = pred or za or ("dnes" if co == "kolkokrat" else "naposledy")
    if co == "preco":
        return "Zo záznamu o priebehu neviem zistiť dôvod."
    zaciatok = teraz.replace(hour=4, minute=0, second=0, microsecond=0) - timedelta(
        days=(teraz.hour < 4) + {"vcera": 1, "vcera vecer": 1, "predvcerom": 2}.get(kedy, 0))
    od = zaciatok.replace(hour=18) if kedy == "vcera vecer" else zaciatok
    do = zaciatok + timedelta(days=1)
    vyber = [t for t in casy if t <= teraz.timestamp() and (kedy == "naposledy" or od.timestamp() <= t < do.timestamp())]
    if not vyber:
        return "V dostupných záznamoch som takú udalosť nenašla."
    if co == "kolkokrat":
        return f"Počet v dostupných záznamoch je {len(vyber)}."
    if not podrobne:
        return "Presný čas môžem ukázať len oprávnenému dospelému v telefóne."
    k = teraz.fromtimestamp(max(vyber), teraz.tzinfo)
    return f"Posledný záznam je z {k.day}. {k.month}. o {k:%H:%M}."


class Prehlad:
    """Medzi dvomi osloveniami ostanú v pamäti len krátkodobé odtlačky, na disku denné súčty."""
    def __init__(self, dni):
        self.dni, self.chyby, self.povely = dni, {}, {}

    def zapis(self, dnes, cas, veta, chyba, ciele=()):
        d = self.dni.setdefault(dnes, {"osloveni": 0, "chyby": 0, "znova": 0, "spat": 0, "priklady": {}})
        for stary in sorted(self.dni)[:-7]:
            del self.dni[stary]
        d["osloveni"] += 1
        kluc = hash(veta)
        znova = bool(veta and cas - self.chyby.pop(kluc, -1000) <= 120)
        spat = False
        for ciel, stav in ciele:
            kedy, pred = self.povely.get(ciel, (-1000, None))
            spat |= cas - kedy <= 600 and stav != pred
            self.povely[ciel] = cas, stav
        if chyba and not ciele and veta:
            self.chyby[kluc] = cas
        for mapa in (self.chyby, self.povely):
            while len(mapa) > 128:
                del mapa[next(iter(mapa))]
        druh = "spat" if spat else "znova" if znova else "chyby" if chyba and not ciele else None
        if druh:
            d[druh] += 1
            priklad = " ".join([s for s in veta.split() if s in SLOVA][:4])
            p = d["priklady"]
            if priklad and (priklad in p or len(p) < 12):
                p[priklad] = p.get(priklad, 0) + 1

    def veta(self, dnes):
        d = self.dni.get(dnes)
        if not d:
            return "Počet oslovení je nula. Zatiaľ nemám čo vyhodnotiť."
        priklady = sorted(d["priklady"], key=d["priklady"].get, reverse=True)[:3]
        return (f"Počet oslovení {d['osloveni']}, nepochopení {d['chyby']}, opakovaní {d['znova']}, "
                f"vrátených povelov {d['spat']}." + (" Príklady: " + ", ".join(priklady) + "." if priklady else ""))


class Rozhovor:
    def __init__(self, dom, sklad, data, teraz):
        self.dom, self.hass, self.sklad, self.data, self.teraz = dom, dom.hass, sklad, data, teraz
        self.zamok = asyncio.Lock()
        self.prehlad = Prehlad(data.setdefault("dni", {}))

    def stav(self, eid):
        s = self.hass.states.get(eid)
        return s if s and s.state not in ("unknown", "unavailable") else None

    def nastavenie(self, pole):
        s = self.stav(NASTAVENIE)
        return s.attributes.get(pole) if s else None

    def uloz(self):
        self.sklad.async_delay_save(lambda: self.data, 2)

    async def zapis(self, **zmeny):
        await self.sklad.async_save({**self.data, **zmeny})
        self.data.update(zmeny)

    def clen(self, osoba):
        c = self.dom.clenovia.podla_cisla(osoba) if osoba and self.dom.clenovia else None
        return c if c and c["uloha"] != "host" and self.dom.clenovia.je_platny(c) else None

    def prijemca(self, komu):
        s = self.stav(ODKAZY)
        profily = [k for k, mena in s.attributes["mena"].items() if komu in map(slova, mena)]
        ludia = [c["osoba"] for c in self.dom.clenovia.clenovia() if c["profil"] in profily and self.clen(c["osoba"])]
        return ludia[0] if len(ludia) == len(profily) == 1 else None

    def vyber(self, osoba):
        return [r for r in self.data.get("rad", []) if r["komu"] == osoba and r["do"] > self.teraz().timestamp()]

    async def odkaz(self, zhoda, osoba, veta):
        if zhoda:
            komu, text = zhoda.groups()
            if any(vola_o_pomoc(cast.strip()) for cast in re.split(r"[,!.?]", text[:4096])):
                return NUDZA
        if not self.stav(ODKAZY):
            return "Odkazy nie sú zapnuté."
        async with self.zamok:
            teraz = int(self.teraz().timestamp())
            rad = self.data.get("rad", [])
            if zhoda:
                ciel = self.prijemca(slova(komu))
                if not ciel:
                    return "Príjemcu nepoznám jednoznačne. Skúste meno z profilu domácnosti."
                if not text.strip() or len(text) > 800 or len(rad) >= 100:
                    return "Odkaz som neuložila. Prijmem najviac 100 odkazov do 800 znakov."
                await self.zapis(rad=[*rad, {"komu": ciel, "text": text, "do": teraz + 30 * 86400, "pokus": 0, "po": 0}])
                return "Odkaz som uložila na 30 dní."
            if not self.clen(osoba):
                return TELEFON
            if veta in VOLBY:
                suhlasy = set(self.data.get("prichod", []))
                (suhlasy.add if VOLBY[veta] else suhlasy.discard)(osoba)
                await self.zapis(prichod=sorted(suhlasy))
                return "Upozornenie pri príchode je zapnuté." if VOLBY[veta] else "Upozornenie je vypnuté."
            stare = set(self.data.get("vyprsali", []))
            if osoba in stare or any(r["komu"] == osoba and r["do"] <= teraz for r in rad):
                await self.zapis(vyprsali=sorted(stare - {osoba}), rad=[
                    r for r in rad if r["komu"] != osoba or r["do"] > teraz])
                return "Platnosť staršieho odkazu vypršala. Jeho obsah som vymazala."
            moje = self.vyber(osoba)
            if not moje:
                return "Nečaká na vás žiadny odkaz."
            # Odobratie je trvalé ešte pred odpoveďou. Ani dve súbežné otázky nedostanú ten istý text.
            await self.zapis(rad=[r for r in rad if r is not moje[0]])
            return "Odkaz bez overeného podpisu: „" + moje[0]["text"] + "“"

    async def upozorni(self, _):
        async with self.zamok:
            teraz = int(self.teraz().timestamp())
            rad = self.data.get("rad", [])
            stare = {r["komu"] for r in rad if r["do"] <= teraz}
            if stare:
                rad = [r for r in rad if r["do"] > teraz]
                await self.zapis(rad=rad, vyprsali=sorted(stare.union(self.data.get("vyprsali", [])))[:256])
            s = self.stav(ODKAZY)
            if not rad or not s or s.attributes.get("pokoj") is not True:
                return
            def trva(eid, stav):
                x = self.stav(eid) if eid else None
                return x and x.state == stav and teraz - x.last_changed.timestamp() >= 120

            izba = next((i for i, snimace in s.attributes["izby"].items() if any(trva(e, "on") for e in snimace)), None)
            if not izba:
                return
            for r in rad:
                if r["pokus"] >= 3 or r["po"] > teraz or r["komu"] not in self.data.get("prichod", []):
                    continue
                c = self.clen(r["komu"])
                if c and any(o.id == c["profil"] and trva(o.entita, "home") for o in self.dom.clenovia.nastavenie.ludia):
                    novy = {**r, "pokus": r["pokus"] + 1, "po": teraz + 600}
                    await self.zapis(rad=[novy if x is r else x for x in rad])
                    break
            else:
                return
        if await self.dom.vybavenie.povedz(izba, "Čaká súkromný odkaz. Pozrite sa do telefónu.", len_nahlas=True):
            async with self.zamok:
                await self.zapis(rad=[{**x, "pokus": 3} if x is novy else x for x in self.data["rad"]])

    def zmena(self, udalost):
        """Len potvrdený koniec programu alebo skutočný začiatok kúrenia, nie nastavená teplota."""
        d = udalost.data
        eid, pred, po = d["entity_id"], d["old_state"], d["new_state"]
        if not po or not pred or not self.stav(DENNIK):
            return
        if eid == STROJE:
            for kluc, vec in (("pracka", "pralo"), ("susicka", "susilo"), ("umyvacka", "umyval riad")):
                stav = (po.attributes.get("stroje") or {}).get(kluc) or {}
                if stav.get("koniec") and not stav.get("po_vypadku"):
                    self.udalost(vec, stav["koniec"])
        elif eid == self.nastavenie("kotol"):
            def kuri(s):
                return s.attributes.get("hvac_action") if eid.startswith("climate.") else s.state
            if kuri(pred) in ("off", "idle") and kuri(po) in ("on", "heating"):
                self.udalost("kurilo", int(po.last_updated.timestamp()))
        elif eid == self.nastavenie("vysavac") and pred.state in ("idle", "docked") and po.state == "cleaning":
            self.udalost("vysavalo", int(po.last_changed.timestamp()))

    def udalost(self, vec, cas):
        teraz = self.teraz().timestamp()
        casy = self.data.setdefault("historia", {}).setdefault(vec, [])
        if type(cas) in (float, int) and teraz - 8 * 86400 < cas <= teraz and cas not in casy:
            self.data["historia"][vec] = sorted([t for t in casy if t > teraz - 8 * 86400] + [cas])[-512:]
            self.uloz()

    def statistika(self, veta, chyba, ciele):
        if self.nastavenie("vyhodnotenie_hlasu") is True and self.stav(DENNIK):
            teraz = self.teraz()
            self.prehlad.zapis(str(teraz.date()), teraz.timestamp(), veta, chyba, ciele)
            self.uloz()

    async def vysledok(self, kluc, cislo, stav):
        if self.nastavenie("vysledky_zelani") is not True or stav not in ("schvaleny", "zamietnuty"):
            return
        async with self.zamok:
            autori = self.data.get("autori", {})
            c = self.clen(autori.get(kluc))
            if not c:
                return
            vysledok = "schválený" if stav == "schvaleny" else "zamietnutý"
            veta = f"Návrh číslo {cislo} k vášmu želaniu bol {vysledok}."
            for telefon in self.dom.clenovia.telefony(c):
                if await self.dom.vybavenie._posli(telefon, veta):
                    await self.zapis(autori={k: v for k, v in autori.items() if k != kluc})
                    return

    async def zelanie(self, text, osoba):
        from uuid import uuid4
        kluc = uuid4().hex[:20] if self.nastavenie("vysledky_zelani") is True and self.clen(osoba) else ""
        data = {"text": text, "znacka": kluc}
        vysledok = await self.hass.services.async_call("script", "redimo_domov_agenti_zapis", data,
                                                       blocking=True, return_response=True)
        if kluc and vysledok.get("nove") is True:
            async with self.zamok:
                autori = list(self.data.get("autori", {}).items())[-255:]
                await self.zapis(autori={**dict(autori), kluc: osoba})
        return "Želanie som zapísala. Vybaví sa až po schválení." if vysledok.get("nove") else vysledok["veta"]

    async def vybav(self, text, osoba=None):
        veta = slova(text[:4096])
        zhoda = re.fullmatch(r"\s*odk[áa][žz](?:te)?\s+([^,\s]+)[, ]+\s*(?:(?:že|ze)\s+)?(.+)", text, re.I | re.S)
        if (zhoda and slova(zhoda[1]) != "agentovi") or veta in CITAJ or veta in VOLBY:
            return await self.odkaz(zhoda, osoba, veta)
        if re.match(r"^odkaz(?:te)?\b", veta) and not re.match(r"^odkaz(?:te)? agentovi\b", veta):
            return "Komu mám odovzdať odkaz? Skúste odkáž, meno a celý odkaz."
        if m := re.fullmatch(r"(?:(?:povedz(?:te)?|odk[áa][žz](?:te)?|zapíš(?:te)?) agentovi|"
                             r"(?:zapíš(?:te)?|poznač(?:te)?) pre agenta|(?:chcem|chceme|chcel by som|chcela by som) od agenta|"
                             r"(?:nové )?želanie pre agenta)[, ]+\s*(?:(?:že|ze) )?(.+)",
                             text, re.I | re.S):
            if len(m[1]) > 800 or re.search(r"\b(?:hesl\w*|pin\w*|kod\w*|password\w*|puk)\b", slova(m[1])):
                return "Nič som nezapísala. Skúste najviac 800 znakov bez hesla alebo kódu."
            if self.stav("script.redimo_domov_agenti_zapis"):
                return await self.zelanie(m[1], osoba)
        c = self.clen(osoba)
        if veta in ("ako mi rozumies", "ako fungoval hlas", "problemy s hlasom", "ako vcera fungoval hlas"):
            if not c or c["uloha"] != "vlastnik":
                return "Prehľad hlasu si môže pozrieť vlastník v telefóne."
            if not self.stav(DENNIK) or self.nastavenie("vyhodnotenie_hlasu") is not True:
                return "Vyhodnotenie hlasu nie je zapnuté."
            return self.prehlad.veta(str(self.teraz().date() - timedelta(days=int("vcera" in veta))))
        if veta in ("co sme riesili", "o com sme sa rozpravali", "co sme naposledy riesili"):
            if not c or self.nastavenie("temy_rozhovorov") is not True:
                return "Tému môžem pripomenúť len v telefóne po súhlase."
            return self.data.get("temy", {}).get(osoba, "Poslednú tému nepoznám.")
        if m := MINULOST.fullmatch(veta):
            if not self.stav(DENNIK):
                return NEVIEM
            casy = self.data.get("historia", {}).get(m[3], [])
            teraz = self.teraz()
            podrobne = c and c["uloha"] in ("vlastnik", "dospely") and self.dom.clenovia.smie(c, "ludia")
            return odpoved(m, [t for t in casy if t > teraz.timestamp() - 8 * 86400], teraz, podrobne)
        if c and self.nastavenie("temy_rozhovorov") is True:
            tema = next((nazov for koren, nazov in TEMY.items() if re.search(r"\b" + koren, veta)), None)
            if tema:
                self.data.setdefault("temy", {})[osoba] = "Posledná známa téma je " + tema + "."
                self.uloz()
        return None


async def miestne(dom, text, osoba=None, *, kanal="", divak=None, izba=None):
    """Ani pri poruche úložiska nesmie nadiktovaný odkaz prepadnúť k modelu."""
    try:
        if filmy := getattr(dom, "filmy", None):
            if (veta := filmy.odpoved(text, divak or osoba, kanal)) is not None:
                return veta
        if rozhovor := getattr(dom, "rozhovor", None):
            if otazka := svet.tema(text):
                return await svet.odpoved(rozhovor, otazka, izba)
            async with asyncio.timeout(6 if slova(text[:12]).startswith("preco") else 1.4):
                return await rozhovor.vybav(text, osoba)
        if re.match(r"^odkaz(?:te)? (?!agentovi\b)", slova(text)) or slova(text) in CITAJ:
            return NEVIEM
    except Exception as e:
        _LOGGER.warning("Miestna odpoveď zlyhala (%s)", type(e).__name__)
        return NEVIEM
    return None


async def spusti(dom):
    from homeassistant.core import callback
    from homeassistant.helpers.event import async_track_time_interval
    from homeassistant.helpers.storage import Store
    from homeassistant.util import dt
    sklad = Store(dom.hass, 1, "redimo_domov_rozhovor", private=True)
    r = Rozhovor(dom, sklad, await sklad.async_load() or {}, dt.now)
    dom.rozhovor = r

    @callback
    def zmena(udalost):
        r.zmena(udalost)

    dom.hass.bus.async_listen("state_changed", zmena)
    async_track_time_interval(dom.hass, r.upozorni, timedelta(minutes=1))

    from .filmy import Filmy
    dom.filmy = Filmy(dom, dt.now, Store(dom.hass, 1, "redimo_domov_filmy", private=True))
    async_track_time_interval(dom.hass, dom.filmy.obnov, timedelta(minutes=1))
