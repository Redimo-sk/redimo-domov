"""Návrhy agenta domácnosti: odovzdanie cez git bundle, posúdenie, schválenie, návrat a podklady. Git je skutočný, Home Assistant
a domácnosť sú vymyslené. Hodnoty, ktoré kontrola údajov nesmie v repozitári nájsť, sa skladajú za behu."""
import importlib.machinery
import importlib.util
import io
import json
import re
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "jadro" / "kardea" / "bin"))
import kardea_domacnost  # noqa: E402
import kardea_doplnok as kd  # noqa: E402
import kardea_navrhy as kn  # noqa: E402
import kardea_odovzdavka as ko  # noqa: E402
import kardea_podklady as kp  # noqa: E402
import triedenie  # noqa: E402

T0 = 1_800_000_000
SVETLO = "light.vzor_chodba"
POPIS = {"nazov": "Chodba", "popis": "Svetlo na chodbe zhasne po minúte.", "verzia": "1.0.0", "modul": "doplnok_chodba",
         "pre_verziu": "2027.1.0", "licencia": "AGPL-3.0"}
MODUL = {"id": "doplnok_chodba", "nazov": "Chodba", "popis": "Zhasne skôr.", "zavisi": ["hlas"], "nastavenia": [], "pre_ai": [],
         "roly": [{"rola": "svetla.chodba", "domena": ["light", "switch"], "povinna": True, "viac": True,
                   "otazka": "Ktoré svetlo?"}]}
BALIK = """automation:
  - id: redimo_domov_doplnok_chodba_zhasni
    alias: "Chodba: zhasni po minúte"
    triggers:
      - {trigger: state, entity_id: [[ roly("svetla.chodba") | y ]], to: "on", for: "00:01:00"}
    actions:
      - action: light.turn_off
        target: {entity_id: [[ roly("svetla.chodba") | y ]]}
"""
SUBORY = {"doplnok.json": json.dumps(POPIS), "modul.json": json.dumps(MODUL), "balicek.yaml.tpl": BALIK,
          "NAVOD.md": "# Chodba\nZhasne svetlo.\n", "testy/test_chodba.py": "def test_vzor():\n    assert True\n"}
ROLA = {"roly": {"svetla.chodba": SVETLO}}


def krok(sluzba, entita="light.vzor_chodba", **data):
    akcia = {"action": sluzba, "target": {"entity_id": entita}, **({"data": data} if data else {})}
    return BALIK.split("    actions:")[0] + "    actions: " + json.dumps([akcia]) + "\n"


def stav(entita, nazov="Vzor", **atributy):
    return {"entity_id": entita, "state": "on", "last_changed": "2027-01-14T21:15:03+00:00",
            "attributes": {"friendly_name": nazov, **atributy}}


class Ha:
    """Home Assistant s vymyslenými zariadeniami a záznamami."""

    stavy, entity, pristroje, zaznamy, zelania, volania, ponuka = [], [], [], [], [], [], {}

    def __init__(self, adresa, tajomstva):
        assert tajomstva["token"]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *chyba):
        return False

    async def zavolaj(self, typ, cas=30, **polia):
        if typ == "call_service":
            self.volania.append(polia)
            return None
        return {"get_states": self.stavy, "config/entity_registry/list": self.entity,
                "config/device_registry/list": self.pristroje,
                "config/area_registry/list": [{"area_id": "chodba", "name": "Chodba"}], "system_log/list": self.zaznamy,
                "config/entity_registry/get_entries": {}, "homeassistant/expose_entity/list": {"exposed_entities": self.ponuka},
                "todo/item/list": {"items": self.zelania}}[typ]


class Dom:
    """Stroj mozog a stroj agenti v dvoch priečinkoch. Namiesto SSH a zásuvky sa volá priamo program na druhej strane."""

    def __init__(self, kde, monkeypatch):
        self.kde, self.t = kde, T0
        shutil.copytree(REPO / "domacnost-vzor", kde / "profil")
        self.n = kn.Navrhy(kde / "navrhy", kde / "opt" / "doplnky", kde / "profil", teraz=lambda: self.t)
        self.n.zaloz()
        zdroj = importlib.machinery.SourceFileLoader("domov_agent", str(REPO / "instalacia" / "agenti" / "domov-agent"))
        self.agent = importlib.util.module_from_spec(importlib.util.spec_from_loader("domov_agent", zdroj))
        zdroj.exec_module(self.agent)
        self.testy = self.agent.testy
        self.praca = kde / "agent"
        self.praca.mkdir()
        for meno, hodnota in (("PODKLADY", self.praca / "podklady"), ("DOPLNKY", self.praca / "doplnky"), ("VYDANIE", REPO),
                              ("mozog", self.mozog), ("testy", lambda doplnky: True)):
            monkeypatch.setattr(self.agent, meno, hodnota)

    def mozog(self, prikaz, vstup=b""):
        von = io.StringIO()

        def spytaj(otazka):
            return kn._bezpecne(lambda: kn.obsluz(io.BytesIO(json.dumps(otazka).encode()), self.n, self.podklady))
        with pytest.MonkeyPatch.context() as m:
            m.setattr("sys.stdout", von)
            ko.main({"SSH_ORIGINAL_COMMAND": prikaz}, io.BytesIO(vstup), sklad=self.n.sklad, spytaj=spytaj)
        return json.loads(von.getvalue())

    def podklady(self, navrhy):
        return kp.zostav(navrhy, Ha, lambda: [], teraz=lambda: self.t)

    def pis(self, subory=SUBORY, meno="chodba", profil=ROLA):
        for cesta, text in subory.items():
            c = self.praca / "doplnky" / meno / cesta
            c.parent.mkdir(parents=True, exist_ok=True)
            c.write_text(text, encoding="utf-8", newline="\n")
        if profil is not None:
            (self.praca / "doplnky" / "profil.json").write_text(json.dumps(profil), encoding="utf-8")

    def odovzdaj(self, sprava="Svetlo na chodbe zhasne po minúte."):
        """Bez miestnej kontroly agenta, aby sa skúšala tá na stroji mozog."""
        return self.mozog("navrh", self.agent.vyrob_balik(sprava))

    def chyba(self, *a):
        v = self.odovzdaj(*a)
        assert v["ok"] is False and self.n.nacitaj() == [], v
        return "\n".join(v["vety"])

    def schval(self, cislo):
        self.n.pripoj(cislo, self.n.ukaz(cislo)["odtlacok"])
        self.n.potvrd(cislo)

    def profil(self):
        return kardea_domacnost.nacitaj(self.kde / "profil")

    def v_dome(self):
        return {c.relative_to(self.n.sklad).as_posix() for c in self.n.sklad.rglob("*") if c.is_file() and ".git" not in c.parts}

    def git(self, *a):
        return kn.git(self.n.sklad, *a).decode("utf-8")


@pytest.fixture
def dom(tmp_path, monkeypatch):
    monkeypatch.setattr(kn.kardea_vetva, "ODDELENE", [])
    for modul in (kn, kp):
        monkeypatch.setattr(modul, "ETC", tmp_path)
    (tmp_path / "ha_token").write_text("vzor", encoding="utf-8")
    for vola_ha in (kn.povedz_pocet, kn.zariadenia_domu):
        monkeypatch.setattr(vola_ha, "__defaults__", (Ha,))
    for zoznam in ("entity", "pristroje", "zaznamy", "zelania", "volania"):
        monkeypatch.setattr(Ha, zoznam, [])
    monkeypatch.setattr(Ha, "stavy", [stav(SVETLO, "Svetlo na chodbe")])
    monkeypatch.setattr(Ha, "ponuka", {SVETLO: {"conversation": True}})
    d = Dom(tmp_path, monkeypatch)
    assert d.agent.podklady() == 0
    return d


