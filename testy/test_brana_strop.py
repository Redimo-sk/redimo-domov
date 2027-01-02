"""Náklady na AI v bráne modelov: čo sa počíta, čo sa stane na strope a že z rozhovoru neostane ani slovo."""
import asyncio
import io
import json
import sys
import time
import types
from pathlib import Path
from types import SimpleNamespace as N

import pytest

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "litellm"))
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_brana_config as config  # noqa: E402
import kardea_brana_strop as b  # noqa: E402
import kardea_naklady as n  # noqa: E402

TAJNE = "Kedy má Jana narodeniny?"


class Hodiny:
    """Miestny čas brány, ktorý posúva len test."""

    def __init__(self, text):
        self.nastav(text)

    def nastav(self, text):
        self.c = time.strptime(text, "%Y-%m-%d %H:%M")

    def strftime(self, tvar):
        return time.strftime(tvar, self.c)

    def time(self):
        return time.mktime(self.c)


@pytest.fixture
def hodiny(tmp_path, monkeypatch):
    h = Hodiny("2026-01-31 23:50")
    monkeypatch.setattr(b, "time", h)
    monkeypatch.setattr(b, "SUBOR", tmp_path / "naklady.json")
    monkeypatch.setattr(b, "STROP", tmp_path / "strop_ai.json")
    monkeypatch.setattr(b, "NASTAVENIE", tmp_path / "config.yaml")
    b.NASTAVENIE.write_text(json.dumps(config.zostav({"MISTRAL_API_KEY", "GEMINI_API_KEY"})), encoding="utf-8")
    monkeypatch.setattr(n, "NAPOCITANE", b.SUBOR)
    monkeypatch.setattr(n, "STROP", b.STROP)
    return h


def brana():
    """Brána po štarte služby."""
    s = b.Strop()
    s.zaloz()
    return s


def urci(strop):
    b.STROP.write_text(json.dumps({"strop": strop}), encoding="utf-8")


def pred(strop, id_="1", model="kardea-auto", **navyse):
    data = {"model": model, "messages": [{"role": "user", "content": TAJNE}], "litellm_call_id": id_, **navyse}
    return asyncio.run(strop.async_pre_call_hook(None, None, data, "acompletion"))


def po(strop, cena, id_="1", skupina="kardea-auto", chyba=None, **meta):
    """Udaje v tvare, v akom ich háčiku dáva LiteLLM, aj s textom rozhovoru."""
    udaje = {"model": meta.pop("model", "vzor-1"), "response_cost": cena, "litellm_call_id": id_, "messages": [{"role": "user", "content": TAJNE}],
             "litellm_params": {"metadata": {"model_group": skupina, **meta}}, "exception": chyba}
    hacik = strop.async_log_failure_event if chyba else strop.async_log_success_event
    asyncio.run(hacik(udaje, N(choices=[N(message=N(content="V máji."))]), None, None))


def neodpovedal(strop, data, chyba):
    asyncio.run(strop.async_post_call_failure_hook(data, chyba, None))


def zastavena(data, veta=b.MINUTE):
    return data.get("mock_response") == veta


def odmietnuta(strop, model, **navyse):
    """Platené volanie, ktoré nie je rozhovor, dostane chybu a dom použije vlastný prepis a hlas."""
    try:
        pred(strop, model=model, **navyse)
        return ""
    except b.HTTPException as e:
        assert e.status_code == 429
        return e.detail


def test_rata_cenu_podla_dna_a_druhu_prace(hodiny):
    s = b.Strop()
    po(s, 0.01)
    po(s, 0.02, skupina="kardea-auto-zaloha1")                       # odpovedal náhradný poskytovateľ, je to stále rozhovor
    po(s, 0.001, skupina="kardea-stt")
    po(s, 0.0001, skupina="kardea-auto", redimo_domov="skuska")
    po(s, 0.0001, skupina="kardea-auto", requester_metadata={"redimo_domov": "skuska"})
    hodiny.nastav("2026-02-01 00:10")
    po(s, 0.04)
    dni = json.loads(b.SUBOR.read_text(encoding="utf-8"))["dni"]
    assert dni["2026-01-31"]["rozhovor"] == {"pocet": 2, "zlyhalo": 0, "bez_ceny": 0, "cena": 0.03}
    assert dni["2026-01-31"]["prepis"]["cena"] == 0.001 and dni["2026-01-31"]["skuska"]["pocet"] == 2
    assert s.mesiac() == 0.04 and b.Strop().mesiac() == 0.04         # nový mesiac od nuly a reštart brány súčet nestratí


def test_v_subore_nie_je_nic_z_rozhovoru(hodiny):
    s = brana()
    urci(5)
    pred(s)
    po(s, 0.01, "2")
    po(s, None, "2")
    po(s, 0.0, chyba=N(status_code=401, args=(TAJNE,)))
    text = b.SUBOR.read_text(encoding="utf-8")
    assert "Jana" not in text and "máji" not in text and "narodeniny" not in text
    assert set(json.loads(text)) == {"dni", "modely", "zlyhania", "rezervy", "strop", "strata", "vynechane"}
    assert list(json.loads(text)["vynechane"]) == ["Mistral"]


