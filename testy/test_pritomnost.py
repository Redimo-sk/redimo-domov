"""Kto je doma podľa domácej siete: program na stroji mozog, jeho časť v Home Assistante, formulár člena a krok 09-moduly.

Sieť, Home Assistant aj čas sú napodobené. Adresy sú dokumentačné (RFC 5737), MAC sa skladajú až za behu.
"""
import asyncio
import importlib
import ipaddress
import json
import sys
from pathlib import Path
from types import SimpleNamespace

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_domacnost as kd  # noqa: E402
import kardea_navrh_profilu as knp  # noqa: E402
import kardea_pritomnost as kp  # noqa: E402
import test_ha_clenovia as thc  # noqa: E402
from test_krok_moduly import k  # noqa: E402,F401  (fixture kroku 09-moduly)

from rd import suhlasy  # noqa: E402
from rd.kroky import k09_moduly as k09  # noqa: E402
from testy import pomoc_ha as ph  # noqa: E402

SIET = "192.0.2."
BRANA, JANA, PETER = SIET + "1", SIET + "20", SIET + "21"
MINUTA, T0 = 60.0, 1_800_000_000.0
TOKEN = "-".join(("vymysleny", "token"))


def mac(n: int) -> str:
    """Vymyslená, miestne pridelená MAC. V texte testu nie je."""
    return ":".join([f"{2:02x}"] + [f"{n:02x}"] * 5)


class Siet:
    """Domáca sieť: kto na ktorej adrese odpovedá. V tabuľke ARP je ako v jadre len to, na čo sa program v tomto behu pýtal."""

    def __init__(self, zariadenia: dict, brana=BRANA):
        self.zariadenia, self.brana, self.opytane, self._pytal = dict(zariadenia), brana, [], set()

    def trasy(self):
        self._pytal = set()
        return self.brana, [ipaddress.IPv4Network(SIET + "0/24")]

    def opytaj(self, adresy):
        self.opytane.append(list(adresy))
        self._pytal |= set(adresy)

    def cakaj(self):
        pass

    def najdi(self, adresy, hladane_mac):
        riadky = ["IP address       HW type     Flags       HW address            Mask     Device"]
        riadky += [f"{a}  0x1  0x2  {m}  *  eth0" for a, m in self.zariadenia.items() if a in self._pytal]
        riadky += [f"{SIET}250  0x1  0x0  {':'.join(['00'] * 6)}  *  eth0"]          # neodpovedal
        return kp.rozober_arp("\n".join(riadky), adresy, hladane_mac)

    def prehladania(self):
        return [p for p in self.opytane if len(p) > 10]


def vyber(*osoby, od="2026-01-02T03:04:05+00:00"):
    return [{"osoba": o, "ucet": "ucet-" + o, "adresa": a, "od": od, "entita": kp.PREDPONA + o} for o, a in osoby]


def prazdny():
    return {"cas": 0.0, "prehladane": 0.0, "ludia": {}}


def pozri(siet, v, stav, teraz):
    """Jeden beh; vráti {osoba: (stav, dôvod)}."""
    stav["ludia"] = kp.sleduj(v, stav, siet, teraz)
    return {o: (x["stav"], x["dovod"]) for o, x in stav["ludia"].items()}


# --- kto je doma -------------------------------------------------------------------------------------------------------

def test_telefon_je_doma_a_prec_az_po_patnastich_minutach_ticha():
    s, stav, v = Siet({BRANA: mac(1), JANA: mac(2)}), prazdny(), vyber(("o_jana", JANA))
    assert pozri(s, v, stav, T0) == {"o_jana": ("home", "")} and stav["ludia"]["o_jana"]["mac"] == mac(2)
    del s.zariadenia[JANA]                                                     # iPhone zaspal
    assert pozri(s, v, stav, T0 + 14 * MINUTA) == {"o_jana": ("home", "")}
    assert pozri(s, v, stav, T0 + 16 * MINUTA) == {"o_jana": ("not_home", "")}
    assert len(s.prehladania()) == 1                                           # podsieť najviac raz za päť minút
    assert all(a.startswith(SIET) for a in s.prehladania()[0]) and len(s.prehladania()[0]) == 254
    s.zariadenia[JANA] = mac(2)
    assert pozri(s, v, stav, T0 + 17 * MINUTA) == {"o_jana": ("home", "")}