# --- celá cesta ------------------------------------------------------------------------------------------------------

def test_od_zelania_po_nasadenie_a_spat(dom, capsys):
    dom.pis()
    assert dom.agent.skus() == 0 and "Dom by návrh prijal" in capsys.readouterr().out
    assert dom.agent.odovzdaj("Svetlo na chodbe zhasne po minúte.") == 0 and dom.v_dome() == set()
    n = dom.n.ukaz(1)
    assert n["popis"] == [
        "Pribudne doplnok Chodba (chodba), verzia 1.0.0: Svetlo na chodbe zhasne po minúte.",
        "  Automatizácie: „Chodba: zhasni po minúte“.", f"  Bude ovládať „Svetlo na chodbe“, {SVETLO} (light.turn_off).",
        "Zapne sa doplnok chodba.", f"Rola svetla.chodba bude: {SVETLO}. Doteraz: nič."]
    assert n["pozor"] == [] and "=== chodba/NAVOD.md (nový súbor)\n" in n["rozdiel"] and "+Zhasne svetlo." in n["rozdiel"]
    assert Ha.volania[-1]["service_data"] == {"value": 1} and Ha.volania[-1]["target"] == {"entity_id": kn.POCET}
    with pytest.raises(kn.ChybaNavrhu, match="medzitým zmenil"):
        dom.n.pripoj(1, "0" * 64)                                    # človek videl iný obsah
    dom.schval(1)
    assert dom.v_dome() == {f"chodba/{c}" for c in (*SUBORY, ".od-agenta")}     # profil.json v Gite domácnosti neostáva
    assert dom.profil().modul("doplnok_chodba") and dom.profil().rola("svetla.chodba") == SVETLO
    assert "Návrh č. 1 od agenta" in dom.git("log", "-1", "--format=%B") and "agent@" not in dom.git("log", "--format=%ae")
    assert dom.mozog("stav")["navrhy"][0]["stav"] == "schvaleny"
    assert dom.agent.podklady() == 0                                 # agent dostane schválený stav a rozrobené zmizne
    assert not (dom.praca / "doplnky" / "profil.json").exists() and dom.agent.git("status", "--porcelain") == b""
    dom.n.vrat(1)
    assert dom.v_dome() == set() and "doplnok_chodba" not in dom.profil().moduly and dom.profil().rola("svetla.chodba") is None
    assert len(dom.git("log", "--format=%H").split()) == 3 and dom.n.nacitaj()[0]["stav"] == "vrateny"      # história ostala


def test_zmena_a_zmazanie_doplnku(dom):
    dom.pis()
    dom.odovzdaj()
    dom.schval(1)
    dom.agent.podklady()
    dom.pis({"doplnok.json": json.dumps({**POPIS, "verzia": "1.1.0"}),
             "balicek.yaml.tpl": BALIK.replace("00:01:00", "00:02:00")}, profil=None)
    assert dom.odovzdaj("Dve minúty")["cislo"] == 2
    assert dom.n.ukaz(2)["popis"][0] == "Zmení sa doplnok Chodba (chodba), verzia 1.0.0 → 1.1.0."
    dom.schval(2)
    dom.agent.podklady()
    with pytest.raises(kn.ChybaNavrhu, match="Najprv vráťte novší: bin/domov vrat 2"):
        dom.n.vrat(1)
    shutil.rmtree(dom.praca / "doplnky" / "chodba")
    assert dom.odovzdaj("Už ho netreba")["ok"] and dom.n.ukaz(3)["popis"] == ["Zmizne doplnok chodba."]
    dom.schval(3)
    assert dom.v_dome() == set() and "doplnok_chodba" not in dom.profil().moduly
    dom.n.vrat(3)
    assert dom.profil().modul("doplnok_chodba") and "00:02:00" in (dom.n.sklad / "chodba" / "balicek.yaml.tpl").read_text("utf-8")


def test_vzor_testu_z_pravidiel_agenta_bezi_aj_so_schvalenym_doplnkom(dom, monkeypatch, capfd):
    text = (REPO / "instalacia" / "agenti" / "AGENTS.md").read_text(encoding="utf-8")
    vzor = text.partition("```python\n")[2].partition("```")[0]
    dom.pis({**SUBORY, "testy/test_chodba.py": vzor})
    monkeypatch.setattr(dom.agent, "testy", dom.testy)
    assert dom.agent.skus() == 0 and "1 passed" in capfd.readouterr().out
    dom.odovzdaj()
    dom.schval(1)
    dom.agent.podklady()
    dom.pis({"balicek.yaml.tpl": BALIK.replace("00:01:00", "00:02:00")}, profil=None)
    assert (dom.praca / "doplnky" / "chodba" / ".od-agenta").is_file()
    with pytest.raises(dom.agent.Chyba, match="Testy doplnku neprešli"):           # test zmenu času naozaj chytil
        dom.agent.skus()


def test_dva_doplnky_smu_mat_rovnako_pomenovany_test(dom, monkeypatch, capfd):
    for meno in ("chodba", "pivnica"):
        dom.pis({c.replace("test_chodba", "test_doplnok"): t.replace("doplnok_chodba", f"doplnok_{meno}")
                 for c, t in SUBORY.items()}, meno)
    monkeypatch.setattr(dom.agent, "testy", dom.testy)
    assert dom.agent.skus() == 0 and "2 passed" in capfd.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="git je tu zástupca v PATH")
def test_git_domu_precita_aj_odovzdavka_ktorej_nepatri(dom, tmp_path, monkeypatch):
    zastupca = tmp_path / "bin" / "git"
    zastupca.parent.mkdir()
    zastupca.write_text(f'#!/bin/sh\nGIT_TEST_ASSUME_DIFFERENT_OWNER=1 exec {shutil.which("git")} "$@"\n')
    zastupca.chmod(0o755)
    dom.pis()
    balik = dom.agent.vyrob_balik("Vzor")
    monkeypatch.setenv("PATH", str(zastupca.parent), prepend=":")
    assert set(ko.z_balika(balik, dom.n.sklad)["subory"]) == {"profil.json", *(f"chodba/{c}" for c in SUBORY)}


def test_clovek_spusti_agenta_a_ten_nema_prava_spravcu(dom, monkeypatch, capsys):
    a, exec_ = dom.agent, []

    def koniec(*prikaz):
        exec_.append(prikaz)
        raise SystemExit(0)
    monkeypatch.setattr(a.os, "chdir", lambda kam: None)
    monkeypatch.setattr(a.os, "execve", koniec)
    monkeypatch.setattr(a.os, "execvp", koniec)
    monkeypatch.setattr(a.os, "geteuid", lambda: 0, raising=False)
    with pytest.raises(SystemExit):
        a.main(["stav"])                                             # v konzole je človek správcom
    program, prikaz, prostredie = exec_.pop()
    assert program == "/usr/sbin/runuser" and prikaz[:4] == ["runuser", "-u", "agent", "--"] and prikaz[-1] == "stav"
    assert prostredie["HOME"] == str(a.DOM) and "LANG" in prostredie
    monkeypatch.setattr(a.os, "geteuid", lambda: 1000, raising=False)
    monkeypatch.setattr(a, "NASTROJE", dom.kde / "agent.json")
    assert a.main([]) == 1 and "bin/domov agent claude" in capsys.readouterr().err and exec_ == []
    (dom.kde / "agent.json").write_text(json.dumps(
        {"program": "codex", "prihlasenie": ["codex", "login"], "prihlaseny": ".codex/x"}))
    prihlasil = []
    monkeypatch.setattr(a, "podklady", lambda: 0)
    monkeypatch.setattr(a.subprocess, "run", lambda p, **k: prihlasil.append(p) or type("R", (), {"returncode": 0}))
    with pytest.raises(SystemExit):
        a.main([])
    assert prihlasil == [["codex", "login"]] and exec_ == [("codex", ["codex"])]
    assert a.main(["zmaz", "vsetko"]) == 2


