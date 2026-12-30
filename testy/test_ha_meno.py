"""Zmena mena asistentky hlasom: žiadosť, potvrdenie v telefóne správcu a pravda o tom, na čo jednotka počúva.

Skutočná je integrácia aj posúdenie mena podľa profilu (posud_meno), Home Assistant je z pomoc_ha.py, čas virtuálny.
"""
import json
import shutil
import sys
from types import SimpleNamespace

import pytest

from testy import pomoc_ha as ph, test_ha_straz as straz
from testy.pomoc_moduly import KOREN, kardea_domacnost
from testy.test_ha_straz import CUDZI, PETER, domacnost, povedz, tukni

sys.path.insert(0, str(KOREN / "jadro"))
from siet import clenovia as cn  # noqa: E402

MENO, AKO = "HlasNoveMeno", "HlasAkoSaVolas"


def jednotka(ha, *zapnute, ponuka=("Okay Nabu", "Hey Jarvis"), pokazena=False):
    """Hlasová jednotka, ktorá povie, na čo počúva."""
    slova = [SimpleNamespace(id=s.lower(), wake_word=s) for s in ponuka]

    def nastavenie():
        if pokazena:
            raise RuntimeError("ešte nabieha")
        return SimpleNamespace(available_wake_words=slova, active_wake_words=[s.lower() for s in zapnute])
    ha.data.setdefault("assist_satellite", SimpleNamespace(entities=[])).entities.append(
        SimpleNamespace(entity_id="assist_satellite.vzor", async_get_configuration=nastavenie))


@pytest.fixture
def beh(monkeypatch, tmp_path):
    """beh(praca, …) spustí integráciu, ktorej na meno odpovedá skutočné posúdenie nad vzorovým profilom."""
    cesta = tmp_path / "domacnost"
    shutil.copytree(KOREN / "domacnost-vzor", cesta)
    monkeypatch.setenv("KARDEA_DOMACNOST", str(cesta))
    otazky = []

    def cele(praca, ha=None, mozog=True, bez_uctu=False, **k):
        ha = ha or domacnost()
        if bez_uctu:
            ha.asistentka.conversation_engine = "conversation.home_assistant"

        async def zavolaj(co, **polia):
            otazky.append((co, polia))
            if not mozog:
                raise sys.modules[type(ha.data["redimo_domov"].meno).__module__].zi.Odmietnutie("nejde")
            return cn.posud_meno(polia) if co == "meno" else {}

        async def skuska(h, domov, modul):
            assert domov.meno is not None
            monkeypatch.setattr(domov.clenovia, "zavolaj", zavolaj)
            h.oznamy.clear()
            await praca(h, domov)
        straz.beh(monkeypatch, skuska, ha=ha, **k)
        return otazky
    cele.cesta = cesta
    return cele


def rec(odpoved):
    return odpoved.text


def ziadosti(ha, telefon="telefon-jana"):
    return [o for o in ha.oznamy if o["komu"] == telefon and "actions" in o]


def tlacidlo(o, titul):
    return next(a["action"] for a in o["actions"] if a["title"] == titul)


def ai(odpoved):
    """Účet AI, ktorý odpovie `odpoved`, alebo zlyhá."""
    async def rozhovor(hass, text, **k):
        hass.k_ai.append((text, None))
        if isinstance(odpoved, Exception):
            raise odpoved
        return ph.Vysledok(SimpleNamespace(speech={"plain": {"speech": odpoved}}))
    return {"components__conversation": {"async_handle_sentence_triggers": ph.spustace_viet, "async_converse": rozhovor,
                                         "ConversationResult": ph.Vysledok}}


# --- „odteraz sa voláš X“ ------------------------------------------------------------------------------------

