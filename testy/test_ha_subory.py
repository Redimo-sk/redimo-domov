"""Zápis súborov do Home Assistanta: skutočné skripty nad dočasným priečinkom, falošné SSH a falošný Home Assistant."""
import asyncio
import io
import json
import os
import shutil
import subprocess
import sys
import time
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jadro" / "kardea" / "bin"))
import kardea_ha_priprava as priprava  # noqa: E402
import kardea_ha_subory as s  # noqa: E402

CONFIG = "# moja poznámka\ndefault_config:\n\nautomation: !include automations.yaml   # ručne\nheslo_wifi: !secret wifi"
BUDIK, VETY, MAKRA = ("packages/redimo_domov_budik.yaml", "custom_sentences/sk/redimo_domov_budik.yaml",
                      "custom_templates/redimo_domov.jinja")


def balik(cas="07:00", sprava="Vstávame."):
    return (f"input_datetime:\n  redimo_domov_budik_cas:\n    has_time: true\n    initial: '{cas}'\n"
            "automation:\n  - id: redimo_domov_budik\n    alias: Budík\n    triggers: [{trigger: time, at: '06:00'}]\n"
            f"    actions: [{{action: script.redimo_domov_povedz, data: {{text: '{sprava}'}}}}]\n")


def vety(veta="zobuď ma"):
    return f"language: sk\nintents:\n  RedimoDomovBudik:\n    data:\n      - sentences: ['{veta}']\n"


STRAZ, STRAZ_JSON = "custom_components/redimo_domov/straz.py", "custom_components/redimo_domov/translations/sk.json"
VSETKO = {BUDIK: balik(), VETY: vety(), MAKRA: "{% macro cas_slovom(x) %}{{ x }}{% endmacro %}\n"}
NOVE = {BUDIK: balik("08:00"), VETY: vety("vstávaj"), MAKRA: None}