# --- čo dom neprijme -------------------------------------------------------------------------------------------------

ZVUK = json.dumps({**MODUL, "zvuky": [{"subor": "chodba.wav", "program": "zvuk.py"}]})
CUDZIA_VETA = {"vety.yaml.tpl": "language: sk\nintents:\n  RedimoDomovDoplnokChodbaZhasni:\n    data:\n"
                                "      - sentences: ['zhasni {redimo_domov_doplnok_chodba_co}']\n"
                                "lists:\n  redimo_domov_doplnok_chodba_co: {wildcard: true}\n",
               "vzorky.json": '[{"veta": "zhasni chodbu", "zamer": "RedimoDomovDoplnokChodbaZhasni"}]'}


@pytest.mark.parametrize("co, zmeny, profil", [
    ("NAVOD.md: tajomstvo (riadok 2)", {"NAVOD.md": "# Chodba\nkluc " + "sk-" + "a1B2" * 6}, ROLA),
    ("testy/test_chodba.py: telefónne číslo", {"testy/test_chodba.py": "# +421" + "900" + "123" + "456\n"}, ROLA),
    ("sieťová adresa", {"balicek.yaml.tpl": BALIK + "# 192." + "168.7.8\n"}, ROLA),
    ("Chýbajú testy", {"testy/test_chodba.py": None}, ROLA),
    ("nesedí s priečinkom", {"modul.json": json.dumps({**MODUL, "id": "svetla"})}, ROLA),
    ("vlastný program na zvuk", {"modul.json": ZVUK, "zvuk.py": "x = 1\n"}, ROLA),
    ("lock.unlock doplnok volať nesmie", {"balicek.yaml.tpl": krok("lock.unlock", "lock.vchod")}, ROLA),
    ("službu redimo_domov.vetva doplnok volať nesmie", {"balicek.yaml.tpl": krok("redimo_domov.vetva", "lock.vchod")}, ROLA),
    ("switch.brana_dvor je citlivé zariadenie", {"balicek.yaml.tpl": krok("switch.turn_on", "switch.brana_dvor")}, ROLA),
    ("switch.turn_off: zariadenie si vyberá", {"balicek.yaml.tpl": krok("switch.turn_off", "{{ trigger.entity_id }}")}, ROLA),
    ("službu si vyberá až pri spustení", {"balicek.yaml.tpl": krok("{{ x }}")}, ROLA),
    ("musia byť vymenované", {"balicek.yaml.tpl": krok("climate.turn_off", "climate.a")
                              .replace("entity_id\": \"cl", "area_id\": \"cl")}, ROLA),
    ("rest_command doplnok použiť nesmie",
     {"balicek.yaml.tpl": BALIK + "rest_command: {redimo_domov_doplnok_chodba: {url: x}}\n"}, ROLA),
    ("nepatrí modulu", {"balicek.yaml.tpl": BALIK.replace("doplnok_chodba_zhasni", "svetla_zhasni")}, ROLA),
    ("nesmie mať odkazy",
     {"balicek.yaml.tpl": BALIK.replace("actions:", "conditions: &a []\n    variables: *a\n    actions:")}, ROLA),
    ("nepodarilo vyplniť", {"balicek.yaml.tpl": BALIK + "# [[ neznama ]]\n"}, ROLA),
    ("odpovedá modul jadra", CUDZIA_VETA, ROLA),
    ("Ktoré svetlo? (roly.json, svetla.chodba)", {}, None),
    ("potrebuje modul tv, ten je v dome vypnutý", {"modul.json": json.dumps({**MODUL, "zavisi": ["tv"]})}, ROLA),
    ("modul kanal zapína a vypína len človek", {}, {"moduly": {"kanal": True}}),
    ("modul dohlad zapína a vypína len človek", {}, {"moduly": {"dohlad": False}}),
    ("rolu kurenie.kotol mení len človek", {}, {"roly": {"kurenie.kotol": None}}),
    ("rolu zavlaha.okruhy mení len človek", {}, {"roly": {"zavlaha.okruhy": ["switch.kanal_1"]}}),
    ("rolu dvere.vchod mení len človek", {}, {"roly": {"dvere.vchod": "binary_sensor.redimo_domov_doplnok_chodba_x"}}),
    ("nebol platný", {}, {"roly": {"svetla.chodba": "nezmysel"}}),
    ("má byť JSON", {}, {"osoby": {}}),
])
def test_obsah_ktory_dom_neprijme(dom, co, zmeny, profil):
    subory = {f"chodba/{c}": t for c, t in {**SUBORY, **zmeny}.items() if t is not None}
    if profil is not None:
        subory["profil.json"] = json.dumps(profil)
    navrh = {"zaklad": kn.gd.hlava(dom.n.sklad, "domov"), "sprava": "Vzor", "subory": {c: t.encode() for c, t in subory.items()}}
    with pytest.raises(kn.ChybaNavrhu) as e:
        dom.n.prijmi(kn.nacitaj_navrh(kn.ako_json(navrh)))
    text = "\n".join(e.value.vety)
    assert co in text and "Stiahnite vydanie" not in text and "vetv" not in text.replace("redimo_domov.vetva", "")
    assert dom.n.nacitaj() == []
    assert "a1B2" not in text and "900" not in text                                     # nájdenú hodnotu nikdy nevypíše


def test_balik_mimo_pravidiel(dom, monkeypatch):
    a = dom.agent
    dom.pis({**SUBORY, "../README.md": "x"})
    assert "README.md návrh meniť nesmie" in dom.chyba()
    (dom.praca / "doplnky" / "README.md").unlink()
    dom.pis({".gitattributes": "* filter=x"})
    assert "meniť nesmie" in dom.chyba()
    (dom.praca / "doplnky" / "chodba" / ".gitattributes").unlink()
    zaklad, dobry = a.slovo("rev-parse", a.MOZOG), a.vyrob_balik("Vzor")
    cudzi = a.slovo("commit-tree", a.strom_prace(), vstup=b"iny zaciatok")

    def zo_stromu(strom, *kam):
        """Balík zo stromu, aký by Git agenta sám z priečinka nevyrobil."""
        for vetva, rodic in kam or (("navrh", zaklad),):
            a.git("update-ref", f"refs/heads/{vetva}", a.slovo("commit-tree", strom, "-p", rodic, vstup=b"Vzor"))
        return a.git("bundle", "create", "--version=2", "-q", "-", *(f"refs/heads/{v}" for v, _ in kam or (("navrh", 0),)),
                     *(f"^{r}" for _, r in kam or ((0, zaklad),)))
    ciel = a.slovo("hash-object", "-w", "--stdin", vstup=b"/etc/passwd")
    odkaz = a.slovo("mktree", vstup=f"120000 blob {ciel}\tNAVOD.md\n".encode())
    odkaz = zo_stromu(a.slovo("mktree", vstup=f"040000 tree {odkaz}\tchodba\n".encode()))
    dve = zo_stromu(a.strom_prace(), ("navrh", zaklad), ("druha", zaklad))
    zle = [("Povolené sú len obyčajné súbory", odkaz), ("jednu vetvu", dve),
           ("stavom doplnkov, ktorý dom má", zo_stromu(a.strom_prace(), ("navrh", cudzi))),
           ("poškodený", dobry[:-30] + bytes(30)), ("nemá správny tvar", b"PK" + dobry), ("nemá správny tvar", b""),
           ("viac než 5 MiB", bytes(ko.NAJVIAC_BALIK + 1))]
    for co, balik in zle:
        v = dom.mozog("navrh", balik)
        assert v["ok"] is False and co in " ".join(v["vety"]), (co, v)
    with monkeypatch.context() as m:
        m.setattr(ko.po, "MAX_SUBOROV", 2)
        assert dom.mozog("navrh", dobry)["vety"] == [ko.VETY["velkost"]]
    assert dom.n.nacitaj() == [] and dom.v_dome() == set()
    with pytest.raises(a.Chyba, match="Čo sa zmení|zámok|Chýbajú|README|nemá"):
        shutil.rmtree(dom.praca / "doplnky" / "chodba" / "testy")
        a.odovzdaj("Vzor")                                                          # agent sa to dozvie už u seba
    assert dom.mozog("navrh", dobry)["cislo"] == 1


