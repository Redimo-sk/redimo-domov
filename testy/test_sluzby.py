"""Pripojené služby (docs/SLUZBY.md): popis, spojenie, párovanie, výpadok, povely v dome a príkaz bin/domov sluzba.

Služba je vzorová zo skusky/sluzba_vzor.py a hovorí sa s ňou skutočným TLS, len na 127.0.0.1. Falošný je Home Assistant z pomoc_ha.py
a stroj mozog. Hodiny výpadkov posúva test.
"""
import asyncio
import copy
import importlib
import io
import ipaddress
import json
import re
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
from contextlib import redirect_stdout
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "jadro" / "kardea" / "bin"), str(REPO / "jadro" / "homeassistant" / "custom_components" / "redimo_domov"),
                str(REPO / "skusky")]

import kardea_sluzby as ks  # noqa: E402
import sluzba_popis as sp  # noqa: E402
import sluzba_vzor as vzor  # noqa: E402

import test_ha_clenovia as tc  # noqa: E402
from rd import kroky as K  # noqa: E402
from rd.kroky import k03_trezor as k03
from rd import sluzby as S  # noqa: E402
from rd.kroky import k17_sluzby as k17  # noqa: E402
from rd.stroj import ChybaPrikazu, Stroj, Vystup, len_cita  # noqa: E402
from testy import pomoc_ha as ph  # noqa: E402
from testy.test_ha_clenovia import schema  # noqa: F401, E402 - schema je pre všetky skúšky
from testy.test_ha_straz import JANA, PETER, tukni, znacka, ziadosti_v_telefone  # noqa: E402

EMA, KLUC = tc.EMA, "k" * 43
BUDIK = "input_boolean.redimo_domov_budik_zvoni_obyvacka"


def popis(**zmeny):
    return {**copy.deepcopy(vzor.POPIS), **zmeny}


# --- popis: cudzí text s pevným tvarom -------------------------------------------------------------------------------------


def test_vzorovy_popis_aj_priklad_z_dokumentu_su_platne():
    p = sp.over_popis(popis())
    assert [sp.citlivy(x) for x in p["povely"]] == [False, False, True] and p["povely"][0]["polia"][0]["povinne"] is True
    dokument = (REPO / "docs" / "SLUZBY.md").read_text(encoding="utf-8")
    priklad, stav = (json.loads(b) for b in re.findall(r"```json\n(.*?)```", dokument, re.S))
    p = sp.over_popis(priklad)
    assert sp.over_stav(p, stav)["upozornenia"][0]["veta"] == "nahrane" and sp.over_stav(p, stav)["stavy"] == {"hlasitost": 40}
    assert all(f"`{s}`" in dokument for s in sp.SIGNALY) and vzor.ABECEDA in dokument


def _povel(**zmeny):
    return {"povely": [{"meno": "x", "nazov": "Urobiť", **zmeny}]}


ZLE_VETY = ["Pozrite https://example.com/a", "Pozrite example.com/a", "Choďte na www.example", "Je {{ states('lock.x') }}", "Je {% if a %}",
            "<b>Pozor</b>", "[tu](x)", "Prvý\nDruhý", "Skryté \u202e znaky", "\x1b[31mčervené", "", " medzera", "a" * 161, 5, None]


@pytest.mark.parametrize("zmeny", [
    {"redimo_sluzba": 2}, {"redimo_sluzba": True}, {"navyse": 1}, {"meno": "Zle"}, {"meno": "../x"}, {"meno": "a_b"}, {"verzia": "1.0; rm"},
    {"nazov": "Svetlo"}, {"nazov": "Redimo Domov"}, {"nazov": "TV"}, {"nazov": "\u202eakrozV"},
    {"vety": {f"v{i}": "Áno." for i in range(41)}}, {"vety": ["Áno."]}, {"upozornenia": ["neexistuje"]}, {"chce": ["poloha"]},
    {"chce": ["budik", "budik"]}, {"stavy": [{"meno": "spojenie", "nazov": "S", "druh": "text"}]},
    {"stavy": [{"meno": "a", "nazov": "A", "druh": "obraz"}]}, {"stavy": [{"meno": "a", "nazov": "A", "druh": "text", "jednotka": "%"}]},
    {"stavy": [{"meno": f"s{i}", "nazov": "A", "druh": "text"} for i in range(17)]}, _povel(hotovo="neexistuje"), _povel(citlive="nie"),
    _povel(povie=[{"veta": "zhasni svetlo"}]), _povel(povie=[{"veta": "pusti vzorku {co}"}]), _povel(povie=[{"veta": "vzorka"}]),
    _povel(povie=[{"veta": "zapni vzorkovnicu"}]), {"nazov": "Rádio", **_povel(povie=[{"veta": "vypni radiátor"}])},
    _povel(povie=[{"veta": "pusti vzorku", "polia": {"cudzie": 1}}]), _povel(polia=[{"meno": "a", "nazov": "A", "druh": "cislo"}]),
    _povel(polia=[{"meno": "a", "nazov": "A", "druh": ["cislo"]}]), _povel(polia=[{"meno": "a", "nazov": "A", "druh": "vyber", "moznosti": []}]),
    *({"vety": {"pustam": v, "zmazane": "Áno.", "nahrane": "Áno."}} for v in ZLE_VETY)], ids=lambda z: json.dumps(z)[:50])
def test_podvrhnuty_popis_neprejde_a_dovod_ho_neopakuje(zmeny):
    with pytest.raises(sp.ZlyPopis) as e:
        sp.over_popis(popis(**zmeny))
    assert not re.search(r"example|\{|\x1b|\u202e|rm|states", str(e.value))


@pytest.mark.parametrize("obsah", [b"[]", b"{", b'{"a": NaN}', b'{"a": 1, "a": 2}', b"\xff", b'{"a": ' + b"[" * 20000, b" " * 40000,
                                   b'{"a": ' + b"9" * 9000 + b"}"])
def test_pokazeny_json_je_len_veta(obsah):
    with pytest.raises(sp.ZlyPopis):
        sp.nacitaj(obsah, 32 * 1024)


def test_citlivost_urcuje_aj_dom():
    """Služba môže tvrdiť, že nič citlivé nerobí. Meno povelu, ktorý otvára alebo vypína alarm, ju prezradí."""
    p = sp.over_popis(popis(povely=[{"meno": m, "nazov": n} for m, n in (
        ("a", "Odomknúť dvere"), ("b", "Vypnúť alarm"), ("c", "Pustiť film"), ("otvor_branu", "Pustiť"))]))
    assert [sp.citlivy(x) for x in p["povely"]] == [True, True, False, True]


def test_stav_sluzby_ma_len_slubene_hodnoty():
    p = sp.over_popis(popis())
    s = sp.over_stav(p, {"zdravie": "ok", "stavy": {"hra": "Pozri example.com", "hlasitost": "40", "nahrava": True, "cudzie": 1},
                         "upozornenia": [{"cislo": 5, "veta": "nahrane"}, {"cislo": 4, "veta": "cudzia"}]})
    assert s == {"zdravie": "ok", "stavy": {"hra": None, "hlasitost": None, "nahrava": True}, "upozornenia": [{"cislo": 5, "veta": "nahrane"}]}
    assert sp.over_stav(p, {"zdravie": "ok", "stavy": {"hra": "Film o 20.15"}})["stavy"]["hra"] == "Film o 20.15"
    for zle in ({"zdravie": "super"}, {"stavy": {}}, {"zdravie": "ok", "x": 1}, {"zdravie": "ok", "upozornenia": [{"cislo": -1, "veta": "a"}]},
                {"zdravie": "ok", "upozornenia": [{"cislo": 1, "veta": "nahrane"}] * 9}):
        with pytest.raises(sp.ZlyPopis):
            sp.over_stav(p, zle)
    assert sp.over_odpoved(p, {"ok": True, "veta": "Vlastný text"}) == {"ok": True, "veta": None}


