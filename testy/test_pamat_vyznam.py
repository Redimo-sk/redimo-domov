"""Pamäť: čo o mne dom vie a hľadanie podľa významu.

Služba pamäte je skutočná nad SQLite zo schémy. Brána modelov a Qdrant sú jeden falošný server na vlastnom stroji: čísla k vete
skladá z jej slov a pár slov s rovnakým významom dáva na to isté miesto. Formulár v nastaveniach je skutočná integrácia nad
falošným Home Assistantom z pomoc_ha.py. Domácnosť je vymyslená, kľúče sa skladajú za behu.
"""
import hashlib
import json
import math
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler
from types import SimpleNamespace

import pytest

from testy import test_ha_clenovia as tc
from testy.test_ha_clenovia import schema  # noqa: F401  (kniha členov nad správnou schémou)
from testy.test_modul_pamat import Dom
from testy.test_pamat import Sqlite, kp, texty

KLUC_Q, KLUC_B = "q-" + secrets.token_hex(8), "b-" + secrets.token_hex(8)
MODEL = "vzor-embed"
ROVNAKE = {"kluc": 0, "otvarac": 0, "nahradn": 1, "rezervn": 1, "zalozn": 1}     # slová s rovnakým významom
KLUCE, KOTOL = "náhradné kľúče sú u susedov", "kotol treba každý rok vyčistiť"
UCET_A, UCET_B = "ucet-" + "a" * 6, "ucet-" + "b" * 6


def cisla(text):
    v = [0.0] * 32
    for k in kp.kmene(text):
        v[ROVNAKE[k] if k in ROVNAKE else 2 + int(hashlib.sha256(k.encode()).hexdigest(), 16) % 30] += 1
    dlzka = math.sqrt(sum(x * x for x in v)) or 1
    return [x / dlzka for x in v]


class Server:
    """Brána modelov aj Qdrant. Pamätá si každé telo, ktoré prišlo, aby sa dalo overiť, čo kam odišlo."""

    def __init__(self):
        self.zbierky, self.texty, self.qdrant = {}, [], []
        self.spomal, self.bez_modelu, self.qdrant_mrtvy = 0, False, False
        server = self

        class Obsluha(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def _odpovedz(self, kod, data=None):
                telo = json.dumps(data if data is not None else {"result": True}).encode()
                self.send_response(kod)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(telo)))
                self.end_headers()
                self.wfile.write(telo)

            def _vybav(self, metoda):
                telo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                udaje = json.loads(telo) if telo else None
                cesta = self.path.split("?")[0].strip("/").split("/")
                if cesta[:2] == ["v1", "embeddings"]:
                    return self._odpovedz(*server.brana(self.headers, udaje))
                if self.headers.get("api-key") != KLUC_Q:
                    return self._odpovedz(401, {})
                if server.qdrant_mrtvy:
                    return self._odpovedz(503, {})
                server.qdrant.append(telo.decode())
                return self._odpovedz(*server.q(metoda, cesta, udaje))

            def do_GET(self):
                self._vybav("GET")

            def do_POST(self):
                self._vybav("POST")

            def do_PUT(self):
                self._vybav("PUT")

            def do_DELETE(self):
                self._vybav("DELETE")

        self.http = kp.Server(("localhost", 0), Obsluha)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.adresa = f"http://localhost:{self.http.server_address[1]}"

    def brana(self, hlavicky, udaje):
        if hlavicky.get("Authorization") != "Bearer " + KLUC_B:
            return 401, {}
        if self.spomal:
            time.sleep(self.spomal)
        if self.bez_modelu or udaje["model"] != kp.MODEL:
            return 400, {}
        self.texty += udaje["input"]
        return 200, {"model": MODEL, "data": [{"index": i, "embedding": cisla(t)} for i, t in enumerate(udaje["input"])]}

    def q(self, metoda, cesta, udaje):
        if cesta == ["collections"]:
            return 200, {"result": {"collections": [{"name": m} for m in self.zbierky]}}
        meno, zbierka = cesta[1], self.zbierky.get(cesta[1])
        if len(cesta) == 2 and metoda == "PUT":
            self.zbierky[meno] = {}
            return 200, None
        if zbierka is None:
            return 404, {}
        if len(cesta) == 2:
            if metoda == "DELETE":
                del self.zbierky[meno]
            return 200, None
        if cesta[2:] == ["points"]:
            zbierka.update({b["id"]: b["vector"] for b in udaje["points"]})
            return 200, None
        if cesta[3] == "delete":
            for c in udaje["points"]:
                zbierka.pop(c, None)
            return 200, None
        if cesta[3] == "scroll":
            return 200, {"result": {"points": [{"id": c} for c in zbierka], "next_page_offset": None}}
        body = sorted(((sum(a * b for a, b in zip(v, udaje["query"])), c) for c, v in zbierka.items()), reverse=True)
        return 200, {"result": {"points": [{"id": c, "score": s} for s, c in body
                                           if s >= udaje["score_threshold"]][:udaje["limit"]]}}

    def body(self):
        return {c for z in self.zbierky.values() for c in z}


