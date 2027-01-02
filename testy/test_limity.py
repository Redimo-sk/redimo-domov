"""Limity služieb domácnosti: čo sa meria a odkiaľ, čo je nemerané, náhrada pri vyčerpaní, návrat po obnove a súhlas.
Živé služby sa nevolajú, všetky hodnoty sú vymyslené."""
import asyncio
import importlib.machinery
import importlib.util
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace as N

import pytest

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "litellm"))
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
sys.path.insert(0, str(KOREN))
import kardea_brana_config as config  # noqa: E402
import kardea_brana_strop as b  # noqa: E402
import kardea_limity as kl  # noqa: E402
from rd.kroky import k05_ucty as k05  # noqa: E402
from rd.stroj import len_cita  # noqa: E402

T = 1_800_000_000
# Vymyslené tajomstvá, zložené až za behu.
TOKEN = "".join(("s", "k", "-")) + "q7Z" * 9
EMAIL = "osoba" + chr(64) + "priklad.invalid"
OKNO = {"nazov": "tokeny", "cerpane": 10, "obnova": None}


class Chyba(Exception):
    def __init__(self, kod, text=""):
        super().__init__(text)
        self.status_code = kod


def subor(tmp_path, sluzby):
    cesta = tmp_path / "limity.json"
    cesta.write_text(json.dumps({"sluzby": sluzby}), encoding="utf-8")
    return cesta


def vycerpaj(cesta, *sluzby, teraz=T):
    for s in sluzby:
        kl.odmietnutie(s, teraz=teraz, cesta=cesta)


# --- stav jednej služby -----------------------------------------------------------------------------------------------

def test_nula_percent_bez_casu_obnovy_je_volne_a_obnova_nemerana(tmp_path):
    udaje = kl.nacitaj(subor(tmp_path, {"openai": {"okna": [{"nazov": "tokeny", "cerpane": 0}], "merane": T}}))
    s = kl.stav("openai", udaje, T + 10)
    assert s["stav"] == kl.VOLNE and s["zdroj"] == kl.POSKYTOVATEL and s["kedy"] == T
    assert s["okna"] == [{"nazov": "tokeny", "cerpane": 0, "obnova": kl.NEMERANE}]


def test_chybajuce_percento_je_nemerane_nikdy_nula(tmp_path):
    udaje = kl.nacitaj(subor(tmp_path, {"openai": {"okna": [{"nazov": "požiadavky", "obnova": T + 60}], "merane": T}}))
    s = kl.stav("openai", udaje, T + 10)
    assert s["stav"] == kl.NEVIEME and s["okna"][0]["cerpane"] == kl.NEMERANE
    nic = kl.stav("gemini", udaje, T)
    assert (nic["stav"], nic["okna"], nic["kedy"], nic["zdroj"]) == (kl.NEVIEME, kl.NEMERANE, kl.NEMERANE, kl.NEMERANE)
    hlavicky = {"x-ratelimit-limit-requests": "100", "x-ratelimit-reset-requests": "1s"}      # bez zvyšku
    assert kl.z_hlaviciek("openai", hlavicky, T) == [{"nazov": "požiadavky", "cerpane": None, "obnova": T + 1}]


def test_jedna_chybna_sluzba_zastavi_najviac_seba(tmp_path):
    cesta = subor(tmp_path, {"mistral": {"okna": "zle"}, "openai": {"okna": [OKNO], "merane": T},
                             "anthropic": {"okna": [{"nazov": 5}]}, "Zle-Meno": {"okna": [OKNO], "merane": T}})
    udaje = kl.nacitaj(cesta)
    assert set(udaje) == {"openai"}
    assert kl.stav("mistral", udaje, T)["stav"] == kl.NEVIEME and kl.stav("openai", udaje, T)["stav"] == kl.VOLNE
    assert kl.vyber("rozhovor", ["mistral", "openai"], udaje, teraz=T) == "mistral"       # nevieme nie je vyčerpané
    (tmp_path / "zly.json").write_text("{nie je json", encoding="utf-8")
    assert kl.nacitaj(tmp_path / "zly.json") == {}