def zvuk(posun=0):
    """Malý WAV, v ktorom sú všetky bajty aj dva konce riadka za sebou."""
    von = io.BytesIO()
    with wave.open(von, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(8000)
        w.writeframes(bytes((x + posun) % 256 for x in range(1024)) + b"\n\n")
    return von.getvalue()


ZVUK, NAJDI = "/media/redimo_domov/budik.wav", "media_source/resolve_media"
SO_ZVUKOM = {**VSETKO, ZVUK: zvuk()}


class Zabity(BaseException):
    """Program v tejto chvíli prestal existovať."""


class Poruchy:
    """Porucha pri n-tom kroku. Krok je príkaz cez SSH, volanie Home Assistanta alebo premenovanie súboru v skripte."""

    def __init__(self):
        self.krok, self.kde, self.ako = 0, None, None

    def nastav(self, kde=None, ako=("vypadok", "pred")):
        self.krok, self.kde, self.ako = 0, kde, ako

    def teraz(self, kedy):
        if kedy == "pred":
            self.krok += 1
        return self.krok == self.kde and self.ako[1] == kedy

    def chyba(self):
        return Zabity() if self.ako[0] == "zabity" else ConnectionResetError()


class FalosnyHa:
    """Drží si, čo má načítané. Načíta len to, čo by načítal skutočný Home Assistant pri danom volaní."""
    adresa = "192.0.2.10"
    OBNOVITELNE = {"automation", "script", "input_datetime", "template"}

    def __init__(self, koren, poruchy):
        self.koren, self.poruchy, self.volania, self.restarty = koren, poruchy, [], 0
        self.cas, self.pripojeny, self.stary, self.nabieha = datetime(2026, 1, 1, tzinfo=timezone.utc), True, 0, 0
        self.stavy, self.nudzovy, self.kontrola, self.odmieta = {}, lambda: False, lambda: {"result": "valid"}, {}
        self._nabehni()

    def subory(self):
        c = s._yaml((self.koren / "configuration.yaml").read_bytes()) or {}
        zapnute = (c.get("homeassistant") or {}).get("packages") == s.Znacka("!include_dir_named", "packages")
        baliky = {p.name: s._yaml(p.read_bytes()) for p in self.koren.glob("packages/*.yaml")} if zapnute else {}
        casti = {}
        for meno, obsah in baliky.items():
            for domena, hodnota in obsah.items():
                casti.setdefault(domena, {})[meno] = hodnota
        citaj = lambda vzor: {p.name: p.read_text() for p in self.koren.glob(vzor)}  # noqa: E731
        return {"casti": casti,"vety": citaj("custom_sentences/sk/*.yaml"), "sablony": citaj("custom_templates/*.jinja")}

    def _nabehni(self):
        self.ma = self.subory()
        self.sluzby = {"automation", "script", "input_datetime", *self.ma["casti"]}
        self.zaciatok = self.cas

    def stav(self, eid, stav, **atributy):
        self.stavy[eid] = {"state": stav, "attributes": atributy}

    async def __aenter__(self):
        self.pripojeny = True
        return self

    async def __aexit__(self, *chyba):
        self.pripojeny = False

    def bez_tajomstiev(self, text):
        return str(text)[:300]

    async def kontrola_nastavenia(self):
        return self._krok("kontrola", self.kontrola)

    async def zavolaj(self, typ, cas=30, **polia):
        meno = f"{polia['domain']}.{polia['service']}" if typ == "call_service" else typ
        return self._krok(meno, lambda: self._sprav(meno, polia))

    def _krok(self, meno, sprav):
        if self.poruchy.teraz("pred"):
            raise self.poruchy.chyba()
        if not self.pripojeny:
            raise ConnectionResetError
        self.volania.append(meno)
        self.cas += timedelta(seconds=1)
        if dovod := self.odmieta.get(meno):
            raise s.ChybaHa(dovod.pop(0) if isinstance(dovod, list) else dovod)
        vysledok = sprav()
        if self.poruchy.teraz("po"):
            raise self.poruchy.chyba()
        return vysledok

    def _sprav(self, meno, polia):
        if meno == "get_config":
            if self.stary:                          # starý proces ešte chvíľu odpovedá, akoby sa nič nedialo
                self.stary -= 1
                if not self.stary:
                    self.pripojeny, self.nabieha = False, 2
                    self._nabehni()
                return {"state": "RUNNING"}
            if self.nabieha:
                self.nabieha -= 1
                return {"state": "STARTING"}
            return {"state": "RUNNING", "recovery_mode": self.nudzovy()}
        if meno == "get_states":
            zive = {"zone.home": {"state": "1", "attributes": {}}, **self.stavy}
            return [{"entity_id": e, "last_updated": self.zaciatok.isoformat(), **x} for e, x in zive.items()] + [
                {"entity_id": "sensor.hodiny", "state": "x", "attributes": {}, "last_updated": self.cas.isoformat()}]
        if meno == "get_services":
            return {d: {"reload": {}} if d in self.OBNOVITELNE else {"ine": {}} for d in self.sluzby}
        if meno == "validate_config":
            json.dumps(polia)
            return {k: {"valid": "zle" not in str(v), "error": "neznáma akcia"} for k, v in polia.items()}
        if meno == "redimo_domov/skripty":
            self.ma["casti"].pop("redimo_domov", None)
            self.ma["casti"].update({d: x for d, x in self.subory()["casti"].items() if d == "redimo_domov"})
            return None
        if meno == "homeassistant.restart":
            self.restarty += 1
            self.stary = 2
            return None
        if meno == "conversation/prepare":
            assert polia == {"language": "sk"}
            self.ma["vety"] = self.ma["vety"] if self.ma["vety"] is not None else self.subory()["vety"]
            if "rozbité" in str(self.ma["vety"]):
                self.ma["vety"] = None
                raise s.ChybaHa("Unknown error")
            return None
        if meno == NAJDI:
            assert polia == {"media_content_id": "media-source://media_source/local/redimo_domov/budik.wav"}
            return {"url": "/media/local/redimo_domov/budik.wav", "mime_type": "audio/x-wav"}
        if meno == "conversation.reload":
            self.ma["vety"] = None
        elif meno == "homeassistant.reload_custom_templates":
            self.ma["sablony"] = self.subory()["sablony"]
        else:
            domena, sluzba = meno.split(".")
            assert sluzba == "reload" and domena in self.sluzby & self.OBNOVITELNE, meno
            self.ma["casti"].pop(domena, None)
            self.ma["casti"].update({d: x for d, x in self.subory()["casti"].items() if d == domena})
        return None


class Dom:
    def __init__(self, tmp, monkeypatch):
        self.koren, self.media, self.bin, self.poruchy = tmp / "config", tmp / "media", tmp / "bin", Poruchy()
        self.prikazy, self.prostredie = [], {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"}
        for p in (self.koren / "packages", self.media, self.bin, tmp / "etc"):
            p.mkdir(parents=True)
        (self.koren / "configuration.yaml").write_text(CONFIG)
        (self.koren / "automations.yaml").write_text("[]\n")
        (tmp / "etc" / "ha_ssh").write_text("vzor\n")
        # /media je iný disk: priamy presun z /config (cesta bez lomky na začiatku) by nebol naraz, preto tu zlyhá.
        (self.bin / "mv").write_text(f'#!/bin/sh\ncase $2:$3 in /*:/*) ;; *:/*) exit 1;; esac\nn=$(($(cat {tmp}/mv) - 1)); echo $n > {tmp}/mv\n'
                                     f'[ $n != 0 ] || {{ kill -9 $PPID; exit 1; }}\nexec {shutil.which("mv")} "$@"\n')
        (self.bin / "sync").write_text("#!/bin/sh\n")          # skutočný by čakal na disk celého stroja
        # Na ZFS by cp a cat čerstvého súboru čakali sekundy na disk; kopírujú aj tak skutočné programy.
        cat = shutil.which("cat")
        (self.bin / "cp").write_text(f'#!/bin/sh\nexec {shutil.which("cp")} --reflink=never --sparse=never "$@"\n')
        (self.bin / "cat").write_text(f'#!/bin/sh\n{cat} "$@" | {cat}\n')
        for program in self.bin.iterdir():
            program.chmod(0o755)
        self.pocitadlo = tmp / "mv"
        monkeypatch.setattr(s, "KONFIG", str(self.koren))
        monkeypatch.setattr(s, "ZVUKY", f"{self.media}/redimo_domov/")
        monkeypatch.setattr(s, "ETC", tmp / "etc")
        monkeypatch.setattr(s, "PAUZA", 0)
        monkeypatch.setattr(s, "ZACIATOK", 1)
        monkeypatch.setattr(s, "_spusti", self.spusti)
        self.shell = ["sh"]
        self.ha = FalosnyHa(self.koren, self.poruchy)

    def spusti(self, prikaz, vstup, cas=120):
        assert prikaz[0] == "ssh" and "StrictHostKeyChecking=yes" in prikaz and prikaz[-2] == "root@192.0.2.10"
        assert any(p.startswith("UserKnownHostsFile=") and p.endswith("/etc/ha_known_hosts") for p in prikaz)
        self.prikazy.append(prikaz[-1])
        p = self.poruchy
        if p.teraz("pred"):
            if p.ako[0] == "zabity":
                raise Zabity
            return 255, b""
        po = p.teraz("po")
        zostava = p.kde - p.krok if p.kde and p.kde > p.krok else 0
        self.pocitadlo.write_text(str(zostava))
        v = subprocess.run([*self.shell, "-c", prikaz[-1]], input=vstup, capture_output=True, env=self.prostredie)
        p.krok += zostava - int(self.pocitadlo.read_text())
        if po or v.returncode == -9:
            if p.ako[0] == "zabity":
                raise Zabity
            return 255, b""
        return v.returncode, v.stdout

    def nastav(self, subory, menit=True):
        """V skúške je /media dočasný priečinok, v zadaní aj v zisteniach ostáva skutočná cesta."""
        subory = {str(self.media) + c.removeprefix("/media") if c.startswith("/media/") else c: o for c, o in subory.items()}
        z = asyncio.run(s.nastav(self.ha, subory, menit))
        assert z and all(set(x) == {"id", "ok", "co", "rada"} and (x["ok"] or x["rada"]) for x in z)
        return {x["id"]: {**x, "co": x["co"].replace(str(self.media), "/media")} for x in z}

    def citaj(self, cesta):
        p = self.koren / cesta
        return p.read_text() if p.exists() else None

    def nase(self):
        return {c: self.citaj(c) for c in (BUDIK, VETY, MAKRA)}

    @property
    def subor_zvuku(self):
        return self.media / "redimo_domov" / "budik.wav"

    def zvuk(self):
        return self.subor_zvuku.read_bytes() if self.subor_zvuku.exists() else None

    def odtlacok(self):
        """Celý priečinok okrem záloh aj /media, s právami a časmi."""
        return {str(p): (p.stat().st_mode, p.is_file() and (p.read_bytes(), p.stat().st_mtime_ns))
                for koren in (self.koren, self.media) for p in koren.rglob("*") if s.ZALOHY not in p.parts}

    def zalohy(self):
        return sorted(p.name for p in (self.koren / s.ZALOHY).iterdir() if p.name[0].isdigit())

    def vsetko_plati(self, chcene):
        """Súbory aj to, čo má Home Assistant načítané, sú presne podľa zadania a nič nie je rozrobené."""
        assert self.nase() == {c: o for c, o in chcene.items() if c != ZVUK} and self.zvuk() == chcene.get(ZVUK)
        assert not list(self.media.rglob(".*")) and not (self.koren / "www").exists()       # ani rozrobená kópia zvuku
        assert self.ha.ma == self.ha.subory()
        assert self.citaj(s.ROZROBENE) is None and self.citaj("automations.yaml") == "[]\n"
        assert self.citaj("configuration.yaml") == CONFIG + "\n\nhomeassistant:\n  packages: !include_dir_named packages\n"


@pytest.fixture
def dom(tmp_path, monkeypatch):
    return Dom(tmp_path, monkeypatch)


@pytest.fixture
def hotovy(dom):
    assert all(x["ok"] for x in dom.nastav(VSETKO).values())
    dom.ha.volania.clear()
    dom.ha.restarty = 0
    return dom


def ok(z):
    return all(x["ok"] for x in z.values())


# --- bežný postup --------------------------------------------------------------------------------

def test_od_nuly_jeden_restart_a_druhy_beh_nic_nerobi(dom):
    pred = dom.odtlacok()
    z = dom.nastav(VSETKO, menit=False)
    assert not ok(z) and BUDIK in z["subory"]["co"] and dom.odtlacok() == pred and not (dom.koren / s.ZALOHY).exists()
    assert dom.ha.volania == []
    z = dom.nastav(VSETKO)
    assert ok(z), z
    dom.vsetko_plati(VSETKO)
    assert dom.ha.restarty == 1 and "upravene" not in z
    assert dom.citaj(f"{s.ZALOHY}/{dom.zalohy()[0]}/configuration.yaml") == CONFIG
    po, dom.prikazy[:] = dom.odtlacok(), []
    dom.ha.volania.clear()
    assert ok(dom.nastav(VSETKO)) and ok(dom.nastav(VSETKO, menit=False))
    assert dom.ha.volania == [] and len(dom.prikazy) == 2 and dom.odtlacok() == po and len(dom.zalohy()) == 1


def test_zahltenemu_home_assistantu_sa_subory_odstavia_aj_bez_neho(hotovy):
    ha = hotovy.bin / "ha"
    ha.write_text(f'#!/bin/sh\necho "$@" >> {hotovy.koren.parent}/ha\n')
    ha.chmod(0o755)
    miesto, pred = s.Miesto(hotovy.ha.adresa), hotovy.citaj(BUDIK)
    assert asyncio.run(miesto.odstav([BUDIK, VETY, "packages/redimo_domov_iny.yaml"])) is True
    assert hotovy.nase() == {BUDIK: None, VETY: None, MAKRA: VSETKO[MAKRA]} and hotovy.ha.volania == []
    assert hotovy.citaj(f"{s.ZALOHY}/odstavene/{BUDIK}") == pred
    assert asyncio.run(miesto.odstav([BUDIK, VETY])) is False         # druhý raz už nie je čo a nereštartuje sa
    for _ in range(50):
        if (hotovy.koren.parent / "ha").exists():
            break
        time.sleep(0.1)
    assert (hotovy.koren.parent / "ha").read_text() == "core restart\n"
    hotovy.ha.cas += timedelta(minutes=1)
    hotovy.ha._nabehni()                                              # to spravil ha core restart
    assert ok(hotovy.nastav(NOVE))
    hotovy.vsetko_plati(NOVE)


def test_obsah_nejde_ako_argument(dom):
    dom.nastav(VSETKO)
    assert not any("Vstávame" in p or "macro" in p or "zobuď" in p for p in dom.prikazy)


@pytest.mark.parametrize("zmena, volania", [
    ({BUDIK: balik("08:00")}, ["input_datetime.reload"]),
    ({BUDIK: balik("08:00", "Ráno.")}, ["input_datetime.reload", "automation.reload"]),
    ({BUDIK: balik() + "# poznámka\n"}, []),
    ({VETY: vety("vstávaj")}, ["conversation/prepare", "conversation.reload", "conversation/prepare"]),
    ({MAKRA: "{# nič #}"}, ["homeassistant.reload_custom_templates"]),
    ({BUDIK: None}, ["input_datetime.reload", "automation.reload"])])
def test_najmensi_zasah_bez_restartu(hotovy, zmena, volania):
    chcene = {**VSETKO, **zmena}
    assert ok(hotovy.nastav(chcene))
    citanie = {"get_config", "get_states", "get_services", "validate_config", "kontrola"}
    assert [v for v in hotovy.ha.volania if v not in citanie] == volania and hotovy.ha.restarty == 0
    hotovy.vsetko_plati(chcene)


def test_zoznam_skriptov_pre_ai_sa_nacita_po_skriptoch_a_bez_restartu(hotovy):
    zoznam = {s.SKRIPTY_AI: '{"redimo_domov": {"skripty": {"script.redimo_domov_x": ["vzor"]}}}\n'}
    skript = {BUDIK: balik() + "script:\n  redimo_domov_x: {alias: X, sequence: []}\n"}
    assert ok(hotovy.nastav({**VSETKO, **skript, **zoznam})) and hotovy.ha.restarty == 0
    nacitanie = [v for v in hotovy.ha.volania if v.endswith(".reload") or v.startswith("redimo_domov")]
    assert nacitanie == ["script.reload", "redimo_domov/skripty"] and hotovy.ha.ma == hotovy.ha.subory()
    hotovy.ha.volania.clear()
    assert ok(hotovy.nastav({**VSETKO, **skript, s.SKRIPTY_AI: None})) and "redimo_domov/skripty" in hotovy.ha.volania
    assert hotovy.ha.ma == hotovy.ha.subory() and hotovy.ha.restarty == 0
    hotovy.ha.odmieta["redimo_domov/skripty"] = "Unknown command."                  # starší strážca
    assert ok(hotovy.nastav({**VSETKO, **skript, **zoznam})) and hotovy.ha.restarty == 1
    assert hotovy.ha.ma == hotovy.ha.subory()


def test_program_integracie_sa_nacita_len_restartom(hotovy):
    cudzia = hotovy.koren / "custom_components" / "ina" / "__init__.py"
    cudzia.parent.mkdir(parents=True)
    cudzia.write_text("x = 1\n")
    subory = {STRAZ: "# strážca\n", STRAZ_JSON: '{"a": "á"}\n'}
    assert STRAZ in hotovy.nastav(subory, menit=False)["subory"]["co"] and hotovy.citaj(STRAZ) is None
    assert ok(hotovy.nastav(subory)) and hotovy.ha.restarty == 1
    assert {c: hotovy.citaj(c) for c in subory} == subory and cudzia.read_text() == "x = 1\n"
    assert ok(hotovy.nastav(subory)) and hotovy.ha.restarty == 1               # druhý beh nereštartuje
    hotovy.ha.kontrola = lambda: {"result": "invalid", "errors": "Integration redimo_domov: zle"}
    assert not ok(hotovy.nastav({**subory, STRAZ: "# iná\n"})) and hotovy.citaj(STRAZ) == "# strážca\n"


def test_nova_domena_a_domena_bez_obnovy_restartuju_raz(hotovy):
    for nova in ("template", "sensor"):
        chcene = {**VSETKO, BUDIK: balik() + f"{nova}:\n  - name: vzor\n"}
        hotovy.ha.restarty = 0
        assert ok(hotovy.nastav(chcene)) and hotovy.ha.restarty == 1
        hotovy.vsetko_plati(chcene)


def test_rucne_upraveny_subor_sa_odlozi_a_povie_sa_to(hotovy):
    (hotovy.koren / BUDIK).write_text(balik("05:30"))
    z = hotovy.nastav(VSETKO)
    assert ok(z) and BUDIK in z["upravene"]["co"] and VETY not in z["upravene"]["co"]
    assert hotovy.citaj(f"{s.ZALOHY}/{hotovy.zalohy()[-1]}/{BUDIK}") == balik("05:30")
    hotovy.vsetko_plati(VSETKO)
    assert "upravene" not in hotovy.nastav({**VSETKO, BUDIK: balik("08:00")})        # náš vlastný zápis nie je úprava


def test_ostane_desat_zaloh_a_cudzie_v_priecinku_tiez(hotovy):
    (hotovy.koren / s.ZALOHY / "moje").mkdir()
    for i in range(11):
        assert ok(hotovy.nastav({**VSETKO, BUDIK: balik(f"0{i % 10}:{10 + i}")}))
    assert len(hotovy.zalohy()) == 10 and (hotovy.koren / s.ZALOHY / "moje").is_dir()
    assert hotovy.citaj(f"{s.ZALOHY}/{hotovy.zalohy()[-1]}/{BUDIK}") == balik("09:19")          # najnovšia ostala


def test_prava_suboru_ostanu(hotovy):
    (hotovy.koren / BUDIK).chmod(0o640)
    hotovy.nastav(NOVE)
    assert (hotovy.koren / BUDIK).stat().st_mode & 0o777 == 0o640


def test_skripty_idu_aj_v_busyboxe(hotovy, tmp_path):
    busybox = shutil.which("busybox")
    if not busybox:
        pytest.skip("busybox nie je nainštalovaný")
    cesta = tmp_path / "busybox"
    cesta.mkdir()
    for meno in "sh cat cp find grep ls mkdir mv rm rmdir sed sha256sum sort sync tail tar".split():
        (cesta / meno).symlink_to(busybox)
    hotovy.shell, hotovy.prostredie = [str(cesta / "sh")], {"PATH": str(cesta)}
    hotovy.pocitadlo.write_text("0")
    nove = {**NOVE, ZVUK: zvuk()}
    assert ok(hotovy.nastav(nove))
    hotovy.vsetko_plati(nove)
    hotovy.ha.kontrola = lambda: {"result": "invalid", "errors": "chyba"}
    assert not ok(hotovy.nastav({**VSETKO, ZVUK: None}))
    hotovy.vsetko_plati(nove)


# --- zvuk ----------------------------------------------------------------------------------------

def test_zvuk_sa_zapise_bez_restartu_a_druhy_beh_nic_nerobi(hotovy):
    hotovy.ha.stav("timer.vzor", "active")                               # reštart by musel čakať, zvuk ho nepotrebuje
    z = hotovy.nastav(SO_ZVUKOM, menit=False)
    assert list(z) == ["zvuk-budik"] and z["zvuk-budik"]["co"] == "V Home Assistante chýba zvuk budik.wav."
    z = hotovy.nastav(SO_ZVUKOM)
    assert ok(z) and "nájde" in z["zvuk-budik"]["co"] and hotovy.ha.restarty == 0 and hotovy.ha.volania[-1] == NAJDI
    hotovy.vsetko_plati(SO_ZVUKOM)
    po, hotovy.prikazy[:] = hotovy.odtlacok(), []
    hotovy.ha.volania.clear()
    assert ok(hotovy.nastav(SO_ZVUKOM)) and ok(hotovy.nastav(SO_ZVUKOM, menit=False))
    assert hotovy.ha.volania == [NAJDI] * 2 and len(hotovy.prikazy) == 2 and hotovy.odtlacok() == po


def test_zvuk_ktory_home_assistant_nenajde(hotovy):
    hotovy.ha.odmieta[NAJDI] = "Unknown source directory."
    for menit in (True, False):
        z = hotovy.nastav(SO_ZVUKOM, menit)
        assert z["subory"]["ok"] and "ho nenájde: Unknown source directory." in z["zvuk-budik"]["co"]
        assert not z["zvuk-budik"]["ok"] and "local: /media" in z["zvuk-budik"]["rada"]
    hotovy.vsetko_plati(SO_ZVUKOM)                                       # súbor ostane, nič sa nevracia


def test_bez_priecinka_media_sa_nic_nezapise(hotovy):
    hotovy.media.rmdir()
    pred = hotovy.odtlacok()
    z = hotovy.nastav({**NOVE, ZVUK: zvuk()})
    assert "nevidí v Home Assistante priečinok /media" in z["subory"]["co"]
    assert hotovy.odtlacok() == pred and not hotovy.media.exists()


def test_iny_zvuk_sa_ohlasi_a_nahradi(hotovy):
    hotovy.nastav(SO_ZVUKOM)
    hotovy.subor_zvuku.write_bytes(zvuk(1))
    assert "budik.wav v Home Assistante je iný" in hotovy.nastav(SO_ZVUKOM, menit=False)["zvuk-budik"]["co"]
    z = hotovy.nastav(SO_ZVUKOM)
    assert ok(z) and ZVUK in z["upravene"]["co"]
    zaloha = hotovy.koren / s.ZALOHY / hotovy.zalohy()[-1] / str(hotovy.subor_zvuku).lstrip("/")
    assert zaloha.read_bytes() == zvuk(1)
    hotovy.vsetko_plati(SO_ZVUKOM)


def test_zvuk_ktory_sa_na_media_neskopiruje_cely_sa_nepouzije(hotovy):
    """Plný disk: v /media skončí len začiatok súboru."""
    cp = hotovy.bin / "cp"
    dobre, zle = cp.read_text(), '#!/bin/sh\ncase $3 in /*) head -c 100 "$2" > "$3"; exit 0;; esac\n'
    for stary, novy in ((None, zvuk()), (zvuk(), zvuk(1))):
        if stary:
            assert ok(hotovy.nastav({**VSETKO, ZVUK: stary}))
        pred = hotovy.odtlacok()
        cp.write_text(zle + dobre.partition("\n")[2])
        assert not ok(hotovy.nastav({**NOVE, ZVUK: novy}))
        assert hotovy.odtlacok() == pred and hotovy.citaj(s.ROZROBENE) is None
        cp.write_text(dobre)


@pytest.mark.parametrize("pokaz", [lambda b: b.replace(zvuk(), zvuk(1)), lambda b: b[:b.index(b"RIFF") + 700]],
                         ids=["odtlacok", "preruseny"])
def test_pokazeny_prenos_zvuku_nic_nezmeni(hotovy, pokaz):
    povodne, pred, pokazene = hotovy.spusti, hotovy.odtlacok(), []

    def spusti(prikaz, vstup, cas=120):
        if b"RIFF" in vstup:
            pokazene.append(pokaz(vstup))
            assert pokazene[-1] != vstup
            vstup = pokazene[-1]
        return povodne(prikaz, vstup, cas)
    s._spusti = spusti                                                   # vráti ho monkeypatch
    z = hotovy.nastav(SO_ZVUKOM)
    assert len(pokazene) == 1 and "nepodarilo pripraviť" in z["subory"]["co"]
    assert hotovy.odtlacok() == pred and hotovy.citaj(s.ROZROBENE) is None
    s._spusti = povodne
    assert ok(hotovy.nastav(SO_ZVUKOM))
    hotovy.vsetko_plati(SO_ZVUKOM)


def test_neprejdena_kontrola_vrati_aj_zvuk(hotovy):
    pred = hotovy.odtlacok()
    dobre, hotovy.ha.kontrola = hotovy.ha.kontrola, lambda: {"result": "invalid", "errors": "zle"}
    assert not ok(hotovy.nastav(SO_ZVUKOM)) and hotovy.odtlacok() == pred            # ani nový priečinok neostal
    hotovy.ha.kontrola = dobre
    hotovy.nastav(SO_ZVUKOM)
    pred, hotovy.ha.kontrola = hotovy.odtlacok(), lambda: {"result": "invalid", "errors": "zle"}
    for nove in (zvuk(1), None):
        assert not ok(hotovy.nastav({**VSETKO, ZVUK: nove})) and hotovy.odtlacok() == pred


def test_vypnuty_modul_odstrani_len_svoj_zvuk(hotovy):
    hotovy.nastav(SO_ZVUKOM)
    cudzie = [hotovy.media / "moj.wav", hotovy.media / "redimo_domov" / "moje.wav"]
    for c in cudzie:
        c.write_bytes(b"moje")
    bez = {**VSETKO, ZVUK: None}
    assert "ostal zvuk budik.wav" in hotovy.nastav(bez, menit=False)["zvuk-budik"]["co"]
    assert ok(hotovy.nastav(bez)) and ok(hotovy.nastav(bez, menit=False))
    hotovy.vsetko_plati(bez)
    assert [c.read_bytes() for c in cudzie] == [b"moje"] * 2 and hotovy.ha.restarty == 0


def test_cudzi_zvuk_na_nasom_mieste_sa_neprepise_ani_nezmaze(hotovy):
    hotovy.subor_zvuku.parent.mkdir()
    hotovy.subor_zvuku.write_bytes(b"moje")
    pred = hotovy.odtlacok()
    for menit in (False, True):
        z = hotovy.nastav({**NOVE, ZVUK: zvuk()}, menit)
        assert "nezapísal Redimo Domov" in z["subory"]["co"] and "Premenujte" in z["subory"]["rada"]
        assert ok(hotovy.nastav({**VSETKO, ZVUK: None}, menit)) and hotovy.odtlacok() == pred


def test_priecinok_zvukov_ako_odkaz_vypnutemu_modulu_neprekaza(hotovy, tmp_path):
    (tmp_path / "mimo").mkdir()
    moj = tmp_path / "mimo" / "budik.wav"
    moj.write_bytes(b"moje")
    (hotovy.media / "redimo_domov").symlink_to(tmp_path / "mimo")
    assert ok(hotovy.nastav({**NOVE, ZVUK: None})) and hotovy.nase() == NOVE
    z = hotovy.nastav(SO_ZVUKOM)
    assert "odkaz" in z["subory"]["co"] and ZVUK in z["subory"]["co"]
    assert hotovy.nase() == NOVE and moj.read_bytes() == b"moje"


def test_kontrola_po_preruseni_nepovazuje_nas_zvuk_za_cudzi(hotovy):
    hotovy.ha.kontrola = lambda: (_ for _ in ()).throw(Zabity())
    with pytest.raises(Zabity):
        hotovy.nastav(SO_ZVUKOM)
    (hotovy.koren / s.ODTLACKY).unlink()                                 # zvuk už je na mieste, záznam ešte nie
    assert "prerušila" in hotovy.nastav({**VSETKO, ZVUK: zvuk(1)}, menit=False)["subory"]["co"]


# --- keď to Home Assistant neprijme ----------------------------------------------------------------

def test_neprejdena_kontrola_vrati_presne_co_bolo(dom):
    pred = dom.odtlacok()
    dom.ha.kontrola = lambda: {"result": "invalid", "errors": "Invalid config for 'x' at automations.yaml, line 3: zle\nviac"}
    z = dom.nastav(VSETKO)
    assert not z["subory"]["ok"] and "automations.yaml, line 3: zle." in z["subory"]["co"] and "viac" not in z["subory"]["co"]
    assert "Opravte uvedené miesto" in z["subory"]["rada"]
    assert dom.odtlacok() == pred and dom.zalohy() == [] and dom.citaj(s.ROZROBENE) is None and dom.ha.restarty == 0


def test_upozornenie_na_nas_balik_je_chyba_na_cudzi_nie(hotovy):
    pred = hotovy.odtlacok()
    hotovy.ha.kontrola = lambda: {"result": "valid", "errors": None, "warnings":
                                  "Integration error: cudzia\nSetup of package 'redimo_domov_budik' at packages/x failed: zle"}
    z = hotovy.nastav(NOVE)
    assert not ok(z) and "Setup of package" in z["subory"]["co"] and hotovy.odtlacok() == pred
    hotovy.ha.kontrola = lambda: {"result": "valid", "errors": None, "warnings": "Integration error: cudzia"}
    assert ok(hotovy.nastav(NOVE))


@pytest.mark.parametrize("pridaj, meno", [
    ("automation 2:\n  - alias: Večer\n    trigger: [{trigger: time, at: zle}]\n    action: []\n", "Večer"),
    ("script:\n  redimo_domov_x:\n    sequence: [{action: zle}]\n", "redimo_domov_x")])
def test_chybna_automatizacia_alebo_skript(hotovy, pridaj, meno):
    pred = hotovy.odtlacok()
    z = hotovy.nastav({**VSETKO, BUDIK: balik() + pridaj})
    assert f"{meno}: neznáma akcia" in z["subory"]["co"] and hotovy.odtlacok() == pred


def test_hodnota_pre_home_assistant_kontrolu_nezastavi(hotovy):
    assert ok(hotovy.nastav({**VSETKO, BUDIK: balik() + "script:\n  redimo_domov_x:\n    sequence: [{action: !secret a}]\n"}))


@pytest.mark.parametrize("ako", ["vety", "obnova"])
def test_neuspesne_nacitanie_vrati_subory_aj_nacitany_stav(hotovy, ako):
    pred, chcene = hotovy.odtlacok(), NOVE
    if ako == "vety":
        chcene = {**NOVE, VETY: vety("rozbité")}
    else:
        povodne = hotovy.ha._sprav

        def sprav(meno, polia):
            if meno == "automation.reload" and "08:00" in hotovy.citaj(BUDIK):
                raise s.ChybaHa("nejde to")
            return povodne(meno, polia)
        hotovy.ha._sprav = sprav
        chcene = {**NOVE, BUDIK: balik("08:00", "Ráno.")}
    z = hotovy.nastav(chcene)
    assert list(z) == ["nacitanie"] and "vrátil sa doterajší stav" in z["nacitanie"]["co"]
    assert hotovy.odtlacok() == pred and hotovy.ha.restarty == 0
    hotovy.vsetko_plati(VSETKO)


def test_nudzovy_rezim_po_restarte_vrati_a_spusti_znova(dom):
    pred = dom.odtlacok()
    dom.ha.nudzovy = lambda: "homeassistant" in dom.citaj("configuration.yaml")
    z = dom.nastav(VSETKO)
    assert "núdzovom režime" in z["nacitanie"]["co"] and dom.odtlacok() == pred and dom.ha.restarty == 2
    assert dom.ha.ma == dom.ha.subory() and dom.citaj(s.ROZROBENE) is None


def test_nudzovy_rezim_alebo_start_pred_zapisom(dom):
    pred = dom.odtlacok()
    dom.ha.nudzovy = lambda: True
    assert "núdzovom režime" in dom.nastav(VSETKO)["nacitanie"]["co"]
    dom.ha.nabieha = 1
    assert "štartuje" in dom.nastav(VSETKO)["nacitanie"]["co"]
    assert dom.odtlacok() == pred and not (dom.koren / s.ZALOHY).exists()


# --- reštart ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("eid, stav, atributy, co", [
    ("timer.vzor", "active", {}, "časovač"), ("timer_list.vzor", "1", {}, "časovač"),
    ("assist_satellite.vzor", "responding", {}, "hlásenie"), ("script.redimo_domov_povedz", "on", {}, "hlásenie"),
    ("media_player.vzor", "playing", {"media_content_id": "http://192.0.2.10/api/tts_proxy/x.mp3"}, "hlásenie"),
    ("alarm_control_panel.vzor", "triggered", {}, "alarm"), ("siren.vzor", "on", {}, "alarm")])
