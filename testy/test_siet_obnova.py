"""Obnova nového počítača zo zálohy u iného domu skupiny, od začiatku do konca (docs/ZALOHY.md).

Stroje sú falošné, ale krok 14, bin/domov, program skupiny, šifrovanie aj sťahovanie sú skutočné. Domy sú vymyslené,
databáza je SQLite a sieť medzi domami v pamäti (test_siet_skupina.py). Papierový kód vkladá do trezora test ako človek.
"""

import io
import json
import re
import sys
import tarfile

import pytest

import test_siet_sklad as tss
from test_krok14 import SIETE, Mozog, domov, k, stav  # noqa: F401
from test_siet_skupina import POKOJ, SCHEMA, TREZOR, Siet
from test_siet_zapis import h32

from rd import skupina as S
from rd import zaloha as Z
from rd.kroky import k14_siet as k14
from rd.kroky.k03_trezor import KLUC
from siet import skupina as sk
from siet import sluzba_skupiny as ss
from siet.zapis import ChybaSiete

NOVY_TREZOR = h32("trezor noveho pocitaca")
D = "/var/tmp/redimo-zaloha.aB3dE5fG7h"
PROFIL = f"{k14.PROFIL}/domacnost.json"


class StrojDomu(Mozog):
    """Stroj mozog jedného domu. Program skupiny je skutočný, súbory a databáza sú v pamäti."""

    def __init__(self, uzol, kluc, disk):
        self.uzol, self.kluc, self.disk = uzol, kluc, disk
        super().__init__()

    def program(self, co, *arg, vstup=None):
        subor = self.disk / "zaloha.tgz"
        if co == "zaloha-uloz":
            subor.write_bytes(self.subory[arg[0]])
        stary_kod = "/run/kardea/trezor/skupina_stary_kod" in self.subory
        try:
            kod, riadky = sk.prikaz(self.uzol.j, co, *([str(subor)] if co in ("zaloha-uloz", "zaloha-rozbal") else arg),
                                    vstup=vstup or "", kluc_trezora=lambda: TREZOR if stary_kod else self.kluc)
        except ChybaSiete as e:
            return 1, str(e)
        finally:
            if co == "zaloha-rozbal" and subor.exists():
                self.subory[arg[0]] = subor.read_bytes()
            subor.unlink(missing_ok=True)
        return kod, "\n".join(riadky) + "\n"

    def _mariadb(self, prikaz, vstup):
        if m := re.fullmatch(r"SELECT COUNT\(\*\) FROM (skupina_\w+)(?: WHERE meno='(\w+)')?", prikaz[-1]):
            if 4 not in self.schemy:
                return ""                                                   # tabuľka ešte nie je
            riadky = self.uzol.db.riadky(f"SELECT * FROM {m[1]}")
            return f"{len([r for r in riadky if m[2] in (None, r.get('meno'))])}\n"
        if prikaz[-1].startswith("source "):
            for tabulka, riadky in json.loads(self.subory[prikaz[-1].removeprefix("source ")]).items():
                for r in riadky:
                    hodnoty = ", ".join(["%s"] * len(r))
                    self.uzol.db.zmen(f"REPLACE INTO {tabulka} ({', '.join(r)}) VALUES ({hodnoty})", *r.values())
        return super()._mariadb(prikaz, vstup)

    def _subor(self, prikaz):
        """Príkazy so súbormi, ktoré záloha a obnova používajú."""
        def presun(z, na):
            for c in [c for c in self.subory if c.startswith(z + "/")]:
                self.subory[na + c.removeprefix(z)] = self.subory[c]
        if prikaz[0] == "mariadb-dump":
            vynechat = {p.rpartition(".")[2] for p in prikaz if p.startswith("--ignore-table=")}
            tabulky = [t for t in tss.tabulky(self.uzol.j) if t.startswith("skupina_") and t not in vynechat]
            obsah = {t: self.uzol.db.riadky(f"SELECT * FROM {t}") for t in tabulky}
            self.subory[f"{D}/obsah/databaza.sql"] = json.dumps(obsah).encode()
        elif prikaz[0] == "cp":
            presun(prikaz[2], prikaz[3])
        elif "-czf" in prikaz:
            von = io.BytesIO()
            with tarfile.open(fileobj=von, mode="w:gz") as f:
                for c in [c for c in self.subory if c.startswith(f"{D}/obsah/")]:
                    t = tarfile.TarInfo(c.removeprefix(f"{D}/obsah/"))
                    t.size = len(self.subory[c])
                    f.addfile(t, io.BytesIO(self.subory[c]))
            self.subory[f"{D}/zaloha.tgz"] = von.getvalue()
        elif "-xzf" in prikaz:
            with tarfile.open(fileobj=io.BytesIO(self.subory[f"{D}/zaloha.tgz"])) as f:
                for c in f:
                    self.subory[f"{D}/obsah/{c.name}"] = f.extractfile(c).read()

    def spusti(self, prikaz, **kw):
        out = super().spusti(prikaz, **kw)
        self._subor(prikaz)
        return type(out)(out.kod, f"{D}\n", "") if prikaz[0] == "mktemp" else out


