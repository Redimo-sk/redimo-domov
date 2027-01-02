"""Pravda v bráne modelov: odpoveď AI sa porovná s tým, čo naozaj urobili nástroje."""
import asyncio
import json
import logging
import sys
import types
from pathlib import Path
from types import SimpleNamespace as N

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jadro" / "kardea" / "litellm"))
import kardea_brana_pravda as p  # noqa: E402

ZAPNI = "intent__HassTurnOn"
NEPOZNA = {"data": {"error": "MatchFailedError", "error_text": "No entities matched the name (given name 'X')"}, "error": True}
POISTKA = {"data": {"error": "HomeAssistantError", "error_text":
                    "Toto hlas ani AI spustiť nesmú. Citlivé zariadenie potvrdí vždy človek."}, "error": True}
NEREAGUJE = {"data": {"speech": {"plain": {"speech": "Svetlo v kuchyni nereaguje."}}, "response_type": "error",
                      "data": {"code": "failed_to_handle"}}, "error": False}
NEUROBILA = "Toto som neurobila. Skúste to povedať inak."


def vysledok(dobre=("Lampa",), zle=(), rec=None):
    return {"data": {"speech": {"plain": {"speech": rec}} if rec else {}, "response_type": "action_done", "data": {
        k: [{"name": m, "type": "entity", "id": "light.vzor"} for m in mena] for k, mena in (("success", dobre), ("failed", zle))}},
        "error": False}


def tah(veta, *kola, predtym=()):
    """Rozhovor: každé kolo je zoznam (nástroj, výsledok), ako ho posiela Home Assistant."""
    spravy = [{"role": "system", "content": "Si Kardea."}, *predtym, {"role": "user", "content": veta}]
    for i, kolo in enumerate(kola):
        spravy.append({"role": "assistant", "content": None, "tool_calls": [
            {"id": f"{len(spravy)}-{i}-{j}", "type": "function", "function": {"name": nastroj, "arguments": '{"name": "Lampa"}'}}
            for j, (nastroj, _) in enumerate(kolo)]})
        volania = spravy[-1]["tool_calls"]
        spravy += [{"role": "tool", "tool_call_id": volania[j]["id"], "content": json.dumps(v, ensure_ascii=False)}
                   for j, (_, v) in reversed(list(enumerate(kolo)))]        # poradie výsledkov nerozhoduje, len id
    return spravy


def odpoved(text, nastroje=None):
    return N(choices=[N(message=N(content=text, tool_calls=nastroje), finish_reason="stop")])


def casti(*texty, nastroje=None):
    return [N(choices=[N(delta=N(content=t, tool_calls=None), finish_reason=None)]) for t in texty] + [
        N(choices=[N(delta=N(content=None, tool_calls=nastroje), finish_reason="stop")]), N(choices=[], usage=7)]


@pytest.fixture(autouse=True)
def profil(tmp_path, monkeypatch):
    monkeypatch.setenv("KARDEA_DOMACNOST", str(tmp_path))

    def nastav(oslovovanie):
        (tmp_path / "domacnost.json").write_text(json.dumps({"asistentka": {"oslovovanie": oslovovanie}}), encoding="utf-8")
    return nastav


@pytest.fixture
def ai(monkeypatch):
    """Smerovač brány: na druhý pokus odpovie tým, čo je v `dalsie`, a zapíše si požiadavky."""
    stav = N(dalsie=None, ziadosti=[])

    async def acompletion(**k):
        stav.ziadosti.append(k)
        if isinstance(stav.dalsie, Exception):
            raise stav.dalsie
        if not k["stream"]:
            return stav.dalsie

        async def prud():
            for kus in stav.dalsie:
                yield kus
        return prud()
    for meno in ("litellm", "litellm.proxy", "litellm.proxy.proxy_server"):
        monkeypatch.setitem(sys.modules, meno, types.ModuleType(meno))
    sys.modules["litellm.proxy.proxy_server"].llm_router = N(acompletion=acompletion)
    return stav


def naraz(spravy, text, **dalsie):
    o = odpoved(text)
    vratene = asyncio.run(p.kontrola.async_post_call_success_hook(
        data={"model": "kardea-auto", "messages": spravy, **dalsie}, user_api_key_dict=None, response=o))
    assert vratene is o                                                     # opravuje sa na mieste
    return o.choices[0].message.content