def test_restart_pocka(dom, eid, stav, atributy, co):
    dom.ha.stav(eid, stav, **atributy)
    z = dom.nastav(VSETKO)
    assert z["subory"]["ok"] and not z["nacitanie"]["ok"] and dom.ha.restarty == 0
    assert co in z["nacitanie"]["co"] and eid in z["nacitanie"]["co"]
    assert "ešte nenačítal" in dom.nastav(VSETKO, menit=False)["nacitanie"]["co"]
    dom.ha.stavy.clear()
    assert ok(dom.nastav(VSETKO)) and dom.ha.restarty == 1
    dom.vsetko_plati(VSETKO)


def test_bezne_stavy_restart_nezdrzia():
    stavy = [("timer.a", "idle"), ("timer.b", "unavailable"), ("timer_list.a", "0"), ("assist_satellite.a", "idle"),
             ("script.vzor", "on"), ("siren.a", "off"), ("alarm_control_panel.a", "armed_home")]
    assert s.zaneprazdneny([{"entity_id": e, "state": x, "attributes": {}} for e, x in stavy] + [
        {"entity_id": "media_player.a", "state": "playing", "attributes": {"media_content_id": "radio"}}]) == ""


def test_odlozeny_restart_spravil_clovek(dom):
    dom.ha.stav("timer.vzor", "active")
    dom.nastav(VSETKO)
    dom.ha.cas += timedelta(minutes=5)
    dom.ha._nabehni()
    assert ok(dom.nastav(VSETKO)) and dom.ha.restarty == 0
    dom.vsetko_plati(VSETKO)


