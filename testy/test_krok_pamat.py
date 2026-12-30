"""Krok 07-pamat, príkaz bin/domov pamat a zoznam pripomienok v Home Assistante. Stroj aj Home Assistant sú falošné."""
import asyncio
import configparser
import json
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from types import SimpleNamespace

import pytest

from rd import kroky as K
from rd.kroky import k03_trezor as k03
from rd.kroky import k07_pamat as k07
from rd.stroj import ChybaPrikazu, Stroj, Vystup, len_cita

REPO = k07.REPO
sys.path.insert(0, str(REPO / "jadro" / "kardea" / "bin"))
import kardea_domacnost  # noqa: E402
import kardea_ha_pripomienky as kr  # noqa: E402
from test_krok_ucty import cas_startu, je_novsi  # noqa: E402

DOBRE = json.dumps([{"id": "x", "ok": True, "co": "V poriadku.", "rada": ""}])
ZLE = json.dumps([{"id": "x", "ok": False, "co": "Niečo chýba.", "rada": "Doplňte to."}])


class Mozog(Stroj):
    def __init__(self):
        self.meno, self.subory, self.volania, self.vstupy, self.vystup = "mozog", {}, [], [], '{"ok": true, "zmazane": 1}'
        self.bezi = self.zapnuta = self.pouzivatel = self.prava = self.token = self.ochrana = self.schema = False
        self.token_od, self.start = 1766500000.2, 1766500100.0      # kedy trezor zapísal token a kedy služba naštartovala
        self.zdravie, self.pripomienky, self.bez_ha, self.bez_nft = "200", False, False, False
        self.modul(True)

    def modul(self, zapnuty):
        self.subory[f"{k07.PROFIL}/domacnost.json"] = json.dumps({"moduly": {"pamat": zapnuty}}).encode()

    def _systemctl(self, p):
        if p[1] == "show":
            return 0, cas_startu(p, self.start)
        if p[1] in ("is-active", "is-enabled"):
            ano = self.bezi if p[1] == "is-active" else self.zapnuta
            return (0, {"is-active": "active", "is-enabled": "enabled"}[p[1]]) if ano else (3, "inactive")
        if p[1] == "enable":
            self.zapnuta = True
        elif p[1] == "restart":
            assert self.ochrana and self.prava and self.token and self.schema, \
                "služba sa pustila skôr, než má token, práva, stĺpce a ochranu"
            self.bezi, self.start = True, self.token_od + 100
        elif p[1] == "stop":
            self.bezi = False
        elif p[1] == "disable":
            self.zapnuta = False
        return 0, ""

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        p = [str(x) for x in prikaz]
        assert not cita or len_cita(p), p
        self.volania.append(p)
        kod, text = 0, ""
        if p[0] == "systemctl":
            kod, text = self._systemctl(p)
        elif p[0] == "id":
            kod = 0 if self.pouzivatel else 1
        elif p[0] == "useradd":
            self.pouzivatel = True
        elif p[0] == "mariadb" and vstup:
            assert vstup in (k07.PRAVA, k07.SCHEMA.read_text(encoding="utf-8"))
            self.prava, self.schema = self.prava or vstup == k07.PRAVA, self.schema or vstup != k07.PRAVA
        elif p == k07.VERZIE:
            text = "1\n13\n" if self.schema else "1\n"
        elif p[0] == "mariadb":
            assert p[-1] == k07.OTAZKA_PRAV
            text = "".join(f"localhost\tkardea\t{t}\tSelect,Insert,Update,Delete\n"
                           for t in ("znalosti", "znalosti_clenov")) if self.prava else ""
        elif p[:2] == [k07.SPUSTAC, "generuj"]:
            self.token = True
        elif p[0] == k07.SIET:
            self.ochrana = self.ochrana or p[1] == "nastav" and not self.bez_nft
            kod, text = (0, DOBRE) if self.ochrana else (1, ZLE)
        elif p[0] == k07.PRIPOMIENKY:
            self.pripomienky = self.pripomienky or p[1] == "nastav" and not self.bez_ha
            text = DOBRE if self.pripomienky else ZLE
        elif p[0] == "curl":
            text = self.zdravie if self.bezi else "000"
        elif p[0] == "find":
            text = "/run/kardea/trezor/pamat_token" if je_novsi(self.token_od, p[-1]) else ""
        elif p[0] == "ss":
            text = "LISTEN 0 5 0.0.0.0:4010 0.0.0.0:*\n" if self.bezi else ""
        elif p[0] == "test":
            kod = 0 if p[2] in self.subory else 1
        elif p[:3] == ["python3", "-I", k07.PROGRAM]:
            self.vstupy.append(vstup)
            text = self.vystup
        return Vystup(kod, text, "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(cesta)
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.volania.append(["zapis", cesta])
        self.subory[cesta] = obsah


@pytest.fixture
def k():
    hlasenia = []
    kontext = K.Kontext({"mozog": Mozog()}, {}, None, hlasenia.append)
    kontext.hlasenia = hlasenia
    return kontext


def zle(k):
    return [z.co for z in K.over_krok(k07.KROK, k) if not z.ok]


# --- krok -----------------------------------------------------------------------------------------

def test_krok_sa_da_dokoncit_a_druhy_beh_nic_nemeni(k):
    s = k.stroje["mozog"]
    assert K.nacitaj_kroky()["07-pamat"].zavisi == ("05-ucty", "06-domacnost")
    assert zle(k) == ["Pamäť na stroji mozog ešte nebeží."]
    k07.KROK.sprav(k)
    assert zle(k) == [] and len(K.over_krok(k07.KROK, k)) == 3
    s.volania.clear()
    k07.KROK.sprav(k)
    zmeny = [v for v in s.volania if not len_cita(v)]
    assert zmeny == [[k07.PRIPOMIENKY, "nastav"], [k07.SPUSTAC, "generuj", k07.TREZOR_KLUC], [k07.SPUSTAC, "napln"],
                     [k07.SIET, "nastav"]]


def test_po_restarte_stroja_nie_je_token_novsi_nez_sluzba(k):
    """Trezor token zapíše a služba naštartuje v tej istej sekunde."""
    k07.KROK.sprav(k)
    k.stroje["mozog"].token_od, k.stroje["mozog"].start = 1766600000.30, 1766600000.35
    assert zle(k) == []


def test_zmena_programu_alebo_tokenu_sluzbu_restartuje(k):
    s = k.stroje["mozog"]
    k07.KROK.sprav(k)
    for co in ("program", "jednotka", "token"):
        if co == "token":
            s.token_od = s.start + 50
            assert zle(k) == ["Token v trezore je novší než bežiaca služba pamäte."]
        else:
            s.subory[{"program": k07.PROGRAM, "jednotka": f"/etc/systemd/system/{k07.SLUZBA}"}[co]] = b"stare"
        s.volania.clear()
        k07.KROK.sprav(k)
        assert ["systemctl", "restart", k07.SLUZBA] in s.volania, co
        assert zle(k) == []


def test_vypnuty_modul_sluzbu_zastavi_a_databazu_necha(k):
    s = k.stroje["mozog"]
    k07.KROK.sprav(k)
    s.modul(False)
    assert zle(k) == ["Služba pamäte je ešte zapnutá, hoci modul pamat je vypnutý."]
    s.volania.clear()
    k07.KROK.sprav(k)
    assert zle(k) == [] and not s.bezi and k.hlasenia[-1] == k07.VYPNUTA
    assert not [v for v in s.volania if v[0] == "mariadb"]


def test_poruchy_povie_kontrola(k):
    s = k.stroje["mozog"]
    k07.KROK.sprav(k)
    s.zdravie, s.ochrana, s.pripomienky = "503", False, False
    assert zle(k) == ["Služba pamäte beží, ale k databáze sa nedostane.", "Pamäť je dostupná zo siete a jej ochrana neplatí.",
                      "Niečo chýba."]
    del k.stroje["mozog"].subory[f"{k07.PROFIL}/domacnost.json"]
    assert "06-domacnost" in zle(k)[0]
    prazdny = K.Kontext({}, {}, None, print)
    assert "01-stroje" in k07.KROK.over(prazdny)[0].rada


@pytest.mark.parametrize("nejde", ["bez_ha", "bez_nft"])
def test_porucha_pripomienok_nezdrzi_pamat_a_naopak(k, nejde):
    s = k.stroje["mozog"]
    setattr(s, nejde, True)
    with pytest.raises(ChybaPrikazu, match="Niečo chýba. Doplňte to."):
        k07.KROK.sprav(k)
    assert (s.bezi, s.pripomienky) == (nejde == "bez_ha", nejde == "bez_nft")           # bez ochrany služba do siete nejde


def test_jednotka_ma_vlastneho_pouzivatela_strop_a_token_z_trezora():
    jednotka = configparser.RawConfigParser(strict=False)
    jednotka.optionxform = str
    jednotka.read(REPO / "instalacia" / "mozog" / "systemd" / k07.SLUZBA, encoding="utf-8")
    s = jednotka["Service"]
    assert s["User"] == k07.POUZIVATEL and s["ProtectSystem"] == "strict" and s["NoNewPrivileges"] == "yes" and s["MemoryMax"]
    assert s["ExecStart"] == f"/usr/bin/python3 -I {k07.PROGRAM} sluzba" and s["EnvironmentFile"] == "/etc/kardea/pamat_token"
    mapa = json.loads(k03.MAPA_V_REPO.read_text(encoding="utf-8"))["subory"]
    assert mapa["pamat_token"] == {"sablona": "pamat_token.tpl", "volitelny": True}  # token vznikne až v tomto kroku
    sablona = (k03.SABLONY_V_REPO / f"{k07.SABLONA}.tpl").read_text(encoding="utf-8")
    assert sablona == f"KARDEA_PAMAT_TOKEN=@vault:{k07.TREZOR_KLUC}\n"
    assert k07.PRAVA.count("GRANT") == 2
    for nazov in ("znalosti", "znalosti_clenov"):
        assert f"GRANT SELECT, INSERT, UPDATE, DELETE ON kardea.{nazov} TO 'kardea-pamat'@'localhost';\n" in k07.PRAVA
    assert k07.OTAZKA_PRAV == ("SELECT Host,Db,Table_name,Table_priv FROM tables_priv "
                               "WHERE User='kardea-pamat'")
    # Kľúče na hľadanie podľa významu sú nepovinné a súbor nekončí na .env, inak by ho krok 05-ucty bral za účet AI.
    text = (REPO / "instalacia" / "mozog" / "systemd" / k07.SLUZBA).read_text(encoding="utf-8")
    assert "EnvironmentFile=-/etc/kardea/pamat_kluce\n" in text
    assert mapa["pamat_kluce"] == {"sablona": "pamat_kluce.tpl", "volitelny": True}
    assert (k03.SABLONY_V_REPO / "pamat_kluce.tpl").read_text(encoding="utf-8") == (
        "KARDEA_QDRANT_KLUC=@vault:KARDEA_QDRANT_KLUC\nKARDEA_BRANA_KLUC=@vault:KARDEA_LITELLM_KEY\n")


def test_prava_musia_platit_pre_obe_tabulky_v_tom_istom_dome():
    spolocne = "localhost\tkardea\tznalosti\tSelect,Insert,Update,Delete"
    osobne = "localhost\tkardea\tznalosti_clenov\tDelete,Update,Insert,Select"

    def over(*riadky):
        vystup = SimpleNamespace(kod=0, text="\n".join(riadky))
        return k07.KROK._databaza_je(SimpleNamespace(spusti=lambda *args, **kwargs: vystup))

    assert over(spolocne, osobne)
    assert not over(spolocne, spolocne)
    assert not over(osobne)
    assert not over(spolocne, osobne.replace("localhost", "iny"))
    assert not over(spolocne, osobne.replace("kardea", "ina"))
    assert not over(spolocne, osobne.replace("Delete,", ""))


def test_dom_s_pamatou_dostane_len_nove_stlpce(k):
    s = k.stroje["mozog"]
    s.pouzivatel = s.prava = True
    k07.KROK.sprav(k)
    vstupy = [v for v in s.volania if v[:2] == ["mariadb", "kardea"] and v != k07.VERZIE]
    assert vstupy == [["mariadb", "kardea"]] and s.schema and "ADD COLUMN IF NOT EXISTS `osoba`" in k07.SCHEMA.read_text(
        encoding="utf-8")
    s.volania.clear()
    k07.KROK.sprav(k)
    assert not [v for v in s.volania if v == ["mariadb", "kardea"]]                 # druhý raz ju už nenahrá


# --- bin/domov pamat ---------------------------------------------------------------------------------

@pytest.fixture
def domov(k, monkeypatch):
    cesta = str(REPO / "bin" / "domov")
    modul = module_from_spec(spec_from_loader("domov_pamat", SourceFileLoader("domov_pamat", cesta)))
    modul.__loader__.exec_module(modul)
    monkeypatch.setattr(modul, "vytvor_kontext", lambda: k)
    k.stroje["mozog"].subory[k07.PROGRAM] = b""

    def spusti(*argv, terminal=True, vstup=""):
        monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: terminal, readline=lambda: vstup + "\n"))
        return modul.main(["pamat", *argv])
    return spusti


