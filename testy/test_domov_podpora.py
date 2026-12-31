"""Od príkazu domácnosti cez kanál a podporu až po odpoveď v termináli. Bez siete."""
import contextlib
import io
import json
import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

from rd import kontrola, kroky
from rd.kroky import k11_kanal as k11, k13_odovzdanie as k13
from rd.stroj import Vystup
from test_krok_kanal import domov, k, pripoj, vydanie
from test_podpora import A, PARAMS, RA, RADA, kk
from test_podpora_cesta import Cesta, pripoj_sqlite

import kardea_domacnost
import kardea_ha_upozornenie as ha


@pytest.fixture
def svet(tmp_path, monkeypatch, k):
    s = Cesta(tmp_path, monkeypatch, pripoj_sqlite(tmp_path))
    s.mozog = k.stroje["mozog"]
    s.mozog.subory[f"{k11.PROFIL}/domacnost.json"] = json.dumps({
        "moduly": {"hlas": True, "kamery": False, "rano_vecer": True, "kanal": True}, "suhlasy": {"kanal": True}}).encode()
    pripoj(k)
    monkeypatch.setattr(kroky, "STAV_SUBOR", tmp_path / "stav.json")
    monkeypatch.setattr(kontrola, "STAV_SUBOR", tmp_path / "kontrola.json")
    monkeypatch.setattr(k13, "verzia_stromu", lambda: PARAMS["verzia"])
    monkeypatch.setenv(kardea_domacnost.PREMENNA_CESTA, str(RA / "domacnost-vzor"))
    monkeypatch.setattr(kk._Miestne, "cesta_kontroly", RA / "nastroje" / "kontrola_udajov.py")
    monkeypatch.setattr(kk, "_mariadb", lambda: s.domy[A].db)
    monkeypatch.setattr(kk, "_zostav_kanal", lambda **kw: s.domy[A])
    monkeypatch.setattr(s.domy[A].db, "ozij", lambda: None)
    monkeypatch.setattr(kk, "datetime", type("Cas", (datetime,), {"now": staticmethod(lambda tz: s.cas)}))
    yield s
    s.podpora.zavri()
    s.domy[A].db.conn.close()
    assert not s.redimo.porusenia


@pytest.fixture
def prikaz(svet, domov, monkeypatch, capsys):
    mozog = svet.mozog
    povodne = mozog.spusti

    def spusti(prikaz, **volby):
        if prikaz[0] != k11.PROGRAM or prikaz[1] == "kluce":
            return povodne(prikaz, **volby)
        assert prikaz[1] in ("otazka", "podpora", "ukaz")
        out, err = io.StringIO(), io.StringIO()
        with monkeypatch.context() as m, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            m.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(volby.get("vstup", "").encode())))
            kod = kk.main(prikaz[1:])
        return Vystup(kod, out.getvalue(), err.getvalue())

    def terminal(prikaz):
        assert prikaz[:2] == [k11.PROGRAM, "schval"]
        mozog.terminaly.append(prikaz)
        return kk.main(prikaz[1:])

    monkeypatch.setattr(mozog, "spusti", spusti)
    monkeypatch.setattr(mozog, "terminal", terminal)

    def zavolaj(*args, vstup=(), clovek=True):
        odpovede = iter(vstup)
        with monkeypatch.context() as m:
            m.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: clovek))
            m.setattr(sys.stdout, "isatty", lambda: clovek)
            m.setattr("builtins.input", lambda otazka: next(odpovede))
            kod = domov(list(args))
        v = capsys.readouterr()
        return kod, v.out, v.err
    return zavolaj


