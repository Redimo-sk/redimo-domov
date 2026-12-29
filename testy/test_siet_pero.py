"""Pero domu: žiadosť o preukaz, schválené zápisy a služba siete, ktorá ich pošle. Podpisovač je skutočný, sieť falošná."""
import asyncio
import hashlib
import json
import re
import socket
import sqlite3
import sys
from datetime import timedelta
from pathlib import Path

import pytest

import test_siet_sklad as ts
from test_siet_sklad import HLAVNY, POVERENIE
from test_siet_spojenie import Internet, Kniznica, zoznam
from test_siet_vymena import ZACIATOK, Podpisany, Siet, balik, kluc
from test_siet_zapis import h32, kod, par, vydany

import kardea_trezor_domov as trezor

from siet import pero as pe
from siet import podpisovac as po
from siet import preukaz as pr
from siet import sluzba_siet as sl
from siet import spojenie as sp
from siet import zapis
from siet.zapis import ChybaSiete, proto

RA = Path(__file__).resolve().parents[1]
VYZVA = proto.b64url(b"v" * 16)
SPRAVA = {"tema": None, "odpoved_na": None, "text": "Má niekto skúsenosť s čerpadlom, ktoré v noci klopká?"}


def s_perom(sklad):
    """Tabuľka návrhov, ktorú má len dom."""
    stara, ts.SCHEMA = ts.SCHEMA, (RA / "schema" / "009_siet_navrhy.sql").read_text(encoding="utf-8")
    try:
        for prikaz in ts.schema_pre_sqlite():
            sklad.db.conn.c.execute(prikaz)
    finally:
        ts.SCHEMA = stara
    return sklad


def posli(pero, cislo, pop):
    """Ako bin/domov: človek vidí znenie a schváli práve jeho odtlačok."""
    pero.posli(cislo, pero.znenie(cislo)["odtlacok"], pop)


def podpisovac(cesta, meno="a"):
    """Podpisovač v tom istom procese, navonok ako `podpisovac.popros`."""
    p = po.Podpisovac(par(f"{meno}-podpisovy"), cesta)
    prikazy = {"schval": lambda s: {"telo_sha256": p.schval(s["druh"], s["telo"])},
               "podpis": lambda s: {"hlavicka": p.podpis(s["hlavicka"], s["telo"])},
               "ziadost": lambda s: p.podpis_ziadosti(s["ziadost"])}
    return lambda prikaz, **polia: prikazy[prikaz](polia)


# --- žiadosť o preukaz -----------------------------------------------------------------------------------------------


def test_ziadost_podpisu_vsetky_tri_kluce_a_kod_vidi_len_clovek(tmp_path):
    videl = []

    def citaj(otazka):
        return videl[0].split("\n\n")[1].split(" ")[-1].lower() if "prepíšte" in otazka else ""
    z = pe.ziadost_v_konzole(VYZVA, par("a-sietovy"), podpisovac(tmp_path / "p"), videl.append, citaj)
    pr.over_ziadost(z, VYZVA)
    kod_ = videl[0].split("\n\n")[1]
    assert z["obnovovaci"] == pe._par(trezor.dekoduj_obnovovaci_kod(kod_)).jwk["x"]
    assert (z["podpisovy"], z["sietovy"], z["uzol"]) == (par("a-podpisovy").jwk["x"], kluc("a"), None)
    assert json.loads(videl[1].split("\n\n")[1]) == z and kod_ not in videl[1] and videl[1].startswith("\033[2J")
    with pytest.raises(ChybaSiete, match="nie je potvrdený"):
        pe.ziadost_v_konzole(VYZVA, par("a-sietovy"), podpisovac(tmp_path / "p"), videl.append, lambda _: "ZLE0")
    with pytest.raises(ChybaSiete, match="22 znakov"):
        pe.ziadost_v_konzole("kratka", par("a-sietovy"), podpisovac(tmp_path / "p"), videl.append, citaj)


