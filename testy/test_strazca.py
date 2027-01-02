"""Strážca hlasu: čo opraví, kedy sa do domu nemieša a že človeku napíše raz. Home Assistant aj služby sú napodobené."""
import asyncio
import configparser
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_brana_config  # noqa: E402
import kardea_domacnost  # noqa: E402
import kardea_ha_pokoj  # noqa: E402
import kardea_ha_upozornenie as upozornenie  # noqa: E402
import kardea_strazca as s  # noqa: E402
from kardea_ha_priprava import ChybaHa, ChybaTokenu  # noqa: E402

from rd import kroky as K  # noqa: E402
from rd.kroky import k08_hlas as k08  # noqa: E402
from rd.stroj import ChybaPrikazu, Vystup  # noqa: E402

CESTA_ZNACKY = s.UDRZBA.as_posix()
PROFIL = kardea_domacnost.nacitaj(KOREN / "domacnost-vzor")
PASMO = ZoneInfo("Europe/Bratislava")
OBED = datetime(2026, 1, 14, 12, 0, tzinfo=PASMO).timestamp()
AI, STRAZ = s.VOLBA + "ai", s.VOLBA + "hlas"
MIESTNE = {"stt_engine": "stt.faster_whisper", "stt_language": "sk", "tts_engine": "tts.piper", "tts_language": "sk_SK"}
CEZ_UCET = {"stt_engine": "stt.kardea_stt", "stt_language": "sk-SK"}


class Mozog(s.Mozog):
    def __init__(self):
        self.brana_ide, self.internet_ide, self.ma_ucet, self.dovod_ai = True, True, True, ""
        self.restarty, self.otazky, self.opravi = [], 0, True
        self.stav = "active"

    def modely(self):
        return {"kardea-auto", "kardea-stt"} if self.ma_ucet else set()

    def ucet(self):
        return self.internet_ide

    def brana(self):
        return self.brana_ide

    def internet(self):
        return self.internet_ide

    def ai(self):
        self.otazky += 1
        return self.dovod_ai

    def _systemctl(self, co, jednotka):
        if co == "is-active":
            return 0, self.stav
        self.restarty.append(jednotka)
        self.brana_ide = self.brana_ide or self.opravi
        return 0, ""


class Dom:
    """Falošný Home Assistant s doplnkami. Čas je virtuálny, jedna kontrola je päť minút."""

    def __init__(self, tmp_path, monkeypatch):
        monkeypatch.setattr(s, "STAV", tmp_path / "strazca.json")
        monkeypatch.setattr(s, "UDRZBA", tmp_path / "udrzba")
        monkeypatch.setattr(s, "ZALOHA_OD", tmp_path / "zaloha_od")
        monkeypatch.setattr(s, "NAHRADA", tmp_path / "prepis_miestny")
        monkeypatch.setattr(s, "KONTROLA", tmp_path / "kontrola.json")
        monkeypatch.setattr(s, "STRAZ_POCITACA", tmp_path / "straz-pocitaca.json")
        monkeypatch.setattr(s, "SIET", tmp_path / "siet.json")
        monkeypatch.setattr(s, "VERZIA", tmp_path / "VERZIA")
        monkeypatch.setattr(s.naklady, "NAPOCITANE", tmp_path / "naklady.json")
        monkeypatch.setattr(s.naklady, "STROP", tmp_path / "strop_ai.json")
        monkeypatch.setattr(s.naklady, "uloz", self._do_databazy)
        monkeypatch.setattr(kardea_ha_pokoj, "time", SimpleNamespace(
            strftime=lambda tvar: datetime.fromtimestamp(self.t, PASMO).strftime(tvar)))
        monkeypatch.setattr(s, "time", SimpleNamespace(
            time=lambda: self.t, localtime=lambda t: datetime.fromtimestamp(t, PASMO).timetuple(), strftime=time.strftime))
        self.t, self.mozog, self.profil = OBED, Mozog(), PROFIL
        self.nejde, self.doplnky = set(), {"core_piper": "started", "core_whisper": "started"}
        self.opravi, self.ide, self.token_plati, self.udalosti, self.spravy, self.trvale = True, True, True, [], [], []
        self.asistentka = dict(MIESTNE)
        self.stavy = {"input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00",
                      STRAZ: "on", AI: "off", "assist_satellite.kuchyna": "idle"}
        self.behy, self.vety, self.databaza, self.db_ide = 0, [], [], True
        self.prepisane = "Skúška, číslo päť."

    # --- spojenie
    def __call__(self, adresa, tajomstva):
        assert (adresa, tajomstva) == (PROFIL.adresa("ha"), {"token": "vzor"})
        return self

    async def __aenter__(self):
        if not self.token_plati:
            raise ChybaTokenu("Home Assistant odmietol prihlásenie, token neplatí")
        if not self.ide:
            raise ConnectionRefusedError
        return self

    async def __aexit__(self, *chyba):
        return False

    async def supervisor(self, cesta, metoda="get", data=None, cas=60):
        _, _, slug, co = cesta.split("/")
        if slug not in self.doplnky:
            raise ChybaHa("neznámy doplnok")
        if co == "info":
            return {"version": "1", "state": self.doplnky[slug]}
        assert (co, metoda) == ("restart", "post")
        self.mozog.restarty.append(slug)
        if self.opravi:
            self.nejde.discard({"core_piper": "hlas", "core_whisper": "prepis"}[slug])

    def _do_databazy(self, dni):
        if not self.db_ide:
            raise ConnectionRefusedError
        self.databaza.append(dni)

    def naklady(self, mesiac, bez_ceny=0, za_sebou=0, kod=0):
        """Čo napočítala brána do dneška; ďalší deň mesiaca je vždy nula."""
        den = datetime.fromtimestamp(self.t, PASMO).strftime("%Y-%m-%d")
        s.naklady.NAPOCITANE.write_text(json.dumps({
            "dni": {den: {"rozhovor": {"pocet": 9, "zlyhalo": za_sebou, "bez_ceny": bez_ceny, "cena": mesiac}}},
            "modely": ["vzor-1"] if bez_ceny else [],
            "zlyhania": {"za_sebou": za_sebou, "kod": kod, "cas": int(self.t)}}), encoding="utf-8")

    async def zavolaj(self, typ, cas=30, **polia):
        if typ == "get_config":
            return {"state": "RUNNING"}
        if typ == "get_states":
            return [*({"entity_id": e, "state": x, "attributes": {}} for e, x in self.stavy.items()),
                    {"entity_id": upozornenie.NAPIS, "state": "off", "attributes": {"last_triggered": self.behy or None}}]
        if typ == "conversation/agent/homeassistant/debug":
            return {"results": [None if "povely" in self.nejde else {"match": True}]}
        if typ == "assist_pipeline/pipeline/list":
            kardea = {"id": "p1", "name": "Kardea", "language": "sk", **self.asistentka}
            return {"preferred_pipeline": "p1", "pipelines": [kardea]}
        if typ == "assist_pipeline/pipeline/update":
            assert polia.pop("pipeline_id") == "p1"
            return self.asistentka.update({k: polia[k] for k in MIESTNE})
        if typ == "stt/engine/list":
            return {"providers": [{"engine_id": e, "supported_languages": [j]} for e, j in (("stt.kardea_stt", "sk-SK"),
                                                                                          ("stt.faster_whisper", "sk"))]}
        if typ == "config/entity_registry/get":
            return {"platform": "litellm" if "kardea" in polia["entity_id"] else "cloud"}
        if typ == "fire_event":
            self.naklady_doma, self.kontrola_doma, self.siet_doma, self.straz_doma = (
                polia["event_data"].get(k) for k in ("naklady", "kontrola", "siet", "straz"))
            return self.udalosti.append(polia["event_data"]["hlas"])
        assert typ == "call_service", typ
        if polia["domain"] == "script":
            if "napis" in self.nejde:
                raise ChybaHa("Service script.redimo_domov_napis not found.")
            self.behy += 1
            return self.spravy.append(polia["service_data"]["text"])
        self.trvale.append(polia["service_data"]["message"])

    async def povedz(self, text):
        self.vety.append(text)
        if "hlas" in self.nejde:
            raise urllib.error.HTTPError("http://192.0.2.10", 500, "x", {}, None)
        return bytes(20000)

    async def prepis(self, zvuk):
        if "prepis" in self.nejde:
            raise TimeoutError
        return True, self.prepisane if len(zvuk) > len(s.TICHO) * 1.5 else ""

    # --- dej
    async def _spi(self, sekund):
        self.t += sekund

    def beh(self, kolko=1):
        for _ in range(kolko):
            self.t += 300
            self.veta = s.raz(self.profil, "vzor", mozog=self.mozog, spojenie=self, cas=lambda: self.t, cakaj=self._spi)
        return self.veta

    def pokaz(self, *co, opravi=True):
        self.nejde |= {c for c in co if c != "brana"}
        self.mozog.brana_ide = "brana" not in co and self.mozog.brana_ide
        self.opravi = self.mozog.opravi = opravi