@pytest.fixture
def server():
    s = Server()
    yield s
    s.http.shutdown()
    s.http.server_close()


@pytest.fixture
def den():
    return {"teraz": "2027-01-12 10:00:00"}


@pytest.fixture
def pamat(server, den, tmp_path, monkeypatch):
    monkeypatch.setattr(kp, "POCITADLO", str(tmp_path / "denne.sqlite3"))
    return kp.Pamat(Sqlite(), kp.Vektory(KLUC_Q, KLUC_B, server.adresa, server.adresa), lambda: den["teraz"])


def uloz(pamat, *vety, ucet=None):
    for veta in vety:
        assert pamat.uloz(veta, ucet=ucet)["ok"]
    return {v["hodnota"]: v["id"] for v in pamat.vsetko()}


# --- hľadanie podľa významu ---------------------------------------------------------------------------------

def test_bez_suhlasu_hlada_len_podla_slov_a_nic_neposle(pamat, server):
    uloz(pamat, KLUCE, KOTOL)
    assert pamat.dopln(False) == {"ok": True, "doplnene": 0, "vycistene": 0}
    assert pamat.hladaj("rezervný otvárač") == {"ok": True, "presne": False, "pocet": 0, "najdene": []}
    assert pamat.hladaj("rezervný otvárač", vyznam=True)["pocet"] == 0           # ešte nič nie je spočítané
    assert pamat.suvisi("kde je kotol?")["pocet"] == 1
    assert server.texty == [] and server.body() == set()                         # otázka bez podkladov nikam neodišla


def test_so_suhlasom_doplni_najde_podla_vyznamu_a_spoji_so_slovami(pamat, server):
    cislo = uloz(pamat, KLUCE, KOTOL)
    assert pamat.dopln(True) == {"ok": True, "doplnene": 2, "vycistene": 0}
    assert server.body() == set(cislo.values()) and sorted(server.texty) == sorted([KLUCE, KOTOL])
    assert not any(slovo in t for t in server.qdrant for slovo in ("kľúče", "kotol", "susedov"))   # v Qdrante nie je text
    v = pamat.hladaj("rezervný otvárač", vyznam=True)
    assert v["presne"] and texty(v) == [KLUCE]
    assert texty(pamat.hladaj("kotol", vyznam=True)) == [KOTOL]                # podľa slov ide prvé
    assert texty(pamat.suvisi("kde mám rezervný otvárač?", vyznam=True)) == [KLUCE]
    assert all(v["vektor"] == MODEL for v in pamat.vsetko())
    assert pamat.dopln(True)["doplnene"] == 0 and len(server.texty) == 5      # dve vety a tri otázky, spočítané znova nie


def test_doplna_pomaly_so_stropom_za_den_aj_po_restarte(pamat, server, den, monkeypatch):
    monkeypatch.setattr(kp, "DAVKA", 2)
    monkeypatch.setattr(kp, "ZA_DEN", 3)
    uloz(pamat, *(f"skrinka {i} má kľúč číslo {i}" for i in range(5)))
    assert [pamat.dopln(True)["doplnene"] for _ in range(2)] == [2, 1]
    po_restarte = kp.Pamat(pamat.db, kp.Vektory(KLUC_Q, KLUC_B, server.adresa, server.adresa), pamat.cas)
    assert po_restarte.dopln(True)["doplnene"] == 0 and len(server.texty) == 3
    den["teraz"] = "2027-01-13 10:00:00"
    assert po_restarte.dopln(True)["doplnene"] == 2 and len(server.body()) == 5


