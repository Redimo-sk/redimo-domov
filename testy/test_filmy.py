"""Film podľa skutočného id, so skúšobným prehliadačom médií a pevnými hodinami."""
import asyncio
import importlib
from datetime import timedelta
from types import SimpleNamespace as S
from unittest.mock import AsyncMock

import pytest

from rd import suhlasy
from testy import pomoc_ha, pomoc_moduly as p
from kardea_ha_poistky import SUBORY_INTEGRACIE

TV = "media_player.vzor_tv"
ZDROJ = "media_player.vzor_kniznica"
UD = "sensor.vzor_tituly"
H = "sensor.vzor_historia"


def test_modul():
    assert {"filmy.py", "rozhovor.py"} <= set(SUBORY_INTEGRACIE)
    assert {"filmy", "filmy_historia", "filmy_ai"} <= suhlasy.otazky().keys()
    d = p.bohata()
    assert not d.modul("filmy")
    d = p.uprav(d, suhlasy={"filmy": True})
    assert d.modul("filmy")
    def senzor(d):
        return p.vypln(d, "filmy")[0]["template"][0]["sensor"][0]
    a = senzor(d)["attributes"]
    assert a["vyber"] == "" and "vzor" not in a["historia"]
    assert senzor(p.uprav(d, roly={"tv.televizory": TV}))["state"] == "vypnuté"
    d = p.uprav(d, suhlasy=dict.fromkeys(suhlasy.otazky(), True))
    a = senzor(d)["attributes"]
    assert a["vyber"].startswith("ai_task.") and "sensor.vzor" in a["historia"]
    dom = p.Dom(d, moduly=("hlas", "tv", "filmy"))
    assert dom.sablona(a["bezpecne"], {}) is True
    dom.zmen("binary_sensor.vzor_plyn", "on", device_class="gas")
    assert dom.sablona(a["bezpecne"], {}) is False


def medium(k, nazov, druh="movie", priecinok=False):
    return S(media_content_type=druh, media_content_id=k, title=nazov, media_class=druh,
             can_play=not priecinok, can_expand=priecinok)


@pytest.fixture
def dom(monkeypatch):
    ha = pomoc_ha.integracia(monkeypatch, components__media_player__const={"DATA_COMPONENT": "media_player"})
    m = importlib.import_module(ha.__name__ + ".filmy")
    ludia = {k: {"osoba": k, "profil": k, "uloha": k} for k in ("vlastnik", "dieta", "host", "dospely")}
    clenovia = S(podla_cisla=ludia.get, smie=lambda c, co: True)
    stav = S(state=ZDROJ, attributes=dict(tv=TV, bezpecne=True, historia=[H], udaje=UD))
    stavy = {m.SENZOR: stav, TV: S(state="idle", attributes={}), UD: S(attributes={"tituly": {}}),
             H: S(state="ok", attributes=dict(profil="vlastnik", pozeranie=[]))}
    hrac = S(async_browse_media=AsyncMock(return_value=S(children=[])))
    hass = S(states=stavy, async_create_task=asyncio.create_task, services=S(async_call=AsyncMock()),
             data={"media_player": S(get_entity=lambda k: hrac if k == ZDROJ else None)})
    d = S(hass=hass, clenovia=clenovia, _straz_plati=lambda: True,
          vybavenie=S(_zaradenie=lambda: S(bezna=lambda e: e == TV, druhy={})))
    cas = [p.TERAZ]
    sklad = S(async_load=AsyncMock(return_value=None), async_delay_save=lambda *_: None)
    f = d.filmy = m.Filmy(d, lambda: cas[0], sklad)
    f.zdroj = ZDROJ
    f.data = {"zdroj": ZDROJ, "tituly": {}}

    def pridaj(k, meno, druh="movie", **udaje):
        t = m.titul(medium(k, meno, druh), {k: udaje}, "", None)
        t["herci"] = udaje.get("herci", [])
        f.data["tituly"][k] = t
        return t

    return S(f=f, m=m, d=d, ha=ha, stavy=stavy, stav=stav, hrac=hrac, cas=cas, pridaj=pridaj,
             volaj=hass.services.async_call, pytaj=lambda v: f.odpoved(v, "vlastnik", "telefon"))


