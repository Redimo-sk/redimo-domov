"""Krok 14-siet, príkaz bin/domov siet, služba siete a jej ochrana. Stroj, knižnica aj pravidlá siete sú falošné."""
import asyncio
import base64
import importlib.machinery
import importlib.util
import ipaddress
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from rd import kroky as K
from rd import licencie
from rd import skupina as S
from rd import suhlasy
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

from siet import clenovia
from siet import most
from siet import preukaz as pr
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
SIETE = {k14.POUZIVATEL, k14.POUZIVATEL_PERA, k14.POUZIVATEL_RADY, k14.POUZIVATEL_PODPISU}


@pytest.fixture(autouse=True)
def vstup_je_otvoreny(monkeypatch):
    """Testy sú o sieti, do ktorej smie každý. Vstup na pozvánku má vlastný."""
    monkeypatch.setattr(k14, "LEN_POZVANI", False)


# --- falošný stroj ------------------------------------------------------------------------------------------------


TREZOR = {k14.TREZOR_KLUC: "siet_sietovy", k14.TREZOR_PODPIS: "siet_podpisovy", S.TREZOR_KLUC: "skupina_ulozenie",
          Z.STARY_KOD: "skupina_stary_kod", "KARDEA_SKUPINA_SPOJENIE": "skupina_spojenie"}


class Mozog(Stroj):
    def __init__(self):
        self.meno, self.subory, self.volania, self.zapisy = "mozog", {}, [], []
        self.bezi, self.zapnute, self.pouzivatelia, self.prava, self.schemy = set(), set(), set(), {}, {1}
        self.tabulky = set()
        self.trezor, self.ochrana, self.venv, self.pip_zlyha = {}, False, False, False
        self.v_skupine, self.vstupy, self.zlyhaj_po = False, [], None
        self.hodiny, self.zmenene, self.start = 100, {}, {}         # kedy sa zmenil súbor a kedy naposledy naštartovala služba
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
            if ano:
                return 0, "active" if co == "is-active" else "enabled"
            if co == "is-active":
                return 3, "inactive"
            return (1, "disabled") if f"/etc/systemd/system/{j}" in self.subory else (4, "not-found")
        if co in ("enable", "disable"):
            (self.zapnute.add if co == "enable" else self.zapnute.discard)(j)
        if co in ("start", "restart"):
            assert j != k14.SLUZBA or self.ochrana, "služba sa pustila skôr než ochrana"
            if co == "restart" or j not in self.bezi:
                self.hodiny += 1
                self.start[j] = self.hodiny
            self.bezi.add(j)
        if co == "show":
            return 0, f"{self.start.get(j, '')}\n"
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
            if "table_schema" in otazka:
                return "".join(f"{t}\n" for t in sorted(self.tabulky))
            if "tables_priv" in otazka:
                return f"{self.prava.get(otazka.split(chr(39))[1], 0)}\n"
            return f"{int(self.v_skupine)}\n" if "skupina_nastavenie" in otazka else ""
        # Číslo zapíše schéma sama, aj tá, ktorá tabuľku nepridáva, len mení stĺpec.
        self.schemy |= {int(v) for v in re.findall(r"INTO `rd_schema` \(`verzia`,`popis`\) VALUES \((\d+),", vstup)}
        self.tabulky |= set(re.findall(r"CREATE TABLE IF NOT EXISTS `(\w+)`", vstup))
        for pouzivatel in re.findall(r"^CREATE USER IF NOT EXISTS '([\w-]+)'", vstup, re.M):
            self.prava[pouzivatel] = len(re.findall(r"^GRANT ", vstup, re.M))
        for pouzivatel in re.findall(r"^DROP USER IF EXISTS '([\w-]+)'", vstup, re.M):
            self.prava.pop(pouzivatel, None)
        return ""

    def _domov_trezor(self, co, meno=None):
        if co == "zoznam":
            return "".join(f"{m}  2027-01-01  {'aktívny' if a else 'neaktívny'}\n" for m, a in sorted(self.trezor.items()))
        if co == "spojenie-skupiny":
            self.trezor["KARDEA_SKUPINA_SPOJENIE"] = True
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
        elif prikaz[0] == "find":
            kde = tuple(c for c in prikaz[1:prikaz.index("-type")])
            text = "\n".join(c for c, kedy in self.zmenene.items() if c.startswith(kde) and kedy > int(prikaz[-1]))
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
        self.hodiny += 1
        self.zmenene[cesta] = self.hodiny
        self.subory[cesta] = obsah.encode() if isinstance(obsah, str) else obsah

    def so_starym(self):
        """Služby, ktoré bežia, hoci sa ich program po štarte zmenil."""
        novy = max(kedy for c, kedy in self.zmenene.items() if c.startswith((k14.ZAKLAD, k14.VYDANIE)))
        return {j for j in k14.BEZIA if j in self.bezi and self.start[j] < novy}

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
    monkeypatch.setattr(suhlasy, "otazky", dict)            # otázky ostatných častí vydania sem nepatria
    monkeypatch.setattr(suhlasy, "povinne_otazky", dict)    # z nich berie cakaju()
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


def test_vydanie_v_repozitari_nesie_podpisane_kluce_a_bez_pozvanky_nic_nespusti(k, monkeypatch):
    v = json.loads((REPO / "instalacia" / "siet.json").read_text(encoding="utf-8"))
    assert k14.vydanie_uplne(v) and v["hlavny"] != HLAVNY                    # nie skúšobný kľúč z testov
    assert sl.over_vydanie({**v, "verzia": k14.VERZIA_V_REPO.read_text(encoding="utf-8").strip()})["zoznam"]["rele"]
    k.vydanie(**v)
    monkeypatch.setattr(k14, "LEN_POZVANI", True)
    s = k.stroje["mozog"]
    k14.KROK.sprav(k)
    assert s.zapisy == [] and s.zmeny() == [] and k.hlasenia == [k14.NA_POZVANKU] and suhlasy.cakaju(k) == {}


