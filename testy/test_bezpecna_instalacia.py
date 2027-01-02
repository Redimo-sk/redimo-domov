"""Prvá inštalácia a návrat po chybe bez skutočných strojov."""
import contextlib
import io
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from rd import aktualizacia as A
from rd import kontext as KC
from rd import kroky as K
from rd import stroj
from rd.kroky import k00_pripravenost as k00, k01_stroje as k01, k02_mozog as k02, k10_agenti as k10, k15_aplikacia as k15
from rd.stroj import ChybaPrikazu, Nasucho, Vystup, len_cita
from testy.test_krok_mozog import FalsosnyMozog
from testy.test_krok_stroje import prostredie
from testy.test_kroky import _spustac, kontext, zamok_kroku  # noqa: F401
from testy.test_pripravenost import Pripraveny
from testy.test_zaloha import FalosnyProxmox

DOCS = Path(__file__).resolve().parents[1] / "docs"
GIB = 1024 ** 2                         # KiB podľa pvesm


class Pocitac(Pripraveny):
    def __init__(self, volne):
        super().__init__(meminfo_kb=32 * GIB)
        self.volne = volne

    def spusti(self, prikaz, **volby):
        if prikaz[0] != "pvesm":
            return super().spusti(prikaz, **volby)
        assert volby["cita"]
        text = f"data lvmthin active 0 0 {self.volne}\n"
        if prikaz[-1] != "rootdir":
            text += f"local dir active 0 0 {500 * GIB}\n"
        return Vystup(0, text, "")


def nacitaj(monkeypatch, s, nastavenie=None, stroje=None):
    monkeypatch.setattr(KC, "Lokalny", lambda meno: s)
    monkeypatch.setattr(KC, "_citaj_json", lambda cesta: (nastavenie if cesta == KC.NASTAVENIE_SUBOR else stroje) or {})
    return KC.nacitaj()


def test_maly_disk_zvoli_mensiu_zostavu_a_zapamata_si_ju(monkeypatch, prostredie):
    s = Pocitac(150 * GIB)
    k = nacitaj(monkeypatch, s)
    assert k.nastavenie["stroje"] == KC.ZOSTAVY["najmensia"]
    z = K.over_krok(k00.KROK, k)
    assert K.kod(z) == 0 and any("najmenšia" in x.co and "264" in x.co and "data" in x.co for x in z)
    h, _, cesta = prostredie
    hlasenia = []
    k.stroje["hostitel"], k.zapis = h, hlasenia.append
    k01.KROK.sprav(k)
    assert any("najmenšia" in veta for veta in hlasenia)
    assert sum(stroj["disk_gb"] for stroj in h.stroje.values()) == 112
    zapis = json.loads(h.citaj(str(cesta)))
    assert A.zaloha.nase_stroje(h) == {"ha": 101, "mozog": 102, "agenti": 103}
    s.volne = 15 * GIB
    znova = nacitaj(monkeypatch, s, stroje=zapis)
    assert znova.nastavenie["zostava"] == "najmensia" and K.kod(K.over_krok(k00.KROK, znova)) == 0
    znova.stroje["hostitel"] = h
    h.volania.clear()
    k01.KROK.sprav(znova)
    assert not any("resize" in p or "create" in p for p in h.volania)


@pytest.mark.parametrize("volne, nastavenie, zostava, kod", [
    (264 * GIB, {}, "odporucana", 0), (264 * GIB - 1, {}, "najmensia", 0),
    (112 * GIB, {}, "najmensia", 0), (112 * GIB - 1, {}, "najmensia", 3),
    (150 * GIB, {"zostava": "odporucana"}, "odporucana", 3),
    (150 * GIB, {"ulozisko": "data", "stroje": {"ha": {"disk": 75}}}, "najmensia", 3),
    (300 * GIB, {"ulozisko": "local"}, "odporucana", 3)])
def test_rozhoduje_len_spolocne_ulozisko_a_skutocne_velkosti(monkeypatch, volne, nastavenie, zostava, kod):
    k = nacitaj(monkeypatch, Pocitac(volne), nastavenie)
    assert k.nastavenie["zostava"] == zostava
    z = K.over_krok(k00.KROK, k)
    assert K.kod(z) == kod
    assert ("local" if nastavenie.get("ulozisko") == "local" else "data") in z[3].co


def test_pri_pokracovani_sa_uz_hotovy_disk_nerata_druhykrat(monkeypatch):
    k = nacitaj(monkeypatch, Pocitac(80 * GIB), {"zostava": "najmensia"}, {"ha": {"id": 101, "druh": "vm"}})
    assert K.kod(K.over_krok(k00.KROK, k)) == 0