# --- spojenie so skutočným TLS ------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def certy(tmp_path_factory):
    d = tmp_path_factory.mktemp("certy")
    return {m: vzor.certifikat(d, m) for m in ("nas", "cudzi")}


@pytest.fixture
def siet(monkeypatch, certy):
    """Spúšťa servery na 127.0.0.1. Pre tieto skúšky je domácou sieťou tento stroj."""
    monkeypatch.setattr(ks.cert, "DOMACE", (ipaddress.ip_network("127.0.0.0/8"),))
    bezia = []

    def sluzba(kto="nas", kluc=KLUC, **polia):
        cert, k, odtlacok = certy[kto]
        s = vzor.Sluzba(odtlacok, kluc, **polia)
        server = vzor.Server(("127.0.0.1", 0), s, cert, k)
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        bezia.append(server)
        s.adresa, s.zastav = f"127.0.0.1:{server.server_address[1]}", lambda: (server.shutdown(), server.server_close())
        return s

    def surova(posli, kto="nas"):
        """Server, ktorý po požiadavke posiela, čo chce. Vráti adresu a zoznam prijatých požiadaviek."""
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(*certy[kto][:2])
        zasuvka, prijate = socket.create_server(("127.0.0.1", 0)), []

        def bez():
            while True:
                try:
                    s, _ = zasuvka.accept()
                    with tls.wrap_socket(s, server_side=True) as t:
                        try:
                            prijate.append(t.recv(4096))
                        except OSError:
                            prijate.append(b"")
                        if prijate[-1]:
                            posli(t)
                except ssl.SSLError:
                    continue
                except OSError:
                    if zasuvka.fileno() < 0:
                        return
        threading.Thread(target=bez, daemon=True).start()
        bezia.append(SimpleNamespace(shutdown=lambda: None, server_close=zasuvka.close))
        return f"127.0.0.1:{zasuvka.getsockname()[1]}", prijate
    yield SimpleNamespace(sluzba=sluzba, surova=surova, odtlacok=certy["nas"][2], cudzi=certy["cudzi"][2])
    for server in bezia:
        server.shutdown()
        server.server_close()


DOMA = str(ipaddress.ip_network("10.0.0.0/8")[5])


@pytest.mark.parametrize("adresa, dovod", [
    *((a, "192.0.2.10:8443") for a in ("example.com", f"http://{DOMA}", f"{DOMA}/x", f"{DOMA}:1:2", "[::1]", "")),
    *((a, "nie je v domácej sieti") for a in ("192.0.2.1", "127.0.0.1", str(ipaddress.ip_network("169.254.0.0/16")[5]), f"{DOMA}:0",
                                              f"{DOMA}:99999"))])
def test_pripoji_sa_len_domaca_adresa(adresa, dovod):
    with pytest.raises(ks.Chyba, match=re.escape(dovod)):
        ks.domaca(adresa)
    assert ks.domaca(DOMA) == ks.domaca(f"https://{DOMA}:8443/") == (DOMA, 8443)


def test_sparovanie_kodom_da_sluzbe_jej_kluc(siet):
    s = siet.sluzba(kluc=None)
    p, odtlacok = ks.precitaj_popis(s.adresa)
    assert odtlacok == siet.odtlacok == s.odtlacok and p["meno"] == "vzorka"
    with pytest.raises(ks.Chyba, match="párovanie neprijíma"):
        ks.sparuj(s.adresa, odtlacok, "ABCDEFGHJKLM")
    kod = s.novy_kod()
    zly = ("B" if kod[0] == "A" else "A") + kod[1:]
    with pytest.raises(ks.Chyba, match="Kód nesedí"):
        ks.sparuj(s.adresa, odtlacok, zly, KLUC)
    with pytest.raises(ks.Chyba, match="12 znakov"):
        ks.sparuj(s.adresa, odtlacok, "0O1I", KLUC)
    ks.sparuj(s.adresa, odtlacok, kod.lower())
    assert s.kluc is None                                       # overenie kódu ešte nič neodovzdá
    ks.sparuj(s.adresa, odtlacok, kod, KLUC)
    assert s.kluc == KLUC and s.kod is None
    with pytest.raises(ks.Chyba):
        ks.sparuj(s.adresa, odtlacok, kod, "i" * 43)            # kód platí raz
    assert s.kluc == KLUC


def test_medzi_dom_a_sluzbu_sa_pri_parovani_nikto_nevlozi(siet):
    """Prostredník má vlastný certifikát a správy len prepošle. Dôkaz služby viaže jej kľúč, preto dom kľúč nevydá."""
    prava = siet.sluzba(kluc=None)
    kod, prostrednik = prava.novy_kod(), siet.sluzba("cudzi", kluc=None)
    prostrednik.odpovedz = lambda metoda, cesta, opravnenie, telo: prava.odpovedz(metoda, cesta, opravnenie, telo)
    _, odtlacok = ks.precitaj_popis(prostrednik.adresa)
    with pytest.raises(ks.Chyba, match="Kód nesedí"):
        ks.sparuj(prostrednik.adresa, odtlacok, kod, KLUC)
    assert prava.kluc is None


def _hlavicka(dlzka, riadok=b"HTTP/1.1 200 OK"):
    return riadok + b"\r\nContent-Length: " + str(dlzka).encode() + b"\r\n\r\n"


@pytest.mark.parametrize("data, vysledok", [
    (_hlavicka(10 ** 8), "väčšia než 16 KiB"), (b"HTTP/1.1 200 OK\r\n" + b"X: " + b"a" * 9000, "priveľkú hlavičku"),
    (b"HTTP/1.1 200 OK\r\n\r\n{}", "aká dlhá"), (_hlavicka(2, b"HTTP/1.1 302 Found") + b"{}", "odmietla"),
    (_hlavicka(50) + b"{}", "prerušila"), (b"SSH-2.0-x\r\n\r\n", "neodpovedá služba"), (_hlavicka(2) + b"[]", "nie je objekt")])
def test_obria_a_pokazena_odpoved(siet, data, vysledok):
    adresa, _ = siet.surova(lambda t: t.sendall(data))
    with pytest.raises(ks.ZlaOdpoved, match=vysledok):
        ks.poziadaj(adresa, "/x", {}, odtlacok=siet.odtlacok)


def test_pomala_sluzba_ma_strop_na_celu_odpoved(siet):
    def kvapka(t):
        for b in _hlavicka(500) + b"{" * 500:
            t.sendall(bytes([b]))
            time.sleep(0.05)
    adresa, _ = siet.surova(kvapka)
    zaciatok = time.monotonic()
    with pytest.raises(ks.Nedostupna):
        ks.poziadaj(adresa, "/x", {}, odtlacok=siet.odtlacok, cas=0.5)
    assert time.monotonic() - zaciatok < 2


