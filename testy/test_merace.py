"""Miestne merače. Model transakcie bez siete, SQL schému aj prístup služby skúša test_krok_aplikacia."""
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from test_siet_sklad import Sqlite

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "jadro" / "kardea" / "bin"))
import kardea_app as app  # noqa: E402
import kardea_kanal as kanal  # noqa: E402
import kardea_merace as m  # noqa: E402

T0, T1, T2 = ("2026-01-02T10:0" + str(i) for i in range(3))
TERAZ = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)


@pytest.fixture
def db():
    conn = Sqlite()
    sql = (REPO / "schema" / "010_merace.sql").read_text(encoding="utf-8")
    for meno, telo in re.findall(r"CREATE TABLE IF NOT EXISTS \x60(\w+)\x60 \((.*?)\n\) ENGINE", sql, re.S):
        telo = telo.replace("`poradie` bigint unsigned NOT NULL AUTO_INCREMENT", "poradie INTEGER PRIMARY KEY")
        telo = telo.replace("PRIMARY KEY (poradie), ", "").split(",\n  INDEX")[0]
        conn.c.execute(f"CREATE TABLE {meno} ({telo})")
    yield kanal.Ulozisko(conn)
    conn.c.close()


def sklad(db, osoba="O", uloha="vlastnik", dom="D", front=None):
    return m.Evidencia(db, dom, osoba, uloha, "Europe/Bratislava", TERAZ, front)


def zapis(e, akcia, **udaje):
    with e.db.transakcia():
        return e.zapis({"verzia": e.verzia(), "akcia": akcia, **udaje})


def stupnica(stav="100", **zmeny):
    return dict({"stav": stav, "miesta": 6, "smer": "odber", "kod": "1", "nasobitel": "1"}, **zmeny)


def pridaj(e, *zoznam):
    assert zapis(e, "pridaj", cislo="M1", druh="Elektrina", zaciatky=list(zoznam) or [stupnica()], cas=T0)
    return e.riadky()[0]["ciselnik"]


def test_opakovanie_presnost_a_konflikt(db):
    e = sklad(db)
    c = pridaj(e)
    assert zapis(e, "odpocet", ciselnik=c, hodnota="110,000000", cas=T1)
    assert not zapis(e, "odpocet", ciselnik=c, hodnota="110", cas=T1)
    with pytest.raises(m.Chyba):
        zapis(e, "odpocet", ciselnik=c, hodnota="111", cas=T1)
    assert [r["hodnota"] for r in e.riadky(True)] == ["100", "110.000000"]
    assert e.riadky()[0]["merane"] == "2026-01-02T09:00:00+00:00"
    assert not sklad(db, dom="iny").riadky()


def test_oprava_je_novy_zaznam_a_povodny_ostava(db):
    e, dospely = sklad(db), sklad(db, "A", "dospely")
    c = pridaj(e)
    assert zapis(dospely, "odpocet", ciselnik=c, hodnota="110", cas=T1)
    assert zapis(e, "odpocet", ciselnik=c, hodnota="120", cas=T2)
    a, b, _ = dospely.prehlad()["riadky"]
    assert not a["opravitelny"] and b["opravitelny"] and "autor" not in b
    with pytest.raises(m.Zakazane):
        zapis(dospely, "oprav", odpocet=a["odpocet"], hodnota="95")
    with pytest.raises(m.Chyba):
        zapis(e, "oprav", odpocet=b["odpocet"], hodnota="121")
    assert zapis(dospely, "oprav", odpocet=b["odpocet"], hodnota="112")
    assert zapis(e, "oprav", odpocet=e.verzia(), hodnota="113")
    with pytest.raises(m.Chyba):
        zapis(e, "oprav", odpocet=b["odpocet"], hodnota="111")
    _, prvy, druhy, treti, _ = e.riadky(True)
    assert prvy["nahradeny"] == treti["opravuje"] == druhy["odpocet"]
    assert prvy["merane"] == druhy["merane"] == treti["merane"]
    assert [r["hodnota"] for r in e.riadky()] == ["100", "113", "120"]


def test_vymena_je_nedelitelna_a_novy_ciselnik_zacina_odznova(db):
    e = sklad(db)
    c = pridaj(e, stupnica(), stupnica("7", kod="2", smer="dodavka", nasobitel="10"))
    pred = e.prehlad()
    konce = {c: "105", e.riadky()[1]["ciselnik"]: "9"}
    data = dict(merac=e.riadky()[0]["merac"], konce=konce, cislo="M2", cas=T2)
    with pytest.raises(m.Chyba):
        zapis(e, "vymen", **data, zaciatky=[stupnica("0.001", miesta=2)])
    assert pred == e.prehlad()
    assert zapis(e, "vymen", **data, zaciatky=[stupnica("0.001")])
    _, a, _, b, novy = e.riadky()
    assert a["koniec"] == b["koniec"] == novy["zaciatok"]
    assert novy["predchodca"] == a["merac"] and novy["ciselnik"] not in konce
    assert b["smer"] == "dodavka" and b["nasobitel"] == "10"
    with pytest.raises(m.Chyba):
        zapis(e, "odpocet", ciselnik=c, hodnota="109", cas="")
    with pytest.raises(m.Chyba):
        zapis(e, "vymen", **data, zaciatky=[stupnica()])