def test_ked_router_mlci_alebo_zmiznu_vsetci_naraz_nikoho_neposle_z_domu():
    s, stav = Siet({BRANA: mac(1), JANA: mac(2), PETER: mac(3)}), prazdny()
    v = vyber(("o_jana", JANA), ("o_peter", PETER))
    pozri(s, v, stav, T0)
    s.zariadenia = {BRANA: mac(1)}                                             # výpadok Wi-Fi, router ide
    assert pozri(s, v, stav, T0 + 16 * MINUTA) == {"o_jana": ("unavailable", "naraz"), "o_peter": ("unavailable", "naraz")}
    s.zariadenia[PETER] = mac(3)                                               # niekto sa ozval: sieti sa zasa dá veriť
    assert pozri(s, v, stav, T0 + 17 * MINUTA) == {"o_jana": ("not_home", ""), "o_peter": ("home", "")}
    s.zariadenia = {}                                                          # reštart routera
    assert pozri(s, v, stav, T0 + 40 * MINUTA)["o_peter"] == ("unavailable", "router")
    assert pozri(Siet({}, brana=None), v, stav, T0 + 41 * MINUTA)["o_jana"] == ("unavailable", "router")    # stroj bez siete


def test_kto_odisiel_v_inom_case_je_prec():
    s, stav = Siet({BRANA: mac(1), JANA: mac(2), PETER: mac(3)}), prazdny()
    v = vyber(("o_jana", JANA), ("o_peter", PETER))
    pozri(s, v, stav, T0)
    del s.zariadenia[JANA]
    assert pozri(s, v, stav, T0 + 10 * MINUTA) == {"o_jana": ("home", ""), "o_peter": ("home", "")}
    del s.zariadenia[PETER]
    assert pozri(s, v, stav, T0 + 16 * MINUTA) == {"o_jana": ("not_home", ""), "o_peter": ("home", "")}
    assert pozri(s, v, stav, T0 + 26 * MINUTA) == {"o_jana": ("not_home", ""), "o_peter": ("not_home", "")}


def test_nova_suktomna_adresa_telefonu_nikoho_neposle_z_domu_a_cudzie_zariadenie_sa_neulozi():
    s, stav, v = Siet({BRANA: mac(1), JANA: mac(2)}), prazdny(), vyber(("o_jana", JANA))
    pozri(s, v, stav, T0)
    s.zariadenia[JANA] = mac(9)                                                # telefón prišiel s inou MAC alebo je tam iný
    assert pozri(s, v, stav, T0 + 16 * MINUTA) == {"o_jana": ("unavailable", "ina")}
    assert mac(9) not in json.dumps(stav) and stav["ludia"]["o_jana"]["mac"] == mac(2)


def test_telefon_s_novou_adresou_najde_v_podsieti():
    s, stav, v = Siet({BRANA: mac(1), JANA: mac(2), PETER: mac(3)}), prazdny(), vyber(("o_jana", JANA))
    pozri(s, v, stav, T0)
    s.zariadenia = {BRANA: mac(1), SIET + "77": mac(2), PETER: mac(3)}
    assert pozri(s, v, stav, T0 + 3 * MINUTA) == {"o_jana": ("home", "")} and stav["ludia"]["o_jana"]["adresa"] == SIET + "77"
    assert mac(3) not in json.dumps(stav) and PETER not in json.dumps(stav)


def test_mac_sa_nenauci_od_routera_ani_po_hodine():
    s, stav = Siet({BRANA: mac(1)}), prazdny()
    v = vyber(("o_jana", BRANA), ("o_peter", PETER))                          # formulár prišiel cez router
    assert pozri(s, v, stav, T0) == {"o_jana": ("unavailable", "nevidel"), "o_peter": ("unavailable", "nevidel")}
    s.zariadenia[PETER] = mac(3)                                               # neskôr môže byť na adrese hocičo
    assert pozri(s, v, stav, T0 + 61 * MINUTA)["o_peter"] == ("unavailable", "nevidel")
    assert stav["ludia"]["o_jana"]["mac"] is None and stav["ludia"]["o_peter"]["mac"] is None
    assert pozri(s, vyber(("o_peter", PETER), od="novy"), stav, T0 + 62 * MINUTA) == {"o_peter": ("home", "")}