def test_na_strope_rozhovor_nic_neposle_a_novy_mesiac_ho_pusti(hodiny):
    s = brana()
    urci(1)
    po(s, 0.8)
    assert not zastavena(pred(s))
    po(s, 0.2)
    assert zastavena(pred(s)) and pred(s)["metadata"]["redimo_domov"] == "strop"
    urci(2.5)
    assert not zastavena(pred(s))                                    # človek sumu zvýšil, platí hneď
    po(s, 0.1)
    urci(0.5)
    assert zastavena(pred(s))
    hodiny.nastav("2026-02-01 00:00")
    assert not zastavena(pred(s))                                    # drahá odpoveď minulého mesiaca ho nezastaví
    urci(0)
    po(s, 90)
    data = pred(s, "bez")
    assert not zastavena(data) and "max_tokens" not in data          # nula je výslovne bez stropu, len sa počíta


@pytest.mark.parametrize("model", ["kardea-auto", "kardea-auto-zaloha1", "kardea-hlbka", "kardea-hlbka-zaloha1"])
def test_na_strope_neprejde_hlavny_ucet_ani_zaloha(hodiny, model):
    s = brana()
    urci(1)
    assert not zastavena(pred(s, model=model))
    po(s, 1)
    assert zastavena(pred(s, "2", model=model))


@pytest.mark.parametrize("model", ["kardea-stt", "kardea-stt-zaloha1", "kardea-embed", "neznamy", *b.CENA_ZNAKU])
def test_na_strope_neprejde_prepis_hlas_pamat_ani_neznamy_model(hodiny, model):
    s = brana()
    urci(1)
    assert odmietnuta(s, model, input=TAJNE) == ""
    po(s, 1)
    assert odmietnuta(s, model, input=TAJNE) == b.MINUTE


def test_bez_uctu_odpoveda_brana_aj_na_strope(hodiny):
    """Pevná veta brány nič nestojí."""
    b.NASTAVENIE.write_text(json.dumps(config.zostav(set())), encoding="utf-8")
    s = brana()
    urci(1)
    po(s, 5, skupina="kardea-stt")                                    # minulo sa, kým účet ešte bol
    assert "mock_response" not in pred(s) and odmietnuta(s, "kardea-stt")
    po(s, 0)
    assert s.mesiac() == 5 and "rozhovor" not in n.nacitaj()["dni"]["2026-01-31"]


def test_zvysok_sumy_mina_prepis_po_jednom(hodiny):
    """Na miestny prepis prepne strážca, až keď je minutá celá suma. Dovtedy musí hlasová jednotka rozumieť."""
    s = brana()
    urci(1)
    po(s, 0.9995)
    assert zastavena(pred(s, "a")) and odmietnuta(s, "kardea-embed")
    assert odmietnuta(s, "kardea-stt", id_="b") == "" and odmietnuta(s, "kardea-stt", id_="c") == b.MINUTE
    hodiny.nastav("2026-01-31 23:54")                                # odpoveď na „b“ už nepríde, ráta sa ako minutá
    assert odmietnuta(s, "kardea-stt", id_="d") == b.MINUTE
    p = n.prehlad(n.nacitaj()["dni"], "2026-01-31")
    assert n.uroven(p["mesiac"], 1) == 100 and {"co": "bez odpovede", "pocet": 1, "cena": 0.001} in p["druhy"]


@pytest.mark.parametrize("ucet", list(config.HLASY))
def test_prirodzeny_hlas_sa_rata_za_znaky_a_po_strope_ho_brana_odmietne(hodiny, ucet):
    """Dom potom hovorí miestnym hlasom. Bez toho by hlas míňal aj peniaze, ktoré človek nechcel dať."""
    s, telo = brana(), config.HLASY[ucet]["telo"]
    model, vstup = telo["model"], json.loads(json.dumps(telo["input"]).replace("{veta}", TAJNE * 100))
    za_znak = b.CENA_ZNAKU[model]
    b.STROP.write_text('{"strop": 1}', encoding="utf-8")
    data = pred(s, model=model, input=vstup)
    po(s, 0, model=model)                                                        # po odpovedi sa druhý raz neráta
    d = n.nacitaj()["dni"]["2026-01-31"]
    assert d == {"hlas": {"pocet": 1, "zlyhalo": 0, "bez_ceny": 0, "cena": round(len(TAJNE) * 100 * za_znak, 8)}}
    assert data["input"] == vstup and "Jana" not in b.SUBOR.read_text(encoding="utf-8")
    assert "prirodzený hlas" in {x["co"] for x in n.prehlad(n.nacitaj()["dni"], "2026-01-31")["druhy"]}
    po(s, 1)
    with pytest.raises(b.HTTPException) as chyba:
        pred(s, model=model, input=TAJNE)
    assert chyba.value.status_code == 429 and "Jana" not in str(chyba.value.detail)
    urci(0)
    assert pred(s, model=model, input=TAJNE)["input"] == TAJNE


def test_subezne_otazky_tesne_pod_stropom(hodiny):
    s = brana()
    urci(1)
    po(s, 0.4)
    pustene = [i for i in range(40) if not zastavena(pred(s, str(i)))]
    assert len(pustene) == 4                                          # štyridsať naraz, prejde len to, na čo určite je
    for i in pustene:
        po(s, 0.15, str(i))
    assert round(s.mesiac(), 4) == 1 and zastavena(pred(s, "potom"))


def test_jedina_otazka_sa_musi_zmestit_cela(hodiny):
    s = brana()
    urci(1)
    po(s, 0.95)
    assert zastavena(pred(s))


