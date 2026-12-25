#!/usr/bin/env python3
"""Git domu na stroji mozog: domáci sklad, jeho kópie u hostiteľov a ponuka pre ostatné domácnosti (docs/SIET.md, Git domu).

Beží pod používateľom redimo-git, ktorý v dome nič nemení. Spúšťa ho rd/git.py z počítača domácnosti a časovač. Čo príde
od hostiteľa, odovzdá len ako návrh pre kardea_navrhy.py a rozhoduje o ňom človek. Cudzí kód sa tu nikdy nespustí.

  kardea_git.py zosulad       nová hlavná verzia z vydania, doplnky z domu a rozhodnuté návrhy do vetvy domov
  kardea_git.py stav
  kardea_git.py adresa | server | novy-kluc | skus | pridaj | odpoj        pripojenie hostiteľa
  kardea_git.py posli | stiahni | ponechaj                                 na pokyn človeka
  kardea_git.py dobehni       z časovača: pošle, čo sa zmenilo, hostiteľom, pri ktorých to človek zapol
  kardea_git.py ponukni | prijmi                                           ponuka ako súbor, von a dnu
  kardea_git.py skontroluj    balík, ktorý má ísť do siete: súbory a zmeny pre človeka, ktorý ho schvaľuje

Podrobnosti príkazu sú JSON na vstupe, odpoveď je JSON na výstupe, vety pre človeka v poli "vety". Kód 0 = v poriadku,
1 = nedá sa, 2 = chybné použitie. Prístupy k hostiteľom číta zo súboru, ktorý mu z trezora podá systemd.
"""
from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile
import time
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path

_TU = Path(__file__).resolve()
sys.path.insert(0, str(_TU.parent))
sys.path.append(str(next((p for p in (_TU.parent, _TU.parents[2]) if (p / "siet").is_dir()), _TU.parent)))
import kardea_balik
import kardea_domacnost
import kardea_navrhy as kn
from siet import git_domu as gd
from siet import ponuka as po
from siet.ponuka import git, riadok
from siet.zapis import UZOL_RE, ChybaSiete

KDE, BUNDLE = Path("/var/lib/redimo-git"), Path("/opt/kardea/git/hlavna.bundle")
TAJNE = "git_zrkadla"                       # súbor od systemd: {meno zrkadla: token alebo súkromný kľúč}
NAJVIAC_VSTUP = 4 * 1024 * 1024
NAJVIAC_ROZDIEL = 200_000
NAJVIAC_ZRKADIEL = 8
OPIS = "opis zmeny"


def _chyba(dovod: str, text: str) -> ChybaSiete:
    return ChybaSiete(dovod, text)


# --- kontroly ----------------------------------------------------------------------------------------------------------


def pre_hostitela(cesta: str, obsah: bytes) -> list:
    """Čo nesmie k hostiteľovi. V správe zápisu len tajomstvo, v súbore aj osobný údaj."""
    nalezy = kn.udaje("sprava.txt" if cesta == gd.SPRAVA else cesta, obsah)
    return [n for n in nalezy if n.startswith(kardea_balik.DRUHY["tajomstvo"])] if cesta == gd.SPRAVA else nalezy


def pre_siet(sklad, hlavna: str, profil):
    """Kontrola ponuky: údaje produktu v celom súbore a mená, izby a zariadenia domácnosti v riadkoch, ktoré pribudli."""
    def kontrola(cesta: str, obsah: bytes) -> list:
        stary = git(sklad, "cat-file", "blob", f"{hlavna}:{cesta}", over=False).stdout if cesta != OPIS else b""
        zname = set(stary.splitlines())
        nove = b"\n".join(r for r in obsah.splitlines() if r not in zname)
        doma = {d for _, _, d in kardea_balik.najdi_udaje({"opis.txt" if cesta == OPIS else cesta: nove}, profil)} - {"interny_odkaz"}
        return kn.udaje(cesta, obsah) + [kardea_balik.DRUHY.get(d, d) for d in sorted(doma)]
    return kontrola


# --- sklad a jeho stav -------------------------------------------------------------------------------------------------


