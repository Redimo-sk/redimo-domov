"""Rozhovor bez opakovania oslovenia: kedy jednotka počúva ďalej, kedy nie a že sa to vždy skončí.

Udalosti jednotky majú tvar z Home Assistanta 2026.12. Jednotka robí to isté čo firmvér ESPHome: po odpovedi začne znova počúvať,
len keď jej to povie príznak v udalosti intent-end, a po odpovedi bez slov nikdy.
"""
import sys
from types import SimpleNamespace

import pytest

from testy import pomoc_ha as ph
from testy.test_ha_straz import beh, domacnost

VOLBA, JEDNOTKA = "input_select.redimo_domov_pocuva_dalej", "assist_satellite.vzor_obyvacka"
AI = "Ktoré svetlo myslíte?"


class Izba:
    """Človek alebo televízor pri jednotke. `povie` je celé jedno počúvanie; vráti, či po ňom jednotka počúva ďalej sama."""

    def __init__(self, ha, **k):
        trieda = sys.modules["homeassistant.components.assist_satellite.entity"].AssistSatelliteEntity
        self.ha, self.jednotka = ha, trieda(JEDNOTKA, **k)

    def udalost(self, druh, **data):
        self.jednotka._internal_on_pipeline_event(SimpleNamespace(type=druh, data=data or None))

    def povie(self, text, odpoved="", ai=False, rec=True, oslovenie=False):
        if oslovenie:
            self.udalost("wake_word-end", wake_word_output={"wake_word_phrase": "Okay Nabu"})
        self.udalost("stt-start", engine="stt.vzor")
        if rec:
            self.udalost("stt-vad-start", timestamp=1)
        if not text:
            self.udalost("error", code="stt-no-text-recognized", message="No text recognized")
            self.udalost("run-end")
            return False
        self.udalost("stt-end", stt_output={"text": text})
        vystup = {"response": {"speech": {"plain": {"speech": odpoved, "extra_data": None}} if odpoved else {}},
                  "conversation_id": "x", "continue_conversation": ai}
        self.udalost("intent-end", processed_locally=not ai, intent_output=vystup)
        self.udalost("run-end")
        return bool(vystup["continue_conversation"] and odpoved)

    async def veta(self, text, po_ai=False, jazyk="sk-SK", satelit=JEDNOTKA, zadanie=None):
        """Kadiaľ ide prepis v Home Assistante 2026.12. Po otázke od AI ide rovno do rozhovoru. Vráti, čo sa povie."""
        c = sys.modules["homeassistant.components.conversation"]
        if not po_ai:
            v = SimpleNamespace(text=text, language=jazyk, satellite_id=satelit, context=None)
            if (odpoved := await c.async_handle_sentence_triggers(self.ha, v, None)) is not None:
                return odpoved
        v = await c.async_converse(hass=self.ha, text=text, conversation_id="x", context=None, language=jazyk, agent_id="ai",
                                   satellite_id=satelit, extra_system_prompt=zadanie)
        return v.response.speech["plain"]["speech"] if v.response else None

    def nerozumela(self):
        """Čo integrácia poslala modulu hlas odvtedy, čo sa naposledy pýtali."""
        von = [d for typ, d in self.ha.vyslane if typ == "redimo_domov_nerozumela"]
        self.ha.vyslane.clear()
        return von


class Odpoved:
    """intent.IntentResponse"""

    def __init__(self, language=None):
        self.speech = {}

    def async_set_speech(self, text):
        self.speech = {"plain": {"speech": text}}


def zamery(vykonane, veta="Budík je vypnutý."):
    """Zámer z modulu hlas, ktorý vypne zvoniaci budík. Bez neho ho Home Assistant nepozná."""
    async def async_handle(hass, platform, intent_type, slots=None, text_input=None, context=None, language=None):
        vykonane.append((intent_type, {k: v["value"] for k, v in slots.items()}))
        if veta is None:
            raise KeyError(intent_type)
        o = Odpoved()
        o.async_set_speech(veta)
        return o
    return {"helpers__intent": {**ph._moduly()["homeassistant.helpers.intent"], "async_handle": async_handle,
                                "IntentResponse": Odpoved}}


def skus(monkeypatch, praca, volba="po otázke", ha=None, zmeny=None, **k):
    async def cele(ha, domov, modul):
        if volba:
            ha.stav(VOLBA, volba, friendly_name="Po odpovedi počúvať ďalej")
        ha.pridaj(JEDNOTKA, "Jednotka", "idle", oblast="vzor_obyvacka")
        await praca(ha, Izba(ha, **k))
    beh(monkeypatch, cele, ha=ha or domacnost(), zmeny=zmeny)


