"""Členovia a domáca skupina v aplikácii Home Assistant: od formulára cez telefón po podpísanú listinu a práva účtu.

Skutočná je integrácia, kniha členov nad SQLite zo skutočnej schémy aj podpisovač. Falošný je len Home Assistant z pomoc_ha.py
a spojenie medzi nimi. Domácnosť je vymyslená a nemá sieť domácností ani vlastnú internetovú adresu.
"""
import asyncio
import importlib
import json
import re
import secrets
import sys
from types import SimpleNamespace

import pytest

import test_siet_sklad as tss
from test_siet_clenstvo import Zariadenie, odmietne
from test_siet_zapis import RA, h32

import kardea_kanal as kanal
from testy import pomoc_ha as ph
from testy.pomoc_ha import Kontext
from testy.test_ha_dnes import METEO, NASTAVENIE, RODINA, Zdroje, opytaj
from testy.test_ha_straz import JANA, PETER, VCHOD, domacnost, nastavenie, povedz, spusti, tukni, znacka, ziadosti_v_telefone
from siet import clenovia as cn
from siet import clenstvo as cl
from siet import podpisovac as po
from siet import skupina as sk
from siet.zapis import ChybaSiete

EMA, MOZOG_TOKEN = "ucet-ema", "ucet-jana-mozog"
SCHEMA = "\n".join((RA / "schema" / s).read_text(encoding="utf-8") for s in ("004_skupina.sql", "006_clenovia.sql"))
IZBY = {"vzor_obyvacka": {"id": "obyvacka", "nazov": "Obývačka", "hovori": True},
        "vzor_detska": {"id": "detska", "nazov": "Detská izba", "hovori": False}}
LUDIA = [{"id": o, "meno": o.capitalize(), "entita": f"person.{o}", "vlastnik": o == "jana"} for o in ("jana", "peter", "ema")]
LAMPA_EMY, BUDIK_EMY = "light.vzor_ema", "input_datetime.redimo_domov_budik_cas_detska"


class Profil:
    nazov = "Vzorová domácnosť"
    osoby = tuple(SimpleNamespace(id=i, meno=i.capitalize(), rola=r) for i, r in (
        ("jana", "vlastnik"), ("peter", "dospely"), ("ema", "dieta"), ("hugo", "host")))

    def vlastnici(self):
        return self.osoby[:1]

    def osoba(self, id):
        return next(o for o in self.osoby if o.id == id)


def cas(posun=0, dni=0):
    return cl.posun(ph.HODINY["teraz"][:19] + "Z", cl.timedelta(seconds=posun, days=dni))


class Mozog:
    """Stroj mozog a jeho spojenie: na každú otázku odpovie hneď, tými istými správami ako cez WebSocket."""

    def __init__(self, tajne=b"tajomstvo kluc domu", db=None):
        self.kluce = po.KluceDomu(h32(tajne.decode()))
        self.db = db or kanal.Ulozisko(tss.Sqlite())
        self.j = sk.Jadro(self.db, None, None, teraz=lambda: sk._datum(cas()))
        sk.urci_uzol(self.j)
        self.siet, self.oznamene = False, []                                    # dom bez siete domácností
        self.k = cn.Kniha(self.j, self._podpisovac, {m["id"]: m["nazov"] for m in IZBY.values()}, Profil.nazov,
                          siet=lambda: self.siet, oznam=self.oznamene.append)
        self.s, self.zije, self.vety, self.subscriptions = cn.Sluzba(self.k, None), True, [], {}
        self.user, self.refresh_token_id = SimpleNamespace(id=JANA), MOZOG_TOKEN

    def _podpisovac(self, prikaz, **polia):
        return {"kluc_domu": lambda cislo: {"verejny": self.kluce.verejny(cislo)},
                "podpis_domu": lambda cislo, vyzva: {"sig": self.kluce.podpis(cislo, vyzva)}}[prikaz](**polia)

    def zaloz(self, *odpovede):
        """Založenie v konzole; človek prepíše poslednú skupinu kódu, ktorý videl na obrazovke."""
        videl, odpovede = [], list(odpovede)
        cn.zaloz_v_konzole(self.k, Profil(), videl.append, lambda _: odpovede.pop(0) if odpovede else self.kod(videl)[-4:])
        self.vety += videl
        return self.kod(videl)

    @staticmethod
    def kod(videl):
        return next(m[0] for v in reversed(videl) if (m := re.search(r"(?:[0-9A-Z]{4} ){13}[0-9A-Z]{4}", v)))

    def clen(self, profil):
        return next(o for o, u in self.k.ucty().items() if u["profil"] == profil)

    @property
    def stav(self):
        return self.j.domacnost().stav

    # --- spojenie ---

    def pripoj(self, ha, modul):
        self.ha, self.modul = ha, modul
        modul.clenovia._ws_pripoj(ha, self, {"id": 1, "snimka": self.k.snimka()})

    def send_result(self, _id):
        pass

    def send_error(self, _id, kod, text):
        self.vety.append(text)

    def send_message(self, m):
        if not self.zije:
            return
        odpoved = json.loads(json.dumps(self.s.vybav(json.loads(json.dumps(m["event"])))))
        self.modul.clenovia._ws_odpoved(self.ha, self, {"id": 2, "cislo": m["event"]["cislo"], **odpoved})

    async def tik(self):
        async def posli(typ, **polia):
            {"clenovia_zmena": self.modul.clenovia._ws_zmena, "clenovia_ziadost": self.modul.clenovia._ws_ziadost}[typ](
                self.ha, self, {"id": 3, **json.loads(json.dumps(polia))})
        self.s._zapis_stav = lambda spojene: None
        await self.s._tik(posli)
        await self.ha.dokonci()


def dom():
    ha = domacnost()
    ha.izba("vzor_detska", "Detská")
    ha.ucet(JANA, "Jana", "system-admin", vlastnik=True)
    ha.pouzivatelia[JANA].refresh_tokens[MOZOG_TOKEN] = SimpleNamespace(id=MOZOG_TOKEN)
    ha.telefon("jana", JANA, "device_tracker.vzor_jana")
    ha.telefon("peter", PETER, "device_tracker.vzor_peter")
    ha.telefon("ema", EMA, "device_tracker.vzor_ema")
    ha.pridaj(LAMPA_EMY, "Lampa Ema", oblast="vzor_detska")
    ha.pridaj("lock.vzor_ema", "Zámok detská", "locked", oblast="vzor_detska")
    ha.pridaj("camera.vzor_ema", "Kamera detská", "idle", oblast="vzor_detska")
    ha.pridaj("climate.vzor_ema", "Kúrenie detská", "heat", oblast="vzor_detska", max_temp=30, temperature_unit="°C")
    ha.pridaj(BUDIK_EMY, "Budík detská", "07:00:00")
    ha.pridaj(BUDIK_EMY + "_druhy", "Budík detská, druhý", "00:00:00")
    ha.pridaj("input_datetime.redimo_domov_budik_cas_obyvacka", "Budík obývačka", "07:00:00")
    ha.stav("light.vzor_a", "off", friendly_name="Lampa")
    ha.register["light.vzor_a"].polia["area_id"] = "vzor_obyvacka"
    return ha


