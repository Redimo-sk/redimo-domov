"""Rozhovor cez bránu modelov; falošný Home Assistant má tvar odpovedí zo zdrojového kódu 2026.12."""
import asyncio
import dataclasses
import copy
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_brana_config  # noqa: E402
import kardea_domacnost  # noqa: E402
import kardea_ha_povely  # noqa: E402
import kardea_ha_rozhovor as r  # noqa: E402

PROFIL = kardea_domacnost.nacitaj(KOREN / "domacnost-vzor")
MOZOG = PROFIL.adresa("mozog")
TOKEN, KLUC, NOVY_KLUC = "vzor-" + "token", "vzor-" + "brana-1", "vzor-" + "brana-2"
SABLONA = r.SABLONA.read_text(encoding="utf-8")
TEXT = r.zadanie(PROFIL, SABLONA)
VSETKO = {r.MODEL, r.MODEL_PREPIS}
WHISPER = "stt.faster_whisper"


class FalosnyHa:
    """Stav prežije spojenie. Po každej zmene integrácie sa chvíľu načítava, ako skutočný Home Assistant."""

    def __init__(self):
        self.kluc_brany, self.brana_ide, self.zaznamy, self.formulare = KLUC, True, {}, {}
        self.nacitava, self.poradie, self.zmeny, self.reauth, self.ovladanie = 0, 0, [], {}, {}
        self.asistentka = {
            "id": "p1", "name": "Kardea", "language": "sk", "conversation_engine": r.ROZHOVOR, "conversation_language": "sk",
            "stt_engine": WHISPER, "stt_language": "sk", "tts_engine": "tts.piper", "tts_language": "sk_SK", "tts_voice": None,
            "wake_word_entity": None, "wake_word_id": None, "prefer_local_intents": False, "acknowledge_media_id": None}
        self.pipelines = [{**self.asistentka, "id": "p0", "name": "Home Assistant", "language": "en"}, self.asistentka]

    def __call__(self, adresa, tajomstva):
        assert adresa == PROFIL.adresa("ha")
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *chyba):
        return False

    # --- pomocné -------------------------------------------------------------------------------

    def _id(self, druh):
        self.poradie += 1
        return f"{druh}-{self.poradie}"

    def pridaj_zaznam(self, titul=MOZOG, kluc=KLUC, stav="loaded"):
        zid = self._id("zaznam")
        self.zaznamy[zid] = {"title": titul, "state": stav, "url": f"http://{titul}:4000/v1", "kluc": kluc, "polozky": {}}
        return zid

    def pridaj_polozku(self, zid, druh, titul, volby):
        pid = self._id("polozka")
        self.zaznamy[zid]["polozky"][pid] = {"druh": druh, "title": titul, "volby": volby,
                                             "entita": f"{druh}.{titul.lower().replace('-', '_')}_{self.poradie}"}
        return pid

    def polozky(self, druh):
        return [p for z in self.zaznamy.values() for p in z["polozky"].values() if p["druh"] == druh]

    def _dovod(self, url, kluc):
        if not self.brana_ide or MOZOG not in url:
            return "cannot_connect"
        return None if kluc == self.kluc_brany else "invalid_auth"

    def _formular(self, krok, schema, **stav):
        fid = self._id("formular")
        self.formulare[fid] = stav
        return {"type": "form", "flow_id": fid, "step_id": krok, "data_schema": schema, "errors": None,
                "description_placeholders": None, "last_step": None, "preview": None}

    # --- WebSocket -------------------------------------------------------------------------------

    async def zavolaj(self, typ, cas=30, **polia):
        if typ == "config_entries/get":
            assert polia == {"domain": "litellm"}
            return [{"entry_id": i, "domain": "litellm", "title": z["title"], "source": "user", "state": z["state"],
                     "disabled_by": None, "reason": None, "num_subentries": len(z["polozky"])} for i, z in self.zaznamy.items()]
        if typ == "config_entries/subentries/list":
            return [{"subentry_id": i, "subentry_type": p["druh"], "title": p["title"], "unique_id": None}
                    for i, p in self.zaznamy[polia["entry_id"]]["polozky"].items()]
        if typ == "config_entries/flow/progress":
            return [{"flow_id": f, "handler": "litellm", "step_id": "reauth_confirm",
                     "context": {"source": "reauth", "entry_id": z}} for f, z in self.reauth.items()]
        if typ == "config/entity_registry/list":
            return [{"entity_id": "light.vzor", "platform": "mqtt", "config_entry_id": "iny", "config_subentry_id": None},
                    *({"entity_id": p["entita"], "platform": "litellm", "config_entry_id": z, "config_subentry_id": i,
                       "unique_id": i} for z, d in self.zaznamy.items() for i, p in d["polozky"].items())]
        if typ == "get_states":
            return [{"entity_id": p["entita"], "state": "unknown",
                     "attributes": {"supported_features": 1} if p["volby"].get("llm_hass_api") else {"supported_features": 0}}
                    for p in self.polozky("conversation")]
        if typ == "stt/engine/list":
            return {"providers": [{"engine_id": WHISPER, "supported_languages": ["sk"]},
                                  *({"engine_id": p["entita"], "supported_languages": ["sk-SK"]} for p in self.polozky("stt"))]}
        if typ == "assist_pipeline/pipeline/list":
            return {"pipelines": copy.deepcopy(self.pipelines), "preferred_pipeline": "p1"}
        self.zmeny.append(typ)
        if typ == "config_entries/subentries/update":
            self.zaznamy[polia["entry_id"]]["polozky"][polia["subentry_id"]]["title"] = polia["title"]
            self.nacitava = 2
            return None
        if typ == "assist_pipeline/pipeline/update":
            assert polia.pop("pipeline_id") == "p1" and "id" not in polia and polia.get("acknowledge_media_id", "x") is not None
            assert polia["stt_engine"] is None or polia["stt_language"]
            self.asistentka.update(polia)
            return copy.deepcopy(self.asistentka)
        raise AssertionError(typ)

    # --- HTTP ------------------------------------------------------------------------------------

    async def http(self, cesta, data=None, metoda="POST"):
        casti = cesta.split("/")
        if metoda == "DELETE":
            del self.formulare[casti[-1]]
            return {"message": "Flow aborted"}
        if casti[0] == "entry":
            assert casti[2] == "reload"
            self.zmeny.append("reload")
            return self._nacitaj(casti[1])
        if cesta == "flow":
            assert data == {"handler": "litellm"}
            return self._formular("user", [{"name": "url", "required": True, "type": "string"},
                                           {"name": "api_key", "optional": True, "type": "string"}])
        if cesta == "subentries/flow":
            return self._otvor_polozku(*data["handler"], data.get("subentry_id"))
        if casti[0] == "subentries":
            return self._uloz_polozku(casti[-1], data)
        return self._nova_cast(casti[1], data)

    def _nacitaj(self, zid):
        z = self.zaznamy[zid]
        dovod = self._dovod(z["url"], z["kluc"])
        z["state"] = {None: "loaded", "cannot_connect": "setup_retry", "invalid_auth": "setup_error"}[dovod]
        if dovod == "invalid_auth":
            self.reauth = {self._id("reauth"): zid}
        return {"require_restart": False}

    def _nova_cast(self, fid, data):
        if fid in self.reauth:
            if self._dovod(MOZOG, data["api_key"]):
                return {"type": "form", "flow_id": fid, "step_id": "reauth_confirm", "errors": {"base": "invalid_auth"}}
            zid = self.reauth.pop(fid)
            self.zaznamy[zid]["kluc"] = data["api_key"]
            self.zmeny.append("reauth")
            self._nacitaj(zid)
            self.nacitava = 2
            return {"type": "abort", "flow_id": fid, "handler": "litellm", "reason": "reauth_successful"}
        assert set(data) == {"url", "api_key"} and data["url"] == f"http://{MOZOG}:4000"
        if any(z["url"] == data["url"] + "/v1" for z in self.zaznamy.values()):
            del self.formulare[fid]
            return {"type": "abort", "flow_id": fid, "handler": "litellm", "reason": "already_configured"}
        dovod = self._dovod(data["url"], data["api_key"])
        if dovod:
            return {"type": "form", "flow_id": fid, "step_id": "user", "data_schema": [], "errors": {"base": dovod}}
        del self.formulare[fid]
        self.zmeny.append("integrácia")
        zid = self.pridaj_zaznam(kluc=data["api_key"])
        return {"type": "create_entry", "flow_id": fid, "title": MOZOG, "result": {"entry_id": zid, "state": "loaded"}}

    def _otvor_polozku(self, zid, druh, pid):
        z = self.zaznamy[zid]
        self.nacitava, nacitava = max(self.nacitava - 1, 0), self.nacitava
        dovod = "entry_not_loaded" if z["state"] != "loaded" or nacitava else self._dovod(z["url"], z["kluc"])
        if dovod:
            return {"type": "abort", "flow_id": "x", "handler": [zid, druh], "reason": dovod}
        ma = z["polozky"][pid]["volby"] if pid else {}
        schema = [{"name": "model", "required": True, "default": ma.get("model"), "selector": {"select": {}}}]
        if druh == "conversation":
            # Ako skutočný formulár: vypnuté ovládanie ukáže ako zapnuté.
            schema += [{"name": "prompt", "optional": True, "description": {"suggested_value": ma.get("prompt", "You are")}},
                       {"name": "llm_hass_api", "optional": True, "default": ma.get("llm_hass_api", ["assist"])}]
        else:
            schema += [{"name": "custom_prompt_keywords", "required": True, "default": False, "type": "boolean"},
                       {"name": "prompt", "optional": True, "description": {"suggested_value": ""}}]
        return self._formular("init", schema, zaznam=zid, druh=druh, polozka=pid)

    def _uloz_polozku(self, fid, data):
        f = self.formulare.pop(fid)
        self.zmeny.append("uprav " + f["druh"] if f["polozka"] else "pridaj " + f["druh"])
        self.nacitava = 2
        volby = {k: v for k, v in data.items() if k != "llm_hass_api" or v is not None}
        if f["polozka"]:
            self.zaznamy[f["zaznam"]]["polozky"][f["polozka"]].update(title=data["model"], volby=volby)
            return {"type": "abort", "flow_id": fid, "handler": [f["zaznam"], f["druh"]], "reason": "reconfigure_successful"}
        self.pridaj_polozku(f["zaznam"], f["druh"], data["model"], volby)
        return {"type": "create_entry", "flow_id": fid, "handler": [f["zaznam"], f["druh"]], "title": data["model"]}