def test_cudzie_pole_s_tokenom_sa_zahodi(tmp_path):
    cesta = subor(tmp_path, {"openai": {"okna": [{**OKNO, "token": TOKEN}], "merane": T, "kluc": TOKEN, "ucet": EMAIL,
                                        "text": "Kedy má Jana narodeniny?"}})
    udaje = kl.nacitaj(cesta)
    sluzby = {"openai": {"nazov": "OpenAI", "na_co": ["rozhovor"]}}
    vypis = json.dumps([udaje, kl.prehlad(sluzby, udaje, T), kl.odpoved(sluzby, udaje, T)], ensure_ascii=False)
    assert TOKEN not in vypis and EMAIL not in vypis and "Jana" not in vypis
    kl.odmietnutie("openai", {"retry-after": "30", "authorization": "Bearer " + TOKEN}, teraz=T, cesta=cesta)
    text = cesta.read_text(encoding="utf-8")
    assert TOKEN not in text and EMAIL not in text and "Jana" not in text


def test_zastarany_stav_je_nevieme_a_sluzbu_nezastavi(tmp_path):
    udaje = kl.nacitaj(subor(tmp_path, {"openai": {"okna": [{"nazov": "tokeny", "cerpane": 100}], "merane": T}}))
    assert kl.stav("openai", udaje, T + 60)["stav"] == kl.VYCERPANE
    assert kl.stav("openai", udaje, T + kl.ZASTARANE + 1)["stav"] == kl.NEVIEME
    assert kl.vyber("rozhovor", ["openai"], udaje, teraz=T + kl.ZASTARANE + 1) == "openai"


def test_hlavicky_poskytovatelov(tmp_path):
    openai = {"llm_provider-x-ratelimit-limit-requests": "100", "llm_provider-x-ratelimit-remaining-requests": "15",
              "llm_provider-x-ratelimit-reset-requests": "6m0s", "llm_provider-x-request-id": TOKEN}
    assert kl.z_hlaviciek("openai", openai, T) == [{"nazov": "požiadavky", "cerpane": 85, "obnova": T + 360}]
    zaciatok, koniec = "anthropic-ratelimit-tokens", "2027-01-15T12:00:00Z"
    anthropic = {zaciatok + "-limit": "1000", zaciatok + "-remaining": "1000", zaciatok + "-reset": koniec}
    okno, = kl.z_hlaviciek("anthropic", anthropic, T)
    assert okno["cerpane"] == 0 and okno["obnova"] > 0
    assert kl.z_hlaviciek("gemini", openai, T) == [] and kl.z_hlaviciek("mistral", openai, T) == []      # nemerané
    cesta = tmp_path / "limity.json"
    kl.zmeraj("openai", openai, teraz=T, cesta=cesta)
    assert kl.stav("openai", kl.nacitaj(cesta), T)["stav"] == kl.DOCHADZA and TOKEN not in cesta.read_text(encoding="utf-8")


# --- výber a náhrada --------------------------------------------------------------------------------------------------

def test_kazda_sluzba_vycerpana_ma_nahradu(tmp_path):
    poradie = ["mistral", "gemini", "openai"]
    for i, s in enumerate(poradie):
        cesta = tmp_path / f"{s}.json"
        vycerpaj(cesta, s)
        udaje = kl.nacitaj(cesta)
        assert kl.stav(s, udaje, T + 1)["zdroj"] == kl.ODMIETNUTIE
        assert kl.vyber("rozhovor", poradie, udaje, teraz=T + 1) == poradie[1 if i == 0 else 0]
        assert kl.vyber("hlas", [s], udaje, teraz=T + 1) == kl.MIESTNA


def test_vsetky_vycerpane_odpovie_dom_sam(tmp_path):
    cesta = tmp_path / "limity.json"
    vycerpaj(cesta, "mistral", "gemini")
    udaje = kl.nacitaj(cesta)
    for praca in ("rozhovor", "prepis", "hlas", "pamat", "agent"):
        assert kl.vyber(praca, ["mistral", "gemini"], udaje, teraz=T + 1) == kl.MIESTNA