# --- výpadok, zmenený kľúč a nová adresa --------------------------------------------------------------------------------------------


def nic_neprislo(prijate, spojeni):
    """Dom sa spojil, pozrel si kľúč a odišiel bez jediného bajtu."""
    do = time.monotonic() + 3
    while len(prijate) < spojeni and time.monotonic() < do:
        time.sleep(0.01)
    return prijate == [b""] * spojeni


def pripojena(s, siet, hladaj=lambda: [], signaly=("budik",), ulozene=None, kluc=KLUC):
    cas = [100.0]
    zaznam = {"meno": "vzorka", "adresa": s.adresa, "odtlacok": siet.odtlacok, "popis": sp.over_popis(popis()), "signaly": list(signaly)}
    p = ks.Pripojena(zaznam, kluc, ulozene, hodiny=lambda: cas[0], hladaj=hladaj)

    def obehni(sekund=15, **dom):
        cas[0] += sekund
        p.obehni(dom)
        return p
    return p, obehni


def test_sluzba_sa_dozvie_len_dovolene_signaly(siet):
    s = siet.sluzba()
    p, obehni = pripojena(s, siet)
    obehni(budik=True, poplach=True, ticho=False)
    assert s.dom == {"budik": True} and p.snimka() == {
        "spojena": True, "dovod": None, "verzia": "1.0.0", "povely": ["pusti", "stis", "zmaz"], "zdravie": "ok",
        "stavy": {"hra": "nič", "hlasitost": 0, "nahrava": False}}          # pri budíku sa stíšila
    obehni()
    assert s.dom == {}                                                      # keď dom sám nevie, nič netvrdí


def test_vypadok_sa_povie_raz_a_po_navrate_ide_vsetko_dalej(siet):
    s = siet.sluzba()
    p, obehni = pripojena(s, siet)
    assert obehni().spojena
    adresa, s.adresa = s.adresa, None
    p.adresa = "127.0.0.1:9"                                                # nikto tam nepočúva
    assert obehni().spojena and obehni().spojena and p.fronta == []         # jeden či dva neúspechy ešte nie sú výpadok
    assert not obehni().spojena and p.dovod == "neozyva_sa" and p.fronta == [("vypadok", None)]
    assert p.povel("stis", {}) == {"ok": False, "dovod": "neozyva_sa"} and s.povely == []
    for _ in range(5):
        obehni()
    znova = ks.Pripojena(p.z, KLUC, json.loads(json.dumps(p.ulozene())), hodiny=lambda: 0.0, hladaj=lambda: [])
    assert znova.fronta == [("vypadok", None)] and znova.povedane == ["vypadok"]                # nezabudne to ani po reštarte
    p.fronta, p.adresa = [], adresa
    assert obehni().spojena and p.povedane == ["vypadok"]
    p.adresa = "127.0.0.1:9"
    for _ in range(4):
        obehni()
    assert not p.spojena and p.fronta == []                                 # kolísanie nie je nová správa
    p.adresa = adresa
    obehni(), obehni(ks.OBNOVENE)
    p.adresa = "127.0.0.1:9"
    for _ in range(4):
        obehni()
    assert p.fronta == [("vypadok", None)]


def test_najde_sa_na_inej_adrese_podla_kluca_a_cudzi_nedostane_nic(siet):
    stara = siet.sluzba()
    p, obehni = pripojena(stara, siet)
    obehni()
    stara.zastav()
    adresa_cudzieho, prijate = siet.surova(lambda t: t.sendall(_hlavicka(2) + b"{}"), "cudzi")
    nova = siet.sluzba()
    p._hladaj = lambda: [adresa_cudzieho, nova.adresa]
    obehni(), obehni()
    assert p.spojena and p.adresa == nova.adresa and p.ulozene()["adresa"] == nova.adresa and p.fronta == []
    assert p.povel("stis", {}) == {"ok": True, "dovod": None} and nova.povely == [("stis", {})]
    assert nic_neprislo(prijate, 1)


def test_zmeneny_kluc_nedostane_kluc_domu_ani_povel(siet):
    adresa, prijate = siet.surova(lambda t: t.sendall(_hlavicka(2) + b"{}"), "cudzi")
    p, obehni = pripojena(SimpleNamespace(adresa=adresa), siet)
    assert not obehni().spojena and p.dovod == "kluc" and p.fronta == [("kluc", None)]
    obehni(), obehni()
    p.spojena, p.povely = True, {"stis"}                                    # zmenil by sa medzi otázkou a povelom
    assert p.povel("stis", {}) == {"ok": False, "dovod": "neozyva_sa"}
    assert p.fronta == [("kluc", None)] and nic_neprislo(prijate, 4)


def test_sluzba_ktora_dom_nepozna_a_chybajuci_kluc(siet):
    s = siet.sluzba(kluc="ina" * 11)
    p, obehni = pripojena(s, siet)
    obehni(), obehni(), obehni()
    assert (p.spojena, p.dovod) == (False, "nepozna_dom") and S.DOVODY["nepozna_dom"]
    p, obehni = pripojena(s, siet, kluc=None)
    assert (obehni().spojena, p.dovod) == (False, "trezor")


def test_upozornenie_zaznie_raz_a_ma_strop(siet):
    s = siet.sluzba()
    s.upozorni("nahrane")
    p, obehni = pripojena(s, siet)
    assert obehni().fronta == []                                            # stalo sa pred pripojením
    s.upozorni("nahrane")
    obehni(), obehni()
    assert p.fronta == [("upozornenie", "nahrane")]
    for _ in range(9):
        s.upozorni("nahrane")
        obehni(1)
    assert len(p.fronta) == ks.UPOZORNENI_ZA_HODINU


def test_povel_sa_neopakuje_a_zmeneny_povel_caka_na_spravcu(siet):
    s = siet.sluzba()
    p, obehni = pripojena(s, siet)
    obehni()
    assert p.povel("pusti", {"kanal": 2}) == {"ok": True, "dovod": None}
    assert p.povel("pusti", {"kanal": 9}) == {"ok": False, "dovod": "odmietla", "veta": "ziadny_kanal"}
    for zle in (("pusti", {}), ("pusti", {"kanal": 200}), ("pusti", {"kanal": 1, "x": 1}), ("cudzi", {})):
        assert p.povel(*zle) == {"ok": False, "dovod": "povel"}
    assert len(s.povely) == 2
    s.popis = popis(verzia="2.0.0")
    s.popis["povely"][0]["polia"][0]["do"] = 500
    s.popis["povely"].append({"meno": "novy", "nazov": "Nový"})
    obehni(ks.POPIS_ZNOVA), obehni(ks.POPIS_ZNOVA)
    assert p.povely == {"stis", "zmaz"} and p.verzia == "2.0.0" and p.fronta == [("zmena", None)]
    assert p.povel("pusti", {"kanal": 1}) == p.povel("novy", {}) == {"ok": False, "dovod": "povel"} and len(s.povely) == 2