def test_vydanie_bez_udajov_centraly_nic_nespusta(k):
    v = {p: None for p in ("hlavny", "poverenia", "preukaz_centraly", "zoznam")}
    k.vydanie(**v)
    s = k.stroje["mozog"]
    assert stav(k) == [(True, k14.BEZ_VYDANIA)]
    k14.KROK.sprav(k)
    assert s.zapisy == [] and s.zmeny() == [] and k.hlasenia == [k14.BEZ_VYDANIA]
    assert "neskorším vydaním" in k14.BEZ_VYDANIA and "?" not in k14.BEZ_VYDANIA and suhlasy.cakaju(k) == {}
    # Kto o súhlas stojí už teraz, dať ho môže. Sieť sa potom zapne s vydaním, ktoré údaje prinesie.
    assert k14.KROK.suhlas(k) == 0 and s.zapisy == [k14.SUHLAS] and not s.bezi
    k.vydanie()
    k14.KROK.sprav(k)
    assert k14.SLUZBA in s.bezi


def test_bez_suhlasu_sa_nic_nenainstaluje_a_clovek_vidi_co_odchadza(k):
    s = k.stroje["mozog"]
    z = K.over_krok(k14.KROK, k)
    assert [(x.ok, x.co) for x in z] == [(False, k14.BEZ_SUHLASU)] and K.kod(z) == 3
    for veta in ("Čo odchádza", "Čo dom nikdy nepošle sám", "siet suhlasim", "modul vypni siet"):
        assert veta in z[0].rada
    k14.KROK.sprav(k)
    assert s.zapisy == [] and s.zmeny() == [] and k14.BEZ_SUHLASU in k.hlasenia[0] and "siet stav" in k.hlasenia[0]


class Pocitac(Stroj):
    """Počítač pod strojmi, na ktorom už je doklad o odovzdaní."""
    meno = "hostitel"

    def spusti(self, prikaz, **_):
        return Vystup(0 if prikaz == ["test", "-f", "/etc/redimo-domov/odovzdanie.html"] else 1, "", "")


def test_dom_ktory_uz_clovek_prevzal_sa_na_siet_spyta_az_s_novou_verziou_a_nevyzera_pokazeny(k):
    k.stroje["hostitel"] = Pocitac()
    udaje = {p: None for p in ("hlavny", "poverenia", "preukaz_centraly", "zoznam")}
    k.vydanie(**udaje)
    assert stav(k) == [(True, k14.BEZ_VYDANIA)] and suhlasy.cakaju(k) == {}
    k.vydanie()                                             # aktualizácia priniesla údaje centrály
    k14.KROK.sprav(k)
    z = K.over_krok(k14.KROK, k)
    assert [(x.ok, x.co, x.priznaj) for x in z] == [(True, k14.BEZ_SUHLASU, True)] and not k.stroje["mozog"].bezi
    assert suhlasy.cakaju(k) == {"siet": k14.PRVA_OTAZKA} and "siet stav" in k14.PRVA_OTAZKA
    assert suhlasy.odpovedz(k, "siet", True, {}) == "14-siet"
    assert k14.SLUZBA in k.stroje["mozog"].bezi and suhlasy.cakaju(k) == {}


def test_kym_je_vstup_na_pozvanku_krok_sa_nepyta_a_pozvany_zacne_prikazom(k, monkeypatch):
    monkeypatch.setattr(k14, "LEN_POZVANI", True)
    s = k.stroje["mozog"]
    for hostitel in ({}, {"hostitel": Pocitac()}):          # nový dom aj ten, ktorý už človek prevzal
        k.stroje.update(hostitel)
        assert stav(k) == [(True, k14.NA_POZVANKU)] and suhlasy.cakaju(k) == {}
        k14.KROK.sprav(k)
        assert s.zapisy == [] and s.zmeny() == [] and k.hlasenia[-1] == k14.NA_POZVANKU and "suhlasim" in k14.NA_POZVANKU
    assert k14.KROK.suhlas(k) == 0 and k14.SLUZBA in s.bezi
    monkeypatch.setattr(k14, "OBRAZOVKA_VERZIA", k14.OBRAZOVKA_VERZIA + 1)
    assert suhlasy.cakaju(k) == {"siet": k14.NOVA_OTAZKA}   # nového znenia sa pýta aj toho, kto pozvánku už mal


def test_nova_obrazovka_sa_pyta_znova(k, monkeypatch):
    s = zapoj(k)
    monkeypatch.setattr(k14, "OBRAZOVKA_VERZIA", k14.OBRAZOVKA_VERZIA + 1)
    assert stav(k) == [(True, k14.BEZ_SUHLASU), (False, "Služba siete je ešte zapnutá, hoci bežať nemá.")]
    k14.KROK.sprav(k)
    assert not s.bezi - {k14.SLUZBA_OCHRANY} and stav(k) == [(True, k14.BEZ_SUHLASU)]        # vydanie sa pre to nevráti
    assert suhlasy.cakaju(k) == {"siet": k14.NOVA_OTAZKA}
    moduly = SimpleNamespace(prepni=lambda *a: volby.append(a[1:]) or 0)
    volby = []
    assert suhlasy.odpovedz(k, "siet", False, {"09-moduly": moduly}) == "14-siet" and volby == [("siet", False)]
    assert suhlasy.odpovedz(k, "siet", True, {}) == "14-siet"
    assert k14.SLUZBA in s.bezi and suhlasy.cakaju(k) == {}


def test_po_suhlase_siet_bezi_a_druhy_raz_sa_nic_nemeni(k):
    s = zapoj(k)
    assert s.bezi == {*k14.BEZIA, k14.SLUZBA_OCHRANY} and s.zapnute == set(k14.BEZIA)
    assert s.pouzivatelia == SIETE
    assert stav(k) == [(True, "Som uzol-bcdfghjklm. Poznám 12 uzlov.")]
    assert json.loads(s.subory[k14.VYDANIE])["verzia"] == "2027.1.3"
    assert json.loads(s.subory[k14.SUHLAS]) == {"verzia": 2, "hodnotenia": True, "kedy": "2027-01-12T12:00:00Z"}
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


