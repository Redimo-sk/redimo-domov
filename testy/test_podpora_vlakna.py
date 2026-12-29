"""Miestny rozhovor domácnosti pri strate alebo uzavretí vlákna podpory."""
import json
from datetime import timedelta

from test_domov_podpora import RADA, domov, k, prikaz, subor, svet, vydanie


def _zodpovedana(svet):
    prva = svet.otazka()
    svet.krok(2)
    svet.odpovedz(prva)
    svet.krok(2)
    return prva


def _dopln(prikaz):
    kod, out, err = prikaz("podpora", "dopln", "1", vstup=("hlas", "2", "Hlas stále mlčí.", "", "áno"))
    assert kod == 0 and not err and "Schválené" in out, (out, err)
    return out


def test_thread_unknown_nezakryje_odpoved(svet, prikaz):
    prva = _zodpovedana(svet)
    stav = svet.redimo.stav
    stav["vlakna"].clear()
    _dopln(prikaz)
    druha = svet.mozog.terminaly[-1][-1]
    svet.krok(3)
    assert stav["spravy"][prva]["obalka"]["thread"] != stav["spravy"][druha]["obalka"]["thread"]
    assert RADA in prikaz("podpora")[1]
    rozhovor, = json.loads(prikaz("podpora", "--json")[1])["rozhovory"]
    povodna, doplnenie = rozhovor["otazky"]
    assert povodna["odpovede"][0]["cudzi_text"] == RADA and not doplnenie["odpovede"]


def test_thread_closed_zachova_cisla_a_dalsie_doplnenie(svet, prikaz):
    prva = _zodpovedana(svet)
    stav = svet.redimo.stav
    povodne = next(v for v in stav["vlakna"].values() if v["id"] == stav["spravy"][prva]["obalka"]["thread"])
    povodne["zavrete"] = True
    svet.cas += timedelta(days=30)
    out = _dopln(prikaz)
    druha = svet.mozog.terminaly[-1][-1]
    svet.cas += timedelta(seconds=1)
    kod, navrh, err = prikaz("podpora", "opytaj", "--subor", subor(svet), "--json")
    assert kod == 0 and not err
    iny = json.loads(navrh)["id"]
    svet.krok(3)
    nove = stav["spravy"][druha]["obalka"]["thread"]
    assert nove != povodne["id"]
    rozhovory = json.loads(prikaz("podpora", "--json")[1])["rozhovory"]
    assert {r["cislo"]: [o["id"] for o in r["otazky"]] for r in rozhovory} == {1: [prva, druha], 2: [iny]}
    assert RADA in prikaz("podpora")[1]
    assert out.index("ako novú otázku") < out.index("Schválené")
    assert "ako novú otázku" not in _dopln(prikaz)
    tretia = svet.mozog.terminaly[-1][-1]
    svet.krok(2)
    assert stav["spravy"][tretia]["obalka"]["thread"] == nove


def test_ticho_sa_rata_od_odpovede_aj_pri_neskorsom_schvaleni(svet, prikaz):
    prva = svet.otazka()
    svet.krok(2)
    svet.cas += timedelta(days=2)
    svet.krok()                              # podpora si najprv prečíta zoznam výmazov, inak texty neukáže
    svet.odpovedz(prva)
    svet.krok(2)
    svet.cas += timedelta(days=29)
    args = ("podpora", "dopln", "1", "--subor", subor(svet), "--json")
    navrh = json.loads(prikaz(*args)[1])
    assert not navrh["hlasenia"]
    svet.cas += timedelta(days=1)
    hlasenia = json.loads(prikaz(*args)[1])["hlasenia"]
    assert len(hlasenia) == 1 and "ako novú otázku" in hlasenia[0]
    kod, out, err = prikaz("kanal", "schval", navrh["id"], vstup=("áno",))
    assert kod == 0 and not err and out.index(hlasenia[0]) < out.index("Schválené")