@pytest.fixture(autouse=True)
def bez_cakania(monkeypatch):
    async def hned(_):
        return None
    monkeypatch.setattr(r.asyncio, "sleep", hned)


def beh(ha, menit, modely=VSETKO, kluc=KLUC, profil=PROFIL, text=TEXT, uctom=True):
    profil = dataclasses.replace(profil, suhlasy={**profil.suhlasy, "prepis_uctom": uctom})
    kod, z = asyncio.run(r.priprav(menit, profil, TOKEN, kluc, set(modely), text, spojenie=ha))
    vypis = json.dumps(z, ensure_ascii=False)
    assert not any(t in vypis for t in (TOKEN, KLUC, NOVY_KLUC))
    assert ha.formulare == {}                                 # žiadny formulár neostane otvorený
    return kod, {x["id"]: x for x in z}


def hotovy(**volby):
    ha = FalosnyHa()
    assert beh(ha, True, **volby)[0] == 0
    ha.zmeny.clear()
    return ha


# --- s účtom ---------------------------------------------------------------------------------------

def test_prida_rozhovor_a_prepis_a_druhy_beh_nic_nezmeni():
    ha = FalosnyHa()
    kod, z = beh(ha, False)
    assert kod == 1 and not z["brana"]["ok"] and ha.zmeny == []
    kod, z = beh(ha, True)
    assert kod == 0, z
    rozhovor, prepis = ha.polozky("conversation")[0], ha.polozky("stt")[0]
    assert rozhovor["title"] == "Kardea"
    assert rozhovor["volby"] == {"model": "kardea-auto", "prompt": TEXT, "llm_hass_api": ["assist"]}
    assert prepis["volby"] == {"model": "kardea-stt", "custom_prompt_keywords": False}
    a = ha.asistentka
    assert a["conversation_engine"] == rozhovor["entita"] and a["prefer_local_intents"] is True
    assert (a["stt_engine"], a["stt_language"]) == (prepis["entita"], "sk-SK")
    assert (a["tts_engine"], a["tts_language"]) == ("tts.piper", "sk_SK")
    ha.zmeny.clear()
    assert beh(ha, True)[0] == 0 and beh(ha, False)[0] == 0 and ha.zmeny == []