def test_dlha_otazka_si_odlozi_viac_a_odpoved_ma_hranicu(hodiny):
    s = brana()
    urci(10)
    auto, hlbka = config.HORNA_CENA["kardea-auto"], config.HORNA_CENA["kardea-hlbka"]
    assert pred(s, "a")["max_tokens"] == auto[2] and s.rezervy["a"]["suma"] == auto[0]
    assert pred(s, "b", max_tokens=5)["max_tokens"] == 5
    data = pred(s, "c", model="kardea-hlbka", max_completion_tokens=10**6)
    assert data["max_completion_tokens"] == hlbka[2] and "max_tokens" not in data
    pred(s, "d", messages=[{"role": "user", "content": "x" * 250_000}])
    pred(s, "e", messages=[{"role": "user", "content": [{"image_url": "data:image/png;base64," + "x" * 250_000}]}])
    assert (s.rezervy["d"]["suma"], s.rezervy["e"]["suma"]) == (round(3 * auto[0], 8), auto[0])
    for id_, subor in (("f", io.BytesIO(bytes(700_000))), ("g", ("x.wav", bytes(700_000))), ("h", object())):
        pred(s, id_, model="kardea-stt", file=subor)
    assert [s.rezervy[i]["suma"] for i in "fgh"] == [0.003, 0.003, 0.006]


def test_poziadavka_mimo_nasich_modelov_odide_nezmenena(hodiny):
    """Ide bránou naprieč, cudzie pole by poskytovateľ odmietol."""
    s = brana()
    urci(10)
    data = asyncio.run(s.async_pre_call_hook(None, None, {"model": "neznamy", "input": TAJNE}, "pass_through_endpoint"))
    assert data == {"model": "neznamy", "input": TAJNE} and [r["suma"] for r in s.rezervy.values()] == [b.ODHAD[0]]


def test_odlozena_cena_prezije_restart_a_po_hodine_je_minuta(hodiny):
    s = brana()
    urci(1)
    po(s, 0.8)
    data = pred(s, "a")
    novy = b.Strop()                                                  # reštart, kým poskytovateľ odpovedá
    assert zastavena(pred(novy, "b")) and novy.mesiac() == 0.8
    po(novy, 0.05, "ine", redimo_domov_rezerva=data["metadata"]["redimo_domov_rezerva"])      # výsledok sa predsa našiel
    assert novy.mesiac() == 0.85 and not zastavena(pred(novy, "c"))
    hodiny.nastav("2026-02-01 00:51")
    s = b.Strop()
    assert not zastavena(pred(s, "d"))
    assert n.nacitaj()["dni"]["2026-01-31"]["bez odpovede"]["cena"] == 0.15 and s.mesiac() == 0    # patrí mesiacu otázky
    hodiny.nastav("2026-02-01 01:52")
    pred(s, "e")
    assert s.mesiac() == 0.15


def test_odpoved_po_polnoci_patri_mesiacu_otazky(hodiny):
    s = brana()
    urci(1)
    pred(s)
    hodiny.nastav("2026-02-01 00:01")
    po(s, 0.1)
    assert s.mesiac() == 0 and n.nacitaj()["dni"]["2026-01-31"]["rozhovor"]["cena"] == 0.1 and s.rezervy == {}


def test_dve_otazky_s_rovnakym_cislom_maju_dve_odlozene_ceny(hodiny):
    s = brana()
    urci(1)
    prva, druha = pred(s, "a"), pred(s, "a")
    assert len(s.rezervy) == 2 and prva["metadata"] != druha["metadata"]


def test_zaloha_odpoveda_z_toho_co_sa_odlozilo(hodiny):
    """Hlavný účet otázku odmietne a hneď ju dostane náhradný. Medzitým sa na jej miesto nesmie dostať iná."""
    s = brana()
    urci(1)
    po(s, 0.8)
    data = pred(s, "a")
    po(s, 0, "a", chyba=N(status_code=500))
    assert zastavena(pred(s, "b"))
    neodpovedal(s, data, N(status_code=500))                          # neodpovedal nikto a nič to nestálo
    assert not zastavena(pred(s, "c"))
    po(s, 0, "c", chyba=N(status_code=500))
    po(s, 0.02, "c", skupina="kardea-auto-zaloha1")
    assert s.rezervy == {} and round(s.mesiac(), 8) == 0.82


@pytest.mark.parametrize("kod, odpovedala_zaloha", [(408, True), (408, False), (504, False)])
def test_vyprsana_otazka_ostava_odlozena(hodiny, kod, odpovedala_zaloha):
    """Poskytovateľ mohol odpoveď zaúčtovať, hoci na ňu už nikto nečakal."""
    s = brana()
    urci(1)
    data = pred(s, "a")
    po(s, 0, "a", chyba=N(status_code=kod))
    if odpovedala_zaloha:
        po(s, 0.02, "a", skupina="kardea-auto-zaloha1")
    else:
        neodpovedal(s, data, N(status_code=kod))
    assert [r["suma"] for r in s.rezervy.values()] == [0.15]


