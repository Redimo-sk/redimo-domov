"""Prirodzený hlas asistentky: čo a kedy odíde z domu a že sa dom bez neho vždy ozve miestnym hlasom.

Falošný účet odpovedá prúdom udalostí tak, ako ho cez bránu modelov vidí Home Assistant. Zvuk je tu text vety, aby sa dalo overiť,
čo naozaj zaznelo a kto to povedal.
"""
import asyncio
import base64
import contextlib
import json
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from testy.pomoc_ha import HomeAssistantError
from testy.test_ha_straz import beh, domacnost
from testy.test_moduly_hlas_svetla import s_prirodzenym

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jadro" / "kardea" / "bin"))
from kardea_brana_config import HLASY  # noqa: E402

KLUC = "vzorovy-kluc-brany"
UCTY = {ucet: {k: h[k] for k in ("cesta", "hlavicky", "telo", "hlasy")} for ucet, h in HLASY.items()}
GOOGLE, MISTRAL = UCTY["GEMINI_API_KEY"], UCTY["MISTRAL_API_KEY"]
PRVY, DRUHY, TRETI = GOOGLE["hlasy"]
VOLBA, MIESTNY = "input_select.redimo_domov_hlas", "miestny"


def wav(zvuk, druh=1, bity=16, rychlost=24000):
    """Hlavička s kúskom navyše, aký medzi ne vkladá ffmpeg."""
    return (struct.pack("<4sI4s4sIHHIIHH", b"RIFF", 0xFFFFFFFF, b"WAVE", b"fmt ", 16, druh, 1, rychlost, rychlost * bity // 8,
                        bity // 8, bity) + b"LIST\x03\x00\x00\x00abc\x00" + b"data\xff\xff\xff\xff" + zvuk)


def udalosti(*zvuky, mistral=False):
    """Prúd, ako ho posiela Google alebo Mistral; medzi tým sú aj riadky, ktoré zvuk nenesú."""
    von = [b": ping", b"event: start", b'data: {"event_type": "interaction.created"}', b""]
    for z in zvuky:
        z = base64.b64encode(z).decode()
        u = {"type": "speech.audio.delta", "audio_data": z} if mistral else {"event_type": "step.delta", "delta": {
            "type": "audio", "data": z, "mime_type": "audio/l16"}}
        von += [b"event: x", b"data: " + json.dumps(u).encode(), b""]
    return b"\n".join([*von, b"data: [DONE]", b"", b""])


def text_a_hlas(telo):
    """Čo sa má povedať a kým, nech má požiadavka tvar ktoréhokoľvek účtu."""
    if "voice_id" in telo:
        return telo["input"], telo["voice_id"]
    return telo["input"][0]["content"][0]["text"], telo["generation_config"]["speech_config"][0]["voice"]


class Ucet:
    """Brána modelov a účet za ňou. `odpoved(telo)` vráti (kód, kúsky odpovede) alebo niečo vyhodí."""

    def __init__(self):
        self.prislo, self.hlavicky, self.odpoved = [], [], self.povie

    @staticmethod
    def povie(telo):
        text, hlas = text_a_hlas(telo)
        data = udalosti(f"{hlas} ".encode(), f"{text}\n".encode())
        return 200, [data[:70], data[70:]]                                      # riadok príde aj rozdelený

    @contextlib.asynccontextmanager
    async def post(self, adresa, json, headers, allow_redirects):
        assert adresa == "http://192.0.2.20:4000" + GOOGLE["cesta"] and allow_redirects is False
        self.prislo.append(json)
        self.hlavicky.append(headers)
        kod, kusy = self.odpoved(json)

        async def prud():
            for k in kusy:
                if isinstance(k, float):
                    await asyncio.sleep(k)
                elif isinstance(k, Exception):
                    raise k
                else:
                    yield k
        yield SimpleNamespace(status=kod, content=SimpleNamespace(iter_any=prud))

    def vety(self):
        return [text_a_hlas(t)[0] for t in self.prislo]


class Dom:
    def __init__(self, ha, modul, domov):
        self.ha, self.tts, self.hlas, self.zmazane = ha, modul.hlas_domu, domov.hlas, []
        self.ucet = ha.siet = Ucet()
        ha.miestny_hlas = lambda veta: wav(f"{MIESTNY} {veta}\n".encode())
        ha.config_entries.litellm = [
            SimpleNamespace(data={"url": "http://192.0.2.99:4000", "api_key": "iny"}, subentries={
                "a": SimpleNamespace(data={"model": "gpt"})}),
            SimpleNamespace(data={"url": "http://192.0.2.20:4000/v1", "api_key": KLUC}, subentries={
                "b": SimpleNamespace(data={"model": "kardea-auto"})})]
        self.entita = self.tts.HlasDomu(domov.hlas)

        async def sluzba(domena, sluzba, data):
            self.zmazane.append(f"{domena}.{sluzba}")
        ha.services.async_call = sluzba

    def vyber(self, hlas, suhlas=True):
        self.hlas.nastav(GOOGLE if suhlas else None)
        self.ha.stav(VOLBA, hlas, options=[MIESTNY, *GOOGLE["hlasy"]])

    async def povedz(self, *kusy, hlas=None):
        """Celá odpoveď tak, ako si ju vypýta Home Assistant. Vráti [(kto, veta)]."""
        async def prud():
            for k in kusy:
                yield k
        volby = {"voice": hlas} if hlas else self.entita.default_options
        o = await self.entita.async_stream_tts_audio(SimpleNamespace(message_gen=prud(), options=volby, language="sk-SK"))
        zvuk = b"".join([z async for z in o.data_gen])
        assert o.extension == "wav" and zvuk.count(b"RIFF") == 1 and zvuk.startswith(self.tts.HLAVICKA)
        return [tuple(v.strip(" ").split(" ", 1)) for v in zvuk[44:].decode().splitlines()]


def skus(monkeypatch, praca, **k):
    async def cele(ha, domov, modul):
        monkeypatch.setattr(modul.hlas_domu, "ZACNI", 0.05)
        monkeypatch.setattr(modul.hlas_domu, "NAJVIAC_CAKAJ", 0.4)
        await praca(Dom(ha, modul, domov))
    beh(monkeypatch, cele, ha=domacnost(), **k)


@pytest.mark.parametrize("stav", ["bez súhlasu", "nevybral", "odvolal", "pomocník zmizol"])
def test_bez_suhlasu_a_bez_vyberu_z_domu_nic_neodide(monkeypatch, stav):
    async def praca(d):
        d.vyber(PRVY, suhlas=stav != "bez súhlasu")
        if stav == "nevybral":
            d.ha.stav(VOLBA, MIESTNY)
        if stav == "odvolal":
            assert (await d.povedz("Dobrý deň."))[0][0] == PRVY
            d.ucet.prislo.clear()
            d.hlas.nastav(None)
            assert (await d.povedz("Dobrý deň.", hlas=PRVY))[0][0] == MIESTNY            # odpoveď, ktorá sa práve pripravovala
        if stav == "pomocník zmizol":
            d.ha.stav(VOLBA, "unavailable")                                              # Home Assistant mu nechá aj možnosti
        assert d.entita.default_options == {"voice": MIESTNY}
        assert await d.povedz("Dobrý deň. ", "Práčka v kúpeľni je hotová. Vyberte ju.") == [
            (MIESTNY, "Dobrý deň. Práčka v kúpeľni je hotová."), (MIESTNY, "Vyberte ju.")]
        assert d.ucet.prislo == []
    skus(monkeypatch, praca)


def test_vybrany_hlas_povie_vety_po_jednej_a_kluc_ide_len_do_hlavicky(monkeypatch, caplog):
    async def praca(d):
        d.vyber(DRUHY)
        assert await d.povedz("Svetlo v obývačke svie", "ti. Áno. Dnes je 25. decembra a vonku", " <smiech> prší.") == [
            (DRUHY, "Svetlo v obývačke svieti."), (DRUHY, "Áno. Dnes je 25. decembra a vonku  smiech  prší.")]
        assert d.ucet.prislo[0]["model"] == GOOGLE["telo"]["model"] and "{" not in json.dumps(d.ucet.vety())
        assert d.ucet.hlavicky[0] == {**GOOGLE["hlavicky"], "Authorization": "Bearer " + KLUC, "x-goog-api-key": KLUC}
        assert KLUC not in json.dumps(d.ucet.prislo) and d.zmazane == []

        def prezradi(telo):
            raise RuntimeError(f"401 {KLUC} {telo}")
        d.ucet.odpoved = prezradi
        assert await d.povedz("Tajná veta.") == [(MIESTNY, "Tajná veta.")]
    skus(monkeypatch, praca)
    assert "RuntimeError" in caplog.text and KLUC not in caplog.text and "Tajná" not in caplog.text


def test_na_poskytovatelovi_nezalezi(monkeypatch):
    """Každý má inú požiadavku, iné mená udalostí aj iný tvar zvuku. Desatinné vzorky sa prevedú na naše."""
    async def praca(d):
        desatinne = wav(struct.pack("<4f", 0, 0.5, -1, 2), 3, 32)
        zvuk = [x async for x in d.tts.vzorky(kusy(desatinne[:-6], desatinne[-6:]))]        # kúsok sa končí uprostred vzorky
        assert b"".join(zvuk) == struct.pack("<4h", 0, 16383, -32767, 32767)
        d.hlas.nastav({**MISTRAL, "cesta": GOOGLE["cesta"]})
        meno, cislo = next(iter(MISTRAL["hlasy"].items()))
        d.ha.stav(VOLBA, meno)
        w = wav(f"{cislo} áno\n".encode())
        d.ucet.odpoved = lambda t: (200, [udalosti(w[:30], w[30:], mistral=True)])
        assert await d.povedz("áno") == [(cislo, "áno")] and text_a_hlas(d.ucet.prislo[0]) == ("áno", cislo)

    async def kusy(*k):
        for x in k:
            yield x
    skus(monkeypatch, praca)


def test_dlha_veta_sa_rozdeli_na_ciarke_aby_zacala_vcas(monkeypatch):
    async def praca(d):
        d.vyber(PRVY)
        dlha = "Zajtra ráno bude vonku asi 2,5 stupňa a slabý dážď, preto si vezmite dáždnik, teplú bundu aj pevné topánky, " \
               "lebo popoludní sa ochladí a na cestách sa môže tvoriť ľad."
        casti = [v for _, v in await d.povedz(dlha)]
        assert len(casti) == 2 and casti[0].endswith("topánky,") and " ".join(casti) == dlha
        assert "".join(v for _, v in await d.povedz("x" * 1000)) == "x" * 1000
    skus(monkeypatch, praca)


CHYBY = {"pomalý": (200, [5.0]), "účet odmietol": (401, []), "prázdny zvuk": (200, [udalosti()]), "prázdna odpoveď": (200, []),
         "bez zvuku": (200, [udalosti(b"")]), "nie je JSON": (200, [b"data: {<html>\n"]),
         "iný tvar zvuku": (200, [udalosti(wav(b"x" * 100, rychlost=8000))]), "bez internetu": (200, [ConnectionError()]),
         "priveľa údajov": (200, [b"x" * (1 << 20)] * 9), "nekonečná hlavička": (200, [udalosti(b"RIFF" + b"\0" * 5000)])}


@pytest.mark.parametrize("co", list(CHYBY))
def test_ked_sa_hlas_neozve_tu_istu_vetu_povie_miestny(monkeypatch, co):
    async def praca(d):
        d.vyber(PRVY)
        d.ucet.odpoved = lambda telo: CHYBY[co]
        assert await d.povedz("Práčka v kúpeľni je hotová. Vyberte bielizeň.") == [
            (MIESTNY, "Práčka v kúpeľni je hotová."), (MIESTNY, "Vyberte bielizeň.")]
        assert len(d.ucet.prislo) == 1 and d.entita.default_options == {"voice": MIESTNY}        # ďalej sa už nečaká
        await d.ha.posun(20)
        assert d.zmazane == ["tts.clear_cache"]                 # miestny zvuk nesmie ostať uložený pod menom vybraného hlasu
        await d.povedz("Ešte niečo.")
        await d.ha.posun(290)
        assert len(d.ucet.prislo) == 1 and len(d.zmazane) == 1
        d.ucet.odpoved = d.ucet.povie
        assert await d.povedz("Už to ide.") == [(PRVY, "Už to ide.")]                             # po piatich minútach to skúsi znova
    skus(monkeypatch, praca)


def test_ked_hlas_uprostred_vety_zmlkne_miestny_ju_povie_cela(monkeypatch):
    """Zvuk sa púšťa hneď, ako príde. Kým hrá, čo už prišlo, je na zvyšok čas; potom vetu zopakuje miestny hlas."""
    async def praca(d):
        d.vyber(PRVY)
        prva, druha = "Prvá veta je dosť dlhá na to, aby chvíľu hrala.", "Druhá príde neskôr."
        hra = b" " * 48000                                                      # sekunda zvuku

        def ucet(cas):
            return lambda t: (200, [udalosti(f"{PRVY} {text_a_hlas(t)[0]}\n".encode(), hra)] if text_a_hlas(t)[0] == prva
                              else [cas, udalosti(f"{PRVY} {druha}\n".encode())])
        d.ucet.odpoved = ucet(0.15)
        assert [k for k, _ in await d.povedz(f"{prva} {druha}")] == [PRVY, PRVY]
        d.ucet.odpoved = ucet(5.0)
        assert await d.povedz(f"{prva} {druha}") == [(PRVY, prva), (MIESTNY, druha)]
        d.hlas.nastav(GOOGLE)
        d.ucet.odpoved = lambda t: (200, [udalosti(f"{PRVY} Práčka\n".encode()), 5.0])
        assert await d.povedz("Práčka je hotová.") == [(PRVY, "Práčka"), (MIESTNY, "Práčka je hotová.")]
    skus(monkeypatch, praca)


def test_model_ktory_sa_rozhovori_sa_utne(monkeypatch):
    async def praca(d):
        monkeypatch.setattr(d.tts, "NAJVIAC_ZVUKU", 2)
        d.vyber(PRVY)
        d.ucet.odpoved = lambda t: (200, [udalosti(b"x" * 48000)] * 20)
        ((zvuk,),) = await d.povedz("Áno.")
        assert 2 * 48000 <= len(zvuk) <= 3 * 48000 and d.entita.default_options == {"voice": PRVY}
    skus(monkeypatch, praca)


def test_ukazka_predstavi_tri_hlasy_a_ktory_nejde_to_prizna(monkeypatch):
    async def praca(d):
        d.vyber(MIESTNY)
        ukazka = s_prirodzenym().povedz("RedimoDomovHlasUkazky")                      # čo naozaj povie modul hlas
        assert [k for k, _ in await d.povedz(ukazka)] == [PRVY, DRUHY, TRETI, MIESTNY, MIESTNY] and d.zmazane == []
        d.ucet.odpoved = lambda t: (500, []) if text_a_hlas(t)[1] == DRUHY else d.ucet.povie(t)
        zaznelo = await d.povedz(ukazka)
        assert [k for k, _ in zaznelo] == [PRVY, MIESTNY, TRETI, MIESTNY, MIESTNY]
        assert zaznelo[1][1] == "Druhý hlas teraz nejde."
        d.vyber(DRUHY)
        assert await d.povedz("Miestny hlas: odteraz hovorím takto.") == [(MIESTNY, "Miestny hlas: odteraz hovorím takto.")]
        d.hlas.nastav(None)
        d.ucet.prislo.clear()
        assert [k for k, _ in await d.povedz(ukazka)] == [MIESTNY] * 5 and d.ucet.prislo == []
    skus(monkeypatch, praca)


def test_ked_nejde_miestny_hlas_skusi_sa_prirodzeny_aj_po_neuspechu(monkeypatch):
    async def praca(d):
        d.vyber(PRVY)
        d.ucet.odpoved = lambda t: CHYBY["bez internetu"]
        await d.povedz("Prvá veta.")

        def nejde(veta):
            raise HomeAssistantError("doplnok nebeží")
        d.ha.miestny_hlas = nejde
        d.ucet.odpoved = d.ucet.povie
        assert await d.povedz("Pozor, tečie voda.", hlas=PRVY) == [(PRVY, "Pozor, tečie voda.")]
        d.hlas.nastav(None)
        with pytest.raises(HomeAssistantError):
            await d.povedz("Bez súhlasu ani v núdzi.")
        d.ha.miestny_hlas = lambda veta: b""
        with pytest.raises(d.tts.ChybaHlasu):
            await d.povedz("Prázdny zvuk nie je hlas.")
        assert d.ucet.vety() == ["Prvá veta.", "Pozor, tečie voda."]
    skus(monkeypatch, praca)


def test_za_den_odide_najviac_tolko_kolko_smie(monkeypatch):
    async def praca(d):
        monkeypatch.setattr(d.tts, "ZA_DEN", 40)
        d.vyber(PRVY)
        assert [k for k, _ in await d.povedz("Táto veta má presne toľkoto znakov.")] == [PRVY]
        assert [k for k, _ in await d.povedz("Táto sa už nezmestí.")] == [MIESTNY]
        assert sum(map(len, d.ucet.vety())) <= 40
    skus(monkeypatch, praca)


def test_nastavenie_prezije_restart_a_nejasne_sa_odmietne(monkeypatch):
    async def praca(d):
        poslane = []
        spojenie = SimpleNamespace(send_result=lambda id, x: poslane.append(x),
                                   send_error=lambda id, kod, text: poslane.append(kod))
        prikaz = next(f for f in d.ha.prikazy if f.__name__ == "_ws_hlas")
        for n in UCTY.values():
            prikaz(d.ha, spojenie, {"id": 1, "nastavenie": n})
            prikaz(d.ha, spojenie, {"id": 2})
            assert poslane == [n, n] and not poslane.clear()
        znova = d.tts.Hlas(d.ha)
        await znova.spusti()
        assert znova.nastavenie == n
        for zle in ({"cesta": "http://192.0.2.1/x"}, {"hlasy": {}}, {"hlasy": {MIESTNY: "x"}}, {"hlasy": {"a": 1}}, {"telo": {}},
                    {"telo": {"a": "{veta}"}}, {"hlavicky": None}, {"navyse": 1}):
            prikaz(d.ha, spojenie, {"id": 3, "nastavenie": {**n, **zle}})
            assert poslane.pop() == "invalid_format" and d.hlas.nastavenie == n, zle
        d.ha.sklad["redimo_domov_hlas"] = {"model": "z inej verzie"}
        stara = d.tts.Hlas(d.ha)
        await stara.spusti()
        assert stara.nastavenie is None and stara.vybrany() == MIESTNY
        d.ha.config_entries.litellm.pop()                                       # brána modelov v Home Assistante nie je
        d.vyber(PRVY)
        assert await d.povedz("Dobrý deň.") == [(MIESTNY, "Dobrý deň.")]
    skus(monkeypatch, praca)


def test_entita_vznikne_so_zaznamom_integracie_a_jej_chyba_nezastavi_ostatne(monkeypatch):
    async def praca(ha, domov, modul):
        pridane, zalozene = [], []

        async def zaloz(zaznam, platformy):
            zalozene.extend(platformy)
        ha.config_entries.async_forward_entry_setups = zaloz
        assert await modul.async_setup_entry(ha, "zaznam") is True and "tts" in zalozene
        await modul.hlas_domu.async_setup_entry(ha, "zaznam", pridane.extend)
        assert [e.entity_id for e in pridane] == ["tts.redimo_domov_hlas"] and pridane[0]._attr_supported_languages == ["sk-SK"]
    beh(monkeypatch, praca)

    async def bez(ha, domov, modul):
        assert modul.hlas_domu is None and domov.hlas is None and domov.vybavenie is not None
        assert await modul.async_setup_entry(ha, "zaznam") is True
    beh(monkeypatch, bez, zmeny={"components__tts": None})
