"""Modul agenti: želanie sa len zapíše, zoznam a počet návrhov sa povie. Zoznam úloh je napodobený podľa Home Assistanta."""
import pytest

from testy import pomoc_moduly as p

ZOZNAM, POCET = "todo.redimo_domov_agenti_zelania", "input_number.redimo_domov_agenti_navrhy"
SVETLO = "nech sa svetlo na chodbe zhasína skôr"


class Dom(p.Dom):
    def __init__(self, oslovovanie="vykanie", navrhy="0"):
        d = p.vzor()
        d = p.uprav(d, asistentka=p.uprav(d.asistentka, oslovovanie=oslovovanie))
        self.ulohy, self.je = [], True
        super().__init__(d, {ZOZNAM: "0", POCET: navrhy}, moduly=("hlas", "agenti"))

    def _akcia(self, k, premenne):
        sluzba = self.sablona(k["action"], premenne)
        if not sluzba.startswith("todo."):
            yield from super()._akcia(k, premenne)
            return
        assert k["continue_on_error"] and k["target"] == {"entity_id": ZOZNAM}
        data = self.sablona(k.get("data", {}), premenne)
        if self.je and sluzba == "todo.add_item":
            self.ulohy.append({"summary": data["item"], "uid": str(len(self.ulohy)), "status": "needs_action",
                               "description": data["description"]})
        elif self.je and sluzba == "todo.get_items":
            assert data == {"status": ["needs_action"]}
            premenne[k["response_variable"]] = {ZOZNAM: {"items": list(self.ulohy)}}


def test_zelanie_sa_zapise_raz_a_nic_nespusti():
    dom = Dom()
    assert dom.povedz("RedimoDomovAgentiZelanie", co=SVETLO) == f"Zapísala som pre agenta: {SVETLO}. Keď ho spustíte, nájde to."
    assert [(u["summary"], u["description"]) for u in dom.ulohy] == [(SVETLO, "14. 1. 2026")]
    assert dom.povedz("RedimoDomovAgentiZelanie", co=SVETLO.capitalize()) == "To už mám pre agenta zapísané."
    assert len(dom.ulohy) == 1
    assert "Nerozumela som" in dom.povedz("RedimoDomovAgentiZelanie", co=" ") and len(dom.ulohy) == 1
    assert dom.volania == []                                          # okrem zoznamu sa ničoho nedotkne


def test_zoznam_povie_co_agent_ma():
    dom = Dom("tykanie")
    assert "Agent nemá zapísané nič. Povedz napríklad" in dom.povedz("RedimoDomovAgentiZoznam")
    for i in range(6):
        dom.povedz("RedimoDomovAgentiZelanie", co=f"vec {i}")
        if i == 0:
            assert dom.povedz("RedimoDomovAgentiZoznam") == "Agent má zapísané jedno želanie: vec 0."
    assert dom.povedz("RedimoDomovAgentiZoznam") == (
        "Agent má zapísané šesť želaní. Posledné sú: vec 1; vec 2; vec 3; vec 4; vec 5.")


@pytest.mark.parametrize("pocet, veta", [
    ("0", "Žiadny návrh na rozhodnutie nečaká."), ("1.0", "Čaká jeden návrh od agenta. Pozrite si ho"),
    ("3", "Čakajú tri návrhy od agenta. Pozrite si ich"), ("unknown", "Žiadny návrh")])
def test_pocet_navrhov(pocet, veta):
    assert veta in Dom(navrhy=pocet).povedz("RedimoDomovAgentiNavrhy")


def test_bez_zoznamu_netvrdi_ze_zapisala():
    dom = Dom()
    dom.je = False
    for veta in (dom.povedz("RedimoDomovAgentiZelanie", co=SVETLO), dom.povedz("RedimoDomovAgentiZoznam")):
        assert "sa mi neozýva" in veta and "10-agenti" in veta and "Zapísala som" not in veta


def test_ked_zoznam_skonci_necakanou_chybou_netvrdi_ze_zapisala():
    def dej():
        dom = Dom()
        dom.odpoved = dom.povedz("RedimoDomovAgentiZelanie", co=SVETLO)
        return dom

    def slub(dom, povel):
        assert ("Zapísala som" in dom.odpoved) is (len(dom.ulohy) == 1) is (povel is None), dom.odpoved
    p.kazdy_povel(dej, slub)