def beh(monkeypatch, praca, ha=None, mozog=None, zalozena=True, zmeny=None):
    """Integrácia spojená s mozgom. praca(ha, domov, mozog)"""
    async def cele():
        h, m, modul = ha or dom(), mozog or Mozog(), ph.integracia(monkeypatch, **(zmeny or {}))
        importlib.import_module(modul.__name__ + ".config_flow")
        if zalozena and m.j.ja is None:
            m.zaloz()
        domov = await spusti(h, modul, nastavenie("zamky", ludia=LUDIA, miestnosti=IZBY))
        m.pripoj(h, modul)
        await h.dokonci()
        await praca(h, domov, m)
        await h.dokonci()
    asyncio.run(cele())


@pytest.fixture(autouse=True)
def schema(monkeypatch):
    monkeypatch.setattr(tss, "SCHEMA", SCHEMA)
    monkeypatch.setitem(ph.HODINY, "teraz", ph.HODINY["teraz"])


# --- človek pred formulárom ------------------------------------------------------------------------------------


class Formular:
    """Človek prihlásený účtom `ucet` v nastaveniach integrácie."""

    def __init__(self, ha, domov, ucet=JANA):
        self.ha = ha
        self.tok = sys.modules[type(domov).__module__ + ".config_flow"].Nastavenia()
        self.tok.hass = ha
        ph.ZIADOST_HTTP.set({"hass_user": SimpleNamespace(id=ucet)})

    async def krok(self, meno, udaje=None):
        v = await getattr(self.tok, "async_step_" + meno)(udaje)
        await self.ha.dokonci() if v["type"] != "progress" else None
        return v

    async def koniec(self):
        """Čo formulár povie po odpovedi z telefónu."""
        v = await self.tok.async_step_potvrdenie()
        assert v["type"] == "progress_done"
        return (await self.tok.async_step_hotovo())["description_placeholders"]["veta"]


async def potvrd(ha, telefon="telefon-jana", ucet=JANA, ano=True):
    await tukni(ha, znacka(ha, ano, telefon=telefon), ucet)
    await ha.dokonci()


async def zmen(ha, domov, krok, udaje=None, osoba=None, telefon="telefon-jana"):
    """Celá zmena: formulár, potvrdenie na telefóne Jany a výsledok."""
    f = Formular(ha, domov)
    f.tok._osoba = osoba
    v = await f.krok(krok, udaje)
    assert v["type"] == "progress", v
    await potvrd(ha, telefon)
    return await f.koniec()


def skupiny(ha, ucet):
    return [g.id for g in ha.pouzivatelia[ucet].groups]


# --- založenie v konzole ---------------------------------------------------------------------------------------------


def test_zalozenie_v_konzole_zapise_ludi_z_profilu_a_kod_nikde_neostane():
    m = Mozog()
    kod = m.zaloz("ZLE1")                                                       # preklep pri odpise sa skúša znova
    assert m.db.conn.ozivene == 1                       # odpisovať smie aj dlhšie, než databáza drží tiché spojenie
    s, mena = m.stav, {u["meno"]: o for o, u in m.k.ucty().items()}
    assert {k: s.clenovia[o].zaznam["uloha"] for k, o in mena.items()} == {"Jana": "vlastnik", "Peter": "dospely", "Ema": "dieta"}
    assert s.zakladatel == mena["Jana"] and s.adresa is None and {k.adresa for k in s.kluce.values()} == {None}
    assert "nesedí" in " ".join(m.vety) and m.vety[-1].startswith("\033[2J")     # kód z obrazovky zmizne
    ulozene = json.dumps([m.db.riadky(f"SELECT * FROM {t}") for t in ("skupina_listiny", "skupina_nastavenie", "clenovia_ucty")])
    assert kod[-9:] not in ulozene and kod.replace(" ", "") not in ulozene
    assert m.j.nastavenie("osoby") == {"jana": mena["Jana"], "peter": mena["Peter"], "ema": mena["Ema"]}
    odmietne("domacnost", cn.zaloz_v_konzole, m.k, Profil())
    odmietne("odpis", cn.zaloz_v_konzole, Mozog().k, Profil(), lambda _: None, lambda _: "ZLE1")


def test_obnovovaci_kod_vrati_pristup_na_novom_pocitaci():
    """Zhorel počítač aj telefón: z kópie listín a papierového kódu vznikne nový kľúč domu a dom si zapamätá nový telefón."""
    m = Mozog()
    kod = m.zaloz()
    jana = m.clen("jana")
    m.k._uloz_ucty({jana: {"ucet": JANA, "telefony": ["cislo-stary"]}})
    novy = Mozog(b"iny trezor", m.db)
    m.db.zmen("DELETE FROM skupina_nastavenie WHERE meno='uzol'")               # nový počítač má nový kód uzla
    sk.urci_uzol(novy.j)
    odmietne("kluc", novy.k.podpis, jana, bytes(32))                            # kľúče domu ostali v starom trezore
    odmietne("uzol", novy.k.navrhni, jana, "odober", {"osoba": m.clen("peter")})
    novy.j.nastav("obnovena", {"od": cas(), "do": cas(dni=1)})
    ziadost = sk.pripomen_umiestnenie(novy.j)
    assert m.k.ma_kluce() and not novy.k.ma_kluce() and novy.k.cakaju() == []   # márne by sa v telefóne nepotvrdzovalo
    videl = []
    cn.obnov_v_konzole(novy.k, videl.append, lambda _: Mozog.kod(videl)[-4:], lambda _: kod)
    assert (novy.k.ucty()[jana]["ucet"], novy.k.ucty()[jana]["telefony"]) == (JANA, []) and m.db.conn.ozivene == 2
    odmietne("kod", cn.obnov_v_konzole, novy.k, videl.append, lambda _: "", lambda _: kod)      # platil raz
    odmietne("kod", cn.obnov_v_konzole, novy.k, videl.append, lambda _: "", lambda _: "NIE KOD")
    # Ostatné domy uznajú nový počítač, až keď ho správca potvrdí: žiadosť pripraví domáca skupina.
    assert novy.k.ma_kluce() and [z["id"] for z in novy.k.cakaju()] == [ziadost] and novy.k.cakaju()[0]["osoby"] == [jana]
    novy.k.potvrd(ziadost, jana, "cislo-novy")
    assert novy.j.domacnost().bezi_tu() and novy.k.ucty()[jana]["telefony"] == ["cislo-novy"]
    assert cl.Domacnost(novy.j.domacnost().listiny).stav == novy.stav           # druhý dom si to overí sám


# --- potvrdenie v telefóne ----------------------------------------------------------------------------------------------


def test_clena_prida_az_potvrdenie_na_telefone_spravcu(monkeypatch):
    async def skuska(ha, domov, mozog):
        ha.telefon("anna", "ucet-anna", "device_tracker.vzor_anna")
        f, pred = Formular(ha, domov), len(mozog.j.domacnost().listiny)
        assert (await f.krok("init"))["type"] == "menu"
        v = await f.krok("clenovia", {"clen": "novy"})
        assert [o["value"] for o in v["data_schema"].schema["kto"]["options"]] == ["person.anna"]       # ostatní už členmi sú
        v = await f.krok("pridat", {"kto": "person.anna", "uloha": "host", "do": "2026-01-09 12:00:00"})
        assert v["type"] == "progress" and "Pridať člena Anna: hosť, do 09. 01. 2026" in v["description_placeholders"]["veta"]
        z, = ziadosti_v_telefone(ha)
        assert "Pridať člena Anna: hosť" in z["text"] and "Platí 5 minút" in z["text"] and "zapamätá" in z["text"]
        assert z["visibility"] == "secret" and z["actions"][0]["authenticationRequired"] and z["timeout"] == 300
        assert not any(o["komu"] != "telefon-jana" for o in ha.oznamy)
        assert len(mozog.j.domacnost().listiny) == pred and skupiny(ha, "ucet-anna") == ["system-users"]        # ešte nič
        await potvrd(ha)
        assert "Hotovo. Pridať člena Anna" in await f.koniec()
        anna = next(c for c in domov.clenovia.clenovia() if c["meno"] == "Anna")
        assert mozog.stav.uloha(anna["osoba"], cas()) == "host" and anna["ucet"] == "ucet-anna"
        assert mozog.k.ucty()[mozog.clen("jana")]["telefony"] == ["cislo-telefon-jana"]                 # telefón si zapamätal
        u = ha.pouzivatelia["ucet-anna"]                                        # práva sa zúžia hneď, prihlásená ostane
        assert skupiny(ha, u.id) == [f"redimo_domov_{anna['osoba']}"] and len(u.refresh_tokens) == 1
    beh(monkeypatch, skuska)


