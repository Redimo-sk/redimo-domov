"""Nové zariadenie do rolí profilu a do modulov. Skutočný je profil, moduly aj triedenie, Home Assistant z test_ha_poistky.py."""
import asyncio
import json
import shutil
import time
from types import SimpleNamespace

import pytest

from test_ha_poistky import KOREN, FalosnyHa, kardea_domacnost, p

import kardea_moduly as km  # noqa: E402
import kardea_zariadenia as kz  # noqa: E402

MODULY = km.nacitaj_moduly()
DOBRE = [p.zistenie("subory", True, "Súbory sú zapísané."), p.zistenie("modul-tv", False, "Modulu Televízor niečo chýba.")]
ZLE = [p.zistenie("nacitanie", False, "Home Assistant nové súbory ešte nenačítal.")]


class Ha(FalosnyHa):
    def __init__(self):
        super().__init__()
        self.oblasti = [{"area_id": f"vzor_{i}", "name": i} for i in ("obyvacka", "kuchyna", "spalna", "pivnica")]
        self.jej, self.zaradene = {"vybavene": [], "zaradit": []}, []
        self.pridaj("light.vzor_svetla_obyvacka", "Svetlá", area_id="vzor_obyvacka")

    def pribudlo(self, eid, meno, izba, trieda="", svieti=False, **k):
        self.pridaj(eid, meno, area_id="vzor_" + izba, **k)
        self.jej["zaradit"].append({"entita": eid, "oblast": "vzor_" + izba, "trieda": trieda, "svieti": svieti})

    async def zavolaj(self, typ, cas=30, **polia):
        if typ == "redimo_domov/nove_zaradene":
            self.zaradene.append(polia)
            self.jej["zaradit"] = [z for z in self.jej["zaradit"] if z["entita"] not in polia["entity"]]
            return None
        return await super().zavolaj(typ, cas, **polia)


@pytest.fixture
def dom(tmp_path, monkeypatch):
    """(Home Assistant, cesta profilu, beh). Zapnuté sú svetlá, televízor aj odchod, závlaha nie."""
    cesta = tmp_path / "domacnost"
    shutil.copytree(KOREN / "domacnost-vzor", cesta)
    d = json.loads((cesta / "domacnost.json").read_text(encoding="utf-8"))
    d["moduly"].update(hlas=True, svetla=True, tv=True, odchod=True, dohlad=False)
    (cesta / "domacnost.json").write_text(json.dumps(d), encoding="utf-8")
    ha, nasadene = Ha(), []

    def beh(vysledok=DOBRE):
        async def nasad(menit, profil, token):
            nasadene.append(profil)
            return 1, vysledok
        profil = kardea_domacnost.nacitaj(cesta)
        return asyncio.run(kz.zarad(profil, "vzor", MODULY, nasad, spojenie=ha, stav=tmp_path / "stav.json",
                                    teraz=lambda: time.gmtime(1767225600)))
    ha.cesta, ha.nasadene = cesta, nasadene
    return ha, beh


def roly(ha, kde=None):
    return json.loads(((kde or ha.cesta) / "roly.json").read_text(encoding="utf-8"))