def test_vypadok_nezdrzi_hladanie_o_viac_nez_sekundu(pamat, server):
    uloz(pamat, KLUCE, KOTOL)
    pamat.dopln(True)
    server.spomal = 3
    zaciatok = time.monotonic()
    assert texty(pamat.hladaj("kotol", vyznam=True)) == [KOTOL]
    assert time.monotonic() - zaciatok < 1.5
    zaciatok = time.monotonic()
    assert texty(pamat.hladaj("kotol", vyznam=True)) == [KOTOL] and time.monotonic() - zaciatok < 0.5     # počká pauzu
    assert pamat.dopln(True) == {"ok": True, "doplnene": 0, "vycistene": 0}


def test_bez_uctu_s_modelom_hlada_podla_slov(pamat, server):
    server.bez_modelu = True
    uloz(pamat, KOTOL)
    assert pamat.dopln(True) == {"ok": False, "dovod": "vyznam"}
    assert texty(pamat.hladaj("kotol", vyznam=True)) == [KOTOL] and server.body() == set()
    bez_kluca = kp.Pamat(pamat.db, kp.Vektory(), pamat.cas)
    assert bez_kluca.dopln(True) == {"ok": True, "doplnene": 0, "vycistene": 0}
    assert texty(bez_kluca.hladaj("kotol", vyznam=True)) == [KOTOL]


# --- zmazané zmizne všade ---------------------------------------------------------------------------------------

def test_zmazana_veta_zmizne_z_qdrantu_aj_zo_zalohy(pamat, server):
    cislo = uloz(pamat, KLUCE, KOTOL)
    pamat.dopln(True)
    assert pamat.zmaz([cislo[KLUCE]]) == {"ok": True, "zmazane": 1}
    assert server.body() == {cislo[KOTOL]} and pamat.hladaj("rezervný otvárač", vyznam=True)["pocet"] == 0
    # Záloha databázy pre domácu skupinu je výpis riadkov; zmazaná veta v ňom už nie je.
    # iterdump očakáva pozičné stĺpce. Aplikácia používa slovníky, po výpise ich musí dostať späť.
    povodna = pamat.db.c.row_factory
    try:
        pamat.db.c.row_factory = None
        zaloha = "\n".join(pamat.db.c.iterdump())
    finally:
        pamat.db.c.row_factory = povodna
    assert "susedov" not in zaloha and "kotol" in zaloha


def test_ked_qdrant_pri_mazani_neodpoveda_uprace_ho_neskor_aj_bez_suhlasu(pamat, server):
    cislo = uloz(pamat, KLUCE, KOTOL)
    pamat.dopln(True)
    server.qdrant_mrtvy = True
    assert pamat.zmaz([cislo[KLUCE]]) == {"ok": True, "zmazane": 1, "vektory_neskor": True}
    server.qdrant_mrtvy = False
    assert pamat.dopln(False) == {"ok": True, "doplnene": 0, "vycistene": 1}
    assert server.body() == {cislo[KOTOL]}


def test_oprava_zmaze_stary_podklad_a_spocita_novy(pamat, server):
    cislo = uloz(pamat, KLUCE)
    pamat.dopln(True)
    assert pamat.uloz("kotol je v pivnici", cislo[KLUCE])["stav"] == "zmenene"
    assert server.body() == set() and pamat.vsetko()[0]["vektor"] is None
    assert pamat.dopln(True)["doplnene"] == 1 and server.body() == {cislo[KLUCE]}


def test_prikaz_cloveka_zmaze_vsetko_aj_v_qdrante(pamat, server, monkeypatch, tmp_path, capsys):
    uloz(pamat, KLUCE, KOTOL)
    pamat.dopln(True)
    (tmp_path / "kluce").write_text(f"KARDEA_QDRANT_KLUC={KLUC_Q}\nKARDEA_BRANA_KLUC={KLUC_B}\n", encoding="utf-8")
    monkeypatch.setattr(kp, "KLUCE", str(tmp_path / "kluce"))
    monkeypatch.setattr(kp, "QDRANT", server.adresa)
    monkeypatch.setattr(kp, "pripoj", lambda: pamat.db)
    assert kp.main(["zmaz", "vsetko"]) == 0 and json.loads(capsys.readouterr().out) == {"ok": True, "zmazane": 2}
    assert server.zbierky == {}
    uloz(pamat, KOTOL)
    assert pamat.dopln(True)["doplnene"] == 1 and len(server.body()) == 1     # zbierka vznikne znova