def test_meno_sa_zmeni_az_ked_ho_spravca_potvrdi(beh):
    async def skuska(ha, domov):
        jednotka(ha, "Okay Nabu")
        veta = rec(await povedz(ha, "", zamer=MENO, meno="iris."))
        assert "Meno Iris musí potvrdiť správca v telefóne" in veta and "Teraz počúva na „Okay Nabu“." in veta
        (o,) = ziadosti(ha)
        assert domov.meno.zmena is None and "Nové meno asistentky má byť: Iris." in o["text"] and "Okay Nabu" in o["text"]
        assert [a["title"] for a in o["actions"]] == ["Potvrdiť", "Zamietnuť"] and o["actions"][0]["authenticationRequired"]
        await tukni(ha, tlacidlo(o, "Potvrdiť"))
        assert (domov.meno.zmena["meno"], domov.meno.zmena["vybrala_sama"]) == ("Iris", False)
        assert "Potvrdené: Iris." in ha.oznamy[-1]["text"]
        await domov.meno.hotovo("ina", True, "")                # iná zmena túto neuzavrie
        assert domov.meno.zmena
        await domov.meno.hotovo(domov.meno.zmena["id"], True, "")
        assert domov.meno.zmena is None and ha.oznamy[-1]["text"].startswith("Odteraz sa volám Iris. Na meno Iris hlasová")
    assert [co for co, _ in beh(skuska)] == ["meno", "zariadenia"]


def test_nikto_iny_ako_spravca_meno_nepotvrdi(beh):
    async def skuska(ha, domov):
        ha.telefon("peter", PETER, "device_tracker.vzor_peter")
        ha.ucet(CUDZI)
        await povedz(ha, "", zamer=MENO, meno="Iris")
        assert ziadosti(ha, "telefon-peter") == []              # dospelý, ktorý nie je správca, otázku nedostane
        ano = tlacidlo(ziadosti(ha)[0], "Potvrdiť")
        for ucet in (PETER, CUDZI, None):
            await tukni(ha, ano, ucet)
        await tukni(ha, "REDIMO_MENO_vymyslene", PETER)
        assert domov.meno.zmena is None and domov.meno._ziadost
        await tukni(ha, ano)
        assert domov.meno.zmena["meno"] == "Iris"
        await tukni(ha, ano)                                     # tlačidlo platí raz
        assert "už neplatí" in ha.oznamy[-1]["text"]
    beh(skuska, osoby=[*straz.OSOBY, straz.PETROV])


def test_zamietnutie_a_vyprsanie_nechaju_meno(beh):
    async def skuska(ha, domov):
        await povedz(ha, "", zamer=MENO, meno="Iris")
        assert "už rozhoduje správca" in rec(await povedz(ha, "", zamer=MENO, meno="Zora"))
        await tukni(ha, tlacidlo(ziadosti(ha)[0], "Zamietnuť"))
        assert domov.meno.zmena is None and ha.oznamy[-1]["text"] == "Meno ostáva, aké bolo."
        await povedz(ha, "", zamer=MENO, meno="Iris")
        ano = tlacidlo(ziadosti(ha)[-1], "Potvrdiť")
        await ha.posun(301)
        await tukni(ha, ano)
        assert domov.meno.zmena is None and "už neplatí" in ha.oznamy[-1]["text"]
    beh(skuska)


@pytest.mark.parametrize("meno, preco", [
    ("Jana", "o kom je reč"), ("Kuchyňa", "miestnosť"), ("Orion", "zariadenie"), ("Lampa", "v poveloch"),
    ("R2", "len písmená"), ("Nabu", "počúva hlasová jednotka")])
def test_zle_meno_povie_preco_a_spravcu_nevyrusi(beh, meno, preco):
    async def skuska(ha, domov):
        ha.pridaj("fan.vzor_vetrak", "Orion")                              # v profile nie je, pozná ho len Home Assistant
        veta = rec(await povedz(ha, "", zamer=MENO, meno=meno))
        assert "Toto meno použiť nemôžem." in veta and preco in veta
        assert ziadosti(ha) == [] and domov.meno._ziadost is None          # ďalšia žiadosť môže prísť hneď
    beh(skuska)


