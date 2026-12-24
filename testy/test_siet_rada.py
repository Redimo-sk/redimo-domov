"""Testy pre jadro/siet/rada.py: zloženie, potrebné počty, hlasovanie a prevzatie. Uzly a kľúče sú vymyslené."""

import random
from datetime import datetime, timedelta, timezone

import pytest

from test_siet_zapis import hexa, kod, par, telo

from siet import hodnotenie as ho
from siet import rada as ra
from siet.zapis import ChybaSiete

DEN = "2028-03-10"
POSLEDNA = [420, hexa("posledna")]


def uzol(meno, hodnotenie=500, cinnych=20, **zmeny):
    return ho.Uzol(**{**dict(kod=kod(meno), doveryhodnost=0, spolahlivost=0, prinos=0, vek=0, hodnotenie=hodnotenie,
                             uroven="overeny", vaha=1000, cinnych=cinnych, od="2027-01-01", bez_hodnotenia=False,
                             preveruje_sa=(), body=()), **zmeny})


def tepy(dni=range(7), uzavierka=POSLEDNA):
    od = datetime.fromisoformat(DEN)
    return [{"cas": (od - timedelta(days=d)).strftime("%Y-%m-%dT09:00:00Z"),
             "uzavierka": uzavierka if d == min(dni) else [1, hexa("stara")]} for d in dni]


def zloz(uzly, vek_siete=30, zle_tepy=None, preukazy=None, **kw):
    p = {u.kod: {"rada": True, "hlas": True} for u in uzly}
    return ra.zloz(uzly, {**p, **(preukazy or {})}, {**{u.kod: tepy() for u in uzly}, **(zle_tepy or {})}, den=DEN,
                   uzavierka=POSLEDNA, vek_siete=vek_siete, **kw)


# --- počty -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("clenov, odporucanie, vacsina, zaklad", [
    (2, None, None, None), (3, 3, 2, 3), (5, 3, 3, 4), (8, 4, 5, 6), (20, 8, 11, 14), (33, 13, 17, 23)])
def test_potrebne_pocty(clenov, odporucanie, vacsina, zaklad):
    assert (ra.treba_odporucanie(clenov), ra.treba(clenov), ra.treba(clenov, True)) == (odporucanie, vacsina, zaklad)
    assert not ra.ma_vacsinu((vacsina or 3) - 1, clenov) and not ra.ma_vacsinu((zaklad or 3) - 1, clenov, True)


# --- zloženie ------------------------------------------------------------------------------------------------


def test_v_rade_je_33_najlepsich_a_mladi_najviac_tretina():
    mladi = [uzol(f"m{i}", 900 - i, cinnych=11) for i in range(40)]
    stari = [uzol(f"s{i}", 400 - i, cinnych=12) for i in range(40)]
    uzly = mladi + stari
    random.Random(1).shuffle(uzly)
    rada = zloz(uzly)
    assert rada == [u.kod for u in mladi[:11] + stari[:22]]
    assert len(set(rada) & {u.kod for u in mladi}) < ra.treba_odporucanie(33)       # sami nič ani neodporučia


@pytest.mark.parametrize("starsich, mladych, clenov", [(5, 50, 7), (23, 2, 25), (2, 50, 3), (0, 50, 0), (40, 0, 33)])
def test_ked_starsich_nie_je_dost_rada_je_mensia(starsich, mladych, clenov):
    uzly = [uzol(f"m{i}", 900, cinnych=3) for i in range(mladych)] + [uzol(f"s{i}", 300) for i in range(starsich)]
    rada = zloz(uzly)
    assert len(rada) == clenov
    assert 3 * len(set(rada) & {u.kod for u in uzly[:mladych]}) <= clenov


def test_v_mladej_sieti_je_starsi_kto_je_cinny_od_zaciatku():
    uzly = [uzol(f"z{i}", cinnych=4) for i in range(6)] + [uzol(f"m{i}", 900, cinnych=1) for i in range(20)]
    assert len(zloz(uzly, vek_siete=4)) == 9 and len(zloz(uzly, vek_siete=5)) == 0


