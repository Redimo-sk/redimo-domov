"""Krok 06-domacnost cez falošné stroje ha, mozog a agenti."""
import json
import os
import subprocess
import sys

import pytest

from rd import kroky as K
from rd.kroky import k06_domacnost as k06
from rd.stroj import ChybaPrikazu, Stroj, Vystup

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HA_ADRESA = "192.0.2.10"
MOZOG_ADRESA = "192.0.2.20"
AGENTI_ADRESA = "192.0.2.30"
CAS_ZALOHY = "20261223-101500"


def _zakladny_profil_bytes() -> dict:
    """Vymyslený platný profil (vzorová domácnosť) ako cesta -> obsah."""
    dom = {
        "verzia": 1, "id": "vzorova-domacnost", "nazov": "Vzorová domácnosť",
        "jazyk": "sk", "casove_pasmo": "Europe/Bratislava",
        "asistentka": {"meno": "Kardea", "budiace_slovo": "hej kardea",
                       "oslovovanie": "vykanie"},
        "osoby": [{"id": "jana", "meno": "Jana", "oslovenie": "Jana",
                   "rola": "vlastnik", "pritomnost": None}],
        "moduly": {"hlas": True},
    }
    stroje = {"ha": {"adresa": HA_ADRESA, "port": 80},
              "mozog": {"adresa": MOZOG_ADRESA, "port": 8080},
              "agenti": {"adresa": AGENTI_ADRESA, "port": 8000}}
    miestnosti = [{"id": "obyvacka", "nazov": "Obývačka", "kde": "v obývačke",
                   "kam": "do obývačky", "oblast_ha": "vzor_obyvacka",
                   "satelit": None, "reproduktor": "media_player.vzor_reproduktor",
                   "hlasenia": True}]
    roly = {"svetla.obyvacka": ["light.vzor_svetlo"]}
    return {nazov: (json.dumps(hodnota, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            for nazov, hodnota in (("domacnost.json", dom), ("stroje.json", stroje),
                                   ("miestnosti.json", miestnosti), ("roly.json", roly))}


class FalsenyMozog(Stroj):
    """Falošný stroj: pamätá si súbory a príkazy, `over` profilu kontroluje štruktúru."""

    def __init__(self, meno="mozog", ip_adresa=MOZOG_ADRESA, navrh_otazky=None):
        self.meno = meno
        self.ip_adresa = ip_adresa
        self.navrh_otazky = navrh_otazky      # None = navrh ešte nebežal
        self.subory: dict = {}
        self.prava: dict = {}
        self.volania: list = []

    def _dir_platny(self, cesta: str) -> bool:
        nazvy = [f"{cesta}/{n}" for n in k06.SUBORY_PROFILU]
        if not all(n in self.subory for n in nazvy):
            return False
        try:
            dom = json.loads(self.subory[f"{cesta}/domacnost.json"])
            stroje = json.loads(self.subory[f"{cesta}/stroje.json"])
            json.loads(self.subory[f"{cesta}/miestnosti.json"])
            json.loads(self.subory[f"{cesta}/roly.json"])
        except ValueError:
            return False
        if dom.get("verzia") != 1:
            return False
        if not any(o.get("rola") == "vlastnik" for o in dom.get("osoby", []) if isinstance(o, dict)):
            return False
        for meno in ("ha", "mozog", "agenti"):
            s = stroje.get(meno)
            if not isinstance(s, dict) or not isinstance(s.get("adresa"), str) \
                    or type(s.get("port")) is not int:
                return False
        return True

    def _over_vystup(self, cesta: str) -> Vystup:
        if self._dir_platny(cesta):
            return Vystup(0, f"Profil domácnosti v {cesta} je v poriadku.\n", "")
        return Vystup(1, f"{cesta}: chýbajú alebo neplatné súbory profilu.\n", "")

    def _spusti_navrh(self, args: list) -> Vystup:
        ex = args[args.index("--existujuci") + 1]
        vystup = args[args.index("--vystup") + 1]
        if self._dir_platny(ex):
            for n in k06.SUBORY_PROFILU:
                self.subory[f"{vystup}/{n}"] = self.subory[f"{ex}/{n}"]
        else:
            self.subory.update({f"{vystup}/{n}": obsah
                                for n, obsah in _zakladny_profil_bytes().items()})
            # stroje.json s adresami z existujúceho návrhu sa zachová
            if f"{ex}/stroje.json" in self.subory:
                self.subory[f"{vystup}/stroje.json"] = self.subory[f"{ex}/stroje.json"]
        otazky = self.navrh_otazky if self.navrh_otazky is not None else []
        self.subory[f"{vystup}/otazky.json"] = json.dumps(otazky, ensure_ascii=False).encode("utf-8")
        return Vystup(0, f"Návrh profilu zapísaný do {vystup}.\n", "")

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        p = [str(c) for c in prikaz]
        self.volania.append(p)
        if p[0] == "install":
            return Vystup(0, "", "")
        if p[0] == "ip":
            text = (f"2: eth0    inet {self.ip_adresa}/24 brd 192.0.2.255 scope global eth0\\"
                    "       valid_lft forever preferred_lft forever\n") if self.ip_adresa else ""
            return Vystup(0, text, "")
        if p[0] == "python3" and p[1:2] == ["-I"] and p[2] == k06.KARDEA_BIN and p[3] == "over":
            return self._over_vystup(p[4] if len(p) > 4 else k06.PROFIL)
        if p[0] == "python3" and p[2] == k06.NAVRH_BIN and p[3] == "navrh":
            return self._spusti_navrh(p[4:])
        if p[:2] == ["rm", "-rf"]:
            self.subory = {c: o for c, o in self.subory.items() if not c.startswith(p[2] + "/")}
            return Vystup(0, "", "")
        if p[:2] == ["test", "-f"]:
            return Vystup(0 if p[2] in self.subory else 1, "", "")
        if p[:2] == ["test", "-d"]:
            kod = 0 if any(c.startswith(p[2] + "/") for c in self.subory) else 1
            return Vystup(kod, "", "")
        if p[0] == "date":
            return Vystup(0, CAS_ZALOHY + "\n", "")
        if p[0] == "mkdir":
            return Vystup(0, "", "")
        if p[:2] == ["cp", "-a"]:
            for n in k06.SUBORY_PROFILU:
                if f"{p[2]}/{n}" in self.subory:
                    self.subory[f"{p[3]}/{n}"] = self.subory[f"{p[2]}/{n}"]
            return Vystup(0, "", "")
        return Vystup(0, "", "")

    def citaj(self, cesta):
        if cesta in self.subory:
            return self.subory[cesta]
        raise ChybaPrikazu(f"cat: {cesta}: No such file or directory")

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        if not isinstance(obsah, bytes):
            obsah = obsah.encode("utf-8")
        self.subory[cesta] = obsah
        self.prava[cesta] = (prava, vlastnik)


class FalsenyHa:
    meno = "ha"

    def __init__(self, adresa=HA_ADRESA):
        self._adresa = adresa

    def adresa(self):
        return self._adresa


def kontext(mozog=None, ha=None, agenti=None):
    return K.Kontext(
        stroje={"hostitel": None,
                "ha": ha or FalsenyHa(),
                "mozog": mozog or FalsenyMozog(),
                "agenti": agenti or FalsenyMozog("agenti", AGENTI_ADRESA)},
        nastavenie={}, profil=None, zapis=lambda m: None)


# --- čisté rozbory ------------------------------------------------------------

def test_rozbor_ip_adres():
    assert k06.rozbor_ip_adres(
        "1: lo    inet 127.0.0.1/8 scope host lo\\\n"
        "2: eth0    inet 192.0.2.20/24 scope global eth0\\\n") == "192.0.2.20"
    assert k06.rozbor_ip_adres("1: lo    inet 127.0.0.1/8 scope host lo\\\n") is None
    assert k06.rozbor_ip_adres("") is None


def test_doplnene_stroje_zmenia_len_adresu():
    adresy = {"ha": HA_ADRESA, "mozog": MOZOG_ADRESA, "agenti": AGENTI_ADRESA}
    nove = json.loads(k06.doplnene_stroje("", adresy))
    assert nove == {"ha": {"adresa": HA_ADRESA, "port": 80}, "mozog": {"adresa": MOZOG_ADRESA, "port": 8080},
                    "agenti": {"adresa": AGENTI_ADRESA, "port": 8000}}
    nove["ha"]["port"], nove["mozog"]["port"], nove["nas"] = 8123, 9123, {"adresa": "192.0.2.40", "port": 445}
    znova = json.loads(k06.doplnene_stroje(json.dumps(nove), {**adresy, "ha": "192.0.2.99"}))
    assert znova["ha"] == {"adresa": "192.0.2.99", "port": 80}          # starý port by krok 08 nepripojil
    assert znova["mozog"]["port"] == 9123 and znova["nas"] == nove["nas"]


def test_rozbor_stroje_ha():
    assert k06.rozbor_stroje_ha('{"ha": {"adresa": "192.0.2.10", "port": 80}}') == "192.0.2.10:80"
    assert k06.rozbor_stroje_ha('{"ha": {"port": 80}}') is None
    assert k06.rozbor_stroje_ha("nie je json") is None


def test_rozbor_otazky():
    text = json.dumps([{"id": "vlastnik", "otazka": "Kto je vlastník?", "navrh": "Jana",
                        "kam": "domacnost.json"}, {"id": "x"}, "zle"])
    assert k06.rozbor_otazky(text) == ["Kto je vlastník? Návrh: Jana."]
    assert k06.rozbor_otazky("[]") == []
    assert k06.rozbor_otazky("nie je json") == []
    assert k06.rozbor_otazky('{"a": 1}') == []


def test_krok_je_nacitany_a_zavisi_od_04_ha():
    kroky = K.nacitaj_kroky()
    assert "06-domacnost" in kroky
    assert kroky["06-domacnost"].zavisi == ("04-ha",)
    assert "prijmi-profil" in kroky["06-domacnost"].clovek


# --- sprav() -------------------------------------------------------------------

def test_sprav_nahra_programy_pripravi_navrh_a_do_profilu_nic_nezapise():
    s = FalsenyMozog(navrh_otazky=[{"id": "vlastnik", "otazka": "Kto je vlastník?",
                                    "navrh": "Jana", "kam": "domacnost.json"}])
    k06.KROK.sprav(kontext(mozog=s))
    assert s.subory[k06.KARDEA_BIN] == k06.DOMACNOST_V_REPO.read_bytes()
    assert s.subory[k06.NAVRH_BIN] == k06.NAVRH_V_REPO.read_bytes()
    assert s.subory[k06.TVARY_NA_STROJI] == k06.TVARY_V_REPO.read_bytes()
    assert ["install", "-d", "-m", "750", "-o", "root", "-g", "kardea", k06.NAVRH] in s.volania
    stroje = json.loads(s.subory[f"{k06.NAVRH}/stroje.json"])
    assert stroje["ha"] == {"adresa": HA_ADRESA, "port": 80}
    assert stroje["mozog"] == {"adresa": MOZOG_ADRESA, "port": 8080}
    assert stroje["agenti"] == {"adresa": AGENTI_ADRESA, "port": 8000}
    navrh_volania = [v for v in s.volania if len(v) > 2 and v[2] == k06.NAVRH_BIN]
    assert navrh_volania == [["python3", "-I", k06.NAVRH_BIN, "navrh", "--existujuci", k06.PROFIL,
                              "--ha", f"http://{HA_ADRESA}:80", "--vystup", k06.NAVRH]]
    assert f"{k06.NAVRH}/domacnost.json" in s.subory
    assert not any(c.startswith(k06.PROFIL + "/") for c in s.subory)


def s_profilom(otazky=(), port=80):
    s = FalsenyMozog(navrh_otazky=list(otazky))
    for n, obsah in _zakladny_profil_bytes().items():
        s.subory[f"{k06.PROFIL}/{n}"] = obsah
    stroje = json.loads(s.subory[f"{k06.PROFIL}/stroje.json"])
    stroje["ha"]["port"] = port
    s.subory[f"{k06.PROFIL}/stroje.json"] = json.dumps(stroje).encode()
    return s


def navrhy(s):
    return [v for v in s.volania if len(v) > 2 and v[2] == k06.NAVRH_BIN]


def test_platny_profil_krok_necha_a_novy_navrh_len_na_poziadanie():
    s = s_profilom()
    k06.KROK.sprav(kontext(mozog=s))
    assert navrhy(s) == [] and all(z.ok for z in K.over_krok(k06.KROK, kontext(mozog=s)))
    k06.KROK.navrhni(kontext(mozog=s))                          # v Home Assistante nič nepribudlo
    assert navrhy(s)[0][5] == k06.PROFIL and not any(c.startswith(k06.NAVRH + "/") for c in s.subory)
    s.navrh_otazky = [{"id": "o", "otazka": "Čo je nové?", "navrh": "nič"}]
    k06.KROK.navrhni(kontext(mozog=s))
    assert [z.ok for z in K.over_krok(k06.KROK, kontext(mozog=s))] == [True, True, False]


def test_navrh_bez_otazok_tiez_caka_na_cloveka():
    s = s_profilom()
    s.subory[f"{k06.NAVRH}/domacnost.json"], s.subory[f"{k06.NAVRH}/otazky.json"] = b"{}", b"[]"
    z = K.over_krok(k06.KROK, kontext(mozog=s))
    assert not z[2].ok and "čaká na potvrdenie" in z[2].co and "prijmi-profil" in z[2].rada


def test_stary_port_home_assistanta_v_profile_sa_opravi():
    s = s_profilom(port=8123)
    z = K.over_krok(k06.KROK, kontext(mozog=s))
    assert not z[1].ok and ":8123" in z[1].co
    k06.KROK.sprav(kontext(mozog=s))
    assert k06.KROK.prijmi(kontext(mozog=s)) == 0
    assert all(z.ok for z in K.over_krok(k06.KROK, kontext(mozog=s)))


def test_uprava_v_navrhu_prezije_dalsi_beh_a_po_prijati_navrh_zanikne():
    s = FalsenyMozog(navrh_otazky=[{"id": "vlastnik", "otazka": "Kto je vlastník?", "navrh": "Jana"}])
    k06.KROK.sprav(kontext(mozog=s))
    dom = json.loads(s.subory[f"{k06.NAVRH}/domacnost.json"])
    dom["nazov"] = "Náš dom"
    s.subory[f"{k06.NAVRH}/domacnost.json"] = json.dumps(dom, ensure_ascii=False).encode()
    k06.KROK.sprav(kontext(mozog=s))
    assert json.loads(s.subory[f"{k06.NAVRH}/domacnost.json"])["nazov"] == "Náš dom"
    assert not all(z.ok for z in K.over_krok(k06.KROK, kontext(mozog=s)))      # otázky čakajú na človeka
    assert k06.KROK.prijmi(kontext(mozog=s)) == 0
    assert not any(c.startswith(k06.NAVRH + "/") for c in s.subory)
    assert all(z.ok for z in K.over_krok(k06.KROK, kontext(mozog=s)))          # po prijatí je krok hotový


def test_zmenena_adresa_ha_sa_dostane_do_noveho_navrhu():
    s = FalsenyMozog(navrh_otazky=[])
    k06.KROK.sprav(kontext(mozog=s))
    k06.KROK.prijmi(kontext(mozog=s))
    nova = FalsenyHa("192.0.2.99")
    k06.KROK.sprav(kontext(mozog=s, ha=nova))
    assert k06.KROK.prijmi(kontext(mozog=s, ha=nova)) == 0
    assert all(z.ok for z in K.over_krok(k06.KROK, kontext(mozog=s, ha=nova)))


def test_sprav_bez_adresy_ha_je_chyba():
    with pytest.raises(ChybaPrikazu, match="ha nemá"):
        k06.KROK.sprav(kontext(ha=FalsenyHa(None)))


# --- over() ---------------------------------------------------------------------

def test_over_bez_profilu_nie_je_hotovy():
    z = K.over_krok(k06.KROK, kontext())
    assert len(z) == 3
    assert not z[0].ok and "06-domacnost" in z[0].rada
    assert z[2].ok                      # žiadny návrh = žiadne čakajúce otázky


def test_over_vypise_najviac_12_otazok_do_rady():
    otazky = [{"id": f"o{i}", "otazka": f"Otázka číslo {i}?", "navrh": "x", "kam": "y"}
              for i in range(15)]
    s = FalsenyMozog(navrh_otazky=otazky)
    k06.KROK.sprav(kontext(mozog=s))
    z = K.over_krok(k06.KROK, kontext(mozog=s))
    assert not z[2].ok and "15 otázok" in z[2].co
    assert "12. Otázka číslo 11?" in z[2].rada
    assert "13." not in z[2].rada
    assert "ďalších 3" in z[2].rada
    assert "prijmi-profil" in z[2].rada


def test_over_adresa_ha_ma_sediet_so_skutocnou():
    s = FalsenyMozog(navrh_otazky=[])
    k06.KROK.sprav(kontext(mozog=s))
    assert k06.KROK.prijmi(kontext(mozog=s)) == 0
    assert all(z.ok for z in K.over_krok(k06.KROK, kontext(mozog=s)))
    zle = K.over_krok(k06.KROK, kontext(mozog=s, ha=FalsenyHa("192.0.2.99")))
    assert not zle[1].ok and "192.0.2.99" in zle[1].co


def test_po_prijmi_je_krok_hotovy():
    s = FalsenyMozog(navrh_otazky=[])
    k06.KROK.sprav(kontext(mozog=s))
    assert k06.KROK.prijmi(kontext(mozog=s)) == 0
    z = K.over_krok(k06.KROK, kontext(mozog=s))
    assert all(z.ok for z in z), [x.co for x in z if not x.ok]


# --- prijmi() -------------------------------------------------------------------

def test_prijmi_bez_navrho_vrati_1():
    s = FalsenyMozog()
    assert k06.KROK.prijmi(kontext(mozog=s)) == 1
    assert not any(c.startswith(k06.PROFIL + "/") for c in s.subory)


def test_prijmi_neplatny_navrh_nekopiruje():
    s = FalsenyMozog(navrh_otazky=[])
    k06.KROK.sprav(kontext(mozog=s))
    del s.subory[f"{k06.NAVRH}/roly.json"]      # návrh je neplatný
    assert k06.KROK.prijmi(kontext(mozog=s)) == 1
    assert not any(c.startswith(k06.PROFIL + "/") for c in s.subory)


def test_prijmi_platny_navrh_prevezme_s_pravami_a_zalohou():
    s = s_profilom(port=8123)                                   # predošlý hotový profil
    k06.KROK.sprav(kontext(mozog=s))
    assert k06.KROK.prijmi(kontext(mozog=s)) == 0
    assert ["cp", "-a", k06.PROFIL, f"{k06.ZALOHY}/{CAS_ZALOHY}"] in s.volania
    assert f"{k06.ZALOHY}/{CAS_ZALOHY}/domacnost.json" in s.subory   # záloha vznikla
    assert ["install", "-d", "-m", "750", "-o", "root", "-g", "kardea", k06.PROFIL] in s.volania
    for n in k06.SUBORY_PROFILU:
        assert f"{k06.PROFIL}/{n}" in s.subory
        assert s.prava[f"{k06.PROFIL}/{n}"] == (0o640, "root:kardea")


# --- CLI bin/domov prijmi-profil -------------------------------------------------

def stroje():
    """Vstup pre bin/domov cez REDIMO_DOMOV_STROJE (vyberie sa cez TEST_K06_SCENAR)."""
    scenar = os.environ.get("TEST_K06_SCENAR", "prijmi_ok")
    mozog = FalsenyMozog()
    if scenar == "prijmi_ok":
        mozog.navrh_otazky = []
        k06.KROK.sprav(kontext(mozog=mozog))
    return {"hostitel": None, "ha": FalsenyHa(), "mozog": mozog,
            "agenti": FalsenyMozog("agenti", AGENTI_ADRESA)}


def spusti_domov(args, scenar):
    env = dict(os.environ)
    env["REDIMO_DOMOV_STROJE"] = "testy.test_krok_domacnost"
    env["TEST_K06_SCENAR"] = scenar
    return subprocess.run([sys.executable, os.path.join(REPO, "bin", "domov"), *args],
                          capture_output=True, text=True, cwd=REPO, env=env, timeout=60)


def test_domov_prijmi_profil_prijme_navrh_kod_0():
    r = spusti_domov(["prijmi-profil"], "prijmi_ok")
    assert r.returncode == 0, r.stderr
    assert "prijatý" in r.stdout


def test_domov_prijmi_profil_bez_navrho_kod_1():
    r = spusti_domov(["prijmi-profil"], "prazdny")
    assert r.returncode == 1
    assert "nezmenený" in r.stdout


def test_domov_prijmi_profil_json():
    r = spusti_domov(["prijmi-profil", "--json"], "prijmi_ok")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["prijmi_profil"] == 0