def test_cudzi_telefon_ani_spolocny_tablet_nepotvrdi_nic(monkeypatch):
    async def skuska(ha, domov, mozog):
        await zmen(ha, domov, "pozastavit", osoba=mozog.clen("ema"))            # prvé potvrdenie: dom pozná Janin telefón
        ha.zariadenie_app("tablet-na-stene", JANA)                              # tablet prihlásený účtom správcu
        ha.oznamy.clear()
        f = Formular(ha, domov)
        f.tok._osoba = peter = mozog.clen("peter")
        await f.krok("odobrat")
        assert {o["komu"] for o in ha.oznamy} == {"telefon-jana"}               # zlodej s tabletom sa o žiadosti ani nedozvie
        ano = znacka(ha)
        await tukni(ha, ano, PETER)                                             # správna značka z cudzieho účtu
        await tukni(ha, "REDIMO_DOMOV_" + "0" * 32, JANA)
        assert peter in mozog.stav.clenovia
        odmietne("telefon", mozog.k.potvrd, next(iter(mozog.k._navrhy)), mozog.clen("jana"), "cislo-tablet-na-stene")
        odmietne("kto", mozog.k.potvrd, next(iter(mozog.k._navrhy)), peter, "cislo-telefon-peter")
        await tukni(ha, ano, JANA)
        assert peter not in mozog.stav.clenovia
        listin = len(mozog.j.domacnost().listiny)
        await tukni(ha, ano, JANA)                                              # druhé ťuknutie
        assert len(mozog.j.domacnost().listiny) == listin
    beh(monkeypatch, skuska)


def test_potvrdenie_po_piatich_minutach_a_zamietnutie(monkeypatch):
    async def skuska(ha, domov, mozog):
        peter = mozog.clen("peter")
        for koniec in ("neskoro", "nie"):
            f = Formular(ha, domov)
            f.tok._osoba = peter
            await f.krok("odobrat")
            ano, nie = znacka(ha), znacka(ha, False)
            if koniec == "neskoro":
                await ha.posun(301)
            else:
                await tukni(ha, nie)
            await tukni(ha, ano)
            veta = await f.koniec()
            assert "nič sa nezmenilo" in veta.lower() and peter in mozog.stav.clenovia
            assert ha.oznamy[-1]["text"].startswith("Táto žiadosť už neplatí") and mozog.k._navrhy == {}
    beh(monkeypatch, skuska)


def test_navrh_vyprsi_aj_na_stroji_mozog():
    m = Mozog()
    m.zaloz()
    jana, peter = m.clen("jana"), m.clen("peter")
    n = m.k.navrhni(jana, "odober", {"osoba": peter})
    ph.HODINY["teraz"] = cas(301)
    odmietne("ziadost", m.k.potvrd, n["id"], jana, "t")
    n = m.k.navrhni(jana, "odober", {"osoba": peter})
    m.k.potvrd(n["id"], jana, "t")
    odmietne("ziadost", m.k.potvrd, n["id"], jana, "t")                         # na jeden raz
    dva = [m.k.navrhni(jana, co, {"osoba": m.clen("ema")}) for co in ("odober", "pozastav")]
    m.k.potvrd(dva[0]["id"], jana, "t")
    odmietne("cislo", m.k.potvrd, dva[1]["id"], jana, "t")                      # medzitým pribudla iná zmena


def test_restart_uprostred_ziadosti(monkeypatch):
    ha, mozog = dom(), Mozog()
    ulozene = {}

    async def prva(ha, domov, mozog):
        f = Formular(ha, domov)
        f.tok._osoba = mozog.clen("peter")
        await f.krok("odobrat")
        ulozene["ano"] = znacka(ha)
    beh(monkeypatch, prva, ha, mozog)
    mozog.k._navrhy.clear()                                                     # reštartoval sa Home Assistant aj mozog
    ha.pocuvaju, ha.po_starte = {}, []

    async def druha(ha, domov, mozog):
        await tukni(ha, ulozene["ano"])
        assert mozog.clen("peter") in mozog.stav.clenovia and ha.oznamy[-1]["text"].startswith("Táto žiadosť už neplatí")
        assert "Hotovo" in await zmen(ha, domov, "odobrat", osoba=mozog.clen("peter"))     # a nová žiadosť ide
    beh(monkeypatch, druha, ha, mozog)


def test_mozog_nebezi_prava_platia_dalej_a_zmena_povie_preco(monkeypatch):
    async def skuska(ha, domov, mozog):
        mozog.subscriptions[1]()                                                # spojenie sa prerušilo
        f = Formular(ha, domov)
        f.tok._osoba = mozog.clen("peter")
        v = await f.krok("odobrat")
        assert v["type"] == "abort" and "Stroj mozog neodpovedá" in v["description_placeholders"]["veta"]
        assert ziadosti_v_telefone(ha) == [] and domov.clenovia.smie_ucet(EMA, "citlive") is False
        assert (await domov.stav())["clenovia"] == {"zalozena": True, "spojeny": False, "clenov": 3, "ucet": True,
                                                    "potvrdi": True, "spravcovia_navyse": []}
        assert ha.sklad["redimo_domov_clenovia"]["snimka"]["dom"] == mozog.j.ja         # platia aj po reštarte
    beh(monkeypatch, skuska)


def test_kto_nie_je_spravca_domacnosti_formularom_nikoho_nevyrusi(monkeypatch):
    async def skuska(ha, domov, mozog):
        await ha.auth.async_update_user(ha.pouzivatelia[EMA], group_ids=["system-admin"])       # dieťa je v HA správcom
        for krok in ("init", "clenovia", "pridat", "pozastavit", "skupina", "zalozit", "kod", "telefon", "vydat_kod"):
            f = Formular(ha, domov, EMA)
            f.tok._osoba = mozog.clen("peter")
            v = await f.krok(krok)
            if krok == "init":
                assert v["type"] == "menu" and v["menu_options"] == ["pamat"]
                continue
            assert v["type"] == "abort" and "len správca domácnosti" in v["description_placeholders"]["veta"], krok
        assert ziadosti_v_telefone(ha) == []
        await domov.clenovia.uplatni()
        assert ha.opravy["spravca_navyse"]["translation_placeholders"] == {"mena": EMA}
    beh(monkeypatch, skuska)


