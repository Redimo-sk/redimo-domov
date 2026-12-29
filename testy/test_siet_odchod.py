"""Dom, ktorý zo siete odišiel, sa to dozvie a vie sa pripojiť znova (docs/SIET.md, Odchod a výmaz).

Centrála a domy si vymieňajú skutočné správy cez jadro/siet/vymena.py, sklady sú skutočné nad SQLite. Odhlásenie na portáli je len
to, že centrála prijme pokyn. Čas je vymyslený, kľúče slúžia len na skúšku.
"""

import asyncio
import json
from datetime import timedelta

import pytest

from test_krok14 import k, sluzba, zapoj  # noqa: F401  (k je fixture)
from test_siet_pero import SPRAVA, podpisovac, posli, s_perom
from test_siet_sklad import odchod
from test_siet_vymena import ZACIATOK, Podpisany, Siet, kluc, ziadost
from test_siet_zapis import kod, par, vydany


from rd import kroky as K
from rd.kroky import k14_siet as k14
from siet import pero as pe
from siet import preukaz as pr
from siet import sluzba_siet as sl
from siet import spojenie as sp
from siet import vymena as vy
from siet.zapis import ChybaSiete, proto


def siet(*mena):
    """Centrála a domy, ktoré sa navzájom poznajú."""
    return Siet(Podpisany("abc"), ("centrala", *mena))


def odhlas(s, meno="a"):
    """Majiteľ dom odhlásil na portáli: centrála prijala pokyn podpísaný svojím kľúčom."""
    c = s.uzly["centrala"]
    assert c.sklad.prijmi_odchod(odchod(meno, "pracovny", podpisal="centrala")).stav == "prijaty"
    c.zmena()


def znacka(meno):
    return pr.znacka(kod(meno), par(f"{meno}-obnovovaci").jwk["x"])


def ziadost_odchodu(p):
    return ziadost("odisiel", v=vy.VERZIA_ODCHODU, preukaz=p)


def otazky(zoznam):
    """Cesta, ktorá zapíše verziu každej otázky na odchod."""
    def cesta(x):
        m = json.loads(x)
        if m["t"] == "odisiel" and "preukaz" in m:
            zoznam.append(m["v"])
        return x
    return cesta


def stary(v):
    """Sused so starším programom: inú verziu správy slušne odmietne, žiadosť `odisiel` nepozná."""
    novy = v.odpovedz

    def odpovedz(kto, bajty):
        if json.loads(bajty).get("v") != vy.VERZIA:
            return proto.canonical(vy.sprava("nie", dovod="verzia"))
        return novy(kto, bajty)
    v.odpovedz = odpovedz


def spoj(s, sluzba_, ja, vypnute=()):
    """Spojenie služby so susedmi zo siete `s` ako skutočné: správa tam, odpoveď späť. Vráti, koho volala."""
    mena, volania = {kluc(m): m for m in s.uzly}, []

    async def rozhovor(kto, oznacenie, zacni, pokusov=2):
        volania.append(kto)
        if mena.get(kto) in (None, *vypnute):
            return vy.Priebeh(dovod="nedostupny")
        g = zacni()
        try:
            von = next(g)
            while True:
                dnu = s.uzly[mena[kto]].odpovedz(ja, von)
                if dnu is None:
                    return vy.Priebeh(dovod="prerusene")
                von = g.send(dnu)
        except StopIteration as e:
            return e.value
        finally:
            g.close()
    sluzba_.spojenia.rozhovor = rozhovor
    return volania


def teraz(s) -> int:
    return int(s.cas.timestamp())


# --- dom sa o odchode dozvie --------------------------------------------------------------------------------------------


def test_odchod_cez_centralu():
    s = siet("a", "b")
    a, c = s.uzly["a"], s.uzly["centrala"]
    assert not s.hovor("a", "centrala").dovod                     # kým je v sieti, výmena ide ako vždy
    odhlas(s)
    p = s.hovor("a", "centrala")
    assert p.dovod == "odisiel" and a.odisiel["znacka"] == znacka("a")
    assert a.sklad._preukazy(kod("a")) == [] and a.sklad.preukaz(kod("b")) is not None
    assert not a.susedia.umlcanych() and not c.susedia.umlcanych()
    # Pokyn dostane len ten, kto preukaz predloží aj s jeho sieťovým kľúčom.
    preukaz = vydany("a", do="2031-01-01")
    assert json.loads(c.odpovedz(kluc("x"), ziadost_odchodu(preukaz)))["pokyn"] is None
    assert json.loads(c.odpovedz(kluc("a"), ziadost_odchodu(preukaz)))["pokyn"]["znacka"] == znacka("a")
    assert json.loads(c.odpovedz(kluc("b"), ziadost_odchodu(vydany("b", do="2031-01-01"))))["pokyn"] is None