def test_navrat_po_obnove_bez_kmitania(tmp_path):
    cesta = tmp_path / "limity.json"
    vycerpaj(cesta, "mistral")
    vycerpaj(cesta, "mistral", teraz=T + 2)                          # to isté odmietnutie hlásené druhý raz
    assert kl.vyber("rozhovor", ["mistral", "gemini"], kl.nacitaj(cesta), teraz=T + 30) == "gemini"
    assert kl.vyber("rozhovor", ["mistral", "gemini"], kl.nacitaj(cesta), teraz=T + kl.PAUZA + 1) == "mistral"
    vycerpaj(cesta, "mistral", teraz=T + kl.PAUZA + 1)              # znova odmietol: prestávka je dvojnásobná
    assert kl.vyber("rozhovor", ["mistral", "gemini"], kl.nacitaj(cesta), teraz=T + 2 * kl.PAUZA + 2) == "gemini"
    assert kl.vyber("rozhovor", ["mistral", "gemini"], kl.nacitaj(cesta), teraz=T + 3 * kl.PAUZA + 2) == "mistral"
    kl.zmeraj("mistral", teraz=T + 4 * kl.PAUZA, cesta=cesta)       # odpovedal, počítadlo sa zabudne
    vycerpaj(cesta, "mistral", teraz=T + 5 * kl.PAUZA)
    assert kl.nacitaj(cesta)["mistral"]["odmietnute_do"] == T + 6 * kl.PAUZA
    kl.odmietnutie("openai", {"retry-after": "600"}, teraz=T, cesta=cesta)
    s = kl.stav("openai", kl.nacitaj(cesta), T + 1)
    assert s["okna"][0]["obnova"] == T + 600 and kl.stav("openai", kl.nacitaj(cesta), T + 601)["stav"] != kl.VYCERPANE


def test_bez_suhlasu_sa_na_ineho_poskytovatela_neprejde(tmp_path):
    cesta = tmp_path / "limity.json"
    vycerpaj(cesta, "mistral")
    udaje = kl.nacitaj(cesta)
    assert kl.vyber("prepis", ["mistral", "gemini"], udaje, teraz=T + 1) == kl.MIESTNA        # súhlas prepis_uctom
    assert kl.vyber("pamat", ["mistral", "gemini"], udaje, teraz=T + 1) == kl.MIESTNA
    assert kl.vyber("rozhovor", ["mistral", "gemini", "openai"], udaje, smie=lambda s: s != "gemini", teraz=T + 1) == "openai"
    assert kl.vyber("rozhovor", ["mistral", "gemini"], udaje, viazany="mistral", teraz=T + 1) == kl.MIESTNA


def test_nudzove_a_miestne_povely_limity_necitaju(monkeypatch):
    def nesmie(*_):
        raise AssertionError("limity sa čítať nemali")
    monkeypatch.setattr(kl, "nacitaj", nesmie)
    assert kl.vyber("nudza", ["mistral"]) == kl.MIESTNA and kl.vyber("povel", ["mistral"]) == kl.MIESTNA


def test_cista_instalacia_bez_uctov(tmp_path):
    assert kl.pripojene({}, etc=tmp_path) == {}
    assert kl.prehlad({}, {}, T) == [] and kl.nacitaj(tmp_path / "nie je.json") == {}
    assert "nemá pripojenú žiadnu službu" in kl.odpoved({}, {}, T)
    assert kl.main(["zmaz"]) == 2


