"""Povel na neskôr: integrácia ho uloží, v čase ho pošle tomu istému agentovi a o neúspechu povie tam, kde ho človek zadal.

Home Assistant je z pomoc_ha.py, čas virtuálny. Agenta, ktorý povel v čase vybaví, predstavuje funkcia agent().
"""
import asyncio
import sys
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from testy import pomoc_ha as ph
from testy.test_ha_pravda import Ciel, ZAMER_HA
from testy.test_ha_straz import JANA, OSOBY, PETROV, beh, domacnost

AGENT = "conversation.vzor"
HOST = "ucet-hosta"
TICHO = "input_boolean.redimo_domov_ticho"
# Odmietnutie nástroja je chyba, ako ju pozná Home Assistant 2026.12.
ZMENY = {"helpers__intent": {**ZAMER_HA, "IntentResponseErrorCode": SimpleNamespace(
    NO_VALID_TARGETS="no_valid_targets", FAILED_TO_HANDLE="failed_to_handle")}}


def skus(monkeypatch, praca, ha=None):
    async def cele(h, domov, modul):
        h.pridaj("assist_satellite.vzor", "Jednotka", "idle", zariadenie=h.obyvacka, ponuka=False)
        h.oznamy.clear()
        await praca(h, domov)
    beh(monkeypatch, cele, ha=ha, zmeny=ZMENY, ludia=[*OSOBY, dict(PETROV, host=False)])


async def zadaj(ha, povel="", minuty=0, odkial=None, ucet=JANA, zamer="Neskor"):
    """Nástroj AI alebo veta „čo máš naplánované“. Vráti odpoveď."""
    sloty = {k: {"value": v} for k, v in (("povel", povel), ("minuty", minuty)) if v}
    odpoved = ph.Odpoved()
    await ha.zamery["RedimoDomov" + zamer].async_handle(SimpleNamespace(
        slots=sloty, device_id=odkial, context=ph.Kontext(ucet), create_response=lambda: odpoved, conversation_agent_id=AGENT))
    return odpoved


def odpoved(rec, druh="action_done", *, uspech=False):
    """IntentResponse agenta."""
    return SimpleNamespace(response_type=druh, speech={"plain": {"speech": rec}}, failed_results=[],
                           success_results=[SimpleNamespace(id="light.lampa")] if uspech else [])


def agent(monkeypatch, *odpovede):
    """Agent, ktorý na odložené povely odpovie postupne `odpovede` (alebo zlyhá výnimkou). Vráti, čo dostal."""
    prislo, zvysok = [], list(odpovede)

    async def rozhovor(hass, text, conversation_id, context, language=None, agent_id=None, device_id=None, satellite_id=None):
        prislo.append((text, context.user_id, agent_id, device_id))
        o = zvysok.pop(0)
        if isinstance(o, Exception):
            raise o
        return ph.Vysledok(o)
    monkeypatch.setattr(sys.modules["homeassistant.components.conversation"], "async_converse", rozhovor)
    return prislo


def povedane(ha):
    """Len vety o odložených poveloch; iné časti domu môžu za ten čas hovoriť o svojom."""
    return [(m, t) for m, t in ha.povedane if "odložený povel" in t.lower()]


def napisane(ha):
    return [(o["komu"], o["text"]) for o in ha.oznamy if "odložený povel" in o["text"].lower()]


# --- v čase -------------------------------------------------------------------------------------------------------

def test_neuspech_povie_v_izbe_a_uspech_mlci(monkeypatch):
    async def skuska(ha, domov):
        prislo = agent(monkeypatch, odpoved("Zhasla som lampu.", uspech=True), odpoved("Svetlo v kuchyni nereaguje.", "error"))
        o = await zadaj(ha, "zhasni lampu", 20, ha.obyvacka)
        assert o.chyba is None and o.text == "Dobre, o 3:24 urobím: zhasni lampu. Ak sa to nepodarí alebo výsledok nebude istý, skúsim sa ozvať."
        await zadaj(ha, "zhasni svetlo v kuchyni", 30, ha.obyvacka)
        assert prislo == [] and povedane(ha) == []                      # teraz sa nič nestalo
        await ha.posun(20 * 60)
        assert prislo == [("zhasni lampu", JANA, AGENT, ha.obyvacka)] and povedane(ha) == []
        await ha.posun(10 * 60)
        assert povedane(ha) == [("obyvacka", "Odložený povel „zhasni svetlo v kuchyni“ sa nepodaril: svetlo v kuchyni nereaguje.")]
        assert napisane(ha) == [] and domov.neskor._planovane == {} and ha.sklad["redimo_domov_neskor"] == {"povely": []}
    skus(monkeypatch, skuska)


