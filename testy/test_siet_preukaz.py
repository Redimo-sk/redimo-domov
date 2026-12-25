"""Testy pre jadro/siet/preukaz.py a jadro/siet/podpisovac.py. Kľúče sú len na skúšku."""

import os
import socket
import threading

import pytest

from test_siet_zapis import CAS, h32, hexa, kod, par, sol, telo, tri, vydany

from siet import clenstvo as cl
from siet import podpisovac as po
from siet import preukaz as pr
from siet import zapis
from siet.zapis import ChybaSiete, proto

X = {k: v.jwk["x"] for k, v in tri("a").items()}


def odmietne(dovod, volanie, *args, **kw):
    with pytest.raises(ChybaSiete) as e:
        volanie(*args, **kw)
    assert e.value.dovod == dovod
    return e.value


# --- žiadosť a preukaz --------------------------------------------------------------------------------


def test_ziadost_dokazuje_vsetky_tri_kluce():
    z = pr.ziadost(tri("a"), sol("vyzva"))
    pr.over_ziadost(z, sol("vyzva"))
    odmietne("vyzva", pr.over_ziadost, z, sol("ina"))
    for k in pr.TRI_KLUCE:
        zle = {**z, "podpisy": {**z["podpisy"], k: z["podpisy"]["sietovy" if k != "sietovy" else "podpisovy"]}}
        odmietne("podpis", pr.over_ziadost, zle, sol("vyzva"))
    dva = {**tri("a"), "sietovy": tri("a")["podpisovy"]}     # služba siete by poznala podpisový kľúč
    odmietne("kluce", pr.over_ziadost, pr.ziadost(dva, sol("vyzva")), sol("vyzva"))
    odmietne("tvar", pr.over_ziadost, {**z, "navyse": 1}, sol("vyzva"))


def test_ziadost_o_dalsiu_seriu_musi_patrit_uzlu():
    z = pr.ziadost(tri("a"), sol("vyzva"), uzol=kod("a"))
    udaje = {"od_uzavierky": 1, "plati_do": "2028-01-10"}
    assert pr.vydaj(z, uzol=kod("a"), seria=2, **udaje)["hlas"] is False
    odmietne("uzol", pr.vydaj, z, uzol=kod("b"), seria=2, **udaje)
    odmietne("uzol", pr.vydaj, z, uzol=kod("a"), seria=1, **udaje)


def test_podpis_vydavatela_a_vacsina_rady():
    p = vydany("a")
    pr.skontroluj(p)
    assert pr.podpisal(p, par("pracovny").jwk["x"])
    assert not pr.podpisal({**p, "hlas": False}, par("pracovny").jwk["x"])
    rada = [par(f"clen{i}").jwk["x"] for i in range(4)]
    assert not pr.podpisala_vacsina(vydany("a", podpisy=("clen0", "clen1")), rada)
    assert not pr.podpisala_vacsina(vydany("a", podpisy=("clen0", "clen0", "clen1")), rada)
    assert pr.podpisala_vacsina(vydany("a", podpisy=("clen0", "clen1", "clen2")), rada)
    assert not pr.podpisala_vacsina(vydany("a", podpisy=("clen0", "clen1")), rada[:2])


@pytest.mark.parametrize("podpisy, dovod", [
    (("pracovny",), "vymena"), (("pracovny", "a-podpisovy-2"), "vymena"),
    (("pracovny", "a-podpisovy"), None), (("pracovny", "a-obnovovaci"), None)])
def test_vymena_klucov_potrebuje_stary_alebo_obnovovaci_kluc(podpisy, dovod):
    novy = vydany("a", seria=2, od=5, podpisy=podpisy)
    if dovod:
        odmietne(dovod, pr.nadvazuje, vydany("a"), novy)
    else:
        pr.nadvazuje(vydany("a"), novy)


def test_nadvaznost_serii():
    pr.nadvazuje(vydany("a"), vydany("a", seria=2, kluce=tri("a")))     # obnova bez výmeny stačí centrále
    cudzi = {**tri("a"), "obnovovaci": par("b-obnovovaci")}
    odmietne("seria", pr.nadvazuje, vydany("a"), vydany("a", seria=2, kluce=cudzi))
    odmietne("seria", pr.nadvazuje, vydany("a"), vydany("a", seria=3, kluce=tri("a")))
    odmietne("seria", pr.nadvazuje, vydany("a", od=5), vydany("a", seria=2, od=4, kluce=tri("a")))