def test_odpisany_preukaz_s_vlastnym_klucom_pokyn_nedostane():
    s = siet("a", "b")
    odhlas(s)
    c, podvrh = s.uzly["centrala"], {**vydany("a", do="2031-01-01"), "sietovy": kluc("x")}
    assert json.loads(c.odpovedz(kluc("x"), ziadost_odchodu(podvrh)))["pokyn"] is None
    assert json.loads(c.odpovedz(kluc("a"), ziadost_odchodu(vydany("a", do="2031-01-01"))))["pokyn"]["znacka"] == znacka("a")


def test_dozvie_sa_od_druheho_domu_ked_centrala_mlci():
    s = siet("a", "b")
    odhlas(s)
    s.hovor("b", "centrala")
    assert s.uzly["b"].sklad.preukaz(kod("a")) is None
    poslane = []
    p = s.hovor("a", "b", lambda x: poslane.append(json.loads(x)) or x)        # s centrálou sa dom vôbec nespojil
    assert p.dovod == "odisiel" and s.uzly["a"].odisiel and s.uzly["a"].sklad._preukazy(kod("a")) == []
    assert [m["t"] for m in poslane if "preukaz" in m] == ["ahoj", "ahoj", "odisiel"]


def klame(pokyn):
    """Sused tvrdí, že dom nepozná, a podstrčí mu pokyn."""
    def cesta(x):
        m = json.loads(x)
        if m["t"] == "ahoj" and "odtlacok" in m:
            return proto.canonical(vy.sprava("nie", dovod="neznamy"))
        if m["t"] == "odisiel" and "pokyn" in m:
            return proto.canonical(vy.sprava("odisiel", pokyn=pokyn))
        return x
    return cesta


@pytest.mark.parametrize("pokyn", (
    lambda: odchod("a", "cudzi"),                                   # obnovovací kľúč domu ho nepodpísal
    lambda: odchod("a", "cudzi", podpisal="centrala"),              # ani kľúč centrály
    lambda: odchod("b"),                                            # platný, ale cudzí
    lambda: pr.odchod(par("a-obnovovaci-stary"), uzol=kod("a"), obnovovaci=par("a-obnovovaci-stary").jwk["x"],
                      uzavierka=1),                                 # starý, z čias iných kľúčov
    lambda: pr.zrusenie(par("a-obnovovaci"), uzol=kod("a"), seria=1, od_uzavierky=1),
), ids=("podpis", "centrala", "cudzi", "stary", "iny_pokyn"))
def test_podvrhnuty_pokyn_nic_neurobi(pokyn):
    s = siet("a", "b")
    a = s.uzly["a"]
    assert s.hovor("a", "b", klame(pokyn())).dovod == "odmietol"
    assert a.odisiel is None and a.sklad.preukaz(kod("a")) is not None and a.sklad.preukaz(kod("b")) is not None
    assert s.uzly["b"].sklad.preukaz(kod("a")) is not None


def test_dom_vypnuty_pocas_odchodu_sa_dozvie_po_zapnuti():
    s = siet("a", "b", "c")
    odhlas(s)
    for _ in range(3):
        s.kolo(bez=("a",))
    s.cas += timedelta(days=3)
    assert all(s.uzly[m].sklad.preukaz(kod("a")) is None for m in ("centrala", "b", "c"))
    assert s.hovor("a", "c").dovod == "odisiel" and s.uzly["a"].odisiel["znacka"] == znacka("a")