def test_ai_odpovie_iba_recou_rozhodnu_overene_zamery(monkeypatch):
    async def skuska(ha, domov):
        ha.pridaj("light.lampa", "Lampa", "on")
        volania = []

        async def vypni(ziadost):
            ha.stav("light.lampa", "off")
            o = odpoved("Zhasla som lampu.")
            o.success_results = [Ciel("Lampa", "entity", "light.lampa")]
            return o

        async def zlyha(ziadost):
            raise RuntimeError("porucha nástroja")

        async def rozhovor(**kw):
            volania.append(kw["text"])
            z = SimpleNamespace(slots={})
            if len(volania) <= 2:
                # Súbežné nástroje bežia v samostatných úlohách, do odpovede AI sa ich ciele neprenesú.
                pokusy = [vypni] if len(volania) == 1 else [vypni, zlyha]
                vysledky = await asyncio.gather(*(domov.pravda._obal("HassTurnOff", f)(z) for f in pokusy),
                                                  return_exceptions=True)
                assert vysledky[0].success_results and ha.states.get("light.lampa").state == "off"
            return ph.Vysledok(odpoved("Hotovo."))

        monkeypatch.setattr(sys.modules["homeassistant.components.conversation"], "async_converse", rozhovor)
        for pocet in (0, 1, 2):
            await zadaj(ha, "zhasni lampu", 1)
            await ha.posun(60)
            assert len(napisane(ha)) == pocet
        assert len(volania) == 3 and all("nepotvrdil" in text for _, text in napisane(ha))
        assert not povedane(ha)
    skus(monkeypatch, skuska)


def test_lehota_nedorucitelnej_spravy_prezije_restart(monkeypatch, caplog):
    ha = domacnost()
    teraz = datetime.fromisoformat(ph.HODINY["teraz"])
    ha.sklad["redimo_domov_neskor"] = {"povely": [
        dict(id="a", stav="oznam", veta="Súkromný text.", povel="zhasni lampu", ucet=JANA, izba=None,
             zariadenie=None, povod="mobil", telefon=None, oznam_do=(teraz - timedelta(seconds=1)).isoformat())]}

    async def skuska(ha, domov):
        prislo = agent(monkeypatch)
        await ha.posun(60)
        assert not prislo and not povedane(ha) and not napisane(ha)
        assert not domov.neskor._planovane and not ha.sklad["redimo_domov_neskor"]["povely"]
        assert "do 24 hodín" in caplog.text and "Súkromný text" not in caplog.text and "zhasni lampu" not in caplog.text
    skus(monkeypatch, skuska, ha=ha)


def test_odmietnutie_aj_chyba_agenta_su_neuspech_a_z_telefonu_pride_sprava(monkeypatch):
    async def skuska(ha, domov):
        agent(monkeypatch, odpoved("Lampu Ufo nepoznám. Skúste iné meno."), RuntimeError("agent spadol"))
        await zadaj(ha, "zapni lampu Ufo", 5)                            # z telefónu, izba nie je
        await zadaj(ha, "zapni práčku", 6, ha.obyvacka)
        await ha.posun(300)
        assert napisane(ha) == [("telefon-jana", "Odložený povel „zapni lampu Ufo“ sa nepodaril: lampu Ufo nepoznám.")]
        await ha.posun(60)
        assert povedane(ha) == [("obyvacka", "Odložený povel „zapni práčku“ nemá potvrdený výsledok: dom ho nevedel spracovať.")]
    skus(monkeypatch, skuska)


def test_v_nocnom_tichu_len_sprava_a_host_sa_dozvie_v_izbe_po_tichu(monkeypatch):
    async def skuska(ha, domov):
        agent(monkeypatch, *[odpoved("Nepodarilo sa mi to.", "error")] * 2)
        ha.stav(TICHO, "on")
        await zadaj(ha, "vypni televízor", 5, ha.obyvacka)
        await zadaj(ha, "vypni rádio", 5, ha.obyvacka, ucet=HOST)
        await ha.posun(300)
        assert povedane(ha) == []
        assert napisane(ha) == [("telefon-jana", "Odložený povel „vypni televízor“ sa nepodaril: nepodarilo sa mi to.")]
        ha.stav(TICHO, "off")
        await ha.posun(600)
        assert povedane(ha) == [("obyvacka", "Odložený povel „vypni rádio“ sa nepodaril: nepodarilo sa mi to.")]
        assert len(napisane(ha)) == 1                                   # hosťovi nikto nepíše
    skus(monkeypatch, skuska)


