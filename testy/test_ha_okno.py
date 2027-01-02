"""Oddelená cesta od mikrofónu až po odpoveď, bez siete a bez skutočnej jednotky."""
import json
import sys
from datetime import datetime, timezone
from types import SimpleNamespace as N

import pytest

from testy import pomoc_ha as ph, pomoc_moduly as p
from testy.test_ha_pocuvanie import JEDNOTKA, zamery
from testy.test_ha_straz import beh, nastavenie

DRUHA = "assist_satellite.vzor_kuchyna"
TV = "media_player.vzor_televizor"
PREPINAC = "input_boolean.redimo_domov_"
SENZOR = "sensor.redimo_domov_rozhovor"
VERZIA = "input_text.redimo_domov_overena_obyvacka"
TERAZ = datetime(2026, 1, 1, tzinfo=timezone.utc)


def udalost(typ, data):
    return N(type=typ, data=data)


class Brana:
    def __init__(self):
        self.ziadosti, self.text, self.status, self.content = [], "Je to planéta.", 200, self

    def post(self, url, **volby):
        self.ziadosti.append(volby["json"])
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *chyba):
        pass

    async def iter_chunked(self, n):
        yield json.dumps({"choices": [{"message": {"content": self.text}}]}).encode()


def skus(monkeypatch, praca):
    vykonane, povely = [], []

    class Vstup:
        async def execute(self, validate=False):
            async for _ in self.stt_stream:
                if self.rec:
                    self.run.process_event(udalost("stt-vad-start", {}))
            if not self.text:
                self.run.process_event(udalost("error", {"code": "stt-no-text-recognized"}))
                self.run.process_event(udalost("run-end", {}))
                return
            return (await self.run._processor.recognize_intent(self.text, self.session.conversation_id, None))[0]

    async def cele(ha, dom, modul):
        okno = sys.modules[modul.__name__ + ".okno"]
        monkeypatch.setattr(okno, "datetime", N(now=lambda tz: TERAZ))
        ha.siet = Brana()
        dom.hlas = N(_brana=lambda: {"url": "https://example.invalid", "api_key": ""})
        ha.stav(SENZOR, "miestny", pocuvanie_po_odpovedi=True, prehravace=[TV], budik=True, meno="Vzor")
        for kluc in ("praca", "hostia", "prisne", "budik_zvoni_obyvacka"):
            ha.stav(PREPINAC + kluc, "off")
        for kluc in ("mlcat", "okno_obyvacka"):
            ha.stav(PREPINAC + kluc, "on")
        ha.stav(VERZIA, "skúšobná")
        ha.stav(TV, "off")
        ha.stavy[TV].last_reported = TERAZ
        ha.pridaj(JEDNOTKA, "Jednotka", "idle", zariadenie="vzor", oblast="vzor_obyvacka")
        ha.zariadenia["vzor"] = N(sw_version="skúšobná", area_id="vzor_obyvacka")
        trieda = sys.modules["homeassistant.components.assist_satellite.entity"].AssistSatelliteEntity

        async def povedz(text="Aká je to hviezda?", *, meno=True, satelit=JEDNOTKA, rozhovor="vzor", rec=True,
                         prud=False, stt="stt.faster_whisper", podpora=3, pocas=None):
            j = trieda(satelit, supported_features=podpora)
            odovzdaj = j._internal_on_pipeline_event

            async def rozpoznaj(intent_input, conversation_id, conversation_extra_system_prompt):
                povely.append(intent_input)
                if prud:
                    odovzdaj(udalost("intent-progress", {"tts_start_streaming": True}))
                veta = "Je to naša najbližšia hviezda."
                odovzdaj(udalost("intent-end", {"intent_output": {"conversation_id": conversation_id,
                    "response": {"speech": {"plain": {"speech": veta}}}, "continue_conversation": True}}))
                return veta, False

            async def zvuk():
                if pocas:
                    pocas()
                yield b""

            v = Vstup()
            v.run = N(start_stage="stt", pipeline=N(stt_engine=stt, language="sk"), context=None,
                      _processor=N(recognize_intent=rozpoznaj), process_event=odovzdaj)
            v.session, v.satellite_id, v.wake_word_phrase = N(conversation_id=rozhovor), satelit, "Vzor" if meno else None
            v.text, v.rec, v.stt_stream = text, rec, zvuk()
            odpoved = await v.execute(validate=True)
            dalej = any(e.data["intent_output"]["continue_conversation"] for e in j.prislo if e.type == "intent-end")
            return odpoved, dalej

        await praca(ha, povedz, povely, vykonane, okno)

    dane = nastavenie()
    for oblast, satelit in (("vzor_obyvacka", JEDNOTKA), ("vzor_pivnica", DRUHA)):
        dane["miestnosti"][oblast]["satelit"] = satelit
    zmeny = zamery(vykonane)
    zmeny["components__assist_pipeline"] = {**ph._moduly()["homeassistant.components.assist_pipeline"], "PipelineInput": Vstup}
    zmeny["components__assist_pipeline__default_pipeline"] = {"PipelineEvent": udalost, "PipelineEventType": N(INTENT_END="intent-end")}
    beh(monkeypatch, cele, dane=dane, zmeny=zmeny)


