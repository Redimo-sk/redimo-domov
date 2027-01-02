"""Krok 06-domacnost cez falošné stroje ha, mozog a agenti."""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader

import pytest

from rd import clenovia as C
from rd import kroky as K
from rd import suhlasy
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
        self.zalozena = True                  # domov-clenovia zaloz už v konzole prebehol
        self.moduly = ""                      # súbory modulov, ktoré nechala doterajšia verzia
        self.schemy = {1}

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
        return Vystup(0, f"Návrh profilu zapísaný do {vystup}: 5 miestností.\nĎalších 7 drobností má navrhnutú hodnotu.\n", "")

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
        if p[0] == "systemctl" and p[1] in ("is-active", "is-enabled"):       # beží, čo krok preniesol
            je = f"/etc/systemd/system/{p[2]}" in self.subory and ["systemctl", "restart", p[2]] in self.volania
            return Vystup(0, {"is-active": "active", "is-enabled": "enabled"}[p[1]] if je else "", "")
        if p[0] == "mariadb":
            self.schemy |= {v for v, subor in C.SCHEMY.items() if vstup and f"VALUES ({v}," in vstup}
            return Vystup(0, "\n".join(map(str, self.schemy)) if "rd_schema" in p[-1] else str(int(self.zalozena)), "")
        if p[0] == C.TREZOR and p[1] == "napln":
            self.subory[C.TREZOR_SUBOR] = b"..."
        if p[:2] == ["rm", "-rf"]:
            self.subory = {c: o for c, o in self.subory.items() if not c.startswith(p[2] + "/")}
            return Vystup(0, "", "")
        if p[:2] == ["test", "-f"]:
            return Vystup(0 if p[2] in self.subory else 1, "", "")
        if p[:2] == ["test", "-d"]:
            kod = 0 if any(c.startswith(p[2] + "/") for c in self.subory) else 1
            return Vystup(kod, "", "")
        if p[0] == "find":
            return Vystup(0, self.moduly, "")
        if p[0] == "date":
            return Vystup(0, CAS_ZALOHY + "\n", "")
        if p[0] == "mkdir":
            return Vystup(0, "", "")
        if p[:2] == ["cp", "-a"]:
            self.subory.update({p[3] + c[len(p[2]):]: o for c, o in self.subory.items() if c.startswith(p[2] + "/")})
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


def test_rozbor_adresy():
    stroje = {"ha": {"adresa": "192.0.2.10", "port": 80}, "mozog": {"adresa": "192.0.2.20", "port": 8080}}
    assert k06.rozbor_adresy(json.dumps(stroje)) == {"ha": "192.0.2.10:80", "mozog": "192.0.2.20"}
    assert k06.rozbor_adresy('{"ha": {"port": 80}}') == k06.rozbor_adresy("nie je json") == {}


def test_rozbor_otazky():
    text = json.dumps([{"id": "vlastnik", "otazka": "Kto je vlastník?", "navrh": "Jana",
                        "kam": "domacnost.json"}, {"id": "x"}, "zle", {"otazka": "Kde?"},
                       {"otazka": "Ktorá jednotka?", "navrh": "a.b", "kam": "miestnosti.json [obyvacka].satelit"},
                       {"otazka": "Ako sa volá?", "navrh": "Dom", "kam": "domacnost.json nazov, id"}])
    assert k06.rozbor_otazky(text) == [
        "Kto je vlastník? Návrh: Jana. Odpoveď patrí do súboru domacnost.json.", "Kde?",
        "Ktorá jednotka? Návrh: a.b. Odpoveď patrí do súboru miestnosti.json, pole [obyvacka].satelit.",
        "Ako sa volá? Návrh: Dom. Odpoveď patrí do súboru domacnost.json, pole nazov, id."]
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