def test_obnova_po_hodine_a_vypadok_vetvy(dom):
    f = dom.f
    for i in range(3):
        dom.pridaj(str(i), "Les " + str(i))
    dom.pridaj("s", "Diel", "episode")
    async def strom(typ, k):
        if k:
            raise OSError
        return S(children=[medium("4", "Voda"), medium("s", "Seriály", "tv_show", True)])
    dom.hrac.async_browse_media.side_effect = strom
    asyncio.run(f.obnov())
    assert set(f.data["tituly"]) == {"0", "1", "2", "s"}
    asyncio.run(f.obnov())
    assert dom.hrac.async_browse_media.await_count == 2
    dom.cas[0] += timedelta(hours=1)
    dom.hrac.async_browse_media.side_effect = None
    dom.hrac.async_browse_media.return_value = S(children=[medium("4", "Voda"), medium("5", "Pole")])
    asyncio.run(f.obnov())
    assert set(f.data["tituly"]) == {"4", "5", "s"}
    del dom.stavy[dom.m.SENZOR]
    asyncio.run(f.obnov())
    assert not f.data and dom.pytaj("čo si dnes pozrieme") is None


def test_obsadenie_a_neplatne_polozky(dom):
    deti = [medium(str(i), "Film") for i in range(61)]
    deti += [medium("https:" + "//vzor", "Cudzí"), medium("x", "Video", "video"), medium("y", "Skryté"), None]
    dom.hrac.async_browse_media.return_value = S(children=deti)
    u = {str(i): {"herci": ["Herec"]} for i in range(61)}
    u["y"] = {"sukromne": True}
    nove, posun = asyncio.run(dom.m.katalog(dom.hrac, u, {}, 0))
    assert len(nove) == 61 and sum(bool(t["herci"]) for t in nove.values()) == 60
    nove, _ = asyncio.run(dom.m.katalog(dom.hrac, u, nove, posun))
    assert all(t["herci"] for t in nove.values())


def test_vyber_na_dnes(dom):
    for i in range(10):
        dom.pridaj(str(i), "Film " + str(i), sekundy=5700 if i == 0 else 5701, zanre=["dráma", "komédia"])
    f = dom.f
    f.dalsia = float("inf")
    dom.cas[0] = p.TERAZ.replace(hour=11)
    asyncio.run(f.obnov())
    assert not f.panel("vlastnik")
    dom.cas[0] += timedelta(hours=1)
    asyncio.run(f.obnov())
    panel = f.panel("vlastnik")
    assert len(panel) == 8 and panel[0]["skupina"] == "Krátke"
    assert not f.panel("host") and not f.panel("dieta")
    assert {t["skupina"] for t in panel} == {"Spolu", "Hlbšie", "Ľahké", "Krátke"}
    dom.stavy[TV].state = "playing"
    assert "spustiť Film 0" in dom.pytaj("pusti výber " + panel[0]["id"])
    dom.cas[0] += timedelta(days=1)
    asyncio.run(f.obnov())
    assert "neplatí" in dom.pytaj("pusti výber " + panel[0]["id"])
    assert len(f.panel("vlastnik")) == 2
    dom.cas[0] += timedelta(days=13)
    asyncio.run(f.obnov())
    assert len(f.panel("vlastnik")) == 8


def test_ai_len_indexy(dom):
    ponuka = [dom.pridaj(str(i), str(i)) for i in range(3)]
    assert asyncio.run(dom.f.zorad("", ponuka)) == ponuka
    dom.volaj.assert_not_called()
    dom.volaj.return_value = {"data": '[2, 2, "cudzí film", -1, 25]'}
    assert asyncio.run(dom.f.zorad("ai_task.vzor", ponuka)) == [ponuka[2], *ponuka[:2]]
    dom.volaj.side_effect = TimeoutError
    assert asyncio.run(dom.f.zorad("ai_task.vzor", ponuka)) == ponuka