def test_platnost_sa_rata_k_uzavierke():
    p1, p2 = vydany("a", od=5), vydany("a", seria=2, od=9)
    def seria(n, den="2027-06-01", ticho=False, zrusenia=()):
        p = pr.platny([p2, p1], zrusenia, n, den, ticho)
        return p and p["seria"]
    assert [seria(n) for n in (4, 5, 8, 9)] == [None, 1, 1, 2]
    assert (seria(9, "2028-01-10"), seria(9, "2028-01-11")) == (2, None)
    assert (seria(9, "2029-01-10", True), seria(9, "2029-01-11", True)) == (2, None)    # počas ticha +12 mesiacov
    zrusene = [{"seria": 1, "od_uzavierky": 7}]
    assert [seria(n, zrusenia=zrusene) for n in (6, 7, 9)] == [1, None, 2]
    assert pr.posun_mesiace("2028-02-29", 12) == "2029-02-28" and pr.posun_mesiace("2027-01-31", -2) == "2026-11-30"


def test_pracovny_kluc_centraly_vymeni_len_hlavny():
    def pov(seria, od, stare, kluc="hlavny"):
        return pr.poverenie(par(kluc), uzol=kod("centrala"), pracovny=par(f"prac{seria}").jwk["x"],
                            seria=seria, od_uzavierky=od, stare_plati=stare)
    pr.over_poverenie(pov(1, 0, True), par("hlavny").jwk["x"])
    odmietne("podpis", pr.over_poverenie, pov(1, 0, True, "pracovny"), par("hlavny").jwk["x"])
    odmietne("podpis", pr.over_poverenie, {**pov(1, 0, True), "od_uzavierky": 1}, par("hlavny").jwk["x"])
    bezna, zneuzity = [pov(1, 0, True), pov(2, 10, True)], [pov(1, 0, True), pov(2, 10, False)]
    k1, k2 = par("prac1").jwk["x"], par("prac2").jwk["x"]
    assert [pr.vydavatel(bezna, od, 20) for od in (3, 10)] == [k1, k2]
    assert [pr.vydavatel(zneuzity, 3, n) for n in (9, 10)] == [k1, None]


def test_pokyn_nesie_len_znacku_a_plati_len_svoj_kluc():
    p = pr.odchod(par("a-obnovovaci"), uzol=kod("a"), obnovovaci=X["obnovovaci"], uzavierka=5)
    pr.skontroluj_pokyn(p)
    assert pr.over_pokyn(p, X["obnovovaci"]) and not pr.over_pokyn(p, X["podpisovy"])
    assert not pr.over_pokyn({**p, "uzavierka": 6}, X["obnovovaci"])
    assert kod("a") not in str(p) and X["obnovovaci"] not in str(p)
    assert pr.znacka(kod("a"), X["obnovovaci"]) != pr.znacka(kod("b"), X["obnovovaci"])
    odmietne("tvar", pr.skontroluj_pokyn, {**p, "uzol": kod("a")})


# --- podpisovač ----------------------------------------------------------------------------------------------


@pytest.fixture
def stav(tmp_path):
    return tmp_path / "podpisovac"


def hlavicka(druh, t, cislo=1, kluc="a-podpisovy", **zmeny):
    return {**zapis.hlavicka(druh, t, uzol=kod("a"), kid=par(kluc).kid, cislo=cislo,
                             predosly=None if cislo == 1 else hexa("predosly"), uzavierka=(1, hexa("u")),
                             cas=CAS), **zmeny}


def test_bez_schvalenia_sa_nepodpise_nic(stav):
    p = po.Podpisovac(par("a-podpisovy"), stav)
    for druh in zapis.DRUHY:
        odmietne("schvalenie", p.podpis, hlavicka(druh, telo(druh)), telo(druh))
    assert p._jeden("SELECT COUNT(*) FROM podpisane") == (0,)
    p.schval("poznatok", telo("poznatok"))
    ine = telo("poznatok", text="Stačí znížiť prietok na polovicu.")
    odmietne("schvalenie", p.podpis, hlavicka("poznatok", ine), ine)
    odmietne("schvalenie", p.podpis, hlavicka("odporucanie", telo("poznatok")), telo("poznatok"))
    z = p.podpis(hlavicka("poznatok", telo("poznatok")), telo("poznatok"))
    assert zapis.over_zapis(z, X["podpisovy"]) and (stav.stat().st_mode & 0o777) == 0o600


