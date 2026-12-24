"""Krok 14-siet, príkaz bin/domov siet, služba siete a jej ochrana. Stroj, knižnica aj pravidlá siete sú falošné."""
import asyncio
import importlib.machinery
import importlib.util
import ipaddress
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

from rd import kroky as K
from rd import skupina as S
from rd import zaloha as Z
from rd.kroky import k03_trezor as k03
from rd.kroky import k04_ha as k04
from rd.kroky import k06_domacnost as k06
from rd.kroky import k09_moduly as k09
from rd.kroky import k14_siet as k14
from rd.stroj import ChybaPrikazu, Stroj, Vystup, len_cita

from test_siet_sklad import HLAVNY, POVERENIE, novy_sklad
from test_siet_spojenie import Internet, Kniznica, zoznam
from test_siet_vymena import ZACIATOK, Podpisany, Siet, kluc
from test_siet_zapis import h32, kod, par, vydany

from siet import most
from siet import ochrana_siet as oc
from siet import skupina
from siet import sluzba_siet as sl
from siet import sluzba_skupiny as ss
from siet import spojenie as sp
from siet import vymena as vy
from siet.zapis import ChybaSiete, proto

REPO = k14.REPO
TERAZ = int(datetime(2027, 1, 12, 12, tzinfo=timezone.utc).timestamp())
PREUKAZ_CENTRALY = vydany("centrala", do="2031-01-01")
UPLNE = {"hlavny": HLAVNY, "poverenia": [POVERENIE], "preukaz_centraly": PREUKAZ_CENTRALY, "zoznam": zoznam()}
JEDNOTKA = f"/etc/systemd/system/{k14.SLUZBA}"


# --- falošný stroj ------------------------------------------------------------------------------------------------


TREZOR = {k14.TREZOR_KLUC: "siet_sietovy", S.TREZOR_KLUC: "skupina_ulozenie", Z.STARY_KOD: "skupina_stary_kod"}