@pytest.mark.parametrize("skupina, horna", [("kardea-auto", 0.15), ("kardea-stt", 0.001), ("kardea-embed", 0.001)])
def test_model_bez_ceny_sa_so_stropom_rata_hornou(hodiny, skupina, horna):
    s = brana()
    urci(1)
    pred(s, model=skupina)
    po(s, None, skupina=skupina)
    po(s, None, "bez odlozenej", skupina=skupina)
    d = n.nacitaj()
    p = n.prehlad(d["dni"], "2026-01-31", d["modely"])
    assert (p["mesiac"], p["bez_ceny"], p["modely"]) == (2 * horna, 2, ["vzor-1"]) and s.rezervy == {}


# --- keď sa strop alebo náklady nedajú zistiť ---------------------------------------------------------------------

def test_strateny_strop_neznamena_bez_stropu(hodiny):
    s = brana()
    assert not zastavena(pred(s, "0"), b.NEVIEM)                      # nový dom strop nemá a má to zapísané
    urci(1)
    po(s, 1)
    assert zastavena(pred(s))
    b.STROP.unlink()
    for x in (s, b.Strop()):
        assert zastavena(pred(x), b.NEVIEM) and odmietnuta(x, "kardea-stt") == b.NEVIEM
    urci(2)
    assert not zastavena(pred(s, "2"))
    urci(0)
    po(s, 5)
    assert "mock_response" not in pred(s, "3")
    b.STROP.unlink()
    assert "mock_response" not in pred(b.Strop(), "4")                # posledný platný stav bol výslovne bez stropu


@pytest.mark.parametrize("text", ["nie je JSON", "{}", "[]", '{"strop": -1}', '{"strop": NaN}', '{"strop": Infinity}', '{"strop": null}'])
def test_necitatelny_strop_zastavi_platene_volania(hodiny, text):
    s = brana()
    b.STROP.write_text(text, encoding="utf-8")
    assert zastavena(pred(s), b.NEVIEM) and odmietnuta(s, "kardea-embed") == b.NEVIEM
    assert b.STROP.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("text", ["", "[]", '{"dni": 3}', '{"dni": {"2026-01-31": {"rozhovor": {"pocet": 1}}}}'])
def test_poskodene_naklady_sa_neprepisu_a_cela_suma_je_minuta(hodiny, tmp_path, text):
    b.SUBOR.write_text(text, encoding="utf-8")
    urci(3)
    s = b.Strop()
    assert zastavena(pred(s), b.STRATENE) and odmietnuta(s, "kardea-stt") == b.STRATENE
    assert [x.read_text(encoding="utf-8") for x in tmp_path.glob("naklady.json.poskodeny-*")] == [text]
    p = n.prehlad(n.nacitaj()["dni"], "2026-01-31")                   # vidí to aj stránka Domov a strážca prepne prepis
    assert p["druhy"] == [{"co": "stratený záznam", "pocet": 1, "cena": 3.0}] and n.uroven(p["mesiac"], 3) == 100
    assert zastavena(pred(b.Strop()), b.STRATENE)
    urci(4)
    assert not zastavena(pred(s), b.STRATENE)
    hodiny.nastav("2026-02-01 00:00")
    urci(3)
    assert "mock_response" not in pred(s, "2")


def test_stratene_naklady_nie_su_nula(hodiny):
    urci(3)
    assert zastavena(pred(b.Strop()), b.STRATENE)


def test_poskodene_naklady_a_ziadny_strop_sa_po_restarte_netvaria_ako_novy_dom(hodiny):
    b.SUBOR.write_text("[]", encoding="utf-8")
    assert zastavena(pred(b.Strop()), b.NEVIEM) and zastavena(pred(b.Strop()), b.NEVIEM)
    urci(0)
    assert "mock_response" not in pred(b.Strop())


def test_naklady_ktore_sa_nedaju_otvorit_ostanu_ako_su(hodiny, monkeypatch):
    po(brana(), 0.2)
    urci(1)
    povodne, citaj = b.SUBOR.read_bytes(), Path.read_text

    def zakazane(cesta, *a, **k):
        if cesta == b.SUBOR:
            raise PermissionError
        return citaj(cesta, *a, **k)
    s = b.Strop()
    monkeypatch.setattr(Path, "read_text", zakazane)
    assert zastavena(pred(s), b.NEVIEM)
    po(s, 0.1)
    urci(0)
    assert "mock_response" not in pred(s)                             # výslovne bez stropu na súbore nestojí
    assert b.SUBOR.read_bytes() == povodne
    monkeypatch.setattr(Path, "read_text", citaj)
    urci(1)
    assert not zastavena(pred(s), b.NEVIEM) and s.mesiac() == 0.2


def test_naklady_zo_starsieho_vydania_bez_stropu_idu_dalej(hodiny):
    po(brana(), 0.2)
    d = json.loads(b.SUBOR.read_text(encoding="utf-8"))
    b.SUBOR.write_text(json.dumps({k: d[k] for k in ("dni", "modely", "zlyhania")}), encoding="utf-8")
    s = b.Strop()
    assert "mock_response" not in pred(s) and s.mesiac() == 0.2


# --- čo sa počíta ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cena", [None, 0, 0.0, "neviem"])
def test_model_bez_znamej_ceny_sa_prizna(hodiny, cena):
    s = b.Strop()
    po(s, cena)
    po(s, 0.2)
    d = n.nacitaj()
    p = n.prehlad(d["dni"], "2026-01-31", d["modely"])
    assert (p["mesiac"], p["bez_ceny"], p["modely"]) == (0.2, 1, ["vzor-1"])