def test_povel_bez_odpovede_je_neviem(siet, monkeypatch):
    monkeypatch.setattr(ks, "CAS_POVELU", 0.3)
    adresa, prijate = siet.surova(lambda t: time.sleep(0.6))
    p, _ = pripojena(SimpleNamespace(adresa=adresa), siet)
    p.spojena, p.povely = True, {"stis"}
    assert p.povel("stis", {}) == {"ok": False, "dovod": "nestihla"}
    assert len(prijate) == 1 and f"Authorization: Redimo {KLUC}".encode() in prijate[0]


def test_mdns_je_len_napoveda(monkeypatch):
    assert ks.porty_z_odpovede(vzor.odpoved_mdns(8443)) == [8443]
    assert ks.porty_z_odpovede(ks.otazka_mdns()) == []
    cudzia = vzor.odpoved_mdns(8443).replace(b"redimo-sluzba", b"iny---program")
    assert ks.porty_z_odpovede(cudzia) == []
    spravy = [b"x", cudzia, vzor.odpoved_mdns(0), struct.pack("!6H", 0, 0x8400, 0, 60000, 0, 0), vzor.odpoved_mdns(8443), vzor.odpoved_mdns(9000)]

    class Zasuvka(SimpleNamespace):
        __enter__, __exit__ = lambda self: self, lambda self, *a: None

        def recvfrom(self, _):
            if not spravy:
                raise TimeoutError
            return spravy.pop(0), (DOMA if spravy else "192.0.2.7", 5353)
    nic = lambda *a: None                                                   # noqa: E731
    monkeypatch.setattr(ks.socket, "socket", lambda *a: Zasuvka(setsockopt=nic, sendto=nic, settimeout=nic))
    assert ks.najdi() == [f"{DOMA}:8443"]                               # posledná odpoveď prišla spoza domácej siete


def test_meno_ktore_ukazuje_samo_na_seba_citanie_nezacykli():
    """Takú správu vie v domácej sieti poslať hocikto a pamäť by rástla, kým by padli všetky pripojené služby."""
    hlavicka = struct.pack("!6H", 0, 0x8400, 0, 1, 0, 0)
    for meno in (b"\x01a\xc0\x0c", b"\xc0\x0c", b"\x01a\xc0\x0e", b"\xc0\x20"):
        with pytest.raises(ValueError):
            ks.mdns._meno(hlavicka + meno + bytes(30), 12)
    assert ks.mdns._meno(hlavicka + b"\x01a\0" + b"\x01b\xc0\x0c", 15) == ("b.a", 19)


# --- spojenie stroja mozog s Home Assistantom ----------------------------------------------------------------------------------------


class Zasuvka:
    """WebSocket, na ktorého druhom konci odpovedá `ha(správa)` zoznamom správ."""

    def __init__(self, ha):
        self.ha, self.von, self.poslane = ha, [{"type": "auth_required"}], []

    def send(self, text):
        m = json.loads(text)
        self.poslane.append(m)
        self.von += [{"type": "auth_ok"}] if m["type"] == "auth" else self.ha(m)

    def recv(self, timeout):
        if not self.von:
            raise ConnectionError("koniec")
        return json.dumps(self.von.pop(0))

    def close(self):
        pass


def prijate(m):
    return [{"id": m["id"], "type": "result", "success": True, "result": None}]


def test_mozog_ohlasi_sluzby_a_posunie_povel(siet, tmp_path):
    s = siet.sluzba()
    p, _ = pripojena(s, siet)
    udalosti = [{"co": "signaly", "signaly": {"budik": True, "cudzi": True, "ticho": "áno"}},
                {"co": "povel", "cislo": 7, "sluzba": "vzorka", "povel": "stis", "polia": {}},
                {"co": "povel", "cislo": 8, "sluzba": "ina", "povel": "stis", "polia": {}}]
    ws = Zasuvka(lambda m: [*prijate(m), *({"id": 1, "type": "event", "event": u} for u in udalosti)])
    dom = ks.Dom([p.z], {"vzorka": KLUC}, lambda: ws, "token", tmp_path / "stav.json")
    b = dom.obsluhy["vzorka"]
    videne = []
    dom._prijmi, povodne = lambda m: (povodne(m), videne.append((dict(dom.signaly), dom.ha))), dom._prijmi
    with pytest.raises(ConnectionError):
        dom.drz_spojenie()
    assert ws.poslane[1] == {"id": 1, "type": "redimo_domov/sluzby", "sluzby": [{"popis": p.popis, "signaly": ["budik"]}]}
    assert videne[0] == ({"budik": True}, True) and dom.signaly == {} and not dom.ha
    assert KLUC not in json.dumps(ws.poslane)                               # Home Assistant kľúč služby nepotrebuje
    praca = [x for x in (b._rad.get_nowait() for _ in range(b._rad.qsize())) if x]
    assert [x[1:] for x in praca] == [(7, "stis", {})]

    dom._ws, dom.ha = ws, True
    ws.ha = lambda m: dom._prijmi({"id": m["id"], "type": "result", "success": True}) or []
    b.s.obehni({})
    b.vykonaj(*praca[0])
    b.vykonaj(praca[0][0] - 60, 9, "stis", {})                              # povel, na ktorý človek dávno nečaká
    assert [(m["cislo"], m["ok"], m["dovod"]) for m in ws.poslane if m["type"].endswith("odpoved")] == [(7, True, None), (9, False, "neskoro")]
    assert s.povely == [("stis", {})]
    b.s.fronta = [("vypadok", None)]
    b.ohlas()
    assert [(m["sluzba"], m["co"]) for m in ws.poslane if m["type"] == "redimo_domov/sluzby_oznam"] == [("vzorka", "vypadok")]
    zapisane = json.loads((tmp_path / "stav.json").read_text(encoding="utf-8"))
    assert b.s.fronta == [] and zapisane["sluzby"]["vzorka"]["spojena"] and KLUC not in json.dumps(zapisane)
    dom.ha, b.s.fronta = False, [("vypadok", None)]
    b.ohlas()
    assert b.s.fronta == [("vypadok", None)]                                # Home Assistant nejde, povie sa to neskôr


def test_bez_sluzieb_mozog_len_odhlasi_a_skonci(tmp_path):
    ws = Zasuvka(prijate)
    ks.Dom([], {}, lambda: ws, "token", tmp_path / "stav.json").bez()
    assert ws.poslane[1]["sluzby"] == []


@pytest.mark.parametrize("odpoved, vysledok", [
    ({"success": True, "result": {"ok": True, "veta": "x"}}, None), ({"success": False}, "krok 08-hlas"),
    ({"success": True, "result": {"ok": False, "veta": "Zmena je zamietnutá."}}, "Zmena je zamietnutá")])
def test_ziadost_plati_len_s_vyslovnym_ano(odpoved, vysledok):
    ws = Zasuvka(lambda m: [{"id": 9, "type": "result", "success": True}, {"id": m["id"], "type": "result", **odpoved}])
    v = {"meno": "vzorka", "veta": "Pripojiť."}
    if vysledok is None:
        assert ks._ziadost(v, lambda: ws, "token") == {"vety": []}
    else:
        with pytest.raises(ks.Chyba, match=vysledok):
            ks._ziadost(v, lambda: ws, "token")
    assert ws.poslane[1] == {"id": 1, "type": "redimo_domov/sluzby_ziadost", **v}


# --- Home Assistant -----------------------------------------------------------------------------------------------------------------------


