# -*- coding: utf-8 -*-
"""Testy pre jadro/kardea/bin/kardea_trezor_domov.py.

Bez siete, bez práv správcu, bez závislosti od dátumu. Databázu nahrádza malá falošná
trieda v pamäti s rovnakými metódami; kontrolu vlastníka a práv nahradí fixture.
Hodnoty v testoch sú vymyslené a zložené za behu.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "jadro" / "kardea" / "bin"))
import kardea_trezor_domov as t

KRYPTO = pytest.mark.skipif(importlib.util.find_spec("cryptography") is None,
                             reason="cryptography nie je nainštalovaná, šifrovacie testy sa preskakujú")

CAS = "2026-01-01 00:00:00"  # pevný čas vo falošnej DB, testy nezávisia od dátumu


class FalosnaDB:
    def __init__(self):
        self.hlavna = {}    # meno(bytes) -> {"bal": bytes, "aktivny": 0/1, "ulozene": str}
        self.historia = []  # (meno, bal, ulozene)
        self.audit = []     # (meno, akcia, cas)
        self.tabulky = set()


class FalosnyCursor:
    """Kurzor s rovnakými metódami ako pymysql; rozumie len SQL, ktoré modul používa."""

    def __init__(self, db):
        self.db = db
        self.rowcount = 0
        self._jeden = None
        self._vsetky = []

    def execute(self, sql, params=None):
        s = " ".join(sql.split())
        d = self.db
        self._jeden, self._vsetky, self.rowcount = None, [], 0
        if s.startswith("CREATE TABLE"):
            d.tabulky.add(re.search(r"IF NOT EXISTS (\w+)", s).group(1))
        elif s.startswith("INSERT INTO trezor_domov_audit"):
            d.audit.append((params[0], params[1], CAS))
            self.rowcount = 1
        elif s.startswith("INSERT INTO trezor_domov_historia"):
            d.historia.append((params[0], params[1], CAS))
            self.rowcount = 1
        elif s.startswith("INSERT INTO trezor_domov "):
            meno, bal = params[0], params[1]
            if meno in d.hlavna:
                d.hlavna[meno]["bal"] = bal
                d.hlavna[meno]["aktivny"] = 1
            else:
                d.hlavna[meno] = {"bal": bal, "aktivny": 1, "ulozene": CAS}
            self.rowcount = 1
        elif s.startswith("SELECT bal, aktivny FROM trezor_domov"):
            r = d.hlavna.get(params[0])
            self._jeden = (r["bal"], r["aktivny"]) if r else None
        elif s.startswith("SELECT bal FROM trezor_domov_historia"):
            self._vsetky = [(bal,) for m, bal, _ in reversed(d.historia) if m == params[0]][:64]
        elif s.startswith("UPDATE trezor_domov SET aktivny=1"):
            d.hlavna[params[0]]["aktivny"] = 1
        elif s.startswith("SELECT bal FROM trezor_domov"):
            r = d.hlavna.get(params[0])
            self._jeden = (r["bal"],) if r and (r["aktivny"] or "aktivny=1" not in s) else None
        elif s.startswith("SELECT 1 FROM trezor_domov"):
            r = d.hlavna.get(params[0])
            self._jeden = (1,) if r and r["aktivny"] else None
        elif s.startswith("SELECT meno, bal FROM trezor_domov"):
            self._vsetky = [(m, r["bal"]) for m, r in sorted(d.hlavna.items()) if r["aktivny"]]
        elif s.startswith("SELECT meno, ulozene, aktivny FROM trezor_domov"):
            self._vsetky = [(m, r["ulozene"], r["aktivny"]) for m, r in sorted(d.hlavna.items())]
        elif s.startswith("UPDATE trezor_domov SET aktivny=0"):
            r = d.hlavna.get(params[0])
            if r and r["aktivny"]:
                r["aktivny"] = 0
                self.rowcount = 1
        else:
            raise AssertionError("neočakávané SQL: " + s)

    def fetchone(self):
        return self._jeden

    def fetchall(self):
        return self._vsetky

    def close(self):
        pass


@pytest.fixture
def prostredie(tmp_path, monkeypatch):
    """Trezor v dočasných priečinkoch: falošná DB, vypnutá kontrola root a práv."""
    kluc_cesta = tmp_path / "trezor" / "kluc"
    potvrdenie = tmp_path / "varlib" / "trezor_potvrdeny.json"
    monkeypatch.setattr(t, "CESTA_KLUCA", kluc_cesta)
    monkeypatch.setattr(t, "CESTA_POTVRDENIA", potvrdenie)
    monkeypatch.setattr(t, "kontrola_root", lambda: None)
    monkeypatch.setattr(t, "over_adresar", lambda a: None)
    monkeypatch.setattr(t, "over_kluc", lambda c: None)

    def nastav(a):
        a.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(a, 0o700)

    monkeypatch.setattr(t, "nastav_adresar", nastav)
    fake = FalosnaDB()

    @contextlib.contextmanager
    def fake_db():
        yield FalosnyCursor(fake)

    monkeypatch.setattr(t, "db", fake_db)
    monkeypatch.setattr(t, "je_terminal", lambda: False)
    return SimpleNamespace(tmp=tmp_path, kluc=kluc_cesta, potvrdenie=potvrdenie, fake=fake)


def _mapa(tmp_path):
    """Vymyslená mapa a šablóna v dočasnom priečinku."""
    sablony = tmp_path / "sablony"
    sablony.mkdir(exist_ok=True)
    (sablony / "env.tpl").write_text("K=@vault:ENV_KLUC\n", encoding="utf-8")
    mapa = {"subory": {
        "a_env": {"sablona": "env.tpl"},
        "b_txt": {"kluc": "PRIAMY_KLUC", "novy_riadok": False},
        "c_volitelny": {"volitelny": True, "kluc": "NEPOVINNY_KLUC"},
    }}
    cesta = tmp_path / "trezor_mapa.json"
    cesta.write_text(json.dumps(mapa), encoding="utf-8")
    return cesta, sablony


def test_zaloz_vytvori_kluc_a_tabulky_a_je_opakovatelny(prostredie, capsys):
    assert t.main(["zaloz"]) == 0
    kluc = prostredie.kluc.read_bytes()
    assert len(kluc) == 32
    assert stat.S_IMODE(prostredie.kluc.stat().st_mode) == 0o400
    assert prostredie.fake.tabulky == {"trezor_domov", "trezor_domov_historia", "trezor_domov_audit"}
    assert t.main(["zaloz"]) == 0
    assert prostredie.kluc.read_bytes() == kluc
    assert kluc.hex() not in capsys.readouterr().out  # kľúč sa nevypíše


@KRYPTO
def test_sifrovanie_bez_kluca_necita_a_mena_zneplati(prostredie):
    t.main(["zaloz"])
    aes = t.sifra(prostredie.kluc.read_bytes())
    hodnota = "vymyslene-tajomstvo-123".encode()
    bal = t.zabal(aes, "wifi/heslo", hodnota)
    assert hodnota not in bal
    assert t.rozbal(aes, "wifi/heslo", bal) == hodnota
    with pytest.raises(t.ChybaTrezora):
        t.rozbal(aes, "ine/meno", bal)                    # zmena mena zneplatní hodnotu
    with pytest.raises(t.ChybaTrezora):
        t.rozbal(t.sifra(b"x" * 32), "wifi/heslo", bal)    # bez správneho kľúča nejde rozbaliť


def test_obnovovaci_kod_roundtrip_a_preklep_sa_odhali():
    kluc = bytes(range(32))
    kod = t.obnovovaci_kod(kluc)
    skupiny = kod.split(" ")
    assert all(len(s) == 4 for s in skupiny) and len(skupiny) == 14
    assert t.dekoduj_obnovovaci_kod(kod) == kluc
    assert t.dekoduj_obnovovaci_kod(kod.lower().replace(" ", "")) == kluc  # malé písmená povolené
    zly_sum = kod[:-1] + ("0" if kod[-1] != "0" else "1")    # preklep v kontrolnom znaku
    with pytest.raises(ValueError):
        t.dekoduj_obnovovaci_kod(zly_sum)
    with pytest.raises(ValueError):
        t.dekoduj_obnovovaci_kod(kod[:-4])                   # zlá dĺžka
    with pytest.raises(ValueError):
        t.dekoduj_obnovovaci_kod("U" + kod[1:])              # znak mimo abecedy


@KRYPTO
def test_obnov_obnovi_ten_isty_kluc_a_rozny_odmietne(prostredie, tmp_path, monkeypatch):
    assert t.main(["zaloz"]) == 0
    kluc = prostredie.kluc.read_bytes()
    kod = t.obnovovaci_kod(kluc)
    nova = tmp_path / "iny" / "kluc"                        # „nový stroj“
    monkeypatch.setattr(t, "CESTA_KLUCA", nova)
    monkeypatch.setattr(t, "_getpass", lambda prompt="": kod)
    assert t.main(["obnov"]) == 0
    assert nova.read_bytes() == kluc
    assert prostredie.fake.tabulky                           # tabuľky vytvorené aj pri obnove
    cudzi = tmp_path / "cudzi" / "kluc"
    cudzi.parent.mkdir()
    cudzi.write_bytes(b"z" * 32)
    monkeypatch.setattr(t, "CESTA_KLUCA", cudzi)
    assert t.main(["obnov"]) == 1                            # existujúci kľúč sa líši → odmietne
    assert cudzi.read_bytes() == b"z" * 32


@KRYPTO
def test_obnovovaci_kluc_mimo_terminal_nevypise(prostredie, capsys):
    t.main(["zaloz"])
    kod = t.obnovovaci_kod(prostredie.kluc.read_bytes())
    assert t.main(["obnovovaci-kluc"]) == 3
    out = capsys.readouterr()
    assert kod.replace(" ", "") not in out.out + out.err
    assert kod.split(" ")[0] not in out.out


@KRYPTO
def test_obnovovaci_kluc_na_terminali_s_potvrdenim(prostredie, monkeypatch, capsys):
    t.main(["zaloz"])
    kod = t.obnovovaci_kod(prostredie.kluc.read_bytes())
    monkeypatch.setattr(t, "je_terminal", lambda: True)
    monkeypatch.setattr(t, "_input", lambda prompt="": kod.split(" ")[-1])
    assert t.main(["obnovovaci-kluc"]) == 0
    assert kod in capsys.readouterr().out                    # na termináli sa kód vypíše
    assert "potvrdeny" in json.loads(prostredie.potvrdenie.read_text())
    # zlá posledná skupina → kód 1 a žiadny zápis
    druha = prostredie.tmp / "varlib2" / "trezor_potvrdeny.json"
    monkeypatch.setattr(t, "CESTA_POTVRDENIA", druha)
    monkeypatch.setattr(t, "_input", lambda prompt="": "XXXX")
    assert t.main(["obnovovaci-kluc"]) == 1
    assert not druha.exists()


@KRYPTO
def test_vloz_zo_stdin_historia_audit_a_prazdna(prostredie, capsys):
    t.main(["zaloz"])
    hodnota = "tajne-heslo-abc"
    assert t.prikaz_vloz("wifi/heslo", stdin=io.BytesIO(hodnota.encode() + b"\n")) == 0
    aes = t.sifra(prostredie.kluc.read_bytes())
    bal = prostredie.fake.hlavna[b"wifi/heslo"]["bal"]
    assert hodnota.encode() not in bal                       # zašifrované, hodnotu neobsahuje
    assert t.rozbal(aes, "wifi/heslo", bal) == hodnota.encode()  # koncové \n odrezané
    assert t.prikaz_vloz("wifi/heslo", stdin=io.BytesIO(b"nove-heslo-456\n")) == 0
    assert len(prostredie.fake.historia) == 1                # stará verzia v histórii
    assert t.rozbal(aes, "wifi/heslo", prostredie.fake.historia[0][1]) == hodnota.encode()
    assert t.rozbal(aes, "wifi/heslo", prostredie.fake.hlavna[b"wifi/heslo"]["bal"]) == b"nove-heslo-456"
    assert (b"wifi/heslo", "vloz", CAS) in prostredie.fake.audit  # audit: meno, akcia, čas
    assert t.prikaz_vloz("prazdne", stdin=io.BytesIO(b"\n")) == 1  # prázdna odmietnutá
    assert b"prazdne" not in prostredie.fake.hlavna


@KRYPTO
def test_vloz_na_terminali_dvakrat_getpass(prostredie, monkeypatch):
    t.main(["zaloz"])
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    odpovede = iter(["heslo-jeden", "heslo-jeden"])
    monkeypatch.setattr(t, "_getpass", lambda prompt="": next(odpovede))
    assert t.prikaz_vloz("token") == 0
    odpovede = iter(["heslo-jeden", "iny- preklep"])
    monkeypatch.setattr(t, "_getpass", lambda prompt="": next(odpovede))
    assert t.prikaz_vloz("token2") == 1
    assert b"token2" not in prostredie.fake.hlavna


@KRYPTO
def test_generuj_raz_a_potom_uz_nemeni(prostredie, capsys):
    t.main(["zaloz"])
    assert t.main(["generuj", "api/kluc", "--dlzka", "16"]) == 0
    bal1 = prostredie.fake.hlavna[b"api/kluc"]["bal"]
    assert t.main(["generuj", "api/kluc"]) == 0
    assert prostredie.fake.hlavna[b"api/kluc"]["bal"] == bal1   # druhé generuj nič nezmení
    hodnota = t.rozbal(t.sifra(prostredie.kluc.read_bytes()), "api/kluc", bal1)
    assert hodnota
    out = capsys.readouterr()
    assert hodnota.decode() not in out.out + out.err


@KRYPTO
@pytest.mark.parametrize("povodny", [False, True])
def test_spojenie_skupiny_prezije_vymenu_siete(prostredie, povodny):
    t.main(["zaloz"])
    siet, skupina = "KARDEA_SIET_SIETOVY", "KARDEA_SKUPINA_SPOJENIE"

    def daj(meno):
        return t.rozbal(t.sifra(prostredie.kluc.read_bytes()), meno, prostredie.fake.hlavna[meno.encode()]["bal"])

    if povodny:
        t.main(["generuj", siet])
    assert t.main(["spojenie-skupiny"]) == 0
    prve = daj(skupina)
    if povodny:
        assert prve == daj(siet)
        t.main(["odober", siet])
    t.main(["generuj", siet])
    assert t.main(["spojenie-skupiny"]) == 0
    assert prve == daj(skupina) and prve != daj(siet)


@KRYPTO
def test_zoznam_a_odober(prostredie, capsys):
    t.main(["zaloz"])
    hodnota = "tajomstvo-zoznamu"
    t.prikaz_vloz("a/meno", stdin=io.BytesIO(hodnota.encode()))
    t.prikaz_vloz("b/meno", stdin=io.BytesIO(b"ine-tajomstvo"))
    assert t.main(["zoznam"]) == 0
    out = capsys.readouterr().out
    assert "a/meno" in out and "b/meno" in out and "aktívny" in out and CAS in out
    assert hodnota not in out
    assert t.main(["odober", "a/meno"]) == 0
    assert prostredie.fake.hlavna[b"a/meno"]["aktivny"] == 0  # nezmazané, len neaktívne
    assert t.main(["odober", "a/meno"]) == 1
    t.main(["zoznam"])
    out = capsys.readouterr().out
    assert "neaktívny" in out and hodnota not in out


@KRYPTO
def test_pokrytie_povinne_chybaju_kod_1(prostredie, tmp_path, capsys):
    t.main(["zaloz"])
    t.prikaz_vloz("ENV_KLUC", stdin=io.BytesIO(b"env-hodnota"))
    t.prikaz_vloz("PRIAMY_KLUC", stdin=io.BytesIO(b"priama-hodnota"))
    mapa, sablony = _mapa(tmp_path)
    assert t.main(["pokrytie", "--mapa", str(mapa), "--sablony", str(sablony)]) == 0
    capsys.readouterr()
    assert t.main(["pokrytie", "--mapa", str(mapa), "--sablony", str(sablony), "--json"]) == 0
    j = json.loads(capsys.readouterr().out)
    assert j["ok"] is True and j["povinne_chybaju"] == []
    t.main(["odober", "PRIAMY_KLUC"])
    assert t.main(["pokrytie", "--mapa", str(mapa), "--sablony", str(sablony)]) == 1
    out = capsys.readouterr()
    assert "b_txt" in out.out and "CHÝBA" in out.out
    assert "priama-hodnota" not in out.out + out.err


@KRYPTO
def test_napln_vytvori_subory_prava_0600_a_odkazy(prostredie, tmp_path, capsys):
    t.main(["zaloz"])
    t.prikaz_vloz("ENV_KLUC", stdin=io.BytesIO(b"env-tajomstvo"))
    t.prikaz_vloz("PRIAMY_KLUC", stdin=io.BytesIO(b"priame-tajomstvo"))
    mapa, sablony = _mapa(tmp_path)
    ciel, etc = tmp_path / "run" / "trezor", tmp_path / "etc"
    etc.mkdir()
    (etc / "b_txt").write_bytes(b"stary-obsah")               # existujúci obyčajný súbor
    rc = t.prikaz_napln(mapa, sablony, ciel, etc)
    assert rc == 1                                            # povinný súbor ostal starý, to nie je úspech
    assert (ciel / "a_env").read_text(encoding="utf-8") == "K=env-tajomstvo\n"   # šablóna
    assert (ciel / "b_txt").read_bytes() == b"priame-tajomstvo"                   # novy_riadok: false
    assert not (ciel / "c_volitelny").exists()                # voliteľná chýba → preskočená
    assert stat.S_IMODE((ciel / "b_txt").stat().st_mode) == 0o600
    assert (etc / "a_env").is_symlink() and os.readlink(etc / "a_env") == str(ciel / "a_env")
    assert (etc / "b_txt").read_bytes() == b"stary-obsah"    # obyčajný súbor neprepísaný
    out = capsys.readouterr()
    assert "b_txt" in out.err                                 # ...ale ohlásený
    assert "env-tajomstvo" not in out.out + out.err
    assert "priame-tajomstvo" not in out.out + out.err


@KRYPTO
def test_napln_pri_chybajucej_povinnej_nic_nezmeni(prostredie, tmp_path, capsys):
    t.main(["zaloz"])
    t.prikaz_vloz("ENV_KLUC", stdin=io.BytesIO(b"env-hodnota"))  # PRIAMY_KLUC chýba
    mapa, sablony = _mapa(tmp_path)
    ciel, etc = tmp_path / "run" / "trezor", tmp_path / "etc"
    etc.mkdir()
    (etc / "b_txt").write_bytes(b"stary-obsah")
    rc = t.prikaz_napln(mapa, sablony, ciel, etc)
    assert rc == 1
    assert not ciel.exists() or not any(ciel.iterdir())       # ani jeden súbor nezmenený
    assert (etc / "b_txt").read_bytes() == b"stary-obsah"
    assert not (etc / "a_env").exists()
    err = capsys.readouterr().err
    assert "b_txt" in err and "env-hodnota" not in err


@KRYPTO
def test_ziadny_vystup_neobsahuje_hodnotu(prostredie, tmp_path, capsys):
    t.main(["zaloz"])
    hodnota = "unikatne-tajomstvo-987654321"
    t.prikaz_vloz("x/kluc", stdin=io.BytesIO(hodnota.encode()))
    t.main(["zoznam"])
    t.main(["generuj", "y/kluc"])
    mapa, sablony = _mapa(tmp_path)
    t.main(["pokrytie", "--mapa", str(mapa), "--sablony", str(sablony)])
    t.prikaz_napln(mapa, sablony, tmp_path / "run", tmp_path / "etc2")
    out = capsys.readouterr()
    assert hodnota not in out.out + out.err


@pytest.mark.skipif(os.geteuid() == 0, reason="test beží ako root, kontrola root by neodmietla")
def test_spusti_len_root(capsys):
    assert t.main(["zoznam"]) == 1
    assert "root" in capsys.readouterr().err


@KRYPTO
def test_novy_kluc_sa_nezalozi_nad_cudzou_databazou(prostredie, monkeypatch, capsys):
    """Po obnove databázy bez kľúča musí ostať voľná cesta pre obnovovací kód."""
    assert t.main(["zaloz"]) == 0
    assert t.prikaz_vloz("POLOZKA", stdin=io.BytesIO(b"vymyslena hodnota\n")) == 0
    kod = t.obnovovaci_kod(prostredie.kluc.read_bytes())
    prostredie.kluc.unlink()
    assert t.main(["zaloz"]) == 1 and not prostredie.kluc.exists()
    assert "obnov" in capsys.readouterr().err
    monkeypatch.setattr(t, "_getpass", lambda p="": t.obnovovaci_kod(b"\x07" * 32))
    assert t.main(["obnov"]) == 1 and not prostredie.kluc.exists()    # platný kód inej domácnosti
    monkeypatch.setattr(t, "_getpass", lambda p="": kod)
    assert t.main(["obnov"]) == 0
    assert [q.name for q in prostredie.kluc.parent.iterdir()] == ["kluc"]
    with t.db() as c:
        assert t.nacitaj_aktivne(c, t.sifra(t.nacitaj_kluc())) == {"POLOZKA": "vymyslena hodnota"}


@KRYPTO
def test_odobrata_polozka_zmizne_a_cudzi_odkaz_ostane(prostredie, tmp_path, capsys):
    mapa, sablony = _mapa(tmp_path)
    ciel, etc = tmp_path / "run", tmp_path / "etc"
    etc.mkdir()
    (etc / "b_txt").symlink_to(tmp_path / "inam")
    t.main(["zaloz"])
    for meno in ("ENV_KLUC", "PRIAMY_KLUC", "NEPOVINNY_KLUC"):
        assert t.prikaz_vloz(meno, stdin=io.BytesIO(b"hodnota1")) == 0
    argumenty = (mapa, sablony, ciel, etc)
    assert t.prikaz_napln(*argumenty) == 1 and (ciel / "c_volitelny").exists()   # povinný odkaz ostal cudzí
    assert os.readlink(etc / "b_txt") == str(tmp_path / "inam") and "b_txt" in capsys.readouterr().err
    assert t.main(["odober", "NEPOVINNY_KLUC"]) == 0 and t.prikaz_napln(*argumenty) == 1
    assert not (ciel / "c_volitelny").exists() and (ciel / "a_env").exists()


@KRYPTO
def test_mapa_nesmie_ukazovat_mimo_a_odobrata_verzia_ostane_v_historii(prostredie, tmp_path):
    t.main(["zaloz"])
    for meno in ("../x", "/etc/x", "a/b", ".."):
        zla = tmp_path / "zla.json"
        zla.write_text(json.dumps({"subory": {meno: {"kluc": "A"}}}), encoding="utf-8")
        with pytest.raises(t.ChybaTrezora):
            t.prikaz_napln(zla, tmp_path, tmp_path / "run", tmp_path / "etc")
    assert not (tmp_path / "run").exists()
    t.prikaz_vloz("A", stdin=io.BytesIO(b"prva"))
    t.main(["odober", "A"])
    t.prikaz_vloz("A", stdin=io.BytesIO(b"druha"))
    assert len(prostredie.fake.historia) == 1


@KRYPTO
def test_pad_uprostred_ulozenia_kluca_sa_uprace(prostredie):
    t.main(["zaloz"])
    kluc = prostredie.kluc.read_bytes()
    os.link(prostredie.kluc, prostredie.kluc.with_name("kluc.novy-1"))
    assert t.main(["zaloz"]) == 0
    assert prostredie.kluc.stat().st_nlink == 1 and prostredie.kluc.read_bytes() == kluc


@KRYPTO
def test_uvolnene_prava_suboru_sa_opravia(tmp_path):
    cesta = tmp_path / "x"
    cesta.write_bytes(b"hodnota")
    cesta.chmod(0o644)
    assert t.zapis_atomic(cesta, b"hodnota") is True and stat.S_IMODE(cesta.stat().st_mode) == 0o600
    assert t.zapis_atomic(cesta, b"hodnota") is False


def test_sablona_mimo_adresara_sa_neprecita(tmp_path):
    _, sablony = _mapa(tmp_path)
    (tmp_path / "cudzie.txt").write_text("K=@vault:CUDZI", encoding="utf-8")
    (sablony / "odkaz.tpl").symlink_to(tmp_path / "cudzie.txt")
    (sablony / "priecinok.tpl").mkdir()
    assert t.nacitaj_sablonu(str(sablony), "env.tpl") == "K=@vault:ENV_KLUC\n"
    for meno in ("odkaz.tpl", "priecinok.tpl", "../cudzie.txt", "..", "", "chyba.tpl"):
        with pytest.raises(t.ChybaTrezora):
            t.nacitaj_sablonu(str(sablony), meno)