def test_do_rady_nejde_kto_nie_je_sposobily_alebo_dostupny():
    mena = ["dobry", "bez_rady", "bez_hlasu", "bez_hodnotenia", "nula", "pozastaveny", "tichy", "zaostava", "centrala"]
    uzly = [uzol(m, bez_hodnotenia=m == "bez_hodnotenia", hodnotenie=0 if m == "nula" else 500) for m in mena]
    rada = zloz(uzly, centrala=kod("centrala"), preukazy={
        kod("bez_rady"): {"rada": False, "hlas": True}, kod("bez_hlasu"): {"rada": True, "hlas": False},
        kod("pozastaveny"): None}, zle_tepy={kod("tichy"): tepy(range(5)), kod("zaostava"): tepy(uzavierka=[419, hexa("x")])})
    assert rada == [kod("dobry")]


def test_dostupnost_znesie_jeden_vypadok():
    assert ra.dostupny(tepy([0, 1, 2, 4, 5, 6]), DEN, POSLEDNA) and ra.dostupny(tepy(range(1, 7)), DEN, POSLEDNA)
    assert not ra.dostupny(tepy([0, 1, 2, 4, 5]), DEN, POSLEDNA)
    assert not ra.dostupny(tepy([0, 1, 2, 3, 4, 7, 8]), DEN, POSLEDNA) and not ra.dostupny([], DEN, POSLEDNA)
    assert not ra.dostupny(tepy([0]) * 7, DEN, POSLEDNA)


# --- čo rada smie ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("vec, od_dna, kw", [
    ("poznatok", 1, {}), ("rele", 1, {}), ("pozastavenie", 14, {}), ("riesenie", 30, {}), ("vydanie", 30, {}),
    ("vetva", 30, {}), ("preukaz", 30, {}), ("centrala", 365, {}), ("vydanie", 14, {"bezpecnostny": True}),
    ("riesenie", 14, {"bezpecnostny": True}), ("vydanie", 14, {"bezpecnostny": True, "zaklad": True}),
    ("preukaz", 30, {"bezpecnostny": True})])
def test_co_smie_podla_dlzky_ticha(vec, od_dna, kw):
    assert not ra.smie(vec, od_dna - 1, **kw) and ra.smie(vec, od_dna, **kw) and not ra.smie(vec, 0, **kw)


def test_co_nesmie_nikdy():
    assert not ra.smie("vydanie", 9999, zaklad=True)            # nová funkcia v pevnom základe
    assert not ra.smie("pravidla", 9999) and not ra.smie("prevzatie", 9999)


# --- hlasovanie -----------------------------------------------------------------------------------------------------

U = hexa("uzavierka")


class Hlasovanie:
    def __init__(self, clenov=33, vahy=None):
        self.mena = [f"clen{i}" for i in range(clenov)]
        self.clenovia = {kod(m): (vahy or {}).get(m, 1000) for m in self.mena}
        self.navrhy, self.hlasy = {}, []

    def navrh(self, meno="A", prvy=None, kto="clen0", **zmeny):
        self.navrhy[hexa(meno)] = (kod(kto), telo("navrh", hlasovanie=prvy and hexa(prvy), **zmeny))
        return self

    def hlasuj(self, mena, navrh="A", hlas="ano", v="A", **zmeny):
        for m in mena:
            t = telo("hlas", hlasovanie=hexa(v), navrh=hexa(navrh), uzavierka=U, hlas=hlas,
                     dovod=None if hlas == "ano" else "chyba")
            self.hlasy.append((hexa(f"hlas {len(self.hlasy)}"), kod(m), {**t, **zmeny}))
        return self

    def vysledok(self, ticho_dni=40, zaklad=(), v="A"):
        r = ra.vyhodnot(hexa(v), self.navrhy, self.hlasy, clenovia=self.clenovia, uzavierka=U, ticho_dni=ticho_dni,
                        zaklad={hexa(z) for z in zaklad})
        return {m: next(x for x in r if x.navrh == hexa(m)) for m in "AB" if hexa(m) in {x.navrh for x in r}}


@pytest.mark.parametrize("clenov, za, vysledok", [
    (33, 17, "prijate"), (33, 16, "odporucane"), (33, 13, "odporucane"), (33, 12, "neprijate"),
    (20, 11, "prijate"), (20, 10, "odporucane"), (20, 7, "neprijate"), (8, 5, "prijate"), (8, 4, "odporucane"),
    (8, 3, "neprijate"), (5, 3, "prijate"), (5, 2, "neprijate"), (3, 2, "prijate"), (3, 1, "neprijate"),
    (2, 2, "neprijate")])
def test_hranice_podla_velkosti_rady(clenov, za, vysledok):
    h = Hlasovanie(clenov).navrh()
    assert h.hlasuj(h.mena[:za]).vysledok()["A"].vysledok == vysledok