class Mozog(Stroj):
    def __init__(self):
        self.meno, self.subory, self.volania, self.zapisy = "mozog", {}, [], []
        self.bezi, self.zapnute, self.pouzivatelia, self.prava, self.schemy = set(), set(), set(), {}, {1}
        self.trezor, self.ochrana, self.venv, self.pip_zlyha = {}, False, False, False
        self.v_skupine, self.vstupy, self.zlyhaj_po = False, [], None
        self.modul(True)

    def modul(self, zapnuty):
        self.subory[f"{k14.PROFIL}/domacnost.json"] = json.dumps({"moduly": {} if zapnuty is None else {"siet": zapnuty}}).encode()

    def stav_sluzby(self, **zmeny):
        s = {"cas": "2027-01-12T11:55:00Z", "kto_som": "uzol-bcdfghjklm", "posledna_vymena": "2027-01-12T11:50:00Z",
             "caka": {"pocet": 0, "od": None}, "vety": ["Som uzol-bcdfghjklm.", "Poznám 12 uzlov."], **zmeny}
        self.subory[k14.STAV] = json.dumps(s).encode()

    def _systemctl(self, co, j):
        if co in ("is-active", "is-enabled"):
            ano = j in (self.bezi if co == "is-active" else self.zapnute)
            return (0, "active" if co == "is-active" else "enabled") if ano else (3, "inactive")
        if co in ("enable", "disable"):
            (self.zapnute.add if co == "enable" else self.zapnute.discard)(j)
        if co in ("start", "restart"):
            assert j != k14.SLUZBA or self.ochrana, "služba sa pustila skôr než ochrana"
            self.bezi.add(j)
        if co == "stop":
            self.bezi.discard(j)
        return 0, ""

    def stav_skupiny(self, **zmeny):
        s = {"tep": "2027-01-12T11:59:30Z", "zber": "2027-01-12T11:59:00Z", "poplach_od": None,
             "zaloha": "2027-01-12T01:20:00Z", "zaloha_od": "2026-12-01T10:00:00Z", **zmeny}
        self.subory[S.STAV] = json.dumps(s).encode()

    def program(self, co, *arg, vstup=None):
        """Program skupiny. Či má jeho služba čo robiť, hovorí `v_skupine`; vypnutú sieť si pamätá."""
        if co != "zosulad":
            return 0, "Hotovo.\n"
        self.vypnuta = {"zapnuta": False, "vypnuta": True}.get(*arg or [""], getattr(self, "vypnuta", False))
        return 0, "treba\n" if self.v_skupine and not self.vypnuta else "netreba\n"

    def _mariadb(self, prikaz, vstup):
        if vstup is None:
            otazka = prikaz[-1]
            if "rd_schema" in otazka:
                return "".join(f"{v}\n" for v in sorted(self.schemy))
            if "tables_priv" in otazka:
                return f"{self.prava.get(otazka.split(chr(39))[1], 0)}\n"
            return f"{int(self.v_skupine)}\n" if "skupina_nastavenie" in otazka else ""
        for verzia, tabulka in ((3, "siet_zapisy"), (4, "skupina_listiny")):
            if f"CREATE TABLE IF NOT EXISTS `{tabulka}`" in vstup:
                self.schemy.add(verzia)
        for pouzivatel in re.findall(r"^CREATE USER IF NOT EXISTS '([\w-]+)'", vstup, re.M):
            self.prava[pouzivatel] = len(re.findall(r"^GRANT ", vstup, re.M))
        for pouzivatel in re.findall(r"^DROP USER IF EXISTS '([\w-]+)'", vstup, re.M):
            self.prava.pop(pouzivatel, None)
        return ""

    def _domov_trezor(self, co, meno=None):
        if co == "zoznam":
            return "".join(f"{m}  2027-01-01  {'aktívny' if a else 'neaktívny'}\n" for m, a in sorted(self.trezor.items()))
        if co in ("generuj", "odober"):
            self.trezor[meno] = co == "generuj"
        for m, subor in TREZOR.items() if co == "napln" else ():
            cesta = f"/run/kardea/trezor/{subor}"
            if self.trezor.get(m):
                self.subory[cesta] = b"tajne"
            else:
                self.subory.pop(cesta, None)
        return ""

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        if cita:
            assert len_cita(prikaz), prikaz
        elif self.zlyhaj_po is not None:
            self.zlyhaj_po -= 1
            if self.zlyhaj_po < 0:
                raise ChybaPrikazu("prerušené")
        self.volania.append(list(prikaz))
        kod_, text = 0, ""
        if prikaz[0] == "systemctl":
            kod_, text = self._systemctl(prikaz[1], prikaz[-1])
        elif prikaz[:3] == S.SPUSTAC:
            self.vstupy.append((prikaz[3], vstup))
            kod_, text = self.program(*prikaz[3:], vstup=vstup)
        elif prikaz[0] == "id":
            kod_ = 0 if prikaz[1] in self.pouzivatelia else 1
        elif prikaz[0] in ("useradd", "userdel"):
            (self.pouzivatelia.add if prikaz[0] == "useradd" else self.pouzivatelia.discard)(prikaz[-1])
        elif prikaz[0] == "mariadb":
            text = self._mariadb(prikaz, vstup)
        elif prikaz[0] == k14.SPUSTAC:
            text = self._domov_trezor(*prikaz[1:])
        elif prikaz[0] == k14.OCHRANA:
            self.ochrana = self.ochrana or prikaz[1] == "nastav"
            kod_ = 0 if self.ochrana else 1
        elif prikaz[:3] == ["python3", "-m", "venv"]:
            self.venv = True
        elif prikaz[0].endswith("/pip"):
            if self.pip_zlyha:
                raise ChybaPrikazu("pip")
        elif prikaz[0] == "mv":
            self.subory[prikaz[2]] = self.subory.pop(prikaz[1])
        elif prikaz[0] == "rm":
            for c in [c for c in self.subory if c == prikaz[-1] or c.startswith(prikaz[-1] + "/")]:
                del self.subory[c]
        elif prikaz[0] == "date":
            text = f"{TERAZ}\n"
        elif prikaz[0] == "test":
            kod_ = 0 if prikaz[2] in self.subory or (self.venv and prikaz[2].startswith(k14.VENV)) else 1
        return Vystup(kod_, text, "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(f"cat {cesta}")
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        if self.zlyhaj_po is not None:
            self.zlyhaj_po -= 1
            if self.zlyhaj_po < 0:
                raise ChybaPrikazu("prerušené")
        self.zapisy.append(cesta)
        self.subory[cesta] = obsah.encode() if isinstance(obsah, str) else obsah

    def zmeny(self):
        return [v for v in self.volania if not len_cita(v)]

    def koniec(self):
        """Čo po kroku na stroji ostane, bez ohľadu na cestu k tomu."""
        return (self.subory, self.bezi, self.zapnute, self.pouzivatelia, self.prava, self.schemy,
                {m for m, a in self.trezor.items() if a})


@pytest.fixture
def k(tmp_path, monkeypatch):
    """Vydanie, ktoré už údaje centrály má; `k.vydanie(...)` ho zmení."""
    cesta, verzia, hlasenia = tmp_path / "siet.json", tmp_path / "VERZIA", []
    monkeypatch.setattr(k14, "VYDANIE_V_REPO", cesta)
    monkeypatch.setattr(k14, "VERZIA_V_REPO", verzia)
    monkeypatch.setattr(k14, "ZAMOK_V_REPO", tmp_path / "iroh.lock")
    monkeypatch.setattr(k14.KROK, "cakaj", lambda sekund: None)
    kontext = K.Kontext({"mozog": Mozog()}, {}, None, hlasenia.append)
    kontext.hlasenia, kontext.zamok = hlasenia, tmp_path / "iroh.lock"

    def vydanie(**zmeny):
        cesta.write_text(json.dumps({**UPLNE, **zmeny}), encoding="utf-8")
    kontext.vydanie = vydanie
    vydanie()
    verzia.write_text("2027.1.3\n", encoding="utf-8")
    return kontext


def stav(k):
    return [(z.ok, z.co) for z in K.over_krok(k14.KROK, k)]


def zapoj(k):
    assert k14.KROK.suhlas(k) == 0
    k.stroje["mozog"].stav_sluzby()
    return k.stroje["mozog"]


# --- krok -----------------------------------------------------------------------------------------------------------


def test_krok_je_v_zozname_a_patri_modulu_siet():
    assert K.nacitaj_kroky()["14-siet"].zavisi == ("03-trezor", "06-domacnost")
    assert k09.KROKY["siet"] == "14-siet"


def test_vydanie_v_repozitari_zatial_nic_nespusta(k, monkeypatch):
    v = json.loads((REPO / "instalacia" / "siet.json").read_text(encoding="utf-8"))
    assert not k14.vydanie_uplne(v)
    k.vydanie(**v)
    s = k.stroje["mozog"]
    assert stav(k) == [(True, k14.BEZ_VYDANIA)]
    k14.KROK.sprav(k)
    assert s.zapisy == [] and s.zmeny() == [] and k.hlasenia == [k14.BEZ_VYDANIA]
    # Súhlas sa dá dať už pri inštalácii, sieť sa potom zapne s vydaním, ktoré údaje prinesie.
    assert k14.KROK.suhlas(k) == 0 and s.zapisy == [k14.SUHLAS] and not s.bezi
    k.vydanie()
    k14.KROK.sprav(k)
    assert k14.SLUZBA in s.bezi


def test_bez_suhlasu_sa_nic_nenainstaluje_a_clovek_vidi_co_odchadza(k):
    s = k.stroje["mozog"]
    z = K.over_krok(k14.KROK, k)
    assert [(x.ok, x.co) for x in z] == [(False, k14.BEZ_SUHLASU)]
    for veta in ("Čo odchádza", "Čo neodchádza nikdy", "siet suhlasim", "modul vypni siet"):
        assert veta in z[0].rada
    k14.KROK.sprav(k)
    assert s.zapisy == [] and s.zmeny() == [] and k.hlasenia == [k14.OBRAZOVKA]


def test_nova_obrazovka_sa_pyta_znova(k, monkeypatch):
    s = zapoj(k)
    monkeypatch.setattr(k14, "OBRAZOVKA_VERZIA", 2)
    assert stav(k) == [(False, "Služba siete je ešte zapnutá, hoci bežať nemá."), (False, k14.BEZ_SUHLASU)]
    k14.KROK.sprav(k)
    assert not s.bezi - {k14.SLUZBA_OCHRANY} and stav(k) == [(False, k14.BEZ_SUHLASU)]


def test_po_suhlase_siet_bezi_a_druhy_raz_sa_nic_nemeni(k):
    s = zapoj(k)
    assert s.bezi == {k14.SLUZBA, k14.SLUZBA_OCHRANY, k14.CASOVAC} and s.zapnute == {k14.SLUZBA, k14.CASOVAC}
    assert stav(k) == [(True, "Som uzol-bcdfghjklm. Poznám 12 uzlov.")]
    assert json.loads(s.subory[k14.VYDANIE])["verzia"] == "2027.1.3"
    assert json.loads(s.subory[k14.SUHLAS]) == {"verzia": 1, "kedy": "2027-01-12T12:00:00Z"}
    for p in k14.PROGRAMY:
        assert s.subory[f"{k14.ZAKLAD}/{p}"] == (REPO / p).read_bytes()
    s.zapisy.clear()
    s.volania.clear()
    k14.KROK.sprav(k)
    assert s.zapisy == []
    assert not [v for v in s.zmeny() if v[0] == "systemctl" and v != ["systemctl", "start", k14.SLUZBA_OCHRANY]]


def test_vypnutie_sluzbu_hned_zastavi_a_vsetko_necha(k):
    s = zapoj(k)
    s.modul(False)
    subory = dict(s.subory)
    assert [ok for ok, _ in stav(k)] == [True, False]
    s.volania.clear()
    k14.KROK.sprav(k)
    assert s.bezi == {k14.SLUZBA_OCHRANY} and s.zapnute == set() and s.subory == subory
    assert stav(k) == [(True, k14.VYPNUTA)] and k.hlasenia[-1] == k14.VYPNUTA
    assert not [v for v in s.volania if v[0] in ("rm", "mariadb", k14.SPUSTAC)]       # denník ani kľúč sa nezmaže
    s.modul(True)
    k14.KROK.sprav(k)
    assert k14.SLUZBA in s.bezi


def test_starsi_profil_bez_modulu_siet_rozhodne_az_suhlas(k):
    k.stroje["mozog"].modul(None)
    assert stav(k) == [(False, k14.BEZ_SUHLASU)]


def test_tajomstvo_kluca_nikde_nie_je_a_databaza_len_tabulky_siete(k):
    s = zapoj(k)
    assert [k14.SPUSTAC, "generuj", k14.TREZOR_KLUC] in s.volania
    assert "tajne" not in str(s.volania) + str(k.hlasenia)
    prvy, *prava = k14.prikazy_databazy()
    assert "unix_socket" in prvy and "PASSWORD" not in prvy.upper()
    tabuliek = k14.SCHEMA_SIETE.read_text(encoding="utf-8").count("CREATE TABLE")
    assert len(prava) == tabuliek > 0 and all(r.split(" ON ")[1].startswith("kardea.siet_") for r in prava)


def test_kniznica_len_s_odtlackami_a_po_zlyhani_znova(k):
    s = zapoj(k)
    assert not [v for v in s.volania if v[0].endswith("/pip")] and "len cez centrálu" in " ".join(k.hlasenia)
    k.zamok.write_text("iroh==2.0.0 --hash=sha256:00\n", encoding="utf-8")
    s.pip_zlyha = True
    with pytest.raises(ChybaPrikazu):
        k14.KROK.sprav(k)
    assert k14.ZAMOK not in s.subory
    s.pip_zlyha = False
    k14.KROK.sprav(k)
    pip = [v for v in s.volania if v[0].endswith("/pip")]
    assert len(pip) == 2 and "--require-hashes" in pip[-1] and s.subory[k14.ZAMOK] == k.zamok.read_bytes()
    k14.KROK.sprav(k)
    assert len([v for v in s.volania if v[0].endswith("/pip")]) == 2


@pytest.mark.parametrize("zmena, co", [
    (lambda s: s.stav_sluzby(cas="2027-01-12T10:00:00Z"), "dlho o sebe nedala"),
    (lambda s: s.subory.pop(k14.STAV), "dlho o sebe nedala"),
    (lambda s: s.stav_sluzby(posledna_vymena="2027-01-11T11:00:00Z"), "viac než deň"),
    (lambda s: s.stav_sluzby(posledna_vymena=None), "viac než deň"),
    (lambda s: s.stav_sluzby(caka={"pocet": 1, "od": "2027-01-03"}), "už 9 dní"),
    (lambda s: s.bezi.discard(k14.SLUZBA), "nebeží"),
    (lambda s: setattr(s, "ochrana", False), "Ochrana siete neplatí"),
    (lambda s: s.prava.clear(), "nie je pripravená"),
    (lambda s: s.schemy.discard(4), "nie je pripravená"),
    (lambda s: s.subory.pop(JEDNOTKA), "nie je pripravená"),
    (lambda s: s.subory.pop(f"{k14.PROFIL}/domacnost.json"), "Profil domácnosti chýba"),
])
def test_kontrola_povie_co_nie_je_v_poriadku(k, zmena, co):
    zmena(zapoj(k))
    z = K.over_krok(k14.KROK, k)
    assert not z[-1].ok and co in z[-1].co and z[-1].rada


@pytest.mark.parametrize("zmeny", (
    {"kto_som": None, "posledna_vymena": None, "vety": ["Ešte nemám preukaz siete."]},
    {"caka": {"pocet": 1, "od": "2027-01-06"}}, {"caka": {"pocet": 1, "od": "zle"}}))
def test_co_clovek_vyriesit_nevie_alebo_este_nemusi_nie_je_chyba(k, zmeny):
    zapoj(k).stav_sluzby(**zmeny)
    assert all(ok for ok, _ in stav(k))


def test_poskodene_vydanie_a_chybajuci_stroj(k):
    k.vydanie(navyse=1)
    assert "siet.json" in stav(k)[0][1] and not stav(k)[0][0]
    k.stroje.clear()
    assert not stav(k)[0][0] and k14.KROK.suhlas(k) == 1 and k14.KROK.volba(k, "priame", True) == 1


# --- domáca skupina v kroku 14 ------------------------------------------------------------------------------------------


def v_skupine(k):
    """Dom so zapnutou sieťou, ktorý je v domácej skupine."""
    s = zapoj(k)
    s.v_skupine = True
    k14.KROK.sprav(k)
    s.stav_skupiny()
    return s


def test_dom_ktory_je_sam_ma_len_programy_a_tabulky(k):
    s = zapoj(k)
    assert s.schemy == {1, 3, 4} and f"{k14.ZAKLAD}/jadro/siet/sluzba_skupiny.py" in s.subory
    assert s.pouzivatelia == {k14.POUZIVATEL} == set(s.prava) and s.trezor == {k14.TREZOR_KLUC: True}
    assert S.JEDNOTKA not in s.subory and S.SLUZBA not in s.bezi | s.zapnute
    assert stav(k) == [(True, "Som uzol-bcdfghjklm. Poznám 12 uzlov.")]
    s.zlyhaj_po = None
    s.program = lambda *a, **kw: (1, "")                # ani pokazený program skupiny krok nezastaví
    k14.KROK.sprav(k)
    assert all(ok for ok, _ in stav(k)) and S.JEDNOTKA not in s.subory


def test_krok_pocka_kym_sluzby_o_sebe_daju_vediet(k, monkeypatch):
    """Kontrola beží hneď po kroku. Na skutočnom stroji služby v tej chvíli stav ešte nezapísali."""
    s = k.stroje["mozog"]
    s.v_skupine, pauzy = True, []

    def cakaj(sekund):
        pauzy.append(sekund)
        if len(pauzy) == 2:
            s.stav_sluzby()
        if len(pauzy) == 5:
            s.stav_skupiny()
    monkeypatch.setattr(k14.KROK, "cakaj", cakaj)
    assert k14.KROK.suhlas(k) == 0 and len(pauzy) == 5 and all(ok for ok, _ in stav(k))
    assert k.hlasenia[-1].startswith("Sieť domácností beží.")
    k14.KROK.sprav(k)
    assert len(pauzy) == 5
    del s.subory[k14.STAV]
    k14.KROK.sprav(k)                                       # služba, ktorá sa neozve, krok nezdrží navždy
    assert len(pauzy) == 5 + k14.POKUSY and not stav(k)[0][0]
    assert "ešte nenabehla" in k.hlasenia[-1]               # a netvrdí, že beží
    k14.KROK.sprav(K.nasucho(k))
    assert len(pauzy) == 5 + k14.POKUSY


def test_dom_v_skupine_dostane_sluzbu_a_druhy_raz_sa_nic_nemeni(k):
    s = v_skupine(k)
    assert {S.SLUZBA} <= s.bezi & s.zapnute and S.POUZIVATEL in s.pouzivatelia and s.trezor[S.TREZOR_KLUC]
    assert s.subory[S.JEDNOTKA] == S.JEDNOTKA_V_REPO.read_bytes() and k14.SLUZBA in s.bezi
    assert [ok for ok, _ in stav(k)] == [True, True]
    s.zapisy.clear()
    s.volania.clear()
    k14.KROK.sprav(k)
    assert s.zapisy == [] and [v for v in s.zmeny() if v[0] in ("systemctl", "mariadb", k14.SPUSTAC)] == [
        [k14.SPUSTAC, "generuj", k14.TREZOR_KLUC], [k14.SPUSTAC, "napln"], ["systemctl", "start", k14.SLUZBA_OCHRANY]]
    assert "tajne" not in str(s.volania) + str(s.vstupy) + str(k.hlasenia)


def test_databaza_skupiny_meni_len_svoje_tabulky():
    prvy, *prava = S.prikazy_databazy()
    meni = [p for p in prava if "INSERT" in p]
    tabuliek = S.SCHEMA.read_text(encoding="utf-8").count("CREATE TABLE")
    assert "unix_socket" in prvy and len(meni) == tabuliek > 0 and all(".skupina_" in p for p in meni)
    citane = [p for p in prava if p not in meni]
    schemy = "".join(c.read_text(encoding="utf-8") for c in (REPO / "schema").glob("*.sql"))
    assert all(p.startswith("GRANT SELECT ON kardea.") for p in citane) and "trezor" not in " ".join(prava)
    assert all(f"CREATE TABLE IF NOT EXISTS `{t}`" in schemy for t in S.CITA)


def test_nasadenie_prerusene_hocikde_sa_dokonci_rovnako(k):
    """Prvý beh skončí po n zmenách, druhý musí doviesť stroj do rovnakého stavu ako nikdy neprerušený."""
    def novy():
        s = k.stroje["mozog"] = Mozog()
        s.v_skupine = True
        s.zapis(k14.SUHLAS, json.dumps({"verzia": 1}))
        return s
    vzor = novy()
    k14.KROK.sprav(k)
    ciel, zmien = vzor.koniec(), len(vzor.zmeny()) + len(vzor.zapisy) - 1      # súhlas zapísala príprava
    assert zmien > 40
    for n in range(zmien):
        s = novy()
        s.zlyhaj_po = n
        with pytest.raises(ChybaPrikazu):
            k14.KROK.sprav(k)
        s.zlyhaj_po = None
        k14.KROK.sprav(k)
        assert s.koniec() == ciel, n


def test_vypnutie_siete_uprace_skupinu_a_zapnutie_ju_vrati(k):
    s = v_skupine(k)
    pred = s.koniec()
    pred = (dict(pred[0]), *(set(x) if isinstance(x, set) else dict(x) for x in pred[1:]))
    s.modul(False)
    assert "domácej skupiny je ešte zapnutá" in stav(k)[-1][1]
    k14.KROK.sprav(k)
    assert ("zosulad", None) in s.vstupy and s.volania.count([*S.SPUSTAC, "zosulad", "vypnuta"]) == 1
    assert s.pouzivatelia == {k14.POUZIVATEL} == set(s.prava) and not s.trezor[S.TREZOR_KLUC] and s.trezor[k14.TREZOR_KLUC]
    assert not {S.JEDNOTKA, S.STAV, S.TREZOR_SUBOR} & set(s.subory) and S.SLUZBA not in s.bezi | s.zapnute
    assert k.hlasenia[-1] == f"{k14.VYPNUTA} {S.OSTAVA}" and stav(k) == [(True, k14.VYPNUTA)]
    k14.KROK.sprav(k)
    assert k.hlasenia[-1] == k14.VYPNUTA                    # druhý raz už len to, že je vypnutá
    s.modul(True)
    k14.KROK.sprav(k)
    s.stav_skupiny()
    assert s.koniec() == pred


def test_upratanie_prerusene_hocikde_sa_dokonci(k):
    v_skupine(k).v_skupine = False
    k14.KROK.sprav(k)
    ciel = k.stroje["mozog"].koniec()
    for n in range(8):
        s = k.stroje["mozog"] = Mozog()
        v_skupine(k).v_skupine = False
        s.zlyhaj_po = n
        with pytest.raises(ChybaPrikazu):
            S.uprac(s)
        s.zlyhaj_po = None
        k14.KROK.sprav(k)
        s.stav_sluzby()
        assert s.koniec() == ciel, n


def test_po_odchode_uprace_nocny_beh(k):
    """Služba skončí sama, keď sa rozlúči. Používateľa a tajomstvo po nej odstráni najbližšia noc."""
    s = v_skupine(k)
    s.v_skupine = False
    s.bezi.discard(S.SLUZBA)
    assert Z.program_skupiny(k, "zaloha-treba").kod == 0
    assert s.pouzivatelia == {k14.POUZIVATEL} and S.JEDNOTKA not in s.subory and not s.trezor[S.TREZOR_KLUC]


@pytest.mark.parametrize("zmeny, co", [
    ({"tep": "2027-01-12T11:53:00Z"}, "päť minút neozvala"), ({"tep": None}, "päť minút neozvala"),
    ({"zber": None}, "neprečítala Home Assistant"), ({"zber": "2027-01-12T11:30:00Z"}, "neprečítala Home Assistant"),
    ({"poplach_od": "2027-01-12T11:13:00Z"}, "už 47 minút"), ({"zaloha": "2027-01-10T11:00:00Z"}, "staršia než dva dni"),
    ({"zaloha": None}, "ešte nikto nemá"), ({"zaloha": None, "zaloha_od": "2027-01-11T12:00:00Z"}, None),
    ({"zaloha": None, "zaloha_od": None}, None), ({"poplach_od": "2027-01-12T11:58:00Z"}, None),
    ({"zber": None, "caka_na_spravcu": True}, "čaká sa na správcu")])
def test_nocna_kontrola_pozna_sluzbu_skupiny(k, zmeny, co):
    s = v_skupine(k)
    s.stav_skupiny(**zmeny)
    z = K.over_krok(k14.KROK, k)[-1]
    assert z.ok is (co is None) and (co is None or (co in z.co and z.rada and z.co.count(".") == 1))
    s.volania.clear()
    k14.KROK.sprav(k)                                       # zopakovaný krok zaseknutú službu spustí znova, zdravú nechá
    pomoze = bool({"tep", "zber"} & set(zmeny)) and "caka_na_spravcu" not in zmeny
    assert (["systemctl", "restart", S.SLUZBA] in s.volania) is pomoze
    s.bezi.discard(S.SLUZBA)
    assert stav(k)[-1] == (False, S.NEBEZI)


def test_sluzba_skupiny_ktora_pada_je_vidno_aj_pred_vstupom(k, monkeypatch):
    s = zapoj(k)
    monkeypatch.setattr(s, "_systemctl", lambda co, j, stare=s._systemctl: (
        (3, "activating") if (co, j) == ("is-active", S.SLUZBA) else stare(co, j)))
    assert stav(k)[-1] == (False, S.NEBEZI) and Z.program_skupiny(k, "stav").text.endswith(f"{S.NEBEZI} {S.RADA}\n")


# --- bin/domov siet --------------------------------------------------------------------------------------------------


@pytest.fixture
def domov(k, monkeypatch):
    nacitac = importlib.machinery.SourceFileLoader("domov_siet", str(REPO / "bin" / "domov"))
    modul = importlib.util.module_from_spec(importlib.util.spec_from_loader("domov_siet", nacitac))
    nacitac.exec_module(modul)
    monkeypatch.setattr(modul, "vytvor_kontext", lambda *a: k)
    monkeypatch.setattr(modul.K, "nacitaj_kroky", lambda *a: {"14-siet": k14.KROK})
    return modul.main


def test_prikaz_siet(k, domov, capsys):
    s = k.stroje["mozog"]
    assert domov(["siet", "stav"]) == 1 and k14.OBRAZOVKA in k.hlasenia[-1]
    assert domov(["siet", "suhlasim"]) == 0 and k14.SLUZBA in s.bezi
    s.stav_sluzby()
    assert domov(["siet", "stav", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["hlasenia"][-1] == "Som uzol-bcdfghjklm. Poznám 12 uzlov."
    assert k14.NASTAVENIE not in s.subory                   # predvolene adresu nevidí nikto navyše
    k.zapis = k.hlasenia.append
    s.volania.clear()
    assert domov(["siet", "priame", "zapnut"]) == 0 and "uvidia vašu internetovú adresu" in k.hlasenia[-1]
    assert domov(["siet", "dobrovolnicke", "zapnut"]) == 0 and "dobrovoľník" in k.hlasenia[-1]
    assert domov(["siet", "priame", "vypnut"]) == 0
    assert json.loads(s.subory[k14.NASTAVENIE]) == {"priame_spojenie": False, "dobrovolnicke_rele": True}
    assert s.zmeny()[-2:] == [[k14.OCHRANA, "nastav"], ["systemctl", "restart", k14.SLUZBA]]
    assert domov(["siet", "priame"]) == 2 and domov(["siet", "stav", "zapnut"]) == 2


def test_so_zapnutym_modulom_a_vypnutou_sietou_prikaz_poradi(k, domov):
    k.stroje["mozog"].modul(False)
    assert domov(["siet", "suhlasim"]) == 1 and "modul zapni siet" in k.hlasenia[-1]
    assert k.stroje["mozog"].zapisy == []


def test_obrazovku_ukaze_stav_aj_ked_vydanie_siet_este_nema(k, domov):
    k.vydanie(hlavny=None)
    assert domov(["siet", "stav"]) == 0 and k.hlasenia == [k14.OBRAZOVKA, k14.BEZ_VYDANIA]


# --- jednotka systemd -----------------------------------------------------------------------------------------------------


def test_jednotka_ma_vlastneho_pouzivatela_strop_a_len_sietovy_kluc():
    text = (REPO / "instalacia" / "mozog" / "systemd" / k14.SLUZBA).read_text(encoding="utf-8")
    riadky = [r for r in text.splitlines() if not r.startswith("#")]
    for r in ("User=redimo-siet", "MemoryMax=128M", "NoNewPrivileges=yes", "CapabilityBoundingSet=", "IPAddressDeny=multicast",
              f"Requires={k14.SLUZBA_OCHRANY}", f"ConditionPathExists={k14.SUHLAS}"):
        assert r in riadky, r
    assert [r for r in riadky if r.startswith("LoadCredential")] == ["LoadCredential=sietovy:/run/kardea/trezor/siet_sietovy"]
    program = next(r for r in riadky if r.startswith("ExecStart=")).split()[2]
    assert program.removeprefix(f"{k14.ZAKLAD}/") in k14.PROGRAMY and program.startswith(k14.ZAKLAD)
    assert f"{sl.KREDENCIAL}:" in text and k14.STAV == sl.STAV and (k14.VYDANIE, k14.NASTAVENIE) == (sl.VYDANIE, sl.NASTAVENIE)


def test_jednotka_skupiny_ma_len_svoje_kluce_a_domacu_siet():
    riadky = [r for r in S.JEDNOTKA_V_REPO.read_text(encoding="utf-8").splitlines() if not r.startswith("#")]
    for r in (f"User={ss.POUZIVATEL}", "SupplementaryGroups=kardea redimo-siet", "NoNewPrivileges=yes", "CapabilityBoundingSet=",
              "Restart=on-failure", "IPAddressDeny=any", f"SetCredential=ha_token:{ss.BEZ_TOKENU}"):
        assert r in riadky, r
    kluce = dict(r.removeprefix("LoadCredential=").split(":") for r in riadky if r.startswith("LoadCredential="))
    assert tuple(kluce) == ss.KREDENCIALY and kluce["ulozenie"] == S.TREZOR_SUBOR
    program = next(r for r in riadky if r.startswith("ExecStart=")).split()[2]
    assert program.removeprefix(f"{k14.ZAKLAD}/") in k14.PROGRAMY and S.PROGRAM.removeprefix(f"{k14.ZAKLAD}/") in k14.PROGRAMY
    assert (S.POUZIVATEL, S.STAV) == (ss.POUZIVATEL, ss.STAV) and most.ZASUVKA.split("/")[2] == S.POUZIVATEL
    assert most.SKUPINA_SIETE == k14.POUZIVATEL and Z.STARY_KOD == skupina.STARY_KOD
    mapa = json.loads(k03.MAPA_V_REPO.read_text(encoding="utf-8"))["subory"]
    assert {m: mapa[subor]["kluc"] for m, subor in TREZOR.items()} == {m: m for m in TREZOR}
    assert all(mapa[subor]["volitelny"] for subor in TREZOR.values())       # dom bez skupiny ich nemá a trezor sa naplní


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="systém nemá systemd")
def test_volby_jednotiek_pozna_systemd(tmp_path):
    """Preklep v názve voľby systemd len potichu preskočí a služba by bežala bez stropu alebo bez zákazu."""
    def nezname(text):
        (tmp_path / "skuska.service").write_text(text, encoding="utf-8")
        prikaz = ["systemd-analyze", "verify", "--man=no", str(tmp_path / "skuska.service")]
        r = subprocess.run(prikaz, capture_output=True, text=True, timeout=60)
        return [x for x in r.stderr.splitlines() if re.search(r"skuska\.service:\d+:", x)]
    text = S.JEDNOTKA_V_REPO.read_text(encoding="utf-8")
    if not nezname(text.replace("CPUQuota=", "Nezmysel=")):
        pytest.skip("systemd-analyze tu jednotky neoveruje")
    assert nezname(text) == []


def test_na_stroj_ide_vsetko_co_sluzba_nacita():
    """Každý modul balíka siet, ktorý programy načítajú, musí byť v zozname. Trezor, profil a Home Assistant majú na stroji
    skoršie kroky, skupina si ich berie odtiaľ."""
    skor = {k03.TREZOR_BIN, k04.PROGRAM, k06.KARDEA_BIN}
    assert {c.rpartition("/")[0] for c in skor} == {skupina.PROGRAMY_DOMU}
    mam = {p.rpartition("/")[2] for p in (*k14.PROGRAMY, *skor)}
    for p in k14.PROGRAMY:
        if p.startswith("jadro/siet/") and p.endswith(".py"):
            text = (REPO / p).read_text(encoding="utf-8")
            moduly = re.findall(r"^\s*from \.(\w+) import", text, re.M)
            moduly += re.findall(r"^\s*from (?:\.|siet) import (\w+)", text, re.M)
            moduly += re.findall(r"^\s*import (kardea_\w+)", text, re.M)
            assert {f"{m}.py" for m in moduly} <= mam, p


# --- ochrana --------------------------------------------------------------------------------------------------------------------


def adresy(*a):
    return [ipaddress.ip_address(x) for x in a]


def test_pravidla_pustia_len_rele_centralu_a_preklad_mien():
    text = oc.text_pravidiel(998, adresy("192.0.2.1"), adresy("198.51.100.7", "2001:db8::7"))
    pravidla = [r.strip() for r in text.splitlines() if r.startswith("    ")][1:]
    assert pravidla[0] == "meta skuid != 998 accept"        # iných používateľov sa to netýka
    assert pravidla[1:-1] == ["ip daddr { 192.0.2.1 } udp dport 53 accept", "ip daddr { 192.0.2.1 } tcp dport 53 accept",
                              "ip daddr { 198.51.100.7 } tcp dport 443 accept", "ip6 daddr { 2001:db8::7 } tcp dport 443 accept"]
    assert pravidla[-1].startswith("meta skuid 998 counter reject")
    # Bez preložených mien ostane len preklad, nie voľný prístup.
    assert "443" not in oc.text_pravidiel(998, adresy("192.0.2.1"), [])
    priame = oc.text_pravidiel(998, [], [], priame=True)
    assert "ip daddr != { 0.0.0.0/8, 10.0.0.0/8" in priame and ".".join(("224", "0", "0", "0/3")) in priame and "fe80::/10" in priame


def vypis(text, hook="output", **zmeny):
    return json.dumps({"nftables": [{"table": {"name": "redimo_siet", **zmeny}}, {"chain": {"hook": hook, "type": "filter"}},
                                    {"rule": {"expr": []}}, {"rule": {"expr": [], "comment": f"redimo {oc.znacka(text)}"}}]})


def test_ochrana_plati_len_s_prave_tymito_pravidlami():
    text = oc.text_pravidiel(998, adresy("192.0.2.1"), [])
    ine = oc.text_pravidiel(998, adresy("192.0.2.2"), [])
    assert oc.plati(vypis(text), text)
    for zle in (vypis(ine), vypis(text, hook="input"), vypis(text, flags=["dormant"]), "", '{"nftables": []}'):
        assert not oc.plati(zle, text)


def test_podsunuta_domaca_adresa_sa_nepusti(monkeypatch):
    domaca = ".".join(("192", "168", "1", "1"))
    monkeypatch.setattr(oc.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (x, 443)) for x in (domaca, "198.51.100.7")])
    assert oc.preloz("rele1.redimo.sk") == adresy("198.51.100.7")

    def bez_internetu(*a, **k):
        raise OSError
    monkeypatch.setattr(oc.socket, "getaddrinfo", bez_internetu)
    assert oc.preloz("rele1.redimo.sk") == []
    linkova = "::".join(("fe80", "1"))
    assert oc.prekladace(f"search doma\nnameserver 192.0.2.1\nnameserver {linkova}%eth0\nnameserver x\n") == adresy(
        "192.0.2.1", linkova)
    assert oc.mena(UPLNE, False) == ["rele1.redimo.sk", "rele2.redimo.sk", "siet.redimo.sk"] and len(oc.mena(UPLNE, True)) == 4