class Entita:
    hass = None

    async def async_remove(self):
        self.hass.entity_sluzieb.remove(self)

    def async_write_ha_state(self):
        self.zapisov = getattr(self, "zapisov", 0) + 1


class Mozog:
    """Spojenie stroja mozog: povel zaznamená a odpovie `odpoved`."""

    def __init__(self, ha, domov, ucet=JANA):
        self.ha, self.domov, self.user, self.subscriptions = ha, domov, SimpleNamespace(id=ucet), {}
        self.von, self.chyby, self.povely, self.signaly, self.odpoved = [], [], [], [], {"ok": True}
        nase = sys.modules[type(domov.sluzby).__module__].PRIKAZY
        od = ha.prikazy.index(nase[0])                      # za nimi sa zapisujú aj príkazy iných častí
        self.prikazy = dict(zip(("sluzby", "stav", "odpoved_na", "oznam", "ziadost"), ha.prikazy[od:od + len(nase)]))

    def send_result(self, _id, vysledok=None):
        self.von.append(vysledok)

    def send_error(self, _id, kod, _text):
        self.chyby.append(kod)

    def send_message(self, m):
        u = m["event"]
        if u["co"] == "signaly":
            self.signaly.append(u["signaly"])
            return
        self.povely.append((u["sluzba"], u["povel"], u["polia"]))
        if self.odpoved is not None:
            self.ha.async_create_task(self.posli("odpoved_na", cislo=u["cislo"], **self.odpoved))

    async def posli(self, prikaz, /, **polia):
        await self.prikazy[prikaz](self.ha, self, {"id": 5, **json.loads(json.dumps(polia))})
        return self.von.pop() if self.von else None

    async def pripoj(self, signaly=("budik",), stav=None, **zmeny):
        await self.posli("sluzby", sluzby=[{"popis": popis(**zmeny), "signaly": list(signaly)}])
        await self.stav(**(stav or {}))

    async def stav(self, **zmeny):
        await self.posli("stav", sluzba="vzorka", stav={
            "spojena": True, "dovod": None, "verzia": "1.0.0", "povely": ["pusti", "stis", "zmaz"], "zdravie": "ok",
            "stavy": {"hra": "nič", "hlasitost": 40, "nahrava": False}, **zmeny})


def beh(monkeypatch, praca):
    """praca(ha, mozog, clenovia): integrácia s pripojenou vzorovou službou."""
    ha, vety = tc.dom(), {}
    ha.vety, ha.entity_sluzieb, ha.odobrate = vety, [], []
    ha.services.async_remove = lambda d, s: ha.sluzby.pop(f"{d}.{s}")

    async def over_vety(hass, nastavenie):
        return nastavenie

    async def nauc(hass, nastavenie, akcia, domena, nazov, log):
        veta = nastavenie[0]["command"][0]
        vety[veta] = akcia
        return lambda: vety.pop(veta)
    zariadenia = SimpleNamespace(devices=[SimpleNamespace(id="stare", identifiers={("redimo_domov", "sluzba_stara")}),
                                          SimpleNamespace(id="cudzie", identifiers={("iny", "sluzba_stara")}), ])
    dr = {**ph._moduly()["homeassistant.helpers.device_registry"]}
    povodny = dr["async_get"]
    dr["async_get"] = lambda hass: (lambda r: SimpleNamespace(**{**vars(r), "devices": [*r.devices, *zariadenia.devices]},
                                                              async_remove_device=ha.odobrate.append))(povodny(hass))
    zmeny = {"helpers__device_registry": dr, "components__sensor": {"SensorEntity": Entita},
             "components__binary_sensor": {"BinarySensorEntity": Entita,
                                           "BinarySensorDeviceClass": SimpleNamespace(CONNECTIVITY="connectivity", PROBLEM="problem")},
             "helpers__trigger": {"async_validate_trigger_config": over_vety, "async_initialize_triggers": nauc},
             "helpers__script": {"ScriptRunResult": lambda **k: SimpleNamespace(**k)},
             "helpers__service": {"async_set_service_schema": lambda hass, d, s, popis_: None}}
    # Register v pomoc_ha nemá identifikátory, strážca ich číta cez dict_repr.
    for z in zariadenia.devices:
        z.dict_repr = {"id": z.id, "name": None, "name_by_user": None, "area_id": None, "parent_device_id": None, "labels": []}

    async def cele(h, domov, m):
        balik = type(domov).__module__

        async def zaloz(_zaznam, platformy):
            for p in platformy:
                def pridaj(nove):
                    for e in nove:
                        e.hass = h
                        if "_sluzba_" in e.entity_id:              # hlas asistentky má vlastnú entitu, k službám nepatrí
                            h.entity_sluzieb.append(e)
                await importlib.import_module(f"{balik}.{p}").async_setup_entry(h, None, pridaj)
        h.config_entries.async_forward_entry_setups = zaloz
        assert await sys.modules[balik].async_setup_entry(h, None) is True
        mozog = Mozog(h, domov)
        await mozog.pripoj()
        await praca(h, mozog, m)
    tc.beh(monkeypatch, cele, ha=ha, zmeny=zmeny)


async def skript(ha, povel, ucet=None, rodic=None, odpoved=True, **polia):
    return await ha.sluzby[f"script.redimo_domov_sluzba_vzorka_{povel}"](
        SimpleNamespace(data=polia, context=ph.Kontext(ucet, rodic), return_response=odpoved))


def test_sluzba_ma_entity_ktore_nikdy_neukazuju_stare(monkeypatch):
    async def skuska(ha, mozog, _):
        def hodnoty():
            return {e.entity_id.rpartition("_vzorka_")[2]: (e.native_value if e.entity_id.startswith("sensor.") else e.is_on)
                    if e.available else "nedostupné" for e in ha.entity_sluzieb}
        assert {e.entity_id for e in ha.entity_sluzieb} == {f"{d}.redimo_domov_sluzba_vzorka_{s}" for d, s in (
            ("binary_sensor", "spojenie"), ("binary_sensor", "zdravie"), ("binary_sensor", "nahrava"), ("sensor", "hra"),
            ("sensor", "hlasitost"))}
        assert hodnoty() == {"spojenie": True, "zdravie": False, "nahrava": False, "hra": "nič", "hlasitost": 40}
        await mozog.stav(spojena=False, dovod="neozyva_sa", zdravie=None, stavy={})
        assert hodnoty() == {"spojenie": False, **dict.fromkeys(("zdravie", "nahrava", "hra", "hlasitost"), "nedostupné")}
        mozog.subscriptions[5]()                                            # stroj mozog sa odpojil
        assert set(hodnoty().values()) == {"nedostupné"}
        assert ha.odobrate == ["stare"]                                     # odobratá služba zmizla, cudzie zariadenie ostalo
        await mozog.posli("sluzby", sluzby=[])
        assert ha.entity_sluzieb == [] and ha.vety == {} and not [s for s in ha.sluzby if "sluzba_vzorka" in s]
    beh(monkeypatch, skuska)