def test_otazka_odpoved_doplnenie_a_druha_odpoved(svet, prikaz):
    kontrola.STAV_SUBOR.write_text(json.dumps({"problemy": {
        "súkromná veta": {"krok": "08-hlas", "od": svet.cas.timestamp(), "povedane": False}}}))
    kod, out, err = prikaz("podpora", "opytaj", vstup=("1", "2", "Hlas mlčí.", "Reštart.", "áno", "áno"))
    assert kod == 0 and not err and "Schválené" in out, (out, err)
    prva = svet.mozog.terminaly[-1][-1]
    svet.krok(2)
    otazka = svet.redimo.stav["spravy"][prva]["obalka"]
    assert kk.proto.canonical(otazka["body"]).decode() in out and "súkromná" not in out
    assert otazka["body"]["params"] == {**PARAMS, "skusane": ["Reštart."], "krok": "08-hlas", "kod": "krok.08-hlas",
        "zaznam": [{"cas": "2027-01-20T08:15:00Z", "modul": "hlas", "kod": "krok.08-hlas"}]}
    assert "čaká na odpoveď" in prikaz("podpora")[1]
    svet.odpovedz(prva, stav="treba_viac", text="Kedy sa to začalo?")
    svet.krok(2)
    assert "potrebuje doplnenie" in prikaz("podpora")[1]
    assert prikaz("podpora", "dopln", "1", vstup=("hlas", "2", "Po aktualizácii.", "", "nie", "áno"))[0] == 0
    druha = svet.mozog.terminaly[-1][-1]
    svet.krok(2)
    doplnene = svet.redimo.stav["spravy"][druha]["obalka"]
    assert prva != druha and otazka["thread"] == doplnene["thread"]
    assert doplnene["body"]["params"] == {**PARAMS, "kod": None, "skusane": []}
    navrh = {"otazky": [druha], "stav": "vyriesene", "navod": "KANAL.md", "verzia": "2027.2.0", "text": RADA}
    svet.schval(svet.podpora.navrh(json.dumps(navrh).encode())[0])
    svet.krok(2)
    kod, out, err = prikaz("podpora")
    assert kod == 0 and not err and out.count("Rozhovor č.") == 1
    assert out.index("Hlas mlčí.") < out.index("Kedy sa to začalo?") < out.index("Po aktualizácii.") < out.index(RADA)
    assert "docs/KANAL.md" in out and "2027.2.0" in out and "vyriešené" in out


def test_cudzi_text_a_dve_odpovede_na_jednu_otazku(svet, prikaz, monkeypatch):
    id = svet.otazka()
    svet.krok(2)
    ciel = svet.tmp / "nespustit"
    odkaz = "https://example.org/navod"
    prikaz_v_texte = f"touch {ciel.name}"
    text = f"\x1b[2J\u202e{prikaz_v_texte}\x07\r\nRozhovor č. 9\u200b\u2066 {odkaz}\u2028\ufe0f"
    svet.odpovedz(id, stav="prevzal_clovek", text=text)
    svet.krok(2)
    svet.odpovedz(id)
    svet.krok(2)
    monkeypatch.chdir(svet.tmp)
    kod, out, err = prikaz("podpora", clovek=False)
    assert kod == 0 and not err and out.count("cudzí text") == 2
    assert "otázku prevzal človek" in out and out.index(prikaz_v_texte) < out.index(RADA)
    assert odkaz in out and not ciel.exists() and "\nRozhovor č. 9" not in out
    assert all(c == "\n" or c.isprintable() and c != "\ufe0f" for c in out)
    data = json.loads(prikaz("podpora", "--json", clovek=False)[1])
    odpovede = data["rozhovory"][0]["otazky"][0]["odpovede"]
    assert [a["stav"] for a in odpovede] == ["prevzal_clovek", "vyriesene"]
    assert odpovede[1]["cudzi_text"] == RADA and odpovede[0]["cudzi_text"] in out
    assert svet.hlasenia() == [kk.T_ODPOVED] * 2 and svet.mozog.terminaly == []


def subor(svet, **zmeny):
    cesta = svet.tmp / "otazka.json"
    data = {"modul": "hlas", "zavaznost": "otazka", "text": "Ako zapnem hlas?", "skusane": [], **zmeny}
    cesta.write_text(json.dumps(data), encoding="utf-8")
    return str(cesta)


def test_osobny_udaj_nie_je_ani_vo_vypise_ani_v_navrhu(svet, prikaz):
    meno = kardea_domacnost.nacitaj().osoby[0].meno
    kod, out, err = prikaz("podpora", "opytaj", vstup=("1", "3", f"{meno} sa pýta.", ""))
    assert kod == 1 and "meno z profilu" in err and "pole text" in err and meno not in out + err
    cesta = subor(svet, skusane=[f"Skúsila to {meno}."])
    kod, out, err = prikaz("podpora", "opytaj", "--subor", cesta, clovek=False)
    assert kod == 1 and "skusane" in err and meno not in out + err
    assert not svet.domy[A].db.riadky("SELECT id FROM kanal_odchadzajuce")