def test_pred_zvacsenim_musi_byt_miesto_na_vsetky_prirastky():
    h = FalosnyProxmox()
    h.sklady["data"][-1] = 150                 # 32 + 60 + 60 GiB
    k = kontext(h)
    k.nastavenie["stroje"] = KC.ZOSTAVY["odporucana"]
    with pytest.raises(k01.ChybaStroje, match="data"):
        k01.KROK.sprav(k)
    assert all(len_cita(p) for p in h.volania)


def test_pamat_pre_grafiku_a_navod():
    pamat = K.over_krok(k00.KROK, kontext(Pripraveny(meminfo_kb=13 * GIB)))[1]
    assert not pamat.ok and pamat.caka == K.CLOVEK
    for text in (pamat.rada, (DOCS / "POZIADAVKY.md").read_text(encoding="utf-8")):
        assert all(slovo in text for slovo in ("UMA Frame Buffer", "iGPU Memory", "kontrolu zopakujte"))


def test_prazdne_heslo_podla_verzie_powershellu():
    navod = (DOCS / "NAVOD-AGENT.md").read_text(encoding="utf-8")
    moderne, stare = navod.split("PowerShelli 7.3")[1].split("PowerShelli 5.1", 1)
    assert '-N ""' in moderne and """-N '""'""" in stare.splitlines()[0]


@pytest.fixture
def domov(zamok_kroku):
    return _spustac()


def test_jeden_zapis_aj_medzi_roznymi_prikazmi_a_citanie_bezi_dalej(domov, monkeypatch, capsys):
    for meno in dir(domov):
        if meno.startswith("prikaz_"):
            monkeypatch.setattr(domov, meno, lambda args: 0)
    with K.jeden_krok():
        for prikaz in ("sprav 01-stroje", "sprav 01-stroje --tento-strom", "modul zapni svetla", "aktualizuj",
                       "vrat 1", "prijmi-profil", "pamat zmaz 1", "zalohy odlozit", "git odpoj", "siet rada zapnut",
                       "skupina obnov dokonci", "vetva hlavna", "aplikacia odhlas 1", "skusobna vypni"):
            assert domov.main(prikaz.split()) == 2, prikaz
            assert "Krok práve beží, počkajte na riadok Kód" in capsys.readouterr().err
        for prikaz in ("over", "kroky", "dalsi", "plan", "sprav 01-stroje --nasucho", "suhlas", "pamat", "git stav",
                       "kanal navrhy", "skupina stav", "vetva zoznam", "skusobna stav", "zalohy pockaj"):
            assert domov.main(prikaz.split()) == 0, prikaz
    assert domov.main(["sprav", "01-stroje"]) == 0


def test_aktualizacia_odovzda_zamok_len_svojmu_kroku(domov, monkeypatch):
    def spusti(prikaz, env, pass_fds, **volby):
        if "sprav" in prikaz:
            assert pass_fds == (int(env["REDIMO_DOMOV_ZAMOK_FD"]),)
            with monkeypatch.context() as m:
                m.setenv("REDIMO_DOMOV_ZAMOK_FD", str(pass_fds[0]))
                with K.jeden_krok():
                    pass
        else:
            assert not pass_fds and "REDIMO_DOMOV_ZAMOK_FD" not in env
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(stroj.subprocess, "run", spusti)
    a = A.Aktualizacia(kontext(stroj.Lokalny()))
    monkeypatch.setattr(a, "_strom", lambda verzia: "/vydanie")
    with K.jeden_krok():
        a._domov("1", "sprav", "01-stroje")
        a._domov("1", "kroky")
        with pytest.raises(K.KrokBezi):
            with K.jeden_krok():
                pass


@pytest.fixture
def navrat(domov, monkeypatch, tmp_path):
    a = A.Aktualizacia(kontext(), miestny=time.gmtime)
    stav = {"posledna": {"verzia": "2", "cas": 3600, "snimka": "pred", "jednotky": {}}, "snimky": [{"meno": "pred"}]}
    zmeny = []
    monkeypatch.setattr(A, "ZAMOK", str(tmp_path / "aktualizacia.lock"))
    monkeypatch.setattr(A, "nacitaj_stav", lambda: stav)
    monkeypatch.setattr(A, "zapis_stav", lambda **z: zmeny.append(z))
    monkeypatch.setattr(a, "verzia", lambda: "2")
    monkeypatch.setattr(a, "_predosla", lambda: "1")
    monkeypatch.setattr(a, "_navrat", lambda: A.Vysledok(0, "Hotovo."))
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: a.k)
    monkeypatch.setattr(domov, "_ohlas_udrzbu", lambda k, minut: zmeny.append(minut))
    monkeypatch.setattr(A, "Aktualizacia", lambda k, extra: a)
    return a, stav, zmeny


@pytest.mark.parametrize("vstup, vystup, odpoved, kod", [
    (False, True, "áno", 3), (True, False, "áno", 3), (True, True, "nie", 3), (True, True, "", 3), (True, True, "áno", 0)])