def test_starsi_sused_ziadost_nepozna_a_nic_sa_nezastavi():
    s = siet("a", "b", "c")
    odhlas(s)
    for m in "bc":
        s.hovor(m, "centrala")
    stary(s.uzly["b"])
    a, b, pyta = s.uzly["a"], s.uzly["b"], []
    assert s.hovor("a", "b", otazky(pyta)).dovod == "odmietol" and pyta == [vy.VERZIA_ODCHODU] and a.odisiel is None
    assert not a.susedia.umlcanych() and not b.susedia.umlcanych()
    s.cas += timedelta(minutes=30)
    s.hovor("a", "b", otazky(pyta))
    assert pyta == [vy.VERZIA_ODCHODU]                              # toho istého suseda najviac raz za hodinu
    s.cas += timedelta(minutes=31)
    s.hovor("a", "b", otazky(pyta))
    assert len(pyta) == 2 and not a.susedia.umlcanych() and not b.susedia.umlcanych()
    assert s.hovor("a", "c").dovod == "odisiel" and a.odisiel                # nový sused odpovie
    assert not a.susedia.umlcanych() and not s.uzly["c"].susedia.umlcanych()


# --- po odchode -----------------------------------------------------------------------------------------------------------


def test_po_odchode_sa_siet_neozyva_a_pripoji_sa_len_s_novymi_klucmi(tmp_path):
    s = siet("a", "b")
    a = sluzba(tmp_path, s, sklad=s_perom(s.uzly["a"].sklad))
    volania = spoj(s, a, kluc("a"))
    pe.Pero(a.sklad).napis("sprava", SPRAVA)                       # rozpísaný zápis človeka
    odhlas(s)
    s.hovor("b", "centrala")
    assert asyncio.run(a.kolo()) is None and a.odisiel() == {"den": "2027-01-12"}     # deň, keď sa to dom dozvedel
    stav = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    veta = sl.veta_o_odchode("2027-01-12")
    assert stav["kto_som"] is None and stav["vety"] == [veta] and "12. 1. 2027 dozvedel" in veta and "bin/domov siet pripoj" in veta
    assert [(z.ok, z.co) for z in k14.zistenia_stavu(stav, teraz(s))] == [(True, veta)]
    assert a.sklad._preukazy(kod("a")) == [] and a.sklad.dennik(kod("a")) == []
    assert pe.Pero(a.sklad).cakaju()["na_cloveka"] == 1
    # Sieť sa sama neozve ani po dni a nikomu neodpovie, kontrola to za poruchu nepovažuje.
    volania.clear()
    s.cas += timedelta(days=2)
    assert asyncio.run(a.kolo()) is None and volania == []
    assert a.vymena.odpovedz(kluc("b"), ziadost("ahoj", preukaz=None)) is None
    stav = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert all(z.ok for z in k14.zistenia_stavu(stav, teraz(s)))
    # So starými kľúčmi si preukaz nevypýta, s novými áno.
    with pytest.raises(ChybaSiete) as e:
        pe.Pero(a.sklad).nova_ziadost(kluc("a"))
    assert e.value.dovod == "odisiel"
    pe.Pero(a.sklad).nova_ziadost(kluc("e"))
    # Nový preukaz vydá centrála a dom si ho stiahne ako pri prvom pripojení.
    c = s.uzly["centrala"]
    assert c.sklad.pridaj_preukaz(vydany("e", do="2031-01-01")).stav == "prijaty"
    c.zmena()
    e = sluzba(tmp_path, s, "e", sklad=a.sklad)
    volania_e = spoj(s, e, kluc("e"))
    asyncio.run(e.kolo())
    assert e.vymena.uzol == kod("e") and e.odisiel() is None and volania_e[0] == kluc("centrala")
    assert json.loads((tmp_path / "e.json").read_text(encoding="utf-8"))["kto_som"] == kod("e")
    assert c.sklad.pridaj_preukaz(vydany("a", do="2031-01-01")).dovod == "odisiel"      # starý preukaz už neprijme nikto


def zapnuta(tmp_path, s, **kw):
    """Služba domu „a“, ktorá už vie, kto je."""
    a = sluzba(tmp_path, s, sklad=s_perom(s.uzly["a"].sklad), **kw)
    spoj(s, a, kluc("a"))
    a.zaklad()
    assert a.vymena.uzol == kod("a")
    return a


def test_odchod_je_zapisany_hned_aj_ked_sa_sluzba_potom_zastavi(tmp_path):
    s = siet("a", "b")
    a = zapnuta(tmp_path, s)
    s.uzly["a"] = a.vymena                                          # rozhovor vedie výmena služby, jej kolo však nedobehne
    odhlas(s)
    assert s.hovor("a", "centrala").dovod == "odisiel"
    znova = sluzba(tmp_path, s, sklad=a.sklad)                      # služba sa reštartovala
    znova.zaklad()
    assert znova.odisiel() == {"den": "2027-01-12"} and znova.vymena.uzol is None