def test_pripojene_sluzby_podla_nastavenia(tmp_path):
    (tmp_path / "elevenlabs_key").write_text("", encoding="utf-8")
    sluzby = kl.pripojene(config.zostav({"MISTRAL_API_KEY", "GEMINI_API_KEY"}), tmp_path)
    assert list(sluzby) == ["mistral", "gemini", "elevenlabs"]
    assert sluzby["mistral"]["na_co"] == ["rozhovor", "prepis", "pamat"]
    assert sluzby["gemini"]["na_co"] == ["rozhovor", "hlas"] and sluzby["elevenlabs"]["na_co"] == []
    anthropic = kl.pripojene(config.zostav({"ANTHROPIC_API_KEY"}), tmp_path / "nie")
    assert anthropic == {"anthropic": {"nazov": "Anthropic", "na_co": ["rozhovor"]}}


# --- čo kto vidí a čo sa povie ----------------------------------------------------------------------------------------

def sluzby_domu(tmp_path):
    return kl.pripojene(config.zostav({"MISTRAL_API_KEY", "GEMINI_API_KEY"}), etc=tmp_path)


def test_sprava_raz_pri_vycerpani_a_raz_bez_nahrady(tmp_path):
    sluzby, cesta, pamat = sluzby_domu(tmp_path), tmp_path / "limity.json", {}
    assert kl.oznamy(pamat, sluzby, {}, T) == []
    vycerpaj(cesta, "mistral")
    vety = kl.oznamy(pamat, sluzby, kl.nacitaj(cesta), T + 1)
    assert len(vety) == 3 and "Mistral dosiahla limit" in vety[0] and "rozhovor: Google" in vety[0]
    assert "miestny prepis reči" in vety[1] and "pamäť" in vety[2]
    assert kl.oznamy(pamat, sluzby, kl.nacitaj(cesta), T + 2) == []                           # nie opakovane
    assert kl.oznamy(pamat, sluzby, kl.nacitaj(cesta), T + kl.PAUZA + 1) == [] and pamat == {"vycerpane": [], "bez_nahrady": []}
    vycerpaj(cesta, "mistral", "gemini", teraz=T + kl.PAUZA + 10)
    vety = kl.oznamy(pamat, sluzby, kl.nacitaj(cesta), T + kl.PAUZA + 11)
    assert any("Pre rozhovor nie je" in v and "miestne povely" in v for v in vety)


def test_kto_co_vidi(tmp_path, monkeypatch):
    monkeypatch.setattr(kl, "strop_domu", lambda teraz: None)
    sluzby, cesta = sluzby_domu(tmp_path), tmp_path / "limity.json"
    vycerpaj(cesta, "mistral")
    udaje = kl.nacitaj(cesta)
    spravca = kl.pre_cloveka(True, "vlastnik", sluzby, udaje, T + 1)
    assert [s["stav"] for s in spravca["sluzby"]] == [kl.VYCERPANE, kl.NEVIEME]
    assert set(spravca["sluzby"][0]) == {"id", "nazov", "na_co", "stav", "okna", "kedy", "zdroj"}
    dospely = kl.pre_cloveka(False, "dospely", sluzby, udaje, T + 1)
    assert dospely["vety"][0] == "Rozhovor cez Mistral teraz nejde. Náhrada: Google."
    assert "%" not in json.dumps(dospely, ensure_ascii=False)
    assert kl.pre_cloveka(False, "dieta", sluzby, udaje, T + 1) is None
    assert kl.pre_cloveka(False, "host", sluzby, udaje, T + 1) is None
    assert kl.pre_cloveka(False, "dospely", sluzby, {}, T + 1) is None                      # všetko ide, nie je čo povedať


def test_pevna_odpoved_spravcovi_bez_modelu(tmp_path, monkeypatch):
    monkeypatch.setattr(kl, "strop_domu", lambda teraz: kl.stav_stropu(5.0, 10.0, teraz))
    assert kl.je_otazka("Ako sme na tom s limitmi?") and not kl.je_otazka("Zapni svetlo v kuchyni.")
    text = kl.odpoved(sluzby_domu(tmp_path), kl.nacitaj(subor(tmp_path, {"mistral": {"okna": [OKNO], "merane": T}})), T + 5)
    assert text.startswith("Mistral (rozhovor, prepis reči, pamäť): voľné, tokeny 10 %")
    assert "Google (rozhovor, prirodzený hlas): nevieme, okná nemerané." in text
    assert "Mesačná suma na AI" in text and "vlastný odhad" in text