def test_vrat_potrebuje_terminal_cas_a_suhlas(domov, navrat, monkeypatch, capsys, vstup, vystup, odpoved, kod):
    a, stav, zmeny = navrat
    riadok = io.StringIO(odpoved)
    monkeypatch.setattr(riadok, "isatty", lambda: vstup)
    monkeypatch.setattr(sys, "stdin", riadok)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: vystup)
    assert domov.main(["vrat", "--json"]) == kod
    von = capsys.readouterr()
    text = json.loads(von.out)["text"] + von.err
    assert all(v in text for v in ("1. 1. o 1:00", "sa stratí", "--len-programy"))
    if kod:
        assert not zmeny
    else:
        assert zmeny[0] == 60 and zmeny[1]["rozrobene"]["snimka"] == "pred" and zmeny[2] == 0


def test_len_programy_urobi_novu_snimku_aj_v_prvy_den(domov, navrat, monkeypatch):
    a, stav, zmeny = navrat
    monkeypatch.setattr(K, "stav", lambda *args: {"01-stroje": "hotovy"})
    monkeypatch.setattr(a, "_plan", lambda *args: [])
    monkeypatch.setattr(a, "_priprav", lambda verzia, kroky, **_: (verzia, "nova"))
    monkeypatch.setattr(a, "_vymen", lambda r, *args: zmeny.append(r) or A.Vysledok(0, "Hotovo."))
    assert domov.main(["vrat", "--len-programy"]) == 0
    assert zmeny == [60, ("1", "nova"), 0]
    assert domov.main(["vrat", "1", "--len-programy"]) == 2


def test_preruseny_navrat_neobide_potvrdenie(domov, navrat):
    a, stav, zmeny = navrat
    stav["rozrobene"] = {**stav["posledna"], "faza": "nasadzuje"}
    assert a.vrat().kod == domov.main(["vrat", "--len-programy"]) == 3
    assert not zmeny


class Baliky(Pripraveny):
    def __init__(self, prerusene=True, kod=0, zamok=""):
        super().__init__()
        self.prerusene, self.kod, self.zamok = prerusene, kod, zamok

    def spusti(self, prikaz, **volby):
        self.volania.append(prikaz)
        if prikaz == ["dpkg", "--audit"]:
            assert volby["cita"] and len_cita(prikaz) and not volby["over"]
            return Vystup(self.kod, "unpacked" if self.prerusene else "", self.zamok if not self.zamok.startswith("/") else "")
        if prikaz == ["lslocks", "-rn", "-o", "PATH"]:
            assert volby["cita"] and len_cita(prikaz)
            return Vystup(0, self.zamok + "\n", "")
        if "--configure" in prikaz:
            assert prikaz == ["env", "DEBIAN_FRONTEND=noninteractive", "dpkg", "--force-confold", "--configure", "-a"]
            self.prerusene = False
        if "apt-get" in prikaz or "-i" in prikaz:
            assert not self.prerusene
        return Vystup(0, "", "")


@pytest.mark.parametrize("instaluj", [k02.KROK._instaluj_baliky, k02.KROK._nastav_bezpecnostne_opravy,
                                      k02.KROK._nastav_qdrant, lambda s: k10.KROK._instaluj(s, "agenti"), k15.KROK._balik])
def test_pred_instalaciou_dokonci_baliky_len_po_preruseni(instaluj):
    s = Baliky()
    instaluj(s)
    assert not s.prerusene and any("apt-get" in p or "-i" in p for p in s.volania)
    s.volania.clear()
    instaluj(s)
    assert not any("--configure" in p for p in s.volania)


@pytest.mark.parametrize("krok, meno, rada", [(k02.KROK, "mozog", "02-mozog"), (k10.KROK, "agenti", "10-agenti"),
                                             (k10.KROK, "mozog", "02-mozog"), (k15.KROK, "mozog", "02-mozog")])
def test_over_rozrobene_baliky_len_ohlasi(krok, meno, rada, monkeypatch):
    k = kontext()
    k.stroje.update(mozog=Baliky(meno == "mozog"), agenti=Baliky(meno == "agenti"))
    monkeypatch.setattr(k10.KROK, "_zapnuty", lambda s: True)
    z = K.over_krok(krok, k)
    assert any(not x.ok and "rozrobené balíky" in x.co and meno in x.co and rada in x.rada and not x.caka for x in z)
    assert k.stroje[meno].prerusene


def test_len_audit_je_citanie_a_nasucho_sa_oprava_len_naplanuje():
    assert len_cita(["dpkg", "--audit"]) and not len_cita(["dpkg", "--configure", "-a"])
    assert not len_cita(["dpkg", "--audit", "--configure", "-a"])
    s = Baliky()
    skuska = Nasucho(s)
    k15.KROK._balik(skuska)
    assert s.prerusene and "--configure" in skuska.zaznam[0]["prikaz"]