def test_vlastny_pokyn_medzi_odchodmi_od_suseda_sa_zapise_rovnako(tmp_path):
    """Sused dom ešte poznal, keď sa ho pýtal, a pokyn medzitým dostal od centrály."""
    s = siet("a", "b")
    a = zapnuta(tmp_path, s)
    g = a.vymena._odchody()
    assert next(g)["t"] == "odchody"
    with pytest.raises(StopIteration):
        g.send({"veci": [odchod("a", "pracovny", podpisal="centrala")], "dalej": None})
    assert a.vymena.odisiel and a.odisiel() == {"den": "2027-01-12"} and a.schranka.daj("ja") is None
    assert a.sklad._preukazy(kod("a")) == []


def test_uzavierka_centraly_so_znackou_domu_sa_zapise_ako_odchod(tmp_path):
    svet = Podpisany("abc")
    s = Siet(svet, ("centrala", "a"))
    a = zapnuta(tmp_path, s)
    telo = svet.uzavierka("2027-01-02", odchody=[znacka("a")])
    assert a.vymena._dalsia_uzavierka(telo) and a.vymena.odisiel["cislo"] == 2
    assert a.odisiel() == {"den": "2027-01-12"} and a.sklad._preukazy(kod("a")) == []


def s_podpisovacom(tmp_path, s):
    """(služba domu „a“, ktorá už overila koniec svojho denníka, podpisovač)."""
    pop = podpisovac(tmp_path / "p")
    a = zapnuta(tmp_path, s, podpisovac=pop, cesta_konca=tmp_path / "koniec.json", cesta_pecate=tmp_path / "pecat.json")
    a.sklad._pise = kod("a")
    a._zapis_koniec()
    return a, pop


def test_schvaleny_zapis_po_odchode_znova_caka_na_cloveka(tmp_path):
    """Človek zápis schválil, keď centrála odchod už prijala. Dom ho podpíše skôr, než sa o odchode dozvie."""
    s = siet("a", "b")
    a, pop = s_podpisovacom(tmp_path, s)
    spoj(s, a, kluc("a"))
    n = a.pero.napis("sprava", SPRAVA)
    posli(a.pero, n, pop)
    odhlas(s)
    s.hovor("b", "centrala")
    assert asyncio.run(a.kolo()) is None and a.odisiel() and a.sklad.dennik(kod("a")) == []
    assert a.pero.odide() == [f"{n}. sprava: čaká na vás"] and a.pero.telo(n)[1]["text"] == SPRAVA["text"]
    assert a.pero.znenie(n)["odtlacok"]                             # človek ho môže znova schváliť


def test_znenie_zmizne_az_ked_zapis_prevzal_iny_dom(tmp_path):
    s = siet("a", "b")
    a, pop = s_podpisovacom(tmp_path, s)
    n = a.pero.napis("sprava", SPRAVA)
    posli(a.pero, n, pop)
    spoj(s, a, kluc("a"), vypnute=("centrala", "b"))
    asyncio.run(a.kolo())
    obsah = "SELECT cislo FROM siet_navrhy_obsah"
    assert len(a.sklad.dennik(kod("a"))) == 1 and a.sklad.db.riadky(obsah) == [{"cislo": n}]
    spoj(s, a, kluc("a"))
    for _ in range(2):
        asyncio.run(a.kolo())
    assert len(s.uzly["b"].sklad.dennik(kod("a"))) == 1 and a.sklad.db.riadky(obsah) == []


class Rele(sp.Cesta):
    """Spojenie, o ktorom test vie, či sa zavrelo."""
    zavrete = False

    async def zavri(self):
        self.zavrete = True


class Skupina:
    def __init__(self, *clenovia):
        self._clenovia = set(clenovia)

    def clenovia(self):
        return self._clenovia


def test_po_odchode_sa_spojenie_bez_domacej_skupiny_zavrie(tmp_path):
    s = siet("a", "b")
    a = zapnuta(tmp_path, s)
    spoj(s, a, kluc("a"))
    a.spojenia.cesty.append(rele := Rele())
    odhlas(s)
    assert asyncio.run(a.kolo()) is None and rele.zavrete and a._bez_spojeni()       # po štarte sa cesty neotvoria
    a.pripoj_skupinu(Skupina(kluc("b")))
    assert a._bez_spojeni() and asyncio.run(a.otvor_cesty()) == []  # ani kvôli skupine sieť neotvorí