@pytest.mark.parametrize("stav", ["playing", "buffering", "on", "unknown", "unavailable", "chýba", "starý", "hudba"])
def test_neiste_ticho(monkeypatch, stav):
    async def praca(ha, povedz, *_):
        if stav == "chýba":
            del ha.stavy[TV]
        elif stav == "starý":
            ha.stavy[TV].last_reported = TERAZ.replace(year=2025)
        elif stav == "hudba":
            ha.stav("media_player.vzor_hudba", "playing")
        else:
            ha.stavy[TV].state = stav
        assert not (await povedz("nastav budík"))[1]
    skus(monkeypatch, praca)


@pytest.mark.parametrize("co", ["súhlas", "praca", "budik_zvoni_obyvacka", "verzia", "podpora", "prud", "stt",
                                 "okno_obyvacka", "mlcat"])
def test_preco_sa_neotvori(monkeypatch, co):
    async def praca(ha, povedz, *_):
        if co == "súhlas":
            del ha.stavy[SENZOR].attributes["pocuvanie_po_odpovedi"]
        elif co == "verzia":
            ha.stav(VERZIA, "iná")
        else:
            ha.stav(PREPINAC + co, "off" if co in ("okno_obyvacka", "mlcat") else "on")
        volby = {"podpora": 1, "prud": True, "stt": "stt.ina"}
        assert not (await povedz(**({co: volby[co]} if co in volby else {})))[1]
    skus(monkeypatch, praca)


@pytest.mark.parametrize("text", ["Odomkni dvere", "otvorte bránu, prosím", "vypni alarm", "zapni ohrev",
                                  "zmeň nastavenie", "nastav teplotu", "neotváraj", "želám si svetlo", "Vzor, hraj"])
def test_bez_mena_ziadny_povel(monkeypatch, text):
    async def praca(ha, povedz, povely, vykonane, okno):
        assert (await povedz())[1]
        assert (await povedz(text, meno=False))[0] == okno.OSLOV
        assert len(povely) == 1 and not vykonane and not ha.siet.ziadosti
    skus(monkeypatch, praca)


@pytest.mark.parametrize("rezim,limit", [("prisne", 3), ("hostia", 3), ("bezny", 12)])
def test_strop_a_oddelena_odpoved(monkeypatch, rezim, limit):
    async def praca(ha, povedz, povely, *_):
        ha.stav(PREPINAC + rezim, "on")
        assert (await povedz())[1]
        for i in range(limit):
            assert await povedz("A ako ďaleko?", meno=False) == (ha.siet.text, i + 1 < limit)
        assert len(povely) == 1 and len(ha.siet.ziadosti) == limit
        assert all("tools" not in d and len(d["messages"]) == 3 for d in ha.siet.ziadosti)
    skus(monkeypatch, praca)


@pytest.mark.parametrize("co", ["vyprší", "rozhovor", "vypne", "počas", "bez reči", "ozvena", "chyba", "koniec", "ticho"])
def test_ticho_v_okne(monkeypatch, co):
    async def praca(ha, povedz, povely, *_):
        assert (await povedz())[1]
        def vypni():
            ha.stav(PREPINAC + "okno_obyvacka", "off")
        if co == "vyprší":
            ha.cas += 9
        if co == "vypne":
            vypni()
        if co == "chyba":
            ha.siet.status = 503
        if co == "ticho":
            ha.siet.text = " "
        text = {"ozvena": "Je to naša modrá planéta", "koniec": "ďakujem"}.get(co, "Ako ďaleko?")
        veta, dalej = await povedz(text, meno=False, rec=co != "bez reči", pocas=vypni if co == "počas" else None,
                                   rozhovor="iný" if co == "rozhovor" else "vzor")
        assert not veta and not dalej and len(povely) == 1
        assert bool(ha.siet.ziadosti) == (co in ("chyba", "ticho"))
        assert not any(t == "redimo_domov_nerozumela" for t, _ in ha.vyslane)
    skus(monkeypatch, praca)


def nudze(ha):
    return [t for t, _ in ha.vyslane if t == "redimo_domov_nudza"]


def test_nudza_a_prazdny_prepis(monkeypatch):
    async def praca(ha, povedz, povely, vykonane, okno):
        await povedz()
        assert (await povedz("horí", meno=False))[0] == okno.NUDZA
        assert len(nudze(ha)) == 1                                  # výhrada: blízki sa to dozvedia aj bez oslovenia
        await povedz()
        assert await povedz("", meno=False) == (None, False)
        assert not ha.siet.ziadosti and not vykonane and len(povely) == 2
        assert not any(t == "redimo_domov_nerozumela" for t, _ in ha.vyslane)
    skus(monkeypatch, praca)


