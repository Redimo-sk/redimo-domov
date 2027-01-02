"""Rozhrania učenia. Správcovia dostanú len svoje odpovede a v sieti čaká jediný návrh."""
import asyncio
import importlib.util
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

from test_ucenie import REPO, T, VETY, ku, profil, zapisane
from test_siet_pero import s_perom
from test_siet_sklad import novy_sklad
from siet.pero import Pero
import kardea_ha_stranka
import kardea_udaje


def test_stratena_odpoved_pera_neprida_druhy_navrh():
    pero = Pero(s_perom(novy_sklad()), teraz=lambda: datetime.fromtimestamp(T, timezone.utc))
    polia = ku.prispevok({"vzor": "nalej {spotrebič}", "znamena": "zapnúť {spotrebič}"})
    druh = polia.pop("druh")
    cislo = pero.napis(druh, polia)
    assert pero.napis(druh, polia) == cislo
    assert pero.napis(druh, {**polia, "nadpis": "Iný návrh"}) != cislo


def test_vypis_udajov_vyradi_staru_vetu(tmp_path, monkeypatch):
    u = zapisane(tmp_path, VETY[0])
    monkeypatch.setattr(kardea_udaje, "_cesta", lambda cesta: u.cesta)
    monkeypatch.setattr(kardea_udaje, "time", SimpleNamespace(time=lambda: T + 31 * 86400))
    assert not kardea_udaje._json(str(kardea_udaje.kardea_ucenie_udaje.SUBOR))["vety"]
    assert not u.citaj()["vety"]


def test_vseobecny_prehlad_povelov_neukaze_schvalene_vety(tmp_path):
    modul = SimpleNamespace(id="doplnok_naucene", cesta=tmp_path)
    (tmp_path / "vety.yaml.tpl").touch()
    assert not kardea_ha_stranka.vety(modul, profil(), SimpleNamespace(nasadit=(modul.id,)))


def test_odmietnutie_siete_nepripravi_zapis(tmp_path, monkeypatch):
    u = zapisane(tmp_path, VETY[0])
    with u.uprav() as s:
        s["pre_siet"] = [{"navrh": 1, "stav": "caka_na_navrh", "vzor": "zasvieť", "znamena": "zapnúť {svetlo}"}]
    navrhy = SimpleNamespace(nacitaj=lambda: [{"cislo": 1, "stav": "schvaleny"}])
    monkeypatch.setattr(ku, "navrhy_modul", lambda: SimpleNamespace(Navrhy=lambda: navrhy))
    sl = ku.Sluzba(None, u, "", profil=lambda: profil(moduly={"ucenie": True, "siet": False}))
    sl._do_siete()
    assert u.citaj()["pre_siet"][0]["stav"] == "caka_na_navrh"


def test_sukromna_odpoved_patri_k_ziadosti_a_spojeniu(monkeypatch):
    cesta = REPO / "jadro/homeassistant/custom_components/redimo_domov/ucenie.py"
    for meno, polia in {
        "probatio": {}, "aiohttp": {"web": None}, "homeassistant.components.http": {"HomeAssistantView": object},
        "homeassistant.components": {"frontend": None, "websocket_api": SimpleNamespace(event_message=lambda i, x: x)},
        "homeassistant.core": {"callback": None}, "homeassistant.helpers.start": {"async_at_started": None},
    }.items():
        monkeypatch.setitem(sys.modules, meno, SimpleNamespace(**polia))
    spec = importlib.util.spec_from_file_location("ucenie", cesta)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)

    async def skus():
        u = modul.Ucenie()
        spravy, vysledky, chyby = [], {}, []
        mozog = SimpleNamespace(send_message=spravy.append)
        u.spojenie = mozog, 10

        def ucet(meno, spravca):
            return SimpleNamespace(user=SimpleNamespace(id=meno, is_admin=spravca, is_active=True, system_generated=False),
                                   send_result=lambda i, x: vysledky.update({meno: x}), send_error=lambda *x: chyby.append(x))

        await u.vybav(None, ucet("host", False), {"id": 2})
        assert chyby[0][1] == "unauthorized" and not spravy
        ulohy = [asyncio.create_task(u.vybav(None, ucet(meno, True), {"id": 3, "volba": {"veta": i, "vyznam": meno}}))
                 for i, meno in enumerate(("a", "b"), 1)]
        await asyncio.sleep(0)
        for d in reversed(spravy):
            u.odpovedz(object(), d["cislo"], {})
            u.odpovedz(mozog, d["cislo"], d["volba"])
        await asyncio.wait_for(asyncio.gather(*ulohy), 2)
        assert vysledky == {"a": {"veta": 1, "vyznam": "a"}, "b": {"veta": 2, "vyznam": "b"}}
        assert not u.caka

    asyncio.run(skus())
