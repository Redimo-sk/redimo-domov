#!/usr/bin/env python3
"""Členovia domácnosti na stroji mozog: návrh zmeny, jej potvrdenie v aplikácii Home Assistant a podpis (docs/CLENOVIA.md).

  clenovia.py zaloz      v konzole stroja mozog: zakladacia listina a obnovovací kód domácnosti
  clenovia.py obnov      v konzole: obnovovací kód vráti prístup správcovi, napríklad na novom počítači
  clenovia.py sluzba     spojenie s Home Assistantom, spúšťa ju redimo-domov-clenovia.service
  clenovia.py stav       kód 0, keď je domácnosť založená; pýta sa krok 06-domacnost

O právach rozhoduje `clenstvo.py`, kľúče domu drží `podpisovac.py`. Podpíše sa len listina, ktorú človek práve potvrdil vo
svojom telefóne: návrh žije päť minút v pamäti, platí na jeden raz a len pre toho, komu patrí. Reštart ho zruší.
S Home Assistantom hovorí služba svojím odchádzajúcim spojením, preto nepočúva na žiadnom porte.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import re
import secrets
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

if __package__ in (None, ""):               # spustené ako súbor, balík je o priečinok vyššie
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from siet import clenstvo as cl
from siet import podpisovac as po
from siet import skupina as sk
from siet import zapis
from siet.sluzba_siet import databaza, zapis_naraz
from siet.zapis import ChybaSiete, proto

POUZIVATEL = "redimo-clenovia"
SOKET = "/run/redimo-podpisovac/soket"
STAV = "/var/lib/redimo-clenovia/stav.json"
SKUPINA_ZIADOST = "/run/redimo-clenovia/skupina"        # podľa neho správca stroja zapne alebo uprace službu skupiny
ZARIADENIA = "/run/redimo-clenovia/zariadenia"          # podľa neho správca stroja zaradí nové zariadenia do modulov
PROGRAM_SKUPINY = Path("/opt/redimo-siet/jadro/siet/skupina.py")        # je tu, až keď krok 14-siet nasadil sieť
NA_POTVRDENIE = timedelta(minutes=5)
KOD_CAKA = timedelta(minutes=15)            # dokedy treba odpísaný kód potvrdiť
TIK, PAUZA = 10, 10                         # sekúnd medzi pohľadmi do databázy a medzi pokusmi o spojenie
ULOHY = {"vlastnik": "správca", "dospely": "dospelý", "dieta": "dieťa", "host": "hosť", "technik": "technik"}
PRAVO = {"ovladat": "ovládať zariadenia", "vidiet": "vidieť stav domu", "kurenie": "kúrenie", "kamery": "kamery",
         "budik": "budík", "citlive": "zámky, brány a alarm", "zariadenia": "nastaviť zariadenia", "plan": "plán domu",
         "rutiny": "rutiny", "dom": "opravy domu"}
NEPLATI = "Táto žiadosť už neplatí. Zadajte zmenu znova."
INY_POCITAC = ("Kľúč domu tohto človeka je na inom počítači, tu sa podpísať nedá. V konzole stroja mozog zadajte "
               "domov-clenovia obnov a prepíšte papierový obnovovací kód domácnosti.")
BEZ_SIETE = "Sieť domácností ešte nebeží, domy by sa nemali ako spojiť. Povedzte agentovi, nech spustí krok 14-siet."
VLASTNY_KLUC = "Tento človek má vlastný prístupový kľúč, zmenu potvrdí ním na adrese domácnosti, nie v aplikácii Home Assistant."

_OSOBY = proto._vzor(r"[a-z0-9_]{2,24}")
_UCET = proto._vzor(r"[A-Za-z0-9_-]{1,64}")
_TELEFONY = proto._zoznam(0, 10, zapis._riadok(200))
_CLEN = {"uloha": cl._CLENSTVO["uloha"], "miestnosti": cl._CLENSTVO["miestnosti"], "od": cl._CLENSTVO["od"],
         "do": cl._CLENSTVO["do"], "prava": cl._CLENSTVO["prava"]}
# Čo smie prísť z formulárov Home Assistanta: presné polia každej zmeny.
ZMENY = {
    "pridaj": {"profil": proto._null(_OSOBY), "meno": zapis._riadok(80), "ucet": proto._null(_UCET), **_CLEN},
    "uprav": {"osoba": cl.OSOBA, **_CLEN},
    "pozastav": {"osoba": cl.OSOBA}, "vrat": {"osoba": cl.OSOBA}, "odober": {"osoba": cl.OSOBA},
    "prijmi": {}, "odovzdaj": {"osoba": cl.OSOBA},
    "ucet": {"osoba": cl.OSOBA, "ucet": _UCET},
    "telefony": {"osoba": cl.OSOBA, "telefony": _TELEFONY},
    "kod": {"cislo": sk._HEX32, "koniec": zapis._riadok(12)},
    "skupina": {"co": proto._jedno("zaloz", "odid")},
    "zdielanie": {"vypnute": lambda x: isinstance(x, list) and set(x) <= cl.SPOLOCNE | cl.OSOBNE},
}


@dataclass
class Navrh:
    """Presné znenie zmeny, ktorú má potvrdiť jediný človek."""
    kto: str
    veta: str
    do: datetime
    listiny: list = field(default_factory=list)     # (záznam, predošlá listina)
    ucty: dict = field(default_factory=dict)        # osoba -> čo sa zmení v jej prepojení
    po: tuple = ()                                  # čo má po potvrdení hneď dostať iný človek: (osoba, zmena)


def _kod(tajne: bytes) -> str:
    import kardea_trezor_domov as trezor
    return trezor.obnovovaci_kod(tajne)


def _z_kodu(text: str) -> proto.ParKlucov:
    import kardea_trezor_domov as trezor
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    try:
        return proto.par(Ed25519PrivateKey.from_private_bytes(trezor.dekoduj_obnovovaci_kod(text)))
    except ValueError:
        raise ChybaSiete("kod", "Obnovovací kód je prepísaný s chybou. Skontrolujte ho znak po znaku a skúste znova.") from None


def _koniec(kod: str) -> str:
    return kod.split(" ")[-1]


def _den(cas: str) -> str:
    return sk._datum(cas).astimezone().strftime("%d. %m. %Y %H:%M")


def zapis_ziadost(co: str, kam: str = SKUPINA_ZIADOST) -> None:
    """Služba členov iné služby zapínať nesmie, len povie, že sa skupina zmenila (redimo-domov-skupina-zapni.path) alebo že človek
    zaradil nové zariadenie (redimo-domov-zariadenia.path)."""
    Path(kam).write_text(co + "\n", encoding="ascii")


def posud_meno(m: dict) -> dict:
    """Smie sa asistentka volať `meno`, alebo z čoho si má vybrať, keď ho nemá povedané. Pravidlá aj mená sú v profile, `odpoved`
    je text od AI. Číta sa vždy nanovo, profil sa mohol zmeniť."""
    import kardea_domacnost
    try:
        profil = kardea_domacnost.nacitaj()
    except kardea_domacnost.ChybaProfilu:
        raise ChybaSiete("profil", "Profil domácnosti teraz nie je platný, meno sa zmeniť nedá.") from None
    if "meno" in m:
        return {"teraz": profil.asistentka.meno, "chyba": kardea_domacnost.chyba_mena_v_dome(profil, m["meno"])}
    return {"teraz": profil.asistentka.meno, "mena": kardea_domacnost.mena_na_vyber(profil, str(m.get("odpoved") or ""))}


class Kniha:
    """Členovia domu. `j` je jadro skupiny nad databázou domu (`skupina.Jadro`), `podpisovac(prikaz, **polia)` sa opýta
    podpisovača, `miestnosti` a `nazov` sú z profilu. `siet()` povie, či dom má sieť domácností, `oznam(co)` dá vedieť, že
    treba pripraviť, zapnúť alebo upratať službu domácej skupiny."""

    def __init__(self, j: sk.Jadro, podpisovac, miestnosti: dict | None = None, nazov: str = "domácnosť",
                 siet=PROGRAM_SKUPINY.is_file, oznam=zapis_ziadost):
        self.j, self.podpisovac, self.miestnosti, self.nazov = j, podpisovac, miestnosti or {}, nazov
        self.siet, self.oznam = siet, oznam
        self._navrhy, self._kody, self._verejne = {}, {}, []

    # --- kľúče domu -------------------------------------------------------------------------------------------------

    def _verejny(self, cislo: int) -> str:
        while len(self._verejne) <= cislo:
            self._verejne.append(self.podpisovac("kluc_domu", cislo=len(self._verejne))["verejny"])
        return self._verejne[cislo]

    def _novy_kluc(self, pouzite) -> dict:
        """Prvý kľúč domu, ktorý tu ešte nikdy nebol."""
        verejny = next(v for v in map(self._verejny, itertools.count()) if cl.id_kluca(v) not in pouzite)
        return {"verejny": verejny, "adresa": None}

    def podpis(self, osoba: str, vyzva: bytes) -> dict:
        """Podpis výzvy kľúčom domu človeka, ktorý ju práve potvrdil."""
        s = self.j.domacnost().stav
        jeho = [k for k in s.kluce.values() if k.osoba == osoba]
        kluc = next((k.verejny for k in jeho if k.adresa is None), None)
        if kluc is None:
            raise ChybaSiete("kluc", VLASTNY_KLUC if jeho else INY_POCITAC)
        cislo = next((c for c in range(len(s.pouzite) + 1) if self._verejny(c) == kluc), None)
        if cislo is None:
            raise ChybaSiete("kluc", INY_POCITAC)
        sig = self.podpisovac("podpis_domu", cislo=cislo, vyzva=proto.b64url(vyzva))["sig"]
        return {"kluc": cl.id_kluca(kluc), "klient": None, "overovac": None, "sig": sig}

    def ma_kluce(self) -> bool:
        """Vie tento počítač podpísať, čo zakladateľ potvrdí? Po obnove zo zálohy iného domu má nový trezor, preto nie."""
        s = self.j.domacnost().stav
        jeho = [k for k in s.kluce.values() if k.osoba == s.zakladatel]
        domove = [k.verejny for k in jeho if k.adresa is None]
        return bool(jeho) and (not domove or domove[0] in map(self._verejny, range(len(s.pouzite) + 1)))

    # --- prepojenie s menom, účtom a telefónmi ----------------------------------------------------------------------

    def ucty(self) -> dict:
        return {r["osoba"]: {**r, "telefony": json.loads(r["telefony"])}
                for r in self.j.db.riadky("SELECT osoba, profil, meno, ucet, telefony FROM clenovia_ucty ORDER BY meno, osoba")}

    def _uloz_ucty(self, zmeny: dict) -> None:
        for osoba, polia in zmeny.items():
            u = {"profil": None, "meno": "", "ucet": None, "telefony": [], **self.ucty().get(osoba, {}), **polia}
            if u["ucet"]:                               # jeden účet patrí najviac jednému človeku
                self.j.db.zmen("UPDATE clenovia_ucty SET ucet=NULL WHERE ucet=%s AND osoba<>%s", u["ucet"], osoba)
            self.j.db.zmen("REPLACE INTO clenovia_ucty (osoba, profil, meno, ucet, telefony) VALUES (%s,%s,%s,%s,%s)",
                           osoba, u["profil"], u["meno"], u["ucet"], json.dumps(u["telefony"]))
        self._osoby_pre_skupinu()

    def _osoby_pre_skupinu(self) -> None:
        """Podľa tohto vie služba skupiny, ktorý údaj z profilu patrí ktorému človeku."""
        clenovia = self.j.domacnost().stav.clenovia
        osoby = {u["profil"]: o for o, u in self.ucty().items() if u["profil"] and o in clenovia}
        if osoby != self.j.nastavenie("osoby", {}):
            self.j.nastav("osoby", osoby)

    def _volny_ucet(self, ucet, osoba=None) -> None:
        obsadene = {u["ucet"]: o for o, u in self.ucty().items() if o in self.j.domacnost().stav.clenovia}
        if ucet and obsadene.get(ucet, osoba) != osoba:
            raise ChybaSiete("ucet", "Tento účet v Home Assistante už patrí inému členovi. Vyberte iný.")

    def spoj(self, osoba: str, ucet: str, zanikol: bool = False) -> None:
        """Prvé prepojenie s účtom podľa profilu. Existujúce sa mení len potvrdením v telefóne, okrem účtu, ktorý v Home
        Assistante zanikol. Zapamätaný telefón ostáva, nový účet teda sám nič nepotvrdí."""
        u = self.ucty().get(osoba)
        if u and (zanikol or not u["ucet"]) and _UCET(ucet) and osoba in self.j.domacnost().stav.clenovia:
            self._volny_ucet(ucet, osoba)
            self._uloz_ucty({osoba: {"ucet": ucet}})

    # --- čo vidí Home Assistant -------------------------------------------------------------------------------------

    def snimka(self) -> dict:
        """Členovia s výslednými právami. Home Assistant podľa nej rozhoduje, aj keď stroj mozog nebeží."""
        if self.j.ja is None:
            return {"dom": None, "clenovia": []}
        d, ucty = self.j.domacnost(), self.ucty()
        s, spravcovia, tu = d.stav, d.stav.spravcovia(), d._s(d._zapisy)
        tu.uzol = s.uzol                                # práva platia aj kým správca nepotvrdí nový počítač
        ponuky = {*s.ponuky, *(s.ponuka_zakladatela or ())[:1]}
        nemaju = {"profil": None, "meno": "Bez mena", "ucet": None, "telefony": []}
        clenovia = [{"osoba": o, "uloha": c.zaznam["uloha"], "stav": c.zaznam["stav"], "od": c.zaznam["od"], "do": c.zaznam["do"],
                     "miestnosti": c.zaznam["miestnosti"], "prava": c.zaznam["prava"], "spravca": o in spravcovia,
                     "zakladatel": o == s.zakladatel, "ponuka": o in ponuky, "smie": self._prava(tu, o),
                     **{k: v for k, v in (ucty.get(o) or nemaju).items() if k != "osoba"}} for o, c in s.clenovia.items()]
        byvali = [{"osoba": o, "meno": u["meno"], "stav": "zrusene", "ucet": u["ucet"]}
                  for o, u in ucty.items() if o not in s.clenovia and u["ucet"]]
        sk_ = self.j.skupina()
        return {"dom": d.cislo, "nazov": self.nazov, "clenovia": clenovia + byvali, "treba_novy_kod": s.treba_novy_kod,
                "skupina": {"clen": s.skupina is not None, "domov": len(sk_.zlozenie()) if sk_ else 0,
                            "vypnute": sorted(s.vypnute), "polozky": sorted(cl.SPOLOCNE | cl.OSOBNE)},
                "cakaju": [{"id": z["id"], "veta": z["popis"]} for z in self.j.ziadosti()]}

    def _prava(self, d, osoba: str) -> dict:
        """{právo: áno, nie, alebo zoznam miestností}. Začiatok, koniec a pozastavenie posudzuje Home Assistant sám."""
        z = d.stav.clenovia[osoba].zaznam
        kedy = max(z["od"] or "", self.j.cas)
        von = {co: d.smie(osoba, co, None, kedy) or [m for m in z["miestnosti"] or () if d.smie(osoba, co, m, kedy)] or False
               for co in cl.PRAVA}
        return {**von, "ludia": d.smie(osoba, "vidiet", cl.LUDIA, kedy)}

    # --- návrh zmeny ------------------------------------------------------------------------------------------------

    def navrhni(self, kto: str, druh: str, polia: dict) -> dict:
        """Pripraví zmenu pre človeka, ktorý ju sám potvrdí. Vráti {id, veta, osoby}. Nič sa ešte nemení."""
        if druh not in ZMENY:
            raise ChybaSiete("druh", "Takúto zmenu program nepozná. Aktualizujte Redimo Domov.")
        cl.pr._over_tvar(ZMENY[druh], polia, "zmena")
        d = self.j.domacnost()
        if not d.bezi_tu():
            raise ChybaSiete("uzol", "Správca ešte nepotvrdil, že domácnosť beží na tomto počítači. Najprv potvrďte to.")
        if druh == "skupina":
            return self._navrh_skupiny(kto, polia["co"])
        n = getattr(self, f"_n_{druh}")(kto, d, **polia)
        self._navrhy = {i: x for i, x in self._navrhy.items() if x.do > self.j.teraz()}
        id = secrets.token_hex(16)
        self._navrhy[id] = n
        return {"id": id, "veta": n.veta, "osoby": [n.kto]}

    def _navrh(self, kto, d, veta, *zmeny, ucty=None, po=()) -> Navrh:
        return Navrh(kto, veta, self.j.teraz() + NA_POTVRDENIE, d.rad(kto, self.j.cas, *zmeny) if zmeny else [], ucty or {}, po)

    def _meno(self, osoba: str) -> str:
        return (self.ucty().get(osoba) or {}).get("meno") or "Bez mena"

    def _popis(self, uloha, miestnosti, od, do, prava) -> str:
        """Čo človek potvrdzuje, celé v jednej vete."""
        casti = [ULOHY[uloha]]
        if miestnosti is not None or uloha == "dieta":
            casti.append("miestnosti " + (", ".join(self.miestnosti.get(m, m) for m in miestnosti or ()) or "žiadne"))
        casti += [f"od {_den(od)}"] if od else []
        casti += [f"do {_den(do)}"] if do else []
        casti += [f"{'navyše' if ano else 'bez práva'} {PRAVO.get(p, p)}" for p, ano in sorted(prava.items())]
        return ", ".join(casti)

    def _clenstvo(self, kto, osoba, polia, **zmena) -> tuple:
        return "clenstvo", {"osoba": osoba, "kto": kto, **{k: polia[k] for k in _CLEN}, **zmena}

    def _n_pridaj(self, kto, d, profil, meno, ucet, **polia) -> Navrh:
        ucty = self.ucty()
        self._volny_ucet(ucet)
        if profil and any(u["profil"] == profil for o, u in ucty.items() if o in d.stav.clenovia):
            raise ChybaSiete("clen", "Tento človek z profilu už členom je.")
        # Kto tu už bol, vráti sa pod tým istým číslom, inak by z jedného človeka boli dvaja.
        osoba = next((o for o, u in ucty.items() if o not in d.stav.clenovia and (
            profil and u["profil"] == profil or ucet and u["ucet"] == ucet)), None) or cl.nahodne_cislo("o_")
        zmeny = [self._clenstvo(kto, osoba, polia)]
        if osoba not in d.stav.s_pristupovym:
            zmeny.append(("kluc", {"osoba": osoba, "kluc": self._novy_kluc(d.stav.pouzite), "kod": None}))
        return self._navrh(kto, d, f"Pridať člena {meno}: {self._popis(**polia)}.", *zmeny,
                           ucty={osoba: {"profil": profil, "meno": meno, "ucet": ucet, "telefony": []}},
                           po=((osoba, "prijmi"),) if polia["uloha"] == "vlastnik" else ())

    def _zaznam(self, d, osoba) -> dict:
        if osoba not in d.stav.clenovia:
            raise ChybaSiete("clen", "Tento človek už členom nie je. Obnovte zoznam.")
        return d.stav.clenovia[osoba].zaznam

    def _n_uprav(self, kto, d, osoba, **polia) -> Navrh:
        self._zaznam(d, osoba)
        nova_sprava = polia["uloha"] == "vlastnik" and not d.stav.clenovia[osoba].prijal
        return self._navrh(kto, d, f"Zmeniť člena {self._meno(osoba)}: {self._popis(**polia)}.",
                           self._clenstvo(kto, osoba, polia), po=((osoba, "prijmi"),) if nova_sprava else ())

    def _n_pozastav(self, kto, d, osoba) -> Navrh:
        return self._navrh(kto, d, f"Pozastaviť člena {self._meno(osoba)}: hneď stratí všetky práva, vrátiť ho vie len správca.",
                           self._clenstvo(kto, osoba, self._zaznam(d, osoba), stav="pozastavene"))

    def _n_vrat(self, kto, d, osoba) -> Navrh:
        z = self._zaznam(d, osoba)
        return self._navrh(kto, d, f"Vrátiť pozastaveného člena {self._meno(osoba)}: {self._popis(**{k: z[k] for k in _CLEN})}.",
                           self._clenstvo(kto, osoba, z, stav="plati"))

    def _n_odober(self, kto, d, osoba) -> Navrh:
        return self._navrh(kto, d, f"Odobrať člena {self._meno(osoba)}: hneď stratí všetky práva a odhlási sa.",
                           self._clenstvo(kto, osoba, self._zaznam(d, osoba), stav="zrusene"))

    def _n_prijmi(self, kto, d) -> Navrh:
        if kto not in d.stav.ponuky:
            raise ChybaSiete("ponuka", "Správu vám teraz nikto neponúka. Požiadajte o ňu správcu.")
        return self._navrh(kto, d, f"Prijať správu domácnosti {self.nazov}: budete spravovať členov aj celý dom.",
                           ("prijatie", {"osoba": kto, "ponuka": d.stav.ponuky[kto], "obnova": None}))

    def _n_odovzdaj(self, kto, d, osoba) -> Navrh:
        self._zaznam(d, osoba)
        return self._navrh(kto, d, f"Ponúknuť zakladateľstvo domácnosti {self._meno(osoba)}: po prijatí vás bude môcť odobrať.",
                           ("zakladatel", {"osoba": osoba}))

    def _n_ucet(self, kto, d, osoba, ucet) -> Navrh:
        self._zaznam(d, osoba)
        cl._len_vlastnik(d.stav, kto, self.j.cas)
        cl._len_svoje_zakladatel(d.stav, osoba, kto)
        self._volny_ucet(ucet, osoba)
        return self._navrh(kto, d, f"Zmeniť účet v Home Assistante pre člena {self._meno(osoba)}: starý sa vypne, novým sa bude "
                           "hlásiť aj potvrdzovať.", ucty={osoba: {"ucet": ucet, "telefony": []}})

    def _n_telefony(self, kto, d, osoba, telefony) -> Navrh:
        """Vlastné telefóny mení človek sám potvrdením na doterajšom, inému ich správca vie len zabudnúť."""
        self._zaznam(d, osoba)
        if kto == osoba:
            if not telefony:
                raise ChybaSiete("telefon", "Vyberte aspoň jeden telefón, inak by ste nemali čím potvrdzovať.")
            veta = f"Potvrdzovať zmeny budete na týchto telefónoch: počet {len(telefony)}, ostatné zariadenia už nie."
        elif telefony:
            raise ChybaSiete("telefon", "Telefón na potvrdzovanie si vyberá každý sám.")
        else:
            cl._len_vlastnik(d.stav, kto, self.j.cas)
            cl._len_svoje_zakladatel(d.stav, osoba, kto)
            veta = f"Zabudnúť telefóny člena {self._meno(osoba)}: nový si zapamätám, keď na ňom prvý raz niečo potvrdí."
        return self._navrh(kto, d, veta, ucty={osoba: {"telefony": telefony}})

    def _n_zdielanie(self, kto, d, vypnute) -> Navrh:
        zmena = sorted(set(vypnute) ^ d.stav.vypnute)
        if not zmena:
            raise ChybaSiete("zmena", "Nič sa nezmenilo.")
        zapnut, vypnut = [p for p in zmena if p not in vypnute], [p for p in zmena if p in vypnute]
        vety = [f"{co} {', '.join(p)}" for co, p in (("zdieľať", zapnut), ("nezdieľať", vypnut)) if p]
        return self._navrh(kto, d, f"Zmeniť, čo dom vymieňa s domácou skupinou: {'; '.join(vety)}.",
                           *(("polozka", {"polozka": p, "zapnute": p in zapnut, "osoba": None}) for p in zmena))

    # --- obnovovací kód ---------------------------------------------------------------------------------------------

    def novy_kod(self) -> dict:
        """Kód, ktorý ešte neplatí. Začne platiť, až keď ho človek odpíše a zakladateľ zmenu potvrdí."""
        self._kody = {c: x for c, x in self._kody.items() if x[1] > self.j.teraz()}
        cislo, kod = secrets.token_hex(16), _kod(secrets.token_bytes(32))
        self._kody[cislo] = kod, self.j.teraz() + KOD_CAKA
        return {"cislo": cislo, "kod": kod}

    def _n_kod(self, kto, d, cislo, koniec) -> Navrh:
        kod, do = self._kody.get(cislo, ("", self.j.teraz()))
        if do <= self.j.teraz():
            raise ChybaSiete("kod", "Tento kód už neplatí. Vyžiadajte si nový.")
        if re.sub(r"[\s-]", "", koniec).upper() != _koniec(kod):
            raise ChybaSiete("odpis", "Posledná skupina nesedí. Skontrolujte, či ste kód odpísali správne.")
        verejny, ponuka = _z_kodu(kod).jwk["x"], d.stav.ponuka_zakladatela
        if ponuka and ponuka[0] == kto:
            n = self._navrh(kto, d, f"Prijať zakladateľstvo domácnosti {self.nazov}: odpísaný obnovovací kód začne platiť, "
                            "starý skončí.", ("prijatie", {"osoba": kto, "ponuka": ponuka[1], "obnova": verejny}))
        else:
            n = self._navrh(kto, d, "Vymeniť obnovovací kód domácnosti: odpísaný začne platiť, starý papierový skončí.",
                            ("novy_kod", {"obnova": verejny}))
        del self._kody[cislo]
        return n

    # --- domáca skupina ---------------------------------------------------------------------------------------------

    def _navrh_skupiny(self, kto, co) -> dict:
        cl._len_vlastnik(self.j.domacnost().stav, kto, self.j.cas)
        if co == "odid":
            self.j.potrebujem_vstup()
        elif not self.siet():
            raise ChybaSiete("siet", BEZ_SIETE)
        polia, veta = (({"skupina": "nova"}, "Založiť domácu skupinu.") if co == "zaloz" else
                       ({"skupina": None}, "Odísť zo skupiny: ostatné domy zmažú údaje tohto domu a dostanú nový kľúč."))
        return {"id": self.j.navrhni("skupina", polia, veta, 1), "veta": veta, "osoby": [kto]}

    def cakaju(self) -> list:
        """Žiadosti, ktoré pripravila domáca skupina alebo príkaz: nový dom, vstup, nový počítač. Potvrdí ich ktorýkoľvek
        správca, že je aj druhý dom jeho, len človek sám."""
        spravcovia = sorted(self.j.domacnost().stav.spravcovia()) if self.j.ja and self.ma_kluce() else []
        ziadosti = [{**z, "polia": json.loads(z["polia"])} for z in self.j.ziadosti()] \
            if spravcovia and not self.j.nezladeny() else []        # obnovený počítač by teraz potvrdenie aj tak neprijal
        return [{"id": z["id"], "veta": z["popis"], "druh": z["druh"], "polia": z["polia"],
                 "osoby": [z["polia"]["osoba"]] if z["druh"] == "moj_dom" else spravcovia} for z in ziadosti]

    def povely(self) -> list:
        """Citlivé povely, ktoré človek dal do iného domu skupiny. Potvrdí ich len on, na svojom telefóne a do dvoch minút."""
        domove = {k.osoba for k in self.j.domacnost().stav.kluce.values() if k.adresa is None} if self.j.ja else ()
        return [p for p in self.j.povely_na_potvrdenie() if p["osoba"] in domove]

    # --- potvrdenie -------------------------------------------------------------------------------------------------

    def _over_telefon(self, osoba: str, telefon: str) -> dict:
        """Prvý telefón, na ktorom človek niečo potvrdí, sa zapamätá. Odvtedy iné zariadenie toho istého účtu nepotvrdí nič."""
        zname = (self.ucty().get(osoba) or {}).get("telefony") or []
        if zname and telefon not in zname:
            raise ChybaSiete("telefon", "Toto zariadenie nie je telefón, na ktorom tento človek potvrdzuje.")
        return {} if zname else {osoba: {"telefony": [telefon]}}

    def potvrd(self, id: str, osoba: str, telefon: str) -> list:
        """Človek žiadosť potvrdil vo svojom telefóne. Vráti žiadosti, ktoré má hneď dostať niekto iný."""
        n = self._navrhy.get(id)
        prvy = self._over_telefon(osoba, telefon)
        if n is None:
            return self._potvrd_skupinu(id, osoba, prvy)
        if n.kto != osoba:
            raise ChybaSiete("kto", "Túto žiadosť má potvrdiť iný človek.")
        del self._navrhy[id]                            # platí na jeden raz, aj keď sa zápis nepodarí
        if n.do <= self.j.teraz():
            raise ChybaSiete("ziadost", NEPLATI)
        listiny = [cl.zloz(z, predosla, self.podpis(osoba, cl.vyzva(z, predosla))) for z, predosla in n.listiny]
        with self.j.db.transakcia():
            if listiny:
                self.j.prijmi_listiny(listiny)
            self._uloz_ucty({**prvy, **n.ucty})
        self.j.uprac()
        return self._dalsie(n.po)

    def potvrd_povel(self, id: str, osoba: str, telefon: str) -> str:
        """Podpis odíde do cieľového domu. O tom, či sa povel vykoná, rozhodne ten."""
        prvy, v = self._over_telefon(osoba, telefon), self.j.vyzva_povelu(id, "von")
        if v["povel"]["osoba"] != osoba:
            raise ChybaSiete("kto", "Túto žiadosť má potvrdiť iný človek.")
        podpis = self.podpis(osoba, zapis.z_b64url(v["vyzva"]))
        with self.j.db.transakcia():
            self.j.odosli_potvrdenie(id, osoba, podpis)
            self._uloz_ucty(prvy)
        return f"Potvrdenie odchádza. {self.j.nazov(v['dom'])} ešte overí vaše právo, výsledok vám napíšem."

    def _dalsie(self, po) -> list:
        """Zmena už platí. Keď sa ďalšia žiadosť nedá pripraviť, človek ju dostane neskôr z formulára."""
        von = []
        for kto, druh in po:
            try:
                von.append(self.navrhni(kto, druh, {}))
            except ChybaSiete:
                pass
        return von

    def _potvrd_skupinu(self, id, osoba, prvy) -> list:
        if id not in {z["id"] for z in self.j.ziadosti()}:
            raise ChybaSiete("ziadost", NEPLATI)
        v = self.j.na_potvrdenie(id)
        self.j.potvrd(id, self.podpis(osoba, zapis.z_b64url(v["vyzva"])))
        self._uloz_ucty(prvy)
        if self.siet():
            self.oznam("zosulad")
        return []

    def zrus(self, id: str, zamietnuta: bool = False) -> None:
        """Žiadosť skupiny platí dlhšie než upozornenie, preto skončí, až keď ju človek zamietne. Len potvrdenie nového
        počítača čaká ďalej, bez neho ho ostatné domy neuznajú."""
        self._navrhy.pop(id, None)
        if zamietnuta:
            self.j.zamietni_povel(id)
        z = next((z for z in self.cakaju() if z["id"] == id), None) if zamietnuta else None
        if z is None or z["druh"] == "umiestnenie":
            return
        with self.j.db.transakcia():
            self.j.db.zmen("DELETE FROM skupina_ziadosti WHERE id=%s", id)
            pridava = z["druh"] == "dom_skupiny" and z["polia"].get("stav") != "zrusene"
            if pridava or z["polia"].get("skupina") not in (None, "nova"):
                self.j.nastav("parovanie", None)        # inak by si spojený dom hneď vypýtal potvrdenie znova

    # --- založenie a obnova v konzole -------------------------------------------------------------------------------

    def zaloz(self, zakladatel, ostatni, kod: str) -> None:
        """Zakladacia listina a s ňou ostatní ľudia z profilu. `zakladatel` a `ostatni` sú osoby z profilu."""
        if self.j.ja is not None:
            raise ChybaSiete("domacnost", "Domácnosť na tomto počítači už je založená. Nič sa nezmenilo.")
        kluc = self._novy_kluc(())
        ja = cl.cislo_osoby(kluc["verejny"])
        z = {"druh": "zalozenie", "domacnost": None, "cislo": 0, "osoba": ja, "kluc": kluc, "obnova": _z_kodu(kod).jwk["x"],
             "uzol": self.j.uzol, "sol": proto.b64url(secrets.token_bytes(16)), "kedy": self.j.cas}
        d = cl.Domacnost([self._podpis_zakladatela(z, None, kluc)], self.j.uzol)
        zmeny, pouzite, osoby = [], {cl.id_kluca(kluc["verejny"])}, {ja: zakladatel}
        for o in ostatni:
            osoba, jeho = cl.nahodne_cislo("o_"), self._novy_kluc(pouzite)
            pouzite.add(cl.id_kluca(jeho["verejny"]))
            osoby[osoba] = o
            zmeny += [("clenstvo", {"osoba": osoba, "uloha": o.rola, "kto": ja}),
                      ("kluc", {"osoba": osoba, "kluc": jeho, "kod": None})]
        for zaznam, predosla in d.rad(ja, self.j.cas, *zmeny):
            d = d.prijmi(self._podpis_zakladatela(zaznam, predosla, kluc), self.j.cas)
        with self.j.db.transakcia():
            self.j.prijmi_domacnost(d.listiny)
            self._uloz_ucty({osoba: {"profil": o.id, "meno": o.meno} for osoba, o in osoby.items()})

    def _podpis_zakladatela(self, zaznam, predosla, kluc) -> dict:
        sig = self.podpisovac("podpis_domu", cislo=self._verejne.index(kluc["verejny"]),
                              vyzva=proto.b64url(cl.vyzva(zaznam, predosla)))["sig"]
        return cl.zloz(zaznam, predosla, {"kluc": cl.id_kluca(kluc["verejny"]), "klient": None, "overovac": None, "sig": sig})

    def obnov(self, osoba: str, stary: str, novy: str) -> None:
        """Papierový kód vráti správcovi prístup kľúčom domu na tomto počítači a hneď sa vymení. Telefón si dom zapamätá nanovo a
        všetky staré prihlásenia skončia, môže ich mať niekto iný. Účet ostáva: podľa mena by sa dal podvrhnúť."""
        d = self.j.domacnost()
        z = d.novy("obnova", self.j.cas, osoba=osoba, kluc=self._novy_kluc(d.stav.pouzite), obnova=_z_kodu(novy).jwk["x"])
        listina = cl.podpis_kodom(z, d.hlava, _z_kodu(stary))
        with self.j.db.transakcia():
            self.j.prijmi_listiny([listina])
            self._uloz_ucty({osoba: {"telefony": []}})


# --- spojenie s Home Assistantom ------------------------------------------------------------------------------------


class Sluzba:
    """Home Assistant posiela otázky v udalostiach, služba na každú odpovie príkazom s jej číslom. Otázky vybavuje po jednej."""

    def __init__(self, kniha: Kniha, spojenie, cesta_stavu=STAV):
        self.kniha, self.spojenie, self.cesta_stavu = kniha, spojenie, cesta_stavu
        self._snimka, self._ponuknute, self._zapisane = None, set(), (None, None)

    def vybav(self, m: dict) -> dict:
        """Odpoveď pre Home Assistant. Odmietnutie je veta pre človeka, iná chyba len jej druh."""
        k, co = self.kniha, m.get("co")
        try:
            if co == "navrh":
                udaje = k.navrhni(m["kto"], m["druh"], m["polia"])
                self._ponuknute.add(udaje["id"])        # Home Assistant ju pošle sám, druhýkrát netreba
            elif co == "potvrd" and k.j.povel(m["id"]):
                udaje = {"veta": k.potvrd_povel(m["id"], m["osoba"], m["telefon"])}
            elif co == "potvrd":
                udaje = {"dalsie": k.potvrd(m["id"], m["osoba"], m["telefon"])}
            elif co == "zrus":
                udaje = k.zrus(m["id"], m["zamietnuta"]) or {}
            elif co == "spoj":
                udaje = k.spoj(m["osoba"], m["ucet"], m["zanikol"]) or {}
            elif co == "kod":
                udaje = k.novy_kod()
            elif co == "skupina":
                udaje = {"vety": sk.vety_stavu(k.j)}
            elif co in ("vydaj_kod", "zadaj_kod"):
                udaje = self._kod_domu(co, m)
            elif co == "zariadenia":                    # zoznam si správca stroja vyzdvihne z Home Assistanta sám
                udaje = zapis_ziadost("zarad", ZARIADENIA) or {}
            elif co == "meno":
                udaje = posud_meno(m)
            else:
                raise ChybaSiete("co", "Stroj mozog túto otázku nepozná. Aktualizujte Redimo Domov.")
            return {"ok": True, "udaje": udaje, "snimka": k.snimka()}
        except ChybaSiete as e:
            return {"ok": False, "text": str(e), "snimka": self._bezpecna_snimka()}
        except (KeyError, TypeError):
            return {"ok": False, "text": "Otázka z Home Assistanta nemá správny tvar. Aktualizujte Redimo Domov.", "snimka": None}

    def _bezpecna_snimka(self):
        try:
            return self.kniha.snimka()
        except ChybaSiete:
            return None

    def _kod_domu(self, co, m) -> dict:
        """Kód len spojí dva domy, vstup potvrdia správcovia oboch."""
        k, j = self.kniha, self.kniha.j
        cl._len_vlastnik(j.domacnost().stav, m["kto"], j.cas)
        if not k.siet():
            raise ChybaSiete("siet", BEZ_SIETE)
        if j._zamok is None:                            # tajomstvo skupiny vznikne až teraz a služba sa s ním spustí znova
            k.oznam("priprav")
            raise ChybaSiete("siet", "Domácu skupinu práve pripravujem. O minútu to skúste znova.")
        if co == "vydaj_kod":
            return j.vytvor_kod()
        j.zadaj_kod(m["kod"])
        k.oznam("zosulad")
        return {}

    # --- slučka ---

    async def bez(self) -> None:
        chyba = None
        while True:
            self._snimka = self.kniha.snimka()          # mŕtva databáza službu ukončí a systemd ju spustí nanovo
            try:
                await self._spojeny()
            except Exception as e:                      # Home Assistant sa reštartuje alebo ešte nemá integráciu
                if chyba != type(e).__name__:
                    chyba = type(e).__name__
                    print(f"Členovia: nie som spojený s Home Assistantom ({chyba}), skúšam to ďalej.", file=sys.stderr,
                          flush=True)
            self._zapis_stav(False)
            await asyncio.sleep(PAUZA)

    async def _spojeny(self) -> None:
        async with self.spojenie() as ha:
            self._ponuknute, cislo = set(), itertools.count(1)

            async def posli(typ, **polia):
                await ha._ws.send(json.dumps({"id": next(cislo), "type": f"redimo_domov/{typ}", **polia}))
            await posli("clenovia", snimka=self._snimka)
            while True:
                try:
                    m = await ha._prijmi(TIK)
                except TimeoutError:
                    await self._tik(posli)
                    continue
                if m.get("type") == "result" and not m.get("success"):
                    raise ConnectionError("Home Assistant príkaz odmietol")
                if m.get("type") == "event":
                    odpoved = self.vybav(m["event"])
                    self._snimka = odpoved["snimka"] or self._snimka
                    await posli("clenovia_odpoved", cislo=m["event"].get("cislo"), **odpoved)
                    await self._tik(posli)

    async def _tik(self, posli) -> None:
        """Zmeny, ktoré nezačali vo formulári: príkaz agenta, druhý dom skupiny, koniec platnosti."""
        sk.urci_uzol(self.kniha.j)
        snimka, cakaju = self.kniha.snimka(), self.kniha.cakaju()
        if snimka != self._snimka:
            self._snimka = snimka
            await posli("clenovia_zmena", snimka=snimka)
        for z in cakaju:
            if z["id"] not in self._ponuknute:
                self._ponuknute.add(z["id"])
                await posli("clenovia_ziadost", ziadost=z["id"], veta=z["veta"], osoby=z["osoby"])
        for p in self.kniha.povely():
            if p["id"] not in self._ponuknute:
                self._ponuknute.add(p["id"])
                await posli("clenovia_ziadost", ziadost=p["id"], veta=p["veta"], osoby=[p["osoba"]], sekund=p["sekund"])
        self._zapis_stav(True)

    def _zapis_stav(self, spojene: bool) -> None:
        """Len časy a áno alebo nie, žiadne mená. Číta ho krok 06-domacnost. `kluce` je None, kým domácnosť nie je založená."""
        s = self._snimka or {}
        zakladatel = next((c for c in s.get("clenovia", ()) if c.get("zakladatel")), {})
        stav = {"spojene": spojene, "zalozena": bool(s.get("dom")), "kluce": self.kniha.ma_kluce() if s.get("dom") else None,
                "ucet": bool(zakladatel.get("ucet")), "telefon": bool(zakladatel.get("telefony"))}
        if self._zapisane != (stav, self.kniha.j.cas[:16]):                     # inak raz za minútu
            self._zapisane = stav, self.kniha.j.cas[:16]
            zapis_naraz(self.cesta_stavu, json.dumps({"tep": self.kniha.j.cas, **stav}) + "\n")


# --- konzola --------------------------------------------------------------------------------------------------------


def _ukaz_kod(vypis, citaj) -> str:
    """Ukáže nový kód a počká, kým človek prepíše jeho poslednú skupinu. Kým to neurobí, kód neplatí."""
    kod = _kod(secrets.token_bytes(32))
    vypis("Obnovovací kód domácnosti – odpíšte si ho a odložte mimo tohto počítača. Neukladá sa a znova sa neukáže:\n\n"
          f"{kod}\n\nJe to iný kód než kód trezora. Vráti prístup správcovi, keď príde o telefón alebo sa zničí počítač.")
    for _ in range(3):
        if re.sub(r"[\s-]", "", citaj("Pre potvrdenie prepíšte poslednú skupinu znakov kódu: ")).upper() == _koniec(kod):
            return kod
        vypis("Posledná skupina nesedí, skúste to znova.")
    raise ChybaSiete("odpis", "Kód nie je potvrdený, nič sa nezmenilo. Zadajte príkaz znova.")


def _vyber(ludia: list, otazka: str, vypis, citaj):
    if len(ludia) == 1:
        return ludia[0][0]
    for i, (_, meno) in enumerate(ludia, 1):
        vypis(f"{i}. {meno}")
    volba = citaj(f"{otazka} Zadajte číslo: ").strip()
    if not volba.isdigit() or not 1 <= int(volba) <= len(ludia):
        raise ChybaSiete("volba", "Také číslo v zozname nie je. Zadajte príkaz znova.")
    return ludia[int(volba) - 1][0]


def zaloz_v_konzole(k: Kniha, profil, vypis=print, citaj=input) -> None:
    if k.j.ja is not None:
        raise ChybaSiete("domacnost", "Domácnosť na tomto počítači už je založená. Stratený kód vymeníte v nastaveniach "
                         "integrácie Redimo Domov v Home Assistante.")
    id = _vyber([(o.id, o.meno) for o in profil.vlastnici()], "Kto zakladá domácnosť?", vypis, citaj)
    # Hosť musí mať koniec platnosti a ten profil nepozná.
    ostatni = [o for o in profil.osoby if o.id != id and o.rola != "host"]
    zakladatel = profil.osoba(id)
    vypis(f"Zakladateľ domácnosti {profil.nazov}: {zakladatel.meno}.")
    for o in ostatni:
        vypis(f"Ďalší člen: {o.meno}, {ULOHY[o.rola]}" + (
            ". Kým mu neurčíte miestnosti, v aplikácii neuvidí nič." if o.rola == "dieta" else
            ". Správu prijme, keď vo svojom účte otvorí nastavenia Redimo Domov." if o.rola == "vlastnik" else "."))
    vypis("Zmeniť ich môžete neskôr v nastaveniach integrácie Redimo Domov v Home Assistante.\n")
    kod = _ukaz_kod(vypis, citaj)
    k.j.db.ozij()                   # kým človek kód odpisoval, databáza mohla tiché spojenie ukončiť
    k.zaloz(zakladatel, ostatni, kod)
    vypis("\033[2J\033[3J\033[HDomácnosť je založená a kód zmazaný z obrazovky.")


def obnov_v_konzole(k: Kniha, vypis=print, citaj=input, tajne=None) -> None:
    s = k.j.domacnost().stav
    ludia = sorted(((o, k._meno(o)) for o in s.spravcovia()), key=lambda x: x[0] != s.zakladatel)
    osoba = _vyber(ludia, "Komu má kód vrátiť prístup?", vypis, citaj)
    stary = tajne("Doterajší obnovovací kód domácnosti: ")
    if _z_kodu(stary).jwk["x"] != s.obnova:
        raise ChybaSiete("kod", "Tento kód k domácnosti nepatrí alebo ho už nahradil novší. Nič sa nezmenilo.")
    vypis("Kód sedí. Použitý kód sa hneď vymení za nový.\n")
    kod = _ukaz_kod(vypis, citaj)
    k.j.db.ozij()
    k.obnov(osoba, stary, kod)
    vypis("\033[2J\033[3J\033[HPrístup je obnovený. Všetky vaše zariadenia sa z Home Assistanta odhlásia. Ak vám telefón "
          "ukradli, zmeňte si aj heslo. Prvý telefón, na ktorom sa znova prihlásite a niečo potvrdíte, si dom zapamätá.")


def otvor() -> tuple:
    """Kniha nad databázou domu a jeho profil."""
    import kardea_domacnost
    db, p = databaza(POUZIVATEL), _kredencialy()
    j = sk.otvor(db, p.get("sietovy", ""), p.get("ulozenie", ""), len_kniha=not (p.get("sietovy") and p.get("ulozenie")))
    try:
        profil = kardea_domacnost.nacitaj()
    except kardea_domacnost.ChybaProfilu:
        raise ChybaSiete("profil", "Profil domácnosti chýba alebo nie je platný. Najprv prijmite jeho návrh z kroku "
                         "06-domacnost.") from None
    miestnosti = {m.id: m.nazov for m in profil.miestnosti}
    return Kniha(j, lambda prikaz, **polia: po.popros(SOKET, prikaz, **polia), miestnosti, profil.nazov), profil


def _kredencialy(prostredie=os.environ) -> dict:
    """Čo podal systemd (LoadCredential). Bez siete domácností sú prázdne a dom je len sám so sebou."""
    von, priecinok = {}, Path(prostredie.get("CREDENTIALS_DIRECTORY") or "/nikde")
    for m in ("sietovy", "ulozenie", "ha_token"):
        try:
            hodnota = (priecinok / m).read_text(encoding="ascii").strip()
        except (OSError, UnicodeDecodeError):
            continue
        if hodnota and hodnota != "nema":
            von[m] = hodnota
    return von


def main(argv: list) -> int:
    if argv not in (["sluzba"], ["zaloz"], ["obnov"], ["stav"]):
        print("Použitie: clenovia.py zaloz|obnov|stav|sluzba", file=sys.stderr)
        return 2
    sys.path.append(sk.PROGRAMY_DOMU)
    try:
        if argv[0] in ("zaloz", "obnov") and not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("Obnovovací kód sa ukáže len človeku. Otvorte v Proxmoxe stroj redimo-domov-mozog, záložku Console, a zadajte "
                  f"tam: domov-clenovia {argv[0]}", file=sys.stderr)
            return 3
        k, profil = otvor()
        if argv[0] == "stav":
            print("Domácnosť je založená." if k.j.ja else "Domácnosť ešte nie je založená.")
            return 0 if k.j.ja else 1
        if argv[0] == "zaloz":
            zaloz_v_konzole(k, profil)
        elif argv[0] == "obnov":
            import getpass
            obnov_v_konzole(k, tajne=getpass.getpass)
        else:
            from kardea_ha_priprava import Ha
            token = _kredencialy().get("ha_token")
            if not token:
                raise ChybaSiete("token", "V trezore ešte nie je token Home Assistanta. Dokončite krok 04-ha.")
            asyncio.run(Sluzba(k, lambda: Ha(profil.adresa("ha"), {"token": token})).bez())
        return 0
    except ChybaSiete as e:
        print(str(e), file=sys.stderr)
        return 1
    except Exception as e:                              # databáza alebo súbor; obsah do výpisu nepatrí
        print(f"Členov sa nepodarilo otvoriť ({type(e).__name__}). Skontrolujte databázu a krok 06-domacnost.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
