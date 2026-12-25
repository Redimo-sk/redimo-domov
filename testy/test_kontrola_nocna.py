"""Nočná samokontrola: človek sa dozvie len o novom probléme, ktorý trvá dve noci, a to raz."""
import configparser
import fcntl
import json
from datetime import datetime
from pathlib import Path

import pytest

from rd import aktualizacia as A
from rd import kontrola, pristup
from rd import kroky as K
from rd import zaloha as Z
from rd.kroky import Krok, Zistenie
from rd.kroky.k13_odovzdanie import Odovzdanie
from rd.odovzdanie import ODOVZDANY
from rd.stroj import Vystup
from testy.test_aktualizacia import ZACIATOK, HaStroj, Mozog
from testy.test_krok_odovzdanie import KLUCE_ROOT, Pocitac, kratky, verejny

REPO = Path(__file__).resolve().parents[1]
NOC = 86400
DOBRE = Zistenie(True, "V poriadku.")


class Skusobny(Krok):
    def __init__(self, id_, zavisi=()):
        self.id, self.zavisi, self.zistenia, self.volani = id_, zavisi, [DOBRE], 0

    def over(self, k):
        self.volani += 1
        if isinstance(self.zistenia, Exception):
            raise self.zistenia
        return self.zistenia


class Ha(HaStroj):
    meno = "ha"


class Dom:
    def __init__(self):
        self.mozog, self.t = Mozog(), ZACIATOK
        self.kroky = {k.id: k for k in (Skusobny("01-a"), Skusobny("02-b", ("01-a",)), Skusobny("03-c"))}
        self.k = K.Kontext({"hostitel": Pocitac(), "ha": Ha(), "mozog": self.mozog}, {}, None, print)

    def noc(self, po=NOC):
        self.t += po
        return kontrola.nocna(self.k, self.kroky, cas=lambda: self.t)

    def pokaz(self, id_, *co):
        self.kroky[id_].zistenia = [Zistenie(False, c, "Opravte to.") for c in co] or [DOBRE]


@pytest.fixture
def dom(tmp_path, monkeypatch):
    monkeypatch.setattr(kontrola, "STAV_SUBOR", str(tmp_path / "kontrola.json"))
    monkeypatch.setattr(A, "ZAMOK", str(tmp_path / "zamok"))
    return Dom()


def test_problem_povie_druhu_noc_a_len_raz(dom):
    dom.pokaz("03-c", "Záloha má 27 h.")
    assert dom.noc().kod == 1 and dom.mozog.spravy == []
    dom.pokaz("03-c", "Záloha má 51 h.")                    # iné číslo, ten istý problém
    assert dom.noc().udaje["nove"] == ["Záloha má 51 h."]
    assert dom.mozog.spravy == ["Záloha má 51 h. Čo s tým: Opravte to."]
    dom.noc()
    assert len(dom.mozog.spravy) == 1
    dom.pokaz("03-c")
    assert dom.noc().kod == 0
    dom.pokaz("03-c", "Záloha má 27 h.")                    # vrátil sa: znova až po dvoch nociach
    dom.noc()
    assert len(dom.mozog.spravy) == 1
    dom.noc()
    assert len(dom.mozog.spravy) == 2


def test_kratky_vypadok_ani_dva_behy_za_jednu_noc_cloveka_nebudia(dom):
    dom.pokaz("03-c", "Nejde to.")
    dom.noc()
    dom.noc(po=3600)
    dom.pokaz("03-c")
    dom.noc()
    assert dom.mozog.spravy == []


def test_povie_pricinu_nie_nasledky(dom):
    dom.pokaz("01-a", "Stroj nebeží.")
    dom.pokaz("02-b", "Hlas nejde.")
    dom.noc(), dom.noc()
    assert dom.mozog.spravy == ["Stroj nebeží. Čo s tým: Opravte to."]


def test_o_brane_ktoru_ohlasil_strazca_hlasu_nepise_druhykrat(dom, monkeypatch):
    """Strážca píše po štvrťhodine. Čo sa mu ohlásiť nepodarilo, povie po dvoch nociach táto kontrola."""
    stav, povodne = [], dom.mozog.spusti

    def spusti(prikaz, **k):
        return Vystup(0, json.dumps(stav), "") if prikaz == [kontrola.STRAZCA, "stav"] else povodne(prikaz, **k)
    monkeypatch.setattr(dom.mozog, "spusti", spusti)
    dom.kroky["03-c"].zistenia = [Zistenie(False, "Brána modelov neodpovedá.", "Pozrite záznam.", strazi=True),
                                  Zistenie(False, "Ochrana portu neplatí.", "Zopakujte krok.")]
    stav[:] = [{"id": "strazca", "ok": True}, {"id": "brana", "ok": True, "povedane": True}]
    dom.noc(), dom.noc()
    assert dom.mozog.spravy == ["Ochrana portu neplatí. Čo s tým: Zopakujte krok."]
    stav[1]["povedane"] = False
    dom.noc()
    assert dom.mozog.spravy[1:] == ["Brána modelov neodpovedá. Čo s tým: Pozrite záznam."]