def test_odlozene_nacitanie_sa_spoji_s_dalsou_zmenou(dom):
    dom.ha.stav("timer.vzor", "active")
    dom.nastav(VSETKO)
    dom.ha.kontrola = lambda: {"result": "invalid", "errors": "zle"}
    assert not ok(dom.nastav(NOVE)) and dom.nase() == VSETKO            # vráti len druhú zmenu, prvá stále čaká
    dom.ha.kontrola = lambda: {"result": "valid"}
    dom.ha.stavy.clear()
    assert ok(dom.nastav(NOVE)) and dom.ha.restarty == 1
    dom.vsetko_plati(NOVE)


def test_odmietnuty_restart_a_nenabehnutie(dom, monkeypatch):
    dom.ha.odmieta["homeassistant.restart"] = "database upgrade"
    assert "database upgrade" in dom.nastav(VSETKO)["nacitanie"]["co"]
    dom.ha.odmieta.clear()
    monkeypatch.setattr(s, "NABEH", 0)
    assert "nenabehol" in dom.nastav(VSETKO)["nacitanie"]["co"] and dom.ha.restarty == 1
    monkeypatch.setattr(s, "NABEH", 900)
    dom.ha.stary, dom.ha.nabieha = 0, 0
    dom.ha._nabehni()
    assert ok(dom.nastav(VSETKO)) and dom.ha.restarty == 1               # nabehol medzičasom, druhý reštart netreba


