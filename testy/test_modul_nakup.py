"""Modul nakup: zapísať, prečítať a odškrtnúť. Zoznam úloh je napodobený podľa odpovedí Home Assistanta."""
import pytest

from testy import pomoc_moduly as p

ZOZNAM = "todo.redimo_domov_nakup_zoznam"


class Dom(p.Dom):
    def __init__(self, *veci, oslovovanie="vykanie", je=True):
        d = p.vzor()
        d = p.uprav(d, asistentka=p.uprav(d.asistentka, oslovovanie=oslovovanie))
        self.ulohy, self.je = [], je
        super().__init__(d, {ZOZNAM: "0"}, moduly=("hlas", "nakup"))
        for v in veci:
            self.zapis(v)

    def zapis(self, co, stav="needs_action"):
        self.ulohy.append({"summary": co, "uid": f"u{len(self.ulohy) + 1}", "status": stav})

    @property
    def treba(self):
        return [u["summary"] for u in self.ulohy if u["status"] == "needs_action"]

    def _akcia(self, k, premenne):
        sluzba = self.sablona(k["action"], premenne)
        if not sluzba.startswith("todo."):
            yield from super()._akcia(k, premenne)
            return
        assert k["continue_on_error"] and k["target"] == {"entity_id": ZOZNAM}
        data = self.sablona(k.get("data", {}), premenne)
        if not self.je:
            return
        if sluzba == "todo.add_item":
            self.zapis(str(data["item"]))
        elif sluzba == "todo.update_item":
            next(u for u in self.ulohy if u["uid"] == data["item"])["status"] = data["status"]
        elif sluzba == "todo.remove_completed_items":
            self.ulohy = [u for u in self.ulohy if u["status"] != "completed"]
        else:
            premenne[k["response_variable"]] = {ZOZNAM: {"items": [dict(u) for u in self.ulohy if u["status"] in data["status"]]}}

    def pridaj(self, veci):
        return self.povedz("RedimoDomovNakupPridaj", veci=veci)

    def kupene(self, veci):
        return self.povedz("RedimoDomovNakupKupene", veci=veci)


def test_prida_precita_a_odskrtne():
    dom = Dom()
    assert dom.povedz("RedimoDomovNakupZoznam") == "Nákupný zoznam je prázdny."
    assert dom.pridaj("mlieko") == "Na nákup som zapísala: mlieko."
    assert dom.pridaj("Mlieko a chlieb") == "Na nákup som zapísala: chlieb. Na zozname už je: Mlieko."
    assert dom.treba == ["mlieko", "chlieb"]                                    # rovnaká vec sa nepridá dvakrát
    assert dom.povedz("RedimoDomovNakupZoznam") == "Treba kúpiť: mlieko a chlieb."
    assert dom.kupene("mlieko") == "Odškrtla som: mlieko." and dom.treba == ["chlieb"]
    assert dom.kupene("rožky") == "Na zozname nemám: rožky."
    assert dom.kupene("chlieb") == "Odškrtla som: chlieb. Na zozname už nič neostalo."
    assert dom.kupene("chlieb") == "Nákupný zoznam je prázdny."
    assert dom.pridaj("mlieko") == "Na nákup som zapísala: mlieko." and dom.treba == ["mlieko"]      # včera kúpené treba znova


@pytest.mark.parametrize("veta, veci", [
    ("mlieko chlieb a vajcia", ["mlieko", "chlieb", "vajcia"]),               # čiarky z vety Home Assistant vynechá
    ("mlieko, chlieb, vajcia", ["mlieko", "chlieb", "vajcia"]),               # AI a aplikácia ich pošlú
    ("dve mlieka chlieb a tri kilá zemiakov", ["dve mlieka", "chlieb", "tri kilá zemiakov"]),
    ("toaletný papier a kokosové mlieko", ["toaletný papier", "kokosové mlieko"]),
    ("ešte maslo a aj pomarančový džús", ["maslo", "pomarančový džús"]),
    ("2 l mlieka", ["2 l mlieka"]), ("chlieb a chlieb", ["chlieb"]), ("dve", ["dve"]),
    ("{{ states('lock.vchod') }}", ["states('lock.vchod')"])])                 # text človeka nie je šablóna
def test_viac_veci_v_jednej_vete(veta, veci):
    dom = Dom()
    dom.pridaj(veta)
    assert dom.treba == veci


