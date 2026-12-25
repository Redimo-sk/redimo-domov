"""Denník domu: čo urobila automatizácia, čo človek a čo z toho prežije reštart. Skutočná je integrácia, čas je virtuálny."""
import asyncio
import sys
from types import SimpleNamespace

import pytest

from testy import pomoc_ha as ph
from testy.pomoc_ha import Kontext
from testy.test_ha_dnes import CLENKA
from testy.test_ha_straz import beh, domacnost, nastavenie, spusti

SENZOR, ZAPIS = "sensor.redimo_domov_samokontrola", "redimo_domov_samokontrola_zapis"
PRAZDNY = ("redimo_domov_svetla_prazdny_dom", "Svetlá: zhasnúť prázdny dom")
A, B = "light.vzor_a", "light.vzor_b"
VLASTNA = ("vlastna", "Vlastná automatizácia")


class Dom:
    def __init__(self, ha):
        self.ha = ha

    def spust(self, automatizacia=PRAZDNY, zdroj="state of person.vzor", rodic=None):
        """Beh automatizácie tak, ako ho ohlási Home Assistant. Vráti kontext, ktorý nesú jej povely."""
        id_, meno = automatizacia
        kontext = Kontext(parent_id=rodic and rodic.id)
        data = {"name": meno, "entity_id": "automation.x", "source": zdroj, "item_id": id_}
        self.ha.udalost("automation_triggered", data, kontext)
        return kontext

    def zmen(self, eid, stav, kontext=None, **atributy):
        self.ha.stav(eid, stav, kontext or Kontext(), **atributy)

    async def riadky(self):
        """Čo integrácia poslala modulu naposledy; senzor si to zapamätá ako skutočný."""
        await self.ha.posun(3)
        dom = [d["dom"] for typ, d in self.ha.vyslane if typ == ZAPIS][-1]
        self.ha.stavy[SENZOR].attributes["dom"] = dom
        return {(r["kluc"].removeprefix("redimo_domov_"), r["co"]): (r["behov"], r["n"], r["kde"]) for r in dom["riadky"]}


def skus(monkeypatch, praca, *, senzor=True, ha=None):
    ha = ha or domacnost()
    if senzor and SENZOR not in ha.stavy:
        ha.stav(SENZOR, "x", friendly_name="Samokontrola")
    for eid in (A, B):
        ha.pridaj(eid, eid, "on")

    async def cele(ha, domov, modul):
        await praca(Dom(ha))
    beh(monkeypatch, cele, ha=ha)
    return ha


def test_zapise_co_zmenila_automatizacia_a_kolkokrat(monkeypatch):
    async def praca(dom):
        assert await dom.riadky() == {}
        k = dom.spust()
        dom.zmen(A, "off", k)
        dom.zmen(B, "off", k)
        assert await dom.riadky() == {("svetla_prazdny_dom", "light off"): (1, 2, [A, B])}
        dom.zmen(A, "on")                                                   # rozsvietil človek vypínačom
        dom.zmen(A, "off", dom.spust())
        assert await dom.riadky() == {("svetla_prazdny_dom", "light off"): (2, 1, [A])}
        (r,) = dom.ha.vyslane[-1][1]["dom"]["riadky"]
        assert (r["den"], r["meno"], r["cas"]) == ("2026-01-02", PRAZDNY[1], 1767323045)
    skus(monkeypatch, praca)


def test_clovek_hlas_ani_tlacidlo_nie_su_dom(monkeypatch):
    async def praca(dom):
        dom.zmen(A, "off", Kontext("ucet-jana"))
        dom.zmen(A, "on")
        gombik = ("vlastna", "Vypínač v kuchyni")
        dom.zmen(A, "off", dom.spust(gombik, "state of event.kuchyna_gombik"))
        dom.zmen(B, "off", dom.spust(gombik, "event 'zha_event'"))
        assert await dom.riadky() == {}
        dom.zmen(A, "on", dom.spust(("vlastna", "Večer rozsvieť"), "time"))
        assert await dom.riadky() == {("vlastna", "light on"): (1, 1, [A])}
    skus(monkeypatch, praca)