def test_odpoved_samotnej_brany_nic_nestala(hodiny):
    s = b.Strop()
    po(s, 0.01, redimo_domov="strop")
    asyncio.run(s.async_log_success_event({"model": "bez-uctu", "response_cost": 0.5, "mock_response": "x", "litellm_params": {
        "metadata": {"model_group": "kardea-auto"}}}, None, None, None))
    bez_metadat = {"model": "bez-uctu", "litellm_params": {"mock_response": "x", "metadata": None}}
    asyncio.run(s.async_log_success_event(bez_metadat, None, None, None))
    assert not b.SUBOR.exists() and s.mesiac() == 0


def test_zlyhania_za_sebou_ukazu_ze_ucet_nejde(hodiny):
    s = b.Strop()
    for _ in range(3):
        po(s, 0, chyba=N(status_code=401))
    po(s, 0, skupina="kardea-stt", chyba=N(status_code=500))
    assert n.nacitaj()["zlyhania"] == {"za_sebou": 3, "kod": 401, "cas": int(hodiny.time())}
    assert n.nacitaj()["dni"]["2026-01-31"]["rozhovor"]["zlyhalo"] == 3
    po(s, 0.01, skupina="kardea-auto-zaloha1")
    assert n.nacitaj()["zlyhania"]["za_sebou"] == 0


# --- keď účet neodpovie ----------------------------------------------------------------------------------------------

class Chyba(Exception):
    def __init__(self, kod, text=TAJNE):
        super().__init__(text)
        self.status_code = kod


def jediny_ucet():
    b.NASTAVENIE.write_text(json.dumps(config.zostav({"GEMINI_API_KEY"})), encoding="utf-8")


DRUH_CHYBY = {400: "BadRequestError", 401: "AuthenticationError", 403: "PermissionDeniedError", 408: "Timeout",
              429: "RateLimitError", 500: "InternalServerError"}


def pred_vetou(strop, chyba, model="kardea-auto-veta", zapisana=True):
    """Čo povie záložný model. Chybu, ktorú LiteLLM nezapísal, vidno len medzi predošlými pokusmi."""
    kwargs = {"model": "openai/bez-uctu", "mock_response": config.NEODPOVEDA, "litellm_call_id": "1",
              "litellm_logging_obj": N(model_call_details={"exception": chyba} if zapisana else {}),
              "metadata": {"deployment_model_name": model, "previous_models": [
                  {"litellm_call_id": "1", "exception_type": DRUH_CHYBY.get(getattr(chyba, "status_code", 408)),
                   "exception_string": str(chyba)},
                  {"litellm_call_id": "cudzia", "exception_type": "AuthenticationError", "exception_string": "x"}]}}
    return asyncio.run(strop.async_pre_call_deployment_hook(kwargs, None))["mock_response"]


@pytest.mark.parametrize("chyba, kod", [
    (Chyba(403, "PERMISSION_DENIED: Spend cap breached for project"), 402), (Chyba(400, "Your credit balance is too low"), 402),
    (Chyba(402, "Insufficient credits"), 402), (Chyba(429), 429), (Chyba(401), 401),
    (Chyba(400, "API key not valid. Please pass a valid key"), 401),
    (Chyba(408), 503), (Chyba(500), 503), (TimeoutError(), 503)])
@pytest.mark.parametrize("zapisana", [True, False])
def test_jediny_ucet_povie_isty_dovod_po_slovensky(hodiny, chyba, kod, zapisana):
    jediny_ucet()
    s = b.Strop()
    assert b._kod(chyba) == kod and pred_vetou(s, chyba, zapisana=zapisana) == b.DOVODY[kod]
    assert all("Povely v dome fungujú ďalej." in v for v in b.DOVODY.values())


def test_neisty_dovod_alebo_viac_uctov_povie_vseobecnu_vetu(hodiny):
    s = b.Strop()
    assert pred_vetou(s, Chyba(401)) == config.NEODPOVEDA                                # dva účty: ktorý z nich?
    assert pred_vetou(s, Chyba(401), model="kardea-auto") == config.NEODPOVEDA           # iného modelu sa háčik nedotkne
    jediny_ucet()
    s = b.Strop()
    assert pred_vetou(s, Chyba(403)) == pred_vetou(s, Chyba(400)) == config.NEODPOVEDA
    po(s, 0, chyba=Chyba(401))
    vynechany = Chyba(429, "No deployments available for selected model")               # brána účet na pár sekúnd vynechala
    assert pred_vetou(s, vynechany) == b.DOVODY[401]


def zaloha(strop, data, chyba, zapisana=True, model="kardea-auto-veta"):
    """Odpovedala záloha: čo LiteLLM zavolá po nej."""
    kwargs = {"model": model, "metadata": data.get("metadata"), "litellm_call_id": data["litellm_call_id"],
              "litellm_logging_obj": N(model_call_details={"exception": chyba} if zapisana else {})}
    asyncio.run(strop.log_success_fallback_event("kardea-auto", kwargs, chyba))
    po(strop, 0, data["litellm_call_id"], skupina=model, **data.get("metadata") or {})