def test_podpisovac_podpise_len_ziadost_o_preukaz(tmp_path):
    pop, z = podpisovac(tmp_path / "p"), {"v": 1, "uzol": None, "prezyvka": None, "uschova": False, "vyzva": VYZVA,
                                          "sietovy": kluc("a"), "obnovovaci": kluc("b")}
    assert pop("ziadost", ziadost=z)["podpisovy"] == par("a-podpisovy").jwk["x"]
    for zla in ({**z, "druh": "sprava"}, {**z, "vyzva": "x"}, {k: h for k, h in z.items() if k != "v"}, None, []):
        with pytest.raises(po.Odmietnute):
            pop("ziadost", ziadost=zla)


def test_kluc_podpisovaca_z_trezora_aj_zo_suboru(tmp_path):
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
    p = par("a-podpisovy")
    surovy = p.privatny.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    (tmp_path / "trezor").write_text(proto.b64url(surovy) + "\n")
    (tmp_path / "pem").write_bytes(p.privatny.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    assert {po._par_zo_suboru(tmp_path / m).kid for m in ("trezor", "pem")} == {p.kid}
    (tmp_path / "zly").write_text("nie je kľúč")
    with pytest.raises(ValueError):
        po._par_zo_suboru(tmp_path / "zly")


def test_podpisovac_povie_ze_uz_pocuva():
    """Služba, ktorá sa ho pri štarte pýta, by inak zásuvku ešte nenašla a spadla."""
    for j in ("centrala/redimo-centrala-podpis", "mozog/systemd/redimo-domov-siet-pero", "mozog/systemd/redimo-domov-podpisovac"):
        assert "\nType=notify\n" in (RA / "instalacia" / f"{j}.service").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform != "linux", reason="zásuvka systemd je len na Linuxe")
def test_ohlasenie_pride_systemd(tmp_path, monkeypatch):
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.bind(str(tmp_path / "n"))
        monkeypatch.setenv("NOTIFY_SOCKET", str(tmp_path / "n"))
        po.ohlas_pripravene()
        assert s.recv(100) == b"READY=1"
    monkeypatch.delenv("NOTIFY_SOCKET")
    po.ohlas_pripravene()                               # mimo systemd nič nerobí


# --- zápisy ----------------------------------------------------------------------------------------------------------


@pytest.fixture
def dom(tmp_path):
    """(pero, podpisovač) domu „a“, ktorý vie, kde jeho denník končí."""
    sklad = s_perom(Podpisany("abcd").s)
    sklad.uzol = sklad._pise = kod("a")
    return pe.Pero(sklad, teraz=lambda: ZACIATOK), podpisovac(tmp_path / "p")


def test_zapis_odide_az_po_schvaleni_a_len_v_schvalenom_zneni(dom):
    pero, pop = dom
    n = pero.napis("sprava", SPRAVA)
    assert pero.odosli(kod("a"), pop) == 0 and not pero.ma_co_poslat() and pero.telo(n)[1]["text"] == SPRAVA["text"]
    assert pero.odide() == ["1. sprava: čaká na vás"]
    posli(pero, n, pop)
    schvalene = pero.telo(n)[1]
    pero.db.zmen("UPDATE siet_navrhy_obsah SET telo=%s", json.dumps({**schvalene, "text": "Niečo iné."}))    # podvrhnuté znenie
    assert pero.odosli(kod("a"), pop) == 0 and pero.sklad.dennik(kod("a")) == []
    assert "neschválil" in pero.odide()[0] and not pero.ma_co_poslat()      # skúsi sa až v ďalšom pravidelnom kole
    pero.db.zmen("UPDATE siet_navrhy_obsah SET telo=%s", json.dumps(schvalene))
    assert pero.odosli(kod("a"), pop) == 1
    (h, telo), = pero.sklad.dennik(kod("a"))
    assert telo == schvalene and zapis.over_zapis(h, par("a-podpisovy").jwk["x"]) and pero.telo(n) == ("sprava", schvalene)
    assert "ostatní ho ešte nepotvrdili" in pero.odide()[0]             # nesľubuje viac, než vie
    with pytest.raises(ChybaSiete, match="už rozhodnuté"):
        pero.zahod(n)
    assert pero.precitaj("sprava")[0]["text"] == SPRAVA["text"] and pero.precitaj("poznatok") == []