def test_neuspesne_dokoncenie_zastavi_instalaciu():
    class Pokazeny(Baliky):
        def spusti(self, prikaz, **volby):
            if "--configure" in prikaz:
                raise ChybaPrikazu("Balík sa nedá nastaviť.")
            return super().spusti(prikaz, **volby)

    s = Pokazeny()
    with pytest.raises(ChybaPrikazu, match="nedá nastaviť"):
        k15.KROK._balik(s)
    assert not any("apt-get" in p for p in s.volania)


def test_pri_chybe_nasadenia_sa_vrati_sam(navrat, monkeypatch):
    a, stav, zmeny = navrat

    def zly_krok(*args):
        raise ChybaPrikazu("Krok zlyhal.")

    monkeypatch.setattr(a, "_sprav_kroky", zly_krok)
    monkeypatch.setattr(a, "_navrat", lambda: A.Vysledok(1, "Vrátené."))
    assert a._vymen({**stav["posledna"], "z_verzie": "1"}, []).text == "Vrátené."
    assert zmeny[0]["rozrobene"]["snimka"] == "pred"


def test_kontrola_pocas_kroku_neprepise_potvrdenia_pristupov(domov, monkeypatch):
    from rd import pristup

    monkeypatch.setattr(domov, "vytvor_kontext", kontext)
    monkeypatch.setattr(K, "nacitaj_kroky", lambda cesta: {k00.KROK.id: k00.KROK})
    monkeypatch.setattr(pristup, "uprac", lambda h: pytest.fail("Kontrola by upratovala počas iného kroku."))
    monkeypatch.setattr(pristup, "prehlad", lambda h: (0 if isinstance(h, stroj.LenCitanie) else 1, [], []))
    with K.jeden_krok():
        assert domov.main(["over"]) == domov.main(["pristup"]) == 0


@pytest.mark.parametrize("kod", [0, 1])
@pytest.mark.parametrize("prerusene", [False, True])
def test_o_oprave_rozhoduje_text_auditu(kod, prerusene):
    s = Baliky(prerusene, kod)
    assert bool(k02.over_baliky(s, "mozog", "02-mozog")) is prerusene
    k02.dokonci_baliky(s)
    assert sum("--configure" in p for p in s.volania) == int(prerusene)
    assert not len_cita(["lslocks", "-rn", "-o", "COMMAND"])


@pytest.fixture
def cakanie_na_baliky(navrat, monkeypatch):
    a, _, _ = navrat
    pauzy = []
    hodiny = SimpleNamespace(monotonic=lambda: sum(pauzy))
    monkeypatch.setattr(A, "time", hodiny)
    monkeypatch.setattr(k02, "time", hodiny)
    a.cakaj = pauzy.append
    return a, pauzy


@pytest.mark.parametrize("zamok", ["/var/lib/dpkg/lock-frontend", "/var/lib/dpkg/lock",
                                  "another process locked the database", "frontend lock was locked by another process"])
def test_nocne_opravy_nevratia_aktualizaciu(cakanie_na_baliky, monkeypatch, zamok):
    a, pauzy = cakanie_na_baliky
    s = Baliky(kod=1, zamok=zamok)
    a.k.stroje.update(mozog=s, agenti=s)

    def stavy(verzia):
        assert sum(pauzy) == 600
        return {"02-mozog": "hotovy", "10-agenti": "hotovy", "15-aplikacia": "hotovy"}

    monkeypatch.setattr(a, "_stavy", stavy)
    assert not a._zle_kroky("2", ["02-mozog", "10-agenti", "15-aplikacia"])
    k02.dokonci_baliky(Nasucho(s))
    assert not any("--configure" in p for p in s.volania)


@pytest.mark.parametrize("aktivna", [True, False])
def test_mariadb_pocas_instalacie_rozhodne_o_kroku(cakanie_na_baliky, monkeypatch, aktivna):
    class Mozog(FalsosnyMozog):
        def spusti(self, prikaz, **volby):
            if prikaz[0] == "lslocks":
                return Vystup(0, "/var/lib/dpkg/lock-frontend", "")
            return super().spusti(prikaz, **volby)

    a, pauzy = cakanie_na_baliky
    s = Mozog(hotovy=True)
    if not aktivna:
        s.aktivne.remove("mariadb")
    a.k.stroje["mozog"] = s

    def stavy(verzia):
        assert sum(pauzy) >= 600
        z = K.over_krok(k02.KROK, a.k)
        assert any(x.ok and "práve beží" in x.co for x in z)
        assert any(x.ok == aktivna and x.co.startswith("MariaDB ") and "aktívna" in x.co for x in z)
        return {"02-mozog": "hotovy" if K.kod(z) == 0 else "pokazeny"}

    monkeypatch.setattr(a, "_stavy", stavy)
    assert a._zle_kroky("2", ["02-mozog"]) == ([] if aktivna else ["02-mozog"])