def test_co_sa_medzi_otazky_nezmesti_krok_povie():
    vety = []
    k = kontext(mozog=FalsenyMozog(navrh_otazky=[{"id": "vlastnik", "otazka": "Kto?", "navrh": "Jana", "kam": "domacnost.json"}]))
    k.zapis = vety.append
    k06.KROK.sprav(k)
    assert vety[-1] == "Ďalších 7 drobností má navrhnutú hodnotu." and "prijmi-profil" in vety[-2]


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
    assert [z.ok for z in K.over_krok(k06.KROK, kontext(mozog=s))] == [True, True, False, True]     # posledné sú členovia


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


def test_zmenenu_adresu_stroja_mozog_kontrola_spozna_a_krok_opravi():
    s = s_profilom()
    s.ip_adresa = "192.0.2.77"
    zle = K.over_krok(k06.KROK, kontext(mozog=s))[1]
    assert not zle.ok and "stroj mozog má v profile adresu 192.0.2.20, skutočná je 192.0.2.77" in zle.co
    assert "Home Assistant" not in zle.co and "06-domacnost" in zle.rada and not zle.caka
    k06.KROK.sprav(kontext(mozog=s))
    z = K.over_krok(k06.KROK, kontext(mozog=s))                 # nová adresa je v návrhu, chýba už len súhlas
    assert z[1].ok and "v návrhu" in z[1].co and K.kod(z) == 3
    assert k06.KROK.prijmi(kontext(mozog=s)) == 0
    assert K.kod(K.over_krok(k06.KROK, kontext(mozog=s))) == 0
    assert json.loads(s.subory[f"{k06.PROFIL}/stroje.json"])["mozog"] == {"adresa": "192.0.2.77", "port": 8080}


def test_uprava_prijateho_profilu_ide_cez_navrh():
    s, hlasenia = s_profilom(), []
    k06.KROK.sprav(kontext(mozog=s))
    s.subory[f"{k06.PROFIL}/moduly/hudba.json"], s.subory[f"{k06.PROFIL}/moduly/tv.json"] = b'{"a": 1}', b"{}"
    pred = {c: o for c, o in s.subory.items() if not c.startswith(k06.NAVRH + "/")}
    k = K.Kontext(kontext(mozog=s).stroje, {}, None, hlasenia.append)
    assert k06.KROK.uprav(k) == 0 and "prijmi-profil" in hlasenia[0]
    assert {c: o for c, o in s.subory.items() if not c.startswith(k06.NAVRH + "/")} == pred    # platný profil sa nezmenil
    assert all(f"{k06.NAVRH}/{n}" in s.subory for n in (*k06.SUBORY_PROFILU, "moduly/hudba.json", "otazky.json"))
    z = K.over_krok(k06.KROK, kontext(mozog=s))
    assert K.kod(z) == 3 and "Čo chcete v profile domácnosti zmeniť?" in z[2].rada
    dom = {**profil(s), "nazov": "Náš dom"}
    s.subory[f"{k06.NAVRH}/domacnost.json"] = json.dumps(dom).encode()
    s.subory[f"{k06.NAVRH}/moduly/hudba.json"] = b'{"a": 2}'
    del s.subory[f"{k06.NAVRH}/moduly/tv.json"]
    assert k06.KROK.uprav(k) == 0 and "už čaká" in hlasenia[1]                                 # rozrobené úpravy ostanú
    assert k06.KROK.prijmi(kontext(mozog=s)) == 0
    assert profil(s)["nazov"] == "Náš dom" and s.subory[f"{k06.PROFIL}/moduly/hudba.json"] == b'{"a": 2}'
    assert f"{k06.PROFIL}/moduly/tv.json" not in s.subory and f"{k06.ZALOHY}/{CAS_ZALOHY}/moduly/tv.json" in s.subory
    assert ["chown", "-R", "root:kardea", f"{k06.PROFIL}/moduly"] in s.volania
    assert not any(c.startswith(k06.NAVRH + "/") for c in s.subory)
    assert K.kod(K.over_krok(k06.KROK, kontext(mozog=s))) == 0