def test_schvali_sa_len_znenie_ktore_clovek_videl(dom):
    """Po zahodení nesmie to isté číslo dostať iný zápis a medzi zobrazením a súhlasom sa znenie nesmie zmeniť."""
    pero, pop = dom
    n = pero.napis("sprava", SPRAVA)
    videl = pero.znenie(n)["odtlacok"]
    pero.zahod(n)
    m = pero.napis("sprava", {**SPRAVA, "text": "Niečo celkom iné."})
    assert m != n and pero.db.riadky("SELECT cislo FROM siet_navrhy_obsah") == [{"cislo": m}]
    for cislo, odtlacok, dovod in ((n, videl, "stav"), (m, videl, "zmenene"), (m, "", "zmenene")):
        with pytest.raises(ChybaSiete) as e:
            pero.posli(cislo, odtlacok, pop)
        assert e.value.dovod == dovod
    videl = pero.znenie(m)["odtlacok"]
    pero.db.zmen("UPDATE siet_navrhy_obsah SET telo=REPLACE(telo, 'iné', 'úplne iné')")
    with pytest.raises(ChybaSiete, match="medzitým zmenil"):
        pero.posli(m, videl, pop)
    posli(pero, m, pop)
    with pytest.raises(ChybaSiete, match="už rozhodnuté"):              # schváliť sa dá raz
        pero.posli(m, videl, pop)
    assert pero.znenie(m)["odtlacok"] is None


def test_kontrola_sa_pred_schvalenim_zopakuje_s_dnesnym_profilom(dom):
    pero, pop = dom
    n = pero.napis("sprava", {**SPRAVA, "text": "Hugo má v izbe zimu."})
    pero.mena = re.compile(r"(?<!\w)(?:hugo)(?!\w)")                    # Hugo sa do domácnosti pridal až potom
    with pytest.raises(ChybaSiete, match="osobný údaj"):
        posli(pero, n, pop)
    assert pero.odide() == ["1. sprava: čaká na vás"] and pero.odosli(kod("a"), pop) == 0


def test_co_clovek_zahodi_neostane_a_priliz_vela_nepocka(dom, monkeypatch):
    pero, _ = dom
    pero.zahod(pero.napis("sprava", SPRAVA))
    assert pero.odide() == [] and pero.db.riadky("SELECT telo FROM siet_navrhy_obsah") == []
    monkeypatch.setattr(pe, "MAX_CAKA", 1)
    pero.napis("sprava", SPRAVA)
    for druh, polia, dovod in (("sprava", SPRAVA, "plno"), ("uzavierka", {}, "druh"), ("sprava", {"text": "x"}, "tvar"),
                               ("riesenie", {}, "balik")):
        with pytest.raises(ChybaSiete) as e:
            pero.napis(druh, polia)
        assert e.value.dovod == dovod


def test_meno_z_domu_do_siete_neodide(dom):
    pero, _ = dom
    pero.mena = re.compile(r"(?<!\w)(?:hugo)(?!\w)")
    with pytest.raises(ChybaSiete, match="osobný údaj"):
        pero.napis("sprava", {**SPRAVA, "text": "Hugo má v izbe zimu."})
    assert pero.napis("sprava", SPRAVA) == 1
    zapis.skontroluj_udaje({**SPRAVA, "text": "Hugo má v izbe zimu."})        # cudzí uzol mená tohto domu nepozná