def test_odlozeny_povel_sa_znova_neodlozi(monkeypatch):
    async def skuska(ha, domov):
        vnorene = []

        async def rozhovor(hass, text, **k):
            vnorene.append(await zadaj(ha, text, 5))
            return ph.Vysledok(odpoved("Dobre."))
        monkeypatch.setattr(sys.modules["homeassistant.components.conversation"], "async_converse", rozhovor)
        await zadaj(ha, "zhasni lampu", 5)
        await ha.posun(300)
        assert vnorene[0].chyba == "failed_to_handle" and "znova neodkladám" in vnorene[0].text
        assert domov.neskor._planovane == {}
    skus(monkeypatch, skuska)


# --- pri zadaní ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("povel", ["odomkni predné dvere", "otvor bránu", "vypni alarm", "vypni zabezpečenie", "zatvor vodu", "zapni bojler",
                                   "zapni saunu", "prepni komoru"])
def test_citlive_sa_odlozit_neda(monkeypatch, povel):
    ha = domacnost()
    ha.pridaj("lock.vzor_komora", "Komora", "locked", supported_features=0)

    async def skuska(ha, domov):
        o = await zadaj(ha, povel, 10, ha.obyvacka)
        assert o.chyba == "failed_to_handle" and o.text.startswith("Zámky, brány, alarm, vodu ani ohrev na neskôr neodkladám")
        assert domov.neskor._planovane == {}
    skus(monkeypatch, skuska, ha=ha)


def test_najviac_desat_a_najviac_den(monkeypatch):
    async def skuska(ha, domov):
        prislo = agent(monkeypatch)
        o = await zadaj(ha, "zapni práčku", 24 * 60 + 1)
        assert o.chyba == "failed_to_handle" and "najviac o 24 hodín" in o.text and "pripomienku" in o.text
        assert (await zadaj(ha, "zapni práčku", 24 * 60)).text.startswith("Dobre, zajtra o 3:04 urobím")
        for i in range(9):
            assert (await zadaj(ha, f"zapni lampu {i}", 60 + i)).chyba is None
        o = await zadaj(ha, "zapni lampu", 5)
        assert o.chyba == "failed_to_handle" and "už 10" in o.text and len(domov.neskor._planovane) == 10
        assert (await zadaj(ha, "  ", 5)).text.startswith("Čo mám urobiť a o koľko minút?") and prislo == []
    skus(monkeypatch, skuska)


# --- čo je naplánované, zrušenie, reštart ---------------------------------------------------------------------------

def test_co_mas_naplanovane_a_zrus_aj_bez_ai(monkeypatch):
    async def skuska(ha, domov):
        ha.telefon("peter", "ucet-peter", "device_tracker.vzor_peter")
        prislo = agent(monkeypatch, odpoved("Vypla som rádio.", uspech=True))
        assert (await zadaj(ha, zamer="HlasNeskorCo")).text == "Na neskôr nemám naplánované nič."
        await zadaj(ha, "zhasni lampu", 20, ha.obyvacka)
        await zadaj(ha, "vypni rádio", 90, ucet="ucet-peter")
        ini = " Ďalšie odložené povely (1) zadal niekto iný."
        assert (await zadaj(ha, zamer="HlasNeskorCo")).text == "Na neskôr mám: o 3:24 zhasni lampu." + ini
        assert (await zadaj(ha, zamer="HlasNeskorZrus")).text == "Zrušené, neurobím: zhasni lampu." + ini
        assert (await zadaj(ha, zamer="HlasNeskorZrus")).text == "Od vás na neskôr nemám nič." + ini
        await ha.posun(90 * 60)
        assert [text for text, *_ in prislo] == ["vypni rádio"]
    skus(monkeypatch, skuska)