@pytest.mark.parametrize("zdroj, clovek", [
    ("state of input_button.vzor_gombik", True), ("state of button.vzor_gombik", True), ("state of input_boolean.vzor", True),
    ("state of switch.vzor_stena", True), ("numeric state of input_number.vzor", True), ("input_button.vzor via template", True),
    ("state of binary_sensor.vzor_vstup", True), ("state of binary_sensor.vzor_rele", True),
    ("mqtt topic vzor/kuchyna/action", True), ("mqtt topic vzor/teplota", False),
    ("state of binary_sensor.vzor_pohyb", False), ("state of binary_sensor.redimo_domov_vzor", False),
    ("numeric state of sensor.vzor", False), ("state of person.vzor", False), ("time pattern", False), ("sunset", False),
    ("state of event.vzor_gombik", True), ("event 'zha_event'", True),
    ("state of event.redimo_domov_vzor", False), ("event 'redimo_domov_vzor'", False)])
def test_co_spustil_clovek_tlacidlom_si_dom_nepripise(monkeypatch, zdroj, clovek):
    async def praca(dom):
        dom.ha.pridaj("binary_sensor.vzor_vstup", "Vstup")
        dom.ha.pridaj("binary_sensor.vzor_rele", "Vstup relé", trieda="power")
        dom.ha.pridaj("binary_sensor.vzor_pohyb", "Pohyb", trieda="motion")
        dom.ha.pridaj("binary_sensor.redimo_domov_vzor", "Šablóna modulu")
        dom.zmen(A, "off", dom.spust(VLASTNA, zdroj))
        assert await dom.riadky() == ({} if clovek else {("vlastna", "light off"): (1, 1, [A])})
    skus(monkeypatch, praca)


def test_pomocnik_ktory_prepol_dom_nie_je_clovek(monkeypatch):
    """Jedna automatizácia zapne pomocníka a ten spustí druhú. Oboje urobil dom. Keď prvú spustil človek, nie je to ani jedno."""
    async def praca(dom):
        prva = dom.spust(VLASTNA, "time")
        dom.zmen(A, "off", dom.spust(("druha", "Druhá"), "state of input_boolean.vzor", rodic=prva))
        prva = dom.spust(VLASTNA, "state of input_button.vzor")
        dom.zmen(B, "off", dom.spust(("tretia", "Tretia"), "state of input_boolean.vzor", rodic=prva))
        assert await dom.riadky() == {("druha", "light off"): (1, 1, [A])}
    skus(monkeypatch, praca)


def test_snimac_modulu_bez_triedy_je_snimac_a_tlacidlo_doplnku_tlacidlo(monkeypatch):
    async def praca(dom):
        dom.ha.pridaj("binary_sensor.vzor_vstup", "Snímač bez triedy")
        dom.zmen(A, "off", dom.spust(("redimo_domov_svetla_pohyb_kuchyna", "Pohyb"), "state of binary_sensor.vzor_vstup"))
        dom.zmen(B, "off", dom.spust(("redimo_domov_doplnok_vzor", "Doplnok"), "state of binary_sensor.vzor_vstup"))
        assert await dom.riadky() == {("svetla_pohyb_kuchyna", "light off"): (1, 1, [A])}
    skus(monkeypatch, praca)


@pytest.mark.parametrize("kto, smie", [
    ("člen", True), ("dieťa", False), ("hosť", False), ("hlasová jednotka", False), ("cudzí účet", False),
    ("členstvo skončilo", False), ("členovia sa nenačítali", False), ("súhrn dňa sa nenačítal", False)])
def test_o_ludoch_sa_dozvie_len_ten_komu_to_povie_aj_suhrn_dna(monkeypatch, kto, smie):
    """Otázka ide celou cestou: veta s účtom človeka, zámer, skript modulu a služba integrácie."""
    odpovede = []

    async def zamer(hass, platforma, typ, sloty=None, text=None, context=None):
        odpovede.append(await hass.sluzby["redimo_domov.dennik_smie"](SimpleNamespace(data={}, context=context)))

    async def praca(ha, domov, modul):
        clen = {**CLENKA, **{"hosť": {"uloha": "host"}, "členstvo skončilo": {"do": "2025-12-24T00:00:00Z"},
                             "dieťa": {"uloha": "dieta", "smie": {"vidiet": ["detska"], "ludia": False}}}.get(kto, {})}
        domov.clenovia.snimka = {"dom": None, "clenovia": [clen]}
        if kto == "členovia sa nenačítali":
            domov.clenovia = domov.strazca.ziadatel = None
        if kto == "súhrn dňa sa nenačítal":
            domov.dnes = None
        ucet = {"hlasová jednotka": None, "cudzí účet": "ucet-cudzi"}.get(kto, CLENKA["ucet"])
        await sys.modules["homeassistant.helpers.intent"].async_handle(
            ha, "conversation", "RedimoDomovSamokontrolaDnes", {}, "čo si dnes robila", Kontext(ucet))
        assert odpovede == [{"ludia": smie}]
    monkeypatch.setattr(ph, "_moduly", lambda povodne=ph._moduly: {**(m := povodne()), "homeassistant.helpers.intent": {
        **m["homeassistant.helpers.intent"], "async_handle": zamer}})
    beh(monkeypatch, praca)