@pytest.mark.parametrize("co", ["televízor", "bez reči"])
def test_volanie_o_pomoc_v_okne_ktore_sa_pocas_vety_zavrelo(monkeypatch, co):
    """Výhrada: počas vety sa zapne televízor alebo prepis nemá začiatok reči. Volanie o pomoc nesmie ostať bez odpovede."""
    async def praca(ha, povedz, povely, vykonane, okno):
        assert (await povedz())[1]

        def zapni_tv():
            ha.stavy[TV].state = "playing"
        veta, dalej = await povedz("pomoc, spadla som", meno=False, rec=co != "bez reči",
                                   pocas=zapni_tv if co == "televízor" else None)
        assert (veta, dalej) == (okno.NUDZA, False) and len(nudze(ha)) == 1
        assert not ha.siet.ziadosti and not vykonane and len(povely) == 1
    skus(monkeypatch, praca)


def test_budik_iba_po_osloveni(monkeypatch):
    async def praca(ha, povedz, povely, vykonane, okno):
        assert await povedz("nastav budík") == (okno.OTAZKA, True)
        assert (await povedz("na šiestu", meno=False))[0] == okno.OSLOV
        assert not vykonane and not povely
        await povedz("na šiestu")
        assert vykonane == [("RedimoDomovBudikNastav", {"cas": "06:00", "preferred_area_id": "vzor_obyvacka"})]
        await povedz("nastav budík")
        await povedz("6:30, otvor bránu")
        assert not povely and len(vykonane) == 1
        await povedz("nastav budík")
        ha.cas += 31
        await povedz("7:30")
        assert povely == ["7:30"] and len(vykonane) == 1
    skus(monkeypatch, praca)


def test_ina_izba_len_verejny_druh(monkeypatch):
    async def praca(ha, povedz, povely, *_):
        for suhlas, veta, cas in [(False, "Kurz dolára", 0), (True, "Moje plány", 0), (True, "Kurz dolára", 31),
                                  (True, "Kurz dolára", 0)]:
            ha.stavy[SENZOR].attributes["ina_izba"] = suhlas
            ha.stav(PREPINAC + "ina_izba", "on")
            await povedz(veta)
            ha.cas += cas
            await povedz("A libry?", satelit=DRUHA)
        assert povely[1::2] == ["A libry?"] * 3 + ["Aký je kurz libry"]
    skus(monkeypatch, praca)


def test_cudzia_rec_sa_nezapise(monkeypatch):
    async def praca(ha, povedz, povely, *_):
        ha.stavy[SENZOR].attributes["mlcanie"] = True
        ha.siet.text = " "
        assert await povedz("Včera sme sa stretli.") == ("", False)
        for veta in ("Zapnite svetlá, prosím", "Neotváraj dvere", "Horí", "Vzor, počuješ?", "Chcem čaj"):
            await povedz(veta)
        assert len(povely) == 5 and len(ha.siet.ziadosti) == 1
        ha.siet.status = 503
        await povedz("A čo teraz?")
        assert povely[-1] == "A čo teraz?"
    skus(monkeypatch, praca)


@pytest.mark.parametrize("veta", ["Odkáž mame, že prídem neskôr.", "Prečítaj mi odkaz", "Odkážte agentovi, že treba lepší budík",
                                  "Želanie pre agenta: viac hudby"])
def test_odkaz_ani_zelanie_pri_mlcani_neodide_k_modelu(monkeypatch, veta):
    """Výhrada: nadiktovaný odkaz išiel na posúdenie k modelu a po [TICHO] sa stratil. Musí ho dostať miestna odpoveď."""
    async def praca(ha, povedz, povely, *_):
        ha.stavy[SENZOR].attributes["mlcanie"] = True
        ha.siet.text = " "
        await povedz(veta)
        assert povely == [veta] and not ha.siet.ziadosti
    skus(monkeypatch, praca)


def test_suhlasy_a_stranka(tmp_path):
    from rd import suhlasy
    from testy import test_ha_stranka as stranka

    volby = dict.fromkeys(("pocuvanie_po_odpovedi", "ina_izba", "mlcanie"), True)
    assert volby.keys() <= suhlasy.otazky().keys()
    profil = p.uprav(p.vzor(), suhlasy=volby)
    zapnute = p.vypln(profil, "hlas")[0]
    vypnute = p.vypln(p.vzor(), "hlas")[0]
    ha = stranka.falosny()
    for typ, meno in (("input_text", "overena_obyvacka"), ("input_boolean", "okno_obyvacka")):
        kluc = "redimo_domov_" + meno
        assert kluc in zapnute[typ] and kluc not in vypnute[typ]
        ha.stavy[typ + "." + kluc] = {}
    stranka.beh(ha, tmp_path, profil=profil)
    karty = stranka.oddiely(ha, "nastavenia")["Hlásenia"]
    assert {VERZIA, PREPINAC + "okno_obyvacka", PREPINAC + "mlcat"} <= {k.get("entity") for k in karty}


def test_brana_pred_kontrolou_pravdy():
    from testy.test_brana_pravda import naraz
    spravy = [{"role": "system", "content": "Posúď slovenskú vetu pre hlasovú asistentku."},
              {"role": "user", "content": "Rozprávali sme sa."}]
    for veta in ("[TICHO]", "Nebudem vám skákať do reči."):
        assert naraz(spravy, veta) == " "