def test_navrh_z_home_assistanta_nezmaze_udaje_modulov():
    s = s_profilom([{"id": "o", "otazka": "Čo je nové?"}])
    s.subory[f"{k06.PROFIL}/moduly/hudba.json"] = b"{}"
    k06.KROK.navrhni(kontext(mozog=s))
    assert k06.KROK.prijmi(kontext(mozog=s)) == 0 and f"{k06.PROFIL}/moduly/hudba.json" in s.subory


def test_bez_platneho_profilu_nie_je_co_upravovat():
    s, hlasenia = FalsenyMozog(), []
    assert k06.KROK.uprav(K.Kontext(kontext(mozog=s).stroje, {}, None, hlasenia.append)) == 1
    assert "nie je čo upravovať" in hlasenia[0] and not s.subory


def test_kym_navrh_caka_caka_sa_len_na_cloveka():
    s = FalsenyMozog(navrh_otazky=[{"id": "vlastnik", "otazka": "Kto je správca?", "navrh": "Jana"}])
    assert K.kod(K.over_krok(k06.KROK, kontext(mozog=s))) == 1                    # krok ešte nebežal, človek nemá čo robiť
    k06.KROK.sprav(kontext(mozog=s))
    assert K.kod(K.over_krok(k06.KROK, kontext(mozog=s))) == 3
    s.ip_adresa = "192.0.2.77"                                                    # návrh má starú adresu, najprv krok
    assert K.kod(K.over_krok(k06.KROK, kontext(mozog=s))) == 1
    s.ip_adresa = MOZOG_ADRESA
    s.zalozena = False
    assert k06.KROK.prijmi(kontext(mozog=s)) == 0
    assert K.kod(K.over_krok(k06.KROK, kontext(mozog=s))) == 3                    # chýba už len zakladacia listina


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
    assert not z[2].ok and "otázok je 15" in z[2].co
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


# --- na čo sa pýta nová verzia ----------------------------------------------------

ZMENY = ("## 2027.3.0\nSúhlas: pocasie: Smie si dom pýtať počasie z internetu?\n\n## 2027.2.0\n"
         "Súhlas: kamery: Chcete zapnúť kamery?; hlas: Smie dom hovoriť?\n\n## 2027.1.0\nSúhlas: žiadny\n")


@pytest.fixture
def nova_verzia(tmp_path, monkeypatch):
    """Doterajšia verzia mala modul hlas, nová prináša kamery a tv. V profile boli zapnuté vopred všetky tri."""
    for modul in ("hlas", "kamery", "tv"):
        cesta = tmp_path / "jadro" / "moduly" / modul / "modul.json"
        cesta.parent.mkdir(parents=True)
        cesta.write_text("{}", encoding="utf-8")
    (tmp_path / "ZMENY.md").write_text(ZMENY, encoding="utf-8")
    monkeypatch.setattr(suhlasy, "REPO", tmp_path)
    s = s_profilom()
    s.subory[f"{k06.PROFIL}/domacnost.json"] = json.dumps(
        {**profil(s), "moduly": {"hlas": True, "kamery": True, "tv": True}}).encode()
    s.moduly = f"{k06.MODULY}/hlas/modul.json\n{k06.MODULY}/hlas/balicek.yaml.tpl\n"
    return s


def profil(s):
    return json.loads(s.subory[f"{k06.PROFIL}/domacnost.json"])