def test_clovek_pamat_vypise_opravi_a_zmaze(k, domov, capsys):
    s = k.stroje["mozog"]
    s.vystup = json.dumps({"ok": True, "pocet": 1, "najdene": [{"id": 12, "text": "kotol je v pivnici", "kedy": "2026-12-24"}]})
    assert domov() == 0 and capsys.readouterr().out == "   12  kotol je v pivnici  (2026-12-24)\n"
    assert domov("--json") == 0 and json.loads(capsys.readouterr().out)["najdene"][0]["id"] == 12
    s.vystup = json.dumps({"ok": True, "stav": "zmenene", "text": "kotol je v garáži", "predtym": "x"})
    assert domov("oprav", "12", vstup="kotol je v garáži") == 0
    assert s.volania[-1][3:] == ["oprav", "12"] and s.vstupy[-1] == "kotol je v garáži"      # znenie nejde v argumente
    s.vystup = '{"ok": true, "zmazane": 3}'
    assert domov("zmaz", "vsetko", vstup="áno") == 0 and s.volania[-1][3:] == ["zmaz", "vsetko"]
    pocet = len(s.volania)
    assert domov("zmaz", "vsetko", vstup="nie") == 1 and len(s.volania) == pocet
    assert "Zmazané: 3." in capsys.readouterr().out