def test_nastav_nacita_pravidla_len_ked_neplatia(tmp_path, monkeypatch, capsys):
    nacitane, volania = [""], []

    def nft(*a):
        volania.append(a[0])
        if a[0] == "-f":
            nacitane[0] = vypis(oc.SUBOR.read_text(encoding="utf-8"))
        return Vysledok(0 if nacitane[0] else 1, nacitane[0])
    from collections import namedtuple
    Vysledok = namedtuple("Vysledok", "returncode stdout")
    for meno in ("SUBOR", "VYDANIE", "NASTAVENIE", "RESOLV"):
        monkeypatch.setattr(oc, meno, tmp_path / meno)
    monkeypatch.setattr(oc, "nft", nft)
    monkeypatch.setattr(oc, "_uid", lambda: 998)
    monkeypatch.setattr(oc, "preloz", lambda m: adresy("198.51.100.7"))
    (tmp_path / "RESOLV").write_text("nameserver 192.0.2.1\n")
    (tmp_path / "VYDANIE").write_text(json.dumps(UPLNE))
    assert oc.main(["over"]) == 1 and oc.main(["nastav"]) == 0 and oc.main(["over"]) == 0
    volania.clear()
    assert oc.main(["nastav"]) == 0 and "-f" not in volania
    nacitane[0] = ""                                        # niekto zmazal všetky tabuľky
    assert oc.main(["over"]) == 1 and oc.main(["nastav"]) == 0 and "-f" in volania
    assert oc.main([]) == 2