def test_novy_modul_s_otazkou_sa_sam_nezapne(nova_verzia):
    s, vsetky = nova_verzia, {"hlas": True, "kamery": True, "tv": True}
    doteraz, s.moduly = s.moduly, ""
    k06.KROK.sprav(kontext(mozog=s))
    assert "suhlasy" not in profil(s) and profil(s)["moduly"] == vsetky       # prvá inštalácia: človek si práve vybral
    s.moduly, pred = doteraz, dict(s.subory)
    assert K.nasucho(kontext(mozog=s)).stroje["mozog"] and not k06.KROK.sprav(K.nasucho(kontext(mozog=s))) and s.subory == pred
    k06.KROK.sprav(kontext(mozog=s))
    assert profil(s)["moduly"] == {**vsetky, "kamery": False} and profil(s)["suhlasy"] == {"kamery": None}
    assert s.subory[f"{k06.ZALOHY}/{CAS_ZALOHY}/domacnost.json"] == pred[f"{k06.PROFIL}/domacnost.json"]
    assert not any(c.startswith(k06.SKUSKA) for c in s.subory)
    # Čo človek rozhodol, na to sa už nikto nepýta, aj keď sa modul ešte len bude nasadzovať.
    s.subory[f"{k06.PROFIL}/domacnost.json"] = json.dumps({**profil(s), "moduly": vsetky, "suhlasy": {"kamery": True}}).encode()
    k06.KROK.sprav(kontext(mozog=s))
    cakaju = suhlasy.cakaju(kontext(mozog=s))
    assert profil(s)["moduly"] == vsetky and set(cakaju) == {"pocasie", "kanal"}
    assert next(iter(cakaju)) == "pocasie"


@pytest.fixture
def prikaz_suhlasu(nova_verzia, monkeypatch):
    s, k = nova_verzia, kontext(mozog=nova_verzia)
    k06.KROK.sprav(k)
    zdroj = SourceFileLoader("domov_suhlas", os.path.join(REPO, "bin", "domov"))
    domov = module_from_spec(spec_from_loader("domov_suhlas", zdroj))
    zdroj.exec_module(domov)
    spustene, vysledok = [], [K.Zistenie(True, "Dobre.")]
    monkeypatch.setattr(domov, "vytvor_kontext", lambda: k)
    monkeypatch.setattr(domov.A, "jediny_beh", contextlib.nullcontext)
    monkeypatch.setattr(domov.K, "ZAMOK_KROKU", str(suhlasy.REPO / "krok.lock"))
    monkeypatch.setattr(domov.K, "sprav", lambda krok, *a: spustene.append(krok) or vysledok)

    return domov, s, spustene, vysledok


def test_odpoved_cloveka_na_otazky_novej_verzie(prikaz_suhlasu, capsys):
    domov, s, spustene, vysledok = prikaz_suhlasu

    def suhlas(*volby):
        kod = domov.main(["suhlas", *volby, "--json"])
        vystup = capsys.readouterr()
        assert kod != 1 or vystup.out, vystup.err
        return kod, json.loads(vystup.out) if vystup.out else {}

    # Aj keď čaká veľa rozhodnutí, človek dostane vždy len jednu otázku.
    kod, von = suhlas()
    assert kod == 0 and list(von["cakaju"]) == ["kamery", "pocasie", "kanal"]
    assert len(von["hlasenia"]) == 1 and von["hlasenia"][0].count("?") == 1
    assert "Otázka pre človeka: Chcete zapnúť kamery? Kým neodpovie, ostáva to vypnuté." in von["hlasenia"][0]
    kod, von = suhlas("kamery", "nie")
    assert kod == 0 and list(von["cakaju"]) == ["pocasie", "kanal"]
    assert "počasie z internetu?" in von["hlasenia"][-1] and sum(h.count("?") for h in von["hlasenia"]) == 1
    assert profil(s)["suhlasy"] == {"kamery": False} and profil(s)["moduly"]["kamery"] is False and spustene == ["09-moduly"]
    assert suhlas("pocasie", "ano")[0] == 0 and list(suhlas()[1]["cakaju"]) == ["kanal"]
    assert profil(s)["suhlasy"] == {"kamery": False, "pocasie": True} and "pocasie" not in profil(s)["moduly"]
    assert not profil(s)["moduly"].get("kanal")
    assert suhlas("kanal", "ano")[0] == 0 and suhlas()[1]["hlasenia"][0].startswith("Na nič sa nepýtam")
    assert spustene[-1] == "11-kanal" and profil(s)["suhlasy"]["kanal"] is True
    assert suhlas("kamery", "ano")[0] == 0 and profil(s)["moduly"]["kamery"] is True                 # rozmyslieť sa dá vždy
    assert suhlas("neviem", "ano")[0] == suhlas("kamery")[0] == 2
    vysledok[:] = [K.Zistenie(False, "Kamera neodpovedá.", "Zapnite ju.")]
    kod, von = suhlas("pocasie", "nie")
    assert kod == 1 and "ešte neprejavilo: Kamera neodpovedá. Zapnite ju." in von["hlasenia"][-1]
    assert profil(s)["suhlasy"]["pocasie"] is False