@pytest.mark.parametrize("meno", ["{{Iris}}", "Iris\nZora", "Iris\tZora", "Iris  Zora"])
def test_znacky_a_novy_riadok_sa_z_mena_neodstrania_ale_odmietnu(beh, meno):
    async def skuska(ha, domov):
        veta = rec(await povedz(ha, "", zamer=MENO, meno=meno))
        assert "Toto meno použiť nemôžem." in veta and "len písmená" in veta
        assert ziadosti(ha) == [] and domov.meno._ziadost is None
    beh(skuska)


def test_meno_zariadenia_bez_stavu_sa_odmietne(beh):
    async def skuska(ha, domov):
        ha.pridaj("fan.vzor_vetrak", "Ventilátor")
        ha.register["fan.vzor_vetrak"].polia["name"] = "Orion"            # premenované v registri a práve chýba
        ha.stavy.pop("fan.vzor_vetrak")
        ha.register["light.vzor_vypnute"] = ph.Entita("light.vzor_vypnute", original_name="Vega")
        ha.zariadenia["pristroj"] = ph.Zariadenie(id="pristroj", name="Altair", name_by_user="Nova", area_id=None)
        for meno in ("Orion", "Vega", "Altair", "Nova"):
            assert cn.posud_meno({"meno": meno})["chyba"] == ""             # profil ich nepozná, len Home Assistant
            veta = rec(await povedz(ha, "", zamer=MENO, meno=meno))
            assert "Toto meno použiť nemôžem." in veta and "alebo miestnosť v dome" in veta, meno
        assert ziadosti(ha) == []
    beh(skuska)


def test_kym_sa_potvrdene_meno_zapisuje_dalsie_ziadat_nemozno(beh):
    async def skuska(ha, domov):
        await povedz(ha, "", zamer=MENO, meno="Iris")
        await tukni(ha, tlacidlo(ziadosti(ha)[0], "Potvrdiť"))
        for sloty in ({"meno": "Zora"}, {}):
            assert "práve sa zapisuje" in rec(await povedz(ha, "", zamer=MENO, **sloty))
        await ha.dokonci()
        assert len(ziadosti(ha)) == 1 and domov.meno.zmena["meno"] == "Iris" and domov.meno._ziadost is None
        await domov.meno.hotovo(domov.meno.zmena["id"], True, "")
        assert "Meno Zora musí potvrdiť správca" in rec(await povedz(ha, "", zamer=MENO, meno="Zora"))
    beh(skuska)


def test_potvrdene_meno_sa_ulozi_hned_a_az_potom_ohlasi(beh):
    async def skuska(ha, domov):
        ulozene = []

        async def uloz(udaje):
            ulozene.append((udaje, [o["text"] for o in ha.oznamy]))
        # Odložený zápis by pád Home Assistanta nestihol, preto sa tu stratí.
        domov.meno._sklad = SimpleNamespace(async_delay_save=lambda *a: None, async_save=uloz)
        await povedz(ha, "", zamer=MENO, meno="Iris")
        await tukni(ha, tlacidlo(ziadosti(ha)[0], "Potvrdiť"))
        [(udaje, dovtedy)] = ulozene
        assert udaje["zmena"]["meno"] == "Iris" and not any("Potvrdené" in t for t in dovtedy)
        assert "Potvrdené: Iris." in ha.oznamy[-1]["text"]
    beh(skuska)


def test_bez_telefonu_spravcu_a_bez_mozgu_to_dom_povie(beh):
    async def bez_mozgu(ha, domov):
        assert "stroj mozog neodpovedá" in rec(await povedz(ha, "", zamer=MENO, meno="Iris"))
        assert domov.meno._ziadost is None and ziadosti(ha) == []

    async def bez_telefonu(ha, domov):
        ha.data["mobile_app"]["config_entries"].clear()
        assert "žiadny správca nemá" in rec(await povedz(ha, "", zamer=MENO, meno="Iris"))

    async def nedorucene(ha, domov):
        ha.pokazene.add("push")
        assert "nepodarilo poslať" in rec(await povedz(ha, "", zamer=MENO, meno="Iris"))
        assert domov.meno._ziadost is None
    beh(bez_mozgu, mozog=False)
    beh(bez_telefonu)
    beh(nedorucene)