# --- služba -------------------------------------------------------------------------------------------------------------------------


SEMIENKO = proto.b64url(h32("redimo-domov, kluc len na skusku: a-sietovy"))


def sluzba(tmp_path, s, meno="a", sklad=None, **kw):
    assert par(f"{meno}-sietovy").jwk["x"] == kluc(meno)
    return sl.Sluzba(sklad or s.uzly[meno].sklad, SEMIENKO, par(f"{meno}-sietovy"), {**UPLNE, "verzia": "2027.1.3"}, {},
                     cesta_stavu=tmp_path / f"{meno}.json", teraz=lambda: s.cas, miesto=lambda: 0, **kw)


def test_kluc_podava_len_systemd(tmp_path):
    (tmp_path / "sietovy").write_text(SEMIENKO + "\n", encoding="ascii")
    text, p = sl.nacitaj_kluc({"CREDENTIALS_DIRECTORY": str(tmp_path)})
    assert (text, p.jwk["x"]) == (SEMIENKO, kluc("a"))
    (tmp_path / "sietovy").write_text("kratky", encoding="ascii")
    for prostredie in ({}, {"CREDENTIALS_DIRECTORY": str(tmp_path)}):
        with pytest.raises(ChybaSiete) as e:
            sl.nacitaj_kluc(prostredie)
        assert "kratky" not in str(e.value)