def test_ucet_bez_prepisu_necha_miestny_a_strateny_prepis_sa_vrati():
    ha = hotovy(modely={r.MODEL})
    assert ha.asistentka["stt_engine"] == WHISPER and ha.polozky("stt") == []
    ha = hotovy()
    assert beh(ha, False, modely={r.MODEL})[0] == 1
    assert beh(ha, True, modely={r.MODEL})[0] == 0
    assert (ha.asistentka["stt_engine"], ha.asistentka["stt_language"]) == (WHISPER, "sk")
    assert ha.asistentka["conversation_engine"] == ha.polozky("conversation")[0]["entita"]


@pytest.mark.parametrize("uctom", [None, False])
def test_zvuk_povelov_odide_z_domu_len_so_suhlasom(uctom):
    """Bez odpovede ani po „nie“ sa prepis cez účet nezapne. Dom, ktorý ho mal zo staršej verzie, sa vráti k miestnemu."""
    ha = hotovy()
    assert ha.asistentka["stt_engine"] != WHISPER
    assert beh(ha, False, uctom=uctom)[0] == 1
    kod, z = beh(ha, True, uctom=uctom)
    assert kod == 0 and (ha.asistentka["stt_engine"], ha.asistentka["stt_language"]) == (WHISPER, "sk")
    assert ha.asistentka["conversation_engine"] == ha.polozky("conversation")[0]["entita"]        # rozhovor ide ďalej
    assert all(x in json.dumps(z["prepis"], ensure_ascii=False) for x in ("ostáva doma", "suhlas prepis_uctom ano"))
    ha.zmeny.clear()
    assert beh(ha, True, uctom=uctom)[0] == 0 and ha.zmeny == []
    assert beh(ha, True)[0] == 0 and ha.asistentka["stt_engine"] != WHISPER                       # so súhlasom sa zapne


