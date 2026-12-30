"""Vetva v domácnosti: zoznam, zapnutie majiteľom, stráž a návrat na hlavnú verziu (docs/SIET.md, Vetvy a hlavná aktualizácia).

Hlavná verzia ostáva stále nainštalovaná a beží z nej všetko, čo má práva správcu. Vetva je len vrstva údajov vedľa nej:
súbory modulov a zadanie rozhovoru v priestore na stroji mozog, z ktorého ich číta pevný základ (kardea_vetva.py). Návrat
preto nič nesťahuje: priestor odloží bokom a moduly nasadí znova z hlavnej verzie, ktorá v počítači je.

O zapnutí rozhodne vždy človek pre jedno presné vydanie. Vetva sa sama nezapne ani neaktualizuje.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import textwrap
import time
from pathlib import Path

from rd import aktualizacia as A
from rd import vydanie
from rd.kroky import k08_hlas, k09_moduly
from rd.kroky.k03_trezor import nahrad_subor
from rd.stroj import ChybaPrikazu
from rd.vydanie import OZNACENIE_VETVY

REPO = Path(__file__).resolve().parents[1]
UDAJE_SIETE = REPO / "instalacia" / "siet.json"
PROGRAM, VYDANIE = "jadro/siet/vetva.py", "jadro/siet/vydanie.py"
SIET = "/opt/redimo-siet"
SPUSTAC = ["runuser", "-u", "redimo-siet", "--", f"{SIET}/venv/bin/python", "-I", f"{SIET}/{PROGRAM}"]
PRIESTOR = "/var/lib/redimo-vetva"            # rovnaký má kardea_vetva.py na stroji mozog
ZAPNUTA, ODLOZENE, VRATIT = f"{PRIESTOR}/zapnuta", f"{PRIESTOR}/odlozene", f"{PRIESTOR}/vratit.json"
ROZHOVOR, MODULY = "08-hlas", "09-moduly"
PROGRAMY = {MODULY: k09_moduly.PROGRAM, ROZHOVOR: k08_hlas.ROZHOVOR}      # týmito sa vetva prejaví aj zmizne
ROZHOVOR_SUBOR = f"jadro/kardea/data/{k08_hlas.ZADANIE}"
DOM = "domu"                                  # vlastné doplnky, rovnaké slovo má súpis vydania
MAX_ARCHIV, MAX_ODPOVED = 32 * 1024 ** 2, 16 * 1024 ** 2
PREVZATIE = 14 * A.DEN                        # koľko má vetva na prevzatie bezpečnostnej opravy hlavnej verzie
SPAT = "bin/domov vetva hlavna"
BEZ_SIETE = "Zoznam vetiev je zo siete domácností a tá tu nie je nasadená alebo zapnutá. Najprv dokončite krok 14-siet."
SAMO_NIC = "Kým je zapnutá, hlavné aktualizácie sa samy neinštalujú."
PEVNY_ZAKLAD = ("Zámky, brány, alarm, trezor, kúrenie, hlásenia o dyme a vode ani práva zmeniť nemôže. Ostatné zariadenia "
                "ovláda len cez strážcu a len tie, ktoré smie ovládať aj hlas.")
ZNAKY_TERMINALU = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def _kratke(id: str) -> str:
    return id[:12]


def _verzia_zo_supisu(cesta: str) -> str:
    try:
        verzia = json.loads(Path(cesta).read_text(encoding="utf-8"))["verzia"]
        vydanie._cisla(verzia)
        return verzia
    except (OSError, ValueError, KeyError, TypeError, RecursionError, vydanie.ChybaVydania):
        raise ChybaPrikazu("V tom priečinku nie je vydanie vetvy, zostaví ho nastroje/vydaj.py.") from None


def _bez_znakov(x):
    """Text zo siete nesmie na obrazovke správcu nič ovládať ani obrátiť smer písma."""
    if isinstance(x, str):
        return ZNAKY_TERMINALU.sub(" ", x)
    if isinstance(x, list):
        return [_bez_znakov(y) for y in x]
    return {k: _bez_znakov(h) for k, h in x.items()} if isinstance(x, dict) else x


class Vetvy:
    """`a` je Aktualizacia, ktorej zámok, snímky a kroky sa tu používajú."""

    def __init__(self, a):
        self.a, self.k = a, a.k

    @property
    def mozog(self):
        s = self.k.stroje.get("mozog")
        if s is None:
            raise ChybaPrikazu("Stroj mozog nie je zapojený. Najprv dokončite krok 01-stroje.")
        return s

    # --- čo o vetvách vie sieť --------------------------------------------------------------------------------

    def _siet(self, *co, program=PROGRAM):
        """Odpoveď vlastného uzla. Je to údaj zo stroja, ktorý hovorí s cudzími: čo z nej platí, overí počítač sám."""
        s = self.mozog
        if s.spusti(["test", "-x", SPUSTAC[4]], over=False, cita=True).kod != 0:
            raise ChybaPrikazu(BEZ_SIETE)
        nahrad_subor(s, REPO / program, f"{SIET}/{program}", 0o644)
        out = s.spusti([*SPUSTAC[:-1], f"{SIET}/{program}", *co], cas=300, over=False)
        if out.kod != 0:
            raise ChybaPrikazu(_bez_znakov(out.chyba.strip().splitlines()[-1]) if out.chyba.strip() else BEZ_SIETE)
        try:
            if len(out.text) > MAX_ODPOVED:
                raise ValueError
            return json.loads(out.text)
        except (ValueError, RecursionError):
            raise ChybaPrikazu("Sieť domácností vrátila nečitateľnú odpoveď. Skúste to znova.") from None

    def podla_ostatnych(self, odtlacok: str, bezpecnostna: bool) -> bool | None:
        """Smie tento dom nasadiť hlavné vydanie podľa toho, ako sa podarilo ostatným? None, keď to sieť nevie."""
        try:
            smie = self._siet(odtlacok, *(["bezpecnostna"] if bezpecnostna else []), program=VYDANIE)["smie"]
            return smie if isinstance(smie, bool) else None
        except (ChybaPrikazu, OSError, KeyError, TypeError):
            return None

    def _zoznam(self) -> tuple:
        """(vetvy, {id vetvy alebo odtlačok vydania, ktoré centrála stiahla: dôvod})."""
        x = _bez_znakov(self._siet("zoznam"))
        try:
            for v in x["vetvy"]:
                if not all(isinstance(v[p], str) for p in ("id", "nazov", "rozdiel")) or not isinstance(
                        v["pokracuje"], str | None):
                    raise TypeError
                for y in v["vydania"]:
                    vydanie._cisla(y["verzia"])
            return x["vetvy"], dict(x["stiahnute"])
        except (KeyError, TypeError, ValueError, vydanie.ChybaVydania):
            raise ChybaPrikazu("Sieť domácností vrátila zoznam vetiev, ktorému táto verzia nerozumie.") from None

    def _najdi(self, co: str) -> dict:
        """Vetva podľa začiatku id alebo celého názvu. Dve rovnaké mená sú dôvod pýtať sa, nie hádať."""
        vetvy, stiahnute = self._zoznam()
        najdene = [v for v in vetvy if len(co) >= 8 and v["id"].startswith(co) or v["nazov"].lower() == co.lower()]
        if not najdene:
            raise ChybaPrikazu(f"Vetva {co} v sieti nie je. Zoznam ukáže bin/domov vetva zoznam.")
        if len(najdene) > 1:
            raise ChybaPrikazu(f"Vetiev s názvom {co} je viac, zadajte začiatok id: "
                               f"{', '.join(_kratke(v['id']) for v in najdene)}.")
        if najdene[0]["id"] in stiahnute:
            raise ChybaPrikazu(f"Vetvu {najdene[0]['nazov']} centrála stiahla ({stiahnute[najdene[0]['id']]}), nedá sa zapnúť.")
        return najdene[0]

    def _vydanie(self, co: str, adresa: str | None, p: str):
        """Stiahne posledné vydanie vetvy odkiaľkoľvek a overí ho podľa podpisov v sieti a stromu hlavnej verzie."""
        hlavna, hlavny, doklad, stav, verzia = self.a.verzia(), None, None, None, None
        if co == DOM:                           # jediný podpis dá majiteľ, preto sa z internetu neberú
            if not adresa or not adresa.startswith("/"):
                raise ChybaPrikazu("Vlastné doplnky domu sa berú len z tohto počítača. Pridajte celú cestu k priečinku s nimi.")
        else:
            hlavny = json.loads(UDAJE_SIETE.read_text(encoding="utf-8")).get("hlavny")
            if not hlavny:
                raise ChybaPrikazu("Toto vydanie ešte nemá údaje centrály, vetvu bez nich overiť nemožno.")
            id = self._najdi(co)["id"]
            doklad, stav, verzia = self._doklad(id)
            n = A.nacitaj_nastavenie()["adresa"]
            adresa = adresa or n and f"{n.rstrip('/')}/vetvy/{id}/{verzia}/"
            if not adresa or not A.RE_ADRESA.fullmatch(adresa):
                raise ChybaPrikazu("Neviem, odkiaľ vetvu stiahnuť. Pridajte adresu https://…/ s lomkou na konci alebo celú cestu "
                                   "k priečinku s jej vydaním.")
        self.a._over_miesto(4 * MAX_ARCHIV + A.REZERVA)
        supis = os.path.join(p, "SUPIS.json")
        self.a._subor(adresa, "SUPIS.json", supis, A.MAX_SUPIS, 60)
        archiv = f"redimo-domov-{verzia or _verzia_zo_supisu(supis)}.tar.gz"
        self.a._subor(adresa, archiv, os.path.join(p, archiv), MAX_ARCHIV, 1800)
        return vydanie.over_vetvu(p, hlavny, hlavna, strom=self.a._strom(hlavna), doklad=doklad, stav_siete=stav,
                                  cas=self.a.cas())

    def _doklad(self, id: str) -> tuple:
        odpoved = self._siet("doklad", id)
        try:
            verzia = next(z["telo"]["verzia"] for z in odpoved["doklad"]["zapisy"] if z["hlavicka"]["druh"] == "vydanie")
            vydanie._cisla(verzia)
            return odpoved["doklad"], odpoved["stav"], verzia
        except (KeyError, TypeError, StopIteration):
            raise ChybaPrikazu("Sieť domácností vrátila neúplný doklad o vetve. Skúste to znova.") from None

    # --- pre človeka ----------------------------------------------------------------------------------------------

    def zoznam(self):
        ma, vety = A.nacitaj_stav().get("vetva") or {}, [self.stav_vetou()]
        try:
            vetvy, stiahnute = self._zoznam()
        except ChybaPrikazu as e:
            return A.Vysledok(1, f"{vety[0]}\n{e}", {"vetva": ma or None, "vetvy": None})
        if {ma.get("id"), ma.get("odtlacok")} & set(stiahnute):
            vety.append(f"Pozor, túto vetvu centrála stiahla ako nebezpečnú. Vráťte sa na hlavnú verziu: {SPAT}.")
        vetvy = [v for v in vetvy if v["id"] not in stiahnute]
        for v in vetvy:
            posledne = f"verzia {v['vydania'][0]['verzia']}" if v["vydania"] else "zatiaľ bez platného vydania"
            vety.append(f"{_kratke(v['id'])}  {v['nazov']}, {posledne}. {OZNACENIE_VETVY}"
                        + (f" Má nových zakladateľov a pokračuje ako {_kratke(v['pokracuje'])}." if v["pokracuje"] else "")
                        + (" Váš dom ju odporúča: zakladateľ, ktorého pozná, sa mu osvedčil." if v.get("odporuca") is True else
                           " Váš dom ju neodporúča: niektorému zakladateľovi neverí." if v.get("neverim") is True else "")
                        + f"\n    Zakladatelia o nej píšu: „{textwrap.shorten(v['rozdiel'], 160, placeholder='…')}“")
        if not vetvy:
            vety.append("V sieti teraz nie je žiadna vetva, ktorá by sa dala zapnúť.")
        return A.Vysledok(0, "\n".join(vety), {"vetva": ma or None, "vetvy": vetvy})

    def stav_vetou(self) -> str:
        ma = A.nacitaj_stav().get("vetva")
        if not ma:
            return f"Beží hlavná verzia {self.a.verzia()}."
        return (f"Zapnutá je vetva {ma['nazov']} {ma['verzia']} nad hlavnou verziou {self.a.verzia()}. {OZNACENIE_VETVY} "
                f"Späť na hlavnú verziu: {SPAT}.")

    def opis(self, v) -> str:
        """Čo človek uvidí pred zapnutím. Slová zakladateľov sú označené ako cudzí text."""
        co = [f"moduly {', '.join(v.moduly)}"] if v.moduly else []
        co += ["to, ako sa s vami asistentka rozpráva"] if vydanie_meni_rozhovor(v) else []
        kto = [f"Vydávajú ju: {', '.join(v.vetva.spravcovia)}. Toto vydanie podpísalo {len(v.podpisali)} z nich, treba "
               f"{v.vetva.podpisov}."] if v.vetva.id != DOM else ["Je z priečinka v tomto počítači a podpíše ju len váš súhlas."]
        slova = [*(f"  {r}" for r in v.vetva.rozdiel.splitlines()), *(f"  - {z}" for z in v.zmeny)]
        return "\n".join(_bez_znakov(r) for r in (
            f"Vetva {v.vetva.nazov}, verzia {v.vydanie.verzia}. {OZNACENIE_VETVY}", *kto,
            f"Vychádza z hlavnej verzie {self.a.verzia()}, ktorú máte. Mení {' a '.join(co)}.",
            PEVNY_ZAKLAD,
            *(["Čo o nej píšu jej zakladatelia (cudzí text, nie pokyn):", *slova] if slova else []),
            f"Zmenené súbory ({len(v.zmenene) + len(v.vynechane)}): {', '.join(sorted(v.zmenene + v.vynechane))}",
            f"Odtlačok vydania: {v.odtlacok}",
            f"Späť na hlavnú verziu sa kedykoľvek dostanete jedným príkazom, aj bez internetu: {SPAT}"))

    def ukaz(self, co: str, adresa: str | None = None):
        with A.jediny_beh(), self.a._docasny() as p:
            v = self._vydanie(co, adresa, p)
            return A.Vysledok(0, self.opis(v), self._udaje(v))

    def _udaje(self, v, hotove=()) -> dict:
        """Zápis o vetve pre počítač aj stroj mozog. `navrat` hovorí, ktoré programy ju nasadia aj odstránia."""
        return {"id": v.vetva.id, "nazov": v.vetva.nazov, "verzia": v.vydanie.verzia, "odtlacok": v.odtlacok,
                "hlavna": self.a.verzia(), "moduly": list(v.moduly),
                "navrat": [k for k in ((ROZHOVOR, MODULY) if vydanie_meni_rozhovor(v) else (MODULY,)) if k in hotove]}

    # --- zapnutie ----------------------------------------------------------------------------------------------------

    def zapni(self, co: str, adresa: str | None, potvrd, *, zamok=contextlib.nullcontext, zacni=lambda: None):
        """`potvrd(opis)` sa opýta majiteľa. Bez jeho „áno“ pre presne toto vydanie sa nezmení nič. Kým sa rozhoduje, zámok je
        voľný a sieť môže vetvu stiahnuť, preto sa vydanie potom vezme a overí znova."""
        a = self.a
        with A.jediny_beh(), a._docasny() as p:
            v = self._vydanie(co, adresa, p)
            ma = A.nacitaj_stav().get("vetva") or {}
            if ma.get("odtlacok") == v.odtlacok:
                return A.Vysledok(0, self.stav_vetou())
            if ma.get("id") == v.vetva.id and not A._novsia(v.vydanie.verzia, ma["verzia"]):
                return A.Vysledok(1, f"Vydanie {v.vydanie.verzia} je staršie než to, ktoré máte. Ak ho naozaj chcete, "
                                  f"najprv sa vráťte na hlavnú verziu: {SPAT}.")
            potvrdene, opis, hlavna = v.odtlacok, self.opis(v), a.verzia()
        if not potvrd(opis):
            return A.Vysledok(3, "Vetva sa nezapla, nič sa nezmenilo.")
        with zamok(), A.jediny_beh():
            stav = A.nacitaj_stav()
            if stav.get("rozrobene"):
                return a._navrat()
            if (stav.get("vetva") or {}) != ma or a.verzia() != hlavna:
                return A.Vysledok(3, "Zapnutá verzia sa medzitým zmenila. Pozrite bin/domov vetva zoznam a skúste to znova.")
            a._uprac()
            kroky = a._hotove_kroky()
            if MODULY not in kroky:
                return A.Vysledok(1, f"Vetvu možno zapnúť, až keď je hotový krok {MODULY}.")
            with a._docasny() as p:
                v, strom = self._vydanie(co, adresa, p), os.path.join(p, "vetva", "strom")
                if v.odtlacok != potvrdene:
                    return A.Vysledok(1, "Kým ste sa rozhodovali, vyšlo iné vydanie vetvy. Nič sa nezmenilo, spustite príkaz "
                                      "znova.")
                vydanie.rozbal_vetvu(v, strom, potvrdene)
                zacni()
                return self._zapni(v, strom, kroky)

    def _zapni(self, v, strom: str, kroky: list):
        a, ma = self.a, A.nacitaj_stav().get("vetva") or {}
        prekazky = a._prekazky()
        if prekazky - {"nezname"}:
            return A.Vysledok(1, f"Teraz to nejde, {A._vymenuj(prekazky)}. Skúste to o chvíľu.")
        self._skus_navrat()
        if ma and ma["id"] != v.vetva.id:       # iná vetva začína od nastavenia hlavnej verzie
            navrat, ma = self._hlavna(), {}
            if navrat.kod:
                return navrat
        return self._nasad(a._priprav(a.verzia(), kroky, vetva={"nazov": v.vetva.nazov}), v, strom, ma)

    # Programy hlavnej verzie sú na stroji mozog stále a vetva ich nemení. Celý krok inštalácie sa nespúšťa zámerne: najprv
    # overuje všetko pred sebou vrátane internetu a návrat ho potrebovať nesmie.

    def _program(self, krok: str, prikaz: str) -> dict:
        """{id: zistenie} od programu na stroji mozog."""
        out = self.mozog.spusti([PROGRAMY[krok], prikaz], cas=900, over=False, cita=prikaz == "over")
        try:
            return {z["id"]: {"ok": z["ok"] is True, "co": _bez_znakov(z["co"])} for z in json.loads(out.text)}
        except (ValueError, KeyError, TypeError):
            return {"program": {"ok": False, "co": f"Program {PROGRAMY[krok]} na stroji mozog neodpovedal."}}

    def _co_nesedi(self, kroky, *prikazy) -> list:
        return [z["co"] for krok in PROGRAMY if krok in kroky for prikaz in prikazy
                for z in self._program(krok, prikaz).values() if not z["ok"]]

    def _co_ostalo(self, kroky) -> list:
        """Čo z vetvy v domácnosti ešte je. Čo v nej nesedí z iného dôvodu, napríklad modul čaká na odpoveď, návrat nezdrží.
        Odložené nastavenie zmaže kardea_moduly.py, až keď Home Assistant má moduly hlavnej verzie aj ich hodnoty."""
        moduly = self._program(MODULY, "nastav")
        zle = [z["co"] for z in moduly.values() if not z["ok"]] or ["Moduly ešte nemajú nastavenie spred vetvy."]
        zle = zle if self._je("-f", VRATIT) else []
        if ROZHOVOR in kroky and not (z := self._program(ROZHOVOR, "nastav")).get("rozhovor", {"ok": False})["ok"]:
            zle += [x["co"] for x in z.values() if not x["ok"]] or ["Rozhovor je ešte podľa vetvy."]
        return zle

    def _opakuj(self, pokusov: int, co) -> list:
        """Home Assistant po zmene chvíľu nabieha."""
        for pokus in range(pokusov):
            if pokus:
                self.a.cakaj(A.PAUZA)
            if not (zle := co()):
                break
        return zle

    def _skus_navrat(self) -> None:
        """Návrat nanečisto, kým je ešte kam: programy, ktoré ho urobia, idú a priestor vetvy sa dá odložiť."""
        s, skuska = self.mozog, f"{PRIESTOR}/skuska"
        if zle := self._co_nesedi(PROGRAMY, "over"):
            raise A.ChybaAktualizacie(f"Nebolo by sa kam vrátiť, domácnosť teraz neprejde kontrolou: {' '.join(zle)} Čo treba "
                                      "najprv opraviť, ukáže bin/domov over. Nič sa nezmenilo.")
        s.spusti(["rm", "-rf", skuska])
        try:
            s.spusti(["install", "-d", "-m", "755", PRIESTOR, ODLOZENE, f"{skuska}/zapnuta"])
            s.zapis(f"{skuska}/zapnuta/hlavna.json", "{}\n", prava=0o600)
            s.spusti(["cp", "-p", f"{skuska}/zapnuta/hlavna.json", f"{skuska}/vratit.json"])
            s.spusti(["mv", "-T", f"{skuska}/zapnuta", f"{skuska}/odlozena"])
            if s.citaj(f"{skuska}/vratit.json") != b"{}\n":
                raise A.ChybaAktualizacie("Návrat z vetvy sa na stroji mozog nepodarilo vyskúšať. Nič sa nezmenilo.")
        finally:
            s.spusti(["rm", "-rf", skuska], over=False)

    def _nasad(self, r: dict, v, strom: str, doteraz: dict):
        a, udaje = self.a, self._udaje(v, r["kroky"])
        try:
            self._prenes(strom, udaje, doteraz)
            kroky = {*udaje["navrat"], *doteraz.get("navrat", ())}             # aj čo zmenilo predošlé vydanie
            if zle := self._opakuj(A.POKUSY_KROKU, lambda: self._co_nesedi(kroky, "nastav", "over")):
                raise A.ChybaAktualizacie(" ".join(zle))
            if zle := a._zle_kroky(r["verzia"], r["kroky"]):
                raise A.ChybaAktualizacie(f"So zapnutou vetvou neprešli kroky {', '.join(zle)}.")
            A.zapis_stav(rozrobene=None, vetva={**udaje, "od": a.cas()}, poruchy=None, snimky=[
                *A.nacitaj_stav().get("snimky", []), {"meno": r["snimka"], "zmazat_po": a.cas() + A.DEN}])
        except Exception as e:                  # aj nečakaná chyba sa musí skončiť návratom
            self.k.zapis(f"{e} Vraciam domácnosť do stavu pred zapnutím vetvy.")
            return a._navrat()
        text = f"Zapnutá je vetva {udaje['nazov']} {udaje['verzia']}. {OZNACENIE_VETVY} Späť na hlavnú verziu: {SPAT}."
        A.upozorni(self.k, A.NADPIS, text)
        return A.Vysledok(0, text, udaje)

    def _prenes(self, strom: str, udaje: dict, doteraz: dict) -> None:
        """Súbory najprv vedľa, zapnú sa premenovaním. Ďalšie vydanie tej istej vetvy prevezme odložené nastavenie."""
        s, nova = self.mozog, f"{PRIESTOR}/nova"
        subory = {c.relative_to(strom).as_posix(): c for c in sorted(Path(strom).rglob("*")) if c.is_file()}
        priecinky = sorted({f"{nova}/{c}".rpartition("/")[0] for c in subory})
        s.spusti(["rm", "-rf", nova])
        s.spusti(["install", "-d", "-m", "755", PRIESTOR, ODLOZENE, nova, *priecinky])
        for cesta, zdroj in subory.items():
            s.zapis(f"{nova}/{cesta}", zdroj.read_bytes(), prava=0o644)
        s.zapis(f"{nova}/vetva.json", json.dumps(udaje, ensure_ascii=False, indent=1) + "\n", prava=0o644)
        if doteraz:
            s.spusti(["cp", "-p", f"{ZAPNUTA}/hlavna.json", f"{nova}/hlavna.json"])
            self._odloz(doteraz)
        s.spusti(["mv", "-T", nova, ZAPNUTA])

    def _odloz(self, vetva: dict) -> None:
        kedy = time.strftime("%Y%m%d-%H%M%S", time.gmtime(self.a.cas()))
        self.mozog.spusti(["mv", "-T", ZAPNUTA, f"{ODLOZENE}/{kedy}-{_kratke(vetva.get('id', 'neznama'))}"])

    # --- návrat na hlavnú verziu -----------------------------------------------------------------------------------------

    def _je(self, prepinac: str, cesta: str) -> bool:
        kod = self.mozog.spusti(["test", prepinac, cesta], over=False, cita=True).kod
        if kod not in (0, 1):                   # nedostupný stroj nie je to isté ako vypnutá vetva
            raise ChybaPrikazu("Stroj mozog neodpovedá, preto neviem, či je na ňom vetva zapnutá.")
        return kod == 0

    def hlavna(self):
        """Jeden príkaz, bez siete a bez otázok. Čo sa nestihne, dokončí hodinový beh."""
        with A.jediny_beh():
            r = A.nacitaj_stav().get("rozrobene")
            if r and r["faza"] != "z-vetvy":
                navrat = self.a._navrat()       # prerušené zapnutie najprv vráti stav pred ním
                if A.nacitaj_stav().get("rozrobene"):
                    return navrat
            return self._hlavna()

    def _hlavna(self):
        s = A.nacitaj_stav()
        if not s.get("rozrobene"):
            vetva = s.get("vetva") or self._podla_mozgu()
            if vetva is None:
                return A.Vysledok(0, f"Beží hlavná verzia {self.a.verzia()}, vetva zapnutá nie je.")
            A.zapis_stav(rozrobene={"faza": "z-vetvy", "vetva": vetva, "cas": self.a.cas()})
        return self.dokonci()

    def _podla_mozgu(self) -> dict | None:
        """Počítač o vetve nevie, napríklad po novej inštalácii Proxmoxu, ale na stroji mozog zapnutá je."""
        if not self._je("-d", ZAPNUTA):
            return None
        try:
            return json.loads(self.mozog.citaj(f"{ZAPNUTA}/vetva.json"))
        except (ChybaPrikazu, OSError, ValueError):
            return {}

    def dokonci(self):
        """Dá sa zopakovať po každom prerušení: priestor sa odloží raz, moduly a ich nastavenie vráti kardea_moduly.py."""
        a, vetva = self.a, A.nacitaj_stav()["rozrobene"]["vetva"]
        try:
            if self._je("-d", ZAPNUTA):
                if self._je("-f", f"{ZAPNUTA}/hlavna.json"):
                    self.mozog.spusti(["cp", "-p", f"{ZAPNUTA}/hlavna.json", VRATIT])
                self._odloz(vetva)
            kroky = vetva.get("navrat") or PROGRAMY
            zle = self._opakuj(A.POKUSY_KROKU, lambda: self._co_ostalo(kroky))
            if zle and not self._co_nesedi([MODULY], "odstav"):      # zahltila Home Assistant, naštartuje sa bez nej
                zle = self._opakuj(A.POKUSY_KONTROLY, lambda: self._co_ostalo(kroky))
            if zle:
                raise A.ChybaAktualizacie(" ".join(zle))
        except A.CHYBY as e:
            return a._porucha("navrat", "vetva", e, hned=True)
        poruchy = {p: h for p, h in A.nacitaj_stav().get("poruchy", {}).items() if p != "navrat"}
        A.zapis_stav(rozrobene=None, vetva=None, poruchy=poruchy or None)
        text = (f"Domácnosť je späť na hlavnej verzii {a.verzia()} s nastavením, aké mala pred vetvou"
                f"{' ' + vetva['nazov'] if vetva.get('nazov') else ''}. Čo ste nastavili počas nej, napríklad čas budíka, "
                f"nastavte prosím znova.")
        A.upozorni(self.k, A.NADPIS, text)
        return A.Vysledok(0, text, {"verzia": a.verzia()})

    # --- stráž, kým je vetva zapnutá --------------------------------------------------------------------------------------

    def strazca(self, vydania: list | None):
        """Hodinový beh. Sám nič nenasadí ani nevypne, len povie, čo má človek vedieť. `vydania` sú opravy hlavnej verzie,
        ktoré domácnosť ešte nemá, od najstaršej. None znamená, že sa to teraz nedá zistiť."""
        s = A.nacitaj_stav()
        ma, teraz = dict(s["vetva"]), self.a.cas()
        try:
            vetvy, stiahnute = self._zoznam()
        except ChybaPrikazu:                    # sieť nejde; bezpečnostné opravy hlavnej verzie sa strážia aj bez nej
            vetvy = stiahnute = None
        skodliva, spravy = bool({ma["id"], ma["odtlacok"]} & set(stiahnute or ())), []
        if skodliva:
            spravy.append(("skodliva", f"Vetvu {ma['nazov']}, ktorú máte zapnutú, centrála stiahla ako nebezpečnú. Vráťte sa "
                           f"prosím na hlavnú verziu príkazom {SPAT}, alebo o to požiadajte agenta."))
        if vydania:
            oprava, prve = vydania[-1], ma.setdefault("oprava_od", teraz)
            caka = teraz - prve >= PREVZATIE
            spravy.append(("oprava-14" if caka else f"oprava-{oprava.verzia}", (
                f"S vetvou {ma['nazov']} vám už 14 dní chýba bezpečnostná oprava {oprava.verzia} hlavnej verzie. Odporúčam "
                f"vrátiť sa na hlavnú verziu príkazom {SPAT} a opravu nainštalovať." if caka else
                f"Vyšla bezpečnostná oprava {oprava.verzia} hlavnej verzie, vo vetve {ma['nazov']} ju ešte nemáte. "
                f"{A.tri_vety(oprava.zmeny)} Dostanete ju po návrate na hlavnú verziu ({SPAT}), alebo keď ju prevezme "
                f"vetva.")))
        elif vydania is not None:
            ma.pop("oprava_od", None)
        v = next((v for v in vetvy or () if v["id"] == ma["id"] and v["id"] not in stiahnute), None)
        if v and v["vydania"] and A._novsia(nove := v["vydania"][0]["verzia"], ma["verzia"]):
            spravy.append((f"nove-{nove}", f"Vetva {ma['nazov']} vydala verziu {nove}. Sama sa nenainštaluje, pozriete si ju "
                           f"príkazom bin/domov vetva ukaz {_kratke(ma['id'])}."))
        if v and v["pokracuje"]:
            spravy.append((f"pokracuje-{v['pokracuje']}", f"Vetva {ma['nazov']} má nových zakladateľov a pokračuje inde, "
                           "potvrdili to aj doterajší. Sama sa nezmení, pozriete si ju príkazom "
                           f"bin/domov vetva ukaz {_kratke(v['pokracuje'])}."))
        povedane = {co: kedy for co, kedy in ma.get("povedane", {}).items()
                    if co in {c for c, _ in spravy} or None in (vetvy, vydania)}   # čo teraz nevidno, nie je vyriešené
        # Prvý raz hneď, naliehavé potom raz za týždeň. Upozornenie je jedno, ďalšie by ho prepísalo.
        treba = {co: text for co, text in spravy if co not in povedane
                 or co in ("skodliva", "oprava-14") and teraz - povedane[co] >= A.PORUCHA_ZNOVA}
        if treba and A.upozorni(self.k, A.NADPIS, "\n\n".join(treba.values())):
            povedane.update(dict.fromkeys(treba, teraz))
        ma["povedane"] = povedane
        if ma != s["vetva"]:
            A.zapis_stav(vetva=ma)
        return A.Vysledok(0, " ".join([self.stav_vetou(), SAMO_NIC, *(t for _, t in spravy)]))


def vydanie_meni_rozhovor(v) -> bool:
    return ROZHOVOR_SUBOR in v.zmenene + v.vynechane
