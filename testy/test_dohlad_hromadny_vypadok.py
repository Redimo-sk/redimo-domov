"""Po výpadku siete sa vracajú zariadenia postupne. V pamäti stačí čas a tri posledné zmiznutia."""
from testy.test_modul_dohlad import dom_s_dohladom, o, vec
from testy.test_modul_dohlad_dopredu import pamat


def test_velky_vypadok_nezaplni_pamat_a_po_navrate_sa_rata_aj_novy_kratky():
    stavy = {f"switch.vzor_{i}": vec("unavailable", zariadenie=f"z{i}") for i in range(50)}
    dom = dom_s_dohladom(stavy, o(12))
    dom.cakaj(65)
    assert len(pamat(dom, "nedavne")) == 3 and not pamat(dom, "vypadky")
    a, b, c = list(stavy)[:3]
    dom.cakaj(120)
    assert not pamat(dom, "nedavne") and not pamat(dom, "vypadky")
    for e in (a, b, c):
        dom.zmen(e, "on")
    dom.zmen(a, "unavailable")
    dom.cakaj(7)
    dom.zmen(a, "on")
    assert pamat(dom, "vypadky") == {"z0": [0, 1, 7]}
    dom.zmen(b, "unavailable")
    dom.zmen(c, "unavailable")
    dom.cakaj(130)
    assert not pamat(dom, "vypadky")
