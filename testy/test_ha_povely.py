"""Slovenské povely v Home Assistante podľa profilu; falošný Home Assistant má tvar odpovedí ako skutočný."""
import asyncio
import copy
import dataclasses
import json
import sys
from pathlib import Path

import pytest

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_domacnost  # noqa: E402
import kardea_ha_povely as h  # noqa: E402

from testy.test_ha_priprava import FalosnyHa as Zaklad  # noqa: E402
from testy.test_krok_moduly import nenacitane  # noqa: E402

from rd import kroky as K  # noqa: E402
from rd.kroky import k08_hlas as k08  # noqa: E402
from rd.stroj import ChybaPrikazu, Stroj, Vystup  # noqa: E402

PROFIL = kardea_domacnost.nacitaj(KOREN / "domacnost-vzor")


class FalosnyHa(Zaklad):
    """K falošnému Supervisoru pridá oblasti, asistentov a stroje na prepis a hlas."""

    def __init__(self):
        super().__init__()
        self.oblasti = {m.oblast_ha: {"area_id": m.oblast_ha, "name": m.nazov, "aliases": []} for m in PROFIL.miestnosti}
        self.asistenti = {"pipelines": [{"id": "p0", "name": "Home Assistant", "language": "en"}], "preferred_pipeline": "p0"}
        self.hlas_domu = False                                        # má integrácia redimo_domov svoj hlas?

    def __call__(self, adresa, tajomstva):
        assert adresa == PROFIL.adresa("ha")
        return self

    async def zavolaj(self, typ, cas=30, **polia):
        if typ == "config/area_registry/list":
            return copy.deepcopy(list(self.oblasti.values()))
        if typ == "assist_pipeline/pipeline/list":
            return copy.deepcopy(self.asistenti)
        if typ == "conversation/process":
            return {"response": {"response_type": "action_done"}}
        if typ in ("stt/engine/list", "tts/engine/list"):
            druh = typ[:3]
            nas = [{"engine_id": h.PREPIS[3], "supported_languages": ["sk"]}] if druh == "stt" else [
                {"engine_id": h.HLAS[3], "supported_languages": ["en_US", "sk_SK"]}]
            return {"providers": [{"engine_id": druh + ".cudzi", "supported_languages": ["sk-SK"]},
                                  *(nas if "core_piper" in self.potvrdene else []),
                                  *([{"engine_id": h.HLAS_DOMU, "supported_languages": ["sk-SK"]}]
                                    if druh == "tts" and self.hlas_domu else [])]}
        if typ == "config/area_registry/update":
            self.oblasti[polia["area_id"]]["aliases"] = polia["aliases"]
        elif typ == "assist_pipeline/pipeline/create":
            self.asistenti["pipelines"].append({"id": "p1", **polia})
        elif typ == "assist_pipeline/pipeline/update":
            self.asistenti["pipelines"][1] = {"id": polia.pop("pipeline_id"), **polia}
        elif typ == "assist_pipeline/pipeline/set_preferred":
            self.asistenti["preferred_pipeline"] = polia["pipeline_id"]
        else:
            return await super().zavolaj(typ, cas, **polia)
        self.zmeny.append(typ)


def beh(ha, menit, profil=PROFIL):
    kod, z = asyncio.run(h.priprav(menit, profil, "vzor", spojenie=ha))
    return kod, {x["id"]: x for x in z}


def test_tvary_miestnosti_z_profilu():
    m = PROFIL.miestnost("obyvacka")
    assert h.tvary(m) == ["obývačke", "obývačky"]
    vseobecna = m.__class__(**{**m.__dict__, "nazov": "Kinosála", "kde": "v miestnosti Kinosála", "kam": "do miestnosti Kinosála"})
    assert h.tvary(vseobecna) == []
    na = m.__class__(**{**m.__dict__, "nazov": "Chodba", "kde": "na chodbe", "kam": "na chodbu"})
    assert h.tvary(na) == ["chodbe", "chodbu"]


def test_nastavi_raz_a_mena_od_cloveka_ostanu():
    ha = FalosnyHa()
    ha.oblasti["vzor_obyvacka"]["aliases"] = ["obývák"]
    assert beh(ha, False)[0] == 1 and ha.zmeny == []
    assert beh(ha, True)[0] == 0
    assert ha.oblasti["vzor_obyvacka"]["aliases"] == ["obývák", "obývačke", "obývačky"]
    assert ha.asistenti["preferred_pipeline"] == "p1"
    ha.zmeny.clear()
    assert beh(ha, True)[0] == 0 and beh(ha, False)[0] == 0 and ha.zmeny == []


