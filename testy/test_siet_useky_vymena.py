"""Testy siete s viacerými úsekmi v prevádzke: výmena po rozsahoch, zápisy medzi úsekmi, delenie s vypnutým uzlom.

Falošná sieť v pamäti je z test_siet_vymena.py, delenie z test_siet_useky.py. Sklady, uzávierky aj podpisy sú skutočné.
"""

import json
from collections import Counter
from datetime import timedelta

import pytest

import test_siet_useky as tu
import test_siet_vymena as tv
from test_siet_sklad import id, novy_sklad, odchod
from test_siet_useky import Delena, po_useky
from test_siet_zapis import hexa, kod, par, sol, vydany

from siet import sklad as sk
from siet import useky as us
from siet import vymena as vy
from siet import zapis
from siet.zapis import proto

male = tu.male


class SietUsekov(tv.Siet):
    """Každý dom si susedov vyberá sám podľa pravidiel siete. Centrála má sklad, ktorý drží všetko."""

    def __init__(self, svet, mena, semienko=0, **domy):
        super().__init__(svet, "", semienko)
        self.svet, self.podla_kluca = svet, {}
        self.pridaj("centrala", svet.s)
        for m in mena:
            self.pridaj(m, domy.get(m) or svet.dom(m))

    def pridaj(self, m, sklad, **kw):
        self.podla_kluca[tv.kluc(m)] = m
        return super().pridaj(m, sklad, **kw)

    def kolo(self, susedov=4, cesta=lambda b: b, bez=()):
        for u in self.uzly.values():
            u.zmena()
        bezi = []
        for m, u in self.uzly.items():
            if m in bez:
                continue
            chce = [x for k in u.koho_volat(self.nahoda) if (x := self.podla_kluca.get(k)) and x not in bez]
            bezi += [self.kroky(m, x, cesta) for x in self.nahoda.sample(chce, min(susedov, len(chce)))]
        while bezi:
            g = self.nahoda.choice(bezi)
            if next(g, "koniec") == "koniec":
                bezi.remove(g)
        self.cas += timedelta(minutes=10)

    def usek(self, m):
        return self.uzly[m].sklad.drzane()[0]

    def stav(self, m, kde=None):
        """Čo má dom o svojom úseku: denníky, cudzie zápisy s váhou, texty."""
        s = self.uzly[m].sklad
        kde = kde or self.usek(m)
        moji = set(s.uzly_useku(kde))
        return ({u: x for u, x in s._ids().items() if u in moji},
                sorted({(r["id"], r["uzol"], r["ciel"]) for r in s.cudzie(kde)}),
                sorted(r["id"] for r in s.db.riadky("SELECT id, uzol FROM siet_tela") if r["uzol"] in moji))

    def zhodne(self, bez=()):
        return all(self.stav(m) == self.stav("centrala", self.usek(m)) for m in self.uzly if m not in ("centrala", *bez))


def dve_polovice(predpona, pocet=14, zapisov=1):
    """Svet s dvoma úsekmi. Prvý dom má riešenie, ktoré ostatní hodnotili ešte pred delením."""
    svet = Delena(tu.vyvazene(predpona, pocet, 1))
    for m in svet.mena * zapisov:
        svet.zapis(m)
    svet.prvy = svet.mena[0]
    svet.riesenie = svet.zapis(svet.prvy, "riesenie", odtlacok=hexa("balik " + svet.prvy))
    for m in svet.mena[1:]:
        svet.zapis(m, "hodnotenie", odtlacok=hexa("balik " + svet.prvy))
    svet.pred = len(svet.uzavierky)
    po_useky(svet, 1)
    svet.inde = [m for m in svet.mena if us.usek(svet.s.miesto(kod(m)) ^ svet.s.miesto(kod(svet.prvy)), 1)]
    svet.doma = [m for m in svet.mena if m not in svet.inde]
    return svet


def zazil_delenie(svet, meno):
    """Sklad domu, ktorý bol v sieti celý čas: mal všetko a po delení si nechal svoj úsek."""
    x = svet.dom(meno, svet.pred)
    for m in ("centrala", *svet.mena):
        for z in svet.s.dennik(kod(m)):
            x.vloz(*z)
    for t in svet.uzavierky[svet.pred:]:
        x.pridaj_uzavierku(t, t["den"])
    return x