def test_tip_a_odmietnutie(dom):
    dom.pridaj("a", "Cesta", sekundy=7501)
    dom.pridaj("b", "Obloha", sekundy=6000)
    dom.pridaj("c", "Obloha 2", sekundy=7200)
    dom.pridaj("d", "Vianoce")
    dom.cas[0] = p.TERAZ.replace(hour=21)
    assert dom.pytaj("Čo si dnes pozrieme?") == "Obloha"
    assert dom.pytaj("Nepáči sa mi") == "Cesta"
    assert "Obloha" in dom.pytaj("moje odmietnuté filmy")
    assert "Ďalší" in dom.pytaj("už sme videli")
    assert len(dom.f.data["odmietnute"]) == len(dom.f.data["videne"]) == 1
    assert dom.pytaj("niečo vianočné") == "Vianoce"
    assert "odstránila" in dom.pytaj("zabudni moje odmietnuté filmy")
    assert dom.f.odpoved("niečo krátke", "vlastnik", "iny") == "Obloha"


def test_hladanie(dom):
    dom.pridaj("a", "Vlak", iny="Rýchlik", sekundy=7200, vek=10, zanre=["komédia"], herci=["Herečka"])
    dom.pridaj("b", "Tunel", sekundy=7201, vek=10, zanre=["komédia"])
    dom.pridaj("c", "Most")
    assert dom.pytaj("nájdi film Rýchlika") == "Vlak"
    assert dom.pytaj("kto v tom hrá?") == "Hrajú Herečka."
    v = dom.pytaj("komédia do dvoch hodín pre desaťročné dieťa")
    assert "Vlak" in v and "Tunel" not in v and "Most" not in v and "hodnotenie" in v
    assert "dĺžku" in dom.pytaj("film do 80 minút nad 90 minút")
    assert dom.pytaj("zapni svetlo") is None
    assert dom.f.odpoved("nájdi film Most", "dieta", "a") == dom.m.ZIADNE
    assert dom.f.odpoved("nájdi film Vlak", "host", "a").startswith("K filmom")


def test_potvrdenie_a_rok(dom):
    dom.pridaj("a", "Výprava (2001)")
    dom.pridaj("b", "Výprava (2005)")
    dom.stavy[TV].state = "unknown"
    assert "rok" in dom.pytaj("pusti film Výprava")
    assert "2005" in dom.pytaj("z roku 2005")
    assert dom.f.odpoved("áno", "vlastnik", "inde") is None
    dom.cas[0] += timedelta(seconds=181)
    assert "neplatí" in dom.pytaj("áno")
    assert "2001" in dom.pytaj("pusti film Výprava 2001")
    dom.pridaj("a", "Iný")
    assert "neplatí" in dom.pytaj("áno")
    dom.volaj.assert_not_called()


def test_neista_zhoda_a_zmena_stavu(dom):
    dom.pridaj("a", "Výprava")
    assert "Myslíte" in dom.pytaj("pusti film Výpraba")
    dom.stavy[TV].state = "paused"
    assert "obsadený" in dom.pytaj("áno")
    dom.stavy[TV].attributes["media_content_id"] = "ine"
    assert "obsadený" in dom.pytaj("áno")
    async def potvrd():
        assert "Skúsim" in dom.pytaj("áno")
        await dom.f.start
    asyncio.run(potvrd())
    assert dom.volaj.await_count == 1 and dom.volaj.await_args.args[2]["media_content_id"] == "a"
    dom.stavy[TV] = S(state="playing", attributes={"media_content_id": "a"})
    assert "už hrá" in dom.pytaj("pusti film Výprava")


