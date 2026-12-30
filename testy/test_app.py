"""Server aplikácie od telefónu po Home Assistant: skutočné HTTPS na 127.0.0.1, skutočné listiny členov a zmluva s aplikáciou.

Falošný je len Home Assistant na druhom konci WebSocketu. Domácnosť, ľudia, zariadenia aj kľúče sú vymyslené, vznikajú za behu.
"""
import hashlib
import http.client
import ipaddress
import json
import queue
import re
import secrets
import socket
import ssl
import struct
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit
from zoneinfo import ZoneInfo

import pytest
import yaml

import test_siet_sklad as tss
from test_siet_zapis import RA, h32
from testy import pomoc_ha as ph
from testy.pomoc_moduly import uprav, vzor
from testy.test_ha_clenovia import Mozog, cas

sys.path.insert(0, str(RA / "jadro" / "kardea" / "bin"))
import kardea_app as app  # noqa: E402
import kardea_app_cert as cert  # noqa: E402
import kardea_app_dom as kd  # noqa: E402
import kardea_app_ha as spoj  # noqa: E402
import kardea_app_mdns as mdns  # noqa: E402
import kardea_kanal as kanal  # noqa: E402

ZMLUVA = yaml.safe_load((RA / "docs" / "ROZHRANIE-APP.yaml").read_text(encoding="utf-8"))
SCHEMY = "\n".join((RA / "schema" / s).read_text(encoding="utf-8")
                   for s in ("004_skupina.sql", "006_clenovia.sql", "007_aplikacia.sql"))
DOMA, INDE = (str(ipaddress.ip_network(s)[777]) for s in ("192.168.0.0/16", "10.0.0.0/8"))
ZVONKA = str(ipaddress.ip_address(0x08080808))          # verejná adresa, zloží sa až za behu
SVETLO, IZBA_EMY, TERMOSTAT = "light.vzor_strop", "light.vzor_detska", "climate.vzor_obyvacka"
SNIMAC, ZAMOK, KAMERA = "sensor.vzor_teplota_detska", "lock.vzor_vchod", "camera.vzor_dvor"
RADIO, ROLETA, ODCHOD = "media_player.vzor_reproduktor_obyvacka", "cover.vzor_roleta", "script.redimo_domov_odchod_odchadzame"
OKNO, POCASIE, KALENDAR = "binary_sensor.vzor_okno_spalna", "weather.vzor_domov", "calendar.vzor_rodina"
MOBIL_JANY, MOBIL_PETRA = "device_tracker.vzor_telefon_jana", "device_tracker.vzor_telefon_peter"
NAKUP = "todo.redimo_domov_nakup_zoznam"
TICHO, BUDIK = "input_boolean.redimo_domov_ticho", "redimo_domov_budik_{}_r_vzor_reproduktor_spalna"


def zariadenie(nazov, izba, *ziadosti, citlive=False, hlas=True):
    return {"nazov": nazov, "izba": izba, "citlive": citlive or bool(ziadosti), "hlas": hlas and not (citlive or ziadosti),
            "ziadosti": list(ziadosti)}


ZARIADENIA = {
    SVETLO: zariadenie("Obývačka Strop", "obyvacka"), IZBA_EMY: zariadenie("Svetlá pri posteli", "detska"),
    "light.vzor_zahrada": zariadenie("Záhrada", None), "switch.vzor_nehlasova": zariadenie("Čerpadlo", "kupelna", hlas=False),
    TERMOSTAT: zariadenie("Termostat", "obyvacka"), SNIMAC: zariadenie("Teplomer", "detska"),
    RADIO: zariadenie("Reproduktor", "obyvacka"), ROLETA: zariadenie("Roleta", "spalna"),
    "media_player.vzor_reproduktor_spalna": zariadenie("Budík na stolíku", "spalna"),
    ZAMOK: zariadenie("Vchodové dvere", "obyvacka", "odomkni", "zamkni"), KAMERA: zariadenie("Dvor", None, citlive=True),
    "scene.vzor_film": zariadenie("Film", None), ODCHOD: zariadenie("Odchádzame z domu", None),
    TICHO: zariadenie("Tichý režim", None, hlas=False), OKNO: zariadenie("Okno", "spalna", hlas=False),
    "binary_sensor.vzor_dym": zariadenie("Dym", "detska", hlas=False)}


# --- falošný Home Assistant ------------------------------------------------------------------------------------------


class Zasuvka:
    """Jeden WebSocket. Pozná len príkazy, ktoré server naozaj posiela; iný je chyba skúšky."""

    def __init__(self, ha):
        self.ha, self.von, self.sleduje, self.vypadnutie = ha, queue.Queue(), {}, object()
        self.von.put({"type": "auth_required"})

    def recv(self, timeout=None):
        try:
            m = self.von.get(timeout=timeout)
        except queue.Empty:
            raise TimeoutError from None
        if m is self.vypadnutie:
            raise ConnectionError("spojenie zavreté")
        return json.dumps(m)

    def close(self):
        self.von.put(self.vypadnutie)

    def send(self, text):
        m = json.loads(text)
        if m["type"] == "auth":
            assert m["access_token"] == "skusobny"
            return self.von.put({"type": "auth_ok"})
        id = m["id"]
        if m["type"] == "subscribe_events":
            self.sleduje[m["event_type"]] = id
            return self._vysledok(id, None)
        if m["type"] == "ping":
            return None if self.ha.mlci else self.von.put({"id": id, "type": "pong"})
        if self.ha.nabieha:                             # našu časť ešte nenačítal, na stavy odpovie neskoro
            return None if m["type"] == "get_states" else self.von.put(
                {"id": id, "type": "result", "success": False, "error": {"code": "unknown_command"}})
        von = {"get_states": lambda: list(self.ha.stavy.values()),
               "redimo_domov/aplikacia": lambda: {"ok": True, "zariadenia": self.ha.zariadenia},
               "redimo_domov/aplikacia_povel": lambda: self.ha.povel(m),
               "redimo_domov/aplikacia_rozhovor": lambda: self.ha.rozhovor(m),
               "call_service": lambda: self.ha.sluzba(m)}[m["type"]]

        def odpovedz():
            try:
                self._vysledok(id, von())
            except KeyError:
                self.von.put({"id": id, "type": "result", "success": False, "error": {"code": "not_found"}})
        threading.Thread(target=odpovedz, daemon=True).start()

    def _vysledok(self, id, vysledok):
        self.von.put({"id": id, "type": "result", "success": True, "result": vysledok})


class FalosnyHa:
    def __init__(self):
        self.stavy, self.zariadenia, self.povely, self.spravy, self.spojenia, self.zije = {}, dict(ZARIADENIA), [], [], [], True
        self.odpoved = None                             # funkcia povelu; bez nej zariadenie poslúchne
        self.otazky, self.mlci, self.nabieha = [], False, False
        self.udaje = {}                                 # entita → čo o nej povie služba predpovede, kalendára alebo zoznamu

    def pripoj(self):
        if not self.zije:
            raise ConnectionRefusedError
        self.spojenia.append(Zasuvka(self))
        return self.spojenia[-1]

    def stav(self, eid, state, pred=0, **atributy):
        """Nový stav; `pred` je, pred koľkými sekundami sa zariadenie ozvalo."""
        kedy = (teraz() - timedelta(seconds=pred)).isoformat()
        stary = self.stavy.get(eid)
        self.stavy[eid] = {"entity_id": eid, "state": state, "attributes": atributy or (stary or {}).get("attributes", {}),
                           "last_reported": kedy, "last_updated": kedy,
                           "last_changed": stary["last_changed"] if stary and stary["state"] == state else kedy}
        for ws in self.spojenia[-1:] if self.zije else ():
            if "state_changed" in ws.sleduje:
                ws.von.put({"id": ws.sleduje["state_changed"], "type": "event", "event": {
                    "event_type": "state_changed", "data": {"entity_id": eid, "old_state": stary, "new_state": self.stavy[eid]}}})

    def vypadni(self):
        self.zije = False
        for ws in self.spojenia:
            ws.close()

    def povel(self, m):
        self.povely.append((m["osoba"], m["entita"], m["akcia"], m.get("hodnota")))
        if self.odpoved:
            return self.odpoved(m)
        if m["akcia"] in ("zapni", "vypni"):
            self.stav(m["entita"], "on" if m["akcia"] == "zapni" else "off")
        if m["akcia"].startswith("nakup_"):
            veci = self.udaje[NAKUP]["items"]
            if m["akcia"] == "nakup_pridaj":
                veci.append({"uid": f"u{len(veci)}", "summary": m["hodnota"], "status": "needs_action"})
            else:
                vec = next(v for v in veci if v["uid"] == m["hodnota"])
                vec["status"] = {"nakup_kupene": "completed", "nakup_spat": "needs_action"}[m["akcia"]]
            self.stav(NAKUP, str(sum(v["status"] == "needs_action" for v in veci)))
        return {"ok": True, "veta": "Hotovo."}

    def sluzba(self, m):
        if m["domain"] == "script":
            return self.spravy.append(m["service_data"])
        assert (m["domain"], m["service"]) in (("weather", "get_forecasts"), ("calendar", "get_events"),
                                               ("todo", "get_items")) and m["return_response"]
        eid = m["target"]["entity_id"]
        return {"response": {eid: self.udaje[eid]}}

    def rozhovor(self, m):
        self.otazky.append((m["osoba"], m["text"], m["konverzacia"]))
        return {"ok": True, "veta": f"Odpoveď na: {m['text']}", "konverzacia": "k1"}


# --- domácnosť a telefóny ---------------------------------------------------------------------------------------------


def teraz():
    return datetime.fromisoformat(ph.HODINY["teraz"])


def cakaj(podmienka, cas=20):
    do = time.monotonic() + cas
    while not (v := podmienka()):
        assert time.monotonic() < do, "nestalo sa to"
        time.sleep(0.01)
    return v


class Databaza(tss.Sqlite):
    """SQLite zo skutočnej schémy aj s pohľadmi, prístupná zo všetkých vlákien servera."""

    def __init__(self):
        povodne = tss.sqlite3.connect
        tss.sqlite3 = SimpleNamespace(connect=lambda *a, **k: povodne(*a, check_same_thread=False, **k))
        try:
            super().__init__()
        finally:
            tss.sqlite3 = sys.modules["sqlite3"]
        for pohlad in re.findall(r"CREATE VIEW IF NOT EXISTS .*?;", SCHEMY, re.S):
            self.c.execute(pohlad)


class Telefon:
    """Zariadenie s vlastným kľúčom P-256. Súkromný kľúč z neho nikdy neodíde."""

    def __init__(self, svet, verzia=0):
        from cryptography.hazmat.primitives.asymmetric import ec
        self.svet, self.kluc, self.verzia = svet, ec.generate_private_key(ec.SECP256R1()), verzia
        self.id = self.susienka = self.csrf = ""
        self.ident, self.webcrypto, self.skuska, self.meno = secrets.token_hex(16), False, "", "domov.local"

    @property
    def verejny(self):
        from cryptography.hazmat.primitives import serialization as s
        return app.b64url(self.kluc.public_key().public_bytes(s.Encoding.DER, s.PublicFormat.SubjectPublicKeyInfo))

    def podpis(self, ucel, vyzva, dom=None, odtlacok=None):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        text = app.na_podpis(ucel, dom or self.svet.jadro._domacnost.cislo, odtlacok or self.svet.jadro.odtlacok, vyzva)
        podpis = self.kluc.sign(text, ec.ECDSA(hashes.SHA256()))
        if self.webcrypto:                              # prehliadač podpisuje v tvare r||s
            from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
            podpis = b"".join(x.to_bytes(32, "big") for x in decode_dss_signature(podpis))
        return app.b64url(podpis)

    def spojenie(self):
        s = socket.create_connection(("127.0.0.1", self.svet.port), timeout=20)
        return self.svet.ctx.wrap_socket(s, server_hostname=self.meno)

    def _hlavicky(self):
        obal = {"User-Agent": f"Mozilla/5.0 sk.redimo.domov{self.skuska}/{self.verzia}"} if self.verzia else {}
        return {"Host": self.meno, **obal, **({"Cookie": self.susienka} if self.susienka else {})}

    def volaj(self, metoda, cesta, polia=None, **hlavicky):
        c = http.client.HTTPSConnection(self.meno)
        c.sock = self.spojenie()
        telo = None if polia is None else urlencode(polia).encode()
        try:
            c.request(metoda, cesta, telo, {**self._hlavicky(), **hlavicky})
            o = c.getresponse()
            data = o.read()
            return SimpleNamespace(kod=o.status, hlavicky=o.headers, telo=data,
                                   json=json.loads(data) if o.headers.get("Content-Type") == "application/json" else None)
        finally:
            c.close()

    def pridaj(self, kod, nazov="Telefón"):
        o = self.volaj("POST", "/zariadenie/nove", {"kod": kod, "kluc": self.verejny, "podpis": self.podpis("nove", kod),
                                                    "nazov": nazov})
        self.id = (o.json or {}).get("id", "")
        return o

    def prihlas(self):
        o = self.volaj("POST", "/zariadenie/vyzva", {"id": self.id})
        if o.kod != 200:
            return o
        vyzva = o.json["vyzva"]
        o = self.volaj("POST", "/zariadenie/prihlas", {"id": self.id, "vyzva": vyzva,
                                                       "podpis": self.podpis("prihlasenie", vyzva)})
        if o.kod == 200:
            self.susienka = o.hlavicky["Set-Cookie"].partition(";")[0]
            self.csrf = self.get("/relacia.json").json["csrf"]
        return o

    def get(self, cesta):
        return self.volaj("GET", cesta)

    def post(self, cesta, **polia):
        return self.volaj("POST", cesta, {"csrf": self.csrf, **polia})

    def hlas(self, cislo, **polia):
        """Obal povie, čo na ňom beží. Vráti číslo vydania, ktoré si smie nainštalovať."""
        self.verzia = cislo
        o = self.post("/app/zariadenie", **{"id": self.ident, "cislo": cislo, "samy": "1", "android": "14", "percent": "80",
                                            "nabija": "1", "teplota": "31", "vysledok": "", **polia})
        assert o.kod == 200 and set(o.json) == {"ok", "obal"} and o.json["ok"], o.telo
        return o.json["obal"]

    def stiahni(self, cesta="/app/obal"):
        """Aktualizátor v obale: bez prihlásenia, predstaví sa len hlavičkou."""
        susienka, self.susienka = self.susienka, ""
        try:
            return self.volaj("GET", cesta, **{"X-Obal": self.ident})
        finally:
            self.susienka = susienka

    def izba(self, nazov, dom=None):
        """(popis, stav) miestnosti."""
        d = dom or self.dom()
        return next((i, d["stavy"][i["id"]]) for i in d["izby"] if i["nazov"] == nazov)

    def dom(self):
        o = self.get("/app/dom.json")
        assert o.kod == 200, o.telo
        return o.json

    def prvok(self, nazov, dom=None):
        """(id, popis, stav) prvku podľa jeho mena, None, keď ho človek nevidí."""
        d = dom or self.dom()
        return next(((i, p, d["stavy"][i]) for i, p in d["prvky"].items() if p["nazov"] == nazov), None)

    def povel(self, nazov, akcia, hodnota=""):
        return self.post("/dom/povel", prvok=self.prvok(nazov)[0], akcia=akcia, hodnota=hodnota).json

    @contextmanager
    def prud(self):
        """Otvorená obrazovka: funkcia, ktorá vráti ďalšiu udalosť (meno, údaje), pri zadanom mene počká na ňu."""
        with self.spojenie() as s:
            hlavicky = (f"{k}: {v}" for k, v in self._hlavicky().items())
            s.sendall("".join(f"{r}\r\n" for r in ("GET /app/prud HTTP/1.1", *hlavicky, "")).encode())
            f = s.makefile("rb")
            stav = f.readline()
            while f.readline().strip():
                pass

            def dalsia(meno=None):
                while True:
                    udalost, data = f.readline().decode(), f.readline().decode()
                    assert udalost.startswith("event: ") and data.startswith("data: "), (udalost, data)
                    f.readline()
                    if meno in (None, udalost[7:].strip()):
                        return udalost[7:].strip(), json.loads(data[6:])
            dalsia.stav = stav
            yield dalsia


