"""Testy pre krok 03-trezor: čisté rozbory, mapa a šablóny, over() a opakovateľné sprav() cez falošný stroj."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from rd import kroky as K
from rd.kroky import k03_trezor as k03
from rd.kroky.k03_trezor import (
    CLOVEK_TEXT, JEDNOTKA_MENO, JEDNOTKA_NA_STROJI, KLUC, KROK, MAPA_NA_STROJI,
    MAPA_V_REPO, POTVRDENIE, RUN_ADRESAR, SABLONY_NA_STROJI, SABLONY_V_REPO, SPUSTAC,
    SPUSTAC_V_REPO, TREZOR_BIN, TREZOR_V_REPO, VNUTORNE_KLUCE, nacitaj_mapu_repo,
    povinne_subory, rozbor_modov, rozbor_stat_kluca, rozbor_zoznam,
)
from rd.stroj import ChybaPrikazu, Stroj, Vystup

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "jadro" / "kardea" / "bin"))
import kardea_trezor_domov as t  # noqa: E402

VSETKY_KLUCE = {
    "KARDEA_LITELLM_KEY", "KARDEA_MOZOG_KLUC", "KARDEA_QDRANT_KLUC", "KARDEA_PAMAT_TOKEN",
    "KARDEA_PORTAL_UCTY_KEY", "KARDEA_HA_FILES_TOKEN", "KARDEA_ROLLBACK_TOKEN",
    "KARDEA_MQTT_PASS", "KARDEA_HA_SSH", "HA_TOKEN", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_REC_JSON", "ELEVENLABS_API_KEY",
    "KARDEA_SIET_SIETOVY", "KARDEA_SIET_PODPISOVY", "KARDEA_SKUPINA_ULOZENIE", "KARDEA_SKUPINA_SPOJENIE", "KARDEA_STARY_OBNOVOVACI_KOD", "KARDEA_KLUCE_DOMU",
    "KARDEA_APP_AUTORITA", "KARDEA_APP_KLUC", "KARDEA_GIT_ZRKADLA", "KARDEA_SLUZBY_KLUCE",
}


class FalsosnyTrezor(Stroj):
    """Stroj mozog s trezorom; meničské príkazy menia jeho stav."""

    def __init__(self, hotovy=False, potvrdeny=True):
        self.meno = "falsosny-mozog"
        self.volania = []          # (prikaz, vstup)
        self.zapisy = {}           # cesta -> (obsah, prava, vlastnik)
        self.subory = {}           # cesta -> obsah na "stroji"
        self.zoznam = {}           # meno -> aktívny
        self.tajomstva = {}        # meno -> vygenerovaná hodnota (test ju nesmie nájsť)
        self.kluc_ok = False
        self.jednotka_aktivna = False
        self.jednotka_enabled = False
        self.restarty = []
        self.starty = []
        self.run_subory = {}       # meno -> práva ako text
        self.odkazy = {}           # cesta v /etc/kardea -> cieľ odkazu
        self.potvrdeny = potvrdeny
        if hotovy:
            self.kluc_ok = True
            self.zoznam = {m: True for m in VNUTORNE_KLUCE}
            self.jednotka_aktivna = True
            self.jednotka_enabled = True
            self._napln()

    def _napln(self):
        for meno in povinne_subory(nacitaj_mapu_repo()):
            self.run_subory[meno] = "600"
            self.odkazy[f"/etc/kardea/{meno}"] = f"{RUN_ADRESAR}/{meno}"

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append((tuple(prikaz), vstup))
        p0 = prikaz[0]
        if p0 == "stat" and KLUC in prikaz:
            if self.kluc_ok:
                return Vystup(0, f"root root 400 {KLUC}\n", "")
            return Vystup(1, "", "No such file or directory")
        if p0 == SPUSTAC:
            pod = prikaz[1]
            if pod == "zoznam":
                riadky = [f"{m}  2026-01-01 00:00:00  "
                          + ("aktívny" if a else "neaktívny") for m, a in sorted(self.zoznam.items())]
                return Vystup(0, "\n".join(riadky) + ("\n" if riadky else ""), "")
            if pod == "zaloz":
                self.kluc_ok = True
                return Vystup(0, "", "")
            if pod == "generuj":
                meno = prikaz[2]
                if not self.zoznam.get(meno):
                    hodnota = f"vymyslene-tajomstvo-{meno}-q7x"
                    self.tajomstva[meno] = hodnota
                    self.zoznam[meno] = True
                return Vystup(0, "", "")
            if pod == "napln":
                self._napln()
                return Vystup(0, "", "")
            return Vystup(0, "", "")
        if p0 == "find":
            if not self.run_subory:
                return Vystup(1, "", "No such file or directory")
            return Vystup(0, "".join(f"{m} {RUN_ADRESAR}/{n}\n"
                                     for n, m in sorted(self.run_subory.items())), "")
        if p0 == "readlink":
            ciel = self.odkazy.get(prikaz[-1])
            return Vystup(0, ciel + "\n", "") if ciel else Vystup(1, "", "")
        if p0 == "test" and prikaz[2].startswith(RUN_ADRESAR):
            return Vystup(0 if prikaz[2].rpartition("/")[2] in self.run_subory else 1, "", "")
        if p0 == "test" and POTVRDENIE in prikaz:
            return Vystup(0 if self.potvrdeny else 1, "", "")
        if p0 == "systemctl":
            akcia = prikaz[1]
            if akcia == "is-active":
                return Vystup(0, "active\n", "") if self.jednotka_aktivna else Vystup(3, "", "inactive")
            if akcia == "is-enabled":
                return Vystup(0, "enabled\n", "") if self.jednotka_enabled else Vystup(1, "", "")
            if akcia == "enable":
                self.jednotka_enabled = True
                return Vystup(0, "", "")
            if akcia == "start":
                self.starty.append(prikaz[-1])
                self.jednotka_aktivna = True
                self._napln()
                return Vystup(0, "", "")
            if akcia == "restart":
                self.restarty.append(prikaz[-1])
                self._napln()
                return Vystup(0, "", "")
            return Vystup(0, "", "")
        return Vystup(0, "", "")

    def citaj(self, cesta):
        if cesta in self.subory:
            return self.subory[cesta]
        raise ChybaPrikazu("Stroj mozog: príkaz 'pct' skončil kódom 1: " + cesta)   # ako skutočný kontajner

    def zapis(self, cesta, obsah, *, prava=0o644, vlastnik="root:root"):
        data = obsah.encode("utf-8") if isinstance(obsah, str) else obsah
        self.zapisy[cesta] = (obsah, prava, vlastnik)
        self.subory[cesta] = data


def kontext(stroj):
    return K.Kontext(stroje={"hostitel": None, "ha": None, "mozog": stroj, "agenti": None},
                     nastavenie={}, profil=None, zapis=lambda m: None)


def stroje():
    """Vstup pre bin/domov cez REDIMO_DOMOV_STROJE (stav riadi TEST_TREZOR_POTVRDENY)."""
    potvrdeny = os.environ.get("TEST_TREZOR_POTVRDENY", "1") == "1"
    return {"hostitel": None, "ha": None,
            "mozog": FalsosnyTrezor(hotovy=True, potvrdeny=potvrdeny), "agenti": None}


# --- čisté rozbory a súbory v repozitári -------------------------------------

def test_rozbory_ciste():
    assert rozbor_zoznam("A  2026-01-01 00:00:00  aktívny\nB  2026-01-01 00:00:00  neaktívny\n") \
        == {"A": True, "B": False}
    assert rozbor_zoznam("") == {}
    assert rozbor_modov("600 /run/kardea/trezor/a\n644 /run/kardea/trezor/b\n") \
        == {"/run/kardea/trezor/a": "600", "/run/kardea/trezor/b": "644"}
    assert rozbor_stat_kluca("root root 400 /etc/kardea-trezor/kluc\n") == ("root", "root", "400")
    assert rozbor_stat_kluca("") is None


def test_mapa_a_sablony_prejdu_nacitaj_mapu_a_kluce_polozky():
    subory = t.nacitaj_mapu(str(MAPA_V_REPO))
    kluce = {}
    for meno, polozka in subory.items():
        kluce[meno] = t.kluce_polozky(polozka, str(SABLONY_V_REPO))
        if "sablona" in polozka:
            assert (SABLONY_V_REPO / polozka["sablona"]).exists()
    assert set().union(*kluce.values()) == VSETKY_KLUCE
    assert set(VNUTORNE_KLUCE) <= set().union(*kluce.values())
    assert kluce["litellm.env"] == ["KARDEA_LITELLM_KEY"]
    assert kluce["qdrant.env"] == ["KARDEA_QDRANT_KLUC"]
    assert kluce["google_tts.json"] == ["GOOGLE_REC_JSON"]
    assert povinne_subory(nacitaj_mapu_repo()) == [
        "ha_files_token", "litellm.env", "litellm_key", "mozog_kluc",
        "mqtt_pass", "portal_ucty_key", "qdrant.env", "rollback_token",
    ]


def test_spustac_a_jednotka_obsah():
    spustac = SPUSTAC_V_REPO.read_text(encoding="utf-8")
    assert 'exec /usr/bin/python3 -I /opt/kardea/bin/kardea_trezor_domov.py "$@"' in spustac
    jednotka = JEDNOTKA_NA_STROJI and (REPO / "instalacia" / "mozog" / "systemd"
                                       / "trezor-kardea.service").read_text(encoding="utf-8")
    assert "Type=oneshot" in jednotka and "RemainAfterExit=yes" in jednotka
    assert "After=mariadb.service" in jednotka
    assert "ExecStart=/usr/local/sbin/domov-trezor napln" in jednotka
    assert "Restart=on-failure" in jednotka and "RestartSec=20" in jednotka
    assert "LimitCORE=0" in jednotka


# --- over() -----------------------------------------------------------------

def test_over_hotovy_vsetko_ok():
    z = KROK.over(kontext(FalsosnyTrezor(hotovy=True)))
    assert len(z) == 6
    assert all(x.ok for x in z), [x.co for x in z if not x.ok]


def test_over_bez_potvrdenia_nie_je_hotovy():
    z = KROK.over(kontext(FalsosnyTrezor(hotovy=True, potvrdeny=False)))
    assert not all(x.ok for x in z)
    posledne = z[-1]
    assert posledne.ok is False and posledne.rada == CLOVEK_TEXT


def test_over_chybajuci_kluc_a_tajomstva():
    z = KROK.over(kontext(FalsosnyTrezor()))
    assert z[0].ok is False and "0400" in z[0].co
    assert z[1].ok is False and "KARDEA_LITELLM_KEY" in z[1].co


def test_over_zly_mod_a_odkaz_su_nesplnene():
    s = FalsosnyTrezor(hotovy=True)
    meno = povinne_subory(nacitaj_mapu_repo())[0]
    s.run_subory[meno] = "644"
    s.odkazy[f"/etc/kardea/{meno}"] = "/niekam/inam"
    z = KROK.over(kontext(s))
    assert z[3].ok is False and "0600" in z[3].co
    assert z[4].ok is False and meno in z[4].co


def test_over_bez_stroja_mozog():
    k = K.Kontext(stroje={"hostitel": None, "ha": None, "mozog": None, "agenti": None},
                  nastavenie={}, profil=None, zapis=lambda m: None)
    z = KROK.over(k)
    assert len(z) == 1 and z[0].ok is False


# --- sprav() ----------------------------------------------------------------

def test_sprav_prvy_beh_vsetko_nastavi():
    s = FalsosnyTrezor()
    KROK.sprav(kontext(s))
    assert set(s.zapisy) == ({TREZOR_BIN, SPUSTAC, MAPA_NA_STROJI, JEDNOTKA_NA_STROJI}
                             | {f"{SABLONY_NA_STROJI}/{p.name}" for p in SABLONY_V_REPO.glob("*.tpl")})
    assert s.zapisy[TREZOR_BIN][1] == 0o755 and s.zapisy[SPUSTAC][1] == 0o755
    assert s.zapisy[MAPA_NA_STROJI][1] == 0o644 and s.zapisy[JEDNOTKA_NA_STROJI][1] == 0o644
    assert s.zapisy[TREZOR_BIN][0] == TREZOR_V_REPO.read_bytes()
    prikazy = [v[0] for v in s.volania]
    assert (SPUSTAC, "zaloz") in prikazy
    for meno in VNUTORNE_KLUCE:
        assert (SPUSTAC, "generuj", meno) in prikazy
    assert any(p[0] == "systemctl" and p[1] == "enable" for p in prikazy)
    assert s.starty == [JEDNOTKA_MENO] and s.restarty == []
    assert s.kluc_ok and all(s.zoznam.get(m) for m in VNUTORNE_KLUCE)


def test_sprav_druhy_beh_nic_nezapise_a_nerestartuje():
    s = FalsosnyTrezor()
    KROK.sprav(kontext(s))
    s.volania.clear()
    s.zapisy.clear()
    s.restarty.clear()
    s.starty.clear()
    KROK.sprav(kontext(s))
    assert s.zapisy == {}                                   # žiadny zápis
    prikazy = [v[0] for v in s.volania]
    assert s.restarty == [] and s.starty == []             # žiadny reštart ani štart
    assert not any(p[0] == "systemctl" and p[1] in ("enable", "daemon-reload") for p in prikazy)
    assert (SPUSTAC, "zaloz") in prikazy                    # idempotentné príkazy áno


def test_sprav_pri_zmene_mapy_restartuje_jednotku():
    s = FalsosnyTrezor()
    KROK.sprav(kontext(s))
    s.subory[MAPA_NA_STROJI] = b"stara-mapa"
    s.volania.clear()
    s.zapisy.clear()
    s.restarty.clear()
    s.starty.clear()
    KROK.sprav(kontext(s))
    assert MAPA_NA_STROJI in s.zapisy
    assert s.restarty == [JEDNOTKA_MENO] and s.starty == []


def test_sprav_ziadne_tajomstvo_v_prikazoch_ani_zapisoch():
    s = FalsosnyTrezor()
    KROK.sprav(kontext(s))
    assert len(s.tajomstva) == len(VNUTORNE_KLUCE)
    vsetky_prikazy = json.dumps([[list(p), v] for p, v in s.volania], ensure_ascii=False)
    for cesta, (obsah, _, _) in s.zapisy.items():
        text = obsah.decode("utf-8", "ignore") if isinstance(obsah, bytes) else obsah
        for hodnota in s.tajomstva.values():
            assert hodnota not in text, cesta
            assert hodnota not in vsetky_prikazy


# --- CLI bin/domov cez podproces -------------------------------------------

def test_domov_over_bez_potvrdenia_kod_3():
    env = dict(os.environ)
    env["REDIMO_DOMOV_STROJE"] = "testy.test_krok_trezor"
    env["TEST_TREZOR_POTVRDENY"] = "0"
    r = subprocess.run([sys.executable, str(REPO / "bin" / "domov"), "over", "03-trezor"],
                       capture_output=True, text=True, cwd=REPO, env=env, timeout=60)
    assert r.returncode == 3, r.stderr
    assert "domov-trezor obnovovaci-kluc" in r.stdout


def test_domov_over_hotovy_kod_0():
    env = dict(os.environ)
    env["REDIMO_DOMOV_STROJE"] = "testy.test_krok_trezor"
    env["TEST_TREZOR_POTVRDENY"] = "1"
    r = subprocess.run([sys.executable, str(REPO / "bin" / "domov"), "over", "03-trezor"],
                       capture_output=True, text=True, cwd=REPO, env=env, timeout=60)
    assert r.returncode == 0, r.stderr + r.stdout


def test_chybajuci_subor_trezora_sa_najde_a_doplni():
    s = FalsosnyTrezor(hotovy=True)
    KROK.sprav(kontext(s))
    s.restarty.clear()
    KROK.sprav(kontext(s))
    assert s.restarty == []                                    # nič sa nezmenilo, nič sa nereštartuje
    zmiznuty = povinne_subory(nacitaj_mapu_repo())[0]
    del s.run_subory[zmiznuty]
    zle = [z.co for z in KROK.over(kontext(s)) if not z.ok]
    assert len(zle) == 1 and zmiznuty in zle[0]
    KROK.sprav(kontext(s))
    assert s.restarty == [] and all(z.ok for z in KROK.over(kontext(s)))      # doplní sa bez reštartu


def test_opakovany_krok_vzdy_naplni_dnesne_hodnoty():
    s = FalsosnyTrezor(hotovy=True)
    KROK.sprav(kontext(s))
    s.volania.clear()
    KROK.sprav(kontext(s))
    assert ((SPUSTAC, "napln"), None) in s.volania


def test_zmena_programu_trezora_ho_naplni_znova():
    s = FalsosnyTrezor(hotovy=True)
    KROK.sprav(kontext(s))
    s.restarty.clear()
    s.subory[TREZOR_BIN] = b"stary program"
    KROK.sprav(kontext(s))
    assert s.restarty == [JEDNOTKA_MENO]


def test_mapa_ide_na_stroj_vzdy_az_po_sablonach():
    """Krok 14 na dome, ktorý ešte nemal šablóny z nového vydania, vymenil len mapu. Trezor potom nenaplnil nič a po reštarte by bez
    tajomstiev ostal celý dom."""
    s, poradie = FalsosnyTrezor(), []
    s.zapis = lambda ciel, *a, **kw: poradie.append(ciel)
    s.subory.clear()
    k03.nasad_mapu(s)
    assert poradie[-1] == MAPA_NA_STROJI and len(poradie) == len(list(SABLONY_V_REPO.glob("*.tpl"))) + 1 > 5
    inde = [p for p in (k03.REPO / "rd").rglob("*.py") if p.name != "k03_trezor.py" and "MAPA_V_REPO" in p.read_text(encoding="utf-8")]
    assert inde == []
