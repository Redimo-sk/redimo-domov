"""Modul závlaha vo virtuálnom čase: voda sa vždy zavrie, v zime nepotečie a hlas ju bez človeka nepustí."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import MappingProxyType
from urllib.parse import unquote

import pytest

from testy import pomoc_ha as ph
from testy import pomoc_moduly as p
from testy.pomoc_moduly import km

T, Z, HLAVNY = "valve.vzor_travnik", "switch.vzor_zahony", "valve.vzor_hlavny"
OKRUHY = (T, Z)
DAZD, POCASIE, PODA = "binary_sensor.vzor_dazd", "weather.vzor_domov", "sensor.vzor_poda"
M = "redimo_domov_zavlaha"
ZIMA, FRONTA, VYSLEDOK = f"input_boolean.{M}_zima", f"input_text.{M}_fronta", f"input_text.{M}_vysledok"
STREDA = datetime(2026, 7, 1, 4, 58, tzinfo=timezone.utc)       # poliať sa má v pondelok, stredu a piatok o piatej
DOPOLUDNIA = STREDA + timedelta(hours=5)                         # mimo plánu, zmeškaný začiatok sa už nedobieha
NEPUSTENE = ("off", "closed", "unavailable", "unknown")


class Zahrada(p.Dom):
    """Dom s ventilmi a časovačmi, ktoré sa správajú ako v Home Assistante. Priebeh je [(sekunda, entita, stav)]."""

    def __init__(self, stavy=None, teraz=DOPOLUDNIA, *, hlavny=True, roly=None, sluzby=None, zapnute=(1, 2), **profil):
        vzor = p.vzor()
        roly = {"zavlaha.okruhy": OKRUHY, "zavlaha.dazd": (DAZD,), "zavlaha.pocasie": POCASIE, "zavlaha.vlhkost_pody": (PODA,),
                "oznamenia.telefony": ("notify.vzor_telefon",), **({"zavlaha.hlavny": HLAVNY} if hlavny else {}), **(roly or {})}
        self.koniec, self.priebeh, self.predpoved = {}, [], []
        zaklad = {T: "closed", Z: "off", HLAVNY: "open", DAZD: "off", PODA: "20",
                  POCASIE: {"stav": "sunny", "atributy": {"temperature": 18, "temperature_unit": "°C", "supported_features": 3,
                                                          "precipitation_unit": "mm"}},
                  **{f"assist_satellite.vzor_{i}": "idle" for i in ("obyvacka", "kuchyna", "detska")},
                  **{f"timer.{M}_okruh_{n}": "idle" for n in (1, 2)},
                  **{f"input_boolean.{M}_okruh_{n}_zapnuty": "on" for n in zapnute}}
        super().__init__(p.uprav(vzor, roly=roly, moduly={**vzor.moduly, "zavlaha": True}, **profil),
                         {**zaklad, **(stavy or {})}, teraz, moduly=("hlas", "zavlaha"), sluzby={
                             "valve.open_valve": lambda d, e, _: d._zmen(e, "open"),
                             "valve.close_valve": lambda d, e, _: d._zmen(e, "closed"),
                             "timer.start": Zahrada._start_casovaca, "timer.cancel": Zahrada._zrus_casovac,
                             "assist_satellite.announce": Zahrada._ohlas, **(sluzby or {})})
        for e in (DAZD, POCASIE, PODA):
            if e in self.stavy:                                 # snímač sa ozýva sám od seba
                self.stavy[e]["ohlasene"] = teraz

    def _start_casovaca(self, e, data):
        self.koniec[e] = koniec = self.teraz + timedelta(minutes=float(data.get("duration", {"minutes": 5})["minutes"]))
        self._zmen(e, "active")
        self.naplanuj((koniec - self.teraz).total_seconds(), lambda: self._dobehol(e, koniec))

    def _dobehol(self, e, koniec):
        if self.koniec.get(e) == koniec:
            self._zrus_casovac(e, None)
            self._udalost("timer.finished", {"entity_id": e})

    def _zrus_casovac(self, e, _):
        self.koniec.pop(e, None)
        self._zmen(e, "idle")

    def _ohlas(self, e, _):
        self._zmen(e, "responding")
        self.naplanuj(4, lambda: self._zmen(e, "idle"))

    def _zmen(self, entita, stav, atributy=None):
        if entita in OKRUHY and self.states(entita) != stav:
            self.priebeh.append((round((self.teraz - self.zaciatok).total_seconds()), entita, stav))
        super()._zmen(entita, stav, atributy)

    def _sluzba(self, sluzba, entity, data):
        super()._sluzba(sluzba, entity, data)
        if sluzba.partition(".")[2] in ("open_valve", "turn_on") and set(entity) & set(OKRUHY):      # otvára sa len s časovačom
            n = OKRUHY.index(entity[0]) + 1
            assert self.states(f"timer.{M}_okruh_{n}") == "active" and self.states(ZIMA) == "off"

    def _krok(self, k, p_):
        """Predpoveď počasia je jediná služba s odpoveďou."""
        if k.get("action") == "weather.get_forecasts":
            p_[k["response_variable"]] = {POCASIE: {"forecast": self.predpoved}}
            return
        yield from super()._krok(k, p_)

    # --- čo robí test
    def tecie(self):
        return [e for e in OKRUHY if self.states(e) not in NEPUSTENE]

    def tieklo(self, e=T):
        """Koľko sekúnd okruh tiekol, podľa priebehu."""
        spolu, od = 0, None
        for cas, kto, stav in [*self.priebeh, (round((self.teraz - self.zaciatok).total_seconds()), e, "koniec")]:
            if kto == e and od is not None:
                spolu, od = spolu + cas - od, None
            if kto == e and stav not in (*NEPUSTENE, "koniec"):
                od = cas
        return spolu

    def nahlas(self):
        """Čo zaznelo. Pri nebezpečenstve hovorí miestny hlas, text je v adrese zvuku."""
        return [d.get("message") or unquote(d["media_id"]).split("message=")[1].split("&language=")[0]
                for _, s, d in self.volania if s == "assist_satellite.announce"]

    def spravy(self):
        return [d["message"] for _, s, d in self.volania if s.startswith("notify.")]

    def povely(self, entita):
        return [round(cas) for cas, s, d in self.volania if entita in d.get("entity_id", ()) and "close" in s]

    def vypni_ha(self):
        """Home Assistant sa vypína: posledná príležitosť zavrieť vodu."""
        self._udalost_spustaca("homeassistant", lambda t: t["event"] == "shutdown")
        self._bez()

    def restart(self, za=60, ulozene=None, **stavy):
        """Nový beh po `za` sekundách. Pomocníci si pamätajú, časovače a rozrobené automatizácie nie. Po páde bez uloženia platí
        starší stav `ulozene`."""
        pamat = {e: s["stav"] for e, s in (ulozene or self).stavy.items() if e.startswith("input_")}
        nova = Zahrada({**{e: self.states(e) for e in (*OKRUHY, HLAVNY)}, **pamat, **stavy}, self.teraz + timedelta(seconds=za),
                       sluzby=self.sluzby)
        nova.sluzby.update(self.sluzby)
        for s in nova.stavy.values():
            s["zmenene"] = nova.teraz                           # po štarte je každá zmena čerstvá
        nova.start()
        return nova


def zlyhaj(*_):
    raise p.ChybaSkriptu("spojenie sa prerušilo")


def snimka(h):
    """Čo mal Home Assistant na disku pred pádom; ukladá raz za štvrťhodinu."""
    return Zahrada({e: s["stav"] for e, s in h.stavy.items() if e.startswith("input_")}, h.teraz)


# --- plán --------------------------------------------------------------------------------------

def test_v_nastaveny_cas_poleje_okruhy_po_jednom_a_zavrie_ich():
    h = Zahrada({f"input_number.{M}_okruh_2_minuty": "5"}, STREDA)
    h.cakaj(60)
    assert not h.tecie()
    h.cakaj(3600)
    assert h.priebeh == [(120, T, "open"), (720, T, "closed"), (725, Z, "on"), (1025, Z, "off")]
    assert h.povedz("RedimoDomovZavlahaPreco") == "Dnes som polievala, pustila som dva okruhy."
    assert h.povedz("RedimoDomovZavlahaKedy") == "Najbližšie budem polievať v piatok o piatej, ak nebude pršať."
    h.cakaj(24 * 3600)                                           # štvrtok nie je zvolený
    assert len(h.priebeh) == 4 and not h.spravy()
    h.cakaj(24 * 3600)
    assert len(h.priebeh) == 8


def dazd(h):
    h.zmen(DAZD, "on")
    h.cakaj(1200)
    h.zmen(DAZD, "off")
    h.cakaj(18 * 3600)


@pytest.mark.parametrize("stavy, predpoved, preco", [
    ({}, None, "Za posledný deň pršalo."),
    ({}, {"precipitation": 5, "precipitation_probability": 80}, "Podľa predpovede má pršať."),
    ({POCASIE: {"stav": "sunny", "atributy": {"temperature": 3.6, "temperature_unit": "°C"}}}, {},
     "Vonku bolo len tri a pol stupňa."),
    ({PODA: "61"}, {}, "Pôda je dosť vlhká."),
    ({ZIMA: "on"}, {}, "Je zapnutý zimný režim závlahy."),
    ({HLAVNY: "closed"}, {}, "Hlavný ventil je zatvorený."),
    ({f"input_boolean.{M}_okruh_{n}_zapnuty": "off" for n in (1, 2)}, {}, "Nie je zapnutý žiadny okruh.")])
def test_neplytva_a_povie_preco(stavy, predpoved, preco):
    h = Zahrada(stavy, STREDA - timedelta(hours=20) if predpoved is None else STREDA)
    if predpoved is None:
        dazd(h)
    elif predpoved:
        h.predpoved = [{"datetime": (h.teraz + timedelta(hours=3)).isoformat(), "condition": "rainy", **predpoved}]
    h.cakaj(7200)
    assert not h.priebeh and h.povedz("RedimoDomovZavlahaPreco") == preco
    assert h.spravy() == ([preco] if "ventil" in preco else [])     # ventil musí otvoriť človek, preto sa to dozvie hneď


def test_chybajuce_a_stare_udaje_polievaniu_nebrania():
    """Snímače mlčia, roly chýbajú, predpoveď neprišla: poleje a hlavne zavrie."""
    for h in (Zahrada({DAZD: "unavailable", POCASIE: "unavailable", PODA: "unknown"}, STREDA),
              Zahrada(None, STREDA, hlavny=False, roly={"zavlaha.dazd": (), "zavlaha.vlhkost_pody": ()})):
        h.predpoved = None
        h.cakaj(3600)
        assert (h.tieklo(T), h.tieklo(Z)) == (600, 600) and not h.tecie()


# --- voda sa vždy zavrie -----------------------------------------------------------------------

def polej(h, minuty=10):
    """Človek potvrdil žiadosť alebo skript spustil v aplikácii."""
    return h.spusti(M + "_pusti_vodu", minuty=minuty)["text"]


@pytest.mark.parametrize("za, ulozene", [(30, False), (1200, False), (30, True)],
                         ids=["kratky", "cas_uplynul_v_tme", "pad_pred_ulozenim"])
def test_po_pade_hned_po_starte_zavrie_co_ostalo_tiect(za, ulozene):
    h = Zahrada(zapnute=(1,))
    pred = snimka(h)
    assert polej(h) == "Polejem: Okruh 1, desať minút."
    h.cakaj(120)
    n = h.restart(za, pred if ulozene else None)                # ventil ostal otvorený
    assert n.priebeh == [(0, T, "closed")]
    n.cakaj(1800)
    assert not n.tecie() and len(n.priebeh) == 1


def test_ventil_ktory_po_starte_najprv_hlasi_stary_stav_nie_je_pusteny_rukou():
    h = Zahrada(zapnute=(1,))
    n = h.restart(60, **{T: "closed"})
    n.cakaj(20)
    n.zmen(T, "open")                                           # tiekla od pádu, ventil to ohlásil až teraz
    assert not n.tecie()
    n.cakaj(300)
    n.zmen(T, "open")                                           # neskôr už je to človek
    n.cakaj(1800)
    assert n.tecie() == [T]


def test_ventil_nedostupny_po_starte_zavrie_v_okamihu_ked_sa_ozve():
    h = Zahrada(zapnute=(1,))
    polej(h)
    h.cakaj(120)
    n = h.restart(1200, **{T: "unavailable", Z: "unavailable", HLAVNY: "unavailable", POCASIE: "unavailable", DAZD: "unknown"})
    n.cakaj(30)
    n.zmen(T, "open")
    assert not n.tecie()


def test_vypadok_siete_pocas_polievania_ohlasi_a_po_navrate_hned_zavrie():
    h = Zahrada()
    polej(h)
    h.cakaj(300)
    for e in (T, Z, HLAVNY, POCASIE, DAZD, PODA):
        h.zmen(e, "unavailable")
    h.cakaj(900)                                                # čas uplynul po piatich minútach, ventil sa nedá ovládať
    assert "Pozor, Okruh 1 sa nezatvoril a voda môže tiecť. Nezatvoril sa ani hlavný ventil, zatvorte vodu rukou." in h.nahlas()
    h.zmen(HLAVNY, "open")
    h.zmen(T, "open")
    assert not h.tecie()
    h.cakaj(3600)                                               # zvyšok sa po poruche nepolieva
    assert not h.tecie() and h.tieklo(Z) == 0


def test_vypnutie_home_assistanta_vodu_zavrie():
    h = Zahrada()
    polej(h)
    h.cakaj(60)
    h.vypni_ha()
    assert not h.tecie()
    h.cakaj(20)                                                 # kým sa všetko ukladá, nesmie sa pustiť ďalší okruh
    assert not h.tecie()
    n = h.restart(90)
    assert n.tecie() == [Z]                                     # po návrate dokončí zvyšok fronty
    n.cakaj(1500)
    assert n.tieklo(T) == 0 and n.tieklo(Z) == 600 and not n.tecie()
    h = Zahrada(sluzby={"valve.close_valve": zlyhaj})
    h.zmen(T, "open")
    h.zmen(Z, "on")
    h.vypni_ha()
    assert h.tecie() == [T]                                     # chyba jedného ventilu ostatné nezdrží


def pokaz_hlasenia(h):
    """Hlásenie skončí chybou, ktorú continue_on_error nezachytí. Voda sa musí zavrieť aj tak."""
    h.sluzby["vzor.chyba"] = zlyhaj
    for skript in ("redimo_domov_povedz", "redimo_domov_napis"):
        h.skripty[skript] = {"sequence": [{"action": "vzor.chyba"}]}


def test_ventil_co_sa_nezavrie_skusi_trikrat_zavrie_hlavny_a_kric_raz():
    h = Zahrada(zapnute=(1,), sluzby={"valve.close_valve": lambda d, e, _: d._zmen(e, "closed") if e == HLAVNY else None})
    polej(h, 1)
    h.cakaj(200)
    assert len(h.povely(T)) == 3 and len(h.povely(HLAVNY)) == 1 and h.states(HLAVNY) == "closed"
    assert set(h.nahlas()) == {"Pozor, Okruh 1 sa nezatvoril a voda môže tiecť. Hlavný ventil som zatvorila."}
    kolko = len(h.nahlas())
    h.cakaj(1800)
    assert len(h.nahlas()) == kolko and len(h.povely(T)) > 3    # zatvárať skúša ďalej, ale už nekričí
    h.zmen(HLAVNY, "open")
    h.cakaj(900)
    assert h.states(HLAVNY) == "closed"                         # voda by tiekla, zatvorí ho znova
    h.zmen(T, "unavailable")
    h.zmen(HLAVNY, "open")
    h.cakaj(900)
    assert h.states(HLAVNY) == "open"                           # okruh len mlčí, človek o ňom vie a hlavný ventil si otvoril
    h.zmen(HLAVNY, "closed")
    assert polej(h) == "Okruh 1 sa nezatvoril, preto nepolievam."
    h.zmen(T, "closed")
    h.cakaj(10)
    assert polej(h) == "Hlavný ventil je zatvorený."            # ten otvorí len človek
    # Povel ventilu aj hlásenie padnú na chybe integrácie: hlavný ventil sa zatvorí a porucha platí.
    h = Zahrada(zapnute=(1,), sluzby={"valve.close_valve": lambda d, e, _: d._zmen(e, "closed") if e == HLAVNY else zlyhaj()})
    pokaz_hlasenia(h)
    polej(h, 1)
    h.cakaj(200)
    assert len(h.povely(T)) == 3 and h.states(HLAVNY) == "closed"
    assert polej(h) == "Okruh 1 sa nezatvoril, preto nepolievam."


def test_porucha_o_ktorej_sa_neda_povedat_plati_hned_a_hlasenie_pride_neskor():
    """Voda môže tiecť a správa ani hlas sa nedajú spustiť. Nepolieva sa hneď, človek sa to dozvie, len čo to ide, a raz."""
    h = Zahrada(zapnute=(1,), hlavny=False, sluzby={"valve.close_valve": lambda *a: None})
    h.spadne = frozenset((f"script.redimo_domov_{s}", None) for s in ("povedz", "napis"))
    polej(h, 1)
    h.cakaj(10 * 60)
    assert not h.nahlas() and not h.spravy() and polej(h) == "Okruh 1 sa nezatvoril, preto nepolievam."
    h.spadne = frozenset()
    h.cakaj(5 * 60)
    veta = "Pozor, Okruh 1 sa nezatvoril a voda môže tiecť. Zatvorte prívod vody rukou."
    assert set(h.nahlas()) == {veta} and h.spravy() == [veta]
    h.cakaj(3600)
    assert h.spravy() == [veta]
    h.zmen(T, "closed")                                         # opravený okruh sa pri ďalšej poruche ohlási znova
    h.cakaj(10)
    polej(h, 1)
    h.cakaj(5 * 60)
    assert h.spravy() == [veta] * 2


def test_o_hlavnom_ventile_povie_aj_ked_sa_okruh_medzitym_zatvoril():
    """Hlavný ventil zatvoril dom a otvoriť ho musí človek, preto o tom musí vedieť. Porucha okruhu tým neostane zapísaná."""
    def zatvor(d, e, _):
        for x in (T, HLAVNY) if e == HLAVNY else ():
            d._zmen(x, "closed")
    h = Zahrada(zapnute=(1,), sluzby={"valve.close_valve": zatvor})
    polej(h, 1)
    h.cakaj(5 * 60)
    assert len(h.spravy()) == 1 and "Hlavný ventil som zatvorila." in h.spravy()[0]
    assert [h.states(f"input_boolean.{M}_okruh_1_{x}") for x in ("porucha", "ohlasena")] == ["off", "off"]


def test_bez_hlavneho_ventilu_poziada_o_zatvorenie_rukou():
    h = Zahrada(hlavny=False, zapnute=(1,), sluzby={"valve.close_valve": lambda *a: None})
    polej(h, 1)
    h.cakaj(200)
    assert set(h.nahlas()) == {"Pozor, Okruh 1 sa nezatvoril a voda môže tiecť. Zatvorte prívod vody rukou."}
    while h.states(f"script.{M}_zatvor_okruh_1") != "on":       # o niekoľko minút to skúsi znova
        h.cakaj(5)
    h.sluzby["valve.close_valve"] = lambda d, e, _: d._zmen(e, "closed")
    assert h.povedz("RedimoDomovZavlahaZastav") == "Závlaha je zastavená."      # na povel hneď, nie až ďalším pokusom


@pytest.mark.parametrize("ako", ["rukou", "povelom"])
def test_najviac_hodina(ako):
    h = Zahrada(zapnute=(1,))
    if ako == "rukou":
        h.zmen(T, "open")
    else:
        polej(h, 600)
    h.cakaj(3590)
    assert h.tecie() == [T]
    h.cakaj(20)
    assert not h.tecie() and h.tieklo() == 3600 and not h.spravy()


def test_ventil_ohlasi_pri_otvarani_este_raz_stary_stav():
    """Okruh by prišiel o časovač, dom by ho mal za pustený rukou a tiekol by hodinu."""
    h = Zahrada()
    polej(h, 5)
    h.zmen(T, "closed")
    h.cakaj(25)
    h.zmen(T, "open")
    h.cakaj(270)
    assert h.tecie() == [T]
    h.cakaj(20)
    assert h.tecie() == [Z]
    h.zmen(Z, "off")                                            # tento zatvoril človek a už sa sám neotvorí
    h.cakaj(600)
    assert not h.tecie() and h.povedz("RedimoDomovZavlahaPreco") == "Dnes som polievala, pustila som dva okruhy."


def test_okruh_ktory_mlci_alebo_sa_neotvori_nezdrzi_ostatne():
    h = Zahrada({T: "unavailable"})
    polej(h, 5)
    h.cakaj(900)
    assert h.tieklo(Z) == 300 and h.spravy() == ["Okruh 1 sa neozýva, vynechala som ho."]
    h = Zahrada({T: "unavailable"})
    polej(h, 5)
    h.cakaj(30)
    h.zmen(T, "closed")                                         # ozval sa do minúty, preto na neho dôjde
    h.cakaj(900)
    assert h.tieklo(T) == h.tieklo(Z) == 300 and not h.spravy()
    h = Zahrada(sluzby={"valve.open_valve": lambda *a: None})
    polej(h, 5)
    h.cakaj(900)
    assert h.tieklo(Z) == 300 and h.spravy() == ["Okruh 1 sa nepodarilo pustiť."] and h.povely(T)


# --- zastavenie --------------------------------------------------------------------------------

def test_zastav_zavrie_vsetko_aj_vodu_pustenu_rukou():
    h = Zahrada()
    polej(h)
    h.cakaj(30)
    h.zmen(Z, "on")
    assert h.povedz("RedimoDomovZavlahaZastav") == "Závlaha je zastavená."
    h.cakaj(3600)
    assert not h.tecie() and h.states(FRONTA) == "" and h.tieklo(T) == 30 and h.tieklo(Z) == 0
    assert h.povedz("RedimoDomovZavlahaPreco") == "Polievanie niekto zastavil."
    assert h.povedz("RedimoDomovZavlahaZastav") == "Závlaha nebežala."


def test_zastavenie_pocas_otvarania_plati_aj_ked_sa_ventil_otvori_neskor():
    h = Zahrada(zapnute=(1,), sluzby={"valve.open_valve": lambda d, e, _: d.naplanuj(20, lambda: d._zmen(e, "open"))})
    polej(h)
    h.cakaj(5)
    h.povedz("RedimoDomovZavlahaZastav")
    h.cakaj(120)
    assert not h.tecie() and h.tieklo() <= 60


# --- zima --------------------------------------------------------------------------------------

def test_v_zime_nepotecie_planom_povelom_ani_frontou():
    h = Zahrada({ZIMA: "on"}, STREDA)
    h.cakaj(600)                                                # čas plánu
    assert polej(h) == "Je zapnutý zimný režim závlahy."
    h.zmen(VYSLEDOK, "2026-07-01|bezi|0")
    h.zmen(FRONTA, "1:10,2:10")                                 # fronta, ktorú by tam nechal starý beh
    h.cakaj(600)
    assert not h.priebeh and h.povedz("RedimoDomovZavlahaKedy") == "Je zapnutý zimný režim závlahy, polievať nebudem."
    n = h.restart(60)
    n.cakaj(600)
    assert not n.priebeh


def test_zapnutie_zimy_pocas_polievania_vodu_zavrie():
    h = Zahrada()
    polej(h)
    h.cakaj(60)
    assert h.povedz("RedimoDomovZavlahaZimaZapni") == "Zimný režim závlahy je zapnutý, vodu nepustím ani na povel."
    h.cakaj(3600)
    assert not h.tecie() and h.tieklo(T) == 60 and h.tieklo(Z) == 0


def pomaly_ventil(d, e, _):
    """Zatvára sa dve sekundy a tesne pred koncom ešte raz ohlási, že je otvorený, ako ukážkový ventil Home Assistanta."""
    d._zmen(e, "closing")
    d.naplanuj(1.9, lambda: d._zmen(e, "open"))
    d.naplanuj(2, lambda: d._zmen(e, "closed"))


def test_vodu_pustenu_v_zime_rukou_zavrie_raz_a_druhy_raz_necha_najviac_hodinu():
    h = Zahrada({ZIMA: "on", "input_boolean.redimo_domov_ticho": "on"}, sluzby={"valve.close_valve": pomaly_ventil})
    h.zmen(T, "open")
    h.cakaj(60)
    pripomienka = "Je zapnutý zimný režim závlahy, vodu zatváram. Keď ju pustíte znova, nechám ju tiecť najviac hodinu."
    assert not h.tecie() and h.spravy() == [pripomienka]
    h.zmen(T, "open")
    h.cakaj(3590)
    assert h.tecie() == [T]
    assert h.spravy() == [pripomienka, "Je zapnutý zimný režim závlahy. Vodu nechávam tiecť, najviac hodinu."]
    h.cakaj(60)
    assert not h.tecie()
    h = Zahrada({ZIMA: "on"})
    pokaz_hlasenia(h)
    h.zmen(T, "open")
    assert not h.tecie()                                        # zatvorenie na hlásenie nečaká
    h.cakaj(60)
    h.zmen(T, "open")
    h.cakaj(600)
    assert h.tecie() == [T]                                     # ani bez hlásenia nezatvára dvakrát po sebe


@pytest.mark.parametrize("dnes, den, mesiac, hned, pred_dalsou", [
    ((2026, 10, 31, 23, 50), "1", "11", "on", (2027, 10, 31)),  # polnoc na 1. novembra
    ((2026, 12, 26, 18, 0), "1", "11", "on", (2027, 10, 31)),   # modul pribudol v zime
    ((2026, 7, 1, 4, 58), "1", "11", "off", (2026, 10, 31)),    # v lete minuloročná zima neplatí
    ((2026, 2, 27, 23, 50), "31", "2", "on", (2027, 2, 27))])   # deň, ktorý mesiac nemá, je jeho posledný
def test_zimny_rezim_sa_zapne_raz_za_rok(dnes, den, mesiac, hned, pred_dalsou):
    h = Zahrada({f"input_number.{M}_zima_den": den, f"input_number.{M}_zima_mesiac": "1"}, datetime(*dnes, tzinfo=timezone.utc))
    h.zmen(f"input_number.{M}_zima_mesiac", mesiac)
    h.cakaj(900)
    assert h.states(ZIMA) == hned
    h.zmen(ZIMA, "off")                                         # kto zimu vypne, má pokoj do ďalšej
    for den_, ma in ((h.teraz + timedelta(days=1), "off"), (h.teraz + timedelta(days=30), "off"),
                     (datetime(*pred_dalsou, tzinfo=timezone.utc), "on")):
        h.teraz = den_.replace(hour=23, minute=59, second=0)
        h.cakaj(120)
        assert h.states(ZIMA) == ma, den_


# --- odpovede, polnoc a zmena času ----------------------------------------------------------------

@pytest.mark.parametrize("teraz, stavy, veta", [
    ((2026, 7, 2, 23, 59), {}, "Najbližšie budem polievať zajtra o piatej, ak nebude pršať."),
    ((2026, 7, 3, 0, 1), {}, "Najbližšie budem polievať dnes o piatej, ak nebude pršať."),
    ((2026, 7, 1, 5, 1), {}, "Najbližšie budem polievať v piatok o piatej, ak nebude pršať."),
    ((2026, 10, 30, 12, 0), {}, "Najbližší termín je v pondelok o piatej. Dovtedy sa zapne zimný režim, polievať nebudem.")])
def test_kedy_sa_bude_polievat(teraz, stavy, veta):
    h = Zahrada({f"input_number.{M}_zima_mesiac": "11", f"input_text.{M}_zima_spracovana": "2025-11-01", **stavy},
                datetime(*teraz, tzinfo=timezone.utc))
    assert h.povedz("RedimoDomovZavlahaKedy") == veta


def test_cez_polnoc_dokonci_a_pri_zmene_casu_nepoleje_dvakrat():
    h = Zahrada({f"input_datetime.{M}_cas": "23:55:00"}, STREDA.replace(hour=23, minute=54))
    h.cakaj(1800)
    assert (h.tieklo(T), h.tieklo(Z)) == (600, 600) and not h.tecie()
    h = Zahrada({f"input_datetime.{M}_cas": "02:30:00", f"input_boolean.{M}_nedela": "on"},
                datetime(2026, 10, 25, 2, 29, tzinfo=timezone.utc))
    h.cakaj(1800)
    h.teraz -= timedelta(hours=1)                               # o tretej sa hodiny vrátia na druhú
    h.cakaj(3000)
    assert (h.tieklo(T), h.tieklo(Z)) == (600, 600)


# --- hlas, žiadosť a strážca -------------------------------------------------------------------

def dom_s_hlasom(monkeypatch, praca, *povolene, stavy=None):
    """Integrácia redimo_domov nad falošným Home Assistantom, skripty modulu bežia v záhrade."""
    from testy import test_ha_straz as ts
    h = Zahrada(stavy, zapnute=(1,))
    balik = p.vypln(h.profil, "zavlaha", ("hlas", "zavlaha"))[0]
    ha = ts.domacnost()
    povodna = ha.services.async_call

    async def volaj(domena, sluzba, data, **k):
        if domena == "script" and sluzba.startswith(M):
            return h.spusti(sluzba, **data)
        return await povodna(domena, sluzba, data, **k)
    ha.services.async_call = volaj
    ha.pridaj(T, "Trávnik", "closed", trieda="water", supported_features=3)
    ha.pridaj(HLAVNY, "Uzáver", "open", trieda="water", supported_features=3)
    ha.pridaj(Z, "Zásuvka pri záhone")
    for eid, s in balik["script"].items():
        ha._komponent("script", "script." + eid, s["alias"], s)
    for a in balik["automation"]:
        ha.automatizacia("automation." + a["id"], a["alias"], a)
    skripty = {f"script.{k}": s for k, s in balik["script"].items()}
    from triedenie import odtlacok
    dane = ts.nastavenie(*povolene, zavlaha=list(OKRUHY), zariadenia=h.profil.urcene_zariadenia(),
                         skripty={s: [odtlacok(s, skripty)] for s in p.nacitane()["zavlaha"].pre_ai})
    ts.beh(monkeypatch, lambda ha_, domov, modul: praca(ha_, domov, modul, h, ts), ha=ha, dane=dane,
           zmeny=None)
    return h


async def povedz_polej(ha, ts, odkial=None, **sloty):
    odpoved = ph.Odpoved()
    await ha.zamery["RedimoDomovZavlahaPolej"].async_handle(ts.SimpleNamespace(
        slots={k: {"value": v} for k, v in sloty.items()}, device_id=odkial, context=ph.Kontext("ucet-hlasu"),
        create_response=lambda: odpoved))
    return odpoved.text


def test_hlas_vodu_pusti_az_po_potvrdeni_clovekom(monkeypatch):
    async def skuska(ha, domov, modul, h, ts):
        assert await povedz_polej(ha, ts, ha.obyvacka, minuty=10) == modul.vybavenie.zi.POSLANA
        h.cakaj(30)
        assert not h.priebeh and ts.ziadosti_v_telefone(ha)[0]["titul"] == "Poliať záhradu: Okruh 1, desať minút?"
        assert "už žiadosť čaká" in await povedz_polej(ha, ts)
        await ts.tukni(ha, ts.znacka(ha))
        assert h.tecie() == [T] and ("obyvacka", "Polejem: Okruh 1, desať minút.") in ha.povedane
        h.cakaj(610)
        assert not h.tecie() and h.tieklo() == 600
        with pytest.raises(ValueError):
            await povedz_polej(ha, ts, minuty=90)
    dom_s_hlasom(monkeypatch, skuska, "ventily")


MENA = {"zavlaha": {"okruhy": [{"entita": T, "tvary": ["predný záhon"]}, {"entita": Z, "tvary": ["sad", "stromy"]}]}}


def s_menami(udaje=None, **k):
    return Zahrada({f"input_text.{M}_okruh_2_nazov": "Záhony"}, udaje_modulov=MappingProxyType(udaje or MENA), **k)


def test_poleje_len_okruh_ktory_clovek_povedal_menom():
    h = s_menami()
    assert h.spusti(M + "_ziadost", okruh="sad", minuty=5) == {"smie": True, "text": "Záhony, päť minút"}
    assert h.spusti(M + "_ziadost", okruh="záhony")["text"] == "Záhony, desať minút"             # aj názov z Home Assistanta
    assert h.spusti(M + "_pusti_vodu", okruh="predný záhon", minuty=2)["text"] == "Polejem: Okruh 1, dve minúty."
    h.cakaj(400)
    assert (h.tieklo(T), h.tieklo(Z)) == (120, 0)


def test_neznamy_a_vypnuty_okruh_sa_nepoleje_a_povie_sa_preco():
    h = s_menami(zapnute=(1,))
    assert h.spusti(M + "_ziadost", okruh="skleník") == {
        "smie": False, "text": "Okruh skleník nepoznám. Mám okruhy Okruh 1 a Záhony."}
    veta = "Okruh Záhony je v nastavení vypnutý, preto ho nepolejem."
    assert h.spusti(M + "_ziadost", okruh="sad") == {"smie": False, "text": veta}
    assert h.spusti(M + "_pusti_vodu", okruh="sad")["text"] == veta
    h.cakaj(60)
    assert not h.priebeh


def test_mena_okruhov_su_vo_vetach_a_ine_veci_dom_nepolieva():
    vety = p.vypln(s_menami().profil, "zavlaha", ("hlas", "zavlaha"))[1]
    tvary = {v if isinstance(v, str) else v["in"] for v in vety["lists"][M + "_okruh"]["values"]}
    assert {"predný záhon", "sad", "stromy"} <= tvary and "kvety" not in tvary
    pytest.importorskip("hassil")
    from hassil.intents import Intents
    from hassil.recognize import recognize_all

    def rozumie(udaje, veta):
        z = Intents.from_dict(p.vypln(s_menami(udaje).profil, "zavlaha", ("hlas", "zavlaha"))[1])
        vysledky = [{k: e.value for k, e in r.entities.items()} for r in recognize_all(veta, z, language="sk")]
        return [v for n, v in enumerate(vysledky) if v not in vysledky[:n]]                       # tá istá vec viac cestami
    assert rozumie(MENA, "polej predný záhon") == [{"okruh": "predný záhon"}]
    assert {"okruh": "sad", "minuty": 10} in rozumie(MENA, "polievaj sad desať minút")
    assert rozumie(MENA, "polej záhradu") == [{}] and not rozumie(MENA, "polej kvety")
    travnik = {"zavlaha": {"okruhy": [{"entita": T, "tvary": ["trávnik"]}]}}                     # potom to nie je celá záhrada
    assert rozumie(travnik, "polej trávnik") == [{"okruh": "trávnik"}] and rozumie(MENA, "polej trávnik") == [{}]


@pytest.mark.parametrize("okruhy", [[{"entita": "valve.vzor_iny", "tvary": ["sad"]}], [{"entita": T, "tvary": "sad"}],
                                    [{"entita": T, "tvary": ["sad"]}, {"entita": Z, "tvary": ["Sad"]}],
                                    [{"entita": T, "tvary": ["trávnik"]}, {"entita": Z, "tvary": ["travnik"]}]])
def test_chyba_v_menach_okruhov_sa_vypise_slovami(okruhy):
    with pytest.raises(km.ChybaModulu, match="moduly/zavlaha.json opravte okruh"):
        s_menami({"zavlaha": {"okruhy": okruhy}})


def test_okruh_menom_potvrdzuje_clovek_tiez(monkeypatch):
    async def skuska(ha, domov, modul, h, ts):
        assert await povedz_polej(ha, ts, okruh="okruh 1", minuty=3) == modul.vybavenie.zi.POSLANA
        h.cakaj(30)
        assert not h.priebeh and ts.ziadosti_v_telefone(ha)[0]["titul"] == "Poliať záhradu: Okruh 1, tri minúty?"
        await ts.tukni(ha, ts.znacka(ha))
        h.cakaj(300)
        assert (h.tieklo(T), h.tieklo(Z)) == (180, 0)
        assert (await povedz_polej(ha, ts, okruh="skleník")).startswith("Okruh skleník nepoznám.")
    dom_s_hlasom(monkeypatch, skuska, "ventily")


def test_bez_povolenia_v_zime_a_bez_potvrdenia_voda_netecie(monkeypatch):
    async def nepovolene(ha, domov, modul, h, ts):
        assert await povedz_polej(ha, ts) == modul.vybavenie.zi.NEPOVOLENE and not ts.ziadosti_v_telefone(ha)

    async def zima(ha, domov, modul, h, ts):
        assert await povedz_polej(ha, ts) == modul.vybavenie.zi.POSLANA
        h.zmen(ZIMA, "on")                                      # zima prišla medzi žiadosťou a potvrdením
        await ts.tukni(ha, ts.znacka(ha))
        assert await povedz_polej(ha, ts) == "Je zapnutý zimný režim závlahy." and len(ts.ziadosti_v_telefone(ha)) == 1

    async def nikto(ha, domov, modul, h, ts):
        await povedz_polej(ha, ts)
        await ha.posun(60)
        await ts.tukni(ha, ts.znacka(ha))
    for praca, povolene in ((nepovolene, ("zamky",)), (zima, ("ventily",)), (nikto, ("ventily",))):
        h = dom_s_hlasom(monkeypatch, praca, *povolene)
        h.cakaj(60)
        assert not h.priebeh, praca.__name__


def test_strazca_nepusti_vodu_inou_cestou(monkeypatch):
    async def skuska(ha, domov, modul, h, ts):
        zi = modul.vybavenie.zi
        for asistent in ph.ASISTENTI:
            assert not any(ha.pytaj(e, asistent) for e in (T, Z, HLAVNY, f"script.{M}_pusti_vodu", f"script.{M}_zatvor_okruh_1"))
        for co in ("zastav", "kedy", "preco"):
            assert ha.pytaj(f"script.{M}_{co}")
        assert await ts.ai(ha, modul, f"script.{M}_pusti_vodu") == [False] * 3
        assert (await ts.povedz(ha, "otvor", "trávnik")).text == zi.ZAVLAHA
        assert (await ts.povedz(ha, "zatvor", "vodu")).text == "Zatváram: Uzáver."      # okruh závlahy povel domu nezoberie
        ha.stav(T, "open")
        assert (await ts.povedz(ha, "zatvor", "trávnik")).text == "Zatváram: Trávnik."
        await ha.dokonci()
        assert (await domov.stav())["obchadzky"] == [] and not ts.ziadosti_v_telefone(ha)
    dom_s_hlasom(monkeypatch, skuska, "ventily")


def test_povoleny_je_len_zapnuty_okruh_a_oslovenie_je_podla_domu():
    vzor = p.vzor()
    h = Zahrada({f"input_text.{M}_okruh_2_nazov": "Záhony"}, zapnute=(2,),
                asistentka=p.uprav(vzor.asistentka, oslovovanie="tykanie"))
    assert h.spusti(M + "_ziadost") == {"smie": True, "text": "Záhony, desať minút"}
    assert polej(h, 1) == "Polejem: Záhony, jednu minútu."
    assert h.spusti(M + "_ziadost")["text"] == "Už polievam. Ak chceš začať odznova, povedz najprv: zastav závlahu."
    h.cakaj(120)
    assert h.tieklo(T) == 0 and h.tieklo(Z) == 60
    d = p.uprav(vzor, roly={"zavlaha.okruhy": OKRUHY, "zavlaha.hlavny": "switch.vzor_cerpadlo"})
    assert d.urcene_zariadenia() == {Z: "ventily", "switch.vzor_cerpadlo": "ventily"}