def test_tabulky_jadra_vydaju_len_hladane():
    def hexa(adresa):
        return f"{int.from_bytes(ipaddress.IPv4Address(adresa).packed, 'little'):08X}"
    nic = "0.0.0.0"
    trasy = ("Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\n"
             f"eth0\t{hexa(nic)}\t{hexa(BRANA)}\t0003\t0\t0\t0\t{hexa(nic)}\t0\t0\t0\n"
             f"eth0\t{hexa(SIET + '0')}\t{hexa(nic)}\t0001\t0\t0\t0\t{hexa('.'.join(['255'] * 3 + ['0']))}\t0\t0\t0\n")
    assert kp.rozober_trasy(trasy) == (BRANA, [ipaddress.IPv4Network(SIET + "0/24")])
    arp = "hlavička\n" + "\n".join(f"{a} 0x1 0x2 {m} * eth0" for a, m in ((BRANA, mac(1)), (JANA, mac(2)), (PETER, mac(3))))
    assert kp.rozober_arp(arp, set(), set()) == {}
    assert kp.rozober_arp(arp, {BRANA}, {mac(3)}) == {BRANA: mac(1), PETER: mac(3)}
    velka = ipaddress.IPv4Network(".".join(["10"] + ["0"] * 3) + "/16")
    assert len(kp.na_prehladanie(str(velka.network_address + 5), [velka])) == 254          # veľkú sieť celú neprezerá
    assert len(kp.na_prehladanie(JANA, [ipaddress.IPv4Network(SIET + "0/25")])) == 126
    verejna = ".".join(["9"] * 4)
    assert [kp.domaca_adresa(a) for a in (JANA, "127.0.0.1", "2001:db8::5", verejna, None)] == [JANA, None, None, None, None]


# --- jeden beh s Home Assistantom ------------------------------------------------------------------------------------

class Ha:
    """WebSocket Home Assistanta: výbery členov, osoby a čo program poslal."""

    def __init__(self):
        self.vyber, self.osoby, self.volania = [], [], []

    def __call__(self, adresa, token):
        assert (adresa, token) == (SIET + "10", TOKEN)
        return self

    def __enter__(self):
        return self

    def __exit__(self, *chyba):
        pass

    def zavolaj(self, typ, **polia):
        self.volania.append((typ, polia))
        if typ == kp.PRIKAZ:
            return {"vyber": self.vyber}
        if typ == "person/list":
            return {"storage": self.osoby, "config": []}
        assert typ == "person/update"
        next(p for p in self.osoby if p["id"] == polia["person_id"])["device_trackers"] = polia["device_trackers"]
        return None


def test_beh_posle_stav_prida_ho_k_osobe_a_vypnuty_modul_po_sebe_uprace(tmp_path, monkeypatch):
    monkeypatch.setattr(kp, "STAV", tmp_path / "pritomnost.json")
    zapnuty = {"modul": True}
    profil = SimpleNamespace(modul=lambda m: zapnuty["modul"] and m == "pritomnost", suhlas=lambda vec: vec == "pritomnost",
                             adresa=lambda stroj: SIET + "10")
    ha, s = Ha(), Siet({BRANA: mac(1), JANA: mac(2)})
    ha.vyber = vyber(("o_jana", JANA))
    ha.osoby = [{"id": "jana", "user_id": "ucet-o_jana", "device_trackers": ["device_tracker.vzor_jana"]},
                {"id": "ina", "user_id": None, "device_trackers": [kp.PREDPONA + "o_stary"]}]

    def beh(cas):
        return kp.raz(profil, TOKEN, siet=s, spojenie=ha, cas=lambda: cas)
    assert "doma 1" in beh(T0)
    assert [p for t, p in ha.volania if t == kp.PRIKAZ] == [
        {}, {"stavy": {"o_jana": {"stav": "home", "dovod": "", "videny": kp._iso(T0)}}}]
    assert ha.osoby[0]["device_trackers"] == ["device_tracker.vzor_jana", kp.PREDPONA + "o_jana"]
    assert ha.osoby[1]["device_trackers"] == []                               # pri inej osobe záznam programu nemá čo robiť
    vypis = json.dumps(kp.prehlad(profil, kp.nacitaj_stav()))
    assert '"home": 1' in vypis and mac(2) not in vypis and JANA not in vypis
    ha.volania.clear()
    beh(T0 + MINUTA)
    assert "person/update" not in [t for t, _ in ha.volania]                  # osoba sa mení, len keď treba
    zapnuty["modul"] = False
    assert "odstránila" in beh(T0 + 2 * MINUTA)
    assert (kp.PRIKAZ, {"stavy": {}, "zapnute": False}) in ha.volania
    assert ha.osoby[0]["device_trackers"] == ["device_tracker.vzor_jana"] and not kp.STAV.exists()
    ha.volania.clear()
    assert beh(T0 + 3 * MINUTA) == "Modul pritomnost je vypnutý." and ha.volania == []
    assert kp.main(["zle"]) == 2