def test_posledny_spravca_a_zakladatel_sa_nedaju_odobrat(monkeypatch):
    async def skuska(ha, domov, mozog):
        for krok, udaje in (("odobrat", None), ("pozastavit", None), ("upravit", {"uloha": "dospely"})):
            f = Formular(ha, domov)
            f.tok._osoba = mozog.clen("jana")
            v = await f.krok(krok, udaje)
            veta = v["description_placeholders"].get("veta") or v["description_placeholders"]["chyba"]
            assert "posledný správca" in veta, krok
        assert ziadosti_v_telefone(ha) == []                                    # človek nepotvrdzuje, čo by sa neprijalo
    beh(monkeypatch, skuska)


def test_novy_spravca_prijme_spravu_na_svojom_telefone_a_dostane_zakladatelstvo(monkeypatch):
    async def skuska(ha, domov, mozog):
        peter, jana = mozog.clen("peter"), mozog.clen("jana")
        await zmen(ha, domov, "upravit", {"uloha": "vlastnik"}, peter)
        assert mozog.stav.spravcovia() == {jana} and "Prijať správu" in ziadosti_v_telefone(ha, "telefon-peter")[-1]["text"]
        assert len(ha.pouzivatelia[PETER].refresh_tokens) == 1                  # práva sa nezmenili, odhlasovať ho netreba
        await potvrd(ha, "telefon-peter", PETER)
        assert mozog.stav.spravcovia() == {jana, peter}
        f = Formular(ha, domov, PETER)                                          # kód mení len zakladateľ, iný si ho neodpisuje
        assert (await f.krok("init"))["menu_options"] == ["clenovia", "telefon", "skupina", "pamat"]
        assert "len zakladateľ" in (await f.krok("kod"))["description_placeholders"]["veta"]
        await zmen(ha, domov, "odovzdat", osoba=peter)
        f = Formular(ha, domov, PETER)
        v = await f.krok("init")                                                # prijme ho s novým obnovovacím kódom
        kod = v["description_placeholders"]["kod"]
        v = await f.krok("kod", {"koniec": "ZLE1"})
        assert "nesedí" in v["description_placeholders"]["chyba"]
        assert (await f.krok("kod", {"koniec": kod[-4:]}))["type"] == "progress"
        assert mozog.stav.zakladatel == jana                                    # kým nepotvrdí, nemení sa nič
        await potvrd(ha, "telefon-peter", PETER)
        assert mozog.stav.zakladatel == peter and mozog.stav.obnova == cn._z_kodu(kod).jwk["x"]
        f = Formular(ha, domov, PETER)
        f.tok._osoba = jana
        await f.krok("pozastavit")
        await potvrd(ha, "telefon-peter", PETER)
        assert mozog.stav.spravcovia() == {peter} and mozog.stav.treba_novy_kod
        # Jana mohla kód poznať, preto dom vyzve zakladateľa, kým ho nevymení.
        assert {o["komu"] for o in ha.oznamy if "Vymeňte" in o["text"]} == {"telefon-peter"} and "novy_kod" in ha.opravy
        ha.oznamy.clear()
        f = Formular(ha, domov, PETER)
        kod = (await f.krok("kod"))["description_placeholders"]["kod"]
        await f.krok("kod", {"koniec": kod[-4:]})
        await potvrd(ha, "telefon-peter", PETER)
        assert "novy_kod" not in ha.opravy and not any("Vymeňte" in o["text"] for o in ha.oznamy)
    beh(monkeypatch, skuska)


def test_pristupovy_kluc_nahradi_kluc_domu_a_aplikacia_uz_zan_nepodpise():
    m = Mozog()
    m.zaloz()
    jana, d = m.clen("jana"), m.j.domacnost()
    m.k.podpis(jana, bytes(32))
    prst = Zariadenie(jana, "vzor.example.com")
    for druh, polia in (("umiestnenie", {"uzol": m.j.uzol, "adresa": prst.adresa}),
                        ("kluc", {"osoba": jana, "kluc": prst.kluc, "kod": None})):
        (z, predosla), = d.rad(jana, cas(), (druh, polia))
        d = m.j.prijmi_listiny([cl.zloz(z, predosla, m.k.podpis(jana, cl.vyzva(z, predosla)))])
    with pytest.raises(ChybaSiete, match="vlastný prístupový kľúč"):
        m.k.podpis(jana, bytes(32))
    n = m.k.navrhni(jana, "odober", {"osoba": m.clen("ema")})
    odmietne("kluc", m.k.potvrd, n["id"], jana, "t")
    assert m.clen("ema") in m.stav.clenovia


def test_spojenie_mozgu_odpovie_na_otazku_a_samo_ohlasi_zmenu(tmp_path):
    """Skutočná slučka služby: ohlási sa, odpovie s číslom otázky, zmenu z príkazu pošle sama a po výpadku skúša znova."""
    m = Mozog()
    m.zaloz()
    jana, posta = m.clen("jana"), []
    m.siet = True

    class Spojenie:
        async def __aenter__(self):
            def otazka(cislo, co, **polia):
                return {"id": 1, "type": "event", "event": {"cislo": cislo, "co": co, **polia}}
            self._ws, ema = self, {"osoba": m.clen("ema")}
            self.sprav = [{"id": 1, "type": "result", "success": True, "result": None},
                          otazka(7, "navrh", kto=jana, druh="odober", polia=ema), TimeoutError(),
                          otazka(8, "potvrd", id="x", osoba=jana, telefon="t"),
                          otazka(9, "navrh", kto=jana, druh="pridaj", polia=5), {"id": 9, "type": "result", "success": False}]
            return self

        async def __aexit__(self, *_):
            pass

        async def send(self, text):
            posta.append(json.loads(text))

        async def _prijmi(self, _cas):
            sprava = self.sprav.pop(0)
            if isinstance(sprava, Exception):
                m.j.navrhni("skupina", {"skupina": "nova"}, "Založiť domácu skupinu.")
                raise sprava
            return sprava
    s = cn.Sluzba(m.k, Spojenie, tmp_path / "stav.json")
    s._zapis_stav(False)                                                        # hneď po založení v konzole ešte nevie nič
    assert json.loads((tmp_path / "stav.json").read_text(encoding="utf-8"))["kluce"] is None
    with pytest.raises(ConnectionError):
        asyncio.run(s._spojeny())
    typy = [(p["type"].partition("/")[2], p.get("cislo")) for p in posta]
    assert typy == [("clenovia", None), ("clenovia_odpoved", 7), ("clenovia_zmena", None), ("clenovia_ziadost", None),
                    ("clenovia_odpoved", 8), ("clenovia_odpoved", 9)]
    assert [p["id"] for p in posta] == [1, 2, 3, 4, 5, 6] and [p["ok"] for p in posta if "ok" in p] == [True, False, False]
    assert posta[1]["udaje"]["osoby"] == [jana] and posta[3]["osoby"] == [jana] and "už neplatí" in posta[4]["text"]
    stav = json.loads((tmp_path / "stav.json").read_text(encoding="utf-8"))
    assert stav == {"tep": cas(), "spojene": True, "zalozena": True, "kluce": True, "ucet": False, "telefon": False}
    assert "Jana" not in json.dumps(stav)


# --- práva v Home Assistante -----------------------------------------------------------------------------------------------