def test_tabulka_ktora_pribudla_do_starsej_schemy_sa_doplni(k):
    """Dom má číslo schémy z prvej inštalácie. Podľa neho samého by novú tabuľku nikdy nedostal a krok by na nej padal."""
    s = zapoj(k)
    s.tabulky.discard("siet_rada")
    assert not stav(k)[0][0]
    k14.KROK.sprav(k)
    assert "siet_rada" in s.tabulky and stav(k)[0][0]


def test_tajomstvo_kluca_nikde_nie_je_a_databaza_len_tabulky_siete(k):
    s = zapoj(k)
    assert all([k14.SPUSTAC, "generuj", kluc] in s.volania for kluc in (k14.TREZOR_KLUC, k14.TREZOR_PODPIS))
    assert "tajne" not in str(s.volania) + str(k.hlasenia)
    prvy, odober, *prava = k14.prikazy_databazy()
    assert "unix_socket" in prvy and "PASSWORD" not in prvy.upper() and odober.startswith("REVOKE ALL PRIVILEGES")
    # Znenie, o ktorom rozhoduje človek, služba siete nenapíše ani neprepíše.
    navrhy = {r.split("kardea.")[1].split(" ")[0]: r.split(" ON ")[0] for r in prava if "siet_navrhy" in r}
    assert navrhy == {"siet_navrhy": "GRANT SELECT, UPDATE (stav, zapis, prekazka)", "siet_navrhy_obsah": "GRANT SELECT, DELETE"}
    tabuliek = sum(x.read_text(encoding="utf-8").count("CREATE TABLE") for x in (k14.SCHEMA_SIETE, k14.SCHEMA_PERA))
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
    prikazy = [v[0] for v in s.volania]
    potom = prikazy[len(prikazy) - prikazy[::-1].index(pip[-1][0]):]
    assert potom[:2] == ["sync", "mv"]                                  # značka nesmie po výpadku prúdu prežiť knižnicu
    k14.KROK.sprav(k)
    assert len([v for v in s.volania if v[0].endswith("/pip")]) == 2


@pytest.mark.parametrize("zmena, co", [
    (lambda s: s.stav_sluzby(cas="2027-01-12T10:00:00Z"), "dlho o sebe nedala"),
    (lambda s: s.subory.pop(k14.STAV), "dlho o sebe nedala"),
    (lambda s: s.stav_sluzby(posledna_vymena="2027-01-11T11:00:00Z"), "nevymenil zápisy od 2027-01-11 o 11:00 UTC"),
    (lambda s: s.stav_sluzby(posledna_vymena=None), "ani raz, odkedy má preukaz"),
    (lambda s: s.stav_sluzby(caka={"pocet": 1, "od": "2027-01-03"}), "už 9 dní"),
    (lambda s: s.stav_sluzby(navrhy={"pocet": 1, "od": "2027-01-03", "preco": "", "na_cloveka": 0}), "už 9 dní"),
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
    {"caka": {"pocet": 1, "od": "2027-01-06"}}, {"caka": {"pocet": 1, "od": "zle"}}, {"navrhy": None},
    {"navrhy": {"pocet": 0, "od": None, "preco": "", "na_cloveka": 2}}))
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
    assert s.schemy == {1, 3, 4, 6, 9, 14} and f"{k14.ZAKLAD}/jadro/siet/sluzba_skupiny.py" in s.subory
    assert s.pouzivatelia == SIETE and set(s.prava) == {k14.POUZIVATEL, k14.POUZIVATEL_RADY}
    assert s.trezor == {k14.TREZOR_KLUC: True, k14.TREZOR_PODPIS: True, "KARDEA_SKUPINA_SPOJENIE": True}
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


def test_prechod_z_125_pripravi_spojenie_pred_vymenou_clenov(k, monkeypatch):
    from rd import clenovia as C

    s = k.stroje["mozog"]
    stara = f"/etc/systemd/system/{C.SLUZBA}"
    spojenie = "/run/kardea/trezor/skupina_spojenie"
    s.trezor[k14.TREZOR_KLUC] = True
    s.subory.update({C.TREZOR_SUBOR: b"x", stara: b"2026.12.5"})
    s._domov_trezor("napln")
    s.bezi.add(C.SLUZBA)
    assert spojenie not in s.subory and "KARDEA_SKUPINA_SPOJENIE" not in s.trezor
    zapis = s.zapis

    def vymen(cesta, obsah, **kw):
        if cesta == stara:
            assert spojenie in s.subory
        zapis(cesta, obsah, **kw)

    monkeypatch.setattr(s, "zapis", vymen)
    C.nasad(s)
    assert s.trezor["KARDEA_SKUPINA_SPOJENIE"]
    assert s.volania.index([C.TREZOR, "spojenie-skupiny"]) < s.volania.index([C.TREZOR, "napln"]) < s.volania.index(
        ["systemctl", "restart", C.SLUZBA])
    s.volania.clear()
    C.nasad(s)
    assert [C.TREZOR, "spojenie-skupiny"] not in s.volania
    assert ["systemctl", "restart", C.SLUZBA] not in s.volania


def test_neuplny_prechod_z_125_nevymeni_sluzbu_clenov(k, monkeypatch):
    from rd import clenovia as C

    s = k.stroje["mozog"]
    stara = f"/etc/systemd/system/{C.SLUZBA}"
    s.subory.update({C.TREZOR_SUBOR: b"x", stara: b"2026.12.5",
                     "/run/kardea/trezor/siet_sietovy": b"x"})
    s.bezi.add(C.SLUZBA)
    monkeypatch.setattr(s, "_domov_trezor", lambda *args: "")
    with pytest.raises(ChybaPrikazu, match="Kľúč skupiny"):
        C.nasad(s)
    assert s.subory[stara] == b"2026.12.5" and C.SLUZBA in s.bezi
    assert not any(v[0] == "systemctl" for v in s.volania)