@pytest.fixture
def dom(tmp_path, monkeypatch):
    return Dom(tmp_path, monkeypatch)


# --- oprava -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("co, restart", [("brana", s.JEDNOTKA), ("hlas", "core_piper"), ("prepis", "core_whisper")])
def test_co_bezi_a_neodpoveda_sa_po_troch_neuspechoch_restartuje_potichu(dom, co, restart):
    dom.beh()
    dom.pokaz(co)
    dom.beh(2)
    assert dom.mozog.restarty == [] and "2. raz" in dom.veta
    assert dom.beh() == "Hlas aj povely fungujú." and dom.mozog.restarty == [restart]
    dom.beh(5)
    assert dom.spravy == dom.trvale == [] and dom.mozog.restarty == [restart]      # nie je čo riešiť, človeka to netrápi
    assert dom.udalosti[-1]["opravene"][0]["co"] == s.MENA[co]                     # ale dom si pamätá, čo urobil


def test_kratky_vypadok_nie_je_porucha(dom):
    for _ in range(4):
        dom.pokaz("brana", "hlas", "prepis", "povely")
        dom.beh(2)
        dom.nejde, dom.mozog.brana_ide = set(), True
        dom.beh()
    assert dom.mozog.restarty == dom.spravy == []


def test_ked_restart_nepomoze_pridu_dve_vety_a_viac_nic(dom):
    dom.pokaz("hlas", opravi=False)
    dom.beh(3)
    assert dom.spravy == ["Miestny hlas nejde ani po reštarte, dom neodpovie nahlas; povely aj automatizácie fungujú ďalej, "
                          "povedzte to prosím agentovi."]
    dom.beh(30)
    assert len(dom.spravy) == 1 and dom.mozog.restarty == ["core_piper"] * 2       # najviac dvakrát za deň
    dom.nejde.clear()
    dom.beh()
    assert len(dom.spravy) == 1                                                    # prvý úspech ešte nemusí vydržať
    dom.beh(4)
    assert dom.spravy[1:] == ["Miestny hlas už zasa ide."] and dom.trvale == []


def test_druha_oprava_dostane_cas_a_na_druhy_den_sa_skusa_znova(dom):
    dom.pokaz("brana", opravi=False)
    dom.beh(3)
    dom.beh(2)
    assert len(dom.mozog.restarty) == 1
    dom.beh(2)
    assert len(dom.mozog.restarty) == 2
    dom.beh(24 * 12 - 10)
    assert len(dom.mozog.restarty) == 2
    dom.beh(12)
    assert len(dom.mozog.restarty) == 4 and len(dom.spravy) == 1                   # nový deň, dva pokusy, ale nie nová správa


def test_porucha_ktora_sa_vracia(dom):
    dom.pokaz("hlas")
    dom.beh(3)
    dom.pokaz("hlas")
    dom.beh(4)
    assert dom.mozog.restarty == ["core_piper"] * 2 and dom.spravy == []           # dvakrát pomohla oprava
    dom.pokaz("hlas")
    dom.beh(6)
    assert len(dom.mozog.restarty) == 2 and len(dom.spravy) == 1
    dom.nejde.clear()
    dom.beh(3)
    assert dom.spravy[1:] == ["Miestny hlas už zasa ide."]
    dom.pokaz("hlas")
    dom.beh(6)
    assert dom.spravy[2:] == ["Miestny hlas nejde a dnes sa to vracia, dom neodpovie nahlas; povely aj automatizácie "
                              "fungujú ďalej, povedzte to prosím agentovi."]
    for _ in range(6):                                                             # ďalej už mlčí, kým to nevydrží celý deň
        dom.nejde.clear()
        dom.beh(6)
        dom.pokaz("hlas", opravi=False)
        dom.beh(6)
    assert len(dom.spravy) == 3
    dom.nejde.clear()
    dom.beh(24 * 12 + 2)
    assert dom.spravy[3:] == ["Miestny hlas už zasa ide."]


def test_mimo_zoznamu_sa_nerestartuje_nic(dom):
    assert set(s.OPRAVY.values()) == {"kardea-litellm.service", "core_piper", "core_whisper"}
    dom.mozog.dovod_ai, dom.stavy[AI] = "poskytovateľ AI neodpovedá", "on"
    dom.pokaz("povely")
    dom.beh(2)
    dom.naklady(1, za_sebou=3, kod=401)
    dom.beh(28)
    assert dom.mozog.restarty == [] and "Slovenské povely a voľný rozhovor nejdú" in dom.spravy[0]


@pytest.mark.parametrize("stav", ["inactive", "activating", "deactivating", "unknown", ""])
def test_branu_ktoru_niekto_zastavil_nezapne(dom, stav):
    dom.pokaz("brana")
    dom.mozog.stav = stav
    dom.beh(8)
    assert dom.mozog.restarty == [] and dom.spravy[0].startswith("Voľný rozhovor nejde; povely")


@pytest.mark.parametrize("doplnky", [{"core_piper": "stopped"}, {}])
def test_doplnok_ktory_clovek_zastavil_alebo_odobral_nezapne(dom, doplnky):
    dom.pokaz("hlas")
    dom.doplnky = doplnky
    dom.beh(8)
    assert dom.mozog.restarty == [] and len(dom.spravy) == 1 and "ani po reštarte" not in dom.spravy[0]


def test_preruseny_beh_opravu_rata(dom, monkeypatch):
    """Výpadok prúdu uprostred reštartu nesmie viesť k tretiemu a štvrtému pokusu."""
    dom.pokaz("brana")
    dom.beh(2)
    monkeypatch.setattr(dom.mozog, "restartuj", lambda jednotka: (_ for _ in ()).throw(KeyboardInterrupt))
    monkeypatch.setattr(s, "asyncio", SimpleNamespace(run=asyncio.run, to_thread=_hned))
    with pytest.raises(KeyboardInterrupt):
        dom.beh()
    assert len(json.loads(s.STAV.read_text(encoding="utf-8"))["sluzby"]["brana"]["opravy"]) == 1


async def _hned(f, *a):
    return f(*a)


def test_dve_kontroly_naraz_neobidu_denny_strop(dom, monkeypatch):
    pytest.importorskip("fcntl")
    dom.pokaz("brana", opravi=False)
    dom.beh(5)
    assert len(dom.mozog.restarty) == 1
    svet = {"mozog": dom.mozog, "spojenie": dom, "cas": lambda: dom.t, "cakaj": dom._spi}
    druha, povodna = [], dom.mozog.brana

    def brana():                                                                   # druhá príde, keď prvá už stav načítala
        if not druha:
            druha.append("")
            druha[0] = s.raz(PROFIL, "vzor", **svet)
        return povodna()
    monkeypatch.setattr(dom.mozog, "brana", brana)
    dom.beh()
    assert druha == ["Iná kontrola hlasu ešte beží."] and len(dom.mozog.restarty) == 2
    dom.beh(20)
    assert len(dom.mozog.restarty) == 2