# --- v Home Assistante ---------------------------------------------------------------------------------------------------

def so_stavmi(ha):
    """StateMachine.async_set a async_remove nad falošným Home Assistantom."""
    ha.states.async_set = lambda eid, stav, atributy=None: ha.stav(eid, stav, **(atributy or {}))
    ha.states.async_remove = lambda eid: ha.stavy.pop(eid, None) is not None
    return ha


class Clenovia:
    def __init__(self):
        self.c = {"o_jana": {"osoba": "o_jana", "meno": "Jana", "ucet": "ucet-jana", "platny": True}}

    def podla_cisla(self, osoba):
        return self.c.get(osoba)

    @staticmethod
    def je_platny(c):
        return c["platny"]


def test_stav_v_home_assistante_prezije_restart_a_zmizne_s_clenstvom(monkeypatch):
    pr = importlib.import_module(ph.integracia(monkeypatch).__name__ + ".pritomnost")

    async def skuska():
        ha, cl = so_stavmi(ph.Hass()), Clenovia()
        p = pr.Pritomnost(ha, lambda: cl)
        await p.spusti()
        assert not p.bezi() and p.platny_vyber() == []
        p.vyber_telefon("o_jana", "ucet-jana", JANA)
        (v,) = p.platny_vyber()
        assert (v["entita"], v["adresa"], v["ucet"]) == (pr.PREDPONA + "o_jana", JANA, "ucet-jana")
        p.prijmi({"o_jana": {"stav": "home", "dovod": "", "videny": "2026-01-02T03:04:05+00:00"}, "o_cudzi": {"stav": "home"}})
        s = ha.stavy[v["entita"]]
        assert p.bezi() and s.state == "home" and s.attributes["source_type"] == "router" and "Jana" in s.name
        assert [e for e in ha.stavy if e.startswith(pr.PREDPONA)] == [v["entita"]]          # kto si nevybral, nedostane nič
        assert "vidí vaše zariadenie" in p.veta("o_jana") and "Naposledy" in p.veta("o_jana")
        po_restarte = so_stavmi(ph.Hass())
        po_restarte.sklad = ha.sklad
        await pr.Pritomnost(po_restarte, lambda: cl).spusti()
        assert po_restarte.stavy[v["entita"]].state == "home"                  # osoba z domu medzitým neodíde
        p.prijmi({"o_jana": {"stav": "unavailable", "dovod": "naraz"}})
        assert ha.stavy[v["entita"]].state == "unavailable" and "naraz" in p.veta("o_jana")
        cl.c["o_jana"]["platny"] = False                                       # už nie je členom
        p.prijmi({"o_jana": {"stav": "home"}})
        assert v["entita"] not in ha.stavy and p.platny_vyber() == []
        cl.c["o_jana"]["platny"] = True
        spojenie = SimpleNamespace(vysledky=[], chyby=[])
        spojenie.send_result = lambda cislo, vysledok=None: spojenie.vysledky.append(vysledok)
        spojenie.send_error = lambda cislo, kod, text: spojenie.chyby.append(kod)
        ha.data["redimo_domov"] = SimpleNamespace(pritomnost=p)
        pr._ws_pritomnost(ha, spojenie, {"id": 1, "type": "redimo_domov/pritomnost"})
        pr._ws_pritomnost(ha, spojenie, {"id": 2, "type": "redimo_domov/pritomnost", "stavy": []})
        assert [x["osoba"] for x in spojenie.vysledky[0]["vyber"]] == ["o_jana"] and spojenie.chyby == ["invalid_format"]
        p.prijmi({"o_jana": {"stav": "home"}})
        p.zrus("o_jana")
        assert v["entita"] not in ha.stavy and "nesleduje" in p.veta("o_jana") and ha.sklad["redimo_domov_pritomnost"]["vyber"] == {}
        p.prijmi({}, zapnute=False)
        assert not p.bezi()
    asyncio.run(skuska())


class Ziadost(dict):
    """aiohttp Request: slovník s účtom a adresa, z ktorej prišiel."""
    remote = None