@pytest.mark.parametrize("krok, meno, chyba", [
    (k10.KROK, "agenti", "chýbajú balíky"), (k10.KROK, "mozog", "chýbajú balíky"),
    (k15.KROK, "mozog", "Server aplikácie na stroji mozog nebeží")])
def test_instalacia_nezakryje_chybu_pracoviska_ani_aplikacie(monkeypatch, krok, meno, chyba):
    k = kontext()
    k.stroje.update(mozog=Baliky(False), agenti=Baliky(False))
    k.stroje[meno].zamok = "/var/lib/dpkg/lock"
    monkeypatch.setattr(k10.KROK, "_zapnuty", lambda s: True)
    z = K.over_krok(krok, k)
    assert any(x.ok and "práve beží" in x.co for x in z)
    assert any(not x.ok and chyba in x.co for x in z)


def test_aktualizacia_po_uvolneni_zamku_hned_kontroluje(navrat, monkeypatch):
    a, _, _ = navrat
    s = Baliky(False, zamok="/var/lib/dpkg/lock")
    a.k.stroje["agenti"] = s

    def uvolni(sekundy):
        assert s.zamok and sekundy == 5
        s.zamok = ""

    a.cakaj = uvolni
    monkeypatch.setattr(a, "_stavy", lambda v: {"10-agenti": "hotovy"})
    assert not a._zle_kroky("2", ["10-agenti"])
    assert s.volania.count(["dpkg", "--audit"]) == 2


def test_chyba_auditu_nezastavi_kontrolu(navrat, monkeypatch):
    class Nedostupny(Baliky):
        def spusti(self, prikaz, **volby):
            self.volania.append(prikaz)
            raise ChybaPrikazu("Stroj neodpovedá.")

    a, _, _ = navrat
    s = Nedostupny()
    a.k.stroje["mozog"] = s
    monkeypatch.setattr(a, "_stavy", lambda v: {"02-mozog": "hotovy"})
    assert not a._zle_kroky("2", ["02-mozog"])
    assert s.volania == [["dpkg", "--audit"]]


@pytest.mark.parametrize("prerusene", [False, True])
def test_instalacia_pocka_a_zopakuje_audit(monkeypatch, prerusene):
    s = Baliky(zamok="/var/lib/dpkg/lock-frontend")

    def uvolni(sekundy):
        assert sekundy == 5 and not any("--configure" in p or "apt-get" in p for p in s.volania)
        s.zamok, s.prerusene = "", prerusene

    monkeypatch.setattr(k02, "time", SimpleNamespace(monotonic=lambda: 0, sleep=uvolni))
    k15.KROK._balik(s)
    assert s.volania.count(["dpkg", "--audit"]) == 2
    assert any("--configure" in p for p in s.volania) is prerusene
    assert any("apt-get" in p for p in s.volania)


def test_instalacia_caka_najviac_desat_minut(monkeypatch):
    s, pauzy = Baliky(zamok="/var/lib/dpkg/lock"), []
    monkeypatch.setattr(k02, "time", SimpleNamespace(monotonic=lambda: sum(pauzy), sleep=pauzy.append))
    with pytest.raises(ChybaPrikazu, match="desiatich minútach"):
        k15.KROK._balik(s)
    assert sum(pauzy) == 600 and all(len_cita(p) for p in s.volania)


@pytest.mark.parametrize("prikaz", ["zalohy zdvihni", "over", "skusobna", "aktualizuj"])
def test_samocinne_behy_vojdu_postupne(domov, monkeypatch, prikaz):
    caka, volny = threading.Event(), threading.Event()
    poradie = []

    def cakaj(sekundy):
        caka.set()
        assert volny.wait(5)

    def vykonaj(args):
        assert stroj.ZAMOK_KROKU_FD.get() is not None
        poradie.append(args.prikaz)
        return 0

    monkeypatch.setattr(K, "time", SimpleNamespace(monotonic=lambda: 0, sleep=cakaj))
    monkeypatch.setattr(domov, "prikaz_" + prikaz.split()[0], vykonaj)
    vysledok = []
    druhy = threading.Thread(target=lambda: vysledok.append(domov.main([*prikaz.split(), "--samo"])))
    try:
        with K.jeden_krok(samo=True):
            druhy.start()
            assert caka.wait(5) and not poradie
            poradie.append("prvý")
    finally:
        volny.set()
        druhy.join(5)
    assert vysledok == [0] and poradie == ["prvý", prikaz.split()[0]]