def test_vypnutie_strazenia_dnesne_restarty_nezabudne(dom):
    dom.pokaz("hlas", opravi=False)
    dom.beh(10)
    assert dom.mozog.restarty == ["core_piper"] * 2
    dom.stavy[STRAZ] = "off"
    dom.beh()
    dom.stavy[STRAZ] = "on"
    dom.beh(20)
    assert dom.mozog.restarty == ["core_piper"] * 2


def test_prepis_je_opraveny_az_ked_spozna_znamu_vetu(dom):
    dom.prepisane = ""                                                             # beží a na všetko vráti úspech bez textu
    dom.beh(4)
    assert dom.mozog.restarty == ["core_whisper"] and dom.udalosti[-1]["opravene"] == []
    assert len(dom.spravy) == 1 and dom.spravy[0].startswith("Miestny prepis reči nejde ani po reštarte")
    dom.prepisane = "Titulky vytvoril niekto iný."                                 # text, ktorý nikto nepovedal
    dom.beh(2)
    dom.pokaz("hlas", opravi=False)                                                # skúša sa už len ticho
    dom.beh(3)
    assert "prepis" in dom.udalosti[-1]["nejde"] and "Miestny prepis reči už zasa ide." not in dom.spravy
    dom.nejde.clear()
    dom.prepisane = "Skuška čislo 5"
    dom.beh(2)
    assert dom.udalosti[-1]["nejde"] == {} and dom.spravy[-1].endswith("už zasa idú.")


# --- kedy sa do domu nemieša ------------------------------------------------------------------------------

def test_bez_internetu_nerestartuje_nic_a_o_rozhovore_mlci(dom):
    dom.mozog.internet_ide = False
    dom.pokaz("brana", "hlas", opravi=False)
    dom.beh(20)
    assert dom.mozog.restarty == []
    assert dom.spravy == ["Miestny hlas nejde, dom neodpovie nahlas; povely aj automatizácie fungujú ďalej, "
                          "povedzte to prosím agentovi."]
    dom.mozog.internet_ide = True
    dom.beh()
    assert dom.mozog.restarty == [s.JEDNOTKA, "core_piper"] and "Voľný rozhovor nejde ani po reštarte" in dom.spravy[1]


def test_pocas_prace_na_dome_a_zalohy_nerata_neuspechy(dom):
    dom.pokaz("brana", "hlas", opravi=False)
    s.UDRZBA.write_text(str(int(dom.t) + 3600), encoding="ascii")
    assert dom.beh(11) == "Na dome sa práve pracuje, kontrola hlasu počká." and dom.vety == []
    assert dom.beh().startswith("Nejde")                                           # zabudnutá značka po čase prestane platiť
    s.UDRZBA.unlink()
    s.ZALOHA_OD.write_text(datetime.fromtimestamp(dom.t, PASMO).strftime("%H:%M\n"), encoding="ascii")
    assert "nočná záloha" in dom.beh(23)
    s.ZALOHA_OD.write_text("???", encoding="ascii")
    dom.stavy["sensor.backup_stav"] = "create_backup"
    assert "zálohuje" in dom.beh()
    assert dom.mozog.restarty == dom.spravy == []
    dom.stavy["sensor.backup_stav"] = "idle"
    dom.beh(3)
    assert dom.mozog.restarty == [s.JEDNOTKA, "core_piper"] and len(dom.spravy) == 2


@pytest.mark.parametrize("co", ["praca", "nocna_zaloha", "zaloha", "internet", "rozhovor", "bez_domu"])
def test_co_sa_zacne_pocas_opravy_zastavi_dalsi_restart(dom, monkeypatch, co):
    """Brána sa po reštarte dve minúty neozýva a hlas čaká na svoju opravu. Medzitým sa na dome začalo niečo iné."""
    dom.pokaz("brana", "hlas", opravi=False)

    async def spi(sekund):
        dom.t += sekund
        cas = datetime.fromtimestamp(dom.t, PASMO).strftime("%H:%M")
        {"praca": lambda: s.UDRZBA.write_text(str(dom.t + 3600), encoding="ascii"),
         "nocna_zaloha": lambda: s.ZALOHA_OD.exists() or s.ZALOHA_OD.write_text(cas, encoding="ascii"),
         "zaloha": lambda: dom.stavy.update({"sensor.backup_stav": "create_backup"}),
         "internet": lambda: setattr(dom.mozog, "internet_ide", False),
         "rozhovor": lambda: dom.stavy.update({"assist_satellite.kuchyna": "listening"}),
         "bez_domu": lambda: monkeypatch.setattr(dom, "zavolaj", _nejde)}[co]()
    monkeypatch.setattr(dom, "_spi", spi)
    dom.beh(3)
    assert dom.mozog.restarty == [s.JEDNOTKA]


async def _nejde(*a, **k):
    raise ConnectionResetError


def test_ked_dom_prave_stichol_nevie_sa_ci_nezalohuje(dom):
    dom.pokaz("brana")
    dom.beh(2)
    dom.ide = False
    dom.beh(2)
    assert dom.mozog.restarty == []
    dom.beh()                                                                      # tri neúspechy za sebou sú výpadok, nie záloha
    assert dom.mozog.restarty == [s.JEDNOTKA]


def test_zaloha_cez_polnoc(dom):
    s.ZALOHA_OD.write_text("23:30\n", encoding="ascii")
    for hodina, minuta, ano in ((23, 29, False), (23, 30, True), (1, 29, True), (1, 30, False)):
        t = datetime(2026, 1, 14, hodina, minuta, tzinfo=PASMO).timestamp()
        assert bool(s.udrzba(t)) is ano, (hodina, minuta)


def test_rozhovor_neprerusi(dom):
    dom.pokaz("brana", "hlas")
    dom.stavy["assist_satellite.kuchyna"] = "listening"
    dom.beh(5)
    assert dom.mozog.restarty == dom.vety == []
    dom.stavy["assist_satellite.kuchyna"] = "idle"
    dom.beh()
    assert dom.mozog.restarty == [s.JEDNOTKA]


def test_v_noci_opravuje_ale_nepise(dom):
    dom.t = datetime(2026, 1, 14, 22, 0, tzinfo=PASMO).timestamp()
    dom.pokaz("hlas", opravi=False)
    dom.beh(90)
    assert dom.mozog.restarty == ["core_piper"] * 2 and dom.spravy == []
    dom.beh(6)                                                                     # šesť hodín ráno
    assert len(dom.spravy) == 1
    druhy = dom.t = datetime(2026, 1, 15, 22, 0, tzinfo=PASMO).timestamp()
    dom.nejde.clear()
    dom.beh(3)
    dom.pokaz("prepis", opravi=False)
    dom.beh(20)
    dom.nejde.clear()
    dom.beh(100)
    assert dom.t > druhy and dom.spravy[1:] == ["Miestny hlas už zasa ide."]       # čo sa v noci pokazilo a opravilo, už netrápi


def test_vypnute_strazenie_nic_neskusa(dom):
    dom.stavy[STRAZ] = "off"
    dom.pokaz("hlas")
    assert dom.beh(6) == "Stráženie hlasu je vypnuté." and dom.vety == dom.mozog.restarty == dom.spravy == []
    dom.stavy.pop(STRAZ)                                                           # modul v dome ešte nie je, stráži sa
    dom.beh(3)
    assert dom.mozog.restarty == ["core_piper"]