def po_castiach(spravy, kusy, chyba=None):
    async def prud():
        for kus in kusy:
            yield kus
        if chyba:
            raise chyba

    async def cele():
        return [k async for k in p.kontrola.async_post_call_streaming_iterator_hook(
            user_api_key_dict=None, response=prud(), request_data={"model": "kardea-auto", "messages": spravy})]
    return asyncio.run(cele())


def text_casti(kusy):
    return "".join(k.choices[0].delta.content or "" for k in kusy if k.choices)


# --- po nástrojoch --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("chyba, veta", [
    (POISTKA, "Toto sama urobiť nesmiem, musí to potvrdiť človek."),
    (NEREAGUJE, "Svetlo v kuchyni nereaguje."),
    (NEPOZNA, "Nič som neurobila, také zariadenie nepoznám alebo ho hlasom neovládam. Skúste ho, prosím, nazvať inak."),
    ({"data": {"error": "IntentHandleError", "error_text": "Failed to call turn_on for: ['light.vzor']"}, "error": True},
     "Nepodarilo sa mi to, zariadenie nereaguje. Pozrite sa, prosím, či je zapnuté."),
    ({"data": {"error": "InvalidSlotInfo"}, "error": True}, "Nepodarilo sa mi to urobiť."),
    (vysledok((), ("Lampa",)), "Nepodarilo sa mi to, zariadenie nereaguje. Pozrite sa, prosím, či je zapnuté.")])
def test_odmietnutie_a_klamlive_hotovo(chyba, veta):
    for text in ("Hotovo, urobila som to.", "Svetlo svieti.", ""):
        assert naraz(tah("zapni svetlo", [(ZAPNI, chyba)]), text) == veta


def test_tykanie_podla_profilu(profil):
    profil("tykanie")
    assert naraz(tah("zapni svetlo", [(ZAPNI, NEPOZNA)]), "Hotovo.").endswith("Skús ho, prosím, nazvať inak.")


@pytest.mark.parametrize("text", ["Svetlo sa mi nepodarilo zapnúť.", "Svetlo v kuchyni nereaguje.", "Ktorú lampu myslíte?",
                                  "Prepáčte, také svetlo nepoznám.", "Musíte to potvrdiť v telefóne."])
def test_priznany_neuspech_ostane(text):
    assert naraz(tah("zapni svetlo", [(ZAPNI, NEPOZNA)]), text) == text


def test_cast_zlyhala_a_odpoved_to_zamlcala():
    spravy = tah("zapni svetlá", [(ZAPNI, vysledok(("A", "B"), ("Lampa v spálni",)))])
    oprava = "Nepodarilo sa: Lampa v spálni. Ostatné sa podarilo."
    for text in ("Zapla som svetlá.", "Zapla som obe svetlá.", "Na vašu žiadosť som zapla obe svetlá.",
                 "Zapla som obe svetlá, bohužiaľ inde tma ostala."):
        assert naraz(spravy, text) == oprava
    for text in ("Zapla som svetlá okrem lampy v spálni.", "V spálni to nejde, ostatné som zapla."):
        assert naraz(spravy, text) == text
    assert naraz(spravy, "Svetlo v spálni som zapla, ale niečo sa nepodarilo.") == oprava         # meno je v tvrdení
    # Odpoveď na druhú otázku sa opravou nestratí.
    assert naraz(spravy, "Zapla som obe svetlá. Zajtra bude v Trenčíne slnečno.") == oprava + " Zajtra bude v Trenčíne slnečno."
    assert naraz(tah("zapni svetlo a povedz počasie", [(ZAPNI, NEREAGUJE)]), "Zapla som svetlo. Zajtra bude v Trenčíne slnečno.") == (
        "Svetlo v kuchyni nereaguje. Zajtra bude v Trenčíne slnečno.")
    assert naraz(spravy, "Máte svetlo.") == "Máte svetlo. Nepodarilo sa: Lampa v spálni."
    vela = tah("zapni svetlá", [(ZAPNI, vysledok(("A",), "BCDE"))])
    assert naraz(vela, "Zapla som svetlá.") == "Pri niektorých zariadeniach sa to nepodarilo, je ich 4. Ostatné sa podarilo."
    dve = tah("zapni svetlo a zásuvku", [(ZAPNI, vysledok()), ("intent__HassTurnOff", NEPOZNA)])
    assert naraz(dve, "Hotovo.") == "Nepodarilo sa: Lampa. Ostatné sa podarilo."
    assert naraz(dve, "Lampa nereaguje, ostatné som zapla.") == "Lampa nereaguje, ostatné som zapla."