@pytest.mark.parametrize("prikaz, minuty", [("over", 55), ("zalohy zdvihni", 25), ("aktualizuj", 20)])
def test_samocinna_kontrola_po_limite_povie_preco_nepresla(domov, monkeypatch, capsys, prikaz, minuty):
    pauzy, spravy = [], []
    monkeypatch.setattr(K, "time", SimpleNamespace(monotonic=lambda: sum(pauzy), sleep=pauzy.append))
    monkeypatch.setattr(domov, "vytvor_kontext", kontext)
    monkeypatch.setattr(A, "_program", lambda k, meno, *args, vstup: spravy.append((meno, vstup)) or Vystup(0, "", ""))
    with K.jeden_krok():
        assert domov.main([*prikaz.split(), "--samo"]) == 2
    assert sum(pauzy) == minuty * 60 and f"{minuty} minútach" in capsys.readouterr().err
    if prikaz == "over":
        assert len(spravy) == 1 and spravy[0][0] == A.UPOZORNENIE
        assert "Nočná kontrola" in spravy[0][1] and "55 minútach" in spravy[0][1]
    else:
        assert not spravy


@pytest.mark.parametrize("chyba", [False, True])
def test_nedorucene_upozornenie_ostane_v_zazname(domov, monkeypatch, capsys, chyba):
    def vytvor():
        if chyba:
            raise domov.ChybaNastavenia("Nastavenie chýba.")
        return kontext()

    monkeypatch.setattr(domov, "vytvor_kontext", vytvor)
    monkeypatch.setattr(K, "time", SimpleNamespace(monotonic=iter([0, 0, 3300]).__next__))
    with K.jeden_krok():
        assert domov.main(["over", "--samo"]) == 2
    assert "nepodarilo doručiť" in capsys.readouterr().err


def test_zamky_aj_po_limite_pred_restartom_pockaju_na_zalohu():
    jednotka = (DOCS.parent / "instalacia/hostitel/systemd/redimo-domov-zamky.service").read_text()
    assert "SuccessExitStatus=1 2" in jednotka.splitlines()
    assert "RemainAfterExit=yes" in jednotka.splitlines()
    assert any(r.startswith("ExecStop=") and r.endswith("zalohy pockaj --samo") for r in jednotka.splitlines())


@pytest.mark.parametrize("preruseny", [False, True])
def test_suhlas_neplati_pre_inu_snimku(domov, navrat, monkeypatch, preruseny):
    _, stav, zmeny = navrat
    if preruseny:
        stav["rozrobene"] = {**stav["posledna"], "faza": "nasadzuje"}

    def odpoved(otazka):
        with K.jeden_krok(), A.jediny_beh():
            stav["rozrobene" if preruseny else "posledna"]["snimka"] = "ina"
            stav["snimky"] = [{"meno": "ina"}]
        return "áno"

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(domov, "_spytaj_sa", odpoved)
    assert domov.main(["vrat"]) == 3 and not zmeny


def test_navrat_az_po_suhlase_drzi_oba_zamky(domov, navrat):
    a, _, _ = navrat

    def zacni():
        with pytest.raises(K.KrokBezi), K.jeden_krok():
            pass
        with pytest.raises(A.PraveBezi), A.jediny_beh():
            pass

    assert a.vrat(potvrd=lambda text: True, zacni=zacni, zamok=K.jeden_krok).kod == 0
    with K.jeden_krok():
        assert domov.main(["vrat", "--len-programy"]) == 2


def test_vetva_overi_zapnutu_verziu_po_suhlase(domov, navrat, monkeypatch, tmp_path):
    from rd.vetva import Vetvy

    a, stav, zmeny = navrat
    v = SimpleNamespace(odtlacok="vydanie", vetva=SimpleNamespace(id="vzor"))
    monkeypatch.setattr(a, "_docasny", lambda: contextlib.nullcontext(tmp_path))
    monkeypatch.setattr(Vetvy, "_vydanie", lambda *args: v)
    monkeypatch.setattr(Vetvy, "opis", lambda *args: "Vzor")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)

    def odpoved(otazka):
        with K.jeden_krok(), A.jediny_beh():
            stav["vetva"] = {"id": "ina"}
        return "áno"

    monkeypatch.setattr("builtins.input", odpoved)
    assert domov.main(["vetva", "zapni", "vzor"]) == 3 and not zmeny


@pytest.mark.parametrize("meno", ["mozog", "agenti"])
def test_pred_snimkou_pocka_samocinna_aktualizacia_na_baliky(navrat, monkeypatch, tmp_path, meno):

    a, _, zmeny = navrat
    a.k.stroje[meno] = Baliky(zamok="/var/lib/dpkg/lock-frontend")
    monkeypatch.setattr(K, "stav", lambda *args: {"02-mozog": "hotovy", "10-agenti": "hotovy"})
    monkeypatch.setattr(a, "_over_miesto", lambda *args: None)
    monkeypatch.setattr(a, "_docasny", lambda: contextlib.nullcontext(tmp_path))
    monkeypatch.setattr(a, "_stiahni", lambda *args: None)
    monkeypatch.setattr(a, "_rozbal", lambda *args: None)
    monkeypatch.setattr(a, "_plan", lambda *args: [])
    v = a._nasad(SimpleNamespace(verzia="2", velkost=1, zmeny=[]), {"adresa": ""}, samo=True)
    assert v.kod == 0 and meno in v.text and "o hodinu" in v.text and not zmeny