def test_restart_pocka_kym_supervisor_dokonci_predosly(dom, monkeypatch):
    """Pri samočinnej aktualizácii by odmietnutý reštart znamenal návrat na starú verziu."""
    praca = "Another job is running for job group home_assistant_core"
    dom.ha.odmieta["homeassistant.restart"] = praca                      # čaká, no nie donekonečna
    monkeypatch.setattr(s, "NA_PRACU", 0)
    assert "Another job" in dom.nastav(VSETKO)["nacitanie"]["co"] and dom.ha.restarty == 0
    monkeypatch.setattr(s, "NA_PRACU", 600)
    dom.ha.volania.clear()
    dom.ha.odmieta["homeassistant.restart"] = [praca, praca]
    assert ok(dom.nastav(VSETKO)) and dom.ha.restarty == 1 and dom.ha.volania.count("homeassistant.restart") == 3
    dom.vsetko_plati(VSETKO)


def test_restart_ktory_zacal_niekto_iny_kym_sa_cakalo(dom):
    """Prácou, na ktorú sa čaká, môže byť aj reštart od človeka. Spojenie vtedy spadne a nové súbory sa načítajú samy."""
    povodne = dom.ha.zavolaj

    async def zavolaj(typ, cas=30, **polia):
        if typ == "call_service" and polia["service"] == "restart":
            dom.ha.volania.append("homeassistant.restart")
            dom.ha.pripojeny, dom.ha.nabieha = False, 2
            dom.ha._nabehni()
            raise s.ChybaHa("Another job is running for job group home_assistant_core")
        return await povodne(typ, cas, **polia)
    dom.ha.zavolaj = zavolaj
    assert ok(dom.nastav(VSETKO)) and dom.ha.volania.count("homeassistant.restart") == 1
    dom.vsetko_plati(VSETKO)