def test_ponuka_je_len_na_citanie(prikaz_suhlasu, capsys):
    domov, s, spustene, _ = prikaz_suhlasu
    pred = profil(s)
    assert domov.main(["suhlasy", "--json"]) == 0
    temy = json.loads(capsys.readouterr().out)["temy"]
    volby = [m for t in temy.values() for m in t["moznosti"].values()]
    assert len(temy) == 8 and len(volby) == len(suhlasy.PONUKA) == 35
    assert all(not m["zapnute"] and m["nazov"] and m["prinos"] and m["udaje"] for m in volby)
    assert domov.main(["suhlasy"]) == 0
    text = capsys.readouterr().out
    assert text.count("vypnuté") == 35 and all(t["nazov"] in text for t in temy.values())
    assert domov.main(["suhlasy", "vsetky"]) == 2
    assert profil(s) == pred and not spustene


def test_prejdenie_temy_a_odvolanie(prikaz_suhlasu, monkeypatch, capsys):
    domov, s, spustene, _ = prikaz_suhlasu
    odpovede = iter(["áno", "ano", "nie", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(odpovede))
    assert domov.main(["suhlasy", "kamery"]) == 0
    assert "Najprv" in capsys.readouterr().out
    assert domov.main(["suhlasy", "kamery", "--json"]) == 0
    temy = json.loads(capsys.readouterr().out)["temy"]
    assert list(temy) == ["kamery"] and all(m["zapnute"] for m in temy["kamery"]["moznosti"].values())
    assert domov.main(["suhlasy", "kamery"]) == 0
    assert "Vypnuté aj" in capsys.readouterr().out and spustene == ["09-moduly"] * 3
    assert profil(s)["suhlasy"] == {"kamery": None, "obraz_kamery": False, "osoba_pri_dverach": False}
    assert domov.main(["suhlas", "osoba_pri_dverach", "ano"]) == 1
    assert "obraz_kamery" in capsys.readouterr().err and not profil(s)["suhlasy"]["osoba_pri_dverach"]


def test_odvolanie_a_neuspesne_nasadenie(prikaz_suhlasu, monkeypatch, capsys):
    domov, s, _, vysledok = prikaz_suhlasu
    assert domov.main(["suhlas", "priebeh", "ano"]) == 0
    vysledok[:] = [K.Zistenie(False, "Bez spojenia.")]
    monkeypatch.setattr("builtins.input", lambda _: "nie")
    assert domov.main(["suhlasy", "denniky"]) == 1
    text = capsys.readouterr().out
    assert "vymaže" in text and "ešte neprejavilo" in text and profil(s)["suhlasy"]["priebeh"] is False


@pytest.mark.parametrize("koniec", ["koniec", None])
def test_nejasna_odpoved_a_koniec_nic_nezapnu(prikaz_suhlasu, monkeypatch, koniec):
    domov, s, spustene, _ = prikaz_suhlasu
    pred = profil(s)
    odpovede = iter(["všetko", koniec])

    def odpoved(_):
        if (v := next(odpovede)) is None:
            raise EOFError
        return v

    monkeypatch.setattr("builtins.input", odpoved)
    assert domov.main(["suhlasy", "hlas"]) == 0 and not spustene and profil(s) == pred


# --- členovia domácnosti ----------------------------------------------------------

def test_clenov_nasadi_az_s_platnym_profilom_a_druhy_beh_nic_nemeni():
    s = FalsenyMozog(navrh_otazky=[])
    k06.KROK.sprav(kontext(mozog=s))
    assert not any(c.startswith(C.ZAKLAD) for c in s.subory)            # kým profil neplatí, nie je koho zapísať
    s.zalozena, hlasenia = False, []
    k = kontext(mozog=s)
    k.zapis = hlasenia.append
    assert k06.KROK.prijmi(k) == 0
    assert "domov-clenovia zaloz" in hlasenia[-1] and "domov-clenovia zaloz" in k06.KROK.clovek
    cakane = {f"{C.ZAKLAD}/{p}" for p in C.programy()} | {f"/etc/systemd/system/{j}" for j in C.JEDNOTKY} | {C.KONZOLA}
    assert cakane <= set(s.subory)
    assert s.schemy == {1, 3, 4, 6}
    poradie = [s.volania.index(v) for v in (["mariadb", "kardea"], [C.TREZOR, "generuj", C.TREZOR_KLUC], [C.TREZOR, "napln"],
                                            ["systemctl", "restart", C.PODPISOVAC], ["systemctl", "restart", C.SLUZBA])]
    assert poradie == sorted(poradie)
    z = K.over_krok(k06.KROK, k)
    assert [x.ok for x in z] == [True, True, True, False] and "domov-clenovia zaloz" in z[-1].rada
    s.subory[C.PONUKA] = b"{}"                                          # dom z času pred členmi: aktualizáciu to nevráti
    z = K.over_krok(k06.KROK, k)[-1]
    assert z.ok and z.co.startswith("Pozor") and "domov-clenovia zaloz" in z.co
    s.zalozena, s.volania = True, [v for v in s.volania if v[:2] == ["systemctl", "restart"]]
    restartov = len(s.volania)
    k06.KROK.sprav(k)
    assert sum(v[:2] == ["systemctl", "restart"] for v in s.volania) == restartov      # bežiace služby nevyruší
    assert all(x.ok for x in K.over_krok(k06.KROK, k))
    s.subory[C.STAV] = b'{"kluce": false}'                              # obnovený počítač má nový trezor
    z = K.over_krok(k06.KROK, k)[-1]
    assert not z.ok and "domov-clenovia obnov" in z.rada


def test_kazda_schema_ma_vlastne_cislo():
    """Rovnaké číslo v dvoch súboroch: dom, ktorý má prvý, by tabuľky z druhého nikdy nedostal a nikto by to nepovedal."""
    subory = sorted((C.REPO / "schema").glob("*.sql"))
    cisla = [int(c.read_text(encoding="utf-8").split("(`verzia`,`popis`) VALUES (")[1].split(",")[0]) for c in subory]
    # Medzera v číslach je v poriadku (nevydaný návrh), opakovanie a zlé poradie nie.
    assert cisla == [int(c.name[:3]) for c in subory] == sorted(set(cisla))


def test_programy_clenov_su_na_stroji_cele(tmp_path):
    """Skutočné súbory v samostatnom strome: program sa načíta a pomocník domácej skupiny tiež."""
    for p in C.programy():
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO, p), tmp_path / p)

    def spusti(*prikaz):
        return subprocess.run([sys.executable, "-I", "-X", "utf8", *prikaz], capture_output=True, text=True, encoding="utf-8",
                              cwd=tmp_path)
    r = spusti(str(tmp_path / "jadro/siet/clenovia.py"))
    assert r.returncode == 2 and "Použitie" in r.stderr, r.stderr
    assert spusti(str(tmp_path / "jadro/siet/podpisovac.py"), "--help").returncode == 0
    unit = (C.JEDNOTKY_V_REPO / C.ZAPNI).read_text(encoding="utf-8")
    program = unit.split('-c "')[1].split('"')[0].replace(C.ZAKLAD, str(tmp_path).replace("\\", "/")).split("; skupina.vybav")[0]
    subory = "(skupina.SCHEMA, skupina.JEDNOTKA_V_REPO, k03.MAPA_V_REPO, k03.SABLONY_V_REPO / 'qdrant.env.tpl')"
    r = spusti("-c", f"{program}; from rd.kroky import k03_trezor as k03; print(all(c.is_file() for c in {subory}))")
    assert r.stdout.strip() == "True", r.stderr