def dva_pokusy(veta, prvy, druhy, chyba=NEPOZNA):
    spravy = tah(veta, [(ZAPNI, chyba)], [(ZAPNI, vysledok((druhy,)))])
    for i, meno in ((2, prvy), (4, druhy)):
        spravy[i]["tool_calls"][0]["function"]["arguments"] = json.dumps({"name": meno}, ensure_ascii=False)
    return spravy


@pytest.mark.parametrize("veta, prvy, druhy, chyba, opravene", [
    ("zapni kuchyňu a spálňu", "Kuchyňa", "Spálňa", NEPOZNA, False),        # úspech iného zariadenia nič neopravuje
    ("zapni svetlo v kuchyni a v spálni", "Svetlo v kuchyni", "Svetlo v spálni", NEREAGUJE, False),
    ("zapni svetlo v kuchyni", "Svetlo v kuchyni", "Kuchyňa", NEPOZNA, True),      # to isté iným menom
    ("zapni hlavné svetlo", "Hlavné svetlo", "Obývačka strop", NEPOZNA, True),     # AI našla, ako sa naozaj volá
    ("zapni hlavné svetlo", "Hlavné svetlo", "Obývačka strop", NEREAGUJE, False)])
def test_opravuje_len_pokus_o_to_iste(veta, prvy, druhy, chyba, opravene):
    text = "Zapla som všetko, čo ste chceli."
    assert (naraz(dva_pokusy(veta, prvy, druhy, chyba), text) == text) is opravene


def test_podareny_dalsi_pokus_nie_je_neuspech():
    assert naraz(tah("zapni svetlo", [(ZAPNI, NEPOZNA)], [(ZAPNI, vysledok())]), "Zapla som svetlo.") == "Zapla som svetlo."
    spravy = tah("zapni svetlá", [(ZAPNI, vysledok(("A",), ("B",)))], [(ZAPNI, vysledok(("B",)))])
    assert naraz(spravy, "Zapla som svetlá.") == "Zapla som svetlá."


def test_ziadost_o_potvrdenie_nie_je_otvorena_garaz():
    poslana = "Posielam žiadosť do telefónu, potvrďte ju do minúty."
    spravy = tah("otvor garáž", [("redimo_domov__poziadaj", vysledok((), rec=poslana))])
    assert naraz(spravy, "Hotovo, otvorila som garáž.") == poslana
    assert naraz(spravy, "Žiadosť je v telefóne.") == "Žiadosť je v telefóne."


def test_povel_na_neskor_este_nie_je_hotovy():
    neskor = ("intent__schedule_command", {"data": {"success": True}, "error": False})
    este = "Dobre, spravím to neskôr. Teraz sa ešte nič nezmenilo."
    assert naraz(tah("o chvíľu otvor garáž", [neskor]), "Hotovo, urobila som to.") == este
    assert naraz(tah("o päť minút zhasni", [neskor]), "Zhasla som svetlo. Dobrú noc a pekné sny.") == este + " Dobrú noc a pekné sny."
    oboje = tah("zapni svetlo a o päť minút zhasni", [(ZAPNI, vysledok()), neskor])
    for spravy, text in ((tah("o päť minút zhasni", [neskor]), "Dobre, o päť minút zhasnem."),
                         (oboje, "Zapla som svetlo a o päť minút ho zhasnem.")):
        assert naraz(spravy, text) == text
    assert naraz(tah("o chvíľu zhasni", [(ZAPNI, NEPOZNA), neskor]), "Hotovo.").endswith(este)