def test_dieta_ovlada_len_svoju_izbu_a_o_zamok_ani_nepoziada(monkeypatch):
    async def skuska(ha, domov, mozog):
        ema = mozog.clen("ema")
        assert ha.pouzivatelia[EMA].groups[0].policy == {"entities": {"entity_ids": {}}}        # zatiaľ bez miestností
        await zmen(ha, domov, "upravit", {"uloha": "dieta", "miestnosti": ["detska"]}, ema)
        u = ha.pouzivatelia[EMA]
        assert u.smie(LAMPA_EMY, "control") and u.smie(BUDIK_EMY, "control") and u.smie(BUDIK_EMY + "_druhy", "control")
        assert u.smie("climate.vzor_ema", "read") and not u.smie("climate.vzor_ema", "control")
        assert not any(u.smie(eid, co) for co in ("read", "control") for eid in (
            "light.vzor_a", VCHOD, "camera.vzor_ema", "person.jana", "input_datetime.redimo_domov_budik_cas_obyvacka"))
        assert u.smie("lock.vzor_ema", "read") and not u.smie("lock.vzor_ema", "control")
        ha.oznamy.clear()
        dvere = {"co": {"value": "odomkni"}, "zariadenie": {"value": "predné dvere"}}
        for zamer, sloty in (("Poziadaj", dvere), ("ZavlahaPolej", {})):
            odpoved = ph.Odpoved()
            await ha.zamery["RedimoDomov" + zamer].async_handle(SimpleNamespace(
                slots=sloty, device_id=None, context=Kontext(EMA), create_response=lambda o=odpoved: o))
            assert "nemáte právo" in odpoved.text and ha.oznamy == []                           # rodičov nevyruší
        ha.pridaj("light.vzor_nova", "Nová lampa", oblast="vzor_detska")
        await ha.posun(11)
        assert ha.pouzivatelia[EMA].smie("light.vzor_nova", "control")                          # nové svetlo v jej izbe
    beh(monkeypatch, skuska)


def test_obraz_z_kamery_a_udaje_ludi_vidi_len_kto_na_ne_ma_pravo(monkeypatch):
    """Posledná snímka kamery je entita image, polohu a zvyky ľudí nesú aj zóny, kalendár a snímače z telefónu či z trasy."""
    snimka, kalendar, detsky = "image.vzor_dvere", "calendar.vzor_rodina", "calendar.vzor_ema"
    telefon = ("sensor.vzor_telefon_adresa", "sensor.vzor_telefon_doplnok")
    dennik = "sensor.redimo_domov_samokontrola"                      # prečo dom zhasol, teda aj kedy boli všetci preč
    ludia = ("zone.home", kalendar, dennik, "sensor.vzor_cesta", *telefon)
    pripomienky = "todo.redimo_domov_pamat_pripomienky"

    async def skuska(ha, domov, mozog):
        ha.pridaj(snimka, "Osoba pri dverách", oblast="vzor_detska")
        ha.stav("zone.home", "1", friendly_name="Doma", persons=["person.jana"])
        ha.pridaj(kalendar, "Rodina")
        ha.pridaj(dennik, "Samokontrola")
        ha.pridaj(detsky, "Rozvrh", oblast="vzor_detska")
        ha.pridaj(pripomienky, "Pripomienky domu")                   # nižšie ich nevidí nikto, nikto z nich neovláda celý dom
        for eid, platforma, zariadenie in (("sensor.vzor_cesta", "waze_travel_time", None), (telefon[0], "mobile_app", "z-telefon"),
                                           (telefon[1], "template", "z-telefon")):
            ha.pridaj(eid, eid, "Vzorová 1", zariadenie=zariadenie)
            ha.register[eid].polia["platform"] = platforma
        do = {"do": "2026-01-09 12:00:00"}

        async def vidi(kto, ucet, **uloha):
            await zmen(ha, domov, "upravit", uloha, mozog.clen(kto))
            return {e for e in (snimka, *ludia, detsky, LAMPA_EMY, "weather.vzor", pripomienky)
                    if ha.pouzivatelia[ucet].smie(e, "read")}
        ha.pridaj("weather.vzor", "Počasie")
        assert await vidi("peter", PETER, uloha="technik", **do) == {LAMPA_EMY, "weather.vzor"}
        host = {"uloha": "host", **do}                               # nikdy, ani bez miestností, ani v cudzej izbe
        assert await vidi("peter", PETER, **host) == {LAMPA_EMY, "weather.vzor"}
        assert not any(ha.pouzivatelia[PETER].smie(e, "read") for e in ("person.jana", "device_tracker.vzor_jana"))
        assert await vidi("peter", PETER, **host, miestnosti=["detska"]) == {LAMPA_EMY, "weather.vzor"}
        assert await vidi("peter", PETER, uloha="dospely") >= {*ludia, detsky}
        assert await vidi("peter", PETER, uloha="dospely", miestnosti=["detska"]) == {snimka, detsky, LAMPA_EMY, "weather.vzor"}
        assert await vidi("ema", EMA, uloha="dieta", miestnosti=["detska"]) == {detsky, LAMPA_EMY, "weather.vzor"}
    beh(monkeypatch, skuska)


def test_host_so_vsetkymi_pravami_ludi_stale_nevidi(monkeypatch):
    """Listina mu vie práva jednotlivo pridať. Skupina s celým prístupom by mu však ukázala aj osoby."""
    async def skuska(ha, domov, mozog):
        await zmen(ha, domov, "upravit", {"uloha": "host", "do": "2026-01-09 12:00:00"}, mozog.clen("peter"))
        snimka = json.loads(json.dumps(mozog.k.snimka()))
        c = next(c for c in snimka["clenovia"] if c["osoba"] == mozog.clen("peter"))
        c["smie"].update(dict.fromkeys(("ovladat", "vidiet", "kurenie", "kamery", "budik", "citlive"), True))
        domov.clenovia.prijmi_snimku(snimka)
        await ha.dokonci()
        u = ha.pouzivatelia[PETER]
        assert u.smie(LAMPA_EMY, "control") and skupiny(ha, PETER) != ["system-users"] and not u.smie("person.jana", "read")
    beh(monkeypatch, skuska)


def test_asistent_dietatu_ukaze_len_to_co_smie_a_ostatnym_vsetko(monkeypatch):
    """Zúženie platí len počas povelu toho človeka. Zoznam mien, ktorý si Home Assistant pamätá pre všetkých, sa nezmení."""
    svetla, videl = (LAMPA_EMY, "light.vzor_a"), {}

    async def async_handle(hass, *a, **k):
        videl["ma"] = {e for e in svetla if hass.pytaj(e)}

    async def skuska(ha, domov, mozog):
        await zmen(ha, domov, "upravit", {"uloha": "dieta", "miestnosti": ["detska"]}, mozog.clen("ema"))

        async def vidi(ucet):
            intent = sys.modules["homeassistant.helpers.intent"]
            await intent.async_handle(ha, "conversation", "X", {}, "veta", Kontext(ucet), "sk")
            return videl["ma"]
        assert await vidi(EMA) == {LAMPA_EMY} and await vidi(None) == await vidi(PETER) == set(svetla)
        assert ha.pytaj("light.vzor_a")
    zamery = {**ph._moduly()["homeassistant.helpers.intent"], "async_handle": async_handle}
    beh(monkeypatch, skuska, zmeny={"helpers__intent": zamery})