def test_vypadok_medzi_podpisom_a_zapisom_denník_nerozdvoji(dom):
    """Podpisovač už číslo minul. Po reštarte je iná hodina aj uzávierka, vloží sa však tá istá podpísaná hlavička."""
    pero, pop = dom
    n = pero.napis("sprava", SPRAVA)
    posli(pero, n, pop)
    prva = pero._podpisana(kod("a"), "sprava", pero.telo(n)[1], pop)
    pero.teraz = lambda: ZACIATOK.replace(hour=ZACIATOK.hour + 3)
    assert pero.odosli(kod("a"), pop) == 1 and pero.sklad.dennik(kod("a"))[0][0] == prva


def test_riesenie_ide_aj_s_balikom_a_ukaze_co_o_nom_povedali(dom):
    pero, pop = dom
    obsah = b"balik riesenia"
    n = pero.napis("riesenie", {"nazov": "Tichšie čerpadlo", "popis": "Zníži otáčky v noci.", "modul": "kurenie",
                                "verzia": "1.0.0", "licencia": "AGPL-3.0-or-later", "suhlas": "1.0"}, obsah)
    posli(pero, n, pop)
    assert pero.odosli(kod("a"), pop) == 1 and pero.sklad.balik(hashlib.sha256(obsah).hexdigest()) == obsah
    x, = pero.precitaj("riesenie")
    assert x["odtlacok"] == hashlib.sha256(obsah).hexdigest()
    assert (x["posudok"], x["hodnotenie"], x["rozhodnutie"]) == ([], [], [])


@pytest.mark.parametrize("kedy", ["pred schválením", "po schválení"])
@pytest.mark.parametrize("zmena", ["balik", "velkost"])
def test_balik_ktory_nesedi_s_telom_sa_neschvali_ani_nepodpise(dom, kedy, zmena):
    pero, pop = dom
    n = pero.napis("riesenie", {"nazov": "Tichšie čerpadlo", "popis": "Zníži otáčky v noci.", "modul": "kurenie",
                                "verzia": "1.0.0", "licencia": "AGPL-3.0-or-later", "suhlas": "1.0"}, b"balik riesenia")
    telo, podpisy = pero.telo(n)[1], []

    def pop_(prikaz, **polia):
        podpisy.append(prikaz)
        return pop(prikaz, **polia)
    if zmena == "velkost":                                  # telo tvrdí inú veľkosť, človek ho v tejto podobe aj videl
        pero.db.zmen("UPDATE siet_navrhy_obsah SET telo=%s", json.dumps({**telo, "velkost": 15}))
    if kedy == "po schválení":
        pop("schval", druh="riesenie", telo={**telo, "velkost": 15} if zmena == "velkost" else telo)
        pero.db.zmen("UPDATE siet_navrhy SET stav='schvaleny'")
    if zmena == "balik":
        pero.db.zmen("UPDATE siet_navrhy_obsah SET balik=%s", b"BALIK riesenia")
    if kedy == "pred schválením":
        with pytest.raises(ChybaSiete, match="Balík nesedí"):
            posli(pero, n, pop_)
    assert pero.odosli(kod("a"), pop_) == 0
    assert podpisy == [] and pero.sklad.dennik(kod("a")) == []          # nič sa nepodpísalo, číslo ostalo voľné
    assert ("Balík nesedí" in pero.odide()[0]) == (kedy == "po schválení")


# --- služba siete ----------------------------------------------------------------------------------------------------


VYDANIE = {"hlavny": HLAVNY, "poverenia": [POVERENIE], "preukaz_centraly": vydany("centrala", do="2031-01-01"),
           "zoznam": {**zoznam(), "centrala": None}, "verzia": "2027.1.3"}


