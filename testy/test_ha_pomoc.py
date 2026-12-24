"""Doklad o odovzdaní na stránke Domov, časť Pomoc, proti falošnému Home Assistantu."""
import asyncio
import copy
import json
import sys
from pathlib import Path

import pytest

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_ha_pomoc as p  # noqa: E402
from kardea_ha_priprava import ChybaHa  # noqa: E402

CUDZIA = {"type": "markdown", "content": "Moje poznámky"}


class FalosnyHa:
    def __init__(self, nastavenie=None, rezim="storage", chyba=None):
        self.nastavenie, self.rezim, self.chyba, self.ulozene = nastavenie, rezim, chyba, 0

    def __call__(self, adresa, tajomstva):
        return self

    async def __aenter__(self):
        if self.chyba:
            raise self.chyba
        return self

    async def __aexit__(self, *chyba):
        return False

    async def zavolaj(self, typ, cas=30, **polia):
        if typ == "lovelace/dashboards/list":
            return [{"url_path": "ine", "mode": "storage"}] + (
                [{"url_path": p.STRANKA, "mode": self.rezim}] if self.nastavenie is not None else [])
        assert polia["url_path"] == p.STRANKA
        if typ == "lovelace/config":
            if self.nastavenie == {}:
                raise ChybaHa("No config found.")
            return copy.deepcopy(self.nastavenie)
        assert typ == "lovelace/config/save"
        self.nastavenie, self.ulozene = copy.deepcopy(polia["config"]), self.ulozene + 1


def beh(ha, menit, text="Doklad.\n"):
    kod, z = asyncio.run(p.priprav(menit, "192.0.2.10", "vzor", text, spojenie=ha))
    return kod, z[0]["co"]


def stranka(**cast):
    return {"views": [{"title": "Prehľad", "cards": [CUDZIA]}, {"title": "Pomoc", **cast}]}


@pytest.mark.parametrize("ha", [FalosnyHa(), FalosnyHa({}), FalosnyHa({"views": [{"title": "Prehľad"}]}),
                                FalosnyHa({"strategy": {}}), FalosnyHa(stranka(), rezim="yaml")])
def test_bez_stranky_je_to_v_poriadku_a_nic_sa_nemeni(ha):
    assert beh(ha, True) == beh(ha, False) == (0, p.BEZ_STRANKY) and ha.ulozene == 0


@pytest.mark.parametrize("cast", [{"cards": [CUDZIA]}, {"path": "pomoc", "type": "sections",
                                                        "sections": [{"type": "grid", "cards": [CUDZIA]}]}])
def test_doklad_sa_vlozi_raz_vymeni_a_cudzie_ostane(cast):
    ha = FalosnyHa(stranka(**cast))
    assert beh(ha, False)[0] == 1 and ha.ulozene == 0
    assert beh(ha, True)[0] == beh(ha, False)[0] == 0
    beh(ha, True)
    assert ha.ulozene == 1                                  # druhý beh nič neprepisuje
    assert beh(ha, False, "Nový.\n")[0] == 1
    assert beh(ha, True, "Nový.\n")[0] == 0
    text = json.dumps(ha.nastavenie, ensure_ascii=False)
    assert text.count(p.ZNACKA.strip()) == 1 and "Nový." in text and "Doklad." not in text
    assert text.count("Moje poznámky") == 2


def test_vypadok_je_chyba_bez_podrobnosti():
    kod, co = beh(FalosnyHa(chyba=ConnectionResetError("tajne")), False)
    assert kod == 3 and "neodpovedá (ConnectionResetError)" in co and "tajne" not in co
    assert beh(FalosnyHa(chyba=ChybaHa("Unauthorized")), True)[0] == 3


def test_prikazovy_riadok(tmp_path, monkeypatch, capsys):
    assert p.main([]) == 2 and p.main(["zmaz"]) == 2
    monkeypatch.setattr(p, "ETC", tmp_path)
    monkeypatch.setenv("KARDEA_DOMACNOST", str(KOREN / "domacnost-vzor"))
    capsys.readouterr()
    assert p.main(["over"]) == 3 and "Chýba profil" in json.loads(capsys.readouterr().out)[0]["co"]
