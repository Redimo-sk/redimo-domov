"""Schránka rady: čo si kandidáti rady odovzdávajú, aby sieť žila aj bez centrály (docs/SIET.md, Program člena rady).

Píše do nej služba siete, teda program s internetom, a program člena rady. Kľúč nemá ani jeden z nich. Každá spoločná vec
sa preto overí hneď pri prijatí a program člena ju pred podpisom posúdi ešte raz. Čo sem nepatrí, sa potichu nevezme:
poctivý sused mohol mať len staršie údaje. Len nesprávny tvar je ChybaSiete.

  prijmi(druh, udaj)         spoločná vec od suseda alebo vlastná; True, keď pribudlo niečo nové
  odtlacky, casti, veci      výmena: čo mám a čo druhému chýba
  pre_centralu(vyzva)        odpoveď na otázku centrály; na novú výzvu odpovie až ďalší beh programu člena
  dvojite()                  (číslo, kľúč) z dôkazov, že člen podpísal dve uzávierky s jedným číslom

Ktorému uzlu patrí týždenný kľúč, vidia len kandidáti rady a centrála a po tridsiatich dňoch to zmizne. Keď sieť dlho stála
a ten kľúč je v rade ešte dnes, zmizne až potom, ako v nej skončí: bez neho by sa nedali spočítať hlasy.
"""

from __future__ import annotations

import hashlib
import json

from . import rada as ra
from . import sklad as sk
from . import uzavierka as uz
from . import zapis
from .zapis import ChybaSiete, proto

# Poradie je aj poradím výmeny: na malé veci, na ktoré sa čaká, príde rad skôr.
SPOLOCNE = ("dvojity", "prevzatie", "navrh", "nastupca", "clenstvo", "tep")
TEP_DNI = 8
KLUCOV, TEPOV = 6, 12               # od jedného uzla
HLASUJE_NAJVIAC_DNI = 10            # staršie hlasovanie sa už nevyhodnotí, väzba členov na kľúče postupne mizne
NARAZ = 8                           # návrhov a prevzatí; ostanú tie s najviac podpismi
CASTI = 16                          # na toľko častí sa schránka delí pri porovnaní
_NAVRH = proto._objekt(telo=lambda x: isinstance(x, dict), konce=proto._zoznam(0, 5000, zapis.ID))


def _tvar(polia, x, co):
    try:
        proto._skontroluj(polia, x, co)
    except proto.ChybaProtokolu as e:
        raise ChybaSiete("tvar", f"Vec rady ({co}) nemá správny tvar: {e}.") from None


def kratky(druh, udaj) -> str:
    """Podľa čoho sa pri výmene spozná tá istá vec."""
    text = udaj if isinstance(udaj, str) else sk._json(udaj)
    return hashlib.sha256(f"{druh} {text}".encode("utf-8")).hexdigest()[:12]