class Svet:
    """Dom „a“ ako celá služba siete a okolo neho uzly, ktoré len odpovedajú."""

    def __init__(self, tmp_path, mena="abcd", sklad=None):
        self.svet, self.cesta = Podpisany(mena), tmp_path
        self.siet, self.internet = Siet(self.svet, ["centrala", *mena[1:]]), Internet()
        self.sklad, self.pop = sklad or s_perom(self.svet.sklad()), podpisovac(tmp_path / "p")

    def dom(self, sklad=None):
        dom = sl.Sluzba(sklad or self.sklad, zapis.z_b64url(proto.b64url(h32("a"))), par("a-sietovy"), VYDANIE, {},
                         cesta_stavu=self.cesta / "stav.json", cesta_konca=self.cesta / "koniec.json",
                         cesta_pecate=self.cesta / "pecat.json",
                         teraz=lambda: self.siet.cas, miesto=lambda: 0, kniznica=Kniznica(self.internet, kluc("a")),
                         podpisovac=self.pop)
        return dom

    def kolo(self, dom, bezia):
        async def beh():
            dom.zaklad()
            dom.semienko, ulohy = proto.b64url(h32("a")), []
            c = sp.CestaIroh(b"a" * 32, ["https://rele1.redimo.sk"], kniznica=dom.kniznica)
            await c.spusti([])
            dom.spojenia.cesty, dom.spojenia.cas_spojenia = [c], 0.2
            for m in bezia:
                c = sp.CestaIroh(b"s" * 32, ["https://rele1.redimo.sk"], kniznica=Kniznica(self.internet, kluc(m)))
                await c.spusti([])
                ulohy.append(asyncio.create_task(c.prijimaj({sp.OZNACENIE_SIETE: self.siet.uzly[m].odpovedz})))
            von = await dom.kolo()
            for u in ulohy:
                u.cancel()
            self.internet.uzly.clear()
            return von
        return asyncio.run(beh())


def test_preukaz_si_dom_stiahne_od_centraly_sam(tmp_path):
    s = Svet(tmp_path)
    prazdny = s_perom(ts.novy_sklad())
    a = s.dom(prazdny)
    assert s.kolo(a, "bcd") == 0 and a.vymena.uzol is None              # bez centrály ho nemá kto dať
    assert "bin/domov siet preukaz" in a.stav()["vety"][0]
    assert s.kolo(a, ["centrala"]) == 1 and a.vymena.uzol == kod("a") and len(a.sklad.uzly()) == 5
    # Centrála, ktorá preukaz ešte nevydala, dom nepozná a ten jej nič o sebe nepovie.
    cudzia = Svet(tmp_path, "bcd")
    cudzia.svet, b = None, s.dom(s_perom(ts.novy_sklad()))
    b.sklad.db.zmen("DELETE FROM siet_preukazy")
    s.siet.uzly["centrala"].sklad.db.zmen("DELETE FROM siet_preukazy WHERE uzol=%s", kod("a"))
    s.siet.uzly["centrala"].zmena()
    assert s.kolo(b, ["centrala"]) == 0 and b.vymena.uzol is None


def test_vydanie_inej_siete_dom_potichu_neprijme(tmp_path):
    """Dom zo skúšobnej siete dostane ostré vydanie. So starým denníkom by sa tváril, že v sieti je, a nikto by ho v nej nepoznal."""
    s = Svet(tmp_path)
    s.dom().zaklad()
    iny = pr.poverenie(par("iny-hlavny"), uzol=POVERENIE["uzol"], pracovny=par("pracovny").jwk["x"], seria=1, od_uzavierky=0)
    a = s.dom()
    a.vydanie, a.sklad.hlavny = {**VYDANIE, "poverenia": [iny]}, par("iny-hlavny").jwk["x"]
    with pytest.raises(ChybaSiete, match="inej sieti"):
        a.zaklad()


def test_schvaleny_zapis_odide_v_najblizsom_kole_a_dostanu_ho_vsetci(tmp_path):
    s = Svet(tmp_path)
    a = s.dom()
    n = a.pero.napis("sprava", SPRAVA)
    s.kolo(a, ["centrala", *"bcd"])
    assert a.sklad.dennik(kod("a")) == [] and json.loads((tmp_path / "koniec.json").read_text())["cislo"] == 0
    posli(a.pero, n, s.pop)
    asyncio.run(a._sleduj_pero())
    assert a._schvalene.is_set()                                        # nečaká sa na desaťminútové kolo
    s.kolo(a, ["centrala", *"bcd"])
    assert [len(u.sklad.dennik(kod("a"))) for u in s.siet.uzly.values()] == [1] * 4
    assert json.loads((tmp_path / "koniec.json").read_text())["cislo"] == 1


