"""Nočná kontrola pred posúdením domu uprace zálohy, ktoré výpadok prúdu nechal rozpísané."""
import os

from testy.test_kontrola_nocna import dom  # noqa: F401  (spoločný falošný dom)
from testy.test_krok_odovzdanie import Pocitac
from testy.test_zaloha import VM, SDiskom


class PocitacSDiskom(SDiskom, Pocitac):
    pass


def _s_rozpisanou(dom, tmp_path):  # noqa: F811
    h = dom.k.stroje["hostitel"] = PocitacSDiskom(tmp_path)
    h.pridaj(VM)
    os.utime(h.dump / VM, (dom.t, dom.t))
    dom.k.hlasenia = []
    dom.k.zapis = dom.k.hlasenia.append
    return h


def test_noc_zmaze_rozpisanu_zalohu_zapise_to_a_cloveku_nepise(dom, tmp_path):  # noqa: F811
    h = _s_rozpisanou(dom, tmp_path)
    assert dom.noc(po=23 * 3600).kod == 0 and h.ostalo() == [VM]               # vek sa ráta podľa hodín kontroly
    assert dom.noc(po=2 * 3600).kod == 0 and h.ostalo() == []
    assert len(dom.k.hlasenia) == 1 and "uvoľnilo 3 MB" in dom.k.hlasenia[0] and dom.mozog.spravy == []


def test_neuspesne_upratanie_kontrolu_nezastavi(dom, tmp_path):  # noqa: F811
    h = _s_rozpisanou(dom, tmp_path)
    h.zlyhaj["rm "] = "Read-only file system"
    v = dom.noc(po=25 * 3600)
    assert v.kod == 0 and v.text == "Všetko je v poriadku." and dom.kroky["03-c"].volani == 1
    assert h.ostalo() == [VM] and "nepodarilo zmazať" in dom.k.hlasenia[0] and dom.mozog.spravy == []