def test_zmena_cez_ine_zariadenie_patri_povodnej_automatizacii(monkeypatch):
    """Termostat zapne zásuvku vlastným povelom, jeho rodičom je beh automatizácie."""
    async def praca(dom):
        dom.ha.pridaj("switch.vzor_kotol", "Kotol", "off")
        k = dom.spust(("redimo_domov_kurenie_izby", "Kúrenie"))
        dom.zmen("switch.vzor_kotol", "on", Kontext(parent_id=k.id))
        assert await dom.riadky() == {("kurenie_izby", "switch on"): (1, 1, ["switch.vzor_kotol"])}
    skus(monkeypatch, praca)


@pytest.mark.parametrize("eid, stavy, co", [
    ("climate.vzor", [("heat", {"temperature": 21}), ("heat", {"temperature": 17.5})], "climate down"),
    ("climate.vzor", [("heat", {"temperature": 17}), ("heat", {"temperature": 21})], "climate up"),
    ("climate.vzor", [("heat", {"temperature": 17}), ("off", {"temperature": 17})], "climate off"),
    ("climate.vzor", [("heat", {"temperature": 17}), ("heat", {"temperature": 17, "current_temperature": 20})], None),
    ("climate.vzor", [("heat", {"temperature": 17}), ("heat", {"temperature": None})], None),
    ("cover.vzor", [("open", {}), ("closing", {}), ("closed", {})], "cover off"),
    ("media_player.vzor_tv", [("playing", {}), ("off", {})], "media_player off"),
    ("media_player.vzor_tv", [("idle", {}), ("off", {})], None),
    (A, [("unavailable", {}), ("off", {})], None),
    (A, [("on", {}), ("unavailable", {})], None),
    ("light.vzor_skupina", [("on", {}), ("off", {"entity_id": [A, B]})], None),
    ("input_boolean.vzor", [("on", {}), ("off", {})], None),
])
def test_rata_sa_len_zmena_ktora_nieco_znamena(monkeypatch, eid, stavy, co):
    async def praca(dom):
        (stav, atributy), *dalsie = stavy
        dom.ha.pridaj(eid, eid, stav, **atributy)
        k = dom.spust()
        for stav, atributy in dalsie:
            dom.zmen(eid, stav, k, friendly_name=eid, **atributy)
        assert [c for _, c in await dom.riadky()] == ([co] if co else [])
    skus(monkeypatch, praca)


def test_skryte_zariadenie_a_reproduktor_pri_hlaseni_nie_su_v_denniku(monkeypatch):
    async def praca(dom):
        dom.ha.pridaj("switch.vzor_rele", "Relé", "on")
        dom.ha.register["switch.vzor_rele"].polia["hidden_by"] = "integration"
        dom.ha.pridaj("media_player.vzor", "Reproduktor", "idle")
        dom.ha.stav("script.redimo_domov_povedz", "on")
        k = dom.spust()
        dom.zmen("switch.vzor_rele", "off", k)
        dom.zmen("media_player.vzor", "playing", k)
        assert await dom.riadky() == {}
    skus(monkeypatch, praca)