def test_mesacna_suma_ostava_nad_vsetkym():
    assert kl.stav_stropu(5, 10, T)["stav"] == kl.VOLNE and kl.stav_stropu(10, 10, T)["stav"] == kl.VYCERPANE
    assert kl.stav_stropu(1, 0, T) is None and kl.stav_stropu(9, 10, T)["okna"][0]["cerpane"] == 90


# --- brána modelov ----------------------------------------------------------------------------------------------------

@pytest.fixture
def brana(tmp_path, monkeypatch):
    monkeypatch.setattr(b, "SUBOR", tmp_path / "naklady.json")
    monkeypatch.setattr(b, "STROP", tmp_path / "strop_ai.json")
    monkeypatch.setattr(b, "NASTAVENIE", tmp_path / "config.yaml")
    monkeypatch.setattr(b, "time", N(time=lambda: T, strftime=lambda tvar: time.strftime(tvar, time.localtime(T))))
    b.NASTAVENIE.write_text(json.dumps(config.zostav({"MISTRAL_API_KEY", "GEMINI_API_KEY"})), encoding="utf-8")
    s = b.Strop()
    s.zaloz()
    return s


def pred(s, model="kardea-auto", **navyse):
    data = {"model": model, "messages": [{"role": "user", "content": "Ahoj."}], "litellm_call_id": "1", **navyse}
    return asyncio.run(s.async_pre_call_hook(None, None, data, "acompletion"))


def odmietnute(s, model, **navyse) -> str:
    with pytest.raises(b.HTTPException) as chyba:
        pred(s, model, **navyse)
    assert chyba.value.status_code == 429
    return chyba.value.detail


def test_brana_zapise_odmietnutie_a_preskoci_vycerpany_ucet(brana, tmp_path):
    udaje = {"model": "vzor", "response_cost": 0, "litellm_call_id": "1", "exception": Chyba(429),
             "litellm_params": {"metadata": {"model_group": "kardea-auto"}}}
    asyncio.run(brana.async_log_failure_event(udaje, None, None, None))
    assert kl.stav("mistral", kl.nacitaj(tmp_path / "limity.json"), T + 1)["stav"] == kl.VYCERPANE
    brana.vynechane.clear()                                           # aj bez vlastnej prestávky brány platí limit
    assert pred(brana)["model"] == "kardea-auto-zaloha1"
    vycerpaj(tmp_path / "limity.json", "gemini")
    assert pred(brana)["mock_response"] == config.NEODPOVEDA          # všetky vyčerpané: pevná veta, nič sa neplatí


def test_brana_po_obnove_vrati_prvy_ucet(brana, tmp_path, monkeypatch):
    vycerpaj(tmp_path / "limity.json", "mistral")
    assert pred(brana)["model"] == "kardea-auto-zaloha1"
    monkeypatch.setattr(b, "time", N(time=lambda: T + kl.PAUZA + 1, strftime=b.time.strftime))
    assert pred(brana)["model"] == "kardea-auto"


def test_brana_prepis_hlas_a_pamat_neprejdu_k_inemu_poskytovatelovi(brana, tmp_path):
    assert pred(brana, "kardea-stt", file=b"\0" * 64)["model"] == "kardea-stt"
    vycerpaj(tmp_path / "limity.json", "mistral", "gemini")
    assert odmietnute(brana, "kardea-stt", file=b"\0" * 64) == b.LIMIT                    # Google ostáva nepoužitý
    assert odmietnute(brana, "kardea-embed", input=["Ahoj."]) == b.LIMIT
    assert odmietnute(brana, "gemini-3.8-flash-lite-tts", input="Dobrý deň.") == b.LIMIT
    assert pred(brana, "kardea-stt", file=b"\0" * 64, metadata={b.ZNACKA: "skuska"})["model"] == "kardea-stt"