def test_strateny_prikaz_na_restart_necaka_patnast_minut(dom):
    povodne = dom.ha._sprav

    def sprav(meno, polia):
        if meno == "homeassistant.restart":
            raise ConnectionResetError
        return povodne(meno, polia)
    dom.ha._sprav = sprav
    assert "Reštart sa nezačal" in dom.nastav(VSETKO)["nacitanie"]["co"]
    dom.ha._sprav = povodne
    assert ok(dom.nastav(VSETKO)) and dom.ha.restarty == 1


# --- prerušenie v ktoromkoľvek bode ------------------------------------------------------------------

# Zabitý pred krokom n je to isté ako zabitý po kroku n - 1.
@pytest.mark.parametrize("ako", [("vypadok", "pred"), ("vypadok", "po"), ("zabity", "po")])
@pytest.mark.parametrize("scenar", ["prve", "zmena", "vratenie", "zvuk"])
def test_prerusenie_v_kazdom_kroku(tmp_path, monkeypatch, ako, scenar):
    prvy = scenar == "prve"
    stare, chcene = ({BUDIK: None, VETY: None, MAKRA: None}, SO_ZVUKOM) if prvy else (VSETKO, NOVE)
    if scenar == "zvuk":
        stare, chcene = SO_ZVUKOM, {**VSETKO, ZVUK: zvuk(1)}
    prve = {**NOVE, VETY: vety("rozbité")} if scenar == "vratenie" else chcene       # chybné vety sa musia vrátiť

    vzor = Dom(tmp_path / "vzor", monkeypatch)
    if not prvy:
        assert ok(vzor.nastav(stare))

    def novy(meno):
        dom = Dom(tmp_path / meno, monkeypatch)
        shutil.copytree(vzor.koren, dom.koren, dirs_exist_ok=True)
        shutil.copytree(vzor.media, dom.media, dirs_exist_ok=True)
        if not prvy:                                                     # /media je v skúške zakaždým inde
            zaznam = dom.koren / s.ODTLACKY
            zaznam.write_text(zaznam.read_text().replace(str(vzor.media), str(dom.media)))
        dom.ha = FalosnyHa(dom.koren, dom.poruchy)
        return dom
    dom = novy("cely")
    dom.poruchy.nastav(10 ** 6)                                          # bez poruchy, len spočíta kroky
    dom.nastav(prve)
    krokov = dom.poruchy.krok
    assert krokov > 15
    rozrobene = 0
    for n in range(1, krokov + 1):
        dom = novy(f"krok{n}")
        dom.poruchy.nastav(n, ako)
        try:
            dom.nastav(prve)
        except Zabity:
            rozrobene += 1
        for cesta, je in dom.nase().items():                             # nikdy nie polovica súboru
            assert je in (stare[cesta], prve[cesta]), (n, cesta)
        assert dom.zvuk() in (stare.get(ZVUK), prve.get(ZVUK)), n
        assert dom.citaj("configuration.yaml").startswith(CONFIG) and dom.citaj("automations.yaml") == "[]\n"
        dom.poruchy.nastav()
        dom.ha.pripojeny = True
        while dom.ha.stary or dom.ha.nabieha:                            # medzi behmi reštart dobehne
            dom.ha._sprav("get_config", {})
        dom.ha.pripojeny = True
        restarty = dom.ha.restarty
        z = dom.nastav(chcene)
        assert ok(z), (n, z)
        dom.vsetko_plati(chcene)
        assert dom.ha.restarty <= max(restarty, int(prvy)), n    # nikdy nie druhý reštart
    assert bool(rozrobene) == (ako[0] == "zabity")