def vloz_vlastne(s, svet, mena=None):
    """Každý dom má na začiatku len svoj denník."""
    for m in mena or svet.mena:
        for z in svet.s.dennik(kod(m)):
            s.uzly[m].sklad.vloz(*z)


# --- výmena v úseku a medzi úsekmi ----------------------------------------------------------------------------------


@pytest.mark.parametrize("straty", (0, 0.03))
def test_kazdy_usek_ma_po_case_svoje_a_nikto_nema_vsetko(male, straty):
    svet = dve_polovice("v")
    s = SietUsekov(svet, svet.mena, semienko=3)
    vloz_vlastne(s, svet)
    for i in range(12):
        s.kolo(cesta=lambda b: None if s.nahoda.random() < straty * (i < 8) else b)
        if i >= 8 * bool(straty) and s.zhodne() and all(s.uzly[x].sklad.vaha(kod(m)) for x in svet.doma for m in svet.inde):
            break
    assert s.zhodne() and not any(u.susedia.umlcanych() for u in s.uzly.values())
    for m in svet.mena:
        x = s.uzly[m].sklad
        assert x.stvorice(s.usek(m)) == svet.s.stvorice(s.usek(m)) and len(x._ids()) < len(svet.mena)
        n = len(svet.uzavierky)
        r = x.zaradeny_suhrn(n, s.usek(m)[0])       # súhrn svojho úseku má každý, aj s dôkazom a zoznamami
        assert r and x.zoznam(r["id"], "hodnotenia") and not x.zaradeny_suhrn(n, s.usek(m)[0] ^ 1)
        assert x.dokaz_konca(n, kod(m))["list"][1] == kod(m) and x.hodnotenia()[kod(m)] > 0
        assert x.kluce_vyboru(s.usek(m)[0]) == svet.s.kluce_vyboru(s.usek(m)[0])
    for x in svet.doma:                             # hodnotenia z druhého úseku má celý úsek autora aj s váhou
        autor = s.uzly[x].sklad
        assert {r["uzol"] for r in autor.cudzie(s.usek(x))} - {kod("centrala")} == set(map(kod, svet.inde))
        assert all(autor.vaha(kod(m)) for m in svet.inde)


def test_vymaz_znamky_dojde_aj_do_druheho_useku_a_autor_dostane_potvrdenie(male):
    svet = dve_polovice("w", 12)
    s = SietUsekov(svet, svet.mena, semienko=5, **{m: zazil_delenie(svet, m) for m in svet.mena})
    s.kolo()
    m = svet.inde[0]
    znamka = next(z for z in svet.s.dennik(kod(m)) if z[0]["druh"] == "hodnotenie")
    vymaz = svet.zapis(m, "vymaz", zapis=id(znamka))
    assert s.uzly[m].sklad.vloz(*vymaz).stav == "prijaty"
    assert s.uzly[m].sklad.kam_dorucit() == [s.usek(svet.prvy)]
    for _ in range(4):
        s.kolo(bez=["centrala"])                    # doručia si to domy samy
    for x in svet.doma:
        r = s.uzly[x].sklad._zapis(id(znamka))
        assert (r["stav"], r["telo_stav"]) == ("cudzi", "zmazane") and s.uzly[x].sklad.mam_cudzi(id(vymaz))
    assert s.uzly[m].sklad.kam_dorucit() == [] and s.zhodne()
    # Nový dom úseku dostane aj zmazaný zápis, bez textu. Inak by sa so susedmi nikdy nezhodol.
    novy = svet.dom(svet.doma[2])
    assert novy.vloz_cudzi(znamka[0], None, [kod(svet.prvy)]).stav == "odlozeny"            # výmaz tu ešte nie je
    s.pridaj(svet.doma[2], novy)
    assert s.hovor(svet.doma[2], svet.doma[1]).zhoda and novy._zapis(id(znamka))["telo_stav"] == "zmazane"