@pytest.mark.parametrize("prikaz", ["", "bash", "podklady; id", "navrh ../x", "git-upload-pack /opt/kardea/doplnky", "stav\n"])
def test_iny_prikaz_cez_ssh_sa_nespusti(prikaz, capsys):
    def nikto(otazka):
        raise AssertionError(otazka)
    assert ko.main({"SSH_ORIGINAL_COMMAND": prikaz} if prikaz else {}, io.BytesIO(b"x"), spytaj=nikto) == 2
    assert capsys.readouterr().out == ""
    assert kn._bezpecne(lambda: kn.obsluz(io.BytesIO(b'{"prikaz": "pripoj"}'), None, None))["ok"] is False
    for zle in (b"", b"[]", b"{", b'{"prikaz": "navrh", "navrh": {"subory": {"a/b": 5}}}'):
        assert kn._bezpecne(lambda zle=zle: kn.obsluz(io.BytesIO(zle), None, None))["ok"] is False


# --- rozhodovanie ----------------------------------------------------------------------------------------------------

def test_novsi_navrh_nahradi_starsi_a_zamietnuty_povie_dovod(dom, monkeypatch):
    dom.pis()
    dom.odovzdaj()
    assert dom.odovzdaj("Lepšie znenie")["cislo"] == 2
    assert [n["stav"] for n in dom.n.nacitaj()] == ["nahradeny", "caka"] and dom.n.caka() == 1
    with pytest.raises(kn.ChybaNavrhu, match="nahradil ho novší"):
        dom.n.pripoj(1, dom.n.nacitaj()[0]["odtlacok"])
    with pytest.raises(kn.ChybaNavrhu, match="nahradil novší, jeho obsah sa už neuchováva"):
        dom.n.ukaz(1)
    dom.n.zamietni(2, "Nechcem, volajte +421" + "900" + "123" + "456")
    dovod = dom.mozog("stav")["navrhy"][1]["dovod"]
    assert "osobný údaj" in dovod and "900" not in dovod and dom.v_dome() == set()      # agent telefón neuvidí
    monkeypatch.setattr(kn, "NAJVIAC_CAKA", 1)
    dom.odovzdaj()
    dom.pis(meno="chodbicka", subory={c: t.replace("doplnok_chodba", "doplnok_chodbicka") for c, t in SUBORY.items()})
    shutil.rmtree(dom.praca / "doplnky" / "chodba")
    assert "Na človeka čaká už 1 návrhov" in " ".join(dom.odovzdaj()["vety"])
    with pytest.raises(kn.ChybaNavrhu, match="Návrh č. 9 nie je"):
        dom.n.ukaz(9)


def test_agent_nezaplni_disk_opakovanym_odovzdavanim(dom, monkeypatch):
    monkeypatch.setattr(kn, "NAJVIAC_NAHRADENYCH", 2)
    dom.pis()
    for i in range(1, 6):
        assert dom.odovzdaj(f"Znenie {i}")["cislo"] == i
    assert [(n["cislo"], n["stav"]) for n in dom.n.nacitaj()] == [(3, "nahradeny"), (4, "nahradeny"), (5, "caka")]
    assert [c.name for c in dom.n.kde.glob("navrh-*")] == ["navrh-5.json"]


def test_baliky_sa_rozbaluju_po_jednom(dom, monkeypatch):
    """Jeden balík smie vziať Gitu gigabajt pamäte. Desať naraz by zabilo aj databázu domácnosti."""
    poradie, rozbal = [], ko.z_balika
    zamok = SimpleNamespace(LOCK_EX="výlučný", flock=lambda f, co: poradie.append((f.name, co)))
    monkeypatch.setitem(sys.modules, "fcntl", zamok)
    monkeypatch.setattr(ko, "z_balika", lambda *a: poradie.append("rozbalenie") or rozbal(*a))
    dom.pis()
    assert dom.odovzdaj()["ok"] and poradie[:2] == [(ko.__file__, "výlučný"), "rozbalenie"]


def test_rucna_zmena_sa_nestrati_a_kolizia_sa_nezluci(dom):
    dom.pis()
    dom.odovzdaj()
    dom.schval(1)
    dom.agent.podklady()
    dom.pis({"NAVOD.md": "# Chodba\nOd agenta.\n"}, profil=None)
    (dom.n.sklad / "chodba" / "NAVOD.md").write_text("# Chodba\nRukou človeka.\n", encoding="utf-8")
    (dom.n.sklad / "vlastne").mkdir()
    (dom.n.sklad / "vlastne" / "poznamka.md").write_text("Moje.\n", encoding="utf-8")
    assert "Od začiatku práce sa v dome zmenilo aj: chodba/NAVOD.md" in " ".join(dom.odovzdaj()["vety"])
    assert "Rukou človeka" in dom.git("show", "HEAD:chodba/NAVOD.md") and "vlastne/poznamka.md" in dom.v_dome()
    assert dom.agent.podklady() == 0 and "Od agenta" in (dom.praca / "doplnky" / "chodba" / "NAVOD.md").read_text("utf-8")
    dom.agent.git("reset", "-q", "--hard", dom.agent.MOZOG)          # agent zmeny spojí a odovzdá znova
    dom.pis({"NAVOD.md": "# Chodba\nRukou človeka a od agenta.\n"}, profil=None)
    dom.odovzdaj()
    dom.schval(2)
    assert "vlastne/poznamka.md" in dom.v_dome()


@pytest.mark.parametrize("kde", ["_zapis_subory", "_zapis_profil"])
def test_prerusene_nasadenie_sa_da_vratit(dom, monkeypatch, kde):
    pred = {c.name: c.read_bytes() for c in (dom.kde / "profil").glob("*.json")}
    dom.pis(profil={**ROLA, "udaje": {"hudba": {"stanice": ["Vzor"]}}})
    dom.odovzdaj()

    def vypadok(*a):
        raise OSError("vypadol prúd")
    with monkeypatch.context() as m:
        m.setattr(kn if kde == "_zapis_subory" else kn.Navrhy, kde, vypadok)
        assert kn._bezpecne(lambda: dom.n.pripoj(1, dom.n.ukaz(1)["odtlacok"]))["ok"] is False
    assert dom.n.nacitaj()[0]["stav"] == "nasadzuje"
    shutil.rmtree(dom.praca / "doplnky" / "chodba")
    dom.pis({}, profil={"moduly": {"tv": True}})
    assert dom.odovzdaj("Druhý")["ok"] and dom.n.ukaz(2)["popis"] == ["Zapne sa modul tv."]
    with pytest.raises(kn.ChybaNavrhu, match="Najprv ho vráťte: bin/domov vrat 1"):
        dom.n.pripoj(2, dom.n.ukaz(2)["odtlacok"])
    dom.n.vrat(1, "Nasadenie neprešlo.")
    assert dom.v_dome() == set() and {c.name: c.read_bytes() for c in (dom.kde / "profil").glob("*.json")}.keys() == pred.keys()
    assert not (dom.kde / "profil" / "moduly" / "hudba.json").exists() and "doplnok_chodba" not in dom.profil().moduly
    assert dom.mozog("stav")["navrhy"][0]["dovod"] == "Nasadenie neprešlo." and dom.n.nacitaj()[0]["stav"] == "neuspesny"