def test_agent_bez_terminala_obsah_nedostane(k, domov, capsys):
    s = k.stroje["mozog"]
    for argv in ((), ("oprav", "12"), ("zmaz", "vsetko"), ("--json",)):
        assert domov(*argv, terminal=False) == 3
    assert not [v for v in s.volania if v[0] == "python3"] and "bin/domov pamat zmaz vsetko" in capsys.readouterr().err
    for argv in (("oprav",), ("oprav", "vsetko"), ("zmaz",), ("zoznam", "1"), ("zmaz", "1; ls")):
        assert domov(*argv) == 2


@pytest.mark.parametrize("vystup, veta", [
    ('{"ok": false, "dovod": "heslo"}', "Heslá, kódy"), ('{"ok": false, "dovod": "neznama"}', "Také číslo"), ("pád", "Databáza")])
def test_neuspech_povie_dovod(k, domov, capsys, monkeypatch, vystup, veta):
    s = k.stroje["mozog"]
    s.vystup = vystup
    povodne = s.spusti
    monkeypatch.setattr(s, "spusti", lambda p, **v: Vystup(1, vystup, "") if p[0] == "python3" else povodne(p, **v))
    assert domov("oprav", "12", vstup="x") == 1 and veta in capsys.readouterr().err
    del s.subory[k07.PROGRAM]
    assert domov() == 1 and "sprav 07-pamat" in capsys.readouterr().err


