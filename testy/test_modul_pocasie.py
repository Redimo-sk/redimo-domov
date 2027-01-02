"""Meranie zo záhrady, výstrahy a minulosť vo virtuálnom čase."""
from datetime import timedelta

from testy import pomoc_moduly as p
from kardea_app_dom import Dom as Aplikacia

P = "weather.vzor_domov"
T, V, Z, N = ("sensor.vzor_" + x for x in ("teplota", "vietor", "zrazky", "naraz"))
D = "binary_sensor.vzor_dvere"
VON = "input_boolean.redimo_domov_pocasie_vonku"
S = "sensor.redimo_domov_pocasie"
ROLY = {"pocasie.domov": P, "pocasie.teplota": (T,), "pocasie.vietor": V, "pocasie.zrazky": Z,
        "pocasie.naraz": N, "dvere.vchod": (D,), "pocasie.bateria": "sensor.vzor_bateria"}


def dom(teraz=p.TERAZ, predpoved=(), stavy=None, moduly=("hlas", "pocasie")):
    profil = p.uprav(p.vzor(), roly=ROLY)
    h = p.Dom(profil, {P: {"stav": "cloudy", "atributy": {"temperature": 1}, "zmenene": teraz},
                       VON: "on", **{e: {"stav": str(x), "zmenene": teraz} for e, x in
                                     [(T, -1), (V, 15), (Z, 2), (N, 65)]}, **(stavy or {})}, teraz, moduly=moduly)
    h.odpovede["weather.get_forecasts"] = lambda d, e, data: {"forecast": predpoved}
    return h


def spravy(h):
    return " ".join(d["message"] for _, d in h.sluzby_volane("persistent_notification.create"))


def test_vietor_len_z_overenej_stanice_a_raz():
    h = dom(stavy={VON: "off"})
    h.cakaj(300)
    assert not spravy(h)
    h.zmen(VON, "on")
    h.zmen(T, "9")
    h.cakaj(300)
    assert not spravy(h)
    h.zmen(T, "2")
    h.cakaj(600)
    assert spravy(h).count("nárazy") == 1


def test_predpoved_bez_stanice_a_chybajuce_narazy():
    for g in (None, 70):
        h = dom(predpoved=[{"datetime": p.TERAZ.replace(hour=21).isoformat(), "temperature": -2, "wind_gust_speed": g}],
                stavy={VON: "off"})
        h.cakaj(600)
        assert spravy(h).count("mrznúť") == 1
        assert ("chýbajú" if g is None else "silné") in spravy(h)
        assert "Nemám" in h.povedz("RedimoDomovPocasieMinule", druh="dazd")


def test_dazd_dvere_a_lad():
    t = p.TERAZ.replace(hour=6, minute=50)
    h = dom(t, stavy={P: {"stav": "rainy", "atributy": {"temperature": -2}, "zmenene": t},
                      D: {"stav": "on", "zmenene": t - timedelta(hours=25)}})
    h.cakaj(600)
    assert "poľadovica" in spravy(h) and "dvere" not in spravy(h)
    h.zmen(D, "off")
    h.zmen(D, "on")
    h.cakaj(600)
    assert spravy(h).count("dvere") == 1


def test_polnoc_nezdvoji_uhrn_a_prizna_medzeru():
    h = dom(p.TERAZ.replace(hour=23, minute=45))
    h.cakaj(900)
    assert h.stavy[S]["atributy"]["dnes"]["zrazky"] is None  # posledný údaj je ešte zo včera
    h.zmen(Z, "0")
    h.cakaj(300)

    def odpoved(druh):
        return h.povedz("RedimoDomovPocasieMinule", druh=druh)
    assert "2.0 mm" in odpoved("dazd") and "neúplné" in odpoved("dazd")
    assert "15.0 km/h" in odpoved("vietor") and "mrzlo" in odpoved("noc")
    assert h.stavy[S]["atributy"]["dnes"]["zrazky"] == 0


def test_bateria_ticho_a_rozdiel():
    h = dom(stavy={T: {"stav": "22", "zmenene": p.TERAZ},
                   "sensor.vzor_bateria": {"stav": "19", "zmenene": p.TERAZ}})
    h.cakaj(300)
    assert not spravy(h)
    h.teraz += timedelta(hours=3)
    h.zmen(T, "21")
    h.zmen(P, "sunny", temperature=0)
    h.cakaj(300)
    assert "čidlo" in spravy(h)
    h.zmen(T, "0")
    h.cakaj(300)
    assert "Batéria" in spravy(h)
    h.teraz += timedelta(hours=6)
    h.cakaj(300)
    assert "neozvala" in spravy(h)


def test_hlas_a_aplikacia_neveria_staremu_ani_prilis_teplemu_meraniu():
    h = dom(moduly=("hlas", "otazky"))
    app = Aplikacia(h.profil, b"", [], lambda e: h.stavy[e]["zmenene"].timestamp() * 1000)
    app.spojene = True
    app.stavy[P] = {"state": "cloudy", "attributes": {"temperature": 1}}
    for x, vek, ciel in [(3, 0, 3), (3, 31, 1), (20, 0, 1)]:
        h.stavy[T].update(stav=str(x), zmenene=h.teraz - timedelta(minutes=vek))
        app.stavy[T] = {"state": str(x)}
        assert app._pocasie(h.teraz)["pocasie"]["teplota"] == ciel
        assert ("predpovede" in h.povedz("RedimoDomovOtazkyTeplota", kde="vonku")) == (ciel == 1)


def test_bez_stanice_aj_bez_predpovede():
    import kardea_navrh_profilu
    import kardea_pohodlie

    assert "pocasie" in kardea_navrh_profilu.ZNAME_MODULY
    assert kardea_pohodlie.MODULY["pocasie"] == "Počasie"
    h = p.Dom(p.chudobna(), moduly=("hlas", "pocasie"))
    h.cakaj(300)
    assert h.stavy[S]["atributy"]["spravy"] == {}
    assert "Nemám" in h.povedz("RedimoDomovPocasieMinule", druh="vietor")


def test_denna_predpoved_a_vcerajsi_uhrn_po_polnoci():
    t = p.TERAZ.replace(hour=23, minute=50)
    h = dom(t)
    h.odpovede["weather.get_forecasts"] = lambda d, e, data: {"forecast": [] if data["type"] == "hourly" else [
        {"datetime": d.teraz.isoformat(), "wind_gust_speed": 72}]}
    h.zmen(N, "10")
    h.cakaj(600)
    assert "nárazy" in spravy(h)
    assert h.stavy[S]["atributy"]["dnes"]["zrazky"] is None