def test_po_preruseni_ostane_co_medzitym_zmenil_clovek(dom):
    dom.poruchy.nastav(10 ** 6)
    dom.ha.kontrola = lambda: (_ for _ in ()).throw(Zabity())
    with pytest.raises(Zabity):
        dom.nastav(VSETKO)
    assert "prerušila" in dom.nastav(VSETKO, menit=False)["subory"]["co"]
    moje = dom.citaj("configuration.yaml") + "# doplnil človek\n"
    (dom.koren / "configuration.yaml").write_text(moje)
    dom.ha.kontrola = lambda: {"result": "valid"}
    assert ok(dom.nastav(VSETKO)) and dom.citaj("configuration.yaml") == moje and dom.nase() == VSETKO


def test_poskodeny_zaznam_a_chybajuca_zaloha(hotovy):
    pred = hotovy.odtlacok()
    (hotovy.koren / s.ROZROBENE).write_text("{")
    assert "poškodený" in hotovy.nastav(NOVE)["subory"]["co"]
    (hotovy.koren / s.ROZROBENE).write_text(json.dumps({"faza": "zapis", "cas": "20260101-000000-000000", "potom": None}))
    z = hotovy.nastav(NOVE)
    assert "chýba záloha" in z["subory"]["co"] and "odstráňte" in z["subory"]["rada"] and hotovy.odtlacok() == pred


def test_subor_zmeneny_pocas_prace_sa_neprepise(hotovy):
    povodne = hotovy.spusti

    def spusti(prikaz, vstup, cas=120):
        if ".plan" in prikaz[-1] and "tar -xf" in prikaz[-1]:
            (hotovy.koren / BUDIK).write_text("moje: 1\n")
        return povodne(prikaz, vstup, cas)
    s._spusti = spusti                                                   # vráti ho monkeypatch
    z = hotovy.nastav(NOVE)
    assert "práve menil" in z["subory"]["co"] and hotovy.citaj(BUDIK) == "moje: 1\n" and hotovy.citaj(VETY) == VSETKO[VETY]


def test_dva_zapisy_naraz(dom):
    with s._zamok():
        assert "iný beh" in dom.nastav(VSETKO)["subory"]["co"]
    (s.ETC / "ha_ssh").unlink()
    assert "SSH kľúč" in dom.nastav(VSETKO)["subory"]["co"] and dom.prikazy == []


# --- čo sa nesmie ------------------------------------------------------------------------------------

@pytest.mark.parametrize("cesta", [
    "configuration.yaml", "packages/moje.yaml", "packages/../redimo_domov_x.yaml", "/config/packages/redimo_domov_x.yaml",
    "packages/redimo_domov_x/../../a.yaml", "custom_sentences/en/redimo_domov_x.yaml", "packages/redimo_domov_x.yaml\n",
    "packages/redimo_domov_$(id).yaml", "custom_templates/moje.jinja", "packages/redimo_domov_x.yml",
    "custom_components/ine/straz.py", "custom_components/redimo_domov.py", "custom_components/redimo_domov/../x.py",
    "custom_components/redimo_domov/x.sh", "custom_components/redimo_domov/priecinok/x.py",
    "custom_components/redimo_domov/ine.json", "custom_components/redimo_domov2/x.py",
    "www/redimo_domov/budik.wav", "media/redimo_domov/budik.wav", "/media/budik.wav", "/media/ine/budik.wav",
    "/media/redimo_domov/../budik.wav", "/media/redimo_domov/a/b.wav", "/media/redimo_domov/Budik.wav",
    "/media/redimo_domov/budik.mp3", "/media/redimo_domov/budik.wav\n"])
def test_ina_cesta(dom, cesta):
    z = dom.nastav({BUDIK: balik(), cesta: "a: 1\n"})
    assert not ok(z) and "nepatrí" in z["subory"]["co"] and dom.prikazy == []


@pytest.mark.parametrize("cesta, text", [(BUDIK, "a: [\n"), (BUDIK, "len text"), (VETY, "- a\n"), (MAKRA, "{% macro x( %}"),
                                         (STRAZ, "def x(:\n"), (STRAZ_JSON, "{'a': 1}"), (BUDIK, b"a: 1\n"),
                                         (ZVUK, "text"), (ZVUK, b"nie je zvuk"), (ZVUK, zvuk()[:-1]),
                                         (ZVUK, zvuk() + bytes(1_000_000))],
                         ids=lambda x: x[:20] if isinstance(x, str) else f"{len(x)} bajtov")