@pytest.fixture
def dom(k, domov, monkeypatch, capsys, tmp_path):
    """Spustí bin/domov na zvolenom stroji a vráti (kód, čo človek uvidel)."""
    monkeypatch.setattr(tss, "SCHEMA", SCHEMA)
    monkeypatch.setattr(sk, "KUSOK", 1000)

    def spusti(stroj, *prikaz, vstup=""):
        k.stroje["mozog"] = stroj
        k.hlasenia.clear()
        monkeypatch.setattr(sys, "stdin", io.StringIO(vstup))
        kod = domov(list(prikaz))
        von = capsys.readouterr()
        spusti.videl += (text := "\n".join([*k.hlasenia, von.out, von.err]))
        return kod, text
    spusti.videl = ""
    return spusti


def test_novy_pocitac_po_kroku_04_sa_obnovi_zo_zalohy_ineho_domu(k, dom, tmp_path):
    s = Siet()
    breza, buk, dub = (s.uzol(m) for m in ("breza", "buk", "dub"))
    breza.zmen("skupina", skupina="nova")
    s.pripoj(breza, buk)
    s.pripoj(breza, dub)
    s.minuty(2)

    # Starý počítač dá zálohu dvom domom a potom zhorí. Sieť domácností ani centrála o tom nevedia.
    stary = StrojDomu(breza, TREZOR, tmp_path)
    assert dom(stary, "siet", "suhlasim")[0] == 0 and S.SLUZBA in stary.bezi
    stary.subory[f"{k14.PROFIL}/roly.json"] = b'{"svetla.kuchyna": "light.kuchyna"}'
    assert dom(stary, "skupina", "zaloha")[0] == 0
    assert not [c for c in stary.subory if c.startswith(D)]                 # nezašifrovaná kópia neostala
    s.minuty(2)
    del s.uzly["breza"]

    # Nový počítač má za sebou kroky 00 až 04: trezor s vlastným kľúčom, žiadny profil.
    novy = StrojDomu(s.uzol("novy", dom=False), NOVY_TREZOR, tmp_path)
    del novy.subory[PROFIL]
    kod, text = dom(novy, "skupina", "obnov")
    assert kod == 1 and "kroky 00 až 04" in text
    novy.subory[KLUC] = b""
    assert dom(novy, "skupina", "stav") == (0, f"{Z.SAMA}\n\n")
    kod, text = dom(novy, "skupina", "obnov", vstup="nic sa necita")
    assert kod == 3 and k14.OBRAZOVKA in text and "siet suhlasim" in text and novy.zapisy == []
    assert k14.OBRAZOVKA in dom(novy, "siet", "stav")[1]
    kod, text = dom(novy, "siet", "suhlasim")
    assert kod == 0 and text.startswith(k14.PRED_OBNOVOU) and novy.zapisy == [k14.SUHLAS]

    # Kód vydá iný dom. Do príkazu sa nedostane, záloha sa sťahuje bez profilu.
    qr = sk.prikaz(buk.j, "vydaj-zalohu", "Dom breza")[1][-1].removeprefix("Text QR kódu: ")
    assert dom(novy, "skupina", "obnov", vstup=qr + "\n")[0] == 0
    assert {k14.SLUZBA, S.SLUZBA} <= novy.bezi and novy.trezor[S.TREZOR_KLUC] and PROFIL not in novy.subory
    kod, text = dom(novy, "skupina", "obnov", "dokonci")
    assert kod == 1 and "ešte nie je stiahnutá" in text
    s.kolo()
    assert "obnov dokonci" in dom(novy, "skupina", "stav")[1]

    # Zálohu otvorí len papierový kód starého počítača, ktorý vloží človek v konzole.
    kod, text = dom(novy, "skupina", "obnov", "dokonci")
    assert kod == 1 and f"domov-trezor vloz {Z.STARY_KOD}" in text and PROFIL not in novy.subory
    novy.trezor[Z.STARY_KOD] = True
    kod, text = dom(novy, "skupina", "obnov", "dokonci")
    assert kod == 3 and "potvrdenie správcu v telefóne" in text and "bin/domov dalsi" in text
    assert novy.subory[f"{k14.PROFIL}/roly.json"] == stary.subory[f"{k14.PROFIL}/roly.json"]
    assert ["chown", "-R", "root:kardea", k14.PROFIL] in novy.volania
    assert not novy.trezor[Z.STARY_KOD] and not [c for c in novy.subory if c.startswith(D) or c == Z.OBNOVA_ZACATA]
    for tajne in (qr, qr.rpartition(":")[2], "tajne"):
        assert tajne not in str(novy.volania) + dom.videl

    # Správca potvrdí nový počítač a ostatné domy ho uznajú. Skupina má ten istý kľúč, krok 14 prejde.
    assert buk.j.domy()[breza.dom.cislo]["kluc"] == breza.j.kluc and ss.stav(novy.uzol.j)["caka_na_spravcu"]
    novy.uzol.dom = breza.dom
    novy.uzol.potvrd(druh="umiestnenie")
    assert not ss.stav(novy.uzol.j)["caka_na_spravcu"]
    s.minuty(12)
    novy.uzol.udaje["stav"] = {"dom": {**POKOJ, "nedostupnych": 7}}
    s.minuty(2)
    for u in (buk, dub):
        assert u.j.domy()[breza.dom.cislo]["kluc"] == novy.uzol.j.kluc and u.j.kluc_skupiny() == novy.uzol.j.kluc_skupiny()
        assert u.j.kopie(breza.dom.cislo, "stav")[0].telo["nedostupnych"] == 7
    k.stroje["mozog"] = novy
    k14.KROK.sprav(k)
    novy.stav_sluzby()
    novy.stav_skupiny()
    assert [ok for ok, _ in stav(k)] == [True, True]
    # Hotovú domácnosť obnova neprepíše, ani obnovenú, ani tú, ktorá tu bola vždy.
    for stroj, prikaz in ((novy, ("obnov", "dokonci")), (StrojDomu(buk, TREZOR, tmp_path), ("obnov",))):
        stroj.subory[KLUC] = b""
        kod, text = dom(stroj, "skupina", *prikaz, vstup=qr)
        assert kod == 1 and ("už domácnosť je" in text)