def test_obnova_zalohy_spred_odchodu_dom_do_siete_nevrati():
    svet = Podpisany("abc")
    s = Siet(svet, ("centrala", "a", "b"))
    z = svet.zapis("a")
    zaloha = svet.sklad()                                           # počítač domu so starými kľúčmi, ako bol pred odchodom
    for sklad in (zaloha, *(s.uzly[m].sklad for m in s.uzly)):
        sklad.vloz(*z)
    odhlas(s)
    s.hovor("b", "centrala")
    assert s.hovor("a", "b").dovod == "odisiel"
    obnoveny = s.pridaj("a", zaloha)
    assert zaloha.preukaz(kod("a")) is not None and zaloha.dennik(kod("a"))
    s.hovor("b", "a")                                               # sused sa ozve skôr, než sa obnovený dom niečo dozvie
    assert s.uzly["b"].sklad.preukaz(kod("a")) is None and s.uzly["b"].sklad.dennik(kod("a")) == []
    assert not obnoveny.susedia.umlcanych() and not s.uzly["b"].susedia.umlcanych()
    assert s.hovor("a", "b").dovod == "odisiel" and obnoveny.odisiel and zaloha.preukaz(kod("a")) is None
    assert zaloha.dennik(kod("a")) == [] and s.uzly["b"].sklad.preukaz(kod("a")) is None


# --- čo ukáže stav ------------------------------------------------------------------------------------------------------


def test_bez_vymeny_viac_nez_den_kontrola_povie_odkedy():
    t = int(ZACIATOK.timestamp())
    stav = {"cas": "2027-01-12T11:55:00Z", "kto_som": kod("a"), "posledna_vymena": "2027-01-10T08:30:00Z",
            "caka": {"pocet": 0, "od": None}, "vety": ["Som tu."]}
    z = k14.zistenia_stavu(stav, t)
    assert [x.ok for x in z] == [True, False] and "od 2027-01-10 o 08:30 UTC" in z[1].co and "Inak funguje" in z[1].co
    z = k14.zistenia_stavu({**stav, "posledna_vymena": None}, t)
    assert [x.ok for x in z] == [True, False] and "ani raz" in z[1].co
    assert all(x.ok for x in k14.zistenia_stavu({**stav, "posledna_vymena": "2027-01-12T10:00:00Z"}, t))


def test_odchod_pri_vymene_vetvy_az_po_uspechu(tmp_path):
    svet = Podpisany("abc")
    s = Siet(svet, ("centrala", "a", "b"))
    a = zapnuta(tmp_path, s)
    u = svet.uzavierka("2027-01-02", odchody=[znacka("a")])
    assert not a.vymena._prejdi(1, [u, u])
    assert not a.odisiel() and a.sklad.preukaz(kod("a"))
    assert a.vymena._prejdi(1, [u])
    assert a.odisiel() and a.vymena.odisiel == u and not a.sklad.preukaz(kod("a"))


def test_nepotvrdena_uzavierka_neodpoji_dom(tmp_path):
    svet = Podpisany("abc")
    s = Siet(svet, ("centrala", "a", "b"))
    a = zapnuta(tmp_path, s)
    navrh = svet.uzavierka("2027-01-02", odchody=[znacka("a")])
    g = a.vymena._doklad_odchodu(a.sklad.preukaz(kod("a")))
    assert next(g)["od"] == 1
    with pytest.raises(vy.Nezmysel):
        g.send({"veci": [{**navrh, "podpisy": []}]})
    assert not a.odisiel() and a.sklad.preukaz(kod("a")) and a.sklad.posledna()["cislo"] == 1


def test_stav_domu_povie_ze_odisiel():
    veta = sl.veta_o_odchode("2027-01-01")
    assert sl.vety({"odisiel": {"den": "2027-01-01"}}) == [veta]
    assert "pripoj" in veta