def test_kym_strazca_drzi_miestny_prepis_krok_ho_nevrati(tmp_path, monkeypatch):
    """Pri výpadku internetu dá strážca hlasu asistentke miestny prepis. Kontrola to nesmie brať ako chybu ani to vrátiť skôr."""
    monkeypatch.setattr(r, "NAHRADA", tmp_path / "prepis_miestny")
    ha = hotovy()
    ha.asistentka.update(stt_engine=WHISPER, stt_language="sk")
    assert beh(ha, False)[0] == 1
    r.NAHRADA.touch()
    assert beh(ha, False)[0] == 0 and beh(ha, True)[0] == 0 and ha.asistentka["stt_engine"] == WHISPER
    r.NAHRADA.unlink()
    assert beh(ha, True)[0] == 0 and ha.asistentka["stt_engine"] == ha.polozky("stt")[0]["entita"]


def test_vypnuty_modul_hlas_nepridava_prepis():
    profil = PROFIL.__class__(**{**PROFIL.__dict__, "moduly": {**PROFIL.moduly, "hlas": False}})
    ha = hotovy(profil=profil)
    assert ha.polozky("stt") == [] and ha.asistentka["stt_engine"] == WHISPER


def test_vlastna_volba_cloveka_ostane():
    ha = FalosnyHa()
    ha.asistentka.update(conversation_engine="conversation.iny", stt_engine="stt.iny", stt_language="sk-SK")
    kod, z = beh(ha, True)
    assert kod == 0 and ha.zmeny == [] and ha.zaznamy == {}
    assert "vybrala domácnosť" in z["rozhovor"]["co"] and "vybrala domácnosť" in z["prepis"]["co"]
    ha.asistentka.update(stt_engine=WHISPER, stt_language="sk")
    assert beh(ha, True)[0] == 0
    assert ha.asistentka["conversation_engine"] == "conversation.iny" and ha.polozky("conversation") == []
    assert ha.asistentka["stt_engine"] == ha.polozky("stt")[0]["entita"]