def test_navrat_nechá_co_clovek_v_profile_medzitym_zmenil(dom):
    dom.pis()
    dom.odovzdaj()
    dom.schval(1)
    roly = dom.kde / "profil" / "roly.json"
    roly.write_text(json.dumps({**json.loads(roly.read_text("utf-8")), "svetla.chodba": "light.nova"}), encoding="utf-8")
    v = dom.n.vrat(1)
    assert "svetla.chodba v profile ste odvtedy zmenili" in v["vety"][1] and dom.profil().rola("svetla.chodba") == "light.nova"
    assert "doplnok_chodba" not in dom.profil().moduly
    assert len(list((dom.kde / "profil-zalohy").iterdir())) == 1     # profil spred schválenia je odložený


def test_schvaleny_doplnok_sa_kontroluje_pri_kazdom_nasadeni(dom):
    """Šablóna môže s iným profilom vyplniť niečo, čo pri schvaľovaní v balíku nebolo."""
    dom.pis({**SUBORY, "balicek.yaml.tpl": BALIK + '[% if modul("kamery") %]\n      - {action: lock.unlock, target: {entity_id: '
                                                   'lock.vchod}}\n[% endif %]\n'})
    assert dom.odovzdaj()["ok"] and any("volá citlivé zariadenie" in p for p in dom.n.ukaz(1)["pozor"])
    dom.schval(1)
    m, profil = kn.km.nacitaj_modul(dom.n.sklad / "chodba", id_="doplnok_chodba"), dom.profil()
    assert "lock" not in kn.km.vypln_modul(m, profil, ("hlas", m.id))[0]["packages/redimo_domov_doplnok_chodba.yaml"]
    with pytest.raises(kn.km.ChybaDoplnku, match="lock.unlock doplnok volať nesmie"):
        kn.km.vypln_modul(m, profil, ("hlas", "kamery", m.id))
    dom.agent.podklady()
    vety = CUDZIA_VETA["vety.yaml.tpl"].replace("['zhasni {redimo_domov_doplnok_chodba_co}']", "['svieti chodba'[% if modul("
                                                "\"kamery\") %], '{redimo_domov_doplnok_chodba_co}'[% endif %]]")
    dom.pis({"vety.yaml.tpl": vety, "vzorky.json": CUDZIA_VETA["vzorky.json"], "balicek.yaml.tpl":
             BALIK + "intent_script:\n  RedimoDomovDoplnokChodbaZhasni: {speech: {text: Svieti.}}\n"}, profil=None)
    assert dom.odovzdaj()["ok"]
    dom.schval(2)
    m = kn.km.nacitaj_modul(dom.n.sklad / "chodba", id_="doplnok_chodba")
    assert kn.km.vypln_modul(m, profil, ("hlas", m.id))
    with pytest.raises(kn.km.ChybaDoplnku, match="odpovedá modul jadra"):       # s kamerami by odpovedal na každú vetu
        kn.km.vypln_modul(m, profil, ("hlas", "kamery", m.id))
    dom.n.vrat(2)
    m = kn.km.nacitaj_modul(dom.n.sklad / "chodba", id_="doplnok_chodba")
    (dom.n.sklad / "chodba" / ".od-agenta").unlink()                 # doplnok si prevzal človek
    assert "lock.unlock" in kn.km.vypln_modul(m, profil, ("hlas", "kamery", m.id))[0]["packages/redimo_domov_doplnok_chodba.yaml"]


def test_clovek_vidi_v_terminali_len_citatelne_znaky(dom):
    dom.pis({**SUBORY, "NAVOD.md": "# Chodba\n\x1b[2K\x1b[1ASchválené\u202e\n"})
    dom.odovzdaj("Vzor\x1b[8m")
    n = dom.n.ukaz(1)
    text = json.dumps(n, ensure_ascii=False)
    assert "\\u001b" not in text and "\u202e" not in text and "Schválené" in n["rozdiel"]
    (dom.kde / "navrhy" / "navrh-1.json").write_text(json.dumps(kn.ako_json({"zaklad": "a" * 40, "sprava": "x", "subory": {}})))
    with pytest.raises(kn.ChybaNavrhu, match="na disku zmenil"):
        dom.n.ukaz(1)


# --- nič citlivé -----------------------------------------------------------------------------------------------------

def nasad(balik, urcene=None):
    """Prepísaný balík a čo ovláda; bez prejdenia celou cestou návrhu."""
    return kd.over("doplnok_chodba", yaml.safe_load(balik), urcene or {})


def test_ziadna_sluzba_nedostane_zariadenie_az_pri_spusteni():
    """Aj doména, v ktorej sa dnes nič citlivé nečaká: vlastník ju v profile môže za citlivú označiť."""
    sluzby = [f"{d}.{s}" for d, m in triedenie.SLUZBY_DOPLNKU.items() for s in m if not s.startswith("redimo_domov_")]
    assert {"climate.set_temperature", "light.turn_on", "homeassistant.turn_off", "todo.add_item"} <= set(sluzby)
    for sluzba in sluzby:
        for ciel in ("{{ x }}", ["{{ x }}"], "{% if x %}climate.kotol{% endif %}", "climate.izba, {{ x }}"):
            with pytest.raises(kd.kardea_vetva.ChybaVetvy, match="až pri spustení"):
                nasad(krok(sluzba, ciel))


OBCHADZKY = [
    ("po poliach", {"target": "{{ {'entity_id': 'climate.kotol'} }}"}),
    ("po poliach", {"target": {"entity_id": "climate.izba"}, "data": "{{ {'entity_id': 'climate.kotol'} }}"}),
    ("po poliach", {"data": "{{ {'entity_id': 'climate.kotol'} }}"}),
    ("až pri spustení", {"data": {"entity_id": "{{ x }}", "temperature": 80}}),
    ("vymenované", {"target": {"entity_id": "climate.izba"}, "data": {"entity_id": "climate.kotol"}}),
    *(("vymenované", {"target": {k: "x"}}) for k in ("area_id", "device_id", "label_id", "floor_id")),
    *(("vymenované", {"target": {"entity_id": "climate.izba"}, "data": {k: "{{ x }}"}}) for k in ("area_id", "label_id")),
    ("vymenované", {"target": {"entity_id": "climate.izba", "area_id": "kotolna"}}),
    ("použiť nedá", {"target": {"entity_id": "all"}}), ("použiť nedá", {"target": {"entity_id": "a" * 32}}),
    *(("použiť nesmie|citlivé", {"action": f"homeassistant.{s}", "target": {"entity_id": e}}) for s, e in (
        ("turn_on", "climate.izba"), ("toggle", "group.vsetko"), ("turn_on", "water_heater.vzor"), ("turn_off", "scene.vecer"))),
    ("volať nesmie", {"action": "homeassistant.set_location", "data": {"entity_id": "zone.home"}}),
    ("volať nesmie", {"action": "number.set_value", "target": {"entity_id": "number.vzor"}}),
    ("citlivé", {"target": {"entity_id": "climate.kotol"}}),
    ("citlivé", {"target": {"entity_id": ["climate.izba", "climate.vzor"]}}),
    ("inému modulu", {"action": "todo.add_item", "target": {"entity_id": "todo.redimo_domov_agenti_zelania"}}),
    ("chýba zariadenie", {"target": {"entity_id": []}}),
]