# --- CLI bin/domov prijmi-profil -------------------------------------------------

def stroje():
    """Vstup pre bin/domov cez REDIMO_DOMOV_STROJE (vyberie sa cez TEST_K06_SCENAR)."""
    scenar = os.environ.get("TEST_K06_SCENAR", "prijmi_ok")
    mozog = FalsenyMozog()
    if scenar == "s_profilom":
        mozog = s_profilom()
    if scenar == "prijmi_ok":
        mozog.navrh_otazky = []
        k06.KROK.sprav(kontext(mozog=mozog))
    return {"hostitel": None, "ha": FalsenyHa(), "mozog": mozog,
            "agenti": FalsenyMozog("agenti", AGENTI_ADRESA)}


def spusti_domov(args, scenar):
    env = dict(os.environ)
    env["REDIMO_DOMOV_STROJE"] = "testy.test_krok_domacnost"
    env["TEST_K06_SCENAR"] = scenar
    program = ("import runpy, sys; from rd import kroky; kroky.ZAMOK_KROKU = sys.argv.pop(1); "
               "runpy.run_path('bin/domov', run_name='__main__')")
    with tempfile.TemporaryDirectory() as priecinok:
        return subprocess.run([sys.executable, "-c", program, os.path.join(priecinok, "krok.lock"), *args],
                              capture_output=True, text=True, cwd=REPO, env=env, timeout=60)