def test_terajsie_meno_nic_neziada(beh):
    async def skuska(ha, domov):
        assert rec(await povedz(ha, "", zamer=MENO, meno="Kardea")).startswith("To meno už mám.") and ziadosti(ha) == []
    beh(skuska)


# --- „vyber si meno sama“ --------------------------------------------------------------------------------------

def test_bez_uctu_ai_vyberie_jedno_zo_zoznamu(beh):
    async def skuska(ha, domov):
        assert "Návrh príde správcovi" in rec(await povedz(ha, "", zamer=MENO))
        await ha.dokonci()
        (o,) = ziadosti(ha)
        (meno,) = [m for m in kardea_domacnost.MENA_NA_VYBER if f"nové meno: {m}." in o["text"]]
        assert ha.k_ai == [] and [a["title"] for a in o["actions"]] == ["Potvrdiť", "Zamietnuť"]
        await tukni(ha, tlacidlo(o, "Potvrdiť"))
        assert (domov.meno.zmena["meno"], domov.meno.zmena["vybrala_sama"]) == (meno, True)
    beh(skuska, bez_uctu=True)


def test_s_uctom_ai_navrhne_tri_a_spravca_vyberie_jedno(beh):
    async def skuska(ha, domov):
        await povedz(ha, "", zamer=MENO)
        await ha.dokonci()
        (o,) = ziadosti(ha)
        assert [a["title"] for a in o["actions"]] == ["Violeta", "Ofélia", "Sibyla"]        # Jana býva doma, tá vypadla
        assert all(a["authenticationRequired"] for a in o["actions"]) and "zatiaľ nie" in o["text"]
        await tukni(ha, tlacidlo(o, "Ofélia"))
        assert domov.meno.zmena["meno"] == "Ofélia" and domov.meno.zmena["vybrala_sama"]
        assert "Jana" not in ha.k_ai[0][0] and "tri" in ha.k_ai[0][0]
    beh(skuska, zmeny=ai("Tu sú: Violeta, Jana, Ofélia, Sibyla."))


def test_ios_ponukne_aj_zamietnut(beh):
    async def skuska(ha, domov):
        ha.data["mobile_app"]["config_entries"]["telefon-jana"].data["os_name"] = "iOS"
        await povedz(ha, "", zamer=MENO)
        await ha.dokonci()
        assert [a["title"] for a in ziadosti(ha)[0]["actions"]] == ["Violeta", "Ofélia", "Sibyla", "Zamietnuť"]
    beh(skuska, zmeny=ai("Violeta, Ofélia, Sibyla"))


@pytest.mark.parametrize("odpoved", [RuntimeError("výpadok"), "Prepáčte, to neviem!"])
def test_ked_ai_neodpovie_pouziju_sa_zabudovane_mena(beh, odpoved):
    async def skuska(ha, domov):
        await povedz(ha, "", zamer=MENO)
        await ha.dokonci()
        mena = [a["title"] for a in ziadosti(ha)[0]["actions"]]
        assert len(mena) == 3 and set(mena) <= set(kardea_domacnost.MENA_NA_VYBER)
    beh(skuska, zmeny=ai(odpoved))


def test_neuspesny_vyber_sa_povie_a_uvolni_miesto(beh):
    async def skuska(ha, domov):
        await povedz(ha, "", odkial=ha.obyvacka, zamer=MENO)
        await ha.dokonci()
        assert ha.povedane and "mozog neodpovedá" in ha.povedane[-1][1] and domov.meno._ziadost is None
    beh(skuska, mozog=False)