# --- Home Assistant sám -------------------------------------------------------------------------------------

def test_vypadok_home_assistanta_povie_az_po_navrate_a_brana_sa_opravi_aj_bez_neho(dom):
    dom.ide = False
    dom.pokaz("brana")
    dom.beh(6)
    assert dom.mozog.restarty == [s.JEDNOTKA] and dom.spravy == []
    dom.ide = True
    dom.beh(3)
    assert dom.spravy == ["Home Assistant bol od 12:05 do 12:35 mimo prevádzky, povely ani automatizácie vtedy nešli; "
                          "teraz už beží."]
    dom.ide = False
    dom.beh(2)
    dom.ide = True
    dom.beh(2)
    assert len(dom.spravy) == 1                                                    # reštart pri aktualizácii nie je porucha


def test_odmietnuty_prikaz_ani_token_nie_su_vypadok(dom):
    dom.token_plati = False
    assert "nový token" in dom.beh(5)
    dom.token_plati, povodne = True, dom.zavolaj

    async def odmieta(typ, cas=30, **polia):
        if typ == "get_states":
            raise ChybaHa("Unauthorized")
        return await povodne(typ, cas, **polia)
    dom.zavolaj = odmieta
    assert dom.beh(5) == "Home Assistant príkaz neprijal: Unauthorized."
    dom.zavolaj = povodne
    dom.beh(2)
    assert dom.spravy == []


def test_chyba_programu_nie_je_vypadok_domu(dom):
    """Strážca, ktorý padá, nesmie hlásiť výpadok Home Assistanta ani vyzerať, že stráži."""
    dom.beh()
    dom.prepis = None
    for _ in range(8):
        with pytest.raises(TypeError):
            dom.beh()
    assert not s.prehlad(PROFIL, dom.t)[0]["ok"] and dom.spravy == []


def test_ked_skript_hlaseni_nejde_ukaze_to_aplikacia(dom):
    dom.pokaz("hlas", "napis", opravi=False)
    dom.beh(4)
    assert dom.spravy == [] and len(dom.trvale) == 1
    dom.nejde.discard("napis")
    dom.nejde.discard("hlas")
    dom.beh(3)
    assert dom.spravy == ["Miestny hlas už zasa ide."] and len(dom.trvale) == 1


# --- rozhovor s AI -------------------------------------------------------------------------------------------

def test_platena_skuska_len_na_ziadost_a_raz_za_hodinu(dom):
    dom.beh(30)
    assert dom.mozog.otazky == 0
    dom.stavy[AI] = "on"
    dom.beh(36)
    assert dom.mozog.otazky == 3
    dom.mozog.ma_ucet = False
    dom.beh(36)
    assert dom.mozog.otazky == 3                                                   # bez účtu niet koho skúšať


def test_platena_skuska_je_raz_za_hodinu_aj_ked_odpoved_nepride(dom, monkeypatch):
    dom.t = datetime(2026, 1, 14, 22, 0, tzinfo=PASMO).timestamp()                 # v noci o tom človek vedieť nemôže
    dom.stavy[AI], zapisane = "on", []

    def ai():                                                                      # poskytovateľ otázku mohol zaúčtovať
        zapisane.append(json.loads(s.STAV.read_text(encoding="utf-8"))["ai"] == dom.t)
        return "poskytovateľ AI neodpovedá"
    monkeypatch.setattr(dom.mozog, "ai", ai)
    dom.beh(48)
    assert dom.spravy == [] and zapisane == [True] * 4


def test_odmietnuty_kluc_povie_dovod_a_po_oprave_to_ohlasi(dom):
    dom.stavy[AI], dom.mozog.dovod_ai = "on", s.AI_KODY[401]
    dom.beh(25)
    assert dom.spravy == ["Voľný rozhovor nejde, poskytovateľ AI odmieta kľúč domácnosti; povely aj automatizácie fungujú ďalej, "
                          "povedzte to prosím agentovi."]
    dom.beh(12)
    assert dom.mozog.otazky == 4
    dom.mozog.dovod_ai = ""
    dom.beh(24)
    assert dom.spravy[1:] == ["Voľný rozhovor už zasa ide."] and dom.mozog.restarty == []


def test_neplatny_kluc_ukazu_skutocne_rozhovory_aj_bez_platenej_skusky(dom):
    dom.naklady(1, za_sebou=2, kod=401)
    dom.beh(5)
    assert dom.spravy == []
    dom.naklady(1, za_sebou=3, kod=401)
    dom.beh(5)
    assert dom.spravy == ["Voľný rozhovor nejde, poskytovateľ AI odmieta kľúč domácnosti; povely aj automatizácie fungujú ďalej, "
                          "povedzte to prosím agentovi."]
    dom.naklady(1.1)
    dom.beh(3)
    assert dom.spravy[1:] == ["Voľný rozhovor už zasa ide."] and dom.mozog.otazky == 0
    dom.naklady(1.1, za_sebou=9, kod=500)                                          # výpadok siete nie je chyba účtu
    dom.beh(5)
    assert len(dom.spravy) == 2


# --- miestny prepis namiesto toho cez účet ------------------------------------------------------------------------

def prepis(dom):
    return dom.asistentka["stt_engine"], dom.asistentka["stt_language"], s.NAHRADA.exists()


UCET, MIESTNY = ("stt.kardea_stt", "sk-SK", False), ("stt.faster_whisper", "sk", True)


@pytest.mark.parametrize("co", ["internet", "brana", "strop"])
def test_povely_hlasom_idu_aj_ked_prepis_cez_ucet_nejde(dom, co):
    """Hlasová jednotka by bez toho nerozumela ani „zhasni“, hoci miestny prepis v dome beží."""
    dom.asistentka.update(CEZ_UCET)
    dom.beh()
    dom.stavy[s.STROP_AI] = "5"
    dom.mozog.internet_ide = co != "internet"
    dom.naklady(5 if co == "strop" else 1)
    if co == "brana":
        dom.pokaz("brana", opravi=False)
    dom.beh()
    assert prepis(dom) == (MIESTNY if co == "strop" else UCET)                     # jeden výpadok ešte nič neznamená
    dom.beh(5)
    assert prepis(dom) == MIESTNY and dom.udalosti[-1]["miestne"] == co
    dom.mozog.internet_ide = dom.mozog.brana_ide = True
    dom.stavy[s.STROP_AI] = "50"
    dom.beh(2)
    assert prepis(dom) == UCET
    dom.beh()
    assert dom.udalosti[-1]["miestne"] == ""


def test_co_si_vybral_clovek_nemeni(dom):
    dom.asistentka.update(stt_engine="stt.cudzi", stt_language="sk")
    dom.mozog.internet_ide = False
    dom.beh(4)
    assert dom.asistentka["stt_engine"] == "stt.cudzi" and not s.NAHRADA.exists()
    dom.asistentka.update(CEZ_UCET)
    dom.beh(3)
    assert prepis(dom) == MIESTNY
    dom.asistentka.update(stt_engine="stt.cudzi", stt_language="sk")               # vybral si počas výpadku
    dom.mozog.internet_ide = True
    dom.beh(4)
    assert dom.asistentka["stt_engine"] == "stt.cudzi" and not s.NAHRADA.exists()


def test_na_pokazeny_miestny_prepis_neprepne(dom):
    dom.asistentka.update(CEZ_UCET)
    dom.pokaz("prepis", opravi=False)
    dom.mozog.internet_ide = False
    dom.beh(4)
    assert prepis(dom) == UCET