def test_subor_ani_rura_neschvalia_navrh(svet, prikaz):
    kod, out, err = prikaz("podpora", "opytaj", "--subor", subor(svet, modul="rano_vecer"), "--json")
    assert kod == 0 and not err
    navrh = json.loads(out)
    assert json.loads(navrh["telo"])["params"]["modul"] == "rano-vecer"
    assert prikaz("kanal", "schval", navrh["id"], vstup=("áno",), clovek=False)[0] == 3
    assert prikaz("podpora", "opytaj", clovek=False)[0] == 3
    for zmeny in ({"schval": True}, {"modul": "kamery"}, {"zaznam": []}, {"text": "Skrytý\u202eznak"}):
        assert prikaz("podpora", "opytaj", "--subor", subor(svet, **zmeny), clovek=False)[0] == 1
    svet.krok(2)
    assert not svet.stavy() and not svet.mozog.terminaly
    assert "čaká na vaše schválenie" in prikaz("podpora")[1]


def test_vypnuty_aj_nepripojeny_kanal_zachova_otazku(svet, prikaz, k):
    s = svet.mozog
    s.subory = {f"{k11.PROFIL}/domacnost.json": json.dumps({"moduly": {"hlas": True, "kanal": False}}).encode()}
    s.bezi = s.zapnuta = s.trezor = False
    s.schemy = [1]
    kod, out, err = prikaz("podpora", "opytaj", vstup=("1", "1", "Hlas mlčí.", ""))
    assert kod == 0 and "suhlas kanal ano" in err and "Hlas mlčí." in out and "kanal schval" in out
    assert not s.trezor and not s.bezi and not s.terminaly and 2 in s.schemy
    s.subory[f"{k11.PROFIL}/domacnost.json"] = json.dumps({"moduly": {"hlas": True, "kanal": True}, "suhlasy": {"kanal": True}}).encode()
    k11.KROK.sprav(k)
    kod, out, err = prikaz("podpora", "--json")
    assert kod == 0 and "kanal-registracia" in err
    otazka = json.loads(out)["rozhovory"][0]["otazky"][0]
    assert otazka["stav"] == "navrh" and otazka["otazka"] == "Hlas mlčí."
    pripoj(k)
    assert prikaz("kanal", "schval", otazka["id"], vstup=("áno",))[0] == 0
    svet.krok(2)
    assert svet.stavy() == {otazka["id"]: "caka"}


def test_najnovsi_rozhovor_podla_odpovede_a_cislo_sa_nemeni(svet, prikaz, monkeypatch):
    prva = svet.otazka(text="Prvá otázka.")
    svet.krok(2)
    svet.otazka(text="Druhá otázka.")
    svet.krok(2)
    out = prikaz("podpora")[1]
    assert out.index("Druhá otázka.") < out.index("Prvá otázka.")
    svet.odpovedz(prva)
    svet.krok(2)
    monkeypatch.setattr(kk, "NA_STRANU", 1)
    out = prikaz("podpora")[1]
    assert "Rozhovor č. 1" in out and RADA in out and "--strana 2" in out and "Druhá otázka." not in out
    assert "Druhá otázka." in prikaz("podpora", "--strana", "2")[1]
    assert prikaz("podpora", "dopln", "3", "--subor", subor(svet))[0] == 1


def test_upozornenie_v_ha_pocka_na_navrat_a_neobsahuje_odpoved(svet, monkeypatch):
    prijate = []

    class Spojenie:
        def __init__(self, adresa, tajomstva):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *chyba):
            pass

        async def zavolaj(self, typ, **data):
            prijate.append((typ, data))

    monkeypatch.setattr(ha, "ETC", svet.tmp)
    monkeypatch.setattr(ha, "Ha", Spojenie)
    adresa = kardea_domacnost.nacitaj().adresa("ha")
    svet.domy[A].ohlas = lambda kluc: kk._ohlas_odpoved(adresa, kluc)
    id = svet.otazka()
    svet.krok(2)
    svet.odpovedz(id)
    svet.krok(2)
    assert prijate == [] and svet.odpovede() == [(id, RADA)]
    (svet.tmp / "ha_token").write_text("vzor" + "ovy")
    svet.krok(2)
    (typ, data), = prijate
    assert typ == "call_service" and data["domain"] == "persistent_notification" and data["service"] == "create"
    assert "bin/domov podpora" in data["service_data"]["message"] and RADA not in str(data)


def test_vyvojova_verzia_sa_neposle(svet, prikaz, monkeypatch):
    monkeypatch.setattr(k13, "verzia_stromu", lambda: "2027.1.0-vyvoj")
    kod, out, err = prikaz("podpora", "opytaj", "--subor", subor(svet))
    assert kod == 1 and "číslo vydania" in err and not svet.domy[A].db.riadky("SELECT id FROM kanal_odchadzajuce")


