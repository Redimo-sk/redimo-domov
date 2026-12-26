"""Prvé vydanie, súhlas, nočná obnova dokladu a zachovanie kľúča domácej skupiny."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from rd import aktualizacia as A
from rd import kontrola, suhlasy, vydanie, zaloha
from rd import kroky as K
from rd import skupina as S
from rd.kroky import k12_zalohy as k12
from rd.kroky import k13_odovzdanie as k13
from rd.kroky import k14_siet as k14
from test_krok_odovzdanie import CISLA, REPO, ZAL, dom  # noqa: F401
from test_krok14 import k, v_skupine, vstup_je_otvoreny  # noqa: F401
from test_kroky import _spustac
from test_siet_skupina import Siet, schema  # noqa: F401
from test_trezor_domov import prostredie, t  # noqa: F401
from test_vydanie import vydaj
from siet import skupina


def test_prve_vydanie_prijme_vyvojovu_verziu():
    prve = "2026.12.1"
    zmeny = (REPO / "ZMENY.md").read_text(encoding="utf-8")
    assert vydaj._spracuj_zmeny(zmeny, prve)[1]["aktualizacie"] == suhlasy.otazky()["aktualizacie"]
    assert vydaj._vety_zmien(zmeny, prve)
    v = SimpleNamespace(verzia=prve, najstarsia="0.0.0", kanal="stabilne")
    vyvoj = "0.1.0-vyvoj"
    assert A.dosiahnutelne(A.ponuka(SimpleNamespace(vydania=[v]), vyvoj, v.kanal), vyvoj) == [v]


@pytest.fixture
def prikaz(dom, monkeypatch, tmp_path):
    program = _spustac()
    monkeypatch.setattr(K, "ZAMOK_KROKU", str(tmp_path / "krok.lock"))
    monkeypatch.setattr(program, "vytvor_kontext", lambda: dom.k)
    monkeypatch.setattr(k14.KROK, "caka_na_suhlas", lambda *a: "")
    monkeypatch.setattr(vydanie, "skusobny_pocitac", lambda: False)
    return program.main


@pytest.mark.parametrize("volba,opravy,funkcie", [("vsetky", True, True), ("bezpecnostne", True, False), ("ziadne", False, False)])
def test_tri_odpovede_pred_odovzdanim(dom, prikaz, volba, opravy, funkcie):
    assert "aktualizacie" in suhlasy.cakaju(dom.k)
    dom.sprav()
    assert not Path(A.NASTAVENIE_SUBOR).exists()
    assert prikaz(["suhlas", "aktualizacie", "ano"]) == 2
    assert prikaz(["suhlas", "aktualizacie", volba]) == 0
    dom.sprav()
    n = A.nacitaj_nastavenie()
    assert (n["bezpecnostne"], n["funkcne"]) == (opravy, funkcie)
    assert n["adresa"] == (vydanie.ADRESA_ZOZNAMU if opravy else "")
    assert "aktualizacie" not in suhlasy.cakaju(dom.k)
    assert not any(v[0] == "prlimit" for v in dom.h.volania)


def test_vlastny_zdroj_a_odklad_ostanu(dom):
    povodne = {"adresa": "https://vydania.example/", "okno": ["10:00", "15:00"]}
    A._zapis_json(A.NASTAVENIE_SUBOR, povodne)
    A.odloz(3, dom.t)
    odklad = A.nacitaj_nastavenie()["odlozene_do"]
    for volba in A.VOLBY:
        A.nastav_aktualizacie(volba)
        n = A.nacitaj_nastavenie()
        assert povodne.items() <= n.items() and n["odlozene_do"] == odklad


@pytest.mark.parametrize("adresa", ["", vydanie.ADRESA_ZOZNAMU])
def test_beziaci_dom_sa_opyta_len_raz_a_caka_aj_s_adresou(dom, monkeypatch, adresa):
    A._zapis_json(A.NASTAVENIE_SUBOR, {"adresa": adresa})
    a = A.Aktualizacia(dom.k, cas=lambda: dom.t)
    spravy = []
    K.zapis_stav(dom.k.nastavenie["stav_subor"], dom.krok.id, [K.Zistenie(True, "Hotovo.")])
    monkeypatch.setattr(A, "_posli", lambda k, nadpis, text: spravy.append(text) or True)
    monkeypatch.setattr(a, "_zoznam", lambda n: pytest.fail("Bez odpovede sa zoznam nesťahuje."))
    assert a.aktualizuj().kod == 3
    assert a._samo().kod == a._samo().kod == 0
    assert len(spravy) == 1 and all(s in spravy[0] for s in ("GitHub", "raz za hodinu", "internetovú adresu", *A.VOLBY))
    A.nastav_aktualizacie("ziadne")
    assert a._samo().kod == 0 and a.aktualizuj().kod == 3 and len(spravy) == 1


def test_po_vypnuti_funkcnych_ostane_krok_hotovy_a_noc_obnovi_doklad(dom, prikaz, monkeypatch):
    monkeypatch.setattr(k13, "verzia_stromu", lambda: "2026.12.1")
    monkeypatch.setattr(vydanie, "aktualna", lambda koren: "2026.12.1")
    monkeypatch.setattr(vydanie, "platne_kluce", lambda cesta: ["vzor"] if cesta == A.KLUCE else [])
    assert prikaz(["suhlas", "aktualizacie", "vsetky"]) == 0
    pred = dom.sprav()
    dom.skus("povel", "bez-internetu", "zhasni")
    assert prikaz(["aktualizacie", "funkcne", "vypnut"]) == 0
    assert dom.zle() == [] and dom.doklad() == pred
    dom.mozog.volania.clear()
    assert kontrola.problemy(dom.k, dom.krok.kroky())[0] == {}
    assert "Bežné aktualizácie sú vypnuté." in dom.doklad() != pred
    assert dom.mozog.subory[k13.DOKLAD_MOZOG] == dom.doklad().encode()
    assert "Bežné aktualizácie sú vypnuté." in dom.h.subory[k13.DOKLAD_HTML].decode()
    assert [k13.POMOC, "nastav"] in dom.mozog.volania
    dom.mozog.volania.clear()
    assert kontrola.problemy(dom.k, dom.krok.kroky())[0] == {} and dom.mozog.zmeny() == []


@pytest.mark.parametrize("zalohy", [None, ZAL])
def test_stav_uctu_a_zaloh_doklad_obnovi_poskodeny_text_rozpozna(dom, zalohy):
    dom.k.nastavenie["zalohy"] = zalohy
    pred = dom.sprav()
    veta = "Účet AI pri skúške neodpovedal."
    dom.mozog.ucty += "\n" + json.dumps([{"co": veta, "priznaj": True, "rada": ""}])
    if zalohy:
        dom.h.ulohy = [{"id": "x", **k12.zelana_uloha(ZAL, CISLA)}]
        zaloha.zapis_stav(dom.h, skuska={"cas": dom.t, "ok": True})
    else:
        zaloha.zapis_stav(dom.h, odlozena=dom.t)
    assert dom.krok._over_doklad(dom.k)[0].ok and dom.doklad() == pred
    dom.krok.obnov_doklad(dom.k)
    assert veta in dom.doklad() and ("a prešla" if zalohy else "odložili") in dom.doklad()
    dom.h.subory[k13.DOKLAD_MD] = b"?"
    dom.mozog.ucty = dom.mozog.ucty.splitlines()[0]
    dom.krok.obnov_doklad(dom.k)
    assert dom.doklad() == "?" and not dom.krok._over_doklad(dom.k)[0].ok


def test_vypnutie_a_zapnutie_siete_ponecha_kluc(k, vstup_je_otvoreny):
    s = v_skupine(k)
    s.volania.clear()
    s.modul(False)
    k14.KROK.sprav(k)
    assert s.trezor[S.TREZOR_KLUC] and S.SLUZBA not in s.bezi | s.zapnute
    s.modul(True)
    k14.KROK.sprav(k)
    assert S.SLUZBA in s.bezi
    assert not [v for v in s.volania if v[0] == S.TREZOR and v[-1] == S.TREZOR_KLUC]


@pytest.mark.parametrize("nahrad", [0, 2])
def test_skupinu_odomkne_povodna_hodnota_z_trezora(prostredie, nahrad, capsys):
    assert t.main(["zaloz"]) == 0
    meno = S.TREZOR_KLUC
    assert t.prikaz_generuj(meno) == 0
    s = Siet()
    dom = s.uzol("breza")
    dom.zmen("skupina", skupina="nova")

    def otvor():
        with t.db() as c:
            ulozenie = t.nacitaj_aktivne(c, t.sifra(t.nacitaj_kluc())).get(meno, "")
        return skupina.Jadro(dom.db, dom.semienko, dom.dom.uzol, teraz=lambda: s.teraz, ulozenie=ulozenie.encode())

    j = otvor()
    j.obnov_kluc()
    povodny = j.kluc_skupiny()
    assert povodny and skupina.prikaz(j, "zosulad", "vypnuta") == (0, ["netreba"])
    assert t.prikaz_odober(meno) == 0
    for i in range(nahrad):
        if i:
            assert t.prikaz_odober(meno) == 0
        assert t.prikaz_generuj(meno) == 0
    assert otvor().kluc_skupiny() is None
    assert skupina.prikaz(otvor(), "zosulad", "zapnuta") == (0, ["obnovene"])
    assert otvor().kluc_skupiny() == povodny
    assert skupina.prikaz(otvor(), "zosulad") == (0, ["treba"])
    assert [a for _, a, _ in prostredie.fake.audit].count("obnov") == 1
    assert povodny[1].hex() not in capsys.readouterr().out