# --- čo o mne dom vie: služba ----------------------------------------------------------------------------------

def test_clen_vidi_a_meni_len_svoje_a_spolocne_ak_smie(pamat):
    uloz(pamat, KOTOL, ucet=UCET_A)
    uloz(pamat, "Peter má rád čaj s medom", ucet=UCET_B)
    cislo = uloz(pamat, "smetiaky sa vyvážajú v stredu")
    a, b, spolocna = cislo[KOTOL], cislo["Peter má rád čaj s medom"], cislo["smetiaky sa vyvážajú v stredu"]

    # Rovnakú projekciu číta z_databazy v skupine aj pôvodná pamäť po návrate programov.
    stare = pamat._sql("SELECT id, kluc, hodnota, kategoria FROM znalosti ORDER BY id")
    assert [v["id"] for v in stare] == [spolocna]
    assert a >= 2**31 and b >= 2**31 and spolocna < 2**31

    def povel(meno, **udaje):
        return kp.POVELY[meno](pamat, json.loads(json.dumps(udaje)))
    assert [v["id"] for v in povel("moje", ucet=UCET_A)["najdene"]] == [a]
    assert {v["id"]: v["moje"] for v in povel("moje", ucet=UCET_A, spolocne=True)["najdene"]} == {a: True, spolocna: False}
    assert povel("oprav", ucet=UCET_A, id=b, text="Peter pije kávu") == {"ok": False, "dovod": "neznama"}
    assert povel("oprav", ucet=UCET_A, id=spolocna, text="smetiaky sú v piatok") == {"ok": False, "dovod": "neznama"}
    assert povel("oprav", ucet=UCET_A, id=spolocna, spolocne=True, text="smetiaky sa vyvážajú v piatok")["stav"] == "zmenene"
    assert povel("zmaz", ucet=UCET_A, id=[b, spolocna]) == {"ok": True, "zmazane": 0}
    for zle in ({"ucet": ""}, {"ucet": "x y"}, {}):
        assert povel("moje", **zle) == kp.ZLA == povel("oprav", **zle, id=a, text="x")
        assert povel("zmaz", **zle, id="vsetko") == (kp.ZLA if zle else {"ok": True, "zmazane": 0})    # bez účtu nie je čie
    assert povel("oprav", ucet=UCET_A, id=str(a), text="x") == kp.ZLA
    assert povel("zmaz", ucet=UCET_A, id="vsetko") == {"ok": True, "zmazane": 1}
    assert {v["hodnota"] for v in pamat.vsetko()} == {"Peter má rád čaj s medom", "smetiaky sa vyvážajú v piatok"}
    assert next(v for v in pamat.vsetko() if "smetiaky" in v["hodnota"])["osoba"] is None    # oprava ju nikomu nepridelí


def test_vety_o_rovnakej_teme_sa_medzi_uctami_neprepisu(pamat):
    assert pamat.uloz(KLUCE, ucet=UCET_A)["stav"] == "nove"
    b = pamat.uloz("náhradné kľúče sú v zásuvke", ucet=UCET_B)
    assert b["stav"] == "nove" and "predtym" not in b
    assert not pamat.zoznam()["pocet"] and not pamat.hladaj("kľúče")["pocet"]
    assert texty(pamat.zoznam(UCET_A)) == [KLUCE]
    assert kp.POVELY["zmaz"](pamat, {"id": [v["id"] for v in pamat.vsetko()]})["zmazane"] == 0
    assert pamat.uloz("náhradné kľúče sú v izbe")["stav"] == "nove"
    assert len(pamat.vsetko()) == 3


def test_pokus_ostane_po_zmazani(pamat, server, monkeypatch):
    monkeypatch.setattr(kp, "ZA_DEN", 1)
    uloz(pamat, KLUCE)
    assert pamat.dopln(True)["doplnene"] == 1
    pamat.zmaz_vsetko()
    uloz(pamat, KOTOL)
    assert pamat.dopln(True)["doplnene"] == 0