def test_suhrn_dna_ukaze_kazdemu_len_to_co_smie(monkeypatch):
    """Dieťa svoju izbu, technik ani hosť ľudí nikdy. Hlasová jednotka nevie, kto hovorí, a povie len to, čo dom hovorí nahlas."""
    okna = {"obyvacka": "Okno obývačka", "detska": "Okno detská"}
    vsetko = {*okna.values(), "Zubár", "Doma: Jana", "susedov"}

    async def skuska(ha, domov, mozog):
        for izba, meno in okna.items():
            ha.pridaj(f"binary_sensor.vzor_okno_{izba}", meno, "on", trieda="window", oblast="vzor_" + izba)
        ha.pridaj(RODINA, "Rodina")
        ha.pridaj(METEO, "Domov", "cloudy", temperature=3)
        ha.skript("script.redimo_domov_pamat_hladaj", "Nájdi v pamäti", {"stop": "Hotovo."})
        ha.stav("input_boolean.redimo_domov_dnes", "on", friendly_name="Rozhovor vie o dnešku")
        zdroje, do = Zdroje(ha), {"do": "2026-01-09 12:00:00"}
        zdroje.udalosti = {RODINA: [{"start": "2026-01-02T15:00:00+00:00", "end": "2026-01-02T16:00:00+00:00",
                                     "summary": "Zubár"}]}
        domov.dnes.nastav({**NASTAVENIE, "ludia": NASTAVENIE["ludia"][:1]})

        async def vidi(ucet, kto=None, **uloha):
            if kto:
                await zmen(ha, domov, "upravit", uloha, mozog.clen(kto))
            text = (await opytaj(ha, ucet=ucet))[0]
            assert "Vonku je oblačno" in text and "Dnes je pracovný deň" in text        # to vidí každý
            return {x for x in vsetko if x in text}
        assert await vidi(EMA, "ema", uloha="dieta", miestnosti=["detska"]) == {okna["detska"]}
        assert await vidi(PETER, "peter", uloha="technik", **do) == set(okna.values())
        nahlas = {*okna.values(), "Zubár"}
        assert await vidi(PETER, "peter", uloha="host", **do) == set(okna.values())             # ani spoločný kalendár
        assert await vidi(None) == await vidi("ucet-cudzi") == nahlas
        assert await vidi(PETER, "peter", uloha="dospely") == await vidi(JANA) == vsetko
        await zmen(ha, domov, "pozastavit", osoba=mozog.clen("peter"))
        assert not [x for x in vsetko if x in (await opytaj(ha, ucet=PETER))[0]]
    beh(monkeypatch, skuska)


def test_zruseny_clen_je_hned_odhlaseny_a_jeho_telefon_uz_nic_neposle(monkeypatch):
    async def skuska(ha, domov, mozog):
        u = ha.pouzivatelia[PETER]
        assert u.is_active and len(u.refresh_tokens) == 1 and skupiny(ha, PETER) == ["system-users"]
        await zmen(ha, domov, "odobrat", osoba=mozog.clen("peter"))
        assert not u.is_active and u.refresh_tokens == {} and u.groups == []
        assert "telefon-peter" not in ha.data["mobile_app"]["config_entries"]
        assert not domov.clenovia.smie_ucet(PETER, "vidiet") and domov.clenovia.smie_ucet(JANA, "clenovia")
        assert MOZOG_TOKEN in ha.pouzivatelia[JANA].refresh_tokens
    beh(monkeypatch, skuska)


def test_stroj_mozog_ostane_prihlaseny_aj_v_ucte_ktory_skoncil(monkeypatch):
    """Token stroja mozog patrí tomu, kto dom inštaloval. Keď prestane byť členom, dom nesmie stíchnuť, ani po reštarte."""
    ha, mozog = dom(), Mozog()
    ha.pouzivatelia[PETER].refresh_tokens[MOZOG_TOKEN] = SimpleNamespace(id=MOZOG_TOKEN)
    mozog.user = SimpleNamespace(id=PETER)

    async def prva(ha, domov, mozog):
        await zmen(ha, domov, "odobrat", osoba=mozog.clen("peter"))
        assert ha.pouzivatelia[PETER].is_active and set(ha.pouzivatelia[PETER].refresh_tokens) == {MOZOG_TOKEN}
        assert ha.opravy["ucet_ostal"]["translation_placeholders"] == {"mena": "Peter"}
    beh(monkeypatch, prva, ha, mozog)
    ha.pocuvaju, ha.po_starte = {}, []
    mozog.pripoj = lambda *_: None                      # Home Assistant práva uplatní skôr, než sa mozog ozve

    async def druha(ha, domov, mozog):
        await domov.clenovia.uplatni()
        assert not domov.clenovia.spojeny() and set(ha.pouzivatelia[PETER].refresh_tokens) == {MOZOG_TOKEN}
    beh(monkeypatch, druha, ha, mozog)


def test_ucet_sa_priradi_podla_profilu_alebo_mena_a_zaniknuty_znova(monkeypatch):
    ha = dom()
    ha.stavy["person.ema2"] = ph.Stav("person.ema2", "home", {**ha.stavy["person.ema"].attributes, "device_trackers": []})
    del ha.stavy["person.ema"]                                                  # entita z profilu nesedí, meno áno

    async def skuska(ha, domov, mozog):
        ema = mozog.clen("ema")
        assert {u["profil"]: u["ucet"] for u in mozog.k.ucty().values()} == {"jana": JANA, "peter": PETER, "ema": EMA}
        ha.stavy["person.peter"].attributes["user_id"] = "ucet-utocnika"        # správca HA prehodí osobe účet
        ha.ucet("ucet-utocnika")
        await domov.clenovia.uplatni()
        assert mozog.k.ucty()[mozog.clen("peter")]["ucet"] == PETER              # prepojenie, ktoré platí, sa nemení
        del ha.pouzivatelia[PETER]
        await domov.clenovia.uplatni()
        await ha.dokonci()
        assert mozog.k.ucty()[mozog.clen("peter")]["ucet"] == "ucet-utocnika"
        ha.telefon("anna", "ucet-anna", "device_tracker.vzor_anna")
        await zmen(ha, domov, "zmenit_ucet", {"ucet": "ucet-anna"}, ema)
        assert mozog.k.ucty()[ema]["ucet"] == "ucet-anna" and not ha.pouzivatelia[EMA].is_active       # starý účet skončil
    beh(monkeypatch, skuska, ha)


def test_strateny_telefon_sa_zabudne_aj_s_prihlasenim(monkeypatch):
    async def skuska(ha, domov, mozog):
        jana, peter = mozog.clen("jana"), mozog.clen("peter")
        mozog.k._uloz_ucty({peter: {"telefony": ["cislo-telefon-peter"]}})
        await mozog.tik()
        await zmen(ha, domov, "zabudnut_telefon", osoba=peter)
        assert ha.pouzivatelia[PETER].is_active and ha.pouzivatelia[PETER].refresh_tokens == {}
        assert "telefon-peter" not in ha.data["mobile_app"]["config_entries"]
        # Zakladateľka použila papierový kód v konzole: jej staré zariadenia skončia, prihlásenie stroja mozog nie.
        mozog.k._uloz_ucty({jana: {"telefony": []}})
        await mozog.tik()
        assert set(ha.pouzivatelia[JANA].refresh_tokens) == {MOZOG_TOKEN}
        assert "telefon-jana" not in ha.data["mobile_app"]["config_entries"]
    beh(monkeypatch, skuska)