@pytest.mark.parametrize("zapisana", [True, False])
@pytest.mark.parametrize("kod, ostane", [(403, []), (429, []), (408, [0.15])])
def test_veta_zalohy_nic_nestoji_a_nie_je_odpoved_uctu(hodiny, zapisana, kod, ostane):
    jediny_ucet()
    s = brana()
    urci(1)
    for i in range(1, 4):
        # Ide o tri skutočné odmietnutia. Medzi nimi musí uplynúť prestávka po limite.
        hodiny.nastav(f"2026-01-31 23:5{2 ** i - 1}")                                   # tá sa s každým odmietnutím zdvojnásobí
        data, chyba = pred(s, str(i)), Chyba(kod)
        if zapisana:
            po(s, 0, str(i), chyba=chyba, **data["metadata"])
        zaloha(s, data, chyba, zapisana)
        assert [r["suma"] for r in s.rezervy.values()] == ostane * i                    # vypršanú mohol poskytovateľ zaúčtovať
    d = n.nacitaj()
    assert d["dni"] == {"2026-01-31": {"rozhovor": {"pocet": 0, "zlyhalo": 3, "bez_ceny": 0, "cena": 0.0}}}
    assert (d["zlyhania"]["za_sebou"], s.mesiac(), d["modely"]) == (3, 0, [])


def test_vyprsany_nahradny_ucet_necha_cenu_odlozenu(hodiny):
    """Prvý účet otázku odmietol hneď, druhý neodpovedal včas a mohol ju zaúčtovať. Povie to len uplynutý čas."""
    s = brana()
    urci(1)
    hned, neskoro = pred(s, "1"), pred(s, "2")
    zaloha(s, hned, Chyba(403))
    assert len(s.rezervy) == 1
    hodiny.nastav("2026-01-31 23:51")
    zaloha(s, neskoro, Chyba(403))
    assert [r["suma"] for r in s.rezervy.values()] == [0.15]
    assert b.VYPRSI == min(config.ULOHY[u][0] for u in ("kardea-auto", "kardea-hlbka"))


def test_nahradny_ucet_po_nezapisanom_vyprsani(hodiny):
    """Odpovedal skutočný účet: rozhovor ide, vypršaná cena prvého však ostáva odložená."""
    s = brana()
    urci(1)
    data = pred(s)
    kwargs = {"model": "kardea-auto-zaloha1", "metadata": data["metadata"], "litellm_call_id": "1"}
    asyncio.run(s.log_success_fallback_event("kardea-auto", kwargs, Chyba(408)))
    po(s, 0.02, skupina="kardea-auto-zaloha1", **data["metadata"])
    assert [r["suma"] for r in s.rezervy.values()] == [0.15] and n.nacitaj()["zlyhania"]["za_sebou"] == 0


def test_skuska_uctu_dostane_dovod_cislom_a_nie_vetu(hodiny):
    s = brana()
    skuska = {"metadata": {"redimo_domov": "skuska"}, "litellm_call_id": "1"}
    for chyba, kod in ((Chyba(403, "Spend cap breached"), 402), (Chyba(500), 503), (Chyba(404), 404),
                       (Chyba(429, "No deployments available"), b.NEVIE_SA)):
        o = asyncio.run(s.async_post_call_failure_hook(skuska, chyba, None))
        assert o.status_code == kod and TAJNE not in str(o.detail) and "cap" not in str(o.detail)
    assert asyncio.run(s.async_post_call_failure_hook({"metadata": {}}, Chyba(500), None)) is None
    urci(1)
    po(s, 1)
    with pytest.raises(b.HTTPException) as e:                                            # minutá suma nehovorí nič o účte
        pred(s, metadata={"redimo_domov": "skuska"})
    assert e.value.status_code == b.NEVIE_SA == config.NEVIE_SA


@pytest.fixture
def litellm(monkeypatch):
    """Triedy, z ktorých LiteLLM skladá odpoveď po častiach."""
    typy = types.ModuleType("litellm.types.utils")
    typy.Delta = lambda role=None, content=None: N(role=role, content=content, tool_calls=None)
    typy.StreamingChoices = lambda delta, finish_reason=None: N(delta=delta, finish_reason=finish_reason)
    typy.ModelResponseStream = lambda model, choices: N(model=model, choices=choices)
    for meno in ("litellm", "litellm.types"):
        monkeypatch.setitem(sys.modules, meno, types.ModuleType(meno))
    monkeypatch.setitem(sys.modules, "litellm.types.utils", typy)


def prud(strop, data, *casti, chyba=None):
    async def zdroj():
        for text in casti:
            yield N(choices=[N(delta=N(content=text, tool_calls=None), finish_reason=None)])
        if chyba:
            raise chyba

    async def cele():
        return [k async for k in strop.async_post_call_streaming_iterator_hook(None, zdroj(), data)]
    return asyncio.run(cele())


def test_chyba_v_prude_pred_prvym_slovom_povie_vetu(hodiny, litellm):
    """Tu LiteLLM na zálohu neprejde. Po prvom slove sa už odpoveď zmeniť nedá."""
    jediny_ucet()
    s = brana()
    urci(1)
    data = pred(s)
    kusy = prud(s, data, "", chyba=Chyba(400, "API key expired"))
    assert "".join(k.choices[0].delta.content or "" for k in kusy) == b.DOVODY[401]
    assert kusy[-1].choices[0].finish_reason == "stop" and s.rezervy == {}
    hodiny.nastav("2026-02-01 00:06")  # po prestávke sa účet skúsi znova
    data = pred(s, "2")
    assert prud(s, data, chyba=Chyba(408))[0].choices[0].delta.content == b.DOVODY[503] and len(s.rezervy) == 1
    for ine, casti in ((data, ("Dobr",)), ({**data, "metadata": {"redimo_domov": "skuska"}}, ()), ({"model": "vzor"}, ())):
        with pytest.raises(Chyba):
            prud(s, ine, *casti, chyba=Chyba(408))
    assert len(prud(s, data, "Dobrý ", "deň.")) == 2