def test_pripoj_vyrobi_nove_kluce_len_domu_ktory_odisiel(k, monkeypatch):  # noqa: F811
    monkeypatch.setattr(k14, "LEN_POZVANI", False)
    m = zapoj(k)
    assert k14.KROK.pripoj(k) == 1 and "neodišiel" in k.hlasenia[-1] and m.trezor[k14.TREZOR_KLUC]
    m.stav_sluzby(kto_som=None, odisiel={"den": "2027-01-01"}, vety=[sl.veta_o_odchode("2027-01-01")])
    assert all(z.ok for z in K.over_krok(k14.KROK, k))                  # over 14-siet: nie je to porucha
    m.volania.clear()
    assert k14.KROK.pripoj(k) == 0
    trezor = [v[1:] for v in m.volania if v[0] == k14.SPUSTAC]
    assert trezor[0] == ["spojenie-skupiny"]
    assert trezor[1:3] == [["odober", k14.TREZOR_KLUC], ["odober", k14.TREZOR_PODPIS]]
    assert ["generuj", k14.TREZOR_KLUC] in trezor and ["generuj", k14.TREZOR_PODPIS] in trezor
    assert m.volania.index(["systemctl", "stop", k14.SLUZBA]) < m.volania.index([k14.SPUSTAC, "odober", k14.TREZOR_KLUC])
    assert k14.SLUZBA in m.bezi and m.trezor[k14.TREZOR_KLUC] and "siet preukaz" in k.hlasenia[-1]


def odisiel_mozog(k, monkeypatch):
    monkeypatch.setattr(k14, "LEN_POZVANI", False)
    m = zapoj(k)
    m.stav_sluzby(kto_som=None, odisiel={"den": "2027-01-12"}, vety=[sl.veta_o_odchode("2027-01-12")])
    m.volania.clear()
    return m


def test_pripoj_neohlasi_uspech_ked_trezor_stary_kluc_neodobral(k, monkeypatch):  # noqa: F811
    m = odisiel_mozog(k, monkeypatch)
    trezor = m._domov_trezor
    monkeypatch.setattr(m, "_domov_trezor", lambda co, meno=None: "" if co == "odober" else trezor(co, meno))  # trezor práve nejde
    assert k14.KROK.pripoj(k) == 1 and "nepodarilo odobrať" in k.hlasenia[-1]
    assert m.trezor[k14.TREZOR_KLUC] and m.trezor[k14.TREZOR_PODPIS] and k14.SLUZBA not in m.bezi
    assert not any(v[:2] == [k14.SPUSTAC, "generuj"] for v in m.volania)


def test_opakovany_pripoj_nevymeni_uz_nove_kluce(k, monkeypatch):  # noqa: F811
    m = odisiel_mozog(k, monkeypatch)
    assert k14.KROK.pripoj(k) == 0
    m.volania.clear()
    assert k14.KROK.pripoj(k) == 1 and "neodišiel" in k.hlasenia[-1]
    assert not any(v[:2] == [k14.SPUSTAC, "odober"] for v in m.volania)


def test_restart_domu_bez_centraly_ostava_v_sieti(tmp_path):
    s = siet("a", "b")
    a = sluzba(tmp_path, s, sklad=s_perom(s.uzly["a"].sklad))
    volania = spoj(s, a, kluc("a"), vypnute=("centrala",))
    assert asyncio.run(a.kolo()) >= 1 and kluc("b") in volania
    assert a.stav()["kto_som"] == kod("a") and a.stav()["spojeny"]


def test_obnova_bez_centraly_prijme_uzavierku_od_suseda(tmp_path):
    svet = Podpisany("abc")
    s = Siet(svet, ("centrala", "a", "b"))
    a = sluzba(tmp_path, s, sklad=s_perom(s.uzly["a"].sklad))
    b = s.uzly["b"]
    u = svet.uzavierka("2027-01-02", odchody=[znacka("a")])
    assert b._dalsia_uzavierka(u) and not b.sklad._preukazy(kod("a"))
    p = vydany("a", do="2031-01-01")
    assert not b._daj_odisiel(None, kluc("a"), {"preukaz": p})["pokyn"]
    assert not b._daj_doklad_odchodu(None, kluc("c"), {"preukaz": p, "od": 1})["veci"]
    assert b._dalsia_uzavierka(svet.uzavierka("2027-01-03"))
    assert b._daj_doklad_odchodu(None, kluc("a"), {"preukaz": p, "od": 1})["veci"] == [u]
    volania = spoj(s, a, kluc("a"), vypnute=("centrala",))
    assert asyncio.run(a.kolo()) is None and kluc("b") in volania
    assert a.odisiel() and not a.stav()["kto_som"] and not a.sklad._preukazy(kod("a"))
    assert a.stav()["vety"] == [sl.veta_o_odchode("2027-01-12")]