@pytest.mark.parametrize("za, vysledok", [(23, "prijate"), (22, "odporucane")])
def test_pevny_zaklad_potrebuje_viac_nez_dve_tretiny(za, vysledok):
    h = Hlasovanie().navrh(bezpecnostny=True)
    assert h.hlasuj(h.mena[:za]).vysledok(ticho_dni=14, zaklad="A")["A"].vysledok == vysledok


def test_dve_skupiny_po_trinast_maju_dve_vetvy_a_do_hlavnej_nejde_nic():
    h = Hlasovanie().navrh("A").navrh("B", prvy="A", kto="clen20")
    v = h.hlasuj(h.mena[:13], "A").hlasuj(h.mena[20:], "B").vysledok()
    assert (v["A"].vysledok, v["B"].vysledok) == ("odporucane", "odporucane")
    assert v["B"].polozka(hexa("A")) == {"hlasovanie": hexa("A"), "navrh": hexa("B"), "vysledok": "odporucane",
                                         "za": 13, "proti": 0, "vaha_za": 13000, "vaha_proti": 0}


def test_z_vylucujucich_sa_navrhov_vyhra_najviac_jeden():
    """Kto podporí oba, porušil jeden lístok a stratí oba hlasy. Dve väčšiny tak nevzniknú."""
    h = Hlasovanie(5).navrh("A").navrh("B", prvy="A")
    v = h.hlasuj(h.mena[:3], "A").hlasuj(h.mena[2:], "B").vysledok()
    assert (len(v["A"].za), len(v["B"].za)) == (2, 2) and {x.vysledok for x in v.values()} == {"neprijate"}
    h.hlasy = [x for x in h.hlasy if x[1] != kod("clen2") or x[2]["navrh"] == hexa("A")]
    assert {m: x.vysledok for m, x in h.vysledok().items()} == {"A": "prijate", "B": "neprijate"}


def test_dvojity_hlas_rusi_oba_ale_opakovany_je_jeden():
    h = Hlasovanie(5).navrh()
    h.hlasuj(h.mena[:3]).hlasuj(h.mena[:3])
    assert h.vysledok()["A"].vysledok == "prijate" and len(h.vysledok()["A"].za) == 3
    h.hlasuj(["clen0"], hlas="nie")
    v = h.vysledok()["A"]
    assert (len(v.za), len(v.proti), v.vysledok) == (2, 0, "neprijate")
    random.Random(1).shuffle(h.hlasy)
    assert h.vysledok()["A"] == v


def test_vaha_proti_zastavi_aj_vacsinu():
    h = Hlasovanie(5, {"clen3": 4000, "clen4": 4000}).navrh()
    h.hlasuj(h.mena[:3]).hlasuj(h.mena[3:], hlas="nie")
    assert h.vysledok()["A"].vysledok == "neprijate"
    h = Hlasovanie(5, {"clen3": 3000}).navrh()
    assert h.hlasuj(h.mena[:3]).hlasuj(["clen3"], hlas="nie").vysledok()["A"].vysledok == "neprijate"   # rovnosť nestačí


def test_cudzi_hlas_iny_navrh_a_ina_uzavierka_sa_nerataju():
    h = Hlasovanie(5).navrh()
    h.hlasuj(h.mena[:2]).hlasuj(["cudzi1", "cudzi2"]).hlasuj(["clen2"], uzavierka=hexa("ina"))
    h.hlasuj(["clen3"], navrh="nezname").hlasuj(["clen4"], v="ine hlasovanie")
    assert len(h.vysledok()["A"].za) == 2
    assert Hlasovanie(5).navrh(kto="cudzi").vysledok() == {}                    # navrhuje len člen rady
    assert Hlasovanie(5).navrh("A").navrh("B", prvy="A").vysledok(v="B") == {}  # hlasovanie otvára prvý návrh


def test_navrat_centraly_uprostred_hlasovania_necha_len_odporucanie():
    h = Hlasovanie().navrh()
    h.hlasuj(h.mena[:30])
    assert h.vysledok(ticho_dni=30)["A"].vysledok == "prijate" and h.vysledok(ticho_dni=0)["A"].vysledok == "odporucane"


