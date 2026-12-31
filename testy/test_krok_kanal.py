"""Krok 11-kanal a príkazy bin/domov kanál cez falošný stroj mozog."""
import importlib.machinery
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from rd import kroky as K
from rd.kroky import k11_kanal as k11
from rd.stroj import ChybaPrikazu, Stroj, Vystup, len_cita

REPO = Path(__file__).resolve().parents[1]
TERAZ = int(datetime(2027, 1, 10, 8, 15, tzinfo=timezone.utc).timestamp())
KOD = "dom-" + "bkrtzmwqfh"
INY_KOD = "dom-" + "ccccccccdd"
ID = "1" * 8 + "-2222-4333-8444-" + "5" * 12
TAJNE = "SUKROMNA" + "CAST"


def vystup_klucov(x="a"):
    """Ako `kardea_kanal.py kluce`, navyše s poľom, ktoré von nesmie."""
    ec = {"kty": "EC", "crv": "P-256", "x": x * 43, "y": "b" * 43, "kid": "e" * 43, "use": "sig", "alg": "ES256"}
    okp = {"kty": "OKP", "crv": "Ed25519", "x": x * 43, "kid": "f" * 43, "use": "sig", "alg": "EdDSA"}
    return json.dumps({"keys": [{**ec, "d": TAJNE}, {**okp, "d": TAJNE}]})