def test_obnova_bez_udajov_centraly_povie_co_pouzit(k, dom, tmp_path):
    """Kým vydanie nemá údaje centrály, sieť nejde a nový počítač sa u iného domu obnoviť nedá. Nič sa nepokazí."""
    k.vydanie(hlavny=None)
    novy = StrojDomu(Siet().uzol("novy", dom=False), NOVY_TREZOR, tmp_path)
    del novy.subory[PROFIL]
    novy.subory[KLUC] = b""
    kod, text = dom(novy, "skupina", "obnov")
    assert kod == 1 and "zálohy na disku" in text and novy.zapisy == [] and novy.zmeny() == []


def test_zalozenie_skupiny_zapne_sluzbu_a_bez_siete_sa_nezacne(k, dom, tmp_path):
    s = Siet()
    breza = s.uzol("breza")
    stroj = StrojDomu(breza, TREZOR, tmp_path)
    kod, text = dom(stroj, "skupina", "zaloz")
    assert kod == 1 and "krok 14-siet" in text
    assert dom(stroj, "siet", "suhlasim")[0] == 0 and S.JEDNOTKA not in stroj.subory
    assert dom(stroj, "skupina", "zaloz")[0] == 3 and S.SLUZBA in stroj.bezi and stroj.trezor[S.TREZOR_KLUC]
    stroj.bezi.discard(k14.SLUZBA)
    for prikaz in ("odid", "pridaj", "zaloz"):
        kod, text = dom(stroj, "skupina", prikaz)
        assert kod == 1 and "Sieť domácností nebeží" in text                # o odchode by sa ostatní nedozvedeli
    stroj.bezi.add(k14.SLUZBA)
    s.teraz += sk.timedelta(days=1)                                         # založenie nikto nepotvrdil
    dom(stroj, "skupina", "pridaj")
    assert S.SLUZBA not in stroj.bezi and S.JEDNOTKA not in stroj.subory
    assert stroj.pouzivatelia == SIETE