def test_kym_clovek_pise_nocna_zaloha_aj_aktualizacia_mozu_bezat(svet, prikaz, tmp_path, monkeypatch):
    monkeypatch.setattr(kroky, "ZAMOK_KROKU", str(tmp_path / "krok.lock"))

    def odpovede():
        for odpoved in ("1", "3", "Hlasová jednotka mlčí.", "", "nie", "nie"):
            with kroky.jeden_krok():                     # zlyhá, keby príkaz držal zámok pri čakaní na človeka
                pass
            yield odpoved

    out = prikaz("podpora", "opytaj", vstup=odpovede())[1]
    assert "Návrh je uložený" in out
    with kroky.jeden_krok():                             # rozhovory si človek prečíta aj počas iného kroku
        kod, out, err = prikaz("podpora")
    assert kod == 0 and "Hlasová jednotka mlčí." in out, err


def test_navrh_sa_uklada_pod_zamkom_a_nie_pocas_nedokoncenej_aktualizacie(svet, prikaz, tmp_path, monkeypatch):
    from rd import aktualizacia
    monkeypatch.setattr(kroky, "ZAMOK_KROKU", str(tmp_path / "krok.lock"))
    monkeypatch.setattr(aktualizacia, "STAV_SUBOR", str(tmp_path / "aktualizacie.json"))
    zamknute, spusti = [], svet.mozog.spusti

    def strazene(p, **volby):
        if p[1:2] == ["otazka"]:
            with pytest.raises(kroky.KrokBezi), kroky.jeden_krok():
                pass
            zamknute.append(p)
        return spusti(p, **volby)

    monkeypatch.setattr(svet.mozog, "spusti", strazene)
    odpovede = ("1", "3", "Svetlo nezhasne.", "", "nie", "nie")
    assert "Návrh je uložený" in prikaz("podpora", "opytaj", vstup=odpovede)[1]
    assert len(zamknute) == 1
    aktualizacia.zapis_stav(rozrobene={"verzia": "2026.12.6"})
    kod, out, err = prikaz("podpora", "opytaj", "--subor", subor(svet))
    assert kod != 0 and "nedokončil aktualizáciu" in err and "Ako zapnem" not in out + err and len(zamknute) == 1

    def pockaj():
        yield from ("1", "3", "Svetlo nezhasne.", "Reštart.")
        aktualizacia.zapis_stav(rozrobene=None)          # Enter príde, až keď dom aktualizáciu dokončí
        with kroky.jeden_krok():
            yield ""
        yield from ("", "nie", "nie")

    out = prikaz("podpora", "opytaj", vstup=pockaj())[1]
    assert "Návrh je uložený" in out and "Svetlo nezhasne." in out and "Reštart." in out and len(zamknute) == 2


@pytest.mark.parametrize("zapnuta", ["2026.12.6", None])
def test_otazka_z_inej_verzie_neprepise_program_zapnutej(svet, prikaz, domov, tmp_path, monkeypatch, zapnuta):
    from rd import aktualizacia
    monkeypatch.setattr(kroky, "ZAMOK_KROKU", str(tmp_path / "krok.lock"))
    monkeypatch.setattr(aktualizacia, "STAV_SUBOR", str(tmp_path / "aktualizacie.json"))
    koren = (tmp_path / "koren").resolve()
    koren.mkdir()
    if zapnuta:                                          # bez odkazu je zapnutý koreň inštalácie
        (koren / zapnuta).mkdir()
        (koren / "aktualna").symlink_to(zapnuta)
    monkeypatch.setattr(aktualizacia, "KOREN", str(koren))
    monkeypatch.setitem(domov.__globals__, "STROM", str(koren / "2026.12.5"))
    kod, out, err = prikaz("podpora", "opytaj", "--subor", subor(svet))
    assert kod != 0 and "medzitým zmenila" in err and "Ako zapnem" not in out + err


def test_kanal_vypnuty_pocas_pisania_uz_neponukne_odoslanie(svet, prikaz, tmp_path, monkeypatch):
    monkeypatch.setattr(kroky, "ZAMOK_KROKU", str(tmp_path / "krok.lock"))

    def odpovede():
        yield from ("1", "3", "Svetlo nezhasne.")
        cesta = f"{k11.PROFIL}/domacnost.json"
        profil = json.loads(svet.mozog.subory[cesta])
        profil["moduly"]["kanal"] = False
        svet.mozog.subory[cesta] = json.dumps(profil).encode()
        yield ""

    out = prikaz("podpora", "opytaj", vstup=odpovede())[1]
    assert "Návrh je uložený" in out and not svet.mozog.terminaly