def test_zmena_po_potvrdeni_a_udalost_v_tej_istej_transakcii(db):
    def front(spojenie, dom, osoba, akcia, ids):
        assert spojenie is db and db.conn.c.in_transaction
        assert (dom, osoba, akcia) == ("D", "O", "odpocet")
        assert len(ids) == 1 and UUID(ids[0]).version == 4 and ids[0] == e.verzia()
        raise RuntimeError("neulozene")

    e = sklad(db)
    c = pridaj(e)
    pred = e.verzia()
    with pytest.raises(RuntimeError, match="neulozene"):
        zapis(sklad(db, front=front), "odpocet", ciselnik=c, hodnota="101", cas="")
    assert e.verzia() == pred
    assert zapis(e, "odpocet", ciselnik=c, hodnota="101", cas="")
    assert e.riadky()[-1]["merane"] == TERAZ.isoformat()
    with pytest.raises(m.Zastarana):
        zapis(e, "oprav", odpocet=pred, hodnota="99", verzia=pred)


def test_nepripustne_hodnoty_a_cas(db):
    e = sklad(db)
    c = pridaj(e)
    for stav in ("-10", "0", "1e9", "110.0000000", "1000000000000", 111, None):
        with pytest.raises(m.Chyba):
            zapis(e, "odpocet", ciselnik=c, hodnota=stav, cas=T1)
    for kedy in ("2026-01-01T10:00", "2026-03-29T02:30", "2026-10-25T02:30", "2027-01-01T10:00"):
        with pytest.raises(m.Chyba):
            zapis(e, "odpocet", ciselnik=c, hodnota="101", cas=kedy)
    with pytest.raises(m.Chyba):
        m.nacitaj('{"cas":"","cas":""}')
    assert len(e.riadky(True)) == 1


def test_zakaz_pred_citanim_a_podvrhnuty_autor(db):
    for osoba, rola in ((None, "vlastnik"), ("A", "host"), ("B", "dieta"), ("C", "technik")):
        with pytest.raises(m.Zakazane):
            sklad(None, osoba, rola)
    e = sklad(db, "A", "dospely")
    for akcia in ("pridaj", "vymen"):
        with pytest.raises(m.Zakazane):
            zapis(e, akcia)
    c = pridaj(sklad(db))
    with pytest.raises(m.Chyba):
        zapis(e, "odpocet", ciselnik=c, cas=T1, hodnota="101", autor="O")


def test_potvrdenie_viaze_relaciu_a_zmenu_clenstva(db, monkeypatch):
    class Spojenie:
        conn = SimpleNamespace(close=lambda: None)
        transakcia = db.transakcia
        jeden = db.jeden
        zmen = db.zmen

        def riadky(self, sql, *args):
            if "aplikacia_zariadenia" in sql:
                return [{"osoba": "O"}]
            if "aplikacia_listiny" in sql:
                return [{"id": "listina"}]
            return db.riadky(sql, *args)

    monkeypatch.setattr(app, "databaza", Spojenie)
    r = app.Relacia("relacia", "telefon", "O", "prve")
    j = SimpleNamespace(_zamok=threading.RLock(), relacie={r.token: r}, _zije=lambda _: True,
                        _domacnost=SimpleNamespace(cislo="D"), _listiny=["listina"],
                        kto=lambda _: SimpleNamespace(uloha="vlastnik"), _hodiny=lambda: TERAZ,
                        dom=SimpleNamespace(profil=SimpleNamespace(casove_pasmo="Europe/Bratislava")))
    def prehlad():
        return app.Jadro.merace(j, r, None)

    data = dict(akcia="pridaj", druh="Elektrina", cislo="M1", zaciatky=[stupnica()], cas=T0, verzia=prehlad()["verzia"])
    r.csrf = "druhe"
    with pytest.raises(m.Zastarana):
        app.Jadro.merace(j, r, data)
    data["verzia"] = prehlad()["verzia"]
    roly = iter(["vlastnik", "host"])
    j.kto = lambda _: SimpleNamespace(uloha=next(roly))
    with pytest.raises(m.Zakazane):
        app.Jadro.merace(j, r, data)
    assert sklad(db).riadky() == []
    j.kto = lambda _: SimpleNamespace(uloha="vlastnik")
    assert app.Jadro.merace(j, r, data)["zmena"]
    assert sklad(db).riadky()[0]["autor"] == "O"
    j._listiny = []
    with pytest.raises(m.Zakazane):
        prehlad()