def test_dom_v_skupine_dostane_sluzbu_a_druhy_raz_sa_nic_nemeni(k):
    s = v_skupine(k)
    assert {S.SLUZBA} <= s.bezi & s.zapnute and S.POUZIVATEL in s.pouzivatelia and s.trezor[S.TREZOR_KLUC]
    assert s.subory[S.JEDNOTKA] == S.JEDNOTKA_V_REPO.read_bytes() and k14.SLUZBA in s.bezi
    assert [ok for ok, _ in stav(k)] == [True, True]
    s.zapisy.clear()
    s.volania.clear()
    k14.KROK.sprav(k)
    assert s.zapisy == [] and [v for v in s.zmeny() if v[0] in ("systemctl", "mariadb", k14.SPUSTAC)] == [
        [k14.SPUSTAC, "spojenie-skupiny"],
        [k14.SPUSTAC, "generuj", k14.TREZOR_KLUC], [k14.SPUSTAC, "generuj", k14.TREZOR_PODPIS], [k14.SPUSTAC, "napln"],
        ["systemctl", "start", k14.SLUZBA_OCHRANY]]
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
        s.zapis(k14.SUHLAS, json.dumps({"verzia": k14.OBRAZOVKA_VERZIA}))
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


def test_po_prerusenej_aktualizacii_nebezi_stary_program(k, monkeypatch):
    """Krok spadol až po výmene programov, opakovaný už nič nevymenil a služba bežala so starým až do pádu na novej tabuľke."""
    s = zapoj(k)
    s.volania.clear()
    k14.KROK.sprav(k)
    assert not [v for v in s.volania if v[:2] == ["systemctl", "restart"]] and not s.so_starym()       # bez zmeny nič neruší
    program, udaje = f"{k14.ZAKLAD}/jadro/siet/pero.py", k14.VYDANIE
    for n in range(12):
        for stary in (program, udaje):
            s.zapis(stary, b"{}")                                           # dom pred aktualizáciou, služby bežia
            for j in k14.BEZIA:
                s._systemctl("restart", j)
            s.zlyhaj_po = n
            try:
                k14.KROK.sprav(k)
            except ChybaPrikazu:
                pass
            s.zlyhaj_po = None
            k14.KROK.sprav(k)
            assert s.so_starym() == set(), (n, stary)


def test_skupinu_z_formulara_zapne_a_uprace_spravca_stroja(k):
    """Služba členov len zapíše, že sa skupina zmenila. Či má jej služba bežať, sa správca opýta databázy, nie toho súboru."""
    s, restart = zapoj(k), ["systemctl", "try-restart", S.CLENOVIA]
    s.subory[S.ZIADOST] = b"priprav\n"
    S.vybav_ziadost(s)
    assert s.trezor[S.TREZOR_KLUC] and S.TREZOR_SUBOR in s.subory and restart in s.volania and S.SLUZBA not in s.bezi
    s.volania.clear()
    S.vybav_ziadost(s)                                      # prerušené pred reštartom: služba si ho vypýta znova
    assert restart in s.volania and [S.TREZOR, "generuj", S.TREZOR_KLUC] not in s.volania
    s.subory[S.ZIADOST] = b"zosulad\n"
    s.v_skupine = True
    S.vybav_ziadost(s)
    assert S.SLUZBA in s.bezi & s.zapnute
    s.v_skupine = False
    S.vybav_ziadost(s)
    assert S.SLUZBA not in s.bezi | s.zapnute and not s.trezor[S.TREZOR_KLUC]
    del s.subory[S.ZIADOST]
    s.volania.clear()
    S.vybav_ziadost(s)                                      # reštart služby členov súbor zmaže a pomocníka tým zobudí
    assert s.volania == []
    assert "/run/redimo-clenovia/skupina" == S.ZIADOST == clenovia.SKUPINA_ZIADOST


def test_vypnutie_siete_uprace_skupinu_a_zapnutie_ju_vrati(k):
    s = v_skupine(k)
    pred = s.koniec()
    pred = (dict(pred[0]), *(set(x) if isinstance(x, set) else dict(x) for x in pred[1:]))
    s.modul(False)
    assert "domácej skupiny je ešte zapnutá" in stav(k)[-1][1]
    k14.KROK.sprav(k)
    assert ("zosulad", None) in s.vstupy and s.volania.count([*S.SPUSTAC, "zosulad", "vypnuta"]) == 1
    assert s.pouzivatelia == SIETE and set(s.prava) == {k14.POUZIVATEL, k14.POUZIVATEL_RADY}
    assert s.trezor[S.TREZOR_KLUC] and s.trezor[k14.TREZOR_KLUC] and s.trezor[k14.TREZOR_PODPIS]
    assert S.TREZOR_SUBOR in s.subory and not {S.JEDNOTKA, S.STAV} & set(s.subory) and S.SLUZBA not in s.bezi | s.zapnute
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
    assert s.pouzivatelia == SIETE and S.JEDNOTKA not in s.subory and not s.trezor[S.TREZOR_KLUC]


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
    assert domov(["siet", "stav"]) == 1 and k.hlasenia == [k14.OBRAZOVKA, k14.BEZ_SUHLASU]
    assert domov(["siet", "suhlasim"]) == 0 and k14.SLUZBA in s.bezi
    s.stav_sluzby()
    assert domov(["siet", "stav", "--json"]) == 0
    # Čo odchádza a čo nikdy, ukáže aj po súhlase. Pýtať sa už nemá na čo.
    assert json.loads(capsys.readouterr().out)["hlasenia"] == [k14.CO_ODCHADZA, "Som uzol-bcdfghjklm. Poznám 12 uzlov."]
    for veta in ("Čo odchádza", "Čo dom nikdy nepošle sám", "Kto čo vidí"):
        assert veta in k14.CO_ODCHADZA
    assert "24 hod" not in k14.OBRAZOVKA and "prehľad" not in k14.OBRAZOVKA         # text odíde, len keď ho človek schváli
    assert k14.CO_ODCHADZA in k14.OBRAZOVKA and "úhlasím" not in k14.CO_ODCHADZA
    assert k14.NASTAVENIE not in s.subory                   # predvolene adresu nevidí nikto navyše
    k.zapis = k.hlasenia.append
    s.volania.clear()
    assert domov(["siet", "priame", "zapnut"]) == 0 and "uvidia vašu internetovú adresu" in k.hlasenia[-1]
    assert domov(["siet", "dobrovolnicke", "zapnut"]) == 0 and "dobrovoľník" in k.hlasenia[-1]
    assert domov(["siet", "priame", "vypnut"]) == 0
    assert json.loads(s.subory[k14.NASTAVENIE]) == {"priame_spojenie": False, "dobrovolnicke_rele": True}
    assert s.zmeny()[-2:] == [[k14.OCHRANA, "nastav"], ["systemctl", "restart", k14.SLUZBA]]
    assert domov(["siet", "priame"]) == 2 and domov(["siet", "stav", "zapnut"]) == 2