def test_vydanie_musi_podpisat_centrala():
    assert sl.over_vydanie(UPLNE) == UPLNE
    zle = [{}, {**UPLNE, "hlavny": None}, {**UPLNE, "zoznam": zoznam("cudzi")},
           {**UPLNE, "preukaz_centraly": vydany("centrala", podpisy=("cudzi",))}, {**UPLNE, "hlavny": kluc("a")}]
    for v in zle:
        with pytest.raises(ChybaSiete):
            sl.over_vydanie(v)


def test_susedia_su_centrala_styria_najlepsi_a_styria_nahodni(tmp_path):
    svet = Podpisany("abcdefghijkl")
    s = Siet(svet, "a")
    a = sluzba(tmp_path, s)
    a.zaklad()
    vybrani = [a.susedia() for _ in range(5)]
    assert all(len(set(v)) == 9 and v[0] == kluc("centrala") and kluc("a") not in v for v in vybrani)
    assert len({tuple(v[1:5]) for v in vybrani}) == 1 and len({tuple(v[5:]) for v in vybrani}) > 1
    a.vymena.susedia.potrestaj(vybrani[0][1])
    assert vybrani[0][1] not in a.susedia()


def test_uzol_bez_preukazu_caka_a_nikoho_nevola(tmp_path):
    s = Siet(Podpisany(), "b")
    a = sluzba(tmp_path, s, sklad=novy_sklad())
    a.sklad.db.zmen("DELETE FROM siet_preukazy")
    assert asyncio.run(a.kolo()) == 0
    stav_ = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert stav_["kto_som"] is None and "nemám preukaz" in stav_["vety"][0]
    assert a.vymena.odpovedz(kluc("b"), b"{}") is None
    a.sklad.pridaj_preukaz(vydany("a", do="2031-01-01"))            # preukaz príde za behu
    a.zaklad()
    assert a.vymena.uzol == kod("a")