def test_clen_si_telefon_vyberie_a_zrusi_sam(monkeypatch):
    monkeypatch.setattr(thc.tss, "SCHEMA", thc.SCHEMA)

    async def skuska(ha, domov, mozog):
        so_stavmi(ha)
        f = thc.Formular(ha, domov, thc.EMA)

        def odkial(adresa, ucet=thc.EMA):
            ziadost = Ziadost(hass_user=SimpleNamespace(id=ucet))
            ziadost.remote = adresa
            ph.ZIADOST_HTTP.set(ziadost)
        assert (await f.krok("init"))["menu_options"] == ["pamat"]          # modul nebeží
        assert "nesleduje telefóny" in (await f.krok("pritomnost"))["description_placeholders"]["veta"]
        domov.pritomnost.prijmi({})                                                       # ozval sa program na stroji mozog
        assert (await f.krok("init"))["menu_options"] == ["pamat", "pritomnost"]
        v = await f.krok("pritomnost")
        assert v["type"] == "form" and "nesleduje" in v["description_placeholders"]["stav"]
        for zla in ("127.0.0.1", "2001:db8::5", None):                                   # cez internet, nie z domácej siete
            odkial(zla)
            v = await f.krok("pritomnost", {"volba": "tento"})
            assert "nie je v domácej sieti" in v["description_placeholders"]["veta"]
        assert domov.pritomnost.vyber == {}
        odkial(JANA)
        assert (await f.krok("pritomnost", {"volba": "tento"}))["description_placeholders"]["veta"].startswith("Hotovo")
        ema = mozog.clen("ema")
        assert (domov.pritomnost.vyber[ema]["adresa"], domov.pritomnost.vyber[ema]["ucet"]) == (JANA, thc.EMA)
        assert [x["osoba"] for x in domov.pritomnost.platny_vyber()] == [ema]
        odkial(PETER, thc.JANA)                                                          # správkyňa vidí len seba
        assert "nesleduje" in (await f.krok("pritomnost"))["description_placeholders"]["stav"]
        odkial(JANA)
        v = await f.krok("pritomnost", {"volba": "zrus"})
        assert "už nesleduje" in v["description_placeholders"]["veta"] and domov.pritomnost.vyber == {}
    thc.beh(monkeypatch, skuska)


# --- zapísanie modulu --------------------------------------------------------------------------------------------------

def test_modul_je_znamy_vypnuty_s_otazkou_a_casovac_nasadi_krok_09(k):
    assert "pritomnost" in kd.ZNAME_MODULY and knp.ZNAME_MODULY == kd.ZNAME_MODULY
    assert "pritomnost" not in knp.OD_PRVEHO_DNA and "pritomnost" not in knp.AJ_V_STAROM
    assert "?" in suhlasy.otazky()["pritomnost"]
    assert 'suhlas("pritomnost")' in (KOREN / "jadro/kardea/bin/kardea_pritomnost.py").read_text(encoding="utf-8")
    sluzba, casovac = ((KOREN / "instalacia/mozog/systemd" / j).read_text(encoding="utf-8") for j in k09.PRITOMNOST)
    assert "kardea_pritomnost.py raz" in sluzba and "MemoryMax=" in sluzba and "OnCalendar=*:*:00" in casovac
    s = k.stroje["mozog"]
    k09.KROK.sprav(k)
    assert s._c(f"{k09.KARDEA}/bin/kardea_pritomnost.py").is_file()
    assert s._c("/etc/systemd/system/redimo-domov-pritomnost.timer").is_file()
    assert (s.jednotky["is-enabled", k09.PRITOMNOST[1]], s.jednotky["is-active", k09.PRITOMNOST[1]]) == ("enabled", "active")


def test_bez_suhlasu_ani_zapnuty_modul_necita_siet(tmp_path, monkeypatch):
    monkeypatch.setattr(kp, "STAV", tmp_path / "pritomnost.json")
    profil = SimpleNamespace(modul=lambda m: True, suhlas=lambda vec: False)
    ha, s = Ha(), Siet({})
    assert "vypnutý" in kp.raz(profil, TOKEN, siet=s, spojenie=ha)
    assert not ha.volania and not s.opytane and not kp.STAV.exists()


def test_suhlas_zapne_aj_vypne_modul_v_profile(k):
    assert k09.KROK.prepni(k, "pritomnost", True) == 1 and "suhlas" in k.hlasenia[-1]
    for ano in (True, False):
        assert suhlasy.odpovedz(k, "pritomnost", ano, {}) == "09-moduly"
        profil = k09.nacitaj_profil(k.stroje["mozog"])
        assert profil["suhlasy"]["pritomnost"] is ano and profil["moduly"]["pritomnost"] is ano