def test_kto_suhlasil_pred_hodnoteniami_tomu_siet_ide_dalej_a_hodnotenia_ostanu_doma(k, domov, monkeypatch, capsys):
    s = zapoj(k)
    assert "ako sa vášmu domu osvedčil iný dom" in k14.CO_ODCHADZA
    s.zapis(k14.SUHLAS, json.dumps({"verzia": k14.OBRAZOVKA_VERZIA}))
    k14.KROK.sprav(k)
    assert set(k14.BEZIA) <= s.bezi and stav(k)[0][0] and suhlasy.cakaju(k) == {}
    k.hlasenia.clear()
    assert domov(["siet", "stav"]) == 0 and k.hlasenia[-1] == k14.BEZ_HODNOTENI
    # Agent ani skript ich nezapne: bez terminálu človeka, bez nového znenia a bez jeho áno sa nič nezapíše.
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: False))
    assert domov(["siet", "suhlasim"]) == 3 and k.hlasenia[-1] == k14.HODNOTENIA_CLOVEK
    assert "hodnotenia" not in json.loads(s.subory[k14.SUHLAS])
    with pytest.raises(ChybaPrikazu):
        suhlasy.odpovedz(k, "siet", True, {})
    assert "hodnotenia" not in json.loads(s.subory[k14.SUHLAS])
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    odpovede = ["nie", "áno"]
    monkeypatch.setattr("builtins.input", lambda text: "Napíšte áno" in text and odpovede.pop(0))
    assert domov(["siet", "suhlasim"]) == 3 and "hodnotenia" not in json.loads(s.subory[k14.SUHLAS])
    assert k14.CO_ODCHADZA in capsys.readouterr().out
    assert domov(["siet", "suhlasim"]) == 0 and json.loads(s.subory[k14.SUHLAS])["hodnotenia"] is True
    k.hlasenia.clear()
    assert domov(["siet", "stav"]) == 0 and k14.BEZ_HODNOTENI not in k.hlasenia


def test_skusenost_ide_peru_s_presnym_id_a_stavom(k, domov, monkeypatch):
    s, videl = zapoj(k), []
    povodne, id_ = s.spusti, h32("zapis").hex()

    def spusti(prikaz, **kw):
        if prikaz[:3] != k14.SPUSTAC_PERA:
            return povodne(prikaz, **kw)
        videl.append(prikaz[3:])
        return Vystup(0, "Zapísané.", "")
    monkeypatch.setattr(s, "spusti", spusti)
    assert domov(["siet", "skusenost", id_, "vratene"]) == 0 and videl == [["skusenost", id_, "vratene"]]
    for zle in (["skusenost"], ["skusenost", id_], ["skusenost", id_, "super"], ["precitaj", "sprava", "vratene"]):
        assert domov(["siet", *zle]) == 2
    assert len(videl) == 1


def test_hodnotenia_pripravuje_casovac_bez_internetu_a_len_po_suhlase():
    jednotky = REPO / "instalacia" / "mozog" / "systemd"
    riadky = (jednotky / k14.CASOVAC_DOVERY.replace(".timer", ".service")).read_text(encoding="utf-8").splitlines()
    for r in (f"ExecStart={' '.join(k14.SPUSTAC_PERA)} zverejni", f"ConditionPathExists={k14.SUHLAS}", "IPAddressDeny=any",
              "RestrictAddressFamilies=AF_UNIX", "MemoryMax=256M", "NoNewPrivileges=yes", "TimeoutStartSec=10min"):
        assert r in riadky, r
    assert "OnUnitActiveSec=24h" in (jednotky / k14.CASOVAC_DOVERY).read_text(encoding="utf-8")
    assert k14.CASOVAC_DOVERY in k14.BEZIA and not [r for r in riadky if r.startswith("User=")]     # schvaľuje správca stroja


def test_zapisy_do_siete_schvaluje_len_clovek_v_terminali(k, domov, capsys, monkeypatch, tmp_path):
    s, videl = zapoj(k), []
    povodne = s.spusti

    def spusti(prikaz, *, vstup=None, **kw):
        if prikaz[:3] != k14.SPUSTAC_PERA:
            return povodne(prikaz, vstup=vstup, **kw)
        videl.append((prikaz[3:], vstup, s.subory.get(prikaz[-1])))
        return Vystup(0, "Hotovo.\n", "")
    monkeypatch.setattr(s, "spusti", spusti)
    monkeypatch.setattr(k14.git_domu, "program", lambda k, prikaz, vstup: (0, {}))
    monkeypatch.setattr(s, "terminal", lambda prikaz: videl.append(prikaz[3:]) or 0, raising=False)
    (tmp_path / "balik").write_bytes(b"obsah")
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: False, read=lambda n: '{"druh": "sprava"}'))
    assert domov(["siet", "odide"]) == 0 and "Hotovo." in capsys.readouterr().out
    assert domov(["siet", "napis"]) == 0 and domov(["siet", "napis", str(tmp_path / "balik")]) == 0
    assert videl[:2] == [(["odide"], None, None), (["napis"], '{"druh": "sprava"}', None)] and videl[2][2] == b"obsah"
    assert not [c for c in s.subory if "balik" in c.rpartition("/")[2]]                 # balík po sebe nič nenechá
    videl.clear()
    assert domov(["siet", "posli", "1"]) == domov(["siet", "preukaz", "v" * 22]) == 3 and videl == []
    assert "len človek" in capsys.readouterr().err
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    for zapis, vyzva in ((["v" * 22], "v" * 22), (["--", "v" * 22], "v" * 22), (["-" + "v" * 21], "-" + "v" * 21),
                         (["--", "--" + "v" * 20], "--" + "v" * 20)):       # výzva je náhodná, začať sa smie aj pomlčkou
        assert domov(["siet", "preukaz", *zapis]) == 0 and videl.pop() == ["ziadost", vyzva]
    for zle in (["ukaz"], ["ukaz", "x"], ["preukaz"], ["odide", "1"]):
        assert domov(["siet", *zle]) == 2
    s.bezi.discard(k14.PERO)
    assert domov(["siet", "odide"]) == 1 and "ešte nebeží" in capsys.readouterr().err