def test_schvalenie_plati_na_jeden_zapis(stav):
    p, t = po.Podpisovac(par("a-podpisovy"), stav), telo("sprava")
    p.schval("sprava", t)
    z = p.podpis(hlavicka("sprava", t), t)
    p.schval("sprava", t)       # opakované ťuknutie nie je druhé schválenie
    odmietne("schvalenie", p.podpis, hlavicka("sprava", t, 2), t)
    assert p.podpis(hlavicka("sprava", t), t) == z


@pytest.mark.parametrize("druh, zmena, iny_zapis", [
    ("sprava", {"text": "Iný text."}, 1),                       # to isté číslo zápisu
    ("hlas", {"hlas": "ano", "dovod": None}, 2),                # to isté hlasovanie
    ("hlas", {"navrh": hexa("navrh 2")}, 2),                    # iný z návrhov, ktoré sa vylučujú
    ("uzavierka", {"listov": 7}, 2)])                           # to isté číslo uzávierky
def test_na_jedno_cislo_sa_ani_po_restarte_nepodpise_dvakrat(stav, druh, zmena, iny_zapis):
    def schvaleny(t):
        p = po.Podpisovac(par("a-podpisovy"), stav)     # zakaždým nový proces nad tým istým záznamom
        p.dovol_uzavierky(1) if druh == "uzavierka" else p.schval(druh, t)
        return p
    prve, druhe = telo(druh), telo(druh, **zmena)
    z = schvaleny(prve).podpis(hlavicka(druh, prve), prve)
    chyba = odmietne("cislo", schvaleny(druhe).podpis, hlavicka(druh, druhe, iny_zapis), druhe)
    assert chyba.podpisana == z         # služba siete po páde dostane, čo už podpísané bolo
    assert schvaleny(prve).podpis(hlavicka(druh, prve), prve) == z


def test_zaznam_vznikne_skor_nez_podpis(stav, monkeypatch):
    p, t = po.Podpisovac(par("a-podpisovy"), stav), telo("sprava")
    p.schval("sprava", t)

    def vypadok(*_):
        raise OSError("vypadol prúd")
    with monkeypatch.context() as m:
        m.setattr(zapis, "podpis_zapis", vypadok)
        with pytest.raises(OSError):
            p.podpis(hlavicka("sprava", t), t)
    ine = telo("sprava", text="Iný text.")
    p = po.Podpisovac(par("a-podpisovy"), stav)
    p.schval("sprava", ine)
    odmietne("cislo", p.podpis, hlavicka("sprava", ine), ine)


def test_uzavierky_len_po_dovolene_cislo(stav):
    p, t2 = po.Podpisovac(par("a-podpisovy"), stav), telo("uzavierka", cislo=2, predosla=hexa("u"))
    odmietne("druh", p.schval, "uzavierka", t2)
    p.dovol_uzavierky(1)
    odmietne("schvalenie", p.podpis, hlavicka("uzavierka", t2), t2)
    p.dovol_uzavierky(2)
    assert p.podpis(hlavicka("uzavierka", t2), t2)["sig"]


@pytest.mark.parametrize("zmeny, t, dovod", [
    ({"kid": par("b-podpisovy").kid}, telo("sprava"), "kluc"), ({"v": 2}, telo("sprava"), "verzia"),
    ({}, telo("sprava", text="Iné."), "telo"), ({"sig": "x"}, telo("sprava"), "tvar"),
    ({"cislo": 0}, telo("sprava"), "tvar")])
def test_podpisovac_odmietne_co_nesedi(stav, zmeny, t, dovod):
    p = po.Podpisovac(par("a-podpisovy"), stav)
    p.schval("sprava", telo("sprava"))
    odmietne(dovod, p.podpis, hlavicka("sprava", telo("sprava"), **zmeny), t)


@pytest.fixture
def soket(tmp_path, stav):
    return _sluzba_na_sokete(tmp_path, lambda *uid: po.Sluzba(po.Podpisovac(par("a-podpisovy"), stav), *uid))


@pytest.fixture
def soket_domu(tmp_path):
    """Podpisovač v dome, ktorý sieť domácností nemá: len s kľúčmi domu."""
    return _sluzba_na_sokete(tmp_path, lambda *uid: po.Sluzba(None, *uid, po.KluceDomu(h32("trezor domu"))))