def test_bez_potvrdenia_konca_dennika_zapis_pocka_a_povie_preco(tmp_path):
    """Po zapnutí počítača dom nevie, či nie je obnovený zo zálohy. Po reštarte samotnej služby to vie z vlastného záznamu."""
    s = Svet(tmp_path)
    a = s.dom()
    n = a.pero.napis("sprava", SPRAVA)
    assert "Na vás čaká 1 zápis: bin/domov siet odide." in a.stav()["vety"]
    posli(a.pero, n, s.pop)
    s.kolo(a, "b")
    assert a.sklad.dennik(kod("a")) == [] and "potvrdili 1 iné uzly, treba 3" in a.pero.odide()[0]
    veta, = (v for v in a.stav()["vety"] if "odišlo" in v or "nič nečaká" in v)
    assert veta.startswith("Ešte neodišlo: 1 schválený zápis. Kde váš denník končí, zatiaľ potvrdili 1")
    s.kolo(a, "bcd")
    assert len(a.sklad.dennik(kod("a"))) == 1 and a.stav()["navrhy"]["pocet"] == 0
    znova = s.dom()                                                     # nová služba, ten istý beh počítača
    znova.sklad._pise = None
    posli(znova.pero, znova.pero.napis("sprava", SPRAVA), s.pop)
    s.kolo(znova, "")
    assert len(znova.sklad.dennik(kod("a"))) == 2
    (tmp_path / "koniec.json").unlink()                                 # počítač sa vypol
    po_zapnuti = s.dom()
    po_zapnuti.sklad._pise = None
    posli(po_zapnuti.pero, po_zapnuti.pero.napis("sprava", SPRAVA), s.pop)
    s.kolo(po_zapnuti, "")
    assert len(po_zapnuti.sklad.dennik(kod("a"))) == 2 and "treba 3" in po_zapnuti.pero.odide()[0]


def test_po_riadnom_restarte_pocitaca_pise_dom_aj_bez_ostatnych(tmp_path):
    """Pečať z riadneho vypnutia platí raz a štvrť hodiny. Obnova zo zálohy ju nemá, alebo k nej nesedí denník."""
    s = Svet(tmp_path)

    def zapnutie(vypnuty=timedelta(minutes=3)):
        (tmp_path / "koniec.json").unlink(missing_ok=True)              # /run sa vypnutím vyprázdni
        s.siet.cas += vypnuty
        d = s.dom()
        d.sklad._pise = None
        d.prevezmi_pecat()
        posli(d.pero, d.pero.napis("sprava", SPRAVA), s.pop)
        return d
    a = zapnutie()
    a.zaklad()
    a.zapecat()
    assert not (tmp_path / "pecat.json").exists()                       # koniec denníka ešte nikto nepotvrdil
    s.kolo(a, "bcd")
    a.zapecat()
    b = zapnutie()
    assert not (tmp_path / "pecat.json").exists()
    s.kolo(b, "")
    assert len(b.sklad.dennik(kod("a"))) == 2
    b.zapecat()
    c = zapnutie(sl.PECAT_PLATI + timedelta(minutes=1))                 # stará pečať
    s.kolo(c, "")
    assert len(c.sklad.dennik(kod("a"))) == 2 and "treba 3" in c.pero.odide()[0]
    s.kolo(c, "bcd")
    c.zapecat()
    pecat = json.loads((tmp_path / "pecat.json").read_text())
    assert pecat["koniec"]["cislo"] == 3
    pecat["koniec"]["cislo"] = 4                                        # databáza je zo staršej zálohy
    (tmp_path / "pecat.json").write_text(json.dumps(pecat))
    d = zapnutie()
    s.kolo(d, "")
    assert len(d.sklad.dennik(kod("a"))) == 3