class Svet:
    """Dom so správkyňou Janou, dospelým Petrom, dieťaťom Emou (jej izba) a hosťom Hugom (obývačka, do zajtra)."""

    def __init__(self, priecinok):
        self.mozog = Mozog(db=kanal.Ulozisko(Databaza()))
        self.mozog.zaloz()
        clen = {"od": None, "do": None, "prava": {}}
        self.zmen("uprav", osoba=self.osoba("ema"), uloha="dieta", miestnosti=["detska"], **clen)
        self.zmen("pridaj", profil="hugo", meno="Hugo", ucet=None, uloha="host", miestnosti=["obyvacka"],
                  **{**clen, "do": cas(dni=1)})
        p = vzor()
        profil = uprav(p, asistentka=uprav(p.asistentka, meno="Iris"), moduly=MappingProxyType({**p.moduly, "kamery": True}),
                       citlive=MappingProxyType({**p.citlive, "zamky": True}),
                       roly=MappingProxyType({**p.roly, "kamery.zoznam": (KAMERA,), "svetla.obyvacka": SVETLO,
                                              "pocasie.domov": POCASIE, "kalendar.rodina": KALENDAR}))
        self.ha, self.priecinok = FalosnyHa(), priecinok
        for eid, stav, a in ((SVETLO, "off", {"supported_color_modes": ["brightness"]}),
                             (IZBA_EMY, "on", {"supported_color_modes": ["onoff"]}),
                             ("light.vzor_zahrada", "off", {}), ("switch.vzor_nehlasova", "off", {}),
                             (ROLETA, "open", {"supported_features": 15, "current_position": 100}),
                             (TERMOSTAT, "heat", {"temperature": 21, "current_temperature": 20.5, "min_temp": 5, "max_temp": 30,
                                                  "target_temp_step": 0.5, "hvac_action": "heating"}),
                             (SNIMAC, "19.4", {"device_class": "temperature"}),
                             (RADIO, "playing", {"volume_level": 0.3, "supported_features": 0x7FFFF, "media_title": "Pieseň"}),
                             (ZAMOK, "locked", {}), (KAMERA, "idle", {}), ("scene.vzor_film", "unknown", {}),
                             (ODCHOD, "off", {}), (TICHO, "off", {}), ("input_datetime." + BUDIK.format("cas"), "06:30:00", {}),
                             ("input_select." + BUDIK.format("opakovanie"), "raz", {}),
                             ("input_datetime." + BUDIK.format("najblizsie"), "2026-01-03 06:30:00", {}),
                             ("input_number.redimo_domov_budik_hlasitost", "40", {}),
                             (OKNO, "off", {"device_class": "window"}), (MOBIL_JANY, "home", {}), (MOBIL_PETRA, "not_home", {}),
                             (NAKUP, "1", {}), (KALENDAR, "off", {}),
                             (POCASIE, "cloudy", {"temperature": -1.26, "apparent_temperature": -5}),
                             ("sun.sun", "below_horizon", {"next_rising": "2026-01-02T06:43:10+00:00",
                                                           "next_setting": "2026-01-02T15:04:20+00:00"})):
            self.ha.stav(eid, stav, **a)
        self.ha.udaje = {
            NAKUP: {"items": [{"uid": "u0", "summary": "chlieb", "status": "needs_action"},
                              {"uid": "u1", "summary": "syr", "status": "completed"}]},
            POCASIE: {"forecast": [{"datetime": "2026-01-01T23:00:00+00:00", "condition": "snowy", "temperature": 1.04,
                                    "templow": -4, "precipitation_probability": 70},
                                   {"datetime": "2026-01-02T23:00:00+00:00", "condition": "sunny", "temperature": 3}]},
            KALENDAR: {"events": [{"start": "2026-01-02T17:00:00+01:00", "end": "2026-01-02T18:00:00+01:00", "summary": "Plávanie"},
                                  {"start": "2026-01-03", "end": "2026-01-04", "summary": "Výlet"},
                                  {"start": "2026-01-04T10:00:00+01:00", "end": "2026-01-04T11:00:00+01:00", "summary": "Neskôr"}]}}
        self.tajne = h32("autorita").hex().encode(), h32("server").hex().encode()
        (priecinok / "cert").mkdir()
        (priecinok / "stav").mkdir()
        self.certifikat(DOMA)
        dom = kd.Dom(profil, h32("id"), kd.nacitaj_meniny(app.MENINY.read_text(encoding="utf-8")))
        kluc = cert.kluc(self.tajne[1], "server")
        self.jadro = app.Jadro(dom, app.Sklad(lambda: self.mozog.db), cert.odtlacok(kluc.public_key()),
                               app.Subory(priecinok / "aplikacia"), app.Obal(priecinok / "obal", priecinok / "stav"), teraz)
        self.jadro.ha = spoj.Spojenie(dom, self.ha.pripoj, "skusobny", self.jadro.oznam_zmenu, pauza=0.02)
        self.server = app.Server(("127.0.0.1", 0), self.jadro, app.Tls(priecinok / "cert" / cert.RETAZ, priecinok / "kluc.pem"),
                                 priecinok / "cert" / cert.AUTORITA)
        self.port = self.server.server_address[1]
        self.ctx = ssl.create_default_context(cafile=priecinok / "cert" / cert.AUTORITA)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.jadro.obnov()
        self.jadro.ha.start()
        cakaj(lambda: dom.spojene and dom.zariadenia and dom.predpoved and dom.udalosti and dom.nakup)

    def profil(self, **zmeny):
        """Iný profil, ako po reštarte služby."""
        self.jadro.dom.profil = uprav(self.jadro.dom.profil, **zmeny)
        self.jadro.oznam_zmenu()

    def certifikat(self, adresa, kedy=None):
        from cryptography.hazmat.primitives import serialization as s
        novy = cert.obnov(self.priecinok / "cert", *self.tajne, adresa, kedy or datetime.now(timezone.utc),
                          cert.vlastne_meno(app.cislo_domu(self.mozog.db)))
        (self.priecinok / "kluc.pem").write_bytes(cert.kluc(self.tajne[1], "server").private_bytes(
            s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
        return novy

    def koniec(self):
        self.jadro.ha.skonci()
        self.server.shutdown()
        self.server.server_close()

    def osoba(self, profil):
        return self.mozog.clen(profil)

    def zmen(self, druh, **polia):
        """Zmena členov, ktorú Jana potvrdila vo svojom telefóne."""
        jana = self.osoba("jana")
        self.mozog.k.potvrd(self.mozog.k.navrhni(jana, druh, polia)["id"], jana, "telefon-jana")

    def pozvanka(self, kto):
        """Kód z QR, ktoré správca ukázal na obrazovke domáceho počítača. `kto` None je spoločný tablet."""
        videl, ludia = [], ["Ema", "Hugo", "Jana", "Peter", None]
        ludia = [m for m in ludia if m is None or self.mozog.k.j.domacnost().stav.uloha(self.osoba(m.lower()), cas())]
        povodny, app._qr = app._qr, lambda text: f"QR {text} "
        try:
            assert app.pozvi(self.jadro, DOMA, videl.append, lambda _: str(ludia.index(kto) + 1)) == 0
        finally:
            app._qr = povodny
        udaje = parse_qs(urlsplit(re.search(r"QR (\S+)", "\n".join(videl))[1]).query)
        assert udaje["dom"] == [self.jadro._domacnost.cislo] and udaje["odtlacok"] == [self.jadro.odtlacok]
        assert udaje["meno"] == [self.jadro.meno] and udaje["ip"] == [DOMA]
        return udaje["kod"][0]

    def telefon(self, kto, verzia=0):
        t = Telefon(self, verzia)
        assert t.pridaj(self.pozvanka(kto), f"Telefón {kto}").kod == 200
        assert t.prihlas().kod == 200
        return t


@pytest.fixture
def svet(tmp_path, monkeypatch):
    monkeypatch.setattr(tss, "SCHEMA", SCHEMY)
    monkeypatch.setitem(ph.HODINY, "teraz", ph.HODINY["teraz"])
    s = Svet(tmp_path)
    yield s
    s.koniec()


def posun(monkeypatch, **o):
    monkeypatch.setitem(ph.HODINY, "teraz", (teraz() + timedelta(**o)).isoformat())


# --- zmluva -------------------------------------------------------------------------------------------------------------

TYPY = {"string": (str,), "boolean": (bool,), "array": (list,), "object": (dict,), "integer": (int,), "number": (int, float),
        "null": (type(None),)}
DRUHY = {"svetlo", "spotrebic", "zvuk", "kurenie", "televizor", "akcia", "rezim", "roleta", "zamok"}
NAD_ZMLUVU = {"/autorita.crt"}


def polia(popis):
    """Mená polí z prvého zápisu {a, b: [c, d], …} v texte zmluvy."""
    text, hlbka, casti = popis[popis.index("{") + 1:], 0, [""]
    for znak in text:
        if znak == "}" and hlbka == 0:
            break
        hlbka += (znak in "[{") - (znak in "]}")
        casti = [*casti, ""] if znak == "," and hlbka == 0 else [*casti[:-1], casti[-1] + znak]
    return {c.partition(":")[0].strip() for c in casti} - {""}


def schema(meno):
    return ZMLUVA["components"]["schemas"][meno]


def opis(cesta, metoda, kod="200"):
    o = ZMLUVA["paths"][cesta][metoda]["responses"][kod]
    return ZMLUVA["components"]["responses"][o["$ref"].rpartition("/")[2]] if "$ref" in o else o


def nesedi(x, co, kde):
    """Kde sa odpoveď líši od zmluvy: iný typ, chýbajúce povinné pole alebo pole, ktoré v nej nie je."""
    if "$ref" in co:
        co = schema(co["$ref"].rpartition("/")[2])
    if "oneOf" in co:
        return [] if x is None else nesedi(x, co["oneOf"][0], kde)
    typy = [co["type"]] if isinstance(co.get("type"), str) else co.get("type")
    if typy and not any(type(x) in TYPY[t] for t in typy) or x not in co.get("enum", [x]):
        return [f"{kde}: {type(x).__name__} namiesto {typy or co['enum']}"]
    if isinstance(x, list):
        return [c for v in x for c in nesedi(v, co.get("items", {}), kde + "[]")]
    if not isinstance(x, dict) or co.get("additionalProperties") is True:
        return []
    ma, ine = co.get("properties", {}), co.get("additionalProperties")
    chyby = [f"{kde}: chýba {k}" for k in co.get("required", ()) if k not in x]
    for k, v in x.items():
        chyby += (nesedi(v, ma[k], f"{kde}.{k}") if k in ma else nesedi(v, ine, kde + ".*") if ine else
                  [f"{kde}.{k} nie je v zmluve"])
    return chyby


def over(x, co, kde):
    """`co` je meno schémy, alebo (cesta, metóda, kód) odpovede, ktorá schému má."""
    popis = {"$ref": "/" + co} if isinstance(co, str) else opis(*co)["content"]["application/json"]["schema"]
    assert nesedi(x, popis, kde) == []


def over_dom(d, kto):
    """Celá odpoveď dom.json podľa schémy a id, ktoré v nej na seba ukazujú."""
    over(d, "Dom", kto)
    izby = {i["id"]: i for i in d["izby"]}
    assert d["v"] == 1 and set(d["stavy"]) == {*d["prvky"], *izby} and {*d["akcie"], *d["rezimy"]} <= set(d["prvky"])
    for p in d["prvky"].values():
        assert p["druh"] in DRUHY and (p["izba"] is None or p["izba"] in izby)
    for id, izba in izby.items():
        assert set(d["stavy"][id]) <= {"teplota", "popis", "svieti", "kedy"} and set(izba["prvky"]) <= set(d["prvky"])
        assert "" not in izba.values()                      # čo dom nemá, to vynechá


def test_kazda_trasa_je_v_zmluve_a_kazda_zo_zmluvy_na_serveri():
    zo_zmluvy = {(m.upper(), c) for c, metody in ZMLUVA["paths"].items() for m in metody}
    assert {t for t in app.TRASY if t[1] not in NAD_ZMLUVU} == zo_zmluvy
    assert not any(c.startswith("/app/") for c in NAD_ZMLUVU)


def test_kazda_odpoved_zodpoveda_zmluve_pre_kazdeho(svet):
    svet.ha.stav("binary_sensor.vzor_voda", "on")
    svet.ha.stav("sensor.redimo_domov_dohlad", "x", poplachy={
        "binary_sensor.vzor_voda": {"druh": "voda", "od": 1, "kde": "v kúpeľni"}})
    jana = svet.telefon("Jana")
    cakaj(lambda: jana.dom()["stena"]["pozor"])
    svet.ha.stav(OKNO, "on")
    cakaj(lambda: jana.dom()["stena"]["otvorene"])
    popis_prudu = ZMLUVA["paths"]["/app/prud"]["get"]["description"]
    for meno, kto in (("Jana", jana), *((m, svet.telefon(m)) for m in ("Ema", "Hugo", None))):
        over_dom(kto.dom(), meno)
        over(kto.get("/relacia.json").json, "Relacia", meno)
        b = kto.get("/app/budik").json
        over(b, ("/app/budik", "get"), meno)
        for stav, kod in ((b["budik_stav"], "200"), ("iny", "409")):
            o = kto.post("/app/budik", akcia="ulozit", verzia=b["verzia"], budik_stav=stav)
            assert o.kod == int(kod)
            over(o.json, ("/app/budik", "post", kod), meno)
        over(kto.get("/app/kamery").json, ("/app/kamery", "get"), meno)
        with kto.prud() as dalsia:
            zmena = dalsia("zmena")[1]
        assert set(zmena) == polia(popis_prudu)
        for s in zmena["stavy"].values():
            over(s, "Stav", meno)
        over(zmena["stena"], "Stena", meno)
    assert jana.dom()["stena"]["pozor"][0]["text"] == "Voda na zemi v kúpeľni."
    id = jana.prvok("Obývačka Strop")[0]
    o = jana.post("/dom/povel", prvok=id, akcia="zapni")
    assert (o.kod, set(o.json)) == (200, polia(opis("/dom/povel", "post")["description"])) and len(o.json["stavy"]) == 2
    for s in o.json["stavy"].values():
        over(s, "Stav", "povel")
    for cesta, posli in (("/app/nakup", {"akcia": "pridaj", "text": "mlieko"}), ("/app/rozhovor", {"otazka": "Koľko je hodín?"}),
                         ("/app/upozornenia", {"akcia": "stav"}), ("/app/zamkni", {}), ("/app/dotyk", {})):
        o = jana.post(cesta, **posli)
        assert (o.kod, set(o.json)) == (200, polia(opis(cesta, "post")["description"])), cesta
    o = jana.post("/app/pin", osoba="x", pin="0")
    assert o.kod == 401 and set(o.json) == polia(opis("/app/pin", "post", "401")["description"])
    assert set(jana.get("/app/rozhovor").json) == polia(opis("/app/rozhovor", "get")["description"])
    for cesta in ("/app/", "/app/instalacia", "/tablet"):
        o = jana.get(cesta)
        assert o.kod == 200 and o.hlavicky["Content-Type"].startswith("text/html") and "vzor" not in o.telo.decode().lower()


# --- kto čo vidí a smie ----------------------------------------------------------------------------------------------------


def nazvy(d):
    return {p["nazov"] for p in d["prvky"].values()}


def test_kazdy_vidi_len_svoje(svet):
    jana, ema, hugo, tablet = (svet.telefon(k) for k in ("Jana", "Ema", "Hugo", None))
    d = jana.dom()
    assert [i["nazov"] for i in d["izby"]] == ["Obývačka", "Kuchyňa", "Spálňa", "Detská izba", "Kúpeľňa", "Ostatné"]
    assert d["asistentka"] == "Iris"
    assert {"Obývačka Strop", "Záhrada", "Vchodové dvere", "Film", "Odchádzame",
            "Tichý režim"} <= nazvy(d)
    assert "Čerpadlo" not in nazvy(d)                                       # hlas ho neovláda, preto ani aplikácia
    assert jana.prvok("Obývačka Strop", d)[1]["kratko"] == "Strop" and jana.prvok("Svetlá pri posteli", d)[1]["mnozne"]
    assert d["relacia"]["spravca"] and d["kamery"] and d["rozhovor"] and d["budik"] and d["spolocny"] == {"tablet": False}
    e = ema.dom()
    assert [i["nazov"] for i in e["izby"]] == ["Detská izba"] and nazvy(e) == {"Svetlá pri posteli"}
    assert e["akcie"] == e["rezimy"] == [] and ema.prvok("Svetlá pri posteli", e)[1]["smie"]
    assert not (e["kamery"] or e["rozhovor"] or e["budik"] or e["relacia"]["spravca"])
    h = hugo.dom()
    assert [i["nazov"] for i in h["izby"]] == ["Obývačka"] and nazvy(h) == {"Obývačka Strop", "Termostat", "Reproduktor"}
    assert not any(p["smie"] for p in h["prvky"].values())                  # hosť sa pozerá, neovláda nič
    t = tablet.dom()
    assert t["relacia"]["uloha"] is None and t["spolocny"]["tablet"] and not (t["kamery"] or t["rozhovor"] or t["budik"])
    assert "Vchodové dvere" not in nazvy(t) and tablet.prvok("Obývačka Strop", t)[1]["smie"]
    assert not tablet.prvok("Termostat", t)[1]["smie"] and not tablet.prvok("Tichý režim", t)[1]["smie"]
    assert "alarm" not in h["stena"] and h["stena"]["den"] == "piatok 2. januára" and h["stena"]["meniny"] == "Alexandra a Karina"
    text = "".join(json.dumps(x, ensure_ascii=False) for x in (d, e, h, t))
    assert not re.search(r"vzor_|redimo_domov_|\blight\.|\block\.", text)     # meno entity z domu neodíde


def test_poplach_vidi_len_kto_vidi_tu_izbu(svet):
    svet.ha.stav("binary_sensor.vzor_dym", "on")
    svet.ha.stav("sensor.redimo_domov_dohlad", "x", poplachy={
        "binary_sensor.vzor_dym": {"druh": "dym", "od": 1, "kde": "v detskej izbe"}})
    ema, hugo, tablet = (svet.telefon(k) for k in ("Ema", "Hugo", None))
    pozor = cakaj(lambda: ema.dom()["stena"]["pozor"])
    assert (pozor[0]["text"], pozor[0]["kriticke"]) == ("Dym v detskej izbe.", True)
    assert tablet.dom()["stena"]["pozor"] == pozor and hugo.dom()["stena"]["pozor"] == []
    svet.ha.stav("binary_sensor.vzor_dym", "off")
    cakaj(lambda: not ema.dom()["stena"]["pozor"])


def test_nikto_neurobi_viac_nez_smie(svet):
    jana, ema, hugo, tablet = (svet.telefon(k) for k in ("Jana", "Ema", "Hugo", None))
    d = jana.dom()
    zamok, svetlo, termostat = (jana.prvok(n, d)[0] for n in ("Vchodové dvere", "Obývačka Strop", "Termostat"))
    for kto, prvok, akcia in ((ema, svetlo, "zapni"), (ema, zamok, "vypni"), (hugo, svetlo, "zapni"), (tablet, zamok, "vypni"),
                              (tablet, termostat, "teplota")):
        o = kto.post("/dom/povel", prvok=prvok, akcia=akcia, hodnota="22").json
        assert not o["ok"] and o["sprava"] and o["potvrdenie"] is None
    for kto in (ema, hugo, tablet):
        assert not kto.post("/app/rozhovor", otazka="Odomkni dvere.").json["ok"]
        assert kto.get("/app/kamery").json == {"ok": True, "kamery": []} and kto.get("/app/budik").json["riadky"] == []
        stav = kto.get("/app/budik").json["budik_stav"]
        assert not kto.post("/app/budik", akcia="ulozit", cas="5:00", budik_stav=stav).json["ok"]
    assert svet.ha.povely == [] and svet.ha.otazky == []                       # do domu nič z toho neodišlo
    assert tablet.povel("Obývačka Strop", "zapni")["ok"] and svet.ha.povely == [(None, SVETLO, "zapni", None)]


def test_povely_sa_prelozia_a_hodnoty_drzia_v_medziach(svet):
    jana, o = svet.telefon("Jana"), svet.osoba("jana")
    for nazov, akcia, hodnota, cakam in (
            ("Obývačka Strop", "jas", "40", (SVETLO, "jas", 40)), ("Obývačka Strop", "jas", "0", (SVETLO, "vypni", None)),
            ("Termostat", "teplota", "21,5", (TERMOSTAT, "teplota", 21.5)),
            ("Reproduktor", "hlasnejsie", "", (RADIO, "hudba_hlasitost", 35)),
            ("Reproduktor", "vypni", "", (RADIO, "hudba_vypni", None)),
            ("Film", "spusti", "", ("scene.vzor_film", "spusti", None)), ("Odchádzame", "spusti", "", (ODCHOD, "spusti", None)),
            ("Tichý režim", "zapni", "", (TICHO, "zapni", None))):
        assert jana.povel(nazov, akcia, hodnota)["ok"], nazov
        assert svet.ha.povely[-1] == (o, *cakam)
    n = len(svet.ha.povely)
    for nazov, akcia, hodnota in (("Termostat", "teplota", "35"), ("Termostat", "teplota", "nan"),
                                  ("Obývačka Strop", "jas", "101"),
                                  ("Svetlá pri posteli", "jas", "40"), ("Film", "zapni", ""),
                                  ("Obývačka Strop", "odomkni", ""), ("Termostat", "zapni", "")):
        assert not jana.povel(nazov, akcia, hodnota)["ok"], (nazov, akcia)
    assert not jana.post("/dom/povel", prvok="hocico", akcia="zapni").json["ok"] and len(svet.ha.povely) == n


def test_povel_ktory_zariadenie_nesplnilo(svet):
    jana = svet.telefon("Jana")
    svet.ha.odpoved = lambda m: {"ok": False, "veta": "Obývačka Strop nereaguje."}
    o = jana.povel("Obývačka Strop", "zapni")
    assert (o["ok"], o["sprava"]) == (False, "Obývačka Strop nereaguje.")
    assert o["stavy"][jana.prvok("Obývačka Strop")[0]]["zapnuty"] is False       # skutočný stav, nie želaný


def test_budik_sa_nastavi_podla_mena_pola(svet):
    jana, opakovanie = svet.telefon("Jana"), "input_select." + BUDIK.format("opakovanie")
    b = jana.get("/app/budik").json
    assert b["veta"] == "Spálňa: raz, zazvoní 3. 1. o 6:30." and b["smie"]
    assert b["hlasitost"] == {"teraz": "40 %", "tichsie": True, "hlasnejsie": True}
    id = b["riadky"][0]["id"]
    assert b["riadky"] == [{"id": id, "nazov": "Spálňa", "pole": f"cas_{id}", "cas": "06:30", "zapnuty": True, "mozno": True}]
    assert jana.post("/app/budik", akcia="hlasnejsie", budik_stav=b["budik_stav"]).json["ok"]
    assert svet.ha.povely[-1][1:] == ("", "budik_hlasitost", 45)
    svet.ha.stav(opakovanie, "pracovné dni")
    b = cakaj(lambda: (x := jana.get("/app/budik").json)["budik_stav"] != b["budik_stav"] and x)
    for zly in ({}, {f"cas_{id}": "25:00"}, {"cas": "7:05"}):
        assert not jana.post("/app/budik", akcia="ulozit", budik_stav=b["budik_stav"], **zly).json["ok"]
    assert jana.post("/app/budik", akcia="ulozit", budik_stav=b["budik_stav"], **{f"cas_{id}": "7:05"}).json["ok"]
    ktory = {"budik": "r_vzor_reproduktor_spalna"}
    assert svet.ha.povely[1][1:] == ("spalna", "budik_nastav", {"cas": "07:05", "opakovanie": "pracovné dni", **ktory})
    assert jana.post("/app/budik", akcia=f"{id}_vypni", budik_stav=b["budik_stav"]).json["ok"]
    assert svet.ha.povely[2][1:] == ("spalna", "budik_zrus", ktory)
    svet.ha.stav(opakovanie, "vypnutý")
    cakaj(lambda: jana.get("/app/budik").json["budik_stav"] != b["budik_stav"])
    o = jana.post("/app/budik", akcia=f"{id}_vypni", budik_stav=b["budik_stav"])      # medzitým ho zmenil niekto iný
    assert o.kod == 409 and o.json["riadky"][0]["zapnuty"] is False and len(svet.ha.povely) == 3
    svet.ha.stav(opakovanie, "unavailable")
    svet.ha.stav("input_number.redimo_domov_budik_hlasitost", "100")
    b = cakaj(lambda: (x := jana.get("/app/budik").json)["hlasitost"]["teraz"] == "100 %" and x)
    assert (b["riadky"][0]["cas"], b["riadky"][0]["zapnuty"], b["riadky"][0]["mozno"]) == (None, None, False)
    assert b["veta"] == "Spálňa: budík teraz neodpovedá." and b["hlasitost"]["hlasnejsie"] is False
    assert "kraji" in jana.post("/app/budik", akcia="hlasnejsie", budik_stav=b["budik_stav"]).json["sprava"]
    assert len(svet.ha.povely) == 3


def test_z_dvoch_budikov_sa_zmeni_len_ten_ktory_clovek_zmenil(svet):
    """Aplikácia pri uložení pošle časy všetkých riadkov. Vypnutý budík sa tým nesmie zapnúť."""
    svet.profil(roly=MappingProxyType({**svet.jadro.dom.profil.roly, "budik.reproduktor": (
        "media_player.vzor_reproduktor_spalna", RADIO)}))
    svet.ha.stav("input_datetime.redimo_domov_budik_cas_obyvacka", "09:00:00")
    svet.ha.stav("input_select.redimo_domov_budik_opakovanie_obyvacka", "vypnutý")
    jana = svet.telefon("Jana")
    b = cakaj(lambda: len((x := jana.get("/app/budik").json)["riadky"]) == 2 and x)
    nove = {r["pole"]: "6:45" if r["nazov"] == "Spálňa" else r["cas"] for r in b["riadky"]}
    assert jana.post("/app/budik", akcia="ulozit", budik_stav=b["budik_stav"], **nove).json["ok"]
    assert [m[1:] for m in svet.ha.povely] == [
        ("spalna", "budik_nastav", {"cas": "06:45", "opakovanie": "raz", "budik": "r_vzor_reproduktor_spalna"})]
    svet.ha.stav("input_datetime.redimo_domov_budik_cas_obyvacka", "unavailable")
    b = cakaj(lambda: (x := jana.get("/app/budik").json)["riadky"][1]["cas"] is None and x)
    nove = {r["pole"]: "6:50" if r["nazov"] == "Spálňa" else "" for r in b["riadky"]}
    assert jana.post("/app/budik", akcia="ulozit", budik_stav=b["budik_stav"], **nove).json["ok"]      # mlčiaci ostatné nezdrží
    assert svet.ha.povely[-1][3]["cas"] == "06:50" and len(svet.ha.povely) == 2


def test_v_jednej_izbe_ma_budik_viac_ludi_a_povel_ide_presne_jednemu(svet):
    """Riadok ďalšieho budíka sa ukáže, až keď je obsadený ten pred ním. Meno je pri budíku, ktorý niekomu patrí."""
    jana, mena = svet.telefon("Jana"), lambda: [r["nazov"] for r in jana.get("/app/budik").json["riadky"]]
    for ktory in ("_druhy", "_treti"):
        svet.ha.stav("input_datetime." + BUDIK.format("cas") + ktory, "07:30:00")
        svet.ha.stav("input_datetime." + BUDIK.format("najblizsie") + ktory, "2026-01-03 07:30:00")
        svet.ha.stav("input_select." + BUDIK.format("opakovanie") + ktory, "vypnutý")
    cakaj(lambda: mena() == ["Spálňa", "Spálňa, druhý"])
    svet.ha.stav("input_text." + BUDIK.format("pre") + "_druhy", "Peter")
    svet.ha.stav("input_select." + BUDIK.format("opakovanie") + "_druhy", "každý deň")
    cakaj(lambda: mena() == ["Spálňa", "Spálňa, Peter", "Spálňa, tretí"])
    b = jana.get("/app/budik").json
    assert b["veta"].endswith("Spálňa, Peter: každý deň, zazvoní 3. 1. o 7:30.") and len(svet.jadro.dom.zvonenia()) == 2
    druhy, treti = (r["id"] for r in b["riadky"][1:])
    assert jana.post("/app/budik", akcia=f"{druhy}_vypni", budik_stav=b["budik_stav"]).json["ok"]
    nove = {r["pole"]: "8:15" if r["id"] == treti else r["cas"] for r in b["riadky"]}
    assert jana.post("/app/budik", akcia="ulozit", budik_stav=b["budik_stav"], **nove).json["ok"]
    assert [m[1:] for m in svet.ha.povely] == [
        ("spalna", "budik_zrus", {"budik": "r_vzor_reproduktor_spalna_druhy"}),
        ("spalna", "budik_nastav", {"cas": "08:15", "opakovanie": "raz", "budik": "r_vzor_reproduktor_spalna_treti"})]
    svet.ha.stav("input_select." + BUDIK.format("opakovanie") + "_druhy", "vypnutý")
    cakaj(lambda: mena() == ["Spálňa", "Spálňa, druhý"])
    b = jana.get("/app/budik").json                                     # tretí riadok je na otvorenej obrazovke ešte vidno
    assert jana.post("/app/budik", akcia=f"{treti}_zapni", budik_stav=b["budik_stav"]).json["ok"]
    assert svet.ha.povely[-1][3]["budik"] == "r_vzor_reproduktor_spalna_treti" and svet.ha.povely[-1][3]["cas"] == "07:30"


# --- čo dom má a čo nemá -----------------------------------------------------------------------------------------------------


def test_co_dom_nema_to_v_odpovedi_nie_je(svet):
    jana = svet.telefon("Jana")
    d = jana.dom()
    assert not {"hudba", "televizor", "upozornenia", "obal"} & set(d)
    assert jana.izba("Kuchyňa", d)[1] == {} and "zhasnut" not in jana.izba("Kuchyňa", d)[0]       # ani teplomer, ani svetlo
    assert jana.izba("Detská izba", d)[1] == {"teplota": 19.4, "popis": "svieti jedno svetlo", "svieti": 1}
    assert jana.prvok("Svetlá pri posteli", d)[2] == {"dostupny": True, "zapnuty": True}          # stmievať sa nedá
    svet.ha.stav(SNIMAC, "unavailable")
    svet.ha.stav(IZBA_EMY, "unavailable")
    cakaj(lambda: jana.izba("Detská izba")[1] == {"teplota": None})         # teplomer má, teraz nevie; o svetle nič netvrdí
    svet.ha.stav(TERMOSTAT, "heat", temperature=21, min_temp=5, max_temp=30)
    cakaj(lambda: "teplota" not in jana.prvok("Termostat")[2])              # hlavica, ktorá teplotu vôbec nemeria
    assert "teplota" not in jana.izba("Obývačka")[1]


def test_roleta_a_zamok_maju_vlastny_druh(svet):
    jana, o = svet.telefon("Jana"), svet.osoba("jana")
    _, popis, stav = jana.prvok("Roleta")
    assert popis["druh"] == "roleta" and stav == {"dostupny": True, "zapnuty": True, "hodnota": 100}
    svet.ha.odpoved = lambda m: {"ok": True, "veta": "Hotovo."}
    for akcia, hodnota, cakam in (("zapni", "", ("otvor", None)), ("vypni", "", ("zatvor", None)), ("zastav", "", ("zastav", None)),
                                  ("poloha", "40", ("poloha", 40))):
        assert jana.povel("Roleta", akcia, hodnota)["ok"] and svet.ha.povely[-1] == (o, ROLETA, *cakam)
    svet.ha.stav(ROLETA, "closing", supported_features=3)
    cakaj(lambda: jana.prvok("Roleta")[2] == {"dostupny": True, "zapnuty": False, "popis": "zatvára sa"})      # polohu nemá
    for nazov, akcia, hodnota in (("Roleta", "poloha", "40"), ("Roleta", "jas", "40"), ("Vchodové dvere", "zastav", ""),
                                  ("Vchodové dvere", "poloha", "1")):
        assert not jana.povel(nazov, akcia, hodnota)["ok"]
    assert len(svet.ha.povely) == 4
    ziadost = "Posielam žiadosť do telefónu, potvrďte ju do minúty."
    svet.ha.odpoved = lambda m: {"ok": True, "veta": ziadost if m["akcia"] == "odomkni" else "Vchodové dvere: zamknuté."}
    id, popis, stav = jana.prvok("Vchodové dvere")
    assert (popis["druh"], popis["potvrdit"], stav) == ("zamok", True, {"dostupny": True, "zapnuty": True})
    v = jana.povel("Vchodové dvere", "vypni")
    assert (v["ok"], v["sprava"], v["potvrdenie"], v["stavy"][id]["zapnuty"]) == (True, ziadost, None, True)   # ešte zamknuté
    assert svet.ha.povely[-1] == (o, ZAMOK, "odomkni", None)
    assert jana.povel("Vchodové dvere", "zapni")["ok"] and svet.ha.povely[-1] == (o, ZAMOK, "zamkni", None)
    svet.ha.stav(ZAMOK, "jammed")
    cakaj(lambda: jana.prvok("Vchodové dvere")[2] == {"dostupny": True, "popis": "zaseknuté"})


def test_zhasnut_miestnost_a_byt(svet):
    jana, ema, hugo, tablet = (svet.telefon(k) for k in ("Jana", "Ema", "Hugo", None))
    svet.profil(roly=MappingProxyType({**svet.jadro.dom.profil.roly, "svetla.nezhasinat": "light.vzor_zahrada"}))
    svet.ha.stav(SVETLO, "on", supported_color_modes=["brightness"], brightness=255)
    svet.ha.stav("light.vzor_zahrada", "on")
    d = cakaj(lambda: (x := jana.dom()) and jana.prvok("Záhrada", x)[2]["zapnuty"] and x)
    byt, ostatne = d["zhasnut"], jana.izba("Ostatné", d)[0]["zhasnut"]
    assert tablet.dom()["zhasnut"] == byt and not {byt, ostatne} & set(d["prvky"])
    assert "zhasnut" not in ema.dom() and ema.izba("Detská izba")[0]["zhasnut"] == jana.izba("Detská izba", d)[0]["zhasnut"]
    assert "zhasnut" not in hugo.dom() and "zhasnut" not in hugo.izba("Obývačka")[0]              # hosť sa len pozerá
    assert not ema.post("/dom/povel", prvok=byt, akcia="vypni").json["ok"]
    assert not jana.post("/dom/povel", prvok=byt, akcia="zapni").json["ok"] and svet.ha.povely == []

    def odpoved(m):
        if m["entita"] == SVETLO:
            return {"ok": False, "veta": "Nereaguje."}
        svet.ha.stav(m["entita"], "off")
        return {"ok": True, "veta": "Hotovo."}
    svet.ha.odpoved = odpoved
    v = tablet.post("/dom/povel", prvok=byt, akcia="vypni").json
    assert (v["ok"], v["sprava"], v["potvrdenie"]) == (False, "Nezhaslo: Obývačka Strop.", None)
    assert sorted(svet.ha.povely) == [(None, IZBA_EMY, "vypni", None), (None, SVETLO, "vypni", None)]      # záhrada svieti stále
    assert set(v["stavy"]) == {x for n in ("Obývačka Strop", "Svetlá pri posteli") for x in (
        jana.prvok(n, d)[0], jana.prvok(n, d)[1]["izba"])}
    assert jana.post("/dom/povel", prvok=ostatne, akcia="vypni").json["sprava"] == "Hotovo."
    assert svet.ha.povely[-1] == (svet.osoba("jana"), "light.vzor_zahrada", "vypni", None)
    svet.ha.stav(SVETLO, "unavailable")
    cakaj(lambda: not jana.prvok("Záhrada")[2]["zapnuty"] and not jana.prvok("Obývačka Strop")[2]["dostupny"])
    assert jana.post("/dom/povel", prvok=byt, akcia="vypni").json["sprava"] == "Neodpovedá: Obývačka Strop."
    assert jana.post("/dom/povel", prvok=ostatne, akcia="vypni").json["sprava"] == "Nič nesvieti." and len(svet.ha.povely) == 3


def test_stena_hovori_co_dom_naozaj_vie(svet):
    jana = svet.telefon("Jana")
    d = jana.dom()
    s, obyvacka = d["stena"], jana.izba("Obývačka", d)[0]["id"]
    assert s["kurenie"] == {"stav": "kúri", "veta": "Kúri sa v obývačke.", "izby": {obyvacka: "akurát"}}
    assert s["slnko"] == {"vychod": "2026-01-02T07:43:10+01:00", "zapad": "2026-01-02T16:04:20+01:00"}
    assert s["pocasie"] == {"text": "Oblačno", "ikona": "oblak", "teplota": -1.3, "pocitova": -5.0,
                            "dnes": {"text": "Sneženie", "ikona": "sneh", "min": -4.0, "max": 1.0, "zrazky": 70.0},
                            "zajtra": {"text": "Slnečno", "ikona": "slnko", "max": 3.0}}
    assert s["otvorene"] == []
    svet.ha.stav(OKNO, "on")
    okno = cakaj(lambda: jana.dom()["stena"]["otvorene"])
    assert [(o["nazov"], o["druh"], datetime.fromisoformat(o["od"])) for o in okno] == [("Okno", "okno", teraz())]
    svet.ha.stav("sensor.redimo_domov_kurenie", "x", okna={"obyvacka": 1.0, "spalna": None})
    svet.ha.stav(TERMOSTAT, "heat", temperature=22, current_temperature=20.5, hvac_action="idle")
    svet.ha.stav(POCASIE, "unavailable")
    s = cakaj(lambda: (x := jana.dom()["stena"])["pocasie"] == {"teplota": None} and x)
    assert s["kurenie"] == {"stav": "nekúri", "veta": "Nekúri sa.", "pauza": "Pre otvorené okno sa nekúri v obývačke.",
                            "izby": {obyvacka: "chladno"}}
    svet.ha.stav(TERMOSTAT, "unavailable")
    cakaj(lambda: jana.dom()["stena"]["kurenie"] == {"stav": "porucha", "veta": "Termostat neodpovedá v obývačke.", "izby": {}})
    svet.ha.vypadni()
    s = cakaj(lambda: not (x := jana.dom()["stena"])["dom_ide"] and x)
    assert s["kurenie"] is None and "otvorene" not in s and "plan" not in s and s["slnko"] == {"vychod": None, "zapad": None}
    svet.ha.stavy[OKNO]["last_changed"] = (teraz() + timedelta(minutes=1)).isoformat()       # Home Assistant sa reštartoval
    svet.ha.udaje.pop(KALENDAR)                         # kalendár sa po výpadku prečítať nedá
    svet.ha.udaje[POCASIE] = {"forecast": []}
    svet.ha.zije = True
    s = cakaj(lambda: (x := jana.dom()["stena"])["dom_ide"] and x["otvorene"] and not svet.jadro.dom.udalosti and x)
    assert s["otvorene"][0]["od"] is None               # odkedy je otvorené, to dom už nevie
    assert "plan" not in jana.dom()["stena"]
    bez = kd.Dom(uprav(svet.jadro.dom.profil, roly=MappingProxyType({})), h32("id"), [])
    bez.spojene = True                                  # dom, ktorý nič z toho nemá
    miestny = teraz().astimezone(ZoneInfo("Europe/Bratislava"))
    assert not {"kurenie", "pocasie", "slnko", "plan", "otvorene"} & set(bez.pohlad(kd.TABLET, miestny).stena)


def test_nakup_vidi_a_meni_kto_ovlada_cely_dom_aj_tablet(svet):
    jana, ema, hugo, tablet = (svet.telefon(k) for k in ("Jana", "Ema", "Hugo", None))

    def na_zozname(kto=jana):
        return [v["text"] for v in kto.dom()["stena"]["nakup"]]
    assert na_zozname() == na_zozname(tablet) == ["chlieb"]                    # kúpený syr už nie
    for kto in (ema, hugo):
        assert "nakup" not in kto.dom()["stena"] and not kto.post("/app/nakup", akcia="pridaj", text="mlieko").json["ok"]
    assert tablet.post("/app/nakup", akcia="pridaj", text=" mlieko,  maslo ").json == {"ok": True, "sprava": "Hotovo."}
    assert svet.ha.povely == [(None, NAKUP, "nakup_pridaj", "mlieko, maslo")]
    cakaj(lambda: na_zozname() == ["chlieb", "mlieko, maslo"])
    id = jana.dom()["stena"]["nakup"][0]["id"]
    assert jana.post("/app/nakup", akcia="kupene", id=id).json["ok"] and svet.ha.povely[-1][1:] == (NAKUP, "nakup_kupene", "u0")
    cakaj(lambda: na_zozname() == ["mlieko, maslo"])
    assert jana.post("/app/nakup", akcia="spat", id=id).json["ok"]             # omyl sa dá vrátiť, aj keď vec na stene nie je
    cakaj(lambda: na_zozname() == ["chlieb", "mlieko, maslo"])
    for polia_, veta in (({"akcia": "pridaj", "text": " "}, "čo treba kúpiť"), ({"akcia": "zmaz", "id": id}, "nepozná"),
                         ({"akcia": "kupene", "id": "u0"}, "už na zozname nevidím")):
        o = jana.post("/app/nakup", **polia_).json
        assert not o["ok"] and veta in o["sprava"]
    svet.ha.udaje.pop(NAKUP)
    svet.ha.stav(NAKUP, "unavailable")
    cakaj(lambda: jana.dom()["stena"]["nakup"] is None)                        # prázdny zoznam sa netvrdí
    svet.profil(moduly=MappingProxyType({**svet.jadro.dom.profil.moduly, "nakup": False}))
    assert "nakup" not in jana.dom()["stena"]
    assert jana.post("/app/nakup", akcia="pridaj", text="mlieko").json == {"ok": False, "sprava": kd.BEZ_NAKUPU}


def test_kto_je_doma_vidi_tablet_len_ked_to_spravca_dovoli(svet):
    jana, hugo, tablet = (svet.telefon(k) for k in ("Jana", "Hugo", None))
    doma = [{"meno": "Jana", "doma": True}, {"meno": "Peter", "doma": False}]
    plan = [{"od": "2026-01-02T17:00:00+01:00", "do": "2026-01-02T18:00:00+01:00", "nazov": "Plávanie"},
            {"od": "2026-01-03T00:00:00+01:00", "do": "2026-01-04T00:00:00+01:00", "nazov": "Výlet", "cely": True}]
    s = jana.dom()["stena"]
    assert (s["doma"], s["plan"]) == (doma, plan)
    for kto in (hugo, tablet):
        assert not {"doma", "plan"} & set(kto.dom()["stena"])
    assert tablet.dom()["spolocny"]["ludia_skryti"] is True
    svet.profil(suhlasy=MappingProxyType({"tablet_ludia": True}))
    d = tablet.dom()
    assert (d["stena"]["doma"], d["stena"]["plan"], d["spolocny"]["ludia_skryti"]) == (doma, plan, False)
    assert not {"doma", "plan"} & set(hugo.dom()["stena"]) and not d["rozhovor"]
    svet.ha.stav(MOBIL_PETRA, "unavailable")            # telefón sa stratil zo siete, neznamená to, že je Peter preč
    cakaj(lambda: jana.dom()["stena"]["doma"][1] == {"meno": "Peter", "doma": None})


def test_rozhovor_patri_jednej_obrazovke(svet):
    jana, druhy = svet.telefon("Jana"), svet.telefon("Jana")
    assert jana.post("/app/rozhovor", otazka="Koľko je hodín?").json == {"ok": True, "odpoved": "Odpoveď na: Koľko je hodín?"}
    jana.post("/app/rozhovor", otazka="A vonku?")
    assert jana.get("/app/rozhovor").json["rozhovor"][1] == ["A vonku?", "Odpoveď na: A vonku?"]
    assert druhy.get("/app/rozhovor").json["rozhovor"] == []
    jana.post("/app/rozhovor", otazka="Nová téma.", nove="1")
    assert [k for _, _, k in svet.ha.otazky] == [None, "k1", None] and len(jana.get("/app/rozhovor").json["rozhovor"]) == 1


# --- výpadok a návrat --------------------------------------------------------------------------------------------------------


def test_vypadok_home_assistanta_a_navrat(svet):
    jana = svet.telefon("Jana")
    svet.ha.stav(SVETLO, "on", supported_color_modes=["brightness"], brightness=255)
    cakaj(lambda: jana.prvok("Obývačka Strop")[2] == {"dostupny": True, "zapnuty": True, "hodnota": 100})
    with jana.prud() as dalsia:
        dalsia("zmena")
        svet.ha.vypadni()
        while dalsia("zmena")[1]["stena"].get("dom_ide", True):
            pass
        d = jana.dom()
        assert not d["stena"]["dom_ide"] and d["stena"]["pripaja"] and not any(s.get("dostupny") for s in d["stavy"].values())
        assert jana.prvok("Obývačka Strop", d)[2] == {"dostupny": False, "zapnuty": False, "hodnota": None}
        assert jana.prvok("Vchodové dvere", d)[2] == {"dostupny": False, "popis": "neodpovedá"}      # nie „zamknuté“
        o = jana.povel("Obývačka Strop", "zapni")
        assert not o["ok"] and "neozýva" in o["sprava"] and svet.ha.povely == []
        assert jana.get("/app/kamery").kod == 503
        svet.ha.zije = True
        svet.ha.stav(SVETLO, "on", supported_color_modes=["brightness"], brightness=128)
        while not dalsia("zmena")[1]["stena"].get("dom_ide"):
            pass
    stav = jana.prvok("Obývačka Strop")[2]
    assert stav == {"dostupny": True, "zapnuty": True, "hodnota": 50}
    assert jana.povel("Obývačka Strop", "vypni")["ok"]


def test_spojenie_ktore_mlci_sa_nahradi_novym(svet, monkeypatch):
    """Home Assistant, ktorému vypadla sieť, spojenie nezavrie. Pozná sa podľa toho, že neodpovie ani na otázku, či žije."""
    monkeypatch.setattr(spoj, "TIK", 0.2)
    svet.ha.stav(SVETLO, "on")                          # čítacie vlákno prejde na kratšie čakanie
    time.sleep(1)
    assert len(svet.ha.spojenia) == 1 and svet.jadro.dom.spojene
    svet.ha.mlci = True
    cakaj(lambda: len(svet.ha.spojenia) > 1)
    svet.ha.mlci = False
    cakaj(lambda: svet.jadro.dom.spojene)
    assert svet.telefon("Jana").povel("Obývačka Strop", "vypni")["ok"]


def test_home_assistant_ktory_este_nabieha_spojenie_neukonci(svet):
    """Po štarte počítača už odpovedá, ale našu časť ešte nemá. Server aplikácie sa pripája ďalej, kým ju nedostane."""
    svet.ha.nabieha, pred = True, len(svet.ha.spojenia)
    svet.ha.spojenia[-1].close()
    cakaj(lambda: len(svet.ha.spojenia) > pred + 2)
    assert not svet.jadro.dom.spojene
    svet.ha.nabieha = False
    cakaj(lambda: svet.jadro.dom.spojene)
    assert svet.telefon("Jana").povel("Obývačka Strop", "vypni")["ok"]


def test_skutocny_websocket(svet):
    """To isté spojenie cez knižnicu, ktorú používa stroj mozog."""
    server = pytest.importorskip("websockets.sync.server")

    def most(ws):
        z = svet.ha.pripoj()

        def von():
            try:
                while True:
                    ws.send(z.recv(30))
            except Exception:
                ws.close()
        threading.Thread(target=von, daemon=True).start()
        for text in ws:
            z.send(text)
    with server.serve(most, "127.0.0.1", 0) as s:
        threading.Thread(target=s.serve_forever, daemon=True).start()
        dom, adresa = kd.Dom(svet.jadro.dom.profil, h32("id"), []), f"127.0.0.1:{s.socket.getsockname()[1]}"
        spojenie = spoj.Spojenie(dom, lambda: spoj.webova_zasuvka(adresa), "skusobny", lambda: None, pauza=0.05)
        spojenie.start()
        for _ in range(2):
            cakaj(lambda: dom.spojene and dom.zariadenia)
            assert spojenie.zavolaj("redimo_domov/aplikacia_povel", osoba=None, entita=SVETLO, akcia="zapni")["ok"]
            cakaj(lambda: dom.stavy[SVETLO]["state"] == "on")
            svet.ha.spojenia[-1].close()                # Home Assistant sa reštartuje
            cakaj(lambda: not dom.spojene)
        cakaj(lambda: dom.spojene)
        spojenie.skonci()


def test_mrtvy_snimac_ma_stary_cas(svet, monkeypatch):
    jana = svet.telefon("Jana")
    izba = next(i["id"] for i in jana.dom()["izby"] if i["nazov"] == "Detská izba")
    namerane = int(teraz().timestamp() * 1000)
    assert jana.dom()["stavy"][izba] == {"teplota": 19.4, "popis": "svieti jedno svetlo", "svieti": 1}
    posun(monkeypatch, hours=2, minutes=59)
    svet.ha.vypadni()                                   # po reštarte vráti Home Assistant starú hodnotu s dnešným časom
    svet.ha.stav(SNIMAC, "19.4")
    svet.ha.zije = True
    cakaj(lambda: svet.jadro.dom.spojene)
    assert "kedy" not in jana.dom()["stavy"][izba]
    posun(monkeypatch, minutes=2)
    assert jana.dom()["stavy"][izba]["kedy"] == namerane
    svet.ha.stav(SNIMAC, "19.4")                        # ozval sa, aj keď s tou istou hodnotou
    cakaj(lambda: "kedy" not in jana.dom()["stavy"][izba])


# --- pridanie, prihlásenie a odhlásenie -------------------------------------------------------------------------------


def test_pozvanka_plati_raz_a_stvrt_hodiny(svet, monkeypatch):
    kod = svet.pozvanka("Peter")
    prvy, druhy = Telefon(svet), Telefon(svet)
    podvrh = {"kod": kod, "kluc": prvy.verejny, "podpis": druhy.podpis("nove", kod)}         # cudzí kľúč pozvánku ani neminie
    assert druhy.volaj("POST", "/zariadenie/nove", podvrh).kod == 401
    assert prvy.pridaj(kod).json["meno"] == "Peter" and prvy.prihlas().kod == 200
    o = druhy.pridaj(kod)
    assert o.kod == 401 and "platí raz" in o.json["sprava"]
    stara = svet.pozvanka("Peter")
    posun(monkeypatch, minutes=15)
    assert druhy.pridaj(stara).kod == 401 and druhy.pridaj("vymysleny").kod == 401
    ulozene = [r for t in ("pozvanky", "zariadenia") for r in svet.mozog.db.riadky(f"SELECT * FROM aplikacia_{t}")]
    assert kod not in json.dumps(ulozene) and [r["osoba"] for r in ulozene if "nazov" in r] == [svet.osoba("peter")]
    cakaj(lambda: svet.ha.spravy)                       # o novom zariadení vie správca aj ten, komu patrí
    assert svet.ha.spravy[0]["osoby"] == ["jana", "peter"] and svet.ha.spravy[0]["sukromne"] is True


def test_prihlasenie_neprejde_s_cudzim_podpisom(svet):
    t, cudzi = svet.telefon("Jana"), Telefon(svet)
    vyzva = t.volaj("POST", "/zariadenie/vyzva", {"id": t.id}).json["vyzva"]

    def skus(podpis, v=vyzva):
        return t.volaj("POST", "/zariadenie/prihlas", {"id": t.id, "vyzva": v, "podpis": podpis}).kod
    assert skus(cudzi.podpis("prihlasenie", vyzva)) == 401
    assert skus(t.podpis("prihlasenie", vyzva)) == 401                            # výzva platí raz, aj keď prvý pokus neprešiel
    for zmena in ({"odtlacok": "iny-server"}, {"dom": "d_" + "a" * 20}):
        nova = t.volaj("POST", "/zariadenie/vyzva", {"id": t.id}).json["vyzva"]
        assert skus(t.podpis("prihlasenie", nova, **zmena), nova) == 401         # podpis vylákaný pre iný server
    assert t.volaj("POST", "/zariadenie/vyzva", {"id": "neznam"}).kod == 401      # cudzí výzvu ani nedostane
    nova = t.volaj("POST", "/zariadenie/vyzva", {"id": t.id}).json["vyzva"]
    assert skus(t.podpis("nove", nova), nova) == 401 and skus(t.podpis("prihlasenie", "vymyslena"), "vymyslena") == 401
    assert Telefon(svet).get("/app/dom.json").kod == 401


def test_podpis_z_prehliadaca_ma_iny_tvar(svet):
    """WebCrypto podpisuje v tvare r||s, Android Keystore v DER. Server prijme oba a pokazený ani v jednom."""
    t = Telefon(svet)
    t.webcrypto = True
    assert len(app.base64.urlsafe_b64decode(t.podpis("nove", "x") + "==")) == 64
    assert t.pridaj(svet.pozvanka("Jana")).kod == 200 and t.prihlas().kod == 200 and t.dom()["v"] == 1
    text = b"iny text"
    for zly in (t.podpis("nove", "x"), app.b64url(b"\0" * 64), app.b64url(b"\xff" * 64), "", "a", "*"):
        assert not app.over_podpis(t.verejny, zly, text)


def smerovanie(priecinok, adresa):
    """/proc/net stroja s jednou kartou: domáca sieť /24 a cez jej smerovač všetko ostatné."""
    siet = ipaddress.ip_network(f"{adresa}/24", strict=False)

    def hexa(a):
        return "%08X" % int.from_bytes(ipaddress.ip_address(a).packed, sys.byteorder)
    nic = "0.0.0.0"
    riadky = [("lan0", hexa(nic), hexa(siet[1]), "0003", 0, 0, 100, hexa(nic)),
              ("lan0", hexa(siet[0]), hexa(nic), "0001", 0, 0, 100, hexa(siet.netmask))]
    (priecinok / "route").write_text("Iface Destination Gateway Flags RefCnt Use Metric Mask\n" + "".join(
        "\t".join(map(str, r)) + "\n" for r in riadky), encoding="ascii")
    (priecinok / "fib_trie").write_text("Main:\n" + "".join(
        f"     |-- {a}\n        /32 {co}\n" for a, co in (
            ("127.0.0.1", "host LOCAL"), (siet[0], "link UNICAST"), (adresa, "host LOCAL"), (siet[-1], "link BROADCAST"))),
        encoding="ascii")


def test_adresu_do_certifikatu_zisti_aj_program_bez_siete(tmp_path, monkeypatch, capsys):
    """Program s kľúčom autority má v systemd sieť zakázanú. Adresu stroja preto číta zo smerovania, nie cez soket."""
    monkeypatch.setattr(cert, "PROC_NET", tmp_path)

    def zakazane(*_, **__):
        raise PermissionError
    monkeypatch.setattr(socket, "socket", zakazane)
    smerovanie(tmp_path, DOMA)
    sused = str(ipaddress.ip_address(DOMA) + 1)
    assert [cert.moja_adresa(ha) for ha in (sused, "192.0.2.10", "ha.example")] == [DOMA] * 3
    (tmp_path / "route").write_text("Iface Destination Gateway Flags RefCnt Use Metric Mask\n", encoding="ascii")
    with pytest.raises(OSError, match="nemá cestu"):    # kábel je odpojený
        cert.moja_adresa(sused)
    monkeypatch.setenv("KARDEA_DOMACNOST", str(RA / "domacnost-vzor"))
    assert cert.main(["obnov"]) == 1 and "nepodarilo obnoviť (OSError)" in capsys.readouterr().err


def test_podvrhnuty_certifikat_telefon_nepripoji(svet, tmp_path):
    """Iný server v sieti sa môže volať domov.local, kľúč nášho domu však nemá."""
    (tmp_path / "cudzi").mkdir()
    tajne = h32("cudzia autorita").hex().encode(), h32("cudzi server").hex().encode()
    cert.obnov(tmp_path / "cudzi", *tajne, DOMA, datetime.now(timezone.utc))
    from cryptography.hazmat.primitives import serialization as s
    (tmp_path / "cudzi.pem").write_bytes(cert.kluc(tajne[1], "server").private_bytes(
        s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
    dobry, svet.server.tls = svet.server.tls, app.Tls(tmp_path / "cudzi" / cert.RETAZ, tmp_path / "cudzi.pem")
    t = Telefon(svet)
    with pytest.raises(ssl.SSLCertVerificationError):
        t.get("/app/")
    svet.server.tls = dobry
    with t.spojenie() as spojenie:                      # telefón pozná odtlačok z QR, ten sedí s kľúčom servera
        from cryptography import x509
        der = spojenie.getpeercert(binary_form=True)
    assert cert.odtlacok(x509.load_der_x509_certificate(der).public_key()) == svet.jadro.odtlacok


def test_certifikat_sa_obnovi_s_tym_istym_klucom(svet):
    from cryptography import x509
    retaz = svet.priecinok / "cert" / cert.RETAZ
    pred, autorita = x509.load_pem_x509_certificate(retaz.read_bytes()), (svet.priecinok / "cert" / cert.AUTORITA).read_bytes()
    dnes = datetime.now(timezone.utc)
    assert not svet.certifikat(DOMA) and not svet.certifikat(DOMA, dnes + timedelta(days=360))
    assert svet.certifikat(INDE)                        # router dal stroju inú adresu
    assert svet.certifikat(INDE, dnes + timedelta(days=367))
    assert (svet.priecinok / "cert" / cert.AUTORITA).read_bytes() == autorita
    po = x509.load_pem_x509_certificate(retaz.read_bytes())
    assert po.public_key() == pred.public_key() and po.serial_number != pred.serial_number
    assert timedelta(days=360) < cert.koniec(po) - dnes - timedelta(days=367) <= timedelta(days=397)
    svet.certifikat(DOMA)
    assert Telefon(svet).get("/app/").kod == 200        # nový certifikát služba podá bez reštartu
    with pytest.raises(ValueError):
        svet.certifikat(ZVONKA)
    assert Telefon(svet).get("/autorita.crt").telo == autorita


def test_odhlasene_zariadenie_s_otvorenym_prudom(svet):
    t, ostatni = svet.telefon("Peter"), svet.telefon("Jana")
    videl = []
    assert app.zariadenia(svet.jadro, videl.append) == 0 and any(v.startswith(f"{t.id}  Peter: Telefón Peter") for v in videl)
    with t.prud() as dalsia:
        dalsia("zmena")
        assert app.odhlas(svet.jadro, t.id, videl.append) == 0
        svet.jadro.obnov()                              # služba to robí každú sekundu
        assert dalsia("koniec") == ("koniec", {})
    assert t.get("/app/dom.json").kod == 401 and t.prihlas().kod == 401
    assert t.pridaj(svet.pozvanka("Peter")).kod == 401  # stratený telefón sa s tým istým kľúčom nevráti ani s novou pozvánkou
    assert app.odhlas(svet.jadro, t.id, videl.append) == 1 and ostatni.get("/app/dom.json").kod == 200


def test_zariadenie_sa_odhlasi_samo(svet):
    """Platí to isté, ako keď ho odhlási správca: na všetkých obrazovkách, natrvalo a len preň."""
    t, ostatni = svet.telefon("Peter"), svet.telefon("Peter")
    vydaj(svet, 4)
    assert t.hlas(3) == 4 and t.stiahni().kod == 200
    prva, stare_csrf = t.susienka, t.csrf
    assert t.prihlas().kod == 200                       # to isté zariadenie s druhou obrazovkou
    nikto = Telefon(svet)
    o = nikto.volaj("POST", "/zariadenie/odhlas", {"csrf": t.csrf})
    assert o.kod == 401 and o.json == nikto.volaj("POST", "/dom/povel", {}).json
    for zle in ({}, {"csrf": stare_csrf}):
        o = t.volaj("POST", "/zariadenie/odhlas", zle)
        assert (o.kod, o.hlavicky["X-Portal-Chyba"]) == (403, "csrf") and t.get("/app/dom.json").kod == 200
    vyzva = t.volaj("POST", "/zariadenie/vyzva", {"id": t.id}).json["vyzva"]
    with t.prud() as dalsia:
        dalsia("zmena")
        o = t.post("/zariadenie/odhlas")
        assert (o.kod, o.json) == (200, {"ok": True}) and set(o.json) == polia(opis("/zariadenie/odhlas", "post")["description"])
        assert "Max-Age=0" in o.hlavicky["Set-Cookie"] and dalsia("koniec") == ("koniec", {})
    assert t.get("/app/dom.json").kod == t.post("/zariadenie/odhlas").kod == 401
    t.susienka = prva
    assert t.get("/app/dom.json").kod == 401 and t.stiahni().kod == 404
    podpis = {"id": t.id, "vyzva": vyzva, "podpis": t.podpis("prihlasenie", vyzva)}
    assert t.volaj("POST", "/zariadenie/prihlas", podpis).kod == 401 and t.prihlas().kod == 401
    assert app.odhlas(svet.jadro, t.id, [].append) == 1 and ostatni.get("/app/dom.json").kod == 200
    assert t.pridaj(svet.pozvanka("Peter")).kod == 401  # s tým istým kľúčom sa nevráti


def test_odhlasenie_ktore_sa_nezapisalo_sa_za_hotove_nevydava(svet, monkeypatch):
    t, povodny = svet.telefon("Jana"), svet.jadro.sklad

    def zmen(*_):
        raise RuntimeError("databáza sa reštartuje")
    monkeypatch.setattr(svet.jadro, "sklad", lambda praca: povodny(
        lambda db: praca(SimpleNamespace(riadky=db.riadky, jeden=db.jeden, zmen=zmen, conn=db.conn))))
    assert t.post("/zariadenie/odhlas").kod == 503
    monkeypatch.setattr(svet.jadro, "sklad", povodny)
    assert t.get("/app/dom.json").kod == 200            # prihlásenie platí ďalej, človek to skúsi znova
    assert t.post("/zariadenie/odhlas").kod == 200 and t.get("/app/dom.json").kod == 401


def test_koniec_clenstva_konci_aj_aplikaciu(svet, monkeypatch):
    peter, hugo = svet.telefon("Peter"), svet.telefon("Hugo")
    with peter.prud() as dalsia:
        dalsia("zmena")
        svet.zmen("uprav", osoba=svet.osoba("peter"), uloha="dospely", miestnosti=["kuchyna"], od=None, do=None, prava={})
        svet.jadro.obnov()
        dalsia("popis")                                 # zmenili sa práva, obrazovka si vypýta nový popis
        assert [i["nazov"] for i in peter.dom()["izby"]] == ["Kuchyňa"]
        svet.zmen("odober", osoba=svet.osoba("peter"))
        svet.jadro.obnov()
        dalsia("koniec")
    assert peter.get("/app/dom.json").kod == 401 and hugo.get("/app/dom.json").kod == 200
    posun(monkeypatch, days=2)
    assert hugo.get("/app/dom.json").kod == 401 and hugo.prihlas().kod == 401


# --- sieť a zneužitie -------------------------------------------------------------------------------------------------


def test_zmena_treba_csrf_a_spravnu_adresu(svet):
    jana = svet.telefon("Jana")
    id = jana.prvok("Obývačka Strop")[0]
    o = jana.volaj("POST", "/dom/povel", {"csrf": "zly", "prvok": id, "akcia": "zapni"})
    assert (o.kod, o.hlavicky["X-Portal-Chyba"]) == (403, "csrf") and svet.ha.povely == []
    assert jana.volaj("GET", "/app/dom.json", Host="cudzia.example").kod == 421
    assert jana.volaj("GET", "/app/dom.json", Host=f"127.0.0.1:{svet.port}").kod == 200
    assert jana.volaj("POST", "/dom/povel", {"csrf": jana.csrf, "x": "y" * 20000}).kod == 413
    for cesta in ("/app/../../../etc/hostname", "/app/obal/redimo-domov.apk", "/app/kluc.pem", "/etc/hostname", "/app/dom.json/"):
        assert jana.get(cesta).kod == 404, cesta
    assert "HttpOnly" in jana.prihlas().hlavicky["Set-Cookie"]
    assert jana.get("/app/dom.json").hlavicky["Cache-Control"] == "no-store"
    assert [svet.server.verify_request(None, (a, 1)) for a in (DOMA, ZVONKA)] == [True, False]


def test_subory_aplikacie_z_vydania(svet):
    p = svet.priecinok / "aplikacia"
    (p / "obrazky").mkdir(parents=True)
    (p / "s" / "2026-01").mkdir(parents=True)
    (p / "s" / "stare").mkdir()                         # prázdny priečinok po predošlom vydaní
    for meno, obsah in {"index.html": "<!doctype html><p>Aplikácia", "app.js": "1", "s/2026-01/app.js": "1", "obrazky/dom.svg": "<svg/>",
                        "README.md": "popis", "tajne.txt": "x"}.items():
        (p / meno).write_text(obsah, encoding="utf-8")
    jana = svet.telefon("Jana")
    assert jana.dom()["verzia"] == "" and jana.get("/app/app.js").kod == 404
    svet.jadro.subory = app.Subory(p)
    nikto = Telefon(svet)                               # obal aplikácie je bez údajov domácnosti, prihlásiť sa ešte netreba
    o = nikto.get("/app/")
    assert o.telo.decode() == "<!doctype html><p>Aplikácia" and "default-src 'self'" in o.hlavicky["Content-Security-Policy"]
    assert nikto.get("/app/app.js").hlavicky["Content-Type"].startswith("text/javascript")
    assert nikto.get("/app/obrazky/dom.svg").telo == b"<svg/>"
    assert nikto.get("/app/README.md").kod == nikto.get("/app/tajne.txt").kod == nikto.volaj("POST", "/app/app.js", {}).kod == 404
    assert nikto.get("/app/s/2026-01/app.js").telo == b"1" and jana.dom()["verzia"] == "2026-01"        # meno priečinka v s/
    (p / "s" / "stare" / "app.js").write_text("0", encoding="utf-8")
    assert app.Subory(p).verzia == ""                   # z dvoch sa vybrať nedá


def test_obal_ide_von_presne_ako_prisiel_aj_so_znackou(svet):
    """Podľa značky obrazovky vedia, že sa majú prihlásiť kľúčom. Bez nej by hľadali prihlasovaciu stránku, ktorá tu nie je."""
    obal = '<!doctype html>\r\n<html lang="sk" data-prihlasenie="kluc"><title>Dom</title>\r\n'.encode()
    (svet.priecinok / "aplikacia").mkdir()
    (svet.priecinok / "aplikacia" / "index.html").write_bytes(obal)
    svet.jadro.subory = app.Subory(svet.priecinok / "aplikacia")
    assert svet.telefon("Jana").get("/app/").telo == Telefon(svet).get("/app/").telo == obal


def test_bez_zalozenej_domacnosti_je_aplikacia_vypnuta(svet):
    jana = svet.telefon("Jana")
    svet.mozog.db.zmen("DELETE FROM skupina_nastavenie WHERE meno='dom'")
    svet.jadro.obnov()
    assert jana.get("/app/dom.json").kod == 503 and jana.get("/app/dom.json").json == {"vypnuta": True}
    videl = []
    assert app.pozvi(svet.jadro, DOMA, videl.append) == 1 and "domov-clenovia zaloz" in videl[0]


def test_stav_pre_kontrolu_kroku_je_bez_mien_a_po_zmene_profilu_sa_sluzba_spusti_znova(svet, monkeypatch, capsys):
    svet.telefon("Jana")
    monkeypatch.setattr(app, "STAV", svet.priecinok / "stav")
    monkeypatch.setattr(app.os, "_exit", lambda kod: sys.exit(kod))
    with pytest.raises(SystemExit):
        svet.jadro.strazca(lambda: True, lambda: True)
    text = (svet.priecinok / "stav" / "stav.json").read_text(encoding="utf-8")
    stav = json.loads(text)
    assert stav.pop("tep") and stav == {"ha": True, "dovod": None, "zalozena": True, "meno": svet.jadro.meno,
                                        "meno_obsadene": True, "zariadeni": 1, "subory": False, "databaza": True}
    assert "Jana" not in text and "spúšťam sa znova" in capsys.readouterr().err


def test_sluzba_sa_spusti_ako_zo_systemd_a_povie_ze_databaza_mlci(tmp_path, monkeypatch, capsys):
    """Celý štart: tajomstvá zo súborov, certifikát od druhého programu, kľúč len v pamäti stroja. Databáza ešte nebeží."""
    for p in ("poverenia", "cert", "stav", "profil"):
        (tmp_path / p).mkdir()
    for p in (RA / "domacnost-vzor").glob("*.json"):
        (tmp_path / "profil" / p.name).write_bytes(p.read_bytes())
    for meno in ("autorita", "kluc"):
        (tmp_path / "poverenia" / meno).write_text(h32(meno).hex(), encoding="ascii")
    (tmp_path / "poverenia" / "ha_token").write_text("skusobny", encoding="ascii")
    with socket.create_server(("127.0.0.1", 0)) as volny:
        port = volny.getsockname()[1]
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path / "poverenia"))
    monkeypatch.setenv("KARDEA_DOMACNOST", str(tmp_path / "profil"))
    monkeypatch.setattr(cert, "PRIECINOK", tmp_path / "cert")
    monkeypatch.setattr(cert, "PROC_NET", tmp_path)
    smerovanie(tmp_path, DOMA)
    monkeypatch.setattr(app, "SOKET", str(tmp_path / "nikde"))
    assert app.sluzba() == 1                            # bez certifikátu sa nespustí, systemd to o chvíľu skúsi znova
    assert cert.main(["obnov"]) == 0 and cert.main(["obnov"]) == 0 and cert.main([]) == 2
    bezi, spustene, ohlasene = [], app.Server, []

    def nejde(adresa):
        raise ConnectionRefusedError
    for meno, hodnota in {"KLUC_V_PAMATI": tmp_path / "kluc.pem", "STAV": tmp_path / "stav", "PORT": port, "ZAPIS_STAVU": 0,
                          "webova_zasuvka": nejde,
                          "Server": lambda *a: bezi.append(spustene(*a)) or bezi[0]}.items():
        monkeypatch.setattr(app, meno, hodnota)
    monkeypatch.setattr(mdns, "Ohlasovac", lambda adresa, mena: ohlasene.append(mena) or SimpleNamespace(
        start=lambda: None, obsadene=False))
    koniec = threading.Event()
    monkeypatch.setattr(app.os, "_exit", lambda kod: (koniec.set(), sys.exit(kod)))
    monkeypatch.setenv("INVOCATION_ID", "a" * 32)
    vlakno = threading.Thread(target=app.sluzba, daemon=True)
    vlakno.start()
    try:
        cakaj(lambda: bezi and (tmp_path / "stav" / "stav.json").exists())
        svet = SimpleNamespace(port=port, ctx=ssl.create_default_context(cafile=tmp_path / "cert" / cert.AUTORITA))
        t = Telefon(svet)
        verzia = next((RA / "jadro/aplikacia/s").iterdir()).name        # obrazovky z tohto vydania
        assert f"/s/{verzia}/" in t.get("/app/").telo.decode() and t.get(f"/app/s/{verzia}/app.js").kod == 200
        import kardea_domacnost
        assert (tmp_path / kardea_domacnost.doklad_mena("a" * 32, bezi[0].jadro.dom.profil.asistentka.meno)).is_file()
        assert t.get("/app/dom.json").kod == 503
        assert t.volaj("GET", "/app/", Host="domov-abcd.local").kod == 503      # či je to naše meno, sa bez databázy nevie
        assert ohlasene[0]() == ("domov.local",)
        stav = json.loads((tmp_path / "stav" / "stav.json").read_text(encoding="utf-8"))
        assert not (stav["ha"] or stav["databaza"] or stav["zalozena"]) and stav["dovod"]
        (tmp_path / "profil" / "roly.json").write_text("{}", encoding="utf-8")
        assert koniec.wait(5)                           # po zmene profilu ju systemd spustí znova už s ním
    finally:
        bezi[0].jadro.ha.skonci()
        bezi[0].shutdown()
        bezi[0].server_close()
        vlakno.join(5)
        threading.stack_size(0)
    assert capsys.readouterr().err.count("databáza neodpovedá") == 1      # raz, nie každú sekundu


def test_stovka_spojeni_naraz(svet, monkeypatch):
    """Sto otvorených obrazoviek trinástich zariadení. Povel medzi nimi neuviazne a zmenu dostane každá."""
    monkeypatch.setattr(app, "OZVENA", 1)               # zatvorenú obrazovku server spozná pri ďalšej správe
    obrazovky = [svet.telefon("Jana") for _ in range(13)]
    otvorene, hotove, chyby = threading.Barrier(101), [], []

    def obrazovka(t):
        try:
            with t.prud() as dalsia:
                dalsia("zmena")
                otvorene.wait(40)
                while not any(s.get("zapnuty") and s.get("hodnota") == 100 for s in dalsia("zmena")[1]["stavy"].values()):
                    pass
                hotove.append(1)
        except Exception as e:
            chyby.append(repr(e))
    vlakna = [threading.Thread(target=obrazovka, args=(obrazovky[i % 13],), daemon=True) for i in range(100)]
    for v in vlakna:
        v.start()
    otvorene.wait(40)
    zaciatok = time.monotonic()
    svet.ha.stav(SVETLO, "on", supported_color_modes=["brightness"], brightness=255)
    assert obrazovky[0].povel("Záhrada", "zapni")["ok"]
    for v in vlakna:
        v.join(30)
    assert (len(hotove), chyby) == (100, []) and time.monotonic() - zaciatok < 20
    cakaj(lambda: svet.jadro.prudov == 0)


def test_jedno_zariadenie_nezaberie_vsetky_spojenia(svet, monkeypatch):
    monkeypatch.setattr(app, "PRUDOV_ZARIADENIA", 1)
    t = svet.telefon("Jana")
    with t.prud() as prvy:
        prvy("zmena")
        assert t.get("/app/prud").kod == 503
        assert svet.telefon("Jana").dom()["v"] == 1
    prva = t.susienka
    for _ in range(app.RELACII_ZARIADENIA):
        assert t.prihlas().kod == 200
    assert len(svet.jadro.relacie) == app.RELACII_ZARIADENIA + 1 and t.dom()["v"] == 1
    t.susienka = prva
    assert t.get("/app/dom.json").kod == 401


def test_ozvena_chodi_v_pokoji_a_nie_pri_kazdej_cudzej_zmene(svet, monkeypatch):
    monkeypatch.setattr(app, "OZVENA", 1)
    monkeypatch.setattr(app, "DAVKA", 0.01)
    dost = threading.Event()

    def ruch():
        while not dost.wait(0.01):
            svet.ha.stav("binary_sensor.vzor_pohyb", "on")      # obrazovka ho neukazuje
    with svet.telefon("Jana").prud() as dalsia:
        dalsia("zmena")
        threading.Thread(target=ruch, daemon=True).start()
        zaciatok = time.monotonic()
        assert [dalsia()[0] for _ in range(2)] == ["ozvena"] * 2 and time.monotonic() - zaciatok > 1.5
        dost.set()


# --- vydanie aplikácie pre Android ------------------------------------------------------------------------------------


def vydaj(svet, cislo):
    p = svet.priecinok / "obal"
    p.mkdir(exist_ok=True)
    obsah = f"balik {cislo}".encode() * 1000
    (p / "redimo-domov.apk").write_bytes(obsah)
    riadok = f"{cislo} {len(obsah)} {app.hashlib.sha256(obsah).hexdigest()} 28"
    (p / "vydanie.txt").write_text(riadok + "\n", encoding="ascii")
    hodiny = SimpleNamespace(t=teraz().timestamp())
    svet.jadro.obal = app.Obal(p, svet.priecinok / "stav", lambda: hodiny.t)
    return hodiny, riadok, obsah


def test_bez_suborov_vydanie_nie_je_k_dispozicii(svet):
    t = svet.telefon("Jana")
    assert t.hlas(3) == 0 and t.stiahni().kod == t.get("/app/redimo-domov.apk").kod == 404
    (svet.priecinok / "obal").mkdir()
    (svet.priecinok / "obal" / "redimo-domov.apk").write_bytes(b"iny")
    (svet.priecinok / "obal" / "vydanie.txt").write_text(f"5 3 {'0' * 64} 28", encoding="ascii")
    assert app.Obal(svet.priecinok / "obal", svet.priecinok / "stav").cislo == 0      # súčet nesedí, nič sa neponúkne


def test_nove_vydanie_dostane_najprv_jedno_zariadenie(svet):
    prvy, druhy, rucny, novy = svet.telefon("Jana"), svet.telefon("Peter"), svet.telefon("Peter"), Telefon(svet)
    hodiny, riadok, obsah = vydaj(svet, 4)
    apk = "/app/redimo-domov.apk"
    assert rucny.hlas(3, samy="0") == 0                 # čaká na človeka, prvým byť nemôže
    assert prvy.hlas(3) == 4 and druhy.hlas(3) == 0
    assert druhy.stiahni().kod == druhy.stiahni(apk).kod == novy.stiahni().kod == 404 and druhy.get("/app/obal").kod == 404
    assert prvy.stiahni().telo.decode() == riadok + "\n" and prvy.stiahni(apk).telo == obsah
    assert novy.get(apk).telo == obsah                  # prvá inštalácia z prehliadača na nikoho nečaká
    assert prvy.hlas(4) == 0
    hodiny.t += 599
    prvy.hlas(4)
    assert druhy.hlas(3) == 0
    hodiny.t += 1
    prvy.hlas(4)                                        # desať minút sa ozýva novým vydaním
    assert druhy.hlas(3) == 4 and rucny.hlas(3, samy="0") == 4 and druhy.stiahni().kod == 200 and prvy.stiahni().kod == 404
    assert novy.stiahni().kod == 404                    # kto sa neprihlásil, ten vydanie nedostane, ani keď sa osvedčilo
    svet.jadro.obal = app.Obal(svet.priecinok / "obal", svet.priecinok / "stav", lambda: hodiny.t)
    assert druhy.stiahni().kod == 200                   # po reštarte služby sa neoveruje znova
    for zle in ({"id": "x"}, {"cislo": "0"}, {"cislo": "štyri"}, {"id": prvy.ident.upper() + "g"}):
        o = druhy.post("/app/zariadenie", **{"id": druhy.ident, "cislo": "3", **zle})
        assert (o.kod, o.json["ok"], o.json["obal"]) == (400, False, 0)
    assert novy.volaj("POST", "/app/zariadenie", {"id": novy.ident, "cislo": "3"}).kod == 401
    videl = []
    app.zariadenia(svet.jadro, videl.append)
    assert any(v.startswith(prvy.id) and v.endswith("vydanie 4") for v in videl)


def test_odhlasene_zariadenie_nedostane_ani_vydanie(svet):
    prvy, druhy, treti = svet.telefon("Jana"), svet.telefon("Peter"), svet.telefon("Jana")
    hodiny, _, _ = vydaj(svet, 4)
    assert prvy.hlas(3) == 4 and druhy.hlas(3) == 0 and prvy.stiahni().kod == 200
    app.odhlas(svet.jadro, prvy.id, lambda _: None)
    assert prvy.stiahni().kod == prvy.stiahni("/app/redimo-domov.apk").kod == 404
    assert druhy.hlas(3) == 4                           # poradie prešlo na iné
    treti.hlas(4)
    hodiny.t += 600
    treti.hlas(4)                                       # overí ho aj telefón, na ktorý sa nainštalovalo odznova
    assert druhy.stiahni().kod == 200
    svet.zmen("odober", osoba=svet.osoba("peter"))
    assert druhy.stiahni().kod == 404                   # členstvo sa skončilo, hoci vydanie sa už osvedčilo


def test_vydanie_ktore_nejde_ostane_na_jednom_zariadeni(svet):
    prvy, druhy = svet.telefon("Jana"), svet.telefon("Peter")
    hodiny, _, _ = vydaj(svet, 4)
    assert prvy.hlas(3) == 4 and druhy.hlas(3) == 0
    hodiny.t += 12 * 3600                               # telefón v taške si ho nestiahol
    svet.jadro.kontrola_obalu()
    assert druhy.hlas(3) == 4 and prvy.hlas(3) == 0 and druhy.stiahni("/app/redimo-domov.apk").kod == 200
    hodiny.t += 3599
    svet.jadro.kontrola_obalu()
    hodiny.t += 1
    svet.jadro.dom.spojene = False                      # správu niet ako poslať, počká
    svet.jadro.kontrola_obalu()
    svet.jadro.dom.spojene = True
    for _ in range(3):
        svet.jadro.kontrola_obalu()
    sprava = cakaj(lambda: [s for s in svet.ha.spravy if "Nová verzia" in s["text"]])
    assert sprava == [{"text": "Nová verzia aplikácie: zariadenie Telefón Peter sa po nej neozvalo. Ostatné preto ostávajú na "
                               "predošlej.", "osoby": ["jana"], "sukromne": True}]
    assert prvy.hlas(3) == 0 and svet.jadro.obal.kontrola(True) is None


def test_okolo_budika_sa_nic_neinstaluje(svet):
    t = svet.telefon("Jana")
    hodiny, _, _ = vydaj(svet, 4)
    svet.jadro.obal.zvonenia = svet.jadro.dom.zvonenia  # v službe to spojí Jadro pri štarte
    zvoni = datetime(2026, 1, 3, 6, 30, tzinfo=ZoneInfo("Europe/Bratislava")).timestamp()
    assert svet.jadro.dom.zvonenia() == [zvoni]
    for posun_s, cakam in ((-901, 4), (-900, 0), (0, 0), (2700, 0), (2701, 4)):
        hodiny.t = zvoni + posun_s
        assert t.hlas(3) == cakam and t.stiahni().kod == (200 if cakam else 404), posun_s


def test_skusobna_zostava_nedostane_ostre_vydanie(svet):
    skusobny, ostry = svet.telefon("Jana"), svet.telefon("Peter")
    skusobny.skuska = ".skuska"
    hodiny, _, _ = vydaj(svet, 4)
    assert skusobny.hlas(3) == 0 and ostry.hlas(3) == 4  # poradie nezabrala
    skusobny.hlas(4)
    hodiny.t += 600
    skusobny.hlas(4)
    assert svet.jadro.obal._s["overene"] == 0           # ani neosvedčila vydanie, ktoré na nej nebeží
    ostry.hlas(4)
    hodiny.t += 600
    ostry.hlas(4)
    assert svet.jadro.obal._s["overene"] == 4 and skusobny.hlas(3) == 0
    assert skusobny.stiahni().kod == skusobny.stiahni("/app/redimo-domov.apk").kod == skusobny.get("/app/redimo-domov.apk").kod == 404


def test_prehlad_zariadeni_vidi_a_meni_len_spravca(svet):
    jana, peter = svet.telefon("Jana"), Telefon(svet)
    peter.pridaj(svet.pozvanka("Peter"), "<b>Tablet</b>")
    peter.prihlas()
    vydaj(svet, 4)
    jana.hlas(4)
    peter.hlas(3, vysledok="x")
    text = jana.get("/app/instalacia").telo.decode()
    assert "&lt;b&gt;Tablet&lt;/b&gt; (Peter)" in text and "<b>" not in text and "batéria 80 %, nabíja sa" in text
    assert "Vydanie 3, ozvalo sa 2. 1. o 4:04" in text and "Nové vydanie 4 si stiahne" in text and peter.ident not in text
    for kto in (peter, Telefon(svet)):
        o = kto.get("/app/instalacia").telo.decode()
        assert "Pridať domácnosť" in o and "Telefón Jana" not in o
    assert peter.post("/app/instalacia", id=jana.id).kod == 403 and jana.volaj("POST", "/app/instalacia", {"id": peter.id}).kod == 403
    o = jana.post("/app/instalacia", id=peter.id)
    assert (o.kod, o.hlavicky["Location"]) == (303, "/app/instalacia") and peter.stiahni().kod == 404
    assert "Tablet&lt;" not in jana.get("/app/instalacia").telo.decode() and peter.dom()["v"] == 1      # odhlásené nie je


def test_odlozene_aktualizacie_plati_aj_pre_aplikaciu(svet):
    t = svet.telefon("Jana")
    hodiny, _, _ = vydaj(svet, 4)
    znacka = svet.priecinok / "stav" / "aktualizacie-stoja.json"
    znacka.write_text(json.dumps({"cislo": 4, "do": app.cas(teraz() + timedelta(days=2))}), encoding="utf-8")
    assert t.hlas(3) == 0 and t.stiahni("/app/redimo-domov.apk").kod == 404
    assert Telefon(svet).get("/app/redimo-domov.apk").kod == 200                      # prvá inštalácia sa neodkladá
    hodiny.t += 3 * 86400
    assert t.hlas(3) == 4                               # odklad vypršal
    znacka.write_text('{"cislo": 4, "do": null}', encoding="utf-8")
    assert t.hlas(3) == 0                               # vypnuté sú, kým ich človek nezapne
    vydaj(svet, 5)
    assert t.hlas(3) == 5                               # novšie mohla priniesť len bezpečnostná oprava
    znacka.write_text("pokazené", encoding="utf-8")
    assert t.hlas(3) == 0


# --- meno v domácej sieti ---------------------------------------------------------------------------------------------


def otazka(meno="domov.local", typ=1, trieda=1, id=0):
    return struct.pack("!6H", id, 0, 1, 0, 0, 0) + mdns.zakoduj(meno) + struct.pack("!2H", typ, trieda)


def test_meno_domov_local_pocuva_len_domaca_siet():
    sused, vlastne = (DOMA, 5353), cert.vlastne_meno("d_vzor")
    [(sprava, kam)] = mdns.co_odpovedat(otazka("Domov.LOCAL"), sused, INDE)
    assert kam == (str(mdns.SKUPINA), 5353) and mdns.rozober(sprava)[3] == [("domov.local", INDE)]
    assert mdns.co_odpovedat(otazka(trieda=0x8001), sused, INDE)[0][1] == sused          # telefón chce odpoveď len pre seba
    [(sprava, kam)] = mdns.co_odpovedat(otazka(vlastne, id=7), (DOMA, 40000), INDE, ("domov.local", vlastne))
    assert kam == (DOMA, 40000) and mdns.rozober(sprava)[0] == 7
    assert mdns.rozober(sprava)[2] == [(vlastne, 1, 1)] and mdns.rozober(sprava)[3] == [(vlastne, INDE)]
    for zla, odkial in ((otazka("iny.local"), sused), (mdns.odpoved(DOMA), sused), (otazka(), (ZVONKA, 5353))):
        assert mdns.co_odpovedat(zla, odkial, INDE) == []
    for pokazena in (b"", b"\0" * 11, otazka()[:20], struct.pack("!6H", 0, 0, 1, 0, 0, 0) + b"\xc0\x0c\0\1\0\1"):
        with pytest.raises((struct.error, IndexError, ValueError)):
            mdns.rozober(pokazena)


class Siet:
    """Domy v jednej sieti. Správu pre všetkých dostane aj ten, kto ju poslal, tak ako v skutočnosti."""

    def __init__(self):
        self.domy, self.cas, self.poslane = {}, 0.0, 0

    def zapni(self, adresa, cislo):
        self.domy[adresa] = mdns.Mena(adresa), ("domov.local", cert.vlastne_meno(cislo))

    def bez(self, sekund):
        do = self.cas + sekund
        while self.cas < do:
            self.cas += 0.05
            fronta = [(a, sprava, (str(mdns.SKUPINA), 5353)) for a, (drzi, mena) in self.domy.items()
                      for sprava in drzi.tik(mena, self.cas)]
            while fronta:
                od, sprava, kam = fronta.pop(0)
                self.poslane += 1
                assert self.poslane < 500, "domy sa o meno bijú"
                fronta += [(a, *von) for a, (drzi, _) in self.domy.items() if kam[0] in (a, str(mdns.SKUPINA))
                           for von in drzi.prijmi(sprava, (od, 5353), self.cas)]

    def spolocne(self, adresa):
        """Drží dom aj spoločné meno? Vlastné musí držať vždy."""
        nase = self.domy[adresa][0].nase()
        assert self.domy[adresa][1][1] in nase
        return "domov.local" in nase


NIZSIA, VYSSIA = DOMA, str(ipaddress.ip_address(DOMA) + 1)


def test_dva_domy_zapnute_naraz_sa_o_spolocne_meno_nebiju():
    """Po výpadku prúdu nabehnú oba spolu: spoločné meno ostane práve jednému, vlastné majú oba."""
    s = Siet()
    s.zapni(VYSSIA, "d_druhy")
    s.zapni(NIZSIA, "d_prvy")
    s.bez(5)
    assert s.spolocne(NIZSIA) and not s.spolocne(VYSSIA)
    assert s.domy[VYSSIA][0].obsadene("domov.local") and not s.domy[NIZSIA][0].obsadene("domov.local")
    pred = s.poslane
    s.bez(300)
    assert s.poslane == pred                            # potom je v sieti ticho


def test_dom_ktory_pride_neskor_spolocne_meno_prevezme_az_ked_je_volne():
    s = Siet()
    s.zapni(VYSSIA, "d_prvy")
    s.bez(5)
    s.zapni(NIZSIA, "d_druhy")                          # nižšia adresa mu nepomôže, meno už niekto má
    for _ in range(3):
        s.bez(610)
        assert s.spolocne(VYSSIA) and not s.spolocne(NIZSIA) and s.domy[NIZSIA][0].obsadene("domov.local")
    del s.domy[VYSSIA]
    s.bez(610)
    assert s.spolocne(NIZSIA) and not s.domy[NIZSIA][0].obsadene("domov.local")


def test_zariadeniu_ktore_meno_nepusti_ho_dom_prenecha():
    drzi, tvrdi, cudzie = mdns.Mena(INDE), mdns.odpoved(DOMA), (DOMA, 5353)
    for t in range(5):
        drzi.tik(("domov.local",), t)
    assert drzi.nase() == ("domov.local",) and drzi.prijmi(tvrdi, (INDE, 5353), 5) == []       # vlastná správa sa vrátila
    assert [len(drzi.prijmi(tvrdi, cudzie, 5 + i)) for i in range(5)] == [1, 1, 1, 0, 0] and drzi.obsadene("domov.local")
    assert drzi.nase() == () and drzi.prijmi(otazka(), cudzie, 12) == []


def test_stara_adresa_v_pamati_telefonu_dom_o_meno_nepripravi():
    """Telefón k otázke prikladá, čo si pamätá. Po zmene adresy domu to nie je dôkaz, že meno má niekto iný."""
    stary_zaznam = mdns.odpoved(DOMA)[12:12 + len(mdns.zakoduj("domov.local")) + 14]
    sprava = struct.pack("!6H", 0, 0, 1, 1, 0, 0) + otazka()[12:] + stary_zaznam
    assert mdns.rozober(sprava)[3] == [("domov.local", DOMA)]
    drzi = mdns.Mena(INDE)
    drzi.tik(("domov.local",), 0)
    assert drzi.prijmi(sprava, (DOMA, 5353), 0) == [] and not drzi.obsadene("domov.local")
    for t in range(1, 5):
        drzi.tik(("domov.local",), t)
    assert drzi.nase() == ("domov.local",) and len(drzi.prijmi(sprava, (DOMA, 5353), 5)) == 1


def test_ohlasovac_prida_vlastne_meno_bez_restartu(monkeypatch):
    """Domácnosť vznikla, až keď služba bežala. Zásuvka aj hodiny sú falošné."""
    hodiny, poslane, vlastne = [0.0], [], cert.vlastne_meno("d_vzor")

    class FalosnaZasuvka:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            """Zatvorená."""

        def setsockopt(self, *_):
            """Skupina a karta."""

        def bind(self, kde):
            assert kde == ("", 5353)

        def sendto(self, sprava, kam):
            poslane.append((hodiny[0], [m for m, _ in mdns.rozober(sprava)[3]], kam))

        def settimeout(self, cas):
            self.cas = cas

        def recvfrom(self, _):
            hodiny[0] += self.cas
            raise TimeoutError
    monkeypatch.setattr(mdns, "socket", SimpleNamespace(**{k: getattr(socket, k) for k in dir(socket) if k.isupper()},
                                                        socket=lambda *_: FalosnaZasuvka()))
    monkeypatch.setattr(mdns, "time", SimpleNamespace(monotonic=lambda: hodiny[0]))
    ohlasovac = mdns.Ohlasovac(lambda: INDE, lambda: ("domov.local", vlastne) if hodiny[0] > 20 else ("domov.local",))
    ohlasovac._cele(DOMA)                               # skončí pri kontrole, že stroj má medzitým inú adresu
    ohlasene = [(kedy, m) for kedy, mena, _ in poslane for m in mena]
    assert [m for _, m in ohlasene] == ["domov.local"] * 2 + [vlastne] * 2 and 20 < ohlasene[2][0] < 35
    assert hodiny[0] >= 60 and not ohlasovac.obsadene and {kam for *_, kam in poslane} == {(str(mdns.SKUPINA), 5353)}


# --- vlastné meno domu -------------------------------------------------------------------------------------------------


def dns_mena(svet):
    from cryptography import x509
    c = x509.load_pem_x509_certificate((svet.priecinok / "cert" / cert.RETAZ).read_bytes())
    return c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)


def test_vlastne_meno_je_z_cisla_domacnosti_a_nemeni_sa(svet):
    """Tvar aj hodnota sú natrvalo: keby sa meno zmenilo, telefóny by stratili svoje úložisko aj prihlásenie."""
    assert cert.vlastne_meno("d_" + "a" * 20) == "domov-ppa3.local"
    meno = svet.jadro.meno
    assert re.fullmatch(r"domov-[a-z2-9]{4}\.local", meno) and meno == cert.vlastne_meno(app.cislo_domu(svet.mozog.db))
    svet.zmen("uprav", osoba=svet.osoba("peter"), uloha="dospely", miestnosti=["kuchyna"], od=None, do=None, prava={})
    po_restarte = app.Jadro(None, app.Sklad(lambda: svet.mozog.db), "x", app.Subory(Path("/nikde")), svet.jadro.obal, teraz)
    assert po_restarte.meno is None
    po_restarte.obnov()
    assert po_restarte.meno == meno and len({cert.vlastne_meno(f"d_{i}") for i in range(50)}) == 50


def test_server_je_dostupny_na_oboch_menach(svet):
    jana, nase, cudzie = svet.telefon("Jana"), svet.jadro.meno, cert.vlastne_meno("d_cudzi")
    assert dns_mena(svet) == ["domov.local", nase]
    for meno in ("domov.local", nase):
        t = Telefon(svet)
        t.meno = meno                                   # overí sa certifikát aj hlavička Host
        assert t.pridaj(svet.pozvanka("Peter")).kod == 200 and t.prihlas().kod == 200 and t.dom()["v"] == 1
        assert t.volaj("GET", "/app/dom.json", Host=meno.upper() + ":443").kod == 200
    assert jana.volaj("GET", "/app/dom.json", Host=cudzie).kod == 421
    svet.jadro._domacnost = svet.jadro._listiny = None  # hneď po štarte služby, kým ešte nič nečítala
    assert jana.volaj("GET", "/app/", Host=cudzie).kod == 421
    svet.jadro._domacnost = svet.jadro._listiny = None
    assert jana.volaj("GET", "/app/", Host=nase).kod == 200


def test_certifikat_dostane_meno_po_zalozeni_a_vypadok_databazy_mu_ho_nevezme(svet, monkeypatch, capsys):
    from cryptography import x509
    kde = svet.priecinok / "cert"
    for subor in kde.iterdir():
        subor.unlink()

    def nejde():
        raise ConnectionRefusedError
    monkeypatch.setattr(cert, "PRIECINOK", kde)
    monkeypatch.setattr(cert, "moja_adresa", lambda _: DOMA)
    monkeypatch.setattr(cert, "poverenie", lambda meno: svet.tajne[meno == "kluc"])
    monkeypatch.setenv("KARDEA_DOMACNOST", str(RA / "domacnost-vzor"))
    monkeypatch.setattr(app, "databaza", nejde)
    assert cert.main(["obnov"]) == 0 and dns_mena(svet) == ["domov.local"]
    assert "nedá prečítať (ConnectionRefusedError)" in capsys.readouterr().err
    kluc = x509.load_pem_x509_certificate((kde / cert.AUTORITA).read_bytes()).public_key()
    monkeypatch.setattr(app, "databaza", lambda: svet.mozog.db)
    assert cert.main(["obnov"]) == 0 and dns_mena(svet) == ["domov.local", svet.jadro.meno]
    autorita = (kde / cert.AUTORITA).read_bytes()
    assert x509.load_pem_x509_certificate(autorita).public_key() == kluc                    # telefóny dom spoznajú ďalej
    t = Telefon(SimpleNamespace(port=svet.port, ctx=ssl.create_default_context(cadata=autorita.decode())))
    t.meno = svet.jadro.meno
    assert t.get("/app/").kod == 200                    # autorita smie podpísať aj nové meno
    retaz = (kde / cert.RETAZ).read_bytes()
    monkeypatch.setattr(app, "databaza", nejde)
    assert cert.main(["obnov"]) == 0 and (kde / cert.RETAZ).read_bytes() == retaz
    assert app.cislo_domu(SimpleNamespace(riadky=lambda _: [])) is None                    # domácnosť ešte nikto nezaložil


def _obal_na_stole(tmp_path, hodiny):
    (tmp_path / "redimo-domov.apk").write_bytes(b"abc")
    sucet = hashlib.sha256(b"abc").hexdigest()
    (tmp_path / "vydanie.txt").write_text(f"4 3 {sucet} vzor", encoding="ascii")
    return app.Obal(tmp_path, tmp_path, lambda: hodiny[0])


def test_obal_odmietne_zamenu_a_dlhu_medzeru(tmp_path):
    t, udaje = [100], {"id": "a" * 32, "cislo": "4", "samy": "1"}
    o = _obal_na_stole(tmp_path, t)
    assert o.hlasenie("prve", udaje, False) == 0
    t[0] += o.ZDRAVE
    assert o.hlasenie("druhe", udaje, False) is None
    assert o.patri(udaje["id"]) == "prve" and not o.stav_vydania()["overene"]
    t[0] += 1
    assert o.stav_vydania()["necerstve"] == 1
    o.hlasenie("prve", udaje, False)
    assert not o.stav_vydania()["overene"]
    t[0] -= 50
    o.hlasenie("prve", udaje, False)
    t[0] += o.ZDRAVE
    o.hlasenie("prve", udaje, False)
    assert o.stav_vydania()["overene"]


def test_vydaj_potrebuje_hlasenie_prveho_zariadenia(tmp_path):
    t = [900]
    o = _obal_na_stole(tmp_path, t)
    a, b = {"id": "a" * 32, "cislo": "3", "samy": "1"}, {"id": "b" * 32, "cislo": "4"}
    assert o.hlasenie("prve", a, False) == 4 and o.vydaj(a["id"])
    o.hlasenie("druhe", b, False)
    t[0] += o.ZDRAVE
    o.hlasenie("druhe", b, False)
    assert o.stav_vydania() == {"balik": 4, "overene": False, "vybrane": True, "vydane": True,
                                "zhoda": 1, "ine": 1, "necerstve": 0}
    a["cislo"] = "4"
    o.hlasenie("prve", a, False)
    t[0] += o.ZDRAVE
    o.hlasenie("prve", a, False)
    assert _obal_na_stole(tmp_path, t).stav_vydania()["overene"]


def test_doklad_bez_obsahu_a_bez_opakovania(monkeypatch):
    j = app.Jadro(None, None, "", None, None)
    cas, pokusy = [100], []

    def zavolaj(druh, **udaje):
        pokusy.append(druh)
        if druh == "skuska":
            return {"ok": True, "veta": "  "}
        raise app.BezSpojenia("výpadok")

    j.ha = SimpleNamespace(zavolaj=zavolaj)
    monkeypatch.setattr(app, "time", SimpleNamespace(monotonic=lambda: cas[0]))
    assert not j._vybav("rozhovor", "skuska", text="vzor")["ok"]
    with pytest.raises(app.BezSpojenia):
        j._do_domu(SimpleNamespace(osoba="vzor"), "prvok", "zapni", None)
    assert pokusy == ["skuska", "redimo_domov/aplikacia_povel"]
    assert j._doklad() == {"povel": "nezname", "rozhovor": "neuspesne"}
    cas[0] += 601
    assert not j._doklad()


def test_navrat_neprevezme_uspech_inej_verzie_ani_neobide_budik(tmp_path):
    t = [900]
    o = _obal_na_stole(tmp_path, t)
    o._s.update(overene=5, vydanie=5)
    a, b = {"id": "a" * 32, "cislo": "3", "samy": "1"}, {"id": "b" * 32, "cislo": "3", "samy": "1"}
    assert o.hlasenie("prve", a, False) == 4 and o.hlasenie("druhe", b, False) == 0
    o.zvonenia = lambda: [900]
    assert not o.hlasenie("prve", a, False) and not o.vydaj(a["id"])
    assert not o.stav_vydania()["vydane"]
    t[0] += o.PO_BUDIKU + 1
    assert "Chýba čerstvé hlásenie" in o.prehlad()[0][2]
    assert o.hlasenie("prve", a, False) == 4
    (tmp_path / "aktualizacie-stoja.json").mkdir()
    assert not o.vydaj(a["id"])


def test_spolocny_povel_neprekryje_poruchu_poslednym_uspechom():
    j, kto = app.Jadro(None, None, "", None, None), SimpleNamespace(osoba="vzor")
    stav = {"a": True, "b": True, "c": None}
    j.dom = SimpleNamespace(spojene=True, svieti=stav.get, zariadenia={},
                            budik=lambda kto: {"budik_stav": 1},
                            povely_budika=lambda kto, udaje: [("a", "prvy", None), ("b", "druhy", None)])
    volania = []

    def zavolaj(cesta, entita, **udaje):
        volania.append(entita)
        return {"ok": entita == "b"}

    j.ha = SimpleNamespace(zavolaj=zavolaj)
    assert not j._zhasni(kto, ("a", "b"), "vypni")[0] and j._doklad()["povel"] == "neuspesne"
    assert not j._zhasni(kto, ("b", "c"), "vypni")[0] and j._doklad()["povel"] == "nezname"
    assert not j.budik(kto, {"budik_stav": 1})[1]["ok"] and j._doklad()["povel"] == "neuspesne"
    assert sorted(volania[:2]) == ["a", "b"] and volania[2:] == ["b", "a", "b"]
