"""Zaradenie skupiny pri pridaní zariadenia a zásah človeka počas hrania."""
from types import SimpleNamespace

from testy import pomoc_moduly as p
from testy.test_hudba_film import KUCHYNA, OBYVACKA, SKUPINA, skupina
import kardea_zariadenia


def test_navrh_iba_pre_samostatnu_skupinu_beznych_reproduktorov():
    profil = p.uprav(p.vzor(), moduly={"hudba": True}, roly={})
    nove = [{"entita": SKUPINA, "oblast": "vzor_obyvacka", "trieda": "speaker"}]
    dom = SimpleNamespace(atributy={SKUPINA: {}}, druhy=dict.fromkeys([SKUPINA, KUCHYNA, OBYVACKA], {}))

    def navrh(clenovia):
        dom.atributy[SKUPINA]["group_members"] = clenovia
        return kardea_zariadenia.doplnene(profil, p.nacitane(), nove, dom)[0]

    assert not navrh([]) and not navrh([SKUPINA, KUCHYNA]) and not navrh([KUCHYNA] * 2)
    assert navrh([KUCHYNA, OBYVACKA]) == {"hudba.skupina": [SKUPINA]}
    dom.druhy[OBYVACKA] = {"nezname": True}
    assert not navrh([KUCHYNA, OBYVACKA])


def test_po_zasahu_cloveka_skupina_uz_nepusti_dalsiu_skladbu():
    d = skupina()
    d.povel("Pusti", izba="dom", co="hudba")
    d.cakaj(12)
    assert d.zaznam(SKUPINA)["stav"] == "hra"
    d.zmen(KUCHYNA, "playing", media_content_id="vlastna")
    assert not d.zaznam(SKUPINA)
    d.cakaj(190)
    assert len(d.pustene(SKUPINA)) == 1 and d.states(KUCHYNA) == "playing"