@pytest.fixture
def terminal(domov, monkeypatch):
    def odpoved(*args):
        with K.jeden_krok():
            return "áno"

    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True, readline=odpoved, read=odpoved))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", odpoved)
    monkeypatch.setattr(domov, "vytvor_kontext", kontext)
    return domov


@pytest.mark.parametrize("prikaz", ["pamat oprav 2", "pamat zmaz vsetko", "siet posli 2", "siet napis",
                                    "skupina pridaj --kod", "skupina napis 2", "skupina hotovo 2"])
def test_vstup_bez_zamku_zapis_pod_zamkom(terminal, monkeypatch, prikaz):
    zapisy = []

    def uloz(k, co, *args, **volby):
        with pytest.raises(K.KrokBezi), K.jeden_krok():
            pass
        zapisy.append(co)
        if prikaz.startswith("skupina"):
            return Vystup(0, "", "")
        if co == "posli":
            assert args == ("2", "precitany")
        return 0, {} if prikaz.startswith("pamat") else ""

    krok = SimpleNamespace(pero=uloz, program=uloz, znenie=lambda k, c: (0, "Text", "precitany"))
    monkeypatch.setattr(K, "nacitaj_kroky", lambda cesta: {"07-pamat": krok, "14-siet": krok})
    monkeypatch.setattr(terminal.Z, "program_skupiny", uloz)
    assert terminal.main([*prikaz.split(), "--json"]) == 0 and len(zapisy) == 1


@pytest.mark.parametrize("zmena", [False, True])
def test_pristup_po_potvrdeni_overi_zhodu(terminal, monkeypatch, zmena):
    from rd import pristup

    p = pristup.Pristup("system", "vzor", "vzor", "cudzi")
    stavy = iter([[p], [] if zmena else [p]])
    zapisy = []
    monkeypatch.setattr(pristup, "vsetky", lambda h: next(stavy))
    monkeypatch.setattr(pristup, "potvrdene", lambda h: {})
    monkeypatch.setattr(pristup, "_zapis", lambda h, moje: zapisy.append((stroj.ZAMOK_KROKU_FD.get(), list(moje))))
    assert terminal.main(["pristup", "moj", p.id]) == (3 if zmena else 0)
    if zmena:
        assert not zapisy
    else:
        assert zapisy[0][0] is not None and zapisy[0][1] == [p.id]


@pytest.mark.parametrize("zmena", [False, True])
def test_vypis_overi_opravnenie_aj_po_odpovedi(terminal, monkeypatch, zmena):
    from rd import udaje

    odpovede = iter(["", "Chýba oprávnenie." if zmena else ""])
    monkeypatch.setattr(udaje, "preco_nie", lambda tty: next(odpovede))
    monkeypatch.setattr(udaje, "uprac", lambda t: None)
    monkeypatch.setattr(udaje, "vyrob", lambda *args: (int(stroj.ZAMOK_KROKU_FD.get() is None), {"vety": []}))
    assert terminal.main(["udaje", "vyber", "--nezasifrovany"]) == (3 if zmena else 0)


def test_schval_po_otazke_drzi_oba_zamky(terminal, monkeypatch, tmp_path):
    from rd import navrhy

    n = dict(stav="caka", cislo=7, odtlacok="povodny", sprava="", rozdiel="", cas="2026-01-01T00:00:00Z",
             popis=[], pozor=[], zmeny=[], profil={}, hostitel=dict(vetva="domov", zrkadlo="vzor", zapis="vzor"))
    monkeypatch.setattr(A, "ZAMOK", str(tmp_path / "aktualizacia.lock"))
    monkeypatch.setattr(K, "nacitaj_kroky", lambda cesta: {"09-moduly": K.Krok()})

    def program(k, co, *args):
        if co == "ukaz":
            return 0, n
        assert co == "pripoj" and args == (7, "povodny")
        with pytest.raises(K.KrokBezi), K.jeden_krok():
            pass
        with pytest.raises(A.PraveBezi), A.jediny_beh():
            pass
        return 1, {"vety": ["Návrh sa zmenil."]}

    monkeypatch.setattr(navrhy, "program", program)
    assert terminal.main(["schval", "7"]) == 1