def test_po_otazke_pocuva_dalej_ci_sa_pyta_ai_alebo_dom(monkeypatch):
    async def praca(ha, izba):
        assert izba.povie("zapni svetlo", AI, ai=True)
        assert izba.povie("zabudni na kľúče", "Zabudnem na toto: kľúče. Mám to naozaj zmazať?")
        assert not izba.povie("áno", "Zabudla som na to.")
        assert [u.type for u in izba.jednotka.prislo[:3]] == ["stt-start", "stt-vad-start", "stt-end"]        # nič sa nestratí
    skus(monkeypatch, praca)


def test_nikdy_znamena_nikdy_a_bez_volby_je_vsetko_ako_doteraz(monkeypatch):
    async def nikdy(ha, izba):
        assert not izba.povie("zapni svetlo", AI, ai=True) and not izba.povie("zabudni", "Naozaj?")
    skus(monkeypatch, nikdy, "nikdy")

    async def cudzia(ha, izba):
        assert not izba.povie("turn on the light", "Which one?", ai=True)       # „nikdy“ platí pre každý jazyk
        izba.povie("")
        assert izba.nerozumela() == []                                          # po slovensky jej však dom nič nehovorí
    ha = domacnost()
    ha.asistentka.language = "en"
    skus(monkeypatch, cudzia, "nikdy", ha=ha)

    async def doteraz(ha, izba):
        assert izba.povie("zapni svetlo", AI, ai=True) and not izba.povie("zabudni", "Naozaj?")
        izba.povie("")
        assert izba.nerozumela() == []
    skus(monkeypatch, doteraz, volba=None)                                      # modul hlas nie je alebo je starší
    ha = domacnost()
    ha.asistentka.language = "en"                                               # túto asistentku si človek vybral sám
    skus(monkeypatch, doteraz, "vždy", ha=ha)


def test_kratke_pocuvanie_po_kazdej_odpovedi_len_ked_si_ho_clovek_vybral(monkeypatch):
    async def nie(ha, izba):
        assert not izba.povie("koľko je hodín", "Je päť hodín.")
    skus(monkeypatch, nie)

    async def ano(ha, izba):
        assert izba.povie("koľko je hodín", "Je päť hodín.")
        assert not izba.povie("", rec=False) and izba.nerozumela() == []        # nikto nič nepovedal: ticho a koniec
        assert not izba.povie("zhasni", "")                                     # potvrdenie pípnutím alebo bez slov nepokračuje
        ha.stav("input_boolean.redimo_domov_ticho", "on")
        assert not izba.povie("koľko je hodín", "Je päť hodín.") and izba.povie("zapni svetlo", AI, ai=True)
        ha.stav("input_boolean.redimo_domov_ticho", "off")
        ha.stav("input_datetime.redimo_domov_noc_od", "22:00:00")
        ha.stav("input_datetime.redimo_domov_noc_do", "06:00:00")               # hodiny v skúške ukazujú 3:04
        assert not izba.povie("koľko je hodín", "Je päť hodín.")
    skus(monkeypatch, ano, "vždy")


def test_televizor_nespusti_nekonecny_rozhovor(monkeypatch):
    async def praca(ha, izba):
        def kol(odpoved, ai=False):
            """Koľko ráz po sebe jednotka počúva, keď televízor stále hovorí a AI mu stále odpovedá."""
            dalej, n = izba.povie("správy o siedmej", odpoved, ai, oslovenie=True), 0
            while dalej and n < 50:
                dalej, n = izba.povie("a teraz počasie", odpoved, ai), n + 1
            return n
        assert kol("Rozumiem.") == 3 and kol(AI, ai=True) == 8 and kol("Rozumiem.") == 3        # po oslovení sa počíta odznova
        ha.pridaj("media_player.vzor_tv", "Televízor", "on", trieda="tv", oblast="vzor_obyvacka")
        assert kol("Rozumiem.") == 0
        ha.stav("media_player.vzor_tv", "off")
        ha.pridaj("media_player.vzor_radio", "Rádio", "playing", oblast="vzor_pivnica")
        assert kol("Rozumiem.") == 3                                            # hrá v inej izbe
        ha.pridaj("media_player.vzor_radio2", "Rádio", "playing", oblast="vzor_obyvacka")
        assert kol("Rozumiem.") == 0
    skus(monkeypatch, praca, "vždy")