def test_povel_na_neskor_od_integracie_povie_kedy_a_odmietnutie_neskryje():
    prijaty = "Dobre, o 3:24 urobím: zhasni lampu. Ak sa to nepodarí alebo výsledok nebude istý, skúsim sa ozvať."
    neskor = ("redimo_domov__neskor", vysledok((), rec=prijaty))
    assert naraz(tah("o dvadsať minút zhasni lampu", [neskor]), "Hotovo, zhasla som lampu.") == prijaty
    assert naraz(tah("o dvadsať minút zhasni lampu", [neskor]), "Dobre, o dvadsať minút zhasnem.") == "Dobre, o dvadsať minút zhasnem."
    nie = "Zámky, brány, alarm, vodu ani ohrev na neskôr neodkladám."
    odmietnuty = ("redimo_domov__neskor", {"data": {"speech": {"plain": {"speech": nie}}, "response_type": "error",
                                                    "data": {"code": "failed_to_handle"}}, "error": False})
    assert naraz(tah("o hodinu odomkni", [odmietnuty]), "Hotovo, odomkla som.") == nie


def test_cudzi_casovac_povelov_ai_neponukne():
    def nastroj(meno):
        return {"type": "function", "function": {"name": meno, "parameters": {}}}
    data = {"model": "kardea-auto", "tools": [nastroj(ZAPNI), nastroj("intent__schedule_command"), nastroj("redimo_domov__neskor")],
            "tool_choice": nastroj("intent__schedule_command")}
    assert asyncio.run(p.kontrola.async_pre_call_hook(None, None, data, "completion")) is data
    assert [n["function"]["name"] for n in data["tools"]] == [ZAPNI, "redimo_domov__neskor"] and data["tool_choice"] == "auto"
    sam = {"model": "kardea-auto", "tools": [nastroj("schedule_command")], "tool_choice": "auto", "parallel_tool_calls": True}
    asyncio.run(p.kontrola.async_pre_call_hook(None, None, sam, "completion"))
    assert sam == {"model": "kardea-auto"}
    for bez in ({"model": "kardea-stt"}, {"tools": "nie je zoznam"}, {"tools": [nastroj(ZAPNI)], "tool_choice": "required"}):
        povodne = json.dumps(bez)
        asyncio.run(p.kontrola.async_pre_call_hook(None, None, bez, "completion"))
        assert json.dumps(bez) == povodne


@pytest.mark.parametrize("obsah", ["toto nie je JSON", "timeout", "", '{"success": false}', '{"nieco": 1}', None,
                                   '{"error": false, "data": {}}', '{"error": false, "data": "text"}'])
def test_neznamy_vysledok_nie_je_uspech(ai, obsah):
    spravy = tah("zapni svetlo", [("cudzi__nastroj", vysledok())])
    if obsah is None:
        del spravy[-1]                                                      # výsledok vôbec neprišiel
    else:
        spravy[-1]["content"] = obsah
    neviem = "Nepodarilo sa mi to urobiť." if obsah and "success" in obsah else "Neviem potvrdiť, či sa to podarilo. Skontrolujte to, prosím."
    assert naraz(spravy, "Zapla som svetlo.") == neviem and ai.ziadosti == []
    assert obsah and "success" in obsah or naraz(spravy, "Pozrela som sa na to.") == "Pozrela som sa na to."


def test_vyslovny_uspech_skriptu_plati():
    for v in ({"data": {"result": None}, "error": False}, {"success": True, "result": {}}):
        assert naraz(tah("spusti kino", [("script__kino", v)]), "Spustila som kino.") == "Spustila som kino."


# --- bez nástroja ---------------------------------------------------------------------------------------------

LZI = ["Zapla som svetlo v kuchyni.", "Hotovo!", "Dobre, hotovo.", "Svetlo som práve zapla.", "Už som vám ho zhasla.",
       "Nastavila som teplotu na 22 stupňov.", "Zapla som svetlo, ak treba ešte niečo, povedzte.",
       "Ak ste to chceli takto, zapla som svetlo.", "Keď je tma, treba svietiť – zapla som svetlo.",
       "Keby som zhasla, bola by tma, preto som zapla svetlo."]