def test_cudzi_autor_ma_v_useku_strop_ale_vymazat_smie_vzdy(male):
    svet = dve_polovice("x", 12)
    s, m = zazil_delenie(svet, svet.doma[1]), svet.inde[0]
    posudky = [svet.zapis(m, "posudok", odtlacok=hexa("balik " + svet.prvy)) for _ in range(12)]
    vymaz = svet.zapis(m, "vymaz", zapis=id(posudky[0]))
    stavy = [s.vloz_cudzi(*z).stav for z in (*posudky[2:], posudky[0], posudky[1], vymaz)]
    assert stavy == ["prijaty"] * 13                    # nižšie číslo vytlačí vyššie, nech prišlo kedykoľvek
    mam = [bool(s._zapis(id(z))) for z in posudky]
    assert mam == [True] * 10 + [False] * 2 and s._zapis(id(posudky[0]))["telo_stav"] == "zmazane"
    assert s.vloz_cudzi(*posudky[11]).dovod == "limit" and s._zapis(id(vymaz))


def test_uzol_vypnuty_pocas_delenia_dobehne_svoj_usek_a_zapisy_nestrati(male):
    svet = dve_polovice("z")
    spac = svet.inde[1]
    x = svet.dom(spac, svet.pred)
    for m in ("centrala", *svet.mena):
        for z in svet.s.dennik(kod(m)):
            x.vloz(*z)
    moj = svet.zapis(spac, n=svet.pred)             # napísal ho, keď už bol bez internetu
    x.vloz(*moj)
    svet.s._zmaz_zapisy([id(moj)])
    s = SietUsekov(svet, svet.mena, **{spac: x})
    vloz_vlastne(s, svet, [m for m in svet.mena if m != spac])
    for _ in range(3):
        s.kolo(bez=[spac])
    nove = svet.zapis(svet.inde[0])
    s.uzly[svet.inde[0]].sklad.vloz(*nove)
    s.cas += timedelta(days=20)
    assert x.drzane() == sk.VSETKO
    for _ in range(6):
        s.kolo()
    assert x.drzane() == (s.usek(svet.inde[0]),) and x._zapis(id(nove)) and s.zhodne()
    assert all(s.uzly[m].sklad._zapis(id(moj)) for m in svet.inde)


def test_text_o_uzle_z_ineho_useku_prinesie_jeho_preukaz_a_zmizne_s_nim(male, monkeypatch):
    """Kto drží text, v ktorom je cudzí uzol, musí zistiť, že ten uzol odišiel."""
    monkeypatch.setattr(us, "KONTAKTOV", 0)
    svet = dve_polovice("s", 14)
    s = SietUsekov(svet, svet.mena, semienko=4, **{m: zazil_delenie(svet, m) for m in svet.mena})
    autor, ciel, sused = svet.doma[1], svet.inde[1], svet.doma[2]
    a, b = s.uzly[autor].sklad, s.uzly[sused].sklad
    x, = [json.loads(r["preukaz"]) for r in svet.s._preukazy(kod(ciel))]
    for y in (a, b):
        y.db.zmen("DELETE FROM siet_preukazy WHERE uzol=%s", kod(ciel))
    a.pridaj_preukaz(x)
    z = svet.zapis(autor, "poznatok", text=f"Postup opísal {kod(ciel)}.")
    assert a.vloz(*z).stav == "prijaty" and b._preukazy(kod(ciel)) == []
    s.uzly[autor]._dobehnute = s.uzly[sused]._dobehnute = s.cas         # po štarte sa bežné texty hneď nedávajú
    s.hovor(sused, autor)
    assert b.daj([id(z)]) == [z]
    for odchody in ([], [odchod(ciel)["znacka"]]):              # prvá uzávierka oreže kontakty, druhá uvádza odchod
        assert b._preukazy(kod(ciel)) and a._preukazy(kod(ciel)) and b.daj([id(z)])[0][1] is not None
        if odchody:
            svet.s.prijmi_odchod(odchod(ciel))
        t = svet.dalsia(odchody=odchody)
        for y in (a, b):
            y.pridaj_uzavierku(t, t["den"])
    assert [y.daj([id(z)])[0][1] for y in (a, b)] == [None, None] and not b._preukazy(kod(ciel))