def test_zmena_ulohy_skonci_prihlasenia_a_pozastaveny_sa_vie_vratit(monkeypatch):
    async def skuska(ha, domov, mozog):
        u, peter = ha.pouzivatelia[PETER], mozog.clen("peter")
        await zmen(ha, domov, "upravit", {"uloha": "host", "do": "2026-01-09 12:00:00"}, peter)
        assert u.is_active and u.refresh_tokens == {} and not u.smie("light.vzor_a", "control") and u.smie("light.vzor_a", "read")
        assert not u.smie("camera.vzor_ema", "read")
        await zmen(ha, domov, "pozastavit", osoba=peter)
        assert not u.is_active and not domov.clenovia.smie_ucet(PETER, "vidiet")
        assert mozog.stav.clenovia[peter].zaznam["stav"] == "pozastavene"
        await zmen(ha, domov, "vratit", osoba=peter)
        assert u.is_active and u.smie("light.vzor_a", "read")
    beh(monkeypatch, skuska)


def test_host_po_konci_platnosti(monkeypatch):
    async def skuska(ha, domov, mozog):
        await zmen(ha, domov, "upravit", {"uloha": "host", "do": "2026-01-02 04:04:05"}, mozog.clen("peter"))
        assert ha.pouzivatelia[PETER].is_active
        ph.HODINY["teraz"] = "2026-01-02T04:04:06+00:00"
        assert not domov.clenovia.smie_ucet(PETER, "vidiet")                    # právo skončí presne, aj keď mozog nebeží
        await ha.posun(3602)
        assert not ha.pouzivatelia[PETER].is_active and "telefon-peter" not in ha.data["mobile_app"]["config_entries"]
        ha.telefon("peter", PETER, "device_tracker.vzor_peter")                 # nový telefón starému hosťovi nepomôže
        ha.pouzivatelia[PETER].is_active = True
        await domov.clenovia.uplatni()
        assert not ha.pouzivatelia[PETER].is_active
    beh(monkeypatch, skuska)


def test_spravca_navyse_sa_ohlasi_a_potvrdena_zmena_mu_spravu_vezme(monkeypatch):
    ha = dom()
    ha.ucet(PETER, "Peter", "system-admin")
    ha.telefon("peter", PETER, "device_tracker.vzor_peter")

    async def skuska(ha, domov, mozog):
        assert skupiny(ha, PETER) == ["system-admin"]                           # prvé prepojenie účet nemení, len upozorní
        assert ha.opravy["spravca_navyse"]["translation_placeholders"] == {"mena": "Peter"}
        await zmen(ha, domov, "upravit", {"uloha": "vlastnik"}, mozog.clen("peter"))       # kým správu neprijme, účtu sa nevezme
        assert skupiny(ha, PETER) == ["system-admin"] and len(ha.pouzivatelia[PETER].refresh_tokens) == 1
        await zmen(ha, domov, "upravit", {"uloha": "dieta", "miestnosti": ["detska"]}, mozog.clen("peter"))
        assert not ha.pouzivatelia[PETER].is_admin and "spravca_navyse" not in ha.opravy
        await zmen(ha, domov, "odobrat", osoba=mozog.clen("ema"))
        assert "ucet_ostal" not in ha.opravy
        # Nový člen, ktorého účet bol správcom, by v otvorenej aplikácii ďalej sledoval celý dom.
        ha.ucet("ucet-anna", "Anna", "system-admin")
        ha.telefon("anna", "ucet-anna", "device_tracker.vzor_anna")
        await zmen(ha, domov, "pridat", {"kto": "person.anna", "uloha": "dieta", "miestnosti": ["detska"]}, "novy")
        assert not ha.pouzivatelia["ucet-anna"].is_admin and ha.pouzivatelia["ucet-anna"].refresh_tokens == {}
    beh(monkeypatch, skuska, ha)


def test_iny_home_assistant_bez_vlastnych_skupin_dieta_len_cita(monkeypatch):
    ha = dom()
    del ha.auth._store

    async def skuska(ha, domov, mozog):
        ha.auth.async_update_user = zapamataj
        await domov.clenovia.uplatni()
        assert ["system-read-only"] in volania and "ciastocne" in ha.opravy
    volania = []

    async def zapamataj(user, is_active=None, group_ids=None):
        volania.append(group_ids)
    ha.auth.async_update_user = zapamataj
    beh(monkeypatch, skuska, ha)


def test_citlive_potvrdi_len_kto_na_to_ma_pravo_aj_podla_clenstva(monkeypatch):
    async def skuska(ha, domov, mozog):
        assert (await povedz(ha, "odomkni", "predné dvere")).text.startswith("Posielam")
        assert {o["komu"] for o in ha.oznamy if "actions" in o} == {"telefon-jana"}     # Peter v profile určený nie je
        ano = znacka(ha)
        await tukni(ha, ano)
        await ha.dokonci()
        assert ("lock.unlock", VCHOD, JANA) in ha.volania
        stav = await domov.stav()                                               # v listinách majú iné čísla než v profile
        assert (stav["potvrdia"], stav["nepotvrdia"]) == (["Jana"], [])
    beh(monkeypatch, skuska)


def test_kazdy_krok_formulara_ma_text_v_oboch_jazykoch():
    zdroj = (ph.ZDROJ / "config_flow.py").read_text(encoding="utf-8")
    texty = [json.loads((ph.ZDROJ / f"translations/{j}.json").read_text(encoding="utf-8")) for j in ("sk", "en")]
    assert texty[0] == texty[1]
    kroky = texty[0]["options"]["step"]
    assert set(re.findall(r'(?:_formular\(|(?<!next_)step_id=)"(\w+)"', zdroj)) - {"potvrdenie"} == set(kroky)
    volby = {v for k in kroky.values() for v in k.get("menu_options", {})}
    assert volby == {v for v in volby if f"async def async_step_{v}(" in zdroj}
    assert set(texty[0]["options"]["progress"]) == {"potvrdenie"} and set(texty[0]["options"]["abort"]) == {"koniec"}
    polia = {p for k in kroky.values() for p in k.get("data", {})}
    assert polia == set(re.findall(r'probatio\.(?:Required|Optional)\(\s*"(\w+)"', zdroj))


# --- domáca skupina ------------------------------------------------------------------------------------------------------------