def test_zmazanie_pocas_modelu(pamat, server, monkeypatch):
    uloz(pamat, KLUCE)
    cisla = pamat.vyznam.cisla
    def popri(*args):
        vysledok = cisla(*args)
        pamat.zmaz_vsetko()
        return vysledok
    monkeypatch.setattr(pamat.vyznam, "cisla", popri)
    assert pamat.dopln(True)["doplnene"] == 0 and not server.body()


# --- čo o mne dom vie: telefón a hlasová jednotka --------------------------------------------------------------

def test_co_si_o_mne_pamatas_povie_telefon_a_jednotka_len_kde_to_najde():
    h = Dom()
    ucet = "ucet-vzor-jana"
    h.pamat.uloz("Peter má rád čaj s medom", ucet="ucet-vzor-peter")
    h.povedz("RedimoDomovPamatUloz", co="smetiaky sa vyvážajú v stredu")             # z jednotky: spoločná
    veta = h.povedz("RedimoDomovPamatOMne")
    assert "v telefóne" in veta and "čaj" not in veta and "smetiaky" not in veta
    h._dalsia_veta = lambda: h.env.globals.update(context=SimpleNamespace(id=secrets.token_hex(4), user_id=ucet))
    h.povedz("RedimoDomovPamatUloz", co="kotol treba každý rok vyčistiť")
    assert next(v for v in h.pamat.vsetko() if "kotol" in v["hodnota"])["osoba"] == ucet
    for veta in (h.povedz("RedimoDomovPamatOMne"), h.povedz("RedimoDomovPamatHladaj", co="mne", uvod="čo vieš o")):
        assert "kotol treba každý rok vyčistiť" in veta and "čaj" not in veta and "smetiaky" not in veta


# --- čo o mne dom vie: nastavenia integrácie ---------------------------------------------------------------------

def volby(v):
    return [o["value"] for o in v["data_schema"].schema["volba"]["options"]]


def test_v_nastaveniach_iba_vlastne_a_bez_domnienky_o_rodicovi(monkeypatch):
    pamat = kp.Pamat(Sqlite())
    cislo = {**uloz(pamat, KOTOL, ucet=tc.JANA), **uloz(pamat, "Peter má rád čaj s medom", ucet=tc.PETER),
             **uloz(pamat, "Ema sa bojí tmy", ucet=tc.EMA), **uloz(pamat, "smetiaky sa vyvážajú v stredu")}

    async def skuska(ha, domov, mozog):
        async def volaj(povel, udaje, ucet):
            assert udaje.get("ucet") == ucet
            return kp.POVELY[povel](pamat, dict(udaje))
        domov.pamat = volaj

        # Dieťa svoje len vidí.
        v = await tc.Formular(ha, domov, tc.EMA).krok("pamat")
        veta = v["description_placeholders"]["veta"]
        assert v["type"] == "abort" and "Ema sa bojí tmy" in veta and "nedajú meniť" in veta
        assert not any(t in veta for t in ("kotol", "čaj", "smetiaky"))
        # Dospelý vidí svoje a spoločné, cudzie nie, a svoje zmaže naraz.
        f = tc.Formular(ha, domov, tc.PETER)
        v = await f.krok("pamat")
        assert "čaj" in v["description_placeholders"]["zoznam"] and "kotol" not in v["description_placeholders"]["zoznam"]
        assert f"zmaz:{cislo['smetiaky sa vyvážajú v stredu']}" in volby(v) and f"zmaz:{cislo[KOTOL]}" not in volby(v)
        v = await f.krok("pamat", {"volba": f"oprav:{cislo['Peter má rád čaj s medom']}"})
        assert v["step_id"] == "pamat_oprav"
        v = await f.krok("pamat_oprav", {"text": "Peter má rád čaj bez cukru"})
        assert v["description_placeholders"]["veta"] == "Opravené: Peter má rád čaj bez cukru."
        f = tc.Formular(ha, domov, tc.PETER)
        assert (await f.krok("pamat", {"volba": "vsetko"}))["step_id"] == "pamat_vsetko"
        assert (await f.krok("pamat_vsetko", {"naozaj": False}))["description_placeholders"]["veta"] == "Nič sa nezmazalo."
        v = await f.krok("pamat_vsetko", {"naozaj": True})
        assert v["description_placeholders"]["veta"] == "Zmazané: 1 veta." and "Peter" not in str(pamat.vsetko())
        # Aj správcovi bez preukázaného vzťahu ostáva dieťa mimo výberu.
        f = tc.Formular(ha, domov)
        ema = mozog.clen("ema")
        v = await f.krok("pamat", {"volba": f"dieta:{ema}"})
        assert "Ema sa bojí tmy" not in str(v) and not any(i.startswith("dieta:") for i in volby(v))
        assert any(x["hodnota"] == "Ema sa bojí tmy" for x in pamat.vsetko())
        domov.pamat = None
        v = await tc.Formular(ha, domov).krok("pamat")
        assert v["type"] == "abort" and "neozýva" in v["description_placeholders"]["veta"]
    tc.beh(monkeypatch, skuska)