def test_nove_zadanie_sa_zapise_ale_upravene_clovekom_ostane():
    ha = hotovy()
    nove = r.zadanie(PROFIL, SABLONA + "Nový riadok.\n")
    assert beh(ha, False, text=nove)[0] == 1 and ha.zmeny == []
    assert beh(ha, True, text=nove)[0] == 0
    rozhovor = ha.polozky("conversation")[0]
    assert rozhovor["title"] == "Kardea" and rozhovor["volby"]["prompt"] == nove and rozhovor["volby"]["llm_hass_api"] == ["assist"]
    rozhovor["volby"]["prompt"] = nove + "\nHovor ako pirát."
    ha.zmeny.clear()
    kod, z = beh(ha, True)
    assert kod == 0 and ha.zmeny == [] and "upravila domácnosť" in z["rozhovor"]["co"]


def test_nove_meno_premenuje_doterajsi_rozhovor(tmp_path, monkeypatch):
    monkeypatch.setattr(kardea_ha_povely, "ASISTENTKA", tmp_path / "asistentka.json")
    ha = hotovy()
    entita = ha.polozky("conversation")[0]["entita"]
    iris = dataclasses.replace(PROFIL, asistentka=dataclasses.replace(PROFIL.asistentka, meno="Iris"))
    zadanie = r.zadanie(iris, SABLONA)
    assert "\nSi Iris," in zadanie and "Kardea" not in zadanie
    kardea_ha_povely.zapamataj("p1", "Iris")                       # asistentku už premenoval predošlý program
    ha.asistentka["name"] = "Iris"
    assert beh(ha, False, profil=iris, text=zadanie)[0] == 1 and ha.zmeny == []
    assert beh(ha, True, profil=iris, text=zadanie)[0] == 0
    (rozhovor,) = ha.polozky("conversation")
    assert (rozhovor["title"], rozhovor["volby"]["prompt"], rozhovor["entita"]) == ("Iris", zadanie, entita)
    assert ha.asistentka["conversation_engine"] == entita


def test_vypnute_ovladanie_sa_so_zmenou_zadania_nezapne():
    ha = hotovy()
    volby = ha.polozky("conversation")[0]["volby"]
    del volby["llm_hass_api"]
    assert beh(ha, True, text=r.zadanie(PROFIL, SABLONA + "Nový riadok.\n"))[0] == 0
    assert "Nový riadok." in ha.polozky("conversation")[0]["volby"]["prompt"]
    assert not ha.polozky("conversation")[0]["volby"]["llm_hass_api"]


@pytest.mark.parametrize("rozhrania", [["homeassistant"], ["assist", "homeassistant"]])
def test_ine_rozhranie_nez_assist_je_chyba_a_program_ho_nemeni(rozhrania):
    ha = hotovy()
    volby = ha.polozky("conversation")[0]["volby"]
    volby["llm_hass_api"] = list(rozhrania)
    for menit in (False, True):
        kod, z = beh(ha, menit)
        assert kod == 1 and [i for i, x in z.items() if not x["ok"]] == ["rozhranie"]
        assert "zámok" in z["rozhranie"]["co"] and "len Assist" in z["rozhranie"]["rada"]
        assert z["rozhranie"]["caka"] == "clovek"                 # program ho nemení, rozhodnúť môže len človek
    assert ha.zmeny == [] and volby["llm_hass_api"] == rozhrania
    assert beh(ha, True, text=r.zadanie(PROFIL, SABLONA + "Nový riadok.\n"))[0] == 1       # ani pri zmene zadania
    assert ha.polozky("conversation")[0]["volby"]["llm_hass_api"] == rozhrania
    for dobre in (["assist"], []):
        ha.polozky("conversation")[0]["volby"]["llm_hass_api"] = dobre
        ha.nacitava = 0
        assert beh(ha, False, text=r.zadanie(PROFIL, SABLONA + "Nový riadok.\n"))[1]["rozhranie"]["ok"]