def test_zastav_a_plyn(dom):
    dom.pridaj("a", "Výprava")
    dom.stavy[TV].state = "off"
    async def spusti():
        dom.pytaj("čo si pozrieme")
        assert "Skúsim" in dom.pytaj("pusti ten prvý")
        await asyncio.sleep(0)
        assert "Ešte" in dom.pytaj("pusti film Výprava")
        assert "Ruším" in dom.pytaj("zastav")
        with pytest.raises(asyncio.CancelledError):
            await dom.f.start
    asyncio.run(spusti())
    assert dom.volaj.await_count == 1 and dom.volaj.await_args.args[1] == "redimo_domov_tv_povel"
    dom.stav.attributes["bezpecne"] = False
    assert "bezpečne" in dom.pytaj("pusti film Výprava")
    dom.stav.attributes["bezpecne"] = True
    dom.d._straz_plati = lambda: False
    assert "bezpečne" in dom.pytaj("pusti film Výprava")


def test_pokracovanie(dom):
    a = dom.pridaj("a", "Diel", "episode", serial="les", seria=1, diel=2, sekundy=1800)
    dom.pridaj("b", "Diel", "episode", serial="lesy", seria=1, diel=3)
    c = dom.pridaj("c", "Diel", "episode", serial="les", seria=2, diel=1)
    d = dom.pridaj("d", "Diel", "episode", serial="les", seria=1, diel=5)
    def dalej(pozicia, videne=()):
        return dom.m.pokracovanie(a, pozicia, dom.f.data["tituly"].values(), videne)
    assert dalej(59) == (None, 0)
    assert dalej(60) == (a, 50)
    assert dalej(1680) == (a, 1670)
    assert dalej(1681) == (d, 0)
    assert dalej(1799, {"d"}) == (c, 0)


def test_historia_je_sukromna(dom):
    dom.pridaj("a", "Výprava", sekundy=1500)
    assert "nenašla" in dom.pytaj("pokračuj v seriáli")
    riadky = dom.stavy[H].attributes["pozeranie"]
    def zaznam(dni, p, **polia):
        return dict(id="a", pozicia=p, kedy=(pustenie - timedelta(days=dni)).isoformat(), **polia)
    pustenie = p.TERAZ
    riadky.extend([zaznam(15, 901), zaznam(1, 900, sukromne=True), zaznam(2, 1200), zaznam(3, 899)])
    assert "nenašla" in dom.pytaj("čo máme nedopozerané")
    riadky.append(zaznam(14, 900))
    assert "Výprava" in dom.pytaj("čo máme nedopozerané")
    assert dom.f.odpoved("čo sme pozerali naposledy", "dospely", "iny") == dom.m.NEVIDIM
    dom.stav.attributes["historia"] = []
    assert dom.pytaj("áno") == dom.m.NEVIDIM
    dom.stav.attributes["historia"] = [H]
    riadky.append(zaznam(0, 900, sluzba="Iná služba"))
    assert "Otvorte" in dom.pytaj("čo sme pozerali naposledy")
    dom.volaj.assert_not_called()


def test_posun_az_po_overeni_id(dom):
    dom.pridaj("a", "Výprava", sekundy=1500)
    dom.stavy[H].attributes["pozeranie"] = [dict(id="a", pozicia=900, kedy=p.TERAZ.isoformat())]
    async def sluzba(d, co, data, **kw):
        if co == "play_media":
            dom.stavy[TV] = S(state="playing", attributes={"media_content_id": data["media_content_id"]})
    dom.volaj.side_effect = sluzba
    async def pokracuj():
        assert "Skúsim" in dom.pytaj("dopozeraj film")
        await dom.f.start
    asyncio.run(pokracuj())
    assert dom.volaj.await_count == 2 and dom.volaj.await_args.args[2]["seek_position"] == 890


def test_miestny_rozhovor(dom):
    dom.pridaj("a", "Výprava", vek=0)
    assert asyncio.run(dom.ha.rozhovor.miestne(dom.d, "čo si dnes pozrieme")) == "Výprava"
    assert asyncio.run(dom.ha.rozhovor.miestne(dom.d, "niečo iné")).startswith("Ďalší")
    assert asyncio.run(dom.ha.rozhovor.miestne(dom.d, "čo sme pozerali naposledy")) == dom.m.NEVIDIM