@pytest.mark.parametrize("slovo", ["Ticho.", "nič", "Už nič!", "to je všetko", "Ďakujem, to je všetko.", "stačí"])
def test_ticho_alebo_nic_rozhovor_skonci(monkeypatch, slovo):
    async def praca(ha, izba):
        assert izba.povie("zapni svetlo", AI, ai=True)
        assert not izba.povie(slovo, "Dobre. Potrebujete ešte niečo?", ai=True)
        assert izba.povie("nič nehovorím o svetle", AI, ai=True)                # slovo vo vete rozhovor nekončí
    skus(monkeypatch, praca, "vždy")


def test_prazdny_prepis_prizna_raz_za_sebou(monkeypatch):
    async def praca(ha, izba):
        izba.povie("zapni svetlo", AI, ai=True)
        izba.povie("")
        assert izba.nerozumela() == [{"jednotka": JEDNOTKA, "pocuva": True}]                  # zbernicu vidí každá integrácia
        await izba.veta("v kuchyni", po_ai=True, zadanie="Prepis bol prázdny.")
        await izba.veta("v kuchyni", po_ai=True, zadanie="Prepis bol prázdny.")
        assert ha.k_ai == [("v kuchyni", f"Prepis bol prázdny. Človek pritom odpovedal na toto: {AI}"),
                           ("v kuchyni", "Prepis bol prázdny.")]                                     # AI to dostane priamo a raz
        izba.povie("")
        assert izba.nerozumela() == []                                          # druhý raz za sebou je ticho
        izba.povie("zapni lampu", "Svieti.")
        izba.povie("")
        assert izba.nerozumela() == [{"jednotka": JEDNOTKA, "pocuva": True}]
        await izba.veta("zapni lampu", po_ai=True, zadanie="Prepis bol prázdny.")
        assert ha.k_ai[-1] == ("zapni lampu", "Prepis bol prázdny.")                                 # nový rozhovor
        izba.povie("")
        ha.cas += 61
        izba.povie("")
        assert len(izba.nerozumela()) == 1
        izba.povie("", rec=False)
        ha.cas += 61
        izba.povie("", rec=False)                                               # len ticho v izbe
        izba.jednotka._ask_question_future = object()                           # pýta sa iný modul
        izba.povie("")
        izba.udalost("error", code="stt-stream-failed", message="x")
        izba.udalost("run-end")
        assert izba.nerozumela() == []
    skus(monkeypatch, praca)


def test_kto_nevie_zacat_pocuvat_len_povie_ze_nerozumel(monkeypatch):
    async def praca(ha, izba):
        izba.povie("")
        assert izba.nerozumela()[0]["pocuva"] is False
    skus(monkeypatch, praca, supported_features=1)                              # starší firmvér
    skus(monkeypatch, praca, "nikdy")
    ha = domacnost()
    ha.asistentka.conversation_engine = "conversation.home_assistant"           # bez účtu AI to Home Assistant nedovolí
    skus(monkeypatch, praca, ha=ha)

    async def otazka(ha, izba):
        assert izba.povie("zabudni", "Naozaj?")                                 # na otázku domu sa odpovedá aj bez AI
    skus(monkeypatch, otazka, ha=ha)


@pytest.mark.parametrize("po_ai", [False, True])
@pytest.mark.parametrize("slovo", ["Ticho.", "nič", "To je všetko.", "Ďakujem, už nič."])
def test_ticho_sa_nedostane_k_zamerom_ani_k_ai(monkeypatch, slovo, po_ai):
    """Po otázke od AI ide veta rovno k nej, miestne vety sa preskočia. AI by z „nič“ mohla niečo urobiť."""
    vykonane = []

    async def praca(ha, izba):
        assert await izba.veta(slovo, po_ai) == "Budík je vypnutý."
        assert ha.k_zamerom == ha.k_ai == [] and vykonane == [("RedimoDomovHlasKoniec", {"preferred_area_id": "vzor_obyvacka"})]
        for veta, kam in (("ticho v obývačke", {}), (slovo, {"jazyk": "en"}), (slovo, {"satelit": None})):
            await izba.veta(veta, po_ai, **kam)                                # iná veta, iný jazyk a písaná veta idú ďalej
        assert [t for t, _ in ha.k_ai] == ["ticho v obývačke", slovo, slovo] and len(vykonane) == 1
    skus(monkeypatch, praca, zmeny=zamery(vykonane))

    async def bez_modulu(ha, izba):
        assert await izba.veta(slovo, po_ai) == "" and ha.k_zamerom == ha.k_ai == []
    skus(monkeypatch, bez_modulu, zmeny=zamery([], None))

    async def bez_volby(ha, izba):
        await izba.veta(slovo, po_ai)
        assert [t for t, _ in ha.k_ai] == [slovo]
    skus(monkeypatch, bez_volby, volba=None, zmeny=zamery([]))