def test_rozhranie_rozhovoru_ktory_si_vybrala_domacnost():
    ha = FalosnyHa()
    zid = ha.pridaj_zaznam()
    pid = ha.pridaj_polozku(zid, "conversation", "Rozprávkar", {"model": "m", "llm_hass_api": ["homeassistant"]})
    ha.asistentka["conversation_engine"] = ha.zaznamy[zid]["polozky"][pid]["entita"]
    kod, z = beh(ha, False)
    assert "vybrala domácnosť" in z["rozhovor"]["co"] and not z["rozhranie"]["ok"]
    ha.brana_ide = False                                      # vtedy sa rozhranie nedá prečítať, program to prizná
    assert "nedá overiť" in beh(ha, False, modely={r.MODEL})[1]["rozhranie"]["co"]
    ha.asistentka["conversation_engine"] = "conversation.iny"
    z = beh(ha, False, modely={r.MODEL})[1]["rozhranie"]
    assert z["ok"] and "nedá overiť" in z["co"]


def test_prerusene_nastavenie_sa_dokonci_a_cudzi_rozhovor_ostane():
    ha = FalosnyHa()
    zid = ha.pridaj_zaznam()
    ha.pridaj_polozku(zid, "conversation", "kardea-auto", {"model": "kardea-auto", "prompt": "Vlastný rozprávkar."})
    ha.pridaj_polozku(zid, "conversation", "kardea-auto", {"model": "kardea-auto", "prompt": TEXT, "llm_hass_api": ["assist"]})
    assert beh(ha, False)[0] == 1 and ha.zmeny == []
    assert beh(ha, True)[0] == 0
    assert [p["title"] for p in ha.polozky("conversation")] == ["kardea-auto", "Kardea"]
    assert "integrácia" not in ha.zmeny and "pridaj conversation" not in ha.zmeny


# --- kľúč a spojenie -----------------------------------------------------------------------------

def test_zmeneny_kluc_sa_opravi_bez_druhej_integracie():
    for uz_vypytany in (False, True):
        ha = hotovy()
        ha.kluc_brany = NOVY_KLUC
        zid = next(iter(ha.zaznamy))
        if uz_vypytany:
            ha._nacitaj(zid)
        kod, z = beh(ha, False, kluc=NOVY_KLUC)
        assert kod == 1 and ha.zmeny == [] and "05-ucty" in z["brana"]["rada"]
        assert beh(ha, True, kluc=NOVY_KLUC)[0] == 0
        assert list(ha.zaznamy) == [zid] and ha.zaznamy[zid]["kluc"] == NOVY_KLUC
        assert ha.zmeny == ([] if uz_vypytany else ["reload"]) + ["reauth"]


def test_brana_odmietne_aj_novy_kluc():
    ha = hotovy()
    ha.kluc_brany = "vzor-" + "iny"
    kod, z = beh(ha, True)
    assert kod == 3 and "neprijala kľúč" in z["spojenie"]["co"] and ha.asistentka["conversation_engine"] != r.ROZHOVOR