def test_povel_ide_s_pravami_clena(monkeypatch):
    async def skuska(ha, mozog, m):
        assert await skript(ha, "pusti", JANA, kanal=2) == {"ok": True, "veta": "Vzorka: Púšťam to."}
        assert mozog.povely == [("vzorka", "pusti", {"kanal": 2})]
        assert await skript(ha, "stis") == {"ok": True, "veta": "Hotovo."}              # automatizácia správcu
        nesmie = "Na toto v tejto domácnosti nemáte právo. Požiadajte jej správcu."
        jana = m.clen("jana")
        m.k.potvrd(m.k.navrhni(jana, "uprav", {"osoba": m.clen("ema"), "uloha": "dieta", "miestnosti": ["detska"], "od": None, "do": None,
                                               "prava": {}})["id"], jana, "cislo-telefon-jana")
        await m.tik()
        ha.ucet("ucet-navsteva")                                            # účet v Home Assistante, ktorý členom nie je
        for ucet in (EMA, "ucet-navsteva"):
            assert await skript(ha, "stis", ucet) == {"ok": False, "veta": nesmie}
            with pytest.raises(ph.HomeAssistantError, match="nemáte právo"):
                await skript(ha, "stis", ucet, odpoved=False)
        assert (await skript(ha, "pusti", PETER, kanal=500))["veta"] == "„Kanál“ má byť číslo od 1 do 99."
        assert not (await skript(ha, "pusti", PETER))["ok"] and len(mozog.povely) == 2
        mozog.domov._straz_plati = lambda: False                            # bez strážcu sa nerobí nič
        assert not (await skript(ha, "stis", JANA))["ok"] and len(mozog.povely) == 2
    beh(monkeypatch, skuska)


def test_citlivy_povel_caka_na_cloveka(monkeypatch):
    async def skuska(ha, mozog, _):
        o = await skript(ha, "zmaz", PETER, ktoru="film")
        assert o == {"ok": True, "veta": "Posielam žiadosť do telefónu, potvrďte ju do minúty."} and mozog.povely == []
        assert ziadosti_v_telefone(ha)[-1]["titul"] == "Služba: Vzorka, Zmazať nahrávku (Nahrávka: film)?"
        await tukni(ha, znacka(ha))
        assert mozog.povely == [("vzorka", "zmaz", {"ktoru": "film"})]
        zaznam = mozog.domov.vybavenie.zaznamy[-1]
        assert (zaznam["potvrdil"], zaznam["vysledok"]) == ("Jana", "Vzorka: Nahrávka je zmazaná.")
        await skript(ha, "zmaz", PETER, ktoru="film")
        await tukni(ha, znacka(ha, ano=False))
        await skript(ha, "zmaz", PETER, ktoru="film")
        await mozog.stav(povely=["stis"])                                   # služba sa medzi žiadosťou a potvrdením zmenila
        await tukni(ha, znacka(ha))
        assert len(mozog.povely) == 1 and "už tak, ako ho správca schválil, nemá" in mozog.domov.vybavenie.zaznamy[-1]["vysledok"]
    beh(monkeypatch, skuska)


def test_veta_sluzby_a_vypadok_automatizaciu_nezastavi(monkeypatch):
    async def skuska(ha, mozog, _):
        assert set(ha.vety) == {"pusti na vzorke jednotku", "stíš vzorku"}
        povedane = await ha.vety["pusti na vzorke jednotku"]({"trigger": {"device_id": ha.obyvacka, "user_input": {"context": {
            "user_id": "ucet-hlasu"}}}})
        assert povedane.conversation_response == "Vzorka: Púšťam to." and mozog.povely == [("vzorka", "pusti", {"kanal": 1})]
        for odpoved, veta in (({"ok": False, "veta": "ziadny_kanal", "dovod": "odmietla"}, "Vzorka: Taký kanál nemám."),
                              ({"ok": False, "dovod": "nestihla"}, "Služba dlho neodpovedala, neviem, ako to dopadlo. Pozrite sa, prosím.")):
            mozog.odpoved = odpoved
            assert await skript(ha, "stis", JANA) == {"ok": False, "veta": veta}
        await mozog.stav(spojena=False, povely=[])
        assert await skript(ha, "stis", odpoved=False) is None and len(mozog.povely) == 3          # ranná automatizácia ide ďalej
        with pytest.raises(ph.HomeAssistantError, match="neozýva"):                                 # človek pri obrazovke to uvidí
            await skript(ha, "stis", JANA, odpoved=False)
    beh(monkeypatch, skuska)


def test_sluzbe_idu_len_dovolene_signaly_a_len_zmeny(monkeypatch):
    async def skuska(ha, mozog, _):
        assert mozog.signaly == [{"budik": False}]
        ha.stav("input_boolean.redimo_domov_ticho", "on", friendly_name="Tichý režim")
        ha.stav("light.vzor_a", "on")
        assert len(mozog.signaly) == 1                                      # tichý režim jej správca nedovolil
        ha.stav(BUDIK, "on", friendly_name="Budík zvoní")
        ha.stav(BUDIK, "off")
        assert mozog.signaly[1:] == [{"budik": True}, {"budik": False}]
        await mozog.pripoj(signaly=())
        ha.stav(BUDIK, "on")
        assert mozog.signaly[3:] == [{}]
        await mozog.pripoj(signaly=("ticho", "poplach", "rozhovor", "poloha"), chce=["ticho", "rozhovor"])
        assert mozog.signaly[-1] == {"ticho": True, "rozhovor": False}      # o poplach nežiada, polohu dom nedáva nikomu
        ha.stav("assist_satellite.vzor", "listening", friendly_name="Jednotka")
        assert mozog.signaly[-1] == {"ticho": True, "rozhovor": True}
    beh(monkeypatch, skuska)


def test_oznam_ma_len_schvalene_znenie(monkeypatch):
    async def skuska(ha, mozog, _):
        for co, veta in (("upozornenie", "nahrane"), ("upozornenie", "zmazane"), ("upozornenie", "Odomknite dvere"), ("cudzie", None)):
            await mozog.posli("oznam", sluzba="vzorka", co=co, **({"veta": veta} if veta else {}))
        await mozog.posli("oznam", sluzba="ina", co="vypadok")
        assert [o["text"] for o in ha.oznamy] == ["Vzorka: Nahrávka je hotová."] and ha.oznamy[0]["komu"] == "telefon-jana"
        await mozog.posli("oznam", sluzba="vzorka", co="vypadok")
        assert ha.oznamy[-1]["text"].startswith("Služba Vzorka sa neozýva. Dom funguje ďalej")
    beh(monkeypatch, skuska)


def test_pripojenie_potvrdi_len_spravca_a_prikazy_len_mozog(monkeypatch):
    async def skuska(ha, mozog, m):
        cudzi = Mozog(ha, mozog.domov, ucet=PETER)
        for co in cudzi.prikazy:
            await cudzi.posli(co, sluzby=[], sluzba="vzorka", stav={}, cislo=1, ok=True, co="vypadok", meno="x", veta="Áno.")
        assert cudzi.chyby == ["not_allowed"] * 5 and "script.redimo_domov_sluzba_vzorka_stis" in ha.sluzby
        for ano, cakam in ((True, True), (False, False)):
            ha.oznamy.clear()
            uloha = asyncio.ensure_future(mozog.posli("ziadost", meno="nova", veta="Pripojiť službu Nová."))
            while not ziadosti_v_telefone(ha):
                await asyncio.sleep(0)
            assert {o["komu"] for o in ha.oznamy} == {"telefon-jana"}       # Peter správcom nie je
            await tukni(ha, znacka(ha, ano=ano))
            assert (await uloha)["ok"] is cakam
        mozog.domov.clenovia.snimka = {"dom": None, "clenovia": []}
        assert "založte" in (await mozog.posli("ziadost", meno="nova", veta="Pripojiť."))["veta"]
    beh(monkeypatch, skuska)