def test_o_cudzom_denniku_uzol_koniec_nepovie(male):
    svet = dve_polovice("k")
    a, b, c = svet.inde[0], svet.inde[1], svet.doma[0]
    s = SietUsekov(svet, (a, b, c))
    for m in (b, c):
        for z in svet.s.dennik(kod(a)):
            s.uzly[m].sklad.vloz(*z)
    odpovede = []
    for m in (b, c):
        g = s.uzly[a].zisti_koniec(tv.kluc(m), sol("vyzva"))
        with pytest.raises(StopIteration) as e:
            g.send(s.uzly[m].odpovedz(tv.kluc(a), next(g)))
        odpovede.append(e.value.value)
    assert odpovede[0][0]["cislo"] == len(svet.s.dennik(kod(a))) and odpovede[1] is None


# --- rozsahy ------------------------------------------------------------------------------------------------------------


def test_desat_rozdielov_medzi_dvetisic_uzlami_stoji_zlomok_zoznamu():
    stavy = {u: (hexa("p" + u), hexa("d" + u), hexa("")) for u in tu.uzly(2000)}
    ine = {**stavy, **{u: (*stavy[u][:1], hexa("nový " + u), hexa("")) for u in list(stavy)[::200]}}
    a, b = vy.Rozsahy(stavy, sol("rozhovor")), vy.Rozsahy(ine, sol("rozhovor"))
    predpony, nasiel, bajtov, kol = [""], set(), 0, 0
    while predpony:
        o = [b.odpoved(x) for x in predpony]
        bajtov, kol = bajtov + len(proto.canonical(o)) + len(proto.canonical(predpony)), kol + 1
        predpony = [r["predpona"] + z for r in o if r["odtlacky"] for z, x in zip(vy.HEX, r["odtlacky"])
                    if x != a.odtlacok(r["predpona"] + z)]
        nasiel |= {u for r in o if r["uzly"] for u, x in r["uzly"].items() if x != a.stavy[u]}
    assert nasiel == {u for u in stavy if stavy[u] != ine[u]} and kol == 3
    assert bajtov < 10_000 < 350_000 < len(proto.canonical({u: list(x) for u, x in stavy.items()}))
    # S inou soľou vyjdú iné krátke odtlačky, zhodu si preto nikto nepripraví vopred.
    assert not set(a.stavy.values()) & set(vy.Rozsahy(stavy, sol("iný rozhovor")).stavy.values())
    assert vy.Rozsahy({}, sol("x")).odpoved("") == {"predpona": "", "odtlacky": None, "uzly": {}}


@pytest.mark.parametrize("typ, uprav", [
    ("rozsahy", lambda m: {**m, "rozsahy": [{**m["rozsahy"][0], "predpona": "a"}]}),
    ("rozsahy", lambda m: {**m, "rozsahy": [{"predpona": "", "odtlacky": None, "uzly": None}]}),
    ("rozsahy", lambda m: {**m, "rozsahy": [{"predpona": x["predpona"], "odtlacky": ["0" * 12] * 16, "uzly": None}
                                            for x in m["rozsahy"]]}),
    ("vahy", lambda m: {**m, "uzly": {kod("nikto nechcel"): {"preukazy": [], "zrusenia": [], "vaha": None}}}),
    ("cudzie", lambda m: {**m, "zapisy": [x[:4] for x in m["zapisy"]]}),
    ("usek", lambda m: {**m, "drzi": [[2, 1]]}),
    ("rozsahy", lambda m: {**m, "rozsahy": [{"predpona": x["predpona"], "odtlacky": None, "uzly": {"3/2": "0" * 24}}
                                            for x in m["rozsahy"]]}),
    ("suhrny", lambda m: {**m, "veci": [{}]})])
def test_klamar_v_delenej_sieti_stichne(male, typ, uprav):
    svet = dve_polovice("q", 12)
    a, b = svet.doma[0], svet.doma[1]
    s = SietUsekov(svet, (a, b))
    for m in (svet.prvy, *svet.mena):               # hodnotenie z druhého úseku sa prijme, až keď je tu riešenie
        for z in svet.s.dennik(kod(m)):
            s.uzly[b].sklad.vloz_cudzi(*z)
    svet.zaznamenaj(s.uzly[b].sklad)
    vaha = svet.s._dokaz_uzla(len(svet.uzavierky) - 1, kod(svet.inde[0]), "hodnotenia")
    assert s.uzly[b].sklad.pridaj_vahu(*vaha).stav == "prijaty"
    s.uzly[b]._dobehnute = s.cas
    pravda = s.uzly[b].odpovedz

    def odpovedz(kto, bajty):
        von = pravda(kto, bajty)
        m = von and json.loads(von)
        return proto.canonical(uprav(m)) if m and m["t"] == typ else von
    s.uzly[b].odpovedz = odpovedz
    assert s.hovor(a, b).dovod == "nezmysel" and s.uzly[a].susedia.mlci(tv.kluc(b))
    s.uzly[b].odpovedz, s.cas = pravda, s.cas + timedelta(minutes=11)
    s.uzly[b]._dobehnute = s.cas
    s.hovor(a, b)
    assert s.stav(a)[0] == s.stav(b)[0]