@pytest.mark.parametrize("prikaz", ["pripoj", "stiahni", "ponukni"])
def test_git_pri_rozhodovani_neblokuje_dom(terminal, monkeypatch, prikaz):
    from rd import git

    zrkadlo = dict(meno="vzor", text="vzor", pripojene=True, host="vzor", samo=False)
    zapis = dict(zrkadlo="vzor", vetva="domov", zapis="vzor", dovod="Zmena")
    monkeypatch.setattr(git, "zosulad", lambda k: (0, {}))
    monkeypatch.setattr(git, "od_hostitelov", lambda k: [])
    monkeypatch.setattr(git, "_novy_pristup", lambda *args: (None, "", ""))
    monkeypatch.setattr(git, "_uzol", lambda s: "")
    hodnoty = iter([zrkadlo, {**zrkadlo, "samo": True}])

    def program(k, co, vstup):
        assert stroj.ZAMOK_KROKU_FD.get() is not None
        if co == "adresa":
            return 0, next(hodnoty)
        if co == "stiahni":
            return 0, {"vety": [], "ponechaj": [zapis]}
        if co == "ponechaj":
            assert vstup["zapis"] == zapis["zapis"]
            return 0, {"vety": []}
        assert co == "ponukni" and vstup["opis"] == "áno"
        return 0, {"mozne": {"doplnky": [], "program": False}}

    monkeypatch.setattr(git, "program", program)
    assert terminal.main(["git", prikaz, "vzor"]) == (3 if prikaz == "pripoj" else 0)


def test_sluzba_po_potvrdeni_neprepise_novsi_zoznam(terminal, monkeypatch, tmp_path):
    from rd import sluzby

    zoznamy = iter([[], [{"meno": "vzor"}]])
    monkeypatch.setattr(sluzby, "ZAMOK", str(tmp_path / "sluzba.lock"))
    monkeypatch.setattr(sluzby, "zoznam", lambda s: next(zoznamy))

    def program(k, co, vstup):
        assert co in ("popis", "over", "ziadost") and stroj.ZAMOK_KROKU_FD.get() is None
        return 0, dict(popis=dict(meno="vzor", nazov="Vzor"), adresa="vzor", odtlacok="vzor", vety=[], chce=[])

    monkeypatch.setattr(sluzby, "program", program)
    assert terminal.main(["sluzba", "pridaj", "vzor"]) == 3


def test_obnova_po_zadani_kodu_overi_stav_znova(terminal, monkeypatch):
    z = terminal.Z
    stavy = iter([False, True])
    monkeypatch.setattr(z, "_over_pred_obnovou", lambda k: next(stavy))
    monkeypatch.setattr(z.k14.KROK, "nasad_na_obnovu", lambda k: "")
    assert terminal.main(["skupina", "obnov"]) == 3


def test_otazka_kanala_v_terminali_neblokuje_krok(terminal, monkeypatch):
    id_ = "-".join("a" * n for n in (8, 4, 4, 4, 12))

    def program(k, co, cislo):
        with K.jeden_krok():
            assert (co, cislo) == ("schval", id_)
        return 0, ""

    monkeypatch.setattr(terminal, "_krok_kanal", lambda: SimpleNamespace(program=program))
    assert terminal.main(["kanal", "schval", id_]) == 0


@pytest.mark.parametrize("jednotka", ["kontrola", "zamky"])
def test_dlhe_cakanie_ani_pomalu_pracu_systemd_neprerusi(jednotka):
    riadky = (DOCS.parent / f"instalacia/hostitel/systemd/redimo-domov-{jednotka}.service").read_text(encoding="utf-8").splitlines()
    assert "TimeoutStartSec=infinity" in riadky
    assert jednotka != "zamky" or "TimeoutStopSec=28min" in riadky


@pytest.mark.parametrize("odpoved, smie", [(None, False), (False, False), (True, True)])
def test_oprava_z_ineho_domu_caka_na_suhlas_s_aktualizaciami(navrat, monkeypatch, odpoved, smie):
    a, _, _ = navrat
    monkeypatch.setattr(A, "suhlas", lambda vec: odpoved)
    monkeypatch.setattr(A, "nacitaj_nastavenie", lambda: {**A.PREDVOLENE, "funkcne": True, "okno": ["00:00", "23:59"]})
    monkeypatch.setattr(A, "nacitaj_stav", dict)
    monkeypatch.setattr(A, "v_okne", lambda cas, okno: True)
    monkeypatch.setattr(a, "_prekazky", set)
    assert a._smiem_opravu() is smie


def test_sluzba_nad_limit_sa_po_potvrdeni_nepripoji(terminal, monkeypatch, tmp_path):
    from rd import sluzby

    plno = [{"meno": f"sluzba-{i}"} for i in range(sluzby.NAJVIAC)]
    zoznamy = iter([plno[:-1], plno])
    monkeypatch.setattr(sluzby, "ZAMOK", str(tmp_path / "sluzba.lock"))
    monkeypatch.setattr(sluzby, "zoznam", lambda s: next(zoznamy))
    monkeypatch.setattr(sluzby, "program", lambda k, co, vstup: (0, dict(popis=dict(meno="vzor", nazov="Vzor"), adresa="vzor",
                                                                        odtlacok="vzor", vety=[], chce=[])))
    assert terminal.main(["sluzba", "pridaj", "vzor"]) == 1