def test_clovek_vidi_cele_znenie_aj_zmeny_balika_a_az_potom_rozhodne(k, domov, capsys, monkeypatch):
    s, videl, balik = zapoj(k), [], base64.b64encode(b"obsah balika").decode()
    navrh = {"druh": "riesenie", "telo": {"nazov": "Dobeh čerpadla", "popis": "Text\u202eobrátený"}, "balik": balik, "odtlacok": "o" * 64}
    povodne, kontrola = s.spusti, [(0, {"opis": "Opis", "subory": [["M", "jadro/a.py"], ["A", "b.md"]], "rozdiel": "+nový riadok"})]

    def spusti(prikaz, **kw):
        if prikaz[:3] != k14.SPUSTAC_PERA:
            return povodne(prikaz, **kw)
        videl.append(prikaz[3:])
        return Vystup(0, json.dumps(navrh) if prikaz[3] == "znenie" else "Schválené.", "")

    def program(k, prikaz, vstup):
        assert (prikaz, vstup) == ("skontroluj", {"balik": balik})
        return kontrola[-1]
    monkeypatch.setattr(s, "spusti", spusti)
    monkeypatch.setattr(k14.git_domu, "program", program)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    odpovede = ["nie", "áno"]

    def otazka(text):
        obrazovka = capsys.readouterr().out
        assert all(x in obrazovka for x in ("Dobeh čerpadla", "zmenený: jadro/a.py", "nový: b.md", "+nový riadok", "Text\\u202eobrátený"))
        assert "Napíšte áno" in text and videl == [["znenie", "1"]]
        return odpovede.pop(0)
    monkeypatch.setattr("builtins.input", otazka)
    assert domov(["siet", "posli", "1"]) == 1 and videl == [["znenie", "1"]]
    videl.clear()
    assert domov(["siet", "posli", "1"]) == 0 and videl[1:] == [["posli", "1", "o" * 64]]
    kontrola.append((1, {"vety": ["V súbore b.md je údaj, ktorý do siete nesmie."]}))       # druhá otázka by zlyhala, odpoveď už nie je
    videl.clear()
    assert domov(["siet", "posli", "1"]) == 1 and videl == [["znenie", "1"]] and "nesmie" in capsys.readouterr().err
    assert domov(["siet", "ukaz", "1"]) == 1


def test_so_zapnutym_modulom_a_vypnutou_sietou_prikaz_poradi(k, domov):
    k.stroje["mozog"].modul(False)
    assert domov(["siet", "suhlasim"]) == 1 and "modul zapni siet" in k.hlasenia[-1]
    assert k.stroje["mozog"].zapisy == []


def test_stav_povie_co_by_odchadzalo_aj_ked_siet_este_nie_je_alebo_je_vypnuta(k, domov):
    k.vydanie(hlavny=None)
    assert domov(["siet", "stav"]) == 0 and k.hlasenia == [k14.CO_ODCHADZA, k14.BEZ_VYDANIA]
    k.hlasenia.clear()
    k.vydanie()
    k.stroje["mozog"].modul(False)
    assert domov(["siet", "stav"]) == 0 and k.hlasenia == [k14.CO_ODCHADZA, k14.VYPNUTA]


# --- jednotka systemd -----------------------------------------------------------------------------------------------------


def test_jednotka_ma_vlastneho_pouzivatela_strop_a_len_kluce_spojeni():
    text = (REPO / "instalacia" / "mozog" / "systemd" / k14.SLUZBA).read_text(encoding="utf-8")
    riadky = [r for r in text.splitlines() if not r.startswith("#")]
    for r in ("User=redimo-siet", "MemoryMax=128M", "NoNewPrivileges=yes", "CapabilityBoundingSet=", "IPAddressDeny=multicast",
              f"Requires={k14.SLUZBA_OCHRANY}", f"ConditionPathExists={k14.SUHLAS}"):
        assert r in riadky, r
    assert [r for r in riadky if r.startswith("LoadCredential")] == [
        "LoadCredential=sietovy:/run/kardea/trezor/siet_sietovy", "LoadCredential=skupina:/run/kardea/trezor/skupina_spojenie"]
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
    from siet import ochrana_siet as oc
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
    from siet import ochrana_siet as oc
    return json.dumps({"nftables": [{"table": {"name": "redimo_siet", **zmeny}}, {"chain": {"hook": hook, "type": "filter"}},
                                    {"rule": {"expr": []}}, {"rule": {"expr": [], "comment": f"redimo {oc.znacka(text)}"}}]})


def test_ochrana_plati_len_s_prave_tymito_pravidlami():
    from siet import ochrana_siet as oc
    text = oc.text_pravidiel(998, adresy("192.0.2.1"), [])
    ine = oc.text_pravidiel(998, adresy("192.0.2.2"), [])
    assert oc.plati(vypis(text), text)
    for zle in (vypis(ine), vypis(text, hook="input"), vypis(text, flags=["dormant"]), "", '{"nftables": []}'):
        assert not oc.plati(zle, text)