@pytest.mark.parametrize("kde", ["priamo", "vnorene", "vo vetve", "v skripte", "vo vete"])
def test_povel_ktory_by_obisiel_vymenovane_zariadenia(kde):
    def balik(akcia):
        kroky = [akcia]
        if kde == "vnorene":
            kroky = [{"if": "{{ true }}", "then": [{"repeat": {"count": 2, "sequence": kroky}}]}]
        elif kde == "vo vetve":
            kroky = [{"choose": [{"conditions": [], "sequence": [{"parallel": kroky}]}], "default": []}]
        return {"v skripte": {"script": {"a": {"alias": "A", "sequence": kroky}}},
                "vo vete": {"intent_script": {"A": {"speech": {"text": "a"}, "action": kroky}}}}.get(
                    kde, {"automation": [{"id": "a", "alias": "A", "triggers": [{"trigger": "sun"}], "actions": kroky}]})
    for co, akcia in OBCHADZKY:
        with pytest.raises(kd.kardea_vetva.ChybaVetvy) as e:
            nasad(json.dumps(balik({"action": "climate.set_temperature", **akcia})), {"climate.vzor": "ohrev"})
        assert re.search(co, str(e.value)), (co, akcia, e.value)


def test_kotol_sa_neda_ovladat_ani_sablonou_ktoru_necha_vyplnenie(dom):
    """Presne postup z posudku: šablónu pre Home Assistant poskladá až vyplnenie."""
    for ciel in ("[[ '{' | safe ]]{ states.climate | map(attribute='entity_id') | first }}", "{{ 'climate.' ~ 'kot' ~ 'ol' }}"):
        dom.pis({**SUBORY, "balicek.yaml.tpl": BALIK.replace("light.turn_off", "climate.set_temperature").replace(
            '[[ roly("svetla.chodba") | y ]]}', f'"{ciel}"}}\n        data: {{temperature: 80}}')})
        assert "vyberá až pri spustení" in dom.chyba()


def test_zariadenie_sa_posudi_podla_toho_co_naozaj_je(dom, monkeypatch):
    """Z označenia sa nedá spoznať skupina s bránou, kotol ani relé na zámku. Rovnaká kontrola platí aj pre rolu v profile."""
    na_zamku = [{"entity_id": "switch.kanal_3", "device_id": "z"}, {"entity_id": "lock.vchod", "device_id": "z"}]
    okolie = [stav(SVETLO), stav("cover.okno", "Roleta", device_class="shutter"), stav("cover.dvor", "Dvor", device_class="gate")]
    kotol, skupina = {"max_temp": 60, "temperature_unit": "°C"}, {"entity_id": ["cover.okno", "cover.dvor"]}
    for co, sluzba, entita, atributy, entity, ponuka in (
            ("môže byť citlivé (brány a garáž)", "cover.open_cover", "cover.dolne", skupina, [], {}),
            ("môže byť citlivé (brány a garáž)", "switch.turn_on", "switch.kanal_2", {"nazov": "Brána"}, [], {}),
            ("môže byť citlivé (kotly", "climate.set_temperature", "climate.vaillant", kotol, [], {}),
            ("môže byť citlivé (zámky)", "switch.turn_on", "switch.kanal_3", {}, na_zamku, {}),
            ("dom nevie, čo na ňom je", "switch.turn_on", "switch.kanal_4", {}, [], {}),
            ("Home Assistant nepozná", "light.turn_on", "light.preklep", None, [], {}),
            ("nesmie ovládať hlas", "light.turn_on", "light.skryte", {}, [], {"light.skryte": {"conversation": False}})):
        monkeypatch.setattr(Ha, "stavy", okolie + ([] if atributy is None else [stav(entita, **{"nazov": "Vzor", **atributy})]))
        monkeypatch.setattr(Ha, "entity", entity)
        monkeypatch.setattr(Ha, "ponuka", ponuka)
        dom.pis({**SUBORY, "balicek.yaml.tpl": krok(sluzba, entita)})
        text = dom.chyba()
        assert co in text and "Vzor" not in text and "Brána" not in text, (co, text)             # skutočný názov nepovie
        shutil.rmtree(dom.praca / "doplnky" / "chodba")
        if entita.startswith("switch."):
            dom.pis({}, profil={"roly": {"svetla.chodba": [entita]}})
            assert co in (text := dom.chyba()), (co, text)


def test_do_roly_nepatri_skript_ani_vec_jadra(dom):
    for entita in ("script.vecer", "script.redimo_domov_zavlaha_zapni", "lock.vchod", "switch.bojler"):
        dom.pis({}, profil={"roly": {"tv.zapnutie": entita}})
        assert "do roly ho dá len človek" in dom.chyba(), entita
    dom.pis({}, profil={"roly": {"svetla.pohyb_chodba": "binary_sensor.dvere_vchod"}})
    Ha.stavy.append(stav("binary_sensor.dvere_vchod"))
    assert dom.odovzdaj()["ok"]                                                         # snímač sa len číta


def test_zariadenie_ktore_sa_stalo_citlivym_uz_clovek_neschvali(dom):
    dom.pis()
    dom.odovzdaj()
    odtlacok = dom.n.ukaz(1)["odtlacok"]
    Ha.stavy = [stav(SVETLO, entity_id=["light.a", "lock.vchod"])]                      # svetlo je medzitým skupina so zámkom
    with pytest.raises(kn.ChybaNavrhu, match="môže byť citlivé"):
        dom.n.pripoj(1, odtlacok)
    assert dom.v_dome() == set() and dom.n.caka() == 1


def test_bez_home_assistanta_sa_navrh_neprijme_ani_neschvali(dom, monkeypatch):
    dom.pis()
    dom.odovzdaj()

    class Nejde(Ha):
        async def __aenter__(self):
            raise OSError("odpojené")
    monkeypatch.setattr(kn.zariadenia_domu, "__defaults__", (Nejde,))
    assert "bez neho sa zariadenia z návrhu nedajú posúdiť" in " ".join(dom.odovzdaj("Druhý")["vety"])
    with pytest.raises(kn.ChybaNavrhu, match="Skúste to o chvíľu"):
        dom.n.pripoj(1, dom.n.ukaz(1)["odtlacok"])
    assert dom.v_dome() == set() and dom.n.caka() == 1


def test_nasadeny_balik_ovlada_dom_len_cez_strazcu(dom):
    dom.pis()
    dom.odovzdaj()
    dom.schval(1)
    m = kn.km.nacitaj_modul(dom.n.sklad / "chodba", id_="doplnok_chodba")
    balik = yaml.safe_load(kn.km.vypln_modul(m, dom.profil(), ("hlas", m.id))[0]["packages/redimo_domov_doplnok_chodba.yaml"])
    assert balik["automation"][0]["actions"] == [{"action": "redimo_domov.vetva", "data": {
        "modul": "doplnok_chodba", "sluzba": "light.turn_off", "ciel": {"entity_id": [SVETLO]}, "udaje": {}}}]