def test_vlastna_chyba_zastavi_rozhovor_len_so_stropom(hodiny, tmp_path, monkeypatch, caplog):
    """Bez stropu plný disk ani nečakaný tvar nesmú pripraviť človeka o odpoveď. So stropom by sa míňalo bez záznamu."""
    s = brana()
    monkeypatch.setattr(b, "SUBOR", tmp_path / "niet" / "naklady.json")
    po(s, 0.01)
    assert s.mesiac() == 0.01 and "mock_response" not in pred(s)
    assert asyncio.run(s.async_pre_call_hook(None, None, {"model": ["x"]}, "x")) == {"model": ["x"]}
    asyncio.run(s.async_log_success_event(None, None, None, None))
    urci(5)
    assert zastavena(pred(s), b.NEVIEM) and s.rezervy == {}
    assert zastavena(pred(s), b.NEVIEM) and s.rezervy == {}           # strop už pozná, odložiť cenu sa stále nedá
    assert caplog.records and "Jana" not in caplog.text


def test_bez_nastavenia_brany_plati_hruby_odhad(hodiny):
    b.NASTAVENIE.unlink()
    s = brana()
    urci(1)
    assert [zastavena(pred(s, str(i))) for i in range(3)] == [False, False, True]


def test_stare_dni_sa_v_subore_nehromadia(hodiny):
    s = b.Strop()
    for den in range(1, 29):
        for mesiac in range(1, 6):
            hodiny.nastav(f"2026-{mesiac:02d}-{den:02d} 12:00")
            po(s, 0.01)
    assert len(n.nacitaj()["dni"]) == b.DNI


# --- čo z toho má dom a databáza -------------------------------------------------------------------------------

DNI = {"2025-12-31": {"rozhovor": {"pocet": 9, "zlyhalo": 0, "bez_ceny": 0, "cena": 9.0}},
       "2026-01-01": {"rozhovor": {"pocet": 2, "zlyhalo": 1, "bez_ceny": 0, "cena": 0.5},
                      "prepis": {"pocet": 8, "zlyhalo": 0, "bez_ceny": 0, "cena": 0.75}},
       "2026-01-02": {"rozhovor": {"pocet": 1, "zlyhalo": 0, "bez_ceny": 0, "cena": 0.5}}}


def test_prehlad_je_len_za_tento_mesiac():
    assert n.prehlad(DNI, "2026-01-02") == {
        "den": "2026-01-02", "dnes": 0.5, "mesiac": 1.75, "bez_ceny": 0, "modely": [],
        "druhy": [{"co": "rozhovor", "pocet": 3, "cena": 1.0}, {"co": "prepis reči", "pocet": 8, "cena": 0.75}]}
    assert n.prehlad(DNI, "2026-02-01")["mesiac"] == 0


@pytest.mark.parametrize("suma, strop, cast", [(5, 0, 0), (7.99, 10, 0), (8, 10, 80), (9.9, 10, 80), (10, 10, 100), (11, 9, 100)])
def test_kedy_uz_treba_nieco_povedat(suma, strop, cast):
    assert n.uroven(suma, strop) == cast


def test_strop_od_strazcu_brana_precita(hodiny):
    n.zapis_strop(10.0)
    assert b.Strop()._strop() == n.doniesol_strop() == 10
    cas = n.STROP.stat().st_mtime_ns
    n.zapis_strop(10.0)
    assert n.STROP.stat().st_mtime_ns == cas
    n.zapis_strop(0, True)
    n.zapis_strop(0)                                                  # raz zrušená suma platí, aj keď si to dom prestane pamätať
    assert n.STROP.exists() and n.doniesol_strop() == 0


def test_po_zruseni_sumy_rozhovor_ide_a_po_strate_nastavenia_nie(hodiny):
    s = brana()
    n.zapis_strop(10.0)
    assert "mock_response" not in pred(s, "1")
    n.zapis_strop(0, True)
    assert "mock_response" not in pred(s, "2") and s.znamy == 0
    n.zapis_strop(10.0)
    assert "mock_response" not in pred(s, "3")
    n.zapis_strop(0)                                                  # nulu nikto nezadal
    assert not n.STROP.exists() and pred(s, "4")["mock_response"] == b.NEVIEM


def test_do_databazy_ide_len_suma_a_mensia_vacsiu_neprepise():
    videne = []

    class Db:
        def cursor(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *chyba):
            return False

        def executemany(self, prikaz, riadky):
            videne.append((prikaz, riadky))

        def close(self):
            videne.append("zavreté")
    n.uloz(DNI, Db)
    assert videne[-1] == "zavreté" and len(videne) == 4
    prikaz, riadky = videne[1]
    assert [(str(r[0]), *r[1:]) for r in riadky] == [("2026-01-01", "rozhovor", 2, 1, 0, 0.5),
                                                     ("2026-01-01", "prepis", 8, 0, 0, 0.75)]
    schema = (KOREN / "schema" / "008_naklady.sql").read_text(encoding="utf-8")
    for stlpec in ("pocet", "zlyhalo", "bez_ceny", "cena"):
        assert f"{stlpec}=GREATEST({stlpec}, VALUES({stlpec}))" in prikaz and f"`{stlpec}` " in schema
    with pytest.raises(ValueError):
        n.uloz({"nie je deň": DNI["2026-01-02"]}, Db)