def test_vypnuty_modul_po_sebe_nic_nenecha(dom):
    dom.asistentka.update(CEZ_UCET)
    dom.stavy[s.STROP_AI] = "5"
    dom.naklady(6)
    dom.beh(3)
    assert prepis(dom) == MIESTNY and s.naklady.doniesol_strop() == 5
    s.vypni(PROFIL, "vzor", mozog=dom.mozog, spojenie=dom, cas=lambda: dom.t)
    assert prepis(dom) == UCET and s.naklady.doniesol_strop() == 0
    s.vypni(PROFIL, "vzor", spojenie=None)                                         # druhý raz už Home Assistant netreba


# --- náklady na AI ---------------------------------------------------------------------------------------------------

def test_strop_povie_pri_osemdesiatich_percentach_a_po_minuti(dom):
    dom.stavy[s.STROP_AI] = "10.0"
    dom.naklady(7.9)
    dom.beh(2)
    assert dom.spravy == [] and s.naklady.doniesol_strop() == 10
    dom.naklady(8.1)
    dom.beh(3)
    assert dom.spravy == ["AI stála tento mesiac asi 8,10 $ z 10,00 $; keď sa suma minie, voľný rozhovor do konca mesiaca "
                          "prestane, povely aj automatizácie pôjdu ďalej."]
    dom.naklady(10.2)
    dom.beh(3)
    assert dom.spravy[1:] == ["Mesačná suma na AI 10,00 $ sa minula, voľný rozhovor preto stojí do prvého v mesiaci, alebo "
                              "kým ju na stránke Domov nezvýšite; povely aj automatizácie fungujú ďalej."]
    dom.stavy[s.STROP_AI] = "20"
    dom.beh(2)
    dom.naklady(16.5)
    dom.beh(2)
    assert len(dom.spravy) == 3 and "16,50 $ z 20,00 $" in dom.spravy[2]
    dom.t = datetime(2026, 2, 1, 9, 0, tzinfo=PASMO).timestamp()                   # nový mesiac, brána ešte nič nepripočítala
    dom.beh(3)
    dom.naklady(17)
    dom.beh(2)
    assert len(dom.spravy) == 4 and dom.naklady_doma["mesiac"] == 17


def test_v_noci_o_peniazoch_nepise(dom):
    dom.t = datetime(2026, 1, 14, 23, 0, tzinfo=PASMO).timestamp()
    dom.stavy[s.STROP_AI] = "10"
    dom.naklady(12)
    dom.beh(80)
    assert dom.spravy == []
    dom.beh(6)
    assert len(dom.spravy) == 1 and dom.spravy[0].startswith("Mesačná suma")


def test_neznamu_cenu_prizna_raz_a_len_ked_je_co_strazit(dom):
    dom.naklady(0, bez_ceny=5)
    dom.beh(3)
    assert dom.spravy == [] and dom.naklady_doma["bez_ceny"] == 5
    dom.stavy[s.STROP_AI] = "10"
    dom.beh(5)
    assert dom.spravy == ["Mesačnú sumu na AI neviem ustrážiť, lebo cenu modelu vzor-1 nepoznám; skutočné náklady uvidíte v "
                          "účte u poskytovateľa."]


def test_nedostupna_databaza_nic_nezastavi_a_dobehne_sa(dom, capsys):
    dom.db_ide = False
    dom.naklady(1)
    dom.pokaz("hlas")
    dom.beh(3)
    assert dom.mozog.restarty == ["core_piper"] and dom.databaza == []
    assert "neskôr (ConnectionRefusedError)" in capsys.readouterr().out
    dom.db_ide = True
    dom.beh(3)
    assert len(dom.databaza) == 1                                                  # raz, kým brána nepripočíta ďalšie
    dom.naklady(2)
    os.utime(s.naklady.NAPOCITANE, (dom.t, dom.t))
    dom.beh(2)
    assert len(dom.databaza) == 2


def test_naklady_sa_nosia_aj_s_vypnutym_strazenim_hlasu(dom):
    dom.stavy.update({STRAZ: "off", s.STROP_AI: "3"})
    dom.naklady(3)
    dom.beh(2)
    assert s.naklady.doniesol_strop() == 3 and len(dom.databaza) == 1 and len(dom.spravy) == 1
    dom.stavy[s.STROP_AI] = "unavailable"                                          # Home Assistant modul práve načítava
    dom.beh()
    assert s.naklady.doniesol_strop() == 3


# --- nočná kontrola domu ----------------------------------------------------------------------------------------------

def test_vysledok_nocnej_kontroly_odnesie_do_domu(dom, monkeypatch, capsys):
    def prijmi(text):
        monkeypatch.setattr(s.sys, "stdin", io.StringIO(text))
        return s.main(["kontrola"])
    dom.beh()
    assert dom.kontrola_doma is None
    nalezy = [{"co": "Záloha je stará dva dni.", "rada": "Pozrite disk.", "krok": "12"}, {"co": "x" * 900, "rada": ""}]
    assert prijmi(json.dumps({"cas": dom.t, "nalezy": nalezy})) == 0
    pred = len(dom.udalosti)
    dom.beh()
    assert len(dom.udalosti) == pred + 1                                           # hneď, nie až o hodinu
    prvy, dlhy = dom.kontrola_doma["nalezy"]
    assert prvy == {"co": "Záloha je stará dva dni.", "rada": "Pozrite disk."} and len(dlhy["co"]) == 250
    for zle in ("", "[]", '{"cas": 1}', '{"cas": "x", "nalezy": []}'):
        assert prijmi(zle) == 1 and "nedá uložiť" in capsys.readouterr().err
    dom.beh()
    assert dom.kontrola_doma["nalezy"][0] == prvy                                  # čo sa nedalo prečítať, staré neprepíše
    s.KONTROLA.write_text("{", encoding="utf-8")
    dom.beh()
    assert dom.kontrola_doma is None


def test_vysledok_dennej_straze_pocitaca_odnesie_do_domu_zvlast(dom, monkeypatch):
    dom.beh()
    assert dom.straz_doma is None
    nalez = {"co": "Na disku počítača je voľných už len 3 %.", "rada": "Uvoľnite miesto."}
    monkeypatch.setattr(s.sys, "stdin", io.StringIO(json.dumps({"cas": dom.t, "nalezy": [nalez]})))
    assert s.main(["straz"]) == 0
    pred = len(dom.udalosti)
    dom.beh()
    assert len(dom.udalosti) == pred + 1 and dom.straz_doma["nalezy"] == [nalez] and dom.kontrola_doma is None
    monkeypatch.setattr(s.sys, "stdin", io.StringIO("{"))
    assert s.main(["straz"]) == 1 and s.main(["nieco"]) == 2