# --- zoznam pripomienok ------------------------------------------------------------------------------

class FalosnyHa:
    """Zoznamy úloh: záznam integrácie, entita v registri a stav. Nový zoznam má entitu až po druhom pohľade."""

    def __init__(self, zoznamy=(), odpoved="create_entry"):
        self.zaznamy = [{"entry_id": f"z{i}", "title": n} for i, (n, _) in enumerate(zoznamy)]
        self.register = [{"entity_id": e, "platform": "local_todo", "config_entry_id": f"z{i}"}
                         for i, (_, e) in enumerate(zoznamy)]
        self.odpoved, self.volania, self.caka = odpoved, [], 0

    def __call__(self, adresa, tajomstva):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *chyba):
        return False

    async def zavolaj(self, typ, cas=30, **polia):
        self.caka = max(0, self.caka - 1)
        entity = self.register if not self.caka else self.register[:-1]
        if typ == "get_states":
            return [{"entity_id": e["entity_id"], "state": "0"} for e in entity]
        if typ == "config_entries/get":
            return self.zaznamy
        if typ == "config/entity_registry/list":
            return [dict(e) for e in entity]
        self.volania.append((typ, polia))
        if typ == "homeassistant/expose_entity":
            assert polia == {"assistants": ["conversation"], "entity_ids": ["todo.pripomienky_domu"], "should_expose": False}
            return None
        next(e for e in self.register if e["entity_id"] == polia["entity_id"])["entity_id"] = polia["new_entity_id"]

    def _posli(self, cesta, cas, data=None):
        self.volania.append((cesta, data))
        assert cas >= 600                                   # kratšie čakanie by založenie zrušilo napoly
        if cesta.endswith("/reload"):
            x = next(x for x in self.zaznamy if x["entry_id"] == cesta.split("/")[2])
            x["state"] = "loaded"
            self.register.append({"entity_id": "todo.pripomienky_domu", "platform": "local_todo", "config_entry_id": x["entry_id"]})
            return {"require_restart": False}
        if cesta == "config_entries/flow":
            return {"type": "form", "flow_id": "tok"}
        if self.odpoved == "create_entry":
            self.zaznamy.append({"entry_id": "novy", "title": data["todo_list_name"]})
            self.register.append({"entity_id": "todo.pripomienky_domu", "platform": "local_todo", "config_entry_id": "novy"})
            self.caka = 4
        return {"type": self.odpoved}