def test_restart_dennik_nestrati_a_stare_dni_zabudne(monkeypatch):
    async def praca(dom):
        dom.zmen(A, "off", dom.spust())
        await dom.riadky()
    ha = skus(monkeypatch, praca)
    dom = ha.stavy[SENZOR].attributes["dom"]
    ha.pocuvaju, ha.casovace, ha.po_starte, ha.vyslane = {}, [], [], []

    async def po_starte(d):
        assert ("svetla_prazdny_dom", "light off") in await d.riadky() and ha.vyslane[-1][1]["dom"]["od"] == dom["od"]
        monkeypatch.setitem(ph.HODINY, "teraz", "2026-01-03T01:00:00+00:00")
        d.zmen(B, "off", d.spust())
        assert len(ha.vyslane[-1][1]["dom"]["riadky"]) == 1
        await d.riadky()
        assert [r["den"] for r in ha.vyslane[-1][1]["dom"]["riadky"]] == ["2026-01-02", "2026-01-03"]      # o jednej v noci
        monkeypatch.setitem(ph.HODINY, "teraz", "2026-01-03T08:00:00+00:00")
        d.zmen(A, "off", d.spust(("ina", "Iná")))
        await d.riadky()
        assert [r["den"] for r in ha.vyslane[-1][1]["dom"]["riadky"]] == ["2026-01-03", "2026-01-03"]      # ráno už len dnešok
    skus(monkeypatch, po_starte, ha=ha)


@pytest.mark.parametrize("pokazene", ["x", {"od": 1}, {"od": "x", "riadky": []}, {"od": 1, "riadky": [{"den": "2026-01-02"}]}])
def test_pokazeny_zapis_zacne_odznova(monkeypatch, pokazene):
    async def praca(dom):
        assert await dom.riadky() == {} and dom.ha.vyslane[-1][1]["dom"]["od"] == 1767323045
    ha = domacnost()
    ha.stav(SENZOR, "x", friendly_name="Samokontrola", dom=pokazene)
    skus(monkeypatch, praca, ha=ha)


def test_bez_modulu_nic_neposiela_a_po_zapnuti_sa_hned_ohlasi(monkeypatch):
    async def praca(dom):
        dom.zmen(A, "off", dom.spust())
        await dom.ha.posun(3)
        assert dom.ha.vyslane == []
        dom.ha.stav(SENZOR, "unknown", friendly_name="Samokontrola")
        dom.ha.stav(SENZOR, "2026-01-02", friendly_name="Samokontrola", hlas={"cas": 1})
        assert ("svetla_prazdny_dom", "light off") in await dom.riadky()
        pocet = len(dom.ha.vyslane)
        dom.ha.stav(SENZOR, "x", friendly_name="Samokontrola")              # šablóna, ktorá údaj neuloží, nesmie spustiť kolotoč
        await dom.ha.posun(3)
        assert len(dom.ha.vyslane) == pocet
    skus(monkeypatch, praca, senzor=False)


def test_dlhy_beh_sa_pozna_aj_po_stovkach_inych(monkeypatch):
    """Pohyb rozsvieti a ten istý beh zhasne, až keď sa nikto nehýbe. Medzitým bežia automatizácie, ktoré pracujú každú minútu."""
    async def praca(dom):
        dom.zmen(A, "off")
        pohyb = dom.spust(("redimo_domov_svetla_pohyb_kuchyna", "Svetlá: pohyb v kuchyni"))
        dom.zmen(A, "on", pohyb)
        for _ in range(2000):
            dom.spust(("redimo_domov_bdenie", "Je niekto hore?"), "time pattern")
        dom.zmen(A, "off", pohyb)
        assert await dom.riadky() == {("svetla_pohyb_kuchyna", co): (1, 1, [A]) for co in ("light on", "light off")}
    skus(monkeypatch, praca)


def test_pamat_ma_strop(monkeypatch):
    async def praca(dom):
        for i in range(300):
            k = dom.spust((f"vlastna_{i}", "Vlastná"))
            for j in range(12):
                dom.ha.stav(f"light.x{j}", "on")
                dom.zmen(f"light.x{j}", "off", k)
        assert len(await dom.riadky()) == 24 and all(n == 12 and len(kde) == 6 for _, n, kde in (await dom.riadky()).values())
        assert len(repr(dom.ha.vyslane[-1][1])) < 12000                     # do histórie sa zmestí najviac 16 kB
    skus(monkeypatch, praca)


def test_pokazeny_dennik_nezastavi_dom(monkeypatch):
    """Aj keď sa denník nespustí, integrácia sa nasadí a strážca drží."""
    async def cele():
        ha, modul = domacnost(), ph.integracia(monkeypatch)
        monkeypatch.setattr(modul, "dennik", SimpleNamespace(Dennik=lambda hass: 1 / 0))
        domov = await spusti(ha, modul, nastavenie())
        assert domov.strazca is not None and domov.skontroluj_straz()
    asyncio.run(cele())