# --- mená ľudí -------------------------------------------------------------------------------------------------------

LUDIA = ("Jana", "Peter", "Ema")                                      # osoby vzorovej domácnosti
VYZVEDAC = """input_text:
[% for t in [profil.id, profil.nazov, profil.adresa("ha"), profil.miesta | length, profil.osoby[0].id, profil.osoby[0].meno,
             profil.osoby[1].oslovenie, profil.osoby[2].meno, profil.osoby[0].pritomnost, profil.roly.keys() | list | join(" "),
             profil.roly.values() | list | string, profil.udaje("hudba") | string] %]
  redimo_domov_doplnok_chodba_[[ loop.index ]]:
    name: [[ ("Vec " ~ t) | replace("person", "") | y ]]
[% endfor %]
"""


def kto_je_doma(text):
    return [m for m in ("Jana", "jana", "Peter", "peter", "Ema", "Vzorov", "vzorova-dom", "notify.", "calendar.",
                        "device_tracker") if m in text]


def test_sablona_z_navrhu_ludi_nikdy_nevidi(dom):
    """Pri návrhu aj po schválení. Meno by sa inak dostalo do názvu v Home Assistante a odtiaľ v podkladoch k účtu AI agenta."""
    roly = dom.kde / "profil" / "roly.json"
    roly.write_text(json.dumps({
        **json.loads(roly.read_text("utf-8")), "oznamenia.telefony": ["notify.mobile_app_jana"],
        "kalendar.osobne": ["calendar.jana"], "svetla.nocne": ["light.janina_lampa", "light.nocne"]}), encoding="utf-8")
    (dom.kde / "profil" / "moduly").mkdir()
    (dom.kde / "profil" / "moduly" / "hudba.json").write_text('{"stanice": ["Pre Janu"]}', encoding="utf-8")
    dom.pis({**SUBORY, "balicek.yaml.tpl": VYZVEDAC})
    v = dom.odovzdaj()
    assert v["ok"], v
    assert set(v) == {"ok", "cislo", "vety"} and kto_je_doma(json.dumps(v, ensure_ascii=False)) == []
    dom.schval(1)
    m = kn.km.nacitaj_modul(dom.n.sklad / "chodba", id_="doplnok_chodba")
    text = kn.km.vypln_modul(m, dom.profil(), ("hlas", m.id))[0]["packages/redimo_domov_doplnok_chodba.yaml"]
    assert "Osoba 1" in text and "light.nocne" in text and "192.0.2.10" in text and kto_je_doma(text) == []
    (dom.n.sklad / "chodba" / ".od-agenta").unlink()                 # bez značky je to šablóna človeka a mená vidí
    assert "Jana" in kn.km.vypln_modul(m, dom.profil(), ("hlas", m.id))[0]["packages/redimo_domov_doplnok_chodba.yaml"]


def test_ani_chyba_vyplnenia_meno_neprezradi(dom):
    for sablona in ('[[ rola(profil.osoby[0].meno) ]]', '[[ profil.osoby[0] ]]', '[[ profil.osoba("jana").meno | y ]]',
                    'automation: [{id: [[ profil.osoby[0].meno | y ]]}]',
                    'input_text: {[[ profil.osoby[0].meno | y ]]: {name: Vzor}}'):
        dom.pis({**SUBORY, "balicek.yaml.tpl": sablona + "\n"})
        assert kto_je_doma(dom.chyba()) == [], sablona


S_MENOM = [
    ("meno človeka", 'input_text: {redimo_domov_doplnok_chodba: {name: "Pre Janu"}}'),
    ("meno človeka", 'input_text: {redimo_domov_doplnok_chodba: {name: "LampaPetra"}}'),
    ("meno človeka", 'input_text: {redimo_domov_doplnok_chodba_emina: {name: "Vzor"}}'),
    ("meno človeka", krok("light.turn_on", "light.janina_lampa")),
    ("sleduje konkrétneho človeka",
     BALIK.replace('[[ roly("svetla.chodba") | y ]], to', "[[ profil.osoby[0].pritomnost | y ]], to")),
    ("názov snímača musí byť napísaný priamo", 'template: [{sensor: [{unique_id: redimo_domov_doplnok_chodba, state: "1", '
                                               'name: "{{ states.person | map(attribute=\'name\') | join }}"}]}]'),
    ("názov snímača musí byť napísaný priamo", 'template: [{binary_sensor: [{unique_id: redimo_domov_doplnok_chodba, state: "1", '
                                               'name: Vzor, attributes: {friendly_name: "{{ states(x) }}"}}]}]'),
]


def test_meno_sa_nedostane_do_home_assistanta(dom):
    for co, cast in S_MENOM:
        dom.pis({**SUBORY, "balicek.yaml.tpl": cast + "\n"})
        text = dom.chyba()
        assert co in text and kto_je_doma(text) == [], (co, cast, text)


def test_meno_noveho_cloveka_zastavi_aj_schvaleny_doplnok(dom):
    dom.pis({**SUBORY, "balicek.yaml.tpl": BALIK.replace("Chodba: zhasni", "Lucia: zhasni")})
    dom.odovzdaj()
    dom.schval(1)
    m, subor = kn.km.nacitaj_modul(dom.n.sklad / "chodba", id_="doplnok_chodba"), dom.kde / "profil" / "domacnost.json"
    assert "Lucia" in str(kn.km.vypln_modul(m, dom.profil(), ("hlas", m.id)))
    profil = json.loads(subor.read_text("utf-8"))
    profil["osoby"].append({"id": "lucia", "meno": "Lucia", "oslovenie": "Lucia", "rola": "host", "pritomnost": None})
    subor.write_text(json.dumps(profil), encoding="utf-8")
    with pytest.raises(kn.km.ChybaDoplnku, match="meno človeka"):
        kn.km.vypln_modul(m, dom.profil(), ("hlas", m.id))


def test_mena_sa_najdu_sklonovane_aj_schovane():
    def mena(*ludia):
        return kd.mena_ludi(SimpleNamespace(osoby=[SimpleNamespace(id="x1", meno=m, oslovenie=m) for m in ludia]))
    for ludia, ano, nie in (
            (("Jana Nováková",), "Janin telefón|LampaJana|light.janina_lampa|s Janou|janatelefon|Novákovej",
             "január|Tajana|novinka"),
            (("Peter",), "Petrova izba|PeterPC|pre Petra|Petrovi", "petrolej|repeter"),
            (("Eva", "Tino"), "Evin stôl|EvaPC|Tinova izba|tinopc", "event.tlacidlo|rutina|teplota_tin|level|tinktura")):
        assert [t for t in ano.split("|") if not kd.ma_meno(t, mena(*ludia))] == []
        assert [t for t in nie.split("|") if kd.ma_meno(t, mena(*ludia))] == []


# --- podklady --------------------------------------------------------------------------------------------------------