def test_kolo_vymeni_zapise_stav_a_nedostupni_ho_nezdrzia(tmp_path):
    svet = Podpisany("abcd")
    s = Siet(svet, "abc")
    s.uzly["a"].sklad.vloz(*svet.zapis("a"))
    s.uzly["b"].sklad.vloz(*svet.zapis("b"))
    internet = Internet()

    async def beh():
        a = sluzba(tmp_path, s, kniznica=Kniznica(internet, kluc("a")))
        a.sklad.pridaj_preukaz(vydany("d", do="2031-01-01"))        # d je v sieti, ale vypnutý
        a.vydanie = {**a.vydanie, "zoznam": {**a.vydanie["zoznam"], "centrala": None}}
        ulohy = await a.otvor_cesty()
        for m in "bc":
            c = sp.CestaIroh(b"s" * 32, ["https://rele1.redimo.sk"], kniznica=Kniznica(internet, kluc(m)))
            await c.spusti([])
            ulohy.append(asyncio.create_task(c.prijimaj({sp.OZNACENIE_SIETE: s.uzly[m].odpovedz})))
        a.spojenia.cas_spojenia = 0.2
        dobre = await a.kolo()
        for u in ulohy:
            u.cancel()
        return a, dobre
    a, dobre = asyncio.run(beh())
    assert dobre == 2 and len(s.uzly["c"].sklad.dennik(kod("a"))) == 1
    stav_ = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert stav_["kto_som"] == kod("a") and stav_["posledna_vymena"] == "2027-01-12T12:00:00Z" and stav_["uzlov"] == 4
    assert stav_["caka"] == {"pocet": 1, "od": "2027-01-01"} and stav_["prenos"]["spolu"] > 0
    assert "1 môj zápis" in " ".join(stav_["vety"]) and a.prekazka == ""
    # Reštart si pamätá, koľko sa dnes prenieslo a kedy bola posledná výmena.
    znova = sluzba(tmp_path, s)
    assert znova.strop.stav() == stav_["prenos"] and znova.posledna == stav_["posledna_vymena"]
    # Kontrola kroku rozumie tomu, čo služba píše.
    z = k14.zistenia_stavu(stav_, TERAZ)
    assert [x.ok for x in z] == [True, False] and "už 11 dní" in z[1].co