@pytest.mark.parametrize("jazyk, povedala, zaznie", [
    ("sk", "Error talking to API", "Umelá inteligencia práve neodpovedá. Povely v dome fungujú ďalej."),
    ("en", "Error talking to API", "Error talking to API"), ("sk", "Je päť hodín.", "Je päť hodín.")])
def test_ked_nejde_brana_anglicka_chyba_nezaznie(monkeypatch, jazyk, povedala, zaznie):
    """Bez brány modelov nemá kto povedať záložnú vetu a integrácia rozhovoru odpovie po anglicky."""
    async def rozhovor(hass, text, conversation_id, context, language=None, agent_id=None, device_id=None, satellite_id=None,
                       extra_system_prompt=None):
        odpoved = Odpoved()
        odpoved.async_set_speech(povedala)
        return SimpleNamespace(response=odpoved)

    async def praca(ha, izba):
        assert await izba.veta("aké bude počasie", jazyk=jazyk) == zaznie
    povodne = ph._moduly()["homeassistant.components.conversation"]
    skus(monkeypatch, praca, zmeny={"components__conversation": {**povodne, "async_converse": rozhovor}})


# --- zopakuj to --------------------------------------------------------------------------------

NIC, LEN_V_IZBE = "Za posledných desať minút som tu nič nepovedala.", "Zopakovať viem len to, čo zaznelo v miestnosti s hlasovou jednotkou."


async def zopakuj(ha, zariadenie):
    odpoved = ph.Odpoved()
    await ha.zamery["RedimoDomovHlasZnova"].async_handle(SimpleNamespace(
        slots={}, device_id=zariadenie, context=ph.Kontext("ucet"), create_response=lambda: odpoved))
    return odpoved.text


def ohlas(ha, text, izba="obyvacka", ok=True, hovor="h1", priamo=False):
    """Hlásenie modulu hlas: najprv ide text do miestnosti, potom modul oznámi, či v nej zaznel."""
    premenne = {"izba": izba, "sprava": text, "hovor": hovor}
    ha.udalost("call_service", {"domain": "script", "service": "redimo_domov_povedz_izba", "service_data": premenne} if priamo else {
        "domain": "script", "service": "turn_on", "service_data": {"entity_id": ["script.redimo_domov_povedz_izba"], "variables": premenne}})
    ha.udalost("redimo_domov_povedane", {"hovor": hovor, "izba": izba, "ok": ok})


def test_zopakuje_poslednu_odpoved_v_tej_istej_izbe_najviac_desat_minut(monkeypatch):
    async def praca(ha, izba):
        assert await zopakuj(ha, ha.obyvacka) == NIC
        izba.povie("koľko je hodín", "Je päť hodín.")
        izba.povie("zhasni", "")                                                # pípnutie nie je odpoveď
        ha.cas += 400
        for _ in range(2):
            odpoved = await zopakuj(ha, ha.obyvacka)
            assert odpoved == "Je päť hodín."
            izba.povie("zopakuj to", odpoved)
        assert await zopakuj(ha, ha.chodba) == NIC                              # vedľa to nezaznelo
        ha.cas += 201                                                           # opakovanie čas nepredlžuje
        assert await zopakuj(ha, ha.obyvacka) == NIC
        izba.povie("zopakuj to", NIC)
        assert await zopakuj(ha, ha.obyvacka) == NIC
        izba.povie("zapni lampu", "Svieti.")
        assert await zopakuj(ha, ha.obyvacka) == "Svieti."
    skus(monkeypatch, praca)