def test_chybny_obsah(dom, cesta, text):
    assert "je chybný" in dom.nastav({cesta: text})["subory"]["co"] and dom.prikazy == []


@pytest.mark.parametrize("co", ["subor", "priecinok", "rodic", "zalohy"])
def test_odkaz_alebo_priecinok(dom, tmp_path, co):
    mimo = tmp_path / "mimo"
    mimo.mkdir()
    (mimo / "redimo_domov_budik.yaml").write_text("cudzie: 1\n")
    if co == "subor":
        (dom.koren / BUDIK).symlink_to(mimo / "redimo_domov_budik.yaml")
    elif co == "priecinok":
        (dom.koren / BUDIK).mkdir()
    elif co == "rodic":
        (dom.koren / "packages").rmdir()
        (dom.koren / "packages").symlink_to(mimo)
    else:
        (dom.koren / s.ZALOHY).symlink_to(mimo)
    for menit in (False, True):
        z = dom.nastav(VSETKO, menit)
        assert not ok(z) and "odkaz" in z["subory"]["co"]
    assert dom.citaj("configuration.yaml") == CONFIG and dom.citaj(VETY) is None
    assert [p.name for p in mimo.iterdir()] == ["redimo_domov_budik.yaml"]
    assert (mimo / "redimo_domov_budik.yaml").read_text() == "cudzie: 1\n"


def test_configuration_yaml_ako_odkaz(dom):
    (dom.koren / "configuration.yaml").rename(dom.koren / "ine.yaml")
    (dom.koren / "configuration.yaml").symlink_to("ine.yaml")
    z = dom.nastav(VSETKO)
    assert "je odkaz" in z["subory"]["co"] and s.RIADOK in z["subory"]["rada"] and dom.citaj("ine.yaml") == CONFIG


def test_spiace_cudzie_baliky_sa_nezapnu(dom):
    (dom.koren / "packages" / "moje stare.yaml").write_text("script: {}\n")
    (dom.koren / "packages" / "secrets.yaml").write_text("a: b\n")
    z = dom.nastav(VSETKO)
    assert "moje stare.yaml" in z["subory"]["co"] and "secrets" not in z["subory"]["co"] and dom.nase()[BUDIK] is None
    assert ok(dom.nastav({VETY: vety()}))                                # vety zapnuté balíky nepotrebujú
    assert dom.citaj("configuration.yaml") == CONFIG


# --- configuration.yaml ------------------------------------------------------------------------------

def uprav(text, **ine):
    async def precitaj(cesta):
        return ine.get(cesta.replace("/", "_").removesuffix(".yaml"), "").encode() or None
    vysledok = asyncio.run(s.konfiguracia(text.encode(), [BUDIK], precitaj))
    return vysledok and vysledok.decode()


@pytest.mark.parametrize("pred, po", [
    ("", "homeassistant:\n  @\n"),
    ("a: 1\n", "a: 1\n\nhomeassistant:\n  @\n"),
    ("a: 1\r\nb: 2\r\n", "a: 1\r\nb: 2\r\n\r\nhomeassistant:\r\n  @\r\n"),
    ("homeassistant:\n", "homeassistant:\n  @\n"),
    ("homeassistant:", "homeassistant:\n  @\n"),
    ("homeassistant:  # dom\n    # meno\n    name: Vzor   # x\n\nb: !secret c\n",
     "homeassistant:  # dom\n    @\n    # meno\n    name: Vzor   # x\n\nb: !secret c\n"),
    ("\ufeffa: 1\nhomeassistant:\n  customize: !include c.yaml\n",
     "\ufeffa: 1\nhomeassistant:\n  @\n  customize: !include c.yaml\n")])
def test_pribudne_len_nacitanie_balikov(pred, po):
    assert uprav(pred) == po.replace("@", s.RIADOK)


@pytest.mark.parametrize("text, ine", [
    ("homeassistant:\n  packages: !include_dir_named packages\n", {}),
    ("homeassistant:\n  packages: !include_dir_named ./packages/\n", {}),
    ("homeassistant: !include ha/dom.yaml\n", {"ha_dom": "name: Vzor\npackages: !include_dir_named ../packages\n"}),
    ("homeassistant:\n  packages:\n    budik: !include packages/redimo_domov_budik.yaml\n", {}),
    ("homeassistant:\n  packages: !include b.yaml\n", {"b": "budik: !include packages/redimo_domov_budik.yaml\n"})])
def test_baliky_uz_su_zapnute(text, ine):
    assert uprav(text, **ine) is None


@pytest.mark.parametrize("text, ine, rada", [
    ("homeassistant: !include ha/dom.yaml\n", {"ha_dom": "name: Vzor\n"}, "packages: !include_dir_named ../packages"),
    ("homeassistant: !include ha.yaml\n", {}, "Opravte odkaz"),
    ("homeassistant:\n  packages: !include_dir_named baliky\n", {}, s.RIADOK),
    ("homeassistant:\n  packages:\n", {}, s.RIADOK),
    ("homeassistant:\n  packages:\n    moj: !include m.yaml\n", {}, "redimo_domov_budik: !include packages/redimo_domov_budik.yaml"),
    ("homeassistant: {name: Vzor}\n", {}, s.RIADOK),
    ("homeassistant:\n  name: a\nhomeassistant:\n  name: b\n", {}, s.RIADOK),
    ("a: 1\n...\n", {}, s.RIADOK),
    ("a: [\n", {}, s.RIADOK),
    ("- a\n", {}, s.RIADOK),
    ("a: |+\n  text\n\n", {}, s.RIADOK)])
def test_ine_usporiadanie_povie_cloveku_co_pridat(text, ine, rada):
    with pytest.raises(s.Chyba) as e:
        uprav(text, **ine)
    assert rada in e.value.rada


def test_ine_usporiadanie_nic_nezapise(dom):
    (dom.koren / "configuration.yaml").write_text("homeassistant: {name: Vzor}\n")
    pred = dom.odtlacok()
    assert s.RIADOK in dom.nastav(VSETKO)["subory"]["rada"] and dom.odtlacok() == pred and dom.ha.volania == []


# --- volanie skutočnej kontroly ------------------------------------------------------------------------

def test_kontrola_nastavenia_a_potvrdenie_integracie_cez_http(monkeypatch):
    videne = []

    def urlopen(ziadost, timeout):
        videne.append((ziadost.full_url, ziadost.get_method(), ziadost.get_header("Authorization"), timeout))
        return io.BytesIO(b'{"result": "valid", "errors": null, "warnings": "w", "type": "create_entry"}')
    monkeypatch.setattr(priprava.urllib.request, "urlopen", urlopen)
    ha = priprava.Ha("192.0.2.10", {"token": "vzor"})
    assert asyncio.run(ha.kontrola_nastavenia())["warnings"] == "w" and asyncio.run(ha.potvrd_integraciu("tok")) is True
    assert videne == [("http://192.0.2.10/api/config/core/check_config", "POST", "Bearer vzor", 300),
                      ("http://192.0.2.10/api/config/config_entries/flow/tok", "POST", "Bearer vzor", 900)]