def test_bez_kniznice_ostane_centrala_a_stav_povie_preco(tmp_path):
    s = Siet(Podpisany(), "a")
    a = sluzba(tmp_path, s, kniznica=sp.KniznicaIroh(object()))
    a.zaklad()
    assert asyncio.run(a.otvor_cesty()) == []
    assert [type(c) for c in a.spojenia.cesty] == [sp.CestaHttps] and "iné rozhranie" in a.stav()["vety"][-1]


def test_tep_posle_raz_denne_len_uzol_ktory_moze_byt_v_rade(tmp_path):
    svet = Podpisany("a")
    s = Siet(svet, "a")
    a = sluzba(tmp_path, s)
    a.zaklad()
    a.vymena._dobehnute = s.cas
    a._tep()
    assert a.sklad.tep(kod("a")) is None                            # preukaz bez práva byť v rade
    povodny = a.sklad.preukaz
    a.sklad.preukaz = lambda u, *x: povodny(u, *x) and {**povodny(u, *x), "rada": True}
    a._tep()
    prvy = a.sklad.tep(kod("a"))
    s.cas += timedelta(hours=1)
    a._tep()
    assert prvy["cas"] == "2027-01-12T12:00:00Z" and a.sklad.tep(kod("a")) == prvy
    s.cas += timedelta(hours=12)
    a._tep()
    assert a.sklad.tep(kod("a"))["cas"][:10] == "2027-01-13"
    a.vydanie["verzia"], s.cas = "0.1.0-vyvoj", s.cas + timedelta(days=1)
    a._tep()
    assert a.sklad.tep(kod("a"))["cas"][:10] == "2027-01-13"