def test_nove_meno_dostane_ta_ista_asistentka(tmp_path, monkeypatch):
    monkeypatch.setattr(h, "ASISTENTKA", tmp_path / "asistentka.json")
    ha, iris = FalosnyHa(), dataclasses.replace(PROFIL, asistentka=dataclasses.replace(PROFIL.asistentka, meno="Iris"))
    assert beh(ha, True)[0] == 0
    pred = copy.deepcopy(ha.asistenti["pipelines"][1])
    kod, z = beh(ha, False, iris)
    assert kod == 1 and "má byť Iris" in z["asistent"]["co"] and ha.asistenti["pipelines"][1] == pred
    assert beh(ha, True, iris)[0] == 0
    assert ha.asistenti["pipelines"][1:] == [{**pred, "name": "Iris"}] and ha.asistenti["preferred_pipeline"] == "p1"
    ha.zmeny.clear()
    assert beh(ha, True, iris)[0] == 0 and ha.zmeny == []
    assert beh(ha, True)[0] == 0 and ha.asistenti["pipelines"][1:] == [pred]          # aj späť na doterajšie


def test_miestny_prepis_a_hlas_len_so_zapnutym_modulom():
    ha = FalosnyHa()
    assert beh(ha, True)[0] == 0
    assert ha.doplnky["core_whisper"]["options"] == {"language": "sk", "model": "auto", "stt_library": "sherpa", "beam_size": 0}
    kardea = ha.asistenti["pipelines"][1]
    assert (kardea["stt_engine"], kardea["stt_language"]) == ("stt.faster_whisper", "sk")
    assert (kardea["tts_engine"], kardea["tts_language"]) == ("tts.piper", "sk_SK")
    bez = FalosnyHa()
    profil = PROFIL.__class__(**{**PROFIL.__dict__, "moduly": {**PROFIL.moduly, "hlas": False}})
    kod, z = beh(bez, True, profil)
    assert kod == 0 and bez.doplnky == {} and set(z) == {"izby", "asistent", "skuska"}
    # Modul sa zapne neskôr: asistentke sa doplní len to, čo jej chýba.
    assert beh(bez, True)[0] == 0 and bez.asistenti["pipelines"][1]["tts_engine"] == "tts.piper"


def test_cudzie_integracie_nenahradia_nas_prepis_a_hlas(monkeypatch):
    async def hned(_):
        return None
    monkeypatch.setattr(h.asyncio, "sleep", hned)
    ha = FalosnyHa()
    ha.vlastne = [("wyoming", "loaded")] * 2                          # domácnosť už má dve vlastné
    assert beh(ha, True)[0] == 0 and ha.potvrdene == {"core_whisper", "core_piper"}

    class BezHlasu(FalosnyHa):
        async def zavolaj(self, typ, cas=30, **polia):
            return {"providers": []} if typ == "tts/engine/list" else await super().zavolaj(typ, cas, **polia)
    kod, z = beh(BezHlasu(), True)
    assert kod == 1 and not z["wyoming"]["ok"] and not z["asistent"]["ok"]


def test_lepsi_hlas_ktory_si_domacnost_vybrala_ostane():
    ha = FalosnyHa()
    beh(ha, True)
    ha.asistenti["pipelines"][1]["tts_engine"] = "tts.cudzi"
    ha.zmeny.clear()
    assert beh(ha, True)[0] == 0 and ha.zmeny == []


def test_hlas_domu_dostane_asistentka_so_suhlasom_a_nikdy_neostane_nema():
    ha = FalosnyHa()
    beh(ha, True)

    def prepni(prirodzeny, menit=True):
        ha.zmeny.clear()
        return asyncio.run(h.hlas_odpovedi(ha, menit, prirodzeny))

    def hlas():
        return tuple(ha.asistenti["pipelines"][1][k] for k in ("tts_engine", "tts_language", "tts_voice"))
    miestny, domu = ("tts.piper", "sk_SK", None), (h.HLAS_DOMU, "sk-SK", None)
    assert prepni(True) == "tts.piper" and hlas() == miestny                  # integrácia ho ešte nemá
    ha.hlas_domu = True
    assert prepni(True, menit=False) == "tts.piper" and ha.zmeny == []
    assert prepni(True) == h.HLAS_DOMU and hlas() == domu and prepni(True) == h.HLAS_DOMU and ha.zmeny == []
    assert beh(ha, True)[0] == 0 and hlas() == domu                            # krok 08-hlas ho nechá
    ha.hlas_domu = False                                                       # po aktualizácii sa integrácia nenačítala
    kod, z = beh(ha, False)
    assert kod == 1 and not z["asistent"]["ok"]
    assert beh(ha, True)[0] == 0 and hlas() == miestny
    ha.hlas_domu = True
    prepni(True)
    assert prepni(False) == "tts.piper" and hlas() == miestny                  # odvolaný súhlas
    ha.asistenti["pipelines"][1]["tts_engine"] = "tts.cudzi"
    assert prepni(True) == prepni(False) == "tts.cudzi" and ha.zmeny == []     # hlas, ktorý si vybrala domácnosť


