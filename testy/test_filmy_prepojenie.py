"""Od zapnutia modulu po výber z telefónu a hlasovej jednotky."""
import asyncio
from types import SimpleNamespace as S
from unittest.mock import AsyncMock, Mock

from rd.kroky import k09_moduly
from testy.test_filmy import dom, medium, TV, H, UD, ZDROJ
import kardea_app as app


def test_prepnutie_bez_suhlasu(monkeypatch):
    stroj = S(spusti=Mock(return_value=S(kod=1)))
    k = S(stroje={"mozog": stroj}, zapis=Mock())
    monkeypatch.setattr(k09_moduly, "nacitaj_profil", lambda _: {"suhlasy": {}})
    assert k09_moduly.KROK.prepni(k, "filmy", True) == 1
    assert "Filmy" in k.zapis.call_args.args[0]


def test_panel_a_rozhovor_v_telefone(dom):
    dom.pridaj("a", "Les", vek=0)
    dom.f.dalsia = float("inf")
    asyncio.run(dom.f.obnov())
    dom.d.clenovia._pristup = lambda c: "cely"
    a = S(_domov=dom.d, _pravo=Mock(), rozhovor=AsyncMock())
    def vybav(druh, cesta, cas, **data):
        assert cesta == "redimo_domov/aplikacia_rozhovor"
        return asyncio.run(dom.ha.aplikacia._rozhovor(a, data))
    profil = S(modul=lambda m: m == "filmy", rola=lambda r: ZDROJ)
    j = S(dom=S(profil=profil, planuje=False, rozhovor=lambda kto: kto.plny), _vybav=vybav)
    web = S(server=S(jadro=j), _json=Mock())
    r = app.Relacia("", "", "vlastnik", "")
    kto = S(plny=True, osoba=r.osoba, spravca=True)
    app.Rozhranie.rozhovor(web, r, kto, {})
    vyber = web._json.call_args.args[1]["filmy"]
    assert len(vyber) == 1 and vyber[0]["nazov"] == "Les"
    dom.stavy[TV].state = "playing"
    def otazka(v):
        return app.Jadro.opytaj_sa(j, r, kto, {"otazka": v})[1]
    assert "obsadený" in otazka("Pusti výber " + vyber[0]["id"])["odpoved"]
    assert r.rozhovor == [["Súkromná požiadavka", "Vybavená miestne."]]
    dom.stavy[TV].state = "idle"
    assert "zmenil" in otazka("áno")["odpoved"]
    del dom.stavy[dom.m.SENZOR]
    assert not otazka("Pusti výber " + vyber[0]["id"])["ok"]
    a.rozhovor.assert_not_called()
    dom.volaj.assert_not_called()


def test_bez_kniznice_ostane_rozhranie_rovnake():
    j = S(dom=S(profil=S(modul=lambda m: True, rola=lambda r: None)), _vybav=Mock())
    web = S(server=S(jadro=j), _json=Mock())
    kto = S(plny=True, osoba="vlastnik")
    app.Rozhranie.rozhovor(web, S(rozhovor=[]), kto, {})
    web._json.assert_called_once_with(200, {"ok": True, "rozhovor": []})
    j._vybav.assert_not_called()
    j.dom.profil.rola = lambda r: ZDROJ
    j._vybav.side_effect = app.BezSpojenia("Nedostupné")
    app.Rozhranie.rozhovor(web, S(rozhovor=[]), kto, {})
    web._json.assert_called_with(200, {"ok": True, "rozhovor": []})