def test_brana_neodpoveda_a_po_navrate_sa_spojenie_obnovi():
    ha = FalosnyHa()
    ha.brana_ide = False
    kod, z = beh(ha, True)
    assert kod == 1 and "nedostane" in z["brana"]["co"] and ha.zaznamy == {} and ha.asistentka["conversation_engine"] == r.ROZHOVOR
    ha = hotovy()
    ha.brana_ide = False
    ha._nacitaj(next(iter(ha.zaznamy)))
    kod, z = beh(ha, True)
    assert kod == 1 and "nefunguje" in z["brana"]["co"]
    ha.brana_ide = True
    assert beh(ha, True)[0] == 0 and ha.zmeny == ["reload", "reload"]


def test_vypadok_brany_po_zmene_nie_je_uspech():
    class Vypadok(FalosnyHa):
        async def zavolaj(self, typ, cas=30, **polia):
            if typ == "assist_pipeline/pipeline/update":
                self.brana_ide = False
            return await super().zavolaj(typ, cas, **polia)
    kod, z = beh(Vypadok(), True)
    assert kod == 1 and "nedostane" in z["po-zmene"]["co"]


def test_premenovana_integracia_sa_nezdvoji():
    ha = FalosnyHa()
    zid = ha.pridaj_zaznam()
    ha.zaznamy[zid]["title"] = "Moja brána"
    kod, z = beh(ha, True)
    assert kod == 1 and MOZOG in z["brana"]["rada"] and len(ha.zaznamy) == 1 and ha.zmeny == []


def test_nova_adresa_brany_presunie_asistentku_ale_cudziu_branu_necha():
    for stav, presunie in (("setup_retry", True), ("loaded", False)):
        ha = FalosnyHa()
        zid = ha.pridaj_zaznam("192.0.2.99", stav=stav)
        stara = ha.zaznamy[zid]["polozky"][ha.pridaj_polozku(zid, "conversation", "Kardea", {"model": "m"})]["entita"]
        ha.asistentka["conversation_engine"] = stara
        assert beh(ha, True)[0] == 0
        assert (ha.asistentka["conversation_engine"] != stara) is presunie


# --- bez účtu ----------------------------------------------------------------------------------------

def test_bez_uctu_ostane_vsetko_ako_dnes():
    ha = FalosnyHa()
    pred = copy.deepcopy(ha.asistentka)
    for menit in (False, True):
        kod, z = beh(ha, menit, modely=(), kluc="")
        assert kod == 0 and "nemá účet AI" in z["rozhovor"]["co"]
    assert ha.zmeny == [] and ha.zaznamy == {} and ha.asistentka == pred


def test_zaniknuty_ucet_vrati_asistentku_na_miestne_povely_aj_bez_brany():
    ha = hotovy()
    ha.brana_ide = False
    ha._nacitaj(next(iter(ha.zaznamy)))
    assert beh(ha, False, modely=(), kluc="")[0] == 1 and ha.zmeny == []
    assert beh(ha, True, modely=(), kluc="")[0] == 0
    assert ha.asistentka["conversation_engine"] == r.ROZHOVOR
    assert (ha.asistentka["stt_engine"], ha.asistentka["stt_language"]) == (WHISPER, "sk")
    ha.brana_ide = True                                       # účet sa vráti, použije sa pôvodný rozhovor
    assert beh(ha, True)[0] == 0 and len(ha.polozky("conversation")) == 1


def test_chybajuca_asistentka_a_nedostupny_home_assistant():
    ha = FalosnyHa()
    ha.pipelines.pop()
    kod, z = beh(ha, True)
    assert kod == 1 and "chýba" in z["asistentka"]["co"] and ha.zmeny == []

    class Mrtvy(FalosnyHa):
        async def __aenter__(self):
            raise ConnectionRefusedError
    kod, z = beh(Mrtvy(), False)
    assert kod == 3 and "neodpovedá" in z["spojenie"]["co"]


# --- zadanie, podklady a HTTP --------------------------------------------------------------------------

