"""Nočná samokontrola: človek sa dozvie len o novom probléme, ktorý trvá dve noci, a to raz."""
import configparser
import fcntl
from pathlib import Path

import pytest

from rd import aktualizacia as A
from rd import kontrola
from rd import kroky as K
from rd.kroky import Krok, Zistenie
from testy.test_aktualizacia import ZACIATOK, HaStroj, Mozog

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
        self.k = K.Kontext({"hostitel": None, "ha": Ha(), "mozog": self.mozog}, {}, None, print)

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


def test_nedorucena_sprava_sa_skusi_dalsiu_noc(dom):
    dom.pokaz("03-c", "Nejde to.")
    dom.noc()
    dom.mozog.odpoveda = False
    dom.noc()
    dom.mozog.odpoveda = True
    dom.noc()
    assert len(dom.mozog.spravy) == 1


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
    assert sluzba["Service"]["ExecStart"] == "/opt/redimo-domov/bin/domov over --samo"
    assert casovac["Timer"]["OnCalendar"] == "*-*-* 01:20" and casovac["Install"]["WantedBy"] == "timers.target"