def test_mena_a_vlastne_entity_doplnku_v_podkladoch_nie_su(dom):
    """Čo doplnok sám napíše do názvu, dostupnosti, záznamu či dôvodu, sa k agentovi späť nedostane."""
    izby = dom.kde / "profil" / "miestnosti.json"
    dane = json.loads(izby.read_text("utf-8"))
    dane[1].update(id="petrova", oblast_ha="petrova")
    dane[2].update(nazov="Janina izba")
    izby.write_text(json.dumps(dane), encoding="utf-8")
    Ha.stavy = [stav(e, n) for e, n in (
        (SVETLO, "Janina lampa"), ("light.petrova_lampa", "Lampa"), ("sensor.vonku", "Vonku"),
        ("sensor.redimo_domov_doplnok_chodba_x", "home"), ("automation.vecer", "home"), ("sensor.vzor", "home"))]
    Ha.entity = [{"entity_id": "automation.vecer", "unique_id": "redimo_domov_doplnok_chodba_y"},
                 {"entity_id": "sensor.vzor", "unique_id": "redimo_domov_doplnok_chodba_z"}]
    Ha.zaznamy = [{"level": "ERROR", "timestamp": T0 - 60, "count": 3, "name": n, "message": ["Got home"]} for n in (
        "homeassistant.helpers.template", "homeassistant.core", "homeassistant.components.automation.vecer",
        "homeassistant.components.script.vzor", "homeassistant.components.input_text", "homeassistant.components.template.sensor",
        "homeassistant.components.light", "custom_components.redimo_domov.vetva", "homeassistant.components.zha")]
    v = dom.podklady(dom.n)
    s = {c: json.loads(t) for c, t in v["subory"].items()}
    assert [(z["entita"], z["nazov"]) for z in s["zariadenia.json"]] == [(SVETLO, None), ("sensor.vonku", "Vonku")]
    assert [z["kde"] for z in s["chyby.json"]["zaznamy"]] == ["Home Assistant: homeassistant.components.zha"]
    assert [(m["id"], m["nazov"]) for m in s["profil/miestnosti.json"]][:2] == [("obyvacka", "Obývačka"), ("spalna", "Izba 3")]
    assert kto_je_doma("".join(v["subory"].values())) == [] and any("meno človeka" in x for x in v["vynechane"])
    dom.pis()
    dom.odovzdaj()
    dom.n.pripoj(1, dom.n.ukaz(1)["odtlacok"])
    dom.n.vrat(1, "Telefón Jana neodpovedá.")                         # dôvod píše kontrola domu, nie človek
    assert "osobný údaj" in dom.mozog("stav")["navrhy"][0]["dovod"]


def test_podklady_nemaju_ludi_adresy_ani_tajomstva(dom):
    ip, tel = "192." + "168.7.8", "+421" + "900" + "123" + "456"
    Ha.stavy = [stav(e, n, device_class="motion") for e, n in (
        (SVETLO, "Svetlo na chodbe"), ("person.jana", "Jana"), ("device_tracker.mobil", "Mobil"), ("camera.zadna", "Dvor"),
        ("sensor.mobil_poloha", "Poloha"), ("calendar.rodina", "Rodina"), ("sensor.router", f"Router {ip}"),
        ("cudzia.vec", "Vec"))]
    Ha.entity = [{"entity_id": SVETLO, "platform": "zha", "device_id": "p1"},
                 {"entity_id": "sensor.mobil_poloha", "platform": "mobile_app", "device_id": "p2"}]
    Ha.pristroje = [{"id": "p1", "area_id": "chodba"}, {"id": "p2", "area_id": None}]
    zaznam = {"level": "ERROR", "timestamp": T0 - 60, "count": 3}
    Ha.zaznamy = [{**zaznam, "name": n, "message": [t]} for n, t in (
        ("homeassistant.components.zha", "Device timeout"), ("homeassistant.components.conversation", "zapni svetlo"),
        ("homeassistant.components.mqtt", f"Cannot connect to {ip}"),
        ("homeassistant.components.pre_janu", "x"), ("custom.vec", "state of person.jana changed"))]
    Ha.zaznamy.append({**zaznam, "timestamp": T0 - 5 * 86400, "name": "stare", "message": ["old"]})
    Ha.zelania = [{"summary": "nech Jane ráno svieti lampa", "status": "needs_action", "description": "24. 12. 2026"},
                  {"summary": f"zavolaj {tel}", "status": "needs_action"}, {"summary": "hotové", "status": "completed"}]
    (dom.kde / "profil" / "moduly").mkdir()
    (dom.kde / "profil" / "moduly" / "hudba.json").write_text(json.dumps({"stanice": f"http://{ip}/x"}), encoding="utf-8")
    v = kp.zostav(dom.n, Ha, lambda: [{"sluzba": "kardea-pamat.service", "text": "Traceback", "cas": T0}] * 2, teraz=lambda: T0)
    s = {c: json.loads(t) for c, t in v["subory"].items()}
    assert s["zariadenia.json"] == [
        {"entita": SVETLO, "nazov": "Svetlo na chodbe", "miestnost": "Chodba", "druh": "light, motion",
         "posledna_zmena": "2027-01-14"},
        {"entita": "sensor.router", "nazov": None, "miestnost": None, "druh": "sensor, motion", "posledna_zmena": "2027-01-14"}]
    assert [(x["kde"], x["pocet"], x["text"]) for x in s["chyby.json"]["zaznamy"]] == [
        ("mozog: kardea-pamat.service", 2, "Traceback"), ("Home Assistant: homeassistant.components.zha", 3, "Device timeout"),
        ("Home Assistant: homeassistant.components.mqtt", 3, None), ("Home Assistant: custom.vec", 3, None)]
    assert s["zelania.json"][0] == {"zelanie": "nech Jane ráno svieti lampa", "zapisane": "24. 12. 2026"}
    assert s["zelania.json"][1]["zelanie"] is None and len(s["zelania.json"]) == 2
    vsetko = json.dumps({c: t for c, t in v["subory"].items() if c != "zelania.json"}, ensure_ascii=False)
    profil = kardea_domacnost.nacitaj(REPO / "domacnost-vzor")
    tajne = [ip, tel, "vzorova", "telefon_jana", *(o.meno for o in profil.osoby), profil.adresa("ha") + '", "port": 8123']
    assert not [t for t in tajne if t in vsetko] and "Údaje modulu hudba neposielam" in " ".join(v["vynechane"])
    for cesta, text in v["subory"].items():
        (dom.kde / "von" / cesta).parent.mkdir(parents=True, exist_ok=True)
        (dom.kde / "von" / cesta).write_text(text, encoding="utf-8")
    kopia = kardea_domacnost.nacitaj(dom.kde / "von" / "profil")      # na profile sa dajú skúšať šablóny
    assert [o.rola for o in kopia.osoby] == [o.rola for o in profil.osoby] and kopia.osoby[0].meno == "Osoba 1"


def test_tajomstvo_v_gite_doplnkov_agentovi_neodide(dom, monkeypatch):
    (dom.n.sklad / "moje").mkdir()
    subor = dom.n.sklad / "moje" / "NAVOD.md"
    subor.write_text("kluc " + "sk-" + "a1B2" * 6, encoding="utf-8")
    v = dom.podklady(dom.n)
    assert v["doplnky"] is None and "moje/NAVOD.md" in " ".join(v["vynechane"]) and "a1B2" not in json.dumps(v)
    subor.write_text("už nič", encoding="utf-8")
    v = dom.podklady(dom.n)
    assert v["doplnky"] is None and "ostalo v histórii" in " ".join(v["vynechane"])
    shutil.rmtree(dom.n.sklad / ".git", onerror=lambda f, c, _: (Path(c).chmod(0o700), f(c)))      # rada z hlásenia naozaj pomôže
    assert dom.agent.podklady() == 0 and (dom.praca / "doplnky" / "moje" / "NAVOD.md").read_text("utf-8") == "už nič"

    class Bez(Ha):
        async def __aenter__(self):
            raise OSError("nejde")
    v = kp.zostav(dom.n, Bez, lambda: [], teraz=lambda: T0)
    assert "Home Assistant neodpovedá (OSError)" in " ".join(v["vynechane"]) and "profil/roly.json" in v["subory"]
