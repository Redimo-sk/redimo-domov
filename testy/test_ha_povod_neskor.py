"""Odpoveď na odložený povel musí zostať pri človeku a zariadení, odkiaľ prišiel."""
from dataclasses import replace

import yaml

from testy.pomoc_ha import Zariadenie
from testy.test_ha_neskor import ZMENY
from testy.test_ha_poistky import p, profil
from testy.test_ha_straz import JANA, OSOBY, PETER, PETROV, beh


def test_clen_bez_potvrdzovania_a_host_v_profile(monkeypatch):
    vzor = profil(potvrdzuju=())
    ludia = tuple(replace(o, rola="host", pritomnost="person.ema") if o.id == "ema" else o for o in vzor.osoby)
    dane = yaml.safe_load(p.nastavenie_strazcu(replace(vzor, osoby=ludia)))["redimo_domov"]

    async def skuska(ha, domov, modul):
        ha.telefon("peter", PETER, "device_tracker.vzor_telefon_peter")
        ha.telefon("ema", "ucet-host", "device_tracker.vzor_ema")
        v = domov.vybavenie
        assert "peter" not in v.telefony()
        assert v.telefony_uctu(PETER) == ["telefon-peter"]
        assert v.telefony_uctu("ucet-host") == []
        ha.stav("person.dalsia", "home", user_id=JANA, device_trackers=["device_tracker.vzor_telefon_peter"])
        assert v.telefony_uctu(PETER) == []             # dve väzby na tú istú stopu
    beh(monkeypatch, skuska, dane=dane, zmeny=ZMENY)


def test_stary_profil_a_podpisane_clenstvo(monkeypatch):
    async def skuska(ha, domov, modul):
        ha.telefon("peter", PETER, "device_tracker.vzor_peter")
        v = domov.vybavenie
        assert v.telefony_uctu(JANA) == ["telefon-jana"]
        assert v.telefony_uctu(PETER) == []            # nerozlíšený člen alebo hosť
        ha.zariadenie_app("tablet", JANA)
        clen = {"ucet": JANA, "uloha": "dospely", "stav": "plati", "od": None, "do": None, "telefony": ["cislo-tablet"]}
        domov.clenovia.snimka = {"dom": "vzor", "clenovia": [clen]}
        assert v.telefony_uctu(JANA) == ["tablet"]
        assert v.telefon_uctu(JANA, "telefon-jana") is None
        clen["uloha"] = "host"
        assert v.telefony_uctu(JANA) == []
        clen.update(uloha="dospely", stav="zrusene")
        assert v.telefony_uctu(JANA) == []
    beh(monkeypatch, skuska, ludia=[*OSOBY, PETROV], zmeny=ZMENY)


def test_mobil_v_izbe_sa_neozve_nahlas_a_nemeni_ciel(monkeypatch):
    async def skuska(ha, domov, modul):
        v = domov.vybavenie
        ha.zariadenie_app("tablet", JANA)
        ha.data["mobile_app"]["config_entries"]["tablet"].entry_id = "zaznam-tabletu"
        ha.zariadenia["mobil"] = Zariadenie(id="mobil", area_id="vzor_obyvacka", config_entries={"zaznam-tabletu"})
        ha.pridaj("assist_satellite.mobil", "Hlas v aplikácii", "idle", zariadenie="mobil", ponuka=False)
        assert v.povod_neskor("mobil", None, JANA) == ("aplikácia", None, "zaznam-tabletu")
        assert v.povod_neskor("mobil", "assist_satellite.mobil", JANA) == ("aplikácia", None, "zaznam-tabletu")
        assert v.telefon_uctu(JANA, "zaznam-tabletu") == "tablet"
        ha.data["mobile_app"]["config_entries"]["tablet"].data["user_id"] = PETER
        assert v.povod_neskor("mobil", None, JANA) == ("aplikácia", None, "")
        assert v.telefon_uctu(JANA, "zaznam-tabletu") is None
        assert v.telefony_uctu(JANA) == ["telefon-jana"]
    beh(monkeypatch, skuska, zmeny=ZMENY)


def test_izba_len_pre_overenu_hlasovu_jednotku(monkeypatch):
    async def skuska(ha, domov, modul):
        v = domov.vybavenie
        assert v.povod_neskor(None, None, JANA) == ("aplikácia", None, None)
        assert v.povod_neskor(ha.obyvacka, None, JANA) == ("aplikácia", None, "")
        eid = "assist_satellite.vzor"
        ha.pridaj(eid, "Jednotka", "idle", zariadenie=ha.obyvacka, ponuka=False)
        assert v.povod_neskor(ha.obyvacka, eid, None) == ("Obývačka", "obyvacka", None)
        assert v.povod_neskor(ha.obyvacka, "assist_satellite.ina", JANA) == ("aplikácia", None, "")
        ha.stav(eid, "unavailable")
        assert v.povod_neskor(ha.obyvacka, eid, None) == ("aplikácia", None, "")
    beh(monkeypatch, skuska, zmeny=ZMENY)