def test_brana_meria_z_hlaviciek_odpovede_bez_tokenu(tmp_path, monkeypatch, brana):
    b.NASTAVENIE.write_text(json.dumps(config.zostav({"OPENAI_API_KEY"})), encoding="utf-8")
    s = b.Strop()
    hlavicky = {"llm_provider-x-ratelimit-limit-tokens": "1000", "llm_provider-x-ratelimit-remaining-tokens": "50",
                "llm_provider-x-ratelimit-reset-tokens": "1m30s", "llm_provider-openai-organization": EMAIL,
                "llm_provider-x-request-id": TOKEN}
    udaje = {"model": "vzor", "response_cost": 0.001, "litellm_call_id": "2", "messages": [{"content": "Ahoj."}],
             "litellm_params": {"metadata": {"model_group": "kardea-auto"}}}
    asyncio.run(s.async_log_success_event(udaje, N(_hidden_params={"additional_headers": hlavicky}), None, None))
    text = (tmp_path / "limity.json").read_text(encoding="utf-8")
    assert TOKEN not in text and EMAIL not in text and "Ahoj" not in text
    assert kl.stav("openai", kl.nacitaj(tmp_path / "limity.json"), T)["stav"] == kl.DOCHADZA


def test_navrat_na_starsiu_verziu_bez_modulu_limitov(brana, monkeypatch):
    monkeypatch.setattr(b, "kardea_limity", None)
    udaje = {"model": "vzor", "response_cost": 0, "litellm_call_id": "1", "exception": Chyba(429),
             "litellm_params": {"metadata": {"model_group": "kardea-stt"}}}
    asyncio.run(brana.async_log_failure_event(udaje, None, None, None))
    assert pred(brana, "kardea-stt", file=b"\0" * 64)["model"] == "kardea-stt"
    assert pred(brana)["model"] == "kardea-auto"


# --- inštalácia, príkaz a agent ---------------------------------------------------------------------------------------

def test_instalacia_prenesie_modul_k_brane_a_prikaz_len_cita():
    from rd import navrhy
    from rd.kroky import k08_hlas, k15_aplikacia
    assert "kardea_limity.py" in k05.DOPLNKY and "kardea_limity.py" in k05.Z_PROGRAMOV
    assert "kardea_limity.py" in k08_hlas.PROGRAMY and "kardea_limity.py" in navrhy.subory_programu()
    assert "jadro/kardea/bin/kardea_limity.py" in k15_aplikacia.PROGRAMY
    assert (KOREN / "jadro" / "kardea" / "bin" / "kardea_limity.py").is_file()
    assert len_cita(["/opt/kardea/bin/kardea_limity.py", "prehlad"])
    assert not len_cita(["/opt/kardea/bin/kardea_limity.py", "zapis"])


def test_spustac_agenta_pri_vycerpanom_limite(tmp_path, monkeypatch):
    zdroj = importlib.machinery.SourceFileLoader("domov_agent_limity", str(KOREN / "instalacia" / "agenti" / "domov-agent"))
    agent = importlib.util.module_from_spec(importlib.util.spec_from_loader("domov_agent_limity", zdroj))
    zdroj.exec_module(agent)
    monkeypatch.setattr(agent, "PODKLADY", tmp_path)
    monkeypatch.setattr(agent, "VYDANIE", KOREN)
    assert agent.limit_agenta("codex", "Codex") == ""                                       # bez podkladov sa spustí
    teraz = int(time.time())
    (tmp_path / "limity.json").write_text(json.dumps({"sluzby": [], "stav": {
        "agent_codex": {"odmietnute": teraz, "odmietnute_do": teraz + 3600, "odmietnuti": 1, "kluc": TOKEN}}}), encoding="utf-8")
    veta = agent.limit_agenta("codex", "Codex")
    assert veta.startswith("Codex má teraz vyčerpaný limit") and TOKEN not in veta
    assert agent.limit_agenta("claude", "Claude Code") == ""