# --- „ako sa voláš?“ ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("zapnute, meno, veta", [
    (None, "Iris", "Hlasovú jednotku v dome nemám."),
    ([], "Iris", "neviem zistiť"),
    (["Okay Nabu"], "Iris", "Na meno Iris hlasová jednotka zatiaľ nepočúva, nemá preň model. Teraz počúva na „Okay Nabu“."),
    (["Okay Nabu", "Hey Jarvis"], "Iris", "Teraz počúva na „Okay Nabu“ a „Hey Jarvis“."),
    (["Hej Iris"], "Iris", "Hlasová jednotka počúva na „Hej Iris“.")])
def test_ako_sa_volas_povie_na_co_jednotka_naozaj_pocuva(beh, zapnute, meno, veta):
    async def skuska(ha, domov):
        if zapnute is not None:
            jednotka(ha, *zapnute, ponuka=("Okay Nabu", "Hey Jarvis", "Hej Iris"))
        odpoved = rec(await povedz(ha, "", zamer=AKO, meno=meno, sama="nie"))
        assert odpoved.startswith(f"Volám sa {meno}. ") and veta in odpoved and "sama" not in odpoved
        assert "Meno som si vybrala sama." in rec(await povedz(ha, "", zamer=AKO, meno=meno, sama="ano"))
    beh(skuska)


def test_jednotka_ktora_este_nabieha_nic_nepokazi(beh):
    async def skuska(ha, domov):
        jednotka(ha, "Okay Nabu", pokazena=True)
        assert "neviem zistiť" in rec(await povedz(ha, "", zamer=AKO, meno="Iris"))
    beh(skuska)


# --- stroj mozog ---------------------------------------------------------------------------------------------------

def test_potvrdene_meno_prezije_restart_a_mozog_si_ho_vyzdvihne(beh):
    ha = domacnost()
    ha.sklad["redimo_domov_meno"] = {"zmena": {"id": "a1", "meno": "Iris", "vybrala_sama": False}}

    async def skuska(ha, domov):
        prikazy = {f.__name__: f for f in ha.prikazy}
        von = []
        spojenie = SimpleNamespace(send_result=lambda _id, x=None: von.append(x))
        prikazy["_ws_meno"](ha, spojenie, {"id": 1})
        await prikazy["_ws_nove"](ha, spojenie, {"id": 2})
        assert von[0]["zmena"]["meno"] == "Iris" and von[1]["meno"] is True
        assert "Správca už potvrdil nové meno, Iris" in rec(await povedz(ha, "", zamer=AKO, meno="Kardea"))
        await prikazy["_ws_hotovo"](ha, spojenie, {"id": 3, "zmena": "a1", "ok": False, "caka": True, "veta": "Čakám."})
        assert domov.meno.zmena["id"] == "a1" and ha.oznamy[-1]["text"] == "Čakám."
        await prikazy["_ws_hotovo"](ha, spojenie, {"id": 4, "zmena": "a1", "ok": False, "veta": "Meno ostáva, aké bolo."})
        assert domov.meno.zmena is None and ha.oznamy[-1]["text"] == "Meno ostáva, aké bolo."
    beh(skuska, ha=ha)


def test_posudok_pozna_len_platny_profil(beh):
    d = json.loads((beh.cesta / "domacnost.json").read_text(encoding="utf-8"))
    (beh.cesta / "domacnost.json").write_text(json.dumps({**d, "verzia": 7}), encoding="utf-8")
    with pytest.raises(cn.ChybaSiete, match="nie je platný"):
        cn.posud_meno({"meno": "Iris"})
    (beh.cesta / "domacnost.json").write_text(json.dumps(d), encoding="utf-8")
    assert cn.posud_meno({"meno": "Iris"}) == {"teraz": "Kardea", "chyba": ""}
    assert "prázdne" in cn.posud_meno({"meno": ["Iris"]})["chyba"]