def test_komu_dom_v_sieti_veri_odnesie_do_domu_bez_znakov_sablony(dom):
    dom.beh()
    assert dom.siet_doma is None                                                   # dom, ktorý v sieti nikdy nebol
    kod, veta = "uzol-" + "b" * 10, "Vaše hodnotenie −428 z 1000: 1 riešenie sa vrátilo."
    cas = datetime.fromtimestamp(dom.t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    polozky = [{"uzol": kod, "veta": veta}, {"uzol": kod, "veta": "{{ states('x') }}![a](b)<i>"}, {"uzol": "Zlý kód", "veta": "x"}]

    def napis(**zmeny):
        s.SIET.write_text(json.dumps({"cas": cas, "kto_som": kod, "dovera": polozky, **zmeny}), encoding="utf-8")
        dom.beh()
    napis()
    prvy, druhy = dom.siet_doma["dovera"]
    assert dom.siet_doma["zapnuta"] and prvy == {"uzol": kod, "veta": veta} and not set("{}[]<>()!'") & set(druhy["veta"])
    napis(kto_som=None)
    assert dom.siet_doma == {"zapnuta": False, "dovera": []}
    napis(cas="2020-01-01T00:00:00Z")
    dom.beh(12)
    assert dom.siet_doma == {"zapnuta": False, "dovera": []}                       # sieť je vypnutá, starý stav už neplatí
    s.SIET.write_text("{", encoding="utf-8")
    dom.beh()
    assert dom.siet_doma is None


def test_o_aktualizacii_dom_vie_cely_den(dom):
    dom.beh()
    s.VERZIA.write_text("2027.1.0\n", encoding="utf-8")
    dom.beh()
    assert dom.udalosti[-1]["aktualizacia"] == {}                                  # prvú verziu neaktualizoval, tá tu už bola
    s.VERZIA.write_text("2027.2.0\n", encoding="utf-8")
    dom.beh()
    od = dom.udalosti[-1]["aktualizacia"]["cas"]
    assert dom.udalosti[-1]["aktualizacia"] == {"cas": od, "verzia": "2027.2.0"} and od == int(dom.t)
    dom.beh(24 * 12 - 2)
    assert dom.udalosti[-1]["aktualizacia"]["cas"] == od
    dom.beh(3)
    assert dom.udalosti[-1]["aktualizacia"] == {}


# --- vety ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("co, asistentka, cast", [
    (("prepis",), {}, "Miestny prepis reči nejde ani po reštarte, dom nerozumie hovorenému slovu; povely môžete písať"),
    (("prepis",), {"stt_engine": "stt.cudzi"}, "bez internetu by dom nerozumel hovorenému slovu; povely aj automatizácie"),
    (("prepis", "brana"), CEZ_UCET, "dom nerozumie hovorenému slovu; povely môžete písať v aplikácii"),
    (("hlas",), {"tts_engine": "tts.cudzi"}, "bez internetu by dom neodpovedal nahlas; povely"),
    (("hlas",), {"tts_engine": s.HLAS_DOMU}, "dom neodpovie nahlas; povely"),                     # prirodzený si nikto nevybral
    (("hlas",), {"tts_engine": s.HLAS_DOMU, "vyber": "Olivia"}, "bez internetu by dom neodpovedal nahlas; povely"),
    (("brana",), {}, "Voľný rozhovor nejde ani po reštarte; povely aj automatizácie fungujú ďalej"),
    (("brana",), CEZ_UCET, "Voľný rozhovor nejde ani po reštarte; povely aj automatizácie fungujú ďalej"),       # prepisuje dom
    (("hlas", "prepis"), {}, "Miestny hlas a miestny prepis reči nejdú ani po reštarte, dom nerozumie hovorenému slovu;"),
    (("povely",), {}, "Slovenské povely nejdú, dom nerozumie tomu, čo mu poviete; zariadenia ovládate v aplikácii"),
])
def test_veta_povie_co_to_pre_ludi_znamena(dom, co, asistentka, cast):
    dom.stavy[s.VYBER_HLASU] = asistentka.get("vyber", "miestny")
    dom.asistentka.update({k: v for k, v in asistentka.items() if k != "vyber"})
    dom.pokaz(*co, opravi=False)
    dom.beh(3)
    (sprava,) = dom.spravy
    assert cast in sprava and sprava.count(".") == 1 and sprava.endswith("povedzte to prosím agentovi.")


def test_tyka_kto_si_to_zelal(dom):
    dom.profil = PROFIL.__class__(**{**PROFIL.__dict__, "asistentka": PROFIL.asistentka.__class__(
        **{**PROFIL.asistentka.__dict__, "oslovovanie": "tykanie"})})
    dom.pokaz("povely")
    dom.beh(3)
    assert "mu povieš; zariadenia ovládaš" in dom.spravy[0] and dom.spravy[0].endswith("povedz to prosím agentovi.")


def test_modulu_posiela_len_zmeny_a_raz_za_hodinu_ze_zije(dom):
    dom.beh(25)
    assert len(dom.udalosti) == 3 and dom.udalosti[0]["nejde"] == {}
    dom.pokaz("povely")
    dom.beh(4)
    assert dom.udalosti[-1]["nejde"] == {"povely": {"co": "slovenské povely", "od": int(dom.t) - 900,
                                                    "dovod": "slovenská otázka ostala bez odpovede"}}


# --- skutočné volania ---------------------------------------------------------------------------------------------

def test_hlas_a_prepis_idu_cez_verejne_rozhranie_home_assistanta(monkeypatch):
    volania = []

    def odpoved(adresa, data=None, hlavicky=None, cas=10):
        volania.append((adresa, data, hlavicky))
        return {"tts_get_url": b'{"url": "http://ine/api/tts_proxy/x.wav", "path": "/api/tts_proxy/x.wav"}',
                "x.wav": b"RIFF....WAVEfmt data\xff\xff\xff\xffVZORKY",
                PREPIS: b'{"text": "ahoj", "result": "success"}'}[adresa.rpartition("/")[2]]
    PREPIS = "stt.faster_whisper"
    monkeypatch.setattr(s, "_http", odpoved)
    ha = s.HaHlas("192.0.2.10", {"token": "vzor"})
    assert asyncio.run(ha.povedz("Skúška.")) == b"VZORKY" and asyncio.run(ha.prepis(b"x")) == (True, "ahoj")
    assert [v[0] for v in volania] == ["http://192.0.2.10/api/tts_get_url", "http://192.0.2.10/api/tts_proxy/x.wav",
                                       "http://192.0.2.10/api/stt/stt.faster_whisper"]
    assert json.loads(volania[0][1])["cache"] is False and "sample_rate=16000" in volania[2][2]["X-Speech-Content"]
    assert all(v[2]["Authorization"] == "Bearer vzor" for v in volania)


def test_mozog_pozna_ziju_branu_odmietnutie_a_vypadok(monkeypatch, tmp_path):
    monkeypatch.setattr(s, "ETC", tmp_path)
    (tmp_path / "litellm_key").write_text("vzor\n", encoding="utf-8")
    m = s.Mozog()

    def odpovie(co):
        def http(adresa, data=None, hlavicky=None, cas=10):
            if isinstance(co, Exception):
                raise co
            return b"{}"
        monkeypatch.setattr(s, "_http", http)
    odpovie(None)
    assert m.brana() and m.internet() and m.ai() == ""
    odpovie(urllib.error.HTTPError("http://x", 429, "x", {}, None))
    assert m.internet() and not m.brana() and m.ai() == s.AI_KODY[429]
    odpovie(urllib.error.HTTPError("http://x", 400, "x", {}, None))
    assert m.ai() == s.AI_KODY[403]                                                # odpovedal, hoci odmietavo
    odpovie(urllib.error.HTTPError("http://x", s.NEVIE_SA, "x", {}, None))
    assert m.ai() is None
    odpovie(TimeoutError())
    assert not m.internet() and not m.brana() and m.ai() == "poskytovateľ AI neodpovedá"
    (tmp_path / "litellm_key").unlink()
    assert m.ai() == "poskytovateľ AI neodpovedá"


def test_skuska_ai_neveri_vete_brany_a_skusi_aj_nahradny_ucet(monkeypatch, tmp_path):
    """Veta, ktorú brána povie namiesto účtu, nie je odpoveď účtu. Kde je účtov viac, stačí, že odpovie jeden."""
    monkeypatch.setattr(s, "ETC", tmp_path)
    monkeypatch.setattr(s, "CIEL", str(tmp_path / "config.yaml"))
    (tmp_path / "litellm_key").write_text("vzor\n", encoding="utf-8")
    kody, otazky = {"kardea-auto": 402, "kardea-auto-zaloha1": 401}, []

    def http(adresa, data=None, hlavicky=None, cas=10):
        otazka = json.loads(data)
        otazky.append(otazka["model"])
        assert otazka["disable_fallbacks"] is True
        if kod := kody.get(otazka["model"]):
            raise urllib.error.HTTPError(adresa, kod, "x", {}, None)
        return b"{}"
    monkeypatch.setattr(s, "_http", http)
    for kluce in ({"GEMINI_API_KEY"}, {"GEMINI_API_KEY", "MISTRAL_API_KEY"}):
        (tmp_path / "config.yaml").write_text(json.dumps(kardea_brana_config.zostav(kluce)), encoding="utf-8")
        assert s.Mozog().ai() == s.AI_KODY[402]
    del kody["kardea-auto-zaloha1"]
    assert s.Mozog().ai() == ""
    assert otazky == ["kardea-auto"] + ["kardea-auto", "kardea-auto-zaloha1"] * 2