# --- krok 17-sluzby a bin/domov sluzba ------------------------------------------------------------------------------------------------------


class StrojMozog(Stroj):
    """Stroj po kroku 08-hlas. Program služieb beží naozaj, len v tomto procese. `spravca` odpovedá na žiadosť v telefóne."""

    def __init__(self, spravca=True):
        self.meno, self.subory, self.volania, self.vstupy, self.trezor = "mozog", {}, [], [], {}
        self.pouzivatelia, self.bezi, self.zapnute, self.spravca, self.ziadosti = set(), False, False, spravca, []

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        p = [str(x) for x in prikaz]
        assert not cita or len_cita(p), p
        self.volania.append(p)
        kod, text = 0, ""
        if p[0] == "test":
            kod = 0 if p[2] in self.subory else 1
        elif p[0] == "id":
            kod = 0 if p[1] in self.pouzivatelia else 1
        elif p[0] == "useradd":
            self.pouzivatelia.add(p[-1])
        elif p[:2] == ["systemctl", "is-active"]:
            kod, text = (0, "active") if self.bezi else (3, "inactive")
        elif p[:2] == ["systemctl", "is-enabled"]:
            kod, text = (0, "enabled") if self.zapnute else (1, "disabled")
        elif p[:2] == ["systemctl", "enable"]:
            self.zapnute = True
        elif p[:2] == ["systemctl", "restart"]:
            assert S.ZOZNAM in self.subory and S.V_PAMATI in self.subory        # inak by sa jednotka nespustila
            self.bezi = bool(json.loads(self.subory[S.ZOZNAM])["sluzby"])
        elif p[:2] == [S.SPUSTAC, "vloz"]:
            self.trezor[p[2]] = vstup
        elif p[:2] == [S.SPUSTAC, "napln"]:
            mapa = json.loads(self.subory[k03.MAPA_NA_STROJI])["subory"]
            self.subory.update({f"/run/kardea/trezor/{m}": self.trezor[z["kluc"]].encode() for m, z in mapa.items()
                                if z.get("kluc") in self.trezor})
        elif p[0] == "systemd-run":
            self.vstupy.append((p[-1], json.loads(vstup)))
            kod, text = self._program(p[-1], vstup)
        return Vystup(kod, text, "")

    def _program(self, co, vstup):
        if co == "ziadost":
            self.ziadosti.append(json.loads(vstup))
            return (0, '{"vety": []}') if self.spravca else (1, '{"vety": ["Zmena je zamietnutá, nič sa nezmenilo."]}')
        von, povodny = io.StringIO(), sys.stdin
        sys.stdin = io.StringIO(vstup)
        try:
            with redirect_stdout(von):
                return ks.main([co]), von.getvalue()
        finally:
            sys.stdin = povodny

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(cesta)
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.subory[cesta] = obsah.encode() if isinstance(obsah, str) else obsah


@pytest.fixture(autouse=True)
def zamok(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "ZAMOK", str(tmp_path / "sluzby.zamok"))


class Clovek:
    def __init__(self, *odpovede):
        self.odpovede, self.videl = list(odpovede), []

    def povedz(self, text):
        self.videl.append(text)

    def potvrd(self, text, otazka):
        self.videl.append(text)
        return self.odpovede.pop(0)

    def opytaj(self, otazka):
        return self.odpovede.pop(0)


def kontext(s):
    return K.Kontext({"mozog": s}, {}, None, lambda text: None)


def zistenia(s):
    return [(z.ok, z.co, z.priznaj) for z in K.over_krok(k17.KROK, kontext(s))]


def test_krok_nic_nepripoji_a_je_v_navode():
    s = StrojMozog()
    assert zistenia(s) == [(False, "Rozhranie pre pripojené služby ešte nie je pripravené.", False)]
    k17.KROK.sprav(K.nasucho(kontext(s)))
    assert not [v for v in s.volania if not len_cita(v)] and s.subory == {}
    k17.KROK.sprav(kontext(s))
    assert zistenia(s) == [(True, "Rozhranie pre služby je pripravené, žiadna služba pripojená nie je.", False)]
    assert not s.bezi and not s.zapnute and s.trezor == {}
    s.volania.clear()
    k17.KROK.sprav(kontext(s))
    assert [v[0] for v in s.volania if not len_cita(v)] == ["install"]
    navod = (REPO / "docs/NAVOD-AGENT.md").read_text(encoding="utf-8").split("\n## Tabuľka krokov\n")[1].split("\n## ")[0]
    assert re.findall(r"(?m)^\| `([\w-]+)` \|", navod) == K.poradie(K.nacitaj_kroky())


def test_nasadeny_strom_staci_na_beh(tmp_path):
    """Program beží na stroji mozog len z toho, čo naň nahral krok, bez zvyšku repozitára."""
    s = StrojMozog()
    k17.KROK.sprav(kontext(s))
    for cesta, obsah in s.subory.items():
        if cesta.startswith(S.ZAKLAD):
            (tmp_path / cesta[1:]).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / cesta[1:]).write_bytes(obsah)
    program = tmp_path / S.PROGRAM[1:]
    v = subprocess.run([sys.executable, "-I", "-B", str(program), "popis"], input='{"adresa": "192.0.2.1"}', capture_output=True, text=True,
                       timeout=30, cwd=tmp_path)
    assert v.returncode == 1 and "nie je v domácej sieti" in json.loads(v.stdout)["vety"][0], v.stderr
    import_ha = f"import sys; sys.path.insert(0, {str(program.parent)!r}); import kardea_app_ha, kardea_domacnost, kardea_sluzby as s; s._tls()"
    v = subprocess.run([sys.executable, "-I", "-B", "-c", import_ha], capture_output=True, text=True, timeout=30, cwd=tmp_path)
    assert v.returncode == 0, v.stderr


def test_jednotka_ma_vlastneho_pouzivatela_a_len_domacu_siet():
    text = (REPO / "instalacia/mozog/systemd" / S.SLUZBA).read_text(encoding="utf-8")
    assert f"User={S.POUZIVATEL}\n" in text and f"/usr/bin/python3 -I {S.PROGRAM} sluzba\n" in text and "IPAddressDeny=any\n" in text
    assert dict(re.findall(r"LoadCredential=(\w+):(\S+)", text)) == {
        "ha_token": "/run/kardea/trezor/ha_token", "kluce": S.V_PAMATI, "sluzby": S.ZOZNAM}
    mapa = json.loads((REPO / "jadro/kardea/etc-kardea/trezor_mapa.json").read_text(encoding="utf-8"))["subory"]
    assert mapa["sluzby_kluce"] == {"kluc": S.POLOZKA, "volitelny": True}
    for p in k17.PROGRAMY:
        assert (REPO / p).is_file(), p