def test_podsunuta_domaca_adresa_sa_nepusti(monkeypatch):
    from siet import ochrana_siet as oc
    domaca = ".".join(("192", "168", "1", "1"))
    monkeypatch.setattr(oc.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (x, 443)) for x in (domaca, "198.51.100.7")])
    assert oc.preloz("rele1.redimo.sk") == adresy("198.51.100.7")
    # Skúšobná centrála býva vo vnútornej sieti. Pustí ju len skúšobný počítač s jej vlastným poverením.
    skusobne = {"skusobny": True, "poverenia": [{"uzol": pr.SKUSOBNY_UZOL}]}
    assert oc.laboratorium(skusobne) and set(oc.preloz("rele1.redimo.sk", True)) == set(adresy(domaca, "198.51.100.7"))
    assert not any(oc.laboratorium(x) for x in ({}, {**skusobne, "skusobny": False}, {**UPLNE, "skusobny": True}))

    def bez_internetu(*a, **k):
        raise OSError
    monkeypatch.setattr(oc.socket, "getaddrinfo", bez_internetu)
    assert oc.preloz("rele1.redimo.sk") == []
    # Po zapnutí počítača preklad mien chvíľu nejde, potom sa pravidlá dokončia bez časovača.
    odpovede, pauzy = [[], [], [], adresy("198.51.100.7")], []
    monkeypatch.setattr(oc, "preloz", lambda m, vnutorne: odpovede.pop(0) if odpovede else [])
    monkeypatch.setattr(oc.time, "sleep", pauzy.append)
    assert oc.adresy(["rele1.redimo.sk", "siet.redimo.sk"]) == set(adresy("198.51.100.7")) and pauzy == [oc.PAUZA]
    assert oc.adresy(["rele1.redimo.sk"]) == set() and len(pauzy) == oc.POKUSY and oc.adresy([]) == set()
    assert oc.SKUSOBNY_UZOL == pr.SKUSOBNY_UZOL
    linkova = "::".join(("fe80", "1"))
    assert oc.prekladace(f"search doma\nnameserver 192.0.2.1\nnameserver {linkova}%eth0\nnameserver x\n") == adresy(
        "192.0.2.1", linkova)
    assert oc.mena(UPLNE, False) == ["rele1.redimo.sk", "rele2.redimo.sk", "siet.redimo.sk"] and len(oc.mena(UPLNE, True)) == 4


def test_nastav_nacita_pravidla_len_ked_neplatia(tmp_path, monkeypatch, capsys):
    from siet import ochrana_siet as oc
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
    monkeypatch.setattr(oc, "preloz", lambda m, vnutorne: adresy("198.51.100.7"))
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
    assert stav_["kto_som"] is None and "nemám preukaz" in stav_["vety"][0] and "siet preukaz" in stav_["vety"][0]
    assert a.vymena.odpovedz(kluc("b"), b"{}") is None
    a.sklad.pridaj_preukaz(vydany("a", do="2031-01-01"))            # preukaz príde za behu
    a.zaklad()
    assert a.vymena.uzol == kod("a")
    assert not a.stav()["preukaz_plati"] and not a.stav()["spojeny"]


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
    assert a.strop.na_den == vy.PRENOS_DENNE - 2 * sl.REZIA_RELE        # spojenia s relé sú v tom istom strope
    stav_ = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert stav_["kto_som"] == kod("a") and stav_["posledna_vymena"] == "2027-01-12T12:00:00Z" and stav_["uzlov"] == 4
    assert stav_["caka"] == {"pocet": 1, "od": "2027-01-01"} and stav_["prenos"]["spolu"] > 0
    assert "1 môj zápis" in " ".join(stav_["vety"]) and a.prekazka == ""
    # Reštart si pamätá, koľko sa dnes prenieslo a kedy bola posledná výmena.
    znova = sluzba(tmp_path, s)
    assert stav_["spojeny"] and not znova.stav()["spojeny"]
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
    u = svet.uzavierka("2027-01-12")
    a.sklad.pridaj_uzavierku(u, u["den"])
    a._tep()
    assert a.sklad.tep(kod("a"))["uzavierka"][0] == u["cislo"]          # po novej uzávierke znova, do rady ide, kto ju pozná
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
    kola.clear()

    async def subeh():
        kola.append(1)
        raise OperationalError(1020, "obsah") if len(kola) == 1 else asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):         # súbeh s iným procesom nie je stratené spojenie
        asyncio.run(a._slucka(subeh, 0.001))


@pytest.mark.parametrize("bezia, vrati", (("bc", 2), ("", 0)))
def test_vlastny_zapis_ktory_nikto_nema_sa_ponukne_znova_skor(tmp_path, bezia, vrati):
    """Po výpadku linky sa kolo podarí s centrálou, no iný dom zápis nemá. Čakalo by sa celých desať minút."""
    svet = Podpisany("abc")
    s, internet = Siet(svet, ["centrala", *"abc"]), Internet()
    s.uzly["a"].sklad.vloz(*svet.zapis("a"))

    async def beh():
        a = sluzba(tmp_path, s, kniznica=Kniznica(internet, kluc("a")))
        ulohy = await a.otvor_cesty()
        for m in ("centrala", *bezia):
            c = sp.CestaIroh(b"s" * 32, ["https://rele1.redimo.sk"], kniznica=Kniznica(internet, kluc(m)))
            await c.spusti([])
            ulohy.append(asyncio.create_task(c.prijimaj({sp.OZNACENIE_SIETE: s.uzly[m].odpovedz})))
        a.spojenia.cas_spojenia = 0.2
        dobre = await a.kolo()
        for u in ulohy:
            u.cancel()
        return dobre
    dobre = asyncio.run(beh())
    assert len(s.uzly["centrala"].sklad.dennik(kod("a"))) == 1 and (dobre > 0) is (vrati > 0)


@pytest.mark.parametrize("dobre, cakaj", [(0, sl.INTERVAL_BEZ_NIKOHO), (2, sl.INTERVAL), (None, sl.INTERVAL)])
def test_ked_sa_kolo_nepodarilo_s_nikym_skusi_sa_skor(tmp_path, monkeypatch, dobre, cakaj):
    a, pauzy = sluzba(tmp_path, Siet(Podpisany(), "a")), []

    async def kolo():
        return dobre

    async def spi(sekund):
        pauzy.append(sekund)
        raise asyncio.CancelledError
    monkeypatch.setattr(sl.asyncio, "sleep", spi)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(a._slucka(kolo, sl.INTERVAL))
    assert 0.9 * cakaj <= pauzy[0] <= 1.1 * cakaj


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
    monkeypatch.setattr(sl, "nacitaj_kluc", lambda **kw: (SEMIENKO, par("a-sietovy")))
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