@pytest.mark.parametrize("priamo", [False, True])
def test_zopakuje_hlasenie_ktore_v_izbe_naozaj_zaznelo(monkeypatch, priamo):
    async def praca(ha, izba):
        izba.povie("koľko je hodín", "Je päť hodín.")
        ohlas(ha, "Práčka doprala.", ok=False, priamo=priamo)                   # napísalo sa, nezaznelo
        assert await zopakuj(ha, ha.obyvacka) == "Je päť hodín."
        ohlas(ha, "Práčka doprala.", izba="pivnica", hovor="h2", priamo=priamo)
        assert await zopakuj(ha, ha.obyvacka) == "Je päť hodín."
        ohlas(ha, "Práčka doprala.", hovor="h3", priamo=priamo)
        assert await zopakuj(ha, ha.obyvacka) == "Práčka doprala."
        ohlas(ha, "Niečo.", izba="neznama", hovor="h4", priamo=priamo)          # izba, ktorá v profile nie je
        assert await zopakuj(ha, ha.obyvacka) == "Práčka doprala."
        izba.povie("zapni lampu", "Svieti.")
        assert await zopakuj(ha, ha.obyvacka) == "Svieti."
    skus(monkeypatch, praca)


def test_co_dom_napisal_alebo_povedal_v_aplikacii_nikomu_nezopakuje(monkeypatch):
    async def praca(ha, izba):
        ha.udalost("call_service", {"domain": "script", "service": "redimo_domov_napis", "service_data": {
            "text": "Peter, o šiestej máte lekára.", "sukromne": True}})
        ha.udalost("call_service", {"domain": "notify", "service": "send_message", "service_data": None})
        await izba.veta("čo mám dnes", satelit=None)                            # písaná veta z telefónu
        assert await zopakuj(ha, ha.obyvacka) == NIC
        assert await zopakuj(ha, None) == await zopakuj(ha, "neznamy") == LEN_V_IZBE
        assert not [d for typ, d in ha.vyslane if "Práčka" in str(d)]
        assert ha.zamery["RedimoDomovHlasZnova"].platforms == {"redimo_domov"}  # AI ho ako nástroj nedostane
    skus(monkeypatch, praca)


def test_hlasenia_ktore_nezazneli_sa_nehromadia(monkeypatch):
    async def praca(ha, domov, modul):
        p = modul.pocuvanie.Pocuvanie(ha)
        for n in range(50):
            p._hlasi(SimpleNamespace(data={"domain": "script", "service": "redimo_domov_povedz_izba", "service_data": {
                "hovor": n, "izba": "obyvacka", "sprava": "Vzor."}}))
        assert len(p._hlasenia) == 20
    beh(monkeypatch, praca)


def test_ina_funkcia_home_assistanta_ostane_aka_je(monkeypatch, caplog):
    """Iný podpis by inak zhodil každú udalosť každej jednotky, a chýbajúca funkcia celé nasadenie."""
    prislo = []

    class Ina:
        def _internal_on_pipeline_event(self, event, navyse):
            prislo.append((event, navyse))

    async def inak(hass, veta):
        """Rozhovor, ktorý berie iné údaje."""

    async def praca(ha, domov, modul):
        Ina()._internal_on_pipeline_event("udalosť", 1)
        c = sys.modules["homeassistant.components.conversation"]
        assert prislo == [("udalosť", 1)] and c.async_converse is inak and not hasattr(c, "async_handle_sentence_triggers")
    beh(monkeypatch, praca, zmeny={"components__assist_satellite__entity": {"AssistSatelliteEntity": Ina},
                                   "components__conversation": {"async_converse": inak}})
    assert caplog.text.count("inak, než poznám") == 3 and "Pokračovanie rozhovoru sa nepodarilo" not in caplog.text


def test_iny_home_assistant_jednotku_nezastavi(monkeypatch):
    """Chyba tejto časti ani premenovaná metóda nesmie jednotke vziať odpoveď."""
    async def praca(ha, izba):
        izba.udalost("intent-end", intent_output={"iné": 1})
        izba.udalost("tts-end")
        assert [u.type for u in izba.jednotka.prislo] == ["intent-end", "tts-end"]
    skus(monkeypatch, praca)

    async def bez(ha, domov, modul):
        assert modul.pocuvanie is None and domov.vybavenie is not None
    beh(monkeypatch, bez, zmeny={"components__assist_satellite__entity": None})

    async def premenovana(ha, domov, modul):
        assert domov.vybavenie is not None
    beh(monkeypatch, premenovana, zmeny={"components__assist_satellite__entity": {"AssistSatelliteEntity": type("X", (), {})}})
    assert ph.HODINY["teraz"][11:16] == "03:04"