def test_bez_suboru_brany_nie_je_co_ukazat(hodiny):
    assert n.nacitaj() is None
    n.NAPOCITANE.write_text('{"dni": 3}', encoding="utf-8")
    assert n.nacitaj() is None


@pytest.mark.parametrize("kod", [401, 402, 429])
def test_vynecha_ucet_napriec_modelmi_a_po_prestavke_skusi_raz(hodiny, kod):
    s = brana()
    po(s, 0, chyba=Chyba(kod))
    assert n.nacitaj()["vynechane"]["Mistral"] > hodiny.time()
    assert pred(s)["model"] == "kardea-auto-zaloha1"
    assert pred(s, model="kardea-hlbka")["model"] == "kardea-hlbka-zaloha1"
    assert pred(s, metadata={b.ZNACKA: "skuska"})["model"] == "kardea-auto"
    po(s, 0, skupina="kardea-auto-zaloha1", chyba=Chyba(402))
    assert pred(s)["mock_response"] == config.NEODPOVEDA
    hodiny.nastav("2026-02-01 00:06")
    assert pred(s)["model"] == "kardea-auto"
    assert pred(s)["model"] == "kardea-auto-zaloha1"
    po(s, 0.01)
    assert pred(s)["model"] == "kardea-auto"


def test_len_tri_pripojene_ucty_a_prva_zaloha_ma_vlastny_strop(hodiny, monkeypatch):
    b.NASTAVENIE.write_text(json.dumps(config.zostav(config.POSKYTOVATELIA)))
    s = brana()
    urci(0.2)
    d = pred(s, fallbacks=[{"kardea-auto": ["cudzi"]}])
    assert d["fallbacks"] == [{"kardea-auto": ["kardea-auto-zaloha1", "kardea-auto-zaloha2", "kardea-auto-veta"]}]
    assert b.PAUZA == 1.5
    monkeypatch.setattr(b, "PAUZA", 0)

    def nasad(model, kod):
        meta = {**d["metadata"], "model_group": model}
        log = N(model_call_details={"exception": Chyba(kod)})
        return asyncio.run(s.async_pre_call_deployment_hook({**d, "metadata": meta, "litellm_logging_obj": log}, None))

    assert nasad("kardea-auto", 0)["timeout"] == 6
    assert nasad("kardea-auto-zaloha1", 408)["mock_response"] == b.MINUTE
    assert s.rezervy["1"]["visi"]
    urci(1)
    assert nasad("kardea-auto-zaloha2", 408)["metadata"][b.REZERVA] != "1"
    assert len(s.rezervy) == 2


def test_prud_zaloha_len_pred_slovom_a_prazdny_je_platny(hodiny, litellm, monkeypatch):
    s = brana()
    urci(0.2)
    volania = []

    async def odpoved(**data):
        volania.append(data)

        async def kusy():
            yield N(choices=[N(delta=N(content="Áno."))])
        return kusy()

    monkeypatch.setitem(sys.modules, "litellm.proxy.proxy_server", N(llm_router=N(acompletion=odpoved)))
    monkeypatch.setattr(b, "PAUZA", 0)
    d = pred(s)
    assert prud(s, d) == []
    with pytest.raises(Chyba):
        prud(s, d, "Už", chyba=Chyba(402))
    assert not volania
    assert prud(s, d, chyba=Chyba(402))[0].choices[0].delta.content == "Áno."
    volanie, = volania
    assert volanie["model"] == "kardea-auto-zaloha1" and volanie["disable_fallbacks"]
    assert list(s.rezervy) == [volanie["metadata"][b.REZERVA]]
    assert pred(s, "dalsia")["mock_response"] == b.MINUTE


def test_oprava_odpovede_neobide_strop(hodiny, litellm, monkeypatch):
    import kardea_brana_pravda as pravda
    s = brana()
    monkeypatch.setattr(b, "strop", s)
    monkeypatch.setitem(sys.modules, "litellm.proxy.proxy_server", N(llm_router=N()))
    urci(0.2)
    with pytest.raises(ValueError):
        asyncio.run(pravda._opytaj_znova(pred(s), N(text=lambda: "Hotovo.", po_castiach=False)))
    assert list(s.rezervy) == ["1"]


def test_neskora_chyba_prveho_uctu_nezadrzi_cenu_zalohy(hodiny, monkeypatch):
    s = brana()
    urci(1)
    monkeypatch.setattr(b, "PAUZA", 0)
    d = pred(s)
    model = "kardea-auto-zaloha1"
    chyba = Chyba(408)
    meta = {**d["metadata"], "deployment_model_name": model}
    volanie = asyncio.run(s.async_pre_call_deployment_hook({**d, "metadata": meta}, None))
    volanie["model"] = model
    asyncio.run(s.log_success_fallback_event("kardea-auto", volanie, chyba))
    po(s, 0.02, skupina=model, **volanie["metadata"])
    assert list(s.rezervy) == ["1"] and s.rezervy["1"]["visi"]
    assert s.mesiac() == 0.02