def test_oblast_z_profilu_v_home_assistante_chyba():
    ha = FalosnyHa()
    del ha.oblasti["vzor_kuchyna"]
    kod, z = beh(ha, True)
    assert kod == 1 and "Kuchyňa" in z["izby"]["co"] and "navrh-profilu --uprav" in z["izby"]["rada"]


def test_nedostupny_home_assistant():
    class Mrtvy(FalosnyHa):
        async def __aenter__(self):
            raise ConnectionRefusedError
    kod, z = beh(Mrtvy(), False)
    assert kod == 3 and "neodpovedá" in z["spojenie"]["co"]


class Mozog(Stroj):
    def __init__(self, vystup):
        self.meno, self.vystup, self.subory = "mozog", vystup, {}
        self.volania, self.vystupy = [], {}

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(list(prikaz))
        if prikaz[0] == "systemctl":                          # časovač beží, keď krok preniesol jeho jednotky
            stav = {"is-active": "active", "is-enabled": "enabled"}.get(prikaz[1], "")
            return Vystup(0, stav if f"/etc/systemd/system/{prikaz[-1]}" in self.subory else "", "")
        return Vystup(0, self.vystupy.get(prikaz[0], self.vystup), "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(cesta)
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.subory[cesta] = obsah


STRAZCA = k08.REPO / "jadro" / "homeassistant" / "custom_components" / "redimo_domov"


def test_krok_prenesie_programy_a_neuspech_je_chyba(tmp_path):
    def kontext(vystup):
        return K.Kontext({"mozog": Mozog(vystup)}, {}, None, lambda m: None)
    dobre = json.dumps([{"id": "izby", "ok": True, "co": "Rozumie.", "rada": ""}])
    k = kontext(dobre)
    k08.KROK.sprav(k)
    s = k.stroje["mozog"]
    assert set(s.subory) == {f"/opt/kardea/bin/{m}" for m in k08.PROGRAMY} | {f"/opt/kardea/data/{k08.ZADANIE}"} | {
        f"/etc/systemd/system/{m}" for m in k08.JEDNOTKY} | {f"/opt/kardea/bin/{m}" for m in k08.SPOLOCNE} | {
        f"{k08.INTEGRACIA}/{c.relative_to(STRAZCA).as_posix()}" for c in k08.subory_strazcu(STRAZCA)}
    for cesta, obsah in s.subory.items():
        (tmp_path / cesta[1:]).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / cesta[1:]).write_bytes(obsah)
    assert nenacitane(tmp_path / "opt/kardea/bin") == ""                    # programy majú na stroji všetko, čo potrebujú
    assert [v for v in s.volania if v[1:] == ["nastav"]] == [[p, "nastav"] for p in (k08.POISTKY, k08.PROGRAM, k08.SIET, k08.ROZHOVOR)]
    assert [z.ok for z in K.over_krok(k08.KROK, k)] == [True] * 5
    s.vystupy[k08.ROZHOVOR] = json.dumps([{"id": "brana", "ok": False, "co": "Rozhovor nejde.", "rada": "Zopakujte."}])
    assert [z.ok for z in K.over_krok(k08.KROK, k)] == [True, True, False, True, True]
    with pytest.raises(ChybaPrikazu, match="Rozhovor nejde. Zopakujte."):
        k08.KROK.sprav(k)
    with pytest.raises(ChybaPrikazu, match="Nerozumie. Zopakujte."):
        k08.KROK.sprav(kontext(json.dumps([{"id": "izby", "ok": False, "co": "Nerozumie.", "rada": "Zopakujte."}])))
    assert [z.ok for z in K.over_krok(k08.KROK, kontext(""))] == [False] * 5       # poistky, povely, rozhovor, časovač, strážca