def _sluzba_na_sokete(tmp_path, nova):
    """Služba so skutočným soketom. `uid` určí, za koho systém považuje používateľa testu."""
    def spusti(uid_siet, uid_schvalenie):
        cesta = tmp_path / f"s{uid_siet}"
        threading.Thread(target=lambda: nova(uid_siet, uid_schvalenie).bez(cesta), daemon=True).start()
        for _ in range(500):
            with socket.socket(socket.AF_UNIX) as s:
                if s.connect_ex(str(cesta)) == 0:
                    return cesta
            threading.Event().wait(0.01)
        raise AssertionError("služba nenabehla")
    return spusti


def test_sluzba_siete_si_zapis_sama_neschvali(soket):
    ja, iny, t = os.getuid(), os.getuid() + 1, telo("sprava")
    schvalovac, siet = soket(iny, ja), soket(ja, iny)
    odmietne("prikaz", po.popros, siet, "schval", druh="sprava", telo=t)
    odmietne("schvalenie", po.popros, siet, "podpis", hlavicka=hlavicka("sprava", t), telo=t)
    odmietne("prikaz", po.popros, schvalovac, "podpis", hlavicka=hlavicka("sprava", t), telo=t)
    assert po.popros(schvalovac, "schval", druh="sprava", telo=t) == {"telo_sha256": proto.odtlacok(t)}
    z = po.popros(siet, "podpis", hlavicka=hlavicka("sprava", t), telo=t)["hlavicka"]
    assert zapis.over_zapis(z, X["podpisovy"])
    ine = telo("sprava", text="Iné.")
    po.popros(schvalovac, "schval", druh="sprava", telo=ine)
    assert odmietne("cislo", po.popros, siet, "podpis", hlavicka=hlavicka("sprava", ine), telo=ine).podpisana == z
    odmietne("uid", po.Sluzba, None, ja, ja)


def test_kluce_domu_podpisu_len_vyzvu_a_len_pre_sluzbu_clenov(soket_domu):
    """Kto ovládne službu siete alebo kanál, listinu za človeka nepodpíše."""
    ja, iny = os.getuid(), os.getuid() + 1
    clenovia, siet = soket_domu(iny, ja), soket_domu(ja, iny)
    vyzva = proto.b64url(bytes(range(32)))
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(siet))                                                    # nepustí ho ani k slovu
        assert b'"dovod":"prikaz"' in s.recv(4096)
    verejny = [po.popros(clenovia, "kluc_domu", cislo=c)["verejny"] for c in (0, 1, 0)]
    assert verejny[0] == verejny[2] != verejny[1]                               # odvodené, po reštarte rovnaké
    sig = po.popros(clenovia, "podpis_domu", cislo=0, vyzva=vyzva)["sig"]
    p = {"kluc": cl.id_kluca(verejny[0]), "klient": None, "overovac": None, "sig": sig}
    assert cl.over_potvrdenie(verejny[0], None, bytes(range(32)), p) and not cl.over_potvrdenie(verejny[0], None, bytes(32), p)
    for zle in ({"cislo": 0, "vyzva": "x"}, {"cislo": -1, "vyzva": vyzva}, {"cislo": "0", "vyzva": vyzva}):
        odmietne("tvar", po.popros, clenovia, "podpis_domu", **zle)
    odmietne("prikaz", po.popros, clenovia, "schval", druh="sprava", telo=telo("sprava"))      # podpisový kľúč uzla tu nie je
    odmietne("kluc", po.KluceDomu, b"kratke")


def test_pokazena_poziadavka_sluzbu_nezastavi(soket):
    cesta = soket(os.getuid(), os.getuid() + 1)
    for data in (b"nie json\n", b"\xff\n", b"[1]\n", b'{"prikaz":"podpis"}\n', b'{"prikaz":["x"]}\n',
                 b'{"prikaz":"podpis","hlavicka":{"druh":[]},"telo":1}\n'):
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(cesta))
            s.sendall(data)
            assert b'"ok":false' in s.recv(4096)
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(cesta))       # odíde bez slova
    assert po.popros(cesta, "verejny") == {"podpisovy": X["podpisovy"]}


def test_cudzi_pouzivatel_podpisovac_nezdrzi(soket):
    cesta = soket(os.getuid() + 1, os.getuid() + 2)
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(po.CAS_SPOJENIA / 2)
        s.connect(str(cesta))       # nepošle nič a aj tak dostane odpoveď hneď
        assert b'"dovod":"prikaz"' in s.recv(4096)


def test_nebeziaci_podpisovac_povie_co_robit(tmp_path):
    assert "Skontrolujte" in str(odmietne("podpisovac", po.popros, tmp_path / "nic", "verejny"))