class Mozog(Stroj):
    def __init__(self):
        self.meno, self.subory, self.volania, self.zapisy, self.terminaly = "mozog", {}, [], [], []
        self.bezi, self.zapnuta, self.trezor, self.schemy, self.spojenie = False, False, False, [1], ""
        self.kluce = vystup_klucov()
        self.dovod = Vystup(0, "", "")
        self.modul(True)

    def modul(self, zapnuty):
        self.subory[f"{k11.PROFIL}/domacnost.json"] = json.dumps({"moduly": {"kanal": zapnuty}, "suhlasy": {"kanal": zapnuty}}).encode()

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(list(prikaz))
        kod, text = 0, ""
        if prikaz == [k11.PROGRAM, "kluce"]:
            self.trezor, text = True, self.kluce
        elif prikaz[0] == k11.PROGRAM:
            text = f"výpis {prikaz[1]}\n"
        elif prikaz == [k11.SPUSTAC, "zoznam"]:
            text = "".join(f"{m}  2027-01-10 08:00:00  aktívny\n" for m in k11.TREZOR_MENA) if self.trezor else ""
        elif prikaz[0] == "mariadb" and vstup is not None:
            self.schemy.append(int(re.search(r"`rd_schema` .*VALUES \((\d+),", vstup).group(1)))
        elif prikaz[0] == "mariadb" and prikaz[-1] == k11.OTAZKA_SPOJENIA:
            text = self.spojenie
        elif prikaz[0] == "mariadb" and prikaz[-1] == k11.OTAZKA_DOVODU:
            return self.dovod
        elif prikaz[0] == "mariadb":
            text = "".join(f"{v}\n" for v in self.schemy)
        elif prikaz[:2] == ["systemctl", "is-active"]:
            kod, text = (0, "active\n") if self.bezi else (3, "inactive\n")
        elif prikaz[:2] == ["systemctl", "is-enabled"]:
            kod, text = (0, "enabled\n") if self.zapnuta else (1, "disabled\n")
        elif prikaz[0] == "systemctl" and prikaz[1] in ("enable", "disable"):
            self.zapnuta = prikaz[1] == "enable"
        elif prikaz[0] == "systemctl" and prikaz[1] in ("start", "restart", "stop"):
            self.bezi = prikaz[1] != "stop"
        elif prikaz[0] == "date":
            text = f"{TERAZ}\n"
        elif prikaz[0] == "test":
            kod = 0 if prikaz[2] in self.subory else 1
        return Vystup(kod, text, "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(f"cat {cesta}")
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.zapisy.append(cesta)
        self.subory[cesta] = obsah.encode() if isinstance(obsah, str) else obsah

    def terminal(self, prikaz):
        self.terminaly.append(list(prikaz))
        return 0

    def zmeny(self):
        """Príkazy, ktoré niečo menia."""
        return [v for v in self.volania if v[0] == "systemctl" and v[1] not in ("is-active", "is-enabled")]


@pytest.fixture
def vydanie(tmp_path, monkeypatch):
    """Nastaví obsah súboru s kľúčmi Redima vo vydaní; predvolene s jedným vymysleným."""
    cesta = tmp_path / "kanal_kluce_redima.json"
    monkeypatch.setattr(k11, "KLUCE_REDIMA_V_REPO", cesta)

    def nastav(zoznam):
        cesta.write_text(json.dumps(zoznam), encoding="utf-8")
    nastav([{"kty": "OKP", "crv": "Ed25519", "x": "c" * 43}])
    return nastav


@pytest.fixture
def k(vydanie):
    hlasenia = []
    kontext = K.Kontext({"mozog": Mozog()}, {}, None, hlasenia.append)
    kontext.hlasenia = hlasenia
    return kontext


def stav(k):
    return [(z.ok, z.co) for z in K.over_krok(k11.KROK, k)]


def pripoj(k):
    k11.KROK.sprav(k)
    assert k11.KROK.zadaj_kod(k, KOD) == 0
    k.stroje["mozog"].spojenie = "2027-01-10 08:14:00\n"


def test_krok_je_v_zozname_a_zavisi_od_trezora_a_profilu():
    assert K.nacitaj_kroky()["11-kanal"].zavisi == ("03-trezor", "06-domacnost")


def test_vydanie_ma_hlavny_a_nahradny_kluc_podpory():
    v_subore = json.loads((REPO / "instalacia" / "kanal_kluce_redima.json").read_text(encoding="utf-8"))
    assert [j["kid"] for j in v_subore] == list(k11.kluce_redima())
    assert list(k11.kluce_redima()) == ["Pjuv-kd6wYdvDBKKrqiLCRDTXs8-_8Dmt_Rxv8t5Q7A", "Lc-VGOkhZc7GdOF2fb04vKeySH7wg2WPA5v9CoOIAJE"]      # hlavný a náhradný


def test_vypnuty_kanal_je_hotovy_a_nic_nenahra(k):
    s = k.stroje["mozog"]
    s.modul(False)
    assert stav(k) == [(True, k11.VYPNUTY)]
    k11.KROK.sprav(k)
    assert s.zapisy == [] and s.zmeny() == [] and k.hlasenia == [k11.VYPNUTY]


def test_vypnutie_zastavi_sluzbu_a_kluce_ani_kod_nezmaze(k):
    s = k.stroje["mozog"]
    pripoj(k)
    pred = dict(s.subory)
    s.modul(False)
    pred.pop(f"{k11.PROFIL}/domacnost.json")
    assert [ok for ok, _ in stav(k)] == [True, False]
    s.volania.clear()
    k11.KROK.sprav(k)
    assert not s.bezi and not s.zapnuta and s.trezor and stav(k) == [(True, k11.VYPNUTY)]
    assert all(s.subory[c] == o for c, o in pred.items())
    assert not any(v[0] == "rm" or "odober" in v for v in s.volania)


def test_necitatelny_profil_sluzbu_nezastavi(k):
    s = k.stroje["mozog"]
    pripoj(k)
    s.subory[f"{k11.PROFIL}/domacnost.json"] = b"{"
    assert [ok for ok, _ in stav(k)] == [False]
    with pytest.raises(ChybaPrikazu, match="Profil domácnosti"):
        k11.KROK.sprav(k)
    assert s.bezi


def test_bez_kodu_pripravi_vsetko_ale_sluzbu_nespusti(k):
    s = k.stroje["mozog"]
    assert stav(k) == [(False, "Kanál na stroji mozog ešte nie je pripravený.")]
    k11.KROK.sprav(k)
    assert s.schemy == [1, 2, 5] and s.trezor and not s.bezi and not s.zapnuta
    for cesta in (k11.PROGRAM, k11.KONTROLA, k11.JEDNOTKA_NA_STROJI, k11.KLUCE_REDIMA, k11.REGISTRACIA,
                  "/opt/kardea/bin/kardea_kanal_protokol.py"):
        assert cesta in s.subory, cesta
    assert stav(k) == [(False, "Kanál čaká na registráciu domácnosti.")]
    assert "kanal-registracia" in k.hlasenia[-1] and k11.NASTAVENIE not in s.subory
    assert k11.KROK.program(k, "stav") == (0, "výpis stav\n")


def test_pripojenemu_kanalu_doplni_len_chybajucu_schemu(k):
    """Domácnosť, ktorá mala kanál pred ponukou doplnkov, dostane po aktualizácii len novú tabuľku."""
    pripoj(k)
    s = k.stroje["mozog"]
    s.schemy = [1, 2]
    assert stav(k) == [(False, "Kanál na stroji mozog ešte nie je pripravený.")]
    k11.KROK.sprav(k)
    assert s.schemy == [1, 2, 5] and s.bezi and all(ok for ok, _ in stav(k))


def test_kluce_redima_idu_na_stroj_pod_svojim_odtlackom(k):
    k11.KROK.sprav(k)
    (kid, jwk), = json.loads(k.stroje["mozog"].subory[k11.KLUCE_REDIMA]).items()
    assert kid == k11._protokol().kid(jwk)


@pytest.mark.parametrize("zle", [{}, [{"kty": "EC"}], [{"kty": "EC", "crv": "Ed25519", "x": "a"}], ["x"]])
def test_chybny_subor_klucov_vo_vydani_nic_nezmeni(k, vydanie, zle):
    vydanie(zle)
    with pytest.raises(ChybaPrikazu, match="nemá správny tvar"):
        k11.KROK.sprav(k)
    assert k.stroje["mozog"].zapisy == [] and [ok for ok, _ in stav(k)] == [False]


def test_vydanie_bez_kluca_sa_neda_pripojit(k, vydanie):
    s = k.stroje["mozog"]
    vydanie([])
    k11.KROK.sprav(k)
    assert stav(k) == [(False, k11.BEZ_KLUCA)] and k.hlasenia == [k11.BEZ_KLUCA]
    assert k11.KROK.registracia(k) is not None          # registrácia smie prebehnúť už teraz
    assert k11.KROK.zadaj_kod(k, KOD) == 1 and not s.bezi and k11.BEZ_KLUCA in k.hlasenia[-1]
    assert json.loads(s.subory[k11.NASTAVENIE])["domacnost"] == KOD
    k11.KROK.sprav(k)
    assert not s.bezi
    vydanie([{"kty": "OKP", "crv": "Ed25519", "x": "c" * 43}])   # nové vydanie: kód netreba zadávať znova
    assert [ok for ok, _ in stav(k)] == [False]
    k11.KROK.sprav(k)
    assert s.bezi and s.zapnuta


def test_kod_spusti_sluzbu_a_kontrola_rozlisi_portal_a_spojenie(k):
    s = k.stroje["mozog"]
    k11.KROK.sprav(k)
    assert k11.KROK.zadaj_kod(k, KOD) == 0 and s.bezi and s.zapnuta
    nastavenie = json.loads(s.subory[k11.NASTAVENIE])
    assert nastavenie == {"domacnost": KOD, "cesta_kontroly": k11.KONTROLA}
    assert stav(k)[0][1].startswith("Kanál čaká na zapnutie v portáli")
    s.spojenie = "2027-01-10 07:59:59\n"                        # o sekundu viac než 15 minút
    assert stav(k)[0][1].startswith("Kanál čaká na zapnutie v portáli")
    s.spojenie = "2027-01-10 08:00:00\n"
    assert stav(k) == [(True, "Kanál je pripojený, domácnosť sa za posledných 15 minút spojila s Redimom.")]
    s.spojenie = "2027-01-10 09:00:00\n"                        # čas z budúcnosti nie je dôkaz
    assert [ok for ok, _ in stav(k)] == [False]


def test_kontrola_povie_preco_kanal_stoji_aj_ked_sa_spaja(k):
    s = k.stroje["mozog"]
    pripoj(k)
    s.dovod = Vystup(0, "kanal_vypnuty channel_paused\n", "")
    z = K.over_krok(k11.KROK, k)
    assert [(x.ok, x.co, x.rada) for x in z] == [
        (False, "Kanál je v portáli Redimo vypnutý.", "Ak ho chcete používať, zapnite ho tam.")]
    assert len_cita(["mariadb", "kardea", "-N", "-B", "-e", k11.OTAZKA_DOVODU])
    for nic in (Vystup(0, "", ""), Vystup(0, "neznamy_kod peers\n", ""), Vystup(1, "kanal_vypnuty x", "chyba")):
        s.dovod = nic
        assert [ok for ok, _ in stav(k)] == [True]


def test_vypinac_a_stojaca_sluzba_su_vidiet(k):
    s = k.stroje["mozog"]
    pripoj(k)
    s.subory[k11.STOP] = b""
    assert "vypínačom" in stav(k)[0][1]
    del s.subory[k11.STOP]
    s.bezi = False
    assert stav(k) == [(False, f"Služba {k11.JEDNOTKA} nebeží.")]


def test_druhy_beh_nic_nemeni_a_zmena_programu_restartuje(k):
    s = k.stroje["mozog"]
    pripoj(k)
    s.volania.clear()
    s.zapisy.clear()
    k11.KROK.sprav(k)
    assert k11.KROK.zadaj_kod(k, KOD) == 0
    assert s.zapisy == [] and s.zmeny() == [] and not any(v[0] == "mariadb" and len(v) == 2 for v in s.volania)
    s.subory[k11.PROGRAM] = b"stara verzia"
    k11.KROK.sprav(k)
    assert s.zmeny() == [["systemctl", "restart", k11.JEDNOTKA]]


def test_skuska_nasucho_nic_nezmeni(k):
    s = k.stroje["mozog"]
    pred = dict(s.subory)
    skuska = K.nasucho(k)
    k11.KROK.sprav(skuska)
    assert s.subory == pred and not s.trezor and s.zmeny() == []
    assert {"prikaz": [k11.PROGRAM, "kluce"]} in skuska.stroje["mozog"].zaznam


def test_registracia_nesie_len_verejne_casti(k):
    s = k.stroje["mozog"]
    assert k11.KROK.registracia(k) is None and "sprav 11-kanal" in k.hlasenia[-1]
    k11.KROK.sprav(k)
    data = k11.KROK.registracia(k)
    assert set(data) == {"auth_jwk", "sign_jwk", "created_at", "odtlacky"}
    assert data["created_at"] == "2027-01-10T08:15:00Z"
    assert data["auth_jwk"]["kid"] == data["odtlacky"]["auth_jwk"] == "e" * 43
    assert data["sign_jwk"]["kid"] == data["odtlacky"]["sign_jwk"] == "f" * 43
    von = json.dumps(data) + " ".join(k.hlasenia) + str(s.volania) + str(list(s.subory.values()))
    assert TAJNE not in von
    # Do súboru niekto pridal súkromné pole: ani vtedy nejde von.
    ulozene = json.loads(s.subory[k11.REGISTRACIA])
    ulozene["sign_jwk"]["d"] = TAJNE
    s.subory[k11.REGISTRACIA] = json.dumps(ulozene).encode()
    assert TAJNE not in json.dumps(k11.KROK.registracia(k))
    s.kluce = vystup_klucov("z")                                 # trezor má iné kľúče
    k11.KROK.sprav(k)
    assert k11.KROK.registracia(k)["sign_jwk"]["x"] == "z" * 43


@pytest.mark.parametrize("zle", ['{"keys": [{"d": "%s"}]}' % TAJNE, TAJNE, '{"keys": []}'])
def test_zly_vystup_klucov_sa_nedostane_do_chyby(k, zle):
    k.stroje["mozog"].kluce = zle
    with pytest.raises(ChybaPrikazu) as e:
        k11.KROK.sprav(k)
    assert TAJNE not in str(e.value) and e.value.__suppress_context__
    assert k11.REGISTRACIA not in k.stroje["mozog"].subory


def test_vypnuty_kanal_neda_registraciu_ani_kod(k):
    s = k.stroje["mozog"]
    s.modul(False)
    assert k11.KROK.registracia(k) is None and k11.KROK.zadaj_kod(k, KOD) == 1
    assert s.zapisy == [] and "suhlas kanal ano" in k.hlasenia[-1]


@pytest.mark.parametrize("zly", ["dom-abcdefghij", "dom-bkrtz", KOD.upper(), KOD + "\n", ""])
def test_zly_tvar_kodu(k, zly):
    k11.KROK.sprav(k)
    assert k11.KROK.zadaj_kod(k, zly) == 2 and k11.NASTAVENIE not in k.stroje["mozog"].subory


def test_kod_bez_pripraveneho_stroja_nic_nezapise(k):
    assert k11.KROK.zadaj_kod(k, KOD) == 1 and k.stroje["mozog"].zapisy == []


def test_iny_kod_neprepise_a_volby_cloveka_ostanu(k):
    s = k.stroje["mozog"]
    pripoj(k)
    s.subory[k11.NASTAVENIE] = json.dumps({"domacnost": KOD, "auto_schvalenie": ["stav.technicky"]}).encode()
    assert k11.KROK.zadaj_kod(k, INY_KOD) == 1
    assert json.loads(s.subory[k11.NASTAVENIE])["domacnost"] == KOD
    assert k11.KROK.zadaj_kod(k, KOD) == 0
    assert json.loads(s.subory[k11.NASTAVENIE])["auto_schvalenie"] == ["stav.technicky"]


# --- bin/domov ------------------------------------------------------------------------------


@pytest.fixture
def domov(k, monkeypatch):
    nacitac = importlib.machinery.SourceFileLoader("domov_kanal", str(REPO / "bin" / "domov"))
    modul = importlib.util.module_from_spec(importlib.util.spec_from_loader(nacitac.name, nacitac))
    nacitac.exec_module(modul)
    monkeypatch.setattr(modul, "vytvor_kontext", lambda: K.Kontext(k.stroje, {}, None, print))
    monkeypatch.setattr(modul.K, "nacitaj_kroky", lambda *a: {"11-kanal": k11.KROK})
    return modul.main


def test_registracia_vypise_cisty_json(k, domov, capsys):
    assert domov(["kanal-registracia"]) == 1
    out = capsys.readouterr()
    assert out.out == "" and "sprav 11-kanal" in out.err
    k11.KROK.sprav(k)
    assert domov(["kanal-registracia"]) == 0
    out = capsys.readouterr()
    assert set(json.loads(out.out)) == {"auth_jwk", "sign_jwk", "created_at", "odtlacky"}
    assert TAJNE not in out.out + out.err


def test_kanal_kod_a_citacie_prikazy(k, domov, capsys):
    s = k.stroje["mozog"]
    assert domov(["kanal", "stav"]) == 1                          # program ešte na stroji nie je
    k11.KROK.sprav(k)
    assert domov(["kanal-kod", KOD, "--json"]) == 0 and s.bezi
    capsys.readouterr()
    for args in (["stav"], ["navrhy"], ["ukaz", ID]):
        assert domov(["kanal", *args]) == 0
        assert capsys.readouterr().out == f"výpis {args[0]}\n"
        assert s.volania[-1] == [k11.PROGRAM, *args]
    for zle in (["ukaz"], ["schval"], ["stav", ID], ["ukaz", "x; rm"]):
        assert domov(["kanal", *zle]) == 2, zle
    assert s.terminaly == []


def test_schvalit_smie_len_clovek_v_terminali(k, domov, capsys, monkeypatch):
    s = k.stroje["mozog"]
    k11.KROK.sprav(k)
    monkeypatch.setattr(sys, "stdin", type("Rura", (), {"isatty": staticmethod(lambda: False)}))
    assert domov(["kanal", "schval", ID]) == 3 and s.terminaly == []
    assert "vo svojom termináli" in capsys.readouterr().err
    monkeypatch.setattr(sys, "stdin", type("Terminal", (), {"isatty": staticmethod(lambda: True)}))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    assert domov(["kanal", "schval", ID]) == 0
    assert s.terminaly == [[k11.PROGRAM, "schval", ID]]


def test_vysledok_aktualizacie_neodide_ani_so_starou_predvolbou(k, domov, capsys, monkeypatch):
    s = k.stroje["mozog"]
    monkeypatch.setattr(sys, "stdin", type("Terminal", (), {"isatty": staticmethod(lambda: True)}))
    k11.KROK.sprav(k)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    assert domov(["kanal", "samo", "zapnut"]) == 1 and k11.NASTAVENIE not in s.subory        # bez kódu nie je komu
    pripoj(k)
    nastavenie = json.loads(s.subory[k11.NASTAVENIE])
    s.subory[k11.NASTAVENIE] = json.dumps({**nastavenie, "auto_schvalenie": ["stav.technicky"]}).encode()
    assert domov(["kanal", "samo", "zapnut"]) == domov(["kanal", "samo", "zapnut"]) == 1
    assert json.loads(s.subory[k11.NASTAVENIE])["auto_schvalenie"] == ["stav.technicky"]
    assert domov(["kanal", "samo"]) == domov(["kanal", "samo", ID]) == domov(["kanal", "stav", "zapnut"]) == 2
    monkeypatch.setattr(sys, "stdin", type("Rura", (), {"isatty": staticmethod(lambda: False)}))
    assert domov(["kanal", "samo", "zapnut"]) == 3 and "kanal samo zapnut" in capsys.readouterr().err
    assert domov(["kanal", "samo", "vypnut"]) == 0                                             # vypnúť sa dá vždy
    assert json.loads(s.subory[k11.NASTAVENIE])["auto_schvalenie"] == ["stav.technicky"]


def upraveny_stroj(monkeypatch, s, plati, vystup):
    """Stroj, ktorý na vybraný príkaz odpovie inak; ostatné ako predtým."""
    povodne = s.spusti

    def spusti(prikaz, **volby):
        if not plati(prikaz):
            return povodne(prikaz, **volby)
        s.volania.append(list(prikaz))
        return vystup
    monkeypatch.setattr(s, "spusti", spusti)


def test_bez_stroja_mozog(k, domov):
    k.stroje["mozog"] = None
    assert stav(k) == [(False, "Stroj mozog nie je zapojený.")]
    assert k11.KROK.registracia(k) is None and k11.KROK.zadaj_kod(k, KOD) == 1
    assert domov(["kanal", "stav"]) == 1
    assert "01-stroje" in k.hlasenia[0]


def test_sluzba_cakajuca_na_restart_sa_tiez_zastavi(k, monkeypatch):
    s = k.stroje["mozog"]
    s.modul(False)
    s.subory[k11.JEDNOTKA_NA_STROJI] = b""
    upraveny_stroj(monkeypatch, s, lambda p: p[:2] == ["systemctl", "is-active"], Vystup(3, "activating\n", ""))
    k11.KROK.sprav(k)
    assert ["systemctl", "stop", k11.JEDNOTKA] in s.volania


def test_stroj_bez_casu_nezapise_registraciu(k, monkeypatch):
    s = k.stroje["mozog"]
    upraveny_stroj(monkeypatch, s, lambda p: p[0] == "date", Vystup(0, "", ""))
    with pytest.raises(ChybaPrikazu, match="nepovedal čas"):
        k11.KROK.sprav(k)
    assert k11.REGISTRACIA not in s.subory


def test_chyba_databazy_nie_je_pripojenie(k, monkeypatch):
    s = k.stroje["mozog"]
    pripoj(k)
    upraveny_stroj(monkeypatch, s, lambda p: p[-1] == k11.OTAZKA_SPOJENIA, Vystup(1, s.spojenie, "chyba"))
    assert [ok for ok, _ in stav(k)] == [False]
    assert k11.posledne_spojenie("nezmysel\n2027-01-10 08:00:00\n2027-01-10 07:00:00\n") == TERAZ - 900
    assert k11.posledne_spojenie("") is None


def test_chyba_programu_ide_cloveku_aj_v_json(k, domov, capsys, monkeypatch):
    s = k.stroje["mozog"]
    k11.KROK.sprav(k)
    upraveny_stroj(monkeypatch, s, lambda p: p[:2] == [k11.PROGRAM, "stav"], Vystup(1, "", "Nie je pripojený.\n"))
    capsys.readouterr()
    assert domov(["kanal", "stav"]) == 1
    assert "Nie je pripojený." in capsys.readouterr().err
    assert domov(["kanal", "stav", "--json"]) == 1
    assert json.loads(capsys.readouterr().out) == {
        "id": "11-kanal", "kanal": 1, "vystup": "", "hlasenia": ["Nie je pripojený."]}


def test_jednotka_nepocuva_a_ma_strop():
    text = k11.JEDNOTKA_V_REPO.read_text(encoding="utf-8").splitlines()
    for riadok in ("NoNewPrivileges=yes", "ProtectSystem=strict", "MemoryMax=128M", "SocketBindDeny=any",
                   "CapabilityBoundingSet=", "Restart=always", "RestartSec=60",
                   "ExecStart=/usr/bin/python3 -I /opt/kardea/bin/kardea_kanal.py sluzba"):
        assert riadok in text, riadok


@pytest.mark.parametrize("volby", [{}, {"kanal": None}, {"kanal": False}, {"kanal": 1}])
def test_samotny_modul_nestaci(k, volby):
    s = k.stroje["mozog"]
    pripoj(k)
    s.subory[f"{k11.PROFIL}/domacnost.json"] = json.dumps({"moduly": {"kanal": True}, "suhlasy": volby}).encode()
    k11.KROK.sprav(k)
    assert not s.bezi and not s.zapnuta and k11.KROK.registracia(k) is None


def test_rada_cloveku_vedie_na_suhlas():
    assert "(bin/domov suhlas kanal ano alebo nie)" in k11.KROK.clovek and "modul" not in k11.KROK.clovek


# --- zastavenie bez súhlasu ------------------------------------------------------------------


@pytest.mark.parametrize("otazka", ["is-active", "is-enabled"])
def test_prazdna_odpoved_na_stav_sluzby_je_chyba_okrem_skusky_nasucho(k, monkeypatch, otazka):
    s = k.stroje["mozog"]
    s.modul(False)
    s.subory[k11.JEDNOTKA_NA_STROJI] = b""
    s.bezi = s.zapnuta = True
    upraveny_stroj(monkeypatch, s, lambda p: p[:2] == ["systemctl", otazka], Vystup(0, "", ""))
    skuska = K.nasucho(k)
    k11.KROK.sprav(skuska)
    assert s.bezi and s.zapnuta and s.zmeny() == []
    with pytest.raises(ChybaPrikazu, match="nepovedal"):
        k11.KROK.sprav(k)


def test_bez_suboru_sluzby_nie_je_co_zastavit(k, monkeypatch):
    s = k.stroje["mozog"]
    s.modul(False)
    upraveny_stroj(monkeypatch, s, lambda p: p[0] == "systemctl", Vystup(0, "", ""))
    k11.KROK.sprav(k)
    k11.KROK.sprav(K.nasucho(k))
    assert k.hlasenia == [k11.VYPNUTY] * 2 and not any(v[0] == "systemctl" for v in s.volania)


@pytest.mark.parametrize("prikaz", ["stop", "disable"])
def test_zlyhane_zastavenie_je_chyba(k, monkeypatch, prikaz):
    s = k.stroje["mozog"]
    s.modul(False)
    s.subory[k11.JEDNOTKA_NA_STROJI] = b""
    s.bezi = s.zapnuta = True
    upraveny_stroj(monkeypatch, s, lambda p: p[:2] == ["systemctl", prikaz], Vystup(1, "", "Failed\n"))
    with pytest.raises(ChybaPrikazu, match="nepodarilo zastaviť"):
        k11.KROK.sprav(k)


def _krok(id_, hotovy):
    krok = K.Krok()
    krok.id, krok.nazov, krok.sprav = id_, f"Krok {id_}", lambda _: None
    krok.over = lambda _: [K.Zistenie(hotovy, "Stav.", "" if hotovy else "Opravte to.")]
    return krok


def bez_suhlasu(s, suhlasy=None):
    s.subory[f"{k11.PROFIL}/domacnost.json"] = json.dumps({"moduly": {"kanal": True}, "suhlasy": suhlasy or {}}).encode()


@pytest.fixture
def dom(k, monkeypatch):
    """Dom, v ktorom beží služba kanála zo staršej verzie, trezor je hotový a profil nie."""
    kroky = {"03-trezor": _krok("03-trezor", True), "06-domacnost": _krok("06-domacnost", False), K.KANAL: k11.KROK}
    monkeypatch.setattr(K, "nacitaj_kroky", lambda *a: kroky)
    monkeypatch.setattr(K, "zapis_stav", lambda *a: None)
    s = k.stroje["mozog"]
    s.subory[k11.JEDNOTKA_NA_STROJI] = b""
    s.bezi = s.zapnuta = True
    return k


@pytest.mark.parametrize("suhlasy", [{}, {"kanal": None}, {"kanal": False}])
def test_kanal_bez_suhlasu_sa_zastavi_aj_s_nehotovym_profilom(dom, suhlasy):
    s = dom.stroje["mozog"]
    bez_suhlasu(s, suhlasy)
    assert k11.KROK.potrebuje(dom) == () and K.stav(dom)[K.KANAL] == "nehotovy"      # služba ešte beží
    K.sprav(K.KANAL, dom)
    assert not s.bezi and not s.zapnuta and K.stav(dom)[K.KANAL] == "hotovy"


def test_so_suhlasom_alebo_bez_profilu_kanal_stoji_na_zavislostiach(dom):
    s = dom.stroje["mozog"]
    for profil in (s.subory[f"{k11.PROFIL}/domacnost.json"], b"{"):
        s.subory[f"{k11.PROFIL}/domacnost.json"] = profil
        assert k11.KROK.potrebuje(dom) == k11.KROK.zavisi
        with pytest.raises(K.NesplneneZavislosti):
            K.sprav(K.KANAL, dom)
    assert s.bezi and s.zapnuta
    dom.stroje["mozog"] = None
    assert k11.KROK.potrebuje(dom) == k11.KROK.zavisi


def plan(k, hotove):
    return {p["id"]: p["musi"] for p in K.plan(k, hotove=hotove, pokazene=(), zname=list(K.nacitaj_kroky()))}


def test_plan_zastavi_kanal_bez_suhlasu_aj_ked_nikdy_nebol_hotovy(dom):
    s = dom.stroje["mozog"]
    bez_suhlasu(s)
    assert plan(dom, ["03-trezor"]) == {"03-trezor": True, K.KANAL: True}       # profil nehotový, nevyžaduje sa
    kanal = K.plan(dom, hotove=["03-trezor"], zname=list(K.nacitaj_kroky()))[-1]
    assert kanal["chyba"] is None and {"stroj": "mozog", "prikaz": ["systemctl", "stop", k11.JEDNOTKA]} in kanal["zmeny"]
    assert s.bezi and s.zapnuta                                                  # plán nič nezmenil


def test_plan_kanal_so_suhlasom_alebo_s_necitatelnym_profilom_len_skusi(dom):
    assert plan(dom, ["03-trezor"]) == {"03-trezor": True, K.KANAL: False}
    dom.stroje["mozog"].subory[f"{k11.PROFIL}/domacnost.json"] = b"{"
    assert plan(dom, ["03-trezor"]) == {"03-trezor": True, K.KANAL: False}


def test_plan_hotoveho_kanala(dom):
    hotove = ["03-trezor", "06-domacnost", K.KANAL]
    assert plan(dom, hotove) == dict.fromkeys(hotove, True)
    bez_suhlasu(dom.stroje["mozog"])
    assert plan(dom, ["03-trezor", K.KANAL]) == {"03-trezor": True, K.KANAL: True}


def test_kanal_odvolanie_necaka_na_zavislosti(k, monkeypatch):
    from rd import suhlasy
    from rd.kroky import k06_domacnost as profil
    s = k.stroje["mozog"]
    pripoj(k)
    ulozene = {"moduly": {"kanal": True}, "suhlasy": {}}
    monkeypatch.setattr(profil, "nacitaj_profil", lambda stroj: ulozene)
    monkeypatch.setattr(profil, "zapis_profil", lambda k, stroj, p: 0)
    kroky = {"11-kanal": k11.KROK}
    for ano in (True, False):
        assert suhlasy.odpovedz(k, "kanal", ano, kroky) == "11-kanal"
        assert ulozene["suhlasy"]["kanal"] is ano and ulozene["moduly"]["kanal"] is ano
    assert not s.bezi and not s.zapnuta