def test_samostatny_uzol_bez_vypisu_identity_a_bez_zapisu(k, domov, capsys, monkeypatch):
    monkeypatch.setattr(k14, "skusobny_pocitac", lambda: False)
    s = zapoj(k)
    s.zapisy.clear()
    s.volania.clear()
    s.stav_sluzby(preukaz_plati=True, spojeny=True)
    assert domov(["siet", "uzol", "--json"]) == 0
    vysledok = json.loads(capsys.readouterr().out)
    assert vysledok["siet"] == 0 and "uzol-" not in str(vysledok)
    povod = licencie.povod().udaje()                           # verejný opis uzla: produkt a pôvod, nič o domácnosti
    assert vysledok["opis"] == {"produkt": povod["nazov"], "povod": povod["web"]}
    assert S.JEDNOTKA not in s.subory                          # dom mimo skupiny súbor jej služby nemá
    s.subory[S.JEDNOTKA] = b""                                 # a keby ostal vypnutý, platí to isté
    assert k14.KROK.samostatny_uzol(k)[0] == 0
    s.zapnute.add(S.SLUZBA)
    assert k14.KROK.samostatny_uzol(k)[0] == 1
    s.zapnute.discard(S.SLUZBA)
    assert not s.zapisy and not s.zmeny()
    s.zapnute.discard(k14.CASOVAC)
    assert k14.KROK.samostatny_uzol(k)[0] == 1
    s.zapnute.add(k14.CASOVAC)
    s.v_skupine = True
    assert k14.KROK.samostatny_uzol(k)[0] == 1


def test_samostatny_uzol_neuzna_cakanie_ani_neplatnu_vymenu(k, monkeypatch):
    monkeypatch.setattr(k14, "skusobny_pocitac", lambda: False)
    assert k14.KROK.samostatny_uzol(k)[0] == 3
    s = zapoj(k)
    s.stav_sluzby(kto_som=None)
    assert k14.KROK.samostatny_uzol(k)[0] == 3
    s.stav_sluzby(preukaz_plati=True, spojeny=False)
    assert k14.KROK.samostatny_uzol(k)[0] == 1
    s.stav_sluzby(preukaz_plati=False, spojeny=True)
    assert k14.KROK.samostatny_uzol(k)[0] == 1
    for cas in (None, "2027-01-11T11:59:59Z", "2027-01-12T12:01:00Z"):
        s.stav_sluzby(preukaz_plati=True, spojeny=True, posledna_vymena=cas)
        assert k14.KROK.samostatny_uzol(k)[0] == 1


def test_novy_uzol_nezdedi_vymenu_ineho_domu(tmp_path):
    s = Siet(Podpisany("ab"), "ab")
    (tmp_path / "a.json").write_text(json.dumps({
        "kto_som": kod("b"), "posledna_vymena": "2027-01-12T11:50:00Z"}), encoding="utf-8")
    a = sluzba(tmp_path, s)
    a.zaklad()
    stav = a.stav()
    assert stav["kto_som"] == kod("a") and stav["preukaz_plati"]
    assert stav["posledna_vymena"] is None


def test_obnova_rele_neprida_druhu_centralu_ani_druhy_prijem(tmp_path, monkeypatch):
    a = sluzba(tmp_path, Siet(Podpisany(), "a"))
    pokusy, pauzy, prijmy = [], [], []
    povodny_strop = a.strop.na_den

    async def otvor(cesta, obsluhy):
        pokusy.append(cesta)
        if len(pokusy) == 1:
            raise TimeoutError
        if len(pokusy) == 2:
            raise OSError("neuverejnit")

    async def prijmi(cesta, obsluhy):
        prijmy.append(cesta)

    async def spi(cas):
        pauzy.append(cas)

    async def beh():
        ulohy = await a.otvor_cesty()
        assert len(ulohy) == 1 and "neuverejnit" not in a.prekazka
        assert a.strop.na_den == povodny_strop - sl.REZIA_RELE * len(pokusy[0].rele)
        await asyncio.gather(*ulohy)

    a.kniznica = object()
    monkeypatch.setattr(sp.CestaIroh, "spusti", otvor)
    monkeypatch.setattr(sp.CestaIroh, "prijimaj", prijmi)
    monkeypatch.setattr(sl.asyncio, "sleep", spi)
    asyncio.run(beh())
    assert len(pokusy) == 3 and len(pauzy) == 2 and pauzy[0] < pauzy[1]
    assert pokusy == [pokusy[0]] * 3 and prijmy == [pokusy[-1]] and not a.prekazka
    assert [type(c) for c in a.spojenia.cesty] == [sp.CestaHttps, sp.CestaIroh]
    assert a.strop.na_den == povodny_strop - sl.REZIA_RELE * len(pokusy[-1].rele)


def test_odmietnuta_vyzva_sa_nevypise_do_zaznamu(domov, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: False))
    vyzva = "v" * 22
    assert domov(["siet", "preukaz", vyzva]) == 3
    vystup = capsys.readouterr()
    assert "len človek" in vystup.err and vyzva not in vystup.err + vystup.out


@pytest.mark.parametrize("stary", [{"verzia": 1}, {}, {"verzia": 1, "hodnotenia": False}, {"verzia": 1, "hodnotenia": 1}])
def test_stary_suhlas_neprida_hodnotenia_bez_cloveka(k, domov, monkeypatch, stary):
    s = zapoj(k)
    povodne = json.dumps(stary)
    s.zapis(k14.SUHLAS, povodne)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: False))
    assert domov(["siet", "suhlasim"]) == 3 and k.hlasenia[-1] == k14.HODNOTENIA_CLOVEK
    assert s.subory[k14.SUHLAS] == povodne.encode('utf-8')
    assert k14.KROK.suhlas(k, lambda text: False) == 3
    assert s.subory[k14.SUHLAS] == povodne.encode('utf-8')
    assert k14.KROK.suhlas(k, lambda text: text == k14.CO_ODCHADZA) == 0
    assert json.loads(s.subory[k14.SUHLAS])["hodnotenia"] is True