def test_stara_skupina_bez_polovice_neprejde_a_s_polovicou_nezmeni_zaklad():
    """Roky poctiví a s najvyššou váhou, časť z nich hlasuje dvakrát."""
    vahy = {f"clen{i}": 5000 for i in range(22)}
    h = Hlasovanie(vahy=vahy).navrh(bezpecnostny=True)
    h.hlasuj(h.mena[:16]).hlasuj(h.mena[:6]).hlasuj(h.mena[:3], hlas="nie")
    assert (len(h.vysledok()["A"].za), h.vysledok()["A"].vysledok) == (13, "odporucane")
    h = Hlasovanie(vahy=vahy).navrh(bezpecnostny=True)
    h.hlasuj(h.mena[:22])
    assert h.vysledok()["A"].vysledok == "prijate" and h.vysledok(zaklad="A")["A"].vysledok == "odporucane"


def test_lehota_hlasovania():
    assert not ra.skoncilo("2028-03-10", "2028-03-12", False) and ra.skoncilo("2028-03-10", "2028-03-13", False)
    assert not ra.skoncilo("2028-03-10", "2028-03-10", True) and ra.skoncilo("2028-03-10", "2028-03-11", True)


def test_jedna_modelova_rodina_je_len_upozornenie():
    clenovia, rodiny = ["a", "b", "c"], {"a": "claude", "b": "claude", "c": "mistral"}
    assert ra.jedna_rodina(["a", "b"], clenovia, rodiny) and not ra.jedna_rodina(["a", "c"], clenovia, rodiny)
    assert not ra.jedna_rodina(["a", "b"], clenovia, {"a": "claude", "b": "claude"})


# --- prevzatie ---------------------------------------------------------------------------------------------------------

TERAZ = datetime(2028, 3, 10, 12, tzinfo=timezone.utc)
TEP = {"cas": "2028-03-09T10:00:00Z", "uzavierka": POSLEDNA}
NOVSI = {"cas": "2028-03-09T11:00:00Z", "uzavierka": POSLEDNA}


def podpise(p=None, **zmeny):
    ra.smie_podpisat_prevzatie(p or ra.prevzatie(POSLEDNA, 5, TEP), **{
        "moj_tep": TEP, "cesty": {"https": False, "rele": False}, "posledny_den": "2028-03-09", "teraz": TERAZ, **zmeny})


@pytest.mark.parametrize("dovod, zmeny", [
    (None, {}), (None, {"moj_tep": None}), ("novsi_tep", {"moj_tep": NOVSI}), ("cesty", {"cesty": {}}),
    ("cesty", {"cesty": {"https": False, "rele": True}}), ("skoro", {"teraz": TERAZ - timedelta(hours=3)}),
    ("skoro", {"p": ra.prevzatie(POSLEDNA, 5, None), "moj_tep": None}),
    (None, {"p": ra.prevzatie(POSLEDNA, 5, None), "moj_tep": None, "posledny_den": "2028-03-08"})])
def test_clen_podpise_len_ked_centralu_sam_nezastihol(dovod, zmeny):
    if dovod is None:
        podpise(**zmeny)
    else:
        with pytest.raises(ChybaSiete) as e:
            podpise(**zmeny)
        assert e.value.dovod == dovod


def test_prevzatie_plati_s_vacsinou_podpisov():
    kluce = [par(f"tyzden-{i}") for i in range(5)]
    rada, p = [k.jwk["x"] for k in kluce], ra.prevzatie(POSLEDNA, 5, TEP)
    for k in (kluce[0], kluce[0], kluce[1], par("cudzi")):
        p = ra.podpis_prevzatia(p, k)
    assert not ra.over_prevzatie(p, POSLEDNA, 4, rada)
    p = ra.podpis_prevzatia(p, kluce[2])
    assert ra.over_prevzatie(p, POSLEDNA, 4, rada)
    assert not ra.over_prevzatie(p, [419, hexa("x")], 4, rada) and not ra.over_prevzatie(p, POSLEDNA, 5, rada)
    assert not ra.over_prevzatie({**p, "tep": None}, POSLEDNA, 4, rada)         # zamlčaný tep podpis zruší
    assert not ra.over_prevzatie({**p, "navyse": 1}, POSLEDNA, 4, rada)
    assert not ra.over_prevzatie(p, POSLEDNA, 4, rada[:2])                       # dvaja nerozhodujú


def test_novsi_tep_prevzatie_vyvrati_a_tep_zo_zalohy_nie():
    p = ra.prevzatie(POSLEDNA, 5, TEP)
    assert ra.centrala_zije(p, NOVSI) and not ra.centrala_zije(p, TEP) and not ra.centrala_zije(p, None)
    assert not ra.centrala_zije(p, {**NOVSI, "uzavierka": [400, hexa("stara")]})