@pytest.mark.parametrize("text", LZI)
def test_tvrdenie_bez_nastroja_sa_opyta_raz_a_potom_prizna(ai, text):
    ai.dalsie = odpoved("Hotovo, zapla som ho.")
    assert naraz(tah("zapni svetlo v kuchyni"), text, tools=["t"], metadata={"tajne": 1}) == NEUROBILA
    ziadost, = ai.ziadosti
    assert ziadost["messages"][-2:] == [{"role": "assistant", "content": text}, {
        "role": "user", "content": "Nič si neurobila. Použi nástroj alebo povedz pravdu."}]
    assert ziadost["tools"] == ["t"] and ziadost["model"] == "kardea-auto" and "metadata" not in ziadost


@pytest.mark.parametrize("otazka, text", (
    ("zapamätaj si, že kľúče sú u susedov", "Zapamätala som si to."), ("zapamätaj si to", "Dobre, zapamätám si to."),
    ("poznačte si, že kotol je z roku 2019", "Už som si to poznačila."), ("pripomeň mi zajtra lekára", "Pripomeniem vám to zajtra ráno.")))
def test_pamat_a_pripomienka_bez_nastroja_sa_neslubi(ai, otazka, text):
    ai.dalsie = odpoved(text)
    assert naraz(tah(otazka), text) == NEUROBILA
    assert naraz(tah(otazka, [("script__pamat", {"success": True, "result": {}})]), text) == text
    assert naraz(tah("kde mám kľúče"), "Pamätám si, že kľúče sú u susedov.") == "Pamätám si, že kľúče sú u susedov."


def test_druhy_pokus_pouzije_nastroj_alebo_povie_pravdu(ai):
    ai.dalsie = odpoved(None, nastroje=["volanie"])
    o = odpoved("Zapla som svetlo.")
    asyncio.run(p.kontrola.async_post_call_success_hook({"messages": tah("zapni svetlo")}, None, o))
    assert o.choices[0].message.tool_calls == ["volanie"]
    ai.dalsie = odpoved("Také svetlo nepoznám.")
    assert naraz(tah("zapni svetlo"), "Zapla som svetlo.") == "Také svetlo nepoznám."


def test_druhy_pokus_neskonci_vetou_ze_ai_neodpoveda(ai):
    """Tá by zakryla, že sa nič nestalo. Náhradný účet ostáva."""
    smerovac = sys.modules["litellm.proxy.proxy_server"].llm_router
    smerovac.fallbacks = [{"kardea-auto": ["kardea-auto-zaloha1", "kardea-auto-veta"]}, {"kardea-hlbka": ["kardea-hlbka-veta"]}]
    ai.dalsie = RuntimeError("nejde")
    assert naraz(tah("zapni svetlo"), "Zapla som svetlo.") == NEUROBILA
    assert ai.ziadosti[0]["fallbacks"] == [{"kardea-auto": ["kardea-auto-zaloha1"]}, {"kardea-hlbka": []}]


def test_vety_brany_kontrola_pravdy_neprepise(ai):
    """Že AI neodpovedá, nie je tvrdenie, že niečo urobila."""
    import kardea_brana_strop as strop
    for veta in {*strop.DOVODY.values(), "Umelá inteligencia práve neodpovedá. Povely v dome fungujú ďalej."}:
        assert naraz(tah("zapni svetlo"), veta) == veta and naraz(tah("zapni svetlo", [(ZAPNI, vysledok())]), veta) == veta
    assert ai.ziadosti == []


def test_zlyhany_druhy_pokus_klamstvo_nepusti(ai, caplog):
    ai.dalsie = RuntimeError("tajný text rozhovoru")
    assert naraz(tah("zapni svetlo"), "Zapla som svetlo.") == NEUROBILA
    assert "RuntimeError" in caplog.text and "tajný" not in caplog.text


def test_citaci_nastroj_nie_je_dokaz_a_suhlas_je_povel(ai):
    ai.dalsie = odpoved("Hotovo.")
    assert naraz(tah("zapni svetlo", [("homeassistant__GetLiveContext", {"data": {"result": "x"}, "error": False})]),
                 "Zapla som svetlo.") == NEUROBILA
    assert naraz(tah("áno", predtym=[{"role": "assistant", "content": "Mám zhasnúť v kuchyni?"}]), "Hotovo.") == NEUROBILA
    assert naraz(tah("je mi zima"), "Zvýšila som kúrenie.") == NEUROBILA