def test_do_domu_posle_vsetko_co_nasla_hned_prvu_noc(dom, monkeypatch):
    """Kto sa opýta, čo je v neporiadku, nemá čakať dve noci. O bráne modelov hovorí strážca hlasu sám."""
    prislo, povodne = [], dom.mozog.spusti

    def spusti(prikaz, **k):
        if prikaz != [kontrola.STRAZCA, "kontrola"]:
            return povodne(prikaz, **k)
        prislo.append(json.loads(k["vstup"]))
        return Vystup(1, "", "starší strážca príkaz nepozná")
    monkeypatch.setattr(dom.mozog, "spusti", spusti)
    dom.kroky["01-a"].zistenia = [Zistenie(True, "Zálohu ste odložili.", priznaj=True)]
    dom.kroky["03-c"].zistenia = [Zistenie(False, "Disk je plný.", "Uvoľnite miesto."),
                                  Zistenie(False, "Brána.", "x", strazi=True)]
    assert dom.noc().kod == 1
    assert prislo == [{"cas": int(dom.t), "nalezy": [{"co": "Disk je plný.", "rada": "Uvoľnite miesto."},
                                                     {"co": "Zálohu ste odložili.", "rada": ""}]}]
    dom.kroky["01-a"].zistenia = dom.kroky["03-c"].zistenia = [DOBRE]
    assert dom.noc().kod == 0 and prislo[-1]["nalezy"] == []
    del dom.k.stroje["mozog"]
    assert dom.noc().kod == 0


def test_nedorucena_sprava_sa_skusi_dalsiu_noc(dom):
    dom.pokaz("03-c", "Nejde to.")
    dom.noc()
    dom.mozog.odpoveda = False
    dom.noc()
    dom.mozog.odpoveda = True
    dom.noc()
    assert len(dom.mozog.spravy) == 1


def test_ze_sa_dom_po_vypadku_zdvihol_sam_povie_raz_jednou_vetou(dom):
    h = dom.k.stroje["hostitel"]
    kedy = int(datetime(2027, 2, 5, 3, 40).timestamp())
    Z.zapis_stav(h, zdvihnute={"cas": kedy, "stroje": ["redimo-domov-mozog"]}, uloha={"cisla": [1]})
    dom.mozog.odpoveda = False
    assert dom.noc().kod == 0 and "zdvihnute" in Z.nacitaj_stav(h)              # nedoručené počká na ďalšiu noc
    dom.mozog.odpoveda = True
    dom.noc(), dom.noc()
    assert dom.mozog.spravy == ["Počítač sa vypol uprostred zálohy a stroj redimo-domov-mozog ostal zamknutý, 5. 2. o 3:40 ho dom "
                                "sám odomkol a zapol, nemusíte robiť nič."]
    assert Z.nacitaj_stav(h) == {"uloha": {"cisla": [1]}}
    Z.zapis_stav(h, zdvihnute={"cas": kedy, "stroje": ["a", "b"]})
    dom.noc()
    assert "stroje a a b ostali zamknuté" in dom.mozog.spravy[1] and "ich dom sám" in dom.mozog.spravy[1]


def test_naraz_najviac_tri_vety_a_chyba_kroku_nezastavi_ostatne(dom):
    dom.kroky["01-a"].zistenia = RuntimeError("Stroj mlčí.")
    dom.pokaz("03-c", "Prvý.", "Druhý.", "Tretí.")
    dom.noc(), dom.noc()
    assert dom.mozog.spravy[0].count("Čo s tým") == 3 and "Krok 01-a sa nedá skontrolovať: Stroj mlčí." in dom.mozog.spravy[0]
    assert dom.mozog.spravy[0].endswith("Ostatné (1) vypíše príkaz bin/domov over.")


def test_zaverecny_krok_neopakuje_kontrolu_ostatnych(dom):
    class Zaver(Skusobny):
        def vlastne(self, k):
            return [Zistenie(False, "Doklad je starý.", "Opravte to.")]

        def over(self, k):
            raise AssertionError("ostatné kroky už skontrolované sú")
    dom.kroky["13-z"] = Zaver("13-z")
    assert dom.noc().text == "Doklad je starý." and dom.kroky["01-a"].volani == 1


def test_odlozenu_zalohu_prizna_kazdu_noc_ale_cloveka_nebudi(dom):
    dom.kroky["03-c"].zistenia = [Zistenie(True, "Zálohu ste odložili.", priznaj=True)]
    dom.noc()
    v = dom.noc()
    assert (v.kod, v.text) == (0, "Všetko ostatné je v poriadku.\nZálohu ste odložili.") and dom.mozog.spravy == []
    dom.pokaz("01-a", "Stroj nebeží.")
    assert dom.noc().text == "Stroj nebeží.\nZálohu ste odložili."