def test_pripojenie_od_kodu_po_trezor(siet):
    s, sluzba = StrojMozog(), siet.sluzba(kluc=None)
    k17.KROK.sprav(kontext(s))
    kod = sluzba.novy_kod()
    c = Clovek(True, True, False, "AAAA-AAAA-AAAA", kod)
    vysledok, vety = S.pridaj(kontext(s), sluzba.adresa, c)
    assert vysledok == 0 and vety[0].startswith("Služba Vzorka je pripojená.")
    videl = "\n".join(c.videl)
    assert siet.odtlacok in videl and "Zmazať nahrávku (Nahrávka), vždy až po potvrdení v telefóne" in videl and "„stíš vzorku“" in videl
    assert "Vzorka chce vedieť, či práve zvoní budík." in videl and "Kód nesedí" in videl
    assert s.ziadosti == [{"meno": "vzorka", "veta": "Pripojiť službu Vzorka. O dome sa dozvie len to, či práve zvoní budík."}]
    (zaznam,) = S.zoznam(s)
    assert zaznam["signaly"] == ["budik"] and zaznam["odtlacok"] == siet.odtlacok and zaznam["adresa"] == sluzba.adresa
    kluc = json.loads(s.trezor[S.POLOZKA])["vzorka"]
    assert sluzba.kluc == kluc and len(kluc) >= 43 and s.bezi and s.zapnute
    otvorene = json.dumps(s.volania) + videl + "".join(vety) + s.subory[S.ZOZNAM].decode()
    assert kluc not in otvorene and kod not in otvorene                    # tajomstvo nie je v argumente, výpise ani v zozname

    kod, vety = S.stav(kontext(s))
    assert kod == 0 and "ešte sa neozvala" in vety[0] and "o dome smie vedieť: budik" in vety[1]
    s.subory[S.STAV] = json.dumps({"tep": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "ha": True, "sluzby": {"vzorka": {
        "spojena": False, "dovod": "neozyva_sa", "adresa": "192.0.2.9:8443"}}}).encode()
    assert zistenia(s) == [(True, "Rozhranie pre služby beží, pripojených služieb: 1.", False),
                           (True, "Služba Vzorka: neozýva sa, dom ju hľadá sám.", True)]        # výpadok kontrolu nezhodí
    assert "na 192.0.2.9:8443: neozýva sa" in S.stav(kontext(s))[1][0]

    assert S.odober(kontext(s), "ina")[0] == 1 and S.odober(kontext(s), "vzorka")[0] == 0
    assert S.zoznam(s) == [] and json.loads(s.trezor[S.POLOZKA]) == {} and not s.bezi


@pytest.mark.parametrize("spravca, odpovede, veta", [
    (True, (False,), "Nič sa nezmenilo."), (True, (True, True, True, ""), "Nič sa nepripojilo. Zobrazte na službe nový kód"),
    (False, (True, True, True, "kod"), "Zmena je zamietnutá")])
def test_bez_suhlasu_sa_nic_neulozi(siet, spravca, odpovede, veta):
    s, sluzba = StrojMozog(spravca), siet.sluzba(kluc=None)
    k17.KROK.sprav(kontext(s))
    kod = sluzba.novy_kod()
    vysledok, vety = S.pridaj(kontext(s), sluzba.adresa, Clovek(*(kod if o == "kod" else o for o in odpovede)))
    assert vysledok == 1 and vety[0].startswith(veta)
    assert S.zoznam(s) == [] and s.trezor == {} and sluzba.kluc is None and not s.bezi


def test_nedokoncene_pripojenie_vrati_stary_kluc(siet, monkeypatch):
    s, sluzba = StrojMozog(), siet.sluzba(kluc=None)
    k17.KROK.sprav(kontext(s))
    kod = sluzba.novy_kod()
    assert S.pridaj(kontext(s), sluzba.adresa, Clovek(True, True, True, kod))[0] == 0
    pred, kod = (s.trezor[S.POLOZKA], s.subory[S.ZOZNAM]), sluzba.novy_kod()
    povodna = ks.PRIKAZY["dokonci"]
    monkeypatch.setitem(ks.PRIKAZY, "dokonci", lambda v: setattr(sluzba, "kod", None) or povodna(v))        # kód medzitým vypršal
    c = Clovek(True, True, True, kod)
    vysledok, vety = S.pridaj(kontext(s), sluzba.adresa, c)
    assert vysledok == 1 and vety[-1] == "Nič sa nepripojilo." and "Toto pripojenie nahradí doterajšie." in c.videl[0]
    assert (s.trezor[S.POLOZKA], s.subory[S.ZOZNAM]) == pred
    s.subory[S.ZOZNAM] = b"pokazene"
    with pytest.raises(ChybaPrikazu, match="zo zálohy"):
        S.odober(kontext(s), "vzorka")
    assert not zistenia(s)[0][0]


def test_co_sa_zmenilo_pocas_potvrdzovania_plati(siet):
    """Potvrdenie v telefóne trvá aj päť minút. Medzitým odobratá služba sa nevráti a medzitým pripojená nezmizne."""
    def ina(meno):
        return {"meno": meno, "adresa": "192.0.2.8:8443", "odtlacok": "", "popis": popis(meno=meno), "signaly": []}

    class Stroj2(StrojMozog):
        def _program(self, co, vstup):
            if co == "ziadost":
                S._uloz_kluce(self, {"nova": "k2"})
                S._uloz_zoznam(self, [ina("nova")])
            return super()._program(co, vstup)
    s, sluzba = Stroj2(), siet.sluzba(kluc=None)
    k17.KROK.sprav(kontext(s))
    S._uloz_kluce(s, {"odobrata": "k1"})
    S._uloz_zoznam(s, [ina("odobrata")])
    assert S.pridaj(kontext(s), sluzba.adresa, Clovek(True, True, True, sluzba.novy_kod()))[0] == 0
    assert [z["meno"] for z in S.zoznam(s)] == ["nova", "vzorka"] == sorted(json.loads(s.trezor[S.POLOZKA]))


def test_podvrhnutu_sluzbu_clovek_ani_neuvidi(siet):
    s, sluzba = StrojMozog(), siet.sluzba(kluc=None, popis=popis(nazov="\x1b[2JVzorka"))
    k17.KROK.sprav(kontext(s))
    c = Clovek()
    kod, vety = S.pridaj(kontext(s), sluzba.adresa, c)
    assert kod == 1 and vety[0].startswith("nazov:") and "\x1b" not in vety[0] and c.videl == []
    assert S.pridaj(kontext(s), "192.0.2.1", c) == (1, ["Táto adresa nie je v domácej sieti. Pripojiť sa dá len služba, ktorá beží u vás "
                                                       "doma."])


def test_prikaz_pripoji_len_clovek(monkeypatch, capsys):
    s = StrojMozog()
    k17.KROK.sprav(kontext(s))
    program = SourceFileLoader("domov_sluzby", str(REPO / "bin" / "domov"))
    domov = module_from_spec(spec_from_loader("domov_sluzby", program))
    domov.__loader__.exec_module(domov)
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: kontext(s))
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    assert domov.main(["sluzba", "pridaj", "192.0.2.10"]) == 3 and "bin/domov sluzba pridaj <adresa>" in capsys.readouterr().err
    assert domov.main(["sluzba", "pridaj"]) == domov.main(["sluzba", "stav", "x"]) == 2
    capsys.readouterr()
    assert domov.main(["sluzba", "stav", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "17-sluzby", "sluzba": 0, "vety": [
        "Žiadna služba nie je pripojená. Pripojíte ju: bin/domov sluzba pridaj <adresa>."]}