def test_prazdna_a_nezrozumitelna_veta():
    dom = Dom()
    for veci in ("", " a ", "?!"):
        assert dom.pridaj(veci) == "Nerozumela som, čo mám zapísať. Povedzte napríklad: pridaj mlieko na nákup."
    assert dom.ulohy == [] and "Povedz napríklad" in Dom(oslovovanie="tykanie").pridaj("")


def test_odskrtne_aj_iny_pad_a_pri_nejasnosti_sa_opyta():
    dom = Dom("múku", "kokosové mlieko", "sušené mlieko")
    assert dom.kupene("múka") == "Odškrtla som: múku."
    assert dom.kupene("mlieko") == "Na zozname je kokosové mlieko a sušené mlieko. Povedzte to celým názvom." and len(dom.treba) == 2
    assert dom.kupene("kokosové mlieko a chlieb") == "Odškrtla som: kokosové mlieko. Na zozname nemám: chlieb."
    dom.zapis("mlieko")
    assert dom.kupene("mlieko") == "Odškrtla som: mlieko."                      # presná zhoda má prednosť


@pytest.mark.parametrize("treba, kupene", [
    ("chleba", "chlieb"), ("rožok", "rožky"), ("kilo paradajok", "paradajky"), ("desať vajec", "vajcia"),
    ("kilo cukru", "cukor"), ("zemiaky", "zemiakov"), ("kyslú smotanu", "kyslá smotana"), ("2 l mlieka", "mlieko"),
    ("kuracie prsia", "kuracích pŕs")])
def test_iny_pad_je_ta_ista_vec(treba, kupene):
    dom = Dom(treba)
    assert dom.kupene(kupene) == f"Odškrtla som: {treba}. Na zozname už nič neostalo." and dom.treba == []


@pytest.mark.parametrize("treba, kupene", [("maslo", "mäso"), ("mäso", "maslo"), ("kuracie prsia", "kura"),
                                           ("jablkový džús", "jablká"), ("soľ", "sója"), ("syr", "sirup")])
def test_podobne_slovo_nic_neodskrtne(treba, kupene):
    dom = Dom(treba)
    veta = dom.kupene(kupene)
    assert dom.treba == [treba] and veta.endswith(f"Na zozname nemám: {kupene}."), veta
    if treba in ("maslo", "mäso", "kuracie prsia"):
        assert veta.startswith(f"Na zozname je {treba}. Povedzte to celým názvom.")
    dom.zapis(kupene)
    assert dom.kupene(kupene) == f"Odškrtla som: {kupene}." and dom.treba == [treba]


def test_vsetko_je_kupene_a_v_noci_sa_zoznam_uprace():
    dom = Dom("mlieko", "chlieb")
    assert dom.kupene("všetko") == "Odškrtla som: mlieko a chlieb. Na zozname už nič neostalo."
    assert len(dom.ulohy) == 2                                                  # do noci sa dá vrátiť v aplikácii
    dom.zapis("syr")
    dom.cakaj(12 * 3600)
    assert [u["summary"] for u in dom.ulohy] == ["syr"]


def test_dlhy_zoznam_povie_len_koniec():
    dom = Dom(*(f"vec {i}" for i in range(20)))
    veta = dom.povedz("RedimoDomovNakupZoznam")
    assert veta.startswith("Na zozname je dvadsať vecí. Posledné sú: vec 8, ") and veta.endswith(" a vec 19.")


def test_nedostupny_zoznam_prizna():
    dom = Dom(je=False)
    assert dom.pridaj("mlieko a chlieb") == "Nákupný zoznam sa mi neozýva, nič som nezapísala. Skúste to o chvíľu."
    assert dom.povedz("RedimoDomovNakupZoznam") == "Nákupný zoznam sa mi neozýva. Skúste to o chvíľu."
    assert dom.kupene("mlieko") == "Nákupný zoznam sa mi neozýva, nič som neodškrtla. Skúste to o chvíľu."


@pytest.mark.parametrize("zamer, vec, veta", [("Pridaj", "syr", "zapísala: syr"), ("Kupene", "maslo", "Odškrtla som: maslo")])
def test_ked_zoznam_skonci_necakanou_chybou_netvrdi_ze_je_hotovo(zamer, vec, veta):
    def dej():
        dom = Dom("maslo")
        dom.odpoved = dom.povedz(f"RedimoDomovNakup{zamer}", veci=vec)
        return dom

    def slub(dom, povel):
        urobene = "syr" in dom.treba or "maslo" not in dom.treba
        assert (veta in dom.odpoved) is urobene is (povel is None), dom.odpoved
    p.kazdy_povel(dej, slub)