class Zaver(Skusobny):
    """Odovzdanie tak, ako ho nechal agent: hotové je všetko okrem jeho kľúča."""
    posledny, zdrzi = True, Odovzdanie.zdrzi

    def vlastne(self, k):
        return self.zistenia


@pytest.fixture
def zaver(dom, tmp_path):
    dom.kroky.update({"13-z": Zaver("13-z"), "15-c": Skusobny("15-c")})
    dom.pokaz("13-z", "Do počítača sa dá prihlásiť cudzím kľúčom.")
    dom.k.nastavenie["stav_subor"] = str(tmp_path / "instalacia.json")
    K.zapis_stav(dom.k.nastavenie["stav_subor"], "13-z", dom.kroky["13-z"].zistenia)
    return dom


def test_po_odobrati_pristupu_dom_raz_povie_ze_je_odovzdany(zaver):
    pripomienka = "Do počítača sa dá prihlásiť cudzím kľúčom. Čo s tým: Opravte to."
    for spravy in ([], [pripomienka], [pripomienka]):                    # prístup trvá: raz po dvoch nociach
        assert zaver.noc().kod == 1 and zaver.mozog.spravy == spravy
    zaver.pokaz("13-z")
    zaver.mozog.odpoveda = False                                         # čo sa nedoručilo, povie ďalšiu noc
    zaver.noc()
    assert not K.zaznam(zaver.k, "13-z")["ok"]
    zaver.mozog.odpoveda = True
    for _ in range(3):
        assert zaver.noc().kod == 0 and zaver.mozog.spravy == [pripomienka, ODOVZDANY]
    assert K.zaznam(zaver.k, "13-z")["ok"]                               # aktualizácia ho už berie ako hotový
    # Agent sa vrátil a krok spustil znova. Keď o prístup príde, človek to má vedieť aj tentoraz.
    K.zapis_stav(zaver.k.nastavenie["stav_subor"], "13-z", [Zistenie(False, "Cudzí kľúč.")])
    zaver.noc()
    assert zaver.mozog.spravy[2:] == [ODOVZDANY]


def test_odovzdany_nie_je_dom_v_ktorom_nieco_podstatne_nejde(zaver):
    zaver.pokaz("13-z")
    zaver.pokaz("03-c", "Svetlá nejdú.")
    zaver.noc()
    zaver.pokaz("03-c")
    zaver.kroky["13-z"].zavisi = ("01-a",)
    zaver.pokaz("01-a", "Stroj nebeží.")                                 # záverečný krok sa vtedy ani nepozrie
    zaver.noc()
    assert zaver.mozog.spravy == []
    zaver.pokaz("01-a")
    zaver.pokaz("15-c", "Aplikácia chýba.")                              # neskorší krok odovzdanie nezdrží
    assert zaver.noc().kod == 1 and zaver.mozog.spravy == [ODOVZDANY]


def test_na_kluc_ktory_zmizol_a_vratil_sa_sa_noc_pyta_znova(zaver):
    h, jana = zaver.k.stroje["hostitel"], {KLUCE_ROOT[0]: f"ssh-ed25519 {verejny('jana')} jana".encode()}
    zaver.kroky["13-z"].vlastne = lambda k: pristup.zistenia(k.stroje["hostitel"])
    h.subory.update(jana)
    assert pristup.potvrd(h, kratky("jana"), lambda otazka: True)[0] == 0 and zaver.noc().kod == 0
    del h.subory[KLUCE_ROOT[0]]
    assert zaver.noc().kod == 0 and pristup.potvrdene(h) == {}
    h.subory.update(jana)
    v = zaver.noc()
    assert v.kod == 1 and "K počítaču má prístup niekto cudzí: kľúč „jana“" in v.text


def test_pocas_aktualizacie_sa_nekontroluje(dom):
    dom.pokaz("03-c", "Nejde to.")
    with open(A.ZAMOK, "w", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert dom.noc().kod == 0
    assert dom.kroky["03-c"].volani == 0


def test_pokazeny_stav_zacne_odznova(dom):
    Path(kontrola.STAV_SUBOR).write_text("[]", encoding="utf-8")
    dom.pokaz("03-c", "Nejde to.")
    dom.noc()
    assert dom.mozog.spravy == [] and len(kontrola.nacitaj_stav()) == 1


def test_jednotky_spustaju_nocnu_kontrolu_raz_denne():
    def jednotka(meno):
        c = configparser.ConfigParser(interpolation=None)
        c.optionxform = str
        c.read_string((REPO / "instalacia/hostitel/systemd" / meno).read_text(encoding="utf-8"))
        return c
    sluzba, casovac = jednotka("redimo-domov-kontrola.service"), jednotka("redimo-domov-kontrola.timer")
    assert sluzba["Service"]["ExecStart"] == "/usr/bin/python3 -I -B /opt/redimo-domov/bin/domov over --samo"
    assert casovac["Timer"]["OnCalendar"] == "*-*-* 01:20" and casovac["Install"]["WantedBy"] == "timers.target"