def test_skupinu_zalozi_formular_a_ziadost_prikazu_pride_sama(monkeypatch):
    async def skuska(ha, domov, mozog):
        f = Formular(ha, domov)
        v = await f.krok("skupina")
        assert v["menu_options"] == ["zalozit", "zadat_kod"]
        assert "nie je v domácej skupine" in v["description_placeholders"]["stav"]
        v = await f.krok("zadat_kod", {"kod": "ABCD-EFGH-JKMN"})
        assert "Sieť domácností ešte nebeží" in v["description_placeholders"]["chyba"]
        v = await f.krok("zalozit")
        assert "Sieť domácností ešte nebeží" in v["description_placeholders"]["veta"] and ziadosti_v_telefone(ha) == []
        mozog.siet = True
        v = await f.krok("zadat_kod", {"kod": "ABCD-EFGH-JKMN"})                # tajomstvo skupiny vznikne až teraz
        assert "práve pripravujem" in v["description_placeholders"]["chyba"] and mozog.oznamene == ["priprav"]
        f = Formular(ha, domov)
        await f.krok("zalozit")
        await ha.posun(301)                                                     # upozornenie vypršalo, žiadosť platí hodinu
        assert "nepotvrdil" in await f.koniec()
        f = Formular(ha, domov)
        assert (await f.krok("skupina"))["menu_options"][-1] == "cakaju"
        assert (await f.krok("cakaju", {"ziadost": mozog.j.ziadosti()[0]["id"]}))["type"] == "progress"
        await potvrd(ha, ano=False)                                             # zamietnutá už nečaká
        assert "zamietnutá" in await f.koniec() and mozog.j.ziadosti() == [] and mozog.stav.skupina is None
        assert "Založiť domácu skupinu" in await zmen(ha, domov, "zalozit")
        assert mozog.stav.skupina and mozog.j.skupina().zlozenie() == [mozog.j.ja]
        assert domov.clenovia.snimka["skupina"]["clen"] and mozog.oznamene == ["priprav", "zosulad"]
        await zmen(ha, domov, "zdielanie", {"zdielat": [p for p in cl.SPOLOCNE | cl.OSOBNE if p not in ("merania", "pamat")]})
        assert mozog.stav.vypnute == {"merania", "pamat"}
        # Cudzí dom, ktorý sa spojil kódom, sa po zamietnutí nesmie pýtať znova.
        mozog.j.nastav("parovanie", {"smer": "vydal", "druh": "dom", "do": cas(dni=1), "kto": "k", "dom": "d_" + "b" * 20})
        mozog.db.zmen("INSERT INTO skupina_ziadosti (id, druh, polia, popis, plati_do) VALUES (%s,%s,%s,%s,%s)", "c" * 32,
                      "dom_skupiny", json.dumps({"domacnost": "d_" + "b" * 20}), "Pridať do skupiny dom Chata.", cas(dni=1))
        await mozog.tik()
        await potvrd(ha, ano=False)
        assert mozog.j.ziadosti() == [] and mozog.j.parovanie() is None
        # bin/domov skupina odid: žiadosť nezačal formulár, do telefónu ju pošle služba členov, a len raz
        mozog.j.navrhni("skupina", {"skupina": None}, "Odísť zo skupiny.")
        ha.oznamy.clear()
        await mozog.tik()
        await mozog.tik()
        assert [z["text"][:16] for z in ziadosti_v_telefone(ha)] == ["Odísť zo skupiny"]
        assert (await Formular(ha, domov).krok("skupina"))["menu_options"][-1] == "cakaju"
        await potvrd(ha)
        assert mozog.stav.skupina is None and mozog.j.ziadosti() == []
    beh(monkeypatch, skuska)


def test_ziadost_pocka_na_prvy_telefon(monkeypatch):
    """Na novom počítači čaká potvrdenie skôr, než sa správca stihne prihlásiť v aplikácii."""
    ha = dom()
    del ha.data["mobile_app"]["config_entries"]["telefon-jana"]

    async def skuska(ha, domov, mozog):
        mozog.siet = True
        mozog.j.navrhni("skupina", {"skupina": "nova"}, "Založiť domácu skupinu.")
        await mozog.tik()
        assert ziadosti_v_telefone(ha) == []
        ha.telefon("jana", JANA, "device_tracker.vzor_jana")
        for _ in range(2):                                                      # druhá zmena v dome ju neopakuje
            ha.udalost("device_registry_updated", {})
            await ha.posun(11)
        assert len(ziadosti_v_telefone(ha)) == 1
        await potvrd(ha)
        assert mozog.stav.skupina
    beh(monkeypatch, skuska, ha)


def test_povel_do_ineho_domu_potvrdi_len_ten_kto_ho_dal(monkeypatch):
    """Dom, kde je človek prihlásený, mu ukáže presne to, čo podpíše. O vykonaní rozhodne cieľový dom."""
    chata = "d_" + "b" * 20

    def povel(mozog, ciel="lock.vchod"):
        p = {"id": secrets.token_hex(16), "osoba": mozog.clen("peter"), "odkial": "telefon", "sluzba": "lock.unlock", "ciel": ciel,
             "udaje": {}, "kedy": cas()}
        mozog.j._vloz_povel("von", chata, p)
        assert mozog.k.povely() == []                                       # kým cieľový dom nepovie, že čaká, telefón mlčí
        mozog.j._prijmi_povel_vysledok(chata, {"id": p["id"], "stav": "telefon", "odpoved": "Čaká."})
        return p

    async def skuska(ha, domov, mozog):
        mozog.j.nastav("byvale", {chata: "Chata"})
        peter, p = mozog.clen("peter"), povel(mozog)
        await mozog.tik()
        await mozog.tik()
        z, = ziadosti_v_telefone(ha, "telefon-peter")
        assert z["text"].startswith("Chata: odomknúť lock.vchod.") and "najviac 2 minúty" in z["text"] and z["timeout"] <= 120
        assert {o["komu"] for o in ha.oznamy} == {"telefon-peter"}
        ano = znacka(ha, telefon="telefon-peter")
        await tukni(ha, ano, JANA)                                          # ani správca nepotvrdí povel, ktorý nedal
        odmietne("kto", mozog.k.potvrd_povel, p["id"], mozog.clen("jana"), "cislo-telefon-jana")
        assert mozog.j.povel(p["id"])["potvrdil"] is None
        await tukni(ha, ano, PETER)
        await ha.dokonci()
        r = mozog.j.povel(p["id"])
        odpoved = json.loads(mozog.db.jeden("SELECT podpis FROM skupina_podpisy WHERE id=%s", r["id"])["podpis"])
        kluc = next(k for k in mozog.stav.kluce.values() if k.osoba == peter)
        assert r["potvrdil"] == peter and cl.over_potvrdenie(
            kluc.verejny, None, sk.zapis.z_b64url(sk.vyzva_na_povel(chata, mozog.j.ja, p)), odpoved)
        assert mozog.k.ucty()[peter]["telefony"] == ["cislo-telefon-peter"]
        texty = [o["text"] for o in ha.oznamy if o["komu"] == "telefon-peter" and o["text"] != "clear_notification"]
        assert "Chata ešte overí vaše právo" in texty[-1] and not any("Hotovo" in x for x in texty)
        assert not any(o["komu"] == "telefon-jana" and "odomknúť" in o["text"] for o in ha.oznamy)

        p = povel(mozog, "lock.garaz")                                      # zamietnutý
        await mozog.tik()
        await tukni(ha, znacka(ha, False, telefon="telefon-peter"), PETER)
        await ha.dokonci()
        assert mozog.j.povel(p["id"])["stav"] == "odmietnuty" and mozog.k.povely() == []
        p = povel(mozog, "lock.sklad")                                      # potvrdený neskoro
        await mozog.tik()
        ano = znacka(ha, telefon="telefon-peter")
        await ha.posun(121)
        await tukni(ha, ano, PETER)
        await ha.dokonci()
        posledny = [o["text"] for o in ha.oznamy if o["text"] != "clear_notification"][-1]
        assert mozog.j.povel(p["id"])["potvrdil"] is None and posledny.startswith("Táto žiadosť už neplatí")
    beh(monkeypatch, skuska)


def test_prikaz_mozgu_prijme_len_od_mozgu(monkeypatch):
    async def skuska(ha, domov, mozog):
        cudzi = SimpleNamespace(subscriptions={}, vety=[], user=SimpleNamespace(id=EMA), refresh_token_id="x",
                                send_error=lambda id, kod, text: cudzi.vety.append(text), send_result=lambda id: None)
        domov_modul = mozog.modul.clenovia
        domov_modul._ws_zmena(ha, cudzi, {"id": 1, "snimka": {"dom": None, "clenovia": []}})
        domov_modul._ws_ziadost(ha, cudzi, {"id": 2, "ziadost": "x", "veta": "Podvrh", "osoby": [mozog.clen("jana")]})
        await ha.dokonci()
        assert len(cudzi.vety) == 2 and domov.clenovia.plati() and ziadosti_v_telefone(ha) == []
    beh(monkeypatch, skuska)