def test_nove_zariadenie_dostane_rolu_a_modul_ho_hned_pouzije(dom):
    ha, beh = dom
    pred = roly(ha)
    ha.pribudlo("light.vzor_lampa", "Lampa", "obyvacka")
    ha.pribudlo("binary_sensor.vzor_pohyb", "Pohyb", "kuchyna", "motion", svieti=True)
    ha.pribudlo("binary_sensor.vzor_tichy", "Pohyb spálňa", "spalna", "motion")                 # človek nechcel, aby rozsvecoval
    ha.pribudlo("sensor.vzor_jas", "Jas", "kuchyna", "illuminance")
    ha.pribudlo("media_player.vzor_tv", "Televízor", "spalna", "tv")
    kod, z = beh()
    assert kod == 0 and z[-1]["ok"] and roly(ha) == {
        **pred, "svetla.obyvacka": ["light.vzor_svetla_obyvacka", "light.vzor_lampa"],
        "svetla.pohyb_kuchyna": ["binary_sensor.vzor_pohyb"], "svetla.jas_kuchyna": ["sensor.vzor_jas"],
        "tv.televizory": ["media_player.vzor_tv"]}
    (profil,) = ha.nasadene
    balik = km.vypln_modul(MODULY["svetla"], profil, ("hlas", "svetla"))[0][km.cesty("svetla")["balik"]]
    assert "redimo_domov_svetla_pohyb_kuchyna" in balik and "binary_sensor.vzor_pohyb" in balik
    assert ha.zaradene == [{"entity": ["light.vzor_lampa", "binary_sensor.vzor_pohyb", "binary_sensor.vzor_tichy",
                                       "sensor.vzor_jas", "media_player.vzor_tv"], "moduly": ["Svetlá", "Televízor"], "ok": True}]
    zaloha = ha.cesta.with_name("domacnost-zalohy") / "20260101-000000"
    assert roly(ha, zaloha) == pred and beh()[1][0]["co"].startswith("Žiadne nové zariadenie") and len(ha.nasadene) == 1


def test_co_si_modul_najde_sam_sa_do_profilu_nepise(dom):
    ha, beh = dom
    pred = roly(ha)
    ha.pribudlo("light.vzor_kuchyna", "Linka", "kuchyna")                                       # izba bez zoznamu svetiel
    ha.pribudlo("fan.vzor_vetrak", "Vetrák", "kuchyna")                                         # čo má robiť, povie až človek
    ha.pribudlo("light.vzor_pivnica", "Pivnica", "pivnica")                                     # miestnosť, ktorú profil nemá
    assert beh()[0] == 0 and roly(ha) == pred and ha.nasadene == [] and ha.zaradene[0]["moduly"] == ["Svetlá"]


def test_prvy_vysavac_dom_hned_posle_upratovat_dalsi_uz_nie(dom):
    ha, beh = dom
    ha.pribudlo("vacuum.vzor_robot", "Robot", "kuchyna")
    assert beh()[0] == 0 and roly(ha)["spotrebice.vysavac"] in ("vacuum.vzor_robot", ["vacuum.vzor_robot"])
    ha.pribudlo("vacuum.vzor_druhy", "Druhý robot", "spalna")
    assert beh()[0] == 0 and roly(ha)["spotrebice.vysavac"] in ("vacuum.vzor_robot", ["vacuum.vzor_robot"])


def test_prvy_vypinac_svetla_nevyradi_ostatne_svetla_izby(dom):
    ha, beh = dom
    ha.pridaj("light.vzor_linka", "Linka", area_id="vzor_kuchyna")
    ha.pribudlo("switch.vzor_strop", "Strop", "kuchyna", "svetlo")
    ha.pribudlo("switch.vzor_kavovar", "Kávovar", "kuchyna")
    assert beh()[0] == 0 and roly(ha)["svetla.kuchyna"] == ["light.vzor_linka", "switch.vzor_strop"]


def test_citlive_ani_druhy_zapis_toho_isteho_televizora(dom):
    ha, beh = dom
    ha.pribudlo("media_player.vzor_tv", "Televízor", "spalna", "tv")
    beh()
    ha.pribudlo("media_player.vzor_tv_cast", "Televízor cez inú integráciu", "spalna", "tv")
    ha.pribudlo("media_player.vzor_tv_2", "Televízor hore", "obyvacka", "tv")
    ha.pribudlo("switch.vzor_brana", "Brána", "obyvacka", "svetlo")                             # integrácia by to nemala poslať
    ha.pribudlo("binary_sensor.vzor_garaz", "Garáž", "obyvacka", "garage_door")
    ha.jej["zaradit"].append({"entita": "light.vzor_zmazane", "oblast": "vzor_obyvacka", "trieda": "", "svieti": False})
    assert beh()[0] == 0
    r = roly(ha)
    assert r["tv.televizory"] == ["media_player.vzor_tv", "media_player.vzor_tv_2"]
    assert r["svetla.obyvacka"] == "light.vzor_svetla_obyvacka"
    assert r["dvere.garaz"] == ["binary_sensor.vzor_garaz"] and ha.jej["zaradit"] == []


