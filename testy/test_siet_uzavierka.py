"""Testy pre jadro/siet/uzavierka.py: reťaz, podpisy, rozdelená sieť, návrat centrály a doklad k vydaniu.

Kľúče sú len na skúšku, čas určujú dni uzávierok. `Siet` nižšie používa aj test_vydanie.py.
"""

import copy
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from test_siet_zapis import hexa, kod, par, sol, telo, zapis_uzla

from siet import preukaz as pr
from siet import uzavierka as uz
from siet import zapis
from siet.zapis import ChybaSiete

HLAVNY = par("hlavny").jwk["x"]
STVORICE = [[sol(m), kod(m), i + 1, hexa("koniec " + m)] for i, m in enumerate("abc")]


def poverenie(seria=1, od=0, kluc="pracovny", stare_plati=True):
    return pr.poverenie(par("hlavny"), uzol=kod("centrala"), pracovny=par(kluc).jwk["x"], seria=seria,
                        od_uzavierky=od, stare_plati=stare_plati)


def den(n):
    """n-tý deň skúšky, nultý je deň poslednej uzávierky centrály."""
    return (date(2028, 1, 1) + timedelta(days=n)).isoformat()


def cas(n, hodina=0):
    return datetime(2028, 1, 1, hodina, tzinfo=timezone.utc) + timedelta(days=n)


def dovod(volanie, *args, **kw):
    """Dôvod odmietnutia alebo None."""
    try:
        volanie(*args, **kw)
    except ChybaSiete as e:
        return e.dovod
    return None


class Siet:
    """Jedna reťaz. Člen `i` má v týždni `t` vlastný kľúč."""

    def __init__(self, clenov=5, poverenia=None):
        self.poverenia, self.clenov = poverenia or [poverenie()], clenov
        self.retaz = [uz.over_prvu(self.podpisana(uz.vytvor(None, **self.obsah("centrala", 0, 1), rada=self.kluce(0)),
                                                  ["pracovny"]), self.poverenia)]

    def kopia(self):
        s = copy.copy(self)
        s.retaz = list(self.retaz)
        return s

    @staticmethod
    def obsah(vydal, n, seria=0):
        return dict(den=den(n), vydal=vydal, seria=seria, stvorice=STVORICE, hodnotenie=hexa("hodnotenie"),
                    verzia_hodnotenia=1, sol=sol("uzavierka"))

    def mena(self, tyzden):
        return [f"tyzden{tyzden}-{i}" for i in range(self.clenov)]

    def kluce(self, tyzden):
        return [par(m).jwk["x"] for m in self.mena(tyzden)]

    @staticmethod
    def podpisana(t, mena):
        return uz.pridaj_podpisy(t, [uz.podpis(t, par(m)) for m in mena])

    def navrhni(self, vydal, n, podpisali, tyzden=0, seria=0, **zmeny):
        """Uzávierka po konci reťaze, nepridaná. `podpisali` sú mená kľúčov."""
        t = uz.vytvor(self.retaz[-1], **{**self.obsah(vydal, n, seria), "rada": self.kluce(tyzden), **zmeny})
        return self.podpisana(t, podpisali)

    def pridaj(self, t, **kw):
        self.retaz.append(uz.over_dalsiu(self.retaz[-1], t, self.poverenia, **kw))
        return self.retaz[-1]

    def rada(self, n, podpisov=None, tyzden=0, podpisuje=None, **zmeny):
        """Uzávierka rady v deň `n`, podpísaná prvými `podpisov` členmi týždňa `podpisuje`."""
        podpisali = self.mena(tyzden if podpisuje is None else podpisuje)[:podpisov or self.clenov]
        return self.pridaj(self.navrhni("rada", n, podpisali, tyzden, **zmeny))

    def centrala(self, n, tyzden=0, kluc="pracovny", seria=1, **zmeny):
        return self.pridaj(self.navrhni("centrala", n, [kluc], tyzden, seria, **zmeny))

    def dni_rady(self, od, po, **kw):
        for n in range(od, po + 1):
            self.rada(n, **kw)

    def tela(self):
        return [c.telo for c in self.retaz]


def tep(n, uzavierka, hodina=10):
    return zapis.tep(par("centrala-sietovy"), uzol=kod("centrala"), verzia="2028.1.0", uzavierka=uzavierka,
                     cas=cas(n, hodina).strftime("%Y-%m-%dT%H:00:00Z"))


# --- reťaz --------------------------------------------------------------------------------------------------