def beh(ha, menit=True):
    profil = kardea_domacnost.nacitaj(REPO / "domacnost-vzor")
    return asyncio.run(kr.priprav(menit, profil, "token", ha))


@pytest.fixture(autouse=True)
def bez_cakania(monkeypatch):
    monkeypatch.setattr(kr, "PAUZA", 0)


def test_zoznam_zalozi_raz_a_cudzi_necha():
    ha = FalosnyHa([("Nákup", "todo.kupit")])
    assert beh(ha, menit=False)[0] == 1 and not ha.volania
    kod, (z,) = beh(ha)
    assert kod == 0 and z["ok"] and {e["entity_id"] for e in ha.register} == {"todo.kupit", kr.ENTITA}
    pocet = len(ha.volania)
    assert beh(ha)[0] == 0 and beh(ha, menit=False)[0] == 0 and len(ha.volania) == pocet


def test_zelania_pre_agenta_maju_vlastny_zoznam():
    ha, profil = FalosnyHa([(kr.NAZOV, kr.ENTITA)]), kardea_domacnost.nacitaj(REPO / "domacnost-vzor")
    kod, (z,) = asyncio.run(kr.priprav(True, profil, "token", ha, kr.ZELANIA))
    assert kod == 0 and z["id"] == "zelania" and {e["entity_id"] for e in ha.register} == {kr.ENTITA, kr.ZELANIA.entita}
    assert kr.main(["nastav", "ine"]) == 2


def test_nakup_nezoberie_zoznam_ktory_si_zalozil_clovek():
    ha, profil = FalosnyHa([("Nákup", "todo.kupit")]), kardea_domacnost.nacitaj(REPO / "domacnost-vzor")
    kod, (z,) = asyncio.run(kr.priprav(True, profil, "token", ha, kr.NAKUP))
    assert kod == 0 and z["id"] == "nakup" and {e["entity_id"] for e in ha.register} == {"todo.kupit", kr.NAKUP.entita}
    assert kr.NAKUP.entita in (REPO / "jadro/moduly/nakup/balicek.yaml.tpl").read_text(encoding="utf-8")


def test_prerusene_zalozenie_dokonci_a_odmietnutie_prizna():
    ha = FalosnyHa([(kr.NAZOV, "todo.pripomienky_domu")])              # zoznam vznikol, premenovať sa už nestihol
    assert beh(ha)[0] == 0 and [v[0] for v in ha.volania] == ["homeassistant/expose_entity", "config/entity_registry/update"]
    ha = FalosnyHa(odpoved="abort")                                    # záznam ostal, no Home Assistant ho nenačítal
    ha.zaznamy.append({"entry_id": "pol", "title": kr.NAZOV, "state": "setup_error"})
    assert beh(ha)[0] == 0 and ha.volania[0][0] == "config_entries/entry/pol/reload" and "config_entries/flow" not in dict(ha.volania)
    ha = FalosnyHa(odpoved="abort")
    kod, (z,) = beh(ha)
    assert kod == 3 and "nepodarilo založiť" in z["co"] and kr.main([]) == 2