def test_rozrobeny_navrh_profilu_dostane_to_iste(dom):
    ha, beh = dom
    navrh = ha.cesta.with_name("domacnost-navrh")
    shutil.copytree(ha.cesta, navrh)
    (navrh / "roly.json").write_text(json.dumps({**roly(ha), "svetla.obyvacka": ["light.vzor_ina"]}), encoding="utf-8")
    ha.pribudlo("light.vzor_lampa", "Lampa", "obyvacka")
    assert beh()[0] == 0
    assert roly(ha, navrh)["svetla.obyvacka"] == ["light.vzor_ina", "light.vzor_svetla_obyvacka", "light.vzor_lampa"]


def test_neuspesne_nasadenie_skusi_trikrat_a_potom_to_povie(dom):
    ha, beh = dom
    ha.pribudlo("light.vzor_lampa", "Lampa", "obyvacka")
    for _ in range(2):
        kod, z = beh(ZLE)
        assert kod == 1 and z[-1]["id"] == "nacitanie" and ha.zaradene == [] and ha.jej["zaradit"]
    kod, z = beh(ZLE)
    assert kod == 1 and "09-moduly" in z[-1]["rada"] and ha.zaradene[0]["ok"] is False and len(ha.nasadene) == 3
    ha.pribudlo("light.vzor_dalsia", "Ďalšia", "obyvacka")
    beh(ZLE)
    assert beh()[0] == 0 and ha.zaradene[-1]["ok"] and len(ha.nasadene) == 5                # po chybe sa nasadí aj bez novej roly


def test_neplatny_profil_sa_nezapise(dom):
    ha, beh = dom
    pred = roly(ha)
    ha.pribudlo("light.vzor_lampa", "Lampa", "obyvacka")
    zly = kardea_domacnost.nacitaj(ha.cesta)
    with pytest.raises(kardea_domacnost.ChybaProfilu):
        kz.zapis_roly(zly, {"zlá rola": ["light.vzor_lampa"]}, "20260101-000000")
    assert roly(ha) == pred and not ha.cesta.with_name("domacnost-zalohy").exists()


def test_sluzba_clenov_len_povie_ze_je_co_zaradit(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(KOREN / "jadro"))
    from siet import clenovia as cn
    monkeypatch.setattr(cn, "ZARIADENIA", str(tmp_path / "zariadenia"))
    odpoved = cn.Sluzba(SimpleNamespace(snimka=dict), None).vybav({"co": "zariadenia", "cislo": 1})
    assert odpoved == {"ok": True, "udaje": {}, "snimka": {}} and (tmp_path / "zariadenia").read_text() == "zarad\n"


def test_prikazovy_riadok(monkeypatch, tmp_path, capsys):
    assert kz.main([]) == 2
    monkeypatch.setenv("KARDEA_DOMACNOST", str(tmp_path / "nie-je"))
    assert kz.main(["zarad"]) == 3 and json.loads(capsys.readouterr().out)[0]["id"] == "profil"


@pytest.mark.parametrize("nove, ok", [({"light": []}, True), ({"switch": ["svetlo"]}, True), ({"cover": []}, False),
                                      ({"light": "svetlo"}, False), ([], False)])
def test_pole_nove_v_opise_modulu(nove, ok):
    r = {"rola": "svetla.vzor", "domena": ["light", "switch"], "povinna": False, "viac": True, "otazka": "Ktoré?", "nove": nove}
    if ok:
        assert km._rola(r, "vzor").nove == nove
    else:
        with pytest.raises(km.ChybaModulu, match="nove"):
            km._rola(r, "vzor")