def test_styridsat_dni_bez_centraly_sa_da_overit_aj_po_rokoch():
    s = Siet()
    for n in range(1, 41):
        tyzden = (n - 1) // 8
        s.rada(n, podpisov=3, tyzden=n // 8, podpisuje=tyzden)     # každý ôsmy deň nové kľúče podpíšu doterajšie
    s.centrala(41, tyzden=5)
    tela = json.loads(json.dumps(s.tela()))
    r = uz.over_retaz(tela, uz.over_poverenia(s.poverenia, HLAVNY))
    assert [c.telo["epocha"] for c in (r[0], r[1], r[40], r[41])] == [0, 1, 1, 2]
    assert [c.ticho_dni for c in (r[0], r[1], r[40], r[41])] == [0, 1, 40, 0]
    text = json.dumps(tela)
    assert not any(kod(m) in text for m in "abc") and not any(par(f"{m}-podpisovy").kid in text for m in "abc")


@pytest.mark.parametrize("clenov, treba", [(2, None), (3, 2), (5, 3), (8, 5), (20, 11), (33, 17)])
def test_uzavierku_podpise_viac_nez_polovica(clenov, treba):
    s = Siet(clenov)
    t = s.navrhni("rada", 1, s.mena(0)[:(treba or clenov + 1) - 1] + ["cudzi"])
    assert dovod(s.pridaj, t) == "vacsina"
    if treba:
        assert len(s.pridaj(uz.pridaj_podpisy(t, [uz.podpis(t, par(s.mena(0)[treba - 1]))])).podpisali) == treba


def test_ten_isty_podpis_dvakrat_je_jeden():
    s = Siet(3)
    t = s.navrhni("rada", 1, s.mena(0)[:1])
    assert dovod(s.pridaj, {**t, "podpisy": t["podpisy"] * 2}) == "vacsina"
    assert len(uz.pridaj_podpisy(t, t["podpisy"])["podpisy"]) == 1


@pytest.mark.parametrize("ocakavany, zmeny", [
    ("epocha", {"epocha": 0}), ("epocha", {"epocha": 2}), ("retaz", {"cislo": 3}), ("retaz", {"predosla": hexa("ina")}),
    ("retaz", {"den": den(0)}), ("pravidla", {"verzia_hodnotenia": 2}), ("tvar", {"koren": "x"}),
    ("zlozenie", {"rada": "tyzden1"})])
def test_rada_nesmie_porusit_retaz(ocakavany, zmeny):
    s = Siet()
    if "rada" in zmeny:
        zmeny = {"rada": sorted(s.kluce(1))}
    t = {**s.navrhni("rada", 1, []), **zmeny}
    if ocakavany != "tvar":
        t = s.podpisana(t, s.mena(0))
    assert dovod(s.pridaj, t) == ocakavany


def test_rada_vyda_jednu_uzavierku_denne():
    """Inak by si pár hodín ticha premenila na tridsať dní."""
    s = Siet()
    s.rada(1)
    assert dovod(s.rada, 1) == "retaz"


def test_radu_meni_len_doterajsia_rada_po_siedmich_dnoch_a_s_novymi_klucmi():
    s = Siet()
    s.dni_rady(1, 6)
    skoro, vcas = s.kopia(), s.kopia()
    skoro.retaz = skoro.retaz[:-1]
    assert dovod(skoro.rada, 6, tyzden=1, podpisuje=0) == "zlozenie"
    assert dovod(vcas.rada, 7, tyzden=1, podpisuje=1) == "vacsina"             # nová rada sa sama nevymenuje
    for zla in (s.kluce(1)[:2], s.kluce(1)[:3] + s.kluce(0)[:1]):               # primalá; starý týždenný kľúč
        assert dovod(vcas.rada, 7, rada=zla) == "zlozenie"
    assert vcas.rada(7, tyzden=1, podpisuje=0).rada_od == den(7)
    assert dovod(vcas.rada, 8, tyzden=1, podpisuje=0) == "vacsina"              # starý týždeň už nepodpisuje


def test_zmeneny_obsah_cudzi_kluc_a_zaciatok_radou_neprejdu():
    s = Siet()
    t = s.navrhni("rada", 1, s.mena(0))
    assert dovod(s.pridaj, {**t, "listov": 2}) == "vacsina"
    assert dovod(s.centrala, 1, kluc="cudzi") == "podpis"
    assert dovod(uz.over_retaz, [t], s.poverenia) == "retaz" and dovod(uz.over_retaz, [], s.poverenia) == "retaz"
    assert dovod(uz.over_poverenia, [poverenie()], par("cudzi").jwk["x"]) == "podpis"
    assert dovod(uz.over_poverenia, [poverenie(), poverenie(kluc="iny")], HLAVNY) == "seria"
    zle = {**t, "rada": sorted(t["rada"], reverse=True)}
    assert dovod(s.pridaj, s.podpisana({**zle, "podpisy": []}, s.mena(0))) == "tvar"      # poradie by prezradilo hodnotenie


def test_clen_podpise_len_to_co_vyslo_aj_jemu():
    s = Siet()
    t = s.navrhni("rada", 1, [])
    assert uz.rozdiely(t, {**s.navrhni("rada", 1, s.mena(0)), "sol": sol("moja")}) == []
    assert uz.rozdiely(t, {**t, "hodnotenie": hexa("ine"), "listov": 9}) == ["hodnotenie", "listov"]


def test_vysledok_plati_az_po_24_hodinach():
    t = Siet().retaz[0].telo
    assert not uz.konecna(t, cas(2) - timedelta(seconds=1)) and uz.konecna(t, cas(2))


def test_navrhovatelia_sa_striedaju_a_pokracuju_v_rozrobenom():
    s = Siet()
    poradie = [uz.navrhovatel(s.kluce(0), 7, timedelta(hours=h)) for h in (0, 1, 2, 4, 6, 8, 10)]
    assert poradie[0] == poradie[1] == poradie[6] and len(set(poradie)) == 5
    assert uz.navrhovatel(s.kluce(0), 8, timedelta(0)) == poradie[2]
    a, b = (s.navrhni("rada", 1, s.mena(0)[:k], sol=sol(str(k))) for k in (2, 1))
    assert uz.pokracuj([b, a]) == uz.pokracuj([a, b]) == a and uz.pokracuj([]) is None


# --- jeden podpis na jedno číslo ----------------------------------------------------------------------------------


def test_podpisovac_podpise_jedno_cislo_raz_aj_po_restarte(tmp_path):
    s, p = Siet(), uz.Podpisovac(tmp_path / "stav")
    k = p.novy_kluc()
    a, b = s.navrhni("rada", 1, []), s.navrhni("rada", 1, [], sol=sol("ina"))
    prvy = p.podpis(a, k)
    p = uz.Podpisovac(tmp_path / "stav")
    assert p.podpis(a, k) == prvy and dovod(p.podpis, b, k) == "cislo"
    assert dovod(p.podpis, b, p.novy_kluc()) == "cislo"                         # ani iným týždenným kľúčom
    s.rada(1)
    s.rada(2)
    p.podpis(s.navrhni("rada", 3, []), k)
    assert dovod(p.podpis, {**a, "cislo": 3}, k) == "cislo"                     # nižšie, vynechané číslo
    assert dovod(p.podpis, s.navrhni("centrala", 4, [], seria=1), k) == "vydal"
    assert (tmp_path / "stav").stat().st_mode & 0o777 == 0o600


def test_najprv_zapisat_potom_podpisat(tmp_path, monkeypatch):
    s, p = Siet(), uz.Podpisovac(tmp_path / "stav")
    k, a = p.novy_kluc(), s.navrhni("rada", 1, [])

    def vypadok(*_):
        raise OSError("výpadok prúdu")
    monkeypatch.setattr(uz.zapis, "podpis", vypadok)
    with pytest.raises(OSError):
        p.podpis(a, k)
    monkeypatch.undo()
    p = uz.Podpisovac(tmp_path / "stav")
    assert dovod(p.podpis, s.navrhni("rada", 1, [], sol=sol("ina")), k) == "cislo"
    assert p.podpisana(2) == a and p.podpis(p.podpisana(2), k)["kid"] == zapis.kid(k) and p.podpisana(3) is None


def test_stary_tyzdenny_kluc_sa_zabudne(tmp_path):
    p = uz.Podpisovac(tmp_path / "stav")
    stary, novy = p.novy_kluc(), p.novy_kluc()
    p.zabudni_kluce(okrem=[novy])
    assert dovod(p.par, stary) == "kluc" and p.par(novy).jwk["x"] == novy


# --- dvojitý podpis ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("clenov, podpisov, plati", [(33, 17, False), (33, 18, True), (5, 3, False), (5, 4, True)])
def test_dvojity_podpis_rusi_oba(clenov, podpisov, plati):
    """Najviac jedna z dvoch uzávierok môže mať väčšinu. Keď ju dvojitým podpisom stratí, neplatí žiadna."""
    s = Siet(clenov)
    a = s.navrhni("rada", 1, s.mena(0)[:podpisov])
    b = s.navrhni("rada", 1, s.mena(0)[podpisov - 1:], sol=sol("ina"))
    dokazy = uz.dvojity_podpis(a, b, s.kluce(0))
    assert [d["kluc"] for d in dokazy] == [par(s.mena(0)[podpisov - 1]).jwk["x"]] == [
        d["kluc"] for d in uz.dvojity_podpis(b, a, s.kluce(0))]
    dvojite = frozenset(map(uz.over_dvojity, dokazy))
    assert dovod(s.kopia().pridaj, a) is None
    assert (dovod(s.kopia().pridaj, a, dvojite=dvojite) is None) == plati
    assert dovod(s.kopia().pridaj, b, dvojite=dvojite) == "vacsina"
    assert "uzol-" not in json.dumps(dokazy)


def test_podvrhnuty_dokaz_o_dvojitom_podpise_neprejde():
    s = Siet()
    a, b = (s.navrhni("rada", 1, s.mena(0)[:3], sol=sol(x)) for x in "ab")
    d = uz.dvojity_podpis(a, b, s.kluce(0))[0]
    assert uz.dvojity_podpis(a, a, s.kluce(0)) == [] and dovod(uz.over_dvojity, d) is None
    for zly in ({**d, "b": d["a"]}, {**d, "cislo": 9}, {**d, "kluc": s.kluce(0)[4]},
                {**d, "a": {**d["a"], "id": hexa("vymyslena")}}):
        assert dovod(uz.over_dvojity, zly) == "podpis"
    assert dovod(uz.over_dvojity, {**d, "uzol": kod("a")}) == "tvar"


# --- rozdelená sieť --------------------------------------------------------------------------------------------------


def vsade_rovnako(a, b, tep_=None):
    """Oba uzly po spojení vyberú to isté, nech porovnávajú v akomkoľvek poradí."""
    (platna, z1), (druha, z2) = uz.vyber(a.retaz, b.retaz, tep_), uz.vyber(b.retaz, a.retaz, tep_)
    assert platna == druha and sorted(map(repr, z1)) == sorted(map(repr, z2))
    return platna, z1


def test_centrala_v_mensej_casti_a_navrat_odovzdavacou_uzavierkou():
    """17 z 33 centrálu nevidí a prevezme, 16 ostalo s ňou. Opačné rozhodnutia sa nestratia."""
    spolu = Siet(33)
    s_centralou, bez = spolu.kopia(), spolu.kopia()
    s_centralou.centrala(1)
    s_centralou.centrala(2)
    navrh = {"hlasovanie": hexa("navrh"), "navrh": hexa("navrh"), "vysledok": "prijate", "za": 17, "proti": 0,
             "vaha_za": 17, "vaha_proti": 0}
    bez.rada(1, podpisov=17)
    bez.rada(2, podpisov=17, hlasovania=[navrh])
    assert dovod(spolu.kopia().rada, 1, podpisov=16) == "vacsina"
    platna, zadrzane = vsade_rovnako(s_centralou, bez)
    assert platna == bez.retaz and len(zadrzane) == 1                            # platí vyššia epocha
    zivy = tep(2, s_centralou.retaz[-1].vrchol)
    assert vsade_rovnako(s_centralou, bez, zivy)[0] == s_centralou.retaz          # kto má tep, prevzatiu neverí
    vratena = bez.kopia()
    vratena.centrala(3, hlasovania=uz.odovzdavacia(bez.retaz, zrusene=[hexa("navrh")], vlastne=[hexa("vlastne")]))
    assert vratena.retaz[-1].telo["epocha"] == 2
    for t in (None, zivy, tep(3, vratena.retaz[-1].vrchol)):
        platna, zadrzane = vsade_rovnako(s_centralou, vratena, t)
        assert platna == vratena.retaz and [c.cislo for c in zadrzane[0]] == [2, 3]
    assert uz.stav_rozhodnuti(vratena.retaz) == {hexa("navrh"): "vetva"}
    assert vratena.retaz[-1].telo["hlasovania"][-1] == {
        "hlasovanie": hexa("vlastne"), "navrh": None, "vysledok": "prijate", **uz.NIC}


def test_centrala_vo_vacsej_casti_mensia_nerozhodne_nic():
    spolu = Siet(33)
    s_centralou = spolu.kopia()
    s_centralou.centrala(1)
    assert dovod(spolu.kopia().rada, 1, podpisov=16) == "vacsina"
    assert vsade_rovnako(s_centralou, spolu) == (s_centralou.retaz, ())


def test_podvrhnute_ticho_uzol_s_tepom_neprijme():
    """Škodlivé relé zahadzuje tep: väčšina rady ho nevidí, ale jeden uzol ho má a pošle ostatným."""
    s = Siet()
    centrala = s.kopia()
    s.dni_rady(1, 3)
    centrala.centrala(1)
    novsi = tep(1, centrala.retaz[-1].vrchol)
    assert uz.vyvracia(s.retaz, novsi) and vsade_rovnako(s, centrala, novsi)[0] == centrala.retaz
    assert uz.vyvracia(s.retaz, tep(1, s.retaz[0].vrchol))                       # žije, len uzávierku ešte nevydala
    assert not uz.vyvracia(s.retaz, tep(0, s.retaz[0].vrchol))                   # tep spred ticha nič nevyvracia
    assert not uz.vyvracia(s.retaz, tep(4, [0, None]))                           # ani tep zo starej zálohy
    assert not uz.vyvracia(s.retaz, tep(4, s.retaz[-1].vrchol))                  # centrála dobehla radu
    assert not uz.vyvracia(s.retaz, None) and not uz.vyvracia(centrala.retaz, novsi)


def test_dve_uzavierky_centraly_sa_zadrzia_a_rozhodne_hlavny_kluc():
    spolu = Siet()
    a, b = spolu.kopia(), spolu.kopia()
    a.centrala(1)
    b.centrala(1, sol=sol("ina"))
    platna, zadrzane = vsade_rovnako(a, b)
    assert platna == spolu.retaz and len(zadrzane) == 2
    dvojite = frozenset(map(uz.over_dvojity, uz.dvojity_podpis(a.tela()[-1], b.tela()[-1], [par("pracovny").jwk["x"]])))
    assert dovod(uz.over_retaz, a.tela(), a.poverenia, dvojite=dvojite) == "podpis"
    c = spolu.kopia()
    c.poverenia = [poverenie(), poverenie(2, od=2, kluc="novy", stare_plati=False)]
    c.centrala(1, kluc="novy", seria=2)
    assert vsade_rovnako(a, c)[0] == c.retaz
    assert dovod(uz.over_retaz, a.tela(), c.poverenia) == "podpis"                # zneužitý kľúč už nevydá nič


def po_volbe(kluc="nastupca", dni=364):
    """Spoločná história po prevzatie radou a časť siete, ktorá si po roku ticha zvolila nástupcu. Ten ešte nič neuzavrel."""
    spolu = Siet()
    spolu.rada(1)
    volba = spolu.kopia()
    volba.rada(dni)
    prijate = {"hlasovanie": hexa("navrh"), "navrh": hexa("navrh"), "vysledok": "prijate", "za": 5, "proti": 0, "vaha_za": 5,
               "vaha_proti": 0}
    volba.rada(dni + 1, hlasovania=[prijate],
               nastupca={"navrh": hexa("navrh"), "uzol": kod(kluc), "pracovny": par(kluc).jwk["x"]})
    return spolu, volba


def test_nastupca_vyhra_nad_povodnou_centralou_ktora_volbu_nevidela():
    """Obe vetvy majú rovnakú epochu a na konci centrálu. Platí tá, ktorú vedie nástupca, nech je ktorákoľvek dlhšia."""
    spolu, s_nastupcom = po_volbe()
    stara = spolu.kopia()
    for n in range(2, 7):
        stara.centrala(n)
    s_nastupcom.centrala(366, kluc="nastupca")
    assert stara.retaz[-1].telo["epocha"] == s_nastupcom.retaz[-1].telo["epocha"] == 2
    platna, zadrzane = vsade_rovnako(stara, s_nastupcom)
    assert platna == s_nastupcom.retaz and zadrzane == (stara.retaz[2:],)        # odložená je celá, nič sa nestratí
    stara.centrala(400)
    s_nastupcom.centrala(400, kluc="nastupca")                                  # kto sa spojí neskôr, rozhodne rovnako
    assert vsade_rovnako(stara, s_nastupcom)[0] == s_nastupcom.retaz


def test_poverenie_hlavnym_klucom_vyhra_aj_nad_nastupcom():
    spolu, s_nastupcom = po_volbe()
    s_nastupcom.centrala(366, kluc="nastupca")
    hlavna = spolu.kopia()
    hlavna.poverenia = [poverenie(), poverenie(2, od=3, kluc="novy")]
    hlavna.centrala(2, kluc="novy", seria=2)                                    # rovnaká epocha, vyššia séria
    assert hlavna.retaz[-1].telo["epocha"] == s_nastupcom.retaz[-1].telo["epocha"]
    assert vsade_rovnako(hlavna, s_nastupcom)[0] == hlavna.retaz


def test_dvaja_zvoleni_nastupcovia_sa_zadrzia():
    """Dve voľby naraz by potrebovali dve väčšiny rady. Keby sa to stalo, domy nehádajú, rozhodne hlavný kľúč."""
    spolu, a = po_volbe()
    b = spolu.kopia()
    b.retaz += po_volbe("iny", 370)[1].retaz[2:]
    a.centrala(372, kluc="nastupca")
    b.centrala(372, kluc="iny")
    platna, zadrzane = vsade_rovnako(a, b)
    assert platna == spolu.retaz and len(zadrzane) == 2


def test_retaze_bez_spolocneho_zaciatku_sa_neporovnavaju():
    a, b = Siet(3), Siet(5)
    assert dovod(uz.vyber, a.retaz, b.retaz) == "retaz"


# --- záložná centrála, záloha, obnova ----------------------------------------------------------------------------------


def test_zalozna_centrala_prevezme_len_s_poverenim_hlavneho_kluca():
    s = Siet()
    s.dni_rady(1, 3)
    assert dovod(s.centrala, 4, kluc="zalozna", seria=2) == "podpis"
    s.poverenia = [poverenie(), poverenie(2, od=5, kluc="zalozna")]
    assert s.centrala(4, kluc="zalozna", seria=2).telo["epocha"] == 2
    assert dovod(s.kopia().centrala, 5) == "podpis"                               # pôvodná už nevydáva
    s.poverenia = [*s.poverenia, poverenie(3, od=6)]
    assert s.centrala(5, seria=3).telo["epocha"] == 3                              # návrat pôvodnej je nová epocha


def test_obnova_hlavnym_klucom_ked_zmizla_centrala_aj_rada():
    s = Siet()
    s.dni_rady(1, 2)
    assert dovod(s.rada, 3, podpisov=2) == "vacsina"
    s.poverenia = [poverenie(), poverenie(2, od=4, kluc="novy", stare_plati=False)]
    assert dovod(s.kopia().centrala, 30) == "podpis"
    s.centrala(30, tyzden=1, kluc="novy", seria=2)
    assert s.rada(31, tyzden=1).ticho_dni == 1                                     # rada z novej uzávierky zas funguje


def test_centrala_zo_starej_zalohy_nepodpise_kym_nedobehne(tmp_path):
    s, vyzva = Siet(), sol("vyzva")
    for n in (1, 2, 3):
        s.centrala(n)
    zaloha = s.kopia()
    zaloha.retaz = s.retaz[:2]
    p = uz.PodpisovacCentraly(tmp_path / "stav", par("pracovny"))
    stara = zaloha.navrhni("centrala", 2, [], seria=1)
    assert dovod(p.podpis, stara) == "stara"

    def odpovede(kolko, c=s.retaz[-1], v=vyzva):
        return [uz.vrchol(par(m), c.vrchol, v) for m in s.mena(0)[:kolko]]
    assert dovod(p.dobehni, zaloha.retaz[-1], vyzva, odpovede(1)) == "stara"
    dalsia = s.navrhni("centrala", 4, [], seria=1)
    for zle in (odpovede(2), odpovede(1) * 3, odpovede(5, v=sol("ina")), odpovede(5, c=zaloha.retaz[-1]), [{}],
                [{**x, "uzavierka": s.retaz[-1].vrchol} for x in odpovede(5, c=zaloha.retaz[-1])]):
        assert dovod(p.dobehni, s.retaz[-1], vyzva, zle) == "vacsina"
        assert dovod(p.podpis, dalsia) == "stara"
    p.dobehni(s.retaz[-1], vyzva, odpovede(3))
    assert dovod(p.podpis, stara) == "retaz"
    s.pridaj(uz.pridaj_podpisy(dalsia, [p.podpis(dalsia)]))
    s.pridaj(uz.pridaj_podpisy(t := s.navrhni("centrala", 5, [], seria=1), [p.podpis(t)]))
    znova = uz.PodpisovacCentraly(tmp_path / "stav", par("pracovny"))
    assert dovod(znova.podpis, s.navrhni("centrala", 6, [], seria=1)) == "stara"    # po každom spustení znova


def test_prvu_uzavierku_siete_centrala_podpise_hned(tmp_path):
    s, p = Siet(), uz.PodpisovacCentraly(tmp_path / "stav", par("pracovny"))
    t = {**s.retaz[0].telo, "podpisy": []}
    assert p.podpis(t) == s.retaz[0].telo["podpisy"][0]
    assert dovod(p.podpis, {**t, "sol": sol("ina")}) == "cislo"


def test_navrat_centraly_ticho_zacina_odznova():
    s = Siet()
    s.dni_rady(1, 20)
    s.centrala(21)
    assert s.retaz[-1].ticho_dni == 0 and s.rada(22).ticho_dni == 1
    assert s.retaz[-1].telo["epocha"] == 3


# --- väzba kľúča na uzol --------------------------------------------------------------------------------------------------


def test_vazbu_podpisu_oba_kluce():
    c = uz.clenstvo(kod("a"), par("a-podpisovy"), par("tyzden0-0"), [5, hexa("u")])
    podpisovy = par("a-podpisovy").jwk["x"]
    assert uz.over_clenstvo(c, podpisovy, [5, hexa("u")])
    cudzi = uz.clenstvo(kod("b"), par("b-podpisovy"), par("b-tyzden"), [5, hexa("u")])
    assert not uz.over_clenstvo({**cudzi, "tyzdenny": c["tyzdenny"]}, par("b-podpisovy").jwk["x"], [5, hexa("u")])
    assert not uz.over_clenstvo(c, par("b-podpisovy").jwk["x"], [5, hexa("u")])
    assert not uz.over_clenstvo(c, podpisovy, [6, hexa("u")]) and not uz.over_clenstvo({**c, "x": 1}, podpisovy, [5, hexa("u")])
    assert not uz.vazba_uplynula(den(0), den(29)) and uz.vazba_uplynula(den(0), den(30))


# --- rozhodnutie rady a doklad k vydaniu --------------------------------------------------------------------------------------


def doklad(ticho=30, clenov=5, za=None, proti=0, podpisov=None, hlasuje_sa=3, bezpecnostny=False, navrh=None, **polozka):
    """(sieť, doklad), v ktorom rada v deň `ticho` prijala vydanie. `hlasuje_sa` sú dni od otvorenia."""
    s = Siet(clenov)
    vacsina = clenov // 2 + 1
    s.dni_rady(1, ticho - 1, podpisov=vacsina)
    t = telo("navrh", **{"vec": "vydanie", "odtlacok": hexa("supis"), "bezpecnostny": bezpecnostny, **(navrh or {})})
    h = zapis_uzla("a", "navrh", t, uzavierka=s.retaz[ticho - hlasuje_sa].vrchol)
    i = zapis.id_zapisu(h)
    s.rada(ticho, podpisov=podpisov or vacsina, hlasovania=[{
        "hlasovanie": i, "navrh": i, "vysledok": "prijate", "za": za or vacsina, "proti": proti, "vaha_za": 9000,
        "vaha_proti": 100, **polozka}])
    return s, {"v": 1, "poverenia": s.poverenia, "uzavierky": s.tela(), "navrh": i,
               "navrhy": [{"hlavicka": h, "telo": t}]}


def stav(s, **zmeny):
    return {"uzavierka": s.retaz[-1].vrchol, "tep": None, "dvojite": [], **zmeny}


def over(s, d, kedy=40, **zmeny):
    return uz.over_balik(d, HLAVNY, stav(s, **zmeny), cas(kedy))


def test_rozhodnutie_rady_sa_overi_len_z_hlavneho_kluca():
    s, d = doklad()
    r = over(s, json.loads(json.dumps(d)))
    assert (r.ticho_dni, r.za, r.clenov, r.na_zaklad, r.navrh["odtlacok"]) == (30, 3, 5, False, hexa("supis"))


@pytest.mark.parametrize("ocakavany, zmeny", [
    ("ticho", {"ticho": 29}), ("ticho", {"ticho": 13, "bezpecnostny": True}), (None, {"ticho": 14, "bezpecnostny": True}),
    ("lehota", {"hlasuje_sa": 2}), (None, {"ticho": 14, "bezpecnostny": True, "hlasuje_sa": 1}),
    ("vacsina", {"za": 2}), ("vacsina", {"proti": 3}), ("vacsina", {"vaha_proti": 9000}),
    ("neprijate", {"vysledok": "odporucane"}), ("navrh", {"navrh": {"hlasovanie": hexa("ine")}})])
def test_rozhodnutie_potrebuje_ticho_lehotu_aj_vacsinu(ocakavany, zmeny):
    s, d = doklad(**zmeny)
    assert dovod(over, s, d) == ocakavany


@pytest.mark.parametrize("za, podpisov, na_zaklad", [(23, 23, True), (22, 23, False), (23, 22, False), (17, 17, False)])
def test_pevny_zaklad_chce_dve_tretiny_hlasov_aj_podpisov(za, podpisov, na_zaklad):
    s, d = doklad(ticho=14, clenov=33, za=za, podpisov=podpisov, bezpecnostny=True)
    assert over(s, d).na_zaklad is na_zaklad


def test_doklad_bez_znalosti_siete_alebo_s_inou_retazou_neprejde():
    s, d = doklad()
    assert dovod(uz.over_balik, d, HLAVNY, None, cas(40)) == "stav"
    assert dovod(over, s, d, uzavierka=[31, hexa("ina")]) == "retaz"               # staré ukradnuté kľúče nestačia
    assert dovod(over, s, d, kedy=31) == "skoro" and dovod(over, s, d, kedy=32) is None
    assert dovod(over, s, d, kedy=20) == "hodiny"
    assert dovod(uz.over_balik, d, par("cudzi").jwk["x"], stav(s), cas(40)) == "podpis"
    assert dovod(over, s, {**d, "navyse": 1}) == "tvar"
    assert dovod(over, s, {**d, "uzavierky": d["uzavierky"][1:]}) == "retaz"
    iny = telo("navrh", vec="vydanie", odtlacok=hexa("iny supis"))
    assert dovod(over, s, {**d, "navrhy": [{**d["navrhy"][0], "telo": iny}]}) == "navrh"
    assert dovod(over, s, {**d, "navrhy": [{"hlavicka": {"cislo": 1.5}, "telo": iny}]}) == "tvar"


def test_doklad_a_tep_centraly():
    s, d = doklad()
    assert dovod(over, s, d, tep=tep(0, s.retaz[0].vrchol)) is None
    assert dovod(over, s, d, tep=tep(5, [1, s.retaz[0].id])) == "ticho"            # centrála v tom čase žila
    assert dovod(over, s, d, tep=tep(20, s.retaz[15].vrchol)) == "ticho"           # ozvala sa skôr, než rada rozhodla
    assert dovod(over, s, d, tep=tep(35, s.retaz[-1].vrchol)) is None              # vrátila sa až potom


def test_doklad_s_dvojitym_podpisom_strati_vacsinu():
    s, d = doklad()
    pred = s.kopia()
    pred.retaz = s.retaz[:-1]
    druha = pred.navrhni("rada", 30, s.mena(0)[2:], sol=sol("ina"))
    dokazy = uz.dvojity_podpis(s.tela()[-1], druha, s.kluce(0))
    assert len(dokazy) == 1 and dovod(over, s, d, dvojite=dokazy) == "vacsina"


@pytest.mark.parametrize("volba, ocakavany, stav_", [
    ("potvrdene", None, "potvrdene"), ("zrusene", "zrusene", "vetva"), (None, None, "plati")])
def test_vratena_centrala_rozhodnutie_potvrdi_alebo_zrusi(volba, ocakavany, stav_):
    s, d = doklad()
    s.centrala(31, hlasovania=uz.odovzdavacia(s.retaz, **({volba: [d["navrh"]]} if volba else {})))
    assert uz.stav_rozhodnuti(s.retaz) == {d["navrh"]: stav_}
    assert dovod(over, s, {**d, "uzavierky": s.tela()}) == ocakavany


def test_odovzdat_sa_da_len_to_co_rada_prijala():
    s, d = doklad()
    assert dovod(uz.odovzdavacia, s.retaz, zrusene=[hexa("nezname")]) == "neprijate"
    assert dovod(uz.odovzdavacia, s.retaz, zrusene=[d["navrh"]], potvrdene=[d["navrh"]]) == "neprijate"