class Schranka:
    def __init__(self, sklad):
        self.sklad, self.db = sklad, sklad.db

    # --- riadky ---

    def daj(self, druh, kluc=""):
        r = self.db.jeden("SELECT udaj FROM siet_rada WHERE druh=%s AND kluc=%s", druh, kluc)
        return r and json.loads(r["udaj"])

    def vsetky(self, druh) -> dict:
        return {r["kluc"]: json.loads(r["udaj"]) for r in self.db.riadky(
            "SELECT kluc, udaj FROM siet_rada WHERE druh=%s ORDER BY kluc", druh)}

    def uloz(self, druh, kluc, udaj, *, uzol="", den=""):
        self.db.zmen("REPLACE INTO siet_rada (druh, kluc, uzol, den, udaj) VALUES (%s,%s,%s,%s,%s)", druh, kluc, uzol, den,
                     sk._json(udaj))

    def zmaz(self, druh, kluc=None):
        if kluc is None:
            self.db.zmen("DELETE FROM siet_rada WHERE druh=%s", druh)
        else:
            self.db.zmen("DELETE FROM siet_rada WHERE druh=%s AND kluc=%s", druh, kluc)

    def _najviac(self, druh, najviac, poradie, uzol=None):
        """Nechá prvých `najviac` podľa `poradie(kľúč, údaj)`, pri zadanom uzle len z jeho riadkov."""
        riadky = self.db.riadky("SELECT kluc, uzol, udaj FROM siet_rada WHERE druh=%s", druh)
        riadky = [(r["kluc"], json.loads(r["udaj"])) for r in riadky if uzol in (None, r["uzol"])]
        for kluc, _ in sorted(riadky, key=lambda x: poradie(*x))[najviac:]:
            self.zmaz(druh, kluc)

    # --- čo platí ---

    def posledna(self) -> dict:
        """Telo poslednej uzávierky; pred prvou len to, čo z neho treba tu."""
        t = self.sklad.posledna()["telo"]
        return json.loads(t) if t else {"cislo": 0, "den": "", "rada": [], "epocha": 0}

    def kandidat(self, uzol):
        """Preukaz uzla, ktorému centrála uznala spôsobilosť do rady, alebo None. Sama centrála v rade nie je."""
        p = uzol and uzol != self.sklad.centrala() and self.sklad.preukaz(uzol)
        return p if p and p["rada"] else None

    def kandidati(self) -> dict:
        riadky = self.db.riadky("SELECT DISTINCT uzol FROM siet_preukazy WHERE INSTR(preukaz, '\"rada\":true')>0 ORDER BY uzol")
        return {r["uzol"]: p for r in riadky if (p := self.kandidat(r["uzol"]))}

    def pozna(self, vrchol) -> bool:
        u = self.sklad._uzavierka(vrchol[0])
        return u is not None and u["id"] == vrchol[1]

    def dvojite(self) -> frozenset:
        return frozenset((d["cislo"], d["kluc"]) for d in self.vsetky("dvojity").values())

    def uprac(self) -> None:
        """Zmaže, čo už neplatí alebo malo zmiznúť. Dni sa rátajú od poslednej uzávierky."""
        u, p = self.sklad.posledna(), self.posledna()
        for druh, dni in (("tep", TEP_DNI), ("dvojity", uz.VAZBA_DNI), ("odlozena", uz.VAZBA_DNI)):
            if p["den"]:
                self.db.zmen("DELETE FROM siet_rada WHERE druh=%s AND den<%s", druh, sk._minus_dni(p["den"], dni))
        for k, x in self.vsetky("navrh").items():
            if (x["telo"]["cislo"], x["telo"]["predosla"]) != (p["cislo"] + 1, u["id"]):
                self.zmaz("navrh", k)
        for k, x in self.vsetky("prevzatie").items():
            if x["uzavierka"] != [p["cislo"], u["id"]]:
                self.zmaz("prevzatie", k)
        for k, x in self.vsetky("clenstvo").items():
            if not self.pozna(x["uzavierka"]) or self._vazba_uplynula(k, x["uzavierka"][0]):    # prvé po prechode na inú reťaz
                self.zmaz("clenstvo", k)
        if p["den"]:
            self._uprac_vahy(p["den"])

    def _vazba_uplynula(self, tyzdenny, n) -> bool:
        den = self.posledna()["den"]
        if self.sklad._uzavierka(n)["den"] >= sk._minus_dni(den, uz.VAZBA_DNI):
            return False
        naposledy = self.db.jeden("SELECT MAX(den) AS den FROM siet_uzavierky WHERE cislo>=%s AND INSTR(telo, %s)>0", n, tyzdenny)
        return naposledy["den"] is not None and naposledy["den"] < sk._minus_dni(den, HLASUJE_NAJVIAC_DNI)

    def _uprac_vahy(self, den):
        """Váhy členov ostanú tej rade, pri ktorej sa ešte mohlo otvoriť hlasovanie, a všetkým novším."""
        od = self.db.jeden("SELECT MIN(cislo) AS n FROM siet_uzavierky WHERE den>=%s", sk._minus_dni(den, HLASUJE_NAJVIAC_DNI))["n"]
        kluce = [r["kluc"] for r in self.db.riadky("SELECT kluc FROM siet_rada WHERE druh='vaha'")]
        treba = max((n for k in kluce if (n := int(k.split()[0])) <= od), default=0)
        for k in kluce:
            if int(k.split()[0]) < treba:
                self.zmaz("vaha", k)

    # --- výmena ---

    def odtlacky(self) -> dict:
        """{krátky odtlačok: (druh, údaj)} spoločných vecí v poradí, v akom majú ísť."""
        riadky = self.db.riadky("SELECT druh, kluc, udaj FROM siet_rada ORDER BY kluc")
        return {kratky(r["druh"], r["udaj"]): (r["druh"], r["udaj"])
                for r in sorted((r for r in riadky if r["druh"] in SPOLOCNE), key=lambda r: SPOLOCNE.index(r["druh"]))}

    def casti(self) -> list:
        """Odtlačok každej časti; vec patrí do časti podľa prvého znaku svojho odtlačku."""
        kluce = sorted(self.odtlacky())
        return [hashlib.sha256("".join(k for k in kluce if int(k[0], 16) == i).encode("ascii")).hexdigest()[:12]
                for i in range(CASTI)]

    def veci(self, cisla, mam):
        cisla, mam = set(cisla), set(mam)
        return ({"druh": druh, "udaj": json.loads(udaj)} for k, (druh, udaj) in self.odtlacky().items()
                if int(k[0], 16) in cisla and k not in mam)

    def prijmi(self, druh: str, udaj) -> bool:
        if druh not in SPOLOCNE:
            raise ChybaSiete("tvar", "Taká vec do schránky rady nepatrí.")
        with self.db.transakcia():
            return getattr(self, "_prijmi_" + druh)(udaj)

    def _prijmi_clenstvo(self, c) -> bool:
        _tvar(uz._TVAR_CLENSTVA, c, "clenstvo")
        p, n = self.kandidat(c["uzol"]), c["uzavierka"][0]
        if (p is None or not n or not self.pozna(c["uzavierka"]) or self.daj("clenstvo", c["tyzdenny"])
                or self._vazba_uplynula(c["tyzdenny"], n) or not uz.over_clenstvo(c, p["podpisovy"], c["uzavierka"])):
            return False
        for k, stare in self.vsetky("clenstvo").items():        # dva kľúče k jednému číslu: všade ostane ten istý
            if (stare["uzol"], stare["uzavierka"][0]) == (c["uzol"], n):
                if k < c["tyzdenny"]:
                    return False
                self.zmaz("clenstvo", k)
        self.uloz("clenstvo", c["tyzdenny"], c, uzol=c["uzol"], den=self.sklad._uzavierka(n)["den"])
        self._najviac("clenstvo", KLUCOV, lambda _, x: -x["uzavierka"][0], c["uzol"])
        return self.daj("clenstvo", c["tyzdenny"]) is not None

    def _prijmi_tep(self, t) -> bool:
        _tvar(zapis.TVAR_TEPU, t, "tep")
        den, kluc = t["cas"][:10], f"{t['uzol']} {t['cas'][:10]}"
        stary = self.daj("tep", kluc)

        def poradie(x):
            return x["uzavierka"][0], x["cas"], x["sig"]
        if (stary and poradie(stary) >= poradie(t) or den < sk._minus_dni(self.posledna()["den"] or den, TEP_DNI)
                or (p := self.kandidat(t["uzol"])) is None or not zapis.over_spravu("tep", t, p["sietovy"])):
            return False
        self.uloz("tep", kluc, t, uzol=t["uzol"], den=den)
        self._najviac("tep", TEPOV, lambda _, x: x["cas"], t["uzol"])       # z budúcnosti ostane najmenej
        return self.daj("tep", kluc) is not None

    def _platne_podpisy(self, podpisy, kluce, bajty, cislo=None) -> list:
        """Podpisy, ktoré patria niektorému z kľúčov, sedia a nie sú z dvojice, ktorá sa ruší."""
        dvojite, kto = self.dvojite(), {zapis.kid(k): k for k in kluce}
        return [x for x in podpisy if (k := kto.get(x["kid"])) and (cislo, k) not in dvojite
                and zapis.podpis_sedi(k, x["sig"], bajty)]

    def _prijmi_prevzatie(self, x) -> bool:
        _tvar(ra._TVAR_PREVZATIA, x, "prevzatie")
        u, p = self.sklad.posledna(), self.posledna()
        if (x["uzavierka"], x["epocha"]) != ([p["cislo"], u["id"]], p["epocha"] + 1):
            return False
        bajty = zapis.vstup("prevzatie", x, ("podpisy",))
        kluc = hashlib.sha256(bajty).hexdigest()
        stare = self.daj("prevzatie", kluc) or {"podpisy": []}
        podpisy = self._spoj(stare["podpisy"], self._platne_podpisy(x["podpisy"], p["rada"], bajty))
        if len(podpisy) == len(stare["podpisy"]):
            return False
        self.uloz("prevzatie", kluc, {**x, "podpisy": podpisy}, den=p["den"])
        self._najviac("prevzatie", NARAZ, lambda k, y: (-len(y["podpisy"]), k))
        return self.daj("prevzatie", kluc) is not None

    @staticmethod
    def _spoj(stare, nove) -> list:
        spolu = {x["kid"]: x for x in [*nove, *stare]}
        return [spolu[k] for k in sorted(spolu)]

    def _prijmi_navrh(self, x) -> bool:
        """Návrh ďalšej uzávierky s id koncov denníkov, z ktorých je. Kým niektorý z nich nemáme, nedá sa overiť a počká u
        suseda. Kto podpísal aj iný návrh s tým istým číslom, príde o oba podpisy."""
        if not _NAVRH(x):
            raise ChybaSiete("tvar", "Návrh uzávierky nemá správny tvar.")
        telo, p = x["telo"], self.posledna()
        uz._tvar(telo)
        if (telo["cislo"], telo["predosla"], telo["vydal"]) != (p["cislo"] + 1, self.sklad.posledna()["id"], "rada"):
            return False
        id = zapis.id_uzavierky(telo)
        dokazy = [d for k, y in self.vsetky("navrh").items() if k != id for d in uz.dvojity_podpis(telo, y["telo"], p["rada"])]
        novy, stary = any([self._prijmi_dvojity(d) for d in dokazy]), self.daj("navrh", id)
        if stary is None:
            konce = self.sklad.stvorice_koncov(x["konce"])
            if konce is None or zapis.koren(zapis.list_stromu(*s) for s in konce) != telo["koren"]:
                return novy
        stare = stary["telo"]["podpisy"] if stary else []
        podpisy = self._spoj(stare, self._platne_podpisy(telo["podpisy"], p["rada"], uz._vstup(telo["cislo"], id), telo["cislo"]))
        if len(podpisy) == len(stare):
            return novy
        self.uloz("navrh", id, {**(stary or x), "telo": {**telo, "podpisy": podpisy}}, den=p["den"])
        self._najviac("navrh", NARAZ, lambda k, y: (-len(y["telo"]["podpisy"]), k))
        return self.daj("navrh", id) is not None

    def _prijmi_dvojity(self, d) -> bool:
        cislo, kluc = uz.over_dvojity(d)
        pred = self.sklad._uzavierka(cislo - 1)
        if pred is None or kluc not in json.loads(pred["telo"])["rada"] or self.daj("dvojity", f"{cislo} {kluc}"):
            return False
        self.uloz("dvojity", f"{cislo} {kluc}", d, den=pred["den"])
        for k, x in self.vsetky("navrh").items():
            podpisy = [y for y in x["telo"]["podpisy"] if y["kid"] != zapis.kid(kluc)]
            if x["telo"]["cislo"] != cislo or podpisy == x["telo"]["podpisy"]:
                continue
            if podpisy:
                self.uloz("navrh", k, {**x, "telo": {**x["telo"], "podpisy": podpisy}}, den=pred["den"])
            else:
                self.zmaz("navrh", k)
        return True

    def _prijmi_nastupca(self, x) -> bool:
        """Oporný uzol ponúka, že po dlhom tichu povedie sieť, a svoj pracovný kľúč. Rozhodne o tom až hlasovanie."""
        _tvar(uz.TVAR_PONUKY, x, "nastupca")
        p, stara = self.kandidat(x["uzol"]), self.daj("nastupca", x["uzol"])
        if p is None or stara and stara["pracovny"] <= x["pracovny"] or not uz.over_ponuku(x, p["podpisovy"]):
            return False                                # z dvoch ponúk jedného uzla ostane všade tá istá
        self.uloz("nastupca", x["uzol"], x, uzol=x["uzol"])
        return True

    # --- centrála ---

    def pre_centralu(self, vyzva) -> dict:
        """Podpis dá podpisovač pri najbližšom behu programu člena, dovtedy sa centrála opýta znova."""
        u, v = self.sklad.posledna(), self.daj("vrchol")
        if vyzva and self.daj("vyzva") != vyzva:
            self.uloz("vyzva", "", vyzva)
        plati = vyzva and v and (v["vyzva"], v["uzavierka"]) == (vyzva, [u["cislo"], u["id"]])
        return {"vrchol": v if plati else None, "clenstvo": self.daj("moje")}
