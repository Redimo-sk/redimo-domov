"""Testy pre jadro/siet/zapis.py a pevné vzorky testy/data/siet_vzorky.json.

Kľúče vznikajú z pevného textu a slúžia len na skúšku. Vzorky po zámernej zmene tvaru znova zapíše
`python3 testy/test_siet_zapis.py`; inak sa meniť nesmú, overuje si ich aj druhá strana. Údaje, ktoré
kontrola nesmie nájsť, sa skladajú za behu.
"""

import base64
import hashlib
import json
import sys
from pathlib import Path

import pytest

RA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RA / "jadro"))

from siet import preukaz as pr
from siet import sklad as sk
from siet import zapis
from siet.zapis import ChybaSiete, proto

CESTA_VZORIEK = RA / "testy" / "data" / "siet_vzorky.json"
TEXT_SEMIENKA = "redimo-domov, kluc len na skusku: "
CAS = "2027-01-12T10:00:00Z"
MENA = ("hlavny", "pracovny", "a-podpisovy", "a-sietovy", "a-obnovovaci")


def h32(text) -> bytes:
    return hashlib.sha256(text.encode("utf-8")).digest()


def par(meno):
    """Kľúč len na skúšku: semienko je SHA-256 z pevného textu."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return proto.par(Ed25519PrivateKey.from_private_bytes(h32(TEXT_SEMIENKA + meno)))


def tri(meno, seria=1):
    pripona = f"-{seria}" if seria > 1 else ""
    return {"podpisovy": par(f"{meno}-podpisovy{pripona}"), "sietovy": par(f"{meno}-sietovy{pripona}"),
            "obnovovaci": par(f"{meno}-obnovovaci")}


def kod(meno):
    return "uzol-" + "".join("bcdfghjkmnpqrstvwxz"[b % 19] for b in h32("kod " + meno)[:10])


def sol(text):
    return proto.b64url(h32("sol " + text)[:16])


def hexa(text):
    return h32(text).hex()


def telo(druh, **zmeny):
    """Správne telo každého druhu s pevnou soľou."""
    kluc, podpis = par("a-podpisovy").jwk["x"], {"kid": par("pracovny").kid, "sig": "A" * 86 + "=="}
    poznatok = {"nadpis": "Tichšie kúrenie", "modul": "kurenie", "text": "Stačí znížiť prietok.",
                "komu_pomoze": "domom s podlahovým kúrením"}
    zaklad = {
        "poznatok": poznatok, "odporucanie": poznatok,
        "sprava": {"tema": None, "odpoved_na": None, "text": "Má niekto skúsenosť s týmto kotlom?"},
        "riesenie": {"nazov": "Svitanie", "popis": "Svetlo sa rozjasní pomaly.", "modul": "svetla",
                     "verzia": "1.0.0", "odtlacok": hexa("balik"), "velkost": 1024,
                     "licencia": "Apache-2.0", "suhlas": "1.0"},
        "hodnotenie": {"odtlacok": hexa("balik"), "dni": 30, "znamka": 5, "dovod": "pomaha"},
        "posudok": {"odtlacok": hexa("balik"), "vysledok": "vratit", "rodina": "mistral",
                    "nalezy": [{"kod": "bezpecnost", "subor": "modul.json", "riadok": 7}]},
        "navrh": {"hlasovanie": None, "odtlacok": hexa("balik"), "bezpecnostny": False, "vec": "riesenie"},
        "hlas": {"hlasovanie": hexa("navrh 1"), "navrh": hexa("navrh 1"), "uzavierka": hexa("uzavierka"),
                 "hlas": "nie", "dovod": "chyba"},
        "vetva": {"nazov": "Tichý dom", "zakladatelia": [kod("a"), kod("b"), kod("c")], "podpisov": 2,
                  "kluc": kluc, "rozdiel": "Vychádza z Redimo Domov, večer hovorí tichšie."},
        "vymaz": {"zapis": hexa("zapis"), "dovod": "autor"},
        "preveruje": {"zapis": hexa("zapis")},
        "vydanie": {"vetva": None, "verzia": "2027.1.3", "odtlacok": hexa("vydanie"),
                    "zmeny": ["Budík zvoní jemnejšie."], "podpisy": [podpis]},
        "nasadenie": {"odtlacok": hexa("vydanie"), "podarilo": False, "kod": "krok.04-ha"},
        "rozhodnutie": {"vec": hexa("zapis"), "uzol": None, "hlasy": [], "vysledok": "prijate",
                        "dovod": None},
        "trapenie": {"verzia": "2027.1.3", "polozky": [{"druh": "nerozumie", "modul": "hlas", "pasmo": 2}]},
        "ciele": {"meralo": 40, "ciele": [{"druh": "nerozumie", "modul": "hlas", "podiel": 3000, "pasmo": 2, "splnene": 1500,
                                           "dolezity": True}]},
        "praca": {"druh": "nerozumie", "modul": "hlas", "stav": "beriem", "odtlacok": None},
        "dovera": {"uzol": kod("b"), "uroven": "pomohol"},
        "preukaz": {"preukaz": vydany("a")},
        "zrusenie": {"dovod": "ukradnuty_kluc", "pokyn": pr.zrusenie(
            par("a-obnovovaci"), uzol=kod("a"), seria=1, od_uzavierky=5)},
        "uzavierka": {"cislo": 1, "epocha": 0, "den": "2027-01-01", "predosla": None, "vydal": "centrala",
                      "koren": zapis.koren([]), "listov": 0, "hodnotenie": hexa("hodnotenie"),
                      "verzia_hodnotenia": 1, "hlasovania": [], "rada": [], "odchody": [],
                      "podpisy": [podpis]},
    }[druh]
    return {"sol": sol(druh), **zaklad, **zmeny}


def vydany(meno, seria=1, od=1, do="2028-01-10", hlas=True, kluce=None, podpisy=("pracovny",), **ine):
    """Preukaz podpísaný menovanými kľúčmi."""
    kluce, vyzva = kluce or tri(meno, seria), sol("vyzva")
    z = pr.ziadost(kluce, vyzva, uzol=kod(meno) if seria > 1 else None, **ine)
    pr.over_ziadost(z, vyzva)
    p = pr.vydaj(z, uzol=kod(meno), seria=seria, od_uzavierky=od, plati_do=do, hlas=hlas,
                 sol=sol(f"preukaz {meno}"))
    for k in podpisy:
        p = pr.podpis(p, par(k))
    return p


def zapis_uzla(meno, druh, t, cislo=1, predosly=None, uzavierka=(0, None), kluc=None, cas=CAS, **zmeny):
    k = par(kluc or f"{meno}-podpisovy")
    h = zapis.hlavicka(druh, t, uzol=kod(meno), kid=k.kid, cislo=cislo, predosly=predosly,
                       uzavierka=uzavierka, cas=cas)
    return zapis.podpis_zapis({**h, **zmeny}, k)


# --- pevné vzorky --------------------------------------------------------------------------------------


def vzorky():
    t1, t2 = telo("poznatok"), telo("sprava")
    z1 = zapis_uzla("a", "poznatok", t1)
    z2 = zapis_uzla("a", "sprava", t2, 2, zapis.id_zapisu(z1), (1, hexa("uzavierka")))
    stvorice = [[sol(m), kod(m), i + 1, hexa("koniec " + m)] for i, m in enumerate("abcde")]
    listy = [zapis.list_stromu(*s) for s in stvorice]
    u, uzly = telo("uzavierka"), [kod(str(i)) for i in range(12)]
    return {
        "popis": "Pevné vzorky siete domácností. Kľúče sú len na skúšku: semienko Ed25519 je SHA-256 "
                 "z textu v poli semienko_z_textu. Nikdy ich nepoužite inde.",
        "kluce": {m: {"semienko_z_textu": TEXT_SEMIENKA + m, "verejny": par(m).jwk["x"], "kid": par(m).kid}
                  for m in MENA},
        "zapisy": [{"hlavicka": z, "telo": t, "id": zapis.id_zapisu(z),
                    "podpisany_vstup_sha256": hashlib.sha256(zapis.vstup("siet", z)).hexdigest()}
                   for z, t in ((z1, t1), (z2, t2))],
        "ziadost": pr.ziadost(tri("a"), sol("vyzva"), prezyvka="Tichý dom"),
        "poverenie": pr.poverenie(par("hlavny"), uzol=kod("centrala"), pracovny=par("pracovny").jwk["x"],
                                  seria=1, od_uzavierky=0),
        "preukaz": {"preukaz": vydany("a"), "id": pr.id_preukazu(vydany("a"))},
        "pokyny": [
            pr.zrusenie(par("a-obnovovaci"), uzol=kod("a"), seria=1, od_uzavierky=5),
            pr.odchod(par("a-obnovovaci"), uzol=kod("a"), obnovovaci=par("a-obnovovaci").jwk["x"], uzavierka=5)],
        "tep": zapis.tep(par("a-sietovy"), uzol=kod("a"), verzia="2027.1.3", uzavierka=(0, None), cas=CAS),
        "potvrdenka": zapis.potvrdenka(par("a-sietovy"), uzol=kod("a"), predmet=kod("b"), cislo=3,
                                       id=hexa("koniec b"), uzavierka=(0, None), vyzva=sol("vyzva")),
        "uzavierka": {"telo": u, "id": zapis.id_uzavierky(u)},
        "strom": {"stvorice": stvorice, "listy": listy, "koren": zapis.koren(listy),
                  "koren_prazdneho": zapis.koren([]), "dokazy": [zapis.dokaz(listy, x) for x in listy]},
        "drzitelia": {"odtlacok": hexa("balik"), "uzly": uzly, "drzia": sk.drzitelia(hexa("balik"), uzly)},
        "neplatne": [{"preco": "zmenený čas po podpise", "hlavicka": {**z1, "cas": "2027-01-12T11:00:00Z"}},
                     {"preco": "podpis iným zápisom base64", "hlavicka": {**z1, "sig": ina_podoba(z1["sig"])}}],
    }


def ina_podoba(sig):
    """Tie isté bajty podpisu, iný posledný znak: voľnejší dekodér ju prijme."""
    abeceda = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    return sig[:-3] + abeceda[abeceda.index(sig[-3]) + 1] + "=="


def test_vzorky_sa_nezmenili():
    assert json.loads(CESTA_VZORIEK.read_text(encoding="utf-8")) == vzorky()


def test_neplatne_vzorky_sa_odmietnu():
    for v in vzorky()["neplatne"]:
        assert not zapis.over_zapis(v["hlavicka"], par("a-podpisovy").jwk["x"]), v["preco"]


# --- hlavička a podpis -----------------------------------------------------------------------------------


def test_podpis_plati_len_pre_presny_obsah_a_svoj_kluc():
    z = zapis_uzla("a", "poznatok", telo("poznatok"))
    zapis.skontroluj_hlavicku(z)
    assert zapis.over_zapis(z, par("a-podpisovy").jwk["x"])
    assert not zapis.over_zapis(z, par("b-podpisovy").jwk["x"])
    for pole, hodnota in (("cislo", 2), ("druh", "sprava"), ("telo_sha256", hexa("ine")), ("uzol", kod("b"))):
        assert not zapis.over_zapis({**z, pole: hodnota}, par("a-podpisovy").jwk["x"]), pole


def test_iny_zapis_toho_isteho_podpisu_neprejde():
    """Inak by ktokoľvek z platného zápisu vyrobil druhý s iným id, teda falošné rozdvojenie."""
    z = zapis_uzla("a", "poznatok", telo("poznatok"))
    iny = {**z, "sig": ina_podoba(z["sig"])}
    assert base64.b64decode(iny["sig"]) == base64.b64decode(z["sig"])
    with pytest.raises(proto.ChybaPola, match="sig"):
        zapis.skontroluj_hlavicku(iny)


@pytest.mark.parametrize("pole, hodnota", [
    ("uzol", "uzol-aaaaaaaaaa"), ("cislo", 0), ("cislo", True), ("predosly", hexa("x")), ("druh", "neznamy"),
    ("cas", "2027-01-12T10:15:00Z"), ("uzavierka", [0, hexa("x")]), ("uzavierka", [3, None]),
    ("telo_bajtov", 32769), ("navyse", 1)])
def test_chybna_hlavicka(pole, hodnota):
    z = zapis_uzla("a", "poznatok", telo("poznatok"))
    with pytest.raises(proto.ChybaPola):
        zapis.skontroluj_hlavicku({**z, pole: hodnota})


def test_novsia_verzia_smie_pridat_pole_ale_nie_zmenit_zname():
    z = zapis_uzla("a", "neznamy", telo("poznatok"), v=2, nove="x")
    zapis.skontroluj_hlavicku(z)
    assert not zapis.znama(z) and zapis.over_zapis(z, par("a-podpisovy").jwk["x"])
    for zle in ({**z, "cislo": "1"}, {**z, "nove": "x" * 1024}, {k: h for k, h in z.items() if k != "kid"}):
        with pytest.raises(proto.ChybaPola):
            zapis.skontroluj_hlavicku(zle)


# --- telá ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("druh", zapis.DRUHY)
def test_telo_ma_presne_polia(druh):
    t = telo(druh)
    zapis.skontroluj_telo(druh, t)
    zapis.skontroluj_udaje(t)       # kľúče, podpisy a odtlačky nevyzerajú ako osobný údaj
    with pytest.raises(proto.ChybaPola):
        zapis.skontroluj_telo(druh, {**t, "navyse": 1})
    for pole in t:
        with pytest.raises(proto.ChybaPola, match=pole):
            zapis.skontroluj_telo(druh, {k: h for k, h in t.items() if k != pole})


@pytest.mark.parametrize("druh, pole, zmeny", [
    ("sprava", "odpoved_na", {"odpoved_na": hexa("x")}),                # odpoveď bez témy
    ("sprava", "text", {"text": "dobre\u202ezle"}),                     # text, ktorý sa zobrazí opačne
    ("hlas", "dovod", {"dovod": None}), ("hlas", "dovod", {"hlas": "ano"}),
    ("vetva", "zakladatelia", {"zakladatelia": [kod("a")] * 3}), ("vetva", "podpisov", {"podpisov": 4}),
    ("vetva", "nazov", {"nazov": "Nové  REDIMO Domov"}), ("hodnotenie", "dni", {"dni": 45}),
    ("uzavierka", "predosla", {"predosla": hexa("x")}), ("uzavierka", "odchody", {"odchody": [hexa("x")] * 2}),
    ("sprava", "telo", {"text": "č" * 17000})])
def test_suvislosti_v_tele(druh, pole, zmeny):
    with pytest.raises(proto.ChybaPola) as e:
        zapis.skontroluj_telo(druh, telo(druh, **zmeny))
    assert e.value.pole == pole


def test_telo_musi_sediet_s_hlavickou():
    t = telo("poznatok")
    z = zapis_uzla("a", "poznatok", t)
    assert zapis.telo_patri(z, t)
    assert not zapis.telo_patri(z, {**t, "text": "Stačí zvýšiť prietok."})
    assert not zapis.telo_patri({**z, "telo_bajtov": z["telo_bajtov"] + 1}, t)
    assert not zapis.telo_patri(z, {**t, "cislo": 1.5})


def test_osobny_udaj_v_texte_sa_najde_a_hodnota_sa_nevypise():
    adresa = "jana" + "@" + "domacnost" + ".sk"
    odtlacok_v_texte = hexa("tajne")
    for t, druh in ((f"Píšte na {adresa}", "email"), ("volajte 09" + "05 123 456", "telefon"),
                    ("zapne light" + ".obyvacka", "entita"), (odtlacok_v_texte, "odtlacok")):
        with pytest.raises(ChybaSiete, match=druh) as e:
            zapis.skontroluj_udaje(telo("sprava", text=t))
        assert e.value.dovod == "udaje" and t not in str(e.value)


def test_id_uzavierky_nezavisi_od_podpisov():
    t = telo("uzavierka")
    assert zapis.id_uzavierky(t) == zapis.id_uzavierky({**t, "podpisy": []})
    assert zapis.id_uzavierky(t) != zapis.id_uzavierky({**t, "listov": 1})


# --- strom -----------------------------------------------------------------------------------------------------


def test_dokaz_plati_pre_kazdy_list_a_nic_ine():
    for n in range(1, 10):
        listy = [zapis.list_stromu(sol(str(i)), kod(str(i)), i + 1, hexa(str(i))) for i in range(n)]
        koren = zapis.koren(listy)
        assert koren == zapis.koren(listy[::-1])
        for x in listy:
            d = zapis.dokaz(listy, x)
            assert zapis.over_dokaz(koren, x, d)
            assert not zapis.over_dokaz(koren, hexa("cudzi"), d)
            assert not zapis.over_dokaz(koren, x, {**d, "cesta": d["cesta"] + [hexa("x")]})
            assert n == 1 or not zapis.over_dokaz(koren, x, {**d, "poradie": (d["poradie"] + 1) % n})


def test_vnutro_stromu_sa_neda_vydavat_za_list():
    listy = [zapis.list_stromu(sol(str(i)), kod(str(i)), 1, hexa(str(i))) for i in range(4)]
    vnutro = [zapis.koren(sorted(listy)[:2]), zapis.koren(sorted(listy)[2:])]
    koren = zapis.koren(listy)
    # Vnútorné uzly majú správny súčet, ale list z nich nevznikne: predpona listu je iná.
    assert zapis._spoj(*vnutro) == koren
    assert hashlib.sha256(bytes.fromhex(vnutro[0]) + bytes.fromhex(vnutro[1])).hexdigest() != koren
    with pytest.raises(ChybaSiete):
        zapis.dokaz(listy, vnutro[0])


# --- správy sieťovým kľúčom ---------------------------------------------------------------------------------------


def test_podpis_jednej_spravy_neplati_pre_iny_druh():
    k = par("a-sietovy")
    t = zapis.tep(k, uzol=kod("a"), verzia="2027.1.3", uzavierka=(0, None), cas=CAS)
    assert zapis.over_spravu("tep", t, k.jwk["x"])
    assert not zapis.over_spravu("potvrdenka", t, k.jwk["x"])
    assert not zapis.over_spravu("tep", {**t, "verzia": "2027.1.4"}, k.jwk["x"])
    assert not zapis.over_spravu("tep", t, par("b-sietovy").jwk["x"])


if __name__ == "__main__":
    CESTA_VZORIEK.write_text(json.dumps(vzorky(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

def test_dovera_iba_v_dvojke():
    z = zapis_uzla("a", "dovera", telo("dovera"))
    zapis.skontroluj_hlavicku(z)
    assert z["v"] == 2 and zapis.znama(z)
    assert zapis_uzla("a", "poznatok", telo("poznatok"))["v"] == 1
    assert not zapis.znama({**z, "v": 3})
    assert not zapis.znama({**z, "druh": "poznatok"})
    with pytest.raises(proto.ChybaPola):
        zapis.skontroluj_hlavicku({**z, "v": 1})
