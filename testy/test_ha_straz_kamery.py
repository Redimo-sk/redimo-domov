"""Snímače kamier hlas ani AI nedostanú: snímač osoby z rolí kamier a všetko na prístroji kamery okrem svetla a vypínača."""
from types import MappingProxyType

import pytest

from testy import pomoc_ha as ph
from testy.pomoc_ha import ASISTENTI
from testy.pomoc_moduly import uprav, vzor
from testy.test_ha_straz import JANA, beh, domacnost

KAMERA, PRISTROJ = "camera.vzor_dvor", "pristroj-kamery"
V_ROLE, INA_ROLA = "binary_sensor.vzor_dvor_osoba", "binary_sensor.vzor_brana_osoba"
NA_KAMERE, POCET = "binary_sensor.vzor_dvor_pritomnost", "sensor.vzor_dvor_pocet_osob"
CHODBA, REFLEKTOR = "binary_sensor.vzor_chodba_pohyb", "light.vzor_dvor_reflektor"


def urcene_z_profilu() -> dict:
    """Tá istá cesta ako v domácnosti: profil, balík redimo_domov_straz.yaml, strážca. Vlastník snímač označil za bežný."""
    d = vzor()
    roly = {**d.roly, "kamery.zoznam": (KAMERA,), "kamery.osoba_dvor": (V_ROLE,), "kamery.osoby": (INA_ROLA,)}
    return uprav(d, roly=MappingProxyType(roly), zariadenia=MappingProxyType({V_ROLE: "bezne"})).urcene_zariadenia()


def s_pristrojom_kamery():
    ha = domacnost()
    ha.zariadenia[PRISTROJ] = ph.Zariadenie(id=PRISTROJ, name="Dvor", name_by_user=None, area_id=None)
    ha.pridaj(NA_KAMERE, "Dvor prítomnosť", zariadenie=PRISTROJ, trieda="occupancy")
    ha.pridaj(CHODBA, "Chodba pohyb", "on", oblast="vzor_chodba", trieda="motion")
    return ha


def dom_s_kamerou():
    ha = s_pristrojom_kamery()
    ha.pridaj(KAMERA, "Dvor", "idle", zariadenie=PRISTROJ)
    ha.pridaj(V_ROLE, "Dvor osoba", trieda="motion")                         # iný prístroj, napríklad Frigate
    ha.pridaj(POCET, "Dvor počet osôb", "0", zariadenie=PRISTROJ)
    ha.pridaj("event.vzor_dvor_zvoncek", "Dvor zvonček", "unknown", zariadenie=PRISTROJ)
    ha.pridaj("image.vzor_dvor_snimka", "Dvor snímka", "unknown", zariadenie=PRISTROJ)
    ha.pridaj(REFLEKTOR, "Dvor reflektor", zariadenie=PRISTROJ)
    return ha


def test_snimac_z_roly_kamier_je_pre_strazcu_kamera_aj_ked_ho_profil_oznaci_za_bezny():
    urcene = urcene_z_profilu()
    assert urcene[V_ROLE] == urcene[INA_ROLA] == "kamery" and KAMERA not in urcene


@pytest.mark.parametrize("kto", ["správca", "hlasová jednotka"])
def test_snimace_kamier_nedostane_hlas_ani_ai_ani_spravca(monkeypatch, kto):
    async def skuska(ha, domov, modul):
        assert domov.strazca.ziadatel is not None
        domov.strazca.smie_ziadatel = lambda eid: True                          # správca smie vidieť celý dom
        znak = domov.strazca.ziadatel.set(JANA if kto == "správca" else None)
        try:
            for asistent in ASISTENTI:
                for eid in (V_ROLE, NA_KAMERE, POCET, "event.vzor_dvor_zvoncek", "image.vzor_dvor_snimka"):
                    assert ha.pytaj(eid, asistent) is False, eid
                assert ha.pytaj(CHODBA, asistent) is True and ha.pytaj(REFLEKTOR, asistent) is True
        finally:
            domov.strazca.ziadatel.reset(znak)
    beh(monkeypatch, skuska, ha=dom_s_kamerou(), zariadenia=urcene_z_profilu())


def test_bezny_snimac_pohybu_v_chodbe_hlas_pozna_aj_ked_pribudne_kamera(monkeypatch):
    async def skuska(ha, domov, modul):
        assert ha.pytaj(CHODBA) is True and ha.pytaj(NA_KAMERE) is True
        ha.pridaj(KAMERA, "Dvor", "idle", zariadenie=PRISTROJ)                 # kamera na prístroji, ktorý snímač už mal
        assert ha.pytaj(NA_KAMERE) is False and ha.pytaj(CHODBA) is True
    beh(monkeypatch, skuska, ha=s_pristrojom_kamery())