def test_falosna_vaha_ani_suhrn_sa_neulozi(male):
    svet = dve_polovice("f", 12)
    a, b = svet.doma[0], svet.doma[1]
    s = SietUsekov(svet, (a, b))
    x = s.uzly[a].sklad
    n, u = len(svet.uzavierky) - 1, us.usek(svet.s.miesto(kod(svet.inde[0])), 1)
    udaj, dokaz = svet.s._dokaz_uzla(n, kod(svet.inde[0]), "hodnotenia")
    zly = us.suhrn(u, 1, uzavierka=n, predosla=dokaz["suhrn"]["predosla"], **{
        **svet.zoznamy((u, 1)), "hodnotenia": [[*udaj[:2], 1000, *udaj[3:]]]})
    lepsi = us.dokaz(zly, dokaz["v_sieti"], "hodnotenia", [[*udaj[:2], 1000, *udaj[3:]]], [*udaj[:2], 1000, *udaj[3:]])
    assert x.pridaj_vahu([*udaj[:2], 1000, *udaj[3:]], lepsi).dovod == "dokaz"
    assert x.pridaj_suhrn(zly, [], dokaz["v_sieti"]).dovod == "suhrn"
    assert x.pridaj_vahu(*svet.s._dokaz_uzla(n + 1, kod(svet.inde[0]), "hodnotenia")).stav == "odlozeny"     # ešte predbežný
    assert x.pridaj_vahu(udaj, dokaz).stav == "prijaty"


# --- susedia a denný strop -------------------------------------------------------------------------------------------------


def test_susedia_su_z_oboch_usekov_a_neznameho_sa_uzol_dopyta(male):
    svet = dve_polovice("n", 16)
    m = svet.doma[1]
    s = SietUsekov(svet, svet.mena)
    u = s.uzly[m]
    volani = Counter(s.podla_kluca[k] in svet.doma for _ in range(20) for k in u.koho_volat(s.nahoda) if k != tv.kluc("centrala"))
    assert volani[True] > volani[False] > 0
    for x in svet.inde:                             # z druhého úseku nepozná nikoho
        for t in sk.TABULKY_UZLA:
            u.sklad.db.zmen(f"DELETE FROM {t} WHERE uzol=%s", kod(x))
    u.zmena()
    assert not any(s.podla_kluca[k] in svet.inde for k in u.koho_volat(s.nahoda))
    kde = s.usek(svet.inde[0])
    ziadost = proto.canonical(vy.sprava("kontakty", usek=list(kde)))
    kontakty = [json.loads(s.uzly[x].odpovedz(tv.kluc(y), ziadost))["veci"] for x, y in zip(svet.inde[:2], svet.inde[1:3])]
    assert 0 < len(kontakty[0]) <= us.KONTAKTOV and {p["uzol"] for p in kontakty[0]} == {p["uzol"] for p in kontakty[1]}
    s.uzly[svet.inde[0]].sklad.pridaj_preukaz(json.loads(svet.s._preukazy(kod(m))[0]["preukaz"]))
    for p in kontakty[0]:
        u.sklad.pridaj_preukaz(p)
    u.zmena()
    assert any(s.podla_kluca[k] in svet.inde for k in u.koho_volat(s.nahoda))