def test_verejna_sluzba_nepreberie_ucet_ani_suhlas(monkeypatch, pamat):
    import io
    telo = json.dumps({"ucet": UCET_B, "spolocne": True, "vyznam": True}).encode()
    r = object.__new__(kp.Rozhranie)
    r.token = secrets.token_hex(16)
    r.headers = {"Content-Length": str(len(telo)), "Authorization": "Bearer " + r.token}
    r._s_pamatou = lambda f: f(pamat)
    r.path, r.rfile = "/moje", io.BytesIO(telo)
    assert r._vybav() == kp.ZLA
    r.path, r.rfile = "/clen-v1/moje", io.BytesIO(telo)
    assert r._vybav() == kp.ZLA
    r.headers["X-Domov-Clen"] = UCET_A
    r.path, r.rfile = "/uloz", io.BytesIO(telo)
    assert r._vybav() == kp.ZLA
    r.path, r.rfile = "/clen-v1/moje", io.BytesIO(telo)
    assert r._vybav()["ok"]
    del r.headers["X-Domov-Clen"]
    r.path, r.rfile = "/dopln", io.BytesIO(telo)
    monkeypatch.setattr(pamat, "dopln", lambda vyznam: {"povolene": vyznam})
    assert r._vybav() == {"povolene": False}

def test_sablony_a_pristup_bez_prepojenia(monkeypatch):
    import sys

    async def skuska(ha, domov, mozog):
        modul = sys.modules[type(domov).__module__]
        odoslane = []

        class Odpoved:
            status = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return False

            async def json(self):
                return {"ok": True}

        def post(url, **d):
            odoslane.append((url, d["headers"]))
            return Odpoved()

        def vzor(payload):
            return {"rest_command": {"redimo_domov_pamat": {
                "url": SimpleNamespace(template="http://192.0.2.10:4010/{{ povel }}"),
                "headers": {"Authorization": SimpleNamespace(template="synteticky-vzor")},
                "payload": SimpleNamespace(template=payload)}}}

        text = "{{ dict(udaje, vyznam=true) | to_json }}"
        async def nove(*_):
            return vzor(text)

        monkeypatch.setattr(ha, "siet", SimpleNamespace(post=post))
        monkeypatch.setattr(modul, "async_integration_yaml_config", nove)
        modul._priprav_pamat(domov, vzor(text))
        assert (await domov.pamat("hladaj", {}, tc.JANA))["ok"]
        cesta, hlavicky = odoslane[-1]
        assert cesta.endswith("/clen-v1/hladaj") and hlavicky["X-Domov-Vyznam"] == "1"
        assert hlavicky["X-Domov-Clen"] == domov.clenovia.podla_uctu(tc.JANA)["osoba"]
        text = "bez_suhlasu"
        assert (await domov.pamat("hladaj", {}, "nezaradeny"))["ok"]
        cesta, hlavicky = odoslane[-1]
        assert cesta.endswith(":4010/hladaj") and "X-Domov-Clen" not in hlavicky and hlavicky["X-Domov-Vyznam"] == "0"
        assert not (await domov.pamat("uloz", {}, "nezaradeny"))["ok"]
        domov.clenovia.podla_uctu(tc.JANA)["stav"] = "zrusene"
        assert not (await domov.pamat("hladaj", {}, tc.JANA))["ok"]
        assert len(odoslane) == 2

    tc.beh(monkeypatch, skuska)