def test_skuska_ktoru_brana_neposlala_nic_nemeni(dom, monkeypatch):
    dom.stavy[AI], dom.mozog.dovod_ai = "on", s.AI_KODY[402]
    dom.beh(25)
    assert len(dom.spravy) == 1
    dom.mozog.dovod_ai = None                                                      # minula sa mesačná suma
    dom.beh(24)
    assert len(dom.spravy) == 1                                                    # nehlási, že rozhovor už zasa ide


def test_restartuje_len_bezuicu_alebo_spadnutu_sluzbu(monkeypatch):
    volania, stav = [], "failed\n"

    def run(prikaz, **k):
        volania.append(prikaz)
        return subprocess.CompletedProcess(prikaz, 0, stav.encode(), b"")
    monkeypatch.setattr(s.subprocess, "run", run)
    assert s.Mozog().restartuj(s.JEDNOTKA) and volania[-1] == ["systemctl", "restart", s.JEDNOTKA]
    stav = "inactive\n"
    assert not s.Mozog().restartuj(s.JEDNOTKA) and volania[-1] == ["systemctl", "is-active", s.JEDNOTKA]


# --- krok inštalácie, práca na dome a nočná kontrola ------------------------------------------------------------------

class Stroj:
    """Stroj mozog pre krok 08: programy odpovedajú, že je všetko v poriadku, časovače bežia po zapnutí."""
    meno = "mozog"

    def __init__(self, stav=None):
        self.subory, self.volania, self.stav, self.zapnute = {}, [], stav, set()

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(prikaz)
        if prikaz[0] == "systemctl":
            if prikaz[1] in ("enable", "restart"):
                self.zapnute.add(prikaz[2])
            stav = {"is-active": "active", "is-enabled": "enabled"}.get(prikaz[1], "") if prikaz[-1] in self.zapnute else ""
            return Vystup(0, stav, "")
        if prikaz == [k08.STRAZCA, "stav"]:
            return Vystup(0, json.dumps(self.stav or [{"id": "strazca", "ok": True, "co": "Skúša sa.", "rada": ""}]), "")
        return Vystup(0, json.dumps([{"id": "x", "ok": True, "co": "V poriadku.", "rada": ""}]), "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(cesta)
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.subory[cesta] = obsah


def test_krok_08_strazcu_zapne_hned_vyskusa_a_porucha_ho_nezastavi():
    mozog = Stroj()
    k = K.Kontext({"mozog": mozog}, {}, None, lambda m: None)
    assert not all(z.ok for z in K.over_krok(k08.KROK, k))
    k08.KROK.sprav(k)
    assert ["systemctl", "start", "redimo-domov-strazca.service"] == mozog.volania[-1]
    assert {k08.CASOVAC, k08.STRAZ} <= mozog.zapnute and "/opt/kardea/bin/kardea_strazca.py" in mozog.subory
    # Program potrebuje všetko, čo sám načíta, inak by sa na stroji mozog vôbec nerozbehol.
    zdroj = (KOREN / "jadro/kardea/bin/kardea_strazca.py").read_text(encoding="utf-8")
    potrebuje = {f"{m}.py" for m in re.findall(r"^(?:import|from) (kardea_\w+)", zdroj, re.M)}
    assert potrebuje <= set(k08.PROGRAMY)
    assert all(z.ok for z in K.over_krok(k08.KROK, k))
    mozog.stav = [{"id": "strazca", "ok": True, "co": "Skúša sa.", "rada": ""},
                  {"id": "ai", "ok": True, "co": "Voľný rozhovor teraz nejde.", "rada": "", "povedane": True}]
    assert K.kod(K.over_krok(k08.KROK, k)) == 0                                    # výpadok poskytovateľa AI nevráti aktualizáciu
    mozog.stav = [{"id": "strazca", "ok": False, "co": "Nikto nestráži.", "rada": "Spustite krok."}]
    assert K.kod(K.over_krok(k08.KROK, k)) == 1
    mozog.zapnute.discard(k08.STRAZ)
    assert "nikto nestráži" in K.over_krok(k08.KROK, k)[-1].co


def test_kym_sa_robi_krok_strazca_o_tom_vie(tmp_path):
    """Značku číta strážca, preto musí sedieť cesta aj tvar. Po kroku ešte štvrť hodiny doznieva."""
    (tmp_path / "k96_a.py").write_text(
        "from rd.kroky import Krok, Zistenie\n"
        "class A(Krok):\n    id = '96-a'\n"
        "    def over(self, k): return [Zistenie(True, 'OK.')]\n"
        "    def sprav(self, k): k.pri_praci()\n"
        "KROK = A()\n", encoding="utf-8")
    mozog, videne, od = Stroj(), [], time.time()
    k = K.Kontext({"mozog": mozog, "hostitel": Stroj()}, {"stav_subor": str(tmp_path / "stav.json")}, None, print)
    k.pri_praci = lambda: videne.append(float(mozog.subory[CESTA_ZNACKY]))
    K.sprav("96-a", k, str(tmp_path))
    assert videne[0] >= od + 3600 and 600 <= float(mozog.subory[CESTA_ZNACKY]) - od <= 1000
    k.pri_praci = lambda: 1 / 0
    with pytest.raises(ZeroDivisionError):
        K.sprav("96-a", k, str(tmp_path))
    assert float(mozog.subory[CESTA_ZNACKY]) - time.time() <= 900                  # nepodarený krok strážcu neuspí na tri hodiny

    class Vypnuty(Stroj):
        def zapis(self, *a, **k):
            raise ChybaPrikazu("stroj nebeží")
    k.pri_praci = lambda: None
    for stroj in (None, Vypnuty()):
        k.stroje["mozog"] = stroj
        assert K.sprav("96-a", k, str(tmp_path))[0].ok


# --- príkazový riadok a jednotky --------------------------------------------------------------------------------------

def test_strazca_rozlisi_pracu_od_cakania_a_poruchy(dom):
    def vysledok():
        return s.prehlad(PROFIL, dom.t)[0]["vysledok"]

    assert vysledok() == "neoverene"
    dom.beh()
    assert vysledok() == "overene"
    dom.stavy[STRAZ] = "off"
    dom.beh()
    assert vysledok() == "vypnute"
    dom.stavy.pop(STRAZ)
    dom.pokaz("povely")
    dom.beh()
    assert vysledok() == "porucha"
    s.UDRZBA.write_text(str(int(dom.t) + 3600), encoding="ascii")
    dom.beh()
    assert vysledok() == "odlozene" and "overene_od" not in s.nacitaj_stav()


def test_den_miestnych_kontrol_iba_bez_medzery_a_s_cerstvym_vysledkom():
    stav = s._prazdny()
    teraz = s.DEN
    stav["cas"] = teraz
    assert s._doklad(stav, teraz) == ("neoverene", False)
    for cas in range(teraz, teraz + s.DEN, 300):
        s._zaznamenaj(stav, "overene", cas)
    teraz += s.DEN
    assert not s._doklad(stav, teraz)[1]
    s._zaznamenaj(stav, "overene", teraz)
    assert s._doklad(stav, teraz) == ("overene", True)
    assert s._doklad(stav, teraz - 1) == ("neoverene", False)
    teraz += s.MEDZERA + 1
    assert s._doklad(stav, teraz) == ("neoverene", False)
    s._zaznamenaj(stav, "overene", teraz)
    assert s._doklad(stav, teraz) == ("overene", False)


def test_prehlad_vie_ci_strazca_zije_a_co_nejde(dom):
    assert not s.prehlad(PROFIL, dom.t)[0]["ok"]                                   # ešte nebežal
    dom.pokaz("povely")
    dom.beh(3)
    z = s.prehlad(PROFIL, dom.t + 60)
    assert [x["ok"] for x in z] == [True, True] and z[1]["povedane"]               # porucha krok nezastaví, len sa prizná
    assert z[1]["co"] == "Slovenské povely teraz nejdú (slovenská otázka ostala bez odpovede)."
    assert not s.prehlad(PROFIL, dom.t + 3600)[0]["ok"]
    bez = PROFIL.__class__(**{**PROFIL.__dict__, "moduly": {**PROFIL.moduly, "samokontrola": False}})
    assert s.prehlad(bez, dom.t + 3600)[0]["ok"]


def test_prikazovy_riadok(dom, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(s, "ETC", tmp_path)
    monkeypatch.setenv("KARDEA_DOMACNOST", str(KOREN / "domacnost-vzor"))
    assert s.main([]) == s.main(["restartuj"]) == 2 and s.main(["raz"]) == 3
    capsys.readouterr()
    assert s.main(["stav"]) == 1 and json.loads(capsys.readouterr().out)[0]["id"] == "strazca"
    (tmp_path / "ha_token").write_text("vzor\n", encoding="utf-8")
    monkeypatch.setattr(s, "raz", lambda profil, token: f"beh s {token}")
    assert s.main(["raz"]) == 0 and capsys.readouterr().out == "beh s vzor\n"
    monkeypatch.setenv("KARDEA_DOMACNOST", str(tmp_path / "nic"))
    assert s.main(["stav"]) == 3 and not json.loads(capsys.readouterr().out)[0]["ok"]


def test_jednotky_bezia_kazdych_pat_minut_a_nesmu_zapisovat_inam():
    def jednotka(meno):
        c = configparser.ConfigParser(interpolation=None, strict=False)
        c.optionxform = str
        c.read_string((KOREN / "instalacia/mozog/systemd" / meno).read_text(encoding="utf-8"))
        return c
    sluzba, casovac = jednotka("redimo-domov-strazca.service"), jednotka("redimo-domov-strazca.timer")
    assert sluzba["Service"]["ExecStart"].endswith("/opt/kardea/bin/kardea_strazca.py raz")
    assert sluzba["Service"]["ReadWritePaths"] == "/var/lib/kardea" and sluzba["Service"]["ProtectSystem"] == "strict"
    assert casovac["Timer"]["OnCalendar"] == "*:0/5" and casovac["Install"]["WantedBy"] == "timers.target"
    assert int(sluzba["Service"]["TimeoutStartSec"]) > len(s.OPRAVY) * (180 + s.NABEH + 90)     # reštart, nábeh, skúška


def test_prerusena_kontrola_zrusi_suvisly_rad(dom, monkeypatch):
    dom.beh()
    veta = s.nacitaj_stav()
    veta["overene_od"] = dom.t - s.DEN
    s.zapis_stav(veta)
    assert s.prehlad(PROFIL, dom.t)[0]["kontroly_24h"]

    async def prerus(strazca):
        assert s.nacitaj_stav()["rozpracovane"]
        raise RuntimeError("prerušenie")

    with monkeypatch.context() as m:
        m.setattr(s.Strazca, "raz", prerus)
        with pytest.raises(RuntimeError, match="prerušenie"):
            dom.beh()
    assert s.prehlad(PROFIL, dom.t)[0]["vysledok"] == "neoverene"
    dom.beh()
    assert s.nacitaj_stav()["overene_od"] == dom.t
    assert not s.prehlad(PROFIL, dom.t)[0]["kontroly_24h"]


def test_skutocna_odpoved_nahradi_platenu_otazku(dom):
    dom.stavy[AI] = "on"
    dom.naklady(1)
    dom.beh()
    assert s.prehlad(PROFIL, dom.t)[0]["ai"] == "overene" and not dom.mozog.otazky
    dom.naklady(1, za_sebou=3, kod=401)
    dom.beh()
    z = s.prehlad(PROFIL, dom.t)[0]
    assert z["vysledok"] == "overene" and z["ai"] == "porucha" and not dom.mozog.otazky
    dom.naklady(1.1)
    dom.beh()
    assert s.prehlad(PROFIL, dom.t)[0]["ai"] == "overene" and not dom.mozog.otazky
    assert s.prehlad(PROFIL, dom.t + s.HODINA)[0]["ai"] == "neoverene"


def test_udrzba_po_zapise_pokusu_zastavi_opravu(dom, monkeypatch):
    dom.pokaz("brana")
    dom.beh(2)
    zapis = s.zapis_stav

    def zacni_udrzbu(stav, *args):
        zapis(stav, *args)
        if stav.get("sluzby", {}).get("brana", {}).get("opravy"):
            monkeypatch.setattr(s, "udrzba", lambda teraz: "údržba")

    monkeypatch.setattr(s, "zapis_stav", zacni_udrzbu)
    dom.beh()
    assert dom.mozog.restarty == [] and not s.nacitaj_stav()["sluzby"]["brana"]["opravy"]


def test_jedna_porucha_az_do_skutocnej_obnovy(dom):
    def zoznam():
        return s.prehlad(PROFIL, dom.t)[0]["poruchy"]

    dom.pokaz("brana", opravi=False)
    dom.beh(3)
    p, = zoznam()
    assert p["sluzba"] == "brana" and p["stav"] == "trva" and p["pokusy_24h"] == 1
    prvy = s.nacitaj_stav()["sluzby"]["brana"]["opravy"][0]
    assert p["najskor"] == prvy + s.MEDZI_OPRAVAMI
    dom.beh(3)
    q, = zoznam()
    assert q["cislo"] == p["cislo"] and q["pokusy_24h"] == 2 and q["najskor"] == prvy + s.DEN
    dom.stavy[STRAZ] = "off"
    dom.beh()
    assert zoznam()[0]["stav"] == "neoverene"
    dom.stavy[STRAZ], dom.mozog.brana_ide = "on", True
    dom.beh()
    assert zoznam()[0]["stav"] == "obnovene"
    dom.pokaz("brana", opravi=False)
    dom.beh(3)
    assert zoznam()[0]["cislo"] > p["cislo"] and len(dom.mozog.restarty) == 2


def test_rozpocet_zastavi_otazku_bez_vypnutia_miestnej_kontroly(dom):
    dom.stavy.update({AI: "on", s.STROP_AI: "5"})
    for suma, chyba, vysledok in ((5, 0, "vycerpany"), (3, 1, "neuplny")):
        dom.naklady(suma, bez_ceny=chyba, za_sebou=1, kod=500)
        dom.beh()
        z = s.prehlad(PROFIL, dom.t)[0]
        assert z["rozpocet"] == vysledok and z["ai"] == "odlozene" and z["vysledok"] == "overene"
        assert not dom.mozog.otazky and s.nacitaj_stav()["ai"] == 0
    assert s.prehlad(PROFIL, dom.t + s.HODINA)[0]["rozpocet"] == "neoverene"


def test_na_stranku_posle_len_docasne_vynechane_ucty(dom):
    dom.naklady(1)
    subor = s.naklady.NAPOCITANE
    d = json.loads(subor.read_text())
    d["vynechane"] = {"Google": dom.t + 900, "Mistral": dom.t - 1, "cudzie": dom.t + 900}
    subor.write_text(json.dumps(d))
    dom.beh(1)
    assert dom.naklady_doma["vynechane"] == ["Google"]