def test_novy_uzol_najde_svoj_usek_aj_cez_suseda_z_ineho(male, monkeypatch):
    """Nový dom pozná len jedného suseda, a ten je z iného úseku. Dá mu uzávierky, kontakty a katalóg, zvyšok už kontakty."""
    monkeypatch.setattr(vy, "MAX_CUDZICH", 2)           # aj dlhší zoznam cudzích zápisov príde celý, po častiach
    svet = dve_polovice("g", 14)
    mena = [m for m in (f"novy{i}" for i in range(9))]
    svet.preukaz(novy := vydany(mena[0], od=len(svet.uzavierky), do="2031-01-01"))
    for _ in range(2):
        svet.dalsia()
    u = us.usek(svet.s.miesto(kod(mena[0])), 1)
    moji, ini = (svet.doma, svet.inde) if us.usek(svet.s.miesto(kod(svet.prvy)), 1) == u else (svet.inde, svet.doma)
    s = SietUsekov(svet, svet.mena, **{m: zazil_delenie(svet, m) for m in svet.mena})
    for _ in range(2):
        s.kolo()
    x = novy_sklad(uzol=kod(mena[0]))
    for m in (mena[0], ini[0]):
        x.pridaj_preukaz(novy if m == mena[0] else json.loads(svet.s._preukazy(kod(m))[0]["preukaz"]))
    s.pridaj(mena[0], x)
    s.hovor(mena[0], ini[0])
    assert x.drzane() == ((u, 1),) and x.stvorice() == [] and 0 < sum(x.preukaz(kod(m)) is not None for m in moji)
    s.cas += timedelta(minutes=10)
    for m in moji:
        if x.preukaz(kod(m)):
            s.hovor(mena[0], m)
    assert s.stav(mena[0])[:2] == s.stav(moji[0])[:2] and len(x._ids()) == len(svet.s.stvorice((u, 1)))
    assert len(x.cudzie((u, 1))) >= len(s.stav(moji[0])[1])


def test_cerstve_texty_useku_maju_denny_strop_a_historia_nie(male, monkeypatch):
    svet = dve_polovice("t", 12)
    a, b = svet.doma[:2]
    s = SietUsekov(svet, (a, b))
    for z in (z for m in svet.doma for z in svet.s.dennik(kod(m))):
        s.uzly[b].sklad.vloz(*z)
    s.uzly[b]._dobehnute = s.cas
    monkeypatch.setattr(us, "STROP_TIEL", 3000)
    s.hovor(a, b)
    s.hovor(a, b)
    assert s.uzly[a].sklad.chybajuce_tela() == []          # čo bolo v sieti skôr, si stiahne naraz
    s.uzly[a]._dobehnute = s.cas
    nove = [svet.zapis(m, text="Dlhší text správy. " * 40) for m in svet.doma[:5]]
    for z in nove:
        s.uzly[b].sklad.vloz(*z)

    def ma():
        s.cas += timedelta(minutes=10)
        for _ in range(3):
            s.hovor(a, b)
        return sum(bool(s.uzly[a].sklad.daj([id(z)])[0][1]) for z in nove)
    prve = ma()
    assert 0 < prve < len(nove) and ma() == prve and len(s.uzly[a].sklad.chybajuce_tela()) == len(nove) - prve
    s.cas += timedelta(days=1)
    s.uzly[a]._dobehnute = s.uzly[b]._dobehnute = s.cas
    assert ma() > prve


def test_uzol_so_starym_programom_uzavierok_sa_z_jedineho_useku_dostane_do_delenej(male):
    """Kto ešte nevie, že sa sieť delí, sa pýta po starom a uzávierky ho dovedú do jeho úseku."""
    svet = dve_polovice("s", 12)
    a, b = svet.doma[:2]
    s = SietUsekov(svet, (a, b), **{a: svet.dom(a, svet.pred)})
    for z in (z for m in svet.mena for z in svet.s.dennik(kod(m))):
        s.uzly[b].sklad.vloz_cudzi(*z)
    s.uzly[b]._dobehnute = s.cas
    typy = []
    assert not s.uzly[a].sklad.deleny()
    s.hovor(a, b, lambda x: typy.append(json.loads(x)["t"]) or x)
    assert typy.index("prehlad") < typy.index("uzavierky") < typy.index("usek") < typy.index("rozsahy")
    assert s.uzly[a].sklad.drzane() == (s.usek(b),) and s.stav(a)[0] == s.stav(b)[0]
    assert zapis.id_uzavierky(svet.uzavierky[-1]) == s.uzly[a].sklad.posledna()["id"] and par("x")