def test_hlasovy_ucet_a_spolocna_jednotka(dom):
    dom.pridaj("a", "Les", sekundy=3000)
    dom.stavy[H].attributes["pozeranie"] = [dict(id="a", pozicia=920, kedy=dom.cas[0].isoformat())]
    dom.d.clenovia.podla_uctu = lambda u: {"osoba": "vlastnik"}
    dom.d.hass.data["redimo_domov"] = dom.d
    async def hovor():
        dom.d.hass.loop = asyncio.get_running_loop()
        p = dom.ha.pocuvanie.Pocuvanie(dom.d.hass)
        model = AsyncMock(return_value="iná otázka")
        async def veta(v, kto=None):
            return await p._vybav(kto, "sk", v, S(user_id="vlastnik"), model)
        assert "Les" in await veta("čo máme nedopozerané")
        assert await veta("čo máme nedopozerané", "jednotka") == dom.m.NEVIDIM
        assert "hodnotenie" in await veta("čo si dnes pozrieme", "jednotka")
        assert await veta("pusti hudbu, film až neskôr") == "iná otázka"
        model.assert_awaited_once()
    asyncio.run(hovor())


def test_obnova_po_restarte_a_sukromny_titul(dom):
    stare = dom.pridaj("stare", "Staré")
    dom.f.sklad.async_load.return_value = {"zdroj": ZDROJ, "tituly": {"stare": stare},
                                         "odmietnute": {dom.m.skupina(stare): {"dom": 1}}}
    dom.f.zdroj = None
    dom.hrac.async_browse_media.side_effect = OSError
    asyncio.run(dom.f.obnov())
    assert dom.pytaj("čo si pozrieme").startswith("Ďalší")
    dom.stavy[UD].attributes["tituly"] = {"stare": {"sukromne": True}}
    dom.f.dalsia = 0
    asyncio.run(dom.f.obnov())
    assert not dom.f.data["tituly"]


def test_diel_zo_stromu_a_odvolany_suhlas(dom):
    vetvy = {None: [medium("s", "Les", "tv_show", True)],
             "s": [medium("se", "Séria 2", "season", True)],
             "se": [medium("e", "S02E04 Cesta", "episode")]}
    dom.hrac.async_browse_media.side_effect = lambda typ, k: S(children=vetvy[k])
    dom.stavy[UD].attributes["tituly"] = {"e": {"sekundy": 3600}}
    asyncio.run(dom.f.obnov())
    t = dom.f.data["tituly"]["e"]
    assert (t["serial"], t["seria"], t["diel"]) == ("s", 2, 4)
    dom.stavy[H].attributes["pozeranie"] = [dict(id="e", pozicia=920, kedy=dom.cas[0].isoformat())]
    async def priebeh():
        assert "Skúsim" in dom.pytaj("pokračuj v seriáli")
        dom.stav.attributes["historia"] = []
        await dom.f.start
    asyncio.run(priebeh())
    dom.volaj.assert_not_called()


def test_neisty_vysledok_sa_neopakuje(dom):
    dom.pridaj("a", "Les")
    dom.volaj.side_effect = TimeoutError
    async def priebeh():
        assert "Skúsim" in dom.pytaj("pusti film Les")
        await dom.f.start
    asyncio.run(priebeh())
    dom.volaj.assert_awaited_once()


def test_vyber_a_dalsi_tip(dom):
    dom.pridaj("a", "Les", zanre=["dráma"], sekundy=4800)
    dom.pridaj("b", "Pole", zanre=["komédia"], sekundy=7200)
    dom.stav.attributes["oblubene"] = ["komédia"]
    dom.f.dalsia = float("inf")
    asyncio.run(dom.f.obnov())
    assert dom.pytaj("vyber dňa") == "Les, Pole"
    dom.stavy[TV].state = "paused"
    assert "Pole" in dom.pytaj("pusti ten druhý")
    assert dom.f.odpoved("Čo si dnes pozrieme?", "vlastnik", "iný") == "Pole"
    assert dom.f.odpoved("niečo iné", "vlastnik", "iný") == "Les"
    assert dom.pytaj("nájdi film Les") == "Les"
    assert dom.pytaj("nepáči sa mi").startswith("Ďalší")
    assert "Les" in dom.pytaj("moje odmietnuté filmy")
    assert "odstránila" in dom.pytaj("zabudni moje odmietnuté filmy")