def test_domov_prijmi_profil_prijme_navrh_kod_0():
    r = spusti_domov(["prijmi-profil"], "prijmi_ok")
    assert r.returncode == 0, r.stderr
    assert "prijatý" in r.stdout


def test_domov_prijmi_profil_bez_navrho_kod_1():
    r = spusti_domov(["prijmi-profil"], "prazdny")
    assert r.returncode == 1
    assert "nezmenený" in r.stdout


def test_domov_navrh_profilu_uprav():
    r = spusti_domov(["navrh-profilu", "--uprav"], "s_profilom")
    assert r.returncode == 0 and "Návrh na úpravu" in r.stdout, r.stderr
    r = spusti_domov(["navrh-profilu", "--uprav", "--json"], "prazdny")
    assert r.returncode == 1 and json.loads(r.stdout)["navrh_profilu"] == 1, r.stderr


def test_domov_prijmi_profil_json():
    r = spusti_domov(["prijmi-profil", "--json"], "prijmi_ok")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["prijmi_profil"] == 0


def test_prijmi_profil_vysvetli_pozastavenie_stareho_kanala():
    s, vety = s_profilom(), []
    cesta = f"{k06.PROFIL}/domacnost.json"
    profil = json.loads(s.subory[cesta])
    profil["moduly"]["kanal"] = True
    profil.get("suhlasy", {}).pop("kanal", None)
    s.subory[cesta] = json.dumps(profil).encode()
    k = K.Kontext(kontext(mozog=s).stroje, {}, None, vety.append)
    assert k06.KROK.uprav(k) == 0
    assert k06.KROK.prijmi(k) == 0
    assert vety.count(k06.suhlasy.POZASTAVENY_KANAL) == 1
    assert not k06.nacitaj_profil(s)["moduly"].get("kanal")
    assert "kanal" not in k06.nacitaj_profil(s)["suhlasy"]