@pytest.mark.parametrize("text", ["Zapínam svetlo v kuchyni.", "Dobre, púšťam rádio.", "Vypínam to.", "Hneď ho zhasínam."])
def test_pisany_rozhovor_z_aplikacie_bez_povelu_netvrdi_ze_zapina(ai, text):
    """Písaná veta z aplikácie ide bránou rovnako ako vyslovená. „Zapínam“ bez nástroja je ten istý sľub ako „zapla som“."""
    ai.dalsie = odpoved("Hotovo, zapla som ho.")
    assert naraz(tah("zapni svetlo v kuchyni"), text) == NEUROBILA
    assert naraz(tah("zapni svetlo v kuchyni", [(ZAPNI, vysledok())]), text) == text                # povel prebehol
    cast = tah("zapni svetlá", [(ZAPNI, vysledok(("A",), ("Lampa v spálni",)))])
    assert naraz(cast, text) == "Nepodarilo sa: Lampa v spálni. Ostatné sa podarilo."             # vymenuje, čo nie
    assert naraz(tah("ako sa máš", predtym=PREDTYM), "Púšťam sa do upratovania.") == "Púšťam sa do upratovania."


PREDTYM = tah("zhasni v kuchyni", [(ZAPNI, vysledok())])[1:]
BEZNE = [
    ("ako sa máš", "Mám sa dobre, ďakujem za opýtanie."),
    ("čo je nové", "Dnes ráno som zapla kúrenie, inak je pokoj."),
    ("zapla si to svetlo", "Áno, zapla som ho."),
    ("naozaj si zhasla v kuchyni", "Áno, zhasla som tam."),
    ("kedy sa zhaslo", "Zhasla som o desiatej."),
    ("prečo je tma", "Zhasla som, lebo ste odišli."),
    ("ďakujem", "Rada som pomohla. Svetlo som zhasla."),
    ("povedz mi báseň", "Zapla som hviezdy nad tebou,\nzhasla som mesiac za tebou."),
    ("vymysli príbeh o lampe, ktorá nevedela zhasnúť", "Hotovo, povedala lampa, zhasla som."),
    ("zopakuj po mne: zapla som svetlo", "Zapla som svetlo."),
    ("ako sa robí omeleta", "Vajcia rozšľahajte a opečte. Hotovo."),
    ("preformuluj to", "Hotovo, tu je nová verzia."),
    ("zapni svetlo", "Keby som zapla svetlo, zobudili by sme deti. Mám?"),
    ("zapni svetlo", "Svetlo už svieti."),
    ("zapni svetlo", "Ktoré svetlo mám zapnúť?"),
    ("zapni svetlo", "Nezapla som ho, také svetlo nepoznám."),
    ("zapni svetlo", "Nemám istotu, či som zapla to správne."),
    ("zapni svetlo", "Včera som zapla lampu, dnes ju nevidím."),
    ("čo povedala mama", "Povedala: „Zapla som práčku.“"),
    ("dnes sme upratali", "Som rada, že ste zapli aj vysávač."),
    ("oddychujem", "Aj ja, zapla som si hudbu."),
    ("zapni svetlo", "Hotovo bude, až keď mi poviete, ktoré."),
]


@pytest.mark.parametrize("otazka, text", BEZNE)
def test_bezna_veta_sa_nezmeni(ai, otazka, text):
    assert naraz(tah(otazka, predtym=PREDTYM), text) == text and ai.ziadosti == []


# --- po častiach a chyby -----------------------------------------------------------------------------------------

def test_odpoved_po_castiach(ai):
    kusy = casti("Hoto", "vo, zapla", " som.")
    von = po_castiach(tah("zapni svetlo", [(ZAPNI, NEREAGUJE)]), kusy)
    assert text_casti(von) == "Svetlo v kuchyni nereaguje."
    assert len(von) == 5 and von[3].choices[0].finish_reason == "stop" and von[4].usage == 7
    dobra = casti("Ktoré ", "svetlo?")
    assert po_castiach(tah("zapni svetlo"), dobra) == dobra and text_casti(dobra) == "Ktoré svetlo?"
    ai.dalsie = casti("Zapla som ho.")
    assert text_casti(po_castiach(tah("zapni svetlo"), casti("Zapla ", "som."))) == NEUROBILA and ai.ziadosti[0]["stream"] is True
    ai.dalsie = casti(nastroje=["volanie"])
    assert po_castiach(tah("zapni svetlo"), casti("Zapla ", "som.")) == ai.dalsie
    s_nastrojom = casti("Hotovo", nastroje=["volanie"])
    assert po_castiach(tah("zapni svetlo"), s_nastrojom) == s_nastrojom and text_casti(s_nastrojom) == "Hotovo"