@contextlib.contextmanager
def _zamok(kde: Path, cakaj: bool = True):
    """Vráti, či ho máme. Časovač nečaká, skúsi to nabudúce."""
    kde.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:                     # Windows, len pri vývoji
        yield True
        return
    with open(kde / ".zamok", "w", encoding="utf-8") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (0 if cakaj else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        yield True


def zapis_z_balika(cesta: Path) -> str:
    """Zápis hlavnej verzie z hlavičky `hlavna.bundle`. Súbor je z overeného vydania."""
    with cesta.open("rb") as f:
        m = re.match(rb"# v2 git bundle\n([0-9a-f]{40}) refs/heads/main\n\n", f.read(200))
    if not m:
        raise _chyba("hlavna", "Súbor s hlavnou verziou je poškodený. Spustite bin/domov sprav 16-git.")
    return m[1].decode("ascii")


class GitDomu:
    def __init__(self, kde=KDE, doplnky=kn.km.DOPLNKY, bundle=BUNDLE, docasne=None, tajne=None, profil=None, teraz=time.time):
        self.kde, self.doplnky, self.bundle, self._profil = Path(kde), Path(doplnky), Path(bundle), profil
        self.domov, self.cudzie = self.kde / "domov.git", self.kde / "zrkadla.git"
        self.ponuky = self.kde / "ponuky"
        self.hlavna, self.karantena = self.ponuky / "hlavna.git", self.ponuky / "karantena.git"
        self.docasne, self._pristupy = docasne, tajne or {}
        self._teraz = lambda: int(teraz())

    # --- stav.json ---

    def _nacitaj(self) -> dict:
        prazdny = {"hlavna": "", "bije": [], "doplnky": {}, "navrhy": {}, "uzol": "", "zrkadla": [], "porucha": "", "nespojene": {}}
        try:
            s = json.loads((self.kde / "stav.json").read_text(encoding="utf-8"))
            for z in s["zrkadla"]:
                gd.Zrkadlo(**z)
            return {**prazdny, **s}
        except FileNotFoundError:
            return prazdny
        except (ValueError, KeyError, TypeError):
            raise _chyba("stav", f"Zoznam pripojených hostiteľov v {self.kde / 'stav.json'} je poškodený. Obnovte ho zo zálohy stroja "
                                 "mozog, alebo súbor odložte a hostiteľa pripojte znova.") from None

    def _uloz(self, s: dict) -> None:
        kardea_balik.uloz(self.kde / "stav.json", (json.dumps(s, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))

    @contextlib.contextmanager
    def _praca(self, cakaj: bool = True):
        """Stav pod zámkom, None keď ho drží iný. Uloží sa aj po chybe, časť práce už mohla byť hotová."""
        with _zamok(self.kde, cakaj) as mam:
            if not mam:
                yield None
                return
            s = self._nacitaj()
            try:
                yield s
            finally:
                self._uloz(s)

    def _tajne(self, meno: str) -> str:
        if not self._pristupy.get(meno):
            raise _chyba("pristup", f"V trezore nie je prístup k hostiteľovi {meno}. Pripojte ho znova: bin/domov git pripoj <adresa>.")
        return self._pristupy[meno]

    # --- domáci sklad ---

    def _zaloz(self, s: dict) -> None:
        for sklad in (self.domov, self.cudzie):
            if not (sklad / "HEAD").is_file():
                gd.zaloz(sklad)
                if sklad == self.domov:              # nový sklad si doplnky aj hlavnú verziu vezme znova
                    s.update(hlavna="", doplnky={}, navrhy={})

    def _vydanie(self, s: dict) -> None:
        """Hlavná verzia, ktorá v dome naozaj beží, aj po návrate na predošlú."""
        if not self.bundle.is_file() or (zapis := zapis_z_balika(self.bundle)) == s["hlavna"]:
            return
        with _zamok(self.ponuky):
            po.obnov_hlavnu(self.bundle, zapis, self.hlavna)
            po.zaloz_karantenu(self.hlavna, self.karantena)
        git(self.domov, "fetch", "-q", "--no-tags", "--no-write-fetch-head", str(self.hlavna.resolve()),
            "+refs/heads/main:refs/redimo/vydanie", nastavenie=("protocol.file.allow=always",))
        gd.nastav_hlavnu(self.domov, zapis)
        s.update(hlavna=zapis, doplnky={})

    def _over_doplnok(self, meno: str, objekt: str) -> str:
        """Prečo doplnok do Gitu domu nesmie, prázdny text keď smie. Do vetvy domov sa dostane len to, čo z nej smie aj odísť."""
        spolu, subory = 0, git(self.doplnky, "ls-tree", "-r", "-z", "-l", objekt).split(b"\0")[:-1]
        if len(subory) > po.MAX_SUBOROV:
            return f"má viac než {po.MAX_SUBOROV} súborov"
        for polozka in subory:
            hlavicka, cesta = polozka.split(b"\t", 1)
            rezim, _, blob, velkost = hlavicka.decode("ascii").split()
            cesta = f"{meno}/{cesta.decode('utf-8', 'replace')}"
            if rezim not in po.REZIMY:
                return "obsahuje odkaz alebo cudzí sklad"
            spolu += int(velkost)
            if spolu > po.MAX_ROZBALENE:
                return "je väčší než 16 MiB"
            try:
                po._over_cestu(cesta)
            except ChybaSiete:
                return f"má súbor s nedovoleným názvom {kn.cisty(cesta, 80)}"
            if nalezy := pre_hostitela(cesta, git(self.doplnky, "cat-file", "blob", blob)):
                return f"má v súbore {kn.cisty(cesta, 80)} údaj, ktorý do Gitu nepatrí: {nalezy[0]}"
        return ""

    def _prenes(self, objekt: str) -> str:
        balik = git(self.doplnky, "pack-objects", "--revs", "--stdout", "-q", vstup=f"{objekt}\n".encode("ascii"))
        git(self.domov, "unpack-objects", "-q", vstup=balik)
        return gd.strom_s(self.domov, objekt, kn.ZNACKA, None)        # kto doplnok napísal, je vec domu

    def _doplnky(self, s: dict):
        """Strom priečinka `doplnky/` podľa toho, čo v dome beží. Doplnok s údajom, ktorý von nesmie, ostane v poslednej dobrej verzii."""
        d = gd.hlava(self.domov, gd.DOMOV)
        stary = gd.podstrom(self.domov, d) if d else None
        if not (self.doplnky / ".git").is_dir() or not (hlava := gd.hlava(self.doplnky, gd.DOMOV)):
            return stary
        strom, zname = None, {}
        for polozka in git(self.doplnky, "ls-tree", "-d", "-z", hlava).split(b"\0")[:-1]:
            hlavicka, meno = polozka.decode("utf-8", "replace").split("\t", 1)
            objekt = hlavicka.split()[2]
            if not kardea_balik.RE_MENO.fullmatch(meno):
                continue
            zname[meno] = s["doplnky"].get(meno)
            if not zname[meno] or zname[meno]["zdroj"] != objekt or zname[meno]["dovod"]:
                dovod = self._over_doplnok(meno, objekt)
                zname[meno] = {"zdroj": objekt, "strom": "" if dovod else self._prenes(objekt), "dovod": dovod}
            obsah = zname[meno]["strom"] or stary and gd.podstrom(self.domov, stary, meno)
            if obsah:
                strom = gd.strom_s(self.domov, strom, meno, obsah)
        s["doplnky"] = zname
        return strom

    def _rozhodnute(self, s: dict, navrhy: list, doplnky) -> None:
        """Čo človek schválil alebo vrátil. Vetva domov má v histórii zápis, ktorý schválil, a obsah, ktorý v dome platí."""
        s["nespojene"] = {}
        for n in sorted(navrhy, key=lambda n: n["cislo"]):
            zapis, stav = n["zapis"], n["stav"]
            if stav not in ("schvaleny", "vrateny", "neuspesny") or s["navrhy"].get(zapis) == stav:
                continue
            try:
                bije = gd.prijmi_do_domu(self.domov, self.cudzie, zapis, n["vetva"], doplnky, self._teraz()) if stav == "schvaleny" else \
                    gd.odober_navrh(self.domov, zapis, self._teraz())
            except ChybaSiete as e:
                if e.dovod != "nemam":               # karanténa sa stratila aj so zápisom; doplnky z neho prídu z domu
                    raise
                bije = []
            if bije:
                s["nespojene"][str(n["cislo"])] = bije
            else:
                s["navrhy"][zapis] = stav

    def _zosulad(self, s: dict, navrhy=None) -> None:
        self._zaloz(s)
        self._vydanie(s)
        doplnky = self._doplnky(s)
        if gd.hlava(self.domov, gd.DOMOV):
            if navrhy is not None:
                self._rozhodnute(s, navrhy, doplnky)
        if doplnky or gd.hlava(self.domov, gd.DOMOV):
            gd.zapis_doplnky(self.domov, doplnky, self._teraz())
        if s["hlavna"]:
            s["bije"] = gd.spoj(self.domov, self._teraz())

    def zosulad(self, vstup: dict) -> dict:
        with self._praca() as s:
            s["porucha"] = "nedokončilo sa zosúladenie."
            try:
                self._zosulad(s, vstup.get("navrhy", ()))
            except ChybaSiete as e:
                s["porucha"] = str(e)
                raise
            s["porucha"] = ""
        return self.stav({})

    def _vety(self, s: dict) -> list:
        vety = [f"Doplnok {m} v Gite domu ostal v predošlej podobe, lebo {d['dovod']}." for m, d in s["doplnky"].items() if d["dovod"]]
        vety += [f"Návrh č. {c} platí v dome, do Gitu domu sa však nepremietol, bije sa s inou zmenou v súboroch: "
                 f"{kn.cisty(', '.join(b), 300)}. Nech ju agent u hostiteľa spojí s vetvou domov." for c, b in s["nespojene"].items()]
        if s["bije"]:
            vety.append(f"Nová hlavná verzia a vaša zmena programu sa bijú v súboroch: {kn.cisty(', '.join(s['bije']), 400)}. Dom beží ďalej, "
                        "vaša zmena ostala vo vetve domov. Nech ju agent u hostiteľa spojí s vetvou hlavna, potom spustite bin/domov git "
                        "stiahni.")
        return vety

    def stav(self, _: dict) -> dict:
        s = self._nacitaj()
        hlavy = {v: gd.hlava(self.domov, v) if (self.domov / "HEAD").is_file() else None for v in (gd.HLAVNA, gd.DOMOV)}
        zrkadla = [{"meno": z.meno, "adresa": z.adresa, "samo": z.samo, "chyba": z.chyba, "pokusov": z.pokusov,
                    "aktualne": all(h is None or z.poslane.get(v) == h for v, h in hlavy.items())} for z in self._zrkadla(s)]
        return {"hlavna": s["hlavna"], "vetvy": hlavy, "bije": s["bije"], "zrkadla": zrkadla, "vety": self._vety(s),
                "doplnky": sorted(m for m, d in s["doplnky"].items() if not d["dovod"])}

    # --- hostitelia ---

    @staticmethod
    def _zrkadla(s: dict) -> list:
        return [gd.Zrkadlo(**z) for z in s["zrkadla"]]

    @staticmethod
    def _zapis_zrkadlo(s: dict, z: gd.Zrkadlo) -> None:
        s["zrkadla"] = [asdict(z) if x["meno"] == z.meno else x for x in s["zrkadla"]]

    def _vyber(self, s: dict, meno) -> list:
        zrkadla = [z for z in self._zrkadla(s) if meno in (None, z.meno)]
        if not zrkadla:
            raise _chyba("zrkadlo", f"Hostiteľ {kn.cisty(meno, 60)} pripojený nie je. Pripojených vypíše bin/domov git stav." if meno else
                         "Žiadny hostiteľ nie je pripojený. Dom má svoj Git aj bez neho. Pripojíte ho: bin/domov git pripoj <adresa>.")
        return zrkadla

    def adresa(self, vstup: dict) -> dict:
        """Meno, pod ktorým bude hostiteľ v dome vystupovať. Tá istá adresa má vždy to isté."""
        a = gd.rozober_adresu(vstup["adresa"])
        zrkadla = self._zrkadla(self._nacitaj())
        if zname := next((z for z in zrkadla if z.adresa == a.text), None):
            return {**asdict(a), "meno": zname.meno, "pripojene": True, "samo": zname.samo}
        if len(zrkadla) >= NAJVIAC_ZRKADIEL:
            raise _chyba("zrkadlo", f"Pripojených je už {NAJVIAC_ZRKADIEL} hostiteľov. Najprv niektorého odpojte.")
        casti = a.host.split(".")
        zaklad = re.sub(r"[^a-z0-9]+", "-", casti[-2] if len(casti) > 1 and not casti[-1].isdigit() else a.host).strip("-")[:30] or "server"
        mena = {z.meno for z in zrkadla}
        return {**asdict(a), "meno": next(m for i in range(1, 99) if (m := zaklad if i == 1 else f"{zaklad}-{i}") not in mena),
                "pripojene": False, "samo": False}

    def server(self, vstup: dict) -> dict:
        return {"kluce": gd.kluce_servera(gd.rozober_adresu(vstup["adresa"]))}

    def novy_kluc(self, _: dict) -> dict:
        sukromny, verejny = gd.novy_kluc(self.docasne)
        return {"sukromny": sukromny.decode("ascii"), "verejny": verejny}

    def _zrkadlo(self, vstup: dict) -> gd.Zrkadlo:
        z = gd.Zrkadlo(vstup["meno"], gd.rozober_adresu(vstup["adresa"]).text, vstup.get("server", ""), vstup.get("samo", False) is True)
        if not gd.VETVA.fullmatch(z.meno):
            raise _chyba("zrkadlo", "Meno hostiteľa smie mať len malé písmená bez diakritiky, číslice, pomlčku a podčiarkovník.")
        return z

    def skus(self, vstup: dict) -> dict:
        """Či prístup funguje a smie zapisovať. U hostiteľa sa nič nezmení."""
        z, h = self._zrkadlo(vstup), gd.hlava(self.domov, gd.DOMOV)
        if not h:
            raise _chyba("prazdny", "Git domu je zatiaľ prázdny, nie je čo poslať. Spustite bin/domov sprav 16-git a skúste to znova.")
        gd._spojenie(self.domov, z, lambda _: vstup["tajne"], self.docasne, "ls-remote", "--heads", None)
        gd._spojenie(self.domov, z, lambda _: vstup["tajne"], self.docasne, "push", "--dry-run", "--porcelain", None,
                     f"{h}:refs/heads/{gd.DOMOV}")
        return {}

    def pridaj(self, vstup: dict) -> dict:
        nove = self._zrkadlo(vstup)
        with self._praca() as s:
            stare = next((z for z in self._zrkadla(s) if z.meno == nove.meno), None)
            if stare and stare.adresa != nove.adresa:
                raise _chyba("zrkadlo", f"Meno {nove.meno} už má iný hostiteľ. Najprv ho odpojte: bin/domov git odpoj {nove.meno}.")
            if stare:
                nove = replace(nove, server=nove.server or stare.server, poslane=stare.poslane)
            s["zrkadla"] = [*(x for x in s["zrkadla"] if x["meno"] != nove.meno), asdict(nove)]
        return {}

    def odpoj(self, vstup: dict) -> dict:
        with self._praca() as s:
            z = self._vyber(s, vstup["meno"])[0]
            s["zrkadla"] = [x for x in s["zrkadla"] if x["meno"] != z.meno]
            if (self.cudzie / "HEAD").is_file():
                for ref in riadok(self.cudzie, "for-each-ref", "--format=%(refname)", f"refs/heads/{z.meno}/").split():
                    git(self.cudzie, "update-ref", "-d", ref)
        return {"meno": z.meno, "adresa": z.adresa}

    def posli(self, vstup: dict) -> dict:
        """Hostiteľ, ktorý nejde, ostatných nezdrží."""
        vety, chyby = [], 0
        with self._praca() as s:
            self._zosulad(s)
            zrkadla = [z for z in self._vyber(s, vstup.get("meno")) if z.samo or not vstup.get("len_samo")]
            for z in zrkadla:
                try:
                    self._zapis_zrkadlo(s, gd.posli(self.domov, z, self._tajne, pre_hostitela, self.docasne, znova=True))
                    vety.append(f"{z.meno}: má všetko, čo dom.")
                except ChybaSiete as e:
                    chyby += 1
                    self._zapis_zrkadlo(s, replace(getattr(e, "zrkadlo", z), chyba=e.dovod))
                    vety.append(f"{z.meno}: {e}" + (" bin/domov git stiahni" if e.dovod == "rozislo" else ""))
            vety += self._vety(s)
        return {"ok": not chyby, "poslane": len(zrkadla) - chyby, "vety": vety}

    def dobehni(self, _: dict) -> dict:
        with self._praca(cakaj=False) as s:
            if s is None:
                return {"vety": []}
            self._zosulad(s)
            zrkadla, vety = gd.dobehni(self.domov, self._zrkadla(s), self._tajne, pre_hostitela, self._teraz(), self.docasne)
            s["zrkadla"] = [asdict(z) for z in zrkadla]
        return {"vety": vety}

    # --- od hostiteľa ---

    def stiahni(self, vstup: dict) -> dict:
        """Z každého hostiteľa najviac jeden návrh. `ponechaj` je zmena, ktorá sa návrhom stať nemôže, a človek smie potvrdiť stav domu."""
        vety, navrhy, ponechaj, chyby = [], {}, {}, 0
        vetva = vstup.get("vetva") or gd.DOMOV
        with self._praca() as s:
            self._zosulad(s)
            for z in self._vyber(s, vstup.get("meno")):
                try:
                    n = gd.stiahni(self.domov, self.cudzie, z, self._tajne, pre_hostitela, self.docasne, vetva=vetva)
                    if n is None:
                        vety.append(f"{z.meno}: vo vetve {vetva} nie je nič, čo by dom nemal.")
                    elif n.hlava not in navrhy and n.hlava not in ponechaj:
                        navrh, dovod = self._navrh(s, n, vstup.get("zamietnute", ()))
                        if navrh:
                            navrhy[n.hlava] = navrh
                        else:
                            ponechaj[n.hlava] = {"zrkadlo": z.meno, "vetva": vetva, "zapis": n.hlava, "dovod": f"{z.meno}: {dovod}"}
                except ChybaSiete as e:
                    chyby += 1
                    vety.append(f"{z.meno}: {e}")
        return {"ok": not chyby or bool(navrhy or ponechaj), "vety": vety, "navrhy": list(navrhy.values()), "ponechaj": list(ponechaj.values())}

    def _navrh(self, s: dict, n: gd.Navrh, zamietnute) -> tuple:
        """(návrh pre kardea_navrhy.py, "") alebo (None, prečo z neho návrh nebude)."""
        if n.hlava in zamietnute:
            return None, "zmenu, ktorá je vo vetve, ste už zamietli."
        kw = {"prostredie": gd.vidi_dom(self.domov), "strop": True}
        moja, hlavna = gd.hlava(self.domov, gd.DOMOV), gd.hlava(self.domov, gd.HLAVNA)
        strom, bije = gd.spoj_stromy(self.cudzie, moja, n.hlava, **kw)
        voci = gd.ocakavany(self.cudzie, moja, n.hlava, hlavna, **kw)
        zmeny = [(d, c, o) for d, c, _, o in po._zmeny(self.cudzie, voci, strom, **kw)]
        doplnky = {c.partition("/")[2]: (d, o) for d, c, o in zmeny if c.startswith(gd.DOPLNKY + "/") and not c.endswith("/" + kn.ZNACKA)}
        bije += [c for c in doplnky if s["doplnky"].get(c.partition("/")[0], {}).get("dovod")]        # doma je novšia podoba
        if bije:
            return None, f"zmena sa bije so stavom domu v súboroch: {kn.cisty(', '.join(bije), 300)}."
        program = [(d, c) for d, c, _ in zmeny if not c.startswith(gd.DOPLNKY + "/")]
        if not doplnky and not program:
            return None, "zmeny vo vetve spolu nič nemenia, dom to už takto má."
        subory = {c: None if d == "D" else base64.b64encode(git(self.cudzie, "cat-file", "blob", o, **kw)).decode("ascii")
                  for c, (d, o) in doplnky.items()}
        zaklad = gd.hlava(self.doplnky, gd.DOMOV) if (self.doplnky / ".git").is_dir() else None
        if zaklad is None:
            raise _chyba("doplnky", "Priečinok doplnkov ešte nie je pripravený. Spustite bin/domov sprav 16-git.")
        return {"navrh": {"zaklad": zaklad, "sprava": self._sprava(n, **kw), "subory": subory},
                "hostitel": {"zrkadlo": n.zrkadlo, "vetva": n.vetva, "zapis": n.hlava, "program": program,
                             "rozdiel": self._rozdiel(voci, strom, **kw) if program else ""}}, ""

    def _sprava(self, n: gd.Navrh, **kw) -> str:
        """Čo k zmene napísal autor. S osobným údajom sa do zoznamu návrhov nedostane."""
        text = kn.cisty(git(self.cudzie, "log", "-1", "--format=%B", n.hlava, **kw).decode("utf-8", "replace"), 1500)
        return text if text and not kn.udaje(OPIS, text.encode("utf-8")) else f"Zmena z vetvy {n.vetva} u hostiteľa"

    def _rozdiel(self, od: str, po_: str, **kw) -> str:
        text = git(self.cudzie, "diff-tree", "-p", "-r", "--no-renames", "--no-ext-diff", "--no-textconv", od, po_, "--", ".",
                   f":(exclude){gd.DOPLNKY}", **kw).decode("utf-8", "replace")
        if len(text) <= NAJVIAC_ROZDIEL:
            return text
        return text[:NAJVIAC_ROZDIEL] + "\n… Rozdiel je dlhší, než sa tu zmestí. Zvyšok si pozrite u hostiteľa skôr, než zmenu schválite."

    def ponechaj(self, vstup: dict) -> dict:
        with self._praca() as s:
            z = self._vyber(s, vstup["zrkadlo"])[0]
            if vstup["vetva"] != gd.DOMOV or gd.hlava(self.cudzie, f"{z.meno}/{gd.DOMOV}") != vstup["zapis"]:
                raise _chyba("zapis", "Vetva u hostiteľa sa medzitým zmenila. Spustite bin/domov git stiahni znova.")
            gd.ponechaj_dom(self.domov, self.cudzie, vstup["zapis"], self._teraz())
        return {"vety": ["Platí stav domu. Zmena od hostiteľa ostala len v histórii. Teraz sa dá znova posielať: bin/domov git posli"]}

    # --- ponuka ---

    def _uzol(self, s: dict, zo_siete) -> str:
        """Kód, pod ktorým dom ponúka. Dom, ktorý ešte v sieti nie je, má vlastný náhodný a nič o ňom neprezrádza."""
        if isinstance(zo_siete, str) and UZOL_RE.fullmatch(zo_siete):
            return zo_siete
        s["uzol"] = s["uzol"] or novy_uzol()
        return s["uzol"]

    def ponukni(self, vstup: dict) -> dict:
        with self._praca() as s:
            self._zosulad(s)
            hlavna, d = gd.hlava(self.domov, gd.HLAVNA), gd.hlava(self.domov, gd.DOMOV)
            if not hlavna:
                raise _chyba("hlavna", "Dom ešte nemá hlavnú verziu z vydania, nad ktorou by ponuka bola. Príde s najbližšou aktualizáciou.")
            if s["bije"]:
                raise _chyba("zaklad", self._vety(s)[-1])
            strom, mozne = self._co_ponuknut(s, hlavna, d, vstup)
            if strom is None:
                return {"mozne": mozne}
            nad = riadok(self.domov, "commit-tree", strom, "-p", hlavna, vstup=b"ponuka\n", prostredie=gd._podpis_domu(self._teraz()))
            p = po.vytvor(self.domov, hlavna, nad, self._uzol(s, vstup.get("uzol")), vstup["opis"],
                          datetime.fromtimestamp(self._teraz(), timezone.utc), pre_siet(self.domov, hlavna, self._mena()))
        return {"balik": base64.b64encode(p.balik).decode("ascii"), "sha256": p.sha256, "zapis": p.zapis, "subory": p.subory}

    def _mena(self):
        return self._profil or kardea_domacnost.nacitaj(os.environ.get(kardea_domacnost.PREMENNA_CESTA)
                                                        or kardea_domacnost.PREDVOLENA_CESTA)

    def _co_ponuknut(self, s: dict, hlavna: str, d: str, vstup: dict) -> tuple:
        """(strom ponuky, None), alebo (None, čo sa ponúknuť dá). Bez výslovného výberu sa neponúkne nič."""
        nase = gd.podstrom(self.domov, d)
        bez = gd.strom_s(self.domov, d, gd.DOPLNKY, None)
        mame = {m: gd.podstrom(self.domov, nase, m) for m in s["doplnky"]} if nase else {}
        program = bez != riadok(self.domov, "rev-parse", f"{hlavna}^{{tree}}")
        vybrane, chce_program = vstup.get("doplnky", []), vstup.get("program") is True
        if not vybrane and not chce_program:
            return None, {"doplnky": sorted(m for m, o in mame.items() if o), "program": program}
        for m in vybrane:
            if (s["doplnky"].get(m) or {}).get("dovod"):
                raise _chyba("doplnok", f"Doplnok {m} sa ponúknuť nedá, lebo {s['doplnky'][m]['dovod']}.")
            if not mame.get(m):
                raise _chyba("doplnok", f"Doplnok {kn.cisty(m, 40)} v dome nie je. Čo sa dá ponúknuť, vypíše bin/domov git ponukni.")
        if chce_program and not program:
            raise _chyba("program", "Program má dom presne ako hlavná verzia, v ňom nie je čo ponúknuť.")
        doplnky = gd.podstrom(self.domov, hlavna)
        for m in vybrane:
            doplnky = gd.strom_s(self.domov, doplnky, m, mame[m])
        return gd.strom_s(self.domov, bez if chce_program else hlavna, gd.DOPLNKY, doplnky), None

    def prijmi(self, vstup: dict) -> dict:
        """Cudzí balík ako súbor. Overí sa a uloží do karantény, nič z neho sa nespustí. Mená domácnosti sa k nemu nepúšťajú."""
        balik = self._balik(vstup)
        with _zamok(self.ponuky):
            zaklad = po.zaklad_balika(balik)
            p = po.prijmi(self.hlavna, self.karantena, balik, hashlib.sha256(balik).hexdigest(), zaklad, None, kn.udaje)
            subory = {c: git(self.karantena, "cat-file", "blob", f"{p.zapis}:{c}") for d, c in p.subory if d != "D"}
            opis = kn.cisty(git(self.karantena, "log", "-1", "--format=%B", p.zapis).decode("utf-8"), 2000)
        rizika = self._rizika(subory)
        return {"uzol": p.uzol, "sha256": hashlib.sha256(balik).hexdigest(), "zapis": p.zapis, "opis": opis,
                "subory": p.subory, "pozor": rizika[:kn.NAJVIAC_RIZIK], "pozor_spolu": len(rizika)}

    def _balik(self, vstup: dict) -> bytes:
        if not (self.hlavna / "HEAD").is_file():
            raise _chyba("hlavna", "Dom ešte nemá hlavnú verziu z vydania, s ktorou by ponuku porovnal. Príde s najbližšou aktualizáciou.")
        return base64.b64decode(vstup["balik"], validate=True)

    @staticmethod
    def _rizika(subory: dict) -> list:
        return [f"{kn.cisty(c, 120)}, riadok {r}, {druh}: {text}" for c, r, druh, text in kardea_balik.najdi_rizika(subory)]

    def skontroluj(self, vstup: dict) -> dict:
        """Balík, ktorý má ísť do siete. Prejde kontrolou ako ponuka, aj na mená domácnosti, a čo sa prečítať nedá, neprejde. Vráti
        súbory a presné zmeny, aby človek videl, čo schvaľuje. Nikam sa neuloží."""
        balik = self._balik(vstup)
        with _zamok(self.ponuky), tempfile.TemporaryDirectory(prefix="odchod-", dir=self.ponuky) as d:
            karantena, zaklad = Path(d, "karantena.git"), po.zaklad_balika(balik)
            po.zaloz_karantenu(self.hlavna, karantena)
            p = po.prijmi(self.hlavna, karantena, balik, hashlib.sha256(balik).hexdigest(), zaklad, None,
                          pre_siet(self.hlavna, zaklad, self._mena()))
            opis = kn.cisty(git(karantena, "log", "-1", "--format=%B", p.zapis).decode("utf-8"), 2000)
            rozdiel = git(karantena, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", zaklad,
                          p.zapis).decode("utf-8", "replace")
        if len(rozdiel) > NAJVIAC_ROZDIEL:
            raise _chyba("velkost", "Zmena má viac textu, než človek pred odoslaním prečíta. Rozdeľte ju na menšie.")
        return {"opis": opis, "subory": p.subory, "rozdiel": rozdiel}


def novy_uzol() -> str:
    return "uzol-" + "".join(secrets.choice("bcdfghjklmnpqrstvwxz") for _ in range(10))


# --- príkazy -------------------------------------------------------------------------------------------------------------

PRIKAZY = {p.replace("_", "-"): p for p in ("zosulad", "stav", "adresa", "server", "novy_kluc", "skus", "pridaj", "odpoj", "posli",
                                            "stiahni", "ponechaj", "dobehni", "ponukni", "prijmi", "skontroluj")}


def _pristupy() -> dict:
    """Prístupy od systemd. Do prostredia ani na disk sa nedostanú."""
    cesta = Path(os.environ.get("CREDENTIALS_DIRECTORY", "/nikde")) / TAJNE
    try:
        von = json.loads(cesta.read_text(encoding="utf-8"))
        return von if isinstance(von, dict) else {}
    except (OSError, ValueError):
        return {}


def _bezpecne(praca) -> dict:
    """Hlásenie knižnice môže niesť čokoľvek, preto z neho ide von len druh."""
    try:
        return {"ok": True, **praca()}
    except ChybaSiete as e:
        return {"ok": False, "dovod": e.dovod, "vety": [str(e)]}
    except kardea_domacnost.ChybaProfilu:
        return {"ok": False, "dovod": "profil", "vety": ["Profil domácnosti chýba alebo nie je platný. Spustite krok 06-domacnost."]}
    except (KeyError, TypeError, ValueError, AttributeError, binascii.Error) as e:
        return {"ok": False, "dovod": "vstup", "vety": [f"Podrobnosti príkazu nemajú správny tvar ({type(e).__name__})."]}
    except Exception as e:
        return {"ok": False, "dovod": "ine", "vety": [f"Git domu to nespracoval ({type(e).__name__}). Skontrolujte miesto na disku "
                                                      "stroja mozog a skúste to znova."]}


def main(argv: list, dom: GitDomu | None = None, vstup=None) -> int:
    praca = PRIKAZY.get(argv[0]) if len(argv) == 1 else None
    if praca is None:
        print(f"Použitie: kardea_git.py {' | '.join(PRIKAZY)}", file=sys.stderr)
        return 2
    text = "" if argv[0] == "dobehni" else (vstup or sys.stdin).read(NAJVIAC_VSTUP)
    with contextlib.ExitStack() as upratat:
        if dom is None:
            docasne = os.environ.get("RUNTIME_DIRECTORY") or upratat.enter_context(tempfile.TemporaryDirectory())
            dom = GitDomu(docasne=docasne, tajne=_pristupy())
        v = _bezpecne(lambda: getattr(dom, praca)(json.loads(text or "{}")))
    print(json.dumps(v, ensure_ascii=False))
    return 0 if v["ok"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    os.umask(0o077)
    sys.exit(main(sys.argv[1:]))