def test_odchod_zrusi_aj_rozbehnutu_obnovu_rele(tmp_path, monkeypatch):
    s = siet("a", "b")
    a = zapnuta(tmp_path, s, kniznica=object())
    pokusy = []

    async def otvor(cesta, obsluhy):
        pokusy.append(cesta)
        raise TimeoutError

    async def beh():
        monkeypatch.setattr(sp.CestaIroh, "spusti", otvor)
        prijem, = await a.otvor_cesty()
        await asyncio.sleep(0)
        odhlas(s)
        assert await a.kolo() is None
        assert prijem.cancelled() and a._prijem_siete is None
        assert not a.spojenia.cesty and len(pokusy) == 1

    asyncio.run(beh())


def test_odchod_s_clenmi_zavrie_len_siet(tmp_path):
    s = siet("a", "b")
    a = zapnuta(tmp_path, s, skupinovy=("skupina", par("c-sietovy")))
    a.pripoj_skupinu(Skupina(kluc("b")))
    a.spojenia.cesty.append(sietove := Rele())
    a.spojenia_skupiny.cesty.append(skupinove := Rele())
    odhlas(s)
    assert asyncio.run(a.kolo()) is None
    assert sietove.zavrete and not skupinove.zavrete and not a.spojenia.cesty
    assert a._odpovedz_sieti(kluc("b"), ziadost("ahoj", preukaz=None)) is None
    assert asyncio.run(a.otvor_cesty()) == []


def test_skupina_po_odchode_caka_na_prvy_dom_bez_obsluhy_siete(tmp_path):
    from test_siet_spojenie import Internet, Kniznica
    from test_krok14 import SEMIENKO

    otvorene = []

    class KniznicaSkupiny(Kniznica):
        async def spusti(self, semienko, rele, oznacenia, priame):
            otvorene.append(set(oznacenia))
            await super().spusti(semienko, rele, oznacenia, priame)

    async def beh():
        s = siet("a")
        a = sluzba(tmp_path, s, sklad=s_perom(s.uzly["a"].sklad),
                   kniznica=KniznicaSkupiny(Internet(), kluc("a")), skupinovy=(SEMIENKO, par("a-sietovy")))
        a.pripoj_skupinu(sl.most.Most())
        a.skupina._spytaj = lambda co: b"[]"
        spoj(s, a, kluc("a"))
        odhlas(s)
        assert await a.kolo() is None and a.odisiel()
        await a.kolo_skupiny()
        assert otvorene == [{sp.OZNACENIE_SKUPINY}] and not a.spojenia.cesty
        a.skupina._spytaj = lambda co: b""
        await a.kolo_skupiny()
        assert not a.spojenia_skupiny.cesty
    asyncio.run(beh())


@pytest.mark.parametrize("krok", ["druhy", "spustenie"])
def test_prerusene_pripojenie_dokonci_ten_isty_par(k, monkeypatch, krok):  # noqa: F811
    m = odisiel_mozog(k, monkeypatch)
    trezor = m._domov_trezor

    def prerus(co, meno=None):
        if krok == "druhy" and co == "generuj" and meno == k14.TREZOR_PODPIS:
            raise OSError("prerušené")
        return trezor(co, meno)
    with monkeypatch.context() as z:
        z.setattr(m, "_domov_trezor", prerus)
        if krok == "spustenie":
            def chyba(*a, **kw):
                raise OSError("prerušené")
            z.setattr(k14.KROK, "_nasad", chyba)
        with pytest.raises(OSError):
            k14.KROK.pripoj(k)
    assert k14.ROTACIA in m.subory and m.trezor[k14.TREZOR_KLUC]
    assert (k14.STAV in m.subory) == (krok == "druhy")
    m.volania.clear()
    assert k14.KROK.pripoj(k) == 0 and k14.ROTACIA not in m.subory
    assert not any(v[:2] == [k14.SPUSTAC, "odober"] for v in m.volania)


def test_len_centrala_nestaci_na_zmazanie_znenia(tmp_path):
    s = siet("a", "b")
    a, pop = s_podpisovacom(tmp_path, s)
    cislo = a.pero.napis("sprava", SPRAVA)
    posli(a.pero, cislo, pop)
    spoj(s, a, kluc("a"), vypnute=("b",))
    for _ in range(2):
        asyncio.run(a.kolo())
    assert a.sklad.potvrdili(kod("a"), kod("a"), 1) == [kod("centrala")]
    odhlas(s)
    assert asyncio.run(a.kolo()) is None
    assert a.pero.telo(cislo)[1]["text"] == SPRAVA["text"]