def test_po_restarte_prizna_a_nic_nevykona(monkeypatch):
    ha = domacnost()
    stary = {"id": "a1", "povel": "zhasni lampu", "kedy": "2026-01-02T03:30:00+00:00", "ucet": JANA, "izba": "obyvacka",
             "odkial": "Obývačka", "zariadenie": ha.obyvacka, "satelit": None, "agent": AGENT}
    ha.sklad["redimo_domov_neskor"] = {"povely": [stary]}

    async def skuska(ha, domov):
        prislo = agent(monkeypatch)
        assert povedane(ha) == []                                       # hlasové jednotky sa ešte pripájajú
        await ha.posun(60)
        assert povedane(ha) == [("obyvacka", "Po reštarte domu som odložený povel „zhasni lampu“ o 3:30 neurobila, ak ho ešte "
                                            "treba, povedzte ho znova.")]
        assert prislo == [] and domov.neskor._planovane == {} and ha.sklad["redimo_domov_neskor"] == {"povely": []}
    skus(monkeypatch, skuska, ha=ha)


def test_bez_ulozenia_nepotvrdi_ani_nespusti(monkeypatch):
    async def skuska(ha, domov):
        async def bez_zapisu(_):
            pass
        prislo = agent(monkeypatch)
        monkeypatch.setattr(domov.neskor._sklad, "async_save", bez_zapisu)
        o = await zadaj(ha, "zapni lampu", 1)
        assert o.chyba and "uložiť" in o.text
        await ha.posun(60)
        assert not prislo and not domov.neskor._planovane
    skus(monkeypatch, skuska)


def test_bez_dokazu_oznam_zostane_aj_pri_vypadku_telefonu(monkeypatch):
    async def skuska(ha, domov):
        stav = lambda: ha.sklad["redimo_domov_neskor"]["povely"]
        volania = []

        async def rozhovor(**kw):
            volania.append(stav()[0]["stav"])
            return ph.Vysledok(odpoved("Bezpečnostná poistka tento povel odmietla."))
        monkeypatch.setattr(sys.modules["homeassistant.components.conversation"], "async_converse", rozhovor)
        ha.pokazene.add("push")
        await zadaj(ha, "zhasni lampu", 1)
        assert stav()[0]["stav"] == "caka"
        await ha.posun(60)
        assert stav()[0]["stav"] == "oznam" and not napisane(ha)
        ha.pokazene.remove("push")
        await ha.posun(600)
        assert "nepotvrdil" in napisane(ha)[0][1] and not stav()
        assert volania == ["vykonava"] and not povedane(ha)
    skus(monkeypatch, skuska)


def test_po_pade_rozlisuje_neisty_vysledok_a_cakajuci_oznam(monkeypatch):
    ha = domacnost()
    zaznam = {"ucet": JANA, "izba": None, "zariadenie": None, "povod": "mobil", "telefon": None}
    ha.sklad["redimo_domov_neskor"] = {"povely": [
        dict(zaznam, id="a", povel="zapni lampu", stav="vykonava"),
        dict(zaznam, id="b", povel="zhasni lampu", stav="oznam", veta="Odložený povel zlyhal.")]}
    async def skuska(ha, domov):
        prislo = agent(monkeypatch)
        await ha.posun(60)
        assert not prislo and not domov.neskor._planovane
        assert "nepoznám výsledok" in ha.oznamy[0]["text"]
        assert ha.oznamy[1]["text"] == "Odložený povel zlyhal."
    skus(monkeypatch, skuska, ha=ha)


def test_mobil_v_izbe_posle_len_na_povodny_telefon(monkeypatch):
    async def skuska(ha, domov):
        ha.zariadenia[ha.obyvacka].config_entries = {"telefon-jana"}
        ha.zariadenie_app("iny-telefon", JANA, True)
        agent(monkeypatch, odpoved("Nepodarilo sa.", "error"))
        assert not (await zadaj(ha, "zapni lampu", 1, ha.obyvacka)).chyba
        await ha.posun(60)
        assert [k for k, _ in napisane(ha)] == ["telefon-jana"]
        assert not povedane(ha)
    skus(monkeypatch, skuska)


def test_vypadok_hlasu_nepovoli_spolocnu_spravu(monkeypatch):
    async def skuska(ha, domov):
        ha.nahlas = False
        agent(monkeypatch, odpoved("Nepodarilo sa.", "error"))
        await zadaj(ha, "zapni lampu", 1, ha.obyvacka)
        await ha.posun(60)
        assert len(povedane(ha)) == 1
        assert [k for k, _ in napisane(ha)] == ["telefon-jana"]
        assert not domov.neskor._planovane
    skus(monkeypatch, skuska)