def test_chyba_kola_sluzbu_nezastavi_a_obsah_nejde_do_zaznamu(tmp_path, capsys):
    a = sluzba(tmp_path, Siet(Podpisany(), "a"))
    kola = []

    async def kolo():
        kola.append(1)
        if len(kola) == 1:
            raise RuntimeError("obsah zápisu")
        raise asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(a._slucka(kolo, 0.001))
    chyba = capsys.readouterr().err
    assert len(kola) == 2 and "RuntimeError" in chyba and "obsah" not in chyba

    class OperationalError(Exception):
        pass

    async def bez_databazy():
        raise OperationalError
    with pytest.raises(OperationalError):               # spojenie s databázou obnoví až nový štart služby
        asyncio.run(a._slucka(bez_databazy, 0.001))


def test_skupina_ide_tym_istym_spojenim_a_stav_o_nej_mlci(tmp_path):
    """Poplach zobudí rozhovor skupiny hneď. Navonok uzol so skupinou aj bez nej odpovie rovnako."""
    s, prislo = Siet(Podpisany("abc"), "abc"), []
    internet = Internet()

    def skupina(m):
        return sp.Skupina(b"k" * 32, kluc(m), clenovia=lambda: {kluc("a"), kluc("b")},
                          prijmi=lambda *x: prislo.append(x), teraz=lambda: ZACIATOK)

    async def beh():
        a = sluzba(tmp_path, s, kniznica=Kniznica(internet, kluc("a")))
        await a.otvor_cesty()
        bez = a.stav(), a._odpovedz_skupine(kluc("c"), b"cokolvek")
        a.pripoj_skupinu(skupina("a"))
        b, c = skupina("b"), sp.CestaIroh(b"s" * 32, ["https://rele1.redimo.sk"], kniznica=Kniznica(internet, kluc("b")))
        await c.spusti([])
        prijem = asyncio.create_task(c.prijimaj({sp.OZNACENIE_SKUPINY: b.odpovedz}))
        slucka = asyncio.create_task(a._slucka(a.kolo_skupiny, 3600, a._poplach))
        await asyncio.sleep(0.05)
        a.skupina.posli(kluc("b"), b"dym v kuchyni", poplach=True)
        a.poplach()
        for _ in range(100):
            await asyncio.sleep(0.01)
            if prislo:
                break
        so = a.stav(), a._odpovedz_skupine(kluc("c"), b"cokolvek")
        prijem.cancel()
        slucka.cancel()
        return bez, so
    bez, so = asyncio.run(beh())
    assert prislo == [(kluc("a"), b"dym v kuchyni", True)] and bez == so
    assert "skupin" not in json.dumps(so[0], ensure_ascii=False).lower()


def test_skupinu_vedie_iny_proces_a_sluzba_siete_ma_len_most(monkeypatch, tmp_path):
    spustene = []

    async def bez(self):
        spustene.append(self)
    (tmp_path / "vydanie").write_text(json.dumps(UPLNE))
    monkeypatch.setattr(sl, "VYDANIE", tmp_path / "vydanie")
    monkeypatch.setattr(sl, "STAV", tmp_path / "stav")
    monkeypatch.setattr(sl, "nacitaj_kluc", lambda: (SEMIENKO, par("a-sietovy")))
    monkeypatch.setattr(sl, "databaza", lambda *a: novy_sklad().db)
    monkeypatch.setattr(sl.Sluzba, "bez", bez)
    monkeypatch.setattr(most.socket, "AF_UNIX", 1, raising=False)
    assert sl.main(["sluzba"]) == 0 and type(spustene[0].skupina) is most.Most
    assert spustene[0]._odpovedz_skupine(kluc("b"), b"x") is None           # skupina nebeží, uzol mlčí
    text = "".join((REPO / "jadro/siet" / m).read_text(encoding="utf-8") for m in ("sluzba_siet.py", "most.py"))
    assert not re.search(r"import (skupina|clenstvo)|from \.(skupina|clenstvo)", text)


def test_hlavny_program_bez_udajov_skonci_vetou(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sl, "VYDANIE", tmp_path / "nie je")
    assert sl.main([]) == 2 and sl.main(["sluzba"]) == 1
    assert "krok 14-siet" in capsys.readouterr().err
    assert vy.PRENOS_DENNE == 200 * 1024 * 1024 and vy.MIESTO == 2 * 1024 ** 3


def test_sluzba_najde_svoje_moduly_v_rozlozeni_ako_na_stroji(tmp_path):
    """Služba beží s `python -I` len zo súborov, ktoré krok naozaj prenesie."""
    koren = tmp_path / "redimo-siet"
    for p in k14.PROGRAMY:
        (koren / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(k14.REPO / p, koren / p)
    kod = (f"import runpy; [runpy.run_path({str(koren / 'jadro/siet')!r} + '/' + p, run_name='x') for p in "
           "('sluzba_siet.py', 'sluzba_skupiny.py', 'skupina.py')]; import kardea_kanal; print(kardea_kanal.__file__)")
    r = subprocess.run([sys.executable, "-I", "-c", kod], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip().startswith(str(koren)), r.stderr[-800:]