def test_zadanie_z_profilu():
    assert len(SABLONA.splitlines()) <= 25 and r.nemenene(TEXT)
    for cast in ("Si Kardea,", "Vzorová domácnosť", "Jana, Peter, Ema", "Ľuďom vykaj.", "si AI", "priznaj", "netvrď", "Zámky",
                 "garáž", "Alarm", "kamery", "Zdravotnú, právnu ani finančnú"):
        assert cast in TEXT
    zle = PROFIL.asistentka.__class__("Kar{{dea}}\n", "hej", "tykanie")
    text = r.zadanie(PROFIL.__class__(**{**PROFIL.__dict__, "asistentka": zle}), SABLONA)
    assert "Si Kardea," in text and "Kar dea" not in text and "Ľuďom tykaj." in text
    assert "{" not in text.partition("\n")[2] and not any(r.nemenene(t) for t in (None, "", TEXT + "x"))


def test_pevna_odpoved_bez_uctu_nie_je_model():
    assert r.ponuka(kardea_brana_config.zostav(set())) == set()
    assert VSETKO <= r.ponuka(kardea_brana_config.zostav({"MISTRAL_API_KEY"}))
    assert r.MODEL_PREPIS not in r.ponuka(kardea_brana_config.zostav({"ANTHROPIC_API_KEY"}))


def test_podklady_chybajuce_casti_maju_radu(tmp_path, monkeypatch, capsys):
    config = tmp_path / "config.yaml"
    monkeypatch.setattr(r, "ETC", tmp_path)
    monkeypatch.setattr(kardea_brana_config, "CIEL", str(config))
    monkeypatch.setenv("KARDEA_DOMACNOST", str(KOREN / "domacnost-vzor"))

    def rada():
        assert r.main(["over"]) == 3
        return json.loads(capsys.readouterr().out)[0]["rada"]
    assert "04-ha" in rada()
    (tmp_path / "ha_token").write_text("\n", encoding="utf-8")
    assert "04-ha" in rada()
    (tmp_path / "ha_token").write_text(TOKEN + "\n", encoding="utf-8")
    assert "05-ucty" in rada()
    config.write_text(json.dumps(kardea_brana_config.zostav(set())), encoding="utf-8")
    assert r._podklady()[0][2:4] == ("", set())                # bez účtu kľúč brány netreba
    config.write_text(json.dumps(kardea_brana_config.zostav({"MISTRAL_API_KEY"})), encoding="utf-8")
    assert "05-ucty" in rada()
    (tmp_path / "litellm_key").write_text(KLUC + "\n", encoding="utf-8")
    assert r._podklady()[0][1:3] == (TOKEN, KLUC)
    monkeypatch.setattr(r, "SABLONA", tmp_path / "chyba.tpl")
    assert "08-hlas" in rada()
    assert r.main([]) == 2 and r.main(["zmaz"]) == 2


def test_http_volanie_a_chyba_neprezradia_tajomstvo(monkeypatch):
    ziadosti = []

    def urlopen(ziadost, timeout):
        ziadosti.append(ziadost)
        if len(ziadosti) == 3:
            raise urllib.error.HTTPError(ziadost.full_url, 400, "Bad Request", {}, io.BytesIO(f"zle {KLUC} {TOKEN}".encode()))
        return io.BytesIO(b'{"type": "form"}')
    monkeypatch.setattr(r.urllib.request, "urlopen", urlopen)
    ha = r.HaNastavenia("192.0.2.10", {"token": TOKEN, "brana": KLUC})
    assert asyncio.run(ha.http("subentries/flow", {"handler": ["z", "stt"]})) == {"type": "form"}
    asyncio.run(ha.http("flow/f1", metoda="DELETE"))
    prva, druha = ziadosti
    assert prva.full_url == "http://192.0.2.10/api/config/config_entries/subentries/flow" and prva.get_method() == "POST"
    assert json.loads(prva.data) == {"handler": ["z", "stt"]} and prva.get_header("Authorization") == "Bearer " + TOKEN
    assert druha.get_method() == "DELETE" and druha.data is None
    with pytest.raises(r.ChybaHa) as e:
        asyncio.run(ha.http("flow/f1", {"api_key": KLUC}))
    assert "HTTP 400" in str(e.value) and KLUC not in str(e.value) and TOKEN not in str(e.value)