@pytest.mark.parametrize("sluzba", ["po štarte počítača", "bežala celý čas"])
def test_po_obnove_databazy_aj_podpisovaca_ide_iny_zapis_pod_dalsim_cislom(tmp_path, sluzba):
    """Zo zálohy sa vráti databáza aj záznam podpisovača. O zápise 2 potom nevie ani jeden a podpisovač by pod ním podpísal
    aj iné znenie."""
    s = Svet(tmp_path)
    a = s.dom()

    def napis(text):
        posli(a.pero, a.pero.napis("sprava", {**SPRAVA, "text": text}), s.pop)

    def odosli():
        for _ in range(10):                                     # na pomalom stroji niektorý sused odpoveď nestihne
            s.siet.cas += timedelta(minutes=2)                  # súhrn denníkov si služba pamätá minútu
            s.kolo(a, ["centrala", *"bcd"])
            dennik = a.sklad.dennik(kod("a"))
            if not a.pero.cakaju()["pocet"] and all(u.sklad.dennik(kod("a")) == dennik for u in s.siet.uzly.values()):
                return dennik
        raise AssertionError(a.pero.odide())
    napis("Prvý zápis.")
    odosli()
    zaloha = sqlite3.connect(":memory:")
    a.sklad.db.conn.c.backup(zaloha)
    (tmp_path / "zaloha").write_bytes((tmp_path / "p").read_bytes())
    napis("Druhý zápis.")
    druhy = odosli()[1]

    zaloha.backup(a.sklad.db.conn.c)
    s.pop = a.podpisovac = podpisovac(tmp_path / "zaloha")
    if sluzba == "po štarte počítača":
        (tmp_path / "koniec.json").unlink()
        a = s.dom()
        a.sklad._pise = None
    napis("Iné znenie.")
    s.kolo(a, "")
    assert len(a.sklad.dennik(kod("a"))) == 1 and "treba 3" in a.pero.odide()[0]      # bez susedov sa nepodpíše nič
    a.zapecat()
    assert not (tmp_path / "pecat.json").exists()               # nepotvrdený koniec sa ani nezapečatí
    dennik = odosli()
    assert dennik[1] == druhy and [(h["cislo"], t["text"]) for h, t in dennik] == [
        (1, "Prvý zápis."), (2, "Druhý zápis."), (3, "Iné znenie.")]


def test_pecat_nepotvrdi_databazu_vratenu_pocas_behu(tmp_path):
    """Pečať platí na jediný štart. Databáza vrátená počas behu k tomu istému koncu by s ňou prešla bez susedov."""
    s = Svet(tmp_path)
    a = s.dom()
    a.zaklad()
    a.sklad._pise = kod("a")                                    # koniec už potvrdili susedia
    a.zapecat()
    b = s.dom()
    b.sklad._pise = None
    b.prevezmi_pecat()
    s.kolo(b, "")
    assert b.sklad._pise == kod("a")
    (tmp_path / "koniec.json").write_text(json.dumps({"uzol": kod("a"), "cislo": 2, "id": "0" * 64}))   # beh už bol ďalej
    s.kolo(b, "")
    assert b.sklad._pise is None


def test_balik_vlastneho_riesenia_maju_aj_ostatni(tmp_path):
    s = Svet(tmp_path)
    svet = s.svet
    h, t = balik(svet, "b", b"cudzie riesenie")
    s.siet.uzly["b"].sklad.vloz(h, t)
    s.siet.uzly["b"].sklad.vloz_balik(b"cudzie riesenie")
    a = s.dom()
    s.kolo(a, "b")
    s.kolo(a, "b")
    assert a.sklad.balik(t["odtlacok"]) == b"cudzie riesenie" and a.pero.precitaj("riesenie")[0]["uzol"] == kod("b")