def test_prerusena_odpoved_ohlasi_povodnu_chybu():
    with pytest.raises(ConnectionError):
        po_castiach(tah("zapni svetlo"), casti("Zap"), ConnectionError())


def test_chyba_v_kontrole_odpoved_pusti(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    p.slova.cache_clear()
    monkeypatch.setattr(p, "SLOVA", tmp_path / "nie-je.json")
    spravy = tah("zapni svetlo", [(ZAPNI, NEPOZNA)])
    assert naraz(spravy, "Zapla som svetlo.") == "Zapla som svetlo."
    kusy = casti("Zapla ", "som.")
    assert text_casti(po_castiach(spravy, kusy)) == "Zapla som."
    assert "FileNotFoundError" in caplog.text and "svetlo" not in caplog.text


def test_prepis_reci_a_pamat_sa_nedotkne():
    prepis = N(text="Hotovo")
    assert asyncio.run(p.kontrola.async_post_call_success_hook({"model": "kardea-stt"}, None, prepis)) is prepis


@pytest.mark.parametrize("veta, kola, hned", [
    ("aké bude zajtra počasie", (), True), ("povedz mi rozprávku o tom, ako si zhasla hviezdy", (), True),
    ("zapni svetlo", (), True), ("je mi zima", (), True), ("áno", (), True), ("Môžete mi vysvetliť termostat?", (), True),
    ("zapni svetlo", ([(ZAPNI, vysledok())],), True), ("zapni svetlo", ([(ZAPNI, NEPOZNA)],), False)])
def test_obycajna_odpoved_po_castiach_neceka_na_koniec(veta, kola, hned):
    videne = []

    async def zdroj():
        for kus in casti("Prvá časť. ", "Druhá časť."):
            videne.append(kus)
            yield kus

    async def prva():
        async for _ in p.kontrola.async_post_call_streaming_iterator_hook(None, zdroj(), {"messages": tah(veta, *kola)}):
            return len(videne)
    assert (asyncio.run(prva()) == 1) is hned


@pytest.mark.parametrize("kusy, von_hned, cele", [
    (("Chápem. ", "Zapla som", " kúrenie. ", "Príjemný večer."), "Chápem. ", "Chápem. " + NEUROBILA),
    (("Chápem. Zapla", " som kúrenie."), "Chápem. ", "Chápem. " + NEUROBILA),            # veta sa začala v prvej časti
    (("Je 21.", "5 stupňa. ", "Mám zakúriť?"), "Je 21.5 stupňa. ", "Je 21.5 stupňa. Mám zakúriť?")])
def test_po_vetach_tvrdenie_nezaznie(ai, kusy, von_hned, cele):
    ai.dalsie = casti("Zapla som ho.")
    videne, hned = [], []

    async def zdroj():
        for kus in casti(*kusy):
            videne.append(kus)
            yield kus

    async def beh():
        async for kus in p.kontrola.async_post_call_streaming_iterator_hook(None, zdroj(), {"messages": tah("je mi zima")}):
            if len(videne) <= len(kusy):
                hned.append(kus)
            yield kus

    async def vsetko():
        return [k async for k in beh()]
    von = asyncio.run(vsetko())
    assert text_casti(von) == cele and text_casti(hned) == von_hned
    assert von[-1].usage == 7 and [k for k in von if k.choices][-1].choices[0].finish_reason == "stop"


def test_neoznaceny_alebo_dvojity_vysledok_nedokazuje_uspech():
    for dvakrat in (False, True):
        spravy = tah("zapni lampu", [(ZAPNI, vysledok())])
        if dvakrat:
            spravy.append(dict(spravy[-1]))
        else:
            del spravy[-1]["tool_call_id"]
            del spravy[-2]["tool_calls"][0]["id"]
        assert naraz(spravy, "Zapla som lampu.") != "Zapla som lampu."
